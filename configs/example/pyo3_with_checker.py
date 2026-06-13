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
parser.add_argument(
    "--use-phased",
    action="store_true",
    default=False,
    help="Use three-phase execute_phased() instead of monolithic execute()",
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

# In SE mode, use a single memory range like se.py
# This ensures the program is loaded correctly at address 0
system.mem_ranges = [AddrRange("512MB")]  # 0-512MB for code/data

# Create CPU
system.cpu = RiscvPyO3CPU(use_phased_execution=args.use_phased)

# Create memory bus for main CPU
system.membus = SystemXBar()

# Create simple memory for SE mode (faster and simpler than DRAM)
system.mem_ctrl = SimpleMemory()
system.mem_ctrl.range = system.mem_ranges[0]  # 0-512MB
system.mem_ctrl.port = system.membus.mem_side_ports

# Set up workload first (needed for checker CPU)
system.workload = SEWorkload.init_compatible(args.cmd)

# Create process
process = Process()
process.executable = args.cmd
process.cmd = [args.cmd]
system.cpu.workload = process

# Add checker CPU if enabled
checker_cpu = None
if args.checker:
    system.cpu.addCheckerCpu()
    checker_cpu = system.cpu.checker

    # Connect checker CPU to the same memory bus as main CPU
    # This ensures both CPUs see the same memory contents
    checker_cpu.mem_port = system.membus.cpu_side_ports

    # Create interrupt controller for checker CPU
    checker_cpu.createInterruptController()

# Connect CPU directly to memory bus (no address mapper in SE mode)
system.cpu.mem_port = system.membus.cpu_side_ports

# Create interrupt controller
system.cpu.createInterruptController()

# Connect system port (for debug access)
system.system_port = system.membus.cpu_side_ports

# Create threads for the CPU
system.cpu.createThreads()

# Create root
root = Root(full_system=False, system=system)

# Instantiate the simulation
m5.instantiate()

# Connect checker CPU to PyO3CPU's trace handler after Python bridge is initialized
if args.checker and checker_cpu:
    try:
        # Import the pybind module and use the helper function
        import pyo3_cpu_pybind

        pyo3_cpu_pybind.connect_py_o3_checker_cpu(system.cpu, checker_cpu)
        print("Checker CPU connected to PyO3CPU trace handler")
    except Exception as e:
        print(f"Warning: Could not connect checker CPU: {e}")

print("Beginning simulation!")
print(f"Main CPU: {system.cpu}")
if args.checker and checker_cpu:
    print(f"Checker CPU: {checker_cpu}")

# Run simulation with periodic checks for CPU halt
max_ticks = 1000000000
check_interval = 100000  # Check every 100k ticks

print("Running simulation...")
exit_reason = "max tick reached"

while m5.curTick() < max_ticks:
    # Run for a short interval
    remaining = max_ticks - m5.curTick()
    interval = min(check_interval, remaining)
    exit_event = m5.simulate(interval)

    # Check if simulation exited for another reason
    if exit_event.getCause() != "simulate() limit reached":
        exit_reason = exit_event.getCause()
        break

    # Check if CPU is halted (e.g., after sys_exit syscall)
    if hasattr(system.cpu, "isHalted") and system.cpu.isHalted():
        exit_reason = "CPU halted (program exited)"
        break

print(f"Exiting @ tick {m5.curTick()} because {exit_reason}")

# Print checker statistics
if args.checker and checker_cpu and hasattr(checker_cpu, "numChecked"):
    print(f"\nChecker CPU Statistics:")
    print(f"  Instructions checked: {checker_cpu.numChecked}")
    print(f"  Mismatches detected: {checker_cpu.numMismatches}")
    if checker_cpu.numMismatches > 0:
        print(f"  Last mismatch: {checker_cpu.lastMismatch}")
