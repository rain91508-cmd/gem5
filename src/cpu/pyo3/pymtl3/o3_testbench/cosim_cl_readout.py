"""cosim_cl_readout — CL-side committed-write-set readout for the Spike
lockstep co-simulation (plan-set 2026-09-11-spike-cosim, Task C).

This module is a PURE-READ OBSERVER of a constructed
``O3CoreBareMetalTbCL``.  It extracts, per retired instruction, the CL's
committed write set (int/FP dest values, fflags, CSR writes, trap fields,
PC/encoding) plus the ordered store-writeback stream, so the co-sim driver
(Task B) can compare against Spike's ``StepRecord``.

Design rules it implements (ADR 0013 / plan-set §0):
  D2  true self-checking: everything is read from CL committed state
      (ROB head + PRF + CSRFile + SQ), never back-doored from Spike.
  D8  trap fields ride the record: fault_code/addr/addr2/inst (FaultInfo)
      + the applied trap-CSR update dict.
  D9  CSR writes compared; timing CSRs (time/mcycle/minstret/cycle/hpm
      counters) EXCLUDED by default (``EXCLUDED_CSR_NUMS``).
  D10 fflags as a SEPARATE write (entry.dest_fflags_val, 8-bit fcsr
      composite), never folded into the FP register value.
  D13/D14 external Python readout only: NO CL model source edits, NO
      @update_once, NO schedule perturbation.  It reads the same state the
      commit stage reads (``rob.rob_read_head`` public combinational read
      port + ``commit._state_last_committed_seqnum`` +
      ``prf.state_int/state_float`` + ``csr_file._state_csr``), following
      the proven ``tools/diag/commit_log.py`` capture discipline: EVERYTHING
      the record reports (ROB head fields, the dest values read out of the
      PRF, the committed priv) is snapshotted BEFORE ``sim_tick()``; after
      the tick only the retire detector (``last_committed_seqnum``) is read.

      WHY THE VALUE READS MUST BE PRE-TICK (bug fixed 2026-09-12, Task C):
      instruction retire FREES the head's phys dest in the very same tick,
      so ``prf.state_int[pidx]`` read after the tick belongs to the free
      list and can be reallocated + overwritten by a younger instruction --
      the retired value is not guaranteed to survive the tick.  Same class
      on priv: the trap/return CSR update visible at the retire tick's
      ``_state_csr`` edge makes a POST-tick priv read report the NEW
      privilege (measured on rv64ui-p-add: mret @0x8000018c pre=3 post=0,
      ecall @0x800006b0 pre=0 post=3; Spike's StepRecord.priv is
      last_inst_priv, i.e. the pre-tick value on both).
  D15 store records come from the TB dcache writeback stream (the
      ``StoreToDCacheReq`` edge already routed to
      ``tb._dcache_store_pa_req_method``).  The record carries NO pc/seqnum
      (plan-set §1.5) — the collector appends in program/writeback order;
      skew-window pairing is Task B's job.  CBO.ZERO (64B zero write) and
      cbo.inval/clean/flush (no-op hints) are classified so they cannot
      masquerade as phantom stores; split-store fragments (is_frag1) are
      exposed separately and NOT pre-merged.
  D16/D17 ``norm_pa()`` mirrors the TB's ``_norm_addr`` (PA masked to
      & 0xFFFFFFFF, TB:576).  Convention: CL PAs are reported BOTH raw
      (as the model's Sv39 walker produced them, possibly Python-signed)
      and normalized; Spike's full-width PAs must be masked with the same
      32-bit rule before a PA<->PA compare (the -p- physical map is < 4 GiB).
  D19 the SC verdict is READ, not computed: it is the retiring SC's ``rd``
      dest value (RISC-V rd = !success).  ``read_sc_reservation()`` also
      exposes the SQ's reservation registers for the driver's back-annotate.

Observer mechanism (why the method spies are schedule-safe):
  The CL exposes its external interactions as pymtl3 CallerIfcCL/CalleeIfcCL
  ports whose dispatch is a *dynamic Python attribute read at call time*
  (``NonBlockingIfc.__call__ → self.method(...)``).  Replacing that
  attribute with a pass-through recorder is exactly what the TB's own
  ``wire_handlers()`` does (``tb.core.lsq_dcache_store_pa_req.method =
  handler``) — no files change, no update blocks added, no DAG node added,
  no new state the model can read, original handler still invoked.  The
  wrapper additionally snapshots the callee's ``_pending_*`` CSR slot after
  delegation to capture the write's *resolved* (post-fold / post-WARL)
  (csr_num, value) — a plain read, at the same moment the model reads it.

Spike StepRecord contract alignment (Task A):
  CLCommitRecord.pc / .encoding / .insn_len  ←  pc / insn_bits / insn_len
  CLCommitRecord.reg_writes[(type,num,val64)] ←  reg_writes same shape
      (type: 0=int, 1=fp — identical numbering to Spike's reg-class codes)
  CLCommitRecord.csr_writes[(num,val64)]     ←  csr_writes
      (fcsr-family FP side effects appear HERE as CSR 0x003 writes, plus a
      convenience copy in .fflags; Spike logs the same effect as a type-4
      CSR-1 (fflags) write — driver reconciles)
  CLCommitRecord.trapped/.cause/.tval        ←  trapped/cause/tval
  CLCommitRecord.stores / .loads             ←  ALWAYS [] on the CL side:
      stores are compared as a separate ordered stream (D16), and Spike
      load data is not logged (§1.1) so loads are proven via reg_writes.
  retired is implicit (records are produced only on a detected retire).

Attribution conventions Task B must know:
  * WRITE-EVENT GATING (C2, cluster ruling 2026-11-20): record ``reg_writes``
    are OBSERVED WriteBack ``rf_write`` events.  A WriteBack ``rf_write`` /
    ``fflags_write`` spy (value-carrying, same dynamic-method pattern as the
    ``wb_csr_write`` spy) records each fired write tagged with the owning
    instruction's seqnum (read at fire time from the completion bundle being
    processed).  ``read_committed_write_set`` emits a dest ONLY for a dest
    whose phys slot carried an observed write event owned by this record's
    seqnum -- the PRE-tick PRF read stays the VALUE SOURCE for those dests.
    A faulting instruction's never-written phys slot (an ALLOCATION
    RESIDUAL) therefore emits nothing (Spike's trap write sets are empty),
    while a genuine premature rd publish still emits and trips D8's
    ``trap.dest-writes`` (its teeth are kept; no blanket suppression on
    ``trapped``).
  * OWNERSHIP-TAGGED CSR EVENTS (C4, cluster ruling 2026-11-20): every
    CSR-spy event carries its owning seqnum AT FIRE TIME -- ``trap_write``
    -> the ROB head's seqnum at the trap-take (the head-time generator's own
    head read), ``wb_csr_write`` -> the WB'd instruction's seqnum (the
    completion bundle being processed), ``fp_dirty`` -> the retiring
    FP-state-writing instruction's seqnum.  The drain delivers an event ONLY
    to the record with ``rec.seqnum == tag`` (events wait for their owner,
    never attach to a neighbour); every record verifies this ownership
    invariant on assembly, and undelivered events at end-of-run are a HARD
    failure (no silent loss).
  * Priv on every record -- trap-taking, trap-returning or plain -- is the
    PRE-tick privilege, i.e. the privilege the retiring instruction executed
    in (Spike's StepRecord.priv = last_inst_priv).  It is captured by
    ``capture_head`` BEFORE the tick, so neither a taken trap (->M) nor an
    mret/sret (->MPP) at that tick's clock edge can leak the NEW privilege
    into the record.
  * sstatus/sie/sip writes are folded into mstatus/mie/mip by the model's
    write method; the resolved tuple reports the folded key, the raw tuple
    reports the architectural number as executed.
"""

import os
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

from o3.csr_file_cl import (
    MISCREG_PRV_KEY,
    TRAP_WRITE_KEYS,
    TrapWriteSlot,
    csr_state_lookup,
    csr_state_to_dict,
)


def _committed_prv(csr_file, tid):
    """The committed privilege (the dict form's
    _state_csr[tid].get(MISCREG_PRV_KEY, 3)): the prv field when the
    key is present, else the M-mode default 3."""
    present, value = csr_state_lookup(
        csr_file._state_csr[tid], MISCREG_PRV_KEY
    )
    return value if present else 3
from o3.interfaces.commit_rob_ifc import ROBReadHeadReq

