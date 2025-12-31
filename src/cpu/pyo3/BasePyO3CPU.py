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
