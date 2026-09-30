#!/usr/bin/env python3
"""Emit a CL commit log for a riscv-test ELF, comparable to Spike's gold trace.

Usage:
    python3 tools/diag/commit_log.py [--test rv64ui-p-add] [--max-cycles 960]

Each committed instruction prints (matching Spike's format for easy diff):
  core 0: 0xPC seq=S
  core 0: 0 0xPC xREG 0xVAL  (name=REG)

Captures the ROB head entry BEFORE sim_tick(); after the tick, if cmtSN
advanced, the captured head instruction committed.
"""
import argparse
import os
import random
import sys

# Match pytest conftest's reset_pymtl3_test_state fixture: reset_test_state
# (if available) + PYMTL3_SEED env var (default to seed=42 for determinism).
from pymtl3.dsl.Component import Component

if hasattr(Component, "reset_test_state"):
    Component.reset_test_state()
_seed = os.environ.get("PYMTL3_SEED", "42")
random.seed(int(_seed))

# --- Path setup: find the pymtl3 directory ---
_HERE = os.path.dirname(os.path.abspath(__file__))
# tools/diag/ -> ../../pymtl3/
# PYO3_PYMTL3_COPY points tools at an isolated copy (see tools/make_pymtl3_copy.sh).
PYMTL3_DIR = os.environ.get("PYO3_PYMTL3_COPY") or os.path.abspath(
    os.path.join(_HERE, "..", "..", "pymtl3")
)
if os.environ.get("PYO3_PYMTL3_COPY"):
    print(f"[pymtl3] using COPY : {PYMTL3_DIR}")
else:
    print(f"[pymtl3] using ORIGINAL: {PYMTL3_DIR}")
sys.path.insert(0, PYMTL3_DIR)
sys.path.insert(0, os.path.join(PYMTL3_DIR, "pyisa"))
sys.path.insert(0, os.path.join(PYMTL3_DIR, "pyisa", "out"))

# riscv-tests ELFs live at <pyo3>/riscv-tests/isa/ — tools/diag/../../
RISCV_TESTS_DIR = os.path.abspath(
    os.path.join(_HERE, "..", "..", "riscv-tests", "isa")
)

from o3_testbench.o3_core_bare_metal_tb_cl import (
    O3CoreBareMetalTbCL,
    read_elf_entry,
)
from pymtl3 import DefaultPassGroup

# IntRegClass arch-reg index -> RISC-V name (for readability)
RV_NAMES = {
    0: "zero",
    1: "ra",
    2: "sp",
    3: "gp",
    4: "tp",
    5: "t0",
    6: "t1",
    7: "t2",
    8: "s0",
    9: "s1",
    10: "a0",
    11: "a1",
    12: "a2",
    13: "a3",
    14: "a4",
    15: "a5",
    16: "a6",
    17: "a7",
    18: "s2",
    19: "s3",
    20: "s4",
    21: "s5",
}


def main():
    parser = argparse.ArgumentParser(
        description="Generate CL commit log comparable to Spike gold trace"
    )
    parser.add_argument(
        "--test",
        default="rv64ui-p-add",
        help="riscv-tests ISA test name (default: rv64ui-p-add)",
    )
    parser.add_argument(
        "--max-cycles",
        type=int,
        default=960,
        help="max simulation cycles (default: 960)",
    )
    parser.add_argument(
        "--elf",
        default=None,
        help="path to ELF binary (overrides --test lookup)",
    )
    parser.add_argument(
        "--exit-addr",
        type=lambda x: int(x, 0),
        default=0x80001000,
        help="exit address for magic-store detection",
    )
    parser.add_argument(
        "--l2",
        type=int,
        default=None,
        help="build the core with cfg_l2_enable and this predict_latency "
        "(>= 1); omit for the one-cycle configuration",
    )
    args = parser.parse_args()

    if args.elf:
        elf_path = args.elf
    else:
        elf_path = os.path.join(RISCV_TESTS_DIR, args.test)

    if not os.path.isfile(elf_path):
        print(f"ERROR: ELF not found: {elf_path}", file=sys.stderr)
        sys.exit(1)

    if args.l2 is not None and args.l2 < 1:
        print(f"ERROR: --l2 takes the predict latency (>= 1), got {args.l2}",
              file=sys.stderr)
        sys.exit(1)
    core_over = (
        {"cfg_l2_enable": True, "cfg_predict_latency": args.l2}
        if args.l2 is not None
        else {}
    )

    elf_entry = read_elf_entry(elf_path)
    dut = O3CoreBareMetalTbCL(
        exit_addr=args.exit_addr,
        max_threads=1,
        max_cycles=args.max_cycles,
        cfg_initial_pc=elf_entry,
        mem_latency=0,
        tlb_latency=0,
        **core_over,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.wire_handlers()
    dut.load_elf(elf_path)

    commit = dut.core.control.commit
    rob = dut.core.control.rob
    prf = dut.core.iew.phys_reg_file
    prev_cmt_sn = commit._state_last_committed_seqnum[0]
    print(f"=== CL commit log ({os.path.basename(elf_path)}) ===", flush=True)
    for cycle in range(1, args.max_cycles):
        if dut.halted:
            print(f"# HALTED cyc={cycle} exit={dut.exit_code}", flush=True)
            break
        # Capture ROB head BEFORE the tick (commit reads head, retires it).
        head_info = None
        if rob._state_count[0] > 0:
            hp = rob._state_head_ptr[0] % rob._cfg_rob_size
            entry = rob._state_rob_entries[hp]
            dests = []
            for d in range(entry.num_dests):
                fr = entry.flat_dest_reg[d]
                cls = fr.reg_class
                idx = fr.index
                pr = entry.phys_dest_reg[d]
                pval = prf.state_int[pr.flat_index] & 0xFFFFFFFFFFFFFFFF
                dests.append((cls, idx, pr.flat_index, pval))
            head_info = (entry.pc, entry.seqnum, dests)
        dut.sim_tick()
        cmt_sn = commit._state_last_committed_seqnum[0]
        if cmt_sn != prev_cmt_sn and head_info is not None:
            pc, seq, dests = head_info
            print(f"core 0: 0x{pc:08x} seq={seq}", flush=True)
            for cls, idx, pid, pval in dests:
                if cls == 0 and idx < 32:  # IntRegClass
                    nm = RV_NAMES.get(idx, f"x{idx}")
                    print(
                        f"core 0: 0 0x{pc:08x} x{idx} 0x{pval:016x}  "
                        f"({nm}=P{pid})",
                        flush=True,
                    )
        prev_cmt_sn = cmt_sn


if __name__ == "__main__":
    main()
