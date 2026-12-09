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

from ..params import O3Params as P
from .types import (
    FaultInfo,
    PhysRegId,
    RegId,
    _u8,
    _u48,
    _u64,
)


@dataclass
class CommitToROBReq:
    """Commit -> ROB request (ROB_Block_Spec Section 1.5).

    Commit issues read/retire/clear as combinational operations; squash is a
    one-cycle pulse that starts a multi-cycle walk. Checkpoint metadata
    (ADR 0005, Spec Section 1.5) was previously carried on this dataclass
    but is now split into dedicated ``ROBCkptSaveReq`` / ``ROBCkptRestoreReq``
    interfaces driven by Rename (per spec §1.5 — "Rename signals checkpoint
    save/restore events as metadata updates").
    """

    rob_read_head_req: bool = False
    rob_read_head_thread: int = 0
    rob_retire_req: bool = False
    rob_retire_thread: int = 0
    rob_retire_count: int = 0
    # Squashed-head bulk drain (commit Step 6): when True, the ROB retire
    # loop must stop at the first non-squashed entry (never consume a
    # non-squashed can_commit entry that commit's normal per-instruction
    # path accounts individually).
    rob_retire_squashed_only: bool = False
    rob_squash_req: bool = False
    rob_squash_seqnum: int = 0
    rob_squash_thread: int = 0
    # P7: boundary = (instruction slot, prev-flag); the ROB derives the
    # boundary's alloc position as pos(instr) − prev (wrap-proof).  −1 =
    # empty-ROB fallback (lastCommitted).
    rob_squash_rob_idx: int = -1
    rob_squash_boundary_prev: bool = False
    rob_find_req: bool = False
    rob_find_thread: int = 0
    rob_find_seqnum: int = 0
    # Clear can_commit on head entry (non-speculative scheduling, Spec Section 1.5)
    rob_clear_can_commit_req: bool = False
    rob_clear_can_commit_thread: int = 0
    rob_clear_can_commit_seqnum: int = 0
    # Commit-driven per-thread "thread is exiting" flag (Spec Section 1.5/3.5)
    bc_thread_exiting: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rob_read_head_req": bool(self.rob_read_head_req),
            "rob_read_head_thread": self.rob_read_head_thread,
            "rob_retire_req": bool(self.rob_retire_req),
            "rob_retire_thread": self.rob_retire_thread,
            "rob_retire_count": self.rob_retire_count
            & ((1 << P.MaxWidth.bit_length()) - 1),
            "rob_retire_squashed_only": bool(self.rob_retire_squashed_only),
            "rob_squash_req": bool(self.rob_squash_req),
            "rob_squash_seqnum": _u48(self.rob_squash_seqnum),
            "rob_squash_thread": self.rob_squash_thread,
            "rob_squash_rob_idx": int(self.rob_squash_rob_idx),
            "rob_squash_boundary_prev": bool(self.rob_squash_boundary_prev),
            "rob_find_req": bool(self.rob_find_req),
            "rob_find_thread": self.rob_find_thread,
            "rob_find_seqnum": _u48(self.rob_find_seqnum),
            "rob_clear_can_commit_req": bool(self.rob_clear_can_commit_req),
            "rob_clear_can_commit_thread": self.rob_clear_can_commit_thread,
            "rob_clear_can_commit_seqnum": _u48(
                self.rob_clear_can_commit_seqnum
            ),
            "bc_thread_exiting": [bool(v) for v in self.bc_thread_exiting],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CommitToROBReq":
        return cls(
            rob_read_head_req=d.get("rob_read_head_req", False),
            rob_read_head_thread=d.get("rob_read_head_thread", 0),
            rob_retire_req=d.get("rob_retire_req", False),
            rob_retire_thread=d.get("rob_retire_thread", 0),
            rob_retire_count=d.get("rob_retire_count", 0),
            rob_retire_squashed_only=d.get("rob_retire_squashed_only", False),
            rob_squash_req=d.get("rob_squash_req", False),
            rob_squash_seqnum=d.get("rob_squash_seqnum", 0),
            rob_squash_thread=d.get("rob_squash_thread", 0),
            rob_squash_rob_idx=d.get("rob_squash_rob_idx", -1),
            rob_squash_boundary_prev=d.get("rob_squash_boundary_prev", False),
            rob_find_req=d.get("rob_find_req", False),
            rob_find_thread=d.get("rob_find_thread", 0),
            rob_find_seqnum=d.get("rob_find_seqnum", 0),
            rob_clear_can_commit_req=d.get("rob_clear_can_commit_req", False),
            rob_clear_can_commit_thread=d.get(
                "rob_clear_can_commit_thread", 0
            ),
            rob_clear_can_commit_seqnum=d.get(
                "rob_clear_can_commit_seqnum", 0
            ),
            bc_thread_exiting=d.get(
                "bc_thread_exiting", [False] * P.MaxThreads
            ),
        )


