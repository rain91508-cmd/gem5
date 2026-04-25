import re


def cpp_to_python(code):
    """Convert common C++ patterns in generated code to Python equivalents."""
    if not code:
        return code

    # Remove C++ #include lines
    code = re.sub(r"^\s*#include\s+.*$", "", code, flags=re.MULTILINE)

    # Remove C++ #define lines (multi-line with backslash continuation)
    code = re.sub(
        r"^\s*#define\s+[A-Z_]+\([^)]*\)\s*\\?\n(?:.*\\\n)*.*$",
        "",
        code,
        flags=re.MULTILINE,
    )
    code = re.sub(r"^\s*#define\s+[A-Z_]+\s+.*$", "", code, flags=re.MULTILINE)
    # Remove leftover lines from multi-line #define expansions
    code = re.sub(r"^\s+.*\\\s*$", "", code, flags=re.MULTILINE)
    code = re.sub(r"^\s+\\$", "", code, flags=re.MULTILINE)
    # Remove leftover C++ code from #define bodies (lines with backslash at end)
    code = re.sub(r"^\s+.*\\$", "", code, flags=re.MULTILINE)
    # Remove lines that look like C++ statements with std::make_shared
    code = re.sub(r"^\s+.*std::make_shared.*$", "", code, flags=re.MULTILINE)
    # Remove lines with C++ casts and type declarations
    code = re.sub(r"^\s+.*uint_fast8_t.*$", "", code, flags=re.MULTILINE)
    code = re.sub(
        r"^\s+.*softfloat_roundingMode.*$", "", code, flags=re.MULTILINE
    )

    # Remove C++ namespace blocks
    code = re.sub(
        r"^\s*namespace\s+[\w:]+\s*\{?\s*$", "", code, flags=re.MULTILINE
    )
    code = re.sub(
        r"^\s*\}\s*//\s*namespace\s+.*$", "", code, flags=re.MULTILINE
    )

    # Remove C++ using statements
    code = re.sub(r"^\s*using\s+namespace\s+.*$", "", code, flags=re.MULTILINE)

    # Remove C++ template declarations
    code = re.sub(r"^\s*template\s*<.*>$", "", code, flags=re.MULTILINE)

    # Remove C++ inline function definitions (like carry_out, borrow_out)
    code = re.sub(
        r"(?:template\s*<[^>]*>\s*)?bool\s+inline\s+\w+\([^)]*\)\s*\{[^}]*\}",
        "",
        code,
        flags=re.MULTILINE,
    )

    # Remove C-style comments /* ... */
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.DOTALL)

    # Remove C++ #undef lines
    code = re.sub(r"^\s*#undef\s+.*$", "", code, flags=re.MULTILINE)

    # Remove C++ #if / #endif / #pragma blocks
    code = re.sub(
        r"^\s*#(?:if|endif|pragma|ifdef|ifndef|else|elif)\b.*$",
        "",
        code,
        flags=re.MULTILINE,
    )

    # Convert C++ template class names to Python: ImmOp<uint64_t> -> ImmOp_uint64_t
    code = re.sub(r"(\w+)<(\w+)>", r"\1_\2", code)

    # Convert 'return new ClassName(machInst);' to 'return ClassName(mach_inst)'
    code = re.sub(
        r"return new\s+(\w+)\(machInst\)\s*;",
        r"return \1(mach_inst)",
        code,
    )

    # Convert 'return new ClassName(arg, arg);' patterns
    code = re.sub(
        r"return new\s+(\w+)\(([^)]*)\)\s*;",
        lambda m: f'return {m.group(1)}({m.group(2).replace("machInst", "mach_inst")})',
        code,
    )

    # Replace machInst with mach_inst everywhere
    code = code.replace("machInst", "mach_inst")
    # Remove semicolons at end of line
    code = re.sub(r";\s*$", "", code, flags=re.MULTILINE)

    # Keep lines that look like decode logic, comment out the rest
    lines = code.split("\n")
    result_lines = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            result_lines.append("")
            continue
        if stripped.startswith("#"):
            result_lines.append(line)
            continue
        # Keep decode-specific lines
        keep_line = False
        if (
            stripped.startswith("from ")
            or stripped.startswith("import ")
            or stripped.startswith("def ")
            or stripped.startswith("class ")
            or "_QUADRANT" in stripped
            or "_OPCODE5" in stripped
            or "_FUNCT3" in stripped
            or "_FUNCT7" in stripped
            or "_RD" in stripped
            or "_RS1" in stripped
            or "_RS2" in stripped
            or "_IMM" in stripped
            or "_COPCODE" in stripped
            or "_RV" in stripped
            or "if " in stripped
            or "elif " in stripped
            or "else:" in stripped
            or "return " in stripped
            or "bits(" in stripped
        ):
            keep_line = True
        # Also keep if it's purely Python without C++
        if (
            "switch" not in stripped
            and "case" not in stripped
            and "break" not in stripped
            and "{" not in stripped
            and "}" not in stripped
            and "std::" not in stripped
            and "new " not in stripped
        ):
            keep_line = True
        if keep_line:
            result_lines.append(line)
        else:
            result_lines.append(f"# CPP: {line}")
    return "\n".join(result_lines)