# Reg-class constants (interfaces/types.py:38) — same numbering the
# driver/StepRecord contract uses for Spike (int=0, fp=1).
from o3.interfaces.types import (
    REG_CLASS_FFLAGS,
    REG_CLASS_FLOAT,
    REG_CLASS_INT,
)

U64 = 0xFFFFFFFFFFFFFFFF
PA32 = 0xFFFFFFFF

# D9 exclusion: timing / counter CSRs that can NEVER agree (cycle-accurate
# CL vs CPI=1 Spike).  Numbers: cycle 0xC00, time 0xC01, instret 0xC02,
# hpmcounter3..31 0xC03..0xC1F; machine-side mirrors mcycle 0xB00,
# minstret 0xB02, mhpmcounter3..31 0xB03..0xB1F.  (0xB80 is the RV32-only
# ``mcycleh`` number; this model is RV64 so machine-side mcycle is 0xB00.)
EXCLUDED_CSR_NUMS = frozenset(
    {0xC00, 0xC01, 0xC02, 0xB00, 0xB02}
    | set(range(0xC03, 0xC20))
    | set(range(0xB03, 0xB20))
)

# FCSR composite (frm[7:5]|fflags[4:0]) architectural number.
CSR_FCSR = 0x003

# P7/M2 (ADR-0013 D8/D12 fetch-trap amendment): ``fault_code`` values that
# can belong to the FETCH-FAULT placeholder DynInst — i.e. the trap was
# raised on the instruction-FETCH side (Spike's ``mmu->load_insn()`` path):
# instruction access fault (1), instruction page fault (12), fetch
# guest-page fault (0x14), and the misaligned-fetch sentinel
# (FAULT_TYPE_MISALIGNED_FETCH = 0x100 -> mcause 0).  A fetch-side trap
# composite has NO encoding; the placeholder is fetched out of a
# zero-filled faulted line, which is what gives it its
# ``inst_size=2 enc=0x0`` shape.
FETCH_FAULT_CODES = frozenset({0x001, 0x00C, 0x014, 0x100})


def norm_pa(addr: int) -> int:
    """D16/D17 address normalization convention (mirrors TB _norm_addr).

    The TB masks every physical address ``& 0xFFFFFFFF`` before touching
    its sparse memory (``O3CoreBareMetalTbCL._norm_addr``, TB:576) because
    the Sv39 walker's rvSext yields Python-signed ints.  Spike logs full
    64-bit PAs.  BOTH sides must be passed through this function before a
    PA<->PA comparison.
    """
    return int(addr) & PA32


def mask_encoding(inst_word: int, inst_size: int) -> int:
    """Mask the raw fetch-window word to the instruction's actual size.

    ``ROBEntry.inst_word`` is a 32-bit read at the instruction's first byte
    (per_thread_fetch_cl._extract_inst); for a 16-bit RVC instruction the
    upper half is the FOLLOWING bytes, so a 2-byte instruction must be
    masked to its low 16 bits to match Spike's ``insn_bits``.
    """
    return int(inst_word) & (0xFFFF if inst_size == 2 else 0xFFFFFFFF)


def arch_trap_cause(fault_code: int) -> int:
    """P25: map the internal FaultInfo ``fault_code`` to the ARCHITECTURAL
    mcause the trap record's ``cause`` field carries (the F1 class-table
    cause numbers, Commit_Block_Spec §3.6 — Spike's StepRecord.cause is the
    trap_t cause, i.e. the architectural mcause).

    The class-table cause numbers ARE the mcause numbers — illegal 2,
    breakpoint 3, misaligned load/store 4/6, access/page 1/5/7/12/13/15,
    ECALL 8/9/11, guest faults 0x14-0x17 — and the bit-63 interrupt
    encoding is the architectural mcause too, so those pass through
    unchanged.  Only the internal-only sentinels map (the same mcause
    computation commit_cl._build_head_trap_dict performs):
      * FAULT_TYPE_MISALIGNED_FETCH (0x100) -> mcause 0 (the 0x100
        sentinel exists only because fault_code==0 already encodes
        return-from-trap in the FaultInfo routing; it is internal-only),
      * the MCE noCapableFU sentinel (0xFF) -> mcause 0x13 (G-B/G-D).
    ONLY the compared record ``cause`` field is mapped — the FaultInfo
    encoding and any 0x100-based logic (e.g. FETCH_FAULT_CODES above)
    stay internal.
    """
    if fault_code == 0x100:  # FAULT_TYPE_MISALIGNED_FETCH sentinel
        return 0
    if fault_code == 0xFF:  # MCE noCapableFU sentinel (G-B/G-D)
        return 0x13
    return fault_code


# P26 (plan-set 2026-11-24 §P26): the interrupt-class FaultInfo marker
# (RiscvISA.FAULT_TYPE_INTERRUPT = 1<<63) — set in the ``fault_code`` of the
# interrupt FaultInfo that ``commit_cl._build_head_trap_dict`` consumes and
# therefore in the trap composite's mcause(0x342)/scause(0x142) write.
FAULT_TYPE_INTERRUPT_BIT = 1 << 63


def _interrupt_trap_fields(
    updates: Optional[Dict[Any, Any]]
) -> Optional[Tuple[int, int, int, int]]:
    """P26: is ``updates`` an interrupt-class trap_write composite?

    Returns ``(cause, tval, tval2, tinst)`` — the trap fields as the
    interrupt FaultInfo carried them (``fault_code`` = FAULT_TYPE_INTERRUPT|
    code, ``fault_addr/addr2/inst`` = 0) — when the composite carries a
    bit-63 cause in its mcause/scause write; None otherwise.  Values are
    read from the composite itself (built from that FaultInfo by
    ``_build_head_trap_dict``, which writes mtval/stval/mtval2/htval/
    mtinst/htinst unconditionally — F1): cause = the full bit-63 mcause,
    tval/tval2/tinst = the FaultInfo's zeros.  Both the enter-M dict
    (0x342/0x343/0x34B/0x34A) and the delegated S dict
    (0x142/0x143/0x643/0x64A) are covered.
    """
    if not isinstance(updates, dict):
        return None
    cause = None
    for num in (0x342, 0x142):  # mcause / scause
        if isinstance(updates.get(num), int):
            cause = int(updates[num]) & U64
            break
    if cause is None or not (cause & FAULT_TYPE_INTERRUPT_BIT):
        return None

    def _pick(*nums: int) -> int:
        for num in nums:
            if isinstance(updates.get(num), int):
                return int(updates[num]) & U64
        return 0

    return (
        cause,
        _pick(0x343, 0x143),  # mtval / stval
        _pick(0x34B, 0x643),  # mtval2 / htval
        _pick(0x34A, 0x64A),  # mtinst / htinst
    )


# ---------------------------------------------------------------------------
# Data shapes
# ---------------------------------------------------------------------------


@dataclass
class CLRegWrite:
    """One architectural register write of a retired instruction."""

    reg_class: int  # REG_CLASS_INT(0)/REG_CLASS_FLOAT(1) — Spike type
    arch_num: int  # rd/fd number (flat_dest_reg index)
    phys_flat: int  # physical reg flat_index (diagnostics: (name=P##))
    value: int  # raw 64-bit committed value (no masking beyond width)


@dataclass
class CLCsrWrite:
    """One architectural CSR write attributed to a retired instruction."""

    csr_num: int
    value: int  # RESOLVED (post fold/WARL) value when available
    raw_value: int  # value as passed to the write port (pre fold)
    source: str  # "entry_fflags" | "wb_write" | "trap_write"


