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
from .types import PhysRegId, RegId


@dataclass
class FreeListCheckpointSaveReq:
    """FreeList checkpoint save request (spec FreeList_Block_Spec.md Section 2.4).

    Saves the current FreeList state to a checkpoint slot. Checkpoint
    save/restore is atomic with the RenameMap checkpoint operations.

    Per ADR 0003, save is a registered 1-cycle operation; Rename is stalled
    during the save cycle so FreeList and RenameMap observe identical state.
    """

    fl_ckpt_save_valid: bool = False
    fl_ckpt_save_id: int = 0  # Checkpoint slot ID (globally unique across threads)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fl_ckpt_save_valid": bool(self.fl_ckpt_save_valid),
            "fl_ckpt_save_id": self.fl_ckpt_save_id,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FreeListCheckpointSaveReq":
        return cls(
            fl_ckpt_save_valid=d.get("fl_ckpt_save_valid", False),
            fl_ckpt_save_id=d.get("fl_ckpt_save_id", 0),
        )


@dataclass
class FreeListCheckpointSaveResp:
    """FreeList checkpoint save response (spec FreeList_Block_Spec.md Section 2.4).

    Save completed; asserted one cycle after the save request (1-cycle latency,
    registered save per ADR 0003). Symmetric with FreeListCheckpointRestoreResp.
    The signal naming follows the `_ckpt_` infix + `_done` verb convention.
    """

    fl_ckpt_save_done: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fl_ckpt_save_done": bool(self.fl_ckpt_save_done),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FreeListCheckpointSaveResp":
        return cls(
            fl_ckpt_save_done=d.get("fl_ckpt_save_done", False),
        )


@dataclass
class FreeListCheckpointRestoreReq:
    """FreeList checkpoint restore request (spec FreeList_Block_Spec.md Section 2.4).

    Restores the FreeList state from a checkpoint slot.
    """

    fl_ckpt_restore_valid: bool = False
    fl_ckpt_restore_id: int = 0  # Checkpoint slot ID

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fl_ckpt_restore_valid": bool(self.fl_ckpt_restore_valid),
            "fl_ckpt_restore_id": self.fl_ckpt_restore_id,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FreeListCheckpointRestoreReq":
        return cls(
            fl_ckpt_restore_valid=d.get("fl_ckpt_restore_valid", False),
            fl_ckpt_restore_id=d.get("fl_ckpt_restore_id", 0),
        )


@dataclass
class FreeListCheckpointRestoreResp:
    """FreeList checkpoint restore response (spec FreeList_Block_Spec.md Section 2.4).

    Restore completed; asserted one cycle after the restore request
    (1-cycle latency).
    """

    fl_ckpt_restore_done: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fl_ckpt_restore_done": bool(self.fl_ckpt_restore_done),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FreeListCheckpointRestoreResp":
        return cls(
            fl_ckpt_restore_done=d.get("fl_ckpt_restore_done", False),
        )
