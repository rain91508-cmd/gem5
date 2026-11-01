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
class CommitInfo:
    """Per-thread commit information (Spec Change 6)."""

    squash: bool = False
    pc: int = 0
    mispredictInst: Optional["BcMispredictInst"] = None
    doneSeqNum: int = 0
    branchTaken: bool = False
    interruptPending: bool = False
    clearInterrupt: bool = False
    trapPending: bool = False
    # Q12 (plan-set 2026-10-31; ICache_Block_Spec §3.8/§5.6): the fence.i
    # flush raise.  Set by Commit for exactly one beat when the fence.i
    # (serialize-after) squash fires — the squashAfter Phase-2 redirect —
    # and consumed by Fetch, which forwards one FLUSH_INVALIDATE_ALL
    # request on `icache_flush`.  Fire-and-forget: no ack, no stall.
    # Replaces the ADR-0052 D10 deleted store-gated raise: a retiring
    # store sets nothing here (D10 Ruling 2 — the store-gated driver is
    # over-specification and must not return).
    icacheFlush: bool = False
    # ADR-0048 §1.7: the branch RESOLVE event — one per resolved branch, correct
    # included, and the ONLY predictor-training trigger in v2.  Born in Commit
    # (which joins the ROB by direct rob_idx index), consumed by BAC's resolve
    # leg.  None = no branch resolved this cycle, or the resolve was suppressed
    # because this cycle publishes a squash/trap (ADR-0048 R5: Commit is the
    # only legitimate drop site).
    resolve: Optional["BranchResolve"] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "squash": bool(self.squash),
            "pc": _u64(self.pc),
            "mispredictInst": (
                self.mispredictInst.to_dict()
                if self.mispredictInst is not None
                else None
            ),
            "doneSeqNum": _u48(self.doneSeqNum),
            "branchTaken": bool(self.branchTaken),
            "interruptPending": bool(self.interruptPending),
            "clearInterrupt": bool(self.clearInterrupt),
            "trapPending": bool(self.trapPending),
            "icacheFlush": bool(self.icacheFlush),
            "resolve": (
                self.resolve.to_dict() if self.resolve is not None else None
            ),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CommitInfo":
        mi = d.get("mispredictInst")
        rv = d.get("resolve")
        return cls(
            squash=d.get("squash", False),
            pc=d.get("pc", 0),
            mispredictInst=(
                BcMispredictInst.from_dict(mi) if mi is not None else None
            ),
            doneSeqNum=d.get("doneSeqNum", 0),
            branchTaken=d.get("branchTaken", False),
            interruptPending=d.get("interruptPending", False),
            clearInterrupt=d.get("clearInterrupt", False),
            trapPending=d.get("trapPending", False),
            icacheFlush=d.get("icacheFlush", False),
            resolve=(
                BranchResolve.from_dict(rv) if rv is not None else None
            ),
        )


@dataclass
class BcMispredictInst:
    """Mispredicted instruction metadata (Section 3.4.6)."""

    bc_misp_inst_seqnum: int = 0
    bc_misp_inst_tid: int = 0
    bc_misp_inst_pc: int = 0
    bc_misp_inst_branch_type: int = 0
    bc_misp_inst_is_uncond: bool = False
    # Plan-set 2026-08-31 R2 (Q3 training fix): true instruction size
    # (bytes: 2 for a compressed c.j / c.beqz, 4 for base) of the
    # mispredicted branch, so the commit-origin corrective BTB update can
    # train a 2-byte branch with the BTB's 0=2-byte inst_size encoding
    # instead of the stale predict-time default (1=4-byte).
    bc_misp_inst_size: int = 4

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bc_misp_inst_seqnum": _u48(self.bc_misp_inst_seqnum),
            "bc_misp_inst_tid": self.bc_misp_inst_tid,
            "bc_misp_inst_pc": _u64(self.bc_misp_inst_pc),
            "bc_misp_inst_branch_type": self.bc_misp_inst_branch_type & 0x7,
            "bc_misp_inst_is_uncond": bool(self.bc_misp_inst_is_uncond),
            "bc_misp_inst_size": _u8(self.bc_misp_inst_size),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BcMispredictInst":
        return cls(
            bc_misp_inst_seqnum=d.get("bc_misp_inst_seqnum", 0),
            bc_misp_inst_tid=d.get("bc_misp_inst_tid", 0),
            bc_misp_inst_pc=d.get("bc_misp_inst_pc", 0),
            bc_misp_inst_branch_type=d.get("bc_misp_inst_branch_type", 0),
            bc_misp_inst_is_uncond=d.get("bc_misp_inst_is_uncond", False),
            bc_misp_inst_size=d.get("bc_misp_inst_size", 4),
        )


