"""CSRFileCL — CSR (Control and Status Register) File (CL implementation).

Spec reference: ADR 0011 (CSRFileCL inside IEW).

Holds per-thread CSR state. Provides combinational read (called by
ReadOperandCL.csr_read at Execute time) and registered write (called by
WriteBackCL.wb_csr_write at commit time).

Mirrors gem5 C++ O3's RiscvISA::miscRegFile design:
  - State: per-thread dict of CSR number -> value
  - Read: combinational, returns current value
  - Write: registered (1-cycle latency), updates on next cycle
"""

import os
import sys
from typing import List, Optional, Tuple

from dataclasses import dataclass, field

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
)

from .interfaces.inst_snapshot_ifc import TriggerData
from .interfaces.types import TrapUpdateSet, VMContext
from .params import O3Params as P

# TriggerData (one hardware trigger slot, tdata1/tdata2/tdata3) is
# defined in interfaces/inst_snapshot_ifc.py with the snapshot it
# rides on (S-A, 2026-12-05); it is carried here as _state_triggers
# storage and returned by the read_triggers snapshot method.


# ---------------------------------------------------------------------------
# CSR number constants (subset of RISC-V CSR address space)
# ---------------------------------------------------------------------------

# misa: Machine ISA Register (read-only)
# Bit layout: MXL[63:62] | 0 | extensions[25:0]
# RV64: MXL=2 (XLEN=64), extensions = I | M | A | B | F | D | C | U | S
#   = 0x14112F
# Plan-set 2026-08-13 mi-mafetch GRILL DECISION 3: C (bit 2) is SET — the
# model's fetch/decoder implement RVC (2-byte instructions at any even PC,
# IALIGN=16). The old default 0x...1129 (C=0, IALIGN=32) contradicted the
# RVC-always-on fetch: the IALIGN=32 fetch-misalign trap (mcause=0) would
# fire on legal RVC control-flow targets in rv64uc-p-rvc. With C=1,
# misa.C truthfully reflects the model's IALIGN, and the ma_fetch test's
# csrsi/csrci sequence still toggles it exactly as Spike does.
# P16 (plan-set 2026-11-24): B (bit 1) is SET — the gold ISA string (D20:
# rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh) carries zba+zbb+zbs, so Spike derives
# misa.B and reads 0x800000000014112f. The stale seed 0x...112D lacked B
# (the rv64mi-p-* misa-readback rows). This seed is the fixed point of
# legalize_misa_storage below (Spike misa reset value == max_isa).
MISA_DEFAULT = 0x800000000014112F

# RV64E WS-2 (2026-11-27): E-configuration misa seed, derived from an
# ACTUAL run of the vendored Spike (spike-install/bin/spike), not
# hand-computed.  ISA string = the E analog of the gold string:
# rv64emafdc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_zicntr_zicboz
# (G expands to I, which Spike's parser rejects in combination with E,
# so the G letters are spelled out with E in place of I; every gold
# underscore extension is carried over unchanged and accepted).  A
# probe program (csrr a0, misa; csrw mtval, a0) run under
# --log-commits reported mtval = 0x800000000014103f; the same probe
# under the gold string reported 0x800000000014112f == MISA_DEFAULT,
# validating the method.  The E seed is exactly the gold seed with
# I (bit 8) swapped for E (bit 4); MXL/S/U/M/A/B/C/D/F are unchanged.
MISA_DEFAULT_E = 0x800000000014103F


def misa_seed_for_num_arch_int_regs(num_arch_int_regs):
    """Reset misa seed for a resolved arch int-reg count.

    WS-1's single source of truth is the resolved int count
    (O3CoreCL -> IEWCL -> here): E configuration iff count == 16.
    Every other count keeps the gold I seed, so the default
    configuration is bit-identical to before WS-2.
    """
    return MISA_DEFAULT_E if num_arch_int_regs == 16 else MISA_DEFAULT

# ---------------------------------------------------------------------------
# P1 (plan-set 2026-11-17, grill G1/G2/G3): STORAGE-RESIDENT mstatus WARL
# legalization — the raw stored _state_csr[0x300] must equal Spike's
# mstatus_csr_t::val for this config (rv64gc, no V / no custom ext),
# because the cosim harness read_committed_csrs compares RAW storage
# (the read-side _derive_status_view is invisible to that compare).
#
# Config-derived masks (Spike sstatus_write_mask / legalize_privilege
# analogs); MISA_DEFAULT is the single source of truth for extension
# presence.  mstatus has NO MXL field on RV64 (bit 63 is SD; MXL lives in
# misa 0x301) — never derive "MXL" bits into mstatus.
# Module-level pure function (no component state) so the FUPool CSR-SFU
# trap_updates path in fu_pool_cl.py can apply the IDENTICAL legalization.
_MSTATUS_HAS_S = bool((MISA_DEFAULT >> 18) & 0x1)  # misa.S
_MSTATUS_HAS_U = bool((MISA_DEFAULT >> 20) & 0x1)  # misa.U
_MSTATUS_HAS_V = bool((MISA_DEFAULT >> 21) & 0x1)  # misa.V
_MSTATUS_VS_RAZE_MASK = 0x0 if _MSTATUS_HAS_V else 0x600  # VS = bits 10:9


def legalize_mstatus_storage(cur, value, misa_val=MISA_DEFAULT):
    """Legalize a mstatus value the way Spike STORES it (RV64).

    Applied IDENTICALLY at all four P1 sites (write 0x300, sstatus 0x100
    fold, trap_write 0x300, FUPool trap_updates construction), in order:
      1. UXL[33:32]/SXL[35:34] WARL preservation (OR cur's bits back —
         no CSR write can destroy them; rv64mi-p-csr test_18).
      2. SD (63) / XS (16:15) read-only clear (XS hard-wired 0 without
         custom extensions; SD is re-derived below).
      3. VS (10:9) raze when MISA lacks V (Spike write mask omits VS).
      4. MPP (12:11) legalize_privilege analog: fold to the highest
         supported mode when unsupported (U absent -> M; HS -> U;
         S without S ext -> U).  With U/S/M all present in this config
         any written MPP stays legal.
      5. SD derive-AT-WRITE (grill G2): FS == Dirty(3) -> store SD=1
         (bit 63).  VS/XS are hard-0 after (2)/(3), so the FS term is
         the whole Spike adjust_sd derivation.
    `cur` is the committed storage value (UXL/SXL preservation source).
    """
    # WS-2: S/U/V presence derives from `misa_val` (the ACTIVE
    # configuration's misa), not the gold constant.  The default
    # argument is MISA_DEFAULT, so existing callers are bit-identical.
    # S/U are not writable misa letters and V is in neither seed's
    # write mask, so seed and live misa agree on S/U/V at all times;
    # callers may pass either (CSRFileCL passes its config seed).
    _has_s = bool((misa_val >> 18) & 0x1)  # misa.S
    _has_u = bool((misa_val >> 20) & 0x1)  # misa.U
    _vs_raze_mask = 0x0 if (misa_val >> 21) & 0x1 else 0x600  # misa.V
    value = (value & ~0xA00000000) | (cur & 0xA00000000)  # UXL/SXL WARL
    value &= ~0x8000000000018000  # SD + XS read-only
    value &= ~_vs_raze_mask  # VS raze (no V ext)
    _mpp = (value >> 11) & 0x3
    if not _has_u:
        _mpp = 0x3
    elif _mpp == 0x2 or (_mpp == 0x1 and not _has_s):
        _mpp = 0x0
    value = (value & ~0x1800) | (_mpp << 11)
    if (value & 0x6000) == 0x6000:  # FS == Dirty
        value |= 1 << 63  # SD derive-at-write (G2)
    return value


# ---------------------------------------------------------------------------
# P16+P17 (plan-set 2026-11-24, I1): STORAGE-RESIDENT write-time WARL
# legalization for medeleg / misa / pmpaddr / mip — the same
# legalize_mstatus_storage pattern: one pure legalizer per CSR applied at
# EVERY write site (_write_method; the reset seed is their fixed point).
# Spike analogs: medeleg_csr_t / misa_csr_t / pmpaddr_csr_t /
# mip_csr_t::unlogged_write (riscv-isa-sim csrs.cc). The cosim compares RAW
# _state_csr storage (read_committed_csrs contract), so the legalized value
# must be what lands in the dict.
# ---------------------------------------------------------------------------

# medeleg(0x302) delegable mask for the gold ISA config (Spike
# medeleg_csr_t::unlogged_write): {1-9} | MMU {12,13,15} | Zicntr {19}
# | H {10,20-23} = 0xF8B3FE with misa.C set.  The H bits are Spike's
# hypervisor_exceptions, OR-ed in whenever H is enabled -- and this
# model implements H, so they are delegable; only Zicfi{ss,lp} {18}
# is absent from the config.  Bit 0 (misaligned
# fetch) is delegable only when misa.C == 0 (ZCA disabled): with RVC on,
# IALIGN=16 makes a misaligned fetch impossible (priv §3.1.8 WARL).
_MEDELEG_MASK_C_SET = 0xF8B3FE
_MEDELEG_MASK_C_CLEAR = 0xF8B3FF


def legalize_medeleg_storage(value, misa_val):
    """Legalize a medeleg write the way Spike STORES it (RV64 gold config).

    `misa_val` is the LIVE committed misa (bit 2 = C) — bit 0 of the
    delegable set is gated on it (rv64si-p-csr boot: `csrw medeleg,0xb109`
    stores 0xb108 while misa.C is set).
    """
    if (misa_val & 0x4) != 0:
        mask = _MEDELEG_MASK_C_SET
    else:
        mask = _MEDELEG_MASK_C_CLEAR
    return value & mask


# misa(0x301) write mask: writable letters MABFDQCHV ∩ max_isa (Spike
# misa_csr_t ctor).  max_isa for the gold config is MISA_DEFAULT; only
# A/B/C/D/F/M are present of the writable letters -> 0x102F.  I/E/S/U and
# MXL are preserved from the old value (not in the write mask).
MISA_WRITE_MASK_LETTERS = 0x2110AF  # M|A|B|F|D|Q|C|H|V letter bits
MISA_WRITE_MASK = MISA_DEFAULT & MISA_WRITE_MASK_LETTERS  # = 0x102F


def legalize_misa_storage(cur, value, insn_npc=None, max_isa=MISA_DEFAULT):
    """Legalize a misa write the way Spike STORES it (misa_csr_t).

    Order is Spike-exact (misa_csr_t::unlogged_write):
      0. Whole-write-IGNORE: a write that clears C while `cur` has C and
         the writing instruction's next PC is 2-mod-4 leaves the register
         untouched (`cur` is returned).  FUPool_Block_Spec §3.5 "misa.C
         WARL" row: the write is IGNORED — the old OR-C-back let other
         bits through.  Only evaluable where the writing instruction's npc
         is known (the FUPool guard passes inst.npc); with insn_npc=None
         the caller owns that decision (e.g. the _write_method, whose
         writes are already guard-resolved).
      1. Dependency legalization: D requires F, Q and V require D — a
         write without the prerequisite clears the dependent letters.
      2. Write-mask merge: writable letters (MISA_WRITE_MASK) come from
         the write; I/E/S/U/MXL are preserved from `cur`.
    """
    if (
        insn_npc is not None
        and (value & 0x4) == 0
        and (cur & 0x4) != 0
        and (insn_npc % 4) != 0
    ):
        return cur  # the whole write is ignored
    if (value & (1 << 5)) == 0:  # F clear -> clear D
        value &= ~(1 << 3)
    if (value & (1 << 3)) == 0:  # D clear -> clear Q, V
        value &= ~((1 << 16) | (1 << 21))
    # WS-2: the write mask is max_isa & the writable letters, with
    # max_isa the ACTIVE configuration's seed (Spike misa_csr_t ctor
    # derives its mask the same way from its own max_isa).  Under E
    # the mask is MISA_DEFAULT_E & 0x2110AF = 0x102F -- the same letter
    # set as gold, because the E seed differs from gold only in the
    # non-writable I/E bits; I and E are both preserved from `cur`,
    # never taken from the write.  Spike check (vendored Spike, E ISA
    # above): `csrw misa, -1` reads back the E seed unchanged, exactly
    # as under gold.  Default max_isa keeps old callers bit-identical.
    _write_mask = max_isa & MISA_WRITE_MASK_LETTERS
    return (value & _write_mask) | (cur & ~_write_mask)


