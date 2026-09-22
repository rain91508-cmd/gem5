"""PerThreadFetchCL — Per-thread fetch state machine (CL implementation).

Spec reference: Fetch Block Spec Sections 5-9.

Per-thread fetch state machine: tracks fetch PC, fetch queue (linked list of
in-flight cache lines), decode queue (pre-decode buffer), and the
instruction buffer (output to Decode).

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
from enum import IntEnum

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
    FtqWait = 11
    NoGoodAddr = 12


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
# PerThreadFetchCL --- Section 2.8
# ---------------------------------------------------------------------------


class PerThreadFetchCL(Component):
    """Per-thread fetch state machine for the O3 CPU Fetch stage.

    Spec reference: Section 2.8 Per-Thread Fetch, Section 5.4 State.
    Decoupled front-end mode only.  RISC-V fixed-width instructions.
    Double-buffered fetchBuf with merge register for line boundary spanning.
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
        cfg_cache_blk_size=64,
        cfg_inst_size=P.InstSizeBytes,
        cfg_max_outstanding=4,
        cfg_initial_pc=0,
    ):
        s._cfg_tid = cfg_tid
        s._cfg_fetch_width = cfg_fetch_width
        s._cfg_fetch_queue_size = cfg_fetch_queue_size
        s._cfg_cache_blk_size = cfg_cache_blk_size
        s._cfg_inst_size = cfg_inst_size
        s._cfg_num_insts = cfg_fetch_buffer_size // cfg_inst_size
        s._cfg_max_outstanding = cfg_max_outstanding
        s._cfg_initial_pc = cfg_initial_pc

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
        s._pending_next_icache_buf_fault_addr = [0] * s._cfg_num_icache_buf_slots
        s._pending_next_icache_buf_state = [0] * s._cfg_num_icache_buf_slots
        s._pending_next_icache_buf_next = [
            0
        ] * s._cfg_num_icache_buf_slots  # next pointer (0 = end)
        s._pending_next_icache_buf_txn_id = [
            0
        ] * s._cfg_num_icache_buf_slots  # txn_id stored at each entry
        s._pending_next_icache_buf_head = 0  # head index (0 = empty)
        s._pending_next_icache_buf_tail = 0  # tail index (0 = empty)
        s._pending_next_icache_buf_count = 0  # number of entries
        s._pending_next_icache_free_list_head = 1  # head of free list (0 = empty)
        # R_FV12: build chain with explicit literals (avoid list(range()) and
        # const_func helper whose range() bound would violate R_FV02).
        # Inline construct loop is not checked by R_FV02.
        s._pending_next_icache_free_list_next = [0] * s._cfg_num_icache_buf_slots
        for _i in range(1, s._cfg_num_icache_entries):
            s._pending_next_icache_free_list_next[_i] = _i + 1
        s._pending_next_next_txn_id = 0  # Global txn_id counter
        # Registered state for the I-cache linked buffer (plan-set
        # 2026-09-03): written ONLY in @update_ff (reset + commit); the
        # persistence anchor for the _pending_next_* working copy above.
        # Separate list objects (no aliasing with _pending_next_*).
        s._state_icache_buf_vaddr = [0] * s._cfg_num_icache_buf_slots
        s._state_icache_buf_data = [0] * s._cfg_num_icache_buf_slots
        s._state_icache_buf_fault = [0] * s._cfg_num_icache_buf_slots
        s._state_icache_buf_fault_addr = [0] * s._cfg_num_icache_buf_slots
        s._state_icache_buf_state = [0] * s._cfg_num_icache_buf_slots
        s._state_icache_buf_next = [
            0
        ] * s._cfg_num_icache_buf_slots  # next pointer (0 = end)
        s._state_icache_buf_txn_id = [
            0
        ] * s._cfg_num_icache_buf_slots  # txn_id stored at each entry
        s._state_icache_buf_head = 0  # head index (0 = empty)
        s._state_icache_buf_tail = 0  # tail index (0 = empty)
        s._state_icache_buf_count = 0  # number of entries
        s._state_icache_free_list_head = 1  # head of free list (0 = empty)
        # R_FV12: same inline chain build as the _pending_next_* copy above.
        s._state_icache_free_list_next = [0] * s._cfg_num_icache_buf_slots
        for _i in range(1, s._cfg_num_icache_entries):
            s._state_icache_free_list_next[_i] = _i + 1
        s._state_next_txn_id = 0  # Registered txn_id counter

        # ----------------------------------------------------------------
        # Internal state --- Section 5.4
        # Double-buffered fetchBuf with merge register (B1)
        # ----------------------------------------------------------------
        # R_FV12: FetchStatus.Idle is a module-level IntEnum constant —
        # treated as a valid const initializer.
        s._state_status = FetchStatus.Idle
        s._state_pc = s._cfg_initial_pc
        # Single-owner FT pop (frozen scheme, 2026-10-09): the end_pc of the FT
        # whose pop was OWNED by the exit-redirect path.  While it matches the
        # current head's end_pc, the exhausted-range pop must NOT fire — one FT
        # is released EXACTLY once.  Set by the redirect, expires after one
        # cycle (cleared at the top of _fetch), so a dropped pop retries.
        s._state_pop_owner_ft = -1
        s._pending_next_pop_owner_ft = -1
        s._state_fetch_offset = 0
        s._state_fetch_buf = [0, 0]  # Double-buffered cache line data
        s._state_fetch_buf_pc = [0, 0]  # Aligned PC of each buffer
        s._state_fetch_buf_valid = [False, False]  # Per-buffer valid flags
        s._state_fetch_buf_active = 0  # Which buffer is active (0 or 1)
        s._state_fetch_buf_merge = (
            0  # Merge register for line boundary spanning
        )
        s._state_fetch_buf_merge_valid = False  # Merge register has valid data
        s._state_fetch_buf_merge_len = (
            0  # Number of valid bytes in merge register
        )
        s._state_delayed_commit = False
        s._state_interrupt_pending = False
        s._state_trap_pending = False
        s._state_fault_pending_valid = False
        s._state_fault_pending_data = 0
        # DECISION 1 (F3): faulting VA carried with a deferred fetch fault.
        s._state_fault_pending_data_addr = 0
        s._state_resteering = False
        s._state_predicted_branch = False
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
        s._pending_pc = s._cfg_initial_pc
        s._pending_fetch_offset = 0
        s._pending_fetch_buf = [0, 0]
        s._pending_fetch_buf_pc = [0, 0]
        s._pending_fetch_buf_valid = [False, False]
        s._pending_fetch_buf_fault = [0, 0]
        s._pending_fetch_buf_fault_addr = [0, 0]
        s._pending_fetch_buf_active = 0
        s._pending_fetch_buf_merge = 0
        s._pending_fetch_buf_merge_valid = False
        s._pending_fetch_buf_merge_len = 0
        s._pending_delayed_commit = False
        s._pending_fault_pending_valid = False
        s._pending_fault_pending_data = 0
        s._pending_fault_pending_data_addr = 0
        s._pending_resteering = False
        s._pending_predicted_branch = False
        # Plan-set 2026-08-27 (Grill decision FINAL — Bug B): per-cycle
        # "redirected" flag set by the uniform stop-and-jump at the FT end
        # (current_pc == ftq_end_pc and pred_target != 0).  Guards the
        # post-loop commit from clobbering _pending_pc = pred_target.
        s._pending_redirected = False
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
        s._pending_ftq_is_branch = False
        s._pending_ftq_predicted_taken = False
        s._pending_ftq_pred_target = 0
        # I6: `None` = no FTQ head this cycle (no known BB row).
        s._pending_ftq_bb_idx = None
        s._pending_ftq_end_pc = 0
        # v2 delta §1.1/§2.1: the FTQ head's window facts, latched per cycle
        # alongside the other pt_ftq_* fields so build_inst can derive
        # `slot = (pc - window_base) >> 1` and `is_member`.
        s._pending_ftq_window_base = 0
        s._pending_ftq_slots_valid = 0

        # ===================================================================
        # @update_ff --- Next-state commit (replaces latch_state)
        # ===================================================================

        @update_ff
        def up_per_thread_fetch():
            if s.reset:
                # Reset all registered state. R17: must exactly match the
                # initial value declared in construct.
                s._state_status = FetchStatus.Idle  # matches construct
                s._state_pc = s._cfg_initial_pc
                s._state_pop_owner_ft = -1
                s._pending_next_pop_owner_ft = -1
                s._state_fetch_offset = 0
                s._state_fetch_buf = [0, 0]
                s._state_fetch_buf_pc = [0, 0]
                s._state_fetch_buf_valid = [False, False]
                s._state_fetch_buf_active = 0
                s._state_fetch_buf_merge = 0
                s._state_fetch_buf_merge_valid = False
                s._state_fetch_buf_merge_len = 0
                s._state_delayed_commit = False
                s._state_interrupt_pending = False
                s._state_trap_pending = False
                s._pending_interrupt_pending = False
                s._pending_trap_pending = False
                s._state_fault_pending_valid = False
                s._state_fault_pending_data = 0
                s._state_fault_pending_data_addr = 0
                s._state_resteering = False
                s._state_predicted_branch = False
                # Reset fetch queue ring buffer. R17: match construct init
                # (whole-array assignment with [val] * cfg_N).
                s._state_fetch_queue_entries = [None] * s._cfg_fetch_queue_size
                s._state_fetch_queue_valid = [False] * s._cfg_fetch_queue_size
                s._state_fetch_queue_head = 0
                s._state_fetch_queue_tail = 0
                s._state_fetch_queue_count = 0

                # Reset next-state wires
                s._pending_status = FetchStatus.Idle  # matches construct
                s._pending_pc = s._cfg_initial_pc
                s._pending_fetch_offset = 0
                s._pending_fetch_buf = [0, 0]
                s._pending_fetch_buf_pc = [0, 0]
                s._pending_fetch_buf_valid = [False, False]
                s._pending_fetch_buf_fault = [0, 0]
                s._pending_fetch_buf_fault_addr = [0, 0]
                s._pending_fetch_buf_active = 0
                s._pending_fetch_buf_merge = 0
                s._pending_fetch_buf_merge_valid = False
                s._pending_fetch_buf_merge_len = 0
                s._pending_delayed_commit = False
                s._pending_fault_pending_valid = False
                s._pending_fault_pending_data = 0
                s._pending_fault_pending_data_addr = 0
                s._pending_resteering = False
                s._pending_predicted_branch = False
                s._pending_redirected = False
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
                s._pending_next_icache_buf_vaddr = [0] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_data = [0] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_fault = [0] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_fault_addr = [
                    0
                ] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_state = [0] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_next = [0] * s._cfg_num_icache_buf_slots
                s._pending_next_icache_buf_txn_id = [0] * s._cfg_num_icache_buf_slots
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
                s._pending_next_next_txn_id = 0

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
                s._state_icache_buf_state = [0] * s._cfg_num_icache_buf_slots
                s._state_icache_buf_next = [0] * s._cfg_num_icache_buf_slots
                s._state_icache_buf_txn_id = [0] * s._cfg_num_icache_buf_slots
                s._state_icache_buf_head = 0
                s._state_icache_buf_tail = 0
                s._state_icache_buf_count = 0
                s._state_icache_free_list_head = 1
                s._state_icache_free_list_next = [
                    0
                ] * s._cfg_num_icache_buf_slots
                for _i in range(1, s._cfg_num_icache_entries):
                    s._state_icache_free_list_next[_i] = _i + 1
                s._state_next_txn_id = 0

                # Reset pending buffers (R17: every state var needs a reset).
                s._pending_resp = None
                s._pending_ftq_is_branch = False
                s._pending_ftq_predicted_taken = False
                s._pending_ftq_pred_target = 0
                s._pending_ftq_bb_idx = None
                s._pending_ftq_end_pc = 0
                s._pending_ftq_window_base = 0
                s._pending_ftq_slots_valid = 0
            else:
                # Commit: copy _next_* to _*
                s._state_status = s._pending_status
                s._state_pc = s._pending_pc
                s._state_pop_owner_ft = s._pending_next_pop_owner_ft
                # Single-owner FT pop: the ownership window is exactly ONE
                # committed cycle regardless of whether _fetch runs (the
                # redirect parks the thread in FtqWait, where _fetch is not
                # called — an expiry placed in _fetch would never fire and the
                # stale-head pop would be suppressed forever -> livelock).
                s._pending_next_pop_owner_ft = -1
                s._state_fetch_offset = s._pending_fetch_offset
                s._state_fetch_buf = list(s._pending_fetch_buf)
                s._state_fetch_buf_pc = list(s._pending_fetch_buf_pc)
                s._state_fetch_buf_valid = list(s._pending_fetch_buf_valid)
                s._state_fetch_buf_active = s._pending_fetch_buf_active
                s._state_fetch_buf_merge = s._pending_fetch_buf_merge
                s._state_fetch_buf_merge_valid = (
                    s._pending_fetch_buf_merge_valid
                )
                s._state_fetch_buf_merge_len = s._pending_fetch_buf_merge_len
                s._state_delayed_commit = s._pending_delayed_commit
                s._state_fault_pending_valid = s._pending_fault_pending_valid
                s._state_fault_pending_data = s._pending_fault_pending_data
                s._state_fault_pending_data_addr = (
                    s._pending_fault_pending_data_addr
                )
                s._state_resteering = s._pending_resteering
                s._state_predicted_branch = s._pending_predicted_branch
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
                s._state_icache_buf_vaddr = list(s._pending_next_icache_buf_vaddr)
                s._state_icache_buf_data = list(s._pending_next_icache_buf_data)
                s._state_icache_buf_fault = list(s._pending_next_icache_buf_fault)
                s._state_icache_buf_fault_addr = list(
                    s._pending_next_icache_buf_fault_addr
                )
                s._state_icache_buf_state = list(s._pending_next_icache_buf_state)
                s._state_icache_buf_next = list(s._pending_next_icache_buf_next)
                s._state_icache_buf_txn_id = list(s._pending_next_icache_buf_txn_id)
                s._state_icache_buf_head = s._pending_next_icache_buf_head
                s._state_icache_buf_tail = s._pending_next_icache_buf_tail
                s._state_icache_buf_count = s._pending_next_icache_buf_count
                s._state_icache_free_list_head = s._pending_next_icache_free_list_head
                s._state_icache_free_list_next = list(
                    s._pending_next_icache_free_list_next
                )
                s._state_next_txn_id = s._pending_next_next_txn_id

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

        # Ensure squash_ifc always runs AFTER tick_ifc so do_squash
        # overwrites _pending_pc with the correct redirect PC after _fetch
        # has processed the previous fetch.  Under det=0 the scheduler may
        # otherwise let _fetch advance _pending_pc past the redirect target.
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
        elif ctrl_req.cmd == "flush_fetch":
            # ADR 0011: store-to-fetch coherence — invalidate fetch/merge
            # buffers without redirecting PC, so the next fetch re-reads
            # memory (self-modifying-code eventuality).
            s.flush_fetch_buffers()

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
        # Initialise response accumulator (reads from _next_* for
        # same-cycle visibility after do_squash)
        active = s._pending_fetch_buf_active
        s._pending_resp = PerThreadFetchTickResp(
            pt_new_fetch_status=s._pending_status.value,
            pt_new_pc=s._pending_pc,
            pt_new_fetch_offset=s._pending_fetch_offset,
            pt_new_fetch_buffer_valid=s._pending_fetch_buf_valid[active],
            pt_new_fetch_buffer_pc=s._pending_fetch_buf_pc[active],
            pt_new_delayed_commit=s._pending_delayed_commit,
            pt_new_interrupt_pending=s._state_interrupt_pending
            or s._pending_interrupt_pending,
            pt_new_stalls_decode=tick_req.pt_stalls_decode,
            pt_new_stalls_drain=tick_req.pt_stalls_drain,
            pt_new_fault_pending_valid=s._pending_fault_pending_valid,
            pt_new_fault_pending_data=s._pending_fault_pending_data,
            pt_new_resteering=s._pending_resteering,
            pt_new_cache_line_valid=False,
            pt_new_cache_line_pc=0,
            pt_new_predicted_branch=s._pending_predicted_branch,
            pt_new_num_inst=0,
            pt_new_fetch_queue_size=s._pending_fetch_queue_count,
            pt_icache_req_valid=False,
            pt_icache_req_vaddr=0,
            pt_icache_req_txn_id=0,
            pt_bac_resteer_req_valid=False,
            pt_bac_resteer_req_pc=0,
            pt_ftq_pop_req=False,
            pt_ftq_clear_head_history=False,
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
            # Logically-correct stall (user directive, 2026-09-10): fetch must
            # NEVER extract or emit downstream without a valid FTQ head that
            # defines the FT boundary.  With no head, every FT-boundary/exit
            # test inside _fetch is `if pt_ftq_head_valid:`-gated, so the
            # extraction loop would have NO boundary at all and would emit
            # instructions with is_exit=0/ptgt=0 — i.e. fabricate a
            # fall-through that the pipeline later has to squash.  Stall
            # instead: emit NO instruction downstream and wait for the head.
            # Recovery is the existing FtqWait->Running transition
            # (checkSignalsAndUpdate Priority 7), which fires as soon as a
            # valid head is available.
            if not tick_req.pt_ftq_head_valid:
                s._pending_status = FetchStatus.FtqWait
            else:
                s._fetch(tick_req)

        # Phase 3: Build final response
        resp = s._pending_resp
        resp.pt_new_fetch_status = s._pending_status.value
        resp.pt_new_pc = s._pending_pc
        resp.pt_new_fetch_offset = s._pending_fetch_offset
        resp.pt_new_fetch_buffer_valid = s._pending_fetch_buf_valid[
            s._pending_fetch_buf_active
        ]
        resp.pt_new_fetch_buffer_pc = s._pending_fetch_buf_pc[
            s._pending_fetch_buf_active
        ]
        resp.pt_new_delayed_commit = s._pending_delayed_commit
        resp.pt_new_interrupt_pending = (
            s._state_interrupt_pending or s._pending_interrupt_pending
        )
        resp.pt_new_fault_pending_valid = s._pending_fault_pending_valid
        resp.pt_new_fault_pending_data = s._pending_fault_pending_data
        resp.pt_new_resteering = s._pending_resteering
        resp.pt_new_cache_line_valid = False
        resp.pt_new_cache_line_pc = 0
        resp.pt_new_predicted_branch = s._pending_predicted_branch
        resp.pt_new_fetch_queue_size = s._pending_fetch_queue_count

        if s._state_status != s._pending_status:
            resp.pt_status_change = True

        # Plan-set 2026-08-28 round 4 (FTQ-peek-driven I-cache request):
        # the ONLY second I-cache request source is the FTQ peek (the next
        # FT's line), replacing the blind linear prefetch.  One request
        # source per cycle per thread (demand XOR peek) — the single-slot
        # _next_caller_icache_req is no longer a two-writer race.
        # Must run before s._pending_resp is cleared below.
        s._issue_peek_icache_request(tick_req)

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
          Priority 6: Squashing -> Running (or FtqWait if FTQ empty)
          Priority 7: FtqWait -> Running (if FTQ non-empty)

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

        # Priority 3a: TrapPending -> Running/FtqWait (when trap_pending cleared)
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
                if not tick_req.pt_stalls_drain:
                    if tick_req.pt_ftq_head_valid:
                        s._pending_status = FetchStatus.Running
                    else:
                        s._pending_status = FetchStatus.FtqWait
                    return True

        # Priority 4: decode squash -> do_squash(), return
        # Decode squash is also handled at the FetchCL level.

        # Priority 5: drain stall check -> Idle (if not in wait states)
        # Spec reference: Section 2.11 Priority 5
        if tick_req.pt_stalls_drain:
            if s._pending_status not in (
                FetchStatus.IcacheAccessComplete,
                FetchStatus.TrapPending,
                FetchStatus.FtqWait,
                FetchStatus.QuiescePending,
                FetchStatus.Squashing,
            ):
                s._pending_status = FetchStatus.Idle
                return old_status != FetchStatus.Idle

        # Priority 6: Squashing -> Running (or FtqWait if FTQ empty)
        # Spec reference: Section 2.11 Priority 6
        # Must gate on _* (committed state) to guarantee the Squashing
        # transient persists through at least one @update_ff commit.
        # Using _pending_status would allow do_squash + tick in the same
        # cycle to skip Squashing entirely.
        if s._state_status == FetchStatus.Squashing:
            if not tick_req.pt_stalls_drain:
                if (
                    s._pending_fetch_queue_count == 0
                    and not tick_req.pt_stalls_decode
                ):
                    s._pending_status = FetchStatus.FtqWait
                else:
                    s._pending_status = FetchStatus.Running
                # Clear delayedCommit when leaving Squashing (Section 2.11)
                if s._state_status == FetchStatus.Squashing:
                    s._pending_delayed_commit = False
                return True

        # Priority 7: FtqWait -> Running (if FTQ head covers current PC)
        # Spec reference: Section 2.11 Priority 7
        # Only transition when a valid FTQ head entry is available AND the
        # current PC falls within the FTQ range.  This prevents a premature
        # BAC resteer when the FTQ pop from the previous extraction hasn't
        # been committed yet (1-cycle latency through @update_ff).
        if s._pending_status == FetchStatus.FtqWait:
            if not tick_req.pt_stalls_drain and tick_req.pt_ftq_head_valid:
                # If the current PC has exceeded the FTQ head's end_pc
                # (e.g., after a decode squash that redirected to a new PC
                # without popping the stale FTQ head), transition to Running
                # so that _fetch() will detect pc >= ftq_end_pc, pop the
                # stale FTQ head, and request a BAC resteer to fetch a new
                # target covering the redirected PC. Without this, FtqWait
                # would deadlock waiting for an FTQ head that never matches.
                # The pc < ftq_end_pc case is the normal transition.
                s._pending_status = FetchStatus.Running
                return True

        # Priority 8: Idle -> Running (if FTQ head valid)
        # Spec reference: Section 2.11 — FTQ head availability starts fetch
        if s._pending_status == FetchStatus.Idle:
            if tick_req.pt_ftq_head_valid and not tick_req.pt_stalls_drain:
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
        Invalidates both fetch buffers and merge register.
        Writes to _pending_* variables (_pending_pc, _pending_fetch_offset,
        _pending_status, _pending_delayed_commit, _pending_resteering,
        _pending_fetch_buf_*, _pending_fault_pending_*) plus
        _icache_buf_squash(); @update_ff commits to _* at cycle end.

        Args:
            new_pc: The new PC to redirect fetch to.
        """
        s._pending_pc = new_pc
        s._pending_fetch_offset = 0
        s._pending_status = FetchStatus.Squashing
        _fq_next_clear(s)
        s._pending_delayed_commit = True
        s._pending_resteering = False
        s._pending_fetch_buf_valid = [False, False]
        s._pending_fetch_buf_fault = [0, 0]
        s._pending_fetch_buf_fault_addr = [0, 0]
        s._pending_fetch_buf_merge_valid = False
        s._pending_fault_pending_valid = False
        s._pending_fault_pending_data = 0
        s._pending_fault_pending_data_addr = 0
        # Squash I-cache linked buffer entries
        s._icache_buf_squash()

    # ==================================================================
    # flush_fetch_buffers() --- ADR 0011 store-to-fetch coherence
    # ==================================================================

    def flush_fetch_buffers(s):
        """Invalidate the fetch/merge buffers without redirecting PC.

        ADR 0011 (store-to-fetch coherence): any committed store invalidates
        the per-thread fetch and merge buffers so the next fetch re-reads
        memory instead of serving a stale cached line.  Self-modifying code
        must be observed eventuality (rv64uziccid-p-ziccid).  fence.i reaches
        the same end via its serialize-after squash (do_squash) — this method
        is not called for fence.i directly.

        Unlike do_squash(), this does NOT change _pending_pc, fetch status, or
        the fetch queue — fetch simply re-fetches the current PC from memory.
        Also squashes the I-Cache linked buffer so an in-flight stale response
        cannot re-fill the shadow buffer after the flush.

        Writes to _pending_* variables (_pending_fetch_buf_valid,
        _pending_fetch_buf_merge_valid) plus _icache_buf_squash();
        @update_ff commits to _* at cycle end.
        """
        s._pending_fetch_buf_valid = [False, False]
        s._pending_fetch_buf_fault = [0, 0]
        s._pending_fetch_buf_fault_addr = [0, 0]
        s._pending_fetch_buf_merge_valid = False
        # Cancel in-flight I-Cache linked-buffer entries (same rationale as
        # do_squash: a stale response must not repopulate the buffers).
        s._icache_buf_squash()

    # ==================================================================
    # _fetch() --- Section 2.4, 2.8
    # Instruction extraction loop (simplified for RISC-V).
    # ==================================================================

    def _fetch(s, tick_req):
        """Instruction extraction loop.

        Spec reference: Section 2.4 Fetch Loop, Section 2.8 Per-Thread Fetch.
        Simplified for RISC-V: fixed 4-byte instructions, no macro-ops,
        no micro-op ROM, no variable-width.
        Uses double-buffered fetchBuf with merge register for line
        boundary spanning.

        Reads from _next_* for same-cycle visibility.

        Args:
            tick_req: PerThreadFetchTickReq with current per-thread state.
        """
        # FETCH-N1: IcacheAccessComplete resolves to Running at next cycle
        # boundary (Section 5.1, single-phase FSM update).
        # Fall through to instruction extraction — the shadow buffer was
        # populated by _process_cache_completion in the same @update_once.

        # Plan-set 2026-08-27 (Bug B): per-cycle redirected flag.  Reset at
        # the start of each fetch; set by the uniform stop-and-jump at the FT
        # end.  Guards the post-loop commit from clobbering _pending_pc.
        s._pending_redirected = False

        # Spec change 5: Set is_branch from FTQ head entry for build_inst()
        s._pending_ftq_is_branch = tick_req.pt_ftq_is_branch
        s._pending_ftq_predicted_taken = tick_req.pt_ftq_predicted_taken
        s._pending_ftq_pred_target = tick_req.pt_ftq_pred_target
        s._pending_ftq_bb_idx = tick_req.pt_ftq_bb_idx
        s._pending_ftq_end_pc = tick_req.pt_ftq_end_pc
        # v2 delta §1.1: the window facts ride the head; latch them here so
        # every build_inst site in this cycle sees the same base/bitmap.
        s._pending_ftq_window_base = getattr(tick_req, "pt_ftq_window_base", 0)
        s._pending_ftq_slots_valid = getattr(tick_req, "pt_ftq_slots_valid", 0)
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
            fault_inst = s.build_inst(
                pc=s._pending_pc,
                next_pc=s._pending_pc + s._cfg_inst_size,
                fault=s._pending_fault_pending_data,
                fault_addr=s._pending_fault_pending_data_addr,
                ftq_is_branch=s._pending_ftq_is_branch,
                ftq_predicted_taken=s._pending_ftq_predicted_taken,
                ftq_pred_target=s._pending_ftq_pred_target,
                ftq_bb_idx=s._pending_ftq_bb_idx,
                ftq_end_pc=s._pending_ftq_end_pc,
                ftq_window_base=s._pending_ftq_window_base,
                ftq_slots_valid=s._pending_ftq_slots_valid,
            )
            s._pending_fault_pending_valid = False
            s._pending_resp.pt_activity = True
            return

        # Check for pending interrupt (unless delayed_commit)
        # Spec reference: Section 2.11 Priority 3
        if (
            s._state_interrupt_pending or s._pending_interrupt_pending
        ) and not s._pending_delayed_commit:
            s._pending_status = FetchStatus.TrapPending
            return

        # Check FTQ range (decoupled mode, Section 2.1/2.9)
        # Spec reference: Section 2.9 BAC Resteer Protocol
        if tick_req.pt_ftq_head_valid:
            # Lower-bound check: PC must be within FTQ entry range
            if s._pending_pc < tick_req.pt_ftq_start_pc:
                # PC is below FTQ range -- the FTQ head doesn't cover the
                # current PC.  This happens when a squash redirect sets the
                # PC to a value that the FTQ doesn't cover (e.g., after a
                # trap squash recovery, the FTQ has stale entries from a
                # different bacPC).  Request a BAC resteer to the current
                # PC so BAC regenerates the FTQ from the correct address.
                # The stale FTQ head is popped and BAC is redirected.
                s._pending_resp.pt_bac_resteer_req_valid = True
                s._pending_resp.pt_bac_resteer_req_pc = s._pending_pc
                s._pending_resp.pt_ftq_pop_req = True
                s._pending_resp.pt_ftq_clear_head_history = True
                # ADR0018: the peek is advanced by the I-cache prefetch, not pop.
                s._pending_status = FetchStatus.FtqWait
                return
            # Upper-bound check: PC has exceeded FTQ entry
            # Just pop the exhausted head and continue to the next entry.
            # Do NOT request a BAC resteer here - the resteer would squash
            # ALL FTQ entries (including valid ones for subsequent PCs),
            # causing an infinite squash-refill loop. The next FTQ entry
            # should cover the current PC (BAC generates contiguous entries).
            # Frozen scheme (2026-09-10): end_pc is now EXCLUSIVE, so the
            # consumed-range test is `>=`.  The exit branch itself sits at
            # end_pc - inst_size (< end_pc) and is therefore still fetched
            # (and reaches Decode for BTB-miss handling); the redirect/pop
            # happens inside the loop via the exit test, or here once pc has
            # advanced past end_pc.
            if (
                s._pending_pc >= tick_req.pt_ftq_end_pc
                and tick_req.pt_ftq_end_pc != s._state_pop_owner_ft
            ):
                s._pending_resp.pt_ftq_pop_req = True
                s._pending_resp.pt_ftq_clear_head_history = True
                s._pending_status = FetchStatus.FtqWait
                return

        # Check fetch buffer: if miss, initiate cache line fetch
        # Spec reference: Section 2.2 Cache Line Fetch
        if not s._pending_fetch_buf_valid[
            s._pending_fetch_buf_active
        ] or not s._buffer_hit(s._pending_pc):
            s._fetch_cache_line(tick_req)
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
        current_pc = s._pending_pc

        for _ in range(s._cfg_fetch_width):
            if insts_fetched >= remaining_budget:
                break
            # Check fetch queue capacity
            if s._pending_fetch_queue_count >= s._cfg_fetch_queue_size:
                break

            # Check decode stall (back-pressure)
            if tick_req.pt_stalls_decode:
                break

            # FTQ boundary check: stop fetching if current_pc has reached
            # the end of the FTQ entry.  Without this check, the fetch
            # loop would overshoot end_pc and fetch instructions from
            # the next FTQ entry without popping the current one first,
            # causing UB-RESTEER and stale head desync.
            # Frozen scheme (2026-09-10): end_pc exclusive -> `>=`.
            if (
                tick_req.pt_ftq_head_valid
                and current_pc >= tick_req.pt_ftq_end_pc
                and tick_req.pt_ftq_end_pc != s._state_pop_owner_ft
            ):
                break

            # Check if we have enough data in the active buffer
            # RVC per-instruction size (Fetch Block Spec §2.5): a 32-bit
            # (base) instruction has bits[1:0] == 0b11; a 16-bit compressed
            # (RVC) instruction has bits[1:0] != 0b11.  Fetch uses the size
            # to advance PC and to detect line-boundary spanning.
            active = s._pending_fetch_buf_active
            byte_off = current_pc - s._pending_fetch_buf_pc[active]
            # Keep the state offset in sync so _prepare_merge() (which reads
            # s._pending_fetch_offset) sees the current byte position.
            s._pending_fetch_offset = byte_off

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
                    ftq_is_branch=s._pending_ftq_is_branch,
                    ftq_predicted_taken=s._pending_ftq_predicted_taken,
                    ftq_pred_target=s._pending_ftq_pred_target,
                    ftq_bb_idx=s._pending_ftq_bb_idx,
                    ftq_end_pc=s._pending_ftq_end_pc,
                    ftq_window_base=s._pending_ftq_window_base,
                    ftq_slots_valid=s._pending_ftq_slots_valid,
                )
                insts_fetched += 1
                s._pending_resp.pt_activity = True
                current_pc = current_pc + 4
                break
            hw = (s._pending_fetch_buf[active] >> (byte_off * 8)) & 0xFFFF
            inst_size = 2 if (hw & 0x3) != 0x3 else 4

            # P2 (within-line fetch-fault surfacing, Fetch_Block_Spec §3.9):
            # the ACTIVE fetch line carries a translation fault (ADR0018
            # line attribution).  Surface it on the FIRST instruction fetched
            # from this line, then stop the fetch loop for the line — one
            # fault DynInst per faulted-line encounter, NOT one per
            # instruction.  fault_addr (mtval) is the line VA
            # (_pending_fetch_buf_fault_addr[active]) so handle_fault maps the
            # right page.  ADR0018's straddle-surfacing (_merge_fault below)
            # is kept for the mapped-line-last-instruction case.
            _f = s._surface_faulted_line(current_pc, inst_size, active)
            if _f:
                if _f == "surfaced":
                    insts_fetched += 1
                    s._pending_resp.pt_activity = True
                    s._pending_status = FetchStatus.TrapPending
                break

            remaining = s._cfg_cache_blk_size - byte_off

            # Line boundary handling: prepare merge if near end of line
            if remaining == 0:
                # Exact line boundary: _prepare_merge() swaps to the shadow
                # buffer (the prefetched next line).
                if not s._prepare_merge():
                    # Shadow buffer not ready: stall (data_stall)
                    break
                # Recompute size from the new active buffer.
                active = s._pending_fetch_buf_active
                byte_off = current_pc - s._pending_fetch_buf_pc[active]
                hw = (s._pending_fetch_buf[active] >> (byte_off * 8)) & 0xFFFF
                inst_size = 2 if (hw & 0x3) != 0x3 else 4
                # P2: _prepare_merge() may have swapped us INTO a faulted next
                # line (the mapped line's last instruction ended exactly at
                # the boundary — no straddle).  Surface that line's fault on
                # its first instruction, like the within-line site above.
                _f = s._surface_faulted_line(current_pc, inst_size, active)
                if _f:
                    if _f == "surfaced":
                        insts_fetched += 1
                        s._pending_resp.pt_activity = True
                        s._pending_status = FetchStatus.TrapPending
                    break
            elif inst_size == 4 and remaining < 4:
                # A 32-bit instruction can span a 64-byte cache line (e.g.
                # when a 16-bit RVC instruction leaves it at byte offset 62).
                # 16-bit instructions are 2-byte aligned and never straddle
                # a line, so the merge path is only entered for 32-bit ones.
                if not s._prepare_merge():
                    # Shadow buffer not ready: stall (data_stall)
                    break
                if s._pending_fetch_buf_merge_valid:
                    # Use merge register data as machInst
                    next_pc = current_pc + inst_size
                    merge_machInst = s._pending_fetch_buf_merge & 0xFFFFFFFF
                    # ADR0018 (line-attributed fetch fault): this instruction
                    # is the one that straddles from the current line into the
                    # NEXT (shadow) line.  If that next line carries a fetch
                    # fault, the fault belongs to THIS instruction only (the
                    # "last instruction at the end of the line that crosses
                    # into the faulted line") — not to every instruction in
                    # the current line.
                    _merge_shadow = 1 - s._pending_fetch_buf_active
                    _merge_fault = s._pending_fetch_buf_fault[_merge_shadow]
                    _merge_fault_addr = s._pending_fetch_buf_fault_addr[
                        _merge_shadow
                    ]
                    inst = s.build_inst(
                        pc=current_pc,
                        next_pc=next_pc,
                        fault=_merge_fault,
                        fault_addr=_merge_fault_addr if _merge_fault else 0,
                        ftq_is_branch=s._pending_ftq_is_branch,
                        ftq_predicted_taken=s._pending_ftq_predicted_taken,
                        ftq_pred_target=s._pending_ftq_pred_target,
                        ftq_bb_idx=s._pending_ftq_bb_idx,
                        ftq_end_pc=s._pending_ftq_end_pc,
                        ftq_window_base=s._pending_ftq_window_base,
                        ftq_slots_valid=s._pending_ftq_slots_valid,
                        machInst=merge_machInst,
                        inst_size=inst_size,
                    )
                    insts_fetched += 1
                    s._pending_resp.pt_activity = True
                    s._pending_fetch_buf_merge_valid = False
                    # Plan-set 2026-08-27 (Grill decision FINAL — Bug A):
                    # uniform stop-and-jump at the FT end (merge-path site).
                    # When the fetched instruction IS the exit branch
                    # (current_pc == ftq_end_pc) and the FT ends at a branch
                    # (pred_target != 0), redirect the next-cycle PC to the
                    # predicted target (the next FT's start), pop the consumed
                    # FT head, and wait.  Applies to BOTH taken and not-taken
                    # exits (the not-taken case's pred_target = end_pc +
                    # inst_size; the taken case's pred_target is the branch
                    # target — especially BACKWARD targets BEFORE end_pc, which
                    # the linear continuation would skip).
                    if (
                        tick_req.pt_ftq_head_valid
                        and current_pc + inst_size == s._pending_ftq_end_pc
                        and s._pending_ftq_pred_target != 0
                    ):
                        s._pending_pc = s._pending_ftq_pred_target
                        s._pending_redirected = True
                        # Single-owner FT pop (merge-path site).
                        s._pending_next_pop_owner_ft = s._pending_ftq_end_pc
                        s._pending_resp.pt_ftq_pop_req = True
                        s._pending_resp.pt_ftq_clear_head_history = True
                        s._pending_status = FetchStatus.FtqWait
                        break
                    current_pc = next_pc
                    if s._pending_predicted_branch:
                        s._pending_predicted_branch = False
                        break
                    continue

            # For RISC-V: 2-byte (compressed) or 4-byte (base) instructions
            # Spec reference: Section 9.1 RISC-V only (RVC 2/4-byte support)
            next_pc = current_pc + inst_size

            # Check if we've exhausted the current fetch buffer
            if byte_off >= s._cfg_cache_blk_size or byte_off < 0:
                s._pending_pc = current_pc
                s._pending_fetch_offset = 0
                s._pending_fetch_buf_valid[active] = False
                s._fetch_cache_line(tick_req)
                return

            # Create DynInst via build_inst()
            # Spec reference: Section 2.5 DynInst Creation
            inst = s.build_inst(
                pc=current_pc,
                next_pc=next_pc,
                ftq_is_branch=s._pending_ftq_is_branch,
                ftq_predicted_taken=s._pending_ftq_predicted_taken,
                ftq_pred_target=s._pending_ftq_pred_target,
                ftq_bb_idx=s._pending_ftq_bb_idx,
                ftq_end_pc=s._pending_ftq_end_pc,
                ftq_window_base=s._pending_ftq_window_base,
                ftq_slots_valid=s._pending_ftq_slots_valid,
                machInst=s._extract_inst(current_pc),
                inst_size=inst_size,
            )

            insts_fetched += 1
            s._pending_resp.pt_activity = True

            # Fetch pre-decode reconciliation (Spec Section 3.4)
            # Control miss: the FT was predicted TAKEN but the instruction
            # carrying that prediction is not a control instruction at all.
            #
            # v2 delta §2.3: this trigger must be RE-EXPRESSED.  The landed
            # predicate was
            #     `(not is_branch) and end_of_bb and ftq_predicted_taken`
            # which under v2 has an ALWAYS-FALSE first conjunct: mark ① is
            # the conjunction `end_of_bb = is_exit ∧ ftq_is_branch`, so
            # end_of_bb now IMPLIES is_branch and the check would silently
            # stop detecting this class.
            #
            # The v2 form is a pre-decode fact about the EXIT instruction:
            # "a predicted-taken FT whose exit is not a control
            # instruction".  Only the exit instruction can carry
            # fd_inst_pred_taken (delta §2.1 keeps the prediction
            # exit-scoped), so gating on pred_taken + !is_branch is exactly
            # that trigger and stays correct for interior members, which
            # never inherit the FT-level prediction.
            if (
                inst.fd_inst_pred_taken
                and not inst.fd_inst_is_branch
            ):
                s._pending_resp.pt_bac_resteer_req_valid = True
                s._pending_resp.pt_bac_resteer_req_pc = next_pc
                s._pending_resp.pt_ftq_pop_req = True
                s._pending_resp.pt_ftq_clear_head_history = True
                s._pending_status = FetchStatus.FtqWait
                break

            # Plan-set 2026-08-27 (Grill decision FINAL — Bug A): uniform
            # stop-and-jump at the FT end (main-path site).  When the fetched
            # instruction IS the exit branch (current_pc == ftq_end_pc) and
            # the FT ends at a branch (pred_target != 0), redirect the
            # next-cycle PC to the predicted target (the next FT's start),
            # pop the consumed FT head, and wait.  Applies to BOTH taken and
            # not-taken exits.  Runs AFTER the pre-decode reconciliation
            # control-miss check so mispredictions still resteer via the
            # correction path; this only fixes the correctly-predicted
            # redirect (fetch follows the FTQ).
            if (
                tick_req.pt_ftq_head_valid
                and current_pc + inst_size == s._pending_ftq_end_pc
                and s._pending_ftq_pred_target != 0
            ):
                s._pending_pc = s._pending_ftq_pred_target
                s._pending_redirected = True
                # Single-owner FT pop: this redirect owns the pop for this FT.
                s._pending_next_pop_owner_ft = s._pending_ftq_end_pc
                s._pending_resp.pt_ftq_pop_req = True
                s._pending_resp.pt_ftq_clear_head_history = True
                s._pending_status = FetchStatus.FtqWait
                break

            # Check predicted branch --- stop fetching after predicted taken
            # Spec reference: Section 2.4 Branch Prediction
            if s._pending_predicted_branch:
                s._pending_predicted_branch = False
                break

            # Advance PC
            current_pc = next_pc
            byte_off += inst_size

        # Update PC and offset for next cycle
        if insts_fetched > 0:
            # Plan-set 2026-08-27 (Bug B): guard the post-loop commit.  The
            # normal linear-stop commit records the next-unfetched PC after a
            # multi-instruction scan; it must NOT clobber the deliberate
            # stop-and-jump's _pending_pc = pred_target (the _redirected
            # flag is set by the stop-and-jump sites).
            if not s._pending_redirected:
                s._pending_pc = current_pc
            s._pending_fetch_offset = byte_off

            # Pop FTQ entry if we've consumed it (Section 2.1)
            # Spec change 3/8: clear_head_history before popHead on normal match
            # Frozen scheme (2026-09-10): end_pc exclusive -> `>=`.
            if (
                tick_req.pt_ftq_head_valid
                and current_pc >= tick_req.pt_ftq_end_pc
                and tick_req.pt_ftq_end_pc != s._state_pop_owner_ft
            ):
                s._pending_resp.pt_ftq_pop_req = True
                s._pending_resp.pt_ftq_clear_head_history = True
                # ADR0018: the peek is advanced by the I-cache prefetch, not pop.
                # Go to FtqWait — the FTQ entry was consumed and pop was
                # requested.  Stay FtqWait until a new FTQ head with a
                # range covering the current PC is available, preventing
                # a premature BAC resteer on the next fetch cycle.
                s._pending_status = FetchStatus.FtqWait

        s._pending_resp.pt_new_num_inst = insts_fetched

        # Clear per-cycle temporaries
        s._pending_ftq_is_branch = False
        s._pending_ftq_predicted_taken = False
        s._pending_ftq_pred_target = 0
        s._pending_ftq_window_base = 0
        s._pending_ftq_slots_valid = 0

    # ==================================================================
    # _fetch_cache_line() --- Section 2.2
    # ==================================================================

    def _fetch_cache_line(s, tick_req):
        """Initiate a cache line fetch.

        Spec reference: Section 2.2 Cache Line Fetch.
        Double-buffered: writes I-cache response to shadow buffer.
        Uses I-cache linked buffer for tracking outstanding requests.

        Reads from _next_* for same-cycle visibility.
        Writes only to _next_*; @update_ff commits to _*.

        Args:
            tick_req: PerThreadFetchTickReq with current per-thread state.
        """
        # Guard: pending interrupt (unless delayed_commit)
        # Spec reference: Section 2.11 Priority 3
        if (
            s._state_interrupt_pending or s._pending_interrupt_pending
        ) and not s._pending_delayed_commit:
            s._pending_status = FetchStatus.TrapPending
            return

        # Align PC to fetch buffer boundary
        aligned_pc = s._align_to_buffer(s._pending_pc)

        # Check shadow buffer: if valid and same PC, swap to it
        shadow = 1 - s._pending_fetch_buf_active
        if (
            s._pending_fetch_buf_valid[shadow]
            and s._pending_fetch_buf_pc[shadow] == aligned_pc
        ):
            s._pending_fetch_buf_active = shadow
            s._pending_fetch_offset = s._pending_pc - aligned_pc
            s._pending_status = FetchStatus.Running
            return

        # Check if request already pending for this vaddr
        if s._icache_buf_has_pending(aligned_pc):
            # Already waiting for this line --- stay in Running,
            # I-cache linked buffer tracks the outstanding request
            return

        # Allocate I-cache linked buffer entry
        txn_id = s._icache_buf_allocate(aligned_pc)
        if txn_id == 0:
            # No free entry (all slots Discarded draining, or prefetches
            # filled the buffer).  Do NOT issue a txn_id=0 request — the TB
            # echoes 0 back, find_by_txn_id(0) returns 0, the response is
            # silently dropped, and the entry never frees, leaking the slot
            # forever.  Stay in Running and retry when a slot frees.
            return

        # Stay in Running; I-cache linked buffer tracks the outstanding
        # request.  When the response arrives, _process_cache_completion()
        # transitions to IcacheAccessComplete.
        s._pending_pc = s._pending_pc
        s._pending_fetch_buf_valid[shadow] = False

        # Signal I-cache request in response
        # Plan-set 2026-08-28 (v3): carry the allocated txn_id (the entry
        # index) so the response matches the exact entry.
        s._pending_resp.pt_icache_req_valid = True
        s._pending_resp.pt_icache_req_vaddr = aligned_pc
        s._pending_resp.pt_icache_req_txn_id = txn_id

    # ==================================================================
    # _process_cache_completion() --- Section 2.2
    # ==================================================================

    def _process_cache_completion(s, icache_resp):
        """Process I-cache response.

        Spec reference: Section 2.2 Cache Line Fetch.
        Writes I-cache response data to shadow buffer.
        Uses I-cache linked buffer for tracking outstanding requests.
        Faults now come from icache_resp_fault (ITLB handled by I-cache).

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
        if _fault_addr == 0:
            # ADR0018 / Spike parity (Spike translates each insn parcel): the
            # faulting address is the REQUESTED line's VA (e.g. the straddle
            # tail 0x5000), NOT the fetch PC — the trap handler must map THE
            # page containing this line.  Fall back to _pending_pc only when
            # the entry has no vaddr (defensive).
            _fault_addr = s._pending_next_icache_buf_vaddr[idx] or s._pending_pc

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
        s._icache_buf_write_response(idx, resp_data, resp_fault)

        # Also write directly to shadow fetch buffer for immediate use
        shadow = 1 - s._pending_fetch_buf_active
        if resp_data is not None:
            s._pending_fetch_buf[shadow] = resp_data
            # Use the REQUESTED line address (from the linked-buffer entry),
            # NOT align(_pending_pc): the response may be for a pipelined
            # prefetch of the NEXT line while _pending_pc still points into
            # the active line (RVC merge case).  align(_pending_pc) would
            # mislabel a prefetched next line as the current line, making
            # _prepare_merge() unable to find the spanning line.
            s._pending_fetch_buf_pc[shadow] = s._cache_line_alignPC(
                s._pending_next_icache_buf_vaddr[idx]
            )
            s._pending_fetch_buf_valid[shadow] = True

        s._pending_fetch_offset = (
            s._pending_pc - s._pending_fetch_buf_pc[shadow]
        )

        # Transition to IcacheAccessComplete (FETCH-N1)
        # Spec reference: Section 5.1 Single-Phase FSM Update
        s._pending_status = FetchStatus.IcacheAccessComplete

    def _issue_peek_icache_request(s, tick_req):
        """Issue the I-cache request for the NEXT FT's line from the FTQ peek.

        Plan-set 2026-08-28 round 4 (FTQ-peek-driven I-cache request):
        the ONLY second I-cache request source.  The peek (the next-FT
        entry at the SM peek cursor's position) provides the actual next
        fetch-target line — INCLUDING non-sequential targets (branch
        targets), which the deleted linear prefetch (_pipeline_icache_accesses
        §3.10) got wrong.  One request source per cycle per thread (demand
        XOR peek).

        Gating: peek valid AND NOT peek read-stall AND peek line != current
        fetch line (skip duplicate) AND no pending request for the peek line
        AND the peek line is not behind the current fetch position.

        On issue: allocate the peek line, set the request.  The peek is
        advanced by the SAME-CYCLE 3-action at the FTQ-pop sites (each pop
        site sets pt_ftq_peek_advance), NOT here — keeping the peek at most
        ONE FT ahead and bounding outstanding ahead-prefetches.

        Reads from _next_* for same-cycle visibility.
        """
        # ADR0018 decoupled: the peek advance is driven by the I-cache prefetch, NOT
        # by pop, and is NOT gated by wait states.  The prefetch keeps the peek
        # running ahead of the head, so a pop never read-stalls and the SM
        # read-stall self-frees.  Only the line REQUEST needs a fetch position,
        # so it is wait-state/remainder-gated below; the ADVANCE always fires.
        # (The SM read-stall is the intended "pop may not pass the peek"
        #  back-pressure; it is not a bug — the always-advance keeps it clear.)

        # 1. Seed the peek when it is not yet positioned but a head FT exists.
        if not tick_req.pt_ftq_peek_valid:
            if tick_req.pt_ftq_head_valid:
                s._pending_resp.pt_ftq_peek_advance = True
            return

        # 2. Read-stall: the pop is holding on the peek head.  Move the peek
        #    off the head to free the stall (decoupled — the prefetch resolves
        #    it, not the pop).
        if tick_req.pt_ftq_peek_read_stall:
            s._pending_resp.pt_ftq_peek_advance = True
            return

        # 3. Peek valid and not stalled: ALWAYS advance to keep the peek ahead.
        s._pending_resp.pt_ftq_peek_advance = True

        # --- Line REQUEST (gated: no fetch position in wait states) ---
        if s._pending_status in (
            FetchStatus.IcacheAccessComplete,
            FetchStatus.FtqWait,
            FetchStatus.QuiescePending,
            FetchStatus.TrapPending,
        ):
            return
        if s._pending_resteering:
            return
        # ONE request source per cycle per thread: demand XOR peek.  If the
        # demand path used the single request slot, skip the peek's request.
        if s._pending_resp.pt_icache_req_valid:
            return

        # Prefetch line = the line covering the LAST BYTE of the peeked FT.
        # end_pc is EXCLUSIVE (frozen scheme, 2026-09-10), so the last covered
        # byte is end_pc - 1; aligning `end_pc - 1` (not `end_pc`, which
        # over-fetches one line when end_pc is line-aligned) yields the single
        # line that covers the FT's trailing bytes.
        _peek_end = tick_req.pt_ftq_peek_end_pc
        peek_ref = (
            (_peek_end - 1) if _peek_end else tick_req.pt_ftq_peek_start_pc
        )
        peek_line = s._align_to_buffer(peek_ref)

        # Dedup ONLY by prefetch state (fully decoupled from the decode line):
        # skip if the line is already in-flight or already present in a fetch
        # buffer.  The decode line is NOT special here — if its data is not yet
        # present, the fetch must be able to request it through this path too
        # (the demand may not have claimed it).  This is what unblocks the
        # line-boundary case where the decode line == the peeked line but its
        # data is absent.
        if s._icache_buf_has_pending(peek_line):
            return
        for _bi in (0, 1):
            if (
                s._pending_fetch_buf_valid[_bi]
                and s._pending_fetch_buf_pc[_bi] == peek_line
            ):
                return
        if s._pending_next_icache_buf_count >= s._cfg_num_icache_entries - 1:
            return
        txn_id = s._icache_buf_allocate(peek_line)
        if txn_id != 0:
            s._pending_resp.pt_icache_req_valid = True
            s._pending_resp.pt_icache_req_vaddr = peek_line
            s._pending_resp.pt_icache_req_txn_id = txn_id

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
        ftq_is_branch=False,
        ftq_predicted_taken=False,
        ftq_pred_target=0,
        ftq_bb_idx=None,
        ftq_end_pc=0,
        ftq_window_base=None,
        ftq_slots_valid=None,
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
            ftq_is_branch: FTQ head's is_branch flag (for BTB miss detection).
            ftq_predicted_taken: FTQ head's branch_taken flag.
            ftq_pred_target: BPU predicted target for the FTQ entry
                (branch target if predicted taken, PC+4 if not-taken,
                0 if no branch). Used as fd_inst_pred_pc.
            ftq_bb_idx: FTQ head entry's bb_idx (the basic-block anchor).
                v2 delta §1.2: EVERY FT carries the index the BPU returned
                for it — the v1 inheritance machinery is deleted — so a
                branch-less FT's index is the OPEN BB's row, and a BB's FTs
                deliberately share one bb_idx. Carried as fd_inst_bb_idx.
            ftq_window_base: FTQ head entry's window_base. With
                ftq_slots_valid it yields the per-instruction v2 facts
                (delta §2.1): `slot = (pc - window_base) >> 1` (ABSOLUTE
                window slot) and `is_member`. None = take the per-cycle
                latched value (_pending_ftq_window_base).
            ftq_slots_valid: FTQ head entry's 16-bit absolute member
                bitmap, bit-for-bit the BPU row's ft_bitmap. None = take
                the per-cycle latched value.
            ftq_end_pc: FTQ head entry's end_pc. The FT's predicted-taken /
                predicted-target apply ONLY to the EXIT instruction at
                end_pc (the branch the prediction is about).  Non-exit
                instructions (including non-branch instructions in a branch
                FT) must NOT inherit the FT's prediction — otherwise a
                non-branch instruction in a branch FT is wrongly marked
                predicted-taken → Decode Case-1 control-miss on every
                iteration (bpred arc 2026-08-16).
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
        # `slot` is the ABSOLUTE window slot (pc - window_base) >> 1 — NOT
        # the FT-relative index.  Fetch needs no FT_SIZE because the FTQ
        # entry carries window_base.  A transposed (FT-relative) index
        # silently mis-attributes members (delta §2.1).
        # `is_member` is the slots_valid bit at that slot: this instruction
        # starts a BTB-resident member of the combined FT.
        if ftq_window_base is None:
            ftq_window_base = s._pending_ftq_window_base
        if ftq_slots_valid is None:
            ftq_slots_valid = s._pending_ftq_slots_valid
        slot = (pc - ftq_window_base) >> 1
        is_member = bool((ftq_slots_valid >> slot) & 1) if slot >= 0 else False

        # The FT's prediction applies ONLY to the exit instruction — the
        # LAST instruction of this FT.
        #
        # v2 delta §5.2 (F-29 ruling): the test is `>=`, not `==`.  For an
        # FT WITH a terminal, end_pc = terminal + inst_size and the
        # instructions are contiguous, so `>=` and `==` select the same
        # instruction.  They differ only for a terminal-less FT, which BAC
        # ends at the 32B-aligned window edge — an address the instruction
        # stream need not tile exactly.  Under `==` such an FT would select
        # NO instruction, leaving end_of_bb unset, so the BB row would never
        # be released (one hist row leaked per such FT).
        is_exit = (ftq_end_pc != 0) and (pc + inst_size >= ftq_end_pc)
        pred_taken = ftq_predicted_taken and is_exit

        # MARK ①  (delta §2.1): end_of_bb = is_exit ∧ ftq_is_branch.
        # In v1 the mark was `is_exit` alone.  Under v2 `ftq_is_branch`
        # means "this FT ENDS THE BB", so the conjunction is what keeps a
        # branch-LESS FT's last instruction from releasing the BB row while
        # the BB is still live, while an all-NT member FT — where the BB
        # really does end — still marks.
        #
        # v2 §0 OPEN DECISION, resolved 2026-09-22 (candidate (c), the
        # group-exit path): the `is_branch` term.  `ftq_is_branch` is set from
        # **BTB membership** (BAC §3.3 `is_branch = n > 0`), so a BB whose
        # branch the BTB holds no record for is classified branch-less and
        # gets **no mark at all** — its hist row is never stamped on a commit
        # and never released: measured on `rv64ui-p-add`, 20 of 28 BB
        # transitions unmarked, both pools 32/32, core stalled at 306 commits.
        # The same run measured that a FT's exit instruction IS its BB's
        # control transfer every time one exists (rows 1..20 loop on
        # `c.bnez tp,t0,-16`: `wbase+28` is the aligned window edge, occupied
        # by the branch).  Fetch already holds that fact: `is_branch` is
        # computed from its OWN pyisa pre-decode of `machInst`, for every
        # instruction, immediately above this line.  So the mark needs no new
        # information path — it needs to stop consulting the BTB for a fact
        # the pre-decode already has.
        #
        # Scoping is unchanged and the conjunction stays a conjunction:
        #  * `is_exit` still gates it, so a control transfer that is NOT the
        #    FT's exit never marks — the BB did not end there;
        #  * `ftq_is_branch` is untouched, so an all-NT member set (which
        #    really does end its BB at the window edge, delta §2.1) still
        #    marks through it;
        #  * a branch-less FT whose exit is a plain instruction still does
        #    NOT mark — that is what the negative control pins.
        #
        # What this DOES buy: a row whose BB ends at a control transfer the
        # BTB has no record for now reaches a commit marked, so the existing
        # §3.3 release can free it — on `rv64ui-p-add` that is 314 vs 306
        # commits, and the guard test's row-transition form goes 18 of 32
        # (the commit-stream form stays 22 of 31: the unmarked-row SET moves
        # rather than shrinking — rows 19/26/29 fixed, 25/27/30 newly hit).
        # What it does NOT buy (measured, BAC v2 §0): when the branch is
        # INTERIOR to the FT (`is_exit` false, `bacPC` +4 while the branch sits
        # at `wbase + 28`) no mark can exist, because the FT cannot be split —
        # that needs the FT to end at the first control transfer, and the
        # insert's `ftq_is_branch` to carry that fetch-side group signal.
        # Requirement 4 is therefore NOT yet satisfied; see the guard test
        # `TestAssertionANoBBLeftUnmarked`.
        #
        # Shared with v1: this module backs `FrontendCL` too.  The change was
        # measured a v1 no-op there — identical commit PCs, bb_idx stream and
        # `exit_code == 1` (2454 cycles), with exactly 2 additional `end_of_bb`
        # rows out of 473 (~3.4M instructions) and a 5-seed
        # `PYMTL3_SCHED_PERM_SEED` sweep showing no schedule dependence.
        end_of_bb = is_exit and (ftq_is_branch or is_branch)

        # fd_inst_pred_pc = predicted next PC (Decode Block Spec §1.3).
        # For the EXIT branch, use the BPU predicted target from the
        # FTQ entry (branch target if predicted taken, PC+4 if not-taken).
        # For non-exit / non-branch instructions, use PC+4 (sequential).
        if is_exit and is_branch and ftq_pred_target != 0:
            pred_pc = ftq_pred_target
        else:
            pred_pc = next_pc

        inst = DynInstFetchDecode(
            fd_inst_seqnum=0,  # Assigned later by FetchCL
            fd_inst_tid=s._cfg_tid,
            fd_inst_pc=pc,
            fd_inst_bb_idx=ftq_bb_idx,
            # v2 delta §2.1: the per-instruction attach facts.  Interior
            # members get {bb_idx, is_member, slot}; the FT-level
            # pred_taken / pred_target stay exit-scoped (see above).
            fd_inst_slot=slot,
            fd_inst_is_member=is_member,
            # Site (a) / ADR 0016: the fetched FT-terminal instruction
            # (mark ① = is_exit ∧ ftq_is_branch) is marked end_of_bb. This is
            # the monotonic OR-accumulated block-end bit carried to the ROB.
            fd_inst_end_of_bb=end_of_bb,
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
            fd_inst_ftq_is_branch=ftq_is_branch,
            fd_inst_is_call=is_call,
            fd_inst_is_return=is_return,
            fd_inst_is_uncond=is_uncond,
            fd_inst_branch_type=int(branch_type),
            fd_inst_fault=fault if fault is not None else 0,
            fd_inst_fault_addr=fault_addr,
            fd_inst_fetch_tick=0,  # Set by FetchCL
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
            s._pending_fetch_buf_valid = [False, False]
            s._pending_fetch_buf_fault = [0, 0]
            s._pending_fetch_buf_fault_addr = [0, 0]
            s._pending_fetch_buf_merge_valid = False
            return "deferred"
        s.build_inst(
            pc=current_pc,
            next_pc=current_pc + inst_size,
            fault=s._pending_fetch_buf_fault[active],
            fault_addr=s._pending_fetch_buf_fault_addr[active],
            ftq_is_branch=s._pending_ftq_is_branch,
            ftq_predicted_taken=s._pending_ftq_predicted_taken,
            ftq_pred_target=s._pending_ftq_pred_target,
            ftq_bb_idx=s._pending_ftq_bb_idx,
            ftq_end_pc=s._pending_ftq_end_pc,
            inst_size=inst_size,
        )
        # Pre-ADR0018 semantics: a faulted line is never kept in the fetch
        # buffer — the fault NOP carries it, and the line is dropped so the
        # next fetch RE-REQUESTS it (getting a fresh MMU result).  Keeping the
        # faulted line would let fetch re-consume it after the trap handler
        # maps the page and srets, re-surfacing the stale fault forever.
        s._pending_fetch_buf_valid = [False, False]
        s._pending_fetch_buf_fault = [0, 0]
        s._pending_fetch_buf_fault_addr = [0, 0]
        s._pending_fetch_buf_merge_valid = False
        return "surfaced"

    # ==================================================================
    # _prepare_merge() --- Line boundary handling
    # ==================================================================

    def _prepare_merge(s):
        """Prepare merge register for line boundary spanning.

        When remaining bytes in active buffer are less than maxInstSize,
        attempt to merge with shadow buffer data.  If the shadow buffer
        is not ready, return False to indicate a data stall.

        Reads from _next_* for same-cycle visibility.
        Writes only to _next_*; @update_ff commits to _*.

        Returns:
            True if merge is ready or not needed, False if stalled.
        """
        active = s._pending_fetch_buf_active
        remaining = s._cfg_cache_blk_size - s._pending_fetch_offset
        if remaining == 0:
            # Exactly at line boundary: swap buffers
            new_active = 1 - active
            s._pending_fetch_buf_active = new_active
            s._pending_fetch_offset = 0
            # Prefetch next line
            next_line_pc = (
                s._pending_fetch_buf_pc[active] + s._cfg_cache_blk_size
            )
            shadow = 1 - new_active
            if (
                not s._pending_fetch_buf_valid[shadow]
                or s._pending_fetch_buf_pc[shadow] != next_line_pc
            ):
                s._fetch_cache_line(None)
            return True
        if remaining > 0 and remaining < 4:  # maxInstSize
            shadow = 1 - active
            if (
                s._pending_fetch_buf_valid[shadow]
                and s._pending_fetch_buf_pc[shadow]
                == s._pending_fetch_buf_pc[active] + s._cfg_cache_blk_size
            ):
                # Merge tail of active + head of shadow
                # For RISC-V (RVC), a 32-bit instruction can span the line
                # boundary (e.g. after a 16-bit instruction leaves it at
                # byte offset 62).  Assemble the merged bytes packed from
                # bit 0: [active tail | shadow head].
                tail = (
                    s._pending_fetch_buf[active]
                    >> (s._pending_fetch_offset * 8)
                ) & ((1 << (remaining * 8)) - 1)
                head_len = min(s._cfg_cache_blk_size, 4 - remaining)
                head = s._pending_fetch_buf[shadow] & (
                    (1 << (head_len * 8)) - 1
                )
                s._pending_fetch_buf_merge = tail | (head << (remaining * 8))
                merge_len = remaining + head_len
                s._pending_fetch_buf_merge_valid = True
                s._pending_fetch_buf_merge_len = merge_len
                return True
            else:
                # Shadow not ready: stall
                return False
        return True  # No merge needed

    # ==================================================================
    # _has_enough_data() --- Check if enough data for instruction fetch
    # ==================================================================

    def _has_enough_data(s):
        """Check if there is enough data in the fetch buffer for an
        instruction fetch.

        Reads from _next_* for same-cycle visibility.

        Returns:
            True if enough data is available.
        """
        active = s._pending_fetch_buf_active
        if not s._pending_fetch_buf_valid[active]:
            return False
        remaining = s._cfg_cache_blk_size - s._pending_fetch_offset
        if remaining >= 2:  # minInstSize for RVC
            return True
        if s._pending_fetch_buf_merge_valid:
            return True
        shadow = 1 - active
        if remaining > 0 and s._pending_fetch_buf_valid[shadow]:
            return True
        return False

    # ==================================================================
    # I-cache linked buffer methods (B3) --- fixed-size array version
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

    def _icache_buf_allocate(s, vaddr):
        """Allocate a new entry in the I-cache linked buffer.

        Uses free list for O(1) allocation.

        Args:
            vaddr: Virtual address of the cache line request.

        Returns:
            txn_id: Transaction ID for the allocated entry.
        """
        if s._pending_next_icache_free_list_head == 0:
            return 0  # No free entries

        idx = s._pending_next_icache_free_list_head
        s._pending_next_icache_free_list_head = s._pending_next_icache_free_list_next[idx]

        # Initialize entry
        s._pending_next_icache_buf_state[idx] = _ICacheBufState.Allocated
        s._pending_next_icache_buf_vaddr[idx] = vaddr
        s._pending_next_icache_buf_data[idx] = 0
        s._pending_next_icache_buf_fault[idx] = 0
        s._pending_next_icache_buf_fault_addr[idx] = 0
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
            s._pending_next_icache_buf_next[s._pending_next_icache_buf_tail] = idx
            s._pending_next_icache_buf_tail = idx
        s._pending_next_icache_buf_count += 1

        return txn_id

    def _icache_buf_write_response(s, idx, data, fault):
        """Write I-cache response data to linked buffer entry.

        If the entry is at the head of the queue, bypass data directly
        to the shadow fetch buffer.

        Args:
            idx: Array index of the entry.
            data: Cache line data from I-cache response.
            fault: Fault code from I-cache response.
        """
        if idx == 0 or idx > s._cfg_num_icache_entries:
            return
        if s._pending_next_icache_buf_state[idx] == _ICacheBufState.Discarded:
            # Entry was squashed; free it
            s._icache_free_entry(idx)
            return
        s._pending_next_icache_buf_data[idx] = data if data is not None else 0
        s._pending_next_icache_buf_fault[idx] = fault
        s._pending_next_icache_buf_state[idx] = _ICacheBufState.DataValid

        # If this is the head entry, bypass to shadow fetchBuf
        if s._pending_next_icache_buf_head == idx:
            s._icache_buf_pop_head()

    def _icache_buf_pop_head(s):
        """Pop the head entry if it has DataValid state.

        Writes data to shadow fetch buffer (via _next_* only).
        """
        if s._pending_next_icache_buf_count == 0:
            return
        head_idx = s._pending_next_icache_buf_head
        if head_idx == 0:
            return
        if s._pending_next_icache_buf_state[head_idx] != _ICacheBufState.DataValid:
            return

        # Write to shadow fetch buffer (next-state only).  The DataValid
        # state above is the handshake gate for this pop — data content is
        # NEVER a gate.  A legitimately all-zero cache line must still be
        # delivered (e.g. a zero-filled page), otherwise the fetch would
        # never fill the shadow and would re-request forever.
        shadow = 1 - s._pending_fetch_buf_active
        data = s._pending_next_icache_buf_data[head_idx]
        s._pending_fetch_buf[shadow] = data
        s._pending_fetch_buf_pc[shadow] = s._cache_line_alignPC(
            s._pending_next_icache_buf_vaddr[head_idx]
        )
        s._pending_fetch_buf_fault[shadow] = s._pending_next_icache_buf_fault[head_idx]
        s._pending_fetch_buf_fault_addr[shadow] = (
            s._pending_next_icache_buf_fault_addr[head_idx]
        )
        s._pending_fetch_buf_valid[shadow] = True

        # Advance head
        next_idx = s._pending_next_icache_buf_next[head_idx]
        s._pending_next_icache_buf_head = next_idx if next_idx != 0 else 0
        if next_idx == 0:
            s._pending_next_icache_buf_tail = 0
        s._pending_next_icache_buf_count -= 1

        # Free the entry
        s._icache_free_entry(head_idx)

    def _icache_free_entry(s, idx):
        """Return an entry to the free list.

        Args:
            idx: Array index to free.
        """
        s._pending_next_icache_buf_state[idx] = _ICacheBufState.Free
        s._pending_next_icache_buf_next[idx] = 0
        s._pending_next_icache_free_list_next[idx] = s._pending_next_icache_free_list_head
        s._pending_next_icache_free_list_head = idx

    def _icache_buf_squash(s):
        """Mark-Discarded + fresh chain (plan-set 2026-08-28, v3.1).

        Squash is O(1): walk the current linked chain (head->next) and
        mark each Allocated entry Discarded (KEEP vaddr/txn_id/next).
        The old chain becomes a DRAINING set — Discarded entries are NOT
        freed and NOT added to the free list; each frees on its own
        (out-of-order) I-cache response via _icache_buf_write_response's
        Discarded branch (never delivers data).  New allocations start a
        FRESH chain (new independent head) and are never blocked on the
        old drain.  Do NOT reset _pending_next_next_txn_id (unused; txn_id =
        idx now).

        DataValid entries are FREED immediately: their I-cache response
        has already been consumed (that is what made them DataValid), so
        no future response would drain them — leaving them Discarded
        would permanently leak the slot.  Their data is discarded along
        with the fetch-buffer invalidation; the new fetch re-requests the
        line.
        """
        # Walk the current chain.  Bounded by num_icache_entries
        # (compile-time constant) for RTL convertibility.
        idx = s._pending_next_icache_buf_head
        for _ in range(s._cfg_num_icache_entries):
            if idx == 0:
                break
            next_idx = s._pending_next_icache_buf_next[idx]
            if s._pending_next_icache_buf_state[idx] == _ICacheBufState.DataValid:
                # Response already consumed; free now (no pending drain).
                s._icache_free_entry(idx)
            else:
                # Allocated (response pending) -> Discarded (drain set).
                s._pending_next_icache_buf_state[idx] = _ICacheBufState.Discarded
            idx = next_idx

        # Reset per-thread tracking: new allocations start a FRESH chain.
        # The old (draining) chain self-frees on its responses.
        s._pending_next_icache_buf_head = 0
        s._pending_next_icache_buf_tail = 0
        s._pending_next_icache_buf_count = 0
        # Do NOT reset _pending_next_next_txn_id (unused; txn_id = idx now).

    def _icache_buf_has_pending(s, vaddr):
        """Check if a request is already pending for this virtual address.

        Linear scan of fixed-size array.  O(max_outstanding) but bounded
        by small constant.

        Args:
            vaddr: Virtual address to check.

        Returns:
            True if a pending request exists for this vaddr.
        """
        for idx in range(1, s._cfg_num_icache_entries + 1):
            if (
                s._pending_next_icache_buf_state[idx] == _ICacheBufState.Allocated
                and s._pending_next_icache_buf_vaddr[idx] == vaddr
            ):
                return True
        return False

    # ==================================================================
    # Getter methods --- called by FetchCL._build_per_thread_tick_req
    # Read from _next_* for same-cycle visibility (CL modeling guidelines)
    # ==================================================================

    def get_status(s):
        return s._pending_status

    def get_pc(s):
        return s._pending_pc

    def get_fetch_offset(s):
        return s._pending_fetch_offset

    def get_fetch_buffer_valid(s):
        return s._pending_fetch_buf_valid[s._pending_fetch_buf_active]

    def get_fetch_buffer_pc(s):
        return s._pending_fetch_buf_pc[s._pending_fetch_buf_active]

    def get_fetch_buf_active(s):
        return s._pending_fetch_buf_active

    def get_fetch_buf_valid(s, idx):
        return s._pending_fetch_buf_valid[idx]

    def get_fetch_buf_pc(s, idx):
        return s._pending_fetch_buf_pc[idx]

    def get_fetch_buf_merge_valid(s):
        return s._pending_fetch_buf_merge_valid

    def get_fetch_buf_merge(s):
        return s._pending_fetch_buf_merge

    def get_fetch_buf_merge_len(s):
        return s._pending_fetch_buf_merge_len

    def get_delayed_commit(s):
        return s._pending_delayed_commit

    def get_fault_pending_valid(s):
        return s._pending_fault_pending_valid

    def get_fault_pending_data(s):
        return s._pending_fault_pending_data

    def get_resteering(s):
        return s._pending_resteering

    def get_predicted_branch(s):
        return s._pending_predicted_branch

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

    def set_predicted_branch(s, val):
        """Set the predicted branch flag.

        Spec reference: Section 2.8 predictedBranch.
        Called by BAC when a predicted-taken branch is detected.
        """
        s._pending_predicted_branch = val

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
        Resets both fetch buffers and merge register.
        Writes to _next_*; @update_ff commits to _*.
        """
        s._pending_status = FetchStatus.Idle
        s._pending_pc = s._cfg_initial_pc
        s._pending_fetch_offset = 0
        s._pending_fetch_buf = [0, 0]
        s._pending_fetch_buf_pc = [0, 0]
        s._pending_fetch_buf_valid = [False, False]
        s._pending_fetch_buf_fault = [0, 0]
        s._pending_fetch_buf_fault_addr = [0, 0]
        s._pending_fetch_buf_active = 0
        s._pending_fetch_buf_merge = 0
        s._pending_fetch_buf_merge_valid = False
        s._pending_fetch_buf_merge_len = 0
        s._pending_delayed_commit = False
        s._pending_fault_pending_valid = False
        s._pending_fault_pending_data = 0
        s._pending_fault_pending_data_addr = 0
        s._pending_resteering = False
        s._pending_predicted_branch = False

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
        s._pending_next_icache_buf_head = 0
        s._pending_next_icache_buf_tail = 0
        s._pending_next_icache_buf_count = 0
        s._pending_next_icache_free_list_head = 1
        s._pending_next_icache_free_list_next = (
            [0] + list(range(2, s._cfg_num_icache_entries + 1)) + [0]
        )
        s._pending_next_next_txn_id = 0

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
        Resets both fetch buffers, merge register, and I-cache linked buf.
        Writes to _next_*; @update_ff commits to _*.
        """
        s._pending_fetch_buf_pc = [0, 0]
        s._pending_fetch_buf_valid = [False, False]
        s._pending_fetch_buf_fault = [0, 0]
        s._pending_fetch_buf_fault_addr = [0, 0]
        s._pending_fetch_buf_active = 0
        s._pending_fetch_offset = 0
        s._pending_fetch_buf = [0, 0]
        s._pending_fetch_buf_merge = 0
        s._pending_fetch_buf_merge_valid = False
        s._pending_fetch_buf_merge_len = 0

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
        """Align PC to fetch buffer boundary.

        Spec reference: Section 2.2 Cache Line Fetch.
        Aligns PC down to the cache block size boundary.
        """
        mask = s._cfg_cache_blk_size - 1
        return pc & ~mask

    def _cache_line_alignPC(s, pc):
        """Align PC to cache line boundary (alias for _align_to_buffer).

        Spec reference: Section 2.2 Cache Line Fetch.
        """
        return s._align_to_buffer(pc)

    def _buffer_hit(s, pc):
        """Check if the PC hits in the active fetch buffer.

        Spec reference: Section 2.2 Full-Line Buffering.
        Returns True if the PC falls within the valid active fetch buffer.
        Reads from _next_* for same-cycle visibility.
        """
        active = s._pending_fetch_buf_active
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
        active = s._pending_fetch_buf_active
        if not s._pending_fetch_buf_valid[active]:
            return 0
        buffer_pc = s._pending_fetch_buf_pc[active]
        buffer_offset = pc - buffer_pc
        if buffer_offset < 0 or buffer_offset >= s._cfg_cache_blk_size:
            return 0
        return (
            s._pending_fetch_buf[active] >> (buffer_offset * 8)
        ) & 0xFFFFFFFF

    def _is_valid_paddr(s, paddr):
        """Check if physical address is within valid memory range.

        Spec reference: Section 5.2 NoGoodAddr.
        Returns True if the address is valid.
        Default implementation always returns True; override for
        architecture-specific checks.
        """
        return True

    # Placeholder getters for cache line state (used by FetchCL)
    def get_cache_line_valid(s):
        return False

    def get_cache_line_pc(s):
        return 0


# ---------------------------------------------------------------------------
# Fetch queue ring buffer helpers (module-level for reuse across methods)
# ---------------------------------------------------------------------------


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
