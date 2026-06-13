"""
PyMTL3 Cycle-Level (CL) model for PyO3CPU

This module provides a standalone CL model that implements the PyO3CPU
functionality directly in PyMTL3. It interfaces with gem5's memory system
through pybind11 callbacks.
"""

import os
import sys

# Add pyisa paths before any imports
_pymtl3_dir = os.path.dirname(__file__)
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)
_pyisa_out_path = os.path.join(_pymtl3_dir, "pyisa", "out")
if _pyisa_out_path not in sys.path:
    sys.path.insert(0, _pyisa_out_path)

from pymtl3 import *

from .pl2_cache import PyO3PL2CacheCL
from .pyo3_mmu_cl import PyO3MMUCL
from .simple_pipeline import SimplePipelineCL
from .o3 import O3CoreCL


class PyO3CPUCL(Component):
    """
    PyMTL3 Cycle-Level model for PyO3CPU.

    This model provides:
    - SimplePipelineCL subcomponent for CPU pipeline
    - PyO3MMUCL subcomponent for virtual-to-physical address translation
    - PyO3PL2CacheCL subcomponent for memory interface
    - Trace interface for checker CPU
    - Connection between pipeline, MMU, and memory
    """

    def construct(s, bridge=None, use_o3=False, use_phased_execution=False):
        if use_o3:
            s.core = O3CoreCL(bridge=bridge)
        else:
            s.core = SimplePipelineCL(bridge=bridge,
                                       use_phased_execution=use_phased_execution)

        s.mmu = PyO3MMUCL(bridge=bridge)

        s.pl2 = PyO3PL2CacheCL()

        # Core → MMU (virtual address translation requests)
        # MMU → Core (translation responses, via separate response interface)
        s.core.mmu_ifetch_request //= s.mmu.ifetch_request
        s.mmu.ifetch_response //= s.core.mmu_ifetch_response

        s.core.mmu_dmem_request //= s.mmu.dmem_request
        s.mmu.dmem_response //= s.core.mmu_dmem_response

        # Core → PL2 (physical address memory requests)
        s.core.ifetch_request //= s.pl2.ifetch_request
        s.pl2.ifetch_response //= s.core.ifetch_response

        s.core.dmem_request //= s.pl2.dmem_request
        s.pl2.dmem_response //= s.core.dmem_response

        # Trace interface - exposed for checker CPU connection
        # The trace_request caller interface will be connected to the bridge
        s.trace_request = s.core.trace_request

        @update_ff
        def up_pipeline():
            """Main pipeline state machine"""
            if s.reset:
                pass
            else:
                pass

    def get_pc(s):
        """Get current PC from core"""
        return s.core.get_pc()

    def set_pc(s, pc):
        """Set PC in core"""
        s.core.set_pc(pc)

    def get_reg(s, idx):
        """Get register value from core"""
        return s.core.get_reg(idx)

    def set_reg(s, idx, val):
        """Set register value in core"""
        s.core.set_reg(idx, val)
