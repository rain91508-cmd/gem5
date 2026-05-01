"""
PyMTL3 models for PyO3CPU
"""

# Add pyisa parent path to sys.path before any imports
# Note: We need the PARENT of pyisa, not pyisa itself
import sys
import os
_pymtl3_dir = os.path.dirname(__file__)
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

# Also add pyisa/out for generated riscv module
_pyisa_out_path = os.path.join(_pymtl3_dir, 'pyisa', 'out')
if _pyisa_out_path not in sys.path:
    sys.path.insert(0, _pyisa_out_path)

from .gem5_bridge import unified_print
from .pl2_cache import PyO3PL2CacheCL
from .pyo3_cpu_cl import PyO3CPUCL
from .simple_pipeline import SimplePipelineCL

__all__ = ["PyO3CPUCL", "PyO3PL2CacheCL", "SimplePipelineCL", "unified_print"]
