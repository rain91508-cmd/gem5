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


def _u48(val: int) -> int:
    return int(val) & ((1 << 48) - 1)


def _u32(val: int) -> int:
    return int(val) & ((1 << 32) - 1)


def _u16(val: int) -> int:
    return int(val) & ((1 << 16) - 1)


def _u8(val: int) -> int:
    return int(val) & 0xFF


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
    fault_valid: bool = False
    fault_code: int = 0
    fault_addr: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fault_valid": self.fault_valid,
            "fault_code": self.fault_code,
            "fault_addr": _u64(self.fault_addr),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FaultInfo":
        return cls(
            fault_valid=d.get("fault_valid", False),
            fault_code=d.get("fault_code", 0),
            fault_addr=d.get("fault_addr", 0),
        )
