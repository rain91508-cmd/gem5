# DO NOT EDIT
# This file was automatically generated from an ISA description:
#   riscv/isa/main.isa

from pyisa.riscv.runtime import (
    Instruction, Fault, IllegalInstFault, BreakpointFault,
    VTYPE, get_vflmul, get_sew, get_sew_from_vtype, get_vlmax, get_new_vtype, get_new_vl,
    elem_mask, read_vec_element, write_vec_element,
    bits_to_float, float_to_bits,
    bits_to_float32, float32_to_bits, bits_to_float64, float64_to_bits,
    bits_to_float16, float16_to_bits,
    MISCREG_VL, MISCREG_VTYPE, MISCREG_VLENB,
    MISCREG_PRV, MISCREG_ISA, MISCREG_STATUS,
    MISCREG_HSTATUS, MISCREG_SENVCFG,
    MISCREG_SEPC, MISCREG_VSEPC,
    MISCREG_MEPC, MISCREG_MNSTATUS, MISCREG_MNEPC,
    MISCREG_NMIE, MISCREG_NMIP,
    MISCREG_JVT, MISCREG_FFLAGS_EXE,
)
from .isa_header import *


# Decoder entrypoint
class Decoder:
    def decode_inst(self, machInst, rv_type=1):
        # Wrap machInst to provide rv_type attribute
        from pyisa.riscv.runtime import MachInstWrapper
        if isinstance(machInst, int):
            machInst = MachInstWrapper(machInst, rv_type)
        if QUADRANT(machInst) == 0:
            if COPCODE(machInst) == 0:
                
                return C_addi4spn(machInst)
                
            elif COPCODE(machInst) == 1:
                if ENABLE_ZCD(machInst) == 1:
                    
                    return C_fld(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif COPCODE(machInst) == 2:
                
                return C_lw(machInst)
                
            elif COPCODE(machInst) == 3:
                if RVTYPE(machInst) == 0:
                    
                    return C_flw(machInst)
                    
                elif RVTYPE(machInst) == 1:
                    
                    return C_ld(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif COPCODE(machInst) == 4:
                if CFUNCT6LOW3(machInst) == 0:
                    
                    return C_lbu(machInst)
                    
                elif CFUNCT6LOW3(machInst) == 1:
                    if CFUNCT1BIT6(machInst) == 0:
                        
                        return C_lhu(machInst)
                        
                    elif CFUNCT1BIT6(machInst) == 1:
                        
                        return C_lh(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif CFUNCT6LOW3(machInst) == 2:
                    
                    return C_sb(machInst)
                    
                elif CFUNCT6LOW3(machInst) == 3:
                    
                    return C_sh(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif COPCODE(machInst) == 5:
                if ENABLE_ZCD(machInst) == 1:
                    
                    return C_fsd(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif COPCODE(machInst) == 6:
                
                return C_sw(machInst)
                
            elif COPCODE(machInst) == 7:
                if RVTYPE(machInst) == 0:
                    
                    return C_fsw(machInst)
                    
                elif RVTYPE(machInst) == 1:
                    
                    return C_sd(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            else:
                return Instruction('unknown', machInst)
            
        elif QUADRANT(machInst) == 1:
            if COPCODE(machInst) == 0:
                
                return C_addi(machInst)
                
            elif COPCODE(machInst) == 1:
                if RVTYPE(machInst) == 0:
                    
                    return C_jal(machInst)
                    
                elif RVTYPE(machInst) == 1:
                    
                    return C_addiw(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif COPCODE(machInst) == 2:
                
                return C_li(machInst)
                
            elif COPCODE(machInst) == 3:
                if RC1(machInst) == 2:
                    
                    return C_addi16sp(machInst)
                    
                else:
                    
                    return C_lui(machInst)
                
            elif COPCODE(machInst) == 4:
                if CFUNCT2HIGH(machInst) == 0:
                    
                    return C_srli(machInst)
                    
                elif CFUNCT2HIGH(machInst) == 1:
                    
                    return C_srai(machInst)
                    
                elif CFUNCT2HIGH(machInst) == 2:
                    
                    return C_andi(machInst)
                    
                elif CFUNCT2HIGH(machInst) == 3:
                    if CFUNCT1(machInst) == 0:
                        if CFUNCT2LOW(machInst) == 0:
                            
                            return C_sub(machInst)
                            
                        elif CFUNCT2LOW(machInst) == 1:
                            
                            return C_xor(machInst)
                            
                        elif CFUNCT2LOW(machInst) == 2:
                            
                            return C_or(machInst)
                            
                        elif CFUNCT2LOW(machInst) == 3:
                            
                            return C_and(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif CFUNCT1(machInst) == 1:
                        if CFUNCT2LOW(machInst) == 0:
                            if RVTYPE(machInst) == 1:
                                
                                return C_subw(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif CFUNCT2LOW(machInst) == 1:
                            if RVTYPE(machInst) == 1:
                                
                                return C_addw(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif CFUNCT2LOW(machInst) == 2:
                            
                            return C_mul(machInst)
                            
                        elif CFUNCT2LOW(machInst) == 3:
                            if RP2(machInst) == 0:
                                
                                return C_zext_b(machInst)
                                
                            elif RP2(machInst) == 1:
                                
                                return C_sext_b(machInst)
                                
                            elif RP2(machInst) == 2:
                                
                                return C_zext_h(machInst)
                                
                            elif RP2(machInst) == 3:
                                
                                return C_sext_h(machInst)
                                
                            elif RP2(machInst) == 4:
                                if RVTYPE(machInst) == 1:
                                    
                                    return C_zext_w(machInst)
                                    
                                else:
                                    return Instruction('unknown', machInst)
                                
                            elif RP2(machInst) == 5:
                                
                                return C_not(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif COPCODE(machInst) == 5:
                
                return C_j(machInst)
                
            elif COPCODE(machInst) == 6:
                
                return C_beqz(machInst)
                
            elif COPCODE(machInst) == 7:
                
                return C_bnez(machInst)
                
            else:
                return Instruction('unknown', machInst)
            
        elif QUADRANT(machInst) == 2:
            if COPCODE(machInst) == 0:
                
                return C_slli(machInst)
                
            elif COPCODE(machInst) == 1:
                if ENABLE_ZCD(machInst) == 1:
                    
                    return C_fldsp(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif COPCODE(machInst) == 2:
                
                return C_lwsp(machInst)
                
            elif COPCODE(machInst) == 3:
                if RVTYPE(machInst) == 0:
                    
                    return C_flwsp(machInst)
                    
                elif RVTYPE(machInst) == 1:
                    
                    return C_ldsp(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif COPCODE(machInst) == 4:
                if CFUNCT1(machInst) == 0:
                    if RC2(machInst) == 0:
                        
                        return C_jr(machInst)
                        
                    else:
                        
                        return C_mv(machInst)
                    
                elif CFUNCT1(machInst) == 1:
                    if RC2(machInst) == 0:
                        if RC1(machInst) == 0:
                            
                            return C_ebreak(machInst)
                            
                        else:
                            
                            return C_jalr(machInst)
                        
                    else:
                        
                        return C_add(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif COPCODE(machInst) == 5:
                if ENABLE_ZCD(machInst) == 0:
                    if CFUNCT6LOW3(machInst) == 0:
                        if JTINDEX5TO7(machInst) == 0:
                            
                            return Cm_jt(machInst)
                            
                        else:
                            
                            return Cm_jalt(machInst)
                        
                    elif CFUNCT6LOW3(machInst) == 3:
                        if CFUNCT2LOW(machInst) == 1:
                            
                            return Cm_mvsa01(machInst)
                            
                        elif CFUNCT2LOW(machInst) == 3:
                            
                            return Cm_mva01s(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif CFUNCT6LOW3(machInst) == 6:
                        if CFUNCT2MID(machInst) == 0:
                            
                            return Cm_push(machInst)
                            
                        elif CFUNCT2MID(machInst) == 2:
                            
                            return Cm_pop(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif CFUNCT6LOW3(machInst) == 7:
                        if CFUNCT2MID(machInst) == 0:
                            
                            return Cm_popretz(machInst)
                            
                        elif CFUNCT2MID(machInst) == 2:
                            
                            return Cm_popret(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif ENABLE_ZCD(machInst) == 1:
                    
                    return C_fsdsp(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif COPCODE(machInst) == 6:
                
                return C_swsp(machInst)
                
            elif COPCODE(machInst) == 7:
                if RVTYPE(machInst) == 0:
                    
                    return C_fswsp(machInst)
                    
                elif RVTYPE(machInst) == 1:
                    
                    return C_sdsp(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            else:
                return Instruction('unknown', machInst)
            
        elif QUADRANT(machInst) == 3:
            if OPCODE5(machInst) == 0:
                if FUNCT3(machInst) == 0:
                    
                    return Lb(machInst)
                    
                elif FUNCT3(machInst) == 1:
                    
                    return Lh(machInst)
                    
                elif FUNCT3(machInst) == 2:
                    
                    return Lw(machInst)
                    
                elif FUNCT3(machInst) == 3:
                    if RVTYPE(machInst) == 1:
                        
                        return Ld(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 4:
                    
                    return Lbu(machInst)
                    
                elif FUNCT3(machInst) == 5:
                    
                    return Lhu(machInst)
                    
                elif FUNCT3(machInst) == 6:
                    if RVTYPE(machInst) == 1:
                        
                        return Lwu(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 1:
                if FUNCT3(machInst) == 1:
                    
                    return Flh(machInst)
                    
                elif FUNCT3(machInst) == 2:
                    
                    return Flw(machInst)
                    
                elif FUNCT3(machInst) == 3:
                    
                    return Fld(machInst)
                    
                elif FUNCT3(machInst) == 0:
                    if MOP(machInst) == 0:
                        if LUMOP(machInst) == 0:
                            if NF(machInst) == 0:
                                
                                return Vle8_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vlseg2e8_v(machInst)
                                
                            elif NF(machInst) == 2:
                                
                                return Vlseg3e8_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vlseg4e8_v(machInst)
                                
                            elif NF(machInst) == 4:
                                
                                return Vlseg5e8_v(machInst)
                                
                            elif NF(machInst) == 5:
                                
                                return Vlseg6e8_v(machInst)
                                
                            elif NF(machInst) == 6:
                                
                                return Vlseg7e8_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vlseg8e8_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif LUMOP(machInst) == 8:
                            if NF(machInst) == 0:
                                
                                return Vl1re8_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vl2re8_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vl4re8_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vl8re8_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif LUMOP(machInst) == 11:
                            
                            return Vlm_v(machInst)
                            
                        elif LUMOP(machInst) == 16:
                            if NF(machInst) == 0:
                                
                                return Vle8ff_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vlseg2e8ff_v(machInst)
                                
                            elif NF(machInst) == 2:
                                
                                return Vlseg3e8ff_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vlseg4e8ff_v(machInst)
                                
                            elif NF(machInst) == 4:
                                
                                return Vlseg5e8ff_v(machInst)
                                
                            elif NF(machInst) == 5:
                                
                                return Vlseg6e8ff_v(machInst)
                                
                            elif NF(machInst) == 6:
                                
                                return Vlseg7e8ff_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vlseg8e8ff_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 1:
                        
                        return Vluxei8_v(machInst)
                        
                    elif MOP(machInst) == 2:
                        if NF(machInst) == 0:
                            
                            return Vlse8_v(machInst)
                            
                        elif NF(machInst) == 1:
                            
                            return Vlsseg2e8_v(machInst)
                            
                        elif NF(machInst) == 2:
                            
                            return Vlsseg3e8_v(machInst)
                            
                        elif NF(machInst) == 3:
                            
                            return Vlsseg4e8_v(machInst)
                            
                        elif NF(machInst) == 4:
                            
                            return Vlsseg5e8_v(machInst)
                            
                        elif NF(machInst) == 5:
                            
                            return Vlsseg6e8_v(machInst)
                            
                        elif NF(machInst) == 6:
                            
                            return Vlsseg7e8_v(machInst)
                            
                        elif NF(machInst) == 7:
                            
                            return Vlsseg8e8_v(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 3:
                        
                        return Vloxei8_v(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 5:
                    if MOP(machInst) == 0:
                        if LUMOP(machInst) == 0:
                            if NF(machInst) == 0:
                                
                                return Vle16_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vlseg2e16_v(machInst)
                                
                            elif NF(machInst) == 2:
                                
                                return Vlseg3e16_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vlseg4e16_v(machInst)
                                
                            elif NF(machInst) == 4:
                                
                                return Vlseg5e16_v(machInst)
                                
                            elif NF(machInst) == 5:
                                
                                return Vlseg6e16_v(machInst)
                                
                            elif NF(machInst) == 6:
                                
                                return Vlseg7e16_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vlseg8e16_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif LUMOP(machInst) == 8:
                            if NF(machInst) == 0:
                                
                                return Vl1re16_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vl2re16_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vl4re16_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vl8re16_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif LUMOP(machInst) == 16:
                            if NF(machInst) == 0:
                                
                                return Vle16ff_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vlseg2e16ff_v(machInst)
                                
                            elif NF(machInst) == 2:
                                
                                return Vlseg3e16ff_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vlseg4e16ff_v(machInst)
                                
                            elif NF(machInst) == 4:
                                
                                return Vlseg5e16ff_v(machInst)
                                
                            elif NF(machInst) == 5:
                                
                                return Vlseg6e16ff_v(machInst)
                                
                            elif NF(machInst) == 6:
                                
                                return Vlseg7e16ff_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vlseg8e16ff_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 1:
                        
                        return Vluxei16_v(machInst)
                        
                    elif MOP(machInst) == 2:
                        if NF(machInst) == 0:
                            
                            return Vlse16_v(machInst)
                            
                        elif NF(machInst) == 1:
                            
                            return Vlsseg2e16_v(machInst)
                            
                        elif NF(machInst) == 2:
                            
                            return Vlsseg3e16_v(machInst)
                            
                        elif NF(machInst) == 3:
                            
                            return Vlsseg4e16_v(machInst)
                            
                        elif NF(machInst) == 4:
                            
                            return Vlsseg5e16_v(machInst)
                            
                        elif NF(machInst) == 5:
                            
                            return Vlsseg6e16_v(machInst)
                            
                        elif NF(machInst) == 6:
                            
                            return Vlsseg7e16_v(machInst)
                            
                        elif NF(machInst) == 7:
                            
                            return Vlsseg8e16_v(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 3:
                        
                        return Vloxei16_v(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 6:
                    if MOP(machInst) == 0:
                        if LUMOP(machInst) == 0:
                            if NF(machInst) == 0:
                                
                                return Vle32_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vlseg2e32_v(machInst)
                                
                            elif NF(machInst) == 2:
                                
                                return Vlseg3e32_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vlseg4e32_v(machInst)
                                
                            elif NF(machInst) == 4:
                                
                                return Vlseg5e32_v(machInst)
                                
                            elif NF(machInst) == 5:
                                
                                return Vlseg6e32_v(machInst)
                                
                            elif NF(machInst) == 6:
                                
                                return Vlseg7e32_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vlseg8e32_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif LUMOP(machInst) == 8:
                            if NF(machInst) == 0:
                                
                                return Vl1re32_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vl2re32_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vl4re32_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vl8re32_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif LUMOP(machInst) == 16:
                            if NF(machInst) == 0:
                                
                                return Vle32ff_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vlseg2e32ff_v(machInst)
                                
                            elif NF(machInst) == 2:
                                
                                return Vlseg3e32ff_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vlseg4e32ff_v(machInst)
                                
                            elif NF(machInst) == 4:
                                
                                return Vlseg5e32ff_v(machInst)
                                
                            elif NF(machInst) == 5:
                                
                                return Vlseg6e32ff_v(machInst)
                                
                            elif NF(machInst) == 6:
                                
                                return Vlseg7e32ff_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vlseg8e32ff_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 1:
                        
                        return Vluxei32_v(machInst)
                        
                    elif MOP(machInst) == 2:
                        if NF(machInst) == 0:
                            
                            return Vlse32_v(machInst)
                            
                        elif NF(machInst) == 1:
                            
                            return Vlsseg2e32_v(machInst)
                            
                        elif NF(machInst) == 2:
                            
                            return Vlsseg3e32_v(machInst)
                            
                        elif NF(machInst) == 3:
                            
                            return Vlsseg4e32_v(machInst)
                            
                        elif NF(machInst) == 4:
                            
                            return Vlsseg5e32_v(machInst)
                            
                        elif NF(machInst) == 5:
                            
                            return Vlsseg6e32_v(machInst)
                            
                        elif NF(machInst) == 6:
                            
                            return Vlsseg7e32_v(machInst)
                            
                        elif NF(machInst) == 7:
                            
                            return Vlsseg8e32_v(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 3:
                        
                        return Vloxei32_v(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 7:
                    if MOP(machInst) == 0:
                        if LUMOP(machInst) == 0:
                            if NF(machInst) == 0:
                                
                                return Vle64_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vlseg2e64_v(machInst)
                                
                            elif NF(machInst) == 2:
                                
                                return Vlseg3e64_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vlseg4e64_v(machInst)
                                
                            elif NF(machInst) == 4:
                                
                                return Vlseg5e64_v(machInst)
                                
                            elif NF(machInst) == 5:
                                
                                return Vlseg6e64_v(machInst)
                                
                            elif NF(machInst) == 6:
                                
                                return Vlseg7e64_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vlseg8e64_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif LUMOP(machInst) == 8:
                            if NF(machInst) == 0:
                                
                                return Vl1re64_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vl2re64_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vl4re64_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vl8re64_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif LUMOP(machInst) == 16:
                            if NF(machInst) == 0:
                                
                                return Vle64ff_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vlseg2e64ff_v(machInst)
                                
                            elif NF(machInst) == 2:
                                
                                return Vlseg3e64ff_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vlseg4e64ff_v(machInst)
                                
                            elif NF(machInst) == 4:
                                
                                return Vlseg5e64ff_v(machInst)
                                
                            elif NF(machInst) == 5:
                                
                                return Vlseg6e64ff_v(machInst)
                                
                            elif NF(machInst) == 6:
                                
                                return Vlseg7e64ff_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vlseg8e64ff_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 1:
                        
                        return Vluxei64_v(machInst)
                        
                    elif MOP(machInst) == 2:
                        if NF(machInst) == 0:
                            
                            return Vlse64_v(machInst)
                            
                        elif NF(machInst) == 1:
                            
                            return Vlsseg2e64_v(machInst)
                            
                        elif NF(machInst) == 2:
                            
                            return Vlsseg3e64_v(machInst)
                            
                        elif NF(machInst) == 3:
                            
                            return Vlsseg4e64_v(machInst)
                            
                        elif NF(machInst) == 4:
                            
                            return Vlsseg5e64_v(machInst)
                            
                        elif NF(machInst) == 5:
                            
                            return Vlsseg6e64_v(machInst)
                            
                        elif NF(machInst) == 6:
                            
                            return Vlsseg7e64_v(machInst)
                            
                        elif NF(machInst) == 7:
                            
                            return Vlsseg8e64_v(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 3:
                        
                        return Vloxei64_v(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 3:
                if FUNCT3(machInst) == 0:
                    
                    return Fence(machInst)
                    
                elif FUNCT3(machInst) == 1:
                    
                    return Fence_i(machInst)
                    
                elif FUNCT3(machInst) == 2:
                    if RD(machInst) == 0:
                        if FUNCT12(machInst) == 0:
                            
                            return Cbo_inval(machInst)
                            
                        elif FUNCT12(machInst) == 1:
                            
                            return Cbo_clean(machInst)
                            
                        elif FUNCT12(machInst) == 2:
                            
                            return Cbo_flush(machInst)
                            
                        elif FUNCT12(machInst) == 4:
                            
                            return Cbo_zero(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 4:
                if FUNCT3(machInst) == 1:
                    if FS3(machInst) == 0:
                        
                        return Slli(machInst)
                        
                    elif FS3(machInst) == 1:
                        if RVTYPE(machInst) == 0:
                            
                            return Zip(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FS3(machInst) == 2:
                        if FS2(machInst) == 0:
                            
                            return Sha256sum0(machInst)
                            
                        elif FS2(machInst) == 1:
                            
                            return Sha256sum1(machInst)
                            
                        elif FS2(machInst) == 2:
                            
                            return Sha256sig0(machInst)
                            
                        elif FS2(machInst) == 3:
                            
                            return Sha256sig1(machInst)
                            
                        elif FS2(machInst) == 4:
                            if RVTYPE(machInst) == 1:
                                
                                return Sha512sum0(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif FS2(machInst) == 5:
                            if RVTYPE(machInst) == 1:
                                
                                return Sha512sum1(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif FS2(machInst) == 6:
                            if RVTYPE(machInst) == 1:
                                
                                return Sha512sig0(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif FS2(machInst) == 7:
                            if RVTYPE(machInst) == 1:
                                
                                return Sha512sig1(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif FS2(machInst) == 8:
                            
                            return Sm3p0(machInst)
                            
                        elif FS2(machInst) == 9:
                            
                            return Sm3p1(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FS3(machInst) == 5:
                        
                        return Bseti(machInst)
                        
                    elif FS3(machInst) == 6:
                        if BIT24(machInst) == 0:
                            if RVTYPE(machInst) == 1:
                                
                                return Aes64im(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif BIT24(machInst) == 1:
                            if RVTYPE(machInst) == 1:
                                
                                return Aes64ks1i(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FS3(machInst) == 9:
                        
                        return Bclri(machInst)
                        
                    elif FS3(machInst) == 13:
                        
                        return Binvi(machInst)
                        
                    elif FS3(machInst) == 12:
                        if RS2(machInst) == 0:
                            
                            return Clz(machInst)
                            
                        elif RS2(machInst) == 1:
                            
                            return Ctz(machInst)
                            
                        elif RS2(machInst) == 2:
                            
                            return Cpop(machInst)
                            
                        elif RS2(machInst) == 4:
                            
                            return Sext_b(machInst)
                            
                        elif RS2(machInst) == 5:
                            
                            return Sext_h(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 0:
                    
                    return Addi(machInst)
                    
                elif FUNCT3(machInst) == 2:
                    
                    return Slti(machInst)
                    
                elif FUNCT3(machInst) == 3:
                    
                    return Sltiu(machInst)
                    
                elif FUNCT3(machInst) == 4:
                    
                    return Xori(machInst)
                    
                elif FUNCT3(machInst) == 5:
                    if FS3(machInst) == 0:
                        
                        return Srli(machInst)
                        
                    elif FS3(machInst) == 1:
                        if RVTYPE(machInst) == 0:
                            
                            return Unzip(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FS3(machInst) == 5:
                        
                        return Orc_b(machInst)
                        
                    elif FS3(machInst) == 8:
                        
                        return Srai(machInst)
                        
                    elif FS3(machInst) == 9:
                        
                        return Bexti(machInst)
                        
                    elif FS3(machInst) == 12:
                        
                        return Rori(machInst)
                        
                    elif FS3(machInst) == 13:
                        if RS2(machInst) == 24:
                            
                            return Rev8(machInst)
                            
                        elif RS2(machInst) == 7:
                            
                            return Brev8(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 6:
                    if RD(machInst) == 0:
                        if RS2(machInst) == 0:
                            
                            return Prefetch_i(machInst)
                            
                        elif RS2(machInst) == 1:
                            
                            return Prefetch_r(machInst)
                            
                        elif RS2(machInst) == 3:
                            
                            return Prefetch_w(machInst)
                            
                        else:
                            
                            return Ori_hint(machInst)
                        
                    else:
                        
                        return Ori(machInst)
                    
                elif FUNCT3(machInst) == 7:
                    
                    return Andi(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 5:
                
                return Auipc(machInst)
                
            elif OPCODE5(machInst) == 6:
                if RVTYPE(machInst) == 1:
                    if FUNCT3(machInst) == 0:
                        
                        return Addiw(machInst)
                        
                    elif FUNCT3(machInst) == 1:
                        if FS3(machInst) == 0:
                            
                            return Slliw(machInst)
                            
                        elif FS3(machInst) == 1:
                            
                            return Slli_uw(machInst)
                            
                        elif FS3(machInst) == 12:
                            if FS2(machInst) == 0:
                                
                                return Clzw(machInst)
                                
                            elif FS2(machInst) == 1:
                                
                                return Ctzw(machInst)
                                
                            elif FS2(machInst) == 2:
                                
                                return Cpopw(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FUNCT3(machInst) == 5:
                        if FS3(machInst) == 0:
                            
                            return Srliw(machInst)
                            
                        elif FS3(machInst) == 8:
                            
                            return Sraiw(machInst)
                            
                        elif FS3(machInst) == 12:
                            
                            return Roriw(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 8:
                if FUNCT3(machInst) == 0:
                    
                    return Sb(machInst)
                    
                elif FUNCT3(machInst) == 1:
                    
                    return Sh(machInst)
                    
                elif FUNCT3(machInst) == 2:
                    
                    return Sw(machInst)
                    
                elif FUNCT3(machInst) == 3:
                    if RVTYPE(machInst) == 1:
                        
                        return Sd(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 9:
                if FUNCT3(machInst) == 1:
                    
                    return Fsh(machInst)
                    
                elif FUNCT3(machInst) == 2:
                    
                    return Fsw(machInst)
                    
                elif FUNCT3(machInst) == 3:
                    
                    return Fsd(machInst)
                    
                elif FUNCT3(machInst) == 0:
                    if MOP(machInst) == 0:
                        if SUMOP(machInst) == 0:
                            if NF(machInst) == 0:
                                
                                return Vse8_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vsseg2e8_v(machInst)
                                
                            elif NF(machInst) == 2:
                                
                                return Vsseg3e8_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vsseg4e8_v(machInst)
                                
                            elif NF(machInst) == 4:
                                
                                return Vsseg5e8_v(machInst)
                                
                            elif NF(machInst) == 5:
                                
                                return Vsseg6e8_v(machInst)
                                
                            elif NF(machInst) == 6:
                                
                                return Vsseg7e8_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vsseg8e8_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif SUMOP(machInst) == 8:
                            if NF(machInst) == 0:
                                
                                return Vs1r_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vs2r_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vs4r_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vs8r_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif SUMOP(machInst) == 11:
                            
                            return Vsm_v(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 1:
                        
                        return Vsuxei8_v(machInst)
                        
                    elif MOP(machInst) == 2:
                        if NF(machInst) == 0:
                            
                            return Vsse8_v(machInst)
                            
                        elif NF(machInst) == 1:
                            
                            return Vssseg2e8_v(machInst)
                            
                        elif NF(machInst) == 2:
                            
                            return Vssseg3e8_v(machInst)
                            
                        elif NF(machInst) == 3:
                            
                            return Vssseg4e8_v(machInst)
                            
                        elif NF(machInst) == 4:
                            
                            return Vssseg5e8_v(machInst)
                            
                        elif NF(machInst) == 5:
                            
                            return Vssseg6e8_v(machInst)
                            
                        elif NF(machInst) == 6:
                            
                            return Vssseg7e8_v(machInst)
                            
                        elif NF(machInst) == 7:
                            
                            return Vssseg8e8_v(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 3:
                        
                        return Vsoxei8_v(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 5:
                    if MOP(machInst) == 0:
                        if SUMOP(machInst) == 0:
                            if NF(machInst) == 0:
                                
                                return Vse16_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vsseg2e16_v(machInst)
                                
                            elif NF(machInst) == 2:
                                
                                return Vsseg3e16_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vsseg4e16_v(machInst)
                                
                            elif NF(machInst) == 4:
                                
                                return Vsseg5e16_v(machInst)
                                
                            elif NF(machInst) == 5:
                                
                                return Vsseg6e16_v(machInst)
                                
                            elif NF(machInst) == 6:
                                
                                return Vsseg7e16_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vsseg8e16_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 1:
                        
                        return Vsuxei16_v(machInst)
                        
                    elif MOP(machInst) == 2:
                        if NF(machInst) == 0:
                            
                            return Vsse16_v(machInst)
                            
                        elif NF(machInst) == 1:
                            
                            return Vssseg2e16_v(machInst)
                            
                        elif NF(machInst) == 2:
                            
                            return Vssseg3e16_v(machInst)
                            
                        elif NF(machInst) == 3:
                            
                            return Vssseg4e16_v(machInst)
                            
                        elif NF(machInst) == 4:
                            
                            return Vssseg5e16_v(machInst)
                            
                        elif NF(machInst) == 5:
                            
                            return Vssseg6e16_v(machInst)
                            
                        elif NF(machInst) == 6:
                            
                            return Vssseg7e16_v(machInst)
                            
                        elif NF(machInst) == 7:
                            
                            return Vssseg8e16_v(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 3:
                        
                        return Vsoxei16_v(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 6:
                    if MOP(machInst) == 0:
                        if SUMOP(machInst) == 0:
                            if NF(machInst) == 0:
                                
                                return Vse32_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vsseg2e32_v(machInst)
                                
                            elif NF(machInst) == 2:
                                
                                return Vsseg3e32_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vsseg4e32_v(machInst)
                                
                            elif NF(machInst) == 4:
                                
                                return Vsseg5e32_v(machInst)
                                
                            elif NF(machInst) == 5:
                                
                                return Vsseg6e32_v(machInst)
                                
                            elif NF(machInst) == 6:
                                
                                return Vsseg7e32_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vsseg8e32_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 1:
                        
                        return Vsuxei32_v(machInst)
                        
                    elif MOP(machInst) == 2:
                        if NF(machInst) == 0:
                            
                            return Vsse32_v(machInst)
                            
                        elif NF(machInst) == 1:
                            
                            return Vssseg2e32_v(machInst)
                            
                        elif NF(machInst) == 2:
                            
                            return Vssseg3e32_v(machInst)
                            
                        elif NF(machInst) == 3:
                            
                            return Vssseg4e32_v(machInst)
                            
                        elif NF(machInst) == 4:
                            
                            return Vssseg5e32_v(machInst)
                            
                        elif NF(machInst) == 5:
                            
                            return Vssseg6e32_v(machInst)
                            
                        elif NF(machInst) == 6:
                            
                            return Vssseg7e32_v(machInst)
                            
                        elif NF(machInst) == 7:
                            
                            return Vssseg8e32_v(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 3:
                        
                        return Vsoxei32_v(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 7:
                    if MOP(machInst) == 0:
                        if SUMOP(machInst) == 0:
                            if NF(machInst) == 0:
                                
                                return Vse64_v(machInst)
                                
                            elif NF(machInst) == 1:
                                
                                return Vsseg2e64_v(machInst)
                                
                            elif NF(machInst) == 2:
                                
                                return Vsseg3e64_v(machInst)
                                
                            elif NF(machInst) == 3:
                                
                                return Vsseg4e64_v(machInst)
                                
                            elif NF(machInst) == 4:
                                
                                return Vsseg5e64_v(machInst)
                                
                            elif NF(machInst) == 5:
                                
                                return Vsseg6e64_v(machInst)
                                
                            elif NF(machInst) == 6:
                                
                                return Vsseg7e64_v(machInst)
                                
                            elif NF(machInst) == 7:
                                
                                return Vsseg8e64_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 1:
                        
                        return Vsuxei64_v(machInst)
                        
                    elif MOP(machInst) == 2:
                        if NF(machInst) == 0:
                            
                            return Vsse64_v(machInst)
                            
                        elif NF(machInst) == 1:
                            
                            return Vssseg2e64_v(machInst)
                            
                        elif NF(machInst) == 2:
                            
                            return Vssseg3e64_v(machInst)
                            
                        elif NF(machInst) == 3:
                            
                            return Vssseg4e64_v(machInst)
                            
                        elif NF(machInst) == 4:
                            
                            return Vssseg5e64_v(machInst)
                            
                        elif NF(machInst) == 5:
                            
                            return Vssseg6e64_v(machInst)
                            
                        elif NF(machInst) == 6:
                            
                            return Vssseg7e64_v(machInst)
                            
                        elif NF(machInst) == 7:
                            
                            return Vssseg8e64_v(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif MOP(machInst) == 3:
                        
                        return Vsoxei64_v(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 11:
                if FUNCT3(machInst) == 2:
                    if AMOFUNCT(machInst) == 2:
                        
                        return Lr_w(machInst)
                        
                    elif AMOFUNCT(machInst) == 3:
                        
                        return Sc_w(machInst)
                        
                    elif AMOFUNCT(machInst) == 0:
                        
                        return Amoadd_w(machInst)
                        
                    elif AMOFUNCT(machInst) == 1:
                        
                        return Amoswap_w(machInst)
                        
                    elif AMOFUNCT(machInst) == 4:
                        
                        return Amoxor_w(machInst)
                        
                    elif AMOFUNCT(machInst) == 8:
                        
                        return Amoor_w(machInst)
                        
                    elif AMOFUNCT(machInst) == 12:
                        
                        return Amoand_w(machInst)
                        
                    elif AMOFUNCT(machInst) == 16:
                        
                        return Amomin_w(machInst)
                        
                    elif AMOFUNCT(machInst) == 20:
                        
                        return Amomax_w(machInst)
                        
                    elif AMOFUNCT(machInst) == 24:
                        
                        return Amominu_w(machInst)
                        
                    elif AMOFUNCT(machInst) == 28:
                        
                        return Amomaxu_w(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 3:
                    if RVTYPE(machInst) == 1:
                        if AMOFUNCT(machInst) == 2:
                            
                            return Lr_d(machInst)
                            
                        elif AMOFUNCT(machInst) == 3:
                            
                            return Sc_d(machInst)
                            
                        elif AMOFUNCT(machInst) == 0:
                            
                            return Amoadd_d(machInst)
                            
                        elif AMOFUNCT(machInst) == 1:
                            
                            return Amoswap_d(machInst)
                            
                        elif AMOFUNCT(machInst) == 4:
                            
                            return Amoxor_d(machInst)
                            
                        elif AMOFUNCT(machInst) == 8:
                            
                            return Amoor_d(machInst)
                            
                        elif AMOFUNCT(machInst) == 12:
                            
                            return Amoand_d(machInst)
                            
                        elif AMOFUNCT(machInst) == 16:
                            
                            return Amomin_d(machInst)
                            
                        elif AMOFUNCT(machInst) == 20:
                            
                            return Amomax_d(machInst)
                            
                        elif AMOFUNCT(machInst) == 24:
                            
                            return Amominu_d(machInst)
                            
                        elif AMOFUNCT(machInst) == 28:
                            
                            return Amomaxu_d(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 12:
                if FUNCT3(machInst) == 0:
                    if KFUNCT5(machInst) == 0:
                        if BS(machInst) == 0:
                            
                            return Add(machInst)
                            
                        elif BS(machInst) == 1:
                            
                            return Sub(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 1:
                        if BS(machInst) == 0:
                            
                            return Mul(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 8:
                        if BS(machInst) == 1:
                            if RVTYPE(machInst) == 0:
                                
                                return Sha512sum0r(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 9:
                        if BS(machInst) == 1:
                            if RVTYPE(machInst) == 0:
                                
                                return Sha512sum1r(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 10:
                        if BS(machInst) == 1:
                            if RVTYPE(machInst) == 0:
                                
                                return Sha512sig0l(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 11:
                        if BS(machInst) == 1:
                            if RVTYPE(machInst) == 0:
                                
                                return Sha512sig1l(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 14:
                        if BS(machInst) == 1:
                            if RVTYPE(machInst) == 0:
                                
                                return Sha512sig0h(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 15:
                        if BS(machInst) == 1:
                            if RVTYPE(machInst) == 0:
                                
                                return Sha512sig1h(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 17:
                        if RVTYPE(machInst) == 0:
                            
                            return Aes32esi(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 19:
                        if RVTYPE(machInst) == 0:
                            
                            return Aes32esmi(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 21:
                        if RVTYPE(machInst) == 0:
                            
                            return Aes32dsi(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 23:
                        if RVTYPE(machInst) == 0:
                            
                            return Aes32dsmi(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 24:
                        
                        return Sm4ed(machInst)
                        
                    elif KFUNCT5(machInst) == 25:
                        if BS(machInst) == 0:
                            if RVTYPE(machInst) == 1:
                                
                                return Aes64es(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 26:
                        
                        return Sm4ks(machInst)
                        
                    elif KFUNCT5(machInst) == 27:
                        if BS(machInst) == 0:
                            if RVTYPE(machInst) == 1:
                                
                                return Aes64esm(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 29:
                        if BS(machInst) == 0:
                            if RVTYPE(machInst) == 1:
                                
                                return Aes64ds(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif KFUNCT5(machInst) == 31:
                        if BS(machInst) == 0:
                            if RVTYPE(machInst) == 1:
                                
                                return Aes64dsm(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif BS(machInst) == 1:
                            if RVTYPE(machInst) == 1:
                                
                                return Aes64ks2(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 1:
                    if FUNCT7(machInst) == 0:
                        
                        return Sll(machInst)
                        
                    elif FUNCT7(machInst) == 1:
                        
                        return Mulh(machInst)
                        
                    elif FUNCT7(machInst) == 5:
                        
                        return Clmul(machInst)
                        
                    elif FUNCT7(machInst) == 20:
                        
                        return Bset(machInst)
                        
                    elif FUNCT7(machInst) == 36:
                        
                        return Bclr(machInst)
                        
                    elif FUNCT7(machInst) == 48:
                        
                        return Rol(machInst)
                        
                    elif FUNCT7(machInst) == 52:
                        
                        return Binv(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 2:
                    if FUNCT7(machInst) == 0:
                        
                        return Slt(machInst)
                        
                    elif FUNCT7(machInst) == 1:
                        
                        return Mulhsu(machInst)
                        
                    elif FUNCT7(machInst) == 5:
                        
                        return Clmulr(machInst)
                        
                    elif FUNCT7(machInst) == 16:
                        
                        return Sh1add(machInst)
                        
                    elif FUNCT7(machInst) == 20:
                        
                        return Xperm4(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 3:
                    if FUNCT7(machInst) == 0:
                        
                        return Sltu(machInst)
                        
                    elif FUNCT7(machInst) == 1:
                        
                        return Mulhu(machInst)
                        
                    elif FUNCT7(machInst) == 5:
                        
                        return Clmulh(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 4:
                    if FUNCT7(machInst) == 0:
                        
                        return Xor(machInst)
                        
                    elif FUNCT7(machInst) == 1:
                        
                        return Div(machInst)
                        
                    elif FUNCT7(machInst) == 4:
                        
                        return Pack(machInst)
                        
                    elif FUNCT7(machInst) == 5:
                        
                        return Min(machInst)
                        
                    elif FUNCT7(machInst) == 16:
                        
                        return Sh2add(machInst)
                        
                    elif FUNCT7(machInst) == 20:
                        
                        return Xperm8(machInst)
                        
                    elif FUNCT7(machInst) == 32:
                        
                        return Xnor(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 5:
                    if FUNCT7(machInst) == 0:
                        
                        return Srl(machInst)
                        
                    elif FUNCT7(machInst) == 1:
                        
                        return Divu(machInst)
                        
                    elif FUNCT7(machInst) == 7:
                        
                        return Czero_eqz(machInst)
                        
                    elif FUNCT7(machInst) == 32:
                        
                        return Sra(machInst)
                        
                    elif FUNCT7(machInst) == 5:
                        
                        return Minu(machInst)
                        
                    elif FUNCT7(machInst) == 36:
                        
                        return Bext(machInst)
                        
                    elif FUNCT7(machInst) == 48:
                        
                        return Ror(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 6:
                    if FUNCT7(machInst) == 0:
                        
                        return Or(machInst)
                        
                    elif FUNCT7(machInst) == 1:
                        
                        return Rem(machInst)
                        
                    elif FUNCT7(machInst) == 5:
                        
                        return Max(machInst)
                        
                    elif FUNCT7(machInst) == 16:
                        
                        return Sh3add(machInst)
                        
                    elif FUNCT7(machInst) == 32:
                        
                        return Orn(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 7:
                    if FUNCT7(machInst) == 0:
                        
                        return And(machInst)
                        
                    elif FUNCT7(machInst) == 1:
                        
                        return Remu(machInst)
                        
                    elif FUNCT7(machInst) == 4:
                        
                        return Packh(machInst)
                        
                    elif FUNCT7(machInst) == 5:
                        
                        return Maxu(machInst)
                        
                    elif FUNCT7(machInst) == 7:
                        
                        return Czero_nez(machInst)
                        
                    elif FUNCT7(machInst) == 32:
                        
                        return Andn(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 13:
                
                return Lui(machInst)
                
            elif OPCODE5(machInst) == 14:
                if RVTYPE(machInst) == 1:
                    if FUNCT3(machInst) == 0:
                        if FUNCT7(machInst) == 0:
                            
                            return Addw(machInst)
                            
                        elif FUNCT7(machInst) == 1:
                            
                            return Mulw(machInst)
                            
                        elif FUNCT7(machInst) == 4:
                            
                            return Add_uw(machInst)
                            
                        elif FUNCT7(machInst) == 32:
                            
                            return Subw(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FUNCT3(machInst) == 1:
                        if FUNCT7(machInst) == 0:
                            
                            return Sllw(machInst)
                            
                        elif FUNCT7(machInst) == 48:
                            
                            return Rolw(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FUNCT3(machInst) == 2:
                        if FUNCT7(machInst) == 16:
                            
                            return Sh1add_uw(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FUNCT3(machInst) == 4:
                        if FUNCT7(machInst) == 1:
                            
                            return Divw(machInst)
                            
                        elif FUNCT7(machInst) == 4:
                            
                            return Packw(machInst)
                            
                        elif FUNCT7(machInst) == 16:
                            
                            return Sh2add_uw(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FUNCT3(machInst) == 5:
                        if FUNCT7(machInst) == 0:
                            
                            return Srlw(machInst)
                            
                        elif FUNCT7(machInst) == 1:
                            
                            return Divuw(machInst)
                            
                        elif FUNCT7(machInst) == 32:
                            
                            return Sraw(machInst)
                            
                        elif FUNCT7(machInst) == 48:
                            
                            return Rorw(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FUNCT3(machInst) == 6:
                        if FUNCT7(machInst) == 1:
                            
                            return Remw(machInst)
                            
                        elif FUNCT7(machInst) == 16:
                            
                            return Sh3add_uw(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FUNCT3(machInst) == 7:
                        
                        return Remuw(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 16:
                if FUNCT2(machInst) == 0:
                    
                    return Fmadd_s(machInst)
                    
                elif FUNCT2(machInst) == 1:
                    
                    return Fmadd_d(machInst)
                    
                elif FUNCT2(machInst) == 2:
                    
                    return Fmadd_h(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 17:
                if FUNCT2(machInst) == 0:
                    
                    return Fmsub_s(machInst)
                    
                elif FUNCT2(machInst) == 1:
                    
                    return Fmsub_d(machInst)
                    
                elif FUNCT2(machInst) == 2:
                    
                    return Fmsub_h(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 18:
                if FUNCT2(machInst) == 0:
                    
                    return Fnmsub_s(machInst)
                    
                elif FUNCT2(machInst) == 1:
                    
                    return Fnmsub_d(machInst)
                    
                elif FUNCT2(machInst) == 2:
                    
                    return Fnmsub_h(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 19:
                if FUNCT2(machInst) == 0:
                    
                    return Fnmadd_s(machInst)
                    
                elif FUNCT2(machInst) == 1:
                    
                    return Fnmadd_d(machInst)
                    
                elif FUNCT2(machInst) == 2:
                    
                    return Fnmadd_h(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 20:
                if FUNCT7(machInst) == 0:
                    
                    return Fadd_s(machInst)
                    
                elif FUNCT7(machInst) == 1:
                    
                    return Fadd_d(machInst)
                    
                elif FUNCT7(machInst) == 2:
                    
                    return Fadd_h(machInst)
                    
                elif FUNCT7(machInst) == 4:
                    
                    return Fsub_s(machInst)
                    
                elif FUNCT7(machInst) == 5:
                    
                    return Fsub_d(machInst)
                    
                elif FUNCT7(machInst) == 6:
                    
                    return Fsub_h(machInst)
                    
                elif FUNCT7(machInst) == 8:
                    
                    return Fmul_s(machInst)
                    
                elif FUNCT7(machInst) == 9:
                    
                    return Fmul_d(machInst)
                    
                elif FUNCT7(machInst) == 10:
                    
                    return Fmul_h(machInst)
                    
                elif FUNCT7(machInst) == 12:
                    
                    return Fdiv_s(machInst)
                    
                elif FUNCT7(machInst) == 13:
                    
                    return Fdiv_d(machInst)
                    
                elif FUNCT7(machInst) == 14:
                    
                    return Fdiv_h(machInst)
                    
                elif FUNCT7(machInst) == 16:
                    if ROUND_MODE(machInst) == 0:
                        
                        return Fsgnj_s(machInst)
                        
                    elif ROUND_MODE(machInst) == 1:
                        
                        return Fsgnjn_s(machInst)
                        
                    elif ROUND_MODE(machInst) == 2:
                        
                        return Fsgnjx_s(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 17:
                    if ROUND_MODE(machInst) == 0:
                        
                        return Fsgnj_d(machInst)
                        
                    elif ROUND_MODE(machInst) == 1:
                        
                        return Fsgnjn_d(machInst)
                        
                    elif ROUND_MODE(machInst) == 2:
                        
                        return Fsgnjx_d(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 18:
                    if ROUND_MODE(machInst) == 0:
                        
                        return Fsgnj_h(machInst)
                        
                    elif ROUND_MODE(machInst) == 1:
                        
                        return Fsgnjn_h(machInst)
                        
                    elif ROUND_MODE(machInst) == 2:
                        
                        return Fsgnjx_h(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 20:
                    if ROUND_MODE(machInst) == 0:
                        
                        return Fmin_s(machInst)
                        
                    elif ROUND_MODE(machInst) == 1:
                        
                        return Fmax_s(machInst)
                        
                    elif ROUND_MODE(machInst) == 2:
                        
                        return Fminm_s(machInst)
                        
                    elif ROUND_MODE(machInst) == 3:
                        
                        return Fmaxm_s(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 21:
                    if ROUND_MODE(machInst) == 0:
                        
                        return Fmin_d(machInst)
                        
                    elif ROUND_MODE(machInst) == 1:
                        
                        return Fmax_d(machInst)
                        
                    elif ROUND_MODE(machInst) == 2:
                        
                        return Fminm_d(machInst)
                        
                    elif ROUND_MODE(machInst) == 3:
                        
                        return Fmaxm_d(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 22:
                    if ROUND_MODE(machInst) == 0:
                        
                        return Fmin_h(machInst)
                        
                    elif ROUND_MODE(machInst) == 1:
                        
                        return Fmax_h(machInst)
                        
                    elif ROUND_MODE(machInst) == 3:
                        
                        return Fminm_h(machInst)
                        
                    elif ROUND_MODE(machInst) == 4:
                        
                        return Fmaxm_h(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 32:
                    if CONV_SGN(machInst) == 1:
                        
                        return Fcvt_s_d(machInst)
                        
                    elif CONV_SGN(machInst) == 2:
                        
                        return Fcvt_s_h(machInst)
                        
                    elif CONV_SGN(machInst) == 4:
                        
                        return Fround_s(machInst)
                        
                    elif CONV_SGN(machInst) == 5:
                        
                        return Froundnx_s(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 33:
                    if CONV_SGN(machInst) == 0:
                        
                        return Fcvt_d_s(machInst)
                        
                    elif CONV_SGN(machInst) == 2:
                        
                        return Fcvt_d_h(machInst)
                        
                    elif CONV_SGN(machInst) == 4:
                        
                        return Fround_d(machInst)
                        
                    elif CONV_SGN(machInst) == 5:
                        
                        return Froundnx_d(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 34:
                    if CONV_SGN(machInst) == 0:
                        
                        return Fcvt_h_s(machInst)
                        
                    elif CONV_SGN(machInst) == 1:
                        
                        return Fcvt_h_d(machInst)
                        
                    elif CONV_SGN(machInst) == 4:
                        
                        return Fround_h(machInst)
                        
                    elif CONV_SGN(machInst) == 5:
                        
                        return Froundnx_h(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 44:
                    
                    return Fsqrt_s(machInst)
                    
                elif FUNCT7(machInst) == 45:
                    
                    return Fsqrt_d(machInst)
                    
                elif FUNCT7(machInst) == 46:
                    
                    return Fsqrt_h(machInst)
                    
                elif FUNCT7(machInst) == 80:
                    if ROUND_MODE(machInst) == 0:
                        
                        return Fle_s(machInst)
                        
                    elif ROUND_MODE(machInst) == 1:
                        
                        return Flt_s(machInst)
                        
                    elif ROUND_MODE(machInst) == 2:
                        
                        return Feq_s(machInst)
                        
                    elif ROUND_MODE(machInst) == 4:
                        
                        return Fleq_s(machInst)
                        
                    elif ROUND_MODE(machInst) == 5:
                        
                        return Fltq_s(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 81:
                    if ROUND_MODE(machInst) == 0:
                        
                        return Fle_d(machInst)
                        
                    elif ROUND_MODE(machInst) == 1:
                        
                        return Flt_d(machInst)
                        
                    elif ROUND_MODE(machInst) == 2:
                        
                        return Feq_d(machInst)
                        
                    elif ROUND_MODE(machInst) == 4:
                        
                        return Fleq_d(machInst)
                        
                    elif ROUND_MODE(machInst) == 5:
                        
                        return Fltq_d(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 82:
                    if ROUND_MODE(machInst) == 0:
                        
                        return Fle_h(machInst)
                        
                    elif ROUND_MODE(machInst) == 1:
                        
                        return Flt_h(machInst)
                        
                    elif ROUND_MODE(machInst) == 2:
                        
                        return Feq_h(machInst)
                        
                    elif ROUND_MODE(machInst) == 4:
                        
                        return Fleq_h(machInst)
                        
                    elif ROUND_MODE(machInst) == 5:
                        
                        return Fltq_h(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 89:
                    if ROUND_MODE(machInst) == 0:
                        if RVTYPE(machInst) == 0:
                            
                            return Fmvp_d_x(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 96:
                    if CONV_SGN(machInst) == 0:
                        
                        return Fcvt_w_s(machInst)
                        
                    elif CONV_SGN(machInst) == 1:
                        
                        return Fcvt_wu_s(machInst)
                        
                    elif CONV_SGN(machInst) == 2:
                        if RVTYPE(machInst) == 1:
                            
                            return Fcvt_l_s(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif CONV_SGN(machInst) == 3:
                        if RVTYPE(machInst) == 1:
                            
                            return Fcvt_lu_s(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 97:
                    if CONV_SGN(machInst) == 0:
                        
                        return Fcvt_w_d(machInst)
                        
                    elif CONV_SGN(machInst) == 1:
                        
                        return Fcvt_wu_d(machInst)
                        
                    elif CONV_SGN(machInst) == 2:
                        if RVTYPE(machInst) == 1:
                            
                            return Fcvt_l_d(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif CONV_SGN(machInst) == 3:
                        if RVTYPE(machInst) == 1:
                            
                            return Fcvt_lu_d(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif CONV_SGN(machInst) == 8:
                        
                        return Fcvtmod_w_d(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 98:
                    if CONV_SGN(machInst) == 0:
                        
                        return Fcvt_w_h(machInst)
                        
                    elif CONV_SGN(machInst) == 1:
                        
                        return Fcvt_wu_h(machInst)
                        
                    elif CONV_SGN(machInst) == 2:
                        if RVTYPE(machInst) == 1:
                            
                            return Fcvt_l_h(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif CONV_SGN(machInst) == 3:
                        if RVTYPE(machInst) == 1:
                            
                            return Fcvt_lu_h(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 104:
                    if CONV_SGN(machInst) == 0:
                        
                        return Fcvt_s_w(machInst)
                        
                    elif CONV_SGN(machInst) == 1:
                        
                        return Fcvt_s_wu(machInst)
                        
                    elif CONV_SGN(machInst) == 2:
                        if RVTYPE(machInst) == 1:
                            
                            return Fcvt_s_l(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif CONV_SGN(machInst) == 3:
                        if RVTYPE(machInst) == 1:
                            
                            return Fcvt_s_lu(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 105:
                    if CONV_SGN(machInst) == 0:
                        
                        return Fcvt_d_w(machInst)
                        
                    elif CONV_SGN(machInst) == 1:
                        
                        return Fcvt_d_wu(machInst)
                        
                    elif CONV_SGN(machInst) == 2:
                        if RVTYPE(machInst) == 1:
                            
                            return Fcvt_d_l(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif CONV_SGN(machInst) == 3:
                        if RVTYPE(machInst) == 1:
                            
                            return Fcvt_d_lu(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 106:
                    if CONV_SGN(machInst) == 0:
                        
                        return Fcvt_h_w(machInst)
                        
                    elif CONV_SGN(machInst) == 1:
                        
                        return Fcvt_h_wu(machInst)
                        
                    elif CONV_SGN(machInst) == 2:
                        if RVTYPE(machInst) == 1:
                            
                            return Fcvt_h_l(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif CONV_SGN(machInst) == 3:
                        if RVTYPE(machInst) == 1:
                            
                            return Fcvt_h_lu(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 112:
                    if ROUND_MODE(machInst) == 0:
                        
                        return Fmv_x_w(machInst)
                        
                    elif ROUND_MODE(machInst) == 1:
                        
                        return Fclass_s(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 113:
                    if ROUND_MODE(machInst) == 0:
                        if RS2(machInst) == 0:
                            if RVTYPE(machInst) == 1:
                                
                                return Fmv_x_d(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif RS2(machInst) == 1:
                            if RVTYPE(machInst) == 0:
                                
                                return Fmvh_x_d(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif ROUND_MODE(machInst) == 1:
                        
                        return Fclass_d(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 114:
                    if ROUND_MODE(machInst) == 0:
                        
                        return Fmv_x_h(machInst)
                        
                    elif ROUND_MODE(machInst) == 1:
                        
                        return Fclass_h(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 120:
                    if ROUND_MODE(machInst) == 0:
                        if CONV_SGN(machInst) == 0:
                            
                            return Fmv_w_x(machInst)
                            
                        elif CONV_SGN(machInst) == 1:
                            
                            return Fli_s(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 121:
                    if CONV_SGN(machInst) == 0:
                        if RVTYPE(machInst) == 1:
                            
                            return Fmv_d_x(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif CONV_SGN(machInst) == 1:
                        
                        return Fli_d(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT7(machInst) == 122:
                    if CONV_SGN(machInst) == 0:
                        
                        return Fmv_h_x(machInst)
                        
                    elif CONV_SGN(machInst) == 1:
                        
                        return Fli_h(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 21:
                if FUNCT3(machInst) == 0:
                    if VFUNCT6(machInst) == 0:
                        
                        return Vadd_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 1:
                        
                        return Vandn_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 2:
                        
                        return Vsub_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 4:
                        
                        return Vminu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 5:
                        
                        return Vmin_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 6:
                        
                        return Vmaxu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 7:
                        
                        return Vmax_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 9:
                        
                        return Vand_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 10:
                        
                        return Vor_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 11:
                        
                        return Vxor_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 12:
                        
                        return Vrgather_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 14:
                        
                        return Vrgatherei16_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 16:
                        if VM(machInst) == 0:
                            
                            return Vadc_vvm(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 18:
                        if VM(machInst) == 0:
                            
                            return Vsbc_vvm(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 20:
                        
                        return Vror_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 21:
                        
                        return Vrol_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 23:
                        if VM(machInst) == 0:
                            
                            return Vmerge_vvm(machInst)
                            
                        elif VM(machInst) == 1:
                            if VS2(machInst) == 0:
                                
                                return Vmv_v_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 32:
                        
                        return Vsaddu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 33:
                        
                        return Vsadd_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 34:
                        
                        return Vssubu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 35:
                        
                        return Vssub_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 39:
                        
                        return Vsmul_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 37:
                        
                        return Vsll_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 40:
                        
                        return Vsrl_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 41:
                        
                        return Vsra_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 42:
                        
                        return Vssrl_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 43:
                        
                        return Vssra_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 48:
                        
                        return Vwredsumu_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 49:
                        
                        return Vwredsum_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 17:
                        if VM(machInst) == 0:
                            
                            return Vmadc_vvm(machInst)
                            
                        elif VM(machInst) == 1:
                            
                            return Vmadc_vv(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 19:
                        if VM(machInst) == 0:
                            
                            return Vmsbc_vvm(machInst)
                            
                        elif VM(machInst) == 1:
                            
                            return Vmsbc_vv(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 24:
                        
                        return Vmseq_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 25:
                        
                        return Vmsne_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 26:
                        
                        return Vmsltu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 27:
                        
                        return Vmslt_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 28:
                        
                        return Vmsleu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 29:
                        
                        return Vmsle_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 44:
                        
                        return Vnsrl_wv(machInst)
                        
                    elif VFUNCT6(machInst) == 45:
                        
                        return Vnsra_wv(machInst)
                        
                    elif VFUNCT6(machInst) == 46:
                        
                        return Vnclipu_wv(machInst)
                        
                    elif VFUNCT6(machInst) == 47:
                        
                        return Vnclip_wv(machInst)
                        
                    elif VFUNCT6(machInst) == 53:
                        
                        return Vwsll_vv(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 1:
                    if VFUNCT6(machInst) == 0:
                        
                        return Vfadd_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 2:
                        
                        return Vfsub_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 4:
                        
                        return Vfmin_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 6:
                        
                        return Vfmax_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 8:
                        
                        return Vfsgnj_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 9:
                        
                        return Vfsgnjn_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 10:
                        
                        return Vfsgnjx_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 1:
                        
                        return Vfredusum_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 3:
                        
                        return Vfredosum_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 5:
                        
                        return Vfredmin_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 7:
                        
                        return Vfredmax_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 16:
                        if VS1(machInst) == 0:
                            if VM(machInst) == 1:
                                
                                return Vfmv_f_s(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 18:
                        if VS1(machInst) == 0:
                            
                            return Vfcvt_xu_f_v(machInst)
                            
                        elif VS1(machInst) == 1:
                            
                            return Vfcvt_x_f_v(machInst)
                            
                        elif VS1(machInst) == 2:
                            
                            return Vfcvt_f_xu_v(machInst)
                            
                        elif VS1(machInst) == 3:
                            
                            return Vfcvt_f_x_v(machInst)
                            
                        elif VS1(machInst) == 6:
                            
                            return Vfcvt_rtz_xu_f_v(machInst)
                            
                        elif VS1(machInst) == 7:
                            
                            return Vfcvt_rtz_x_f_v(machInst)
                            
                        elif VS1(machInst) == 8:
                            
                            return Vfwcvt_xu_f_v(machInst)
                            
                        elif VS1(machInst) == 9:
                            
                            return Vfwcvt_x_f_v(machInst)
                            
                        elif VS1(machInst) == 10:
                            
                            return Vfwcvt_f_xu_v(machInst)
                            
                        elif VS1(machInst) == 11:
                            
                            return Vfwcvt_f_x_v(machInst)
                            
                        elif VS1(machInst) == 12:
                            
                            return Vfwcvt_f_f_v(machInst)
                            
                        elif VS1(machInst) == 14:
                            
                            return Vfwcvt_rtz_xu_f_v(machInst)
                            
                        elif VS1(machInst) == 15:
                            
                            return Vfwcvt_rtz_x_f_v(machInst)
                            
                        elif VS1(machInst) == 16:
                            
                            return Vfncvt_xu_f_w(machInst)
                            
                        elif VS1(machInst) == 17:
                            
                            return Vfncvt_x_f_w(machInst)
                            
                        elif VS1(machInst) == 18:
                            
                            return Vfncvt_f_xu_w(machInst)
                            
                        elif VS1(machInst) == 19:
                            
                            return Vfncvt_f_x_w(machInst)
                            
                        elif VS1(machInst) == 20:
                            
                            return Vfncvt_f_f_w(machInst)
                            
                        elif VS1(machInst) == 21:
                            
                            return Vfncvt_rod_f_f_w(machInst)
                            
                        elif VS1(machInst) == 22:
                            
                            return Vfncvt_rtz_xu_f_w(machInst)
                            
                        elif VS1(machInst) == 23:
                            
                            return Vfncvt_rtz_x_f_w(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 19:
                        if VS1(machInst) == 0:
                            
                            return Vfsqrt_v(machInst)
                            
                        elif VS1(machInst) == 4:
                            
                            return Vfrsqrt7_v(machInst)
                            
                        elif VS1(machInst) == 5:
                            
                            return Vfrec7_v(machInst)
                            
                        elif VS1(machInst) == 16:
                            
                            return Vfclass_v(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 24:
                        
                        return Vmfeq_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 25:
                        
                        return Vmfle_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 27:
                        
                        return Vmflt_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 28:
                        
                        return Vmfne_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 32:
                        
                        return Vfdiv_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 36:
                        
                        return Vfmul_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 40:
                        
                        return Vfmadd_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 41:
                        
                        return Vfnmadd_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 42:
                        
                        return Vfmsub_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 43:
                        
                        return Vfnmsub_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 44:
                        
                        return Vfmacc_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 45:
                        
                        return Vfnmacc_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 46:
                        
                        return Vfmsac_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 47:
                        
                        return Vfnmsac_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 49:
                        
                        return Vfwredusum_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 51:
                        
                        return Vfwredosum_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 48:
                        
                        return Vfwadd_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 50:
                        
                        return Vfwsub_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 52:
                        
                        return Vfwadd_wv(machInst)
                        
                    elif VFUNCT6(machInst) == 54:
                        
                        return Vfwsub_wv(machInst)
                        
                    elif VFUNCT6(machInst) == 56:
                        
                        return Vfwmul_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 60:
                        
                        return Vfwmacc_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 61:
                        
                        return Vfwnmacc_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 62:
                        
                        return Vfwmsac_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 63:
                        
                        return Vfwnmsac_vv(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 2:
                    if VFUNCT6(machInst) == 0:
                        
                        return Vredsum_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 1:
                        
                        return Vredand_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 2:
                        
                        return Vredor_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 3:
                        
                        return Vredxor_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 4:
                        
                        return Vredminu_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 5:
                        
                        return Vredmin_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 6:
                        
                        return Vredmaxu_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 7:
                        
                        return Vredmax_vs(machInst)
                        
                    elif VFUNCT6(machInst) == 8:
                        
                        return Vaaddu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 9:
                        
                        return Vaadd_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 10:
                        
                        return Vasubu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 11:
                        
                        return Vasub_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 12:
                        
                        return Vclmul_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 13:
                        
                        return Vclmulh_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 16:
                        if VS1(machInst) == 0:
                            if VM(machInst) == 1:
                                
                                return Vmv_x_s(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        elif VS1(machInst) == 16:
                            
                            return Vcpop_m(machInst)
                            
                        elif VS1(machInst) == 17:
                            
                            return Vfirst_m(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 18:
                        if VS1(machInst) == 2:
                            
                            return Vzext_vf8(machInst)
                            
                        elif VS1(machInst) == 3:
                            
                            return Vsext_vf8(machInst)
                            
                        elif VS1(machInst) == 4:
                            
                            return Vzext_vf4(machInst)
                            
                        elif VS1(machInst) == 5:
                            
                            return Vsext_vf4(machInst)
                            
                        elif VS1(machInst) == 6:
                            
                            return Vzext_vf2(machInst)
                            
                        elif VS1(machInst) == 7:
                            
                            return Vsext_vf2(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 20:
                        if VS1(machInst) == 1:
                            
                            return Vmsbf_m(machInst)
                            
                        elif VS1(machInst) == 2:
                            
                            return Vmsof_m(machInst)
                            
                        elif VS1(machInst) == 3:
                            
                            return Vmsif_m(machInst)
                            
                        elif VS1(machInst) == 16:
                            
                            return Viota_m(machInst)
                            
                        elif VS1(machInst) == 17:
                            
                            return Vid_v(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 23:
                        
                        return Vcompress_vm(machInst)
                        
                    elif VFUNCT6(machInst) == 24:
                        
                        return Vmandn_mm(machInst)
                        
                    elif VFUNCT6(machInst) == 25:
                        
                        return Vmand_mm(machInst)
                        
                    elif VFUNCT6(machInst) == 26:
                        
                        return Vmor_mm(machInst)
                        
                    elif VFUNCT6(machInst) == 27:
                        
                        return Vmxor_mm(machInst)
                        
                    elif VFUNCT6(machInst) == 28:
                        
                        return Vmorn_mm(machInst)
                        
                    elif VFUNCT6(machInst) == 29:
                        
                        return Vmnand_mm(machInst)
                        
                    elif VFUNCT6(machInst) == 30:
                        
                        return Vmnor_mm(machInst)
                        
                    elif VFUNCT6(machInst) == 31:
                        
                        return Vmxnor_mm(machInst)
                        
                    elif VFUNCT6(machInst) == 32:
                        
                        return Vdivu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 33:
                        
                        return Vdiv_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 34:
                        
                        return Vremu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 35:
                        
                        return Vrem_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 36:
                        
                        return Vmulhu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 37:
                        
                        return Vmul_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 38:
                        
                        return Vmulhsu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 39:
                        
                        return Vmulh_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 41:
                        
                        return Vmadd_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 43:
                        
                        return Vnmsub_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 45:
                        
                        return Vmacc_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 47:
                        
                        return Vnmsac_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 48:
                        
                        return Vwaddu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 49:
                        
                        return Vwadd_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 50:
                        
                        return Vwsubu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 51:
                        
                        return Vwsub_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 52:
                        
                        return Vwaddu_wv(machInst)
                        
                    elif VFUNCT6(machInst) == 53:
                        
                        return Vwadd_wv(machInst)
                        
                    elif VFUNCT6(machInst) == 54:
                        
                        return Vwsubu_wv(machInst)
                        
                    elif VFUNCT6(machInst) == 55:
                        
                        return Vwsub_wv(machInst)
                        
                    elif VFUNCT6(machInst) == 56:
                        
                        return Vwmulu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 58:
                        
                        return Vwmulsu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 59:
                        
                        return Vwmul_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 60:
                        
                        return Vwmaccu_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 61:
                        
                        return Vwmacc_vv(machInst)
                        
                    elif VFUNCT6(machInst) == 63:
                        
                        return Vwmaccsu_vv(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 3:
                    if VFUNCT6(machInst) == 0:
                        
                        return Vadd_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 3:
                        
                        return Vrsub_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 9:
                        
                        return Vand_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 10:
                        
                        return Vor_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 11:
                        
                        return Vxor_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 14:
                        
                        return Vslideup_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 15:
                        
                        return Vslidedown_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 12:
                        
                        return Vrgather_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 16:
                        if VM(machInst) == 0:
                            
                            return Vadc_vim(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) in (20, 21):
                        
                        return Vror_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 23:
                        if VM(machInst) == 0:
                            
                            return Vmerge_vim(machInst)
                            
                        elif VM(machInst) == 1:
                            
                            return Vmv_v_i(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 32:
                        
                        return Vsaddu_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 33:
                        
                        return Vsadd_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 37:
                        
                        return Vsll_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 40:
                        
                        return Vsrl_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 42:
                        
                        return Vssrl_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 41:
                        
                        return Vsra_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 43:
                        
                        return Vssra_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 39:
                        if VM(machInst) == 1:
                            if SIMM3(machInst) == 0:
                                
                                return Vmv1r_v(machInst)
                                
                            elif SIMM3(machInst) == 1:
                                
                                return Vmv2r_v(machInst)
                                
                            elif SIMM3(machInst) == 3:
                                
                                return Vmv4r_v(machInst)
                                
                            elif SIMM3(machInst) == 7:
                                
                                return Vmv8r_v(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 17:
                        if VM(machInst) == 0:
                            
                            return Vmadc_vim(machInst)
                            
                        elif VM(machInst) == 1:
                            
                            return Vmadc_vi(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 24:
                        
                        return Vmseq_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 25:
                        
                        return Vmsne_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 28:
                        
                        return Vmsleu_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 29:
                        
                        return Vmsle_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 30:
                        
                        return Vmsgtu_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 31:
                        
                        return Vmsgt_vi(machInst)
                        
                    elif VFUNCT6(machInst) == 44:
                        
                        return Vnsrl_wi(machInst)
                        
                    elif VFUNCT6(machInst) == 45:
                        
                        return Vnsra_wi(machInst)
                        
                    elif VFUNCT6(machInst) == 46:
                        
                        return Vnclipu_wi(machInst)
                        
                    elif VFUNCT6(machInst) == 47:
                        
                        return Vnclip_wi(machInst)
                        
                    elif VFUNCT6(machInst) == 53:
                        
                        return Vwsll_vi(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 4:
                    if VFUNCT6(machInst) == 0:
                        
                        return Vadd_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 1:
                        
                        return Vandn_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 2:
                        
                        return Vsub_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 3:
                        
                        return Vrsub_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 4:
                        
                        return Vminu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 5:
                        
                        return Vmin_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 6:
                        
                        return Vmaxu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 7:
                        
                        return Vmax_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 9:
                        
                        return Vand_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 10:
                        
                        return Vor_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 11:
                        
                        return Vxor_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 14:
                        
                        return Vslideup_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 15:
                        
                        return Vslidedown_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 12:
                        
                        return Vrgather_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 16:
                        if VM(machInst) == 0:
                            
                            return Vadc_vxm(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 18:
                        if VM(machInst) == 0:
                            
                            return Vsbc_vxm(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 20:
                        
                        return Vror_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 21:
                        
                        return Vrol_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 23:
                        if VM(machInst) == 0:
                            
                            return Vmerge_vxm(machInst)
                            
                        elif VM(machInst) == 1:
                            if VS2(machInst) == 0:
                                
                                return Vmv_v_x(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 32:
                        
                        return Vsaddu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 33:
                        
                        return Vsadd_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 34:
                        
                        return Vssubu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 35:
                        
                        return Vssub_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 39:
                        
                        return Vsmul_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 37:
                        
                        return Vsll_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 40:
                        
                        return Vsrl_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 41:
                        
                        return Vsra_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 42:
                        
                        return Vssrl_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 43:
                        
                        return Vssra_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 44:
                        
                        return Vnsrl_wx(machInst)
                        
                    elif VFUNCT6(machInst) == 45:
                        
                        return Vnsra_wx(machInst)
                        
                    elif VFUNCT6(machInst) == 46:
                        
                        return Vnclipu_wx(machInst)
                        
                    elif VFUNCT6(machInst) == 47:
                        
                        return Vnclip_wx(machInst)
                        
                    elif VFUNCT6(machInst) == 17:
                        if VM(machInst) == 0:
                            
                            return Vmadc_vxm(machInst)
                            
                        elif VM(machInst) == 1:
                            
                            return Vmadc_vx(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 19:
                        if VM(machInst) == 0:
                            
                            return Vmsbc_vxm(machInst)
                            
                        elif VM(machInst) == 1:
                            
                            return Vmsbc_vx(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 24:
                        
                        return Vmseq_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 25:
                        
                        return Vmsne_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 26:
                        
                        return Vmsltu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 27:
                        
                        return Vmslt_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 28:
                        
                        return Vmsleu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 29:
                        
                        return Vmsle_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 30:
                        
                        return Vmsgtu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 31:
                        
                        return Vmsgt_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 53:
                        
                        return Vwsll_vx(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 5:
                    if VFUNCT6(machInst) == 0:
                        
                        return Vfadd_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 2:
                        
                        return Vfsub_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 4:
                        
                        return Vfmin_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 6:
                        
                        return Vfmax_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 8:
                        
                        return Vfsgnj_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 9:
                        
                        return Vfsgnjn_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 10:
                        
                        return Vfsgnjx_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 14:
                        
                        return Vfslide1up_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 15:
                        
                        return Vfslide1down_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 16:
                        if VS2(machInst) == 0:
                            if VM(machInst) == 1:
                                
                                return Vfmv_s_f(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 23:
                        if VM(machInst) == 0:
                            
                            return Vfmerge_vfm(machInst)
                            
                        elif VM(machInst) == 1:
                            
                            return Vfmv_v_f(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 24:
                        
                        return Vmfeq_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 25:
                        
                        return Vmfle_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 27:
                        
                        return Vmflt_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 28:
                        
                        return Vmfne_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 29:
                        
                        return Vmfgt_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 31:
                        
                        return Vmfge_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 32:
                        
                        return Vfdiv_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 33:
                        
                        return Vfrdiv_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 36:
                        
                        return Vfmul_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 39:
                        
                        return Vfrsub_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 40:
                        
                        return Vfmadd_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 41:
                        
                        return Vfnmadd_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 42:
                        
                        return Vfmsub_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 43:
                        
                        return Vfnmsub_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 44:
                        
                        return Vfmacc_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 45:
                        
                        return Vfnmacc_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 46:
                        
                        return Vfmsac_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 47:
                        
                        return Vfnmsac_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 48:
                        
                        return Vfwadd_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 50:
                        
                        return Vfwsub_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 52:
                        
                        return Vfwadd_wf(machInst)
                        
                    elif VFUNCT6(machInst) == 54:
                        
                        return Vfwsub_wf(machInst)
                        
                    elif VFUNCT6(machInst) == 56:
                        
                        return Vfwmul_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 60:
                        
                        return Vfwmacc_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 61:
                        
                        return Vfwnmacc_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 62:
                        
                        return Vfwmsac_vf(machInst)
                        
                    elif VFUNCT6(machInst) == 63:
                        
                        return Vfwnmsac_vf(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 6:
                    if VFUNCT6(machInst) == 8:
                        
                        return Vaaddu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 9:
                        
                        return Vaadd_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 12:
                        
                        return Vclmul_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 13:
                        
                        return Vclmulh_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 14:
                        
                        return Vslide1up_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 15:
                        
                        return Vslide1down_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 16:
                        if VS2(machInst) == 0:
                            if VM(machInst) == 1:
                                
                                return Vmv_s_x(machInst)
                                
                            else:
                                return Instruction('unknown', machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif VFUNCT6(machInst) == 10:
                        
                        return Vasubu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 11:
                        
                        return Vasub_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 32:
                        
                        return Vdivu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 33:
                        
                        return Vdiv_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 34:
                        
                        return Vremu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 35:
                        
                        return Vrem_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 36:
                        
                        return Vmulhu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 37:
                        
                        return Vmul_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 38:
                        
                        return Vmulhsu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 39:
                        
                        return Vmulh_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 41:
                        
                        return Vmadd_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 43:
                        
                        return Vnmsub_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 45:
                        
                        return Vmacc_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 47:
                        
                        return Vnmsac_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 48:
                        
                        return Vwaddu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 49:
                        
                        return Vwadd_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 50:
                        
                        return Vwsubu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 51:
                        
                        return Vwsub_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 52:
                        
                        return Vwaddu_wx(machInst)
                        
                    elif VFUNCT6(machInst) == 53:
                        
                        return Vwadd_wx(machInst)
                        
                    elif VFUNCT6(machInst) == 54:
                        
                        return Vwsubu_wx(machInst)
                        
                    elif VFUNCT6(machInst) == 55:
                        
                        return Vwsub_wx(machInst)
                        
                    elif VFUNCT6(machInst) == 56:
                        
                        return Vwmulu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 58:
                        
                        return Vwmulsu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 59:
                        
                        return Vwmul_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 60:
                        
                        return Vwmaccu_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 61:
                        
                        return Vwmacc_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 62:
                        
                        return Vwmaccus_vx(machInst)
                        
                    elif VFUNCT6(machInst) == 63:
                        
                        return Vwmaccsu_vx(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 7:
                    if BIT31(machInst) == 0:
                        
                        return Vsetvli(machInst)
                        
                    elif BIT31(machInst) == 1:
                        if BIT30(machInst) == 0:
                            
                            return Vsetvl(machInst)
                            
                        elif BIT30(machInst) == 1:
                            
                            return Vsetivli(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 24:
                if FUNCT3(machInst) == 0:
                    
                    return Beq(machInst)
                    
                elif FUNCT3(machInst) == 1:
                    
                    return Bne(machInst)
                    
                elif FUNCT3(machInst) == 4:
                    
                    return Blt(machInst)
                    
                elif FUNCT3(machInst) == 5:
                    
                    return Bge(machInst)
                    
                elif FUNCT3(machInst) == 6:
                    
                    return Bltu(machInst)
                    
                elif FUNCT3(machInst) == 7:
                    
                    return Bgeu(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 25:
                if FUNCT3(machInst) == 0:
                    
                    return Jalr(machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 27:
                
                return Jal(machInst)
                
            elif OPCODE5(machInst) == 28:
                if FUNCT3(machInst) == 0:
                    if FUNCT7(machInst) == 0:
                        if RS2(machInst) == 0:
                            
                            return Ecall(machInst)
                            
                        elif RS2(machInst) == 1:
                            
                            return Ebreak(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FUNCT7(machInst) == 8:
                        if RS2(machInst) == 2:
                            
                            return Sret(machInst)
                            
                        elif RS2(machInst) == 5:
                            
                            return Wfi(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FUNCT7(machInst) == 9:
                        
                        return Sfence_vma(machInst)
                        
                    elif FUNCT7(machInst) == 11:
                        
                        return Sinval_vvma(machInst)
                        
                    elif FUNCT7(machInst) == 12:
                        if RS2(machInst) == 0:
                            
                            return Sfence_w_inval(machInst)
                            
                        elif RS2(machInst) == 1:
                            
                            return Sfence_inval_ir(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FUNCT7(machInst) == 17:
                        
                        return Hfence_vvma(machInst)
                        
                    elif FUNCT7(machInst) == 19:
                        
                        return Hinval_vvma(machInst)
                        
                    elif FUNCT7(machInst) == 24:
                        
                        return Mret(machInst)
                        
                    elif FUNCT7(machInst) == 56:
                        
                        return Mnret(machInst)
                        
                    elif FUNCT7(machInst) == 49:
                        if FUNCT3(machInst) == 0:
                            
                            return Hfence_gvma(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FUNCT7(machInst) == 51:
                        if FUNCT3(machInst) == 0:
                            
                            return Hinval_gvma(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                elif FUNCT3(machInst) == 1:
                    
                    return Csrrw(machInst)
                    
                elif FUNCT3(machInst) == 2:
                    
                    return Csrrs(machInst)
                    
                elif FUNCT3(machInst) == 3:
                    
                    return Csrrc(machInst)
                    
                elif FUNCT3(machInst) == 5:
                    
                    return Csrrwi(machInst)
                    
                elif FUNCT3(machInst) == 6:
                    
                    return Csrrsi(machInst)
                    
                elif FUNCT3(machInst) == 7:
                    
                    return Csrrci(machInst)
                    
                elif FUNCT3(machInst) == 4:
                    if FUNCT7(machInst) == 48:
                        if RS2(machInst) == 0:
                            
                            return Hlv_b(machInst)
                            
                        elif RS2(machInst) == 1:
                            
                            return Hlv_bu(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FUNCT7(machInst) == 49:
                        
                        return Hsv_b(machInst)
                        
                    elif FUNCT7(machInst) == 50:
                        if RS2(machInst) == 0:
                            
                            return Hlv_h(machInst)
                            
                        elif RS2(machInst) == 1:
                            
                            return Hlv_hu(machInst)
                            
                        elif RS2(machInst) == 3:
                            
                            return Hlvx_hu(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FUNCT7(machInst) == 51:
                        
                        return Hsv_h(machInst)
                        
                    elif FUNCT7(machInst) == 52:
                        if RS2(machInst) == 0:
                            
                            return Hlv_w(machInst)
                            
                        elif RS2(machInst) == 1:
                            
                            return Hlv_wu(machInst)
                            
                        elif RS2(machInst) == 3:
                            
                            return Hlvx_wu(machInst)
                            
                        else:
                            return Instruction('unknown', machInst)
                        
                    elif FUNCT7(machInst) == 53:
                        
                        return Hsv_w(machInst)
                        
                    elif FUNCT7(machInst) == 54:
                        
                        return Hlv_d(machInst)
                        
                    elif FUNCT7(machInst) == 55:
                        
                        return Hsv_d(machInst)
                        
                    else:
                        return Instruction('unknown', machInst)
                    
                else:
                    return Instruction('unknown', machInst)
                
            elif OPCODE5(machInst) == 30:
                
                return M5Op(machInst)
                
            else:
                return Instruction('unknown', machInst)
            
        else:
            return Instruction('unknown', machInst)
            
        
