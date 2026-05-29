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

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rf_read_req_valid": [bool(v) for v in self.rf_read_req_valid],
            "rf_read_phys_reg": [r.to_dict() for r in self.rf_read_phys_reg],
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
        )


@dataclass
class PhysRegFileReadResp:
    """PhysRegFile → WB read response (Section 3.3.11)"""

    rf_read_data: List[int] = field(default_factory=lambda: [0] * P.MaxWidth)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rf_read_data": [_u64(v) for v in self.rf_read_data],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PhysRegFileReadResp":
        return cls(
            rf_read_data=d.get("rf_read_data", [0] * P.MaxWidth),
        )


@dataclass
class PhysRegFileWriteReq:
    """WB → PhysRegFile write request (Section 3.3.11)"""

    rf_write_req_valid: bool = False
    rf_write_phys_reg: PhysRegId = field(default_factory=PhysRegId)
    rf_write_data: int = 0
    rf_write_reg_class: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rf_write_req_valid": bool(self.rf_write_req_valid),
            "rf_write_phys_reg": self.rf_write_phys_reg.to_dict(),
            "rf_write_data": _u64(self.rf_write_data),
            "rf_write_reg_class": self.rf_write_reg_class,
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
        )
