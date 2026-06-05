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
class DynInstIQInsert:
    """Dynamic instruction fields for IQ insert (Section 3.4.7)"""

    iqii_seqnum: int = 0
    iqii_tid: int = 0
    iqii_op_class: int = 0
    iqii_num_srcs: int = 0
    iqii_num_dests: int = 0
    iqii_phys_src_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxSrcRegs
    )
    iqii_phys_dest_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxDestRegs
    )
    iqii_src_ready: List[bool] = field(
        default_factory=lambda: [False] * P.MaxSrcRegs
    )
    iqii_is_mem_ref: bool = False
    iqii_is_load: bool = False
    iqii_is_store: bool = False
    iqii_pc: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iqii_seqnum": _u48(self.iqii_seqnum),
            "iqii_tid": self.iqii_tid,
            "iqii_op_class": self.iqii_op_class,
            "iqii_num_srcs": self.iqii_num_srcs,
            "iqii_num_dests": self.iqii_num_dests,
            "iqii_phys_src_reg": [r.to_dict() for r in self.iqii_phys_src_reg],
            "iqii_phys_dest_reg": [
                r.to_dict() for r in self.iqii_phys_dest_reg
            ],
            "iqii_src_ready": [bool(v) for v in self.iqii_src_ready],
            "iqii_is_mem_ref": bool(self.iqii_is_mem_ref),
            "iqii_is_load": bool(self.iqii_is_load),
            "iqii_is_store": bool(self.iqii_is_store),
            "iqii_pc": _u64(self.iqii_pc),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstIQInsert":
        return cls(
            iqii_seqnum=d.get("iqii_seqnum", 0),
            iqii_tid=d.get("iqii_tid", 0),
            iqii_op_class=d.get("iqii_op_class", 0),
            iqii_num_srcs=d.get("iqii_num_srcs", 0),
            iqii_num_dests=d.get("iqii_num_dests", 0),
            iqii_phys_src_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "iqii_phys_src_reg", [PhysRegId().to_dict()] * P.MaxSrcRegs
                )
            ],
            iqii_phys_dest_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "iqii_phys_dest_reg",
                    [PhysRegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            iqii_src_ready=d.get("iqii_src_ready", [False] * P.MaxSrcRegs),
            iqii_is_mem_ref=d.get("iqii_is_mem_ref", False),
            iqii_is_load=d.get("iqii_is_load", False),
            iqii_is_store=d.get("iqii_is_store", False),
            iqii_pc=d.get("iqii_pc", 0),
        )


@dataclass
class DynInstIQWakeup:
    """Dynamic instruction fields for IQ wakeup (Section 3.4.8)"""

    iqwu_seqnum: int = 0
    iqwu_tid: int = 0
    iqwu_num_dests: int = 0
    iqwu_phys_dest_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxDestRegs
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iqwu_seqnum": _u48(self.iqwu_seqnum),
            "iqwu_tid": self.iqwu_tid,
            "iqwu_num_dests": self.iqwu_num_dests,
            "iqwu_phys_dest_reg": [
                r.to_dict() for r in self.iqwu_phys_dest_reg
            ],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstIQWakeup":
        return cls(
            iqwu_seqnum=d.get("iqwu_seqnum", 0),
            iqwu_tid=d.get("iqwu_tid", 0),
            iqwu_num_dests=d.get("iqwu_num_dests", 0),
            iqwu_phys_dest_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "iqwu_phys_dest_reg",
                    [PhysRegId().to_dict()] * P.MaxDestRegs,
                )
            ],
        )


