#!/usr/bin/env python3
"""absorb_slide_fixture.py - scripted-stream fixture for the
Q-B NOP-slide absorption class in the cosim checker
(2026-12-18; act4_fails_diagnosis.md section 2.3, Q-B ruling).

ACT4 I-jal-00 fails at commit 637 with absorb-runaway: Spike's
stream falls through a 4,077-record slide of genuine ADR-0012
NOPs (addi x0,x0,0 padding between the test's code blocks,
0x8001404c -> 0x80018000) that the CL dropped at decode, and
the general guard max_absorb=4000 trips first.  D11's guard
exists so a lost CL commit can never be laundered as a dropped
NOP, so the bound cannot simply be raised: the Q-B fix gives
a pc-monotonic slide — every record eligible under the
standing ADR-0012 predicate AND each record's pc the previous
record's fall-through npc — its own bound,
CosimConfig.max_absorb_slide, while every non-slide episode
keeps the general max_absorb over the episode total.  A run
that breaks monotonicity mid-way falls back to the general
accounting for the whole episode; it does not keep slide
accounting.

The fixture scripts Spike-side step records through the real
CosimDriver.on_commit absorption loop (step 3).  Only the
stages downstream of absorption (the field compare, the store
lanes) are stubbed — they are not what is under test — and the
CL side is a single scripted commit record per scenario:

  A  a slide longer than max_absorb (5,000 records) absorbs
     and the compare completes.
  B  a slide longer than max_absorb_slide (8,300 records)
     still trips absorb-runaway, at the slide bound.
  C  a run that breaks pc-monotonicity mid-way (at record
     3,001 of 4,500) falls back to general accounting and
     trips absorb-runaway at max_absorb over the episode
     total — the slide records do not keep their accounting.
  D  a run containing a non-eligible record is not a slide:
     a not-taken beq x0, x0 inside an otherwise monotonic NOP
     run raises absorbed-record-not-ADR0012-class.  (This
     scenario originally probed with a c.lui x0 record, on the
     premise that c.lui x0 was non-eligible; the Q-C ruling
     inverted that premise -- c.lui x0 is eligible now, see F
     and G -- so the probe is a branch, whose non-eligibility
     does not depend on the len-2 table: the ADR-0012
     predicate excludes branches outright.)
  F  Q-C positive coverage: c.lui x0 is eligible (any nzimm)
     and absorbs standalone on the general path; a c.lui with
     rd!=x0 is NOT eligible -- it is compared, never absorbed.
  G  Q-C inside a slide: a c.lui x0 record inside a
     pc-monotonic slide absorbs as part of the slide (the
     chain is npc-based and length-agnostic), carrying the
     episode past max_absorb.
  E  the D11 negative control: a genuinely lost commit (a
     Spike record with a real register write) followed by a
     long eligible slide is still caught at the lost record
     itself — absorbed-record-not-NOP, with nothing absorbed
     before it.  The slide class cannot launder it.

Exit 0 and prints ABSORB SLIDE FIXTURE GREEN on success;
failures print FIXTURE FAIL lines and exit 1.
"""

import os
import sys
from types import SimpleNamespace

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import cosim  # noqa: E402
from cosim import CosimConfig, CosimDriver, CosimMismatch  # noqa: E402

_FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print(f"FIXTURE PASS {name}")
    else:
        print(f"FIXTURE FAIL {name} {detail}")
        _FAILURES.append(name)


NOP = 0x13  # addi x0, x0, 0 — the canonical ADR-0012 NOP
BASE = 0x80000000


class _Step:
    """A scripted Spike StepRecord (only the fields the
    absorption loop and the report builder read)."""

    def __init__(self, pc, insn_bits=NOP, insn_len=4, npc=None,
                 reg_writes=(), trapped=False):
        self.valid = True
        self.pc = pc
        self.npc = pc + insn_len if npc is None else npc
        self.insn_bits = insn_bits
        self.insn_len = insn_len
        self.priv = 3
        self.retired = True
        self.trapped = trapped
        self.absorbed = 0
        self.reg_writes = list(reg_writes)
        self.mem_writes = []
        self.mem_reads = []

    def __repr__(self):
        return (f"<StepRecord valid pc=0x{self.pc:x} "
                f"insn=0x{self.insn_bits:x} len={self.insn_len}>")


class _FakeSpike:
    def __init__(self, steps):
        self._steps = list(steps)

    def step_one(self):
        if self._steps:
            return self._steps.pop(0)
        r = _Step(0)
        r.valid = False
        return r

    def halted(self):
        return True

    def exit_code(self):
        return 0

    def pc(self):
        return 0