# ---------------------------------------------------------------------------
# Split request types — each operation gets its own CalleeIfcCL.
# The original CommitToROBReq mixed read-only polls (rob_read_head,
# rob_find) with state-mutating operations (rob_retire, rob_squash,
# rob_clear_can_commit) in a single dataclass.  This caused read-only
# polls to consume the single _pending_commit_req buffer slot, blocking
# the retire dispatch in the same @update_once cycle.
# ---------------------------------------------------------------------------


@dataclass
class ROBReadHeadReq:
    """Read ROB head entry (combinational, no state mutation)."""

    tid: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"tid": self.tid}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBReadHeadReq":
        return cls(tid=d.get("tid", 0))


@dataclass
class ROBReadHeadResp:
    """Response for rob_read_head."""

    head_inst: "ROBHeadInst" = field(default_factory=lambda: ROBHeadInst())
    head_valid: bool = False
    head_ready: bool = False
    # Multi-normal-commit (plan-set 2026-09-26, Revision 3 HD-4): the
    # N-wide head export — up to commitWidth CONTIGUOUS head entries for
    # the requested thread, each carrying the full ROBHeadInst payload
    # (incl. per-entry robhi_bb_idx).  head_batch_valid[k] marks entries
    # that exist in the ROB window (head+k); Commit applies the batch
    # stop conditions (fault/squash/MCE/BB-boundary) on top.
    head_batch_insts: List["ROBHeadInst"] = field(
        default_factory=lambda: [ROBHeadInst() for _ in range(P.commitWidth)]
    )
    head_batch_valid: List[bool] = field(
        default_factory=lambda: [False] * P.commitWidth
    )
    # Per-thread signals (carried for backward bus)
    head_valid_per_thread: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    head_ready_per_thread: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    free_entries_per_thread: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    is_empty_per_thread: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    entries_changed: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    youngest_seqnum: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    done_squashing_per_thread: List[bool] = field(
        default_factory=lambda: [True] * P.MaxThreads
    )
    # P8 (plan-set 2026-09-25): ROB window state export for the rob_idx-keyed
    # checkpoint tags (ruling D7).  alloc_ptr = tail_ptr (next slot to
    # allocate); gen = 2-bit per-thread window-generation counter.
    alloc_ptr_per_thread: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    gen_per_thread: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    # P7: position-domain window export — the running allocation counter,
    # per-thread partition size, and the last-retired alloc position
    # (empty-ROB boundary fallback).  Commit derives squash-boundary
    # positions from (instr, prev) with these.
    alloc_count_per_thread: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    max_entries_per_thread: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    last_retired_alloc_no_per_thread: List[int] = field(
        default_factory=lambda: [-1] * P.MaxThreads
    )
    can_commit: bool = False
    free_entries: int = 0
    # Find support (combinational lookup by seqnum)
    find_inst: "ROBHeadInst" = field(default_factory=lambda: ROBHeadInst())
    find_req: bool = False
    find_thread: int = 0
    find_seqnum: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "head_inst": self.head_inst.to_dict(),
            "head_valid": bool(self.head_valid),
            "head_ready": bool(self.head_ready),
            "head_batch_insts": [b.to_dict() for b in self.head_batch_insts],
            "head_batch_valid": list(self.head_batch_valid),
            "head_valid_per_thread": list(self.head_valid_per_thread),
            "head_ready_per_thread": list(self.head_ready_per_thread),
            "free_entries_per_thread": list(self.free_entries_per_thread),
            "is_empty_per_thread": list(self.is_empty_per_thread),
            "entries_changed": list(self.entries_changed),
            "youngest_seqnum": [_u48(v) for v in self.youngest_seqnum],
            "done_squashing_per_thread": list(self.done_squashing_per_thread),
            "alloc_ptr_per_thread": list(self.alloc_ptr_per_thread),
            "gen_per_thread": list(self.gen_per_thread),
            "alloc_count_per_thread": list(self.alloc_count_per_thread),
            "max_entries_per_thread": list(self.max_entries_per_thread),
            "last_retired_alloc_no_per_thread": list(
                self.last_retired_alloc_no_per_thread
            ),
            "can_commit": bool(self.can_commit),
            "free_entries": self.free_entries,
            "find_inst": self.find_inst.to_dict(),
            "find_req": bool(self.find_req),
            "find_thread": self.find_thread,
            "find_seqnum": _u48(self.find_seqnum),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBReadHeadResp":
        return cls(
            head_inst=ROBHeadInst.from_dict(
                d.get("head_inst", ROBHeadInst().to_dict())
            ),
            head_valid=d.get("head_valid", False),
            head_ready=d.get("head_ready", False),
            head_batch_insts=[
                ROBHeadInst.from_dict(b)
                for b in d.get(
                    "head_batch_insts",
                    [ROBHeadInst().to_dict() for _ in range(P.commitWidth)],
                )
            ],
            head_batch_valid=d.get(
                "head_batch_valid", [False] * P.commitWidth
            ),
            head_valid_per_thread=d.get(
                "head_valid_per_thread", [False] * P.MaxThreads
            ),
            head_ready_per_thread=d.get(
                "head_ready_per_thread", [False] * P.MaxThreads
            ),
            free_entries_per_thread=d.get(
                "free_entries_per_thread", [0] * P.MaxThreads
            ),
            is_empty_per_thread=d.get(
                "is_empty_per_thread", [False] * P.MaxThreads
            ),
            entries_changed=d.get("entries_changed", [False] * P.MaxThreads),
            youngest_seqnum=d.get("youngest_seqnum", [0] * P.MaxThreads),
            done_squashing_per_thread=d.get(
                "done_squashing_per_thread", [True] * P.MaxThreads
            ),
            alloc_ptr_per_thread=d.get(
                "alloc_ptr_per_thread", [0] * P.MaxThreads
            ),
            gen_per_thread=d.get("gen_per_thread", [0] * P.MaxThreads),
            alloc_count_per_thread=d.get(
                "alloc_count_per_thread", [0] * P.MaxThreads
            ),
            max_entries_per_thread=d.get(
                "max_entries_per_thread", [0] * P.MaxThreads
            ),
            last_retired_alloc_no_per_thread=d.get(
                "last_retired_alloc_no_per_thread", [-1] * P.MaxThreads
            ),
            can_commit=d.get("can_commit", False),
            free_entries=d.get("free_entries", 0),
            find_inst=ROBHeadInst.from_dict(
                d.get("find_inst", ROBHeadInst().to_dict())
            ),
            find_req=d.get("find_req", False),
            find_thread=d.get("find_thread", 0),
            find_seqnum=d.get("find_seqnum", 0),
        )


