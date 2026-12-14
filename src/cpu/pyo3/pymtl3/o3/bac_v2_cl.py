"""BACV2 — Branch Address Calculator (CL implementation, v2 combined-FT frontend).

Spec reference: BAC_CL_v2_Block_Spec.md (primary; §-cites below are that
document unless prefixed "BPU v2 §" / "delta §").
Implements: ADR-0047 (+ V2 amendment).  Replaces BACCL (v1, `bac_cl.py`) with
**no v1 back-compat**; v1 machinery is not ported, and where this file
deliberately differs the difference is named in a comment.

Component wiring (BAC owns its children; interface ATTACHMENT, not a port change)
---------------------------------------------------------
BAC v2 §1.6 fixes the BPU/BTB **port surface** but not how the BPU/FTQ are
attached.  This file takes v1's explicit-wiring stance (`bac_cl.py:171`
instantiates its children) generalized to the by-name CallerIfcCL connection
used by the v2 interface modules: **BAC owns FTQ and BPU as children** — the
constructor builds `s.bpu = BPredUnitV2CL(...)` then `s.ftq = FTQCL(...)`
(in the documented attachment order BPU -> FTQ -> BAC -> Fetch -> Decode)
and connects them by name (`s.btb_window_req //= s.bpu.btb_window_req`, ...).
The caller supplies only knobs (`cfg_ftq_entries`, `cfg_cpred_type`,
`cfg_cpred_train_mode`), never instances.  No port is added, renamed or
widened by doing so.
"""

from dataclasses import dataclass
from enum import IntEnum
from typing import List, Optional, Tuple

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
    update_once,
)

from .bpred_unit_v2_cl import (
    BPredUnitV2CL,
    BPredUnitV2Cfg,
)
from .ftq_cl import (
    FTQCL,
    FTQCfg,
)
from .interfaces.bpu_btb_ifc_v2 import (
    BTBFlushReq,
    BTBWindowReq,
)
from .interfaces.bpu_predict_ifc_v2 import (
    BPUPredictFTReq,
)
from .interfaces.bpu_squash_ifc import (
    BPUSquashReq,
)
from .interfaces.bpu_update_ifc import (
    BPUUpdateReq,
)
from .interfaces.ftq_ctrl_ifc import (
    TermKind,
    FTQInsertReq,
)
from .interfaces.bac_ctrl_ifc import BACBackwardCtrlBus
from .interfaces.backward_ctrl_ifc import BranchResolve
from .params import O3Params as P

#: BAC v2 §9: one aligned FT window in bytes (single source of truth, shared
#: with BPU_v2; v1's `fetchTargetWidth` was the same 32). ADR-0052: the value is
#: derived from the dispatch width (`O3Params.FtSize = next_pow2(MaxWidth*4)`)
#: instead of stated here. At MaxWidth=8 the derivation gives 32, so this is a
#: naming change, not a re-geometry -- and the two places that used to agree by
#: convention now agree because they read one number.
FT_SIZE = P.FtSize

#: BAC v2 §9: RVC granularity — slot count = FT_SIZE / minInstSize = 16.
MIN_INST_SIZE = 2

#: BAC v2 §9: cap on members folded into one FT.  At this default
#: `len(recs) <= cap` is an invariant, so §7 A-2's over-cap split is
#: unreachable and is deliberately NOT implemented ("do not implement or test
#: the truncation path unless the cap is lowered").
CFG_FT_MAX_BRANCHES = P.FtSizeSlots

#: BAC v2 §7 A-3: `pred_target = 0` sentinel for a terminal-less FT.
NO_PRED_TARGET = 0

#: BAC v2 §1.4/§1.6: squash type is 1 bit — 0 bulk, 1 corrective.
SQUASH_TYPE_BULK = 0
SQUASH_TYPE_CORRECTIVE = 1

# C-02: the origin of a squash event.  Commit-origin events are architecturally
# older than any decoded instruction, so they supersede a pending decode event
# of the same cycle/age class; same-origin events keep oldest-wins.
_SQ_SRC_COMMIT = 0
_SQ_SRC_DECODE = 1


class BACStatusV2(IntEnum):
    """Per-thread BAC status (BAC v2 §2.1, 2 bits — exactly four states).

    The PlaceholderOnly path is deleted (§1.5/§3.1).  Reject-stall (§4.5) is
    deliberately NOT a state: the FSM stays 2^2 bits and a rejected predict is
    "Running + no emit" (§6).
    """

    Idle = 0
    Running = 1
    Squashing = 2
    FTQFull = 3


def _size_bytes_to_enum(nbytes):
    """RAW byte count → the 0/1 `inst_size` enum (BPU v2 §1.2).

    The ONLY place a byte count is converted into the enum.  Exists because Commit's `bc_misp_inst_size` is a byte count
    (the ROB keeps `inst_size` in bytes for its `pc + size` arithmetic) while
    every `bpu_squash_*` / BTB field is the enum.  A 4-byte branch is 1; anything
    else (2) is 0 — RISC-V has no other instruction width.
    """
    return 1 if nbytes == 4 else 0


def _slots_bitmap(recs, n):
    """§1.1 `slots_valid`: bit *i* = a member's LAST 2 BYTES are at byte offset
    `2i` from `window_base` (BAC §0.2(1), ADR-0051).

    So the bit marks the window that READS the member, which for a 32-bit branch
    starting in the last slot is the window holding its tail — not the one that
    fetched its head (§0.2(6)).  Nothing here can compute a start: the mask is
    written from `rec.offset`, and an offset is a key slot.

    Member `j` of the request sets bit `recs[j].offset`, which is the
    **ABSOLUTE** window slot — NOT the FT-relative index `j`.  This is
    bit-for-bit the BPU row's `ft_bitmap` (BPU v2 §2.1); absolute indexing is
    required, not merely convenient, because the row bitmap's prefix
    popcount must be absolute for an over-cap split where two FTs share one
    window and each row must mark only its own members.
    """
    mask = 0
    for j in range(n):
        mask = mask | (1 << recs[j].offset)
    return mask




@dataclass(frozen=True)
class BACV2Cfg:
    num_threads: int = 1
    initial_pc: int = 0
    ftq_entries: int = P.FTQEntries
    cpred_type: str = "gshare"
    cpred_num_banks: int = P.CPredNumBanks
    cpred_port_class: str = P.CPredPortClass
    cpred_train_buf_depth: int = P.CPredTrainBufDepth
    l2_enable: bool = False
    predict_latency: int = 2
    cpred_l2_type: str = P.CPredL2Type
    cpred_l2_num_counters: int = P.CPredL2NumCounters
    cpred_l2_ghr_width: int = P.CPredL2GhrWidth
    cpred_l2_num_banks: int = P.CPredL2NumBanks
    cpred_l2_port_class: str = P.CPredL2PortClass
    cpred_l2_train_buf_depth: int = P.CPredL2TrainBufDepth
    train_buf_depth: int = P.BACTrainBufDepth


