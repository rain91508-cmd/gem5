from .bitfields import *
from .instructions import *


def decode(mach_inst):
    _QUADRANT = QUADRANT(mach_inst)

    if _QUADRANT == 0x0:
        _COPCODE = COPCODE(mach_inst)

        if _COPCODE == 0x0:
            return C_addi4spn(mach_inst)

        elif _COPCODE == 0x1:
            _ENABLE_ZCD = ENABLE_ZCD(mach_inst)
            if _ENABLE_ZCD == 0x1:
                return C_fld(mach_inst)
            else:
                return Unknown(mach_inst)

        elif _COPCODE == 0x2:
            return C_lw(mach_inst)

        elif _COPCODE == 0x3:
            _RVTYPE = RVTYPE(mach_inst)
            if _RVTYPE == 0x0:
                return C_flw(mach_inst)
            elif _RVTYPE == 0x1:
                return C_ld(mach_inst)
            else:
                return Unknown(mach_inst)

        elif _COPCODE == 0x4:
            _CFUNCT6LOW3 = CFUNCT6LOW3(mach_inst)

            if _CFUNCT6LOW3 == 0x0:
                return C_lbu(mach_inst)

            elif _CFUNCT6LOW3 == 0x1:
                _CFUNCT1BIT6 = CFUNCT1BIT6(mach_inst)

                if _CFUNCT1BIT6 == 0x0:
                    return C_lhu(mach_inst)

                elif _CFUNCT1BIT6 == 0x1:
                    return C_lh(mach_inst)

                else:
                    return Unknown(mach_inst)

            elif _CFUNCT6LOW3 == 0x2:
                return C_sb(mach_inst)

            elif _CFUNCT6LOW3 == 0x3:
                return C_sh(mach_inst)

            else:
                return Unknown(mach_inst)

        elif _COPCODE == 0x5:
            _ENABLE_ZCD = ENABLE_ZCD(mach_inst)

            if _ENABLE_ZCD == 0x1:
                return C_fsd(mach_inst)
            else:
                return Unknown(mach_inst)

        elif _COPCODE == 0x6:
            return C_sw(mach_inst)

        elif _COPCODE == 0x7:
            _RVTYPE = RVTYPE(mach_inst)

            if _RVTYPE == 0x0:
                return C_fsw(mach_inst)

            elif _RVTYPE == 0x1:
                return C_sd(mach_inst)

            else:
                return Unknown(mach_inst)

        else:
            return Unknown(mach_inst)

    elif _QUADRANT == 0x1:
        _COPCODE = COPCODE(mach_inst)

        if _COPCODE == 0x0:
            return C_addi(mach_inst)

        elif _COPCODE == 0x1:
            _RVTYPE = RVTYPE(mach_inst)

            if _RVTYPE == 0x0:
                return C_jal(mach_inst)

            elif _RVTYPE == 0x1:
                return C_addiw(mach_inst)

            else:
                return Unknown(mach_inst)

        elif _COPCODE == 0x2:
            return C_li(mach_inst)

        elif _COPCODE == 0x3:
            _RC1 = RC1(mach_inst)

            if _RC1 == 0x2:
                return C_addi16sp(mach_inst)

            else:
                return C_lui(mach_inst)

        elif _COPCODE == 0x4:
            _CFUNCT2HIGH = CFUNCT2HIGH(mach_inst)

            if _CFUNCT2HIGH == 0x0:
                return C_srli(mach_inst)

            elif _CFUNCT2HIGH == 0x1:
                return C_srai(mach_inst)

            elif _CFUNCT2HIGH == 0x2:
                return C_andi(mach_inst)

            elif _CFUNCT2HIGH == 0x3:
                _CFUNCT1 = CFUNCT1(mach_inst)

                if _CFUNCT1 == 0x0:
                    _CFUNCT2LOW = CFUNCT2LOW(mach_inst)

                    if _CFUNCT2LOW == 0x0:
                        return C_sub(mach_inst)

                    elif _CFUNCT2LOW == 0x1:
                        return C_xor(mach_inst)

                    elif _CFUNCT2LOW == 0x2:
                        return C_or(mach_inst)

                    elif _CFUNCT2LOW == 0x3:
                        return C_and(mach_inst)

                    else:
                        return Unknown(mach_inst)

                elif _CFUNCT1 == 0x1:
                    _CFUNCT2LOW = CFUNCT2LOW(mach_inst)

                    if _CFUNCT2LOW == 0x0:
                        _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
                            return C_subw(mach_inst)

                        else:
                            return Unknown(mach_inst)

                    elif _CFUNCT2LOW == 0x1:
                        _RVTYPE = RVTYPE(mach_inst)

                        if _RVTYPE == 0x1:
                            return C_addw(mach_inst)

                        else:
                            return Unknown(mach_inst)

                    elif _CFUNCT2LOW == 0x2:
                        return C_mul(mach_inst)

                    elif _CFUNCT2LOW == 0x3:
                        _RP2 = RP2(mach_inst)

                        if _RP2 == 0x0:
                            return C_zext_b(mach_inst)

                        elif _RP2 == 0x1:
                            return C_sext_b(mach_inst)

                        elif _RP2 == 0x2:
                            return C_zext_h(mach_inst)

                        elif _RP2 == 0x3:
                            return C_sext_h(mach_inst)

                        elif _RP2 == 0x4:
                            _RVTYPE = RVTYPE(mach_inst)

                            if _RVTYPE == 0x1:
                                return C_zext_w(mach_inst)

                            else:
                                return Unknown(mach_inst)

                        elif _RP2 == 0x5:
                            return C_not(mach_inst)

                        else:
                            return Unknown(mach_inst)

                else:
                    return Unknown(mach_inst)

        elif _COPCODE == 0x5:
            return C_j(mach_inst)

        elif _COPCODE == 0x6:
            return C_beqz(mach_inst)

        elif _COPCODE == 0x7:
            return C_bnez(mach_inst)

        else:
            return Unknown(mach_inst)

    elif _QUADRANT == 0x2:
        _COPCODE = COPCODE(mach_inst)

        if _COPCODE == 0x0:
            return C_slli(mach_inst)

        elif _COPCODE == 0x1:
            _ENABLE_ZCD = ENABLE_ZCD(mach_inst)

            if _ENABLE_ZCD == 0x1:
                return C_fldsp(mach_inst)
            else:
                return Unknown(mach_inst)

        elif _COPCODE == 0x2:
            return C_lwsp(mach_inst)

        elif _COPCODE == 0x3:
            _RVTYPE = RVTYPE(mach_inst)

            if _RVTYPE == 0x0:
                return C_flwsp(mach_inst)

            elif _RVTYPE == 0x1:
                return C_ldsp(mach_inst)

            else:
                return Unknown(mach_inst)

        elif _COPCODE == 0x4:
            _CFUNCT1 = CFUNCT1(mach_inst)

            if _CFUNCT1 == 0x0:
                _RC2 = RC2(mach_inst)

                if _RC2 == 0x0:
                    return C_jr(mach_inst)

                else:
                    return C_mv(mach_inst)

            elif _CFUNCT1 == 0x1:
                _RC2 = RC2(mach_inst)

                if _RC2 == 0x0:
                    _RC1 = RC1(mach_inst)

                    if _RC1 == 0x0:
                        return C_ebreak(mach_inst)
                    else:
                        return Unknown(mach_inst)

                else:
                    return Unknown(mach_inst)

        elif _COPCODE == 0x5:
            _ENABLE_ZCD = ENABLE_ZCD(mach_inst)

            if _ENABLE_ZCD == 0x0:
                _CFUNCT6LOW3 = CFUNCT6LOW3(mach_inst)

                if _CFUNCT6LOW3 == 0x0:
                    _JTINDEX5TO7 = JTINDEX5TO7(mach_inst)

                    if _JTINDEX5TO7 == 0x0:
                        return Cm_jt(mach_inst)
                    else:
                        return Cm_jalt(mach_inst)

                elif _CFUNCT6LOW3 == 0x3:
                    _CFUNCT2LOW = CFUNCT2LOW(mach_inst)

                    if _CFUNCT2LOW == 0x1:
                        return Cm_mvsa01(mach_inst)
                    elif _CFUNCT2LOW == 0x3:
                        return Cm_mva01s(mach_inst)
                    else:
                        return Unknown(mach_inst)

                elif _CFUNCT6LOW3 == 0x6:
                    _CFUNCT2MID = CFUNCT2MID(mach_inst)

                    if _CFUNCT2MID == 0x0:
                        return Cm_push(mach_inst)
                    elif _CFUNCT2MID == 0x2:
                        return Cm_pop(mach_inst)
                    else:
                        return Unknown(mach_inst)

                elif _CFUNCT6LOW3 == 0x7:
                    _CFUNCT2MID = CFUNCT2MID(mach_inst)

                    if _CFUNCT2MID == 0x0:
                        return Cm_popretz(mach_inst)
                    elif _CFUNCT2MID == 0x2:
                        return Cm_popret(mach_inst)
                    else:
                        return Unknown(mach_inst)

                else:
                    return Unknown(mach_inst)

            elif _ENABLE_ZCD == 0x1:
                return C_fsdsp(mach_inst)

            else:
                return Unknown(mach_inst)

        elif _COPCODE == 0x6:
            return C_swsp(mach_inst)

        elif _COPCODE == 0x7:
            _RVTYPE = RVTYPE(mach_inst)

            if _RVTYPE == 0x0:
                return C_fswsp(mach_inst)

            elif _RVTYPE == 0x1:
                return C_sdsp(mach_inst)

            else:
                return Unknown(mach_inst)

        else:
            return Unknown(mach_inst)

    elif _QUADRANT == 0x3:
        _OPCODE5 = OPCODE5(mach_inst)

        if _OPCODE5 == 0x0:
            _FUNCT3 = FUNCT3(mach_inst)

            if _FUNCT3 == 0x0:
                return Lb(mach_inst)
            elif _FUNCT3 == 0x1:
                return Lh(mach_inst)
            elif _FUNCT3 == 0x2:
                return Lw(mach_inst)
            elif _FUNCT3 == 0x3:
                _RVTYPE = RVTYPE(mach_inst)
                if _RVTYPE == 0x1:
                    return Ld(mach_inst)
                else:
                    return Unknown(mach_inst)
            elif _FUNCT3 == 0x4:
                return Lbu(mach_inst)
            elif _FUNCT3 == 0x5:
                return Lhu(mach_inst)
            elif _FUNCT3 == 0x6:
                _RVTYPE = RVTYPE(mach_inst)
                if _RVTYPE == 0x1:
                    return Lwu(mach_inst)
                else:
                    return Unknown(mach_inst)
            else:
                return Unknown(mach_inst)

        elif _OPCODE5 == 0x1:
            _FUNCT3 = FUNCT3(mach_inst)
            if _FUNCT3 == 0x1:
                return Flh(mach_inst)
            elif _FUNCT3 == 0x2:
                return Flw(mach_inst)
            elif _FUNCT3 == 0x3:
                return Fld(mach_inst)
            else:
                return Unknown(mach_inst)

        elif _OPCODE5 == 0x8:
            _FUNCT3 = FUNCT3(mach_inst)
            if _FUNCT3 == 0x0:
                return Sb(mach_inst)
            elif _FUNCT3 == 0x1:
                return Sh(mach_inst)
            elif _FUNCT3 == 0x2:
                return Sw(mach_inst)
            elif _FUNCT3 == 0x3:
                _RVTYPE = RVTYPE(mach_inst)
                if _RVTYPE == 0x1:
                    return Sd(mach_inst)
                else:
                    return Unknown(mach_inst)
            else:
                return Unknown(mach_inst)

        elif _OPCODE5 == 0x9:
            _FUNCT3 = FUNCT3(mach_inst)
            if _FUNCT3 == 0x1:
                return Fsh(mach_inst)
            elif _FUNCT3 == 0x2:
                return Fsw(mach_inst)
            elif _FUNCT3 == 0x3:
                return Fsd(mach_inst)
            else:
                return Unknown(mach_inst)

        else:
            return Unknown(mach_inst)

    else:
        return Unknown(mach_inst)
