# Copyright (c) 2024 The Regents of the University of California
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are
# met: redistributions of source code must retain the above copyright
# notice, this list of conditions and the following disclaimer;
# redistributions in binary form must reproduce the above copyright
# notice, this list of conditions and the following disclaimer in the
# documentation and/or other materials provided with the distribution;
# neither the name of the copyright holders nor the names of its
# contributors may be used to endorse or promote products derived from
# this software without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
# "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
# LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
# A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
# OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
# SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
# LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
# DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
# THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
# (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
# OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

from m5.objects.CheckerCPU import CheckerCPU
from m5.params import *
from m5.proxy import *
from m5.SimObject import SimObject

# Import architecture-specific classes
# These will only be available when building for a specific ISA
try:
    from m5.objects.RiscvDecoder import RiscvDecoder
    from m5.objects.RiscvInterrupts import RiscvInterrupts
    from m5.objects.RiscvISA import RiscvISA
    from m5.objects.RiscvMMU import RiscvMMU

    has_riscv = True
except ImportError:
    has_riscv = False


class PyO3CheckerCPU(CheckerCPU):
    """
    Checker CPU for verifying PyO3CPU execution.

    The PyO3CheckerCPU receives trace packets from the PyO3CPU pipeline
    and verifies execution by:
    1. Executing the same instruction on its own state
    2. Comparing register and memory updates
    3. Detecting any mismatches

    The PyO3CheckerCPU has its own memory port and can be connected to
    a separate memory system (bus + DDR) for independent verification.
    """

    type = "PyO3CheckerCPU"
    cxx_header = "cpu/pyo3/checker_cpu.hh"
    cxx_class = "gem5::PyO3CheckerCPU"

    # Memory port for the checker CPU
    mem_port = RequestPort("Memory port for checker CPU")

    # Number of instructions to check before stopping
    max_insts = Param.UInt64(
        0, "Maximum number of instructions to check (0 = unlimited)"
    )

    # Whether to stop on first mismatch
    stop_on_mismatch = Param.Bool(True, "Stop simulation on first mismatch")

    def generateDeviceTree(self, state):
        # The CheckerCPU is not a real CPU and shouldn't generate a DTB
        # node. This is why we are skipping the BaseCPU implementation
        # and we are calling the base SimObject one.
        return SimObject.generateDeviceTree(self, state)

    def createThreads(self):
        # Override createThreads to not raise an error if decoder is already set up
        # The SimObject system may automatically set up ISA and decoder
        if len(self.isa) == 0:
            self.isa = [self.ArchISA() for i in range(self.numThreads)]
        # Don't check if decoder is already set up - just ensure it exists
        if len(self.decoder) == 0:
            self.decoder = list(
                [self.ArchDecoder(isa=isa) for isa in self.isa]
            )


# Set architecture-specific attributes if RISC-V is available
if has_riscv:
    PyO3CheckerCPU.mmu = RiscvMMU()
    PyO3CheckerCPU.ArchDecoder = RiscvDecoder
    PyO3CheckerCPU.ArchMMU = RiscvMMU
    PyO3CheckerCPU.ArchInterrupts = RiscvInterrupts
    PyO3CheckerCPU.ArchISA = RiscvISA
