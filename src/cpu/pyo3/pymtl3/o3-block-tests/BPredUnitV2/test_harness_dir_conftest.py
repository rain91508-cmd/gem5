"""Layer 0 harness test for the BPredUnitV2 block-test directory.

Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §3 (L0.1).

This proves the directory's conftest path/import strategy resolves (real
pymtl3 first, then the local `o3` shim) — the same load-bearing dance as
../BPredUnit/conftest.py.  The v2 DUT tests arrive at Layers 1-5.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))


def test_conftest_import_strategy_resolves_real_pymtl3():
    """conftest's step 1+2: `from pymtl3 import *` must reach the REAL pymtl3
    (pymtl3_submodule), not the local shadow directory."""
    import pymtl3

    pymtl3_dir = os.path.dirname(os.path.abspath(pymtl3.__file__))
    assert pymtl3_dir.endswith("pymtl3_submodule/pymtl3"), (
        f"shadow package leaked in: pymtl3 resolved to {pymtl3_dir}"
    )


def test_conftest_import_strategy_uses_the_o3_shim():
    """conftest's step 3: the `o3` name is the SYNTHETIC shim module (with
    __path__ pointing at the o3 dir), NOT the real o3/__init__.py — whose
    one line imports O3CoreCL and therefore the whole pipeline.

    Without the shim, importing any o3 submodule drags in the full core;
    the shim keeps this block-test dir's imports cheap and side-effect-free.
    """
    import sys
    import types

    o3 = sys.modules["o3"]
    assert isinstance(o3, types.ModuleType)
    assert getattr(o3, "__file__", None) is None, (
        f"`o3` is the REAL package ({o3.__file__}), not the shim"
    )
    assert o3.__path__ == [
        os.path.join(
            os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")),
            "o3",
        )
    ]

    # v1 smoke assert REMOVED 2026-09-22 (v1-removal step 6): `o3.btb_cl` is
    # deleted.  Assert the v2 block this harness actually drives instead.
    from o3.btb_v2_cl import BTBv2CL

    assert BTBv2CL is not None
