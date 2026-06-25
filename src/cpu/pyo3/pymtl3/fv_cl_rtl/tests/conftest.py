"""Shared test infrastructure for fv_cl_rtl formal verification tests.

Imports real PyMTL3 first (so `from pymtl3 import *` inside o3 CL/RTL
files resolves to the real package), then adds the local pymtl3/ dir
to sys.path for o3.* and o3_rtl.* imports, and stubs the 'o3' package
to prevent o3/__init__.py from triggering the full pipeline import.

Mirrors the conftest strategy used in o3-block-tests/.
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

# Path: fv_cl_rtl/tests -> fv_cl_rtl -> pymtl3 -> pyo3 -> cpu -> src -> gem5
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

import pymtl3  # noqa: E402

# ---------------------------------------------------------------------------
# Step 2: Add local pymtl3/ directory to sys.path for o3.* and o3_rtl.*
#         imports. Since pymtl3 is already in sys.modules, `from pymtl3
#         import *` inside o3 CL files will use the real package, not
#         the local directory.
# ---------------------------------------------------------------------------

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# ---------------------------------------------------------------------------
# Step 3: Stub the 'o3' and 'o3.interfaces' packages so importing
#         o3.btb_cl does NOT trigger o3/__init__.py's O3CoreCL import.
# ---------------------------------------------------------------------------

_o3_path = os.path.join(_o3_dir, "o3")
if "o3" in sys.modules:
    _existing = sys.modules["o3"]
    _existing_path = getattr(_existing, "__path__", None)
    if _existing_path is None or _existing_path != [_o3_path]:
        _existing.__path__ = [_o3_path]
    if not hasattr(_existing, "__package__") or _existing.__package__ != "o3":
        _existing.__package__ = "o3"
else:
    _o3_module = types.ModuleType("o3")
    _o3_module.__path__ = [_o3_path]
    _o3_module.__package__ = "o3"
    sys.modules["o3"] = _o3_module

_o3_interfaces_path = os.path.join(_o3_dir, "o3", "interfaces")
if "o3.interfaces" in sys.modules:
    _existing = sys.modules["o3.interfaces"]
    _existing_path = getattr(_existing, "__path__", None)
    if _existing_path is None or _existing_path != [_o3_interfaces_path]:
        _existing.__path__ = [_o3_interfaces_path]
    if not hasattr(_existing, "__package__") or _existing.__package__ != "o3.interfaces":
        _existing.__package__ = "o3.interfaces"
else:
    _o3_interfaces = types.ModuleType("o3.interfaces")
    _o3_interfaces.__path__ = [_o3_interfaces_path]
    _o3_interfaces.__package__ = "o3.interfaces"
    sys.modules["o3.interfaces"] = _o3_interfaces

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    """Reset PyMTL3 global state between tests.

    Prevents global state leakage (linecache, random seed, greenlet refs)
    from causing non-deterministic failures when tests run in a suite.
    """
    from pymtl3.dsl.Component import Component
    Component.reset_test_state()


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def pymtl3_dir():
    """Absolute path to the local pymtl3/ directory (parent of o3/)."""
    return _o3_dir


@pytest.fixture(scope="session")
def btb_fv_config_path():
    """Absolute path to the BTB FV config file."""
    return os.path.join(_o3_dir, "fv_cl_rtl", "auto", "btb_fv_config.py")


@pytest.fixture(scope="session")
def storage_manager_fv_config_path():
    """Absolute path to the StorageManager FV config file."""
    return os.path.join(_o3_dir, "fv_cl_rtl", "auto", "storage_manager_fv_config.py")
