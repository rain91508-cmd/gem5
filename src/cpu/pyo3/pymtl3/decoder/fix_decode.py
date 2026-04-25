#!/usr/bin/env python3
import re


def main():
    input_path = "/home/cp/gem5/src/cpu/pyo3/pymtl3/decoder/generated/decode-method.py.inc"
    output_path = (
        "/home/cp/gem5/src/cpu/pyo3/pymtl3/decoder/generated/decode_method.py"
    )

    with open(input_path) as f:
        lines = f.readlines()

    # First, extract all the meaningful lines, stripping whitespace
    stripped = []
    for line in lines:
        s = line.strip()
        if s:
            stripped.append(s)

    # Now, build a proper structure with correct indentation
    output = []
    indent_level = 0
    field_stack = []  # stack of (field_name, indent_level)

    # Patterns
    def_pat = re.compile(r"^def\s+\w+\s*\(")
    if_pat = re.compile(r"^(if|elif)\s+(_\w+)")
    else_pat = re.compile(r"^else:")
    return_pat = re.compile(r"^return")
    assign_pat = re.compile(r"^_\w+\s*=")

    i = 0
    while i < len(stripped):
        line = stripped[i]

        # Skip comment lines that are just instruction descriptions
        if line.startswith("#") and (
            "::" in line
            or "VleOp" in line
            or "VlSegOp" in line
            or "VlWholeOp" in line
            or "VlmOp" in line
            or "VlIndexOp" in line
            or "VlStrideOp" in line
        ):
            i += 1
            continue

        # Check if this is a vector-related if statement
        if if_pat.match(line):
            keyword, field = if_pat.match(line).groups()
            if field in ["_MOP", "_LUMOP", "_NF"]:
                # Skip this entire vector section
                output.append("    " * indent_level + line)
                indent_level += 1
                output.append(
                    "    " * indent_level + "return Unknown(mach_inst)"
                )
                indent_level -= 1
                # Now, skip all lines until we dedent
                i += 1
                temp_indent = 1
                while i < len(stripped):
                    next_line = stripped[i]
                    if if_pat.match(next_line) or else_pat.match(next_line):
                        temp_indent += 1
                    elif return_pat.match(next_line) or assign_pat.match(
                        next_line
                    ):
                        pass  # content at current temp indent
                    # Check if we need to decrease temp indent
                    # This is a heuristic, but let's just skip until we get past the vector section
                    if (
                        "_OPCODE5" in next_line
                        or "_QUADRANT" in next_line
                        or "_COPCODE" in next_line
                    ):
                        break
                    i += 1
                continue

        # Process def
        if def_pat.match(line):
            output.append("    " * indent_level + line)
            indent_level += 1
            i += 1
            continue

        # Process if/elif
        m_if = if_pat.match(line)
        if m_if:
            keyword, field = m_if.groups()
            if keyword == "if":
                field_stack.append((field, indent_level))
                output.append("    " * indent_level + line)
                indent_level += 1
            elif keyword == "elif":
                # Find matching if
                while field_stack and field_stack[-1][0] != field:
                    field_stack.pop()
                if field_stack:
                    indent_level = field_stack[-1][1]
                else:
                    if indent_level > 0:
                        indent_level -= 1
                output.append("    " * indent_level + line)
                indent_level += 1
            i += 1
            continue

        # Process else
        if else_pat.match(line):
            if field_stack:
                field_stack.pop()
                if indent_level > 0:
                    indent_level -= 1
            output.append("    " * indent_level + line)
            indent_level += 1
            i += 1
            continue

        # Check if this line decreases indentation
        # Heuristic: if this is a return or assignment and previous was if/elif/else,
        # check if we need to dedent
        # But let's just add the line at current indent level,
        # then check the next line
        output.append("    " * indent_level + line)

        # Now, check if the next line should dedent
        if i + 1 < len(stripped):
            next_line = stripped[i + 1]
            # If next line is if/elif/else with a different field, or starts a new quadrant
            if if_pat.match(next_line):
                nk, nf = if_pat.match(next_line).groups()
                if nf not in [f[0] for f in field_stack] and nk == "if":
                    # Dedent completely
                    indent_level = 0
                    field_stack = []
        i += 1

    # Now, go back and add return Unknown to any empty blocks
    final_output = []
    i = 0
    while i < len(output):
        line = output[i]
        final_output.append(line)

        # Check if this is a control line
        if if_pat.match(line.strip()) or else_pat.match(line.strip()):
            indent = len(line) - len(line.lstrip())
            # Look ahead
            has_content = False
            j = i + 1
            while j < len(output):
                next_line = output[j]
                next_indent = len(next_line) - len(next_line.lstrip())
                if next_indent <= indent:
                    break
                if not next_line.strip().startswith("#"):
                    has_content = True
                    break
                j += 1

            if not has_content:
                final_output.append(
                    "    " * (indent // 4 + 1) + "return Unknown(mach_inst)"
                )

        i += 1

    # Write output
    with open(output_path, "w") as f:
        f.write("\n".join(final_output) + "\n")

    # Test syntax
    import py_compile

    try:
        py_compile.compile(output_path, doraise=True)
        print("Successfully fixed decode_method.py! Syntax is valid!")
    except Exception as e:
        print(f"Error: {e}")
        # Let's write the output so we can debug
        print("Generated decode_method.py content:")
        with open(output_path) as f:
            print(f.read())


if __name__ == "__main__":
    main()
