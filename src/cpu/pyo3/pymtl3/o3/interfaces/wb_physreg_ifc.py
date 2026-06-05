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
class PhysRegFileReadReq:
    """WB → PhysRegFile read request (Section 3.3.11)"""

    rf_read_req_valid: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    rf_read_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxWidth
    )
    rf_read_reg_class: List[int] = field(
        default_factory=lambda: [0] * P.MaxWidth
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rf_read_req_valid": [bool(v) for v in self.rf_read_req_valid],
            "rf_read_phys_reg": [r.to_dict() for r in self.rf_read_phys_reg],
            "rf_read_reg_class": list(self.rf_read_reg_class),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PhysRegFileReadReq":
        return cls(
            rf_read_req_valid=d.get("rf_read_req_valid", [False] * P.MaxWidth),
            rf_read_phys_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "rf_read_phys_reg", [PhysRegId().to_dict()] * P.MaxWidth
                )
            ],
            rf_read_reg_class=d.get("rf_read_reg_class", [0] * P.MaxWidth),
        )


@dataclass
class PhysRegFileReadResp:
    """PhysRegFile → WB read response (Section 3.3.11)"""

    rf_read_data: List[int] = field(default_factory=lambda: [0] * P.MaxWidth)
    rf_read_ready: bool = True
    rf_read_wide_valid: bool = False
    rf_read_wide_beat: int = 0
    rf_read_wide_data: int = 0
    rf_read_wide_last: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rf_read_data": [_u64(v) for v in self.rf_read_data],
            "rf_read_ready": bool(self.rf_read_ready),
            "rf_read_wide_valid": bool(self.rf_read_wide_valid),
            "rf_read_wide_beat": self.rf_read_wide_beat,
            "rf_read_wide_data": _u64(self.rf_read_wide_data),
            "rf_read_wide_last": bool(self.rf_read_wide_last),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PhysRegFileReadResp":
        return cls(
            rf_read_data=d.get("rf_read_data", [0] * P.MaxWidth),
            rf_read_ready=d.get("rf_read_ready", True),
            rf_read_wide_valid=d.get("rf_read_wide_valid", False),
            rf_read_wide_beat=d.get("rf_read_wide_beat", 0),
            rf_read_wide_data=d.get("rf_read_wide_data", 0),
            rf_read_wide_last=d.get("rf_read_wide_last", False),
        )


@dataclass
class PhysRegFileWriteReq:
    """WB → PhysRegFile write request (Section 3.3.11)"""

    rf_write_req_valid: bool = False
    rf_write_phys_reg: PhysRegId = field(default_factory=PhysRegId)
    rf_write_data: int = 0
    rf_write_reg_class: int = 0
    rf_write_wide_valid: bool = False
    rf_write_wide_beat: int = 0
    rf_write_wide_data: int = 0
    rf_write_wide_last: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rf_write_req_valid": bool(self.rf_write_req_valid),
            "rf_write_phys_reg": self.rf_write_phys_reg.to_dict(),
            "rf_write_data": _u64(self.rf_write_data),
            "rf_write_reg_class": self.rf_write_reg_class,
            "rf_write_wide_valid": bool(self.rf_write_wide_valid),
            "rf_write_wide_beat": self.rf_write_wide_beat,
            "rf_write_wide_data": _u64(self.rf_write_wide_data),
            "rf_write_wide_last": bool(self.rf_write_wide_last),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PhysRegFileWriteReq":
        return cls(
            rf_write_req_valid=d.get("rf_write_req_valid", False),
            rf_write_phys_reg=PhysRegId.from_dict(
                d.get("rf_write_phys_reg", {})
            ),
            rf_write_data=d.get("rf_write_data", 0),
            rf_write_reg_class=d.get("rf_write_reg_class", 0),
            rf_write_wide_valid=d.get("rf_write_wide_valid", False),
            rf_write_wide_beat=d.get("rf_write_wide_beat", 0),
            rf_write_wide_data=d.get("rf_write_wide_data", 0),
            rf_write_wide_last=d.get("rf_write_wide_last", False),
        )
