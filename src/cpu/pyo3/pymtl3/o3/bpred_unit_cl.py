"""BPredUnitCL — Branch Predictor Unit orchestrator (CL implementation).

Spec reference: BPredUnit Block Spec Sections 2.3–2.5

Orchestrates BTB, RAS, conditional predictor, and indirect predictor
sub-components to provide a unified branch prediction interface.
"""

from enum import IntEnum

from pymtl3 import *

from .bimodal_cl import BimodalCL
from .btb_cl import BTBCL
from .gshare_cl import (
    GshareCL,
    VandPairTag,
)
from .indirect_pred_cl import SimpleIndirectPredictorCL
from .interfaces.bpu_btb_ifc import (
    BTBAccessReq,
    BTBAccessResp,
    BTBUpdateReq,
)
from .interfaces.bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredSquashToReq,
    CPredTrainReq,
    CPredUpdateHistReq,
)
from .interfaces.bpu_ipred_ifc import (
    IPredCommitReq,
    IPredCorrectReq,
    IPredLookupReq,
    IPredLookupResp,
    IPredSpecUpdateReq,
    IPredSquashToReq,
)
from .interfaces.bpu_predict_ifc import (
    BPUPredictReq,
    BPUPredictResp,
)
from .interfaces.bpu_ras_ifc import (
    RASCommitReq,
    RASPopReq,
    RASPopResp,
    RASPushReq,
    RASSquashToReq,
)
from .interfaces.bpu_squash_ifc import (
    BPUSquashReq,
    BPUSquashResp,
)
from .interfaces.bpu_update_ifc import BPUUpdateReq
from .interfaces.types import _u64
from .ras_cl import RASCL
from .storage_manager_cl import StorageManager
from .tage_cl import TAGECL


# BranchType enum
class BranchType(IntEnum):
    NoBranch = 0
    Return = 1
    CallDirect = 2
    CallIndirect = 3
    DirectCond = 4
    DirectUncond = 5
    IndirectCond = 6
    IndirectUncond = 7


# TargetProvider enum
class TargetProvider(IntEnum):
    NoTarget = 0
    BTB = 1
    RAS = 2
    Indirect = 3


