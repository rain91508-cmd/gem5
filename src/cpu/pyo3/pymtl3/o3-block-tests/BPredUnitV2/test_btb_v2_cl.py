"""Tests for BTBv2CL — window-organized BTB (CL level), v2 frontend.

Spec: `docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md` — §1.2 (ports),
§1.6.1 (sub-block ports), **§3.6 (storage — the primary reference)**, §7 (params).
Plan: `docs/superpowers/plans/2026-09-20-plan-v2-tdd.md` §4 (Layer 1).

TDD: every test below was watched fail (RED) before the production code that
makes it pass was written; the RED evidence is quoted in the Layer 1 report.

Keying under test (§3.6)::

    wbase = align_down(pc, FT_SIZE)
    win   = wbase >> log2(FT_SIZE)
    index = win % num_sets          # NOT (wbase >> 1) % num_sets
    tag   = (win >> log2(num_sets)) & ((1 << cfg_tag_bits) - 1)

The naive `(wbase >> 1) % num_sets` collapses *every* aligned window into
set 0 (the A1/F1 defect); test_window_index_is_the_window_number_modulo_num_sets
is the regression guard for it.

Clock convention: a callee call made between `sim_tick()`s belongs to the
current cycle; the install is consumed by that cycle's `up_process` and becomes
readable one cycle later, i.e. after `tick(2)` from the call site — the landed
v1 BTB contract (`btb_cl.py`, `test_btb_cl.py::test_access_hit_after_install`).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from conftest import tick
from pymtl3 import DefaultPassGroup

from o3.interfaces.types import BranchType
from o3.btb_v2_cl import BTBv2CL
from o3.interfaces.bpu_btb_ifc_v2 import (
    BTBFlushReq,
    BTBUpdateReqV2,
    BTBWindowReq,
)

FT_SIZE = 32
SLOTS = FT_SIZE // 2  # 16: FT_SIZE / minInstSize (§7)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def make_btb(
    cfg_num_sets=16, cfg_ways=4, cfg_tag_bits=16, cfg_ft_size=FT_SIZE, cfg_num_threads=1
):
    """Construct a BTBv2CL DUT with real pymtl3 simulation setup."""
    dut = BTBv2CL(
        cfg_num_sets=cfg_num_sets,
        cfg_ways=cfg_ways,
        cfg_tag_bits=cfg_tag_bits,
        cfg_ft_size=cfg_ft_size,
        cfg_num_threads=cfg_num_threads,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def wbase_of(pc):
    """align_down(pc, FT_SIZE) — the window base the DUT must report."""
    return pc - (pc % FT_SIZE)


def install(
    dut,
    pc,
    target=0,
    tid=0,
    br_type=int(BranchType.DirectUncond),  # F-26r: the landed BranchType encoding
    is_call=False,
    is_return=False,
    is_indirect=False,
    is_uncond=False,
    inst_size=1,
):
    """Issue one `btb_update_req` per-branch install (§1.6.1)."""
    dut.update_req(
        BTBUpdateReqV2(
            valid=True,
            pc=pc,
            target=target,
            tid=tid,
            br_type=br_type,
            is_call=is_call,
            is_return=is_return,
            is_indirect=is_indirect,
            is_uncond=is_uncond,
            inst_size=inst_size,
        )
    )


def settle(dut):
    """Let one buffered request become visible (see the clock convention)."""
    tick(dut, 2)


def install_many(dut, base, members):
    """Install a whole window, respecting the <=8-installs-per-cycle port.

    Spec §1.6.1: `btb_update_req` is `<=8/cycle pending`; `update_req.rdy()`
    reports the free pending slots, so a caller must not exceed it.
    """
    n = 0
    for off, kwargs in members:
        assert dut.update_req.rdy(), "install port not ready (<=8/cycle, §1.6.1)"
        install(dut, base + 2 * off, **kwargs)
        n = n + 1
        if n % 8 == 0:
            settle(dut)
    if n % 8 != 0:
        settle(dut)


def read(dut, pc, tid=0):
    """One `window_req` — the aligned window of `pc` (§1.2)."""
    return dut.window_req(BTBWindowReq(start_pc=pc, tid=tid))


# ---------------------------------------------------------------------------
# L1.1 — window read
# ---------------------------------------------------------------------------


def test_window_read_returns_records_of_the_aligned_window():
    """§3.6: a read returns all records of align_down(pc) and the right base."""
    btb = make_btb()
    base = 0x1000
    for off in (0, 3, 7):
        install(btb, base + 2 * off)
        settle(btb)

    # start_pc in the MIDDLE of the window still reads the whole window.
    resp = read(btb, base + 5)
    assert resp.window_base == base
    assert resp.count == 3
    assert sorted(r.offset for r in resp.records) == [0, 3, 7]

    # ... and every returned record is valid (raw, unfiltered, §1.2).
    assert all(r.valid for r in resp.records)


def test_window_read_of_an_empty_window_reports_the_base_and_no_records():
    """A never-installed window reads as empty, with the base still correct."""
    btb = make_btb()
    resp = read(btb, 0x2ABC)
    assert resp.window_base == 0x2AA0
    assert resp.count == 0
    assert resp.records == []


# ---------------------------------------------------------------------------
# L1.2 — indexing (A1/F1 regression guard)
# ---------------------------------------------------------------------------


def test_window_index_is_the_window_number_modulo_num_sets():
    """§3.6: `index = win % num_sets` with `win = wbase >> log2(FT_SIZE)`.

    Regression guard for A1/F1.  The naive `(wbase >> 1) % num_sets` maps BOTH
    of these aligned windows onto set 0 (0>>1 % 16 == 0 and 0x100>>1 % 16 ==
    128 % 16 == 0), so the second install destroys the first.  Indexing the
    WINDOW NUMBER puts them in sets 0 and 8.
    """
    btb = make_btb(cfg_num_sets=16)
    install(btb, 0x000, target=0xA000)
    settle(btb)
    install(btb, 0x100, target=0xB000)
    settle(btb)

    assert read(btb, 0x000).count == 1
    assert read(btb, 0x100).count == 1
    assert read(btb, 0x000).records[0].target == 0xA000
    assert read(btb, 0x100).records[0].target == 0xB000

    # The window number, not the 2B-slot number, is what is indexed.
    assert btb._index(0x000) == 0
    assert btb._index(0x100) == 8
    assert btb._index(0x1E0) == 15


# ---------------------------------------------------------------------------
# L1.3 — tag
# ---------------------------------------------------------------------------


def test_aliasing_windows_are_distinguished_by_tag():
    """§3.6: windows aliasing to one set are told apart by `(win >> log2(sets))`."""
    btb = make_btb(cfg_num_sets=16, cfg_ways=4)
    a, b = 0x000, 0x200  # win 0 and win 16: same set 0, tags 0 and 1
    assert btb._index(a) == btb._index(b) == 0
    assert (btb._tag(a), btb._tag(b)) == (0, 1)

    install(btb, a, target=0xA000)
    settle(btb)
    install(btb, b, target=0xB000)
    settle(btb)

    ra, rb = read(btb, a), read(btb, b)
    assert ra.count == 1 and rb.count == 1
    assert ra.records[0].target == 0xA000
    assert rb.records[0].target == 0xB000


def test_tag_is_masked_to_cfg_tag_bits():
    """§3.6: `tag = (win >> log2(num_sets))` masked to `cfg_tag_bits`."""
    btb = make_btb(cfg_num_sets=4, cfg_tag_bits=3)
    # win = 0x20>>5 = 1 -> (1 >> 2) = 0; win = 0x4000>>5 = 512 -> 512 >> 2 = 128
    assert btb._tag(0x20) == 0
    assert btb._tag(0x4000) == 128 & 0x7


# ---------------------------------------------------------------------------
# L1.4 — record round-trip
# ---------------------------------------------------------------------------


def test_record_fields_round_trip_through_an_install():
    """§3.6 record: every field survives install -> read; `pc` is derived."""
    btb = make_btb()
    base = 0x2000
    install(
        btb,
        base + 2 * 9,
        target=0xDEADBEEF,
        tid=0,
        br_type=int(BranchType.CallDirect),
        is_call=True,
        is_return=False,
        is_indirect=False,
        is_uncond=True,
        inst_size=1,
    )
    settle(btb)

    resp = read(btb, base)
    assert resp.count == 1
    rec = resp.records[0]
    assert rec.valid is True
    assert rec.offset == 9
    assert rec.target == 0xDEADBEEF
    assert rec.br_type == int(BranchType.CallDirect)
    assert rec.is_call is True
    assert rec.is_return is False
    assert rec.is_indirect is False
    assert rec.is_uncond is True
    assert rec.inst_size == 1
    # `pc` is DERIVED, never a record field (spec §1.2) — the resp has no `pc`.
    assert not hasattr(rec, "pc")


def test_record_pc_is_the_window_base_plus_twice_the_offset():
    """§3.6: the branch pc of a record is `window_base + 2*offset`."""
    btb = make_btb()
    base = 0x3000
    install(btb, base + 2 * 4, target=0x11)
    install(btb, base + 2 * 11, target=0x22)
    settle(btb)

    resp = read(btb, base + 30)  # an unaligned probe pc still reads the window
    derived = sorted(base + 2 * r.offset for r in resp.records)
    assert derived == [base + 8, base + 22]
    assert sorted(r.target for r in resp.records) == [0x11, 0x22]


# ---------------------------------------------------------------------------
# L1.5 — all 16 slots may hold members
# ---------------------------------------------------------------------------


def test_all_sixteen_slots_of_a_window_may_hold_members():
    """§3.6 + R8: the cap is 16 = FT_SIZE/minInstSize, not 1 (v1's structural cap)."""
    btb = make_btb()
    base = 0x4000
    for off in range(SLOTS):
        install(btb, base + 2 * off, target=0x1000 + 4 * off)
        settle(btb)

    resp = read(btb, base)
    assert resp.count == SLOTS
    assert sorted(r.offset for r in resp.records) == list(range(SLOTS))
    assert sorted(r.target for r in resp.records) == [
        0x1000 + 4 * off for off in range(SLOTS)
    ]


# ---------------------------------------------------------------------------
# L1.6 — shared per-set target slots
# ---------------------------------------------------------------------------


def test_records_of_one_set_read_their_targets_from_the_shared_pool():
    """§3.6: the pool is per SET and shared by all ways; a slot read resolves."""
    # cfg_num_sets=1 puts every window in the one set and its one pool.
    btb = make_btb(cfg_num_sets=1, cfg_ways=2)
    base = 0x5000
    for idx in range(4):
        install(btb, base + 2 * (2 * idx), target=0xA000 + idx)
        settle(btb)

    resp = read(btb, base)
    assert resp.count == 4
    # Every record resolved to its own address out of the one pool...
    assert sorted(r.target for r in resp.records) == [0xA000, 0xA001, 0xA002, 0xA003]
    # ...and each of them holds a distinct slot in the 16-deep pool.
    slots = sorted(r.slot for r in resp.records)
    assert len(set(slots)) == 4
    assert all(1 <= sl <= SLOTS for sl in slots)


def test_a_later_install_overwrites_the_pool_slot_it_reuses():
    """§3.6: an overwrite that reuses a slot must make the pool read the NEW target."""
    btb = make_btb(cfg_num_sets=1)
    base = 0x6000
    install(btb, base + 2 * 3, target=0xAAAA)
    settle(btb)
    assert read(btb, base).records[0].target == 0xAAAA

    # Same window, same slot: the record is overwritten and the pool re-written.
    install(btb, base + 2 * 3, target=0xBBBB)
    settle(btb)
    resp = read(btb, base)
    assert resp.count == 1
    assert resp.records[0].target == 0xBBBB


# ---------------------------------------------------------------------------
# L1.7 — slot occupancy is recomputed from live records
# ---------------------------------------------------------------------------


def test_evicting_a_slot_consumer_frees_its_slot():
    """§3.6: occupancy is recomputed each pass, so eviction releases slots.

    Window A fills all 16 pool slots of the one set.  Window B then needs a
    slot of its own: with recomputed occupancy, evicting A's way frees all 16
    and B's record reads its real target.  With leaked refcounts the pool would
    stay full and B would read the null slot (target 0) or hard-fail.
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=2)
    a, b = 0x000, 0x020  # one set (num_sets=1), tags 0 and 1
    install_many(btb, a, [(off, {"target": 0xA000 + off}) for off in range(SLOTS)])
    assert read(btb, a).count == SLOTS

    install(btb, b, target=0xBEEF)
    settle(btb)
    rb = read(btb, b)
    assert rb.count == 1
    assert rb.records[0].target == 0xBEEF
    assert rb.records[0].is_valid is True
    # ...and the evicted window is gone, so its slots are the ones released.
    assert read(btb, a).count == 0


# ---------------------------------------------------------------------------
# L1.8 — evict-to-admit
# ---------------------------------------------------------------------------


def test_invalid_ways_are_filled_before_a_valid_way_is_evicted():
    """§3.6 admission 3: an invalid way is preferred over evicting a live one."""
    btb = make_btb(cfg_num_sets=1, cfg_ways=4)
    wins = [0x000, 0x020, 0x040, 0x060]  # tags 0..3, all in set 0
    for i, w in enumerate(wins):
        install(btb, w, target=0xA000 + i)
        settle(btb)

    # Four distinct windows coexist: none was evicted to admit a later one.
    for i, w in enumerate(wins):
        resp = read(btb, w)
        assert resp.count == 1
        assert resp.records[0].target == 0xA000 + i


def test_a_full_set_evicts_the_least_recently_used_way():
    """§3.6 admission 3: once no way is invalid, the LRU way is the victim."""
    btb = make_btb(cfg_num_sets=1, cfg_ways=4)
    for i, w in enumerate([0x000, 0x020, 0x040, 0x060]):
        install(btb, w, target=0xA000 + i)
        settle(btb)
    # Install order leaves way 0 (the first window) as the LRU.
    install(btb, 0x080, target=0xB000)
    settle(btb)

    assert read(btb, 0x000).count == 0  # the LRU victim
    for i, w in enumerate([0x020, 0x040, 0x060]):
        assert read(btb, w).records[0].target == 0xA001 + i
    assert read(btb, 0x080).records[0].target == 0xB000


def test_evict_to_admit_never_hard_fails_a_whole_window_replacement():
    """§3.6 admission 4: `needed <= 16 = S`, so admission never hard-fails."""
    btb = make_btb(cfg_num_sets=1, cfg_ways=2)
    a, c = 0x000, 0x040  # tags 0 and 2, one set
    install_many(btb, a, [(off, {"target": 0xA000 + off}) for off in range(SLOTS)])
    assert read(btb, a).count == SLOTS

    # A second whole window replaces the first: 16 slots need 16 slots.
    install_many(btb, c, [(off, {"target": 0xC000 + off}) for off in range(SLOTS)])
    rc = read(btb, c)
    assert rc.count == SLOTS
    assert sorted(r.target for r in rc.records) == [
        0xC000 + off for off in range(SLOTS)
    ]


# ---------------------------------------------------------------------------
# L1.9 — same-window trainings coalesce
# ---------------------------------------------------------------------------


def test_same_window_trainings_in_one_pass_coalesce_into_one_write():
    """§3.6 admission 1: same-window installs are ONE merged window write.

    Three members of one window arrive in the same cycle.  A one-write-per-pass
    implementation that did not group them would keep only the last.
    """
    btb = make_btb()
    base = 0x7000
    install(btb, base + 2 * 1, target=0x01)
    install(btb, base + 2 * 5, target=0x05)
    install(btb, base + 2 * 9, target=0x09)
    assert btb.update_req.rdy()  # all three were accepted
    settle(btb)

    resp = read(btb, base)
    assert resp.count == 3
    assert sorted(r.offset for r in resp.records) == [1, 5, 9]
    assert sorted(r.target for r in resp.records) == [0x01, 0x05, 0x09]


def test_a_later_install_leaves_the_windows_sibling_records_untouched():
    """§3.6 admission 2: a way hit overwrites one record; siblings survive."""
    btb = make_btb()
    base = 0x8000
    install(btb, base + 2 * 2, target=0x02)
    settle(btb)
    install(btb, base + 2 * 12, target=0x12)
    settle(btb)

    resp = read(btb, base)
    assert sorted(r.offset for r in resp.records) == [2, 12]
    assert sorted(r.target for r in resp.records) == [0x02, 0x12]


# ---------------------------------------------------------------------------
# L1.10 — one MRU update per window_req (ADR-0019)
# ---------------------------------------------------------------------------


def test_window_read_promotes_the_hit_way_to_mru():
    """§1.2/ADR-0019: the read's ONE MRU update must actually land.

    One set, two ways.  Reading window A must promote A's way, making B the
    LRU; the next install therefore evicts B.  This is the ADR-0019 regression
    guard: if the read's MRU update were dropped, A would be evicted instead.
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=2)
    a, b, c = 0x000, 0x020, 0x040  # tags 0, 1, 2
    install(btb, a, target=0xA000)
    settle(btb)
    install(btb, b, target=0xB000)
    settle(btb)

    read(btb, a)  # buffers the MRU update for A's way
    tick(btb)

    install(btb, c, target=0xC000)
    settle(btb)
    assert read(btb, c).records[0].target == 0xC000
    assert read(btb, a).records[0].target == 0xA000  # the just-read window survives
    assert read(btb, b).count == 0  # B was the LRU and paid for it


