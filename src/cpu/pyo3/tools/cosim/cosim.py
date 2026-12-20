#!/usr/bin/env python3
"""cosim — online strict-lockstep Spike co-simulation driver.

ADR-0013 / plan-set ``2026-09-11-plan-set-spike-cosim.md`` **Task B**
(``sa-cosim-driver``).  This module *is* the co-simulation: it replaces the
post-hoc text diff of ``tools/diag/diff_spike.py`` with a fail-fast, per
retired instruction checker.

Placement and ownership (D13/D14)
--------------------------------
The driver builds the testbench exactly the way ``tools/diag/commit_log.py``
does — ``O3CoreBareMetalTbCL`` + ``apply(DefaultPassGroup())`` + ``sim_reset()``
+ ``wire_handlers()`` + ``load_elf()`` — and then **owns** the
``for cycle: sim_tick()`` loop.  It is a pure consumer: no CL model edit, no
pymtl3 ``@update_once``, no Spike/fork edit, so it cannot perturb the model's
schedule (D13).  The CL side of every compare comes from
``o3_testbench.cosim_cl_readout`` (Task C), i.e. from the CL's own committed
ROB/PRF/CSR/SQ state (D2).

Compare pipeline (the order is the order the decisions are realized)
-------------------------------------------------------------------
per CL retirement::

  1  capture_retire_window() BEFORE sim_tick() — EVERY live ROB entry keyed
     by seqnum (batch commit retires up to commitWidth entries in ONE tick;
     head-only capture loses the younger batch members).  dest values + priv
     ride each snapshot; read_committed_write_set() assembles per entry
     AFTER, detector AFTER   (D14/D16)
  2  SC (D19, revised 2026-09-12): DEFAULT = leave Spike's own reservation in
     charge (nothing armed = natural), then let the generic int-write compare
     CHECK its rd against the CL's.  Opt-in diagnostic sources arm
     set_sc_verdict(): 'cl' = back-annotate the CL's rd, 'always' = cfg
     .sc_verdict (1 pass / 0 fail / -1 natural)      (D7, D19)
  3  spike.step_one(); absorb non-matching PCs iff the skipped record is a
     true NOP (empty everything + fall-through + ADR-0012 class)  (D11/D12)
  4  encoding / priv                                   (D1/D10)
  5  trap composite: trapped, cause/tval/tval2/tinst, and the D8 structural
     assertion that the faulting insn has no dest/no store  (D8)
  6  int writes, FP writes (raw 64-bit)                       (D1/D10)
  7  CSR writes + the fflags composite's M3 three-view reconciliation and
     the P19 R-A alias-view reconciliation (sie/sip/sstatus), after the D9
     exclusions + the mappings in ``MAPPINGS``  (D9)
  8  store write sets as two ordered byte-lane streams inside a bounded skew
     window, PA<->PA after norm_pa()               (D3/D16/D17, finding 1)
  9  termination: the CL drives the stop, then Spike must reach the same end
     within ``term_bound`` insns                    (D-termination)

Enable/disable (D21): this module does nothing on import beyond path setup —
no Spike import, no TB construction.  A normal CL run is only co-simmed when
``PYO3_COSIM=1`` is in the environment or ``run_cosim.py`` is invoked
explicitly.

Bar (D22): a *debug lens*, green required only on the named ``-p-`` seed set
(``rv64ui-p-add``, ``-and``, ``-rvc``, ``-fmadd``, ``-lrsc``).  A mismatch is
always reported with both sides' values; nothing here ever suppresses one.
"""

from __future__ import annotations

import os
import random
import sys
import time
from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Any,
    Dict,
    List,
    Optional,
    Tuple,
)

U64 = 0xFFFFFFFFFFFFFFFF

# ---------------------------------------------------------------------------
# Path setup (same convention as tools/diag/commit_log.py)
# ---------------------------------------------------------------------------
_HERE = os.path.dirname(os.path.abspath(__file__))


def _find_up(start: str, *markers: str) -> str | None:
    """Walk up from *start* looking for a directory containing all *markers*."""
    d = os.path.abspath(start)
    for _ in range(8):
        if all(os.path.exists(os.path.join(d, m)) for m in markers):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return None


def resolve_dirs() -> tuple[str, str, str]:
    """(pymtl3 dir, riscv-tests/isa dir, spike pycosim dir).

    ``PYO3_PYMTL3_COPY`` selects a sub-agent copy (tools/make_pymtl3_copy.sh);
    otherwise the canonical ``src/cpu/pyo3/pymtl3`` is used.
    """
    pymtl3_dir = os.environ.get("PYO3_PYMTL3_COPY")
    if not pymtl3_dir:
        # tools/cosim/ -> ../../pymtl3
        pymtl3_dir = os.path.abspath(os.path.join(_HERE, "..", "..", "pymtl3"))
        if not os.path.isdir(os.path.join(pymtl3_dir, "o3_testbench")):
            # running from inside a copy whose root is our parent's parent
            alt = _find_up(_HERE, "o3_testbench", "o3")
            if alt:
                pymtl3_dir = alt
    pyo3_root = _find_up(pymtl3_dir, "riscv-tests") or _find_up(
        _HERE, "riscv-tests"
    )
    if pyo3_root is None:
        raise RuntimeError(
            "cannot locate src/cpu/pyo3 (riscv-tests not found)"
        )
    return (
        pymtl3_dir,
        os.path.join(pyo3_root, "riscv-tests", "isa"),
        os.path.join(pyo3_root, "riscv-isa-sim", "pycosim"),
    )


PYMTL3_DIR, RISCV_TESTS_DIR, SPIKE_DIR = resolve_dirs()


def _import_pymtl3():
    for p in (
        PYMTL3_DIR,
        os.path.join(PYMTL3_DIR, "pyisa"),
        os.path.join(PYMTL3_DIR, "pyisa", "out"),
    ):
        if p not in sys.path:
            sys.path.insert(0, p)
    from o3.csr_file_cl import MISCREG_PRV_KEY  # noqa: F401
    from o3_testbench.cosim_cl_readout import (  # noqa: F401
        EXCLUDED_CSR_NUMS,
        CosimClReadout,
        norm_pa,
        read_committed_csrs,
    )
    from o3_testbench.o3_core_bare_metal_tb_cl import (  # noqa: F401
        O3CoreBareMetalTbCL,
        read_elf_entry,
    )
    from pymtl3 import DefaultPassGroup  # noqa: F401

    return dict(
        DefaultPassGroup=DefaultPassGroup,
        MISCREG_PRV_KEY=MISCREG_PRV_KEY,
        EXCLUDED_CSR_NUMS=EXCLUDED_CSR_NUMS,
        CosimClReadout=CosimClReadout,
        norm_pa=norm_pa,
        read_committed_csrs=read_committed_csrs,
        O3CoreBareMetalTbCL=O3CoreBareMetalTbCL,
        read_elf_entry=read_elf_entry,
    )


def _import_spike():
    if SPIKE_DIR not in sys.path:
        sys.path.insert(0, SPIKE_DIR)
    import pyspike_cosim  # noqa: F401

    return pyspike_cosim


# ---------------------------------------------------------------------------
# CSR / register constants used by the mappings
# ---------------------------------------------------------------------------
CSR_FFLAGS = 0x001
CSR_FRM = 0x002
CSR_FCSR = 0x003
REG_INT = 0  # Spike kind / CL REG_CLASS_INT
REG_FP = 1  # Spike kind / CL REG_CLASS_FLOAT
REG_CSR = 4  # Spike kind (CL CSRs ride csr_writes instead)

# RISC-V unpriv §11.5 — fflags(0x001)/frm(0x002)/fcsr(0x003) are three views
# of ONE logical FP status register (fcsr = frm[7:5]|fflags[4:0]).  View
# widths used by M3's three-view reconciliation (P12).
FP_VIEW_MASKS = {CSR_FFLAGS: 0x1F, CSR_FRM: 0x07, CSR_FCSR: 0xFF}

# ---------------------------------------------------------------------------
# P19 (2026-11-24) R-A/R-B — alias-view CSR families (the G-E fold idiom).
# The CL folds sie/sip/sstatus WRITES into mie/mip/mstatus and never creates
# a 0x104/0x144/0x100 storage key (csr_file_cl._write_method); Spike can log
# the VIEW write alongside the composite (sie_csr_t::unlogged_write logs BOTH
# 0x104 and 0x304 — csrs.cc).  This generalizes P12's M3 reconciliation to
# those families: a composite write record (0x304/0x344/0x300) also derives
# record-attributed VIEW entries so Spike's per-view logs become two-sided
# value compares, and any remaining one-sided tiebreak reads the architectural
# FOLDED read (csr_file.read(tid,num)) — never the raw _state_csr dict.
# ---------------------------------------------------------------------------
CSR_SSTATUS = 0x100
CSR_SIE = 0x104
CSR_SIP = 0x144
CSR_MSTATUS = 0x300
CSR_MIE = 0x304
CSR_MIP = 0x344
CSR_MIDELEG = 0x303  # P21: the gate on the derived sie/sip views

SIE_SIP_VIEW_MASK = 0x222  # SSIP|STIP|SEIP — the G-E S-view subset
SSTATUS_VIEW_MASK = 0x80000003000DE122  # the CL read-view mask (mstatus S-view)

# composite -> the fold-idiom view its write record derives (R-A)
ALIAS_VIEW_OF = {CSR_MIE: CSR_SIE, CSR_MIP: CSR_SIP, CSR_MSTATUS: CSR_SSTATUS}

# per-view normalization masks (M3's FP_VIEW_MASKS plus the alias views)
VIEW_MASKS = {
    **FP_VIEW_MASKS,
    CSR_SIE: SIE_SIP_VIEW_MASK,
    CSR_SIP: SIE_SIP_VIEW_MASK,
    CSR_SSTATUS: SSTATUS_VIEW_MASK,
}

# sources of record-attributed VIEW entries (derived from a composite write)
DERIVED_VIEW_SOURCES = ("entry_fflags", "alias_view")


def sstatus_read_view(mstatus_val: int) -> int:
    """The CL's sstatus read view of an mstatus value (R-A, sstatus row).

    Exact mirror of the csr_file_cl._read_method 0x100 branch:
    ``_derive_status_view(val & 0x80000003000DE122)`` — S-view field mask,
    XS hard-wired 0 (read-only-zero), SD derived (SD = 1 iff FS == Dirty,
    Spike base_status_csr_t::adjust_sd).
    """
    v = mstatus_val & SSTATUS_VIEW_MASK
    v &= ~0x18000  # XS hard-wired 0
    v &= ~(1 << 63)  # SD is derived, never read raw
    if (v & 0x6000) == 0x6000:  # FS == Dirty
        v |= 1 << 63
    return v


def view_value(view_num: int, val: int) -> int:
    """Normalize one side of a derived-view compare to the view's semantics."""
    if view_num == CSR_SSTATUS:
        return sstatus_read_view(val)
    return val & VIEW_MASKS[view_num]


# D9 — timing/counter CSRs are excluded on BOTH sides.  Task C's
# EXCLUDED_CSR_NUMS is folded in; the union adds the machine-side counters
# (mcycle 0xB00 / minstret 0xB02 / mhpmcounter* 0xB03..0xB1F), which a
# CPI=1-vs-cycle-accurate mismatch can never agree on.
COUNTER_CSRS = frozenset(
    {0xC00, 0xC01, 0xC02, 0xB00, 0xB02, 0xB80, 0xB82}
    | set(range(0xC03, 0xC20))
    | set(range(0xB03, 0xB20))
)

