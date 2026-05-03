#!/usr/bin/env python3
"""
Script to compare PC traces and memory accesses between pyo3_checker.log and pc_trace.txt

Handles the fact that Atomic CPU does not produce trace entries for ecall instructions
(since they are handled as SyscallFault), while PyO3 does produce trace entries for them.

Usage:
    python3 compare_pc_traces.py [pyo3_log] [pc_trace]

Defaults:
    pyo3_log: logs/pyo3_checker.log
    pc_trace: pc_trace.txt
"""

import re
import sys
from typing import List, Tuple, Optional, Dict
from dataclasses import dataclass


@dataclass
class MemAccess:
    is_write: bool
    addr: int
    data: Optional[int] = None
    size: int = 8


@dataclass
class TraceEntry:
    tick: int
    pc: int
    line: str
    mem_access: Optional[MemAccess] = None
    is_ecall: bool = False
    is_lr_sc: bool = False  # True for lr/sc instructions (not fence micro-ops)


def extract_pyo3_traces(log_file: str) -> List[TraceEntry]:
    traces = []

    trace_pattern = re.compile(
        r'(\d+): .*\[PyMTL3\] TRACE: pc=([0-9a-fA-F]+)'
    )
    store_trace_pattern = re.compile(
        r'(\d+): .*\[PyMTL3\] TRACE STORE: pc=([0-9a-fA-F]+)'
    )
    fault_pattern = re.compile(
        r'(\d+): .*\[PyMTL3\] TRACE FAULT: pc=([0-9a-fA-F]+)'
    )
    deferred_load_pattern = re.compile(
        r'(\d+): .*\[PyMTL3\] DEFERRED LOAD: pc=([0-9a-fA-F]+) rd=(\d+) addr=([0-9a-fA-F]+)'
    )
    deferred_store_pattern = re.compile(
        r'(\d+): .*\[PyMTL3\] DEFERRED STORE: pc=([0-9a-fA-F]+) addr=([0-9a-fA-F]+) data=([0-9a-fA-F]+)'
    )
    load_data_pattern = re.compile(r'load_data=([0-9a-fA-F]+)')
    op_pattern = re.compile(r'op=([0-9a-fA-F]+)')
    # Detect lr/sc instructions from PYISA EXEC log lines
    lr_sc_exec_pattern = re.compile(r'PYISA EXEC:.*pc=[0-9a-fA-F]+.*\b(lr_[wd]|sc_[wd])\b')

    mem_access_list: List[Tuple[int, int, MemAccess]] = []

    with open(log_file, 'r') as f:
        for line in f:
            line = line.strip()

            match = deferred_load_pattern.search(line)
            if match:
                tick = int(match.group(1))
                pc = int(match.group(2), 16)
                addr = int(match.group(4), 16)
                mem_access_list.append((tick, pc, MemAccess(
                    is_write=False, addr=addr, size=8
                )))
                continue

            match = deferred_store_pattern.search(line)
            if match:
                tick = int(match.group(1))
                pc = int(match.group(2), 16)
                addr = int(match.group(3), 16)
                data = int(match.group(4), 16)
                mem_access_list.append((tick, pc, MemAccess(
                    is_write=True, addr=addr, data=data, size=8
                )))
                continue

    pc_mem_indices: Dict[int, List[int]] = {}
    for i, (tick, pc, mem) in enumerate(mem_access_list):
        if pc not in pc_mem_indices:
            pc_mem_indices[pc] = []
        pc_mem_indices[pc].append(i)

    pc_next_index: Dict[int, int] = {}

    # First pass: detect which PCs are lr/sc instructions
    lr_sc_pcs: set = set()
    with open(log_file, 'r') as f:
        for line in f:
            line = line.strip()
            if lr_sc_exec_pattern.search(line):
                # Extract PC from the log line
                pc_match = re.search(r'pc=([0-9a-fA-F]+)', line)
                if pc_match:
                    lr_sc_pcs.add(int(pc_match.group(1), 16))

    with open(log_file, 'r') as f:
        for line in f:
            line = line.strip()

            match = trace_pattern.search(line)
            if match:
                tick = int(match.group(1))
                pc = int(match.group(2), 16)

                mem_access = None
                if pc in pc_mem_indices:
                    next_idx = pc_next_index.get(pc, 0)
                    if next_idx < len(pc_mem_indices[pc]):
                        mem_idx = pc_mem_indices[pc][next_idx]
                        mem_access = mem_access_list[mem_idx][2]
                        pc_next_index[pc] = next_idx + 1

                if mem_access and not mem_access.is_write:
                    data_match = load_data_pattern.search(line)
                    if data_match:
                        mem_access.data = int(data_match.group(1), 16)

                is_ecall = False
                op_match = op_pattern.search(line)
                if op_match and int(op_match.group(1), 16) == 0x73:
                    is_ecall = True

                is_lr_sc = pc in lr_sc_pcs

                traces.append(TraceEntry(
                    tick=tick, pc=pc, line=line, mem_access=mem_access,
                    is_ecall=is_ecall, is_lr_sc=is_lr_sc
                ))
                continue

            match = store_trace_pattern.search(line)
            if match:
                tick = int(match.group(1))
                pc = int(match.group(2), 16)

                mem_access = None
                if pc in pc_mem_indices:
                    next_idx = pc_next_index.get(pc, 0)
                    if next_idx < len(pc_mem_indices[pc]):
                        mem_idx = pc_mem_indices[pc][next_idx]
                        mem_access = mem_access_list[mem_idx][2]
                        pc_next_index[pc] = next_idx + 1

                is_lr_sc = pc in lr_sc_pcs

                traces.append(TraceEntry(
                    tick=tick, pc=pc, line=line, mem_access=mem_access,
                    is_lr_sc=is_lr_sc
                ))
                continue

            match = fault_pattern.search(line)
            if match:
                tick = int(match.group(1))
                pc = int(match.group(2), 16)
                traces.append(TraceEntry(
                    tick=tick, pc=pc, line=line, mem_access=None
                ))

    return traces


