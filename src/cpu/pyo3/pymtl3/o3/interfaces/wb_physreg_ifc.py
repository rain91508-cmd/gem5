"""PhysRegFile CL interfaces (per-class per-port).

Spec reference: PhysRegFile_Block_Spec.md
  - §2.1 Read Interface (Issue/Execute → PhysRegFile)
  - §2.2 Write Interface (Writeback → PhysRegFile)
  - §3.5 Per-Class Pending-Write Slot Layout

The CL model uses CalleeIfcCL methods directly (read_reg,
writeReg_<cls>[w] — one interface array per register class).
These dataclasses are the message types used as method arguments / returns
and the pending-slot record shape.

ADR 0010: per-class WritePorts derivation. Each `pending_*[cls]` buffer
is sized to `WritePorts[cls]` entries (not uniform WritebackWidth).
"""

from dataclasses import dataclass, field
from typing import Any, Dict

from ..params import O3Params as P
from .types import PhysRegId


# ---------------------------------------------------------------------------
# Spec §2.2 / §3.5 — Per-port write request (single pending slot record)
# ---------------------------------------------------------------------------


@dataclass
class PhysRegFileWritePort:
    """Per-port write request record (Spec §2.2, §3.5).

    Each writeReg_<cls>[w] CalleeIfcCL method (one interface-array
    element per class and port) buffers one of these into
    pending_*[cls][w]. Fields mirror Spec §3.5 table:
      - valid: write pending for this cycle
      - phys_reg: target PhysRegId (only classValue() + index() consumed
                  by PhysRegFile; flatIndex() is construction-time-only — §3.2)
      - value: data to commit (DataWidth[cls])
      - byte_enable: per-byte strobe for partial wide-register updates
                     (default ALL_ONES; scalar classes ignore — §2.2)
    """

    valid: bool = False
    phys_reg: PhysRegId = field(default_factory=PhysRegId)
    value: int = 0
    # Default ALL_ONES (full write) per Spec §2.2; sized MaxDataWidth/8
    # uniformly across all classes (Spec §2.2 wire-width convention).
    byte_enable: int = (1 << (P.MaxDataWidth // 8)) - 1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "phys_reg": self.phys_reg.to_dict(),
            "value": int(self.value),
            "byte_enable": int(self.byte_enable),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PhysRegFileWritePort":
        return cls(
            valid=d.get("valid", False),
            phys_reg=PhysRegId.from_dict(d.get("phys_reg", {})),
            value=d.get("value", 0),
            byte_enable=d.get(
                "byte_enable", (1 << (P.MaxDataWidth // 8)) - 1
            ),
        )


# ---------------------------------------------------------------------------
# Spec §2.1 — Single-slot read request (combinational)
# ---------------------------------------------------------------------------


@dataclass
class PhysRegFileReadReq:
    """Single-slot read request (Spec §2.1).

    Carries a single PhysRegId. The CL CalleeIfcCL method `read_reg`
    takes this (or just the PhysRegId) and returns PhysRegFileReadResp
    combinationally in the same cycle.
    """

    phys_reg: PhysRegId = field(default_factory=PhysRegId)

    def to_dict(self) -> Dict[str, Any]:
        return {"phys_reg": self.phys_reg.to_dict()}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PhysRegFileReadReq":
        return cls(phys_reg=PhysRegId.from_dict(d.get("phys_reg", {})))


# ---------------------------------------------------------------------------
# Spec §2.1 — Single-slot read response (combinational)
# ---------------------------------------------------------------------------


@dataclass
class PhysRegFileReadResp:
    """Single-slot read response (Spec §2.1).

    - value: stored data; for scalar classes (Int/Float/VecElem/CC) =
             RegVal width; for wide classes (Vec/VecPred/Mat) = MaxDataWidth
    - ready: combinational backpressure; default permanently asserted
             (tied to 1) per Spec §2.1 — IQ structurally prevents port
             overflow (Spec §5.4)
    """

    value: int = 0
    ready: bool = True  # permanently asserted per Spec §2.1 (default config)

    def to_dict(self) -> Dict[str, Any]:
        return {"value": int(self.value), "ready": bool(self.ready)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PhysRegFileReadResp":
        return cls(value=d.get("value", 0), ready=d.get("ready", True))
