"""Tests for the BTB_v2 storage laws — on `BTBBankV2CL`, the component that holds them.

Spec: `docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md` — §1.2 (ports),
§1.6.1 (sub-block ports), **§3.6 (storage — the primary reference)**, §7 (params).
Plan: `docs/superpowers/plans/2026-09-20-plan-v2-tdd.md` §4 (Layer 1).

#52 moved this file's DUT from `BTBv2CL` to `BTBBankV2CL`, and the reason is that
the two are no longer the same component: the array is now a partition of banks
with no storage of its own, while everything §3.6 pins — the window organization,
the per-set target pool, the per-set LRU row, admission 1-4, the re-tag destroy —
is a property of ONE bank's sets.  A bank constructed with `cfg_num_banks=1` owns
every set of the array, so its LOCAL set index is the array's GLOBAL one and not
one expectation below changes.  The array's own laws (routing, per-bank ports, the
flush broadcast, the census sum) are pinned in `test_btb_v2_ports.py`.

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

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from conftest import tick
from o3.btb_bank_v2_cl import BTBBankV2CL, BTBBankV2Cfg

from o3.interfaces.bpu_btb_ifc_v2 import (
    last2byte_key,
    start_from_key,
    BTBFlushReq,
    BTBUpdateReqV2,
    BTBWindowRecord,
    BTBWindowReq,
    BTBWindowResp,
)
from o3.interfaces.types import BranchType
from pymtl3 import DefaultPassGroup

FT_SIZE = 32
SLOTS = FT_SIZE // 2  # 16: FT_SIZE / minInstSize (§7)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def make_btb(
    cfg_num_sets=16,
    cfg_ways=4,
    cfg_tag_bits=16,
    cfg_ft_size=FT_SIZE,
    cfg_num_threads=1,
):
    """Construct a one-bank BTB DUT with real pymtl3 simulation setup.

    `cfg_num_banks=1` is the degenerate partition: this bank owns all
    `cfg_num_sets` rows, so the array's set numbering and the bank's local
    numbering are the same numbers (§3.6's index law with no bank field).
    """
    dut = BTBBankV2CL(cfg=BTBBankV2Cfg(num_sets=cfg_num_sets, ways=cfg_ways, tag_bits=cfg_tag_bits, ft_size=cfg_ft_size, num_threads=cfg_num_threads, num_banks=1, bank_id=0))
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
    br_type=int(
        BranchType.DirectUncond
    ),  # F-26r: the landed BranchType encoding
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
            # ADR-0051: install by the branch's LAST-2-BYTE key.
            key=last2byte_key(pc, inst_size),
            target=target,
            tid=tid,
            br_type=br_type,
            is_call=is_call,
            is_return=is_return,
            is_indirect=is_indirect,
            is_uncond=is_uncond,
        )
    )


def install_at_slot(dut, base, off, **kwargs):
    """Place a record at window slot `off` of the window based at `base`.

    ADR-0051: the BTB is addressed by the branch's LAST-2-BYTE key, so a record at
    slot `off` has key `base + 2*off` and start `key - (sz - 2)`.  Tests in this file
    that assert on storage — which slot a record occupies, which pool slot it holds,
    which sibling survives — speak in slots, because slots are what they check; this
    helper is the one place that turns a slot into the address the DUT expects.
    """
    install(
        dut,
        start_from_key(base + 2 * off, kwargs.get("inst_size", 1)),
        **kwargs,
    )


def settle(dut):
    """Let one buffered request become visible (see the clock convention)."""
    tick(dut, 2)


def install_many(dut, base, members):
    """Install a whole window, respecting the <=8-installs-per-cycle port.

    Spec §1.6.1: `btb_update_req` is `<=8/cycle pending`; `update_req.rdy()`
    reports the free pending slots, so a caller must not exceed it.

    **`members` is slot-denominated, and ADR-0051 says what a slot is.** Each
    entry places a record at window slot `off`, which after BAC §0.2(1) means the
    request's KEY is `base + 2*off`.  The helper therefore installs the branch whose
    START is `key - (sz - 2)` — the fixture keeps speaking in slots (which is what
    these tests assert on) while the DUT sees the key law.  Slot 15 with a 4-byte
    branch is a start two bytes below the window edge and stays in this window; the
    reverse mistake — feeding the slot address as a START — would move every
    32-bit member up one slot and quietly leave slot 15 empty.
    """
    n = 0
    for off, kwargs in members:
        assert (
            dut.update_req.rdy()
        ), "install port not ready (<=8/cycle, §1.6.1)"
        install(dut, start_from_key(base + 2 * off, kwargs.get("inst_size", 1)), **kwargs)
        n = n + 1
        if n % 8 == 0:
            settle(dut)
    if n % 8 != 0:
        settle(dut)


def read(dut, pc, tid=0):
    """One `window_req` — the aligned window of `pc` (§1.2)."""
    return dut.window_req(BTBWindowReq(start_pc=pc, tid=tid))


def storage_read(dut, pc, tid=0):
    """The window's §3.6 STORAGE records (the slot/is_valid view),
    read through the bank's own read path — the helper chain
    `_window_req` runs before it resolves targets and converts
    to the §1.2 wire form. BT2-3 (M1): resp.records are wire
    records (8 fields); the slot assertions read the storage
    layer that owns them, carrying the same values the resp
    used to expose."""
    wbase = dut._align_down(pc)
    set_idx = dut._win_index(wbase)
    tag = dut._win_tag(wbase)
    way = dut._find_way_state(dut._state_ways, set_idx, tag)
    if way < 0:
        return []
    count = dut._read_way_count(dut._state_records, set_idx, way)
    offs = dut._read_offsets_of_num(dut._state_records, set_idx, way, count)
    recs = dut._read_slot_records(
        dut._state_records, set_idx, way, offs, count
    )
    return dut._read_trim(recs, count)


def storage_cell(dut, pc, off):
    for r in storage_read(dut, pc):
        if r.offset == off:
            return r
    raise AssertionError(f"no storage record at offset {off}")


def fill_window(dut, wbase, offsets, target0=0x9000):
    """One whole-window `fill_req` — §3.9's refill, R3's entry shape.

    `fill_req.rdy()` reserves the WHOLE window, so a caller that cannot fit it is
    a caller bug and this assert says so before the port does.
    """
    recs = [
        BTBWindowRecord(
            valid=True,
            offset=off,
            target=target0 + 0x10 * off,
            br_type=int(BranchType.DirectUncond),
        )
        for off in offsets
    ]
    assert (
        dut.fill_req.rdy()
    ), "the fill buffer holds one window (R3); it is free"
    dut.fill_req(
        BTBWindowResp(window_base=wbase, records=recs, count=len(recs))
    )


# ---------------------------------------------------------------------------
# L1.1 — window read
# ---------------------------------------------------------------------------


def test_window_read_returns_records_of_the_aligned_window():
    """§3.6: a read returns all records of align_down(pc) and the right base."""
    btb = make_btb()
    base = 0x1000
    for off in (0, 3, 7):
        install_at_slot(btb, base, off)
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
    """§3.6 record: every field survives install -> read; the SLOT is the key.

    ADR-0051 retitles this test's last clause: nothing stores or derives a `pc`,
    because `base + 2*offset` is the record's last-2-byte key and the branch's start
    is `key - (sz - 2)` — a value no BAC or BTB consumer forms.
    """
    btb = make_btb()
    base = 0x2000
    install_at_slot(
        btb,
        base,
        9,
        target=0xDEADBEEF,
        tid=0,
        br_type=int(BranchType.CallDirect),
        is_call=True,
        is_return=False,
        is_indirect=False,
        is_uncond=True,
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
    # ADR-0051 WP1b: the record stores NO instruction length, and no `pc` — the
    # slot is the key and nothing else names an address. Both absences are pinned
    # here because each was once a field, and a resurrected one would be silent.
    assert not hasattr(rec, "pc")
    assert not hasattr(rec, "inst_size")


def test_a_record_slot_names_the_branch_end_not_its_start():
    """ADR-0051 S2, both sizes, at the group boundary (plan §5 pin 1).

    BAC §0.2(1): a record's slot is its LAST-2-BYTE key's slot, so a 2-byte and a
    4-byte branch with the SAME start occupy DIFFERENT slots — the two granules of one
    4-byte group — and neither can shadow the other.  That is also the whole alias
    argument: `pc + 2` for a 32-bit branch lies *inside* that branch, so it can never
    be another instruction's start, and a scheme that keys by the end needs no
    collision handling because there is nothing to collide with.

    RED on the start-keyed code: both installs named the lower granule, the second
    overwrote the first, and the window read ONE record for two real branches.
    """
    btb = make_btb()
    base = 0x2800
    group = base + 8  # one 4-byte group: granules (base+8)>>1 = 4 and 5
    install(btb, group, target=0xAA, inst_size=0)  # 2B: key == start
    settle(btb)
    install(btb, group, target=0xBB, inst_size=1)  # 4B: key == start + 2
    settle(btb)

    resp = read(btb, group)
    assert resp.count == 2, (
        f"the two sizes at one start collapsed into {resp.count} record(s) — a slot "
        "derived from the START aliases them"
    )
    by_target = {int(r.target): int(r.offset) for r in resp.records}
    assert by_target == {0xAA: 4, 0xBB: 5}, (
        "the compressed record sits at its own granule and the 4-byte one exactly one "
        f"slot above it; got { {hex(k): v for k, v in by_target.items()} }"
    )


def test_record_key_is_the_window_base_plus_twice_the_offset():
    """§0.2(1) / §3.6: the record's KEY is `window_base + 2*offset`.

    Retitled from "...the branch pc", which is the superseded reading of the same
    arithmetic: `base + 2*offset` is the low address of the branch's last 2 bytes, and
    the branch's START is `key - (sz - 2)` — a value no BTB or BAC consumer forms.
    The numbers do not change, and that is exactly the hazard: the same expression
    meant two different addresses depending on which convention the reader held.
    """
    btb = make_btb()
    base = 0x3000
    install_at_slot(btb, base, 4, target=0x11)
    install_at_slot(btb, base, 11, target=0x22)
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
        install_at_slot(btb, base, off, target=0x1000 + 4 * off)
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
        install_at_slot(btb, base, 2 * idx, target=0xA000 + idx)
        settle(btb)

    resp = read(btb, base)
    assert resp.count == 4
    # Every record resolved to its own address out of the one pool...
    assert sorted(r.target for r in resp.records) == [
        0xA000,
        0xA001,
        0xA002,
        0xA003,
    ]
    # ...and each of them holds a distinct slot in the 16-deep pool.
    slots = sorted(r.slot for r in storage_read(btb, base))
    assert len(set(slots)) == 4
    assert all(1 <= sl <= SLOTS for sl in slots)


def test_a_later_install_overwrites_the_pool_slot_it_reuses():
    """§3.6: an overwrite that reuses a slot must make the pool read the NEW target."""
    btb = make_btb(cfg_num_sets=1)
    base = 0x6000
    install_at_slot(btb, base, 3, target=0xAAAA)
    settle(btb)
    assert read(btb, base).records[0].target == 0xAAAA

    # Same window, same slot: the record is overwritten and the pool re-written.
    install_at_slot(btb, base, 3, target=0xBBBB)
    settle(btb)
    resp = read(btb, base)
    assert resp.count == 1
    assert resp.records[0].target == 0xBBBB


# ---------------------------------------------------------------------------
# L1.6b — corrective re-install at a slot-holding cell is IN PLACE (TDD for
# plan-set 2026-09-24 GRILL CONSENSUS item 4 / P3 `rv64uziccid-p-ziccid`).
# ---------------------------------------------------------------------------


def test_same_address_slot_consuming_reinstall_reuses_its_slot():
    """ADR-0047 §6/§8: a corrective update of a slot-holding record must NOT
    claim a second per-set pool slot.

    `_group_need`/`_holds_slot` already count an already-slotted cell as
    needing nothing (§3.6 admission 4), so a full pool plus a same-address
    re-install is NOT an overrun — it is an in-place target write.  Claiming a
    fresh slot anyway is what broke the §3.6 `needed <= cfg_slots` bound and
    raised "target-slot pool exhausted" on `rv64uziccid-p-ziccid`.
    """
    btb = make_btb(cfg_num_sets=1)
    base = 0x7000
    # Exactly fill the one set's 16-deep pool: one window, 16 slot consumers.
    install_many(
        btb,
        base,
        [(off, {"target": 0x2000 + 4 * off}) for off in range(SLOTS)],
    )
    resp = read(btb, base)
    assert resp.count == SLOTS
    slot_before = {
        int(r.offset): int(r.slot) for r in storage_read(btb, base)
    }
    assert len(set(slot_before.values())) == SLOTS  # pool is exactly full
    assert btb._free_slot_count(0) == 0

    # Same-address, slot-consuming re-install at a FULL pool: must land.
    install_at_slot(btb, base, 5, target=0x9999)
    settle(btb)
    after = read(btb, base)
    assert after.count == SLOTS
    sgot = {
        int(r.offset): int(r.slot) for r in storage_read(btb, base)
    }
    got = {
        int(r.offset): (sgot[int(r.offset)], int(r.target))
        for r in after.records
    }
    # The re-installed record keeps ITS slot and carries the new target...
    assert got[5] == (slot_before[5], 0x9999), got[5]
    # ...and no sibling moved slot (nothing was stolen or double-claimed).
    for off in range(SLOTS):
        assert got[off][0] == slot_before[off], (
            off,
            got[off],
            slot_before[off],
        )
    assert btb._free_slot_count(0) == 0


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
    install_many(
        btb, a, [(off, {"target": 0xA000 + off}) for off in range(SLOTS)]
    )
    assert read(btb, a).count == SLOTS

    install(btb, b, target=0xBEEF)
    settle(btb)
    rb = read(btb, b)
    assert rb.count == 1
    assert rb.records[0].target == 0xBEEF
    assert storage_read(btb, b)[0].is_valid is True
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
    install_many(
        btb, a, [(off, {"target": 0xA000 + off}) for off in range(SLOTS)]
    )
    assert read(btb, a).count == SLOTS

    # A second whole window replaces the first: 16 slots need 16 slots.
    install_many(
        btb, c, [(off, {"target": 0xC000 + off}) for off in range(SLOTS)]
    )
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
    install_at_slot(btb, base, 1, target=0x01)
    install_at_slot(btb, base, 5, target=0x05)
    install_at_slot(btb, base, 9, target=0x09)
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
    install_at_slot(btb, base, 2, target=0x02)
    settle(btb)
    install_at_slot(btb, base, 12, target=0x12)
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
    assert (
        read(btb, a).records[0].target == 0xA000
    )  # the just-read window survives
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
    install_at_slot(btb, base, 6, target=0xABCD)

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
    install_at_slot(btb, base, 1, target=0x1234)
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
        [
            (
                off,
                {
                    "target": 0xFFFF,
                    "br_type": int(BranchType.Return),
                    "is_return": True,
                },
            )
            for off in range(SLOTS)
        ],
    )
    install_many(
        btb,
        a,
        [
            (
                off,
                {
                    "target": 0xEEEE,
                    "br_type": int(BranchType.CallIndirect),
                    "is_indirect": True,
                },
            )
            for off in range(SLOTS)
        ],
    )
    ra = read(btb, a)
    assert ra.count == SLOTS
    assert all(r.is_indirect for r in ra.records)
    assert all(r.slot == 0 for r in storage_read(btb, a))
    assert all(r.target == 0 for r in ra.records)

    install_many(
        btb, b, [(off, {"target": 0xB000 + off}) for off in range(SLOTS)]
    )
    rb = read(btb, b)
    assert rb.count == SLOTS
    assert sorted(r.target for r in rb.records) == [
        0xB000 + off for off in range(SLOTS)
    ]
    assert all(r.slot > 0 for r in storage_read(btb, b))


def test_direct_call_records_consume_a_slot_and_return_call_records_do_not():
    """§3.6: slot consumption follows the target source, not the "call" bit.

    A direct call's target is in the entry (slot consumer); an indirect call's
    target comes from iPred at predict (metadata only).
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=1)
    base = 0xC000
    install_at_slot(
        btb,
        base,
        0,
        target=0xD000,
        br_type=int(BranchType.CallDirect),
        is_call=True,
    )
    install_at_slot(
        btb,
        base,
        1,
        target=0xE000,
        br_type=int(BranchType.CallIndirect),
        is_call=True,
        is_indirect=True,
    )
    settle(btb)

    resp = read(btb, base)
    assert resp.count == 2
    by_off = {r.offset: r for r in resp.records}
    sby_off = {r.offset: r for r in storage_read(btb, base)}
    assert by_off[0].target == 0xD000
    assert sby_off[0].is_valid is True and sby_off[0].slot > 0
    assert by_off[1].target == 0
    assert sby_off[1].is_valid is False and sby_off[1].slot == 0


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

    install_many(
        btb,
        a,
        [(off, {"target": 0xA000 + off}) for off in range(MEASURED_MAX_DENSE)],
    )
    ra = read(btb, a)
    assert ra.count == MEASURED_MAX_DENSE

    # A second window at the same real density must coexist.
    install_many(
        btb,
        b,
        [(off, {"target": 0xB000 + off}) for off in range(MEASURED_MAX_DENSE)],
    )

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
    assert (
        storage_read(btb, 0x000)[0].slot >= 1
    ), "slot 0 is the null slot and is never handed out"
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
        install_many(
            btb,
            w * 0x20,
            [
                (off, {"target": 0xC000 + w * 0x100 + off})
                for off in range(SLOTS)
            ],
        )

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


