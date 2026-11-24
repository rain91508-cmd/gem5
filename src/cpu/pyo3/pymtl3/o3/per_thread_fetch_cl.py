"""PerThreadFetchCL — Per-thread fetch state machine (CL implementation).

Spec reference: Fetch Block Spec Sections 5-9.

Per-thread fetch state machine: tracks the assembly POINTER into the two assemble
stages `AB0`/`AB1` (each one fetch target's bytes plus its FT stamp), the prefetch data
buffer (the outstanding claims), the fetch queue, and the instruction buffer
(output to Decode).

ADR-0052 D16: the assembly state is a POINTER, not an address. Predecode assembles; it
does not compute program counters. `_pending_ptr` is a position in the two assemble
stages (`stage = ptr // granules`, `granule = ptr % granules`, `-1` = un-seated) and the
address an instruction needs is a DESCRIPTION of that position —
`addr(stage, granule) = _pending_fetch_buf_pc[stage] + 2*granule` — never a decision.
Nothing here branches on an address to choose where to assemble.

Interface Contract:
  - tick_req     : CalleeIfcCL — per-cycle tick (advance one cycle)
  - ctrl_req     : CalleeIfcCL — control signals (PC set, squash, etc.)
  - squash_req   : CalleeIfcCL — squash in-flight instructions
  - icache_resp  : CalleeIfcCL — I-cache response
  - itlb_resp    : CalleeIfcCL — ITLB response
  - fetch_to_decode: CallerIfcCL — output to Decode
  - icache_req   : CallerIfcCL — I-cache request
  - itlb_req     : CallerIfcCL — ITLB request

State Invariants:
  - _pending_* is written by CalleeIfcCL methods (tick/squash/ctrl),
    committed to _state_* in @update_ff
  - _state_* is only written by @update_ff (registered state)
  - _interrupt_pending and _trap_pending follow CL discipline:
    callee methods write _pending_*, @update_ff commits to _state_*.
    Same-cycle readers check both _state_* (committed) and _pending_*
    (current-cycle callee write).
  - _resp is a per-cycle temporary; stale between ticks
  - _current_ftq_* are per-cycle temporaries; stale between ticks
  - I-cache linked buffer uses _pending_next_icache_buf_* (combinational
    working copy, written by CalleeIfcCL methods only) / _state_icache_buf_*
    (registered, written by @update_ff only): @update_ff commits
    _pending_next_* -> _state_* at each clock edge.  The working copy carries
    forward across cycles; the former per-cycle re-seed
    (_next_* = copy(_state_*) right after the commit) was a redundant
    round-trip of the commit and was removed in the fv-strict rename
    (plan-set 2026-09-03 -> 2026-09-15); behavior is unchanged.
"""

import os
import sys
from dataclasses import dataclass
from enum import IntEnum
from typing import Optional

from pymtl3 import *


# ---------------------------------------------------------------------------
# Path setup: pyisa
# ---------------------------------------------------------------------------
_pyisa_dir = os.path.join(os.path.dirname(__file__), "..", "pyisa", "out")
if _pyisa_dir not in sys.path:
    sys.path.insert(0, _pyisa_dir)

from pyisa.riscv.riscv_isa import RiscvISA
from pyisa.riscv.runtime import BranchFlags
from riscv.decoder import Decoder as RiscvDecoder
from riscv.decoder import (
    decode_branch_flag,
    decode_numDestRegs,
    decode_numSrcRegs,
    decode_opClass,
)

from .interfaces.bpu_btb_ifc_v2 import key_from_bytes
from .interfaces.ftq_ctrl_ifc import TermKind
from .interfaces.fetch_decode_ifc import (
    DynInstFetchDecode,
)
from .interfaces.per_thread_fetch_ifc import (
    PerThreadFetchCtrlReq,
    PerThreadFetchSquashReq,
    PerThreadFetchTickReq,
    PerThreadFetchTickResp,
)
from .params import O3Params as P

# ---------------------------------------------------------------------------
# Branch type enum (matches BACCL BranchType, decode_cl.BranchType)
# ---------------------------------------------------------------------------


class BranchType(IntEnum):
    NoBranch = 0
    Return = 1
    CallDirect = 2
    CallIndirect = 3
    DirectCond = 4
    DirectUncond = 5
    IndirectCond = 6
    IndirectUncond = 7


# ---------------------------------------------------------------------------
# OpClass string -> integer mapping (matches decode_cl._OPCLASS_MAP)
# ---------------------------------------------------------------------------

_OPCLASS_MAP = {
    "No_OpClass": 0,
    "IntAluOp": 1,
    "IntMultOp": 2,
    "IntDivOp": 3,
    "FloatAddOp": 4,
    "FloatCmpOp": 5,
    "FloatCvtOp": 6,
    "FloatMultOp": 7,
    "FloatDivOp": 8,
    "FloatSqrtOp": 9,
    "FloatMemReadOp": 10,
    "FloatMemWriteOp": 11,
    "MemReadOp": 12,
    "MemWriteOp": 13,
    "IprAccessOp": 14,
    "InstPrefetchOp": 15,
    "SimdAddOp": 16,
    "SimdAddAccOp": 17,
    "SimdAluOp": 18,
    "SimdCmpOp": 19,
    "SimdCvtOp": 20,
    "SimdMiscOp": 21,
    "SimdMultOp": 22,
    "SimdMultAccOp": 23,
    "SimdShiftOp": 24,
    "SimdShiftAccOp": 25,
    "SimdSqrtOp": 26,
    "SimdFloatAddOp": 27,
    "SimdFloatAluOp": 28,
    "SimdFloatCmpOp": 29,
    "SimdFloatCvtOp": 30,
    "SimdFloatDivOp": 31,
    "SimdFloatMiscOp": 32,
    "SimdFloatMultOp": 33,
    "SimdFloatMultAccOp": 34,
    "SimdFloatSqrtOp": 35,
    "SimdReduceAddOp": 36,
    "SimdReduceAluOp": 37,
    "SimdReduceCmpOp": 38,
    "SimdReduceCvtOp": 39,
    "SimdReduceDivOp": 40,
    "SimdReduceMiscOp": 41,
    "SimdReduceMultOp": 42,
    "SimdReduceSqrtOp": 43,
    "VectorAluOp": 44,
    "VectorCmpOp": 45,
    "VectorDivOp": 46,
    "VectorMiscOp": 47,
    "VectorMultOp": 48,
    "VectorShiftOp": 49,
    "VectorFloatAddOp": 50,
    "VectorFloatCmpOp": 51,
    "VectorFloatDivOp": 52,
    "VectorFloatMiscOp": 53,
    "VectorFloatMultOp": 54,
    "VectorFloatSqrtOp": 55,
    "VectorFloatCvtOp": 56,
    "VectorReduceAddOp": 57,
    "VectorReduceCmpOp": 58,
    "VectorReduceDivOp": 59,
    "VectorReduceMiscOp": 60,
    "VectorReduceMultOp": 61,
    "VectorReduceSqrtOp": 62,
    "VectorReduceCvtOp": 63,
    "MatrixAluOp": 64,
    "MatrixCmpOp": 65,
    "VectorConfigOp": 66,
    "VectorConfigMovOp": 67,
}

# ---------------------------------------------------------------------------
# FetchStatus Enum --- Section 5.1
# ---------------------------------------------------------------------------


#: Bytes in ONE fetch window: `FtSizeSlots` slots of 2 bytes (BAC §0.2(1)).
#:
#: Fetch keeps its own name for it rather than importing a sibling component, but
#: the VALUE now comes from `O3Params.FtSize` (ADR-0052), so the two can no longer
#: drift apart by convention. This file is still the only place the number is an
#: ASSERTION rather than a fact of the request: ADR-0052 makes the window the
#: fetch unit, so the check below bounds the width the front end may be built at.
FT_SIZE_BYTES = P.FtSize

class FetchStatus(IntEnum):
    """Per-thread fetch FSM states.

    Spec reference: Section 5.1 Fetch Status.
    Fetching omitted as dead code.
    """

    Running = 0
    Idle = 1
    Squashing = 2
    # 3 removed: Blocked (drain stall now goes to Idle)
    # 4 reserved (Fetching, dead code)
    TrapPending = 5
    QuiescePending = 6
    # 7-9 removed: ItlbWait, IcacheWaitResponse, IcacheWaitRetry
    # (ITLB and I-cache miss handling are external to Fetch)
    IcacheAccessComplete = 10
    # 11 removed (ADR-0052 D9.4, then D13): FtqWait.  A release used to park the
    # thread here so the request port could not re-ask the target whose pair pop
    # was still in flight.  ADR-0052 D9.4 deleted the parking and moved the refusal
    # to the port by NAME; ADR-0052 D13 deleted the refusal too, because the pair is
    # now released AT the fill, so there is no window in which Fetch names a target
    # it has already freed.  What is left is that no state was ever needed: a cycle
    # that cannot assemble simply does not assemble.

    # 12 retired (NoGoodAddr, F-11 2026-10-31): no producer, no caller,
    # no consumer.  Leave the hole rather than silently renumber a wire.


# ---------------------------------------------------------------------------
# I-cache linked buffer entry states
# ---------------------------------------------------------------------------


class _ICacheBufState(IntEnum):
    """States for I-cache linked buffer entries."""

    Free = 0
    Allocated = 1
    DataValid = 2
    Discarded = 3


# ---------------------------------------------------------------------------
# Assemble stages (ADR-0052 D9.4)
# ---------------------------------------------------------------------------

#: The stage holding the fetch target the QUEUE is on — the older of the two, and
#: the only source of an instruction's head. Fixed index: the roles are the stages,
#: so there is no "which one is active" cursor to keep in step with anything.
_AB0 = 0
#: The stage holding the target AFTER `_AB0` in the prefetch buffer's order, filled
#: just in time so that the instruction whose KEY is `_AB0`'s exclusive end can be
#: completed inside `_AB0`'s cycle (the straddle, BAC v2 §0.2(7)).
_AB1 = 1

#: ANALYZER causality probe (env-gated, throwaway): 0 = the built order
#: (requester then `_service_stages`), 1 = `_service_stages` then the requester.


# ---------------------------------------------------------------------------
# FT stamp (ADR-0052 D9)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FetchTargetStamp:
    """THE fetch target a prefetch was made FOR — identity, prediction, geometry.

    ADR-0052 D9: the stamp is created when the request is issued, copied from the
    FTQ entry the request cursor names, and travels FTQ entry -> prefetch-buffer
    entry -> assemble stage.  It is an FT's *identity*, not a pointer to an FTQ
    entry: the entry it was copied from may be popped, squashed or overwritten
    while these bytes are still in flight, and the bytes must still be able to say
    what they are for.

    Within it, the fields play two different parts.  `end_pc` is the target's NAME
    — what the ledger's coverage test, the release's assertion and the stage gate
    compare (ADR-0052 D9.3c).  `bb_idx` is not part of that name: BAC re-forms a loop
    body under a fresh row over the same range every generation, the bytes do not
    change when the row does, and keying any of those three on the pair deadlocks the
    front end.  It rides along because the successor's row has to arrive with its
    bytes for the straddle, and because attribution records the generation.

    Frozen and allocated once per request, so a buffered copy can never be
    re-pointed at a different fetch target.
    """

    start_pc: int = 0
    end_pc: int = 0
    bb_idx: Optional[int] = None
    window_base: int = 0
    slots_valid: int = 0
    pred_target: int = 0
    is_branch: bool = False  # a BTB record was hit in this window (NOT terminal-ness)
    # ADR-0052 D16: the terminal as the PRODUCER stated it -- `term_kind` is a
    # TermKind, `term_slot` the absolute window slot of the target's last granule.
    # Assembly reads those instead of re-deriving a boundary from `end_pc`.
    term_kind: int = 0
    term_slot: int = -1

    @property
    def ft_len(self) -> int:
        """Bytes the FT claims (BAC end-of-FT laws make this 2..FT_SIZE)."""
        return self.end_pc - self.start_pc


# ---------------------------------------------------------------------------
# PerThreadFetchCL --- Section 2.8
# ---------------------------------------------------------------------------


