from m5.objects.BaseCPU import BaseCPU
from m5.params import *
from m5.proxy import *
from m5.SimObject import SimObject


class BasePyO3CPU(BaseCPU):
    type = "BasePyO3CPU"
    cxx_class = "gem5::PyO3CPU"
    cxx_header = "cpu/pyo3/pyo3_cpu.hh"

    @classmethod
    def memory_mode(cls):
        return "timing"

    @classmethod
    def require_caches(cls):
        return False

    @classmethod
    def support_take_over(cls):
        return True

    # Simple CPU parameters (from BaseTimingSimpleCPU)
    fastmem = Param.Bool(
        False,
        "Fast memory: All memory requests skip the cache hierarchy "
        "and go directly to the physical memory",
    )

    simulate_data_stalls = Param.Bool(False, "Simulate dcache stall cycles")
    simulate_inst_stalls = Param.Bool(False, "Simulate icache stall cycles")

    # Port for unified memory access (instruction + data)
    mem_port = RequestPort("Unified memory port for instruction and data")

    # Checker CPU for verification
    checker = Param.BaseCPU(NULL, "Checker CPU for verification")

    # Three-phase execution mode
    use_phased_execution = Param.Bool(
        False,
        "Use three-phase execute_phased() instead of monolithic execute() "
        "for hardware-friendly pipeline decomposition (Phase A: read, "
        "Phase B: compute, Phase C: writeback)",
    )

    def addCheckerCpu(self):
        """Add a checker CPU for verification.

        The checker CPU will receive trace packets from this CPU and verify
        instruction execution on its own memory system.
        """
        if not hasattr(self, "_checker_cpu_class"):
            print("Warning: No checker CPU class defined for this CPU type")
            return

        self.checker = self._checker_cpu_class(
            workload=self.workload,
            max_insts=0,  # Unlimited
            stop_on_mismatch=True,
        )
        self.checker.cpu_id = self.cpu_id

        # Connect the checker CPU to this CPU's trace output
        # This will be done after Python bridge initialization
