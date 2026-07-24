#!/usr/bin/env python3
"""Diff Spike gold trace vs CL commit log.

Parses both into ordered lists of (PC, [(reg, value), ...]) per retired
instruction, then walks in lockstep to find the FIRST divergence
(PC mismatch, missing/extra reg write, or value mismatch).

Spike line forms:
  core   0: 0xPC (enc) mnemonic ...        # instruction
  core   0: 3 0xPC (enc) xREG 0xVAL         # register writeback (optional)
  core   0: 3 0xPC (enc) xREG 0xVAL mem 0x.. # memory + reg
  core   0: 0 0xPC (enc) xREG 0xVAL         # alternate writeback format
  core   0: 0 0xPC (enc) c###_name 0xVAL    # CSR writeback (ignored)
CL commit log forms:
  core 0: 0xPC seq=N
  core 0: 0 0xPC xREG 0xVAL  (name=P..)

Usage:
    python3 tools/diag/diff_spike.py \
        --spike spike-traces/rv64ui-p-add.trace \
        --cl /tmp/cl_commit.log
"""
import argparse
import re
import sys


def parse_spike(path):
    """Return list of (pc, [(reg, val), ...]) from Spike gold trace.

    Spike commit-log line forms:
      core 0: 0xPC (enc) mnemonic ...          # instruction
      core 0: <d> 0xPC (enc) xREG 0xVAL         # int register writeback (d=0 or 3)
      core 0: <d> 0xPC (enc) xREG 0xVAL mem 0x. # memory + reg
      core 0: <d> 0xPC (enc) c###_name 0xVAL    # CSR writeback (ignored)
      core 0: >>>>  ...                          # marker (skip)

    An instruction line has 0x immediately after 'core 0:'; a writeback
    line has a single digit then a space then 0x.
    """
    inst_re = re.compile(r"^core\s+0:\s+0x([0-9a-f]+)\s+\(0x[0-9a-f]+\)\s+\S")
    wb_re = re.compile(
        r"^core\s+0:\s+\d\s+0x([0-9a-f]+)\s+\(0x[0-9a-f]+\)\s+x(\d+)\s+0x([0-9a-f]+)"
    )
    out = []
    cur_pc = None
    cur_wb = []
    started = False  # skip spike boot stub until 0x80000000
    with open(path) as f:
        for line in f:
            line = line.rstrip()
            if not started:
                m = inst_re.match(line)
                if m and int(m.group(1), 16) == 0x80000000:
                    started = True
                else:
                    continue
            m = wb_re.match(line)
            if m:
                pc = int(m.group(1), 16)
                reg = int(m.group(2))
                val = int(m.group(3), 16)
                if cur_pc is not None and pc == cur_pc:
                    cur_wb.append((reg, val))
                continue
            m = inst_re.match(line)
            if m:
                pc = int(m.group(1), 16)
                if cur_pc is not None:
                    out.append((cur_pc, cur_wb))
                cur_pc = pc
                cur_wb = []
                continue
    if cur_pc is not None:
        out.append((cur_pc, cur_wb))
    return out


def parse_cl(path):
    """Return list of (pc, [(reg, val), ...]) from CL commit log."""
    inst_re = re.compile(r"^core 0: 0x([0-9a-f]+) seq=\d+")
    wb_re = re.compile(r"^core 0: 0 0x([0-9a-f]+) x(\d+) 0x([0-9a-f]+)")
    out = []
    cur_pc = None
    cur_wb = []
    with open(path) as f:
        for line in f:
            line = line.rstrip()
            m = wb_re.match(line)
            if m:
                pc = int(m.group(1), 16)
                reg = int(m.group(2))
                val = int(m.group(3), 16)
                if cur_pc is not None and pc == cur_pc:
                    cur_wb.append((reg, val))
                continue
            m = inst_re.match(line)
            if m:
                pc = int(m.group(1), 16)
                if cur_pc is not None:
                    out.append((cur_pc, cur_wb))
                cur_pc = pc
                cur_wb = []
                continue
    if cur_pc is not None:
        out.append((cur_pc, cur_wb))
    return out


def main():
    parser = argparse.ArgumentParser(
        description="Diff Spike gold trace vs CL commit log"
    )
    parser.add_argument(
        "--spike", required=True, help="path to Spike gold trace (.trace)"
    )
    parser.add_argument(
        "--cl",
        required=True,
        help="path to CL commit log (from commit_log.py)",
    )
    args = parser.parse_args()

    sp = parse_spike(args.spike)
    cl = parse_cl(args.cl)
    print(f"Spike instructions: {len(sp)}")
    print(f"CL instructions:   {len(cl)}")
    n = min(len(sp), len(cl))
    for i in range(n):
        sp_pc, sp_wb = sp[i]
        cl_pc, cl_wb = cl[i]
        if sp_pc != cl_pc:
            prev_sp = sp[i - 1][0] if i > 0 else None
            print(f"\n*** DIVERGENCE at instruction #{i+1}: PC mismatch ***")
            print(
                f"  prev PC = 0x{prev_sp:08x}"
                if prev_sp is not None
                else "  (first)"
            )
            print(f"  Spike PC = 0x{sp_pc:08x}  wb={sp_wb}")
            print(f"  CL    PC = 0x{cl_pc:08x}  wb={cl_wb}")
            print("  --- context (Spike) ---")
            for j in range(max(0, i - 3), min(len(sp), i + 3)):
                mark = " >>" if j == i else ""
                print(f"    [{j+1}] 0x{sp[j][0]:08x} wb={sp[j][1]}{mark}")
            print("  --- context (CL) ---")
            for j in range(max(0, i - 3), min(len(cl), i + 3)):
                mark = " >>" if j == i else ""
                print(f"    [{j+1}] 0x{cl[j][0]:08x} wb={cl[j][1]}{mark}")
            return
        # same PC: compare writebacks
        sp_d = dict(sp_wb)
        cl_d = dict(cl_wb)
        all_regs = set(sp_d) | set(cl_d)
        diffs = []
        for r in sorted(all_regs):
            sv = sp_d.get(r)
            cv = cl_d.get(r)
            if sv != cv:
                diffs.append((r, sv, cv))
        if diffs:
            print(
                f"\n*** DIVERGENCE at instruction #{i+1}: "
                f"PC=0x{sp_pc:08x} reg value mismatch ***"
            )
            for r, sv, cv in diffs:
                ss = f"0x{sv:x}" if sv is not None else "MISSING"
                cs = f"0x{cv:x}" if cv is not None else "MISSING"
                print(f"  x{r}: spike={ss}  cl={cs}")
            print("  --- context (Spike wb) ---")
            for j in range(max(0, i - 3), min(len(sp), i + 3)):
                mark = " >>" if j == i else ""
                print(f"    [{j+1}] 0x{sp[j][0]:08x} wb={sp[j][1]}{mark}")
            print("  --- context (CL wb) ---")
            for j in range(max(0, i - 3), min(len(cl), i + 3)):
                mark = " >>" if j == i else ""
                print(f"    [{j+1}] 0x{cl[j][0]:08x} wb={cl[j][1]}{mark}")
            return

    print(
        f"\nNo divergence in first {n} instructions. "
        f"(lengths: spike={len(sp)} cl={len(cl)})"
    )


if __name__ == "__main__":
    main()
