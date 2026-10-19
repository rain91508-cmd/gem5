"""ADR-0052 I1: the fetch window is DERIVED from the dispatch width.

Until this package `FT_SIZE` was a literal 32 stated independently in four
places -- `bac_v2_cl`, `bpred_unit_v2_cl`, `per_thread_fetch_cl` and the BAC §9
member cap. They agreed by convention, and a convention that four files have to
keep in sync is how ADR-0051's "two models with one name" started. These pins
hold the derivation to the value the shipped design was built and gated at, so
the change is a naming change and not a re-geometry.
"""

from o3.params import O3Params as P
from o3.per_thread_fetch_cl import FT_SIZE_BYTES

from .conftest import make_per_thread_fetch


def _next_pow2(w):
    return 1 << (w * 4 - 1).bit_length()


def test_the_window_is_the_dispatch_width_derived_not_four_literals():
    """`O3Params.FtSize` is the single source, and at MaxWidth=8 it reproduces 32.

    The four names that used to state the number independently must all read it,
    because a window the BAC forms and a window Fetch fetches are one quantity.
    """
    from o3 import bac_v2_cl, bpred_unit_v2_cl

    assert P.FtSize == 32, (
        f"FtSize={P.FtSize}: the derivation must reproduce the gated geometry "
        "exactly, or every cycle figure in status.md is void"
    )
    assert bac_v2_cl.FT_SIZE == bpred_unit_v2_cl.FT_SIZE == FT_SIZE_BYTES == P.FtSize
    assert bpred_unit_v2_cl.FT_MAX_BRANCHES == bac_v2_cl.CFG_FT_MAX_BRANCHES == 16


def test_the_derivation_is_the_next_power_of_two_of_a_full_dispatch_group():
    """A window is the widest last-2-byte slot run one group can consume.

    Non-power-of-two widths pad upward (width 6 -> 32, not 24), which is what
    keeps the window a shift-and-mask quantity instead of a divider -- and it is
    also where the slack comes from: a padded window is wider than the group it
    serves, so the refill has somewhere to go.
    """
    cases = {1: 4, 2: 8, 3: 16, 4: 16, 5: 32, 6: 32, 8: 32, 12: 64, 16: 64, 17: 128}
    for width, expected in cases.items():
        assert _next_pow2(width) == expected, (
            f"MaxWidth={width} -> {_next_pow2(width)}, expected {expected}"
        )
    assert _next_pow2(P.MaxWidth) == P.FtSize


def test_a_window_wider_than_the_cache_line_is_refused_at_construction():
    """The one geometry raise: `FtSize <= CacheBlkSize`, i.e. MaxWidth <= 16.

    Expressed through the line the way the model can observe it: a component
    handed a line smaller than one window would have to fetch a fetch target
    across two lines, which is the arrangement ADR-0052 removes rather than
    supports. Widths 17..32 derive a 128 B window and fail this same check.
    """
    assert P.FtSize <= P.CacheBlkSize, (
        f"FtSize={P.FtSize} > CacheBlkSize={P.CacheBlkSize}: MaxWidth="
        f"{P.MaxWidth} is beyond the supported front-end width"
    )
    try:
        make_per_thread_fetch(cfg_cache_blk_size=16)
    except ValueError as exc:
        assert "fetch window" in str(exc), f"unexpected refusal: {exc}"
    else:
        raise AssertionError(
            "a 16 B line with a 32 B window constructed silently -- the raise "
            "that makes the FT the fetch unit has gone"
        )
