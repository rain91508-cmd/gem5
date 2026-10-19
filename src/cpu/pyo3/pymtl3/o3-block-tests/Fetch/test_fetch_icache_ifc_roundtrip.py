"""ADR-0052 I2: a cache line must survive the message round-trip.

`icache_resp_data` is one full line -- 512 bits at `CacheBlkSize = 64` -- because
the fetch unit reads instructions out of it by byte offset. It was serialized
through `_u64`, which truncates it to its first 8 bytes. Nothing functional
noticed, because readers touch the attribute (`icache_cl.py:403`,
`per_thread_fetch_cl.py:1836`); the loss is on the `to_dict`/`from_dict` path the
round-trip fidelity tests and any future trace artifact use. A gate artifact that
silently reports the top 7 bytes of every fetched line as zero is worse than no
artifact, because it is the thing you reach for when fetch data is the suspect.
"""

from o3.interfaces.fetch_icache_ifc import (
    FetchToICacheReq,
    ICacheToFetchResp,
)
from o3.interfaces.types import _uLine
from o3.params import O3Params as P


def _distinct_line_pattern():
    """A line in which EVERY byte differs, so a truncation cannot hide."""
    data = 0
    for byte in range(P.CacheBlkSize):
        data |= (0x10 + byte) << (byte * 8)
    return data


def test_the_line_width_is_the_cache_block_and_not_sixty_four_bits():
    """`_uLine` is sized from `CacheBlkSize`, so the coercion follows the geometry.

    If the block size ever changes, a `_u64` left in its place would truncate at
    8 bytes regardless -- which is the failure this pin exists to make loud.
    """
    full = (1 << (P.CacheBlkSize * 8)) - 1
    assert _uLine(full) == full, (
        f"_uLine masks to {_uLine(full).bit_length()} bits but a "
        f"{P.CacheBlkSize} B line needs {P.CacheBlkSize * 8} bits"
    )
    assert _uLine(full) >> 64 != 0, "the mask still clips at 64 bits"


def test_a_full_cache_line_survives_the_response_round_trip():
    """Every byte of a fetched line is present after to_dict/from_dict."""
    data = _distinct_line_pattern()
    resp = ICacheToFetchResp(
        icache_resp_valid=True,
        icache_resp_data=data,
        icache_resp_txn_id=7,
        icache_resp_fault=0,
        icache_resp_fault_addr=0x8000_1040,
    )
    back = ICacheToFetchResp.from_dict(resp.to_dict())
    assert back.icache_resp_data == data, (
        f"line truncated in serialization: kept {back.icache_resp_data.bit_length()} "
        f"bits of {data.bit_length()} -- fetch data above byte 7 reads as zero"
    )
    # The last byte is the one a _u64 mask destroys first.
    assert (back.icache_resp_data >> (P.CacheBlkSize * 8 - 8)) & 0xFF == (
        0x10 + P.CacheBlkSize - 1
    )


def test_the_request_still_carries_only_address_and_transaction_identity():
    """ADR-0052 D2 as landed: the I-cache is not told anything about the fetch target.

    The fetch target's byte count is a predictor-side fact that Fetch already
    holds from the FTQ entry (`end_pc - start_pc`), so it is NOT a field on the
    memory interface: an MSHR would have to carry a BAC value through a
    multi-cycle miss and return it for a target that may have been squashed.
    If this test starts failing because a `ft_len` appeared here, that is the
    decision being re-litigated, and ADR-0052 D2 is where it is recorded.
    """
    fields = set(FetchToICacheReq.__dataclass_fields__)
    assert not (fields & {"ft_len", "ft_end_pc", "bb_idx"}), (
        f"the memory interface is carrying predictor state: {sorted(fields)}"
    )
    resp_fields = set(ICacheToFetchResp.__dataclass_fields__)
    assert not (resp_fields & {"ft_len", "bb_idx"})
