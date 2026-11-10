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

    Spike --log-commits format: each line is one committed instruction.
      core 0: <d> 0xPC (0xenc)                      # no writeback
      core 0: <d> 0xPC (0xenc) xREG 0xVAL           # int register writeback
      core 0: <d> 0xPC (0xenc) xREG 0xVAL mem 0x.   # memory + reg
      core 0: <d> 0xPC (0xenc) c###_name 0xVAL      # CSR writeback (ignored)
      core 0: >>>>  ...                               # marker (skip)
    """
    # Matches any Spike commit line, capturing PC
    line_re = re.compile(
        r"^core\s+0:\s+\d\s+0x([0-9a-f]+)\s+\(0x[0-9a-f]+\)"
    )
    # Matches writeback (subset of line_re), capturing reg+val
    wb_re = re.compile(
        r"^core\s+0:\s+\d\s+0x([0-9a-f]+)\s+\(0x[0-9a-f]+\)\s+x(\d+)\s+0x([0-9a-f]+)"
    )
    out = []
    started = False  # skip spike boot stub until 0x80000000
    with open(path) as f:
        for line in f:
            line = line.rstrip()
            m = line_re.match(line)
            if not m:
                continue
            pc = int(m.group(1), 16)
            if not started:
                if pc == 0x80000000:
                    started = True
                else:
                    continue
            # Extract writeback (if any)
            wb = []
            mwb = wb_re.match(line)
            if mwb:
                reg = int(mwb.group(2))
                val = int(mwb.group(3), 16)
                wb.append((reg, val))
            out.append((pc, wb))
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

    def _same(a, b):
        """Same PC and same writeback set (order-insensitive)."""
        return a[0] == b[0] and dict(a[1]) == dict(b[1])

    def _realigns(sp_at, cl_at):
        """The shifted streams agree now and one entry on (2-entry check)
        — accept a one-entry shift ONLY then, never past a real divergence."""
        if not _same(sp[sp_at], cl[cl_at]):
            return False
        if sp_at + 1 >= len(sp) or cl_at + 1 >= len(cl):
            return True
        return _same(sp[sp_at + 1], cl[cl_at + 1])

    trap_skips = []
    si = ci = 0
    while si < len(sp) and ci < len(cl):
        if not _same(sp[si], cl[ci]):
            # Known commit_log artifact: a trap-taking instruction RETIRES
            # in the CL ROB log but is absent from Spike's commit log (Spike
            # logs the trap, not the instruction), so the streams shift by
            # one entry per trap.  Align the shift ONLY when the streams
            # realign immediately — anything else is a real divergence and
            # is reported below.  Skipped entries are printed at the end.
            if ci + 1 < len(cl) and _realigns(si, ci + 1):
                trap_skips.append(cl[ci])
                ci += 1
                continue
            if si + 1 < len(sp) and _realigns(si + 1, ci):
                trap_skips.append(sp[si])
                si += 1
                continue
        sp_pc, sp_wb = sp[si]
        cl_pc, cl_wb = cl[ci]
        if sp_pc != cl_pc:
            prev_sp = sp[si - 1][0] if si > 0 else None
            print(f"\n*** DIVERGENCE at instruction #{si+1}: PC mismatch ***")
            print(
                f"  prev PC = 0x{prev_sp:08x}"
                if prev_sp is not None
                else "  (first)"
            )
            print(f"  Spike PC = 0x{sp_pc:08x}  wb={sp_wb}")
            print(f"  CL    PC = 0x{cl_pc:08x}  wb={cl_wb}")
            print("  --- context (Spike) ---")
            for j in range(max(0, si - 3), min(len(sp), si + 3)):
                mark = " >>" if j == si else ""
                print(f"    [{j+1}] 0x{sp[j][0]:08x} wb={sp[j][1]}{mark}")
            print("  --- context (CL) ---")
            for j in range(max(0, ci - 3), min(len(cl), ci + 3)):
                mark = " >>" if j == ci else ""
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
                f"\n*** DIVERGENCE at instruction #{si+1}: "
                f"PC=0x{sp_pc:08x} reg value mismatch ***"
            )
            for r, sv, cv in diffs:
                ss = f"0x{sv:x}" if sv is not None else "MISSING"
                cs = f"0x{cv:x}" if cv is not None else "MISSING"
                print(f"  x{r}: spike={ss}  cl={cs}")
            print("  --- context (Spike wb) ---")
            for j in range(max(0, si - 3), min(len(sp), si + 3)):
                mark = " >>" if j == si else ""
                print(f"    [{j+1}] 0x{sp[j][0]:08x} wb={sp[j][1]}{mark}")
            print("  --- context (CL wb) ---")
            for j in range(max(0, ci - 3), min(len(cl), ci + 3)):
                mark = " >>" if j == ci else ""
                print(f"    [{j+1}] 0x{cl[j][0]:08x} wb={cl[j][1]}{mark}")
            return
        si += 1
        ci += 1

    print(
        f"\nNo divergence in first {min(si, ci)} instructions. "
        f"(lengths: spike={len(sp)} cl={len(cl)}; compared {si}/{ci} "
        f"after artifact alignment)"
    )
    if trap_skips:
        print(
            f"trap-retire artifact: {len(trap_skips)} entr"
            f"{'y' if len(trap_skips) == 1 else 'ies'} aligned away "
            f"(commit_log logs trap-taking retirements Spike omits):"
        )
        for pc, wb in trap_skips:
            print(f"  [artifact] 0x{pc:08x} wb={wb}")


if __name__ == "__main__":
    main()