@dataclass
class ROBRetireReq:
    """Retire (pop) ROB head entry (state mutation)."""

    tid: int = 0
    count: int = 0  # number of entries to retire
    # Squashed-head bulk drain qualifier (commit Step 6): when True, retire
    # ONLY contiguous squashed entries — stop at the first entry with
    # is_squashed=False. Non-squashed can_commit entries are never consumed
    # by the drain.
    squashed_only: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tid": self.tid,
            "count": self.count,
            "squashed_only": bool(self.squashed_only),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBRetireReq":
        return cls(
            tid=d.get("tid", 0),
            count=d.get("count", 0),
            squashed_only=d.get("squashed_only", False),
        )


@dataclass
class ROBFindReq:
    """Find ROB entry (combinational, no state mutation).

    P1 (plan-set 2026-09-05): the identity match key is rob_idx (the ROB
    slot index assigned at insert); seqnum stays populated as a
    diagnostic/trace payload only.
    """

    tid: int = 0
    seqnum: int = 0
    rob_idx: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tid": self.tid,
            "seqnum": _u48(self.seqnum),
            "rob_idx": int(self.rob_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBFindReq":
        return cls(
            tid=d.get("tid", 0),
            seqnum=d.get("seqnum", 0),
            rob_idx=d.get("rob_idx", 0),
        )


@dataclass
class ROBFindResp:
    """Response for rob_find."""

    found: bool = False
    inst: "ROBHeadInst" = field(default_factory=lambda: ROBHeadInst())

    def to_dict(self) -> Dict[str, Any]:
        return {"found": bool(self.found), "inst": self.inst.to_dict()}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBFindResp":
        return cls(
            found=d.get("found", False),
            inst=ROBHeadInst.from_dict(d.get("inst", ROBHeadInst().to_dict())),
        )


@dataclass
class ROBRetireResp:
    """Response for rob_retire."""

    ack: bool = False
    count_actual: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"ack": bool(self.ack), "count_actual": self.count_actual}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBRetireResp":
        return cls(
            ack=d.get("ack", False), count_actual=d.get("count_actual", 0)
        )


