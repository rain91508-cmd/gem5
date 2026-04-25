# DO NOT EDIT
# This file was automatically generated from an ISA description:
#   riscv/isa/main.isa


from .bitfields import *
from .instructions import *


def decode(mach_inst):
      _QUADRANT = QUADRANT(mach_inst)

        if _QUADRANT == 0x0:
          _COPCODE = COPCODE(mach_inst)

            if _COPCODE == 0x0:
# CIAddi4spnOp::c_addi4spn((['\n            imm = CIMM8<1:1> << 2 |\n                  CIMM8<0:0> << 3 |\n                  CIMM8<7:6> << 4 |\n                  CIMM8<5:2> << 6;\n        ', '\n            if (imm == 0)\n                return std::make_shared_IllegalInstFault("immediate = 0",\n                                                           mach_inst);\n            Rp2 = rvSext(sp + imm);\n        ', 'uint64_t'], {}))
              return C_addi4spn(mach_inst)

            elif _COPCODE == 0x1:
              _ENABLE_ZCD = ENABLE_ZCD(mach_inst)

                if _ENABLE_ZCD == 0x1:
# CompressedLoad::c_fld(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Fp2_bits = Mem;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})
                  return C_fld(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _COPCODE == 0x2:
# CompressedLoad::c_lw(['\n                offset = CIMM2<1:1> << 2 |\n                         CIMM3 << 3 |\n                         CIMM2<0:0> << 6;\n            ', '\n                Rp2_sd = Mem_sw;\n            ', '\n                EA = rvSext(Rp1 + offset);\n            '],{})
              return C_lw(mach_inst)

            elif _COPCODE == 0x3:
              _RVTYPE = RVTYPE(mach_inst)

                if _RVTYPE == 0x0:
# CompressedLoad::c_flw(['\n                    offset = CIMM2<1:1> << 2 |\n                             CIMM3 << 3 |\n                             CIMM2<0:0> << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd = freg(f32(Mem_uw));\n                    Fp2_bits = fd.v;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})
                  return C_flw(mach_inst)

                elif _RVTYPE == 0x1:
# CompressedLoad::c_ld(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    Rp2_sd = Mem_sd;\n                ', '\n                    EA = Rp1 + offset;\n                '],{})
                  return C_ld(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _COPCODE == 0x4:
              _CFUNCT6LOW3 = CFUNCT6LOW3(mach_inst)

                if _CFUNCT6LOW3 == 0x0:
# CompressedLoad::c_lbu(['\n                    offset = (CIMM2<0:0> << 1) | CIMM2<1:1>;\n                ', '\n                    Rp2 = Mem_ub;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})
                  return C_lbu(mach_inst)

                elif _CFUNCT6LOW3 == 0x1:
                  _CFUNCT1BIT6 = CFUNCT1BIT6(mach_inst)

                    if _CFUNCT1BIT6 == 0x0:
# CompressedLoad::c_lhu(['\n                        offset = CIMM2<0:0> << 1;\n                    ', '\n                        Rp2 = Mem_uh;\n                    ', '\n                        EA = rvSext(Rp1 + offset);\n                    '],{})
                      return C_lhu(mach_inst)

                    elif _CFUNCT1BIT6 == 0x1:
# CompressedLoad::c_lh(['\n                        offset = CIMM2<0:0> << 1;\n                    ', '\n                        Rp2_sd = Mem_sh;\n                    ', '\n                        EA = rvSext(Rp1 + offset);\n                    '],{})
                      return C_lh(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _CFUNCT6LOW3 == 0x2:
# CompressedStore::c_sb(['\n                    offset = (CIMM2<0:0> << 1) | CIMM2<1:1>;\n                ', '\n                    Mem_ub = Rp2_ub;\n                '],{'ea_code': '\n                    EA = rvSext(Rp1 + offset);\n                '})
                  return C_sb(mach_inst)

                elif _CFUNCT6LOW3 == 0x3:
# CompressedStore::c_sh(['\n                    offset = (CIMM2<0:0> << 1);\n                ', '\n                    Mem_uh = Rp2_uh;\n                '],{'ea_code': '\n                    EA = rvSext(Rp1 + offset);\n                '})
                  return C_sh(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _COPCODE == 0x5:
              _ENABLE_ZCD = ENABLE_ZCD(mach_inst)

                if _ENABLE_ZCD == 0x1:
# CompressedStore::c_fsd(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Mem = Fp2_bits;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})
                  return C_fsd(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _COPCODE == 0x6:
# CompressedStore::c_sw(['\n                offset = CIMM2<1:1> << 2 |\n                         CIMM3 << 3 |\n                         CIMM2<0:0> << 6;\n            ', '\n                Mem_uw = Rp2_uw;\n            '],{'ea_code': '\n                EA = rvSext(Rp1 + offset);\n            '})
              return C_sw(mach_inst)

            elif _COPCODE == 0x7:
              _RVTYPE = RVTYPE(mach_inst)

                if _RVTYPE == 0x0:
# CompressedStore::c_fsw(['\n                    offset = CIMM2<1:1> << 2 |\n                             CIMM3 << 3 |\n                             CIMM2<0:0> << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uw = unboxF32(boxF32(Fp2_bits));\n                ', '\n                    EA = rvSext(Rp1_uw + offset);\n                '],{})
                  return C_fsw(mach_inst)

                elif _RVTYPE == 0x1:
# CompressedStore::c_sd(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    Mem_ud = Rp2_ud;\n                ', '\n                    EA = Rp1 + offset;\n                '],{})
                  return C_sd(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

        else:

# Unknown::unknown(([], {}))
        return Unknown(mach_inst)

        elif _QUADRANT == 0x1:
          _COPCODE = COPCODE(mach_inst)

            if _COPCODE == 0x0:
# CIOp::c_addi((['\n            imm = sext_6(CIMM5 | (CIMM1 << 5));\n        ', '\n            if ((RC1 == 0) != (imm == 0)) {\n                if (RC1 == 0) {\n                    // imm != 0 is HINT\n                } else {\n                    // imm == 0 is HINT\n                }\n            }\n            Rc1_sd = rvSext(Rc1_sd + imm);\n        '], {}))
              return C_addi(mach_inst)

            elif _COPCODE == 0x1:
              _RVTYPE = RVTYPE(mach_inst)

                if _RVTYPE == 0x0:
# CJOp::c_jal((['\n                ra = rvSext(NPC);\n                NPC = rvSext(PC + imm);\n            ', 'IsDirectControl', 'IsUncondControl', 'IsCall'], {}))
                  return C_jal(mach_inst)

                elif _RVTYPE == 0x1:
# CIOp::c_addiw((['\n                imm = sext_6(CIMM5 | (CIMM1 << 5));\n            ', '\n                if (RC1 == 0) {\n                    return std::make_shared_IllegalInstFault(\n                            "source reg x0", mach_inst);\n                }\n                Rc1_sw = (int32_t)(Rc1_sw + imm);\n            '], {}))
                  return C_addiw(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _COPCODE == 0x2:
# CIOp::c_li((['\n            imm = sext_6(CIMM5 | (CIMM1 << 5));\n        ', '\n            // RC1 == 0 is HINT\n            Rc1_sd = imm;\n        '], {}))
              return C_li(mach_inst)

            elif _COPCODE == 0x3:
              _RC1 = RC1(mach_inst)

                if _RC1 == 0x2:
# CIOp::c_addi16sp((['\n                imm = sext_10((CIMM5<4:4> << 4) |\n                               (CIMM5<0:0> << 5) |\n                               (CIMM5<3:3> << 6) |\n                               (CIMM5<2:1> << 7) |\n                               (CIMM1 << 9));\n            ', '\n                if (imm == 0) {\n                    return std::make_shared_IllegalInstFault(\n                            "immediate = 0", mach_inst);\n                }\n                sp_sd = rvSext(sp_sd + imm);\n            '], {}))
                  return C_addi16sp(mach_inst)

            else:

                return C_lui(mach_inst)

            elif _COPCODE == 0x4:
              _CFUNCT2HIGH = CFUNCT2HIGH(mach_inst)

                if _CFUNCT2HIGH == 0x0:
# CIOp::c_srli(['\n                    imm = CIMM5 | (CIMM1 << 5);\n                ', '\n                    if (rvSelect((bool)CIMM1, false)) {\n                        return std::make_shared_IllegalInstFault(\n                                "shmat[5] != 0", mach_inst);\n                    }\n                    if (imm == 0) {\n                        // C.SRLI64, HINT for RV32/RV64\n                    }\n                    // The MSB can never be 1, hence no need to sign ext.\n                    Rp1 = rvZext(Rp1) >> imm;\n                ', 'uint64_t'],{})
                  return C_srli(mach_inst)

                elif _CFUNCT2HIGH == 0x1:
# CIOp::c_srai(['\n                    imm = CIMM5 | (CIMM1 << 5);\n                ', '\n                    if (rvSelect((bool)CIMM1, false)) {\n                        return std::make_shared_IllegalInstFault(\n                                "shmat[5] != 0", mach_inst);\n                    }\n                    if (imm == 0) {\n                        // C.SRAI64, HINT for RV32/RV64\n                    }\n                    Rp1_sd = rvSext(Rp1_sd) >> imm;\n                ', 'uint64_t'],{})
                  return C_srai(mach_inst)

                elif _CFUNCT2HIGH == 0x2:
# CIOp::c_andi(['\n                    imm = CIMM5;\n                    if (CIMM1 > 0)\n                        imm |= ~((uint64_t)0x1F);\n                ', '\n                    Rp1 = rvSext(Rp1 & imm);\n                ', 'uint64_t'],{})
                  return C_andi(mach_inst)

                elif _CFUNCT2HIGH == 0x3:
                  _CFUNCT1 = CFUNCT1(mach_inst)

                    if _CFUNCT1 == 0x0:
                      _CFUNCT2LOW = CFUNCT2LOW(mach_inst)

                        if _CFUNCT2LOW == 0x0:
# CompressedROp::c_sub(['\n                            Rp1 = rvSext(Rp1 - Rp2);\n                        '],{})
                          return C_sub(mach_inst)

                        elif _CFUNCT2LOW == 0x1:
# CompressedROp::c_xor(['\n                            Rp1 = rvSext(Rp1 ^ Rp2);\n                        '],{})
                          return C_xor(mach_inst)

                        elif _CFUNCT2LOW == 0x2:
# CompressedROp::c_or(['\n                            Rp1 = rvSext(Rp1 | Rp2);\n                        '],{})
                          return C_or(mach_inst)

                        elif _CFUNCT2LOW == 0x3:
# CompressedROp::c_and(['\n                            Rp1 = rvSext(Rp1 & Rp2);\n                        '],{})
                          return C_and(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _CFUNCT1 == 0x1:
                      _CFUNCT2LOW = CFUNCT2LOW(mach_inst)

                        if _CFUNCT2LOW == 0x0:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
# CompressedROp::c_subw(['\n                                Rp1_sd = (int32_t)Rp1_sd - Rp2_sw;\n                            '],{})
                              return C_subw(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _CFUNCT2LOW == 0x1:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
# CompressedROp::c_addw(['\n                                Rp1_sd = (int32_t)Rp1_sd + Rp2_sw;\n                            '],{})
                              return C_addw(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _CFUNCT2LOW == 0x2:
# CompressedROp::c_mul(['\n                            Rp1_sd = rvSext(Rp1_sd * Rp2_sd);\n                        ', 'IntMultOp'],{})
                          return C_mul(mach_inst)

                        elif _CFUNCT2LOW == 0x3:
                          _RP2 = RP2(mach_inst)

                            if _RP2 == 0x0:
# CompressedROp::c_zext_b(['\n                                Rp1 = Rp1 & 0xFFULL;\n                            '],{})
                              return C_zext_b(mach_inst)

                            elif _RP2 == 0x1:
# CompressedROp::c_sext_b(['\n                                Rp1 = sext_8(Rp1 & 0xFFULL);\n                            '],{})
                              return C_sext_b(mach_inst)

                            elif _RP2 == 0x2:
# CompressedROp::c_zext_h(['\n                                Rp1 = Rp1 & 0xFFFFULL;\n                            '],{})
                              return C_zext_h(mach_inst)

                            elif _RP2 == 0x3:
# CompressedROp::c_sext_h(['\n                                Rp1 = sext_16(Rp1 & 0xFFFFULL);\n                            '],{})
                              return C_sext_h(mach_inst)

                            elif _RP2 == 0x4:
                              _RVTYPE = RVTYPE(mach_inst)

                                if _RVTYPE == 0x1:
# CompressedROp::c_zext_w(['\n                                    Rp1 = bits(Rp1, 31, 0);\n                                '],{})
                                  return C_zext_w(mach_inst)

                            else:

# Unknown::unknown(([], {}))
                            return Unknown(mach_inst)

                            elif _RP2 == 0x5:
# CompressedROp::c_not(['\n                                Rp1 = ~Rp1;\n                            '],{})
                              return C_not(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _COPCODE == 0x5:
# CJOp::c_j((['\n            NPC = rvSext(PC + imm);\n        ', 'IsDirectControl', 'IsUncondControl'], {}))
              return C_j(mach_inst)

            elif _COPCODE == 0x6:
# CBOp::c_beqz(['\n                if (rvSext(Rp1) == 0)\n                    NPC = rvSext(PC + imm);\n                else\n                    NPC = NPC;\n            ', 'IsDirectControl', 'IsCondControl'],{})
              return C_beqz(mach_inst)

            elif _COPCODE == 0x7:
# CBOp::c_bnez(['\n                if (rvSext(Rp1) != 0)\n                    NPC = rvSext(PC + imm);\n                else\n                    NPC = NPC;\n            ', 'IsDirectControl', 'IsCondControl'],{})
              return C_bnez(mach_inst)

        else:

# Unknown::unknown(([], {}))
        return Unknown(mach_inst)

        elif _QUADRANT == 0x2:
          _COPCODE = COPCODE(mach_inst)

            if _COPCODE == 0x0:
# CIOp::c_slli((['\n            imm = CIMM5 | (CIMM1 << 5);\n        ', '\n            if (rvSelect((bool)CIMM1, false)) {\n                return std::make_shared_IllegalInstFault(\n                        "shmat[5] != 0", mach_inst);\n            }\n            if (imm == 0) {\n                // C.SLLI64, HINT for RV32/RV64\n            }\n            // RC1 == 0 is HINT\n            Rc1 = rvSext(Rc1 << imm);\n        ', 'uint64_t'], {}))
              return C_slli(mach_inst)

            elif _COPCODE == 0x1:
              _ENABLE_ZCD = ENABLE_ZCD(mach_inst)

                if _ENABLE_ZCD == 0x1:
# CompressedLoad::c_fldsp(['\n                    offset = CIMM5<4:3> << 3 |\n                             CIMM1 << 5 |\n                             CIMM5<2:0> << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Fc1_bits = Mem;\n                ', '\n                    EA = rvSext(sp + offset);\n                '],{})
                  return C_fldsp(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _COPCODE == 0x2:
# CompressedLoad::c_lwsp(['\n                offset = CIMM5<4:2> << 2 |\n                         CIMM1 << 5 |\n                         CIMM5<1:0> << 6;\n            ', '\n                if (RC1 == 0) {\n                    return std::make_shared_IllegalInstFault(\n                            "source reg x0", mach_inst);\n                }\n                Rc1_sw = Mem_sw;\n            ', '\n                EA = rvSext(sp + offset);\n            '],{})
              return C_lwsp(mach_inst)

            elif _COPCODE == 0x3:
              _RVTYPE = RVTYPE(mach_inst)

                if _RVTYPE == 0x0:
# CompressedLoad::c_flwsp(['\n                    offset = CIMM5<4:2> << 2 |\n                             CIMM1 << 5 |\n                             CIMM5<1:0> << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f32(Mem_uw));\n                    Fc1_bits = fd.v;\n                ', '\n                    EA = rvSext(sp_uw + offset);\n                '],{})
                  return C_flwsp(mach_inst)

                elif _RVTYPE == 0x1:
# CompressedLoad::c_ldsp(['\n                    offset = CIMM5<4:3> << 3 |\n                             CIMM1 << 5 |\n                             CIMM5<2:0> << 6;\n                ', '\n                    if (RC1 == 0) {\n                        return std::make_shared_IllegalInstFault(\n                                "source reg x0", mach_inst);\n                    }\n                    Rc1_sd = Mem_sd;\n                ', '\n                    EA = sp + offset;\n                '],{})
                  return C_ldsp(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _COPCODE == 0x4:
              _CFUNCT1 = CFUNCT1(mach_inst)

                if _CFUNCT1 == 0x0:
                  _RC2 = RC2(mach_inst)

                    if _RC2 == 0x0:
# CJump::c_jr((['\n                    if (RC1 == 0) {\n                        return std::make_shared_IllegalInstFault(\n                                "source reg x0", mach_inst);\n                    }\n                    NPC = rvSext(Rc1 & (~0x1));\n                ', 'IsIndirectControl', 'IsUncondControl'], {}))
                      return C_jr(mach_inst)

                else:

# CROp::c_mv((['\n                    // RC1 == 0 is HINT\n                    Rc1 = rvSext(Rc2);\n                '], {}))
                    return C_mv(mach_inst)

                elif _CFUNCT1 == 0x1:
                  _RC2 = RC2(mach_inst)

                    if _RC2 == 0x0:
                      _RC1 = RC1(mach_inst)

                        if _RC1 == 0x0:
# SystemOp::c_ebreak((['\n                        MISA misa = xc->readMiscReg(MISCREG_ISA);\n                        bool virtualized = misa.rvh ?\n                            virtualizationEnabled(xc) : false;\n                        // NB: Semihosting spec requires uncompressed ebreak,\n                        // so this instruction does not check for semihosting.\n                        return std::make_shared_BreakpointFault(\n                            xc->pcState(), virtualized);\n                    ', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'], {}))
                          return C_ebreak(mach_inst)

                    else:

# CJump::c_jalr((['\n                        ra = rvSext(NPC);\n                        NPC = rvSext(Rc1 & (~0x1));\n                    ', 'IsIndirectControl', 'IsUncondControl', 'IsCall'], {}))
                        return C_jalr(mach_inst)

                else:

# CompressedROp::c_add((['\n                    // RC1 == 0 is HINT\n                    Rc1_sd = rvSext(Rc1_sd + Rc2_sd);\n                '], {}))
                    return C_add(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _COPCODE == 0x5:
              _ENABLE_ZCD = ENABLE_ZCD(mach_inst)

                if _ENABLE_ZCD == 0x0:
                  _CFUNCT6LOW3 = CFUNCT6LOW3(mach_inst)

                    if _CFUNCT6LOW3 == 0x0:
                      _JTINDEX5TO7 = JTINDEX5TO7(mach_inst)

                        if _JTINDEX5TO7 == 0x0:
# CmJalt::cm_jt((['\n                            NPC = rvSext((base + imm) & (~0x1));\n                        ', 'IsIndirectControl', 'IsUncondControl'], {}))
                          return Cm_jt(mach_inst)

                    else:

# CmJalt::cm_jalt((['\n                            ra = rvSext(NPC);\n                            NPC = rvSext((base + imm) & (~0x1));\n                        ', 'IsIndirectControl', 'IsUncondControl', 'IsCall'], {}))
                        return Cm_jalt(mach_inst)

                    elif _CFUNCT6LOW3 == 0x3:
                      _CFUNCT2LOW = CFUNCT2LOW(mach_inst)

                        if _CFUNCT2LOW == 0x1:
# CmMvsa01::cm_mvsa01(([], {}))
                          return Cm_mvsa01(mach_inst)

                        elif _CFUNCT2LOW == 0x3:
# CmMva01s::cm_mva01s(([], {}))
                          return Cm_mva01s(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _CFUNCT6LOW3 == 0x6:
                      _CFUNCT2MID = CFUNCT2MID(mach_inst)

                        if _CFUNCT2MID == 0x0:
# CmPush::cm_push(([], {}))
                          return Cm_push(mach_inst)

                        elif _CFUNCT2MID == 0x2:
# CmPop::cm_pop(([], {}))
                          return Cm_pop(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _CFUNCT6LOW3 == 0x7:
                      _CFUNCT2MID = CFUNCT2MID(mach_inst)

                        if _CFUNCT2MID == 0x0:
# CmPop::cm_popretz(([], {'is_ret': 'True', 'has_a0': 'True'}))
                          return Cm_popretz(mach_inst)

                        elif _CFUNCT2MID == 0x2:
# CmPop::cm_popret(([], {'is_ret': 'True'}))
                          return Cm_popret(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _ENABLE_ZCD == 0x1:
# CompressedStore::c_fsdsp(['\n                    offset = CIMM6<5:3> << 3 |\n                             CIMM6<2:0> << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Mem_ud = Fc2_bits;\n                ', '\n                    EA = rvSext(sp + offset);\n                '],{})
                  return C_fsdsp(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _COPCODE == 0x6:
# CompressedStore::c_swsp(['\n                offset = CIMM6<5:2> << 2 |\n                         CIMM6<1:0> << 6;\n            ', '\n                Mem_uw = Rc2_uw;\n            ', '\n                EA = rvSext(sp + offset);\n            '],{})
              return C_swsp(mach_inst)

            elif _COPCODE == 0x7:
              _RVTYPE = RVTYPE(mach_inst)

                if _RVTYPE == 0x0:
# CompressedStore::c_fswsp(['\n                    offset = CIMM6<5:2> << 2 |\n                             CIMM6<1:0> << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uw = unboxF32(boxF32(Fc2_bits));\n                ', '\n                    EA = rvSext(sp_uw + offset);\n                '],{})
                  return C_fswsp(mach_inst)

                elif _RVTYPE == 0x1:
# CompressedStore::c_sdsp(['\n                    offset = CIMM6<5:3> << 3 |\n                             CIMM6<2:0> << 6;\n                ', '\n                    Mem = Rc2;\n                ', '\n                    EA = sp + offset;\n                '],{})
                  return C_sdsp(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

        else:

# Unknown::unknown(([], {}))
        return Unknown(mach_inst)

        elif _QUADRANT == 0x3:
          _OPCODE5 = OPCODE5(mach_inst)

            if _OPCODE5 == 0x0:
              _FUNCT3 = FUNCT3(mach_inst)

                if _FUNCT3 == 0x0:
# Load::lb(['\n                    Rd_sd = Mem_sb;\n                '],{})
                  return Lb(mach_inst)

                elif _FUNCT3 == 0x1:
# Load::lh(['\n                    Rd_sd = Mem_sh;\n                '],{})
                  return Lh(mach_inst)

                elif _FUNCT3 == 0x2:
# Load::lw(['\n                    Rd_sd = Mem_sw;\n                '],{})
                  return Lw(mach_inst)

                elif _FUNCT3 == 0x3:
                  _RVTYPE = RVTYPE(mach_inst)

                    if _RVTYPE == 0x1:
# Load::ld(['\n                        Rd_sd = Mem_sd;\n                    '],{})
                      return Ld(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x4:
# Load::lbu(['\n                    Rd = Mem_ub;\n                '],{})
                  return Lbu(mach_inst)

                elif _FUNCT3 == 0x5:
# Load::lhu(['\n                    Rd = Mem_uh;\n                '],{})
                  return Lhu(mach_inst)

                elif _FUNCT3 == 0x6:
                  _RVTYPE = RVTYPE(mach_inst)

                    if _RVTYPE == 0x1:
# Load::lwu(['\n                        Rd = Mem_uw;\n                    '],{})
                      return Lwu(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x1:
              _FUNCT3 = FUNCT3(mach_inst)

                if _FUNCT3 == 0x1:
# Load::flh(['\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f16(Mem_uh));\n                    Fd_bits = fd.v;\n                '],{'inst_flags': 'FloatMemReadOp'})
                  return Flh(mach_inst)

                elif _FUNCT3 == 0x2:
# Load::flw(['\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f32(Mem_uw));\n                    Fd_bits = fd.v;\n                '],{'inst_flags': 'FloatMemReadOp'})
                  return Flw(mach_inst)

                elif _FUNCT3 == 0x3:
# Load::fld(['\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f64(Mem));\n                    Fd_bits = fd.v;\n                '],{'inst_flags': 'FloatMemReadOp'})
                  return Fld(mach_inst)

                elif _FUNCT3 == 0x0:
                  _MOP = MOP(mach_inst)

                    if _MOP == 0x0:
                      _LUMOP = LUMOP(mach_inst)

                        if _LUMOP == 0x0:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VleOp::vle8_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))


                            elif _NF == 0x1:
# VlSegOp::vlseg2e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x2:
# VlSegOp::vlseg3e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x3:
# VlSegOp::vlseg4e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x4:
# VlSegOp::vlseg5e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x5:
# VlSegOp::vlseg6e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x6:
# VlSegOp::vlseg7e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x7:
# VlSegOp::vlseg8e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _LUMOP == 0x8:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VlWholeOp::vl1re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                            elif _NF == 0x1:
# VlWholeOp::vl2re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                            elif _NF == 0x3:
# VlWholeOp::vl4re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                            elif _NF == 0x7:
# VlWholeOp::vl8re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _LUMOP == 0xb:
# VlmOp::vlm_v((['\n                        Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                    '], {'inst_flags': 'SimdUnitStrideMaskLoadOp'}))


                        elif _LUMOP == 0x10:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VleOp::vle8ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))


                            elif _NF == 0x1:
# VlSegOp::vlseg2e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x2:
# VlSegOp::vlseg3e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x3:
# VlSegOp::vlseg4e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x4:
# VlSegOp::vlseg5e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x5:
# VlSegOp::vlseg6e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x6:
# VlSegOp::vlseg7e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x7:
# VlSegOp::vlseg8e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x1:
# VlIndexOp::vluxei8_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


                    elif _MOP == 0x2:
                      _NF = NF(mach_inst)

                        if _NF == 0x0:
# VlStrideOp::vlse8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})


                        elif _NF == 0x1:
# VlStrideOp::vlsseg2e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x2:
# VlStrideOp::vlsseg3e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x3:
# VlStrideOp::vlsseg4e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x4:
# VlStrideOp::vlsseg5e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x5:
# VlStrideOp::vlsseg6e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x6:
# VlStrideOp::vlsseg7e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x7:
# VlStrideOp::vlsseg8e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x3:
# VlIndexOp::vloxei8_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x5:
                  _MOP = MOP(mach_inst)

                    if _MOP == 0x0:
                      _LUMOP = LUMOP(mach_inst)

                        if _LUMOP == 0x0:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VleOp::vle16_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))


                            elif _NF == 0x1:
# VlSegOp::vlseg2e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x2:
# VlSegOp::vlseg3e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x3:
# VlSegOp::vlseg4e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x4:
# VlSegOp::vlseg5e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x5:
# VlSegOp::vlseg6e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x6:
# VlSegOp::vlseg7e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x7:
# VlSegOp::vlseg8e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _LUMOP == 0x8:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VlWholeOp::vl1re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                            elif _NF == 0x1:
# VlWholeOp::vl2re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                            elif _NF == 0x3:
# VlWholeOp::vl4re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                            elif _NF == 0x7:
# VlWholeOp::vl8re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _LUMOP == 0x10:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VleOp::vle16ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))


                            elif _NF == 0x1:
# VlSegOp::vlseg2e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x2:
# VlSegOp::vlseg3e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x3:
# VlSegOp::vlseg4e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x4:
# VlSegOp::vlseg5e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x5:
# VlSegOp::vlseg6e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x6:
# VlSegOp::vlseg7e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x7:
# VlSegOp::vlseg8e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x1:
# VlIndexOp::vluxei16_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


                    elif _MOP == 0x2:
                      _NF = NF(mach_inst)

                        if _NF == 0x0:
# VlStrideOp::vlse16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})


                        elif _NF == 0x1:
# VlStrideOp::vlsseg2e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x2:
# VlStrideOp::vlsseg3e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x3:
# VlStrideOp::vlsseg4e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x4:
# VlStrideOp::vlsseg5e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x5:
# VlStrideOp::vlsseg6e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x6:
# VlStrideOp::vlsseg7e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x7:
# VlStrideOp::vlsseg8e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x3:
# VlIndexOp::vloxei16_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x6:
                  _MOP = MOP(mach_inst)

                    if _MOP == 0x0:
                      _LUMOP = LUMOP(mach_inst)

                        if _LUMOP == 0x0:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VleOp::vle32_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))


                            elif _NF == 0x1:
# VlSegOp::vlseg2e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x2:
# VlSegOp::vlseg3e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x3:
# VlSegOp::vlseg4e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x4:
# VlSegOp::vlseg5e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x5:
# VlSegOp::vlseg6e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x6:
# VlSegOp::vlseg7e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x7:
# VlSegOp::vlseg8e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _LUMOP == 0x8:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VlWholeOp::vl1re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                            elif _NF == 0x1:
# VlWholeOp::vl2re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                            elif _NF == 0x3:
# VlWholeOp::vl4re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                            elif _NF == 0x7:
# VlWholeOp::vl8re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _LUMOP == 0x10:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VleOp::vle32ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))


                            elif _NF == 0x1:
# VlSegOp::vlseg2e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x2:
# VlSegOp::vlseg3e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x3:
# VlSegOp::vlseg4e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x4:
# VlSegOp::vlseg5e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x5:
# VlSegOp::vlseg6e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x6:
# VlSegOp::vlseg7e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x7:
# VlSegOp::vlseg8e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x1:
# VlIndexOp::vluxei32_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


                    elif _MOP == 0x2:
                      _NF = NF(mach_inst)

                        if _NF == 0x0:
# VlStrideOp::vlse32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})


                        elif _NF == 0x1:
# VlStrideOp::vlsseg2e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x2:
# VlStrideOp::vlsseg3e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x3:
# VlStrideOp::vlsseg4e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x4:
# VlStrideOp::vlsseg5e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x5:
# VlStrideOp::vlsseg6e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x6:
# VlStrideOp::vlsseg7e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x7:
# VlStrideOp::vlsseg8e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x3:
# VlIndexOp::vloxei32_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x7:
                  _MOP = MOP(mach_inst)

                    if _MOP == 0x0:
                      _LUMOP = LUMOP(mach_inst)

                        if _LUMOP == 0x0:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VleOp::vle64_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))


                            elif _NF == 0x1:
# VlSegOp::vlseg2e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x2:
# VlSegOp::vlseg3e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x3:
# VlSegOp::vlseg4e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x4:
# VlSegOp::vlseg5e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x5:
# VlSegOp::vlseg6e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x6:
# VlSegOp::vlseg7e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                            elif _NF == 0x7:
# VlSegOp::vlseg8e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _LUMOP == 0x8:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VlWholeOp::vl1re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                            elif _NF == 0x1:
# VlWholeOp::vl2re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                            elif _NF == 0x3:
# VlWholeOp::vl4re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                            elif _NF == 0x7:
# VlWholeOp::vl8re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _LUMOP == 0x10:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VleOp::vle64ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))


                            elif _NF == 0x1:
# VlSegOp::vlseg2e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x2:
# VlSegOp::vlseg3e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x3:
# VlSegOp::vlseg4e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x4:
# VlSegOp::vlseg5e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x5:
# VlSegOp::vlseg6e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x6:
# VlSegOp::vlseg7e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                            elif _NF == 0x7:
# VlSegOp::vlseg8e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x1:
# VlIndexOp::vluxei64_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


                    elif _MOP == 0x2:
                      _NF = NF(mach_inst)

                        if _NF == 0x0:
# VlStrideOp::vlse64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})


                        elif _NF == 0x1:
# VlStrideOp::vlsseg2e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x2:
# VlStrideOp::vlsseg3e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x3:
# VlStrideOp::vlsseg4e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x4:
# VlStrideOp::vlsseg5e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x5:
# VlStrideOp::vlsseg6e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x6:
# VlStrideOp::vlsseg7e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                        elif _NF == 0x7:
# VlStrideOp::vlsseg8e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x3:
# VlIndexOp::vloxei64_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x3:
              _FUNCT3 = FUNCT3(mach_inst)

                if _FUNCT3 == 0x0:
# FenceOp::fence(['\n                ', 'uint64_t', 'IsReadBarrier', 'IsWriteBarrier', 'No_OpClass'],{})
                  return Fence(mach_inst)

                elif _FUNCT3 == 0x1:
# FenceOp::fence_i(['\n                ', 'uint64_t', 'IsNonSpeculative', 'IsSerializeAfter', 'IsSquashAfter', 'No_OpClass'],{})
                  return Fence_i(mach_inst)

                elif _FUNCT3 == 0x2:
                  _RD = RD(mach_inst)

                    if _RD == 0x0:
                      _FUNCT12 = FUNCT12(mach_inst)

                        if _FUNCT12 == 0x0:
# CBMOp::cbo_inval(['\n                            SENVCFG senvcfg = xc->readMiscReg(MISCREG_SENVCFG);\n                            auto pm = (PrivilegeMode)xc->readMiscReg(\n                                    MISCREG_PRV);\n\n                            if (pm == PRV_U) {\n                                if (senvcfg.cbie == 0) {\n                                    return std::make_shared_IllegalInstFault(\n                                            "Can\'t execute cbo.clean in current"\n                                            " privilege mode!", mach_inst);\n                                }\n                                else if (senvcfg.cbie == 1){ //flush\n                                    Mem = 0;\n                                }\n                                else if (senvcfg.cbie == 3) { // invalidate\n                                    Mem = 0;\n                                } else { //sebvcfg.cbie == 2, reserved\n                                    return std::make_shared_IllegalInstFault(\n                                            "Invalid value for senvcfg.cbie!",\n                                            mach_inst);\n                                }\n                            } else if (pm == PRV_M){ // all invalidate\n                                Mem = 0;\n                            } else if (pm == PRV_S) {\n                                // whether it\'s a flush or invalidate depends\n                                // on menvcfg (01 and 11 respectively)\n                                Mem = 0;\n                            }\n                        '],{'mem_flags': ['INVALIDATE', 'DST_POC']})
                          return Cbo_inval(mach_inst)

                        elif _FUNCT12 == 0x1:
# CBMOp::cbo_clean(['\n                            SENVCFG senvcfg = xc->readMiscReg(MISCREG_SENVCFG);\n                            auto pm = (PrivilegeMode)xc->readMiscReg(\n                                    MISCREG_PRV);\n\n                            if (pm == PRV_U && !senvcfg.cbcfe){\n                                return std::make_shared_IllegalInstFault(\n                                            "Can\'t execute cbo.clean in "\n                                            "current privilege mode!",\n                                            mach_inst);\n                            // the specification has more conditions/privilege\n                            // modes to check, but menvcfg and henvcfg are not\n                            // implemented\n                            } else {\n                                Mem = 0;\n                            }\n                        '],{'mem_flags': ['CLEAN', 'DST_POC']})
                          return Cbo_clean(mach_inst)

                        elif _FUNCT12 == 0x2:
# CBMOp::cbo_flush(['\n                            SENVCFG senvcfg = xc->readMiscReg(MISCREG_SENVCFG);\n                            auto pm = (PrivilegeMode)xc->readMiscReg(\n                                    MISCREG_PRV);\n\n                            if (pm == PRV_U && !senvcfg.cbcfe){\n                                return std::make_shared_IllegalInstFault(\n                                            "Can\'t execute cbo.flush in "\n                                            "current privilege mode!",\n                                            mach_inst);\n                            // the specification has more conditions/privilege\n                            // modes to check, but menvcfg and henvcfg are not\n                            // implemented\n                            } else {\n                                Mem = 0;\n                            }\n                        '],{'mem_flags': ['CLEAN', 'INVALIDATE', 'DST_POC']})
                          return Cbo_flush(mach_inst)

                        elif _FUNCT12 == 0x4:
# CBMOp::cbo_zero(['\n                            SENVCFG senvcfg = xc->readMiscReg(MISCREG_SENVCFG);\n                            auto pm = (PrivilegeMode)xc->readMiscReg(\n                                    MISCREG_PRV);\n\n                            if (pm == PRV_U && !senvcfg.cbze){\n                                return std::make_shared_IllegalInstFault(\n                                            "Can\'t execute cbo.zero in current"\n                                            " privilege mode!", mach_inst);\n                            // the specification has more conditions/privilege\n                            // modes to check, but menvcfg and henvcfg are not\n                            // implemented\n                            } else {\n                                Mem = 0;\n                            }\n                        '],{'mem_flags': ['CACHE_BLOCK_ZERO']})
                          return Cbo_zero(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x4:
              _FUNCT3 = FUNCT3(mach_inst)

                if _FUNCT3 == 0x1:
                  _FS3 = FS3(mach_inst)

                    if _FS3 == 0x0:
# IOp::slli(['\n                        if (rvSelect((bool)SHAMT6BIT5, false)) {\n                            return std::make_shared_IllegalInstFault(\n                                    "shmat[5] != 0", mach_inst);\n                        }\n                        Rd = rvSext(Rs1 << imm);\n                    '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})
                      return Slli(mach_inst)

                    elif _FS3 == 0x1:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x0:
# IOp::zip(['\n                            Rd_sw = _rvk_emu_zip_32(Rs1_sw);\n                        '],{'imm_code': ' imm = SHAMT5; '})
                          return Zip(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FS3 == 0x2:
                      _FS2 = FS2(mach_inst)

                        if _FS2 == 0x0:
# IOp::sha256sum0(['\n                            Rd_sw = _rvk_emu_sha256sum0(Rs1_sw);\n                        '],{})
                          return Sha256sum0(mach_inst)

                        elif _FS2 == 0x1:
# IOp::sha256sum1(['\n                            Rd_sw = _rvk_emu_sha256sum1(Rs1_sw);\n                        '],{})
                          return Sha256sum1(mach_inst)

                        elif _FS2 == 0x2:
# IOp::sha256sig0(['\n                            Rd_sw = _rvk_emu_sha256sig0(Rs1_sw);\n                        '],{})
                          return Sha256sig0(mach_inst)

                        elif _FS2 == 0x3:
# IOp::sha256sig1(['\n                            Rd_sw = _rvk_emu_sha256sig1(Rs1_sw);\n                        '],{})
                          return Sha256sig1(mach_inst)

                        elif _FS2 == 0x4:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
# IOp::sha512sum0(['\n                                Rd_sd = _rvk_emu_sha512sum0(Rs1_sd);\n                            '],{})
                              return Sha512sum0(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _FS2 == 0x5:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
# IOp::sha512sum1(['\n                                Rd_sd = _rvk_emu_sha512sum1(Rs1_sd);\n                            '],{})
                              return Sha512sum1(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _FS2 == 0x6:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
# IOp::sha512sig0(['\n                                Rd_sd = _rvk_emu_sha512sig0(Rs1_sd);\n                            '],{})
                              return Sha512sig0(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _FS2 == 0x7:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
# IOp::sha512sig1(['\n                                Rd_sd = _rvk_emu_sha512sig1(Rs1_sd);\n                            '],{})
                              return Sha512sig1(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _FS2 == 0x8:
# IOp::sm3p0(['\n                            Rd_sw = _rvk_emu_sm3p0(Rs1_sw);\n                        '],{})
                          return Sm3p0(mach_inst)

                        elif _FS2 == 0x9:
# IOp::sm3p1(['\n                            Rd_sw = _rvk_emu_sm3p1(Rs1_sw);\n                        '],{})
                          return Sm3p1(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FS3 == 0x5:
# IOp::bseti(['\n                        if (rvSelect((bool)SHAMT6BIT5, false)) {\n                            return std::make_shared_IllegalInstFault(\n                                    "shmat[5] != 0", mach_inst);\n                        }\n                        uint64_t index = imm & rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 | (UINT64_C(1) << index));\n                    '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})
                      return Bseti(mach_inst)

                    elif _FS3 == 0x6:
                      _BIT24 = BIT24(mach_inst)

                        if _BIT24 == 0x0:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
# IOp::aes64im(['\n                                Rd_sd = _rvk_emu_aes64im(Rs1_sd);\n                            '],{})
                              return Aes64im(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _BIT24 == 0x1:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
# IOp::aes64ks1i(['\n                                Rd_sd = _rvk_emu_aes64ks1i(Rs1_sd, imm);\n                            '],{'imm_type': 'int32_t', 'imm_code': ' imm = RNUM; '})
                              return Aes64ks1i(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FS3 == 0x9:
# IOp::bclri(['\n                        if (rvSelect((bool)SHAMT6BIT5, false)) {\n                            return std::make_shared_IllegalInstFault(\n                                    "shmat[5] != 0", mach_inst);\n                        }\n                        uint64_t index = imm & rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 & (~(UINT64_C(1) << index)));\n                    '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})
                      return Bclri(mach_inst)

                    elif _FS3 == 0xd:
# IOp::binvi(['\n                        if (rvSelect((bool)SHAMT6BIT5, false)) {\n                            return std::make_shared_IllegalInstFault(\n                                    "shmat[5] != 0", mach_inst);\n                        }\n                        uint64_t index = imm & rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 ^ (UINT64_C(1) << index));\n                    '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})
                      return Binvi(mach_inst)

                    elif _FS3 == 0xc:
                      _RS2 = RS2(mach_inst)

                        if _RS2 == 0x0:
# ROp::clz(['\n                            Rd = (mach_inst.rv_type == RV32)\n                                ? clz32(Rs1) : clz64(Rs1);\n                        '],{})
                          return Clz(mach_inst)

                        elif _RS2 == 0x1:
# ROp::ctz(['\n                            Rd = (mach_inst.rv_type == RV32)\n                                ? ctz32(Rs1) : ctz64(Rs1);\n                        '],{})
                          return Ctz(mach_inst)

                        elif _RS2 == 0x2:
# ROp::cpop(['\n                            Rd = (mach_inst.rv_type == RV32)\n                                ? popCount(Rs1<31:0>) : popCount(Rs1);\n                        '],{})
                          return Cpop(mach_inst)

                        elif _RS2 == 0x4:
# ROp::sext_b(['\n                            Rd = sext_8(Rs1_ub);\n                        '],{})
                          return Sext_b(mach_inst)

                        elif _RS2 == 0x5:
# ROp::sext_h(['\n                            Rd = sext_16(Rs1_uh);\n                        '],{})
                          return Sext_h(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x0:
# IOp::addi(['\n                    Rd_sd = rvSext(Rs1_sd + imm);\n                '],{})
                  return Addi(mach_inst)

                elif _FUNCT3 == 0x2:
# IOp::slti(['\n                    Rd = (rvSext(Rs1_sd) < imm) ? 1 : 0;\n                '],{})
                  return Slti(mach_inst)

                elif _FUNCT3 == 0x3:
# IOp::sltiu(['\n                    Rd = (rvZext(Rs1) < imm) ? 1 : 0;\n                ', 'uint64_t'],{'imm_code': ' imm = rvZext(sext_12(IMM12)); '})
                  return Sltiu(mach_inst)

                elif _FUNCT3 == 0x4:
# IOp::xori(['\n                    Rd = rvSext(Rs1 ^ imm);\n                ', 'uint64_t'],{})
                  return Xori(mach_inst)

                elif _FUNCT3 == 0x5:
                  _FS3 = FS3(mach_inst)

                    if _FS3 == 0x0:
# IOp::srli(['\n                        if (rvSelect((bool)SHAMT6BIT5, false)) {\n                            return std::make_shared_IllegalInstFault(\n                                    "shmat[5] != 0", mach_inst);\n                        }\n                        Rd = rvSext(rvZext(Rs1) >> imm);\n                    '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})
                      return Srli(mach_inst)

                    elif _FS3 == 0x1:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x0:
# IOp::unzip(['\n                            Rd_sw = _rvk_emu_unzip_32(Rs1_sw);\n                        '],{'imm_code': ' imm = SHAMT5; '})
                          return Unzip(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FS3 == 0x5:
# IOp::orc_b(['\n                        uint64_t result = 0;\n                        result |= (Rs1<7:0> ? UINT64_C(0xff) : 0x0);\n                        result |= (Rs1<15:8> ? UINT64_C(0xff) : 0x0) << 8;\n                        result |= (Rs1<23:16> ? UINT64_C(0xff) : 0x0) << 16;\n                        result |= (Rs1<31:24> ? UINT64_C(0xff) : 0x0) << 24;\n                        result |= (Rs1<39:32> ? UINT64_C(0xff) : 0x0) << 32;\n                        result |= (Rs1<47:40> ? UINT64_C(0xff) : 0x0) << 40;\n                        result |= (Rs1<55:48> ? UINT64_C(0xff) : 0x0) << 48;\n                        result |= (Rs1<63:56> ? UINT64_C(0xff) : 0x0) << 56;\n                        Rd = rvSext(result);\n                    '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})
                      return Orc_b(mach_inst)

                    elif _FS3 == 0x8:
# IOp::srai(['\n                        if (rvSelect((bool)SHAMT6BIT5, false)) {\n                            return std::make_shared_IllegalInstFault(\n                                    "shmat[5] != 0", mach_inst);\n                        }\n                        Rd_sd = rvSext(Rs1_sd) >> imm;\n                    '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})
                      return Srai(mach_inst)

                    elif _FS3 == 0x9:
# IOp::bexti(['\n                        if (rvSelect((bool)SHAMT6BIT5, false)) {\n                            return std::make_shared_IllegalInstFault(\n                                    "shmat[5] != 0", mach_inst);\n                        }\n                        uint64_t index = imm & rvSelect(32 - 1, 64 - 1);\n                        Rd = (Rs1 >> index) & 0x1;\n                    '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})
                      return Bexti(mach_inst)

                    elif _FS3 == 0xc:
# IOp::rori(['\n                        if (rvSelect((bool)SHAMT6BIT5, false)) {\n                            return std::make_shared_IllegalInstFault(\n                                    "shmat[5] != 0", mach_inst);\n                        }\n                        uint64_t xlen = rvSelect(32, 64);\n                        Rd = rvSext((rvZext(Rs1) >> imm)\n                            | (Rs1 << ((xlen - imm) & (xlen - 1))));\n                    '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})
                      return Rori(mach_inst)

                    elif _FS3 == 0xd:
                      _RS2 = RS2(mach_inst)

                        if _RS2 == 0x18:
# ROp::rev8((['\n                            if (rvSelect((bool)SHAMT6BIT5, false)) {\n                                return std::make_shared_IllegalInstFault(\n                                        "shmat[5] != 0", mach_inst);\n                            }\n                            if (mach_inst.rv_type == RV32) {\n                                Rd_sd = _rvk_emu_grev_32(Rs1_sd, 0x18);\n                            } else {\n                                Rd_sd = _rvk_emu_grev_64(Rs1_sd, 0x38);\n                            }\n                        '], {}))
                          return Rev8(mach_inst)

                        elif _RS2 == 0x7:
# ROp::brev8((['\n                            if (mach_inst.rv_type == RV32) {\n                                Rd_sd = _rvk_emu_brev8_32(Rs1_sd);\n                            } else {\n                                Rd_sd = _rvk_emu_brev8_64(Rs1_sd);\n                            }\n                        '], {}))
                          return Brev8(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x6:
                  _RD = RD(mach_inst)

                    if _RD == 0x0:
                      _RS2 = RS2(mach_inst)

                        if _RS2 == 0x0:
# Load::prefetch_i((['\n                                uint64_t temp = Mem_ub; temp = temp;\n                            '], {'offset_code': '\n                                offset = IMM7 << 5;\n                            ', 'mem_flags': ['PREFETCH'], 'inst_flags': 'IsInstPrefetch'}))
                          return Prefetch_i(mach_inst)

                        elif _RS2 == 0x1:
# Load::prefetch_r((['\n                                uint64_t temp = Mem_ub; temp = temp;\n                            '], {'offset_code': '\n                                offset = IMM7 << 5;\n                            ', 'mem_flags': ['PREFETCH'], 'inst_flags': 'IsDataPrefetch'}))
                          return Prefetch_r(mach_inst)

                        elif _RS2 == 0x3:
# Load::prefetch_w((['\n                                uint64_t temp = Mem_ub; temp = temp;\n                            '], {'offset_code': '\n                                offset = IMM7 << 5;\n                            ', 'mem_flags': ['PF_EXCLUSIVE'], 'inst_flags': 'IsDataPrefetch'}))
                          return Prefetch_w(mach_inst)

                    else:

# IOp::ori_hint(['\n                            Rd = rvSext(Rs1 | imm);\n                        ', 'uint64_t'],{})
                        return Ori_hint(mach_inst)

                else:

# IOp::ori(['\n                        Rd = rvSext(Rs1 | imm);\n                    ', 'uint64_t'],{})
                    return Ori(mach_inst)

                elif _FUNCT3 == 0x7:
# IOp::andi(['\n                    Rd = rvSext(Rs1 & imm);\n                ', 'uint64_t'],{})
                  return Andi(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x5:
# UOp::auipc((['\n            Rd = rvSext(PC + (sext_20(imm) << 12));\n        '], {}))
              return Auipc(mach_inst)

            elif _OPCODE5 == 0x6:
              _RVTYPE = RVTYPE(mach_inst)

                if _RVTYPE == 0x1:
                  _FUNCT3 = FUNCT3(mach_inst)

                    if _FUNCT3 == 0x0:
# IOp::addiw(['\n                        Rd_sw = (int32_t)(Rs1_sw + imm);\n                    ', 'int32_t'],{})
                      return Addiw(mach_inst)

                    elif _FUNCT3 == 0x1:
                      _FS3 = FS3(mach_inst)

                        if _FS3 == 0x0:
# IOp::slliw(['\n                            Rd_sd = Rs1_sw << imm;\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})
                          return Slliw(mach_inst)

                        elif _FS3 == 0x1:
# IOp::slli_uw(['\n                            Rd = ((uint64_t)(Rs1_uw)) << imm;\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})
                          return Slli_uw(mach_inst)

                        elif _FS3 == 0xc:
                          _FS2 = FS2(mach_inst)

                            if _FS2 == 0x0:
# IOp::clzw(['\n                                Rd = clz32(Rs1);\n                            '],{})
                              return Clzw(mach_inst)

                            elif _FS2 == 0x1:
# IOp::ctzw(['\n                                Rd = ctz32(Rs1);\n                            '],{})
                              return Ctzw(mach_inst)

                            elif _FS2 == 0x2:
# IOp::cpopw(['\n                                Rd = popCount(Rs1<31:0>);\n                            '],{})
                              return Cpopw(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FUNCT3 == 0x5:
                      _FS3 = FS3(mach_inst)

                        if _FS3 == 0x0:
# IOp::srliw(['\n                            Rd_sd = (int32_t)(Rs1_uw >> imm);\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})
                          return Srliw(mach_inst)

                        elif _FS3 == 0x8:
# IOp::sraiw(['\n                            Rd_sd = Rs1_sw >> imm;\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})
                          return Sraiw(mach_inst)

                        elif _FS3 == 0xc:
# IOp::roriw(['\n                            Rd = (int32_t) ((Rs1_uw >> imm)\n                                | (Rs1_uw << ((32 - imm) & (32 - 1))));\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})
                          return Roriw(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x8:
              _FUNCT3 = FUNCT3(mach_inst)

                if _FUNCT3 == 0x0:
# Store::sb(['\n                    Mem_ub = Rs2_ub;\n                '],{})
                  return Sb(mach_inst)

                elif _FUNCT3 == 0x1:
# Store::sh(['\n                    Mem_uh = Rs2_uh;\n                '],{})
                  return Sh(mach_inst)

                elif _FUNCT3 == 0x2:
# Store::sw(['\n                    Mem_uw = Rs2_uw;\n                '],{})
                  return Sw(mach_inst)

                elif _FUNCT3 == 0x3:
                  _RVTYPE = RVTYPE(mach_inst)

                    if _RVTYPE == 0x1:
# Store::sd(['\n                        Mem_ud = Rs2_ud;\n                    '],{})
                      return Sd(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x9:
              _FUNCT3 = FUNCT3(mach_inst)

                if _FUNCT3 == 0x1:
# Store::fsh(['\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uh = unboxF16(boxF16(Fs2_bits));\n                '],{'inst_flags': 'FloatMemWriteOp'})
                  return Fsh(mach_inst)

                elif _FUNCT3 == 0x2:
# Store::fsw(['\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uw = unboxF32(boxF32(Fs2_bits));\n                '],{'inst_flags': 'FloatMemWriteOp'})
                  return Fsw(mach_inst)

                elif _FUNCT3 == 0x3:
# Store::fsd(['\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_ud = Fs2_bits;\n                '],{'inst_flags': 'FloatMemWriteOp'})
                  return Fsd(mach_inst)

                elif _FUNCT3 == 0x0:
                  _MOP = MOP(mach_inst)

                    if _MOP == 0x0:
                      _SUMOP = SUMOP(mach_inst)

                        if _SUMOP == 0x0:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VseOp::vse8_v((['\n                            Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))


                            elif _NF == 0x1:
# VsSegOp::vsseg2e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x2:
# VsSegOp::vsseg3e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x3:
# VsSegOp::vsseg4e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x4:
# VsSegOp::vsseg5e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x5:
# VsSegOp::vsseg6e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x6:
# VsSegOp::vsseg7e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x7:
# VsSegOp::vsseg8e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _SUMOP == 0x8:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VsWholeOp::vs1r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})


                            elif _NF == 0x1:
# VsWholeOp::vs2r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})


                            elif _NF == 0x3:
# VsWholeOp::vs4r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})


                            elif _NF == 0x7:
# VsWholeOp::vs8r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _SUMOP == 0xb:
# VsmOp::vsm_v((['\n                        Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                    '], {'inst_flags': 'SimdUnitStrideMaskStoreOp'}))


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x1:
# VsIndexOp::vsuxei8_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


                    elif _MOP == 0x2:
                      _NF = NF(mach_inst)

                        if _NF == 0x0:
# VsStrideOp::vsse8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x1:
# VsStrideOp::vssseg2e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x2:
# VsStrideOp::vssseg3e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x3:
# VsStrideOp::vssseg4e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x4:
# VsStrideOp::vssseg5e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x5:
# VsStrideOp::vssseg6e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x6:
# VsStrideOp::vssseg7e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x7:
# VsStrideOp::vssseg8e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x3:
# VsIndexOp::vsoxei8_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x5:
                  _MOP = MOP(mach_inst)

                    if _MOP == 0x0:
                      _SUMOP = SUMOP(mach_inst)

                        if _SUMOP == 0x0:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VseOp::vse16_v((['\n                            Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))


                            elif _NF == 0x1:
# VsSegOp::vsseg2e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x2:
# VsSegOp::vsseg3e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x3:
# VsSegOp::vsseg4e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x4:
# VsSegOp::vsseg5e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x5:
# VsSegOp::vsseg6e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x6:
# VsSegOp::vsseg7e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x7:
# VsSegOp::vsseg8e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x1:
# VsIndexOp::vsuxei16_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


                    elif _MOP == 0x2:
                      _NF = NF(mach_inst)

                        if _NF == 0x0:
# VsStrideOp::vsse16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x1:
# VsStrideOp::vssseg2e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x2:
# VsStrideOp::vssseg3e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x3:
# VsStrideOp::vssseg4e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x4:
# VsStrideOp::vssseg5e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x5:
# VsStrideOp::vssseg6e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x6:
# VsStrideOp::vssseg7e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x7:
# VsStrideOp::vssseg8e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x3:
# VsIndexOp::vsoxei16_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x6:
                  _MOP = MOP(mach_inst)

                    if _MOP == 0x0:
                      _SUMOP = SUMOP(mach_inst)

                        if _SUMOP == 0x0:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VseOp::vse32_v((['\n                            Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))


                            elif _NF == 0x1:
# VsSegOp::vsseg2e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x2:
# VsSegOp::vsseg3e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x3:
# VsSegOp::vsseg4e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x4:
# VsSegOp::vsseg5e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x5:
# VsSegOp::vsseg6e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x6:
# VsSegOp::vsseg7e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x7:
# VsSegOp::vsseg8e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x1:
# VsIndexOp::vsuxei32_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


                    elif _MOP == 0x2:
                      _NF = NF(mach_inst)

                        if _NF == 0x0:
# VsStrideOp::vsse32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x1:
# VsStrideOp::vssseg2e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x2:
# VsStrideOp::vssseg3e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x3:
# VsStrideOp::vssseg4e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x4:
# VsStrideOp::vssseg5e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x5:
# VsStrideOp::vssseg6e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x6:
# VsStrideOp::vssseg7e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x7:
# VsStrideOp::vssseg8e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x3:
# VsIndexOp::vsoxei32_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x7:
                  _MOP = MOP(mach_inst)

                    if _MOP == 0x0:
                      _SUMOP = SUMOP(mach_inst)

                        if _SUMOP == 0x0:
                          _NF = NF(mach_inst)

                            if _NF == 0x0:
# VseOp::vse64_v((['\n                            Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))


                            elif _NF == 0x1:
# VsSegOp::vsseg2e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x2:
# VsSegOp::vsseg3e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x3:
# VsSegOp::vsseg4e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x4:
# VsSegOp::vsseg5e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x5:
# VsSegOp::vsseg6e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x6:
# VsSegOp::vsseg7e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                            elif _NF == 0x7:
# VsSegOp::vsseg8e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x1:
# VsIndexOp::vsuxei64_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


                    elif _MOP == 0x2:
                      _NF = NF(mach_inst)

                        if _NF == 0x0:
# VsStrideOp::vsse64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x1:
# VsStrideOp::vssseg2e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x2:
# VsStrideOp::vssseg3e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x3:
# VsStrideOp::vssseg4e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x4:
# VsStrideOp::vssseg5e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x5:
# VsStrideOp::vssseg6e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x6:
# VsStrideOp::vssseg7e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                        elif _NF == 0x7:
# VsStrideOp::vssseg8e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _MOP == 0x3:
# VsIndexOp::vsoxei64_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0xb:
              _FUNCT3 = FUNCT3(mach_inst)

                if _FUNCT3 == 0x2:
                  _AMOFUNCT = AMOFUNCT(mach_inst)

                    if _AMOFUNCT == 0x2:
# LoadReserved::lr_w((['\n                    Rd_sd = Mem_sw;\n                '], {'mem_flags': ['LLSC', 'ARCH_BITS & XlateFlags::LR']}))
                      return Lr_w(mach_inst)

                    elif _AMOFUNCT == 0x3:
# StoreCond::sc_w((['\n                    Mem_uw = Rs2_uw;\n                ', '\n                    Rd = rvSext(result);\n                '], {'inst_flags': 'IsStoreConditional', 'mem_flags': 'LLSC'}))
                      return Sc_w(mach_inst)

                    elif _AMOFUNCT == 0x0:
# AtomicMemOp::amoadd_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_int32_t *amo_op =\n                          new AtomicGenericOp_int32_t(Rs2_sw,\n                                  [](int32_t* b, int32_t a){\n                                      int32_t mem_data = letoh(*b);\n                                      int32_t new_data = mem_data + a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                      return Amoadd_w(mach_inst)

                    elif _AMOFUNCT == 0x1:
# AtomicMemOp::amoswap_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){ *b = a; });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                      return Amoswap_w(mach_inst)

                    elif _AMOFUNCT == 0x4:
# AtomicMemOp::amoxor_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){\n                                      uint32_t mem_data = letoh(*b);\n                                      uint32_t new_data = mem_data ^ a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                      return Amoxor_w(mach_inst)

                    elif _AMOFUNCT == 0x8:
# AtomicMemOp::amoor_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){\n                                      uint32_t mem_data = letoh(*b);\n                                      uint32_t new_data = mem_data | a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                      return Amoor_w(mach_inst)

                    elif _AMOFUNCT == 0xc:
# AtomicMemOp::amoand_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){\n                                      uint32_t mem_data = letoh(*b);\n                                      uint32_t new_data = mem_data & a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                      return Amoand_w(mach_inst)

                    elif _AMOFUNCT == 0x10:
# AtomicMemOp::amomin_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_int32_t *amo_op =\n                      new AtomicGenericOp_int32_t(Rs2_sw,\n                        [](int32_t* b, int32_t a){\n                            int32_t mem_data = letoh(*b);\n                            int32_t new_data = (a < mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                      return Amomin_w(mach_inst)

                    elif _AMOFUNCT == 0x14:
# AtomicMemOp::amomax_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_int32_t *amo_op =\n                      new AtomicGenericOp_int32_t(Rs2_sw,\n                        [](int32_t* b, int32_t a){\n                            int32_t mem_data = letoh(*b);\n                            int32_t new_data = (a > mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                      return Amomax_w(mach_inst)

                    elif _AMOFUNCT == 0x18:
# AtomicMemOp::amominu_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                      new AtomicGenericOp_uint32_t(Rs2_uw,\n                        [](uint32_t* b, uint32_t a){\n                            uint32_t mem_data = letoh(*b);\n                            uint32_t new_data = (a < mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                      return Amominu_w(mach_inst)

                    elif _AMOFUNCT == 0x1c:
# AtomicMemOp::amomaxu_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                      new AtomicGenericOp_uint32_t(Rs2_uw,\n                        [](uint32_t* b, uint32_t a){\n                            uint32_t mem_data = letoh(*b);\n                            uint32_t new_data = (a > mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                      return Amomaxu_w(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x3:
                  _RVTYPE = RVTYPE(mach_inst)

                    if _RVTYPE == 0x1:
                      _AMOFUNCT = AMOFUNCT(mach_inst)

                        if _AMOFUNCT == 0x2:
# LoadReserved::lr_d((['\n                        Rd_sd = Mem_sd;\n                    '], {'mem_flags': ['LLSC', 'ARCH_BITS & XlateFlags::LR']}))
                          return Lr_d(mach_inst)

                        elif _AMOFUNCT == 0x3:
# StoreCond::sc_d((['\n                        Mem = Rs2;\n                    ', '\n                        Rd = result;\n                    '], {'mem_flags': 'LLSC', 'inst_flags': 'IsStoreConditional'}))
                          return Sc_d(mach_inst)

                        elif _AMOFUNCT == 0x0:
# AtomicMemOp::amoadd_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_int64_t *amo_op =\n                              new AtomicGenericOp_int64_t(Rs2_sd,\n                                      [](int64_t* b, int64_t a){\n                                          int64_t mem_data = letoh(*b);\n                                          int64_t new_data = mem_data + a;\n                                          *b = htole(new_data);\n                                      });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                          return Amoadd_d(mach_inst)

                        elif _AMOFUNCT == 0x1:
# AtomicMemOp::amoswap_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                      [](uint64_t* b, uint64_t a){ *b = a; });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                          return Amoswap_d(mach_inst)

                        elif _AMOFUNCT == 0x4:
# AtomicMemOp::amoxor_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                     [](uint64_t* b, uint64_t a){\n                                         uint64_t mem_data = letoh(*b);\n                                         uint64_t new_data = mem_data ^ a;\n                                         *b = htole(new_data);\n                                     });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                          return Amoxor_d(mach_inst)

                        elif _AMOFUNCT == 0x8:
# AtomicMemOp::amoor_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                     [](uint64_t* b, uint64_t a){\n                                         uint64_t mem_data = letoh(*b);\n                                         uint64_t new_data = mem_data | a;\n                                         *b = htole(new_data);\n                                     });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                          return Amoor_d(mach_inst)

                        elif _AMOFUNCT == 0xc:
# AtomicMemOp::amoand_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                     [](uint64_t* b, uint64_t a){\n                                         uint64_t mem_data = letoh(*b);\n                                         uint64_t new_data = mem_data & a;\n                                         *b = htole(new_data);\n                                     });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                          return Amoand_d(mach_inst)

                        elif _AMOFUNCT == 0x10:
# AtomicMemOp::amomin_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_int64_t *amo_op =\n                          new AtomicGenericOp_int64_t(Rs2_sd,\n                            [](int64_t* b, int64_t a){\n                                int64_t mem_data = letoh(*b);\n                                int64_t new_data = (a < mem_data) ?\n                                                    a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                          return Amomin_d(mach_inst)

                        elif _AMOFUNCT == 0x14:
# AtomicMemOp::amomax_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_int64_t *amo_op =\n                          new AtomicGenericOp_int64_t(Rs2_sd,\n                            [](int64_t* b, int64_t a){\n                                int64_t mem_data = letoh(*b);\n                                int64_t new_data = (a > mem_data) ?\n                                                    a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                          return Amomax_d(mach_inst)

                        elif _AMOFUNCT == 0x18:
# AtomicMemOp::amominu_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                          new AtomicGenericOp_uint64_t(Rs2_ud,\n                            [](uint64_t* b, uint64_t a){\n                                uint64_t mem_data = letoh(*b);\n                                uint64_t new_data = (a < mem_data) ?\n                                                     a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                          return Amominu_d(mach_inst)

                        elif _AMOFUNCT == 0x1c:
# AtomicMemOp::amomaxu_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                          new AtomicGenericOp_uint64_t(Rs2_ud,\n                            [](uint64_t* b, uint64_t a){\n                                uint64_t mem_data = letoh(*b);\n                                uint64_t new_data = (a > mem_data) ?\n                                                     a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
                          return Amomaxu_d(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0xc:
              _FUNCT3 = FUNCT3(mach_inst)

                if _FUNCT3 == 0x0:
                  _KFUNCT5 = KFUNCT5(mach_inst)

                    if _KFUNCT5 == 0x0:
                      _BS = BS(mach_inst)

                        if _BS == 0x0:
# ROp::add(['\n                            Rd = rvSext(Rs1_sd + Rs2_sd);\n                        '],{})
                          return Add(mach_inst)

                        elif _BS == 0x1:
# ROp::sub(['\n                            Rd = rvSext(Rs1_sd - Rs2_sd);\n                        '],{})
                          return Sub(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0x1:
                      _BS = BS(mach_inst)

                        if _BS == 0x0:
# ROp::mul(['\n                            Rd = rvSext(Rs1_sd * Rs2_sd);\n                        ', 'IntMultOp'],{})
                          return Mul(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0x8:
                      _BS = BS(mach_inst)

                        if _BS == 0x1:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x0:
# ROp::sha512sum0r(['\n                                Rd_sw = _rvk_emu_sha512sum0r(Rs1_sw, Rs2_sw);\n                            '],{})
                              return Sha512sum0r(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0x9:
                      _BS = BS(mach_inst)

                        if _BS == 0x1:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x0:
# ROp::sha512sum1r(['\n                                Rd_sw = _rvk_emu_sha512sum1r(Rs1_sw, Rs2_sw);\n                            '],{})
                              return Sha512sum1r(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0xa:
                      _BS = BS(mach_inst)

                        if _BS == 0x1:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x0:
# ROp::sha512sig0l(['\n                                Rd_sw = _rvk_emu_sha512sig0l(Rs1_sw, Rs2_sw);\n                            '],{})
                              return Sha512sig0l(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0xb:
                      _BS = BS(mach_inst)

                        if _BS == 0x1:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x0:
# ROp::sha512sig1l(['\n                                Rd_sw = _rvk_emu_sha512sig1l(Rs1_sw, Rs2_sw);\n                            '],{})
                              return Sha512sig1l(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0xe:
                      _BS = BS(mach_inst)

                        if _BS == 0x1:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x0:
# ROp::sha512sig0h(['\n                                Rd_sw = _rvk_emu_sha512sig0h(Rs1_sw, Rs2_sw);\n                            '],{})
                              return Sha512sig0h(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0xf:
                      _BS = BS(mach_inst)

                        if _BS == 0x1:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x0:
# ROp::sha512sig1h(['\n                                Rd_sw = _rvk_emu_sha512sig1h(Rs1_sw, Rs2_sw);\n                            '],{})
                              return Sha512sig1h(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0x11:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x0:
# BSOp::aes32esi((['\n                            Rd_sw = _rvk_emu_aes32esi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))
                          return Aes32esi(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0x13:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x0:
# BSOp::aes32esmi((['\n                            Rd_sw = _rvk_emu_aes32esmi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))
                          return Aes32esmi(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0x15:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x0:
# BSOp::aes32dsi((['\n                            Rd_sw = _rvk_emu_aes32dsi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))
                          return Aes32dsi(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0x17:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x0:
# BSOp::aes32dsmi((['\n                            Rd_sw = _rvk_emu_aes32dsmi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))
                          return Aes32dsmi(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0x18:
# BSOp::sm4ed((['\n                        Rd_sw = _rvk_emu_sm4ed(Rs1_sw, Rs2_sw, bs);\n                    '], {}))
                      return Sm4ed(mach_inst)

                    elif _KFUNCT5 == 0x19:
                      _BS = BS(mach_inst)

                        if _BS == 0x0:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
# ROp::aes64es(['\n                                Rd_sd = _rvk_emu_aes64es(Rs1_sd, Rs2_sd);\n                            '],{})
                              return Aes64es(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0x1a:
# BSOp::sm4ks((['\n                        Rd_sw = _rvk_emu_sm4ks(Rs1_sw, Rs2_sw, bs);\n                    '], {}))
                      return Sm4ks(mach_inst)

                    elif _KFUNCT5 == 0x1b:
                      _BS = BS(mach_inst)

                        if _BS == 0x0:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
# ROp::aes64esm(['\n                                Rd_sd = _rvk_emu_aes64esm(Rs1_sd, Rs2_sd);\n                            '],{})
                              return Aes64esm(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0x1d:
                      _BS = BS(mach_inst)

                        if _BS == 0x0:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
# ROp::aes64ds(['\n                                Rd_sd = _rvk_emu_aes64ds(Rs1_sd, Rs2_sd);\n                            '],{})
                              return Aes64ds(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _KFUNCT5 == 0x1f:
                      _BS = BS(mach_inst)

                        if _BS == 0x0:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
# ROp::aes64dsm(['\n                                Rd_sd = _rvk_emu_aes64dsm(Rs1_sd, Rs2_sd);\n                            '],{})
                              return Aes64dsm(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _BS == 0x1:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
# ROp::aes64ks2(['\n                                Rd_sd = _rvk_emu_aes64ks2(Rs1_sd, Rs2_sd);\n                            '],{})
                              return Aes64ks2(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x1:
                  _FUNCT7 = FUNCT7(mach_inst)

                    if _FUNCT7 == 0x0:
# ROp::sll(['\n                        Rd = rvSext(Rs1 << rvSelect(Rs2<4:0>, Rs2<5:0>));\n                    '],{})
                      return Sll(mach_inst)

                    elif _FUNCT7 == 0x1:
# ROp::mulh(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = mulh_int32_t(Rs1_sd, Rs2_sd);\n                        } else {\n                            Rd_sd = mulh_int64_t(Rs1_sd, Rs2_sd);\n                        }\n                    ', 'IntMultOp'],{})
                      return Mulh(mach_inst)

                    elif _FUNCT7 == 0x5:
# ROp::clmul(['\n                        uint64_t result = 0;\n                        for (int i = 0; i < rvSelect(32, 64); i++) {\n                            if ((Rs2 >> i) & 1) {\n                                result ^= Rs1 << i;\n                            }\n                        }\n                        Rd = rvSext(result);\n                    '],{})
                      return Clmul(mach_inst)

                    elif _FUNCT7 == 0x14:
# ROp::bset(['\n                        Rs2 &= rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 | (UINT64_C(1) << Rs2));\n                    '],{})
                      return Bset(mach_inst)

                    elif _FUNCT7 == 0x24:
# ROp::bclr(['\n                        Rs2 &= rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 & (~(UINT64_C(1) << Rs2)));\n                    '],{})
                      return Bclr(mach_inst)

                    elif _FUNCT7 == 0x30:
# ROp::rol(['\n                        uint64_t xlen = rvSelect(32, 64);\n                        int shamt = Rs2 & (xlen - 1);\n                        Rd = rvSext((Rs1 << shamt)\n                            | (rvZext(Rs1) >> ((xlen - shamt) & (xlen - 1))));\n                    '],{})
                      return Rol(mach_inst)

                    elif _FUNCT7 == 0x34:
# ROp::binv(['\n                        Rs2 &= rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 ^ (UINT64_C(1) << Rs2));\n                    '],{})
                      return Binv(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x2:
                  _FUNCT7 = FUNCT7(mach_inst)

                    if _FUNCT7 == 0x0:
# ROp::slt(['\n                        Rd = (rvSext(Rs1_sd) < rvSext(Rs2_sd)) ? 1 : 0;\n                    '],{})
                      return Slt(mach_inst)

                    elif _FUNCT7 == 0x1:
# ROp::mulhsu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = mulhsu_int32_t(Rs1_sd, Rs2);\n                        } else {\n                            Rd_sd = mulhsu_int64_t(Rs1_sd, Rs2);\n                        }\n                    ', 'IntMultOp'],{})
                      return Mulhsu(mach_inst)

                    elif _FUNCT7 == 0x5:
# ROp::clmulr(['\n                        uint64_t result = 0;\n                        uint64_t xlen = rvSelect(32, 64);\n                        uint64_t zextRs1 = rvZext(Rs1);\n                        for (int i = 0; i < xlen; i++) {\n                            if ((Rs2 >> i) & 1) {\n                                result ^= zextRs1 >> (xlen-i-1);\n                            }\n                        }\n                        Rd = rvSext(result);\n                    '],{})
                      return Clmulr(mach_inst)

                    elif _FUNCT7 == 0x10:
# ROp::sh1add(['\n                        Rd = rvSext((Rs1 << 1) + Rs2);\n                    '],{})
                      return Sh1add(mach_inst)

                    elif _FUNCT7 == 0x14:
# ROp::xperm4(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = _rvk_emu_xperm4_32(Rs1_sd, Rs2_sd);\n                        } else {\n                            Rd_sd = _rvk_emu_xperm4_64(Rs1_sd, Rs2_sd);\n                        }\n                    '],{})
                      return Xperm4(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x3:
                  _FUNCT7 = FUNCT7(mach_inst)

                    if _FUNCT7 == 0x0:
# ROp::sltu(['\n                        Rd = (rvZext(Rs1) < rvZext(Rs2)) ? 1 : 0;\n                    '],{})
                      return Sltu(mach_inst)

                    elif _FUNCT7 == 0x1:
# ROp::mulhu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd = (int32_t)mulhu_uint32_t(Rs1, Rs2);\n                        } else {\n                            Rd = mulhu_uint64_t(Rs1, Rs2);\n                        }\n                    ', 'IntMultOp'],{})
                      return Mulhu(mach_inst)

                    elif _FUNCT7 == 0x5:
# ROp::clmulh(['\n                        uint64_t result = 0;\n                        uint64_t xlen = rvSelect(32, 64);\n                        uint64_t zextRs1 = rvZext(Rs1);\n                        for (int i = 1; i < xlen; i++) {\n                            if ((Rs2 >> i) & 1) {\n                                result ^= zextRs1 >> (xlen-i);\n                            }\n                        }\n                        // The MSB can never be 1, no need to sign extend.\n                        Rd = result;\n                    '],{})
                      return Clmulh(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x4:
                  _FUNCT7 = FUNCT7(mach_inst)

                    if _FUNCT7 == 0x0:
# ROp::xor(['\n                        Rd = rvSext(Rs1 ^ Rs2);\n                    '],{})
                      return Xor(mach_inst)

                    elif _FUNCT7 == 0x1:
# ROp::div(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = div_int32_t(Rs1, Rs2);\n                        } else {\n                            Rd_sd = div_int64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})
                      return Div(mach_inst)

                    elif _FUNCT7 == 0x4:
# ROp::pack(['\n                        int xlen = rvSelect(32, 64);\n                        Rd = rvSext(\n                            (bits(Rs2, xlen/2-1, 0) << (xlen / 2)) | \\\n                            bits(Rs1, xlen/2-1, 0)\n                        );\n                    '],{})
                      return Pack(mach_inst)

                    elif _FUNCT7 == 0x5:
# ROp::min(['\n                        Rd_sd = std::min(rvSext(Rs1_sd), rvSext(Rs2_sd));\n                    '],{})
                      return Min(mach_inst)

                    elif _FUNCT7 == 0x10:
# ROp::sh2add(['\n                        Rd = rvSext((Rs1 << 2) + Rs2);\n                    '],{})
                      return Sh2add(mach_inst)

                    elif _FUNCT7 == 0x14:
# ROp::xperm8(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = _rvk_emu_xperm8_32(Rs1_sd, Rs2_sd);\n                        } else {\n                            Rd_sd = _rvk_emu_xperm8_64(Rs1_sd, Rs2_sd);\n                        }\n                    '],{})
                      return Xperm8(mach_inst)

                    elif _FUNCT7 == 0x20:
# ROp::xnor(['\n                        Rd = rvSext(~(Rs1 ^ Rs2));\n                    '],{})
                      return Xnor(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x5:
                  _FUNCT7 = FUNCT7(mach_inst)

                    if _FUNCT7 == 0x0:
# ROp::srl(['\n                        Rd = rvSext(rvZext(Rs1) >>\n                                    rvSelect(Rs2<4:0>, Rs2<5:0>));\n                    '],{})
                      return Srl(mach_inst)

                    elif _FUNCT7 == 0x1:
# ROp::divu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd = (int32_t)divu_uint32_t(Rs1, Rs2);\n                        } else {\n                            Rd = divu_uint64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})
                      return Divu(mach_inst)

                    elif _FUNCT7 == 0x7:
# ROp::czero_eqz(['\n                        Rd = rvSext(Rs2) == 0 ? 0 : rvSext(Rs1);\n                    '],{})
                      return Czero_eqz(mach_inst)

                    elif _FUNCT7 == 0x20:
# ROp::sra(['\n                        Rd = rvSext(Rs1_sd) >> rvSelect(Rs2<4:0>, Rs2<5:0>);\n                    '],{})
                      return Sra(mach_inst)

                    elif _FUNCT7 == 0x5:
# ROp::minu(['\n                        Rd = rvSext(std::min(rvZext(Rs1), rvZext(Rs2)));\n                    '],{})
                      return Minu(mach_inst)

                    elif _FUNCT7 == 0x24:
# ROp::bext(["\n                        Rs2 &= (rvSelect(32, 64) - 1);\n                        // It doesn't need to sign ext because MSB is always 0\n                        Rd = (Rs1 >> Rs2) & 0x1;\n                    "],{})
                      return Bext(mach_inst)

                    elif _FUNCT7 == 0x30:
# ROp::ror(['\n                        uint64_t xlen = rvSelect(32, 64);\n                        int shamt = Rs2 & (xlen - 1);\n                        Rd = rvSext((rvZext(Rs1) >> shamt)\n                            | (Rs1 << ((xlen - shamt) & (xlen - 1))));\n                    '],{})
                      return Ror(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x6:
                  _FUNCT7 = FUNCT7(mach_inst)

                    if _FUNCT7 == 0x0:
# ROp::or(['\n                        Rd = rvSext(Rs1 | Rs2);\n                    '],{})
                      return Or(mach_inst)

                    elif _FUNCT7 == 0x1:
# ROp::rem(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = rem_int32_t(Rs1, Rs2);\n                        } else {\n                            Rd_sd = rem_int64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})
                      return Rem(mach_inst)

                    elif _FUNCT7 == 0x5:
# ROp::max(['\n                        Rd_sd = std::max(rvSext(Rs1_sd), rvSext(Rs2_sd));\n                    '],{})
                      return Max(mach_inst)

                    elif _FUNCT7 == 0x10:
# ROp::sh3add(['\n                        Rd = rvSext((Rs1 << 3) + Rs2);\n                    '],{})
                      return Sh3add(mach_inst)

                    elif _FUNCT7 == 0x20:
# ROp::orn(['\n                        Rd = rvSext(Rs1 | (~Rs2));\n                    '],{})
                      return Orn(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x7:
                  _FUNCT7 = FUNCT7(mach_inst)

                    if _FUNCT7 == 0x0:
# ROp::and(['\n                        Rd = rvSext(Rs1 & Rs2);\n                    '],{})
                      return And(mach_inst)

                    elif _FUNCT7 == 0x1:
# ROp::remu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd = (int32_t)remu_uint32_t(Rs1, Rs2);\n                        } else {\n                            Rd = remu_uint64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})
                      return Remu(mach_inst)

                    elif _FUNCT7 == 0x4:
# ROp::packh(["\n                        // It doesn't need to sign ext as MSB is always 0\n                        Rd = (Rs2_ub << 8) | Rs1_ub;\n                    "],{})
                      return Packh(mach_inst)

                    elif _FUNCT7 == 0x5:
# ROp::maxu(['\n                        Rd = rvSext(std::max(rvZext(Rs1), rvZext(Rs2)));\n                    '],{})
                      return Maxu(mach_inst)

                    elif _FUNCT7 == 0x7:
# ROp::czero_nez(['\n                        Rd = rvSext(Rs2) != 0 ? 0 : rvSext(Rs1);\n                    '],{})
                      return Czero_nez(mach_inst)

                    elif _FUNCT7 == 0x20:
# ROp::andn(['\n                        Rd = rvSext(Rs1 & (~Rs2));\n                    '],{})
                      return Andn(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0xd:
# UOp::lui((['\n            Rd = (sext_20(imm) << 12);\n        '], {}))
              return Lui(mach_inst)

            elif _OPCODE5 == 0xe:
              _RVTYPE = RVTYPE(mach_inst)

                if _RVTYPE == 0x1:
                  _FUNCT3 = FUNCT3(mach_inst)

                    if _FUNCT3 == 0x0:
                      _FUNCT7 = FUNCT7(mach_inst)

                        if _FUNCT7 == 0x0:
# ROp::addw(['\n                            Rd_sd = Rs1_sw + Rs2_sw;\n                        '],{})
                          return Addw(mach_inst)

                        elif _FUNCT7 == 0x1:
# ROp::mulw(['\n                            Rd_sd = (int32_t)(Rs1_sw*Rs2_sw);\n                        ', 'IntMultOp'],{})
                          return Mulw(mach_inst)

                        elif _FUNCT7 == 0x4:
# ROp::add_uw(['\n                            Rd = Rs1_uw + Rs2;\n                        '],{})
                          return Add_uw(mach_inst)

                        elif _FUNCT7 == 0x20:
# ROp::subw(['\n                            Rd_sd = Rs1_sw - Rs2_sw;\n                        '],{})
                          return Subw(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FUNCT3 == 0x1:
                      _FUNCT7 = FUNCT7(mach_inst)

                        if _FUNCT7 == 0x0:
# ROp::sllw(['\n                            Rd_sd = Rs1_sw << Rs2<4:0>;\n                        '],{})
                          return Sllw(mach_inst)

                        elif _FUNCT7 == 0x30:
# ROp::rolw(['\n                            int shamt = Rs2 & (32 - 1);\n                            Rd = (int32_t) ((Rs1_uw << shamt)\n                                | (Rs1_uw >> ((32 - shamt) & (32 - 1))));\n                        '],{})
                          return Rolw(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FUNCT3 == 0x2:
                      _FUNCT7 = FUNCT7(mach_inst)

                        if _FUNCT7 == 0x10:
# ROp::sh1add_uw(['\n                            Rd = (((uint64_t)Rs1_uw) << 1) + Rs2;\n                        '],{})
                          return Sh1add_uw(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FUNCT3 == 0x4:
                      _FUNCT7 = FUNCT7(mach_inst)

                        if _FUNCT7 == 0x1:
# ROp::divw(['\n                            Rd_sd = div_int32_t(Rs1, Rs2);\n                        ', 'IntDivOp'],{})
                          return Divw(mach_inst)

                        elif _FUNCT7 == 0x4:
# ROp::packw(['\n                            Rd_sd = sext_32((Rs2_uh << 16) | Rs1_uh);\n                        '],{})
                          return Packw(mach_inst)

                        elif _FUNCT7 == 0x10:
# ROp::sh2add_uw(['\n                            Rd = (((uint64_t)Rs1_uw) << 2) + Rs2;\n                        '],{})
                          return Sh2add_uw(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FUNCT3 == 0x5:
                      _FUNCT7 = FUNCT7(mach_inst)

                        if _FUNCT7 == 0x0:
# ROp::srlw(['\n                            Rd_sd = (int32_t)(Rs1_uw >> Rs2<4:0>);\n                        '],{})
                          return Srlw(mach_inst)

                        elif _FUNCT7 == 0x1:
# ROp::divuw(['\n                            Rd = sext_32(divu_uint32_t(Rs1, Rs2));\n                        ', 'IntDivOp'],{})
                          return Divuw(mach_inst)

                        elif _FUNCT7 == 0x20:
# ROp::sraw(['\n                            Rd_sd = Rs1_sw >> Rs2<4:0>;\n                        '],{})
                          return Sraw(mach_inst)

                        elif _FUNCT7 == 0x30:
# ROp::rorw(['\n                            int shamt = Rs2 & (32 - 1);\n                            Rd = (int32_t) ((Rs1_uw >> shamt)\n                                | (Rs1_uw << ((32 - shamt) & (32 - 1))));\n                        '],{})
                          return Rorw(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FUNCT3 == 0x6:
                      _FUNCT7 = FUNCT7(mach_inst)

                        if _FUNCT7 == 0x1:
# ROp::remw(['\n                            Rd_sd = rem_int32_t(Rs1, Rs2);\n                        ', 'IntDivOp'],{})
                          return Remw(mach_inst)

                        elif _FUNCT7 == 0x10:
# ROp::sh3add_uw(['\n                            Rd = (((uint64_t)Rs1_uw) << 3) + Rs2;\n                        '],{})
                          return Sh3add_uw(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FUNCT3 == 0x7:
# ROp::remuw(['\n                        Rd = sext_32(remu_uint32_t(Rs1, Rs2));\n                    ', 'IntDivOp'],{})
                      return Remuw(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x10:
              _FUNCT2 = FUNCT2(mach_inst)

                if _FUNCT2 == 0x0:
# FPROp::fmadd_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(freg(Fs1_bits)),\n                                         f32(freg(Fs2_bits)),\n                                         f32(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
                  return Fmadd_s(mach_inst)

                elif _FUNCT2 == 0x1:
# FPROp::fmadd_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(freg(Fs1_bits)),\n                                         f64(freg(Fs2_bits)),\n                                         f64(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
                  return Fmadd_d(mach_inst)

                elif _FUNCT2 == 0x2:
# FPROp::fmadd_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(freg(Fs1_bits)),\n                                         f16(freg(Fs2_bits)),\n                                         f16(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
                  return Fmadd_h(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x11:
              _FUNCT2 = FUNCT2(mach_inst)

                if _FUNCT2 == 0x0:
# FPROp::fmsub_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(freg(Fs1_bits)),\n                                    f32(freg(Fs2_bits)),\n                                    f32(f32(freg(Fs3_bits)).v ^\n                                        mask(31, 31))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
                  return Fmsub_s(mach_inst)

                elif _FUNCT2 == 0x1:
# FPROp::fmsub_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(freg(Fs1_bits)),\n                                    f64(freg(Fs2_bits)),\n                                    f64(f64(freg(Fs3_bits)).v ^\n                                        mask(63, 63))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
                  return Fmsub_d(mach_inst)

                elif _FUNCT2 == 0x2:
# FPROp::fmsub_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(freg(Fs1_bits)),\n                                    f16(freg(Fs2_bits)),\n                                    f16(f16(freg(Fs3_bits)).v ^\n                                        mask(15, 15))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
                  return Fmsub_h(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x12:
              _FUNCT2 = FUNCT2(mach_inst)

                if _FUNCT2 == 0x0:
# FPROp::fnmsub_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(f32(freg(Fs1_bits)).v ^\n                                             mask(31, 31)),\n                                         f32(freg(Fs2_bits)),\n                                         f32(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
                  return Fnmsub_s(mach_inst)

                elif _FUNCT2 == 0x1:
# FPROp::fnmsub_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(f64(freg(Fs1_bits)).v ^\n                                             mask(63, 63)),\n                                         f64(freg(Fs2_bits)),\n                                         f64(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
                  return Fnmsub_d(mach_inst)

                elif _FUNCT2 == 0x2:
# FPROp::fnmsub_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(f16(freg(Fs1_bits)).v ^\n                                             mask(15, 15)),\n                                         f16(freg(Fs2_bits)),\n                                         f16(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
                  return Fnmsub_h(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x13:
              _FUNCT2 = FUNCT2(mach_inst)

                if _FUNCT2 == 0x0:
# FPROp::fnmadd_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(f32(freg(Fs1_bits)).v ^\n                                             mask(31, 31)),\n                                    f32(freg(Fs2_bits)),\n                                    f32(f32(freg(Fs3_bits)).v ^\n                                        mask(31, 31))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
                  return Fnmadd_s(mach_inst)

                elif _FUNCT2 == 0x1:
# FPROp::fnmadd_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(f64(freg(Fs1_bits)).v ^\n                                             mask(63, 63)),\n                                    f64(freg(Fs2_bits)),\n                                    f64(f64(freg(Fs3_bits)).v ^\n                                        mask(63, 63))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
                  return Fnmadd_d(mach_inst)

                elif _FUNCT2 == 0x2:
# FPROp::fnmadd_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(f16(freg(Fs1_bits)).v ^\n                                             mask(15, 15)),\n                                    f16(freg(Fs2_bits)),\n                                    f16(f16(freg(Fs3_bits)).v ^\n                                        mask(15, 15))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
                  return Fnmadd_h(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x14:
              _FUNCT7 = FUNCT7(mach_inst)

                if _FUNCT7 == 0x0:
# FPROp::fadd_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_add(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
                  return Fadd_s(mach_inst)

                elif _FUNCT7 == 0x1:
# FPROp::fadd_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_add(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
                  return Fadd_d(mach_inst)

                elif _FUNCT7 == 0x2:
# FPROp::fadd_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_add(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
                  return Fadd_h(mach_inst)

                elif _FUNCT7 == 0x4:
# FPROp::fsub_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_sub(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
                  return Fsub_s(mach_inst)

                elif _FUNCT7 == 0x5:
# FPROp::fsub_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_sub(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
                  return Fsub_d(mach_inst)

                elif _FUNCT7 == 0x6:
# FPROp::fsub_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_sub(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
                  return Fsub_h(mach_inst)

                elif _FUNCT7 == 0x8:
# FPROp::fmul_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mul(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultOp'],{})
                  return Fmul_s(mach_inst)

                elif _FUNCT7 == 0x9:
# FPROp::fmul_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mul(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultOp'],{})
                  return Fmul_d(mach_inst)

                elif _FUNCT7 == 0xa:
# FPROp::fmul_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mul(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultOp'],{})
                  return Fmul_h(mach_inst)

                elif _FUNCT7 == 0xc:
# FPROp::fdiv_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_div(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatDivOp'],{})
                  return Fdiv_s(mach_inst)

                elif _FUNCT7 == 0xd:
# FPROp::fdiv_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_div(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatDivOp'],{})
                  return Fdiv_d(mach_inst)

                elif _FUNCT7 == 0xe:
# FPROp::fdiv_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_div(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatDivOp'],{})
                  return Fdiv_h(mach_inst)

                elif _FUNCT7 == 0x10:
                  _ROUND_MODE = ROUND_MODE(mach_inst)

                    if _ROUND_MODE == 0x0:
# FPROp::fsgnj_s(['\n                        auto sign = bits(unboxF32(Fs2_bits), 31);\n                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
                      return Fsgnj_s(mach_inst)

                    elif _ROUND_MODE == 0x1:
# FPROp::fsgnjn_s(['\n                        auto sign = ~bits(unboxF32(Fs2_bits), 31);\n                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
                      return Fsgnjn_s(mach_inst)

                    elif _ROUND_MODE == 0x2:
# FPROp::fsgnjx_s(['\n                        auto sign = bits(\n                            unboxF32(Fs1_bits) ^ unboxF32(Fs2_bits), 31);\n                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
                      return Fsgnjx_s(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x11:
                  _ROUND_MODE = ROUND_MODE(mach_inst)

                    if _ROUND_MODE == 0x0:
# FPROp::fsgnj_d(['\n                        Fd_bits = insertBits(Fs2_bits, 62, 0, Fs1_bits);\n                    ', 'FloatMiscOp'],{})
                      return Fsgnj_d(mach_inst)

                    elif _ROUND_MODE == 0x1:
# FPROp::fsgnjn_d(['\n                        Fd_bits = insertBits(~Fs2_bits, 62, 0, Fs1_bits);\n                    ', 'FloatMiscOp'],{})
                      return Fsgnjn_d(mach_inst)

                    elif _ROUND_MODE == 0x2:
# FPROp::fsgnjx_d(['\n                        Fd_bits = insertBits(\n                                Fs1_bits ^ Fs2_bits, 62, 0, Fs1_bits);\n                    ', 'FloatMiscOp'],{})
                      return Fsgnjx_d(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x12:
                  _ROUND_MODE = ROUND_MODE(mach_inst)

                    if _ROUND_MODE == 0x0:
# FPROp::fsgnj_h(['\n                        auto sign = bits(unboxF16(Fs2_bits), 15);\n                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
                      return Fsgnj_h(mach_inst)

                    elif _ROUND_MODE == 0x1:
# FPROp::fsgnjn_h(['\n                        auto sign = ~bits(unboxF16(Fs2_bits), 15);\n                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
                      return Fsgnjn_h(mach_inst)

                    elif _ROUND_MODE == 0x2:
# FPROp::fsgnjx_h(['\n                        auto sign = bits(\n                            unboxF16(Fs1_bits) ^ unboxF16(Fs2_bits), 15);\n                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
                      return Fsgnjx_h(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x14:
                  _ROUND_MODE = ROUND_MODE(mach_inst)

                    if _ROUND_MODE == 0x0:
# FPROp::fmin_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        float32_t fd;\n                        bool less = f32_lt_quiet(fs1, fs2) ||\n                            (f32_eq(fs1, fs2) && bits(fs1.v, 31));\n\n                        fd = less || isNaNF32UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF32UI(fs1.v) && isNaNF32UI(fs2.v))\n                            fd = f32(defaultNaNF32UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})
                      return Fmin_s(mach_inst)

                    elif _ROUND_MODE == 0x1:
# FPROp::fmax_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        float32_t fd;\n                        bool greater = f32_lt_quiet(fs2, fs1) ||\n                            (f32_eq(fs2, fs1) && bits(fs2.v, 31));\n\n                        fd = greater || isNaNF32UI(fs2.v) ? fs1: fs2;\n                        if (isNaNF32UI(fs1.v) && isNaNF32UI(fs2.v))\n                            fd = f32(defaultNaNF32UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})
                      return Fmax_s(mach_inst)

                    elif _ROUND_MODE == 0x2:
# FPROp::fminm_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        bool less = f32_lt_quiet(fs1, fs2) ||\n                                    (f32_eq(fs2, fs1) && (fs1.v & F32_SIGN));\n                        if (isNaNF32UI(fs1.v) || isNaNF32UI(fs2.v)) {\n                            Fd_bits = freg(f32(defaultNaNF32UI)).v;\n                        }\n                        else {\n                            Fd_bits = less ? fs1.v : fs2.v;\n                        }\n                        ', 'FloatCmpOp'],{})
                      return Fminm_s(mach_inst)

                    elif _ROUND_MODE == 0x3:
# FPROp::fmaxm_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        bool greater = f32_lt_quiet(fs2, fs1) ||\n                                    (f32_eq(fs2, fs1) && (fs2.v & F32_SIGN));\n                        if (isNaNF32UI(fs1.v) || isNaNF32UI(fs2.v)) {\n                            Fd_bits = freg(f32(defaultNaNF32UI)).v;\n                        }\n                        else {\n                            Fd_bits = greater ? fs1.v : fs2.v;\n                        }\n                        ', 'FloatCmpOp'],{})
                      return Fmaxm_s(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x15:
                  _ROUND_MODE = ROUND_MODE(mach_inst)

                    if _ROUND_MODE == 0x0:
# FPROp::fmin_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        float64_t fd;\n                        bool less = f64_lt_quiet(fs1, fs2) ||\n                            (f64_eq(fs1, fs2) && bits(fs1.v, 63));\n\n                        fd = less || isNaNF64UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF64UI(fs1.v) && isNaNF64UI(fs2.v))\n                            fd = f64(defaultNaNF64UI);\n                        Fd_bits = freg(fd).v;\n                    ', 'FloatCmpOp'],{})
                      return Fmin_d(mach_inst)

                    elif _ROUND_MODE == 0x1:
# FPROp::fmax_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        float64_t fd;\n                        bool greater = f64_lt_quiet(fs2, fs1) ||\n                            (f64_eq(fs2, fs1) && bits(fs2.v, 63));\n\n                        fd = greater || isNaNF64UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF64UI(fs1.v) && isNaNF64UI(fs2.v))\n                            fd = f64(defaultNaNF64UI);\n                        Fd_bits = freg(fd).v;\n                    ', 'FloatCmpOp'],{})
                      return Fmax_d(mach_inst)

                    elif _ROUND_MODE == 0x2:
# FPROp::fminm_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        bool less = f64_lt_quiet(fs1, fs2) ||\n                                    (f64_eq(fs2, fs1) && (fs1.v & F64_SIGN));\n                        if (isNaNF64UI(fs1.v) || isNaNF64UI(fs2.v)) {\n                            Fd_bits = freg(f64(defaultNaNF64UI)).v;\n                        }\n                        else {\n                            Fd_bits = less ? fs1.v : fs2.v;\n                        }\n                    ', 'FloatCmpOp'],{})
                      return Fminm_d(mach_inst)

                    elif _ROUND_MODE == 0x3:
# FPROp::fmaxm_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        bool greater = f64_lt_quiet(fs2, fs1) ||\n                                    (f64_eq(fs2, fs1) && (fs2.v & F64_SIGN));\n                        if (isNaNF64UI(fs1.v) || isNaNF64UI(fs2.v)) {\n                            Fd_bits = freg(f64(defaultNaNF64UI)).v;\n                        }\n                        else {\n                            Fd_bits = greater ? fs1.v : fs2.v;\n                        }\n                    ', 'FloatCmpOp'],{})
                      return Fmaxm_d(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x16:
                  _ROUND_MODE = ROUND_MODE(mach_inst)

                    if _ROUND_MODE == 0x0:
# FPROp::fmin_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        float16_t fd;\n                        bool less = f16_lt_quiet(fs1, fs2) ||\n                            (f16_eq(fs1, fs2) && bits(fs1.v, 15));\n\n                        fd = less || isNaNF16UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF16UI(fs1.v) && isNaNF16UI(fs2.v))\n                            fd = f16(defaultNaNF16UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})
                      return Fmin_h(mach_inst)

                    elif _ROUND_MODE == 0x1:
# FPROp::fmax_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        float16_t fd;\n                        bool greater = f16_lt_quiet(fs2, fs1) ||\n                            (f16_eq(fs2, fs1) && bits(fs2.v, 15));\n\n                        fd = greater || isNaNF16UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF16UI(fs1.v) && isNaNF16UI(fs2.v))\n                            fd = f16(defaultNaNF16UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})
                      return Fmax_h(mach_inst)

                    elif _ROUND_MODE == 0x3:
# FPROp::fminm_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        bool less = f16_lt_quiet(fs1, fs2) ||\n                                    (f16_eq(fs2, fs1) && (fs1.v & F16_SIGN));\n                        if (isNaNF16UI(fs1.v) || isNaNF16UI(fs2.v)) {\n                            Fd_bits = freg(f16(defaultNaNF16UI)).v;\n                        }\n                        else {\n                            Fd_bits = less ? fs1.v : fs2.v;\n                        }\n                        ', 'FloatCmpOp'],{})
                      return Fminm_h(mach_inst)

                    elif _ROUND_MODE == 0x4:
# FPROp::fmaxm_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        bool greater = f16_lt_quiet(fs2, fs1) ||\n                                    (f16_eq(fs2, fs1) && (fs2.v & F16_SIGN));\n                        if (isNaNF16UI(fs1.v) || isNaNF16UI(fs2.v))\n                            Fd_bits = freg(f16(defaultNaNF16UI)).v;\n                        else\n                            Fd_bits = greater ? fs1.v : fs2.v;\n                        ', 'FloatCmpOp'],{})
                      return Fmaxm_h(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x20:
                  _CONV_SGN = CONV_SGN(mach_inst)

                    if _CONV_SGN == 0x1:
# FPROp::fcvt_s_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_to_f32(f64(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Fcvt_s_d(mach_inst)

                    elif _CONV_SGN == 0x2:
# FPROp::fcvt_s_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_to_f32(f16(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Fcvt_s_h(mach_inst)

                    elif _CONV_SGN == 0x4:
# FPROp::fround_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_roundToInt(\n                            f32(freg(Fs1_bits)), rm, false));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Fround_s(mach_inst)

                    elif _CONV_SGN == 0x5:
# FPROp::froundnx_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_roundToInt(\n                            f32(freg(Fs1_bits)), rm, true));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Froundnx_s(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x21:
                  _CONV_SGN = CONV_SGN(mach_inst)

                    if _CONV_SGN == 0x0:
# FPROp::fcvt_d_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_to_f64(f32(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Fcvt_d_s(mach_inst)

                    elif _CONV_SGN == 0x2:
# FPROp::fcvt_d_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_to_f64(f16(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Fcvt_d_h(mach_inst)

                    elif _CONV_SGN == 0x4:
# FPROp::fround_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_roundToInt(\n                            f64(freg(Fs1_bits)), rm, false));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Fround_d(mach_inst)

                    elif _CONV_SGN == 0x5:
# FPROp::froundnx_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_roundToInt(\n                            f64(freg(Fs1_bits)), rm, true));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Froundnx_d(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x22:
                  _CONV_SGN = CONV_SGN(mach_inst)

                    if _CONV_SGN == 0x0:
# FPROp::fcvt_h_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_to_f16(f32(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Fcvt_h_s(mach_inst)

                    elif _CONV_SGN == 0x1:
# FPROp::fcvt_h_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_to_f16(f64(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Fcvt_h_d(mach_inst)

                    elif _CONV_SGN == 0x4:
# FPROp::fround_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_roundToInt(\n                            f16(freg(Fs1_bits)), rm, false));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Fround_h(mach_inst)

                    elif _CONV_SGN == 0x5:
# FPROp::froundnx_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_roundToInt(\n                            f16(freg(Fs1_bits)), rm, true));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Froundnx_h(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x2c:
# FPROp::fsqrt_s(['\n                    if (RS2 != 0) {\n                        return std::make_shared_IllegalInstFault(\n                                "source reg x1", mach_inst);\n                    }\n                    freg_t fd;\n                    RM_REQUIRED;\n                    fd = freg(f32_sqrt(f32(freg(Fs1_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatSqrtOp'],{})
                  return Fsqrt_s(mach_inst)

                elif _FUNCT7 == 0x2d:
# FPROp::fsqrt_d(['\n                    if (RS2 != 0) {\n                        return std::make_shared_IllegalInstFault(\n                                "source reg x1", mach_inst);\n                    }\n                    freg_t fd;\n                    RM_REQUIRED;\n                    fd = freg(f64_sqrt(f64(freg(Fs1_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatSqrtOp'],{})
                  return Fsqrt_d(mach_inst)

                elif _FUNCT7 == 0x2e:
# FPROp::fsqrt_h(['\n                    if (RS2 != 0) {\n                        return std::make_shared_IllegalInstFault(\n                                "source reg x1", mach_inst);\n                    }\n                    freg_t fd;\n                    RM_REQUIRED;\n                    fd = freg(f16_sqrt(f16(freg(Fs1_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatSqrtOp'],{})
                  return Fsqrt_h(mach_inst)

                elif _FUNCT7 == 0x50:
                  _ROUND_MODE = ROUND_MODE(mach_inst)

                    if _ROUND_MODE == 0x0:
# FPROp::fle_s(['\n                        Rd = f32_le(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Fle_s(mach_inst)

                    elif _ROUND_MODE == 0x1:
# FPROp::flt_s(['\n                        Rd = f32_lt(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Flt_s(mach_inst)

                    elif _ROUND_MODE == 0x2:
# FPROp::feq_s(['\n                        Rd = f32_eq(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Feq_s(mach_inst)

                    elif _ROUND_MODE == 0x4:
# FPROp::fleq_s(['\n                        Rd = f32_le_quiet(f32(freg(Fs1_bits)),\n                            f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Fleq_s(mach_inst)

                    elif _ROUND_MODE == 0x5:
# FPROp::fltq_s(['\n                        Rd = f32_lt_quiet(f32(freg(Fs1_bits)),\n                            f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Fltq_s(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x51:
                  _ROUND_MODE = ROUND_MODE(mach_inst)

                    if _ROUND_MODE == 0x0:
# FPROp::fle_d(['\n                        Rd = f64_le(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Fle_d(mach_inst)

                    elif _ROUND_MODE == 0x1:
# FPROp::flt_d(['\n                        Rd = f64_lt(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Flt_d(mach_inst)

                    elif _ROUND_MODE == 0x2:
# FPROp::feq_d(['\n                        Rd = f64_eq(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Feq_d(mach_inst)

                    elif _ROUND_MODE == 0x4:
# FPROp::fleq_d(['\n                        Rd = f64_le_quiet(f64(freg(Fs1_bits)),\n                            f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Fleq_d(mach_inst)

                    elif _ROUND_MODE == 0x5:
# FPROp::fltq_d(['\n                        Rd = f64_lt_quiet(f64(freg(Fs1_bits)),\n                            f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Fltq_d(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x52:
                  _ROUND_MODE = ROUND_MODE(mach_inst)

                    if _ROUND_MODE == 0x0:
# FPROp::fle_h(['\n                        Rd = f16_le(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Fle_h(mach_inst)

                    elif _ROUND_MODE == 0x1:
# FPROp::flt_h(['\n                        Rd = f16_lt(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Flt_h(mach_inst)

                    elif _ROUND_MODE == 0x2:
# FPROp::feq_h(['\n                        Rd = f16_eq(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Feq_h(mach_inst)

                    elif _ROUND_MODE == 0x4:
# FPROp::fleq_h(['\n                        Rd = f16_le_quiet(f16(freg(Fs1_bits)),\n                            f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Fleq_h(mach_inst)

                    elif _ROUND_MODE == 0x5:
# FPROp::fltq_h(['\n                        Rd = f16_lt_quiet(f16(freg(Fs1_bits)),\n                            f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
                      return Fltq_h(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x59:
                  _ROUND_MODE = ROUND_MODE(mach_inst)

                    if _ROUND_MODE == 0x0:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x0:
# FPROp::fmvp_d_x(['\n                            ui64_f64 ui;\n                            ui.ui = ((uint64_t)Rs2) << 32;\n                            ui.ui |= (uint32_t)Rs1;\n                            Fd_bits = freg(f64(ui.ui)).v;\n                        ', 'FloatCvtOp'],{})
                          return Fmvp_d_x(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x60:
                  _CONV_SGN = CONV_SGN(mach_inst)

                    if _CONV_SGN == 0x0:
# FPROp::fcvt_w_s(['\n                        RM_REQUIRED;\n                        Rd_sd = sext_32(f32_to_i32(f32(freg(Fs1_bits)), rm,\n                                                    true));\n                    ', 'FloatCvtOp'],{})
                      return Fcvt_w_s(mach_inst)

                    elif _CONV_SGN == 0x1:
# FPROp::fcvt_wu_s(['\n                        RM_REQUIRED;\n                        Rd = sext_32(f32_to_ui32(f32(freg(Fs1_bits)), rm,\n                                                  true));\n                    ', 'FloatCvtOp'],{})
                      return Fcvt_wu_s(mach_inst)

                    elif _CONV_SGN == 0x2:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
# FPROp::fcvt_l_s(['\n                            RM_REQUIRED;\n                            Rd_sd = f32_to_i64(f32(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
                          return Fcvt_l_s(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _CONV_SGN == 0x3:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
# FPROp::fcvt_lu_s(['\n                            RM_REQUIRED;\n                            Rd = f32_to_ui64(f32(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
                          return Fcvt_lu_s(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x61:
                  _CONV_SGN = CONV_SGN(mach_inst)

                    if _CONV_SGN == 0x0:
# FPROp::fcvt_w_d(['\n                        RM_REQUIRED;\n                        Rd_sd = sext_32(f64_to_i32(f64(freg(Fs1_bits)), rm,\n                                                    true));\n                    ', 'FloatCvtOp'],{})
                      return Fcvt_w_d(mach_inst)

                    elif _CONV_SGN == 0x1:
# FPROp::fcvt_wu_d(['\n                        RM_REQUIRED;\n                        Rd = sext_32(f64_to_ui32(f64(freg(Fs1_bits)), rm,\n                                                  true));\n                    ', 'FloatCvtOp'],{})
                      return Fcvt_wu_d(mach_inst)

                    elif _CONV_SGN == 0x2:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
# FPROp::fcvt_l_d(['\n                            RM_REQUIRED;\n                            Rd_sd = f64_to_i64(f64(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
                          return Fcvt_l_d(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _CONV_SGN == 0x3:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
# FPROp::fcvt_lu_d(['\n                            RM_REQUIRED;\n                            Rd = f64_to_ui64(f64(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
                          return Fcvt_lu_d(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _CONV_SGN == 0x8:
# FPROp::fcvtmod_w_d(['\n                        RM_REQUIRED;\n\n                        uint64_t a = f64(freg(Fs1_bits)).v;\n\n                        uint32_t sign = signF64UI(a);\n                        uint32_t exp  = expF64UI(a);\n                        uint64_t frac = fracF64UI(a);\n\n                        bool inexact = false;\n                        bool invalid = false;\n\n                        if (exp == 0) {\n                            inexact = (frac != 0);\n                            frac = 0;\n                        } else if (exp == 0x7ff) {\n                            \n                            invalid = true;\n                            frac = 0;\n                        } else {\n                            int true_exp = exp - 1023;\n                            int shift = true_exp - 52;\n\n                            \n                            frac |= 1ull << 52;\n\n                            \n                            if (shift >= 64) {\n                                \n                                frac = 0;\n                            } else  if ((shift >= 0) && (shift < 64)) {\n                                \n                                frac <<= shift;\n                            } else if ((shift > -64) && (shift < 0)) {\n                                \n                                inexact = (frac << (64 + shift)) != 0;\n                                frac >>= -shift;\n                            } else {\n                                \n                                frac = 0;\n                                inexact = true;\n                            }\n\n                            \n                            if (true_exp > 31 || frac\n                                > (sign ? 0x80000000ull : 0x7fffffff)) {\n                                \n                                invalid = true;\n                                inexact = false;  \n                            }\n\n                            \n                            if (sign) {\n                                frac = -frac;\n                            }\n                        }\n\n                        Rd = sext_32(frac);\n                        softfloat_exceptionFlags =\n                            (inexact ? softfloat_flag_inexact : 0) |\n                            (invalid ? softfloat_flag_invalid : 0);\n                    ', 'FloatCvtOp'],{})
                      return Fcvtmod_w_d(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x62:
                  _CONV_SGN = CONV_SGN(mach_inst)

                    if _CONV_SGN == 0x0:
# FPROp::fcvt_w_h(['\n                        RM_REQUIRED;\n                        Rd_sd = sext_32(f16_to_i32(f16(freg(Fs1_bits)), rm,\n                                                    true));\n                    ', 'FloatCvtOp'],{})
                      return Fcvt_w_h(mach_inst)

                    elif _CONV_SGN == 0x1:
# FPROp::fcvt_wu_h(['\n                        RM_REQUIRED;\n                        Rd = sext_32(f16_to_ui32(f16(freg(Fs1_bits)), rm,\n                                                  true));\n                    ', 'FloatCvtOp'],{})
                      return Fcvt_wu_h(mach_inst)

                    elif _CONV_SGN == 0x2:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
# FPROp::fcvt_l_h(['\n                            RM_REQUIRED;\n                            Rd_sd = f16_to_i64(f16(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
                          return Fcvt_l_h(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _CONV_SGN == 0x3:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
# FPROp::fcvt_lu_h(['\n                            RM_REQUIRED;\n                            Rd = f16_to_ui64(f16(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
                          return Fcvt_lu_h(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x68:
                  _CONV_SGN = CONV_SGN(mach_inst)

                    if _CONV_SGN == 0x0:
# FPROp::fcvt_s_w(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(i32_to_f32(Rs1_sw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
                      return Fcvt_s_w(mach_inst)

                    elif _CONV_SGN == 0x1:
# FPROp::fcvt_s_wu(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(ui32_to_f32(Rs1_uw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
                      return Fcvt_s_wu(mach_inst)

                    elif _CONV_SGN == 0x2:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
# FPROp::fcvt_s_l(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(i64_to_f32(Rs1_ud));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
                          return Fcvt_s_l(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _CONV_SGN == 0x3:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
# FPROp::fcvt_s_lu(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(ui64_to_f32(Rs1));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
                          return Fcvt_s_lu(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x69:
                  _CONV_SGN = CONV_SGN(mach_inst)

                    if _CONV_SGN == 0x0:
# FPROp::fcvt_d_w(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(i32_to_f64(Rs1_sw));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Fcvt_d_w(mach_inst)

                    elif _CONV_SGN == 0x1:
# FPROp::fcvt_d_wu(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(ui32_to_f64(Rs1_uw));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Fcvt_d_wu(mach_inst)

                    elif _CONV_SGN == 0x2:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
# FPROp::fcvt_d_l(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(i64_to_f64(Rs1_sd));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
                          return Fcvt_d_l(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _CONV_SGN == 0x3:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
# FPROp::fcvt_d_lu(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(ui64_to_f64(Rs1));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
                          return Fcvt_d_lu(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x6a:
                  _CONV_SGN = CONV_SGN(mach_inst)

                    if _CONV_SGN == 0x0:
# FPROp::fcvt_h_w(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(i32_to_f16((int32_t)Rs1_sw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
                      return Fcvt_h_w(mach_inst)

                    elif _CONV_SGN == 0x1:
# FPROp::fcvt_h_wu(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(ui32_to_f16((uint32_t)Rs1_uw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
                      return Fcvt_h_wu(mach_inst)

                    elif _CONV_SGN == 0x2:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
# FPROp::fcvt_h_l(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(i64_to_f16(Rs1_ud));\n                            Fd_bits = fd.v;\n                            ', 'FloatCvtOp'],{})
                          return Fcvt_h_l(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _CONV_SGN == 0x3:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
# FPROp::fcvt_h_lu(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(ui64_to_f16(Rs1));\n                            Fd_bits = fd.v;\n                            ', 'FloatCvtOp'],{})
                          return Fcvt_h_lu(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x70:
                  _ROUND_MODE = ROUND_MODE(mach_inst)

                    if _ROUND_MODE == 0x0:
# FPROp::fmv_x_w(['\n                        uint64_t result = (uint32_t)Fs1_bits;\n                        if ((result&0x80000000) != 0) {\n                            result |= (0xFFFFFFFFULL << 32);\n                        }\n                        Rd = result;\n                    ', 'FloatCvtOp'],{})
                      return Fmv_x_w(mach_inst)

                    elif _ROUND_MODE == 0x1:
# FPROp::fclass_s(['\n                        Rd = rvSext(f32_classify(f32(freg(Fs1_bits))));\n                    ', 'FloatMiscOp'],{})
                      return Fclass_s(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x71:
                  _ROUND_MODE = ROUND_MODE(mach_inst)

                    if _ROUND_MODE == 0x0:
                      _RS2 = RS2(mach_inst)

                        if _RS2 == 0x0:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
# FPROp::fmv_x_d(['\n                                Rd = freg(Fs1_bits).v;\n                            ', 'FloatCvtOp'],{})
                              return Fmv_x_d(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _RS2 == 0x1:
                          _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x0:
# FPROp::fmvh_x_d(['\n                                ui64_f64 ui;\n                                ui.f = f64(freg(Fs1_bits));\n                                Rd = sext_32(ui.ui >> 32);\n                            ', 'FloatCvtOp'],{})
                              return Fmvh_x_d(mach_inst)

                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _ROUND_MODE == 0x1:
# FPROp::fclass_d(['\n                        Rd = f64_classify(f64(freg(Fs1_bits)));\n                    ', 'FloatMiscOp'],{})
                      return Fclass_d(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x72:
                  _ROUND_MODE = ROUND_MODE(mach_inst)

                    if _ROUND_MODE == 0x0:
# FPROp::fmv_x_h(['\n                        uint64_t result = (uint16_t)Fs1_bits;\n                        if ((result&0x8000) != 0) {\n                            result |= (0xFFFFFFFFFFFFULL << 16);\n                        }\n                        Rd = result;\n                    ', 'FloatCvtOp'],{})
                      return Fmv_x_h(mach_inst)

                    elif _ROUND_MODE == 0x1:
# FPROp::fclass_h(['\n                        Rd = f16_classify(f16(freg(Fs1_bits)));\n                    ', 'FloatMiscOp'],{})
                      return Fclass_h(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x78:
                  _ROUND_MODE = ROUND_MODE(mach_inst)

                    if _ROUND_MODE == 0x0:
                      _CONV_SGN = CONV_SGN(mach_inst)

                        if _CONV_SGN == 0x0:
# FPROp::fmv_w_x(['\n                            freg_t fd;\n                            fd = freg(f32(Rs1_uw));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
                          return Fmv_w_x(mach_inst)

                        elif _CONV_SGN == 0x1:
# FPROp::fli_s(['\n                            static const uint32_t imm[32] = {\n                                [0b00000] = 0xbf800000,  \n                                [0b00001] = 0x00800000,  \n                                [0b00010] = 0x37800000,  \n                                [0b00011] = 0x38000000,  \n                                [0b00100] = 0x3b800000,  \n                                [0b00101] = 0x3c000000,  \n                                [0b00110] = 0x3d800000,  \n                                [0b00111] = 0x3e000000,  \n                                [0b01000] = 0x3e800000,  \n                                [0b01001] = 0x3ea00000,  \n                                [0b01010] = 0x3ec00000,  \n                                [0b01011] = 0x3ee00000,  \n                                [0b01100] = 0x3f000000,  \n                                [0b01101] = 0x3f200000,  \n                                [0b01110] = 0x3f400000,  \n                                [0b01111] = 0x3f600000,  \n                                [0b10000] = 0x3f800000,  \n                                [0b10001] = 0x3fa00000,  \n                                [0b10010] = 0x3fc00000,  \n                                [0b10011] = 0x3fe00000,  \n                                [0b10100] = 0x40000000,  \n                                [0b10101] = 0x40200000,  \n                                [0b10110] = 0x40400000,  \n                                [0b10111] = 0x40800000,  \n                                [0b11000] = 0x41000000,  \n                                [0b11001] = 0x41800000,  \n                                [0b11010] = 0x43000000,  \n                                [0b11011] = 0x43800000,  \n                                [0b11100] = 0x47000000,  \n                                [0b11101] = 0x47800000,  \n                                [0b11110] = 0x7f800000,  \n                                [0b11111] = defaultNaNF32UI\n                            };\n                            freg_t fd;\n                            fd = freg(f32(imm[RS1]));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
                          return Fli_s(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x79:
                  _CONV_SGN = CONV_SGN(mach_inst)

                    if _CONV_SGN == 0x0:
                      _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
# FPROp::fmv_d_x(['\n                            freg_t fd;\n                            fd = freg(f64(Rs1));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
                          return Fmv_d_x(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _CONV_SGN == 0x1:
# FPROp::fli_d(['\n                        static const uint64_t imm[32] = {\n                            [0b00000] = 0xbff0000000000000ull,  \n                            [0b00001] = 0x0010000000000000ull,  \n                            [0b00010] = 0x3ef0000000000000ull,  \n                            [0b00011] = 0x3f00000000000000ull,  \n                            [0b00100] = 0x3f70000000000000ull,  \n                            [0b00101] = 0x3f80000000000000ull,  \n                            [0b00110] = 0x3fb0000000000000ull,  \n                            [0b00111] = 0x3fc0000000000000ull,  \n                            [0b01000] = 0x3fd0000000000000ull,  \n                            [0b01001] = 0x3fd4000000000000ull,  \n                            [0b01010] = 0x3fd8000000000000ull,  \n                            [0b01011] = 0x3fdc000000000000ull,  \n                            [0b01100] = 0x3fe0000000000000ull,  \n                            [0b01101] = 0x3fe4000000000000ull,  \n                            [0b01110] = 0x3fe8000000000000ull,  \n                            [0b01111] = 0x3fec000000000000ull,  \n                            [0b10000] = 0x3ff0000000000000ull,  \n                            [0b10001] = 0x3ff4000000000000ull,  \n                            [0b10010] = 0x3ff8000000000000ull,  \n                            [0b10011] = 0x3ffc000000000000ull,  \n                            [0b10100] = 0x4000000000000000ull,  \n                            [0b10101] = 0x4004000000000000ull,  \n                            [0b10110] = 0x4008000000000000ull,  \n                            [0b10111] = 0x4010000000000000ull,  \n                            [0b11000] = 0x4020000000000000ull,  \n                            [0b11001] = 0x4030000000000000ull,  \n                            [0b11010] = 0x4060000000000000ull,  \n                            [0b11011] = 0x4070000000000000ull,  \n                            [0b11100] = 0x40e0000000000000ull,  \n                            [0b11101] = 0x40f0000000000000ull,  \n                            [0b11110] = 0x7ff0000000000000ull,  \n                            [0b11111] = defaultNaNF64UI\n                        };\n                        freg_t fd;\n                        fd = freg(f64(imm[RS1]));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Fli_d(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT7 == 0x7a:
                  _CONV_SGN = CONV_SGN(mach_inst)

                    if _CONV_SGN == 0x0:
# FPROp::fmv_h_x(['\n                        freg_t fd;\n                        fd = freg(f16(Rs1_uh));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Fmv_h_x(mach_inst)

                    elif _CONV_SGN == 0x1:
# FPROp::fli_h(['\n                        static const uint16_t imm[32] = {\n                            [0b00000] = 0xbc00,  \n                            [0b00001] = 0x0400,  \n                            [0b00010] = 0x0100,  \n                            [0b00011] = 0x0200,  \n                            [0b00100] = 0x1c00,  \n                            [0b00101] = 0x2000,  \n                            [0b00110] = 0x2c00,  \n                            [0b00111] = 0x3000,  \n                            [0b01000] = 0x3400,  \n                            [0b01001] = 0x3500,  \n                            [0b01010] = 0x3600,  \n                            [0b01011] = 0x3700,  \n                            [0b01100] = 0x3800,  \n                            [0b01101] = 0x3900,  \n                            [0b01110] = 0x3a00,  \n                            [0b01111] = 0x3b00,  \n                            [0b10000] = 0x3c00,  \n                            [0b10001] = 0x3d00,  \n                            [0b10010] = 0x3e00,  \n                            [0b10011] = 0x3f00,  \n                            [0b10100] = 0x4000,  \n                            [0b10101] = 0x4100,  \n                            [0b10110] = 0x4200,  \n                            [0b10111] = 0x4400,  \n                            [0b11000] = 0x4800,  \n                            [0b11001] = 0x4c00,  \n                            [0b11010] = 0x5800,  \n                            [0b11011] = 0x5c00,  \n                            [0b11100] = 0x7800,  \n                            [0b11101] = 0x7c00,  \n                            [0b11110] = 0x7c00,  \n                            [0b11111] = defaultNaNF16UI\n                        };\n                        freg_t fd;\n                        fd = freg(f16(imm[RS1]));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
                      return Fli_h(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x15:
              _FUNCT3 = FUNCT3(mach_inst)

                if _FUNCT3 == 0x0:
                  _VFUNCT6 = VFUNCT6(mach_inst)

                    if _VFUNCT6 == 0x0:
# VectorIntFormat::vadd_vv(['\n                        Vd_vu[i] = Vs2_vu[i] + Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x1:
# VectorIntFormat::vandn_vv(['\n                        Vd_vu[i] = Vs2_vu[i] & (~Vs1_vu[i]);\n                    ', 'OPIVV', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0x2:
# VectorIntFormat::vsub_vv(['\n                        Vd_vu[i] = Vs2_vu[i] - Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x4:
# VectorIntFormat::vminu_vv(['\n                        Vd_vu[i] = Vs2_vu[i] < Vs1_vu[i] ?\n                                Vs2_vu[i] : Vs1_vu[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x5:
# VectorIntFormat::vmin_vv(['\n                        Vd_vi[i] = Vs2_vi[i] < Vs1_vi[i] ?\n                                Vs2_vi[i] : Vs1_vi[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x6:
# VectorIntFormat::vmaxu_vv(['\n                        Vd_vu[i] = Vs2_vu[i] > Vs1_vu[i] ?\n                                Vs2_vu[i] : Vs1_vu[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x7:
# VectorIntFormat::vmax_vv(['\n                        Vd_vi[i] = Vs2_vi[i] > Vs1_vi[i] ?\n                                Vs2_vi[i] : Vs1_vi[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x9:
# VectorIntFormat::vand_vv(['\n                        Vd_vu[i] = Vs2_vu[i] & Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0xa:
# VectorIntFormat::vor_vv(['\n                        Vd_vu[i] = Vs2_vu[i] | Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0xb:
# VectorIntFormat::vxor_vv(['\n                        Vd_vu[i] = Vs2_vu[i] ^ Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0xc:
# VectorGatherFormat::vrgather_vv((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint64_t idx = Vs1_vu[i]\n                                - vs2_elems * vs2_idx;\n                            if (Vs1_vu[i] >= vlmax)\n                                Vd_vu[i] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVV', 'SimdMiscOp'], {}))


                    elif _VFUNCT6 == 0xe:
# VectorGatherFormat::vrgatherei16_vv((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint32_t idx = Vs1_uh[i + vs1_bias]\n                                - vs2_elems * vs2_idx;\n                            if (Vs1_uh[i + vs1_bias] >= vlmax)\n                                Vd_vu[i + vd_bias] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i + vd_bias] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVV', 'SimdMiscOp'], {}))


                    elif _VFUNCT6 == 0x10:
                      _VM = VM(mach_inst)

                        if _VM == 0x0:
# VectorIntFormat::vadc_vvm(['\n                            Vd_vi[i] = Vs2_vi[i] + Vs1_vi[i]\n                                    + elem_mask(v0, ei);\n                        ', 'OPIVV', 'SimdAddOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x12:
                      _VM = VM(mach_inst)

                        if _VM == 0x0:
# VectorIntFormat::vsbc_vvm(['\n                            Vd_vi[i] = Vs2_vi[i] - Vs1_vi[i]\n                                    - elem_mask(v0, ei);\n                        ', 'OPIVV', 'SimdAddOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x14:
# VectorIntFormat::vror_vv(['\n                        Vd_vu[i] =   (Vs2_vu[i] >> (Vs1_vu[i] & (sew - 1)))\n                                   | (Vs2_vu[i] <<\n                                        ((sew - Vs1_vu[i]) & (sew - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x15:
# VectorIntFormat::vrol_vv(['\n                        Vd_vu[i] =   (Vs2_vu[i] << (Vs1_vu[i] & (sew - 1)))\n                                   | (Vs2_vu[i] >>\n                                        ((sew - Vs1_vu[i]) & (sew - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x17:
                      _VM = VM(mach_inst)

                        if _VM == 0x0:
# VectorIntFormat::vmerge_vvm(['\n                            Vd_vu[i] = elem_mask(v0, ei)\n                                    ? Vs1_vu[i]\n                                    : Vs2_vu[i];\n                        ', 'OPIVV', 'SimdMiscOp'],{})


                        elif _VM == 0x1:
                          _VS2 = VS2(mach_inst)

                            if _VS2 == 0x0:
# VectorIntFormat::vmv_v_v(['\n                                Vd_vu[i] = Vs1_vu[i];\n                            ', 'OPIVV', 'SimdMiscOp'],{})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x20:
# VectorIntVxsatFormat::vsaddu_vv(['\n                        Vd_vu[i] = sat_addu_vu(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x21:
# VectorIntVxsatFormat::vsadd_vv(['\n                        Vd_vu[i] = sat_add_vi(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x22:
# VectorIntVxsatFormat::vssubu_vv(['\n                        Vd_vu[i] = sat_subu_vu(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x23:
# VectorIntVxsatFormat::vssub_vv(['\n                        Vd_vu[i] = sat_sub_vi(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x27:
# VectorIntVxsatFormat::vsmul_vv(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        bool overflow = Vs1_vi[i] == Vs2_vi[i] &&\n                                        Vs1_vi[i] == min;\n                        __int128_t result = (__int128_t)Vs1_vi[i] *\n                                            (__int128_t)Vs2_vi[i];\n                        result = int_rounding___int128_t(\n                            result, 0 , sew - 1);\n                        result = result >> (sew - 1);\n                        if (overflow) {\n                            result = max;\n                            *vxsatptr = true;\n                        }\n\n                        Vd_vi[i] = (vi)result;\n                    ', 'OPIVV', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x25:
# VectorIntFormat::vsll_vv(['\n                        Vd_vu[i] = Vs2_vu[i] << (Vs1_vu[i] & (sew - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x28:
# VectorIntFormat::vsrl_vv(['\n                        Vd_vu[i] = Vs2_vu[i] >> (Vs1_vu[i] & (sew - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x29:
# VectorIntFormat::vsra_vv(['\n                        Vd_vi[i] = Vs2_vi[i] >> (Vs1_vu[i] & (sew - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x2a:
# VectorIntFormat::vssrl_vv(['\n                        int sh = Vs1_vu[i] & (sew - 1);\n                        __uint128_t val = Vs2_vu[i];\n\n                        val = int_rounding___uint128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vu[i] = val >> sh;\n                    ', 'OPIVV', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x2b:
# VectorIntFormat::vssra_vv(['\n                        int sh = Vs1_vi[i] & (sew - 1);\n                        __int128_t val = Vs2_vi[i];\n\n                        val = int_rounding___int128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vi[i] = val >> sh;\n                    ', 'OPIVV', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x30:
# VectorReduceIntWideningFormat::vwredsumu_vs(['\n                        Vd_vwu[0] = reduce_loop(std::plus_vwu(),\n                            Vs1_vwu, Vs2_vu);\n                    ', 'OPIVV', 'SimdReduceAddOp'],{})


                    elif _VFUNCT6 == 0x31:
# VectorReduceIntWideningFormat::vwredsum_vs(['\n                        Vd_vwu[0] = reduce_loop(std::plus_vwi(),\n                            Vs1_vwi, Vs2_vi);\n                    ', 'OPIVV', 'SimdReduceAddOp'],{})


                    elif _VFUNCT6 == 0x11:
                      _VM = VM(mach_inst)

                        if _VM == 0x0:
# VectorIntMaskFormat::vmadc_vvm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vu[i], Vs1_vu[i],\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVV', 'SimdAddOp'],{})


                        elif _VM == 0x1:
# VectorIntMaskFormat::vmadc_vv(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vu[i], Vs1_vu[i]));\n                        ', 'OPIVV', 'SimdAddOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x13:
                      _VM = VM(mach_inst)

                        if _VM == 0x0:
# VectorIntMaskFormat::vmsbc_vvm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Vs1_vi[i],\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVV', 'SimdAddOp'],{})


                        elif _VM == 0x1:
# VectorIntMaskFormat::vmsbc_vv(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Vs1_vi[i]));\n                        ', 'OPIVV', 'SimdAddOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x18:
# VectorIntMaskFormat::vmseq_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] == Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x19:
# VectorIntMaskFormat::vmsne_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] != Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x1a:
# VectorIntMaskFormat::vmsltu_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] < Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x1b:
# VectorIntMaskFormat::vmslt_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] < Vs1_vi[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x1c:
# VectorIntMaskFormat::vmsleu_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] <= Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x1d:
# VectorIntMaskFormat::vmsle_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] <= Vs1_vi[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x2c:
# VectorIntNarrowingFormat::vnsrl_wv(['\n                        Vd_vu[i + offset] = (vu)(Vs2_vwu[i] >>\n                            ((vwu)Vs1_vu[i + offset] & (sew * 2 - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x2d:
# VectorIntNarrowingFormat::vnsra_wv(['\n                        Vd_vi[i + offset] = (vi)(Vs2_vwi[i] >>\n                            ((vwu)Vs1_vu[i + offset] & (sew * 2 - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x2e:
# VectorIntNarrowingFormat::vnclipu_wv(['\n                        vu max = std::numeric_limits_vu::max();\n                        uint64_t sign_mask =\n                            std::numeric_limits_uint64_t::max() << sew;\n                        __uint128_t res = Vs2_vwu[i];\n                        unsigned shift = Vs1_vu[i + offset] & ((sew * 2) - 1);\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res & sign_mask) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vu[i + offset] = (vu)res;\n                    ', 'OPIVV', 'SimdCvtOp'],{})


                    elif _VFUNCT6 == 0x2f:
# VectorIntNarrowingFormat::vnclip_wv(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        __int128_t res = Vs2_vwi[i];\n                        unsigned shift = Vs1_vi[i + offset] & ((sew * 2) - 1);\n\n                        res = int_rounding___int128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res < min) {\n                            res = min;\n                            // TODO: vxsat\n                        } else if (res > max) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vi[i + offset] = (vi)res;\n                    ', 'OPIVV', 'SimdCvtOp'],{})


                    elif _VFUNCT6 == 0x35:
# VectorIntWideningFormat::vwsll_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) <<\n                            (vwu(Vs1_vu[i + offset]) & ((vwu(sew) << 1) - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x1:
                  _VFUNCT6 = VFUNCT6(mach_inst)

                    if _VFUNCT6 == 0x0:
# VectorFloatFormat::vfadd_vv((['\n                    auto fd = fadd_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatAddOp'], {}))


                    elif _VFUNCT6 == 0x1:
# VectorReduceFloatFormat::vfredusum_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fadd_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceAddOp'], {}))


                    elif _VFUNCT6 == 0x2:
# VectorFloatFormat::vfsub_vv((['\n                    auto fd = fsub_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatAddOp'], {}))


                    elif _VFUNCT6 == 0x3:
# VectorReduceFloatFormat::vfredosum_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fadd_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceAddOp', 'IsSerializeAfter'], {}))


                    elif _VFUNCT6 == 0x4:
# VectorFloatFormat::vfmin_vv((['\n                    auto fd = fmin_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatCmpOp'], {}))


                    elif _VFUNCT6 == 0x5:
# VectorReduceFloatFormat::vfredmin_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fmin_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceCmpOp'], {}))


                    elif _VFUNCT6 == 0x6:
# VectorFloatFormat::vfmax_vv((['\n                    auto fd = fmax_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatCmpOp'], {}))


                    elif _VFUNCT6 == 0x7:
# VectorReduceFloatFormat::vfredmax_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fmax_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceCmpOp'], {}))


                    elif _VFUNCT6 == 0x8:
# VectorFloatFormat::vfsgnj_vv((['\n                    Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                         ftype_et(Vs1_vu[i]),\n                                         false, false).v;\n                ', 'OPFVV', 'SimdFloatCvtOp'], {}))


                    elif _VFUNCT6 == 0x9:
# VectorFloatFormat::vfsgnjn_vv((['\n                    Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                         ftype_et(Vs1_vu[i]),\n                                         true, false).v;\n                ', 'OPFVV', 'SimdFloatCvtOp'], {}))


                    elif _VFUNCT6 == 0xa:
# VectorFloatFormat::vfsgnjx_vv((['\n                    Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                         ftype_et(Vs1_vu[i]),\n                                         false, true).v;\n                ', 'OPFVV', 'SimdFloatCvtOp'], {}))


                    elif _VFUNCT6 == 0x10:
                      _VS1 = VS1(mach_inst)

                        if _VS1 == 0x0:
                          _VM = VM(mach_inst)

                            if _VM == 0x1:
# VectorNonSplitFormat::vfmv_f_s((['\n                            freg_t fd = freg(ftype_et(Vs2_vu[0]));\n                            Fd_bits = fd.v;\n                        ', 'OPFVV', 'SimdMiscOp'], {}))


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x12:
                      _VS1 = VS1(mach_inst)

                        if _VS1 == 0x0:
# VectorFloatCvtFormat::vfcvt_xu_f_v(['\n                            Vd_vu[i] = f_to_ui_et(ftype_et(Vs2_vu[i]),\n                                                   softfloat_roundingMode);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x1:
# VectorFloatCvtFormat::vfcvt_x_f_v(['\n                            Vd_vu[i] = f_to_i_et(ftype_et(Vs2_vu[i]),\n                                                  softfloat_roundingMode);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x2:
# VectorFloatCvtFormat::vfcvt_f_xu_v(['\n                            auto fd = ui_to_f_et(Vs2_vu[i]);\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x3:
# VectorFloatCvtFormat::vfcvt_f_x_v(['\n                            auto fd = i_to_f_et(Vs2_vu[i]);\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x6:
# VectorFloatCvtFormat::vfcvt_rtz_xu_f_v(['\n                            Vd_vu[i] = f_to_ui_et(ftype_et(Vs2_vu[i]),\n                                                   softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x7:
# VectorFloatCvtFormat::vfcvt_rtz_x_f_v(['\n                            Vd_vu[i] = f_to_i_et(ftype_et(Vs2_vu[i]),\n                                                  softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x8:
# VectorFloatWideningCvtFormat::vfwcvt_xu_f_v(['\n                            Vd_vwu[i] = f_to_wui_et(\n                                ftype_et(Vs2_vu[i + offset]),\n                                softfloat_roundingMode);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x9:
# VectorFloatWideningCvtFormat::vfwcvt_x_f_v(['\n                            Vd_vwu[i] = f_to_wi_et(\n                                ftype_et(Vs2_vu[i + offset]),\n                                softfloat_roundingMode);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0xa:
# VectorFloatWideningCvtFormat::vfwcvt_f_xu_v(['\n                            auto fd = ui_to_wf_vu(Vs2_vu[i + offset]);\n                            Vd_vwu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0xb:
# VectorFloatWideningCvtFormat::vfwcvt_f_x_v(['\n                            auto fd = i_to_wf_vu(Vs2_vu[i + offset]);\n                            Vd_vwu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0xc:
# VectorFloatWideningCvtFormat::vfwcvt_f_f_v(['\n                            auto fd = f_to_wf_et(\n                                ftype_et(Vs2_vu[i + offset]));\n                            Vd_vwu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0xe:
# VectorFloatWideningCvtFormat::vfwcvt_rtz_xu_f_v(['\n                            Vd_vwu[i] = f_to_wui_et(\n                                ftype_et(Vs2_vu[i + offset]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0xf:
# VectorFloatWideningCvtFormat::vfwcvt_rtz_x_f_v(['\n                            Vd_vwu[i] = f_to_wi_et(\n                                ftype_et(Vs2_vu[i + offset]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x10:
# VectorFloatNarrowingCvtFormat::vfncvt_xu_f_w(['\n                            Vd_vu[i + offset] = f_to_nui_vu(\n                                ftype_ewt(Vs2_vwu[i]),\n                                softfloat_roundingMode);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x11:
# VectorFloatNarrowingCvtFormat::vfncvt_x_f_w(['\n                            Vd_vu[i + offset] = f_to_ni_vu(\n                                ftype_ewt(Vs2_vwu[i]),\n                                softfloat_roundingMode);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x12:
# VectorFloatNarrowingCvtFormat::vfncvt_f_xu_w(['\n                            auto fd = ui_to_nf_et(Vs2_vwu[i]);\n                            Vd_vu[i + offset] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x13:
# VectorFloatNarrowingCvtFormat::vfncvt_f_x_w(['\n                            auto fd = i_to_nf_et(Vs2_vwu[i]);\n                            Vd_vu[i + offset] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x14:
# VectorFloatNarrowingCvtFormat::vfncvt_f_f_w(['\n                            auto fd = f_to_nf_et(ftype_ewt(Vs2_vwu[i]));\n                            Vd_vu[i + offset] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x15:
# VectorFloatNarrowingCvtFormat::vfncvt_rod_f_f_w(['\n                            softfloat_roundingMode = softfloat_round_odd;\n                            auto fd = f_to_nf_et(ftype_ewt(Vs2_vwu[i]));\n                            Vd_vu[i + offset] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x16:
# VectorFloatNarrowingCvtFormat::vfncvt_rtz_xu_f_w(['\n                            Vd_vu[i + offset] = f_to_nui_vu(\n                                ftype_ewt(Vs2_vwu[i]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                        elif _VS1 == 0x17:
# VectorFloatNarrowingCvtFormat::vfncvt_rtz_x_f_w(['\n                            Vd_vu[i + offset] = f_to_ni_vu(\n                                ftype_ewt(Vs2_vwu[i]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x13:
                      _VS1 = VS1(mach_inst)

                        if _VS1 == 0x0:
# VectorFloatCvtFormat::vfsqrt_v(['\n                            auto fd = fsqrt_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatSqrtOp'],{})


                        elif _VS1 == 0x4:
# VectorFloatCvtFormat::vfrsqrt7_v(['\n                            auto fd = frsqrte7_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatSqrtOp'],{})


                        elif _VS1 == 0x5:
# VectorFloatCvtFormat::vfrec7_v(['\n                            auto fd = frecip7_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatDivOp'],{})


                        elif _VS1 == 0x10:
# VectorFloatCvtFormat::vfclass_v(['\n                            auto fd = fclassify_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdMiscOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x18:
# VectorFloatMaskFormat::vmfeq_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            feq_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


                    elif _VFUNCT6 == 0x19:
# VectorFloatMaskFormat::vmfle_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            fle_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


                    elif _VFUNCT6 == 0x1b:
# VectorFloatMaskFormat::vmflt_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            flt_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


                    elif _VFUNCT6 == 0x1c:
# VectorFloatMaskFormat::vmfne_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            !feq_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


                    elif _VFUNCT6 == 0x20:
# VectorFloatFormat::vfdiv_vv(['\n                        auto fd = fdiv_et(ftype_et(Vs2_vu[i]),\n                                           ftype_et(Vs1_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatDivOp'],{})


                    elif _VFUNCT6 == 0x24:
# VectorFloatFormat::vfmul_vv(['\n                        auto fd = fmul_et(ftype_et(Vs2_vu[i]),\n                                           ftype_et(Vs1_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultOp'],{})


                    elif _VFUNCT6 == 0x28:
# VectorFloatFormat::vfmadd_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x29:
# VectorFloatFormat::vfnmadd_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_et(Vs1_vu[i]),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x2a:
# VectorFloatFormat::vfmsub_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_et(Vs1_vu[i]),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x2b:
# VectorFloatFormat::vfnmsub_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x2c:
# VectorFloatFormat::vfmacc_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]),\n                                            ftype_et(Vs3_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x2d:
# VectorFloatFormat::vfnmacc_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs1_vu[i])),\n                                            ftype_et(Vs2_vu[i]),\n                                            fneg(ftype_et(Vs3_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x2e:
# VectorFloatFormat::vfmsac_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]),\n                                            fneg(ftype_et(Vs3_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x2f:
# VectorFloatFormat::vfnmsac_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs1_vu[i])),\n                                            ftype_et(Vs2_vu[i]),\n                                            ftype_et(Vs3_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x31:
# VectorReduceFloatWideningFormat::vfwredusum_vs((['\n                        Vd_vwu[0] = reduce_loop(\n                            [](const vwu& src1, const vu& src2) {\n                                return fadd_ewt(\n                                    ftype_ewt(src1),\n                                    f_to_wf_et(ftype_et(src2))\n                                );\n                            }, Vs1_vwu, Vs2_vu);\n                    ', 'OPFVV', 'SimdFloatReduceAddOp'], {}))


                    elif _VFUNCT6 == 0x33:
# VectorReduceFloatWideningFormat::vfwredosum_vs((['\n                        Vd_vwu[0] = reduce_loop(\n                            [](const vwu& src1, const vu& src2) {\n                                return fadd_ewt(\n                                    ftype_ewt(src1),\n                                    f_to_wf_et(ftype_et(src2))\n                                );\n                            }, Vs1_vwu, Vs2_vu);\n                    ', 'OPFVV', 'SimdFloatReduceAddOp', 'IsSerializeAfter'], {}))


                    elif _VFUNCT6 == 0x30:
# VectorFloatWideningFormat::vfwadd_vv(['\n                        auto fd = fadd_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


                    elif _VFUNCT6 == 0x32:
# VectorFloatWideningFormat::vfwsub_vv(['\n                        auto fd = fsub_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


                    elif _VFUNCT6 == 0x34:
# VectorFloatWideningFormat::vfwadd_wv(['\n                        auto fd = fadd_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


                    elif _VFUNCT6 == 0x36:
# VectorFloatWideningFormat::vfwsub_wv(['\n                        auto fd = fsub_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


                    elif _VFUNCT6 == 0x38:
# VectorFloatWideningFormat::vfwmul_vv(['\n                        auto fd = fmul_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultOp'],{})


                    elif _VFUNCT6 == 0x3c:
# VectorFloatWideningFormat::vfwmacc_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_et(Vs1_vu[i + offset])),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x3d:
# VectorFloatWideningFormat::vfwnmacc_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_et(Vs1_vu[i + offset]))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x3e:
# VectorFloatWideningFormat::vfwmsac_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_et(Vs1_vu[i + offset])),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x3f:
# VectorFloatWideningFormat::vfwnmsac_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_et(Vs1_vu[i + offset]))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x2:
                  _VFUNCT6 = VFUNCT6(mach_inst)

                    if _VFUNCT6 == 0x0:
# VectorReduceIntFormat::vredsum_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::plus_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAddOp'],{})


                    elif _VFUNCT6 == 0x1:
# VectorReduceIntFormat::vredand_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::bit_and_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAluOp'],{})


                    elif _VFUNCT6 == 0x2:
# VectorReduceIntFormat::vredor_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::bit_or_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAluOp'],{})


                    elif _VFUNCT6 == 0x3:
# VectorReduceIntFormat::vredxor_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::bit_xor_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAluOp'],{})


                    elif _VFUNCT6 == 0x4:
# VectorReduceIntFormat::vredminu_vs(['\n                        Vd_vu[0] =\n                            reduce_loop([](const vu& src1, const vu& src2) {\n                                return std::min_vu(src1, src2);\n                            }, Vs1_vu, Vs2_vu);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


                    elif _VFUNCT6 == 0x5:
# VectorReduceIntFormat::vredmin_vs(['\n                        Vd_vi[0] =\n                            reduce_loop([](const vi& src1, const vi& src2) {\n                                return std::min_vi(src1, src2);\n                            }, Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


                    elif _VFUNCT6 == 0x6:
# VectorReduceIntFormat::vredmaxu_vs(['\n                        Vd_vu[0] =\n                            reduce_loop([](const vu& src1, const vu& src2) {\n                                return std::max_vu(src1, src2);\n                            }, Vs1_vu, Vs2_vu);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


                    elif _VFUNCT6 == 0x7:
# VectorReduceIntFormat::vredmax_vs(['\n                        Vd_vi[0] =\n                            reduce_loop([](const vi& src1, const vi& src2) {\n                                return std::max_vi(src1, src2);\n                            }, Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


                    elif _VFUNCT6 == 0x8:
# VectorIntFormat::vaaddu_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] + Vs1_vu[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x9:
# VectorIntFormat::vaadd_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] + Vs1_vi[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0xa:
# VectorIntFormat::vasubu_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] - Vs1_vu[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0xb:
# VectorIntFormat::vasub_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] - Vs1_vi[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0xc:
# VectorIntFormat::vclmul_vv(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Vs1_vu[i];\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 0; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 << j;\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVV', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0xd:
# VectorIntFormat::vclmulh_vv(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Vs1_vu[i];\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 1; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 >> (64-j);\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVV', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x10:
                      _VS1 = VS1(mach_inst)

                        if _VS1 == 0x0:
                          _VM = VM(mach_inst)

                            if _VM == 0x1:
# VectorNonSplitFormat::vmv_x_s((['\n                            Rd_ud = Vs2_vi[0];\n                        ', 'OPMVV', 'SimdMiscOp'], {}))


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                        elif _VS1 == 0x10:
# Vector1Vs1RdMaskFormat::vcpop_m((['\n                        uint64_t popcount = 0;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if(this->vm){\n                                popcount += vs2_lsb;\n                            }else{\n                                bool do_mask = elem_mask(v0, i);\n                                popcount += (vs2_lsb && do_mask);\n                            }\n                        }\n                        Rd_vu = popcount;\n                    ', 'OPMVV', 'SimdAluOp'], {}))


                        elif _VS1 == 0x11:
# Vector1Vs1RdMaskFormat::vfirst_m((['\n                        int64_t pos = -1;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            if(this->vm == 0){\n                                if(elem_mask(v0, i)==0){\n                                    continue;\n                                }\n                            }\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (vs2_lsb) {\n                                pos = i;\n                                break;\n                            }\n                        }\n                        Rd_vu = pos;\n                    ', 'OPMVV', 'SimdMiscOp'], {}))


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x12:
                      _VS1 = VS1(mach_inst)

                        if _VS1 == 0x2:
# VectorIntExtFormat::vzext_vf8(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vu[i] = Vs2_vextu[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


                        elif _VS1 == 0x3:
# VectorIntExtFormat::vsext_vf8(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vi[i] = Vs2_vext[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


                        elif _VS1 == 0x4:
# VectorIntExtFormat::vzext_vf4(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vu[i] = Vs2_vextu[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


                        elif _VS1 == 0x5:
# VectorIntExtFormat::vsext_vf4(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vi[i] = Vs2_vext[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


                        elif _VS1 == 0x6:
# VectorIntExtFormat::vzext_vf2(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vu[i] = Vs2_vextu[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


                        elif _VS1 == 0x7:
# VectorIntExtFormat::vsext_vf2(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vi[i] = Vs2_vext[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x14:
                      _VS1 = VS1(mach_inst)

                        if _VS1 == 0x1:
# Vector1Vs1VdMaskFormat::vmsbf_m((['\n                        bool has_one = false;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (this->vm || elem_mask(v0, i)){\n                                uint64_t res = 0;\n                                if (!has_one && !vs2_lsb) {\n                                    res = 1;\n                                } else if (!has_one && vs2_lsb) {\n                                    has_one = true;\n                                }\n                                Vd_ub[i/8] = ASSIGN_VD_BIT(i, res);\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


                        elif _VS1 == 0x2:
# Vector1Vs1VdMaskFormat::vmsof_m((['\n                        bool has_one = false;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (this->vm || elem_mask(v0, i)){\n                                uint64_t res = 0;\n                                if (!has_one && vs2_lsb) {\n                                    has_one = true;\n                                    res = 1;\n                                }\n                                Vd_ub[i/8] = ASSIGN_VD_BIT(i, res);\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


                        elif _VS1 == 0x3:
# Vector1Vs1VdMaskFormat::vmsif_m((['\n                        bool has_one = false;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (this->vm || elem_mask(v0, i)){\n                                uint64_t res = 0;\n                                if (!has_one && !vs2_lsb) {\n                                    res = 1;\n                                } else if (!has_one && vs2_lsb) {\n                                    has_one = true;\n                                    res = 1;\n                                }\n                                Vd_ub[i/8] = ASSIGN_VD_BIT(i, res);\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


                        elif _VS1 == 0x10:
# ViotaFormat::viota_m((['\n                        if (this->vm || elem_mask(v0, ei)) {\n                            Vd_vu[i] = *cnt;\n                            if (elem_mask(Vs2_vu, ei)) {\n                                *cnt = *cnt+1;\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


                        elif _VS1 == 0x11:
# VectorIntFormat::vid_v((['\n                        Vd_vu[i] = ei;\n                    ', 'OPMVV', 'SimdMiscOp'], {}))


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x17:
# VectorCompressFormat::vcompress_vm(['\n                        static uint64_t vcompress_cnt;\n                        static uint64_t vcompress_buf[65536];\n                        if(this->microIdx == 0) {\n                            vcompress_cnt = 0;\n                        }\n                        for (uint32_t i = 0; i < microVl; i++) {\n                            uint32_t num_regs = vtype_regs_per_group(vtype);\n                            uint32_t ei = i + num_elements_reg(vtype, vlen) *\n                                (this->microIdx % num_regs);\n                            if (elem_mask(Vs1_vu, ei) &&\n                                this->microIdx < num_regs) {\n                                vcompress_buf[vcompress_cnt] = Vs2_vu[i];\n                                Vd_vu[i] = vcompress_buf[vcompress_cnt];\n                                vcompress_cnt ++;\n                            }\n                            if (ei < vcompress_cnt &&\n                                this->microIdx >= num_regs) {\n                                Vd_vu[i] = vcompress_buf[ei];\n                            }\n                        }\n                    ', 'OPMVV', 'SimdMiscOp'],{})


                    elif _VFUNCT6 == 0x18:
# VectorMaskFormat::vmandn_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) & !elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0x19:
# VectorMaskFormat::vmand_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) & elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0x1a:
# VectorMaskFormat::vmor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) | elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0x1b:
# VectorMaskFormat::vmxor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) ^ elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0x1c:
# VectorMaskFormat::vmorn_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) | !elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0x1d:
# VectorMaskFormat::vmnand_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            !(elem_mask(Vs2_vu, i) & elem_mask(Vs1_vu, i)));\n                    ', 'OPMVV', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0x1e:
# VectorMaskFormat::vmnor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            !(elem_mask(Vs2_vu, i) | elem_mask(Vs1_vu, i)));\n                    ', 'OPMVV', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0x1f:
# VectorMaskFormat::vmxnor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            !(elem_mask(Vs2_vu, i) ^ elem_mask(Vs1_vu, i)));\n                    ', 'OPMVV', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0x20:
# VectorIntFormat::vdivu_vv(['\n                        Vd_vu[i] = divu_vu(Vs2_vu[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


                    elif _VFUNCT6 == 0x21:
# VectorIntFormat::vdiv_vv(['\n                        Vd_vi[i] = div_vi(Vs2_vi[i], Vs1_vi[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


                    elif _VFUNCT6 == 0x22:
# VectorIntFormat::vremu_vv(['\n                        Vd_vu[i] = remu_vu(Vs2_vu[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


                    elif _VFUNCT6 == 0x23:
# VectorIntFormat::vrem_vv(['\n                        Vd_vi[i] = rem_vi(Vs2_vi[i], Vs1_vi[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


                    elif _VFUNCT6 == 0x24:
# VectorIntFormat::vmulhu_vv(['\n                        Vd_vu[i] = mulhu_vu(Vs2_vu[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x25:
# VectorIntFormat::vmul_vv(['\n                        Vd_vi[i] = Vs2_vi[i] * Vs1_vi[i];\n                    ', 'OPMVV', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x26:
# VectorIntFormat::vmulhsu_vv(['\n                        Vd_vi[i] = mulhsu_vi(Vs2_vi[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x27:
# VectorIntFormat::vmulh_vv(['\n                        Vd_vi[i] = mulh_vi(Vs2_vi[i], Vs1_vi[i]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x29:
# VectorIntFormat::vmadd_vv(['\n                        Vd_vi[i] = Vs3_vi[i] * Vs1_vi[i] + Vs2_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


                    elif _VFUNCT6 == 0x2b:
# VectorIntFormat::vnmsub_vv(['\n                        Vd_vi[i] = -(Vs3_vi[i] * Vs1_vi[i]) + Vs2_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


                    elif _VFUNCT6 == 0x2d:
# VectorIntFormat::vmacc_vv(['\n                        Vd_vi[i] = Vs2_vi[i] * Vs1_vi[i] + Vs3_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


                    elif _VFUNCT6 == 0x2f:
# VectorIntFormat::vnmsac_vv(['\n                        Vd_vi[i] = -(Vs2_vi[i] * Vs1_vi[i]) + Vs3_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


                    elif _VFUNCT6 == 0x30:
# VectorIntWideningFormat::vwaddu_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset])\n                                + vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x31:
# VectorIntWideningFormat::vwadd_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                + vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x32:
# VectorIntWideningFormat::vwsubu_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset])\n                                - vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x33:
# VectorIntWideningFormat::vwsub_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                - vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x34:
# VectorIntWideningFormat::vwaddu_wv(['\n                        Vd_vwu[i] = Vs2_vwu[i] + vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x35:
# VectorIntWideningFormat::vwadd_wv(['\n                        Vd_vwi[i] = Vs2_vwi[i] + vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x36:
# VectorIntWideningFormat::vwsubu_wv(['\n                        Vd_vwu[i] = Vs2_vwu[i] - vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x37:
# VectorIntWideningFormat::vwsub_wv(['\n                        Vd_vwi[i] = Vs2_vwi[i] - vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x38:
# VectorIntWideningFormat::vwmulu_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset])\n                                * vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x3a:
# VectorIntWideningFormat::vwmulsu_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                * vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x3b:
# VectorIntWideningFormat::vwmul_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                * vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x3c:
# VectorIntWideningFormat::vwmaccu_vv(['\n                        Vd_vwu[i] = vwu(Vs1_vu[i + offset])\n                                * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwu[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


                    elif _VFUNCT6 == 0x3d:
# VectorIntWideningFormat::vwmacc_vv(['\n                        Vd_vwi[i] = vwi(Vs1_vi[i + offset])\n                                * vwi(Vs2_vi[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


                    elif _VFUNCT6 == 0x3f:
# VectorIntWideningFormat::vwmaccsu_vv(['\n                        Vd_vwi[i] = vwi(Vs1_vi[i + offset])\n                                * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x3:
                  _VFUNCT6 = VFUNCT6(mach_inst)

                    if _VFUNCT6 == 0x0:
# VectorIntFormat::vadd_vi(['\n                        Vd_vi[i] = Vs2_vi[i] + (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x3:
# VectorIntFormat::vrsub_vi(['\n                        Vd_vi[i] = (vi)sext_5(SIMM5) - Vs2_vi[i];\n                    ', 'OPIVI', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x9:
# VectorIntFormat::vand_vi(['\n                        Vd_vi[i] = Vs2_vi[i] & (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0xa:
# VectorIntFormat::vor_vi(['\n                        Vd_vi[i] = Vs2_vi[i] | (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0xb:
# VectorIntFormat::vxor_vi(['\n                        Vd_vi[i] = Vs2_vi[i] ^ (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0xc:
# VectorGatherFormat::vrgather_vi((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        uint64_t zextImm = rvZext(SIMM5);\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint64_t idx = zextImm - vs2_elems * vs2_idx;\n                            if (zextImm >= vlmax)\n                                Vd_vu[i] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVI', 'SimdMiscOp'], {}))


                    elif _VFUNCT6 == 0xe:
# VectorSlideUpVIFormat::vslideup_vi((['\n                    int offset = (int)(uint64_t)(SIMM5);\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    RiscvISA::vreg_t old_vd;\n                    xc->getRegOperand(this, oldDstIdx, &old_vd);\n                    tmp_d0 = old_vd;\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVI', 'SimdMiscOp'], {}))


                    elif _VFUNCT6 == 0xf:
# VectorSlideDownVIFormat::vslidedown_vi((['\n                    int offset = (int)(uint64_t)(SIMM5);\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVI', 'SimdMiscOp'], {}))


                    elif _VFUNCT6 == 0x10:
                      _VM = VM(mach_inst)

                        if _VM == 0x0:
# VectorIntFormat::vadc_vim(['\n                            Vd_vi[i] = Vs2_vi[i] +\n                                (vi)sext_5(SIMM5) + elem_mask(v0, ei);\n                        ', 'OPIVI', 'SimdAddOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x14: elif _VFUNCT6 == 0x15:
# VectorIntFormat::vror_vi(['\n                        uint64_t shamt = SIMM5 | (BIT26 << 5);\n                        Vd_vu[i] =   (Vs2_vu[i] >> (shamt & (sew - 1)))\n                                   | (Vs2_vu[i] <<\n                                        ((sew - shamt) & (sew - 1)));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x17:
                      _VM = VM(mach_inst)

                        if _VM == 0x0:
# VectorIntFormat::vmerge_vim(['\n                            Vd_vi[i] = elem_mask(v0, ei)\n                                    ? (vi)sext_5(SIMM5)\n                                    : Vs2_vi[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


                        elif _VM == 0x1:
# VectorIntFormat::vmv_v_i(['\n                            Vd_vi[i] = (vi)sext_5(SIMM5);\n                        ', 'OPIVI', 'SimdMiscOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x20:
# VectorIntVxsatFormat::vsaddu_vi(['\n                        Vd_vu[i] = sat_addu_vu(Vs2_vu[i], (vu)sext_5(SIMM5),\n                            vxsatptr);\n                    ', 'OPIVI', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x21:
# VectorIntVxsatFormat::vsadd_vi(['\n                        Vd_vi[i] = sat_add_vi(Vs2_vi[i], (vi)sext_5(SIMM5),\n                            vxsatptr);\n                    ', 'OPIVI', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x25:
# VectorIntFormat::vsll_vi(['\n                        Vd_vu[i] = Vs2_vu[i] << ((vu)SIMM5 & (sew - 1) & 0x1f);\n                    ', 'OPIVI', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x28:
# VectorIntFormat::vsrl_vi(['\n                        Vd_vu[i] = Vs2_vu[i] >> ((vu)SIMM5 & (sew - 1) & 0x1f);\n                    ', 'OPIVI', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x2a:
# VectorIntFormat::vssrl_vi(['\n                        int sh = SIMM5 & (vtype_SEW(vtype) - 1);\n                        __uint128_t res = Vs2_vu[i];\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , sh) >> sh;\n\n                        Vd_vu[i] = res;\n                    ', 'OPIVI', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x29:
# VectorIntFormat::vsra_vi(['\n                        Vd_vi[i] = Vs2_vi[i] >> ((vu)SIMM5 & (sew - 1) & 0x1f);\n                    ', 'OPIVI', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x2b:
# VectorIntFormat::vssra_vi(['\n                        int sh = SIMM5 & (sew - 1);\n                        __int128_t val = Vs2_vi[i];\n\n                        val = int_rounding___int128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vi[i] = val >> sh;\n                    ', 'OPIVI', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x27:
                      _VM = VM(mach_inst)

                        if _VM == 0x1:
                          _SIMM3 = SIMM3(mach_inst)

                            if _SIMM3 == 0x0:
# VMvWholeFormat::vmv1r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


                            elif _SIMM3 == 0x1:
# VMvWholeFormat::vmv2r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


                            elif _SIMM3 == 0x3:
# VMvWholeFormat::vmv4r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


                            elif _SIMM3 == 0x7:
# VMvWholeFormat::vmv8r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x11:
                      _VM = VM(mach_inst)

                        if _VM == 0x0:
# VectorIntMaskFormat::vmadc_vim(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], (vi)sext_5(SIMM5),\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVI', 'SimdAddOp'],{})


                        elif _VM == 0x1:
# VectorIntMaskFormat::vmadc_vi(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], (vi)sext_5(SIMM5)));\n                        ', 'OPIVI', 'SimdAddOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x18:
# VectorIntMaskFormat::vmseq_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] == (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x19:
# VectorIntMaskFormat::vmsne_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] != (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x1c:
# VectorIntMaskFormat::vmsleu_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] <= (vu)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x1d:
# VectorIntMaskFormat::vmsle_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] <= (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x1e:
# VectorIntMaskFormat::vmsgtu_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] > (vu)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x1f:
# VectorIntMaskFormat::vmsgt_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] > (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x2c:
# VectorIntNarrowingFormat::vnsrl_wi(['\n                        Vd_vu[i + offset] = (vu)(Vs2_vwu[i] >>\n                                            ((vwu)SIMM5 & (sew * 2 - 1)));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x2d:
# VectorIntNarrowingFormat::vnsra_wi(['\n                        Vd_vi[i + offset] = (vi)(Vs2_vwi[i] >>\n                                            ((vwu)SIMM5 & (sew * 2 - 1)));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x2e:
# VectorIntNarrowingFormat::vnclipu_wi(['\n                        vu max = std::numeric_limits_vu::max();\n                        uint64_t sign_mask =\n                            std::numeric_limits_uint64_t::max() << sew;\n                        __uint128_t res = Vs2_vwu[i];\n                        unsigned shift = VS1 & ((sew * 2) - 1);\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res & sign_mask) {\n                            // TODO: vxsat\n                            res = max;\n                        }\n\n                        Vd_vu[i + offset] = (vu)res;\n                    ', 'OPIVI', 'SimdCvtOp'],{})


                    elif _VFUNCT6 == 0x2f:
# VectorIntNarrowingFormat::vnclip_wi(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        __int128_t res = Vs2_vwi[i];\n                        unsigned shift = VS1 & ((sew * 2) - 1);\n\n                        res = int_rounding___int128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res < min) {\n                            res = min;\n                            // TODO: vxsat\n                        } else if (res > max) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vi[i + offset] = (vi)res;\n                    ', 'OPIVI', 'SimdCvtOp'],{})


                    elif _VFUNCT6 == 0x35:
# VectorIntWideningFormat::vwsll_vi(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) <<\n                            (vwu(SIMM5) & ((vwu(sew) << 1) - 1));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x4:
                  _VFUNCT6 = VFUNCT6(mach_inst)

                    if _VFUNCT6 == 0x0:
# VectorIntFormat::vadd_vx(['\n                        Vd_vu[i] = Vs2_vu[i] + Rs1_vu;\n                    ', 'OPIVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x1:
# VectorIntFormat::vandn_vx(['\n                        Vd_vu[i] = Vs2_vu[i] & (~Rs1_vu);\n                    ', 'OPIVX', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0x2:
# VectorIntFormat::vsub_vx(['\n                        Vd_vu[i] = Vs2_vu[i] - Rs1_vu;\n                    ', 'OPIVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x3:
# VectorIntFormat::vrsub_vx(['\n                        Vd_vu[i] = Rs1_vu - Vs2_vu[i];\n                    ', 'OPIVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x4:
# VectorIntFormat::vminu_vx(['\n                        Vd_vu[i] = std::min(Vs2_vu[i], Rs1_vu);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x5:
# VectorIntFormat::vmin_vx(['\n                        Vd_vi[i] = std::min(Vs2_vi[i], Rs1_vi);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x6:
# VectorIntFormat::vmaxu_vx(['\n                        Vd_vu[i] = std::max(Vs2_vu[i], Rs1_vu);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x7:
# VectorIntFormat::vmax_vx(['\n                        Vd_vi[i] = std::max(Vs2_vi[i], Rs1_vi);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x9:
# VectorIntFormat::vand_vx(['\n                        Vd_vu[i] = Vs2_vu[i] & Rs1_vu;\n                    ', 'OPIVX', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0xa:
# VectorIntFormat::vor_vx(['\n                        Vd_vu[i] = Vs2_vu[i] | Rs1_vu;\n                    ', 'OPIVX', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0xb:
# VectorIntFormat::vxor_vx(['\n                        Vd_vu[i] = Vs2_vu[i] ^ Rs1_vu;\n                    ', 'OPIVX', 'SimdAluOp'],{})


                    elif _VFUNCT6 == 0xe:
# VectorSlideUpFormat::vslideup_vx((['\n                    int offset = (int)Rs1_vu;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


                    elif _VFUNCT6 == 0xf:
# VectorSlideDownFormat::vslidedown_vx((['\n                    int offset = (int)Rs1_vu;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


                    elif _VFUNCT6 == 0xc:
# VectorGatherFormat::vrgather_vx((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        uint64_t zextRs1 = rvZext(Rs1);\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint64_t idx = zextRs1 - vs2_elems * vs2_idx;\n                            if (zextRs1 >= vlmax)\n                                Vd_vu[i] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


                    elif _VFUNCT6 == 0x10:
                      _VM = VM(mach_inst)

                        if _VM == 0x0:
# VectorIntFormat::vadc_vxm(['\n                            Vd_vi[i] = Vs2_vi[i] + Rs1_vi + elem_mask(v0, ei);\n                        ', 'OPIVX', 'SimdAddOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x12:
                      _VM = VM(mach_inst)

                        if _VM == 0x0:
# VectorIntFormat::vsbc_vxm(['\n                            Vd_vi[i] = Vs2_vi[i] - Rs1_vi - elem_mask(v0, ei);\n                        ', 'OPIVX', 'SimdAddOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x14:
# VectorIntFormat::vror_vx(['\n                        Vd_vu[i] =   (Vs2_vu[i] >> (Rs1_vu & (sew - 1)))\n                                   | (Vs2_vu[i] <<\n                                        ((sew - Rs1_vu) & (sew - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x15:
# VectorIntFormat::vrol_vx(['\n                        Vd_vu[i] =   (Vs2_vu[i] << (Rs1_vu & (sew - 1)))\n                                   | (Vs2_vu[i] >>\n                                        ((sew - Rs1_vu) & (sew - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x17:
                      _VM = VM(mach_inst)

                        if _VM == 0x0:
# VectorIntFormat::vmerge_vxm(['\n                            Vd_vu[i] = elem_mask(v0, ei) ? Rs1_vu : Vs2_vu[i];\n                        ', 'OPIVX', 'SimdMiscOp'],{})


                        elif _VM == 0x1:
                          _VS2 = VS2(mach_inst)

                            if _VS2 == 0x0:
# VectorIntFormat::vmv_v_x(['\n                                Vd_vu[i] = Rs1_vu;\n                            ', 'OPIVX', 'SimdMiscOp'],{})


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x20:
# VectorIntVxsatFormat::vsaddu_vx(['\n                        Vd_vu[i] = sat_addu_vu(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x21:
# VectorIntVxsatFormat::vsadd_vx(['\n                        Vd_vu[i] = sat_add_vi(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x22:
# VectorIntVxsatFormat::vssubu_vx(['\n                        Vd_vu[i] = sat_subu_vu(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x23:
# VectorIntVxsatFormat::vssub_vx(['\n                        Vd_vu[i] = sat_sub_vi(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x27:
# VectorIntVxsatFormat::vsmul_vx(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        bool overflow = Rs1_vi == Vs2_vi[i] && Rs1_vi == min;\n                        __int128_t result =\n                            (__int128_t)Rs1_vi * (__int128_t)Vs2_vi[i];\n                        result = int_rounding___uint128_t(\n                            result, 0 , sew - 1);\n                        result = result >> (sew - 1);\n                        if (overflow) {\n                            result = max;\n                            *vxsatptr = true;\n                        }\n\n                        Vd_vi[i] = (vi)result;\n                    ', 'OPIVX', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x25:
# VectorIntFormat::vsll_vx(['\n                        Vd_vu[i] = Vs2_vu[i] << (Rs1_vu & (sew - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x28:
# VectorIntFormat::vsrl_vx(['\n                        Vd_vu[i] = Vs2_vu[i] >> (Rs1_vu & (sew - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x29:
# VectorIntFormat::vsra_vx(['\n                        Vd_vi[i] = Vs2_vi[i] >> (Rs1_vu & (sew - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x2a:
# VectorIntFormat::vssrl_vx(['\n                        int sh = Rs1_vu & (sew - 1);\n                        __uint128_t val = Vs2_vu[i];\n\n                        val = int_rounding___uint128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vu[i] = val >> sh;\n                    ', 'OPIVX', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x2b:
# VectorIntFormat::vssra_vx(['\n                        int sh = Rs1_vu & (sew - 1);\n                        __int128_t val = Vs2_vi[i];\n\n                        val = int_rounding___int128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vi[i] = val >> sh;\n                    ', 'OPIVX', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x2c:
# VectorIntNarrowingFormat::vnsrl_wx(['\n                        Vd_vu[i + offset] = (vu)(Vs2_vwu[i] >>\n                                            ((vwu)Rs1_vu & (sew * 2 - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x2d:
# VectorIntNarrowingFormat::vnsra_wx(['\n                        Vd_vi[i + offset] = (vi)(Vs2_vwi[i] >>\n                                            ((vwu)Rs1_vu & (sew * 2 - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


                    elif _VFUNCT6 == 0x2e:
# VectorIntNarrowingFormat::vnclipu_wx(['\n                        vu max = std::numeric_limits_vu::max();\n                        uint64_t sign_mask =\n                            std::numeric_limits_uint64_t::max() << sew;\n                        __uint128_t res = Vs2_vwu[i];\n                        unsigned shift = Rs1_vu & ((sew * 2) - 1);\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res & sign_mask) {\n                            // TODO: vxsat\n                            res = max;\n                        }\n\n                        Vd_vu[i + offset] = (vu)res;\n                    ', 'OPIVX', 'SimdCvtOp'],{})


                    elif _VFUNCT6 == 0x2f:
# VectorIntNarrowingFormat::vnclip_wx(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        __int128_t res = Vs2_vwi[i];\n                        unsigned shift = Rs1_vi & ((sew * 2) - 1);\n\n                        res = int_rounding___int128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res < min) {\n                            res = min;\n                            // TODO: vxsat\n                        } else if (res > max) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vi[i + offset] = (vi)res;\n                    ', 'OPIVX', 'SimdCvtOp'],{})


                    elif _VFUNCT6 == 0x11:
                      _VM = VM(mach_inst)

                        if _VM == 0x0:
# VectorIntMaskFormat::vmadc_vxm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], Rs1_vi,\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVX', 'SimdAddOp'],{})


                        elif _VM == 0x1:
# VectorIntMaskFormat::vmadc_vx(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], Rs1_vi));\n                        ', 'OPIVX', 'SimdAddOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x13:
                      _VM = VM(mach_inst)

                        if _VM == 0x0:
# VectorIntMaskFormat::vmsbc_vxm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Rs1_vi,\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVX', 'SimdAddOp'],{})


                        elif _VM == 0x1:
# VectorIntMaskFormat::vmsbc_vx(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Rs1_vi));\n                        ', 'OPIVX', 'SimdAddOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x18:
# VectorIntMaskFormat::vmseq_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] == Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x19:
# VectorIntMaskFormat::vmsne_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] != Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x1a:
# VectorIntMaskFormat::vmsltu_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] < Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x1b:
# VectorIntMaskFormat::vmslt_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] < Rs1_vi));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x1c:
# VectorIntMaskFormat::vmsleu_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] <= Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x1d:
# VectorIntMaskFormat::vmsle_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] <= Rs1_vi));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x1e:
# VectorIntMaskFormat::vmsgtu_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] > Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x1f:
# VectorIntMaskFormat::vmsgt_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] > Rs1_vi));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


                    elif _VFUNCT6 == 0x35:
# VectorIntWideningFormat::vwsll_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) <<\n                            (vwu(Rs1_vu) & ((vwu(sew) << 1) - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x5:
                  _VFUNCT6 = VFUNCT6(mach_inst)

                    if _VFUNCT6 == 0x0:
# VectorFloatFormat::vfadd_vf(['\n                        auto fd = fadd_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


                    elif _VFUNCT6 == 0x2:
# VectorFloatFormat::vfsub_vf(['\n                        auto fd = fsub_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


                    elif _VFUNCT6 == 0x4:
# VectorFloatFormat::vfmin_vf(['\n                        auto fd = fmin_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


                    elif _VFUNCT6 == 0x6:
# VectorFloatFormat::vfmax_vf(['\n                        auto fd = fmax_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                            Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


                    elif _VFUNCT6 == 0x8:
# VectorFloatFormat::vfsgnj_vf(['\n                        Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                             ftype_freg_et(freg(Fs1_bits)),\n                                             false, false).v;\n                    ', 'OPFVF', 'SimdFloatExtOp'],{})


                    elif _VFUNCT6 == 0x9:
# VectorFloatFormat::vfsgnjn_vf(['\n                        Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                             ftype_freg_et(freg(Fs1_bits)),\n                                             true, false).v;\n                    ', 'OPFVF', 'SimdFloatExtOp'],{})


                    elif _VFUNCT6 == 0xa:
# VectorFloatFormat::vfsgnjx_vf(['\n                        Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                             ftype_freg_et(freg(Fs1_bits)),\n                                             false, true).v;\n                    ', 'OPFVF', 'SimdFloatExtOp'],{})


                    elif _VFUNCT6 == 0xe:
# VectorFloatSlideUpFormat::vfslide1up_vf((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                    if (vdIdx == 0) {\n                        if (this->vm || elem_mask(v0, 0)) {\n                            auto fd = ftype_freg_et(freg(Fs1_bits));\n                            Vd_vu[0] = fd.v;\n                        }\n                    }\n                ', 'OPFVF', 'SimdMiscOp'], {}))


                    elif _VFUNCT6 == 0xf:
# VectorFloatSlideDownFormat::vfslide1down_vf((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                    if (lastUop) {\n                        if (this->vm || elem_mask(v0,\n                            vdWindowLeft + microVl - 1)) {\n                            auto fd = ftype_freg_et(freg(Fs1_bits));\n                            Vd_vu[microVl - 1] = fd.v;\n                        }\n                    }\n                ', 'OPFVF', 'SimdMiscOp'], {}))


                    elif _VFUNCT6 == 0x10:
                      _VS2 = VS2(mach_inst)

                        if _VS2 == 0x0:
                          _VM = VM(mach_inst)

                            if _VM == 0x1:
# VectorNonSplitFormat::vfmv_s_f((['\n                            if (this->vl) {\n                                auto fd = ftype_freg_et(freg(Fs1_bits));\n                                Vd_vu[0] = fd.v;\n                            }\n                        ', 'OPFVV', 'SimdMiscOp'], {}))


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x17:
                      _VM = VM(mach_inst)

                        if _VM == 0x0:
# VectorFloatFormat::vfmerge_vfm(['\n                            Vd_vu[i] = elem_mask(v0, ei)\n                                    ? ftype_freg_et(freg(Fs1_bits)).v\n                                    : Vs2_vu[i];\n                        ', 'OPFVF', 'SimdMiscOp'],{})


                        elif _VM == 0x1:
# VectorFloatFormat::vfmv_v_f(['\n                            auto fd = ftype_freg_et(freg(Fs1_bits));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVF', 'SimdMiscOp'],{})


                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0x18:
# VectorFloatMaskFormat::vmfeq_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            feq_et(ftype_et(Vs2_vu[i]),\n                                    ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


                    elif _VFUNCT6 == 0x19:
# VectorFloatMaskFormat::vmfle_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            fle_et(ftype_et(Vs2_vu[i]),\n                                    ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


                    elif _VFUNCT6 == 0x1b:
# VectorFloatMaskFormat::vmflt_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            flt_et(ftype_et(Vs2_vu[i]),\n                                    ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


                    elif _VFUNCT6 == 0x1c:
# VectorFloatMaskFormat::vmfne_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            !feq_et(ftype_et(Vs2_vu[i]),\n                                     ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


                    elif _VFUNCT6 == 0x1d:
# VectorFloatMaskFormat::vmfgt_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            flt_et(ftype_freg_et(freg(Fs1_bits)),\n                                    ftype_et(Vs2_vu[i])));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


                    elif _VFUNCT6 == 0x1f:
# VectorFloatMaskFormat::vmfge_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            fle_et(ftype_freg_et(freg(Fs1_bits)),\n                                    ftype_et(Vs2_vu[i])));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


                    elif _VFUNCT6 == 0x20:
# VectorFloatFormat::vfdiv_vf(['\n                        auto fd = fdiv_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatDivOp'],{})


                    elif _VFUNCT6 == 0x21:
# VectorFloatFormat::vfrdiv_vf(['\n                        auto fd = fdiv_et(ftype_freg_et(freg(Fs1_bits)),\n                                           ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatDivOp'],{})


                    elif _VFUNCT6 == 0x24:
# VectorFloatFormat::vfmul_vf(['\n                        auto fd = fmul_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultOp'],{})


                    elif _VFUNCT6 == 0x27:
# VectorFloatFormat::vfrsub_vf(['\n                        auto fd = fsub_et(ftype_freg_et(freg(Fs1_bits)),\n                                           ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


                    elif _VFUNCT6 == 0x28:
# VectorFloatFormat::vfmadd_vf(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x29:
# VectorFloatFormat::vfnmadd_vf(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x2a:
# VectorFloatFormat::vfmsub_vf(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x2b:
# VectorFloatFormat::vfnmsub_vf(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x2c:
# VectorFloatFormat::vfmacc_vf(['\n                        auto fd = fmadd_et(ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]),\n                                            ftype_et(Vs3_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x2d:
# VectorFloatFormat::vfnmacc_vf(['\n                        auto fd = fmadd_et(\n                            fneg(ftype_freg_et(freg(Fs1_bits))),\n                            ftype_et(Vs2_vu[i]),\n                            fneg(ftype_et(Vs3_vu[i]))\n                        );\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x2e:
# VectorFloatFormat::vfmsac_vf(['\n                        auto fd = fmadd_et(ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]),\n                                            fneg(ftype_et(Vs3_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x2f:
# VectorFloatFormat::vfnmsac_vf(['\n                        auto fd = fmadd_et(\n                            fneg(ftype_freg_et(freg(Fs1_bits))),\n                            ftype_et(Vs2_vu[i]),\n                            ftype_et(Vs3_vu[i])\n                        );\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x30:
# VectorFloatWideningFormat::vfwadd_vf(['\n                        auto fd = fadd_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


                    elif _VFUNCT6 == 0x32:
# VectorFloatWideningFormat::vfwsub_vf(['\n                        auto fd = fsub_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


                    elif _VFUNCT6 == 0x34:
# VectorFloatWideningFormat::vfwadd_wf(['\n                        auto fd = fadd_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


                    elif _VFUNCT6 == 0x36:
# VectorFloatWideningFormat::vfwsub_wf(['\n                        auto fd = fsub_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


                    elif _VFUNCT6 == 0x38:
# VectorFloatWideningFormat::vfwmul_vf(['\n                        auto fd = fmul_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultOp'],{})


                    elif _VFUNCT6 == 0x3c:
# VectorFloatWideningFormat::vfwmacc_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_freg_et(freg(Fs1_bits))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x3d:
# VectorFloatWideningFormat::vfwnmacc_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_freg_et(freg(Fs1_bits)))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x3e:
# VectorFloatWideningFormat::vfwmsac_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_freg_et(freg(Fs1_bits))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


                    elif _VFUNCT6 == 0x3f:
# VectorFloatWideningFormat::vfwnmsac_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_freg_et(freg(Fs1_bits)))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x6:
                  _VFUNCT6 = VFUNCT6(mach_inst)

                    if _VFUNCT6 == 0x8:
# VectorIntFormat::vaaddu_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] + Rs1_vu;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x9:
# VectorIntFormat::vaadd_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] + Rs1_vi;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0xc:
# VectorIntFormat::vclmul_vx(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Rs1_vu;\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 0; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 << j;\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVX', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0xd:
# VectorIntFormat::vclmulh_vx(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Rs1_vu;\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 1; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 >> (64-j);\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVX', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0xe:
# VectorSlide1UpFormat::vslide1up_vx((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                    if (vdIdx == 0) {\n                        if (this->vm || elem_mask(v0, 0)) {\n                            Vd_vu[0] = Rs1_vu;\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


                    elif _VFUNCT6 == 0xf:
# VectorSlide1DownFormat::vslide1down_vx((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                    if (lastUop) {\n                        if (this->vm || elem_mask(v0,\n                            vdWindowLeft + microVl - 1)) {\n                            Vd_vu[microVl - 1] = Rs1_vu;\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


                    elif _VFUNCT6 == 0x10:
                      _VS2 = VS2(mach_inst)

                        if _VS2 == 0x0:
                          _VM = VM(mach_inst)

                            if _VM == 0x1:
# VectorNonSplitFormat::vmv_s_x((['\n                            if (this->vl) {\n                                Vd_vu[0] = Rs1_vu;\n                            }\n                        ', 'OPMVX', 'SimdMiscOp'], {}))


                        else:

# Unknown::unknown(([], {}))
                        return Unknown(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _VFUNCT6 == 0xa:
# VectorIntFormat::vasubu_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] - Rs1_vu;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0xb:
# VectorIntFormat::vasub_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] - Rs1_vi;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x20:
# VectorIntFormat::vdivu_vx(['\n                        Vd_vu[i] = divu_vu(Vs2_vu[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdDivOp'],{})


                    elif _VFUNCT6 == 0x21:
# VectorIntFormat::vdiv_vx(['\n                        Vd_vi[i] = div_vi(Vs2_vi[i], Rs1_vi);\n                    ', 'OPMVX', 'SimdDivOp'],{})


                    elif _VFUNCT6 == 0x22:
# VectorIntFormat::vremu_vx(['\n                        Vd_vu[i] = remu_vu(Vs2_vu[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdDivOp'],{})


                    elif _VFUNCT6 == 0x23:
# VectorIntFormat::vrem_vx(['\n                        Vd_vi[i] = rem_vi(Vs2_vi[i], Rs1_vi);\n                    ', 'OPMVX', 'SimdDivOp'],{})


                    elif _VFUNCT6 == 0x24:
# VectorIntFormat::vmulhu_vx(['\n                        Vd_vu[i] = mulhu_vu(Vs2_vu[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x25:
# VectorIntFormat::vmul_vx(['\n                        Vd_vi[i] = Vs2_vi[i] * Rs1_vi;\n                    ', 'OPMVX', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x26:
# VectorIntFormat::vmulhsu_vx(['\n                        Vd_vi[i] = mulhsu_vi(Vs2_vi[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x27:
# VectorIntFormat::vmulh_vx(['\n                        Vd_vi[i] = mulh_vi(Vs2_vi[i], Rs1_vi);\n                    ', 'OPMVX', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x29:
# VectorIntFormat::vmadd_vx(['\n                        Vd_vi[i] = Vs3_vi[i] * Rs1_vi + Vs2_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


                    elif _VFUNCT6 == 0x2b:
# VectorIntFormat::vnmsub_vx(['\n                        Vd_vi[i] = -(Vs3_vi[i] * Rs1_vi) + Vs2_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


                    elif _VFUNCT6 == 0x2d:
# VectorIntFormat::vmacc_vx(['\n                        Vd_vi[i] = Vs2_vi[i] * Rs1_vi + Vs3_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


                    elif _VFUNCT6 == 0x2f:
# VectorIntFormat::vnmsac_vx(['\n                        Vd_vi[i] = -(Vs2_vi[i] * Rs1_vi) + Vs3_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


                    elif _VFUNCT6 == 0x30:
# VectorIntWideningFormat::vwaddu_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) + vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x31:
# VectorIntWideningFormat::vwadd_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) + vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x32:
# VectorIntWideningFormat::vwsubu_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) - vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x33:
# VectorIntWideningFormat::vwsub_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) - vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x34:
# VectorIntWideningFormat::vwaddu_wx(['\n                        Vd_vwu[i] = Vs2_vwu[i] + vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x35:
# VectorIntWideningFormat::vwadd_wx(['\n                        Vd_vwi[i] = Vs2_vwi[i] + vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x36:
# VectorIntWideningFormat::vwsubu_wx(['\n                        Vd_vwu[i] = Vs2_vwu[i] - vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x37:
# VectorIntWideningFormat::vwsub_wx(['\n                        Vd_vwi[i] = Vs2_vwi[i] - vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


                    elif _VFUNCT6 == 0x38:
# VectorIntWideningFormat::vwmulu_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) * vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x3a:
# VectorIntWideningFormat::vwmulsu_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) * vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x3b:
# VectorIntWideningFormat::vwmul_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) * vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdMultOp'],{})


                    elif _VFUNCT6 == 0x3c:
# VectorIntWideningFormat::vwmaccu_vx(['\n                        Vd_vwu[i] = vwu(Rs1_vu) * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwu[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


                    elif _VFUNCT6 == 0x3d:
# VectorIntWideningFormat::vwmacc_vx(['\n                        Vd_vwi[i] = vwi(Rs1_vi) * vwi(Vs2_vi[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


                    elif _VFUNCT6 == 0x3e:
# VectorIntWideningFormat::vwmaccus_vx(['\n                        Vd_vwi[i] = vwu(Rs1_vu) * vwi(Vs2_vi[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


                    elif _VFUNCT6 == 0x3f:
# VectorIntWideningFormat::vwmaccsu_vx(['\n                        Vd_vwi[i] = vwi(Rs1_vi) * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x7:
                  _BIT31 = BIT31(mach_inst)

                    if _BIT31 == 0x0:
# VConfOp::vsetvli(['\n                        uint64_t rd_bits = RD;\n                        uint64_t rs1_bits = RS1;\n                        uint64_t requested_vl = Rs1_ud;\n                        uint64_t requested_vtype = zimm11;\n                        uint32_t vlmax = getVlmax(Vtype, vlen);\n                        uint32_t current_vl = VL;\n                    ', '\n                        Rd_ud = new_vl;\n                        VL = new_vl;\n                        Vtype = new_vtype;\n                        IsVset = true;\n                    ', 'VSetVlDeclare', 'VSetVliBranchTarget', 'SimdConfigOp', 'IsUncondControl', 'IsIndirectControl'],{})

                      return Vsetvli(mach_inst, elen, vlen)

                    elif _BIT31 == 0x1:
                      _BIT30 = BIT30(mach_inst)

                        if _BIT30 == 0x0:
# VConfOp::vsetvl(['\n                            uint64_t rd_bits = RD;\n                            uint64_t rs1_bits = RS1;\n                            uint64_t requested_vl = Rs1_ud;\n                            uint64_t requested_vtype = Rs2_ud;\n                            uint32_t vlmax = getVlmax(Vtype, vlen);\n                            uint32_t current_vl = VL;\n                        ', '\n                            Rd_ud = new_vl;\n                            VL = new_vl;\n                            Vtype = new_vtype;\n                            IsVset = true;\n                        ', 'VSetVlDeclare', 'VSetVlBranchTarget', 'SimdConfigOp', 'IsUncondControl', 'IsIndirectControl'],{})

                          return Vsetvl(mach_inst, elen, vlen)

                        elif _BIT30 == 0x1:
# VConfOp::vsetivli(['\n                            uint64_t rd_bits = RD;\n                            uint64_t rs1_bits = -1;\n                            uint64_t requested_vl = uimm;\n                            uint64_t requested_vtype = zimm10;\n                            uint32_t vlmax = getVlmax(Vtype, vlen);\n                            uint32_t current_vl = VL;\n                        ', '\n                            Rd_ud = new_vl;\n                            VL = new_vl;\n                            Vtype = new_vtype;\n                            IsVset = true;\n                        ', 'VSetiVliDeclare', 'VSetiVliBranchTarget', 'SimdConfigOp', 'IsUncondControl', 'IsDirectControl'],{})

                          return Vsetivli(mach_inst, elen, vlen)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x18:
              _FUNCT3 = FUNCT3(mach_inst)

                if _FUNCT3 == 0x0:
# BOp::beq(['\n                    if (rvSext(Rs1) == rvSext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
                  return Beq(mach_inst)

                elif _FUNCT3 == 0x1:
# BOp::bne(['\n                    if (rvSext(Rs1) != rvSext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
                  return Bne(mach_inst)

                elif _FUNCT3 == 0x4:
# BOp::blt(['\n                    if (rvSext(Rs1_sd) < rvSext(Rs2_sd)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
                  return Blt(mach_inst)

                elif _FUNCT3 == 0x5:
# BOp::bge(['\n                    if (rvSext(Rs1_sd) >= rvSext(Rs2_sd)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
                  return Bge(mach_inst)

                elif _FUNCT3 == 0x6:
# BOp::bltu(['\n                    if (rvZext(Rs1) < rvZext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
                  return Bltu(mach_inst)

                elif _FUNCT3 == 0x7:
# BOp::bgeu(['\n                    if (rvZext(Rs1) >= rvZext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
                  return Bgeu(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x19:
              _FUNCT3 = FUNCT3(mach_inst)

                if _FUNCT3 == 0x0:
# Jump::jalr((['\n                Rd = rvSext(NPC);\n                NPC = rvSext((imm + Rs1) & (~0x1));\n            ', 'IsIndirectControl', 'IsUncondControl'], {}))
                  return Jalr(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x1b:
# JOp::jal((['\n            Rd = rvSext(NPC);\n            NPC = rvSext(PC + imm);\n        ', 'IsDirectControl', 'IsUncondControl'], {}))
              return Jal(mach_inst)

            elif _OPCODE5 == 0x1c:
              _FUNCT3 = FUNCT3(mach_inst)

                if _FUNCT3 == 0x0:
                  _FUNCT7 = FUNCT7(mach_inst)

                    if _FUNCT7 == 0x0:
                      _RS2 = RS2(mach_inst)

                        if _RS2 == 0x0:
# SystemOp::ecall(['\n                            MISA misa = xc->readMiscReg(MISCREG_ISA);\n                            bool virtualized = misa.rvh ?\n                                virtualizationEnabled(xc) : false;\n                            return std::make_shared_SyscallFault(\n                                (PrivilegeMode)xc->readMiscReg(MISCREG_PRV),\n                                                                virtualized);\n                        ', 'IsSerializeAfter', 'IsNonSpeculative', 'IsSyscall', 'No_OpClass'],{})
                          return Ecall(mach_inst)

                        elif _RS2 == 0x1:
# SystemOp::ebreak(['\n                            return executeEBreakOrSemihosting(xc);\n                        ', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
                          return Ebreak(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FUNCT7 == 0x8:
                      _RS2 = RS2(mach_inst)

                        if _RS2 == 0x2:
# SystemOp::sret(['\n                            // This sret implementation conforms to\n                            // RISCV Privileged Spec 20211203\n                             MISA misa = xc->readMiscReg(MISCREG_ISA);\n                            if (!misa.rvs) {\n                                return std::make_shared_IllegalInstFault(\n                                            "sret can\'t execute without RVS",\n                                            mach_inst);\n                            }\n\n                            HSTATUS hstatus = misa.rvh ?\n                                xc->readMiscReg(MISCREG_HSTATUS) : 0;\n\n                            MiscRegIndex status_idx = \\\n                                virtualizationEnabled(xc) ?\n                                MISCREG_VSSTATUS : MISCREG_STATUS;\n\n                            STATUS status = xc->readMiscReg(status_idx);\n\n                            auto pm = (PrivilegeMode)xc->readMiscReg(\n                                                        MISCREG_PRV);\n\n                            if (misa.rvh && virtualizationEnabled(xc)) {\n                                if (pm == PRV_U || hstatus.vtsr) {\n                                    return std::make_shared_VirtualInstFault(\n                                            "sret in PRV_U or VTSR enabled",\n                                            mach_inst);\n                                }\n                                NPC = NPC;\n                            } else {\n                                if (pm == PRV_U ||\n                                (pm == PRV_S && status.tsr == 1)) {\n                                    return std::make_shared_IllegalInstFault(\n                                            "sret in PRV_U or TSR enabled",\n                                            mach_inst);\n                                }\n                                NPC = NPC;\n                            }\n\n                            NPC = virtualizationEnabled(xc) ?\n                                rvSext(xc->readMiscReg(MISCREG_VSEPC)) :\n                                rvSext(xc->readMiscReg(MISCREG_SEPC));\n\n                            xc->setMiscReg(MISCREG_PRV, status.spp);\n                            status.sie = status.spie;\n                            status.spie = 1;\n                            status.spp = PRV_U;\n\n                            if (!virtualizationEnabled(xc)) {\n                                if (misa.rvh) {\n                                    if (hstatus.spv) {\n                                        setV(xc);\n                                    }\n                                    hstatus.spv = 0;\n                                    xc->setMiscReg(MISCREG_HSTATUS, hstatus);\n                                }\n                                status.mprv = 0; // 20211203\n                            }\n\n                            xc->setMiscReg(status_idx, status);\n\n                        ', 'IsSerializeAfter', 'IsNonSpeculative', 'IsReturn'],{})
                          return Sret(mach_inst)

                        elif _RS2 == 0x5:
# SystemOp::wfi(['\n                            MISA misa = xc->readMiscReg(MISCREG_ISA);\n                            STATUS status = xc->readMiscReg(MISCREG_STATUS);\n                            HSTATUS hstatus = xc->readMiscReg(MISCREG_HSTATUS);\n                            auto pm = (PrivilegeMode)xc->readMiscReg(\n                                MISCREG_PRV);\n\n\n                            if (misa.rvh && virtualizationEnabled(xc) &&\n                                 pm == PRV_U) {\n                                return std::make_shared_VirtualInstFault(\n                                            "wfi in VU mode",\n                                            mach_inst);\n                            } else if (pm != PRV_M && status.tw == 1) {\n                                return std::make_shared_IllegalInstFault(\n                                        "wfi not in M mode with TW enabled",\n                                        mach_inst);\n                            } else if (misa.rvh && virtualizationEnabled(xc) &&\n                                        pm == PRV_S && hstatus.vtw == 1) {\n                                return std::make_shared_VirtualInstFault(\n                                        "wfi in VS mode with VTW enabled",\n                                        mach_inst);\n                            } else if (misa.rvs && pm < PRV_S) {\n                                return std::make_shared_IllegalInstFault(\n                                            "wfi in user mode",\n                                            mach_inst);\n                            }\n\n                            auto tc = xc->tcBase();\n                            auto cpu = tc->getCpuPtr();\n                            auto ic = dynamic_cast<RiscvISA::Interrupts*>(\n                                cpu->getInterruptController(tc->threadId()));\n                            auto isa = dynamic_cast<RiscvISA::ISA*>(\n                                tc->getIsaPtr());\n                            panic_if(!ic, "Invalid Interrupt Controller.");\n                            if (isa->resumeOnPending()) {\n                                // Go to sleep only if there are no pending\n                                // interrupts at all, and no non-maskable\n                                // interrupts.\n                                if (ic->readIP() == 0\n                                && xc->readMiscReg(MISCREG_NMIP) == 0) {\n                                    tc->quiesce();\n                                }\n                            } else {\n                                // Go to sleep only if there are no enabled\n                                // pending interrupts at all, and no\n                                // non-maskable interrupts\n                                if (!(ic->readIP() & ic->readIE())\n                                 && xc->readMiscReg(MISCREG_NMIP) == 0) {\n                                    tc->quiesce();\n                                 }\n                            }\n                        ', 'IsNonSpeculative', 'IsQuiesce', 'IsSerializeAfter', 'No_OpClass', 'IsSquashAfter'],{})
                          return Wfi(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FUNCT7 == 0x9:
# SystemOp::sfence_vma(['\n                        MISA misa = xc->readMiscReg(MISCREG_ISA);\n                        if (!misa.rvs) {\n                            return std::make_shared_IllegalInstFault(\n                                "sfence_vma can\'t execute without RVS",\n                                mach_inst);\n                        }\n\n                        STATUS status = xc->readMiscReg(MISCREG_STATUS);\n                        HSTATUS hstatus = xc->readMiscReg(MISCREG_HSTATUS);\n                        auto pm = (PrivilegeMode)xc->readMiscReg(MISCREG_PRV);\n\n                        if (misa.rvh && virtualizationEnabled(xc) &&\n                            (pm == PRV_U || hstatus.vtvm == 1)) {\n                            return std::make_shared_VirtualInstFault(\n                                    "sfence in VU mode or VTVM enabled",\n                                    mach_inst);\n                        }\n                        else if (pm == PRV_U ||\n                        (pm == PRV_S && status.tvm == 1)) {\n                            return std::make_shared_IllegalInstFault(\n                                        "sfence in user mode or TVM enabled",\n                                        mach_inst);\n                        }\n\n                        xc->tcBase()->getMMUPtr()->demapPage(Rs1, Rs2);\n                    ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
                      return Sfence_vma(mach_inst)

                    elif _FUNCT7 == 0xb:
# SystemOp::sinval_vvma(['\n                        warn("sinval_vvma not implemented");\n                    ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
                      return Sinval_vvma(mach_inst)

                    elif _FUNCT7 == 0xc:
                      _RS2 = RS2(mach_inst)

                        if _RS2 == 0x0:
# SystemOp::sfence_w_inval(['\n                            warn("sfence_w_inval not implemented");\n                        ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
                          return Sfence_w_inval(mach_inst)

                        elif _RS2 == 0x1:
# SystemOp::sfence_inval_ir(['\n                            warn("sfence_inval_ir not implemented");\n                        ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
                          return Sfence_inval_ir(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FUNCT7 == 0x11:
# SystemOp::hfence_vvma(['\n                        auto pm = (PrivilegeMode)xc->readMiscReg(MISCREG_PRV);\n                        MISA misa = xc->readMiscReg(MISCREG_ISA);\n\n                        if (!misa.rvh) {\n                            return std::make_shared_IllegalInstFault(\n                                            "hfence needs RVH",\n                                            mach_inst);\n                        }\n                        if (virtualizationEnabled(xc)) {\n                            return std::make_shared_VirtualInstFault(\n                                            "hfence with V=1",\n                                            mach_inst);\n                        }\n                        if (pm < PRV_S) {\n                            return std::make_shared_IllegalInstFault(\n                                        "hfence needs at least S priv",\n                                        mach_inst);\n                        }\n                        xc->tcBase()->getMMUPtr()->demapPage(Rs1, Rs2);\n                        return NoFault;\n\n                    ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
                      return Hfence_vvma(mach_inst)

                    elif _FUNCT7 == 0x13:
# SystemOp::hinval_vvma(['\n                        warn("hinval_vvma not implemented");\n                    ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
                      return Hinval_vvma(mach_inst)

                    elif _FUNCT7 == 0x18:
# SystemOp::mret(['\n                        if (xc->readMiscReg(MISCREG_PRV) != PRV_M) {\n                            if (virtualizationEnabled(xc)) { // H-extension\n                                return std::make_shared_VirtualInstFault(\n                                    "mret at lower prv (V=1)", mach_inst);\n                            }\n                            else {\n                                return std::make_shared_IllegalInstFault(\n                                    "mret at lower privilege", mach_inst);\n                            }\n                            NPC = NPC;\n                        } else {\n                            STATUS status = xc->readMiscReg(MISCREG_STATUS);\n                            if (status.mpp != PRV_M) {\n                                if (status.mpv == 1) { // H-extension\n                                    setV(xc);\n                                }\n                                status.mprv = 0;\n                            }\n                            MISA misa = xc->readMiscReg(MISCREG_ISA);\n                            xc->setMiscReg(MISCREG_PRV, status.mpp);\n                            xc->setMiscReg(MISCREG_NMIE, 1);\n                            status.mie = status.mpie;\n                            status.mpie = 1;\n                            status.mpp = misa.rvu ? PRV_U : PRV_M;\n                            status.mpv = 0; // H-extension\n\n                            xc->setMiscReg(MISCREG_STATUS, status);\n                            // TODO: is rvSext mandated by the spec?\n                            NPC = rvSext(xc->readMiscReg(MISCREG_MEPC));\n                        }\n                    ', 'IsSerializeAfter', 'IsNonSpeculative', 'IsReturn'],{})
                      return Mret(mach_inst)

                    elif _FUNCT7 == 0x38:
# SystemOp::mnret(['\n                        auto isa = dynamic_cast<RiscvISA::ISA*>(\n                            xc->tcBase()->getIsaPtr());\n                        if (!isa->enableSmrnmi()) {\n                            return std::make_shared_IllegalInstFault(\n                                        "mnret requires smrnmi enabled.",\n                                        mach_inst);\n                        }\n                        if (xc->readMiscReg(MISCREG_PRV) != PRV_M) {\n                            return std::make_shared_IllegalInstFault(\n                                        "mnret at lower privilege", mach_inst);\n                            NPC = NPC;\n                        } else {\n                            NSTATUS nstatus = xc->readMiscReg(\n                                MISCREG_MNSTATUS);\n                            STATUS status = xc->readMiscReg(MISCREG_STATUS);\n                            xc->setMiscReg(MISCREG_PRV, nstatus.mnpp);\n                            if (nstatus.mnpp != PRV_M) {\n                                status.mprv = 0;\n                            }\n                            nstatus.nmie = 1;\n                            nstatus.mnpp = PRV_U;\n                            xc->setMiscReg(MISCREG_MNSTATUS, nstatus);\n                            xc->setMiscReg(MISCREG_STATUS, status);\n                            NPC = rvSext(xc->readMiscReg(MISCREG_MNEPC));\n                        }\n                    ', 'IsSerializeAfter', 'IsNonSpeculative', 'IsReturn'],{})
                      return Mnret(mach_inst)

                    elif _FUNCT7 == 0x31:
                      _FUNCT3 = FUNCT3(mach_inst)

                        if _FUNCT3 == 0x0:
# SystemOp::hfence_gvma(['\n                            auto pm = (PrivilegeMode)xc->readMiscReg(\n                                                        MISCREG_PRV);\n                            STATUS status = xc->readMiscReg(MISCREG_STATUS);\n                            MISA misa = xc->readMiscReg(MISCREG_ISA);\n\n                            if (!misa.rvh) {\n                                return std::make_shared_IllegalInstFault(\n                                                "hfence needs RVH",\n                                                mach_inst);\n                            }\n                            if (virtualizationEnabled(xc)) {\n                                return std::make_shared_VirtualInstFault(\n                                                "hfence with V=1",\n                                                mach_inst);\n                            }\n\n                            if (pm < PRV_S ||\n                                (pm == PRV_S && status.tvm == 1)) {\n                                return std::make_shared_IllegalInstFault(\n                                            "hfence in U or TVM on",\n                                            mach_inst);\n                            }\n                            xc->tcBase()->getMMUPtr()->demapPage(Rs1, Rs2);\n                            return NoFault;\n\n                        ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
                          return Hfence_gvma(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FUNCT7 == 0x33:
                      _FUNCT3 = FUNCT3(mach_inst)

                        if _FUNCT3 == 0x0:
# SystemOp::hinval_gvma(['\n                            warn("hinval_gvma unimplemented");\n                        ', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
                          return Hinval_gvma(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

                elif _FUNCT3 == 0x1:
# CSROp::csrrw(['\n                    Rd = rvSext(data);\n                    data = rvZext(Rs1);\n                ', 'RD != 0', 'true', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
                  return Csrrw(mach_inst)

                elif _FUNCT3 == 0x2:
# CSROp::csrrs(['\n                    Rd = rvSext(data);\n                    data = rvZext(data | Rs1);\n                ', 'true', 'RS1 != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
                  return Csrrs(mach_inst)

                elif _FUNCT3 == 0x3:
# CSROp::csrrc(['\n                    Rd = rvSext(data);\n                    data = rvZext(data & ~Rs1);\n                ', 'true', 'RS1 != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
                  return Csrrc(mach_inst)

                elif _FUNCT3 == 0x5:
# CSROp::csrrwi(['\n                    Rd = rvSext(data);\n                    data = rvZext(uimm);\n                ', 'RD != 0', 'true', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
                  return Csrrwi(mach_inst)

                elif _FUNCT3 == 0x6:
# CSROp::csrrsi(['\n                    Rd = rvSext(data);\n                    data = rvZext(data | uimm);\n                ', 'true', 'uimm != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
                  return Csrrsi(mach_inst)

                elif _FUNCT3 == 0x7:
# CSROp::csrrci(['\n                    Rd = rvSext(data);\n                    data = rvZext(data & ~uimm);\n                ', 'true', 'uimm != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
                  return Csrrci(mach_inst)

                elif _FUNCT3 == 0x4:
                  _FUNCT7 = FUNCT7(mach_inst)

                    if _FUNCT7 == 0x30:
                      _RS2 = RS2(mach_inst)

                        if _RS2 == 0x0:
# HyperLoad::hlv_b((['\n                        Rd_sd = Mem_sb;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
                          return Hlv_b(mach_inst)

                        elif _RS2 == 0x1:
# HyperLoad::hlv_bu((['\n                        Rd = Mem_ub;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
                          return Hlv_bu(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FUNCT7 == 0x31:
# HyperStore::hsv_b((['\n                    Mem_ub = Rs2_ub;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
                      return Hsv_b(mach_inst)

                    elif _FUNCT7 == 0x32:
                      _RS2 = RS2(mach_inst)

                        if _RS2 == 0x0:
# HyperLoad::hlv_h((['\n                        Rd_sd = Mem_sh;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
                          return Hlv_h(mach_inst)

                        elif _RS2 == 0x1:
# HyperLoad::hlv_hu((['\n                        Rd = Mem_uh;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
                          return Hlv_hu(mach_inst)

                        elif _RS2 == 0x3:
# HyperLoad::hlvx_hu((['\n                        Rd = Mem_uh;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT', 'ARCH_BITS & XlateFlags::HLVX']}))
                          return Hlvx_hu(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FUNCT7 == 0x33:
# HyperStore::hsv_h((['\n                        Mem_uh = Rs2_uh\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
                      return Hsv_h(mach_inst)

                    elif _FUNCT7 == 0x34:
                      _RS2 = RS2(mach_inst)

                        if _RS2 == 0x0:
# HyperLoad::hlv_w((['\n                        Rd_sd = Mem_sw;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
                          return Hlv_w(mach_inst)

                        elif _RS2 == 0x1:
# HyperLoad::hlv_wu((['\n                        Rd = Mem_uw;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
                          return Hlv_wu(mach_inst)

                        elif _RS2 == 0x3:
# HyperLoad::hlvx_wu((['\n                        Rd = Mem_uw;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT', 'ARCH_BITS & XlateFlags::HLVX']}))
                          return Hlvx_wu(mach_inst)

                    else:

# Unknown::unknown(([], {}))
                    return Unknown(mach_inst)

                    elif _FUNCT7 == 0x35:
# HyperStore::hsv_w((['\n                    Mem_uw = Rs2_uw;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
                      return Hsv_w(mach_inst)

                    elif _FUNCT7 == 0x36:
# HyperLoad::hlv_d((['\n                    Rd_sd = Mem_sd;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
                      return Hlv_d(mach_inst)

                    elif _FUNCT7 == 0x37:
# HyperStore::hsv_d((['\n                    Mem_ud = Rs2_ud;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
                      return Hsv_d(mach_inst)

                else:

# Unknown::unknown(([], {}))
                return Unknown(mach_inst)

            else:

# Unknown::unknown(([], {}))
            return Unknown(mach_inst)

            elif _OPCODE5 == 0x1e:
# M5Op::M5Op(([], {}))
              return M5Op(mach_inst)

        else:

# Unknown::unknown(([], {}))
        return Unknown(mach_inst)

    else:

# Unknown::unknown(([], {}))
    return Unknown(mach_inst)
        raise Exception("Can't decode instruction %#x" % mach_inst)
