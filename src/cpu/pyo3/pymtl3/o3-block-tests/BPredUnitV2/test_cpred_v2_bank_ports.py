"""ADR-0050 D2 — the counter table's ports are per BANK, so the census is too.

Spec: `docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md` §1.6.2 (the frozen cPred
port surface, `batch_lookup_req` / `counter_at` / `train_req`), §7.1
(`cpred_table_ports`: "1R1W **per bank** … a batch read of k members is served as
one counter per bank in the same cycle … collisions counted not asserted"),
§3.8's Ports note (`IssueWidth_Branch = 1` bounds the write side at one per cycle).
ADR: 0050 D2 (cPred banked at both levels, bank = the PC's 2-byte slot field) and
§10/S21b of ADR-0049 (conflict-freeness engineered away, not arbitrated).
Plan: `docs/superpowers/plans/2026-09-28-plan-2a-l1-l2-transport.md` §2A.8, task #45.

WHY THIS FILE EXISTS RATHER THAN A PIN IN THE BPU SUITE. "1R1W per bank" is a law
ABOUT THE ARRAY, so the number that checks it lives on the array (#52's lesson: a
bound mirrored on the requester is a second place for it to be wrong, and only the
mirror gets read). `cpred_l2_reads` on the BPU counts the requests the vetting stage
ISSUES; that is a fact about a caller and stays where it is. This file counts what
the table was ASKED for, per bank, per cycle.

WHAT THE CENSUS DOES NOT DO. It changes no answer. The model still returns the whole
batch in the cycle it is asked, exactly as §7.1's "counted not asserted" says, so
every number here is a measurement of a demand the design has not yet decided to
serve or stall on — that decision is D3 (bypass buffers) and the sweep is #49. A
census that could change behavior could not be landed before the sweep it exists to
inform.

THE ARITHMETIC EVERY PIN RETURNS TO. For one cycle and one bank: `rd` cells were
asked for, which is ONE bank-read of service (`accesses`) and `rd - 1` cells the port
cannot take (`collisions`). Summed, that is the identity
`port_reads == port_read_accesses + port_read_collisions`, pinned directly because a
census that cannot be reconciled against its own inputs is a number, not a
measurement.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from o3.interfaces.bpu_cpred_ifc_v2 import (  # noqa: E402
    SLOT_FOLD_MASK,
    CPredBatchLookupReq,
    CPredTrainReqV2,
)
from pymtl3 import DefaultPassGroup  # noqa: E402

WBASE = 0x1000


def make_gshare(num_counters=64, num_banks=1, ghr_width=8, hist_depth=16):
    from o3.gshare_v2_cl import GshareV2CL

    dut = GshareV2CL(
        cfg_ghr_width=ghr_width,
        cfg_num_counters=num_counters,
        cfg_inst_shift=2,
        cfg_num_threads=1,
        cfg_hist_depth=hist_depth,
        cfg_num_banks=num_banks,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def make_bimodal(num_entries=64, hist_depth=16):
    from o3.bimodal_v2_cl import BimodalV2CL

    dut = BimodalV2CL(
        cfg_num_entries=num_entries,
        cfg_inst_shift=2,
        cfg_num_threads=1,
        cfg_hist_depth=hist_depth,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def window_keys(n, wbase=WBASE):
    """The last-2-byte keys of `n` CONSECUTIVE 2-byte slots of one window.

    Consecutive on purpose: §1.6.2/S21b's bank field is `(key >> 1) & mask`, so
    consecutive slots are consecutive bank numbers, which is the only stimulus that
    exercises "at which bank count does this window stop colliding" — the question
    the whole D2 decision turns on.
    """
    return [wbase + 2 * i for i in range(n)]


def group_keys(n, wbase=WBASE):
    """The keys of `n` FOUR-BYTE branches at consecutive 4-byte positions.

    A four-byte member is one GROUP further along than the previous one, which is
    the stimulus that the pre-2026-10-03 slot field could not spread at all (its
    bit 0 is fixed by instruction size, so every 4B member landed in the same bank
    of two). With the ruled `slot ^ group` field this family reaches every bank.
    `window_keys` is the other family — consecutive 2-byte slots, two of which sit
    in one group — and the two together are the whole trade the earlier candidate
    fields made between.
    """
    return [(wbase + 4 * i + 2) & ~1 for i in range(n)]


def batch(dut, keys):
    dut.batch_lookup_req(CPredBatchLookupReq(keys=keys, count=len(keys)))


def settle(dut, ticks=2):
    for _ in range(ticks):
        dut.sim_tick()


# ---------------------------------------------------------------------------
# One read per member, not two — and the census is what made it visible.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("maker", [make_gshare, make_bimodal])
def test_a_k_member_batch_asks_for_k_cells_not_two_k(maker):
    """The batch is `k` cells. Not `2k`, which is what bimodal used to report.

    `BimodalV2CL._batch_lookup` answered `taken_mask` and `sat_mask` by calling
    `_compute_batch_mask` and then `_compute_sat_mask` — two loops over the same
    keys reading the same cells — under a comment saying the second question costs
    "a wider decode and no second access". The claim was D4's and the code
    contradicted it; gshare's single loop never did. Collapsing the loops is
    behavior-identical (both masks derive from values already in hand in the same
    cycle, and nothing writes between them) and it is what makes the two engines
    report the same traffic for the same window.
    """
    dut = maker()
    keys = window_keys(4)
    batch(dut, keys)
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_reads"] == 4, (
        f"a 4-member batch cost {perf['port_reads']} cell reads: the saturation "
        "answer is being bought with a second access, which is the one thing D4's "
        "filter cannot afford (the read is the access D6 saves)"
    )


@pytest.mark.parametrize("maker", [make_gshare, make_bimodal])
def test_both_engines_report_identical_traffic_for_identical_access(maker):
    """A port number that differs by ENGINE is two laws wearing one name.

    §1.6.2 lets cPred-L1 be either engine, so §7.1's port budget has to mean the
    same thing in both — the same reason `sat_in_dir` lives in the contract module.
    """
    dut = maker()
    batch(dut, window_keys(4))
    settle(dut)
    dut.train_req(CPredTrainReqV2(key=window_keys(1)[0], taken=True, ckpt_idx=0))
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_reads"] == 4, perf
    assert perf["port_writes"] == 1, perf


# ---------------------------------------------------------------------------
# The bank count IS the collision count.
# ---------------------------------------------------------------------------


def test_one_bank_turns_every_multi_member_batch_into_collisions():
    """Unbanked: the window is served by ONE port, so k−1 members wait.

    This is the number §7.1's "one batch read per cycle" has always been papering
    over, and it is the reason D2 exists: at the default geometry the demand is not
    the write (one per resolve, `IssueWidth_Branch = 1`), it is the read.
    """
    dut = make_gshare(num_counters=64, num_banks=1)
    batch(dut, window_keys(4))
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_read_accesses"] == 1, perf
    assert perf["port_read_collisions"] == 3, (
        "a single bank served 4 cells in one cycle without saying so — the census "
        "is not per port after all"
    )


def grey_banks(keys, num_banks):
    """The ruled field, restated HERE: `((key >> 1) ^ (key >> 2)) & mask`.

    Not `bank_field()` — a pin that calls the contract's helper proves the model
    agrees with itself, which is a tautology. The rule is re-derived from the same
    constants on purpose, so a drift in the model's field fails here.
    """
    m = num_banks - 1
    return [((k >> 1) ^ (k >> 2)) & m for k in keys]


def test_four_byte_members_reach_every_bank():
    """The dead-port case the slot field could not serve, and the group field could.

    A four-byte branch's last-2-byte key is `(pc+3)&~1 ≡ 2 (mod 4)`, so under
    `(key >> 1) & mask` its slot bit 0 was fixed by instruction SIZE and half the
    banks were unreachable — `rv64ui-p-add` measured `bank_reads = [0, 25]` at 2
    banks and `[0, 2, 0, 13, 0, 9, 0, 1]` at 8, i.e. `b` nominal banks were `b/2`
    effective. XORing the group bit in restores them: 8 four-byte members over 8
    banks, one read each, nothing idle, no collision.
    """
    dut = make_gshare(num_counters=64, num_banks=8)
    keys = group_keys(8)
    assert sorted(grey_banks(keys, 8)) == list(range(8)), grey_banks(keys, 8)
    batch(dut, keys)
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_reads"] == 8, perf
    assert perf["port_read_collisions"] == 0, perf["bank_reads"]
    assert set(perf["bank_reads"]) == {1}, (
        "a bank was reached twice while another sat idle: " + str(perf["bank_reads"])
    )


def test_the_two_slots_of_one_group_reach_different_banks():
    """THE reason the ruled field is an XOR and not the group index alone.

    Ruling the group field in (2026-10-03, reversed the same day) put the two
    2-byte branches of one 4-byte group in the SAME bank, because their group index
    is identical — `median`'s vetting collisions went 8937 -> 12977 at the shipped
    2-bank default, which is what falsified it on real compressed code. The slot
    bit separates that pair, and XORing it with the group bit keeps the four-byte
    spread too: one bit, both distinctions.

    Their COUNTERS are distinct by S21's fold and are asserted here as well —
    without that, a same-bank pair would be an alias rather than a serialization.
    """
    dut = make_gshare(num_counters=64, num_banks=8)
    for i in range(4):
        pair = window_keys(2 * i + 2)[2 * i : 2 * i + 2]
        assert (pair[0] >> 2) == (pair[1] >> 2), "precondition: one group"
        assert dut._counter_index(pair[0], 0) != dut._counter_index(pair[1], 0), (
            "the fold is not separating the pair, so this would be the S21 alias"
        )
        b0, b1 = grey_banks(pair, 8)
        assert b0 != b1, f"co-located pair {pair[0]:#x}/{pair[1]:#x} in bank {b0}"
    batch(dut, window_keys(2))
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_reads"] == 2, perf
    assert perf["port_read_accesses"] == 2, perf["bank_reads"]
    assert perf["port_read_collisions"] == 0, perf["bank_reads"]


def test_the_bank_field_wraps_without_idling_a_bank():
    """The residual the XOR does not remove, pinned so it cannot be called perfect.

    8 four-byte members over 4 banks: `slot ^ group` is a bijection over 2^b
    CONSECUTIVE SLOT indices, not over arbitrary member sets, so the second lap
    re-uses all four banks — 8 reads, 4 accesses, 4 collisions. The middle ground
    is still not conflict-free; what changed is that the wrap no longer strands a
    port idle.
    """
    dut = make_gshare(num_counters=64, num_banks=4)
    keys = group_keys(8)
    assert grey_banks(keys, 4) == [1, 2, 3, 0, 1, 2, 3, 0], grey_banks(keys, 4)
    batch(dut, keys)
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_read_accesses"] == 4, perf
    assert perf["port_read_collisions"] == 4, (
        "the wrap is not where the field wraps: " + str(perf["bank_reads"])
    )


def test_the_history_never_moves_a_member_off_its_bank():
    """§10's conflict-freeness in its PORT form: no `ghr` value changes a bank.

    The hash is applied strictly ABOVE the bank bits, so the bank a cell lands in is
    a property of the PC and nothing else. That is what lets a sweep vary the bank
    count and attribute a cycle change to port pressure rather than to a different
    member set — and it is the property the reduce-then-shift ordering was measured
    to preserve (shift-then-reduce aliased adjacent 4-byte groups).
    """
    dut = make_gshare(num_counters=64, num_banks=8)
    for ghr in (0, 1, 7, 255, 170):
        for i, key in enumerate(window_keys(6)):
            idx = dut._counter_index(key, ghr)
            assert dut._bank_of_index(idx) == ((key >> 1) ^ (key >> 2)) & 7, (
                f"key {key:#x} at ghr {ghr} landed in bank "
                f"{dut._bank_of_index(idx)}, not the ruled slot^group bank "
                f"{((key >> 1) ^ (key >> 2)) & 7}"
            )


# ---------------------------------------------------------------------------
# The conservation law, the write side, and reset.
# ---------------------------------------------------------------------------


def test_reads_equal_accesses_plus_collisions_over_a_mixed_run():
    """The census reconciles against its own inputs, or it is not a measurement.

    Mixed stimulus on purpose: batch reads (the predict path), single-cell reads
    (the L2 vetting path) and trains (the resolve), because the two read vectors are
    separate by design (R14a, and R3's per-port-class taxonomy) and the identity has
    to survive their sum.
    """
    dut = make_gshare(num_counters=64, num_banks=4)
    for _ in range(3):
        batch(dut, window_keys(5))
        dut.counter_at(window_keys(1)[0], 0)
        dut.train_req(CPredTrainReqV2(key=window_keys(2)[1], taken=True, ckpt_idx=0))
        settle(dut)
    perf = dut.get_perf()
    assert perf["port_reads"] == (
        perf["port_read_accesses"] + perf["port_read_collisions"]
    ), perf
    assert perf["port_reads"] == 18, perf  # (5 + 1) x 3
    assert perf["port_writes"] == 3, perf
    assert sum(perf["bank_reads"]) == perf["port_reads"]
    assert sum(perf["bank_writes"]) == perf["port_writes"]


def test_two_trains_on_one_bank_in_one_cycle_are_counted_not_hidden():
    """Forced non-vacuity for the write arm.

    `IssueWidth_Branch = 1` means the model never generates this, which is exactly
    why it is counted at the array: the bound is a property of the CALLER, and a
    table that cannot see a violation cannot report one. Constructed by calling the
    port twice in a cycle, which the engine's pending buffer accepts.

    The pair here is slots 3 and 4 of one window at 4 banks: `slot ^ group` gives
    both of them bank 2, so they are a genuine same-bank pair. Reaching for two
    CONSECUTIVE slots would pin an impossibility and pass on an empty census, since
    the ruled field separates those by construction.
    """
    dut = make_gshare(num_counters=64, num_banks=4)
    keys = window_keys(6)[3:5]
    assert grey_banks(keys, 4)[0] == grey_banks(keys, 4)[1], (
        "precondition: these two members must share a bank: "
        + str(grey_banks(keys, 4))
    )
    dut.train_req(CPredTrainReqV2(key=keys[0], taken=True, ckpt_idx=0))
    dut.train_req(CPredTrainReqV2(key=keys[1], taken=True, ckpt_idx=0))
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_writes"] == 2, perf
    assert perf["port_write_collisions"] == 1, (
        "two writes landed on one bank in one cycle and nothing recorded it: the "
        "one-write-per-cycle bound is being assumed rather than observed"
    )


def test_a_read_and_a_write_on_the_same_bank_in_one_cycle_is_the_read_first_case():
    """§7.1's read-first law names an interaction, so it needs a witness.

    "A same-cycle read+write to the same counter index gives the predict the OLD
    value and the write lands next cycle" — the model implements that by reading
    `_state_*` and writing `_next_*`, and this counts the cycles where the law is
    actually load-bearing rather than vacuous.
    """
    dut = make_gshare(num_counters=64, num_banks=4)
    key = window_keys(1)[0]
    batch(dut, [key])
    dut.train_req(CPredTrainReqV2(key=key, taken=True, ckpt_idx=0))
    settle(dut)
    assert dut.get_perf()["port_rw_conflicts"] == 1, dut.get_perf()


# ---------------------------------------------------------------------------
# The L1 knob: it exists, it is 1 by default, and an engine that cannot honor it
# says so at construction.
# ---------------------------------------------------------------------------


def test_l1_default_of_one_bank_leaves_the_index_at_sixteen_point_two():
    """§1.6.2's rule verbatim when `bank_bits == 0`.

    D2 adds a bank field to the index; at the default it must not appear. This is
    the pin that lets the rest of the package be called instrumentation: an
    ungated change here would move every counter in the model and the ELF gate
    would show it as a cycle change.
    """
    dut = make_gshare(num_counters=64, num_banks=1)
    for i, key in enumerate(window_keys(8)):
        for ghr in (0, 5, 200):
            group = (key >> 2) ^ (SLOT_FOLD_MASK % 64 if (key >> 1) & 1 else 0)
            assert dut._counter_index(key, ghr) == (
                (group ^ ghr) % 64
            ), f"key {key:#x} ghr {ghr}"


def test_raising_the_l1_count_moves_cells_within_banks_not_between_them():
    """The knob is real: bank 0 of a 4-bank table holds only indexes ≡ 0 (mod 4).

    And the bank field stays the slot field, which is what makes the sweep's
    attribution honest — a cycle change comes from port pressure or from index
    entropy, never from a member set that moved banks.
    """
    dut = make_gshare(num_counters=64, num_banks=4)
    keys = window_keys(8)
    banks = [dut._bank_of_index(dut._counter_index(k, 0)) for k in keys]
    assert banks == grey_banks(keys, 4), banks
    assert sorted(set(banks)) == [0, 1, 2, 3], banks
    for key in keys:
        idx = dut._counter_index(key, 0)
        assert idx % 4 == dut._bank_of_index(idx)


def test_bimodal_refuses_a_bank_count_it_cannot_perform():
    """A knob that is silently ignored is worse than no knob.

    Bimodal's index has no bank field (§1.6.2's rule for that engine is PC-only),
    so `cfg_cpred_num_banks=4` on a bimodal L1 would report four banks to the sweep
    while the array remained one. The composition raises at construction — before
    `apply()` has run a cycle — rather than defaulting.
    """
    from o3.bpred_unit_v2_cl import BPredUnitV2CL

    with pytest.raises(ValueError, match="cfg_cpred_num_banks"):
        BPredUnitV2CL(
            cfg_cpred_type="bimodal",
            cfg_num_counters=256,
            cfg_cpred_num_banks=2,
        ).apply(DefaultPassGroup())


def test_the_bpu_reports_both_levels_bank_counts_separately():
    """R2's independence, in its counter form: L1's count is not L2's.

    Two knobs the sweep can move independently is the whole content of the ruling;
    a derived default would make one axis invisible.
    """
    from o3.bpred_unit_v2_cl import BPredUnitV2CL

    b = BPredUnitV2CL(
        cfg_cpred_type="gshare",
        cfg_num_counters=256,
        cfg_cpred_num_banks=4,
        cfg_l2_enable=True,
        cfg_cpred_l2_num_counters=512,
        cfg_cpred_l2_num_banks=2,
    )
    b.apply(DefaultPassGroup())
    b.sim_reset()
    assert b.cpred._cfg_num_banks == 4
    assert b.cpred_l2._cfg_num_banks == 2


def test_reset_clears_the_port_census():
    """R17's behavioral twin: a census that survives a reset reports a run that
    never happened, and the sweep would read it as traffic."""
    dut = make_gshare(num_counters=64, num_banks=4)
    batch(dut, window_keys(4))
    settle(dut)
    assert dut.get_perf()["port_reads"] == 4
    dut.sim_reset()
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_reads"] == 0, perf
    assert perf["port_writes"] == 0, perf
    assert perf["bank_reads"] == [0] * 4, perf
