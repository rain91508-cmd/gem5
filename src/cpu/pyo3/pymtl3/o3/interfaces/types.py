import os
import sys
from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Any,
    Dict,
    List,
    Optional,
)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from ..params import O3Params as P


def _u64(val: int) -> int:
    return int(val) & ((1 << 64) - 1)


def _uLine(val: int) -> int:
    """One full cache line of data.

    `icache_resp_data` is NOT a 64-bit field: it is `CacheBlkSize` bytes of line
    (512 bits at 64 B), which the fetch unit reads instructions out of by byte
    offset. Masking it with `_u64` truncated every response to its first 8 bytes
    on the to_dict/from_dict path -- invisible to the model, because functional
    readers use the attribute, and fatal to any artifact that round-trips it.
    """
    return int(val) & ((1 << (P.CacheBlkSize * 8)) - 1)


class DeclaredInt:
    """Route M declared-width marker (ruling 2026-12-12).

    ``Int[N]`` in a field annotation states the field's bit
    width for the Codon translator. At Python runtime the
    annotation evaluates to this marker and is inert - the
    Python model's ints are unbounded and its serializers
    mask via ``_uLine`` exactly as before. The translator's
    declared-width fold reads the width back out of the
    annotation, evaluating the width expression in the
    defining module's namespace, and types the field
    ``Int[N]`` in the mirror. Plain ``int`` keeps meaning
    64-bit to the translator; only a field annotated with
    this marker is wider than one word, and only an
    annotated field crosses the host ABI in limbs.
    """

    __slots__ = ("n",)

    def __init__(self, n):
        self.n = n


class Int:
    """Subscriptable declared-width annotation: ``Int[N]``."""

    def __class_getitem__(cls, n):
        return DeclaredInt(n)


class DeclaredInt:
    """Route M declared-width marker (ruling 2026-12-12).

    ``Int[N]`` in a field annotation states the field's bit
    width for the Codon translator. At Python runtime the
    annotation evaluates to this marker and is inert - the
    Python model's ints are unbounded and its serializers
    mask via ``_uLine`` exactly as before. The translator's
    declared-width fold reads the width back out of the
    annotation, evaluating the width expression in the
    defining module's namespace, and types the field
    ``Int[N]`` in the mirror. Plain ``int`` keeps meaning
    64-bit to the translator; only a field annotated with
    this marker is wider than one word, and only an
    annotated field crosses the host ABI in limbs.
    """

    __slots__ = ("n",)

    def __init__(self, n):
        self.n = n


class Int:
    """Subscriptable declared-width annotation: ``Int[N]``."""

    def __class_getitem__(cls, n):
        return DeclaredInt(n)


class DeclaredInt:
    """Route M declared-width marker (ruling 2026-12-12).

    ``Int[N]`` in a field annotation states the field's bit
    width for the Codon translator. At Python runtime the
    annotation evaluates to this marker and is inert - the
    Python model's ints are unbounded and its serializers
    mask via ``_uLine`` exactly as before. The translator's
    declared-width fold reads the width back out of the
    annotation, evaluating the width expression in the
    defining module's namespace, and types the field
    ``Int[N]`` in the mirror. Plain ``int`` keeps meaning
    64-bit to the translator; only a field annotated with
    this marker is wider than one word, and only an
    annotated field crosses the host ABI in limbs.
    """

    __slots__ = ("n",)

    def __init__(self, n):
        self.n = n


class Int:
    """Subscriptable declared-width annotation: ``Int[N]``."""

    def __class_getitem__(cls, n):
        return DeclaredInt(n)


def _u48(val: int) -> int:
    return int(val) & ((1 << 48) - 1)


def _u32(val: int) -> int:
    return int(val) & ((1 << 32) - 1)


def _u16(val: int) -> int:
    return int(val) & ((1 << 16) - 1)


def _u8(val: int) -> int:
    return int(val) & 0xFF


def _u1(val: int) -> int:
    return int(val) & 0x1


REG_CLASS_INT = 0
REG_CLASS_FLOAT = 1
REG_CLASS_VEC = 2
REG_CLASS_VEC_ELEM = 3
REG_CLASS_VEC_PRED = 4
REG_CLASS_MAT = 5
REG_CLASS_CC = 6
# D9 (2026-08-10): REG_CLASS_FFLAGS — the renamable 8-bit fcsr composite
# (frm[7:5] | fflags[4:0]). Full OOO register treatment (rename-map,
# free-list, scoreboard, checkpoint); the physical SRAM lives in CSRFileCL
# (2R+2W ports), not PhysRegFileCL (D9 GRILL CONSENSUS D9-1).
REG_CLASS_FFLAGS = 7
# MISC renumbered 7 -> 8 (was last class; D9 inserts FFLAGS before it).
REG_CLASS_MISC = 8