@dataclass
class ROBSquashReq:
    """Squash ROB entries (state mutation, multi-cycle walk).

    bc_thread_exiting: when True, squash ALL entries in one cycle
        (walk_count = count) instead of the default SquashWidth.
        Used when a thread is exiting.
    """

    tid: int = 0
    seqnum: int = 0
    bc_thread_exiting: bool = False
    # P7: boundary = (instruction slot, prev-flag).  The ROB derives the
    # boundary's alloc position as pos(instr) − prev (wrap-proof, unlike a
    # pre-decremented index).  -1 = the empty-ROB fallback (lastCommitted).
    rob_squash_rob_idx: int = -1
    rob_squash_boundary_prev: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tid": self.tid,
            "seqnum": _u48(self.seqnum),
            "bc_thread_exiting": bool(self.bc_thread_exiting),
            "rob_squash_rob_idx": int(self.rob_squash_rob_idx),
            "rob_squash_boundary_prev": bool(self.rob_squash_boundary_prev),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBSquashReq":
        return cls(
            tid=d.get("tid", 0),
            seqnum=d.get("seqnum", 0),
            bc_thread_exiting=d.get("bc_thread_exiting", False),
            rob_squash_rob_idx=d.get("rob_squash_rob_idx", -1),
            rob_squash_boundary_prev=d.get("rob_squash_boundary_prev", False),
        )


