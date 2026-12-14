"""DispatchCL — IEW Dispatch block (Round 9, 2026-07-09 grilling).

Receives renamed instructions from Rename via rename_to_iew CalleeIfcCL,
buffers into per-thread FIFOs, round-robin selects up to dispatchWidth
instructions, and performs check-before-insert into IQ + LSQ.

DISPATCH-2 fix: pending-ops pattern for pops; rename push is immediate
(same-cycle visibility is required for dispatch correctness — the rename
is the "input" to the dispatch pipeline, not internal state).
DISPATCH-3 fix: Full per-thread FSM (Running/Blocked/Squashing/Idle).
  - Running → Blocked when head instruction's downstream is not ready.
  - Blocked → Running when blocking condition clears.
  - Any → Squashing then → Running when ic_squash filters the FIFO.
  - Correctly switches to next thread when current one is blocked.

No skid buffer — Rename backpressure via rdy().
"""

import os
import sys
import types

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

# pyisa decoder path — same setup as decode_cl.py. Needed so Dispatch can
# re-decode the real pyisa Instruction object (with category + compute())
# from the carried machInst word (ri_inst_static_opcode). Rename serializes
# DynInstRename to a dict via to_dict(), losing any real object reference;
# re-decoding here is the cleanest way to recover the executable inst.
_pyisa_dir = os.path.join(os.path.dirname(__file__), "..", "pyisa", "out")
if _pyisa_dir not in sys.path:
    sys.path.insert(0, _pyisa_dir)

from typing import List, Optional

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
    update_once,
)

# Module-level decoder singleton. decode_inst(machInst) returns a real
# pyisa Instruction subclass instance with class-level `category` attribute
# and a `compute(operands)` method — the surface snapshot_from_pyisa
# reads at the Dispatch funnel (FUPool's _build_operands was deleted
# in V-2.5b; the live compute path is the static-ISA dialect).
# Lazy import: riscv.decoder triggers `from pyisa.riscv.runtime import ...`,
# which relies on _pymtl3_dir being on sys.path (added above).
from riscv.decoder import Decoder as _RiscvDecoder

from pyisa.riscv.riscv_isa import RiscvISA

from .interfaces.backward_ctrl_ifc import BackwardCtrlBus
from .interfaces.dispatch_iq_ifc import IQDispatchReq
from .interfaces.rename_iew_ifc import RenameToIEWReq
from .interfaces.rename_types import RenameInstRecord
from .decode_cl import _extract_cbo_type, _extract_is_signed, _extract_mem_size
from .interfaces.inst_snapshot_ifc import InstSnapshot, snapshot_from_pyisa
from .interfaces.static_isa_dialect import sb_snapshot
from .interfaces.types import PhysRegId
from dataclasses import dataclass

from .params import O3Params as P
from .params import (
    cluster_base,
    get_cluster_for_opclass,
    get_opclass_str_for_int,
)

_decoder_singleton = _RiscvDecoder()


def codon_cl_python_only(arg=None):
    """Marker for the codon_cl translator (see gen_engine):
    a def carrying this decorator exists only in Python
    land - the translator never walks its body and emits a
    stub in its place. The bare form's stub returns the
    return type's zero value; the string form
    (@codon_cl_python_only("message")) makes the stub
    raise AssertionError with that message instead - a
    loud, named boundary rather than a silent zero."""
    if callable(arg):
        return arg

    def wrap(fn):
        return fn

    return wrap


# R-4 (B.2): the live-inst population helpers are python-only.
# The record's `inst` field is dropped from the compiled mirror;
# compiled flows never carry a live pyisa object, so the stubs
# return None and _build_iq_req's manual population runs.
@codon_cl_python_only
def _early_snap_of(inst_rec) -> Optional[InstSnapshot]:
    if inst_rec.inst is None:
        return None
    return snapshot_from_pyisa(inst_rec.inst)

@codon_cl_python_only
def _population_snapshot(
    inst_rec, mach_inst, early_snap
) -> Optional[InstSnapshot]:
    real_inst = inst_rec.inst
    inst = None
    if real_inst is None:
        # Re-decode the machInst word to recover a real pyisa
        # Instruction object with `category` (class attribute):
        # snapshot_from_pyisa reads the flat fields FUPool's
        # operand sourcing keys on. Rename carries a
        # RenameInstRecord, which drops any real object reference,
        # so the only way to recover the decoded fields downstream
        # is to re-decode from the carried machInst word.
        # (NO-HANDLE, 2026-12-06: downstream never receives the
        # object itself — executability is the static backend's
        # coverage, asserted at FUPool, not a property of this
        # re-decode.)
        #
        # Plan-set Problem 3 (mi-illegal, 2026-08-13 revision): the
        # `mach_inst != 0` conjunct is DROPPED. There is no bubble
        # representation at dispatch — up_process step 1 already
        # filters on ri_valid[i], so every record reaching here is
        # a valid instruction. A genuine all-zeros fetch (bad2's
        # first 16-bit half of `.word 0`, machInst==0) is a REAL
        # reserved encoding, not a benign mock: re-decoding it to
        # C_addi4spn (reserved) lets compute() fault at the correct
        # mepc (0x800001a4), which the bridge's compute_or_fault
        # entry returns to FUPool as a fault-flags result (S-D:
        # fault as result).
        #
        # D3: no try/except — if the decoder raises, it indicates
        # a real bug (corrupted machInst or decoder gap) and must
        # propagate rather than be silently swallowed.
        # F2 seam: population from the static backend, for classes
        # it also computes statically. Anything else re-decodes
        # through pyisa for its flat fields.
        # S-C: population goes through the dialect wrapper
        # (interfaces/static_isa_dialect), the compiled engine's
        # form of this seam.
        # NO-HANDLE (2026-12-06): no snapshot carries a pyisa
        # back-reference; a pyisa-populated snapshot of an
        # uncovered class raises AssertionError when FUPool
        # executes it.
        inst = sb_snapshot(mach_inst)
        if inst is None:
            real_inst = _decoder_singleton.decode_inst(mach_inst)
    if real_inst is not None:
        # F1: materialize the static inst snapshot at the
        # funnel; downstream (IQ / ReadOperand / FUPool)
        # reads the snapshot, never the pyisa object.
        inst = (
            early_snap
            if real_inst is inst_rec.inst
            else snapshot_from_pyisa(real_inst)
        )
    return inst


# FSM states
(FSM_IDLE, FSM_RUNNING, FSM_BLOCKED, FSM_SQUASHING) = range(4)


# ADR 0033 §1: cluster_base lookup is sourced from O3Params.cluster_base()
# (single source of truth, shared with iq_cl.py). No local copy here.


@dataclass(frozen=True)
class DispatchCfg:
    max_threads: int = P.MaxThreads
    rename_width: int = P.MaxWidth
    dispatch_width: int = P.MaxWidth
    max_src_regs: int = P.MaxSrcRegs
    max_dest_regs: int = P.MaxDestRegs