@dataclass
class BranchResolve:
    """ADR-0048 §1.7: a branch RESOLVE — the sole predictor-training event.

    Carries the RESOLVED outcome, not the prediction: the BPU holds what it
    predicted in the row named by ``bc_resolve_bb_idx``, and putting a second
    copy of ``pred_taken``/``pred_target`` on the wire re-creates the
    ``pred == 0`` sentinel ambiguity ADR-0042/0047 exist to prevent.

    Identity is the ADR-0009 ``(rob_idx, gen)`` tag.  **No seqnum field
    exists**: the seqnum-removal program's result is "zero seqnum reads", and
    seqnum is diagnostic payload.  A seqnum-compare validity check was drafted
    for the ROB join and withdrawn for that reason.
    """

    bc_resolve_valid: bool = False
    bc_resolve_tid: int = 0
    bc_resolve_rob_idx: int = 0
    bc_resolve_gen: int = 0  # 2-bit window-generation (ADR-0009)
    bc_resolve_bb_idx: int = 0  # MANDATORY row anchor; no anchor-less mode
    bc_resolve_pc: int = 0
    # 0/1 ENUM per BPredUnit v2 §1.2/§3.5 ("inst_size is the 0/1 enum
    # everywhere ... there is no raw-byte-size alternative"): 0 = 2 bytes RVC,
    # 1 = 4 bytes.  Converted to BYTES by the single producer (Commit), because
    # the backend's BcMispredictInst.bc_misp_inst_size is a raw byte count —
    # this record is a frontend event, so it carries the enum.
    bc_resolve_inst_size: int = 1
    bc_resolve_taken: bool = False  # actual direction at resolution
    bc_resolve_target: int = 0  # actual target at resolution
    bc_resolve_branch_type: int = 0  # BranchType enum (3 bits)
    bc_resolve_is_call: bool = False
    bc_resolve_is_uncond: bool = False
    # Selects the corrective that FOLLOWS (squash + re-application).  Training
    # does not read it: ADR-0048 §3's predicate is residency, not correctness.
    bc_resolve_mispredict: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bc_resolve_valid": bool(self.bc_resolve_valid),
            "bc_resolve_tid": self.bc_resolve_tid,
            "bc_resolve_rob_idx": self.bc_resolve_rob_idx,
            "bc_resolve_gen": self.bc_resolve_gen & 0x3,
            "bc_resolve_bb_idx": _u8(self.bc_resolve_bb_idx),
            "bc_resolve_pc": _u64(self.bc_resolve_pc),
            "bc_resolve_inst_size": self.bc_resolve_inst_size & 0x1,
            "bc_resolve_taken": bool(self.bc_resolve_taken),
            "bc_resolve_target": _u64(self.bc_resolve_target),
            "bc_resolve_branch_type": self.bc_resolve_branch_type & 0x7,
            "bc_resolve_is_call": bool(self.bc_resolve_is_call),
            "bc_resolve_is_uncond": bool(self.bc_resolve_is_uncond),
            "bc_resolve_mispredict": bool(self.bc_resolve_mispredict),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BranchResolve":
        return cls(
            bc_resolve_valid=d.get("bc_resolve_valid", False),
            bc_resolve_tid=d.get("bc_resolve_tid", 0),
            bc_resolve_rob_idx=d.get("bc_resolve_rob_idx", 0),
            bc_resolve_gen=d.get("bc_resolve_gen", 0),
            bc_resolve_bb_idx=d.get("bc_resolve_bb_idx", 0),
            bc_resolve_pc=d.get("bc_resolve_pc", 0),
            bc_resolve_inst_size=d.get("bc_resolve_inst_size", 1),
            bc_resolve_taken=d.get("bc_resolve_taken", False),
            bc_resolve_target=d.get("bc_resolve_target", 0),
            bc_resolve_branch_type=d.get("bc_resolve_branch_type", 0),
            bc_resolve_is_call=d.get("bc_resolve_is_call", False),
            bc_resolve_is_uncond=d.get("bc_resolve_is_uncond", False),
            bc_resolve_mispredict=d.get("bc_resolve_mispredict", False),
        )


