#!/usr/bin/env python
import sys


def remove_duplicate_elses(filename):
    with open(filename) as f:
        lines = f.read().split("\n")

    i = 0
    result = []
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped == "else:":
            indent = len(line) - len(line.lstrip())
            # Collect this else block
            else_block = [line]
            i += 1
            while i < len(lines):
                next_line = lines[i]
                next_indent = len(next_line) - len(next_line.lstrip())
                if next_indent <= indent and (
                    len(next_line.strip()) > 0
                    and not next_line.strip().startswith("#")
                ):
                    break
                else_block.append(next_line)
                i += 1
            # Now check if after this there's an elif at the same indentation
            has_elif = False
            j = i
            while j < len(lines):
                j_line = lines[j]
                j_stripped = j_line.strip()
                if not j_stripped or j_stripped.startswith("#"):
                    j += 1
                    continue
                j_indent = len(j_line) - len(j_line.lstrip())
                if j_indent < indent:
                    break
                if j_indent == indent and j_stripped.startswith("elif"):
                    has_elif = True
                    break
                if j_indent == indent and j_stripped == "else:":
                    # Another else, skip this one
                    has_elif = True
                    break
                if j_indent == indent:
                    break
                j += 1
            if not has_elif:
                result.extend(else_block)
        else:
            result.append(line)
            i += 1

    with open(filename, "w") as f:
        f.write("\n".join(result))
    print(f"Fixed {filename}")


if __name__ == "__main__":
    remove_duplicate_elses(sys.argv[1])
