"""
PyMTL3 models for PyO3CPU

This local package shares the name 'pymtl3' with the installed PyMTL3
hardware modeling library.  We replace ourselves with the installed
library in sys.modules and add our local extensions to it.
"""

import importlib
import importlib.util
import os
import sys

# Add pyisa paths
_pymtl3_dir = os.path.dirname(__file__)
_pyisa_out_path = os.path.join(_pymtl3_dir, "pyisa", "out")
if _pyisa_out_path not in sys.path:
    sys.path.insert(0, _pyisa_out_path)

# ---------------------------------------------------------------------------
# Replace ourselves with the installed pymtl3 library.
# This ensures there's only ONE copy of pymtl3 classes (Component, MetadataKey,
# etc.), avoiding isinstance() failures from duplicate class hierarchies.
# ---------------------------------------------------------------------------
# Load the installed pymtl3 library from its repo-relative location
# (pymtl3_submodule/pymtl3) so the checkout is relocatable. This file lives at
# <repo>/src/cpu/pyo3/pymtl3/, so the repo root is four levels up.
_repo_root = os.path.abspath(
    os.path.join(_pymtl3_dir, os.pardir, os.pardir, os.pardir, os.pardir)
)
_installed_pymtl3_init = os.path.join(
    _repo_root, "pymtl3_submodule", "pymtl3", "__init__.py"
)
_installed_pymtl3_dir = os.path.dirname(_installed_pymtl3_init)

# Idempotence guard (copy-tree test-infra mechanics): when this file runs
# under a tree name other than 'pymtl3' (e.g. a make_pymtl3_copy.sh copy,
# imported by pytest's package-chain import under its own package name),
# it can execute AFTER the swap has already installed the framework.  The
# canonical tree is naturally idempotent (its directory is named 'pymtl3',
# so the second import hits the sys.modules cache); a renamed copy must
# skip the pop-and-re-exec explicitly — re-executing the framework here
# would create a SECOND class tree (duplicate NamedObject/Component
# classes, isinstance() failures, children silently left unconstructed).
_existing_pymtl3 = sys.modules.get("pymtl3")
_already_installed = _existing_pymtl3 is not None and (
    getattr(_existing_pymtl3, "__file__", None) == _installed_pymtl3_init
)

if not _already_installed:
    # Save and clear all pymtl3 entries from sys.modules
    _saved = {}
    for key in list(sys.modules.keys()):
        if key == "pymtl3" or key.startswith("pymtl3."):
            _saved[key] = sys.modules.pop(key)

    # Load the installed library as 'pymtl3'
    _spec = importlib.util.spec_from_file_location(
        "pymtl3",
        _installed_pymtl3_init,
        submodule_search_locations=[_installed_pymtl3_dir],
    )
    _installed = importlib.util.module_from_spec(_spec)
    _installed.__name__ = "pymtl3"
    _installed.__package__ = "pymtl3"
    sys.modules["pymtl3"] = _installed
    _spec.loader.exec_module(_installed)
else:
    _installed = _existing_pymtl3

# Add our local utils to the installed module
import importlib.util as _ilu

_utils_path = os.path.join(_pymtl3_dir, "utils.py")
if os.path.exists(_utils_path) and "pymtl3.utils" not in sys.modules:
    _utils_spec = _ilu.spec_from_file_location("pymtl3.utils", _utils_path)
    _utils_mod = _ilu.module_from_spec(_utils_spec)
    sys.modules["pymtl3.utils"] = _utils_mod
    _utils_spec.loader.exec_module(_utils_mod)
    _installed.unified_print = _utils_mod.unified_print

# Add our local o3 package path to the installed module's __path__
# so that `from pymtl3.o3.bac_cl import BACCL` works
_o3_path = os.path.join(_pymtl3_dir, "o3")
if os.path.isdir(_o3_path) and _o3_path not in _installed.__path__:
    _installed.__path__.append(_o3_path)

# Also add our local interfaces path
_ifc_path = os.path.join(_pymtl3_dir, "o3", "interfaces")
# This will be found via the o3 package path above

# Add our local pyisa path
_pyisa_path = os.path.join(_pymtl3_dir, "pyisa")
if os.path.isdir(_pyisa_path) and _pyisa_path not in _installed.__path__:
    _installed.__path__.append(_pyisa_path)

# Add other local subpackages to the installed module's __path__
for _subdir in os.listdir(_pymtl3_dir):
    _subpath = os.path.join(_pymtl3_dir, _subdir)
    if os.path.isdir(_subpath) and os.path.isfile(
        os.path.join(_subpath, "__init__.py")
    ):
        if _subpath not in _installed.__path__:
            _installed.__path__.append(_subpath)

# Make sure our local directory is on sys.path for `from o3 import` style imports
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)
