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
from .types import _u8


@dataclass
class RenameMapCheckpointSaveReq:
    """Rename -> RenameMap checkpoint save request (spec 3.3.22b).

    Saves current rename map state to checkpoint SRAM.
    Checkpoints are saved at branch prediction points.
    """

    rmap_checkpoint_save_valid: bool = False
    rmap_checkpoint_id: int = (
        0  # log2(MaxCheckpoints+1) - Checkpoint slot ID to save into
    )
    rmap_checkpoint_tid: int = 0  # ThreadIdWidth - Thread ID

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rmap_checkpoint_save_valid": bool(
                self.rmap_checkpoint_save_valid
            ),
            "rmap_checkpoint_id": _u8(self.rmap_checkpoint_id),
            "rmap_checkpoint_tid": int(self.rmap_checkpoint_tid) & 0xF,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapCheckpointSaveReq":
        return cls(
            rmap_checkpoint_save_valid=d.get(
                "rmap_checkpoint_save_valid", False
            ),
            rmap_checkpoint_id=d.get("rmap_checkpoint_id", 0),
            rmap_checkpoint_tid=d.get("rmap_checkpoint_tid", 0),
        )


@dataclass
class RenameMapCheckpointSaveResp:
    """RenameMap -> Rename checkpoint save acknowledgment (spec 3.3.22b)."""

    rmap_checkpoint_save_ack: bool = False
    rmap_checkpoint_save_id: int = (
        0  # log2(MaxCheckpoints+1) - Checkpoint slot ID that was saved
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rmap_checkpoint_save_ack": bool(self.rmap_checkpoint_save_ack),
            "rmap_checkpoint_save_id": _u8(self.rmap_checkpoint_save_id),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapCheckpointSaveResp":
        return cls(
            rmap_checkpoint_save_ack=d.get("rmap_checkpoint_save_ack", False),
            rmap_checkpoint_save_id=d.get("rmap_checkpoint_save_id", 0),
        )


@dataclass
class RenameMapCheckpointRestoreReq:
    """Rename -> RenameMap checkpoint restore request (spec 3.3.22b).

    Restores rename map from checkpoint SRAM.
    On squash, the nearest checkpoint before the squash point is restored.
    """

    rmap_checkpoint_restore_valid: bool = False
    rmap_checkpoint_restore_id: int = (
        0  # log2(MaxCheckpoints+1) - Checkpoint slot ID to restore from
    )
    rmap_checkpoint_restore_tid: int = 0  # ThreadIdWidth - Thread ID

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rmap_checkpoint_restore_valid": bool(
                self.rmap_checkpoint_restore_valid
            ),
            "rmap_checkpoint_restore_id": _u8(self.rmap_checkpoint_restore_id),
            "rmap_checkpoint_restore_tid": int(
                self.rmap_checkpoint_restore_tid
            )
            & 0xF,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapCheckpointRestoreReq":
        return cls(
            rmap_checkpoint_restore_valid=d.get(
                "rmap_checkpoint_restore_valid", False
            ),
            rmap_checkpoint_restore_id=d.get("rmap_checkpoint_restore_id", 0),
            rmap_checkpoint_restore_tid=d.get(
                "rmap_checkpoint_restore_tid", 0
            ),
        )


@dataclass
class RenameMapCheckpointRestoreResp:
    """RenameMap -> Rename checkpoint restore acknowledgment (spec 3.3.22b)."""

    rmap_checkpoint_restore_ack: bool = False
    rmap_checkpoint_restore_id: int = (
        0  # log2(MaxCheckpoints+1) - Checkpoint slot ID that was restored
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rmap_checkpoint_restore_ack": bool(
                self.rmap_checkpoint_restore_ack
            ),
            "rmap_checkpoint_restore_id": _u8(self.rmap_checkpoint_restore_id),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapCheckpointRestoreResp":
        return cls(
            rmap_checkpoint_restore_ack=d.get(
                "rmap_checkpoint_restore_ack", False
            ),
            rmap_checkpoint_restore_id=d.get("rmap_checkpoint_restore_id", 0),
        )
