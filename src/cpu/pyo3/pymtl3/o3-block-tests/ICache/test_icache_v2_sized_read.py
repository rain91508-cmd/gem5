"""ADR-0052 I2: the I-cache answers a *sized* read, and a fetch target is not a
memory-side concept.

The ruled shape is that the front end asks for `FT_SIZE` bytes at a window-aligned
address, and everything above that width -- which bytes belong to which fetch
target, which basic block they form -- is the front end's business. So these pins
hold two things apart:

  * the cache's response is exactly the requested window, on BOTH the hit path and
    the memory-fill path (they are separate code paths and have separate bugs), and
  * nothing on the interface names a fetch target, a basic block or a prediction,
    because the MSHR would otherwise have to carry predictor state through a miss
    and hand it back for a target that may already have been squashed.

The default request width is still the whole line, so the composed model is
unaffected until the assemble stages land.
"""

import pytest

from o3.params import O3Params as P

from .conftest import make_fetch_req, make_icache_harness
from .test_icache_cl import (  # noqa: F401  (shared harness helpers)
    _fill_cache_line,
    _inject_fetch,
    _inject_mem_resp,
    _tick,
)


def _distinct_line():
    """A line in which every byte differs, so a half-line mix-up cannot hide."""
    line = 0
    for byte in range(P.CacheBlkSize):
        line |= (0x10 + byte) << (byte * 8)
    return line


def _low(line):
    return line & ((1 << (P.FtSize * 8)) - 1)


def _high(line):
    return line >> (P.FtSize * 8)


def _inject_sized(harness, txn_id, vaddr, size):
    harness.fetch_src.pending = make_fetch_req(
        icache_req_valid=True,
        icache_req_vaddr=vaddr,
        icache_req_tid=0,
        icache_req_txn_id=txn_id,
        icache_req_size=size,
    )


class TestSizedHit:
    def test_a_line_request_still_returns_the_whole_line(self):
        """The default width is the line, so today's callers see no change.

        Without this, "sized read" could silently mean "the front end now gets
        half of what it used to".
        """
        harness = make_icache_harness()
        line = _distinct_line()
        _fill_cache_line(harness.dut, 0x1000, line)

        _inject_fetch(harness, txn_id=1, vaddr=0x1000)
        resps = _tick(harness)

        assert resps[0].icache_resp_data == line, (
            "a default request no longer returns the line -- the sizing changed "
            "the case that was already working"
        )

    def test_a_window_request_returns_the_lower_window_of_a_hit_line(self):
        """The hit path extracts the window at the request address."""
        harness = make_icache_harness()
        line = _distinct_line()
        _fill_cache_line(harness.dut, 0x1000, line)

        _inject_sized(harness, txn_id=2, vaddr=0x1000, size=P.FtSize)
        resps = _tick(harness)

        assert resps[0].icache_resp_data == _low(line)
        assert resps[0].icache_resp_data != line

    def test_a_window_request_on_the_second_half_returns_the_upper_window(self):
        """Offset inside the line selects the window, and it is not always the low one.

        This is the case a `>> 0` slip would pass, so the two halves are required
        to differ -- they do, because every byte of the pattern is distinct.
        """
        harness = make_icache_harness()
        line = _distinct_line()
        _fill_cache_line(harness.dut, 0x1000, line)

        upper = 0x1000 + P.FtSize
        _inject_sized(harness, txn_id=3, vaddr=upper, size=P.FtSize)
        resps = _tick(harness)

        assert resps[0].icache_resp_data == _high(line), (
            f"request at {hex(upper)} returned the lower window: the in-line "
            "offset is being ignored"
        )


