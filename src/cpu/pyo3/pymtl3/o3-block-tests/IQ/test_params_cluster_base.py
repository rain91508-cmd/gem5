"""O3Params ADR 0033 §1 cluster_base consolidation tests.

Verifies the single-source-of-truth invariant: cluster_base values live in
O3Params (params.py) and iq_cl.py + dispatch_cl.py both source from there.
Prevents drift across the 3 previous locations.

Verifies:
- O3Params.Cluster_Base_* constants exist with the documented values.
- O3Params.cluster_base(cluster_id) classmethod maps each cluster_id enum
  to the correct Cluster_Base_* constant.
- iq_cl.py and dispatch_cl.py do NOT maintain local duplicates.
"""

import os, sys, types
import pymtl3

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

_o3_module = types.ModuleType("o3")
_o3_module.__path__ = [os.path.join(_o3_dir, "o3")]
_o3_module.__package__ = "o3"
sys.modules["o3"] = _o3_module

_o3_interfaces = types.ModuleType("o3.interfaces")
_o3_interfaces.__path__ = [os.path.join(_o3_dir, "o3", "interfaces")]
_o3_interfaces.__package__ = "o3.interfaces"
sys.modules["o3.interfaces"] = _o3_interfaces

import pytest
from pymtl3 import DefaultPassGroup


@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    from pymtl3.dsl.Component import Component
    if hasattr(Component, 'reset_test_state'):
        Component.reset_test_state()


# ---------------------------------------------------------------------------
# 1. O3Params.Cluster_Base_* constants (ADR 0033 §1)
# ---------------------------------------------------------------------------

class TestClusterBaseConstants:
    """ADR 0033 §1: per-cluster global IQ ID base offsets live in O3Params."""

def test_cluster_base_int_is_0():
    from o3.params import O3Params as P
    assert P.Cluster_Base_Int == 0

def test_cluster_base_mem_is_24():
    from o3.params import O3Params as P
    assert P.Cluster_Base_Mem == 24

def test_cluster_base_branch_is_36():
    from o3.params import O3Params as P
    assert P.Cluster_Base_Branch == 36

def test_cluster_base_float_is_44():
    from o3.params import O3Params as P
    assert P.Cluster_Base_Float == 44

def test_cluster_base_vector_is_56():
    from o3.params import O3Params as P
    assert P.Cluster_Base_Vector == 56


# ---------------------------------------------------------------------------
# 2. O3Params.cluster_base(cluster_id) classmethod
# ---------------------------------------------------------------------------

class TestClusterBaseClassmethod:
    """ADR 0033 §1: cluster_base(class_id) returns the correct base."""

def test_cluster_base_for_int():
    from o3.params import O3Params as P
    assert P.cluster_base(P.Cluster_Int) == 0

def test_cluster_base_for_float():
    from o3.params import O3Params as P
    assert P.cluster_base(P.Cluster_Float) == 44

def test_cluster_base_for_branch():
    from o3.params import O3Params as P
    assert P.cluster_base(P.Cluster_Branch) == 36

def test_cluster_base_for_vector():
    from o3.params import O3Params as P
    assert P.cluster_base(P.Cluster_Vector) == 56

def test_cluster_base_for_mem():
    from o3.params import O3Params as P
    assert P.cluster_base(P.Cluster_Mem) == 24

def test_cluster_base_unknown_raises():
    from o3.params import O3Params as P
    with pytest.raises(ValueError):
        P.cluster_base(99)


# ---------------------------------------------------------------------------
# 3. No local duplication (single source of truth)
# ---------------------------------------------------------------------------

class TestNoLocalDuplication:
    """ADR 0033 §1: iq_cl.py and dispatch_cl.py must NOT maintain local
    _CLUSTER_BASE_* constants — they source from O3Params."""

def test_iq_cl_has_no_local_cluster_base_constants():
    """iq_cl.py should not have _CLUSTER_BASE_INT/MEM/BRANCH/FLOAT/VECTOR."""
    import o3.iq_cl as iq_mod
    for name in ("_CLUSTER_BASE_INT", "_CLUSTER_BASE_MEM",
                 "_CLUSTER_BASE_BRANCH", "_CLUSTER_BASE_FLOAT",
                 "_CLUSTER_BASE_VECTOR"):
        assert not hasattr(iq_mod, name), \
            f"iq_cl.py should not define {name} — source from O3Params instead"

def test_dispatch_cl_has_no_local_cluster_base_dict():
    """dispatch_cl.py should not have _CLUSTER_BASE_FOR_ID dict."""
    import o3.dispatch_cl as dispatch_mod
    assert not hasattr(dispatch_mod, "_CLUSTER_BASE_FOR_ID"), \
        "dispatch_cl.py should not define _CLUSTER_BASE_FOR_ID — use P.cluster_base()"