@dataclass
class BcSquashInst:
    """Squashed instruction metadata (Section 3.4.6)."""

    bc_sq_inst_seqnum: int = 0
    bc_sq_inst_tid: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bc_sq_inst_seqnum": _u48(self.bc_sq_inst_seqnum),
            "bc_sq_inst_tid": self.bc_sq_inst_tid,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BcSquashInst":
        return cls(
            bc_sq_inst_seqnum=d.get("bc_sq_inst_seqnum", 0),
            bc_sq_inst_tid=d.get("bc_sq_inst_tid", 0),
        )


@dataclass
class BcStrictlyOrderedLoad:
    """Strictly ordered load metadata (Section 3.4.6)."""

    bc_sol_inst_seqnum: int = 0
    bc_sol_inst_tid: int = 0
    bc_sol_inst_pc: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bc_sol_inst_seqnum": _u48(self.bc_sol_inst_seqnum),
            "bc_sol_inst_tid": self.bc_sol_inst_tid,
            "bc_sol_inst_pc": _u64(self.bc_sol_inst_pc),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BcStrictlyOrderedLoad":
        return cls(
            bc_sol_inst_seqnum=d.get("bc_sol_inst_seqnum", 0),
            bc_sol_inst_tid=d.get("bc_sol_inst_tid", 0),
            bc_sol_inst_pc=d.get("bc_sol_inst_pc", 0),
        )


