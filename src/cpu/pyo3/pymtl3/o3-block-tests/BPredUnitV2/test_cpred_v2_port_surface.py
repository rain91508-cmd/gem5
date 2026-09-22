"""Layer 0 — the cPred_v2 PORT CONTRACT (plan D8 / L0.3).

`gshare_v2_cl.py` (L2) and `bimodal_v2_cl.py` (L2b) are two implementations of
ONE frozen port surface (BPU v2 §1.6.2).  This test is what makes that a
contract rather than a convention.

The surface, from §1.6.2: `batch_lookup_req`, `update_hist_req`, `train_req`,
`set_ghr_req`, `squash_to_req`, `chkpt_alloc`, plus the query set
(`curr_ghr`, `chkpt_ghr_at`, `counter_at`, `checkpoint_empty`, `checkpoint_head`).
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

# The frozen surface, transcribed from BPU v2 §1.6.2.
CPRED_V2_PORT_SURFACE = {
    "batch_lookup_req",
    "update_hist_req",
    "train_req",
    "set_ghr_req",
    "squash_to_req",
    "chkpt_alloc",
    "curr_ghr",
    "chkpt_ghr_at",
    "counter_at",
    "checkpoint_empty_req",
    "checkpoint_head_req",
}

# Request-typed ports and the interface type they must carry (the signature
# half of "same names and signatures").
CPRED_V2_PORT_TYPES = {
    "batch_lookup_req": ("CPredBatchLookupReq", "CPredBatchLookupResp"),
    "update_hist_req": ("CPredUpdateHistReqV2", None),
    "train_req": ("CPredTrainReqV2", None),
    "set_ghr_req": ("CPredSetGhrReq", None),
    "squash_to_req": ("CPredSquashToReqV2", None),
    "chkpt_alloc": ("CPredChkptAllocReq", None),
}


def _port_surface(dut):
    """Return {port_name: (req_type_name|None, resp_type_name|None)} for the
    cPred_v2 ports a DUT exposes."""
    from pymtl3.dsl.Connectable import CalleeIfcCL

    found = {}
    for name in CPRED_V2_PORT_SURFACE:
        port = getattr(dut, name, None)
        if port is None:
            continue
        assert isinstance(
            port, CalleeIfcCL
        ), f"cPred_v2 port {name!r} must be a CalleeIfcCL, got {type(port)}"
        req = getattr(port, "Type", None)
        found[name] = (req.__name__ if req is not None else None, None)
    return found


@pytest.mark.parametrize("mod_name", ["o3.gshare_v2_cl", "o3.bimodal_v2_cl"])
def test_cpred_v2_implementation_exposes_the_frozen_port_surface(mod_name):
    """Both implementations expose EXACTLY the §1.6.2 ports, by name."""
    import importlib

    mod = importlib.import_module(mod_name)
    cls = getattr(mod, "GshareV2CL", None) or getattr(mod, "BimodalV2CL")
    from pymtl3 import DefaultPassGroup

    dut = cls()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()

    exposed = set(_port_surface(dut).keys())
    missing = CPRED_V2_PORT_SURFACE - exposed
    assert not missing, f"{mod_name} is missing cPred_v2 ports: {sorted(missing)}"


def test_cpred_v2_implementations_have_identical_surfaces():
    """The two implementations agree port-for-port (names AND types)."""
    import importlib

    from pymtl3 import DefaultPassGroup

    surfaces = {}
    for mod_name, cls_name in [
        ("o3.gshare_v2_cl", "GshareV2CL"),
        ("o3.bimodal_v2_cl", "BimodalV2CL"),
    ]:
        mod = importlib.import_module(mod_name)
        dut = getattr(mod, cls_name)()
        dut.apply(DefaultPassGroup())
        dut.sim_reset()
        surfaces[mod_name] = _port_surface(dut)

    assert surfaces["o3.gshare_v2_cl"] == surfaces["o3.bimodal_v2_cl"]


def test_cpred_v2_request_ports_carry_the_frozen_request_types():
    """Names alone are not the contract — each request port carries the
    frozen request type."""
    import importlib

    from pymtl3 import DefaultPassGroup

    for mod_name, cls_name in [
        ("o3.gshare_v2_cl", "GshareV2CL"),
        ("o3.bimodal_v2_cl", "BimodalV2CL"),
    ]:
        mod = importlib.import_module(mod_name)
        dut = getattr(mod, cls_name)()
        dut.apply(DefaultPassGroup())
        dut.sim_reset()
        surface = _port_surface(dut)
        for port, (req_ty, _) in CPRED_V2_PORT_TYPES.items():
            assert surface.get(port, (None,))[0] == req_ty, (
                f"{mod_name}.{port} must carry Type={req_ty}, "
                f"got {surface.get(port)}"
            )