# ---------------------------------------------------------------------------
# The mapping table (plan Task-B item 7: "document each mapping in one table")
# ---------------------------------------------------------------------------
MAPPINGS = [
    (
        "M1",
        "counter CSR exclusion",
        "drop csr_num in {cycle 0xC00, time 0xC01, instret 0xC02, mcycle "
        "0xB00, minstret 0xB02, hpm*/mhpm* 0xC03-0xC1F, 0xB03-0xB1F} from "
        "BOTH sides before the CSR compare (D9: CPI=1 Spike vs cycle-accurate "
        "CL can never agree). Measured: Spike logs none of these in a -p- run, "
        "so M1 is preventive.",
    ),
    (
        "M2",
        "priv pseudo-CSR",
        "the CL's internal key MISCREG_PRV_KEY = 0x80000001 is not a RISC-V "
        "CSR. It is dropped from the CL's csr_writes and compared instead as "
        "the `priv` FIELD against Spike StepRecord.priv (= last_inst_priv, the "
        "privilege the retiring instruction EXECUTED in). The CL side is the "
        "PRE-tick value captured by Task C's capture_head (single-sourced in "
        "cosim_cl_readout): a POST-tick read is already the NEW privilege on "
        "an mret/ecall record, which mismatches last_inst_priv by one "
        "instruction.",
    ),
    (
        "M3",
        "fcsr composite -> Spike's separate fflags/frm/fcsr writes",
        "the CL carries fflags in the 8-bit fcsr composite "
        "(frm[7:5]|fflags[4:0]) written to CSR 0x003 with source "
        "'entry_fflags' (D10). Spike logs the same architectural effect as "
        "type-4 CSR writes to the individual views (0x001 fflags / 0x002 frm "
        "/ 0x003 fcsr), and only on the ops that actually write them "
        "(FP_HANDLE_EXCEPTIONS etc.). M3 is FULL THREE-VIEW RECONCILIATION "
        "(P12): the record's composite c derives fflags=c&0x1F <-> 0x001 "
        "(existing), frm=(c>>5)&7 <-> 0x002, fcsr=c&0xFF <-> 0x003 "
        "(if-logged: compared only when Spike logged a 0x003 write), fed "
        "into the CSR write-set compare as record-attributed CL entries "
        "(source 'entry_fflags') so Spike's frm/fflags writes become "
        "two-sided value compares. Untouched views on a view-write settle "
        "via M3's resulting-state rule: the CL's derived view value must "
        "equal Spike's *resulting* committed view (get_csr) — an inert "
        "same-value write by the CL's renamable fflags class (ADR 0007) is "
        "not an architectural difference, a different value is. The "
        "pre-P12 'fflags-composite-frm-bits' tripwire is RETIRED: the "
        "composite's frm[7:5] bits ARE the D9 contract, reconciled as the "
        "0x002 view above.  P19 R-A GENERALIZES this reconciliation to the "
        "alias-view families (the G-E fold idiom): a composite write record "
        "to mie(0x304)/mip(0x344)/mstatus(0x300) also derives "
        "record-attributed view entries — sie(0x104)=v&0x222&mideleg, "
        "sip(0x144)=v&0x222&mideleg (P21: the S int views are mideleg-gated, "
        "Spike generic_int_accessor_t::ip_read/ie_read; priv §3.1.9), "
        "sstatus(0x100)=the CL read view "
        "(sstatus_read_view: S-view mask 0x80000003000DE122, XS hard-wired "
        "0, SD derived from FS) — fed into the CSR write-set compare so "
        "Spike's per-view logs (e.g. sie_csr_t logs 0x104 AND 0x304) become "
        "two-sided value compares.  Derived entries settle one-sided exactly "
        "like the FP views: M3's resulting-state rule (the CL's derived view "
        "value must equal Spike's committed view (get_csr), masked to the "
        "view) — Spike's composite-side logs already match the CL record "
        "identity, and the composite entry itself stays a full-value "
        "record compare.",
    ),
    (
        "M4",
        "CL read-form CSR writeback is inert",
        "the model's WriteBack calls wb_csr_write for EVERY CSR instruction, "
        "including the read-only encodings (CSRRS/CSRRC with rs1=x0, "
        "CSRRSI/CSRRCI with uimm=0); Spike performs no CSR write there and "
        "logs none. For such a record the CL's matching 0x31:20-csr_num "
        "'wb_write' entry is dropped from the write-set compare — but its "
        "value is still checked against Spike's committed value of that CSR "
        "(get_csr), so a wrong value cannot hide behind M4.",
    ),
    (
        "M5",
        "x0 writes",
        "Spike's cosim capture skips key 0 = (num 0, kind INT) (x0 is inert); "
        "the CL drops x0 dests upstream (ADR 0012). The driver asserts any "
        "CL x0 int write it does see carries 0, then drops it.",
    ),
    (
        "M6",
        "PA width",
        "PA<->PA is compared after norm_pa() = & 0xFFFFFFFF on BOTH sides "
        "(D17 + Task C finding: the TB masks every PA to 32 bits in "
        "_norm_addr because the Sv39 walker yields Python-signed ints; "
        "Spike logs full 64-bit PAs).",
    ),
    (
        "M7",
        "store stream unit",
        "both store streams are flattened to an ordered (pa_norm, byte) lane "
        "sequence, little-endian, byte i of `data` at pa_norm+i — the rule "
        "the TB's mem_write() and Spike's cosim_log_store() both actually "
        "implement. One representation covers Spike's <=8-byte fragments "
        "(mmu.cc) and the CL's page-crossing fragments, which carry the FULL "
        "logical store_data on both fragments (sq_store_cl.py:2403-2426), "
        "without any side-specific merge rule.",
    ),
    (
        "M8",
        "exit/tohost store",
        "the terminating store to tohost is SUPPRESSED by the TB (it is what "
        "halts the run) but is a real store in Spike's memory, so it is "
        "excluded from the lane compare on BOTH sides and instead verified "
        "explicitly at termination (CL exit event data/size vs Spike's store "
        "record + exit-code mapping CL_exit == (Spike_exit<<1)|1).  P18: the "
        "exclusion is keyed to the tohost magic CELL = the 8 bytes at "
        "exit_pa (write_tohost writes it as two stores: sw TESTNUM, tohost + "
        "sw zero, tohost+4) — every lane with pa in [exit_pa, exit_pa+8), "
        "including Spike fragments OVERLAPPING the cell and CL store events "
        "alike, is excluded from the ordered lane compare on BOTH sides; the "
        "termination check compares only the bytes the CL exit event covers "
        "against the assembled Spike cell (the sw zero half is not asserted).",
    ),
    (
        "M9",
        "loads",
        "Spike's mem_reads carry (va,pa,size) and no data; the CL's load "
        "stream is not collected (Task C). Loads are proven through their "
        "destination-register write (plan 1.1), so mem_reads is diagnostic "
        "only and is never diffed.",
    ),
    (
        "M10",
        "cbo / hint",
        "CL cbo_hint events (cbo.inval/clean/flush) are cache-hint no-ops: "
        "the TB writes no memory, so they never enter the lane stream. "
        "cbo_zero enters as 64 zero lanes at the block-aligned PA (Task C "
        "already applies the TB's block alignment).",
    ),
    (
        "M11",
        "one-sided CSR write -> resulting-state tiebreak",
        "when exactly ONE side logged a write to a CSR on this instruction, "
        "the write-set difference alone does not prove an architectural "
        "difference: the CL's trap dict only carries mtval/mtval2/mtinst when "
        "the corresponding fault field is nonzero (commit_cl.py:2499 "
        "'if not _is_int and fault_addr != 0'), while Spike's take_trap "
        "writes them unconditionally, so a same-value (inert) one-sided write "
        "is a representation artifact. The driver therefore reads BOTH "
        "models' committed CSR state (Spike get_csr(), CL via Task C "
        "read_committed_csrs = csr_file._state_csr RAW storage, EXCEPT the "
        "FP views 0x001/0x002/0x003 AND the fold-idiom alias views "
        "0x100/0x104/0x144 (P19 R-B) which route through the ADR-0050 mapped "
        "read csr_file.read(tid,num) — never the raw dict, whose key 0x002 "
        "is the legacy MISCREG_STATUS reset seed, not frm, and whose "
        "0x100/0x104/0x144 keys the CL never creates at all (the G-E fold: "
        "sstatus/sie/sip writes land in mstatus/mie/mip). The tiebreak is a "
        "VALUE compare of that folded read against Spike's committed state, "
        "so a wrong fold value still mismatches — no allowlisting) and reports a "
        "mismatch unless they agree. Two-sided writes are still compared "
        "value-for-value in the write set, and the trap's own cause/tval "
        "fields are compared directly, so a wrong mtval is still reported "
        "(with both resulting values). NOT an allowlist: no CSR name is ever "
        "excused by identity. M11b covers the sub-case where the CSR is not "
        "addressable in EITHER machine (Spike get_csr throws and the CL has no "
        "key) — an unobservable write on both sides, e.g. Spike's "
        "unconditional mtval2/minst zero-writes with EXT_H off.",
    ),
    (
        "M12",
        "Spike FP writes are 128-bit freg_t",
        "riscv/decode.h:20 typedefs freg_t = float128_t, so an S/D FP write "
        "carries a NaN-box marker (all-ones or all-zeros) in val_hi. The "
        "compared FP value is reg_writes[].val = v[0], raw 64-bit, exactly as "
        "D10 asks; a val_hi that is neither all-ones nor all-zeros IS a real "
        "Q-precision (128-bit) write and is reported as out-of-v1-scope.",
    ),
    (
        "M13",
        "SC verdict (D19, revised 2026-09-12): default = Spike-natural + CHECK",
        "the DEFAULT (sc_verdict_source='spike') arms NOTHING: Spike's own "
        "reservation decides the SC (processor_t::cosim step never calls "
        "sim_t::step()'s yield_load_reservation, so its LR stays live) and the "
        "generic int-write compare diffs its rd against the CL's rd — the "
        "strongest check, neither side forced. The old always-pass default was "
        "measured HARMFUL: rv64ua-p-lrsc pc=0x800001cc (TEST_CASE 2, 'sc "
        "without a reservation must fail') has the CL SC FAIL, so forcing pass "
        "makes Spike write memory and take the other side of the test's "
        "`bnez rd` retry branch — desync at commit 88. Opt-in DIAGNOSTIC "
        "sources: 'cl' back-annotates the CL's verdict (Task C reads it off "
        "rd: rec.sc_success; runs lrsc clean to 6285 commits), 'always' arms "
        "cfg.sc_verdict (1/0; -1 is natural written out). SC verdicts "
        "compared/agreed/mismatched are counted in sc_compared/sc_agree/"
        "sc_mismatch (sc_unjudgeable = rd not readable on one side, e.g. "
        "rd=x0 — still data-compared); a mismatch fails normally via the "
        "int compare.",
    ),
    (
        "M14",
        "counter-derived int writes (value-only excuse)",
        "a value READ from a counter CSR (COUNTER_CSRS — M1's set) into "
        "an integer register, and every integer write DERIVED from it "
        "through integer ALU ops, can never agree between a CPI=1 Spike "
        "and the cycle-accurate CL: the counters are free-running, "
        "cycle/time are read-only so they cannot be anchored by a write, "
        "and the two sides count different quantities (CL cycles vs "
        "Spike retired instructions — 536 vs 173 at the Zicntr pair's "
        "commit 174).  M1 only drops the CSR-write compare; the value "
        "still lands in a general register and in the arithmetic the "
        "program runs on it (ACT4 Zicntr anatomy: read, addi delay "
        "chain on the value, second read, sub delta — only the final "
        "slti boolean agrees).  The checker therefore keeps a per-run "
        "TAINT SHADOW: a counter read taints its rd; an integer write "
        "whose decoded value-sources include a tainted register "
        "taints its rd; any other integer write (clean ALU result, "
        "load, AMO, immediate/pc/CSR-sourced) clears the taint on its "
        "rd.  At step (6) a VALUE diff on a tainted register is "
        "suppressed and counted (m14_excused in the summary); a "
        "PRESENCE diff still raises — existence is never excused.  "
        "Cross-check: the excuse applies only when Spike's record at "
        "the same commit carries the identical insn encoding (a "
        "control-flow divergence already diffs at step (4) and gets "
        "no excuse).  Stores are NOT excused (fail-closed): a "
        "counter-derived value that reaches the store stream stays in "
        "the lane compare, so a program that stores a counter value "
        "on its passing path surfaces for its own ruling (in the 601 "
        "such stores occur only on the Zicntr tests' failure-dump "
        "path).  Census (act4_zicntr_pricing.md): in the 601 only "
        "the two Zicntr ELFs read a counter into a register; in the "
        "-p- population the only touchpoint is "
        "rv64mi-p-instret_overflow's write-anchored minstret reads, "
        "whose values agree anyway; -v- has no counter reads at all.",
    ),
    (
        "M15",
        "counter back-annotation into Spike",
        "M14 excuses the VALUES a counter read lands in a register; "
        "it cannot excuse the CONTROL FLOW a program builds on those "
        "values.  The ACT4 Zicntr time section polls `time` in a "
        "wait-for-change loop, and Spike's time never advances in "
        "this harness (time_counter_csr_t's shadow is written only "
        "by the CLINT tick, and the pycosim bring-up constructs "
        "sim_t with no devices), so Spike spins the loop's full "
        "2,000-iteration countdown while the CL exits after one "
        "iteration -- a stream-length desync at commit 193 that no "
        "per-commit excuse can absorb.  M15 therefore back-annotates "
        "the counter itself: when the CL record at a commit is a "
        "counter-CSR read (counter_read_rd, M14's helper), the "
        "record's own rd value is ARMED, and applied via the "
        "binding's set_counter (time through "
        "time_counter_csr_t::sync -- put_csr(CSR_TIME) is a silent "
        "no-op; cycle/instret through put_csr on the machine "
        "counter) immediately before the step_one that retires the "
        "paired Spike instruction, guarded by spk.pc() == rec.pc at "
        "BOTH step sites in on_commit.  Applying at arm time would "
        "be wrong: absorbed steps in between bump Spike's "
        "minstret/mcycle off the annotated value before the read.  "
        "Spike's read then returns the CL's value, so the read "
        "value, everything derived from it, and the poll loop's "
        "iteration count all agree by construction.  Keying on the "
        "CL record makes the trap interaction exact: a counter read "
        "that traps carries no rd write, so nothing is armed and "
        "Spike's own permission path decides the trap identically "
        "(rv64mi-p-csr: 0 annotations).  A write form on a writable "
        "counter (csrrw minstret) arms the OLD value its rd write "
        "carries -- Spike reads it, then performs its own write "
        "(rv64mi-p-instret_overflow: 1 arm, a no-op).  rd=x0 reads "
        "are not annotated: no rd write exists to source the value "
        "from, and the value is discarded by definition.  Always "
        "armed, like M14; applications are counted (m15_annotated "
        "in the summary).  M14 stays armed underneath as the "
        "canary: under M15 its excuse count on the Zicntr rows is "
        "0, and a nonzero M14 count there means the annotation "
        "missed a read -- a finding, not a pass.  Census "
        "(act4_time_annotation_pricing.md): counter reads into a "
        "register exist in exactly four binaries across the 601 + "
        "370 populations (the two Zicntr ELFs, rv64mi-p-csr, "
        "rv64mi-p-instret_overflow), so no other row can arm an "
        "annotation.",
    ),
]