@dataclass
class IEQToIQReq:
    """IEW → IQ request (Section 3.3.5)"""

    iq_insert_valid: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    iq_insert_inst: List[DynInstIQInsert] = field(
        default_factory=lambda: [DynInstIQInsert() for _ in range(P.MaxWidth)]
    )
    iq_insert_qualifier: List[int] = field(
        default_factory=lambda: [0] * P.MaxWidth
    )
    iq_insert_size: int = 0
    iq_wakeup_valid: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    iq_wakeup_inst: List[DynInstIQWakeup] = field(
        default_factory=lambda: [DynInstIQWakeup() for _ in range(P.MaxWidth)]
    )
    iq_commit_seqnum: int = 0
    iq_commit_thread: int = 0
    iq_non_spec_seqnum: int = 0
    iq_non_spec_thread: int = 0
    bc_serialize_after_active: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iq_insert_valid": [bool(v) for v in self.iq_insert_valid],
            "iq_insert_inst": [inst.to_dict() for inst in self.iq_insert_inst],
            "iq_insert_qualifier": [int(v) for v in self.iq_insert_qualifier],
            "iq_insert_size": self.iq_insert_size,
            "iq_wakeup_valid": [bool(v) for v in self.iq_wakeup_valid],
            "iq_wakeup_inst": [inst.to_dict() for inst in self.iq_wakeup_inst],
            "iq_commit_seqnum": _u48(self.iq_commit_seqnum),
            "iq_commit_thread": self.iq_commit_thread,
            "iq_non_spec_seqnum": _u48(self.iq_non_spec_seqnum),
            "iq_non_spec_thread": self.iq_non_spec_thread,
            "bc_serialize_after_active": [
                bool(v) for v in self.bc_serialize_after_active
            ],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IEQToIQReq":
        return cls(
            iq_insert_valid=d.get("iq_insert_valid", [False] * P.MaxWidth),
            iq_insert_inst=[
                DynInstIQInsert.from_dict(i)
                for i in d.get(
                    "iq_insert_inst",
                    [DynInstIQInsert().to_dict() for _ in range(P.MaxWidth)],
                )
            ],
            iq_insert_qualifier=d.get("iq_insert_qualifier", [0] * P.MaxWidth),
            iq_insert_size=d.get("iq_insert_size", 0),
            iq_wakeup_valid=d.get("iq_wakeup_valid", [False] * P.MaxWidth),
            iq_wakeup_inst=[
                DynInstIQWakeup.from_dict(i)
                for i in d.get(
                    "iq_wakeup_inst",
                    [DynInstIQWakeup().to_dict() for _ in range(P.MaxWidth)],
                )
            ],
            iq_commit_seqnum=d.get("iq_commit_seqnum", 0),
            iq_commit_thread=d.get("iq_commit_thread", 0),
            iq_non_spec_seqnum=d.get("iq_non_spec_seqnum", 0),
            iq_non_spec_thread=d.get("iq_non_spec_thread", 0),
            bc_serialize_after_active=d.get(
                "bc_serialize_after_active", [False] * P.MaxThreads
            ),
        )


@dataclass
class DynInstIQIssue:
    """Dynamic instruction fields for IQ issue (Section 3.4.9)"""

    iqis_seqnum: int = 0
    iqis_tid: int = 0
    iqis_op_class: int = 0
    iqis_fu_idx: int = 0
    iqis_phys_src_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxSrcRegs
    )
    iqis_phys_dest_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxDestRegs
    )
    iqis_is_mem_ref: bool = False
    iqis_is_load: bool = False
    iqis_is_store: bool = False
    iqis_eff_addr: int = 0
    iqis_pc: int = 0
    iqis_static_opcode: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iqis_seqnum": _u48(self.iqis_seqnum),
            "iqis_tid": self.iqis_tid,
            "iqis_op_class": self.iqis_op_class,
            "iqis_fu_idx": self.iqis_fu_idx,
            "iqis_phys_src_reg": [r.to_dict() for r in self.iqis_phys_src_reg],
            "iqis_phys_dest_reg": [
                r.to_dict() for r in self.iqis_phys_dest_reg
            ],
            "iqis_is_mem_ref": bool(self.iqis_is_mem_ref),
            "iqis_is_load": bool(self.iqis_is_load),
            "iqis_is_store": bool(self.iqis_is_store),
            "iqis_eff_addr": _u64(self.iqis_eff_addr),
            "iqis_pc": _u64(self.iqis_pc),
            "iqis_static_opcode": self.iqis_static_opcode,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstIQIssue":
        return cls(
            iqis_seqnum=d.get("iqis_seqnum", 0),
            iqis_tid=d.get("iqis_tid", 0),
            iqis_op_class=d.get("iqis_op_class", 0),
            iqis_fu_idx=d.get("iqis_fu_idx", 0),
            iqis_phys_src_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "iqis_phys_src_reg", [PhysRegId().to_dict()] * P.MaxSrcRegs
                )
            ],
            iqis_phys_dest_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "iqis_phys_dest_reg",
                    [PhysRegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            iqis_is_mem_ref=d.get("iqis_is_mem_ref", False),
            iqis_is_load=d.get("iqis_is_load", False),
            iqis_is_store=d.get("iqis_is_store", False),
            iqis_eff_addr=d.get("iqis_eff_addr", 0),
            iqis_pc=d.get("iqis_pc", 0),
            iqis_static_opcode=d.get("iqis_static_opcode", 0),
        )