@dataclass
class CLStoreEvent:
    """One dcache store-writeback request (D15) — raw record, ordered.

    kind classifies the request exactly as the TB's up_dcache_process will
    treat it (plan-set §1.5):
      "store"    regular data write        (driver compares this)
      "cbo_zero" CBO.ZERO — a 64B zero write at the block-aligned address
      "cbo_hint" cbo.inval/clean/flush — cache-hint NO-OP (never a store)
      "exit"     magic tohost/exit store — SUPPRESSED by the TB (not a
                 memory write; it is what terminates the run)
    """

    seq: int  # monotonic collector sequence number (program/writeback order)
    cycle: int  # tb._dbg_cycle at arrival (writeback is 1+ cycles after
    #               retirement — skew-window pairing is Task B's job)
    kind: str
    phys_addr: int  # raw PA as the Sv39 walker produced it (may be signed)
    pa_norm: int  # norm_pa(phys_addr) — the address the TB will write
    size: int
    data: int
    cbo_type: int  # CboType enum value: 0 NONE,1 INVAL,2 CLEAN,3 FLUSH,4 ZERO
    idx: int  # SQ entry index (response routing tag — NOT an instruction id)
    is_frag1: bool  # 2nd fragment of a split store (both frags exposed)
    # FRAGMENT-DATA QUIRK (Task B, verify against Spike): the SQ passes the
    # FULL logical store_data on BOTH split fragments with per-fragment
    # (paddr,size) (sq_store_cl.py:2403-2426) — fragment byte selection is
    # address-implied, not data-shifted.  Fragments are exposed verbatim
    # (D15: no pre-merge); the driver normalizes fragment grouping on both
    # sides (plan-set risk #2).


@dataclass
class CLHeadSnapshot:
    """Pre-``sim_tick()`` snapshot of the ROB head entry (commit_log.py
    discipline).  The ROB slot is recycled after retire, so every value is
    COPIED out -- INCLUDING the PRF dest values and the committed priv, which
    the retire frees / rewrites during the same tick (see module
    docstring)."""

    valid: bool = False
    tid: int = 0
    seqnum: int = 0
    pc: int = 0
    inst_size: int = 4
    inst_word: int = 0
    num_dests: int = 0
    flat_dest: List[Tuple[int, int]] = field(default_factory=list)
    # (reg_class, per-class index)
    phys_dest: List[Tuple[int, int, int]] = field(default_factory=list)
    # (reg_class, index, flat_index)
    # PRE-tick value of every int/float dest, parallel with ``phys_dest``
    # (None = class not read in v1 / read failed -> post-tick fallback).
    dest_values: List[Optional[int]] = field(default_factory=list)
    # PRE-tick committed privilege (MISCREG_PRV_KEY); None if unavailable.
    priv: Optional[int] = None
    is_store: bool = False
    is_load: bool = False
    is_lr: bool = False
    is_store_conditional: bool = False
    is_atomic: bool = False
    # D8 trap state as Commit will see it at the head:
    fault_valid: bool = False
    fault_code: int = 0
    fault_addr: int = 0
    fault_addr2: int = 0
    fault_inst: int = 0
    # trap/return CSR update dict per the head-time merge rule
    # (shared fault-slot for a taken fault, entry's own for a returning
    # mret/sret): {csr_num: value}, possibly with the "_redirect" str key.
    trap_updates: Optional[Dict[Any, Any]] = None
    # D10: 8-bit fcsr composite carried on the entry (WB-captured)
    dest_fflags_val: int = 0
    has_fflags_dest: bool = False


@dataclass
class CLCommitRecord:
    """The CL side of one StepRecord comparison (see module docstring)."""

    pc: int
    encoding: int  # inst_word masked to inst_size (RVC 2 vs 4 byte)
    inst_word: int  # raw fetch-window word (diagnostics)
    insn_len: int  # inst_size (2/4) — Spike field name
    seqnum: int
    tid: int
    priv: int  # committed priv PRE-tick = the priv the insn executed in
    reg_writes: List[CLRegWrite] = field(default_factory=list)
    other_dests: List[Tuple[int, int]] = field(default_factory=list)
    # (reg_class, arch_num) dests of classes not read in v1 (vec/mat/cc/…)
    fflags: Optional[int] = None  # 8-bit fcsr composite, D10 (None=no dest)
    csr_writes: List[CLCsrWrite] = field(default_factory=list)
    stores: List[CLStoreEvent] = field(default_factory=list)  # always [] —
    loads: List[Tuple[int, int, int]] = field(default_factory=list)  #  D15/D16
    is_store: bool = False
    is_load: bool = False
    is_lr: bool = False
    is_sc: bool = False
    is_atomic: bool = False
    sc_success: Optional[bool] = (
        None  # D19 verdict, read from rd (None=not SC)
    )
    # D8 composite trap event:
    trapped: bool = False
    cause: int = 0
    tval: int = 0
    tval2: int = 0  # fault_addr2 (hypervisor mtval2)
    tinst: int = 0  # fault_inst (hypervisor mtinst)
    trap_updates: Optional[Dict[Any, Any]] = None  # snapshot dict
    trap_redirect_pc: Optional[int] = None  # "_redirect" (delegated S-mode)
    # fault_addr of a fault_code==0 FaultInfo = mret/sret return target:
    return_target: Optional[int] = None

    # -- Spike-shaped convenience views -------------------------------
    def reg_write_tuples(self) -> List[Tuple[int, int, int]]:
        """[(type, num, val64)] — 1:1 with StepRecord.reg_writes."""
        return [(w.reg_class, w.arch_num, w.value) for w in self.reg_writes]

    def csr_write_tuples(self) -> List[Tuple[int, int]]:
        """[(num, val64)] resolved — 1:1 with StepRecord.csr_writes."""
        return [(w.csr_num, w.value) for w in self.csr_writes]

    def line(self) -> str:
        parts = [
            f"CL cmt tid={self.tid} sn={self.seqnum} pc=0x{self.pc:x} "
            f"len={self.insn_len} enc=0x{self.encoding:x} priv={self.priv}"
        ]
        if self.trapped:
            parts.append(
                f"TRAP cause={self.cause} tval=0x{self.tval:x}"
                + (
                    f" redirect=0x{self.trap_redirect_pc:x}"
                    if self.trap_redirect_pc is not None
                    else ""
                )
            )
        for w in self.reg_writes:
            nm = "x" if w.reg_class == REG_CLASS_INT else "f"
            parts.append(f"{nm}{w.arch_num}=0x{w.value:016x}(P{w.phys_flat})")
        for c in self.csr_writes:
            parts.append(f"c{c.csr_num:03x}=0x{c.value:x}[{c.source}]")
        if self.fflags is not None:
            parts.append(f"fflags(fcsr)=0x{self.fflags:02x}")
        if self.sc_success is not None:
            parts.append(f"SC={'pass' if self.sc_success else 'fail'}")
        return " ".join(parts)


# ---------------------------------------------------------------------------
# Head capture (pre-tick)
# ---------------------------------------------------------------------------


def capture_head(tb, tid: int = 0) -> Optional[CLHeadSnapshot]:
    """Snapshot the ROB head entry BEFORE sim_tick() (commit_log.py pattern).

    Uses the ROB's public combinational read port ``rob_read_head`` — the
    very same read Commit performs — so the trap/fault-slot merge and the
    SMT physical-slot mapping are the model's own logic, not ours.
    ``inst_word`` is absent from the ROBHeadInst bundle, so it is read from
    the entry at the same slot (single-thread formula head_ptr % rob_size,
    identical to what commit_log.py uses).
    """
    rob = tb.core.control.rob
    req = ROBReadHeadReq()
    req.tid = tid
    resp = rob.rob_read_head(req)
    if not resp.head_valid:
        return None
    hi = resp.head_inst
    # inst_word: raw encoding word from the entry at the same slot.
    inst_word = 0
    try:
        max_e = rob._state_max_entries[tid]
        hp = rob._state_head_ptr[tid]
        slot = hp % max_e if max_e > 0 else hp % rob._cfg_rob_size
        phys_idx = rob._phys_index(tid, slot)
        inst_word = int(rob._state_rob_entries[phys_idx].inst_word)
    except (AttributeError, IndexError, ZeroDivisionError):
        pass  # diagnostics-only field; record still complete without it

    flat_dest = []
    phys_dest = []
    dest_values: List[Optional[int]] = []
    has_fflags = False
    # Same array + same index the post-tick assembly used to read
    # (pr.index, NOT pr.flat_index) -- only the WHEN changes, not the WHAT.
    prf = tb.core.iew.phys_reg_file
    for d in range(hi.robhi_num_dests):
        fr = hi.robhi_flat_dest_reg[d]
        pr = hi.robhi_phys_dest_reg[d]
        flat_dest.append((fr.reg_class, fr.index))
        phys_dest.append((pr.reg_class, pr.index, pr.flat_index))
        val: Optional[int] = None
        try:
            if fr.reg_class == REG_CLASS_INT:
                val = int(prf.state_int[pr.index]) & U64
            elif fr.reg_class == REG_CLASS_FLOAT:
                val = int(prf.state_float[pr.index]) & U64
        except (AttributeError, IndexError, KeyError, TypeError):
            val = None  # -> read_committed_write_set falls back post-tick
        dest_values.append(val)
        if fr.reg_class == REG_CLASS_FFLAGS:
            has_fflags = True

    # Committed privilege of the instruction sitting at the head (Spike's
    # StepRecord.priv == last_inst_priv, the privilege it EXECUTED in).
    try:
        priv_pre: Optional[int] = int(
            _committed_prv(tb.core.iew.csr_file, tid)
        )
    except (AttributeError, KeyError, IndexError, TypeError):
        priv_pre = None

    snap = CLHeadSnapshot(
        valid=True,
        tid=tid,
        seqnum=int(hi.robhi_seqnum),
        pc=int(hi.robhi_pc) & U64,
        inst_size=int(hi.robhi_inst_size),
        inst_word=inst_word & U64,
        num_dests=int(hi.robhi_num_dests),
        flat_dest=flat_dest,
        phys_dest=phys_dest,
        dest_values=dest_values,
        priv=priv_pre,
        is_store=bool(hi.robhi_is_store),
        is_load=bool(hi.robhi_is_load),
        is_lr=bool(hi.robhi_is_lr),
        is_store_conditional=bool(hi.robhi_is_store_conditional),
        is_atomic=bool(hi.robhi_is_atomic),
        fault_valid=bool(hi.robhi_fault.fault_valid),
        fault_code=int(hi.robhi_fault.fault_code),
        fault_addr=int(hi.robhi_fault.fault_addr) & U64,
        fault_addr2=int(hi.robhi_fault.fault_addr2) & U64,
        fault_inst=int(hi.robhi_fault.fault_inst) & U64,
        trap_updates=(
            {MISCREG_PRV_KEY: hi.robhi_trap_prv, 0x300: hi.robhi_trap_mstatus}
            if hi.robhi_trap_prv is not None
            else None
        ),
        dest_fflags_val=int(hi.robhi_dest_fflags_val) & 0xFF,
        has_fflags_dest=has_fflags,
    )
    return snap


