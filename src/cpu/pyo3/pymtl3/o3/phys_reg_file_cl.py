"""PhysRegFileCL — Physical Register File CL component.

Spec reference: PhysRegFile_Block_Spec.md (all sections)

Per-class SRAM arrays (Int, Float, Vec, VecElem, VecPred, Mat, CC).
Combinational read (CalleeIfcCL `read_reg`), registered write (per-port
CalleeIfcCL `writeReg_<cls>_<w>`). No same-cycle write→read bypass (§5.3).

Thread-agnostic (§1). CC class omitted when NumPhysCCRegs == 0 (RISC-V).
Per-class WritePorts derivation per ADR 0010 (§7).

5-Layer Design Pattern (pymtl3-modeling skill):
  Layer 1: CalleeIfcCL methods (read_reg, writeReg_*) → pending_*
  Layer 5: @update_ff up_commit — commits pending_* → state_*
  (No @update_once needed — read path is pure combinational lookup.)

cl_checker --fv-strict compliance:
  - All @update_ff loops use `for i in range(N)` with compile-time N
  - No getattr() inside @update_ff (explicit per-class code paths)
  - All cfg_* / state_* / pending_* variables use recognized prefixes
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from dataclasses import dataclass

from pymtl3 import *

from .interfaces.types import (
    REG_CLASS_CC,
    REG_CLASS_FLOAT,
    REG_CLASS_INT,
    REG_CLASS_MAT,
    REG_CLASS_VEC,
    REG_CLASS_VEC_ELEM,
    REG_CLASS_VEC_PRED,
    PhysRegId,
)
from .interfaces.wb_physreg_ifc import PhysRegFileWritePort
from .params import O3Params as P


# ADR 0025 flat-index bases and class maps for the write-port
# factory (module constants: one definition, read by every
# _make_write_method call).
_CLS_TO_BASE = {
    "int":     P.FlatIndexBase_Int,
    "float":   P.FlatIndexBase_Float,
    "vec":     P.FlatIndexBase_Vec,
    "vecelem": P.FlatIndexBase_VecElem,
    "vecpred": P.FlatIndexBase_VecPred,
    "mat":     P.FlatIndexBase_Mat,
    "cc":      P.FlatIndexBase_CC,
}
_CLS_TO_REG_CLASS = {
    "int":     REG_CLASS_INT,
    "float":   REG_CLASS_FLOAT,
    "vec":     REG_CLASS_VEC,
    "vecelem": REG_CLASS_VEC_ELEM,
    "vecpred": REG_CLASS_VEC_PRED,
    "mat":     REG_CLASS_MAT,
    "cc":      REG_CLASS_CC,
}
_CLS_TO_PENDING_ROW = {
    "int": 0,
    "float": 1,
    "vec": 2,
    "vecelem": 3,
    "vecpred": 4,
    "mat": 5,
    "cc": 6,
}


# Per-spec §3.4 / §3.1: classes that have SRAM storage.
# (MiscReg never has SRAM in PhysRegFile — lives in CSR file per §2.3.)


@dataclass(frozen=True)
class PhysRegFileCfg:
    num_int_regs: int = P.NumPhysIntRegs
    num_float_regs: int = P.NumPhysFloatRegs
    num_vec_regs: int = P.NumPhysVecRegs
    num_vecelem_regs: int = P.NumPhysVecElemRegs
    num_vecpred_regs: int = P.NumPhysVecPredRegs
    num_mat_regs: int = P.NumPhysMatRegs
    num_cc_regs: int = P.NumPhysCCRegs
    write_ports_int: int = P.WritePorts_Int
    write_ports_float: int = P.WritePorts_Float
    write_ports_vec: int = P.WritePorts_Vec
    write_ports_vecelem: int = P.WritePorts_VecElem
    write_ports_vecpred: int = P.WritePorts_VecPred
    write_ports_mat: int = P.WritePorts_Mat
    write_ports_cc: int = P.WritePorts_CC


class PhysRegFileCL(Component):
    """Physical Register File CL (Spec: PhysRegFile_Block_Spec.md).

    Per-class SRAM arrays. Combinational read, registered write (no bypass).
    Thread-agnostic. CC class omitted when NumPhysCCRegs == 0 (RISC-V).

    Layer 1: read_reg / writeReg_<cls>_<w> CalleeIfcCL methods buffer into pending_*
    Layer 5: up_commit @update_ff commits pending_* → state_*

    The pending_* buffers are sized per-class to WritePorts[cls] entries
    (ADR 0010 per-class derivation, not uniform WritebackWidth).
    """

    def construct(s, cfg: PhysRegFileCfg = PhysRegFileCfg()):
        # -------------------------------------------------------------------
        # Per-class sizes & write-port counts (Spec §7, ADR 0010).
        # Stored as cfg_* (configuration metadata — only assigned in
        # construct(), never modified in @update_ff / @update_once).
        # -------------------------------------------------------------------
        s.cfg_num_int = cfg.num_int_regs
        s.cfg_num_float = cfg.num_float_regs
        s.cfg_num_vec = cfg.num_vec_regs
        s.cfg_num_vecelem = cfg.num_vecelem_regs
        s.cfg_num_vecpred = cfg.num_vecpred_regs
        s.cfg_num_mat = cfg.num_mat_regs
        s.cfg_num_cc = cfg.num_cc_regs
        s.cfg_write_ports_int = cfg.write_ports_int
        s.cfg_write_ports_float = cfg.write_ports_float
        s.cfg_write_ports_vec = cfg.write_ports_vec
        s.cfg_write_ports_vecelem = cfg.write_ports_vecelem
        s.cfg_write_ports_vecpred = cfg.write_ports_vecpred
        s.cfg_write_ports_mat = cfg.write_ports_mat
        s.cfg_write_ports_cc = cfg.write_ports_cc

        # Per-class instantiation flags (Spec §3.1: classes with
        # NumPhysRegs > 0 are instantiated). Misc never has SRAM (§2.3).
        s.cfg_has_int = cfg.num_int_regs > 0
        s.cfg_has_float = cfg.num_float_regs > 0
        s.cfg_has_vec = cfg.num_vec_regs > 0
        s.cfg_has_vecelem = cfg.num_vecelem_regs > 0
        s.cfg_has_vecpred = cfg.num_vecpred_regs > 0
        s.cfg_has_mat = cfg.num_mat_regs > 0
        s.cfg_has_cc = cfg.num_cc_regs > 0

        # Per-class constants for read_reg dispatch (Spec §3.4)
        s.cfg_cls_const_int = REG_CLASS_INT
        s.cfg_cls_const_float = REG_CLASS_FLOAT
        s.cfg_cls_const_vec = REG_CLASS_VEC
        s.cfg_cls_const_vecelem = REG_CLASS_VEC_ELEM
        s.cfg_cls_const_vecpred = REG_CLASS_VEC_PRED
        s.cfg_cls_const_mat = REG_CLASS_MAT
        s.cfg_cls_const_cc = REG_CLASS_CC

        # -------------------------------------------------------------------
        # Layer 5: state_* SRAM arrays (Spec §3.1, §4.3)
        # Python lists — written only by @update_ff up_commit, read by
        # combinational read_reg method. State is undefined after reset
        # (Spec §4.4) but Python list init = 0 for testability.
        #
        # All classes are declared unconditionally (with size 0 when the
        # class is omitted) so that @update_ff can uniformly reference
        # s.state_<cls> / s.pending_<cls> without runtime attribute
        # existence checks (PyMTL3 static analysis requires all attributes
        # accessed in @update_ff to be declared). The range(0) loops on
        # omitted classes are no-ops.
        #
        # R_FV12: initial values must be constant expressions. We use
        # const_func helpers (_make_state / _make_pending) so the same
        # call expression appears in both construct init and @update_ff
        # reset (R17 value-match requirement).
        # -------------------------------------------------------------------

        # cl_check: const_func
        def _make_state(num_regs):
            """Create a fresh state SRAM array of size num_regs (all zeros).

            R_FV12: const_func — pure (no s.* writes, no ifc calls).
            R_FV02: no range() here, only [0] * num_regs (no loop bound).
            """
            return [0] * num_regs

        # -------------------------------------------------------------------
        # Per-class const_funcs for pending_* buffers (Spec §3.5).
        # R_FV02: each const_func reads `s.cfg_write_ports_<cls>` directly
        # as range() bound — s.<cfg_var> is accepted as compile-time
        # constant by R_FV02 (_is_constant_bound handles ast.Attribute
        # with attr in cfg_names). Function parameters are NOT accepted.
        # R_FV12: each helper is pure (no s.* writes, no ifc calls).
        # R17: same call expression used in @update_ff reset branch.
        # -------------------------------------------------------------------

        # cl_check: const_func
        def _make_pending_int():
            result = [None] * s.cfg_write_ports_int
            for i in range(s.cfg_write_ports_int):
                result[i] = PhysRegFileWritePort()
            return result

        # cl_check: const_func
        def _make_pending_float():
            result = [None] * s.cfg_write_ports_float
            for i in range(s.cfg_write_ports_float):
                result[i] = PhysRegFileWritePort()
            return result

        # cl_check: const_func
        def _make_pending_vec():
            result = [None] * s.cfg_write_ports_vec
            for i in range(s.cfg_write_ports_vec):
                result[i] = PhysRegFileWritePort()
            return result

        # cl_check: const_func
        def _make_pending_vecelem():
            result = [None] * s.cfg_write_ports_vecelem
            for i in range(s.cfg_write_ports_vecelem):
                result[i] = PhysRegFileWritePort()
            return result

        # cl_check: const_func
        def _make_pending_vecpred():
            result = [None] * s.cfg_write_ports_vecpred
            for i in range(s.cfg_write_ports_vecpred):
                result[i] = PhysRegFileWritePort()
            return result

        # cl_check: const_func
        def _make_pending_mat():
            result = [None] * s.cfg_write_ports_mat
            for i in range(s.cfg_write_ports_mat):
                result[i] = PhysRegFileWritePort()
            return result

        # cl_check: const_func
        def _make_pending_writes():
            # Run-able R-2 (B.1b): the indexed container over the
            # per-class pending buffers (rows ARE the per-class
            # lists). Pure: reads the just-built fields, no writes.
            return [
                s.pending_int,
                s.pending_float,
                s.pending_vec,
                s.pending_vecelem,
                s.pending_vecpred,
                s.pending_mat,
                s.pending_cc,
            ]

        # cl_check: const_func
        def _make_pending_cc():
            result = [None] * s.cfg_write_ports_cc
            for i in range(s.cfg_write_ports_cc):
                result[i] = PhysRegFileWritePort()
            return result

        s.state_int = _make_state(s.cfg_num_int)
        s.state_float = _make_state(s.cfg_num_float)
        s.state_vec = _make_state(s.cfg_num_vec)
        s.state_vecelem = _make_state(s.cfg_num_vecelem)
        s.state_vecpred = _make_state(s.cfg_num_vecpred)
        s.state_mat = _make_state(s.cfg_num_mat)
        s.state_cc = _make_state(s.cfg_num_cc)

        # -------------------------------------------------------------------
        # Layer 1: pending_* buffers per class per port (Spec §3.5)
        # Each entry is a PhysRegFileWritePort dataclass record.
        # Layer 1 (CalleeIfcCL) writes; Layer 5 (@update_ff) commits & clears.
        # Sized to WritePorts[cls] (ADR 0010); empty list when 0 ports.
        # -------------------------------------------------------------------
        s.pending_int = _make_pending_int()
        s.pending_float = _make_pending_float()
        s.pending_vec = _make_pending_vec()
        s.pending_vecelem = _make_pending_vecelem()
        s.pending_vecpred = _make_pending_vecpred()
        s.pending_mat = _make_pending_mat()
        s.pending_cc = _make_pending_cc()
        # Run-able R-2 (B.1b): the write-port factory indexes the
        # per-class pending buffers through this container instead
        # of a dynamic-name getattr. The rows ARE the per-class
        # lists above; the container is rebuilt wherever they are
        # (construct here, the reset branch of up_commit below),
        # so it never goes stale.
        s.pending_writes = _make_pending_writes()

        # -------------------------------------------------------------------
        # Layer 1: read_reg combinational CalleeIfcCL (Spec §2.1, §4.1)
        # Returns state_*[idx] in the same cycle. Permanently ready (§2.1).
        # Defensive 0-return for omitted/invalid classes (Spec §2.1, §9.5).
        # -------------------------------------------------------------------
        def read_reg_method(phys_reg):
            cls = phys_reg.reg_class
            idx = phys_reg.index
            if cls == s.cfg_cls_const_int and s.cfg_has_int:
                return s.state_int[idx]
            if cls == s.cfg_cls_const_float and s.cfg_has_float:
                return s.state_float[idx]
            if cls == s.cfg_cls_const_vec and s.cfg_has_vec:
                return s.state_vec[idx]
            if cls == s.cfg_cls_const_vecelem and s.cfg_has_vecelem:
                return s.state_vecelem[idx]
            if cls == s.cfg_cls_const_vecpred and s.cfg_has_vecpred:
                return s.state_vecpred[idx]
            if cls == s.cfg_cls_const_mat and s.cfg_has_mat:
                return s.state_mat[idx]
            if cls == s.cfg_cls_const_cc and s.cfg_has_cc:
                return s.state_cc[idx]
            # Class not instantiated (e.g., CC when NumPhysCCRegs=0) or
            # MiscReg (lives in CSR file — Spec §2.3).
            return 0

        def read_reg_rdy():
            # Permanently asserted per Spec §2.1 (default config).
            # IQ structurally prevents port overflow (§5.4).
            return True

        s.read_reg = CalleeIfcCL(method=read_reg_method, rdy=read_reg_rdy)
        # G4: per-cluster read_reg aliases for IEWCL wiring (5→1 fan-out)
        # SM static-members: plain assignment (was setattr);
        # names unchanged, each a fresh CalleeIfcCL as before.
        s.read_reg_int = CalleeIfcCL(
            method=read_reg_method, rdy=read_reg_rdy)
        s.read_reg_float = CalleeIfcCL(
            method=read_reg_method, rdy=read_reg_rdy)
        s.read_reg_branch = CalleeIfcCL(
            method=read_reg_method, rdy=read_reg_rdy)
        s.read_reg_vector = CalleeIfcCL(
            method=read_reg_method, rdy=read_reg_rdy)
        s.read_reg_mem = CalleeIfcCL(
            method=read_reg_method, rdy=read_reg_rdy)

        # -------------------------------------------------------------------
        # Layer 1: writeReg_<cls>_<w> per-class per-port CalleeIfcCL
        # (Spec §2.2, §4.2). Fixed port mapping (writeback slot w ↔
        # pending slot w); no runtime slot parameter.
        # -------------------------------------------------------------------
        # ADR 0025: WriteBack passes dest_phys_reg[d] as a flat_index (int),
        # not a PhysRegId. Normalize here to a PhysRegId so downstream
        # up_commit can uniformly access .index (per-class index).
        def _make_write_method(cls_name, port_idx):
            _base = _CLS_TO_BASE[cls_name]
            _reg_class = _CLS_TO_REG_CLASS[cls_name]
            _pending_row = _CLS_TO_PENDING_ROW[cls_name]

            def method(phys_reg, value, byte_enable=None):
                if byte_enable is None:
                    # Default ALL_ONES (Spec §2.2)
                    byte_enable = (1 << (P.MaxDataWidth // 8)) - 1
                # ADR 0025: phys_reg is a flat_index (int) — producer
                # normalization (2026-12-03) removed the legacy PhysRegId
                # arm; class/index derive from the port itself.
                flat = phys_reg
                phys_reg = PhysRegId(
                    reg_class=_reg_class,
                    index=flat - _base,
                    flat_index=flat,
                )
                buf = s.pending_writes[_pending_row][port_idx]
                # Buffer into pending_* (Layer 1 writes pending only — R19)
                buf.valid = True
                buf.phys_reg = phys_reg
                buf.value = value
                buf.byte_enable = byte_enable

            return method

        def _write_rdy_true():
            # Always ready — caller (Writeback) structurally prevents
            # port oversubscription (Spec §2.2, §5.4).
            return True

        # Write ports are named interface arrays, one per register
        # class: s.writeReg_<cls>[w] is the port the pre-array form
        # installed as writeReg_<cls>_<w>. Each class's array exists
        # only when the class is configured (the cfg_has_<cls> guard).
        if s.cfg_has_int:
            s.writeReg_int = [
                CalleeIfcCL(
                    method=_make_write_method("int", w),
                    rdy=_write_rdy_true,
                )
                for w in range(cfg.write_ports_int)
            ]
        if s.cfg_has_float:
            s.writeReg_float = [
                CalleeIfcCL(
                    method=_make_write_method("float", w),
                    rdy=_write_rdy_true,
                )
                for w in range(cfg.write_ports_float)
            ]
        if s.cfg_has_vec:
            s.writeReg_vec = [
                CalleeIfcCL(
                    method=_make_write_method("vec", w),
                    rdy=_write_rdy_true,
                )
                for w in range(cfg.write_ports_vec)
            ]
        if s.cfg_has_vecelem:
            s.writeReg_vecelem = [
                CalleeIfcCL(
                    method=_make_write_method("vecelem", w),
                    rdy=_write_rdy_true,
                )
                for w in range(cfg.write_ports_vecelem)
            ]
        if s.cfg_has_vecpred:
            s.writeReg_vecpred = [
                CalleeIfcCL(
                    method=_make_write_method("vecpred", w),
                    rdy=_write_rdy_true,
                )
                for w in range(cfg.write_ports_vecpred)
            ]
        if s.cfg_has_mat:
            s.writeReg_mat = [
                CalleeIfcCL(
                    method=_make_write_method("mat", w),
                    rdy=_write_rdy_true,
                )
                for w in range(cfg.write_ports_mat)
            ]
        if s.cfg_has_cc:
            s.writeReg_cc = [
                CalleeIfcCL(
                    method=_make_write_method("cc", w),
                    rdy=_write_rdy_true,
                )
                for w in range(cfg.write_ports_cc)
            ]

        # -------------------------------------------------------------------
        # Layer 5: @update_ff up_commit (Spec §4.3, §4.4)
        # - Reset: clear all pending_*.valid (state_* undefined)
        # - Normal: assert N-2 invariant (no duplicate (cls, idx) same
        #   cycle), commit pending_* → state_*, clear pending_*.valid
        # - No interface calls inside @update_ff (PyMTL3 rule R16)
        # - All loops use `for i in range(N)` with compile-time N (R23)
        # - No getattr() inside @update_ff (R_FV08) — explicit per-class
        # -------------------------------------------------------------------
        @update_ff
        def up_commit():
            if s.reset:
                # Spec §4.4: clear pending valid bits; state_* undefined.
                # R17: reset values must match construct init — use the
                # same const_func calls (_make_state / _make_pending_<cls>).
                s.state_int = _make_state(s.cfg_num_int)
                s.state_float = _make_state(s.cfg_num_float)
                s.state_vec = _make_state(s.cfg_num_vec)
                s.state_vecelem = _make_state(s.cfg_num_vecelem)
                s.state_vecpred = _make_state(s.cfg_num_vecpred)
                s.state_mat = _make_state(s.cfg_num_mat)
                s.state_cc = _make_state(s.cfg_num_cc)
                s.pending_int = _make_pending_int()
                s.pending_float = _make_pending_float()
                s.pending_vec = _make_pending_vec()
                s.pending_vecelem = _make_pending_vecelem()
                s.pending_vecpred = _make_pending_vecpred()
                s.pending_mat = _make_pending_mat()
                s.pending_cc = _make_pending_cc()
                s.pending_writes = _make_pending_writes()
            else:
                # Spec §4.3 N-2 invariant assertion: no two valid entries
                # share the same (cls, index) in a single cycle.
                # Catches WriteBack-stage invariant violations (§2.2).
                if s.cfg_has_int:
                    seen_int = set()
                    for i in range(s.cfg_write_ports_int):
                        if s.pending_int[i].valid:
                            assert s.pending_int[i].phys_reg.index not in seen_int, (
                                f"PhysRegFile: duplicate write to "
                                f"int[{s.pending_int[i].phys_reg.index}] "
                                f"in same cycle (Spec §2.2, §4.3 N-2)"
                            )
                            seen_int.add(s.pending_int[i].phys_reg.index)
                if s.cfg_has_float:
                    seen_float = set()
                    for i in range(s.cfg_write_ports_float):
                        if s.pending_float[i].valid:
                            assert (
                                s.pending_float[i].phys_reg.index
                                not in seen_float
                            ), (
                                f"PhysRegFile: duplicate write to "
                                f"float[{s.pending_float[i].phys_reg.index}] "
                                f"in same cycle (Spec §2.2, §4.3 N-2)"
                            )
                            seen_float.add(s.pending_float[i].phys_reg.index)
                if s.cfg_has_vec:
                    seen_vec = set()
                    for i in range(s.cfg_write_ports_vec):
                        if s.pending_vec[i].valid:
                            assert (
                                s.pending_vec[i].phys_reg.index not in seen_vec
                            ), (
                                f"PhysRegFile: duplicate write to "
                                f"vec[{s.pending_vec[i].phys_reg.index}] "
                                f"in same cycle (Spec §2.2, §4.3 N-2)"
                            )
                            seen_vec.add(s.pending_vec[i].phys_reg.index)
                if s.cfg_has_vecelem:
                    seen_vecelem = set()
                    for i in range(s.cfg_write_ports_vecelem):
                        if s.pending_vecelem[i].valid:
                            assert (
                                s.pending_vecelem[i].phys_reg.index
                                not in seen_vecelem
                            ), (
                                f"PhysRegFile: duplicate write to "
                                f"vecelem[{s.pending_vecelem[i].phys_reg.index}] "
                                f"in same cycle (Spec §2.2, §4.3 N-2)"
                            )
                            seen_vecelem.add(
                                s.pending_vecelem[i].phys_reg.index
                            )
                if s.cfg_has_vecpred:
                    seen_vecpred = set()
                    for i in range(s.cfg_write_ports_vecpred):
                        if s.pending_vecpred[i].valid:
                            assert (
                                s.pending_vecpred[i].phys_reg.index
                                not in seen_vecpred
                            ), (
                                f"PhysRegFile: duplicate write to "
                                f"vecpred[{s.pending_vecpred[i].phys_reg.index}] "
                                f"in same cycle (Spec §2.2, §4.3 N-2)"
                            )
                            seen_vecpred.add(
                                s.pending_vecpred[i].phys_reg.index
                            )
                if s.cfg_has_mat:
                    seen_mat = set()
                    for i in range(s.cfg_write_ports_mat):
                        if s.pending_mat[i].valid:
                            assert (
                                s.pending_mat[i].phys_reg.index not in seen_mat
                            ), (
                                f"PhysRegFile: duplicate write to "
                                f"mat[{s.pending_mat[i].phys_reg.index}] "
                                f"in same cycle (Spec §2.2, §4.3 N-2)"
                            )
                            seen_mat.add(s.pending_mat[i].phys_reg.index)
                if s.cfg_has_cc:
                    seen_cc = set()
                    for i in range(s.cfg_write_ports_cc):
                        if s.pending_cc[i].valid:
                            assert (
                                s.pending_cc[i].phys_reg.index not in seen_cc
                            ), (
                                f"PhysRegFile: duplicate write to "
                                f"cc[{s.pending_cc[i].phys_reg.index}] "
                                f"in same cycle (Spec §2.2, §4.3 N-2)"
                            )
                            seen_cc.add(s.pending_cc[i].phys_reg.index)

                # Commit pending_* → state_* (Spec §4.3)
                # CL scalar simplicity: full-width write for scalar classes
                # (Int/Float/VecElem/CC). Wide classes (Vec/VecPred/Mat)
                # also use full-width write in this CL model — partial
                # byte_enable merge is a HW-only concern (Spec §2.2, §4.3).
                if s.cfg_has_int:
                    for i in range(s.cfg_write_ports_int):
                        if s.pending_int[i].valid:
                            s.state_int[
                                s.pending_int[i].phys_reg.index
                            ] = s.pending_int[i].value
                            # Clear after commit (Layer 5 clears —
                            # pending_* consumed by Layer 5 here).
                            s.pending_int[i].valid = False
                if s.cfg_has_float:
                    for i in range(s.cfg_write_ports_float):
                        if s.pending_float[i].valid:
                            s.state_float[
                                s.pending_float[i].phys_reg.index
                            ] = s.pending_float[i].value
                            s.pending_float[i].valid = False
                if s.cfg_has_vec:
                    for i in range(s.cfg_write_ports_vec):
                        if s.pending_vec[i].valid:
                            s.state_vec[
                                s.pending_vec[i].phys_reg.index
                            ] = s.pending_vec[i].value
                            s.pending_vec[i].valid = False
                if s.cfg_has_vecelem:
                    for i in range(s.cfg_write_ports_vecelem):
                        if s.pending_vecelem[i].valid:
                            s.state_vecelem[
                                s.pending_vecelem[i].phys_reg.index
                            ] = s.pending_vecelem[i].value
                            s.pending_vecelem[i].valid = False
                if s.cfg_has_vecpred:
                    for i in range(s.cfg_write_ports_vecpred):
                        if s.pending_vecpred[i].valid:
                            s.state_vecpred[
                                s.pending_vecpred[i].phys_reg.index
                            ] = s.pending_vecpred[i].value
                            s.pending_vecpred[i].valid = False
                if s.cfg_has_mat:
                    for i in range(s.cfg_write_ports_mat):
                        if s.pending_mat[i].valid:
                            s.state_mat[
                                s.pending_mat[i].phys_reg.index
                            ] = s.pending_mat[i].value
                            s.pending_mat[i].valid = False
                if s.cfg_has_cc:
                    for i in range(s.cfg_write_ports_cc):
                        if s.pending_cc[i].valid:
                            s.state_cc[
                                s.pending_cc[i].phys_reg.index
                            ] = s.pending_cc[i].value
                            s.pending_cc[i].valid = False

        s.up_commit = up_commit

    # ------------------------------------------------------------------
    # line_trace (debug aid — not part of spec)
    # ------------------------------------------------------------------
    def line_trace(s):
        return "PhysRegFileCL"