def test_window_read_miss_does_not_disturb_the_lru_order():
    """§1.2: only a hit way is promoted; a miss promotes nothing."""
    btb = make_btb(cfg_num_sets=1, cfg_ways=2)
    a, b, c = 0x000, 0x020, 0x040
    install(btb, a, target=0xA000)
    settle(btb)
    install(btb, b, target=0xB000)
    settle(btb)

    assert read(btb, 0x1E0).count == 0  # a miss (win 15, tag 15, same set)
    tick(btb)

    # LRU order unchanged: A (installed first) is still the victim.
    install(btb, c, target=0xC000)
    settle(btb)
    assert read(btb, a).count == 0
    assert read(btb, b).records[0].target == 0xB000


def test_window_req_rdy_is_false_until_the_cycle_consumes_the_read():
    """§1.2: `rdy()` = MRU slot free — depth 1, so updates cannot be dropped."""
    btb = make_btb()
    install(btb, 0x9000, target=0x9001)
    settle(btb)

    assert btb.window_req.rdy() is True
    read(btb, 0x9000)
    assert btb.window_req.rdy() is False  # the slot is taken this cycle
    tick(btb)
    assert btb.window_req.rdy() is True


# ---------------------------------------------------------------------------
# L1.11 — flush and visibility
# ---------------------------------------------------------------------------


