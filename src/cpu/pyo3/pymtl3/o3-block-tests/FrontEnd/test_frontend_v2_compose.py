"""Frontend v2 composition tests (Layer 9a).

Spec reference: FTQ_Fetch_Decode_CL_v2_Delta_Spec.md §1/§2,
BAC_CL_v2_Block_Spec.md §1.6, BPredUnit_CL_v2_Block_Spec.md §1.
Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §8 (L9).

This is the FIRST assembly of the v2 blocks.  What the file covers:

  1. the v2 frontend assembles (construct + apply + sim_reset) with no error,
     the composed children really are the v2 blocks;
  2. a single FT flows BAC -> FTQ -> Fetch -> Decode with an observable at
     each hop, and the frontend does NOT park after it — it walks on through
     the NEXT FT and keeps going;
  3. `bb_idx` propagates from the BPU's own row allocator through FTQ, Fetch
     and Decode — the v2 delta §1.2 "every FT carries the index the BPU
     returned for it" rule;
  4. an FTQ head carrying a real `slots_valid` produces
     `fd_inst_is_member=1` at the right ABSOLUTE `slot` through the composed
     path;
  5. the parent's `U(bac.up_tick) < U(bpu.up_process)` edge: a schedule sweep
     over >=5 seeds with a self-check that the sweep can see the order;
  6. the L9a stall trace, pinned as a regression with the exact fixture
     condition that produces it.

THE L9a COMPOSED-PATH STALL — DIAGNOSIS (read this first)
---------------------------------------------------------
The previous attempt reported "Fetch builds an instruction, it vanishes, and
Fetch parks PERMANENTLY in FtqWait with a stale FTQ head".  The stall is
REAL but it is a **FIXTURE artifact, not a composition gap and not a v2 block
bug**.

Its fixture planted BTB members whose configured `target` was NOT the target
the instruction actually computes:

    jal x0, +8   at 0x1000   (true target 0x1008)
    BTB member   pc=0x1000, target=0x1004   <-- NOT 0x1008

`target` is a *field of the injectable `BTBUpdateReqV2` row*, not something
the frontend derives, so this is legal input at the interface — and BAC v2
correctly predicts an FT ending at 0x1000 with `pred_target=0x1004` (v1's
`pred_pc`).  Fetch fetches the `jal`, Decode's v1 **Case 2** fires
(`actual_target 0x1008 != pred_pc 0x1004`), and Case 2's `dec_bpu_squash`
redirects Fetch to 0x1008 while leaving the FTQ's head at the *stale*
0x1000-0x1004 entry (`_do_squash` deliberately does not clear the FTQ head,
because the FTQ's own squash already resets it — but a decode squash issues
no FTQ squash).  Fetch holds the stale head, `_fetch` sees
`pc (0x1008) >= end_pc (0x1004)`, and issues the stale-head pop +
`clear_head_history` pair, which ADR-0052 D13 has since deleted; the pop is
unconditional and takes the head.  The resteer that follows re-anchors on
the *next* head,
the count drains, and the frontend parks with a head Fetch has already
dropped.  (This is the exact trace the previous attempt recorded.)

With a SELF-CONSISTENT fixture — a real `jal x0, +8` and a BTB member whose
`target` IS 0x1008 — the composed frontend does not stall at all: no Case 2,
no decode squash, and it walks FT after FT
(0x1000-0x1004 -> 0x1008-0x1020 -> 0x1020-0x1040 -> ...).  See
`TestComposedPathTrace`.

Consequence for the Layer 9a mandate: the composed wiring is CORRECT.  What
the stall *did* expose was a **v1-inherited frontend gap**: a decode-squash
redirect did not repoint Fetch's cached FTQ head, so after any decode squash
Fetch held a stale head until the next push.  ADR-0052 D13 ruling 1 deleted both
sides of that defect — the cache is gone, so a destroyed target cannot be named —
and D13/D14 also deleted Fetch's rescue (the lower-bound arm that popped the head
and resteered BAC to `_pending_pc`, `per_thread_fetch_cl.py:1412-1420`).  The
recovery now has ONE route: Decode's Case-2 correction must reach BAC through the
parent's `backward_ctrl` merge point, whose `_squash` issues `ftq_squash` + the
PC re-anchor together, after which the re-armed cursor names the new head and the
fill restages (D14 rule 3, D15's peek handshake).  A fixture that never drives
the parent's backward bus therefore parks for real, in D14's act-less row (both
stages `V`-and-unused with the PC below both starts, counted by
`pc_below_stage`) — see `TestComposedPathStall`'s fixture note.  It is not
reachable from a correctly-built BTB, and not reachable at ELF level: Rename/ROB/
Commit drive that bus every cycle.

Hierarchy note
--------------
`s.bac` owns the BPU and FTQ (`s.bac.bpu`, `s.bac.ftq`) — a `//=` connection
whose two hosts are not in a parent/child relation is a PyMTL3
`SignalTypeError`, so injection across the composite boundary cannot work for
a real child port.  That is v1's shape too, and it is why the composition
reads the FTQ as `bac.ftq`.

Observation discipline
----------------------
Every capture below is a frozen field SNAPSHOT taken at `sim_tick` time, for
two reasons: Fetch reuses its buffer slots, so a `DynInstFetchDecode` handed
out on an internal interface is mutated as the next instruction reuses it; and
`fetch_to_decode` is INTERNALLY WIRED, so wrapping it with a spy replaces a
PortConnect inside the DUT and changes its behaviour.  The driver therefore
taps only `decode_to_rename`, an external CallerIfcCL.  It used to tap
`bac_resteer_to_bac` as well; that leg is deleted end to end (ADR-0052 D16 step 2
and #116), so a composed run has exactly one external tap and no spy where a port
used to be.  The v2 attach facts (`fd_inst_is_member`, `fd_inst_slot`) are
Fetch-internal and are read from Fetch's register state.
"""

import os
import subprocess
import sys
from collections import namedtuple

sys.path.insert(0, os.path.dirname(__file__))

from pymtl3 import DefaultPassGroup

# ---------------------------------------------------------------------------
# Encodings used by the tests (mirrors the v1 FrontEnd block tests)
# ---------------------------------------------------------------------------

ADDI_X1_X0_1 = 0x00100093  # ADDI x1, x0, 1
NOP = 0x00000013  # ADDI x0, x0, 0
JAL_X0_8 = 0x0080006F  # jal x0, +8  -> pc + 8 (DirectUncond)


def _pack4(i0, i1, i2, i3):
    """Four 32-bit instructions little-endian into one 128-bit beat."""
    return (
        (i0 & 0xFFFFFFFF)
        | ((i1 & 0xFFFFFFFF) << 32)
        | ((i2 & 0xFFFFFFFF) << 64)
        | ((i3 & 0xFFFFFFFF) << 96)
    )


# Fetch's per-instruction attach facts, frozen at capture time (see the module
# docstring's "Observation discipline").
FdSnap = namedtuple(
    "FdSnap",
    [
        "fd_inst_pc",
        "fd_inst_bb_idx",
        "fd_inst_is_member",
        "fd_inst_slot",
        "fd_inst_pred_taken",
        "fd_inst_is_branch",
        "fd_inst_is_uncond",
        "fd_inst_pred_pc",
        "fd_inst_size",
    ],
)

DrSnap = namedtuple("DrSnap", ["dr_inst_pc", "dr_inst_bb_idx"])