# ---------------------------------------------------------------------------
# L1.13 — WAY EXCLUSIVITY (TDD for plan-set 2026-09-24 §"RESOLVED (2026-09-25
# grill) — P4 v-mode ghost record", ruling 1).
#
# A way is addressed by its TAG, but the 16 per-offset record cells live at
# `(set*ways + way)*16` and are therefore shared by EVERY window that ever
# occupies the way.  Assigning a new window tag without destroying those cells
# leaves the previous tenant's records readable under the new tag — the "ghost
# record" that produced `rv64uzba-v-sh{1,2,3}add_uw` / `rv64ui-v-and`.
# Ruling 1: re-tag ALWAYS destroys the cells and their pool-slot claims in the
# SAME cycle, whether or not admission needed an eviction for slot pressure.
# ---------------------------------------------------------------------------


def _way_of(btb, pc):
    """The committed way currently carrying `pc`'s window tag."""
    return btb._find_way(btb._index(pc), btb._tag(pc))


def test_retagging_a_way_without_slot_pressure_hides_the_previous_tenant():
    """Ruling 1: a way assigned a NEW window tag exposes ONLY the new window's
    records, even when admission needed no eviction for slot pressure.

    Construction (one set, four ways, 16-slot pool):

      * window A = 0x000 gets two slot-consuming members (2 slots used),
      * ways 1..3 are filled by 0x020/0x040/0x060 (3 more slots),
      * pool occupancy is therefore 5 of 16 — the install of window
        0x080 finds `free >= needed` and evicts NOTHING for pressure, so
        `_choose_victim_next` falls through to the LRU way, which is A's.

    Before the fix the fall-through path called `_mark_way_live` only: A's two
    record cells stayed in the way and were read back as if installed for
    0x080 (count 3, with A's targets 0xA001/0xA002).
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=4)
    a = 0x000
    install(btb, a + 2 * 1, target=0xA001)
    settle(btb)
    install(btb, a + 2 * 2, target=0xA002)
    settle(btb)
    for i, w in enumerate([0x020, 0x040, 0x060]):
        install(btb, w, target=0xB000 + i)
        settle(btb)

    # No slot pressure at all: 11 of 16 slots are still free.
    assert btb._free_slot_count(0) == 11, btb._free_slot_count(0)

    b = 0x080
    way_a = _way_of(btb, a)
    install_at_slot(btb, b, 0, target=0xC000)
    settle(btb)
    assert (
        _way_of(btb, b) == way_a
    ), "the test must actually land window B on the way window A occupied"

    resp = read(btb, b)
    assert resp.count == 1, (
        f"way re-tag leaked the previous tenant's records: read "
        f"{[(int(r.offset), int(r.target)) for r in resp.records[: resp.count]]}"
    )
    assert resp.records[0].offset == 0
    assert resp.records[0].target == 0xC000
    # Window A is gone (it lost the way), so it must read empty rather than
    # resolve to B's tag.
    assert read(btb, a).count == 0
    # ...and B owns the way's records: every other window still reads itself.
    for i, w in enumerate([0x020, 0x040, 0x060]):
        assert read(btb, w).records[0].target == 0xB000 + i


def test_retag_without_pressure_releases_the_destroyed_tenants_slots():
    """Ruling 1 corollary: destroying the cells IS the slot release (§3.6 —
    occupancy is recomputed from live records, so there is no second
    accounting structure to update).

    One set, two ways, a 16-deep pool:

      * window A = 0x000 takes 12 slot consumers  -> 4 slots free,
      * window B = 0x020 takes 1                  -> 3 slots free, both ways live,
      * window C = 0x040 needs 3 and 3 are free, so admission evicts NOTHING
        for pressure and `_choose_victim_next` falls through to the LRU way —
        A's.

    A's way is therefore re-tagged with zero pressure.  Its 12 cells must be
    destroyed, returning 12 slots: `free` goes 3 -> 12.  Before the fix C's
    three members merely overwrote three of A's cells (reusing A's slots via
    the in-place path) and the other nine stayed readable as C's window.
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=2)
    a, b, c = 0x000, 0x020, 0x040  # tags 0, 1, 2 — all in set 0
    install_many(
        btb, a, [(off, {"target": 0xA000 + off}) for off in range(12)]
    )
    install_many(btb, b, [(0, {"target": 0xB000})])
    assert btb._free_slot_count(0) == 3, btb._free_slot_count(0)
    assert read(btb, a).count == 12
    way_a = _way_of(btb, a)
    assert _way_of(btb, b) != way_a

    install_many(btb, c, [(off, {"target": 0xC000 + off}) for off in range(3)])
    assert (
        _way_of(btb, c) == way_a
    ), "C must land on the LRU (A) way with no pressure"

    # Only C's own three members are visible through C's tag...
    resp = read(btb, c)
    assert resp.count == 3, (
        f"the re-tag exposed A's cells as C's window: "
        f"{[(int(r.offset), int(r.target)) for r in resp.records[: resp.count]]}"
    )
    assert sorted(r.target for r in resp.records) == [0xC000, 0xC001, 0xC002]
    # ...and A's destroyed cells returned their 12 slots: 16 - 1 (B) - 3 (C).
    assert btb._free_slot_count(0) == 12, btb._free_slot_count(0)
    # B is untouched by the rebuild of its sibling way.
    assert read(btb, b).count == 1
    assert read(btb, b).records[0].target == 0xB000


