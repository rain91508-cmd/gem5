"""ReadOperandMemCL — Memory cluster operand read (2026-07-09, Round 8b).

Overrides base class handoff for STA/STD/LDA routing:
  - STA → fu_operand (Mem FUPool's AddressCalcFU) for eff_addr computation
  - STD → LSQ execute_store_data (caller port) with store data
  - LDA → fu_operand (Mem FUPool's AddressCalcFU) for eff_addr computation

ADR 0027: Routing B — FUPool handles eff_addr, LSQ independent.
IEW-1 fix: the STD path is a CallerIfcCL port, wired by IEWCL to
its own lsq_execute_store_data port (pass-through to the LSQ).

V-3b: this cluster also owns the vec-LSU OPERAND PACK
(the base hook's second override - the base docstring's
"Mem does not override" note predates it): a
VEC_LSU_UNIT_STRIDE_LOAD / _STORE instruction's sources
are repacked into the static-ISA dialect's lane layout
(see _pack_operands below).
"""

from pymtl3 import CallerIfcCL

from .read_operand_base_cl import ReadOperandBaseCL, ReadOperandCfg
from typing import List, Optional, Tuple
from .interfaces.iq_issue_ifc import MemUopType
from .interfaces.inst_snapshot_ifc import InstSnapshot
from .interfaces.types import REG_CLASS_INT, REG_CLASS_VEC

_MASK64 = (1 << 64) - 1

def _lsu_layout(inst):
    """Per-source lane plan for the vec-LSU pack, by SPEC
    POSITION recovered from per-source reg_class (the
    snapshot carries no srcRegSpecs - the Vector pack's
    recovery pattern).

    Returns the layout, which maps each source index to
    a lane role: "base" (the RS1 scalar), "idx" (a VS2
    index vector), "data" (the VS3 store data) - or None
    for a shape outside the served census (loads: [RS1],
    [RS1, RS2], [RS1, VS2]; stores: [RS1, VS3],
    [RS1, RS2, VS3], [RS1, VS2, VS3] - the strided and
    indexed store shapes joined at V-5e), in which case
    the pack asserts (see _pack_operands).
    (A bare list return, not a (kind, layout) tuple: the
    tuple unpack defeats the compiled mirror's _unpack
    realization, and the kind was never used.)
    """
    n = inst.num_src_regs
    classes = [inst.phys_src_reg[i].reg_class for i in range(n)]
    if inst.category == "VEC_LSU_UNIT_STRIDE_LOAD":
        if classes == [REG_CLASS_INT]:
            return ["base"]
        if classes == [REG_CLASS_INT, REG_CLASS_INT]:
            return ["base", "stride"]
        if classes == [REG_CLASS_INT, REG_CLASS_VEC]:
            return ["base", "idx"]
        return None
    # VEC_LSU_UNIT_STRIDE_STORE
    if classes == [REG_CLASS_INT, REG_CLASS_VEC]:
        return ["base", "data"]
    if classes == [REG_CLASS_INT, REG_CLASS_INT,
                   REG_CLASS_VEC]:
        return ["base", "stride", "data"]
    if classes == [REG_CLASS_INT, REG_CLASS_VEC,
                   REG_CLASS_VEC]:
        return ["base", "idx", "data"]
    return None