class _AttrDict(dict):
    """Dict subclass allowing attribute-style access (entry.key) and dict access."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name)

    def __setattr__(self, name, value):
        self[name] = value


def _last2byte_key(pc, inst_size):
    """ADR0018 last-2-byte training key: I = (pc + inst_size - 1) & ~1.

    inst_size: accepts BOTH the BTB 0/1 convention (1 = 32-bit/4 bytes,
    0 = 16-bit/2 bytes) AND the raw byte size (4 or 2).  The gshare
    direction predictor is indexed/trained at this key (P1 mechanism #2);
    predict-time (BAC scan, BTB install/lookup, end_pc/exit detection) stays
    at the branch start.
    """
    if inst_size == 1:
        sz = 4
    elif inst_size == 0:
        sz = 2
    else:
        sz = inst_size  # raw byte size
    return (pc + sz - 1) & ~1


def _make_hist_entry():
    """Factory for a default PredictorHistory entry.

    Spec reference: BPredUnit Block Spec Section 2.2 — PredictorHistory entry.
    Core 7 fields: type, call, uncond, mispredict, condBbIdx, rasBbIdx, indBbIdx.
    Pragmatic additions for training: pc, target, actuallyTaken, seqnum.
    Note: seqnum is populated from the ROB at commit time, not at predict time.
    In the new scheme, bb_idx replaces seqnum for BPU-internal tracking
    (squash, checkpoint access). done_seqnum in BPUUpdateReq remains for
    the commit walk boundary.

    P3 record-all-idxs (plan-set 2026-08-21, user-grilled): condBbIdx/rasBbIdx/
    indBbIdx ALWAYS carry each predictor's CURRENT checkpoint head at entry
    allocation — the branch's own new idx when it allocated that predictor,
    otherwise an inherited idx (the newest allocating branch at-or-before).
    INVALID (-1) only when that predictor's checkpoint SM was EMPTY at alloc.
    The raw rasOwnAlloc/indOwnAlloc flags preserve "this branch allocated its
    OWN RAS/iPred checkpoint" so the commit-walk release and corrective gates
    keep firing exactly once per owned row (inherited idxs never release).
    """
    return _AttrDict(
        valid=False,
        type=BranchType.NoBranch,
        call=False,
        uncond=False,
        mispredict=False,
        # Part 1 (-v- suite cpred leak, 2026-08-25): marks a hist entry that
        # was CORRECTED by an (oldest) mispredict squash as an implicit
        # end-of-block. A corrective-squash boundary (the mispredicted branch)
        # truncates every younger entry, so it becomes the effective terminal
        # of its own block; the _do_update_step commit-walk release path then
        # releases its own hist + per-predictor checkpoint rows on commit even
        # though the ADR-0016 walk-level target_end is False.
        endBlocked=False,
        condBbIdx=-1,
        rasBbIdx=-1,
        indBbIdx=-1,
        # P3: raw own-allocation signals (True = this branch allocated its own
        # RAS / iPred checkpoint; False = inherited or no allocation)
        rasOwnAlloc=False,
        # P3: raw own-allocation signal for the cPred checkpoint. Defaults
        # True (pre-P3 entries / placeholders cloned the anchor's row and the
        # commit walk released it positionally); predict sets it explicitly.
        condOwnAlloc=True,
        indOwnAlloc=False,
        # M1 (plan-set 2026-09-03 residual #2): set True on a type-1 corrective
        # squash when the corrected conditional had NO predict-time cpred lookup
        # (BTB-miss placeholder / ADR-0015 promote-in-place).  The corrective
        # squash then owns the direction-counter update (gshare updates the
        # counter on the squashed train); this marker persists so the commit-walk
        # train skips the counter (<=1 counter update per occurrence).  Default
        # False = the commit half owns the counter (a real BTB-hit conditional).
        cpredSquashTrained=False,
        # ADR-0023 (2026-09-10): marks a row that a predict PRE-ALLOCATED as
        # the NEXT BB's row (empty data, carrying the allocating branch's
        # checkpoint = the next BB's start GHR).  The next ending branch fills
        # it at its predict.  Non-prealloc rows (filled own rows, placeholders,
        # promotions) are False.
        prealloc_target=False,
        # Training data (needed by _do_update)
        pc=0,
        target=0,
        actuallyTaken=False,
        seqnum=0,
        # BTB instruction-size encoding: 1=32-bit (4 bytes), 0=16-bit (2B RVC)
        inst_size=1,
    )


class _DrainCompleteResp:
    """Response for drain_complete queries with .complete attribute and bool coercion."""

    __slots__ = ("complete",)

    def __init__(self, complete):
        self.complete = complete

    def __bool__(self):
        return self.complete


def _vand_ca_cr(slot, data, site):
    """EXPERIMENT ONLY (PYO3_VAND_CHKASSERT=1): row-creation registry."""
    import os as _vo

    if _vo.environ.get("PYO3_LAZY_DIAG") == "1":
        _LD = getattr(_vo, "_LAZY_DIAG", None)
        if _LD is None:
            _LD = _vo._LAZY_DIAG = {}
        _LD[site] = _LD.get(site, 0) + 1
        if _vo.environ.get("PYO3_LAZY_DIAG_VERBOSE") == "1":
            print(f"LAZYDIAG site={site} cum={dict(_LD)}", flush=True)

    if _vo.environ.get("PYO3_VAND_CHKASSERT") != "1":
        return slot
    if slot is None or slot < 0:
        return slot
    _st = getattr(_vo, "_VCA_ST", None)
    if _st is None:
        _st = _vo._VCA_ST = {
            "gen": 0,
            "rows": {},
            "log": open("/tmp/vand_chkassert_cr.txt", "a", buffering=1),
        }
    if _st["log"] is None:
        _st["log"] = open("/tmp/vand_chkassert_cr.txt", "a", buffering=1)
    _st["gen"] += 1
    _g = _st["gen"]
    _pc = data.get("pc", 0) if isinstance(data, dict) else 0
    _ck = data.get("condBbIdx", -1) if isinstance(data, dict) else -1
    _pt = (
        1
        if (isinstance(data, dict) and data.get("prealloc_target", False))
        else 0
    )
    _st["rows"][slot] = (_g, _pc, _ck, site)
    _st["log"].write(
        "CR slot=%d gen=%d pc=0x%x ck=%d pt=%d site=%s\n"
        % (_slot_int(slot), _g, _pc & 0xFFFFFFFFFFFF, _ck, _pt, site)
    )
    return slot


def _slot_int(v):
    return v


def _vand_ca_scan(s, req):
    """EXPERIMENT ONLY (PYO3_VAND_CHKASSERT=1): per-squash hygiene scan."""
    import os as _vo

    if _vo.environ.get("PYO3_VAND_CHKASSERT") != "1":
        return
    _log = getattr(_vo, "_VCA_LOG", None)
    if _log is None:
        _log = open("/tmp/vand_chkassert.txt", "a", buffering=1)
        _vo._VCA_LOG = _log
    _st = getattr(_vo, "_VCA_ST", None)
    if _st is None:
        _st = _vo._VCA_ST = {"gen": 0, "rows": {}, "log": None}
    _tid = req.bpu_squash_tid
    _prev = getattr(_vo, "_VCA_PREV", None)
    if _prev is None:
        _prev = _vo._VCA_PREV = {}
    _snap = {}
    _n_live = _n_nock = _n_dead = _n_alias = _n_rep_g = _n_rep_r = _n_reval = 0
    _ck_seen = {}
    _viols = []
    for _i in range(s.cfg_max_hist_depth):
        try:
            _e = s.hist_get_by_index(_i)
        except Exception:
            continue
        if _e is None or not _e["valid"]:
            continue
        _n_live += 1
        _pc = _e.get("pc", 0)
        _ck = _e.get("condBbIdx", -1)
        if _ck is None or _ck < 0:
            _n_nock += 1
            if len(_viols) < 10:
                _viols.append(
                    "A1 row=%d pc=0x%x ck=-1 pt=%d"
                    % (
                        _i,
                        _pc & 0xFFFFFFFFFFFF,
                        1 if _e.get("prealloc_target", False) else 0,
                    )
                )
            continue
        try:
            _val = s.cpred_chkpt_ghr(_tid, _ck)
        except Exception:
            _n_dead += 1
            if len(_viols) < 10:
                _viols.append(
                    "A2 row=%d ck=%d FREED while row alive" % (_i, _ck)
                )
            continue
        if _ck in _ck_seen:
            _n_alias += 1
            if len(_viols) < 10:
                _o = _ck_seen[_ck]
                _viols.append(
                    "B3 ck=%d rows %d(gen %d,pc 0x%x) & %d(gen %d,pc 0x%x)"
                    % (
                        _ck,
                        _o[0],
                        _o[1],
                        _o[2] & 0xFFFFFFFFFFFF,
                        _i,
                        _st["rows"].get(_i, (0,))[0],
                        _pc & 0xFFFFFFFFFFFF,
                    )
                )
        else:
            _ck_seen[_ck] = (_i, _st["rows"].get(_i, (0,))[0], _pc)
        _key = (_tid, _i)
        _gen = _st["rows"].get(_i, (0,))[0]
        if _key in _prev:
            _p_ck, _p_val, _p_pc, _p_gen = _prev[_key]
            if _p_ck != _ck:
                if _gen != _p_gen:
                    _n_rep_r += 1
                else:
                    _n_rep_g += 1
                    if len(_viols) < 10:
                        _viols.append(
                            "B1-GENUINE row=%d ck %d->%d pc 0x%x"
                            % (_i, _p_ck, _ck, _pc & 0xFFFFFFFFFFFF)
                        )
            elif _p_val != _val:
                _n_reval += 1
        _snap[_key] = (_ck, _val, _pc, _gen)
    _vo._VCA_PREV = _snap
    _anch_row = req.bpu_squash_bb_idx
    _anch_ck = -1
    if _anch_row is not None and 0 <= _anch_row < s.cfg_max_hist_depth:
        try:
            _ae = s.hist_get_by_index(_anch_row)
            if _ae is not None:
                _anch_ck = _ae.get("condBbIdx", -1)
        except Exception:
            pass
    _log.write(
        "SQ type=%d pc=0x%x live=%d nock=%d dead=%d alias=%d"
        " repointG=%d repointR=%d reval=%d anch_row=%d anch_ck=%d%s\n"
        % (
            req.bpu_squash_type,
            req.bpu_squash_pc & 0xFFFFFFFFFFFF,
            _n_live,
            _n_nock,
            _n_dead,
            _n_alias,
            _n_rep_g,
            _n_rep_r,
            _n_reval,
            _anch_row if _anch_row is not None else -1,
            _anch_ck,
            ("" if not _viols else " | " + " ; ".join(_viols)),
        )
    )


class BPredUnitCL(Component):
    """Branch Predictor Unit — Cycle-Level orchestrator.

    Parameters
    ----------
    cpred_type : str
        Conditional predictor type: "gshare", "bimodal", or "tage".
    ipred_type : str or None
        Indirect predictor type: None or "simple".
    bpu_latency : int
        Pipeline depth: 1 or 2 cycles.
    btb_entries, btb_ways, btb_tag_bits : int
        BTB configuration.
    ras_depth : int
        RAS depth per thread.
    gshare_ghr_width, gshare_num_counters : int
        Gshare configuration.
    ipred_num_entries, ipred_assoc : int
        Indirect predictor configuration.
    max_hist_depth : int
        Depth of the predictor history StorageManager (linked-list SRAM).
    num_threads : int
        Number of hardware threads.
    requiresBTBHit : bool
        If True, RAS/iPred only activate on BTB hit.
    updateBTBAtSquash : bool
        If True, BTB is updated at squash time; otherwise at commit.
    speculativeHistUpdate : bool
        If True, conditional predictor history is updated speculatively.
    """

    def construct(
        s,
        cfg_cpred_type="gshare",
        cfg_ipred_type=None,
        cfg_bpu_latency=1,
        cfg_btb_entries=64,
        cfg_btb_ways=4,
        cfg_btb_tag_bits=16,
        cfg_ras_depth=8,
        cfg_gshare_ghr_width=20,
        cfg_gshare_num_counters=4096,
        cfg_ipred_num_entries=64,
        cfg_ipred_assoc=4,
        cfg_max_hist_depth=64,
        cfg_num_threads=1,
        cfg_requiresBTBHit=True,
        cfg_updateBTBAtSquash=True,
        cfg_speculativeHistUpdate=True,
        cfg_cpred_train_mode="squash",
    ):
        # Task-2 grill decision (2026-09-05): cpred counter-training mode —
        # "squash" (DEFAULT) trains the gshare direction counter ONLY in the
        # corrective-squash arm; "commit" trains it ONLY in the commit walk
        # (squash replays GHR only).  One uniform mode, no per-branch split
        # (replaces the M1 cPred_train_no_lookup split routing).  Formalizes
        # the designer prototype env PYO3_COMMIT_ONLY_TRAIN: the env
        # PYO3_CPRED_TRAIN_MODE (="squash"|"commit") maps onto this param so
        # full-core runs can select a mode without threading BAC's
        # instantiation (BAC passes only cfg_num_threads; cf. the
        # PYO3_INSTALL_ON_FIRST_TAKEN env precedent below).
        import os as _os

        _train_mode_env = _os.environ.get("PYO3_CPRED_TRAIN_MODE")
        if _train_mode_env:
            cfg_cpred_train_mode = _train_mode_env
        if cfg_cpred_train_mode not in ("squash", "commit"):
            raise ValueError(
                f"BPredUnitCL: cfg_cpred_train_mode must be 'squash' or "
                f"'commit', got {cfg_cpred_train_mode!r}"
            )
        s.cfg_cpred_train_mode = cfg_cpred_train_mode
        s.cfg_cpred_type = cfg_cpred_type
        s.cfg_ipred_type = cfg_ipred_type
        # Bool flag derived from the string config (R33: avoid comparing
        # s.cfg_* attributes against string literals at use sites). ipred is
        # always instantiated (see below) but only USED when this is True.
        _ipred_enabled = cfg_ipred_type == "simple"
        s.cfg_ipred_enabled = _ipred_enabled
        s.cfg_bpu_latency = cfg_bpu_latency
        s.cfg_requires_btb_hit = cfg_requiresBTBHit
        s.cfg_update_btb_at_squash = cfg_updateBTBAtSquash
        s.cfg_speculative_hist_update = cfg_speculativeHistUpdate
        s.cfg_num_threads = cfg_num_threads
        s.cfg_max_hist_depth = cfg_max_hist_depth
        # Plan-set 2026-08-31 R2 (machInst-width, GRILL DECISIONS Q1/Q2):
        # predictor indexing granularity must be instruction-size-aware.
        # All model ISA configs have misa.C=1 (MISA_DEFAULT bit 2 set), so
        # this is the misa.C-aware value (1) — the C=0 "else 2" branch is
        # dead in this model. cfg_inst_shift=1 indexes BTB + cPred + iPred
        # at 2-byte granularity, so two distinct 2-byte-aligned instruction
        # PCs never alias solely because they share a 4-byte word (the
        # rv64uc-p-rvc dead-code c.j -> live c.nop BTB aliasing bug).
        s.cfg_inst_shift = 1  # RVC: 2-byte instruction granularity

        if cfg_max_hist_depth & (cfg_max_hist_depth - 1) != 0:
            raise ValueError(
                f"max_hist_depth must be power of 2 for modulo indexing, got {cfg_max_hist_depth}"
            )

        # --- Sub-components ---
        s.btb = BTBCL(  # cl_check: allow=R30
            cfg_num_entries=cfg_btb_entries,
            cfg_assoc=cfg_btb_ways,
            cfg_tag_bits=cfg_btb_tag_bits,
            cfg_inst_shift=s.cfg_inst_shift,
            cfg_num_threads=cfg_num_threads,
        )

        s.ras = RASCL(
            cfg_depth=cfg_ras_depth,
            cfg_checkpoint_with_addr=True,
            cfg_num_threads=cfg_num_threads,
            cfg_hist_depth=cfg_max_hist_depth,
        )

        if cfg_cpred_type == "gshare":
            s.cpred = GshareCL(
                cfg_ghr_width=cfg_gshare_ghr_width,
                cfg_num_counters=cfg_gshare_num_counters,
                cfg_inst_shift=s.cfg_inst_shift,
                cfg_num_threads=cfg_num_threads,
                cfg_hist_depth=cfg_max_hist_depth,
                cfg_train_mode=cfg_cpred_train_mode,
            )
        elif cfg_cpred_type == "bimodal":
            s.cpred = BimodalCL(
                cfg_num_entries=cfg_gshare_num_counters,
                cfg_inst_shift=s.cfg_inst_shift,
                cfg_num_threads=cfg_num_threads,
                cfg_hist_depth=cfg_max_hist_depth,
            )
        elif cfg_cpred_type == "tage":
            s.cpred = TAGECL(
                cfg_inst_shift=s.cfg_inst_shift,
                cfg_num_threads=cfg_num_threads,
                cfg_hist_depth=cfg_max_hist_depth,
            )
        else:
            raise ValueError(f"Unknown cpred_type: {cfg_cpred_type}")

        # NOTE: ipred is ALWAYS instantiated so its CallerIfcCL pass-through
        # ports can be wired unconditionally at the parent level (R30 exposure
        # requires top-level //= connections). Whether ipred is actually USED
        # is gated by cfg_ipred_type == "simple" (see spec: "When iPred is
        # absent, indirect branches ARE installed in BTB as fallback").
        s.ipred = SimpleIndirectPredictorCL(
            cfg_num_entries=cfg_ipred_num_entries,
            cfg_assoc=cfg_ipred_assoc,
            cfg_inst_shift=s.cfg_inst_shift,
            cfg_num_threads=cfg_num_threads,
            cfg_hist_depth=cfg_max_hist_depth,
        )

        # --- PredictorHistory StorageManager (linked-list SRAM, per-thread head/tail) ---
        # Spec reference: Frontend Block Spec v2.0 Section 2.2
        s.hist_buf = StorageManager(  # cl_check: allow=R30
            cfg_depth=cfg_max_hist_depth,
            cfg_num_threads=cfg_num_threads,
            cfg_entry_factory=_make_hist_entry,
            cfg_max_allocs_per_cycle=max(cfg_num_threads * 2, 2),
            # VAND-PAIR-BEGIN
            # fv-strict R33: pair tag as an Enum value (runtime string is
            # byte-identical to the previous "hist" literal; consumed only by
            # the env-gated PYO3_VAND_PAIR diag call log).
            cfg_pair_tag=VandPairTag.HIST.value,
            # VAND-PAIR-END
        )

        s._cfg_INVALID = StorageManager.INVALID

        # fv-strict R32 @648-684: construct-local factory for BPUSquashResp
        # (same idiom as _make_drain_resp below).  Field values identical.
        def _make_squash_resp(valid, bb_idx=-1):
            return BPUSquashResp(
                bpu_squash_resp_valid=valid,
                bpu_squash_resp_bb_idx=bb_idx,
            )

        # --- Buffered operations (fixed per-thread slots, written by CalleeIfcCL) ---
        s._pending_update_req = [None] * s.cfg_num_threads
        s._pending_update_valid = [False] * s.cfg_num_threads
        s._pending_squash_req = [None] * s.cfg_num_threads
        s._pending_squash_valid = [False] * s.cfg_num_threads
        # Pre-allocated placeholder bb_idx for a type=2 squash. Written by
        # _buffer_squash (Layer-1 callee, immediate insert_after reservation);
        # consumed by _do_placeholder_alloc (fills the entry via write_entry).
        # Spec: BPredUnit §3.6 / §1.3a — squash_resp computed same-cycle.
        s._pending_squash_prealloc_bb_idx = [
            s._cfg_INVALID
        ] * s.cfg_num_threads
        # __VAND_FIXC_BEGIN__
        # FIXC (ADR-0042 conformance, 2026-09-13): a corrective (type=1)
        # squash resolves the post-squash GHR with the ACTUAL direction; the
        # next prediction gives the new BB its OWN row checkpointed with that
        # resolved value (new BB -> new row) instead of adopting the
        # truncated anchor row.  Always on.  train-combined fix (2026-09-15):
        # this hand-off used to be a MODULE-level dict that survived every
        # BPredUnitCL construction and poisoned later tests' "fresh"
        # predictors with stale GHR residue; it now lives per-component and
        # per-thread here, cold at construct and at reset.
        # fv-strict (2026-09-16, d1fd45b5db follow-up): the hand-off is
        # ff-REGISTERED, because a single variable cannot be written by both
        # an @update_once arm and a CalleeIfcCL clear without violating
        # R_VAR.  `_do_squash` (an @update_once arm) writes the working copy
        # `s._next_vfx_pend`; the `up_bpu` @update_ff commits it to the
        # registered `s._state_vfx_pend`; `_predict` (a CalleeIfcCL) READS
        # the registered copy.  The armed value therefore becomes visible
        # to the consumer one tick after the arming squash instead of in the
        # same tick.  This was measured to re-time an EMPTY class: the
        # arm -> consume gap had 0 same-tick events across 19 profiling runs
        # (6 ELFs x 3 seeds; min gap 1 tick), so no consumer ever observed
        # the armed value in its arming tick.  Encoding keeps the res>=0
        # sentinel semantics of the old dict: slot 0 means "no pending", the
        # _do_squash FIXC arm stores `resolved_ghr + 1`, and _predict
        # consumes with `res = slot - 1`.
        #
        # fv-strict (2026-09-17): the clear is now a SEPARATE per-thread
        # FLAG, so every variable lives in exactly ONE write context and no
        # R_VAR waiver is needed:
        #   `_next_vfx_pend`   written ONLY by @update_once (up_bpu_comb:
        #                      the clear-fold, then the _do_squash arm),
        #   `_state_vfx_pend`  written ONLY by @update_ff (up_bpu commit),
        #   `_pending_vfx_clr` written by the _predict CalleeIfcCL (SET, the
        #                      one write a callee is allowed: R19) and
        #                      consumed-and-cleared by the SAME @update_once
        #                      fold that reads it (a clear-to-initial write
        #                      to a pending_* var, which R_VAR exempts).
        # A callee may not write `next_*` (R_FV05) and may not write
        # `state_*` (R15), so before this split the consumer's clear had to
        # land on the SAME variable the arm wrote -- the two-context shape
        # the waiver excused.  The consumer now only RAISES a flag; the
        # @update_once fold applies it.
        s._next_vfx_pend = [0] * s.cfg_num_threads
        s._state_vfx_pend = [0] * s.cfg_num_threads
        s._pending_vfx_clr = [0] * s.cfg_num_threads
        # __VAND_FIXC_END__
        # Persistent last placeholder bb_idx (committed by @update_ff).
        # Used to REUSE a placeholder for the same branch PC so wrong-path
        # re-fetches of a btb_miss branch do not leak a fresh placeholder
        # each time (bpred arc 2026-08-16).
        # fv-strict R15 @2406 (plan-set 2026-09-15 fv-bpred): the WRITE of this
        # value lives in @update_once (_do_squash -> _do_placeholder_alloc) and
        # the READ lives in a CalleeIfcCL (_buffer_squash, same-cycle REUSE
        # check).  Moving the write into @update_ff would shift visibility by a
        # cycle, so this uses the merged fv-ptf working-copy precedent
        # (per_thread_fetch_cl.py `_pending_next_*`/`_state_*`): the working
        # copy `s._next_last_placeholder_bb_idx` carries the value with exactly
        # today's timeline (written by the same @update_once site, read by the
        # same callee site); @update_ff commits it to the persistent anchor
        # `s._state_last_placeholder_bb_idx` every cycle (the anchor is the
        # R15-legal registered state; no reader observes it mid-cycle today, so
        # zero behavior change).
        s._next_last_placeholder_bb_idx = [s._cfg_INVALID] * s.cfg_num_threads
        s._state_last_placeholder_bb_idx = [s._cfg_INVALID] * s.cfg_num_threads

        # --- Update walk FSM state (committed by @update_ff) ---
        s._state_update_fsm_active = [False] * s.cfg_num_threads
        s._state_update_fsm_target = [s._cfg_INVALID] * s.cfg_num_threads
        s._state_update_fsm_target_end = [False] * s.cfg_num_threads

        # --- Update walk FSM next state (written by @update_once) ---
        s._next_update_fsm_active = [False] * s.cfg_num_threads
        s._next_update_fsm_target = [s._cfg_INVALID] * s.cfg_num_threads
        # ADR 0016: committed head is this block's terminal — gates whether the
        # walk may release the shared hist row (hold until block-end commits).
        s._next_update_fsm_target_end = [False] * s.cfg_num_threads

        # --- Performance counters ---
        s._state_perf_branches = 0
        s._state_perf_mispredicts = 0
        s._pending_perf_branches = 0  # buffered for @update_ff
        s._next_perf_mispredicts = (
            0  # buffered mispredicts committed by @update_ff
        )
        # Extensible perf-counter facility (ADR 0018-ish, plan-set 2026-09-02):
        # per-branch-class breakdown of the existing perf counters.  Each
        # _state_perf_*_<class> is committed by @update_ff from a _next_* /
        # _pending_* accumulator, mirroring _state_perf_branches/
        # _state_perf_mispredicts.  The testbench reads the _state_* values.
        #   predicted   : counted at predict time (all BPU predictions)
        #   mispredicts : counted at corrective-squash commit time
        #                 (the entry's branch_type identifies the class).
        # Class split (BTB entry type, bpred_unit_cl.BranchType):
        #   cpred     -> DirectCond (conditional branch predicted by cPred)
        #   ras       -> Return (return address stack)
        #   indirect  -> IndirectCond / IndirectUncond / CallIndirect
        s._state_perf_cpred_predicted = 0
        s._state_perf_cpred_mispred = 0
        s._state_perf_cpred_btb_miss_redirect = 0
        s._state_perf_ras_predicted = 0
        s._state_perf_ras_mispred = 0
        s._state_perf_indirect_predicted = 0
        s._state_perf_indirect_mispred = 0
        s._pending_perf_cpred_predicted = 0
        s._pending_perf_ras_predicted = 0
        s._pending_perf_indirect_predicted = 0
        s._next_perf_cpred_mispred = 0
        s._next_perf_cpred_btb_miss_redirect = 0
        s._next_perf_ras_mispred = 0
        s._next_perf_indirect_mispred = 0

        # --- 2-cycle pipeline registers ---
        # _reg_* is only written by @update_ff (registered state).
        # _next_* is written by _predict (next-state wires).
        s._state_reg_pipe_occupied = False
        s._state_reg_pipe_stage1 = None
        s._pending_pipe_occupied = False
        s._next_pipe_resp = BPUPredictResp()
        s._pending_pipe_stage1 = None

        # --- External interface ports ---
        # Construct-local CalleeIfcCL method functions for R_VAR tracking.
        def _buffer_update(msg):
            tid = msg.bpu_update_tid
            s._pending_update_req[tid] = msg
            s._pending_update_valid[tid] = True

        def _buffer_squash(msg):
            tid = msg.bpu_squash_tid
            s._pending_squash_req[tid] = msg
            s._pending_squash_valid[tid] = True

            # Same-cycle response for type=2 (placeholder-only): pre-allocate
            # the hist_buf entry via insert_after (pure Python index
            # reservation) and return the allocated bb_idx.  Spec: BPredUnit
            # §1.3a — "_buffer_squash (in @update_once) computes the response
            # immediately ... Returns valid=True with bb_idx if StorageManager
            # has space, valid=False if full. _do_squash_placeholder skips
            # insert_after when pre-allocated by _buffer_squash."
            if msg.bpu_squash_type == 2:
                anchor = msg.bpu_squash_bb_idx
                # REUSE: if the last placeholder for this thread is still valid
                # and carries the SAME branch PC, return it instead of
                # allocating a new entry.  A btb_miss branch is re-decoded on
                # every wrong-path re-fetch (and every loop iteration until
                # the BTB trains); without reuse each re-decode leaks a fresh
                # placeholder that the squash path may not free.
                # fv-strict R15 working-copy read: same value, same cycle.
                last_idx = s._next_last_placeholder_bb_idx[tid]
                if 0 <= last_idx < s.cfg_max_hist_depth:
                    _lentry = s.hist_get_by_index(last_idx)
                    if (
                        _lentry is not None
                        and _lentry["valid"]
                        and _lentry["pc"] == msg.bpu_squash_pc
                    ):
                        s._pending_squash_prealloc_bb_idx[tid] = last_idx
                        return _make_squash_resp(True, last_idx)
                # Validate the anchor: it must be a VALID hist_buf entry that
                # is still in the thread list.  A stale anchor (an already-
                # released placeholder, or the FTQ's 0/-1 default for a
                # non-branch FT) would splice after a FREE-list entry and
                # corrupt the list.  Fall back to INVALID (head-insert).
                anchor_ok = False
                if 0 <= anchor < s.cfg_max_hist_depth:
                    _aentry = s.hist_get_by_index(anchor)
                    if _aentry is not None and _aentry["valid"]:
                        anchor_ok = True
                if not anchor_ok:
                    anchor = s._cfg_INVALID
                # Pre-allocate the hist_buf entry via insert_after.  The
                # StorageManager handles INVALID anchor (or an empty list) by
                # inserting at the head — so a btb_miss branch whose FTQ
                # anchor is 0/-1 (non-branch FT, no prior branch) still gets a
                # valid placeholder.  valid=False ONLY when the StorageManager
                # is full (spec §1.3a: "Returns valid=True with bb_idx if
                # StorageManager has space, valid=False if full").
                try:
                    new_idx = s.hist_insert_after(tid, anchor, None)
                    s._pending_squash_prealloc_bb_idx[tid] = new_idx
                    return _make_squash_resp(True, new_idx)
                except (RuntimeError, AssertionError):
                    # StorageManager full — BAC retries (§3.8)
                    return _make_squash_resp(False)

            # Type=0/1 always succeed same-cycle; the response bb_idx is not
            # consumed by the caller (only type=2 reads the response).
            return _make_squash_resp(True)

        def _buffer_drain_complete(msg):
            # msg intentionally unused: drain_complete is a signal-only interface
            # Check BPU history buffer (per-thread via StorageManager)
            for tid in range(s.cfg_num_threads):
                if not s.hist_is_empty(tid):
                    return _make_drain_resp(False)

            # Check cpred checkpoint SRAM (per-thread).
            # checkpoint_count(tid) > 0 is equivalent to not
            # checkpoint_empty_req(tid) — both test whether the thread's
            # checkpoint head pointer is valid. Use the CallerIfcCL pass-through
            # (R26: no direct sub-component method calls).
            for tid in range(s.cfg_num_threads):
                if not s.cpred_checkpoint_empty_req(tid):
                    return _make_drain_resp(False)

            # Check RAS checkpoint SRAM (per-thread)
            for tid in range(s.cfg_num_threads):
                if not s.ras_checkpoint_empty_req(tid):
                    return _make_drain_resp(False)

            # Check ipred checkpoint SRAM (if ipred is enabled, per-thread)
            if s.cfg_ipred_enabled:
                for tid in range(s.cfg_num_threads):
                    if not s.ipred_checkpoint_empty_req(tid):
                        return _make_drain_resp(False)

            return _make_drain_resp(True)

        def _update_rdy():
            for tid in range(s.cfg_num_threads):
                if not s._pending_update_valid[tid]:
                    return True
            # All slots occupied: reference pending req to satisfy R20
            _ = s._pending_update_req
            return False

        def _squash_rdy():
            for tid in range(s.cfg_num_threads):
                if not s._pending_squash_valid[tid]:
                    return True
            # All slots occupied: reference pending req to satisfy R20
            _ = s._pending_squash_req
            return False

        # R32-safe wrapper for _DrainCompleteResp
        def _make_drain_resp(complete):
            return _DrainCompleteResp(complete)

        # R20: the method writes the `_pending_vfx_clr` pending buffer, so
        # the rdy guard must reference it (the hand-off clear must be folded
        # away before a prediction may consume the slot again).
        s.predict_req = CalleeIfcCL(
            method=(lambda msg: s._predict(msg)),
            rdy=lambda: s._pending_vfx_clr[0] == 0,
            Type=BPUPredictResp,
        )
        s.update_req = CalleeIfcCL(
            method=_buffer_update, rdy=_update_rdy, Type=None
        )
        # R20 waived per user decision 2026-09-16 (plan-set P4a): _squash_rdy
        # already checks per-thread slot occupancy (_pending_squash_valid);
        # _pending_squash_prealloc_bb_idx is written ONLY on that same guarded
        # slot (per-tid scratch of a reserved insert), so it cannot silently
        # overflow.  Covers both R20 sites on this declaration.
        s.squash_req = CalleeIfcCL(  # cl_check: allow=R20
            method=_buffer_squash, rdy=_squash_rdy, Type=BPUSquashResp
        )
        s.drain_complete_req = CalleeIfcCL(
            method=_buffer_drain_complete, rdy=lambda: True, Type=None
        )

        # --- Caller interfaces to sub-components (R26-safe forwarding) ---
        s.btb_access_req = CallerIfcCL(Type=BTBAccessReq)
        s.btb_access_req //= s.btb.access_req

        s.btb_update_req = CallerIfcCL(Type=BTBUpdateReq)
        s.btb_update_req //= s.btb.update_req

        s.ras_push_req = CallerIfcCL(Type=RASPushReq)
        s.ras_push_req //= s.ras.push_req

        s.ras_pop_req = CallerIfcCL(Type=RASPopReq)
        s.ras_pop_req //= s.ras.pop_req

        s.ras_commit_req = CallerIfcCL(Type=RASCommitReq)
        s.ras_commit_req //= s.ras.commit_req

        s.ras_squash_to_req = CallerIfcCL(Type=RASSquashToReq)
        s.ras_squash_to_req //= s.ras.squash_to_req

        s.ras_checkpoint_empty_req = CallerIfcCL(Type=None)
        s.ras_checkpoint_empty_req //= s.ras.checkpoint_empty_req

        # fv-strict R26 @1468: checkpoint-list head read port.
        s.ras_checkpoint_head_req = CallerIfcCL(Type=None)
        s.ras_checkpoint_head_req //= s.ras.checkpoint_head_req

        s.cpred_lookup_req = CallerIfcCL(Type=CPredLookupReq)
        s.cpred_lookup_req //= s.cpred.lookup_req

        s.cpred_update_hist_req = CallerIfcCL(Type=CPredUpdateHistReq)
        s.cpred_update_hist_req //= s.cpred.update_hist_req

        s.cpred_train_req = CallerIfcCL(Type=CPredTrainReq)
        s.cpred_train_req //= s.cpred.train_req

        s.cpred_squash_to_req = CallerIfcCL(Type=CPredSquashToReq)
        s.cpred_squash_to_req //= s.cpred.squash_to_req

        s.cpred_checkpoint_empty_req = CallerIfcCL(Type=None)
        s.cpred_checkpoint_empty_req //= s.cpred.checkpoint_empty_req

        # P1 mechanism: gshare direction-counter + checkpoint-GHR reads for
        # the BTB-install gating decision (do not install a predominantly
        # not-taken branch).
        s.cpred_counter_at = CallerIfcCL(Type=None)
        s.cpred_counter_at //= s.cpred.counter_at

        s.cpred_chkpt_ghr = CallerIfcCL(Type=None)
        s.cpred_chkpt_ghr //= s.cpred.chkpt_ghr_at

        s.cpred_curr_ghr = CallerIfcCL(Type=None)
        s.cpred_curr_ghr //= s.cpred.curr_ghr

        s.cpred_chkpt_alloc_ghr = CallerIfcCL(Type=None)
        s.cpred_chkpt_alloc_ghr //= s.cpred.chkpt_alloc_ghr

        # Plan-set S8 round-2 ROUTE 1 heal: write the resolved post-E GHR into an
        # EXISTING (inherited) checkpoint slot — reused, never a fresh alloc, so the
        # checkpoint pool cannot leak.
        s.cpred_chkpt_write_entry = CallerIfcCL(Type=None)
        s.cpred_chkpt_write_entry //= s.cpred.chkpt_write_entry

        s.ipred_lookup_req = CallerIfcCL(Type=IPredLookupReq)
        s.ipred_lookup_req //= s.ipred.lookup_req

        s.ipred_spec_update_req = CallerIfcCL(Type=IPredSpecUpdateReq)
        s.ipred_spec_update_req //= s.ipred.spec_update_req

        s.ipred_commit_req = CallerIfcCL(Type=IPredCommitReq)
        s.ipred_commit_req //= s.ipred.commit_req

        s.ipred_squash_to_req = CallerIfcCL(Type=IPredSquashToReq)
        s.ipred_squash_to_req //= s.ipred.squash_to_req

        s.ipred_correct_req = CallerIfcCL(Type=IPredCorrectReq)
        s.ipred_correct_req //= s.ipred.correct_req

        s.ipred_checkpoint_empty_req = CallerIfcCL(Type=None)
        s.ipred_checkpoint_empty_req //= s.ipred.checkpoint_empty_req

        # fv-strict R26 @1471: checkpoint-list head read port.
        s.ipred_checkpoint_head_req = CallerIfcCL(Type=None)
        s.ipred_checkpoint_head_req //= s.ipred.checkpoint_head_req

        s.hist_is_full = CallerIfcCL(Type=None)
        s.hist_is_full //= s.hist_buf.is_full

        s.hist_is_empty = CallerIfcCL(Type=None)
        s.hist_is_empty //= s.hist_buf.is_empty

        s.hist_head = CallerIfcCL(Type=None)
        s.hist_head //= s.hist_buf.head

        s.hist_tail = CallerIfcCL(Type=None)
        s.hist_tail //= s.hist_buf.tail

        s.hist_next_ptr = CallerIfcCL(Type=None)
        s.hist_next_ptr //= s.hist_buf.next_ptr

        s.hist_get_by_index = CallerIfcCL(Type=None)
        s.hist_get_by_index //= s.hist_buf.get_by_index

        s.hist_alloc = CallerIfcCL(Type=None)
        s.hist_alloc //= s.hist_buf.alloc

        s.hist_release_head = CallerIfcCL(Type=None)
        s.hist_release_head //= s.hist_buf.release_head

        s.hist_insert_after = CallerIfcCL(Type=None)
        s.hist_insert_after //= s.hist_buf.insert_after

        s.hist_write_entry = CallerIfcCL(Type=None)
        s.hist_write_entry //= s.hist_buf.write_entry

        s.hist_squash_to = CallerIfcCL(Type=None)
        s.hist_squash_to //= s.hist_buf.squash_to
        # ADR-0043 hygiene (B3): anchor-reachability query on the hist SM
        s.hist_is_reachable = CallerIfcCL(Type=None)
        s.hist_is_reachable //= s.hist_buf.is_reachable

        # ------------------------------------------------------------------
        # @update_ff — sequential state updates driven by sim_tick()
        # ------------------------------------------------------------------

        # Local wrapper for BPUPredictResp to satisfy R32 (no direct external
        # calls in update blocks — delegate through a construct-local helper).
        def _bpu_empty_resp():
            return BPUPredictResp()

        @update_ff
        def up_bpu():
            """Process all buffered @update_ff operations.

            Invoked automatically by sim_tick(). On reset, clears all
            BPU-internal state. Sub-component @update_ff blocks (s.btb.up_btb,
            s.cpred.up_*, s.ras.up_ras, s.ipred.up_ipred) are invoked
            automatically by the framework — do NOT call them manually.
            """
            if s.reset:
                # StorageManager reset is handled by its own @update_ff.

                # Clear all pending buffers
                s._pending_update_req = [None] * s.cfg_num_threads
                s._pending_update_valid = [False] * s.cfg_num_threads
                s._pending_squash_req = [None] * s.cfg_num_threads
                s._pending_squash_valid = [False] * s.cfg_num_threads
                s._pending_squash_prealloc_bb_idx = [
                    s._cfg_INVALID
                ] * s.cfg_num_threads
                s._next_vfx_pend = [0] * s.cfg_num_threads
                s._state_vfx_pend = [0] * s.cfg_num_threads
                s._pending_vfx_clr = [0] * s.cfg_num_threads
                s._next_last_placeholder_bb_idx = [
                    s._cfg_INVALID
                ] * s.cfg_num_threads
                s._state_last_placeholder_bb_idx = [
                    s._cfg_INVALID
                ] * s.cfg_num_threads

                # Reset update walk FSM state
                s._state_update_fsm_active = [False] * s.cfg_num_threads
                s._state_update_fsm_target = [
                    s._cfg_INVALID
                ] * s.cfg_num_threads
                s._state_update_fsm_target_end = [False] * s.cfg_num_threads
                s._next_update_fsm_active = [False] * s.cfg_num_threads
                s._next_update_fsm_target = [
                    s._cfg_INVALID
                ] * s.cfg_num_threads
                s._next_update_fsm_target_end = [False] * s.cfg_num_threads

                # Reset performance counters
                s._state_perf_branches = 0
                s._state_perf_mispredicts = 0
                s._pending_perf_branches = 0
                s._next_perf_mispredicts = 0
                # Reset per-class perf counters
                s._state_perf_cpred_predicted = 0
                s._state_perf_cpred_mispred = 0
                s._state_perf_cpred_btb_miss_redirect = 0
                s._state_perf_ras_predicted = 0
                s._state_perf_ras_mispred = 0
                s._state_perf_indirect_predicted = 0
                s._state_perf_indirect_mispred = 0
                s._pending_perf_cpred_predicted = 0
                s._pending_perf_ras_predicted = 0
                s._pending_perf_indirect_predicted = 0
                s._next_perf_cpred_mispred = 0
                s._next_perf_cpred_btb_miss_redirect = 0
                s._next_perf_ras_mispred = 0
                s._next_perf_indirect_mispred = 0

                # Reset pipeline registers (both _reg_ and _next_)
                s._state_reg_pipe_occupied = False
                s._state_reg_pipe_stage1 = None
                s._pending_pipe_occupied = False
                s._next_pipe_resp = _bpu_empty_resp()
                s._pending_pipe_stage1 = None
            else:
                # fv-strict R15 @2406: commit the last-placeholder working copy
                # to its registered anchor (mirror; see the declaration).
                for tid in range(s.cfg_num_threads):
                    s._state_last_placeholder_bb_idx[tid] = (
                        s._next_last_placeholder_bb_idx[tid]
                    )

                # FIXC: commit the resolved post-squash GHR hand-off (the
                # @update_once-armed working copy into its registered
                # anchor).  See the declaration for the arm/commit/consume
                # timeline.
                # fv-strict (2026-09-17): this @update_ff MUST NOT clear
                # `_pending_vfx_clr`.  CL runs @update_ff BEFORE
                # @update_once in the same sim_tick, so an ff clear here
                # pre-empts the up_bpu_comb fold (measured: the fold always
                # observed clr==0, its clear branch was unreachable, and the
                # hand-off slot never retired).  The flag's clear-to-initial
                # write belongs to its LAST consumer -- the fold.
                for tid in range(s.cfg_num_threads):
                    s._state_vfx_pend[tid] = s._next_vfx_pend[tid]

                # Commit next-state pipeline registers
                s._state_reg_pipe_occupied = s._pending_pipe_occupied
                s._state_reg_pipe_stage1 = s._pending_pipe_stage1

                # Clear next-state pipeline wires after commit so they remain
                # False/None unless a new prediction is buffered this cycle.
                s._pending_pipe_occupied = False
                s._pending_pipe_stage1 = None

                # Commit update walk FSM next state
                for tid in range(s.cfg_num_threads):
                    s._state_update_fsm_active[tid] = (
                        s._next_update_fsm_active[tid]
                    )
                    s._state_update_fsm_target[tid] = (
                        s._next_update_fsm_target[tid]
                    )
                    s._state_update_fsm_target_end[tid] = (
                        s._next_update_fsm_target_end[tid]
                    )

                # Flush buffered performance counters to state
                s._state_perf_branches += s._pending_perf_branches
                s._pending_perf_branches = 0
                s._state_perf_mispredicts += s._next_perf_mispredicts
                # Flush per-class perf counters
                s._state_perf_cpred_predicted += (
                    s._pending_perf_cpred_predicted
                )
                s._pending_perf_cpred_predicted = 0
                s._state_perf_ras_predicted += s._pending_perf_ras_predicted
                s._pending_perf_ras_predicted = 0
                s._state_perf_indirect_predicted += (
                    s._pending_perf_indirect_predicted
                )
                s._pending_perf_indirect_predicted = 0
                s._state_perf_cpred_mispred += s._next_perf_cpred_mispred
                s._state_perf_cpred_btb_miss_redirect += (
                    s._next_perf_cpred_btb_miss_redirect
                )
                s._state_perf_ras_mispred += s._next_perf_ras_mispred
                s._state_perf_indirect_mispred += s._next_perf_indirect_mispred

        s.up_bpu = up_bpu

        # ------------------------------------------------------------------
        # @update_once — combinational squash/update processing and FSM step
        # ------------------------------------------------------------------

        @update_once
        def up_bpu_comb():
            """Process buffered squash/update requests and step update FSM.

            Runs after @update_ff commits state. Reads committed FSM state,
            buffers sub-component operations, and computes next FSM state.
            Squash has priority over update; update extends an active walk.
            """

            # __VAND_FIXC_BEGIN__
            # FIXC clear-fold (fv-strict 2026-09-17).  The hand-off slot is a
            # 3-state cell: the @update_once arm (_do_squash, later in THIS
            # block) drives `_next_vfx_pend` with the resolved GHR + 1; the
            # registered `_state_vfx_pend` is its committed image; and the
            # consumer (_predict, a CalleeIfcCL) can neither write `next_*`
            # (R_FV05) nor `state_*` (R15), so it raises `_pending_vfx_clr`
            # instead.  This fold is the ONLY place that applies that clear.
            #
            # ORDERING (measured, see the block test): the fold runs at the
            # TOP of up_bpu_comb, i.e. BEFORE the _do_squash arm later in the
            # same block, so the arm's own write always wins for the cycle it
            # fires in and the carry-forward can never clobber it.  A clear
            # raised after this fold is applied at the NEXT tick's fold (the
            # flag is not cleared by @update_ff, so it cannot be lost to
            # schedule order).
            for tid in range(s.cfg_num_threads):
                if s._pending_vfx_clr[tid] != 0:
                    s._next_vfx_pend[tid] = 0
                    # Last consumer clears (R_VAR clear-to-initial write).
                    s._pending_vfx_clr[tid] = 0
                else:
                    s._next_vfx_pend[tid] = s._state_vfx_pend[tid]
            # __VAND_FIXC_END__

            # Reset next-state accumulators
            s._next_perf_mispredicts = 0
            s._next_perf_cpred_mispred = 0
            s._next_perf_cpred_btb_miss_redirect = 0
            s._next_perf_ras_mispred = 0
            s._next_perf_indirect_mispred = 0

            # Default next-state pipeline response (updated only in 2-cycle mode)
            s._next_pipe_resp = _bpu_empty_resp()

            # Start from committed FSM state
            for tid in range(s.cfg_num_threads):
                s._next_update_fsm_active[tid] = s._state_update_fsm_active[
                    tid
                ]
                s._next_update_fsm_target[tid] = s._state_update_fsm_target[
                    tid
                ]

            # Process squashes first (highest priority — cancels active walks)
            for tid in range(s.cfg_num_threads):
                if s._pending_squash_valid[tid]:
                    req = s._pending_squash_req[tid]
                    s._do_squash(req)
                    s._pending_squash_valid[tid] = False
                    s._pending_squash_req[tid] = None
                    # Clear the pre-allocated placeholder index (consumed by
                    # _do_squash → _do_placeholder_alloc for type=2).
                    s._pending_squash_prealloc_bb_idx[tid] = s._cfg_INVALID
                    # Cancel any active update walk for this thread
                    s._next_update_fsm_active[tid] = False
                    s._next_update_fsm_target[tid] = s._cfg_INVALID

            # Process new update requests (start or extend walk)
            for tid in range(s.cfg_num_threads):
                if s._pending_update_valid[tid]:
                    req = s._pending_update_req[tid]
                    if req.bpu_update_valid:
                        # I6: `None` (absent) maps onto v1's EXISTING
                        # no-target sentinel `_cfg_INVALID` (-1).  v1 is not
                        # in the I6 dispatch; this keeps its semantics
                        # exactly as they were (`-1` was the default field
                        # value until Fix 3 made the field `None`).
                        s._next_update_fsm_target[tid] = (
                            s._cfg_INVALID
                            if req.bpu_update_bb_idx is None
                            else req.bpu_update_bb_idx
                        )
                        s._next_update_fsm_target_end[tid] = (
                            req.bpu_update_tgt_end
                        )
                        s._next_update_fsm_active[tid] = not s.hist_is_empty(
                            tid
                        )
                    s._pending_update_valid[tid] = False
                    s._pending_update_req[tid] = None

            # Step active update walks one entry per cycle
            for tid in range(s.cfg_num_threads):
                if s._next_update_fsm_active[tid]:
                    mis = s._do_update_step(tid)
                    if mis:
                        s._next_perf_mispredicts += 1

            # Advance 2-cycle pipeline (Stage 2) using committed registers.
            # This runs in @update_once so it can use CallerIfcCL ports.
            if (
                s.cfg_bpu_latency == 2
                and s._state_reg_pipe_occupied
                and s._state_reg_pipe_stage1 is not None
            ):
                s._next_pipe_resp = s._complete_prediction(
                    *s._state_reg_pipe_stage1,
                )

        s.up_bpu_comb = up_bpu_comb

        # ------------------------------------------------------------------
        # Cross-component constraints (once→once, same DAG phase).
        # PyMTL3 globally orders all @update_ff before all @update_once,
        # so only same-phase @update_once blocks need explicit U() edges.
        # ------------------------------------------------------------------
        s.add_constraints(
            U(s.hist_buf.up_process) < U(up_bpu_comb),
            U(s.cpred.chkpt.up_process) < U(up_bpu_comb),
        )

        # ------------------------------------------------------------------
        # Scheduling constraints: ensure up_bpu_comb (which buffers sub-
        # component operations from pending squash/update requests) runs
        # before the sub-components' CalleeIfcCL methods, so the pending
        # operations are visible to their @update_once dispatch blocks in
        # the same cycle.  This prevents cross-component scheduling
        # nondeterminism when the calls are made through helper functions.
        # ------------------------------------------------------------------
        s.add_constraints(
            U(up_bpu_comb) < M(s.cpred.update_hist_req),
            U(up_bpu_comb) < M(s.cpred.train_req),
            U(up_bpu_comb) < M(s.cpred.squash_to_req),
            U(up_bpu_comb) < M(s.btb_update_req),
            U(up_bpu_comb) < M(s.ras.commit_req),
            U(up_bpu_comb) < M(s.ras.squash_to_req),
            U(up_bpu_comb) < M(s.ras.push_req),
            U(up_bpu_comb) < M(s.ras.pop_req),
            # Explicit cross-component ordering: buffer operations in
            # up_bpu_comb before sub-component @update_once dispatch blocks
            # process them in the same cycle.
            U(up_bpu_comb) < U(s.cpred.up_process),
            U(up_bpu_comb) < U(s.ras.up_process),
            # BTB: same-cycle ordering as cpred/RAS above. Without this edge the
            # install is NOT ordered at all: the M-form edge on s.btb_update_req
            # is dead scheduling code (GenDAGPass never sees the helper-transitive
            # call from _do_update_step/_do_squash/_do_placeholder_alloc), so btb
            # up_process drained before up_bpu_comb buffered it -> the entry only
            # reached _state_entries at N+2 and the N+1 post-redirect _access
            # raced and missed (2-cycle visibility instead of 1).
            U(up_bpu_comb) < U(s.btb.up_process),
        )

        # PendingVarCheckPass: missing constraint
        # BPU's own CalleeIfcCL methods (squash_req, update_req) buffer
        # pending_ requests that the up_bpu_comb @update_once block consumes.
        s.add_constraints(
            M(s.squash_req) < U(up_bpu_comb),
            M(s.squash_req.rdy) < U(up_bpu_comb),
            M(s.update_req) < U(up_bpu_comb),
            M(s.update_req.rdy) < U(up_bpu_comb),
        )
        if s.cfg_ipred_enabled:
            s.add_constraints(
                U(up_bpu_comb) < M(s.ipred_commit_req),
                U(up_bpu_comb) < M(s.ipred_squash_to_req),
                U(up_bpu_comb) < M(s.ipred_correct_req),
                U(up_bpu_comb) < M(s.ipred_spec_update_req),
                U(up_bpu_comb) < U(s.ipred.up_ipred),
            )

        # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # ADR-0044 Part 2 (spec §3.1 Phase 0): atomic pre-commit pool gate
    # ------------------------------------------------------------------

    def _sm_can_cover(s, sm, need=1):
        """Check whether StorageManager `sm` can grant `need` more allocs THIS
        cycle WITHOUT mutating anything (read-only).

        Cover has two parts (the gate contract named in _count_free_available's
        docstring):
          1. free rows: sm._count_free_available() (storage_manager_cl.py:422 —
             the ADR-0004 pending-buffer view: walks the live _next_* free list
             skipping rows reserved by pending alloc/insert/push_back), and
          2. the per-cycle pending-alloc budget: _pending_pa_count vs
             _cfg_max_allocs (the fixed _pending_pa_* arrays; alloc_method
             AssertionError-raises on overflow, see StorageManager.alloc).
        The SM exposes no public accessor for the pending count, so the gate
        reads the counters directly (read-only; no private WRITE — CL
        discipline unaffected).  Freshness of the _next_* view in composition
        is guaranteed by ADR-0044 Part 1 (U(<SM>.up_process) < U(bac.up_tick)).
        """
        if sm._count_free_available() < need:
            return False
        if sm._cfg_max_allocs - sm._pending_pa_count < need:
            return False
        return True

    def _bpred_atomic_pool_gate(s):
        """Spec §3.1 Phase 0 (ADR-0044, 2026-09-15, v-lb-timeout): check-all-
        before-any cover for the WHOLE per-path need of a predict, evaluated
        BEFORE any allocation is issued.  True = every pool can cover the need.

        Lazy 1:1 need (ADR-0023/0042/0043): 1 hist row + 1 applicable ck.
        cPred ck: allocated by EVERY valid cpred lookup (_lookup_req_method
        allocs unconditionally) -> need 1 always.  RAS ck (call/return) and
        iPred ck (indirect) applicability comes from the BTB entry — but the
        spec forbids the BTB access inside a rejected predict ("no ... BTB
        access side effects"), so applicability is NOT decidable before the
        gate without side effects: per the ADR's never-under-count rule we
        OVER-APPROXIMATE and require cover on all applicable pools.  A
        conservative reject against an unrelated full pool is recoverable
        backpressure (§1.1 rejected-predict protocol: BAC retries the same
        PC next cycle), whereas an under-count orphans the cpred ck — the
        exact leak that deadlocked rv64ui-v-lb at perm 832989866.
        """
        if not s._sm_can_cover(s.hist_buf, 1):
            return False
        if not s._sm_can_cover(s.cpred.chkpt, 1):
            return False
        if not s._sm_can_cover(s.ras.ckpt_sram, 1):
            return False
        if s.cfg_ipred_enabled and not s._sm_can_cover(s.ipred.ckpt_sram, 1):
            return False
        return True

    # ------------------------------------------------------------------
    # predict (combinational — @update_once semantics)
    # ------------------------------------------------------------------

    def _predict(s, req):
        """Spec Section 2.3: Predict flow.

        In 1-cycle mode (bpu_latency=1): full prediction pipeline runs
        and returns the result immediately.

        In 2-cycle mode (bpu_latency=2): Stage 1 (BTB + cPred lookup)
        runs immediately and latches into pipeline registers. Stage 2
        (RAS + iPred + target mux) runs in the next cycle via the
        @update_ff block (up_bpu). The initial response has
        resp_valid=False.

        bb_idx is used for BPU-internal tracking (squash, checkpoint access).
        """
        if not req.bpu_predict_req_valid:
            return BPUPredictResp()

        pc = req.bpu_predict_pc
        tid = req.bpu_predict_tid

        # Spec Section 5.2.1: Check the storage SMs are not full BEFORE any
        # sub-predictor ops. Part 2 (-v- suite cpred leak, 2026-08-25): extend
        # the hist_buf fullness gate to ALSO honor the cpred checkpoint SM's
        # lookup_req.rdy() (= not chkpt.is_full()), symmetric with the RAS /
        # iPred checkpoint SMs. A full checkpoint backpressures BAC (graceful
        # bpu_hist_full fallthrough) instead of `cpred_lookup_req`'s
        # chkpt_alloc raising `StorageManager: no free entries` — removes the
        # hard crash and the schedule-order sensitivity.
        if s.hist_is_full() or not s.cpred_lookup_req.rdy():
            return BPUPredictResp(
                bpu_predict_resp_valid=False,
                bpu_hist_full=True,
            )

        # ADR-0044 Part 2 / spec §3.1 Phase 0: atomic pre-commit pool gate.
        # The cheap entry check above is the fast path; this proves the WHOLE
        # per-path need (1 hist row + every applicable ck) is coverable by all
        # pools BEFORE issuing any allocation, so a rejected predict allocates
        # and orphans NOTHING regardless of schedule.  Same response shape as
        # the entry reject (§1.1 bpu_hist_full backpressure).

        if not s._bpred_atomic_pool_gate():
            return BPUPredictResp(
                bpu_predict_resp_valid=False,
                bpu_hist_full=True,
            )

        # In 2-cycle mode, reject if pipeline is occupied
        if s.cfg_bpu_latency == 2 and s._pending_pipe_occupied:
            return BPUPredictResp(
                bpu_predict_resp_valid=False,
                bpu_predict_req_ready=False,
            )

        # Spec Section 3.6: Buffer branch counter increment for @update_ff
        s._pending_perf_branches += 1

        # Step 1: BTB lookup
        btb_req = BTBAccessReq(
            btb_access_req_valid=True,
            btb_access_pc=pc,
            btb_access_tid=tid,
        )
        btb_resp = s.btb_access_req(btb_req)

        btb_hit = btb_resp.btb_access_hit
        btb_target = btb_resp.btb_access_target
        branch_type = btb_resp.btb_access_type
        is_call = btb_resp.btb_access_is_call
        is_return = btb_resp.btb_access_is_return
        is_indirect = btb_resp.btb_access_is_indirect
        is_uncond = btb_resp.btb_access_is_uncond
        btb_inst_size = btb_resp.btb_access_inst_size

        # Per-class predicted counters (extensible perf facility).  The BTB
        # entry type classifies each prediction once; the counters accumulate
        # into _pending_* and are committed by @update_ff alongside the total
        # _pending_perf_branches.  In 2-cycle mode _predict runs for Stage 1
        # (the same BTB access) and _complete_prediction runs for Stage 2, so
        # the class count must be attributed here (predict time) exactly once
        # per prediction.
        if branch_type == BranchType.Return:
            s._pending_perf_ras_predicted += 1
        elif branch_type in (
            BranchType.IndirectCond,
            BranchType.IndirectUncond,
            BranchType.CallIndirect,
        ):
            s._pending_perf_indirect_predicted += 1
        elif branch_type == BranchType.DirectCond:
            s._pending_perf_cpred_predicted += 1

        # Step 2: Conditional predictor lookup (parallel).
        # P1 mechanism #2 (ADR0018): the direction predictor is keyed on the
        # branch's last-2-byte address I = (pc + inst_size - 1) & ~1, for BOTH
        # lookup here and training (see _do_update_step / _do_squash).  The
        # predict-time PC (btb_access at the branch start) is unchanged; only
        # the gshare index key uses I.  On a BTB hit btb_inst_size is the true
        # width; the composed CPU only reaches _predict on a BTB hit.
        cpred_req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=_last2byte_key(pc, btb_inst_size),
            cPred_lookup_tid=tid,
            cPred_lookup_uncond=is_uncond,
        )
        cpred_resp = s.cpred_lookup_req(cpred_req)
        cond_taken = cpred_resp.cPred_lookup_taken
        cond_bb_idx = cpred_resp.cPred_lookup_bb_idx

        # In 2-cycle mode, latch Stage 1 results and defer Stage 2
        if s.cfg_bpu_latency == 2:
            s._pending_pipe_occupied = True
            s._pending_pipe_stage1 = (
                pc,
                tid,
                btb_hit,
                btb_target,
                branch_type,
                is_call,
                is_return,
                is_indirect,
                is_uncond,
                cond_taken,
                cond_bb_idx,
                btb_inst_size,
            )
            return BPUPredictResp(bpu_predict_resp_valid=False)

        # --- 1-cycle mode: complete prediction immediately ---
        # __VAND_FIXC_BEGIN__
        # Callee-only body (NOT reachable from the up_bpu_comb @update_once;
        # _complete_prediction above is the SHARED helper and carries no
        # write for exactly this reason).  The hand-off slot is consumed by
        # this one predict, so the clear flag is RAISED here -- the single
        # write context this variable has.  A CalleeIfcCL may not write
        # state_ (R15) nor next_ (R_FV05), so the clear is applied later by
        # the up_bpu_comb @update_once fold from this flag.
        resp = s._complete_prediction(
            pc,
            tid,
            btb_hit,
            btb_target,
            branch_type,
            is_call,
            is_return,
            is_indirect,
            is_uncond,
            cond_taken,
            cond_bb_idx,
            btb_inst_size,
        )
        s._pending_vfx_clr[tid] = 1
        return resp
        # __VAND_FIXC_END__

    def _complete_prediction(
        s,
        pc,
        tid,
        btb_hit,
        btb_target,
        branch_type,
        is_call,
        is_return,
        is_indirect,
        is_uncond,
        cond_taken,
        cond_bb_idx,
        btb_inst_size,
    ):
        """Complete the prediction pipeline (Stage 2 in 2-cycle mode,
        or the entire pipeline in 1-cycle mode).

        Performs: RAS push/pop, iPred lookup, target mux, speculative
        history update, and history allocation via StorageManager.
        """

        # Step 3: If BTB miss and requiresBTBHit, no branch detected
        branch_detected = True
        if not btb_hit and s.cfg_requires_btb_hit:
            branch_detected = False

        # Determine prediction
        pred_taken = False
        target = pc + 4  # fallthrough
        target_provider = TargetProvider.NoTarget
        ras_hist_idx = -1
        ind_hist_idx = -1

        if branch_detected:
            # Determine if branch is predicted taken
            if is_uncond:
                pred_taken = True
            else:
                pred_taken = cond_taken

            # Default target from BTB
            if btb_hit:
                target = btb_target
                target_provider = TargetProvider.BTB

            # Step 4: RAS operations
            if pred_taken and is_call:
                # Push return address
                push_resp = s.ras_push_req(
                    RASPushReq(
                        ras_push_valid=True,
                        ras_push_tid=tid,
                        ras_push_return_addr=pc + 4,
                    )
                )
                ras_hist_idx = push_resp.ras_push_bb_idx
                # Call target comes from BTB (already set)

            if pred_taken and is_return:
                # Pop RAS
                pop_resp = s.ras_pop_req(
                    RASPopReq(
                        ras_pop_valid=True,
                        ras_pop_tid=tid,
                    )
                )
                ras_hist_idx = pop_resp.ras_pop_bb_idx
                # P3: an empty-RAS pop allocates NO checkpoint (resp bb_idx=0
                # is a placeholder value, not an allocation). Treat as
                # non-allocating so the entry inherits the current RAS
                # checkpoint head below and rasOwnAlloc stays False.
                if pop_resp.ras_pop_empty:
                    ras_hist_idx = -1
                if not pop_resp.ras_pop_empty:
                    target = pop_resp.ras_pop_target
                    target_provider = TargetProvider.RAS

            # Step 4c: Indirect predictor lookup
            if (
                pred_taken
                and is_indirect
                and not is_return
                and s.cfg_ipred_enabled
            ):
                ipred_resp = s.ipred_lookup_req(
                    IPredLookupReq(
                        iPred_lookup_req_valid=True,
                        iPred_lookup_pc=pc,
                        iPred_lookup_tid=tid,
                    )
                )
                ind_hist_idx = ipred_resp.iPred_lookup_bb_idx
                if ipred_resp.iPred_lookup_hit:
                    target = ipred_resp.iPred_lookup_target
                    target_provider = TargetProvider.Indirect

            # Step 6: No target forces not-taken
            if target_provider == TargetProvider.NoTarget:
                pred_taken = False
                target = pc + 4

        # Step 7: Speculative history update
        if branch_detected and s.cfg_speculative_hist_update:
            s.cpred_update_hist_req(
                CPredUpdateHistReq(
                    cPred_update_hist_valid=True,
                    cPred_update_hist_pc=pc,
                    cPred_update_hist_tid=tid,
                    cPred_update_hist_uncond=is_uncond,
                    cPred_update_hist_taken=pred_taken,
                    cPred_update_hist_target=target,
                    cPred_update_hist_bb_idx=cond_bb_idx,
                )
            )
            if s.cfg_ipred_enabled and ind_hist_idx >= 0:
                s.ipred_spec_update_req(
                    IPredSpecUpdateReq(
                        iPred_spec_update_valid=True,
                        iPred_spec_update_pc=pc,
                        iPred_spec_update_tid=tid,
                        iPred_spec_update_taken=pred_taken,
                        iPred_spec_update_target=target,
                        iPred_spec_update_br_type=branch_type,
                        iPred_spec_update_bb_idx=ind_hist_idx,
                    )
                )

        # Step 8: Allocate PredictorHistory entry via StorageManager
        #
        # P3 record-all-idxs (plan-set 2026-08-21, user-grilled): every entry
        # records the CURRENT checkpoint idx of ALL predictors at allocation —
        # the branch's own new idx when it allocated that predictor (cond on
        # every BTB-hit predict per ADR 0014; RAS/iPred only on own push/pop /
        # indirect lookup), otherwise the inherited current head. INVALID (-1)
        # ONLY when that predictor's checkpoint SM is empty here. Consequence:
        # several entries may share one recorded idx; that checkpoint row stays
        # OWNED by its newest allocating branch, and a bulk squash_to reads the
        # anchor's recorded idxs to truncate each checkpoint list in O(1).
        # fv-strict R26: read the checkpoint-list head through CallerIfcCL
        # ports (s.ras.ckpt_head / s.ipred.ckpt_head were direct sub-component
        # calls).  The port lands on the identical SM `head` callee, so the
        # value and the same-cycle visibility are unchanged.
        _ras_cur = -1
        if s.ras_checkpoint_empty_req(tid) is False:
            _ras_cur = s.ras_checkpoint_head_req(tid)
        _ind_cur = -1
        if s.cfg_ipred_enabled and s.ipred_checkpoint_empty_req(tid) is False:
            _ind_cur = s.ipred_checkpoint_head_req(tid)

        # ADR-0023 point 1/3 (2026-09-10): per-BB hist-row ownership.
        # A predicted branch E at detect ENDS the current BB, creates a NEW
        # hist row, and its target starts a new BB with that row's bb_idx.
        # E is the end + OWNER of the PREVIOUS BB's row — i.e. the row the
        # previous ending branch allocated (the current hist tail).  E's own
        # block carries the PREVIOUS row R_n (which E fills with its data,
        # KEEPING R_n's condBbIdx = the previous branch's checkpoint = E's
        # BB-start GHR — the store-time advanced value, ADR-0023 point 3), and
        # E ALLOCATES R_{n+1} (carrying E's own condBbIdx = the target BB's
        # start GHR) for the target.  The FTQ therefore sees E's own row
        # (returned bb_idx = R_n); the next branch's predict fills R_{n+1}.
        #
        # Consequence for the checkpoint readers (ADR-0023 consumer audit):
        # E's corrective squash / commit-walk restores DIRECTLY from R_n's
        # condBbIdx = E's BB-start GHR (NOT one-ahead), indexes the counter at
        # it, and replays E's bit → the target BB's start GHR.  Exact single
        # shift, matching the store-time advance.
        hist_entry = _make_hist_entry()
        hist_entry.update(
            {
                "valid": True,
                "condOwnAlloc": cond_bb_idx >= 0,
                "type": (
                    branch_type if branch_detected else BranchType.NoBranch
                ),
                "call": is_call,
                "uncond": is_uncond,
                "mispredict": False,
                "condBbIdx": cond_bb_idx,
                "rasBbIdx": ras_hist_idx if ras_hist_idx >= 0 else _ras_cur,
                "indBbIdx": ind_hist_idx if ind_hist_idx >= 0 else _ind_cur,
                "rasOwnAlloc": ras_hist_idx >= 0,
                "indOwnAlloc": ind_hist_idx >= 0,
                "pc": pc,
                "target": target,
                "actuallyTaken": pred_taken,
                "seqnum": 0,
                "inst_size": btb_inst_size,
            }
        )

        # LAZY-SUCCESSOR (2026-09-15, finding-C v2): EVERY predict — cold OR
        # warm — self-allocates exactly ONE hist row (its own) + one cpred
        # checkpoint at cpred_curr_ghr(tid) (its read-GHR).  ADR-0023's eager
        # successor prealloc (the target row R_{n+1}, marked
        # `prealloc_target=True`, plus the warm tail-reuse path) is DROPPED:
        # there is no longer a second row to pre-fill, so the old cold/warm
        # split collapses into a single self-alloc path.  The live register
        # at every predict IS this block's BB-start GHR, so the own row's ck
        # slot carries the exact value this block's branches read with — the
        # checkpoint a squash landing on this row restores from (direct
        # restore, no one-ahead successor).  Checkpoint / (write,hist) / GHR
        # semantics are unchanged; only the successor prealloc is removed.
        # Per-cycle hist allocs are now bounded to ≤ 1 predict + 1 promote,
        # eliminating the `StorageManager: alloc buffer full`
        # (cfg_max_allocs_per_cycle=2) overflow that crashed the 4 real
        # rv64ui-p Testbench ISAs.  `prealloc_target` is no longer consumed
        # by a successor (diag-only reader); `condOwnAlloc` marks the own row.
        # __VAND_FIXC_BEGIN__
        # Read the REGISTERED hand-off (committed by the up_bpu @update_ff).
        # This helper is the SHARED body: it is reached from BOTH the
        # up_bpu_comb @update_once (Stage 2 of the 2-cycle pipeline) and the
        # _predict CalleeIfcCL (1-cycle mode), so its reachability is
        # transitive and it must contain NO write that is not legal in BOTH
        # contexts.  It therefore only READS here.  The clear flag that
        # retires the hand-off is raised by the CALLEE-ONLY wrapper
        # (_predict, right at its `_complete_prediction` call site) -- see
        # there.  The actual clear itself is applied by the up_bpu_comb fold
        # (a clear-to-initial write, R_VAR-exempt).
        _vfx_res = s._state_vfx_pend[tid] - 1
        _vfx_pend = _vfx_res >= 0
        # __VAND_FIXC_END__
        # LAZY one-ck-per-row (2026-09-15, analyzer-confirmed plan-gap fix;
        # completes the lazy-successor redesign): ONE predict must allocate
        # EXACTLY ONE cpred checkpoint.  The predict's SINGLE gshare lookup ck
        # (cond_bb_idx, from cpred_lookup) becomes the row's condBbIdx, and we
        # write the live READ-GHR (cpred_curr_ghr(tid)) into that slot via
        # chkpt_write_entry — REUSING the lookup slot, NOT fresh-allocating a
        # second ck (ADR-0042 route-1 discipline).  The former separate
        # own-ck alloc + A1-v2 slot swap allocated a second ck whose index was
        # dropped into a local and never recorded in any hist row → orphaned,
        # so the ck pool never fully drained (drain_complete stuck False) and
        # rows accumulated (leak).  Invariant restored: 1 predict ⇔ 1 hist
        # row ⇔ 1 ck, all released by that row's commit-walk / squash.
        if cond_bb_idx >= 0:
            s.cpred_chkpt_write_entry(tid, cond_bb_idx, s.cpred_curr_ghr(tid))
            hist_entry["condBbIdx"] = cond_bb_idx
            hist_entry["condOwnAlloc"] = True
        else:
            # Defensive record consistency (no predict-time lookup ck, e.g.
            # requiresBTBHit miss): row owns no cond ck.
            hist_entry["condBbIdx"] = -1
            hist_entry["condOwnAlloc"] = False
        # FIXC: the own row's ck must carry the RESOLVED post-squash
        # GHR (write buffered by the SM, committed at @update_ff).
        try:
            if _vfx_pend and _vfx_res >= 0:
                _vfx_own = hist_entry.get("condBbIdx", -1)
                if _vfx_own >= 0:
                    s.cpred_chkpt_write_entry(tid, _vfx_own, _vfx_res)
        except Exception:
            pass
        # ADR-0044 Part 2 / spec §3.1 Phase 0: after the atomic pre-commit
        # gate proved cover at the predict entry, a hist_alloc failure HERE is
        # structurally unreachable within a covered predict (the pre-ADR-0044
        # "no-history fallthrough" return would orphan the ck already taken by
        # the cpred lookup — exactly the v-lb-timeout leak).  Should-never-
        # fire assert, NOT a legal backpressure return.
        assert s.hist_alloc.rdy(), (
            "ADR-0044: hist_alloc not rdy mid-predict despite covered atomic "
            "pool gate at the predict entry (gate/order bug)"
        )
        bb_idx = _vand_ca_cr(
            s.hist_alloc(tid, data=hist_entry), hist_entry, "cold-own"
        )

        # Step 9: Return BPUPredictResp
        return BPUPredictResp(
            bpu_predict_resp_valid=True,
            bpu_predict_taken=pred_taken,
            bpu_predict_target=target,
            bpu_predict_bb_idx=bb_idx,
            bpu_hist_full=False,
            bpu_predict_req_ready=True,
        )

    # ------------------------------------------------------------------
    # 2-cycle pipeline: get response after pipeline advances
    # ------------------------------------------------------------------

    def get_pipeline_response(s):
        """Get the prediction response from the pipeline register.

        In 2-cycle mode, call this after sim_tick() to retrieve
        the completed prediction. Clears the pipeline occupied flag.

        Reads from _next_pipe_* (same-cycle visibility after @update_ff
        commits and advances the pipeline).
        """
        resp = s._next_pipe_resp
        if s._pending_pipe_occupied and resp.bpu_predict_resp_valid:
            s._pending_pipe_occupied = False
        return resp

    # ------------------------------------------------------------------
    # @update_ff implementations
    # ------------------------------------------------------------------

    def _do_update_step(s, tid):
        """BPredUnit Block Spec Section 2.4: Update (commit) flow — one FSM step.

        Processes the current head history entry for tid if it is within
        the target bb_idx boundary. Buffers sub-predictor train/commit
        operations and one release_head for the StorageManager. Sets
        _next_update_fsm_active to False when the walk reaches the target.
        """
        target_bb_idx = s._next_update_fsm_target[tid]

        if s.hist_is_empty(tid):
            s._next_update_fsm_active[tid] = False
            s._next_update_fsm_target[tid] = s._cfg_INVALID
            return

        curr = s.hist_head(tid)
        if curr == s._cfg_INVALID:
            s._next_update_fsm_active[tid] = False
            s._next_update_fsm_target[tid] = s._cfg_INVALID
            return

        entry = s.hist_get_by_index(curr)
        if entry is None or not entry["valid"]:
            s._next_update_fsm_active[tid] = False
            s._next_update_fsm_target[tid] = s._cfg_INVALID
            return

        # ADR 0016 gate (taken-only scheme): training AND freeing happen ONLY
        # at a block-end commit. A committed NON-terminal head (its block's
        # terminal is still in-flight — a mid-block conditional with younger
        # instructions uncommitted) trains NOTHING and frees NOTHING: the
        # shared row stays valid through the conditional's resolve, and the
        # walk holds here until the block's end_of_bb terminal commits and
        # advances the boundary. Loop rows are never an unresolved block-end
        # (each is its own block's terminal), so they still drain. Reads the
        # _next (same-cycle) target_end, consistent with how target_bb_idx is
        # read, so a block-end update commits immediately rather than one
        # cycle late.
        # Part 1 (-v- suite cpred leak, 2026-08-25): the ADR-0016 hold is for
        # genuinely SHARED/in-flight rows (rv64si-p-dirty). A mid-block
        # conditional that was CORRECTED by a mispredict squash is an implicit
        # basic-block boundary — _do_squash marked it endBlocked=True (its
        # corrective squash truncated every younger entry, so it is now the
        # effective terminal of its own block). For that OWN row we release
        # its own hist + per-predictor checkpoint rows on commit. Everything
        # else holds exactly as before.
        if not s._next_update_fsm_target_end[tid] and not entry.get(
            "endBlocked", False
        ):
            return False

        # Stop if we have passed the target boundary. Because entries are
        # released from the head, the head always points to the oldest
        # remaining entry.  If the current entry is the TAIL (next==INVALID)
        # and it is NOT the target, the target was already released (a floor
        # anchor, e.g. 0/-1 from an unanchored commit) — the walk has drained
        # everything reachable.  Fall through to train+release the tail as
        # well so the history buffer does not accumulate drained entries.
        # (bpred arc 2026-08-16: the prior tail-stop leaked the newest
        # placeholder when the target was an already-released anchor.)

        # Train conditional predictor.
        # If this entry was already corrected by a squash, the squash-time
        # train has already replayed the correct direction into the GHR.
        # Commit-time training must still update the counter table, but it
        # should preserve the squash-corrected GHR rather than replaying from
        # the stale predict-time checkpoint.
        #
        # P3 release-once (plan-set INTRA-P3 note): with record-all-idxs a
        # non-allocating entry INHERITS the anchor's condBbIdx. The gshare
        # train_req method bundles chkpt_release_head(tid) — releasing the
        # shared checkpoint row. Only the OWNING entry (the branch whose
        # BTB-hit predict allocated that checkpoint) may fire it; inherited
        # idxs must NOT double-release (each row freed exactly once: by its
        # allocating branch's commit or by squash truncation).
        # P1 mechanism #2: cPred is trained at the branch's last-2-byte key.
        _train_pc = _last2byte_key(entry["pc"], entry.get("inst_size", 1))
        # P1 mechanism #1 (train half): a BTB-miss PLACEHOLDER (condBbIdx=-1,
        # condOwnAlloc=False) must still train the direction counter at commit
        # — otherwise the counter never records the observed direction and a
        # never-installed branch can never be admitted (spec §3.5.3 amendment,
        # commit-walk half: train with the current GHR, no checkpoint release).
        # update_ghr stays False for mispredicted entries (the corrective
        # squash already replayed the correct direction into the GHR).
        #
        # M2 (plan-set 2026-09-03 residual #2): the placeholder-with-INHERITED-
        # idx case (condBbIdx >= 0 AND condOwnAlloc == False) was silently
        # dropped by the old two-arm gate (which required condOwnAlloc for the
        # bb_idx>=0 arm and condBbIdx<0 for the other).  With P3 record-all-idxs
        # a placeholder INHERITS the anchor's live idx (condBbIdx>=0, own=False),
        # so it fell into neither arm and its counter was never trained — the
        # "P1 train half" the comment above promises.  Route it through the
        # current-GHR, no-release train (bb_idx=-1) like the condBbIdx=-1 case.
        #
        # <=1 counter update per occurrence (M1 discipline): a conditional whose
        # corrective squash ALREADY trained the counter (entry.cpredSquashTrained,
        # i.e. it had no predict-time cpred lookup) skips the counter HERE — the
        # gshare squashed train owns it.  A real BTB-hit conditional never sets
        # that flag, so its counter is trained exactly once at commit.
        # NOTE (2026-09-05 grill decision): under the cfg_cpred_train_mode knob
        # (default "squash") gshare routes counter training by MODE, not by this
        # flag — the flag is retained as bookkeeping only and is harmless.
        _commit_no_lookup = entry.get("cpredSquashTrained", False)
        if entry["condBbIdx"] >= 0 and entry.get("condOwnAlloc", True):
            # Owns its cPred checkpoint row: train at the predict-time checkpoint
            # GHR and release the row (gshare _train_req_method releases it).
            _cpred_train_bb_idx = entry["condBbIdx"]
        else:
            # Placeholder: no owned checkpoint row to consume, so train at the
            # current-GHR index with NO release (bb_idx=-1).  Covers both the
            # condBbIdx=-1 case and the M2 inherited-idx (own=False) case.
            _cpred_train_bb_idx = -1
        s.cpred_train_req(
            CPredTrainReq(
                cPred_train_valid=True,
                cPred_train_pc=_train_pc,
                cPred_train_tid=tid,
                cPred_train_taken=entry["actuallyTaken"],
                cPred_train_bb_idx=_cpred_train_bb_idx,
                cPred_train_squashed=False,
                cPred_train_target=entry["target"],
                # FIXE (2026-09-13): no commit-time GHR replay.  The GHR
                # advances exclusively via resolve/squash-time train
                # requests (gshare _do_train); replaying here as well
                # double-shifts the register and desynchronizes bases.
                cPred_train_update_ghr=False,
                cPred_train_no_lookup=_commit_no_lookup,
                cPred_train_uncond=entry["uncond"],
            )
        )

        # Commit indirect predictor — P3 release-once: only the OWNING entry
        # (the branch that allocated its own iPred checkpoint) releases the
        # checkpoint row. Inherited idxs (record-all-idxs) must NOT fire a
        # second commit for the shared row.
        if (
            s.cfg_ipred_enabled
            and entry["indBbIdx"] >= 0
            and entry.get("indOwnAlloc", False)
        ):
            s.ipred_commit_req(
                IPredCommitReq(
                    iPred_commit_valid=True,
                    iPred_commit_tid=tid,
                    iPred_commit_bb_idx=entry["indBbIdx"],
                )
            )

        # Commit RAS — P3 release-once: same ownership rule as iPred.
        if entry["rasBbIdx"] >= 0 and entry.get("rasOwnAlloc", False):
            s.ras_commit_req(
                RASCommitReq(
                    ras_commit_valid=True,
                    ras_commit_tid=tid,
                    ras_commit_mispredict=entry["mispredict"],
                    ras_commit_br_type=entry["type"],
                    ras_commit_bb_idx=entry["rasBbIdx"],
                )
            )

        # BTB update (if actually taken and not updateBTBAtSquash)
        # Spec Section 2.11: Skip BTB update for returns when
        # !requiresBTBHit, and for indirects when ipred is available
        # P1 mechanism #1: also gate on observed direction (do not install a
        # predominantly-not-taken branch).
        if (
            entry["actuallyTaken"]
            and not s.cfg_update_btb_at_squash
            and s._btb_install_allowed(entry, tid)
        ):
            skip_btb_update = False
            if (
                not s.cfg_requires_btb_hit
                and entry["type"] == BranchType.Return
            ):
                skip_btb_update = True
            if (
                not s.cfg_requires_btb_hit
                and s.cfg_ipred_enabled
                and entry["type"]
                in (
                    BranchType.IndirectCond,
                    BranchType.IndirectUncond,
                    BranchType.CallIndirect,
                )
            ):
                skip_btb_update = True

            if not skip_btb_update:
                s.btb_update_req(
                    BTBUpdateReq(
                        btb_update_valid=True,
                        btb_update_pc=entry["pc"],
                        btb_update_tid=tid,
                        btb_update_target=entry["target"],
                        btb_update_type=entry["type"],
                        btb_update_is_call=entry["call"],
                        btb_update_is_return=(
                            entry["type"] == BranchType.Return
                        ),
                        btb_update_is_indirect=(
                            entry["type"]
                            in (
                                BranchType.IndirectCond,
                                BranchType.IndirectUncond,
                                BranchType.CallIndirect,
                            )
                        ),
                        btb_update_is_uncond=entry["uncond"],
                        btb_update_inst_size=entry["inst_size"],
                    )
                )

        # Spec Section 3.6: Increment mispredict counter on commit
        mispredict = entry["mispredict"]
        # Per-class mispredict counters (extensible perf facility).  The
        # committing head's branch type identifies the class; the cpred
        # counter covers conditional branches (DirectCond), RAS covers
        # Return, indirect covers IndirectCond/IndirectUncond/CallIndirect.
        # Written into _next_* accumulators (committed by @update_ff),
        # consistent with the R14b single-writer rule (this helper is only
        # called from up_bpu_comb).
        if mispredict:
            _m_bt = entry.get("type", BranchType.NoBranch)
            if _m_bt == BranchType.Return:
                s._next_perf_ras_mispred += 1
            elif _m_bt in (
                BranchType.IndirectCond,
                BranchType.IndirectUncond,
                BranchType.CallIndirect,
            ):
                s._next_perf_indirect_mispred += 1
            elif _m_bt == BranchType.DirectCond:
                # Perf-counter honesty (grill 2026-09-09, frozen): the
                # cpred_mispred_squash metric must count only rows where a REAL
                # type-1 corrective squash occurred (the branch resolved wrong
                # AND caused a fetch redirect).  The discriminator is the
                # endBlocked flag — set ONLY by a type-1 corrective squash
                # (_do_squash, bpred_unit_cl.py).  Type-2 placeholder rows and
                # promoted-in-place rows are allocated with mispredict=True at
                # _do_placeholder_alloc but endBlocked=False (no corrective
                # squash, no redirect); they must be EXCLUDED from this counter
                # (observability-only — no timing/behavior change).
                if entry.get("endBlocked", False):
                    s._next_perf_cpred_mispred += 1

        # Release history entry (buffered through StorageManager interface).
        # The ADR 0016 train+free gate at the top has already held non-block-end
        # targets (they train AND free nothing); reaching here means this IS a
        # block-end, so the head frees normally.
        s.hist_release_head(tid)

        # Walk completes when the released entry was the target
        if curr == target_bb_idx:
            s._next_update_fsm_active[tid] = False
            s._next_update_fsm_target[tid] = s._cfg_INVALID

        # Perf-counter honesty (grill 2026-09-09, frozen): the aggregate
        # bpu_perf_mispredicts counter (the _next_perf_mispredicts accumulator
        # fed by this return value) must count only rows where a real type-1
        # corrective squash occurred, exactly like the cpred class gate above.
        # Type-2 placeholder/promoted rows are allocated with mispredict=True
        # but endBlocked=False (no corrective squash); the endBlocked flag is
        # set ONLY by a type-1 corrective squash (_do_squash).  The per-class
        # counters use the local `mispredict` (they keep their existing
        # semantics); this gates only the aggregate.  Observability-only.
        return mispredict and entry.get("endBlocked", False)

    def _cpred_squash_to_all(s, tid):
        """P3 INVALID-idx edge (plan-set item 2): squash_to(INVALID) truncates
        the WHOLE cPred checkpoint SM — free every checkpoint row. Implemented
        as a StorageManager clear(tid) pending op (ADR 0004 pattern: buffered
        now, applied by the SM's @update_ff). NEVER a no-op — that would
        re-leak the younger checkpoints."""
        s.cpred.chkpt.clear(tid)

    def _bulk_squash_to(s, tid, bb_idx):
        """O(1) bulk squash_to helper used by type=0/1 squashes.

        P3 mechanism (plan-set 2026-08-21, user-grilled): with record-all-idxs,
        EVERY hist entry carries each predictor's CURRENT checkpoint idx (own
        new idx when it allocated; inherited head otherwise; INVALID -1 only
        when that SM was empty at anchor alloc). The squash therefore reads the
        ANCHOR entry's three recorded idxs and issues exactly ONE truncate per
        predictor:
          valid idx   -> cpred/ras/ipred squash_to(idx): keeps the anchor's
                         snapshot row and frees ALL checkpoints younger than it
                         (ADR 0014 1:1 hist<->checkpoint discipline) — exactly
                         the checkpoints of the hist chain being freed.
          INVALID idx -> the checkpoint SM was empty at anchor alloc; any rows
                         present now are all younger garbage -> truncate the
                         WHOLE SM (clear). Never a no-op.
        Then releases the freed hist chain itself via StorageManager.squash_to.
        Constant work (3 calls) per bulk squash; all ops are CalleeIfcCL method
        calls from this @update_once path, committed by sub-predictor /
        StorageManager @update_ff blocks.
        """
        if bb_idx < 0 or bb_idx >= s.cfg_max_hist_depth:
            return

        # Hygiene (B3, 2026-09-12): mirror the hist side's Tolerant
        # no-op.  When the anchor row is unreachable (released or
        # squashed past), hist_squash_to below is a no-op — but the
        # predictor truncations keyed by the anchor's recorded
        # checkpoint may still free in THEIR lists, stripping
        # checkpoints from rows that remain live on the hist side
        # (measured: two live BBs sharing one checkpoint slot).
        # Gate all predictor truncations on reachability.
        if not s.hist_is_reachable(tid, bb_idx):
            return

        entry = s.hist_get_by_index(bb_idx)
        if entry is None or not entry["valid"]:
            return

        # cPred squash_to (INVALID idx -> truncate whole checkpoint SM)
        if entry["condBbIdx"] >= 0:
            s.cpred_squash_to_req(
                CPredSquashToReq(
                    cPred_squash_to_valid=True,
                    cPred_squash_to_tid=tid,
                    cPred_squash_to_bb_idx=entry["condBbIdx"],
                )
            )
        else:
            # Hygiene (B3, 2026-09-12): the anchor row carries no cond
            # checkpoint (its creation-time alloc failed).  The whole-SM
            # clear frees checkpoints that still belong to LIVE rows
            # (measured: two live BBs sharing one slot).  Skip the
            # truncate — the pool may stay pinned longer, but no
            # wrongful frees.  (Same-class ras/ipred clears untouched.)
            pass

        # RAS squash_to (INVALID idx -> truncate whole checkpoint SM)
        if entry["rasBbIdx"] >= 0:
            s.ras_squash_to_req(
                RASSquashToReq(
                    ras_squash_to_valid=True,
                    ras_squash_to_tid=tid,
                    ras_squash_to_bb_idx=entry["rasBbIdx"],
                )
            )
        else:
            s.ras.ckpt_sram.clear(tid)

        # iPred squash_to (INVALID idx -> truncate whole checkpoint SM)
        if s.cfg_ipred_enabled:
            if entry["indBbIdx"] >= 0:
                s.ipred_squash_to_req(
                    IPredSquashToReq(
                        iPred_squash_to_valid=True,
                        iPred_squash_to_tid=tid,
                        iPred_squash_to_bb_idx=entry["indBbIdx"],
                    )
                )
            else:
                s.ipred.ckpt_sram.clear(tid)

        # Release all history buffer entries after bb_idx
        s.hist_squash_to(tid, bb_idx)

    def _do_squash(s, req):
        _vand_ca_scan(s, req)
        """Frontend Block Spec Section 3.5.3: Unified squash flow.

        type=0 (simple/bulk): keep anchor entry at bb_idx, free all
        younger history entries and restore sub-predictor checkpoints.

        type=1 (corrective): same as type=0 plus mark the anchor entry
        as a mispredict and re-train/correct sub-predictors.

        type=2 (placeholder): insert a placeholder entry after the
        anchor, clone the cpred checkpoint, and update the BTB. No
        younger entries are removed.
        """
        if not req.bpu_squash_valid:
            return

        tid = req.bpu_squash_tid
        bb_idx = req.bpu_squash_bb_idx
        squash_type = req.bpu_squash_type

        # Perf-counter honesty (grill 2026-09-09, frozen): surface the REAL
        # BTB-miss-then-taken fetch-redirect cost as its own signal.  A type-1
        # corrective squash of a branch that had NO predict-time cpred lookup
        # (placeholder / promoted-in-place row, or no row at all — BTB miss
        # means never predicted at fetch) and resolved TAKEN is a real fetch
        # redirect + ROB squash: the ~400-event class.  Count it here, across
        # all branch types, as its own counter so the honest cpred_mispred
        # counter (gated on endBlocked=True at commit) does not hide it.
        # Observability-only: no timing/behavior change.
        #
        # The no-lookup test mirrors the _cpred_no_lookup provenance check in
        # the type-1 corrective path below (condOwnAlloc=False placeholder, or
        # pc != predict-time owner = promoted in place).  An INVALID anchor
        # (hist row already released) also means the branch was never predicted
        # at fetch — a BTB-miss redirect.
        if squash_type == 1 and req.bpu_squash_taken:
            _bl_nlk = True
            if 0 <= bb_idx < s.cfg_max_hist_depth:
                _bl_entry = s.hist_get_by_index(bb_idx)
                if _bl_entry is not None and _bl_entry.get("valid", False):
                    _bl_own = _bl_entry.get("condOwnAlloc", True)
                    _bl_nlk = (not _bl_own) or (
                        _u64(req.bpu_squash_pc)
                        != _u64(_bl_entry.get("pc", -1))
                    )
            if _bl_nlk:
                s._next_perf_cpred_btb_miss_redirect += 1

        # Placeholder allocation (type=2) does not squash younger entries and
        # does NOT require a valid anchor entry: the entry was PRE-ALLOCATED
        # by _buffer_squash (insert_after handles INVALID/empty by inserting
        # at the head), and _do_placeholder_alloc fills it.  The anchor entry
        # (if valid) is only used to clone condBbIdx — when invalid, the
        # placeholder gets condBbIdx=-1 (gshare trains with the current GHR).
        if squash_type == 2:
            entry = None
            if 0 <= bb_idx < s.cfg_max_hist_depth:
                entry = s.hist_get_by_index(bb_idx)
            s._do_placeholder_alloc(req, entry)
            return

        if bb_idx < 0 or bb_idx >= s.cfg_max_hist_depth:
            return

        entry = s.hist_get_by_index(bb_idx)
        _promoted = False
        if entry is None or not entry["valid"]:
            # RESOLVE-TIME PROMOTION (ADR-0023 point 3/4; ADR-0015
            # Consequence: "for a truly anchor-less taken branch, the
            # resolve-squash must allocate the row").  The decode-time type-2
            # placeholder was REMOVED (ADR-0015 §1), so a no-lookup (BTB-
            # missed) branch that resolves TAKEN carries a ROB bb_idx naming
            # no valid row.  Give the branch its OWN row, train/correct
            # through it, and install the BTB.  Type-0/simple squashes with an
            # invalid anchor are NOT promotions (trap/resteer rollbacks with
            # nothing to train) and return silently.
            if squash_type != 1:
                return
            try:
                _promo_data = _make_hist_entry()
                _promo_data.update(
                    {
                        "valid": True,
                        "type": req.bpu_squash_branch_type,
                        "condOwnAlloc": False,
                        "call": req.bpu_squash_is_call,
                        "uncond": req.bpu_squash_is_uncond,
                        "mispredict": True,
                        "endBlocked": True,
                        "condBbIdx": -1,
                        "rasBbIdx": -1,
                        "indBbIdx": -1,
                        "pc": req.bpu_squash_pc,
                        "target": req.bpu_squash_target,
                        "actuallyTaken": req.bpu_squash_taken,
                        "cpredSquashTrained": True,
                        "seqnum": 0,
                        "inst_size": req.bpu_squash_inst_size,
                    }
                )
                # ADR-0023 point 4 (2026-09-10) — implemented 2026-09-12
                # (review_2026-09-12-vand-promotion-restore-ghr-experiment.md
                # §4d/§4e): a promoted COND branch is still a cond branch, so
                # its target row R_{n+1} must carry a real checkpoint —
                # (BB-start GHR << 1) | own_resolved.  The promotion previously
                # created the row with condBbIdx=-1 and NO checkpoint, silently
                # dropping what chkpt_alloc_ghr (a wired-but-never-called API)
                # exists for.  Base term is the live register; the true
                # predict-time read GHR does not survive to this point (§3b/§4c)
                # and carrying it needs an interface change (plan gap, §5).
                # Guard: a checkpoint-pool failure must not crash the squash
                # path — fall back to the legacy condBbIdx=-1 row.
                try:
                    _promo_ghr = (s.cpred_curr_ghr(tid) << 1) | (
                        1 if req.bpu_squash_taken else 0
                    )
                    _promo_slot = s.cpred_chkpt_alloc_ghr(tid, _promo_ghr)
                    if _promo_slot is not None and _promo_slot >= 0:
                        _promo_data["condBbIdx"] = _promo_slot
                        _promo_data["condOwnAlloc"] = True
                except (RuntimeError, AssertionError):
                    pass
                # ADR-0043 hygiene (B3): append at the TAIL so the row sits at
                # the same (youngest) end of the hist list as its checkpoint
                # sits in the ck list — head-insert inverted the (row, ck)
                # order pairing and made later truncations inconsistent.
                bb_idx = _vand_ca_cr(
                    s.hist_alloc(tid, data=_promo_data),
                    _promo_data,
                    "promo-tail",
                )
                entry = s.hist_get_by_index(bb_idx)
                if entry is None or not entry["valid"]:
                    return
            except (RuntimeError, AssertionError):
                # hist full — drop the corrective; the branch re-mispredicts
                # until the pool drains.
                return
            # The promoted row is the newest row; nothing younger is live, so
            # _bulk_squash_to is SKIPPED for it.
            _promoted = True
        else:
            # Type 0/1: bulk squash younger entries and restore checkpoints
            s._bulk_squash_to(tid, bb_idx)

        # Type 1: corrective squash — correct the anchor entry
        if squash_type == 1 or _promoted:
            # Re-read entry (squash_to preserves the anchor)
            entry = s.hist_get_by_index(bb_idx)
            if entry is None or not entry["valid"]:
                return

            # Mark as mispredict
            entry["mispredict"] = True
            # Part 1 (-v- suite cpred leak, 2026-08-25): mark this (oldest)
            # mispredicted branch as an implicit END-OF-BLOCK. The corrective
            # squash just truncated every younger entry (via _bulk_squash_to),
            # so this mispredicted branch is now the effective terminal of its
            # own block. Its commit-walk release (ADR-0016 gate in
            # _do_update_step) then frees its OWN hist + per-predictor
            # checkpoint rows (hist_release_head / chkpt_release_head,
            # ADR-0014 1:1) instead of holding and letting them accumulate.
            entry["endBlocked"] = True
            entry["actuallyTaken"] = req.bpu_squash_taken
            entry["target"] = req.bpu_squash_target
            # M1 (plan-set 2026-09-03 residual #2): capture the PREDICT-TIME
            # owner pc before the ADR-0015 promote-in-place below overwrites
            # entry["pc"].  If the squashing branch's pc differs from this row's
            # predict-time owner, the squashing branch was never cpred-looked-up
            # at predict time (promote-in-place of a foreign row).  Combined with
            # the type-2 placeholder provenance (condOwnAlloc==False), this is the
            # explicit "no predict-time lookup" identity carried to gshare.
            _pred_owner_pc = entry["pc"]
            # ADR-0015 (b)/(c): PROMOTE-IN-PLACE — the type-1 corrective
            # overwrites the shared row's PC with the promoter branch's own
            # pc (the jal's pc on the decode-origin path, the taken cond's
            # pc on the commit-origin path).  This makes each promoter own
            # the shared bb=0 row, so the jal can never leave its target in
            # a cond's row (the 0x2138→0x2160 poison).
            entry["pc"] = req.bpu_squash_pc

            # M1: no-lookup identity from hist-row provenance.  A row whose
            # cPred checkpoint was NOT allocated by its own predict (placeholder,
            # condOwnAlloc==False), OR a row promoted in-place by a branch whose
            # pc != its predict-time owner, had no predict-time cpred lookup.
            # Both are _u64-masked so the CL's unsigned PC representation matches
            # the squash request's, and a real BTB-hit conditional's own squash
            # (same pc, own row) is never mis-classified as no-lookup.
            _cond_own = entry.get("condOwnAlloc", True)
            _cpred_no_lookup = (not _cond_own) or (
                _u64(req.bpu_squash_pc) != _u64(_pred_owner_pc)
            )
            # The corrective squash owns this branch's counter update (gshare
            # trains the counter on the squashed train); record it so the commit
            # walk skips the counter (<=1 per occurrence).
            if _cpred_no_lookup:
                entry["cpredSquashTrained"] = True

            # cPred train with squash=True
            # P1 mechanism #2: keyed on the branch's last-2-byte address.
            _train_pc = _last2byte_key(entry["pc"], req.bpu_squash_inst_size)
            # P1 mechanism #1 (train half): a BTB-miss PLACEHOLDER (condBbIdx
            # = -1) must STILL fire the squashed cPred train — the spec §3.5.3
            # amendment trains the direction counter for an invalid checkpoint,
            # so the counter records the observed direction and a
            # predominantly-taken branch can be admitted to the BTB (and a
            # predominantly-not-taken one stays out).  Before, condBbIdx=-1
            # gated this train OFF entirely (the P1 root cause).
            #
            # ADR-0023 resolve-time promotion (2026-09-10): a PROMOTED
            # anchor-less row (condBbIdx=-1, no checkpoint of its own) must
            # restore the GHR to its PRE-BRANCH value before training, so the
            # direction counter trains at the index the predictor will LATER
            # LOOK UP at.  Without this the train indexes the post-squash
            # scattered running GHR and an always-taken loop branch never
            # saturates (the rvc / stale-FTQ defect).  Under the per-BB model
            # the committed running GHR IS that pre-branch history (all prior
            # branches resolved), so the restore source is `cpred_curr_ghr` —
            # a DIRECT restore, no reconstruction.  The bbidx-OWNER path
            # (condBbIdx>=0) is untouched: its own checkpoint already holds the
            # correct value (restore_valid stays False).
            _restore_valid = False
            _restore_ghr = 0
            if entry["condBbIdx"] < 0:
                _restore_ghr = s.cpred_curr_ghr(tid)
                _restore_valid = True
            s.cpred_train_req(
                CPredTrainReq(
                    cPred_train_valid=True,
                    cPred_train_pc=_train_pc,
                    cPred_train_tid=tid,
                    cPred_train_taken=req.bpu_squash_taken,
                    cPred_train_bb_idx=entry["condBbIdx"],
                    cPred_train_squashed=True,
                    cPred_train_restore_valid=_restore_valid,
                    cPred_train_restore_ghr=_restore_ghr,
                    cPred_train_target=req.bpu_squash_target,
                    cPred_train_no_lookup=_cpred_no_lookup,
                    cPred_train_uncond=entry["uncond"],
                )
            )
            # FIXC: resolve the post-squash GHR with the ACTUAL direction
            # and arm the next prediction to allocate its own BB row.
            _vfx_base = s.cpred_curr_ghr(tid)
            _vfx_ck = entry["condBbIdx"]
            if _vfx_ck >= 0:
                _vfx_bg = s.cpred_chkpt_ghr(tid, _vfx_ck)
                if _vfx_bg is not None:
                    _vfx_base = _vfx_bg
            if entry["uncond"]:
                _vfx_res = int(_vfx_base) & 0xFFFFF
            else:
                _vfx_res = (
                    (int(_vfx_base) << 1) | (1 if req.bpu_squash_taken else 0)
                ) & 0xFFFFF
            s._next_vfx_pend[tid] = _vfx_res + 1

            # iPred correct — P3: only for the entry that allocated its OWN
            # iPred checkpoint; an inherited idx is a shared row owned by an
            # older branch and must not be corrected/released twice.
            if (
                s.cfg_ipred_enabled
                and entry["indBbIdx"] >= 0
                and entry.get("indOwnAlloc", False)
            ):
                s.ipred_correct_req(
                    IPredCorrectReq(
                        iPred_correct_valid=True,
                        iPred_correct_pc=entry["pc"],
                        iPred_correct_tid=tid,
                        iPred_correct_taken=req.bpu_squash_taken,
                        iPred_correct_target=req.bpu_squash_target,
                        iPred_correct_br_type=entry["type"],
                        iPred_correct_bb_idx=entry["indBbIdx"],
                    )
                )

            # RAS correction (gated internally on the anchor's own RAS alloc)
            s._ras_correct(entry, req, tid)

            # Plan-set 2026-08-31 R2 (Q3 training fix): record the TRUE
            # decode/commit-known inst_size / branch_type / is_uncond for
            # the branch at corrective training.  The hist entry's fields
            # were set at predict time from the BTB access response, which
            # on a BTB miss (or a 4-byte-aliased hit) defaults a 2-byte
            # compressed c.j to inst_size=1 / DirectCond / uncond=False.
            # Overwrite them with the request's true values so BOTH the
            # BTB update below and the later commit-time walk (_do_update_step)
            # train the branch with its real width and classification.
            entry["inst_size"] = req.bpu_squash_inst_size
            entry["type"] = req.bpu_squash_branch_type
            entry["uncond"] = req.bpu_squash_is_uncond

            # BTB update at corrective squash (Spec 2.5.2 step 7)
            # P1 mechanism #1 (install half): do NOT install a predominantly
            # NOT-taken branch.  The observed direction is the gshare counter
            # at the branch's last-2-byte key: install only when it predicts
            # taken (counter >= 2).  Unconditional branches are always taken
            # and are installed unconditionally.
            _install_ok = s._btb_install_allowed(entry, tid)
            if (
                req.bpu_squash_taken
                and s.cfg_update_btb_at_squash
                and _install_ok
            ):
                s.btb_update_req(
                    BTBUpdateReq(
                        btb_update_valid=True,
                        btb_update_pc=entry["pc"],
                        btb_update_tid=tid,
                        btb_update_target=req.bpu_squash_target,
                        btb_update_type=req.bpu_squash_branch_type,
                        btb_update_is_call=entry["call"],
                        btb_update_is_return=(
                            req.bpu_squash_branch_type == BranchType.Return
                        ),
                        btb_update_is_indirect=(
                            req.bpu_squash_branch_type
                            in (
                                BranchType.IndirectCond,
                                BranchType.IndirectUncond,
                                BranchType.CallIndirect,
                            )
                        ),
                        btb_update_is_uncond=req.bpu_squash_is_uncond,
                        btb_update_inst_size=req.bpu_squash_inst_size,
                    )
                )

    def _btb_install_allowed(s, entry, tid):
        """P1 mechanism #1: the BTB install decision must account for the
        branch's OBSERVED direction — do NOT install a predominantly
        NOT-taken branch (e.g. the SC-success check at 0x208), so it stays
        invisible to the cpred and its correct not-taken 0-shift never enters
        the shared BHR.

        Unconditional branches are always taken → always installed.
        Conditional branches: install only when the gshare direction counter
        (at the branch's last-2-byte key, against the GHR the training uses —
        the entry's own checkpoint snapshot if valid, else the current GHR)
        predicts TAKEN (>= 2).  A BTB-miss placeholder is trained via the
        §3.5.3 amendment (see _do_squash), so a genuinely always-taken branch
        admits itself after its counter saturates; a mostly-not-taken one
        never does.
        """
        if entry.get("uncond", False) or entry.get("call", False):
            return True
        br_type = entry.get("type", BranchType.NoBranch)
        if br_type in (
            BranchType.Return,
            BranchType.CallIndirect,
            BranchType.IndirectCond,
            BranchType.IndirectUncond,
            BranchType.DirectUncond,
        ):
            return True
        _inst_size = entry.get("inst_size", 1)
        # Install-on-first-taken (residual-#4 Q1/Q3, user-merged 2026-09-05):
        # install a conditional branch on its FIRST actually-taken resolution
        # instead of waiting for cpred_counter_at >= 2. ON by default;
        # PYO3_INSTALL_ON_FIRST_TAKEN=0 disables it (back to the >=2 gate).
        import os as _os

        if _os.environ.get("PYO3_INSTALL_ON_FIRST_TAKEN", "1") != "0":
            return True
        _ghr = s.cpred_chkpt_ghr(tid, entry.get("condBbIdx", -1))
        if _ghr is None:
            _ghr = s.cpred_curr_ghr(tid)
        return s.cpred_counter_at(entry["pc"], _inst_size, _ghr) >= 2

    def _do_placeholder_alloc(s, req, anchor_entry):
        """BPredUnit Block Spec Section 3.6: Placeholder allocation.

        The hist_buf entry was PRE-ALLOCATED by _buffer_squash (Layer-1
        callee, same-cycle index reservation via insert_after). This method
        fills the pre-allocated entry's data (via write_entry) and updates
        the BTB with the corrected target. The placeholder is marked as a
        mispredict so commit-time update will train predictors.

        If the entry was NOT pre-allocated (e.g. a caller invoked the squash
        without going through _buffer_squash, or pre-allocation failed),
        falls back to insert_after for robustness.
        """
        tid = req.bpu_squash_tid
        anchor_bb_idx = req.bpu_squash_bb_idx

        # P3 record-all-idxs (plan-set item 2, placeholder bullet): the
        # placeholder INHERITS the anchor's CURRENT recorded idxs like any
        # non-allocating entry — no checkpoint row is cloned. The checkpoint
        # row (if any) stays OWNED by the anchor and is released exactly once
        # (anchor commit or squash truncation); the placeholder's inherited
        # idx never triggers a second release (commit walk gates on
        # condOwnAlloc/rasOwnAlloc/indOwnAlloc). INVALID (-1) is inherited
        # as-is: the gshare squashed train then falls back to the current GHR
        # (§3.5.3 amendment).
        _ph_cond = -1
        _ph_ras = -1
        _ph_ind = -1
        if anchor_entry is not None and anchor_entry.get("valid", False):
            _ph_cond = anchor_entry["condBbIdx"]
            _ph_ras = anchor_entry["rasBbIdx"]
            _ph_ind = anchor_entry["indBbIdx"]

        placeholder_data = _make_hist_entry()
        placeholder_data.update(
            {
                "valid": True,
                "type": req.bpu_squash_branch_type,
                "condOwnAlloc": False,
                "call": req.bpu_squash_is_call,
                "uncond": req.bpu_squash_is_uncond,
                "mispredict": True,
                "condBbIdx": _ph_cond,
                "rasBbIdx": _ph_ras,
                "indBbIdx": _ph_ind,
                "pc": req.bpu_squash_pc,
                "target": req.bpu_squash_target,
                "actuallyTaken": req.bpu_squash_taken,
                "seqnum": 0,
                "inst_size": req.bpu_squash_inst_size,
            }
        )

        prealloc_idx = s._pending_squash_prealloc_bb_idx[tid]
        if (
            prealloc_idx != s._cfg_INVALID
            and 0 <= prealloc_idx < s.cfg_max_hist_depth
        ):
            # Pre-allocated by _buffer_squash — fill the entry (no second insert).
            s.hist_write_entry(prealloc_idx, placeholder_data)
            # Record as the last placeholder for this thread (persistent, so a
            # later re-decode of the same branch PC reuses it).  fv-strict R15:
            # write the @update_once-owned working copy; @update_ff commits it
            # to the _state_ anchor (see the declaration comment).
            s._next_last_placeholder_bb_idx[tid] = prealloc_idx
        else:
            # Fallback: not pre-allocated (e.g. the StorageManager was full at
            # _buffer_squash time and the BAC is retrying, or a caller bypassed
            # _buffer_squash) — insert now.  If the hist is still full, skip
            # the placeholder gracefully (the BAC will retry via §3.8).
            try:
                s.hist_insert_after(tid, anchor_bb_idx, placeholder_data)
            except (RuntimeError, AssertionError):
                pass

        # Update BTB with the corrected target when updateBTBAtSquash is set.
        # Gated on actually_taken: a NOT-taken conditional check-branch (e.g.
        # a bne that passes and falls through) must NOT be installed with its
        # fail target — the BTB hit would make the BAC detect it as a taken
        # branch on the next fetch, redirecting to the fail label on a
        # wrong-path storm.  The taken branches are trained by the corrective
        # squash (Part B) and the commit-time walk.
        # P1 mechanism #1 (install half): additionally, do NOT install a
        # predominantly-not-taken branch (observed direction = gshare counter).
        if req.bpu_squash_taken and s.cfg_update_btb_at_squash:
            _ph_entry = {
                "pc": req.bpu_squash_pc,
                "inst_size": req.bpu_squash_inst_size,
                "type": req.bpu_squash_branch_type,
                "uncond": req.bpu_squash_is_uncond,
                "call": req.bpu_squash_is_call,
                "condBbIdx": placeholder_data.get("condBbIdx", -1),
            }
            _install_ok = s._btb_install_allowed(_ph_entry, tid)
        else:
            _install_ok = False
        if req.bpu_squash_taken and s.cfg_update_btb_at_squash and _install_ok:
            s.btb_update_req(
                BTBUpdateReq(
                    btb_update_valid=True,
                    btb_update_pc=req.bpu_squash_pc,
                    btb_update_tid=tid,
                    btb_update_target=req.bpu_squash_target,
                    btb_update_type=req.bpu_squash_branch_type,
                    btb_update_is_call=req.bpu_squash_is_call,
                    btb_update_is_return=(
                        req.bpu_squash_branch_type == BranchType.Return
                    ),
                    btb_update_is_indirect=(
                        req.bpu_squash_branch_type
                        in (
                            BranchType.IndirectCond,
                            BranchType.IndirectUncond,
                            BranchType.CallIndirect,
                        )
                    ),
                    btb_update_is_uncond=req.bpu_squash_is_uncond,
                    btb_update_inst_size=req.bpu_squash_inst_size,
                )
            )

    def _ras_correct(s, entry, req, tid):
        """RAS correction logic (BPredUnit Block Spec Section 2.5.2).

        After bulk squash_to restores RAS state to the checkpoint at
        bb_idx, only actuallyTaken=True cases need correction:

        Case 1: actuallyTaken=True, rasBbIdx=-1 → push (call) or pop (return)
        Case 2: actuallyTaken=True, rasBbIdx>=0 → no correction
        Case 3: actuallyTaken=False, rasBbIdx=-1 → no correction
        Case 4 (actuallyTaken=False, rasBbIdx>=0) is now handled by
        the bulk squash_to — the RAS state is already restored to the
        pre-prediction checkpoint, so no additional correction is needed.
        """
        actually_taken = req.bpu_squash_taken
        ras_idx = entry["rasBbIdx"]

        # P3: Case 1 fires a NEW push/pop, which allocates a fresh checkpoint —
        # only valid for an entry that allocated its own RAS checkpoint (the
        # mispredicted call/return itself). An inherited idx means the anchor is
        # a non-allocating entry (e.g. a placeholder); the bulk squash_to above
        # has already restored the owning branch's RAS state.
        if ras_idx >= 0 and not entry.get("rasOwnAlloc", False):
            return

        if actually_taken and ras_idx == -1:
            # Case 1: push (call) or pop (return)
            if entry["call"]:
                s.ras_push_req(
                    RASPushReq(
                        ras_push_valid=True,
                        ras_push_tid=tid,
                        ras_push_return_addr=entry["pc"] + 4,
                    )
                )
            elif entry["type"] == BranchType.Return:
                s.ras_pop_req(
                    RASPopReq(
                        ras_pop_valid=True,
                        ras_pop_tid=tid,
                    )
                )
        # Cases 2 and 3: no correction needed
        # Case 4: handled by bulk squash_to (no additional correction)
