from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Any,
    Dict,
    List,
)

from ..params import O3Params as P
from .types import (
    FaultInfo,
    PhysRegId,
    RegId,
    _u48,
    _u64,
)


@dataclass
class DynInstLSQInsert:
    """Dynamic instruction fields for LSQ insert (Section 3.4.11)"""

    lsqii_seqnum: int = 0
    lsqii_tid: int = 0
    lsqii_pc: int = 0
    lsqii_is_load: bool = False
    lsqii_eff_addr: int = 0
    lsqii_mem_size: int = 0
    lsqii_mem_req_flags: int = 0
    lsqii_mem_data: int = 0
    lsqii_is_atomic: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "lsqii_seqnum": _u48(self.lsqii_seqnum),
            "lsqii_tid": self.lsqii_tid,
            "lsqii_pc": _u64(self.lsqii_pc),
            "lsqii_is_load": bool(self.lsqii_is_load),
            "lsqii_eff_addr": _u64(self.lsqii_eff_addr),
            "lsqii_mem_size": self.lsqii_mem_size,
            "lsqii_mem_req_flags": self.lsqii_mem_req_flags,
            "lsqii_mem_data": _u64(self.lsqii_mem_data),
            "lsqii_is_atomic": bool(self.lsqii_is_atomic),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstLSQInsert":
        return cls(
            lsqii_seqnum=d.get("lsqii_seqnum", 0),
            lsqii_tid=d.get("lsqii_tid", 0),
            lsqii_pc=d.get("lsqii_pc", 0),
            lsqii_is_load=d.get("lsqii_is_load", False),
            lsqii_eff_addr=d.get("lsqii_eff_addr", 0),
            lsqii_mem_size=d.get("lsqii_mem_size", 0),
            lsqii_mem_req_flags=d.get("lsqii_mem_req_flags", 0),
            lsqii_mem_data=d.get("lsqii_mem_data", 0),
            lsqii_is_atomic=d.get("lsqii_is_atomic", False),
        )


@dataclass
class DynInstLSQExecute:
    """Dynamic instruction fields for LSQ execute (Section 3.4.12)"""

    lsqei_seqnum: int = 0
    lsqei_tid: int = 0
    lsqei_is_load: bool = False
    lsqei_eff_addr: int = 0
    lsqei_mem_size: int = 0
    lsqei_mem_req_flags: int = 0
    lsqei_mem_data: int = 0
    lsqei_lq_idx: int = 0
    lsqei_sq_idx: int = 0
    lsqei_is_atomic: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "lsqei_seqnum": _u48(self.lsqei_seqnum),
            "lsqei_tid": self.lsqei_tid,
            "lsqei_is_load": bool(self.lsqei_is_load),
            "lsqei_eff_addr": _u64(self.lsqei_eff_addr),
            "lsqei_mem_size": self.lsqei_mem_size,
            "lsqei_mem_req_flags": self.lsqei_mem_req_flags,
            "lsqei_mem_data": _u64(self.lsqei_mem_data),
            "lsqei_lq_idx": self.lsqei_lq_idx,
            "lsqei_sq_idx": self.lsqei_sq_idx,
            "lsqei_is_atomic": bool(self.lsqei_is_atomic),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstLSQExecute":
        return cls(
            lsqei_seqnum=d.get("lsqei_seqnum", 0),
            lsqei_tid=d.get("lsqei_tid", 0),
            lsqei_is_load=d.get("lsqei_is_load", False),
            lsqei_eff_addr=d.get("lsqei_eff_addr", 0),
            lsqei_mem_size=d.get("lsqei_mem_size", 0),
            lsqei_mem_req_flags=d.get("lsqei_mem_req_flags", 0),
            lsqei_mem_data=d.get("lsqei_mem_data", 0),
            lsqei_lq_idx=d.get("lsqei_lq_idx", 0),
            lsqei_sq_idx=d.get("lsqei_sq_idx", 0),
            lsqei_is_atomic=d.get("lsqei_is_atomic", False),
        )


