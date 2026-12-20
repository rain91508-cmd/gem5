#!/usr/bin/env python3
"""counter_taint_fixture.py - scripted-stream fixture for the
M14 counter-derived int-write excuse in the cosim checker
(2026-12-19; act4_zicntr_pricing.md option (a-full), ruled
2026-12-19).

ACT4 Zicntr-csrrs-00 / -csrrc-00 mismatch at commit 174 in both
DUTs: `csrrs x15, cycle, x0` writes CL 0x218 vs Spike 0xad.  The
two cycle counters are free-running, read-only (unanchorable),
and count different quantities, so the read value can never
agree — and neither can the values the program derives from it
(the test's delay chain of addi on the read value, the second
read, the sub delta).  M1 already drops counter CSRs from the
CSR-write compare; M14 covers the value after it lands in a
general register: a per-run TAINT SHADOW (a counter read taints
its rd; an int write whose decoded value-sources include a
tainted register taints its rd; any other int write clears it),
and at the register compare a VALUE diff on a tainted register
is suppressed and counted — while a PRESENCE diff still raises,
the excuse requires Spike's record at the same commit to carry
the identical insn encoding, and stores are never excused
(fail-closed: the lane compare is untouched by the taint).

The fixture scripts CL/Spike record pairs through the real
CosimDriver.on_commit (absorption + compare + store lanes all
run verbatim; nothing downstream is stubbed — the scripted
records simply carry no stores except in scenario I, which
scripts both lane streams).  Scenarios:

  A  a direct counter read's value diff is excused (counted).
  B  the Zicntr anatomy: read, addi delay chain, second read,
     sub delta — every derived value diff excused; the final
     slti boolean AGREES on both sides and consumes no excuse.
  C  a PRESENCE diff on a tainted register still raises (the
     register is written by the CL, not written by Spike).
  D  a value diff on a never-tainted register still raises.
  E  a clean overwrite re-arms the compare: a later wrong write
     to the same register raises.
  F  Spike-insn mismatch at the commit (control-flow
     divergence): the encoding diff raises AND the tainted
     value diff is NOT excused.
  G  a non-counter CSR read (mstatus) is not excused.
  H  a load clears the taint (its value is memory-sourced, per
     the priced rule): a differing loaded value raises — a
     program that loads through a counter-derived address
     surfaces loudly, it is not excused.
  I  a counter-derived STORE is still compared: the lane
     compare raises on the differing store data (fail-closed),
     and the store consumes no excuse.
  J  compressed derivation: c.mv from a tainted register
     taints its rd (the 16-bit source decode).
  K  decoder unit checks: counter_read_rd / int_value_sources
     on the forms the shadow relies on.

M15 (counter back-annotation, landed with the fork binding patch)
arms the CL record's own rd value when a record is a counter read
and applies it to Spike via set_counter immediately before the
step whose pre-step pc is the record's pc.  Scenarios:

  L  an annotated read: set_counter fires with the exact (csr,
     value) before the matching step; the values then agree, so
     M14 consumes no excuse.
  M  an absorbed NOP step first does NOT consume the arm: the
     set lands after the absorbed step, before the matching one.
  N  a counter read that TRAPS arms nothing (no rd write exists);
     the trap compares clean and Spike is never written.
  O  an rd=x0 counter read arms nothing.
  P  csrrw on minstret arms the OLD value (its rd write); Spike
     reads it, then performs its own write.
  Q  a non-counter CSR read arms nothing (and still raises on a
     value diff, as in G).
  R  a time read annotates through CSR 0xC01 and mip (0x344) is
     stable across the application (fake side; the mechanical
     closure against the real binding is S).
  S  bare-binding smoke against the real pyspike_cosim: the
     set_counter surface exists, time/cycle values round-trip
     through get_csr, and mip is unchanged across a time sync
     (the STCE residual, closed mechanically).

Exit 0 and prints COUNTER TAINT FIXTURE GREEN on success;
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


BASE = 0x80000000

# Encodings (hand-assembled; the csrrs is the Zicntr pair's own).
CSRRS_CYCLE_X15 = 0xC00027F3  # csrrs x15, cycle, x0
CSRRS_TIME_X15 = 0xC01027F3  # csrrs x15, time, x0
CSRRS_CYCLE_X16 = 0xC0002873  # csrrs x16, cycle, x0
CSRRS_MSTATUS_X18 = 0x30002973  # csrrs x18, mstatus, x0
ADDI_X15_X15_1 = 0x00178793  # addi x15, x15, 1
ADDI_X16_X15_1 = 0x00178813  # addi x16, x15, 1
SUB_X17_X16_X15 = 0x40F808B3  # sub x17, x16, x15
SLTI_X18_X17_256 = 0x1008A913  # slti x18, x17, 256
ADDI_X15_X0_7 = 0x00700793  # addi x15, x0, 7 (clean overwrite)
ADDI_X15_X15_1B = ADDI_X15_X15_1
LD_X19_0_X15 = 0x0007B983  # ld x19, 0(x15)
SD_X15_0_X10 = 0x00F53023  # sd x15, 0(x10)
C_MV_X16_X15 = 0x883E  # c.mv x16, x15 (len 2)
CSRRS_CYCLE_X0 = 0xC0002073  # csrrs x0, cycle, x0
CSRRW_MINSTRET_X15_X16 = 0xB02817F3  # csrrw x15, minstret, x16
ADDI_X0_X0_0 = 0x00000013  # addi x0, x0, 0 (absorbable NOP)


class _Step:
    """A scripted Spike StepRecord (the fields on_commit,
    compare, the store lanes and the report builder read)."""

    def __init__(self, pc, insn_bits, insn_len=4, reg_writes=(),
                 mem_writes=(), trapped=False, cause=0, tval=0,
                 tval2=0, tinst=0):
        self.valid = True
        self.pc = pc
        self.npc = pc + insn_len
        self.insn_bits = insn_bits
        self.insn_len = insn_len
        self.priv = 3
        self.retired = not trapped
        self.trapped = trapped
        self.cause = cause
        self.tval = tval
        self.tval2 = tval2
        self.tinst = tinst
        self.absorbed = 0
        self.reg_writes = list(reg_writes)
        self.mem_writes = list(mem_writes)
        self.mem_reads = []

    def __repr__(self):
        return (f"<StepRecord valid pc=0x{self.pc:x} "
                f"insn=0x{self.insn_bits:x} len={self.insn_len}>")


def _sw(num, val):
    return SimpleNamespace(kind=cosim.REG_INT, num=num, val=val,
                           val_hi=0)


class _FakeSpike:
    def __init__(self, steps):
        self._steps = list(steps)
        # M15: every set_counter application, and an event log of
        # ("step", pc) / ("set", csr, val) in call order, so a
        # scenario can assert WHERE an application landed relative
        # to the steps.
        self.counter_sets = []
        self.events = []
        self._mip = 0

    def step_one(self):
        if self._steps:
            r = self._steps.pop(0)
            self.events.append(("step", r.pc))
            return r
        r = _Step(0, 0)
        r.valid = False
        return r

    def halted(self):
        return True

    def exit_code(self):
        return 0

    def pc(self):
        # The real binding's pc() is the next instruction Spike
        # will retire; the fake peeks at its scripted head.
        return self._steps[0].pc if self._steps else 0

    def set_counter(self, csr, val):
        self.counter_sets.append((csr, val))
        self.events.append(("set", csr, val))

    def get_csr(self, num):
        return self._mip if num == 0x344 else 0


class _W:
    """A scripted CL register write (CLRegWrite's compared face)."""

    def __init__(self, num, value):
        self.reg_class = cosim.REG_INT
        self.arch_num = num
        self.value = value


class _Rec:
    """A scripted CL commit record (CLCommitRecord's compared
    face: the fields on_commit and compare read)."""

    is_sc = False
    sc_success = None
    trapped = False
    cause = 0
    tval = 0
    tval2 = 0
    tinst = 0
    fflags = None

    def __init__(self, pc, encoding, writes=(), insn_len=4):
        self.pc = pc
        self.encoding = encoding
        self.inst_word = encoding
        self.insn_len = insn_len
        self.priv = 3
        self.reg_writes = [_W(n, v) for n, v in writes]
        self.csr_writes = []

    def reg_write_tuples(self):
        return [(w.reg_class, w.arch_num, w.value)
                for w in self.reg_writes]

    def line(self):
        ws = " ".join(f"x{w.arch_num}=0x{w.value:016x}"
                      for w in self.reg_writes)
        return (f"CL cmt pc=0x{self.pc:x} len={self.insn_len} "
                f"enc=0x{self.encoding:x} (counter-taint fixture) {ws}")


_MODS = {
    "EXCLUDED_CSR_NUMS": frozenset(),
    "MISCREG_PRV_KEY": 0x80000001,
    "norm_pa": lambda a: int(a) & 0xFFFFFFFF,
}


def _driver(steps):
    cfg = CosimConfig(elf="counter-taint-fixture",
                      name="counter-taint-fixture", quiet=True)
    drv = CosimDriver(cfg, _MODS, None)
    drv.spk = _FakeSpike(steps)
    drv.exit_pa = cfg.exit_addr  # _in_exit_cell (store lanes)
    return drv


def _run(pairs, cl_lanes=()):
    """Feed scripted (CL rec, Spike step) pairs through the real
    on_commit; return (driver, first CosimMismatch or None)."""
    drv = _driver([sp for _rec, sp in pairs])
    for lane in cl_lanes:
        drv.cl_lanes.append(lane)
    exc = None
    for rec, _sp in pairs:
        try:
            drv.on_commit(rec)
        except CosimMismatch as e:
            exc = e
            break
    return drv, exc


def _fields(drv):
    return [d.field for d in drv.res.mismatches]


def _pair(pc, enc, cl_writes, sp_writes, ln=4, sp_enc=None,
          mem_writes=()):
    rec = _Rec(pc, enc, cl_writes, insn_len=ln)
    sp = _Step(pc, enc if sp_enc is None else sp_enc, insn_len=ln,
               reg_writes=[_sw(n, v) for n, v in sp_writes],
               mem_writes=mem_writes)
    return rec, sp


def scenario_a():
    drv, exc = _run([
        _pair(BASE, CSRRS_CYCLE_X15, [(15, 0x218)], [(15, 0xAD)]),
    ])
    check("A direct counter read excused", exc is None,
          f"exc={exc!r}")
    check("A excuse counted", drv.res.m14_excused == 1,
          f"m14_excused={drv.res.m14_excused}")
    check("A commit compared", drv.res.commits_compared == 1,
          f"commits={drv.res.commits_compared}")


def scenario_b():
    pairs = [
        _pair(BASE, CSRRS_CYCLE_X15, [(15, 0x218)], [(15, 0xAD)]),
        _pair(BASE + 4, ADDI_X15_X15_1, [(15, 0x219)], [(15, 0xAE)]),
        _pair(BASE + 8, CSRRS_CYCLE_X16, [(16, 0x300)], [(16, 0x150)]),
        _pair(BASE + 12, SUB_X17_X16_X15, [(17, 0xE7)], [(17, 0xA2)]),
        _pair(BASE + 16, SLTI_X18_X17_256, [(18, 0)], [(18, 0)]),
    ]
    drv, exc = _run(pairs)
    check("B derived chain excused", exc is None, f"exc={exc!r}")
    check("B four excuses (slti agrees, none consumed)",
          drv.res.m14_excused == 4,
          f"m14_excused={drv.res.m14_excused}")
    check("B all commits compared", drv.res.commits_compared == 5,
          f"commits={drv.res.commits_compared}")


def scenario_c():
    pairs = [
        _pair(BASE, CSRRS_CYCLE_X15, [(15, 0x218)], [(15, 0xAD)]),
        _pair(BASE + 4, ADDI_X15_X15_1, [(15, 0x219)], []),
    ]
    drv, exc = _run(pairs)
    check("C presence diff on tainted reg raises", exc is not None
          and _fields(drv) == ["x15"], f"fields={_fields(drv)}")
    check("C read excuse still counted", drv.res.m14_excused == 1,
          f"m14_excused={drv.res.m14_excused}")


def scenario_d():
    pairs = [
        _pair(BASE, ADDI_X15_X0_7, [(15, 7)], [(15, 7)]),
        _pair(BASE + 4, ADDI_X16_X15_1, [(16, 8)], [(16, 9)]),
    ]
    drv, exc = _run(pairs)
    check("D untainted value diff raises", exc is not None
          and _fields(drv) == ["x16"], f"fields={_fields(drv)}")
    check("D no excuse consumed", drv.res.m14_excused == 0,
          f"m14_excused={drv.res.m14_excused}")


def scenario_e():
    pairs = [
        _pair(BASE, CSRRS_CYCLE_X15, [(15, 0x218)], [(15, 0xAD)]),
        _pair(BASE + 4, ADDI_X15_X0_7, [(15, 7)], [(15, 7)]),
        _pair(BASE + 8, ADDI_X15_X15_1B, [(15, 8)], [(15, 9)]),
    ]
    drv, exc = _run(pairs)
    check("E clean overwrite re-arms", exc is not None
          and _fields(drv) == ["x15"], f"fields={_fields(drv)}")
    check("E only the read was excused", drv.res.m14_excused == 1,
          f"m14_excused={drv.res.m14_excused}")


def scenario_f():
    pairs = [
        _pair(BASE, CSRRS_CYCLE_X15, [(15, 0x218)], [(15, 0xAD)],
              sp_enc=CSRRS_TIME_X15),
    ]
    drv, exc = _run(pairs)
    check("F insn mismatch raises encoding", exc is not None
          and "encoding" in _fields(drv), f"fields={_fields(drv)}")
    check("F tainted diff NOT excused under insn mismatch",
          "x15" in _fields(drv) and drv.res.m14_excused == 0,
          f"fields={_fields(drv)} m14={drv.res.m14_excused}")


def scenario_g():
    drv, exc = _run([
        _pair(BASE, CSRRS_MSTATUS_X18,
              [(18, 0x8000000A00006020)], [(18, 0x8000000A00006000)]),
    ])
    check("G non-counter CSR read not excused", exc is not None
          and _fields(drv) == ["x18"], f"fields={_fields(drv)}")
    check("G no excuse consumed", drv.res.m14_excused == 0,
          f"m14_excused={drv.res.m14_excused}")


def scenario_h():
    pairs = [
        _pair(BASE, CSRRS_CYCLE_X15, [(15, 0x218)], [(15, 0xAD)]),
        _pair(BASE + 4, LD_X19_0_X15, [(19, 0x1111)], [(19, 0x2222)]),
    ]
    drv, exc = _run(pairs)
    check("H load clears taint, value diff raises", exc is not None
          and _fields(drv) == ["x19"], f"fields={_fields(drv)}")
    check("H only the read was excused", drv.res.m14_excused == 1,
          f"m14_excused={drv.res.m14_excused}")


def scenario_i():
    pa = 0x80004000
    mw = SimpleNamespace(va=pa, pa=pa, size=8, data=0xAD)
    pairs = [
        _pair(BASE, CSRRS_CYCLE_X15, [(15, 0x218)], [(15, 0xAD)]),
        _pair(BASE + 4, SD_X15_0_X10, [], [], mem_writes=[mw]),
    ]
    ev = SimpleNamespace(kind="store", pa_norm=pa, size=8,
                         data=0x218, cycle=0, idx=1, is_frag1=True)
    cl_lanes = [
        cosim.Lane(pa=pa + i, byte=(0x218 >> (8 * i)) & 0xFF,
                   origin=("cl", ev), idx=1)
        for i in range(8)
    ]
    drv, exc = _run(pairs, cl_lanes=cl_lanes)
    check("I counter-derived store still compared", exc is not None
          and _fields(drv) == ["store-stream: wrong data/PA"],
          f"fields={_fields(drv)}")
    check("I store consumed no excuse", drv.res.m14_excused == 1,
          f"m14_excused={drv.res.m14_excused}")


def scenario_j():
    pairs = [
        _pair(BASE, CSRRS_CYCLE_X15, [(15, 0x218)], [(15, 0xAD)]),
        _pair(BASE + 4, C_MV_X16_X15, [(16, 0x218)], [(16, 0xAD)],
              ln=2),
    ]
    drv, exc = _run(pairs)
    check("J c.mv derivation excused", exc is None, f"exc={exc!r}")
    check("J two excuses", drv.res.m14_excused == 2,
          f"m14_excused={drv.res.m14_excused}")


def scenario_k():
    check("K csrrs cycle rd",
          cosim.counter_read_rd(CSRRS_CYCLE_X15, 4) == 15)
    check("K csrrw form is also a read",
          cosim.counter_read_rd(0xC00017F3, 4) == 15)
    check("K immediate form is also a read",
          cosim.counter_read_rd(0xC00067F3, 4) == 15)
    check("K mstatus is not a counter",
          cosim.counter_read_rd(CSRRS_MSTATUS_X18, 4) is None)
    check("K addi sources",
          cosim.int_value_sources(ADDI_X15_X15_1, 4) == (15,))
    check("K sub sources",
          cosim.int_value_sources(SUB_X17_X16_X15, 4) == (16, 15))
    check("K load has no value sources",
          cosim.int_value_sources(LD_X19_0_X15, 4) == ())
    check("K csr read has no value sources",
          cosim.int_value_sources(CSRRS_CYCLE_X15, 4) == ())
    check("K c.mv source",
          cosim.int_value_sources(C_MV_X16_X15, 2) == (15,))


def scenario_l():
    drv, exc = _run([
        _pair(BASE, CSRRS_CYCLE_X15, [(15, 0x218)], [(15, 0x218)]),
    ])
    check("L annotated read compares clean", exc is None,
          f"exc={exc!r}")
    check("L set_counter fired with exact (csr, value)",
          drv.spk.counter_sets == [(0xC00, 0x218)],
          f"sets={drv.spk.counter_sets}")
    check("L application counted", drv.res.m15_annotated == 1,
          f"m15={drv.res.m15_annotated}")
    check("L no M14 excuse consumed", drv.res.m14_excused == 0,
          f"m14={drv.res.m14_excused}")


def scenario_m():
    rec = _Rec(BASE + 4, CSRRS_CYCLE_X15, [(15, 0x300)])
    nop = _Step(BASE, ADDI_X0_X0_0)
    hit = _Step(BASE + 4, CSRRS_CYCLE_X15,
                reg_writes=[_sw(15, 0x300)])
    drv = _driver([nop, hit])
    exc = None
    try:
        drv.on_commit(rec)
    except CosimMismatch as e:
        exc = e
    check("M absorbed-then-matched compares clean", exc is None,
          f"exc={exc!r}")
    check("M NOP was absorbed", drv.res.absorbed_nop == 1,
          f"absorbed={drv.res.absorbed_nop}")
    ev = drv.spk.events
    check("M arm NOT consumed by the absorbed step",
          ev == [("step", BASE), ("set", 0xC00, 0x300),
                 ("step", BASE + 4)],
          f"events={ev}")
    check("M application counted once", drv.res.m15_annotated == 1,
          f"m15={drv.res.m15_annotated}")


def scenario_n():
    rec = _Rec(BASE, CSRRS_CYCLE_X15, [])
    rec.trapped = True
    sp = _Step(BASE, CSRRS_CYCLE_X15, trapped=True)
    drv, exc = _run([(rec, sp)])
    check("N trapped read compares clean as a trap", exc is None,
          f"exc={exc!r}")
    check("N trap was compared", drv.res.traps_compared == 1,
          f"traps={drv.res.traps_compared}")
    check("N nothing armed or applied",
          drv.spk.counter_sets == [] and drv.res.m15_annotated == 0,
          f"sets={drv.spk.counter_sets} m15={drv.res.m15_annotated}")


def scenario_o():
    drv, exc = _run([
        _pair(BASE, CSRRS_CYCLE_X0, [], []),
    ])
    check("O rd=x0 read compares clean", exc is None, f"exc={exc!r}")
    check("O nothing armed or applied",
          drv.spk.counter_sets == [] and drv.res.m15_annotated == 0,
          f"sets={drv.spk.counter_sets} m15={drv.res.m15_annotated}")


def scenario_p():
    drv, exc = _run([
        _pair(BASE, CSRRW_MINSTRET_X15_X16, [(15, 0x55)],
              [(15, 0x55)]),
    ])
    check("P csrrw minstret compares clean", exc is None,
          f"exc={exc!r}")
    check("P arm carries the OLD value",
          drv.spk.counter_sets == [(0xB02, 0x55)],
          f"sets={drv.spk.counter_sets}")
    check("P application counted, no excuse",
          drv.res.m15_annotated == 1 and drv.res.m14_excused == 0,
          f"m15={drv.res.m15_annotated} m14={drv.res.m14_excused}")


def scenario_q():
    drv, exc = _run([
        _pair(BASE, CSRRS_MSTATUS_X18,
              [(18, 0x8000000A00006020)], [(18, 0x8000000A00006000)]),
    ])
    check("Q non-counter read still raises", exc is not None
          and _fields(drv) == ["x18"], f"fields={_fields(drv)}")
    check("Q nothing armed or applied",
          drv.spk.counter_sets == [] and drv.res.m15_annotated == 0,
          f"sets={drv.spk.counter_sets} m15={drv.res.m15_annotated}")


def scenario_r():
    drv = _driver([_Step(BASE, CSRRS_TIME_X15,
                         reg_writes=[_sw(15, 0x27D)])])
    rec = _Rec(BASE, CSRRS_TIME_X15, [(15, 0x27D)])
    mip_before = drv.spk.get_csr(0x344)
    exc = None
    try:
        drv.on_commit(rec)
    except CosimMismatch as e:
        exc = e
    check("R time read compares clean", exc is None, f"exc={exc!r}")
    check("R time annotated through 0xC01",
          drv.spk.counter_sets == [(0xC01, 0x27D)],
          f"sets={drv.spk.counter_sets}")
    check("R mip stable across the application",
          drv.spk.get_csr(0x344) == mip_before,
          f"mip {mip_before} -> {drv.spk.get_csr(0x344)}")


def scenario_s():
    spm = cosim._import_spike()
    check("S binding exposes set_counter",
          hasattr(spm.Cosim, "set_counter"))
    if not hasattr(spm.Cosim, "set_counter"):
        return
    elf = os.path.join(
        _HERE, "..", "..", "riscv-arch-test", "work",
        "pyo3-o3cl-rv64", "elfs", "rv64i", "Zicntr",
        "Zicntr-csrrs-00.elf")
    check("S Zicntr ELF present", os.path.exists(elf), elf)
    if not os.path.exists(elf):
        return
    isa = ("rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond"
           "_zicntr_zicboz")
    spk = spm.Cosim(elf, isa=isa, start_pc=0x80000000, priv="",
                    dtb=True, log_path="/dev/null", capture=True)
    mip0 = spk.get_csr(0x344)
    spk.set_counter(0xC01, 0x1122334455667788)
    check("S time round-trips", spk.get_csr(0xC01) == 0x1122334455667788,
          f"got 0x{spk.get_csr(0xC01):x}")
    check("S mip stable across the time sync (STCE closed)",
          spk.get_csr(0x344) == mip0,
          f"mip 0x{mip0:x} -> 0x{spk.get_csr(0x344):x}")
    spk.set_counter(0xC00, 0xABCDEF)
    check("S cycle round-trips", spk.get_csr(0xC00) == 0xABCDEF,
          f"got 0x{spk.get_csr(0xC00):x}")
    spk.set_counter(0xC02, 0x1234)
    check("S instret round-trips", spk.get_csr(0xC02) == 0x1234,
          f"got 0x{spk.get_csr(0xC02):x}")


def main():
    for fn in (scenario_a, scenario_b, scenario_c, scenario_d,
               scenario_e, scenario_f, scenario_g, scenario_h,
               scenario_i, scenario_j, scenario_k,
               scenario_l, scenario_m, scenario_n, scenario_o,
               scenario_p, scenario_q, scenario_r, scenario_s):
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - report, don't die
            check(fn.__name__, False,
                  f"unexpected {type(e).__name__}: {e}")
    if _FAILURES:
        print(f"COUNTER TAINT FIXTURE: {len(_FAILURES)} FAILURES")
        return 1
    print("COUNTER TAINT FIXTURE GREEN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