def reorder_else_blocks(code):
    """Reorder if/elif/else chains so that else: comes after all elif: cases."""
    lines = code.split("\n")
    field_re = re.compile(r"(if|elif)\s+(_\w+)\s*==")
    result = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        m = field_re.match(stripped)
        if m and m.group(1) == "if":
            field = m.group(2)
            indent_level = len(line) - len(line.lstrip())
            cases = []
            pending_else = None
            current_case = [line]
            i += 1
            # Collect all cases for this field at this indentation
            while i < len(lines):
                j_line = lines[i]
                j_stripped = j_line.strip()
                j_m = field_re.match(j_stripped)
                j_indent = len(j_line) - len(j_line.lstrip())
                if j_indent < indent_level:
                    break
                if (
                    j_m
                    and j_m.group(2) == field
                    and j_m.group(1) in ("if", "elif")
                ):
                    # New case at this level
                    if current_case:
                        cases.append(current_case)
                    current_case = [j_line]
                    i += 1
                    continue
                if j_stripped == "else:" and j_indent == indent_level:
                    # Collect else block
                    if current_case:
                        cases.append(current_case)
                    current_case = []
                    pending_else = [j_line]
                    i += 1
                    # Collect else's body
                    while i < len(lines):
                        k_line = lines[i]
                        k_indent = len(k_line) - len(k_line.lstrip())
                        if k_indent <= indent_level:
                            m_k = field_re.match(k_line.strip())
                            if (
                                m_k
                                and m_k.group(2) == field
                                and m_k.group(1) == "elif"
                            ):
                                # This elif should come before the else
                                pending_else.append(k_line)
                                i += 1
                                while i < len(lines):
                                    l_line = lines[i]
                                    l_indent = len(l_line) - len(
                                        l_line.lstrip()
                                    )
                                    l_m = field_re.match(l_line.strip())
                                    if (
                                        l_m
                                        and l_m.group(2) == field
                                        and l_indent == indent_level
                                    ):
                                        pending_else.append(l_line)
                                        i += 1
                                        continue
                                    if l_indent <= indent_level:
                                        break
                                    pending_else.append(l_line)
                                    i += 1
                                # Now break out and reprocess this elif
                                break
                            else:
                                break
                        pending_else.append(k_line)
                        i += 1
                    continue
                current_case.append(j_line)
                i += 1
            # Add last case
            if current_case:
                cases.append(current_case)
            # Now output all cases then else
            for c in cases:
                for l in c:
                    result.append(l)
            if pending_else:
                for l in pending_else:
                    result.append(l)
        else:
            result.append(line)
            i += 1
    return "\n".join(result)