@dataclass
class BackwardCtrlBus:
    """All backward control bus signals from Section 3.2.1.

    Spec Change 6: Backward bus restructured.
    - Per-thread structs: commit_info[tid] (CommitInfo).
    - Decode squash is driven by internal decode_squash_to_fetch interface,
      not via backward_ctrl.
    (stalls_drain removed 2026-10-01 dead-interface sweep: no writer existed
    anywhere in the model; see LSQ_Block_Spec.md §1.3.)
    """

    # --- Restructured per-thread structs (Spec Change 6) ---
    commit_info: List[CommitInfo] = field(
        default_factory=lambda: [CommitInfo() for _ in range(P.MaxThreads)]
    )

    # --- Kept fields (used by other stages) ---
    # ADR 0004 (o3_core): bc_bb_idx carries BAC's per-thread buffer index
    # (default 0). Frontend derives its internal BACBackwardCtrlBus from this
    # field + Decode BPU correction. Supersedes the separate
    # BACBackwardCtrlBus.bc_bb_idx external input pattern.
    bc_bb_idx: List[int] = field(default_factory=lambda: [0] * P.MaxThreads)
    bc_commit_bb_idx: List[int] = field(
        default_factory=lambda: [None] * P.MaxThreads
    )
    bc_rename_block: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_rename_unblock: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_rename_squash: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    # Distinguishes a trap/fault squash from a branch-mispredict squash.
    # When True, rename restores spec_map from arch_map (precise
    # architectural state) instead of from a checkpoint, because
    # instructions after the checkpoint may have committed and their
    # mappings must be preserved.
    bc_trap_squash: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_rename_commit_seqnum: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_rename_squash_seqnum: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    # P8 (plan-set 2026-09-25, ruling D7): rob_idx-keyed checkpoint restore.
    # bc_rename_squash_rob_idx: boundary rob_idx B for the restore CAM
    #   (raw unnormalized value; the CAM's (A - B) mod maxE arithmetic is
    #   invariant to B + k*maxE).  Valid only on cycles where
    #   bc_rename_squash[tid] is True.
    # bc_rob_alloc_ptr / bc_rob_gen: the ROB's per-thread alloc pointer
    #   (tail_ptr) and 2-bit window-generation counter, exported EVERY
    #   cycle (commit reads them from rob_read_head) so Rename can rank
    #   checkpoint tags by extended distance and stamp gen-at-save.
    bc_rename_squash_rob_idx: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    # P7: UNOFFSET boundary instruction slot + "boundary = instr − 1" flag.
    # bc_rename_squash_rob_idx is pre-decremented and uses −1 as the
    # empty-ROB sentinel, which collides with a slot-0 wrap; these two carry
    # the raw form so the ROB can derive a wrap-proof boundary position.
    # Valid on cycles where bc_rename_squash[tid] is True.
    bc_rename_squash_instr_rob_idx: List[int] = field(
        default_factory=lambda: [-1] * P.MaxThreads
    )
    bc_rename_squash_boundary_prev: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    # P7: computed boundary ALLOC POSITION (the functional replacement for
    # bc_rename_squash_seqnum in downstream range checks).  -1 = the
    # empty-ROB fallback (last-retired position sentinel at reset).
    bc_rename_squash_pos: List[int] = field(
        default_factory=lambda: [-1] * P.MaxThreads
    )
    # P2 (plan-set 2026-09-29, ruling D3): the ROB's tail position at squash
    # time — the walk's own upper bound (the walk kills everything in
    # (boundary_pos, tail_pos]).  Fan-out at squash initiation so FUPool/WB
    # can mark every pre-squash in-flight bundle REGARDLESS of IQ residency
    # (replaces the IQ-residency-derived max snapshot).  -1 = the empty-ROB
    # fallback (no bound).
    bc_rename_squash_tail_pos: List[int] = field(
        default_factory=lambda: [-1] * P.MaxThreads
    )
    bc_rob_alloc_ptr: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_rob_gen: List[int] = field(default_factory=lambda: [0] * P.MaxThreads)
    bc_rename_rob_squashing: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_free_iq_entries: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_iq_dispatched: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_used_iq: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_free_lq_entries: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_free_sq_entries: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_used_lsq: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_dispatched_to_lq: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_dispatched_to_sq: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_free_rob_entries: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_rob_empty: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_used_rob: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_serialize_after_active: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    # The serialize-after (fence.i / CSR / sfence) squash commit is driving.
    # A LEVEL, not an event: high in every cycle Commit's per-thread FSM sits
    # in `CommitStatus.SquashAfterPending` (Commit's Phase 2 fires the
    # redirect in the same cycle), low otherwise.  BAC consumes it as the
    # permission to flush the BTB at the redirect, so the flush needs no
    # event ordering of its own: the level is high exactly when
    # `commit_info[tid].squash` is the serialize-after redirect.
    # (bc_serialize_after_active above is a separate, dead field — do not
    # merge them.)
    bc_serialize_after_squash: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_iew_block: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_iew_unblock: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_iew_squash: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_iew_rob_squashing: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_iew_has_stores_to_wb: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_non_spec_seqnum: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_strictly_ordered_load: List[BcStrictlyOrderedLoad] = field(
        default_factory=lambda: [
            BcStrictlyOrderedLoad() for _ in range(P.MaxThreads)
        ]
    )
    bc_strictly_ordered: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_iq_count: List[int] = field(default_factory=lambda: [0] * P.MaxThreads)
    bc_ldstq_count: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    dr_stall_cause: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "commit_info": [ci.to_dict() for ci in self.commit_info],
            "bc_bb_idx": [_u8(v) for v in self.bc_bb_idx],
            "bc_commit_bb_idx": [
                _u8(v) if v is not None else None
                for v in self.bc_commit_bb_idx
            ],
            "bc_rename_block": list(self.bc_rename_block),
            "bc_rename_unblock": list(self.bc_rename_unblock),
            "bc_rename_squash": list(self.bc_rename_squash),
            "bc_trap_squash": list(self.bc_trap_squash),
            "bc_rename_commit_seqnum": [
                _u48(v) for v in self.bc_rename_commit_seqnum
            ],
            "bc_rename_squash_seqnum": [
                _u48(v) for v in self.bc_rename_squash_seqnum
            ],
            "bc_rename_squash_rob_idx": list(self.bc_rename_squash_rob_idx),
            "bc_rename_squash_instr_rob_idx": list(
                self.bc_rename_squash_instr_rob_idx
            ),
            "bc_rename_squash_boundary_prev": list(
                self.bc_rename_squash_boundary_prev
            ),
            "bc_rename_squash_pos": list(self.bc_rename_squash_pos),
            "bc_rename_squash_tail_pos": list(
                self.bc_rename_squash_tail_pos
            ),
            "bc_rob_alloc_ptr": list(self.bc_rob_alloc_ptr),
            "bc_rob_gen": list(self.bc_rob_gen),
            "bc_rename_rob_squashing": list(self.bc_rename_rob_squashing),
            "bc_free_iq_entries": list(self.bc_free_iq_entries),
            "bc_iq_dispatched": list(self.bc_iq_dispatched),
            "bc_used_iq": list(self.bc_used_iq),
            "bc_free_lq_entries": list(self.bc_free_lq_entries),
            "bc_free_sq_entries": list(self.bc_free_sq_entries),
            "bc_used_lsq": list(self.bc_used_lsq),
            "bc_dispatched_to_lq": list(self.bc_dispatched_to_lq),
            "bc_dispatched_to_sq": list(self.bc_dispatched_to_sq),
            "bc_free_rob_entries": list(self.bc_free_rob_entries),
            "bc_rob_empty": list(self.bc_rob_empty),
            "bc_used_rob": list(self.bc_used_rob),
            "bc_serialize_after_active": list(self.bc_serialize_after_active),
            "bc_serialize_after_squash": list(self.bc_serialize_after_squash),
            "bc_iew_block": list(self.bc_iew_block),
            "bc_iew_unblock": list(self.bc_iew_unblock),
            "bc_iew_squash": list(self.bc_iew_squash),
            "bc_iew_rob_squashing": list(self.bc_iew_rob_squashing),
            "bc_iew_has_stores_to_wb": list(self.bc_iew_has_stores_to_wb),
            "bc_non_spec_seqnum": [_u48(v) for v in self.bc_non_spec_seqnum],
            "bc_strictly_ordered_load": [
                inst.to_dict() for inst in self.bc_strictly_ordered_load
            ],
            "bc_strictly_ordered": list(self.bc_strictly_ordered),
            "bc_iq_count": list(self.bc_iq_count),
            "bc_ldstq_count": list(self.bc_ldstq_count),
            "dr_stall_cause": list(self.dr_stall_cause),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BackwardCtrlBus":
        return cls(
            commit_info=[
                CommitInfo.from_dict(x)
                for x in d.get(
                    "commit_info",
                    [CommitInfo().to_dict() for _ in range(P.MaxThreads)],
                )
            ],
            bc_bb_idx=d.get("bc_bb_idx", [0] * P.MaxThreads),
            bc_commit_bb_idx=d.get("bc_commit_bb_idx", [None] * P.MaxThreads),
            bc_rename_block=d.get("bc_rename_block", [False] * P.MaxThreads),
            bc_rename_unblock=d.get(
                "bc_rename_unblock", [False] * P.MaxThreads
            ),
            bc_rename_squash=d.get("bc_rename_squash", [False] * P.MaxThreads),
            bc_trap_squash=d.get("bc_trap_squash", [False] * P.MaxThreads),
            bc_rename_commit_seqnum=d.get(
                "bc_rename_commit_seqnum", [0] * P.MaxThreads
            ),
            bc_rename_squash_seqnum=d.get(
                "bc_rename_squash_seqnum", [0] * P.MaxThreads
            ),
            bc_rename_squash_rob_idx=d.get(
                "bc_rename_squash_rob_idx", [0] * P.MaxThreads
            ),
            bc_rename_squash_instr_rob_idx=d.get(
                "bc_rename_squash_instr_rob_idx", [-1] * P.MaxThreads
            ),
            bc_rename_squash_boundary_prev=d.get(
                "bc_rename_squash_boundary_prev", [False] * P.MaxThreads
            ),
            bc_rename_squash_pos=d.get(
                "bc_rename_squash_pos", [-1] * P.MaxThreads
            ),
            bc_rename_squash_tail_pos=d.get(
                "bc_rename_squash_tail_pos", [-1] * P.MaxThreads
            ),
            bc_rob_alloc_ptr=d.get("bc_rob_alloc_ptr", [0] * P.MaxThreads),
            bc_rob_gen=d.get("bc_rob_gen", [0] * P.MaxThreads),
            bc_rename_rob_squashing=d.get(
                "bc_rename_rob_squashing", [False] * P.MaxThreads
            ),
            bc_free_iq_entries=d.get("bc_free_iq_entries", [0] * P.MaxThreads),
            bc_iq_dispatched=d.get("bc_iq_dispatched", [0] * P.MaxThreads),
            bc_used_iq=d.get("bc_used_iq", [False] * P.MaxThreads),
            bc_free_lq_entries=d.get("bc_free_lq_entries", [0] * P.MaxThreads),
            bc_free_sq_entries=d.get("bc_free_sq_entries", [0] * P.MaxThreads),
            bc_used_lsq=d.get("bc_used_lsq", [False] * P.MaxThreads),
            bc_dispatched_to_lq=d.get(
                "bc_dispatched_to_lq", [0] * P.MaxThreads
            ),
            bc_dispatched_to_sq=d.get(
                "bc_dispatched_to_sq", [0] * P.MaxThreads
            ),
            bc_free_rob_entries=d.get(
                "bc_free_rob_entries", [0] * P.MaxThreads
            ),
            bc_rob_empty=d.get("bc_rob_empty", [False] * P.MaxThreads),
            bc_used_rob=d.get("bc_used_rob", [False] * P.MaxThreads),
            bc_serialize_after_active=d.get(
                "bc_serialize_after_active", [False] * P.MaxThreads
            ),
            bc_serialize_after_squash=d.get(
                "bc_serialize_after_squash", [False] * P.MaxThreads
            ),
            bc_iew_block=d.get("bc_iew_block", [False] * P.MaxThreads),
            bc_iew_unblock=d.get("bc_iew_unblock", [False] * P.MaxThreads),
            bc_iew_squash=d.get("bc_iew_squash", [False] * P.MaxThreads),
            bc_iew_rob_squashing=d.get(
                "bc_iew_rob_squashing", [False] * P.MaxThreads
            ),
            bc_iew_has_stores_to_wb=d.get(
                "bc_iew_has_stores_to_wb", [False] * P.MaxThreads
            ),
            bc_non_spec_seqnum=d.get("bc_non_spec_seqnum", [0] * P.MaxThreads),
            bc_strictly_ordered_load=[
                BcStrictlyOrderedLoad.from_dict(x)
                for x in d.get(
                    "bc_strictly_ordered_load",
                    [
                        BcStrictlyOrderedLoad().to_dict()
                        for _ in range(P.MaxThreads)
                    ],
                )
            ],
            bc_strictly_ordered=d.get(
                "bc_strictly_ordered", [False] * P.MaxThreads
            ),
            bc_iq_count=d.get("bc_iq_count", [0] * P.MaxThreads),
            bc_ldstq_count=d.get("bc_ldstq_count", [0] * P.MaxThreads),
            dr_stall_cause=d.get("dr_stall_cause", [0] * P.MaxThreads),
        )
