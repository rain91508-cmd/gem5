#!/usr/bin/env python3
"""
Script to compare PC traces and memory accesses between pyo3_checker.log and pc_trace.txt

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
    """Memory access record"""
    is_write: bool  # True for store, False for load
    addr: int
    data: Optional[int] = None
    size: int = 8


@dataclass
class TraceEntry:
    """Single trace entry with PC and optional memory access"""
    tick: int
    pc: int
    line: str
    mem_access: Optional[MemAccess] = None


def extract_pyo3_traces(log_file: str) -> List[TraceEntry]:
    """
    Extract traces from pyo3_checker.log
    Includes PC and memory access information
    """
    traces = []

    # Patterns
    trace_pattern = re.compile(
        r'(\d+): .*\[PyMTL3\] TRACE: pc=([0-9a-fA-F]+)'
    )
    store_trace_pattern = re.compile(
        r'(\d+): .*\[PyMTL3\] TRACE STORE: pc=([0-9a-fA-F]+)'
    )
    fault_pattern = re.compile(
        r'(\d+): .*\[PyMTL3\] TRACE FAULT: pc=([0-9a-fA-F]+)'
    )
    # DEFERRED LOAD: pc=102b2 rd=11 addr=7fffffffffffff20
    deferred_load_pattern = re.compile(
        r'(\d+): .*\[PyMTL3\] DEFERRED LOAD: pc=([0-9a-fA-F]+) rd=(\d+) addr=([0-9a-fA-F]+)'
    )
    # DEFERRED STORE: pc=103ea addr=102c0 data=...
    deferred_store_pattern = re.compile(
        r'(\d+): .*\[PyMTL3\] DEFERRED STORE: pc=([0-9a-fA-F]+) addr=([0-9a-fA-F]+) data=([0-9a-fA-F]+)'
    )
    load_data_pattern = re.compile(r'load_data=([0-9a-fA-F]+)')

    # Collect memory accesses in order of occurrence
    # Use list of (tick, pc, mem_access) to handle loops with same PC
    mem_access_list: List[Tuple[int, int, MemAccess]] = []

    with open(log_file, 'r') as f:
        for line in f:
            line = line.strip()

            # Deferred load operation (unified for standard and compressed)
            match = deferred_load_pattern.search(line)
            if match:
                tick = int(match.group(1))
                pc = int(match.group(2), 16)
                rd = int(match.group(3))
                addr = int(match.group(4), 16)
                mem_access_list.append((tick, pc, MemAccess(
                    is_write=False, addr=addr, size=8  # Default to 8 bytes
                )))
                continue

            # Deferred store operation (unified for standard and compressed)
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

    # Create a dictionary to track which mem_access index to use for each PC
    pc_mem_indices: Dict[int, List[int]] = {}
    for i, (tick, pc, mem) in enumerate(mem_access_list):
        if pc not in pc_mem_indices:
            pc_mem_indices[pc] = []
        pc_mem_indices[pc].append(i)
    
    # Track next index to use for each PC
    pc_next_index: Dict[int, int] = {}

    # Second pass: collect traces and match with memory accesses
    with open(log_file, 'r') as f:
        for line in f:
            line = line.strip()

            # Regular trace
            match = trace_pattern.search(line)
            if match:
                tick = int(match.group(1))
                pc = int(match.group(2), 16)

                # Get the next memory access for this PC (if any)
                mem_access = None
                if pc in pc_mem_indices:
                    next_idx = pc_next_index.get(pc, 0)
                    if next_idx < len(pc_mem_indices[pc]):
                        mem_idx = pc_mem_indices[pc][next_idx]
                        mem_access = mem_access_list[mem_idx][2]
                        pc_next_index[pc] = next_idx + 1
                
                if mem_access and not mem_access.is_write:
                    # For loads, get data from trace line if available
                    data_match = load_data_pattern.search(line)
                    if data_match:
                        mem_access.data = int(data_match.group(1), 16)

                traces.append(TraceEntry(
                    tick=tick, pc=pc, line=line, mem_access=mem_access
                ))
                continue

            # Store trace
            match = store_trace_pattern.search(line)
            if match:
                tick = int(match.group(1))
                pc = int(match.group(2), 16)

                # Get the next memory access for this PC (if any)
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

            # Fault trace
            match = fault_pattern.search(line)
            if match:
                tick = int(match.group(1))
                pc = int(match.group(2), 16)
                traces.append(TraceEntry(
                    tick=tick, pc=pc, line=line, mem_access=None
                ))

    return traces


def extract_atomic_traces(trace_file: str) -> List[TraceEntry]:
    """
    Extract traces from pc_trace.txt (AtomicSimpleCPU)
    Includes PC and memory access information
    """
    traces = []

    # Pattern: "  1000: system.cpu: T0 : 0x102d0 ... : MemRead :  D=0x... A=0x..."
    # or: "  1000: system.cpu: T0 : 0x102d0 ... : IntAlu :  D=0x..."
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

                # Check for memory access
                mem_access = None

                # Try MemRead
                mem_match = memread_pattern.search(line)
                if mem_match:
                    data = int(mem_match.group(1), 16)
                    addr = int(mem_match.group(2), 16)
                    mem_access = MemAccess(
                        is_write=False, addr=addr, data=data, size=8
                    )
                else:
                    # Try MemWrite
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
    """Compare two memory accesses and return list of mismatch descriptions"""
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

    # Compare data if both have it
    if pyo3_mem.data is not None and atomic_mem.data is not None:
        # Mask data to size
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
    Compare traces between pyo3 and atomic CPU
    Returns True if traces match, False otherwise
    """
    print(f"PyO3 traces: {len(pyo3_traces)} instructions")
    print(f"Atomic traces: {len(atomic_traces)} instructions")
    print()

    if len(pyo3_traces) == 0 or len(atomic_traces) == 0:
        print("ERROR: No traces found in one or both files")
        return False

    min_len = min(len(pyo3_traces), len(atomic_traces))
    mismatches = 0
    mem_mismatches = 0

    print("Comparing traces...")
    print("=" * 80)

    for i in range(min_len):
        pyo3 = pyo3_traces[i]
        atomic = atomic_traces[i]

        pc_match = pyo3.pc == atomic.pc
        mem_match = True

        # Check memory access if both have one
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
            print(f"\nMISMATCH #{mismatches} at instruction {i}:")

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

    print()
    print("=" * 80)

    if len(pyo3_traces) != len(atomic_traces):
        print(f"WARNING: Trace length mismatch!")
        print(f"  PyO3 has {len(pyo3_traces)} instructions")
        print(f"  Atomic has {len(atomic_traces)} instructions")
        print()

    if mismatches == 0:
        print(f"SUCCESS: All {min_len} instructions match!")
        print(f"  - PC traces: MATCH")
        print(f"  - Memory accesses: MATCH")
        return True
    else:
        print(f"FAILED: {mismatches} instruction mismatches found")
        print(f"  - Including {mem_mismatches} memory access mismatches")
        print(f"  - Out of {min_len} compared instructions")
        return False


def print_memory_summary(traces: List[TraceEntry], label: str):
    """Print summary of memory accesses"""
    loads = sum(1 for t in traces if t.mem_access and not t.mem_access.is_write)
    stores = sum(1 for t in traces if t.mem_access and t.mem_access.is_write)
    print(f"  {label}: {loads} loads, {stores} stores")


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
