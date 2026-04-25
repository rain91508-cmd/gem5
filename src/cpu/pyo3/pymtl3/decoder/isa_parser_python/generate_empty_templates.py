#!/usr/bin/env python3

import os
import re


def generate_empty_templates():
    # First, collect all template names
    template_names = set()
    pattern = re.compile(r"def template (\w+)")

    # Check all .isa files
    isa_dir = "/home/cp/gem5/src/arch/riscv/isa"
    for root, _, files in os.walk(isa_dir):
        for file in files:
            if file.endswith(".isa"):
                filepath = os.path.join(root, file)
                try:
                    with open(filepath, encoding="utf-8") as f:
                        content = f.read()
                        matches = pattern.findall(content)
                        for name in matches:
                            template_names.add(name)
                except Exception as e:
                    print(f"Warning: Couldn't read {filepath}: {e}")

    # Now, create a single templates.isa file with all empty templates
    output_dir = "/home/cp/gem5/src/cpu/pyo3/pymtl3/decoder/isa_parser_python/python_templates"
    output_file = os.path.join(output_dir, "templates.isa")

    with open(output_file, "w", encoding="utf-8") as f:
        for name in sorted(template_names):
            f.write(f"def template {name} {{{{\n")
            f.write(f"}}}}\n;\n\n")

    print(f"Generated {len(template_names)} empty templates in {output_file}")


if __name__ == "__main__":
    generate_empty_templates()