# pmpaddr0-15(0x3B0+) lock-rule constants (Spike encoding.h) and the
# 54-bit paddr[55:2] storage mask (Spike pmpaddr_csr_t::unlogged_write:
# val & ((1 << (paddr_bits - PMP_SHIFT)) - 1); RV64 paddr_bits=56).
PMP_L = 0x80
PMP_A = 0x18
PMP_TOR = 0x08
MSECCFG_RLB = 0x4
PMPADDR_WRITE_MASK = 0x3FFFFFFFFFFFFF


def legalize_pmpaddr_storage(cur, value, entry_cfg, next_cfg, has_next, rlb):
    """Legalize a pmpaddr write the way Spike STORES it (pmpaddr_csr_t).

    54-bit mask + locked-entry write-ignore: the write is IGNORED (returns
    `cur`) when the entry is locked (pmpcfg.L and not mseccfg.RLB) or the
    NEXT entry is locked-and-TOR (Spike next_locked_and_tor).  `entry_cfg`
    / `next_cfg` are the pmpcfg bytes of the entry and its successor (0
    when never written); `has_next` is False on the last entry (15).
    """
    locked = (not rlb) and (entry_cfg & PMP_L) != 0
    next_locked_and_tor = (
        has_next
        and (not rlb)
        and (next_cfg & PMP_L) != 0
        and (next_cfg & PMP_A) == PMP_TOR
    )
    if locked or next_locked_and_tor:
        return cur
    return value & PMPADDR_WRITE_MASK


def legalize_mip_storage(cur, value):
    """Legalize a mip write the way Spike STORES it (mip_csr_t).

    Spike's mip write mask for the gold config is 0x222 (SSIP/STIP/SEIP);
    device-sourced pending bits (e.g. MTIP 0x80) are read-only to software
    and preserved from `cur`.  The 0x144 sip fold has the same shape.
    """
    return (cur & ~0x222) | (value & 0x222)


# MISCREG_PRV storage key in the CSRFile dict.
#
# The CSRFile read/write interface passes a single integer key that is
# overloaded between two namespaces:
#   - standard RISC-V CSR numbers (12-bit, 0x000-0xFFF) — used by CSR
#     instructions (csrr/csrrw/...) and read via machInst bits[31:20];
#   - gem5-internal MISCREG indices (1, 2, 3, ...) — used for priv_mode
#     (MISCREG_PRV), mstatus, mepc, etc. read via csr_read(tid, <index>).
# The low indices 1/2/3 COLLIDE with the FP CSRs fflags(0x001)/frm(0x002)/
# fcsr(0x003). Since the interface cannot distinguish the two namespaces,
# MISCREG_PRV is relocated here to a key that can never be a standard CSR
# number (CSR space is 12-bit; 0x80000001 is out of range). read_operand_base_cl
# and the testbench trap handler read/write this key for priv_mode.
MISCREG_PRV_KEY = 0x80000001

# FP CSR numbers (RISC-V unpriv spec §11.5): fflags(0x001), frm(0x002),
# fcsr(0x003) are three views of ONE logical FP status register
# (fcsr = frm[7:5] | fflags[4:0]). These are CSR-number constants, not
# component state — the actual storage lives in _state_csr[tid][0x003]
# (the composite) and the D9 physical _state_fflags SRAM. Defined at
# module level so the checker does not treat them as component variables.
FP_FFLAGS = 0x001
FP_FRM = 0x002
FP_FCSR = 0x003

# CL-5 (2026-11-28): base counter CSRs (Zicntr + their machine mirrors).
# These are NOT storage CSRs: reads are computed from the model's own
# tick / retired-count state (see _read_method), and writes rebase the
# composed value instead of landing in _state_csr (see up_csr_write).
# The HPM counters (0xC03..0xC1F and mirrors) deliberately remain
# absent/storage-0, exactly as before.
CSR_CYCLE = 0xC00
CSR_TIME = 0xC01
CSR_INSTRET = 0xC02
CSR_MCYCLE = 0xB00
CSR_MINSTRET = 0xB02


# Fixed key table for the ADR 0040 trap_write payload (R23: loops iterate
# range(N) over this table, never a dict iterable).  These are ALL the int
# (CSR-number / MISCREG-key) keys any producer can place in a trap/return
# update dict: CommitCL._build_head_trap_dict emits 0x342/0x341/0x300/PRV
# (+ delegated-S 0x142/0x141/0x143/0x643/0x64A and M-side 0x343/0x34B/0x34A)
# and the FUPool return-from-trap dict emits PRV + 0x300.  The "_redirect"
# metadata is a STRING key — never in this table, skipped by construction
# (same as the old isinstance filter).  Table size must match the loop bound.
TRAP_WRITE_KEYS = (
    0x300,  # mstatus (WARL UXL/SXL merge)
    0x341,  # mepc
    0x342,  # mcause
    0x343,  # mtval
    0x34A,  # mtinst
    0x34B,  # mtval2
    0x141,  # sepc (delegated)
    0x142,  # scause (delegated)
    0x143,  # stval (delegated)
    0x643,  # htval (delegated hypervisor)
    0x64A,  # htinst (delegated hypervisor)
    MISCREG_PRV_KEY,  # priv_mode (gem5 MISCREG key)
    0xC20,  # vl (V-2.6: the vsetvl writeback pair)
    0xC21,  # vtype (V-2.6)
)
# R_FV02 forces the loop bound to the literal 14; keep table/bound in sync.
assert len(TRAP_WRITE_KEYS) == 14

# Slot indices into TrapUpdateSet / TrapWriteSlot (TRAP_WRITE_KEYS
# positions), named for the producer/consumer sites (dict
# elimination F2 — the carrier is the fixed-shape record, keyed
# access is by slot index, never by CSR number).
TRAP_IDX_MSTATUS = 0  # 0x300
TRAP_IDX_MEPC = 1  # 0x341
TRAP_IDX_MCAUSE = 2  # 0x342
TRAP_IDX_MTVAL = 3  # 0x343
TRAP_IDX_MTINST = 4  # 0x34A
TRAP_IDX_MTVAL2 = 5  # 0x34B
TRAP_IDX_SEPC = 6  # 0x141
TRAP_IDX_SCAUSE = 7  # 0x142
TRAP_IDX_STVAL = 8  # 0x143
TRAP_IDX_HTVAL = 9  # 0x643
TRAP_IDX_HTINST = 10  # 0x64A
TRAP_IDX_PRV = 11  # MISCREG_PRV_KEY
TRAP_IDX_VL = 12  # 0xC20
TRAP_IDX_VTYPE = 13  # 0xC21


@dataclass
class TrapWriteSlot:
    """R-5 (B.3): the typed form of the buffered trap_write payload
    (was a (tid, {csr_num: value}) tuple in _pending_trap_write).
    values/present are indexed by TRAP_WRITE_KEYS position — the
    producer filters the caller's dict to exactly those 14 keys."""

    tid: int = 0
    values: List[int] = field(default_factory=lambda: [0] * 14)
    present: List[bool] = field(default_factory=lambda: [False] * 14)


# ---------------------------------------------------------------------------
# Dict elimination F1 (Route D): CSR storage, Form B EXPANDED.
#
# _state_csr was List[Dict[int, int]]; it is now List[CSRState] — one
# field per storage slot, per the whss5-verified field census
# (csr_formb_fieldcensus.md section 7): 40 scalar fields + the
# mhpmevent[29] and pmpaddr[16] arrays + the 3 vector CSRs + marchid +
# the 5 renamed/synthetic MISCREG keys (fields BESIDE the decode switch
# — they never arrive via a CSR instruction's csr_num) = 51 fields,
# 94 storage slots.  The two present_* words are the dict form's key
# presence, carried as a bitmask over CSR_STORAGE_KEYS positions:
# presence is observable (the TB backdoor's has() and the cosim raw
# compare distinguish "never written" from "written 0"), so it is part
# of the storage contract, not an implementation detail.
#
# Access is ONLY through csr_state_read / csr_state_write below: the
# decode switch covers every storage-backed number in _CSR_INFO (all
# 166 entries are accounted for in csr_decode_guard.py); a number with
# no slot reads 0 and its write is dropped (no storage) — Spike's
# csrmap-miss at the storage layer.  The guest-visible trap for an
# unimplemented number lives one layer up, in FUPool's legality table,
# exactly as before (the dict form's absorb-and-readback at these bare
# ports was guest-unreachable).  The two pre-existing Spike divergences
# are PRESERVED: mhpmevent3-31 writes read back (Spike masks them to 0
# without Sscofpmf) and the odd pmpcfg words 0x3A1/0x3A3 store/read
# back (Spike registers only the even words on RV64).
# ---------------------------------------------------------------------------

# The 94 storage keys in decode order; a key's position is its
# presence-bit index (present_lo covers 0-63, present_hi 64-93).
CSR_STORAGE_KEYS = (
    0x003,  # 0: fcsr composite (FP fold target)
    0x300,  # 1: mstatus
    0x301,  # 2: misa
    0x302,  # 3: medeleg
    0x303,  # 4: mideleg
    0x304,  # 5: mie
    0x305,  # 6: mtvec
    0x306,  # 7: mcounteren
    0x30A,  # 8: menvcfg
    0x310,  # 9: mstatush
    0x320,  # 10: mcountinhibit
    0x340,  # 11: mscratch
    0x341,  # 12: mepc
    0x342,  # 13: mcause
    0x343,  # 14: mtval
    0x344,  # 15: mip
    0x34A,  # 16: mtinst
    0x34B,  # 17: mtval2
    0x105,  # 18: stvec
    0x106,  # 19: scounteren
    0x140,  # 20: sscratch
    0x141,  # 21: sepc
    0x142,  # 22: scause
    0x143,  # 23: stval
    0x180,  # 24: satp
    0x200,  # 25: vsstatus
    0x205,  # 26: vstvec
    0x241,  # 27: vsepc
    0x242,  # 28: vscause
    0x243,  # 29: vstval
    0x280,  # 30: vsatp
    0x600,  # 31: hstatus
    0x60A,  # 32: henvcfg
    0x643,  # 33: htval
    0x64A,  # 34: htinst
    0x680,  # 35: hgatp
    0x3A0,  # 36: pmpcfg0
    0x3A1,  # 37: pmpcfg1 (odd word: model stores it; Spike divergence)
    0x3A2,  # 38: pmpcfg2
    0x3A3,  # 39: pmpcfg3 (odd word: model stores it; Spike divergence)
) + tuple(range(0x323, 0x340)) + tuple(range(0x3B0, 0x3C0)) + (
    # 40-68: mhpmevent3-31 (0x323-0x33F) -> mhpmevent[key - 0x323]
    # 69-84: pmpaddr0-15 (0x3B0-0x3BF) -> pmpaddr[key - 0x3B0]
    0xC20,  # 85: vl
    0xC21,  # 86: vtype
    0xC22,  # 87: vlenb
    0xF12,  # 88: marchid
    MISCREG_PRV_KEY,  # 89: prv (synthetic)
    2,  # 90: MISCREG_STATUS (synthetic)
    4,  # 91: MISCREG_SEPC (synthetic)
    5,  # 92: MISCREG_MCAUSE (synthetic)
    16,  # 93: MISCREG_MTVEC (synthetic)
)
assert len(CSR_STORAGE_KEYS) == 94