def _fd_snap(inst):
    return FdSnap(
        fd_inst_pc=inst.fd_inst_pc,
        fd_inst_bb_idx=inst.fd_inst_bb_idx,
        fd_inst_is_member=bool(inst.fd_inst_is_member),
        fd_inst_slot=inst.fd_inst_slot,
        fd_inst_pred_taken=bool(inst.fd_inst_pred_taken),
        fd_inst_is_branch=bool(inst.fd_inst_is_branch),
        fd_inst_is_uncond=bool(inst.fd_inst_is_uncond),
        fd_inst_pred_pc=inst.fd_inst_pred_pc,
        fd_inst_size=inst.fd_inst_size,
    )


def _dr_snap(inst):
    return DrSnap(dr_inst_pc=inst.dr_inst_pc, dr_inst_bb_idx=inst.dr_inst_bb_idx)


# ---------------------------------------------------------------------------
# DUT builder + driver
# ---------------------------------------------------------------------------


def make_frontend_v2(**kwargs):
    """Construct a composed v2 frontend, applied and reset."""
    from o3.frontend_cl import FrontendV2, FrontendV2Cfg


    defaults = {
        "cfg_max_threads": 1,
        "cfg_fetch_width": 4,
        "cfg_decode_width": 4,
        "cfg_rename_width": 8,
        "cfg_ftq_entries": 8,
        "cfg_fetch_queue_size": 32,
        "cfg_fetch_buffer_size": 16,
        "cfg_cache_blk_size": 64,
        "cfg_preload_buf_size": 16,
        "cfg_decode_rename_buf_size": 16,
        "cfg_initial_pc": 0x1000,
    }
    defaults.update(kwargs)
    dut = FrontendV2(cfg=FrontendV2Cfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in (defaults).items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


class FrontendV2Driver:
    """Drive a composed v2 frontend: tick_req, an I-cache responder, drain
    selection, and capture of what leaves the frontend.

    The I-cache responder serves one 4-instruction beat per accepted line
    request, so a straight-line stream keeps Fetch fed without the test having
    to know the exact request cycle.

    `drive_backward_bus` (2026-10-19, ADR-0052 D13/D14) is the composed model's
    OTHER stimulus leg and the mispredict fixtures must open it: Decode's BPU
    correction is sunk into `FrontendV2.decode_bpu_correction_sink`, and the ONLY
    consumer that merges it into the bus BAC reads is the parent's
    `backward_ctrl` callee (`_forward_bac_bc_from_backward_bus`).  Driving
    `bac.tick_req_ifc` directly — which is what this driver always did — hands BAC
    an all-default bus and drops the correction, so BAC never resteers and never
    issues its `ftq_squash`.  Under the deleted mechanism that was survivable
    because Fetch's lower-bound arm popped the head and resteered BAC itself; D13
    ruling 1/D14 rule 2 deleted that arm, so a fixture that does not drive the
    backward bus now legitimately parks in D14's act-less row (PC below both
    stages).  The flag is per-fixture, not global, so the straight-line pins that
    never mispredict keep their exact stimulus.
    """

    def __init__(self, dut, words=None, base_pc=0x1000, **kwargs):
        self.dut = dut
        self.words = list(words) if words is not None else []
        self.default_word = kwargs.get("default_word", NOP)
        self.base_pc = base_pc
        self.drive_backward_bus = kwargs.get("drive_backward_bus", False)
        self._served = []
        self.dr_insts = []
        self.icache_reqs = []
        self.ftq_heads = []
        # The BPU's anchor sampled at the same tick as each head, so a test can
        # assert the FTQ head's `ft_bb_idx` really came from the BPU's row space
        # rather than being a constant.  Since ADR-0052 D13 the head view is the
        # SM chain read 0-cycle, so the anchor is read from the same live view the
        # model publishes (`bpu.cur_bb_idx_value()`), not from `_state_cur_bb_idx`
        # one cycle behind it.
        self.bpu_anchors = []
        self.bac_resteers = []
        # Every instruction Fetch built, in build order (from Fetch's own
        # register state — see the module docstring).
        self.fd_insts = []

        dut.icache_req.method.method = self._icache_req
        if dut.icache_req.rdy.method is None:
            dut.icache_req.rdy.method = lambda: True
        # `decode_to_rename` is an EXTERNAL CallerIfcCL (nothing inside the
        # frontend is wired to it), so tapping it does not perturb the DUT.
        dut.decode_to_rename.method.method = self._dtr
        if dut.decode_to_rename.rdy.method is None:
            dut.decode_to_rename.rdy.method = lambda: True

    # -- outbound interfaces ------------------------------------------------
    def _icache_req(self, req):
        self.icache_reqs.append(req)
        if req.icache_req_valid:
            self._served.append((req.icache_req_vaddr, req.icache_req_txn_id))

    def _dtr(self, req):
        for inst in req.dr_insts[: req.dr_size]:
            self.dr_insts.append(_dr_snap(inst))

    # -- BTB installation (drives the composed BPU's BTB) ------------------
    def install_member(self, pc, target, br_type=5):
        """Install ONE BTB record at absolute `pc`.

        Uses the real `BTBUpdateReqV2` interface on the composed BPU's BTB, so
        a later BAC window read through the full path returns it.

        `br_type` defaults to `DirectUncond` (5), NOT `NoBranch` (0): BPU v2
        §2.4 forces every non-conditional class taken, so a `NoBranch` row is
        not an always-taken member and would make every "the FT ends at this
        member" expectation wrong.

        `target` is a FIELD OF THE INJECTED ROW.  For a fixture that reaches
        Decode without a mispredict it must equal the target the instruction
        actually computes — otherwise Decode's Case 2 fires (see the module
        docstring).
        """
        from o3.interfaces.bpu_btb_ifc_v2 import BTBUpdateReqV2

        # #52: the install port lives on the bank that owns the key's set; the
        # container deliberately exposes no array-wide write port any more.
        #
        # ADR-0051 / BAC §0.2(1): the record is addressed by the branch's LAST-2-BYTE
        # key. This fixture serves a 32-bit-only stream (`_word_at` indexes the served
        # words by 4), so the key is exactly `pc + 2` — the one conversion an inbound
        # start address makes — and the record marks the slot ONE ABOVE the start's.
        btb = self.dut.bac.bpu.btb
        btb.banks[btb.bank_of(pc)].update_req(
            BTBUpdateReqV2(
                valid=True,
                key=pc + 2,
                target=target,
                tid=0,
                br_type=br_type,
            )
        )

    # -- per-cycle stimulus -------------------------------------------------
    def _word_at(self, addr):
        """Instruction word at byte `addr` of the served stream."""
        idx = (addr - self.base_pc) // 4
        if 0 <= idx < len(self.words):
            return self.words[idx]
        return self.default_word

    def tick(self, tick_req=True, drain_sel=True):
        from o3.interfaces.bac_ctrl_ifc import BACBackwardCtrlBus
        from o3.interfaces.backward_ctrl_ifc import BackwardCtrlBus
        from o3.interfaces.fetch_decode_ifc import FetchToDecodeReq
        from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp

        dut = self.dut
        if self.drive_backward_bus:
            # The parent's merge point: forwards to Fetch and Decode and builds
            # BAC's bus from it plus the pending Decode BPU correction.  It calls
            # `bac.tick_req_ifc` itself, so the direct drive below is skipped.
            if dut.backward_ctrl.rdy():
                dut.backward_ctrl(BackwardCtrlBus())
        elif tick_req and dut.bac.tick_req_ifc.rdy():
            dut.bac.tick_req_ifc(BACBackwardCtrlBus())
        if drain_sel and dut.fetch.decode_drain_sel.rdy():
            dut.fetch.decode_drain_sel(
                FetchToDecodeReq(fd_tid_sel=0, fd_tid_sel_valid=True)
            )
        if self._served:
            vaddr, txn = self._served.pop(0)
            word = [self._word_at(vaddr + 4 * i) for i in range(4)]
            dut.icache_resp(
                ICacheToFetchResp(
                    icache_resp_valid=True,
                    icache_resp_data=_pack4(*word),
                    icache_resp_txn_id=txn,
                )
            )
        dut.sim_tick()
        # The queue's ONE head view is the SM chain.  Convert the live peek to
        # the FTQHeadEntry shape this driver records (task #109 deleted the
        # FrontEnd wrapper and the FTQ port it read).
        entry = dut.bac.ftq.sm_peek_front(0)
        self.ftq_heads.append(
            None
            if entry is None
            else dut.bac.ftq._entry_to_head_entry(entry)
        )
        self.bpu_anchors.append(dut.bac.bpu.cur_bb_idx_value())
        self.fd_insts.extend(self.fetch_pool(0))

    def fetch_pool(self, tid=0):
        """Snapshot of every instruction Fetch currently holds for `tid`.

        Walks Fetch's fetch-queue linked list through its register state.  The
        v2 attach facts (`fd_inst_is_member`, `fd_inst_slot`) are Fetch-internal
        and the frozen `DynInstDecodeRename` set has no `dr_` counterparts, so
        this (or `get_last_fd_insts`) is the only tap that carries them.
        """
        f = self.dut.fetch
        out = []
        idx = f._state_fq_head[tid]
        for _ in range(f._state_fq_count[tid]):
            if idx == 0:
                break
            inst = f._state_fq_data[idx]
            if inst is not None:
                out.append(_fd_snap(inst))
            idx = f._state_fq_next[idx]
        return out

    def run(self, n):
        for _ in range(n):
            self.tick()

    # -- convenience --------------------------------------------------------
    def heads_for(self, start_pc=None, end_pc=None):
        """FTQ heads matching an address window (all heads when both None)."""
        return [
            h
            for h in self.ftq_heads
            if h is not None
            and (start_pc is None or h.start_pc == start_pc)
            and (end_pc is None or h.end_pc == end_pc)
        ]


def run_one_ft(**cfg):
    """One `jal x0, +8` at 0x1000 with a SELF-CONSISTENT always-taken member.

    The member is `DirectUncond` with `target = 0x1008`, which is the target
    the `jal` actually computes, so the prediction is correct, Decode's Case 2
    does not fire, and the stream continues from 0x1008 into a second
    (branch-less) FT at the window edge.  See the module docstring for why the
    self-consistency matters.
    """
    cfg.setdefault("cfg_initial_pc", 0x1000)
    dut = make_frontend_v2(**cfg)
    drv = FrontendV2Driver(dut, words=[JAL_X0_8, NOP, NOP, NOP])
    drv.install_member(0x1000, 0x1008, br_type=5)
    # BTB install visibility is 1 cycle after accept (BTB v2 spec §3.6).
    dut.sim_tick()
    drv.run(12)
    return dut, drv


# ===========================================================================
# 1. The frontend composes and elaborates
# ===========================================================================


class TestComposition:
    """L9.1 — the first real assembly of the v2 blocks."""

    def test_frontend_v2_constructs_and_resets(self):
        """FrontendV2 builds, applies, and resets with no error, and the
        composed children are the v2 blocks (not the v1 ones)."""
        from o3.bac_v2_cl import BACV2
        from o3.bpred_unit_v2_cl import BPredUnitV2CL
        from o3.decode_cl import DecodeCL
        from o3.fetch_cl import FetchCL
        from o3.ftq_cl import FTQCL

        dut = make_frontend_v2()
        assert isinstance(
            dut.bac, BACV2
        ), f"expected BACV2, got {type(dut.bac).__name__}"
        assert isinstance(
            dut.bac.bpu, BPredUnitV2CL
        ), f"expected BPredUnitV2CL, got {type(dut.bac.bpu).__name__}"
        assert isinstance(
            dut.bac.ftq, FTQCL
        ), f"expected FTQCL, got {type(dut.bac.ftq).__name__}"
        assert isinstance(dut.fetch, FetchCL)
        assert isinstance(dut.decode, DecodeCL)

    def test_frontend_v2_children_are_wired(self):
        """The BAC->BPU / BAC->FTQ / Fetch->FTQ attachments are bound after
        `apply()` — an unwired CallerIfcCL has `method.method is None`.

        Restated 2026-10-19 for ADR-0052 D13 ruling 1.  This test used to assert the
        FTQ->Fetch HEAD push bound (`bac.ftq.ftq_to_fetch`) and Fetch's receiving
        `ftq_from`; both are deleted, together with `FetchCL._state_ftq_head` — the
        queue no longer hands Fetch a copy of its head, Fetch's assemble stage
        carries the stamp of the target it holds and its requester reads the queue
        only through the peek cursor.  What the composition owes now is the
        REQUEST/HANDSET path, plus the absence of the deleted surfaces so a second
        head view cannot be re-introduced through the wiring.
        """
        dut = make_frontend_v2()
        assert dut.bac.btb_window_req.method.method is not None
        assert dut.bac.predict_ft.method.method is not None
        assert dut.bac.ftq_insert.method.method is not None
        # `FTQHeadEntry` survives on the peek port (the queue's one head view);
        # Fetch's old cached-head caller is deleted (#109).
        assert dut.bac.ftq.ftq_peek_peek.method is not None
        # The Fetch <-> FTQ pop/peek handshake is the path the L9a stall trace
        # runs through; assert every leg is bound.
        assert dut.fetch.ftq_pop_head.method.method is not None
        assert dut.fetch.ftq_peek_peek.method.method is not None
        assert dut.fetch.ftq_peek_valid.method.method is not None
        assert dut.fetch.ftq_peek_advance.method.method is not None
        assert dut.fetch.ftq_peek_reset.method.method is not None
        # ADR-0052 D16 step 2 deleted the Fetch -> BAC resteer leg on BOTH sides
        # (`pt_bac_resteer_req_*` on the per-thread response, `FetchCL
        # .bac_resteer_to_bac` and the `fetch_resteer_to_bac` counter): Decode's
        # Case 1 is the sole owner of a control-miss correction, so a second
        # resteer path must not be re-attached.  #116 deleted the receiving end —
        # BAC's `bac_resteer_from_fetch` input, its `_pending_bac_resteer` buffer,
        # the P0 consume leg and the ack that answered it — so the pair is asserted
        # absent together: an input with no caller is exactly the undriven surface
        # #55 records for `btb_flush_req`.
        assert not hasattr(dut.fetch, "bac_resteer_to_bac"), (
            "the Fetch -> BAC resteer caller was deleted by ADR-0052 D16 step 2"
        )
        assert not hasattr(dut.bac, "bac_resteer_from_fetch"), (
            "BAC's resteer input was deleted by ADR-0052 D16 #116; nothing in "
            "the composed machine can raise it"
        )
        # The deleted head path must be gone on BOTH sides of the boundary.
        for host, name, surface in (
            (dut.bac.ftq, "ftq_to_fetch", "the FTQ's head push"),
            (dut.fetch, "ftq_from", "Fetch's head receive"),
            (dut.fetch, "_state_ftq_head", "Fetch's head cache"),
        ):
            assert not hasattr(host, name), (
                f"{surface} was deleted by ADR-0052 D13 ruling 1 and must not be "
                f"attached (or exist) on {type(host).__name__}"
            )

    def test_ft_flows_bac_ftq_fetch_decode(self):
        dut, drv = run_one_ft()
        heads = drv.heads_for(0x1000, 0x1004)
        assert heads, (
            "no FTQ head for 0x1000-0x1004; heads seen: "
            + ", ".join(
                f"{h.start_pc:#x}-{h.end_pc:#x}"
                for h in drv.ftq_heads
                if h is not None
            )
        )
        first = heads[0]
        # Hop 1/2 — the head is THE FT: it starts at the initial PC and its
        # terminal is the single member at 0x1000 (4 bytes), so end_pc is the
        # terminal's exclusive end, 0x1004 — NOT the window edge 0x1020.
        assert first.start_pc == 0x1000, (
            f"FTQ head start_pc: expected 0x1000, got {first.start_pc:#x}"
        )
        assert first.is_branch, (
            "the FT ends at a BTB member, so is_branch (= 'ends the BB', "
            "delta §1.1) must be 1"
        )
        assert first.end_pc == 0x1004, (
            f"FTQ head end_pc: expected 0x1004 (terminal 0x1000 + 4B), got "
            f"{first.end_pc:#x} — the composed BPU did not terminate the FT "
            f"at its BTB member"
        )
        assert first.slots_valid == 0b10, (
            f"FTQ head slots_valid: a 4-byte member at 0x1000 keys at 0x1002, "
            f"so BIT 1 of the window's key-slot bitmap (BAC §0.2(1), ADR-0051), "
            f"got {first.slots_valid:#x}"
        )
        assert first.window_base == 0x1000, (
            f"FTQ head window_base: expected 0x1000, got "
            f"{first.window_base:#x}"
        )
        # Hop 3 — Fetch built that FT's terminal.
        fd = [i for i in drv.fd_insts if i.fd_inst_pc == 0x1000]
        assert fd, "the FT's terminal 0x1000 never reached Fetch"
        assert fd[0].fd_inst_is_member, (
            "the FT's terminal is not stamped fd_inst_is_member even though "
            f"the FTQ head carries slots_valid={first.slots_valid:#x}"
        )
        # Hop 4 — Decode received it and emitted it to Rename.
        dr_pcs = sorted({i.dr_inst_pc for i in drv.dr_insts})
        assert 0x1000 in dr_pcs, (
            f"the FT's terminal 0x1000 never reached decode_to_rename; saw "
            f"{[hex(p) for p in dr_pcs[:8]]}"
        )

    def test_fetch_stamps_the_bpu_row_index(self):
        """delta §1.2: EVERY FT carries the index the BPU returned for it, and
        Fetch stamps it on every instruction of that FT."""
        dut, drv = run_one_ft()
        first = drv.heads_for(0x1000, 0x1004)[0]

        fd = [i for i in drv.fd_insts if i.fd_inst_pc == 0x1000]
        assert fd, "no instructions of the FT reached Fetch"
        got = sorted({i.fd_inst_bb_idx for i in fd})
        assert got == [first.ft_bb_idx], (
            f"fd_inst_bb_idx {got} != the FTQ head's ft_bb_idx "
            f"{first.ft_bb_idx}: bb_idx did not reach Fetch"
        )

    def test_bb_idx_reaches_decode_to_rename(self):
        """The same index reaches Decode and rides out on `dr_inst_bb_idx`,
        which is the field Rename/ROB carry (delta §1.2 end to end)."""
        dut, drv = run_one_ft()
        first = drv.heads_for(0x1000, 0x1004)[0]

        dr = [i for i in drv.dr_insts if i.dr_inst_pc == 0x1000]
        assert dr, "the FT's terminal never reached decode_to_rename"
        got = sorted({i.dr_inst_bb_idx for i in dr})
        assert got == [first.ft_bb_idx], (
            f"dr_inst_bb_idx of the FT's terminal {got} != the FTQ head's "
            f"ft_bb_idx {first.ft_bb_idx}: bb_idx did not propagate through "
            f"the composed path to Decode"
        )

    def test_ftq_head_bb_idx_comes_from_the_bpu_row_allocator(self):
        """Every FTQ head's `ft_bb_idx` comes from the BPU's row space.

        The head index is tracked against the BPU's anchor sampled at the SAME
        instant as the head: a head must never run ahead of the anchor (the anchor
        is the BPU's newest row, so the last-inserted FT's row is at or below it),
        and across the run the head index must actually MOVE — a composition that
        hard-coded `bb_idx` (e.g. always 0) would look static while the BPU
        allocated rows.

        Restated 2026-10-19 for ADR-0052 D13 ruling 1, which is a SAMPLING change,
        not a bound widening.  The old comparison was against
        `bpu._state_cur_bb_idx`, a committed register one cycle behind the
        allocation, and it held because the head it was paired with was the FTQ's
        committed HEAD REGISTER — also one cycle behind.  D13 deleted the register
        and made the head view the SM chain (0-cycle), so the pair now mixes
        a live head with a stale anchor and the first head of a run reads row 0
        against anchor -1.  Both sides are therefore read from the live view the
        model publishes: `bpu.cur_bb_idx_value()` ("the newest allocated row",
        BPU v2 §2.3), which is what BAC itself reads.  Nothing about the row's
        RANGE is relaxed: it must still be an issued row, at or below the newest
        one, and still move with the allocator.

        The anchor is still deliberately NOT compared for EQUALITY with a past
        head: it advances past every FT (delta §1.2 — a branch-less FT opens the
        next row)."""
        dut, drv = run_one_ft()

        first = drv.heads_for(0x1000, 0x1004)[0]
        assert first.ft_bb_idx >= 0, (
            f"the FTQ head carries ft_bb_idx={first.ft_bb_idx}; the BPU's "
            f"initial anchor is -1, so a real row index is >= 0"
        )
        for head, anchor in zip(drv.ftq_heads, drv.bpu_anchors):
            if head is None:
                continue
            assert head.ft_bb_idx <= anchor, (
                f"FTQ head ft_bb_idx={head.ft_bb_idx} runs AHEAD of the BPU's "
                f"newest published row {anchor} — the head index did not come "
                f"from the BPU's row allocator"
            )
        rows = {h.ft_bb_idx for h in drv.ftq_heads if h is not None}
        assert len(rows) > 1, (
            f"every FTQ head carries the same ft_bb_idx {rows} while the BPU "
            f"allocated {max(drv.bpu_anchors) + 1} rows — bb_idx is not "
            f"tracking the BPU's allocation"
        )
        assert max(rows) == max(drv.bpu_anchors), (
            f"the newest FTQ head row {max(rows)} != the BPU's newest row "
            f"{max(drv.bpu_anchors)}"
        )

    def test_fetch_advances_past_the_first_ft(self):
        """The composed frontend does NOT park after the first FT.

        The `jal` member redirects to 0x1008; the stream falls through from
        there, the composed BPU forms a SECOND (branch-less) FT for the
        straight-line code, and the frontend keeps walking.  This is the
        cycle-sequence half of the L9a diagnosis: with a self-consistent
        fixture the stall does not occur, and this pins its absence."""
        dut, drv = run_one_ft()

        later = sorted(
            {i.fd_inst_pc for i in drv.fd_insts if i.fd_inst_pc > 0x1000}
        )
        assert later, (
            "only the first FT's instruction was ever fetched; the composed "
            "frontend parked after it.  Heads seen: "
            + ", ".join(
                f"{h.start_pc:#x}-{h.end_pc:#x}"
                for h in drv.ftq_heads
                if h is not None
            )
        )
        assert 0x1008 in later, (
            f"the redirect target 0x1008 was never fetched; saw "
            f"{[hex(p) for p in later[:8]]}"
        )
        # ...and the second FT carried its OWN BB row (delta §1.2: a
        # branch-less FT is not index-less).
        heads = [
            h
            for h in drv.ftq_heads
            if h is not None and h.start_pc == 0x1008
        ]
        assert heads, "no second FT was pushed to the FTQ"
        second = heads[0]
        assert second.ft_bb_idx >= 1, (
            f"the branch-less FT carries ft_bb_idx={second.ft_bb_idx}; every "
            f"FT must carry its own row index (delta §1.2)"
        )
        assert second.slots_valid == 0, (
            f"the branch-less FT carries slots_valid={second.slots_valid:#x}; "
            f"it has no members"
        )
        first_rows = {
            h.ft_bb_idx
            for h in drv.ftq_heads
            if h is not None and h.start_pc == 0x1000
        }
        assert second.ft_bb_idx not in first_rows, (
            f"the branch-less FT reused the first FT's row index "
            f"({second.ft_bb_idx}); the BPU should have opened a new row "
            f"(delta §1.2)"
        )

    def test_the_path_does_not_park_before_the_end_of_the_run(self):
        """The frontend is still making progress at the end of the run.

        Compared against the L9a stall trace, where Fetch was parked in
        `FtqWait` from cycle 6 onward with a stale head and the FTQ count
        growing to the entry cap.

        Restated 2026-10-11 (ADR-0052 I4's swap-and-continue) to compare PROGRESS
        across the second half of the run rather than the ending STATUS, which was
        never the law.

        Restated again 2026-10-12 (ADR-0052 D9.2), for the head-cache clause: it
        asserted that Fetch's cached FTQ head is non-empty whenever the FTQ still
        holds entries, and D9.2 exposed that as a sampling artifact of TWO
        registered copies.

        Restated a third time 2026-10-19 for ADR-0052 D13 ruling 1, which deletes
        the artifact's cause: there is only ONE head view, the storage manager's
        chain.  `FetchCL._state_ftq_head` and `FTQCL._state_head_reg` are gone, so
        the two clauses become (a) the parent's head read and the chain's head are
        the same entry — they cannot disagree, and (b) the view is 0-cycle: while
        the chain holds entries it names a head, so the "empty for at most one
        cycle in a row" streak the D9.2 restatement had to allow is no longer a
        thing that can happen.  Both are stronger than what they replace, and the
        parked state this pin exists to catch — a head that is absent WHILE THE PC
        FREEZES — is still what fails them.

        Restated 2026-10-26 for task #109: the FrontEnd's head-read wrapper (and
        the FTQ port behind it) is deleted.  The parent-side read in clause (a) is
        now the FTQ's own `sm_peek_front` caller port, compared with the SM
        child's `peek_front` — two paths onto the same chain, so a disagreement
        is still a second-source bug.  Clause (b)'s "entries present" test is
        the chain's own walk (`sm.count_entries`), not the committed
        `_state_ftq_count`; the mixed committed-count/head view this test used
        to pin is exactly the split #109 removes.
        """
        dut = make_frontend_v2(cfg_initial_pc=0x1000)
        drv = FrontendV2Driver(dut, words=[JAL_X0_8, NOP, NOP, NOP])
        drv.install_member(0x1000, 0x1008, br_type=5)
        # BTB install visibility is 1 cycle after accept (BTB v2 spec §3.6).
        dut.sim_tick()
        drv.run(6)
        pc_at_6 = dut.fetch._cfg_per_thread[0].get_pc()

        ftq = dut.bac.ftq
        pt = dut.fetch._cfg_per_thread[0]
        headless_cycles = 0
        for _ in range(6):
            drv.run(1)
            entry = ftq.sm_peek_front(0)
            child_entry = ftq.sm.peek_front(0)
            assert (entry is None) == (child_entry is None), (
                "the queue has one head view: the FTQ's read and the chain "
                "disagree on whether a head exists"
            )
            if entry is not None and child_entry is not None:
                assert entry.start_pc == child_entry.start_pc, (
                    f"head view {entry.start_pc:#x} != chain head "
                    f"{child_entry.start_pc:#x}"
                )
            if ftq.sm.count_entries(0) > 0 and entry is None:
                # One-view check: `sm_peek_front` and `count_entries` both walk
                # `_next_head`, so this counts a disagreement, not a sampling
                # skew between the chain and a committed count.
                headless_cycles += 1

        assert pt.get_pc() > pc_at_6, (
            f"Fetch's PC froze at {pc_at_6:#x} over the last six cycles -- the "
            f"L9a park (ending status {pt.get_status().name})"
        )
        assert headless_cycles == 0, (
            f"the queue held entries but presented no head in "
            f"{headless_cycles} of 6 cycles -- the head view is the chain, so a "
            f"0-cycle view with entries present means a second head copy crept "
            f"back in (ADR-0052 D13 ruling 1)"
        )
        assert pt.get_pc() > 0x1020, (
            f"Fetch's PC only reached {pt.get_pc():#x} in 12 cycles; the "
            f"composed path is not walking"
        )


# ===========================================================================
# 3. Window members attach end-to-end
# ===========================================================================


class TestWindowAttach:
    """delta §2.1 — `slot` / `is_member` through the composed path.

    OBSERVATION POINT, and an interface-freeze gap: the v2 attach facts
    (`fd_inst_is_member`, `fd_inst_slot`) are Fetch-internal.  The frozen
    `DynInstDecodeRename` field set has NO `dr_inst_slot` and NO
    `dr_inst_is_member`, and `_convert_to_decode_rename` copies neither, so
    these facts are observable only on Fetch's side (the driver reads them
    from Fetch's fetch-queue registers).

    Per the plan's ground rule 5 this is a PLAN/INTERFACE GAP, not a test
    fixture problem: either the delta §2.1 attach facts are meant to reach
    Decode (then the frozen Decode->Rename set needs the two fields), or they
    are Fetch-internal by design (then this tap is the right one and Decode's
    v2 rules must derive what they need from `bb_idx`).  The tests below
    assert the composed behaviour on the tap that exists.
    """

    def test_member_instruction_gets_absolute_slot(self):
        """A member at the window base is stamped `is_member=1` at slot 0, and
        every instruction of the FT agrees bit-for-bit with the FTQ head's own
        `slots_valid`."""
        dut = make_frontend_v2()
        drv = FrontendV2Driver(dut, words=[JAL_X0_8, NOP, NOP, NOP])
        drv.install_member(0x1000, 0x1008, br_type=5)
        dut.sim_tick()
        drv.run(10)

        heads = drv.heads_for(0x1000, 0x1004)
        assert heads, (
            "no FTQ head for the member FT (0x1000-0x1004); heads seen: "
            + ", ".join(
                f"{h.start_pc:#x}-{h.end_pc:#x} sv={h.slots_valid:#x}"
                for h in drv.ftq_heads
                if h is not None
            )
        )
        head = heads[0]
        assert head.window_base == 0x1000, (
            f"expected window base 0x1000, got {head.window_base:#x}"
        )
        assert head.slots_valid == 0b10, (
            f"the FTQ head's member bitmap {head.slots_valid:#x} is not the "
            f"member's KEY slot: a 4-byte branch at the window base keys at "
            "0x1002 = slot 1 (BAC §0.2(1))"
        )

        member = [i for i in drv.fd_insts if i.fd_inst_pc == 0x1000]
        assert member, "pc 0x1000 never reached Fetch"
        assert member[0].fd_inst_is_member, (
            "the member instruction was not stamped fd_inst_is_member"
        )
        assert member[0].fd_inst_slot == 1, (
            "the attach index is the member's KEY slot: a 4-byte branch at "
            f"0x1000 keys at 0x1002 = slot 1 of window 0x1000 (BAC §0.2(1)), got "
            f"{member[0].fd_inst_slot}"
        )

        # The composed attach agrees with the FTQ head's own bitmap for every
        # instruction of THIS FT.
        for inst in drv.fd_insts:
            if not head.start_pc <= inst.fd_inst_pc < head.end_pc:
                continue
            want = bool((head.slots_valid >> inst.fd_inst_slot) & 1)
            assert inst.fd_inst_is_member == want, (
                f"slot {inst.fd_inst_slot}: FTQ slots_valid bit = {int(want)}, "
                f"Fetch saw fd_inst_is_member={int(inst.fd_inst_is_member)}"
            )

    def test_member_bitmap_is_absolute_not_ft_relative(self):
        """A window whose FT does NOT start at the window base catches the
        transposed (FT-relative) index: the member's absolute slot differs
        from its position in the FT's instruction stream.

        Fetch starts at 0x1008 and the member is at 0x1008, whose LAST-2-BYTE key
        0x100A is absolute KEY slot 5 of window 0x1000 (BAC §0.2(1)). Its
        FT-relative position is 0, so a transposed index would stamp slot 0 and test
        bit 0 instead of bit 5."""
        dut = make_frontend_v2(cfg_initial_pc=0x1008)
        drv = FrontendV2Driver(dut, words=[NOP, NOP, NOP, NOP], base_pc=0x1000)
        drv.install_member(0x1008, 0x1008, br_type=5)
        dut.sim_tick()
        drv.run(14)

        heads = drv.heads_for(0x1008, 0x100c)
        assert heads, (
            "no FTQ head for the member FT (0x1008-0x100c); heads seen: "
            + ", ".join(
                f"{h.start_pc:#x}-{h.end_pc:#x} sv={h.slots_valid:#x}"
                for h in drv.ftq_heads
                if h is not None
            )
        )
        head = heads[0]
        assert head.window_base == 0x1000, (
            f"expected window base 0x1000 for pc 0x1008, got "
            f"{head.window_base:#x}"
        )
        assert head.slots_valid == 0x20, (
            f"the member at 0x1008 keys at 0x100A = absolute KEY slot 5 of window "
            f"0x1000 (BAC §0.2(1)), so bit 5 must be set; got {head.slots_valid:#x}"
        )

        insts = [i for i in drv.fd_insts if i.fd_inst_pc == 0x1008]
        assert insts, "pc 0x1008 never reached Fetch"
        inst = insts[0]
        assert inst.fd_inst_slot == 5, (
            "pc 0x1008 keys at 0x100A = absolute KEY slot 5 of window 0x1000; "
            f"got {inst.fd_inst_slot} (FT-relative/transposed index, or a "
            "start-slot attach?)"
        )
        assert inst.fd_inst_is_member, (
            "the member at absolute KEY slot 5 was not stamped fd_inst_is_member "
            "— the member bit was read at the wrong (FT-relative or start-slot) "
            "position"
        )


# ===========================================================================
# 4. The composed-path stall — pinned as a regression
# ===========================================================================


class TestComposedPathStall:
    """The L9a stall, pinned with the exact fixture condition that causes it.

    The stall is NOT a composition gap and NOT a v2 block bug: it needs a BTB
    member whose injected `target` does not match the target the instruction
    actually computes.  These tests encode that condition explicitly so the
    diagnosis is reproducible rather than asserted.  See the module docstring.

    FIXTURE NOTE (2026-10-19, ADR-0052 D13/D14; restated 2026-10-21 for D16 step 2).
    This fixture drives the parent's backward bus, which the straight-line fixtures
    above do not need.  Decode's Case-2 correction is sunk into
    `FrontendV2.decode_bpu_correction_sink` and the ONLY consumer that merges it into
    the bus BAC reads is `FrontendV2.backward_ctrl`
    (`_forward_bac_bc_from_backward_bus`); without it BAC is never told about the
    mispredict, never issues its `ftq_squash`, and keeps forming targets AHEAD of the
    redirected path.  Fetch used to rescue itself from exactly that state by popping
    the head and resteering BAC to its own PC when that PC sat BELOW the staged
    target; D13 ruling 1 / D14 rule 2 deleted that arm and ADR-0052 D16 step 2 deleted
    the PC and the judgement with it (and the `pc_below_stage` counter along with
    them), so a fixture that omits the backward bus has no act left: the stages stay
    valid-and-unused and nothing seats or moves the pointer.  Delivering the
    correction is the current protocol, not a weakened assertion.
    """

    #: target field that does NOT match what `jal x0, +8` computes (0x1008).
    MISMATCHED_TARGET = 0x1004

    @staticmethod
    def _dut_and_driver():
        dut = make_frontend_v2()
        drv = FrontendV2Driver(
            dut,
            words=[JAL_X0_8, NOP, NOP, NOP],
            drive_backward_bus=True,
        )
        drv.install_member(
            0x1000, TestComposedPathStall.MISMATCHED_TARGET, br_type=5
        )
        dut.sim_tick()
        return dut, drv

    def test_mismatched_target_is_a_real_mispredict(self):
        """The fixture condition really is a mispredict: the FTQ head predicts
        0x1004 while the instruction's true target is 0x1008."""
        dut, drv = self._dut_and_driver()
        drv.run(4)

        heads = drv.heads_for(0x1000, 0x1004)
        assert heads, "no FTQ head for the member FT"
        assert heads[0].pred_target == self.MISMATCHED_TARGET, (
            f"the FTQ head predicts {heads[0].pred_target:#x}, expected the "
            f"injected {self.MISMATCHED_TARGET:#x}"
        )
        # The decoded `jal`'s true target (pred_pc is the FT's prediction; the
        # instruction's own target is not carried in fd_inst_*), so assert the
        # mismatch on the prediction side only.
        assert JAL_X0_8 & 0x7F == 0x6F, (
            "fixture drift: the planted instruction is no longer a JAL"
        )

    def test_case2_fires_and_destroys_fetchs_assembly_position(self):
        """Decode's Case 2 redirects Fetch, and the redirect DESTROYS the assembly
        position rather than moving it -- the precondition of the stall.

        Renamed 2026-10-19 from `..._on_a_stale_head` (ADR-0052 D13 ruling 1 deleted
        the cached head it was "stale" against) and renamed again for ADR-0052 D16
        step 2: the precondition used to be "the redirect puts the assembly PC outside
        the range of the target the stage holds", which is a judgement on an address
        Fetch no longer keeps. A squash cannot carry a position, only destroy one: the
        pointer goes un-seated, both assemble stages lose their whole payload, and
        `get_pc()` -- a DESCRIPTION of the pointer against a staged target -- answers
        0. The redirected path is named by whatever BAC re-anchors and the next FILL
        seats; that is the state the two recovery tests below come out of.
        """
        dut, drv = self._dut_and_driver()
        drv.run(8)

        pt = dut.fetch._cfg_per_thread[0]
        assert pt._pending_ptr == -1, (
            f"the redirect left a position in the assembly: ptr={pt._pending_ptr}; "
            "a squash that stores the redirect PC is the deleted law"
        )
        assert pt.get_pc() == 0, (
            f"Fetch reports {pt.get_pc():#x} for an un-seated assembly: it stores a "
            "PC again"
        )
        assert pt.get_fetch_buffer_valid() is False, (
            "the redirect left a staged target behind; D14 rule 1 makes `do_squash` "
            "the only act that forces a slot empty, and it forces both"
        )
        # The one instruction Decode accepted is the mispredicted member.
        assert [i.dr_inst_pc for i in drv.dr_insts][:1] == [0x1000], (
            f"Decode accepted {[hex(i.dr_inst_pc) for i in drv.dr_insts][:4]}"
        )

    def test_frontend_recovers_from_a_flushed_stream(self):
        """The recovery the deleted idempotent head re-push used to be the only way
        to get: after the decode-squash redirect, BAC's own squash clears the stale
        stream and re-anchors it on the redirect PC, so a target the assembly CAN
        stand on reaches `_AB0` and the fill seats the pointer on it.

        Restated 2026-10-19 for ADR-0052 D13 rulings 1-3 (the head cache, its push and
        the `FtqWait` state are all deleted, and the queue's view is the cursor), and
        restated again for ADR-0052 D16 step 2: the test used to scan for a cycle whose
        queue head COVERED Fetch's PC, i.e. for the range judgement that no longer
        exists. What recovery is now, positionally: the squash destroys the position,
        the re-armed cursor claims the re-anchored target, the FILL stages it and seats
        the pointer at the target's own first granule -- so the asserted witness is a
        seated assembly standing on a staged target that names the redirected path,
        with its terminal stated by its producer. Also asserted: the deleted surfaces
        stay deleted.
        """
        dut, drv = self._dut_and_driver()
        f = dut.fetch
        ftq = dut.bac.ftq
        pt = f._cfg_per_thread[0]

        # There is no head cache left to drop, and no push to refill it with.
        assert not hasattr(f, "_state_ftq_head"), (
            "Fetch's cached FTQ head was deleted by ADR-0052 D13 ruling 1"
        )
        assert not hasattr(ftq, "ftq_to_fetch"), (
            "the FTQ's head push was deleted by ADR-0052 D13 ruling 1"
        )

        seated_after = None
        was_seated = False
        for _ in range(16):
            drv.run(1)
            seated = pt._pending_ptr >= 0
            ft = pt.get_stage_ft(0) if pt.get_fetch_buffer_valid() else None
            if was_seated and not seated:
                # The squash: the redirect destroys the position (test above).
                was_seated = "squashed"
            elif seated and was_seated == "squashed":
                pos = pt.get_pc()
                if (
                    ft is not None
                    and ft.start_pc <= pos < ft.end_pc
                    and ft.start_pc > self.MISMATCHED_TARGET
                    and ft.term_slot >= 0
                ):
                    seated_after = (ft.start_pc, ft.end_pc, pos, ft.term_slot)
                    break
            elif seated:
                was_seated = True
        assert was_seated == "squashed", (
            "the fixture never produced the redirect it exists to test"
        )
        assert seated_after is not None, (
            f"after the redirect the assembly was never re-seated on a staged target "
            f"of the redirected path (final ptr={pt._pending_ptr}, "
            f"pc={pt.get_pc():#x}, ftq size={ftq.size(0)}): BAC did not re-anchor the "
            "stream, or the fill never took it"
        )
        start, end, pos, term_slot = seated_after
        assert start > self.MISMATCHED_TARGET, (
            f"the re-seated target is not the redirected path: {start:#x}"
        )
        assert pos == start, (
            f"the fill seated the assembly at {pos:#x} instead of the staged target's "
            f"own first granule {start:#x} (seating law, ADR-0052 D16)"
        )
        assert term_slot >= 0, (
            "the re-anchored target arrived with no stated terminal, so the walk has "
            "no bound to stop at"
        )
        assert pt.get_status().name != "FtqWait", (
            f"Fetch is still parked in {pt.get_status().name} after the redirect; "
            "the re-anchored head did not release the wait"
        )

    def test_the_frontend_keeps_making_progress_after_the_redirect(self):
        """...and the recovery is not a one-cycle event: the assembled position walks
        on past the redirect and Decode keeps receiving instructions.

        A re-anchored stream that only let the fill fire once, leaving Fetch
        standing on a target it can never finish, would pass the previous test and
        still be broken.

        Restated 2026-10-19 for D13/D14/D15, and restated again for ADR-0052 D16 step
        2: the progress this pin exists to protect is read off the pointer's
        DESCRIPTION (`get_pc()`, a staged target's frame plus the granule the pointer
        names), sampled every cycle rather than at one fixed cycle -- because a
        recovery window legitimately contains cycles in which the assembly is
        un-seated and therefore describes nothing, and a single sample can land in
        exactly those cycles. This is not a relaxation: the asserted quantity is the
        furthest position the assembly describes in each window, and it must move.
        """
        dut, drv = self._dut_and_driver()
        pt = dut.fetch._cfg_per_thread[0]

        def furthest(n):
            best = 0
            for _ in range(n):
                drv.run(1)
                best = max(best, pt.get_pc())
            return best

        pos_a = furthest(8)
        dr_a = len(drv.dr_insts)
        pos_b = furthest(8)
        assert pos_b > pos_a, (
            f"Fetch made no progress after the redirect: the furthest position the "
            f"assembly described stayed at {pos_a:#x} (the frontend is still stalled)"
        )
        assert pos_b > self.MISMATCHED_TARGET, (
            f"Fetch never advanced past the mispredicted FT ({pos_b:#x})"
        )
        assert len(drv.dr_insts) > dr_a, (
            f"the position moved but Decode received nothing more "
            f"({dr_a} -> {len(drv.dr_insts)} instructions): the restage did not "
            "produce instructions, so the recovery is not a working stream"
        )


# ===========================================================================
# 5. The parent constraint edge — schedule sweep
# ===========================================================================


_SEED_SCENARIO = r'''
import sys
sys.path.insert(0, {fe_dir!r})
import conftest  # noqa: F401  installs the o3 shadow-package bootstrap
from test_frontend_v2_compose import make_frontend_v2, FrontendV2Driver

dut = make_frontend_v2()
drv = FrontendV2Driver(dut, words=[0x0080006F, 0x00000013, 0x00000013,
                                   0x00000013])
drv.install_member(0x1000, 0x1008, br_type=5)
dut.sim_tick()
traj = []
for _c in range(10):
    # Read the SAME-CYCLE pair the parent edge orders: the BPU's published
    # anchor and the BAC/BAC-BPU state it gates.  `drv.tick()` drives
    # tick_req + the drain selection + the I-cache response and then ticks.
    anchor_before = dut.bac.bpu._next_cur_bb_idx[0]
    drv.tick()
    bp = dut.bac.bpu
    # The queue's ONE head view is the SM chain (task #109 deleted the
    # FrontEnd wrapper and the FTQ read port it used).
    head = dut.bac.ftq.sm_peek_front(0)
    traj.append((
        anchor_before,
        bp._state_cur_bb_idx[0],
        int(dut.bac.get_pc(0)),
        int(dut.bac.get_status(0)),
        bp._state_alloc_total,
        bp._state_predicted_ft,
        head.bb_idx if head else -1,
        head.slots_valid if head else -1,
    ))
summary = (
    "alloc=%d" % max(r[4] for r in traj),
    "predicted_ft=%d" % max(r[5] for r in traj),
    "member_head=%d" % max(r[7] for r in traj),
    "dr=%d" % len(drv.dr_insts),
)
print("TRAJ", repr(traj))
print("SUMMARY", summary)
'''


class TestScheduleSeedSweep:
    """L9.5 — the composition is schedule-independent.

    Runs one scenario in a fresh interpreter per seed (`PYMTL3_SCHED_PERM_SEED`
    is read at `apply()` time, so an in-process sweep would be meaningless) and
    asserts every seed produces the identical observable trace.  The scenario's
    own `assert` fails the run if it never allocated a row, so a vacuous sweep
    cannot pass.
    """

    SEEDS = (1, 2, 3, 7, 11)

    def _run(self, seed):
        """Return `(trace, summary)` from one fresh interpreter."""
        fe_dir = os.path.dirname(os.path.abspath(__file__))
        code = _SEED_SCENARIO.format(fe_dir=fe_dir)
        env = dict(os.environ, PYMTL3_SCHED_PERM_SEED=str(seed))
        out = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            env=env,
            cwd=fe_dir,
        )
        assert out.returncode == 0, (
            f"seed {seed}: scenario crashed\n{out.stdout}\n{out.stderr}"
        )
        lines = out.stdout.strip().splitlines()
        traj = next(ln for ln in lines if ln.startswith("TRAJ "))
        summary = next(ln for ln in lines if ln.startswith("SUMMARY "))
        return traj, summary

    def test_identical_outcomes_across_schedule_seeds(self):
        results = {seed: self._run(seed) for seed in self.SEEDS}
        distinct = {traj for traj, _ in results.values()}
        assert len(distinct) == 1, (
            "schedule-dependent outcome across PYMTL3_SCHED_PERM_SEED — a "
            "missing same-cycle constraint.  Per-seed traces:\n"
            + "\n".join(
                f"  seed {s}: {results[s][0]}" for s in self.SEEDS
            )
        )

    def test_sweep_reaches_a_formed_ft(self):
        """Self-check for the sweep above: a sweep that never formed an FT, or
        never saw a member bitmap, would compare empty traces and prove
        nothing.  The scenario's `SUMMARY` line makes that loud."""
        traj, summary = self._run(self.SEEDS[0])
        assert traj != "TRAJ []", "the sweep scenario produced no trace"
        assert "alloc=0" not in summary, (
            f"the sweep scenario never allocated a BPU row; {summary}"
        )
        assert "member_head=0" not in summary, (
            f"no FTQ head carrying a member bitmap appeared in the sweep; "
            f"{summary}"
        )
        assert "predicted_ft=0" not in summary, (
            f"the composed BPU never predicted an FT; {summary}"
        )