class ReadOperandMemCL(ReadOperandBaseCL):
    """Memory cluster ReadOperand with STA/STD/LDA routing override."""

    def construct(s, cfg: ReadOperandCfg = ReadOperandCfg()):
        super().construct(cfg=cfg)
        # LSQ execute_store_data, as a caller port: IEWCL wires it to
        # its own lsq_execute_store_data port (the pass-through to the
        # LSQ).  Unwired (standalone tests) the STD handoff is skipped.
        s.execute_store_data = CallerIfcCL()

        def _route_handoff(req, wbinfo, operands, num_src):
            """Override: route STD to LSQ, STA/LDA/NONE to FUPool."""
            if req.uop_type == MemUopType.STD:
                # STD: send store data to LSQ directly via the port.
                # execute_store_data signature: (sq_idx, data, tid, squashed=False)
                # Store data is rs2 (last source register for stores).
                # Both int stores (SW: [rs1=base, rs2=data]) and float
                # stores (FSW: [rs1=base, rs2=float_data]) have rs2 as
                # the last operand. Use operands[num_src - 1] for
                # correctness (operands is pre-allocated to MaxSrcRegs
                # with None padding beyond num_src).
                if s.execute_store_data.rdy.method is not None:
                    tid = req.inst.tid if req.inst else 0
                    if (
                        req.inst is not None
                        and req.inst.category in (
                            "VEC_LSU_UNIT_STRIDE_LOAD",
                            "VEC_LSU_UNIT_STRIDE_STORE",
                        )
                    ):
                        # V-3b: the vec store's datum is the
                        # VS3 VecValue, packed at lanes 4..5
                        # by _pack_operands (the STD uop
                        # shares the STA's snapshot and full
                        # source list, so the pack ran for
                        # this req too).  Only the low lane
                        # is handed to the SQ: a vec entry's
                        # store_data is consumed solely by
                        # the forwarding CAM, whose range
                        # covers element 0's bytes alone
                        # (consumer census + instrumented
                        # probe, fourth_instance_folding_
                        # pricing.md, 2026-12-17); the
                        # per-element datum rides
                        # vec_store_data.  The high lane has
                        # no reader, and the 128-bit pack
                        # (operands[5] << 64) collapses in
                        # compiled int64 - the idiom class's
                        # fourth instance, retired by
                        # dropping the pack to the operative
                        # datum (shape (ii) of the pricing).
                        data = operands[4]
                    else:
                        data = operands[num_src - 1] if num_src > 0 else 0
                    s.execute_store_data(
                        req.sq_idx, data, tid,
                    )
                return False  # suppress fu_operand
            # STA / LDA / NONE: route to FUPool (AddressCalcFU for STA/LDA)
            return True  # allow base class fu_operand

        s._route_handoff = _route_handoff

        def _pack_operands(inst: Optional[InstSnapshot], operands: List[int], num_src: int) -> Tuple[List[int], int]:
            """Pack a vec-LSU instruction's sources into the
            dialect's 8-lane operands_data (the generated
            arms' convention, static_isa_compute.py):

                loads:  od[0] = base (also src_val_0 /
                        scalar_val), od[1] = src_val_1 (the
                        stride - inert for the served
                        families), od[2..3] = the index
                        vector (vec_src_1); v0 rides
                        od[0..1], read by no body.
                stores: od[0] = base (scalar_val),
                        od[1] = the stride (src_val_1),
                        od[4..5] = the store data
                        (vec_src_0), od[6..7] = the index
                        vector (vec_src_1); v0 rides
                        od[2..3], vec_src od[0..1] - read
                        by no body. (The "idx" role is
                        category-relative: the load arm's
                        vec_src_1 sits at od[2..3].)

            Any other category passes through unchanged.
            A vec-LSU source shape outside the served
            census asserts loudly (the census: 79 classes
            since V-5e, probe-verified at V-3a / V-5e) -
            FUPool's
            coverage assertion is not the discovery
            mechanism here because a silent identity pack
            would compute wrong addresses, not decline.
            """
            if inst is None or inst.category not in (
                "VEC_LSU_UNIT_STRIDE_LOAD",
                "VEC_LSU_UNIT_STRIDE_STORE",
            ):
                return operands, num_src
            layout = _lsu_layout(inst)
            assert layout is not None, (
                "ReadOperandMemCL pack: vec-LSU instruction "
                f"({inst.pyisa_class}) with a source shape "
                "outside the served census - the pack has no "
                "lane layout for it"
            )
            lanes = [0] * 8
            for i in range(num_src):
                role = layout[i]
                val = operands[i]
                if role == "base":
                    lanes[0] = val
                elif role == "stride":
                    lanes[1] = val
                elif role == "idx":
                    if inst.category == \
                            "VEC_LSU_UNIT_STRIDE_STORE":
                        lanes[6] = val & _MASK64
                        lanes[7] = (val >> 64) & _MASK64
                    else:
                        lanes[2] = val & _MASK64
                        lanes[3] = (val >> 64) & _MASK64
                elif role == "data":
                    lanes[4] = val & _MASK64
                    lanes[5] = (val >> 64) & _MASK64
            if inst.category == "VEC_LSU_UNIT_STRIDE_LOAD":
                # V-5b: the old vd rides lanes 6..7 (read
                # through phys_old_dest_reg, bypass first,
                # then rf_read - the Vector pack's pattern);
                # FUPool's latch moves it onto the completion
                # bundle for the LSQ walker's assembly seed,
                # so a partially-covering load leaves the
                # uncovered elements undisturbed.
                old_dest = inst.phys_old_dest_reg
                assert old_dest.reg_class == REG_CLASS_VEC, (
                    "ReadOperandMemCL pack: vec-LSU load "
                    f"({inst.pyisa_class}) without a stamped "
                    "phys_old_dest_reg - Rename (or the harness) "
                    "must stamp the old dest phys reg exactly "
                    "like phys_dest_reg"
                )
                bq_hit, bq_data = s.bypass_query(
                    old_dest.flat_index)
                old_vd = int(bq_data) if bq_hit else s.rf_read(old_dest)
                lanes[6] = old_vd & _MASK64
                lanes[7] = (old_vd >> 64) & _MASK64
            return lanes, 8

        s._pack_operands = _pack_operands