class TestSizedMiss:
    def _drive_to_mshr(self, harness, txn_id, vaddr, size):
        _inject_sized(harness, txn_id=txn_id, vaddr=vaddr, size=size)
        _tick(harness)
        _tick(harness)  # MSHR allocation commits

    def test_the_mshr_remembers_the_width_it_was_asked_for(self):
        """A miss must be answered at the width requested *cycles later*.

        The fill is always a whole line, so the width has to be carried in the
        MSHR -- and if it is lost, the response silently becomes a line and the
        consumer reads bytes it never asked for.
        """
        harness = make_icache_harness()
        self._drive_to_mshr(harness, txn_id=4, vaddr=0x1000, size=P.FtSize)

        m = harness.dut._state_mshr[0]
        assert m.valid is True
        assert m.size == P.FtSize, (
            f"MSHR holds size {m.size}; a fill-time response would return "
            "bytes the fetch stage has no room for"
        )

    def test_the_memory_fill_answers_with_the_window_not_the_line(self):
        """Same payload on both paths: hit and fill must not disagree on width."""
        harness = make_icache_harness()
        self._drive_to_mshr(harness, txn_id=5, vaddr=0x1000, size=P.FtSize)

        line = _distinct_line()
        _inject_mem_resp(harness, mshr_id=0, data=line)
        resps = []
        for _ in range(3):
            resps.extend(_tick(harness))

        got = [r for r in resps if r.icache_resp_txn_id == 5]
        assert got, "the fill produced no response for the outstanding request"
        assert got[0].icache_resp_data == _low(line), (
            "the miss path returned the whole line for a window request -- the "
            "hit and fill paths now answer the same request differently"
        )

    def test_two_widths_for_one_line_do_not_share_an_mshr(self):
        """Coalescing is by line AND width, because the response is a window.

        One line, two requests, different widths: the second cannot join the
        first's MSHR, or the waiters get different data from the same fill.
        """
        harness = make_icache_harness()
        dut = harness.dut
        self._drive_to_mshr(harness, txn_id=6, vaddr=0x1000, size=P.FtSize)
        first = dut._state_mshr[0]
        assert first.num_waiters == 1

        _inject_fetch(harness, txn_id=7, vaddr=0x1000)  # full-line width, same line
        _tick(harness)
        _tick(harness)

        assert first.num_waiters == 1, (
            "a full-line request coalesced into a window MSHR; the second waiter "
            "will be answered with half the bytes it asked for"
        )
        assert dut._state_mshr_free_count <= dut._cfg_num_mshrs - 2, (
            "the mismatched request was neither coalesced nor separately "
            "allocated -- it was dropped"
        )


class TestRequestValidity:
    @pytest.mark.parametrize(
        "vaddr,size,why",
        [
            (0x1002, 32, "not window-aligned"),
            (0x1000, 24, "not a power of two"),
            (0x1000, 128, "wider than the line"),
        ],
    )
    def test_a_request_that_is_not_an_aligned_window_of_the_line_is_refused(
        self, vaddr, size, why
    ):
        """The window is a power-of-two divisor of the line at an aligned address.

        That is what lets a sized read be a shift and a mask instead of a
        byte gather, and it is the reason the front end can ask for a window
        without describing it as a range. Silently rounding would hand the fetch
        stage bytes from the neighbouring window.
        """
        harness = make_icache_harness()
        _fill_cache_line(harness.dut, 0x1000, _distinct_line())

        _inject_sized(harness, txn_id=8, vaddr=vaddr, size=size)
        with pytest.raises(ValueError) as exc:
            _tick(harness)
        assert exc, why


def test_the_memory_interface_names_no_fetch_target():
    """The cache is told a WIDTH, never a fetch target.

    `ft_len`, `bb_idx` and the prediction are predictor-side facts. If they ever
    reach this interface, an MSHR has to carry them through a multi-cycle miss and
    return them for a target that may have been squashed -- which is the design
    ADR-0052 D2 deliberately avoided, so it is pinned rather than commented.
    """
    from o3.interfaces.fetch_icache_ifc import (
        FetchToICacheReq,
        ICacheToFetchResp,
    )

    req_fields = set(FetchToICacheReq.__dataclass_fields__)
    resp_fields = set(ICacheToFetchResp.__dataclass_fields__)
    predictor_state = {"ft_len", "ft_end_pc", "bb_idx", "pred_target", "is_branch"}
    assert not (req_fields & predictor_state), (
        f"the I-cache request carries predictor state: {sorted(req_fields & predictor_state)}"
    )
    assert not (resp_fields & predictor_state), (
        f"the I-cache response carries predictor state: {sorted(resp_fields & predictor_state)}"
    )
    assert "icache_req_size" in req_fields, "the width field is gone from the request"
