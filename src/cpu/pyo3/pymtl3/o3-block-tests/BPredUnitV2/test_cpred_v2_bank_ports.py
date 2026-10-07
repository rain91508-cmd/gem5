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

WHAT THE CENSUS USED TO DO, AND WHAT IT DOES NOW. Until ADR-0050 D3 this file counted a
demand the design had not decided to serve or stall on: the model returned the whole
batch in the cycle it was asked and wrote the train anyway, so every number here was a
measurement of contention with no consequence. D3 gave the shared-port (`1RW`) class a
per-bank train buffer and made read-first a REFUSAL, so a deferred train does not touch
its cell, and R1 made a read answer from the buffered value while it waits. The identity
below still holds because `port_writes` stayed DEMAND and landing became its own column
(`port_writes_landed`) — collapsing the two would have zeroed `port_train_defers`, the
R10 column this package exists to explain, and three pins caught that before review did.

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
    bank_field,
    slot_fold_for,
)
from pymtl3 import DefaultPassGroup  # noqa: E402

WBASE = 0x1000


def make_gshare(
    num_counters=64,
    num_banks=1,
    ghr_width=8,
    hist_depth=16,
    port_class="2R1W",
    train_buf_depth=2,
):
    from o3.gshare_v2_cl import GshareV2CL

    dut = GshareV2CL(
        cfg_ghr_width=ghr_width,
        cfg_num_counters=num_counters,
        cfg_inst_shift=2,
        cfg_num_threads=1,
        cfg_hist_depth=hist_depth,
        cfg_num_banks=num_banks,
        cfg_port_class=port_class,
        cfg_train_buf_depth=train_buf_depth,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def make_bimodal(
    num_entries=64,
    num_banks=1,
    hist_depth=16,
    port_class="2R1W",
    train_buf_depth=2,
):
    from o3.bimodal_v2_cl import BimodalV2CL

    dut = BimodalV2CL(
        cfg_num_entries=num_entries,
        cfg_inst_shift=2,
        cfg_num_threads=1,
        cfg_hist_depth=hist_depth,
        cfg_num_banks=num_banks,
        cfg_port_class=port_class,
        cfg_train_buf_depth=train_buf_depth,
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


# The D3 pins below run on BOTH engines. D3's laws are per port class, and after
# #61 the two engines implement the queue independently, so an engine-local pin
# would let the second one drift silently — the same reason `counter_step` and
# `bank_field` moved into the contract rather than staying per-engine.
ENGINES = ["gshare", "bimodal"]


def build(engine, num_banks=1, port_class="1RW", depth=2, entries=8192):
    """One geometry, either engine."""
    if engine == "gshare":
        return make_gshare(
            num_counters=entries,
            num_banks=num_banks,
            port_class=port_class,
            train_buf_depth=depth,
        )
    return make_bimodal(
        num_entries=entries,
        num_banks=num_banks,
        port_class=port_class,
        train_buf_depth=depth,
    )


def idx_of(dut, key):
    """The cell a key names, in whichever signature this engine has.

    gshare folds a path history into its index and bimodal has none (§1.6.2's
    reading of the second engine), so `_counter_index` takes 2 arguments in one and
    1 in the other. The arity is read from the engine rather than from a table the
    pin would have to keep current.
    """
    import inspect

    params = inspect.signature(dut._counter_index).parameters
    if "ghr" in params:
        return dut._counter_index(key, 0)
    return dut._counter_index(key)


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

    Restated for the RMW law: the train is FIVE reads, not four, because writing a
    2-bit counter means reading it first (`_do_train` computes `min(c+1,3)` /
    `max(c-1,0)` from the cell). Counting it as a write alone made a bank's read
    demand invisible and left §7.1's "read-first" with nothing to arbitrate.
    """
    dut = maker()
    batch(dut, window_keys(4))
    settle(dut)
    dut.train_req(
        CPredTrainReqV2(key=window_keys(1)[0], taken=True, ckpt_idx=0)
    )
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_reads"] == 5, perf
    assert perf["port_rmw_reads"] == 1, perf
    assert perf["port_writes"] == 1, perf


@pytest.mark.parametrize("maker", [make_gshare, make_bimodal])
def test_a_train_with_no_predict_in_the_cycle_still_asks_for_a_read(maker):
    """The non-vacuity case for the RMW count: reads > 0 with NO batch at all.

    Without this pin the new term could ride entirely on the batch numbers and a
    regression that dropped it again would still pass every other assertion here.
    """
    dut = maker()
    dut.train_req(
        CPredTrainReqV2(key=window_keys(1)[0], taken=True, ckpt_idx=0)
    )
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_reads"] == 1, perf
    assert perf["port_read_accesses"] == 1, perf
    assert perf["port_read_collisions"] == 0, perf
    assert perf["port_writes"] == 1, perf


def test_a_predict_and_a_train_on_one_bank_are_two_reads_not_one_of_each():
    """The RMW's read is a SECOND read-port op, and the port class decides what that costs.

    One batch member plus one train, same bank, same cycle: `port_reads` is 2 either
    way, because the train reads the cell it updates. What differs is whether the bank
    can serve them — which is exactly the difference ADR-0050 R10 drew between the two
    levels, so both classes are pinned here rather than the claim being tied to one.
    """
    key = window_keys(1)[0]

    # 2R1W (cPred-L1): both reads are served; the census must not invent a collision.
    wide = make_gshare(num_counters=64, num_banks=8, port_class="2R1W")
    wide.batch_lookup_req(CPredBatchLookupReq(keys=[key], count=1))
    wide.train_req(CPredTrainReqV2(key=key, taken=True, ckpt_idx=0))
    settle(wide)
    perf = wide.get_perf()
    assert perf["port_reads"] == 2, perf
    assert perf["port_rmw_reads"] == 1, perf
    assert perf["port_read_accesses"] == 2, perf
    assert perf["port_read_collisions"] == 0, perf
    assert perf["port_rw_conflicts"] == 1, perf

    # 1RW (cPred-L2): two ops, one port — the predict is served and the TRAIN defers.
    shared = make_gshare(num_counters=4096, num_banks=32, port_class="1RW")
    shared.batch_lookup_req(CPredBatchLookupReq(keys=[key], count=1))
    shared.train_req(CPredTrainReqV2(key=key, taken=True, ckpt_idx=0))
    settle(shared)
    perf = shared.get_perf()
    assert perf["port_reads"] == 2, perf
    assert (
        perf["port_ops"] == 3
    ), perf  # read + RMW-read + write, all on one port
    assert perf["port_read_collisions"] == 2, perf
    assert perf["port_train_defers"] == 2, (
        "a 1RW bank had three ops and one port, and nothing recorded that the "
        "training had to wait — which is the quantity D3's buffer exists to pay for"
    )


def test_a_window_read_is_charged_whole_not_by_the_members_the_btb_named():
    """ADR-0050 R10's census premise: BTB and cPred are read in PARALLEL.

    The hardware cannot know which slots hold branches when it issues the counter
    read, so the access is the window's slots and the selection happens afterwards.
    A request that answers 3 members but declares a 16-slot window must therefore
    charge 16 reads, not 3 — the difference is what a bank sweep is for, and on
    `median` it is the difference between 2.7 cells asked and 16.

    The answers are unchanged by the charge, which is the other half of the pin: if
    charging the window also widened `taken_mask`, the census would have become a
    behavior change wearing an instrumentation badge.
    """
    dut = make_gshare(num_counters=4096, num_banks=16, port_class="2R1W")
    keys = [WBASE + 2 * i for i in range(16)]
    members = keys[4:7]
    dut.batch_lookup_req(
        CPredBatchLookupReq(
            keys=members, count=3, window_keys=keys, window_count=16
        )
    )
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_reads"] == 16, "a window was charged per member: " + str(
        perf["bank_reads"]
    )
    assert sum(perf["bank_reads"]) == 16, perf
    # 16 slots over 16 banks with the fold field: at most one bank double-books,
    # and two read ports serve that, so a 2R1W L1 serves the whole window in one
    # cycle. This is the claim that makes 16 the L1 count rather than 32.
    assert (
        perf["port_read_collisions"] == 0
    ), "the ruled L1 geometry does not fit its own port class: " + str(
        perf["bank_reads"]
    )
    # The same request with no window declared charges the members only — the
    # member-counted access R6/R8/R9 measured, kept reachable so old numbers stay
    # reproducible and the two are never silently conflated.
    base = make_gshare(num_counters=4096, num_banks=16, port_class="2R1W")
    base.batch_lookup_req(CPredBatchLookupReq(keys=members, count=3))
    settle(base)
    assert base.get_perf()["port_reads"] == 3, base.get_perf()


# ---------------------------------------------------------------------------
# The bank count IS the collision count.
# ---------------------------------------------------------------------------


def test_one_bank_turns_every_multi_member_batch_into_collisions():
    """Unbanked: the window is served by ONE port, so k−1 members wait.

    This is the number §7.1's "one batch read per cycle" has always been papering
    over, and it is the reason D2 exists: at the default geometry the demand is not
    the write (one per resolve, `IssueWidth_Branch = 1`), it is the read.
    """
    dut = make_gshare(num_counters=64, num_banks=1, port_class="1RW")
    batch(dut, window_keys(4))
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_read_accesses"] == 1, perf
    assert perf["port_read_collisions"] == 3, (
        "a single bank with ONE port served 4 cells in one cycle without saying so "
        "— the census is not per port after all"
    )
    # Same stimulus on R10's L1 class: two read ports serve two of the four, so the
    # collision column must fall to 2. A census that still reports 3 is counting a
    # port the bank does not have; one that reports 0 is counting an infinite port.
    wide = make_gshare(num_counters=64, num_banks=1, port_class="2R1W")
    batch(wide, window_keys(4))
    settle(wide)
    perf = wide.get_perf()
    assert perf["port_reads"] == 4, perf
    assert perf["port_read_accesses"] == 2, perf
    assert perf["port_read_collisions"] == 2, perf


def fold_banks(keys, num_banks):
    """ADR-0050 R10's field, restated HERE: `(group ^ (parity << b-1)) & mask`.

    Not `bank_field()` — a pin that calls the contract's helper proves the model
    agrees with itself, which is a tautology. The rule is re-derived from the same
    constants on purpose, so a drift in the model's field fails here.

    The parity goes into the field's TOP bit, which is the whole ruling: spent in a
    low bit it is wasted on four-byte code (that bit is constant 1 there), spent in
    the top bit it separates the two slots of a group AND leaves every bank
    reachable. At 32 banks that makes a 16-slot window conflict-free at EVERY
    alignment; at 16 it peaks at 2, which is what a 2R1W bank serves.
    """
    if num_banks == 1:
        return [0 for _ in keys]
    m = num_banks - 1
    top = num_banks >> 1
    return [((k >> 2) ^ (((k >> 1) & 1) * top)) & m for k in keys]


def grey_banks(keys, num_banks):
    """R6's field `((key >> 1) ^ (key >> 2)) & mask`, kept because R10 supersedes it
    on a CHANGED PREMISE (window-wide access), not on a measurement that went the
    other way. Used by the counterexample pin so the reason cannot be forgotten.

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
    assert sorted(fold_banks(keys, 8)) == list(range(8)), fold_banks(keys, 8)
    batch(dut, keys)
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_reads"] == 8, perf
    assert perf["port_read_collisions"] == 0, perf["bank_reads"]
    assert set(perf["bank_reads"]) == {
        1
    }, "a bank was reached twice while another sat idle: " + str(
        perf["bank_reads"]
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
        assert dut._counter_index(pair[0], 0) != dut._counter_index(
            pair[1], 0
        ), "the fold is not separating the pair, so this would be the S21 alias"
        b0, b1 = fold_banks(pair, 8)
        assert (
            b0 != b1
        ), f"co-located pair {pair[0]:#x}/{pair[1]:#x} in bank {b0}"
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
    keys = group_keys(8)
    lap = fold_banks(keys, 4)
    assert (
        lap[:4] == lap[4:]
    ), f"the field does not repeat with the group period: {lap}"
    assert sorted(set(lap)) == [
        0,
        1,
        2,
        3,
    ], "the wrap strands a bank instead of double-booking one: " + str(lap)
    dut = make_gshare(num_counters=64, num_banks=4, port_class="1RW")
    batch(dut, keys)
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_read_accesses"] == 4, perf
    assert (
        perf["port_read_collisions"] == 4
    ), "the wrap is not where the field wraps: " + str(perf["bank_reads"])
    wide = make_gshare(num_counters=64, num_banks=4, port_class="2R1W")
    batch(wide, keys)
    settle(wide)
    perf = wide.get_perf()
    assert perf["port_reads"] == 8, perf
    assert perf["port_read_collisions"] == 0, (
        "2 read ports over 4 banks serve the 2 cells the wrap produces: "
        + str(perf["bank_reads"])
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
            assert dut._bank_of_index(idx) == fold_banks([key], 8)[0], (
                f"key {key:#x} at ghr {ghr} landed in bank "
                f"{dut._bank_of_index(idx)}, not the ruled fold bank "
                f"{fold_banks([key], 8)[0]}"
            )


# ---------------------------------------------------------------------------
# The conservation law, the write side, and reset.
# ---------------------------------------------------------------------------


def test_reads_equal_accesses_plus_collisions_over_a_mixed_run():
    """The census reconciles against its own inputs, or it is not a measurement.

    Mixed stimulus on purpose: batch reads (the predict path), single-cell reads
    (the L2 vetting path) and trains (the resolve, whose RMW is the third read
    vector), because the three arrive on different surfaces and are separate by
    design (R14a, and R3's per-port-class taxonomy). The identity has
    to survive their sum.
    """
    dut = make_gshare(num_counters=64, num_banks=4)
    for _ in range(3):
        batch(dut, window_keys(5))
        dut.counter_at(window_keys(1)[0], 0)
        dut.train_req(
            CPredTrainReqV2(key=window_keys(2)[1], taken=True, ckpt_idx=0)
        )
        settle(dut)
    perf = dut.get_perf()
    assert perf["port_reads"] == (
        perf["port_read_accesses"] + perf["port_read_collisions"]
    ), perf
    assert perf["port_reads"] == 21, perf  # (5 batch + 1 cell + 1 RMW) x 3

    # The SAME mixed stimulus on the shared-port class reconciles against a
    # different demand: one port per bank means a train's WRITE is port traffic
    # too, so `ops`, not `reads`, is what served+over has to sum to. Asserting the
    # 2R1W identity here is how the census tool itself silently mis-reconciled on
    # the first armed run of ADR-0050 R10.
    shared = make_gshare(num_counters=64, num_banks=4, port_class="1RW")
    for _ in range(3):
        batch(shared, window_keys(5))
        shared.counter_at(window_keys(1)[0], 0)
        shared.train_req(
            CPredTrainReqV2(key=window_keys(2)[1], taken=True, ckpt_idx=0)
        )
        settle(shared)
    perf = shared.get_perf()
    assert perf["port_ops"] == (
        perf["port_read_accesses"] + perf["port_read_collisions"]
    ), perf
    assert perf["port_ops"] == perf["port_reads"] + perf["port_writes"], perf
    assert perf["port_writes"] == 3, perf
    assert sum(perf["bank_reads"]) == perf["port_reads"]
    assert sum(perf["bank_writes"]) == perf["port_writes"]


def test_two_trains_on_one_bank_in_one_cycle_are_counted_not_hidden():
    """Forced non-vacuity for the write arm.

    `IssueWidth_Branch = 1` means the model never generates this, which is exactly
    why it is counted at the array: the bound is a property of the CALLER, and a
    table that cannot see a violation cannot report one. Constructed by calling the
    port twice in a cycle, which the engine's pending buffer accepts.

    The pair is FOUND, not hard-coded: this file's field has been ruled twice in a
    day, and a pin that names "slots 3 and 4" is really testing which expression
    was in force when it was written. What the pin is about is that two writes reach
    ONE bank in ONE cycle, so it takes the first same-bank pair the field actually
    produces and asserts that it exists before asserting anything about the census.
    """
    dut = make_gshare(num_counters=64, num_banks=4)
    keys = window_keys(16)
    banks = fold_banks(keys, 4)
    pair = None
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            if banks[i] == banks[j]:
                pair = (keys[i], keys[j])
                break
        if pair:
            break
    assert pair is not None, (
        "a 16-slot window over 4 banks has no same-bank pair, which means the field "
        f"is doing something nobody ruled: {banks}"
    )
    assert dut._bank_of_index(
        dut._counter_index(pair[0], 0)
    ) == dut._bank_of_index(
        dut._counter_index(pair[1], 0)
    ), "the re-derived field and the model's own index disagree about this pair"
    dut.train_req(CPredTrainReqV2(key=pair[0], taken=True, ckpt_idx=0))
    dut.train_req(CPredTrainReqV2(key=pair[1], taken=True, ckpt_idx=0))
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_writes"] == 2, perf
    assert perf["port_write_collisions"] == 1, (
        "two writes landed on one bank in one cycle and nothing recorded it: the "
        "one-write-per-cycle bound is being assumed rather than observed"
    )
    # The same pair is ALSO two reads: each train reads its cell to compute the
    # next value, so one bank in one cycle is asked for two read-port accesses by
    # what the census used to file as writes only. Asserting both halves is what
    # stops the write arm and the read arm from being quietly the same number.
    assert perf["port_reads"] == 2, perf
    assert perf["port_rmw_reads"] == 2, perf
    # ...and on R10's L1 class those two reads are SERVED (2R1W), so the read arm
    # reports no collision while the write arm still does. Under the single-port
    # class the same two trains are four port ops and all of it is over-subscribed
    # — which is the case below, because "counted, not hidden" has to mean the
    # class decides the consequence, not that the count disappears.
    assert perf["port_read_collisions"] == 0, perf
    assert perf["port_rw_conflicts"] == 0, perf

    shared = make_gshare(num_counters=64, num_banks=4, port_class="1RW")
    shared.train_req(CPredTrainReqV2(key=pair[0], taken=True, ckpt_idx=0))
    shared.train_req(CPredTrainReqV2(key=pair[1], taken=True, ckpt_idx=0))
    settle(shared)
    perf = shared.get_perf()
    assert (
        perf["port_ops"] == 4
    ), perf  # 2 RMW reads + 2 writes, one port per bank
    assert perf["port_read_collisions"] == 3, perf
    assert perf["port_train_defers"] == 3, (
        "a 1RW bank was asked for 4 ops and served 1, and nothing recorded the 3 "
        "that must wait for D3's buffer"
    )


@pytest.mark.parametrize("engine", ENGINES)
def test_a_read_and_a_write_on_the_same_bank_in_one_cycle_is_the_read_first_case(
    engine,
):
    """§7.1's read-first law names an interaction, so it needs a witness WITH TEETH.

    This pin used to count `port_rw_conflicts` on a 2R1W bank, where the law cannot
    bind at all: a 2R1W bank has two read ports and a write port of its own, so a
    same-cycle read and write do not contend and the column it asserted is a number
    about a conflict that costs nothing. D3 made the same sentence mean two different
    things depending on the class, so the pin now runs the shared-port geometry and
    asserts the CONSEQUENCE, not just the count: the prediction was served and the
    write did not land in the cycle that asked for it.

    The docstring's claim ("the write lands next cycle") was also false until D3 —
    the model read `_state_*` and wrote `_next_*` in the same pass, so the write
    landed in the SAME cycle and the law was only a statement about which VIEW the
    read used. That gap is exactly what the queue closes.
    """
    dut = build(engine, num_banks=4, port_class="1RW", entries=64, depth=4)
    key = window_keys(1)[0]
    idx = idx_of(dut, key)
    batch(dut, [key])
    dut.train_req(CPredTrainReqV2(key=key, taken=True, ckpt_idx=0))
    settle(dut, ticks=1)
    perf = dut.get_perf()
    assert perf["port_rw_conflicts"] == 0, (
        f"a 1RW bank reported {perf['port_rw_conflicts']} read/write conflicts "
        "before its census was even paid — the column stopped naming the cycle it "
        "is about"
    )
    settle(dut, ticks=1)
    perf = dut.get_perf()
    assert perf["port_rw_conflicts"] == 1, perf
    assert perf["train_buf_enqueued"] == 1, (
        "the read and the write contended and nothing was parked: read-first is "
        "still only a count, which is the state this package exists to end"
    )
    assert perf["port_writes_landed"] == 0, perf
    assert dut._state_counters[idx] == 0, (
        "the write landed in the cycle the prediction took the port — the law is "
        "described in §7.1 and not implemented in the array"
    )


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
    assert banks == fold_banks(keys, 4), banks
    assert sorted(set(banks)) == [0, 1, 2, 3], banks
    for key in keys:
        idx = idx_of(dut, key)
        assert idx % 4 == dut._bank_of_index(idx)


def test_bimodal_performs_the_bank_count_it_used_to_refuse():
    """RESTATED by ADR-0050 D3 Phase A, and the restatement is the point.

    This pin used to assert the OPPOSITE: `BPredUnitV2CL(cfg_cpred_type="bimodal",
    cfg_cpred_num_banks=2)` raised, on the reasoning that bimodal's index has no
    bank field, so the count "would report banking it does not perform". The
    reasoning was sound while the premise held — a silently-ignored knob is worse
    than no knob — and Phase A removed the premise by giving this engine the same
    §1.6.2 partition gshare has. So the guard is not deleted, it is inverted: the
    composition now has to thread the count AND the engine has to perform it, which
    is what the bank projection below checks against the contract's own field.

    A pin that merely stopped failing would not have caught a threading bug (count
    accepted, mask still 0), so the assertion is on the observable consequence: four
    banks, four distinct bank numbers over a 2-byte-spaced window, and each index's
    low bits agreeing with the projection.
    """
    from o3.bpred_unit_v2_cl import BPredUnitV2CL

    b = BPredUnitV2CL(
        cfg_cpred_type="bimodal",
        cfg_num_counters=256,
        cfg_cpred_num_banks=4,
    )
    b.apply(DefaultPassGroup())
    b.sim_reset()
    assert b.cpred._cfg_num_banks == 4, (
        "the BPU accepted the count and the engine still owns one bank — the "
        "silently-ignored knob this guard existed to refuse"
    )
    assert b.cpred._cfg_bank_mask == 3, b.cpred._cfg_bank_mask
    keys = window_keys(8)
    banks = [b.cpred._bank_of_index(b.cpred._counter_index(k)) for k in keys]
    assert banks == fold_banks(keys, 4), banks
    assert sorted(set(banks)) == [0, 1, 2, 3], banks
    for key in keys:
        idx = b.cpred._counter_index(key)
        assert idx % 4 == b.cpred._bank_of_index(idx)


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


@pytest.mark.parametrize("engine", ENGINES)
def test_reset_clears_the_port_census(engine):
    """R17's behavioral twin: a census that survives a reset reports a run that
    never happened, and the sweep would read it as traffic.

    Extended for D3 to the queue's own columns AND the queue contents. The counters
    are the visible half, but a reset that zeroed them while leaving
    `_state_train_valid` set would strand an occurrence that then lands on the
    post-reset table — a stale update arriving in a cleared world, which is the
    #32 class of defect rather than a census artifact. Both engines, because both
    wrote their own reset arm.
    """
    dut = build(engine, num_banks=4, port_class="1RW", entries=64, depth=4)
    batch(dut, window_keys(4))
    settle(dut)
    assert dut.get_perf()["port_reads"] == 4
    dut.sim_reset()
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_reads"] == 0, perf
    assert perf["port_writes"] == 0, perf
    assert perf["bank_reads"] == [0] * 4, perf
    assert perf["bank_writes_landed"] == [0] * 4, perf
    for k in (
        "train_buf_enqueued",
        "train_buf_requeued",
        "train_buf_drained",
        "train_buf_residual",
        "train_buf_peak",
        "train_buf_overflow",
        "bypass_hits",
    ):
        assert perf[k] == 0, f"{k} survived a reset: {perf[k]}"
    assert not any(dut._state_train_valid), (
        "the reset zeroed the REPORT but not the QUEUE: an occurrence is still "
        "armed to write the cleared table"
    )
    assert not any(dut._next_train_valid), dut._next_train_valid


# ---------------------------------------------------------------------------
# ADR-0050 R10: the field is chosen for a WINDOW-WIDE read, so the pins are
# about a 16-slot window's bank occupancy, not about a k-member batch.
# ---------------------------------------------------------------------------

WINDOW_SLOTS = 16


def _worst_bank_load(banks):
    """Max number of window slots landing in ONE bank = the reads that bank's
    read port must serve in the cycle the window is predicted."""
    seen = {}
    for b in banks:
        seen[b] = seen.get(b, 0) + 1
    return max(seen.values())


def test_the_fold_field_is_conflict_free_for_a_window_at_the_ruled_count():
    """R10's whole claim, pinned: at 32 banks a 16-slot window touches EXACTLY 16
    banks and never double-books one, at EVERY alignment.

    This is the property the L2's 1RW port needs — the window occupies 16 banks and
    leaves 16 idle for the training RMW — and it is why the count is 2 x the window's
    slots rather than 1 x: the group owns the field's low b-1 bits, so a window
    spanning 8 groups cannot alias once there are 16 group values to spare.
    """
    for base in range(0, 512):
        keys = [WBASE + 2 * (base + i) for i in range(WINDOW_SLOTS)]
        banks = fold_banks(keys, 32)
        assert _worst_bank_load(banks) == 1, (
            f"a 16-slot window double-booked a bank at 32 banks (slots {base}..): "
            + str(banks)
        )
        assert (
            len(set(banks)) == WINDOW_SLOTS
        ), "the window did not occupy exactly 16 of the 32 banks: " + str(
            banks
        )


def test_grey_is_not_conflict_free_for_a_window_and_that_is_why_r10_replaced_it():
    """The counterexample, kept as a pin rather than as a paragraph.

    R6's Grey field was ruled against a read of the window's BRANCH MEMBERS, and it
    won that comparison (8942 vs 12977 collisions on `median`). It is the wrong
    field for a read of all 16 slots: its bijection is over 2^b consecutive slots and
    it repeats after that, so half the window alignments double-book a bank. A pin
    that only checks the ruled field would let that be forgotten.
    """
    collided = 0
    for base in range(0, 512):
        keys = [WBASE + 2 * (base + i) for i in range(WINDOW_SLOTS)]
        if _worst_bank_load(grey_banks(keys, 32)) > 1:
            collided += 1
    assert collided > 0, (
        "Grey is conflict-free over a window too, which means R10's premise "
        "(window-wide access needs a different field) is not the reason it was "
        "ruled and the whole decision needs re-opening"
    )
    # And the specific failure mode: a straddling alignment, not an exotic one.
    straddle = WBASE + 2 * 17
    keys = [straddle + 2 * i for i in range(WINDOW_SLOTS)]
    assert _worst_bank_load(grey_banks(keys, 32)) >= 2, grey_banks(keys, 32)
    assert _worst_bank_load(fold_banks(keys, 32)) == 1, fold_banks(keys, 32)


def test_a_window_read_fits_two_read_ports_at_16_banks():
    """L1's geometry: 16 banks, 2R1W, and the peak load is exactly 2.

    The bank count is chosen against the PORT COUNT here, which is the thing that
    makes L1 different from L2: two read ports per bank means a field that peaks at
    2 slots/bank is served without refusal, so L1 does not need 32 banks to read a
    window in one cycle. Reachability is the other half: 16 four-byte-spaced
    members must still be able to reach every bank, or '16 banks' is really 8.
    """
    peak = 0
    for base in range(0, 512):
        keys = [WBASE + 2 * (base + i) for i in range(WINDOW_SLOTS)]
        peak = max(peak, _worst_bank_load(fold_banks(keys, 16)))
    assert (
        peak == 2
    ), f"L1's 2 read ports are exactly enough only if the peak is 2: {peak}"
    reachable = {
        fold_banks([WBASE + 2 * (base + 1)], 16)[0] for base in range(64)
    }
    assert len(reachable) == 16, (
        "four-byte-aligned traffic reaches only "
        f"{len(reachable)} of 16 banks — the defect that made R6 reject the plain "
        "slot field, reintroduced by spending the parity bit in the wrong place"
    )


# ---------------------------------------------------------------------------
# ADR-0050 D3 Phase A — bimodal gains the bank field and a port class.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("maker", [make_gshare, make_bimodal])
def test_both_engines_service_the_same_demand_under_the_same_port_class(maker):
    """Parity has to hold on the SERVICING columns, or it says nothing about ports.

    `port_reads` was already equal between the engines, and that equality was
    compatible with the two arrays having different ports: bimodal computed
    `accesses = 1 if rd > 0` regardless of what it was called, so a 4-member batch
    on a nominally `2R1W` bank reported ONE access and three collisions — the 1RW
    answer, in an engine configured as 2R1W. §7.1's port budget is one law only if
    the columns that decide it agree, which is the whole content of this pin.

    Stimulus: one 4-member batch (4 read demands), then one train, whose RMW is a
    FIFTH read demand and a write. On one 2-port bank the batch serves 2 and refuses
    2; the train's cycle serves its single read and refuses nothing — a 2R1W write
    has a port of its own, which is the second half of why it never defers.
    """
    dut = maker()
    batch(dut, window_keys(4))
    settle(dut)
    dut.train_req(
        CPredTrainReqV2(key=window_keys(1)[0], taken=True, ckpt_idx=0)
    )
    settle(dut)
    perf = dut.get_perf()
    assert perf["port_class"] == "2R1W", perf
    assert perf["read_ports"] == 2, perf
    assert perf["port_reads"] == 5, perf
    assert perf["port_read_accesses"] == 3, (
        f"two cycles on a 2-read-port bank serve 2 + 1: got "
        f"{perf['port_read_accesses']}. One access means the engine is still "
        "counting a 1R port, which makes §7.1's budget two laws wearing one name"
    )
    assert perf["port_read_collisions"] == 2, perf
    assert (
        perf["port_read_accesses"] + perf["port_read_collisions"]
        == perf["port_reads"]
    ), perf
    # On 2R1W `ops` is the READ demand alone — the write has its own port, so it
    # never enters the arbitration. This is the column D3 Phase B moves, and only
    # on a shared port.
    assert perf["port_ops"] == 5, perf
    assert perf["port_train_defers"] == 0, (
        "a 2R1W bank deferred a train: the deferral law is a property of the PORT "
        "CLASS (R10), and an engine that parks writes it cannot starve has just "
        "invented latency its hardware does not have"
    )


def test_bimodal_bank_field_at_one_bank_reduces_to_todays_index():
    """The Phase A neutrality PROOF, not the claim.

    Before this package bimodal's `cfg_num_banks` was a hard-coded 1 and its index
    had no bank field, so "one bank" described the engine instead of configuring it.
    Adding the partition is only safe if the one-bank answer is the SAME INTEGER for
    every key — the expected value is re-derived here from §1.6.2's rule verbatim
    (`group = key >> inst_shift`, odd-slot fold, reduce into the table) rather than
    read back from the code under test.
    """
    dut = make_bimodal(num_entries=64, num_banks=1)
    fold = slot_fold_for(64)
    for i in range(512):
        key = WBASE + 2 * i
        group = key >> 2
        if (key >> 1) & 1:
            group ^= fold
        expect = group % 64
        idx = dut._counter_index(key)
        assert idx == expect, f"key {key:#x}: {idx} != {expect}"
        assert (
            dut._bank_of_index(idx) == 0
        ), "an unbanked table answered a non-zero bank: the mask stopped being 0"


def test_bimodal_and_gshare_put_the_same_key_in_the_same_bank():
    """One bank field, two engines — and neither gets to define it locally.

    The field is `bank_field()` in the contract module (R10's fold), which is the
    only reason this comparison is even possible: gshare's index additionally XORs
    the path history, and bimodal has none, so the two ENGINES genuinely hash
    differently. What must not differ is the answer to "which bank owns this PC",
    because a sweep that changes the bank count at one level would otherwise be
    changing the level's engine too. History and fold move the WITHIN-BANK index and
    never the bank — the property §1.6.2's partition exists to provide.
    """
    g = make_gshare(num_counters=64, num_banks=4)
    b = make_bimodal(num_entries=64, num_banks=4)
    for i in range(256):
        key = WBASE + 2 * i
        want = bank_field(key, 4)
        assert (
            g._bank_of_index(g._counter_index(key, 0)) == want
        ), f"gshare key {key:#x}: bank != the contract's field"
        assert b._bank_of_index(b._counter_index(key)) == want, (
            f"bimodal key {key:#x}: bank != the contract's field — the engine is "
            "reporting banking it does not perform, which is the reason the BPU "
            "used to raise for this combination"
        )
    # And the fold is genuinely applied ABOVE the field, not consumed by it: two
    # members 2 bytes apart in one group share a bank (the field's parity bit is
    # what separates them there) and must still get different CELLS.
    pair = [WBASE, WBASE + 2]
    assert b._counter_index(pair[0]) != b._counter_index(pair[1]), (
        "S21's alias is back: the odd-slot fold was reduced into the within-bank "
        "space but a bank partition swallowed it, so a 2B branch at offset 0 and "
        "one at offset 2 of the same group train the same counter again"
    )


def test_bimodal_refuses_a_geometry_it_cannot_partition():
    """The guards gshare has had since 2A.4' T6, now on the second engine.

    A non-power-of-two bank count would silently truncate the field mask, and an
    unknown port class would silently pick an SRAM style — both are the kind of
    misconfiguration that reports a clean census for a table that was never built.
    """
    with pytest.raises(ValueError):
        make_bimodal(num_entries=64, num_banks=3)
    with pytest.raises(ValueError):
        make_bimodal(num_entries=64, num_banks=128)
    with pytest.raises(ValueError):
        make_bimodal(port_class="1R1W")


# ---------------------------------------------------------------------------
# ADR-0050 D3 — the train buffer. What a deferred occurrence costs, and what it
# must NOT do to the array.
# ---------------------------------------------------------------------------


def shared_port_bank(engine):
    """ONE bank, 1RW: every predict occupies the only port the bank has."""
    return build(engine)


def test_both_engines_share_the_d3_key_vocabulary():
    """The duplicated engines must report the same NAMES, or §7.1 is two laws.

    Cheap and structural: one instance of each, both untouched, and the two
    `get_perf()` key sets compared. A column gshare has and bimodal lacks is a
    claim about the array that only half the arrays can be checked against.
    """
    g = build("gshare").get_perf()
    b = build("bimodal").get_perf()
    assert set(g) == set(b), (
        f"gshare-only {sorted(set(g) - set(b))} / bimodal-only "
        f"{sorted(set(b) - set(g))}"
    )


def _predict_then_train(dut, key, taken=True):
    """One predict read and one train to the same bank, in the same cycle."""
    batch(dut, [key])
    dut.train_req(CPredTrainReqV2(key=key, taken=taken, ckpt_idx=0))


@pytest.mark.parametrize("engine", ENGINES)
def test_a_deferred_train_does_not_write_the_cell(engine):
    """D3's first law, and the line between a buffer and a census.

    Before this package the write landed ANYWAY and the census counted the
    oversubscription after the fact — so `port_train_defers` described a port the
    model never actually withheld, and R10's defers column was demand wearing
    latency's clothes. The assertion here is on the ARRAY: a train that lost the
    cycle has not touched the counter.

    `idx` is computed at `ghr = 0` because checkpoint 0 does not exist, which is the
    `_do_train` live-register fallback (`req.ckpt_idx` misses, the reader falls
    back, and this instance's own register is 0). The fallback is pinned rather than
    trusted: an occurrence indexed one way by the arbitration and another way by the
    write would silently miss its own bypass.
    """
    dut = build(engine)
    key = window_keys(1)[0]
    idx = idx_of(dut, key)
    _predict_then_train(dut, key)
    settle(dut, ticks=2)
    perf = dut.get_perf()
    assert dut._state_counters[idx] == 0, (
        "the deferred train wrote its cell anyway: the queue exists but nothing "
        "obeys it, which is the exact defect D3 was opened for"
    )
    assert perf["train_buf_enqueued"] == 1, perf
    assert perf["port_writes"] == 1, perf
    assert perf["port_writes_landed"] == 0, perf
    # And the prediction went through unhindered — read-first protects the
    # predict, never the maintenance.
    assert perf["port_read_accesses"] >= 1, perf


@pytest.mark.parametrize("engine", ENGINES)
def test_a_queued_train_lands_two_cycles_after_its_bank_frees_up(engine):
    """Ruling 2: an RMW on a shared port is TWO port-cycles, not one.

    The bank is free from the cycle after the arrival, and the occurrence still
    takes two of those cycles — one to read and compose, one to write. A single
    service cycle would be claiming that a 1RW SRAM reads and writes in the same
    access, which is the thing R9 exists to forbid. Tick counts are stated
    explicitly because `up_ff` runs BEFORE `up_once` in the CL schedule, so a
    write performed in cycle N is only in `_state_*` from cycle N+1 — the same one
    pass of lag that makes R1's bypass well-defined.
    """
    dut = build(engine)
    key = window_keys(1)[0]
    idx = idx_of(dut, key)
    _predict_then_train(dut, key)
    settle(dut, ticks=2)
    assert dut._state_counters[idx] == 0, (
        "the write landed on the cycle its read was served: the RMW was charged "
        "as one port-cycle"
    )
    settle(dut, ticks=1)
    assert dut._state_counters[idx] == 0, (
        "two cycles of service for a single-port RMW — if this fires early the "
        "queue is draining read and write in one pass"
    )
    settle(dut, ticks=1)
    perf = dut.get_perf()
    assert (
        dut._state_counters[idx] == 1
    ), f"the queued train never landed: cell is {dut._state_counters[idx]}"
    assert perf["port_writes_landed"] == 1, perf
    assert perf["train_buf_drained"] == 1, perf
    assert perf["train_buf_residual"] == 0, perf


@pytest.mark.parametrize("engine", ENGINES)
def test_two_trains_buffered_to_one_cell_compose_instead_of_overwrite(engine):
    """D3 clause 2, the load-bearing one: two taken trains reach 2, not 1.

    A merge that OVERWRITES turns two updates into one. On a BTB record that is
    §3.6's rule and recoverable; on a 2-bit counter it is a lost training event with
    no recovery path (D5), and it is invisible to every correctness test in the
    tree because nothing re-issues the missing update. Both trains are parked in the
    SAME cycle at the same cell, which is the only stimulus where a merge is even
    exercised — one train per cycle would compose trivially by hitting the array.
    """
    dut = build(engine)
    key = window_keys(1)[0]
    idx = idx_of(dut, key)
    batch(dut, [key])
    dut.train_req(CPredTrainReqV2(key=key, taken=True, ckpt_idx=0))
    dut.train_req(CPredTrainReqV2(key=key, taken=True, ckpt_idx=0))
    settle(dut, ticks=10)
    perf = dut.get_perf()
    assert dut._state_counters[idx] == 2, (
        f"two buffered taken trains left the cell at "
        f"{dut._state_counters[idx]}: the queue kept the last writer and dropped "
        "the first, which is D3's explicitly rejected merge"
    )
    assert perf["port_writes_landed"] == 2, perf
    assert perf["train_buf_enqueued"] == 2, perf


@pytest.mark.parametrize("engine", ENGINES)
def test_a_queued_pair_that_nets_to_zero_still_moves_the_cell(engine):
    """Fold vs net-then-clamp: [not-taken, taken] on a base of 0 reaches 1.

    The two implementations differ ONLY where a step is cut short by the clamp, and
    a base of 0 is where that happens: the first train cannot move below 0, so the
    pair's NET is zero while its FOLD is one step up. A merge that summed the deltas
    and clamped once would leave the cell exactly where it started and still report
    two landed writes — which is why this pin reads the cell, not the census.
    """
    dut = build(engine)
    key = window_keys(1)[0]
    idx = idx_of(dut, key)
    batch(dut, [key])
    dut.train_req(CPredTrainReqV2(key=key, taken=False, ckpt_idx=0))
    dut.train_req(CPredTrainReqV2(key=key, taken=True, ckpt_idx=0))
    settle(dut, ticks=10)
    assert dut._state_counters[idx] == 1, (
        f"cell is {dut._state_counters[idx]}: a not-taken that the clamp already "
        "refused was netted against the following taken instead of applied in "
        "order, which loses the update silently and with no recovery path"
    )


@pytest.mark.parametrize("engine", ENGINES)
def test_a_queued_train_is_visible_to_the_next_read_while_the_cell_is_stale(
    engine,
):
    """R1's bypass, with the ARRAY and the ANSWER disagreeing on purpose.

    The merge is the whole reason a buffer deeper than one cycle is allowed at all
    (R1: it decouples visibility from depth), so it needs a pin that can only pass
    if the read is merged: two queued taken trains on a base of 0 give the cell the
    value 2 and the direction FLIPS at 2, while `_state_counters` still holds 0. An
    implementation that reads the array alone answers not-taken here and would
    otherwise sail through every other pin in this file.

    Asserted TWO ticks after the arrivals, not one. `@update_ff` runs BEFORE
    `@update_once` in the CL schedule, so an occurrence parked during cycle N's
    arbitration is not in `_state_train_*` until cycle N+1's edge — and reading
    `_next_train_*` is forbidden by L5. That puts the "queue holds it, the array
    does not" window at tick 2, which is the same one-cycle lag the shipped design
    pays everywhere else; `settle`'s default of 2 ticks would have run the queue
    past its first write and quietly tested nothing.
    """
    dut = build(engine)
    key = window_keys(1)[0]
    idx = idx_of(dut, key)
    batch(dut, [key])
    dut.train_req(CPredTrainReqV2(key=key, taken=True, ckpt_idx=0))
    dut.train_req(CPredTrainReqV2(key=key, taken=True, ckpt_idx=0))
    settle(dut, ticks=2)
    assert dut._state_counters[idx] == 0, (
        "the cell already holds the value the bypass is supposed to be supplying: "
        "no disagreement, no test"
    )
    assert dut.counter_at(key, 0) == 2, (
        "the read answered the committed cell while two taken trains sat in that "
        "bank's queue — the bypass is not wired into `counter_at`, and depth >1 is "
        "therefore unlicensed"
    )
    settle(dut, ticks=6)
    perf = dut.get_perf()
    assert perf["bypass_hits"] > 0, (
        f"a merged answer was produced and not counted: {perf['bypass_hits']} "
        "hits. Without this column 'the lookup sees buffered work' is a sentence in "
        "a docstring rather than a number a run reports"
    )
    assert dut._state_counters[idx] == 2, (
        "the queue's view and the array's view never converged: the composition "
        "the read saw was not the composition the write performed"
    )


@pytest.mark.parametrize("engine", ENGINES)
def test_the_bypass_reads_the_committed_queue_and_not_this_passes_working_copy(
    engine,
):
    """L5, pinned directly: which VIEW the merge reads.

    A predict read is a CALLEE in the combinational phase, and the CL schedule gives
    no order between `M(train_req)` and `M(batch_lookup_req)` inside one cycle —
    #42's defect was exactly a read whose answer depended on that permutation. So
    the bypass must merge from `_state_train_*` and must NOT look at `_next_train_*`.
    That is not something a traffic stimulus can demonstrate (the two views are
    usually the same), so this writes the two views deliberately apart and reads the
    answer: the committed queue changes it, the working copy does not.

    It also pins the ADR-0021 §7 consequence: an occurrence enqueued at N is visible
    from N+1, which is a property of the MERGE, not of the depth being 1.
    """
    dut = build(engine)
    key = window_keys(1)[0]
    idx = idx_of(dut, key)

    # (a) Committed queue holds a taken step the array has not applied.
    dut._state_train_valid[0] = True
    dut._state_train_idx[0] = idx
    dut._state_train_taken[0] = 1
    dut._state_train_phase[0] = 0
    assert dut._state_counters[idx] == 0
    assert (
        dut.counter_at(key, 0) == 1
    ), "the committed queue was ignored: the merge is dead code"

    # (b) Same occurrence in the working copy ONLY must NOT be visible.
    dut2 = build(engine)
    idx2 = idx_of(dut2, key)
    dut2._next_train_valid[0] = True
    dut2._next_train_idx[0] = idx2
    dut2._next_train_taken[0] = 1
    dut2._next_train_phase[0] = 0
    assert dut2.counter_at(key, 0) == 0, (
        "the read merged this pass's `_next_*` copy, so the answer now depends on "
        "whether `train_req` ran before `batch_lookup_req` this cycle — the "
        "order-dependent defect #42 was filed for, reintroduced through the bypass"
    )


@pytest.mark.parametrize("engine", ENGINES)
def test_a_batch_answer_and_its_saturation_bit_come_from_the_merged_value(
    engine,
):
    """R1's bypass reaches the DECISIONS, not only the direction — which is risk #3.

    D4's `sat_mask` is what ADR-0050 D6's suppression filter reads at the resolve, so
    if the bypass feeds the direction but not saturation, the filter grades an event
    against a cell the predictor had already been told to treat as moved. This pins
    the whole response off ONE merged value: taken occurrences queue up and the
    batch's own read reports taken AND saturated while `_state_counters` still holds 0.

    It doubles as the `any age` half of R1's law — the merge is read over a queue at
    age three, so an implementation that consulted only the head or only the newest
    entry fails here.

    The precondition is asserted on `_state_train_*` and not on `train_buf_enqueued`:
    the census lags its own pass by the commit edge (`@update_ff` runs before
    `@update_once`), so reading the counter here reports two cycles of work after
    three have run. The queue occupancy is the view the bypass reads, so it is also
    the view the answer must be predicted from.
    """
    dut = build(engine, num_banks=1, port_class="1RW", entries=64, depth=8)
    key = window_keys(1)[0]
    idx = idx_of(dut, key)

    # Park occurrences, one per cycle, each behind a predict that takes the port, so
    # nothing lands and the queue ages.
    for _ in range(4):
        batch(dut, [key])
        dut.train_req(CPredTrainReqV2(key=key, taken=True, ckpt_idx=0))
        settle(dut, ticks=1)
    queued = sum(1 for v in dut._state_train_valid if v)
    assert queued >= 3, (
        f"only {queued} occurrence(s) in the committed queue: the merge below would "
        "answer from one step and the pin would pass without testing age"
    )
    assert dut._state_counters[idx] == 0, (
        "something landed while every cycle held a predict — read-first is not "
        "binding and the queue is decorative"
    )

    # A read now sees the composition of everything queued, to strong-taken (3).
    resp = dut.batch_lookup_req(CPredBatchLookupReq(keys=[key], count=1))
    assert resp.taken_mask & 1, (
        "the batch answered from the committed cell: taken trains were queued and "
        "the direction they compose to is invisible to the predict"
    )
    assert resp.sat_mask & 1, (
        "the direction merged but the saturation bit did not, so D6's filter grades "
        "the next resolve against a counter the predictor has already been shown as "
        "moved — the two halves of one read must come from one value"
    )
    assert (
        dut._state_counters[idx] == 0
    ), "reading the queue wrote the array: the bypass is a merge, not a drain"


@pytest.mark.parametrize("engine", ENGINES)
def test_a_2r1w_engine_never_defers_so_its_bypass_never_fires(engine):
    """The other half of ruling 1: L1 has the structure and cannot use it.

    `bypass_hits == 0` at 2R1W is not a vacuous zero — it is the measurement that
    the shared port is the ONLY thing that can park a train, and it is what licenses
    saying L1's `predict_latency = 1` holds unconditionally rather than "holds so
    far". Same engine, same code, different class, opposite census column.
    """
    dut = build(engine, num_banks=1, port_class="2R1W", entries=64)
    key = window_keys(1)[0]
    for _ in range(4):
        _predict_then_train(dut, key)
        settle(dut, ticks=1)
    settle(dut, ticks=2)
    perf = dut.get_perf()
    assert perf["bypass_hits"] == 0, perf
    assert perf["train_buf_peak"] == 0, perf
    assert perf["train_buf_enqueued"] == 0, perf


@pytest.mark.parametrize("engine", ENGINES)
def test_a_2r1w_bank_never_defers_and_shows_its_peak_at_zero(engine):
    """Ruling 1, as a MEASUREMENT: the deferral law is the port class, so L1 parks
    nothing. A structure that is never used has to be shown unused, not assumed
    empty — otherwise §7.1's "per bank, both levels" row describes a knob that
    changes nothing at one level and the sweep cannot tell the difference.
    """
    dut = build(engine, num_banks=1, port_class="2R1W", entries=64)
    key = window_keys(1)[0]
    idx = idx_of(dut, key)
    for _ in range(4):
        _predict_then_train(dut, key)
        settle(dut, ticks=1)
    settle(dut, ticks=2)
    perf = dut.get_perf()
    assert perf["train_buf_peak"] == 0, (
        f"a 2R1W bank queued {perf['train_buf_peak']} train(s): the shared read "
        "port is the only thing that can starve a train, and this class has a "
        "write port of its own"
    )
    assert perf["train_buf_enqueued"] == 0, perf
    assert perf["port_writes"] == perf["port_writes_landed"], perf
    assert dut._state_counters[idx] == 3, (
        f"4 taken trains on a dedicated write port left the cell at "
        f"{dut._state_counters[idx]}: 3 is strong-taken and the ceiling of a 2-bit "
        "saturating counter, so a value above it would mean the step function is "
        "not saturating, and a value below it would mean a landing was skipped"
    )


@pytest.mark.parametrize("engine", ENGINES)
def test_the_buffer_drains_when_the_window_moves_at_the_shipped_geometry(
    engine,
):
    """Conservation at the geometry §7.1 actually ships: every asked write lands.

    Three failures look identical from outside — a dropped update, a queue that
    deadlocks, a census that stopped counting — and one identity separates them:
    `port_writes == port_writes_landed + train_buf_residual`. The stimulus is
    sequential code at the ruled L2 shape (32 banks, 1RW, one 16-slot window per
    cycle, one train per cycle), because THAT is the configuration the bank count
    was chosen for: a 16-slot window leaves 16 banks idle, and a moving base means a
    given bank is among them periodically.

    `peak == 1` is the interesting half. It says the queue is not decoration — a
    train really does wait a cycle — while staying at one deep, which is the
    quantitative form of "the bank count is sized right" that R10 asserted and #49
    could only measure as collisions.
    """
    dut = build(engine, num_banks=32, port_class="1RW", depth=4)
    for i in range(40):
        wbase = WBASE + 2 * (16 * i)
        batch(dut, window_keys(16, wbase))
        dut.train_req(
            CPredTrainReqV2(key=wbase + 2 * (i % 16), taken=True, ckpt_idx=0)
        )
        settle(dut, ticks=1)
    settle(dut, ticks=12)
    perf = dut.get_perf()
    assert perf["train_buf_overflow"] == 0, perf
    assert perf["train_buf_residual"] == 0, (
        f"{perf['train_buf_residual']} occurrence(s) still queued after a long "
        "drain: a queue that never empties is a deadlock wearing a buffer's clothes"
    )
    assert perf["port_writes"] == 40, perf
    assert perf["port_writes_landed"] == 40, perf
    assert (
        perf["port_writes"]
        == perf["port_writes_landed"] + perf["train_buf_residual"]
    ), perf
    assert perf["train_buf_enqueued"] == 40, (
        "nothing was ever deferred, so this run says nothing about D3: at 32 "
        "banks with a moving window every train should at least wait its turn"
    )
    assert perf["train_buf_peak"] == 1, perf


@pytest.mark.parametrize("engine", ENGINES)
def test_a_stationary_window_starves_its_banks_at_any_bank_count(engine):
    """The assert's non-vacuity, and the finding that came with it.

    The tempting reading of R10 is that 32 banks makes starvation impossible. It
    does not: a bank needs TWO idle port-cycles per training occurrence (R9 again),
    and a window that keeps covering the same bank leaves it NO idle cycles, so the
    queue fills at `depth + 1` arrivals with 32 banks exactly as it does with one.
    What saves the shipped configuration is the bank count AND an advancing window
    base — which is why the pin above moves its `wbase` and this one does not.

    Asserting the raise rather than a number: this is a refusal to represent the
    pattern, and the refusal has to be observable, not a census column a reader has
    to remember to check.
    """
    dut = build(engine, num_banks=32, port_class="1RW", depth=4)
    target = WBASE + 2
    tb = bank_field(target, 32)
    # Geometry guard: find a 16-slot window that covers the target's bank, and
    # prove it covers it on EVERY cycle it is re-issued from the same base.
    wbase = None
    for i in range(4096):
        cand = WBASE + 2 * i
        if tb in {bank_field(cand + 2 * j, 32) for j in range(16)}:
            wbase = cand
            break
    assert (
        wbase is not None
    ), "no 16-slot window covers the target bank — geometry changed"
    assert tb in {bank_field(wbase + 2 * j, 32) for j in range(16)}, wbase

    with pytest.raises(AssertionError, match="train buffer is full"):
        for _ in range(6):
            batch(dut, window_keys(16, wbase))
            dut.train_req(CPredTrainReqV2(key=target, taken=True, ckpt_idx=0))
            settle(dut, ticks=1)


# ---------------------------------------------------------------------------
# 2A.6 T7d — the THIRD writer: §3.9's retry fill and a train on the same port.
# ---------------------------------------------------------------------------


def _fill(dut, key, value, ghr=0):
    from o3.interfaces.bpu_cpred_ifc_v2 import CPredFillReqV2

    dut.fill_req(CPredFillReqV2(key=key, value=value, ghr=ghr))


def _train(dut, key, taken=True):
    dut.train_req(CPredTrainReqV2(key=key, taken=taken, ckpt_idx=0))


@pytest.mark.parametrize("engine", ENGINES)
def test_a_fill_and_a_train_on_the_same_cell_compose_into_one_write(engine):
    """T7d ruling 1: the fill is the base and the step folds onto it.

    B2b applied the fill AFTER the arbitration, so on a shared cell the two writers
    were decided by STATEMENT ORDER: the train wrote its step and the fill rewrote
    the cell with L2's value. The value that survived was the one written last, and
    `fill_train_collisions` counted the pair as if a priority had run.

    The cell here is set up so the two readings give different numbers. Committed 0,
    a fill of 1 and a taken step: compose leaves 2, overwrite leaves 1. There is no
    third answer — a cell that read 0 would mean the train never arrived and a cell
    that read 3 would mean the fill never did.
    """
    dut = build(engine, num_banks=1, port_class="2R1W", entries=64)
    key = window_keys(1)[0]
    idx = idx_of(dut, key)
    assert dut._state_counters[idx] == 0, idx
    _fill(dut, key, 1)
    _train(dut, key, taken=True)
    # Two ticks, not the file's default one: `up_process` writes the working copy and
    # `up_gshare` publishes it at the NEXT edge, so a one-tick read is looking at the
    # cell as it stood before either writer ran. The D3 pins above have the same
    # shape for the same reason.
    settle(dut, ticks=2)
    perf = dut.get_perf()
    assert dut._state_counters[idx] == 2, (
        f"cell reads {dut._state_counters[idx]}: 1 would be B2b's overwrite (the "
        "fill rewrote the cell after the train stepped it, and the step was lost), "
        "0 would mean the train never arrived, 3 would mean the fill never did. 2 "
        "is the fold — L2's value as the base, one taken step on top"
    )
    assert perf["cpred_fills"] == 1, perf
    assert perf["fill_train_composed"] == 1, perf
    assert perf["fill_train_deferred"] == 0, (
        f"a same-cell pair was treated as a port collision ({perf}): ruling 1 says "
        "the two writers leave ONE value through the fill's own write cycle, so "
        "nothing waits and nothing is lost"
    )
    assert perf["train_buf_enqueued"] == 0, perf
    assert perf["port_writes_landed"] == perf["port_writes"], perf


@pytest.mark.parametrize("engine", ENGINES)
def test_a_train_that_only_shares_a_bank_with_a_fill_waits_for_the_port(
    engine,
):
    """T7d ruling 2 restates D3 ruling 1: a 2R1W bank defers to a FILL, never to a
    prediction.

    `2R1W` has one write port, and until B2b a training occurrence was the only
    writer that wanted it, so "nothing can be starved" and "there is nothing to
    starve it" were the same sentence. §3.9's retry repair is the second writer. Two
    cells of one bank, one fill and one train: the fill lands in the cycle it was
    issued (it may never wait — a fill that may queue is a fill that may not land),
    and the occurrence that waits is the UPDATE, which is D3's whole law with the
    predict term replaced by the repair term.
    """
    dut = build(engine, num_banks=1, port_class="2R1W", entries=64)
    kfill, ktrain = window_keys(2)
    if idx_of(dut, kfill) == idx_of(dut, ktrain):
        pytest.skip("the two keys alias to one cell at this geometry")
    ifield, itrain = idx_of(dut, kfill), idx_of(dut, ktrain)
    _fill(dut, kfill, 3)
    _train(dut, ktrain, taken=True)
    settle(dut, ticks=2)
    perf = dut.get_perf()
    assert dut._state_counters[ifield] == 3, (
        "the fill waited for the train — §3.9 says a fill is the one write on this "
        "array that may never be delayed or lost"
    )
    assert perf["train_buf_enqueued"] == 1 and perf["train_buf_peak"] >= 1, (
        f"{perf}: a 2R1W bank that parks nothing is a bank that gave its write port "
        "to two writers in one cycle, which is the defect ruling 2 exists to close"
    )
    assert perf["fill_train_deferred"] == 1, perf
    assert perf["fill_train_composed"] == 0, perf
    # Waiting is not losing: the queue is what makes D5's "a lost counter occurrence
    # is permanent" not apply here.
    settle(dut, ticks=6)
    perf = dut.get_perf()
    assert dut._state_counters[itrain] == 1, perf
    assert perf["train_buf_residual"] == 0, (
        f"{perf['train_buf_residual']} occurrence(s) still queued at the end of a "
        "run with no further traffic: a queue that cannot drain is a deadlock"
    )
    assert (
        perf["port_writes"]
        == perf["port_writes_landed"] + perf["train_buf_residual"]
    ), perf


@pytest.mark.parametrize("engine", ENGINES)
def test_the_collision_column_is_the_sum_of_its_two_fates(engine):
    """D5's one-name rule applied to the fill leg: a bank-cycle count cannot be
    called a priority law, because the two outcomes are different for the occurrence.

    B2b's `fill_train_collisions` bumped once per bank-cycle in which a fill and a
    train were both asked. Composed pairs and deferred pairs were the same number,
    and the deferred ones are the ones that cost latency — so the column could read
    46 and say nothing about whether the model had honored `fill -> update` or
    simply written last. It is now the sum of the two outcome columns, and the
    census asserts the sum, which is the difference between a count and a check.
    """
    dut = build(engine, num_banks=1, port_class="2R1W", entries=64)
    ka, kb, kc = window_keys(3)
    # One compose and one deferral, in two separate cycles, on one bank.
    _fill(dut, ka, 1)
    _train(dut, ka, taken=True)
    settle(dut, ticks=2)
    _fill(dut, kb, 3)
    _train(dut, kc, taken=True)
    settle(dut, ticks=8)
    perf = dut.get_perf()
    assert perf["fill_train_composed"] >= 1, perf
    assert perf["fill_train_deferred"] >= 1, perf
    assert perf["fill_train_collisions"] == (
        perf["fill_train_composed"] + perf["fill_train_deferred"]
    ), (
        f"{perf}: the aggregate is not the sum of its parts, so one of the three "
        "is counting something the other two do not name"
    )


@pytest.mark.parametrize("engine", ENGINES)
def test_a_fill_that_lands_on_a_queued_train_composes_rather_than_clobbers(
    engine,
):
    """Ruling 1's other half: the occurrence does not have to arrive after the fill
    to compose with it — it may already be in the queue.

    A phase-1 entry carries a value its own read composed from the cell AS IT WAS
    THEN. When a §3.9 fill replaces that cell, the stored value is stale, and the
    write that lands later would undo the repair using an occurrence that was queued
    BEFORE it — a lost update in the direction that matters most, because the thing
    being undone is the repair the retry exists to make. `_do_fill` demotes the
    entry to phase 0, so the serve re-reads the base and the step survives.

    The numbers separate the three readings: fill 0 onto a queued taken step from a
    base of 0 gives 1 when composed, 0 when the stale value wins (no read of the
    repair) and 2 would mean two steps were applied.
    """
    dut = build(engine, num_banks=1, port_class="1RW", entries=64, depth=4)
    key = window_keys(1)[0]
    idx = idx_of(dut, key)
    batch(dut, [key])
    _train(dut, key, taken=True)
    settle(dut, ticks=2)
    assert dut.get_perf()["train_buf_enqueued"] == 1, dut.get_perf()
    _fill(dut, key, 0)
    settle(dut, ticks=6)
    perf = dut.get_perf()
    assert dut._state_counters[idx] == 1, (
        f"cell reads {dut._state_counters[idx]}: 0 is the stale composed value "
        "landing on top of the repair, 1 is the fold — the fill's 0 with the queued "
        "taken step on top. This is the case where the occurrence was already "
        "waiting, so the fill cannot simply be ordered before it"
    )
    assert perf["train_buf_residual"] == 0, perf


@pytest.mark.parametrize("engine", ENGINES)
def test_a_shared_port_refuses_a_fill_and_a_predict_read_in_one_cycle(engine):
    """The limit ruling 2 does not remove, named rather than discovered later.

    "Read-first in every class" (§7.1) and "a fill is never droppable" (B2b) are both
    absolute, and on ONE port they cannot both hold. The composed model never reaches
    it — the BPU installs into L1, whose class is 2R1W — so this pin is a refusal to
    represent the case, in the same spirit as the starvation pin above: an assert that
    fires is better than a column a reader has to remember to check.
    """
    dut = build(engine, num_banks=1, port_class="1RW", entries=64, depth=4)
    key = window_keys(1)[0]
    batch(dut, [key])
    _fill(dut, key, 2)
    with pytest.raises(AssertionError, match="cannot obey both"):
        settle(dut, ticks=2)


@pytest.mark.parametrize("engine", ENGINES)
def test_the_fill_leg_reports_the_burst_the_port_law_has_no_answer_for(engine):
    """One retry, one bank, several cells: measured, not assumed.

    ADR-0050 D1/R3 settled exactly this question for the BTB fill by ruling it ONE
    window-wide write per bank, so a fill could never be "wider than" a buffer whose
    entries are whole windows. cPred's repair was ruled per MEMBER (B2b), and a
    member is a cell, so several members of one retried window can name the same
    bank in the same cycle — and the bank has one write port.

    Measured, both beds, same command modulo the bank knobs:
      `median --l2 2 --cpred-banks 1 --cpred-l2-banks 1` (1 bank):  `burst_peak = 3`
      `median --l2 2 --l1-sets 1 --l1-ways 1`          (16 banks): `burst_peak = 1`
    so at the shipped hash no retry ever asks one bank for two cells, and the law has
    nothing to decide — while at one bank it asks for three. THIS PIN DOES NOT SETTLE
    THAT CASE; it pins that the number exists and is reported, so the question is
    asked with a measurement in hand instead of by inspection. `cpred_fills ==
    sum(bank_installs)` is the accounting half of the same duty.
    """
    dut = build(engine, num_banks=1, port_class="2R1W", entries=64)
    keys = window_keys(3)
    if len({idx_of(dut, k) for k in keys}) != 3:
        pytest.skip("the three keys do not name three distinct cells here")
    for k in keys:
        _fill(dut, k, 1)
    settle(dut, ticks=2)
    perf = dut.get_perf()
    assert perf["cpred_fills"] == 3, perf
    assert perf["fill_burst_peak"] == 3, (
        f"{perf['fill_burst_peak']}: three cells of one bank in one cycle is the "
        "burst the port law is silent about, and the column exists precisely to "
        "report it — a reading of 1 here means the ledger is not being charged"
    )
    assert sum(perf["bank_installs"]) == perf["cpred_fills"], perf
    assert perf["port_writes"] == 0, (
        "a fill appeared in the TRAIN's write census; D5 keeps it out of "
        "`writes + law_skipped + skid_full == resolve_train - filtered` because a "
        "fill has no resolve behind it"
    )


@pytest.mark.parametrize("engine", ENGINES)
def test_one_install_is_reported_once_however_long_the_run_continues(engine):
    """A census accumulator is only a count if somebody empties it.

    This pin exists because the T7d change BROKE exactly this and the suite did not
    notice: the census fold's last statement is the line that clears
    `_pending_bank_installs[bank]`, and an edit that replaced that line instead of
    keeping it left one §3.9 install re-counted on every subsequent cycle — a four-tick
    probe read `cpred_fills = 3` for a single install. Every other pin in this file
    passes, because they assert on cells, ports and queue depths, all of which stayed
    right; only the fill's own census was quietly inflating, and the two engines
    disagreed about it while the composed configuration runs gshare alone.

    `cpred_fills == sum(bank_installs)` cannot catch this (both inflate together), so
    the check is the one an accumulator evades: hold the input constant and make time
    the variable.
    """
    dut = build(engine, num_banks=1, port_class="2R1W", entries=64)
    key = window_keys(1)[0]
    _fill(dut, key, 2)
    # Two ticks to SEE the install (the pass writes the working copy and the next edge
    # publishes it), then five more to prove nothing is still being counted. The first
    # version of this pin read after one tick and asserted 1, which failed on a correct
    # model: the census column had not reached `_state_*` yet.
    settle(dut, ticks=2)
    seen = dut.get_perf()["cpred_fills"]
    for _ in range(5):
        settle(dut, ticks=1)
    perf = dut.get_perf()
    assert seen == perf["cpred_fills"] == 1, (
        f"{seen} once the install was visible and {perf['cpred_fills']} five cycles "
        "later: the fill accumulator is being re-summed every cycle instead of being "
        "drained by the census fold that reads it"
    )
    assert perf["bank_installs"] == [1], perf
    assert perf["fill_burst_peak"] == 1, (
        f"burst peak {perf['fill_burst_peak']} from ONE install: the peak is a "
        "running max over cycles, so an accumulator that never drains makes it grow "
        "with the length of the run rather than with the width of a retry"
    )