@dataclass
class PhysRegId:
    reg_class: int = 0
    index: int = 0
    flat_index: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "reg_class": self.reg_class,
            "index": self.index,
            "flat_index": self.flat_index,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PhysRegId":
        return cls(
            reg_class=d.get("reg_class", 0),
            index=d.get("index", 0),
            flat_index=d.get("flat_index", 0),
        )


@dataclass
class RegId:
    reg_class: int = 0
    index: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"reg_class": self.reg_class, "index": self.index}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RegId":
        return cls(reg_class=d.get("reg_class", 0), index=d.get("index", 0))


@dataclass
class FaultInfo:
    """Translation/access fault descriptor (plan-set DECISION 1, 2026-08-13).

    Replaces the bare `fault:int` on the DTLB response / translate_result /
    set_phys_addr chain with a descriptor carrying everything the trap path
    needs:
        fault_valid:  descriptor is valid (fault present)
        fault_code:   mcause (12 instr page fault / 13 load / 15 store in
                      single-stage; 0x14-0x17 guest faults in two-stage)
        fault_addr:   mtval — the architectural tval (F1 tval-per-class
                      contract, grill Q2 2026-11-18; Spike take_trap gold):
                        - illegal instruction (2) → zero-extended insn
                          encoding (16-bit pattern for RVC)
                        - breakpoint (3) → fault PC (EBREAK/execute
                          trigger), EA (load/store trigger)
                        - misaligned fetch (mcause 0) → misaligned target
                        - misaligned load/store (4/6) → EA
                        - access/page faults (1/5/7/12/13/15) → faulting
                          VA / GVA (single-stage + VS-stage; F3 fix: no
                          longer always 0)
                        - ECALL (8/9/11) and interrupts → 0
                      Every execute-time fault producer stamps its class
                      tval at detection (fu_pool_cl.py); Commit's head-time
                      generator writes mtval/stval VERBATIM and
                      UNCONDITIONALLY on every trap entry.
                      Overloading: for return-from-trap (fault_code == 0)
                      fault_addr carries the mepc/sepc return target, not a
                      tval (untangling out of scope).
        fault_addr2:  mtval2 — faulting-PTE-GPA>>2 on G-stage fail, 0 on
                      VS-stage fail (two-stage; hypervisor implementer
                      fills; written as 0 on non-two-stage trap entries too)
        fault_inst:   htinst/mtinst virtualized encoding (two-stage;
                      hypervisor implementer fills; written as 0 on
                      non-two-stage trap entries too)
    """

    fault_valid: bool = False
    fault_code: int = 0
    fault_addr: int = 0
    fault_addr2: int = 0
    fault_inst: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fault_valid": self.fault_valid,
            "fault_code": self.fault_code,
            "fault_addr": _u64(self.fault_addr),
            "fault_addr2": _u64(self.fault_addr2),
            "fault_inst": _u64(self.fault_inst),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FaultInfo":
        return cls(
            fault_valid=d.get("fault_valid", False),
            fault_code=d.get("fault_code", 0),
            fault_addr=d.get("fault_addr", 0),
            fault_addr2=d.get("fault_addr2", 0),
            fault_inst=d.get("fault_inst", 0),
        )


@dataclass
class TrapUpdateSet:
    """Dict elimination F2: the fixed-shape per-CSR trap/return
    update carrier (was ``Optional[Dict[int, int]]`` on the
    FUPool → WB → ROB → Commit → CSRFile chain).

    ``values``/``present`` are indexed by TRAP_WRITE_KEYS table
    position (the table lives in csr_file_cl.py; the consumer's
    TrapWriteSlot carries the identical form). ``present[i]``
    False is the dict's missing key; ``None`` (Optional) is the
    no-update sentinel. Every producer emits only table keys —
    the key space is the closed 14-entry table by construction.
    Copies must copy the two lists (copy-not-alias is
    load-bearing: the completion buffer entry may be reused).
    """

    values: List[int] = field(default_factory=lambda: [0] * 14)
    present: List[bool] = field(default_factory=lambda: [False] * 14)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "values": [_u64(v) for v in self.values],
            "present": [bool(p) for p in self.present],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "TrapUpdateSet":
        return cls(
            values=[int(v) for v in d.get("values", [0] * 14)],
            present=[bool(p) for p in d.get("present", [False] * 14)],
        )