class BACV2(Component):
    """Branch Address Calculator — v2 combined-FT frontend.

    One FT per cycle: entry test → window read → predict → INSERT → advance
    `bacPC` → FTQFull check (BAC v2 §3.3, order normative).

    State invariants (BAC v2 §2.1 + CL 5-layer pattern):
      - `state_*` is written ONLY by the `@update_ff` block `up_commit`;
      - `next_*` by the `@update_once` block `up_tick` and its helpers;
      - `pending_*` by CalleeIfcCL methods only;
      - no BB-row state exists (§2.1) — the squash anchor is read from the
        BPU each time it is needed.
    """

    def construct(s, cfg: BACV2Cfg = BACV2Cfg()):
        s._cfg_num_threads = cfg.num_threads
        s._cfg_initial_pc = cfg.initial_pc
        # ADR-0049 §12 pass-through: BAC owns the BPU, so the L1/L2 knobs reach
        # it here. Defaults keep the one-cycle configuration.
        s._cfg_l2_enable = cfg.l2_enable
        s._cfg_predict_latency = cfg.predict_latency
        s.cfg_ft_size = FT_SIZE
        s.cfg_slot_count = FT_SIZE // MIN_INST_SIZE
        s.cfg_ft_max_branches = CFG_FT_MAX_BRANCHES
        s.cfg_max_ft_per_cycle = 1

        # --- Child blocks (BAC OWNS them; see the module docstring) -------
        # Construction order = the documented attachment contract
        # (BPU -> FTQ -> BAC -> Fetch -> Decode): BPU first, then FTQ.
        s.bpu = BPredUnitV2CL(  # cl_check: allow=R30
            cfg=BPredUnitV2Cfg(
                cpred_type=cfg.cpred_type,
                hist_depth=32,
                ghr_width=20,
                num_counters=4096,
                inst_shift=2,
                num_threads=cfg.num_threads,
                ras_depth=32,
                ipred_enabled=False,
                ipred_num_entries=64,
                ipred_assoc=4,
                btb_num_sets=16,
                btb_ways=4,
                btb_tag_bits=16,
                btb_l1_num_banks=1,
                btb_l2_num_banks=1,
                # ADR-0050 D2: L1's bank count travels the same
                # route as L2's, so the composed tree declares
                # both in `params.py` and a sweep patches ONE
                # level (see `tools/diag/transport_census.py`).
                cpred_num_banks=cfg.cpred_num_banks,
                cpred_port_class=cfg.cpred_port_class,
                cpred_train_buf_depth=cfg.cpred_train_buf_depth,
                ft_size=FT_SIZE,
                l2_enable=cfg.l2_enable,
                predict_latency=cfg.predict_latency,
                l2_sets_multiplier=16,
                l2_ways=4,
                # 2A.4' T6: the second DIRECTION stage's geometry
                # is a cfg block of its own (plan T6 point 1,
                # ADR-0049 §12), reached the same way the L2
                # transport knobs are - BAC owns the BPU, so the
                # knobs travel and the instances are built inside
                # the BPU.  Defaults come from `params.py`, so a
                # composed run reads the declared geometry
                # without a new pass-through at every level.
                cpred_l2_type=cfg.cpred_l2_type,
                cpred_l2_num_counters=cfg.cpred_l2_num_counters,
                cpred_l2_ghr_width=cfg.cpred_l2_ghr_width,
                cpred_l2_num_banks=cfg.cpred_l2_num_banks,
                cpred_l2_port_class=cfg.cpred_l2_port_class,
                cpred_l2_train_buf_depth=cfg.cpred_l2_train_buf_depth,
            )
        )
        s.ftq = FTQCL(  # cl_check: allow=R30
            cfg=FTQCfg(
                ftq_entries=cfg.ftq_entries,
                max_threads=cfg.num_threads,
            )
        )

        # F-72.1: BAC is the ONE place that holds both halves of a squash —
        # `_squash` issues `ftq_squash(tid)` AND `squash_req` together — so
        # it wires the BPU's flush-record query port to the FTQ's
        # `get_sq_flush` interface.  BAC now always owns both children, so
        # the wiring is unconditional.
        s.bpu.sq_flush_query //= s.ftq.get_sq_flush

        # --- Per-thread registered state (BAC v2 §2.1) ---------------------
        # R17: every construct initializer is mirrored exactly in the
        # `if s.reset:` branch of up_commit.
        s._state_bacPC = [s._cfg_initial_pc] * s._cfg_num_threads
        # BAC v2 §4.6 lookahead state set: the ONLY speculative view BAC owns.
        # Generation reads and advances this; `bacPC` is committed state and
        # moves only on a finalized record.  Under the one-cycle configuration
        # the two stages are the same tick, so the two registers hold the same
        # value at every finalize.
        s._state_lookaheadPC = [s._cfg_initial_pc] * s._cfg_num_threads
        # --- 2A.4' T2: the two books the consume leg needs and the §4.6
        # weak check reads.  Both exist ONLY to serve the transport; with L2
        # off nothing writes them and the strong parity assert stays the law.
        #   `_state_windows_in_flight` — windows ACCEPTED and not yet inserted.
        #     §4.6 lets `lookaheadPC` diverge from `bacPC` only while this is
        #     non-zero, and ADR-0049 §8 bounds it at
        #     `predict_latency x maxFTPerCycle`.
        #   `_state_consumed_record` — the finalized record BAC has already
        #     taken delivery of.  `finalized_record(tid)` is a level, not a
        #     pulse: the BPU's skid holds its entry until the next finalize
        #     overwrites it, so the consumer marks what it took or the same FT
        #     is inserted twice.  Object identity of the MESSAGE, never a
        #     payload field — §1.8's identity law forbids comparing
        #     `in_flight_id` (or a seqnum) to decide freshness.
        s._state_windows_in_flight = [0] * s._cfg_num_threads
        s._state_consumed_record = [None] * s._cfg_num_threads
        s._state_bacStatus = [BACStatusV2.Idle] * s._cfg_num_threads

        # --- Buffered inbound requests (written by CalleeIfcCL only) -------
        s._pending_tick_req = [None] * s._cfg_num_threads
        s._pending_deactivate = [False] * s._cfg_num_threads
        # C-03: set by a reset/deactivate when it runs before up_tick's seed;
        # without it the seed resurrects the event the reset cleared.
        s._pending_squash_clear = [False] * s._cfg_num_threads
        # R9: the OUTSTANDING squash is REGISTER STATE, not a local.
        # A squash whose `rdy()` was False must survive into the next cycle to
        # be retried, so it cannot live in a `pending_*` buffer (those are the
        # same-cycle request hand-off, §2.2) nor in a per-tick local.
        # v1's "squash may be dropped on backpressure" policy is explicitly
        # REVERSED by v2 (§8): v2's corrective writes the register from its own
        # H_0, so a discarded corrective cannot be reconstructed later —
        # dropping is a BUG, not a policy.
        # Entry: `(anchor, squash_type, payload, rc_pc, source,
        # companion)` or None.  `rc_pc` the redirect PC to apply.  The
        # OLDEST squash owns the entry; a younger request MERGES into
        # it (§3.2) and does not displace it.  `companion` (ride-along)
        # is the winning squash's mispredict training resolve riding
        # this entry until it issues (None for decode-origin entries
        # and companion-less commit beats).
        s._state_pending_squash = [None] * s._cfg_num_threads
        s._next_pending_squash = [None] * s._cfg_num_threads
        # cl_check: const_func
        def _make_train_buffer() -> List[
            List[Tuple[BranchResolve, bool]]
        ]:
            """ADR-0057 §6: per-thread (resolve, pinned) train buffers."""
            return [[] for i in range(s._cfg_num_threads)]

        # cl_check: const_func
        def _make_train_companion_hold() -> List[Optional[BranchResolve]]:
            """ADR-0057 ride-along: per-thread companion hold slots."""
            return [None] * s._cfg_num_threads

        # ADR-0057 §6: the per-thread TRAINING BUFFER.  Commit presents
        # up to IssueWidth_Branch resolves per cycle machine-wide; BAC
        # filter-queries each against the BPU's live row (ADR-0050 D6),
        # drops the owing-nothing ones here (counted — ADR-0048 §5 as
        # amended makes BAC the second legitimate drop site), and
        # buffers the rest, draining 1/thread/cycle into the BPU's
        # depth-1 resolve skid.  Entries are (resolve, pinned) pairs in
        # arrival order; pinned = mispredict ∨ install-owing ∨
        # tage-owing (drop-oldest on enqueue-to-full selects ONLY
        # unpinned counter-write-only entries).
        s._cfg_train_buf_depth = cfg.train_buf_depth
        s._state_train_buffer = _make_train_buffer()
        s._next_train_buffer = _make_train_buffer()
        # ADR-0057 train-path completion (ride-along): the companion
        # HOLD — one slot per thread on BAC's squash side.  A winning
        # squash's mispredict training resolve lives here between its
        # carrying squash's successful issue (the flip, in
        # `_issue_squash`) and its priority delivery; while its squash
        # is still back-pressured it rides the `_pending_squash` entry
        # instead (its 6th element).  Being in this slot MEANS
        # awaiting-delivery.  The companion NEVER enters the train
        # buffer above.
        s._state_train_companion_hold = _make_train_companion_hold()
        s._next_train_companion_hold = _make_train_companion_hold()
        # ADR-0057 §6 census (state/next pairs, up_commit-committed).
        # Identity: presented == filtered_at_bac + drop_oldest +
        # drop_arrival + stale_drop + delivered + buffered_now
        # (asserted in tests; buffered_now includes the companion
        # residence — hold slot + riding pending entry).
        s._state_bac_train_presented = 0
        s._next_bac_train_presented = 0
        s._state_bac_train_filtered = 0
        s._next_bac_train_filtered = 0
        s._state_bac_train_drop_oldest = 0
        s._next_bac_train_drop_oldest = 0
        s._state_bac_train_drop_arrival = 0
        s._next_bac_train_drop_arrival = 0
        s._state_bac_train_stale_drop = 0
        s._next_bac_train_stale_drop = 0
        s._state_bac_train_delivered = 0
        s._next_bac_train_delivered = 0
        # Per-TICK squash-issue budget (§1.4: <=1 `squash_req` per tid per
        # cycle).  A per-tick LOCAL, exactly as v1 keeps `num_taken` a local
        # (`bac_cl.py:723`): it is transient wiring, not a register.  The
        # helper closures below see it through this cell and `up_tick`
        # rebinds it at the top of each tick.
        # NOT derived from slot occupancy: the retry empties the slot when it
        # succeeds, so occupancy alone would let a later chain source issue a
        # SECOND squash in the same cycle.
        issued_tick = [False] * s._cfg_num_threads
        # C-02: which origin issued this tid's one squash.  Needed when a
        # commit event arrives after a decode event already used the tick's
        # issue: the commit must be held, not dropped.
        issued_source = [None] * s._cfg_num_threads
        # Ride-along (C2): per-tick mark — this thread's companion
        # entered the hold during THIS tick.  Such a companion is not
        # deliverable until a later tick: its squash issues in the BPU
        # pass of the issue tick, and a same-tick delivery would land
        # the training in the same pass as (and, by the pass's
        # internal order, before) its corrective.  Re-seeded every
        # tick exactly like `issued_tick`.
        companion_fresh = [False] * s._cfg_num_threads
        # The tick_req's serialize-after squash level, per thread, re-seeded at
        # the top of every tick exactly like `issued_tick`.  It is what lets
        # `_squash` pulse the BTB flush at the redirect it is applying: the
        # pulse belongs to the redirect site, not to the bus level, so a level
        # that spans several cycles still yields ONE pulse per redirect.  For a
        # trap or a mispredict squash the level is False and nothing is
        # flushed.
        serialize_after_tick = [False] * s._cfg_num_threads

        # --- Per-thread next-state wires (committed by up_commit) ---------
        s._next_bacPC = [s._cfg_initial_pc] * s._cfg_num_threads
        s._next_lookaheadPC = [s._cfg_initial_pc] * s._cfg_num_threads
        s._next_windows_in_flight = [0] * s._cfg_num_threads
        # 2A.6 T7c: the cycles BAC HELD because §1.8's `ready` — which is
        # `predict_ft.rdy()`, not a separate signal — was low.  Without
        # a number this is a signal no run can be read against -- the
        # `dec_bpu_btb_miss` mistake in reverse (a real arm with no evidence).
        s._state_ready_hold_cycles = 0
        s._next_ready_hold_cycles = 0
        # 2A.6 T7b B2b: BAC's half of the retry edge, censused two ways — acted on,
        # and superseded by a committed-PC reset in the SAME tick (the ruling's "a
        # squash clears the hold, counted"). A same-pass race mark, not state: it lives
        # from `_void_transport` to the retry leg below and is re-seeded every tick.
        # cl_check: allow=R_VAR  (same-pass mark; see `_l1_fill_claim` in the BPU)
        s._void_tick = [False] * s._cfg_num_threads
        s._state_retry_consumes = 0
        s._next_retry_consumes = 0
        s._state_retry_superseded = 0
        s._next_retry_superseded = 0

        s._next_consumed_record = [None] * s._cfg_num_threads
        s._next_bacStatus = [BACStatusV2.Idle] * s._cfg_num_threads

        # --- CallerIfcCL (outbound, BAC v2 §1.1/§1.2/§1.6) -----------------
        s.btb_window_req = CallerIfcCL(Type=None)
        s.predict_ft = CallerIfcCL(Type=None)
        # BT3-A: the armed leg's caller twin (§1.8's accept port).
        s.predict_ft_accept = CallerIfcCL(Type=None)
        s.update_req = CallerIfcCL(Type=None)
        s.squash_req = CallerIfcCL(Type=None)
        # ADR-0048 §1.7: the RESOLVE event's route to the BPU.  BAC is the only
        # caller of the BPU (v2's ownership law), so training rides this bus like
        # the corrective does -- it is not a second producer for the BPU.
        s.resolve_req = CallerIfcCL(Type=None)
        s.ftq_insert = CallerIfcCL(Type=None)
        s.ftq_squash = CallerIfcCL(Type=None)
        s.ftq_reset_state = CallerIfcCL(Type=None)
        s.ftq_is_full = CallerIfcCL(Type=None)
        s.ftq_is_ready = CallerIfcCL(Type=None)
        # Type-0 decode anchor rung 2 (user ruling 2026-09-23, PART 2):
        # the bb_idx of the FTQ entry covering the resteer branch's PC.
        s.ftq_bb_idx_covering = CallerIfcCL(Type=None)
        s.bpu_drain_complete = CallerIfcCL(Type=None)
        # 2A.6 follow-up (checker R26): the three BPU edges BAC used to reach
        # straight through the child object. They were never a convention -- the
        # rungs above ARE this file's rule, and the comment that justified the direct
        # calls cited `hist_is_reachable` — which is a CallerIfcCL the BPU forwards to
        # its own StorageManager (bpred_unit_v2_cl.py:1467), not a BPU callee port at
        # all, so citing it as precedent for calling a callee directly argued the
        # opposite of what it was cited for.
        s.bpu_void_inflight = CallerIfcCL(Type=None)
        s.bpu_notify_ftq_full = CallerIfcCL(Type=None)
        s.bpu_retry_pending = CallerIfcCL(Type=None)
        # ADR-0057 §6: the training-path reads into the BPU — the D6
        # filter query, the per-thread resolve rdy, and the selective-
        # clear ordering test (same rung pattern as above).
        s.bpu_train_filter_query = CallerIfcCL(Type=None)
        s.bpu_resolve_rdy = CallerIfcCL(Type=None)
        s.bpu_resolve_entry_not_younger = CallerIfcCL(Type=None)
        # ADR-0057 §6 point 2 (2026-11-26): the release-record pull —
        # the BPU's held record of hist rows freed since the last pull.
        s.bpu_released_rows = CallerIfcCL(Type=None)
        # Serialize-after BTB invalidation (ADR-0049: one flush clears BOTH
        # arrays).  BAC is the BPU's only caller and the redirect site is the
        # only event that knows a serialize-after squash is landing, so the
        # pulse is issued here — from `_squash`, once, in the redirect cycle.
        s.btb_flush_req = CallerIfcCL(Type=None)

        s.btb_window_req //= s.bpu.btb_window_req
        s.predict_ft //= s.bpu.predict_ft
        s.predict_ft_accept //= s.bpu.predict_ft_accept
        s.update_req //= s.bpu.update_req
        s.squash_req //= s.bpu.squash_req
        # ADR-0048: by-name child connection, same pattern as the four above.
        s.resolve_req //= s.bpu.resolve_req
        s.bpu_drain_complete //= s.bpu.drain_complete_req
        s.bpu_void_inflight //= s.bpu.void_inflight
        s.bpu_notify_ftq_full //= s.bpu.notify_ftq_full
        s.bpu_retry_pending //= s.bpu.retry_pending
        s.bpu_train_filter_query //= s.bpu.train_filter_query
        s.bpu_resolve_rdy //= s.bpu.resolve_rdy_tid
        s.bpu_resolve_entry_not_younger //= s.bpu.resolve_entry_not_younger
        s.bpu_released_rows //= s.bpu.released_rows_tid
        s.btb_flush_req //= s.bpu.btb_flush_req
        s.ftq_insert //= s.ftq.bac_to_ftq
        s.ftq_squash //= s.ftq.squash
        s.ftq_reset_state //= s.ftq.reset_state
        s.ftq_is_full //= s.ftq.is_full
        s.ftq_is_ready //= s.ftq.is_ready
        s.ftq_bb_idx_covering //= s.ftq.bb_idx_covering_pc

        # ===================================================================
        # Layer 1 — CalleeIfcCL methods.  DEFINED INSIDE construct() (v1's
        # layout, and the checker's R34 CL discipline) and writing `pending_*`
        # ONLY (R19/R_FV05).
        # =======================================================================

        def _receive_tick_req(req: BACBackwardCtrlBus):
            """Buffer this cycle's backward-control bundle (§1.7 tick_req_ifc)."""
            for tid in range(s._cfg_num_threads):
                s._pending_tick_req[tid] = req

        def _tick_req_rdy():
            for tid in range(s._cfg_num_threads):
                if s._pending_tick_req[tid] is not None:
                    return False
            return True

        def _deactivate_slot_rdy():
            for tid in range(s._cfg_num_threads):
                if not s._pending_deactivate[tid]:
                    return True
            return False

        def deactivate_thread(tid):
            """§1.7: buffer a deactivate request for the tick."""
            s._pending_deactivate[tid] = True
            # An idempotent level, not a buffer: setting an already-true flag
            # loses nothing, so the deactivate slot's rdy need not include it.
            s._pending_squash_clear[tid] = True

        # --- CalleeIfcCL (inbound) — declared after the defs above -------------
        s.tick_req_ifc = CalleeIfcCL(
            method=_receive_tick_req, rdy=_tick_req_rdy, Type=None
        )
        s.deactivate_thread_ifc = CalleeIfcCL(  # cl_check: allow=R20
            method=deactivate_thread, rdy=_deactivate_slot_rdy, Type=None
        )

        def _get_pending_squash(tid):
            """The settled pending-squash slot for `tid` -- the BPU
            forward-progress detector's squash conjunct, read through
            its query port."""
            return s._state_pending_squash[tid]

        s.get_pending_squash = CalleeIfcCL(
            method=_get_pending_squash, rdy=lambda: True, Type=None
        )

        def _hold_companion(tid, resolve):
            """Ride-along flip (A5/C7): move a companion into the HOLD
            at its carrying squash's successful issue.  One slot per
            thread; being in the slot means awaiting-delivery.  A
            second flip into an occupied slot FAILS LOUD rather than
            overwriting: an awaiting companion gets a delivery
            attempt at every tick's intake head, and Commit cannot
            enact two same-thread squashes inside one delivery
            window, so occupancy here names a composition bug.
            """
            assert s._next_train_companion_hold[tid] is None, (
                "BACV2 ride-along: a second companion flipped into "
                f"tid {tid}'s hold while one still awaits delivery"
            )
            s._next_train_companion_hold[tid] = resolve
            companion_fresh[tid] = True

        def _issue_squash(
            tid,
            anchor,
            squash_type,
            payload=None,
            source=_SQ_SRC_COMMIT,
            companion=None,
        ):
            """Issue one `squash_req`; False (and NO state change) when `rdy()`
            is False, so the caller retries next cycle instead of dropping it.
            `source` is recorded so a later commit event can tell whether a
            decode event already occupied this cycle's one issue.

            `companion` (ride-along) is the winning squash's mispredict
            training resolve riding this beat; on success it flips into
            the companion hold (awaiting-delivery).  The hold is NOT
            consulted for the issue decision — the condition remains
            exactly `squash_req.rdy()`.
            """
            if not s.squash_req.rdy():
                return False
            issued_tick[tid] = True  # this tid's one squash for this cycle
            issued_source[tid] = source
            if payload is None:
                s.squash_req(
                    BPUSquashReq(
                        bpu_squash_valid=True,
                        bpu_squash_type=squash_type,
                        bpu_squash_bb_idx=anchor,
                        bpu_squash_tid=tid,
                    )
                )
            else:
                s.squash_req(payload)
            # ADR-0057 §6 (Decision 15): the squash issues in priority,
            # decoupled from training — it never waits on the train
            # buffer.  At the moment it issues, the buffer is cleared
            # of exactly the entries younger than this squash's bound
            # (counted in the stale class); older and at-bound entries
            # remain and drain normally afterward.  This funnel is the
            # one issue point, so every squash leg (P1, P3a, retry)
            # clears exactly once, at issue.
            _bb, _bpc, _bpc_valid = _squash_bound(anchor, payload)
            _train_buffer_selective_clear(tid, _bb, _bpc, _bpc_valid)
            if companion is not None:
                # Ride-along flip (C7): the selective clear above
                # touched BUFFER entries only — the companion sits at
                # the squash's own bound and outside the buffer, out
                # of the clear's reach by construction.
                _hold_companion(tid, companion)
            return True

        def _anchor_or_fail(tid, bb_idx, origin):
            """2026-09-25 anchor law: a squash/resteer anchors at the row of
            the instruction that CAUSED it, and BAC is the validator.

            `None`/negative means the producer never latched the causing
            instruction's row; unreachability means it latched a row that is
            already gone.  Neither may be answered with a stand-in: the
            previous behavior fell back to `BPU.cur_bb_idx` /
            `ftq_oldest_bb_idx` (that port is since deleted), which name the
            arena's NEWEST row,
            and `hist_squash_to` frees rows strictly YOUNGER than the anchor —
            so a newest-row anchor frees the empty set and every row whose
            instructions the flush discarded is stranded forever (measured:
            `younger=0` on every squash in the `rv64ua-p-lrsc` run).  Failing
            here names the producer that must carry a valid `bb_idx`.
            """
            assert bb_idx is not None, (
                f"BACV2 {origin}: squash/resteer issued with NO bb_idx; the "
                "originating stage must latch the causing instruction's row"
            )
            val = int(bb_idx)
            assert val >= 0, (
                f"BACV2 {origin}: squash/resteer bb_idx is the no-anchor "
                f"sentinel ({val}); the originating stage must latch the "
                "causing instruction's row"
            )
            # cl_check: allow=R26  (child CallerIfcCL; iew_cl.py:659 form)
            assert s.bpu.is_reachable(tid, val), (
                f"BACV2 {origin}: squash/resteer bb_idx={val} is not "
                "reachable from head — the row is already released"
            )
            return val

        def _type0_anchor(tid, latch):
            """Type-0 squash anchor (user ruling 2026-09-23 / F-73).

            The round-28 LATCH (`bc_bb_idx` — the ROB head's own row at
            trap/squashAfter SET; commit_cl round-28 + o3_control:388
            "bc_bb_idx drives the BAC corrective/simple squash") when it
            names a LIVE row: that is the squash's flush point — the ROB is
            discarded from the head AND the whole FTQ, so
            `hist_squash_to`'s strictly-younger set must start at the head's
            row, including rows whose FTQ entries were already popped
            (invisible to the F-73 flush recorder).  Anchoring at the FTQ
            head instead strands that middle set silently: both pools pin
            at cfg depth, orphan gate reads 0, FTQ empty, bacPC pinned
            (MEASURED: rv64ui-p-{sb,sh,sw} timeouts after the FTQ-oldest
            iteration).

            Fallback: NONE (2026-09-25 anchor law).  When the latch is absent
            (-1/None) or unreachable the squash FAILS in `_anchor_or_fail`.
            The previous fallback returned `ftq_oldest_bb_idx` (that port is
            since deleted), which names the
            FTQ's oldest QUEUED entry — but FT entries pop at fetch while hist
            rows free at commit, so on a wrong-path burst that value is a
            near-TAIL row, and `hist_squash_to` (strictly younger than anchor)
            then frees nothing: the measured `rv64ua-p-lrsc` strand.

            NEVER `BPU.cur_bb_idx`: the LIST TAIL frees nothing (BAC §3.2
            P1's "else BPU.cur_bb_idx" and BPU §1.4 R14 are FLAGGED
            DEFECTIVE; the spec edit landed 2026-09-25).
            """
            if latch is not None:
                lat = int(latch)
                # cl_check: allow=R26  (child CallerIfcCL; iew_cl.py:659 form)
                if lat >= 0 and s.bpu.is_reachable(tid, lat):
                    return lat
            return _anchor_or_fail(
                tid, latch, "P1 commit-origin type-0 (bc_bb_idx)"
            )

        def _decode_type0_anchor(tid, latch, pc):
            """Type-0 DECODE anchor (user ruling 2026-09-23, PART 2 / BPU
            §1.4 flush-point rule): the `bb_idx` of the FT that CONTAINS the
            resteer branch — sourced from the FT, never from a BAC register
            and never from `BPU.cur_bb_idx` (the list TAIL frees nothing).

            Cascade (ruling 3: "the resteer branch should come from a FT
            which contains the bb idx, use it"):
              1. the decode bundle's stamped row `latch` (`dec_bpu_bb_idx`,
                 set in decode_cl.py from `fd_inst_bb_idx` — the row of the
                 FT that fetched the branch) when it is a VALID row;
              2. else the FTQ entry covering the branch PC (`pc`) — its
                 `bb_idx`; this is still "the FT that contains the branch",
                 read from the FT rather than from a BAC register.

            Validity (Fix 3 convention / R15 pre-filter): `None` means
            ABSENT and is never coerced — `0` is a legal row.  A negative or
            unreachable latch (or covering row) falls through to
            `_anchor_or_fail`, which FAILS the run (2026-09-25 anchor law).
            The former rung 3 — the FTQ's oldest queued entry's row — was
            removed: it names a row near the arena's tail on a wrong-path
            burst, so the squash it anchored freed nothing.
            """
            if latch is not None:
                lat = int(latch)
                # cl_check: allow=R26  (child CallerIfcCL; iew_cl.py:659 form)
                if lat >= 0 and s.bpu.is_reachable(tid, lat):
                    return lat
            covered = s.ftq_bb_idx_covering(tid, pc)
            if covered is not None:
                cov = int(covered)
                # cl_check: allow=R26  (child CallerIfcCL; iew_cl.py:659 form)
                if cov >= 0 and s.bpu.is_reachable(tid, cov):
                    return cov
            return _anchor_or_fail(
                tid, latch, "P3a decode-origin type-0 (dec_bpu_bb_idx)"
            )

        def _squash_this_cycle(tid):
            """True if this tid's ONE squash for this cycle is already settled.

            §1.4: at most one `squash_req` per tid per cycle.  Two ways it can
            be settled: already ISSUED this tick (`_issued_tick`), or still
            PENDING in the slot (un-issued, will retry).  Checking only the slot
            would let a later chain source issue a second squash in the same
            cycle, because the retry empties the slot on success before the
            chain runs.
            """
            return issued_tick[tid] or (
                s._next_pending_squash[tid] is not None
            )

        def _buffer_retry(
            tid,
            anchor,
            squash_type,
            payload,
            rc_pc,
            source=_SQ_SRC_COMMIT,
            companion=None,
        ):
            """Buffer a squash whose `squash_req` was back-pressured (§1.4 R9).

            **Oldest wins among the same origin (§3.2 "Squash merge").** If
            the slot is already occupied by an event of the same source, a
            younger event is dropped, not queued.  C-02 (2026-10-31) adds the
            cross-origin rule: a **commit** event replaces a pending
            **decode** event because its causing instruction is older.  The
            caller clears that slot before reaching here; this function only
            stores the winning event.

            `companion` (ride-along) rides the buffered entry as its
            6th element until the retry issues; if the slot turns out
            occupied after all, the redundant event's companion is
            stale-counted (its branch is inside the outstanding
            squash's kill window) so the census identity stays exact.

            **The redirect is applied IMMEDIATELY.** `ftq_squash`,
            `bacPC <- rc_pc` and `status <- Squashing` are unbuffered, so
            §3.2's "the squash cancels this cycle's prediction" holds from the
            first cycle the event is seen — including while the BPU-side
            request retries.  The `Squashing` status itself **does hold**
            until the pending slot is empty and P8 runs; that hold is what
            keeps generation from re-issuing the discarded path.
            """
            if s._next_pending_squash[tid] is not None:
                # A same-origin younger event is redundant.  Cross-origin
                # replacement is decided by P1, which clears the slot first.
                if companion is not None:
                    s._next_bac_train_stale_drop += 1
                return
            s._next_pending_squash[tid] = (
                anchor,
                squash_type,
                payload,
                rc_pc,
                source,
                companion,
            )
            if rc_pc is not None:
                _squash(tid, rc_pc)
            s._next_bacStatus[tid] = BACStatusV2.Squashing

        def _invalidate_released_rows(tid):
            """ADR-0057 §6 point 2 (2026-11-26): pull the BPU's held
            record of hist rows freed since the last pull and remove
            every buffered training anchored to one of them, counted
            in the stale class.  The ride-along completion applies the
            same pulled set to the companion residence (hold +
            still-riding pending entry) — see the tail of this
            function.

            This runs BEFORE the drain (Amendment A): a row freed in
            the BPU's last pass can be reallocated in the next SM pass
            and finalized ~2 cycles after the free, and the drain-time
            reachability check cannot distinguish the reallocated row
            from the original — the release EVENT is the only sound
            invalidation signal for a buffered entry.  Removal at the
            pull means a named entry is gone before any drain in this
            or a later cycle can deliver it.  An entry already cleared
            by Decision 15's selective clear is simply absent here, so
            the truncation record never double-counts it; the anchor
            row of a squash is never in the record (the truncation
            frees strictly-younger rows), so the squashing branch's
            own entry survives to drain after its corrective.
            """
            # cl_check: allow=R26  (child CallerIfcCL)
            _released = s.bpu_released_rows(tid)
            if not _released:
                return
            _buf = s._next_train_buffer[tid]
            if _buf:
                _kept = []
                _dropped = 0
                for _entry in _buf:
                    _bb = _entry[0].bc_resolve_bb_idx
                    if _bb is not None and int(_bb) in _released:
                        _dropped += 1
                    else:
                        _kept.append(_entry)
                if _dropped:
                    s._next_train_buffer[tid] = _kept
                    s._next_bac_train_stale_drop += _dropped
            # Ride-along (A6(1)): the SAME pulled set applies to the
            # companion residence — the record is consume-on-read, so
            # the buffer, the hold and a still-riding companion all
            # share this one pull (a second pull would read empty).
            # The companion's post-squash delivery window is exactly
            # the window this record covers: its anchor row is
            # protected until the squash lands, and freed by the
            # marked retire afterward.  A companion whose row is in
            # the set is removed and counted once into stale_drop;
            # nothing is delivered for it.  A riding companion's
            # squash itself is untouched — only its training is
            # invalidated.
            _hold = s._next_train_companion_hold[tid]
            if _hold is not None:
                _hbb = _hold.bc_resolve_bb_idx
                if _hbb is not None and int(_hbb) in _released:
                    s._next_train_companion_hold[tid] = None
                    s._next_bac_train_stale_drop += 1
            _pend = s._next_pending_squash[tid]
            if _pend is not None and _pend[5] is not None:
                _pbb = _pend[5].bc_resolve_bb_idx
                if _pbb is not None and int(_pbb) in _released:
                    s._next_pending_squash[tid] = (
                        _pend[0],
                        _pend[1],
                        _pend[2],
                        _pend[3],
                        _pend[4],
                        None,
                    )
                    s._next_bac_train_stale_drop += 1

        def _deliver_companion(tid):
            """Ride-along delivery (A6(2); C2/C3): an awaiting
            companion is tried BEFORE the train-buffer drain, gated on
            the same per-thread resolve rdy (the BPU's depth-1 skid)
            — priority, never forced; at most one delivery, and the
            drain below then sees the skid occupied.

            Timing (C2): a companion is deliverable only on a tick
            AFTER it entered the hold (`companion_fresh` marks the
            entry tick): its squash issues in the BPU pass of the
            issue tick, and a same-tick delivery would put the
            training in the same BPU pass as — and, by that pass's
            internal resolve-before-squash order, BEFORE — its
            corrective.  The reachability backstop mirrors
            `_drain_train_buffer`'s: an unreachable anchor is a
            counted stale drop, never a raise.
            """
            _hold = s._next_train_companion_hold[tid]
            if _hold is None or companion_fresh[tid]:
                return
            _bb = _hold.bc_resolve_bb_idx
            if (
                _bb is None
                or int(_bb) < 0
                # cl_check: allow=R26  (child CallerIfcCL)
                or not s.bpu.is_reachable(tid, int(_bb))
            ):
                s._next_train_companion_hold[tid] = None
                s._next_bac_train_stale_drop += 1
                return
            # cl_check: allow=R26  (child CallerIfcCL)
            if not s.bpu_resolve_rdy(tid):
                return
            s.resolve_req(_hold)
            s._next_train_companion_hold[tid] = None
            s._next_bac_train_delivered += 1

        def _drain_train_buffer(tid):
            """ADR-0057 §6: deliver the training buffer's head into the
            BPU's resolve skid — at most ONE delivery per thread per
            cycle, and only when the BPU's per-thread slot is free.

            A head whose anchor row is no longer reachable is a STALE
            drop (counted, never a raise): commit's release can
            legitimately overtake a buffered entry (its branch retired
            while the drain sat back-pressured behind it),
            which is exactly the case the intake-time `_anchor_or_fail`
            raise must not be re-applied to.  Stale heads are skipped
            within the same drain so a dead entry cannot head-of-line
            block the entries behind it.
            """
            _buf = s._next_train_buffer[tid]
            while _buf:
                _ev = _buf[0][0]
                _bb = _ev.bc_resolve_bb_idx
                if (
                    _bb is None
                    or int(_bb) < 0
                    # cl_check: allow=R26  (child CallerIfcCL)
                    or not s.bpu.is_reachable(tid, int(_bb))
                ):
                    _buf.pop(0)
                    s._next_bac_train_stale_drop += 1
                    continue
                # cl_check: allow=R26  (child CallerIfcCL)
                if not s.bpu_resolve_rdy(tid):
                    return
                s.resolve_req(_ev)
                _buf.pop(0)
                s._next_bac_train_delivered += 1
                return

        def _squash_bound(
            anchor: int, payload: Optional[BPUSquashReq]
        ) -> Tuple[int, int, bool]:
            """The selective-clear bound for an issuing squash: a
            corrective payload bounds at (its row, the branch's own
            pc); anything else bounds at (anchor row, no pc) — the
            whole anchor row is kept, matching hist_squash_to freeing
            only strictly-younger rows.  R-6 (B.5): the bound pc rides
            as (pc, pc_valid) — a shape without Optional elements,
            because the Optional form's sentinel re-representation
            cannot cross into the resolve port call."""
            if payload is not None:
                if (
                    int(payload.bpu_squash_type)
                    == SQUASH_TYPE_CORRECTIVE
                ):
                    return (
                        int(payload.bpu_squash_bb_idx),
                        int(payload.bpu_squash_pc),
                        True,
                    )
                return (int(payload.bpu_squash_bb_idx), 0, False)
            return (int(anchor), 0, False)

        def _train_buffer_selective_clear(
            tid: int, bound_bb_idx: int, bound_pc: int, bound_pc_valid: bool
        ):
            """ADR-0057 §6 (Decision 15): clear from the thread's train
            buffer exactly the entries YOUNGER than the issuing
            squash's bound, counted in the stale class — the standing
            squash-filtering rule (a squashed branch is not trained),
            applied at the buffer.  The split is the BPU's ordering
            test: an entry the test calls not-younger (older than the
            bound, or at it — the squashing branch's own train sits at
            the bound) REMAINS in the buffer and drains normally in
            later cycles; its row is not truncated by the squash, and
            the BPU's drain-time D6 re-application is authoritative
            for anything whose row state changed."""
            _buf = s._next_train_buffer[tid]
            if not _buf:
                return
            _kept = []
            _cleared = 0
            for _entry in _buf:
                _ev = _entry[0]
                # R-6 (B.5): the bound pc crosses into the resolve port
                # as a literal None on the invalid arm (the dialect
                # narrows each arm; an Optional variable cannot cross).
                if bound_pc_valid:
                    # cl_check: allow=R26  (child CallerIfcCL)
                    _not_younger = s.bpu_resolve_entry_not_younger(
                        tid,
                        _ev.bc_resolve_bb_idx,
                        _ev.bc_resolve_pc,
                        bound_bb_idx,
                        bound_pc,
                    )
                else:
                    # cl_check: allow=R26  (child CallerIfcCL)
                    _not_younger = s.bpu_resolve_entry_not_younger(
                        tid,
                        _ev.bc_resolve_bb_idx,
                        _ev.bc_resolve_pc,
                        bound_bb_idx,
                        None,
                    )
                if _not_younger:
                    _kept.append(_entry)
                else:
                    _cleared += 1
            if _cleared:
                s._next_train_buffer[tid] = _kept
                s._next_bac_train_stale_drop += _cleared

        def _retry_squash(tid):
            """Re-issue a squash that was blocked by `rdy() = False`."""
            pending = s._next_pending_squash[tid]
            # ADR-0057 §6 (Decision 15): no gate binds the retry — the
            # squash was decoupled from training; when it issues here,
            # `_issue_squash` performs the selective buffer clear.
            s._next_pending_squash[tid] = None
            if not _issue_squash(
                tid,
                pending[0],
                pending[1],
                pending[2],
                pending[4],
                companion=pending[5],
            ):
                # Still backpressured: keep it buffered.  Never dropped.
                s._next_pending_squash[tid] = pending
                return False
            # The redirect was already applied when the event was buffered
            # (oldest-wins, applied-immediately), so nothing to re-apply here.
            #
            # The status is deliberately NOT closed here.  BPU v2 §4.4 fixes the
            # BAC-visible latency: "commit 2 cycles (N signal -> N+1 squash+FTQ
            # flush -> N+2 Running)".  P8 (which runs BEFORE this retry in the
            # tick order) performs the Squashing->Running transition on the
            # NEXT cycle, when the slot is empty.  Closing it here would make a
            # retried squash land a cycle earlier than the spec's latency.
            return True

        def _squash(tid, new_pc):
            """FTQ flush + BAC redirect (BAC v2 §3.2 P1/P3a/P5).

            Squashing is a one-cycle transient.  Because §3.3 P2 gates generation
            on `bacStatus == Running`, setting Squashing here is *by itself* the
            guarantee that this cycle's prediction does not run — "No separate
            cancel mechanism exists or is needed" (§3.2).

            2A.4' T2: under the transport the redirect also has to discard the
            speculation that the flush invalidates — §3.9's kill set restricted
            to its squash/resteer trigger (`_void_transport`).
            """
            s.ftq_squash(tid)
            s._next_bacPC[tid] = new_pc
            # Serialize-after (fence.i / CSR / sfence) BTB invalidation: the
            # redirect this call is applying is the ONE cycle in which the
            # arrays may still be read on the old path and must already be
            # invalid for the next one.  The bank latches the flush in this
            # cycle (its `up_process`) and commits it at the R -> R+1 edge, so
            # the first post-redirect read (R+1) sees an empty array; a read
            # in R itself answers from committed state, which is the same
            # read the redirect already superseded.  `rdy()` is the AND over
            # L1's banks and L2 — False only when a flush is ALREADY buffered
            # this cycle (a second thread's serialize-after, which needs no
            # second pulse: the flush is global).
            if serialize_after_tick[tid] and s.btb_flush_req.rdy():
                s.btb_flush_req(BTBFlushReq(valid=True))
            # §4.6 rule 1: a committed-PC reset restores the lookahead to the
            # same front — nothing younger than the squash had finalized.
            s._next_lookaheadPC[tid] = new_pc
            s._next_bacStatus[tid] = BACStatusV2.Squashing
            if s._cfg_l2_enable:
                _void_transport(tid)

        def _void_transport(tid):
            """2A.4' T2 §3.9 kill set / ADR-0049 §8: discard the transport's
            two outstanding halves for this tid.

            A squash flushes the FTQ, so a record that finalizes AFTER the
            redirect would re-insert a dead path.  Two sites hold one:
              * the BPU's accepted-but-unfinalized window — dropped through the
                BPU's own `void_inflight` callee (a caller may not write a
                child's state; the BPU applies it in `up_process`, ahead of
                `_do_finalize`, so the killed window emits nothing);
              * the record already latched in the BPU's skid, which BAC cannot
                clear — so BAC marks it as taken delivery of and never inserts
                it.  That is the SAME bookkeeping the consume leg uses, which
                is why no second clearing mechanism is needed here.
            The window count and the two PCs are reset together: after the
            void the front is the redirect PC and nothing is in flight, so the
            §4.6 weak check re-arms from a clean state.

            2A.6 T7b B2b note: §3.9's OTHER kill trigger, a retry veto, does NOT
            come through here. It empties the ring and rewinds the lookahead to the
            committed front itself, but it deliberately leaves `_next_finalized`
            alone -- a veto's elders are all on the committed path.
            """
            # A message, so it crosses a connected port pair like the rungs
            # declared above: `s.bpu_void_inflight` is BAC's caller end of the
            # BPU's `void_inflight` CalleeIfcCL. (It was a direct child call under
            # a waiver that cited a port of a shape that does not exist.)
            s.bpu_void_inflight(tid)
            # 2A.6 T7b B2b: a committed-PC reset is the one event that SUPERSEDES a
            # retry pulse — it already restored `lookaheadPC` to the new committed
            # front (line 627) and zeroed `windows_in_flight`, which is strictly more
            # than the pulse would do. The retry leg below reads this mark; without it
            # a squash landing in the same tick as a pulse would be judged against the
            # pre-squash front and fail §3.9's oldest-window identity for a reason that
            # has nothing to do with the transport.
            s._void_tick[tid] = True

            # `finalized_record` is the BPU's spec-visible read of its own skid,
            # the same plain-method shape as `cur_bb_idx_value`.  Reading the
            # child's COMMITTED view is exactly what makes this a one-cycle
            # consume; a port would not change that, it would only add an M-node
            # to the schedule.
            # cl_check: allow=R26  (child accessor; bpred_unit_v2_cl.py:3027)
            s._next_consumed_record[tid] = s.bpu.finalized_record(tid)
            s._next_windows_in_flight[tid] = 0

        def _consume_retry(tid, info):
            """2A.6 T7b B2b — BAC's half of §3.9's RETRY, per §4.6's `Retry` row:

                BAC restores `lookaheadPC` and discards its younger in-flight window
                records.  `bacPC`, the FTQ and committed history are untouched —
                nothing younger than the retry point had finalized.

            The restore TARGET is `bacPC`, not `info.window_base`, and that is the
            content of §4.6 rule 1 rather than a convenience: BAC's in-flight windows
            are consecutive FTs from the committed front, so rewinding the speculative
            front to the committed front is what "back to the retry point" means when
            the retried window is the OLDEST one. `window_base` is therefore validated
            and not trusted — it is the cross-check that says the retry named the
            window BAC thinks is oldest, and if that ever stops holding, §3.9's
            "retries target the oldest in-flight window only" is the law that broke,
            which is what the assert below says in those words.

            `windows_in_flight` goes to ZERO rather than decrementing: the BPU's kill
            set emptied its whole ring in the same breath as it raised this signal, so
            the count and the ring are the same fact read from two blocks, and leaving
            a residue would strand §4.6's parity assert (`lookaheadPC != bacPC` with
            nothing in flight raises).
            """
            assert (
                info.window_base
                <= s._next_bacPC[tid]
                < info.window_base + s.cfg_ft_size
            ), (
                f"BAC §4.6 / BPU §3.9: a retry named window "
                f"{info.window_base:#x} (in_flight_id={info.in_flight_id}) but the "
                f"committed front is at {s._next_bacPC[tid]:#x}, which is not inside "
                "it — the retried window is not the oldest in flight, so "
                "`lookahead <- front` is no longer an EXACT restore. §3.9's "
                "'retries target the oldest in-flight window only' is what makes "
                "this leg correct; this assert is that sentence failing."
            )
            s._next_lookaheadPC[tid] = s._next_bacPC[tid]
            s._next_windows_in_flight[tid] = 0
            s._next_retry_consumes = s._next_retry_consumes + 1

        def _consume_finalized(tid):
            """2A.4' T2 §4.6: the finalize-consume leg, run BEFORE generation.

            Reads the COMMITTED finalized view (`finalized_record`), never
            `_next_finalized`.  The documented composition edge
            `U(bac.up_tick) < U(bpu.up_process)` (`bpred_unit_v2_cl.py`'s
            `_predict_ft` note) means a record the BPU produced THIS cycle is
            not readable THIS cycle, so this is a one-cycle consume — which is
            exactly what `predict_latency >= 1` means.

            What it does is the §3.3 order with the predict call replaced by the
            record: INSERT verbatim (§1.8's finalized-record law — no
            re-derivation, no field edits) -> advance `bacPC` by the SAME
            terminal/no-terminal rule the one-cycle path uses -> FTQFull latch
            AFTER the insert.  Nothing else in BAC moves: the row effects
            (`cur_bb_idx`/ANB) and the allocation are the BPU's finalize
            domain (BPU §3.9), and a squash/resteer discards what this leg
            would otherwise insert (`_void_transport`).

            Returns True when the post-insert FTQFull latch fired.
            """
            # BAC reads the child's committed skid view — the same accessor the
            # BPU's own unit tests call (`finalized_record`, a plain method).
            # cl_check: allow=R26  (child accessor; bpred_unit_v2_cl.py:3027)
            rec = s.bpu.finalized_record(tid)
            if rec is None or rec is s._next_consumed_record[tid]:
                # Nothing to take, or this exact record was already delivered
                # (the skid is a LEVEL: it holds its entry until the next
                # finalize overwrites it).
                return False
            s._next_consumed_record[tid] = rec

            # §4.6 rule 1's real form under the transport: the committed front
            # continues EXACTLY where the record starts.  A gap here means the
            # lookahead ran ahead of `bacPC` and something was skipped.
            assert rec.start_pc == s._next_bacPC[tid], (
                f"BAC §4.6: the finalized record starts at "
                f"{rec.start_pc:#x} but the committed front `bacPC` is at "
                f"{s._next_bacPC[tid]:#x} (tid={tid}) — `lookaheadPC` lagged "
                "`bacPC`, so a window was lost or double-consumed"
            )
            if s._next_windows_in_flight[tid] > 0:
                s._next_windows_in_flight[tid] -= 1

            # The record's own terminal decides the advance, exactly as §3.3
            # does for the one-cycle response.
            if rec.terminal_idx >= 0:
                next_pc = rec.pred_target
            else:
                next_pc = rec.end_pc
            # ADR-0052 D16: terminal-ness is BAC's to state, and the record's
            # `terminal_idx` is the fact it states it FROM -- the provisional
            # triple's own term, forwarded bit-for-bit by §3.9's emit.  The record
            # used to carry a `branch_taken` alongside it; that was the same bit
            # twice, and it is deleted with the fold.
            term_kind = (
                int(TermKind.TAKEN)
                if rec.terminal_idx >= 0
                else int(TermKind.NO_TERMINAL)
            )
            # ADR-0052 D16: the terminal's POSITION is stated here, once, in
            # absolute window slots -- the same keying as `slots_valid` and the
            # DynInst's `fd_inst_slot`.  Both end-of-FT laws put the target's last
            # granule at `(end_pc - window_base)/2 - 1` (a taken exit ends at its
            # own key + 2, an all-not-taken FT ends at the window edge), so ONE
            # expression serves both and the assembly never re-derives a position
            # from an address.
            term_slot = (rec.end_pc - rec.window_base) // MIN_INST_SIZE - 1

            # --- INSERT (predicted program order), THEN re-check fullness.
            # C-05: the unchecked call was saved only by an invariant nobody
            # stated.  A refused insert is a lost FT, so make the violation
            # loud instead of letting the SM drop it silently.
            assert s.ftq_insert.rdy(), (
                "BACV2 §3.3: ftq_insert is not rdy on the finalize-consume "
                "leg; the one-insert-per-tick / FTQ-drained-every-cycle "
                "invariant is broken"
            )
            s.ftq_insert(
                FTQInsertReq(
                    ftq_tid=rec.tid,
                    ftq_start_pc=rec.start_pc,
                    ftq_end_pc=rec.end_pc,
                    ftq_pred_target=rec.pred_target,
                    ftq_is_branch=rec.is_branch,
                    ftq_term_kind=term_kind,
                    ftq_term_slot=term_slot,
                    ftq_bb_idx=rec.bb_idx,
                    ftq_window_base=rec.window_base,
                    ftq_slots_valid=rec.slots_valid,
                )
            )
            s._next_bacPC[tid] = next_pc

            # --- FTQFull check AFTER the insert (§3.3's normative order).
            if s.ftq_is_full(tid):
                s._next_bacStatus[tid] = BACStatusV2.FTQFull
                return True
            return False

        def _check_signals_and_update(tid, tick_req):
            """BAC v2 §3.2 priority chain P1–P10 (v1 §3.2 minus P3b).

            Reads `_next_bacStatus` so same-cycle transitions are visible.
            Returns True when this thread's status changed.
            """
            old_status = s._next_bacStatus[tid]
            ci = tick_req.commit_info[tid]

            # -- ADR-0057 §6: training intake (replaces ADR-0048 P2.5's
            # direct delivery) -------------------------------------------
            # Ordered above every leg that can truncate the rows the
            # resolves name, as before.  Commit presents ONE machine-wide
            # array of exactly IssueWidth_Branch shared slots (Decision
            # 13 as amended — the width is machine-wide, not per-thread);
            # this leg iterates that shared array and takes the slots
            # whose `tid` names THIS thread, in slot order (the same
            # relative order the arbiter filled them).  Per entry:
            # anchor-validate (the §6 raise stands at INTAKE), then the
            # BPU FILTER QUERY evaluates ADR-0050 D6 against the live
            # row: an entry that owes nothing (no counter write, no
            # install, no TAGE work) is dropped HERE, counted
            # (bac_train_filtered_at_bac — ADR-0048 §5 as amended by
            # ADR-0057: BAC is the second legitimate drop site, for this
            # counted class only).  Everything else enters the
            # per-thread training buffer and drains 1/cycle into the
            # BPU's depth-1 skid, where _do_resolve's own D6 application
            # remains authoritative.
            # Point 2 (2026-11-26): the release-record pull runs
            # BEFORE the drain — a buffered entry anchored to a row
            # the BPU has since freed (and possibly reallocated) is
            # removed here, in the stale class, never delivered.
            # Ride-along (A6): the pull also covers the companion
            # residence, and an awaiting companion is delivered
            # BEFORE the buffer drain (priority on the squash path).
            _invalidate_released_rows(tid)
            _deliver_companion(tid)
            _drain_train_buffer(tid)
            for _slot in tick_req.train_presentation:
                if not _slot.valid or _slot.tid != tid:
                    continue
                _slot_resolve = _slot.resolve
                if _slot_resolve is None or not _slot_resolve.bc_resolve_valid:
                    continue
                # BT3-E: the guard above continues on None, so the
                # resolve that reaches the training buffer is never
                # None; the narrowing read states that at the
                # producing site, under the declared bare type, so
                # the buffered pair is born (BranchResolve, bool),
                # the buffer's declared element (the BT2-2 idiom --
                # the BranchResolve() arm restates the guard's own
                # case and cannot be taken).
                resolve: BranchResolve = (
                    _slot_resolve if _slot_resolve is not None
                    else BranchResolve()
                )
                s._next_bac_train_presented += 1
                _anchor_or_fail(
                    tid,
                    resolve.bc_resolve_bb_idx,
                    "resolve (bc_resolve_bb_idx)",
                )
                # cl_check: allow=R26  (child CallerIfcCL)
                _owed = s.bpu_train_filter_query(resolve)
                if not (
                    _owed.counter_write_owed
                    or _owed.install_owed
                    or _owed.tage_work_owed
                ):
                    s._next_bac_train_filtered += 1
                    continue
                _pinned = bool(
                    resolve.bc_resolve_mispredict
                ) or bool(_owed.install_owed) or bool(
                    _owed.tage_work_owed
                )
                _tbuf = s._next_train_buffer[tid]
                if len(_tbuf) >= s._cfg_train_buf_depth:
                    # Enqueue-to-full (point 1, B2/B3): the victim is
                    # the OLDEST BY ALLOCATION POSITION among the
                    # evictable (counter-write-only, unpinned)
                    # residents — arrival order is NOT age order
                    # (completion skew across cycles; the
                    # squash-winner-first assembly order), so the
                    # first unpinned entry in arrival order is not
                    # necessarily the oldest.  Position ties (records
                    # stamped 0 before assembly) break toward the
                    # earliest arrival.  An eviction is counted
                    # drop_oldest and the arrival enqueues, whatever
                    # its class.  If NO resident is evictable, the
                    # arrival itself is dropped in the drop_arrival
                    # class — covering counter-write-only arrivals
                    # and pinned-class arrivals alike (install/TAGE
                    # and non-winning mispredict lane arrivals; the
                    # winning squash's companion never reaches this
                    # code — it rides the squash path).  A mispredict's
                    # train is NOT redundant with its corrective
                    # (ADR-0048 made `_do_resolve` the sole training
                    # site — the corrective writes no counter and
                    # installs nothing), so an arrival-dropped
                    # mispredict train is a real, counted loss, never
                    # a silent one.
                    _victim = -1
                    _victim_pos = -1
                    for _vi in range(len(_tbuf)):
                        if _tbuf[_vi][1]:
                            continue
                        _pos = _tbuf[_vi][0].bc_resolve_alloc_pos
                        if _victim < 0 or _pos < _victim_pos:
                            _victim = _vi
                            _victim_pos = _pos
                    if _victim < 0:
                        s._next_bac_train_drop_arrival += 1
                        continue
                    s._next_bac_train_drop_oldest += 1
                    _tbuf.pop(_victim)
                _tbuf.append((resolve, _pinned))

            # -- P2 (moved ABOVE P1): commit BB-end / train trigger ------------
            # "Non-exclusive; falls through" (§3.2) has to mean *through P1 too*,
            # and on this CPU it is load-bearing rather than cosmetic.
            #
            # The commit cursor walks with `bc_commit_bb_idx` (§3.6).
            #
            # WITHDRAWN MEASUREMENTS (2026-09-22, F-71).  This note used to
            # quote a bounded effect in commit counts.  Those numbers were
            # measured under the SUPERSEDED `end_of_bb`-gated rule (ADR-0016),
            # which the §3.3 `!=` release rule replaced, and they are NOT
            # valid for the shipped design.  Do not quote them.  What remains
            # true and is why the reorder stays: a mark arriving on a
            # `bc_commit_squash` cycle would be dropped by P1's `return` under
            # P1-first, so P2 is ordered first to keep the commit-time
            # observation ahead of the squash's early return.
            #
            # Ordering P2 first is safe and is not a priority inversion:
            #  * P1's own *event* is untouched — the squash still issues, from
            #    the same fields, this cycle (it is the `_squash`/`_issue_squash`
            #    call below, not a later source the reorder could pre-empt);
            #  * P2 is non-exclusive in v1 too (`bac_cl.py:544-556` fires
            #    `bpu_update_req` and then *falls through* to P3), so this
            #    restores v1's shape rather than inventing one;
            #  * P1's anchor `(bc_commit_bb_idx if mispredict else BPU.cur_bb_idx)`
            #    is read live at P1 and neither `update_req` nor its guard
            #    writes `cur_bb_idx` in this model, so nothing P2 does can
            #    perturb it.  `cmt.bpu_update_addr` is the v1+RTL scheme, where
            #    the update is *registered* — P2 issues in the same cycle here;
            #    and if the port is back-pressured (`rdy()` False) the mark is
            #    retried next cycle, because the committing instruction leaves
            #    the ROB only when it commits, so the mark fires again.
            # I6 (plan-set 2026-09-22, Fix 3) called this a VALIDITY guard: a
            # `None` rode the wire to mean "this commit carries no BB row" and
            # the BPU's release skipped it.  RE-READ 2026-09-25 (plan-set
            # §P2 ruling 5): validity is now asserted at the producer
            # (`commit_cl.py` refuses to emit an unstamped committing head) and
            # at the consumer (`_do_update` asserts), so what this gate actually
            # discriminates is COMMIT PRESENCE: `_next_bc_commit_bb_idx` is
            # re-armed to `None` every cycle that commits nothing, and a cycle
            # that does commit always carries a real row index.  A commit with
            # no row can no longer reach `update_req` at all.
            if tick_req.bc_commit_bb_idx[tid] is not None:
                # C-04: the commit-update port is depth-1 per tid and its rdy
                # is an any-tid reduction; the validated scope is
                # MaxThreads = 1.  A refused update is a lost release (the
                # commit event is one cycle), so it must be loud.
                assert s.update_req.rdy(), (
                    "BACV2 P2: update_req is not rdy (tid=%d); the "
                    "one-update-per-tick / drained-per-tick invariant is "
                    "broken" % tid
                )
                s.update_req(
                    BPUUpdateReq(
                        bpu_update_valid=True,
                        bpu_update_bb_idx=tick_req.bc_commit_bb_idx[tid],
                        bpu_update_tid=tid,
                    )
                )

            # -- P1: commit squash (mispredict = type 1, trap = type 0) ---------
            if tick_req.bc_commit_squash[tid]:
                # -- Ride-along receipt (A4; C4/C5): the winning
                # squash's mispredict training rode THIS beat on the
                # squash path (the corrective arm, or the fence-bulk
                # arm for a companion absorbed by SquashAfterPending).
                # `presented` is counted HERE, once — never at Commit,
                # never at delivery.  The filter query runs at
                # receipt: an owing-nothing companion (the narrow
                # configuration — non-TAGE predictor, conditional
                # branch, mispredicted not-taken, not resident — whose
                # `_do_resolve` would be a no-op) is dropped here,
                # counted in the filter class, and never held: the
                # counted drop is exact, not a loss.  A companion that
                # owes work is threaded through the merge logic below:
                # into `_buffer_retry` when its squash is
                # back-pressured (it rides the pending entry), into
                # `_issue_squash` when it issues now (which flips it
                # into the hold), and stale-counted when the beat is
                # MERGE-DROPPED (never issued, never buffered — its
                # branch sits inside the outstanding squash's kill
                # window).
                _companion = tick_req.bc_train_companion[tid]
                if _companion is not None:
                    s._next_bac_train_presented += 1
                    # cl_check: allow=R26  (child CallerIfcCL)
                    _c_owed = s.bpu_train_filter_query(_companion)
                    if not (
                        _c_owed.counter_write_owed
                        or _c_owed.install_owed
                        or _c_owed.tage_work_owed
                    ):
                        s._next_bac_train_filtered += 1
                        _companion = None
                # ANCHOR (user ruling 2026-09-23, F-73 — both squashes free
                # rows younger than their anchor so that
                #   {strictly-younger} == {rows this squash's ftq_squash
                #   discards} - {anchor}):
                #  * type 1 (corrective): BPredUnit §3.4 — anchor row R =
                #    Z's STAMPED row.  Carrier: `bc_bb_idx` (commit's rob_find
                #    of Z; o3_control_cl.py:388: "bc_bb_idx drives the BAC
                #    corrective squash ... bc_commit_bb_idx drives the BPU
                #    training walk").  The old `bc_commit_bb_idx` is the
                #    COMMIT HEAD's row (P2's walk) — it sat at/near the list
                #    tail while Z's row was older, so hist_squash_to freed
                #    ~nothing and stranded every flushed row (BPU §1.4 R14
                #    line 146's "equals cur_bb_idx" claim is FLAGGED
                #    DEFECTIVE; spec edit is a separate step).
                #  * type 0 (trap / squashAfter — same `_squash` + ftq_squash
                #    pairing, measured on rv64ui-p-{sb,sh,sw} to be the
                #    residual F-73 orphan source): the round-28 LATCH
                #    (`bc_bb_idx`, the ROB head's own row = the flush point
                #    for the ROB-from-head + whole-FTQ discard), reachability
                #    checked in `_type0_anchor`; there is NO FTQ-oldest
                #    fallback (removed — see `_type0_anchor`, fallback:
                #    NONE).  NOT `BPU.cur_bb_idx` (the LIST TAIL,
                #    frees nothing — BAC §3.2 P1's "else BPU.cur_bb_idx" is
                #    FLAGGED DEFECTIVE).
                anchor = (
                    _anchor_or_fail(
                        tid,
                        tick_req.bc_bb_idx[tid],
                        "P1 commit-origin corrective (bc_bb_idx)",
                    )
                    if ci.mispredictInst is not None
                    else _type0_anchor(tid, tick_req.bc_bb_idx[tid])
                )
                squash_type = (
                    SQUASH_TYPE_CORRECTIVE
                    if ci.mispredictInst is not None
                    else SQUASH_TYPE_BULK
                )
                payload = BPUSquashReq(
                    bpu_squash_valid=True,
                    bpu_squash_type=(
                        SQUASH_TYPE_CORRECTIVE
                        if ci.mispredictInst is not None
                        else SQUASH_TYPE_BULK
                    ),
                    bpu_squash_bb_idx=anchor,
                    bpu_squash_tid=tid,
                    bpu_squash_pc=(
                        ci.mispredictInst.bc_misp_inst_pc
                        if ci.mispredictInst is not None
                        else 0
                    ),
                    bpu_squash_target=ci.pc,
                    bpu_squash_taken=ci.branchTaken,
                    bpu_squash_branch_type=(
                        ci.mispredictInst.bc_misp_inst_branch_type
                        if ci.mispredictInst is not None
                        else 0
                    ),
                    bpu_squash_is_uncond=(
                        ci.mispredictInst.bc_misp_inst_is_uncond
                        if ci.mispredictInst is not None
                        else False
                    ),
                    bpu_squash_is_call=False,
                    # CONVENTION BOUNDARY (F-45): `bc_misp_inst_size` is a
                    # RAW BYTE COUNT (the ROB's `inst_size`, kept in bytes
                    # because Commit uses it for `pc + size` address
                    # arithmetic at commit_cl.py:2053/:2135).  The
                    # `bpu_squash_inst_size` field is the 0/1 ENUM (§1.2).
                    # Convert here, at the one place the byte domain meets
                    # the enum domain.  Passing 4 through unconverted made
                    # the BTB record's 1-bit `inst_size` mask to 0 (2 bytes)
                    # and put a 4-byte branch in the WRONG window slot.
                    bpu_squash_inst_size=_size_bytes_to_enum(
                        ci.mispredictInst.bc_misp_inst_size
                        if ci.mispredictInst is not None
                        else 4
                    ),
                    # NOTE (plan-set 2026-09-24 §"RESOLVED (2026-09-25
                    # grill)" ruling 4): the former `bpu_squash_btb_miss`
                    # argument is deleted with the field.  This origin had
                    # no BTB-residency source for it in the first place —
                    # `BcMispredictInst` carries
                    # {seqnum,tid,pc,branch_type,is_uncond,size} only, and
                    # `fd_inst_is_member` (the one signal meaning "BTB
                    # resident at predict") is dropped at decode by
                    # `_convert_to_decode_rename` — so the argument was
                    # never passed here and the field read False.
                )
                pending = s._next_pending_squash[tid]
                if issued_tick[tid]:
                    if (
                        issued_source[tid] == _SQ_SRC_DECODE
                        and pending is None
                    ):
                        # C-02: the decode event already took this tick's one
                        # issue.  The commit is older but cannot unsend it;
                        # hold the commit for next cycle rather than dropping
                        # the only event that frees the commit's rows.
                        _buffer_retry(
                            tid,
                            payload.bpu_squash_bb_idx,
                            squash_type,
                            payload,
                            ci.pc,
                            _SQ_SRC_COMMIT,
                            companion=_companion,
                        )
                    elif _companion is not None:
                        # Merge-dropped beat: never issued, never
                        # buffered — its companion is stale-counted.
                        s._next_bac_train_stale_drop += 1
                    return s._next_bacStatus[tid] != old_status
                if pending is not None:
                    if pending[4] != _SQ_SRC_DECODE:
                        # A commit is already pending: same-origin oldest wins.
                        if _companion is not None:
                            # Merge-dropped beat, as above.
                            s._next_bac_train_stale_drop += 1
                        return s._next_bacStatus[tid] != old_status
                    # C-02: commit supersedes the UN-ISSUED decode event.  The
                    # decode never reached the BPU, so no retraction is needed;
                    # the commit's anchor is older and frees a superset.
                    assert pending[4] == _SQ_SRC_DECODE
                    s._next_pending_squash[tid] = None
                # ADR-0057 §6 (Decision 15): the squash issues in
                # priority, this cycle, never waiting on the train
                # buffer; `_issue_squash` clears the buffer's
                # younger-than-bound entries as it issues.  A rdy
                # refusal still rides the pre-existing retry machinery
                # (which holds both legs together — not a gate).
                if not _issue_squash(
                    tid,
                    payload.bpu_squash_bb_idx,
                    squash_type,
                    payload,
                    _SQ_SRC_COMMIT,
                    companion=_companion,
                ):
                    _buffer_retry(
                        tid,
                        payload.bpu_squash_bb_idx,
                        squash_type,
                        payload,
                        ci.pc,
                        _SQ_SRC_COMMIT,
                        companion=_companion,
                    )
                    return s._next_bacStatus[tid] != old_status
                # (the buffered path applied the redirect itself — §1.4/§3.2
                #  oldest-wins merge applies it immediately, not on landing)
                _squash(tid, ci.pc)
                return s._next_bacStatus[tid] != old_status

            # -- P3a: decode squash (type mismatch; P3b placeholder deleted) ----
            if tick_req.dec_bpu_squash and tick_req.dec_bpu_tid == tid:
                # Same anchor rule as P1 (user ruling 2026-09-23 / §3.4): a
                # decode-detected branch mispredict (type 1) anchors at Z's
                # stamped row — the decode bundle's own `dec_bpu_bb_idx` —
                # not at the list-tail `BPU.cur_bb_idx`.  Type-0 decode
                # squashes (PART 2, ruling 3) anchor at the FT that CONTAINS
                # the resteer branch: the stamped row when it is live, else
                # the FTQ entry covering the branch PC, else FAIL in
                # `_anchor_or_fail` — NEVER `BPU.cur_bb_idx` (the list tail
                # frees nothing) and never FTQ-oldest (the former rung 3
                # fallback, removed; `get_oldest_bpu_anchor` has no BAC
                # caller).
                anchor = (
                    _anchor_or_fail(
                        tid,
                        tick_req.dec_bpu_bb_idx,
                        "P3a decode-origin corrective (dec_bpu_bb_idx)",
                    )
                    if tick_req.dec_bpu_branch_mispredict
                    else _decode_type0_anchor(
                        tid, tick_req.dec_bpu_bb_idx, tick_req.dec_bpu_pc
                    )
                )
                if _squash_this_cycle(tid):
                    return s._next_bacStatus[tid] != old_status
                squash_type = (
                    SQUASH_TYPE_CORRECTIVE
                    if tick_req.dec_bpu_branch_mispredict
                    else SQUASH_TYPE_BULK
                )
                payload = BPUSquashReq(
                    bpu_squash_valid=True,
                    bpu_squash_type=(
                        SQUASH_TYPE_CORRECTIVE
                        if tick_req.dec_bpu_branch_mispredict
                        else SQUASH_TYPE_BULK
                    ),
                    bpu_squash_bb_idx=anchor,
                    bpu_squash_tid=tid,
                    bpu_squash_pc=tick_req.dec_bpu_pc,
                    bpu_squash_target=tick_req.dec_bpu_next_pc,
                    bpu_squash_taken=tick_req.dec_bpu_branch_taken,
                    bpu_squash_branch_type=tick_req.dec_bpu_branch_type,
                    bpu_squash_is_uncond=tick_req.dec_bpu_is_uncond,
                    bpu_squash_is_call=tick_req.dec_bpu_is_call,
                    bpu_squash_inst_size=tick_req.dec_bpu_inst_size,
                    # NOTE (plan-set 2026-09-24 §"RESOLVED (2026-09-25
                    # grill)" ruling 4): the former
                    # `bpu_squash_btb_miss=tick_req.dec_bpu_btb_miss`
                    # argument is deleted with the field.  Its promote gate
                    # was withdrawn by the 2026-09-25 "all ANB" ruling, and
                    # `dec_bpu_btb_miss` had no live producer in
                    # `decode_cl.py` (ADR-0047 §6 composes the decode-time
                    # BTB-miss signal dead), so this plumbed a constant
                    # False into a constant-no-op consumer.
                )
                # ADR-0057 §6 (Decision 15, as at P1): the squash
                # issues in priority this cycle; `_issue_squash`
                # performs the selective buffer clear as it issues.
                if not _issue_squash(
                    tid, anchor, squash_type, payload, _SQ_SRC_DECODE
                ):
                    _buffer_retry(
                        tid,
                        anchor,
                        squash_type,
                        payload,
                        tick_req.dec_bpu_next_pc,
                        _SQ_SRC_DECODE,
                    )
                    return s._next_bacStatus[tid] != old_status
                _squash(tid, tick_req.dec_bpu_next_pc)
                return s._next_bacStatus[tid] != old_status

            # -- P6: FTQ not ready (and not Idle) -> Idle -----------------------
            if (
                not s.ftq_is_ready(tid)
                and s._next_bacStatus[tid] != BACStatusV2.Idle
            ):
                s._next_bacStatus[tid] = BACStatusV2.Idle
                return s._next_bacStatus[tid] != old_status

            # -- P7: !ftq_full while FTQFull -> Running (re-arm) ----------------
            if (
                not s.ftq_is_full(tid)
                and s._next_bacStatus[tid] == BACStatusV2.FTQFull
            ):
                s._next_bacStatus[tid] = BACStatusV2.Running
                return s._next_bacStatus[tid] != old_status

            # -- P9: ftq_full -> FTQFull ---------------------------------------
            if s.ftq_is_full(tid):
                s._next_bacStatus[tid] = BACStatusV2.FTQFull
                return s._next_bacStatus[tid] != old_status

            # -- P10: FTQ ready + was Idle -> Running --------------------------
            if (
                s.ftq_is_ready(tid)
                and s._next_bacStatus[tid] == BACStatusV2.Idle
            ):
                s._next_bacStatus[tid] = BACStatusV2.Running
                return True

            return s._next_bacStatus[tid] != old_status

        # =======================================================================
        # Layer 4 — FT generation (BAC v2 §3.3).  Order is NORMATIVE:
        #   entry test -> window read -> filter -> predict -> INSERT -> advance
        #   `bacPC` -> FTQFull check.
        # =======================================================================

        def _generate_fetch_target(tid):
            """Form at most ONE combined FT this cycle.  Returns True when the
            post-insert FTQFull latch fired.

            Order is NORMATIVE (§3.3): entry test -> window read -> filter ->
            predict -> INSERT -> advance `bacPC` -> FTQFull check.
            """
            # --- ENTRY TEST (§3.3): no FT, `bacPC` untouched, no window read.
            if s.ftq_is_full(tid):
                s._next_bacStatus[tid] = BACStatusV2.FTQFull
                return True

            # §4.6 rule 1, checked where it can actually fail: under the
            # one-cycle configuration accept and finalize are the same tick, so
            # no speculative advance may be outstanding when generation starts.
            # A reset site that moves one register and not the other raises
            # here, in the composed gate, rather than silently splitting the
            # two PCs before 2A.5 makes a divergence legal.
            if not s._cfg_l2_enable:
                assert s._next_lookaheadPC[tid] == s._next_bacPC[tid], (
                    f"BAC §4.6: lookaheadPC {s._next_lookaheadPC[tid]:#x} != "
                    f"bacPC {s._next_bacPC[tid]:#x} at tid={tid} under the "
                    f"one-cycle configuration"
                )
            else:
                # 2A.4' T2: the parity assert is DISARMED here.  It is a
                # one-cycle invariant, and with the transport armed the two
                # PCs legitimately differ by the windows in flight — the
                # consume leg moves `bacPC`, generation moves `lookaheadPC`.
                # What replaces it is the pair of statements the plan names,
                # both of which can actually fail:
                #   (a) divergence is only legal while a window IS in flight
                #       (so a lost consume cannot leave the two PCs split with
                #       nothing outstanding — the deadlock/pc-skew form);
                #   (b) the in-flight count never exceeds the bound ADR-0049 §8
                #       sets (`predict_latency x maxFTPerCycle`), which is what
                #       "differ by AT MOST the windows in flight" means with
                #       one FT per cycle.
                # "lookaheadPC never lags bacPC" is checked at the consume
                # itself (`_consume_finalized`'s start_pc == bacPC), which is
                # the only place the two are comparable: program order here is
                # not numeric order — a taken terminal jumps the lookahead to a
                # LOWER address than the committed front every time a loop
                # iterates, and that is legal.
                bound = s._cfg_predict_latency * s.cfg_max_ft_per_cycle
                assert s._next_windows_in_flight[tid] <= bound, (
                    f"BAC §4.6/ADR-0049 §8: {s._next_windows_in_flight[tid]} "
                    f"windows in flight at tid={tid} exceed the bound {bound}"
                )
                if s._next_lookaheadPC[tid] != s._next_bacPC[tid]:
                    assert s._next_windows_in_flight[tid] > 0, (
                        f"BAC §4.6: lookaheadPC {s._next_lookaheadPC[tid]:#x} "
                        f"and bacPC {s._next_bacPC[tid]:#x} differ at tid={tid} "
                        "with nothing in flight — a finalized record was "
                        "consumed without advancing the committed front"
                    )

            # 2A.6 T7c / §1.8: `predict_req` is "valid only while `ready` is
            # asserted" — and §1.8's `ready` IS `predict_ft.rdy()`, not a separate
            # signal (R20 waived on the BPU's side for exactly this).  Asking the
            # port's own guard is the CL idiom for "may I send": one surface, so the
            # level and the callee's acceptance test cannot drift into disagreeing.
            # The hold sits BEFORE the window read as well as before the predict,
            # because `BTBv2CL._window_req` buffers an MRU promotion on a hit and a
            # "held" cycle that still touches replacement state is not held.
            # Nothing advances: `lookaheadPC`, `bacPC` and the in-flight count all
            # keep their values — the same "emit nothing, hold, retry unchanged"
            # posture §4.5 gives the one-cycle reject.
            #
            # The fold costs thread granularity: `rdy()` takes no tid, so it is the
            # BPU's any-tid reduction and closes for every thread when one fills its
            # ring.  At `numThreads == 1` that is the same statement as the
            # per-thread level §1.8's row describes; a second thread makes the
            # coarser reading real, and that is what R20's waiver buys.
            # BT3-A: the guard asked is the called leg's --
            # `predict_ft_accept.rdy()` armed (§1.8's `ready`),
            # `predict_ft.rdy()` dark.
            if s._cfg_l2_enable:
                _predict_ready = s.predict_ft_accept.rdy()
            else:
                _predict_ready = s.predict_ft.rdy()
            if not _predict_ready:
                s._next_ready_hold_cycles += 1
                # §1.8's `ready` is a level BAC reads before it issues, so a
                # held cycle issues NOTHING — not even the window read, whose
                # BTB call carries an MRU promotion.  The lookahead PC and the
                # committed front both stay put: nothing was accepted, so nothing
                # advanced.  With the transport dark `ready` answers True, so this
                # rung is inert by construction.
                return False

            start_pc = s._next_lookaheadPC[tid]
            # align_down(start_pc, FT_SIZE).  FT_SIZE is a power of two, so the
            # mask is exact (and stays synthesizable, unlike / and %).
            wbase = start_pc & ~(FT_SIZE - 1)

            # --- WINDOW READ: exactly ONE read per FT (§3.3/§1.6).  The response
            #     carries `window_base`; the payload below uses the local
            #     `wbase` so the two agree by construction.
            win = s.btb_window_req(BTBWindowReq(start_pc=start_pc, tid=tid))
            if win is None:
                return False

            # --- START FILTER + SLICE (§7 A-1, §3.3).  `len(recs) <= cap` is an
            #     invariant at the default cap (FT_SIZE/minInstSize == cap), so
            #     §7 A-2's over-cap truncation path is not implemented.
            # Pre-allocated to the structural maximum (R24: hardware has no
            # dynamic memory); `n` is the occupancy and entries >= n are never
            # read (every consumer takes `count=n`).
            recs = [None] * s.cfg_slot_count
            n = 0
            for i in range(s.cfg_slot_count):
                if i < win.count:
                    r = win.records[i]
                    if (
                        r is not None
                        and r.valid
                        # §0.2(5): the filter compares the KEY, which after
                        # §0.2(1) is just the slot address.  Equality is a real
                        # member — the 32-bit branch whose head the previous FT
                        # fetched — not the false member this comparison was
                        # written to exclude when records sat on their start.
                        and (wbase + MIN_INST_SIZE * r.offset >= start_pc)
                    ):
                        recs[n] = r
                        n += 1
            # `n <= cap` is an invariant at the default cap
            # (FT_SIZE/minInstSize == cfg_ft_max_branches == 16), so §7 A-2's
            # over-cap truncation path is unreachable and not implemented.
            assert n <= s.cfg_ft_max_branches

            # --- PREDICT: once per FT, INCLUDING count == 0 (§1.6). ------------
            _ft_req = BPUPredictFTReq(
                valid=True,
                tid=tid,
                start_pc=start_pc,
                window_base=wbase,
                count=n,
                records=recs,
            )
            # BT3-A: BAC calls the leg its own configuration selects,
            # and each leg's response is consumed in its own branch
            # under its own name -- the two responses are distinct
            # spec types (§1.1 vs §1.8) and never share a local.
            if s._cfg_l2_enable:
                presp_a = s.predict_ft_accept(_ft_req)
                if presp_a is None or not presp_a.valid:
                    return False
                # 2A.4' T2 §4.6: with the transport ARMED the response above is
                # the PROVISIONAL one (BPU §1.8) — it ACCEPTED the window, it
                # did not answer it.  Generation therefore advances
                # `lookaheadPC` and NOTHING else: no `ftq_insert`, no `bacPC`,
                # no `bacStatus` write.  The triple that moves it is the
                # response's own `terminal_idx/end_pc/pred_target`, with the
                # same terminal/no-terminal rule the one-cycle path applies
                # below — no re-derivation from `recs`, because the stage that
                # answers for the FTQ is finalize, not this one.
                # 2A.6: `accepted=0` is unreachable on the bound path now — the
                # port's guard closes one loop earlier, and a call that did reach
                # the callee at the bound raises instead of being declined.  The
                # leg stays because §1.8's response still carries the flag, and
                # a refused lookahead must hold generation exactly as §4.5's
                # reject holds the committed PC.
                if not presp_a.accepted:
                    return False
                s._next_lookaheadPC[tid] = (
                    presp_a.pred_target
                    if presp_a.terminal_idx >= 0
                    else presp_a.end_pc
                )
                s._next_windows_in_flight[tid] += 1
                return False

            presp = s.predict_ft(_ft_req)
            if presp is None or not presp.valid:
                # hist_full reject = TRUE backpressure (§3.3/§4.5): emit NOTHING,
                # hold `bacPC`, stay Running, end generation for the tick.  A
                # fall-through FT through a rejected predict poisons the anchor
                # chain and deadlocks, so it is never emitted.
                return False

            term = presp.terminal_idx
            if term >= 0:
                # Terminal (any type, predicted taken): exclusive end at the
                # terminal's own end; `bacPC` jumps to the predicted target.
                # BAC §0.2(2): the end is `key + 2` for BOTH sizes, so BAC forms an
                # FT boundary with no instruction-length term at all — the property
                # that makes the last-2-byte convention worth having, and the reason
                # a 16-bit `c.j` and a 32-bit `j` cannot disagree at an end site.
                end_pc = wbase + MIN_INST_SIZE * (recs[term].offset + 1)
                next_pc = presp.pred_target
                is_branch = True
                term_kind = int(TermKind.TAKEN)
                pred_target = presp.pred_target
            else:
                # No terminal: window edge (all-NT member set) or branch-less.
                # §7 A-2's over-cap case cannot arise at the default cap.
                end_pc = wbase + FT_SIZE
                next_pc = end_pc
                is_branch = n > 0
                term_kind = int(TermKind.NO_TERMINAL)
                pred_target = NO_PRED_TARGET  # §7 A-3 sentinel (BPU returns 0)

            # ADR-0052 D16: one position expression for both laws -- see the
            # finalize-consume insert for why `(end_pc - wbase)/2 - 1` is the
            # target's last granule whichever law ended it.
            term_slot = (end_pc - wbase) // MIN_INST_SIZE - 1

            # --- PROVISIONAL (§4.6): the response the callee just returned is
            #     the provisional answer, and only the lookahead consumes it.
            #     Under the one-cycle configuration the finalize below is this
            #     same tick, so the two advances land together; 2A.5 separates
            #     them by `predict_latency` cycles and nothing here changes.
            s._next_lookaheadPC[tid] = next_pc

            # --- FINALIZE (predicted program order), THEN re-check fullness.
            #     The finalized record is the only thing that carries `bb_idx`
            #     and the only thing allowed to touch the FTQ or `bacPC`.
            # C-05: same checked-insert law as the consume leg.
            assert s.ftq_insert.rdy(), (
                "BACV2 §3.3: ftq_insert is not rdy on the generation leg; "
                "a refused insert would silently lose the FT"
            )
            s.ftq_insert(
                FTQInsertReq(
                    ftq_tid=tid,
                    ftq_start_pc=start_pc,
                    ftq_end_pc=end_pc,
                    ftq_pred_target=pred_target,
                    ftq_is_branch=is_branch,
                    ftq_term_kind=term_kind,
                    ftq_term_slot=term_slot,
                    ftq_bb_idx=presp.bb_idx,
                    ftq_window_base=wbase,
                    ftq_slots_valid=_slots_bitmap(recs, n),
                )
            )
            s._next_bacPC[tid] = next_pc

            # --- FTQFull check AFTER the insert ("The insert MUST precede the
            #     fullness check"): the fullness observed is post-insert, and an
            #     FT produced by an accepted prediction is always inserted.
            if s.ftq_is_full(tid):
                s._next_bacStatus[tid] = BACStatusV2.FTQFull
                return True
            return False

        # =======================================================================
        # Public accessors (same-cycle `next_*` view, as v1)
        # =======================================================================

        def get_status(tid):
            return s._next_bacStatus[tid]

        def get_train_census():
            """ADR-0057 §6 census (same-cycle `next_*` view, this
            file's accessor convention).

            Identity: presented == filtered_at_bac + drop_oldest +
            drop_arrival + stale_drop + delivered + buffered_now.
            `buffered_now` counts every non-terminal residence: the
            train buffers PLUS the ride-along companion residence
            (the hold slot, and a companion still riding its
            back-pressured squash's pending entry).
            """
            return {
                "presented": s._next_bac_train_presented,
                "filtered_at_bac": s._next_bac_train_filtered,
                "drop_oldest": s._next_bac_train_drop_oldest,
                "drop_arrival": s._next_bac_train_drop_arrival,
                "stale_drop": s._next_bac_train_stale_drop,
                "delivered": s._next_bac_train_delivered,
                "buffered_now": (
                    sum(len(b) for b in s._next_train_buffer)
                    + sum(
                        1
                        for h in s._next_train_companion_hold
                        if h is not None
                    )
                    + sum(
                        1
                        for p in s._next_pending_squash
                        if p is not None and p[5] is not None
                    )
                ),
            }

        def get_pc(tid):
            return s._next_bacPC[tid]

        def set_pc(tid, pc):
            s._next_bacPC[tid] = pc
            s._next_lookaheadPC[tid] = pc
            # C-03: the reset supersedes any un-issued squash for the old
            # front.  The flag protects the same-tick seed; the `_next_` clear
            # makes the reset visible to this tick's later readers.
            s._pending_squash_clear[tid] = True
            s._next_pending_squash[tid] = None
            # 2A.4' T2: a committed-front reset under the transport discards
            # the speculation younger than it, same law as `_squash`.
            if s._cfg_l2_enable:
                _void_transport(tid)

        def set_status(tid, status):
            s._next_bacStatus[tid] = status

        def update_bac_status():
            """§3.1 updateBACStatus: global Active iff any thread is Running or
            Squashing."""
            for tid in range(s._cfg_num_threads):
                if s._next_bacStatus[tid] in (
                    BACStatusV2.Running,
                    BACStatusV2.Squashing,
                ):
                    return True
            return False

        def clear_states(tid, committed_pc):
            """§3.5 clearStates."""
            s._next_bacStatus[tid] = BACStatusV2.Running
            s._next_bacPC[tid] = committed_pc
            s._next_lookaheadPC[tid] = committed_pc
            # C-03: the cleared front supersedes the old pending squash.
            s._pending_squash_clear[tid] = True
            s._next_pending_squash[tid] = None
            s.ftq_reset_state(tid)
            # 2A.4' T2: §3.5's reset is a committed-front reset too.
            if s._cfg_l2_enable:
                _void_transport(tid)

        def drain_complete():
            """§1.7 quiescence query."""
            resp = s.bpu_drain_complete(None)
            if resp is not None and not resp:
                return False
            for tid in range(s._cfg_num_threads):
                if s._next_bacStatus[tid] != BACStatusV2.Idle:
                    return False
            return True

        @update_once
        def up_tick():
            """BAC v2 §3.1 per-cycle tick: P8 (the Squashing→Running
            auto-transition) → P0a (retry a squash a full BPU refused) → P1
            (checkSignalsAndUpdate, §3.2 P1–P10) → P2 (generateFetchTarget,
            only while Running)."""
            for _t in range(s._cfg_num_threads):
                issued_tick[_t] = False
                issued_source[_t] = None
                serialize_after_tick[_t] = False
                companion_fresh[_t] = False

            # §2.1: `_num_taken` is a PER-TICK budget (1 bit), not a register.
            # With maxFTPerCycle == 1 and <=1 taken terminal per FT it is
            # structurally always 0..1; it is kept as a local wire, exactly as
            # v1 kept `num_taken` a local (bac_cl.py:723).
            num_taken = 0
            for tid in range(s._cfg_num_threads):
                # 2A.6 T7b B2b: same-tick mark for "this thread took a committed-PC
                # reset this pass" (`_void_transport` sets it). The retry leg below
                # reads it, and like every other per-tick local it is seeded here
                # rather than surviving from the previous tick.
                s._void_tick[tid] = False
                status_change = False

                # Seed the outstanding-squash shadow from committed state
                # (§2.2 shadow pattern): `up_commit` latched it at the tick
                # boundary, and P8/P0a below read the `_next_` view.  Without
                # this seed a second tick would start from `None` and the
                # latched squash would never be retried — losing it, which is
                # exactly the R9 violation the register exists to prevent.
                # C-03: a reset/deactivate clears it instead; the check is
                # here, BEFORE P0a, so the old squash is never retried.
                if s._pending_squash_clear[tid] or s._pending_deactivate[tid]:
                    # Ride-along (C1): the companion's lifecycle follows
                    # its pending squash — clearing the squash clears
                    # the riding companion with it.  It was presented
                    # at receipt and will never be delivered, so it is
                    # counted stale here, exactly once (the state entry
                    # is discarded below and committed as None).
                    _disc = s._state_pending_squash[tid]
                    if _disc is not None and _disc[5] is not None:
                        s._next_bac_train_stale_drop += 1
                    s._next_pending_squash[tid] = None
                else:
                    s._next_pending_squash[tid] = s._state_pending_squash[tid]
                s._pending_squash_clear[tid] = False
                # ADR-0057 §6: seed the training buffer's next-view from
                # committed state (same shadow pattern).
                s._next_train_buffer[tid] = list(
                    s._state_train_buffer[tid]
                )
                # Ride-along: seed the companion hold the same way.
                # (Deactivate does NOT clear the train buffer today —
                # its entries persist — so the awaiting hold likewise
                # persists across a deactivate; reset clears both
                # together in up_commit.)
                s._next_train_companion_hold[tid] = (
                    s._state_train_companion_hold[tid]
                )

                # Seed this tick's serialize-after level from the bus beat this
                # thread is about to process.  It gates the BTB flush in
                # `_squash`, so it must be the level that rides the SAME beat
                # as the commit squash it belongs to (`bc_commit_squash`).
                if s._pending_tick_req[tid] is not None:
                    serialize_after_tick[tid] = bool(
                        s._pending_tick_req[tid].bc_serialize_after_squash[tid]
                    )

                # P0 of §4.6 (2A.4' T3b): inform the BPU of this cycle's FTQ
                # fullness BEFORE anything else reads it, because §3.9 puts the
                # `ftq_full` test at the head of `finalize(w)` and BAC §4.6's
                # row says a full FTQ "stalls finalize and transitively
                # `ready`".  The BPU has no view of the FTQ (it is this block's
                # child, not the BPU's), and a caller may not write a child's
                # state, so the only spec-conformant shape is this block driving
                # a level into the BPU's `notify_ftq_full` callee.
                #
                # It is ONE call per tid per cycle carrying the same
                # `ftq_is_full(tid)` that latches this block's own `FTQFull`
                # status — so the stall and the status can never disagree — and
                # it is RE-DRIVEN every cycle in both directions: driving it low
                # IS the clearing, which is why no second clearing mechanism
                # exists here.  Driving it at the top of the tick, ahead of the
                # consume leg's post-insert latch, is what makes it one cycle
                # conservative rather than one cycle late: the record already in
                # the BPU's skid is HELD (the skid is a level), never
                # overwritten.
                #
                # Gated on the transport: with L2 dark this call does not
                # happen, the BPU's finalize stage does not exist, and the
                # one-cycle gate stays byte-identical.
                if s._cfg_l2_enable:
                    s.bpu_notify_ftq_full(tid, s.ftq_is_full(tid))

                # P8 of §3.2: Squashing -> Running (auto).  Evaluated before
                # P1 so a same-cycle squash re-enters Squashing, and before the
                # retry so the two cannot both claim this tid's transition.
                if (
                    s._state_bacStatus[tid] == BACStatusV2.Squashing
                    and s._next_pending_squash[tid] is None
                ):
                    s._next_bacStatus[tid] = BACStatusV2.Running
                    status_change = True

                # P0a: re-issue a squash that a full BPU refused last cycle
                # (§1.4 R9).  Done before the priority chain so a retained
                # local retry keeps single ownership of this tid's one
                # outstanding squash.
                if s._next_pending_squash[tid] is not None:
                    if _retry_squash(tid):
                        status_change = True

                # P1: checkSignalsAndUpdate (§3.2 P1-P10).
                if s._pending_tick_req[tid] is not None:
                    sc = _check_signals_and_update(
                        tid, s._pending_tick_req[tid]
                    )
                    status_change = status_change or sc
                    s._pending_tick_req[tid] = None

                # Deactivate (handled with the tick: v1's buffered leg).
                if s._pending_deactivate[tid]:
                    s._pending_deactivate[tid] = False
                    s._next_bacStatus[tid] = BACStatusV2.Idle
                    s._next_bacPC[tid] = 0
                    s._next_lookaheadPC[tid] = 0
                    s.ftq_reset_state(tid)
                    # 2A.4' T2: this is one of the committed-PC reset sites,
                    # so under the transport it also discards the in-flight
                    # window and the latched record (§3.9's kill set).
                    if s._cfg_l2_enable:
                        _void_transport(tid)
                    status_change = True

                # P1.5 of §4.6 (2A.4' T2): the FINALIZE-CONSUME leg, strictly
                # BEFORE generation and strictly after every leg that can
                # redirect this thread.  Ordering is the whole point:
                #  - after P8/P0a/P1, because a squash voids the record it is
                #    about to insert (§3.9's kill set);
                #  - before P2, because a window cannot consume a record
                #    finalized in its own cycle — `bac.up_tick` runs before
                #    `bpu.up_process`, so what this reads is last cycle's
                #    finalize.  §4.6's phase table names this leg P2 and moves
                #    generation behind it.
                # Gated on `Running` exactly like generation: an FTQFull or
                # Squashing thread must NOT take delivery, and the skid holds
                # the record until it is re-armed (§3.3's "the insert MUST
                # precede the fullness check" is why the latch below runs after
                # the insert rather than screening it).
                if (
                    s._cfg_l2_enable
                    and s._next_bacStatus[tid] == BACStatusV2.Running
                ):
                    sc = _consume_finalized(tid)
                    status_change = status_change or sc

                # P1.6 — the RETRY consume leg (BAC v2 §4.6's `Retry` row, 2A.6 T7b
                # B2b).  STRICTLY AFTER P1.5 and STRICTLY BEFORE generation, and the
                # position is not a preference:
                #  - after the consume, because the record this thread is taking
                #    delivery of is OLDER than the retried window (§4.6: "nothing
                #    younger than the retry point had finalized"), and consuming it
                #    first is what moves `bacPC` onto the retried window's own
                #    `start_pc`.  Rewinding before that would leave `lookaheadPC`
                #    BEHIND `bacPC`, which §4.6's own parity assert names as a lost
                #    or double-consumed window;
                #  - before generation, because §4.6's phase row says exactly that,
                #    and a window formed from the un-rewound lookahead is the
                #    discarded path re-entering the ring.
                # NOT gated on `Running`, unlike both neighbours: a rewind only moves
                # speculative state BACKWARDS, so there is no condition under which
                # honouring it is unsafe, and a pulse dropped because the FTQ happened
                # to be full would leave `lookaheadPC` ahead of a ring the BPU already
                # emptied — the one state `_consume_finalized`'s parity assert exists
                # to catch.
                if s._cfg_l2_enable:
                    # §1.8's retry edge has a payload type and a one-cycle
                    # lifecycle, so it is a message and crosses a pair. What makes it
                    # unlike `resolve_req` is only who initiates: BAC READS it at
                    # the top of its own tick, before generation (§4.6), because the
                    # composition edge puts `bpu.up_process` after this block — a push
                    # would arrive one cycle late and could not rewind the front
                    # before this cycle's window was issued.
                    rinfo = s.bpu_retry_pending(tid)
                    if rinfo is not None:
                        # A squash/reset in THIS tick already did the rewind, with a
                        # better target (the corrected front). Count it as superseded
                        # rather than consumed so §1.8's edge stays accountable: the
                        # census law is `retry_total == retry_consumes +
                        # retry_superseded`, which says every pulse BAC was given was
                        # either acted on or explained.
                        if s._void_tick[tid]:
                            s._next_retry_superseded = (
                                s._next_retry_superseded + 1
                            )
                        else:
                            _consume_retry(tid, rinfo)

                # P2: generateFetchTarget — only while Running (§3.3).  A
                # squash taken at P1/P3a set Squashing, so this test is False
                # and this cycle's prediction is cancelled by construction.
                if s._next_bacStatus[tid] == BACStatusV2.Running:
                    sc = _generate_fetch_target(tid)
                    status_change = status_change or sc


        # ===================================================================
        # Layer 5 — @update_ff: the ONLY writer of `state_*` (R14/R15)
        # ===================================================================

        @update_ff
        def up_commit():
            if s.reset:
                # R17: exact mirror of the construct initializers.
                s._state_bacPC = [s._cfg_initial_pc] * s._cfg_num_threads
                s._next_bacPC = [s._cfg_initial_pc] * s._cfg_num_threads
                s._state_lookaheadPC = [s._cfg_initial_pc] * s._cfg_num_threads
                s._next_lookaheadPC = [s._cfg_initial_pc] * s._cfg_num_threads
                # 2A.4' T2: R17 — the consume leg's two books mirror their
                # construct initializers exactly.  `_state_consumed_record`
                # resets to `None` together with the BPU's `_state_finalized`
                # (the same `sim_reset()` reaches both), so no record can be
                # marked delivered before it exists.
                s._state_windows_in_flight = [0] * s._cfg_num_threads
                s._next_windows_in_flight = [0] * s._cfg_num_threads
                s._state_ready_hold_cycles = 0
                s._next_ready_hold_cycles = 0
                # 2A.6 T7b B2b: R17 — the retry-consume census mirrors construct.
                s._state_retry_consumes = 0
                s._next_retry_consumes = 0
                s._state_retry_superseded = 0
                s._next_retry_superseded = 0
                s._state_consumed_record = [None] * s._cfg_num_threads
                s._next_consumed_record = [None] * s._cfg_num_threads
                s._state_bacStatus = [BACStatusV2.Idle] * s._cfg_num_threads
                s._next_bacStatus = [BACStatusV2.Idle] * s._cfg_num_threads
                s._state_pending_squash = [None] * s._cfg_num_threads
                s._next_pending_squash = [None] * s._cfg_num_threads
                # R17: ADR-0057 §6 training buffer + census mirrors.
                s._state_train_buffer = _make_train_buffer()
                s._next_train_buffer = _make_train_buffer()
                s._state_bac_train_presented = 0
                s._next_bac_train_presented = 0
                s._state_bac_train_filtered = 0
                s._next_bac_train_filtered = 0
                s._state_bac_train_drop_oldest = 0
                s._next_bac_train_drop_oldest = 0
                s._state_bac_train_drop_arrival = 0
                s._next_bac_train_drop_arrival = 0
                s._state_bac_train_stale_drop = 0
                s._next_bac_train_stale_drop = 0
                s._state_bac_train_delivered = 0
                s._next_bac_train_delivered = 0
                # R17: ride-along companion hold mirrors.
                s._state_train_companion_hold = _make_train_companion_hold()
                s._next_train_companion_hold = _make_train_companion_hold()
                s._pending_tick_req = [None] * s._cfg_num_threads
                s._pending_deactivate = [False] * s._cfg_num_threads
                s._pending_squash_clear = [False] * s._cfg_num_threads
            else:
                for tid in range(s._cfg_num_threads):
                    s._state_bacPC[tid] = s._next_bacPC[tid]
                    s._state_lookaheadPC[tid] = s._next_lookaheadPC[tid]
                    # 2A.4' T2: the ONLY writer of `state_*` (R14/R15) commits
                    # the consume leg's two books the same way.
                    s._state_windows_in_flight[tid] = (
                        s._next_windows_in_flight[tid]
                    )
                    s._state_ready_hold_cycles = s._next_ready_hold_cycles
                    s._state_retry_consumes = s._next_retry_consumes
                    s._state_retry_superseded = s._next_retry_superseded

                    s._state_consumed_record[tid] = s._next_consumed_record[
                        tid
                    ]
                    s._state_bacStatus[tid] = s._next_bacStatus[tid]
                    s._state_pending_squash[tid] = s._next_pending_squash[tid]
                    # ADR-0057 §6: commit the training buffer + census.
                    s._state_train_buffer[tid] = list(
                        s._next_train_buffer[tid]
                    )
                    # Ride-along: commit the companion hold.
                    s._state_train_companion_hold[tid] = (
                        s._next_train_companion_hold[tid]
                    )
                    s._state_bac_train_presented = (
                        s._next_bac_train_presented
                    )
                    s._state_bac_train_filtered = (
                        s._next_bac_train_filtered
                    )
                    s._state_bac_train_drop_oldest = (
                        s._next_bac_train_drop_oldest
                    )
                    s._state_bac_train_drop_arrival = (
                        s._next_bac_train_drop_arrival
                    )
                    s._state_bac_train_stale_drop = (
                        s._next_bac_train_stale_drop
                    )
                    s._state_bac_train_delivered = (
                        s._next_bac_train_delivered
                    )

        # Public accessors (same-cycle `next_*` view, v1's convention).
        # v1 exposes each closure as an attribute (bac_cl.py:1298-1314).
        s.get_status = get_status
        s.get_train_census = get_train_census
        s.get_pc = get_pc
        s.set_pc = set_pc
        s.set_status = set_status
        s.drain_complete = drain_complete
        s.update_bac_status = update_bac_status
        s.clear_states = clear_states

        # Landed block-test driver convention (v1 parity): tests drive
        # `dut.tick_req_ifc(req)` then `dut.sim_tick()`.
        s.up_tick = up_tick
        s.up_commit = up_commit

        # 2A.4' T2: the composition edge the consume leg's ONE-cycle latency is
        # defined by.  `U(bac.up_tick) < U(bpu.up_process)` is what makes "read
        # the COMMITTED finalized view" a one-cycle consume instead of a
        # same-cycle one, and the BPU documents it in `_predict_ft`'s note;
        # `frontend_cl.py:385` adds it for the composed core.  It is declared
        # here as well because BAC owns the BPU: the parent's copy of the edge
        # is then a duplicate (harmless), and a standalone BACV2 block test —
        # which has no parent to add it — schedules the same way the composed
        # core does.  Without it the BPU drain may land BEFORE BAC's tick (the
        # order of unconstrained blocks is a shuffle), which silently turns the
        # one-cycle consume into a two-cycle one.
        # Scoped to the transport: with `cfg_l2_enable` off this edge is not
        # added, so the one-cycle configuration's schedule is untouched.
        if s._cfg_l2_enable:
            s.add_constraints(U(up_tick) < U(s.bpu.up_process))

        # Serialize-after BTB invalidation — the flush pulse is issued from
        # inside `up_tick` (via `_squash`), but PyMTL3 sees calls made from a
        # helper as plain Python: no edge is derived.  This one orders the
        # block before its own outgoing call, and the callee's own chain
        # (BPU fan-out -> each array's `flush_req` -> every bank's
        # `up_process`) then carries the flush into the SAME update pass, so
        # the arrays are invalid at the R -> R+1 edge.  Without it the call
        # lands a pass late and the first post-redirect read still sees stale
        # targets.  Both configurations need it, so it is NOT under the
        # `cfg_l2_enable` guard above.
        s.add_constraints(U(up_tick) < M(s.btb_flush_req))

        # ... and here is the composed-model half of that chain.  The BPU's
        # `btb_flush_req` is a CALLEE of this block, so in the composed core
        # PyMTL3 has no calling block to anchor `M(btb_flush_req)` (the call
        # is one level down, in `_squash`); the M-edge above therefore
        # reaches no bank on its own.  The bank blocks are grandchildren, and
        # ordering a parent block against a grandchild block is this repo's
        # established parent edge (`frontend_cl.py`'s
        # `U(bac.up_tick) < U(bac.bpu.up_process)`), so the redirect pass is
        # stated directly.  Both arrays, because ADR-0049's flush clears both.
        for _b in range(len(s.bpu.btb.banks)):
            s.add_constraints(U(up_tick) < U(s.bpu.btb.banks[_b].up_process))
        if s._cfg_l2_enable:
            for _b in range(len(s.bpu.l2.banks)):
                s.add_constraints(
                    U(up_tick) < U(s.bpu.l2.banks[_b].up_process)
                )