def _snapshot_rob_entry(tb, entry, tid: int) -> CLHeadSnapshot:
    """One raw ``rob._state_rob_entries`` slot -> CLHeadSnapshot.

    Copies exactly the fields ``capture_head`` copies, from the ROBEntry
    object instead of the ``rob_read_head`` bundle.  Per-entry fault and
    trap_updates come from the entry itself (rob_cl.py stores WB's fault
    + trap dict on every entry); the shared per-thread fault-slot merge
    only ever applies to the HEAD, which ``capture_retire_window`` has
    already snapshotted through the public read port.
    """
    prf = tb.core.iew.phys_reg_file
    flat_dest = []
    phys_dest = []
    dest_values: List[Optional[int]] = []
    has_fflags = False
    # Same array + same index capture_head reads (pr.index, NOT
    # pr.flat_index); the PRE-tick WHEN is what keeps the value right.
    for d in range(int(entry.num_dests)):
        fr = entry.flat_dest_reg[d]
        pr = entry.phys_dest_reg[d]
        flat_dest.append((int(fr.reg_class), int(fr.index)))
        phys_dest.append(
            (int(pr.reg_class), int(pr.index), int(pr.flat_index))
        )
        val: Optional[int] = None
        try:
            if fr.reg_class == REG_CLASS_INT:
                val = int(prf.state_int[pr.index]) & U64
            elif fr.reg_class == REG_CLASS_FLOAT:
                val = int(prf.state_float[pr.index]) & U64
        except (AttributeError, IndexError, KeyError, TypeError):
            val = None  # -> read_committed_write_set falls back post-tick
        dest_values.append(val)
        if fr.reg_class == REG_CLASS_FFLAGS:
            has_fflags = True
    try:
        priv_pre: Optional[int] = int(
            _committed_prv(tb.core.iew.csr_file, tid)
        )
    except (AttributeError, KeyError, IndexError, TypeError):
        priv_pre = None
    fault = entry.fault
    return CLHeadSnapshot(
        valid=True,
        tid=tid,
        seqnum=int(entry.seqnum),
        pc=int(entry.pc) & U64,
        inst_size=int(entry.inst_size),
        inst_word=int(entry.inst_word) & U64,
        num_dests=int(entry.num_dests),
        flat_dest=flat_dest,
        phys_dest=phys_dest,
        dest_values=dest_values,
        priv=priv_pre,
        is_store=bool(entry.is_store),
        is_load=bool(entry.is_load),
        is_lr=bool(entry.is_lr),
        is_store_conditional=bool(entry.is_store_conditional),
        is_atomic=bool(entry.is_atomic),
        fault_valid=bool(fault.fault_valid),
        fault_code=int(fault.fault_code),
        fault_addr=int(fault.fault_addr) & U64,
        fault_addr2=int(fault.fault_addr2) & U64,
        fault_inst=int(fault.fault_inst) & U64,
        trap_updates=(
            {
                TRAP_WRITE_KEYS[_i]: entry.trap_updates.values[_i]
                for _i in range(14)
                if entry.trap_updates.present[_i]
            }
            if entry.trap_updates is not None
            else None
        ),
        dest_fflags_val=int(entry.dest_fflags_val) & 0xFF,
        has_fflags_dest=has_fflags,
    )


def capture_retire_window(tb, tid: int = 0) -> Dict[int, CLHeadSnapshot]:
    """Pre-``sim_tick()`` snapshot of EVERY live ROB entry, keyed by
    seqnum (the proven ``tools/diag/commit_log.py`` / ``run_o3_trace.py``
    discipline, task #53).

    Batch commit (plan-set 2026-09-26 Rev 3, commitWidth=8) retires up to
    commitWidth entries in ONE tick; sampling only the ROB head loses every
    younger batch member (the sn=189 lost-commit bug this window fixes).
    The entries that retire this tick are all live in the window BEFORE the
    tick, and retire frees every batch member's phys dests during that same
    tick — so the PRE-tick capture is MANDATORY for EVERY window member,
    not just the head (same rule as capture_head, applied N-wide).

    Slot walk: ``(head_ptr + i) % max_entries`` for ``i < count`` —
    identical to commit_log.py (under the default Dynamic policy
    ``max_entries == _cfg_rob_size``, but ``max_entries`` is what the ROB
    itself modulo-reduces pointers through).  The head entry is captured
    through the public ``rob_read_head`` port (fault-slot merge + SMT
    physical-slot mapping stay the model's own logic); the remaining
    window members are read from the raw entries.

    D13/D14 no-perturbation discipline: pure Python reads of public
    ``_state_*`` committed state + the existing combinational read port;
    no CL source edits, no @update_once, no schedule change.
    """
    rob = tb.core.control.rob
    window: Dict[int, CLHeadSnapshot] = {}
    try:
        count = int(rob._state_count[tid])
        head_ptr = int(rob._state_head_ptr[tid])
        max_entries = int(rob._state_max_entries[tid])
        if max_entries <= 0:
            max_entries = int(rob._cfg_rob_size)
        prf = tb.core.iew.phys_reg_file  # noqa: F841 (documented access)
    except (AttributeError, IndexError, TypeError):
        return window
    if count <= 0:
        return window
    # Head first, via the public read port (merge semantics), so the rest
    # of the window can skip the slot it came from.
    try:
        head_snap = capture_head(tb, tid)
        if head_snap is not None and head_snap.valid:
            window[head_snap.seqnum] = head_snap
    except Exception:
        pass  # window members below still cover the head slot
    for i in range(count):
        slot = (head_ptr + i) % max_entries
        try:
            phys_idx = rob._phys_index(tid, slot)
            entry = rob._state_rob_entries[phys_idx]
        except (AttributeError, IndexError, TypeError):
            continue
        if entry is None or int(entry.seqnum) in window:
            continue
        window[int(entry.seqnum)] = _snapshot_rob_entry(tb, entry, tid)
    return window


# ---------------------------------------------------------------------------
# Write-set assembly (post-tick) — module-level form named per the task
# ---------------------------------------------------------------------------