MAPPING_TEXT = "\n".join(
    f"  {mid:3s} {what:38s} {why}" for mid, what, why in MAPPINGS
)


# ---------------------------------------------------------------------------
# Config / result dataclasses
# ---------------------------------------------------------------------------


@dataclass
class CosimConfig:
    elf: str
    name: str = ""
    isa: str = "rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_zicntr_zicboz"  # D20 (2026-11-18
    # amendment, F4 Q1=B) + C1 (2026-11-20 cluster ruling) + P14 (2026-11-23):
    # gold is the single all-in superset — Zicclsm executes misaligned scalar
    # ld/st (the CL ADR-0005/0043 execute profile) while misaligned AMO/SC/LR
    # still trap, and Zba/Zbb/Zbc/Zbs + Zfh + Zbkb/Zbkx + Zicond + Zicntr +
    # Zicboz keep Spike from trapping the bit-manip/clmulr/Zfh-fcvt/brev8-pack/
    # xperm/czero/rdcycle/cbo.zero encodings the CL executes.  Zicboz, NOT
    # bare zicbo (the Spike fork rejects `zicbo` hard at startup).  zicbom/
    # zicbop stay OUT (no coverage).  Superset-safe: one string EVERYWHERE
    # (this default, run_cosim.py --isa, run_cosim_all.sh cosim_isa()) so no
    # family map can silently drop _zicclsm again.
    start_pc: int = 0x80000000
    priv: str = ""  # "" => Spike's DEFAULT_PRIV ("MSU")
    exit_addr: int = 0x80001000
    max_cycles: int = 3000
    skew_window: int = 64  # D16 — commits of store-stream skew tolerated
    term_bound: int = 2000  # D-termination — extra Spike insns allowed
    max_absorb: int = 4000  # guard: Spike steps absorbed for one commit
    # Q-B (2026-12-18): a pc-monotonic slide of ADR-0012-eligible NOPs —
    # consecutive fall-through records, each record's pc the previous
    # record's npc — absorbs under its OWN bound, separate from
    # max_absorb.  ACT4 I-jal-00's inter-block padding slide is 4,077
    # records (0x8001404c -> 0x80018000 at 4 B/record; the pre-fix guard
    # tripped at exactly 4,000 absorbed with Spike at 0x80017ecc, and
    # 4,000 + (0x80018000-0x80017ecc)/4 = 4,077), longer than max_absorb
    # even though every record is a genuine dropped NOP.  A slide is
    # verifiable as a slide, so its length is a property of the code
    # layout, not of a desync: 8192 = 2x the observed slide, rounded up
    # to a power of two.  The bound still bounds — a longer slide trips
    # absorb-runaway — and an episode whose records break monotonicity
    # is not a slide at all: it falls back to max_absorb over the
    # episode total (see the absorb loop in on_commit).
    max_absorb_slide: int = 8192  # guard: Spike steps in one NOP slide
    # D19 (REVISED 2026-09-12) — SC verdict source.  The DEFAULT is "spike":
    # leave Spike's own reservation in charge (nothing is armed), then the
    # generic int-write compare CHECKS Spike's SC rd against the CL's rd —
    # the strongest form, neither side forced.  Measured VIABLE: rv64ua-p-lrsc
    # agrees on all 1028 SCs incl. the 3 deliberate no-reservation/consumed-
    # reservation fails, both reach pass (the original "always-pass" default
    # was measured HARMFUL — it desyncs lrsc at commit 88, see M13).
    # Opt-in DIAGNOSTIC sources:
    #   "cl"     = arm the verdict the CL's own exclusive monitor produced
    #              (Task C reads it off rd: rec.sc_success) — D19's fallback,
    #              back-annotation; runs lrsc clean to 6285 commits.
    #   "always" = arm cfg.sc_verdict literally for every CL SC (pass/fail);
    #              sc_verdict=-1 makes it identical to "spike".
    sc_verdict_source: str = "spike"
    # value armed ONLY by source="always" (or "cl" if it ever carries no rd —
    # it does not).  1=pass, 0=fail, -1=natural.  Unused by the default.
    sc_verdict: int = 1
    max_report: int = 1  # D1 fail-fast default; >1 = "collect findings" lens
    mem_latency: int = 0
    tlb_latency: int = 0
    quiet: bool = False


@dataclass
class Lane:
    """One byte of a store write set, in program/writeback order."""

    pa: int  # normalized (32-bit) physical address
    byte: int
    origin: Any  # Spike MemWrite / CLStoreEvent, for the report
    idx: int  # index into the origin list (pairing bookkeeping)


@dataclass
class FieldDiff:
    field: str
    cl: str
    spike: str
    note: str = ""


@dataclass
class PairRecord:
    """One compared (CL commit, Spike step) — kept for the ±5 context."""

    commit_no: int
    cycle: int
    cl_line: str
    spike_line: str
    pc: int
    absorbed: list[str] = field(default_factory=list)
    stores: int = 0


@dataclass
class CosimResult:
    test: str
    verdict: str  # "GREEN" | "MISMATCH" | "ERROR"
    mismatches: list[FieldDiff] = field(default_factory=list)
    mismatch_list: list[list[FieldDiff]] = field(default_factory=list)
    downgraded: int = 0
    m11_excused: int = 0
    sc_injected: dict[str, int] = field(default_factory=dict)
    # D19 (revised 2026-09-12): SC verdicts CHECKED under the default
    # Spike-natural source.  sc_compared = SC commits whose rd entered the
    # int-write compare ON BOTH SIDES (so a pass/fail verdict is readable on
    # both); sc_agree / sc_mismatch split them by whether the two models' rd
    # carried the same verdict (0=pass / 1=fail); sc_unjudgeable counts SCs
    # where a verdict is not readable (rd=x0 elided per M5, or the SC
    # faulted) — those SCs are still fully compared as data, and their
    # pass/fail shows up architecturally via the store lane compare.
    # sc_first_mismatch_pc records the first PC that disagreed (0 = none).
    sc_compared: int = 0
    sc_agree: int = 0
    sc_mismatch: int = 0
    sc_unjudgeable: int = 0
    sc_first_mismatch_pc: int = 0
    m11_unobservable: int = 0
    m14_excused: int = 0
    m15_annotated: int = 0
    mismatch_pc: int = 0
    mismatch_commit: int = 0
    mismatch_cycle: int = 0
    commits_compared: int = 0
    absorbed_nop: int = 0
    spike_serialize_absorbed: int = 0
    spike_extra_after_exit: int = 0
    spike_steps: int = 0
    cl_store_events: int = 0
    spike_store_frags: int = 0
    lanes_matched: int = 0
    csr_entries_compared: int = 0
    traps_compared: int = 0
    fp_writes_compared: int = 0
    int_writes_compared: int = 0
    exit_cl: int | None = None
    exit_spike: int | None = None
    cl_halted: bool = False
    cl_cycles: int = 0
    multi_retire_spy_ticks: int = 0
    wall_s: float = 0.0
    report: str = ""


# ---------------------------------------------------------------------------
# ADR-0012 eligibility of an absorbed record (the D11 audit)
# ---------------------------------------------------------------------------

_ABSORB_OPS = (
    0x13,
    0x1B,
    0x33,
    0x3B,
    0x17,
    0x37,
)  # OP-IMM/OP-IMM-32/OP/OP-32/AUIPC/LUI == IntAlu|IntMult|IntDiv


def adr0012_nop_eligible(insn_bits: int, insn_len: int) -> bool:
    """Is this encoding inside ADR-0012's true-NOP elimination predicate?

    D11 says absorb "only for instructions that function as a NOP"; ADR-0012
    defines that set as opClass in {IntAlu, IntMult, IntDiv} with num_dests==0
    (rd==x0) and no fault.  A purely behavioural test ("no writes + fall
    through") would also pass a not-taken branch or a load into x0, which the
    CL does NOT drop — so the class test is what makes an absorbed record that
    is *not* a dropped NOP a loud mismatch instead of a laundered lost commit.
    Unknown shapes return False (fail loud).
    """
    if insn_len == 4:
        return (insn_bits & 0x7F) in _ABSORB_OPS and (
            (insn_bits >> 7) & 0x1F
        ) == 0  # rd == x0
    if insn_len == 2:
        if ((insn_bits >> 7) & 0x1F) != 0:
            return (
                False  # dest field is not x0 -> the CL would have renamed it
            )
        # c.addi (0x0001) / c.addiw (0x2001) / c.li (0x4001) /
        # c.lui (0x6001), mask 0xE003.  Q-C (2026-12-18): c.lui was
        # omitted from this hand enumeration although decode's
        # ADR-0012 predicate (LUI class, num_dests==0 at rd=x0)
        # drops it -- ACT4 Zca-c.lui-00's c.lui x0 record proved
        # the table narrower than the predicate it encodes.  The
        # rd==x0 requirement is enforced by the dest-field check
        # above: a c.lui with rd!=x0 writes a register, is
        # compared, and never reaches this arm.
        if (insn_bits & 0xE003) in (0x0001, 0x2001, 0x4001, 0x6001):
            return True
        # c.mv (0x8002) / c.add (0x9002) with rd=x0, excluding the c.jr /
        # c.jalr aliases (those are the same patterns with rs2 field == 0).
        if (insn_bits & 0xF003) in (0x8002, 0x9002):
            return (insn_bits & 0x007C) != 0
        return False
    return False


def is_read_only_csr(enc: int, ln: int) -> int | None:
    """M4 support: csr_num of a CSR instruction that performs NO write.

    CSRRS/CSRRC with rs1=x0 and CSRRSI/CSRRCI with uimm=0 are reads.
    """
    if ln != 4 or (enc & 0x7F) != 0x73:
        return None
    funct3 = (enc >> 12) & 0x7
    src = (enc >> 15) & 0x1F  # rs1 for 001-011, uimm for 101-111
    if funct3 in (0b010, 0b011, 0b110, 0b111) and src == 0:
        return (enc >> 20) & 0xFFF
    return None


def counter_read_rd(enc: int, ln: int) -> int | None:
    """M14 support: the rd a CSR instruction reads a COUNTER CSR into.

    Any CSR-access funct3 (1/2/3 register forms, 5/6/7 immediate
    forms) delivers the CSR's old value to rd; when the CSR number
    is in COUNTER_CSRS that value is a free-running counter sample.
    Returns the rd field (0 when the encoding writes x0 — no
    compared write exists then), or None when the encoding is not
    a counter read.  CSR instructions are never compressed, so
    ln != 4 is never a counter read.
    """
    if ln != 4 or (enc & 0x7F) != 0x73:
        return None
    if ((enc >> 12) & 0x7) not in (1, 2, 3, 5, 6, 7):
        return None  # funct3 0: ecall/ebreak/xret/wfi — no CSR access
    if ((enc >> 20) & 0xFFF) not in COUNTER_CSRS:
        return None
    return (enc >> 7) & 0x1F


def int_value_sources(enc: int, ln: int) -> tuple[int, ...]:
    """M14 support: integer registers whose VALUES feed the integer
    result this instruction writes to its rd.

    Only the integer ALU forms propagate a register value into the
    result.  Everything else that writes an integer register takes
    the value from somewhere the taint does not live: memory (loads,
    AMO/LR), a success flag (SC), an immediate (lui, li), the pc
    (auipc, jal/jalr link), a CSR (csr reads of non-counters), or an
    FP/vector register (fmv.x, fcvt-to-int, vmv.x) — for taint
    purposes those are all CLEAN overwrites, so they return ().
    """
    if ln == 4:
        op = enc & 0x7F
        if op in (0x33, 0x3B):  # OP / OP-32: rd = f(rs1, rs2)
            return ((enc >> 15) & 0x1F, (enc >> 20) & 0x1F)
        if op in (0x13, 0x1B):  # OP-IMM / OP-IMM-32: rd = f(rs1, imm)
            return ((enc >> 15) & 0x1F,)
        return ()
    if ln == 2:
        return _c_int_value_sources(enc)
    return ()


def _c_int_value_sources(enc: int) -> tuple[int, ...]:
    """M14 support: the compressed (16-bit) half of
    int_value_sources.  The 3-bit register fields name x8..x15."""
    op = enc & 0x3
    f3 = (enc >> 13) & 0x7
    rd = (enc >> 7) & 0x1F  # full rd/rs1 field
    rdp = 8 + ((enc >> 7) & 0x7)  # rd' field
    rs2p = 8 + ((enc >> 2) & 0x7)  # rs2' field
    rs2 = (enc >> 2) & 0x1F  # full rs2 field (c.mv / c.add)
    if op == 0:
        if f3 == 0:  # c.addi4spn: rd' = sp + imm
            return (2,)
        return ()  # c.lw/c.ld (memory); c.sw/c.sd write no rd
    if op == 1:
        if f3 in (0, 1):  # c.addi / c.addiw: rd = rd + imm
            return (rd,)
        if f3 == 4:  # the c.alu group
            if ((enc >> 10) & 0x3) != 3:  # c.srli / c.srai / c.andi
                return (rdp,)
            return (rdp, rs2p)  # c.sub/c.xor/c.or/c.and (+ W forms)
        return ()  # c.li / c.lui / c.jal / branches: no register source
    if op == 2:
        if f3 == 0:  # c.slli: rd = rd << imm
            return (rd,)
        if f3 == 4 and rs2 != 0:
            if (enc >> 12) & 1:  # c.add: rd = rd + rs2
                return (rd, rs2)
            return (rs2,)  # c.mv: rd = rs2
        return ()  # c.lwsp/c.ldsp (memory); c.jr/c.jalr (pc); stores
    return ()


