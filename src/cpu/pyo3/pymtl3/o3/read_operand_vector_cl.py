"""ReadOperandVectorCL — Vector cluster operand read (2026-07-09, Round 8b).

The Vector cluster's one addition to the base is the OPERAND
PACK (V-2.5b): a VEC_ALU_VV instruction's sources are repacked
into the static-ISA dialect's lane layout before the handoff,
because the base loop delivers one full-width value per source
register while the dialect's VV arm consumes 64-bit lanes in
spec position (see interfaces/static_isa_compute.py):

    od[0..1] = vec_src_0 lo/hi      od[2..3] = vec_src_1 lo/hi
    od[4..5] = v0 lo/hi             od[6..7] = vec_src_2 lo/hi
    od[8]    = the FMA .vf scalar (its family's diversion)
    od[9..10] = vd lo/hi - the OLD dest value (V-5b): the
    compute seeds its result from it, so elements outside the
    body's write set keep their architectural values. Read by
    the pack itself through phys_old_dest_reg, bypass first,
    then rf_read - the v0 pattern.
    scalar overlay: od[0] doubles as scalar_val / src_val_0
    (the dialect sources both from _od(od, 0)), which is exactly
    right for the .vx forms, whose bodies never read vec_src_0.

Slot assignment is by SPEC POSITION (VS1 -> slot 0, VS2 ->
slot 1, VS3 -> slot 2, RS1 -> the scalar overlay), recovered
from (num_src_regs, per-source reg_class on phys_src_reg) —
the snapshot carries no srcRegSpecs. The patterns over the
served VEC_ALU_VV census (220 classes, probe-verified):

    [VS1, VS2]      -> slots 0, 1        [VS2]       -> slot 1
    [VS1, VS2, VS3] -> slots 0, 1, 2     [RS1]       -> scalar
    [RS1, VS2]      -> scalar, slot 1    [VS1]       -> slot 0
    [RS1, VS2, VS3] -> scalar, slots 1, 2   []     -> (no sources)

[VS1] is exactly one served class, Vmv_v_v (named in
_pack_layout); every other single-vec-source form is [VS2].
A shape outside this census leaves the pack the identity —
FUPool's coverage assertion remains the discovery
mechanism for such classes, as before.

The vector FP classes (V-4c) mostly fall inside the census
above ([VS1, VS2], [RS1, VS2], [VS2], [VS1, VS2, VS3] are
already correct in spec position). Three named families
are exceptions, keyed on pyisa_class in _pack_layout:

    [VD, VS1, VS2]  -> slots 2, 0, 1   (widening MAC .vv:
                                        vd is a source and
                                        belongs in vec_src_2)
    [VD, RS1, VS2]  -> slots 2, -, 1   (widening MAC .vf)
    [VS1, RS1, VS2, VS3] -> 0, -, 1, 2 (FMA .vf: the scalar
                                        does NOT ride the
                                        od[0] overlay — vs1
                                        owns lanes 0..1 — so
                                        it is diverted to a
                                        ninth lane, od[8],
                                        which the dialect's
                                        per-tag scalar
                                        override sources for
                                        exactly these tags)

v0 is read by the pack itself — bypass_query on
phys_mask_reg.flat_index first, then rf_read, the base loop's
own order — whenever the category is VEC_ALU_VV. An unstamped
phys_mask_reg (reg_class != REG_CLASS_VEC) asserts loudly
rather than reading INT phys 0 as a mask.

The pack runs identically in Python land for both fixture
arms (vecpath); its output is the compiled FUPool arm's
input. Lane split is value & MASK64 / value >> 64 — exact in
Python land.
"""

from .read_operand_base_cl import ReadOperandBaseCL, ReadOperandCfg
from typing import List, Optional, Tuple
from .interfaces.types import REG_CLASS_INT, REG_CLASS_VEC
from .interfaces.inst_snapshot_ifc import InstSnapshot

_MASK64 = (1 << 64) - 1

# V-4c FP pack arms, keyed on pyisa_class (see the module
# docstring). The widening-MAC families declare vd itself
# as their first source; the FMA .vf family interleaves
# its scalar between vs1 and vs2. The key tests in
# _pack_layout are literal equality chains, NOT set
# membership: pyisa_class crosses the compiled export
# ABI as an intern code whose value set must close over
# compile-time literals in the translated tree, which a
# module-level set constant defeats.


