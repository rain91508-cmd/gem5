"""Shared test infrastructure for BPredUnit CL component tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick().

Import strategy:
  1. Import real pymtl3 FIRST (before any local path manipulation)
  2. Add local pymtl3/ directory to sys.path for o3.* imports
  3. Create dummy 'o3' package module to prevent o3/__init__.py
     from importing the full pipeline (O3CoreCL)

Spec reference: BPredUnit Block Spec (BPredUnit_Block_Spec.md)
"""

import os
import sys
import types

# ---------------------------------------------------------------------------
# Step 1: Import real pymtl3 FIRST — must be in sys.modules before any
#         local path manipulation so that `from pymtl3 import *` inside
#         o3 CL files resolves to the real package.
#
#         The local pymtl3/ directory shadows the real package, so we
#         must ensure the real pymtl3_submodule path is searched first.
# ---------------------------------------------------------------------------

# Ensure real pymtl3 is found before the local shadow package
# Path: BPredUnit -> o3-block-tests -> pymtl3 -> pyo3 -> cpu -> src -> gem5
_pymtl3_submodule = os.path.join(
    os.path.dirname(__file__),
    "..",
    "..",
    "..",
    "..",
    "..",
    "..",
    "pymtl3_submodule",
)
_pymtl3_submodule = os.path.abspath(_pymtl3_submodule)
if _pymtl3_submodule not in sys.path:
    sys.path.insert(0, _pymtl3_submodule)

import pymtl3

# ---------------------------------------------------------------------------
# Step 2: Add local pymtl3/ directory to sys.path for o3.* imports.
#         Since pymtl3 is already in sys.modules, `from pymtl3 import *`
#         inside o3 CL files will use the real package, not the local
#         directory.
# ---------------------------------------------------------------------------

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# ---------------------------------------------------------------------------
# Step 3: Create dummy 'o3' and 'o3.interfaces' package modules to
#         prevent o3/__init__.py from importing O3CoreCL (which triggers
#         the full pipeline import chain). The __path__ attribute allows
#         Python to find sub-modules like o3.bimodal_cl.
# ---------------------------------------------------------------------------

_o3_module = types.ModuleType("o3")
_o3_module.__path__ = [os.path.join(_o3_dir, "o3")]
_o3_module.__package__ = "o3"
sys.modules["o3"] = _o3_module

_o3_interfaces = types.ModuleType("o3.interfaces")
_o3_interfaces.__path__ = [os.path.join(_o3_dir, "o3", "interfaces")]
_o3_interfaces.__package__ = "o3.interfaces"
sys.modules["o3.interfaces"] = _o3_interfaces

import pytest