def test_slot_consuming_record_without_a_slot_claim_fails_the_run():
    """Ruling 2 (should-never-fire assertion): a record whose class consumes a
    target slot but which holds NO slot claim must abort the run instead of
    being read as a taken terminal with no target.

    The exact shape is the ghost that drove the four `-v-` failures:
    `valid=1 br_type=IndirectUncond is_valid=0 slot=0 target=0`.  It is
    fabricated here by rewriting a committed record in place, because with
    ruling 1 in force no legal interface sequence can produce it — which is
    precisely what makes this a should-never-fire check.

    The gate is on the CLASS consuming a slot, so the metadata-only records of
    test_return_and_indirect_records_consume_no_target_slot (slot 0 by design)
    must NOT trip it; that test is the negative control.
    """
    import pytest

    btb = make_btb(cfg_num_sets=1, cfg_ways=2)
    a = 0x000
    install(btb, a + 2 * 3, target=0xA000)
    settle(btb)
    assert storage_read(btb, a)[0].slot >= 1

    # Fabricate the ghost: a slot-consuming class holding no slot claim.
    way = _way_of(btb, a)
    idx = (0 * btb._cfg_ways + way) * SLOTS + 3
    rec = btb._state_records[idx]
    rec.valid = True
    rec.is_valid = False
    rec.slot = 0
    rec.target = 0
    rec.br_type = int(BranchType.IndirectUncond)

    with pytest.raises(AssertionError):
        read(btb, a)