def test_flush_clears_every_way_of_every_set():
    """§3.6: `flush` = clear all ways."""
    btb = make_btb(cfg_num_sets=16, cfg_ways=4)
    pcs = [0x000, 0x100, 0x200, 0x3000]
    for pc in pcs:
        install(btb, pc, target=0xF000 + pc)
        settle(btb)
    assert all(read(btb, pc).count == 1 for pc in pcs)

    btb.flush_req(BTBFlushReq(valid=True))
    settle(btb)
    assert all(read(btb, pc).count == 0 for pc in pcs)


def test_install_is_visible_exactly_one_cycle_after_acceptance():
    """§3.6/§3.5: `pending -> next -> state`; visibility is 1 cycle after accept."""
    btb = make_btb()
    base = 0xA000
    install(btb, base + 2 * 6, target=0xABCD)

    # Same cycle as the call: the install has not even been applied yet.
    assert read(btb, base).count == 0
    # After one cycle it has been applied to _next_* but not committed.
    tick(btb)
    assert read(btb, base).count == 0
    # One more cycle and the commit has landed: visible.
    tick(btb)
    resp = read(btb, base)
    assert resp.count == 1
    assert resp.records[0].offset == 6
    assert resp.records[0].target == 0xABCD

    # The window read is a PURE READ of committed state: it must not see an
    # install that has only reached the `_next_` shadow (spec §1.2, §4.1).
    install(btb, base + 2 * 1, target=0x1234)
    tick(btb)  # applied to _next_*, not yet committed
    mid = read(btb, base)
    assert mid.count == 1
    assert [r.offset for r in mid.records] == [6]