class _Rec:
    """A scripted CL commit record: on_commit's absorption
    loop reads only .pc (and .is_sc at step 2).  The M15 arm at
    step (2b) also reads the record's counter face (.trapped,
    .encoding, .insn_len, .reg_writes); the stub carries them
    with non-counter values (a plain addi NOP), so nothing arms."""

    is_sc = False
    trapped = False

    def __init__(self, pc):
        self.pc = pc
        self.encoding = NOP
        self.insn_len = 4
        self.reg_writes = []

    def line(self):
        return f"CL cmt pc=0x{self.pc:x} (absorb-slide fixture)"


class _SlideDriver(CosimDriver):
    """The real driver with the post-absorption stages stubbed:
    the field compare and the store-lane machinery are not what
    this fixture tests; the absorption loop (step 3) runs
    verbatim."""

    def compare(self, rec, r):
        return []

    def _spike_mem_writes(self, rec_idx, r, absorbed):
        pass

    def match_stores(self, strict):
        pass


_MODS = {
    "EXCLUDED_CSR_NUMS": frozenset(),
    "MISCREG_PRV_KEY": 0x80000001,
    "norm_pa": lambda a: int(a) & 0xFFFFFFFF,
}


def _driver(steps):
    cfg = CosimConfig(elf="absorb-slide-fixture",
                      name="absorb-slide-fixture", quiet=True)
    drv = _SlideDriver(cfg, _MODS, None)
    drv.spk = _FakeSpike(steps)
    return drv


def _slide(n, base=BASE):
    """n consecutive fall-through NOP records from base."""
    return [_Step(base + 4 * i) for i in range(n)]


def _run(steps, target_pc):
    """Feed one CL commit at target_pc; return (driver, exc)."""
    drv = _driver(steps)
    exc = None
    try:
        drv.on_commit(_Rec(target_pc))
    except CosimMismatch as e:
        exc = e
    return drv, exc


def _first_field(drv):
    if drv.res.mismatches:
        return drv.res.mismatches[0].field, drv.res.mismatches[0].cl
    return "", ""


def scenario_a():
    # 5,000-record slide (> max_absorb=4000, < max_absorb_slide),
    # then the target record.  The compare must complete.
    target = BASE + 4 * 5000
    drv, exc = _run(_slide(5000) + [_Step(target)], target)
    check("A slide>max_absorb completes", exc is None,
          f"exc={exc!r}")
    check("A absorbed count", drv.res.absorbed_nop == 5000,
          f"absorbed_nop={drv.res.absorbed_nop}")
    check("A commit compared", drv.res.commits_compared == 1,
          f"commits_compared={drv.res.commits_compared}")


def scenario_b():
    # 8,300-record slide (> max_absorb_slide=8192): still a
    # runaway, at the slide bound — the bound is a bound.
    target = BASE + 4 * 8300
    drv, exc = _run(_slide(8300) + [_Step(target)], target)
    field, cl = _first_field(drv)
    check("B slide>slide-bound trips", exc is not None
          and field == "absorb-runaway", f"field={field!r}")
    check("B trips at the slide bound", "8192" in cl, f"cl={cl!r}")
    check("B absorbed up to the bound", drv.res.absorbed_nop == 8193,
          f"absorbed_nop={drv.res.absorbed_nop}")


def scenario_c():
    # 3,000 monotonic NOPs, then a record whose pc is NOT the
    # previous record's npc (still an eligible fall-through
    # NOP), then monotonic NOPs again: the episode falls back
    # to general accounting and trips at max_absorb over the
    # episode total (record 4,001).
    steps = _slide(3000)
    broken = BASE + 0x100000
    steps.append(_Step(broken))
    steps += _slide(1499, base=broken + 4)
    target = broken + 4 * 1500
    drv, exc = _run(steps + [_Step(target)], target)
    field, cl = _first_field(drv)
    check("C broken slide trips", exc is not None
          and field == "absorb-runaway", f"field={field!r}")
    check("C trips at the general bound", "4000" in cl
          and "8192" not in cl, f"cl={cl!r}")
    check("C absorbed up to the general bound",
          drv.res.absorbed_nop == 4001,
          f"absorbed_nop={drv.res.absorbed_nop}")


def scenario_d():
    # 100 monotonic NOPs, then a not-taken beq x0, x0
    # (0x00000063, len 4) at the chain's next pc: nop_like
    # passes (no writes, fall-through npc) but a branch is
    # outside the ADR-0012 predicate -- the CL does NOT drop
    # branches -- so it is not absorbed: a slide does not
    # widen eligibility.  (Q-C reconciliation: the original
    # probe record here was c.lui x0, non-eligible at the
    # time; Q-C made c.lui x0 eligible, so the probe is now
    # a record whose non-eligibility is table-independent.)
    steps = _slide(100)
    beq_pc = BASE + 4 * 100
    steps.append(_Step(beq_pc, insn_bits=0x00000063, insn_len=4))
    drv, exc = _run(steps + [_Step(beq_pc + 4)], beq_pc + 4)
    field, _cl = _first_field(drv)
    check("D non-eligible record not absorbed", exc is not None
          and field == "absorbed-record-not-ADR0012-class",
          f"field={field!r}")
    check("D slide prefix absorbed", drv.res.absorbed_nop == 100,
          f"absorbed_nop={drv.res.absorbed_nop}")