def test_metadata_only_records_do_not_trip_the_slot_claim_assertion():
    """Ruling 2 negative control at the SAME call site: a Return / indirect
    record legitimately holds no slot claim and must read back cleanly.
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=2)
    a = 0x000
    install_many(
        btb,
        a,
        [
            (
                0,
                {
                    "target": 0,
                    "br_type": int(BranchType.Return),
                    "is_return": True,
                },
            ),
            (
                1,
                {
                    "target": 0,
                    "br_type": int(BranchType.CallIndirect),
                    "is_indirect": True,
                },
            ),
            (
                2,
                {
                    "target": 0,
                    "br_type": int(BranchType.IndirectUncond),
                    "is_indirect": True,
                    "is_uncond": True,
                },
            ),
        ],
    )
    resp = read(btb, a)
    assert resp.count == 3
    assert all(
        r.slot == 0 and r.is_valid is False
        for r in storage_read(btb, a)
    )


# ---------------------------------------------------------------------------
# L1.6c — §3.5 condition 5b as IMPLEMENTED under ruling S6 (ADR-0049 §9): the
# agreement test lives in the WRITE path, because `_write_cell` is the only site
# that holds the record.  The BB row is pointer-only (BPU v2 §2.1) and carries no
# target or class, so a resolve could not compare without a second read of an
# array the design declares 1R1W.
# ---------------------------------------------------------------------------


def _cell_of(resp, off):
    for r in resp.records:
        if r.offset == off:
            return r
    raise AssertionError(f"no record at offset {off}: {resp.records}")


def test_an_identical_reinstall_leaves_the_record_undisturbed():
    """Agreement -> the record still says exactly what it said.

    Pinned as an EFFECT, not as a mechanism: a suppressed write and a redundant
    write of identical values are indistinguishable from outside the array, so
    what this guarantees is the requirement itself.  The direction where a real
    bug would live -- a FALSE agreement swallowing a repair -- is pinned by the
    parametrized test below, which is the non-vacuity half.
    """
    btb = make_btb(cfg_num_sets=1)
    base = 0x6200
    install_at_slot(
        btb, base, 5, target=0xCCCC, br_type=int(BranchType.DirectCond)
    )
    settle(btb)
    before = _cell_of(read(btb, base), 5)
    sbefore = storage_cell(btb, base, 5)
    snapshot = (
        before.offset,
        before.target,
        before.br_type,
        sbefore.slot,
        sbefore.is_valid,
    )

    install_at_slot(
        btb, base, 5, target=0xCCCC, br_type=int(BranchType.DirectCond)
    )
    settle(btb)
    after = _cell_of(read(btb, base), 5)
    safter = storage_cell(btb, base, 5)
    assert (
        after.offset,
        after.target,
        after.br_type,
        safter.slot,
        safter.is_valid,
    ) == snapshot, "an agreeing re-install must not disturb the record"


@pytest.mark.parametrize(
    "field,value",
    [
        ("target", 0xDDDD),
        ("br_type", int(BranchType.DirectUncond)),
        ("is_call", True),
        ("is_return", True),
        ("is_indirect", True),
        ("is_uncond", True),
    ],
    ids=[
        "target",
        "br_type",
        "is_call",
        "is_return",
        "is_indirect",
        "is_uncond",
    ],
)
def test_a_difference_in_any_compared_field_always_writes(field, value):
    """Every field `_record_agrees` reads must be able to force a write ALONE.

    Ruling S6 exists to let a stale record be repaired, so the comparison may
    only ever suppress the case that genuinely agrees: a branch whose target
    moved, whose class changed, or whose size (and therefore slot alignment)
    changed must all reach the cell.  A false agreement is silent -- the record
    keeps mispredicting and no correctness suite sees it -- which is why this is
    six pins rather than one (the seventh, `inst_size`, was dropped by ADR-0051's 2026-10-09 ruling: size no longer takes part in the comparison, because both the FT end and the return address are `key + 2` for either size).
    """
    btb = make_btb(cfg_num_sets=1)
    base = 0x6400
    off = 3
    install_at_slot(
        btb,
        base,
        off,
        target=0x1111,
        br_type=int(BranchType.DirectCond),
    )
    settle(btb)
    kwargs = {
        "target": 0x1111,
        "br_type": int(BranchType.DirectCond),
        "is_call": False,
        "is_return": False,
        "is_indirect": False,
        "is_uncond": False,
        "inst_size": 1,
    }
    kwargs[field] = value
    install_at_slot(btb, base, off, **kwargs)
    settle(btb)
    rec = _cell_of(read(btb, base), off)
    assert getattr(rec, field) == value, (
        f"a {field} change was agreed with: the repair never reached the cell "
        f"(read back {getattr(rec, field)!r})"
    )


def test_a_target_repair_keeps_the_slot_it_already_held():
    """S6's repair is an IN-PLACE write: the pool slot is not re-claimed.

    P3's slot-reuse rule (`_write_cell` reuses `old.slot` for a slot consumer)
    and the agreement test must not fight: disagreeing content takes the same
    slot, so a repair can never exhaust the per-set pool.
    """
    btb = make_btb(cfg_num_sets=1)
    base = 0x6600
    install_at_slot(
        btb, base, 7, target=0x1111, br_type=int(BranchType.DirectCond)
    )
    settle(btb)
    old_slot = storage_cell(btb, base, 7).slot
    assert old_slot > 0, "precondition: the record holds a pool slot"

    # The repair addresses the SAME record, which after ADR-0051 means the same
    # KEY: an install written as a start pc would land one slot later and repair a
    # cell that was never stale.
    install_at_slot(
        btb, base, 7, target=0x2222, br_type=int(BranchType.DirectCond)
    )
    settle(btb)
    rec = _cell_of(read(btb, base), 7)
    assert (
        storage_cell(btb, base, 7).slot == old_slot
    ), "the repair must reuse the slot, not claim one"
    assert rec.target == 0x2222


def test_an_agreeing_reinstall_leaves_replacement_state_untouched():
    """S6's no-op must be a no-op AT THE ARRAY, not merely a skipped cell write.

    This is the mechanism behind a +1874-cycle `rv64ua-p-lrsc` regression found
    while implementing 2A.0: an install request re-marks its way live and
    promotes it in the LRU even when the payload is identical, so a hot loop
    branch re-installing its own record every iteration perturbed replacement
    state for the whole set.  An agreeing group is therefore dropped BEFORE
    admission.  Pinned through the victim choice that preserving LRU implies.
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=2)
    a, b, c = 0x000, 0x020, 0x040  # tags 0, 1, 2 into a 2-way set
    install(btb, a, target=0xA000)
    settle(btb)
    install(btb, b, target=0xB000)
    settle(btb)

    # `a` is LRU.  Re-installing it with IDENTICAL content must not promote it.
    install(btb, a, target=0xA000)
    settle(btb)
    install(btb, c, target=0xC000)
    settle(btb)

    assert read(btb, a).records == [], (
        "an agreeing re-install promoted its way and changed the victim: the "
        "no-op reached the cell but not the admission path"
    )
    assert read(btb, b).records[0].target == 0xB000