# ---------------------------------------------------------------------------
# L1.12 — return / indirect records ride metadata only
# ---------------------------------------------------------------------------


def test_return_and_indirect_records_consume_no_target_slot():
    """§1.2/ADR-0047 §1: returns and indirects take no pool slot.

    Window A stores 16 returns/indirects (0 slots).  Window B then needs all
    16 slots of the same set: if the metadata-only records had consumed slots,
    the pool could not host B and B's targets would not resolve.
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=1)
    a, b = 0x000, 0x020
    install_many(
        btb,
        a,
        [(off, {"target": 0xFFFF, "br_type": int(BranchType.Return), "is_return": True}) for off in range(SLOTS)],
    )
    install_many(
        btb,
        a,
        [(off, {"target": 0xEEEE, "br_type": int(BranchType.CallIndirect), "is_indirect": True}) for off in range(SLOTS)],
    )
    ra = read(btb, a)
    assert ra.count == SLOTS
    assert all(r.is_indirect for r in ra.records)
    assert all(r.slot == 0 for r in ra.records)
    assert all(r.target == 0 for r in ra.records)

    install_many(btb, b, [(off, {"target": 0xB000 + off}) for off in range(SLOTS)])
    rb = read(btb, b)
    assert rb.count == SLOTS
    assert sorted(r.target for r in rb.records) == [
        0xB000 + off for off in range(SLOTS)
    ]
    assert all(r.slot > 0 for r in rb.records)


def test_direct_call_records_consume_a_slot_and_return_call_records_do_not():
    """§3.6: slot consumption follows the target source, not the "call" bit.

    A direct call's target is in the entry (slot consumer); an indirect call's
    target comes from iPred at predict (metadata only).
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=1)
    base = 0xC000
    install(btb, base, target=0xD000, br_type=int(BranchType.CallDirect), is_call=True)
    install(btb, base + 2, target=0xE000, br_type=int(BranchType.CallIndirect), is_call=True, is_indirect=True)
    settle(btb)

    resp = read(btb, base)
    assert resp.count == 2
    by_off = {r.offset: r for r in resp.records}
    assert by_off[0].target == 0xD000
    assert by_off[0].is_valid is True and by_off[0].slot > 0
    assert by_off[1].target == 0
    assert by_off[1].is_valid is False and by_off[1].slot == 0


