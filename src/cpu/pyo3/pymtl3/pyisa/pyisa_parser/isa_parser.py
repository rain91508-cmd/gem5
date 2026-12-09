# Copyright (c) 2014, 2016, 2018-2019, 2022 ARM Limited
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

import os
import re
import sys
import textwrap
import traceback

# get type names
from types import *

from .grammar import Grammar
from .operand_list import *
from .operand_types import *
from .util import *

debug = False

####################
# Template objects.
#
# Template objects are format strings that allow substitution from
# the attribute spaces of other objects (e.g. InstObjParams instances).

labelRE = re.compile(r"(?<!%)%\(([^\)]+)\)[sd]")


class Template:
    def __init__(self, parser, t):
        self.parser = parser
        self.template = t

    def subst(self, d):
        myDict = None

        # Protect non-Python-dict substitutions (e.g. if there's a printf
        # in the templated C++ code)
        template = protectNonSubstPercents(self.template)

        # Build a dict ('myDict') to use for the template substitution.
        # Start with the template namespace.  Make a copy since we're
        # going to modify it.
        myDict = self.parser.templateMap.copy()

        if isinstance(d, InstObjParams):
            # If we're dealing with an InstObjParams object, we need
            # to be a little more sophisticated.  The instruction-wide
            # parameters are already formed, but the parameters which
            # are only function wide still need to be generated.
            compositeCode = ""

            myDict.update(d.__dict__)
            # The "operands" and "snippets" attributes of the InstObjParams
            # objects are for internal use and not substitution.
            del myDict["operands"]
            del myDict["snippets"]

            snippetLabels = [
                l for l in labelRE.findall(template) if l in d.snippets
            ]

            snippets = {
                s: self.parser.mungeSnippet(d.snippets[s])
                for s in snippetLabels
            }

            myDict.update(snippets)

            compositeCode = " ".join(list(map(str, snippets.values())))

            # Add in template itself in case it references any
            # operands explicitly (like Mem)
            compositeCode += " " + template

            operands = SubOperandList(self.parser, compositeCode, d.operands)

            # Python backend: operand declarations are handled by operand_types.py
            myDict["op_decl"] = operands.concatAttrStrings("op_decl")
            # Empty placeholders for C++ constructs referenced by templates
            myDict["set_reg_idx_arr"] = ""
            myDict["reg_idx_arr_decl"] = ""

            is_src = lambda op: op.is_src
            is_dest = lambda op: op.is_dest

            myDict["op_src_decl"] = operands.concatSomeAttrStrings(
                is_src, "op_src_decl"
            )
            myDict["op_dest_decl"] = operands.concatSomeAttrStrings(
                is_dest, "op_dest_decl"
            )

            myDict["op_rd"] = operands.concatAttrStrings("op_rd")
            # Python backend: PC state is handled by PCStateOperand.makeRead()
            # No need for C++ style set(__parserAutoPCState, xc->pcState())

            # Compose the op_wb string.
            reordered = list(operands.items)
            reordered.reverse()
            op_wb_str = ""
            for op_desc in reordered:
                op_wb_str = op_desc.op_wb + op_wb_str
            myDict["op_wb"] = op_wb_str

        elif isinstance(d, dict):
            # if the argument is a dictionary, we just use it.
            myDict.update(d)
        elif hasattr(d, "__dict__"):
            # if the argument is an object, we use its attribute map.
            myDict.update(d.__dict__)
        else:
            raise TypeError("Template.subst() arg must be or have dictionary")
        return template % myDict

    # Convert to string.
    def __str__(self):
        return self.template


################
# Format object.
#
# A format object encapsulates an instruction format.  It must provide
# a defineInst() method that generates the code for an instruction
# definition.


class Format:
    def __init__(self, id, params, code, lineno):
        self.id = id
        self.params = params
        label = "def format " + id
        self.user_code = compile(fixPythonIndentation(code), label, "exec")
        param_list = ", ".join(params)
        f = f"""def defInst(_code, _context, {param_list}):
                my_locals = vars().copy()
                exec(_code, _context, my_locals)
                return my_locals
"""
        c = compile(f, label + " wrapper", "exec")
        scope = {}
        exec(c, scope)
        try:
            self.func = scope["defInst"]
        except Exception as exc:
            if debug:
                raise
            error(lineno, f'error initial format "{id}": {exc}.')

    def defineInst(self, parser, name, args, lineno):
        parser.updateExportContext()
        context = parser.exportContext.copy()
        if len(name):
            Name = name[0].upper()
            if len(name) > 1:
                Name += name[1:]
        context.update({"name": name, "Name": Name})
        try:
            vars = self.func(self.user_code, context, *args[0], **args[1])
        except Exception as exc:
            if debug:
                raise
            error(lineno, f'error defining "{name}": {exc}.')
        for k in list(vars.keys()):
            if k not in (
                "header_output",
                "decoder_output",
                "exec_output",
                "decode_block",
            ):
                del vars[k]
        return GenCode(parser, **vars)


# Special null format to catch an implicit-format instruction
# definition outside of any format block.
class NoFormat:
    def __init__(self):
        self.defaultInst = ""

    def defineInst(self, parser, name, args, lineno):
        error(
            lineno, f'instruction definition "{name}" with no active format!'
        )


###############
# GenCode class
#
# The GenCode class encapsulates generated code destined for various
# output files.  The header_output and decoder_output attributes are
# strings containing code destined for decoder.hh and decoder.cc
# respectively.  The decode_block attribute contains code to be
# incorporated in the decode function itself (that will also end up in
# decoder.cc).  The exec_output attribute  is the string of code for the
# exec.cc file.  The has_decode_default attribute is used in the decode block
# to allow explicit default clauses to override default default clauses.


class GenCode:
    # Constructor.
    def __init__(
        self,
        parser,
        header_output="",
        decoder_output="",
        exec_output="",
        decode_block="",
        decode_clauses=None,
        inst_name=None,
        has_decode_default=False,
    ):
        self.parser = parser
        self.header_output = header_output
        self.decoder_output = decoder_output
        self.exec_output = exec_output
        self.decode_block = decode_block
        # For Python decode generation we carry structured clauses until the
        # decode_block wrapper is emitted at the decode-block level.
        self.decode_clauses = decode_clauses
        self.inst_name = inst_name
        self.has_decode_default = has_decode_default

    # Write these code chunks out to the filesystem.  They will be properly
    # interwoven by the write_top_level_files().
    def emit(self):
        if self.header_output:
            # For Python backend, write the header_output directly
            # All code should be valid Python (converted from C++ in templates)
            self.parser.get_file("header").write(self.header_output)
        # Python backend currently ignores decoder/exec side emissions from the
        # C++-oriented ISA descriptions. Semantics should be emitted as Python
        # via header_output (class definitions) and decode_block (decode tree).
        if self.decode_block:
            self.parser.get_file("decode_block").write(self.decode_block)

    # Override '+' operator: generate a new GenCode object that
    # concatenates all the individual strings in the operands.
    def __add__(self, other):
        decode_clauses = None
        if self.decode_clauses is not None or other.decode_clauses is not None:
            decode_clauses = []
            if self.decode_clauses:
                decode_clauses += self.decode_clauses
            if other.decode_clauses:
                decode_clauses += other.decode_clauses
        return GenCode(
            self.parser,
            self.header_output + other.header_output,
            self.decoder_output + other.decoder_output,
            self.exec_output + other.exec_output,
            self.decode_block + other.decode_block,
            decode_clauses=decode_clauses,
            inst_name=self.inst_name or other.inst_name,
            has_decode_default=(
                self.has_decode_default or other.has_decode_default
            ),
        )

    # Prepend a string (typically a comment) to all the strings.
    def prepend_all(self, pre):
        self.header_output = pre + self.header_output
        self.decoder_output = pre + self.decoder_output
        self.decode_block = pre + self.decode_block
        self.exec_output = pre + self.exec_output

    # Wrap the decode block in a pair of strings (e.g., 'case foo:'
    # and 'break;').  Used to build the big nested switch statement.
    def wrap_decode_block(self, pre, post=""):
        self.decode_block = pre + indent(self.decode_block) + post


#####################################################################
#
#                      Bitfield Operator Support
#
#####################################################################

bitOp1ArgRE = re.compile(r"<\s*(\w+)\s*:\s*>")

bitOpWordRE = re.compile(r"(?<![\w\.])([\w\.]+)<\s*(\w+)\s*:\s*(\w+)\s*>")
bitOpExprRE = re.compile(r"\)<\s*(\w+)\s*:\s*(\w+)\s*>")


def substBitOps(code, is_header=False):
    # first convert single-bit selectors to two-index form
    # i.e., <n> --> <n:n>
    code = bitOp1ArgRE.sub(r"<\1:\1>", code)
    # simple case: selector applied to ID (name)
    # i.e., foo<a:b> --> bits(foo, a, b)
    # For header files (class definitions), bitfield functions like CIMM8
    # need to be called with self.machInst as argument
    if is_header:
        code = bitOpWordRE.sub(r"bits(\1(self.machInst), \2, \3)", code)
    else:
        code = bitOpWordRE.sub(r"bits(\1, \2, \3)", code)
    # if selector is applied to expression (ending in ')'),
    # we need to search backward for matching '('
    match = bitOpExprRE.search(code)
    while match:
        exprEnd = match.start()
        here = exprEnd - 1
        nestLevel = 1
        while nestLevel > 0:
            if code[here] == "(":
                nestLevel -= 1
            elif code[here] == ")":
                nestLevel += 1
            here -= 1
            if here < 0:
                sys.exit("Didn't find '('!")
        exprStart = here + 1
        newExpr = r"bits({}, {}, {})".format(
            code[exprStart : exprEnd + 1],
            match.group(1),
            match.group(2),
        )
        code = code[:exprStart] + newExpr + code[match.end() :]
        match = bitOpExprRE.search(code)
    return code


#####################################################################
#
#                             Code Parser
#
# The remaining code is the support for automatically extracting
# instruction characteristics from pseudocode.
#
#####################################################################


# Force the argument to be a list.  Useful for flags, where a caller
# can specify a singleton flag or a list of flags.  Also usful for
# converting tuples to lists so they can be modified.
def makeList(arg):
    if isinstance(arg, list):
        return arg
    elif isinstance(arg, tuple):
        return list(arg)
    elif not arg:
        return []
    else:
        return [arg]


def makeFlagConstructor(flag_list):
    if len(flag_list) == 0:
        return ""
    # filter out repeated flags
    flag_list.sort()
    i = 1
    while i < len(flag_list):
        if flag_list[i] == flag_list[i - 1]:
            del flag_list[i]
        else:
            i += 1
    pre = "\n\tflags["
    post = "] = true;"
    code = pre + (post + pre).join(flag_list) + post
    return code


# Assume all instruction flags are of the form 'IsFoo'
instFlagRE = re.compile(r"Is.*")

# OpClass constants end in 'Op' except No_OpClass
opClassRE = re.compile(r".*Op|No_OpClass")