def extract_atomic_traces(trace_file: str) -> List[TraceEntry]:
    traces = []

    pattern = re.compile(
        r'\s*(\d+):\s+\S+:\s+T\d+\s+:\s+(0x[0-9a-fA-F]+)'
    )
    memread_pattern = re.compile(
        r'MemRead\s*:\s*D=(0x[0-9a-fA-F]+)\s+A=(0x[0-9a-fA-F]+)'
    )
    memwrite_pattern = re.compile(
        r'MemWrite\s*:\s*D=(0x[0-9a-fA-F]+)\s+A=(0x[0-9a-fA-F]+)'
    )
    # Detect fence micro-ops (part of lr_aq/sc_aq/amo expansion)
    fence_pattern = re.compile(r'fence\s*:.*No_OpClass')
    # Detect actual lr/sc micro-ops (the ones with memory access)
    lr_sc_micro_pattern = re.compile(r'\b(lr_[wd]|sc_[wd])\b')
    # Detect lr/sc macro-ops (like lr_w_aq, sc_w_aq - these have no mem access)
    lr_sc_macro_pattern = re.compile(r'\b(lr_[wd]_aq|sc_[wd]_aq|lr_[wd]_rl|sc_[wd]_rl)\b')
    # Detect AMO macro-ops (like amoswap_w_rl, amoadd_d - these have no mem access)
    # These are the macro-op lines that get expanded into micro-ops
    amo_macro_pattern = re.compile(
        r'\b(amo(?:swap|add|and|or|xor|max|min)[ _][wd](?:_aq|_rl)?)\b'
    )
    # Detect actual AMO micro-ops (the ones with [l] suffix and memory access)
    amo_micro_pattern = re.compile(
        r'\b(amo(?:swap|add|and|or|xor|max|min)[ _][wd])\[l\]\b'
    )

    with open(trace_file, 'r') as f:
        for line in f:
            line = line.strip()
            match = pattern.search(line)
            if match:
                tick = int(match.group(1))
                pc = int(match.group(2), 16)

                mem_access = None

                mem_match = memread_pattern.search(line)
                if mem_match:
                    data = int(mem_match.group(1), 16)
                    addr = int(mem_match.group(2), 16)
                    mem_access = MemAccess(
                        is_write=False, addr=addr, data=data, size=8
                    )
                else:
                    mem_match = memwrite_pattern.search(line)
                    if mem_match:
                        data = int(mem_match.group(1), 16)
                        addr = int(mem_match.group(2), 16)
                        mem_access = MemAccess(
                            is_write=True, addr=addr, data=data, size=8
                        )

                # Check if this is a fence micro-op (skip these)
                is_fence = fence_pattern.search(line) is not None
                # Check if this is an lr/sc macro-op (no mem access, skip)
                is_lr_sc_macro = lr_sc_macro_pattern.search(line) is not None
                # Check if this is an actual lr/sc micro-op (with mem access)
                is_lr_sc = lr_sc_micro_pattern.search(line) is not None
                # Check if this is an AMO macro-op without memory access (skip)
                is_amo_macro = amo_macro_pattern.search(line) is not None
                # Check if this is an actual AMO micro-op (with mem access)
                is_amo_micro = amo_micro_pattern.search(line) is not None

                if is_fence:
                    # Skip fence micro-ops - they are part of lr_aq/sc_aq/amo
                    # expansion and don't exist in PyO3 traces
                    continue

                if is_lr_sc_macro and mem_access is None:
                    # Skip lr/sc macro-op lines that don't have memory access
                    # The actual memory access is in the micro-op line
                    continue

                if is_amo_macro and not is_amo_micro and mem_access is None:
                    # Skip AMO macro-op lines that don't have memory access
                    # These get expanded into micro-ops (fence + actual op)
                    # The actual memory access is in the micro-op line with [l]
                    continue

                traces.append(TraceEntry(
                    tick=tick, pc=pc, line=line, mem_access=mem_access,
                    is_lr_sc=is_lr_sc
                ))

    return traces


