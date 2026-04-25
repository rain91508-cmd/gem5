#!/usr/bin/env python

with open("generated/decode_method.py") as f:
    lines = f.read().split("\n")

result = []
i = 0

while i < len(lines):
    line = lines[i]
    stripped = line.strip()
    if stripped == "else:":
        indent = len(line) - len(line.lstrip())
        # Check if there's an elif after at same indent
        has_elif_after = False
        j = i + 1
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
                has_elif_after = True
                break
            if j_indent < indent:
                break
            j += 1
        if has_elif_after:
            # Collect the else block and skip for now
            else_block = [line]
            i += 1
            while i < len(lines):
                k_line = lines[i]
                k_indent = len(k_line) - len(k_line.lstrip())
                if k_indent <= indent:
                    break
                else_block.append(k_line)
                i += 1
            # Now loop until we find no more elifs, then add the else block
            elifs_done = False
            while i < len(lines) and not elifs_done:
                k_line = lines[i]
                k_stripped = k_line.strip()
                if not k_stripped or k_stripped.startswith("#"):
                    result.append(k_line)
                    i += 1
                    continue
                k_indent = len(k_line) - len(k_line.lstrip())
                if k_indent > indent:
                    result.append(k_line)
                    i += 1
                    continue
                if k_indent < indent:
                    # Done with elifs
                    elifs_done = True
                    break
                # Check if it's an elif for this field
                k_m = re.match(r"(elif)\s+(_\w+)\s*==", k_stripped)
                if k_m:
                    # It's an elif, add it and its block
                    result.append(k_line)
                    i += 1
                    while i < len(lines):
                        inner_line = lines[i]
                        inner_indent = len(inner_line) - len(
                            inner_line.lstrip()
                        )
                        if inner_indent <= indent:
                            break
                        result.append(inner_line)
                        i += 1
                elif k_stripped == "else:":
                    # Found the else we want, so just keep this one and skip our saved block
                    else_block = None
                    result.append(k_line)
                    i += 1
                    while i < len(lines):
                        inner_line = lines[i]
                        inner_indent = len(inner_line) - len(
                            inner_line.lstrip()
                        )
                        if inner_indent <= indent:
                            break
                        result.append(inner_line)
                        i += 1
                    elifs_done = True
                else:
                    elifs_done = True
            if else_block:
                result.extend(else_block)
        else:
            result.append(line)
            i += 1
    else:
        result.append(line)
        i += 1

with open("generated/decode_method.py", "w") as f:
    f.write("\n".join(result))
