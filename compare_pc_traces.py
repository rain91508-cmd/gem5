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

                traces.append(TraceEntry(
                    tick=tick, pc=pc, line=line, mem_access=mem_access,
                    is_ecall=is_ecall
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

                traces.append(TraceEntry(
                    tick=tick, pc=pc, line=line, mem_access=mem_access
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

                traces.append(TraceEntry(
                    tick=tick, pc=pc, line=line, mem_access=mem_access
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
    compared = 0

    pi = 0  # PyO3 index
    ai = 0  # Atomic index

    print("Comparing traces (skipping PyO3 ecall entries)...")
    print("=" * 80)

    while pi < len(pyo3_traces) and ai < len(atomic_traces):
        pyo3 = pyo3_traces[pi]

        # Skip PyO3 ecall entries - Atomic doesn't trace them
        if pyo3.is_ecall:
            ecall_count += 1
            pi += 1
            continue

        atomic = atomic_traces[ai]

        pc_match = pyo3.pc == atomic.pc
        mem_match = True

        if pyo3.mem_access and atomic.mem_access:
            mem_diffs = compare_mem_access(pyo3.mem_access, atomic.mem_access)
            if mem_diffs:
                mem_match = False
                mem_mismatches += 1
        elif pyo3.mem_access and not atomic.mem_access:
            mem_match = False
            mem_mismatches += 1
        elif not pyo3.mem_access and atomic.mem_access:
            mem_match = False
            mem_mismatches += 1

        if not pc_match or not mem_match:
            mismatches += 1
            print(f"\nMISMATCH #{mismatches} at PyO3[{pi}] / Atomic[{ai}] (compared #{compared}):")

            if not pc_match:
                print(f"  PC MISMATCH:")
                print(f"    PyO3:   PC=0x{pyo3.pc:08x} (tick {pyo3.tick})")
                print(f"    Atomic: PC=0x{atomic.pc:08x} (tick {atomic.tick})")

            if not mem_match:
                print(f"  MEMORY ACCESS MISMATCH:")
                if pyo3.mem_access and atomic.mem_access:
                    op_type = "STORE" if pyo3.mem_access.is_write else "LOAD"
                    print(f"    Operation: {op_type}")
                    for diff in compare_mem_access(pyo3.mem_access, atomic.mem_access):
                        print(f"    - {diff}")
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

        pi += 1
        ai += 1
        compared += 1

    print()
    print("=" * 80)
    print(f"Skipped {ecall_count} PyO3 ecall entries (not traced by Atomic)")
    print(f"Compared {compared} non-ecall instructions")

    remaining_pyo3 = len(pyo3_traces) - pi
    remaining_atomic = len(atomic_traces) - ai
    if remaining_pyo3 > 0 or remaining_atomic > 0:
        print(f"Remaining: PyO3={remaining_pyo3}, Atomic={remaining_atomic}")

    if mismatches == 0:
        print(f"SUCCESS: All {compared} compared instructions match!")
        print(f"  - PC traces: MATCH")
        print(f"  - Memory accesses: MATCH")
        return True
    else:
        print(f"FAILED: {mismatches} instruction mismatches found")
        print(f"  - Including {mem_mismatches} memory access mismatches")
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