def read_committed_write_set(
    tb,
    head_entry: CLHeadSnapshot,
    include_excluded_csrs: bool = False,
    observed_writes: Optional[Any] = None,
    value_source: Optional[Any] = None,
) -> CLCommitRecord:
    """Build the CLCommitRecord for the instruction snapshotted in
    ``head_entry`` that retired during the tick since the capture.

    Called AFTER ``sim_tick()`` once the caller has observed the commit
    detector advance (see ``last_committed_seqnum``) -- that advance is the
    ONLY thing read after the tick: it gates the record on the commit having
    actually happened.  The dest VALUES and the priv come out of
    ``head_entry`` (read pre-tick by ``capture_head``), because retire frees
    this instruction's phys dests during the same tick and applies the
    trap/return priv update, so a post-tick read of ``prf.state_*`` /
    ``csr._state_csr[PRV]`` can return the wrong value (see module
    docstring).  A snapshot with no captured value (an older capture_head,
    or a read that failed) falls back to the post-tick PRF read.  CSR *write
    events* are contributed by the
    ``CosimClReadout`` window when one is installed for ``tb`` (module-level
    fallback: entry-derived fflags write + snapshot trap dict only).

    C2 (cluster ruling 2026-11-20) — WRITE-EVENT GATING: when
    ``observed_writes`` is given (a set of ``(owner_seqnum, phys_flat)``
    pairs from the rf_write/fflags_write spies), a dest is emitted ONLY if
    its phys slot carries an observed write event owned by this record's
    seqnum; the PRE-tick PRF read remains the VALUE SOURCE for those dests.
    Phantom dests (a faulting instruction's allocation residual — the slot
    was never written) emit nothing, exactly like Spike's empty trap write
    set; a genuine premature publish is an observed event and still emits,
    tripping D8's ``trap.dest-writes``.  ``observed_writes=None`` (module
    legacy path) emits every declared dest unconditionally.
    """
    # Compiled-DUT seam (compiled-cosim landing): when a
    # value_source is supplied, dest values come from it - a
    # callable (cls, pidx, pflat) -> Optional[int] fed by the
    # auxiliary-observer event stream - and the TB is never
    # touched (tb may be a facade with no core at all). The
    # Python path never passes one and is unchanged.
    prf = tb.core.iew.phys_reg_file if value_source is None else None
    csr = tb.core.iew.csr_file if value_source is None else None
    tid = head_entry.tid
    vals = head_entry.dest_values or []

    reg_writes: List[CLRegWrite] = []
    other_dests: List[Tuple[int, int]] = []
    fflags_flat: Optional[int] = None

    def _observed(pflat: int) -> bool:
        if observed_writes is None:
            return True  # unconditioned legacy emission
        return (head_entry.seqnum, pflat) in observed_writes

    for d in range(head_entry.num_dests):
        cls, arch = head_entry.flat_dest[d]
        pcls, pidx, pflat = head_entry.phys_dest[d]
        if cls == REG_CLASS_FFLAGS:
            fflags_flat = pflat  # D10: reported via .fflags + csr_writes
            continue
        val = vals[d] if d < len(vals) else None
        if val is not None:
            pass  # PRE-tick captured value -- the normal path
        elif value_source is not None and cls in (
            REG_CLASS_INT,
            REG_CLASS_FLOAT,
        ):
            # Compiled DUT: the value is the observed write
            # event's payload for this phys slot. No event
            # means the dest is a phantom (allocated but
            # never written - e.g. the rd slot of a trapping
            # CSR instruction): the C2 gate below drops it,
            # exactly as the Python path drops the same dest
            # after reading its stale PRF value, so a
            # placeholder is correct here. (In the compiled
            # readout the observed set and the value source
            # are built from the same event list, so an
            # observed dest always has a value.)
            val = value_source(cls, pidx, pflat)
            if val is None:
                val = 0
        elif cls == REG_CLASS_INT:
            val = int(prf.state_int[pidx]) & U64  # int base==0: idx==flat
        elif cls == REG_CLASS_FLOAT:
            val = int(prf.state_float[pidx]) & U64
        else:
            other_dests.append((cls, arch))
            continue
        # C2: only OBSERVED writes are architectural dest writes.  The
        # PRF value above stays the value source for the emitted ones.
        if not _observed(pflat):
            continue
        reg_writes.append(
            CLRegWrite(
                reg_class=cls, arch_num=arch, phys_flat=pflat, value=val
            )
        )

    # C2: the fflags dest is gated by its own observed fflags_write event
    # (same rule as reg_writes — its write port is WriteBack.fflags_write).
    emit_fflags = bool(head_entry.has_fflags_dest) and (
        fflags_flat is not None and _observed(fflags_flat)
        if observed_writes is not None
        else True
    )

    # D19 SC verdict: read it off the rd write (RISC-V: rd = !success).
    sc_success: Optional[bool] = None
    if head_entry.is_store_conditional:
        for w in reg_writes:
            if w.reg_class == REG_CLASS_INT:
                sc_success = w.value == 0
                break

    # CSR writes — entry-derived (D10 fflags) first; window events added by
    # CosimClReadout.read_committed_write_set when spies are installed.
    csr_writes: List[CLCsrWrite] = []
    trap_redirect_pc: Optional[int] = None
    if emit_fflags:
        csr_writes.append(
            CLCsrWrite(
                csr_num=CSR_FCSR,
                value=head_entry.dest_fflags_val,
                raw_value=head_entry.dest_fflags_val,
                source="entry_fflags",
            )
        )
    if head_entry.trap_updates:
        for k, v in head_entry.trap_updates.items():
            if not isinstance(k, int):
                if k == "_redirect":
                    trap_redirect_pc = int(v) & U64
                continue
            csr_writes.append(
                CLCsrWrite(
                    csr_num=k,
                    value=int(v) & U64,
                    raw_value=int(v) & U64,
                    source="trap_write",
                )
            )
    if not include_excluded_csrs:
        csr_writes = [
            w for w in csr_writes if w.csr_num not in EXCLUDED_CSR_NUMS
        ]

    # PRE-tick priv: the privilege the retiring instruction executed in.
    if head_entry.priv is None and csr is None:
        raise CosimReadoutInvariant(
            "snapshot priv is None and no TB CSR file is "
            "available (value_source path)"
        )
    priv = (
        head_entry.priv
        if head_entry.priv is not None
        else int(_committed_prv(csr, tid))
    )

    # D8 semantics on this model: fault_valid AND fault_code>0 is an
    # exception/fault TAKEN at retire; fault_valid AND fault_code==0 is a
    # RETURN-from-trap (mret/sret/mnret — a normal commit whose CSR
    # effects ride trap_updates; fault_addr doubles as the return target).
    trapped = head_entry.fault_valid and head_entry.fault_code != 0
    return_target = (
        head_entry.fault_addr
        if (head_entry.fault_valid and head_entry.fault_code == 0)
        else None
    )

    encoding = mask_encoding(head_entry.inst_word, head_entry.inst_size)
    insn_len = head_entry.inst_size
    if (
        trapped
        and head_entry.fault_code in FETCH_FAULT_CODES
        and not head_entry.inst_word
    ):
        # P7/M2 fetch-fault placeholder: a fetch-side trap composite has NO
        # encoding (the entry is the fetch-fault placeholder — no machInst),
        # so the old ``inst_size=2 enc=0x0`` normalization becomes the
        # no-encoding marker ``len=0`` (enc stays 0), matching the fork's
        # fetch-trap StepRecord (M1: pc=trap_epc, insn=0, len=0).
        encoding = 0
        insn_len = 0

    return CLCommitRecord(
        pc=head_entry.pc,
        encoding=encoding,
        inst_word=head_entry.inst_word,
        insn_len=insn_len,
        seqnum=head_entry.seqnum,
        tid=tid,
        priv=priv,
        reg_writes=reg_writes,
        other_dests=other_dests,
        fflags=(head_entry.dest_fflags_val if emit_fflags else None),
        csr_writes=csr_writes,
        is_store=head_entry.is_store,
        is_load=head_entry.is_load,
        is_lr=head_entry.is_lr,
        is_sc=head_entry.is_store_conditional,
        is_atomic=head_entry.is_atomic,
        sc_success=sc_success,
        trapped=trapped,
        # P25: the record's ``cause`` is the ARCHITECTURAL mcause (F1
        # class-table cause numbers) — the internal FaultInfo sentinels are
        # mapped here at record construction; FaultInfo itself is untouched.
        cause=arch_trap_cause(head_entry.fault_code),
        tval=head_entry.fault_addr,
        tval2=head_entry.fault_addr2,
        tinst=head_entry.fault_inst,
        trap_updates=head_entry.trap_updates,
        trap_redirect_pc=trap_redirect_pc,
        return_target=return_target,
    )