class DispatchCL(Component):
    """IEW Dispatch — receives from Rename, routes to IQ+LSQ."""

    def construct(s, cfg: DispatchCfg = DispatchCfg()):
        s.cfg_max_threads = cfg.max_threads
        s.cfg_rename_width = cfg.rename_width
        s.cfg_dispatch_width = cfg.dispatch_width
        s.cfg_max_src_regs = cfg.max_src_regs
        s.cfg_max_dest_regs = cfg.max_dest_regs
        # FIFO capacity must be >= 2 * rename_width so the dispatch can
        # always accept a full rename batch (up to cfg_rename_width
        # instructions for any single thread) even when the FIFO already
        # holds cfg_rename_width entries from the previous batch.
        s.cfg_dispatch_fifo_capacity = 2 * cfg.rename_width
        # -------------------------------------------------------------------
        # Persistent state — @update_ff commits pops, filters, FSM.
        # Rename->FIFO push is immediate (@update_once) for same-cycle
        # dispatch visibility (the rename bundle is the "input" to the
        # dispatch pipeline, not internal state).
        # -------------------------------------------------------------------
        # R_FV12: const_func helpers for init (no comprehension in construct)
        # cl_check: const_func
        def _make_state_fifos() -> List[List[RenameInstRecord]]:
            result = [None] * s.cfg_max_threads
            for i in range(s.cfg_max_threads):
                result[i] = []
            return result

        # cl_check: const_func
        def _make_state_fsm():
            return [FSM_RUNNING] * s.cfg_max_threads

        # cl_check: const_func
        def _make_intra_batch_shadow() -> List[int]:
            # Dict elimination F6: values over the flat phys-reg
            # space; membership lives in the paired epoch array.
            return [0] * P.NumPhysRegs

        # cl_check: const_func
        def _make_intra_batch_shadow_epoch() -> List[int]:
            return [0] * P.NumPhysRegs

        s.state_fifos = _make_state_fifos()
        s.state_fsm = _make_state_fsm()
        s.state_squash_boundary = [0] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # Pending buffers — Layer 1 (CalleeIfcCL)
        # -------------------------------------------------------------------
        # cl_check: const_func
        def _make_rename_req_slot() -> Optional[RenameToIEWReq]:
            """Initial rename_to_iew slot value (None = no request)."""
            return None

        s.pending_rename_req = _make_rename_req_slot()
        s.pending_squash_seqnum = [0] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # Pending ops — @update_once → @update_ff (DISPATCH-2 fix: pops)
        # -------------------------------------------------------------------
        s.pending_fifo_pops = [0] * s.cfg_max_threads
        s.pending_fifo_filter = [0] * s.cfg_max_threads
        # P7 (D4): blanket per-thread drain flag — set by up_process on
        # squash, consumed/cleared by @update_ff (same two-writer lifecycle
        # the old watermark had).
        s.pending_drain_all = [False] * s.cfg_max_threads
        s.pending_drain_seqnum = [0] * s.cfg_max_threads
        # P7: boundary alloc position for the D4 drain (None = fixture).
        s.pending_drain_pos = [None] * s.cfg_max_threads

        def _p7_fifo_keep(entry, tid):
            """P7 (D4): the drain keeps correct-path FIFO entries — those
            at-or-older than the squash boundary's alloc position.

            The FIFO holds POST-insert instructions awaiting IQ dispatch
            (the old filter's `seqnum <= boundary` keep-branch proved it),
            so an unconditional drain would orphan in-ROB correct-path
            entries from ever reaching the IQ.  Wrong-path present entries
            (alloc position younger than the boundary) drain — the user's
            D4 intent.  The seqnum fallback was REMOVED by directive: a
            drain without its boundary position is a hard error.
            """
            _dp = s.pending_drain_pos[tid]
            if _dp is None:
                raise RuntimeError(
                    "P7: dispatch FIFO drain without a boundary position "
                    "(pending_drain_pos is None) — the seqnum fallback was "
                    "removed by directive"
                )
            # P7 (F4): the old dict form failed loud on a missing
            # position; R-4's RenameInstRecord always carries the stamp
            # (Rename fills it at the ROB-insert ack), so the check has
            # no record form.
            return entry.ri_inst_alloc_no <= _dp
        s.pending_fsm_next = [None] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # CallerIfcCL outputs — wired by IEWCL
        # -------------------------------------------------------------------
        # ADR 0033 §2: iq_dispatch is batched (List[IQDispatchReq] -> List[int]).
        # One call per cycle carries the full dispatch batch; IQ parent routes
        # by op_class to the appropriate cluster and returns one local index
        # per req. Dispatch then computes global_id = cluster_base + local_idx
        # for each (ADR 0033 §1) and uses it for setProducer + iq_set_dependency.
        s.iq_dispatch = CallerIfcCL(Type=object)
        s.lsq_insert_load = CallerIfcCL(Type=object)
        s.lsq_insert_store = CallerIfcCL(Type=object)
        # ADR 0033 §11: new CallerIfcCL outputs to Scoreboard + IQ parent.
        # sb_set_producer(flat_index, producer_global_id): writes producer_id
        #   to Scoreboard pending buffer (committed by Scoreboard.up_commit).
        # sb_get_producer(flat_index) -> int: reads producer_id for a source
        #   register (with same-cycle pending bypass in Scoreboard).
        # iq_set_dependency(producer_global_id, consumer_global_id, src_idx): sets
        #   consumer_mask bit on producer's IQ entry AND increments the
        #   consumer's pending_src_count (handled inside IQ parent).
        s.sb_set_producer = CallerIfcCL(Type=object)
        s.sb_get_producer = CallerIfcCL(Type=object)
        s.iq_set_dependency = CallerIfcCL(Type=object)
        # Backref replacement (Route A): per-cluster IQ free-count
        # queries, connected by IEWCL to each cluster IQ's
        # free_count CalleeIfcCL. Replaces the object.__setattr__
        # _iq_parent_ref back-reference, through which up_process
        # reached iq.<cluster>_iq._free_count() directly. Five
        # direct callers, NOT an indexed list: the selection else
        # also covers the NoOp default, which must read the Int
        # count (an index of -1 would silently select Mem).
        s.iq_free_count_int = CallerIfcCL(Type=object)
        s.iq_free_count_float = CallerIfcCL(Type=object)
        s.iq_free_count_branch = CallerIfcCL(Type=object)
        s.iq_free_count_vector = CallerIfcCL(Type=object)
        s.iq_free_count_mem = CallerIfcCL(Type=object)

        # ADR 0033 §7: intra-dispatch-batch shadow map.
        # Per-batch map {phys_reg_flat: producer_global_id}, in F6
        # array form: values in next_intra_batch_shadow, membership
        # in next_intra_batch_shadow_epoch (stamp == the scalar
        # intra_batch_shadow_epoch means "written this batch").
        # Populated as each producer's dest regs are processed
        # (after iq_dispatch returns local indices). When resolving
        # a not-ready source, the shadow is consulted FIRST
        # (same-cycle producer wins over stale Scoreboard value).
        # Cleared at the start of each up_process invocation by
        # advancing the batch epoch (no per-batch clear loop).
        s.next_intra_batch_shadow = _make_intra_batch_shadow()
        s.next_intra_batch_shadow_epoch = _make_intra_batch_shadow_epoch()
        s.intra_batch_shadow_epoch = 1

        # Round-robin start tid (DISPATCH-1: renamed to state_rr_tid).
        s.state_rr_tid = 0

        # Phase 3 (W4): track per-thread FIFO fullness for bc_iew_unblock.
        # state_was_blocked[tid] = True if FIFO was full last cycle.
        # Set in @update_ff, read in up_bc_contribute @update_once.
        s.state_was_blocked = [False] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # R15/R24/R_FV04 fix: pre-allocated dispatch view + pending rename entries.
        # @update_once fills these; @update_ff commits pending → state_fifos.
        # -------------------------------------------------------------------
        # Pending rename entry push buffer (max cfg_rename_width per bundle)
        # cl_check: const_func
        def _make_pending_rename_entries() -> List[Optional[RenameInstRecord]]:
            return [None] * s.cfg_rename_width

        s.pending_rename_entries = _make_pending_rename_entries()
        s.pending_rename_entries_tid = [0] * s.cfg_rename_width
        s.pending_rename_entries_count = 0
        # Pending next_rr_tid (R15 fix)
        s.next_rr_tid = 0
        # Pre-allocated per-thread dispatch view array
        # cl_check: const_func
        def _make_dispatch_view() -> List[Optional[RenameInstRecord]]:
            return [None] * (s.cfg_max_threads * s.cfg_rename_width)

        s.next_dispatch_view = _make_dispatch_view()
        s.next_dispatch_view_counts = [0] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # Layer 1: rename_to_iew CalleeIfcCL
        # -------------------------------------------------------------------
        def _rename_method(req):
            s.pending_rename_req = req

        def _rename_rdy():
            # R20: guard checks pending_rename_req availability
            if s.pending_rename_req is not None:
                return False
            # The rename batch can contain up to cfg_rename_width
            # instructions for any combination of threads. To guarantee
            # the ENTIRE batch is accepted (no silent drops), EVERY
            # thread's FIFO must have cfg_rename_width free space.
            # Account for pending_rename_entries (not yet committed to
            # state_fifos) using the worst case: all pending entries are
            # for the same thread.
            pending = s.pending_rename_entries_count
            for tid in range(s.cfg_max_threads):
                if (
                    len(s.state_fifos[tid]) + pending + s.cfg_rename_width
                    > s.cfg_dispatch_fifo_capacity
                ):
                    return False
            return True

        s.rename_to_iew = CalleeIfcCL(
            method=_rename_method,
            rdy=_rename_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: ic_squash CalleeIfcCL
        # -------------------------------------------------------------------
        def _squash_method(tid, seqnum, boundary_pos=None):
            s.pending_squash_seqnum[tid] = seqnum
            # P7: the boundary's alloc position — drives the D4 drain.
            s.pending_drain_pos[tid] = boundary_pos

        def _squash_rdy():
            # R20: guard checks pending_squash_seqnum availability
            for tid in range(s.cfg_max_threads):
                if s.pending_squash_seqnum[tid] > 0:
                    return False
            return True

        s.ic_squash = CalleeIfcCL(
            method=_squash_method,
            rdy=_squash_rdy,
        )

        # ic_drain CalleeIfcCL + drain_complete query REMOVED 2026-10-01
        # (dead-interface sweep): the IEW drain broadcast FSM had no live
        # trigger and no receiver ever read its flag. See
        # LSQ_Block_Spec.md §1.3 removal note.

        # R32: local helper (defined in construct, not module-level)
        def _build_iq_req(inst_rec):
            """Build IQDispatchReq from a RenameInstRecord (R-4: the
            typed rename payload; the harness spellings were folded onto
            the ri_inst_* fields by the test builders)."""
            # --- Population snapshot of the live inst, if one was
            # injected (needed for the num_srcs fallback) ---
            _early_snap = _early_snap_of(inst_rec)

            # --- Physical register sources ---
            phys_src = []
            if inst_rec.ri_inst_phys_src_reg is not None:
                phys_src = list(inst_rec.ri_inst_phys_src_reg)
            # --- Physical register destinations ---
            phys_dest = []
            if inst_rec.ri_inst_phys_dest_reg is not None:
                phys_dest = list(inst_rec.ri_inst_phys_dest_reg)
            # --- Physical register old destinations (V-5b) ---
            phys_old_dest = []
            if inst_rec.ri_inst_phys_old_dest_reg is not None:
                phys_old_dest = list(inst_rec.ri_inst_phys_old_dest_reg)
            # --- Source ready flags ---
            # C-R4-3: the record carries List[bool] and IQDispatchReq's
            # ready_src_idx field is List[bool]; the dict-era bool-to-int
            # conversion is deleted (its consumers read the flags as
            # truth values in both lands).
            ready_src = list(inst_rec.ri_inst_src_ready)

            # --- Number of source/dest registers ---
            # Real Rename emits ri_inst_num_srcs/ri_inst_num_dests and pads
            # phys_src_reg/phys_dest_reg with default PhysRegId() up to
            # MaxSrcRegs/MaxDestRegs (so to_dict() always serializes 4 entries).
            # The authoritative count is ri_inst_num_srcs/ri_inst_num_dests.
            # Test-harness format omits ri_inst_num_srcs — in that case:
            #   1. If phys_src_reg is present → use its length (no padding)
            #   2. Else if pyisa inst object is available → use its numSrcRegs
            #      (authoritative for ops like JAL with 0 srcs)
            #   3. Else fall back to ready_src length
            if inst_rec.ri_inst_num_srcs is not None:
                # C-R4-2: the stamped count is an int under this guard
                # (the record field is Optional[int], None = unstamped);
                # the annotated binding states the derived local's type.
                _num_srcs_stamped: int = inst_rec.ri_inst_num_srcs
                num_srcs = _num_srcs_stamped
            elif phys_src:
                num_srcs = len(phys_src)
            elif _early_snap is not None:
                num_srcs = _early_snap.num_src_regs
            else:
                num_srcs = len(ready_src)
            if inst_rec.ri_inst_num_dests is not None:
                # C-R4-2: same stamped-count binding as num_srcs above.
                _num_dests_stamped: int = inst_rec.ri_inst_num_dests
                num_dests = _num_dests_stamped
            elif phys_dest:
                num_dests = len(phys_dest)
            elif _early_snap is not None:
                num_dests = _early_snap.num_dest_regs
            else:
                num_dests = len(phys_dest)
            # Truncate padded lists to actual counts so downstream
            # consumers (ReadOperand, WriteBack, IQ) see consistent state.
            phys_src = phys_src[:num_srcs]
            phys_dest = phys_dest[:num_dests]
            phys_old_dest = phys_old_dest[:num_dests]
            ready_src = ready_src[:num_srcs]

            # --- Sequence number & thread ID ---
            seqnum = inst_rec.ri_inst_seqnum
            tid = inst_rec.ri_inst_tid

            # --- opClass: convert int (Rename) to string for IQ routing ---
            # Priority: ri_inst_op_class (int, from real Rename) → op_class
            # (string, from test harness) → default No_OpClass
            if inst_rec.ri_inst_op_class is not None:
                resolved_op_class = get_opclass_str_for_int(
                    inst_rec.ri_inst_op_class
                )
            elif inst_rec.op_class_str is not None:
                resolved_op_class = inst_rec.op_class_str
            else:
                resolved_op_class = P.OpClass_NoOp

            # --- Load/store flags ---
            is_load = inst_rec.ri_inst_is_load
            is_store = inst_rec.ri_inst_is_store

            # --- Non-speculative flag ---
            is_non_spec = inst_rec.ri_inst_is_non_speculative

            # --- ADR 0034 §4: SRE ID (from ROB insert via Rename bundle) ---
            # Identifies which speculation epoch this instruction belongs to.
            # Stored in the IQ entry and used for the dynamic issue-time
            # squash check against the SRE shadow. Defaults to 0 (a valid
            # SRE id; the shadow's IDLE state means no squash).
            sre_id = inst_rec.ri_inst_sre_id

            # --- P1 (plan-set 2026-09-05): ROB slot index (from ROB insert
            # via Rename bundle). Stamped on the inst so IQ entries, issue
            # bundles and FU/LSQ completion bundles carry rob_idx as the ROB
            # identity key for WB/commit matching.
            rob_idx = inst_rec.ri_inst_rob_idx
            # P7: the entry's alloc position (mirrors rob_idx threading).
            alloc_no = inst_rec.ri_inst_alloc_no

            # --- Machine instruction word (for re-decoding) ---
            # Priority: ri_inst_static_opcode (real Rename) →
            # dr_inst_static_opcode (test harness using Decode format) →
            # static_opcode (bare test harness).
            mach_inst = inst_rec.ri_inst_static_opcode

            # --- Memory size ---
            # Decode from mach_inst if not explicitly provided.
            # RISC-V funct3 field determines access size for load/store ops.

            mem_size = inst_rec.mem_size
            if mem_size == 0 and mach_inst != 0:
                mem_size = _extract_mem_size(mach_inst)

            # --- PC ---
            pc = inst_rec.ri_inst_pc
            inst_size = (
                inst_rec.ri_inst_size
                if inst_rec.ri_inst_size is not None
                else 4
            )
            npc = pc + inst_size
            # Predicted target from BPU (propagated via FTQ → fetch →
            # decode → rename as ri_inst_pred_pc). Used by FUPool to
            # detect branch mispredict (actual_target != pred_target).
            # Defaults to npc (PC+4) when not propagated.
            pred_target = (
                inst_rec.ri_inst_pred_pc
                if inst_rec.ri_inst_pred_pc is not None
                else npc
            )

            inst = _population_snapshot(inst_rec, mach_inst, _early_snap)
            if inst is None:
                # Compiled land (C-DW-1): the python-only
                # population stub returns None by R-4 design;
                # the static arm is the compiled engine's
                # form of the same seam (S-C) and populates
                # the snapshot the manual population below
                # then stamps. In Python land the helper
                # already ran this arm first, so the fallback
                # is unreachable there.
                inst = sb_snapshot(mach_inst)
            if inst is not None:
                # A dict that carries no mach word (0) must not
                # clobber the word population recovered from
                # the Instruction object -- the static compute
                # reads the encoding from the snapshot.
                inst.mach_inst = mach_inst or inst.mach_inst
                inst.seqnum = seqnum
                inst.tid = tid
                # P1: ROB slot index stamped on the inst (identity key).
                inst.rob_idx = rob_idx
                # P7: alloc position stamped alongside (range-check key).
                inst.alloc_no = alloc_no
                inst.op_class = resolved_op_class
                inst.phys_src_reg = phys_src
                inst.phys_dest_reg = phys_dest
                if phys_old_dest:
                    inst.phys_old_dest_reg = phys_old_dest[0]
                inst.num_src_regs = num_srcs
                inst.num_dest_regs = num_dests
                inst.pc = pc
                inst.npc = npc
                inst.pred_target = pred_target
                # Check IsNonSpeculative from the re-decoded Instruction
                # class attribute. The decode stage uses per-field decoders
                # and doesn't create a full Instruction object, so it can't
                # read this class-level flag. The re-decode here recovers it.
                # CSR instructions (CSRRW/CSRRS/CSRRC/CSRRWI/CSRRSI/CSRRCI),
                # system instructions (ECALL/EBREAK/MRET/SRET/WFI), and
                # FENCE/SFENCE_VMA all have IsNonSpeculative=True.
                if inst.is_non_speculative:
                    is_non_spec = True
            else:
                inst = InstSnapshot(
                    seqnum=seqnum,
                    tid=tid,
                    rob_idx=rob_idx,
                    alloc_no=alloc_no,
                    op_class=resolved_op_class,
                    phys_src_reg=phys_src,
                    phys_dest_reg=phys_dest,
                    num_src_regs=num_srcs,
                    num_dest_regs=num_dests,
                    pc=pc,
                    npc=npc,
                    pred_target=pred_target,
                )

            # R2 (2026-08-14, plan-set rv64vv): stamp the fetch-fault onto the
            # re-decoded inst so ReadOperand's pre-exec-fault short-circuit
            # fires (read_operand_base_cl.py up_process: `fault is not None`).
            # A fetch translation fault (fd_inst_fault routed through decode →
            # rename as ri_inst_fault) has NOTHING to execute — the NOP must
            # never reach the FUPool, or the execute-path fault (fc=2) would
            # OVERWRITE the ROB's fc=12 (Rob_insert DECISION 1,
            # rob_cl.py:2028-2037) and Commit would trap the wrong cause.
            # Normal instructions carry ri_inst_fault == 0, so this is inert
            # for them; the mi-illegal `.word 0` (ri_inst_fault=0) is untouched.
            _ri_fault = inst_rec.ri_inst_fault
            if _ri_fault:
                inst.fault = _ri_fault
                # Step-4 (mtval): carry the detector-stamped tval tail
                # alongside the code.  ROB insert stamps these same
                # fields into entry.fault (DECISION 1), but WriteBack
                # overwrites entry.fault from the completion bundle, so
                # ReadOperand's direct-complete bundle must carry the
                # stamped values verbatim (F1: detector stamps, Commit
                # writes verbatim) -- the encoding for cause 2, the
                # faulting VA for fetch faults (which is NOT inst.pc in
                # the window-straddle case, P13).
                inst.fault_addr = inst_rec.ri_inst_fault_addr
                inst.fault_addr2 = inst_rec.ri_inst_fault_addr2
                inst.fault_inst = inst_rec.ri_inst_fault_inst

            return IQDispatchReq(
                inst=inst,
                num_src_regs=num_srcs,
                num_dest_regs=num_dests,
                phys_src_reg=phys_src,
                phys_dest_reg=phys_dest,
                ready_src_idx=ready_src,
                is_load=is_load,
                is_store=is_store,
                # rv64ua: memory classification for the MemIQ entry-type split.
                is_atomic=inst.is_atomic or inst_rec.ri_inst_is_atomic,
                is_sc=inst.is_sc or inst_rec.ri_inst_is_store_conditional,
                is_non_speculative=is_non_spec,
                sre_id=sre_id,
            )

        # -------------------------------------------------------------------
        # Construct-local helper (Class B — module-level helper moved into
        # construct per R32). Pure string→string AMO-op derivation. Kept as
        # a local function so R32 (external calls) sees it as a local helper.
        # TODO(RTL): derive amo_op from funct5 bits [31:27] instead of
        # mnemonic strings (not synthesizable). The funct5 mapping is:
        # 0x0=amoadd, 0x1=amoswap, 0x4=amoxor, 0x8=amoor, 0xC=amoand,
        # 0x10=amomin, 0x14=amomax, 0x18=amominu, 0x1C=amomaxu.
        def _mnemonic_to_amo_op(mnemonic):
            # Substring-conflict safe: swap/add/xor checked before or
            # (amoxor contains 'or'), minu/maxu checked before min/max.
            if "swap" in mnemonic:
                return "swap"
            if "add" in mnemonic:
                return "add"
            if "xor" in mnemonic:
                return "xor"
            if "or" in mnemonic:
                return "or"
            if "and" in mnemonic:
                return "and"
            if "minu" in mnemonic:
                return "minu"
            if "min" in mnemonic and "minu" not in mnemonic:
                return "min"
            if "maxu" in mnemonic:
                return "maxu"
            if "max" in mnemonic and "maxu" not in mnemonic:
                return "max"
            return "add"

        # -------------------------------------------------------------------
        # @update_once: rename push, squash filter, dispatch, buffer pops
        # DISPATCH-2: push and pop both deferred to @update_ff (pending-ops
        #   pattern). For same-tick dispatch, push+pop cancel in up_commit
        #   so the entry is never visible in state_fifos. For blocked
        #   dispatch, entry becomes visible at tick N+1.
        # DISPATCH-3: FSM transitions detected here, committed in @update_ff.
        # -------------------------------------------------------------------
        @update_once
        def up_process():
            # ---- 1. Push rename into pending_rename_entries (R15/R24 fix) ----
            # Accept ALL valid instructions from the batch. The rdy()
            # check guarantees the FIFOs have enough space for the entire
            # batch (cfg_rename_width free space per thread). No capacity
            # check here — dropping instructions causes ROB/IQ divergence.
            s.pending_rename_entries_count = 0
            if s.pending_rename_req is not None:
                req = s.pending_rename_req
                for i in range(s.cfg_rename_width):
                    if i >= req.ri_size:
                        break
                    if not req.ri_valid[i]:
                        continue
                    inst_rec = req.ri_insts[i]
                    if inst_rec is None:
                        continue
                    tid = inst_rec.ri_inst_tid
                    idx = s.pending_rename_entries_count
                    s.pending_rename_entries[idx] = inst_rec
                    s.pending_rename_entries_tid[idx] = tid
                    s.pending_rename_entries_count += 1
                s.pending_rename_req = None

            # ---- 2. Process squash: BLANKET per-thread drain (P7 D4) ----
            # P7 (ruling D4): every instruction of the squashed thread that
            # is not in the ROB is wrong-path BY DEFINITION (the squash
            # boundary is always an in-ROB instruction; pre-ROB is always
            # younger).  The seqnum watermark + `entry_seqnum > boundary`
            # view filter are DELETED; a per-thread drain flag hides — and,
            # at the next @update_ff, drops — everything present now.
            # Post-redirect refill entries arriving later are unaffected.
            for tid in range(s.cfg_max_threads):
                if s.pending_squash_seqnum[tid] > 0:
                    s.pending_drain_all[tid] = True
                    s.pending_drain_seqnum[tid] = s.pending_squash_seqnum[tid]
                    s.pending_fsm_next[tid] = FSM_RUNNING
                    s.pending_squash_seqnum[tid] = 0

            # ---- 3. Build pre-allocated dispatch view (R_FV04 fix) ----
            # Combine state_fifos + pending entries, apply squash filter.
            # Limit to cfg_rename_width entries per thread (the dispatch
            # only reads the HEAD entry; extra entries are unnecessary).
            for tid in range(s.cfg_max_threads):
                drain = s.pending_drain_all[tid]
                base = tid * s.cfg_rename_width
                count = 0
                # Copy from state_fifos (committed state).  P7 (D4): a
                # draining thread skips EVERYTHING present — the old
                # seqnum-boundary comparison is deleted.
                for ei in range(s.cfg_dispatch_fifo_capacity):
                    if count >= s.cfg_rename_width:
                        break
                    if ei >= len(s.state_fifos[tid]):
                        break
                    entry = s.state_fifos[tid][ei]
                    if drain and not _p7_fifo_keep(entry, tid):
                        continue
                    s.next_dispatch_view[base + count] = entry
                    count += 1
                # Copy pending entries for this tid (R_FV02: use cfg_rename_width bound)
                for pi in range(s.cfg_rename_width):
                    if count >= s.cfg_rename_width:
                        break
                    if pi >= s.pending_rename_entries_count:
                        break
                    if s.pending_rename_entries_tid[pi] == tid:
                        entry = s.pending_rename_entries[pi]
                        if drain and not _p7_fifo_keep(entry, tid):
                            continue
                        s.next_dispatch_view[base + count] = entry
                        count += 1
                s.next_dispatch_view_counts[tid] = count

            # ---- 4. Round-robin dispatch with FSM awareness (ADR 0033 batched) ----
            # ADR 0033 §2, §5, §6, §7: collect dispatchable instructions into
            # a batch, call iq_dispatch ONCE with the full list, then process
            # the returned local indices to:
            #   - compute global_id = cluster_base + local_idx per req
            #   - set inst.iq_local_id and inst.cluster_id (ADR 0033 §9, §10)
            #   - resolve producers for not-ready sources (shadow first, then
            #     sb_get_producer), dedup, call iq_set_dependency per distinct
            #     producer
            #   - call sb_set_producer for each dest reg, record in shadow
            # ADR 0033 §7: cleared per batch (epoch advance, F6).
            s.intra_batch_shadow_epoch += 1

            # Per-cluster slot accounting for the current batch. The per-cluster
            # IQ's _dispatch_rdy() returns a permissive True/False that does NOT
            # reflect slots already reserved earlier in this same batch (because
            # pending_inserts is only filled when _dispatch_method is called in
            # Phase B). Without tracking, dispatch could collect N>free insts
            # for one cluster; Phase B's iq_dispatch would return -1 for the
            # overflow, losing those insts (dispatch-loss variant: popped from
            # FIFO + LSQ-inserted but never reaching IQ).
            # Key: cluster_id -> total slots consumed by the current batch.
            # MemIQ stores cost 2 slots (STA+STD); all other insts cost 1.
            # F6: fixed 6-entry local indexed by cluster_id + 1
            # (keys -1..4; -1 is normalized to Cluster_Int below,
            # the +1 keeps the priced key range verbatim).
            batch_cluster_slots = [0] * 6

            dispatched_count = 0
            start_tid = s.state_rr_tid
            # Phase A: collect dispatchable instructions into batch.
            # R24/R_FV04 fix: pre-allocate batch to cfg_dispatch_width
            # (constant max) + count, instead of dynamic .append / ListComp.
            # Each batch entry: (tid, inst_rec, iq_req, cluster_id)
            batch = [None] * s.cfg_dispatch_width
            batch_count = 0

            for offset in range(s.cfg_max_threads):
                if dispatched_count >= s.cfg_dispatch_width:
                    break
                tid = (start_tid + offset) % s.cfg_max_threads

                cur_fsm = s.state_fsm[tid]
                if cur_fsm == FSM_IDLE or cur_fsm == FSM_SQUASHING:
                    continue

                view_count = s.next_dispatch_view_counts[tid]
                if view_count == 0:
                    continue

                base = tid * s.cfg_rename_width
                # Inner loop: dispatch multiple instructions from this thread.
                # R_FV02 fix: range bound is cfg_rename_width (constant, the
                # per-thread dispatch view capacity); guard with view_count
                # (runtime, ≤ cfg_rename_width) via early break.
                for view_idx in range(s.cfg_rename_width):
                    if view_idx >= view_count:
                        break
                    if dispatched_count >= s.cfg_dispatch_width:
                        break

                    head_rec = s.next_dispatch_view[base + view_idx]
                    if head_rec is None:
                        break
                    is_load = head_rec.ri_inst_is_load
                    is_store = head_rec.ri_inst_is_store

                    # ADR 0041: build iq_req EARLY so the barrier-anchor
                    # classification (fence op_class / aq bit — the aq bit
                    # lives only on the re-decoded inst object) is available
                    # for the LSQ-port rdy checks below.  _build_iq_req is a
                    # pure constructor (no pipeline side effects); the LSQ
                    # inserts later still run only after all checks pass.
                    iq_req = _build_iq_req(head_rec)
                    _inst_early = iq_req.inst
                    _op_class_early = (
                        _inst_early.op_class
                        if _inst_early is not None
                        else (
                            head_rec.op_class_str
                            if head_rec.op_class_str is not None
                            else "IntAluOp"
                        )
                    )
                    # ADR 0041: the FENCE family (fence / fence.i — both
                    # op_class strings start with "SYSTEM_FENCE") allocates
                    # ONE SQ barrier placeholder (is_fence_store + barrier).
                    # SFENCE.VMA (SYSTEM_PRIV) is NOT a FENCE variant.
                    _is_fence = _op_class_early.startswith("SYSTEM_FENCE")
                    # ADR 0041: a PLAIN acquire load (no store half — e.g.
                    # LR.aq) also allocates the SQ barrier placeholder.  An
                    # aq AMO has its own store half and anchors on it
                    # (barrier on the real entry — the rl rule).
                    _is_aq_plain_load = (
                        is_load
                        and not is_store
                        and bool(_inst_early.is_acquire)
                    )

                    load_blocked = is_load and not s.lsq_insert_load.rdy()
                    store_blocked = (
                        is_store or _is_fence or _is_aq_plain_load
                    ) and not s.lsq_insert_store.rdy()
                    # ADR 0033 §2: iq_dispatch.rdy() is batched-level —
                    # check ONCE before starting the batch (not per inst).
                    # If we've already started collecting, keep going; the
                    # per-cluster rdy check below handles the per-inst case.
                    # NOTE: batch is pre-allocated to cfg_dispatch_width
                    # (R24 fix), so len(batch) is always cfg_dispatch_width.
                    # Use batch_count to detect "no entries collected yet".
                    iq_blocked = (batch_count == 0) and (
                        not s.iq_dispatch.rdy()
                    )

                    if load_blocked or store_blocked or iq_blocked:
                        if cur_fsm == FSM_RUNNING:
                            s.pending_fsm_next[tid] = FSM_BLOCKED
                        break

                    if cur_fsm == FSM_BLOCKED:
                        s.pending_fsm_next[tid] = FSM_RUNNING

                    # iq_req was built above (ADR 0041: moved before the rdy
                    # checks); reuse it here.
                    # rv64ua: LQ/SQ allocation + MemIQ entry-type are chosen
                    # STRICTLY from the rename-carried memory classification
                    # (is_load/is_store), which Decode populates correctly for
                    # AMO/LR/SC (opcode 0x2F) and is already correct (opclass-
                    # derived) for all normal and compressed loads/stores.
                    # Do NOT OR in the pyisa object's IsLoad/IsStore class
                    # attrs: the generated metadata marks every compressed-
                    # store class (C_sw/C_sd/C_swsp/C_sdsp) with
                    # IsLoad=True AND IsStore=True, which would allocate a
                    # bogus paired LQ entry per C-store, drain the LQ, and
                    # deadlock dispatch (rv64uc-p-rvc regression).
                    # The pyisa object below is still consulted for
                    # AMO/LR/SC-only details (IsAtomic/IsSC/IsLR/aq/rl), which
                    # are only present on 0x2F classes.
                    _inst = iq_req.inst
                    _is_load = is_load
                    _is_store = is_store
                    _is_atomic = bool(
                        _inst.is_atomic
                    ) or head_rec.ri_inst_is_atomic
                    _is_sc = bool(
                        _inst.is_sc
                    ) or head_rec.ri_inst_is_store_conditional
                    _is_lr = bool(
                        _inst.is_lr
                    ) or bool(head_rec.ri_inst_is_lr)
                    # Hypervisor (plan-set 2026-08-13): FORCE_VIRT flag for
                    # hlv/hsv — carried from Decode through Rename; forwarded
                    # to the LQ/SQ entry so the DTLB request selects the TB
                    # two-stage walker.
                    _force_virt = head_rec.ri_inst_force_virt
                    _is_acquire = bool(_inst.is_acquire)
                    _is_release = bool(_inst.is_release)
                    # rv64ua: derive the AMO op from the mnemonic (construct-local
                    # helper _mnemonic_to_amo_op; see TODO for RTL funct5 path).
                    _mnemonic = (
                        _inst.mnemonic
                        if _inst is not None
                        else ""
                    )
                    _amo_op = _mnemonic_to_amo_op(_mnemonic)
                    sq_idx = (
                        -1
                    )  # rv64ua: paired SQ (allocated in the store block)
                    head_seqnum = head_rec.ri_inst_seqnum
                    # P1: ROB slot index for the LSQ entry (identity key so
                    # load/store completion bundles carry rob_idx back to WB).
                    head_rob_idx = (
                        iq_req.inst.rob_idx
                        if iq_req.inst is not None
                        else head_rec.ri_inst_rob_idx
                    )
                    # P7: alloc position for the LSQ entry (range checks).
                    head_alloc_no = (
                        iq_req.inst.alloc_no
                        if iq_req.inst is not None
                        else head_rec.ri_inst_alloc_no
                    )
                    head_pc = head_rec.ri_inst_pc
                    # ADR 0033 §1: route to cluster via op_class → cluster_id
                    # Determine cluster_id EARLY (before LSQ insert) so we
                    # can check per-cluster IQ rdy before committing side
                    # effects (LSQ insert, FIFO pop). This prevents the
                    # dispatch-loss bug where an instruction is popped from
                    # the FIFO and gets a LSQ entry but iq_dispatch returns
                    # -1 (target cluster full), leaving the instruction in
                    # ROB but never reaching IQ.
                    _op_class = (
                        iq_req.inst.op_class
                        if iq_req.inst is not None
                        else (
                            head_rec.op_class_str
                            if head_rec.op_class_str is not None
                            else "IntAluOp"
                        )
                    )
                    # ADR 0040: SYSTEM_PRIV (SRET/MRET/MNRET) decodes with
                    # opClass "IntAluOp" (isa_header.py) but must route to
                    # the Branch cluster's dedicated CSR SFU. Resolve the
                    # category-based marker BEFORE the opClass mapping so
                    # these never reach the Int cluster.
                    if (
                        iq_req.inst is not None
                        and iq_req.inst.category
                        == "SYSTEM_PRIV"
                    ):
                        _op_class = P.OpClass_SYSTEM_PRIV_ROUTE
                    cluster_id = get_cluster_for_opclass(_op_class)
                    # Normalize cluster_id for capacity tracking: No_OpClass
                    # (cluster_id=-1) routes to int_iq just like IntAluOp
                    # (cluster_id=Cluster_Int). Without normalization,
                    # batch_cluster_slots would use separate keys (-1 and 0)
                    # for instructions sharing the same physical IQ, causing
                    # the capacity check to undercount and iq_dispatch to
                    # return -1 (dispatch-loss: inst popped from FIFO but
                    # never reaching IQ).
                    _cap_cluster_id = (
                        cluster_id if cluster_id >= 0 else P.Cluster_Int
                    )
                    # Per-cluster IQ rdy check (BUGFIX: dispatch-loss + batch
                    # over-commit). The permissive iq_dispatch.rdy() only
                    # returns True/False without reflecting slots already
                    # reserved earlier in this same batch (pending_inserts
                    # is filled in Phase B's _dispatch_method call). Use
                    # _free_count() and subtract slots already consumed in
                    # this batch to avoid collecting more insts than the
                    # cluster can accept, which would cause Phase B's
                    # iq_dispatch to return -1 and lose the inst (popped
                    # from FIFO + LSQ-inserted but never reaching IQ).
                    # MemIQ stores cost 2 slots (STA+STD); all others cost 1.
                    if _cap_cluster_id == P.Cluster_Float:
                        _target_free_count = s.iq_free_count_float()
                    elif _cap_cluster_id == P.Cluster_Branch:
                        _target_free_count = s.iq_free_count_branch()
                    elif _cap_cluster_id == P.Cluster_Vector:
                        _target_free_count = s.iq_free_count_vector()
                    elif _cap_cluster_id == P.Cluster_Mem:
                        _target_free_count = s.iq_free_count_mem()
                    else:  # P.Cluster_Int or -1 (NoOp default)
                        _target_free_count = s.iq_free_count_int()
                    # Slot cost for this inst in the target cluster
                    _slot_cost = (
                        2
                        if (_cap_cluster_id == P.Cluster_Mem and is_store)
                        else 1
                    )
                    _already_in_batch = batch_cluster_slots[
                        _cap_cluster_id + 1
                    ]
                    _free = _target_free_count - _already_in_batch
                    if _free < _slot_cost:
                        # Target cluster full - don't pop, don't LSQ
                        # insert. Block this thread's dispatch.
                        if cur_fsm == FSM_RUNNING:
                            s.pending_fsm_next[tid] = FSM_BLOCKED
                        break
                    # Reserve the slots in the batch tracker so the
                    # next inst targeting this same cluster sees the
                    # updated count.
                    batch_cluster_slots[_cap_cluster_id + 1] = (
                        _already_in_batch + _slot_cost
                    )
                    # Decode mem_size from mach_inst if not explicitly provided
                    head_mem_size = head_rec.mem_size
                    head_is_signed = False
                    if head_mem_size == 0:
                        _mi = head_rec.ri_inst_static_opcode
                        if _mi != 0:

                            # R32 waiver: _extract_mem_size is a pure decoder
                            # helper in decode_cl.py (machInst → mem_size).
                            # cl_check: allow=R32
                            head_mem_size = _extract_mem_size(_mi)
                    # Value-range gate (plan-set 2026-11-11 P5, ruling Q6):
                    # a memory-classified op (is_load/is_store) whose derived
                    # size is malformed (outside the legal domain {1,2,4,8};
                    # 64 = CBO cache-block width, plan-set DECISION 2
                    # 2026-08-13) must NOT reach the LSQ/L1D (L1D §11.2
                    # decision-8 ingest contract: a mem_size=0 request must
                    # never arrive).  Route it down the illegal-instruction
                    # path instead of emitting an LSQ request: skip the
                    # lsq_insert_load/lsq_insert_store calls below and stamp
                    # FAULT_TYPE_ILLEGAL_INSTRUCTION on the inst so
                    # ReadOperand's pre-exec fault short-circuit completes it
                    # as an illegal-instruction trap (mcause=2) — the same
                    # WriteBack→ROB→Commit trap path the FUPool no-compute
                    # discriminator and compute()-raised IllegalInstFault
                    # results take.  Non-memory ops legitimately derive size
                    # 0 (_extract_mem_size returns 0 for them) and are never
                    # gated.  A fetch fault already stamped on the inst
                    # (fc=12, _build_iq_req R2) owns the record — fc=2 must
                    # not overwrite it (Rob_insert DECISION 1).
                    _malformed_mem_size = (_is_load or _is_store) and (
                        head_mem_size not in (1, 2, 4, 8, 64)
                    )
                    if _malformed_mem_size:
                        if _inst is not None and _inst.fault in (None, 0):
                            _inst.fault = (
                                RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION
                            )
                            # Step-4b (mtval): stamp the tval alongside the
                            # code -- the zero-extended insn encoding, per
                            # the F1 cause-2 row (detector stamps, Commit
                            # writes verbatim).  The encoding is the same
                            # machInst word the size derivation above
                            # consumed (same key priority as _build_iq_req).
                            # ReadOperand's direct-complete forwards
                            # inst.fault_addr instead of falling back to
                            # inst.pc.  Inside the same guard: a fetch fault
                            # already stamped on the inst owns the record
                            # AND its tval.
                            _inst.fault_addr = (
                                head_rec.ri_inst_static_opcode
                            )
                    if _is_load and head_mem_size > 0:
                        _mi = head_rec.ri_inst_static_opcode
                        if _mi != 0:

                            # R32 waiver: _extract_is_signed is a pure decoder
                            # helper in decode_cl.py (machInst → is_signed).
                            # cl_check: allow=R32
                            head_is_signed = _extract_is_signed(_mi)
                    if _is_store and not _malformed_mem_size:
                        # rv64ua (ADR 0024 D3): AMO is BOTH a load and a store —
                        # the independent `if` (not elif) allocates the LQ+SQ pair.
                        # The SQ is allocated FIRST so the paired LQ can carry
                        # sq_idx (for the AMO RMW set_amo_data at LQ completion).
                        # Plan-set DECISION 2 (2026-08-13): CBO (cache
                        # maintenance) stores derive cbo_type from the machInst
                        # and forward it via lsq_insert_store (signature already
                        # accepts both ADR 0018 fields).  The core only CARRIES
                        # cbo_type/address to the cache interface — the TB
                        # emulates the per-op cache behavior.
                        _cbo_type = 0
                        _cbo_mi = head_rec.ri_inst_static_opcode
                        if _cbo_mi != 0:

                            # R32 waiver: _extract_cbo_type is a pure decoder
                            # helper in decode_cl.py (machInst → cbo_type).
                            # cl_check: allow=R32
                            _cbo_type = _extract_cbo_type(_cbo_mi)
                        sq_idx = s.lsq_insert_store(
                            head_seqnum,
                            tid,
                            head_pc,
                            rob_idx=head_rob_idx,
                            alloc_no=head_alloc_no,
                            # Design C: within-bundle program-order
                            # slot (== view_idx) for the LSQ's
                            # same-cycle load/store age decision.
                            dispatch_slot=view_idx,
                            is_atomic=_is_atomic,
                            mem_size=head_mem_size,
                            is_sc=_is_sc,
                            is_release=_is_release,
                            # ADR 0041: a store-half SQ entry at an aq/rl
                            # position anchors the barrier on itself (the rl
                            # rule, generalized to aq AMOs whose own SQ entry
                            # occupies the aq load's dispatch position — no
                            # extra placeholder).
                            barrier=(_is_release or _is_acquire),
                            cache_maintenance=(_cbo_type != 0),
                            cbo_type=_cbo_type,
                            force_virt=_force_virt,
                            dest_phys_reg=(
                                iq_req.phys_dest_reg[0].flat_index
                                if iq_req.phys_dest_reg and _is_sc
                                else 0
                            ),
                            # ACT4 x0-poison fix (ruled (a)): the SC result
                            # dest exists iff Rename kept a dest for this
                            # SC.  An x0-dest SC has an empty list — stamp
                            # dest_valid=False so the SQ completion sites
                            # suppress the result writeback (the phys
                            # field above is then don't-care, not a
                            # defaulted 0-as-target).
                            dest_valid=bool(
                                iq_req.phys_dest_reg and _is_sc
                            ),
                            amo_op=_amo_op,
                        )
                        iq_req.sq_idx = sq_idx
                    if _is_fence:
                        # ADR 0041: FENCE (any variant) allocates ONE SQ
                        # barrier placeholder (is_fence_store=True +
                        # barrier=True).  NO LQ entry (the ADR 0029 dummy LQ
                        # fence entry is removed).  The placeholder is
                        # commit-gated (non_spec derived in the LSQ parent)
                        # and commits through the skip-D-cache-writeback path;
                        # younger loads are held on it (youngest-older-store
                        # positional scheme) and released at its commit.
                        sq_idx = s.lsq_insert_store(
                            head_seqnum,
                            tid,
                            head_pc,
                            rob_idx=head_rob_idx,
                            alloc_no=head_alloc_no,
                            # Design C: within-bundle program-order
                            # slot (== view_idx) for the LSQ's
                            # same-cycle load/store age decision.
                            dispatch_slot=view_idx,
                            is_fence_store=True,
                            barrier=True,
                        )
                        iq_req.sq_idx = sq_idx
                    if _is_load and not _malformed_mem_size:
                        # Bug 5: pass dest_phys_reg so LSQ can construct
                        # LSQExecuteRespBundle with correct wbinfo.dest_phys_reg
                        # for WriteBack.
                        # ACT4 x0-poison fix (plan-set 2026-11-24, ruled
                        # (a)): the old claim "loads have exactly 1 dest
                        # reg (even lw x0 maps to a phys reg)" is FALSE
                        # after the Decode x0-discard (Decode §3.7.3) — a
                        # dest-less load (e.g. `ld x0`) has an EMPTY list.
                        # The phys field stays 0 as a don't-care filler,
                        # and dest_valid=False is stamped alongside so no
                        # completion site ever uses 0 (x0's fixed phys
                        # reg) as a write target.
                        dest_phys_reg = (
                            iq_req.phys_dest_reg[0].flat_index
                            if iq_req.phys_dest_reg
                            else 0
                        )
                        dest_valid = bool(iq_req.phys_dest_reg)
                        # ADR 0041: a PLAIN acquire load (no store half)
                        # allocates the SQ barrier placeholder FIRST and hands
                        # its sq_idx to the LQ entry (the AMO-pair analogy:
                        # the aq-disable at execute fires from this handle).
                        _aq_placeholder_sq_idx = -1
                        if _is_aq_plain_load:
                            _aq_placeholder_sq_idx = s.lsq_insert_store(
                                head_seqnum,
                                tid,
                                head_pc,
                                rob_idx=head_rob_idx,
                            alloc_no=head_alloc_no,
                            # Design C: within-bundle program-order
                            # slot (== view_idx) for the LSQ's
                            # same-cycle load/store age decision.
                            dispatch_slot=view_idx,
                                is_fence_store=True,
                                barrier=True,
                            )
                        lq_idx = s.lsq_insert_load(
                            head_seqnum,
                            tid,
                            head_pc,
                            rob_idx=head_rob_idx,
                            alloc_no=head_alloc_no,
                            # Design C: within-bundle program-order
                            # slot (== view_idx) for the LSQ's
                            # same-cycle load/store age decision.
                            dispatch_slot=view_idx,
                            # SRE-cancel (B): the load's SRE id — the exact
                            # value the IQ dispatch carries (`iq_req.sre_id`,
                            # stamped by _build_iq_req from ri_inst_sre_id),
                            # plumbed to the LQ entry so a memory-violation
                            # squash report names the load's own SRE at Commit.
                            sre_id=iq_req.sre_id,
                            mem_size=head_mem_size,
                            is_lr=_is_lr,
                            is_atomic=_is_atomic,
                            dest_phys_reg=dest_phys_reg,
                            dest_valid=dest_valid,  # ACT4 x0-poison fix
                            is_signed=head_is_signed,
                            is_acquire=_is_acquire,
                            sq_idx=(
                                _aq_placeholder_sq_idx
                                if _aq_placeholder_sq_idx >= 0
                                else sq_idx
                            ),
                            force_virt=_force_virt,
                        )
                        iq_req.lq_idx = lq_idx

                    # R24 fix: pre-allocated fixed-size batch + count.
                    batch[batch_count] = (tid, head_rec, iq_req, cluster_id)
                    batch_count += 1

                    s.pending_fifo_pops[tid] += 1
                    dispatched_count += 1

            # Phase B: batched iq_dispatch + ADR 0033 §5/§6/§7 post-processing
            if batch_count > 0:
                # R_FV04 fix: pre-allocate reqs to cfg_dispatch_width (constant
                # max) + fill via for-range loop. Slice to batch_count for the
                # iq_dispatch call (IQ parent iterates len(reqs) and accesses
                # req.inst — None padding would crash).
                reqs = [None] * s.cfg_dispatch_width
                for ri in range(s.cfg_dispatch_width):
                    if ri >= batch_count:
                        break
                    reqs[ri] = batch[ri][2]
                local_indices = s.iq_dispatch(reqs[:batch_count])
                # ADR 0033 §2: local_indices is List[int], one per req.
                # -1 (or missing) means the IQ couldn't allocate (cluster
                # full). The per-cluster capacity check in Phase A should
                # prevent this, but as a defensive safety net: un-pop the
                # instruction from the FIFO so it's retried next cycle,
                # and block the thread's dispatch. Without this, the inst
                # is popped from the FIFO + LSQ-inserted but never reaches
                # IQ, causing a ROB deadlock (inst in ROB with done=False
                # forever).
                # R_FV02 fix: range bound is cfg_dispatch_width (constant);
                # guard with batch_count (runtime) via early break.
                for bi in range(s.cfg_dispatch_width):
                    if bi >= batch_count:
                        break
                    tid = batch[bi][0]
                    inst_rec = batch[bi][1]
                    iq_req = batch[bi][2]
                    cluster_id = batch[bi][3]
                    local_idx = (
                        local_indices[bi] if bi < len(local_indices) else -1
                    )
                    if local_idx < 0:
                        # Safety net: un-pop so the inst stays in the FIFO
                        s.pending_fifo_pops[tid] -= 1
                        s.pending_fsm_next[tid] = FSM_BLOCKED
                        continue
                    # ADR 0033 §1: global_id = cluster_base + local_idx.
                    # NoOp (cluster_id == -1) routes to Int IQ by default
                    # in IQ parent's _get_cluster_iq; treat as Int here so
                    # global_id computation doesn't crash. NOPs have no
                    # dest phys reg so no producer/consumer tracking happens
                    # for them — the global_id is only used for stamping
                    # inst fields (harmless for NOPs).
                    effective_cluster_id = (
                        cluster_id if cluster_id >= 0 else P.Cluster_Int
                    )
                    cluster_base_id = cluster_base(effective_cluster_id)
                    my_global_id = cluster_base_id + local_idx
                    # ADR 0033 §9, §10: stamp inst with iq_local_id + cluster_id
                    # for fu_real_complete routing at Layer 4b/4c/4d.
                    if iq_req.inst is not None:
                        iq_req.inst.iq_local_id = local_idx
                        iq_req.inst.cluster_id = effective_cluster_id

                    # ADR 0033 §5 step 4: resolve producers for not-ready srcs.
                    # Build list of distinct producer_global_ids (§6 dedup).
                    # HW-friendly dedup (CL_MODELING_CHECKLIST R24 + "Iteration
                    # order is intentional"): ordered list + small-CAM
                    # membership scan instead of a Python set. Deterministic
                    # first-seen order; no sort() (a sorter is not
                    # RTL-convertible). Bounded by num_src_regs (≤ MaxSrcRegs)
                    # so the CAM is tiny.
                    # R24/R_FV02 fix: pre-allocate distinct_producers to
                    # cfg_max_src_regs (constant max per ADR §14) + count,
                    # instead of dynamic .append / range(num_src_regs).
                    distinct_producers = [None] * s.cfg_max_src_regs
                    distinct_producers_count = 0
                    # R_FV02 fix: range bound is cfg_max_src_regs (constant);
                    # guard with iq_req.num_src_regs (runtime) via early break.
                    for s_idx in range(s.cfg_max_src_regs):
                        if s_idx >= iq_req.num_src_regs:
                            break
                        is_ready = (
                            bool(iq_req.ready_src_idx[s_idx])
                            if s_idx < len(iq_req.ready_src_idx)
                            else True
                        )
                        if is_ready:
                            continue
                        src_flat = (
                            iq_req.phys_src_reg[s_idx].flat_index
                            if s_idx < len(iq_req.phys_src_reg)
                            else -1
                        )
                        if src_flat < 0:
                            continue
                        # ADR 0033 §7: shadow first (same-cycle producer),
                        # then sb_get_producer (stale-but-committed).
                        # ADR 0033 §2 (2026-07-19 grill resolution):
                        # sb_get_producer returns (ready, producer_id) tuple.
                        # The `ready` bit is the guard — when ready=True,
                        # producer_id is stale (no producer to wait for;
                        # the value is in PhysRegFile or will be bypassed).
                        # When ready=False, producer_id is meaningful
                        # (0..63, all valid; no sentinel collision with
                        # global_id=0 — Int cluster slot 0 is base+0=0).
                        if (
                            s.next_intra_batch_shadow_epoch[src_flat]
                            == s.intra_batch_shadow_epoch
                        ):
                            producer_gid = s.next_intra_batch_shadow[src_flat]
                            # Dedup via membership scan over the valid prefix
                            # (producer_gid is a non-None int, so the None
                            # padding never falsely matches).
                            if producer_gid not in distinct_producers:
                                # R24 fix: pre-allocated fixed-size + count.
                                distinct_producers[
                                    distinct_producers_count
                                ] = producer_gid
                                distinct_producers_count += 1
                            # ADR 0027: fire iq_set_dependency per-source with
                            # src_idx so the IQ parent routes RS1->primary,
                            # RS2->STD for store-type entries.
                            s.iq_set_dependency(
                                producer_gid, my_global_id, s_idx
                            )
                        else:
                            ready, producer_gid = s.sb_get_producer(src_flat)
                            if ready:
                                # Src is ready — no producer to wait for.
                                # The producer committed+completed before
                                # this dispatch (Scoreboard.setReg cleared
                                # producer_id). Override ready_src_idx so
                                # the IQ marks this source as ready at insert
                                # time. Without this, the IQ sees rsi=False
                                # and sb_val=0, computes all_srcs_ready=False
                                # with pending_src_count=0 — a deadlock
                                # since no wakeup will ever set it True.
                                iq_req.ready_src_idx[s_idx] = True
                                continue
                            if producer_gid not in distinct_producers:
                                # R24 fix: pre-allocated fixed-size + count.
                                distinct_producers[
                                    distinct_producers_count
                                ] = producer_gid
                                distinct_producers_count += 1
                            # ADR 0027: fire iq_set_dependency per-source with
                            # src_idx so the IQ parent routes RS1->primary,
                            # RS2->STD for store-type entries.
                            s.iq_set_dependency(
                                producer_gid, my_global_id, s_idx
                            )

                    # ADR 0033 §5 step 3: pending_src_count = count of distinct
                    # producers. NOTE: the IQ parent's iq_set_dependency also
                    # increments the consumer's pending_src_count (chicken-egg:
                    # the consumer's local_idx is only known after iq_dispatch).
                    # To avoid double-counting, we set pending_src_count=0 on
                    # the req here and let iq_set_dependency do the increment.
                    # The field on the req is for documentation/inspection
                    # only — it is NOT used by the IQ's @update_ff (which
                    # uses increment_src_count instead). The tests check this
                    # field equals distinct_producers_count for visibility.
                    iq_req.pending_src_count = distinct_producers_count

                    # ADR 0027: iq_set_dependency fired per-source above

                    # ADR 0033 §5 step 5: setProducer on Scoreboard for each
                    # dest reg + record in shadow for same-cycle consumers.
                    # R_FV02 fix: range bound is cfg_max_dest_regs (constant);
                    # guard with iq_req.num_dest_regs (runtime) via early break.
                    for d_idx in range(s.cfg_max_dest_regs):
                        if d_idx >= iq_req.num_dest_regs:
                            break
                        if d_idx >= len(iq_req.phys_dest_reg):
                            break
                        dest_flat = iq_req.phys_dest_reg[d_idx].flat_index
                        s.sb_set_producer(dest_flat, my_global_id)
                        s.next_intra_batch_shadow[dest_flat] = my_global_id
                        s.next_intra_batch_shadow_epoch[dest_flat] = (
                            s.intra_batch_shadow_epoch
                        )

            s.next_rr_tid = (
                start_tid + 1
            ) % s.cfg_max_threads  # R15: buffer via next_

        s.up_process = up_process

        # -------------------------------------------------------------------
        # @update_ff: apply pops, filter, FSM → state_*
        # DISPATCH-2: pops deferred here (removes from state_fifos head).
        # DISPATCH-3: FSM transitions committed here.
        # -------------------------------------------------------------------
        @update_ff
        def up_commit():
            if s.reset:
                s.state_fifos = _make_state_fifos()
                s.state_fsm = _make_state_fsm()
                s.state_squash_boundary = [0] * s.cfg_max_threads
                s.pending_rename_req = _make_rename_req_slot()
                s.pending_squash_seqnum = [0] * s.cfg_max_threads
                s.pending_fifo_pops = [0] * s.cfg_max_threads
                s.pending_fifo_filter = [0] * s.cfg_max_threads
                s.pending_drain_all = [False] * s.cfg_max_threads
                s.pending_drain_seqnum = [0] * s.cfg_max_threads
                s.pending_drain_pos = [None] * s.cfg_max_threads
                s.pending_fsm_next = [None] * s.cfg_max_threads
                s.state_rr_tid = 0
                s.pending_rename_entries_count = 0
                s.pending_rename_entries = _make_pending_rename_entries()
                s.pending_rename_entries_tid = [0] * s.cfg_rename_width
                s.next_rr_tid = 0
                s.next_dispatch_view = _make_dispatch_view()
                s.next_dispatch_view_counts = [0] * s.cfg_max_threads
                s.state_was_blocked = [False] * s.cfg_max_threads
                s.next_intra_batch_shadow = _make_intra_batch_shadow()
                s.next_intra_batch_shadow_epoch = (
                    _make_intra_batch_shadow_epoch()
                )
                s.intra_batch_shadow_epoch = 1
            else:
                # ---- 0. Snapshot state_was_blocked BEFORE push/pop (W4) ----
                # Captures last cycle's FIFO fullness so next cycle's
                # @update_once can detect full->non-full transition.
                # "Blocked" = FIFO can't accept a full rename batch
                # (len + cfg_rename_width > cfg_dispatch_fifo_capacity).
                for tid in range(s.cfg_max_threads):
                    s.state_was_blocked[tid] = (
                        len(s.state_fifos[tid]) + s.cfg_rename_width
                        > s.cfg_dispatch_fifo_capacity
                    )

                # ---- 1. Commit pending rename entries -> state_fifos (R24: += instead of .append) ----
                for pi in range(s.cfg_rename_width):
                    if pi >= s.pending_rename_entries_count:
                        break
                    tid = s.pending_rename_entries_tid[pi]
                    # C-R4-1: slots below pending_rename_entries_count
                    # are non-None by the push loop's construction (it
                    # skips None records); the annotated binding states
                    # the record type at the fifo commit so the +=
                    # concatenation is record-typed on both sides.
                    _commit_entry: RenameInstRecord = (
                        s.pending_rename_entries[pi]
                    )
                    s.state_fifos[tid] += [_commit_entry]
                s.pending_rename_entries_count = 0

                for tid in range(s.cfg_max_threads):
                    # ---- 2. Apply the P7-D4 drain: drop the entries
                    # YOUNGER than the squash boundary (wrong-path present
                    # copies); correct-path in-ROB entries awaiting IQ
                    # dispatch are KEPT (_p7_fifo_keep).  Post-redirect
                    # refill entries are newer than the latch clear and
                    # unaffected.
                    if s.pending_drain_all[tid]:
                        _kept = []
                        for _di in range(s.cfg_dispatch_fifo_capacity):
                            if _di >= len(s.state_fifos[tid]):
                                break
                            _e = s.state_fifos[tid][_di]
                            if _p7_fifo_keep(_e, tid):
                                _kept.append(_e)
                        s.state_fifos[tid] = _kept
                        s.state_squash_boundary[tid] = (
                            s.pending_drain_seqnum[tid]
                        )
                        s.pending_drain_all[tid] = False
                        s.pending_drain_pos[tid] = None
                        s.pending_fifo_filter[tid] = 0

                    # ---- 3. Apply pops ----
                    pop_count = s.pending_fifo_pops[tid]
                    if pop_count > 0:
                        s.state_fifos[tid] = s.state_fifos[tid][pop_count:]
                        s.pending_fifo_pops[tid] = 0

                    # ---- 4. Commit FSM transitions ----
                    next_fsm = s.pending_fsm_next[tid]
                    if next_fsm is not None:
                        s.state_fsm[tid] = next_fsm
                        s.pending_fsm_next[tid] = None

                # ---- 5. Commit next_rr_tid (R15 fix) ----
                s.state_rr_tid = s.next_rr_tid

        s.up_commit = up_commit

        s.add_constraints(
            # PendingVarCheckPass: rename_to_iew writes pending_rename_req;
            # up_process reads it (already existed, kept for documentation).
            M(s.rename_to_iew) < U(up_process),
            M(s.rename_to_iew.rdy) < U(up_process),
            M(s.ic_squash) < U(up_process),
            M(s.ic_squash.rdy) < U(up_process),
            M(s.iq_dispatch) < U(up_process),
            M(s.iq_dispatch.rdy) < U(up_process),
            M(s.lsq_insert_load) < U(up_process),
            M(s.lsq_insert_load.rdy) < U(up_process),
            M(s.lsq_insert_store) < U(up_process),
            M(s.lsq_insert_store.rdy) < U(up_process),
            # ADR 0033 §11: new CallerIfcCL outputs must be called during
            # up_process (Phase B post-processing). sb_get_producer is read
            # BEFORE sb_set_producer fires (per-source then per-dest), so the
            # constraint M < U ensures the method stores into its pending
            # buffer before up_process reads it (though here it's the same
            # block reading AND writing — the constraint documents the order).
            M(s.sb_set_producer) < U(up_process),
            M(s.sb_set_producer.rdy) < U(up_process),
            M(s.sb_get_producer) < U(up_process),
            M(s.sb_get_producer.rdy) < U(up_process),
            M(s.iq_set_dependency) < U(up_process),
            M(s.iq_set_dependency.rdy) < U(up_process),
        )

        # -------------------------------------------------------------------
        # Phase 3 (W4): Backward bus contribution.
        # Fires every cycle with Dispatch's contribution to the backward bus:
        #   bc_iew_block[tid]   - True if FIFO is full (can't accept from Rename)
        #   bc_iew_unblock[tid] - True if FIFO was full last cycle but now has space
        # -------------------------------------------------------------------
        s.bc_contribution = CallerIfcCL(Type=BackwardCtrlBus)

        # R32: local helper wrapping external @dataclass constructor.
        # cl_check: const_func
        def _make_backward_bus():
            return BackwardCtrlBus()

        @update_once
        def up_bc_contribute():
            bus = _make_backward_bus()
            # Build lists of cfg_max_threads size (BackwardCtrlBus defaults
            # to P.MaxThreads which may be smaller than cfg_max_threads).
            block_list = [False] * s.cfg_max_threads
            unblock_list = [False] * s.cfg_max_threads
            for tid in range(s.cfg_max_threads):
                # "Full" = can't accept a full rename batch
                fifo_full = (
                    len(s.state_fifos[tid]) + s.cfg_rename_width
                    > s.cfg_dispatch_fifo_capacity
                )
                block_list[tid] = fifo_full
                unblock_list[tid] = s.state_was_blocked[tid] and not fifo_full
            bus.bc_iew_block = block_list
            bus.bc_iew_unblock = unblock_list
            s.bc_contribution(bus)

        s.up_bc_contribute = up_bc_contribute
