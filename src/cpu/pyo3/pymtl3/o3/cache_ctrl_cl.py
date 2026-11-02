"""CacheCtrlCL — centralized release/cbo coordinator.

Spec: docs/block_spec_cl/CacheCtrl_Block_Spec.md — §0 (invariants I1–I6)
and §1 (the complete 8-port census + reserved icache target) are normative.
The CacheCtrl-facing dataclasses (`CacheCtrlCmd`/`CacheCtrlAck`/`EvictNotify`
in `o3/interfaces/cache_ctrl_ifc.py`) are the frozen contract shared with
L1DCache_Block_Spec.md §1.13–1.15 and PL2_Block_Spec.md §1.8–1.9.

Purpose
-------
CacheCtrl sits between the cache blocks (L1D, PL2) and the release/cbo
consumers (LSQ v2, and the cbo trigger source).  Two independent paths:

  release path — every line departure L1D reports on `evict_notify` is
    forwarded on `release` in accept order (registered, 1/cycle, rdy
    backpressure, FIFO queue).  v1 ruling: the LSQ has NO correct consumer
    yet (v1 `snoop_inv` is the wrong signal — ADR 0016/0021 violation +
    ReExec semantics; RAR `released` marking is LSQv2-only), so this round
    the TESTBENCH sinks `release`; the block still behaves exactly as the
    producer (spec §1.2).

  cmd path — one `cache_ctrl_cmd` at a time is fanned out verbatim (same
    `op`/`line_addr`/`tag`) to both targets (`cache_ctrl_cmd_l1d`,
    `cache_ctrl_cmd_pl2`; the icache target is reserved, spec §1.9) and
    completes with ONE aggregated `cache_ctrl_ack{tag}` after BOTH targets
    have acked with the echoed tag.

Port contract (§1; rdy conditions in brackets):
  CalleeIfcCL (Layer 1 buffers, one writer each):
    evict_notify        (EvictNotify)   [pending_evict slot free + queue room]
    cache_ctrl_cmd      (CacheCtrlCmd)  [pending_ctrl_cmd slot free]
    cache_ctrl_ack_l1d  (CacheCtrlAck)  [pending_ack_l1d slot free]
    cache_ctrl_ack_pl2  (CacheCtrlAck)  [pending_ack_pl2 slot free]
  CallerIfcCL (issued from @update_once only, each rdy()-guarded):
    release                (EvictNotify)  — FIFO drain of the release queue
    cache_ctrl_cmd_l1d     (CacheCtrlCmd)  — fan-out target L1D
    cache_ctrl_cmd_pl2     (CacheCtrlCmd)  — fan-out target PL2
    cache_ctrl_ack         (CacheCtrlAck)  — aggregate completion

Invariants (spec §0.2): I1 release FIFO — exactly once, in accept order,
<= 1 per cycle; I2 one in-flight command — at most one command dispatched
to the targets at a time (one more may buffer at the intake); I3 fan-out
identity — both targets receive byte-identical commands; I4 aggregate ack —
exactly one `cache_ctrl_ack{tag}` per command, only after BOTH target acks,
tag echoing the command; I5 op domain — op in {INVAL=1, CLEAN=2, FLUSH=3}
and 64B-aligned `line_addr`, asserted at intake; I6 reset drops all
buffered/in-flight work (no stale release/ack after reset).

CL layering (5-layer pattern, spec §4.1/§4.3):
  Layer 1   callee methods buffer into pending_* only (R19/R20).
  Layer 2-4 @update_once: up_once_cmd (per-target dispatch + aggregate-ack
            issue) -> up_once_drain (release-queue drain).
  Layer 5   @update_ff up_ff_commit is the SOLE state mutator: it commits
            the release queue (pops, then the buffered notify), loads the
            command record from the intake slot, folds the registered ack
            flags, and performs the synchronous reset (§6.3).  No interface
            call is ever made from @update_ff.
  The ack intake is REGISTERED (recv -> @update_ff flag, aggregate at the
  next cycle) on purpose: a same-cycle M(recv) < U(up_once_cmd) constraint
  would close a scheduling loop through the target's ack producer (the
  target's M(cmd) < U(target) chain) in the TB wiring — spec §4.3.

Bounded-staging scans (cl_check note, pl2_cache_cl.py convention): every
scan here is a bounded `for i in range(N)` over a fixed-size staging array
with an occupancy guard — bounded parallel scans over bounded per-tick
staging by construction.  Inline waiver comments (allow=R23/R24 style)
would refer back to this note; the constant-bound guard form above needs
none.
"""

