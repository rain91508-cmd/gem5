#!/usr/bin/env python
"""Fix decode_method.py by moving all else: blocks to after all elif: for their field, and removing extra else:!"""
import re
import sys


def fix():
    # Read generated/decode_method.py
    with open("generated/decode_method.py") as f:
        lines = f.read().split("\n")

    field_re = re.compile(r"(if|elif)\s+(_\w+)\s*==")
    result = []

    # First pass: collect if/elif/else by field and indent level, then output with else last
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        m = field_re.match(stripped)
        if m and m.group(1) == "if":
            field = m.group(2)
            indent_level = len(line) - len(line.lstrip())
            # Collect all blocks for this chain
            blocks = []
            current_block = [line]
            i += 1
            pending_else = None
            while i < len(lines):
                j_line = lines[i]
                j_stripped = j_line.strip()
                j_m = field_re.match(j_stripped)
                j_indent = len(j_line) - len(j_line.lstrip())
                if j_indent < indent_level:
                    # Done with this chain
                    if current_block:
                        blocks.append(current_block)
                    break
                if (
                    j_m
                    and j_m.group(2) == field
                    and j_m.group(1) in ("if", "elif")
                ):
                    if current_block:
                        blocks.append(current_block)
                    current_block = [j_line]
                    i += 1
                    continue
                if j_stripped == "else:" and j_indent == indent_level:
                    if current_block:
                        blocks.append(current_block)
                    pending_else = [j_line]
                    i += 1
                    while i < len(lines):
                        k_line = lines[i]
                        k_indent = len(k_line) - len(k_line.lstrip())
                        if k_indent < indent_level:
                            break
                        pending_else.append(k_line)
                        i += 1
                    continue
                # Else add to current block
                current_block.append(j_line)
                i += 1
            # Now append all blocks then else
            for block in blocks:
                result.extend(block)
            if pending_else:
                result.extend(pending_else)
        else:
            result.append(line)
            i += 1
    # Second pass: remove duplicate else: blocks at same indent
    lines = result
    result = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped == "else:":
            indent = len(line) - len(line.lstrip())
            # Skip if next non-blank/comment line is another else: at same indent
            skip = False
            j = i + 1
            while j < len(lines):
                j_line = lines[j]
                j_stripped = j_line.strip()
                if not j_stripped or j_stripped.startswith("#"):
                    j += 1
                    continue
                if j_stripped == "else:" and (
                    len(j_line) - len(j_line.lstrip()) == indent
                ):
                    skip = True
                    break
                else:
                    break
            if not skip:
                result.append(line)
            i += 1
        else:
            result.append(line)
            i += 1

    # Write back
    with open("generated/decode_method.py", "w") as f:
        f.write("\n".join(result))


if __name__ == "__main__":
    fix()
