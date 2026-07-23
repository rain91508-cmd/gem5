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
from .types import _u48, _u8


@dataclass
class RenameMapCheckpointSaveReq:
    """Rename -> RenameMap checkpoint save request (spec RenameMap_Block_Spec.md §2.3).

    Saves current rename map state to checkpoint SRAM.
    Checkpoints are saved at branch prediction points (see
    RenameMap_Block_Spec.md §4.8, ADR 0005 — MANDATORY for all ROB sizes).

    The save is asserted simultaneously with the matching FreeList save
    (``fl_ckpt_save_valid``) using the same slot ID, ensuring atomic
    capture of both structures (per ADR 0003).

    ``rmap_ckpt_seqnum`` carries the trigger instruction's sequence
    number (per ADR 0005 §8 pre-rename capture: ``ckpt_seqNum =
    trigger.seqNum``).  Stored per-slot for CAM-driven restore lookup
    (§4.6 Phase 1).
    """

    rmap_ckpt_save_valid: bool = False
    rmap_ckpt_id: int = (
        0  # ceil(log2(NumCheckpoints)) - Checkpoint slot ID to save into
    )
    rmap_ckpt_tid: int = 0  # ThreadIdWidth - Thread ID
    rmap_ckpt_seqnum: int = 0  # SeqNumWidth - Trigger instruction seqnum

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rmap_ckpt_save_valid": bool(self.rmap_ckpt_save_valid),
            "rmap_ckpt_id": _u8(self.rmap_ckpt_id),
            "rmap_ckpt_tid": int(self.rmap_ckpt_tid) & 0xF,
            "rmap_ckpt_seqnum": _u48(self.rmap_ckpt_seqnum),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapCheckpointSaveReq":
        return cls(
            rmap_ckpt_save_valid=d.get("rmap_ckpt_save_valid", False),
            rmap_ckpt_id=d.get("rmap_ckpt_id", 0),
            rmap_ckpt_tid=d.get("rmap_ckpt_tid", 0),
            rmap_ckpt_seqnum=d.get("rmap_ckpt_seqnum", 0),
        )


@dataclass
class RenameMapCheckpointSaveResp:
    """RenameMap -> Rename checkpoint save done signal (spec RenameMap_Block_Spec.md §2.3).

    Per ADR 0003 naming convention: ``rmap_ckpt_save_done`` (was
    ``rmap_checkpoint_save_ack``). The ``_done`` verb reflects that
    checkpoint save is a 1-cycle registered operation.
    """

    rmap_ckpt_save_done: bool = False
    rmap_ckpt_save_id: int = (
        0  # ceil(log2(NumCheckpoints)) - Checkpoint slot ID that was saved
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rmap_ckpt_save_done": bool(self.rmap_ckpt_save_done),
            "rmap_ckpt_save_id": _u8(self.rmap_ckpt_save_id),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapCheckpointSaveResp":
        return cls(
            rmap_ckpt_save_done=d.get("rmap_ckpt_save_done", False),
            rmap_ckpt_save_id=d.get("rmap_ckpt_save_id", 0),
        )


@dataclass
class RenameMapCheckpointRestoreReq:
    """Rename -> RenameMap checkpoint restore request (spec RenameMap_Block_Spec.md §2.3).

    Restores rename map from checkpoint SRAM.
    On squash, the nearest checkpoint before the squash point is restored.

    The restore is asserted simultaneously with the matching FreeList restore
    (``fl_ckpt_restore_valid``) using the same slot ID (per ADR 0003).

    ``rmap_ckpt_restore_seqnum`` carries the squash-point sequence number
    (SQ).  Per ADR 0005 §4.6 Phase 1, RenameMap performs a CAM lookup
    across all checkpoint slots to find the largest ``ckpt_seqNum``
    such that ``ckpt_valid[slot] AND ckpt_tid[slot] == tid AND
    ckpt_seqNum[slot] <= SQ``.  The ``rmap_ckpt_restore_id`` field is
    ignored when CAM lookup is used (kept for backward compatibility
    with direct-slot restore).
    """

    rmap_ckpt_restore_valid: bool = False
    rmap_ckpt_restore_id: int = (
        0  # ceil(log2(NumCheckpoints)) - Checkpoint slot ID to restore from
    )
    rmap_ckpt_restore_tid: int = 0  # ThreadIdWidth - Thread ID
    rmap_ckpt_restore_seqnum: int = 0  # SeqNumWidth - Squash point seqnum (SQ)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rmap_ckpt_restore_valid": bool(self.rmap_ckpt_restore_valid),
            "rmap_ckpt_restore_id": _u8(self.rmap_ckpt_restore_id),
            "rmap_ckpt_restore_tid": int(self.rmap_ckpt_restore_tid) & 0xF,
            "rmap_ckpt_restore_seqnum": _u48(self.rmap_ckpt_restore_seqnum),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapCheckpointRestoreReq":
        return cls(
            rmap_ckpt_restore_valid=d.get("rmap_ckpt_restore_valid", False),
            rmap_ckpt_restore_id=d.get("rmap_ckpt_restore_id", 0),
            rmap_ckpt_restore_tid=d.get("rmap_ckpt_restore_tid", 0),
            rmap_ckpt_restore_seqnum=d.get("rmap_ckpt_restore_seqnum", 0),
        )


@dataclass
class RenameMapCheckpointRestoreResp:
    """RenameMap -> Rename checkpoint restore done signal (spec RenameMap_Block_Spec.md §2.3).

    Per ADR 0003 naming convention: ``rmap_ckpt_restore_done`` (was
    ``rmap_checkpoint_restore_ack``). Asserted one cycle after the restore
    request (1-cycle registered restore per ADR 0003).
    """

    rmap_ckpt_restore_done: bool = False
    rmap_ckpt_restore_id: int = (
        0  # ceil(log2(NumCheckpoints)) - Checkpoint slot ID that was restored
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rmap_ckpt_restore_done": bool(self.rmap_ckpt_restore_done),
            "rmap_ckpt_restore_id": _u8(self.rmap_ckpt_restore_id),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapCheckpointRestoreResp":
        return cls(
            rmap_ckpt_restore_done=d.get("rmap_ckpt_restore_done", False),
            rmap_ckpt_restore_id=d.get("rmap_ckpt_restore_id", 0),
        )


@dataclass
class RenameMapArchRestoreReq:
    """Rename -> RenameMap arch_map restore request (spec Commit_Block_Spec.md §3.6).

    Used by trap squash recovery to restore spec_map from the
    architectural (commit) map instead of from a checkpoint.  This is
    necessary because trap squashes occur after instructions have
    committed; their register mappings are architectural state and
    must be preserved.  A checkpoint restore would revert these
    committed mappings.

    Only ``rmap_arch_restore_tid`` is needed — the restore copies
    arch_map[tid] → spec_map[tid] wholesale.
    """

    rmap_arch_restore_tid: int = 0  # ThreadIdWidth - Thread ID

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rmap_arch_restore_tid": int(self.rmap_arch_restore_tid) & 0xF,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapArchRestoreReq":
        return cls(
            rmap_arch_restore_tid=d.get("rmap_arch_restore_tid", 0),
        )