# ---------------------------------------------------------------------------
# The driver
# ---------------------------------------------------------------------------


class CosimMismatch(Exception):
    """Raised internally on the first mismatch; carries the built report."""


class CosimDriver:
    """One co-simulation session: CL testbench + Spike + the compare pipeline."""

    def __init__(self, cfg: CosimConfig, mods: dict[str, Any], spike_mod):
        self.absorb_examples: list[str] = []
        self.cfg = cfg
        self.mods = mods
        self.spm = spike_mod
        self.EXCLUDE = COUNTER_CSRS | frozenset(mods["EXCLUDED_CSR_NUMS"])
        self.PRIV_KEY = mods["MISCREG_PRV_KEY"]
        self.norm_pa = mods["norm_pa"]
        self.res = CosimResult(
            test=cfg.name or os.path.basename(cfg.elf), verdict="ERROR"
        )
        self.pairs: list[PairRecord] = []
        self.spike_lanes: list[Lane] = []
        self.cl_lanes: list[Lane] = []
        self.spike_lane_pos = 0
        self.cl_lane_pos = 0
        self._mismatch_report = ""
        self._abort_pair: tuple[Any, Any] | None = None
        # M14: integer registers whose current value derives from a
        # counter CSR read (the taint shadow; advanced once per
        # compared commit inside compare(), in commit order).
        self._counter_taint: set[int] = set()
        # M15: a counter annotation armed by on_commit for the
        # current record -- (csr_num, value) from the record's own
        # rd write -- or None.  Applied by
        # _apply_counter_annotation immediately before the step_one
        # whose pre-step pc is the record's pc.
        self._pending_counter: tuple[int, int] | None = None
        self.cl_exit_events: list[Any] = []
        self.cur_cycle = 0
        self.spike_exit_lanes: list[Lane] = []

    # -- construction --------------------------------------------------
    def build(self):
        cfg, m = self.cfg, self.mods
        entry = m["read_elf_entry"](cfg.elf)
        if entry == 0:
            entry = cfg.start_pc
        # TB built exactly like tools/diag/commit_log.py (D13/D14).  ONE build
        # per process: Task C finding 4 — the retire STREAM is reproducible but
        # _state_last_committed_seqnum is not across two builds in one process.
        tb = m["O3CoreBareMetalTbCL"](
            exit_addr=cfg.exit_addr,
            max_threads=1,  # D19 v1: single core
            max_cycles=cfg.max_cycles,
            cfg_initial_pc=entry,
            mem_latency=cfg.mem_latency,
            tlb_latency=cfg.tlb_latency,
        )
        tb.apply(m["DefaultPassGroup"]())
        tb.sim_reset()
        # #57/#67: record WHICH intra-cycle schedule this run used, so a row from
        # the nondeterministic shard names its order instead of just failing.
        try:
            import os as _os, sys as _sys
            _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
            from sched_order import maybe_record as _record
            _record(tb)
        except Exception:
            pass  # a diagnostic must never break the run it records
        tb.wire_handlers()
        tb.load_elf(cfg.elf)
        self.tb = tb
        # The readout re-wraps the port handlers wire_handlers installed, so it
        # must come after it (Task C contract).
        self.ro = m["CosimClReadout"](tb, tid=0)

        # Spike (D6 bring-up: real sim_t, DTB on so the DTS parse gives Sv39,
        # start_pc = ELF entry so no boot ROM runs; D7: step_one() drives
        # processor_t::step(1) directly, never sim_t::step()).
        self.spk = self.spm.Cosim(
            cfg.elf,
            isa=cfg.isa,
            start_pc=entry,
            priv=cfg.priv,
            dtb=True,
            log_path="/dev/null",
            capture=True,
        )
        # Config parity check (plan risk #4): both models must start where the
        # ELF says and agree on the exit address.
        if self.spk.entry_point() != entry:
            raise RuntimeError(
                f"config mismatch: spike start_pc={self.spk.entry_point():#x} "
                f"!= elf entry {entry:#x}"
            )
        self.entry = entry
        # tohost: the TB re-points exit_addr at the ELF symbol in load_elf().
        self.exit_pa = self.norm_pa(int(tb._cfg_exit_addr))
        spk_tohost = self.norm_pa(int(self.spk.tohost_addr()))
        if spk_tohost and spk_tohost != self.exit_pa:
            raise RuntimeError(
                f"config mismatch: spike tohost={spk_tohost:#x} != tb "
                f"exit_addr={self.exit_pa:#x}"
            )
        self.res.verdict = "ERROR"
        return self

    # -- main loop (D1: the driver owns the cycle loop) -----------------
    # EDIT 2 (2026-09-12): the driver used to re-read the retiring head's
    # dest values and priv itself BEFORE sim_tick() (_pre_tick_values /
    # _apply_pre_tick_values) as a workaround for Task C reading them
    # POST-tick while retire recycles the phys reg (and while an mret/ecall
    # tick leaks the NEW priv).  That bug is fixed AT THE SOURCE:
    # ``cosim_cl_readout.capture_head`` now snapshots the pre-tick PRF
    # values and the pre-tick priv into CLHeadSnapshot, and
    # ``read_committed_write_set`` assembles the record out of them.  The
    # override was an idempotent no-op on top of that, so it is deleted —
    # the dest-value/priv read is single-sourced in cosim_cl_readout.py.
    def run(self) -> CosimResult:
        cfg = self.cfg
        t0 = time.time()
        tb, ro = self.tb, self.ro
        prev_cmt = ro.last_committed_seqnum()
        cycle = 0
        try:
            while cycle < cfg.max_cycles:
                if tb.halted:  # D-termination: the CL drives the stop
                    self.res.cl_halted = True
                    break
                self.cur_cycle = cycle
                # (1) pre-tick snapshot of EVERY live ROB entry, D14.  Batch
                # commit (plan-set 2026-09-26 Rev 3) retires up to
                # commitWidth entries per tick; the old head-only capture
                # dropped the younger batch members (the sn=189 lost-commit
                # bug).
                window = ro.capture_retire_window()
                tb.sim_tick()
                cycle += 1
                self._drain_cl_stores()  # store events land during the tick
                cmt = ro.last_committed_seqnum()
                retired = cmt != prev_cmt
                if retired:
                    if not window:
                        raise self._fail(
                            [
                                FieldDiff(
                                    "retire-detector",
                                    "last_committed advanced but the retire "
                                    "window was EMPTY at pre-tick capture",
                                    "-",
                                    "the driver cannot attribute this commit; "
                                    "commit_log.py's assumption is broken",
                                )
                            ],
                            None,
                            None,
                            cycle,
                        )
                    # Batch members retired this tick: seqnum in
                    # (prev_cmt, cmt], emitted in increasing seqnum order =
                    # program order.  count=1 ticks degenerate to the old
                    # single-record behavior.
                    batch = sorted(
                        sn for sn in window if prev_cmt < sn <= cmt
                    )
                    if not batch:
                        raise self._fail(
                            [
                                FieldDiff(
                                    "retire-detector",
                                    f"last_committed advanced "
                                    f"{prev_cmt}->{cmt} but no window seqnum "
                                    "falls in the batch range",
                                    "-",
                                    "the driver cannot attribute this commit; "
                                    "commit_log.py's assumption is broken",
                                )
                            ],
                            None,
                            None,
                            cycle,
                        )
                    if len(batch) > 1 and self.ro.undelivered_csr_events():
                        # C4 (cluster ruling 2026-11-20): the old
                        # multi_retire_spy_ticks DIAGNOSTIC is PROMOTED to a
                        # per-record invariant check — spy events in a
                        # multi-record tick are attributed by their fire-time
                        # owner tag and every record verifies strict
                        # ownership inside read_committed_write_set
                        # (CosimReadoutInvariant = hard failure).  This
                        # counter now only sizes those windows in the report.
                        self.res.multi_retire_spy_ticks += 1
                    for sn in batch:
                        rec = ro.read_committed_write_set(
                            window[sn]
                        )  # (1) post-tick, per entry snapshot
                        self.on_commit(rec)  # Spike steps ONCE per record
                else:
                    # keep the store streams matched even between commits
                    self.match_stores(strict=False)
                prev_cmt = cmt
        except CosimMismatch as e:
            self.res.verdict = "MISMATCH"
            self.res.report = self._mismatch_report or str(e)
            self.res.wall_s = time.time() - t0
            return self.res
        except Exception as e:  # explicit driver failure, never a silent pass
            self.res.verdict = "ERROR"
            self._mismatch_report = (
                f"COSIM ABORT (driver/model error, not a field mismatch): "
                f"{type(e).__name__}: {e}\n" + self._context_text()
            )
            self.res.report = self._mismatch_report
            self.res.wall_s = time.time() - t0
            return self.res

        self.res.cl_cycles = cycle
        self.cur_cycle = cycle
        if not self.res.cl_halted:
            self.res.verdict = "ERROR"
            self.res.report = (
                "COSIM INCOMPLETE: the CL did not halt within "
                f"max_cycles={cfg.max_cycles} (last commit "
                f"#{self.res.commits_compared} pc=0x"
                f"{self.pairs[-1].pc:x} at cycle {cycle}). Increase "
                "--max-cycles; the compare itself found no mismatch up to "
                "this point.\n" + self._context_text()
            )
            self.res.wall_s = time.time() - t0
            return self.res
        try:
            self.finish()
            self.res.verdict = (
                "MISMATCH" if self.res.mismatch_list else "GREEN"
            )
        except CosimMismatch:
            self.res.verdict = "MISMATCH"
            self.res.report = self._mismatch_report
        self.res.wall_s = time.time() - t0
        self.res.report = self.res.report or self._summary_text()
        return self.res

    # -- one CL retirement: steps 2..8 --------------------------------
    def on_commit(self, rec) -> None:
        cfg = self.cfg

        # (2) D19 (REVISED 2026-09-12): the SC verdict.  DEFAULT source
        # "spike" arms NOTHING — Spike's own reservation decides the SC (the
        # fork's one-shot mmu->cosim_sc_verdict stays -1) and the generic
        # int-write compare in compare() step (6) CHECKS its rd against the
        # CL's rd: the strongest check, neither side forced.  Only the
        # opt-in DIAGNOSTIC sources arm a verdict (set_sc_verdict is one-shot,
        # hence re-armed per SC):
        #   "cl"     — back-annotate the CL exclusive monitor's verdict
        #              (rec.sc_success, read off rd by Task C).
        #   "always" — cfg.sc_verdict literally (1 pass / 0 fail; -1=natural).
        if rec.is_sc:
            src = cfg.sc_verdict_source
            if src == "cl":
                if rec.sc_success is None:
                    raise self._fail(
                        [
                            FieldDiff(
                                "sc-verdict-unreadable",
                                "rec.is_sc but sc_success is None (no int dest "
                                "to read rd from)",
                                "-",
                            )
                        ],
                        rec,
                        None,
                        self.cur_cycle,
                    )
                verdict = 1 if rec.sc_success else 0
                self.res.sc_injected[
                    ("cl", "pass" if rec.sc_success else "fail")
                ] = (
                    self.res.sc_injected.get(
                        ("cl", "pass" if rec.sc_success else "fail"), 0
                    )
                    + 1
                )
                self.spk.set_sc_verdict(verdict)
            elif src == "always" and cfg.sc_verdict >= 0:
                self.res.sc_injected[
                    ("always", "pass" if cfg.sc_verdict else "fail")
                ] = (
                    self.res.sc_injected.get(
                        ("always", "pass" if cfg.sc_verdict else "fail"), 0
                    )
                    + 1
                )
                self.spk.set_sc_verdict(cfg.sc_verdict)
            # src == "spike" (the default), or "always" with sc_verdict=-1:
            # nothing is armed — Spike decides naturally, the rd is compared.

        # (2b) M15: counter back-annotation.  When this record is a
        # counter-CSR read, arm the record's own rd value for
        # application immediately before the step_one that retires
        # the paired Spike instruction (_apply_counter_annotation).
        # A trapped read carries no rd write, so nothing arms and
        # Spike's own permission path decides the trap; an rd=x0
        # read makes counter_read_rd return 0 and likewise arms
        # nothing (the value is discarded by definition).
        self._pending_counter = None
        if not rec.trapped:
            rd = counter_read_rd(rec.encoding, rec.insn_len)
            if rd:
                val = next(
                    (
                        w.value
                        for w in rec.reg_writes
                        if w.reg_class == REG_INT and w.arch_num == rd
                    ),
                    None,
                )
                if val is not None:
                    csr = (rec.encoding >> 20) & 0xFFF
                    self._pending_counter = (csr, val & U64)

        # (3) D11/D12: step Spike to the instruction the CL just retired.
        self._apply_counter_annotation(rec)
        r = self.spk.step_one()
        self.res.spike_steps += 1
        self.res.spike_serialize_absorbed += int(r.absorbed)
        absorbed_here: list[str] = []
        guard = 0
        # Q-B (2026-12-18): slide accounting.  While every record
        # absorbed for this commit forms one pc-monotonic chain — each
        # record's pc is the previous record's npc (nop_like already
        # guarantees that npc is the fall-through successor) — the
        # episode is a NOP slide and absorbs under
        # cfg.max_absorb_slide.  The first record whose pc breaks the
        # chain ends the slide for the WHOLE episode: it falls back to
        # the general cfg.max_absorb over the episode total, and the
        # slide records do not keep their separate accounting.
        prev_npc: int | None = None
        slide = True
        while r.valid and self.norm(r.pc) != self.norm(rec.pc):
            if not self.nop_like(r):
                raise self._fail(
                    [
                        FieldDiff(
                            "absorbed-record-not-NOP",
                            f"CL never committed pc=0x{rec.pc:x}; Spike retired "
                            f"pc=0x{r.pc:x} insn=0x{r.insn_bits:x} with a "
                            "NON-EMPTY write set or a non-fall-through next pc "
                            "— a lost CL commit cannot be laundered as a dropped "
                            "NOP (D11)",
                            repr(r),
                        )
                    ],
                    rec,
                    r,
                    self.cur_cycle,
                )
            if not adr0012_nop_eligible(r.insn_bits, r.insn_len):
                raise self._fail(
                    [
                        FieldDiff(
                            "absorbed-record-not-ADR0012-class",
                            f"Spike retired pc=0x{r.pc:x} insn=0x{r.insn_bits:x} "
                            "(len %d) with no architectural writes, but the "
                            "encoding is outside ADR-0012's true-NOP whitelist "
                            "(IntAlu/IntMult/IntDiv with rd=x0) — the CL cannot "
                            "have dropped it" % r.insn_len,
                            repr(r),
                        )
                    ],
                    rec,
                    r,
                    self.cur_cycle,
                )
            absorbed_here.append(
                f"pc=0x{r.pc:x} insn=0x{r.insn_bits:x} len={r.insn_len} "
                f"npc=0x{r.npc:x}"
            )
            self.res.absorbed_nop += 1
            if len(self.absorb_examples) < 8:
                self.absorb_examples.append(absorbed_here[-1])
            self._spike_mem_writes(rec_idx=-1, r=r, absorbed=True)
            if prev_npc is not None and self.norm(r.pc) != self.norm(prev_npc):
                slide = False
            prev_npc = r.npc
            guard += 1
            bound = cfg.max_absorb_slide if slide else cfg.max_absorb
            if guard > bound:
                raise self._fail(
                    [
                        FieldDiff(
                            "absorb-runaway",
                            f">{bound} Spike steps absorbed without "
                            f"reaching pc=0x{rec.pc:x}",
                            repr(r),
                        )
                    ],
                    rec,
                    r,
                    self.cur_cycle,
                )
            self._apply_counter_annotation(rec)
            r = self.spk.step_one()
            self.res.spike_steps += 1
            self.res.spike_serialize_absorbed += int(r.absorbed)

        # (D12) valid=False => the hart stopped retiring (WFI / debug /
        # critical_error).  An explicit failure, never a silent pass.
        if not r.valid:
            raise self._fail(
                [
                    FieldDiff(
                        "spike-not-retiring",
                        f"expected pc=0x{rec.pc:x}; step_one() returned "
                        f"valid=False after absorbing {guard} steps "
                        f"(spike halted={self.spk.halted()} "
                        f"exit={self.spk.exit_code()} pc=0x{self.spk.pc():x})",
                        "-",
                    )
                ],
                rec,
                r,
                self.cur_cycle,
            )

        self.res.commits_compared += 1
        idx = self.res.commits_compared
        # (8) first: this record's stores enter the Spike lane stream, so the
        # store compare sees them; the field compare is (4)..(7).
        self._spike_mem_writes(rec_idx=idx, r=r, absorbed=False)
        diffs = self.compare(rec, r)
        if diffs:
            self._report(diffs, rec, r, self.cur_cycle)
        self.match_stores(strict=True)  # (8) bounded-skew store stream compare
        self.pairs.append(
            PairRecord(
                commit_no=idx,
                cycle=self.cur_cycle,
                cl_line=rec.line(),
                spike_line=self._spike_line(r),
                pc=rec.pc,
                absorbed=absorbed_here,
            )
        )
        if not cfg.quiet and (idx % 200 == 0):
            print(
                f"  [cosim] {idx} commits compared "
                f"(cycle {self.res.cl_cycles}, absorbed "
                f"{self.res.absorbed_nop})",
                flush=True,
            )

    def _apply_counter_annotation(self, rec) -> None:
        """M15: if a counter annotation is armed for this record
        and Spike is about to retire the paired instruction (its
        pre-step pc is the record's pc), write the armed value into
        Spike's counter and count the application.  Called
        immediately before each step_one in on_commit -- never at
        arm time: absorbed steps in between would bump Spike's
        minstret/mcycle off the annotated value before the read."""
        p = self._pending_counter
        if p is not None and self.norm(self.spk.pc()) == self.norm(rec.pc):
            self.spk.set_counter(p[0], p[1])
            self.res.m15_annotated += 1
            self._pending_counter = None

    def _m14_excused_keys(self, rec, r, cl_regs) -> set[tuple[int, int]]:
        """M14: advance the counter taint shadow over this record and
        return the (REG_INT, num) keys whose VALUE diff is excused
        for it.

        Transitions are driven by the CL record's actual integer
        writes (a write the record does not make — e.g. a counter
        read that trapped, its rd write suppressed — changes
        nothing): a write is DERIVED when the record's instruction
        is a counter read into that register, or when a decoded
        value-source of the instruction is tainted in the
        pre-record shadow; a derived write taints its register,
        any other integer write clears it.  The excuse itself
        additionally requires Spike's record at this commit to
        carry the identical insn encoding (same length, same bits)
        — if the two sides retired different instructions, the
        step-(4) encoding diff raises and no value diff of this
        record is excused.
        """
        enc, ln = rec.encoding, rec.insn_len
        same_insn = ln == r.insn_len and self.norm(enc) == self.norm(
            r.insn_bits
        )
        rd_counter = counter_read_rd(enc, ln)
        srcs = int_value_sources(enc, ln)
        keys: set[tuple[int, int]] = set()
        for cls, num in cl_regs:
            if cls != REG_INT or num == 0:
                continue
            derived = (rd_counter is not None and num == rd_counter) or (
                any(s in self._counter_taint for s in srcs)
            )
            if derived:
                self._counter_taint.add(num)
                if same_insn:
                    keys.add((cls, num))
            else:
                self._counter_taint.discard(num)
        return keys

    # -- the field-by-field compare (steps 4..7) -----------------------
    def compare(self, rec, r) -> list[FieldDiff]:
        diffs: list[FieldDiff] = []

        # (4) PC / encoding / length
        if self.norm(rec.pc) != self.norm(r.pc):  # unreachable (absorb loop)
            diffs.append(FieldDiff("pc", f"0x{rec.pc:x}", f"0x{r.pc:x}"))
        # P7/M2 fetch-trap record contract (ADR-0013 D8/D12 amendment): a
        # fetch-side trap composite has NO encoding.  Such a trap record
        # carries the no-encoding marker (insn_len == 0) on both sides —
        # Spike's fork stamps pc=trap_epc/insn=0/len=0 for a trap with no
        # stashed attempt (M1), and the CL readout normalizes the fetch-fault
        # placeholder to len=0 (cosim_cl_readout).  Both sides normalize to
        # 0, so the encoding/insn_len compare is suppressed for these trap
        # records; pc/priv/trap-composite/CSR-write compares are unchanged.
        no_encoding = (rec.trapped and rec.insn_len == 0) or (
            r.trapped and r.insn_len == 0
        )
        if no_encoding:
            pass
        elif rec.insn_len != r.insn_len:
            diffs.append(
                FieldDiff("insn_len", str(rec.insn_len), str(r.insn_len))
            )
        elif self.norm(rec.encoding) != self.norm(r.insn_bits):
            diffs.append(
                FieldDiff(
                    "encoding",
                    f"0x{rec.encoding:x} (inst_word=0x{rec.inst_word:x}, "
                    f"len={rec.insn_len})",
                    f"0x{r.insn_bits:x}",
                    "the CL word is the raw 32-bit fetch-window read masked "
                    "to inst_size (Task C mask_encoding)",
                )
            )
        if rec.priv != r.priv:  # M2
            diffs.append(FieldDiff("priv", str(rec.priv), str(r.priv)))

        # (5) D8 trap composite
        if bool(rec.trapped) != bool(r.trapped):
            diffs.append(
                FieldDiff(
                    "trapped",
                    str(rec.trapped),
                    str(r.trapped),
                    "one side took a trap here and the other did not",
                )
            )
        else:
            if rec.trapped:
                self.res.traps_compared += 1
                for f, cv, sv in (
                    ("trap.cause", rec.cause, r.cause),
                    ("trap.tval", rec.tval, r.tval),
                    ("trap.tval2", rec.tval2, r.tval2),
                    ("trap.tinst", rec.tinst, r.tinst),
                ):
                    if self.norm(cv) != self.norm(sv):
                        diffs.append(FieldDiff(f, f"0x{cv:x}", f"0x{sv:x}"))
                # D8 structural assertion: the faulting insn must have NO
                # dest-reg and NO data-store effect (the trap-CSR writes ride
                # the same record on both sides).
                if rec.reg_writes:
                    diffs.append(
                        FieldDiff(
                            "trap.dest-writes",
                            f"{rec.reg_write_tuples()}",
                            "none expected (D8)",
                        )
                    )
                if rec.fflags is not None:
                    diffs.append(
                        FieldDiff(
                            "trap.fflags-write",
                            str(rec.fflags),
                            "none expected (D8)",
                        )
                    )
            if bool(r.retired) != (not bool(r.trapped)):
                diffs.append(
                    FieldDiff(
                        "retired",
                        str(not rec.trapped),
                        str(r.retired),
                        "cosim contract: retired <=> not trapped",
                    )
                )

        # (6) integer + FP writes — D1/D10, raw 64-bit, no NaN-box masking
        cl_regs: dict[tuple[int, int], int] = {}
        for cls, num, val in rec.reg_write_tuples():
            if cls == REG_INT and num == 0:  # M5
                if val != 0:
                    diffs.append(
                        FieldDiff(
                            "x0-write",
                            f"0x{val:x}",
                            "0",
                            "the CL wrote a nonzero value to x0",
                        )
                    )
                continue
            cl_regs[(cls, num)] = val
        sp_regs: dict[tuple[int, int], int] = {}
        for w in r.reg_writes:
            if w.kind == REG_CSR:
                continue
            if w.kind not in (REG_INT, REG_FP):
                diffs.append(
                    FieldDiff(
                        "reg-kind(out-of-scope)",
                        "-",
                        f"kind={w.kind} num={w.num} val=0x{w.val:x}",
                        "vector/vec-element writes are out of scope "
                        "for v1 (D10/D20)",
                    )
                )
                continue
            sp_regs[(w.kind, w.num)] = w.val
            # M12: Spike's FP register file is 128-bit wide (decode.h:20
            # "typedef float128_t freg_t"), so an S/D write carries a NaN-box
            # marker (all-ones or all-zeros) in v[1].  The compared value is
            # v[0], raw 64-bit, exactly as D10 asks.  A high half that is
            # neither all-ones nor all-zeros IS a real Q-precision (128-bit)
            # write, which is out of scope for v1 (D10/D20) -> report.
            if w.val_hi and not (w.kind == REG_FP and w.val_hi in (0, U64)):
                diffs.append(
                    FieldDiff(
                        "reg-val_hi",
                        "-",
                        f"0x{w.val_hi:x}",
                        "a >64-bit register write (Q/V) is out of "
                        "scope for v1",
                    )
                )
        # M14: counter-derived value excuse — computed before the
        # diff loop (it consumes the pre-record taint shadow) and
        # applied ONLY to the value-diff branch below; the presence
        # branches are never excused.
        m14_keys = self._m14_excused_keys(rec, r, cl_regs)
        for key in sorted(set(cl_regs) | set(sp_regs)):
            kind, num = key
            cv = cl_regs.get(key)
            sv = sp_regs.get(key)
            if cv is not None and sv is None:
                diffs.append(
                    FieldDiff(
                        f"{'x' if kind == REG_INT else 'f'}{num}",
                        f"0x{cv:016x}",
                        "NOT WRITTEN by Spike",
                    )
                )
            elif cv is None and sv is not None:
                diffs.append(
                    FieldDiff(
                        f"{'x' if kind == REG_INT else 'f'}{num}",
                        "NOT WRITTEN by the CL",
                        f"0x{sv:016x}",
                    )
                )
            elif cv != sv:
                if key in m14_keys:  # M14: value-only excuse
                    self.res.m14_excused += 1
                    continue
                diffs.append(
                    FieldDiff(
                        f"{'x' if kind == REG_INT else 'f'}{num}",
                        f"0x{cv:016x}",
                        f"0x{sv:016x}",
                        "raw 64-bit compare (D10) — a NaN-boxing "
                        "difference is a CL finding, not a mask",
                    )
                )
        self.res.int_writes_compared += sum(
            1 for k in cl_regs if k[0] == REG_INT
        )
        self.res.fp_writes_compared += sum(
            1 for k in cl_regs if k[0] == REG_FP
        )

        # (6a) D19 (revised 2026-09-12): SC verdict CHECK counter.  The
        # generic int compare above already diffs the SC's rd value, so under
        # the default Spike-natural source a verdict disagreement fails the
        # run normally (field = the rd register).  These counters only make
        # the checked-agreed population explicit in the report.  A verdict is
        # readable as the first int dest of the record (Task C: rd =
        # !success); where it is not readable on one side (rd=x0 elided on
        # both per M5, or the other side logged no matching write — e.g. the
        # SC faulted) the SC is counted but not judged: its pass/fail still
        # shows up architecturally via the presence/absence of the store in
        # the lane compare (and any write-set asymmetry fails the int
        # compare above).
        if rec.is_sc:
            cl_rd = next(
                (w for w in rec.reg_writes if w.reg_class == REG_INT), None
            )
            sp_val = (
                sp_regs.get((REG_INT, cl_rd.arch_num))
                if cl_rd is not None
                else None
            )
            if cl_rd is not None and sp_val is not None:
                self.res.sc_compared += 1
                if (cl_rd.value == 0) == (sp_val == 0):
                    self.res.sc_agree += 1
                else:
                    self.res.sc_mismatch += 1
                    if not self.res.sc_first_mismatch_pc:
                        self.res.sc_first_mismatch_pc = rec.pc
            else:
                self.res.sc_unjudgeable += 1

        # (6b) fflags as a SEPARATE architectural write — D10 + mapping M3.
        # P12: this standalone compare is superseded by M3's full three-view
        # reconciliation inside the CSR write-set compare (7) below — the
        # record's entry_fflags composite is expanded into fflags/frm/fcsr
        # record-attributed CL entries by _cl_csr_map.  The old
        # "fflags-composite-frm-bits" tripwire is RETIRED: the composite's
        # frm[7:5] bits ARE the D9 contract (now reconciled as the 0x002
        # view).

        # (7) CSR writes — D9 + M1/M2/M3/M4
        cl_csrs = self._cl_csr_map(rec, diffs)
        sp_csrs: dict[int, int] = {}
        for w in r.reg_writes:
            if w.kind != REG_CSR:
                continue
            if w.num in self.EXCLUDE:  # M1
                continue
            sp_csrs[w.num] = w.val
        for num in sorted(set(cl_csrs) | set(sp_csrs)):
            cv = cl_csrs.get(num)
            sv = sp_csrs.get(num)
            self.res.csr_entries_compared += 1
            # M3 (P12) + P19 R-A: source "entry_fflags" / "alias_view" = a
            # VIEW derived from the record's composite write — the three fcsr
            # views, or the fold-idiom sie/sip/sstatus views.
            derived_view = cv is not None and cv[1] in DERIVED_VIEW_SOURCES
            if cv is not None and sv is not None:
                sval = view_value(num, sv) if derived_view else sv
                if cv[0] != sval:  # both wrote: compare the written values
                    diffs.append(
                        FieldDiff(
                            f"csr{num:03x}",
                            f"0x{cv[0]:x}",
                            f"0x{sval:x}",
                            f"CL source={cv[1]}",
                        )
                    )
                continue
            if derived_view:
                # M3 three-view reconciliation (P12), generalized by P19 R-A
                # to the alias views: this entry was derived from the
                # record's composite, so it is a CL-side view-write.
                if num == CSR_FCSR:
                    # 0x003 is if-logged: compared only in the two-sided
                    # case above (0x001/0x002 already pin the composite).
                    continue
                # Untouched view on a view-write: settle via M3's
                # resulting-state rule — the CL's derived view value must
                # equal Spike's *resulting* committed view (an inert
                # same-value write by the renamable fflags class is not an
                # architectural difference, a different value is).  Both
                # sides are POST-write here (the record's derived value vs
                # Spike's committed read), so the CL's own pending write
                # being one clock edge from _state_csr never enters.
                cur = self._spike_csr(num)
                if cur is not None and cv[0] != view_value(num, cur):
                    diffs.append(
                        FieldDiff(
                            f"csr{num:03x}(resulting-state)",
                            f"0x{cv[0]:x}",
                            f"0x{view_value(num, cur):x}",
                            "M3: Spike logged no write of this view here, "
                            "so the CL's composite-derived view is "
                            "checked against the committed CSR",
                        )
                    )
                continue
            # Exactly one side wrote.  M11: that is only an architectural
            # difference if the two machines' committed CSRs end up different,
            # so settle it on state — both numbers go into the report.  The
            # CL state comes from read_committed_csrs: ADR-0050 mapped read
            # for the FP views 0x001/0x002/0x003 and the fold-idiom alias
            # views 0x100/0x104/0x144 (P19 R-B — their storage keys are
            # never created, so only the architectural folded read
            # csr_file.read(tid,num) is meaningful), raw _state_csr storage
            # otherwise (P12: never the raw dict for the views).
            c_state, s_state, c_has = self._committed_csrs(num)
            if s_state is None and not c_has:
                # M11b: the CSR is not addressable in EITHER machine (Spike
                # throws on get_csr; the CL has no key and reads absent keys
                # as 0), so the write is unobservable to software on both
                # sides.  Measured: Spike's take_trap() zero-writes mtval2
                # (0x34a) / minst (0x34b), which an rv64gc (no H) Spike does
                # not even map — plan risk #4 "triage as config, not model".
                # Any real divergence this could hide resurfaces at the first
                # read, where one machine traps and the other does not.
                self.res.m11_unobservable += 1
                continue
            if s_state is None:
                diffs.append(  # CL has the CSR, Spike does not -> report
                    FieldDiff(
                        f"csr{num:03x}",
                        (
                            "NOT WRITTEN by the CL"
                            if cv is None
                            else f"0x{cv[0]:x} (CL source={cv[1]})"
                        ),
                        "NOT WRITTEN by Spike" if sv is None else f"0x{sv:x}",
                        "M11: committed in the CL "
                        f"(0x{c_state:x}) but not addressable in this "
                        "Spike config",
                    )
                )
            elif c_state != s_state:
                diffs.append(
                    FieldDiff(
                        f"csr{num:03x}",
                        (f"wrote 0x{cv[0]:x} " if cv else "no write, ")
                        + f"committed=0x{c_state:x}",
                        (f"wrote 0x{sv:x} " if sv else "no write, ")
                        + f"committed=0x{s_state:x}",
                        "M11: one-sided write and the committed CSRs "
                        "disagree — a real architectural difference",
                    )
                )
            else:
                self.res.m11_excused += 1
        return diffs

    def _committed_csrs(self, num: int):
        """(cl_value, spike_value_or_None, cl_key_present) for one CSR.

        M11 support.  ``spike_value`` is None when the CSR is not addressable
        in this Spike config (``processor_t::get_csr`` throws).

        CL side: ``cosim_cl_readout.read_committed_csrs`` = the CSRFile's
        ``_state_csr[tid]``, which the model itself reads with
        ``.get(csr_num, 0)`` (csr_file_cl.py:359) — EXCEPT the FP views
        0x001/0x002/0x003 (P12) AND the fold-idiom alias views
        0x100/0x104/0x144 (P19 R-B): those route through the ADR-0050 mapped
        read (``csr_file.read(tid, num)``) and NEVER the raw dict, whose key
        0x002 is the legacy ``MISCREG_STATUS`` reset seed, not frm, and whose
        0x100/0x104/0x144 keys are never created at all (writes fold into
        mstatus/mie/mip — an absent-key raw read would always tiebreak on a
        bogus 0).  The tiebreak compares that folded-read VALUE against
        Spike's committed state: a wrong fold value still mismatches.  A trap
        record's own trap-write is still one clock edge away from that state
        at this point, which is exactly what makes an absent CL write
        visible as a state difference rather than being papered over.
        """
        try:
            d = self.mods["read_committed_csrs"](self.tb)
        except Exception:
            d = {}
        if num in VIEW_MASKS and num not in FP_VIEW_MASKS:
            # P19 R-B: the fold-idiom views (sstatus/sie/sip) have no storage
            # key — the architectural folded read is the only meaningful CL
            # committed state (the exact P12 mapped-read sentence, extended
            # from the FP views).
            try:
                rd = self.tb.core.iew.csr_file.read.method
                c_val = int(rd(0, num)) & U64
                return (c_val, self._spike_csr(num), True)
            except Exception:
                pass  # fall through to the raw-dict read below
        c_has = num in d
        c_val = int(d.get(num, 0)) & U64
        return (c_val, self._spike_csr(num), c_has)

    def _committed_mideleg(self) -> int:
        """Committed mideleg (0x303) — the P21 gate for the derived sie/sip
        views (``v & 0x222 & mideleg_committed``).

        Raw storage read (mideleg has a real 0x303 key); absent key -> 0,
        the reset value, matching the model's folded-read gate.
        """
        try:
            d = self.mods["read_committed_csrs"](self.tb)
            return int(d.get(CSR_MIDELEG, 0)) & U64
        except Exception:
            return 0

    def _cl_csr_map(
        self, rec, diffs: list[FieldDiff]
    ) -> dict[int, tuple[int, str]]:
        """CL csr_writes -> {num: (value, source)} after M1/M2/M3/M4.

        M3 (P12) is a THREE-VIEW EXPANSION: the entry_fflags composite is
        not dropped — it is reconciled into fflags/frm/fcsr entries keyed by
        the three FP view numbers, all attributed to the record (source
        "entry_fflags").  P19 R-A additionally derives the fold-idiom
        alias-view entries (source "alias_view") from every emitted
        mie/mip/mstatus composite write record.
        """
        out: dict[int, tuple[int, str]] = {}
        ro_csr = is_read_only_csr(rec.encoding, rec.insn_len)  # M4
        for w in rec.csr_writes:
            num, val, src = w.csr_num, w.value, w.source
            if num in self.EXCLUDE:  # M1
                continue
            if num == self.PRIV_KEY:  # M2 — compared via the priv field
                continue
            if num == CSR_FCSR and src == "entry_fflags":  # M3 (P12)
                # Full three-view reconciliation: expand the record's 8-bit
                # fcsr composite into the three architectural views
                # (RISC-V unpriv §11.5) and feed them to the CSR write-set
                # compare as record-attributed CL entries —
                # fflags=c&0x1F <-> 0x001, frm=(c>>5)&7 <-> 0x002,
                # fcsr=c <-> 0x003 (if-logged).
                c = val & 0xFF
                out[CSR_FFLAGS] = (c & 0x1F, "entry_fflags")
                out[CSR_FRM] = ((c >> 5) & 0x7, "entry_fflags")
                out[CSR_FCSR] = (c, "entry_fflags")
                continue
            if ro_csr is not None and num == ro_csr and src == "wb_write":
                cur = self._spike_csr(num)  # M4: still value-checked
                if cur is not None and (val & U64) != (cur & U64):
                    diffs.append(
                        FieldDiff(
                            f"csr{num:03x}(read-form)",
                            f"0x{val:x}",
                            f"0x{cur:x}",
                            "M4: the CL's inert read-form writeback "
                            "carries a value Spike does not have",
                        )
                    )
                continue
            out[num] = (val & U64, src)
            view = ALIAS_VIEW_OF.get(num)
            if view is not None:
                # P19 R-A: the composite write record also derives the
                # record-attributed fold-idiom VIEW entry (sie/sip = v&0x222,
                # sstatus = the CL read view of v), so Spike's per-view logs
                # become two-sided value compares and the derived-only case
                # settles on Spike's committed view (M3 resulting-state).
                # P21: the sie/sip derived view is the mideleg-GATED view
                # (v & 0x222 & mideleg_committed) — the same gated view as
                # the model's folded read (csr_file_cl._read_method
                # 0x144/0x104 branches; Spike generic_int_accessor_t::
                # ip_read/ie_read = mip/mie & mideleg & read_mask).
                vval = view_value(view, val)
                if view in (CSR_SIP, CSR_SIE):
                    vval &= self._committed_mideleg()
                out[view] = (vval, "alias_view")
        return out

    # -- (8) store write sets, D3/D16/D17 + finding 1 ------------------
    def norm(self, a: int) -> int:
        return int(a) & U64

    def _in_exit_cell(self, pa: int) -> bool:
        """M8 (P18): the tohost magic cell is the 8 bytes at ``exit_pa``.

        riscv_test.h ``write_tohost`` writes that cell as a TWO-store pair
        (``sw TESTNUM, tohost`` + ``sw zero, tohost+4``), so the
        exit-mapping exclusion is keyed to the whole cell, not to the one
        store that starts at exactly ``exit_pa``.
        """
        return self.exit_pa <= pa < self.exit_pa + 8

    def _spike_mem_writes(self, rec_idx: int, r, absorbed: bool) -> None:
        """Flatten Spike's store fragments into byte lanes (M7)."""
        for mw in r.mem_writes:
            pa0 = self.norm_pa(mw.pa)  # M6
            self.res.spike_store_frags += 1
            # M8 (P18): any lane inside the tohost magic CELL — from a
            # fragment OVERLAPPING the cell, not only one starting at
            # exit_pa — is excluded from the ordered lane compare and kept
            # as the assembled cell (verified at termination).  Lanes of the
            # same fragment outside the cell are still compared (stores
            # outside the cell stay fully compared, D16).
            for i in range(int(mw.size)):
                lpa = (pa0 + i) & 0xFFFFFFFF
                lane = Lane(
                    pa=lpa,
                    byte=(int(mw.data) >> (8 * i)) & 0xFF,
                    origin=(
                        ("absorbed" if absorbed else "spike"),
                        rec_idx,
                        mw,
                    ),
                    idx=rec_idx,
                )
                (
                    self.spike_exit_lanes
                    if self._in_exit_cell(lpa)
                    else self.spike_lanes
                ).append(lane)

    def _drain_cl_stores(self) -> None:
        """Flatten CL writeback events into byte lanes (M7/M10)."""
        for e in self.ro.take_store_events():
            self.res.cl_store_events += 1
            if e.kind == "exit":  # M8 — verified at termination, not a store
                self.cl_exit_events.append(e)
                continue
            if e.kind == "cbo_hint":  # M10
                continue
            for i in range(int(e.size)):
                lpa = (e.pa_norm + i) & 0xFFFFFFFF
                if self._in_exit_cell(lpa):
                    # M8 (P18): symmetric lane normalization — a CL store
                    # lane inside the tohost magic cell is excluded from the
                    # lane compare just as its Spike counterpart is, even
                    # when the trailing ``sw zero, tohost+4`` writeback lands
                    # before termination instead of being truncated by it.
                    # Cell bytes are verified at termination (the magic word
                    # only), never here.
                    continue
                self.cl_lanes.append(
                    Lane(
                        pa=lpa,
                        byte=(int(e.data) >> (8 * i)) & 0xFF,
                        origin=("cl", e),
                        idx=e.seq,
                    )
                )

    def match_stores(self, strict: bool) -> None:
        """Prefix-match the two ordered lane streams inside the skew window.

        Cursors ARE the instance positions, because the lens mode's ``advance``
        hook moves them; matching stops as soon as either stream runs out (the
        CL's writeback lags retirement, which is what the skew window bounds).
        ``strict`` (a retirement happened this cycle) additionally lets the
        lost-store bound fire: a Spike lane the CL has not produced by
        ``skew_window`` commits later is a LOST store (D16).
        """
        while self.spike_lane_pos < len(
            self.spike_lanes
        ) and self.cl_lane_pos < len(self.cl_lanes):
            sk, ck = self.spike_lane_pos, self.cl_lane_pos
            a, b = self.spike_lanes[sk], self.cl_lanes[ck]
            if (a.pa, a.byte) == (b.pa, b.byte):
                self.spike_lane_pos += 1
                self.cl_lane_pos += 1
                self.res.lanes_matched += 1
                continue
            # Disambiguate: does either side carry an extra lane?
            if self._tail_matches(self.spike_lanes, sk + 1, self.cl_lanes, ck):
                self._report(
                    [
                        FieldDiff(
                            "store-stream: LOST store",
                            "missing",
                            self._lane_text(self.spike_lanes[sk]),
                            "the CL never produced this Spike store byte",
                        )
                    ],
                    None,
                    None,
                    self.cur_cycle,
                    advance=self._skip_spike_lane,
                )
            elif self._tail_matches(
                self.cl_lanes, ck + 1, self.spike_lanes, sk
            ):
                self._report(
                    [
                        FieldDiff(
                            "store-stream: PHANTOM store",
                            self._lane_text(self.cl_lanes[ck]),
                            "missing",
                            "the CL wrote a byte Spike's same-VA store did "
                            "not (PHANTOM — or a page-crossing split "
                            "store's 2nd fragment carrying the full logical "
                            "data, finding 1: the byte-lane view exposes "
                            "that as wrong DATA at frag1's PA)",
                        )
                    ],
                    None,
                    None,
                    self.cur_cycle,
                    advance=self._skip_cl_lane,
                )
            else:
                self._report(
                    [
                        FieldDiff(
                            "store-stream: wrong data/PA",
                            self._lane_text(self.cl_lanes[ck]),
                            self._lane_text(self.spike_lanes[sk]),
                            "first differing byte lane of the two ordered "
                            "store streams (M7)",
                        )
                    ],
                    None,
                    None,
                    self.cur_cycle,
                    advance=self._skip_both_lanes,
                )
        if strict:
            pend = [
                l
                for l in self.spike_lanes[self.spike_lane_pos :]
                if (self.res.commits_compared - int(l.idx))
                >= self.cfg.skew_window
            ]
            if pend:
                self._report(
                    [
                        FieldDiff(
                            "store-stream: LOST store (skew window)",
                            f"CL is {self.res.commits_compared - int(pend[0].idx)} "
                            "commits past it",
                            self._lane_text(pend[0]),
                            f"bounded skew window W={self.cfg.skew_window} "
                            "exceeded (D16)",
                        )
                    ],
                    None,
                    None,
                    self.cur_cycle,
                    advance=self._skip_spike_lane,
                )
                return

    def _skip_spike_lane(self):
        self.spike_lane_pos += 1

    def _skip_cl_lane(self):
        self.cl_lane_pos += 1

    def _skip_both_lanes(self):
        self.spike_lane_pos += 1
        self.cl_lane_pos += 1

    @staticmethod
    def _tail_matches(
        a: list[Lane], ia: int, b: list[Lane], ib: int, n: int = 16
    ) -> bool:
        for k in range(n):
            if ia + k >= len(a) or ib + k >= len(b):
                return True  # one stream ran out: treat as matching tail
            if (a[ia + k].pa, a[ia + k].byte) != (
                b[ib + k].pa,
                b[ib + k].byte,
            ):
                return False
        return True

    @staticmethod
    def _lane_text(l: Lane) -> str:
        kind = l.origin[0]
        if kind == "cl":
            e = l.origin[1]
            return (
                f"CL lane pa=0x{l.pa:x} byte=0x{l.byte:02x} "
                f"(kind={e.kind} frag_pa=0x{e.pa_norm:x} size={e.size} "
                f"data=0x{e.data:x} cyc={e.cycle} idx={e.idx} "
                f"frag1={e.is_frag1})"
            )
        return (
            f"{'absorbed-insn' if kind == 'absorbed' else 'Spike'} lane "
            f"pa=0x{l.pa:x} byte=0x{l.byte:02x} (commit={l.origin[1]} "
            f"va=0x{l.origin[2].va:x} pa=0x{l.origin[2].pa:x} "
            f"size={l.origin[2].size} data=0x{l.origin[2].data:x})"
        )

    # -- (9) termination ----------------------------------------------
    def finish(self) -> None:
        cfg = self.cfg
        # C4 (cluster ruling 2026-11-20): end-of-run ownership check — every
        # CSR-spy event must have been delivered to the record whose seqnum
        # matches its fire-time owner tag.  Undelivered = HARD failure (no
        # silent loss of a trap dict / wb write / fp_dirty attribution).
        undelivered = self.ro.undelivered_csr_events()
        if undelivered:
            desc = "; ".join(
                f"seq={e.seq} src={e.source} tid={e.tid} "
                f"tag={e.owner_seqnum} cyc={e.cycle}"
                for e in undelivered[:8]
            )
            if len(undelivered) > 8:
                desc += f" (+{len(undelivered) - 8} more)"
            raise self._fail(
                [
                    FieldDiff(
                        "csr-event-undelivered",
                        desc,
                        "every CSR-spy event delivered to "
                        "rec.seqnum == owner tag",
                        "C4: ownership-tagged CSR events never reached their "
                        "owner's record — attribution lost (hard failure)",
                    )
                ],
                None,
                None,
                self.cur_cycle,
            )
        # Final store-stream tail check: the TB processes the magic store in
        # program order, so every older store's writeback has landed by now.
        self.match_stores(strict=False)
        if self.spike_lane_pos != len(
            self.spike_lanes
        ) or self.cl_lane_pos != len(self.cl_lanes):
            sp = self.spike_lanes[self.spike_lane_pos :]
            cl = self.cl_lanes[self.cl_lane_pos :]
            which = self._lane_text(sp[0]) if sp else self._lane_text(cl[0])
            raise self._fail(
                [
                    FieldDiff(
                        "store-stream: unmatched tail",
                        f"CL unmatched={len(cl)}",
                        f"Spike unmatched={len(sp)}: {which}",
                        "the two store streams do not agree at end of run",
                    )
                ],
                None,
                None,
                self.cur_cycle,
            )

        # D-termination: Spike now gets up to term_bound more retired insns to
        # reach the same end the CL drove.
        bound = cfg.term_bound
        steps = 0
        seen_exit_store = False
        while steps < bound:
            # Task A exposes poll_tohost()/halted() but no tohost_seen getter;
            # halted() IS (tohost_seen || sim done || critical_error), so
            # poll-then-halt is the intended probe (no .so edit — shared
            # artifact, plan-set 1.8).
            self.spk.poll_tohost()
            if self.spk.halted():
                break
            r = self.spk.step_one()
            steps += 1
            if not r.valid:
                break
            if any(self.norm_pa(m.pa) == self.exit_pa for m in r.mem_writes):
                seen_exit_store = True
                self.res.spike_store_frags += len(r.mem_writes)
                break
            self.res.spike_extra_after_exit += 1
        self.res.spike_extra_after_exit = steps
        self.spk.poll_tohost()
        halted = bool(self.spk.halted())
        sp_exit = int(self.spk.exit_code()) if halted else None
        tb_exit = self.tb.exit_code
        self.res.exit_spike = sp_exit
        self.res.exit_cl = tb_exit
        diffs: list[FieldDiff] = []
        if tb_exit is None:
            diffs.append(FieldDiff("exit", "CL exit_code is None", "-"))
        elif not halted or sp_exit is None:
            diffs.append(
                FieldDiff(
                    "termination",
                    f"CL halted, exit={tb_exit:#x}",
                    f"Spike reached no end within {bound} retired insns "
                    f"(halted={halted} tohost_store={seen_exit_store} "
                    f"dropped_cmds={self.spk.htif_cmds_dropped()})",
                    "CL terminated early / spurious exit (D-termination)",
                )
            )
        else:
            # M8: verify Spike actually performed the terminating store — either
            # inside the compared stream (the usual case: the CL halts one cycle
            # after the store retires) or during the drain above — and that it
            # stored the same bytes the CL's suppressed exit event carried.
            if not (self.spike_exit_lanes or seen_exit_store):
                diffs.append(
                    FieldDiff(
                        "termination: tohost store",
                        f"CL exit event {self._cl_exit_data()}",
                        "Spike stored nothing at tohost",
                        "rv64ui-p-add's tohost store IS the terminating "
                        "store — Spike must see it (M8)",
                    )
                )
            elif self.spike_exit_lanes and self.cl_exit_events:
                # M8 (P18): assemble Spike's magic cell — the 8 bytes at
                # [exit_pa, exit_pa+8), last write per byte — and compare
                # ONLY the bytes the CL exit event covers (its pa..pa+size).
                # Cell bytes outside the exit event's range (the ``sw zero``
                # half of write_tohost's two-store pair) are NOT asserted.
                cell: dict[int, int] = {}
                for l in sorted(self.spike_exit_lanes, key=lambda x: x.pa):
                    cell[l.pa - self.exit_pa] = l.byte
                ce = self.cl_exit_events[-1]
                bad = []
                for i in range(int(ce.size)):
                    off = int(ce.pa_norm) + i - self.exit_pa
                    cl_b = (int(ce.data) >> (8 * i)) & 0xFF
                    sp_b = cell.get(off)
                    if sp_b != cl_b:
                        bad.append(
                            f"byte+{off:x} CL=0x{cl_b:02x} Spike="
                            + (
                                "missing"
                                if sp_b is None
                                else f"0x{sp_b:02x}"
                            )
                        )
                if bad:
                    sp_val = 0
                    for off, b in cell.items():
                        sp_val |= b << (8 * off)
                    diffs.append(
                        FieldDiff(
                            "termination: tohost data",
                            f"CL stored 0x{int(ce.data):x} "
                            f"({ce.size}B) at 0x{ce.pa_norm:x}",
                            f"Spike cell 0x{sp_val:x} ({len(cell)}B): "
                            + "; ".join(bad),
                            "same suppressed exit store, both sides; only "
                            "the exit event's covered bytes are compared (M8)",
                        )
                    )
            # exit-code mapping: CL carries the raw tohost word, Spike the
            # decoded >>1 form (htif.cc).  pass: CL=1, Spike=0.
            if tb_exit != ((sp_exit << 1) | 1):
                diffs.append(
                    FieldDiff(
                        "exit-code",
                        f"{tb_exit:#x}",
                        f"{sp_exit:#x} (raw {((sp_exit << 1) | 1):#x})",
                        "CL raw vs Spike decoded (>>1)",
                    )
                )
            if self.spk.htif_cmds_dropped():
                diffs.append(
                    FieldDiff(
                        "htif-dropped-cmds",
                        "0",
                        str(self.spk.htif_cmds_dropped()),
                        "a device command landed on tohost; D7 never "
                        "runs htif_t::run() so it was not serviced",
                    )
                )
        if diffs:
            raise self._fail(diffs, None, None, self.cur_cycle)

    def _cl_exit_data(self):
        return [
            f"0x{int(e.data):x}@0x{e.pa_norm:x}/{e.size}"
            for e in self.cl_exit_events
        ]

    # -- helpers -------------------------------------------------------
    def nop_like(self, r) -> bool:
        """D11's behavioural NOP test (the ADR-0012 class test is separate).

        Empty reg/mem/csr write set AND fall-through pc.  mem_reads is part of
        the emptiness test so a load-into-x0 cannot masquerade as a dropped
        NOP.  Never applied to a trapped record (finding 3): a trap is never a
        NOP, so it must fall through to the mismatch path.
        """
        if r.trapped:  # finding 3
            return False
        return (
            not r.reg_writes
            and not r.mem_writes
            and not r.mem_reads
            and self.norm(r.npc) == self.norm(r.pc + r.insn_len)
        )

    def _spike_csr(self, num: int) -> int | None:
        try:
            return int(self.spk.get_csr(num)) & U64
        except Exception:
            return None  # CSR not implemented in this Spike config

    def _spike_line(self, r) -> str:
        def nm(w):
            if w.kind == REG_INT:
                return f"x{w.num}"
            if w.kind == REG_FP:
                return f"f{w.num}"
            if w.kind == REG_CSR:
                return f"c{w.num:03x}"
            return f"k{w.kind}:{w.num}"

        regs = " ".join(f"{nm(w)}=0x{w.val:x}" for w in r.reg_writes)
        st = " ".join(
            f"[st 0x{m.va:x}->0x{m.pa:x} {m.size}b 0x{m.data:x}]"
            for m in r.mem_writes
        )
        return (
            f"SPK pc=0x{r.pc:x} npc=0x{r.npc:x} insn=0x{r.insn_bits:x} "
            f"len={r.insn_len} priv={r.priv} ret={r.retired} "
            f"tr={r.trapped} absorbed={r.absorbed} {regs} {st}"
        ).rstrip()

    # -- reporting -----------------------------------------------------
    def _context_text(self) -> str:
        out = ["--- last compared commits (CL | Spike):"]
        for p in self.pairs[-6:]:
            out.append(f"  [{p.commit_no:4d}] cyc={p.cycle} {p.cl_line}")
            out.append(f"          | {p.spike_line}")
            for a in p.absorbed:
                out.append(f"          | absorbed NOP {a}")
        return "\n".join(out)

    def _forward_context_text(self) -> str:
        """±5 of context: the backward side is the recorded pairs; the forward
        side is best-effort collection after the mismatch (report-only, never
        raises)."""
        out: list[str] = ["--- forward context, Spike (next 5 retired):"]
        try:
            for _ in range(5):
                r = self.spk.step_one()
                if not r.valid:
                    out.append("  (spike stopped retiring)")
                    break
                out.append(f"  {self._spike_line(r)}")
        except Exception as e:  # pragma: no cover - report only
            out.append(f"  (unavailable: {e})")
        out.append("--- forward context, CL (next 5 commits):")
        try:
            got = 0
            budget = 200  # report-only: never spin the sim hunting for context
            prev = self.ro.last_committed_seqnum()
            while got < 5 and budget > 0:
                head = self.ro.capture_head()
                self.tb.sim_tick()
                budget -= 1
                cmt = self.ro.last_committed_seqnum()
                if cmt != prev:
                    if head is None:
                        out.append("  (retire without a captured head)")
                        break
                    rec = self.ro.read_committed_write_set(head)
                    out.append(f"  {rec.line()}")
                    prev = cmt
                    got += 1
                if self.tb.halted:
                    out.append("  (CL halted)")
                    break
        except Exception as e:  # pragma: no cover - report only
            out.append(f"  (unavailable: {e})")
        return "\n".join(out)

    def _build_report(
        self, diffs, rec, r, cycle: int, nfound: int, forward: bool = True
    ) -> str:
        pc = getattr(rec, "pc", None) or (getattr(r, "pc", None) or 0)
        head = [
            "=== COSIM MISMATCH ============================================",
            f"test            : {self.res.test}",
            f"elf             : {self.cfg.elf}",
            f"commit index    : {self.res.commits_compared} (CL seqnum "
            f"{getattr(rec, 'seqnum', '-')})",
            f"CL cycle        : {cycle}",
            f"pc              : 0x{pc:x}",
            f"encoding        : CL "
            f"0x{getattr(rec, 'encoding', 0):x} | Spike "
            f"0x{getattr(r, 'insn_bits', 0):x} (len CL "
            f"{getattr(rec, 'insn_len', '-')}/Spike "
            f"{getattr(r, 'insn_len', '-')})",
            f"seeds           : PYMTL3_SEED={os.environ.get('PYMTL3_SEED', '<unset>')} "
            f"PYTHONHASHSEED={os.environ.get('PYTHONHASHSEED', '<unset>')} "
            f"PYMTL3_SCHED_PERM_SEED="
            f"{os.environ.get('PYMTL3_SCHED_PERM_SEED', '<unset>')}",
            f"failing fields  : {len(diffs)}",
        ]
        for i, d in enumerate(diffs, 1):
            head.append(
                f"  [{i}] {d.field}: CL {d.cl} | Spike {d.spike}"
                + (f"   ({d.note})" if d.note else "")
            )
        head.append(f"CL write set    : {rec.line() if rec else '-'}")
        head.append(f"Spike write set : {self._spike_line(r) if r else '-'}")
        body = [self._context_text()]
        if forward:
            body.append(self._forward_context_text())
        else:
            body.append(
                "--- forward context: not collected, because ticking "
                "the CL and stepping Spike for report purposes would "
                "desync the --max-report lens"
            )
        lens = (
            "aborting per D1 fail-fast"
            if self.cfg.max_report == 1
            else "continuing because --max-report=%d" % self.cfg.max_report
        )
        tail = [
            self._summary_text(),
            "  (mismatches found so far: %d; %s)" % (nfound, lens),
            "  (forward context above was collected AFTER the mismatch; it is",
            "   report-only and is not part of the compared history.)",
            "================================================================",
        ]
        return "\n".join(head + body + tail)

    def _note(self, diffs, rec, r, cycle):
        if not self.res.mismatches:
            self.res.mismatches = diffs
            self.res.mismatch_commit = self.res.commits_compared
            self.res.mismatch_cycle = cycle
            self.res.mismatch_pc = (
                getattr(rec, "pc", None) or getattr(r, "pc", None) or 0
            )
        self.res.mismatch_list.append(diffs)

    def _fail(
        self, diffs: list[FieldDiff], rec, r, cycle: int
    ) -> CosimMismatch:
        """Abort the run at this mismatch (D1 fail-fast).

        Used for every mismatch when max_report==1, and unconditionally for
        the desync conditions (lost CL commit, non-NOP absorbed record,
        spike-not-retiring, retire-detector) where continuing would compare
        unrelated instructions against each other.
        """
        self._note(diffs, rec, r, cycle)
        self._mismatch_report = self._build_report(
            diffs, rec, r, cycle, len(self.res.mismatch_list), forward=True
        )
        return CosimMismatch(self._mismatch_report)

    def _report(
        self, diffs: list[FieldDiff], rec, r, cycle: int, advance=None
    ) -> None:
        """Field-level mismatch.  max_report==1 (the default) aborts: D1.

        With --max-report N>1 the first N-1 are printed and the compare
        continues, so the lens can enumerate findings instead of only the
        first.  This never turns a mismatch into a pass: the verdict is
        MISMATCH either way and every printed block states how many were
        found.
        """
        self._note(diffs, rec, r, cycle)
        if len(self.res.mismatch_list) >= self.cfg.max_report:
            self._mismatch_report = self._build_report(
                diffs, rec, r, cycle, len(self.res.mismatch_list)
            )
            raise CosimMismatch(self._mismatch_report)
        print(
            self._build_report(
                diffs,
                rec,
                r,
                cycle,
                len(self.res.mismatch_list),
                forward=False,
            ),
            flush=True,
        )
        self.res.downgraded += 1
        if advance:
            advance()

    def _summary_text(self) -> str:
        r = self.res
        if r.mismatch_list:
            extra = "  *** mismatches found: %d (first: %s) ***" % (
                len(r.mismatch_list),
                r.mismatches[0].field,
            )
            if r.downgraded:
                extra += (
                    "  \n  *** %d of them were PRINTED, not masked — "
                    "--max-report lens, verdict stays MISMATCH ***"
                    % r.downgraded
                )
        else:
            extra = ""
        per_k = (
            (r.wall_s / r.commits_compared * 1000.0)
            if r.commits_compared
            else 0.0
        )
        return "\n".join(
            [
                f"--- verdict            : {r.verdict}{extra}",
                f"--- commits compared   : {r.commits_compared}",
                f"--- CL cycles          : {r.cl_cycles} (halted={r.cl_halted})",
                f"--- multi-retire ticks : {r.multi_retire_spy_ticks} ticks "
                "retired >1 insn while CSR-spy events awaited their owner "
                "(C4: per-record owner-tag attribution is invariant-checked, "
                "violation = hard failure)",
                f"--- Spike steps        : {r.spike_steps} retired-record steps; "
                f"{r.spike_serialize_absorbed} serialize/WFI absorbs internal to "
                "step_one() (D12)",
                f"--- absorbed as NOP    : {r.absorbed_nop} (D11 / ADR-0012 true "
                "NOP elimination)",
                f"--- SC verdicts (D19)  : source={self.cfg.sc_verdict_source} — "
                f"{r.sc_compared} compared, {r.sc_agree} agree, "
                f"{r.sc_mismatch} mismatch"
                + (
                    f" (first pc=0x{r.sc_first_mismatch_pc:x})"
                    if r.sc_first_mismatch_pc
                    else ""
                )
                + f", {r.sc_unjudgeable} unjudgeable"
                f"; injected: {r.sc_injected or 'none'}",
                f"--- absorb examples    : {self.absorb_examples}",
                f"--- M11 excused        : {r.m11_excused} one-sided CSR writes "
                "whose committed state agrees; "
                f"{r.m11_unobservable} to CSRs unaddressable in BOTH configs "
                "(M11b)",
                f"--- M14 excused        : {r.m14_excused} counter-derived "
                "int writes whose VALUE compare was suppressed "
                "(presence still checked; M14)",
                f"--- M15 annotated      : {r.m15_annotated} counter "
                "reads back-annotated into Spike from the CL record "
                "(M15)",
                f"--- int/FP writes      : {r.int_writes_compared} int, "
                f"{r.fp_writes_compared} FP raw-64, "
                f"{r.csr_entries_compared} CSR entries",
                f"--- traps compared     : {r.traps_compared} (D8 composite)",
                f"--- stores             : {r.cl_store_events} CL writeback "
                f"events, {r.spike_store_frags} Spike fragments, "
                f"{r.lanes_matched} byte lanes matched (window "
                f"{self.cfg.skew_window})",
                f"--- exit               : CL raw={r.exit_cl} Spike decoded="
                f"{r.exit_spike} (mapping (Spike<<1)|1)",
                f"--- spike insns after CL halt : {r.spike_extra_after_exit} "
                f"(bound {self.cfg.term_bound})",
                f"--- wall               : {r.wall_s:.2f}s "
                f"({per_k:.2f}s per 1K commits — plan risk #6)",
            ]
        )