def test_a_disagreeing_reinstall_still_promotes_its_way():
    """Non-vacuity for the pin above: a REAL write keeps the old behavior.

    Same three windows; now `a` is re-installed with a different target, which
    is a repair, and a repair is an ordinary install — its way is promoted, so
    the next admission evicts `b` instead.
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=2)
    a, b, c = 0x000, 0x020, 0x040
    install(btb, a, target=0xA000)
    settle(btb)
    install(btb, b, target=0xB000)
    settle(btb)

    install(btb, a, target=0xA111)  # repair: same cell, new target
    settle(btb)
    install(btb, c, target=0xC000)
    settle(btb)

    assert (
        read(btb, a).records[0].target == 0xA111
    ), "the repair itself must land"
    assert (
        read(btb, b).records == []
    ), "a repairing install must promote its way exactly as any install does"


# ---------------------------------------------------------------------------
# L1.14 — THE WRITTEN WINDOW IS NEVER ITS OWN VICTIM (ADR-0050 R11, #76/#75,
# ruled 2026-10-08).
#
# §3.6 sizes the target pool per SET at one window's worth while a set hosts
# `ways` windows, so ways compete for one window's slots.  Admission used to
# resolve that competition on a WAY HIT by destroying the very way it was
# writing, re-deriving `needed` against the empty way and rebuilding it from the
# pending group alone: installing one branch deleted that window's other
# branches.  Rule 2's "siblings untouched" had an exception in the code that the
# spec never granted it.
#
# The reason this is a law and not a tidiness fix: L1 and L2 are fed by ONE
# atomic install precisely so they cannot diverge, but admission runs inside each
# array.  L2 (8 ways per set on the same 16-slot pool) reached free == 0 and lost
# records while L1 (4 ways) kept them, so the arrays disagreed about a live
# window's shape (#76: 13,508 samples on `rv64uziccid-p-ziccid --l2 2`, every
# violated window preceded by a destroy of that same window, 59 destroys and all
# of them in L2).  §3.9's refill MERGES L2's records into L1's way and cannot
# remove what L1 kept, so the veto re-formed forever (#75: retry_total 16729,
# every one retry_shape).
# ---------------------------------------------------------------------------


def test_a_way_hit_under_pool_pressure_keeps_its_windows_other_records():
    """§3.6 rule 2, absolutely: the window being written never pays for its slot.

    Fixture: a 2-way set, pool 16 slots.  Windows A and B each hold 8
    slot-consuming records, so the pool is exactly full and both windows are
    live.  Installing a NINTH record into B is a way hit with `free == 0`.
    Before R11, B's way was destroyed and rebuilt from that one record — B came
    back with a count of 1 and A was untouched.  Under R11 the slots come from
    A, which is the LRU way, and B grows to nine.

    The first assert is the law; the second says the survivors kept their
    targets, not just their count; the third is non-vacuity — if nobody was
    evicted, the fixture never applied pressure and this test proves nothing.
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=2)
    a, b = 0x000, 0x020
    install_many(btb, a, [(off, {"target": 0xA000 + off}) for off in range(8)])
    install_many(btb, b, [(off, {"target": 0xB000 + off}) for off in range(8)])

    assert read(btb, a).count == 8
    assert read(btb, b).count == 8
    assert btb._free_slot_count(0) == 0, (
        "the fixture must really exhaust the pool, or the branch under test "
        "never runs"
    )

    install(btb, b + 2 * 8, target=0xBEEF)
    settle(btb)

    rb = read(btb, b)
    assert rb.count == 9, (
        "a way hit destroyed the window it was writing: the pre-R11 branch is "
        f"back — B has {rb.count} records, expected 8 siblings + 1 new"
    )
    assert sorted(r.target for r in rb.records) == sorted(
        [0xB000 + off for off in range(8)] + [0xBEEF]
    ), "B's records survived but their pooled targets did not"
    assert read(btb, a).count == 0, (
        "nothing paid for B's ninth record — 17 slot consumers cannot live in a "
        "16-slot pool, so an intact B requires a destroyed A"
    )