def _split_call_args(code, open_paren_idx):
    """Split the argument list whose '(' sits at open_paren_idx.

    Returns (args, end_idx), end_idx just past the closing ')'.
    Depth-counts (), [] and {}; argument lists in the vector
    snippets contain no string literals, so quotes are not tracked.
    Returns (None, None) on unbalanced input."""
    args = []
    depth = 0
    start = open_paren_idx + 1
    i = start
    while i < len(code):
        c = code[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                if args or code[start:i].strip():
                    args.append(code[start:i].strip())
                return args, i + 1
            depth -= 1
        elif c == "," and depth == 0:
            args.append(code[start:i].strip())
            start = i + 1
        i += 1
    return None, None


def _rewrite_vec_memory_ops(code):
    """Rewrite xc.read_memory / xc.write_memory in vector LSU
    snippets. A load becomes an (address, size) append -- the data
    itself moves in Phase C; a store additionally appends the data
    value. When the read sits in an assignment, the assignment
    target is dropped with it (the loaded value is a placeholder
    the phased body never consumes)."""
    import re

    for method, want, make in (
        (
            "read_memory",
            2,
            lambda a: f"eff_addrs.append({a[0]}); elem_sizes.append({a[1]})",
        ),
        (
            "write_memory",
            3,
            lambda a: (
                f"eff_addrs.append({a[0]}); elem_sizes.append({a[1]}); "
                f"store_data.append({a[2]})"
            ),
        ),
    ):
        out = []
        pos = 0
        pat = re.compile(r"xc\." + method + r"\(")
        while True:
            m = pat.search(code, pos)
            if not m:
                out.append(code[pos:])
                break
            args, end = _split_call_args(code, m.end() - 1)
            if args is None or len(args) != want:
                out.append(code[pos : m.end()])
                pos = m.end()
                continue
            start = m.start()
            if method == "read_memory":
                # Drop a simple `target = ` prefix on the same
                # statement segment, if present.
                seg_start = (
                    max(code.rfind("\n", 0, start), code.rfind(";", 0, start))
                    + 1
                )
                prefix = code[seg_start:start]
                m_assign = re.fullmatch(
                    r"(\s*)([\w\.]+)\s*=\s*", prefix
                )
                if m_assign:
                    indent, target = m_assign.group(1), m_assign.group(2)
                    out.append(code[pos:seg_start])
                    out.append(indent + make(args) + f"; {target} = 0")
                    pos = end
                    continue
            out.append(code[pos:start])
            out.append(make(args))
            pos = end
        code = "".join(out)
    return code


def _rewrite_xc_calls(code, is_memory):
    """Rewrite the remaining xc.* calls in a vector snippet.

    The historical regex rules accepted only single-word arguments,
    so any call with an expression argument -- an `i - 1` index, a
    computed sew, an extractor-call register selector -- survived
    into the generated body and raised NameError on xc. Arguments
    are split with _split_call_args instead, so expression forms
    rewrite identically to word forms."""
    import re

    # V-5 item 2: per-source scalar sourcing. The historical
    # rule mapped EVERY xc.get_int_reg/get_float_reg call to
    # operands.scalar_val, discarding the argument -- sound
    # only for bodies with a single scalar source. The
    # strided LSU bodies read two (base from rs1, stride
    # from rs2), so the phased compute used base as stride
    # (V-3 STOP-4). Pre-scan the body's locals: a name
    # defined as RS1(...) is the first scalar source, a
    # name defined as RS2(...) the second. The census is
    # closed (decoder.isa: every `rs1 =` is RS1(...) and
    # every `rs2 =` is RS2(...); the only other argument
    # shapes -- the OPMVX bodies' `vs1` local, literals,
    # computed indices in non-VEC formats -- keep the
    # legacy scalar_val mapping; STOP-2a: no guessing at
    # computed register indices).
    _rs1_locals = set()
    _rs2_locals = set()
    for _m in re.finditer(r"(\w+)\s*=\s*RS([12])\s*\(", code):
        (_rs1_locals if _m.group(2) == "1" else _rs2_locals).add(
            _m.group(1)
        )

    out = []
    pos = 0
    pat = re.compile(r"xc\.(\w+)\(")
    while True:
        m = pat.search(code, pos)
        if not m:
            out.append(code[pos:])
            break
        method = m.group(1)
        args, end = _split_call_args(code, m.end() - 1)
        repl = None
        if args is not None:
            if method == "get_vl" and not args:
                repl = "operands.vl"
            elif method == "get_vtype" and not args:
                repl = "operands.vtype"
            elif method in ("get_int_reg", "get_float_reg") and len(args) == 1:
                # The argument selects which scalar register;
                # the phased operands carry the value. Float
                # forms read the raw bits and convert in the
                # body. The second scalar source (rs2-shaped
                # arguments) reads operands.src_val_1 -- the
                # field the readers fill from the RS2 spec and
                # gen_sb_tables sources from od[1]; every other
                # shape keeps the historical scalar_val.
                _a = args[0].strip()
                if _a in _rs2_locals or _a.startswith("RS2("):
                    repl = "operands.src_val_1"
                else:
                    repl = "operands.scalar_val"
            elif method == "get_vreg" and args == ["0"]:
                repl = "operands.v0.value"
            elif method == "read_vec_element" and len(args) == 3:
                reg, idx, sew = args
                src = {
                    "0": "operands.v0",
                    "vs1": "operands.vec_src_0",
                    "vs2": "operands.vec_src_1",
                    "vs3": "operands.vec_src_0"
                    if is_memory
                    else "operands.vec_src_2",
                    # vd as a source is a read-modify-write read
                    # (the MAC accumulator); it maps to the third
                    # source slot (V-4b rule-8 correction: the
                    # historical first-source mapping collided
                    # with vs1, whose fill overwrote it).
                    "vd": "operands.vec_src_2",
                }.get(reg)
                if src is not None:
                    repl = f"{src}.get_element({idx}, {sew})"
            elif (
                method == "write_vec_element"
                and len(args) == 4
                and args[0] == "vd"
            ):
                _, idx, sew, val = args
                if is_memory:
                    # Load data lands in Phase C; the write is dropped.
                    repl = "None"
                else:
                    # VecBits.set_element's declared order is
                    # (i, val, sew), NOT the xc order (i, sew, val).
                    repl = f"result_vec.set_element({idx}, {val}, {sew})"
            elif (
                method in ("set_int_reg", "set_float_reg")
                and len(args) == 2
                and args[0] == "vd"
            ):
                repl = f"result_0 = {args[1]}"
        if repl is None:
            out.append(code[pos : m.end()])
            pos = m.end()
        else:
            out.append(code[pos : m.start()])
            out.append(repl)
            pos = end
    return "".join(out)


_XC_REG_PHANTOM = {
    "vs1": "Vs1",
    "vs2": "Vs2",
    "vs3": "Vs3",
    "rs1": "Rs1",
    "rs2": "Rs2",
}


def _vec_idiom_scan_lines(code):
    """Render xc-dialect vector operand usages in the fragment
    dialect the operand scanner understands, as scan-only lines:
    element reads are source reads, an element write is a Vd
    destination, scalar register reads are sources, and memory
    calls are Mem usages (read = load, write = store)."""
    import re

    lines = []
    for m in re.finditer(r"xc\.read_vec_element\(\s*(\w+)", code):
        name = _XC_REG_PHANTOM.get(m.group(1).lower())
        if name:
            lines.append(f"_scan = {name}[i]")
        elif m.group(1).lower() == "vd":
            lines.append("_scan = Vd[i]")
    for m in re.finditer(r"xc\.write_vec_element\(\s*(vd|Vd)\b", code):
        lines.append("Vd[i] = 0")
    for m in re.finditer(
        r"xc\.(?:get_int_reg|get_float_reg)\(\s*([A-Za-z_][\w\.]*)", code
    ):
        name = _XC_REG_PHANTOM.get(m.group(1).lower())
        if name:
            lines.append(f"_scan = {name}")
    # Scalar register writes are destinations: the vsetvl
    # family (VConfOp) writes rd only through
    # xc.set_int_reg(RD(...), ...), which the scanner
    # otherwise never sees -- without this rendering the
    # family declares no dest regs at all.
    # V-5c: the extract family (vmv.x.s / vcpop.m / vfirst.m /
    # vfmv.f.s) writes its scalar dest through a VD(...) local
    # (vd = VD(machInst); xc.set_int_reg(vd, ...)) -- the same
    # rendering, keyed on the local's definition; the float
    # form renders Fd.
    vd_locals = {
        m.group(1).lower()
        for m in re.finditer(r"(\w+)\s*=\s*VD\(", code)
    }
    for m in re.finditer(
        r"xc\.set_int_reg\(\s*([A-Za-z_][\w\.]*)", code
    ):
        if m.group(1).lower() == "rd" or \
                m.group(1).lower() in vd_locals:
            lines.append("Rd = 0")
    for m in re.finditer(
        r"xc\.set_float_reg\(\s*([A-Za-z_][\w\.]*)", code
    ):
        if m.group(1).lower() == "rd" or \
                m.group(1).lower() in vd_locals:
            lines.append("Fd = 0")
    # V-5d (item 9): the Cm_mv pair (cm.mvsa01 / cm.mva01s)
    # addresses its registers by number and by bits()
    # locals -- fixed a0/a1 and the RP1/RP2 field registers
    # -- which the scanner otherwise never sees, so the
    # pair declared no operands at all and the production
    # feed renamed/read/wrote nothing for it. Render those
    # shapes, gated on the pair's signature (locals from
    # bits 9:7 AND 4:2): a get of a fixed reg or a field
    # local is a source read of the named operand, a set
    # is its dest. (Ungated, cm.pop's set_int_reg(10, 0)
    # would sweep an a0 dest into a third class.)
    r1s_locals = {
        m.group(1).lower()
        for m in re.finditer(
            r"(\w+)\s*=\s*bits\(self\.machInst,\s*9,\s*7\)",
            code)
    }
    r2s_locals = {
        m.group(1).lower()
        for m in re.finditer(
            r"(\w+)\s*=\s*bits\(self\.machInst,\s*4,\s*2\)",
            code)
    }
    if r1s_locals and r2s_locals:
        for m in re.finditer(
            r"xc\.get_int_reg\(\s*(\d+|[A-Za-z_]\w*"
            r"(?:\s*\+\s*8)?)", code
        ):
            arg = re.sub(r"\s+", "", m.group(1))
            if arg == "10":
                lines.append("_scan = a0")
            elif arg == "11":
                lines.append("_scan = a1")
            elif arg.lower() in r1s_locals:
                lines.append("_scan = Rp1b")
            elif arg.lower().endswith("+8") and \
                    arg[:-2].lower() in r2s_locals:
                lines.append("_scan = Rp2")
        for m in re.finditer(
            r"xc\.set_int_reg\(\s*(\d+|[A-Za-z_]\w*"
            r"(?:\s*\+\s*8)?)", code
        ):
            arg = re.sub(r"\s+", "", m.group(1))
            if arg == "10":
                lines.append("a0 = 0")
            elif arg == "11":
                lines.append("a1 = 0")
            elif arg.lower() in r1s_locals:
                lines.append("Rp1b = 0")
            elif arg.lower().endswith("+8") and \
                    arg[:-2].lower() in r2s_locals:
                lines.append("Rp2 = 0")
    if "xc.read_memory(" in code:
        lines.append("_scan = Mem")
    if "xc.write_memory(" in code:
        lines.append("Mem = 0")
    return lines


def _transform_vector_code(code, category, vlen):
    """Transform vector instruction code block for pure compute().

    Replaces xc.* calls with VecBits get/set and operand references.
    The transformed code sets _result to the appropriate result dataclass.
    """
    import re

    is_memory = category in (
        "VEC_LSU_UNIT_STRIDE_LOAD",
        "VEC_LSU_UNIT_STRIDE_STORE",
        "VEC_LSU_STUB",
    )

    # Memory operations first: they rewrite whole assignments /
    # statements (an address append replaces the load entirely --
    # the data moves in Phase C), which the call-level pass below
    # cannot express. Presence of the calls, not just the category,
    # gates this: the Vle*/Vse* unit-stride bodies are categorized
    # VEC_ALU_VV by the parser but are memory bodies in substance.
    has_mem_ops = "xc.read_memory(" in code or "xc.write_memory(" in code
    if is_memory or has_mem_ops:
        code = _rewrite_vec_memory_ops(code)

    # Call-level rewrites with full expression arguments.
    code = _rewrite_xc_calls(code, is_memory)

    # Bodies read the mask bit as self.machInst.vm; the wrapper
    # carries no such attribute -- the operands do.
    code = re.sub(r"(?:self\.)?machInst\.vm\b", "operands.vm", code)

    # 14. Initialize result_vec unconditionally at the top: every
    # VV result construction reads it, and bodies reach it through
    # shapes a first-loop injection cannot cover (loop headers over
    # expressions, straight-line set_element calls, scalar-result
    # bodies that never write an element). Element writes pass sew
    # explicitly, so the stored default sew is inert.
    # V-5b (V5-R2 (a)): for VEC_ALU_VV the seed is the OLD vd
    # the Phase A reader filled, not zero - elements outside
    # the body's write set (tail, mask-inactive, unwritten
    # lanes) keep their architectural values, the monolithic
    # bodies' whole-register semantics. The other categories'
    # result constructions do not read result_vec (the LSU
    # lists carry their results), so their seed stays zero.
    if category == "VEC_ALU_VV":
        prologue = (
            f"result_vec = VecBits(operands.vd.value, {vlen}, 8)\n"
        )
    else:
        prologue = f"result_vec = VecBits(0, {vlen}, 8)\n"
    if is_memory or has_mem_ops:
        # The memory-op rewrites append to these lists and the
        # result construction below reads them.
        prologue += "eff_addrs = []\nelem_sizes = []\nstore_data = []\n"
    code = prologue + code

    # 15. Inject _result construction at the end
    # Determine the result class based on category
    if category == "VEC_ALU_VV":
        code += "\n_result = VecAluVVResult(vec_result=result_vec)"
    elif category == "VEC_ALU_VX":
        code += "\n_result = VecAluVXResult(vec_result=result_vec)"
    elif category == "VEC_MASK":
        code += "\n_result = VecMaskResult(vec_result=result_vec, int_result=result_0)"
    elif category == "VEC_WHOLE_REG_MOVE":
        code += "\n_result = VecWholeRegMoveResult(vec_result=result_vec)"
    elif category == "VEC_SCALAR_MOVE":
        code += "\n_result = VecScalarMoveResult(vec_result=result_vec)"
    elif category == "VEC_EXTRACT_TO_SCALAR":
        code += "\n_result = VecExtractToScalarResult(result_0=result_0)"
    elif category == "VEC_LSU_UNIT_STRIDE_LOAD":
        code += "\n_result = VecLsuUnitStrideLoadResult(eff_addrs=eff_addrs, elem_sizes=elem_sizes)"
    elif category == "VEC_LSU_UNIT_STRIDE_STORE":
        code += "\n_result = VecLsuUnitStrideStoreResult(eff_addrs=eff_addrs, elem_sizes=elem_sizes, store_data=store_data)"
    elif category == "VEC_LSU_STUB":
        code += "\n_result = VecLsuStubResult()"
    else:
        code += "\n_result = VecAluVVResult(vec_result=result_vec)"

    return code


class InstObjParams:
    def __init__(
        self, parser, mnem, class_name, base_class="", snippets={}, opt_args=[]
    ):
        self.mnemonic = mnem
        self.class_name = class_name
        self.base_class = base_class
        if not isinstance(snippets, dict):
            snippets = {"code": snippets}
        if "code" in snippets:
            # Thread the parser's VLEN through the body's own VLEN
            # spellings at intake: both generated forms (phased
            # compute() and monolithic execute()) derive from this
            # one stored snippet, and the static backend in turn
            # translates the generated header, so one substitution
            # here covers every downstream form. Exactly two shapes
            # are rewritten, both VLEN by construction: a body local
            # named `vlen`, and get_vlmax's second argument (the
            # helper's vlen parameter, per riscv/runtime.py). At
            # the config value the replacement text equals the
            # original, byte-for-byte.
            snippets = dict(snippets)
            code = snippets["code"]
            import re as _re  # this __init__ imports re locally below
            code, n1 = _re.subn(
                r"\bvlen\s*=\s*\d+", f"vlen = {parser.vlen}", code
            )
            code, n2 = _re.subn(
                r"get_vlmax\(([^,()]+?),\s*\d+\)",
                lambda m: f"get_vlmax({m.group(1)}, {parser.vlen})",
                code,
            )
            snippets["code"] = code
            parser.vlen_subst_count += n1 + n2
        compositeCode = " ".join(list(map(str, snippets.values())))
        self.snippets = snippets
        # Default post-code for compute() result modification
        self.phased_post_code = ""

        # The operand scanner reads the gem5 fragment dialect
        # (Vd[...] = ..., Vs2 reads, Mem). Vector snippets written
        # in the xc dialect are invisible to it, so their register
        # specs, Mem usage, and everything derived from them
        # (category, opClass, flags) came out empty. When a snippet
        # uses the xc vector idioms, append scan-only renderings of
        # those usages; the emitted code is unchanged.
        scan_code = compositeCode
        if (
            "xc.read_vec_element(" in scan_code
            or "xc.write_vec_element(" in scan_code
            or "xc.get_int_reg(" in scan_code
            or "xc.set_int_reg(" in scan_code
        ):
            scan_code += "\n" + "\n".join(
                _vec_idiom_scan_lines(scan_code)
            )

        self.operands = OperandList(parser, scan_code)

        self.srcRegIdxPadding = 0
        self.destRegIdxPadding = 0

        # The header of the constructor declares the variables to be used
        # in the body of the constructor.
        header = ""

        self.constructor = header + self.operands.concatAttrStrings(
            "constructor"
        )

        self.flags = self.operands.concatAttrLists("flags")

        self.op_class = None

        # Optional arguments are assumed to be either StaticInst flags
        # or an OpClass value.  To avoid having to import a complete
        # list of these values to match against, we do it ad-hoc
        # with regexps.
        for oa in opt_args:
            if instFlagRE.match(oa):
                self.flags.append(oa)
            elif opClassRE.match(oa):
                self.op_class = oa
            else:
                error(
                    'InstObjParams: optional arg "%s" not recognized '
                    "as StaticInst::Flag or OpClass." % oa
                )

        # Determine instruction category from flags and base_class
        # Must be after opt_args processing so IsBranch, IsJump etc. are in flags
        self.category = self._determine_category(
            self.flags,
            self.base_class,
            self.operands.numSrcRegs,
            self.operands.numDestRegs,
            self.operands,
        )

        # Make a basic guess on the operand class if not set.
        # These are good enough for most cases.
        if not self.op_class:
            if "IsStore" in self.flags:
                # The order matters here: 'IsFloating' and 'IsInteger' are
                # usually set in FP instructions because of the base
                # register
                if "IsFloating" in self.flags:
                    self.op_class = "FloatMemWriteOp"
                else:
                    self.op_class = "MemWriteOp"
            elif "IsLoad" in self.flags or "IsPrefetch" in self.flags:
                # The order matters here: 'IsFloating' and 'IsInteger' are
                # usually set in FP instructions because of the base
                # register
                if "IsFloating" in self.flags:
                    self.op_class = "FloatMemReadOp"
                else:
                    self.op_class = "MemReadOp"
            elif "IsFloating" in self.flags:
                self.op_class = "FloatAddOp"
            elif "IsVector" in self.flags:
                self.op_class = "SimdAddOp"
            elif "IsMatrix" in self.flags:
                self.op_class = "MatrixOp"
            elif "IsBranch" in self.flags:
                # ADR 0031: Conditional branches get their own opClass
                self.op_class = "CondBranchOp"
            elif "IsJump" in self.flags:
                # ADR 0031: Direct/indirect jumps get their own opClass
                self.op_class = "DirectBranchOp"
            else:
                self.op_class = "IntAluOp"

        # add flag initialization to contructor here to include
        # any flags added via opt_args
        self.constructor += makeFlagConstructor(self.flags)

        # Generate Python flag assignments for Python backend
        # These are used in templates like BasicDeclare
        if self.flags:
            flag_lines = [
                f"        self.{flag} = True" for flag in sorted(set(self.flags))
            ]
            self.python_flags = "\n".join(flag_lines)
        else:
            self.python_flags = ""

        # Generate opClass, numSrcRegs, numDestRegs, srcRegSpecs, destRegSpecs
        # These are needed by the O3 pipeline for FU selection, rename, etc.
        self.op_class_attr = f"        self.opClass = '{self.op_class}'"
        self.num_src_regs_attr = f"        self.numSrcRegs = {self.operands.numSrcRegs}"
        self.num_dest_regs_attr = (
            f"        self.numDestRegs = {self.operands.numDestRegs}"
        )

        # Collect register spec strings for source and dest register operands
        src_specs = [
            op.reg_spec
            for op in self.operands.items
            if op.is_src and op.isReg()
        ]
        dest_specs = [
            op.reg_spec
            for op in self.operands.items
            if op.is_dest and op.isReg()
        ]
        self.src_reg_specs_attr = f"        self.srcRegSpecs = {src_specs!r}"
        self.dest_reg_specs_attr = f"        self.destRegSpecs = {dest_specs!r}"

        # Category attribute for phased execution
        self.category_attr = f"        self.category = '{self.category}'"

        # Generate phased read/write code for compute() method
        self.phased_op_rd = self.operands.concatPhasedReadStrings()
        self.phased_op_wb = self.operands.concatPhasedWriteStrings()

        # Result dataclass class name for phased execution
        self.result_class = self._get_result_class(
            self.category, self.operands
        )
        self.result_class_attr = f"    result_class = '{self.result_class}'"

        # Generate phased_code: a version of the code snippet with xc references
        # replaced so compute() is pure (no xc dependency)
        if "code" in self.snippets:
            phased_code = self.snippets["code"]
            # Replace xc.isa.rv_type with self.machInst.rv_type
            # so rvSelect() works without xc in compute()
            import re

            phased_code = re.sub(
                r"xc\.isa\.rv_type", "self.machInst.rv_type", phased_code
            )

            # Vector instruction transformation: replace xc.* calls with
            # VecBits get/set and operand references for pure compute()
            if self.category and self.category.startswith("VEC_"):
                # Dedent first so _transform_vector_code appends match indent
                import textwrap as _tw

                phased_code = _tw.dedent(phased_code)
                phased_code = _transform_vector_code(
                    phased_code, self.category, parser.vlen
                )
                # Set phased_post_code to return _result (set by transformed code)
                self.phased_post_code = "\n        return _result\n"

            self.snippets["phased_code"] = phased_code

        # Store metadata in parser for per-field decoder generation
        parser.inst_meta_map[class_name] = {
            "opClass": self.op_class,
            "numSrcRegs": self.operands.numSrcRegs,
            "numDestRegs": self.operands.numDestRegs,
            "srcRegSpecs": src_specs,
            "destRegSpecs": dest_specs,
            # Branch flags for per-field flag decoders (Phase 2b)
            "branchFlags": {
                "IsBranch": "IsBranch" in self.flags,
                "IsCall": "IsCall" in self.flags,
                "IsReturn": "IsReturn" in self.flags,
                "IsCondControl": "IsCondControl" in self.flags,
                "IsUncondControl": "IsUncondControl" in self.flags,
                "IsDirectControl": "IsDirectControl" in self.flags,
                "IsIndirectControl": "IsIndirectControl" in self.flags,
            },
        }
        parser.static_insts.append(
            {
                "class_name": class_name,
                "mnemonic": self.mnemonic,
                "category": self.category,
                "flags": sorted(set(self.flags)),
                "result_class": self.result_class,
                "phased_code": self.snippets.get("phased_code", ""),
                "phased_op_rd": self.phased_op_rd,
                "phased_op_wb": self.phased_op_wb,
            }
        )

        # if 'IsFloating' is set, add call to the FP enable check
        # function (which should be provided by isa_desc via a declare)
        # if 'IsVector' is set, add call to the Vector enable check
        # function (which should be provided by isa_desc via a declare)
        if "IsFloating" in self.flags:
            self.fp_enable_check = "fault = checkFpEnableFault(xc);"
        else:
            self.fp_enable_check = ""

    @staticmethod
    def _determine_category(
        flags, base_class, num_src_regs=0, num_dest_regs=0, operands=None
    ):
        """Determine instruction category from flags, base class, and operand counts.

        This maps instruction format/flag combinations to category strings
        that are used by the phased execution dispatcher.

        FP categories are classified by (src-count, src-reg-class,
        dst-reg-class) per O3_Execution_Spec §4.1: feq/flt/fle →
        FPU_COMPARE (2 float src, 1 int dst); fclass/fmv.x.*/fcvt.w.*/
        fcvt.l.* → FPU_FLOAT_TO_INT (1 float src, 1 int dst);
        fmv.*.x/fcvt.*.w|l → FPU_INT_TO_FLOAT (1 int src, 1 float dst);
        fli → FPU_FLI (0 srcs, 1 float dst).
        """
        flags_set = set(flags)

        # System instructions (ECALL, EBREAK, MRET, SRET, etc.)
        if "IsSyscall" in flags_set:
            return "SYSTEM_PRIV"

        # CSR instructions
        if base_class == "CSROp":
            return "CSR"

        # VSETVL instructions (VConfOp format)
        if base_class == "VConfOp":
            return "SYSTEM_VSETVL"

        # Atomic/LR/SC instructions
        if base_class == "AtomicMemOp":
            return "LSU_ATOMIC"
        if base_class == "LoadReserved":
            return "LSU_LR_SC"
        if base_class == "StoreCond":
            return "LSU_LR_SC"

        # Pseudo-instructions (gem5 m5ops — no-op in Python backend)
        if base_class == "PseudoOp":
            return "PSEUDO_OP"

        # ZCMP multi-register move (cm.mva01s, cm.mvsa01)
        if base_class == "CmMvOp":
            return "ZCMP_MV"

        # ZCMP push/pop multi-register operations (complex, impure)
        if base_class == "Instruction" and "IsInteger" in flags_set:
            return "ZCMP_STACK"

        # Fence instructions — detect by barrier flags or FenceOp format
        # FenceOp uses 'ImmOp<...>' as base_class, so check flags instead
        if "IsReadBarrier" in flags_set or "IsWriteBarrier" in flags_set:
            return "SYSTEM_FENCE"

        # Fence.I instruction — detected by ImmOp base + IsSquashAfter (no IsReturn/IsSyscall)
        if "ImmOp" in base_class and "IsSquashAfter" in flags_set:
            return "SYSTEM_FENCE_I"

        # Non-speculative system-like instructions (fence_i, sfence, hfence, etc.)
        # These have IsNonSpeculative + IsSerializeAfter and are NOT regular ALU
        if "IsNonSpeculative" in flags_set and "IsSerializeAfter" in flags_set:
            # Even if IsInteger is set (e.g., hfence_gvma), these are system ops
            return "SYSTEM_PRIV"

        # Vector instructions
        if "IsVector" in flags_set:
            if "IsLoad" in flags_set:
                return "VEC_LSU_UNIT_STRIDE_LOAD"
            if "IsStore" in flags_set:
                return "VEC_LSU_UNIT_STRIDE_STORE"
            # V-5c: a vector instruction whose single declared
            # dest is a SCALAR register (the extract family:
            # vmv.x.s / vcpop.m / vfirst.m / vfmv.f.s, whose
            # bodies write rd/fd through xc.set_int_reg /
            # set_float_reg) belongs to the extract category -
            # its result is a scalar the VV result shape drops.
            if operands is not None:
                dests = [
                    op for op in operands.items
                    if op.is_dest and op.isReg()
                ]
                if len(dests) == 1 and getattr(
                    dests[0], "reg_class", ""
                ) != "vecRegClass":
                    return "VEC_EXTRACT_TO_SCALAR"
            return "VEC_ALU_VV"

        # Memory instructions — check IsStore before IsLoad since some
        # float stores have both flags (e.g., FSD has IsLoad + IsStore)
        if "IsStore" in flags_set:
            if "IsFloating" in flags_set:
                return "LSU_FLOAT_STORE"
            return "LSU_INT_STORE"
        if "IsLoad" in flags_set:
            if "IsFloating" in flags_set:
                return "LSU_FLOAT_LOAD"
            return "LSU_INT_LOAD"

        # Branch instructions (IsBranch or IsCondControl for compressed)
        if "IsBranch" in flags_set or "IsCondControl" in flags_set:
            return "BRANCH"

        # Jump instructions (IsJump or IsUncondControl for compressed)
        if "IsJump" in flags_set or "IsUncondControl" in flags_set:
            # Distinguish JAL (direct, has link) from JALR (indirect, has link)
            # from C.J (direct, no link) from C.JR (indirect, no link)
            if num_dest_regs > 0:
                if "IsIndirectControl" in flags_set:
                    return "JUMP_JALR"
                return "JUMP_JAL"
            if num_src_regs > 0:
                return "JUMP_CJR"
            return "JUMP_CJ"

        # Floating point instructions — classify by (src-count,
        # src-reg-class, dst-reg-class) so the fine-grained FPU
        # categories in O3_Execution_Spec §4.1 become live.
        if "IsFloating" in flags_set:
            # Gather per-operand register classes from the operand list.
            # Each Operand carries reg_class as a class attr ("floatRegClass"
            # for FloatRegOp, "intRegClass" for IntReg).
            src_classes = []
            dst_classes = []
            if operands is not None:
                for op in operands.items:
                    if op.isReg():
                        rc = getattr(op, "reg_class", "")
                        if op.is_src:
                            src_classes.append(rc)
                        if op.is_dest:
                            dst_classes.append(rc)
            src_all_float = all(rc == "floatRegClass" for rc in src_classes)
            dst_all_float = all(rc == "floatRegClass" for rc in dst_classes)

            if num_src_regs == 0:
                # No src regs (e.g., FLI immediate-load) → FPU_FLI
                return "FPU_FLI"
            if num_src_regs >= 3:
                return "FPU_FMA"
            if num_src_regs == 2:
                if dst_all_float:
                    return "FPU_RR"
                # 2 float src, 1 int dst (feq/flt/fle)
                return "FPU_COMPARE"
            # num_src_regs == 1
            if src_all_float:
                if dst_all_float:
                    return "FPU_RI"
                # 1 float src, 1 int dst (fclass/fmv.x.*/fcvt.w.*/fcvt.l.*)
                return "FPU_FLOAT_TO_INT"
            # 1 int src, 1 float dst (fmv.*.x/fcvt.*.w|l)
            return "FPU_INT_TO_FLOAT"

        # Integer ALU — distinguish RR vs RI by src reg count and base_class
        # ImmOp base_class indicates immediate (RI) instructions
        if "ImmOp" in base_class:
            # LUI/AUIPC have no src regs (just imm)
            if num_src_regs == 0:
                return "LUI_AUIPC"
            return "INT_ALU_RI"

        # CompRegOp with < 2 src regs (e.g., C_MV) — not compatible with INT_ALU_RR
        if "CompRegOp" in base_class and num_src_regs < 2:
            return "INT_ALU_CM_MV"

        # Default: INT_ALU_RR for register-register operations
        return "INT_ALU_RR"

    @staticmethod
    def _get_result_class(category, operands):
        """Map category to result dataclass class name."""
        category_to_result = {
            "INT_ALU_RR": "IntAluRRResult",
            "INT_ALU_RI": "IntAluRIResult",
            "INT_ALU_CM_MV": "IntAluRRResult",
            "LSU_INT_LOAD": "LsuEaResult",
            "LSU_INT_STORE": "LsuStoreComputeResult",
            "LSU_FLOAT_LOAD": "LsuEaResult",
            "LSU_FLOAT_STORE": "LsuStoreComputeResult",
            "LSU_ATOMIC": "LsuAtomicResult",
            "LSU_LR_SC": "LsuLrScResult",
            "LSU_CBO": "LsuEaResult",
            "LSU_PREFETCH": "LsuEaResult",
            "LSU_CM_PUSH_POP_RET": "LsuEaResult",
            "FPU_RR": "FpuRRResult",
            "FPU_RI": "FpuRIResult",
            "FPU_FMA": "FpuFMAResult",
            "FPU_COMPARE": "FpuCompareResult",
            "FPU_FLOAT_TO_INT": "FpuFloatToIntResult",
            "FPU_INT_TO_FLOAT": "FpuIntToFloatResult",
            "FPU_FLI": "FpuFliResult",
            "BRANCH": "BranchResult",
            "JUMP_JAL": "JumpJalResult",
            "JUMP_JALR": "JumpJalrResult",
            "JUMP_CJ": "JumpCJResult",
            "JUMP_CJR": "JumpCJRResult",
            "CSR": "CsrResult",
            "SYSTEM_PRIV": "SystemPrivResult",
            "SYSTEM_FENCE": "SystemFenceResult",
            "SYSTEM_FENCE_I": "SystemFenceIResult",
            "SYSTEM_VSETVL": "SystemVsetvlResult",
            "ZCMP_STACK": "LsuCmPushPopRetResult",
            "ZCMP_MV": "IntAluCmMVSAResult",
            "PSEUDO_OP": "IntAluRRResult",
            "VEC_MASK": "VecMaskResult",
            "VEC_WHOLE_REG_MOVE": "VecWholeRegMoveResult",
            "VEC_SCALAR_MOVE": "VecScalarMoveResult",
            "VEC_EXTRACT_TO_SCALAR": "VecExtractToScalarResult",
            "VEC_LSU_STUB": "VecLsuStubResult",
            "VEC_ALU_VV": "VecAluVVResult",
            "VEC_ALU_VX": "VecAluVXResult",
            "VEC_LSU_UNIT_STRIDE_LOAD": "LsuEaResult",
            "VEC_LSU_UNIT_STRIDE_STORE": "LsuEaResult",
        }
        return category_to_result.get(category, "IntAluRRResult")

    def padSrcRegIdx(self, padding):
        self.srcRegIdxPadding = padding

    def padDestRegIdx(self, padding):
        self.destRegIdxPadding = padding


#######################
#
# ISA Parser
#   parses ISA DSL and emits C++ headers and source
#


class ISAParser(Grammar):
    def __init__(self, output_dir, decoder_name="Decoder", verbose=False,
                 vlen=None):
        super().__init__()
        # ISA configuration (step-1 socket): the vector length the
        # generated artifacts are emitted for. None reads the config
        # of record (riscv/isa_config.py); gen_riscv.py passes it
        # explicitly. VLEN-derived spellings in instruction bodies
        # are threaded from this value at snippet intake (see
        # InstObjParams) and in the vector transform's prologue.
        if vlen is None:
            try:
                from riscv.isa_config import VLEN as vlen
            except ImportError:
                from pyisa.riscv.isa_config import VLEN as vlen
        self.vlen = vlen
        # Count of VLEN spellings threaded at snippet intake; the
        # regeneration record checks it against the .isa census.
        self.vlen_subst_count = 0
        self.lex_kwargs["reflags"] = int(re.MULTILINE)
        self.output_dir = output_dir
        self.verbose = verbose
        self.yacc_kwargs["debug"] = self.verbose
        self.yacc_kwargs["write_tables"] = False

        self.filename = None  # for output file watermarking/scaremongering

        # variable to hold templates
        self.templateMap = {}

        # variable to hold operands
        self.operandNameMap = {}

        # Regular expressions for working with operands
        self._operandsRE = None
        self._operandsWithExtRE = None

        # This dictionary maps format name strings to Format objects.
        self.formatMap = {}

        # Track open files and, if applicable, how many chunks it has been
        # split into so far.
        self.files = {}
        self.splits = {}

        # isa_name / namespace identifier from namespace declaration.
        # before the namespace declaration, None.
        self.isa_name = None
        self.namespace = None

        # decoder_name is class name for cpu decoder.
        self.decoder_name = decoder_name

        # The format stack.
        self.formatStack = Stack(NoFormat())

        # Track bitfield names for dynamic substitution
        self.bitfield_names = set()

        # The default case stack.
        self.defaultStack = Stack(None)

        # Stack that tracks current file and line number.  Each
        # element is a tuple (filename, lineno) that records the
        # *current* filename and the line number in the *previous*
        # file where it was included.
        self.fileNameStack = Stack()

        symbols = ("makeList", "re")
        self.exportContext = {s: eval(s) for s in symbols}

        def _indent_snippet(text, prefix):
            if not text:
                return text
            return textwrap.indent(textwrap.dedent(text), prefix)

        self.exportContext["indent_snippet"] = _indent_snippet
        self.exportContext.update(
            {
                "overrideInOperand": overrideInOperand,
                "IntRegOp": IntRegOperandDesc,
                "FloatRegOp": FloatRegOperandDesc,
                "CCRegOp": CCRegOperandDesc,
                "VecElemOp": VecElemOperandDesc,
                "VecRegOp": VecRegOperandDesc,
                "VecPredRegOp": VecPredRegOperandDesc,
                "MatRegOp": MatRegOperandDesc,
                "ControlRegOp": ControlRegOperandDesc,
                "MemOp": MemOperandDesc,
                "PCStateOp": PCStateOperandDesc,
            }
        )

        self.maxMiscDestRegs = 0

        # Map instruction class_name -> metadata dict for per-field decoder
        # generation. Populated by InstObjParams.__init__().
        self.inst_meta_map = {}

        # Static-backend state (pyisa_parser/static_backend.py): bitfield
        # definitions for extractor emission, per-instruction records,
        # and the raw top-level decode body for the class-tag transform.
        self.bitfield_defs = {}
        self.bitfield_members = {}
        self.static_insts = []
        self.raw_decode_body = None

    def operandsRE(self):
        if not self._operandsRE:
            self.buildOperandREs()
        return self._operandsRE

    def operandsWithExtRE(self):
        if not self._operandsWithExtRE:
            self.buildOperandREs()
        return self._operandsWithExtRE

    def __getitem__(self, i):  # Allow object (self) to be
        return getattr(self, i)  # passed to %-substitutions

    # Change the file suffix of a base filename:
    #   (e.g.) decoder.cc -> decoder-g.cc.inc for 'global' outputs
    def suffixize(self, s, sec):
        extn = re.compile(r"(\.[^\.]+)$")  # isolate extension
        if self.namespace:
            return extn.sub(r"-ns\1.inc", s)  # insert some text on either side
        else:
            return extn.sub(r"-g\1.inc", s)

    # Get the file object for emitting code into the specified section
    # (header, decoder, exec, decode_block).
    def get_file(self, section):
        # Python backend: emit three modules (header/decoder/exec).
        # We keep "decode_block" in the decoder module.
        if section == "header":
            filename = "isa_header.py"
        elif section in ("decoder", "decode_block"):
            filename = "decoder.py"
        elif section == "exec":
            filename = "exec.py"
        else:
            raise KeyError(section)
        try:
            return self.files[filename]
        except KeyError:
            pass

        f = self.open(filename)
        self.files[filename] = f
        if filename == "decoder.py":
            f.write(
                "from pyisa.riscv.runtime import (\n"
                "    RiscvISA,\n"
                "    Instruction, Fault, IllegalInstFault, BreakpointFault,\n"
                "    VTYPE, get_vflmul, get_sew, get_sew_from_vtype, get_vlmax, get_new_vtype, get_new_vl,\n"
                "    elem_mask, read_vec_element, write_vec_element,\n"
                "    bits_to_float, float_to_bits,\n"
                "    bits_to_float32, float32_to_bits, bits_to_float64, float64_to_bits,\n"
                "    bits_to_float16, float16_to_bits,\n"
                ")\n"
            )
            f.write("from .isa_header import *\n\n")
        if filename == "isa_header.py":
            f.write(
                "from pyisa.riscv.runtime import (\n"
                "    RiscvISA,\n"
                "    Instruction, bits, sext, rvSext, rvSelect,\n"
                "    signed_byte, signed_half, signed_word, signed_dword,\n"
                "    unsigned_byte, unsigned_half, unsigned_word, unsigned_dword,\n"
                "    StackPointerReg, ReturnAddrReg, A0Reg, A1Reg,\n"
                "    IllegalInstFault, BreakpointFault, NoFault, warn,\n"
                "    updateFPUStatus,\n"
                "    VTYPE, get_vflmul, get_sew, get_sew_from_vtype, get_vlmax, get_new_vtype, get_new_vl,\n"
                "    elem_mask, read_vec_element, write_vec_element,\n"
                "    bits_to_float, float_to_bits,\n"
                "    bits_to_float32, float32_to_bits, bits_to_float64, float64_to_bits,\n"
                "    bits_to_float16, float16_to_bits,\n"
                "    f_to_int_rtz, f_to_int_rm, effective_rm, float_to_bits_cvt, int_to_float_cvt,\n"
                "    # Bit manipulation functions (Zbb)\n"
                "    clz32, clz64, ctz32, ctz64, popCount,\n"
                "    # Multiply/division/remainder functions (M extension)\n"
                "    div, divu, rem, remu,\n"
                "    mulh, mulhu, mulhsu,\n"
                "    # Crypto functions (Zkn, Zks)\n"
                "    _rvk_emu_zip_32, _rvk_emu_unzip_32,\n"
                "    _rvk_emu_sha256sum0, _rvk_emu_sha256sum1,\n"
                "    _rvk_emu_sha256sig0, _rvk_emu_sha256sig1,\n"
                "    _rvk_emu_sha512sum0, _rvk_emu_sha512sum1,\n"
                "    _rvk_emu_sha512sig0, _rvk_emu_sha512sig1,\n"
                "    _rvk_emu_sha512sum0r, _rvk_emu_sha512sum1r,\n"
                "    f16, f32, f64,\n"
                "    f16_add, f16_div, f16_max, f16_min, f16_minm, f16_maxm, f16_roundToInt, f16_mul, f16_mulAdd, f16_mulSub,\n"
                "    f16_nmAdd, f16_nmSub, f16_sqrt, f16_sub,\n"
                "    f32_add, f32_div, f32_max, f32_min, f32_minm, f32_maxm, f32_roundToInt, f32_mul, f32_mulAdd, f32_mulSub,\n"
                "    f32_nmAdd, f32_nmSub, f32_sqrt, f32_sub,\n"
                "    f64_add, f64_div, f64_max, f64_min, f64_minm, f64_maxm, f64_roundToInt, f64_mul, f64_mulAdd, f64_mulSub,\n"
                "    f64_nmAdd, f64_nmSub, f64_sqrt, f64_sub,\n"
                "    _rvk_emu_sha512sig0l, _rvk_emu_sha512sig1l,\n"
                "    _rvk_emu_sha512sig0h, _rvk_emu_sha512sig1h,\n"
                "    _rvk_emu_sm3p0, _rvk_emu_sm3p1,\n"
                "    _rvk_emu_sm4ed, _rvk_emu_sm4ks,\n"
                "    _rvk_emu_aes64im, _rvk_emu_aes64ks1i, _rvk_emu_aes64ks2,\n"
                "    _rvk_emu_aes64es, _rvk_emu_aes64esm,\n"
                "    _rvk_emu_aes64ds, _rvk_emu_aes64dsm,\n"
                "    _rvk_emu_aes32esi, _rvk_emu_aes32esmi,\n"
                "    _rvk_emu_aes32dsi, _rvk_emu_aes32dsmi,\n"
                "    _rvk_emu_grev_32, _rvk_emu_grev_64,\n"
                "    _rvk_emu_brev8_32, _rvk_emu_brev8_64,\n"
                "    _rvk_emu_xperm4_32, _rvk_emu_xperm4_64,\n"
                "    _rvk_emu_xperm8_32, _rvk_emu_xperm8_64,\n"
                ")\n"
                "from pyisa.riscv.phase_dataclasses import (\n"
                "    IntAluRRResult, IntAluRIResult, LuiAuipcResult, IntAluCmMVSAResult,\n"
                "    LsuEaResult, LsuStoreComputeResult, LsuIntLoadResult, LsuIntStoreResult,\n"
                "    LsuFloatLoadResult, LsuFloatStoreResult, LsuAtomicResult,\n"
                "    LsuLrScResult, LsuCboResult, LsuPrefetchResult, LsuCmPushPopRetResult,\n"
                "    FpuRRResult, FpuRIResult, FpuFMAResult, FpuCompareResult,\n"
                "    FpuFloatToIntResult, FpuIntToFloatResult,\n"
                "    FpuFliResult,\n"
                "    BranchResult, JumpJalResult, JumpJalrResult,\n"
                "    JumpCJResult, JumpCJRResult, JumpCmJaltResult,\n"
                "    CsrResult, SystemPrivResult, SystemFenceResult,\n"
                "    SystemFenceIResult, SystemVsetvlResult,\n"
                "    VecAluVVResult, VecAluVXResult, VecBits, VecMaskResult,\n"
                "    VecWholeRegMoveResult, VecScalarMoveResult,\n"
                "    VecExtractToScalarResult, VecLsuStubResult,\n"
                "    VecLsuUnitStrideLoadResult, VecLsuUnitStrideStoreResult,\n"
                ")\n\n"
            )
        return f

    # Weave together the parts of the different output sections by
    # #include'ing them into some very short top-level .cc/.hh files.
    # These small files make it much clearer how this tool works, since
    # you directly see the chunks emitted as files that are #include'd.
    def write_top_level_files(self):
        # Python backend: create an import-friendly package initializer.
        with self.open("__init__.py", bare=True) as f:
            f.write(
                "# Auto-generated by pyisa_parser. DO NOT EDIT.\n"
                "from .decoder import Decoder\n"
            )

    scaremonger_template = """# DO NOT EDIT
# This file was automatically generated from an ISA description:
#   %(filename)s

"""

    #####################################################################
    #
    #                                Lexer
    #
    # The PLY lexer module takes two things as input:
    # - A list of token names (the string list 'tokens')
    # - A regular expression describing a match for each token.  The
    #   regexp for token FOO can be provided in two ways:
    #   - as a string variable named t_FOO
    #   - as the doc string for a function named t_FOO.  In this case,
    #     the function is also executed, allowing an action to be
    #     associated with each token match.
    #
    #####################################################################

    # Reserved words.  These are listed separately as they are matched
    # using the same regexp as generic IDs, but distinguished in the
    # t_ID() function.  The PLY documentation suggests this approach.
    reserved = (
        "BITFIELD",
        "DECODE",
        "DECODER",
        "DEFAULT",
        "DEF",
        "EXEC",
        "FORMAT",
        "HEADER",
        "LET",
        "NAMESPACE",
        "OPERAND_TYPES",
        "OPERANDS",
        "OUTPUT",
        "SIGNED",
        "SPLIT",
        "TEMPLATE",
    )

    # List of tokens.  The lex module requires this.
    tokens = reserved + (
        # identifier
        "ID",
        # integer literal
        "INTLIT",
        # string literal
        "STRLIT",
        # code literal
        "CODELIT",
        # ( ) [ ] { } < > , ; . : :: *
        "LPAREN",
        "RPAREN",
        "LBRACKET",
        "RBRACKET",
        "LBRACE",
        "RBRACE",
        "LESS",
        "GREATER",
        "EQUALS",
        "COMMA",
        "SEMI",
        "DOT",
        "COLON",
        "DBLCOLON",
        "ASTERISK",
        # C preprocessor directives
        "CPPDIRECTIVE",
        # The following are matched but never returned. commented out to
        # suppress PLY warning
        # newfile directive
        #    'NEWFILE',
        # endfile directive
        #    'ENDFILE'
    )

    # Regular expressions for token matching
    t_LPAREN = r"\("
    t_RPAREN = r"\)"
    t_LBRACKET = r"\["
    t_RBRACKET = r"\]"
    t_LBRACE = r"\{"
    t_RBRACE = r"\}"
    t_LESS = r"\<"
    t_GREATER = r"\>"
    t_EQUALS = r"="
    t_COMMA = r","
    t_SEMI = r";"
    t_DOT = r"\."
    t_COLON = r":"
    t_DBLCOLON = r"::"
    t_ASTERISK = r"\*"

    # Identifiers and reserved words
    reserved_map = {}
    for r in reserved:
        reserved_map[r.lower()] = r

    def t_ID(self, t):
        r"[A-Za-z_]\w*"
        t.type = self.reserved_map.get(t.value, "ID")
        return t

    # Integer literal
    def t_INTLIT(self, t):
        r"-?(0x[\da-fA-F]+)|\d+"
        try:
            t.value = int(t.value, 0)
        except ValueError:
            error(t.lexer.lineno, f'Integer value "{t.value}" too large')
            t.value = 0
        return t

    # String literal.  Note that these use only single quotes, and
    # can span multiple lines.
    def t_STRLIT(self, t):
        r"'([^'])+'"
        # strip off quotes
        t.value = t.value[1:-1]
        t.lexer.lineno += t.value.count("\n")
        return t

    # "Code literal"... like a string literal, but delimiters are
    # '{{' and '}}' so they get formatted nicely under emacs c-mode
    def t_CODELIT(self, t):
        r"\{\{([^\}]|}(?!\}))+\}\}"
        # strip off {{ & }}
        t.value = t.value[2:-2]
        t.lexer.lineno += t.value.count("\n")
        return t

    def t_CPPDIRECTIVE(self, t):
        r"\#[^\#][^\n]*\n"
        t.lexer.lineno += t.value.count("\n")
        return t

    def t_NEWFILE(self, t):
        r'\#\#newfile\s+"[^"\n]*"\n'
        self.fileNameStack.push(t.lexer.lineno)
        t.lexer.lineno = LineTracker(t.value[11:-2])

    def t_ENDFILE(self, t):
        r"\#\#endfile\n"
        t.lexer.lineno = self.fileNameStack.pop()

    #
    # The functions t_NEWLINE, t_ignore, and t_error are
    # special for the lex module.
    #

    # Newlines
    def t_NEWLINE(self, t):
        r"\n+"
        t.lexer.lineno += t.value.count("\n")

    # Comments
    def t_comment(self, t):
        r"//[^\n]*\n"

    # Completely ignored characters
    t_ignore = " \t\x0c"

    # Error handler
    def t_error(self, t):
        error(t.lexer.lineno, f"illegal character '{t.value[0]}'")
        t.skip(1)

    #####################################################################
    #
    #                                Parser
    #
    # Every function whose name starts with 'p_' defines a grammar
    # rule.  The rule is encoded in the function's doc string, while
    # the function body provides the action taken when the rule is
    # matched.  The argument to each function is a list of the values
    # of the rule's symbols: t[0] for the LHS, and t[1..n] for the
    # symbols on the RHS.  For tokens, the value is copied from the
    # t.value attribute provided by the lexer.  For non-terminals, the
    # value is assigned by the producing rule; i.e., the job of the
    # grammar rule function is to set the value for the non-terminal
    # on the LHS (by assigning to t[0]).
    #####################################################################

    # The LHS of the first grammar rule is used as the start symbol
    # (in this case, 'specification').  Note that this rule enforces
    # that there will be exactly one namespace declaration, with 0 or
    # more global defs/decls before and after it.  The defs & decls
    # before the namespace decl will be outside the namespace; those
    # after will be inside.  The decoder function is always inside the
    # namespace.
    def p_specification(self, t):
        "specification : opt_defs_and_outputs top_level_decode_block"

        for f in self.splits.keys():
            f.write("\n#endif\n")

        for f in self.files.values():  # close ALL the files;
            f.close()  # not doing so can cause compilation to fail

        self.write_top_level_files()

        t[0] = True

    # 'opt_defs_and_outputs' is a possibly empty sequence of def and/or
    # output statements. Its productions do the hard work of eventually
    # instantiating a GenCode, which are generally emitted (written to disk)
    # as soon as possible, except for the decode_block, which has to be
    # accumulated into one large function of nested switch/case blocks.
    def p_opt_defs_and_outputs_0(self, t):
        "opt_defs_and_outputs : empty"

    def p_opt_defs_and_outputs_1(self, t):
        "opt_defs_and_outputs : defs_and_outputs"

    def p_defs_and_outputs_0(self, t):
        "defs_and_outputs : def_or_output"

    def p_defs_and_outputs_1(self, t):
        "defs_and_outputs : defs_and_outputs def_or_output"

    # The list of possible definition/output statements.
    # They are all processed as they are seen.
    def p_def_or_output(self, t):
        """def_or_output : name_decl
        | def_format
        | def_bitfield
        | def_bitfield_struct
        | def_template
        | def_operand_types
        | def_operands
        | output
        | global_let
        | split"""

    # Utility function used by both invocations of splitting - explicit
    # 'split' keyword and split() function inside "let {{ }};" blocks.
    def split(self, sec, write=False):
        assert sec != "header" and "header cannot be split"

        f = self.get_file(sec)
        self.splits[f] += 1
        s = "\n#endif\n#if __SPLIT == %u\n" % self.splits[f]
        if write:
            f.write(s)
        else:
            return s

    # split output file to reduce compilation time
    def p_split(self, t):
        "split : SPLIT output_type SEMI"
        assert self.isa_name and "'split' not allowed before namespace decl"

        self.split(t[2], True)

    def p_output_type(self, t):
        """output_type : DECODER
        | HEADER
        | EXEC"""
        t[0] = t[1]

    # ISA name declaration looks like "namespace <foo>;"
    def p_name_decl(self, t):
        "name_decl : NAMESPACE ID SEMI"
        assert self.isa_name == None and "Only 1 namespace decl permitted"
        self.isa_name = t[2]
        self.namespace = t[2] + "Inst"

    # Output blocks 'output <foo> {{...}}' (C++ code blocks) are copied
    # directly to the appropriate output section.

    # Massage output block by substituting in template definitions and
    # bit operators.  We handle '%'s embedded in the string that don't
    # indicate template substitutions by doubling them first so that the
    # format operation will reduce them back to single '%'s.
    def process_output(self, s):
        s = protectNonSubstPercents(s)
        return substBitOps(s % self.templateMap)

    def p_output(self, t):
        "output : OUTPUT output_type CODELIT SEMI"
        # For Python backend, skip C++ output blocks (header, decoder, exec)
        # as they contain C++ code that won't work in Python
        if t[2] in ("header", "decoder", "exec"):
            # Skip C++ output blocks for Python backend
            return
        kwargs = {t[2] + "_output": self.process_output(t[3])}
        GenCode(self, **kwargs).emit()

    def make_split(self):
        def _split(sec):
            return self.split(sec)

        return _split

    # global let blocks 'let {{...}}' (Python code blocks) are
    # executed directly when seen.  Note that these execute in a
    # special variable context 'exportContext' to prevent the code
    # from polluting this script's namespace.
    def p_global_let(self, t):
        "global_let : LET CODELIT SEMI"
        self.updateExportContext()
        self.exportContext["header_output"] = ""
        self.exportContext["decoder_output"] = ""
        self.exportContext["exec_output"] = ""
        self.exportContext["decode_block"] = ""
        self.exportContext["split"] = self.make_split()
        split_setup = """
def wrap(func):
    def split(sec):
        globals()[sec + '_output'] += func(sec)
    return split
split = wrap(split)
del wrap
"""
        # This tricky setup (immediately above) allows us to just write
        # (e.g.) "split('exec')" in the Python code and the split #ifdef's
        # will automatically be added to the exec_output variable. The inner
        # Python execution environment doesn't know about the split points,
        # so we carefully inject and wrap a closure that can retrieve the
        # next split's #define from the parser and add it to the current
        # emission-in-progress.
        try:
            exec(split_setup + fixPythonIndentation(t[2]), self.exportContext)
        except Exception as exc:
            traceback.print_exc(file=sys.stdout)
            if debug:
                raise
            error(t.lineno(1), f"In global let block: {exc}")
        # For Python backend, skip emitting header_output from global let blocks
        # as they typically contain C++ helper code/macros
        GenCode(
            self,
            header_output="",  # Skip C++ header output from let blocks
            decoder_output=self.exportContext["decoder_output"],
            exec_output=self.exportContext["exec_output"],
            decode_block=self.exportContext["decode_block"],
        ).emit()

    # Define the mapping from operand type extensions to C++ types and
    # bit widths (stored in operandTypeMap).
    def p_def_operand_types(self, t):
        "def_operand_types : DEF OPERAND_TYPES CODELIT SEMI"
        try:
            self.operandTypeMap = eval("{" + t[3] + "}")
        except Exception as exc:
            if debug:
                raise
            error(t.lineno(1), f"In def operand_types: {exc}")

    # Define the mapping from operand names to operand classes and
    # other traits.  Stored in operandNameMap.
    def p_def_operands(self, t):
        "def_operands : DEF OPERANDS CODELIT SEMI"
        if not hasattr(self, "operandTypeMap"):
            error(
                t.lineno(1),
                "error: operand types must be defined before operands",
            )
        try:
            user_dict = eval("{" + t[3] + "}", self.exportContext)
        except Exception as exc:
            if debug:
                raise
            error(t.lineno(1), f"In def operands: {exc}")
        self.buildOperandNameMap(user_dict, t.lexer.lineno)

    # A bitfield definition looks like:
    # 'def [signed] bitfield <ID> [<first>:<last>]'
    # This generates a preprocessor macro in the output file.
    def p_def_bitfield_0(self, t):
        "def_bitfield : DEF opt_signed BITFIELD ID LESS INTLIT COLON INTLIT GREATER SEMI"
        hi = t[6]
        lo = t[8]
        width = hi - lo + 1
        bitfield_name = t[4]
        # Track bitfield name for dynamic substitution
        self.bitfield_names.add(bitfield_name)
        self.bitfield_defs[bitfield_name] = (hi, lo, t[2] == "signed")
        if t[2] == "signed":
            fn = (
                f"def {bitfield_name}(machInst):\n"
                f"    return sext(bits(machInst, {hi}, {lo}), {width})\n\n"
            )
        else:
            fn = (
                f"def {bitfield_name}(machInst):\n"
                f"    return bits(machInst, {hi}, {lo})\n\n"
            )
        GenCode(self, header_output=fn).emit()

    # alternate form for single bit: 'def [signed] bitfield <ID> [<bit>]'
    def p_def_bitfield_1(self, t):
        "def_bitfield : DEF opt_signed BITFIELD ID LESS INTLIT GREATER SEMI"
        bit = t[6]
        bitfield_name = t[4]
        # Track bitfield name for dynamic substitution
        self.bitfield_names.add(bitfield_name)
        self.bitfield_defs[bitfield_name] = (int(bit), int(bit), t[2] == "signed")
        if t[2] == "signed":
            fn = (
                f"def {bitfield_name}(machInst):\n"
                f"    return sext(bits(machInst, {bit}, {bit}), 1)\n\n"
            )
        else:
            fn = (
                f"def {bitfield_name}(machInst):\n"
                f"    return bits(machInst, {bit}, {bit})\n\n"
            )
        GenCode(self, header_output=fn).emit()

    # alternate form for structure member: 'def bitfield <ID> <ID>'
    def p_def_bitfield_struct(self, t):
        "def_bitfield_struct : DEF opt_signed BITFIELD ID id_with_dot SEMI"
        if t[2] != "":
            error(
                t.lineno(1), "error: structure bitfields are always unsigned."
            )
        if t[2] != "":
            error(
                t.lineno(1), "error: structure bitfields are always unsigned."
            )
        bitfield_name = t[4]
        # Track bitfield name for dynamic substitution
        self.bitfield_names.add(bitfield_name)
        self.bitfield_members[bitfield_name] = t[5]
        fn = (
            f"def {bitfield_name}(machInst):\n"
            f"    return getattr(machInst, {t[5]!r})\n\n"
        )
        GenCode(self, header_output=fn).emit()

    def p_id_with_dot_0(self, t):
        "id_with_dot : ID"
        t[0] = t[1]

    def p_id_with_dot_1(self, t):
        "id_with_dot : ID DOT id_with_dot"
        t[0] = t[1] + t[2] + t[3]

    def p_opt_signed_0(self, t):
        "opt_signed : SIGNED"
        t[0] = t[1]

    def p_opt_signed_1(self, t):
        "opt_signed : empty"
        t[0] = ""

    def p_def_template(self, t):
        "def_template : DEF TEMPLATE ID CODELIT SEMI"
        if t[3] in self.templateMap:
            print(f"warning: template {t[3]} already defined")
        self.templateMap[t[3]] = Template(self, t[4])

    # An instruction format definition looks like
    # "def format <fmt>(<params>) {{...}};"
    def p_def_format(self, t):
        "def_format : DEF FORMAT ID LPAREN param_list RPAREN CODELIT SEMI"
        (id, params, code) = (t[3], t[5], t[7])
        self.defFormat(id, params, code, t.lexer.lineno)

    # The formal parameter list for an instruction format is a
    # possibly empty list of comma-separated parameters.  Positional
    # (standard, non-keyword) parameters must come first, followed by
    # keyword parameters, followed by a '*foo' parameter that gets
    # excess positional arguments (as in Python).  Each of these three
    # parameter categories is optional.
    #
    # Note that we do not support the '**foo' parameter for collecting
    # otherwise undefined keyword args.  Otherwise the parameter list
    # is (I believe) identical to what is supported in Python.
    #
    # The param list generates a tuple, where the first element is a
    # list of the positional params and the second element is a dict
    # containing the keyword params.
    def p_param_list_0(self, t):
        "param_list : positional_param_list COMMA nonpositional_param_list"
        t[0] = t[1] + t[3]

    def p_param_list_1(self, t):
        """param_list : positional_param_list
        | nonpositional_param_list"""
        t[0] = t[1]

    def p_positional_param_list_0(self, t):
        "positional_param_list : empty"
        t[0] = []

    def p_positional_param_list_1(self, t):
        "positional_param_list : ID"
        t[0] = [t[1]]

    def p_positional_param_list_2(self, t):
        "positional_param_list : positional_param_list COMMA ID"
        t[0] = t[1] + [t[3]]

    def p_nonpositional_param_list_0(self, t):
        "nonpositional_param_list : keyword_param_list COMMA excess_args_param"
        t[0] = t[1] + t[3]

    def p_nonpositional_param_list_1(self, t):
        """nonpositional_param_list : keyword_param_list
        | excess_args_param"""
        t[0] = t[1]

    def p_keyword_param_list_0(self, t):
        "keyword_param_list : keyword_param"
        t[0] = [t[1]]

    def p_keyword_param_list_1(self, t):
        "keyword_param_list : keyword_param_list COMMA keyword_param"
        t[0] = t[1] + [t[3]]

    def p_keyword_param(self, t):
        "keyword_param : ID EQUALS expr"
        t[0] = t[1] + " = " + t[3].__repr__()

    def p_excess_args_param(self, t):
        "excess_args_param : ASTERISK ID"
        # Just concatenate them: '*ID'.  Wrap in list to be consistent
        # with positional_param_list and keyword_param_list.
        t[0] = [t[1] + t[2]]

    # End of format definition-related rules.
    ##############

    #
    # Per-field decoder generation
    #

    @staticmethod
    def _reg_spec_to_expr(spec):
        """Convert a reg_spec string to a Python expression using machInst.

        Simple names like 'RS1' become 'RS1(machInst)'.
        Expressions like 'RP1 + 8' become 'RP1(machInst) + 8'.
        Pure digit strings stay as-is.
        """
        if spec.isdigit():
            return spec
        if " " not in spec and "+" not in spec and "-" not in spec:
            return f"{spec}(machInst)"
        import re

        bitfield_pattern = re.compile(r"\b([A-Z][A-Z0-9_]*)\b")
        return bitfield_pattern.sub(lambda m: f"{m.group(1)}(machInst)", spec)

    @staticmethod
    def _reg_spec_class(spec):
        """Return the register class (0=INT, 1=FLOAT, 2=VEC) for a reg_spec.

        Each srcRegSpecs/destRegSpecs string names the architectural register
        namespace of ONE operand, e.g. 'RS1'/'RD'/'RP1 + 8' are INT,
        'FS1'/'FD'/'FP2 + 8'/'FC1' are FLOAT, 'VS2'/'VD' are VEC, and
        'StackPointerReg'/'ReturnAddrReg' are INT.  Classify by the first
        register bitfield name in the spec (F* -> FLOAT, V* -> VEC, else INT).

        This is the per-operand reg-class that decode_cl._populate_d_fields
        must use instead of the opClass prefix (O3_Execution_Spec §4.1: the
        INT base/dest of FloatMemReadOp/FloatMemWriteOp/FloatCmpOp/FloatCvtOp
        operands is NOT derivable from the 'Float...' opClass prefix).
        """
        import re

        idents = re.findall(r"[A-Za-z][A-Za-z0-9_]*", spec)
        if idents:
            name = idents[0]
            if name.startswith("F"):
                return 1  # REG_CLASS_FLOAT
            if name.startswith("V"):
                return 2  # REG_CLASS_VEC
        return 0  # REG_CLASS_INT

    def class_tag_map(self):
        """Stable class-name -> tag map for the static backend.

        Sorted class names, so tags are independent of parse order.
        The static backend uses this same map for its constants
        tables, keeping decode_tag leaves and tables in agreement.
        """
        return {name: i for i, name in enumerate(sorted(self.inst_meta_map))}

    def _transform_decode_body(self, raw_body, field_name):
        """Transform the raw decode body to return only the specified field.

        Replaces 'return ClassName(machInst)' with a field-specific return
        and 'return Instruction('unknown', machInst)' with a default value.
        """
        meta = self.inst_meta_map

        # Default values for unknown instructions per field
        defaults = {
            "opClass": "'No_OpClass'",
            "numSrcRegs": "0",
            "numDestRegs": "0",
            "srcRegIdx": "[]",
            "destRegIdx": "[]",
            # Branch flag default — all False for unknown
            "branch_flag": "BranchFlags()",
            # Static-backend class tag — -1 for unknown
            "class_tag": "-1",
        }

        # Pattern: return ClassName(machInst) or return ClassName('unknown', machInst)
        inst_return_re = re.compile(r"return\s+(\w+)\(.*?machInst\)")

        def replace_inst_return(match):
            class_name = match.group(1)
            if class_name == "Instruction":
                # return Instruction('unknown', machInst) -> default
                return f"return {defaults[field_name]}"
            if class_name not in meta:
                # Unknown class, use default
                return f"return {defaults[field_name]}"

            m = meta[class_name]
            if field_name == "opClass":
                return f"return '{m['opClass']}'"
            elif field_name == "numSrcRegs":
                return f"return {m['numSrcRegs']}"
            elif field_name == "numDestRegs":
                return f"return {m['numDestRegs']}"
            elif field_name == "srcRegIdx":
                specs = m["srcRegSpecs"]
                if not specs:
                    return "return []"
                exprs = [
                    f"({self._reg_spec_to_expr(s)}, {self._reg_spec_class(s)})"
                    for s in specs
                ]
                return f"return [{', '.join(exprs)}]"
            elif field_name == "destRegIdx":
                specs = m["destRegSpecs"]
                if not specs:
                    return "return []"
                exprs = [
                    f"({self._reg_spec_to_expr(s)}, {self._reg_spec_class(s)})"
                    for s in specs
                ]
                return f"return [{', '.join(exprs)}]"
            elif field_name == "class_tag":
                return f"return {self.class_tag_map()[class_name]}"
            elif field_name == "branch_flag":
                bf = m.get("branchFlags", {})
                args = ", ".join(
                    f"{k[0].lower() + k[1:]}={v}" for k, v in bf.items()
                )
                return f"return BranchFlags({args})"
            return match.group(0)  # no replacement

        return inst_return_re.sub(replace_inst_return, raw_body)

    def _emit_per_field_decoders(self, raw_decode_body):
        """Generate per-field decode functions and append to decoder.py."""
        fields = [
            "opClass",
            "numSrcRegs",
            "numDestRegs",
            "srcRegIdx",
            "destRegIdx",
            "branch_flag",
        ]

        f = self.get_file("decode_block")

        f.write("\n# Per-field decode functions\n")
        f.write(
            "# These functions decode only the specified field from machInst,\n"
        )
        f.write(
            "# avoiding the overhead of creating a full instruction object.\n\n"
        )

        for field_name in fields:
            transformed = self._transform_decode_body(
                raw_decode_body, field_name
            )
            # Indent the body for a function definition (1 level)
            body = indent(transformed)

            f.write(f"def decode_{field_name}(machInst, rv_type=1):\n")
            f.write(
                f'    """Decode only the {field_name} field from machInst."""\n'
            )
            if field_name == "branch_flag":
                f.write(
                    "    from pyisa.riscv.runtime import MachInstWrapper, BranchFlags\n"
                )
            else:
                f.write(
                    "    from pyisa.riscv.runtime import MachInstWrapper\n"
                )
            f.write("    if isinstance(machInst, int):\n")
            f.write("        machInst = MachInstWrapper(machInst, rv_type)\n")
            f.write(body)
            f.write("\n\n")

    #
    # A decode block looks like:
    #       decode <field1> [, <field2>]* [default <inst>] { ... }
    #
    def p_top_level_decode_block(self, t):
        "top_level_decode_block : decode_block"
        codeObj = t[1]
        raw_decode_body = codeObj.decode_block  # save before wrapping
        self.raw_decode_body = raw_decode_body

        pre = (
            "\n"
            "# Decoder entrypoint\n"
            "class Decoder:\n"
            "    def decode_inst(self, machInst, rv_type=1):\n"
            "        # Wrap machInst to provide rv_type attribute\n"
            "        from pyisa.riscv.runtime import MachInstWrapper\n"
            "        if isinstance(machInst, int):\n"
            "            machInst = MachInstWrapper(machInst, rv_type)\n"
        )
        # Body is nested in class+def => 2 indentation levels.
        codeObj.decode_block = (
            pre + indent(indent(codeObj.decode_block)) + "\n"
        )
        codeObj.emit()

        # Generate per-field decode functions
        self._emit_per_field_decoders(raw_decode_body)

    def p_decode_block(self, t):
        "decode_block : DECODE ID opt_default LBRACE decode_stmt_list RBRACE"
        default_defaults = self.defaultStack.pop()
        codeObj = t[5]
        # use the "default defaults" only if there was no explicit
        # default statement in decode_stmt_list
        if not codeObj.has_decode_default and default_defaults is not None:
            codeObj += default_defaults

        # Materialize structured clauses into a Python if/elif/else chain.
        clauses = codeObj.decode_clauses or []
        field = t[2]

        field_expr = f"{field}(machInst)"

        def render_case_values(vals):
            # vals are ints or strings already; strings must be emitted as-is.
            if len(vals) == 1:
                return (
                    f"{field_expr} == {vals[0]!r}"
                    if isinstance(vals[0], str)
                    else f"{field_expr} == {vals[0]}"
                )
            tup = []
            for v in vals:
                tup.append(repr(v) if isinstance(v, str) else str(v))
            return f"{field_expr} in ({', '.join(tup)})"

        out_lines = []
        first = True
        for vals, body, is_default in clauses:
            if is_default:
                out_lines.append("else:")
            else:
                kw = "if" if first else "elif"
                out_lines.append(f"{kw} {render_case_values(vals)}:")
            out_lines.append(indent(body.rstrip() + "\n").rstrip("\n"))
            first = False
        if not clauses:
            out_lines.append(
                f"raise RuntimeError('empty decode block for {field}')"
            )

        codeObj.decode_block = "\n".join(out_lines) + "\n"
        codeObj.decode_clauses = None
        t[0] = codeObj

    # The opt_default statement serves only to push the "default
    # defaults" onto defaultStack.  This value will be used by nested
    # decode blocks, and used and popped off when the current
    # decode_block is processed (in p_decode_block() above).
    def p_opt_default_0(self, t):
        "opt_default : empty"
        # no default specified: reuse the one currently at the top of
        # the stack
        self.defaultStack.push(self.defaultStack.top())
        # no meaningful value returned
        t[0] = None

    def p_opt_default_1(self, t):
        "opt_default : DEFAULT inst"
        # push the new default
        instObj = t[2]
        # Convert the default inst GenCode into a default clause.
        codeObj = GenCode(
            self,
            header_output=instObj.header_output,
            decoder_output=instObj.decoder_output,
            exec_output=instObj.exec_output,
            decode_clauses=[([], instObj.decode_block, True)],
            inst_name=instObj.inst_name,
            has_decode_default=True,
        )
        self.defaultStack.push(codeObj)
        # no meaningful value returned
        t[0] = None

    def p_decode_stmt_list_0(self, t):
        "decode_stmt_list : decode_stmt"
        t[0] = t[1]

    def p_decode_stmt_list_1(self, t):
        "decode_stmt_list : decode_stmt decode_stmt_list"
        if t[1].has_decode_default and t[2].has_decode_default:
            error(t.lineno(1), "Two default cases in decode block")
        t[0] = t[1] + t[2]

    #
    # Decode statement rules
    #
    # There are four types of statements allowed in a decode block:
    # 1. Format blocks 'format <foo> { ... }'
    # 2. Nested decode blocks
    # 3. Instruction definitions.
    # 4. C preprocessor directives.

    # Preprocessor directives found in a decode statement list are
    # passed through to the output, replicated to all of the output
    # code streams.  This works well for ifdefs, so we can ifdef out
    # both the declarations and the decode cases generated by an
    # instruction definition.  Handling them as part of the grammar
    # makes it easy to keep them in the right place with respect to
    # the code generated by the other statements.
    def p_decode_stmt_cpp(self, t):
        "decode_stmt : CPPDIRECTIVE"
        # Python backend: ignore C-preprocessor directives.
        t[0] = GenCode(self)

    # A format block 'format <foo> { ... }' sets the default
    # instruction format used to handle instruction definitions inside
    # the block.  This format can be overridden by using an explicit
    # format on the instruction definition or with a nested format
    # block.
    def p_decode_stmt_format(self, t):
        "decode_stmt : FORMAT push_format_id LBRACE decode_stmt_list RBRACE"
        # The format will be pushed on the stack when 'push_format_id'
        # is processed (see below).  Once the parser has recognized
        # the full production (though the right brace), we're done
        # with the format, so now we can pop it.
        self.formatStack.pop()
        t[0] = t[4]

    # This rule exists so we can set the current format (& push the
    # stack) when we recognize the format name part of the format
    # block.
    def p_push_format_id(self, t):
        "push_format_id : ID"
        try:
            self.formatStack.push(self.formatMap[t[1]])
            t[0] = ("", f"// format {t[1]}")
        except KeyError:
            error(t.lineno(1), f'instruction format "{t[1]}" not defined.')

    # Nested decode block: if the value of the current field matches
    # the specified constant(s), do a nested decode on some other field.
    def p_decode_stmt_decode(self, t):
        "decode_stmt : case_list COLON decode_block"
        codeObj = t[3]
        vals, is_default = t[1]
        body = codeObj.decode_block
        codeObj.decode_block = ""
        codeObj.decode_clauses = [(vals, body, is_default)]
        codeObj.has_decode_default = is_default
        t[0] = codeObj

    # Instruction definition (finally!).
    def p_decode_stmt_inst(self, t):
        "decode_stmt : case_list COLON inst SEMI"
        codeObj = t[3]
        vals, is_default = t[1]
        body = codeObj.decode_block
        codeObj.decode_block = ""
        codeObj.decode_clauses = [(vals, body, is_default)]
        codeObj.has_decode_default = is_default
        t[0] = codeObj

    # The constant list for a decode case label must be non-empty, and must
    # either be the keyword 'default', or made up of one or more
    # comma-separated integer literals or strings which evaluate to
    # constants when compiled as C++.
    def p_case_list_0(self, t):
        "case_list : DEFAULT"
        t[0] = ([], True)

    def prep_int_lit_case_label(self, lit):
        if lit >= 2**32:
            return "case %#xULL: " % lit
        else:
            return "case %#x: " % lit

    def prep_str_lit_case_label(self, lit):
        return f"case {lit}: "

    def p_case_list_1(self, t):
        "case_list : INTLIT"
        t[0] = ([t[1]], False)

    def p_case_list_2(self, t):
        "case_list : STRLIT"
        t[0] = ([t[1]], False)

    def p_case_list_3(self, t):
        "case_list : case_list COMMA INTLIT"
        vals, is_default = t[1]
        assert not is_default
        t[0] = (vals + [t[3]], False)

    def p_case_list_4(self, t):
        "case_list : case_list COMMA STRLIT"
        vals, is_default = t[1]
        assert not is_default
        t[0] = (vals + [t[3]], False)

    # Define an instruction using the current instruction format
    # (specified by an enclosing format block).
    # "<mnemonic>(<args>)"
    def p_inst_0(self, t):
        "inst : ID LPAREN arg_list RPAREN"
        # Pass the ID and arg list to the current format class to deal with.
        currentFormat = self.formatStack.top()
        codeObj = currentFormat.defineInst(self, t[1], t[3], t.lexer.lineno)
        codeObj.inst_name = t[1]
        # Note: header_output is now written in emit() to avoid duplication
        t[0] = codeObj

    # Define an instruction using an explicitly specified format:
    # "<fmt>::<mnemonic>(<args>)"
    def p_inst_1(self, t):
        "inst : ID DBLCOLON ID LPAREN arg_list RPAREN"
        try:
            format = self.formatMap[t[1]]
        except KeyError:
            error(t.lineno(1), f'instruction format "{t[1]}" not defined.')

        codeObj = format.defineInst(self, t[3], t[5], t.lexer.lineno)
        codeObj.inst_name = t[3]
        # Note: header_output is now written in emit() to avoid duplication
        t[0] = codeObj

    # The arg list generates a tuple, where the first element is a
    # list of the positional args and the second element is a dict
    # containing the keyword args.
    def p_arg_list_0(self, t):
        "arg_list : positional_arg_list COMMA keyword_arg_list"
        t[0] = (t[1], t[3])

    def p_arg_list_1(self, t):
        "arg_list : positional_arg_list"
        t[0] = (t[1], {})

    def p_arg_list_2(self, t):
        "arg_list : keyword_arg_list"
        t[0] = ([], t[1])

    def p_positional_arg_list_0(self, t):
        "positional_arg_list : empty"
        t[0] = []

    def p_positional_arg_list_1(self, t):
        "positional_arg_list : expr"
        t[0] = [t[1]]

    def p_positional_arg_list_2(self, t):
        "positional_arg_list : positional_arg_list COMMA expr"
        t[0] = t[1] + [t[3]]

    def p_keyword_arg_list_0(self, t):
        "keyword_arg_list : keyword_arg"
        t[0] = t[1]

    def p_keyword_arg_list_1(self, t):
        "keyword_arg_list : keyword_arg_list COMMA keyword_arg"
        t[0] = t[1]
        t[0].update(t[3])

    def p_keyword_arg(self, t):
        "keyword_arg : ID EQUALS expr"
        t[0] = {t[1]: t[3]}

    #
    # Basic expressions.  These constitute the argument values of
    # "function calls" (i.e. instruction definitions in the decode
    # block) and default values for formal parameters of format
    # functions.
    #
    # Right now, these are either strings, integers, or (recursively)
    # lists of exprs (using Python square-bracket list syntax).  Note
    # that bare identifiers are trated as string constants here (since
    # there isn't really a variable namespace to refer to).
    #
    def p_expr_0(self, t):
        """expr : ID
        | INTLIT
        | STRLIT
        | CODELIT"""
        t[0] = t[1]

    def p_expr_1(self, t):
        """expr : LBRACKET list_expr RBRACKET"""
        t[0] = t[2]

    def p_list_expr_0(self, t):
        "list_expr : expr"
        t[0] = [t[1]]

    def p_list_expr_1(self, t):
        "list_expr : list_expr COMMA expr"
        t[0] = t[1] + [t[3]]

    def p_list_expr_2(self, t):
        "list_expr : empty"
        t[0] = []

    #
    # Empty production... use in other rules for readability.
    #
    def p_empty(self, t):
        "empty :"
        pass

    # Parse error handler.  Note that the argument here is the
    # offending *token*, not a grammar symbol (hence the need to use
    # t.value)
    def p_error(self, t):
        if t:
            error(t.lexer.lineno, f"syntax error at '{t.value}'")
        else:
            error("unknown syntax error")

    # END OF GRAMMAR RULES

    def updateExportContext(self):
        # Create a wrapper class that allows us to grab the current parser.
        class InstObjParamsWrapper(InstObjParams):
            def __init__(iop, *args, **kwargs):
                super().__init__(self, *args, **kwargs)

        self.exportContext["InstObjParams"] = InstObjParamsWrapper
        self.exportContext.update(self.templateMap)

    def defFormat(self, id, params, code, lineno):
        """Define a new format"""

        # make sure we haven't already defined this one
        if id in self.formatMap:
            error(lineno, f"format {id} redefined.")

        # create new object and store in global map
        self.formatMap[id] = Format(id, params, code, lineno)

    def buildOperandNameMap(self, user_dict, lineno):
        operand_name = {}
        for op_name, op_desc in user_dict.items():
            assert isinstance(op_desc, OperandDesc)

            base_cls = op_desc.attrs["base_cls"]

            op_desc.setName(op_name)

            # New class name will be e.g. "IntRegOperand_Ra"
            cls_name = base_cls.__name__ + "_" + op_name
            # The following statement creates a new class called
            # <cls_name> as a subclass of <base_cls> with the attributes
            # in op_desc.attrs, just as if we evaluated a class declaration.
            operand_name[op_name] = type(cls_name, (base_cls,), op_desc.attrs)

        self.operandNameMap.update(operand_name)

    def buildOperandREs(self):
        # Define operand variables.
        operands = list(self.operandNameMap.keys())
        # Add the elems defined in the vector operands and
        # build a map elem -> vector (used in OperandList)
        elem_to_vec = {}
        for op_name, op in self.operandNameMap.items():
            if hasattr(op, "elems"):
                for elem in op.elems.keys():
                    operands.append(elem)
                    elem_to_vec[elem] = op_name
        self.elemToVector = elem_to_vec
        extensions = self.operandTypeMap.keys()

        operandsREString = r"""
        (?<!\w|:)     # neg. lookbehind assertion: prevent partial matches
        (({})(?:_({}))?)   # match: operand with optional '_' then suffix
        (?!\w)       # neg. lookahead assertion: prevent partial matches
        """.format(
            "|".join(operands),
            "|".join(extensions),
        )

        self._operandsRE = re.compile(
            operandsREString, re.MULTILINE | re.VERBOSE
        )

        # Same as operandsREString, but extension is mandatory, and only two
        # groups are returned (base and ext, not full name as above).
        # Used for subtituting '_' for '.' to make C++ identifiers.
        operandsWithExtREString = r"(?<!\w)({})_({})(?!\w)".format(
            "|".join(operands),
            "|".join(extensions),
        )

        self._operandsWithExtRE = re.compile(
            operandsWithExtREString, re.MULTILINE
        )

    def substMungedOpNames(self, code):
        """Munge operand names in code string to make legal C++
        variable names.  This means getting rid of the type extension
        if any.  Will match base_name attribute of Operand object.)"""
        return self.operandsWithExtRE().sub(r"\1", code)

    def mungeSnippet(self, s, is_header=True):
        """Fix up code snippets for final substitution in templates."""
        if isinstance(s, str):
            # Prefer authoring Python in the copied `.isa` templates/snippets.
            # We still apply bit operators and operand munging.
            # Dedent to remove ISA-file indentation, then indent to method level.
            code = textwrap.indent(textwrap.dedent(s), "        ")
            code = substBitOps(code, is_header)
            code = self.substMungedOpNames(code)
            # Convert bitfield names to function calls in header files
            if is_header:
                code = self.substBitfieldCalls(code)
            return code
        else:
            return s

    def substBitfieldCalls(self, code):
        """Convert bitfield names like IMM12, RS1 to function calls IMM12(self.machInst)."""
        # Use dynamically tracked bitfield names from parsing
        # Fall back to hardcoded list if no bitfields have been tracked
        if self.bitfield_names:
            bitfield_names = sorted(self.bitfield_names)
        else:
            # Fallback hardcoded list for backward compatibility
            bitfield_names = [
                "RVTYPE",
                "ENABLE_ZCD",
                "QUADRANT",
                "OPCODE5",
                "ALL",
                "RD",
                "FUNCT3",
                "RS1",
                "RS2",
                "FUNCT7",
                "SRTYPE",
                "SHAMT5",
                "SHAMT6",
                "SHAMT6BIT5",
                "IMM12",
                "SUCC",
                "PRED",
                "IMM5",
                "IMM7",
                "IMM20",
                "BIMM12BIT11",
                "BIMM12BITS4TO1",
                "BIMM12BITS10TO5",
                "IMMSIGN",
                "UJIMMBITS10TO1",
                "UJIMMBIT11",
                "UJIMMBITS19TO12",
                "FUNCT12",
                "CSRIMM",
                "FD",
                "FS1",
                "FS2",
                "FS3",
                "FC1",
                "FC2",
                "RC1",
                "RC2",
                "RP1",
                "RP2",
                "FP2",
                "CIMM8",
                "CIMM6",
                "CIMM5",
                "CIMM3",
                "CIMM2",
                "CIMM1",
                "CJUMPIMM10TO10",
                "CJUMPIMM9TO8",
                "CJUMPIMM7TO7",
                "CJUMPIMM6TO6",
                "CJUMPIMM5TO5",
                "CJUMPIMM4TO4",
                "CJUMPIMM3TO1",
                "CJUMPIMMSIGN",
                "M5FUNC",
                "BIT24",
                "BIT25",
                "BIT26",
                "BIT27",
                "BIT28",
                "BIT29",
                "BIT30",
                "BIT31",
            ]

        import re

        for name in bitfield_names:
            # Pattern to match the bitfield name as a whole word, but not:
            # - Already followed by (self.machInst) or (machInst)
            # - Part of a function definition (def NAME)
            # - Inside a string
            pattern = (
                rf"(?<!\.)\b{name}\b(?![\w\(]|\(self\.machInst|\(machInst)"
            )

            # Replace with function call
            code = re.sub(pattern, f"{name}(self.machInst)", code)

        return code

    def open(self, name, bare=False):
        """Open the output file for writing and include scary warning."""
        filename = os.path.join(self.output_dir, name)
        f = open(filename, "w")
        if f:
            if not bare:
                f.write(ISAParser.scaremonger_template % self)
        return f

    def update(self, file, contents):
        """Update the output file only.  Scons should handle the case when
        the new contents are unchanged using its built-in hash feature."""
        f = self.open(file)
        f.write(contents)
        f.close()

    # This regular expression matches '##include' directives
    includeRE = re.compile(
        r'^\s*##include\s+"(?P<filename>[^"]*)".*$', re.MULTILINE
    )

    def replace_include(self, matchobj, dirname):
        """Function to replace a matched '##include' directive with the
        contents of the specified file (with nested ##includes
        replaced recursively).  'matchobj' is an re match object
        (from a match of includeRE) and 'dirname' is the directory
        relative to which the file path should be resolved."""

        fname = matchobj.group("filename")
        full_fname = os.path.normpath(os.path.join(dirname, fname))
        contents = '##newfile "{}"\n{}\n##endfile\n'.format(
            full_fname,
            self.read_and_flatten(full_fname),
        )
        return contents

    def read_and_flatten(self, filename):
        """Read a file and recursively flatten nested '##include' files."""

        current_dir = os.path.dirname(filename)
        try:
            contents = open(filename).read()
        except OSError:
            error(f'Error including file "{filename}"')

        self.fileNameStack.push(LineTracker(filename))

        # Find any includes and include them
        def replace(matchobj):
            return self.replace_include(matchobj, current_dir)

        contents = self.includeRE.sub(replace, contents)

        self.fileNameStack.pop()
        return contents

    AlreadyGenerated = {}

    def _parse_isa_desc(self, isa_desc_file):
        """Read in and parse the ISA description."""

        # The build system can end up running the ISA parser twice: once to
        # finalize the build dependencies, and then to actually generate
        # the files it expects (in src/arch/$ARCH/generated). This code
        # doesn't do anything different either time, however; the SCons
        # invocations just expect different things. Since this code runs
        # within SCons, we can just remember that we've already run and
        # not perform a completely unnecessary run, since the ISA parser's
        # effect is idempotent.
        if isa_desc_file in ISAParser.AlreadyGenerated:
            return

        # grab the last three path components of isa_desc_file
        self.filename = "/".join(isa_desc_file.split("/")[-3:])

        # Read file and (recursively) all included files into a string.
        # PLY requires that the input be in a single string so we have to
        # do this up front.
        isa_desc = self.read_and_flatten(isa_desc_file)

        # Initialize lineno tracker
        self.lex.lineno = LineTracker(isa_desc_file)

        # Parse.
        self.parse_string(isa_desc)

        ISAParser.AlreadyGenerated[isa_desc_file] = None

    def parse_isa_desc(self, *args, **kwargs):
        try:
            self._parse_isa_desc(*args, **kwargs)
        except ISAParserError as e:
            print(backtrace(self.fileNameStack))
            print(f"At {e.lineno}:")
            print(e)
            sys.exit(1)


# Called as script: get args from command line.
# Args are: <isa desc file> <output dir>
if __name__ == "__main__":
    ISAParser(sys.argv[2]).parse_isa_desc(sys.argv[1])
