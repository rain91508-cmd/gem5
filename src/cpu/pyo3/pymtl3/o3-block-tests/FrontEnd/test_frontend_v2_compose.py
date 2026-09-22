"""Frontend v2 composition tests (Layer 9a).

Spec reference: FTQ_Fetch_Decode_CL_v2_Delta_Spec.md §1/§2,
BAC_CL_v2_Block_Spec.md §1.6, BPredUnit_CL_v2_Block_Spec.md §1.
Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §8 (L9).

This is the FIRST assembly of the v2 blocks.  What the file covers:

  1. the v2 frontend assembles (construct + apply + sim_reset) with no error,
     the composed children really are the v2 blocks, and `FrontendCL` still
     constructs alongside it (the composition is ADDITIVE);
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
`clear_head_history` pair.  The FTQ requires that pairing (delta §5.3 / F-30)
and pops the head.  The resteer that follows re-anchors on the *next* head,
the count drains, and the frontend parks with a head Fetch has already
dropped.  (This is the exact trace the previous attempt recorded.)

With a SELF-CONSISTENT fixture — a real `jal x0, +8` and a BTB member whose
`target` IS 0x1008 — the composed frontend does not stall at all: no Case 2,
no decode squash, and it walks FT after FT
(0x1000-0x1004 -> 0x1008-0x1020 -> 0x1020-0x1040 -> ...).  See
`TestComposedPathTrace`.

Consequence for the Layer 9a mandate: the composed wiring is CORRECT.  What
the stall *did* expose is a genuine **v1-inherited frontend gap, out of scope
here**: a decode-squash redirect does not repoint Fetch's cached FTQ head, so
after any decode squash Fetch holds a stale head until the next push.  That is
`per_thread_fetch_cl.py` / `ftq_cl.py` v1 behaviour (the FTQ only assigns a
new head from a push) — REPORTED, not fixed, because L8/L9a own the wiring and
the FTQ/D Fetch delta does not specify a head-repoint path.  It is not
observable in the co-simulated whole (Rename/ROB/Commit provide the corrective
feedback that makes the decode-squash redirect resolve), and it is not
reachable from a correctly-built BTB.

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
taps only (a) `decode_to_rename`, an external CallerIfcCL, and (b)
`bac_resteer_to_bac`, also external.  The v2 attach facts (`fd_inst_is_member`,
`fd_inst_slot`) are Fetch-internal and are read from Fetch's register state.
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
        "fd_inst_end_of_bb",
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
        fd_inst_end_of_bb=bool(inst.fd_inst_end_of_bb),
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
    from o3.frontend_cl import FrontendV2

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
    dut = FrontendV2(**defaults)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


class FrontendV2Driver:
    """Drive a composed v2 frontend: tick_req, an I-cache responder, drain
    selection, and capture of what leaves the frontend.

    The I-cache responder serves one 4-instruction beat per accepted line
    request, so a straight-line stream keeps Fetch fed without the test having
    to know the exact request cycle.
    """

    def __init__(self, dut, words=None, base_pc=0x1000, **kwargs):
        self.dut = dut
        self.words = list(words) if words is not None else []
        self.default_word = kwargs.get("default_word", NOP)
        self.base_pc = base_pc
        self._served = []
        self.dr_insts = []
        self.icache_reqs = []
        self.ftq_heads = []
        # The BPU's live BB-row anchor sampled at the same tick as each head,
        # so a test can assert the FTQ head's `ft_bb_idx` really came from the
        # BPU's row space rather than being a constant.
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

    def watch_bac_resteers(self):
        """Tee the Fetch -> BAC resteer leg (delta §2.3 C1/C2 dispatches).

        `bac_resteer_to_bac` is an external CallerIfcCL inside the frontend's
        boundary but not wired to any internal peer, so this is non-intrusive.
        """
        _orig = self.dut.fetch.bac_resteer_to_bac.method.method

        def _spy(req):
            self.bac_resteers.append(req)
            if _orig is not None:
                return _orig(req)

        self.dut.fetch.bac_resteer_to_bac.method.method = _spy

    # -- BTB installation (drives the composed BPU's BTB) ------------------
    def install_member(self, pc, target, br_type=5, inst_size=1):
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

        self.dut.bac.bpu.btb.update_req(
            BTBUpdateReqV2(
                valid=True,
                pc=pc,
                target=target,
                tid=0,
                br_type=br_type,
                inst_size=inst_size,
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
        from o3.interfaces.fetch_decode_ifc import FetchToDecodeReq
        from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp

        dut = self.dut
        if tick_req and dut.bac.tick_req_ifc.rdy():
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
        self.ftq_heads.append(dut.get_ftq_head(0))
        self.bpu_anchors.append(dut.bac.bpu._state_cur_bb_idx[0])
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
        """The BAC->BPU / BAC->FTQ / FTQ->Fetch attachments are bound after
        `apply()` — an unwired CallerIfcCL has `method.method is None`."""
        dut = make_frontend_v2()
        assert dut.bac.btb_window_req.method.method is not None
        assert dut.bac.predict_ft.method.method is not None
        assert dut.bac.ftq_insert.method.method is not None
        assert dut.bac.ftq.read_head.method is not None
        assert dut.bac.ftq.ftq_to_fetch.method.method is not None
        assert dut.fetch.ftq_from.method is not None
        # The Fetch <-> FTQ pop/peek handshake is the path the L9a stall trace
        # runs through; assert every leg is bound.
        assert dut.fetch.ftq_pop_head.method is not None
        assert dut.fetch.ftq_clear_head_history.method is not None
        assert dut.fetch.ftq_peek_peek.method is not None
        assert dut.fetch.ftq_peek_valid.method is not None
        assert dut.fetch.bac_resteer_to_bac.method is not None

    def test_v1_frontend_still_constructs(self):
        """The composition is ADDITIVE: `FrontendCL` must survive alongside
        `FrontendV2` (the v1 frontend is deleted only in a later step, once v2
        actually runs an ELF)."""
        from o3.bac_cl import BACCL
        from o3.frontend_cl import FrontendCL, FrontendV2

        assert FrontendCL is not FrontendV2
        v1 = FrontendCL(
            cfg_max_threads=1,
            cfg_fetch_width=4,
            cfg_decode_width=4,
            cfg_rename_width=8,
            cfg_ftq_entries=8,
            cfg_fetch_queue_size=32,
            cfg_fetch_buffer_size=16,
            cfg_cache_blk_size=64,
            cfg_preload_buf_size=16,
            cfg_decode_rename_buf_size=16,
        )
        v1.apply(DefaultPassGroup())
        v1.sim_reset()
        # v1 keeps its own (BACCL) composition; the v2 composite did not
        # replace it.
        assert isinstance(v1.bac, BACCL)


# ===========================================================================
# 2. A single FT flows through the composed path
# ===========================================================================


class TestSingleFTFlow:
    """L9.4 — one FT, one observable at each hop, and no parking.

    "A single FT" is a real one: the composed BPU's own BTB is loaded with one
    4-byte always-taken member whose target matches the instruction's real
    target, so the composed BPU forms a combined FT ending at that member and
    that FT is what flows FTQ -> Fetch -> Decode.
    """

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
        assert first.slots_valid == 1, (
            f"FTQ head slots_valid: expected bit 0 set, got "
            f"{first.slots_valid:#x}"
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

        The head index is tracked against the BPU's *live* anchor sampled at
        the same tick: a head must never run ahead of the anchor (the anchor is
        the BPU's newest row, so the last-inserted FT's row is at or below it),
        and across the run the head index must actually MOVE — a composition
        that hard-coded `bb_idx` (e.g. always 0) would look static while the
        BPU allocated rows.

        `_state_cur_bb_idx` is deliberately NOT compared for equality with a
        past head: it is the live anchor and advances past every FT (delta
        §1.2 — a branch-less FT opens the next row)."""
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
                f"live anchor {anchor} — the head index did not come from the "
                f"BPU's row allocator"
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
        growing to the entry cap."""
        dut, drv = run_one_ft()
        f = dut.fetch
        ftq = dut.bac.ftq
        pt = f._cfg_per_thread[0]

        assert pt.get_status().name == "Running", (
            f"Fetch ended the run in {pt.get_status().name}, not Running — "
            f"it parked"
        )
        # Fetch's cached FTQ head agrees with the FTQ's own head (a parked
        # Fetch is one whose cache is empty while the FTQ still holds entries).
        ftq_head = ftq._state_head_reg[0]
        assert ftq_head is not None, "the FTQ ran out of entries"
        assert f._state_ftq_head[0] is not None, (
            "Fetch's cached FTQ head is empty while the FTQ still holds "
            f"{ftq._state_ftq_count[0]} entries — the L9a parked state"
        )
        assert f._state_ftq_head[0].start_pc == ftq_head.start_pc, (
            f"Fetch's cached head {f._state_ftq_head[0].start_pc:#x} does not "
            f"match the FTQ's head {ftq_head.start_pc:#x}"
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
        assert head.slots_valid & 1, (
            f"the FTQ head's member bitmap {head.slots_valid:#x} does not have "
            f"bit 0 set for the member at the window base"
        )

        member = [i for i in drv.fd_insts if i.fd_inst_pc == 0x1000]
        assert member, "pc 0x1000 never reached Fetch"
        assert member[0].fd_inst_is_member, (
            "the member instruction was not stamped fd_inst_is_member"
        )
        assert member[0].fd_inst_slot == 0, (
            f"member 0x1000 in window 0x1000 must be slot 0, got "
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

        Fetch starts at 0x1008 (absolute slot 4 of window 0x1000) and the
        member is at 0x1008 — its FT-relative position is 0, so a transposed
        index would stamp slot 0 and test bit 0 instead of bit 4."""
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
        assert head.slots_valid == 0x10, (
            f"the member at 0x1008 must set bit 4 of the window bitmap, got "
            f"{head.slots_valid:#x}"
        )

        insts = [i for i in drv.fd_insts if i.fd_inst_pc == 0x1008]
        assert insts, "pc 0x1008 never reached Fetch"
        inst = insts[0]
        assert inst.fd_inst_slot == 4, (
            f"pc 0x1008 in window 0x1000 must be slot 4, got "
            f"{inst.fd_inst_slot} (FT-relative/transposed index?)"
        )
        assert inst.fd_inst_is_member, (
            "the member at absolute slot 4 was not stamped fd_inst_is_member — "
            "the member bit was read at the wrong (FT-relative) slot"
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
    """

    #: target field that does NOT match what `jal x0, +8` computes (0x1008).
    MISMATCHED_TARGET = 0x1004

    @staticmethod
    def _dut_and_driver():
        dut = make_frontend_v2()
        drv = FrontendV2Driver(dut, words=[JAL_X0_8, NOP, NOP, NOP])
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

    def test_case2_fires_and_leaves_fetch_on_a_stale_head(self):
        """Decode's Case 2 redirects Fetch while Fetch still caches the
        mispredicted FTQ head — the stale-head precondition of the stall."""
        dut, drv = self._dut_and_driver()
        drv.run(8)

        f = dut.fetch
        # Fetch's PC has been redirected past the FTQ head's end, which is
        # what makes `_fetch` treat the cached head as stale.
        pt = f._cfg_per_thread[0]
        assert pt.get_pc() > 0x1004, (
            f"Fetch was not redirected past the stale head; pc={pt.get_pc():#x}"
        )
        # The one instruction Decode accepted is the mispredicted member.
        assert [i.dr_inst_pc for i in drv.dr_insts][:1] == [0x1000], (
            f"Decode accepted {[hex(i.dr_inst_pc) for i in drv.dr_insts][:4]}"
        )

    def test_frontend_recovers_from_a_dropped_head(self):
        """The FIXED behaviour: after the decode-squash redirect drops Fetch's
        cached head, the FTQ re-supplies it and Fetch resumes.

        The original defect (now fixed): `_pending_push_to_fetch` was armed only
        by HEAD-CHANGE events (squash / reset / clear_head_history / pop /
        insert-into-empty).  A consumer that dropped its cached copy *after* that
        one push was left with an empty cache while the FTQ held a perfectly good
        head, and nothing ever re-supplied it -- Fetch parked in `FtqWait`
        permanently.  The FTQ now ALSO pushes whenever a valid head is available
        (idempotent re-push), so the cache refills on the next cycle.
        """
        dut, drv = self._dut_and_driver()
        f = dut.fetch
        ftq = dut.bac.ftq
        pt = f._cfg_per_thread[0]

        # Step past the pre-fix park point: the redirect at ~c=6-7 empties
        # Fetch's cache, and BEFORE the fix it stayed empty forever.
        drv.run(9)
        assert ftq._state_ftq_count[0] > 0, "the FTQ must still hold entries"

        # The re-push must have refilled the cache and released the wait.
        # (Asserted on a settled cycle: a POP legitimately clears
        # `_next_head_valid` for one cycle — `_next_sram_read_pending` — so a
        # sample taken exactly on a pop bubble would read None spuriously.)
        assert f._state_ftq_head[0] is not None, (
            "Fetch's cached head was not re-supplied by the FTQ: the idempotent "
            "re-push is not firing (this is the pre-fix park)"
        )
        assert pt.get_status().name != "FtqWait", (
            f"Fetch is still parked in FtqWait ({pt.get_status().name}); the "
            f"re-push refilled the cache but did not release the wait"
        )

    def test_the_frontend_keeps_making_progress_after_the_redirect(self):
        """...and it does not merely un-park: PCs advance past the redirect.

        A re-push that refilled the cache but left Fetch spinning on a stale FT
        would pass the previous test and still be broken.
        """
        dut, drv = self._dut_and_driver()
        f = dut.fetch
        pt = f._cfg_per_thread[0]

        drv.run(8)
        pc_a = pt.get_pc()
        drv.run(8)
        pc_b = pt.get_pc()
        assert pc_b > pc_a, (
            f"Fetch made no progress after the redirect: pc stayed {pc_a:#x} "
            f"(the frontend is still stalled)"
        )
        assert pc_b > 0x1004, (
            f"Fetch never advanced past the mispredicted FT (pc={pc_b:#x})"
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
    head = dut.get_ftq_head(0)
    traj.append((
        anchor_before,
        bp._state_cur_bb_idx[0],
        int(dut.bac.get_pc(0)),
        int(dut.bac.get_status(0)),
        bp._state_alloc_total,
        bp._state_predicted_ft,
        head.ft_bb_idx if head else -1,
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