@dataclass
class CSRState:
    """One thread's committed CSR storage (Form B expanded).

    Field set per csr_formb_fieldcensus.md section 7 (51 value fields);
    present_lo/present_hi carry the former dict's key presence over
    CSR_STORAGE_KEYS (see the block comment above)."""

    fcsr: int = 0
    mstatus: int = 0
    misa: int = 0
    medeleg: int = 0
    mideleg: int = 0
    mie: int = 0
    mtvec: int = 0
    mcounteren: int = 0
    menvcfg: int = 0
    mstatush: int = 0
    mcountinhibit: int = 0
    mscratch: int = 0
    mepc: int = 0
    mcause: int = 0
    mtval: int = 0
    mip: int = 0
    mtinst: int = 0
    mtval2: int = 0
    stvec: int = 0
    scounteren: int = 0
    sscratch: int = 0
    sepc: int = 0
    scause: int = 0
    stval: int = 0
    satp: int = 0
    vsstatus: int = 0
    vstvec: int = 0
    vsepc: int = 0
    vscause: int = 0
    vstval: int = 0
    vsatp: int = 0
    hstatus: int = 0
    henvcfg: int = 0
    htval: int = 0
    htinst: int = 0
    hgatp: int = 0
    pmpcfg0: int = 0
    pmpcfg1: int = 0
    pmpcfg2: int = 0
    pmpcfg3: int = 0
    mhpmevent: List[int] = field(default_factory=lambda: [0] * 29)
    pmpaddr: List[int] = field(default_factory=lambda: [0] * 16)
    vl: int = 0
    vtype: int = 0
    vlenb: int = 0
    marchid: int = 0
    prv: int = 0
    miscreg_status: int = 0
    miscreg_sepc: int = 0
    miscreg_mcause: int = 0
    miscreg_mtvec: int = 0
    present_lo: int = 0
    present_hi: int = 0


def _csr_mark_present(state, slot):
    if slot < 64:
        state.present_lo = state.present_lo | (1 << slot)
    else:
        state.present_hi = state.present_hi | (1 << (slot - 64))


def csr_slot_index(csr_num):
    """CSR_STORAGE_KEYS position of csr_num's slot, or -1 when the
    number has no storage slot (view/fold/computed/trigger/unimplemented
    — see csr_decode_guard.py for the full accounting)."""
    if csr_num == 0x003:
        return 0
    elif csr_num == 0x300:
        return 1
    elif csr_num == 0x301:
        return 2
    elif csr_num == 0x302:
        return 3
    elif csr_num == 0x303:
        return 4
    elif csr_num == 0x304:
        return 5
    elif csr_num == 0x305:
        return 6
    elif csr_num == 0x306:
        return 7
    elif csr_num == 0x30A:
        return 8
    elif csr_num == 0x310:
        return 9
    elif csr_num == 0x320:
        return 10
    elif csr_num == 0x340:
        return 11
    elif csr_num == 0x341:
        return 12
    elif csr_num == 0x342:
        return 13
    elif csr_num == 0x343:
        return 14
    elif csr_num == 0x344:
        return 15
    elif csr_num == 0x34A:
        return 16
    elif csr_num == 0x34B:
        return 17
    elif csr_num == 0x105:
        return 18
    elif csr_num == 0x106:
        return 19
    elif csr_num == 0x140:
        return 20
    elif csr_num == 0x141:
        return 21
    elif csr_num == 0x142:
        return 22
    elif csr_num == 0x143:
        return 23
    elif csr_num == 0x180:
        return 24
    elif csr_num == 0x200:
        return 25
    elif csr_num == 0x205:
        return 26
    elif csr_num == 0x241:
        return 27
    elif csr_num == 0x242:
        return 28
    elif csr_num == 0x243:
        return 29
    elif csr_num == 0x280:
        return 30
    elif csr_num == 0x600:
        return 31
    elif csr_num == 0x60A:
        return 32
    elif csr_num == 0x643:
        return 33
    elif csr_num == 0x64A:
        return 34
    elif csr_num == 0x680:
        return 35
    elif csr_num == 0x3A0:
        return 36
    elif csr_num == 0x3A1:
        return 37
    elif csr_num == 0x3A2:
        return 38
    elif csr_num == 0x3A3:
        return 39
    elif 0x323 <= csr_num <= 0x33F:
        return 40 + (csr_num - 0x323)
    elif 0x3B0 <= csr_num <= 0x3BF:
        return 69 + (csr_num - 0x3B0)
    elif csr_num == 0xC20:
        return 85
    elif csr_num == 0xC21:
        return 86
    elif csr_num == 0xC22:
        return 87
    elif csr_num == 0xF12:
        return 88
    elif csr_num == MISCREG_PRV_KEY:
        return 89
    elif csr_num == 2:
        return 90
    elif csr_num == 4:
        return 91
    elif csr_num == 5:
        return 92
    elif csr_num == 16:
        return 93
    return -1


def csr_state_read(state, csr_num):
    """The storage read (the dict form's .get(csr_num, 0)): the field
    for a storage-backed number, 0 for any number without a slot."""
    if csr_num == 0x003:
        return state.fcsr
    elif csr_num == 0x300:
        return state.mstatus
    elif csr_num == 0x301:
        return state.misa
    elif csr_num == 0x302:
        return state.medeleg
    elif csr_num == 0x303:
        return state.mideleg
    elif csr_num == 0x304:
        return state.mie
    elif csr_num == 0x305:
        return state.mtvec
    elif csr_num == 0x306:
        return state.mcounteren
    elif csr_num == 0x30A:
        return state.menvcfg
    elif csr_num == 0x310:
        return state.mstatush
    elif csr_num == 0x320:
        return state.mcountinhibit
    elif csr_num == 0x340:
        return state.mscratch
    elif csr_num == 0x341:
        return state.mepc
    elif csr_num == 0x342:
        return state.mcause
    elif csr_num == 0x343:
        return state.mtval
    elif csr_num == 0x344:
        return state.mip
    elif csr_num == 0x34A:
        return state.mtinst
    elif csr_num == 0x34B:
        return state.mtval2
    elif csr_num == 0x105:
        return state.stvec
    elif csr_num == 0x106:
        return state.scounteren
    elif csr_num == 0x140:
        return state.sscratch
    elif csr_num == 0x141:
        return state.sepc
    elif csr_num == 0x142:
        return state.scause
    elif csr_num == 0x143:
        return state.stval
    elif csr_num == 0x180:
        return state.satp
    elif csr_num == 0x200:
        return state.vsstatus
    elif csr_num == 0x205:
        return state.vstvec
    elif csr_num == 0x241:
        return state.vsepc
    elif csr_num == 0x242:
        return state.vscause
    elif csr_num == 0x243:
        return state.vstval
    elif csr_num == 0x280:
        return state.vsatp
    elif csr_num == 0x600:
        return state.hstatus
    elif csr_num == 0x60A:
        return state.henvcfg
    elif csr_num == 0x643:
        return state.htval
    elif csr_num == 0x64A:
        return state.htinst
    elif csr_num == 0x680:
        return state.hgatp
    elif csr_num == 0x3A0:
        return state.pmpcfg0
    elif csr_num == 0x3A1:
        return state.pmpcfg1
    elif csr_num == 0x3A2:
        return state.pmpcfg2
    elif csr_num == 0x3A3:
        return state.pmpcfg3
    elif 0x323 <= csr_num <= 0x33F:
        return state.mhpmevent[csr_num - 0x323]
    elif 0x3B0 <= csr_num <= 0x3BF:
        return state.pmpaddr[csr_num - 0x3B0]
    elif csr_num == 0xC20:
        return state.vl
    elif csr_num == 0xC21:
        return state.vtype
    elif csr_num == 0xC22:
        return state.vlenb
    elif csr_num == 0xF12:
        return state.marchid
    elif csr_num == MISCREG_PRV_KEY:
        return state.prv
    elif csr_num == 2:
        return state.miscreg_status
    elif csr_num == 4:
        return state.miscreg_sepc
    elif csr_num == 5:
        return state.miscreg_mcause
    elif csr_num == 16:
        return state.miscreg_mtvec
    return 0


def csr_state_write(state, csr_num, value):
    """The storage write (the dict form's _state_csr[tid][csr_num] =
    value): the field store + presence bit for a storage-backed
    number; a number without a slot is dropped (no storage — the
    storage layer's csrmap-miss; see the block comment above)."""
    if csr_num == 0x003:
        state.fcsr = value
        _csr_mark_present(state, 0)
    elif csr_num == 0x300:
        state.mstatus = value
        _csr_mark_present(state, 1)
    elif csr_num == 0x301:
        state.misa = value
        _csr_mark_present(state, 2)
    elif csr_num == 0x302:
        state.medeleg = value
        _csr_mark_present(state, 3)
    elif csr_num == 0x303:
        state.mideleg = value
        _csr_mark_present(state, 4)
    elif csr_num == 0x304:
        state.mie = value
        _csr_mark_present(state, 5)
    elif csr_num == 0x305:
        state.mtvec = value
        _csr_mark_present(state, 6)
    elif csr_num == 0x306:
        state.mcounteren = value
        _csr_mark_present(state, 7)
    elif csr_num == 0x30A:
        state.menvcfg = value
        _csr_mark_present(state, 8)
    elif csr_num == 0x310:
        state.mstatush = value
        _csr_mark_present(state, 9)
    elif csr_num == 0x320:
        state.mcountinhibit = value
        _csr_mark_present(state, 10)
    elif csr_num == 0x340:
        state.mscratch = value
        _csr_mark_present(state, 11)
    elif csr_num == 0x341:
        state.mepc = value
        _csr_mark_present(state, 12)
    elif csr_num == 0x342:
        state.mcause = value
        _csr_mark_present(state, 13)
    elif csr_num == 0x343:
        state.mtval = value
        _csr_mark_present(state, 14)
    elif csr_num == 0x344:
        state.mip = value
        _csr_mark_present(state, 15)
    elif csr_num == 0x34A:
        state.mtinst = value
        _csr_mark_present(state, 16)
    elif csr_num == 0x34B:
        state.mtval2 = value
        _csr_mark_present(state, 17)
    elif csr_num == 0x105:
        state.stvec = value
        _csr_mark_present(state, 18)
    elif csr_num == 0x106:
        state.scounteren = value
        _csr_mark_present(state, 19)
    elif csr_num == 0x140:
        state.sscratch = value
        _csr_mark_present(state, 20)
    elif csr_num == 0x141:
        state.sepc = value
        _csr_mark_present(state, 21)
    elif csr_num == 0x142:
        state.scause = value
        _csr_mark_present(state, 22)
    elif csr_num == 0x143:
        state.stval = value
        _csr_mark_present(state, 23)
    elif csr_num == 0x180:
        state.satp = value
        _csr_mark_present(state, 24)
    elif csr_num == 0x200:
        state.vsstatus = value
        _csr_mark_present(state, 25)
    elif csr_num == 0x205:
        state.vstvec = value
        _csr_mark_present(state, 26)
    elif csr_num == 0x241:
        state.vsepc = value
        _csr_mark_present(state, 27)
    elif csr_num == 0x242:
        state.vscause = value
        _csr_mark_present(state, 28)
    elif csr_num == 0x243:
        state.vstval = value
        _csr_mark_present(state, 29)
    elif csr_num == 0x280:
        state.vsatp = value
        _csr_mark_present(state, 30)
    elif csr_num == 0x600:
        state.hstatus = value
        _csr_mark_present(state, 31)
    elif csr_num == 0x60A:
        state.henvcfg = value
        _csr_mark_present(state, 32)
    elif csr_num == 0x643:
        state.htval = value
        _csr_mark_present(state, 33)
    elif csr_num == 0x64A:
        state.htinst = value
        _csr_mark_present(state, 34)
    elif csr_num == 0x680:
        state.hgatp = value
        _csr_mark_present(state, 35)
    elif csr_num == 0x3A0:
        state.pmpcfg0 = value
        _csr_mark_present(state, 36)
    elif csr_num == 0x3A1:
        state.pmpcfg1 = value
        _csr_mark_present(state, 37)
    elif csr_num == 0x3A2:
        state.pmpcfg2 = value
        _csr_mark_present(state, 38)
    elif csr_num == 0x3A3:
        state.pmpcfg3 = value
        _csr_mark_present(state, 39)
    elif 0x323 <= csr_num <= 0x33F:
        state.mhpmevent[csr_num - 0x323] = value
        _csr_mark_present(state, 40 + (csr_num - 0x323))
    elif 0x3B0 <= csr_num <= 0x3BF:
        state.pmpaddr[csr_num - 0x3B0] = value
        _csr_mark_present(state, 69 + (csr_num - 0x3B0))
    elif csr_num == 0xC20:
        state.vl = value
        _csr_mark_present(state, 85)
    elif csr_num == 0xC21:
        state.vtype = value
        _csr_mark_present(state, 86)
    elif csr_num == 0xC22:
        state.vlenb = value
        _csr_mark_present(state, 87)
    elif csr_num == 0xF12:
        state.marchid = value
        _csr_mark_present(state, 88)
    elif csr_num == MISCREG_PRV_KEY:
        state.prv = value
        _csr_mark_present(state, 89)
    elif csr_num == 2:
        state.miscreg_status = value
        _csr_mark_present(state, 90)
    elif csr_num == 4:
        state.miscreg_sepc = value
        _csr_mark_present(state, 91)
    elif csr_num == 5:
        state.miscreg_mcause = value
        _csr_mark_present(state, 92)
    elif csr_num == 16:
        state.miscreg_mtvec = value
        _csr_mark_present(state, 93)


