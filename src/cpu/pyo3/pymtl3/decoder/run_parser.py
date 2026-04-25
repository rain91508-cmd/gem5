#!/usr/bin/env python3
import os
import sys

# Add the isa_parser_python directory to the path
sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), "isa_parser_python")
)

from isa_parser import ISAParser


def main():
    # Set up paths
    riscv_isa_dir = "/home/cp/gem5/src/arch/riscv/isa"
    main_isa_file = os.path.join(riscv_isa_dir, "main.isa")
    output_dir = os.path.join(os.path.dirname(__file__), "generated")

    # Create output directory if it doesn't exist
    os.makedirs(output_dir, exist_ok=True)

    # Create and run the parser
    parser = ISAParser(output_dir, verbose=True)

    # Parse the main isa file
    print("Parsing ISA...")
    parser.parse_file(main_isa_file)

    # Write the top-level files
    print("Writing generated files...")
    parser.write_top_level_files()

    print("Done!")


if __name__ == "__main__":
    main()