class PerThreadFetchCL(Component):
    """Per-thread fetch state machine for the O3 CPU Fetch stage.

    Spec reference: Section 2.8 Per-Thread Fetch, Section 5.4 State.
    Decoupled front-end mode only.  RISC-V fixed-width instructions.
    Two fixed-role assemble stages, `AB0` (the fetch target being assembled) and `AB1` (its
    successor), each holding one target's bytes AND its FT stamp (ADR-0052 D14). A fill is the only
    pop; there is no merge register, no carried halfword and no line-rotation state.
    I-cache linked buffer for tracking outstanding I-cache requests.

    State update discipline (CL modeling guidelines):
      - _* is only written by @update_ff (registered state)
      - _next_* is written by methods (next-state wires)
      - Public accessors read from _next_* (same-cycle visibility)
      - do_squash() writes only to _next_*; @update_ff commits to _*
      - Squashing -> Running transition reads from _* (committed state)
        to guarantee the Squashing transient persists through at least
        one @update_ff commit
      - I-cache linked buffer uses fixed-size arrays with free list,
        double-buffered: _pending_next_icache_buf_* is the combinational
        working copy (all mutators/readers; callee-method-owned, carries
        forward across cycles), _state_icache_buf_* is the registered
        persistence anchor; @update_ff commits _pending_next_* -> _state_*
        each cycle (plan-set 2026-09-03 re-seed design, collapsed to a
        single commit in the fv-strict rename of 2026-09-15)
      - _fetch_queue uses a fixed-size ring buffer with head/tail/count
        (no dynamic list growth) for CL -> RTL readiness.
    """

    def construct(
        s,
        cfg_tid,
        cfg_fetch_width=P.MaxWidth,
        cfg_fetch_queue_size=P.FetchQueueDepth,
        cfg_fetch_buffer_size=16,
        cfg_cache_blk_size=P.CacheBlkSize,
        cfg_inst_size=P.InstSizeBytes,
        cfg_max_outstanding=P.FetchPdbEntries,
        cfg_initial_pc=0,
    ):
        s._cfg_tid = cfg_tid
        s._cfg_fetch_width = cfg_fetch_width
        s._cfg_fetch_queue_size = cfg_fetch_queue_size
        s._cfg_cache_blk_size = cfg_cache_blk_size
        # ADR-0052 D1/D7: the unit Fetch fetches, buffers and indexes by is the
        # FETCH WINDOW, not the cache line. `cfg_cache_blk_size` survives only as the
        # raise below (a window must fit in a line, because the cache will not hand
        # over more); every byte-offset computation from here on uses the window.
        s._cfg_fetch_window = FT_SIZE_BYTES
        # ADR-0051 (ruled 2026-10-10, option 2): a fetch line must be at least one
        # window. The consequence is not cosmetic — with `blk >= FT_SIZE` every
        # 32B-aligned window lies wholly inside one line, so (i) the FTQ peek's
        # line is `line(start_pc)` whatever byte of the FT you ask about, and (ii)
        # no instruction an FT CLAIMS can cross a line, because a line end is also a
        # window end and an instruction crossing a window end is the SUCCESSOR's
        # (BAC §0.2(1)/(3)) — the successor STAGE (`_AB1` of ADR-0052 D9.4), not a
        # line-straddle merge, is what spans that boundary now. Below one window the
        # equivalence fails and a fetch target could claim bytes across two lines,
        # which is why this is a raise and not a comment.
        if cfg_cache_blk_size < FT_SIZE_BYTES:
            raise ValueError(
                f"PerThreadFetchCL: cfg_cache_blk_size={cfg_cache_blk_size} < one "
                f"fetch window ({FT_SIZE_BYTES}B). At that line size a 32-bit "
                "instruction can cross a line inside a single FT, so the fetch "
                "merge path is required and the FTQ peek must go back to "
                "covering the FT's last claimed byte (ADR-0051, ADR-0018 §2)."
            )
        s._cfg_inst_size = cfg_inst_size
        s._cfg_num_insts = cfg_fetch_buffer_size // cfg_inst_size
        s._cfg_max_outstanding = cfg_max_outstanding
        s._cfg_initial_pc = cfg_initial_pc
        # ADR-0052 D16: the assembly state is a POINTER into the two assemble stages,
        # counted in GRANULES of the window (an FT's endpoints are 2-byte granules, BAC
        # v2 §0.2(1)). `_pending_ptr` runs 0 .. 2*granules-1, with the low half naming
        # `_AB0` and the high half `_AB1`; -1 is un-seated. The two views the pointer
        # answers with are `stage = ptr // granules` and `granule = ptr % granules`, and
        # the address of the position is `stage base + granule * granule bytes`.
        s._cfg_granule_bytes = 2
        s._cfg_window_granules = s._cfg_fetch_window // 2

        if cfg_fetch_queue_size & (cfg_fetch_queue_size - 1) != 0:
            raise ValueError(
                f"cfg_fetch_queue_size must be a power of 2, got {cfg_fetch_queue_size}"
            )

        # pyisa decoder instance for pre-decode
        s._cfg_decoder = RiscvDecoder()

        # I-cache linked buffer: fixed-size arrays (index 0 = INVALID)
        # R_FV11/R_FV12: dimensions must be cfg_ params or integer literals;
        # elements must be constant expressions (no module-level Enum refs
        # unless via s._cfg_* alias). _ICacheBufState.Free == 0 (IntEnum).
        # R_FV02: range() bounds in function bodies must be cfg_/literal.
        # To avoid R_FV02 flagging a const_func helper's range(), we inline
        # the free-list chain construction directly in the construct body
        # (R_FV02 checks only update blocks and local_methods, not the
        # construct body itself).
        s._cfg_num_icache_buf_slots = cfg_max_outstanding + 1
        s._cfg_num_icache_entries = cfg_max_outstanding
        s._pending_next_icache_buf_vaddr = [0] * s._cfg_num_icache_buf_slots
        s._pending_next_icache_buf_data = [0] * s._cfg_num_icache_buf_slots
        s._pending_next_icache_buf_fault = [0] * s._cfg_num_icache_buf_slots
        s._pending_next_icache_buf_fault_addr = [
            0
        ] * s._cfg_num_icache_buf_slots
        # Q31(b): full descriptor tails of a line's translation fault.
        s._pending_next_icache_buf_fault_addr2 = [
            0
        ] * s._cfg_num_icache_buf_slots
        s._pending_next_icache_buf_fault_inst = [
            0
        ] * s._cfg_num_icache_buf_slots
        s._pending_next_icache_buf_state = [0] * s._cfg_num_icache_buf_slots
        s._pending_next_icache_buf_next = [
            0
        ] * s._cfg_num_icache_buf_slots  # next pointer (0 = end)
        s._pending_next_icache_buf_txn_id = [
            0
        ] * s._cfg_num_icache_buf_slots  # txn_id stored at each entry
        # ADR-0052 D9: the fetch target this entry was REQUESTED FOR, stamped at
        # allocation.  Immutable objects, never mutated in place; the array holds
        # references and is shallow-copied at commit.
        s._pending_next_icache_buf_ft = [None] * s._cfg_num_icache_buf_slots
        s._pending_next_icache_buf_head = 0  # head index (0 = empty)
        s._pending_next_icache_buf_tail = 0  # tail index (0 = empty)
        s._pending_next_icache_buf_count = 0  # number of entries
        s._pending_next_icache_free_list_head = (
            1  # head of free list (0 = empty)
        )
        # R_FV12: build chain with explicit literals (avoid list(range()) and
        # const_func helper whose range() bound would violate R_FV02).
        # Inline construct loop is not checked by R_FV02.
        s._pending_next_icache_free_list_next = [
            0
        ] * s._cfg_num_icache_buf_slots
        for _i in range(1, s._cfg_num_icache_entries):
            s._pending_next_icache_free_list_next[_i] = _i + 1
        # Registered state for the I-cache linked buffer (plan-set
        # 2026-09-03): written ONLY in @update_ff (reset + commit); the
        # persistence anchor for the _pending_next_* working copy above.
        # Separate list objects (no aliasing with _pending_next_*).
        s._state_icache_buf_vaddr = [0] * s._cfg_num_icache_buf_slots
        s._state_icache_buf_data = [0] * s._cfg_num_icache_buf_slots
        s._state_icache_buf_fault = [0] * s._cfg_num_icache_buf_slots
        s._state_icache_buf_fault_addr = [0] * s._cfg_num_icache_buf_slots
        # Q31(b): full descriptor tails of a line's translation fault.
        s._state_icache_buf_fault_addr2 = [0] * s._cfg_num_icache_buf_slots
        s._state_icache_buf_fault_inst = [0] * s._cfg_num_icache_buf_slots
        s._state_icache_buf_state = [0] * s._cfg_num_icache_buf_slots
        s._state_icache_buf_next = [
            0
        ] * s._cfg_num_icache_buf_slots  # next pointer (0 = end)
        s._state_icache_buf_txn_id = [
            0
        ] * s._cfg_num_icache_buf_slots  # txn_id stored at each entry
        s._state_icache_buf_ft = [None] * s._cfg_num_icache_buf_slots
        s._state_icache_buf_head = 0  # head index (0 = empty)
        s._state_icache_buf_tail = 0  # tail index (0 = empty)
        s._state_icache_buf_count = 0  # number of entries
        s._state_icache_free_list_head = 1  # head of free list (0 = empty)
        # R_FV12: same inline chain build as the _pending_next_* copy above.
        s._state_icache_free_list_next = [0] * s._cfg_num_icache_buf_slots
        for _i in range(1, s._cfg_num_icache_entries):
            s._state_icache_free_list_next[_i] = _i + 1

        # ----------------------------------------------------------------
        # Internal state --- Section 5.4
        # The two assemble stages: `AB0`/`AB1` (ADR-0052 D14) -- bytes, window, fault, stamp
        # ----------------------------------------------------------------
        # R_FV12: FetchStatus.Idle is a module-level IntEnum constant —
        # treated as a valid const initializer.
        s._state_status = FetchStatus.Idle
        # ADR-0052 D16: THE ASSEMBLY POINTER. `-1` is un-seated — no position at all,
        # which is what a reset and a squash leave behind, and the only other value the
        # pointer may hold is a granule of one of the two assemble stages.
        s._state_ptr = -1
        # ADR-0052 D9.2 rule (i), held as a STANDING request: the request cursor must
        # be re-seated on the fetch target the walk is standing on.  It is raised by
        # whichever path destroys the prefetch buffer (`do_squash`) and cleared
        # when the requester sees it honoured.  It
        # must STAND across cycles rather than be issued on the spot: the squash's FTQ
        # clear is applied at the SAME clock edge, so seating in that cycle puts the
        # cursor on a chain about to be emptied, and the entries appended after it are
        # then never asked for.  Measured on `rv64uc-p-rvc`: committing stopped at
        # 0x8000019c with the cursor naming nothing, the prefetch buffer empty and the
        # FTQ head valid.
        s._state_peek_rearm = False
        s._pending_peek_rearm_raise = False
        s._pending_peek_rearm_clear = False
        # ADR-0052 D9.4: TWO ASSEMBLE STAGES WITH FIXED ROLES. `_AB0` holds the fetch
        # target the queue is on and is the only source of an instruction's HEAD;
        # `_AB1` holds the target after it and is the source of the straddling
        # instruction's TAIL. The roles are the indices, so there is no active cursor
        # to keep in step with the queue and no alternation: a consumed `_AB0` is
        # replaced by shifting `_AB1` into it.
        # ADR-0052 D9/D9.3: the stamp of the fetch target the bytes in this stage
        # were requested FOR, written by the stage's only writer when the
        # prefetch-buffer entry is taken into it. It travels with the bytes, so a
        # stage can say which target it holds without consulting any cursor.
        s._state_fetch_buf = [0, 0]
        s._state_fetch_buf_pc = [0, 0]
        s._state_fetch_buf_valid = [False, False]
        s._state_fetch_buf_ft = [None, None]
        s._state_delayed_commit = False
        s._state_interrupt_pending = False
        s._state_trap_pending = False
        s._state_fault_pending_valid = False
        s._state_fault_pending_data = 0
        # DECISION 1 (F3): faulting VA carried with a deferred fetch fault.
        s._state_fault_pending_data_addr = 0
        # Q31(b): full descriptor tails of the deferred fault.
        s._state_fault_pending_data_addr2 = 0
        s._state_fault_pending_data_inst = 0
        # ADR-0052 D17: THE ASSEMBLY SEAL. A synchronous fault DynInst is an EXIT: the
        # cycle that surfaces or delivers one seals the thread, so the main walk does not
        # run and no stage motion can seat the pointer on the stale, also-faulted
        # successor that the trap is about to invalidate. `TrapPending` cannot carry this
        # law — Priority 3a releases `TrapPending -> Running` the very next cycle. Only a
        # squash (the trap the fault provokes) and the reset clear it; the DEFERRED-fault
        # DELIVERY arm stays outside the seal, because it is the arm that emits the held
        # fault and sealing it would deadlock.
        s._state_assembly_sealed = False
        # Interrupt/trap pending: next-state wires for CL discipline
        s._pending_interrupt_pending = False
        s._pending_trap_pending = False

        # Fixed-size fetch queue ring buffer (Section 2.7)
        # R17: use s._cfg_* (not bare param name) so reset value matches.
        s._state_fetch_queue_valid = [False] * s._cfg_fetch_queue_size
        s._state_fetch_queue_head = 0
        s._state_fetch_queue_tail = 0
        s._state_fetch_queue_count = 0

        # Next-cycle wire variables (written by methods, committed by @update_ff)
        s._pending_status = FetchStatus.Idle
        # ADR-0052 D16: `-1` = un-seated (the literal is the SAME value the reset arm
        # writes, R17). R_FV12: a plain literal, never a call.
        s._pending_ptr = -1
        s._pending_assembly_sealed = False
        s._pending_fetch_buf = [0, 0]
        s._pending_fetch_buf_pc = [0, 0]
        s._pending_fetch_buf_valid = [False, False]
        s._pending_fetch_buf_ft = [None, None]
        # ADR-0052 D14 rule 1: A SLOT'S STORED STATE IS ONLY E OR V, and `V` is
        # `_pending_fetch_buf_valid`.  `C` is NOT a third state: it is this flag,
        # the combinational fact "the assembly finished with this valid slot's
        # target in THIS cycle", raised by `_fetch`/`_complete_straddle`, read by
        # `_service_stages` at the end of the same cycle and cleared at the start
        # of every tick.  The clock edge then turns `V and C` with no fill landing
        # into `E`; a `V and C` slot that a fill or a shift lands in stays `V`.
        # It is never registered, so there is no `_state_ab_used` and no stored
        # "consumed" state to keep in step with the assembly.
        s._pending_ab_used = [False, False]
        # ADR-0052 D9.3: the pair pop is positional, so a stage filled from the
        # FIFO head must be the successor's. `_releases` counts the pops taken and
        # `_mismatch` counts those that named something else -- a request-path defect
        # in the same class as `release_accounting_mismatch`, required to be 0.
        # --- ADR-0052 D15 pairing counters ------------------------------
        # The claim's life, counted at each act that can begin or end it:
        # `_icache_buf_allocate` is the only place a claim begins, and
        # `_load_stage_at` (THE FILL, and the only pop) and `_icache_buf_squash`
        # the only places it ends.  get_perf() evaluates
        # allocs - fills - discarded - live, which must be 0.  `peek_consumes`
        # (the cursor advance, raised only on a grant) and `icache_requests` must
        # each equal `allocs`: the foundation law, one I-cache request per fetch
        # target the queue presented, none passed over and none asked for twice.
        s._pending_perf_pdb_allocs = 0
        s._pending_perf_ab_fills = 0
        s._pending_perf_pdb_discarded = 0
        s._pending_perf_peek_consumes = 0
        s._pending_perf_icache_requests = 0
        # Plan-set 2026-10-25 #129 (measurement only, the grant law is unchanged):
        # cycles in which a presented target could not be asked for because the
        # ledger had no free entry (`_pending_next_icache_free_list_head == 0`).
        # With the TB's port cap ABOVE the ledger depth this is the path that
        # binds, so the #95 geometry question needs its count.
        s._pending_perf_pdb_full_refusals = 0
        # D17's replacement for D14's act-less row, counted: a cycle in which a valid,
        # stamped `_AB0` was NOT assembled because a synchronous fetch fault sealed the
        # thread.  It is not want-0 — it is the seal doing the work the address comparison
        # used to do accidentally, so it must count roughly what `pc_below_stage` counted.
        s._pending_perf_fetch_fault_seal = 0
        s._state_perf_pdb_allocs = 0
        s._state_perf_ab_fills = 0
        s._state_perf_pdb_discarded = 0
        s._state_perf_peek_consumes = 0
        s._state_perf_icache_requests = 0
        s._state_perf_pdb_full_refusals = 0
        # #129 report: the high-water mark of the ledger chain, sampled at each
        # edge.  `pdb_live` itself is the END-of-run count; the geometry question
        # ("is depth 8 the binding limit?") needs the peak.
        s._state_perf_pdb_live_peak = 0
        s._state_perf_fetch_fault_seal = 0
        s._pending_perf_pair_pop_releases = 0
        s._pending_perf_pair_pop_mismatch = 0
        s._pending_perf_pair_pop_stale = 0
        s._state_perf_pair_pop_releases = 0
        s._state_perf_pair_pop_mismatch = 0
        s._state_perf_pair_pop_stale = 0
        # ADR-0052 D9.3c: valid stages seen with NO FT stamp. The machine cannot produce
        # one, so this must read 0 on every program; nonzero means the identity gate is
        # being bypassed by an unstamped stage.
        s._pending_perf_stage_unstamped = 0
        s._state_perf_stage_unstamped = 0
        # ADR-0052 D9.4: how many times the walk reached a straddling instruction and
        # completed it from `_AB1` in the predecessor's cycle, and how many times the
        # tail was NOT in hand so the walk waited. `emitted` must be nonzero on
        # compressed code or the increment is untested; `waited` is its honest cost.
        s._pending_perf_pair_pop_undelivered = 0
        s._state_perf_pair_pop_undelivered = 0
        s._pending_perf_straddle_emitted = 0
        s._pending_perf_straddle_waited = 0
        s._state_perf_straddle_emitted = 0
        s._state_perf_straddle_waited = 0
        s._pending_fetch_buf_fault = [0, 0]
        s._pending_fetch_buf_fault_addr = [0, 0]
        # Q31(b): full descriptor tails of a deferred fetch fault.
        s._pending_fetch_buf_fault_addr2 = [0, 0]
        s._pending_fetch_buf_fault_inst = [0, 0]
        s._pending_delayed_commit = False
        s._pending_fault_pending_valid = False
        s._pending_fault_pending_data = 0
        s._pending_fault_pending_data_addr = 0
        # Q31(b): full descriptor tails of the deferred fault.
        s._pending_fault_pending_data_addr2 = 0
        s._pending_fault_pending_data_inst = 0
        # ADR-0052 D16 deletes the per-cycle `_pending_redirected` flag with the four
        # PC-valued assignments it existed to protect: the walk now mutates the pointer in
        # place, so there is no post-loop commit that could clobber a deliberate jump.
        # Fetch queue current-cycle state
        s._state_fetch_queue_entries = [None] * s._cfg_fetch_queue_size
        s._state_fetch_queue_valid = [False] * s._cfg_fetch_queue_size
        s._state_fetch_queue_head = 0
        s._state_fetch_queue_tail = 0
        s._state_fetch_queue_count = 0
        # Fetch queue next-cycle state
        s._pending_fetch_queue_entries = [None] * s._cfg_fetch_queue_size
        s._pending_fetch_queue_valid = [False] * s._cfg_fetch_queue_size
        s._pending_fetch_queue_head = 0
        s._pending_fetch_queue_tail = 0
        s._pending_fetch_queue_count = 0

        # Per-cycle response accumulator
        s._pending_resp = None

        # Per-cycle FTQ is_branch flag (set by _fetch, read by build_inst)
        # Spec change 5: fd_inst_is_branch is set by Fetch based on FTQ head
        s._pending_stamp_is_branch = False
        # 0 IS `TermKind.NO_TERMINAL`.  The literal is required at an initial
        # value (R_FV12 rejects a call there); the enum's numeric form is what
        # the message fields carry, so the two never diverge.
        s._pending_stamp_term_kind = 0
        s._pending_stamp_pred_target = 0
        s._pending_stamp_term_slot = -1
        # I6: `None` = no FTQ head this cycle (no known BB row).
        s._pending_stamp_bb_idx = None
        s._pending_stamp_end_pc = 0
        # v2 delta §1.1/§2.1: the FTQ head's window facts, latched per cycle
        # alongside the other pt_ftq_* fields so build_inst can derive
        # `slot = (pc - window_base) >> 1` and `is_member`.
        s._pending_stamp_window_base = 0
        s._pending_stamp_slots_valid = 0
        s._pending_stamp_start_pc = 0

        # ===================================================================
        # @update_ff --- Next-state commit (replaces latch_state)
        # ===================================================================

        @update_ff
        def up_per_thread_fetch():
            if s.reset:
                # Reset all registered state. R17: must exactly match the
                # initial value declared in construct.
                s._state_status = FetchStatus.Idle  # matches construct
                # ADR-0052 D16/D17: the pointer goes back to un-seated and the seal
                # goes down — the SAME literals the construct initialisers use (R17).
                s._state_ptr = -1
                s._state_assembly_sealed = False
                s._state_peek_rearm = False
                s._pending_peek_rearm_raise = False
                s._pending_peek_rearm_clear = False
                s._state_fetch_buf = [0, 0]
                s._state_fetch_buf_pc = [0, 0]
                s._state_fetch_buf_valid = [False, False]
                s._state_fetch_buf_ft = [None, None]
                s._state_perf_pair_pop_releases = 0
                s._pending_perf_pdb_allocs = 0
                s._pending_perf_ab_fills = 0
                s._pending_perf_pdb_discarded = 0
                s._pending_perf_peek_consumes = 0
                s._pending_perf_icache_requests = 0
                s._pending_perf_pdb_full_refusals = 0
                s._state_perf_pdb_allocs = 0
                s._state_perf_ab_fills = 0
                s._state_perf_pdb_discarded = 0
                s._state_perf_peek_consumes = 0
                s._state_perf_icache_requests = 0
                s._state_perf_pdb_full_refusals = 0
                s._state_perf_pdb_live_peak = 0
                s._pending_perf_fetch_fault_seal = 0
                s._state_perf_fetch_fault_seal = 0
                s._state_perf_pair_pop_mismatch = 0
                s._state_perf_pair_pop_stale = 0
                s._state_perf_pair_pop_undelivered = 0
                s._state_perf_stage_unstamped = 0
                s._state_perf_straddle_emitted = 0
                s._state_perf_straddle_waited = 0
                s._state_delayed_commit = False
                s._state_interrupt_pending = False
                s._state_trap_pending = False
                s._pending_interrupt_pending = False
                s._pending_trap_pending = False
                s._state_fault_pending_valid = False
                s._state_fault_pending_data = 0
                s._state_fault_pending_data_addr = 0
                # Q31(b): full descriptor tails of the deferred fault.
                s._state_fault_pending_data_addr2 = 0
                s._state_fault_pending_data_inst = 0
                # Reset fetch queue ring buffer. R17: match construct init
                # (whole-array assignment with [val] * cfg_N).
                s._state_fetch_queue_entries = [None] * s._cfg_fetch_queue_size
                s._state_fetch_queue_valid = [False] * s._cfg_fetch_queue_size
                s._state_fetch_queue_head = 0
                s._state_fetch_queue_tail = 0
                s._state_fetch_queue_count = 0

                # Reset next-state wires
                s._pending_status = FetchStatus.Idle  # matches construct
                s._pending_ptr = -1
                s._pending_assembly_sealed = False
                s._pending_fetch_buf = [0, 0]
                s._pending_fetch_buf_pc = [0, 0]
                s._pending_fetch_buf_valid = [False, False]
                s._pending_fetch_buf_ft = [None, None]
                # ADR-0052 D14 rule 1: `C` is per-cycle, not stored; the reset (and
                # the clear at the top of every tick) is the only thing that can put
                # it low, and no slot has a stored "consumed" state to reset.
                s._pending_ab_used = [False, False]
                s._pending_perf_pair_pop_releases = 0
                s._pending_perf_pair_pop_mismatch = 0
                s._pending_perf_pair_pop_stale = 0
                s._pending_perf_stage_unstamped = 0
                s._state_perf_stage_unstamped = 0
                s._pending_fetch_buf_fault = [0, 0]
                s._pending_fetch_buf_fault_addr = [0, 0]
                # Q31(b): full descriptor tails of a deferred fetch fault.
                s._pending_fetch_buf_fault_addr2 = [0, 0]
                s._pending_fetch_buf_fault_inst = [0, 0]
                s._pending_perf_straddle_emitted = 0
                s._pending_perf_straddle_waited = 0
                s._pending_perf_pair_pop_undelivered = 0
                s._state_perf_pair_pop_undelivered = 0
                s._pending_delayed_commit = False
                s._pending_fault_pending_valid = False
                s._pending_fault_pending_data = 0
                s._pending_fault_pending_data_addr = 0
                # Q31(b): full descriptor tails of the deferred fault.
                s._pending_fault_pending_data_addr2 = 0
                s._pending_fault_pending_data_inst = 0
                # R17: match construct init (whole-array assignment).
                s._pending_fetch_queue_entries = [
                    None
                ] * s._cfg_fetch_queue_size
                s._pending_fetch_queue_valid = [
                    False
                ] * s._cfg_fetch_queue_size
                s._pending_fetch_queue_head = 0
                s._pending_fetch_queue_tail = 0
                s._pending_fetch_queue_count = 0

                # Reset I-cache linked buffer. R17: reset value must exactly
                # match construct initializer (whole-array assignment).
                # R_FV12: [val] * cfg_N is a valid const initializer.
                s._pending_next_icache_buf_vaddr = [
                    0
                ] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_data = [
                    0
                ] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_fault = [
                    0
                ] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_fault_addr = [
                    0
                ] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_fault_addr2 = [
                    0
                ] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_fault_inst = [
                    0
                ] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_state = [
                    0
                ] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_next = [
                    0
                ] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_txn_id = [
                    0
                ] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_ft = [
                    None
                ] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_head = 0
                s._pending_next_icache_buf_tail = 0
                s._pending_next_icache_buf_count = 0
                s._pending_next_icache_free_list_head = 1
                # R17: match construct initializer (same inline chain build).
                # R_FV02: range bound s._cfg_num_icache_entries is a valid
                # compile-time constant (cfg_ variable).
                s._pending_next_icache_free_list_next = [
                    0
                ] * s._cfg_num_icache_buf_slots
                for _i in range(1, s._cfg_num_icache_entries):
                    s._pending_next_icache_free_list_next[_i] = _i + 1

                # Reset the registered I-cache linked-buffer state to the
                # same initial values (@update_ff owns the registered
                # _state_* copy; combinational code owns only
                # _pending_next_*).  R17: every state var gets a reset.
                s._state_icache_buf_vaddr = [0] * s._cfg_num_icache_buf_slots
                s._state_icache_buf_data = [0] * s._cfg_num_icache_buf_slots
                s._state_icache_buf_fault = [0] * s._cfg_num_icache_buf_slots
                s._state_icache_buf_fault_addr = [
                    0
                ] * s._cfg_num_icache_buf_slots
                s._state_icache_buf_fault_addr2 = [
                    0
                ] * s._cfg_num_icache_buf_slots
                s._state_icache_buf_fault_inst = [
                    0
                ] * s._cfg_num_icache_buf_slots
                s._state_icache_buf_state = [0] * s._cfg_num_icache_buf_slots
                s._state_icache_buf_next = [0] * s._cfg_num_icache_buf_slots
                s._state_icache_buf_txn_id = [0] * s._cfg_num_icache_buf_slots
                s._state_icache_buf_ft = [None] * s._cfg_num_icache_buf_slots
                s._state_icache_buf_head = 0
                s._state_icache_buf_tail = 0
                s._state_icache_buf_count = 0
                s._state_icache_free_list_head = 1
                s._state_icache_free_list_next = [
                    0
                ] * s._cfg_num_icache_buf_slots
                for _i in range(1, s._cfg_num_icache_entries):
                    s._state_icache_free_list_next[_i] = _i + 1

                # Reset pending buffers (R17: every state var needs a reset).
                s._pending_resp = None
                s._pending_stamp_is_branch = False
                # 0 == TermKind.NO_TERMINAL, written as the literal because R17
                # requires the reset arm to match the construct initial exactly.
                s._pending_stamp_term_kind = 0
                s._pending_stamp_pred_target = 0
                s._pending_stamp_term_slot = -1
                s._pending_stamp_bb_idx = None
                s._pending_stamp_end_pc = 0
                # R17: the latch is refreshed from `_AB0`'s stamp by
                # `_latch_stage_stamp` in every cycle the walk runs, so a reset has to
                # clear it too -- otherwise a previous life's FT start survives into a
                # cycle where no live stage produced it.
                s._pending_stamp_start_pc = 0
                s._pending_stamp_window_base = 0
                s._pending_stamp_slots_valid = 0
            else:
                # Commit: copy _next_* to _*
                s._state_status = s._pending_status
                s._state_ptr = s._pending_ptr
                s._state_assembly_sealed = s._pending_assembly_sealed
                if s._pending_peek_rearm_raise:
                    s._state_peek_rearm = True
                    s._pending_peek_rearm_raise = False
                elif s._pending_peek_rearm_clear:
                    s._state_peek_rearm = False
                    s._pending_peek_rearm_clear = False
                s._state_fetch_buf = list(s._pending_fetch_buf)
                s._state_fetch_buf_pc = list(s._pending_fetch_buf_pc)
                s._state_fetch_buf_valid = list(s._pending_fetch_buf_valid)
                s._state_fetch_buf_ft = list(s._pending_fetch_buf_ft)
                s._state_perf_pdb_allocs += s._pending_perf_pdb_allocs
                s._state_perf_ab_fills += s._pending_perf_ab_fills
                s._state_perf_pdb_discarded += (
                    s._pending_perf_pdb_discarded
                )
                s._state_perf_peek_consumes += (
                    s._pending_perf_peek_consumes
                )
                s._state_perf_icache_requests += (
                    s._pending_perf_icache_requests
                )
                s._state_perf_pdb_full_refusals += (
                    s._pending_perf_pdb_full_refusals
                )
                # #129: the chain length this cycle left behind is the observable
                # the peak is defined on (the working copy is what the update
                # phase just settled).
                if (
                    s._pending_next_icache_buf_count
                    > s._state_perf_pdb_live_peak
                ):
                    s._state_perf_pdb_live_peak = (
                        s._pending_next_icache_buf_count
                    )
                s._pending_perf_pdb_allocs = 0
                s._pending_perf_ab_fills = 0
                s._pending_perf_pdb_discarded = 0
                s._pending_perf_peek_consumes = 0
                s._pending_perf_icache_requests = 0
                s._pending_perf_pdb_full_refusals = 0
                s._state_perf_fetch_fault_seal += (
                    s._pending_perf_fetch_fault_seal
                )
                s._pending_perf_fetch_fault_seal = 0
                s._state_perf_pair_pop_releases += (
                    s._pending_perf_pair_pop_releases
                )
                s._state_perf_pair_pop_mismatch += (
                    s._pending_perf_pair_pop_mismatch
                )
                s._state_perf_pair_pop_stale += (
                    s._pending_perf_pair_pop_stale
                )
                s._state_perf_stage_unstamped += s._pending_perf_stage_unstamped
                s._pending_perf_stage_unstamped = 0
                s._pending_perf_pair_pop_releases = 0
                s._pending_perf_pair_pop_mismatch = 0
                s._pending_perf_pair_pop_stale = 0
                s._state_perf_pair_pop_undelivered += (
                    s._pending_perf_pair_pop_undelivered
                )
                s._pending_perf_pair_pop_undelivered = 0
                s._state_perf_straddle_emitted += (
                    s._pending_perf_straddle_emitted
                )
                s._state_perf_straddle_waited += s._pending_perf_straddle_waited
                s._pending_perf_straddle_emitted = 0
                s._pending_perf_straddle_waited = 0
                s._state_delayed_commit = s._pending_delayed_commit
                s._state_fault_pending_valid = s._pending_fault_pending_valid
                s._state_fault_pending_data = s._pending_fault_pending_data
                s._state_fault_pending_data_addr = (
                    s._pending_fault_pending_data_addr
                )
                s._state_fault_pending_data_addr2 = (
                    s._pending_fault_pending_data_addr2
                )
                s._state_fault_pending_data_inst = (
                    s._pending_fault_pending_data_inst
                )
                s._state_interrupt_pending = s._pending_interrupt_pending
                s._state_trap_pending = s._pending_trap_pending

                # Latch fetch queue ring buffer state
                s._state_fetch_queue_entries = list(
                    s._pending_fetch_queue_entries
                )
                s._state_fetch_queue_valid = list(s._pending_fetch_queue_valid)
                s._state_fetch_queue_head = s._pending_fetch_queue_head
                s._state_fetch_queue_tail = s._pending_fetch_queue_tail
                s._state_fetch_queue_count = s._pending_fetch_queue_count

                # Commit I-cache linked buffer: _pending_next_* -> _state_*.
                # The working copy carries forward; the former per-cycle
                # re-seed _next_* = copy(_state_*) immediately after this
                # commit was a redundant round-trip (_state_* had just been
                # set from _pending_next_*), removed in the fv-strict rename.
                s._state_icache_buf_vaddr = list(
                    s._pending_next_icache_buf_vaddr
                )
                s._state_icache_buf_data = list(
                    s._pending_next_icache_buf_data
                )
                s._state_icache_buf_fault = list(
                    s._pending_next_icache_buf_fault
                )
                s._state_icache_buf_fault_addr = list(
                    s._pending_next_icache_buf_fault_addr
                )
                s._state_icache_buf_fault_addr2 = list(
                    s._pending_next_icache_buf_fault_addr2
                )
                s._state_icache_buf_fault_inst = list(
                    s._pending_next_icache_buf_fault_inst
                )
                s._state_icache_buf_state = list(
                    s._pending_next_icache_buf_state
                )
                s._state_icache_buf_next = list(
                    s._pending_next_icache_buf_next
                )
                s._state_icache_buf_txn_id = list(
                    s._pending_next_icache_buf_txn_id
                )
                s._state_icache_buf_ft = list(s._pending_next_icache_buf_ft)
                s._state_icache_buf_head = s._pending_next_icache_buf_head
                s._state_icache_buf_tail = s._pending_next_icache_buf_tail
                s._state_icache_buf_count = s._pending_next_icache_buf_count
                s._state_icache_free_list_head = (
                    s._pending_next_icache_free_list_head
                )
                s._state_icache_free_list_next = list(
                    s._pending_next_icache_free_list_next
                )

        s.up_per_thread_fetch = up_per_thread_fetch

        # ===================================================================
        # CalleeIfcCL --- incoming interfaces from FetchCL
        # ===================================================================

        # tick_ifc: merges _check_signals_and_update + tick + _pipeline_icache_accesses
        s.tick_ifc = CalleeIfcCL(
            method=lambda tick_req: s._tick_dispatch(tick_req),
            rdy=lambda: True,
            Type=PerThreadFetchTickResp,
        )

        # squash_ifc: do_squash() via CalleeIfcCL
        s.squash_ifc = CalleeIfcCL(
            method=lambda squash_req: s._squash_dispatch(squash_req),
            rdy=lambda: True,
            Type=None,
        )

        # control_ifc: side-effect operations via CalleeIfcCL
        s.control_ifc = CalleeIfcCL(
            method=lambda ctrl_req: s._control_dispatch(ctrl_req),
            rdy=lambda: True,
            Type=None,
        )

        # drain_ifc: drain_fetch_queue() via CalleeIfcCL
        s.drain_ifc = CalleeIfcCL(
            method=lambda n: s._drain_dispatch(n),
            rdy=lambda: s._state_pending_fetch_queue_count > 0,
            Type=None,
        )

        # Ensure squash_ifc always runs AFTER tick_ifc so do_squash's UN-SEATING of the
        # assembly pointer is the last word on it in this cycle: under det=0 the scheduler
        # may otherwise let `_fetch` advance `_pending_ptr` past the squash, which would
        # leave an assembly position surviving a squash — the one thing D16/D17 forbid
        # (the squash is what un-seats the pointer, and the re-anchored target's own fill
        # is what seats it again).
        s.add_constraints(
            M(s.tick_ifc) < M(s.squash_ifc),
        )

    # ==================================================================
    # CalleeIfcCL dispatch methods (class methods, referenced via lambdas)
    # ==================================================================

    def _tick_dispatch(s, tick_req):
        """CalleeIfcCL dispatch for tick(). Merges _check_signals_and_update + tick + _pipeline_icache_accesses."""
        s._check_signals_and_update(tick_req)
        resp = s.tick(tick_req)
        return resp

    def _squash_dispatch(s, squash_req):
        """CalleeIfcCL dispatch for do_squash()."""
        s.do_squash(squash_req.new_pc)

    def _control_dispatch(s, ctrl_req):
        """CalleeIfcCL dispatch for control operations."""
        if ctrl_req.cmd == "set_interrupt":
            s.set_interrupt_pending(ctrl_req.val)
        elif ctrl_req.cmd == "set_trap":
            s.set_trap_pending(ctrl_req.val)
        elif ctrl_req.cmd == "wake_quiesce":
            s.wake_from_quiesce()
        elif ctrl_req.cmd == "clear_states":
            s.clear_states()
        elif ctrl_req.cmd == "reset_stage":
            s.reset_stage()

    def _drain_dispatch(s, n):
        """CalleeIfcCL dispatch for drain_fetch_queue()."""
        return s.drain_fetch_queue(n)

    # ==================================================================
    # tick() --- main per-cycle operation
    # Spec reference: Section 2.8, Section 2.20 step 4
    # ==================================================================

    def tick(s, tick_req):
        """Main per-cycle operation.

        Steps:
          Phase 1: _check_signals_and_update is called by _tick_dispatch
          Phase 2: If Running or IcacheAccessComplete, call _fetch
          Phase 3: Return PerThreadFetchTickResp with all state changes

        Note: the _pending_next_* icache working copy is NOT reinitialised
        here.  @update_ff commits it to _state_* at each clock edge and the
        working copy carries forward, so methods that run before tick()
        (e.g. do_squash) keep writing it directly with same-cycle
        visibility.

        Args:
            tick_req: PerThreadFetchTickReq with external signals only.

        Returns:
            PerThreadFetchTickResp with all state changes.
        """
        # ADR-0052 D14 rule 1: `C` is a COMBINATIONAL fact about THIS cycle, so it
        # is cleared at the top of every tick and raised again only by the assembly
        # that runs below.  It is never registered and never carries across an edge:
        # the edge's transition (`V and C` and nothing lands -> `E`) is applied by
        # `_service_stages` writing the pending slot state at the END of this cycle.
        s._pending_ab_used = [False, False]
        # Initialise response accumulator (reads from _next_* for
        # same-cycle visibility after do_squash)
        s._pending_resp = PerThreadFetchTickResp(
            pt_new_fetch_status=s._pending_status.value,
            # ADR-0052 D16: the two position fields of the response are VIEWS of the
            # pointer, computed here — stored position state is deleted.  They are filled
            # again in Phase 3 from the pointer the walk left behind.
            pt_new_pc=s.get_pc(),
            pt_new_fetch_offset=s.get_fetch_offset(),
            pt_new_fetch_buffer_valid=s._pending_fetch_buf_valid[_AB0],
            pt_new_fetch_buffer_pc=s._pending_fetch_buf_pc[_AB0],
            pt_new_delayed_commit=s._pending_delayed_commit,
            pt_new_interrupt_pending=s._state_interrupt_pending
            or s._pending_interrupt_pending,
            pt_new_stalls_decode=tick_req.pt_stalls_decode,
            pt_new_fault_pending_valid=s._pending_fault_pending_valid,
            pt_new_fault_pending_data=s._pending_fault_pending_data,
            pt_new_num_inst=0,
            pt_new_fetch_queue_size=s._pending_fetch_queue_count,
            pt_icache_req_valid=False,
            pt_new_predicted_branch=False,
            pt_icache_req_vaddr=0,
            pt_icache_req_txn_id=0,
            pt_ftq_pop_req=False,
            pt_ftq_peek_advance=False,
            pt_dyninsts=[],
            pt_status_change=False,
            pt_activity=False,
        )

        # Phase 1: _check_signals_and_update is called by _tick_dispatch
        # before this method.  status_changed is tracked via _pending_status
        # vs _status comparison in Phase 3.

        # Phase 2: Fetch if in appropriate state
        # Spec reference: Section 2.4 Fetch Loop, Section 2.8
        # Use _pending_status since _check_signals_and_update may have
        # changed the effective status for this cycle (e.g. drain stall)
        if s._pending_status in (
            FetchStatus.Running,
            FetchStatus.IcacheAccessComplete,
        ):
            # ADR-0052 D13: there is no FTQ head to gate on, because Fetch holds
            # no copy of the queue.  The equivalent stall is inside `_fetch`: no
            # settled stage means no FT boundary, and a walk without a boundary
            # would emit instructions with `is_exit=0`/`ptgt=0` -- a fabricated
            # fall-through the pipeline later has to squash.  `_ensure_ab0` is that
            # test now, and it is the same law with one fewer state.
            s._fetch(tick_req)

        # Phase 3: Build final response
        resp = s._pending_resp
        resp.pt_new_fetch_status = s._pending_status.value
        # ADR-0052 D16: computed from the pointer the walk left, not from stored state.
        resp.pt_new_pc = s.get_pc()
        resp.pt_new_fetch_offset = s.get_fetch_offset()
        resp.pt_new_fetch_buffer_valid = s._pending_fetch_buf_valid[
            _AB0
        ]
        resp.pt_new_fetch_buffer_pc = s._pending_fetch_buf_pc[
            _AB0
        ]
        resp.pt_new_delayed_commit = s._pending_delayed_commit
        resp.pt_new_interrupt_pending = (
            s._state_interrupt_pending or s._pending_interrupt_pending
        )
        resp.pt_new_fault_pending_valid = s._pending_fault_pending_valid
        resp.pt_new_fault_pending_data = s._pending_fault_pending_data
        resp.pt_new_fetch_queue_size = s._pending_fetch_queue_count

        if s._state_status != s._pending_status:
            resp.pt_status_change = True

        # ADR-0052 D9.2: one requester for the whole front end, driven by the
        # fetch-target cursor.  It runs after the walk so the walk's own state
        # (status, the pointer) is settled, and it is the only writer of the single
        # request slot.  Must run before s._pending_resp is cleared below.
        # ADR-0052 D14 rule 3: THE TWO-SLOT ASSEMBLY PROTOCOL RUNS ONCE PER CYCLE,
        # HERE, unconditionally -- after the walk and after the requester -- because
        # a cycle in which the walk stalled must still fill.  It is the only place a
        # slot changes state and the only place the pair is popped, so a target that
        # the queue has cannot also be a target the assembly still holds.
        # Must run before `s._pending_resp` is cleared below: a fill raises the pop
        # on this cycle's response.
        #
        # Order between the two is not a law (ADR-0052 D15): coverage is the cursor's
        # handshake, not a ledger lookup, so a fill freeing an entry cannot make the
        # requester re-ask a target it just consumed.  An earlier probe toggled this
        # order to test the name-keyed law and is deleted with that law.
        s._request_next_ft(tick_req)
        s._service_stages()

        # Clear per-cycle temporaries
        s._pending_resp = None

        return resp

    # ==================================================================
    # _check_signals_and_update() --- Section 2.11
    # 7-priority chain for backward bus signal processing.
    # Returns True if status changed.
    # ==================================================================

    def _check_signals_and_update(s, tick_req):
        """Process backward bus signals in priority order.

        Spec reference: Section 2.11 Squash Handling.
        7-priority chain (returns True if status changed):
          Priority 1: decode block/unblock -> update stalls.decode
          Priority 2: commit squash -> do_squash(), return
          Priority 3: trap pending -> set TrapPending, return
          Priority 4: decode squash -> do_squash(), return
          Priority 5: drain stall check -> Idle (if not in wait states)
          Priority 6: Squashing -> Running
          Priority 7 removed (ADR-0052 D9.4): there is no FtqWait to recover from.

        Reads from _next_* for same-cycle visibility (e.g. after
        do_squash).  The Squashing -> Running transition (Priority 6)
        reads from _* (committed state) to guarantee the Squashing
        transient persists through at least one @update_ff commit.

        Args:
            tick_req: PerThreadFetchTickReq with current backward bus state.

        Returns:
            True if the status was changed during signal processing.
        """
        # Read from _next_* to include same-cycle changes (e.g. from do_squash)
        old_status = s._pending_status

        # Priority 1: decode block/unblock -> update stalls.decode
        # Spec reference: Section 2.11 Priority 1
        if tick_req.pt_stalls_decode:
            # Decode is blocked --- fetch may need to stall
            pass  # Stall flag is reflected in response; no status change here
        else:
            pass  # Decode unblocked

        # Priority 2: commit squash -> do_squash(), return
        # Commit squash is handled at the FetchCL level which calls
        # do_squash() directly before invoking per-thread tick.

        # Priority 3: trap pending -> set TrapPending, return
        # Spec reference: Section 2.11 Priority 3
        #
        # R1-EXT (2026-09-03, plan-set fencei-v-fetch-p3-trap-squash-ordering,
        # grill-authorized): defer P3 while an in-flight commit-squash
        # transient awaits Priority 6.  Commit delivers a taken trap (incl.
        # return-from-trap / sret) as TWO backward-bus phases: cycle N the
        # trap_pending notification (STEP3 -> set_trap), cycle N+1 the
        # trap-latency squash (GAP-01 -> do_squash sets _pending_status =
        # Squashing + _pending_delayed_commit = True).  P3 firing on the
        # still-held (level) trap_pending in cycle N+1 overwrites the
        # Squashing transient -> TrapPending; Priority 6 (the only
        # delayed_commit consumer, Fetch_Block_Spec Section 3.8 P6 /
        # Section 6.3) then never fires and delayed_commit is stranded
        # forever -- the exact failure class the R1 guard below protects
        # on the P3a side (same-cycle commit squash), hit here from the
        # P3 side (one-cycle-stale trap_pending vs. this cycle's squash).
        # Symptom: rv64ui-v-fence_i (Sv39) livelock at the sret to
        # userstart 0x2a14: the legitimate demand-mapping instruction
        # page fault behind the stranded delayed_commit never surfaces
        # (_surface_faulted_line defers on delayed_commit; Section 3.9
        # "Faults are deferred ... if delayedCommit[tid] is set"), fetch
        # re-requests the faulted line forever.  Defer: do NOT overwrite
        # the status and do NOT consume trap_pending; it fires once P6
        # has resolved the transient.
        if s._state_trap_pending or s._pending_trap_pending:
            if not (
                s._pending_status == FetchStatus.Squashing
                and s._pending_delayed_commit
            ):
                s._pending_status = FetchStatus.TrapPending
                # CL discipline: callee method writes pending_, @update_ff
                # commits the clear to _state_ next cycle. Same-cycle
                # readers of _pending_trap_pending will see False after
                # this clear.
                s._pending_trap_pending = False
                return True
            # P3 DEFERRED (R1-EXT): fall through to P3a..P8; the Squashing
            # transient resolves via P6 next cycle; trap_pending remains
            # asserted (level-held by Commit) so P3 re-fires after it.

        # Priority 3a: TrapPending -> Running (when trap_pending cleared)
        # Spec gap fix (Problem 7a, 2026-08-07): Fetch Block Spec Section 3.8
        # did not define TrapPending as a source state for -> Running.
        # Without this, Fetch stays in TrapPending forever when commit's
        # trap cycle re-asserts trap_pending.
        #
        # R1 (2026-08-14, plan-set rv64vv): yield to a SAME-CYCLE commit
        # squash.  do_squash (called by FetchCL before this tick) sets
        # _pending_status = Squashing + _pending_delayed_commit = True; P3a
        # firing on the STALE committed _state_status == TrapPending would
        # consume the Squashing transient and strand delayed_commit forever.
        # Fetch_Block_Spec Section 6.3: "TrapPending | Commit squash |
        # Squashing -- New squash overrides".  Stay Squashing one cycle;
        # Priority 6 fires next cycle and clears delayed_commit.
        if s._state_status == FetchStatus.TrapPending:
            if s._pending_status != FetchStatus.Squashing:
                # (pt_stalls_drain gate removed 2026-10-01 — flag was
                # always False; see LSQ_Block_Spec.md §1.3 removal note.)
                s._pending_status = FetchStatus.Running
                return True

        # Priority 4: decode squash -> do_squash(), return
        # Decode squash is also handled at the FetchCL level.

        # Priority 6: Squashing -> Running
        # Spec reference: Section 2.11 Priority 6
        # Must gate on _* (committed state) to guarantee the Squashing
        # transient persists through at least one @update_ff commit.
        # Using _pending_status would allow do_squash + tick in the same
        # cycle to skip Squashing entirely.
        if s._state_status == FetchStatus.Squashing:
            # (pt_stalls_drain gate removed 2026-10-01 — flag was always
            # False; see LSQ_Block_Spec.md §1.3 removal note.)
            s._pending_status = FetchStatus.Running
            # Clear delayedCommit when leaving Squashing (Section 2.11)
            if s._state_status == FetchStatus.Squashing:
                s._pending_delayed_commit = False
            return True

        # Priority 8: Idle -> Running (if the queue has an entry to work on)
        # Spec reference: Section 2.11 — target availability starts fetch.  ADR-0052
        # D13: the availability signal Fetch can see is the cursor, which is the only
        # queue read it has left.
        if s._pending_status == FetchStatus.Idle:
            if tick_req.pt_ftq_peek_valid:
                s._pending_status = FetchStatus.Running
                return True

        return s._pending_status != old_status

    # ==================================================================
    # do_squash() --- Section 2.11
    # Writes to _pending_* variables; @update_ff commits to _*.
    # ==================================================================

    def do_squash(s, new_pc):
        """Squash the fetch pipeline and redirect to new_pc.

        Spec reference: Section 2.11 Squash Handling.
        Called by FetchCL when a commit or decode squash is signalled.
        Forces BOTH assemble stages empty with their whole payload (D14 rule 1: only `do_squash`
        does this directly).
        ADR-0052 D16: the squash carries a PC, and Fetch no longer keeps one.  The
        redirected path is the queue's next presented target (BAC moved its own front when
        it predicted taken, and Commit's redirect moves it for a trap), and the fill of
        `_AB0` with that target SEATS the pointer at the target's own first granule — which
        is why the pointer goes to `-1` here instead of to `new_pc`.
        ADR-0052 D17: a squash is also the ONLY thing outside the reset that clears the
        assembly seal — the trap a synchronous fetch fault provokes is what un-seals it.
        Writes to _pending_* variables (_pending_ptr, _pending_assembly_sealed,
        _pending_status, _pending_delayed_commit,
        _pending_fetch_buf_*, _pending_fault_pending_*) plus
        _icache_buf_squash(); @update_ff commits to _* at cycle end.

        Args:
            new_pc: The new PC to redirect fetch to.  Fetch does not store it: the
                re-anchored target names the position (D16).
        """
        s._pending_ptr = -1
        s._pending_assembly_sealed = False
        s._pending_status = FetchStatus.Squashing
        _fq_next_clear(s)
        s._pending_delayed_commit = True
        # ADR-0052 D14 rule 1/2: `do_squash` is the ONLY site outside the clock-edge
        # commit and `_service_stages` that forces a slot to `E`, and it forces BOTH.
        # An `E` slot holds no valid information, so the whole view goes -- bytes and
        # window included, not just the stamp and the valid bit.  The `C` flags are
        # per-cycle and are cleared at the top of the next tick, and a squash that
        # also cleared them would be indistinguishable from this one.
        s._pending_fetch_buf_valid = [False, False]
        s._pending_fetch_buf_ft = [None, None]
        s._pending_fetch_buf = [0, 0]
        s._pending_fetch_buf_pc = [0, 0]
        s._pending_fetch_buf_fault = [0, 0]
        s._pending_fetch_buf_fault_addr = [0, 0]
        # Q31(b): full descriptor tails of a deferred fetch fault.
        s._pending_fetch_buf_fault_addr2 = [0, 0]
        s._pending_fetch_buf_fault_inst = [0, 0]
        s._pending_fault_pending_valid = False
        s._pending_fault_pending_data = 0
        s._pending_fault_pending_data_addr = 0
        # Q31(b): full descriptor tails of the deferred fault.
        s._pending_fault_pending_data_addr2 = 0
        s._pending_fault_pending_data_inst = 0
        # ADR-0052 D9.4: both stages go, `_AB1` with them. Its bytes belong to the
        # successor of a target that no longer exists, and the redirected path's next
        # fetch target is not that one — a stage that survives a squash is a byte
        # source for a path the squash just abandoned.
        # Squash I-cache linked buffer entries
        s._icache_buf_squash()
        # ADR-0052 D9.2 rule (i): the ledger is destroyed, so the cursor that walks it
        # goes back to the target the walk stands on.
        s._pending_peek_rearm_raise = True

    # ==================================================================
    # _fetch() --- Section 2.4, 2.8
    # Instruction extraction loop (simplified for RISC-V).
    # ==================================================================

    def _fetch(s, tick_req):
        """Instruction extraction loop.

        Spec reference: Section 2.4 Fetch Loop, Section 2.8 Per-Thread Fetch.
        Simplified for RISC-V: fixed 4-byte instructions, no macro-ops,
        no micro-op ROM, no variable-width.
        Walks the assemble stage the POINTER names (ADR-0052 D16), guided by the target's
        stated terminal, and completes a boundary-crossing instruction from both stages in
        one cycle -- no merge, no carry.  There is no jump anywhere in it: a fetch target's
        terminal says the target is finished, and the next target in the queue IS the
        predicted path.

        Reads from _next_* for same-cycle visibility.

        Args:
            tick_req: PerThreadFetchTickReq with current per-thread state.
        """
        # FETCH-N1: IcacheAccessComplete resolves to Running at next cycle
        # boundary (Section 5.1, single-phase FSM update).
        # Fall through to instruction extraction — the shadow buffer was
        # populated by _process_cache_completion in the same @update_once.

        if s._pending_status == FetchStatus.IcacheAccessComplete:
            s._pending_status = FetchStatus.Running
            # Fall through to instruction extraction

        # Only fetch in Running state
        if s._pending_status != FetchStatus.Running:
            return

        # Check for pending fault from previous I-cache response
        # Spec reference: Section 2.3 Fault Deferral
        # Only emit if not delayed_commit AND fetch queue has capacity
        if (
            s._pending_fault_pending_valid
            and not s._pending_delayed_commit
            and s._pending_fetch_queue_count < s._cfg_fetch_queue_size
        ):
            # ADR-0052 D13: the deferred fault belongs to the stage that surfaced
            # it, so its fetch-target facts come off that stage's own stamp --
            # there is no head latch to read, and this site runs before the walk
            # has settled one.
            # ADR-0052 D14 rule 2: a fault DynInst retired from a slot finishes
            # with that slot's target just as an emitted instruction does, so the
            # slot is USED, not forced empty.  Freeing it is `_service_stages`'s
            # business at the end of the cycle.
            # ADR-0052 D16: the fault's PC is a DESCRIPTION of the assembly position,
            # computed from the pointer; it is DynInst data, not a decision.
            # ADR-0052 D17: delivering a synchronous fault DynInst is an exit, so this
            # arm seals the assembly — and it is also the arm that must run WHILE sealed,
            # because it is the only way the held fault ever leaves (the seal is raised
            # here for the cycles after this one, and the walk below is what it stops).
            fault_pc = s.get_pc()
            # P13 (F1 class-table rule; RISC-V priv §3.1.17/§4.3.1): the
            # deferred/parked fault applies the same tval stamp rule at
            # delivery — fault_addr (mtval/stval) is the faulting fetch
            # access VA = max(inst_pc, faulted window base), with the parked
            # window VA the fault identity (as at the surfacing helper).
            fault_inst = s.build_inst(
                pc=fault_pc,
                next_pc=fault_pc + s._cfg_inst_size,
                fault=s._pending_fault_pending_data,
                fault_addr=max(
                    fault_pc, s._pending_fault_pending_data_addr
                ),
                fault_addr2=s._pending_fault_pending_data_addr2,
                fault_inst_val=s._pending_fault_pending_data_inst,
                **s._stage_ftq_kwargs(_AB0),
            )
            if s._pending_fetch_buf_valid[_AB0]:
                s._mark_stage_used(_AB0)
            s._pending_fault_pending_valid = False
            s._pending_assembly_sealed = True
            s._pending_resp.pt_activity = True
            return

        # Check for pending interrupt (unless delayed_commit)
        # Spec reference: Section 2.11 Priority 3
        if (
            s._state_interrupt_pending or s._pending_interrupt_pending
        ) and not s._pending_delayed_commit:
            s._pending_status = FetchStatus.TrapPending
            return

        # ADR-0052 D13: THE STAGE IS THE ONLY HEAD VIEW FETCH HAS.  There is no
        # cached FTQ head in Fetch and no head field on the tick request: the stamp
        # that filled `_AB0` names the fetch target the walk assembles, because it
        # was created when that target was REQUESTED and travelled into the stage
        # with the entry's bytes.  So the stage settles FIRST and every FT boundary,
        # exit test and attribution below reads the stamp it settled on.
        #
        # ADR-0052 D14 rule 3: THE WALK NO LONGER FILLS ANYTHING.  A slot that is empty
        # is a STALL: the cycle ends with no status written, and the fill that would have
        # ended the stall happens at the end of this same cycle in `_service_stages`,
        # which runs whether or not the walk did.  Filling the stage IS the pair pop:
        # taking the ledger's FIFO head frees its entry and asks the FTQ to free the
        # queue entry that names the same target, in the same cycle, and the assembly
        # that follows consumes a stage and touches the queue never again.
        #
        # ADR-0052 D16 replaces the two range judgements that used to sit behind this
        # gate (a PC BELOW the staged target and a PC that has run PAST its end) with the
        # seating law: `_ensure_ab0` no longer asks whether the staged target serves an
        # address, because the assembly's position IS the pointer and the pointer is
        # seated by the stage motion that changes `_AB0`'s identity.  Where the old law
        # re-derived a boundary from `end_pc`, the walk now reads the terminal the
        # producer STATED (`term_slot`).
        # ADR-0052 D17: the seal also answers here — a sealed thread has a valid staged
        # target and assembles nothing, exactly as the address arm made it stall.
        if not s._ensure_ab0():
            return

        # Inner loop: extract up to fetch_width instructions
        # Spec reference: Section 2.4 Fetch Loop
        # Bounded iteration by fetch_width (compile-time constant) for
        # RTL convertibility.
        # Global fetchWidth budget (Section 2.8): numInst is a global
        # counter; fetchWidth is a total per-cycle budget, not per-thread
        remaining_budget = s._cfg_fetch_width - tick_req.pt_num_inst
        if remaining_budget <= 0:
            return
        insts_fetched = 0

        for _ in range(s._cfg_fetch_width):
            if insts_fetched >= remaining_budget:
                break
            # Check fetch queue capacity
            if s._pending_fetch_queue_count >= s._cfg_fetch_queue_size:
                break

            # Check decode stall (back-pressure)
            if tick_req.pt_stalls_decode:
                break

            # ADR-0052 D16: THE WALK'S BOUND IS THE STATED TERMINAL, not an address.
            # `term_slot` is the last granule of the target as its producer stated it
            # (ADR-0052 D16), and it is <= the window's last granule, so this one test
            # covers both of the old loop's bounds: `current_pc >= end_pc` and the
            # pass-over of the window edge (`byte_off >= cfg_fetch_window`) that used to
            # sit inside the body.  The pointer naming the OTHER stage means the assembly
            # has walked off the target `_AB0` holds; that is the pass-over, and D14 rule
            # 2 says a pass-over MARKS THE SLOT USED so the cycle's fill may replace it.
            granule = s._pending_ptr % s._cfg_window_granules
            active = s._pending_ptr // s._cfg_window_granules
            if active != _AB0 or granule > s._pending_stamp_term_slot:
                s._mark_stage_used(_AB0)
                break

            # ADR-0052 D16: the address of the position is a DESCRIPTION computed from
            # the pointer — `_pending_fetch_buf_pc[stage] + granule bytes * 2` — never
            # stored state and never a decision.
            current_pc = (
                s._pending_fetch_buf_pc[active]
                + s._cfg_granule_bytes * granule
            )
            byte_off = s._cfg_granule_bytes * granule

            # Plan-set 2026-08-13 mi-mafetch GRILL DECISION 3: IALIGN=32
            # fetch check. When misa.C == 0 (RVC disabled, IALIGN=32), a
            # fetch to a 2-mod-4 PC is the instruction-address-misaligned
            # fault (mcause=0) — the model must NOT decode a 2-byte
            # instruction there (Fetch_Block_Spec §2.5 minInstSize now
            # depends on misa.C). Inject a fault DynInst at the misaligned
            # PC. The branch-target variant is raised at the FUPool (mepc =
            # branch PC); this check catches sequential/redirected fetches
            # that REACH the misaligned PC before the branch's fault squashes.
            # The fault DynInst flows through the existing fd_inst_fault path
            # (fd_inst_fault != 0 prevents True-NOP elimination). tick_req.
            # pt_misa_c is fed by FetchCL from the CSRFile (default 1 = C set).
            if (current_pc & 0x3) == 0x2 and getattr(
                tick_req, "pt_misa_c", 1
            ) == 0:
                s.build_inst(
                    pc=current_pc,
                    next_pc=current_pc + 4,
                    fault=RiscvISA.FAULT_TYPE_MISALIGNED_FETCH,
                    stamp_is_branch=s._pending_stamp_is_branch,
                    stamp_term_kind=s._pending_stamp_term_kind,
                    stamp_term_slot=s._pending_stamp_term_slot,
                    stamp_pred_target=s._pending_stamp_pred_target,
                    stamp_bb_idx=s._pending_stamp_bb_idx,
                    stamp_window_base=s._pending_stamp_window_base,
                    stamp_slots_valid=s._pending_stamp_slots_valid,
                )
                insts_fetched += 1
                s._pending_resp.pt_activity = True
                # ADR-0052 D17 applies to this arm too: a synchronous fault is
                # an EXIT.  A 2-mod-4 PC advances by 4 to another 2-mod-4 PC,
                # so without the seal this arm emits one fault DynInst per
                # cycle until the FT's range runs out.  Only the squash the
                # trap provokes may un-seal the assembly.
                s._pending_status = FetchStatus.TrapPending
                s._pending_assembly_sealed = True
                # The fault DynInst is the instruction at this position and the walk
                # stops here; the position still moves past it, as the old post-loop
                # commit of `current_pc + 4` did.
                s._pending_ptr += (
                    s._cfg_inst_size // s._cfg_granule_bytes
                )
                break
            hw = (s._pending_fetch_buf[active] >> (byte_off * 8)) & 0xFFFF
            inst_size = 2 if (hw & 0x3) != 0x3 else 4

            # P2 (within-line fetch-fault surfacing, Fetch_Block_Spec §3.9):
            # the ACTIVE fetch line carries a translation fault (ADR0018
            # line attribution).  Surface it on the FIRST instruction fetched
            # from this line, then stop the fetch loop for the line — one
            # fault DynInst per faulted-line encounter, NOT one per
            # instruction.  fault_addr (mtval) is the faulting fetch access
            # VA = max(inst_pc, faulted window base) — for within-window
            # entry that is the surfaced instruction's PC (F1 class-table
            # rule; RISC-V priv §3.1.17/§4.3.1), stamped in
            # _surface_faulted_line.  The window VA stays the fault identity
            # in the buffer entry (used by that max() and by the straddle
            # case).  ADR0018's straddle-surfacing (_complete_straddle below)
            # is kept for the mapped-line-last-instruction case and still
            # stamps the faulted window base = the tail parcel VA.
            _f = s._surface_faulted_line(current_pc, inst_size, active)
            if _f:
                if _f == "surfaced":
                    insts_fetched += 1
                    s._pending_resp.pt_activity = True
                    s._pending_status = FetchStatus.TrapPending
                    # ADR-0052 D17: a synchronous fault DynInst is an EXIT.  The cycle
                    # that surfaces one seals the thread, so no later cycle can seat the
                    # pointer on the stale, also-faulted successor window; only the
                    # squash the trap provokes un-seals the assembly.  This
                    # replaces the address comparison (`_pending_pc <
                    # ft.start_pc`) that used to be the only thing stopping that
                    # assembly, and it is why the seal is its own flag: Priority
                    # 3a releases `TrapPending -> Running` next cycle.
                    s._pending_assembly_sealed = True
                break

            # ADR-0052 D9.4 — THE STRADDLE, COMPLETED IN THIS CYCLE.
            #
            # An FT's endpoints are 2-byte granules, so the only way an instruction
            # overruns its fetch target is a 32-bit instruction at the window's LAST
            # granule: its LAST 2 bytes — its key, and so its BTB record, its BB row and
            # its prediction — are the SUCCESSOR's first granule (BAC v2 §0.2(7)). It is
            # therefore the successor's instruction, and it is assembled HERE, from
            # `_AB1`, in the predecessor's cycle: the tail is a byte, not a path, and the
            # stage that holds it was named for its target at request time (ADR-0052 D9).
            # This is what the FT carry existed to defer by one cycle.
            #
            # Attribution comes from `_AB1`'s stamp, and this is the one place a stage's
            # own row is authoritative: a queued target cannot be re-formed before its
            # predecessor is released, so `_AB1`'s generation IS the successor the queue
            # is about to become.
            #
            # ADR-0052 D16: the trigger is POSITIONAL — the head is the target's LAST
            # granule, so its key is the granule the target does not claim, which is what
            # makes the instruction the successor's — not `current_pc + 2 == end_pc`.
            # `granule == term_slot` is the stated-terminal form of that law: the tail is
            # still checked against the successor's stamp (`_complete_straddle`), because
            # it is a byte the successor's stage has to actually hold at its own frame's
            # first granule.  For a terminal-less FT, whose `term_slot` IS the window's
            # last granule (BAC's own end-of-FT law), it is exactly "the window's last
            # granule"; for a taken exit the walk steps over the terminal's key granule
            # and never tests it, which is why the two forms agree on every target BAC
            # can produce and this one also refuses a hand-made mid-window overrun.
            if inst_size == 4 and granule == s._pending_stamp_term_slot:
                if not (
                    insts_fetched < remaining_budget
                    and s._pending_fetch_queue_count
                    < s._cfg_fetch_queue_size
                ):
                    # No room for the completed instruction. Do NOT emit half of it
                    # and do NOT release the target: the boundary is re-reached next
                    # cycle with the predecessor still in place.
                    break
                if not s._complete_straddle(current_pc, hw):
                    # The successor's first granule is not in hand: a WAIT, never a
                    # guess and never a mis-attribution.
                    break
                insts_fetched += 1
                s._pending_resp.pt_activity = True
                # `_complete_straddle` finished with the predecessor's target and seated
                # the pointer in `_AB1` at its second granule (its first is the
                # instruction just emitted).  It does NOT shift `_AB1` into `_AB0` --
                # that is the end-of-cycle protocol's decision (D14 rule 3), and the
                # pointer it just seated is what the shift translates.
                break

            next_pc = current_pc + inst_size

            # Create DynInst via build_inst()
            # Spec reference: Section 2.5 DynInst Creation
            # ADR-0052 D16: `pc`/`next_pc` are DynInst DATA (fd_inst_pc for Decode, the
            # BPU and the resolver), computed from the pointer, not read from state.
            s.build_inst(
                pc=current_pc,
                next_pc=next_pc,
                stamp_is_branch=s._pending_stamp_is_branch,
                stamp_term_kind=s._pending_stamp_term_kind,
                stamp_term_slot=s._pending_stamp_term_slot,
                stamp_pred_target=s._pending_stamp_pred_target,
                stamp_bb_idx=s._pending_stamp_bb_idx,
                stamp_window_base=s._pending_stamp_window_base,
                stamp_slots_valid=s._pending_stamp_slots_valid,
                machInst=s._extract_inst(current_pc),
                inst_size=inst_size,
            )

            insts_fetched += 1
            s._pending_resp.pt_activity = True

            # ADR-0052 D16/OWNERSHIP: the control-miss site that used to sit here
            # (`inst.fd_inst_pred_taken and not inst.fd_inst_is_branch` -> a Fetch -> BAC
            # resteer, a stage retirement, a discarded ledger and a cursor re-arm) is
            # DELETED, and Decode's Case 1 is its sole owner: it already makes exactly
            # this comparison and resolves it as `_initiate_decode_squash(...,
            # is_branch_mispredict=False)`.  Two owners of one repair is how the front end
            # got two different answers to the same predecode fact; the Fetch half had no
            # causing instruction to anchor its resteer on beyond the DynInst this cycle
            # had already emitted, and it discarded the younger targets BAC was building.
            # THE COST: the early repair this site provided for free is now paid by a
            # decode squash plus the younger work it discards.  It was NOT measurable
            # on the workloads at the time the transfer was made (`fetch_resteer_to_bac`
            # read 0 on all six programs and on the 204 `-p-` tests -- the counter, and
            # the leg it counted, are both deleted now), so this ruling claims an
            # ownership unified, not a cost saved and not a cost paid.  The general
            # catcher is the continuity check
            # (`decode_continuity_squashes`), which is unchanged and want-0.
            #
            # Check predicted branch --- stop fetching after predicted taken
            # Spec reference: Section 2.4 Branch Prediction

            # ADR-0052 D16: the walk ADVANCES THE POINTER.  There is no post-loop
            # commitment of a local PC any more, so there is no `_pending_redirected`
            # flag protecting a deliberate jump from a clobbering commit: the jump is gone
            # with the address it jumped to.
            s._pending_ptr += inst_size // s._cfg_granule_bytes

        # ADR-0052 D16: the pointer is the state; the only thing left to do at the end of
        # the walk is to say so about the target it has finished with.  This is the old
        # post-loop `current_pc >= ftq_end_pc` retire, restated as the pointer having
        # passed the terminal the producer stated (or having left the assembled stage, the
        # window-edge case the deleted pass-over arm used to raise `C` for).  It is
        # reached only after at least one emission, because only an emission advances.
        if insts_fetched > 0:
            if (
                s._pending_ptr // s._cfg_window_granules != _AB0
                or s._pending_ptr > s._pending_stamp_term_slot
            ):
                # Consumed the whole target: retire the stage.  Its pair left the queue
                # and the buffer when the stage was FILLED (D13), so there is no pop
                # here and no wait state to enter; next cycle's `_service_stages` takes
                # the ledger head, which `_AB1` has been viewing all along.
                s._retire_stage()

        s._pending_resp.pt_new_num_inst = insts_fetched

        # Clear per-cycle temporaries
        s._pending_stamp_is_branch = False
        s._pending_stamp_term_kind = int(TermKind.NO_TERMINAL)
        s._pending_stamp_pred_target = 0
        s._pending_stamp_term_slot = -1
        s._pending_stamp_window_base = 0
        s._pending_stamp_slots_valid = 0
        s._pending_stamp_start_pc = 0

    # ==================================================================
    # FT stamps (ADR-0052 D9) --- the FT a prefetch is made FOR
    # ==================================================================

    def _peek_ft_stamp(s, tick_req):
        """The request cursor's FT as a stamp, or None if it names nothing.

        NOT the successor FT: the cursor is a free-running prefetch position and
        may be further ahead (that drift is why ADR-0052 D9 replaced the plan's
        "stamp the straddle from the peek" step).  What it always IS, is the FT
        whose range this cycle's peek request asks for — which is exactly the
        entry being allocated.
        """
        if not tick_req.pt_ftq_peek_valid:
            return None
        return FetchTargetStamp(
            start_pc=tick_req.pt_ftq_peek_start_pc,
            end_pc=tick_req.pt_ftq_peek_end_pc,
            bb_idx=tick_req.pt_ftq_peek_bb_idx,
            window_base=tick_req.pt_ftq_peek_window_base,
            slots_valid=tick_req.pt_ftq_peek_slots_valid,
            pred_target=tick_req.pt_ftq_peek_pred_target,
            is_branch=tick_req.pt_ftq_peek_is_branch,
            term_kind=tick_req.pt_ftq_peek_term_kind,
            term_slot=tick_req.pt_ftq_peek_term_slot,
        )

    # ==================================================================
    # _ensure_ab0() / _service_stages() --- Section 2.2 (the stage laws)
    # ==================================================================

    def _start_slot(s, ft):
        """The granule a fetch target BEGINS on, inside its own window (D16).

        A fetch target's `start_pc` need only be window-aligned by accident (a taken
        exit lands wherever it lands), so the pointer cannot simply be seated at 0.
        `window_base` is what the window-relative frame is keyed on: BAC aligns its own
        request front down to the window with the same expression Fetch's
        `_align_to_buffer` uses, so the stage's byte base and the stamp's window base are
        ONE value — asserted wherever a stamp is seated against a stage.
        """
        return (ft.start_pc - ft.window_base) // s._cfg_granule_bytes

    def _ensure_ab0(s):
        """Is there a staged `_AB0` the assembly may run on at all?  No range judge.

        Spec reference: Section 2.2 (the fetch unit is the fetch target's window since
        ADR-0052 D1).

        ADR-0052 D13 removed the gate that used to sit here: `_stage_names_head`, which
        refused to consume a stage whose stamp did not equal Fetch's copy of the queue's
        head.  There is no copy, so there is nothing to disagree with -- the stage that
        holds the walk's window IS the head view, and the queue was released the moment
        it was filled.

        ADR-0052 D14 rule 3 took the settle/fill role: the walk fills nothing and the
        fill is the only pop, so `_service_stages` owns every slot transition and this
        function only reads what is staged.

        ADR-0052 D16 takes the rest.  The three-way test on
        `start_pc <= _pending_pc < end_pc` -- accept, abandon forward, stall below --
        is DELETED, because it made an address the judge of where the assembly sits.
        The pointer is seated by the stage motion itself (`_load_stage_at` seats a fresh
        `_AB0`, a shift translates a target the assembly has already entered), and the
        walk stops at the terminal the producer STATED.  What is left here is the answer
        to "is there anything to assemble": a valid, stamped `_AB0`, unsealed.  The
        seating of an un-seated pointer on the first cycle the slot becomes valid is the
        same law the fill applies, applied once more so a stage staged without a fill
        (a fixture, a control-path clear) still seats.

        ADR-0052 D17: the seal answers here too, and it is COUNTED
        (`fetch_fault_seal_cycles`) for the same reason `pc_below_stage` was counted --
        a stall with no filling act behind it is a permanent park, and a number is what
        lets a gate tell a fault consequence from a deadlock.

        Returns:
            True if `_AB0` is valid, stamped and unsealed, in which case the walk
            assembles it this cycle; False otherwise -- an empty slot is a STALL (D14
            rule 1: no bypass, no third state) and a sealed one is a STALL for the
            squash to resolve, and either way the caller ends the cycle without writing
            a status.
        """
        # Guard: pending interrupt (unless delayed_commit)
        # Spec reference: Section 2.11 Priority 3
        if (
            s._state_interrupt_pending or s._pending_interrupt_pending
        ) and not s._pending_delayed_commit:
            s._pending_status = FetchStatus.TrapPending
            return False

        if not s._pending_fetch_buf_valid[_AB0]:
            # `E`: the slot holds no valid information, so there is nothing to
            # abandon and nothing to assemble.  The fill that ends the stall is the
            # end of THIS cycle's `_service_stages`, not a walk-side bypass.
            return False
        ft = s._pending_fetch_buf_ft[_AB0]
        if ft is None:
            # A valid stage with no stamp cannot be produced by the machine (every
            # entry is allocated with one, ADR-0052 D9.1); treat it as no view.
            return False

        # ADR-0052 D17: a synchronous fetch fault sealed the thread.  No act of the
        # assembly may seat or move the pointer past this point in the cycle; only the
        # squash the trap provokes lifts the seal.
        if s._pending_assembly_sealed:
            s._pending_perf_fetch_fault_seal += 1
            return False

        if s._pending_ptr < 0:
            # ADR-0052 D16: un-seated means the walk stands on nothing, so it stands on
            # the staged target's own first granule.
            s._pending_ptr = s._start_slot(ft)

        s._latch_stage_stamp()
        return True

    def _mark_stage_used(s, stage):
        """D14 rule 1/2: THIS cycle's assembly finished with `stage`'s target.

        The only legal ways that happen are the walk reaching the target's stated
        terminal, the pointer passing out of the assembled stage (the window edge), a
        fault DynInst retired from the slot, and the straddle completing a look-ahead's
        target.  `C` is combinational -- it is raised here, read by `_service_stages` in
        the same cycle and cleared at the top of every tick -- so a slot abandoned
        without it would stay `V`, the fill conditions would then refuse a fresh `_AB0`,
        and the target's claim (already popped at its fill) could never be re-formed:
        recovery would depend on a squash arriving.
        """
        s._pending_ab_used[stage] = True

    def _retire_stage(s):
        """The consumed target is DONE with: mark `_AB0` used.  There is no pop.

        ADR-0052 D13 (ruling 3) put the pop -- the prefetch entry and the FTQ entry
        that names the same target going together -- at the FILL, so consumption was
        already stage motion.  ADR-0052 D14 rule 1 says what that motion is: NOT an
        invalidation.  The slot's stored state stays `V` for the whole of this cycle,
        and the clock edge turns `V and C` into `E` only if no fill or shift lands in
        it, which is what lets one cycle both retire a target and stage its
        successor.  Only `do_squash` forces a slot to `E` directly.

        `_AB1` is a slot like any other: it holds the successor, whose pair already
        went at ITS fill, and whether it moves to `_AB0`, is replaced or is freed is
        the case table's decision in `_service_stages`, not this function's.
        """
        s._mark_stage_used(_AB0)


    def _latch_stage_stamp(s):
        """Latch `_AB0`'s stamp into the `_pending_ftq_*` view the walk reads.

        ADR-0052 D13: this is Fetch's ONLY head view.  The fields keep their
        historical names because every FT-boundary, exit and attribution site in
        `_fetch` already reads them; what changed is the source -- the stamp that
        filled the stage, created when the target was requested (ADR-0052 D9.1),
        instead of a copy of the FTQ's head register pushed to Fetch one cycle
        after the fact.
        """
        ft = s._pending_fetch_buf_ft[_AB0]
        s._pending_stamp_start_pc = ft.start_pc
        s._pending_stamp_end_pc = ft.end_pc
        s._pending_stamp_bb_idx = ft.bb_idx
        s._pending_stamp_window_base = ft.window_base
        s._pending_stamp_slots_valid = ft.slots_valid
        s._pending_stamp_pred_target = ft.pred_target
        s._pending_stamp_is_branch = ft.is_branch
        s._pending_stamp_term_kind = ft.term_kind
        s._pending_stamp_term_slot = ft.term_slot


    def _stage_ftq_kwargs(s, stage):
        """A stage's stamp as `build_inst`'s fetch-target arguments.

        Used by the sites that must attribute an instruction to a stage WITHOUT
        settling the walk first -- the deferred-fault path, which runs before
        `_ensure_ab0` because a synchronous fault outranks an asynchronous
        interrupt and the order is older than this comment.
        """
        ft = s._pending_fetch_buf_ft[stage]
        if ft is None:
            return {
                "stamp_is_branch": False,
                "stamp_term_kind": int(TermKind.NO_TERMINAL),
                "stamp_term_slot": -1,
                "stamp_pred_target": 0,
                "stamp_bb_idx": None,
                "stamp_window_base": 0,
                "stamp_slots_valid": 0,
            }
        # ADR-0052 D16: the deferred-fault DynInst carries NO terminal-ness.  Before
        # this step it could not have any either: `ftq_end_pc` was never passed here,
        # so `is_exit` was False and `pred_taken` therefore False whatever
        # `branch_taken` said.  A fault is a trap, not a redirect, and the
        # {pred_taken, pred_pc} pair it must not invent is the pair the
        # prediction-record law forbids -- stating that with an inert kind/slot is the
        # same law, no longer an accident of a missing argument.
        return {
            "stamp_is_branch": ft.is_branch,
            "stamp_term_kind": int(TermKind.NO_TERMINAL),
            "stamp_term_slot": -1,
            "stamp_pred_target": ft.pred_target,
            "stamp_bb_idx": ft.bb_idx,
            "stamp_window_base": ft.window_base,
            "stamp_slots_valid": ft.slots_valid,
        }


    def _service_stages(s):
        """ADR-0052 D14 rule 3: the two-slot assembly protocol, ONCE per cycle.

        This is the only place a slot changes state and the only place the pair is
        popped.  It runs at the END of `tick()`, unconditionally -- after the walk and
        after `_request_next_ft` -- because a cycle in which the walk stalled (no
        bytes, decode stalled, no queue room) must still fill.  Its inputs are the
        CYCLE-ENTRY slot states, which is what `_pending_fetch_buf_valid` still holds
        here because the walk writes it no longer (D14 rule 1: only a fill, a shift,
        `do_squash`, the reset and the control-path clears touch it), and this cycle's
        combinational `C` flags.

        The three conditions, and the case table they satisfy:

        | AB0        | AB1        | fill AB0 | fill AB1 | shift | pops |
        |------------|------------|----------|----------|-------|------|
        | V, unused  | V          | no       | no       | no    | 0    |
        | V, unused  | E          | no       | yes      | no    | 1    |
        | C          | V, unused  | no       | yes      | yes   | 1    |
        | C          | E          | yes      | no       | no    | 1    |
        | C          | C          | yes      | no       | no    | 1    |
        | E          | V          | yes      | no       | no    | 1    |
        | E          | E          | yes      | no       | no    | 1    |

        At most one FILL fires per cycle and the fills are mutually exclusive, so one
        pop per cycle is a consequence of the conditions, not a budget added on top
        (a shift moves a target that already paid its pop at its own fill).
        """
        v0 = s._pending_fetch_buf_valid[_AB0]
        v1 = s._pending_fetch_buf_valid[_AB1]
        # ANALYZER probe: the CYCLE-ENTRY stamps, captured before any act below.
        # `C` is only meaningful on a valid slot; an `E` slot has no target to be used.
        c0 = v0 and s._pending_ab_used[_AB0]
        c1 = v1 and s._pending_ab_used[_AB1]

        shift = (not v0 or c0) and (v1 and not c1)
        fill_ab0 = (not v0) or (c0 and (not v1 or c1))
        fill_ab1 = v0 and ((c0 and v1 and not c1) or ((not c0) and (not v1)))

        # The `E | V` row prescribes `fill AB0` and NO shift.  The two conditions
        # overlap only there, and the ruling declares that ENTRY state unreachable
        # ("`AB0=E, AB1=V` is reachable only from `AB0=C, AB1=V`, where the shift
        # fires in the same cycle"), so the row is a precedence between two readings
        # of an unreachable case, not a behaviour of the machine: the fill takes the
        # slot rather than one cycle writing it twice.
        if fill_ab0:
            shift = False
        # D14 rule 3's exclusivity, asserted rather than commented.
        assert not (fill_ab0 and fill_ab1), (
            "D14: two fills in one cycle -- the case table's conditions are not "
            f"exclusive (ab0 valid={v0} used={c0}, ab1 valid={v1} used={c1})"
        )

        landed0 = False
        landed1 = False
        if shift:
            # The look-ahead's pair went when it was filled into `_AB1`, so moving it
            # into `_AB0` pops nothing.
            s._copy_stage(_AB1, _AB0)
            # ADR-0052 D16, the seating law's second half: a shift of the pointer's
            # stage translates the position by ONE stage and nothing else -- but only if
            # the assembly had already ENTERED `_AB1`, which is exactly the straddle
            # handover (the successor's first granule was consumed as the straddle's
            # tail, and the granule index is window-relative, so it survives the move).
            # Otherwise the shifted target is FRESH content for the assembly: `_AB0`'s
            # identity changed, so the pointer seats on its own first granule.  Plain
            # `ptr -= granules` would be wrong in general: the ordinary case has the
            # pointer in the low half, where subtracting gives a negative.
            if s._pending_ptr >= s._cfg_window_granules:
                s._pending_ptr -= s._cfg_window_granules
            elif s._pending_ptr >= 0:
                s._pending_ptr = s._start_slot(
                    s._pending_fetch_buf_ft[_AB0]
                )
            landed0 = True
        if fill_ab0:
            landed0 = s._load_stage_at(_AB0)
        if fill_ab1:
            landed1 = s._load_stage_at(_AB1)

        # `V -> E` when the slot was used this cycle and nothing landed in it.  A
        # used slot whose fill found no bytes yet still goes empty: its target is
        # finished with, and the claim left the queue at its fill.
        if c0 and not landed0:
            s._invalidate_stage(_AB0)
        if c1 and not landed1:
            s._invalidate_stage(_AB1)


    def _copy_stage(s, src, dst):
        """Move a slot's whole view from `src` to `dst`: a register copy, no pop.

        The bytes, the window they were fetched for, the fault they carry and the
        stamp that names the target all travel together, because a slot is a fetch
        target and not a window of bytes: the stamp is the only thing that later says
        which target these bytes are (ADR-0052 D9).

        It is a MOVE, so the source is emptied (ADR-0052 D14 rule 1). Leaving it valid
        put one fetch target in two slots -- measured 7 times on `median` as
        `shift=1, f1=0`, where the refill after the shift found nothing to land on --
        and the next overwrite of that slot would then discard a live claim while its
        pop had already been paid.
        """
        s._pending_fetch_buf[dst] = s._pending_fetch_buf[src]
        s._pending_fetch_buf_pc[dst] = s._pending_fetch_buf_pc[src]
        s._pending_fetch_buf_ft[dst] = s._pending_fetch_buf_ft[src]
        s._pending_fetch_buf_fault[dst] = s._pending_fetch_buf_fault[src]
        s._pending_fetch_buf_fault_addr[dst] = s._pending_fetch_buf_fault_addr[
            src
        ]
        s._pending_fetch_buf_fault_addr2[dst] = s._pending_fetch_buf_fault_addr2[
            src
        ]
        s._pending_fetch_buf_fault_inst[dst] = s._pending_fetch_buf_fault_inst[
            src
        ]
        s._pending_fetch_buf_valid[dst] = True
        s._invalidate_stage(src)

    def _invalidate_stage(s, stage):
        """Make a slot `E`: an empty slot holds no valid information (D14 rule 1).

        Every field goes, bytes and window included, so nothing downstream can read a
        target out of a slot the protocol has emptied.  Only `_service_stages`,
        `do_squash`, the reset and the control-path clears reach this.
        """
        s._pending_fetch_buf_valid[stage] = False
        s._pending_fetch_buf_ft[stage] = None
        s._pending_fetch_buf[stage] = 0
        s._pending_fetch_buf_pc[stage] = 0
        s._pending_fetch_buf_fault[stage] = 0
        s._pending_fetch_buf_fault_addr[stage] = 0
        s._pending_fetch_buf_fault_addr2[stage] = 0
        s._pending_fetch_buf_fault_inst[stage] = 0

    def _process_cache_completion(s, icache_resp):
        """Process I-cache response.

        Spec reference: Section 2.2 Cache Line Fetch.
        ADR-0052 D9: the response marks the prefetch-buffer entry its txn_id
        names, and ONLY that entry.  It reaches a fetch stage when the entry is
        at the head of the FIFO, which is what `delivered` below reports; data
        and faults therefore travel the same path.
        Faults come from icache_resp_fault (ITLB handled by I-cache).

        Reads from _next_* for same-cycle visibility.
        Writes only to _next_*; @update_ff commits to _*.

        Args:
            icache_resp: ICacheToFetchResp with cache line data.
        """
        # Stale check: txn_id must match an outstanding request
        # (Section 2.2 step 4)
        if hasattr(icache_resp, "icache_resp_txn_id"):
            txn_id = icache_resp.icache_resp_txn_id
        elif hasattr(icache_resp, "icache_resp_req_id"):
            txn_id = icache_resp.icache_resp_req_id
        else:
            txn_id = None

        idx = s._icache_buf_find_by_txn_id(txn_id)
        if idx == 0:
            return

        # Discarded-drain squash (plan-set 2026-08-28, v3.1): a stale
        # response routed to a Discarded (old-chain draining) entry is
        # consumed to FREE it — it must NOT deliver data to the shadow
        # fetchBuf, must NOT create a fault DynInst, and must NOT
        # transition the new chain.  The entry frees on its response and
        # the draining chain advances independently of the new head.
        if s._pending_next_icache_buf_state[idx] == _ICacheBufState.Discarded:
            s._icache_free_entry(idx)
            return

        # Check for translation fault from I-cache
        # Spec reference: Section 2.3 Fault Handling (now via I-cache)
        resp_fault = 0
        if hasattr(icache_resp, "icache_resp_fault"):
            resp_fault = icache_resp.icache_resp_fault
        # DECISION 1 (F3): faulting VA for mcause 12 (mtval no longer 0).
        _fault_addr = 0
        if hasattr(icache_resp, "icache_resp_fault_addr"):
            _fault_addr = icache_resp.icache_resp_fault_addr or 0
        # Q31(b): the full descriptor tails (mtval2/mtinst) ride the fetch
        # fault path to the redirect/trap chain (0/0 on older responses).
        _fault_addr2 = 0
        if hasattr(icache_resp, "icache_resp_fault_addr2"):
            _fault_addr2 = icache_resp.icache_resp_fault_addr2 or 0
        _fault_inst_val = 0
        if hasattr(icache_resp, "icache_resp_fault_inst"):
            _fault_inst_val = icache_resp.icache_resp_fault_inst or 0
        if _fault_addr == 0:
            # ADR0018 / Spike parity (Spike translates each insn parcel): the
            # faulting address is the REQUESTED line's VA (e.g. the straddle
            # tail 0x5000), NOT the fetch PC — the trap handler must map THE
            # page containing this line.  Fall back to the assembly position only when
            # the entry has no vaddr (defensive).
            _fault_addr = (
                s._pending_next_icache_buf_vaddr[idx] or s.get_pc()
            )

        if resp_fault != 0:
            # ADR0018 (line-attributed fetch fault): the fault belongs to the
            # LINE, not the current fetch PC.  Deliver the line (all-zero;
            # fetch data is don't-care since the fetch-fault has priority over
            # any decode error) and carry the fault on the buffer entry.  The
            # fetch loop surfaces it only when an instruction actually CROSSES
            # into this faulted line (the last instruction at the end of the
            # previous line that straddles into it).  This stops a speculative
            # peek over-fetch past the end of loaded code from faulting the
            # CURRENT (valid) instruction.
            s._pending_next_icache_buf_fault_addr[idx] = _fault_addr
            s._pending_next_icache_buf_fault_addr2[idx] = _fault_addr2
            s._pending_next_icache_buf_fault_inst[idx] = _fault_inst_val
            s._icache_buf_write_response(idx, 0, resp_fault)
            return

        # No fault --- normal cache line data
        resp_data = None
        if (
            hasattr(icache_resp, "icache_resp_data")
            and icache_resp.icache_resp_data is not None
        ):
            resp_data = icache_resp.icache_resp_data

        # Write response to linked buffer
        recorded = s._icache_buf_write_response(idx, resp_data, resp_fault)
        if not recorded:
            return

        # ADR-0052 D9/D9.3: the response marks ONLY the entry it names, and no stage
        # is touched here.  The direct shadow-buffer write this replaces was
        # order-blind — a response for a later fetch target could clobber the shadow
        # while an earlier one was still outstanding — and the delivery-driven pop it
        # became next made the entry die at arrival, so a target whose bytes were later
        # overwritten in the stage slots was no longer in the ledger at all.
        # `_load_stage_at` is a stage's only writer, and the walk calls it
        # when no stage serves its PC.
        #
        # The status still reports an arrival, because that is what wakes a waiting
        # walk: it is the HEAD's arrival that makes a pop possible, and only then is
        # fetch able to proceed.
        if s._pending_next_icache_buf_head == idx:
            s._pending_status = FetchStatus.IcacheAccessComplete

    def _request_next_ft(s, tick_req):
        """THE fetch-target requester: one target, one entry, one request.

        ADR-0052 D6 made this the only requester, and D9.2 made the cursor advance only
        on a GRANTED allocation.  ADR-0052 D13 (ruling 2) then deleted the other half of
        what it used to read: the requester no longer looks at the FTQ head at all, only
        at the cursor the storage manager owns.

        The head branch had existed for one case -- a target the walk is standing on that
        nothing has asked for -- and the cursor covers it by construction: a squash is
        whole-thread (there is no "squash to an entry"), so the cursor is re-seated by
        `peek_reset` and an unseated cursor IS the head.  Cold start and post-squash
        recovery are therefore the same rule as steady-state prefetch, which is what lets
        Fetch carry no squash position and no head copy.

        THE CURSOR IS NOT THE LEDGER.  It is the POSITION asking proceeds from, and it
        moves forward on a grant or by passing over a target the ledger already covers.
        The ledger is the entry set and NOTHING ELSE (ADR-0052 D10): coverage is a test by
        NAME, never by bytes and never by a stage holding a window.  That still holds with
        the pop moved to the fill, because the cursor is always AHEAD of the fill: it
        names the youngest target asked for, and the stages take targets off the head, so
        a target that has been filled has been passed over cycles ago and is never named
        again.  The in-flight release refusal of ADR-0052 D9.4 -- a name plus a two-cycle
        age -- existed to cover a consumer reading a COPY of what a release had destroyed;
        with no copy there is nothing to refuse, and it is gone.

        The vetoes below stop the REQUEST and leave the cursor where it is, which is the
        whole point: a vetoed target is asked for next cycle, not skipped.
        """
        # Plan-set 2026-10-25 #129: THE PORT'S REFUSAL VETO COMES FIRST.  FetchCL owns
        # the one persistent pending caller-request slot.  While it is occupied, a
        # request raised here would be neither buffered (the slot is full) nor held
        # across the cycle, yet the allocation and the cursor advance would already
        # have happened -- an orphan entry and a skipped target.  So a blocked tick
        # allocates nothing, advances no cursor and raises no request; the SAME
        # presentation is asked for once the slot frees.  It must sit before every
        # other arm, including the squash/rearm logic: a blocked cycle changes no
        # state at all, so those arms lose nothing by waiting a cycle.
        if tick_req.pt_icache_req_blocked:
            return
        # ADR-0052 D9.4: THE SQUASH OUTRANKS THE SAME-CYCLE REQUEST.  `do_squash` clears
        # the ledger AND raises the re-arm flag in this cycle, but the flag only becomes
        # `_state_peek_rearm` at the clock edge, so without this term the requester would
        # run once against a `tick_req` whose peek fields belong to a queue that is
        # already destroyed and append an entry AFTER the clearing -- an orphan ahead of
        # the real successor.
        if s._pending_peek_rearm_raise:
            return
        if s._state_peek_rearm:
            # Back to the head: an unseated cursor peeks the head, so this single rule is
            # both the post-squash re-arm and the cold start.  Nothing may be asked for
            # until the reset has been applied, or the request would be ordered against a
            # chain that is about to be discarded.
            s._pending_resp.pt_ftq_peek_reset = True
            s._pending_peek_rearm_clear = True
            return
        if not tick_req.pt_ftq_peek_valid:
            # NO ENTRY TO POP, NO FILL (ruling 2's form of "no head, no prefetch").  The
            # queue is empty, so there is nothing to ask for and nothing to bound a
            # cursor against.
            # D13-ANALYZER: this label is AMBIGUOUS on its own -- `sm_peek_peek` also
            # returns None when the cursor is PARKED on a NON-empty queue.  The
            # D13PEEK line from ftq_cl prints the queue count and the seat.
            return

        stamp = s._peek_ft_stamp(tick_req)
        if stamp is None:
            return

        # ADR-0052 D15 (user): THE PEEK PORT IS THE HANDSHAKE, AND THE HANDSHAKE IS THE
        # COVERAGE TEST.  A seated cursor IS an unconsumed presentation -- the seat only
        # leaves a node when an advance consumes it -- so nothing here has to ask the
        # ledger whether THIS target was already requested: consumption happens exactly
        # once, atomically with the allocation below.  The by-name test that used to sit
        # here is deleted rather than widened.  Keyed on `end_pc` it matched a DIFFERENT
        # live target that shares that boundary and stepped the cursor past a queue entry
        # that had never been requested -- the `median` stall -- and measured against the
        # probe it was wrong every time it fired: 3/3 step-overs on `add`, 12/12 on
        # `memcpy`, 53/53 on `median`.
        #
        # That atomicity is the whole safety of dropping the test: allocate, request and
        # consume together, or none of them.  A cycle that cannot grant (a veto, or no
        # free ledger slot) leaves the cursor on the node, so the SAME presentation is
        # asked for next cycle -- and it cannot be asked for twice, because asking is what
        # moves the cursor.

        # --- vetoes: stop the REQUEST and leave the cursor where it is. ---
        # A request is never blocked by an outstanding or completed transaction (ADR-0052
        # D9.4): only a thread that cannot USE a new target may not ask for one.
        if s._pending_status in (
            FetchStatus.QuiescePending,
            FetchStatus.TrapPending,
        ):
            return
        # ADR-0052 D16 (#116): the `_pending_resteering` veto that used to sit here
        # is deleted with the flag.  Its only producer was Fetch's control-miss site,
        # and that site is gone -- Decode owns the correction now -- so nothing could
        # set the flag and the veto could only ever read false.  A veto that cannot
        # fire is not a safeguard; it is a claim about a protocol that no longer
        # exists, and the reader it misleads is the next one who assumes the port
        # whose ack it waited for is still there.
        # F-12: the `_pending_resp.pt_icache_req_valid` self-veto is deleted.
        # `_pending_resp` is rebuilt every tick with the flag False, so the veto
        # could only ever read False; the real guards are the blocked-port veto
        # and FetchCL's ledger-slot assert.

        # ADR-0052 D1/D8: the request is the aligned WINDOW the target starts in -- the
        # target's range is Fetch's entire claim -- and two targets naming one window
        # still get two requests and two entries.
        window = s._align_to_buffer(stamp.start_pc)

        # ADR-0052 D9.4: the bound is a FREE SLOT, never a count of what is in flight.
        if s._pending_next_icache_free_list_head == 0:
            # #129 measurement: the ledger, not the port, is the binding limit here.
            s._pending_perf_pdb_full_refusals += 1
            return
        txn_id = s._icache_buf_allocate(window, stamp)
        if txn_id == 0:
            return

        # THE PORT.  The allocated entry's index IS the txn_id, and the response
        # echoes it, so the delivery can only ever mark the entry this request
        # created (ADR-0052 D9.1).
        s._pending_resp.pt_icache_req_valid = True
        s._pending_perf_icache_requests += 1
        s._pending_resp.pt_icache_req_vaddr = window
        s._pending_resp.pt_icache_req_txn_id = txn_id

        # THE CURSOR MOVES ON: it named the target just asked for, and an advance
        # from an unseated cursor seats it on the head's successor -- which is how
        # a cursor that reads the head while unseated (D13 ruling 2) starts walking
        # ahead of the assembly instead of re-asking the head forever.
        s._pending_resp.pt_ftq_peek_advance = True
        s._pending_perf_peek_consumes += 1

    # ==================================================================
    # build_inst() --- Section 2.5
    # Writes to _next_fetch_queue_* (combinational within tick).
    # ==================================================================

    def build_inst(
        s,
        pc,
        next_pc,
        fault=None,
        fault_addr=0,
        fault_addr2=0,
        fault_inst_val=0,
        stamp_is_branch=False,
        stamp_term_kind=int(TermKind.NO_TERMINAL),
        stamp_term_slot=-1,
        stamp_pred_target=0,
        stamp_bb_idx=None,
        stamp_window_base=None,
        stamp_slots_valid=None,
        machInst=None,
        inst_size=4,
    ):
        """Create a DynInst and push it to the fetch queue.

        Spec reference: Section 2.5 DynInst Creation.
        Uses pyisa pre-decode to set instruction properties from the
        raw machine instruction encoding.

        Args:
            pc: Current instruction PC.
            next_pc: Fetch pointer for next instruction (PC + inst_size).
            fault: Fault code (0 if no fault).
            fault_addr: DECISION 1 — faulting VA for a fetch translation
                fault (mcause 12) so mtval is no longer 0 (F3).
            stamp_is_branch: the fetch target's "a BTB record was hit in this
                window" flag (for BTB miss detection). NOT terminal-ness.
            stamp_term_kind / stamp_term_slot: ADR-0052 D16, the target's terminal as
                its producer stated it -- a TermKind and the absolute window slot
                of the target's last granule. Assembly consumes them; it derives
                nothing from an address. `term_slot = -1` = no FT boundary in view,
                which is what a deferred-fault DynInst carries.
            stamp_pred_target: BPU predicted target for the FTQ entry
                (branch target if predicted taken, PC+4 if not-taken,
                0 if no branch). Used as fd_inst_pred_pc.
            stamp_bb_idx: FTQ head entry's bb_idx (the basic-block anchor).
                v2 delta §1.2: EVERY FT carries the index the BPU returned
                for it — the v1 inheritance machinery is deleted — so a
                branch-less FT's index is the OPEN BB's row, and a BB's FTs
                deliberately share one bb_idx. Carried as fd_inst_bb_idx.
            stamp_window_base: FTQ head entry's window_base. With
                stamp_slots_valid it yields the per-instruction v2 facts
                (delta §2.1): `slot = (key - window_base) >> 1`, the ABSOLUTE
                window slot of the instruction's LAST-2-BYTE KEY, and
                `is_member`. None = take the per-cycle latched value
                (_pending_stamp_window_base).
            stamp_slots_valid: FTQ head entry's 16-bit absolute member
                bitmap, bit-for-bit the BPU row's ft_bitmap. None = take
                the per-cycle latched value.
            (There is deliberately no `ftq_end_pc` argument: exit-ness is the
                `term_slot` comparison below, and an address must not become a
                second way of stating the same boundary.)
            machInst: Raw 32-bit instruction encoding from fetch buffer.

        Returns:
            The created DynInstFetchDecode.
        """
        # Pre-decode with pyisa when machInst is available
        is_branch = False
        is_call = False
        is_return = False
        is_uncond = False
        branch_type = 0
        is_nop = False
        can_issue = False
        num_srcs = 0
        num_dests = 0
        op_class = 0

        if machInst is not None and machInst != 0:
            try:
                # Per-field decoders: opClass (Spec Section 2.5), register counts
                # These share the decode tree but avoid creating a full instruction object.
                # In hardware, each per-field decoder extracts only the specific bits needed.
                op_class_str = decode_opClass(machInst)
                op_class = _OPCLASS_MAP.get(op_class_str, 0)
                num_srcs = decode_numSrcRegs(machInst)
                num_dests = decode_numDestRegs(machInst)
                is_nop = op_class_str == "No_OpClass"
                can_issue = num_srcs == 0

                # Per-field: branch flags via decode_branch_flag (Phase 2b)
                # Returns all 7 branch flags in one decode-tree traversal,
                # avoiding full instruction object construction.
                flags = decode_branch_flag(machInst)
                is_branch = (
                    flags.isBranch
                    or flags.isCondControl
                    or flags.isUncondControl
                )
                is_call = flags.isCall
                is_return = flags.isReturn
                is_uncond = flags.isUncondControl

                # Branch type from per-field flags (Spec Section 2.5)
                if flags.isReturn:
                    branch_type = BranchType.Return
                elif flags.isCall and flags.isDirectControl:
                    branch_type = BranchType.CallDirect
                elif flags.isCall and flags.isIndirectControl:
                    branch_type = BranchType.CallIndirect
                elif flags.isCondControl and flags.isDirectControl:
                    branch_type = BranchType.DirectCond
                elif flags.isUncondControl and flags.isDirectControl:
                    branch_type = BranchType.DirectUncond
                elif flags.isCondControl and flags.isIndirectControl:
                    branch_type = BranchType.IndirectCond
                elif flags.isUncondControl and flags.isIndirectControl:
                    branch_type = BranchType.IndirectUncond
                else:
                    branch_type = BranchType.NoBranch
            except (KeyError, ValueError, AttributeError):
                # PTF-1: catch only expected decode-failure exceptions (unknown
                # opcode, invalid encoding, missing attribute). TypeError is
                # deliberately NOT caught — it indicates a decoder bug (wrong
                # argument types) and must propagate per project hard constraint.
                pass  # pyisa decode failed; leave fields at defaults

        # --- v2 delta §2.1: per-instruction attach facts ------------------
        # `slot` is the ABSOLUTE window slot of the branch's LAST-2-BYTE KEY,
        # `(key - window_base) >> 1` with `key = pc + inst_size - 2` (BAC §0.2(1),
        # ADR-0051) — NOT the FT-relative index and NOT the start's slot.  The
        # FTQ's `slots_valid` bit position IS that key slot, because the BTB
        # record's offset is it, so an attach computed from the start reads the
        # slot BELOW every 32-bit member and stamps a non-member as the member.
        # Fetch needs no FT_SIZE because the FTQ entry carries window_base.  A
        # transposed (FT-relative) index silently mis-attributes members (delta
        # §2.1).
        # `is_member` is the slots_valid bit at that slot: this instruction
        # starts a BTB-resident member of the combined FT.
        if stamp_window_base is None:
            stamp_window_base = s._pending_stamp_window_base
        if stamp_slots_valid is None:
            stamp_slots_valid = s._pending_stamp_slots_valid
        slot = (key_from_bytes(pc, inst_size) - stamp_window_base) >> 1
        is_member = bool((stamp_slots_valid >> slot) & 1) if slot >= 0 else False

        # ADR-0052 D16: the boundary is a POSITION the producer stated, never an
        # address this stage compares against.  `slot` is already the absolute
        # window slot of this instruction's last-2-byte key and `term_slot` is the
        # slot of the target's last granule, so exit-ness is ONE comparison in the
        # same frame the BTB record is keyed in.  `>=` is kept rather than `==` for
        # the reason v2 delta §5.2 (F-29) gives: a terminal-less FT ends at the
        # window edge, an address the instruction stream need not tile exactly, and
        # under `==` such an FT would carry no prediction at all.
        #
        # The FT's prediction applies ONLY to the exit instruction — the LAST
        # instruction of this FT.  Non-exit instructions (including non-branch
        # instructions in a branch FT) must NOT inherit it, or a non-branch in a
        # branch FT is marked predicted-taken → Decode Case-1 control-miss on every
        # iteration (bpred arc 2026-08-16).
        is_exit = stamp_term_slot >= 0 and slot >= stamp_term_slot
        pred_taken = (stamp_term_kind == int(TermKind.TAKEN)) and is_exit

        # PREDICTION-RECORD LAW (plan-set 2026-09-24 §"RESOLVED (2026-09-25 grill)
        # — P4 v-mode ghost record", ruling 3): `{pred_taken, pred_pc}` is ONE
        # pair, the pair that steered fetch, and it is written together.  The law
        # used to be enforced HERE as well as at the producer — a re-check that
        # demoted `taken with no target` before the DynInst was built.  ADR-0052
        # D16 deletes this copy: BPU v2 §1.8 step 4b demotes the terminal before it
        # publishes the triple (counted as `demote_no_target`), so an FT can carry
        # no target-less "taken" to begin with, and `ftq_cl._make_ftq_entry` counts
        # any entry that does (`ftq_term_taken_no_target`, want 0) as the witness
        # that the guard here was a duplicate and not a safeguard.

        # MARK ① (the per-instruction block-end bit) is DELETED
        # 2026-09-22 with the block-end chain (plan-set remove-v1 step 3,
        # Fix 6).  The mark was `is_exit ∧ stamp_is_branch` and existed for
        # exactly one consumer: the ROB entry's block-end bit, which the
        # superseded ADR-0016 release discriminator read.  BPredUnit v2
        # §3.3's release rule keys on the `bb_idx` DISAGREEMENT alone, so
        # the bit -- and the `fd_inst`/`dr_inst`/`ri_inst` chain carrying
        # it to the ROB -- is dead on the v2 path.  `stamp_is_branch` is NOT
        # dead: it still rides the FTQ insert and `fd_inst_ftq_is_branch`;
        # only the mark computation and its propagation are gone.

        # fd_inst_pred_pc = predicted next PC (Decode Block Spec §1.3).
        # The prediction is the PAIR that steered fetch, so it is written as a
        # pair: a predicted-taken exit branch carries the BPU target, anything
        # else carries the sequential fall-through.
        #
        # The old `if stamp_pred_target != 0 else pc+4` substitution is REMOVED
        # (plan-set 2026-09-24 §"RESOLVED (2026-09-25 grill)" ruling 3): it
        # kept `pred_taken=True` while inventing `pred_pc = pc+size`, i.e. it
        # manufactured a taken prediction with a fall-through target.  A
        # target-less "taken" FT is demoted to the not-taken prediction here
        # as well as at the producer (`bpred_unit_v2_cl.predict_ft` step 4), so
        # no DynInst can ever leave fetch carrying the contradiction.
        if pred_taken:
            pred_pc = stamp_pred_target
        else:
            pred_pc = next_pc

        inst = DynInstFetchDecode(
            fd_inst_seqnum=0,  # Assigned later by FetchCL
            fd_inst_tid=s._cfg_tid,
            fd_inst_pc=pc,
            fd_inst_bb_idx=stamp_bb_idx,
            # v2 delta §2.1: the per-instruction attach facts.  Interior
            # members get {bb_idx, is_member, slot}; the FT-level
            # pred_taken / pred_target stay exit-scoped (see above).
            fd_inst_slot=slot,
            fd_inst_is_member=is_member,
            fd_inst_pred_pc=pred_pc,
            fd_inst_is_macroop=False,  # RISC-V: no macro-ops
            fd_inst_static_opcode=machInst if machInst is not None else 0,
            fd_inst_op_class=op_class,
            fd_inst_num_srcs=num_srcs,
            fd_inst_num_dests=num_dests,
            fd_inst_is_nop=is_nop,
            fd_inst_can_issue=can_issue,
            fd_inst_pred_taken=pred_taken,
            fd_inst_is_branch=is_branch,
            fd_inst_ftq_is_branch=stamp_is_branch,
            fd_inst_is_call=is_call,
            fd_inst_is_return=is_return,
            fd_inst_is_uncond=is_uncond,
            fd_inst_branch_type=int(branch_type),
            fd_inst_fault=fault if fault is not None else 0,
            fd_inst_fault_addr=fault_addr,
            fd_inst_fault_addr2=fault_addr2,
            fd_inst_fault_inst=fault_inst_val,
            fd_inst_fetch_tick=0,  # carried at 0; no producer (G10b)
            fd_inst_size=inst_size,
        )

        # Push to next-cycle fetch queue ring buffer
        _fq_next_push(s, inst)
        return inst

    # ==================================================================
    # _surface_faulted_line() --- P2 within-line fetch-fault surfacing
    # ==================================================================

    def _surface_faulted_line(s, current_pc, inst_size, active):
        """P2: surface the ACTIVE fetch line's translation fault (§3.9).

        ADR0018 attributes a translation fault to a cache LINE and surfaces it
        only when an instruction STRADDLES into the faulted line (the merge
        path).  The normal -v- demand-paging case — fetch lands INSIDE a
        faulted line — was dropped, so the zero-filled line decoded as
        machInst=0 (pyisa unknown) and raised mcause 2 (illegal) instead of
        mcause 12 (instruction page fault).  This helper restores the
        within-line surfacing: emit the fault on the FIRST instruction fetched
        from this line, then stop the fetch loop for the line (one fault
        DynInst per faulted-line encounter, NOT one per instruction).

        When the fetch queue is full or a micro-op sequence is in progress
        (delayedCommit), the fault is parked in the §3.9 deferral registers
        (_pending_fault_pending_*) and emitted by the deferred-fault check at
        the top of _fetch() once the queue drains / delayedCommit clears.

        Reads from _next_* for same-cycle visibility (the fetch loop writes
        only to _next_*); writes only to _next_*.

        Args:
            current_pc: PC of the first instruction fetched from this line.
            inst_size:  Instruction size already computed for current_pc.
            active:     The active fetch-buffer index holding the line.

        Returns:
            None       -- active line carries no fault; normal extraction.
            "surfaced" -- fault DynInst built; caller increments
                          insts_fetched, sets pt_activity / TrapPending,
                          and breaks the fetch loop for this line.
            "deferred" -- fault parked in _pending_fault_pending_*; caller
                          breaks the fetch loop without building an inst.
        """
        if s._pending_fetch_buf_fault[active] == 0:
            return None
        if (
            s._pending_fetch_queue_count >= s._cfg_fetch_queue_size
            or s._pending_delayed_commit
        ):
            # §3.9 deferral: full fetch queue (no room for the fault NOP) or
            # micro-op sequence in progress — the fault must wait.  The
            # deferred-fault check at the top of _fetch() emits it once the
            # conditions clear.  The faulted line is dropped here too (see the
            # surfaced path below) so fetch does not re-consume it while the
            # fault is parked.
            s._pending_fault_pending_valid = True
            s._pending_fault_pending_data = s._pending_fetch_buf_fault[active]
            s._pending_fault_pending_data_addr = (
                s._pending_fetch_buf_fault_addr[active]
            )
            # Q31(b): the descriptor tails ride the deferred fault too.
            s._pending_fault_pending_data_addr2 = (
                s._pending_fetch_buf_fault_addr2[active]
            )
            s._pending_fault_pending_data_inst = (
                s._pending_fetch_buf_fault_inst[active]
            )
            # ADR-0052 D14 rule 2: a fault DynInst retired from this slot finishes
            # with its target whether the fault is emitted now or parked, so the
            # slot is USED.  It is not forced empty here: that is the clock edge's
            # transition, and `_service_stages` at the end of this cycle is what
            # frees it (or replaces it, if a fill can land).
            s._mark_stage_used(active)
            return "deferred"
        # P13 (F1 class-table rule; RISC-V priv §3.1.17/§4.3.1): fault_addr
        # (mtval/stval) is the faulting fetch access VA = max(inst_pc, faulted
        # window base).  Within-window surfacing — the instruction starts
        # inside the faulted window (incl. mid-window entry after sret) —
        # stamps the surfaced instruction's PC, NOT the window base.  The
        # window VA (_pending_fetch_buf_fault_addr) stays the fault identity
        # in buffer entries: it is what the max() is taken against and what
        # the straddle surfacing (_complete_straddle) stamps verbatim.
        s.build_inst(
            pc=current_pc,
            next_pc=current_pc + inst_size,
            fault=s._pending_fetch_buf_fault[active],
            fault_addr=max(
                current_pc, s._pending_fetch_buf_fault_addr[active]
            ),
            fault_addr2=s._pending_fetch_buf_fault_addr2[active],
            fault_inst_val=s._pending_fetch_buf_fault_inst[active],
            stamp_is_branch=s._pending_stamp_is_branch,
            stamp_term_kind=s._pending_stamp_term_kind,
            stamp_term_slot=s._pending_stamp_term_slot,
            stamp_pred_target=s._pending_stamp_pred_target,
            stamp_bb_idx=s._pending_stamp_bb_idx,
            inst_size=inst_size,
        )
        # Pre-ADR0018 semantics: a faulted line is never kept in the fetch
        # buffer — the fault NOP carries it, and the line is dropped so the
        # next fetch RE-REQUESTS it (getting a fresh MMU result).  Keeping the
        # faulted line would let fetch re-consume it after the trap handler
        # maps the page and srets, re-surfacing the stale fault forever.
        # ADR-0052 D14 rule 1/2: "dropped" is `C`, not a forced `E` — the walk
        # may not destroy a slot's stored state, and the other slot keeps its
        # own target because the fault belongs to this one's line alone.  The
        # re-request happens because the target's claim left the queue at its
        # fill and the trap's squash re-arms the cursor.
        s._mark_stage_used(active)
        return "surfaced"

    # ==================================================================
    # _surface_faulted_line() --- within-window fault surfacing (Sec. 3.9)
    # ==================================================================

    def _icache_buf_find_by_txn_id(s, txn_id):
        """Find array index by txn_id via linear scan.

        O(max_outstanding) but bounded by small constant.

        Args:
            txn_id: Transaction ID to look up.

        Returns:
            Array index (1..max_outstanding) or 0 if not found.
        """
        if txn_id is None:
            return 0
        # Bounded by num_icache_entries (small constant, ≤ max_outstanding)
        for idx in range(1, s._cfg_num_icache_entries + 1):
            if (
                s._pending_next_icache_buf_state[idx] != _ICacheBufState.Free
                and s._pending_next_icache_buf_txn_id[idx] == txn_id
            ):
                return idx
        return 0

    def _icache_buf_allocate(s, vaddr, ft=None):
        """Allocate a new entry in the I-cache linked buffer.

        Uses free list for O(1) allocation.

        Args:
            vaddr: Virtual address of the fetch window requested.
            ft: FetchTargetStamp for the fetch target this request is made for
                (ADR-0052 D9).  Recorded at issue, before the bytes exist.

        Returns:
            txn_id: Transaction ID for the allocated entry.
        """
        if s._pending_next_icache_free_list_head == 0:
            return 0  # No free entries

        idx = s._pending_next_icache_free_list_head
        s._pending_next_icache_free_list_head = (
            s._pending_next_icache_free_list_next[idx]
        )

        # Initialize entry
        s._pending_next_icache_buf_state[idx] = _ICacheBufState.Allocated
        s._pending_next_icache_buf_vaddr[idx] = vaddr
        s._pending_next_icache_buf_data[idx] = 0
        s._pending_next_icache_buf_fault[idx] = 0
        s._pending_next_icache_buf_fault_addr[idx] = 0
        s._pending_next_icache_buf_fault_addr2[idx] = 0
        s._pending_next_icache_buf_fault_inst[idx] = 0
        s._pending_next_icache_buf_ft[idx] = ft
        # Plan-set 2026-08-28 (v3, kept): the allocated transaction-buffer
        # index IS the txn_id (user-directed index-as-txn_id).  Unique by
        # construction (the index is the entry); no monotonic counter, no
        # squash-reset concerns.  The testbench echoes req.icache_req_txn_id
        # back on the response, so responses match the exact entry.
        s._pending_next_icache_buf_txn_id[idx] = idx
        s._pending_next_icache_buf_next[idx] = 0  # No next entry

        txn_id = idx

        # Update per-thread linked list
        if s._pending_next_icache_buf_count == 0:
            s._pending_next_icache_buf_head = idx
            s._pending_next_icache_buf_tail = idx
        else:
            s._pending_next_icache_buf_next[
                s._pending_next_icache_buf_tail
            ] = idx
            s._pending_next_icache_buf_tail = idx
        s._pending_next_icache_buf_count += 1
        s._pending_perf_pdb_allocs += 1

        return txn_id

    def _icache_buf_write_response(s, idx, data, fault):
        """Record an I-cache response in the entry its txn_id names — and NOTHING else.

        ADR-0052 D9.3: a response no longer moves bytes into a stage. The stage is
        filled by `_load_stage_at`, which the walk calls when no stage serves
        its PC. Freeing an
        entry at delivery is what made the prefetch buffer forget a target whose bytes
        had then been overwritten in the two stage slots by a younger delivery, and
        that forgetting is why the request path could only recover such a target once
        it BECAME the FTQ head — a recovery that gating the release would remove.

        Returns True when the response was recorded in a live entry.

        Args:
            idx: Array index of the entry.
            data: Cache line data from I-cache response.
            fault: Fault code from I-cache response.
        """
        if idx == 0 or idx > s._cfg_num_icache_entries:
            return False
        if s._pending_next_icache_buf_state[idx] == _ICacheBufState.Discarded:
            # Entry was squashed; free it
            s._icache_free_entry(idx)
            return False
        s._pending_next_icache_buf_data[idx] = data if data is not None else 0
        s._pending_next_icache_buf_fault[idx] = fault
        s._pending_next_icache_buf_state[idx] = _ICacheBufState.DataValid
        return True

    def _load_stage_at(s, stage):
        """THE FILL: take the ledger FIFO head's bytes AND stamp into `stage`, and
        pop its pair.  `_service_stages` is the only caller.

        ADR-0052 D14 rule 3: BOTH fills pop.  ADR-0052 D13 ruling (3) read "loading
        `AB0` (and the look-ahead `AB1`) is the event that removes the entry from the
        PDB *and* the FTQ together" as an `_AB0`-only act and made `_AB1` a view, and
        that is the sentence `memcpy` falsified: a look-ahead that frees nothing owns
        a claim with no removing act, so a one-granule target the straddle spent
        obstructed the FIFO head forever.  Now the target whose bytes are staged has
        left both the ledger and the queue in the same cycle it was staged, whichever
        slot it went into, and "at most one fill per cycle" is what keeps that to one
        pop.

        There is deliberately NO precondition on the target here: not the PC's range
        and not a stage-adjacency test (`start_pc == _AB0.end_pc`).  D14 rule 4 makes
        the per-thread assembly PC the arbiter and the case table the only gate --
        `want_pc` and `order_after` are gone with it.  A head whose bytes have not
        landed is still refused, because a fill needs bytes, and data content is the
        entry's state, never a gate on identity.

        Args:
            stage: `_AB0` or `_AB1`; both are fills and both pop.

        Returns:
            True if the stage was filled.
        """
        head_idx = s._pending_next_icache_buf_head
        if head_idx == 0:
            return False
        if (
            s._pending_next_icache_buf_state[head_idx]
            != _ICacheBufState.DataValid
        ):
            # An `Allocated` head has a transaction outstanding and a `Discarded` head is
            # outside the chain; neither has bytes.  A `Discarded` head reaching this point
            # at all is a chain defect -- `_icache_buf_squash` starts a FRESH chain, so a
            # discarded entry is never its head.
            return False
        entry_pc = s._align_to_buffer(
            s._pending_next_icache_buf_vaddr[head_idx]
        )
        ft = s._pending_next_icache_buf_ft[head_idx]
        if ft is None:
            # Every entry is allocated with a stamp (ADR-0052 D9.1, pinned by
            # `test_no_entry_is_allocated_without_a_fetch_target`), so an unstamped
            # entry is a fixture artefact, never the machine's.
            s._pending_perf_stage_unstamped += 1
            return False

        s._pending_fetch_buf[stage] = s._pending_next_icache_buf_data[head_idx]
        s._pending_fetch_buf_pc[stage] = entry_pc
        s._pending_fetch_buf_fault[stage] = s._pending_next_icache_buf_fault[
            head_idx
        ]
        s._pending_fetch_buf_fault_addr[stage] = (
            s._pending_next_icache_buf_fault_addr[head_idx]
        )
        s._pending_fetch_buf_fault_addr2[stage] = (
            s._pending_next_icache_buf_fault_addr2[head_idx]
        )
        s._pending_fetch_buf_fault_inst[stage] = (
            s._pending_next_icache_buf_fault_inst[head_idx]
        )
        # The stamp travels with the bytes (ADR-0052 D9): the entry names the fetch
        # target its request was made FOR, so a filled stage can say which target it
        # holds -- and after this cycle it is the ONLY thing that can, because the
        # entry is about to be freed.
        s._pending_fetch_buf_ft[stage] = ft
        s._pending_fetch_buf_valid[stage] = True

        # ADR-0052 D16, THE SEATING LAW'S FIRST HALF: a fill of `_AB0` seats the pointer
        # at the staged target's own first granule.  This is the ONE place the position is
        # computed from a stamp, once per stage motion.  A fill of `_AB1` does NOT touch
        # the pointer: `_AB1` is a look-ahead and the assembly has not entered it.
        # The equality below is the invariant the whole frame rests on: the stage's byte
        # base and the stamp's window base are one value, because BAC's `window_base` is
        # `start_pc & ~(FT_SIZE-1)` and Fetch's `_align_to_buffer` is the same expression.
        if stage == _AB0:
            assert s._pending_fetch_buf_pc[stage] == ft.window_base, (
                f"D16: `_AB0` is staged with byte base "
                f"{s._pending_fetch_buf_pc[stage]:#x} but its stamp names window "
                f"{ft.window_base:#x} (target {ft.start_pc:#x}->{ft.end_pc:#x}) — "
                "the pointer's frame is not the stage's frame"
            )
            s._pending_ptr = s._start_slot(ft)

        # THE PAIR POP, for either stage.  Copy first, free second: `_release_head`
        # returns the entry to the free list, which clears its stamp and its bytes.
        s._release_head()
        s._pending_resp.pt_ftq_pop_req = True
        s._pending_perf_ab_fills += 1
        # Carried for the FTQ to CHECK, never to choose with.
        s._pending_resp.pt_ftq_pop_end_pc = ft.end_pc
        return True



    def _complete_straddle(s, current_pc, low_half):
        """Assemble the instruction whose KEY is the successor's slot 0, this cycle.

        ADR-0052 D9.4, replacing the FT carry of ADR-0051 §0.2(6). The instruction starts
        at `current_pc` (inside the target being assembled), is 4 bytes wide, and its LAST
        2 bytes are exactly the predecessor's exclusive `end_pc` — which is the successor's
        first granule. Its head is in `_AB0` and its tail is in `_AB1`, so it needs no
        carried halfword and no wait for the successor to become the queue head: it is
        emitted in the predecessor's cycle, with the SUCCESSOR's facts, because the key is
        what the BTB record, the BB row and the prediction are indexed by.

        `_AB1`'s stamp is the authority here and the one place a stage's own row is
        trustworthy: a queued target cannot be re-formed before its predecessor is
        released, so the successor's generation is stable for the whole of this cycle.

        Refusing is a WAIT, never a guess: if the successor's first granule is not in
        `_AB1`, nothing is emitted, nothing is released, and the caller stops the walk.

        Returns:
            True when the instruction was emitted and the predecessor released.
        """
        key = current_pc + s._cfg_granule_bytes
        ab1 = s._pending_fetch_buf_ft[_AB1]
        # ADR-0052 D16: the agreement test stays, but it names a POSITION.  The tail is
        # the granule `_AB1`'s window answers with at offset 0 (the bytes below are read
        # from there), so the successor's stamp must name the target whose FIRST granule
        # is the key.  Both halves of the old test say that: the stamp's `start_pc` is
        # that first granule, and the stage's byte base is the frame it is numbered in.
        #
        # #128 -- THE BASE CHECK IS THE SAFETY, NOT TIDINESS.  The granule-0 read below
        # is the KEY's bytes only while `_pending_fetch_buf_pc[_AB1] == key`, because the
        # stage base is the frame its offset 0 is numbered in and that read always takes
        # offset 0.  A MID-WINDOW successor -- `start_pc == key`, but its fill base is
        # `align(key) < key` -- fails this clause and WAITS here, never mis-assembled out
        # of the window base's granule.  D16 permits such a target and no current law
        # makes a straddle out of one, so this refuses rather than generalizes.
        if (
            not s._pending_fetch_buf_valid[_AB1]
            or ab1 is None
            or ab1.start_pc != key
            or s._pending_fetch_buf_pc[_AB1] != key
        ):
            s._pending_perf_straddle_waited += 1
            return False
        s._pending_perf_straddle_emitted += 1
        mach_inst = (low_half & 0xFFFF) | (
            (s._pending_fetch_buf[_AB1] & 0xFFFF) << 16
        )
        next_pc = current_pc + s._cfg_inst_size
        # Window-keyed faults (#87, ADR-0018 restated): the instruction crosses INTO the
        # successor's window, so a translation fault on that window is THIS instruction's
        # fault — the same rule the deleted line-straddle merge carried.
        _fault = s._pending_fetch_buf_fault[_AB1]
        s.build_inst(
            pc=current_pc,
            next_pc=next_pc,
            fault=_fault,
            fault_addr=(
                s._pending_fetch_buf_fault_addr[_AB1] if _fault else 0
            ),
            fault_addr2=(
                s._pending_fetch_buf_fault_addr2[_AB1] if _fault else 0
            ),
            fault_inst_val=(
                s._pending_fetch_buf_fault_inst[_AB1] if _fault else 0
            ),
            stamp_is_branch=ab1.is_branch,
            stamp_term_kind=ab1.term_kind,
            stamp_term_slot=ab1.term_slot,
            stamp_pred_target=ab1.pred_target,
            stamp_bb_idx=ab1.bb_idx,
            stamp_window_base=ab1.window_base,
            stamp_slots_valid=ab1.slots_valid,
            machInst=mach_inst,
            inst_size=4,
        )
        # ADR-0052 D16: THE POINTER SEATS IN `_AB1` AT ITS SECOND GRANULE.  The
        # instruction just emitted spent the look-ahead's first granule as its tail, so
        # the assembly has ENTERED `_AB1` — which is precisely the case the shift
        # translates by one stage instead of re-seating.  There is no jump to a target
        # any more: the old law owned the PC as the look-ahead's `pred_target` or
        # `end_pc` when the emission spent its whole target, and that jump was the same
        # stop-and-jump the ordinary walk has at its own FT end.  Under D16 the spent
        # look-ahead needs no position: its terminal is stated by `term_slot`, the slot is
        # USED below, `_AB1` cannot be shifted (it is used too), so the cycle's FILL of
        # `_AB0` re-seats the pointer on the next presented target — and the next target
        # in the queue IS the predicted path, because BAC moved its own front when it
        # predicted taken.
        #
        # #128 -- THE `+ 1` IS THE SECOND GRANULE BECAUSE THE TAIL SPENT GRANULE 0.  The
        # granule-0 read above and this seat are ONE law, kept true by the base check:
        # the emitted instruction's high half was `_AB1` offset 0, so the assembly now
        # stands on offset 1.  Generalizing the read to `(key - base) / 2` (what a
        # mid-window straddle would need) must move this seat to that same granule + 1;
        # today a mid-window shape never reaches here, because the guard refuses it.
        s._pending_ptr = s._cfg_window_granules + 1
        # `memcpy`'s loop back-edge is the case this marks: a 4-byte branch at
        # 0x8000277e whose last-2-byte key 0x80002780 makes the successor the ONE granule
        # [0x80002780, 0x80002782).  Positionally, "the emission spent the whole
        # look-ahead" is `term_slot == 0` — the successor's stated last granule IS the
        # first one — which is the same fact `next_pc >= ab1.end_pc` used to state as an
        # address, and it is the fact that makes `_AB1` finished-with in this cycle.
        completed_lookahead = ab1.term_slot == 0
        # ADR-0052 D13/D14: the predecessor's pair went when `_AB0` was FILLED, so
        # emitting the straddle finishes with that slot and nothing else.  When the
        # emission spent the look-ahead's target too, `_AB1` is finished with in this
        # same cycle (D14 rule 2, the abandonment half of `C`); when it did not, the
        # look-ahead stays valid and the cycle's shift moves it into `_AB0`.
        s._retire_stage()
        if completed_lookahead:
            s._mark_stage_used(_AB1)
        # No fill here.  `_service_stages` runs at the end of this cycle whether or
        # not the walk got this far, and at most one fill fires per cycle.
        return True


    def _release_head(s):
        """THE pair pop: the released fetch target leaves the queue AND the buffer.

        ADR-0052 D9 made the FTQ head and the prefetch-buffer head one pair; ADR-0052
        D13 moved the act from CONSUMPTION to FILL, and this is its only call site
        (`_load_stage_at`).  Positional by construction — the entry freed is the FIFO
        head, because the requester asks in fetch-target order and the stages take it
        in order — and the caller no longer compares the name against anything: the
        stage it just filled IS the record of the target that was freed.

        Returns True when an entry was freed. Nothing waits on it: the target's bytes
        have been in a stage since it began executing, and the successor's arrival is
        the WALK's wait, exactly as before this step.
        """
        head_idx = s._pending_next_icache_buf_head
        if head_idx == 0:
            return False
        s._pending_perf_pair_pop_releases += 1
        _ft0 = s._pending_next_icache_buf_ft[head_idx]
        nxt = s._pending_next_icache_buf_next[head_idx]
        s._pending_next_icache_buf_head = nxt if nxt != 0 else 0
        if nxt == 0:
            s._pending_next_icache_buf_tail = 0
        s._pending_next_icache_buf_count -= 1
        s._icache_free_entry(head_idx)
        return True

    def _icache_free_entry(s, idx):
        """Return an entry to the free list.

        Args:
            idx: Array index to free.
        """
        s._pending_next_icache_buf_state[idx] = _ICacheBufState.Free
        s._pending_next_icache_buf_next[idx] = 0
        s._pending_next_icache_buf_ft[idx] = None
        s._pending_next_icache_free_list_next[idx] = (
            s._pending_next_icache_free_list_head
        )
        s._pending_next_icache_free_list_head = idx

    def abandon_unsent_icache_entry(s, idx):
        """#129: free an entry whose request was never sent.

        FetchCL holds an I-cache request across a refused cycle.  A squash of
        that thread drops the held request, and because the request was never
        sent, no response will ever drain its ledger entry — which
        `_icache_buf_squash` has already marked Discarded and taken off the
        fresh chain.  Free it directly; leaving it would leak a slot until the
        next full reset.  The state guard keeps this to the two states an
        unsent request can leave behind.
        """
        # Valid ledger indices are 1.._cfg_num_icache_entries (free list
        # `1 -> ... -> entries -> 0`).  The top slot is a valid entry, not a
        # sentinel; excluding it leaked the slot on a squash-before-send.
        if idx <= 0 or idx > s._cfg_num_icache_entries:
            return
        if s._pending_next_icache_buf_state[idx] in (
            _ICacheBufState.Discarded,
            _ICacheBufState.Allocated,
        ):
            s._icache_free_entry(idx)

    def _icache_buf_squash(s):
        """Mark-Discarded + fresh chain (plan-set 2026-08-28, v3.1).

        Squash is O(1): walk the current linked chain (head->next) and
        mark each Allocated entry Discarded (KEEP vaddr/txn_id/next).
        The old chain becomes a DRAINING set — Discarded entries are NOT
        freed and NOT added to the free list; each frees on its own
        (out-of-order) I-cache response via _icache_buf_write_response's
        Discarded branch (never delivers data).  New allocations start a
        FRESH chain (new independent head) and are never blocked on the
        old drain.  txn_id = idx now; there is no monotonic counter.

        DataValid entries are FREED immediately: their I-cache response
        has already been consumed (that is what made them DataValid), so
        no future response would drain them — leaving them Discarded
        would permanently leak the slot.  Their data is discarded along
        with the fetch-buffer invalidation; the new fetch re-requests the
        line.
        """
        # Every entry on the chain this squash destroys is a claim that will
        # never become a fill; count them while the chain is still measured.
        s._pending_perf_pdb_discarded += s._pending_next_icache_buf_count
        # Walk the current chain.  Bounded by num_icache_entries
        # (compile-time constant) for RTL convertibility.
        idx = s._pending_next_icache_buf_head
        for _ in range(s._cfg_num_icache_entries):
            if idx == 0:
                break
            next_idx = s._pending_next_icache_buf_next[idx]
            _sft = s._pending_next_icache_buf_ft[idx]
            if (
                s._pending_next_icache_buf_state[idx]
                == _ICacheBufState.DataValid
            ):
                # Response already consumed; free now (no pending drain).
                s._icache_free_entry(idx)
            else:
                # Allocated (response pending) -> Discarded (drain set).
                s._pending_next_icache_buf_state[idx] = (
                    _ICacheBufState.Discarded
                )
            idx = next_idx

        # Reset per-thread tracking: new allocations start a FRESH chain.
        # The old (draining) chain self-frees on its responses.
        s._pending_next_icache_buf_head = 0
        s._pending_next_icache_buf_tail = 0
        s._pending_next_icache_buf_count = 0
        # txn_id = idx now; there is no monotonic counter to reset.

    # ==================================================================
    # Getter methods --- called by FetchCL._build_per_thread_tick_req
    # Read from _next_* for same-cycle visibility (CL modeling guidelines)
    # ==================================================================

    def get_status(s):
        return s._pending_status

    def get_pc(s):
        """ADR-0052 D16: the assembly position's ADDRESS, computed from the pointer.

        There is no stored PC to report: `addr(stage, granule) = stage byte base + 2 *
        granule` is a DESCRIPTION of where the assembly sits, and an un-seated pointer
        (a reset, a squash) describes nothing, so it reports 0.
        """
        if s._pending_ptr < 0:
            return 0
        granule = s._pending_ptr % s._cfg_window_granules
        stage = s._pending_ptr // s._cfg_window_granules
        return (
            s._pending_fetch_buf_pc[stage] + s._cfg_granule_bytes * granule
        )

    def get_fetch_offset(s):
        """ADR-0052 D16: the byte offset inside the assembled stage, from the pointer."""
        if s._pending_ptr < 0:
            return 0
        return (
            s._pending_ptr % s._cfg_window_granules
        ) * s._cfg_granule_bytes

    def get_fetch_buffer_valid(s):
        return s._pending_fetch_buf_valid[_AB0]

    def get_fetch_buffer_pc(s):
        return s._pending_fetch_buf_pc[_AB0]

    def get_stage_unstamped(s):
        """Valid stages seen with no FT stamp (ADR-0052 D9.3c). Must be 0."""
        return s._state_perf_stage_unstamped

    def get_pdb_allocs(s):
        """Claims opened since reset (ADR-0052 D15)."""
        return s._state_perf_pdb_allocs

    def get_ab_fills(s):
        """Fills that took the FIFO head and raised its pop (D14/D15)."""
        return s._state_perf_ab_fills

    def get_pdb_discarded(s):
        """Claims a squash destroyed before any stage took them."""
        return s._state_perf_pdb_discarded

    def get_peek_consumes(s):
        """Cursor advances raised: one per fetch target presented to the port."""
        return s._state_perf_peek_consumes

    def get_icache_requests(s):
        """I-cache requests raised -- the foundation law's other side."""
        return s._state_perf_icache_requests

    def get_pdb_full_refusals(s):
        """Presented targets refused for want of a free ledger entry (#129)."""
        return s._state_perf_pdb_full_refusals

    def get_pdb_live_peak(s):
        """High-water mark of the ledger chain (#129, geometry measurement)."""
        return s._state_perf_pdb_live_peak

    def get_fetch_fault_seal_cycles(s):
        """Cycles a valid, stamped `_AB0` went unassembled because a fetch fault sealed
        the thread (ADR-0052 D17).  NOT want-0: it is the seal doing the work D14's
        address arm did by accident, so it should read about what `pc_below_stage`
        used to."""
        return s._state_perf_fetch_fault_seal

    def get_ledger_live(s):
        """Entries claimed and neither staged nor destroyed: the chain length."""
        return s._state_icache_buf_count

    def get_pair_pop_releases(s):
        """Pair pops taken since reset (ADR-0052 D9.3)."""
        return s._state_perf_pair_pop_releases

    def get_pair_pop_mismatch(s):
        """Pair pops whose entry was not the released target — a request-path defect."""
        return s._state_perf_pair_pop_mismatch

    def get_pair_pop_stale(s):
        """Releases of a head the walk never executed: no entry exists to pair."""
        return s._state_perf_pair_pop_stale

    def get_stage_valid(s, idx):
        """ADR-0052 D9.4: `idx` is a STAGE, not a rotation phase — `_AB0` is always
        the fetch target the queue is on, `_AB1` always the one after it."""
        return s._pending_fetch_buf_valid[idx]

    def get_stage_pc(s, idx):
        return s._pending_fetch_buf_pc[idx]

    def get_stage_ft(s, idx):
        return s._pending_fetch_buf_ft[idx]

    def get_pair_pop_undelivered(s):
        """Releases raised against an entry with no response yet. Required to be 0."""
        return s._state_perf_pair_pop_undelivered

    def get_straddle_emitted(s):
        """Straddling instructions completed from `_AB1` in the predecessor's cycle."""
        return s._state_perf_straddle_emitted

    def get_straddle_waited(s):
        """Times the straddle's tail was not in `_AB1`, so the walk waited."""
        return s._state_perf_straddle_waited

    def get_delayed_commit(s):
        return s._pending_delayed_commit

    def get_fault_pending_valid(s):
        return s._pending_fault_pending_valid

    def get_fault_pending_data(s):
        return s._pending_fault_pending_data

    def get_fetch_queue_size(s):
        return s._pending_fetch_queue_count

    # ==================================================================
    # Setter methods --- write to _next_* (committed by @update_ff)
    # ==================================================================

    def set_interrupt_pending(s, val):
        """Set the interrupt pending flag.

        Spec reference: Section 2.11 Priority 3.
        Writes only to _pending_interrupt_pending (CL discipline: callee
        methods write pending_, @update_ff commits to _state_). Same-cycle
        readers (e.g. tick/_check_signals_and_update) check both
        _state_interrupt_pending (committed) and _pending_interrupt_pending
        (current-cycle callee write).
        """
        s._pending_interrupt_pending = val

    def set_trap_pending(s, val):
        """Set the trap pending flag.

        Spec reference: Section 2.11 Priority 3.
        Writes only to _pending_trap_pending (CL discipline: callee
        methods write pending_, @update_ff commits to _state_). Same-cycle
        readers (e.g. tick/_check_signals_and_update) check both
        _state_trap_pending (committed) and _pending_trap_pending
        (current-cycle callee write).
        """
        s._pending_trap_pending = val

    def set_status(s, status):
        """Set the fetch FSM status.

        Spec reference: Section 5.1 Fetch FSM.
        Called by FetchCL for status transitions that occur outside
        the per-thread tick (e.g., I-cache NACK handling).
        Writes to _next_*; @update_ff commits to _*.
        """
        s._pending_status = status

    # ==================================================================
    # ==================================================================
    # drain_fetch_queue() --- Section 2.7
    # ==================================================================

    def drain_fetch_queue(s, n):
        """Pop up to n instructions from the front of the fetch queue.

        Spec reference: Section 2.7 FetchQueue Drain.
        Reads from the next-cycle ring buffer (_next_*) for same-cycle
        visibility after tick().

        Args:
            n: Maximum number of instructions to drain.

        Returns:
            List of DynInstFetchDecode popped from the queue.
        """
        result = []
        count = min(n, s._pending_fetch_queue_count)
        for _ in range(count):
            idx = s._pending_fetch_queue_head
            if s._pending_fetch_queue_valid[idx]:
                result.append(s._pending_fetch_queue_entries[idx])
                s._pending_fetch_queue_valid[idx] = False
                s._pending_fetch_queue_entries[idx] = None
                s._pending_fetch_queue_head = (
                    s._pending_fetch_queue_head + 1
                ) % s._cfg_fetch_queue_size
                s._pending_fetch_queue_count -= 1
        return result

    # ==================================================================
    # wake_from_quiesce() --- Section 7.10
    # ==================================================================

    def wake_from_quiesce(s):
        """Wake thread from quiescent state.

        Spec reference: Section 7.10 Wake from Quiesce.
        Sets status to Running.
        """
        s._pending_status = FetchStatus.Running

    # ==================================================================
    # reset_stage() --- Section 5.4
    # ==================================================================

    def reset_stage(s):
        """Reset all state to initial values.

        Spec reference: Section 5.4 State Reset.
        Resets both assemble stages.
        Writes to _next_*; @update_ff commits to _*.
        """
        s._pending_status = FetchStatus.Idle
        # ADR-0052 D16/D17: a reset is the other act that un-seats the pointer and drops
        # the seal — the SAME literals the construct initialisers and the reset arm use.
        s._pending_ptr = -1
        s._pending_assembly_sealed = False
        s._pending_fetch_buf = [0, 0]
        s._pending_fetch_buf_pc = [0, 0]
        s._pending_fetch_buf_valid = [False, False]
        s._pending_fetch_buf_ft = [None, None]
        s._pending_fetch_buf_fault = [0, 0]
        s._pending_fetch_buf_fault_addr = [0, 0]
        # Q31(b): full descriptor tails of a deferred fetch fault.
        s._pending_fetch_buf_fault_addr2 = [0, 0]
        s._pending_fetch_buf_fault_inst = [0, 0]
        s._pending_delayed_commit = False
        s._pending_fault_pending_valid = False
        s._pending_fault_pending_data = 0
        s._pending_fault_pending_data_addr = 0
        # Q31(b): full descriptor tails of the deferred fault.
        s._pending_fault_pending_data_addr2 = 0
        s._pending_fault_pending_data_inst = 0

        # Reset fetch queue ring buffer
        _fq_next_clear(s)

        # Reset I-cache linked buffer
        num_slots = s._cfg_num_icache_entries + 1
        for i in range(num_slots):
            s._pending_next_icache_buf_vaddr[i] = 0
            s._pending_next_icache_buf_data[i] = 0
            s._pending_next_icache_buf_fault[i] = 0
            s._pending_next_icache_buf_fault_addr[i] = 0
            s._pending_next_icache_buf_state[i] = _ICacheBufState.Free
            s._pending_next_icache_buf_next[i] = 0
            s._pending_next_icache_buf_txn_id[i] = 0
            s._pending_next_icache_buf_ft[i] = None
        s._pending_next_icache_buf_head = 0
        s._pending_next_icache_buf_tail = 0
        s._pending_next_icache_buf_count = 0
        s._pending_next_icache_free_list_head = 1
        s._pending_next_icache_free_list_next = (
            [0] + list(range(2, s._cfg_num_icache_entries + 1)) + [0]
        )

        # Also reset non-double-buffered state (CL discipline: callee
        # method writes pending_, @update_ff commits to _state_).
        s._pending_interrupt_pending = False
        s._pending_trap_pending = False

    # ==================================================================
    # clear_states() --- Section 5.4
    # ==================================================================

    def clear_states(s):
        """Reset per-thread state (partial reset).

        Spec reference: Section 5.4 Per-Thread State Reset.
        Resets both assemble stages and the I-cache linked buffer.
        ADR-0052 D16: the assembly POINTER is not part of this partial reset, exactly as
        the assembly PC was not: only `do_squash` and the reset un-seat it, and the next
        fill re-seats it on the target it stages.  What this does drop is the old
        `_pending_fetch_offset` clear — the offset is no longer state, it is a view of the
        pointer against the stage the pointer names.
        Writes to _next_*; @update_ff commits to _*.
        """
        s._pending_fetch_buf_pc = [0, 0]
        s._pending_fetch_buf_valid = [False, False]
        s._pending_fetch_buf_ft = [None, None]
        s._pending_fetch_buf_fault = [0, 0]
        s._pending_fetch_buf_fault_addr = [0, 0]
        # Q31(b): full descriptor tails of a deferred fetch fault.
        s._pending_fetch_buf_fault_addr2 = [0, 0]
        s._pending_fetch_buf_fault_inst = [0, 0]
        s._pending_fetch_buf = [0, 0]

        # Reset I-cache linked buffer
        s._icache_buf_squash()

    # ==================================================================
    # is_drained() --- Section 2.9
    # ==================================================================

    def is_drained(s):
        """Check if thread is drained.

        Spec reference: Section 2.9 Drain.
        Drained when: fetch_queue empty AND not fault_pending.

        Returns:
            True if the thread is fully drained.
        """
        return (
            s._pending_fetch_queue_count == 0
            and not s._pending_fault_pending_valid
        )

    # ==================================================================
    # Internal helper methods
    # ==================================================================

    def _align_to_buffer(s, pc):
        """Align PC to the fetch window.

        Spec reference: Section 2.2 / ADR-0052 D1. The buffer boundary IS the window
        boundary now: an FT lies inside one window (BAC v2 §0.2(1)), so a
        window-aligned request covers everything the FT claims, and the request
        address and the buffer's tagged PC are the same aligned value.
        """
        mask = s._cfg_fetch_window - 1
        return pc & ~mask


    def _buffer_hit(s, pc):
        """Check if the PC hits in the active fetch buffer.

        Spec reference: Section 2.2 Full-Line Buffering.
        Returns True if the PC falls within the valid active fetch buffer.
        Reads from _next_* for same-cycle visibility.
        """
        active = _AB0
        return s._pending_fetch_buf_valid[active] and s._pending_fetch_buf_pc[
            active
        ] == s._align_to_buffer(pc)

    def _extract_inst(s, pc):
        """Extract the 32-bit instruction encoding at PC from the active fetch buffer.

        Little-endian byte order: instruction at PC is at byte offset
        (pc - buffer_pc) in the buffer.  For RISC-V fixed 4-byte instructions.

        Args:
            pc: Instruction PC.

        Returns:
            32-bit instruction encoding, or 0 if buffer not valid or PC out of range.
        """
        active = _AB0
        if not s._pending_fetch_buf_valid[active]:
            return 0
        buffer_pc = s._pending_fetch_buf_pc[active]
        buffer_offset = pc - buffer_pc
        if buffer_offset < 0 or buffer_offset >= s._cfg_fetch_window:
            return 0
        return (
            s._pending_fetch_buf[active] >> (buffer_offset * 8)
        ) & 0xFFFFFFFF

def _fq_clear(s):
    """Clear current-cycle fetch queue ring buffer."""
    for i in range(s._cfg_fetch_queue_size):
        s._state_fetch_queue_entries[i] = None
        s._state_fetch_queue_valid[i] = False
    s._state_fetch_queue_head = 0
    s._state_fetch_queue_tail = 0
    s._state_fetch_queue_count = 0


def _fq_next_clear(s):
    """Clear next-cycle fetch queue ring buffer."""
    for i in range(s._cfg_fetch_queue_size):
        s._pending_fetch_queue_entries[i] = None
        s._pending_fetch_queue_valid[i] = False
    s._pending_fetch_queue_head = 0
    s._pending_fetch_queue_tail = 0
    s._pending_fetch_queue_count = 0


def _fq_next_push(s, inst):
    """Push an instruction into the next-cycle fetch queue ring buffer."""
    idx = s._pending_fetch_queue_tail
    s._pending_fetch_queue_entries[idx] = inst
    s._pending_fetch_queue_valid[idx] = True
    s._pending_fetch_queue_tail = (
        s._pending_fetch_queue_tail + 1
    ) % s._cfg_fetch_queue_size
    s._pending_fetch_queue_count += 1
