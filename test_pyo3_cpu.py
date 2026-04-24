#!/usr/bin/env python3
"""
Test script for PyO3CPU with RISCV hello world
"""

import m5
from m5.objects import *
from m5.util import addToPath

addToPath("configs")

# Create the system
system = System()

# Set up the clock domain
system.clk_domain = SrcClockDomain()
system.clk_domain.clock = "1GHz"
system.clk_domain.voltage_domain = VoltageDomain()

# Set up memory
system.mem_mode = "timing"
system.mem_ranges = [AddrRange("512MB")]

# Create PyO3CPU
system.cpu = RiscvPyO3CPU()

# Create memory bus
system.membus = SystemXBar()

# Connect CPU to memory bus
system.cpu.mem_port = system.membus.cpu_side_ports

# Create memory controller
system.mem_ctrl = MemCtrl()
system.mem_ctrl.dram = DDR3_1600_8x8()
system.mem_ctrl.dram.range = system.mem_ranges[0]
system.mem_ctrl.port = system.membus.mem_side_ports

# Set up the workload
system.workload = SEWorkload.init_compatible(
    "tests/test-progs/hello/bin/riscv/linux/hello"
)

# Create a process
process = Process()
process.cmd = ["tests/test-progs/hello/bin/riscv/linux/hello"]
system.cpu.workload = process

# Create interrupt controller
system.cpu.createInterruptController()

# Create threads (this associates the process with HW context)
system.cpu.createThreads()

# Set up the root
root = Root(full_system=False, system=system)

# Instantiate the simulation
m5.instantiate()

print("Beginning simulation!")
# Run for max 1M ticks (1ms at 1GHz)
max_ticks = 1000000000
exit_event = m5.simulate(max_ticks)
print(f"Exiting @ tick {m5.curTick()} because {exit_event.getCause()}")
