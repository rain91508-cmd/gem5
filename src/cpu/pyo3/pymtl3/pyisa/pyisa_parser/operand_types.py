# Copyright (c) 2014, 2016, 2018-2019, 2022, 2025 Arm Limited
# All rights reserved
#
# The license below extends only to copyright in the software and shall
# not be construed as granting a license to any other intellectual
# property including but not limited to intellectual property relating
# to a hardware implementation of the functionality of the software
# licensed hereunder.  You may use the software subject to the license
# terms below provided that you ensure that this notice is replicated
# unmodified and in its entirety in all distributions of the software,
# modified or unmodified, in source code or in binary form.
#
# Copyright (c) 2003-2005 The Regents of The University of Michigan
# Copyright (c) 2013,2015 Advanced Micro Devices, Inc.
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are
# met: redistributions of source code must retain the above copyright
# notice, this list of conditions and the following disclaimer;
# redistributions in binary form must reproduce the above copyright
# notice, this list of conditions and the following disclaimer in the
# documentation and/or other materials provided with the distribution;
# neither the name of the copyright holders nor the names of its
# contributors may be used to endorse or promote products derived from
# this software without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
# "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
# LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
# A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
# OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
# SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
# LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
# DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
# THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
# (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
# OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.


# Python backend operand types for PyISA
# Generates Python code instead of C++


def overrideInOperand(func):
    func.override_in_operand = True
    return func


overrideInOperand.overrides = dict()


class OperandDesc:
    def __init__(
        self, base_cls, dflt_ext, reg_spec, flags=None, sort_pri=None
    ):
        from .isa_parser import makeList

        # Canonical flag structure is a triple of lists, where each list
        # indicates the set of flags implied by this operand always, when
        # used as a source, and when used as a dest, respectively.
        # For simplicity this can be initialized using a variety of fairly
        # obvious shortcuts; we convert these to canonical form here.
        if not flags:
            # no flags specified (e.g., 'None')
            flags = ([], [], [])
        elif isinstance(flags, str):
            # a single flag: assumed to be unconditional
            flags = ([flags], [], [])
        elif isinstance(flags, list):
            # a list of flags: also assumed to be unconditional
            flags = (flags, [], [])
        elif isinstance(flags, tuple):
            # it's a tuple: it should be a triple,
            # but each item could be a single string or a list
            (uncond_flags, src_flags, dest_flags) = flags
            flags = (
                makeList(uncond_flags),
                makeList(src_flags),
                makeList(dest_flags),
            )

        attrs = {}
        # reg_spec is either just a string or a dictionary
        # (for elems of vector)
        if isinstance(reg_spec, tuple):
            (reg_spec, elem_spec) = reg_spec
            if isinstance(elem_spec, str):
                attrs["elem_spec"] = elem_spec
            else:
                assert isinstance(elem_spec, dict)
                attrs["elems"] = elem_spec

        for key in dir(self):
            val = getattr(self, key)
            # If this is a method, extract the function that implements it.
            if hasattr(val, "__func__"):
                val = val.__func__
            # If this should override something in the operand
            if getattr(val, "override_in_operand", False):
                attrs[key] = val

        attrs.update(
            {
                "base_cls": base_cls,
                "dflt_ext": dflt_ext,
                "reg_spec": reg_spec,
                "flags": flags,
                "sort_pri": sort_pri,
            }
        )
        self.attrs = attrs

    def setName(self, name):
        self.attrs["base_name"] = name