def last_committed_seqnum(tb, tid: int = 0) -> int:
    """Retire detector (plan-set §1.4): the committed per-thread value.

    Read AFTER sim_tick() and compare with the value captured BEFORE the
    tick: a change means at least one entry retired.  Since plan-set
    2026-09-26 Rev 3 (HD-1..HD-8) the NORMAL retire path is an N-wide
    batch (up to commitWidth=8 instructions in ONE tick): the advance
    moves to the batch TAIL seqnum, so the caller must emit every
    pre-tick snapshot with prev < seqnum <= new (see
    ``capture_retire_window`` / ``tools/diag/commit_log.py``).  The old
    "commit is 1 instruction/cycle" claim was stale.  A squashed-only
    drain (the full-width squashed path) still does NOT advance this.
    """
    return int(tb.core.control.commit._state_last_committed_seqnum[tid])


def read_committed_csrs(tb, tid: int = 0) -> Dict[int, int]:
    """Copy of the CSRFile's committed CSR dict {csr_num: value}.

    Keys include the non-architectural MISCREG_PRV_KEY (0x80000001) for
    privilege.  Trap writes become visible in this dict one clock edge
    after the retire tick (registered pending slot).

    RAW-STORAGE COMPARE CONTRACT (P1 dependency note, 2026-11-17):
    ``read_committed_csrs`` compares RAW ``_state_csr`` storage (M11) for
    every NON-FP CSR, so each such CSR the harness compares must be
    STORAGE-RESIDENT in the CSR file — e.g. the mstatus WARL legalization
    (SD/VS/MPP) must be applied at WRITE time into the mstatus field,
    not only in the read-side ``_derive_status_view``, or the compare sees
    the unlegalized word.  (Dict elimination F1: the storage is the
    CSRState record; ``csr_state_to_dict`` projects it to exactly the
    {csr_num: value} dict the dict form held — present keys only.)

    FP-CSRVIEWS (P12, post-ADR-0050): fflags(0x001)/frm(0x002)/fcsr(0x003)
    are three views of ONE logical FP status register
    (fcsr = frm[7:5]|fflags[4:0], RISC-V unpriv §11.5) and are NOT raw
    storage keys — the dict's key 0x002 is the legacy ``MISCREG_STATUS``
    reset seed, NOT frm (and the D9-1 arch copy at key 0x003 is retired by
    ADR 0050).  Their values therefore come from the ADR-0050 MAPPED READ
    (``csr_file.read(tid, num)``), which overwrites those three keys here;
    the raw dict is never consulted for the FP views.
    """
    d = csr_state_to_dict(tb.core.iew.csr_file._state_csr[tid])
    # P12 (M11 mapped-read routing): the FP views 0x001/0x002/0x003 come
    # from the ADR-0050 mapped read — NEVER the raw _state_csr storage (whose
    # key 0x002 is the legacy MISCREG_STATUS seed).
    _rd = tb.core.iew.csr_file.read.method
    d[0x001] = int(_rd(tid, 0x001)) & 0x1F
    d[0x002] = int(_rd(tid, 0x002)) & 0x07
    d[0x003] = int(_rd(tid, 0x003)) & 0xFF
    return d


def read_sc_reservation(tb, tid: int = 0) -> Tuple[bool, int]:
    """D19: (reservation_valid, reservation_addr) from the SQStoreCL.

    The TB owns the exclusive-monitor model; the driver back-annotates the
    verdict into Spike.  Today: single-core, always-pass.
    """
    sq = tb.core.iew.lsq.sq_store
    return (
        bool(sq.state_reservation_valid[tid]),
        int(sq.state_reservation_addr[tid]),
    )


# ---------------------------------------------------------------------------
# CSR-write spy record (raw, cycle-stamped) — exposed via .csr_events
# ---------------------------------------------------------------------------


@dataclass
class CLCsrEvent:
    seq: int
    cycle: int
    source: str  # "wb_write" | "trap_write" | "fp_dirty"
    tid: int
    csr_num: Optional[int]  # None for trap_write (multi-CSR dict payload)
    value: int
    resolved_num: Optional[int]  # post-fold/WARL (from the pending slot)
    resolved_value: Optional[int]
    updates: Optional[Dict[Any, Any]]  # trap_write payload dict
    # C4: owning instruction's seqnum, read AT FIRE TIME (trap_write -> the
    # ROB head at trap-take; wb_csr_write -> the WB'd bundle; fp_dirty ->
    # the retiring FP instruction).  The drain delivers ONLY to the record
    # with rec.seqnum == owner_seqnum; None = untaggable (end-of-run hard
    # failure unless delivered).
    owner_seqnum: Optional[int] = None
    # seqnum of the record that consumed the event (None = undelivered).
    delivered_to: Optional[int] = None


@dataclass
class CLRegWriteEvent:
    """One OBSERVED WriteBack register-file write (C2 cluster ruling).

    Fired value-carrying from the ``rf_write`` / ``fflags_write`` Caller
    ports (same dynamic-method spy pattern as ``wb_csr_write``).  The owner
    seqnum is read at fire time from the completion bundle WriteBack is
    processing; ``read_committed_write_set`` emits a record dest ONLY when
    an event with ``(owner_seqnum, phys_flat)`` matching the dest exists.
    """

    seq: int
    cycle: int
    kind: str  # "rf_write" | "fflags_write"
    phys_flat: int  # physical reg flat_index (the port's phys_reg arg)
    value: int  # the value written (event payload; PRF read stays the source)
    owner_seqnum: Optional[int]


class CosimReadoutInvariant(RuntimeError):
    """Per-record ownership-invariant violation (C4): a CSR-spy event was
    delivered to a record that does not own it, delivered twice, or lost.
    A hard failure — never a silent attribution."""


# ---------------------------------------------------------------------------
# The readout object: spies + ordered streams
# ---------------------------------------------------------------------------


