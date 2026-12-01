"""ScoreboardCL — Centralized readiness tracker CL component.

Spec reference: Scoreboard_Block_Spec.md (all sections)

Holds one ready-bit per physical register (flat bit-vector state_regScoreBoard).
Thread-agnostic shared structure (Spec §2.1). Three write methods buffer to
pending_* (Layer 1); one read method is pure combinational with same-cycle
squash + intra-group RAW bypass (Spec §3.4, §4.4).

5-Layer Design Pattern (pymtl3-modeling skill):
  Layer 1: CalleeIfcCL methods (unsetReg/setReg/setRegSquash/getReg) → pending_*
           getReg reads state_* + pending_sq_set/pending_unset bypass
  Layer 5: @update_ff up_commit — commits pending_* → state_* via priority
           arbitration (squash > unset > wb), clears pending_*.valid

Per-slot CalleeIfcCL methods (Spec §2.2 positional indexing):
  - unsetReg_<i>_<d>:    i ∈ [0,MaxRenameWidth), d ∈ [0,MaxDestRegs)
  - setReg_<w>_<d>:      w ∈ [0,SbWbSetPeak_Int), d ∈ [0,MaxDestRegs)
                         (legacy lane labels; ADR-0057 §7 routes the
                         request by its register class, not by lane)
  - setRegSquash_<s>_<d>:s ∈ [0,SquashWidth),     d ∈ [0,MaxDestRegs)
  - getReg_<i>_<s>:      i ∈ [0,MaxRenameWidth), s ∈ [0,MaxSrcRegs)

ADR-0057 §7: pending_wb_set is partitioned per register class, each
partition sized at the class's production peak (all writers of the class
completing in one cycle).  The bundle wb_set ports take ALL requests —
acceptance >= peak by construction — and a residual overflow is an
invariant failure that RAISES (the pre-ADR code fell off the slot scan
silently, losing the wakeup).  The ready bit-vector stays flat.

cl_checker --fv-strict compliance:
  - All @update_ff loops use `for i in range(N)` with compile-time N (R_FV02)
  - No getattr() inside @update_ff (R_FV08) — explicit per-priority-tier loops
  - const_func helpers for state/pending init (R_FV12)
  - R17 reset values match construct init via same const_func calls
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
    update_once,
)

from .interfaces.rename_scoreboard_ifc import (
    SBQueryResp,
    SBSetProducerReq,
    SBSetSquashReq,
    SBUnsetReq,
)
from .interfaces.rename_scoreboard_vec_ifc import (
    RenameScoreboardQueryReq,
    RenameScoreboardQueryResp,
    RenameScoreboardSetReq,
    RenameScoreboardUnsetReq,
)
from .interfaces.types import (
    REG_CLASS_MISC,
    PhysRegId,
)
from .interfaces.wb_scoreboard_ifc import SBSetReq
from .params import O3Params as P


class ScoreboardCL(Component):
    """Scoreboard CL (Spec: Scoreboard_Block_Spec.md).

    Flat bit-vector state_regScoreBoard[NumPhysRegs]. Three write sources
    (unset/wb/squash) with priority arbitration in @update_ff. Combinational
    getReg with same-cycle squash + unset bypass.

    Layer 1: unsetReg/setReg/setRegSquash/getReg CalleeIfcCL methods
    Layer 5: up_commit @update_ff — priority commit + clear pending
    """

    def construct(
        s,
        cfg_num_int=P.NumPhysIntRegs,
        cfg_num_float=P.NumPhysFloatRegs,
        cfg_num_vec=P.NumPhysVecRegs,
        cfg_num_vecelem=P.NumPhysVecElemRegs,
        cfg_num_vecpred=P.NumPhysVecPredRegs,
        cfg_num_mat=P.NumPhysMatRegs,
        cfg_num_cc=P.NumPhysCCRegs,
        # D9: the renamable fflags class occupies a flat-index slice between
        # CC and Misc in the Scoreboard's flat bit-vector (Spec §2.1).
        cfg_num_fflags=P.NumPhysFFlagsRegs,
        cfg_num_misc=P.MaxMiscRegs,
        cfg_max_rename_width=P.MaxWidth,
        # ADR-0057 §7: per-class production peaks sizing the pending_wb_set
        # partitions.  cfg_wb_lanes keeps the legacy per-slot setReg port
        # count (widest class peak); the lane index no longer sizes or
        # routes anything.
        cfg_wb_peak_int=P.SbWbSetPeak_Int,
        cfg_wb_peak_float=P.SbWbSetPeak_Float,
        cfg_wb_peak_vec=P.SbWbSetPeak_Vec,
        cfg_wb_peak_fflags=P.SbWbSetPeak_FFlags,
        cfg_wb_peak_small=P.SbWbSetPeak_Small,
        cfg_wb_lanes=P.SbWbSetPeak_Int,
        cfg_squash_width=P.SquashWidth,
        cfg_max_dest_regs=P.MaxDestRegs,
        cfg_max_src_regs=P.MaxSrcRegs,
    ):
        # -------------------------------------------------------------------
        # Configuration parameters (Spec §7). Stored as cfg_* (only
        # assigned in construct, never modified in @update_ff/@update_once).
        # -------------------------------------------------------------------
        s.cfg_num_int = cfg_num_int
        s.cfg_num_float = cfg_num_float
        s.cfg_num_vec = cfg_num_vec
        s.cfg_num_vecelem = cfg_num_vecelem
        s.cfg_num_vecpred = cfg_num_vecpred
        s.cfg_num_mat = cfg_num_mat
        s.cfg_num_cc = cfg_num_cc
        s.cfg_num_fflags = cfg_num_fflags
        s.cfg_num_misc = cfg_num_misc
        s.cfg_max_rename_width = cfg_max_rename_width
        s.cfg_wb_lanes = cfg_wb_lanes
        s.cfg_squash_width = cfg_squash_width
        # ADR-0057 §7: per-class production peaks, in REG_CLASS order
        # (Int, Float, Vec, VecElem, VecPred, Mat, CC, FFlags, Misc).
        s.cfg_wb_peak_per_class = [
            cfg_wb_peak_int,
            cfg_wb_peak_float,
            cfg_wb_peak_vec,
            cfg_wb_peak_small,
            cfg_wb_peak_small,
            cfg_wb_peak_small,
            cfg_wb_peak_small,
            cfg_wb_peak_fflags,
            cfg_wb_peak_small,
        ]
        # Flat-index range per class (same class order), from the class
        # sizes: a request's class is determined from its flat index
        # range, because the FUPool/LSQ producers pass bare flat indices.
        _class_sizes = [
            cfg_num_int,
            cfg_num_float,
            cfg_num_vec,
            cfg_num_vecelem,
            cfg_num_vecpred,
            cfg_num_mat,
            cfg_num_cc,
            cfg_num_fflags,
            cfg_num_misc,
        ]
        s.cfg_wb_class_base = [0] * 9
        for _c in range(1, 9):
            s.cfg_wb_class_base[_c] = (
                s.cfg_wb_class_base[_c - 1] + _class_sizes[_c - 1]
            )
        s.cfg_wb_class_size = list(_class_sizes)
        # pending_wb_set partition per class: segment base/size within
        # the one flat pending array (up_commit's arbitration is
        # unchanged — it scans the whole array; only PLACEMENT is
        # partitioned).
        s.cfg_wb_seg_base = [0] * 9
        for _c in range(1, 9):
            s.cfg_wb_seg_base[_c] = s.cfg_wb_seg_base[
                _c - 1
            ] + s.cfg_wb_peak_per_class[_c - 1]
        s.cfg_wb_seg_size = list(s.cfg_wb_peak_per_class)
        s.cfg_max_dest_regs = cfg_max_dest_regs
        s.cfg_max_src_regs = cfg_max_src_regs

        # Total renameable + misc count (Spec §2.1, §7)
        s.cfg_num_renameable = (
            cfg_num_int
            + cfg_num_float
            + cfg_num_vec
            + cfg_num_vecelem
            + cfg_num_vecpred
            + cfg_num_mat
            + cfg_num_cc
            + cfg_num_fflags
        )
        s.cfg_num_phys_regs = s.cfg_num_renameable + cfg_num_misc
        # Misc flat-index base (Spec §2.1)
        s.cfg_misc_base = s.cfg_num_renameable

        # Pending-slot dimensions (Spec §2.2)
        s.cfg_pending_unset_size = cfg_max_rename_width * cfg_max_dest_regs
        # ADR-0057 §7: the wb set's size is the SUM of the per-class
        # production-peak partitions (one slot per register write; a
        # request is one register, so a class needs peak[cls] slots).
        s.cfg_pending_wb_set_size = sum(s.cfg_wb_peak_per_class)
        s.cfg_pending_sq_set_size = cfg_squash_width * cfg_max_dest_regs
        # ADR 0033 §2: pending_set_producer sized to match Dispatch's per-inst
        # dest-reg fanout (MaxRenameWidth * MaxDestRegs), mirroring pending_unset.
        s.cfg_pending_set_producer_size = (
            cfg_max_rename_width * cfg_max_dest_regs
        )

        # -------------------------------------------------------------------
        # Layer 5: state_reg_scoreboard (Spec §2.1, §3.5)
        # Flat bit-vector of NumPhysRegs entries; 1=ready, 0=busy.
        # Init all-1 (Spec §2.1 invariant: free regs always 1).
        #
        # R_FV12: const_func helper for init (no comprehensions in construct).
        # R17: same const_func call in @update_ff reset branch.
        # -------------------------------------------------------------------

        # cl_check: const_func
        def _make_state_all_ones():
            """Init state_reg_scoreboard to all-1 (Spec §2.1, §3.6).

            R_FV12: const_func — pure (no s.* writes, no ifc calls).
            R_FV02: no range() here, only [1] * s.cfg_num_phys_regs.
            """
            return [1] * s.cfg_num_phys_regs

        # cl_check: const_func
        def _make_is_always_ready():
            """Init is_always_ready LUT (Spec §2.3).

            True for misc-class flat indices (serializing registers);
            False for all renameable classes. Default: all misc regs are
            serializing (RISC-V); ISA overrides may clear specific misc regs
            (ARM non-serializable misc — not exercised in default CL model).

            R_FV12: const_func — pure.
            """
            lut = [False] * s.cfg_num_phys_regs
            for i in range(s.cfg_misc_base, s.cfg_num_phys_regs):
                lut[i] = True
            return lut

        s.state_reg_scoreboard = _make_state_all_ones()
        # cfg_ prefix: static LUT, never modified after construct (Spec §2.3).
        # R_VAR: cfg_ prefix recognized for construct-time constants.
        s.cfg_is_always_ready = _make_is_always_ready()

        # -------------------------------------------------------------------
        # Layer 1: pending_* buffers (Spec §2.2)
        # Fixed-size per-slot buffers; positional indexing per §2.2.
        # Each entry is a SBUnsetReq / SBSetReq / SBSetSquashReq record.
        # Layer 1 (CalleeIfcCL) writes; Layer 5 (@update_ff) commits & clears.
        #
        # R_FV02: per-priority-tier const_funcs read s.cfg_* directly as
        # range() bound (s.<cfg_var> accepted by R_FV02 _is_constant_bound).
        # -------------------------------------------------------------------

        # cl_check: const_func
        def _make_pending_unset():
            """Init pending_unset (Spec §2.2).

            R_FV12: const_func — pure.
            """
            result = [None] * s.cfg_pending_unset_size
            for i in range(s.cfg_pending_unset_size):
                result[i] = SBUnsetReq()
            return result

        # cl_check: const_func
        def _make_pending_wb_set():
            """Init pending_wb_set (Spec §2.2).

            R_FV12: const_func — pure.
            """
            result = [None] * s.cfg_pending_wb_set_size
            for i in range(s.cfg_pending_wb_set_size):
                result[i] = SBSetReq()
            return result

        # cl_check: const_func
        def _make_pending_sq_set():
            """Init pending_sq_set (Spec §2.2).

            R_FV12: const_func — pure.
            """
            result = [None] * s.cfg_pending_sq_set_size
            for i in range(s.cfg_pending_sq_set_size):
                result[i] = SBSetSquashReq()
            return result

        s.pending_unset = _make_pending_unset()
        s.pending_wb_set = _make_pending_wb_set()
        s.pending_sq_set = _make_pending_sq_set()

        # -------------------------------------------------------------------
        # ADR 0033 §2: state_producer_id[NumPhysRegs] — per-phys-reg producer
        # IQ global ID. Init all-0 (no producer). Cleared on setReg/setRegSquash,
        # preserved on unsetReg, written by setProducer (Dispatch).
        #
        # R_FV12: const_func helper for init.
        # R17: same const_func call in @update_ff reset branch.
        # -------------------------------------------------------------------

        # cl_check: const_func
        def _make_state_all_zeros():
            """Init state_producer_id to all-0 (ADR 0033 §2).

            R_FV12: const_func — pure (no s.* writes, no ifc calls).
            R_FV02: no range() here, only [0] * s.cfg_num_phys_regs.
            """
            return [0] * s.cfg_num_phys_regs

        # cl_check: const_func
        def _make_pending_set_producer():
            """Init pending_set_producer (ADR 0033 §2).

            R_FV12: const_func — pure.
            """
            result = [None] * s.cfg_pending_set_producer_size
            for i in range(s.cfg_pending_set_producer_size):
                result[i] = SBSetProducerReq()
            return result

        s.state_producer_id = _make_state_all_zeros()
        s.pending_set_producer = _make_pending_set_producer()

        # -------------------------------------------------------------------
        # Explicit reset pulse sb_reset (Spec §1.3, §3.6)
        # CPU control pulse; combines with s.reset in @update_ff.
        #
        # SB-1 fix: modeled as a CalleeIfcCL (like ic_squash) per ADR/
        # CONTEXT.md, NOT a Wire input or plain int. Layer 1 method buffers
        # to pending_sb_reset; Layer 5 (@update_ff) commits pending → state
        # and clears the pending flag.
        # -------------------------------------------------------------------
        s.pending_sb_reset = False  # Layer 1 pending buffer

        # TEMP DEBUG: trace counter for SB_TRACE (increments each @update_ff)
        s._state_sb_trace_cyc = 0

        def _sb_reset_method():
            s.pending_sb_reset = True

        def _sb_reset_rdy():
            # R20: guard against overwriting pending_sb_reset
            return not s.pending_sb_reset

        s.sb_reset = CalleeIfcCL(method=_sb_reset_method, rdy=_sb_reset_rdy)

        # -------------------------------------------------------------------
        # Layer 1: getReg_<i>_<s> combinational CalleeIfcCL (Spec §1.2, §3.4)
        # Returns (state[idx] | sq_bypass) & ~unset_bypass.
        # Same-cycle bypass consults pending_sq_set (squash) and
        # pending_unset (intra-group RAW); NOT pending_wb_set (Spec §3.4).
        #
        # Constraint (Spec §4.4): M(unsetReg_*) < M(getReg_*) and
        # M(setRegSquash_*) < M(getReg_*) — ensures bypass sources are
        # written before getReg reads them.
        # -------------------------------------------------------------------

        # cl_check: const_func
        def _make_sb_query_resp():
            """Init SBQueryResp default (Spec §1.2).

            R_FV12: const_func — pure.
            """
            return SBQueryResp()

        def _make_getReg_method(slot_idx):
            def method(phys_reg):
                idx = phys_reg.flat_index
                # Spec §2.3 short-circuit
                if s.cfg_is_always_ready[idx]:
                    return 1
                # Spec §3.4: sq_bypass = OR over pending_sq_set
                sq_bypass = 0
                for j in range(s.cfg_pending_sq_set_size):
                    if (
                        s.pending_sq_set[j].valid
                        and s.pending_sq_set[j].phys_reg.flat_index == idx
                    ):
                        sq_bypass = 1
                        break
                # Spec §3.4, §4.4: unset_bypass = OR over pending_unset
                unset_bypass = 0
                for j in range(s.cfg_pending_unset_size):
                    if (
                        s.pending_unset[j].valid
                        and s.pending_unset[j].phys_reg.flat_index == idx
                    ):
                        unset_bypass = 1
                        break
                return (
                    s.state_reg_scoreboard[idx] | sq_bypass
                ) & ~unset_bypass

            return method

        def _getReg_rdy():
            # Permanently asserted — Scoreboard is always queryable.
            return True

        # Pre-allocate per-slot SBQueryResp (for CalleeIfcCL Type=R28)
        _query_resp_template = _make_sb_query_resp()

        # Create getReg_<i>_<s> methods
        for i in range(cfg_max_rename_width):
            for src in range(cfg_max_src_regs):
                slot = i * cfg_max_src_regs + src
                setattr(
                    s,
                    f"getReg_{i}_{src}",
                    CalleeIfcCL(
                        method=_make_getReg_method(slot),
                        rdy=_getReg_rdy,
                    ),
                )

        # -------------------------------------------------------------------
        # Layer 1: unsetReg_<i>_<d> CalleeIfcCL (Spec §1.1, §3.1)
        # Buffers to pending_unset[i*MaxDestRegs + d].
        # Short-circuits when is_always_ready[idx] (Spec §2.3).
        # -------------------------------------------------------------------

        def _make_unsetReg_method(slot_idx):
            def method(phys_reg):
                idx = phys_reg.flat_index
                if s.cfg_is_always_ready[idx]:
                    return  # short-circuit: serializing register
                buf = s.pending_unset[slot_idx]
                buf.valid = True
                buf.phys_reg = phys_reg

            return method

        def _unsetReg_rdy():
            return True

        for i in range(cfg_max_rename_width):
            for d in range(cfg_max_dest_regs):
                slot = i * cfg_max_dest_regs + d
                setattr(
                    s,
                    f"unsetReg_{i}_{d}",
                    CalleeIfcCL(
                        method=_make_unsetReg_method(slot),
                        rdy=_unsetReg_rdy,
                    ),
                )

        # -------------------------------------------------------------------
        # ADR-0057 §7: class routing for wb-set placement.  The class of
        # a request is determined from its flat index range (the producers
        # pass bare flat indices); placement takes the first free slot of
        # that class's partition.  A partition with no free slot is an
        # invariant failure — acceptance is sized at the production peak,
        # so overflow cannot be a policy outcome — and RAISES, replacing
        # the pre-ADR silent fall-off-the-scan drop (a lost wakeup).
        # -------------------------------------------------------------------

        def _wb_class_of(flat_index):
            for _c in range(9):
                if (
                    s.cfg_wb_class_base[_c]
                    <= flat_index
                    < s.cfg_wb_class_base[_c] + s.cfg_wb_class_size[_c]
                ):
                    return _c
            return -1

        def _wb_place(phys_reg, flat_index):
            """Place one wb-set request in its class partition.

            Returns the slot used, or -1 for the is_always_ready
            short-circuit (serializing registers carry no pending entry).
            Raises AssertionError on partition overflow.
            """
            if s.cfg_is_always_ready[flat_index]:
                return -1
            cls = _wb_class_of(flat_index)
            assert cls >= 0, (
                "ScoreboardCL ADR-0057 §7: wb-set request names a flat "
                f"index outside every class range (flat={flat_index})"
            )
            base = s.cfg_wb_seg_base[cls]
            for j in range(base, base + s.cfg_wb_seg_size[cls]):
                if not s.pending_wb_set[j].valid:
                    buf = s.pending_wb_set[j]
                    buf.valid = True
                    buf.phys_reg = phys_reg
                    return j
            raise AssertionError(
                "ScoreboardCL ADR-0057 §7: pending_wb_set partition "
                f"overflow for class {cls} (peak="
                f"{s.cfg_wb_seg_size[cls]}, flat={flat_index}). "
                "Acceptance is sized at the production peak, so this is "
                "an invariant failure, not a policy drop: some producer "
                "fired more same-class writes in one cycle than the "
                "class's writers can complete."
            )

        # -------------------------------------------------------------------
        # Layer 1: setReg_<w>_<d> CalleeIfcCL (Spec §1.1, §3.2)
        # ADR-0057 §7: the (w, d) lane is a legacy label only — placement
        # routes by the request's register class (see _wb_place).
        # Short-circuits when is_always_ready[idx].
        # -------------------------------------------------------------------

        def _make_setReg_method(slot_idx):
            def method(phys_reg):
                _wb_place(phys_reg, phys_reg.flat_index)

            return method

        def _setReg_rdy():
            return True

        for w in range(cfg_wb_lanes):
            for d in range(cfg_max_dest_regs):
                slot = w * cfg_max_dest_regs + d
                setattr(
                    s,
                    f"setReg_{w}_{d}",
                    CalleeIfcCL(
                        method=_make_setReg_method(slot),
                        rdy=_setReg_rdy,
                    ),
                )

        # -------------------------------------------------------------------
        # Layer 1: setRegSquash_<s>_<d> CalleeIfcCL (Spec §1.1, §3.3)
        # Buffers to pending_sq_set[s*MaxDestRegs + d].
        # Short-circuits when is_always_ready[idx].
        # -------------------------------------------------------------------

        def _make_setRegSquash_method(slot_idx):
            def method(phys_reg):
                idx = phys_reg.flat_index
                if s.cfg_is_always_ready[idx]:
                    return
                buf = s.pending_sq_set[slot_idx]
                buf.valid = True
                buf.phys_reg = phys_reg

            return method

        def _setRegSquash_rdy():
            return True

        for sq in range(cfg_squash_width):
            for d in range(cfg_max_dest_regs):
                slot = sq * cfg_max_dest_regs + d
                setattr(
                    s,
                    f"setRegSquash_{sq}_{d}",
                    CalleeIfcCL(
                        method=_make_setRegSquash_method(slot),
                        rdy=_setRegSquash_rdy,
                    ),
                )

        # -------------------------------------------------------------------
        # Layer 1 (bundle): ADR 0007 — Bundle-level CalleeIfcCL ports.
        # These accept the vectorized dataclasses from RenameCL
        # (sb_unset / sb_set / sb_query) and the single PhysRegId from
        # WriteBackCL (sb_setReg). Internally dispatch to the same
        # pending_unset / pending_sq_set / pending_wb_set arrays as the
        # per-slot ports. Per-slot ports remain for backwards compat.
        # -------------------------------------------------------------------

        # --- unset_req: bundle from Rename.sb_unset (RenameScoreboardUnsetReq)
        # Iterates sb_unset_valid[] + sb_unset_phys_reg[] and writes to
        # pending_unset[i * MaxDestRegs + d]. Short-circuits serializing regs.
        def _unset_req_method(req):
            _sb_trace_idx = int(os.environ.get("SB_TRACE", "-1"))
            for i in range(cfg_max_rename_width):
                for d in range(cfg_max_dest_regs):
                    slot = i * cfg_max_dest_regs + d
                    if req.sb_unset_valid[slot]:
                        phys = req.sb_unset_phys_reg[slot]
                        idx = phys.flat_index
                        import os as _os_sb

                        if _os_sb.environ.get("BGE_DEBUG") and (
                            idx >= 800 or idx >= s.cfg_num_phys_regs
                        ):
                            print(
                                f"[SB_UNSET] idx={idx} num={s.cfg_num_phys_regs} "
                                f"rc={phys.reg_class} i={phys.index}",
                                flush=True,
                            )
                        if s.cfg_is_always_ready[idx]:
                            continue  # short-circuit serializing register
                        buf = s.pending_unset[slot]
                        buf.valid = True
                        buf.phys_reg = phys
                        if idx == _sb_trace_idx:
                            import sys as _sys

                            print(
                                f"[SB_TRACE cyc={s._state_sb_trace_cyc}] unsetReg(P{idx}) slot={slot} cur_state={s.state_reg_scoreboard[idx]} cur_pid={s.state_producer_id[idx]}",
                                file=_sys.stderr,
                            )

        def _unset_req_rdy():
            # R20: rdy references pending_unset (written by _unset_req_method).
            # The bundle port is rdy when no pending_unset slot is occupied;
            # @update_ff clears all slots at end of cycle (Spec §3.5), so in
            # steady state this is True at the start of each cycle.
            for i in range(s.cfg_pending_unset_size):
                if s.pending_unset[i].valid:
                    return False
            return True

        s.unset_req = CalleeIfcCL(
            method=_unset_req_method,
            rdy=_unset_req_rdy,
        )

        # --- set_req: bundle from Rename.sb_set (RenameScoreboardSetReq)
        # Squash-walk set: marks squashed destination regs ready.
        # Iterates sq_sb_set_valid[] + sq_sb_set_phys_reg[] and writes to
        # pending_sq_set[s * MaxDestRegs + d]. Short-circuits serializing regs.
        def _set_req_method(req):
            _sb_trace_idx = int(os.environ.get("SB_TRACE", "-1"))
            for sq in range(cfg_squash_width):
                for d in range(cfg_max_dest_regs):
                    slot = sq * cfg_max_dest_regs + d
                    if req.sq_sb_set_valid[slot]:
                        phys = req.sq_sb_set_phys_reg[slot]
                        idx = phys.flat_index
                        if s.cfg_is_always_ready[idx]:
                            continue
                        buf = s.pending_sq_set[slot]
                        buf.valid = True
                        buf.phys_reg = phys
                        if idx == _sb_trace_idx:
                            import sys as _sys

                            print(
                                f"[SB_TRACE cyc={s._state_sb_trace_cyc}] setRegSquash(P{idx}) slot={slot} cur_state={s.state_reg_scoreboard[idx]} cur_pid={s.state_producer_id[idx]}",
                                file=_sys.stderr,
                            )

        def _set_req_rdy():
            # R20: rdy references pending_sq_set (written by _set_req_method).
            # The bundle port is rdy when no pending_sq_set slot is occupied;
            # @update_ff clears all slots at end of cycle (Spec §3.5), so in
            # steady state this is True at the start of each cycle.
            for i in range(s.cfg_pending_sq_set_size):
                if s.pending_sq_set[i].valid:
                    return False
            return True

        s.set_req = CalleeIfcCL(
            method=_set_req_method,
            rdy=_set_req_rdy,
        )

        # --- query_req: bundle from Rename.sb_query (RenameScoreboardQueryReq)
        # Returns RenameScoreboardQueryResp. Iterates sb_query_valid[] +
        # sb_query_phys_reg[] and computes per-slot readiness using the same
        # logic as getReg_<i>_<s>: (state | sq_bypass) & ~unset_bypass.
        def _query_req_method(req):
            _sb_trace_idx = int(os.environ.get("SB_TRACE", "-1"))
            # cl_check: allow=R32 -- message-dataclass constructor
            resp = RenameScoreboardQueryResp()
            for i in range(cfg_max_rename_width):
                for src in range(cfg_max_src_regs):
                    slot = i * cfg_max_src_regs + src
                    if not req.sb_query_valid[slot]:
                        resp.sb_query_ready[slot] = False
                        continue
                    phys = req.sb_query_phys_reg[slot]
                    idx = phys.flat_index
                    # Spec §2.3 short-circuit
                    if s.cfg_is_always_ready[idx]:
                        resp.sb_query_ready[slot] = True
                        continue
                    # Spec §3.4: sq_bypass = OR over pending_sq_set
                    sq_bypass = 0
                    for j in range(s.cfg_pending_sq_set_size):
                        if (
                            s.pending_sq_set[j].valid
                            and s.pending_sq_set[j].phys_reg.flat_index == idx
                        ):
                            sq_bypass = 1
                            break
                    # Spec §3.4, §4.4: unset_bypass = OR over pending_unset
                    unset_bypass = 0
                    for j in range(s.cfg_pending_unset_size):
                        if (
                            s.pending_unset[j].valid
                            and s.pending_unset[j].phys_reg.flat_index == idx
                        ):
                            unset_bypass = 1
                            break
                    ready = (
                        s.state_reg_scoreboard[idx] | sq_bypass
                    ) & ~unset_bypass
                    resp.sb_query_ready[slot] = bool(ready)
                    if idx == _sb_trace_idx:
                        import sys as _sys

                        print(
                            f"[SB_TRACE cyc={s._state_sb_trace_cyc}] query(P{idx}) slot={slot} -> ready={bool(ready)} state={s.state_reg_scoreboard[idx]} sq_bp={sq_bypass} un_bp={unset_bypass} pid={s.state_producer_id[idx]}",
                            file=_sys.stderr,
                        )
            return resp

        def _query_req_rdy():
            return True

        s.query_req = CalleeIfcCL(
            method=_query_req_method,
            rdy=_query_req_rdy,
        )

        # --- wb_set_req: single dest reg from FUPool/LSQ sb_setReg
        # ADR-0057 §7: routes to the request's register-class partition
        # (first free slot there); the partition is sized at the class's
        # production peak, so all production requests are accepted and a
        # residual overflow RAISES in _wb_place (the pre-ADR code fell off
        # this scan silently and lost the wakeup). Short-circuits
        # serializing regs.
        #
        # ADR 0025: producers pass dest_phys_reg as a flat_index (int)
        # from WBInfo.dest_phys_reg[d]. Older code passed a PhysRegId.
        # Accept both: int (flat_index) or PhysRegId (.flat_index attr).
        # Internally store a PhysRegId so downstream consumers (Tier 3
        # wb_hit check) can uniformly access .flat_index.
        def _wb_set_req_method(phys_reg):
            _sb_trace_idx = int(os.environ.get("SB_TRACE", "-1"))
            if isinstance(phys_reg, int):
                flat = phys_reg
                # cl_check: allow=R32
                phys_reg = PhysRegId(flat_index=flat)
            else:
                flat = phys_reg.flat_index
            idx = flat
            j = _wb_place(phys_reg, idx)
            if j >= 0 and idx == _sb_trace_idx:
                import sys as _sys

                print(
                    f"[SB_TRACE cyc={s._state_sb_trace_cyc}] setReg(wb)(P{idx}) slot={j} cur_state={s.state_reg_scoreboard[idx]} cur_pid={s.state_producer_id[idx]}",
                    file=_sys.stderr,
                )

        def _wb_set_req_rdy():
            # True when at least one pending_wb_set slot is free.
            for j in range(s.cfg_pending_wb_set_size):
                if not s.pending_wb_set[j].valid:
                    return True
            return False

        s.wb_set_req = CalleeIfcCL(
            method=_wb_set_req_method,
            rdy=_wb_set_req_rdy,
        )
        # ADR 0033 §10 Primary path: wb_set_req_from_lsq — second CalleeIfcCL
        # port routing to the same internal _wb_set_req_method. Required
        # because pymtl3 //= is 1-to-1: FUPool.sb_setReg → wb_set_req and
        # LSQ.sb_setReg → wb_set_req_from_lsq (mirrors IQ's
        # fu_real_complete + fu_real_complete_from_lsq pattern). The LSQ
        # fires sb_setReg for LDA completions at cycle N (D-Cache response,
        # split-merge, forward-hit, translation-fault sites); FUPool fires
        # sb_setReg for non-LDA completions at cycle N (FU completion).
        s.wb_set_req_from_lsq = CalleeIfcCL(
            method=_wb_set_req_method,
            rdy=_wb_set_req_rdy,
        )

        # --- Constraints for bundle ports (mirror per-slot constraints) ---
        # M(unset_req) < M(getReg_*) — intra-group RAW bypass visibility
        # M(set_req) < M(getReg_*) — squash bypass visibility
        # M(wb_set_req) < M(getReg_*) — no constraint needed (wb doesn't bypass)
        bundle_constraints = []
        for gi in range(cfg_max_rename_width):
            for gs in range(cfg_max_src_regs):
                get_port = getattr(s, f"getReg_{gi}_{gs}")
                bundle_constraints.append(M(s.unset_req) < M(get_port))
                bundle_constraints.append(M(s.unset_req.rdy) < M(get_port))
                bundle_constraints.append(M(s.set_req) < M(get_port))
                bundle_constraints.append(M(s.set_req.rdy) < M(get_port))
        # query_req must run AFTER unset_req and set_req (so it sees their
        # pending writes for bypass). Spec §3.4, §4.4.
        for gi in range(cfg_max_rename_width):
            for gs in range(cfg_max_src_regs):
                get_port = getattr(s, f"getReg_{gi}_{gs}")
                bundle_constraints.append(M(s.unset_req) < M(s.query_req))
                bundle_constraints.append(M(s.set_req) < M(s.query_req))
                bundle_constraints.append(M(s.query_req) < M(get_port))
                bundle_constraints.append(M(s.query_req.rdy) < M(get_port))
        if bundle_constraints:
            s.add_constraints(*bundle_constraints)

        # -------------------------------------------------------------------
        # Constraints (Spec §4.4)
        # M(unsetReg_*) < M(getReg_*) — intra-group RAW bypass visibility
        # M(setRegSquash_*) < M(getReg_*) — squash bypass visibility
        # -------------------------------------------------------------------
        constraints_list = []
        for i in range(cfg_max_rename_width):
            for d in range(cfg_max_dest_regs):
                unset_port = getattr(s, f"unsetReg_{i}_{d}")
                for gi in range(cfg_max_rename_width):
                    for gs in range(cfg_max_src_regs):
                        get_port = getattr(s, f"getReg_{gi}_{gs}")
                        constraints_list.append(M(unset_port) < M(get_port))
                        constraints_list.append(
                            M(unset_port.rdy) < M(get_port)
                        )
        for sq in range(cfg_squash_width):
            for d in range(cfg_max_dest_regs):
                sq_port = getattr(s, f"setRegSquash_{sq}_{d}")
                for gi in range(cfg_max_rename_width):
                    for gs in range(cfg_max_src_regs):
                        get_port = getattr(s, f"getReg_{gi}_{gs}")
                        constraints_list.append(M(sq_port) < M(get_port))
                        constraints_list.append(M(sq_port.rdy) < M(get_port))
        if constraints_list:
            s.add_constraints(*constraints_list)

        # -------------------------------------------------------------------
        # ADR 0033 §2, §11: set_producer / get_producer CalleeIfcCL methods.
        #
        # set_producer(flat_index, producer_global_id) — Dispatch → Scoreboard.
        #   Buffers to pending_set_producer (Layer 1); @update_ff commits to
        #   state_producer_id (Layer 5). Buffered — visible next cycle.
        #
        # get_producer(flat_index) -> (ready, producer_id) — combinational query.
        #   Returns the (ready, producer_id) tuple (2026-07-19 grill resolution).
        #   The `ready` bit is the SAME combinational value returned by query_req
        #   (state | sq_bypass) & ~unset_bypass — so a same-cycle setReg/unsetReg
        #   is reflected. The `producer_id` reads state_producer_id with
        #   same-cycle pending_set_producer bypass (mirrors getReg's pending_unset
        #   bypass pattern, Spec §3.4, §4.4).
        #
        #   Sentinel rationale: global IQ ID 0 IS a valid producer (Int
        #   cluster, local_idx=0, base=0). Using `ready` as the guard eliminates
        #   the previous `producer_gid == 0` sentinel collision — Dispatch
        #   checks `if ready: continue` instead of `if producer_gid == 0`.
        #
        # Constraint: M(set_producer) < M(get_producer) — ensures bypass
        # source is written before get_producer reads it.
        # -------------------------------------------------------------------

        def _set_producer_method(flat_index, producer_global_id):
            # Find first free slot in pending_set_producer (positional).
            for j in range(s.cfg_pending_set_producer_size):
                if not s.pending_set_producer[j].valid:
                    buf = s.pending_set_producer[j]
                    buf.valid = True
                    buf.flat_index = flat_index
                    buf.producer_global_id = producer_global_id
                    return
            # No free slot — overflow. Shouldn't happen if Dispatch respects
            # rdy(). Caller is responsible for honoring rdy()=False.

        def _set_producer_rdy():
            # True when at least one pending_set_producer slot is free.
            for j in range(s.cfg_pending_set_producer_size):
                if not s.pending_set_producer[j].valid:
                    return True
            return False

        s.set_producer = CalleeIfcCL(
            method=_set_producer_method,
            rdy=_set_producer_rdy,
        )

        def _get_producer_method(flat_index):
            # ADR 0033 §2: same-cycle bypass of pending_set_producer.
            # Last-writer-wins: iterate in reverse so the most recent
            # setProducer in the same cycle takes precedence.
            for j in range(s.cfg_pending_set_producer_size - 1, -1, -1):
                slot = s.pending_set_producer[j]
                if slot.valid and slot.flat_index == flat_index:
                    pid = slot.producer_global_id
                    break
            else:
                pid = s.state_producer_id[flat_index]
            # Compute ready bit (same logic as query_req/getReg):
            #   ready = (state_reg_scoreboard[flat] | sq_bypass) & ~unset_bypass
            # When ready=True, producer_id is stale (no producer); when
            # ready=False, producer_id is meaningful (0..63, all valid).
            sq_bypass = 0
            for j in range(s.cfg_pending_sq_set_size):
                if (
                    s.pending_sq_set[j].valid
                    and s.pending_sq_set[j].phys_reg.flat_index == flat_index
                ):
                    sq_bypass = 1
                    break
            unset_bypass = 0
            for j in range(s.cfg_pending_unset_size):
                if (
                    s.pending_unset[j].valid
                    and s.pending_unset[j].phys_reg.flat_index == flat_index
                ):
                    unset_bypass = 1
                    break
            ready = (
                s.state_reg_scoreboard[flat_index] | sq_bypass
            ) & ~unset_bypass
            return (ready, pid)

        def _get_producer_rdy():
            # Permanently asserted — Scoreboard is always queryable.
            return True

        s.get_producer = CalleeIfcCL(
            method=_get_producer_method,
            rdy=_get_producer_rdy,
        )

        # -------------------------------------------------------------------
        # ADR 0033 §2, §11: set_producer / get_producer constraint.
        # M(set_producer) < M(get_producer) — same-cycle bypass visibility
        # (mirrors Spec §4.4 M(unsetReg_*) < M(getReg_*) pattern).
        # -------------------------------------------------------------------
        s.add_constraints(
            M(s.set_producer) < M(s.get_producer),
            M(s.set_producer.rdy) < M(s.get_producer),
        )

        # -------------------------------------------------------------------
        # MISSING CONSTRAINT FIX: M(unsetReg_*) < M(get_producer)
        # M(setRegSquash_*) < M(get_producer)
        #
        # get_producer reads pending_unset (unset_bypass) and pending_sq_set
        # (sq_bypass) — the SAME pending lists that getReg reads.  Without
        # these constraints, the scheduler can run get_producer BEFORE
        # unsetReg/setRegSquash, causing get_producer to miss the pending
        # entry and return stale state_reg_scoreboard (ready=True).
        #
        # Symptom (rv64ui-p-sb test 13): branch (bne a4,t2) dispatches
        # without a dependency on lb (load a4) because get_producer returns
        # ready=True for the load's freshly-allocated dest P214 (stale
        # ready bit from a previous instruction that used P214).  The
        # branch issues with the old PRF value (0x6) instead of waiting
        # for the load to write the correct value (0xffffffffffffffcd).
        # -------------------------------------------------------------------
        producer_constraints = []
        for i in range(cfg_max_rename_width):
            for d in range(cfg_max_dest_regs):
                unset_port = getattr(s, f"unsetReg_{i}_{d}")
                producer_constraints.append(M(unset_port) < M(s.get_producer))
                producer_constraints.append(
                    M(unset_port.rdy) < M(s.get_producer)
                )
        for sq in range(cfg_squash_width):
            for d in range(cfg_max_dest_regs):
                sq_port = getattr(s, f"setRegSquash_{sq}_{d}")
                producer_constraints.append(M(sq_port) < M(s.get_producer))
                producer_constraints.append(M(sq_port.rdy) < M(s.get_producer))
        if producer_constraints:
            s.add_constraints(*producer_constraints)

        # -------------------------------------------------------------------
        # BUNDLE PORT constraints: M(unset_req) < M(get_producer)
        #                         M(set_req) < M(get_producer)
        #
        # The per-slot constraints above are INEFFECTIVE because Rename uses
        # the BUNDLE ports (unset_req, set_req), not the per-slot ports
        # (unsetReg_*, setRegSquash_*).  Without these bundle constraints,
        # the scheduler can run get_producer BEFORE unset_req/set_req,
        # causing get_producer to miss the pending_unset/pending_sq_set
        # entries and return stale state_reg_scoreboard (ready=True).
        #
        # Symptom (rv64ui-p-sb): store (sb sp,7(ra)) dispatches without a
        # dependency on its address producer (addi ra,ra,-6) because
        # get_producer returns ready=True for the freshly-allocated dest
        # P18 (stale ready bit from a previous instruction).  The store
        # executes with a stale ra value, computes a wrong address, and
        # writes to the wrong LSQ slot.  The subsequent load (lb t0,0(tp))
        # reads from the correct address but finds no matching store,
        # reading stale memory (0) instead of the stored value (0x98).
        # -------------------------------------------------------------------
        s.add_constraints(
            M(s.unset_req) < M(s.get_producer),
            M(s.unset_req.rdy) < M(s.get_producer),
            M(s.set_req) < M(s.get_producer),
            M(s.set_req.rdy) < M(s.get_producer),
        )

        # -------------------------------------------------------------------
        # Layer 5: @update_ff up_commit (Spec §3.5, §3.6, §4.5)
        # Reset (s.reset OR pending_sb_reset): state all-1, clear all pending.
        # Normal: priority commit per entry (squash > unset > wb), clear pending.
        #
        # SB-1: explicit reset pulse arrives via sb_reset CalleeIfcCL →
        # pending_sb_reset (Layer 1). @update_ff commits it here (Layer 5)
        # and clears the pending flag, mirroring the ic_squash pattern.
        #
        # R16: no interface calls inside @update_ff.
        # R23/R_FV02: all loops use range(s.cfg_*).
        # R_FV08: no getattr() — direct attribute access.
        # R17: reset values match construct init via same const_func calls.
        # -------------------------------------------------------------------
        @update_ff
        def up_commit():
            if s.reset:
                # Spec §3.6: state all-1, all pending cleared.
                # R17: reset values must match construct init — use the
                # same const_func calls (_make_state_all_ones / _make_pending_*).
                s.state_reg_scoreboard = _make_state_all_ones()
                # ADR 0033 §2: clear producer_id on reset.
                s.state_producer_id = _make_state_all_zeros()
                s.pending_unset = _make_pending_unset()
                s.pending_wb_set = _make_pending_wb_set()
                s.pending_sq_set = _make_pending_sq_set()
                s.pending_set_producer = _make_pending_set_producer()
                # SB-1: also clear the sb_reset pending flag on power-on reset.
                s.pending_sb_reset = False
                # R17: reset the trace counter to match construct init (0).
                s._state_sb_trace_cyc = 0
            elif s.pending_sb_reset:
                # Spec §1.3, §3.6: explicit reset pulse from CPU control.
                # Same all-1 reset behavior as s.reset.
                s.state_reg_scoreboard = _make_state_all_ones()
                # ADR 0033 §2: clear producer_id on sb_reset.
                s.state_producer_id = _make_state_all_zeros()
                s.pending_unset = _make_pending_unset()
                s.pending_wb_set = _make_pending_wb_set()
                s.pending_sq_set = _make_pending_sq_set()
                s.pending_set_producer = _make_pending_set_producer()
                # SB-1, Layer 5: clear the pending flag after applying reset.
                s.pending_sb_reset = False
            else:
                # Spec §3.5, §4.5: priority squash > unset > wb
                # For each entry e, compute the winning write.
                #
                # state_reg_scoreboard is a Python list (not a PyMTL3 Wire),
                # so we use direct assignment (not <<=). This matches the
                # PhysRegFile CL pattern (state_int[idx] = value).
                #
                # ADR 0033 §2: also commit pending_set_producer → state_producer_id
                # BEFORE the priority loop, so that setReg/setRegSquash clears
                # (tier 1 and tier 3) override setProducer in the same cycle
                # (WriteBack wins — producer has completed, producer_id is stale).
                # Tier 2 (unset) preserves producer_id per ADR 0033 §2.
                # R_FV08: removed SB_TRACE print() calls (print is forbidden
                # in @update_ff). The trace counter (_state_sb_trace_cyc) is
                # preserved for future use; the SB_TRACE env var is no longer
                # read here.
                for j in range(s.cfg_pending_set_producer_size):
                    if s.pending_set_producer[j].valid:
                        idx = s.pending_set_producer[j].flat_index
                        s.state_producer_id[idx] = s.pending_set_producer[
                            j
                        ].producer_global_id
                # WS-C (2026-11-27): exact-equivalent fast form of the
                # per-register tier scan below it in git history. A register
                # can only change state when a valid pending entry names it,
                # so collect the named indices per tier (one pass over the
                # pending arrays) and apply the SAME priority
                # (squash > unset > wb) to exactly those registers. Registers
                # named by no pending entry receive no assignment in either
                # form; always-ready registers are skipped in both forms.
                _sq_idx = set()
                for j in range(s.cfg_pending_sq_set_size):
                    if s.pending_sq_set[j].valid:
                        _idx = s.pending_sq_set[j].phys_reg.flat_index
                        if 0 <= _idx < s.cfg_num_phys_regs:
                            _sq_idx.add(_idx)
                _unset_idx = set()
                for j in range(s.cfg_pending_unset_size):
                    if s.pending_unset[j].valid:
                        _idx = s.pending_unset[j].phys_reg.flat_index
                        if 0 <= _idx < s.cfg_num_phys_regs:
                            _unset_idx.add(_idx)
                _wb_idx = set()
                for j in range(s.cfg_pending_wb_set_size):
                    if s.pending_wb_set[j].valid:
                        _idx = s.pending_wb_set[j].phys_reg.flat_index
                        if 0 <= _idx < s.cfg_num_phys_regs:
                            _wb_idx.add(_idx)
                for e in _sq_idx | _unset_idx | _wb_idx:
                    # Spec §2.3: serializing registers never updated
                    if s.cfg_is_always_ready[e]:
                        continue
                    # Tier 1: squash-set (state=1, clear producer_id)
                    if e in _sq_idx:
                        s.state_reg_scoreboard[e] = 1
                        # ADR 0033 §2, §8: squash restore clears producer_id.
                        s.state_producer_id[e] = 0
                        continue
                    # Tier 2: unset (state=0, preserve producer_id per ADR 0033 §2)
                    if e in _unset_idx:
                        s.state_reg_scoreboard[e] = 0
                        # ADR 0033 §2: unset does NOT clear producer_id.
                        continue
                    # Tier 3: wb-set (state=1, clear producer_id)
                    s.state_reg_scoreboard[e] = 1
                    # ADR 0033 §2: WriteBack clears producer_id.
                    s.state_producer_id[e] = 0
                    # else: retain current value (no assignment)
                # Clear all consumed pending_* slots (Layer 5 clears)
                for j in range(s.cfg_pending_unset_size):
                    s.pending_unset[j].valid = False
                for j in range(s.cfg_pending_wb_set_size):
                    s.pending_wb_set[j].valid = False
                for j in range(s.cfg_pending_sq_set_size):
                    s.pending_sq_set[j].valid = False
                for j in range(s.cfg_pending_set_producer_size):
                    s.pending_set_producer[j].valid = False
            # TEMP DEBUG: increment trace counter (all branches)
            s._state_sb_trace_cyc += 1

        s.up_commit = up_commit

    # ------------------------------------------------------------------
    # line_trace (debug aid — not part of spec)
    # ------------------------------------------------------------------
    def line_trace(s):
        return "ScoreboardCL"
