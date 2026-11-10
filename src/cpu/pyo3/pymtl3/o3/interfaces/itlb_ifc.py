"""I-Cache↔ITLB translate interface dataclasses (VIPT spec Section 1.5–1.6).

Re-keyed per the VIPT restate (plan-set 2026-10-31, Q2): translation happens
on EVERY fetch request, so the request/response pair is identified by the
globally unique `txn_id` of the fetch request (not the old VIVT `mshr_id`).
The ITLB may answer LATE and OUT OF ORDER relative to requests — matching is
by `txn_id` only; there is NO retry protocol.

The request carries the full I-side VM context copied from the fetch request
(plan-set DECISION 1) so the ITLB can run the Sv39 walk without any other
state.  MPRV/MPP do NOT apply to fetch (F5) — the fetch walker uses
`cur_priv` (the actual privilege) only.

NOTE: the old `icache_itlb_ifc.py` (miss-only / `mshr_id` port) is untouched
and still serves the VIVT `ICacheCL`.
"""

from dataclasses import dataclass
from typing import Any, Dict

from .types import _u16, _u64


ITLB_ACCESS_EXECUTE = 0

# Translation fault codes as mcause values (Spec Section 1.6).
# 0x14–0x17 guest faults are RESERVED — two-stage (hypervisor) translation is
# a non-goal of ITLBCL.
ITLB_FAULT_NONE = 0
ITLB_FAULT_INSTR_PAGE_FAULT = 12
ITLB_FAULT_GUEST_INSTR_PAGE_FAULT = 0x14  # reserved (two-stage non-goal)

# Page permission bits (Spec Section 1.6): 3b R/W/X as carried on
# `itlb_resp_perm`.  The ITLB returns the PTE's R/W/X bits faithfully; the
# I-cache checks X (Spec Section 3.1).
ITLB_PERM_R = 0x1
ITLB_PERM_W = 0x2
ITLB_PERM_X = 0x4


@dataclass
class ITLBReq:
    """I-Cache → ITLB translation request (Spec Section 1.5).

    Signals:
      - itlb_req_valid: Request valid
      - itlb_req_ready: ITLB ready to accept
      - itlb_req_txn_id: Globally unique txn id of the fetch request
        (response matching)
      - itlb_req_vaddr: Virtual address to translate
      - itlb_req_tid: Thread ID (selects ASID)
      - itlb_req_type: Access type: Execute (0)
      - itlb_req_cur_priv .. itlb_req_hade_h: the I-side VM context copied
        from the fetch request (the ITLB owns the walk and needs it).
    """

    itlb_req_valid: bool = False
    itlb_req_ready: bool = True
    itlb_req_txn_id: int = 0
    itlb_req_vaddr: int = 0
    itlb_req_tid: int = 0
    itlb_req_type: int = ITLB_ACCESS_EXECUTE
    # I-side VM context (mirrors FetchToICacheReq minus MPRV/MPP)
    itlb_req_cur_priv: int = 3
    itlb_req_satp: int = 0
    itlb_req_mxr: bool = False
    itlb_req_sum: bool = False
    itlb_req_v: bool = False
    itlb_req_force_virt: bool = False
    itlb_req_vsatp: int = 0
    itlb_req_hgatp: int = 0
    itlb_req_hade_m: bool = False
    itlb_req_hade_h: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "itlb_req_valid": bool(self.itlb_req_valid),
            "itlb_req_ready": bool(self.itlb_req_ready),
            "itlb_req_txn_id": _u16(self.itlb_req_txn_id),
            "itlb_req_vaddr": _u64(self.itlb_req_vaddr),
            "itlb_req_tid": self.itlb_req_tid,
            "itlb_req_type": self.itlb_req_type,
            "itlb_req_cur_priv": int(self.itlb_req_cur_priv),
            "itlb_req_satp": _u64(self.itlb_req_satp),
            "itlb_req_mxr": bool(self.itlb_req_mxr),
            "itlb_req_sum": bool(self.itlb_req_sum),
            "itlb_req_v": bool(self.itlb_req_v),
            "itlb_req_force_virt": bool(self.itlb_req_force_virt),
            "itlb_req_vsatp": _u64(self.itlb_req_vsatp),
            "itlb_req_hgatp": _u64(self.itlb_req_hgatp),
            "itlb_req_hade_m": bool(self.itlb_req_hade_m),
            "itlb_req_hade_h": bool(self.itlb_req_hade_h),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ITLBReq":
        return cls(
            itlb_req_valid=d.get("itlb_req_valid", False),
            itlb_req_ready=d.get("itlb_req_ready", True),
            itlb_req_txn_id=d.get("itlb_req_txn_id", 0),
            itlb_req_vaddr=d.get("itlb_req_vaddr", 0),
            itlb_req_tid=d.get("itlb_req_tid", 0),
            itlb_req_type=d.get("itlb_req_type", ITLB_ACCESS_EXECUTE),
            itlb_req_cur_priv=d.get("itlb_req_cur_priv", 3),
            itlb_req_satp=d.get("itlb_req_satp", 0),
            itlb_req_mxr=d.get("itlb_req_mxr", False),
            itlb_req_sum=d.get("itlb_req_sum", False),
            itlb_req_v=d.get("itlb_req_v", False),
            itlb_req_force_virt=d.get("itlb_req_force_virt", False),
            itlb_req_vsatp=d.get("itlb_req_vsatp", 0),
            itlb_req_hgatp=d.get("itlb_req_hgatp", 0),
            itlb_req_hade_m=d.get("itlb_req_hade_m", False),
            itlb_req_hade_h=d.get("itlb_req_hade_h", False),
        )