def fix_decode_indentation(code):
    """Fix indentation in the decode method to be valid Python.

    The decode method is generated from nested switch/case blocks.
    We strip all existing indentation and re-indent based on structure,
    using variable name tracking to correctly match elif with its if.
    """
    lines = code.split("\n")
    stripped_lines = [line.strip() for line in lines]

    field_re = re.compile(r"(if|elif)\s+(_\w+)\s*==")
    def_re = re.compile(r"^def\s+\w+\s*\(")

    result = []
    indent_level = 0
    field_stack = []

    i = 0
    while i < len(stripped_lines):
        stripped = stripped_lines[i]

        if not stripped:
            result.append("")
            i += 1
            continue

        if stripped.startswith("#"):
            result.append("    " * indent_level + stripped)
            i += 1
            continue

        if def_re.match(stripped):
            result.append("    " * indent_level + stripped)
            indent_level += 1
            i += 1
            continue

        m = field_re.match(stripped)
        if m:
            keyword, field_name = m.group(1), m.group(2)
            if keyword == "if":
                field_stack.append((field_name, indent_level))
                result.append("    " * indent_level + stripped)
                indent_level += 1
            elif keyword == "elif":
                while field_stack and field_stack[-1][0] != field_name:
                    field_stack.pop()
                if field_stack:
                    indent_level = field_stack[-1][1]
                else:
                    if indent_level > 0:
                        indent_level -= 1
                result.append("    " * indent_level + stripped)
                indent_level += 1
        elif stripped == "else:":
            if field_stack:
                field_stack.pop()
                if indent_level > 0:
                    indent_level -= 1
            result.append("    " * indent_level + stripped)
            indent_level += 1
        else:
            result.append("    " * indent_level + stripped)
        i += 1

    reindented = "\n".join(result)
    return fix_empty_blocks(reindented)


def fix_empty_blocks(code):
    """Fix empty blocks by adding return Unknown(mach_inst) and replace vector instructions with Unknown."""
    lines = code.split("\n")
    result = []
    i = 0
    field_re = re.compile(r"(if|elif)\s+(_\w+)\s*==")
    else_re = re.compile(r"\s*else:")

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Skip vector-specific decode blocks entirely
        if (
            "_MOP" in stripped
            or "_LUMOP" in stripped
            or "_NF" in stripped
            or "VleOp" in line
            or "VlSegOp" in line
            or "VlWholeOp" in line
            or "VlmOp" in line
            or "VlIndexOp" in line
            or "VlStrideOp" in line
        ):
            # Find the indentation level of this block
            indent = len(line) - len(line.lstrip())
            # Skip all lines until we dedent back to this level or lower
            result.append(" " * indent + "return Unknown(mach_inst)")
            i += 1
            while i < len(lines):
                next_line = lines[i]
                next_stripped = next_line.strip()
                next_indent = len(next_line) - len(next_line.lstrip())
                if next_indent <= indent and (
                    field_re.match(next_stripped)
                    or else_re.match(next_stripped)
                    or not next_stripped
                ):
                    break
                i += 1
            continue

        # Check if this line is a control flow statement
        m_field = field_re.match(stripped)
        m_else = else_re.match(stripped)
        if m_field or m_else:
            # Get the current indentation level
            current_indent = len(line) - len(line.lstrip())
            # Check the next lines to see if the block is empty
            j = i + 1
            has_content = False
            while j < len(lines):
                next_line = lines[j]
                next_stripped = next_line.strip()
                next_indent = len(next_line) - len(next_line.lstrip())
                if next_indent <= current_indent:
                    # End of block
                    break
                if next_stripped and not next_stripped.startswith("#"):
                    # Found non-comment content
                    has_content = True
                    break
                j += 1
            # Add the control flow line
            result.append(line)
            # If no content, add return Unknown
            if not has_content:
                result.append(
                    " " * (current_indent + 4) + "return Unknown(mach_inst)"
                )
            i += 1
            continue

        # Regular line, just add it
        result.append(line)
        i += 1

    return "\n".join(result)
