# DO NOT EDIT
# This file was automatically generated from an ISA description:
#   riscv/isa/main.isa


    def execute(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)

            if (imm == 0)

                                                           mach_inst)
            Rp2 = rvSext(sp + imm)
        final_val = Rp2
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["c_addi4spn"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# CompressedLoad::c_fld(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Fp2_bits = Mem;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                    EA = rvSext(Rp1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    bool set_dirty = true
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }
                    Fp2_bits = Mem
        final_val = Fp2_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                    EA = rvSext(Rp1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    bool set_dirty = true
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }
                    Fp2_bits = Mem
        final_val = Fp2_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# CompressedLoad::c_lw(['\n                offset = CIMM2<1:1> << 2 |\n                         CIMM3 << 3 |\n                         CIMM2<0:0> << 6;\n            ', '\n                Rp2_sd = Mem_sw;\n            ', '\n                EA = rvSext(Rp1 + offset);\n            '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                EA = rvSext(Rp1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                Rp2 = Mem
        final_val = Rp2
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                EA = rvSext(Rp1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                Rp2 = Mem
        final_val = Rp2
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# CompressedLoad::c_flw(['\n                    offset = CIMM2<1:1> << 2 |\n                             CIMM3 << 3 |\n                             CIMM2<0:0> << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd = freg(f32(Mem_uw));\n                    Fp2_bits = fd.v;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                    EA = rvSext(Rp1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    bool set_dirty = true
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    freg_t fd = freg(f32(Mem))
                    Fp2_bits = fd.v
        final_val = Fp2_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                    EA = rvSext(Rp1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    bool set_dirty = true
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    freg_t fd = freg(f32(Mem))
                    Fp2_bits = fd.v
        final_val = Fp2_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# CompressedLoad::c_ld(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    Rp2_sd = Mem_sd;\n                ', '\n                    EA = Rp1 + offset;\n                '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                    EA = Rp1 + offset
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    Rp2 = Mem
        final_val = Rp2
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                    EA = Rp1 + offset
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    Rp2 = Mem
        final_val = Rp2
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# CompressedLoad::c_lbu(['\n                    offset = (CIMM2<0:0> << 1) | CIMM2<1:1>;\n                ', '\n                    Rp2 = Mem_ub;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                    EA = rvSext(Rp1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    Rp2 = Mem
        final_val = Rp2
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                    EA = rvSext(Rp1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    Rp2 = Mem
        final_val = Rp2
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# CompressedLoad::c_lhu(['\n                        offset = CIMM2<0:0> << 1;\n                    ', '\n                        Rp2 = Mem_uh;\n                    ', '\n                        EA = rvSext(Rp1 + offset);\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                        EA = rvSext(Rp1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                        Rp2 = Mem
        final_val = Rp2
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                        EA = rvSext(Rp1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                        Rp2 = Mem
        final_val = Rp2
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# CompressedLoad::c_lh(['\n                        offset = CIMM2<0:0> << 1;\n                    ', '\n                        Rp2_sd = Mem_sh;\n                    ', '\n                        EA = rvSext(Rp1 + offset);\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                        EA = rvSext(Rp1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                        Rp2 = Mem
        final_val = Rp2
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                        EA = rvSext(Rp1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                        Rp2 = Mem
        final_val = Rp2
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# CompressedStore::c_sb(['\n                    offset = (CIMM2<0:0> << 1) | CIMM2<1:1>;\n                ', '\n                    Mem_ub = Rp2_ub;\n                '],{'ea_code': '\n                    EA = rvSext(Rp1 + offset);\n                '})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                    EA = rvSext(Rp1 + offset)
                    Mem = Rp2
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                    EA = rvSext(Rp1 + offset)
                    Mem = Rp2
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# CompressedStore::c_sh(['\n                    offset = (CIMM2<0:0> << 1);\n                ', '\n                    Mem_uh = Rp2_uh;\n                '],{'ea_code': '\n                    EA = rvSext(Rp1 + offset);\n                '})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                    EA = rvSext(Rp1 + offset)
                    Mem = Rp2
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                    EA = rvSext(Rp1 + offset)
                    Mem = Rp2
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Unknown::unknown(([], {}))

# CompressedStore::c_fsd(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Mem = Fp2_bits;\n                ', '\n                    EA = rvSext(Rp1 + offset);\n                '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Fp2_bits = xc.get_reg_operand(self, 1)

                    EA = rvSext(Rp1 + offset)
                    bool set_dirty = false
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }
                    Mem = Fp2_bits
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Fp2_bits = xc.get_reg_operand(self, 1)

                    EA = rvSext(Rp1 + offset)
                    bool set_dirty = false
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }
                    Mem = Fp2_bits
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Unknown::unknown(([], {}))

# CompressedStore::c_sw(['\n                offset = CIMM2<1:1> << 2 |\n                         CIMM3 << 3 |\n                         CIMM2<0:0> << 6;\n            ', '\n                Mem_uw = Rp2_uw;\n            '],{'ea_code': '\n                EA = rvSext(Rp1 + offset);\n            '})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                EA = rvSext(Rp1 + offset)
                Mem = Rp2
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                EA = rvSext(Rp1 + offset)
                Mem = Rp2
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# CompressedStore::c_fsw(['\n                    offset = CIMM2<1:1> << 2 |\n                             CIMM3 << 3 |\n                             CIMM2<0:0> << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uw = unboxF32(boxF32(Fp2_bits));\n                ', '\n                    EA = rvSext(Rp1_uw + offset);\n                '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Fp2_bits = xc.get_reg_operand(self, 1)

                    EA = rvSext(Rp1 + offset)
                    bool set_dirty = false
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    Mem = unboxF32(boxF32(Fp2_bits))
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Fp2_bits = xc.get_reg_operand(self, 1)

                    EA = rvSext(Rp1 + offset)
                    bool set_dirty = false
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    Mem = unboxF32(boxF32(Fp2_bits))
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# CompressedStore::c_sd(['\n                    offset = CIMM3 << 3 | CIMM2 << 6;\n                ', '\n                    Mem_ud = Rp2_ud;\n                ', '\n                    EA = Rp1 + offset;\n                '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                    EA = Rp1 + offset
                    Mem = Rp2
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                    EA = Rp1 + offset
                    Mem = Rp2
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# CIOp::c_addi((['\n            imm = sext_6(CIMM5 | (CIMM1 << 5));\n        ', '\n            if ((RC1 == 0) != (imm == 0)) {\n                if (RC1 == 0) {\n                    // imm != 0 is HINT\n                } else {\n                    // imm == 0 is HINT\n                }\n            }\n            Rc1_sd = rvSext(Rc1_sd + imm);\n        '], {}))
    def execute(self, xc, trace_data=None):


        Rc1 = xc.get_reg_operand(self, 0)

            if ((RC1 == 0) != (imm == 0)) {
                if (RC1 == 0) {
                    // imm != 0 is HINT
# CPP:                 } else {
                    // imm == 0 is HINT
# CPP:                 }
# CPP:             }
            Rc1 = rvSext(Rc1 + imm)
        final_val = Rc1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0)]
        parts = ["c_addi"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# CJOp::c_jal((['\n                ra = rvSext(NPC);\n                NPC = rvSext(PC + imm);\n            ', 'IsDirectControl', 'IsUncondControl', 'IsCall'], {}))
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        PC = __parser_auto_pc_state.pc()
        NPC = __parser_auto_pc_state.npc()

                ra = rvSext(NPC)
                NPC = rvSext(PC + imm)
        final_val = ra
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, branch_pc):
        return branch_pc + self.imm

    def generate_disassembly(self, pc, symtab=None):
        indices = []
        parts = ["c_jal"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

    def execute(self, xc, trace_data=None):


        Rc1 = xc.get_reg_operand(self, 0)

                if (RC1 == 0) {

                            "source reg x0", mach_inst)
# CPP:                 }
                Rc1 = (int32_t)(Rc1 + imm)
        final_val = Rc1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0)]
        parts = ["c_addiw"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# CIOp::c_li((['\n            imm = sext_6(CIMM5 | (CIMM1 << 5));\n        ', '\n            // RC1 == 0 is HINT\n            Rc1_sd = imm;\n        '], {}))
    def execute(self, xc, trace_data=None):



            // RC1 == 0 is HINT
            Rc1 = imm
        final_val = Rc1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0)]
        parts = ["c_li"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

    def execute(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)

                if (imm == 0) {

                            "immediate = 0", mach_inst)
# CPP:                 }
                sp = rvSext(sp + imm)
        final_val = sp
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0)]
        parts = ["c_addi16sp"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

    def execute(self, xc, trace_data=None):



                // RC1 == 0 is HINT
                if (imm == 0) {

                            "immediate = 0", mach_inst)
# CPP:                 }
                Rc1 = imm
        final_val = Rc1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0)]
        parts = ["c_lui"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str((self.imm >> 12) & 0xFFFFF))
        return " ".join(parts)

    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                    if (rvSelect((bool)CIMM1, false)) {

                                "shmat[5] != 0", mach_inst)
# CPP:                     }
                    if (imm == 0) {
                        // C.SRLI64, HINT for RV32/RV64
# CPP:                     }
                    // The MSB can never be 1, hence no need to sign ext.
                    Rp1 = rvZext(Rp1) >> imm
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0)]
        parts = ["c_srli"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                    if (rvSelect((bool)CIMM1, false)) {

                                "shmat[5] != 0", mach_inst)
# CPP:                     }
                    if (imm == 0) {
                        // C.SRAI64, HINT for RV32/RV64
# CPP:                     }
                    Rp1 = rvSext(Rp1) >> imm
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0)]
        parts = ["c_srai"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# CIOp::c_andi(['\n                    imm = CIMM5;\n                    if (CIMM1 > 0)\n                        imm |= ~((uint64_t)0x1F);\n                ', '\n                    Rp1 = rvSext(Rp1 & imm);\n                ', 'uint64_t'],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                    Rp1 = rvSext(Rp1 & imm)
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0)]
        parts = ["c_andi"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# CompressedROp::c_sub(['\n                            Rp1 = rvSext(Rp1 - Rp2);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                            Rp1 = rvSext(Rp1 - Rp2)
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(1)]
        parts = ["c_sub"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)

# CompressedROp::c_xor(['\n                            Rp1 = rvSext(Rp1 ^ Rp2);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                            Rp1 = rvSext(Rp1 ^ Rp2)
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(1)]
        parts = ["c_xor"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)

# CompressedROp::c_or(['\n                            Rp1 = rvSext(Rp1 | Rp2);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                            Rp1 = rvSext(Rp1 | Rp2)
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(1)]
        parts = ["c_or"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)

# CompressedROp::c_and(['\n                            Rp1 = rvSext(Rp1 & Rp2);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                            Rp1 = rvSext(Rp1 & Rp2)
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(1)]
        parts = ["c_and"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# CompressedROp::c_subw(['\n                                Rp1_sd = (int32_t)Rp1_sd - Rp2_sw;\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                                Rp1 = (int32_t)Rp1 - Rp2
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(1)]
        parts = ["c_subw"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# CompressedROp::c_addw(['\n                                Rp1_sd = (int32_t)Rp1_sd + Rp2_sw;\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                                Rp1 = (int32_t)Rp1 + Rp2
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(1)]
        parts = ["c_addw"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# CompressedROp::c_mul(['\n                            Rp1_sd = rvSext(Rp1_sd * Rp2_sd);\n                        ', 'IntMultOp'],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)
        Rp2 = xc.get_reg_operand(self, 1)

                            Rp1 = rvSext(Rp1 * Rp2)
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(1)]
        parts = ["c_mul"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)

# CompressedROp::c_zext_b(['\n                                Rp1 = Rp1 & 0xFFULL;\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                                Rp1 = Rp1 & 0xFFULL
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(1)]
        parts = ["c_zext_b"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)

# CompressedROp::c_sext_b(['\n                                Rp1 = sext_8(Rp1 & 0xFFULL);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                                Rp1 = sext_8(Rp1 & 0xFFULL)
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(1)]
        parts = ["c_sext_b"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)

# CompressedROp::c_zext_h(['\n                                Rp1 = Rp1 & 0xFFFFULL;\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                                Rp1 = Rp1 & 0xFFFFULL
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(1)]
        parts = ["c_zext_h"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)

# CompressedROp::c_sext_h(['\n                                Rp1 = sext_16(Rp1 & 0xFFFFULL);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                                Rp1 = sext_16(Rp1 & 0xFFFFULL)
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(1)]
        parts = ["c_sext_h"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)

# CompressedROp::c_zext_w(['\n                                    Rp1 = bits(Rp1, 31, 0);\n                                '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                                    Rp1 = bits(Rp1, 31, 0)
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(1)]
        parts = ["c_zext_w"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# CompressedROp::c_not(['\n                                Rp1 = ~Rp1;\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rp1 = xc.get_reg_operand(self, 0)

                                Rp1 = ~Rp1
        final_val = Rp1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(1)]
        parts = ["c_not"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# CJOp::c_j((['\n            NPC = rvSext(PC + imm);\n        ', 'IsDirectControl', 'IsUncondControl'], {}))
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        PC = __parser_auto_pc_state.pc()

            NPC = rvSext(PC + imm)
        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, branch_pc):
        return branch_pc + self.imm

    def generate_disassembly(self, pc, symtab=None):
        indices = []
        parts = ["c_j"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# CBOp::c_beqz(['\n                if (rvSext(Rp1) == 0)\n                    NPC = rvSext(PC + imm);\n                else\n                    NPC = NPC;\n            ', 'IsDirectControl', 'IsCondControl'],{})
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        Rp1 = xc.get_reg_operand(self, 0)
        PC = __parser_auto_pc_state.pc()
        NPC = __parser_auto_pc_state.npc()

                if (rvSext(Rp1) == 0)
                    NPC = rvSext(PC + imm)
                else
                    NPC = NPC
        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, branch_pc):
        return branch_pc + self.imm

    def generate_disassembly(self, pc, symtab=None):
        indices = [srcRegIdx(0)]
        parts = ["c_beqz"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# CBOp::c_bnez(['\n                if (rvSext(Rp1) != 0)\n                    NPC = rvSext(PC + imm);\n                else\n                    NPC = NPC;\n            ', 'IsDirectControl', 'IsCondControl'],{})
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        Rp1 = xc.get_reg_operand(self, 0)
        PC = __parser_auto_pc_state.pc()
        NPC = __parser_auto_pc_state.npc()

                if (rvSext(Rp1) != 0)
                    NPC = rvSext(PC + imm)
                else
                    NPC = NPC
        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, branch_pc):
        return branch_pc + self.imm

    def generate_disassembly(self, pc, symtab=None):
        indices = [srcRegIdx(0)]
        parts = ["c_bnez"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

    def execute(self, xc, trace_data=None):


        Rc1 = xc.get_reg_operand(self, 0)

            if (rvSelect((bool)CIMM1, false)) {

                        "shmat[5] != 0", mach_inst)
# CPP:             }
            if (imm == 0) {
                // C.SLLI64, HINT for RV32/RV64
# CPP:             }
            // RC1 == 0 is HINT
            Rc1 = rvSext(Rc1 << imm)
        final_val = Rc1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0)]
        parts = ["c_slli"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# CompressedLoad::c_fldsp(['\n                    offset = CIMM5<4:3> << 3 |\n                             CIMM1 << 5 |\n                             CIMM5<2:0> << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Fc1_bits = Mem;\n                ', '\n                    EA = rvSext(sp + offset);\n                '],{})
    def execute(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)

                    EA = rvSext(sp + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    bool set_dirty = true
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }
                    Fc1_bits = Mem
        final_val = Fc1_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)

                    EA = rvSext(sp + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    bool set_dirty = true
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }
                    Fc1_bits = Mem
        final_val = Fc1_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

    def execute(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)

                EA = rvSext(sp + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                if (RC1 == 0) {

                            "source reg x0", mach_inst)
# CPP:                 }
                Rc1 = Mem
        final_val = Rc1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)

                EA = rvSext(sp + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                if (RC1 == 0) {

                            "source reg x0", mach_inst)
# CPP:                 }
                Rc1 = Mem
        final_val = Rc1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# CompressedLoad::c_flwsp(['\n                    offset = CIMM5<4:2> << 2 |\n                             CIMM1 << 5 |\n                             CIMM5<1:0> << 6;\n                ', '\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f32(Mem_uw));\n                    Fc1_bits = fd.v;\n                ', '\n                    EA = rvSext(sp_uw + offset);\n                '],{})
    def execute(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)

                    EA = rvSext(sp + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    bool set_dirty = true
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    freg_t fd
                    fd = freg(f32(Mem))
                    Fc1_bits = fd.v
        final_val = Fc1_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)

                    EA = rvSext(sp + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    bool set_dirty = true
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    freg_t fd
                    fd = freg(f32(Mem))
                    Fc1_bits = fd.v
        final_val = Fc1_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

    def execute(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)

                    EA = sp + offset
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    if (RC1 == 0) {

                                "source reg x0", mach_inst)
# CPP:                     }
                    Rc1 = Mem
        final_val = Rc1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)

                    EA = sp + offset
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    if (RC1 == 0) {

                                "source reg x0", mach_inst)
# CPP:                     }
                    Rc1 = Mem
        final_val = Rc1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        Rc1 = xc.get_reg_operand(self, 0)

                    if (RC1 == 0) {

                                "source reg x0", mach_inst)
# CPP:                     }
                    NPC = rvSext(Rc1 & (~0x1))
        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, tc):
        return tc.get_reg(self.src_reg_idx(0)) & ~0x1

    def generate_disassembly(self, pc, symtab=None):
        return "c_jr " + str(self.src_reg_idx(0))

# CROp::c_mv((['\n                    // RC1 == 0 is HINT\n                    Rc1 = rvSext(Rc2);\n                '], {}))
    def execute(self, xc, trace_data=None):


        Rc2 = xc.get_reg_operand(self, 0)

                    // RC1 == 0 is HINT
                    Rc1 = rvSext(Rc2)
        final_val = Rc1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def execute(self, xc, trace_data=None):



                        MISA misa = xc->readMiscReg(MISCREG_ISA)
                        bool virtualized = misa.rvh ?
                            virtualizationEnabled(xc) : false
# CPP:                         // NB: Semihosting spec requires uncompressed ebreak,
                        // so this instruction does not check for semihosting.

                            xc->pcState(), virtualized)
        return None

# CJump::c_jalr((['\n                        ra = rvSext(NPC);\n                        NPC = rvSext(Rc1 & (~0x1));\n                    ', 'IsIndirectControl', 'IsUncondControl', 'IsCall'], {}))
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        Rc1 = xc.get_reg_operand(self, 0)
        NPC = __parser_auto_pc_state.npc()

                        ra = rvSext(NPC)
                        NPC = rvSext(Rc1 & (~0x1))
        final_val = ra
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, tc):
        return tc.get_reg(self.src_reg_idx(0)) & ~0x1

    def generate_disassembly(self, pc, symtab=None):
        return "c_jalr " + str(self.src_reg_idx(0))