def cosim_mappings_text() -> str:
    """The one mapping table the plan asks for (Task-B item 7)."""
    return MAPPING_TEXT


def cosim_enabled() -> bool:
    """D21 — co-simulation is OFF unless explicitly enabled."""
    return os.environ.get("PYO3_COSIM", "") == "1"


def run_cosim(cfg: CosimConfig, verbose: bool = True) -> CosimResult:
    """Build one (TB, Spike) pair and run the lockstep check to completion.

    ONE build per process (Task C finding 4): call this once per ELF, or in a
    subprocess per ELF.
    """
    if not cfg.elf or not os.path.isfile(cfg.elf):
        raise RuntimeError(f"ELF not found: {cfg.elf}")
    mods = _import_pymtl3()  # sys.path setup happens here
    # Same seeding as tools/diag/commit_log.py so the CL cycle counts are
    # reproducible (the *architectural* stream is seed-independent; see Task C
    # finding 4).  Must precede apply(), which is where the schedule shuffle
    # consumes the random state.
    from pymtl3.dsl.Component import Component

    if hasattr(Component, "reset_test_state"):
        Component.reset_test_state()
    random.seed(int(os.environ.get("PYMTL3_SEED", "42")))
    spm = _import_spike()
    if verbose:
        print(
            f"[cosim] {cfg.name}: tb+spike build "
            f"(pymtl3={'COPY' if os.environ.get('PYO3_PYMTL3_COPY') else 'canonical'}"
            f" {PYMTL3_DIR})",
            flush=True,
        )
    drv = CosimDriver(cfg, mods, spm).build()
    if verbose:
        print(
            f"[cosim] entry=0x{drv.entry:x} tohost=0x{drv.exit_pa:x} "
            f"isa={cfg.isa} window={cfg.skew_window} "
            f"term_bound={cfg.term_bound} sc={cfg.sc_verdict_source}"
            f"{'' if cfg.sc_verdict_source != 'always' else f'({cfg.sc_verdict})'}",
            flush=True,
        )
        print(
            "[cosim] compare mappings:\n" + cosim_mappings_text(), flush=True
        )
    return drv.run()