def _pack_layout(inst):
    """Per-source slot assignment for the VV pack.

    Returns a list over the instruction's sources of slot
    indices: -1 for the scalar (the RS1 overlay at od[0]) or
    0/1/2 for vec_src_0/1/2 — or None for a source shape
    outside the served VEC_ALU_VV census, in which case the
    pack stays identity.
    """
    n = inst.num_src_regs
    classes = []
    n_vec = 0
    n_int = 0
    for i in range(n):
        c = inst.phys_src_reg[i].reg_class
        if c != REG_CLASS_INT and c != REG_CLASS_VEC:
            return None
        classes.append(c)
        if c == REG_CLASS_VEC:
            n_vec += 1
        else:
            n_int += 1
    if n_int > 1 or n_vec > 3:
        return None
    # V-4c FP arms (keyed on pyisa_class; the shapes are
    # asserted against the census the names imply).
    pc = inst.pyisa_class
    if (pc == "Vfwmacc_vv" or pc == "Vfwnmacc_vv"
            or pc == "Vfwmsac_vv" or pc == "Vfwnmsac_vv"):
        if classes == [REG_CLASS_VEC] * 3:
            return [2, 0, 1]
        return None
    if (pc == "Vfwmacc_vf" or pc == "Vfwnmacc_vf"
            or pc == "Vfwmsac_vf" or pc == "Vfwnmsac_vf"):
        if classes == [REG_CLASS_VEC, REG_CLASS_INT, REG_CLASS_VEC]:
            return [2, -1, 1]
        return None
    if (pc == "Vfmacc_vf" or pc == "Vfmsac_vf"
            or pc == "Vfnmacc_vf" or pc == "Vfnmsac_vf"
            or pc == "Vfmadd_vf" or pc == "Vfmsub_vf"
            or pc == "Vfnmadd_vf" or pc == "Vfnmsub_vf"):
        if classes == [REG_CLASS_VEC, REG_CLASS_INT,
                       REG_CLASS_VEC, REG_CLASS_VEC]:
            # -2: the scalar is diverted to lane 8 (see the
            # module docstring), NOT the od[0] overlay.
            return [0, -2, 1, 2]
        return None
    if n_int == 1:
        # The scalar rides od[0]; vec sources take spec slots
        # from VS2 on ([RS1, VS2] / [RS1, VS2, VS3]).
        if classes[0] != REG_CLASS_INT or n_vec > 2:
            return None
        vec_slots = [1, 2, 2]
    elif n_vec >= 2:
        vec_slots = [0, 1, 2]
    elif inst.pyisa_class == "Vmv_v_v":
        # The served set's only [VS1]-only form.
        vec_slots = [0, 0, 0]
    else:
        # Every other single-vec-source served form is [VS2].
        vec_slots = [1, 1, 1]
    layout = []
    vi = 0
    for c in classes:
        if c == REG_CLASS_INT:
            layout.append(-1)
        else:
            layout.append(vec_slots[vi])
            vi += 1
    return layout


class ReadOperandVectorCL(ReadOperandBaseCL):
    """Vector cluster ReadOperand (VV operand pack override)."""

    def construct(s, cfg: ReadOperandCfg = ReadOperandCfg()):
        super().construct(cfg=cfg)

        def _pack_operands(inst: Optional[InstSnapshot], operands: List[int], num_src: int) -> Tuple[List[int], int]:
            """Pack a VEC_ALU_VV instruction's sources into the
            dialect's operands_data (see module docstring).
            Any other category — and any VV source shape outside
            the served census — passes through unchanged.
            """
            if inst is not None and \
                    inst.category == "VEC_EXTRACT_TO_SCALAR":
                # V-5c: the extract arm's lane layout is the
                # generated arm's dataclass field order: the
                # single vector source at od[0..1], v0 at
                # od[2..3] (read through the mask stamp like
                # the VV pack's, bypass first, then rf_read).
                mask_reg = inst.phys_mask_reg
                assert mask_reg.reg_class == REG_CLASS_VEC, (
                    "ReadOperandVectorCL pack: "
                    "VEC_EXTRACT_TO_SCALAR instruction "
                    f"({inst.pyisa_class}) without a stamped "
                    "phys_mask_reg - Rename (or the harness) "
                    "must stamp the v0 phys reg exactly like "
                    "phys_src_reg"
                )
                bq_hit, bq_data = s.bypass_query(
                    mask_reg.flat_index)
                v0 = int(bq_data) if bq_hit else s.rf_read(mask_reg)
                val = operands[0] if num_src > 0 else 0
                return [
                    val & _MASK64, (val >> 64) & _MASK64,
                    v0 & _MASK64, (v0 >> 64) & _MASK64,
                ], 4
            if inst is None or inst.category != "VEC_ALU_VV":
                return operands, num_src
            layout = _pack_layout(inst)
            if layout is None:
                return operands, num_src
            mask_reg = inst.phys_mask_reg
            assert mask_reg.reg_class == REG_CLASS_VEC, (
                "ReadOperandVectorCL pack: VEC_ALU_VV instruction "
                f"({inst.pyisa_class}) without a stamped "
                "phys_mask_reg — Rename (or the harness) must stamp "
                "the v0 phys reg exactly like phys_src_reg"
            )
            bq_hit, bq_data = s.bypass_query(mask_reg.flat_index)
            v0 = int(bq_data) if bq_hit else s.rf_read(mask_reg)
            lanes = [0] * 8
            lanes[4] = v0 & _MASK64
            lanes[5] = (v0 >> 64) & _MASK64
            n_lanes = 8
            for i in range(num_src):
                slot = layout[i]
                val = operands[i]
                if slot == -2:
                    # The FMA .vf scalar: a ninth lane.
                    if n_lanes == 8:
                        lanes = lanes + [0]
                        n_lanes = 9
                    lanes[8] = val
                elif slot < 0:
                    lanes[0] = val
                else:
                    # Slot -> lane base: vec_src_0/1 at 0/2,
                    # vec_src_2 at 6 (lanes 4..5 are v0's).
                    base = (0, 2, 6)[slot]
                    lanes[base] = val & _MASK64
                    lanes[base + 1] = (val >> 64) & _MASK64
            old_dest = inst.phys_old_dest_reg
            assert old_dest.reg_class == REG_CLASS_VEC, (
                "ReadOperandVectorCL pack: VEC_ALU_VV instruction "
                f"({inst.pyisa_class}) without a stamped "
                "phys_old_dest_reg - Rename (or the harness) must "
                "stamp the old dest phys reg exactly like "
                "phys_dest_reg"
            )
            bq_hit, bq_data = s.bypass_query(old_dest.flat_index)
            old_vd = int(bq_data) if bq_hit else s.rf_read(old_dest)
            while n_lanes < 11:
                lanes = lanes + [0]
                n_lanes += 1
            lanes[9] = old_vd & _MASK64
            lanes[10] = (old_vd >> 64) & _MASK64
            return lanes, n_lanes

        s._pack_operands = _pack_operands
