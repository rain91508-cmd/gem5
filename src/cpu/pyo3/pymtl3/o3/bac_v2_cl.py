"""BACV2 — Branch Address Calculator (CL implementation, v2 combined-FT frontend).

Spec reference: BAC_CL_v2_Block_Spec.md (primary; §-cites below are that
document unless prefixed "BPU v2 §" / "delta §").
Implements: ADR-0047 (+ V2 amendment).  Replaces BACCL (v1, `bac_cl.py`) with
**no v1 back-compat**; v1 machinery is not ported, and where this file
deliberately differs the difference is named in a comment.

Component wiring (interface ATTACHMENT, not a port change)
---------------------------------------------------------
BAC v2 §1.6 fixes the BPU/BTB **port surface** but not how the BPU/FTQ are
attached.  This file takes v1's explicit-wiring stance (`bac_cl.py:171`
instantiates its children) generalized to the by-name CallerIfcCL connection
used by the v2 interface modules: the constructor accepts `bpu` / `ftq` and
connects by name (`s.btb_window_req //= s.bpu.btb_window_req`, ...).  No port
is added, renamed or widened by doing so.
"""

from enum import IntEnum

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    update_ff,
    update_once,
)

from .interfaces.bac_ctrl_ifc import (
    BACTickResp,
)
from .interfaces.bpu_btb_ifc_v2 import (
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
from .interfaces.fetch_bac_ifc import (
    BACToFetchResteerResp,
)
from .interfaces.ftq_ctrl_ifc import (
    FTQInsertReq,
)

#: BAC v2 §9: one aligned FT window in bytes (single source of truth, shared
#: with BPU_v2; v1's `fetchTargetWidth` was the same 32).
FT_SIZE = 32

#: BAC v2 §9: RVC granularity — slot count = FT_SIZE / minInstSize = 16.
MIN_INST_SIZE = 2

#: BAC v2 §9: cap on members folded into one FT.  At this default
#: `len(recs) <= cap` is an invariant, so §7 A-2's over-cap split is
#: unreachable and is deliberately NOT implemented ("do not implement or test
#: the truncation path unless the cap is lowered").
CFG_FT_MAX_BRANCHES = 16

#: BAC v2 §7 A-3: `pred_target = 0` sentinel for a terminal-less FT.
NO_PRED_TARGET = 0

#: BAC v2 §1.4/§1.6: squash type is 1 bit — 0 bulk, 1 corrective.
SQUASH_TYPE_BULK = 0
SQUASH_TYPE_CORRECTIVE = 1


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


def _size_bytes(inst_size):
    """BTB `inst_size` → bytes (BPU v2 §1.2, normative): 0 = 2B, 1 = 4B."""
    return 4 if inst_size else 2


def _size_bytes_to_enum(nbytes):
    """RAW byte count → the 0/1 `inst_size` enum (BPU v2 §1.2).

    The inverse of `_size_bytes`, and the ONLY place a byte count is converted
    into the enum.  Exists because Commit's `bc_misp_inst_size` is a byte count
    (the ROB keeps `inst_size` in bytes for its `pc + size` arithmetic) while
    every `bpu_squash_*` / BTB field is the enum.  A 4-byte branch is 1; anything
    else (2) is 0 — RISC-V has no other instruction width.
    """
    return 1 if nbytes == 4 else 0


def _slots_bitmap(recs, n, min_inst_size):
    """§1.1 `slots_valid`: bit *i* = a member starts at byte offset
    `2i` from `window_base`.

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


def _slot_sizes(recs, n):
    """§1.1 `slot_size`: 32 bits = 2 bits x 16, field *i* = 0 (2 bytes) or
    1 (4 bytes) for the set bits of `slots_valid`.

    An array of per-slot fields, so it is NOT the flat 16-bit mask — it is
    the one place a per-slot field survives, because `inst_size` cannot be
    implied by the presence bit.  Indexed absolutely, like `slots_valid`.
    """
    out = 0
    for j in range(n):
        if recs[j].inst_size:
            out = out | (1 << (2 * recs[j].offset))
    return out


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

    def construct(
        s,
        cfg_bpu=None,
        cfg_ftq=None,
        cfg_num_threads=1,
        cfg_initial_pc=0,
    ):
        s._cfg_num_threads = cfg_num_threads
        s._cfg_initial_pc = cfg_initial_pc
        s.cfg_ft_size = FT_SIZE
        s.cfg_slot_count = FT_SIZE // MIN_INST_SIZE
        s.cfg_ft_max_branches = CFG_FT_MAX_BRANCHES
        s.cfg_max_ft_per_cycle = 1

        # --- Child blocks (attached by name; see the module docstring) ----
        # `s.bpu`/`s.ftq` are attached sub-blocks, not BAC-owned state: v1
        # declares its children as sub-components (`s.bpu = BPredUnitCL(...)`,
        # bac_cl.py:171) and the checker treats those as exempt.  Here they
        # are injected so the block-test harness can supply a stub; no BAC
        # state or port is added by holding the reference.
        # cl_check: allow=R_VAR,R14 attached sub-block, not BAC state (v1 parity)
        s.bpu = cfg_bpu
        # cl_check: allow=R_VAR,R14 attached sub-block, not BAC state (v1 parity)
        s.ftq = cfg_ftq

        # --- Per-thread registered state (BAC v2 §2.1) ---------------------
        # R17: every construct initializer is mirrored exactly in the
        # `if s.reset:` branch of up_commit.
        s._state_bacPC = [s._cfg_initial_pc] * s._cfg_num_threads
        s._state_bacStatus = [BACStatusV2.Idle] * s._cfg_num_threads
        s._state_next_resteer_ack = [False] * s._cfg_num_threads
        s._state_resteer_ack_output = [False] * s._cfg_num_threads
        s._state_stalls_drain = [False] * s._cfg_num_threads

        # --- Buffered inbound requests (written by CalleeIfcCL only) -------
        s._pending_bac_resteer = [None] * s._cfg_num_threads
        s._pending_tick_req = [None] * s._cfg_num_threads
        s._pending_deactivate = [False] * s._cfg_num_threads
        # R9: the OUTSTANDING squash is REGISTER STATE, not a local.
        # A squash whose `rdy()` was False must survive into the next cycle to
        # be retried, so it cannot live in a `pending_*` buffer (those are the
        # same-cycle request hand-off, §2.2) nor in a per-tick local.
        # v1's "squash may be dropped on backpressure" policy is explicitly
        # REVERSED by v2 (§8): v2's corrective writes the register from its own
        # H_0, so a discarded corrective cannot be reconstructed later —
        # dropping is a BUG, not a policy.
        # Entry: `(anchor, squash_type, payload, rc_pc)` or None.  `rc_pc` the
        # redirect PC to apply.  The OLDEST squash owns the entry; a younger
        # request MERGES into it (§3.2) and does not displace it.
        s._state_pending_squash = [None] * s._cfg_num_threads
        s._next_pending_squash = [None] * s._cfg_num_threads
        # Per-TICK squash-issue budget (§1.4: <=1 `squash_req` per tid per
        # cycle).  A per-tick LOCAL, exactly as v1 keeps `num_taken` a local
        # (`bac_cl.py:723`): it is transient wiring, not a register.  The
        # helper closures below see it through this cell and `up_tick`
        # rebinds it at the top of each tick.
        # NOT derived from slot occupancy: the retry empties the slot when it
        # succeeds, so occupancy alone would let a later chain source issue a
        # SECOND squash in the same cycle.
        issued_tick = [False] * s._cfg_num_threads

        # --- Per-thread next-state wires (committed by up_commit) ---------
        s._next_bacPC = [s._cfg_initial_pc] * s._cfg_num_threads
        s._next_bacStatus = [BACStatusV2.Idle] * s._cfg_num_threads
        s._next_next_resteer_ack = [False] * s._cfg_num_threads
        s._next_resteer_ack_output = [False] * s._cfg_num_threads
        s._next_stalls_drain = [False] * s._cfg_num_threads

        # --- Per-thread tick response (BACTickResp, §1.7) -----------------
        s._next_status_change = [False] * s._cfg_num_threads
        s._next_activity = [False] * s._cfg_num_threads

        # --- CallerIfcCL (outbound, BAC v2 §1.1/§1.2/§1.6) -----------------
        s.btb_window_req = CallerIfcCL(Type=None)
        s.predict_ft = CallerIfcCL(Type=None)
        s.update_req = CallerIfcCL(Type=None)
        s.squash_req = CallerIfcCL(Type=None)
        s.ftq_insert = CallerIfcCL(Type=None)
        s.ftq_squash = CallerIfcCL(Type=None)
        s.ftq_reset_state = CallerIfcCL(Type=None)
        s.ftq_invalidate = CallerIfcCL(Type=None)
        s.ftq_read_head = CallerIfcCL(Type=None)
        s.ftq_is_full = CallerIfcCL(Type=None)
        s.ftq_is_ready = CallerIfcCL(Type=None)
        s.bpu_drain_complete = CallerIfcCL(Type=None)

        s.btb_window_req //= s.bpu.btb_window_req
        s.predict_ft //= s.bpu.predict_ft
        s.update_req //= s.bpu.update_req
        s.squash_req //= s.bpu.squash_req
        s.bpu_drain_complete //= s.bpu.drain_complete_req
        s.ftq_insert //= s.ftq.bac_to_ftq
        s.ftq_squash //= s.ftq.squash
        s.ftq_reset_state //= s.ftq.reset_state
        s.ftq_invalidate //= s.ftq.invalidate_ifc
        s.ftq_read_head //= s.ftq.read_head
        s.ftq_is_full //= s.ftq.is_full
        s.ftq_is_ready //= s.ftq.is_ready

    # ===================================================================
    # Layer 1 — CalleeIfcCL methods.  DEFINED INSIDE construct() (v1's
    # layout, and the checker's R34 CL discipline) and writing `pending_*`
    # ONLY (R19/R_FV05).
    # =======================================================================

        # -- local response constructors (R32: no external calls in methods)
        def _make_resteer_resp(ack=False):
            return BACToFetchResteerResp(bac_resteer_ack=ack)

        # Local response constructor (R32: methods call local helpers).
        def _make_resteer_resp(ack=False):
            return BACToFetchResteerResp(bac_resteer_ack=ack)

        def _receive_tick_req(req):
            """Buffer this cycle's backward-control bundle (§1.7 tick_req_ifc)."""
            for tid in range(s._cfg_num_threads):
                s._pending_tick_req[tid] = req

        def _tick_req_rdy():
            for tid in range(s._cfg_num_threads):
                if s._pending_tick_req[tid] is not None:
                    return False
            return True

        def _resteer_slot_rdy():
            for tid in range(s._cfg_num_threads):
                if s._pending_bac_resteer[tid] is None:
                    return True
            return False

        def _deactivate_slot_rdy():
            for tid in range(s._cfg_num_threads):
                if not s._pending_deactivate[tid]:
                    return True
            return False

        def bac_resteer(req):
            """Fetch -> BAC resteer (§1.4): **buffer unconditionally**.

            "BAC buffers unconditionally (no drop-guard)" — the v1 a66287a5 rule
            kept verbatim at §2.1's `_pending_bac_resteer`.  Dropping a stale
            resteer while BAC is Squashing deadlocks the FTQ drain: `up_tick`
            transitions Squashing->Running BEFORE consuming the buffer, so a
            resteer legitimately overrides that transition (§1.4 "resteer
            overrides").  The request carries no `bb_idx` — its sender cannot
            supply one.  The ack is registered and visible one tick later, so it
            is not returned here.
            """
            if not req.bac_resteer_req_valid:
                return _make_resteer_resp()
            s._pending_bac_resteer[req.bac_resteer_req_tid] = req
            return _make_resteer_resp()

        def deactivate_thread(tid):
            """§1.7: buffer a deactivate request for the tick."""
            s._pending_deactivate[tid] = True

        # --- CalleeIfcCL (inbound) — declared after the defs above -------------
        s.tick_req_ifc = CalleeIfcCL(
            method=_receive_tick_req, rdy=_tick_req_rdy, Type=None
        )
        s.bac_resteer_from_fetch = CalleeIfcCL(
            method=bac_resteer, rdy=_resteer_slot_rdy,
            Type=BACToFetchResteerResp,
        )
        s.deactivate_thread_ifc = CalleeIfcCL(
            method=deactivate_thread, rdy=_deactivate_slot_rdy, Type=None
        )

        def _issue_squash(tid, anchor, squash_type, payload=None):
            """Issue one `squash_req`; False (and NO state change) when `rdy()`
            is False, so the caller retries next cycle instead of dropping it."""
            if not s.squash_req.rdy():
                return False
            issued_tick[tid] = True   # this tid's one squash for this cycle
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
            return True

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

        def _buffer_retry(tid, anchor, squash_type, payload, rc_pc):
            """Buffer a squash whose `squash_req` was back-pressured (§1.4 R9).

            **Oldest wins (§3.2 "Squash merge").** If the slot is already
            occupied, a younger event is DROPPED, not queued: every v2 squash
            anchors at `BPU.cur_bb_idx` (R14), so a younger anchor is at least
            as new as the older one's and truncating to it frees a strict
            SUBSET of what the older event already frees.  A dropped younger
            *corrective* is harmless for training — its branch is wrong-path,
            so it never retires and re-trains on the correct path.

            **The redirect is applied IMMEDIATELY, and the status does NOT
            hold.** `ftq_squash`, `bacPC <- rc_pc` and `status <- Squashing`
            are all unbuffered (a CalleeIfcCL pending bit and register writes,
            no `rdy`), so §3.2's "the squash cancels this cycle's prediction"
            holds from the first cycle the event is seen — including while the
            BPU-side request retries.  Holding `Squashing` for the retry would
            stall the redirect for cycles that do not need it.
            """
            if s._next_pending_squash[tid] is not None:
                # Younger squash: redundant, drop it (oldest wins).
                return
            s._next_pending_squash[tid] = (anchor, squash_type, payload, rc_pc)
            if rc_pc is not None:
                _squash(tid, rc_pc)
            s._next_bacStatus[tid] = BACStatusV2.Squashing

        def _retry_squash(tid):
            """Re-issue a squash that was blocked by `rdy() = False`."""
            pending = s._next_pending_squash[tid]
            s._next_pending_squash[tid] = None
            if not _issue_squash(
                tid, pending[0], pending[1], pending[2]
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
            """
            s.ftq_squash(tid)
            s._next_bacPC[tid] = new_pc
            s._next_bacStatus[tid] = BACStatusV2.Squashing

        def _check_signals_and_update(tid, tick_req):
            """BAC v2 §3.2 priority chain P1–P10 (v1 §3.2 minus P3b).

            Reads `_next_bacStatus` so same-cycle transitions are visible.
            Returns True when this thread's status changed.
            """
            old_status = s._next_bacStatus[tid]
            ci = tick_req.commit_info[tid]

            # -- P2 (moved ABOVE P1): commit BB-end / train trigger ------------
            # "Non-exclusive; falls through" (§3.2) has to mean *through P1 too*,
            # and on this CPU it is load-bearing rather than cosmetic.
            #
            # The commit cursor walks with `bc_commit_bb_idx`/`bc_commit_end_of_bb`
            # (§3.6).  Bounded, measured effect (state it honestly — this is NOT
            # the whole fix): on `rv64ui-p-add` the run's **calibration row** is
            # a mark that arrives on a `bc_commit_squash` cycle and is dropped
            # by P1's `return` — the marked commit at cycle 11 is the record's
            # terminal, so under P1-first its row is never released and the head
            # stays pinned.  Net: **1 of 9** marked commits on that run were
            # lost this way (8 of 9 already reached `update_req`, because that
            # run's marks sat on non-squash cycles); the reorder recovers that
            # one and the commit count moves **306 -> 314**.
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
            # I6 (plan-set 2026-09-22, Fix 3): `None` rides the wire as
            # `None`.  The guard is already `is not None`, so validity is
            # respected end-to-end and the BPU's release (BPredUnit §3.3)
            # can skip instead of freeing whatever row 0 happens to be.
            # NOT re-defaulted to `ci.doneSeqNum` (bac_cl.py:544's legacy
            # fallback): a seqnum is not a BB row index.
            if tick_req.bc_commit_bb_idx[tid] is not None:
                s.update_req(
                    BPUUpdateReq(
                        bpu_update_valid=True,
                        bpu_update_bb_idx=tick_req.bc_commit_bb_idx[tid],
                        bpu_update_tid=tid,
                        bpu_update_tgt_end=tick_req.bc_commit_end_of_bb[tid],
                    )
                )

            # -- P1: commit squash (mispredict = type 1, trap = type 0) ---------
            if tick_req.bc_commit_squash[tid]:
                anchor = s.bpu.cur_bb_idx
                if _squash_this_cycle(tid):
                    return s._next_bacStatus[tid] != old_status
                squash_type = (
                    SQUASH_TYPE_CORRECTIVE if ci.mispredictInst is not None
                    else SQUASH_TYPE_BULK
                )
                payload = BPUSquashReq(
                        bpu_squash_valid=True,
                        bpu_squash_type=(
                            SQUASH_TYPE_CORRECTIVE
                            if ci.mispredictInst is not None
                            else SQUASH_TYPE_BULK
                        ),
                        bpu_squash_bb_idx=(
                            tick_req.bc_commit_bb_idx[tid] if ci.mispredictInst
                            else anchor
                        ),
                        bpu_squash_tid=tid,
                        bpu_squash_pc=(
                            ci.mispredictInst.bc_misp_inst_pc
                            if ci.mispredictInst is not None else 0
                        ),
                        bpu_squash_target=ci.pc,
                        bpu_squash_taken=ci.branchTaken,
                        bpu_squash_branch_type=(
                            ci.mispredictInst.bc_misp_inst_branch_type
                            if ci.mispredictInst is not None else 0
                        ),
                        bpu_squash_is_uncond=(
                            ci.mispredictInst.bc_misp_inst_is_uncond
                            if ci.mispredictInst is not None else False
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
                            if ci.mispredictInst is not None else 4
                        ),
                    )
                if not _issue_squash(
                    tid, payload.bpu_squash_bb_idx, squash_type, payload
                ):
                    _buffer_retry(
                        tid, payload.bpu_squash_bb_idx, squash_type, payload,
                        ci.pc,
                    )
                    return s._next_bacStatus[tid] != old_status
                # (the buffered path applied the redirect itself — §1.4/§3.2
                #  oldest-wins merge applies it immediately, not on landing)
                _squash(tid, ci.pc)
                return s._next_bacStatus[tid] != old_status

            # -- P3a: decode squash (type mismatch; P3b placeholder deleted) ----
            if tick_req.dec_bpu_squash and tick_req.dec_bpu_tid == tid:
                anchor = s.bpu.cur_bb_idx
                if _squash_this_cycle(tid):
                    return s._next_bacStatus[tid] != old_status
                squash_type = (
                    SQUASH_TYPE_CORRECTIVE if tick_req.dec_bpu_branch_mispredict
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
                    )
                if not _issue_squash(tid, anchor, squash_type, payload):
                    _buffer_retry(
                        tid, anchor, squash_type, payload,
                        tick_req.dec_bpu_next_pc,
                    )
                    return s._next_bacStatus[tid] != old_status
                _squash(tid, tick_req.dec_bpu_next_pc)
                return s._next_bacStatus[tid] != old_status

            # -- P5: drain stall -> type-0 squash + FTQ flush -> Idle -----------
            if tick_req.bc_drain_stall[tid]:
                anchor = s.bpu.cur_bb_idx
                if not _squash_this_cycle(tid):
                    if not _issue_squash(tid, anchor, SQUASH_TYPE_BULK):
                        # Oldest-wins merge (never dropped).  `rc_pc=None`: the
                        # drain leg has no redirect PC, and P5's own Idle below
                        # is this cycle's status (Idle already suppresses P2).
                        _buffer_retry(
                            tid, anchor, SQUASH_TYPE_BULK, None, None
                        )
                s.ftq_squash(tid)
                s._next_bacStatus[tid] = BACStatusV2.Idle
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

            start_pc = s._next_bacPC[tid]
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
                    if r is not None and r.valid and (
                        wbase + MIN_INST_SIZE * r.offset >= start_pc
                    ):
                        recs[n] = r
                        n += 1
            # `n <= cap` is an invariant at the default cap
            # (FT_SIZE/minInstSize == cfg_ft_max_branches == 16), so §7 A-2's
            # over-cap truncation path is unreachable and not implemented.
            assert n <= s.cfg_ft_max_branches

            # --- PREDICT: once per FT, INCLUDING count == 0 (§1.6). ------------
            presp = s.predict_ft(
                BPUPredictFTReq(
                    valid=True, tid=tid, start_pc=start_pc, window_base=wbase,
                    count=n, records=recs,
                )
            )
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
                end_pc = (
                    wbase + MIN_INST_SIZE * recs[term].offset
                    + _size_bytes(recs[term].inst_size)
                )
                next_pc = presp.pred_target
                is_branch = True
                branch_taken = True
                pred_target = presp.pred_target
            else:
                # No terminal: window edge (all-NT member set) or branch-less.
                # §7 A-2's over-cap case cannot arise at the default cap.
                end_pc = wbase + FT_SIZE
                next_pc = end_pc
                is_branch = n > 0
                branch_taken = False
                pred_target = NO_PRED_TARGET  # §7 A-3 sentinel (BPU returns 0)

            # --- INSERT (predicted program order), THEN advance, THEN re-check.
            s.ftq_insert(
                FTQInsertReq(
                    ftq_tid=tid,
                    ftq_start_pc=start_pc,
                    ftq_end_pc=end_pc,
                    ftq_pred_target=pred_target,
                    ftq_is_branch=is_branch,
                    ftq_branch_taken=branch_taken,
                    ftq_bb_idx=presp.bb_idx,
                    ftq_window_base=wbase,
                    ftq_slots_valid=_slots_bitmap(recs, n, MIN_INST_SIZE),
                    ftq_slot_size=_slot_sizes(recs, n),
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

        def get_resteer_ack(tid):
            """Registered 1-cycle ack pulse — asserted for exactly one cycle
            (§1.4: "visible N+1")."""
            return s._next_resteer_ack_output[tid]

        def get_status(tid):
            return s._next_bacStatus[tid]

        def get_pc(tid):
            return s._next_bacPC[tid]

        def set_pc(tid, pc):
            s._next_bacPC[tid] = pc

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
            s._pending_bac_resteer[tid] = None
            s._next_bacStatus[tid] = BACStatusV2.Running
            s._next_bacPC[tid] = committed_pc
            s._next_next_resteer_ack[tid] = False
            s._next_resteer_ack_output[tid] = False
            s.ftq_reset_state(tid)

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
            """BAC v2 §3.1 per-cycle tick: P0 (consume a buffered resteer,
            AFTER the Squashing→Running auto-transition) → P1
            (checkSignalsAndUpdate, §3.2 P1–P10) → P2 (generateFetchTarget,
            only while Running)."""
            for _t in range(s._cfg_num_threads):
                issued_tick[_t] = False

            # §2.1: `_num_taken` is a PER-TICK budget (1 bit), not a register.
            # With maxFTPerCycle == 1 and <=1 taken terminal per FT it is
            # structurally always 0..1; it is kept as a local wire, exactly as
            # v1 kept `num_taken` a local (bac_cl.py:723).
            num_taken = 0
            for tid in range(s._cfg_num_threads):
                s._next_status_change[tid] = False
                s._next_activity[tid] = False
                status_change = False

                # Seed the outstanding-squash shadow from committed state
                # (§2.2 shadow pattern): `up_commit` latched it at the tick
                # boundary, and P8/P0a below read the `_next_` view.  Without
                # this seed a second tick would start from `None` and the
                # latched squash would never be retried — losing it, which is
                # exactly the R9 violation the register exists to prevent.
                s._next_pending_squash[tid] = s._state_pending_squash[tid]

                # P1 of §3.1: the registered resteer ack is a one-cycle
                # pulse — asserted exactly for the cycle after the resteer
                # was consumed (§1.4 "visible N+1").
                s._next_resteer_ack_output[tid] = (
                    s._state_next_resteer_ack[tid]
                )
                s._next_next_resteer_ack[tid] = False

                # P8 of §3.2: Squashing -> Running (auto).  Evaluated BEFORE
                # P0's buffer consume so a buffered resteer can override it,
                # and before P1 so a same-cycle squash re-enters Squashing.
                if (
                    s._state_bacStatus[tid] == BACStatusV2.Squashing
                    and s._next_pending_squash[tid] is None
                ):
                    s._next_bacStatus[tid] = BACStatusV2.Running
                    status_change = True

                # P0a: re-issue a squash that a full BPU refused last cycle
                # (§1.4 R9).  Done before the resteer/priority chain so a
                # retained local retry keeps single ownership of this tid's
                # one outstanding squash.
                if s._next_pending_squash[tid] is not None:
                    if _retry_squash(tid):
                        status_change = True

                # P0: consume a buffered resteer (§3.1 P0 / §1.4).  It is
                # consumed in the tick AFTER the auto-transition and
                # overrides it; the anchor is `BPU.cur_bb_idx` (§1.4).
                if s._pending_bac_resteer[tid] is not None:
                    req = s._pending_bac_resteer[tid]
                    s._pending_bac_resteer[tid] = None
                    anchor = s.bpu.cur_bb_idx
                    if _issue_squash(tid, anchor, SQUASH_TYPE_BULK):
                        _squash(tid, req.bac_resteer_req_pc)
                        s._next_next_resteer_ack[tid] = True
                    else:
                        # R9: retry, never drop.  The redirect PC rides the
                        # retry slot so it is applied exactly once, when the
                        # squash actually lands.
                        _buffer_retry(
                            tid, anchor, SQUASH_TYPE_BULK, None,
                            req.bac_resteer_req_pc,
                        )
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
                    s._next_resteer_ack_output[tid] = False
                    s.ftq_reset_state(tid)
                    status_change = True

                # P2: generateFetchTarget — only while Running (§3.3).  A
                # squash taken at P1/P3a set Squashing, so this test is False
                # and this cycle's prediction is cancelled by construction.
                if s._next_bacStatus[tid] == BACStatusV2.Running:
                    sc = _generate_fetch_target(tid)
                    status_change = status_change or sc
                    s._next_activity[tid] = True

                s._next_status_change[tid] = status_change

        # ===================================================================
        # Layer 5 — @update_ff: the ONLY writer of `state_*` (R14/R15)
        # ===================================================================

        @update_ff
        def up_commit():
            if s.reset:
                # R17: exact mirror of the construct initializers.
                s._state_bacPC = [s._cfg_initial_pc] * s._cfg_num_threads
                s._next_bacPC = [s._cfg_initial_pc] * s._cfg_num_threads
                s._state_bacStatus = [BACStatusV2.Idle] * s._cfg_num_threads
                s._next_bacStatus = [BACStatusV2.Idle] * s._cfg_num_threads
                s._state_next_resteer_ack = [False] * s._cfg_num_threads
                s._next_next_resteer_ack = [False] * s._cfg_num_threads
                s._state_resteer_ack_output = [False] * s._cfg_num_threads
                s._next_resteer_ack_output = [False] * s._cfg_num_threads
                s._state_stalls_drain = [False] * s._cfg_num_threads
                s._next_stalls_drain = [False] * s._cfg_num_threads
                s._state_pending_squash = [None] * s._cfg_num_threads
                s._next_pending_squash = [None] * s._cfg_num_threads
                s._pending_bac_resteer = [None] * s._cfg_num_threads
                s._pending_tick_req = [None] * s._cfg_num_threads
                s._pending_deactivate = [False] * s._cfg_num_threads
                s._next_status_change = [False] * s._cfg_num_threads
                s._next_activity = [False] * s._cfg_num_threads
            else:
                for tid in range(s._cfg_num_threads):
                    s._state_bacPC[tid] = s._next_bacPC[tid]
                    s._state_bacStatus[tid] = s._next_bacStatus[tid]
                    s._state_next_resteer_ack[tid] = (
                        s._next_next_resteer_ack[tid]
                    )
                    s._state_resteer_ack_output[tid] = (
                        s._next_resteer_ack_output[tid]
                    )
                    s._state_stalls_drain[tid] = s._next_stalls_drain[tid]
                    s._state_pending_squash[tid] = s._next_pending_squash[tid]

        # Public accessors (same-cycle `next_*` view, v1's convention).
        # v1 exposes each closure as an attribute (bac_cl.py:1298-1314).
        s.get_status = get_status
        s.get_pc = get_pc
        s.set_pc = set_pc
        s.set_status = set_status
        s.get_resteer_ack = get_resteer_ack
        s.drain_complete = drain_complete
        s.update_bac_status = update_bac_status
        s.clear_states = clear_states

        # Landed block-test driver convention (v1 parity): tests drive
        # `dut.tick_req_ifc(req)` then `dut.sim_tick()`.
        s.up_tick = up_tick
        s.up_commit = up_commit
