"""MMU wire-form dataclasses (MMU_Block_Spec.md Section 1 — frozen).

Field ORDER is contractual: ``test_mmu_frozen_ports.py`` (W0-style) asserts
each dataclass's field order equals the spec's args tuple, so a spec edit
that reorders, adds, drops or renames a frozen field fails the contract test.

Pairs and homes:
  - D-side ``TranslateReq`` / ``TranslateResult`` — Section 1.1/1.2.  The
    7 request args ride FIRST (spec 1.1 args tuple), then the per-request
    VM context of ADR 0039 F1 (``(size, cur_priv, mprv, mpp, sum, mxr, v,
    satp, vsatp, hgatp, hade_m, hade_h)``), latched at acceptance
    (MMU §2.8/§3.11).  The response is the EIGHT-field form of Section 1.2
    (LSQv2 Block §3.1's census: ADR §20 G-6's seven plus ``tlb_hint``).
  - I-side requests/responses reuse ``itlb_ifc.ITLBReq`` / ``ITLBResp``
    (Section 1.3/1.4 homes: ICache §1.5/§1.6 — restated, not re-decided).
  - PL2 leg — Section 1.5-1.7: PTE-table reads (``MMUPL2Req``/``MMUPL2Resp``)
    and the Svadu leaf-PTE atomic compare-and-set (``MMUADWrite``/
    ``MMUADResp``, a PL2 STORE-class write).
  - Fence — Section 1.8: ``MMUFence`` / ``MMUFenceScope`` freeze the wire
    TYPE; the ``mmu_fence`` CalleeIfcCL port landed with MMU_Test_Plan.md
    Inc 5 (drain-then-sweep, §3.9).  The old ``tlbi_inv`` and the landed
    ``itlb_invalidate`` pulse are retired by the spec — and by the code
    since Inc 5 (Q19: a fence.i flush raise is cache-lines-only; the pulse's
    landed ordering contradicted Q9's drain-then-sweep).

``memory_type`` carries LSQv2 Block §5's ``classify()`` result (0=CACHEABLE,
1=NC, 2=IO); the MMU returns it, it does not restate the encoding.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from .types import FaultInfo, _u64

# ---------------------------------------------------------------------------
# Enumerations carried on the frozen wires
# ---------------------------------------------------------------------------

# D-side cmd field (MMU_Block_Spec.md 1.1 / LSQv2 Block 3.1)
CMD_LD = "ld"
CMD_ST = "st"
CMD_ATOM_W = "atom_w"

# mmu_fence form values (MMU_Block_Spec.md 1.8)
FENCE_SFENCE_VMA = "sfence.vma"
FENCE_HFENCE_VVMA = "hfence.vvma"
FENCE_HFENCE_GVMA = "hfence.gvma"

# memory_type encoding (owned by LSQv2 Block §5; the MMU returns classify())
MMU_MEM_TYPE_CACHEABLE = 0
MMU_MEM_TYPE_NC = 1
MMU_MEM_TYPE_IO = 2


# ---------------------------------------------------------------------------
# D-side: LSQ Parent -> MMU / MMU -> LSQ Parent (Section 1.1 / 1.2)
# ---------------------------------------------------------------------------


@dataclass
class TranslateReq:
    """LSQ Parent → MMU translation request (Section 1.1).

    Field order == the spec args tuple, then the per-request VM context
    (ADR 0039 F1) in the spec's listed order.  The MMU latches the whole
    request at acceptance (§2.8) and echoes ``epoch`` / ``tlb_hint``
    unchanged on the response (§1.2); it never interprets ``tlb_hint``
    beyond the response it answers.
    """

    tag: int = 0
    vaddr: int = 0
    tid: int = 0
    cmd: str = CMD_LD
    epoch: int = 0
    tlb_hint: int = 0
    force_virt: bool = False
    # per-request VM context (spec 1.1 / ADR 0039 F1), latched at acceptance
    size: int = 8
    cur_priv: int = 1
    mprv: bool = False
    mpp: int = 0
    sum: bool = False
    mxr: bool = False
    v: bool = False
    satp: int = 0
    vsatp: int = 0
    hgatp: int = 0
    hade_m: bool = False
    hade_h: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tag": self.tag,
            "vaddr": _u64(self.vaddr),
            "tid": self.tid,
            "cmd": self.cmd,
            "epoch": self.epoch,
            "tlb_hint": self.tlb_hint,
            "force_virt": bool(self.force_virt),
            "size": self.size,
            "cur_priv": int(self.cur_priv),
            "mprv": bool(self.mprv),
            "mpp": int(self.mpp),
            "sum": bool(self.sum),
            "mxr": bool(self.mxr),
            "v": bool(self.v),
            "satp": _u64(self.satp),
            "vsatp": _u64(self.vsatp),
            "hgatp": _u64(self.hgatp),
            "hade_m": bool(self.hade_m),
            "hade_h": bool(self.hade_h),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "TranslateReq":
        return cls(
            tag=d.get("tag", 0),
            vaddr=d.get("vaddr", 0),
            tid=d.get("tid", 0),
            cmd=d.get("cmd", CMD_LD),
            epoch=d.get("epoch", 0),
            tlb_hint=d.get("tlb_hint", 0),
            force_virt=d.get("force_virt", False),
            size=d.get("size", 8),
            cur_priv=d.get("cur_priv", 1),
            mprv=d.get("mprv", False),
            mpp=d.get("mpp", 0),
            sum=d.get("sum", False),
            mxr=d.get("mxr", False),
            v=d.get("v", False),
            satp=d.get("satp", 0),
            vsatp=d.get("vsatp", 0),
            hgatp=d.get("hgatp", 0),
            hade_m=d.get("hade_m", False),
            hade_h=d.get("hade_h", False),
        )


@dataclass
class TranslateResult:
    """MMU → LSQ Parent translation result (Section 1.2, eight fields).

    ``l1_hit`` is true ONLY when the DTLB itself answered (L1 hit); an L2
    hit or a walk that refills the DTLB answers the same outstanding
    request with ``l1_hit = False`` (one response per outstanding
    ``translate_req``, never a second response, never a re-issue).
    ``l1_data`` is RESERVED (C-C09/C-I12): carried, no consumer.
    ``memory_type`` is ``classify()``'s result at translation time.
    ``fault`` is a ``FaultInfo`` descriptor; ``fault_code != 0`` → a
    translation fault.  Responses are matched by ``tlb_hint`` (ADR §20
    G-11); the G-16 hold applies on the requester side.
    """

    tag: int = 0
    paddr: int = 0
    fault: FaultInfo = field(default_factory=FaultInfo)
    l1_hit: bool = False
    l1_data: int = 0
    memory_type: int = MMU_MEM_TYPE_CACHEABLE
    epoch: int = 0
    tlb_hint: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tag": self.tag,
            "paddr": _u64(self.paddr),
            "fault": self.fault.to_dict(),
            "l1_hit": bool(self.l1_hit),
            "l1_data": _u64(self.l1_data),
            "memory_type": int(self.memory_type),
            "epoch": self.epoch,
            "tlb_hint": self.tlb_hint,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "TranslateResult":
        return cls(
            tag=d.get("tag", 0),
            paddr=d.get("paddr", 0),
            fault=FaultInfo.from_dict(d.get("fault", {})),
            l1_hit=d.get("l1_hit", False),
            l1_data=d.get("l1_data", 0),
            memory_type=d.get("memory_type", MMU_MEM_TYPE_CACHEABLE),
            epoch=d.get("epoch", 0),
            tlb_hint=d.get("tlb_hint", 0),
        )


# ---------------------------------------------------------------------------
# MMU <-> PL2: walker PTE reads and the Svadu A/D compare-and-set
# (Section 1.5-1.7)
# ---------------------------------------------------------------------------


@dataclass
class MMUPL2Req:
    """MMU → PL2 walker PTE-table read (Section 1.5).

    ``paddr`` is the table-entry address (line address + offset), ``size``
    is 8 (an Sv39 PTE), ``id`` is the walker slot id.  The read is
    cacheable, shares the PL2 MSHRs, and STALLS AT ISSUE when no MSHR is
    free — it never drops (Decision 10).
    """

    paddr: int = 0
    size: int = 8
    id: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"paddr": _u64(self.paddr), "size": self.size, "id": self.id}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "MMUPL2Req":
        return cls(paddr=d.get("paddr", 0), size=d.get("size", 8), id=d.get("id", 0))


@dataclass
class MMUPL2Resp:
    """PL2 → MMU PTE read response (Section 1.6), matched by ``id``."""

    id: int = 0
    data: int = 0
    fault: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "data": _u64(self.data), "fault": self.fault}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "MMUPL2Resp":
        return cls(id=d.get("id", 0), data=d.get("data", 0), fault=d.get("fault", 0))


@dataclass
class MMUADWrite:
    """MMU → PL2 leaf-PTE atomic compare-and-set (Section 1.7, Svadu).

    A PL2 STORE-class write: merged like an LSQ store, completes only on
    the PL2 merge, no bypass write path.  PL2 compares the in-memory PTE
    against ``expected_pte`` and writes ``new_pte`` only on an exact match.
    """

    paddr: int = 0
    expected_pte: int = 0
    new_pte: int = 0
    id: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "paddr": _u64(self.paddr),
            "expected_pte": _u64(self.expected_pte),
            "new_pte": _u64(self.new_pte),
            "id": self.id,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "MMUADWrite":
        return cls(
            paddr=d.get("paddr", 0),
            expected_pte=d.get("expected_pte", 0),
            new_pte=d.get("new_pte", 0),
            id=d.get("id", 0),
        )


@dataclass
class MMUADResp:
    """PL2 → MMU compare-and-set result (Section 1.7)."""

    id: int = 0
    success: bool = False
    fault: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "success": bool(self.success), "fault": self.fault}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "MMUADResp":
        return cls(
            id=d.get("id", 0), success=d.get("success", False), fault=d.get("fault", 0)
        )


# ---------------------------------------------------------------------------
# Fence (Section 1.8) — wire TYPE frozen now; the port lands at Inc 5
# ---------------------------------------------------------------------------


@dataclass
class MMUFenceScope:
    """Fence address/id payload (Section 1.8): the fence's address and id
    fields as the ISA defines them, with ``None`` meaning "all" per axis.

      addr None, id None   -> all (of the fence's stage scope)
      addr set,  id None   -> VA/GPA + all-ASID / all-VMID
      addr None, id set    -> ASID-only / VMID-only
      addr set,  id set    -> VA + ASID / GPA + VMID

    ``asid`` is the sfence.vma / hfence.vvma axis; ``vmid`` is the
    hfence.gvma axis.
    """

    addr: Optional[int] = None
    asid: Optional[int] = None
    vmid: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "addr": None if self.addr is None else _u64(self.addr),
            "asid": self.asid,
            "vmid": self.vmid,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "MMUFenceScope":
        return cls(
            addr=d.get("addr", None),
            asid=d.get("asid", None),
            vmid=d.get("vmid", None),
        )


@dataclass
class MMUFence:
    """CSR/commit → MMU fence request (Section 1.8).

    ``form`` is one of the RISC-V fence forms (``sfence.vma``,
    ``hfence.vvma``, ``hfence.gvma``).  The fence's own ordering (serialize
    behind the store-buffer drain) is a core-side behavior; the MMU's
    contract starts at acceptance (drain-then-sweep, §3.9 — Inc 5).
    """

    form: str = FENCE_SFENCE_VMA
    scope: MMUFenceScope = field(default_factory=MMUFenceScope)

    def to_dict(self) -> Dict[str, Any]:
        return {"form": self.form, "scope": self.scope.to_dict()}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "MMUFence":
        return cls(form=d.get("form", FENCE_SFENCE_VMA), scope=MMUFenceScope.from_dict(d.get("scope", {})))