# CompressedROp::c_add((['\n                    // RC1 == 0 is HINT\n                    Rc1_sd = rvSext(Rc1_sd + Rc2_sd);\n                '], {}))
    def execute(self, xc, trace_data=None):


        Rc1 = xc.get_reg_operand(self, 0)
        Rc2 = xc.get_reg_operand(self, 1)

                    // RC1 == 0 is HINT
                    Rc1 = rvSext(Rc1 + Rc2)
        final_val = Rc1
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(1)]
        parts = ["c_add"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# CmJalt::cm_jt((['\n                            NPC = rvSext((base + imm) & (~0x1));\n                        ', 'IsIndirectControl', 'IsUncondControl'], {}))
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        PC = __parser_auto_pc_state.pc()

    ZcmtSecondFetch = true
    ZcmtPC = PC
                            NPC = rvSext((base + imm) & (~0x1))
        __parser_auto_pc_state.npc(NPC)
        __parser_auto_pc_state.zcmtSecondFetch(ZcmtSecondFetch)
        __parser_auto_pc_state.zcmtPc(ZcmtPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, tc):
        return tc.get_reg(self.src_reg_idx(0)) & ~0x1

# CmJalt::cm_jalt((['\n                            ra = rvSext(NPC);\n                            NPC = rvSext((base + imm) & (~0x1));\n                        ', 'IsIndirectControl', 'IsUncondControl', 'IsCall'], {}))
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        PC = __parser_auto_pc_state.pc()
        NPC = __parser_auto_pc_state.npc()

    ZcmtSecondFetch = true
    ZcmtPC = PC
                            ra = rvSext(NPC)
                            NPC = rvSext((base + imm) & (~0x1))
        final_val = ra
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        __parser_auto_pc_state.npc(NPC)
        __parser_auto_pc_state.zcmtSecondFetch(ZcmtSecondFetch)
        __parser_auto_pc_state.zcmtPc(ZcmtPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, tc):
        return tc.get_reg(self.src_reg_idx(0)) & ~0x1

# CmMvsa01::cm_mvsa01(([], {}))

# CPP:     std::string
    Cm_mvsa01::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(StackRegs[mach_inst.r1s])
            << ", " << registerName(StackRegs[mach_inst.r2s])
        return ss.str()
# CPP:     }

    Fault
    Cm_mvsa01MvMicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {

        CmPushReg = xc.get_reg_operand(self, 0)
        CmPopReg = CmPushReg;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_mvsa01MvMicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(destRegIdx(0)) << ", "
            << registerName(srcRegIdx(0))
        return ss.str()
# CPP:     }

# CmMva01s::cm_mva01s(([], {}))

# CPP:     std::string
    Cm_mva01s::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(StackRegs[mach_inst.r1s])
            << ", " << registerName(StackRegs[mach_inst.r2s])
        return ss.str()
# CPP:     }

    Fault
    Cm_mva01sMvMicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {

        CmPushReg = xc.get_reg_operand(self, 0)
        CmPopReg = CmPushReg;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_mva01sMvMicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(destRegIdx(0)) << ", "
            << registerName(srcRegIdx(0))
        return ss.str()
# CPP:     }

# Unknown::unknown(([], {}))

# CmPush::cm_push(([], {}))
    def execute(self, xc, trace_data=None):




        return None

    Fault
    Cm_push32MicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        CmPushReg = xc.get_reg_operand(self, 1)
        EA = rvSext(sp + offset);
        Mem = CmPushReg;
# CPP:         {
            Fault fault =
                writeMemAtomicLE(xc, traceData, Mem, EA, memAccessFlags,
                        nullptr)
            if (fault != NoFault)
                return fault
# CPP:         }


        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_push32MicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(srcRegIdx(1)) << ", " <<
            offset << '(' << registerName(srcRegIdx(0)) << ')'
        return ss.str()
# CPP:     }

    Fault
    Cm_push32MicroInst::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        CmPushReg = xc.get_reg_operand(self, 1)
        EA = rvSext(sp + offset);
        Mem = CmPushReg;
# CPP:         {
            Fault fault = writeMemTimingLE(xc, traceData, Mem, EA,
                memAccessFlags, nullptr)
            if (fault != NoFault)
                return fault
# CPP:         }


        return NoFault
# CPP:     }

    Fault
    Cm_push32MicroInst::completeAcc(PacketPtr pkt, ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        return NoFault
# CPP:     }

    Fault
    Cm_push64MicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        CmPushReg = xc.get_reg_operand(self, 1)
        EA = rvSext(sp + offset);
        Mem = CmPushReg;
# CPP:         {
            Fault fault =
                writeMemAtomicLE(xc, traceData, Mem, EA, memAccessFlags,
                        nullptr)
            if (fault != NoFault)
                return fault
# CPP:         }


        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_push64MicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(srcRegIdx(1)) << ", " <<
            offset << '(' << registerName(srcRegIdx(0)) << ')'
        return ss.str()
# CPP:     }

    Fault
    Cm_push64MicroInst::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        CmPushReg = xc.get_reg_operand(self, 1)
        EA = rvSext(sp + offset);
        Mem = CmPushReg;
# CPP:         {
            Fault fault = writeMemTimingLE(xc, traceData, Mem, EA,
                memAccessFlags, nullptr)
            if (fault != NoFault)
                return fault
# CPP:         }


        return NoFault
# CPP:     }

    Fault
    Cm_push64MicroInst::completeAcc(PacketPtr pkt, ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        return NoFault
# CPP:     }

    Fault
    Cm_pushSpAdjMicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {

        sp = xc.get_reg_operand(self, 0)
        spd = rvSext(sp + adj);
        final_val = spd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_pushSpAdjMicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(destRegIdx(0)) << ", "
            << registerName(srcRegIdx(0)) << ", " << adj
        return ss.str()
# CPP:     }

# CmPop::cm_pop(([], {}))
    def execute(self, xc, trace_data=None):




        return None

    def branch_target(self, tc):
        return tc.get_reg(self.src_reg_idx(0)) & ~0x1

    Fault
    Cm_pop32MicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        EA = rvSext(sp + offset);
# CPP:         {
            Fault fault =
                readMemAtomicLE(xc, traceData, EA, Mem, memAccessFlags)
            if (fault != NoFault)
                return fault
# CPP:         }

        CmPopReg = Mem;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_pop32MicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(destRegIdx(0)) << ", " <<
            offset << '(' << registerName(srcRegIdx(0)) << ')'
        return ss.str()
# CPP:     }

    Fault
    Cm_pop32MicroInst::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        EA = rvSext(sp + offset);
        return initiateMemRead(xc, traceData, EA, Mem, memAccessFlags)
# CPP:     }

    Fault
    Cm_pop32MicroInst::completeAcc(PacketPtr pkt, ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
        CmPopReg = Mem;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

    Fault
    Cm_pop64MicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        EA = rvSext(sp + offset);
# CPP:         {
            Fault fault =
                readMemAtomicLE(xc, traceData, EA, Mem, memAccessFlags)
            if (fault != NoFault)
                return fault
# CPP:         }

        CmPopReg = Mem;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_pop64MicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(destRegIdx(0)) << ", " <<
            offset << '(' << registerName(srcRegIdx(0)) << ')'
        return ss.str()
# CPP:     }

    Fault
    Cm_pop64MicroInst::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        EA = rvSext(sp + offset);
        return initiateMemRead(xc, traceData, EA, Mem, memAccessFlags)
# CPP:     }

    Fault
    Cm_pop64MicroInst::completeAcc(PacketPtr pkt, ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
        CmPopReg = Mem;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

    Fault
    Cm_popSpAdjMicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {

        sp = xc.get_reg_operand(self, 0)
        spd = rvSext(sp + adj);
        final_val = spd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_popSpAdjMicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(destRegIdx(0)) << ", "
            << registerName(srcRegIdx(0)) << ", " << adj
        return ss.str()
# CPP:     }

# Unknown::unknown(([], {}))

# CmPop::cm_popretz(([], {'is_ret': 'True', 'has_a0': 'True'}))
    def execute(self, xc, trace_data=None):




        return None

    def branch_target(self, tc):
        return tc.get_reg(self.src_reg_idx(0)) & ~0x1

    Fault
    Cm_popretz32MicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        EA = rvSext(sp + offset);
# CPP:         {
            Fault fault =
                readMemAtomicLE(xc, traceData, EA, Mem, memAccessFlags)
            if (fault != NoFault)
                return fault
# CPP:         }

        CmPopReg = Mem;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_popretz32MicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(destRegIdx(0)) << ", " <<
            offset << '(' << registerName(srcRegIdx(0)) << ')'
        return ss.str()
# CPP:     }

    Fault
    Cm_popretz32MicroInst::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        EA = rvSext(sp + offset);
        return initiateMemRead(xc, traceData, EA, Mem, memAccessFlags)
# CPP:     }

    Fault
    Cm_popretz32MicroInst::completeAcc(PacketPtr pkt, ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
        CmPopReg = Mem;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

    Fault
    Cm_popretz64MicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        EA = rvSext(sp + offset);
# CPP:         {
            Fault fault =
                readMemAtomicLE(xc, traceData, EA, Mem, memAccessFlags)
            if (fault != NoFault)
                return fault
# CPP:         }

        CmPopReg = Mem;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_popretz64MicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(destRegIdx(0)) << ", " <<
            offset << '(' << registerName(srcRegIdx(0)) << ')'
        return ss.str()
# CPP:     }

    Fault
    Cm_popretz64MicroInst::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        EA = rvSext(sp + offset);
        return initiateMemRead(xc, traceData, EA, Mem, memAccessFlags)
# CPP:     }

    Fault
    Cm_popretz64MicroInst::completeAcc(PacketPtr pkt, ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
        CmPopReg = Mem;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

    Fault
    Cm_popretzSpAdjMicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {

        sp = xc.get_reg_operand(self, 0)
        spd = rvSext(sp + adj);
        final_val = spd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_popretzSpAdjMicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(destRegIdx(0)) << ", "
            << registerName(srcRegIdx(0)) << ", " << adj
        return ss.str()
# CPP:     }

    Fault
    Cm_popretzMvMicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {

        CmPushReg = xc.get_reg_operand(self, 0)
        CmPopReg = CmPushReg;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_popretzMvMicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(destRegIdx(0)) << ", "
            << registerName(srcRegIdx(0))
        return ss.str()
# CPP:     }

    Fault
    Cm_popretzRetMicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        ra = xc.get_reg_operand(self, 0)
        NPC = rvSext(ra & (~0x1));
        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return NoFault
# CPP:     }

# CPP:     std::unique_ptr_PCStateBase
    Cm_popretzRetMicroInst::branchTarget(ThreadContext *tc) const
# CPP:     {
        PCStateBase *pc_ptr = tc->pcState().clone()
        pc_ptr->as_PCState().set(rvSext(tc->getReg(srcRegIdx(0)) & ~0x1))
        return std::unique_ptr_PCStateBase{pc_ptr}
# CPP:     }

# CPP:     std::string
    Cm_popretzRetMicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(srcRegIdx(0))
        return ss.str()
# CPP:     }

# CmPop::cm_popret(([], {'is_ret': 'True'}))
    def execute(self, xc, trace_data=None):




        return None

    def branch_target(self, tc):
        return tc.get_reg(self.src_reg_idx(0)) & ~0x1

    Fault
    Cm_popret32MicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        EA = rvSext(sp + offset);
# CPP:         {
            Fault fault =
                readMemAtomicLE(xc, traceData, EA, Mem, memAccessFlags)
            if (fault != NoFault)
                return fault
# CPP:         }

        CmPopReg = Mem;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_popret32MicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(destRegIdx(0)) << ", " <<
            offset << '(' << registerName(srcRegIdx(0)) << ')'
        return ss.str()
# CPP:     }

    Fault
    Cm_popret32MicroInst::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        EA = rvSext(sp + offset);
        return initiateMemRead(xc, traceData, EA, Mem, memAccessFlags)
# CPP:     }

    Fault
    Cm_popret32MicroInst::completeAcc(PacketPtr pkt, ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
        CmPopReg = Mem;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

    Fault
    Cm_popret64MicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        EA = rvSext(sp + offset);
# CPP:         {
            Fault fault =
                readMemAtomicLE(xc, traceData, EA, Mem, memAccessFlags)
            if (fault != NoFault)
                return fault
# CPP:         }

        CmPopReg = Mem;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_popret64MicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(destRegIdx(0)) << ", " <<
            offset << '(' << registerName(srcRegIdx(0)) << ')'
        return ss.str()
# CPP:     }

    Fault
    Cm_popret64MicroInst::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        sp = xc.get_reg_operand(self, 0)
        EA = rvSext(sp + offset);
        return initiateMemRead(xc, traceData, EA, Mem, memAccessFlags)
# CPP:     }

    Fault
    Cm_popret64MicroInst::completeAcc(PacketPtr pkt, ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
        CmPopReg = Mem;
        final_val = CmPopReg
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

    Fault
    Cm_popretSpAdjMicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {

        sp = xc.get_reg_operand(self, 0)
        spd = rvSext(sp + adj);
        final_val = spd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# CPP:     std::string
    Cm_popretSpAdjMicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(destRegIdx(0)) << ", "
            << registerName(srcRegIdx(0)) << ", " << adj
        return ss.str()
# CPP:     }

    Fault
    Cm_popretRetMicroInst::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        ra = xc.get_reg_operand(self, 0)
        NPC = rvSext(ra & (~0x1));
        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return NoFault
# CPP:     }

# CPP:     std::unique_ptr_PCStateBase
    Cm_popretRetMicroInst::branchTarget(ThreadContext *tc) const
# CPP:     {
        PCStateBase *pc_ptr = tc->pcState().clone()
        pc_ptr->as_PCState().set(rvSext(tc->getReg(srcRegIdx(0)) & ~0x1))
        return std::unique_ptr_PCStateBase{pc_ptr}
# CPP:     }

# CPP:     std::string
    Cm_popretRetMicroInst::generateDisassembly(
        Addr pc, const loader::SymbolTable *symtab) const
# CPP:     {
# CPP:         std::stringstream ss
        ss << mnemonic << ' ' << registerName(srcRegIdx(0))
        return ss.str()
# CPP:     }

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# CompressedStore::c_fsdsp(['\n                    offset = CIMM6<5:3> << 3 |\n                             CIMM6<2:0> << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n                    Mem_ud = Fc2_bits;\n                ', '\n                    EA = rvSext(sp + offset);\n                '],{})
    def execute(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)
        Fc2_bits = xc.get_reg_operand(self, 1)

                    EA = rvSext(sp + offset)
                    bool set_dirty = false
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }
                    Mem = Fc2_bits
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)
        Fc2_bits = xc.get_reg_operand(self, 1)

                    EA = rvSext(sp + offset)
                    bool set_dirty = false
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }
                    Mem = Fc2_bits
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Unknown::unknown(([], {}))

# CompressedStore::c_swsp(['\n                offset = CIMM6<5:2> << 2 |\n                         CIMM6<1:0> << 6;\n            ', '\n                Mem_uw = Rc2_uw;\n            ', '\n                EA = rvSext(sp + offset);\n            '],{})
    def execute(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)
        Rc2 = xc.get_reg_operand(self, 1)

                EA = rvSext(sp + offset)
                Mem = Rc2
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)
        Rc2 = xc.get_reg_operand(self, 1)

                EA = rvSext(sp + offset)
                Mem = Rc2
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# CompressedStore::c_fswsp(['\n                    offset = CIMM6<5:2> << 2 |\n                             CIMM6<1:0> << 6;\n                ', '\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uw = unboxF32(boxF32(Fc2_bits));\n                ', '\n                    EA = rvSext(sp_uw + offset);\n                '],{})
    def execute(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)
        Fc2_bits = xc.get_reg_operand(self, 1)

                    EA = rvSext(sp + offset)
                    bool set_dirty = false
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    Mem = unboxF32(boxF32(Fc2_bits))
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)
        Fc2_bits = xc.get_reg_operand(self, 1)

                    EA = rvSext(sp + offset)
                    bool set_dirty = false
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    Mem = unboxF32(boxF32(Fc2_bits))
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# CompressedStore::c_sdsp(['\n                    offset = CIMM6<5:3> << 3 |\n                             CIMM6<2:0> << 6;\n                ', '\n                    Mem = Rc2;\n                ', '\n                    EA = sp + offset;\n                '],{})
    def execute(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)
        Rc2 = xc.get_reg_operand(self, 1)

                    EA = sp + offset
                    Mem = Rc2
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        sp = xc.get_reg_operand(self, 0)
        Rc2 = xc.get_reg_operand(self, 1)

                    EA = sp + offset
                    Mem = Rc2
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Load::lb(['\n                    Rd_sd = Mem_sb;\n                '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Load::lh(['\n                    Rd_sd = Mem_sh;\n                '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Load::lw(['\n                    Rd_sd = Mem_sw;\n                '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Load::ld(['\n                        Rd_sd = Mem_sd;\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Load::lbu(['\n                    Rd = Mem_ub;\n                '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Load::lhu(['\n                    Rd = Mem_uh;\n                '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Load::lwu(['\n                        Rd = Mem_uw;\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Load::flh(['\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f16(Mem_uh));\n                    Fd_bits = fd.v;\n                '],{'inst_flags': 'FloatMemReadOp'})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    bool set_dirty = true
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    freg_t fd
                    fd = freg(f16(Mem))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    bool set_dirty = true
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    freg_t fd
                    fd = freg(f16(Mem))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Load::flw(['\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f32(Mem_uw));\n                    Fd_bits = fd.v;\n                '],{'inst_flags': 'FloatMemReadOp'})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    bool set_dirty = true
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    freg_t fd
                    fd = freg(f32(Mem))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    bool set_dirty = true
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    freg_t fd
                    fd = freg(f32(Mem))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Load::fld(['\n                    bool set_dirty = true;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    freg_t fd;\n                    fd = freg(f64(Mem));\n                    Fd_bits = fd.v;\n                '],{'inst_flags': 'FloatMemReadOp'})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    bool set_dirty = true
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    freg_t fd
                    fd = freg(f64(Mem))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    bool set_dirty = true
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    freg_t fd
                    fd = freg(f64(Mem))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# VleOp::vle8_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))




# VlSegOp::vlseg2e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg3e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg4e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg5e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg6e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg7e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg8e8_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# Unknown::unknown(([], {}))

# VlWholeOp::vl1re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# VlWholeOp::vl2re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# VlWholeOp::vl4re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# VlWholeOp::vl8re8_v(['\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# Unknown::unknown(([], {}))

# VlmOp::vlm_v((['\n                        Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                    '], {'inst_flags': 'SimdUnitStrideMaskLoadOp'}))

# VleOp::vle8ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))




# VlSegOp::vlseg2e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg3e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg4e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg5e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg6e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg7e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg8e8ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ub[i] = Mem_vc.as_uint8_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VlIndexOp::vluxei8_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))




# VlStrideOp::vlse8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})




# VlStrideOp::vlsseg2e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg3e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg4e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg5e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg6e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg7e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg8e8_v(['\n                            Vd_ub[microIdx] = Mem_vc.as_uint8_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# Unknown::unknown(([], {}))

# VlIndexOp::vloxei8_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))




# Unknown::unknown(([], {}))

# VleOp::vle16_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))




# VlSegOp::vlseg2e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg3e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg4e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg5e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg6e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg7e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg8e16_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# Unknown::unknown(([], {}))

# VlWholeOp::vl1re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# VlWholeOp::vl2re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# VlWholeOp::vl4re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# VlWholeOp::vl8re16_v(['\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# Unknown::unknown(([], {}))

# VleOp::vle16ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))




# VlSegOp::vlseg2e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg3e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg4e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg5e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg6e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg7e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg8e16ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uh[i] = Mem_vc.as_uint16_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VlIndexOp::vluxei16_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))




# VlStrideOp::vlse16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})




# VlStrideOp::vlsseg2e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg3e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg4e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg5e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg6e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg7e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg8e16_v(['\n                            Vd_uh[microIdx] = Mem_vc.as_uint16_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# Unknown::unknown(([], {}))

# VlIndexOp::vloxei16_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))




# Unknown::unknown(([], {}))

# VleOp::vle32_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))




# VlSegOp::vlseg2e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg3e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg4e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg5e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg6e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg7e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg8e32_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# Unknown::unknown(([], {}))

# VlWholeOp::vl1re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# VlWholeOp::vl2re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# VlWholeOp::vl4re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# VlWholeOp::vl8re32_v(['\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# Unknown::unknown(([], {}))

# VleOp::vle32ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))




# VlSegOp::vlseg2e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg3e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg4e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg5e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg6e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg7e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg8e32ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_uw[i] = Mem_vc.as_uint32_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VlIndexOp::vluxei32_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))




# VlStrideOp::vlse32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})




# VlStrideOp::vlsseg2e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg3e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg4e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg5e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg6e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg7e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg8e32_v(['\n                            Vd_uw[microIdx] = Mem_vc.as_uint32_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# Unknown::unknown(([], {}))

# VlIndexOp::vloxei32_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))




# Unknown::unknown(([], {}))

# VleOp::vle64_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl) {\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideLoadOp'}))




# VlSegOp::vlseg2e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg3e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg4e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg5e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg6e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg7e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# VlSegOp::vlseg8e64_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                    ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedLoadOp'})




# Unknown::unknown(([], {}))

# VlWholeOp::vl1re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# VlWholeOp::vl2re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# VlWholeOp::vl4re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# VlWholeOp::vl8re64_v(['\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            '],{'inst_flags': 'SimdWholeRegisterLoadOp'})




# Unknown::unknown(([], {}))

# VleOp::vle64ff_v((['\n                            if ((mach_inst.vm || elem_mask(v0, ei)) &&\n                                i < this->microVl && i < this->faultIdx) {\n                                Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                            }\n                        '], {'inst_flags': 'SimdUnitStrideFaultOnlyFirstLoadOp'}))




# VlSegOp::vlseg2e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 2)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg3e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 3)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg4e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 4)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg5e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 5)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg6e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 6)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg7e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 7)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# VlSegOp::vlseg8e64ff_v(['\n                                if ((mach_inst.vm || elem_mask_vseg(v0,\n                                ei + (field * micro_elems), 8)) &&\n                                    i < this->microVl) {\n                                    Vd_ud[i] = Mem_vc.as_uint64_t()[i];\n                                }\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedFaultOnlyFirstLoadOp'})




# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VlIndexOp::vluxei64_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))




# VlStrideOp::vlse64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStridedLoadOp'})




# VlStrideOp::vlsseg2e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg3e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg4e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg5e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg6e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg7e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# VlStrideOp::vlsseg8e64_v(['\n                            Vd_ud[microIdx] = Mem_vc.as_uint64_t()[0];\n                        '],{'inst_flags': 'SimdStrideSegmentedLoadOp'})




# Unknown::unknown(([], {}))

# VlIndexOp::vloxei64_v((['\n                    Vd_vu[vdElemIdx] = Mem_vc.as_vu()[0];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedLoadOp'}))




# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FenceOp::fence(['\n                ', 'uint64_t', 'IsReadBarrier', 'IsWriteBarrier', 'No_OpClass'],{})
    def execute(self, xc, trace_data=None):





        return None

    def generate_disassembly(self, pc, symtab=None):
        return "fence"

# FenceOp::fence_i(['\n                ', 'uint64_t', 'IsNonSpeculative', 'IsSerializeAfter', 'IsSquashAfter', 'No_OpClass'],{})
    def execute(self, xc, trace_data=None):





        return None

    def generate_disassembly(self, pc, symtab=None):
        return "fence_i"

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
        cache_block_size = xc.cache_line_size()
        num_offset_bits = cache_block_size.bit_length() - 1
        EA = (EA >> num_offset_bits) << num_offset_bits
        fault = xc.write_mem_atomic(EA, cache_block_size, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault
        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
        cache_block_size = xc.cache_line_size()
        num_offset_bits = cache_block_size.bit_length() - 1
        EA = (EA >> num_offset_bits) << num_offset_bits
        fault = xc.write_mem_timing(EA, cache_block_size, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault
        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
        cache_block_size = xc.cache_line_size()
        num_offset_bits = cache_block_size.bit_length() - 1
        EA = (EA >> num_offset_bits) << num_offset_bits
        fault = xc.write_mem_atomic(EA, cache_block_size, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault
        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
        cache_block_size = xc.cache_line_size()
        num_offset_bits = cache_block_size.bit_length() - 1
        EA = (EA >> num_offset_bits) << num_offset_bits
        fault = xc.write_mem_timing(EA, cache_block_size, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault
        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
        cache_block_size = xc.cache_line_size()
        num_offset_bits = cache_block_size.bit_length() - 1
        EA = (EA >> num_offset_bits) << num_offset_bits
        fault = xc.write_mem_atomic(EA, cache_block_size, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault
        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
        cache_block_size = xc.cache_line_size()
        num_offset_bits = cache_block_size.bit_length() - 1
        EA = (EA >> num_offset_bits) << num_offset_bits
        fault = xc.write_mem_timing(EA, cache_block_size, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault
        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
        cache_block_size = xc.cache_line_size()
        num_offset_bits = cache_block_size.bit_length() - 1
        EA = (EA >> num_offset_bits) << num_offset_bits
        fault = xc.write_mem_atomic(EA, cache_block_size, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault
        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
        cache_block_size = xc.cache_line_size()
        num_offset_bits = cache_block_size.bit_length() - 1
        EA = (EA >> num_offset_bits) << num_offset_bits
        fault = xc.write_mem_timing(EA, cache_block_size, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault
        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        if (rvSelect((bool)SHAMT6BIT5, false)) {

                                    "shmat[5] != 0", mach_inst)
# CPP:                         }
                        Rd = rvSext(Rs1 << imm)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["slli"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::zip(['\n                            Rd_sw = _rvk_emu_zip_32(Rs1_sw);\n                        '],{'imm_code': ' imm = SHAMT5; '})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = _rvk_emu_zip_32(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["zip"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# IOp::sha256sum0(['\n                            Rd_sw = _rvk_emu_sha256sum0(Rs1_sw);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = _rvk_emu_sha256sum0(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["sha256sum0"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::sha256sum1(['\n                            Rd_sw = _rvk_emu_sha256sum1(Rs1_sw);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = _rvk_emu_sha256sum1(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["sha256sum1"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::sha256sig0(['\n                            Rd_sw = _rvk_emu_sha256sig0(Rs1_sw);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = _rvk_emu_sha256sig0(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["sha256sig0"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::sha256sig1(['\n                            Rd_sw = _rvk_emu_sha256sig1(Rs1_sw);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = _rvk_emu_sha256sig1(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["sha256sig1"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::sha512sum0(['\n                                Rd_sd = _rvk_emu_sha512sum0(Rs1_sd);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                                Rd = _rvk_emu_sha512sum0(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["sha512sum0"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# IOp::sha512sum1(['\n                                Rd_sd = _rvk_emu_sha512sum1(Rs1_sd);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                                Rd = _rvk_emu_sha512sum1(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["sha512sum1"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# IOp::sha512sig0(['\n                                Rd_sd = _rvk_emu_sha512sig0(Rs1_sd);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                                Rd = _rvk_emu_sha512sig0(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["sha512sig0"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# IOp::sha512sig1(['\n                                Rd_sd = _rvk_emu_sha512sig1(Rs1_sd);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                                Rd = _rvk_emu_sha512sig1(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["sha512sig1"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# IOp::sm3p0(['\n                            Rd_sw = _rvk_emu_sm3p0(Rs1_sw);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = _rvk_emu_sm3p0(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["sm3p0"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::sm3p1(['\n                            Rd_sw = _rvk_emu_sm3p1(Rs1_sw);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = _rvk_emu_sm3p1(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["sm3p1"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        if (rvSelect((bool)SHAMT6BIT5, false)) {

                                    "shmat[5] != 0", mach_inst)
# CPP:                         }
                        uint64_t index = imm & rvSelect(32 - 1, 64 - 1)
                        Rd = rvSext(Rs1 | (UINT64_C(1) << index))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["bseti"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::aes64im(['\n                                Rd_sd = _rvk_emu_aes64im(Rs1_sd);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                                Rd = _rvk_emu_aes64im(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["aes64im"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# IOp::aes64ks1i(['\n                                Rd_sd = _rvk_emu_aes64ks1i(Rs1_sd, imm);\n                            '],{'imm_type': 'int32_t', 'imm_code': ' imm = RNUM; '})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                                Rd = _rvk_emu_aes64ks1i(Rs1, imm)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["aes64ks1i"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        if (rvSelect((bool)SHAMT6BIT5, false)) {

                                    "shmat[5] != 0", mach_inst)
# CPP:                         }
                        uint64_t index = imm & rvSelect(32 - 1, 64 - 1)
                        Rd = rvSext(Rs1 & (~(UINT64_C(1) << index)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["bclri"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        if (rvSelect((bool)SHAMT6BIT5, false)) {

                                    "shmat[5] != 0", mach_inst)
# CPP:                         }
                        uint64_t index = imm & rvSelect(32 - 1, 64 - 1)
                        Rd = rvSext(Rs1 ^ (UINT64_C(1) << index))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["binvi"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# ROp::clz(['\n                            Rd = (mach_inst.rv_type == RV32)\n                                ? clz32(Rs1) : clz64(Rs1);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = (mach_inst.rv_type == RV32)
                                ? clz32(Rs1) : clz64(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::ctz(['\n                            Rd = (mach_inst.rv_type == RV32)\n                                ? ctz32(Rs1) : ctz64(Rs1);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = (mach_inst.rv_type == RV32)
                                ? ctz32(Rs1) : ctz64(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::cpop(['\n                            Rd = (mach_inst.rv_type == RV32)\n                                ? popCount(Rs1<31:0>) : popCount(Rs1);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = (mach_inst.rv_type == RV32)
                                ? popCount(bits(Rs1, 31, 0)) : popCount(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::sext_b(['\n                            Rd = sext_8(Rs1_ub);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = sext_8(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::sext_h(['\n                            Rd = sext_16(Rs1_uh);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = sext_16(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# IOp::addi(['\n                    Rd_sd = rvSext(Rs1_sd + imm);\n                '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                    Rd = rvSext(Rs1 + imm)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["addi"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::slti(['\n                    Rd = (rvSext(Rs1_sd) < imm) ? 1 : 0;\n                '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                    Rd = (rvSext(Rs1) < imm) ? 1 : 0
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["slti"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::sltiu(['\n                    Rd = (rvZext(Rs1) < imm) ? 1 : 0;\n                ', 'uint64_t'],{'imm_code': ' imm = rvZext(sext_12(IMM12)); '})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                    Rd = (rvZext(Rs1) < imm) ? 1 : 0
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["sltiu"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::xori(['\n                    Rd = rvSext(Rs1 ^ imm);\n                ', 'uint64_t'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                    Rd = rvSext(Rs1 ^ imm)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["xori"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        if (rvSelect((bool)SHAMT6BIT5, false)) {

                                    "shmat[5] != 0", mach_inst)
# CPP:                         }
                        Rd = rvSext(rvZext(Rs1) >> imm)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["srli"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::unzip(['\n                            Rd_sw = _rvk_emu_unzip_32(Rs1_sw);\n                        '],{'imm_code': ' imm = SHAMT5; '})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = _rvk_emu_unzip_32(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["unzip"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# IOp::orc_b(['\n                        uint64_t result = 0;\n                        result |= (Rs1<7:0> ? UINT64_C(0xff) : 0x0);\n                        result |= (Rs1<15:8> ? UINT64_C(0xff) : 0x0) << 8;\n                        result |= (Rs1<23:16> ? UINT64_C(0xff) : 0x0) << 16;\n                        result |= (Rs1<31:24> ? UINT64_C(0xff) : 0x0) << 24;\n                        result |= (Rs1<39:32> ? UINT64_C(0xff) : 0x0) << 32;\n                        result |= (Rs1<47:40> ? UINT64_C(0xff) : 0x0) << 40;\n                        result |= (Rs1<55:48> ? UINT64_C(0xff) : 0x0) << 48;\n                        result |= (Rs1<63:56> ? UINT64_C(0xff) : 0x0) << 56;\n                        Rd = rvSext(result);\n                    '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        uint64_t result = 0
                        result |= (bits(Rs1, 7, 0) ? UINT64_C(0xff) : 0x0)
                        result |= (bits(Rs1, 15, 8) ? UINT64_C(0xff) : 0x0) << 8
                        result |= (bits(Rs1, 23, 16) ? UINT64_C(0xff) : 0x0) << 16
                        result |= (bits(Rs1, 31, 24) ? UINT64_C(0xff) : 0x0) << 24
                        result |= (bits(Rs1, 39, 32) ? UINT64_C(0xff) : 0x0) << 32
                        result |= (bits(Rs1, 47, 40) ? UINT64_C(0xff) : 0x0) << 40
                        result |= (bits(Rs1, 55, 48) ? UINT64_C(0xff) : 0x0) << 48
                        result |= (bits(Rs1, 63, 56) ? UINT64_C(0xff) : 0x0) << 56
                        Rd = rvSext(result)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["orc_b"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        if (rvSelect((bool)SHAMT6BIT5, false)) {

                                    "shmat[5] != 0", mach_inst)
# CPP:                         }
                        Rd = rvSext(Rs1) >> imm
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["srai"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        if (rvSelect((bool)SHAMT6BIT5, false)) {

                                    "shmat[5] != 0", mach_inst)
# CPP:                         }
                        uint64_t index = imm & rvSelect(32 - 1, 64 - 1)
                        Rd = (Rs1 >> index) & 0x1
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["bexti"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        if (rvSelect((bool)SHAMT6BIT5, false)) {

                                    "shmat[5] != 0", mach_inst)
# CPP:                         }
                        uint64_t xlen = rvSelect(32, 64)
                        Rd = rvSext((rvZext(Rs1) >> imm)
                            | (Rs1 << ((xlen - imm) & (xlen - 1))))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["rori"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            if (rvSelect((bool)SHAMT6BIT5, false)) {

                                        "shmat[5] != 0", mach_inst)
# CPP:                             }
                            if (mach_inst.rv_type == RV32) {
                                Rd = _rvk_emu_grev_32(Rs1, 0x18)
# CPP:                             } else {
                                Rd = _rvk_emu_grev_64(Rs1, 0x38)
# CPP:                             }


        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::brev8((['\n                            if (mach_inst.rv_type == RV32) {\n                                Rd_sd = _rvk_emu_brev8_32(Rs1_sd);\n                            } else {\n                                Rd_sd = _rvk_emu_brev8_64(Rs1_sd);\n                            }\n                        '], {}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            if (mach_inst.rv_type == RV32) {
                                Rd = _rvk_emu_brev8_32(Rs1)
# CPP:                             } else {
                                Rd = _rvk_emu_brev8_64(Rs1)
# CPP:                             }


        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Load::prefetch_i((['\n                                uint64_t temp = Mem_ub; temp = temp;\n                            '], {'offset_code': '\n                                offset = IMM7 << 5;\n                            ', 'mem_flags': ['PREFETCH'], 'inst_flags': 'IsInstPrefetch'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                                uint64_t temp = Mem; temp = temp
        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Load::prefetch_r((['\n                                uint64_t temp = Mem_ub; temp = temp;\n                            '], {'offset_code': '\n                                offset = IMM7 << 5;\n                            ', 'mem_flags': ['PREFETCH'], 'inst_flags': 'IsDataPrefetch'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                                uint64_t temp = Mem; temp = temp
        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Load::prefetch_w((['\n                                uint64_t temp = Mem_ub; temp = temp;\n                            '], {'offset_code': '\n                                offset = IMM7 << 5;\n                            ', 'mem_flags': ['PF_EXCLUSIVE'], 'inst_flags': 'IsDataPrefetch'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                                uint64_t temp = Mem; temp = temp
        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# IOp::ori_hint(['\n                            Rd = rvSext(Rs1 | imm);\n                        ', 'uint64_t'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = rvSext(Rs1 | imm)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["ori_hint"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::ori(['\n                        Rd = rvSext(Rs1 | imm);\n                    ', 'uint64_t'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        Rd = rvSext(Rs1 | imm)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["ori"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::andi(['\n                    Rd = rvSext(Rs1 & imm);\n                ', 'uint64_t'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                    Rd = rvSext(Rs1 & imm)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["andi"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# UOp::auipc((['\n            Rd = rvSext(PC + (sext_20(imm) << 12));\n        '], {}))
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        PC = __parser_auto_pc_state.pc()

            Rd = rvSext(PC + (sext_20(imm) << 12))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0)]
        parts = ["auipc"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::addiw(['\n                        Rd_sw = (int32_t)(Rs1_sw + imm);\n                    ', 'int32_t'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        Rd = (int32_t)(Rs1 + imm)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["addiw"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::slliw(['\n                            Rd_sd = Rs1_sw << imm;\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = Rs1 << imm
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["slliw"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::slli_uw(['\n                            Rd = ((uint64_t)(Rs1_uw)) << imm;\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT6; '})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = ((uint64_t)(Rs1)) << imm
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["slli_uw"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::clzw(['\n                                Rd = clz32(Rs1);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                                Rd = clz32(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["clzw"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::ctzw(['\n                                Rd = ctz32(Rs1);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                                Rd = ctz32(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["ctzw"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::cpopw(['\n                                Rd = popCount(Rs1<31:0>);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                                Rd = popCount(bits(Rs1, 31, 0))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["cpopw"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# IOp::srliw(['\n                            Rd_sd = (int32_t)(Rs1_uw >> imm);\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = (int32_t)(Rs1 >> imm)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["srliw"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::sraiw(['\n                            Rd_sd = Rs1_sw >> imm;\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = Rs1 >> imm
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["sraiw"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# IOp::roriw(['\n                            Rd = (int32_t) ((Rs1_uw >> imm)\n                                | (Rs1_uw << ((32 - imm) & (32 - 1))));\n                        '],{'imm_type': 'uint64_t', 'imm_code': ' imm = SHAMT5; '})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            Rd = (int32_t) ((Rs1 >> imm)
                                | (Rs1 << ((32 - imm) & (32 - 1))))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0),srcRegIdx(0)]
        parts = ["roriw"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Store::sb(['\n                    Mem_ub = Rs2_ub;\n                '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1 + offset)
                    Mem = Rs2
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1 + offset)
                    Mem = Rs2
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Store::sh(['\n                    Mem_uh = Rs2_uh;\n                '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1 + offset)
                    Mem = Rs2
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1 + offset)
                    Mem = Rs2
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Store::sw(['\n                    Mem_uw = Rs2_uw;\n                '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1 + offset)
                    Mem = Rs2
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1 + offset)
                    Mem = Rs2
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Store::sd(['\n                        Mem_ud = Rs2_ud;\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1 + offset)
                        Mem = Rs2
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1 + offset)
                        Mem = Rs2
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Store::fsh(['\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uh = unboxF16(boxF16(Fs2_bits));\n                '],{'inst_flags': 'FloatMemWriteOp'})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1 + offset)
                    bool set_dirty = false
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    Mem = unboxF16(boxF16(Fs2_bits))
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1 + offset)
                    bool set_dirty = false
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    Mem = unboxF16(boxF16(Fs2_bits))
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Store::fsw(['\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_uw = unboxF32(boxF32(Fs2_bits));\n                '],{'inst_flags': 'FloatMemWriteOp'})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1 + offset)
                    bool set_dirty = false
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    Mem = unboxF32(boxF32(Fs2_bits))
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1 + offset)
                    bool set_dirty = false
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    Mem = unboxF32(boxF32(Fs2_bits))
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Store::fsd(['\n                    bool set_dirty = false;\n                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty);\n                    if (fault != NoFault) { return fault; }\n\n                    Mem_ud = Fs2_bits;\n                '],{'inst_flags': 'FloatMemWriteOp'})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1 + offset)
                    bool set_dirty = false
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    Mem = Fs2_bits
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1 + offset)
                    bool set_dirty = false
                    Fault fault = updateFPUStatus(xc, mach_inst, set_dirty)
                    if (fault != NoFault) { return fault; }

                    Mem = Fs2_bits
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# VseOp::vse8_v((['\n                            Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))




# VsSegOp::vsseg2e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg3e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg4e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg5e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg6e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg7e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg8e8_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# Unknown::unknown(([], {}))

# VsWholeOp::vs1r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})




# VsWholeOp::vs2r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})




# VsWholeOp::vs4r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})




# VsWholeOp::vs8r_v(['\n                                Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                            '],{'inst_flags': 'SimdWholeRegisterStoreOp'})




# Unknown::unknown(([], {}))

# VsmOp::vsm_v((['\n                        Mem_vc.as_uint8_t()[i] = Vs3_ub[i];\n                    '], {'inst_flags': 'SimdUnitStrideMaskStoreOp'}))

# Unknown::unknown(([], {}))

# VsIndexOp::vsuxei8_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))




# VsStrideOp::vsse8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg2e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg3e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg4e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg5e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg6e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg7e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg8e8_v(['\n                            Mem_vc.as_uint8_t()[0] = Vs3_ub[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# Unknown::unknown(([], {}))

# VsIndexOp::vsoxei8_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ub[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))




# Unknown::unknown(([], {}))

# VseOp::vse16_v((['\n                            Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))




# VsSegOp::vsseg2e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg3e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg4e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg5e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg6e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg7e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg8e16_v(['\n                                Mem_vc.as_uint16_t()[i] = Vs3_uh[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VsIndexOp::vsuxei16_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))




# VsStrideOp::vsse16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg2e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg3e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg4e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg5e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg6e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg7e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg8e16_v(['\n                            Mem_vc.as_uint16_t()[0] = Vs3_uh[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# Unknown::unknown(([], {}))

# VsIndexOp::vsoxei16_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uh[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))




# Unknown::unknown(([], {}))

# VseOp::vse32_v((['\n                            Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))




# VsSegOp::vsseg2e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg3e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg4e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg5e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg6e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg7e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg8e32_v(['\n                                Mem_vc.as_uint32_t()[i] = Vs3_uw[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VsIndexOp::vsuxei32_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))




# VsStrideOp::vsse32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg2e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg3e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg4e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg5e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg6e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg7e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg8e32_v(['\n                            Mem_vc.as_uint32_t()[0] = Vs3_uw[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# Unknown::unknown(([], {}))

# VsIndexOp::vsoxei32_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_uw[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))




# Unknown::unknown(([], {}))

# VseOp::vse64_v((['\n                            Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                        '], {'inst_flags': 'SimdUnitStrideStoreOp'}))




# VsSegOp::vsseg2e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg3e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg4e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg5e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg6e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg7e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# VsSegOp::vsseg8e64_v(['\n                                Mem_vc.as_uint64_t()[i] = Vs3_ud[i];\n                            '],{'inst_flags': 'SimdUnitStrideSegmentedStoreOp'})




# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VsIndexOp::vsuxei64_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))




# VsStrideOp::vsse64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg2e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg3e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg4e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg5e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg6e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg7e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# VsStrideOp::vssseg8e64_v(['\n                            Mem_vc.as_uint64_t()[0] = Vs3_ud[microIdx];\n                        '],{'inst_flags': 'SimdStridedStoreOp'})




# Unknown::unknown(([], {}))

# VsIndexOp::vsoxei64_v((['\n                    Mem_vc.as_vu()[0] = Vs3_vu[vs3ElemIdx];\n                ', '\n                    EA = Rs1 + Vs2_ud[vs2ElemIdx];\n                '], {'inst_flags': 'SimdIndexedStoreOp'}))




# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# LoadReserved::lr_w((['\n                    Rd_sd = Mem_sw;\n                '], {'mem_flags': ['LLSC', 'ARCH_BITS & XlateFlags::LR']}))

    Fault
    Lr_w::Lr_wMicro::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1);
# CPP:         {
            Fault fault =
                readMemAtomicLE(xc, traceData, EA, Mem, memAccessFlags)
            if (fault != NoFault)
                return fault
# CPP:         }


                    Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

    Fault
    Lr_w::Lr_wMicro::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1);
        return initiateMemRead(xc, traceData, EA, Mem, memAccessFlags)
# CPP:     }

    Fault
    Lr_w::Lr_wMicro::completeAcc(PacketPtr pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                    Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# StoreCond::sc_w((['\n                    Mem_uw = Rs2_uw;\n                ', '\n                    Rd = rvSext(result);\n                '], {'inst_flags': 'IsStoreConditional', 'mem_flags': 'LLSC'}))

    Fault Sc_w::Sc_wMicro::execute(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA
        uint64_t result

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                    Mem = Rs2

# CPP:         {
            Fault fault =
                writeMemAtomicLE(xc, traceData, Mem, EA, memAccessFlags,
                        &result)
            if (fault != NoFault)
                return fault
# CPP:         }
        // RISC-V has the opposite convention gem5 has for success flags,
        // so we invert the result here.
        result = !result
                    Rd = rvSext(result)

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

    Fault
    Sc_w::Sc_wMicro::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                    Mem = Rs2

# CPP:         {
            Fault fault = writeMemTimingLE(xc, traceData, Mem, EA,
                memAccessFlags, nullptr)
            if (fault != NoFault)
                return fault
# CPP:         }


        return NoFault
# CPP:     }

    Fault Sc_w::Sc_wMicro::completeAcc(Packet *pkt,
          ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {

        // RISC-V has the opposite convention gem5 has for success flags,
        // so we invert the result here.
        uint64_t result = !pkt->req->getExtraData()
                    Rd = rvSext(result)

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amoadd_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_int32_t *amo_op =\n                          new AtomicGenericOp_int32_t(Rs2_sw,\n                                  [](int32_t* b, int32_t a){\n                                      int32_t mem_data = letoh(*b);\n                                      int32_t new_data = mem_data + a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amoadd_w::Amoadd_wRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                    TypedAtomicOpFunctor_int32_t *amo_op =
# CPP:                           new AtomicGenericOp_int32_t(Rs2,
# CPP:                                   [](int32_t* b, int32_t a){
                                      int32_t mem_data = letoh(*b)
                                      int32_t new_data = mem_data + a
                                      *b = htole(new_data)
# CPP:                                   })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amoadd_w::Amoadd_wRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                    Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amoswap_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){ *b = a; });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amoswap_w::Amoswap_wRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                    TypedAtomicOpFunctor_uint32_t *amo_op =
# CPP:                           new AtomicGenericOp_uint32_t(Rs2,
# CPP:                                   [](uint32_t* b, uint32_t a){ *b = a; })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amoswap_w::Amoswap_wRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                    Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amoxor_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){\n                                      uint32_t mem_data = letoh(*b);\n                                      uint32_t new_data = mem_data ^ a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amoxor_w::Amoxor_wRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                    TypedAtomicOpFunctor_uint32_t *amo_op =
# CPP:                           new AtomicGenericOp_uint32_t(Rs2,
# CPP:                                   [](uint32_t* b, uint32_t a){
                                      uint32_t mem_data = letoh(*b)
                                      uint32_t new_data = mem_data ^ a
                                      *b = htole(new_data)
# CPP:                                   })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amoxor_w::Amoxor_wRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                    Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amoor_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){\n                                      uint32_t mem_data = letoh(*b);\n                                      uint32_t new_data = mem_data | a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amoor_w::Amoor_wRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                    TypedAtomicOpFunctor_uint32_t *amo_op =
# CPP:                           new AtomicGenericOp_uint32_t(Rs2,
# CPP:                                   [](uint32_t* b, uint32_t a){
                                      uint32_t mem_data = letoh(*b)
                                      uint32_t new_data = mem_data | a
                                      *b = htole(new_data)
# CPP:                                   })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amoor_w::Amoor_wRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                    Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amoand_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                          new AtomicGenericOp_uint32_t(Rs2_uw,\n                                  [](uint32_t* b, uint32_t a){\n                                      uint32_t mem_data = letoh(*b);\n                                      uint32_t new_data = mem_data & a;\n                                      *b = htole(new_data);\n                                  });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amoand_w::Amoand_wRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                    TypedAtomicOpFunctor_uint32_t *amo_op =
# CPP:                           new AtomicGenericOp_uint32_t(Rs2,
# CPP:                                   [](uint32_t* b, uint32_t a){
                                      uint32_t mem_data = letoh(*b)
                                      uint32_t new_data = mem_data & a
                                      *b = htole(new_data)
# CPP:                                   })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amoand_w::Amoand_wRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                    Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amomin_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_int32_t *amo_op =\n                      new AtomicGenericOp_int32_t(Rs2_sw,\n                        [](int32_t* b, int32_t a){\n                            int32_t mem_data = letoh(*b);\n                            int32_t new_data = (a < mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amomin_w::Amomin_wRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                    TypedAtomicOpFunctor_int32_t *amo_op =
# CPP:                       new AtomicGenericOp_int32_t(Rs2,
# CPP:                         [](int32_t* b, int32_t a){
                            int32_t mem_data = letoh(*b)
                            int32_t new_data = (a < mem_data) ? a : mem_data
                            *b = htole(new_data)
# CPP:                         })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amomin_w::Amomin_wRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                    Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amomax_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_int32_t *amo_op =\n                      new AtomicGenericOp_int32_t(Rs2_sw,\n                        [](int32_t* b, int32_t a){\n                            int32_t mem_data = letoh(*b);\n                            int32_t new_data = (a > mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amomax_w::Amomax_wRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                    TypedAtomicOpFunctor_int32_t *amo_op =
# CPP:                       new AtomicGenericOp_int32_t(Rs2,
# CPP:                         [](int32_t* b, int32_t a){
                            int32_t mem_data = letoh(*b)
                            int32_t new_data = (a > mem_data) ? a : mem_data
                            *b = htole(new_data)
# CPP:                         })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amomax_w::Amomax_wRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                    Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amominu_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                      new AtomicGenericOp_uint32_t(Rs2_uw,\n                        [](uint32_t* b, uint32_t a){\n                            uint32_t mem_data = letoh(*b);\n                            uint32_t new_data = (a < mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amominu_w::Amominu_wRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                    TypedAtomicOpFunctor_uint32_t *amo_op =
# CPP:                       new AtomicGenericOp_uint32_t(Rs2,
# CPP:                         [](uint32_t* b, uint32_t a){
                            uint32_t mem_data = letoh(*b)
                            uint32_t new_data = (a < mem_data) ? a : mem_data
                            *b = htole(new_data)
# CPP:                         })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amominu_w::Amominu_wRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                    Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amomaxu_w((['\n                    Rd_sd = Mem_sw;\n                ', '\n                    TypedAtomicOpFunctor_uint32_t *amo_op =\n                      new AtomicGenericOp_uint32_t(Rs2_uw,\n                        [](uint32_t* b, uint32_t a){\n                            uint32_t mem_data = letoh(*b);\n                            uint32_t new_data = (a > mem_data) ? a : mem_data;\n                            *b = htole(new_data);\n                        });\n                '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amomaxu_w::Amomaxu_wRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                    TypedAtomicOpFunctor_uint32_t *amo_op =
# CPP:                       new AtomicGenericOp_uint32_t(Rs2,
# CPP:                         [](uint32_t* b, uint32_t a){
                            uint32_t mem_data = letoh(*b)
                            uint32_t new_data = (a > mem_data) ? a : mem_data
                            *b = htole(new_data)
# CPP:                         })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amomaxu_w::Amomaxu_wRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                    Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# Unknown::unknown(([], {}))

# LoadReserved::lr_d((['\n                        Rd_sd = Mem_sd;\n                    '], {'mem_flags': ['LLSC', 'ARCH_BITS & XlateFlags::LR']}))

    Fault
    Lr_d::Lr_dMicro::execute(
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1);
# CPP:         {
            Fault fault =
                readMemAtomicLE(xc, traceData, EA, Mem, memAccessFlags)
            if (fault != NoFault)
                return fault
# CPP:         }


                        Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

    Fault
    Lr_d::Lr_dMicro::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1);
        return initiateMemRead(xc, traceData, EA, Mem, memAccessFlags)
# CPP:     }

    Fault
    Lr_d::Lr_dMicro::completeAcc(PacketPtr pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                        Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# StoreCond::sc_d((['\n                        Mem = Rs2;\n                    ', '\n                        Rd = result;\n                    '], {'mem_flags': 'LLSC', 'inst_flags': 'IsStoreConditional'}))

    Fault Sc_d::Sc_dMicro::execute(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA
        uint64_t result

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                        Mem = Rs2

# CPP:         {
            Fault fault =
                writeMemAtomicLE(xc, traceData, Mem, EA, memAccessFlags,
                        &result)
            if (fault != NoFault)
                return fault
# CPP:         }
        // RISC-V has the opposite convention gem5 has for success flags,
        // so we invert the result here.
        result = !result
                        Rd = result

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

    Fault
    Sc_d::Sc_dMicro::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                        Mem = Rs2

# CPP:         {
            Fault fault = writeMemTimingLE(xc, traceData, Mem, EA,
                memAccessFlags, nullptr)
            if (fault != NoFault)
                return fault
# CPP:         }


        return NoFault
# CPP:     }

    Fault Sc_d::Sc_dMicro::completeAcc(Packet *pkt,
          ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {

        // RISC-V has the opposite convention gem5 has for success flags,
        // so we invert the result here.
        uint64_t result = !pkt->req->getExtraData()
                        Rd = result

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amoadd_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_int64_t *amo_op =\n                              new AtomicGenericOp_int64_t(Rs2_sd,\n                                      [](int64_t* b, int64_t a){\n                                          int64_t mem_data = letoh(*b);\n                                          int64_t new_data = mem_data + a;\n                                          *b = htole(new_data);\n                                      });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amoadd_d::Amoadd_dRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                        TypedAtomicOpFunctor_int64_t *amo_op =
# CPP:                               new AtomicGenericOp_int64_t(Rs2,
# CPP:                                       [](int64_t* b, int64_t a){
                                          int64_t mem_data = letoh(*b)
                                          int64_t new_data = mem_data + a
                                          *b = htole(new_data)
# CPP:                                       })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amoadd_d::Amoadd_dRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                        Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amoswap_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                      [](uint64_t* b, uint64_t a){ *b = a; });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amoswap_d::Amoswap_dRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                        TypedAtomicOpFunctor_uint64_t *amo_op =
# CPP:                               new AtomicGenericOp_uint64_t(Rs2,
# CPP:                                       [](uint64_t* b, uint64_t a){ *b = a; })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amoswap_d::Amoswap_dRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                        Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amoxor_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                     [](uint64_t* b, uint64_t a){\n                                         uint64_t mem_data = letoh(*b);\n                                         uint64_t new_data = mem_data ^ a;\n                                         *b = htole(new_data);\n                                     });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amoxor_d::Amoxor_dRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                        TypedAtomicOpFunctor_uint64_t *amo_op =
# CPP:                               new AtomicGenericOp_uint64_t(Rs2,
# CPP:                                      [](uint64_t* b, uint64_t a){
                                         uint64_t mem_data = letoh(*b)
                                         uint64_t new_data = mem_data ^ a
                                         *b = htole(new_data)
# CPP:                                      })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amoxor_d::Amoxor_dRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                        Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amoor_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                     [](uint64_t* b, uint64_t a){\n                                         uint64_t mem_data = letoh(*b);\n                                         uint64_t new_data = mem_data | a;\n                                         *b = htole(new_data);\n                                     });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amoor_d::Amoor_dRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                        TypedAtomicOpFunctor_uint64_t *amo_op =
# CPP:                               new AtomicGenericOp_uint64_t(Rs2,
# CPP:                                      [](uint64_t* b, uint64_t a){
                                         uint64_t mem_data = letoh(*b)
                                         uint64_t new_data = mem_data | a
                                         *b = htole(new_data)
# CPP:                                      })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amoor_d::Amoor_dRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                        Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amoand_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                              new AtomicGenericOp_uint64_t(Rs2_ud,\n                                     [](uint64_t* b, uint64_t a){\n                                         uint64_t mem_data = letoh(*b);\n                                         uint64_t new_data = mem_data & a;\n                                         *b = htole(new_data);\n                                     });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amoand_d::Amoand_dRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                        TypedAtomicOpFunctor_uint64_t *amo_op =
# CPP:                               new AtomicGenericOp_uint64_t(Rs2,
# CPP:                                      [](uint64_t* b, uint64_t a){
                                         uint64_t mem_data = letoh(*b)
                                         uint64_t new_data = mem_data & a
                                         *b = htole(new_data)
# CPP:                                      })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amoand_d::Amoand_dRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                        Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amomin_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_int64_t *amo_op =\n                          new AtomicGenericOp_int64_t(Rs2_sd,\n                            [](int64_t* b, int64_t a){\n                                int64_t mem_data = letoh(*b);\n                                int64_t new_data = (a < mem_data) ?\n                                                    a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amomin_d::Amomin_dRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                        TypedAtomicOpFunctor_int64_t *amo_op =
# CPP:                           new AtomicGenericOp_int64_t(Rs2,
# CPP:                             [](int64_t* b, int64_t a){
                                int64_t mem_data = letoh(*b)
                                int64_t new_data = (a < mem_data) ?
                                                    a : mem_data
                                *b = htole(new_data)
# CPP:                             })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amomin_d::Amomin_dRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                        Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amomax_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_int64_t *amo_op =\n                          new AtomicGenericOp_int64_t(Rs2_sd,\n                            [](int64_t* b, int64_t a){\n                                int64_t mem_data = letoh(*b);\n                                int64_t new_data = (a > mem_data) ?\n                                                    a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amomax_d::Amomax_dRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                        TypedAtomicOpFunctor_int64_t *amo_op =
# CPP:                           new AtomicGenericOp_int64_t(Rs2,
# CPP:                             [](int64_t* b, int64_t a){
                                int64_t mem_data = letoh(*b)
                                int64_t new_data = (a > mem_data) ?
                                                    a : mem_data
                                *b = htole(new_data)
# CPP:                             })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amomax_d::Amomax_dRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                        Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amominu_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                          new AtomicGenericOp_uint64_t(Rs2_ud,\n                            [](uint64_t* b, uint64_t a){\n                                uint64_t mem_data = letoh(*b);\n                                uint64_t new_data = (a < mem_data) ?\n                                                     a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amominu_d::Amominu_dRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                        TypedAtomicOpFunctor_uint64_t *amo_op =
# CPP:                           new AtomicGenericOp_uint64_t(Rs2,
# CPP:                             [](uint64_t* b, uint64_t a){
                                uint64_t mem_data = letoh(*b)
                                uint64_t new_data = (a < mem_data) ?
                                                     a : mem_data
                                *b = htole(new_data)
# CPP:                             })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amominu_d::Amominu_dRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                        Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# AtomicMemOp::amomaxu_d((['\n                        Rd_sd = Mem_sd;\n                    ', '\n                        TypedAtomicOpFunctor_uint64_t *amo_op =\n                          new AtomicGenericOp_uint64_t(Rs2_ud,\n                            [](uint64_t* b, uint64_t a){\n                                uint64_t mem_data = letoh(*b);\n                                uint64_t new_data = (a > mem_data) ?\n                                                     a : mem_data;\n                                *b = htole(new_data);\n                            });\n                    '], {'mem_flags': 'ATOMIC_RETURN_OP'}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvSext(Rs1)
                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    Fault
    Amomaxu_d::Amomaxu_dRMW::initiateAcc(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        Addr EA

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvSext(Rs1);
                        TypedAtomicOpFunctor_uint64_t *amo_op =
# CPP:                           new AtomicGenericOp_uint64_t(Rs2,
# CPP:                             [](uint64_t* b, uint64_t a){
                                uint64_t mem_data = letoh(*b)
                                uint64_t new_data = (a > mem_data) ?
                                                     a : mem_data
                                *b = htole(new_data)
# CPP:                             })

        assert(amo_op)
        return initiateMemAMO(xc, traceData, EA, Mem, memAccessFlags, amo_op)
# CPP:     }

    Fault Amomaxu_d::Amomaxu_dRMW::completeAcc(Packet *pkt,
        ExecContext *xc, trace::InstRecord *traceData) const
# CPP:     {


        getMemLE(pkt, Mem, traceData)
                        Rd = Mem

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return NoFault
# CPP:     }

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::add(['\n                            Rd = rvSext(Rs1_sd + Rs2_sd);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = rvSext(Rs1 + Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::sub(['\n                            Rd = rvSext(Rs1_sd - Rs2_sd);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = rvSext(Rs1 - Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::mul(['\n                            Rd = rvSext(Rs1_sd * Rs2_sd);\n                        ', 'IntMultOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = rvSext(Rs1 * Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::sha512sum0r(['\n                                Rd_sw = _rvk_emu_sha512sum0r(Rs1_sw, Rs2_sw);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                                Rd = _rvk_emu_sha512sum0r(Rs1, Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::sha512sum1r(['\n                                Rd_sw = _rvk_emu_sha512sum1r(Rs1_sw, Rs2_sw);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                                Rd = _rvk_emu_sha512sum1r(Rs1, Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::sha512sig0l(['\n                                Rd_sw = _rvk_emu_sha512sig0l(Rs1_sw, Rs2_sw);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                                Rd = _rvk_emu_sha512sig0l(Rs1, Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::sha512sig1l(['\n                                Rd_sw = _rvk_emu_sha512sig1l(Rs1_sw, Rs2_sw);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                                Rd = _rvk_emu_sha512sig1l(Rs1, Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::sha512sig0h(['\n                                Rd_sw = _rvk_emu_sha512sig0h(Rs1_sw, Rs2_sw);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                                Rd = _rvk_emu_sha512sig0h(Rs1, Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::sha512sig1h(['\n                                Rd_sw = _rvk_emu_sha512sig1h(Rs1_sw, Rs2_sw);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                                Rd = _rvk_emu_sha512sig1h(Rs1, Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# BSOp::aes32esi((['\n                            Rd_sw = _rvk_emu_aes32esi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = _rvk_emu_aes32esi(Rs1, Rs2, bs)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# BSOp::aes32esmi((['\n                            Rd_sw = _rvk_emu_aes32esmi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = _rvk_emu_aes32esmi(Rs1, Rs2, bs)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# BSOp::aes32dsi((['\n                            Rd_sw = _rvk_emu_aes32dsi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = _rvk_emu_aes32dsi(Rs1, Rs2, bs)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# BSOp::aes32dsmi((['\n                            Rd_sw = _rvk_emu_aes32dsmi(Rs1_sw, Rs2_sw, bs);\n                        '], {}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = _rvk_emu_aes32dsmi(Rs1, Rs2, bs)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# BSOp::sm4ed((['\n                        Rd_sw = _rvk_emu_sm4ed(Rs1_sw, Rs2_sw, bs);\n                    '], {}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = _rvk_emu_sm4ed(Rs1, Rs2, bs)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::aes64es(['\n                                Rd_sd = _rvk_emu_aes64es(Rs1_sd, Rs2_sd);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                                Rd = _rvk_emu_aes64es(Rs1, Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# BSOp::sm4ks((['\n                        Rd_sw = _rvk_emu_sm4ks(Rs1_sw, Rs2_sw, bs);\n                    '], {}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = _rvk_emu_sm4ks(Rs1, Rs2, bs)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::aes64esm(['\n                                Rd_sd = _rvk_emu_aes64esm(Rs1_sd, Rs2_sd);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                                Rd = _rvk_emu_aes64esm(Rs1, Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::aes64ds(['\n                                Rd_sd = _rvk_emu_aes64ds(Rs1_sd, Rs2_sd);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                                Rd = _rvk_emu_aes64ds(Rs1, Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::aes64dsm(['\n                                Rd_sd = _rvk_emu_aes64dsm(Rs1_sd, Rs2_sd);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                                Rd = _rvk_emu_aes64dsm(Rs1, Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::aes64ks2(['\n                                Rd_sd = _rvk_emu_aes64ks2(Rs1_sd, Rs2_sd);\n                            '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                                Rd = _rvk_emu_aes64ks2(Rs1, Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# ROp::sll(['\n                        Rd = rvSext(Rs1 << rvSelect(Rs2<4:0>, Rs2<5:0>));\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = rvSext(Rs1 << rvSelect(bits(Rs2, 4, 0), bits(Rs2, 5, 0)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::mulh(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = mulh_int32_t(Rs1_sd, Rs2_sd);\n                        } else {\n                            Rd_sd = mulh_int64_t(Rs1_sd, Rs2_sd);\n                        }\n                    ', 'IntMultOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        if (mach_inst.rv_type == RV32) {
                            Rd = mulh_int32_t(Rs1, Rs2)
# CPP:                         } else {
                            Rd = mulh_int64_t(Rs1, Rs2)
# CPP:                         }


        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::clmul(['\n                        uint64_t result = 0;\n                        for (int i = 0; i < rvSelect(32, 64); i++) {\n                            if ((Rs2 >> i) & 1) {\n                                result ^= Rs1 << i;\n                            }\n                        }\n                        Rd = rvSext(result);\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        uint64_t result = 0
# CPP:                         for (int i = 0; i < rvSelect(32, 64); i++) {
                            if ((Rs2 >> i) & 1) {
                                result ^= Rs1 << i
# CPP:                             }
# CPP:                         }
                        Rd = rvSext(result)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::bset(['\n                        Rs2 &= rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 | (UINT64_C(1) << Rs2));\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rs2 &= rvSelect(32 - 1, 64 - 1)
                        Rd = rvSext(Rs1 | (UINT64_C(1) << Rs2))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::bclr(['\n                        Rs2 &= rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 & (~(UINT64_C(1) << Rs2)));\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rs2 &= rvSelect(32 - 1, 64 - 1)
                        Rd = rvSext(Rs1 & (~(UINT64_C(1) << Rs2)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::rol(['\n                        uint64_t xlen = rvSelect(32, 64);\n                        int shamt = Rs2 & (xlen - 1);\n                        Rd = rvSext((Rs1 << shamt)\n                            | (rvZext(Rs1) >> ((xlen - shamt) & (xlen - 1))));\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        uint64_t xlen = rvSelect(32, 64)
                        int shamt = Rs2 & (xlen - 1)
                        Rd = rvSext((Rs1 << shamt)
                            | (rvZext(Rs1) >> ((xlen - shamt) & (xlen - 1))))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::binv(['\n                        Rs2 &= rvSelect(32 - 1, 64 - 1);\n                        Rd = rvSext(Rs1 ^ (UINT64_C(1) << Rs2));\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rs2 &= rvSelect(32 - 1, 64 - 1)
                        Rd = rvSext(Rs1 ^ (UINT64_C(1) << Rs2))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::slt(['\n                        Rd = (rvSext(Rs1_sd) < rvSext(Rs2_sd)) ? 1 : 0;\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = (rvSext(Rs1) < rvSext(Rs2)) ? 1 : 0
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::mulhsu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = mulhsu_int32_t(Rs1_sd, Rs2);\n                        } else {\n                            Rd_sd = mulhsu_int64_t(Rs1_sd, Rs2);\n                        }\n                    ', 'IntMultOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        if (mach_inst.rv_type == RV32) {
                            Rd = mulhsu_int32_t(Rs1, Rs2)
# CPP:                         } else {
                            Rd = mulhsu_int64_t(Rs1, Rs2)
# CPP:                         }


        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::clmulr(['\n                        uint64_t result = 0;\n                        uint64_t xlen = rvSelect(32, 64);\n                        uint64_t zextRs1 = rvZext(Rs1);\n                        for (int i = 0; i < xlen; i++) {\n                            if ((Rs2 >> i) & 1) {\n                                result ^= zextRs1 >> (xlen-i-1);\n                            }\n                        }\n                        Rd = rvSext(result);\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        uint64_t result = 0
                        uint64_t xlen = rvSelect(32, 64)
                        uint64_t zextRs1 = rvZext(Rs1)
# CPP:                         for (int i = 0; i < xlen; i++) {
                            if ((Rs2 >> i) & 1) {
                                result ^= zextRs1 >> (xlen-i-1)
# CPP:                             }
# CPP:                         }
                        Rd = rvSext(result)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::sh1add(['\n                        Rd = rvSext((Rs1 << 1) + Rs2);\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = rvSext((Rs1 << 1) + Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::xperm4(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = _rvk_emu_xperm4_32(Rs1_sd, Rs2_sd);\n                        } else {\n                            Rd_sd = _rvk_emu_xperm4_64(Rs1_sd, Rs2_sd);\n                        }\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        if (mach_inst.rv_type == RV32) {
                            Rd = _rvk_emu_xperm4_32(Rs1, Rs2)
# CPP:                         } else {
                            Rd = _rvk_emu_xperm4_64(Rs1, Rs2)
# CPP:                         }


        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::sltu(['\n                        Rd = (rvZext(Rs1) < rvZext(Rs2)) ? 1 : 0;\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = (rvZext(Rs1) < rvZext(Rs2)) ? 1 : 0
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::mulhu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd = (int32_t)mulhu_uint32_t(Rs1, Rs2);\n                        } else {\n                            Rd = mulhu_uint64_t(Rs1, Rs2);\n                        }\n                    ', 'IntMultOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        if (mach_inst.rv_type == RV32) {
                            Rd = (int32_t)mulhu_uint32_t(Rs1, Rs2)
# CPP:                         } else {
                            Rd = mulhu_uint64_t(Rs1, Rs2)
# CPP:                         }


        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::clmulh(['\n                        uint64_t result = 0;\n                        uint64_t xlen = rvSelect(32, 64);\n                        uint64_t zextRs1 = rvZext(Rs1);\n                        for (int i = 1; i < xlen; i++) {\n                            if ((Rs2 >> i) & 1) {\n                                result ^= zextRs1 >> (xlen-i);\n                            }\n                        }\n                        // The MSB can never be 1, no need to sign extend.\n                        Rd = result;\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        uint64_t result = 0
                        uint64_t xlen = rvSelect(32, 64)
                        uint64_t zextRs1 = rvZext(Rs1)
# CPP:                         for (int i = 1; i < xlen; i++) {
                            if ((Rs2 >> i) & 1) {
                                result ^= zextRs1 >> (xlen-i)
# CPP:                             }
# CPP:                         }
                        // The MSB can never be 1, no need to sign extend.
                        Rd = result
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::xor(['\n                        Rd = rvSext(Rs1 ^ Rs2);\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = rvSext(Rs1 ^ Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::div(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = div_int32_t(Rs1, Rs2);\n                        } else {\n                            Rd_sd = div_int64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        if (mach_inst.rv_type == RV32) {
                            Rd = div_int32_t(Rs1, Rs2)
# CPP:                         } else {
                            Rd = div_int64_t(Rs1, Rs2)
# CPP:                         }


        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::pack(['\n                        int xlen = rvSelect(32, 64);\n                        Rd = rvSext(\n                            (bits(Rs2, xlen/2-1, 0) << (xlen / 2)) | \\\n                            bits(Rs1, xlen/2-1, 0)\n                        );\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        int xlen = rvSelect(32, 64)
                        Rd = rvSext(

                            bits(Rs1, xlen/2-1, 0)
                        )
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::min(['\n                        Rd_sd = std::min(rvSext(Rs1_sd), rvSext(Rs2_sd));\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

# CPP:                         Rd = std::min(rvSext(Rs1), rvSext(Rs2))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::sh2add(['\n                        Rd = rvSext((Rs1 << 2) + Rs2);\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = rvSext((Rs1 << 2) + Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::xperm8(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = _rvk_emu_xperm8_32(Rs1_sd, Rs2_sd);\n                        } else {\n                            Rd_sd = _rvk_emu_xperm8_64(Rs1_sd, Rs2_sd);\n                        }\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        if (mach_inst.rv_type == RV32) {
                            Rd = _rvk_emu_xperm8_32(Rs1, Rs2)
# CPP:                         } else {
                            Rd = _rvk_emu_xperm8_64(Rs1, Rs2)
# CPP:                         }


        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::xnor(['\n                        Rd = rvSext(~(Rs1 ^ Rs2));\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = rvSext(~(Rs1 ^ Rs2))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::srl(['\n                        Rd = rvSext(rvZext(Rs1) >>\n                                    rvSelect(Rs2<4:0>, Rs2<5:0>));\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = rvSext(rvZext(Rs1) >>
                                    rvSelect(bits(Rs2, 4, 0), bits(Rs2, 5, 0)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::divu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd = (int32_t)divu_uint32_t(Rs1, Rs2);\n                        } else {\n                            Rd = divu_uint64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        if (mach_inst.rv_type == RV32) {
                            Rd = (int32_t)divu_uint32_t(Rs1, Rs2)
# CPP:                         } else {
                            Rd = divu_uint64_t(Rs1, Rs2)
# CPP:                         }


        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::czero_eqz(['\n                        Rd = rvSext(Rs2) == 0 ? 0 : rvSext(Rs1);\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = rvSext(Rs2) == 0 ? 0 : rvSext(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::sra(['\n                        Rd = rvSext(Rs1_sd) >> rvSelect(Rs2<4:0>, Rs2<5:0>);\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = rvSext(Rs1) >> rvSelect(bits(Rs2, 4, 0), bits(Rs2, 5, 0))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::minu(['\n                        Rd = rvSext(std::min(rvZext(Rs1), rvZext(Rs2)));\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

# CPP:                         Rd = rvSext(std::min(rvZext(Rs1), rvZext(Rs2)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::bext(["\n                        Rs2 &= (rvSelect(32, 64) - 1);\n                        // It doesn't need to sign ext because MSB is always 0\n                        Rd = (Rs1 >> Rs2) & 0x1;\n                    "],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rs2 &= (rvSelect(32, 64) - 1)
                        // It doesn't need to sign ext because MSB is always 0
                        Rd = (Rs1 >> Rs2) & 0x1
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::ror(['\n                        uint64_t xlen = rvSelect(32, 64);\n                        int shamt = Rs2 & (xlen - 1);\n                        Rd = rvSext((rvZext(Rs1) >> shamt)\n                            | (Rs1 << ((xlen - shamt) & (xlen - 1))));\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        uint64_t xlen = rvSelect(32, 64)
                        int shamt = Rs2 & (xlen - 1)
                        Rd = rvSext((rvZext(Rs1) >> shamt)
                            | (Rs1 << ((xlen - shamt) & (xlen - 1))))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::or(['\n                        Rd = rvSext(Rs1 | Rs2);\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = rvSext(Rs1 | Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::rem(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd_sd = rem_int32_t(Rs1, Rs2);\n                        } else {\n                            Rd_sd = rem_int64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        if (mach_inst.rv_type == RV32) {
                            Rd = rem_int32_t(Rs1, Rs2)
# CPP:                         } else {
                            Rd = rem_int64_t(Rs1, Rs2)
# CPP:                         }


        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::max(['\n                        Rd_sd = std::max(rvSext(Rs1_sd), rvSext(Rs2_sd));\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

# CPP:                         Rd = std::max(rvSext(Rs1), rvSext(Rs2))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::sh3add(['\n                        Rd = rvSext((Rs1 << 3) + Rs2);\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = rvSext((Rs1 << 3) + Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::orn(['\n                        Rd = rvSext(Rs1 | (~Rs2));\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = rvSext(Rs1 | (~Rs2))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::and(['\n                        Rd = rvSext(Rs1 & Rs2);\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = rvSext(Rs1 & Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::remu(['\n                        if (mach_inst.rv_type == RV32) {\n                            Rd = (int32_t)remu_uint32_t(Rs1, Rs2);\n                        } else {\n                            Rd = remu_uint64_t(Rs1, Rs2);\n                        }\n                    ', 'IntDivOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        if (mach_inst.rv_type == RV32) {
                            Rd = (int32_t)remu_uint32_t(Rs1, Rs2)
# CPP:                         } else {
                            Rd = remu_uint64_t(Rs1, Rs2)
# CPP:                         }


        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::packh(["\n                        // It doesn't need to sign ext as MSB is always 0\n                        Rd = (Rs2_ub << 8) | Rs1_ub;\n                    "],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        // It doesn't need to sign ext as MSB is always 0
                        Rd = (Rs2 << 8) | Rs1
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::maxu(['\n                        Rd = rvSext(std::max(rvZext(Rs1), rvZext(Rs2)));\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

# CPP:                         Rd = rvSext(std::max(rvZext(Rs1), rvZext(Rs2)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::czero_nez(['\n                        Rd = rvSext(Rs2) != 0 ? 0 : rvSext(Rs1);\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = rvSext(Rs2) != 0 ? 0 : rvSext(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::andn(['\n                        Rd = rvSext(Rs1 & (~Rs2));\n                    '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = rvSext(Rs1 & (~Rs2))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# UOp::lui((['\n            Rd = (sext_20(imm) << 12);\n        '], {}))
    def execute(self, xc, trace_data=None):



            Rd = (sext_20(imm) << 12)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0)]
        parts = ["lui"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# ROp::addw(['\n                            Rd_sd = Rs1_sw + Rs2_sw;\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = Rs1 + Rs2
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::mulw(['\n                            Rd_sd = (int32_t)(Rs1_sw*Rs2_sw);\n                        ', 'IntMultOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = (int32_t)(Rs1*Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::add_uw(['\n                            Rd = Rs1_uw + Rs2;\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = Rs1 + Rs2
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::subw(['\n                            Rd_sd = Rs1_sw - Rs2_sw;\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = Rs1 - Rs2
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::sllw(['\n                            Rd_sd = Rs1_sw << Rs2<4:0>;\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = Rs1 << bits(Rs2, 4, 0)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::rolw(['\n                            int shamt = Rs2 & (32 - 1);\n                            Rd = (int32_t) ((Rs1_uw << shamt)\n                                | (Rs1_uw >> ((32 - shamt) & (32 - 1))));\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            int shamt = Rs2 & (32 - 1)
                            Rd = (int32_t) ((Rs1 << shamt)
                                | (Rs1 >> ((32 - shamt) & (32 - 1))))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::sh1add_uw(['\n                            Rd = (((uint64_t)Rs1_uw) << 1) + Rs2;\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = (((uint64_t)Rs1) << 1) + Rs2
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::divw(['\n                            Rd_sd = div_int32_t(Rs1, Rs2);\n                        ', 'IntDivOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = div_int32_t(Rs1, Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::packw(['\n                            Rd_sd = sext_32((Rs2_uh << 16) | Rs1_uh);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = sext_32((Rs2 << 16) | Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::sh2add_uw(['\n                            Rd = (((uint64_t)Rs1_uw) << 2) + Rs2;\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = (((uint64_t)Rs1) << 2) + Rs2
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::srlw(['\n                            Rd_sd = (int32_t)(Rs1_uw >> Rs2<4:0>);\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = (int32_t)(Rs1 >> bits(Rs2, 4, 0))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::divuw(['\n                            Rd = sext_32(divu_uint32_t(Rs1, Rs2));\n                        ', 'IntDivOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = sext_32(divu_uint32_t(Rs1, Rs2))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::sraw(['\n                            Rd_sd = Rs1_sw >> Rs2<4:0>;\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = Rs1 >> bits(Rs2, 4, 0)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::rorw(['\n                            int shamt = Rs2 & (32 - 1);\n                            Rd = (int32_t) ((Rs1_uw >> shamt)\n                                | (Rs1_uw << ((32 - shamt) & (32 - 1))));\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            int shamt = Rs2 & (32 - 1)
                            Rd = (int32_t) ((Rs1 >> shamt)
                                | (Rs1 << ((32 - shamt) & (32 - 1))))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::remw(['\n                            Rd_sd = rem_int32_t(Rs1, Rs2);\n                        ', 'IntDivOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = rem_int32_t(Rs1, Rs2)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# ROp::sh3add_uw(['\n                            Rd = (((uint64_t)Rs1_uw) << 3) + Rs2;\n                        '],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            Rd = (((uint64_t)Rs1) << 3) + Rs2
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# ROp::remuw(['\n                        Rd = sext_32(remu_uint32_t(Rs1, Rs2));\n                    ', 'IntDivOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        Rd = sext_32(remu_uint32_t(Rs1, Rs2))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fmadd_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(freg(Fs1_bits)),\n                                         f32(freg(Fs2_bits)),\n                                         f32(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        Fs3_bits = xc.get_reg_operand(self, 2)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f32_mulAdd(f32(freg(Fs1_bits)),
                                         f32(freg(Fs2_bits)),
                                         f32(freg(Fs3_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fmadd_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(freg(Fs1_bits)),\n                                         f64(freg(Fs2_bits)),\n                                         f64(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        Fs3_bits = xc.get_reg_operand(self, 2)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f64_mulAdd(f64(freg(Fs1_bits)),
                                         f64(freg(Fs2_bits)),
                                         f64(freg(Fs3_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fmadd_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(freg(Fs1_bits)),\n                                         f16(freg(Fs2_bits)),\n                                         f16(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        Fs3_bits = xc.get_reg_operand(self, 2)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f16_mulAdd(f16(freg(Fs1_bits)),
                                         f16(freg(Fs2_bits)),
                                         f16(freg(Fs3_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fmsub_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(freg(Fs1_bits)),\n                                    f32(freg(Fs2_bits)),\n                                    f32(f32(freg(Fs3_bits)).v ^\n                                        mask(31, 31))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        Fs3_bits = xc.get_reg_operand(self, 2)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f32_mulAdd(f32(freg(Fs1_bits)),
                                    f32(freg(Fs2_bits)),
                                    f32(f32(freg(Fs3_bits)).v ^
                                        mask(31, 31))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fmsub_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(freg(Fs1_bits)),\n                                    f64(freg(Fs2_bits)),\n                                    f64(f64(freg(Fs3_bits)).v ^\n                                        mask(63, 63))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        Fs3_bits = xc.get_reg_operand(self, 2)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f64_mulAdd(f64(freg(Fs1_bits)),
                                    f64(freg(Fs2_bits)),
                                    f64(f64(freg(Fs3_bits)).v ^
                                        mask(63, 63))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fmsub_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(freg(Fs1_bits)),\n                                    f16(freg(Fs2_bits)),\n                                    f16(f16(freg(Fs3_bits)).v ^\n                                        mask(15, 15))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        Fs3_bits = xc.get_reg_operand(self, 2)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f16_mulAdd(f16(freg(Fs1_bits)),
                                    f16(freg(Fs2_bits)),
                                    f16(f16(freg(Fs3_bits)).v ^
                                        mask(15, 15))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fnmsub_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(f32(freg(Fs1_bits)).v ^\n                                             mask(31, 31)),\n                                         f32(freg(Fs2_bits)),\n                                         f32(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        Fs3_bits = xc.get_reg_operand(self, 2)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f32_mulAdd(f32(f32(freg(Fs1_bits)).v ^
                                             mask(31, 31)),
                                         f32(freg(Fs2_bits)),
                                         f32(freg(Fs3_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fnmsub_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(f64(freg(Fs1_bits)).v ^\n                                             mask(63, 63)),\n                                         f64(freg(Fs2_bits)),\n                                         f64(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        Fs3_bits = xc.get_reg_operand(self, 2)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f64_mulAdd(f64(f64(freg(Fs1_bits)).v ^
                                             mask(63, 63)),
                                         f64(freg(Fs2_bits)),
                                         f64(freg(Fs3_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fnmsub_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(f16(freg(Fs1_bits)).v ^\n                                             mask(15, 15)),\n                                         f16(freg(Fs2_bits)),\n                                         f16(freg(Fs3_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        Fs3_bits = xc.get_reg_operand(self, 2)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f16_mulAdd(f16(f16(freg(Fs1_bits)).v ^
                                             mask(15, 15)),
                                         f16(freg(Fs2_bits)),
                                         f16(freg(Fs3_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fnmadd_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mulAdd(f32(f32(freg(Fs1_bits)).v ^\n                                             mask(31, 31)),\n                                    f32(freg(Fs2_bits)),\n                                    f32(f32(freg(Fs3_bits)).v ^\n                                        mask(31, 31))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        Fs3_bits = xc.get_reg_operand(self, 2)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f32_mulAdd(f32(f32(freg(Fs1_bits)).v ^
                                             mask(31, 31)),
                                    f32(freg(Fs2_bits)),
                                    f32(f32(freg(Fs3_bits)).v ^
                                        mask(31, 31))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fnmadd_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mulAdd(f64(f64(freg(Fs1_bits)).v ^\n                                             mask(63, 63)),\n                                    f64(freg(Fs2_bits)),\n                                    f64(f64(freg(Fs3_bits)).v ^\n                                        mask(63, 63))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        Fs3_bits = xc.get_reg_operand(self, 2)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f64_mulAdd(f64(f64(freg(Fs1_bits)).v ^
                                             mask(63, 63)),
                                    f64(freg(Fs2_bits)),
                                    f64(f64(freg(Fs3_bits)).v ^
                                        mask(63, 63))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fnmadd_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mulAdd(f16(f16(freg(Fs1_bits)).v ^\n                                             mask(15, 15)),\n                                    f16(freg(Fs2_bits)),\n                                    f16(f16(freg(Fs3_bits)).v ^\n                                        mask(15, 15))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultAccOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)
        Fs3_bits = xc.get_reg_operand(self, 2)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f16_mulAdd(f16(f16(freg(Fs1_bits)).v ^
                                             mask(15, 15)),
                                    f16(freg(Fs2_bits)),
                                    f16(f16(freg(Fs3_bits)).v ^
                                        mask(15, 15))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fadd_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_add(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f32_add(f32(freg(Fs1_bits)),
                                      f32(freg(Fs2_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fadd_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_add(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f64_add(f64(freg(Fs1_bits)),
                                      f64(freg(Fs2_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fadd_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_add(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f16_add(f16(freg(Fs1_bits)),
                                      f16(freg(Fs2_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fsub_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_sub(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f32_sub(f32(freg(Fs1_bits)),
                                      f32(freg(Fs2_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fsub_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_sub(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f64_sub(f64(freg(Fs1_bits)),
                                      f64(freg(Fs2_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fsub_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_sub(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatAddOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f16_sub(f16(freg(Fs1_bits)),
                                      f16(freg(Fs2_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fmul_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_mul(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f32_mul(f32(freg(Fs1_bits)),
                                      f32(freg(Fs2_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fmul_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_mul(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f64_mul(f64(freg(Fs1_bits)),
                                      f64(freg(Fs2_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fmul_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_mul(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatMultOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f16_mul(f16(freg(Fs1_bits)),
                                      f16(freg(Fs2_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fdiv_s(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f32_div(f32(freg(Fs1_bits)),\n                                      f32(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatDivOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f32_div(f32(freg(Fs1_bits)),
                                      f32(freg(Fs2_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fdiv_d(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f64_div(f64(freg(Fs1_bits)),\n                                      f64(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatDivOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f64_div(f64(freg(Fs1_bits)),
                                      f64(freg(Fs2_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fdiv_h(['\n                    RM_REQUIRED;\n                    freg_t fd;\n                    fd = freg(f16_div(f16(freg(Fs1_bits)),\n                                      f16(freg(Fs2_bits))));\n                    Fd_bits = fd.v;\n                ', 'FloatDivOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                    RM_REQUIRED
                    freg_t fd
                    fd = freg(f16_div(f16(freg(Fs1_bits)),
                                      f16(freg(Fs2_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fsgnj_s(['\n                        auto sign = bits(unboxF32(Fs2_bits), 31);\n                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        auto sign = bits(unboxF32(Fs2_bits), 31)
                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,
                                                    sign))
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fsgnjn_s(['\n                        auto sign = ~bits(unboxF32(Fs2_bits), 31);\n                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        auto sign = ~bits(unboxF32(Fs2_bits), 31)
                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,
                                                    sign))
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fsgnjx_s(['\n                        auto sign = bits(\n                            unboxF32(Fs1_bits) ^ unboxF32(Fs2_bits), 31);\n                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        auto sign = bits(
                            unboxF32(Fs1_bits) ^ unboxF32(Fs2_bits), 31)
                        Fd_bits = boxF32(insertBits(unboxF32(Fs1_bits), 31,
                                                    sign))
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fsgnj_d(['\n                        Fd_bits = insertBits(Fs2_bits, 62, 0, Fs1_bits);\n                    ', 'FloatMiscOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Fd_bits = insertBits(Fs2_bits, 62, 0, Fs1_bits)
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fsgnjn_d(['\n                        Fd_bits = insertBits(~Fs2_bits, 62, 0, Fs1_bits);\n                    ', 'FloatMiscOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Fd_bits = insertBits(~Fs2_bits, 62, 0, Fs1_bits)
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fsgnjx_d(['\n                        Fd_bits = insertBits(\n                                Fs1_bits ^ Fs2_bits, 62, 0, Fs1_bits);\n                    ', 'FloatMiscOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Fd_bits = insertBits(
                                Fs1_bits ^ Fs2_bits, 62, 0, Fs1_bits)
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fsgnj_h(['\n                        auto sign = bits(unboxF16(Fs2_bits), 15);\n                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        auto sign = bits(unboxF16(Fs2_bits), 15)
                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,
                                                    sign))
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fsgnjn_h(['\n                        auto sign = ~bits(unboxF16(Fs2_bits), 15);\n                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        auto sign = ~bits(unboxF16(Fs2_bits), 15)
                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,
                                                    sign))
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fsgnjx_h(['\n                        auto sign = bits(\n                            unboxF16(Fs1_bits) ^ unboxF16(Fs2_bits), 15);\n                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,\n                                                    sign));\n                        ', 'FloatMiscOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        auto sign = bits(
                            unboxF16(Fs1_bits) ^ unboxF16(Fs2_bits), 15)
                        Fd_bits = boxF16(insertBits(unboxF16(Fs1_bits), 15,
                                                    sign))
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fmin_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        float32_t fd;\n                        bool less = f32_lt_quiet(fs1, fs2) ||\n                            (f32_eq(fs1, fs2) && bits(fs1.v, 31));\n\n                        fd = less || isNaNF32UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF32UI(fs1.v) && isNaNF32UI(fs2.v))\n                            fd = f32(defaultNaNF32UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        float32_t fs1 = f32(freg(Fs1_bits))
                        float32_t fs2 = f32(freg(Fs2_bits))
                        float32_t fd
                        bool less = f32_lt_quiet(fs1, fs2) ||
                            (f32_eq(fs1, fs2) && bits(fs1.v, 31))
                        fd = less || isNaNF32UI(fs2.v) ? fs1 : fs2
                        if (isNaNF32UI(fs1.v) && isNaNF32UI(fs2.v))
                            fd = f32(defaultNaNF32UI)
                        Fd_bits = freg(fd).v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fmax_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        float32_t fd;\n                        bool greater = f32_lt_quiet(fs2, fs1) ||\n                            (f32_eq(fs2, fs1) && bits(fs2.v, 31));\n\n                        fd = greater || isNaNF32UI(fs2.v) ? fs1: fs2;\n                        if (isNaNF32UI(fs1.v) && isNaNF32UI(fs2.v))\n                            fd = f32(defaultNaNF32UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        float32_t fs1 = f32(freg(Fs1_bits))
                        float32_t fs2 = f32(freg(Fs2_bits))
                        float32_t fd
                        bool greater = f32_lt_quiet(fs2, fs1) ||
                            (f32_eq(fs2, fs1) && bits(fs2.v, 31))
                        fd = greater || isNaNF32UI(fs2.v) ? fs1: fs2
                        if (isNaNF32UI(fs1.v) && isNaNF32UI(fs2.v))
                            fd = f32(defaultNaNF32UI)
                        Fd_bits = freg(fd).v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fminm_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        bool less = f32_lt_quiet(fs1, fs2) ||\n                                    (f32_eq(fs2, fs1) && (fs1.v & F32_SIGN));\n                        if (isNaNF32UI(fs1.v) || isNaNF32UI(fs2.v)) {\n                            Fd_bits = freg(f32(defaultNaNF32UI)).v;\n                        }\n                        else {\n                            Fd_bits = less ? fs1.v : fs2.v;\n                        }\n                        ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        float32_t fs1 = f32(freg(Fs1_bits))
                        float32_t fs2 = f32(freg(Fs2_bits))
                        bool less = f32_lt_quiet(fs1, fs2) ||
                                    (f32_eq(fs2, fs1) && (fs1.v & F32_SIGN))
                        if (isNaNF32UI(fs1.v) || isNaNF32UI(fs2.v)) {
                            Fd_bits = freg(f32(defaultNaNF32UI)).v
# CPP:                         }
# CPP:                         else {
                            Fd_bits = less ? fs1.v : fs2.v
# CPP:                         }


        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fmaxm_s(['\n                        float32_t fs1 = f32(freg(Fs1_bits));\n                        float32_t fs2 = f32(freg(Fs2_bits));\n                        bool greater = f32_lt_quiet(fs2, fs1) ||\n                                    (f32_eq(fs2, fs1) && (fs2.v & F32_SIGN));\n                        if (isNaNF32UI(fs1.v) || isNaNF32UI(fs2.v)) {\n                            Fd_bits = freg(f32(defaultNaNF32UI)).v;\n                        }\n                        else {\n                            Fd_bits = greater ? fs1.v : fs2.v;\n                        }\n                        ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        float32_t fs1 = f32(freg(Fs1_bits))
                        float32_t fs2 = f32(freg(Fs2_bits))
                        bool greater = f32_lt_quiet(fs2, fs1) ||
                                    (f32_eq(fs2, fs1) && (fs2.v & F32_SIGN))
                        if (isNaNF32UI(fs1.v) || isNaNF32UI(fs2.v)) {
                            Fd_bits = freg(f32(defaultNaNF32UI)).v
# CPP:                         }
# CPP:                         else {
                            Fd_bits = greater ? fs1.v : fs2.v
# CPP:                         }


        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fmin_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        float64_t fd;\n                        bool less = f64_lt_quiet(fs1, fs2) ||\n                            (f64_eq(fs1, fs2) && bits(fs1.v, 63));\n\n                        fd = less || isNaNF64UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF64UI(fs1.v) && isNaNF64UI(fs2.v))\n                            fd = f64(defaultNaNF64UI);\n                        Fd_bits = freg(fd).v;\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        float64_t fs1 = f64(freg(Fs1_bits))
                        float64_t fs2 = f64(freg(Fs2_bits))
                        float64_t fd
                        bool less = f64_lt_quiet(fs1, fs2) ||
                            (f64_eq(fs1, fs2) && bits(fs1.v, 63))
                        fd = less || isNaNF64UI(fs2.v) ? fs1 : fs2
                        if (isNaNF64UI(fs1.v) && isNaNF64UI(fs2.v))
                            fd = f64(defaultNaNF64UI)
                        Fd_bits = freg(fd).v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fmax_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        float64_t fd;\n                        bool greater = f64_lt_quiet(fs2, fs1) ||\n                            (f64_eq(fs2, fs1) && bits(fs2.v, 63));\n\n                        fd = greater || isNaNF64UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF64UI(fs1.v) && isNaNF64UI(fs2.v))\n                            fd = f64(defaultNaNF64UI);\n                        Fd_bits = freg(fd).v;\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        float64_t fs1 = f64(freg(Fs1_bits))
                        float64_t fs2 = f64(freg(Fs2_bits))
                        float64_t fd
                        bool greater = f64_lt_quiet(fs2, fs1) ||
                            (f64_eq(fs2, fs1) && bits(fs2.v, 63))
                        fd = greater || isNaNF64UI(fs2.v) ? fs1 : fs2
                        if (isNaNF64UI(fs1.v) && isNaNF64UI(fs2.v))
                            fd = f64(defaultNaNF64UI)
                        Fd_bits = freg(fd).v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fminm_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        bool less = f64_lt_quiet(fs1, fs2) ||\n                                    (f64_eq(fs2, fs1) && (fs1.v & F64_SIGN));\n                        if (isNaNF64UI(fs1.v) || isNaNF64UI(fs2.v)) {\n                            Fd_bits = freg(f64(defaultNaNF64UI)).v;\n                        }\n                        else {\n                            Fd_bits = less ? fs1.v : fs2.v;\n                        }\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        float64_t fs1 = f64(freg(Fs1_bits))
                        float64_t fs2 = f64(freg(Fs2_bits))
                        bool less = f64_lt_quiet(fs1, fs2) ||
                                    (f64_eq(fs2, fs1) && (fs1.v & F64_SIGN))
                        if (isNaNF64UI(fs1.v) || isNaNF64UI(fs2.v)) {
                            Fd_bits = freg(f64(defaultNaNF64UI)).v
# CPP:                         }
# CPP:                         else {
                            Fd_bits = less ? fs1.v : fs2.v
# CPP:                         }


        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fmaxm_d(['\n                        float64_t fs1 = f64(freg(Fs1_bits));\n                        float64_t fs2 = f64(freg(Fs2_bits));\n                        bool greater = f64_lt_quiet(fs2, fs1) ||\n                                    (f64_eq(fs2, fs1) && (fs2.v & F64_SIGN));\n                        if (isNaNF64UI(fs1.v) || isNaNF64UI(fs2.v)) {\n                            Fd_bits = freg(f64(defaultNaNF64UI)).v;\n                        }\n                        else {\n                            Fd_bits = greater ? fs1.v : fs2.v;\n                        }\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        float64_t fs1 = f64(freg(Fs1_bits))
                        float64_t fs2 = f64(freg(Fs2_bits))
                        bool greater = f64_lt_quiet(fs2, fs1) ||
                                    (f64_eq(fs2, fs1) && (fs2.v & F64_SIGN))
                        if (isNaNF64UI(fs1.v) || isNaNF64UI(fs2.v)) {
                            Fd_bits = freg(f64(defaultNaNF64UI)).v
# CPP:                         }
# CPP:                         else {
                            Fd_bits = greater ? fs1.v : fs2.v
# CPP:                         }


        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fmin_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        float16_t fd;\n                        bool less = f16_lt_quiet(fs1, fs2) ||\n                            (f16_eq(fs1, fs2) && bits(fs1.v, 15));\n\n                        fd = less || isNaNF16UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF16UI(fs1.v) && isNaNF16UI(fs2.v))\n                            fd = f16(defaultNaNF16UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        float16_t fs1 = f16(freg(Fs1_bits))
                        float16_t fs2 = f16(freg(Fs2_bits))
                        float16_t fd
                        bool less = f16_lt_quiet(fs1, fs2) ||
                            (f16_eq(fs1, fs2) && bits(fs1.v, 15))
                        fd = less || isNaNF16UI(fs2.v) ? fs1 : fs2
                        if (isNaNF16UI(fs1.v) && isNaNF16UI(fs2.v))
                            fd = f16(defaultNaNF16UI)
                        Fd_bits = freg(fd).v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fmax_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        float16_t fd;\n                        bool greater = f16_lt_quiet(fs2, fs1) ||\n                            (f16_eq(fs2, fs1) && bits(fs2.v, 15));\n\n                        fd = greater || isNaNF16UI(fs2.v) ? fs1 : fs2;\n                        if (isNaNF16UI(fs1.v) && isNaNF16UI(fs2.v))\n                            fd = f16(defaultNaNF16UI);\n                        Fd_bits = freg(fd).v;\n                        ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        float16_t fs1 = f16(freg(Fs1_bits))
                        float16_t fs2 = f16(freg(Fs2_bits))
                        float16_t fd
                        bool greater = f16_lt_quiet(fs2, fs1) ||
                            (f16_eq(fs2, fs1) && bits(fs2.v, 15))
                        fd = greater || isNaNF16UI(fs2.v) ? fs1 : fs2
                        if (isNaNF16UI(fs1.v) && isNaNF16UI(fs2.v))
                            fd = f16(defaultNaNF16UI)
                        Fd_bits = freg(fd).v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fminm_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        bool less = f16_lt_quiet(fs1, fs2) ||\n                                    (f16_eq(fs2, fs1) && (fs1.v & F16_SIGN));\n                        if (isNaNF16UI(fs1.v) || isNaNF16UI(fs2.v)) {\n                            Fd_bits = freg(f16(defaultNaNF16UI)).v;\n                        }\n                        else {\n                            Fd_bits = less ? fs1.v : fs2.v;\n                        }\n                        ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        float16_t fs1 = f16(freg(Fs1_bits))
                        float16_t fs2 = f16(freg(Fs2_bits))
                        bool less = f16_lt_quiet(fs1, fs2) ||
                                    (f16_eq(fs2, fs1) && (fs1.v & F16_SIGN))
                        if (isNaNF16UI(fs1.v) || isNaNF16UI(fs2.v)) {
                            Fd_bits = freg(f16(defaultNaNF16UI)).v
# CPP:                         }
# CPP:                         else {
                            Fd_bits = less ? fs1.v : fs2.v
# CPP:                         }


        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fmaxm_h(['\n                        float16_t fs1 = f16(freg(Fs1_bits));\n                        float16_t fs2 = f16(freg(Fs2_bits));\n                        bool greater = f16_lt_quiet(fs2, fs1) ||\n                                    (f16_eq(fs2, fs1) && (fs2.v & F16_SIGN));\n                        if (isNaNF16UI(fs1.v) || isNaNF16UI(fs2.v))\n                            Fd_bits = freg(f16(defaultNaNF16UI)).v;\n                        else\n                            Fd_bits = greater ? fs1.v : fs2.v;\n                        ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        float16_t fs1 = f16(freg(Fs1_bits))
                        float16_t fs2 = f16(freg(Fs2_bits))
                        bool greater = f16_lt_quiet(fs2, fs1) ||
                                    (f16_eq(fs2, fs1) && (fs2.v & F16_SIGN))
                        if (isNaNF16UI(fs1.v) || isNaNF16UI(fs2.v))
                            Fd_bits = freg(f16(defaultNaNF16UI)).v
                        else
                            Fd_bits = greater ? fs1.v : fs2.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fcvt_s_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_to_f32(f64(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(f64_to_f32(f64(freg(Fs1_bits))))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fcvt_s_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_to_f32(f16(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(f16_to_f32(f16(freg(Fs1_bits))))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fround_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_roundToInt(\n                            f32(freg(Fs1_bits)), rm, false));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(f32_roundToInt(
                            f32(freg(Fs1_bits)), rm, false))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::froundnx_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_roundToInt(\n                            f32(freg(Fs1_bits)), rm, true));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(f32_roundToInt(
                            f32(freg(Fs1_bits)), rm, true))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fcvt_d_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_to_f64(f32(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(f32_to_f64(f32(freg(Fs1_bits))))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fcvt_d_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_to_f64(f16(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(f16_to_f64(f16(freg(Fs1_bits))))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fround_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_roundToInt(\n                            f64(freg(Fs1_bits)), rm, false));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(f64_roundToInt(
                            f64(freg(Fs1_bits)), rm, false))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::froundnx_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_roundToInt(\n                            f64(freg(Fs1_bits)), rm, true));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(f64_roundToInt(
                            f64(freg(Fs1_bits)), rm, true))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fcvt_h_s(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f32_to_f16(f32(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(f32_to_f16(f32(freg(Fs1_bits))))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fcvt_h_d(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f64_to_f16(f64(freg(Fs1_bits))));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(f64_to_f16(f64(freg(Fs1_bits))))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fround_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_roundToInt(\n                            f16(freg(Fs1_bits)), rm, false));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(f16_roundToInt(
                            f16(freg(Fs1_bits)), rm, false))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::froundnx_h(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(f16_roundToInt(\n                            f16(freg(Fs1_bits)), rm, true));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(f16_roundToInt(
                            f16(freg(Fs1_bits)), rm, true))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                    if (RS2 != 0) {

                                "source reg x1", mach_inst)
# CPP:                     }
                    freg_t fd
                    RM_REQUIRED
                    fd = freg(f32_sqrt(f32(freg(Fs1_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                    if (RS2 != 0) {

                                "source reg x1", mach_inst)
# CPP:                     }
                    freg_t fd
                    RM_REQUIRED
                    fd = freg(f64_sqrt(f64(freg(Fs1_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                    if (RS2 != 0) {

                                "source reg x1", mach_inst)
# CPP:                     }
                    freg_t fd
                    RM_REQUIRED
                    fd = freg(f16_sqrt(f16(freg(Fs1_bits))))
                    Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fle_s(['\n                        Rd = f32_le(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f32_le(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::flt_s(['\n                        Rd = f32_lt(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f32_lt(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::feq_s(['\n                        Rd = f32_eq(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f32_eq(f32(freg(Fs1_bits)), f32(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::fleq_s(['\n                        Rd = f32_le_quiet(f32(freg(Fs1_bits)),\n                            f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f32_le_quiet(f32(freg(Fs1_bits)),
                            f32(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::fltq_s(['\n                        Rd = f32_lt_quiet(f32(freg(Fs1_bits)),\n                            f32(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f32_lt_quiet(f32(freg(Fs1_bits)),
                            f32(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fle_d(['\n                        Rd = f64_le(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f64_le(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::flt_d(['\n                        Rd = f64_lt(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f64_lt(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::feq_d(['\n                        Rd = f64_eq(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f64_eq(f64(freg(Fs1_bits)), f64(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::fleq_d(['\n                        Rd = f64_le_quiet(f64(freg(Fs1_bits)),\n                            f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f64_le_quiet(f64(freg(Fs1_bits)),
                            f64(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::fltq_d(['\n                        Rd = f64_lt_quiet(f64(freg(Fs1_bits)),\n                            f64(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f64_lt_quiet(f64(freg(Fs1_bits)),
                            f64(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fle_h(['\n                        Rd = f16_le(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f16_le(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::flt_h(['\n                        Rd = f16_lt(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f16_lt(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::feq_h(['\n                        Rd = f16_eq(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f16_eq(f16(freg(Fs1_bits)), f16(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::fleq_h(['\n                        Rd = f16_le_quiet(f16(freg(Fs1_bits)),\n                            f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f16_le_quiet(f16(freg(Fs1_bits)),
                            f16(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::fltq_h(['\n                        Rd = f16_lt_quiet(f16(freg(Fs1_bits)),\n                            f16(freg(Fs2_bits)));\n                    ', 'FloatCmpOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)
        Fs2_bits = xc.get_reg_operand(self, 1)

                        Rd = f16_lt_quiet(f16(freg(Fs1_bits)),
                            f16(freg(Fs2_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fmvp_d_x(['\n                            ui64_f64 ui;\n                            ui.ui = ((uint64_t)Rs2) << 32;\n                            ui.ui |= (uint32_t)Rs1;\n                            Fd_bits = freg(f64(ui.ui)).v;\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            ui64_f64 ui
                            ui.ui = ((uint64_t)Rs2) << 32
                            ui.ui |= (uint32_t)Rs1
                            Fd_bits = freg(f64(ui.ui)).v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fcvt_w_s(['\n                        RM_REQUIRED;\n                        Rd_sd = sext_32(f32_to_i32(f32(freg(Fs1_bits)), rm,\n                                                    true));\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        Rd = sext_32(f32_to_i32(f32(freg(Fs1_bits)), rm,
                                                    true))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::fcvt_wu_s(['\n                        RM_REQUIRED;\n                        Rd = sext_32(f32_to_ui32(f32(freg(Fs1_bits)), rm,\n                                                  true));\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        Rd = sext_32(f32_to_ui32(f32(freg(Fs1_bits)), rm,
                                                  true))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::fcvt_l_s(['\n                            RM_REQUIRED;\n                            Rd_sd = f32_to_i64(f32(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                            RM_REQUIRED
                            Rd = f32_to_i64(f32(freg(Fs1_bits)), rm, true)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fcvt_lu_s(['\n                            RM_REQUIRED;\n                            Rd = f32_to_ui64(f32(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                            RM_REQUIRED
                            Rd = f32_to_ui64(f32(freg(Fs1_bits)), rm, true)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fcvt_w_d(['\n                        RM_REQUIRED;\n                        Rd_sd = sext_32(f64_to_i32(f64(freg(Fs1_bits)), rm,\n                                                    true));\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        Rd = sext_32(f64_to_i32(f64(freg(Fs1_bits)), rm,
                                                    true))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::fcvt_wu_d(['\n                        RM_REQUIRED;\n                        Rd = sext_32(f64_to_ui32(f64(freg(Fs1_bits)), rm,\n                                                  true));\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        Rd = sext_32(f64_to_ui32(f64(freg(Fs1_bits)), rm,
                                                  true))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::fcvt_l_d(['\n                            RM_REQUIRED;\n                            Rd_sd = f64_to_i64(f64(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                            RM_REQUIRED
                            Rd = f64_to_i64(f64(freg(Fs1_bits)), rm, true)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fcvt_lu_d(['\n                            RM_REQUIRED;\n                            Rd = f64_to_ui64(f64(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                            RM_REQUIRED
                            Rd = f64_to_ui64(f64(freg(Fs1_bits)), rm, true)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fcvtmod_w_d(['\n                        RM_REQUIRED;\n\n                        uint64_t a = f64(freg(Fs1_bits)).v;\n\n                        uint32_t sign = signF64UI(a);\n                        uint32_t exp  = expF64UI(a);\n                        uint64_t frac = fracF64UI(a);\n\n                        bool inexact = false;\n                        bool invalid = false;\n\n                        if (exp == 0) {\n                            inexact = (frac != 0);\n                            frac = 0;\n                        } else if (exp == 0x7ff) {\n                            \n                            invalid = true;\n                            frac = 0;\n                        } else {\n                            int true_exp = exp - 1023;\n                            int shift = true_exp - 52;\n\n                            \n                            frac |= 1ull << 52;\n\n                            \n                            if (shift >= 64) {\n                                \n                                frac = 0;\n                            } else  if ((shift >= 0) && (shift < 64)) {\n                                \n                                frac <<= shift;\n                            } else if ((shift > -64) && (shift < 0)) {\n                                \n                                inexact = (frac << (64 + shift)) != 0;\n                                frac >>= -shift;\n                            } else {\n                                \n                                frac = 0;\n                                inexact = true;\n                            }\n\n                            \n                            if (true_exp > 31 || frac\n                                > (sign ? 0x80000000ull : 0x7fffffff)) {\n                                \n                                invalid = true;\n                                inexact = false;  \n                            }\n\n                            \n                            if (sign) {\n                                frac = -frac;\n                            }\n                        }\n\n                        Rd = sext_32(frac);\n                        softfloat_exceptionFlags =\n                            (inexact ? softfloat_flag_inexact : 0) |\n                            (invalid ? softfloat_flag_invalid : 0);\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        uint64_t a = f64(freg(Fs1_bits)).v
                        uint32_t sign = signF64UI(a)
                        uint32_t exp  = expF64UI(a)
                        uint64_t frac = fracF64UI(a)
                        bool inexact = false
                        bool invalid = false
                        if (exp == 0) {
                            inexact = (frac != 0)
                            frac = 0
                        } else if (exp == 0x7ff) {

                            invalid = true
                            frac = 0
# CPP:                         } else {
                            int true_exp = exp - 1023
                            int shift = true_exp - 52
                            frac |= 1ull << 52
                            if (shift >= 64) {

                                frac = 0
                            } else  if ((shift >= 0) && (shift < 64)) {

                                frac <<= shift
                            } else if ((shift > -64) && (shift < 0)) {

                                inexact = (frac << (64 + shift)) != 0
                                frac >>= -shift
# CPP:                             } else {

                                frac = 0
                                inexact = true
# CPP:                             }


                            if (true_exp > 31 || frac
# CPP:                                 > (sign ? 0x80000000ull : 0x7fffffff)) {

                                invalid = true
                                inexact = false
# CPP:                             }


                            if (sign) {
                                frac = -frac
# CPP:                             }
# CPP:                         }

                        Rd = sext_32(frac)
                        softfloat_exceptionFlags =
                            (inexact ? softfloat_flag_inexact : 0) |
                            (invalid ? softfloat_flag_invalid : 0)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fcvt_w_h(['\n                        RM_REQUIRED;\n                        Rd_sd = sext_32(f16_to_i32(f16(freg(Fs1_bits)), rm,\n                                                    true));\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        Rd = sext_32(f16_to_i32(f16(freg(Fs1_bits)), rm,
                                                    true))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::fcvt_wu_h(['\n                        RM_REQUIRED;\n                        Rd = sext_32(f16_to_ui32(f16(freg(Fs1_bits)), rm,\n                                                  true));\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        Rd = sext_32(f16_to_ui32(f16(freg(Fs1_bits)), rm,
                                                  true))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::fcvt_l_h(['\n                            RM_REQUIRED;\n                            Rd_sd = f16_to_i64(f16(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                            RM_REQUIRED
                            Rd = f16_to_i64(f16(freg(Fs1_bits)), rm, true)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fcvt_lu_h(['\n                            RM_REQUIRED;\n                            Rd = f16_to_ui64(f16(freg(Fs1_bits)), rm, true);\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                            RM_REQUIRED
                            Rd = f16_to_ui64(f16(freg(Fs1_bits)), rm, true)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fcvt_s_w(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(i32_to_f32(Rs1_sw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(i32_to_f32(Rs1))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fcvt_s_wu(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(ui32_to_f32(Rs1_uw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(ui32_to_f32(Rs1))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fcvt_s_l(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(i64_to_f32(Rs1_ud));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            RM_REQUIRED
                            freg_t fd
                            fd = freg(i64_to_f32(Rs1))
                            Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fcvt_s_lu(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(ui64_to_f32(Rs1));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            RM_REQUIRED
                            freg_t fd
                            fd = freg(ui64_to_f32(Rs1))
                            Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fcvt_d_w(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(i32_to_f64(Rs1_sw));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(i32_to_f64(Rs1))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fcvt_d_wu(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(ui32_to_f64(Rs1_uw));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(ui32_to_f64(Rs1))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fcvt_d_l(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(i64_to_f64(Rs1_sd));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            RM_REQUIRED
                            freg_t fd
                            fd = freg(i64_to_f64(Rs1))
                            Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fcvt_d_lu(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(ui64_to_f64(Rs1));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            RM_REQUIRED
                            freg_t fd
                            fd = freg(ui64_to_f64(Rs1))
                            Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fcvt_h_w(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(i32_to_f16((int32_t)Rs1_sw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(i32_to_f16((int32_t)Rs1))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fcvt_h_wu(['\n                        RM_REQUIRED;\n                        freg_t fd;\n                        fd = freg(ui32_to_f16((uint32_t)Rs1_uw));\n                        Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        RM_REQUIRED
                        freg_t fd
                        fd = freg(ui32_to_f16((uint32_t)Rs1))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fcvt_h_l(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(i64_to_f16(Rs1_ud));\n                            Fd_bits = fd.v;\n                            ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            RM_REQUIRED
                            freg_t fd
                            fd = freg(i64_to_f16(Rs1))
                            Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fcvt_h_lu(['\n                            RM_REQUIRED;\n                            freg_t fd;\n                            fd = freg(ui64_to_f16(Rs1));\n                            Fd_bits = fd.v;\n                            ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            RM_REQUIRED
                            freg_t fd
                            fd = freg(ui64_to_f16(Rs1))
                            Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fmv_x_w(['\n                        uint64_t result = (uint32_t)Fs1_bits;\n                        if ((result&0x80000000) != 0) {\n                            result |= (0xFFFFFFFFULL << 32);\n                        }\n                        Rd = result;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        uint64_t result = (uint32_t)Fs1_bits
                        if ((result&0x80000000) != 0) {
                            result |= (0xFFFFFFFFULL << 32)
# CPP:                         }
                        Rd = result
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::fclass_s(['\n                        Rd = rvSext(f32_classify(f32(freg(Fs1_bits))));\n                    ', 'FloatMiscOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        Rd = rvSext(f32_classify(f32(freg(Fs1_bits))))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fmv_x_d(['\n                                Rd = freg(Fs1_bits).v;\n                            ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                                Rd = freg(Fs1_bits).v
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fmvh_x_d(['\n                                ui64_f64 ui;\n                                ui.f = f64(freg(Fs1_bits));\n                                Rd = sext_32(ui.ui >> 32);\n                            ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                                ui64_f64 ui
                                ui.f = f64(freg(Fs1_bits))
                                Rd = sext_32(ui.ui >> 32)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fclass_d(['\n                        Rd = f64_classify(f64(freg(Fs1_bits)));\n                    ', 'FloatMiscOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        Rd = f64_classify(f64(freg(Fs1_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fmv_x_h(['\n                        uint64_t result = (uint16_t)Fs1_bits;\n                        if ((result&0x8000) != 0) {\n                            result |= (0xFFFFFFFFFFFFULL << 16);\n                        }\n                        Rd = result;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        uint64_t result = (uint16_t)Fs1_bits
                        if ((result&0x8000) != 0) {
                            result |= (0xFFFFFFFFFFFFULL << 16)
# CPP:                         }
                        Rd = result
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# FPROp::fclass_h(['\n                        Rd = f16_classify(f16(freg(Fs1_bits)));\n                    ', 'FloatMiscOp'],{})
    def execute(self, xc, trace_data=None):


        Fs1_bits = xc.get_reg_operand(self, 0)

                        Rd = f16_classify(f16(freg(Fs1_bits)))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fmv_w_x(['\n                            freg_t fd;\n                            fd = freg(f32(Rs1_uw));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            freg_t fd
                            fd = freg(f32(Rs1))
                            Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fli_s(['\n                            static const uint32_t imm[32] = {\n                                [0b00000] = 0xbf800000,  \n                                [0b00001] = 0x00800000,  \n                                [0b00010] = 0x37800000,  \n                                [0b00011] = 0x38000000,  \n                                [0b00100] = 0x3b800000,  \n                                [0b00101] = 0x3c000000,  \n                                [0b00110] = 0x3d800000,  \n                                [0b00111] = 0x3e000000,  \n                                [0b01000] = 0x3e800000,  \n                                [0b01001] = 0x3ea00000,  \n                                [0b01010] = 0x3ec00000,  \n                                [0b01011] = 0x3ee00000,  \n                                [0b01100] = 0x3f000000,  \n                                [0b01101] = 0x3f200000,  \n                                [0b01110] = 0x3f400000,  \n                                [0b01111] = 0x3f600000,  \n                                [0b10000] = 0x3f800000,  \n                                [0b10001] = 0x3fa00000,  \n                                [0b10010] = 0x3fc00000,  \n                                [0b10011] = 0x3fe00000,  \n                                [0b10100] = 0x40000000,  \n                                [0b10101] = 0x40200000,  \n                                [0b10110] = 0x40400000,  \n                                [0b10111] = 0x40800000,  \n                                [0b11000] = 0x41000000,  \n                                [0b11001] = 0x41800000,  \n                                [0b11010] = 0x43000000,  \n                                [0b11011] = 0x43800000,  \n                                [0b11100] = 0x47000000,  \n                                [0b11101] = 0x47800000,  \n                                [0b11110] = 0x7f800000,  \n                                [0b11111] = defaultNaNF32UI\n                            };\n                            freg_t fd;\n                            fd = freg(f32(imm[RS1]));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):



# CPP:                             static const uint32_t imm[32] = {
                                [0b00000] = 0xbf800000,
                                [0b00001] = 0x00800000,
                                [0b00010] = 0x37800000,
                                [0b00011] = 0x38000000,
                                [0b00100] = 0x3b800000,
                                [0b00101] = 0x3c000000,
                                [0b00110] = 0x3d800000,
                                [0b00111] = 0x3e000000,
                                [0b01000] = 0x3e800000,
                                [0b01001] = 0x3ea00000,
                                [0b01010] = 0x3ec00000,
                                [0b01011] = 0x3ee00000,
                                [0b01100] = 0x3f000000,
                                [0b01101] = 0x3f200000,
                                [0b01110] = 0x3f400000,
                                [0b01111] = 0x3f600000,
                                [0b10000] = 0x3f800000,
                                [0b10001] = 0x3fa00000,
                                [0b10010] = 0x3fc00000,
                                [0b10011] = 0x3fe00000,
                                [0b10100] = 0x40000000,
                                [0b10101] = 0x40200000,
                                [0b10110] = 0x40400000,
                                [0b10111] = 0x40800000,
                                [0b11000] = 0x41000000,
                                [0b11001] = 0x41800000,
                                [0b11010] = 0x43000000,
                                [0b11011] = 0x43800000,
                                [0b11100] = 0x47000000,
                                [0b11101] = 0x47800000,
                                [0b11110] = 0x7f800000,
                                [0b11111] = defaultNaNF32UI
# CPP:                             }
                            freg_t fd
                            fd = freg(f32(imm[RS1]))
                            Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# FPROp::fmv_d_x(['\n                            freg_t fd;\n                            fd = freg(f64(Rs1));\n                            Fd_bits = fd.v;\n                        ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                            freg_t fd
                            fd = freg(f64(Rs1))
                            Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fli_d(['\n                        static const uint64_t imm[32] = {\n                            [0b00000] = 0xbff0000000000000ull,  \n                            [0b00001] = 0x0010000000000000ull,  \n                            [0b00010] = 0x3ef0000000000000ull,  \n                            [0b00011] = 0x3f00000000000000ull,  \n                            [0b00100] = 0x3f70000000000000ull,  \n                            [0b00101] = 0x3f80000000000000ull,  \n                            [0b00110] = 0x3fb0000000000000ull,  \n                            [0b00111] = 0x3fc0000000000000ull,  \n                            [0b01000] = 0x3fd0000000000000ull,  \n                            [0b01001] = 0x3fd4000000000000ull,  \n                            [0b01010] = 0x3fd8000000000000ull,  \n                            [0b01011] = 0x3fdc000000000000ull,  \n                            [0b01100] = 0x3fe0000000000000ull,  \n                            [0b01101] = 0x3fe4000000000000ull,  \n                            [0b01110] = 0x3fe8000000000000ull,  \n                            [0b01111] = 0x3fec000000000000ull,  \n                            [0b10000] = 0x3ff0000000000000ull,  \n                            [0b10001] = 0x3ff4000000000000ull,  \n                            [0b10010] = 0x3ff8000000000000ull,  \n                            [0b10011] = 0x3ffc000000000000ull,  \n                            [0b10100] = 0x4000000000000000ull,  \n                            [0b10101] = 0x4004000000000000ull,  \n                            [0b10110] = 0x4008000000000000ull,  \n                            [0b10111] = 0x4010000000000000ull,  \n                            [0b11000] = 0x4020000000000000ull,  \n                            [0b11001] = 0x4030000000000000ull,  \n                            [0b11010] = 0x4060000000000000ull,  \n                            [0b11011] = 0x4070000000000000ull,  \n                            [0b11100] = 0x40e0000000000000ull,  \n                            [0b11101] = 0x40f0000000000000ull,  \n                            [0b11110] = 0x7ff0000000000000ull,  \n                            [0b11111] = defaultNaNF64UI\n                        };\n                        freg_t fd;\n                        fd = freg(f64(imm[RS1]));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):



# CPP:                         static const uint64_t imm[32] = {
                            [0b00000] = 0xbff0000000000000ull,
                            [0b00001] = 0x0010000000000000ull,
                            [0b00010] = 0x3ef0000000000000ull,
                            [0b00011] = 0x3f00000000000000ull,
                            [0b00100] = 0x3f70000000000000ull,
                            [0b00101] = 0x3f80000000000000ull,
                            [0b00110] = 0x3fb0000000000000ull,
                            [0b00111] = 0x3fc0000000000000ull,
                            [0b01000] = 0x3fd0000000000000ull,
                            [0b01001] = 0x3fd4000000000000ull,
                            [0b01010] = 0x3fd8000000000000ull,
                            [0b01011] = 0x3fdc000000000000ull,
                            [0b01100] = 0x3fe0000000000000ull,
                            [0b01101] = 0x3fe4000000000000ull,
                            [0b01110] = 0x3fe8000000000000ull,
                            [0b01111] = 0x3fec000000000000ull,
                            [0b10000] = 0x3ff0000000000000ull,
                            [0b10001] = 0x3ff4000000000000ull,
                            [0b10010] = 0x3ff8000000000000ull,
                            [0b10011] = 0x3ffc000000000000ull,
                            [0b10100] = 0x4000000000000000ull,
                            [0b10101] = 0x4004000000000000ull,
                            [0b10110] = 0x4008000000000000ull,
                            [0b10111] = 0x4010000000000000ull,
                            [0b11000] = 0x4020000000000000ull,
                            [0b11001] = 0x4030000000000000ull,
                            [0b11010] = 0x4060000000000000ull,
                            [0b11011] = 0x4070000000000000ull,
                            [0b11100] = 0x40e0000000000000ull,
                            [0b11101] = 0x40f0000000000000ull,
                            [0b11110] = 0x7ff0000000000000ull,
                            [0b11111] = defaultNaNF64UI
# CPP:                         }
                        freg_t fd
                        fd = freg(f64(imm[RS1]))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# FPROp::fmv_h_x(['\n                        freg_t fd;\n                        fd = freg(f16(Rs1_uh));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                        freg_t fd
                        fd = freg(f16(Rs1))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# FPROp::fli_h(['\n                        static const uint16_t imm[32] = {\n                            [0b00000] = 0xbc00,  \n                            [0b00001] = 0x0400,  \n                            [0b00010] = 0x0100,  \n                            [0b00011] = 0x0200,  \n                            [0b00100] = 0x1c00,  \n                            [0b00101] = 0x2000,  \n                            [0b00110] = 0x2c00,  \n                            [0b00111] = 0x3000,  \n                            [0b01000] = 0x3400,  \n                            [0b01001] = 0x3500,  \n                            [0b01010] = 0x3600,  \n                            [0b01011] = 0x3700,  \n                            [0b01100] = 0x3800,  \n                            [0b01101] = 0x3900,  \n                            [0b01110] = 0x3a00,  \n                            [0b01111] = 0x3b00,  \n                            [0b10000] = 0x3c00,  \n                            [0b10001] = 0x3d00,  \n                            [0b10010] = 0x3e00,  \n                            [0b10011] = 0x3f00,  \n                            [0b10100] = 0x4000,  \n                            [0b10101] = 0x4100,  \n                            [0b10110] = 0x4200,  \n                            [0b10111] = 0x4400,  \n                            [0b11000] = 0x4800,  \n                            [0b11001] = 0x4c00,  \n                            [0b11010] = 0x5800,  \n                            [0b11011] = 0x5c00,  \n                            [0b11100] = 0x7800,  \n                            [0b11101] = 0x7c00,  \n                            [0b11110] = 0x7c00,  \n                            [0b11111] = defaultNaNF16UI\n                        };\n                        freg_t fd;\n                        fd = freg(f16(imm[RS1]));\n                        Fd_bits = fd.v;\n                    ', 'FloatCvtOp'],{})
    def execute(self, xc, trace_data=None):



# CPP:                         static const uint16_t imm[32] = {
                            [0b00000] = 0xbc00,
                            [0b00001] = 0x0400,
                            [0b00010] = 0x0100,
                            [0b00011] = 0x0200,
                            [0b00100] = 0x1c00,
                            [0b00101] = 0x2000,
                            [0b00110] = 0x2c00,
                            [0b00111] = 0x3000,
                            [0b01000] = 0x3400,
                            [0b01001] = 0x3500,
                            [0b01010] = 0x3600,
                            [0b01011] = 0x3700,
                            [0b01100] = 0x3800,
                            [0b01101] = 0x3900,
                            [0b01110] = 0x3a00,
                            [0b01111] = 0x3b00,
                            [0b10000] = 0x3c00,
                            [0b10001] = 0x3d00,
                            [0b10010] = 0x3e00,
                            [0b10011] = 0x3f00,
                            [0b10100] = 0x4000,
                            [0b10101] = 0x4100,
                            [0b10110] = 0x4200,
                            [0b10111] = 0x4400,
                            [0b11000] = 0x4800,
                            [0b11001] = 0x4c00,
                            [0b11010] = 0x5800,
                            [0b11011] = 0x5c00,
                            [0b11100] = 0x7800,
                            [0b11101] = 0x7c00,
                            [0b11110] = 0x7c00,
                            [0b11111] = defaultNaNF16UI
# CPP:                         }
                        freg_t fd
                        fd = freg(f16(imm[RS1]))
                        Fd_bits = fd.v
        final_val = Fd_bits
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(floatRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntFormat::vadd_vv(['\n                        Vd_vu[i] = Vs2_vu[i] + Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntFormat::vandn_vv(['\n                        Vd_vu[i] = Vs2_vu[i] & (~Vs1_vu[i]);\n                    ', 'OPIVV', 'SimdAluOp'],{})


# VectorIntFormat::vsub_vv(['\n                        Vd_vu[i] = Vs2_vu[i] - Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntFormat::vminu_vv(['\n                        Vd_vu[i] = Vs2_vu[i] < Vs1_vu[i] ?\n                                Vs2_vu[i] : Vs1_vu[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntFormat::vmin_vv(['\n                        Vd_vi[i] = Vs2_vi[i] < Vs1_vi[i] ?\n                                Vs2_vi[i] : Vs1_vi[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntFormat::vmaxu_vv(['\n                        Vd_vu[i] = Vs2_vu[i] > Vs1_vu[i] ?\n                                Vs2_vu[i] : Vs1_vu[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntFormat::vmax_vv(['\n                        Vd_vi[i] = Vs2_vi[i] > Vs1_vi[i] ?\n                                Vs2_vi[i] : Vs1_vi[i];\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntFormat::vand_vv(['\n                        Vd_vu[i] = Vs2_vu[i] & Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAluOp'],{})


# VectorIntFormat::vor_vv(['\n                        Vd_vu[i] = Vs2_vu[i] | Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAluOp'],{})


# VectorIntFormat::vxor_vv(['\n                        Vd_vu[i] = Vs2_vu[i] ^ Vs1_vu[i];\n                    ', 'OPIVV', 'SimdAluOp'],{})


# VectorGatherFormat::vrgather_vv((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint64_t idx = Vs1_vu[i]\n                                - vs2_elems * vs2_idx;\n                            if (Vs1_vu[i] >= vlmax)\n                                Vd_vu[i] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVV', 'SimdMiscOp'], {}))


# VectorGatherFormat::vrgatherei16_vv((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint32_t idx = Vs1_uh[i + vs1_bias]\n                                - vs2_elems * vs2_idx;\n                            if (Vs1_uh[i + vs1_bias] >= vlmax)\n                                Vd_vu[i + vd_bias] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i + vd_bias] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVV', 'SimdMiscOp'], {}))


# VectorIntFormat::vadc_vvm(['\n                            Vd_vi[i] = Vs2_vi[i] + Vs1_vi[i]\n                                    + elem_mask(v0, ei);\n                        ', 'OPIVV', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vsbc_vvm(['\n                            Vd_vi[i] = Vs2_vi[i] - Vs1_vi[i]\n                                    - elem_mask(v0, ei);\n                        ', 'OPIVV', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vror_vv(['\n                        Vd_vu[i] =   (Vs2_vu[i] >> (Vs1_vu[i] & (sew - 1)))\n                                   | (Vs2_vu[i] <<\n                                        ((sew - Vs1_vu[i]) & (sew - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vrol_vv(['\n                        Vd_vu[i] =   (Vs2_vu[i] << (Vs1_vu[i] & (sew - 1)))\n                                   | (Vs2_vu[i] >>\n                                        ((sew - Vs1_vu[i]) & (sew - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vmerge_vvm(['\n                            Vd_vu[i] = elem_mask(v0, ei)\n                                    ? Vs1_vu[i]\n                                    : Vs2_vu[i];\n                        ', 'OPIVV', 'SimdMiscOp'],{})


# VectorIntFormat::vmv_v_v(['\n                                Vd_vu[i] = Vs1_vu[i];\n                            ', 'OPIVV', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntVxsatFormat::vsaddu_vv(['\n                        Vd_vu[i] = sat_addu_vu(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsadd_vv(['\n                        Vd_vu[i] = sat_add_vi(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vssubu_vv(['\n                        Vd_vu[i] = sat_subu_vu(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vssub_vv(['\n                        Vd_vu[i] = sat_sub_vi(Vs2_vu[i], Vs1_vu[i],\n                            vxsatptr);\n                    ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsmul_vv(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        bool overflow = Vs1_vi[i] == Vs2_vi[i] &&\n                                        Vs1_vi[i] == min;\n                        __int128_t result = (__int128_t)Vs1_vi[i] *\n                                            (__int128_t)Vs2_vi[i];\n                        result = int_rounding___int128_t(\n                            result, 0 , sew - 1);\n                        result = result >> (sew - 1);\n                        if (overflow) {\n                            result = max;\n                            *vxsatptr = true;\n                        }\n\n                        Vd_vi[i] = (vi)result;\n                    ', 'OPIVV', 'SimdMultOp'],{})


# VectorIntFormat::vsll_vv(['\n                        Vd_vu[i] = Vs2_vu[i] << (Vs1_vu[i] & (sew - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vsrl_vv(['\n                        Vd_vu[i] = Vs2_vu[i] >> (Vs1_vu[i] & (sew - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vsra_vv(['\n                        Vd_vi[i] = Vs2_vi[i] >> (Vs1_vu[i] & (sew - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vssrl_vv(['\n                        int sh = Vs1_vu[i] & (sew - 1);\n                        __uint128_t val = Vs2_vu[i];\n\n                        val = int_rounding___uint128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vu[i] = val >> sh;\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntFormat::vssra_vv(['\n                        int sh = Vs1_vi[i] & (sew - 1);\n                        __int128_t val = Vs2_vi[i];\n\n                        val = int_rounding___int128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vi[i] = val >> sh;\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorReduceIntWideningFormat::vwredsumu_vs(['\n                        Vd_vwu[0] = reduce_loop(std::plus_vwu(),\n                            Vs1_vwu, Vs2_vu);\n                    ', 'OPIVV', 'SimdReduceAddOp'],{})


# VectorReduceIntWideningFormat::vwredsum_vs(['\n                        Vd_vwu[0] = reduce_loop(std::plus_vwi(),\n                            Vs1_vwi, Vs2_vi);\n                    ', 'OPIVV', 'SimdReduceAddOp'],{})


# VectorIntMaskFormat::vmadc_vvm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vu[i], Vs1_vu[i],\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmadc_vv(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vu[i], Vs1_vu[i]));\n                        ', 'OPIVV', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmsbc_vvm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Vs1_vi[i],\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVV', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmsbc_vv(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Vs1_vi[i]));\n                        ', 'OPIVV', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmseq_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] == Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsne_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] != Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsltu_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] < Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmslt_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] < Vs1_vi[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsleu_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] <= Vs1_vu[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsle_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] <= Vs1_vi[i]));\n                    ', 'OPIVV', 'SimdCmpOp'],{})


# VectorIntNarrowingFormat::vnsrl_wv(['\n                        Vd_vu[i + offset] = (vu)(Vs2_vwu[i] >>\n                            ((vwu)Vs1_vu[i + offset] & (sew * 2 - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnsra_wv(['\n                        Vd_vi[i + offset] = (vi)(Vs2_vwi[i] >>\n                            ((vwu)Vs1_vu[i + offset] & (sew * 2 - 1)));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnclipu_wv(['\n                        vu max = std::numeric_limits_vu::max();\n                        uint64_t sign_mask =\n                            std::numeric_limits_uint64_t::max() << sew;\n                        __uint128_t res = Vs2_vwu[i];\n                        unsigned shift = Vs1_vu[i + offset] & ((sew * 2) - 1);\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res & sign_mask) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vu[i + offset] = (vu)res;\n                    ', 'OPIVV', 'SimdCvtOp'],{})


# VectorIntNarrowingFormat::vnclip_wv(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        __int128_t res = Vs2_vwi[i];\n                        unsigned shift = Vs1_vi[i + offset] & ((sew * 2) - 1);\n\n                        res = int_rounding___int128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res < min) {\n                            res = min;\n                            // TODO: vxsat\n                        } else if (res > max) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vi[i + offset] = (vi)res;\n                    ', 'OPIVV', 'SimdCvtOp'],{})


# VectorIntWideningFormat::vwsll_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) <<\n                            (vwu(Vs1_vu[i + offset]) & ((vwu(sew) << 1) - 1));\n                    ', 'OPIVV', 'SimdShiftOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatFormat::vfadd_vv((['\n                    auto fd = fadd_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatAddOp'], {}))


# VectorReduceFloatFormat::vfredusum_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fadd_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceAddOp'], {}))


# VectorFloatFormat::vfsub_vv((['\n                    auto fd = fsub_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatAddOp'], {}))


# VectorReduceFloatFormat::vfredosum_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fadd_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceAddOp', 'IsSerializeAfter'], {}))


# VectorFloatFormat::vfmin_vv((['\n                    auto fd = fmin_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatCmpOp'], {}))


# VectorReduceFloatFormat::vfredmin_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fmin_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceCmpOp'], {}))


# VectorFloatFormat::vfmax_vv((['\n                    auto fd = fmax_et(ftype_et(Vs2_vu[i]),\n                                       ftype_et(Vs1_vu[i]));\n                    Vd_vu[i] = fd.v;\n                ', 'OPFVV', 'SimdFloatCmpOp'], {}))


# VectorReduceFloatFormat::vfredmax_vs((['\n                    Vd_vu[0] = reduce_loop([](const vu& src1, const vu& src2) {\n                        return fmax_et(ftype_et(src1), ftype_et(src2));\n                    }, Vs1_vu, Vs2_vu);\n                ', 'OPFVV', 'SimdFloatReduceCmpOp'], {}))


# VectorFloatFormat::vfsgnj_vv((['\n                    Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                         ftype_et(Vs1_vu[i]),\n                                         false, false).v;\n                ', 'OPFVV', 'SimdFloatCvtOp'], {}))


# VectorFloatFormat::vfsgnjn_vv((['\n                    Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                         ftype_et(Vs1_vu[i]),\n                                         true, false).v;\n                ', 'OPFVV', 'SimdFloatCvtOp'], {}))


# VectorFloatFormat::vfsgnjx_vv((['\n                    Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                         ftype_et(Vs1_vu[i]),\n                                         false, true).v;\n                ', 'OPFVV', 'SimdFloatCvtOp'], {}))


# VectorNonSplitFormat::vfmv_f_s((['\n                            freg_t fd = freg(ftype_et(Vs2_vu[0]));\n                            Fd_bits = fd.v;\n                        ', 'OPFVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))




# VectorFloatCvtFormat::vfcvt_f_xu_v(['\n                            auto fd = ui_to_f_et(Vs2_vu[i]);\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatCvtFormat::vfcvt_f_x_v(['\n                            auto fd = i_to_f_et(Vs2_vu[i]);\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatCvtFormat::vfcvt_rtz_xu_f_v(['\n                            Vd_vu[i] = f_to_ui_et(ftype_et(Vs2_vu[i]),\n                                                   softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatCvtFormat::vfcvt_rtz_x_f_v(['\n                            Vd_vu[i] = f_to_i_et(ftype_et(Vs2_vu[i]),\n                                                  softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})




# VectorFloatWideningCvtFormat::vfwcvt_f_xu_v(['\n                            auto fd = ui_to_wf_vu(Vs2_vu[i + offset]);\n                            Vd_vwu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatWideningCvtFormat::vfwcvt_f_x_v(['\n                            auto fd = i_to_wf_vu(Vs2_vu[i + offset]);\n                            Vd_vwu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatWideningCvtFormat::vfwcvt_f_f_v(['\n                            auto fd = f_to_wf_et(\n                                ftype_et(Vs2_vu[i + offset]));\n                            Vd_vwu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatWideningCvtFormat::vfwcvt_rtz_xu_f_v(['\n                            Vd_vwu[i] = f_to_wui_et(\n                                ftype_et(Vs2_vu[i + offset]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatWideningCvtFormat::vfwcvt_rtz_x_f_v(['\n                            Vd_vwu[i] = f_to_wi_et(\n                                ftype_et(Vs2_vu[i + offset]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})




# VectorFloatNarrowingCvtFormat::vfncvt_f_xu_w(['\n                            auto fd = ui_to_nf_et(Vs2_vwu[i]);\n                            Vd_vu[i + offset] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatNarrowingCvtFormat::vfncvt_f_x_w(['\n                            auto fd = i_to_nf_et(Vs2_vwu[i]);\n                            Vd_vu[i + offset] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatNarrowingCvtFormat::vfncvt_f_f_w(['\n                            auto fd = f_to_nf_et(ftype_ewt(Vs2_vwu[i]));\n                            Vd_vu[i + offset] = fd.v;\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})



# VectorFloatNarrowingCvtFormat::vfncvt_rtz_xu_f_w(['\n                            Vd_vu[i + offset] = f_to_nui_vu(\n                                ftype_ewt(Vs2_vwu[i]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# VectorFloatNarrowingCvtFormat::vfncvt_rtz_x_f_w(['\n                            Vd_vu[i + offset] = f_to_ni_vu(\n                                ftype_ewt(Vs2_vwu[i]),\n                                softfloat_round_minMag);\n                        ', 'OPFVV', 'SimdFloatCvtOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatCvtFormat::vfsqrt_v(['\n                            auto fd = fsqrt_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatSqrtOp'],{})


# VectorFloatCvtFormat::vfrsqrt7_v(['\n                            auto fd = frsqrte7_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatSqrtOp'],{})


# VectorFloatCvtFormat::vfrec7_v(['\n                            auto fd = frecip7_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdFloatDivOp'],{})


# VectorFloatCvtFormat::vfclass_v(['\n                            auto fd = fclassify_et(ftype_et(Vs2_vu[i]));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVV', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatMaskFormat::vmfeq_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            feq_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfle_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            fle_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmflt_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            flt_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfne_vv(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            !feq_et(ftype_et(Vs2_vu[i]),\n                                    ftype_et(Vs1_vu[i])));\n                    ', 'OPFVV', 'SimdFloatCmpOp'],{})


# VectorFloatFormat::vfdiv_vv(['\n                        auto fd = fdiv_et(ftype_et(Vs2_vu[i]),\n                                           ftype_et(Vs1_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatDivOp'],{})


# VectorFloatFormat::vfmul_vv(['\n                        auto fd = fmul_et(ftype_et(Vs2_vu[i]),\n                                           ftype_et(Vs1_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultOp'],{})


# VectorFloatFormat::vfmadd_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmadd_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_et(Vs1_vu[i]),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmsub_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_et(Vs1_vu[i]),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmsub_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmacc_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]),\n                                            ftype_et(Vs3_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmacc_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs1_vu[i])),\n                                            ftype_et(Vs2_vu[i]),\n                                            fneg(ftype_et(Vs3_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmsac_vv(['\n                        auto fd = fmadd_et(ftype_et(Vs1_vu[i]),\n                                            ftype_et(Vs2_vu[i]),\n                                            fneg(ftype_et(Vs3_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmsac_vv(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs1_vu[i])),\n                                            ftype_et(Vs2_vu[i]),\n                                            ftype_et(Vs3_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorReduceFloatWideningFormat::vfwredusum_vs((['\n                        Vd_vwu[0] = reduce_loop(\n                            [](const vwu& src1, const vu& src2) {\n                                return fadd_ewt(\n                                    ftype_ewt(src1),\n                                    f_to_wf_et(ftype_et(src2))\n                                );\n                            }, Vs1_vwu, Vs2_vu);\n                    ', 'OPFVV', 'SimdFloatReduceAddOp'], {}))


# VectorReduceFloatWideningFormat::vfwredosum_vs((['\n                        Vd_vwu[0] = reduce_loop(\n                            [](const vwu& src1, const vu& src2) {\n                                return fadd_ewt(\n                                    ftype_ewt(src1),\n                                    f_to_wf_et(ftype_et(src2))\n                                );\n                            }, Vs1_vwu, Vs2_vu);\n                    ', 'OPFVV', 'SimdFloatReduceAddOp', 'IsSerializeAfter'], {}))


# VectorFloatWideningFormat::vfwadd_vv(['\n                        auto fd = fadd_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwsub_vv(['\n                        auto fd = fsub_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwadd_wv(['\n                        auto fd = fadd_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwsub_wv(['\n                        auto fd = fsub_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwmul_vv(['\n                        auto fd = fmul_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_et(Vs1_vu[i + offset])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultOp'],{})


# VectorFloatWideningFormat::vfwmacc_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_et(Vs1_vu[i + offset])),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwnmacc_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_et(Vs1_vu[i + offset]))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwmsac_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_et(Vs1_vu[i + offset])),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwnmsac_vv(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_et(Vs1_vu[i + offset]))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVV', 'SimdFloatMultAccOp'],{})


# Unknown::unknown(([], {}))

# VectorReduceIntFormat::vredsum_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::plus_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAddOp'],{})


# VectorReduceIntFormat::vredand_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::bit_and_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAluOp'],{})


# VectorReduceIntFormat::vredor_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::bit_or_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAluOp'],{})


# VectorReduceIntFormat::vredxor_vs(['\n                        Vd_vi[0] =\n                            reduce_loop(std::bit_xor_vi(), Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceAluOp'],{})


# VectorReduceIntFormat::vredminu_vs(['\n                        Vd_vu[0] =\n                            reduce_loop([](const vu& src1, const vu& src2) {\n                                return std::min_vu(src1, src2);\n                            }, Vs1_vu, Vs2_vu);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


# VectorReduceIntFormat::vredmin_vs(['\n                        Vd_vi[0] =\n                            reduce_loop([](const vi& src1, const vi& src2) {\n                                return std::min_vi(src1, src2);\n                            }, Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


# VectorReduceIntFormat::vredmaxu_vs(['\n                        Vd_vu[0] =\n                            reduce_loop([](const vu& src1, const vu& src2) {\n                                return std::max_vu(src1, src2);\n                            }, Vs1_vu, Vs2_vu);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


# VectorReduceIntFormat::vredmax_vs(['\n                        Vd_vi[0] =\n                            reduce_loop([](const vi& src1, const vi& src2) {\n                                return std::max_vi(src1, src2);\n                            }, Vs1_vi, Vs2_vi);\n                    ', 'OPMVV', 'SimdReduceCmpOp'],{})


# VectorIntFormat::vaaddu_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] + Vs1_vu[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntFormat::vaadd_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] + Vs1_vi[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntFormat::vasubu_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] - Vs1_vu[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntFormat::vasub_vv(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] - Vs1_vi[i];\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntFormat::vclmul_vv(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Vs1_vu[i];\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 0; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 << j;\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vclmulh_vv(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Vs1_vu[i];\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 1; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 >> (64-j);\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorNonSplitFormat::vmv_x_s((['\n                            Rd_ud = Vs2_vi[0];\n                        ', 'OPMVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# Vector1Vs1RdMaskFormat::vcpop_m((['\n                        uint64_t popcount = 0;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if(this->vm){\n                                popcount += vs2_lsb;\n                            }else{\n                                bool do_mask = elem_mask(v0, i);\n                                popcount += (vs2_lsb && do_mask);\n                            }\n                        }\n                        Rd_vu = popcount;\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# Vector1Vs1RdMaskFormat::vfirst_m((['\n                        int64_t pos = -1;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            if(this->vm == 0){\n                                if(elem_mask(v0, i)==0){\n                                    continue;\n                                }\n                            }\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (vs2_lsb) {\n                                pos = i;\n                                break;\n                            }\n                        }\n                        Rd_vu = pos;\n                    ', 'OPMVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# VectorIntExtFormat::vzext_vf8(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vu[i] = Vs2_vextu[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})



# VectorIntExtFormat::vsext_vf8(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vi[i] = Vs2_vext[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})



# VectorIntExtFormat::vzext_vf4(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vu[i] = Vs2_vextu[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})



# VectorIntExtFormat::vsext_vf4(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vi[i] = Vs2_vext[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})



# VectorIntExtFormat::vzext_vf2(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vu[i] = Vs2_vextu[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})



# VectorIntExtFormat::vsext_vf2(['\n                            auto offset = (vlen / SEW) * index;\n\n                            Vd_vi[i] = Vs2_vext[i + offset];\n                        ', 'OPMVV', 'SimdExtOp'],{})



# Unknown::unknown(([], {}))

# Vector1Vs1VdMaskFormat::vmsbf_m((['\n                        bool has_one = false;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (this->vm || elem_mask(v0, i)){\n                                uint64_t res = 0;\n                                if (!has_one && !vs2_lsb) {\n                                    res = 1;\n                                } else if (!has_one && vs2_lsb) {\n                                    has_one = true;\n                                }\n                                Vd_ub[i/8] = ASSIGN_VD_BIT(i, res);\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# Vector1Vs1VdMaskFormat::vmsof_m((['\n                        bool has_one = false;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (this->vm || elem_mask(v0, i)){\n                                uint64_t res = 0;\n                                if (!has_one && vs2_lsb) {\n                                    has_one = true;\n                                    res = 1;\n                                }\n                                Vd_ub[i/8] = ASSIGN_VD_BIT(i, res);\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# Vector1Vs1VdMaskFormat::vmsif_m((['\n                        bool has_one = false;\n                        for (uint32_t i = 0; i < (uint32_t)mach_inst.vl; i++) {\n                            bool vs2_lsb = elem_mask(Vs2_vu, i);\n                            if (this->vm || elem_mask(v0, i)){\n                                uint64_t res = 0;\n                                if (!has_one && !vs2_lsb) {\n                                    res = 1;\n                                } else if (!has_one && vs2_lsb) {\n                                    has_one = true;\n                                    res = 1;\n                                }\n                                Vd_ub[i/8] = ASSIGN_VD_BIT(i, res);\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# ViotaFormat::viota_m((['\n                        if (this->vm || elem_mask(v0, ei)) {\n                            Vd_vu[i] = *cnt;\n                            if (elem_mask(Vs2_vu, ei)) {\n                                *cnt = *cnt+1;\n                            }\n                        }\n                    ', 'OPMVV', 'SimdAluOp'], {}))


# VectorIntFormat::vid_v((['\n                        Vd_vu[i] = ei;\n                    ', 'OPMVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# VectorCompressFormat::vcompress_vm(['\n                        static uint64_t vcompress_cnt;\n                        static uint64_t vcompress_buf[65536];\n                        if(this->microIdx == 0) {\n                            vcompress_cnt = 0;\n                        }\n                        for (uint32_t i = 0; i < microVl; i++) {\n                            uint32_t num_regs = vtype_regs_per_group(vtype);\n                            uint32_t ei = i + num_elements_reg(vtype, vlen) *\n                                (this->microIdx % num_regs);\n                            if (elem_mask(Vs1_vu, ei) &&\n                                this->microIdx < num_regs) {\n                                vcompress_buf[vcompress_cnt] = Vs2_vu[i];\n                                Vd_vu[i] = vcompress_buf[vcompress_cnt];\n                                vcompress_cnt ++;\n                            }\n                            if (ei < vcompress_cnt &&\n                                this->microIdx >= num_regs) {\n                                Vd_vu[i] = vcompress_buf[ei];\n                            }\n                        }\n                    ', 'OPMVV', 'SimdMiscOp'],{})


# VectorMaskFormat::vmandn_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) & !elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmand_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) & elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) | elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmxor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) ^ elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmorn_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            elem_mask(Vs2_vu, i) | !elem_mask(Vs1_vu, i));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmnand_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            !(elem_mask(Vs2_vu, i) & elem_mask(Vs1_vu, i)));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmnor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            !(elem_mask(Vs2_vu, i) | elem_mask(Vs1_vu, i)));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorMaskFormat::vmxnor_mm(['\n                        Vd_ub[i/8] = ASSIGN_VD_BIT(i,\n                            !(elem_mask(Vs2_vu, i) ^ elem_mask(Vs1_vu, i)));\n                    ', 'OPMVV', 'SimdAluOp'],{})


# VectorIntFormat::vdivu_vv(['\n                        Vd_vu[i] = divu_vu(Vs2_vu[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


# VectorIntFormat::vdiv_vv(['\n                        Vd_vi[i] = div_vi(Vs2_vi[i], Vs1_vi[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


# VectorIntFormat::vremu_vv(['\n                        Vd_vu[i] = remu_vu(Vs2_vu[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


# VectorIntFormat::vrem_vv(['\n                        Vd_vi[i] = rem_vi(Vs2_vi[i], Vs1_vi[i]);\n                    ', 'OPMVV', 'SimdDivOp'],{})


# VectorIntFormat::vmulhu_vv(['\n                        Vd_vu[i] = mulhu_vu(Vs2_vu[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vmul_vv(['\n                        Vd_vi[i] = Vs2_vi[i] * Vs1_vi[i];\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vmulhsu_vv(['\n                        Vd_vi[i] = mulhsu_vi(Vs2_vi[i], Vs1_vu[i]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vmulh_vv(['\n                        Vd_vi[i] = mulh_vi(Vs2_vi[i], Vs1_vi[i]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntFormat::vmadd_vv(['\n                        Vd_vi[i] = Vs3_vi[i] * Vs1_vi[i] + Vs2_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntFormat::vnmsub_vv(['\n                        Vd_vi[i] = -(Vs3_vi[i] * Vs1_vi[i]) + Vs2_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntFormat::vmacc_vv(['\n                        Vd_vi[i] = Vs2_vi[i] * Vs1_vi[i] + Vs3_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntFormat::vnmsac_vv(['\n                        Vd_vi[i] = -(Vs2_vi[i] * Vs1_vi[i]) + Vs3_vi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwaddu_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset])\n                                + vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwadd_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                + vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsubu_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset])\n                                - vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsub_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                - vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwaddu_wv(['\n                        Vd_vwu[i] = Vs2_vwu[i] + vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwadd_wv(['\n                        Vd_vwi[i] = Vs2_vwi[i] + vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsubu_wv(['\n                        Vd_vwu[i] = Vs2_vwu[i] - vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsub_wv(['\n                        Vd_vwi[i] = Vs2_vwi[i] - vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwmulu_vv(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset])\n                                * vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmulsu_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                * vwu(Vs1_vu[i + offset]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmul_vv(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset])\n                                * vwi(Vs1_vi[i + offset]);\n                    ', 'OPMVV', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmaccu_vv(['\n                        Vd_vwu[i] = vwu(Vs1_vu[i + offset])\n                                * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwu[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmacc_vv(['\n                        Vd_vwi[i] = vwi(Vs1_vi[i + offset])\n                                * vwi(Vs2_vi[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmaccsu_vv(['\n                        Vd_vwi[i] = vwi(Vs1_vi[i + offset])\n                                * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVV', 'SimdMultAccOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vadd_vi(['\n                        Vd_vi[i] = Vs2_vi[i] + (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntFormat::vrsub_vi(['\n                        Vd_vi[i] = (vi)sext_5(SIMM5) - Vs2_vi[i];\n                    ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntFormat::vand_vi(['\n                        Vd_vi[i] = Vs2_vi[i] & (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAluOp'],{})


# VectorIntFormat::vor_vi(['\n                        Vd_vi[i] = Vs2_vi[i] | (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAluOp'],{})


# VectorIntFormat::vxor_vi(['\n                        Vd_vi[i] = Vs2_vi[i] ^ (vi)sext_5(SIMM5);\n                    ', 'OPIVI', 'SimdAluOp'],{})


# VectorGatherFormat::vrgather_vi((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        uint64_t zextImm = rvZext(SIMM5);\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint64_t idx = zextImm - vs2_elems * vs2_idx;\n                            if (zextImm >= vlmax)\n                                Vd_vu[i] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVI', 'SimdMiscOp'], {}))


# VectorSlideUpVIFormat::vslideup_vi((['\n                    int offset = (int)(uint64_t)(SIMM5);\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    RiscvISA::vreg_t old_vd;\n                    xc->getRegOperand(this, oldDstIdx, &old_vd);\n                    tmp_d0 = old_vd;\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVI', 'SimdMiscOp'], {}))


# VectorSlideDownVIFormat::vslidedown_vi((['\n                    int offset = (int)(uint64_t)(SIMM5);\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVI', 'SimdMiscOp'], {}))


# VectorIntFormat::vadc_vim(['\n                            Vd_vi[i] = Vs2_vi[i] +\n                                (vi)sext_5(SIMM5) + elem_mask(v0, ei);\n                        ', 'OPIVI', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vror_vi(['\n                        uint64_t shamt = SIMM5 | (BIT26 << 5);\n                        Vd_vu[i] =   (Vs2_vu[i] >> (shamt & (sew - 1)))\n                                   | (Vs2_vu[i] <<\n                                        ((sew - shamt) & (sew - 1)));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vmerge_vim(['\n                            Vd_vi[i] = elem_mask(v0, ei)\n                                    ? (vi)sext_5(SIMM5)\n                                    : Vs2_vi[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# VectorIntFormat::vmv_v_i(['\n                            Vd_vi[i] = (vi)sext_5(SIMM5);\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# VectorIntVxsatFormat::vsaddu_vi(['\n                        Vd_vu[i] = sat_addu_vu(Vs2_vu[i], (vu)sext_5(SIMM5),\n                            vxsatptr);\n                    ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsadd_vi(['\n                        Vd_vi[i] = sat_add_vi(Vs2_vi[i], (vi)sext_5(SIMM5),\n                            vxsatptr);\n                    ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntFormat::vsll_vi(['\n                        Vd_vu[i] = Vs2_vu[i] << ((vu)SIMM5 & (sew - 1) & 0x1f);\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vsrl_vi(['\n                        Vd_vu[i] = Vs2_vu[i] >> ((vu)SIMM5 & (sew - 1) & 0x1f);\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vssrl_vi(['\n                        int sh = SIMM5 & (vtype_SEW(vtype) - 1);\n                        __uint128_t res = Vs2_vu[i];\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , sh) >> sh;\n\n                        Vd_vu[i] = res;\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vsra_vi(['\n                        Vd_vi[i] = Vs2_vi[i] >> ((vu)SIMM5 & (sew - 1) & 0x1f);\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntFormat::vssra_vi(['\n                        int sh = SIMM5 & (sew - 1);\n                        __int128_t val = Vs2_vi[i];\n\n                        val = int_rounding___int128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vi[i] = val >> sh;\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VMvWholeFormat::vmv1r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# VMvWholeFormat::vmv2r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# VMvWholeFormat::vmv4r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# VMvWholeFormat::vmv8r_v(['\n                            Vd_ud[i] = Vs2_ud[i];\n                        ', 'OPIVI', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmadc_vim(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], (vi)sext_5(SIMM5),\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVI', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmadc_vi(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], (vi)sext_5(SIMM5)));\n                        ', 'OPIVI', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmseq_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] == (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsne_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] != (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsleu_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] <= (vu)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsle_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] <= (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsgtu_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] > (vu)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsgt_vi(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] > (vi)sext_5(SIMM5)));\n                    ', 'OPIVI', 'SimdCmpOp'],{})


# VectorIntNarrowingFormat::vnsrl_wi(['\n                        Vd_vu[i + offset] = (vu)(Vs2_vwu[i] >>\n                                            ((vwu)SIMM5 & (sew * 2 - 1)));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnsra_wi(['\n                        Vd_vi[i + offset] = (vi)(Vs2_vwi[i] >>\n                                            ((vwu)SIMM5 & (sew * 2 - 1)));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnclipu_wi(['\n                        vu max = std::numeric_limits_vu::max();\n                        uint64_t sign_mask =\n                            std::numeric_limits_uint64_t::max() << sew;\n                        __uint128_t res = Vs2_vwu[i];\n                        unsigned shift = VS1 & ((sew * 2) - 1);\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res & sign_mask) {\n                            // TODO: vxsat\n                            res = max;\n                        }\n\n                        Vd_vu[i + offset] = (vu)res;\n                    ', 'OPIVI', 'SimdCvtOp'],{})


# VectorIntNarrowingFormat::vnclip_wi(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        __int128_t res = Vs2_vwi[i];\n                        unsigned shift = VS1 & ((sew * 2) - 1);\n\n                        res = int_rounding___int128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res < min) {\n                            res = min;\n                            // TODO: vxsat\n                        } else if (res > max) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vi[i + offset] = (vi)res;\n                    ', 'OPIVI', 'SimdCvtOp'],{})


# VectorIntWideningFormat::vwsll_vi(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) <<\n                            (vwu(SIMM5) & ((vwu(sew) << 1) - 1));\n                    ', 'OPIVI', 'SimdShiftOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vadd_vx(['\n                        Vd_vu[i] = Vs2_vu[i] + Rs1_vu;\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntFormat::vandn_vx(['\n                        Vd_vu[i] = Vs2_vu[i] & (~Rs1_vu);\n                    ', 'OPIVX', 'SimdAluOp'],{})


# VectorIntFormat::vsub_vx(['\n                        Vd_vu[i] = Vs2_vu[i] - Rs1_vu;\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntFormat::vrsub_vx(['\n                        Vd_vu[i] = Rs1_vu - Vs2_vu[i];\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntFormat::vminu_vx(['\n                        Vd_vu[i] = std::min(Vs2_vu[i], Rs1_vu);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntFormat::vmin_vx(['\n                        Vd_vi[i] = std::min(Vs2_vi[i], Rs1_vi);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntFormat::vmaxu_vx(['\n                        Vd_vu[i] = std::max(Vs2_vu[i], Rs1_vu);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntFormat::vmax_vx(['\n                        Vd_vi[i] = std::max(Vs2_vi[i], Rs1_vi);\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntFormat::vand_vx(['\n                        Vd_vu[i] = Vs2_vu[i] & Rs1_vu;\n                    ', 'OPIVX', 'SimdAluOp'],{})


# VectorIntFormat::vor_vx(['\n                        Vd_vu[i] = Vs2_vu[i] | Rs1_vu;\n                    ', 'OPIVX', 'SimdAluOp'],{})


# VectorIntFormat::vxor_vx(['\n                        Vd_vu[i] = Vs2_vu[i] ^ Rs1_vu;\n                    ', 'OPIVX', 'SimdAluOp'],{})


# VectorSlideUpFormat::vslideup_vx((['\n                    int offset = (int)Rs1_vu;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorSlideDownFormat::vslidedown_vx((['\n                    int offset = (int)Rs1_vu;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorGatherFormat::vrgather_vx((['\n                    for (uint32_t i = 0; i < microVl; i++) {\n                        uint32_t ei = i + vs1_idx * vs1_elems + vs1_bias;\n                        uint64_t zextRs1 = rvZext(Rs1);\n                        if (this->vm || elem_mask(v0, ei)) {\n                            const uint64_t idx = zextRs1 - vs2_elems * vs2_idx;\n                            if (zextRs1 >= vlmax)\n                                Vd_vu[i] = 0;\n                            else if (idx < vs2_elems)\n                                Vd_vu[i] = Vs2_vu[idx];\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorIntFormat::vadc_vxm(['\n                            Vd_vi[i] = Vs2_vi[i] + Rs1_vi + elem_mask(v0, ei);\n                        ', 'OPIVX', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vsbc_vxm(['\n                            Vd_vi[i] = Vs2_vi[i] - Rs1_vi - elem_mask(v0, ei);\n                        ', 'OPIVX', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vror_vx(['\n                        Vd_vu[i] =   (Vs2_vu[i] >> (Rs1_vu & (sew - 1)))\n                                   | (Vs2_vu[i] <<\n                                        ((sew - Rs1_vu) & (sew - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vrol_vx(['\n                        Vd_vu[i] =   (Vs2_vu[i] << (Rs1_vu & (sew - 1)))\n                                   | (Vs2_vu[i] >>\n                                        ((sew - Rs1_vu) & (sew - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vmerge_vxm(['\n                            Vd_vu[i] = elem_mask(v0, ei) ? Rs1_vu : Vs2_vu[i];\n                        ', 'OPIVX', 'SimdMiscOp'],{})


# VectorIntFormat::vmv_v_x(['\n                                Vd_vu[i] = Rs1_vu;\n                            ', 'OPIVX', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntVxsatFormat::vsaddu_vx(['\n                        Vd_vu[i] = sat_addu_vu(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsadd_vx(['\n                        Vd_vu[i] = sat_add_vi(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vssubu_vx(['\n                        Vd_vu[i] = sat_subu_vu(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vssub_vx(['\n                        Vd_vu[i] = sat_sub_vi(Vs2_vu[i], Rs1_vu,\n                            vxsatptr);\n                    ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntVxsatFormat::vsmul_vx(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        bool overflow = Rs1_vi == Vs2_vi[i] && Rs1_vi == min;\n                        __int128_t result =\n                            (__int128_t)Rs1_vi * (__int128_t)Vs2_vi[i];\n                        result = int_rounding___uint128_t(\n                            result, 0 , sew - 1);\n                        result = result >> (sew - 1);\n                        if (overflow) {\n                            result = max;\n                            *vxsatptr = true;\n                        }\n\n                        Vd_vi[i] = (vi)result;\n                    ', 'OPIVX', 'SimdMultOp'],{})


# VectorIntFormat::vsll_vx(['\n                        Vd_vu[i] = Vs2_vu[i] << (Rs1_vu & (sew - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vsrl_vx(['\n                        Vd_vu[i] = Vs2_vu[i] >> (Rs1_vu & (sew - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vsra_vx(['\n                        Vd_vi[i] = Vs2_vi[i] >> (Rs1_vu & (sew - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vssrl_vx(['\n                        int sh = Rs1_vu & (sew - 1);\n                        __uint128_t val = Vs2_vu[i];\n\n                        val = int_rounding___uint128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vu[i] = val >> sh;\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntFormat::vssra_vx(['\n                        int sh = Rs1_vu & (sew - 1);\n                        __int128_t val = Vs2_vi[i];\n\n                        val = int_rounding___int128_t(val,\n                            xc->readMiscReg(MISCREG_VXRM), sh);\n                        Vd_vi[i] = val >> sh;\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnsrl_wx(['\n                        Vd_vu[i + offset] = (vu)(Vs2_vwu[i] >>\n                                            ((vwu)Rs1_vu & (sew * 2 - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnsra_wx(['\n                        Vd_vi[i + offset] = (vi)(Vs2_vwi[i] >>\n                                            ((vwu)Rs1_vu & (sew * 2 - 1)));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# VectorIntNarrowingFormat::vnclipu_wx(['\n                        vu max = std::numeric_limits_vu::max();\n                        uint64_t sign_mask =\n                            std::numeric_limits_uint64_t::max() << sew;\n                        __uint128_t res = Vs2_vwu[i];\n                        unsigned shift = Rs1_vu & ((sew * 2) - 1);\n\n                        res = int_rounding___uint128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res & sign_mask) {\n                            // TODO: vxsat\n                            res = max;\n                        }\n\n                        Vd_vu[i + offset] = (vu)res;\n                    ', 'OPIVX', 'SimdCvtOp'],{})


# VectorIntNarrowingFormat::vnclip_wx(['\n                        vi max = std::numeric_limits_vi::max();\n                        vi min = std::numeric_limits_vi::min();\n                        __int128_t res = Vs2_vwi[i];\n                        unsigned shift = Rs1_vi & ((sew * 2) - 1);\n\n                        res = int_rounding___int128_t(\n                            res, 0 , shift) >> shift;\n\n                        if (res < min) {\n                            res = min;\n                            // TODO: vxsat\n                        } else if (res > max) {\n                            res = max;\n                            // TODO: vxsat\n                        }\n\n                        Vd_vi[i + offset] = (vi)res;\n                    ', 'OPIVX', 'SimdCvtOp'],{})


# VectorIntMaskFormat::vmadc_vxm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], Rs1_vi,\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmadc_vx(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                carry_out(Vs2_vi[i], Rs1_vi));\n                        ', 'OPIVX', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmsbc_vxm(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Rs1_vi,\n                                    elem_mask(v0, ei)));\n                        ', 'OPIVX', 'SimdAddOp'],{})


# VectorIntMaskFormat::vmsbc_vx(['\n                            Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                                borrow_out(Vs2_vi[i], Rs1_vi));\n                        ', 'OPIVX', 'SimdAddOp'],{})


# Unknown::unknown(([], {}))

# VectorIntMaskFormat::vmseq_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] == Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsne_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] != Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsltu_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] < Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmslt_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] < Rs1_vi));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsleu_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] <= Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsle_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] <= Rs1_vi));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsgtu_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vu[i] > Rs1_vu));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntMaskFormat::vmsgt_vx(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            (Vs2_vi[i] > Rs1_vi));\n                    ', 'OPIVX', 'SimdCmpOp'],{})


# VectorIntWideningFormat::vwsll_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) <<\n                            (vwu(Rs1_vu) & ((vwu(sew) << 1) - 1));\n                    ', 'OPIVX', 'SimdShiftOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatFormat::vfadd_vf(['\n                        auto fd = fadd_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatFormat::vfsub_vf(['\n                        auto fd = fsub_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatFormat::vfmin_vf(['\n                        auto fd = fmin_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatFormat::vfmax_vf(['\n                        auto fd = fmax_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                            Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatFormat::vfsgnj_vf(['\n                        Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                             ftype_freg_et(freg(Fs1_bits)),\n                                             false, false).v;\n                    ', 'OPFVF', 'SimdFloatExtOp'],{})


# VectorFloatFormat::vfsgnjn_vf(['\n                        Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                             ftype_freg_et(freg(Fs1_bits)),\n                                             true, false).v;\n                    ', 'OPFVF', 'SimdFloatExtOp'],{})


# VectorFloatFormat::vfsgnjx_vf(['\n                        Vd_vu[i] = fsgnj_et(ftype_et(Vs2_vu[i]),\n                                             ftype_freg_et(freg(Fs1_bits)),\n                                             false, true).v;\n                    ', 'OPFVF', 'SimdFloatExtOp'],{})


# VectorFloatSlideUpFormat::vfslide1up_vf((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                    if (vdIdx == 0) {\n                        if (this->vm || elem_mask(v0, 0)) {\n                            auto fd = ftype_freg_et(freg(Fs1_bits));\n                            Vd_vu[0] = fd.v;\n                        }\n                    }\n                ', 'OPFVF', 'SimdMiscOp'], {}))


# VectorFloatSlideDownFormat::vfslide1down_vf((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                    if (lastUop) {\n                        if (this->vm || elem_mask(v0,\n                            vdWindowLeft + microVl - 1)) {\n                            auto fd = ftype_freg_et(freg(Fs1_bits));\n                            Vd_vu[microVl - 1] = fd.v;\n                        }\n                    }\n                ', 'OPFVF', 'SimdMiscOp'], {}))


# VectorNonSplitFormat::vfmv_s_f((['\n                            if (this->vl) {\n                                auto fd = ftype_freg_et(freg(Fs1_bits));\n                                Vd_vu[0] = fd.v;\n                            }\n                        ', 'OPFVV', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorFloatFormat::vfmerge_vfm(['\n                            Vd_vu[i] = elem_mask(v0, ei)\n                                    ? ftype_freg_et(freg(Fs1_bits)).v\n                                    : Vs2_vu[i];\n                        ', 'OPFVF', 'SimdMiscOp'],{})


# VectorFloatFormat::vfmv_v_f(['\n                            auto fd = ftype_freg_et(freg(Fs1_bits));\n                            Vd_vu[i] = fd.v;\n                        ', 'OPFVF', 'SimdMiscOp'],{})


# Unknown::unknown(([], {}))

# VectorFloatMaskFormat::vmfeq_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            feq_et(ftype_et(Vs2_vu[i]),\n                                    ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfle_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            fle_et(ftype_et(Vs2_vu[i]),\n                                    ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmflt_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            flt_et(ftype_et(Vs2_vu[i]),\n                                    ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfne_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            !feq_et(ftype_et(Vs2_vu[i]),\n                                     ftype_freg_et(freg(Fs1_bits))));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfgt_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            flt_et(ftype_freg_et(freg(Fs1_bits)),\n                                    ftype_et(Vs2_vu[i])));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatMaskFormat::vmfge_vf(['\n                        Vd_ub[(i + offset)/8] = ASSIGN_VD_BIT(i + offset,\n                            fle_et(ftype_freg_et(freg(Fs1_bits)),\n                                    ftype_et(Vs2_vu[i])));\n                    ', 'OPFVF', 'SimdFloatCmpOp'],{})


# VectorFloatFormat::vfdiv_vf(['\n                        auto fd = fdiv_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatDivOp'],{})


# VectorFloatFormat::vfrdiv_vf(['\n                        auto fd = fdiv_et(ftype_freg_et(freg(Fs1_bits)),\n                                           ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatDivOp'],{})


# VectorFloatFormat::vfmul_vf(['\n                        auto fd = fmul_et(ftype_et(Vs2_vu[i]),\n                                           ftype_freg_et(freg(Fs1_bits)));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultOp'],{})


# VectorFloatFormat::vfrsub_vf(['\n                        auto fd = fsub_et(ftype_freg_et(freg(Fs1_bits)),\n                                           ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatFormat::vfmadd_vf(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmadd_vf(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmsub_vf(['\n                        auto fd = fmadd_et(ftype_et(Vs3_vu[i]),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            fneg(ftype_et(Vs2_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmsub_vf(['\n                        auto fd = fmadd_et(fneg(ftype_et(Vs3_vu[i])),\n                                            ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmacc_vf(['\n                        auto fd = fmadd_et(ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]),\n                                            ftype_et(Vs3_vu[i]));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmacc_vf(['\n                        auto fd = fmadd_et(\n                            fneg(ftype_freg_et(freg(Fs1_bits))),\n                            ftype_et(Vs2_vu[i]),\n                            fneg(ftype_et(Vs3_vu[i]))\n                        );\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfmsac_vf(['\n                        auto fd = fmadd_et(ftype_freg_et(freg(Fs1_bits)),\n                                            ftype_et(Vs2_vu[i]),\n                                            fneg(ftype_et(Vs3_vu[i])));\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatFormat::vfnmsac_vf(['\n                        auto fd = fmadd_et(\n                            fneg(ftype_freg_et(freg(Fs1_bits))),\n                            ftype_et(Vs2_vu[i]),\n                            ftype_et(Vs3_vu[i])\n                        );\n                        Vd_vu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwadd_vf(['\n                        auto fd = fadd_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwsub_vf(['\n                        auto fd = fsub_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwadd_wf(['\n                        auto fd = fadd_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwsub_wf(['\n                        auto fd = fsub_ewt(\n                            ftype_ewt(Vs2_vwu[i]),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatAddOp'],{})


# VectorFloatWideningFormat::vfwmul_vf(['\n                        auto fd = fmul_ewt(\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fwiden(ftype_freg_et(freg(Fs1_bits))));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultOp'],{})


# VectorFloatWideningFormat::vfwmacc_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_freg_et(freg(Fs1_bits))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwnmacc_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_freg_et(freg(Fs1_bits)))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwmsac_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(ftype_freg_et(freg(Fs1_bits))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            fneg(ftype_ewt(Vs3_vwu[i])));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# VectorFloatWideningFormat::vfwnmsac_vf(['\n                        auto fd = fmadd_ewt(\n                            fwiden(fneg(ftype_freg_et(freg(Fs1_bits)))),\n                            fwiden(ftype_et(Vs2_vu[i + offset])),\n                            ftype_ewt(Vs3_vwu[i]));\n                        Vd_vwu[i] = fd.v;\n                    ', 'OPFVF', 'SimdFloatMultAccOp'],{})


# Unknown::unknown(([], {}))

# VectorIntFormat::vaaddu_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] + Rs1_vu;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntFormat::vaadd_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] + Rs1_vi;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntFormat::vclmul_vx(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Rs1_vu;\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 0; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 << j;\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vclmulh_vx(['\n                        uint64_t result = 0;\n                        uint64_t src1 = Rs1_vu;\n                        uint64_t src2 = Vs2_vu[i];\n                        for (int j = 1; j < 64; j++) {\n                            if ((src2 >> j) & 1) {\n                                result ^= src1 >> (64-j);\n                            }\n                        }\n                        Vd_vu[i] = result;\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorSlide1UpFormat::vslide1up_vx((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeft = microVlmax * (vs2Idx + 1) + offset;\n                    bool copyAll = vs3WindowLeft >= vdWindowLeft\n                        && vs3WindowLeft < vdWindowRight;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyAll) {\n                        int backLen = vdWindowRight - vs3WindowLeft;\n                        int frontLen = microVlmax - backLen;\n                        int vdOffset = 0;\n                        for (int i = 0; vdOffset < frontLen\n                            && vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs2_vu[i + backLen];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdOffset + vdWindowLeft)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        int vs2WindowLeft = microVlmax * vs2Idx + offset;\n                        bool copyBack = vs2Idx == 0 && vs2WindowLeft\n                            >= vdWindowLeft && vs2WindowLeft < vdWindowRight;\n                        if (copyBack) {\n                            int backLen = vdWindowRight - vs2WindowLeft;\n                            int vdOffset = microVlmax - backLen;\n                            for (int i = 0; i < backLen && vdOffset < microVl;\n                                vdOffset++, i++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdOffset + vdWindowLeft)) {\n                                    Vd_vu[vdOffset] = Vs2_vu[i];\n                                }\n                            }\n                        }\n                    }\n                    if (vdIdx == 0) {\n                        if (this->vm || elem_mask(v0, 0)) {\n                            Vd_vu[0] = Rs1_vu;\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorSlide1DownFormat::vslide1down_vx((['\n                    int offset = 1;\n                    int microVlmax = vtype_VLMAX(mach_inst.vtype8, vlen, true);\n                    int offsetWindow = offset % microVlmax;\n                    int vdWindowLeft = microVlmax * vdIdx;\n                    int vdWindowRight = microVlmax * (vdIdx + 1);\n                    int vs3WindowLeftSlide = microVlmax * vs3Idx - offset;\n                    int vs3WindowRightSlide = microVlmax * (vs3Idx + 1)\n                        - offset;\n                    bool copyFrontFromVs2 = vs3WindowLeftSlide > vdWindowLeft\n                        && vs3WindowLeftSlide <= vdWindowRight;\n                    bool copyFrontFromVs3 = lastUopForVd && vs3WindowRightSlide\n                        > vdWindowLeft && vs3WindowRightSlide <= vdWindowRight;\n                    bool needZeroTail = lastUopForVd && vs3WindowRightSlide\n                        <= vdWindowLeft;\n                    int vdOffset = 0;\n\n                    COPY_OLD_VD(oldDstIdx);\n\n                    if (copyFrontFromVs2) {\n                        int frontLen = vs3WindowLeftSlide - vdWindowLeft;\n                        for (; vdOffset < frontLen && vdOffset < microVl;\n                            vdOffset++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] =\n                                    Vs2_vu[vdOffset + offsetWindow];\n                            }\n                        }\n                        for (int i = 0; vdOffset < microVl; vdOffset++, i++) {\n                            if (this->vm || elem_mask(v0,\n                                vdWindowLeft + vdOffset)) {\n                                Vd_vu[vdOffset] = Vs3_vu[i];\n                            }\n                        }\n                    } else {\n                        if (copyFrontFromVs3) {\n                            int frontLen = vs3WindowRightSlide - vdWindowLeft;\n                            for (; vdOffset < frontLen && vdOffset < microVl;\n                                vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] =\n                                        Vs3_vu[vdOffset + offsetWindow];\n                                }\n                            }\n                        }\n                        if (copyFrontFromVs3 || needZeroTail) {\n                            for (; vdOffset < microVl; vdOffset++) {\n                                if (this->vm || elem_mask(v0,\n                                    vdWindowLeft + vdOffset)) {\n                                    Vd_vu[vdOffset] = 0;\n                                }\n                            }\n                        }\n                    }\n                    if (lastUop) {\n                        if (this->vm || elem_mask(v0,\n                            vdWindowLeft + microVl - 1)) {\n                            Vd_vu[microVl - 1] = Rs1_vu;\n                        }\n                    }\n                ', 'OPIVX', 'SimdMiscOp'], {}))


# VectorNonSplitFormat::vmv_s_x((['\n                            if (this->vl) {\n                                Vd_vu[0] = Rs1_vu;\n                            }\n                        ', 'OPMVX', 'SimdMiscOp'], {}))


# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# VectorIntFormat::vasubu_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vu[i] - Rs1_vu;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vu[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntFormat::vasub_vx(['\n                        __uint128_t res = (__uint128_t)Vs2_vi[i] - Rs1_vi;\n                        res = int_rounding___uint128_t(res, 0 , 1);\n                        Vd_vi[i] = res >> 1;\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntFormat::vdivu_vx(['\n                        Vd_vu[i] = divu_vu(Vs2_vu[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdDivOp'],{})


# VectorIntFormat::vdiv_vx(['\n                        Vd_vi[i] = div_vi(Vs2_vi[i], Rs1_vi);\n                    ', 'OPMVX', 'SimdDivOp'],{})


# VectorIntFormat::vremu_vx(['\n                        Vd_vu[i] = remu_vu(Vs2_vu[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdDivOp'],{})


# VectorIntFormat::vrem_vx(['\n                        Vd_vi[i] = rem_vi(Vs2_vi[i], Rs1_vi);\n                    ', 'OPMVX', 'SimdDivOp'],{})


# VectorIntFormat::vmulhu_vx(['\n                        Vd_vu[i] = mulhu_vu(Vs2_vu[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vmul_vx(['\n                        Vd_vi[i] = Vs2_vi[i] * Rs1_vi;\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vmulhsu_vx(['\n                        Vd_vi[i] = mulhsu_vi(Vs2_vi[i], Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vmulh_vx(['\n                        Vd_vi[i] = mulh_vi(Vs2_vi[i], Rs1_vi);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntFormat::vmadd_vx(['\n                        Vd_vi[i] = Vs3_vi[i] * Rs1_vi + Vs2_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntFormat::vnmsub_vx(['\n                        Vd_vi[i] = -(Vs3_vi[i] * Rs1_vi) + Vs2_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntFormat::vmacc_vx(['\n                        Vd_vi[i] = Vs2_vi[i] * Rs1_vi + Vs3_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntFormat::vnmsac_vx(['\n                        Vd_vi[i] = -(Vs2_vi[i] * Rs1_vi) + Vs3_vi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwaddu_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) + vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwadd_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) + vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsubu_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) - vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsub_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) - vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwaddu_wx(['\n                        Vd_vwu[i] = Vs2_vwu[i] + vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwadd_wx(['\n                        Vd_vwi[i] = Vs2_vwi[i] + vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsubu_wx(['\n                        Vd_vwu[i] = Vs2_vwu[i] - vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwsub_wx(['\n                        Vd_vwi[i] = Vs2_vwi[i] - vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdAddOp'],{})


# VectorIntWideningFormat::vwmulu_vx(['\n                        Vd_vwu[i] = vwu(Vs2_vu[i + offset]) * vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmulsu_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) * vwu(Rs1_vu);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmul_vx(['\n                        Vd_vwi[i] = vwi(Vs2_vi[i + offset]) * vwi(Rs1_vi);\n                    ', 'OPMVX', 'SimdMultOp'],{})


# VectorIntWideningFormat::vwmaccu_vx(['\n                        Vd_vwu[i] = vwu(Rs1_vu) * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwu[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmacc_vx(['\n                        Vd_vwi[i] = vwi(Rs1_vi) * vwi(Vs2_vi[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmaccus_vx(['\n                        Vd_vwi[i] = vwu(Rs1_vu) * vwi(Vs2_vi[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# VectorIntWideningFormat::vwmaccsu_vx(['\n                        Vd_vwi[i] = vwi(Rs1_vi) * vwu(Vs2_vu[i + offset])\n                                + Vs3_vwi[i];\n                    ', 'OPMVX', 'SimdMultAccOp'],{})


# Unknown::unknown(([], {}))

# VConfOp::vsetvli(['\n                        uint64_t rd_bits = RD;\n                        uint64_t rs1_bits = RS1;\n                        uint64_t requested_vl = Rs1_ud;\n                        uint64_t requested_vtype = zimm11;\n                        uint32_t vlmax = getVlmax(Vtype, vlen);\n                        uint32_t current_vl = VL;\n                    ', '\n                        Rd_ud = new_vl;\n                        VL = new_vl;\n                        Vtype = new_vtype;\n                        IsVset = true;\n                    ', 'VSetVlDeclare', 'VSetVliBranchTarget', 'SimdConfigOp', 'IsUncondControl', 'IsIndirectControl'],{})

    VTYPE
    Vsetvli::getNewVtype(
        VTYPE oldVtype, VTYPE reqVtype)  const
# CPP:     {
        VTYPE newVtype = oldVtype
        if (oldVtype != reqVtype) {
            newVtype = reqVtype
            float vflmul = getVflmul(newVtype.vlmul)
            uint32_t sew = getSew(newVtype.vsew)
            uint32_t newVill =
                !(vflmul >= 0.125 && vflmul <= 8) ||
# CPP:                     (float)sew > std::min(vflmul, 1.0f) * (float)elen ||
                    bits(reqVtype, 62, 8) != 0
            if (newVill) {
                newVtype = 0
                newVtype.vill = 1
# CPP:             }
# CPP:         }
        return newVtype
# CPP:     }

    uint32_t
    Vsetvli::getNewVL(uint32_t currentVl, uint32_t reqVl,
        uint32_t vlmax, uint64_t rdBits, uint64_t rs1Bits) const
# CPP:     {
        uint32_t newVl = 0
        if (vlmax == 0) {
            newVl = 0
        } else if (rdBits == 0 && rs1Bits == 0) {
            newVl = currentVl > vlmax ? vlmax : currentVl
        } else if (rdBits != 0 && rs1Bits == 0) {
            newVl = vlmax
        } else if (rs1Bits != 0) {
            newVl = reqVl > vlmax ? vlmax : reqVl
# CPP:         }
        return newVl
# CPP:     }

    Fault
    Vsetvli::execute(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        auto tc = xc->tcBase()
        bool set_dirty = false
        bool check_vill = false
        Fault update_fault = updateVPUStatus(
            xc, mach_inst, set_dirty, check_vill)
        if (update_fault != NoFault) { return update_fault; }

        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        Rs1 = xc.get_reg_operand(self, 0)
        Vtype = __parser_auto_pc_state.vtype()
        VL = __parser_auto_pc_state.vl()
                        uint64_t rd_bits = RD
                        uint64_t rs1_bits = RS1
                        uint64_t requested_vl = Rs1
                        uint64_t requested_vtype = zimm11
                        uint32_t vlmax = getVlmax(Vtype, vlen)
                        uint32_t current_vl = VL

        tc->setMiscReg(MISCREG_VSTART, 0)
        VTYPE new_vtype = getNewVtype(Vtype, requested_vtype)
        vlmax = new_vtype.vill ? 0 : getVlmax(new_vtype, vlen)
        uint32_t new_vl = getNewVL(
            current_vl, requested_vl, vlmax, rd_bits, rs1_bits)
                        Rd = new_vl
                        VL = new_vl
                        Vtype = new_vtype
                        IsVset = true

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        __parser_auto_pc_state.vtype(Vtype)
        __parser_auto_pc_state.vl(VL)
        __parser_auto_pc_state.new_vconf(IsVset)xc.set_pc_state(__parser_auto_pc_state)

        return NoFault
# CPP:     }

# VConfOp::vsetvl(['\n                            uint64_t rd_bits = RD;\n                            uint64_t rs1_bits = RS1;\n                            uint64_t requested_vl = Rs1_ud;\n                            uint64_t requested_vtype = Rs2_ud;\n                            uint32_t vlmax = getVlmax(Vtype, vlen);\n                            uint32_t current_vl = VL;\n                        ', '\n                            Rd_ud = new_vl;\n                            VL = new_vl;\n                            Vtype = new_vtype;\n                            IsVset = true;\n                        ', 'VSetVlDeclare', 'VSetVlBranchTarget', 'SimdConfigOp', 'IsUncondControl', 'IsIndirectControl'],{})

    VTYPE
    Vsetvl::getNewVtype(
        VTYPE oldVtype, VTYPE reqVtype)  const
# CPP:     {
        VTYPE newVtype = oldVtype
        if (oldVtype != reqVtype) {
            newVtype = reqVtype
            float vflmul = getVflmul(newVtype.vlmul)
            uint32_t sew = getSew(newVtype.vsew)
            uint32_t newVill =
                !(vflmul >= 0.125 && vflmul <= 8) ||
# CPP:                     (float)sew > std::min(vflmul, 1.0f) * (float)elen ||
                    bits(reqVtype, 62, 8) != 0
            if (newVill) {
                newVtype = 0
                newVtype.vill = 1
# CPP:             }
# CPP:         }
        return newVtype
# CPP:     }

    uint32_t
    Vsetvl::getNewVL(uint32_t currentVl, uint32_t reqVl,
        uint32_t vlmax, uint64_t rdBits, uint64_t rs1Bits) const
# CPP:     {
        uint32_t newVl = 0
        if (vlmax == 0) {
            newVl = 0
        } else if (rdBits == 0 && rs1Bits == 0) {
            newVl = currentVl > vlmax ? vlmax : currentVl
        } else if (rdBits != 0 && rs1Bits == 0) {
            newVl = vlmax
        } else if (rs1Bits != 0) {
            newVl = reqVl > vlmax ? vlmax : reqVl
# CPP:         }
        return newVl
# CPP:     }

    Fault
    Vsetvl::execute(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        auto tc = xc->tcBase()
        bool set_dirty = false
        bool check_vill = false
        Fault update_fault = updateVPUStatus(
            xc, mach_inst, set_dirty, check_vill)
        if (update_fault != NoFault) { return update_fault; }

        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        Vtype = __parser_auto_pc_state.vtype()
        VL = __parser_auto_pc_state.vl()
                            uint64_t rd_bits = RD
                            uint64_t rs1_bits = RS1
                            uint64_t requested_vl = Rs1
                            uint64_t requested_vtype = Rs2
                            uint32_t vlmax = getVlmax(Vtype, vlen)
                            uint32_t current_vl = VL

        tc->setMiscReg(MISCREG_VSTART, 0)
        VTYPE new_vtype = getNewVtype(Vtype, requested_vtype)
        vlmax = new_vtype.vill ? 0 : getVlmax(new_vtype, vlen)
        uint32_t new_vl = getNewVL(
            current_vl, requested_vl, vlmax, rd_bits, rs1_bits)
                            Rd = new_vl
                            VL = new_vl
                            Vtype = new_vtype
                            IsVset = true

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        __parser_auto_pc_state.vtype(Vtype)
        __parser_auto_pc_state.vl(VL)
        __parser_auto_pc_state.new_vconf(IsVset)xc.set_pc_state(__parser_auto_pc_state)

        return NoFault
# CPP:     }

# VConfOp::vsetivli(['\n                            uint64_t rd_bits = RD;\n                            uint64_t rs1_bits = -1;\n                            uint64_t requested_vl = uimm;\n                            uint64_t requested_vtype = zimm10;\n                            uint32_t vlmax = getVlmax(Vtype, vlen);\n                            uint32_t current_vl = VL;\n                        ', '\n                            Rd_ud = new_vl;\n                            VL = new_vl;\n                            Vtype = new_vtype;\n                            IsVset = true;\n                        ', 'VSetiVliDeclare', 'VSetiVliBranchTarget', 'SimdConfigOp', 'IsUncondControl', 'IsDirectControl'],{})

    VTYPE
    Vsetivli::getNewVtype(
        VTYPE oldVtype, VTYPE reqVtype)  const
# CPP:     {
        VTYPE newVtype = oldVtype
        if (oldVtype != reqVtype) {
            newVtype = reqVtype
            float vflmul = getVflmul(newVtype.vlmul)
            uint32_t sew = getSew(newVtype.vsew)
            uint32_t newVill =
                !(vflmul >= 0.125 && vflmul <= 8) ||
# CPP:                     (float)sew > std::min(vflmul, 1.0f) * (float)elen ||
                    bits(reqVtype, 62, 8) != 0
            if (newVill) {
                newVtype = 0
                newVtype.vill = 1
# CPP:             }
# CPP:         }
        return newVtype
# CPP:     }

    uint32_t
    Vsetivli::getNewVL(uint32_t currentVl, uint32_t reqVl,
        uint32_t vlmax, uint64_t rdBits, uint64_t rs1Bits) const
# CPP:     {
        uint32_t newVl = 0
        if (vlmax == 0) {
            newVl = 0
        } else if (rdBits == 0 && rs1Bits == 0) {
            newVl = currentVl > vlmax ? vlmax : currentVl
        } else if (rdBits != 0 && rs1Bits == 0) {
            newVl = vlmax
        } else if (rs1Bits != 0) {
            newVl = reqVl > vlmax ? vlmax : reqVl
# CPP:         }
        return newVl
# CPP:     }

    Fault
    Vsetivli::execute(ExecContext *xc,
        trace::InstRecord *traceData) const
# CPP:     {
        auto tc = xc->tcBase()
        bool set_dirty = false
        bool check_vill = false
        Fault update_fault = updateVPUStatus(
            xc, mach_inst, set_dirty, check_vill)
        if (update_fault != NoFault) { return update_fault; }

        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        Vtype = __parser_auto_pc_state.vtype()
        VL = __parser_auto_pc_state.vl()
                            uint64_t rd_bits = RD
                            uint64_t rs1_bits = -1
                            uint64_t requested_vl = uimm
                            uint64_t requested_vtype = zimm10
                            uint32_t vlmax = getVlmax(Vtype, vlen)
                            uint32_t current_vl = VL

        tc->setMiscReg(MISCREG_VSTART, 0)
        VTYPE new_vtype = getNewVtype(Vtype, requested_vtype)
        vlmax = new_vtype.vill ? 0 : getVlmax(new_vtype, vlen)
        uint32_t new_vl = getNewVL(
            current_vl, requested_vl, vlmax, rd_bits, rs1_bits)
                            Rd = new_vl
                            VL = new_vl
                            Vtype = new_vtype
                            IsVset = true

        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        __parser_auto_pc_state.vtype(Vtype)
        __parser_auto_pc_state.vl(VL)
        __parser_auto_pc_state.new_vconf(IsVset)xc.set_pc_state(__parser_auto_pc_state)

        return NoFault
# CPP:     }

# CPP:     std::unique_ptr_PCStateBase
    Vsetivli::branchTarget(const PCStateBase &branch_pc) const
# CPP:     {
        auto &rpc = branch_pc.as<RiscvISA::PCState>()
        uint64_t rd_bits = mach_inst.rd
        uint64_t rs1_bits = -1
        uint64_t requested_vl = uimm
        uint64_t requested_vtype = zimm10
        VTYPE new_vtype = getNewVtype(rpc.vtype(), requested_vtype)
        uint32_t vlmax = new_vtype.vill ? 0 : getVlmax(new_vtype, vlen)
        uint32_t new_vl = getNewVL(
            rpc.vl(), requested_vl, vlmax, rd_bits, rs1_bits)
# CPP:         std::unique_ptr_PCState npc(dynamic_cast<PCState*>(rpc.clone()))
        npc->set(rvSext(npc->pc() + 4))
        npc->new_vconf(true)
        npc->vtype(new_vtype)
        npc->vl(new_vl)
        return npc
# CPP:     }

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# BOp::beq(['\n                    if (rvSext(Rs1) == rvSext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        PC = __parser_auto_pc_state.pc()
        NPC = __parser_auto_pc_state.npc()

                    if (rvSext(Rs1) == rvSext(Rs2)) {
                        NPC = rvSext(PC + imm)
# CPP:                     } else {
                        NPC = rvSext(NPC)
# CPP:                     }


        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, branch_pc):
        return branch_pc + self.imm

    def generate_disassembly(self, pc, symtab=None):
        indices = [srcRegIdx(0),srcRegIdx(1)]
        parts = ["beq"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# BOp::bne(['\n                    if (rvSext(Rs1) != rvSext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        PC = __parser_auto_pc_state.pc()
        NPC = __parser_auto_pc_state.npc()

                    if (rvSext(Rs1) != rvSext(Rs2)) {
                        NPC = rvSext(PC + imm)
# CPP:                     } else {
                        NPC = rvSext(NPC)
# CPP:                     }


        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, branch_pc):
        return branch_pc + self.imm

    def generate_disassembly(self, pc, symtab=None):
        indices = [srcRegIdx(0),srcRegIdx(1)]
        parts = ["bne"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# BOp::blt(['\n                    if (rvSext(Rs1_sd) < rvSext(Rs2_sd)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        PC = __parser_auto_pc_state.pc()
        NPC = __parser_auto_pc_state.npc()

                    if (rvSext(Rs1) < rvSext(Rs2)) {
                        NPC = rvSext(PC + imm)
# CPP:                     } else {
                        NPC = rvSext(NPC)
# CPP:                     }


        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, branch_pc):
        return branch_pc + self.imm

    def generate_disassembly(self, pc, symtab=None):
        indices = [srcRegIdx(0),srcRegIdx(1)]
        parts = ["blt"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# BOp::bge(['\n                    if (rvSext(Rs1_sd) >= rvSext(Rs2_sd)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        PC = __parser_auto_pc_state.pc()
        NPC = __parser_auto_pc_state.npc()

                    if (rvSext(Rs1) >= rvSext(Rs2)) {
                        NPC = rvSext(PC + imm)
# CPP:                     } else {
                        NPC = rvSext(NPC)
# CPP:                     }


        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, branch_pc):
        return branch_pc + self.imm

    def generate_disassembly(self, pc, symtab=None):
        indices = [srcRegIdx(0),srcRegIdx(1)]
        parts = ["bge"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# BOp::bltu(['\n                    if (rvZext(Rs1) < rvZext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        PC = __parser_auto_pc_state.pc()
        NPC = __parser_auto_pc_state.npc()

                    if (rvZext(Rs1) < rvZext(Rs2)) {
                        NPC = rvSext(PC + imm)
# CPP:                     } else {
                        NPC = rvSext(NPC)
# CPP:                     }


        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, branch_pc):
        return branch_pc + self.imm

    def generate_disassembly(self, pc, symtab=None):
        indices = [srcRegIdx(0),srcRegIdx(1)]
        parts = ["bltu"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# BOp::bgeu(['\n                    if (rvZext(Rs1) >= rvZext(Rs2)) {\n                        NPC = rvSext(PC + imm);\n                    } else {\n                        NPC = rvSext(NPC);\n                    }\n                ', 'IsDirectControl', 'IsCondControl'],{})
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        PC = __parser_auto_pc_state.pc()
        NPC = __parser_auto_pc_state.npc()

                    if (rvZext(Rs1) >= rvZext(Rs2)) {
                        NPC = rvSext(PC + imm)
# CPP:                     } else {
                        NPC = rvSext(NPC)
# CPP:                     }


        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, branch_pc):
        return branch_pc + self.imm

    def generate_disassembly(self, pc, symtab=None):
        indices = [srcRegIdx(0),srcRegIdx(1)]
        parts = ["bgeu"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

# Unknown::unknown(([], {}))

# Jump::jalr((['\n                Rd = rvSext(NPC);\n                NPC = rvSext((imm + Rs1) & (~0x1));\n            ', 'IsIndirectControl', 'IsUncondControl'], {}))
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        Rs1 = xc.get_reg_operand(self, 0)
        NPC = __parser_auto_pc_state.npc()

                Rd = rvSext(NPC)
                NPC = rvSext((imm + Rs1) & (~0x1))
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, tc):
        return (tc.get_reg(self.src_reg_idx(0)) + self.imm) & ~0x1

    def generate_disassembly(self, pc, symtab=None):
        return "jalr " + str(self.dest_reg_idx(0)) + ", " + str(self.imm) + "(" + str(self.src_reg_idx(0)) + ")"

# Unknown::unknown(([], {}))

# JOp::jal((['\n            Rd = rvSext(NPC);\n            NPC = rvSext(PC + imm);\n        ', 'IsDirectControl', 'IsUncondControl'], {}))
    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        PC = __parser_auto_pc_state.pc()
        NPC = __parser_auto_pc_state.npc()

            Rd = rvSext(NPC)
            NPC = rvSext(PC + imm)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def branch_target(self, branch_pc):
        return branch_pc + self.imm

    def generate_disassembly(self, pc, symtab=None):
        indices = [destRegIdx(0)]
        parts = ["jal"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)

    def execute(self, xc, trace_data=None):



                            MISA misa = xc->readMiscReg(MISCREG_ISA)
                            bool virtualized = misa.rvh ?
                                virtualizationEnabled(xc) : false
                                (PrivilegeMode)xc->readMiscReg(MISCREG_PRV),
                                                                virtualized)
        return None

# SystemOp::ebreak(['\n                            return executeEBreakOrSemihosting(xc);\n                        ', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
    def execute(self, xc, trace_data=None):



                            return executeEBreakOrSemihosting(xc)
        return None

# Unknown::unknown(([], {}))

    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        NPC = __parser_auto_pc_state.npc()

                            // This sret implementation conforms to
                            // RISCV Privileged Spec 20211203
                             MISA misa = xc->readMiscReg(MISCREG_ISA)
                            if (!misa.rvs) {

                                            "sret can't execute without RVS",
                                            mach_inst)
# CPP:                             }

                            HSTATUS hstatus = misa.rvh ?
                                xc->readMiscReg(MISCREG_HSTATUS) : 0
                                virtualizationEnabled(xc) ?
                                MISCREG_VSSTATUS : MISCREG_STATUS
                            STATUS status = xc->readMiscReg(status_idx)
                            auto pm = (PrivilegeMode)xc->readMiscReg(
                                                        MISCREG_PRV)
                            if (misa.rvh && virtualizationEnabled(xc)) {
                                if (pm == PRV_U || hstatus.vtsr) {

                                            "sret in PRV_U or VTSR enabled",
                                            mach_inst)
# CPP:                                 }
                                NPC = NPC
# CPP:                             } else {
                                if (pm == PRV_U ||
# CPP:                                 (pm == PRV_S && status.tsr == 1)) {

                                            "sret in PRV_U or TSR enabled",
                                            mach_inst)
# CPP:                                 }
                                NPC = NPC
# CPP:                             }

                            NPC = virtualizationEnabled(xc) ?
                                rvSext(xc->readMiscReg(MISCREG_VSEPC)) :
                                rvSext(xc->readMiscReg(MISCREG_SEPC))
                            xc->setMiscReg(MISCREG_PRV, status.spp)
                            status.sie = status.spie
                            status.spie = 1
                            status.spp = PRV_U
                            if (!virtualizationEnabled(xc)) {
                                if (misa.rvh) {
                                    if (hstatus.spv) {
                                        setV(xc)
# CPP:                                     }
                                    hstatus.spv = 0
                                    xc->setMiscReg(MISCREG_HSTATUS, hstatus)
# CPP:                                 }
                                status.mprv = 0; // 20211203
# CPP:                             }

                            xc->setMiscReg(status_idx, status)
        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def execute(self, xc, trace_data=None):



                            MISA misa = xc->readMiscReg(MISCREG_ISA)
                            STATUS status = xc->readMiscReg(MISCREG_STATUS)
                            HSTATUS hstatus = xc->readMiscReg(MISCREG_HSTATUS)
                            auto pm = (PrivilegeMode)xc->readMiscReg(
                                MISCREG_PRV)
                            if (misa.rvh && virtualizationEnabled(xc) &&
# CPP:                                  pm == PRV_U) {

                                            "wfi in VU mode",
                                            mach_inst)
                            } else if (pm != PRV_M && status.tw == 1) {

                                        "wfi not in M mode with TW enabled",
                                        mach_inst)
                            } else if (misa.rvh && virtualizationEnabled(xc) &&
# CPP:                                         pm == PRV_S && hstatus.vtw == 1) {

                                        "wfi in VS mode with VTW enabled",
                                        mach_inst)
                            } else if (misa.rvs && pm < PRV_S) {

                                            "wfi in user mode",
                                            mach_inst)
# CPP:                             }

                            auto tc = xc->tcBase()
                            auto cpu = tc->getCpuPtr()
                            auto ic = dynamic_cast<RiscvISA::Interrupts*>(
                                cpu->getInterruptController(tc->threadId()))
                            auto isa = dynamic_cast<RiscvISA::ISA*>(
                                tc->getIsaPtr())
                            panic_if(!ic, "Invalid Interrupt Controller.")
                            if (isa->resumeOnPending()) {
                                // Go to sleep only if there are no pending
                                // interrupts at all, and no non-maskable
                                // interrupts.
                                if (ic->readIP() == 0
# CPP:                                 && xc->readMiscReg(MISCREG_NMIP) == 0) {
                                    tc->quiesce()
# CPP:                                 }
# CPP:                             } else {
                                // Go to sleep only if there are no enabled
                                // pending interrupts at all, and no
                                // non-maskable interrupts
                                if (!(ic->readIP() & ic->readIE())
# CPP:                                  && xc->readMiscReg(MISCREG_NMIP) == 0) {
                                    tc->quiesce()
# CPP:                                  }
# CPP:                             }


        return None

# Unknown::unknown(([], {}))

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        MISA misa = xc->readMiscReg(MISCREG_ISA)
                        if (!misa.rvs) {

                                "sfence_vma can't execute without RVS",
                                mach_inst)
# CPP:                         }

                        STATUS status = xc->readMiscReg(MISCREG_STATUS)
                        HSTATUS hstatus = xc->readMiscReg(MISCREG_HSTATUS)
                        auto pm = (PrivilegeMode)xc->readMiscReg(MISCREG_PRV)
                        if (misa.rvh && virtualizationEnabled(xc) &&
# CPP:                             (pm == PRV_U || hstatus.vtvm == 1)) {

                                    "sfence in VU mode or VTVM enabled",
                                    mach_inst)
# CPP:                         }
                        else if (pm == PRV_U ||
# CPP:                         (pm == PRV_S && status.tvm == 1)) {

                                        "sfence in user mode or TVM enabled",
                                        mach_inst)
# CPP:                         }

                        xc->tcBase()->getMMUPtr()->demapPage(Rs1, Rs2)
        return None

# SystemOp::sinval_vvma(['\n                        warn("sinval_vvma not implemented");\n                    ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
    def execute(self, xc, trace_data=None):



                        warn("sinval_vvma not implemented")
        return None

# SystemOp::sfence_w_inval(['\n                            warn("sfence_w_inval not implemented");\n                        ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
    def execute(self, xc, trace_data=None):



                            warn("sfence_w_inval not implemented")
        return None

# SystemOp::sfence_inval_ir(['\n                            warn("sfence_inval_ir not implemented");\n                        ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
    def execute(self, xc, trace_data=None):



                            warn("sfence_inval_ir not implemented")
        return None

# Unknown::unknown(([], {}))

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                        auto pm = (PrivilegeMode)xc->readMiscReg(MISCREG_PRV)
                        MISA misa = xc->readMiscReg(MISCREG_ISA)
                        if (!misa.rvh) {

                                            "hfence needs RVH",
                                            mach_inst)
# CPP:                         }
                        if (virtualizationEnabled(xc)) {

                                            "hfence with V=1",
                                            mach_inst)
# CPP:                         }
                        if (pm < PRV_S) {

                                        "hfence needs at least S priv",
                                        mach_inst)
# CPP:                         }
                        xc->tcBase()->getMMUPtr()->demapPage(Rs1, Rs2)
                        return NoFault
        return None

# SystemOp::hinval_vvma(['\n                        warn("hinval_vvma not implemented");\n                    ', 'IsNonSpeculative', 'IsSerializeAfter', 'No_OpClass'],{})
    def execute(self, xc, trace_data=None):



                        warn("hinval_vvma not implemented")
        return None

    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        NPC = __parser_auto_pc_state.npc()

                        if (xc->readMiscReg(MISCREG_PRV) != PRV_M) {
                            if (virtualizationEnabled(xc)) { // H-extension

                                    "mret at lower prv (V=1)", mach_inst)
# CPP:                             }
# CPP:                             else {

                                    "mret at lower privilege", mach_inst)
# CPP:                             }
                            NPC = NPC
# CPP:                         } else {
                            STATUS status = xc->readMiscReg(MISCREG_STATUS)
                            if (status.mpp != PRV_M) {
                                if (status.mpv == 1) { // H-extension
                                    setV(xc)
# CPP:                                 }
                                status.mprv = 0
# CPP:                             }
                            MISA misa = xc->readMiscReg(MISCREG_ISA)
                            xc->setMiscReg(MISCREG_PRV, status.mpp)
                            xc->setMiscReg(MISCREG_NMIE, 1)
                            status.mie = status.mpie
                            status.mpie = 1
                            status.mpp = misa.rvu ? PRV_U : PRV_M
                            status.mpv = 0; // H-extension

                            xc->setMiscReg(MISCREG_STATUS, status)
                            // TODO: is rvSext mandated by the spec?
                            NPC = rvSext(xc->readMiscReg(MISCREG_MEPC))
# CPP:                         }


        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def execute(self, xc, trace_data=None):
        __parser_auto_pc_state = None

        __parser_auto_pc_state = xc.pc_state()

        NPC = __parser_auto_pc_state.npc()

                        auto isa = dynamic_cast<RiscvISA::ISA*>(
                            xc->tcBase()->getIsaPtr())
                        if (!isa->enableSmrnmi()) {

                                        "mnret requires smrnmi enabled.",
                                        mach_inst)
# CPP:                         }
                        if (xc->readMiscReg(MISCREG_PRV) != PRV_M) {

                                        "mnret at lower privilege", mach_inst)
                            NPC = NPC
# CPP:                         } else {
                            NSTATUS nstatus = xc->readMiscReg(
                                MISCREG_MNSTATUS)
                            STATUS status = xc->readMiscReg(MISCREG_STATUS)
                            xc->setMiscReg(MISCREG_PRV, nstatus.mnpp)
                            if (nstatus.mnpp != PRV_M) {
                                status.mprv = 0
# CPP:                             }
                            nstatus.nmie = 1
                            nstatus.mnpp = PRV_U
                            xc->setMiscReg(MISCREG_MNSTATUS, nstatus)
                            xc->setMiscReg(MISCREG_STATUS, status)
                            NPC = rvSext(xc->readMiscReg(MISCREG_MNEPC))
# CPP:                         }


        __parser_auto_pc_state.npc(NPC)xc.set_pc_state(__parser_auto_pc_state)

        return None

    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)

                            auto pm = (PrivilegeMode)xc->readMiscReg(
                                                        MISCREG_PRV)
                            STATUS status = xc->readMiscReg(MISCREG_STATUS)
                            MISA misa = xc->readMiscReg(MISCREG_ISA)
                            if (!misa.rvh) {

                                                "hfence needs RVH",
                                                mach_inst)
# CPP:                             }
                            if (virtualizationEnabled(xc)) {

                                                "hfence with V=1",
                                                mach_inst)
# CPP:                             }

                            if (pm < PRV_S ||
# CPP:                                 (pm == PRV_S && status.tvm == 1)) {

                                            "hfence in U or TVM on",
                                            mach_inst)
# CPP:                             }
                            xc->tcBase()->getMMUPtr()->demapPage(Rs1, Rs2)
                            return NoFault
        return None

# Unknown::unknown(([], {}))

# SystemOp::hinval_gvma(['\n                            warn("hinval_gvma unimplemented");\n                        ', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
    def execute(self, xc, trace_data=None):



                            warn("hinval_gvma unimplemented")
        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# CSROp::csrrw(['\n                    Rd = rvSext(data);\n                    data = rvZext(Rs1);\n                ', 'RD != 0', 'true', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                    Rd = rvSext(data)
                    data = rvZext(Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# CSROp::csrrs(['\n                    Rd = rvSext(data);\n                    data = rvZext(data | Rs1);\n                ', 'true', 'RS1 != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                    Rd = rvSext(data)
                    data = rvZext(data | Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# CSROp::csrrc(['\n                    Rd = rvSext(data);\n                    data = rvZext(data & ~Rs1);\n                ', 'true', 'RS1 != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)

                    Rd = rvSext(data)
                    data = rvZext(data & ~Rs1)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# CSROp::csrrwi(['\n                    Rd = rvSext(data);\n                    data = rvZext(uimm);\n                ', 'RD != 0', 'true', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
    def execute(self, xc, trace_data=None):



                    Rd = rvSext(data)
                    data = rvZext(uimm)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# CSROp::csrrsi(['\n                    Rd = rvSext(data);\n                    data = rvZext(data | uimm);\n                ', 'true', 'uimm != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
    def execute(self, xc, trace_data=None):



                    Rd = rvSext(data)
                    data = rvZext(data | uimm)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# CSROp::csrrci(['\n                    Rd = rvSext(data);\n                    data = rvZext(data & ~uimm);\n                ', 'true', 'uimm != 0', 'IsSerializeAfter', 'IsNonSpeculative', 'No_OpClass'],{})
    def execute(self, xc, trace_data=None):



                    Rd = rvSext(data)
                    data = rvZext(data & ~uimm)
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# HyperLoad::hlv_b((['\n                        Rd_sd = Mem_sb;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# HyperLoad::hlv_bu((['\n                        Rd = Mem_ub;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# HyperStore::hsv_b((['\n                    Mem_ub = Rs2_ub;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvZext(Rs1 + offset)
                    Mem = Rs2
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvZext(Rs1 + offset)
                    Mem = Rs2
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# HyperLoad::hlv_h((['\n                        Rd_sd = Mem_sh;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# HyperLoad::hlv_hu((['\n                        Rd = Mem_uh;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# HyperLoad::hlvx_hu((['\n                        Rd = Mem_uh;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT', 'ARCH_BITS & XlateFlags::HLVX']}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# HyperStore::hsv_h((['\n                        Mem_uh = Rs2_uh\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvZext(Rs1 + offset)
                        Mem = Rs2

        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvZext(Rs1 + offset)
                        Mem = Rs2

        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# HyperLoad::hlv_w((['\n                        Rd_sd = Mem_sw;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# HyperLoad::hlv_wu((['\n                        Rd = Mem_uw;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# HyperLoad::hlvx_wu((['\n                        Rd = Mem_uw;\n                    '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT', 'ARCH_BITS & XlateFlags::HLVX']}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                        Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# HyperStore::hsv_w((['\n                    Mem_uw = Rs2_uw;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvZext(Rs1 + offset)
                    Mem = Rs2
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvZext(Rs1 + offset)
                    Mem = Rs2
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# HyperLoad::hlv_d((['\n                    Rd_sd = Mem_sd;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)

                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        EA = rvZext(Rs1 + offset)
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
    def complete_acc(self, pkt, xc, trace_data=None):


        Mem = xc.get_mem(pkt)

                    Rd = Mem
        final_val = Rd
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# HyperStore::hsv_d((['\n                    Mem_ud = Rs2_ud;\n                '], {'mem_flags': ['ARCH_BITS & XlateFlags::FORCE_VIRT']}))
    def execute(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvZext(Rs1 + offset)
                    Mem = Rs2
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault


        return None
    def initiate_acc(self, xc, trace_data=None):


        Rs1 = xc.get_reg_operand(self, 0)
        Rs2 = xc.get_reg_operand(self, 1)
        EA = rvZext(Rs1 + offset)
                    Mem = Rs2
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault

        return None
    def complete_acc(self, pkt, xc, trace_data=None):
        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))

# M5Op::M5Op(([], {}))
    def execute(self, xc, trace_data=None):



            uint64_t result
            if (mach_inst.rv_type == RV32) {
                pseudo_inst::pseudoInst_RegABI32(xc->tcBase(), M5FUNC, result)
                a0 = bits(result, 31, 0)
                a1 = bits(result, 63, 32)
# CPP:             } else {
                pseudo_inst::pseudoInst_RegABI64(xc->tcBase(), M5FUNC, result)
                a0 = rvSext(result)
# CPP:             }

        final_val = a0
        xc.set_reg_operand(self, 0, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        final_val = a1
        xc.set_reg_operand(self, 1, final_val)
        if trace_data:
            trace_data.set_data(intRegClass, final_val)

        return None

# Unknown::unknown(([], {}))

# Unknown::unknown(([], {}))
