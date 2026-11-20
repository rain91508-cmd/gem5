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
    (§4.6 Phase 1).  P8 (plan-set 2026-09-25): the seqnum is DIAGNOSTIC
    payload only — the restore CAM is keyed on the (rob_idx, gen) tag.

    ``rmap_ckpt_rob_idx`` carries the trigger instruction's ROB slot
    index (``rob_insert_resp.rob_idx[ckpt_trigger_offset]``, captured in
    the same @update_once that issues the save).  Together with
    ``rmap_ckpt_gen`` (the ROB's 2-bit per-thread window generation at
    save time) it forms the checkpoint tag ``(rob_idx, gen)`` used by
    the restore CAM's extended-distance ranking (plan-set 2026-09-25
    P8, ruling D7).
    """

    rmap_ckpt_save_valid: bool = False
    rmap_ckpt_id: int = (
        0  # ceil(log2(NumCheckpoints)) - Checkpoint slot ID to save into
    )
    rmap_ckpt_tid: int = 0  # ThreadIdWidth - Thread ID
    rmap_ckpt_seqnum: int = 0  # SeqNumWidth - Trigger seqnum (diagnostic)
    rmap_ckpt_rob_idx: int = 0  # RobIdxWidth - Trigger ROB slot (tag)
    rmap_ckpt_gen: int = 0  # 2-bit - ROB window generation at save (tag)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rmap_ckpt_save_valid": bool(self.rmap_ckpt_save_valid),
            "rmap_ckpt_id": _u8(self.rmap_ckpt_id),
            "rmap_ckpt_tid": int(self.rmap_ckpt_tid) & 0xF,
            "rmap_ckpt_seqnum": _u48(self.rmap_ckpt_seqnum),
            "rmap_ckpt_rob_idx": int(self.rmap_ckpt_rob_idx),
            "rmap_ckpt_gen": int(self.rmap_ckpt_gen) & 0x3,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapCheckpointSaveReq":
        return cls(
            rmap_ckpt_save_valid=d.get("rmap_ckpt_save_valid", False),
            rmap_ckpt_id=d.get("rmap_ckpt_id", 0),
            rmap_ckpt_tid=d.get("rmap_ckpt_tid", 0),
            rmap_ckpt_seqnum=d.get("rmap_ckpt_seqnum", 0),
            rmap_ckpt_rob_idx=d.get("rmap_ckpt_rob_idx", 0),
            rmap_ckpt_gen=d.get("rmap_ckpt_gen", 0),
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

    ``rmap_ckpt_restore_seqnum`` carries the squash-point sequence
    number (SQ).  P8 (plan-set 2026-09-25): the seqnum is DIAGNOSTIC
    payload only (Phase 2/3 beat classification stays seqnum-keyed per
    the dual-key transition).

    The restore CAM is keyed on rob_idx extended distance (plan-set
    2026-09-25 P8, ruling D7; boundary key pinned by the 2026-11-20 P6 Q1
    ruling to the SAME wrap-proof law as the ROB walk — "CAM boundary
    rank ≡ walk boundary rank"): the fields carry the boundary key and
    the ROB window state needed to rank checkpoint tags
    ``(rob_idx, gen)`` —
      - ``rmap_ckpt_restore_rob_idx``: the boundary's UNOFFSET
        instruction slot (``bc_rename_squash_instr_rob_idx`` form — NOT
        a pre-decremented index; a raw ``slot − 1`` cannot distinguish
        the slot-0 wrap from the empty-ROB ``−1`` sentinel),
      - ``rmap_ckpt_restore_boundary_prev``: the "boundary = instr − 1"
        flag (``bc_rename_squash_boundary_prev``); the CAM derives the
        boundary rank wrap-proof as ``ext_b = (A − instr) mod M + prev``
        (occupancy-aware age of the instruction slot plus prev — the
        ROB walk's ``pos(instr) − prev`` in rank domain),
      - ``rmap_ckpt_restore_boot_squash``: the DISTINCT empty-ROB/boot
        request case (also implied by ``rob_idx < 0``, the no-anchor
        sentinel): "squash everything", whose ONLY valid restore is the
        boot snapshot.  The boot snapshot is qualified at max oldness by
        its explicit boot tag/sentinel rank — never rank-clamped (the
        retired #80 ``−1 → 0`` clamp aliased the boundary onto the
        killed trigger's own slot),
      - ``rmap_ckpt_restore_alloc_ptr``: the thread's ROB alloc pointer
        A at squash time,
      - ``rmap_ckpt_restore_gen``: the ROB's current 2-bit window
        generation,
      - ``rmap_ckpt_restore_live_entries``: the thread's live ROB entry
        count (occupancy for the ADR 0010 boundary-rank law: the 0->M
        remap applies only when the ring is full, i.e. the boundary is a
        live entry; a non-live age-0 boundary keeps age 0).
    """

    rmap_ckpt_restore_valid: bool = False
    rmap_ckpt_restore_id: int = (
        0  # ceil(log2(NumCheckpoints)) - Checkpoint slot ID to restore from
    )
    rmap_ckpt_restore_tid: int = 0  # ThreadIdWidth - Thread ID
    rmap_ckpt_restore_seqnum: int = 0  # SeqNumWidth - Squash point (diagnostic)
    rmap_ckpt_restore_rob_idx: int = 0  # UNOFFSET instr slot (CAM key part 1)
    rmap_ckpt_restore_boundary_prev: bool = (
        False  # boundary = instr − 1 flag (CAM key part 2)
    )
    rmap_ckpt_restore_boot_squash: bool = (
        False  # empty-ROB/boot squash: boot snapshot is the only restore
    )
    rmap_ckpt_restore_alloc_ptr: int = 0  # ROB alloc pointer A (restore CAM)
    rmap_ckpt_restore_gen: int = 0  # 2-bit - current window generation
    rmap_ckpt_restore_live_entries: int = (
        0  # Live ROB entry count (ADR 0010 full-ring gate)
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rmap_ckpt_restore_valid": bool(self.rmap_ckpt_restore_valid),
            "rmap_ckpt_restore_id": _u8(self.rmap_ckpt_restore_id),
            "rmap_ckpt_restore_tid": int(self.rmap_ckpt_restore_tid) & 0xF,
            "rmap_ckpt_restore_seqnum": _u48(self.rmap_ckpt_restore_seqnum),
            "rmap_ckpt_restore_rob_idx": int(self.rmap_ckpt_restore_rob_idx),
            "rmap_ckpt_restore_boundary_prev": bool(
                self.rmap_ckpt_restore_boundary_prev
            ),
            "rmap_ckpt_restore_boot_squash": bool(
                self.rmap_ckpt_restore_boot_squash
            ),
            "rmap_ckpt_restore_alloc_ptr": int(
                self.rmap_ckpt_restore_alloc_ptr
            ),
            "rmap_ckpt_restore_gen": int(self.rmap_ckpt_restore_gen) & 0x3,
            "rmap_ckpt_restore_live_entries": int(
                self.rmap_ckpt_restore_live_entries
            ),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapCheckpointRestoreReq":
        return cls(
            rmap_ckpt_restore_valid=d.get("rmap_ckpt_restore_valid", False),
            rmap_ckpt_restore_id=d.get("rmap_ckpt_restore_id", 0),
            rmap_ckpt_restore_tid=d.get("rmap_ckpt_restore_tid", 0),
            rmap_ckpt_restore_seqnum=d.get("rmap_ckpt_restore_seqnum", 0),
            rmap_ckpt_restore_rob_idx=d.get("rmap_ckpt_restore_rob_idx", 0),
            rmap_ckpt_restore_boundary_prev=d.get(
                "rmap_ckpt_restore_boundary_prev", False
            ),
            rmap_ckpt_restore_boot_squash=d.get(
                "rmap_ckpt_restore_boot_squash", False
            ),
            rmap_ckpt_restore_alloc_ptr=d.get(
                "rmap_ckpt_restore_alloc_ptr", 0
            ),
            rmap_ckpt_restore_gen=d.get("rmap_ckpt_restore_gen", 0),
            rmap_ckpt_restore_live_entries=d.get(
                "rmap_ckpt_restore_live_entries", 0
            ),
        )


@dataclass
class RenameMapCheckpointRestoreResp:
    """RenameMap -> Rename checkpoint restore result (spec RenameMap_Block_Spec.md §2.3).

    Per ADR 0003 naming convention: ``rmap_ckpt_restore_done`` (was
    ``rmap_checkpoint_restore_ack``). Asserted one cycle after the restore
    request (1-cycle registered restore per ADR 0003).

    P8 (ruling D7) / #80: RenameMap owns the ONLY per-slot checkpoint tag
    store and runs the only restore CAM.  The combinationally returned
    ``rmap_ckpt_restore_found`` / ``rmap_ckpt_restore_slot`` are what Rename
    consumes (no tag mirror), and ``rmap_ckpt_restore_seqnum`` is DIAGNOSTIC
    payload only — the selection was made on ``(rob_idx, gen)`` tags and
    counters.
    """

    rmap_ckpt_restore_done: bool = False
    rmap_ckpt_restore_id: int = (
        0  # ceil(log2(NumCheckpoints)) - Checkpoint slot ID that was restored
    )
    rmap_ckpt_restore_found: bool = False  # CAM selected a slot this call
    rmap_ckpt_restore_slot: int = -1  # Selected slot (same source as the CAM)
    rmap_ckpt_restore_seqnum: int = 0  # Selected slot's seqnum (diagnostic)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rmap_ckpt_restore_done": bool(self.rmap_ckpt_restore_done),
            "rmap_ckpt_restore_id": _u8(self.rmap_ckpt_restore_id),
            "rmap_ckpt_restore_found": bool(self.rmap_ckpt_restore_found),
            "rmap_ckpt_restore_slot": int(self.rmap_ckpt_restore_slot),
            "rmap_ckpt_restore_seqnum": _u48(self.rmap_ckpt_restore_seqnum),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameMapCheckpointRestoreResp":
        return cls(
            rmap_ckpt_restore_done=d.get("rmap_ckpt_restore_done", False),
            rmap_ckpt_restore_id=d.get("rmap_ckpt_restore_id", 0),
            rmap_ckpt_restore_found=d.get(
                "rmap_ckpt_restore_found", False
            ),
            rmap_ckpt_restore_slot=d.get("rmap_ckpt_restore_slot", -1),
            rmap_ckpt_restore_seqnum=d.get(
                "rmap_ckpt_restore_seqnum", 0
            ),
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