@dataclass
class VMContext:
    """Per-request self-contained translation context (plan-set DECISION 1).

    Read from committed CSR state at request-emit time and carried on every
    core->MMU request so the (stateless) TB walker derives the regime itself:
        cur_priv:   actual privilege (0=U,1=S,3=M)
        mprv/mpp:   mstatus.MPRV/MPP — M-mode memory-address override
        sum/mxr:    mstatus.SUM/MXR
        v:          hstatus.V (virtualization; hypervisor implementer)
        force_virt: HLVX-style forced-virtual flag (hypervisor implementer)
        satp:       S-mode translation CSR (Sv39 MODE / ASID / PPN)
        vsatp/hgatp: hypervisor translation CSRs (two-stage; wired, unused
                     by the single-stage walker)
        hade_m/hade_h: menvcfg/henvcfg bit 61 (A/D writeback enable)
        size:       access size in bytes (carried per plan; unused by the
                    functional Sv39 walker — the D-Cache uses the LQ/SQ
                    entry's own size for the access)
    """

    cur_priv: int = 3
    mprv: bool = False
    mpp: int = 0
    sum: bool = False
    mxr: bool = False
    v: bool = False
    force_virt: bool = False
    satp: int = 0
    vsatp: int = 0
    hgatp: int = 0
    hade_m: bool = False
    hade_h: bool = False
    size: int = 0
    # Gap 2 (plan-set 2026-11-11 revision round 2): translation-CSR
    # generation at capture time.  read_vm_context stamps the CSRFile's
    # translation-affecting write generation (bumped when a write to
    # mstatus/sstatus/satp/vsatp/hgatp/menvcfg/henvcfg/hstatus or the
    # privilege key lands).  A fault computed under a capture whose gen
    # has since advanced is a STALE-capture fault and must not be
    # architected (MMU_Block_Spec delta: CSR-capture contract).
    tcsr_gen: int = 0


def fault_code_of(f: "FaultInfo") -> int:
    """Return the mcause fault code from a FaultInfo descriptor.

    Producers send FaultInfo only (ADR 0025 / DECISION 1 producer
    normalization, 2026-12-03); the legacy bare-int arm is removed.
    """
    return f.fault_code


# ---------------------------------------------------------------------------
# Branch class enum (moved here 2026-09-22, step 1 of the v1 removal).
# It lived in `o3/bpred_unit_cl.py` (v1), but v2 imports it
# (`bpred_unit_v2_cl.py`, `btb_v2_cl.py`), so it must outlive v1 by sitting in
# the shared interfaces layer.  Values are the ONE convention across all v2
# blocks (BPU v2 §1.6.2 / F-32: the enum is authoritative and no private
# numbering exists).
# ---------------------------------------------------------------------------
from enum import IntEnum  # noqa: E402


class TermKind(IntEnum):
    """How a fetch target ENDS -- the one terminal-ness fact the assembly reads.

    ADR-0052 D16: the producer STATES it; the assembly never derives it.  Every
    fetch target has a terminal POSITION (`term_slot`, the 2-byte granule it ends
    on, in absolute window slots like `slots_valid`); the kind says whether the
    prediction sends execution away at that granule or lets the target simply run
    out.

    `TAKEN` is legal only with a non-zero `pred_target`.  That is not a consumer
    rule: the producer demotes a target-less taken terminal before it publishes
    the triple (BPU v2 §1.8 step 4b, counted as `demote_no_target`), so no entry
    can name a jump with no address, and no assembly stage may re-check it.

    `is_branch` is a DIFFERENT fact -- a BTB record was hit in this window -- and
    neither implies the other: a window whose members are all not-taken is
    `is_branch` with `NO_TERMINAL`.
    """

    NO_TERMINAL = 0  # ends at the window edge; nothing predicted taken
    TAKEN = 1  # the member at `term_slot` is predicted taken


class BranchType(IntEnum):
    NoBranch = 0
    Return = 1
    CallDirect = 2
    CallIndirect = 3
    DirectCond = 4
    DirectUncond = 5
    IndirectCond = 6
    IndirectUncond = 7


def as_fault_info(f: "FaultInfo") -> "FaultInfo":
    """Return a FaultInfo descriptor unchanged.

    This was the chain's normalization point for legacy bare int codes;
    producers now send FaultInfo only (ADR 0025 / DECISION 1 producer
    normalization, 2026-12-03), so the helper is the identity, kept so
    existing call sites keep their shape.
    """
    return f
