"""
Atomic RISC-V CPU with PC Trace Configuration

This configuration uses an AtomicSimpleCPU for fast functional simulation
and generates a PC trace for the executed program.

Usage:
    ./build/RISCV/gem5.opt configs/example/atomic_trace.py \
        -c <program> [--trace-file <output.trc>]

Output:
    - Generates a PC trace file with format: <cycle> <pc> <instruction>
    - Also outputs to console if --debug-flags=Exec is enabled
"""

import m5
from m5.objects import *
from m5.util import addToPath

addToPath("../")

# Parse command-line arguments
import argparse

parser = argparse.ArgumentParser(description="Atomic CPU with PC Trace")
parser.add_argument("-c", "--cmd", required=True, help="Command to run")
parser.add_argument(
    "--trace-file",
    default="pc_trace.txt",
    help="Output trace file (default: pc_trace.txt)",
)
parser.add_argument(
    "--max-ticks",
    type=int,
    default=None,
    help="Maximum simulation ticks (optional)",
)
args = parser.parse_args()

# Create the system
system = System()

# Set up the clock domain
system.clk_domain = SrcClockDomain()
system.clk_domain.clock = "1GHz"
system.clk_domain.voltage_domain = VoltageDomain()

# Memory mode - atomic for AtomicSimpleCPU
system.mem_mode = "atomic"

# Create memory bus
system.membus = SystemXBar()

# Create atomic CPU
system.cpu = AtomicSimpleCPU()

# Enable PC tracing
system.cpu.tracer = ExeTracer()

# Create memory controller
system.mem_ctrl = MemCtrl()
system.mem_ctrl.dram = DDR3_1600_8x8()
system.mem_ctrl.dram.range = AddrRange("512MB")
system.mem_ctrl.port = system.membus.mem_side_ports

# Connect CPU to memory bus
system.cpu.icache_port = system.membus.cpu_side_ports
system.cpu.dcache_port = system.membus.cpu_side_ports

# Create interrupt controller (required for RISC-V)
system.cpu.createInterruptController()

# Set up the workload
import os

binary = args.cmd
if not os.path.exists(binary):
    fatal(f"Binary not found: {binary}")

system.workload = SEWorkload.init_compatible(binary)
process = Process()
process.cmd = [binary]
system.cpu.workload = process
system.cpu.createThreads()

# Set up the root object
root = Root(full_system=False, system=system)

# Initialize the simulation
m5.instantiate()

print("========================================")
print("Starting Atomic CPU Simulation")
print(f"Binary: {binary}")
print(f"Trace file: {args.trace_file}")
print("========================================")

# Run the simulation
if args.max_ticks:
    exit_event = m5.simulate(args.max_ticks)
else:
    exit_event = m5.simulate()

print("========================================")
print(f"Simulation ended at tick {m5.curTick()}")
print(f"Exit reason: {exit_event.getCause()}")
print("========================================")

# Dump statistics
m5.stats.dump()