def test_a_fill_into_a_live_way_follows_the_same_way_hit_law():
    """R11 is a law about WAY HITS, not about installs — §3.9's refill obeys it.

    `_apply_fills` carried its own copy of the pre-R11 branch (destroy the way,
    re-derive `needed` against the now-empty way, then write the whole window
    anyway), and the re-derivation made the destroy pointless: the only
    observable effect was the loss of the records this fill does not carry.  A
    window-wide write must not lose what it does not write.
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=2)
    a, b = 0x000, 0x020
    install_many(btb, a, [(off, {"target": 0xA000 + off}) for off in range(8)])
    install_many(btb, b, [(off, {"target": 0xB000 + off}) for off in range(8)])
    assert btb._free_slot_count(0) == 0

    fill_window(btb, b, [8])
    settle(btb)

    rb = read(btb, b)
    assert rb.count == 9, (
        "the fill destroyed the window it was refilling: a refill may add what "
        f"L2 carries, it may not subtract what the way already had (count "
        f"{rb.count})"
    )
    assert read(btb, a).count == 0, (
        "the fill's slots came from nowhere — the pool was full, so some other "
        "window died for it"
    )


def test_the_way_hit_eviction_counter_counts_events_and_clears_on_reset():
    """The new census name: one way-hit write that had to take slots = 1 event.

    Per ADR-0050 D5 the number is named for the resource that moved (the pool),
    and it is the COST side of R11 — every event says a window died so that a
    different window could keep its records.  A zero is therefore not evidence
    the branch is unreachable, which is why the bank asserts instead of dropping;
    this pin is what makes the non-zero case visible.
    """
    btb = make_btb(cfg_num_sets=1, cfg_ways=2)
    a, b = 0x000, 0x020
    install_many(btb, a, [(off, {"target": 0xA000 + off}) for off in range(8)])
    install_many(btb, b, [(off, {"target": 0xB000 + off}) for off in range(8)])
    assert btb._state_way_hit_evictions == 0, (
        "no pressure has been applied yet — a non-zero start means the counter "
        "is accumulating something other than way-hit evictions"
    )

    install(btb, b + 2 * 8, target=0xBEEF)
    settle(btb)
    assert (
        btb._state_way_hit_evictions == 1
    ), "the way hit that took slots from another window did not report itself"

    # R17: reset clears BOTH copies, or the counter survives a reset as a lie
    # about the run that follows it.
    btb.sim_reset()
    assert (
        btb._state_way_hit_evictions == 0 and btb._next_way_hit_evictions == 0
    ), "the new census name is missing from the reset arm"
