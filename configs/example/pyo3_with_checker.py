"""
PyO3CPU with Checker CPU Configuration

This configuration demonstrates how to use the PyO3CPU with a CheckerCPU
for verification. The CheckerCPU receives trace packets from the PyO3CPU
pipeline and verifies execution on its own memory system.

Usage:
    ./build/RISCV/gem5.opt configs/example/pyo3_with_checker.py \
        -c <program>
"""

import m5
from m5.objects import *
from m5.util import addToPath

addToPath("../")

# Parse command-line arguments
import argparse

parser = argparse.ArgumentParser(description="PyO3CPU with Checker CPU")
parser.add_argument("-c", "--cmd", required=True, help="Command to run")
parser.add_argument(
    "--checker",
    action="store_true",
    default=True,
    help="Enable checker CPU (default: True)",
)
parser.add_argument(
    "--no-checker",
    action="store_false",
    dest="checker",
    help="Disable checker CPU",
)
args = parser.parse_args()

# Create the system
system = System()

# Set up the clock domain
system.clk_domain = SrcClockDomain()
system.clk_domain.clock = "1GHz"
system.clk_domain.voltage_domain = VoltageDomain()

# Memory mode - timing for PyO3CPU
system.mem_mode = "timing"
# Two separate memory ranges - one for main CPU, one for checker
system.mem_ranges = [AddrRange("512MB"), AddrRange("512MB", "1024MB")]

# Create CPU
system.cpu = RiscvPyO3CPU()

# Create checker CPU if enabled
if args.checker:
    system.checker_cpu = PyO3CheckerCPU()
    system.checker_cpu.max_insts = 0  # Unlimited
    system.checker_cpu.stop_on_mismatch = True

# Create memory bus for main CPU
system.membus = SystemXBar()

# Create separate memory bus for checker CPU
if args.checker:
    system.checker_membus = SystemXBar()

# Create memory controller
system.mem_ctrl = MemCtrl()
system.mem_ctrl.dram = DDR3_1600_8x8()
system.mem_ctrl.dram.range = system.mem_ranges[0]
system.mem_ctrl.port = system.membus.mem_side_ports

# Create separate memory controller for checker CPU
if args.checker:
    system.checker_mem_ctrl = MemCtrl()
    system.checker_mem_ctrl.dram = DDR3_1600_8x8()
    system.checker_mem_ctrl.dram.range = system.mem_ranges[
        1
    ]  # Use second memory range
    system.checker_mem_ctrl.port = system.checker_membus.mem_side_ports

# Connect CPU to memory bus
system.cpu.mem_port = system.membus.cpu_side_ports

# Connect checker CPU to its memory bus
if args.checker:
    system.checker_cpu.mem_port = system.checker_membus.cpu_side_ports

# Create interrupt controller
system.cpu.createInterruptController()

# Create interrupt controller for checker CPU
if args.checker:
    system.checker_cpu.createInterruptController()

# Connect system port
system.system_port = system.membus.cpu_side_ports

# Set up workload
system.workload = SEWorkload.init_compatible(args.cmd)

# Create process
process = Process()
process.cmd = [args.cmd]
system.cpu.workload = process
system.cpu.createThreads()

# Set up checker CPU workload (same as main CPU)
if args.checker:
    system.checker_cpu.workload = process
    system.checker_cpu.createThreads()

# Create root
root = Root(full_system=False, system=system)

# Instantiate the simulation
m5.instantiate()

print("Beginning simulation!")
print(f"Main CPU: {system.cpu}")
if args.checker:
    print(f"Checker CPU: {system.checker_cpu}")
    print(f"Checker memory bus: {system.checker_membus}")
    print(f"Checker memory controller: {system.checker_mem_ctrl}")

# Run for max 1M ticks (1ms at 1GHz)
max_ticks = 1000000000
exit_event = m5.simulate(max_ticks)

print(f"Exiting @ tick {m5.curTick()} because {exit_event.getCause()}")

# Print checker statistics
if args.checker and hasattr(system.checker_cpu, "numChecked"):
    print(f"\nChecker CPU Statistics:")
    print(f"  Instructions checked: {system.checker_cpu.numChecked}")
    print(f"  Mismatches detected: {system.checker_cpu.numMismatches}")
    if system.checker_cpu.numMismatches > 0:
        print(f"  Last mismatch: {system.checker_cpu.lastMismatch}")