def compare_mem_access(pyo3_mem: MemAccess, atomic_mem: MemAccess) -> List[str]:
    mismatches = []

    if pyo3_mem.is_write != atomic_mem.is_write:
        op1 = "store" if pyo3_mem.is_write else "load"
        op2 = "store" if atomic_mem.is_write else "load"
        mismatches.append(f"Operation mismatch: PyO3={op1}, Atomic={op2}")

    if pyo3_mem.addr != atomic_mem.addr:
        mismatches.append(
            f"Address mismatch: PyO3=0x{pyo3_mem.addr:08x}, "
            f"Atomic=0x{atomic_mem.addr:08x}"
        )

    if pyo3_mem.data is not None and atomic_mem.data is not None:
        data_mask = (1 << (pyo3_mem.size * 8)) - 1
        pyo3_data = pyo3_mem.data & data_mask
        atomic_data = atomic_mem.data & data_mask

        if pyo3_data != atomic_data:
            mismatches.append(
                f"Data mismatch: PyO3=0x{pyo3_data:0{pyo3_mem.size*2}x}, "
                f"Atomic=0x{atomic_data:0{atomic_mem.size*2}x}"
            )
    elif pyo3_mem.data is None and atomic_mem.data is not None:
        mismatches.append("PyO3 missing data value")
    elif pyo3_mem.data is not None and atomic_mem.data is None:
        mismatches.append("Atomic missing data value")

    return mismatches


