#!/usr/bin/env python
with open("generated/decode_method.py") as f:
    lines = f.read().split("\n")
result = []
prev_indent = -1
i = 0
while i < len(lines):
    line = lines[i]
    stripped = line.strip()
    if stripped == "else:":
        indent = len(line) - len(line.lstrip())
        # Collect this else's block
        block = [line]
        i += 1
        while i < len(lines):
            next_line = lines[i]
            next_indent = len(next_line) - len(next_line.lstrip())
            if next_indent <= indent:
                break
            block.append(next_line)
            i += 1
        # Now, if after this else there's an elif at same indent, skip this else
        skip = False
        j = i
        while j < len(lines):
            j_line = lines[j]
            j_stripped = j_line.strip()
            if not j_stripped or j_stripped.startswith("#"):
                j += 1
                continue
            j_indent = len(j_line) - len(j_line.lstrip())
            if j_indent > indent:
                j += 1
                continue
            if j_indent == indent and j_stripped.startswith("elif"):
                skip = True
                break
            if j_indent < indent:
                break
            if j_stripped == "else:":
                # Two elses, skip this one
                skip = True
                break
            break
        if not skip:
            result.extend(block)
    else:
        result.append(line)
        i += 1

with open("generated/decode_method.py", "w") as f:
    f.write("\n".join(result))