# ---------------------------------------------------------------------------
# F-26 — pool depth vs REAL branch density (measured, not assumed)
# ---------------------------------------------------------------------------
#
# The per-set target-slot pool is `cfg_slots + 1` declared / `cfg_slots` usable
# (index 0 is the null slot).  One set can host `ways` windows, so the
# structural worst case is `ways * cfg_slots` slot consumers — 64 at 4 ways.
# The open question is whether that worst case is *reachable*, because it is
# what decides whether the pool should be `cfg_slots` or `ways * cfg_slots`.
#
# Measured on the riscv-tests corpus (172 ELFs: rv64ui/rv64ua/rv64uc/rv64si/
# rv64mi, both -p and -v), disassembled with
# `toolchain/riscv/bin/riscv64-unknown-elf-objdump -d --no-show-raw-insn`:
#
#   branches per aligned 32B window   windows
#          1                          4341
#          2                          2664
#          3                          1660
#          4                           425
#          5                           211
#          6                             4
#          7                             2
#          8                             4
#         16 (pathological)             0
#
# Max observed = 8, i.e. HALF the slot count.  These tests pin that
# measurement so a future change to the pool depth is made against data.

# Real-code worst case, from the measurement above.
MEASURED_MAX_DENSE = 8


def test_pool_covers_a_real_dense_window_resident_plus_one():
    """A window at the MEASURED worst-case density, plus a second window in
    the same set, both stay fully readable — no eviction of the dense one.

    This is the property the spec's `needed <= 16` was protecting: real code
    must not have its BTB entries destroyed by pool pressure.  At the measured
    max of 8 slot consumers, at least two such windows fit a 16-slot pool.
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=4)
    a, b = 0x000, 0x020  # same set (num_sets=1), different tags

    install_many(btb, a, [(off, {"target": 0xA000 + off}) for off in range(MEASURED_MAX_DENSE)])
    ra = read(btb, a)
    assert ra.count == MEASURED_MAX_DENSE

    # A second window at the same real density must coexist.
    install_many(btb, b, [(off, {"target": 0xB000 + off}) for off in range(MEASURED_MAX_DENSE)])

    ra2, rb = read(btb, a), read(btb, b)
    assert ra2.count == MEASURED_MAX_DENSE, (
        "a second real-density window must not evict the first: "
        f"pool is {btb._cfg_pool - 1} slots, needed 2 x {MEASURED_MAX_DENSE}"
    )
    assert rb.count == MEASURED_MAX_DENSE
    assert sorted(r.target for r in ra2.records[: ra2.count]) == [
        0xA000 + off for off in range(MEASURED_MAX_DENSE)
    ]
    assert sorted(r.target for r in rb.records[: rb.count]) == [
        0xB000 + off for off in range(MEASURED_MAX_DENSE)
    ]


def test_pool_depth_is_the_documented_null_plus_slots():
    """Pin the pool's declared shape: `cfg_slots + 1` with index 0 = null.

    F-26 records that §3.6's `targets[16]` and the "never hard-fails"
    invariant only reconcile with this +1/null convention.
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=4)
    assert btb._cfg_slots == SLOTS
    assert btb._cfg_pool == SLOTS + 1

    # A slot-consuming record never claims the null slot.
    install_many(btb, 0x000, [(0, {"target": 0xDEAD})])
    r = read(btb, 0x000)
    assert r.records[0].slot >= 1, "slot 0 is the null slot and is never handed out"
    assert r.records[0].target == 0xDEAD


def test_pool_exhaustion_across_ways_is_reached_only_past_the_measured_max():
    """Document the pathological boundary: at 4 ways x full windows the pool
    DOES evict, and that is the behaviour F-26's pool-depth question is about.

    Passes today because eviction is graceful (older ways are destroyed and
    the new window is readable).  If the pool is ever sized to `ways * slots`,
    every window here becomes co-resident and this test's assertions still
    hold — it pins "graceful", not "no eviction".
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=4)
    # 3 dense windows = 48 slot consumers > 16-slot pool.
    for w in range(3):
        install_many(btb, w * 0x20, [(off, {"target": 0xC000 + w * 0x100 + off}) for off in range(SLOTS)])

    # Every install succeeded (admission never hard-fails) and every window
    # that survives reads back its OWN targets — never another window's.
    live = 0
    for w in range(3):
        r = read(btb, w * 0x20)
        if r.count == 0:
            continue
        live += 1
        for k in range(r.count):
            off = r.records[k].offset
            assert r.records[k].target == 0xC000 + w * 0x100 + off, (
                f"window {w} offset {off} read a foreign target "
                f"{r.records[k].target:#x}"
            )
    assert live >= 1, "at least one window must survive the pool cap"