@dataclass
class IEWToLSQReq:
    """IEW → LSQ request (Section 3.3.8)"""

    lsq_insert_load_valid: bool = False
    lsq_insert_load_inst: DynInstLSQInsert = field(
        default_factory=DynInstLSQInsert
    )
    lsq_insert_store_valid: bool = False
    lsq_insert_store_inst: DynInstLSQInsert = field(
        default_factory=DynInstLSQInsert
    )
    lsq_insert_is_atomic: bool = False
    lsq_insert_is_store_cond: bool = False
    lsq_execute_req_valid: bool = False
    lsq_execute_is_load: bool = False
    lsq_execute_inst: DynInstLSQExecute = field(
        default_factory=DynInstLSQExecute
    )
    lsq_commit_load_seqnum: int = 0
    lsq_commit_store_seqnum: int = 0
    lsq_writeback_req: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "lsq_insert_load_valid": bool(self.lsq_insert_load_valid),
            "lsq_insert_load_inst": self.lsq_insert_load_inst.to_dict(),
            "lsq_insert_store_valid": bool(self.lsq_insert_store_valid),
            "lsq_insert_store_inst": self.lsq_insert_store_inst.to_dict(),
            "lsq_insert_is_atomic": bool(self.lsq_insert_is_atomic),
            "lsq_insert_is_store_cond": bool(self.lsq_insert_is_store_cond),
            "lsq_execute_req_valid": bool(self.lsq_execute_req_valid),
            "lsq_execute_is_load": bool(self.lsq_execute_is_load),
            "lsq_execute_inst": self.lsq_execute_inst.to_dict(),
            "lsq_commit_load_seqnum": _u48(self.lsq_commit_load_seqnum),
            "lsq_commit_store_seqnum": _u48(self.lsq_commit_store_seqnum),
            "lsq_writeback_req": bool(self.lsq_writeback_req),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IEWToLSQReq":
        return cls(
            lsq_insert_load_valid=d.get("lsq_insert_load_valid", False),
            lsq_insert_load_inst=DynInstLSQInsert.from_dict(
                d.get("lsq_insert_load_inst", DynInstLSQInsert().to_dict())
            ),
            lsq_insert_store_valid=d.get("lsq_insert_store_valid", False),
            lsq_insert_store_inst=DynInstLSQInsert.from_dict(
                d.get("lsq_insert_store_inst", DynInstLSQInsert().to_dict())
            ),
            lsq_insert_is_atomic=d.get("lsq_insert_is_atomic", False),
            lsq_insert_is_store_cond=d.get("lsq_insert_is_store_cond", False),
            lsq_execute_req_valid=d.get("lsq_execute_req_valid", False),
            lsq_execute_is_load=d.get("lsq_execute_is_load", False),
            lsq_execute_inst=DynInstLSQExecute.from_dict(
                d.get("lsq_execute_inst", DynInstLSQExecute().to_dict())
            ),
            lsq_commit_load_seqnum=d.get("lsq_commit_load_seqnum", 0),
            lsq_commit_store_seqnum=d.get("lsq_commit_store_seqnum", 0),
            lsq_writeback_req=d.get("lsq_writeback_req", False),
        )


@dataclass
class LSQToIEWResp:
    """LSQ → IEW response (Section 3.3.8)"""

    lsq_insert_ack: bool = False
    lsq_insert_full: bool = False
    lsq_execute_resp_valid: bool = False
    lsq_execute_resp_is_load: bool = False
    lsq_execute_fault: FaultInfo = field(default_factory=FaultInfo)
    lsq_execute_result: int = 0
    lsq_free_lq_entries: int = 0
    lsq_free_sq_entries: int = 0
    lsq_store_violation: bool = False
    lsq_store_violator_seqnum: int = 0
    lsq_forwarding_data: int = 0
    lsq_forwarding_valid: bool = False
    lsq_writeback_req_to_dcache: bool = False
    lsq_writeback_addr: int = 0
    lsq_writeback_data: int = 0
    lsq_writeback_size: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "lsq_insert_ack": bool(self.lsq_insert_ack),
            "lsq_insert_full": bool(self.lsq_insert_full),
            "lsq_execute_resp_valid": bool(self.lsq_execute_resp_valid),
            "lsq_execute_resp_is_load": bool(self.lsq_execute_resp_is_load),
            "lsq_execute_fault": self.lsq_execute_fault.to_dict(),
            "lsq_execute_result": _u64(self.lsq_execute_result),
            "lsq_free_lq_entries": self.lsq_free_lq_entries,
            "lsq_free_sq_entries": self.lsq_free_sq_entries,
            "lsq_store_violation": bool(self.lsq_store_violation),
            "lsq_store_violator_seqnum": _u48(self.lsq_store_violator_seqnum),
            "lsq_forwarding_data": _u64(self.lsq_forwarding_data),
            "lsq_forwarding_valid": bool(self.lsq_forwarding_valid),
            "lsq_writeback_req_to_dcache": bool(
                self.lsq_writeback_req_to_dcache
            ),
            "lsq_writeback_addr": _u64(self.lsq_writeback_addr),
            "lsq_writeback_data": _u64(self.lsq_writeback_data),
            "lsq_writeback_size": self.lsq_writeback_size,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "LSQToIEWResp":
        return cls(
            lsq_insert_ack=d.get("lsq_insert_ack", False),
            lsq_insert_full=d.get("lsq_insert_full", False),
            lsq_execute_resp_valid=d.get("lsq_execute_resp_valid", False),
            lsq_execute_resp_is_load=d.get("lsq_execute_resp_is_load", False),
            lsq_execute_fault=FaultInfo.from_dict(
                d.get("lsq_execute_fault", FaultInfo().to_dict())
            ),
            lsq_execute_result=d.get("lsq_execute_result", 0),
            lsq_free_lq_entries=d.get("lsq_free_lq_entries", 0),
            lsq_free_sq_entries=d.get("lsq_free_sq_entries", 0),
            lsq_store_violation=d.get("lsq_store_violation", False),
            lsq_store_violator_seqnum=d.get("lsq_store_violator_seqnum", 0),
            lsq_forwarding_data=d.get("lsq_forwarding_data", 0),
            lsq_forwarding_valid=d.get("lsq_forwarding_valid", False),
            lsq_writeback_req_to_dcache=d.get(
                "lsq_writeback_req_to_dcache", False
            ),
            lsq_writeback_addr=d.get("lsq_writeback_addr", 0),
            lsq_writeback_data=d.get("lsq_writeback_data", 0),
            lsq_writeback_size=d.get("lsq_writeback_size", 0),
        )
