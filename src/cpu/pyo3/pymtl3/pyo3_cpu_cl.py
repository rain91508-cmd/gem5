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
_pyisa_out_path = os.path.join(_pymtl3_dir, 'pyisa', 'out')
if _pyisa_out_path not in sys.path:
    sys.path.insert(0, _pyisa_out_path)

from pymtl3 import *

from .pl2_cache import PyO3PL2CacheCL
from .simple_pipeline import SimplePipelineCL


class PyO3CPUCL(Component):
    """
    PyMTL3 Cycle-Level model for PyO3CPU.

    This model provides:
    - SimplePipelineCL subcomponent for CPU pipeline
    - PyO3PL2CacheCL subcomponent for memory interface
    - Trace interface for checker CPU
    - Connection between pipeline and memory
    """

    def construct(s, bridge=None):
        """Initialize CPU CL model with pipeline and memory interface
        
        Args:
            bridge: Gem5PyO3CPUBridge instance for gem5 memory access (optional)
        """
        # Simple pipeline CPU subcomponent (with bridge for gem5 memory access)
        s.core = SimplePipelineCL(bridge=bridge)

        # Memory port subcomponent (L2 cache interface)
        s.pl2 = PyO3PL2CacheCL()

        # Connect pipeline instruction fetch to pl2
        # Pipeline ifetch_request -> PL2 ifetch_request
        s.core.ifetch_request //= s.pl2.ifetch_request

        # PL2 ifetch_response -> Pipeline ifetch_response
        s.pl2.ifetch_response //= s.core.ifetch_response

        # Connect pipeline data access to pl2
        # Pipeline dmem_request -> PL2 dmem_request
        s.core.dmem_request //= s.pl2.dmem_request

        # PL2 dmem_response -> Pipeline dmem_response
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