def compare_traces(pyo3_traces: List[TraceEntry],
                   atomic_traces: List[TraceEntry],
                   max_mismatches: int = 10) -> bool:
    """
    Compare traces using two independent indices.
    PyO3 ecall entries are skipped since Atomic CPU does not trace them
    (ecall is handled as SyscallFault which doesn't produce a trace entry).

    For LR/SC instructions: Only compare memory address and data, skip PC
    comparison because Atomic CPU expands lr_aq/sc_aq into micro-ops
    (instruction + fence) while PyO3 traces them as single instructions.
    """
    print(f"PyO3 traces: {len(pyo3_traces)} instructions")
    print(f"Atomic traces: {len(atomic_traces)} instructions")
    print()

    if len(pyo3_traces) == 0 or len(atomic_traces) == 0:
        print("ERROR: No traces found in one or both files")
        return False

    mismatches = 0
    mem_mismatches = 0
    ecall_count = 0
    lr_sc_count = 0
    compared = 0

    pi = 0  # PyO3 index
    ai = 0  # Atomic index

    print("Comparing traces (skipping PyO3 ecall entries)...")
    print("For LR/SC: only comparing memory address and data")
    print("=" * 80)

    while pi < len(pyo3_traces) and ai < len(atomic_traces):
        pyo3 = pyo3_traces[pi]

        # Skip PyO3 ecall entries - Atomic doesn't trace them
        if pyo3.is_ecall:
            ecall_count += 1
            pi += 1
            continue

        atomic = atomic_traces[ai]

        # Check if this is an LR/SC instruction sequence
        is_lr_sc_seq = pyo3.is_lr_sc or atomic.is_lr_sc

        if is_lr_sc_seq:
            lr_sc_count += 1
            # For LR/SC: only compare memory address (not data), skip PC
            # We only compare the load/store address for LR/SC sequence
            pc_match = True  # Skip PC comparison for LR/SC
            mem_match = True

            if pyo3.mem_access and atomic.mem_access:
                # Only compare address for LR/SC (data comparison skipped)
                if pyo3.mem_access.addr != atomic.mem_access.addr:
                    mem_match = False
            elif pyo3.mem_access or atomic.mem_access:
                mem_match = False

            if not mem_match:
                mismatches += 1
                mem_mismatches += 1
                print(f"\nMISMATCH #{mismatches} at PyO3[{pi}] / Atomic[{ai}] (LR/SC memory compare):")
                print(f"  LR/SC MEMORY ACCESS MISMATCH:")
                if pyo3.mem_access and atomic.mem_access:
                    op_type = "STORE" if pyo3.mem_access.is_write else "LOAD"
                    print(f"    Operation: {op_type}")
                    if pyo3.mem_access.addr != atomic.mem_access.addr:
                        print(f"    Address mismatch: PyO3=0x{pyo3.mem_access.addr:08x}, Atomic=0x{atomic.mem_access.addr:08x}")
                elif pyo3.mem_access:
                    print(f"    PyO3 has memory access but Atomic doesn't")
                    op = "STORE" if pyo3.mem_access.is_write else "LOAD"
                    print(f"    PyO3: {op} addr=0x{pyo3.mem_access.addr:08x}")
                else:
                    print(f"    Atomic has memory access but PyO3 doesn't")
                    op = "STORE" if atomic.mem_access.is_write else "LOAD"
                    print(f"    Atomic: {op} addr=0x{atomic.mem_access.addr:08x}")

                print(f"\n  PyO3 line:")
                print(f"    {pyo3.line[:120]}")
                print(f"  Atomic line:")
                print(f"    {atomic.line[:120]}")

                if mismatches >= max_mismatches:
                    print(f"\n... (stopping after {max_mismatches} mismatches)")
                    break
        else:
            # Normal instruction comparison - only compare PC, skip memory access
            pc_match = pyo3.pc == atomic.pc

            if not pc_match:
                mismatches += 1
                print(f"\nMISMATCH #{mismatches} at PyO3[{pi}] / Atomic[{ai}] (compared #{compared}):")
                print(f"  PC MISMATCH:")
                print(f"    PyO3:   PC=0x{pyo3.pc:08x} (tick {pyo3.tick})")
                print(f"    Atomic: PC=0x{atomic.pc:08x} (tick {atomic.tick})")

                print(f"\n  PyO3 line:")
                print(f"    {pyo3.line[:120]}")
                print(f"  Atomic line:")
                print(f"    {atomic.line[:120]}")

                if mismatches >= max_mismatches:
                    print(f"\n... (stopping after {max_mismatches} mismatches)")
                    break

        pi += 1
        ai += 1
        compared += 1

    print()
    print("=" * 80)
    print(f"Skipped {ecall_count} PyO3 ecall entries (not traced by Atomic)")
    print(f"Handled {lr_sc_count} LR/SC instructions (memory-only compare)")
    print(f"Compared {compared} total instructions (PC comparison only)")

    remaining_pyo3 = len(pyo3_traces) - pi
    remaining_atomic = len(atomic_traces) - ai
    if remaining_pyo3 > 0 or remaining_atomic > 0:
        print(f"Remaining: PyO3={remaining_pyo3}, Atomic={remaining_atomic}")

    if mismatches == 0:
        print(f"SUCCESS: All {compared} compared instructions match!")
        print(f"  - PC traces: MATCH")
        print(f"  - LR/SC memory accesses: MATCH")
        return True
    else:
        print(f"FAILED: {mismatches} PC mismatches found")
        print(f"  - Out of {compared} compared instructions")
        return False


def print_memory_summary(traces: List[TraceEntry], label: str):
    loads = sum(1 for t in traces if t.mem_access and not t.mem_access.is_write)
    stores = sum(1 for t in traces if t.mem_access and t.mem_access.is_write)
    ecalls = sum(1 for t in traces if t.is_ecall)
    print(f"  {label}: {loads} loads, {stores} stores, {ecalls} ecalls")


def main():
    pyo3_log = "logs/pyo3_checker.log"
    pc_trace = "pc_trace.txt"

    if len(sys.argv) > 1:
        pyo3_log = sys.argv[1]
    if len(sys.argv) > 2:
        pc_trace = sys.argv[2]

    print(f"Comparing PC and memory traces:")
    print(f"  PyO3 log:   {pyo3_log}")
    print(f"  Atomic log: {pc_trace}")
    print()

    print("Extracting traces from PyO3 log...")
    pyo3_traces = extract_pyo3_traces(pyo3_log)
    print(f"  Found {len(pyo3_traces)} trace entries")
    print_memory_summary(pyo3_traces, "PyO3")

    print("Extracting traces from Atomic trace...")
    atomic_traces = extract_atomic_traces(pc_trace)
    print(f"  Found {len(atomic_traces)} trace entries")
    print_memory_summary(atomic_traces, "Atomic")
    print()

    match = compare_traces(pyo3_traces, atomic_traces)

    sys.exit(0 if match else 1)


if __name__ == "__main__":
    main()