class Operand:
    """Base class for operand descriptors.  An instance of this class
    (or actually a class derived from this one) represents a specific
    operand for a code block (e.g, "Rc.sq" as a dest). Intermediate
    derived classes encapsulates the traits of a particular operand
    type (e.g., "32-bit integer register")."""

    # Python backend - no constructor code needed
    src_reg_constructor = ""
    dst_reg_constructor = ""

    def regId(self):
        return f"{self.reg_class}[{self.reg_spec}]"

    def srcRegId(self):
        return self.regId()

    def destRegId(self):
        return self.regId()

    def __init__(self, parser, full_name, ext, is_src, is_dest):
        self.parser = parser
        self.full_name = full_name
        self.ext = ext
        self.is_src = is_src
        self.is_dest = is_dest
        # The 'effective extension' (eff_ext) is either the actual
        # extension, if one was explicitly provided, or the default.
        if ext:
            self.eff_ext = ext
        elif hasattr(self, "dflt_ext"):
            self.eff_ext = self.dflt_ext

        if hasattr(self, "eff_ext"):
            self.ctype = parser.operandTypeMap[self.eff_ext]

    # Finalize additional fields (primarily code fields).  This step
    # is done separately since some of these fields may depend on the
    # register index enumeration that hasn't been performed yet at the
    # time of __init__().
    def finalize(self):
        self.flags = self.getFlags()
        self.constructor = self.makeConstructor()
        self.op_decl = self.makeDecl()

        if self.is_src:
            self.op_rd = self.makeRead()
            self.op_src_decl = self.makeDecl()
        else:
            self.op_rd = ""
            self.op_src_decl = ""

        if self.is_dest:
            self.op_wb = self.makeWrite()
            self.op_dest_decl = self.makeDecl()
        else:
            self.op_wb = ""
            self.op_dest_decl = ""

    def isMem(self):
        return 0

    def isReg(self):
        return 0

    def isPCState(self):
        return 0

    def isPCPart(self):
        return self.isPCState() and self.reg_spec

    def getFlags(self):
        # note the empty slice '[:]' gives us a copy of self.flags[0]
        # instead of a reference to it
        my_flags = self.flags[0][:]
        if self.is_src:
            my_flags += self.flags[1]
        if self.is_dest:
            my_flags += self.flags[2]
        return my_flags

    def makeConstructor(self):
        # Python backend - no constructor code needed
        return ""

    def makeDecl(self):
        # Python variable declaration (just initialization)
        return f"        {self.base_name} = 0\n"

    def makePhasedRead(self, src_index):
        """Generate code to read from phased operand dataclass. Override in subclasses."""
        return ""

    def makePhasedWrite(self, dest_index):
        """Generate keyword arg string for result dataclass constructor. Override in subclasses."""
        return ""


class RegOperand(Operand):
    def isReg(self):
        return 1

    def makeConstructor(self):
        # Python backend - no constructor code needed
        return ""


