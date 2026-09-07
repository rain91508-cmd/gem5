"""Phase A lane-accuracy unit test for O3CoreBareMetalTbCL._dcache_fwd_probe.

Validates the byte-lane-accurate store→PTE-walk visibility overlay
(2026-09-07 plan-set, Phase A): a walker PTE read of an 8-byte-aligned
physical address returns the backing-memory word overlaid, per byte lane,
by every captured TB-side store whose byte range intersects [pa, pa+8);
youngest (later in _dcache_store_pending) wins per lane; uncovered lanes
fall back to backing memory; no coverage -> None.

The probe and the memory helpers are the REAL unbound functions from the
TB class, borrowed onto a lightweight fake `self` — no PyMTL3 elaboration
needed (the probe only touches pages/_dcache_store_pending/_cfg_exit_addr).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from o3.interfaces.lsq_dcache_ifc import StoreToDCacheReq
from o3_testbench.o3_core_bare_metal_tb_cl import O3CoreBareMetalTbCL

PTE = 0x80005000  # 8-byte-aligned PTE word under test


class _FakeTb:
    """Minimal `s` carrying only the state the probe + mem helpers use."""

    _PAGE_SIZE = O3CoreBareMetalTbCL._PAGE_SIZE
    _PAGE_SHIFT = O3CoreBareMetalTbCL._PAGE_SHIFT
    _PAGE_MASK = O3CoreBareMetalTbCL._PAGE_MASK
    _get_page = O3CoreBareMetalTbCL._get_page
    _norm_addr = O3CoreBareMetalTbCL._norm_addr
    mem_read = O3CoreBareMetalTbCL.mem_read
    mem_write = O3CoreBareMetalTbCL.mem_write
    _dcache_fwd_probe = O3CoreBareMetalTbCL._dcache_fwd_probe

    def __init__(self, exit_addr=0x80001000):
        self.pages = {}
        self._dcache_store_pending = []
        self._cfg_exit_addr = exit_addr


def _store(tb, pa, size, data, cbo_type=0):
    tb._dcache_store_pending.append(
        StoreToDCacheReq(
            phys_addr=pa, size=size, data=data, cbo_type=cbo_type, idx=0
        )
    )


def test_empty_pending_returns_none():
    tb = _FakeTb()
    tb.mem_write(PTE, 8, 0x1122334455667788)
    assert tb._dcache_fwd_probe(PTE) is None


def test_no_intersection_returns_none():
    tb = _FakeTb()
    _store(tb, PTE + 8, 8, 0xDEADBEEFCAFEBABE)  # next word only
    assert tb._dcache_fwd_probe(PTE) is None


def test_lane_merge_partial_stores_youngest_wins_with_memory_fallback():
    """4B store (lower lanes) + 1B store (overwrites one of its lanes,
    younger) + 2B store (upper lanes); middle lanes fall back to memory."""
    tb = _FakeTb()
    tb.mem_write(PTE, 8, 0xAAAAAAAAAAAAAAAA)  # backing: all lanes 0xAA
    _store(tb, PTE + 0, 4, 0x11223344)  # oldest: lanes 0-3 = 44 33 22 11
    _store(tb, PTE + 2, 1, 0x55)  #       lanes: 2 = 55 (overwrites 22)
    _store(tb, PTE + 6, 2, 0xBEEF)  # youngest: lanes 6-7 = EF BE
    # lanes byte0..7: 44 33 55 11 AA AA EF BE
    expected = 0xBEEFAAAA11553344
    assert tb._dcache_fwd_probe(PTE) == expected


def test_younger_full_store_supersedes_older_partial():
    tb = _FakeTb()
    tb.mem_write(PTE, 8, 0x0000000000000000)
    _store(tb, PTE + 3, 2, 0xF00D)  # old partial
    _store(tb, PTE, 8, 0x0102030405060708)  # young full 8B, aligned
    assert tb._dcache_fwd_probe(PTE) == 0x0102030405060708


def test_store_crossing_word_boundary_splits_across_words():
    """A 4B store at PTE+6 covers lanes 6-7 of the PTE word and lanes 0-1
    of the next word (mirrors the byte-wise mem_write semantics)."""
    tb = _FakeTb()
    tb.mem_write(PTE, 8, 0xAAAAAAAAAAAAAAAA)
    tb.mem_write(PTE + 8, 8, 0xBBBBBBBBBBBBBBBB)
    _store(tb, PTE + 6, 4, 0x44332211)  # bytes 11 22 at PTE+6/7, 33 44 at +8/9
    assert tb._dcache_fwd_probe(PTE) == 0x2211AAAAAAAAAAAA
    assert tb._dcache_fwd_probe(PTE + 8) == 0xBBBBBBBBBBBB4433


def test_cbo_zero_covers_block_lanes():
    tb = _FakeTb()
    tb.mem_write(PTE, 8, 0xCCCCCCCCCCCCCCCC)
    _store(tb, PTE, 8, 0x1111111111111111)  # older
    _store(tb, PTE, 64, 0, cbo_type=4)  # CBO.ZERO the 64B block, younger
    assert tb._dcache_fwd_probe(PTE) == 0x0000000000000000


def test_cbo_inval_clean_flush_write_nothing():
    tb = _FakeTb()
    tb.mem_write(PTE, 8, 0x1234567887654321)
    for hint in (1, 2, 3):
        _store(tb, PTE, 8, 0xFFFFFFFFFFFFFFFF, cbo_type=hint)
    assert tb._dcache_fwd_probe(PTE) is None


def test_exit_store_suppressed_from_overlay():
    tb = _FakeTb(exit_addr=0x80001000)
    tb.mem_write(0x80001000, 8, 0x0)
    _store(tb, 0x80001000, 8, 0x1)  # tohost write: suppressed at writeback
    assert tb._dcache_fwd_probe(0x80001000) is None