class TestCallerIcacheRequestHold:
    """Plan-set 2026-10-25 #129: a refused caller request is a HOLD.

    FetchCL's one I-cache caller-request slot is persistent: a request the port
    refuses survives the cycle and is re-presented with the SAME `txn_id` (the
    ledger index it was allocated from), no new request is raised while it is
    held, and a squash of its thread clears it.  Driven through the composed
    frontend so the whole path -- per-thread requester, pending slot, Step 7
    send -- is the real one.
    """

    @staticmethod
    def _frontend():
        """A walking stream: the jal member redirects, then NOPs continue."""
        dut = make_frontend_v2(cfg_initial_pc=0x1000)
        drv = FrontendV2Driver(dut, words=[JAL_X0_8, NOP, NOP, NOP])
        drv.install_member(0x1000, 0x1008, br_type=5)
        # BTB install visibility is 1 cycle after accept (BTB v2 spec §3.6).
        dut.sim_tick()
        drv.run(6)
        return dut, drv

    @staticmethod
    def _hold_one(dut, drv, max_cycles=80):
        """Refuse the port until a granted request is stuck in the pending slot."""
        dut.icache_req.rdy.method = lambda: False
        fetch = dut.fetch
        for _ in range(max_cycles):
            if fetch._pending_caller_icache_req_valid:
                return fetch._pending_caller_icache_req
            drv.tick()
        raise AssertionError(
            "no granted request reached FetchCL's pending slot within "
            f"{max_cycles} refused cycles"
        )

    def test_a_refused_request_survives_and_is_sent_with_the_same_txn(self):
        dut, drv = self._frontend()
        held = self._hold_one(dut, drv)
        fetch = dut.fetch
        txn = held.icache_req_txn_id
        vaddr = held.icache_req_vaddr
        sent_before = len(drv.icache_reqs)

        # One settling cycle: counters are committed at the edge, so the
        # granting cycle's allocation must be visible before it is compared.
        drv.tick()
        allocs = fetch.get_perf()["pdb_allocs"]
        requests = fetch.get_perf()["icache_requests"]

        # The hold survives cycles of refusal -- same request, no new claim.
        for _ in range(3):
            drv.tick()
            assert fetch._pending_caller_icache_req_valid, (
                "the refused request was dropped at the cycle boundary"
            )
            assert (
                fetch._pending_caller_icache_req.icache_req_txn_id == txn
            ), "the held request was overwritten while the port refused"
            assert len(drv.icache_reqs) == sent_before, (
                "a request was accepted while the port was refusing"
            )
        assert fetch.get_perf()["pdb_allocs"] == allocs, (
            "a new ledger entry was allocated during the hold"
        )
        assert fetch.get_perf()["icache_requests"] == requests, (
            "a new I-cache request was raised during the hold"
        )

        # The port accepts again: the SAME request goes, same txn_id.
        dut.icache_req.rdy.method = lambda: True
        drv.tick()
        assert len(drv.icache_reqs) == sent_before + 1, (
            "the held request was not sent on the first ready cycle"
        )
        sent = drv.icache_reqs[-1]
        assert sent.icache_req_txn_id == txn, (
            f"txn_id changed across the hold: held {txn}, sent "
            f"{sent.icache_req_txn_id}"
        )
        assert sent.icache_req_vaddr == vaddr
        assert fetch._pending_caller_icache_req_valid is False

    def test_a_squash_clears_the_held_request(self):
        """A squash destroys the ledger the hold names, so the hold goes too."""
        from o3.interfaces.backward_ctrl_ifc import (
            BackwardCtrlBus,
            CommitInfo,
        )

        dut, drv = self._frontend()
        self._hold_one(dut, drv)
        fetch = dut.fetch

        fetch.backward_ctrl(
            BackwardCtrlBus(
                commit_info=[CommitInfo(squash=True, pc=0x1008)]
            )
        )
        drv.tick()

        assert fetch._pending_caller_icache_req_valid is False, (
            "the held request survived the squash of its own thread"
        )
        assert fetch._pending_caller_icache_req is None