class RegValOperand(RegOperand):
    """Integer/Float register operand that generates Python code."""

    def makeRead(self):
        # Generate Python code for register read
        # Check register class first - float registers should use get_float_reg
        # regardless of ctype (e.g., Fs1_bits is FloatRegOp with ud ctype)
        reg_class = getattr(self, "reg_class", "")
        if reg_class == "floatRegClass":
            method = "get_float_reg"
        else:
            # Map ctype to appropriate getter method
            ctype_to_method = {
                "uint8_t": "get_int_reg",
                "int8_t": "get_int_reg",
                "uint16_t": "get_int_reg",
                "int16_t": "get_int_reg",
                "uint32_t": "get_int_reg",
                "int32_t": "get_int_reg",
                "uint64_t": "get_int_reg",
                "int64_t": "get_int_reg",
                "float": "get_float_reg",
                "double": "get_float_reg",
                "df": "get_float_reg",
                "ud": "get_int_reg",
                "sd": "get_int_reg",
                "uw": "get_int_reg",
                "sw": "get_int_reg",
            }
            method = ctype_to_method.get(self.ctype, "get_int_reg")

        # Extract register index from reg_spec
        # reg_spec could be like "RD", "RS1", "10", "RP1 + 8", etc.
        idx = self._process_reg_spec(self.reg_spec)

        # For signed ctypes, convert the unsigned register value to a Python
        # signed integer so that comparisons and arithmetic work correctly.
        # In C++, the type system handles this (e.g., int64_t vs uint64_t),
        # but Python integers are arbitrary precision and always non-negative
        # when stored as unsigned.
        signed_cast = ""
        if self.ctype in ("sd", "int64_t"):
            signed_cast = "signed_dword"
        elif self.ctype in ("sw", "int32_t"):
            signed_cast = "signed_word"
        elif self.ctype in ("sh", "int16_t"):
            signed_cast = "signed_half"
        elif self.ctype in ("sb", "int8_t"):
            signed_cast = "signed_byte"

        # For unsigned ctypes, mask the register value to the operand width
        # (matches C++ uintN_t truncation on read, e.g. uint32_t Rs1_uw).
        # Python's int(x) & mask also normalizes a negative two's-complement
        # value to its unsigned bit pattern, preserving the unsigned-64
        # contract for ud operands.
        unsigned_cast = ""
        if self.ctype in ("ud", "uint64_t"):
            unsigned_cast = "unsigned_dword"
        elif self.ctype in ("uw", "uint32_t"):
            unsigned_cast = "unsigned_word"
        elif self.ctype in ("uh", "uint16_t"):
            unsigned_cast = "unsigned_half"
        elif self.ctype in ("ub", "uint8_t"):
            unsigned_cast = "unsigned_byte"

        if signed_cast:
            return f"        {self.base_name} = {signed_cast}(xc.{method}({idx}))\n"
        if unsigned_cast:
            return f"        {self.base_name} = {unsigned_cast}(xc.{method}({idx}))\n"
        return f"        {self.base_name} = xc.{method}({idx})\n"

    def makeWrite(self):
        # Generate Python code for register write
        # Check register class first - float registers should use set_float_reg
        # regardless of ctype (e.g., Fd_bits is FloatRegOp with ud ctype)
        reg_class = getattr(self, "reg_class", "")
        if reg_class == "floatRegClass":
            method = "set_float_reg"
        else:
            # Map ctype to appropriate setter method
            ctype_to_method = {
                "uint8_t": "set_int_reg",
                "int8_t": "set_int_reg",
                "uint16_t": "set_int_reg",
                "int16_t": "set_int_reg",
                "uint32_t": "set_int_reg",
                "int32_t": "set_int_reg",
                "uint64_t": "set_int_reg",
                "int64_t": "set_int_reg",
                "float": "set_float_reg",
                "double": "set_float_reg",
                "df": "set_float_reg",
                "ud": "set_int_reg",
                "sd": "set_int_reg",
                "uw": "set_int_reg",
                "sw": "set_int_reg",
            }
            method = ctype_to_method.get(self.ctype, "set_int_reg")

        idx = self._process_reg_spec(self.reg_spec)

        # For signed ctypes, mask the value back to unsigned before writing
        # to the register file, since registers store unsigned 64-bit values.
        # RISC-V W-extension: a 32-bit word result MUST be sign-extended to
        # 64 bits (signed_word), NOT zero-extended. The working generator
        # wraps sw/int32_t writes in signed_word(); without it, W-instructions
        # (addiw/subw/slliw/mulw/...) produce wrong zero-extended results.
        if self.ctype in ("sd", "int64_t"):
            return f"        xc.{method}({idx}, {self.base_name} & 0xFFFFFFFFFFFFFFFF)\n"
        elif self.ctype in ("sw", "int32_t"):
            return f"        xc.{method}({idx}, signed_word({self.base_name} & 0xFFFFFFFF))\n"
        elif self.ctype in ("sh", "int16_t"):
            return f"        xc.{method}({idx}, {self.base_name} & 0xFFFF)\n"
        elif self.ctype in ("sb", "int8_t"):
            return f"        xc.{method}({idx}, {self.base_name} & 0xFF)\n"

        return f"        xc.{method}({idx}, {self.base_name})\n"

    def makePhasedRead(self, src_index):
        """Generate code to read from phased operand dataclass.
        src_index is the positional index of this source operand.
        Produces: Rs1 = operands.src_val_0  (or with signed cast)
        """
        field_name = f"src_val_{src_index}"

        # For signed ctypes, apply the signed cast (same logic as makeRead)
        signed_cast = ""
        if self.ctype in ("sd", "int64_t"):
            signed_cast = "signed_dword"
        elif self.ctype in ("sw", "int32_t"):
            signed_cast = "signed_word"
        elif self.ctype in ("sh", "int16_t"):
            signed_cast = "signed_half"
        elif self.ctype in ("sb", "int8_t"):
            signed_cast = "signed_byte"

        # For unsigned ctypes, mask the phased-operand value to the operand
        # width (same semantics as makeRead). This is the fix for the CL
        # phase-A read gap: the CL may hand us a raw negative Python int when
        # bit 63 is set; masking restores the unsigned bit pattern (e.g.
        # clz/cpop/zext_h/packh/packw and the _uw family).
        #
        # PLAN-GAP REVISION 1 (Option A): ud/uint64_t is deliberately NOT
        # masked here. The OoO phys regfile stores SIGNED ints; the signed-int
        # contract is load-bearing for div/rem (M-overflow guard needs signed
        # INT64_MIN) and fcvt.s.l/fcvt.d.l (need signed Rs1_ud). 64-bit
        # unsigned-consumer templates (clz/cpop) mask in the .isa body instead
        # (mirroring the srl masking pattern). makeRead() keeps the ud mask
        # (FL/execute semantics tolerate it).
        unsigned_cast = ""
        if self.ctype in ("uw", "uint32_t"):
            unsigned_cast = "unsigned_word"
        elif self.ctype in ("uh", "uint16_t"):
            unsigned_cast = "unsigned_half"
        elif self.ctype in ("ub", "uint8_t"):
            unsigned_cast = "unsigned_byte"

        if signed_cast:
            return f"        {self.base_name} = {signed_cast}(operands.{field_name})\n"
        if unsigned_cast:
            return f"        {self.base_name} = {unsigned_cast}(operands.{field_name})\n"
        return f"        {self.base_name} = operands.{field_name}\n"

    def makePhasedWrite(self, dest_index):
        """Generate keyword arg for result dataclass constructor.
        dest_index is the positional index of this dest operand.
        Returns: 'result_0=Rd & 0xFFFFFFFFFFFFFFFF' (no newline, no leading spaces)
        """
        field_name = f"result_{dest_index}"

        # For signed ctypes, mask back to unsigned
        if self.ctype in ("sd", "int64_t"):
            return f"{field_name}={self.base_name} & 0xFFFFFFFFFFFFFFFF"
        elif self.ctype in ("sw", "int32_t"):
            return f"{field_name}={self.base_name} & 0xFFFFFFFF"
        elif self.ctype in ("sh", "int16_t"):
            return f"{field_name}={self.base_name} & 0xFFFF"
        elif self.ctype in ("sb", "int8_t"):
            return f"{field_name}={self.base_name} & 0xFF"

        return f"{field_name}={self.base_name}"

    def _process_reg_spec(self, reg_spec):
        """Process register spec to add (self.machInst) to bitfield functions."""
        if reg_spec.isdigit():
            return reg_spec

        # If it's a simple bitfield name (no spaces or operators), add (self.machInst)
        if " " not in reg_spec and "+" not in reg_spec and "-" not in reg_spec:
            return f"{reg_spec}(self.machInst)"

        # It's an expression like "RP1 + 8" - need to add (self.machInst) to bitfield names only
        # Split by operators and process each part
        import re

        # Pattern to match bitfield names (uppercase words)
        bitfield_pattern = re.compile(r"\b([A-Z][A-Z0-9_]*)\b")

        def replace_bitfield(match):
            name = match.group(1)
            # Don't modify if it's a number
            if name.isdigit():
                return name
            # Add (self.machInst) to bitfield names
            return f"{name}(self.machInst)"

        return bitfield_pattern.sub(replace_bitfield, reg_spec)