from dataclasses import dataclass
from typing import Optional

from pymtl3 import *

from .interfaces.cache_ctrl_ifc import (
    CacheCtrlAck,
    CacheCtrlCmd,
    EvictNotify,
)
from .interfaces.lsq_dcache_ifc import CboType
from .params import O3Params as P


# ---------------------------------------------------------------------------
# Internal data structures (spec §2, R28)
# ---------------------------------------------------------------------------


@dataclass
class _ReleaseEntry:
    """Release-queue entry (§2.1) — one departed line per entry."""

    line_addr: int = 0  # 64 B-aligned byte address of the departed line


@dataclass
class _CmdRecord:
    """In-flight command record (§2.2) — one command at a time (I2).

    `sent_*` latch the per-target dispatch; `acked_*` latch the registered
    per-target acks.  Mutated only by up_ff_commit (Layer 5).
    """

    valid: bool = False
    op: int = 0  # 1=INVAL, 2=CLEAN, 3=FLUSH
    line_addr: int = 0
    tag: int = 0  # echoed on the aggregated cache_ctrl_ack (I4)
    sent_l1d: bool = False
    sent_pl2: bool = False
    acked_l1d: bool = False
    acked_pl2: bool = False


@dataclass
class _CmdStaging:
    """Per-tick command staging written by up_once_cmd (R14b)."""

    sent_l1d: bool = False
    sent_pl2: bool = False
    clear: bool = False