@dataclass
class ROBSquashResp:
    """Response for rob_squash."""

    ack: bool = False
    done: List[bool] = field(default_factory=lambda: [False] * P.MaxThreads)

    def to_dict(self) -> Dict[str, Any]:
        return {"ack": bool(self.ack), "done": list(self.done)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBSquashResp":
        return cls(
            ack=d.get("ack", False),
            done=d.get("done", [False] * P.MaxThreads),
        )


@dataclass
class ROBClearCanCommitReq:
    """Clear can_commit flag on ROB head (state mutation)."""

    tid: int = 0
    seqnum: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"tid": self.tid, "seqnum": _u48(self.seqnum)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBClearCanCommitReq":
        return cls(tid=d.get("tid", 0), seqnum=d.get("seqnum", 0))


@dataclass
class ROBClearCanCommitResp:
    """Response for rob_clear_can_commit."""

    ack: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {"ack": bool(self.ack)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBClearCanCommitResp":
        return cls(ack=d.get("ack", False))


# ---------------------------------------------------------------------------
# Checkpoint metadata update interfaces (ADR 0005, Spec §1.5).
#
# Rename signals checkpoint save/restore events as metadata updates so the
# ROB can bound the Phase 2 forward-replay range (spec §3.6).  The ROB does
# NOT initiate saves/restores; it consumes them as metadata updates.
# Per ADR 0005 §8, save captures pre-rename state: ckpt_seqnum =
# trigger.seqNum, recorded before the trigger's dest regs are renamed.
# ---------------------------------------------------------------------------


@dataclass
class ROBCkptSaveReq:
    """Rename -> ROB checkpoint save metadata (spec §1.5, ADR 0005).

    On save, the ROB records:
      - ``ckpt_seqnum[tid] = seqnum`` (the trigger instruction's seqNum;
        diagnostic payload since P8)
      - ``ckpt_slot_index[tid] = rob_idx % max_entries`` (SRAM slot where
        the trigger is inserted; diagnostic mirror since P8)
      - ``ckpt_alloc_no[tid] = alloc_no`` and
        ``ckpt_alloc_no_slots[ckpt_id] = alloc_no`` — the trigger's
        allocation position, the functional Phase-2 walk START bound (P7)

    P8 (plan-set 2026-09-25): ``rob_idx`` carries the trigger's assigned
    ROB slot (``rob_insert_resp.rob_idx[ckpt_trigger_offset]``).  The
    previous ``tail_ptr % max_entries`` computation equals the FIRST
    insert's slot, which differs from the trigger's slot whenever the
    trigger sits at a non-zero offset in the rename bundle (ADR 0005 C5
    collects older non-trigger instructions before it).  Rename, holding
    the authoritative insert response, supplies the exact slot.
    """

    tid: int = 0
    seqnum: int = 0
    rob_idx: int = 0
    # P7: the trigger's alloc position (from rob_insert_resp.rob_alloc_no)
    # — the Phase-2 walk START bound.
    alloc_no: int = 0
    # P7: the rename-map checkpoint slot this save lands in (the restore
    # reads the stored position back by slot id).
    ckpt_id: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tid": self.tid,
            "seqnum": _u48(self.seqnum),
            "rob_idx": int(self.rob_idx),
            "alloc_no": int(self.alloc_no),
            "ckpt_id": int(self.ckpt_id),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBCkptSaveReq":
        return cls(
            tid=d.get("tid", 0),
            seqnum=d.get("seqnum", 0),
            rob_idx=d.get("rob_idx", 0),
            alloc_no=d.get("alloc_no", 0),
            ckpt_id=d.get("ckpt_id", 0),
        )


@dataclass
class ROBCkptSaveResp:
    """Response for rob_ckpt_save."""

    ack: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {"ack": bool(self.ack)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBCkptSaveResp":
        return cls(ack=d.get("ack", False))


@dataclass
class ROBCkptRestoreReq:
    """Rename -> ROB checkpoint restore metadata (spec §1.5, ADR 0005).

    On restore, the ROB records:
      - ``ckpt_seqnum[tid] = seqnum`` (the restored checkpoint's seqNum;
        diagnostic payload since P8)
      - the **functional** restore bound ``ckpt_alloc_no[tid]`` — an
        allocation position (P7), taken from the selected checkpoint
        slot's stored trigger position (mispredict path) or derived from
        the ``(rob_idx, rob_idx_prev)`` boundary (trap path), falling back
        to the last-retired position on an empty ROB
      - ``ckpt_slot_index[tid]`` — diagnostic mirror, recomputed as the
        first surviving entry at a position strictly younger than the
        restore bound (the P8 spelling of "first entry with
        ``seqnum > seqnum``" per spec §3.6.1)
    """

    tid: int = 0
    seqnum: int = 0
    # P7: the boundary instruction's UNOFFSET ROB slot + prev flag — the
    # restore's FUNCTIONAL bound (derives restore_pos; recomputes
    # ckpt_alloc_no).  -1 = empty-ROB fallback (lastCommitted).
    rob_idx: int = -1
    rob_idx_prev: bool = False
    # P7: >= 0 selects the restore point = the checkpoint SLOT's stored
    # alloc position (mispredict path; the slot was stored at save time).
    # -1 = use the (rob_idx, rob_idx_prev) boundary form (trap path).
    restore_ckpt_id: int = -1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tid": self.tid,
            "seqnum": _u48(self.seqnum),
            "rob_idx": int(self.rob_idx),
            "rob_idx_prev": bool(self.rob_idx_prev),
            "restore_ckpt_id": int(self.restore_ckpt_id),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBCkptRestoreReq":
        return cls(
            tid=d.get("tid", 0),
            seqnum=d.get("seqnum", 0),
            rob_idx=d.get("rob_idx", -1),
            rob_idx_prev=d.get("rob_idx_prev", False),
            restore_ckpt_id=d.get("restore_ckpt_id", -1),
        )


@dataclass
class ROBCkptRestoreResp:
    """Response for rob_ckpt_restore."""

    ack: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {"ack": bool(self.ack)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBCkptRestoreResp":
        return cls(ack=d.get("ack", False))


@dataclass
class ROBHeadInst:
    """ROB head instruction fields (Section 3.4.15).

    ADR 0005: ``robhi_prev_phys_reg`` removed; ``robhi_allocated_new`` added.
    Commit derives ``prevPhysReg`` from ``arch_map[arch]`` at commit time
    (M6 Option B).
    """

    robhi_seqnum: int = 0
    # P2 (plan-set 2026-09-05): ROB slot index of the head instruction.
    # P1-plumbing completion — the head response is a completion-path
    # message, so it carries rob_idx as the identity key (seqnum stays a
    # diagnostic payload). Commit fires nonSpecInstReady with this value;
    # IQ/LSQ consumers match their entries' rob_idx.
    robhi_rob_idx: int = 0
    # P7: the head's alloc position (pos-domain key for the commit-boundary
    # LQ/SQ pops — commit passes it to commit_stores/commit_loads).
    robhi_alloc_no: int = 0
    robhi_tid: int = 0
    robhi_pc: int = 0
    # --- I6 (plan-set 2026-09-22, Fix 3): `None` = absent ------------------
    # `0` is a LEGAL allocated row index (BasicBlockIdxWidth=8), so it cannot
    # stand for "absent".  `None` is the out-of-band guard (same convention as
    # `bc_commit_bb_idx` in bac_ctrl_ifc.py); it must survive to_dict/from_dict.
    robhi_bb_idx: Optional[int] = (
        None  # Basic block index (bpred training anchor) — added 2026-08-16
    )
    robhi_inst_size: int = 4
    robhi_fault: FaultInfo = field(default_factory=FaultInfo)
    robhi_can_commit: bool = False
    robhi_status: int = 0
    robhi_executed: bool = False
    robhi_num_dests: int = 0
    robhi_flat_dest_reg: List[RegId] = field(
        default_factory=lambda: [RegId()] * P.MaxDestRegs
    )
    robhi_phys_dest_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxDestRegs
    )
    robhi_allocated_new: List[bool] = field(
        default_factory=lambda: [False] * P.MaxDestRegs
    )
    robhi_is_store: bool = False
    # Perf-counter classification fields (plan-set 2026-09-02): commit counts
    # architecturally-executed loads/LR/stores/SC from these flags.
    robhi_is_load: bool = False
    robhi_is_atomic: bool = False
    robhi_is_lr: bool = False
    robhi_is_store_conditional: bool = False
    # COMMIT-S1/S3: dedicated flags replacing the robhi_is_store proxy.
    robhi_strictly_ordered: bool = False
    robhi_serialize_after: bool = False
    robhi_num_misc_dests: int = 0
    robhi_dest_misc_reg_idx: List[int] = field(
        default_factory=lambda: [0] * P.MaxMiscRegs
    )
    robhi_dest_misc_reg_val: List[int] = field(
        default_factory=lambda: [0] * P.MaxMiscRegs
    )
    # D9: renamed fflags dest value (8-bit fcsr composite). ADR 0050: the
    # committed value is read via the arch-map mapped read (no CSRFile
    # commit write).
    robhi_dest_fflags_val: int = 0
    # ADR 0040 §4 (FINAL DESIGN 2026-08-21): the per-CSR trap/return update
    # dict {csr_num: value} carried to the ROB head. For a return-from-trap
    # (mret/sret/mnret) it restores priv/mstatus (Mechanism 1); for an
    # exception/fault it enters M-mode — mcause/mepc/mtval/priv (Mechanism
    # 2, from the shared oldest-non-squashed-fault slot). Commit applies it
    # via csr_file.trap_write(tid, dict) at the §3.6 fault-taken point.
    # None = no per-CSR update (e.g. fetch faults set at ROB insert).
    robhi_trap_prv: Optional[int] = None
    robhi_trap_mstatus: Optional[int] = None
    # V-2.6: the vsetvl writeback pair, flattened from the
    # entry's trap_updates dict (0xC20/0xC21) by the ROB. None =
    # no vl/vtype update (every benign instruction but vsetvl).
    robhi_trap_vl: Optional[int] = None
    robhi_trap_vtype: Optional[int] = None
    robhi_branch_type: int = 0
    robhi_is_uncond: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "robhi_seqnum": _u48(self.robhi_seqnum),
            "robhi_rob_idx": int(self.robhi_rob_idx),
            "robhi_alloc_no": int(self.robhi_alloc_no),
            "robhi_tid": self.robhi_tid,
            "robhi_pc": _u64(self.robhi_pc),
            # `_u8(None)` raises; guard before masking (types.py:35).
            "robhi_bb_idx": (
                None if self.robhi_bb_idx is None else _u8(self.robhi_bb_idx)
            ),
            "robhi_inst_size": _u8(self.robhi_inst_size),
            "robhi_fault": self.robhi_fault.to_dict(),
            "robhi_can_commit": bool(self.robhi_can_commit),
            "robhi_status": self.robhi_status & 0x3,
            "robhi_executed": bool(self.robhi_executed),
            "robhi_num_dests": self.robhi_num_dests,
            "robhi_flat_dest_reg": [
                r.to_dict() for r in self.robhi_flat_dest_reg
            ],
            "robhi_phys_dest_reg": [
                r.to_dict() for r in self.robhi_phys_dest_reg
            ],
            "robhi_allocated_new": [bool(v) for v in self.robhi_allocated_new],
            "robhi_is_store": bool(self.robhi_is_store),
            "robhi_is_load": bool(self.robhi_is_load),
            "robhi_is_atomic": bool(self.robhi_is_atomic),
            "robhi_is_lr": bool(self.robhi_is_lr),
            "robhi_is_store_conditional": bool(
                self.robhi_is_store_conditional
            ),
            "robhi_strictly_ordered": bool(self.robhi_strictly_ordered),
            "robhi_serialize_after": bool(self.robhi_serialize_after),
            "robhi_num_misc_dests": self.robhi_num_misc_dests,
            "robhi_dest_misc_reg_idx": self.robhi_dest_misc_reg_idx,
            "robhi_dest_misc_reg_val": [
                _u64(v) for v in self.robhi_dest_misc_reg_val
            ],
            "robhi_dest_fflags_val": _u64(self.robhi_dest_fflags_val),
            "robhi_branch_type": self.robhi_branch_type & 0x7,
            "robhi_is_uncond": bool(self.robhi_is_uncond),
            "robhi_trap_prv": self.robhi_trap_prv,
            "robhi_trap_mstatus": self.robhi_trap_mstatus,
            "robhi_trap_vl": self.robhi_trap_vl,
            "robhi_trap_vtype": self.robhi_trap_vtype,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBHeadInst":
        return cls(
            robhi_seqnum=d.get("robhi_seqnum", 0),
            robhi_rob_idx=d.get("robhi_rob_idx", 0),
            robhi_alloc_no=d.get("robhi_alloc_no", 0),
            robhi_tid=d.get("robhi_tid", 0),
            robhi_pc=d.get("robhi_pc", 0),
            # I6: an absent index stays `None`; never silently -1 or 0.
            robhi_bb_idx=d.get("robhi_bb_idx", None),
            robhi_inst_size=d.get("robhi_inst_size", 4),
            robhi_fault=FaultInfo.from_dict(
                d.get("robhi_fault", FaultInfo().to_dict())
            ),
            robhi_can_commit=d.get("robhi_can_commit", False),
            robhi_status=d.get("robhi_status", 0),
            robhi_executed=d.get("robhi_executed", False),
            robhi_num_dests=d.get("robhi_num_dests", 0),
            robhi_flat_dest_reg=[
                RegId.from_dict(r)
                for r in d.get(
                    "robhi_flat_dest_reg", [RegId().to_dict()] * P.MaxDestRegs
                )
            ],
            robhi_phys_dest_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "robhi_phys_dest_reg",
                    [PhysRegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            robhi_allocated_new=[
                bool(v)
                for v in d.get(
                    "robhi_allocated_new",
                    [False] * P.MaxDestRegs,
                )
            ],
            robhi_is_store=d.get("robhi_is_store", False),
            robhi_is_load=d.get("robhi_is_load", False),
            robhi_is_atomic=d.get("robhi_is_atomic", False),
            robhi_is_lr=d.get("robhi_is_lr", False),
            robhi_is_store_conditional=d.get(
                "robhi_is_store_conditional", False
            ),
            robhi_strictly_ordered=d.get("robhi_strictly_ordered", False),
            robhi_serialize_after=d.get("robhi_serialize_after", False),
            robhi_num_misc_dests=d.get("robhi_num_misc_dests", 0),
            robhi_dest_misc_reg_idx=d.get(
                "robhi_dest_misc_reg_idx", [0] * P.MaxMiscRegs
            ),
            robhi_dest_misc_reg_val=d.get(
                "robhi_dest_misc_reg_val", [0] * P.MaxMiscRegs
            ),
            robhi_dest_fflags_val=d.get("robhi_dest_fflags_val", 0),
            robhi_branch_type=d.get("robhi_branch_type", 0),
            robhi_is_uncond=d.get("robhi_is_uncond", False),
            robhi_trap_prv=d.get("robhi_trap_prv", None),
            robhi_trap_mstatus=d.get("robhi_trap_mstatus", None),
            robhi_trap_vl=d.get("robhi_trap_vl", None),
            robhi_trap_vtype=d.get("robhi_trap_vtype", None),
        )


@dataclass
class ROBToCommitResp:
    """ROB → Commit response (ROB_Block_Spec Section 1.6).

    Head read and find responses are combinational. Retire and squash
    acknowledgements are asserted in the request cycle (squash completion
    is multi-cycle, Section 3.5). Per-thread signals drive the backward bus.
    """

    rob_head_inst: ROBHeadInst = field(default_factory=ROBHeadInst)
    rob_head_ready: bool = False
    rob_head_valid: bool = False
    rob_retire_ack: bool = False
    rob_retire_count_actual: int = 0
    rob_squash_ack: bool = False
    rob_find_inst: ROBHeadInst = field(default_factory=ROBHeadInst)
    rob_can_commit: bool = False
    rob_free_entries: int = 0
    # Per-thread signals (ROB_Block_Spec Section 1.6, O3_Control_Spec Section 2.4)
    rob_head_valid_per_thread: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    rob_head_ready_per_thread: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    rob_squash_done: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    rob_free_entries_per_thread: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    rob_is_empty_per_thread: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    rob_entries_changed: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    rob_youngest_seqnum: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    # P8 (plan-set 2026-09-25, ruling D7): ROB window state export (see
    # ROBReadHeadResp.alloc_ptr_per_thread / gen_per_thread).
    rob_alloc_ptr_per_thread: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    rob_gen_per_thread: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    # P7: position-domain window export (mirror of ROBReadHeadResp).
    rob_alloc_count_per_thread: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    rob_max_entries_per_thread: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    rob_last_retired_alloc_no_per_thread: List[int] = field(
        default_factory=lambda: [-1] * P.MaxThreads
    )
    rob_clear_can_commit_ack: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rob_head_inst": self.rob_head_inst.to_dict(),
            "rob_head_ready": bool(self.rob_head_ready),
            "rob_head_valid": bool(self.rob_head_valid),
            "rob_retire_ack": bool(self.rob_retire_ack),
            "rob_retire_count_actual": self.rob_retire_count_actual,
            "rob_squash_ack": bool(self.rob_squash_ack),
            "rob_find_inst": self.rob_find_inst.to_dict(),
            "rob_can_commit": bool(self.rob_can_commit),
            "rob_free_entries": self.rob_free_entries,
            "rob_head_valid_per_thread": list(self.rob_head_valid_per_thread),
            "rob_head_ready_per_thread": list(self.rob_head_ready_per_thread),
            "rob_squash_done": list(self.rob_squash_done),
            "rob_free_entries_per_thread": list(
                self.rob_free_entries_per_thread
            ),
            "rob_is_empty_per_thread": list(self.rob_is_empty_per_thread),
            "rob_entries_changed": list(self.rob_entries_changed),
            "rob_youngest_seqnum": [_u48(v) for v in self.rob_youngest_seqnum],
            "rob_alloc_ptr_per_thread": list(self.rob_alloc_ptr_per_thread),
            "rob_gen_per_thread": list(self.rob_gen_per_thread),
            "rob_alloc_count_per_thread": list(
                self.rob_alloc_count_per_thread
            ),
            "rob_max_entries_per_thread": list(
                self.rob_max_entries_per_thread
            ),
            "rob_last_retired_alloc_no_per_thread": list(
                self.rob_last_retired_alloc_no_per_thread
            ),
            "rob_clear_can_commit_ack": bool(self.rob_clear_can_commit_ack),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBToCommitResp":
        return cls(
            rob_head_inst=ROBHeadInst.from_dict(
                d.get("rob_head_inst", ROBHeadInst().to_dict())
            ),
            rob_head_ready=d.get("rob_head_ready", False),
            rob_head_valid=d.get("rob_head_valid", False),
            rob_retire_ack=d.get("rob_retire_ack", False),
            rob_retire_count_actual=d.get("rob_retire_count_actual", 0),
            rob_squash_ack=d.get("rob_squash_ack", False),
            rob_find_inst=ROBHeadInst.from_dict(
                d.get("rob_find_inst", ROBHeadInst().to_dict())
            ),
            rob_can_commit=d.get("rob_can_commit", False),
            rob_free_entries=d.get("rob_free_entries", 0),
            rob_head_valid_per_thread=d.get(
                "rob_head_valid_per_thread",
                [False] * P.MaxThreads,
            ),
            rob_head_ready_per_thread=d.get(
                "rob_head_ready_per_thread",
                [False] * P.MaxThreads,
            ),
            rob_squash_done=d.get("rob_squash_done", [False] * P.MaxThreads),
            rob_free_entries_per_thread=d.get(
                "rob_free_entries_per_thread", [0] * P.MaxThreads
            ),
            rob_is_empty_per_thread=d.get(
                "rob_is_empty_per_thread",
                [False] * P.MaxThreads,
            ),
            rob_entries_changed=d.get(
                "rob_entries_changed", [False] * P.MaxThreads
            ),
            rob_youngest_seqnum=d.get(
                "rob_youngest_seqnum", [0] * P.MaxThreads
            ),
            rob_alloc_ptr_per_thread=d.get(
                "rob_alloc_ptr_per_thread", [0] * P.MaxThreads
            ),
            rob_gen_per_thread=d.get(
                "rob_gen_per_thread", [0] * P.MaxThreads
            ),
            rob_alloc_count_per_thread=d.get(
                "rob_alloc_count_per_thread", [0] * P.MaxThreads
            ),
            rob_max_entries_per_thread=d.get(
                "rob_max_entries_per_thread", [0] * P.MaxThreads
            ),
            rob_last_retired_alloc_no_per_thread=d.get(
                "rob_last_retired_alloc_no_per_thread", [-1] * P.MaxThreads
            ),
            rob_clear_can_commit_ack=d.get("rob_clear_can_commit_ack", False),
        )


# ---------------------------------------------------------------------------
# SRE payloads -- ADR 0034 §2/§6 rob_sre_query + IQ shadow contract
# ---------------------------------------------------------------------------


@dataclass
class SreQueryEntry:
    """One SRE as exported by ``rob_sre_query`` (per-thread row entry).

    ``boundary`` mirrors ``boundary_pos`` (the seqnum-era name kept for
    the consumers that still read it).
    """

    state: int = 0
    boundary: int = 0
    boundary_pos: int = 0


@dataclass
class SreThreadShadow:
    """Per-thread ``rob_sre_query`` return: the SRE row plus the
    thread's position meta (alloc counter / tail / ring size)."""

    # 4 = the ROB's cfg_num_sres (rob_sre_query builds a row of
    # exactly cfg_num_sres entries; every construct site in the
    # tree uses the default 4).
    sres: List[Optional[SreQueryEntry]] = field(
        default_factory=lambda: [SreQueryEntry() for _ in range(4)]
    )
    alloc_count: int = 0
    tail_ptr: int = 0
    max_entries: int = 0
