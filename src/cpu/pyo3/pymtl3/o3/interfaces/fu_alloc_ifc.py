"""IQ → FUPool allocation/free interface.

Spec reference: FUPool_Block_Spec.md §1.4 (getUnit), §1.5 (alloc resp),
§1.6 (freeFU).

The IQ calls getUnit at instruction select time. The method is
combinational (@update_once): reads registered state and returns the
result same cycle. Persistent effects (in-flight count, seqnum store)
are captured into pending_* and committed by @update_ff at next edge.

Grilling session decision (2026-07-05): All FUs are fully pipelined
shift-registers. getUnit uses `in_flight < pipeline_depth` as the free
condition (allows up to opLatency ops in flight per FU, one per stage).
No unitBusy gate on the FU datapath.
"""

from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Any,
    Dict,
)


@dataclass
class FUAllocReq:
    """IQ → FUPool allocation request (Spec §1.4).

    Fields:
        valid:   allocation request valid.
        op_class: operation class (indexes the cluster's FU list).
        seqnum:  SeqNum of the requesting instruction; stored in
                 completionSeqNum for completion routing (ADR 0009).
    """
    valid: bool = False
    op_class: str = "No_OpClass"
    seqnum: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "op_class": str(self.op_class),
            "seqnum": int(self.seqnum),
        }


@dataclass
class FUAllocResp:
    """FUPool → IQ allocation response (Spec §1.5).

    Response encoding (mutually exclusive):
      valid=1, no_capable=1, busy=0 → NoCapableFU (no FU supports op_class)
      valid=1, no_capable=0, busy=1 → NoFreeFU (capable FUs exist, all full)
      valid=1, no_capable=0, busy=0 → Success (fu_idx + latency fields valid)
      valid=0 → no request this cycle

    Fields:
        valid:        response valid (same cycle as request).
        fu_idx:       allocated FU index (valid when !no_capable && !busy).
        no_capable:   NoCapableFU: no FU in cluster supports this op class.
        busy:         NoFreeFU: capable FU(s) exist but all are full
                      (in_flight == pipeline_depth for all capable FUs).
        op_latency:   cluster-level maxOpLatencies[opClass] (conservative
                      upper bound for IQ scheduling).
        actual_latency: per-FU opLatency (actual latency used by the
                      shift-register pipeline; ≤ op_latency).
        pipelined:    per-FU pipelined flag (kept for documentation; all FUs
                      are modeled as fully pipelined per grilling decision).
    """
    valid: bool = False
    fu_idx: int = 0
    no_capable: bool = False
    busy: bool = False
    op_latency: int = 1
    actual_latency: int = 1
    pipelined: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "fu_idx": int(self.fu_idx),
            "no_capable": bool(self.no_capable),
            "busy": bool(self.busy),
            "op_latency": int(self.op_latency),
            "actual_latency": int(self.actual_latency),
            "pipelined": bool(self.pipelined),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FUAllocResp":
        return cls(
            valid=d.get("valid", False),
            fu_idx=d.get("fu_idx", 0),
            no_capable=d.get("no_capable", False),
            busy=d.get("busy", False),
            op_latency=d.get("op_latency", 1),
            actual_latency=d.get("actual_latency", 1),
            pipelined=d.get("pipelined", True),
        )


@dataclass
class FUFreeReq:
    """IQ → FUPool free request (Spec §1.6).

    Used by the IQ for pipelined FUs and 1-cycle ops (freed at issue time,
    same cycle as allocation). With the fully-pipelined model (grilling
    decision), freeFU is largely a no-op — the shift-register self-manages
    completion. Kept for spec compliance and future non-pipelined support.

    Fields:
        valid:   request FU release; deferred to end-of-cycle.
        fu_idx:  FU index to free.
    """
    valid: bool = False
    fu_idx: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "fu_idx": int(self.fu_idx),
        }