class CacheCtrlCL(Component):
    """Centralized release/cbo coordinator (spec CacheCtrl_Block_Spec)."""

    def construct(
        s,
        cfg_release_q_depth=8,
        cfg_cache_line_width=P.CacheBlkSize,
        cfg_addr_width=P.AddrWidth,
    ):
        # ------------------------------------------------------------------
        # Derived parameters (§2, §7)
        # ------------------------------------------------------------------
        s._cfg_release_q_depth = cfg_release_q_depth
        s._cfg_cache_line_width = cfg_cache_line_width
        s._cfg_addr_width = cfg_addr_width

        # ------------------------------------------------------------------
        # Construct-time validation (§7.1)
        # ------------------------------------------------------------------
        if cfg_release_q_depth < 2 or (cfg_release_q_depth & (
            cfg_release_q_depth - 1
        )) != 0:
            raise ValueError(
                "CacheCtrlCL: ReleaseQueueDepth must be a power of two >= 2 "
                "(§7.1)"
            )

        # ------------------------------------------------------------------
        # Const factory functions for initializers (checker-compliant)
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _make_release_q():
            result = [None] * s._cfg_release_q_depth
            for i in range(s._cfg_release_q_depth):
                result[i] = _ReleaseEntry()
            return result

        # cl_check: const_func
        def _make_cmd_record():
            return _CmdRecord()

        # cl_check: const_func
        def _make_cmd_staging():
            return _CmdStaging()

        # cl_check: const_func
        def _make_ctrl_cmd(op=1, line_addr=0, tag=0):
            # Construct-local CacheCtrlCmd factory (R32: no external ctor).
            return CacheCtrlCmd(op=op, line_addr=line_addr, tag=tag)

        # cl_check: const_func
        def _make_ctrl_ack(tag=0):
            # Construct-local CacheCtrlAck factory (R32: no external ctor).
            return CacheCtrlAck(tag=tag)

        # cl_check: const_func
        def _make_evict_notify(line_addr=0):
            # Construct-local EvictNotify factory (R32: no external ctor).
            return EvictNotify(line_addr=line_addr)

        # ------------------------------------------------------------------
        # State (§2) — mutated only in up_ff_commit (Layer 5)
        # ------------------------------------------------------------------
        s.state_release_data = _make_release_q()
        s.state_release_head = 0
        s.state_release_count = 0
        s.state_cmd = _make_cmd_record()

        # ------------------------------------------------------------------
        # Layer-1 pending buffers (§2) — written by recv only
        # ------------------------------------------------------------------
        s.pending_evict = None
        s.pending_ctrl_cmd = None
        s.pending_ack_l1d = None
        s.pending_ack_pl2 = None

        # ------------------------------------------------------------------
        # Next-state staging (§2) — each var written by exactly ONE
        # @update_once block (R14b/R_VAR) and only READ by @update_ff
        # ------------------------------------------------------------------
        s.next_release_pop_count = 0
        s.next_cmd_st = _make_cmd_staging()

        # ==================================================================
        # Layer 1: CalleeIfcCL methods (buffer-only; R19/R20)
        # ==================================================================

        def _evict_notify_recv(msg: EvictNotify):
            assert msg.line_addr & (s._cfg_cache_line_width - 1) == 0  # §1.1
            s.pending_evict = msg

        def _evict_notify_rdy():
            # Queue room at the next commit edge (the enqueue happens in
            # @update_ff after the staged pop) — §3.5.
            return (
                s.pending_evict is None
                and s.state_release_count < s._cfg_release_q_depth
            )

        def _ctrl_cmd_recv(msg: CacheCtrlCmd):
            assert msg.op in (
                CboType.INVAL.value,
                CboType.CLEAN.value,
                CboType.FLUSH.value,
            )  # I5: NONE/ZERO invalid (§1.3)
            assert msg.line_addr & (s._cfg_cache_line_width - 1) == 0  # I5
            s.pending_ctrl_cmd = msg

        def _ctrl_cmd_rdy():
            return s.pending_ctrl_cmd is None

        def _ack_l1d_recv(msg: CacheCtrlAck):
            s.pending_ack_l1d = msg

        def _ack_l1d_rdy():
            return s.pending_ack_l1d is None

        def _ack_pl2_recv(msg: CacheCtrlAck):
            s.pending_ack_pl2 = msg

        def _ack_pl2_rdy():
            return s.pending_ack_pl2 is None

        s.evict_notify = CalleeIfcCL(
            method=_evict_notify_recv,
            rdy=_evict_notify_rdy,
            Type=EvictNotify,
        )
        s.cache_ctrl_cmd = CalleeIfcCL(
            method=_ctrl_cmd_recv,
            rdy=_ctrl_cmd_rdy,
            Type=CacheCtrlCmd,
        )
        s.cache_ctrl_ack_l1d = CalleeIfcCL(
            method=_ack_l1d_recv,
            rdy=_ack_l1d_rdy,
            Type=CacheCtrlAck,
        )
        s.cache_ctrl_ack_pl2 = CalleeIfcCL(
            method=_ack_pl2_recv,
            rdy=_ack_pl2_rdy,
            Type=CacheCtrlAck,
        )

        # CallerIfcCL (issued from @update_once only)
        s.release = CallerIfcCL(Type=EvictNotify)
        s.cache_ctrl_cmd_l1d = CallerIfcCL(Type=CacheCtrlCmd)
        s.cache_ctrl_cmd_pl2 = CallerIfcCL(Type=CacheCtrlCmd)
        s.cache_ctrl_ack = CallerIfcCL(Type=CacheCtrlAck)

        # ==================================================================
        # Layer 2-4: @update_once blocks (§4.3)
        # ==================================================================

        @update_once
        def up_once_cmd():
            """Command fan-out + aggregate-ack issue (§3.2/§3.3).

            Per-target dispatch is independent (each channel rdy()-guarded);
            the SAME record (op/line_addr/tag) goes to both targets (I3).
            The aggregate ack fires when BOTH registered ack flags are set
            (I4) and the consumer is ready; completion (clear) commits at
            the next edge.
            """
            s.next_cmd_st = _make_cmd_staging()
            cmd = s.state_cmd
            if not cmd.valid:
                return
            if not cmd.sent_l1d and s.cache_ctrl_cmd_l1d.rdy():
                s.cache_ctrl_cmd_l1d(
                    _make_ctrl_cmd(
                        op=cmd.op, line_addr=cmd.line_addr, tag=cmd.tag
                    )
                )
                s.next_cmd_st.sent_l1d = True
            if not cmd.sent_pl2 and s.cache_ctrl_cmd_pl2.rdy():
                s.cache_ctrl_cmd_pl2(
                    _make_ctrl_cmd(
                        op=cmd.op, line_addr=cmd.line_addr, tag=cmd.tag
                    )
                )
                s.next_cmd_st.sent_pl2 = True
            if cmd.acked_l1d and cmd.acked_pl2 and s.cache_ctrl_ack.rdy():
                s.cache_ctrl_ack(_make_ctrl_ack(tag=cmd.tag))
                s.next_cmd_st.clear = True

        @update_once
        def up_once_drain():
            """Release-queue drain (§3.1): one FIFO pop per cycle, rdy-guarded."""
            s.next_release_pop_count = 0
            if s.state_release_count > 0 and s.release.rdy():
                s.release(
                    _make_evict_notify(
                        line_addr=s.state_release_data[
                            s.state_release_head
                        ].line_addr
                    )
                )
                s.next_release_pop_count = 1

        # Expose blocks for testbench scheduling constraints (§4.1).
        s.up_once_cmd = up_once_cmd
        s.up_once_drain = up_once_drain

        # ==================================================================
        # Layer 5: @update_ff — the sole state mutator (R14/R16/R18)
        # ==================================================================

        @update_ff
        def up_ff_commit():
            if s.reset:
                # §6.3 reset table: every state_/pending_/next_ assigned.
                s.state_release_data = _make_release_q()
                s.state_release_head = 0
                s.state_release_count = 0
                s.state_cmd = _make_cmd_record()
                s.pending_evict = None
                s.pending_ctrl_cmd = None
                s.pending_ack_l1d = None
                s.pending_ack_pl2 = None
                s.next_release_pop_count = 0
                s.next_cmd_st = _make_cmd_staging()
            else:
                # 1. Release queue: pops first, then the buffered notify (§3.1).
                if s.next_release_pop_count > 0:
                    s.state_release_head = (
                        s.state_release_head + s.next_release_pop_count
                    ) % s._cfg_release_q_depth
                    s.state_release_count -= s.next_release_pop_count
                pe = s.pending_evict
                if pe is not None:
                    slot = (
                        s.state_release_head + s.state_release_count
                    ) % s._cfg_release_q_depth
                    s.state_release_data[slot].line_addr = pe.line_addr
                    s.state_release_count += 1
                    s.pending_evict = None  # last consumer clears
                assert s.state_release_count <= s._cfg_release_q_depth

                # 2. Command record: completion, registered ack intake,
                #    intake load (§3.2/§3.3).
                cmd = s.state_cmd
                if s.next_cmd_st.clear:
                    cmd = _make_cmd_record()
                else:
                    if s.next_cmd_st.sent_l1d:
                        cmd.sent_l1d = True
                    if s.next_cmd_st.sent_pl2:
                        cmd.sent_pl2 = True
                # Registered ack intake (§4.3 — no M(recv)<U constraint, so
                # the TB wiring cannot close a scheduling loop).  An ack tag
                # must echo the in-flight command's tag (I4); an ack with no
                # in-flight command is a protocol error.
                a = s.pending_ack_l1d
                if a is not None:
                    assert cmd.valid and a.tag == cmd.tag, (
                        "CacheCtrlCL: cache_ctrl_ack_l1d without a matching "
                        "in-flight command (tag echo violated, §1.6)"
                    )
                    cmd.acked_l1d = True
                    s.pending_ack_l1d = None  # last consumer clears
                a = s.pending_ack_pl2
                if a is not None:
                    assert cmd.valid and a.tag == cmd.tag, (
                        "CacheCtrlCL: cache_ctrl_ack_pl2 without a matching "
                        "in-flight command (tag echo violated, §1.7)"
                    )
                    cmd.acked_pl2 = True
                    s.pending_ack_pl2 = None  # last consumer clears
                if not cmd.valid and s.pending_ctrl_cmd is not None:
                    pc = s.pending_ctrl_cmd
                    cmd = _make_cmd_record()
                    cmd.valid = True
                    cmd.op = pc.op
                    cmd.line_addr = pc.line_addr
                    cmd.tag = pc.tag
                    s.pending_ctrl_cmd = None  # last consumer clears
                s.state_cmd = cmd