class CosimClReadout:
    """Bundles the per-instruction readout with the ordered store stream
    and the CSR-write event stream.

    MUST be constructed AFTER ``tb.wire_handlers()`` (it re-wraps the port
    methods wire_handlers installed) and BEFORE the sim loop.  ``detach()``
    restores the original methods (idempotent).
    """

    def __init__(self, tb, tid: int = 0, max_threads: int = 1):
        self.tb = tb
        self.tid = tid
        self.max_threads = max_threads
        self.store_stream: List[CLStoreEvent] = []
        self.csr_events: List[CLCsrEvent] = []
        self.rf_events: List[CLRegWriteEvent] = []
        self._store_seq = 0
        self._csr_seq = 0
        self._rf_seq = 0
        # C4: ownership-tagged CSR-event pool.  An event is indexed by its
        # owner seqnum at fire time and waits there until the record with
        # rec.seqnum == tag assembles (never attaches to a neighbour).
        self._csr_by_tag: Dict[int, List[CLCsrEvent]] = {}
        self._restore = []  # (obj, attr, original) tuples
        self._install_spies()

    # -- spy plumbing --------------------------------------------------
    def _wrap_method(self, obj, fn):
        """Replace obj.method (dynamic call-time attribute — same
        mechanism as the TB's own wire_handlers) with ``fn``; remember the
        original for detach()."""
        orig = obj.method
        obj.method = fn
        self._restore.append((obj, orig))

    def _install_spies(self):
        tb = self.tb

        # ---- store writeback stream (D15) ----------------------------
        # After wire_handlers(), port.method is the TB's plain handler
        # function (wire_handlers replaces the attribute itself); wrapping
        # it one more time and delegating keeps the TB semantics intact.
        store_port = tb.core.lsq_dcache_store_pa_req
        orig_store = store_port.method

        def store_spy(req):
            self._record_store(req)
            return orig_store(req)

        self._wrap_method(store_port, store_spy)

        # ---- CSR write spies (D9/D10) --------------------------------
        csr_file = tb.core.iew.csr_file
        commit = tb.core.control.commit
        wb = tb.core.iew.write_back

        orig_wb = wb.wb_csr_write.method

        def wb_spy(tid=0, csr_num=0, value=0):
            r = orig_wb(tid, csr_num, value)
            # C4: tag with the WB'd instruction's seqnum at fire time.
            self._record_csr(
                "wb_write",
                tid,
                csr_num,
                value,
                pending=csr_file._pending_write,
                owner=self._wb_owner_seqnum(
                    wb, csr_write=(int(csr_num), int(value) & U64)
                ),
            )
            return r

        self._wrap_method(wb.wb_csr_write, wb_spy)

        orig_trap = commit.trap_write.method

        def trap_spy(tid=0, updates=None):
            r = orig_trap(tid, updates)
            # C4: tag with the ROB head's seqnum at the trap-take (the
            # head-time generator's own head read).
            self._record_trap(
                "trap_write",
                tid,
                updates,
                pending=csr_file._pending_trap_write,
                owner=self._head_owner_seqnum(tid),
            )
            return r

        self._wrap_method(commit.trap_write, trap_spy)

        # ---- FS-Dirty side-port spy (F3, plan-set 2026-11-18 P4) -------
        # commit.fp_dirty(tid) fires in the SAME tick an FP-state-writing
        # instruction retires (Commit batch walk), so the event lands in
        # that instruction's own retire-record window.  The CSRFile pending
        # slot carries the resolved (tid, 0x300, value) tuple computed at
        # request time — _record_csr maps it to the resolved num/value the
        # same way the wb_write spy reads _pending_write's 3-tuple.  C4:
        # tagged with the retiring FP-state-writing instruction's seqnum.
        orig_fpdirty = commit.fp_dirty.method

        def fp_dirty_spy(tid=0):
            r = orig_fpdirty(tid)
            _slot = csr_file._pending_fp_dirty[tid]
            _val = _slot[2] if isinstance(_slot, tuple) else 0
            self._record_csr(
                "fp_dirty",
                tid,
                0x300,
                _val,
                pending=_slot,
                owner=self._fp_dirty_owner_seqnum(tid),
            )
            return r

        self._wrap_method(commit.fp_dirty, fp_dirty_spy)

        # ---- WriteBack rf_write / fflags_write spies (C2, cluster ------
        # ruling 2026-11-20): OBSERVED value-carrying write events, tagged
        # with the owning instruction's seqnum at fire time (same dynamic
        # method-spy pattern as wb_csr_write above).
        def _wrap_write_port(port, kind):
            orig = port.method

            def wspy(phys_reg=0, data=0, _orig=orig):
                flat = int(phys_reg)
                val = int(data) & U64
                self._record_rf(
                    kind,
                    flat,
                    val,
                    owner=self._wb_owner_seqnum(
                        wb, phys_reg=flat, value=val
                    ),
                )
                return _orig(phys_reg, data)

            self._wrap_method(port, wspy)

        for _cls in range(len(wb.rf_write)):
            for _w in range(len(wb.rf_write[_cls])):
                _wrap_write_port(wb.rf_write[_cls][_w], "rf_write")
        for _w in range(len(wb.fflags_write)):
            _wrap_write_port(wb.fflags_write[_w], "fflags_write")

    def detach(self):
        for obj, orig in reversed(self._restore):
            obj.method = orig
        self._restore = []

    # -- recorders -----------------------------------------------------
    def _cyc(self) -> int:
        return int(getattr(self.tb, "_dbg_cycle", -1))

    def _record_store(self, req):
        pa = int(req.phys_addr)
        pnorm = norm_pa(pa)
        cbo = int(req.cbo_type)
        size = int(req.size)
        data = int(req.data) & U64
        tb = self.tb
        if pnorm == (int(tb._cfg_exit_addr) & PA32):
            kind = "exit"
        elif cbo == 4:
            # CBO.ZERO: the TB ignores req.data and mem_writes 0 across the
            # full block at the BLOCK-ALIGNED address (up_dcache_process:
            # block_addr = pa & ~(size-1); s.mem_write(block_addr, size, 0)).
            # Present the event with those exact semantics so it cannot
            # masquerade as a normal data store at an unaligned address
            # (plan-set §1.5).  INVAL/CLEAN/FLUSH fall to cbo_hint below.
            kind = "cbo_zero"
            pnorm = pnorm & ~(size - 1)
            pa = pa & ~(size - 1)
            data = 0
        elif cbo in (1, 2, 3):
            # cache-hint no-ops: the TB acks but writes no memory.  Kept in
            # the raw stream (so nothing is silently lost) but excluded from
            # data_store_events().
            kind = "cbo_hint"
        else:
            kind = "store"
        self.store_stream.append(
            CLStoreEvent(
                seq=self._store_seq,
                cycle=self._cyc(),
                kind=kind,
                phys_addr=pa,
                pa_norm=pnorm,
                size=size,
                data=data,
                cbo_type=cbo,
                idx=int(req.idx),
                is_frag1=bool(req.is_frag1),
            )
        )
        self._store_seq += 1

    def _record_rf(self, kind, phys_flat, value, owner):
        self.rf_events.append(
            CLRegWriteEvent(
                seq=self._rf_seq,
                cycle=self._cyc(),
                kind=kind,
                phys_flat=phys_flat,
                value=value,
                owner_seqnum=owner,
            )
        )
        self._rf_seq += 1

    # -- fire-time owner attribution (C4, cluster ruling 2026-11-20) -----
    def _wb_owner_seqnum(self, wb, phys_reg=None, value=None, csr_write=None):
        """Seqnum of the completion bundle WriteBack is processing NOW.

        ``up_process`` iterates ``state_completion_buf`` in slot order and
        flags each slot's ``pending_completion_processed`` at the END of its
        iteration, so at any rf_write/fflags_write/wb_csr_write fire the
        firing bundle is among the still-unflagged valid slots — pinned
        exactly by matching the fired (phys_reg, value) or (csr_num, value)
        against the candidates (a live phys slot is owned by exactly one
        instruction; CSR ops serialize).  Falls back to the first unflagged
        slot (the iteration's current bundle).
        """
        try:
            buf = wb.state_completion_buf
            proc = wb.state_completion_processed
            pend = wb.pending_completion_processed
        except AttributeError:
            return None
        first = None
        for i, b in enumerate(buf):
            if b is None or not getattr(b, "valid", False):
                continue
            if proc[i] or pend[i]:
                continue
            if first is None:
                first = b
            if phys_reg is not None:
                for d in range(int(b.dest_count)):
                    if int(b.wbinfo.dest_phys_reg[d]) != phys_reg:
                        continue
                    if value is None or (int(b.result_data[d].data) & U64) == (
                        value & U64
                    ):
                        return int(b.seqnum)
            if csr_write is not None:
                num, val = csr_write
                if (
                    b.wbinfo.csr_write_valid
                    and int(b.wbinfo.csr_num) == num
                    and (int(b.wbinfo.new_csr_val) & U64) == (val & U64)
                ):
                    return int(b.seqnum)
        return int(first.seqnum) if first is not None else None

    def _head_owner_seqnum(self, tid):
        """ROB head's seqnum at the trap-take — the head-time generator's
        own head read (``rob_read_head``), i.e. the seqnum of the trapping
        /interrupted instruction whose record must carry the trap dict."""
        try:
            rob = self.tb.core.control.rob
            req = ROBReadHeadReq()
            req.tid = tid
            resp = rob.rob_read_head(req)
            if resp.head_valid:
                return int(resp.head_inst.robhi_seqnum)
        except Exception:
            pass  # untaggable -> end-of-run undelivered-event hard failure
        return None

    def _fp_dirty_owner_seqnum(self, tid):
        """The retiring FP-state-writing instruction's seqnum (C4).

        ``commit.fp_dirty(tid)`` fires ONCE per retire batch, at batch end
        (after ``_next_last_committed_seqnum`` carries the batch tail), for
        any batch member with an fpWen‖fflagsWen dest.  The merged event is
        owned by the YOUNGEST such member of the retiring run
        [head .. batch tail]; the batch tail itself is the deliverable
        fallback (it always retires in this tick).
        """
        commit = self.tb.core.control.commit
        tail = None
        try:
            tail = int(commit._next_last_committed_seqnum[tid])
        except Exception:
            tail = None
        window = capture_retire_window(self.tb, tid)
        if not window:
            return tail
        cands = [
            sn
            for sn, e in window.items()
            if (tail is None or sn <= tail)
            and any(
                cls in (REG_CLASS_FLOAT, REG_CLASS_FFLAGS)
                for cls, _ in e.flat_dest
            )
        ]
        if cands:
            return max(cands)
        return tail if tail is not None else min(window)

    def _index_csr_event(self, ev, owner):
        self.csr_events.append(ev)
        if owner is not None:
            self._csr_by_tag.setdefault(int(owner), []).append(ev)
        self._csr_seq += 1

    def _record_csr(self, source, tid, csr_num, value, pending, owner=None):
        rnum, rval = csr_num, value
        if (
            isinstance(pending, tuple)
            and len(pending) == 3
            and pending[0] == tid
        ):
            rnum, rval = pending[1], pending[2]
        self._index_csr_event(
            CLCsrEvent(
                seq=self._csr_seq,
                cycle=self._cyc(),
                source=source,
                tid=tid,
                csr_num=int(csr_num),
                value=int(value) & U64,
                resolved_num=int(rnum),
                resolved_value=int(rval) & U64,
                updates=None,
                owner_seqnum=owner,
            ),
            owner,
        )

    def _record_trap(self, source, tid, updates, pending, owner=None):
        # Dict elimination (Route B): the trap carrier is a
        # TrapUpdateSet record, not a dict; project it to the
        # readout's own event dict shape via TRAP_WRITE_KEYS
        # (the same projection _snapshot_rob_entry uses).
        def _proj(rec):
            if rec is None:
                return None
            return {
                TRAP_WRITE_KEYS[_i]: rec.values[_i]
                for _i in range(14)
                if rec.present[_i]
            }

        clean = None
        if isinstance(pending, TrapWriteSlot):
            # The buffered slot is the legalized (cleaned) form;
            # it carries the same values/present shape.
            clean = pending
        if clean is None:
            clean = updates
        clean = _proj(clean)
        self._index_csr_event(
            CLCsrEvent(
                seq=self._csr_seq,
                cycle=self._cyc(),
                source=source,
                tid=tid,
                csr_num=None,
                value=0,
                resolved_num=None,
                resolved_value=None,
                updates=(
                    dict(clean)
                    if clean
                    else _proj(updates)
                ),
                owner_seqnum=owner,
            ),
            owner,
        )

    # -- capture / assemble -------------------------------------------
    def capture_head(self, tid: Optional[int] = None):
        return capture_head(self.tb, self.tid if tid is None else tid)

    def capture_retire_window(self, tid: Optional[int] = None):
        return capture_retire_window(
            self.tb, self.tid if tid is None else tid
        )

    def last_committed_seqnum(self, tid: Optional[int] = None) -> int:
        return last_committed_seqnum(self.tb, self.tid if tid is None else tid)

    def read_committed_write_set(
        self,
        head_entry: CLHeadSnapshot,
        include_excluded_csrs: bool = False,
        value_source: Optional[Any] = None,
    ) -> CLCommitRecord:
        """Module-level readout + the ownership-tagged CSR-event drain (C4).

        The record receives ONLY CSR-spy events whose fire-time owner tag
        equals ``head_entry.seqnum`` (events wait in the pool for their
        owner — they never attach to a neighbour, however the retire windows
        skew).  Every delivered event is verified against the record's
        identity (per-record ownership invariant, promoted from the old
        ``multi_retire_spy_ticks`` diagnostic): a mismatch, double delivery
        or loss raises ``CosimReadoutInvariant`` — a hard failure.  ADR
        0050: the cmt_write event source (and its duplicate suppression) is
        retired with the D9-1 architectural-copy commit write.
        """
        # C2: write-event-gated dest emission — reg_writes are emitted only
        # for dests whose phys slot carried an observed rf_write/fflags
        # event owned by this record's seqnum (the pre-tick PRF read stays
        # the value source for those dests only).
        observed = {
            (e.owner_seqnum, e.phys_flat)
            for e in self.rf_events
            if e.owner_seqnum is not None
        }
        rec = read_committed_write_set(
            self.tb, head_entry, include_excluded_csrs=True,
            observed_writes=observed,
            value_source=value_source,
        )
        seen = {(w.csr_num, w.value) for w in rec.csr_writes}
        delivered = self._csr_by_tag.pop(head_entry.seqnum, [])
        # P26 interrupt-take re-shape: an interrupt taken at a step
        # boundary has NO instruction attempt (Spike emits the standalone
        # no-encoding-marker trap record and the interrupted instruction
        # gets no record), but the model retires the interrupted head and
        # its trap_write composite is delivered here to that head's record.
        int_trap = None
        for e in delivered:
            # Per-record ownership invariant (C4): strict tag delivery.
            if e.owner_seqnum != head_entry.seqnum or e.tid != head_entry.tid:
                raise CosimReadoutInvariant(
                    f"csr-event theft: event seq={e.seq} source={e.source} "
                    f"tag={e.owner_seqnum} tid={e.tid} delivered to record "
                    f"sn={head_entry.seqnum} tid={head_entry.tid}"
                )
            if e.delivered_to is not None:
                raise CosimReadoutInvariant(
                    f"csr-event double delivery: event seq={e.seq} "
                    f"source={e.source} already delivered to "
                    f"sn={e.delivered_to}, re-delivered to "
                    f"sn={head_entry.seqnum}"
                )
            e.delivered_to = head_entry.seqnum
            if e.updates:
                # P26 detection: an UNFAULTED head entry (fault_valid=False)
                # receiving an interrupt-class trap_write composite (bit-63
                # cause — the interrupt FaultInfo FAULT_TYPE_INTERRUPT|code)
                # is the interrupt-take slot, not the interrupted
                # instruction's own trap.  Faulted heads keep their record
                # identity (P20: sync/execute-side faults carry the trapped
                # instruction's identity; the P7/M2 fetch-fault placeholder
                # and fault_code==0 return records are likewise fault_valid
                # and never re-shaped here).
                if int_trap is None and not head_entry.fault_valid:
                    int_trap = _interrupt_trap_fields(e.updates)
                for k, v in e.updates.items():
                    if not isinstance(k, int):
                        if k == "_redirect":
                            rec.trap_redirect_pc = int(v) & U64
                        continue
                    cv = int(v) & U64
                    if (k, cv) in seen:
                        continue
                    seen.add((k, cv))
                    rec.csr_writes.append(
                        CLCsrWrite(
                            csr_num=k,
                            value=cv,
                            raw_value=cv,
                            source="trap_write",
                        )
                    )
            else:
                num = (
                    e.resolved_num if e.resolved_num is not None else e.csr_num
                )
                val = (
                    e.resolved_value
                    if e.resolved_value is not None
                    else e.value
                )
                if (num, val) in seen:
                    e.delivered_to = head_entry.seqnum
                    continue
                seen.add((num, val))
                rec.csr_writes.append(
                    CLCsrWrite(
                        csr_num=num,
                        value=val,
                        raw_value=e.value,
                        source=e.source,
                    )
                )
        if int_trap is not None:
            # P26 RE-SHAPE (one record in -> one record out, D12
            # one-step-one-record): the record becomes the standalone
            # no-encoding-marker trap record the fork emits for an
            # interrupt with no instruction attempt (M1: pc=trap_epc,
            # insn=0, len=0) — identity normalized to the P7/M2 marker
            # (encoding=0, insn_len=0), trapped=True, cause/tval/tval2/
            # tinst from the interrupt FaultInfo (tval=0), trap-CSR writes
            # unchanged (already merged above).
            rec.cause, rec.tval, rec.tval2, rec.tinst = int_trap
            rec.trapped = True
            rec.encoding = 0
            rec.insn_len = 0
        if not include_excluded_csrs:
            rec.csr_writes = [
                w for w in rec.csr_writes if w.csr_num not in EXCLUDED_CSR_NUMS
            ]
        return rec

    def undelivered_csr_events(self) -> List[CLCsrEvent]:
        """End-of-run loss check (C4): every CSR-spy event must have been
        delivered to its owner's record.  Anything left is a HARD failure
        (no silent loss) — the driver turns the list into one."""
        return [e for e in self.csr_events if e.delivered_to is None]

    # -- store-stream helpers (pairing stays in Task B) -----------------
    def data_store_events(self) -> List[CLStoreEvent]:
        """The events that actually hit memory: stores + cbo.zero."""
        return [
            e for e in self.store_stream if e.kind in ("store", "cbo_zero")
        ]

    def take_store_events(self) -> List[CLStoreEvent]:
        """Drain the stream (driver calls once per compare)."""
        out = self.store_stream
        self.store_stream = []
        return out

    # -- convenience readers -------------------------------------------
    def read_committed_csrs(self, tid: Optional[int] = None):
        return read_committed_csrs(self.tb, self.tid if tid is None else tid)

    def read_sc_reservation(self, tid: Optional[int] = None):
        return read_sc_reservation(self.tb, self.tid if tid is None else tid)