@dataclass
class ITLBResp:
    """ITLB → I-Cache translation response (Spec Section 1.6).

    May arrive LATE and OUT OF ORDER relative to requests; matched by
    `itlb_resp_txn_id` only.

    Signals:
      - itlb_resp_valid: Translation complete
      - itlb_resp_ready: I-cache ready to accept
      - itlb_resp_txn_id: Transaction ID (matches request)
      - itlb_resp_paddr: Translated physical address
      - itlb_resp_perm: Page permissions (R/W/X bits)
      - itlb_resp_fault: Fault code as an mcause value (0 = none;
        12 = instruction page fault; 0x14–0x17 guest faults in two-stage)
      - itlb_resp_fault_addr: mtval = faulting VA/GVA (0 when no fault)
      - itlb_resp_fault_addr2: mtval2 = faulting-PTE GPA >> 2 on a G-stage
        fail, 0 on a VS-stage fail / single-stage (0 when no fault)
      - itlb_resp_fault_inst: htinst/mtinst virtualized encoding — 0x3000
        (implicit VS-PTE fetch) / 0x3020 (A/D write-back) / 0 otherwise

    Census extended by ruling Q31(b), 2026-11-10: a fault response carries
    the FULL FaultInfo descriptor (fault_code/fault_addr/fault_addr2/
    fault_inst), not the bare code+addr pair (MMU spec §1.4).
    """

    itlb_resp_valid: bool = False
    itlb_resp_ready: bool = True
    itlb_resp_txn_id: int = 0
    itlb_resp_paddr: int = 0
    itlb_resp_perm: int = 0
    itlb_resp_fault: int = ITLB_FAULT_NONE
    itlb_resp_fault_addr: int = 0
    itlb_resp_fault_addr2: int = 0
    itlb_resp_fault_inst: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "itlb_resp_valid": bool(self.itlb_resp_valid),
            "itlb_resp_ready": bool(self.itlb_resp_ready),
            "itlb_resp_txn_id": _u16(self.itlb_resp_txn_id),
            "itlb_resp_paddr": _u64(self.itlb_resp_paddr),
            "itlb_resp_perm": self.itlb_resp_perm,
            "itlb_resp_fault": _u16(self.itlb_resp_fault),
            "itlb_resp_fault_addr": _u64(self.itlb_resp_fault_addr),
            "itlb_resp_fault_addr2": _u64(self.itlb_resp_fault_addr2),
            "itlb_resp_fault_inst": _u64(self.itlb_resp_fault_inst),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ITLBResp":
        return cls(
            itlb_resp_valid=d.get("itlb_resp_valid", False),
            itlb_resp_ready=d.get("itlb_resp_ready", True),
            itlb_resp_txn_id=d.get("itlb_resp_txn_id", 0),
            itlb_resp_paddr=d.get("itlb_resp_paddr", 0),
            itlb_resp_perm=d.get("itlb_resp_perm", 0),
            itlb_resp_fault=d.get("itlb_resp_fault", ITLB_FAULT_NONE),
            itlb_resp_fault_addr=d.get("itlb_resp_fault_addr", 0),
            itlb_resp_fault_addr2=d.get("itlb_resp_fault_addr2", 0),
            itlb_resp_fault_inst=d.get("itlb_resp_fault_inst", 0),
        )