class RegOperandDesc(OperandDesc):
    def __init__(self, reg_class, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.attrs["reg_class"] = reg_class


class IntRegOperandDesc(RegOperandDesc):
    def __init__(self, *args, **kwargs):
        super().__init__("intRegClass", RegValOperand, *args, **kwargs)


class FloatRegOperandDesc(RegOperandDesc):
    def __init__(self, *args, **kwargs):
        super().__init__("floatRegClass", RegValOperand, *args, **kwargs)


class CCRegOperandDesc(RegOperandDesc):
    def __init__(self, *args, **kwargs):
        super().__init__("ccRegClass", RegValOperand, *args, **kwargs)


class VecElemOperandDesc(RegOperandDesc):
    def __init__(self, *args, **kwargs):
        super().__init__("vecElemClass", RegValOperand, *args, **kwargs)


class VecRegOperand(RegOperand):
    reg_class = "vecRegClass"

    def __init__(self, parser, full_name, ext, is_src, is_dest):
        super().__init__(parser, full_name, ext, is_src, is_dest)
        self.elemExt = None

    def makeDeclElem(self, elem_op):
        (elem_name, elem_ext) = elem_op
        (elem_spec, dflt_elem_ext) = self.elems[elem_name]
        if elem_ext:
            ext = elem_ext
        else:
            ext = dflt_elem_ext
        ctype = self.parser.operandTypeMap[ext]
        return f"        {elem_name} = 0  # {ctype}\n"

    def makeDecl(self):
        if not self.is_dest and self.is_src:
            c_decl = f"        # Vars for {self.base_name}\n"
            if hasattr(self, "active_elems"):
                if self.active_elems:
                    for elem in self.active_elems:
                        c_decl += self.makeDeclElem(elem)
            return c_decl + f"        # End vars for {self.base_name}\n"
        else:
            return ""

    # Read destination register to write
    def makeReadWElem(self, elem_op):
        (elem_name, elem_ext) = elem_op
        (elem_spec, dflt_elem_ext) = self.elems[elem_name]
        if elem_ext:
            ext = elem_ext
        else:
            ext = dflt_elem_ext
        ctype = self.parser.operandTypeMap[ext]
        c_read = (
            f"        {elem_name} = {self.base_name}[{elem_spec}]  # {ctype}\n"
        )
        return c_read

    def makeReadW(self):
        tmp_name = f"tmp_d{self.dest_reg_idx}"
        c_readw = f"        {tmp_name} = xc.get_vec_reg({self.reg_spec})\n"

        if self.elemExt:
            ext = f"{self.parser.operandTypeMap[self.elemExt]}"
            c_readw += f"        {self.base_name} = {tmp_name}  # as {ext}\n"
        if self.ext:
            ext = f"{self.parser.operandTypeMap[self.ext]}"
            c_readw += f"        {self.base_name} = {tmp_name}  # as {ext}\n"
        if hasattr(self, "active_elems"):
            if self.active_elems:
                for elem in self.active_elems:
                    c_readw += self.makeReadWElem(elem)
        return c_readw

    # Normal source operand read
    def makeReadElem(self, elem_op, name):
        (elem_name, elem_ext) = elem_op
        (elem_spec, dflt_elem_ext) = self.elems[elem_name]

        if elem_ext:
            ext = elem_ext
        else:
            ext = dflt_elem_ext
        ctype = self.parser.operandTypeMap[ext]
        c_read = f"        {elem_name} = {name}[{elem_spec}]  # {ctype}\n"
        return c_read

    def makeRead(self):
        name = self.base_name
        if self.is_dest and self.is_src:
            name += "_merger"

        tmp_name = f"tmp_s{self.src_reg_idx}"
        c_read = f"        {tmp_name} = xc.get_vec_reg({self.reg_spec})\n"

        # If the parser has detected that elements are being access, create
        # the appropriate view
        if self.elemExt:
            ext = f"{self.parser.operandTypeMap[self.elemExt]}"
            c_read += f"        {name} = {tmp_name}  # as {ext}\n"
        if self.ext:
            ext = f"{self.parser.operandTypeMap[self.ext]}"
            c_read += f"        {name} = {tmp_name}  # as {ext}\n"
        if hasattr(self, "active_elems"):
            if self.active_elems:
                for elem in self.active_elems:
                    c_read += self.makeReadElem(elem, name)
        return c_read

    def makeWrite(self):
        tmp_name = f"tmp_d{self.dest_reg_idx}"
        return f"        xc.set_vec_reg({self.reg_spec}, {tmp_name})\n"

    def finalize(self):
        super().finalize()
        if self.is_dest:
            self.op_rd = self.makeReadW() + self.op_rd


class VecRegOperandDesc(RegOperandDesc):
    def __init__(self, *args, **kwargs):
        super().__init__("vecRegClass", VecRegOperand, *args, **kwargs)


class VecPredRegOperand(RegOperand):
    reg_class = "vecPredRegClass"

    def makeDecl(self):
        return ""

    def makeRead(self):
        tmp_name = f"tmp_s{self.src_reg_idx}"
        c_read = f"        {tmp_name} = xc.get_vec_pred_reg({self.reg_spec})\n"
        if self.ext:
            c_read += f"        {self.base_name} = {tmp_name}  # as {self.parser.operandTypeMap[self.ext]}\n"
        return c_read

    def makeReadW(self):
        tmp_name = f"tmp_d{self.dest_reg_idx}"
        c_readw = (
            f"        {tmp_name} = xc.get_vec_pred_reg({self.reg_spec})\n"
        )
        if self.ext:
            c_readw += f"        {self.base_name} = {tmp_name}  # as {self.parser.operandTypeMap[self.ext]}\n"
        return c_readw

    def makeWrite(self):
        tmp_name = f"tmp_d{self.dest_reg_idx}"
        return f"        xc.set_vec_pred_reg({self.reg_spec}, {tmp_name})\n"

    def finalize(self):
        super().finalize()
        if self.is_dest:
            self.op_rd = self.makeReadW() + self.op_rd


class VecPredRegOperandDesc(RegOperandDesc):
    def __init__(self, *args, **kwargs):
        super().__init__("vecPredRegClass", VecPredRegOperand, *args, **kwargs)


class MatRegOperand(RegOperand):
    reg_class = "MatRegClass"

    def __init__(self, parser, full_name, ext, is_src, is_dest):
        super().__init__(parser, full_name, ext, is_src, is_dest)

    def makeDecl(self):
        return ""

    def makeReadW(self):
        tmp_name = f"tmp_d{self.dest_reg_idx}"
        c_readw = f"        {tmp_name} = xc.get_mat_reg({self.reg_spec})\n"
        c_readw += f"        {self.base_name} = {tmp_name}\n"
        return c_readw

    def makeRead(self):
        name = self.base_name
        if self.is_dest and self.is_src:
            name += "_merger"

        tmp_name = f"tmp_s{self.src_reg_idx}"
        c_read = f"        {tmp_name} = xc.get_mat_reg({self.reg_spec})\n"
        c_read += f"        {name} = {tmp_name}\n"

        # The following is required due to the way that the O3 CPU
        # works. The ZA register is seen as two physical registers; one
        # for reading from and one for writing to. We need to make sure
        # to copy the data from the read-only copy to the writable
        # reference (the destination). Failure to do this results in
        # data loss for the O3 CPU. Other CPU models don't appear to
        # require this.
        if self.is_dest and self.is_src:
            c_read += f"        {self.base_name} = {name}\n"

        return c_read

    def makeWrite(self):
        tmp_name = f"tmp_d{self.dest_reg_idx}"
        return f"        xc.set_mat_reg({self.reg_spec}, {tmp_name})\n"

    def finalize(self):
        super().finalize()
        if self.is_dest:
            self.op_rd = self.makeReadW() + self.op_rd


class MatRegOperandDesc(RegOperandDesc):
    def __init__(self, *args, **kwargs):
        super().__init__("matRegClass", MatRegOperand, *args, **kwargs)


class ControlRegOperand(RegOperand):
    reg_class = "miscRegClass"

    def isReg(self):
        return 1

    def isControlReg(self):
        return 1

    def makeRead(self):
        if self.ctype == "float" or self.ctype == "double":
            from .util import error

            error("Attempt to read control register as FP")

        return f"        {self.base_name} = xc.read_csr({self.reg_spec})\n"

    def makeWrite(self):
        if self.ctype == "float" or self.ctype == "double":
            from .util import error

            error("Attempt to write control register as FP")
        return f"        xc.write_csr({self.reg_spec}, {self.base_name})\n"

    def makePhasedRead(self, src_index):
        return f"        {self.base_name} = operands.csr_val\n"

    def makePhasedWrite(self, dest_index):
        return f"new_csr_val={self.base_name}"


class ControlRegOperandDesc(RegOperandDesc):
    def __init__(self, *args, **kwargs):
        super().__init__("miscRegClass", ControlRegOperand, *args, **kwargs)


class MemOperand(Operand):
    def isMem(self):
        return 1

    def makeConstructor(self):
        return ""

    def makeDecl(self):
        # Declare memory data variable.
        return f"        {self.base_name} = 0  # Memory operand\n"

    def makeRead(self):
        return ""

    def makeWrite(self):
        return ""

    def makePhasedRead(self, src_index):
        # Mem reads happen in Phase B2 (memory access), not Phase B compute
        return ""

    def makePhasedWrite(self, dest_index):
        # Mem writes happen in Phase B2, not Phase C
        return ""


class MemOperandDesc(OperandDesc):
    def __init__(self, *args, **kwargs):
        super().__init__(MemOperand, *args, **kwargs)


class PCStateOperand(Operand):
    def __init__(self, parser, *args, **kwargs):
        super().__init__(parser, *args, **kwargs)
        self.parser = parser

    def makeConstructor(self):
        return ""

    def makeRead(self):
        if self.reg_spec:
            # A component of the PC state.
            if self.reg_spec == "pc":
                return f"        {self.base_name} = xc.get_pc()\n"
            elif self.reg_spec == "npc":
                return f"        {self.base_name} = xc.get_npc()\n"
            elif self.reg_spec == "vtype":
                return f"        {self.base_name} = xc.get_vtype()\n"
            elif self.reg_spec == "vl":
                return f"        {self.base_name} = xc.get_vl()\n"
            elif self.reg_spec == "vlenb":
                return f"        {self.base_name} = xc.get_vlenb()\n"
            else:
                return f"        {self.base_name} = xc.get_misc({self.reg_spec!r})\n"
        else:
            # The whole PC state itself.
            return f"        {self.base_name} = xc.get_pc()\n"

    def makeWrite(self):
        if self.reg_spec:
            # A component of the PC state.
            if self.reg_spec == "pc":
                return f"        xc.set_pc({self.base_name})\n"
            elif self.reg_spec == "npc":
                return f"        xc.set_npc({self.base_name})\n"
            elif self.reg_spec == "vtype":
                return f"        xc.set_vtype({self.base_name})\n"
            elif self.reg_spec == "vl":
                return f"        xc.set_vl({self.base_name})\n"
            elif self.reg_spec == "vlenb":
                return f"        xc.set_vlenb({self.base_name})\n"
            else:
                return f"        xc.set_misc({self.reg_spec!r}, {self.base_name})\n"
        else:
            # The whole PC state itself.
            return f"        xc.set_pc({self.base_name})\n"

    def makeDecl(self):
        if self.isPCPart():
            return f"        {self.base_name} = 0  # PCState component\n"
        return f"        {self.base_name} = 0  # PCState\n"

    def isPCState(self):
        return 1

    def makePhasedRead(self, src_index):
        if self.base_name == "PC":
            return f"        PC = operands.pc_val\n"
        elif self.base_name == "NPC":
            return f"        NPC = operands.npc_val\n"
        return f"        {self.base_name} = operands.{self.base_name.lower()}_val\n"

    def makePhasedWrite(self, dest_index):
        if self.base_name == "NPC":
            return "new_npc=NPC"
        return ""


class PCStateOperandDesc(OperandDesc):
    def __init__(self, *args, **kwargs):
        super().__init__(PCStateOperand, *args, **kwargs)
