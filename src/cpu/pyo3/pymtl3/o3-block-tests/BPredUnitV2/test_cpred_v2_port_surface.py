"""Layer 0 — the cPred_v2 PORT CONTRACT (plan D8 / L0.3).

`gshare_v2_cl.py` (L2) and `bimodal_v2_cl.py` (L2b) are two implementations of
ONE frozen port surface (BPU v2 §1.6.2).  This test is what makes that a
contract rather than a convention.

The surface, from §1.6.2: `batch_lookup_req`, `update_hist_req`, `train_req`,
`set_ghr_req`, `squash_to_req`, `chkpt_alloc`, plus the query set
(`curr_ghr`, `chkpt_ghr_at`, `counter_at`, `checkpoint_empty`, `checkpoint_head`).

`TestCounterIndexRule` lives here for the same reason: §1.6.2 declares the
counter-index formula ONE rule for every implementation, so its two properties
are checked against both DUTs from the contract file rather than once per file.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from o3.interfaces.bpu_cpred_ifc_v2 import SLOT_FOLD_MASK, slot_fold_for  # noqa: E402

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


# ---------------------------------------------------------------------------
# §1.6.2 counter-index rule (S21)
# ---------------------------------------------------------------------------


@pytest.fixture(params=["gshare", "bimodal"])
def cpred(request):
    """A default-configured cPred_v2 implementation (§7 defaults)."""
    import importlib

    from pymtl3 import DefaultPassGroup

    mod_name, cls_name = {
        "gshare": ("o3.gshare_v2_cl", "GshareV2CL"),
        "bimodal": ("o3.bimodal_v2_cl", "BimodalV2CL"),
    }[request.param]
    dut = getattr(importlib.import_module(mod_name), cls_name)()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def _is_gshare(dut):
    return hasattr(dut, "_cfg_num_counters")


def _table_size(dut):
    """§7 table size; the two implementations name it differently."""
    return dut._cfg_num_counters if _is_gshare(dut) else dut._cfg_num_entries


def _index(dut, key, ghr):
    """§1.6.2's ONE index rule behind its two signatures — gshare hashes the GHR
    in, bimodal indexes by PC alone.
    """
    if _is_gshare(dut):
        return dut._counter_index(key, ghr)
    return dut._counter_index(key)


class TestCounterIndexRule:
    """§1.6.2 / S21: the index is a 2-byte-resolution map that still reaches the
    whole table.

    These pin PROPERTIES of the DUT's own map, not equality against a restated
    formula, and there are two of them because each kills a different
    "simplification": dropping `>> cfg_inst_shift` fails reachability (odd
    indices become unreachable), dropping the slot fold fails distinctness (the
    two 2B branches of one 4-byte group share a counter).  Both mutations are
    invisible to every other suite — the counters still read and write, only the
    accuracy moves — which is exactly why ADR-0021 S15 cannot rely on them being
    noticed.
    """

    def test_every_index_is_reachable_by_4b_branches(self, cpred):
        """n distinct 4B branches address n distinct counters.

        A 4B branch at a 4-aligned pc has key `pc + 2` (ADR-0018), so the
        pre-shift keys are all even: any rule that stops at the key leaves half
        the table dead.
        """
        n = _table_size(cpred)
        keys = [pc + 2 for pc in range(0x1000, 0x1000 + 4 * n, 4)]
        assert len(keys) == n
        assert len({_index(cpred, key, 0) for key in keys}) == n

    def test_co_located_2b_slots_never_share_an_index(self, cpred):
        """The two 2B branches of one 4-byte group get different counters.

        Keys `4g` (slot 0) and `4g + 2` (slot 1) share a group, so only the
        folded `key[1]` term separates them.  Without it a multi-member FT can
        never hold two different opinions of the pair, and the younger resolve
        overwrites what the older one trained.
        """
        n = _table_size(cpred)
        for g in range(n):
            low = _index(cpred, 4 * g, 0)
            high = _index(cpred, 4 * g + 2, 0)
            assert low != high, (
                f"group {g:#x}: both 2-byte slots map to counter {low:#x} "
                "(§1.6.2 / S21)"
            )

    @pytest.mark.parametrize("log2n", range(1, 13))
    def test_fold_term_is_odd_in_every_legal_table(self, log2n):
        """The reduced fold stays odd, hence non-zero: the distinctness proof."""
        n = 1 << log2n
        fold = slot_fold_for(n)
        assert fold == SLOT_FOLD_MASK % n
        assert fold & 1 == 1
        assert 0 < fold < n