@dataclass
class DynInstIQDM:
    iqdm_seqnum: int = 0
    iqdm_tid: int = 0
    iqdm_is_load: bool = False
    iqdm_pc: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iqdm_seqnum": _u48(self.iqdm_seqnum),
            "iqdm_tid": int(self.iqdm_tid),
            "iqdm_is_load": bool(self.iqdm_is_load),
            "iqdm_pc": _u64(self.iqdm_pc),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstIQDM":
        return cls(
            iqdm_seqnum=d.get("iqdm_seqnum", 0),
            iqdm_tid=d.get("iqdm_tid", 0),
            iqdm_is_load=d.get("iqdm_is_load", False),
            iqdm_pc=d.get("iqdm_pc", 0),
        )


@dataclass
class IQToIEWResp:
    """IQ → IEW response (Section 3.3.5)"""

    iq_insert_ack: bool = False
    iq_insert_full: bool = False
    iq_issue_valid: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    iq_issue_insts: List[DynInstIQIssue] = field(default_factory=list)
    iq_issue_size: int = 0
    iq_wake_count: int = 0
    iq_free_entries: int = 0
    iq_has_ready: bool = False
    iq_deferred_mem_valid: bool = False
    iq_deferred_mem_inst: DynInstIQDM = field(default_factory=DynInstIQDM)
    iq_blocked_mem_valid: bool = False
    iq_blocked_mem_inst: DynInstIQDM = field(default_factory=DynInstIQDM)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iq_insert_ack": bool(self.iq_insert_ack),
            "iq_insert_full": bool(self.iq_insert_full),
            "iq_issue_valid": [bool(v) for v in self.iq_issue_valid],
            "iq_issue_insts": [inst.to_dict() for inst in self.iq_issue_insts],
            "iq_issue_size": self.iq_issue_size,
            "iq_wake_count": self.iq_wake_count,
            "iq_free_entries": self.iq_free_entries,
            "iq_has_ready": bool(self.iq_has_ready),
            "iq_deferred_mem_valid": bool(self.iq_deferred_mem_valid),
            "iq_deferred_mem_inst": self.iq_deferred_mem_inst.to_dict(),
            "iq_blocked_mem_valid": bool(self.iq_blocked_mem_valid),
            "iq_blocked_mem_inst": self.iq_blocked_mem_inst.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IQToIEWResp":
        return cls(
            iq_insert_ack=d.get("iq_insert_ack", False),
            iq_insert_full=d.get("iq_insert_full", False),
            iq_issue_valid=d.get("iq_issue_valid", [False] * P.MaxWidth),
            iq_issue_insts=[
                DynInstIQIssue.from_dict(i)
                for i in d.get("iq_issue_insts", [])
            ],
            iq_issue_size=d.get("iq_issue_size", 0),
            iq_wake_count=d.get("iq_wake_count", 0),
            iq_free_entries=d.get("iq_free_entries", 0),
            iq_has_ready=d.get("iq_has_ready", False),
            iq_deferred_mem_valid=d.get("iq_deferred_mem_valid", False),
            iq_deferred_mem_inst=DynInstIQDM.from_dict(
                d.get("iq_deferred_mem_inst", DynInstIQDM().to_dict())
            ),
            iq_blocked_mem_valid=d.get("iq_blocked_mem_valid", False),
            iq_blocked_mem_inst=DynInstIQDM.from_dict(
                d.get("iq_blocked_mem_inst", DynInstIQDM().to_dict())
            ),
        )