def scenario_f():
    # Q-C positive coverage, standalone (general path).
    # (1) the predicate itself: c.lui x0 eligible at any
    #     nzimm; c.lui with rd!=x0 not eligible.
    check("F c.lui x0 eligible",
          cosim.adr0012_nop_eligible(0x7001, 2))
    check("F c.lui x0 nzimm eligible",
          cosim.adr0012_nop_eligible(0x707D, 2))
    check("F c.lui rd!=x0 not eligible",
          not cosim.adr0012_nop_eligible(0x6281, 2))
    # (2) a short run of c.lui x0 records absorbs standalone
    #     and the compare completes.
    steps = []
    pc = BASE
    for _ in range(3):
        steps.append(_Step(pc, insn_bits=0x7001, insn_len=2))
        pc += 2
    drv, exc = _run(steps + [_Step(pc)], pc)
    check("F c.lui x0 absorbs standalone", exc is None,
          f"exc={exc!r}")
    check("F standalone absorbed count", drv.res.absorbed_nop == 3,
          f"absorbed_nop={drv.res.absorbed_nop}")
    check("F standalone commit compared",
          drv.res.commits_compared == 1,
          f"commits_compared={drv.res.commits_compared}")
    # (3) a c.lui with rd!=x0 is COMPARED, never absorbed:
    #     placed at the target pc with its register write
    #     scripted, it must reach the compare stage.
    lui5 = _Step(BASE, insn_bits=0x6281, insn_len=2,
                 reg_writes=[SimpleNamespace(kind=cosim.REG_INT,
                                             num=5, val=0)])
    drv, exc = _run([lui5], BASE)
    check("F c.lui rd!=x0 compared", exc is None
          and drv.res.commits_compared == 1,
          f"exc={exc!r} commits={drv.res.commits_compared}")
    check("F c.lui rd!=x0 not absorbed",
          drv.res.absorbed_nop == 0,
          f"absorbed_nop={drv.res.absorbed_nop}")


def scenario_g():
    # Q-C inside a slide: 3,000 NOPs, a c.lui x0 at the
    # chain's next pc (len 2), then NOPs resuming at its npc:
    # 5,001 absorbed in total, past max_absorb -- completing
    # only if the len-2 record keeps the slide chain.
    steps = _slide(3000)
    lui_pc = BASE + 4 * 3000
    steps.append(_Step(lui_pc, insn_bits=0x7001, insn_len=2))
    steps += _slide(2000, base=lui_pc + 2)
    target = lui_pc + 2 + 4 * 2000
    drv, exc = _run(steps + [_Step(target)], target)
    check("G c.lui inside slide completes", exc is None,
          f"exc={exc!r}")
    check("G slide absorbed count", drv.res.absorbed_nop == 5001,
          f"absorbed_nop={drv.res.absorbed_nop}")
    check("G commit compared", drv.res.commits_compared == 1,
          f"commits_compared={drv.res.commits_compared}")


def scenario_e():
    # The D11 negative control: a genuinely lost commit — a
    # Spike record with a real register write (addi x5, x5, 1)
    # — followed by a 5,000-record eligible slide and the
    # target.  The failure must fire at the lost record itself,
    # before anything is absorbed.
    lost = _Step(BASE, insn_bits=0x00128293,
                 reg_writes=[SimpleNamespace(kind=cosim.REG_INT,
                                             num=5, val=1)])
    steps = [lost] + _slide(5000, base=BASE + 4)
    target = BASE + 4 * 5001
    drv, exc = _run(steps + [_Step(target)], target)
    field, _cl = _first_field(drv)
    check("E lost commit caught", exc is not None
          and field == "absorbed-record-not-NOP", f"field={field!r}")
    check("E nothing absorbed before it", drv.res.absorbed_nop == 0,
          f"absorbed_nop={drv.res.absorbed_nop}")


def main():
    for fn in (scenario_a, scenario_b, scenario_c, scenario_d,
               scenario_e, scenario_f, scenario_g):
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - report, don't die
            check(fn.__name__, False,
                  f"unexpected {type(e).__name__}: {e}")
    if _FAILURES:
        print(f"ABSORB SLIDE FIXTURE: {len(_FAILURES)} FAILURES")
        return 1
    print("ABSORB SLIDE FIXTURE GREEN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
