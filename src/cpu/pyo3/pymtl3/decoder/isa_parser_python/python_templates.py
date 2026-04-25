PYTHON_TEMPLATES = {}

PYTHON_TEMPLATES[
    "BasicDeclare"
] = """\
class %(class_name)s(%(base_class)s):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "%(mnemonic)s"
"""

PYTHON_TEMPLATES[
    "BasicConstructor"
] = """\
"""

PYTHON_TEMPLATES[
    "BasicExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "BasicDecode"
] = """\
    return %(class_name)s(mach_inst)
"""

PYTHON_TEMPLATES[
    "ImmDeclare"
] = """\
class %(class_name)s(%(base_class)s):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "%(mnemonic)s"
"""

PYTHON_TEMPLATES[
    "ImmConstructor"
] = """\
"""

PYTHON_TEMPLATES[
    "ImmExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [%(regs)s]
        parts = ["%(mnemonic)s"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)
"""

PYTHON_TEMPLATES[
    "CILuiExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [%(regs)s]
        parts = ["%(mnemonic)s"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str((self.imm >> 12) & 0xFFFFF))
        return " ".join(parts)
"""

PYTHON_TEMPLATES[
    "FenceExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None

    def generate_disassembly(self, pc, symtab=None):
        return "%(mnemonic)s"
"""

PYTHON_TEMPLATES[
    "BranchDeclare"
] = """\
class %(class_name)s(%(base_class)s):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, branch_pc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "%(mnemonic)s"
"""

PYTHON_TEMPLATES[
    "BranchExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None

    def branch_target(self, branch_pc):
        return branch_pc + self.imm

    def generate_disassembly(self, pc, symtab=None):
        indices = [%(regs)s]
        parts = ["%(mnemonic)s"]
        for idx in indices:
            parts.append(str(idx))
            parts.append(",")
        parts.append(str(self.imm))
        return " ".join(parts)
"""

PYTHON_TEMPLATES[
    "JumpDeclare"
] = """\
class %(class_name)s(%(base_class)s):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, tc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "%(mnemonic)s"
"""

PYTHON_TEMPLATES[
    "JumpConstructor"
] = """\
"""

PYTHON_TEMPLATES[
    "JumpExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None

    def branch_target(self, tc):
        return (tc.get_reg(self.src_reg_idx(0)) + self.imm) & ~0x1

    def generate_disassembly(self, pc, symtab=None):
        return "%(mnemonic)s " + str(self.dest_reg_idx(0)) + ", " + str(self.imm) + "(" + str(self.src_reg_idx(0)) + ")"
"""

PYTHON_TEMPLATES[
    "FloatExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "CSRExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "CBasicDeclare"
] = """\
class %(class_name)s(%(base_class)s):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "%(mnemonic)s"
"""

PYTHON_TEMPLATES[
    "CBasicExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None

    def generate_disassembly(self, pc, symtab=None):
        indices = [%(regs)s]
        parts = ["%(mnemonic)s"]
        if indices:
            parts.append(str(indices[0]))
        if len(indices) >= 2:
            parts.append(",")
            parts.append(str(indices[1]))
        return " ".join(parts)
"""

PYTHON_TEMPLATES[
    "CJumpExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None

    def branch_target(self, tc):
        return tc.get_reg(self.src_reg_idx(0)) & ~0x1

    def generate_disassembly(self, pc, symtab=None):
        return "%(mnemonic)s " + str(self.src_reg_idx(0))
"""

PYTHON_TEMPLATES[
    "LoadStoreDeclare"
] = """\
class %(class_name)s(%(base_class)s):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass
"""

PYTHON_TEMPLATES[
    "LoadStoreConstructor"
] = """\
"""

PYTHON_TEMPLATES[
    "LoadExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(ea_code)s
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)
        %(memacc_code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "LoadInitiateAcc"
] = """\
    def initiate_acc(self, xc, trace_data=None):
        %(op_src_decl)s
        %(op_rd)s
        %(ea_code)s
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
"""

PYTHON_TEMPLATES[
    "LoadCompleteAcc"
] = """\
    def complete_acc(self, pkt, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        Mem = xc.get_mem(pkt)
        %(memacc_code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "StoreExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(ea_code)s
        %(memacc_code)s
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault
        %(postacc_code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "StoreInitiateAcc"
] = """\
    def initiate_acc(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(ea_code)s
        %(memacc_code)s
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "StoreCompleteAcc"
] = """\
    def complete_acc(self, pkt, xc, trace_data=None):
        return None
"""

PYTHON_TEMPLATES[
    "CacheBlockBasedStoreExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(ea_code)s
        cache_block_size = xc.cache_line_size()
        num_offset_bits = cache_block_size.bit_length() - 1
        EA = (EA >> num_offset_bits) << num_offset_bits
        fault = xc.write_mem_atomic(EA, cache_block_size, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault
        return None
"""

PYTHON_TEMPLATES[
    "CacheBlockBasedStoreInitiateAcc"
] = """\
    def initiate_acc(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(ea_code)s
        cache_block_size = xc.cache_line_size()
        num_offset_bits = cache_block_size.bit_length() - 1
        EA = (EA >> num_offset_bits) << num_offset_bits
        fault = xc.write_mem_timing(EA, cache_block_size, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault
        return None
"""

PYTHON_TEMPLATES[
    "CacheBlockBasedStoreCompleteAcc"
] = """\
    def complete_acc(self, pkt, xc, trace_data=None):
        return None
"""

PYTHON_TEMPLATES[
    "PrefetchDeclare"
] = """\
class %(class_name)s(%(base_class)s):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "%(mnemonic)s " + str(self.offset) + "(" + str(self.src_reg_idx(0)) + ")"
"""

PYTHON_TEMPLATES[
    "PrefetchCompleteAcc"
] = """\
    def complete_acc(self, pkt, xc, trace_data=None):
        return None
"""

PYTHON_TEMPLATES[
    "HyperLoadExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(ea_code)s
        Mem = xc.read_mem_atomic(EA, mem_access_flags=self.mem_access_flags)
        %(memacc_code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "HyperLoadInitiateAcc"
] = """\
    def initiate_acc(self, xc, trace_data=None):
        %(op_src_decl)s
        %(op_rd)s
        %(ea_code)s
        return xc.initiate_mem_read(EA, mem_access_flags=self.mem_access_flags)
"""

PYTHON_TEMPLATES[
    "HyperLoadCompleteAcc"
] = """\
    def complete_acc(self, pkt, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        Mem = xc.get_mem(pkt)
        %(memacc_code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "HyperStoreExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(ea_code)s
        %(memacc_code)s
        fault = xc.write_mem_atomic(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault
        %(postacc_code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "HyperStoreInitiateAcc"
] = """\
    def initiate_acc(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(ea_code)s
        %(memacc_code)s
        fault = xc.write_mem_timing(Mem, EA, mem_access_flags=self.mem_access_flags)
        if fault is not None:
            return fault
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "HyperStoreCompleteAcc"
] = """\
    def complete_acc(self, pkt, xc, trace_data=None):
        return None
"""

PYTHON_TEMPLATES[
    "AtomicMemOpDeclare"
] = """\
class %(class_name)s(%(base_class)s):
    def __init__(self, mach_inst):
        pass
"""

PYTHON_TEMPLATES[
    "AtomicMemOpRMWDeclare"
] = """\
class %(class_name)sRMW:
    pass
"""

PYTHON_TEMPLATES[
    "AtomicMemOpRMWExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(ea_code)s
        %(memacc_code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "AtomicMemOpExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(ea_code)s
        %(memacc_code)s
        %(postacc_code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "AtomicMemOpInitiateAcc"
] = """\
    def initiate_acc(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(ea_code)s
        %(memacc_code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "AtomicMemOpCompleteAcc"
] = """\
    def complete_acc(self, pkt, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        Mem = xc.get_mem(pkt)
        %(memacc_code)s
        %(postacc_code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "BSConstructor"
] = """\
"""

PYTHON_TEMPLATES[
    "CmPushDeclare"
] = """\
class %(class_name)s(%(base_class)s):
    def __init__(self, mach_inst):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "%(mnemonic)s"
"""

PYTHON_TEMPLATES[
    "CmPushConstructor"
] = """\
"""

PYTHON_TEMPLATES[
    "CmPushExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "CmPopDeclare"
] = """\
class %(class_name)s(%(base_class)s):
    def __init__(self, mach_inst):
        pass

    def branch_target(self, tc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "%(mnemonic)s"
"""

PYTHON_TEMPLATES[
    "CmPopConstructor"
] = """\
"""

PYTHON_TEMPLATES[
    "CmPopExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None

    def branch_target(self, tc):
        return tc.get_reg(self.src_reg_idx(0)) & ~0x1
"""

PYTHON_TEMPLATES[
    "CmJaltDeclare"
] = """\
class %(class_name)s(%(base_class)s):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def branch_target(self, tc):
        pass

    def generate_disassembly(self, pc, symtab=None):
        return "%(mnemonic)s"
"""

PYTHON_TEMPLATES[
    "CmJaltConstructor"
] = """\
"""

PYTHON_TEMPLATES[
    "CmJaltExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None

    def branch_target(self, tc):
        return tc.get_reg(self.src_reg_idx(0)) & ~0x1
"""

PYTHON_TEMPLATES[
    "CmJaltGenerateDisassembly"
] = """\
    def generate_disassembly(self, pc, symtab=None):
        return "%(mnemonic)s"
"""

PYTHON_TEMPLATES[
    "VectorArithDeclare"
] = """\
class %(class_name)s(%(base_class)s):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass
"""

PYTHON_TEMPLATES[
    "VectorArithConstructor"
] = """\
"""

PYTHON_TEMPLATES[
    "VectorArithExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "VectorMemDeclare"
] = """\
class %(class_name)s(%(base_class)s):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass

    def initiate_acc(self, xc, trace_data=None):
        pass

    def complete_acc(self, pkt, xc, trace_data=None):
        pass
"""

PYTHON_TEMPLATES[
    "VectorMemConstructor"
] = """\
"""

PYTHON_TEMPLATES[
    "VectorMemExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "VectorMemInitiateAcc"
] = """\
    def initiate_acc(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        return None
"""

PYTHON_TEMPLATES[
    "VectorMemCompleteAcc"
] = """\
    def complete_acc(self, pkt, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None
"""

PYTHON_TEMPLATES[
    "VectorConfDeclare"
] = """\
class %(class_name)s(%(base_class)s):
    _src_regs = None
    _dest_regs = None

    def __init__(self, mach_inst):
        pass

    def execute(self, xc, trace_data=None):
        pass
"""

PYTHON_TEMPLATES[
    "VectorConfConstructor"
] = """\
"""

PYTHON_TEMPLATES[
    "VectorConfExecute"
] = """\
    def execute(self, xc, trace_data=None):
        %(op_decl)s
        %(op_rd)s
        %(code)s
        %(op_wb)s
        return None
"""