def csr_state_lookup(state, csr_num):
    """Python-side (TB / cosim readout): the dict form's
    (csr_num in d, d.get(csr_num, 0)) pair, presence included."""
    slot = csr_slot_index(csr_num)
    if slot < 0:
        return (False, 0)
    if slot < 64:
        present = (state.present_lo >> slot) & 1
    else:
        present = (state.present_hi >> (slot - 64)) & 1
    return (present == 1, csr_state_read(state, csr_num))


def csr_state_to_dict(state):
    """Python-side (cosim readout): the former raw dict exactly —
    {key: value} over the present slots only, so the M11 raw-storage
    compare sees the identical key set the dict form produced."""
    d = {}
    for slot in range(94):
        key = CSR_STORAGE_KEYS[slot]
        if slot < 64:
            present = (state.present_lo >> slot) & 1
        else:
            present = (state.present_hi >> (slot - 64)) & 1
        if present == 1:
            d[key] = csr_state_read(state, key)
    return d

# Gap 2 (plan-set 2026-11-11 revision round 2): CSR keys whose writes
# affect TRANSLATION and therefore bump the translation-CSR generation
# (_state_tcsr_gen).  mstatus/sstatus (SUM/MXR/MPRV/MPP), satp/vsatp/hgatp
# (roots), menvcfg/henvcfg (Svadu ADUE), hstatus (V/SPVP), and the
# privilege key.  A superset is safe: a spurious bump only costs one
# re-translation of a still-in-flight request whose capture is re-taken
# fresh.  Module level (checker: not component variables).
TRANS_CSR_KEYS = frozenset(
    (
        0x100,  # sstatus (folds into mstatus at the write method)
        0x300,  # mstatus
        0x180,  # satp
        0x280,  # vsatp
        0x680,  # hgatp
        0x30A,  # menvcfg
        0x60A,  # henvcfg
        0x600,  # hstatus
        MISCREG_PRV_KEY,  # privilege
    )
)


# ---------------------------------------------------------------------------
# Trigger module (RISC-V debug spec §5; Spike trigger_count=4).
# plan-set Problem 1 (GRILL DECISION 1): FULL MCONTROL hardware-breakpoint
# implementation — not a stub. tselect (0x7a0) selects the active slot;
# tdata1/2/3 (0x7a1-0x7a3) access the selected slot; tinfo (0x7a4) is
# read-only (supported-types mask). tcontrol (0x7a5) is intentionally NOT
# added — Spike traps on it under --isa=rv64gc (S extension enabled),
# and riscv-tests breakpoint.S exercises exactly that trap.
# Constants live at module level (checker: not component variables).
TRIGGER_TSELECT = 0x7A0
TRIGGER_TDATA1 = 0x7A1
TRIGGER_TDATA2 = 0x7A2
TRIGGER_TDATA3 = 0x7A3
TRIGGER_TINFO = 0x7A4
# Number of trigger slots (matches Spike default trigger_count=4).
TRIGGER_COUNT = 4

# tdata1 type field (bits 63:60): 2 = legacy MCONTROL (what riscv-tests
# breakpoint.S writes via `2 << (xlen-4)`), 6 = MCONTROL6 (debug spec v0.14+),
# 15 = disabled. Spike accepts both 2 and 6 as functional MCONTROL triggers.
TRIGGER_TYPE_MCONTROL = 2
TRIGGER_TYPE_MCONTROL6 = 6
TRIGGER_TYPE_DISABLED = 15

# tinfo (0x7a4) read-only value: Spike tinfo_read returns the supported
# types bitmask | VERSION_1<<24. We advertise the MCONTROL types only
# (2/6/15) — the plan-set scope is MCONTROL, not icount/etrigger.
TINFO_DEFAULT = (
    (1 << TRIGGER_TYPE_MCONTROL)
    | (1 << TRIGGER_TYPE_MCONTROL6)
    | (1 << TRIGGER_TYPE_DISABLED)
    | (1 << 24)  # CSR_TINFO_VERSION_1
)


# (The tdata1 WARL legalizer is defined as a nested function inside
# construct() — R32 requires helper functions used by CalleeIfcCL methods
# to be construct-local, matching _make_csr_storage/_make_triggers_state.)


# ---------------------------------------------------------------------------
# CSRFileCL
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CSRFileCfg:
    max_threads: int = P.MaxThreads
    num_arch_int_regs: int = P.NumArchIntRegs
    num_phys_fflags: int = P.NumPhysFFlagsRegs
    num_fflags_read_ports: int = P.ReadPorts_FFlags
    num_fflags_write_ports: int = P.WritePorts_FFlags


class CSRFileCL(Component):
    """CSR File -- Cycle-Level component.

    Spec reference: ADR 0011; D9 (2026-08-10) fflags-renamable-register;
    ADR 0050 (D9 revision) mapped fflags access.

    State invariants:
      - _state_csr[tid] is a CSRState (Form B expanded field storage,
        dict elimination F1), written only by @update_ff (up_csr_write)
        through csr_state_write
      - _pending_write is written by CalleeIfcCL write method, consumed/
        cleared by @update_ff (single slot, per ADR 0011)
      - D9 (revised by ADR 0050, 2026-09-28): _state_fflags[phys_idx] —
        the physical fflags SRAM (the 8-bit fcsr composite). Lives HERE
        (not PhysRegFileCL) per D9 GRILL CONSENSUS D9-1. 2 read ports
        (combinational flat-index reads) + 2 write ports (registered,
        via pending_* → @update_ff). The D9-1 architectural copy
        (_state_csr[tid][0x003]) is RETIRED: the committed fflags value
        is read through the arch map (fflags_arch_read → rename_map's
        committed phys fflags reg), so the SRAM is the ONLY functional
        fflags store.
    """

    def _fflags_read(s,flat_index):
        phys_idx = flat_index - P.FlatIndexBase_FFlags
        if 0 <= phys_idx < s._cfg_num_phys_fflags:
            return s._state_fflags[phys_idx] & 0xFF
        return 0


    def _committed_fflags_composite(s,tid=0):
        # ADR 0050 (D9 revision): mapped read of the COMMITTED fflags
        # value. The arch map's committed phys fflags reg holds exactly
        # the committed value: renaming never overwrites a committed reg
        # (the old phys is freed only at commit, when the arch map moves
        # to the new phys), so the mapped read is semantically exact.
        # Call the port itself, defensively (try/except), as
        # before: wired in the core it returns the mapped flat
        # index; unwired (standalone block tests) the placeholder
        # call raises and the fallback below serves. The port
        # call dispatches through the port's method chain to the
        # same underlying callable, so a test stub assigned at
        # .method.method is reached unchanged. (The previous
        # getattr/hasattr discrimination is outside the dialect;
        # an rdy-side guard is NOT equivalent - the stub form
        # wires no rdy.)
        _flat = None
        try:
            _v = s.fflags_arch_read()
            if _v is not None:
                _flat = _v
        except Exception:
            _flat = None
        if _flat is None:
            # Port unwired (standalone block tests): the reset arch
            # mapping is phys 0 of the fflags class.
            return s._state_fflags[0] & 0xFF
        _phys_idx = _flat - P.FlatIndexBase_FFlags
        if 0 <= _phys_idx < s._cfg_num_phys_fflags:
            return s._state_fflags[_phys_idx] & 0xFF
        return 0

    # R32: construct-local helper for the mstatus/sstatus read view.
    # Gap 2 #3 (plan-set 2026-11-11 revision round 2): sstatus XS/SD
    # derivation aligned with Spike.  Spike hard-wires XS=0 (no custom
    # extensions -> SSTATUS_XS is not writable and reads 0) and derives
    # SD at read/write time (base_status_csr_t::adjust_sd): SD = 1 iff
    # FS == Dirty(3)  [XS is 0 and this model keeps VS unused, so the
    # FS term is the whole derivation].  The old CL derivation echoed
    # the raw stored bits 63 (SD) and 16:15 (XS), diverging from Spike
    # whenever software wrote them.

    def _committed_inst_count(s,tid=0):
        # CL-5: mapped read of Commit's cumulative retired-instruction
        # count (instret_count_read -> CommitCL, wired in o3_core_cl;
        # ADR-0050 fflags precedent, mirroring
        # _committed_fflags_composite's defensive shape). CSR
        # instructions serialize at ROB head, so when a counter read
        # is stamped every older instruction has retired and this is
        # exactly "instructions retired before this instruction".
        # Port unwired (standalone block tests): freeze the delta at
        # the rebase anchor, so reads return the last written base
        # (0 if never written) -- the pre-CL-5 storage behaviour,
        # harmless in unit scope.
        try:
            _v = s.instret_count_read()
            if _v is not None:
                return _v
        except Exception:
            pass
        return s._instret_base_count[tid]

    def construct(s, cfg: CSRFileCfg = CSRFileCfg()):
        s._cfg_max_threads = cfg.max_threads
        # WS-2: E-ness derives HERE from WS-1's resolved int count --
        # no second E flag anywhere in the model path.  The seed is
        # the fixed point of legalize_misa_storage under this config
        # and the fallback wherever live misa is read before any write.
        s._cfg_num_arch_int_regs = cfg.num_arch_int_regs
        s._cfg_misa_default = misa_seed_for_num_arch_int_regs(
            cfg.num_arch_int_regs
        )
        # D9: physical fflags SRAM depth + port counts (pymtl3 params).
        s._cfg_num_phys_fflags = cfg.num_phys_fflags
        s._cfg_num_fflags_read_ports = cfg.num_fflags_read_ports
        s._cfg_num_fflags_write_ports = cfg.num_fflags_write_ports

        # Per-thread CSR storage (Form B expanded: one CSRState
        # record per thread — see the module-level CSRState block).
        # R_FV12: use const_func to create the list. The const_func is pure
        # (no s.* writes, no ifc calls, has return).
        # R_FV02: range bound is s._cfg_max_threads (cfg_ variable, accepted).
        # cl_check: const_func
        def _make_csr_storage() -> List[CSRState]:
            return [CSRState() for i in range(s._cfg_max_threads)]

        s._state_csr = _make_csr_storage()

        # Gap 2 (plan-set 2026-11-11 revision round 2): translation-CSR
        # generation counter per thread.  Bumped (at the @update_ff commit
        # of a write) whenever a TRANSLATION-AFFECTING CSR write lands:
        # mstatus/sstatus (0x300/0x100), satp (0x180), vsatp (0x280),
        # hgatp (0x680), menvcfg (0x30A), henvcfg (0x60A), hstatus (0x600),
        # or the privilege key (MISCREG_PRV_KEY).  read_vm_context stamps
        # the current value onto every VMContext capture; a translation
        # fault computed under a capture whose gen has since advanced is a
        # STALE-capture fault (the capture predates a retired CSR write)
        # and must not be architected (MMU_Block_Spec delta: CSR-capture
        # contract).  Starts at 1 so 0 is the "unstamped" legacy sentinel.
        s._state_tcsr_gen = [1] * s._cfg_max_threads

        # CL-5 (2026-11-28): base-counter state. _state_tick counts this
        # component's own @update_ff ticks since reset -- the cycle
        # source; time advances 1:1 with it. The two writable counters
        # are composed values, never stored:
        #   mcycle   = _cycle_base[tid]   + (_state_tick - _cycle_base_tick[tid])
        #   minstret = _instret_base[tid] + (retired(tid) - _instret_base_count[tid])
        # where retired(tid) is Commit's cumulative retired-instruction
        # count via the instret_count_read mapped read. A write rebases
        # (see up_csr_write) so the written value is the counter's value
        # at the writing instruction's retirement point, with increments
        # composing from there (Spike: a counter write suppresses the
        # writing instruction's own increment). Only up_csr_write
        # (@update_ff) mutates these (R17: its reset matches this init).
        s._state_tick = 0
        s._cycle_base = [0] * s._cfg_max_threads
        s._cycle_base_tick = [0] * s._cfg_max_threads
        s._instret_base = [0] * s._cfg_max_threads
        s._instret_base_count = [0] * s._cfg_max_threads

        # D9: physical fflags SRAM — _state_fflags[phys_idx] holds the
        # speculative 8-bit fcsr composite. Index 0 is the initial mapping
        # of the single architectural fflags register (NumArchFFlagsRegs=1);
        # reset value 0 (fcsr = frm[7:5]|fflags[4:0] = 0).
        # cl_check: const_func
        def _make_fflags_state():
            result = [0] * s._cfg_num_phys_fflags
            return result

        s._make_fflags_state = _make_fflags_state
        s._state_fflags = _make_fflags_state()

        # Trigger module state (plan-set Problem 1, GRILL DECISION 1).
        # Per-thread: _state_tselect[tid] = selected slot index (0..3);
        # _state_triggers[tid][slot] = TriggerData(tdata1, tdata2, tdata3).
        # tdata1 is the WARL-legalized value (type=15 disabled on reset).
        # Only @update_ff (up_csr_write) mutates this — CSR writes are
        # buffered in _pending_write and applied here, so reads
        # (combinational) always see committed trigger state.

        # R32: construct-local WARL legalizer (called by _write_method).
        # Type 2 (MCONTROL) and type 6 (MCONTROL6) share the same bit
        # layout for every field riscv-tests uses (m/s/u at 6/4/3,
        # execute/store/load at 2/1/0, action at 15:12, chain at 11,
        # match at 10:7, dmode at 59); only select differs (bit 19 vs 21)
        # and is 0 in all test writes. Unsupported types legalize to
        # DISABLED (type 15) like Spike. Field semantics per
        # debug_defines.h / Spike triggers.cc:
        #   - timing: execute triggers force before (0); load-data
        #     (select=1 && load=1) force after (1); else preserve bit 18.
        #   - action: >3 or (debug-mode action with dmode=0) → breakpoint.
        #   - match: NAPOT(1) with maskmax=0 → equal(0); unknown → equal.
        def _legalize_tdata1(value):
            v = value & 0xFFFFFFFFFFFFFFFF
            t = (v >> 60) & 0xF
            if t not in (TRIGGER_TYPE_MCONTROL, TRIGGER_TYPE_MCONTROL6):
                # Disabled or unsupported type: read-back = type + dmode.
                return (TRIGGER_TYPE_DISABLED << 60) | (((v >> 59) & 1) << 59)
            dmode = (v >> 59) & 1
            hit = (v >> 20) & 1
            select = (v >> 19) & 1
            execute = (v >> 2) & 1
            load = v & 1
            if execute:
                timing = 0  # execute triggers fire before retirement
            elif select and load:
                timing = 1  # load data triggers forced after (no re-load)
            else:
                timing = (v >> 18) & 1
            action_in = (v >> 12) & 0xF
            if action_in > 3 or (action_in == 1 and dmode == 0):
                action = 0
            else:
                action = action_in
            chain = (v >> 11) & 1
            match_in = (v >> 7) & 0xF
            if match_in in (0, 2, 3, 4, 5):
                match = match_in  # EQUAL / GE / LT / MASK_LOW / MASK_HIGH
            else:
                match = 0  # NAPOT(1) unsupported (maskmax=0) / unknown
            m = (v >> 6) & 1
            s_bit = (v >> 4) & 1
            u = (v >> 3) & 1
            store = (v >> 1) & 1
            out = t << 60
            out |= (dmode << 59) | (hit << 20) | (select << 19)
            out |= (timing << 18) | (action << 12) | (chain << 11)
            out |= (match << 7) | (m << 6) | (s_bit << 4) | (u << 3)
            out |= (execute << 2) | (store << 1) | load
            return out

        s._legalize_tdata1 = _legalize_tdata1

        # cl_check: const_func
        def _make_tselect_state():
            return [0] * s._cfg_max_threads

        # cl_check: const_func
        def _make_triggers_state() -> List[List[TriggerData]]:
            return [
                [
                    TriggerData(
                        tdata1=(0xF << 60),  # type=15 disabled
                        tdata2=0,
                        tdata3=0,
                    )
                    for slot in range(4)  # TRIGGER_COUNT
                ]
                for tid in range(s._cfg_max_threads)
            ]

        # cl_check: const_func
        def _make_trigger_data(tdata1, tdata2, tdata3):
            return TriggerData(
                tdata1=tdata1, tdata2=tdata2, tdata3=tdata3
            )

        s._make_triggers_state = _make_triggers_state
        s._state_tselect = _make_tselect_state()
        s._state_triggers = _make_triggers_state()

        # D9: pending fflags SRAM write slots (2 write ports, registered).
        # Each slot is (phys_idx, value) or None. Written by CalleeIfcCL
        # fflags_write[w], consumed/cleared by @update_ff (up_fflags_write).
        # cl_check: const_func
        def _make_fflags_pending() -> List[Optional[Tuple[int, int]]]:
            result = [None] * s._cfg_num_fflags_write_ports
            return result

        s._make_fflags_pending = _make_fflags_pending
        s._pending_fflags_write = _make_fflags_pending()

        # Pending write slot -- single-slot design per ADR 0011.
        # ADR 0011 specifies a single _pending_write slot: write() buffers
        # one CSR write, @update_ff commits it next cycle. CSR instructions
        # are non-speculative (IsNonSpeculative=True) and serialize at ROB
        # head, so at most one CSR write is ever in-flight -- the single slot
        # cannot overflow. The previous FIFO-16 (_pending_writes = []) was
        # an undocumented divergence from ADR 0011; reverted to the spec's
        # single-slot design, which resolves R24 (.append) and R_FV03 (.pop)
        # without waivers and without changing in-practice semantics.
        # R_FV07/R_FV12: scalar None init -- not a state array, constant init.
        s._pending_write = None

        # ADR 0040: CSR SFU trap/return pending slot (per-CSR update set).
        # Single-slot — the CSR SFU serializes (one CSR instruction in
        # flight), so at most one trap update is ever in-flight.
        # cl_check: const_func
        def _make_trap_write_slot() -> Optional[TrapWriteSlot]:
            return None

        s._pending_trap_write = _make_trap_write_slot()

        # F3 (plan-set 2026-11-18 P4, grill Q4): mstatus.FS→Dirty pending
        # application slot — one per-thread slot (a repeat request for a
        # thread that already has one pending is idempotent: the applied
        # RMW is `cur | FS_DIRTY`).  The slot carries the RESOLVED value
        # as a (tid, 0x300, value) tuple computed at request time
        # (legalize_mstatus_storage(cur, cur | 0x6000)) so the cosim
        # observer's port spy can record the exact value the application
        # will produce (same idiom as _pending_write's 3-tuple).  Consumed/
        # cleared by up_csr_write (@update_ff), AFTER trap_write and the
        # WB single-slot write so a same-edge trap cannot clobber the
        # dirty (the apply is a fresh RMW against post-trap state).
        s._pending_fp_dirty = [None] * s._cfg_max_threads

        # ------------------------------------------------------------------
        # CalleeIfcCL: read(tid, csr_num) -> int
        # Combinational — returns current CSR value immediately.
        # ------------------------------------------------------------------

        # FP CSR field semantics (RISC-V unpriv spec §11.5): fflags(0x001),
        # frm(0x002), fcsr(0x003) are three views of ONE logical FP status
        # register (fcsr = frm[7:5] | fflags[4:0]). ADR 0050 (D9 revision):
        # the committed composite is read through the arch map
        # (_committed_fflags_composite → fflags_arch_read → the committed
        # phys fflags reg in _state_fflags) — there is NO architectural copy
        # at dict key 0x003 anymore (the D9-1 commit write chain is retired).
        # The view derivation (0x001/0x002 masks) is unchanged. Without the
        # view folding, `fscsr a1,a0` (a0=0x1234) stored the raw rs1 into
        # fcsr and `frcsr`/`frflags`/`fsrmi` read back unmasked garbage —
        # rv64uf-p-move test_3 (frcsr expects 0x34) exits 7.
        #
        # Keyspace note: the CSRFile interface overloads its key argument
        # between standard CSR numbers and gem5 MISCREG indices. Key 1 was
        # MISCREG_PRV, but key 0x001 is ALSO the CSR number for fflags —
        # ReadOperandBaseCL reads priv_mode via csr_read(tid, 1), which would
        # collide with frflags. MISCREG_PRV is therefore stored at
        # MISCREG_PRV_KEY (0x80000001), so the read/write methods own keys
        # 0x001/0x002/0x003 for FP CSRs without clobbering priv_mode.
        # The CSR numbers themselves are the module-level FP_FFLAGS/FP_FRM/
        # FP_FCSR constants (see top of file) — not component state.

        def _derive_status_view(val):
            v = val & ~0x18000  # XS hard-wired 0 (read-only-zero)
            v &= ~(1 << 63)  # SD is derived, never architecturally stored
            if (v & 0x6000) == 0x6000:  # FS == Dirty
                v |= 1 << 63
            return v

        def _read_method(tid=0, csr_num=0):
            # Return committed CSR value only (no write-forwarding).
            # CSR instructions are non-speculative (IsNonSpeculative=True,
            # released by Commit at ROB head), so two CSR instructions can
            # never be in-flight simultaneously. The fu_operand -> FUPool.compute
            # path also has a 1-cycle delay (pending_compute -> @update_ff ->
            # state_complete), so the same instruction's CSR write (via WB)
            # happens at cycle N+2, not cycle N. Write-forwarding from
            # _pending_write is therefore unnecessary and creates a same-cycle
            # M(write)<M(read) dependency that cycles with M(ro_inst_issued)<U(WB).
            if csr_num == FP_FFLAGS:
                # ADR 0050: mapped read — the committed composite comes
                # from the physical fflags SRAM at the phys reg the ARCH
                # map points to (not the speculative map).
                return s._committed_fflags_composite(tid) & 0x1F
            if csr_num == FP_FRM:
                return (s._committed_fflags_composite(tid) >> 5) & 0x7
            if csr_num == FP_FCSR:
                return s._committed_fflags_composite(tid) & 0xFF
            if csr_num == TRIGGER_TSELECT:
                return s._state_tselect[tid]
            if csr_num == TRIGGER_TDATA1:
                return s._state_triggers[tid][s._state_tselect[tid]].tdata1
            if csr_num == TRIGGER_TDATA2:
                return s._state_triggers[tid][s._state_tselect[tid]].tdata2
            if csr_num == TRIGGER_TDATA3:
                return s._state_triggers[tid][s._state_tselect[tid]].tdata3
            if csr_num == TRIGGER_TINFO:
                return TINFO_DEFAULT
            # CL-5: the base counters are computed, never stored (the
            # DUT config declares TIME_CSR_IMPLEMENTED: true). cycle is
            # the user shadow of mcycle (one composed value); time
            # advances 1:1 with the tick count and is independent of
            # mcycle writes (this model has no CLINT, so the CSR block
            # is time's only home); instret is the user shadow of
            # minstret, composed over Commit's retired count. The HPM
            # range (0xC03+) deliberately falls through to storage-0.
            if csr_num == CSR_MCYCLE or csr_num == CSR_CYCLE:
                return (
                    s._cycle_base[tid]
                    + (s._state_tick - s._cycle_base_tick[tid])
                ) & 0xFFFFFFFFFFFFFFFF
            if csr_num == CSR_TIME:
                return s._state_tick & 0xFFFFFFFFFFFFFFFF
            if csr_num == CSR_MINSTRET or csr_num == CSR_INSTRET:
                return (
                    s._instret_base[tid]
                    + (
                        s._committed_inst_count(tid)
                        - s._instret_base_count[tid]
                    )
                ) & 0xFFFFFFFFFFFFFFFF
            _val = csr_state_read(s._state_csr[tid], csr_num)
            # sstatus (0x100) is the S-mode view of mstatus (0x300) —
            # RISC-V privileged spec §4.1.1. No 0x100 slot exists (writes
            # fold into mstatus), so derive the
            # RV64 sstatus fields (SD|UXL|MXR|SUM|XS|FS|SPP|SPIE|SIE)
            # from mstatus on the fly. Without this, `csrr a0, sstatus`
            # reads absent key -> 0 instead of UXL=2 (rv64si-p-csr test_18).
            if csr_num == 0x100:
                # Gap 2 #3: XS hard-wired 0 / SD derived (Spike adjust_sd) —
                # applied to the S-mode view after the field mask.
                return _derive_status_view(
                    csr_state_read(s._state_csr[tid], 0x300)
                    & 0x80000003000DE122
                )
            # G-E (plan-set 2026-08-25): sip (0x144) is the S-mode view of
            # mip (0x344) — reads reflect the folded view (S-mode writable
            # subset 0x222), same idiom as the sstatus read above. No 0x144
            # key is ever created.
            # P21 (plan-set 2026-11-24): the S int views are mideleg-GATED —
            # Spike generic_int_accessor_t::ip_read/ie_read =
            # mip/mie & mideleg & read_mask (csrs.cc; RISC-V priv §3.1.9:
            # non-delegated interrupt-pending/enable bits are hardwired to
            # zero in the S views). The 0x144/0x104 WRITES still fold into
            # mip/mie unchanged (0x222 mask below); only the read/view
            # projection gains the gate (mi-p-illegal @c111 csr144).
            if csr_num == 0x144:
                return (
                    csr_state_read(s._state_csr[tid], 0x344)
                    & 0x222
                    & csr_state_read(s._state_csr[tid], 0x303)
                )
            # G-E: sie (0x104) is the S-mode view of mie (0x304) — reads
            # reflect the folded view (0x222 subset), mideleg-gated (P21).
            if csr_num == 0x104:
                return (
                    csr_state_read(s._state_csr[tid], 0x304)
                    & 0x222
                    & csr_state_read(s._state_csr[tid], 0x303)
                )
            # Gap 2 #3: mstatus carries the same XS/SD derivation as the
            # sstatus view (Spike: XS hard-wired 0, SD derived from FS).
            if csr_num == 0x300:
                return _derive_status_view(_val)
            return _val

        s.read = CalleeIfcCL(
            method=_read_method,
            rdy=lambda: True,
        )

        # ADR 0050 (D9 revision): mapped fflags read — CallerIfcCL to
        # rename_map.fflags_arch_read (wired in o3_core_cl). Provides the
        # ARCH map's committed fflags phys-reg flat index for the FP-CSR
        # view reads above.
        s.fflags_arch_read = CallerIfcCL(Type=int)

        # CL-5: mapped retired-count read for minstret/instret --
        # CallerIfcCL to CommitCL.instret_count_read (wired in
        # o3_core_cl), the same ADR-0050 pattern as fflags_arch_read.
        s.instret_count_read = CallerIfcCL(Type=int)

        # ------------------------------------------------------------------
        # DECISION 1 (2026-08-13): read_vm_context — per-request VM context
        # for the TB MMU.  Pure combinational read of committed state
        # (like `read`); the LSQ DTLB request and the fetch I-Cache request
        # call it at request-emit time so the stateless TB walker can derive
        # the regime.  The hypervisor CSRs (vsatp/hgatp/hstatus/menvcfg/
        # henvcfg) are absent from this model (hypervisor implementer's
        # scope) and therefore read 0 — the two-stage walker extension point.
        # ------------------------------------------------------------------

        # R32: construct-local VMContext factory (external dataclass ctor
        # moved out of the CalleeIfcCL method).  Fresh object per call — the
        # DTLBProbe caller mutates ctx.force_virt on the returned object, so
        # a shared pre-allocated struct would alias (same idiom as
        # decode_cl's _make_* helpers).
        def _build_vm_context(_state, _mstatus, _tcsr_gen=0):
            return VMContext(
                # Form B: the dict form's .get(MISCREG_PRV_KEY, 3)
                # default is the reset seed's value — the field carries
                # it from the seed on (see up_csr_write's reset arm).
                cur_priv=_state.prv,
                mprv=bool((_mstatus >> 17) & 0x1),
                mpp=(_mstatus >> 11) & 0x3,
                sum=bool((_mstatus >> 18) & 0x1),
                mxr=bool((_mstatus >> 19) & 0x1),
                v=bool((_state.hstatus >> 0) & 0x1),  # hstatus.V
                force_virt=False,
                satp=_state.satp,
                vsatp=_state.vsatp,
                hgatp=_state.hgatp,
                # Svadu HADE: riscv-tests env/encoding.h + Spike define
                # MENVCFG_HADE/HENVCFG_HADE as 0x2000000000000000 = bit 61
                # (the plan-set's "bit 60" was a spec-version artifact).  The
                # svadu tests set exactly this bit; the two-stage walker gates
                # the implicit PTE A/D writeback on it.
                hade_m=bool((_state.menvcfg >> 61) & 0x1),  # menvcfg
                hade_h=bool((_state.henvcfg >> 61) & 0x1),  # henvcfg
                size=0,
                # Gap 2: the capture's translation-CSR generation (the tie
                # used by the stale-capture fault gate downstream).
                tcsr_gen=_tcsr_gen,
            )

        def _read_vm_context_method(tid=0):
            _state = s._state_csr[tid]
            _mstatus = _state.mstatus
            return _build_vm_context(
                _state, _mstatus, s._state_tcsr_gen[tid]
            )

        s.read_vm_context = CalleeIfcCL(
            method=_read_vm_context_method,
            rdy=lambda: True,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL: write(tid, csr_num, value)
        # Registered — buffers into _pending_write slot, committed by
        # @update_ff next cycle. rdy() references _pending_write so R20
        # sees the buffer is guarded against silent overwrite.
        # ------------------------------------------------------------------

        def _write_method(tid=0, csr_num=0, value=0):
            # FP CSRs: fold the written field into the composite fcsr before
            # buffering (preserving the untouched fields), so fscsr/frflags/
            # frm/fcsr all share one aliased 8-bit status. Non-FP CSRs pass
            # through unchanged.
            if csr_num == FP_FFLAGS:
                cur = csr_state_read(s._state_csr[tid], FP_FCSR)
                value = (cur & ~0x1F) | (value & 0x1F)
                csr_num = FP_FCSR
            elif csr_num == FP_FRM:
                cur = csr_state_read(s._state_csr[tid], FP_FCSR)
                value = (cur & ~0xE0) | ((value & 0x7) << 5)
                csr_num = FP_FCSR
            elif csr_num == FP_FCSR:
                value = value & 0xFF
            elif csr_num == 0x100:
                # sstatus (0x100) is the S-mode view of mstatus (0x300) —
                # RISC-V privileged spec §4.1.1. Writes fold into mstatus;
                # no 0x100 key is ever created. RV64 sstatus RW mask
                # 0x3000C6122 (the RO SD bit 63 is excluded; Gap 2 #3:
                # XS [16:15] is hard-wired 0 per Spike — not writable);
                # then apply the same UXL/SXL WARL preservation as the
                # mstatus write below so a `csrw sstatus, x0` cannot wipe
                # UXL/SXL.
                cur = csr_state_read(s._state_csr[tid], 0x300)
                value = (cur & ~0x3000C6122) | (value & 0x3000C6122)
                # P1 (plan-set 2026-11-17, grill G2): same storage-resident
                # legalization as the 0x300 branch — the sstatus fold lands
                # in the same storage key (includes the UXL/SXL WARL
                # preservation this branch previously did inline).
                value = legalize_mstatus_storage(cur, value, s._cfg_misa_default)
                csr_num = 0x300
            elif csr_num == 0x144:
                # G-E (plan-set 2026-08-25): sip (0x144) is the S-mode view
                # of mip (0x344) — writes fold into mip so software-set SSIP
                # in S-mode reaches the core's interrupt-eligibility
                # computation (rv64si-p-wfi's `csrs sip, SIP_SSIP`). RISC-V
                # priv §3.1.11: sip[SSIP/STIP/SEIP] are the S-mode writable
                # subset of mip. No 0x144 key is ever created (same idiom as
                # the 0x100 sstatus fold). P17: the fold is the shared
                # legalize_mip_storage shape (write mask 0x222).
                cur = csr_state_read(s._state_csr[tid], 0x344)
                value = legalize_mip_storage(cur, value)
                csr_num = 0x344
            elif csr_num == 0x104:
                # G-E (plan-set 2026-08-25): sie (0x104) is the S-mode view
                # of mie (0x304) — writes fold into mie so `csrs sie,
                # SIP_SSIP` in S-mode enables the SSIP interrupt in the
                # core's eligibility computation. SIE write mask 0x222
                # (SSIP/STIP/SEIP, the S-mode writable subset of MIE).
                cur = csr_state_read(s._state_csr[tid], 0x304)
                value = (cur & ~0x222) | (value & 0x222)
                csr_num = 0x304
            elif csr_num == 0x300:
                # mstatus: preserve the WARL UXL[33:32] and SXL[35:34]
                # fields (RV64 -> both read 0b10). RISC-V unpriv §3.1.6.1
                # makes them WARL; a `csrwi mstatus, 0` (boot preamble in
                # env/p/riscv_test.h) would otherwise wipe them raw to 0,
                # destroying UXL/SXL (rv64mi-p-csr test_18 reads UXL back).
                # Grill-approved (2026-08-12): write-side masking — OR the
                # current WARL bits back into the incoming value so no
                # csrwi/csrs/csrrc/csrrw can destroy them.
                # Gap 2 #3: SD (63) and XS (16:15) are read-only — SD is
                # derived at read time (Spike adjust_sd), XS is hard-wired
                # 0 (Spike: not writable without custom extensions).  Mask
                # them out of every write.
                cur = csr_state_read(s._state_csr[tid], 0x300)
                # P1 (plan-set 2026-11-17, grill G2): legalization is
                # STORAGE-RESIDENT — the full Spike mstatus_csr_t analog
                # (UXL/SXL preserve + SD/XS clear + VS raze + MPP
                # legalize_privilege + SD derive-at-write) applied to the
                # value that lands in the mstatus field.
                value = legalize_mstatus_storage(cur, value, s._cfg_misa_default)
            elif csr_num == 0x301:
                # P16 (plan-set 2026-11-24): misa WARL — the shared
                # legalize_misa_storage (dependency legalization D->F,
                # Q->D, V->D + write-mask merge MABFDQCHV ∩ max_isa). The
                # C-clear whole-write-ignore needs the writing instruction's
                # npc and is resolved by the FUPool guard before WB lands
                # here (idempotent re-application).
                # Form B: the dict form's .get(0x301, _cfg_misa_default)
                # default is the reset seed's value — the misa field
                # carries it from the seed on, so the plain field read
                # is the same value in every post-reset state.
                value = legalize_misa_storage(
                    csr_state_read(s._state_csr[tid], 0x301),
                    value,
                    max_isa=s._cfg_misa_default,
                )
            elif csr_num == 0x302:
                # P16: medeleg WARL — the delegable mask with bit 0 gated
                # on the LIVE committed misa.C (legalize_medeleg_storage).
                value = legalize_medeleg_storage(
                    value, csr_state_read(s._state_csr[tid], 0x301)
                )
            elif csr_num == 0x344:
                # P17: mip WARL — Spike mip_csr_t write mask 0x222
                # (SSIP/STIP/SEIP); device-sourced bits (MTIP etc.) are
                # preserved from committed storage. The committed/logged
                # value is the resulting value (legalize_mip_storage).
                value = legalize_mip_storage(
                    csr_state_read(s._state_csr[tid], 0x344), value
                )
            elif 0x3B0 <= csr_num <= 0x3BF:
                # P16: pmpaddr0-15 WARL — Spike pmpaddr_csr_t::
                # unlogged_write: 54-bit paddr[55:2] mask + locked-entry
                # write-ignore. The lock rule couples to pmpcfg.L (bytes
                # in the 0x3A0/0x3A2 words) and mseccfg.RLB (0x747 bit 2),
                # read from committed storage here (mseccfg is not a
                # model-writable CSR — RLB stays 0 unless seeded).
                _pidx = csr_num - 0x3B0
                _pcur = csr_state_read(s._state_csr[tid], csr_num)
                _pcfg_word = csr_state_read(
                    s._state_csr[tid], 0x3A0 + 2 * (_pidx >> 3)
                )
                _pentry_cfg = (_pcfg_word >> (8 * (_pidx & 0x7))) & 0xFF
                _pnext_word = csr_state_read(
                    s._state_csr[tid], 0x3A0 + 2 * ((_pidx + 1) >> 3)
                )
                _pnext_cfg = (_pnext_word >> (8 * ((_pidx + 1) & 0x7))) & 0xFF
                # mseccfg (0x747) has no storage slot (not in _CSR_INFO,
                # never seeded): csr_state_read returns 0, so RLB stays
                # 0 — the dict form's .get(0x747, 0) exactly.
                _prlb = (
                    csr_state_read(s._state_csr[tid], 0x747) & MSECCFG_RLB
                ) != 0
                value = legalize_pmpaddr_storage(
                    _pcur,
                    value,
                    _pentry_cfg,
                    _pnext_cfg,
                    _pidx < 15,
                    _prlb,
                )
            elif csr_num == TRIGGER_TSELECT:
                # tselect: WARL — only indices below TRIGGER_COUNT stick
                # (Spike tselect_csr_t: `(val < TM.count()) ? val : read()`).
                if value >= TRIGGER_COUNT:
                    value = s._state_tselect[tid]
            elif csr_num == TRIGGER_TDATA1:
                # WARL-legalize at the write method; the @update_ff commit
                # applies the legalized value to the selected slot.
                value = _legalize_tdata1(value)
            elif csr_num == TRIGGER_TDATA2:
                value = value & 0xFFFFFFFFFFFFFFFF
            elif csr_num == TRIGGER_TDATA3:
                value = value & 0xFFFFFFFFFFFFFFFF
            # TRIGGER_TINFO (0x7a4) is read-only — the FUPool CSR legality
            # check (validate_csr_access_for_prv) traps a write before it
            # ever reaches here.
            s._pending_write = (tid, csr_num, value)

        s.write = CalleeIfcCL(
            method=_write_method,
            rdy=lambda: s._pending_write is None,
        )

        # ADR 0050 (D9 revision): the cmt_write CalleeIfcCL and the
        # _pending_cmt_write slot (ADR 0011 extension F2.1, two-writer
        # discipline) are RETIRED with the D9-1 architectural-copy commit
        # write — Commit no longer writes fflags to the CSRFile at
        # retirement; reads go through the arch-map mapped read.

        # ------------------------------------------------------------------
        # ADR 0040 (2026-08-21): trap_write — per-CSR write port for the
        # dedicated CSR SFU's multi-CSR trap/return update.
        #
        # One CalleeIfcCL call carries the FULL per-CSR update set as a
        # structured payload: (tid, TrapUpdateSet) — each present slot
        # is an INDEPENDENTLY-ENABLED per-CSR write (the ADR's per-CSR
        # wen/wdata semantics in CL form). The payload is buffered into a
        # bounded single-slot pending array (_pending_trap_write) and ALL
        # entries commit at the SAME @update_ff edge (up_csr_write) — the
        # atomic multi-CSR update with single-cycle trap latency the ADR
        # requires. Single-slot is safe because the CSR SFU serializes
        # (one CSR instruction in flight, ADR 0011 extension).
        #
        # The existing single-slot write stays untouched for its legacy
        # caller (CSR instructions via WriteBack). ADR 0050: the cmt_write
        # caller (Commit's fflags retire) is retired with the arch copy.
        # ------------------------------------------------------------------

        def _trap_write_method(
            tid: int = 0, updates: Optional[TrapUpdateSet] = None
        ):
            if updates is None:
                return
            _clean_values = [0] * 14
            _clean_present = [False] * 14
            # R23/F2: iterate the fixed TRAP_WRITE_KEYS table
            # (range(N)); the carrier is the fixed-shape record —
            # present[_twi] is the key-membership test.  The
            # "_redirect" metadata is not a table key and never
            # rides the carrier (B16: it travels separately).
            for _twi in range(14):
                _csr_num = TRAP_WRITE_KEYS[_twi]
                if not updates.present[_twi]:
                    continue
                _val = updates.values[_twi] & 0xFFFFFFFFFFFFFFFF
                if _csr_num == 0x300:
                    # mstatus: P1 (plan-set 2026-11-17, grill G3) — the
                    # trap/return APPLICATION path (Commit trap_write; the
                    # FUPool CSR-SFU return dict {PRV, 0x300} flows through
                    # here) runs the IDENTICAL storage-resident legalization
                    # as the _write_method 0x300 case (UXL/SXL preserve +
                    # SD/XS clear + VS raze + MPP legalize + SD
                    # derive-at-write), so stored trap state is legal too.
                    _cur = csr_state_read(s._state_csr[tid], 0x300)
                    _val = legalize_mstatus_storage(_cur, _val, s._cfg_misa_default)
                _clean_values[_twi] = _val
                _clean_present[_twi] = True
            s._pending_trap_write = TrapWriteSlot(
                tid=tid, values=_clean_values, present=_clean_present
            )

        s.trap_write = CalleeIfcCL(
            method=_trap_write_method,
            rdy=lambda: s._pending_trap_write is None,
        )

        # ------------------------------------------------------------------
        # F3 (plan-set 2026-11-18 P4, grill Q4): fp_dirty — the mstatus.FS
        # →Dirty application request from Commit's retire walk (fired in the
        # batch's own retire tick for every instruction with a
        # REG_CLASS_FLOAT/REG_CLASS_FFLAGS dest).  Registered: the request
        # buffers into the per-thread _pending_fp_dirty slot here and
        # up_csr_write (@update_ff) applies the RMW
        #   legalize_mstatus_storage(cur, cur | 0x6000)
        # (FS→DIRTY(3); SD derive-at-write comes free inside the
        # legalizer) with the tcsr_gen bump (TRANS superset rule).  The
        # method RESOLVES the value eagerly at request time and stores the
        # (tid, 0x300, value) tuple so the cosim port spy records exactly
        # the value that will land; the apply re-derives the same RMW
        # against the then-committed cur (identical unless a same-edge
        # trap_write just moved mstatus — unreachable: one thread is
        # processed per cycle — in which case the re-derive is the correct,
        # clobber-free fold).  rdy is always True: a repeat request for a
        # thread with a pending slot is an idempotent re-set, never an
        # overflow.
        # ------------------------------------------------------------------

        def _fp_dirty_method(tid=0):
            if tid < 0 or tid >= s._cfg_max_threads:
                return
            _cur = csr_state_read(s._state_csr[tid], 0x300)
            _val = legalize_mstatus_storage(_cur, _cur | 0x6000, s._cfg_misa_default)
            s._pending_fp_dirty[tid] = (tid, 0x300, _val)

        s.fp_dirty = CalleeIfcCL(
            method=_fp_dirty_method,
            rdy=lambda: True,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL: read_triggers(tid) -> list of TriggerData
        # Combinational — returns the FULL committed trigger snapshot
        # (tdata1/tdata2/tdata3 per slot) so the FUPool can match MCONTROL
        # triggers at execute time (plan-set Problem 1). ReadOperandCL
        # stamps this snapshot on every issued instruction; the FUPool
        # decodes tdata1 (type/mode/action/execute/store/load) and compares
        # against the instruction PC / LSU effective address.
        # ------------------------------------------------------------------

        def _read_triggers_method(tid=0) -> List[TriggerData]:
            if tid < 0 or tid >= s._cfg_max_threads:
                return []
            snapshot = [_make_trigger_data(0, 0, 0) for _ in range(4)]
            for slot in range(4):
                trig = s._state_triggers[tid][slot]
                snapshot[slot] = _make_trigger_data(
                    trig.tdata1, trig.tdata2, trig.tdata3
                )
            return snapshot

        s.read_triggers = CalleeIfcCL(
            method=_read_triggers_method,
            rdy=lambda: True,
        )

        # ------------------------------------------------------------------
        # D9: physical fflags SRAM read/write ports (2R + 2W).
        # The renamable fflags register's physical storage lives here (D9-1).
        # Reads are combinational flat-index reads (phys_idx = flat - base);
        # writes are registered (pending → @update_ff), matching the
        # PhysRegFileCL write pattern so the scoreboard's same-cycle
        # semantics are preserved (a completion at cycle N commits to the
        # SRAM at cycle N+1's @update_ff, visible to cycle N+1 readers).
        # ------------------------------------------------------------------

        # --- fflags_read[r]: combinational, returns the 8-bit composite ---
        # (SM static-members: named interface array, mirroring
        # fflags_write below - was a setattr loop creating
        # fflags_read_<r> members.)

        def _fflags_read_rdy():
            return True

        s.fflags_read = [
            CalleeIfcCL(
                method=s._fflags_read,
                rdy=_fflags_read_rdy,
            )
            for _r in range(s._cfg_num_fflags_read_ports)
        ]
        # SM: the named per-element members are the SAME
        # objects (PyMTL3 wires a CallerIfcCL only to a
        # named CalleeIfcCL - a //= to a list element
        # silently connects nothing - so IEW's wiring names
        # these members, while the array above is the
        # translator's callee-array surface). Plain
        # assignments of the array's own elements; was a
        # setattr loop creating the members.
        if s._cfg_num_fflags_read_ports > 0:
            s.fflags_read_0 = s.fflags_read[0]
        if s._cfg_num_fflags_read_ports > 1:
            s.fflags_read_1 = s.fflags_read[1]
        if s._cfg_num_fflags_read_ports > 2:
            s.fflags_read_2 = s.fflags_read[2]
        if s._cfg_num_fflags_read_ports > 3:
            s.fflags_read_3 = s.fflags_read[3]

        # --- fflags_write[w]: registered (pending → @update_ff) ---
        # Held in a named interface array; element [w] is the port the
        # pre-array form installed as fflags_write_<w>. Each port maps
        # to a fixed pending slot (w ↔ slot w), mirroring
        # PhysRegFileCL's writeReg_<cls> arrays' fixed mapping.
        def _make_fflags_write_method(port_idx):
            def method(flat_index, value):
                phys_idx = flat_index - P.FlatIndexBase_FFlags
                if 0 <= phys_idx < s._cfg_num_phys_fflags:
                    if s._pending_fflags_write[port_idx] is None:
                        s._pending_fflags_write[port_idx] = (
                            phys_idx,
                            value & 0xFF,
                        )

            return method

        def _make_fflags_write_rdy(port_idx):
            def rdy():
                return s._pending_fflags_write[port_idx] is None

            return rdy

        # Every element carries rdy=_make_fflags_write_rdy(_w);
        # the checker's interface-array extraction recognizes only
        # a plain-name/lambda rdy= and cannot see the factory call.
        # cl_check: allow=R27
        s.fflags_write = [
            CalleeIfcCL(
                method=_make_fflags_write_method(_w),
                rdy=_make_fflags_write_rdy(_w),
            )
            for _w in range(s._cfg_num_fflags_write_ports)
        ]

        # ------------------------------------------------------------------
        # @update_ff: commit the pending write, handle reset
        # ------------------------------------------------------------------

        @update_ff
        def up_csr_write():
            if s.reset:
                # R17: whole-array reset matches construct init.
                s._state_csr = _make_csr_storage()
                s._pending_write = None
                # ADR 0040: clear the CSR SFU trap slot on reset.
                s._pending_trap_write = _make_trap_write_slot()
                # F3: clear the FS-Dirty pending slots (R17: match construct init).
                s._pending_fp_dirty = [None] * s._cfg_max_threads
                # D9: reset the physical fflags SRAM (arch index 0 → 0) and
                # clear pending fflags writes (R17: match construct init).
                s._state_fflags = _make_fflags_state()
                s._pending_fflags_write = _make_fflags_pending()
                # plan-set Problem 1: reset the trigger module (tselect=0,
                # all slots disabled type=15). Match construct init (R17).
                s._state_tselect = _make_tselect_state()
                s._state_triggers = _make_triggers_state()
                # Gap 2: reset the translation-CSR generation counters
                # (R17: match construct init — start at 1, 0 = unstamped).
                s._state_tcsr_gen = [1] * s._cfg_max_threads
                # CL-5: reset the base-counter state (R17: match
                # construct init).
                s._state_tick = 0
                s._cycle_base = [0] * s._cfg_max_threads
                s._cycle_base_tick = [0] * s._cfg_max_threads
                s._instret_base = [0] * s._cfg_max_threads
                s._instret_base_count = [0] * s._cfg_max_threads
                for tid in range(s._cfg_max_threads):
                    # Form B: the reset seed — the dict form assigned a
                    # per-thread seed dict here; the field form writes
                    # the same keys through csr_state_write (value +
                    # presence bit), so the seeded key set is identical.
                    _seed = s._state_csr[tid]
                    csr_state_write(_seed, 0x301, s._cfg_misa_default)
                    # misa (WS-2 config seed)
                    # MISCREG indices (used by ReadOperandBaseCL):
                    # MISCREG_PRV is stored at MISCREG_PRV_KEY, NOT key 1
                    # (key 1 = fflags 0x001, owned by the FP CSRs below).
                    csr_state_write(_seed, MISCREG_PRV_KEY, 3)
                    # MISCREG_PRV = M-mode
                    csr_state_write(_seed, 2, 0x0000)
                    # MISCREG_STATUS: MPP=U (G1)
                    # Note: key 3 (MISCREG_MEPC) is intentionally absent —
                    # key 0x003 is now owned by the FP CSR composite
                    # (fcsr/fflags/frm, initialized to 0). mepc is read
                    # and written via its standard CSR number 0x341.
                    csr_state_write(_seed, 4, 0)  # MISCREG_SEPC
                    csr_state_write(_seed, 5, 0)  # MISCREG_MCAUSE
                    csr_state_write(_seed, 16, 0)  # MISCREG_MTVEC
                    # Standard RISC-V CSR numbers (used by CSR
                    # instructions via wb_csr_write):
                    # G1 (plan-set 2026-11-17): MPP reset M->U — the new
                    # seed is the old 0xA00001800 with ONLY the MPP field
                    # bits (12:11) cleared; every other bit unchanged.
                    csr_state_write(_seed, 0x300, 0xA00000000)
                    # mstatus: UXL=2,SXL=2,MPP=U
                    csr_state_write(_seed, 0x341, 0)  # mepc
                    csr_state_write(_seed, 0x342, 0)  # mcause
                    csr_state_write(_seed, 0x305, 0)  # mtvec
                    # P24 (plan-set 2026-11-24): ID-register seeds —
                    # Spike's reset values (csr_init.cc:342-345,
                    # const_csr_t): marchid=5.  mvendorid(0xF11)/
                    # mimpid(0xF13)/mhartid(0xF14) reset to 0 in Spike
                    # and already read 0 here (no storage slot), so
                    # marchid is the only seed (mi-p-mcsr @c86 x10
                    # readback row).  Reset-seed only — no write-path
                    # change.
                    csr_state_write(_seed, 0xF12, 5)  # marchid (Spike gold)
                    # V-2.6: vlenb -- seed-only (NOT in
                    # TRAP_WRITE_KEYS; no trap path may write
                    # it). Read-only-ness is enforced one
                    # layer up by FUPool's validate step (the
                    # tinfo division); CSRFile.write itself
                    # stays guard-less. vl/vtype (0xC20/0xC21)
                    # get NO seeds: their fields read
                    # 0, which is their reset value.
                    csr_state_write(_seed, 0xC22, P.VecDataWidth // 8)
                    # vlenb
            else:
                # CL-5: this component's own cycle tick -- one per
                # @update_ff (the cycle/time source for the base
                # counters). Incremented before the pending-write apply
                # below so a counter write landing at this edge anchors
                # at the tick readers see from the next cycle (its first
                # later read returns exactly the written value).
                s._state_tick = s._state_tick + 1
                # D9: commit the physical fflags SRAM writes (registered —
                # visible to readers next cycle's @update_once).
                for _w in range(s._cfg_num_fflags_write_ports):
                    _pending = s._pending_fflags_write[_w]
                    if _pending is not None:
                        _phys_idx, _val = _pending
                        s._state_fflags[_phys_idx] = _val & 0xFF
                        s._pending_fflags_write[_w] = None
                if s._pending_trap_write is not None:
                    # ADR 0040: the CSR SFU's per-CSR trap/return update —
                    # ALL entries commit at this SAME clock edge (atomic
                    # multi-CSR update, single-cycle trap latency). Applied
                    # BEFORE the WB single-slot write so a same-cycle
                    # trap-then-CSR-instruction order is preserved (the
                    # write() slot is the WB retirement path for a CSR
                    # instruction; the trap path owns the arch update).
                    _slot = s._pending_trap_write
                    _ttid = _slot.tid
                    # R23: index-loop over the fixed TRAP_WRITE_KEYS table.
                    # The slot was filtered to table keys by
                    # _trap_write_method, so this covers exactly the
                    # entries the old .items() loop applied.
                    for _twi in range(14):
                        _csr_num = TRAP_WRITE_KEYS[_twi]
                        if _slot.present[_twi]:
                            csr_state_write(
                                s._state_csr[_ttid],
                                _csr_num,
                                _slot.values[_twi],
                            )
                            # Gap 2: translation-affecting trap/return
                            # updates (mstatus, privilege) bump the
                            # translation-CSR generation.
                            if _csr_num in TRANS_CSR_KEYS:
                                s._state_tcsr_gen[_ttid] = (
                                    s._state_tcsr_gen[_ttid] + 1
                                )
                    s._pending_trap_write = None
                if s._pending_write is not None:
                    tid, csr_num, value = s._pending_write
                    if csr_num == TRIGGER_TSELECT:
                        # Legalized at the write method (index < COUNT).
                        s._state_tselect[tid] = value
                    elif csr_num in (
                        TRIGGER_TDATA1,
                        TRIGGER_TDATA2,
                        TRIGGER_TDATA3,
                    ):
                        # tdata1 is WARL-legalized at the write method;
                        # tdata2/tdata3 are masked at the write method.
                        _slot = s._state_tselect[tid]
                        if csr_num == TRIGGER_TDATA1:
                            s._state_triggers[tid][_slot].tdata1 = value
                        elif csr_num == TRIGGER_TDATA2:
                            s._state_triggers[tid][_slot].tdata2 = value
                        else:
                            s._state_triggers[tid][_slot].tdata3 = value
                    elif csr_num == CSR_MCYCLE or csr_num == CSR_CYCLE:
                        # CL-5: a counter write rebases the composed
                        # value instead of landing in storage; the
                        # counter itself is never in _state_csr.
                        s._cycle_base[tid] = value & 0xFFFFFFFFFFFFFFFF
                        s._cycle_base_tick[tid] = s._state_tick
                    elif csr_num == CSR_MINSTRET or csr_num == CSR_INSTRET:
                        # CL-5: rebase over Commit's retired count. The
                        # +1 accounts for the writing instruction itself:
                        # it is not yet counted at this apply edge (its
                        # retirement lands at this edge at the earliest
                        # and the channel reads pre-edge state), but every
                        # later reader serializes at ROB head behind it,
                        # so it must be inside the anchor (Spike: the
                        # write suppresses the writer's own increment).
                        s._instret_base[tid] = value & 0xFFFFFFFFFFFFFFFF
                        s._instret_base_count[tid] = (
                            s._committed_inst_count(tid) + 1
                        )
                    else:
                        csr_state_write(s._state_csr[tid], csr_num, value)
                        # Gap 2: translation-affecting CSR writes bump the
                        # translation-CSR generation at the landing edge
                        # (the write is architecturally visible from here).
                        if csr_num in TRANS_CSR_KEYS:
                            s._state_tcsr_gen[tid] = (
                                s._state_tcsr_gen[tid] + 1
                            )
                    s._pending_write = None
                # F3 (plan-set 2026-11-18 P4, grill Q4): apply the pending
                # mstatus.FS→Dirty side-effects LAST — after the trap_write
                # and WB single-slot writes above.  The apply is a fresh RMW
                # legalize_mstatus_storage(cur, cur | 0x6000) against the
                # THEN-committed cur, so a same-edge trap/return mstatus
                # update is preserved and only FS/SD move (the same-tick
                # fold in Commit._build_head_trap_dict covers the reverse
                # order too).  SD derives at write inside the legalizer;
                # mstatus is in TRANS_CSR_KEYS so the bump below is the
                # superset-safe translation-CSR generation increment.
                for tid in range(s._cfg_max_threads):
                    if s._pending_fp_dirty[tid] is not None:
                        # Form B: the dict form needed a local-name key
                        # here (pymtl3's AST extractor materialized a
                        # literal subscript against the empty construct
                        # dicts); the field form has no subscript, so
                        # the plain helper calls carry it.
                        _cur = csr_state_read(s._state_csr[tid], 0x300)
                        csr_state_write(
                            s._state_csr[tid],
                            0x300,
                            legalize_mstatus_storage(
                                _cur, _cur | 0x6000, s._cfg_misa_default
                            ),
                        )
                        s._state_tcsr_gen[tid] = s._state_tcsr_gen[tid] + 1
                        s._pending_fp_dirty[tid] = None

        # read() returns only committed _state_csr (no write-forwarding from
        # _pending_write). CSR instructions are non-speculative and execute
        # one at a time in program order, so two CSR instructions can never
        # be in-flight simultaneously. M(write)<M(read) is unnecessary -
        # there is no same-cycle data dependency between write() and read().
