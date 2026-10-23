"""L9b — `O3CoreCL` running on the v2 frontend (`FrontendV2`).

Spec reference: plan `docs/superpowers/plans/2026-09-20-plan-v2-tdd.md` §9 (L9),
ADR-0047, FTQ_Fetch_Decode_CL_v2_Delta_Spec.md.

User ruling (2026-09-20): *"simply replace the old model with the v2 model, no
back compat is needed."*  This file is the **first assembly of the v2 frontend
inside the real core**, and the milestone is a real ELF reaching
`exit_code == 1` on it.

What this file covers (each watched fail first):

  1. `O3CoreCL` builds `FrontendV2` (the composed BAC v2 + BPU v2 + FTQ + Fetch
     + Decode) and the core still elaborates with the *same* external surface
     the Testbench drives;
  2. `rv64ui-p-add` reaches `exit_code == 1` through the v2 core — the first
     ELF ever executed on the v2 frontend;
  3. the nack-chain → BPU ordering holds under a `PYMTL3_SCHED_PERM_SEED`
     sweep (obstacle 1's original hang appeared on perm seed 1);
  4. downstream sanity: the same ELF still retires instructions and commits
     stores.

Obstacle 1 (the v1-only `up_bpu_comb` constraint anchor)
--------------------------------------------------------
v1's core carried five `U(<iq>.up_fu_nack) < U(frontend.bac.bpu.up_bpu_comb)`
edges.  `BPredUnitV2CL` has no `up_bpu_comb`: its blocks are `up_process`
(`@update_once`) and `up_commit` (`@update_ff`), and BAC v2's `up_tick` issues
the BPU requests (including `squash_req`) from inside its own body.  The v2
carrier of that same-cycle responsibility is therefore **`up_process`** — the
block that consumes the same-cycle-buffered squash/update/train requests via
its own `M(<callee>) < U(up_process)` edges (`bpred_unit_v2_cl.py:1359-1362`).
`TestNackChainOrdering` is what proves the re-point bites.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

# Ensure conftest is loaded for the real-pymtl3 + `o3` shadow-package bootstrap.
import conftest  # noqa: F401
from conftest import make_testbench  # noqa: E402
from o3_testbench.o3_core_bare_metal_tb_cl import (  # noqa: E402
    O3CoreBareMetalTbCL,
    run_elf,
)

# ---------------------------------------------------------------------------
# riscv-tests layout (mirrors test_riscv_tests_isa.py)
# ---------------------------------------------------------------------------

_PYO3_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..")
)
ISA_DIR = os.environ.get(
    "RISCV_TESTS_ISA_DIR",
    os.path.join(_PYO3_DIR, "..", "riscv-tests", "isa"),
)
EXIT_ADDR = 0x80001000
DEFAULT_MAX_CYCLES = 200_000

# F-42 makes the v2 core STALL, so a 200 000-cycle run is not a "slow test" —
# it is ~7 minutes of a livelock, per test, with nothing learned after the
# first ~2 000 cycles (the core's last commit lands at #386 / ~2 000 cycles and
# `bacPC` then never moves).  These tests are `xfail(strict=True)`, so they are
# EXPECTED to fail today; the cap only decides how long a known-red test takes.
# 12 000 cycles is >5x the stall onset and settles in ~30 s.
STALL_PROBE_CYCLES = 12_000


def _elf(name):
    p = os.path.join(ISA_DIR, name)
    if not os.path.isfile(p):
        pytest.skip(f"riscv-tests ELF '{name}' not found under {ISA_DIR}")
    return p


def _frontend_is_v2():
    """True iff `O3CoreCL` builds `FrontendV2` (not the v1 `FrontendCL`).

    Cheap (construct + elaborate, no reset), and it is the difference between
    "the v2 frontend ran an ELF" and "the v1 frontend ran an ELF" — the whole
    point of this layer.
    """
    from o3.frontend_cl import FrontendV2

    return isinstance(make_testbench().core.frontend, FrontendV2)


# ---------------------------------------------------------------------------
# 1. The core builds the v2 frontend and still elaborates
# ---------------------------------------------------------------------------


class TestCoreBuildsV2Frontend:
    """`O3CoreCL` composes `FrontendV2` — the first real assembly."""

    def test_core_frontend_is_frontend_v2(self):
        """RED (first run): `O3CoreCL` still builds `FrontendCL`, so the
        composed core has none of the v2 children.  Import the v2 frontend
        and assert the built core's frontend IS one."""
        from o3.frontend_cl import FrontendV2

        dut = make_testbench()
        assert isinstance(dut.core.frontend, FrontendV2), (
            "O3CoreCL must build FrontendV2 (the v2 BAC/BPU/FTQ composition); "
            f"got {type(dut.core.frontend).__name__}"
        )

    def test_core_frontend_carries_the_v2_blocks(self):
        """The composed children really are the v2 blocks."""
        from o3.bac_v2_cl import BACV2
        from o3.bpred_unit_v2_cl import BPredUnitV2CL

        dut = make_testbench()
        fe = dut.core.frontend
        assert isinstance(fe.bac, BACV2)
        assert isinstance(fe.bac.bpu, BPredUnitV2CL)
        # Hierarchy shape is the same as v1's (`s.bac.bpu` / `s.bac.ftq`), so
        # the core's and the testbench's `core.frontend.*` paths resolve.
        assert hasattr(fe.bac, "ftq")

    @pytest.mark.xfail(
        strict=True,
        reason="L9b ACCEPTANCE SCAFFOLD — the v2 core schedules now (F-41 fixed: `FrontendV2` no longer carries the `M(decode_bpu_correction_sink) < M(backward_ctrl)` edge, so the same-cycle loop `M(sink) < M(backward_ctrl) < U(decode.up_dispatch) < M(decode_bpu_correction) = M(sink)` has no leg 2 -- the sink itself stays, and `bac_backward_ctrl` is now an alias of the merging `backward_ctrl` CalleeIfcCL), but `rv64ui-p-add` STALLS at 384 commits: see F-42 in docs/status.md and docs/reviews/review_2026-09-19-adr47-v2-bac-bpu-specs.md. ROOT CAUSE: `BPredUnitV2CL` never sets `ftq_is_branch=1` (`req.records[i].valid` is False for every BTB v2 window read), so Fetch's mark (1) `end_of_bb = is_exit and ftq_is_branch` never fires, the head hist row is never released, and `predict_ft` returns the permanent `hist_full` TRUE-backpressure flag — a livelock in BAC's P2 retry. Removing this marker needs F-42 fixed in `btb_v2_cl.py`/`bpred_unit_v2_cl.py`, NOT an assertion change.",
    )
    def test_v2_core_exposes_the_testbench_surface(self):
        """The v2 core elaborates AND keeps the surface the Testbench drives.

        `make_testbench()` replaces the method of `dut.core.icache_req`,
        `lsq_dtlb_req`, the D-Cache ports, `cpu_trap`, `wb_fault`,
        `tlbi_inv`/`snoop_inv`, and calls `dut.core.get_pc`.  A v2 frontend that
        renamed or dropped one of those aliases would only fail later, inside a
        5-minute ELF run — so assert them directly here.
        """
        from o3.frontend_cl import FrontendV2

        dut = make_testbench()
        core = dut.core
        assert isinstance(
            core.frontend, FrontendV2
        ), f"core.frontend is {type(core.frontend).__name__}, not FrontendV2"
        for name in (
            "icache_req",
            "icache_resp",
            "decode_to_rename",
            "backward_ctrl",
            "lsq_dtlb_req",
            "dtlb_resp",
            "lsq_dcache_load_pa_req",
            "lsq_dcache_store_pa_req",
            "lsq_dcache_load_resp",
            "lsq_dcache_store_resp",
            "lsq_dcache_va_probe_req",
            "lsq_dcache_va_probe_pa",
            "dcache_va_probe_resp",
            "cpu_trap",
            "wb_fault",
            "tlbi_inv",
            "snoop_inv",
            "interrupt_in",
            "get_pc",
        ):
            assert hasattr(core, name), (
                f"O3CoreCL lost the external port/method `{name}` after the "
                f"v2 frontend swap — the Testbench drives it"
            )
        # The two frontend sub-blocks the core's constraint set names must
        # exist on the v2 frontend as well.
        assert hasattr(core.frontend.fetch, "up_dispatch")
        assert hasattr(core.frontend.decode, "up_dispatch")


# ---------------------------------------------------------------------------
# 2. A real ELF on the v2 core — the milestone
# ---------------------------------------------------------------------------


class TestElfOnV2Core:
    """`rv64ui-p-add` end-to-end through the v2 frontend."""

    def test_rv64ui_p_add_passes_on_v2(self):
        from o3.frontend_cl import FrontendV2

        elf = _elf("rv64ui-p-add")
        try:
            exit_code = run_elf(
                elf, exit_addr=EXIT_ADDR, max_cycles=DEFAULT_MAX_CYCLES
            )
        except TimeoutError as e:
            pytest.fail(
                f"rv64ui-p-add TIMEOUT after {DEFAULT_MAX_CYCLES} cycles on "
                f"the v2 frontend — pipeline stall. {e}"
            )
        assert exit_code == 1, (
            f"rv64ui-p-add on the v2 frontend: tohost={exit_code} "
            f"(expected 1 = PASS; >1 = failing TESTNUM)"
        )
        # Guard against a vacuous pass on the v1 frontend: this test is the
        # FIRST ELF ever run on the v2 frontend, so a green result that came
        # from `FrontendCL` would be a false milestone.
        assert (
            _frontend_is_v2()
        ), "rv64ui-p-add passed, but `O3CoreCL` is not built on `FrontendV2`"

    def test_v2_core_commits_instructions_and_retires_stores(self):
        """Downstream sanity: the ELF's work actually reached Commit.

        A core that "passes" by never executing anything would be caught here —
        `rv64ui-p-add` must commit at least one store (the `write_tohost`) and
        record a non-zero retire count.
        """
        elf = _elf("rv64ui-p-add")
        from o3_testbench.o3_core_bare_metal_tb_cl import read_elf_entry
        from pymtl3 import DefaultPassGroup

        entry = read_elf_entry(elf)
        dut = O3CoreBareMetalTbCL(
            exit_addr=EXIT_ADDR, max_threads=1, cfg_initial_pc=entry
        )
        dut.apply(DefaultPassGroup())
        dut.sim_reset()
        dut.wire_handlers()
        dut.load_elf(elf)
        cycles = 0
        while not dut.halted and cycles < STALL_PROBE_CYCLES:
            dut.sim_tick()
            cycles += 1
        assert dut.halted, (
            f"v2 core never halted within {STALL_PROBE_CYCLES} cycles. "
            f"F-42 signature (see docs/status.md): "
            f"predicted_ft="
            f"{getattr(dut.core.frontend.bac.bpu, '_state_predicted_ft', -1)}, "
            f"hist_head="
            f"{dut.core.frontend.bac.bpu.hist_buf._state_head}, "
            f"hist_free_head="
            f"{dut.core.frontend.bac.bpu.hist_buf.free_head}, "
            f"bacPC=0x{dut.core.frontend.bac._state_bacPC[0]:x}"
        )
        assert _frontend_is_v2(), "the run did not use the v2 frontend"
        perf = dut.get_perf_counters()
        assert perf["store_committed"] >= 1, (
            f"no store committed on the v2 frontend — the ELF's tohost write "
            f"never reached Commit.  {perf}"
        )


# ---------------------------------------------------------------------------
# 2b. ADR-0052 D15: the fetch-target pairing is a COUNTED law
# ---------------------------------------------------------------------------

_PAIRING_PERF: dict = {}


def _pairing_perf():
    """`rv64ui-p-add` to halt, then every D15 counter at once (cached).

    The run is the cost here, so the four pins share one board instead of each
    paying for it.
    """
    if not _PAIRING_PERF:
        from o3_testbench.o3_core_bare_metal_tb_cl import read_elf_entry
        from pymtl3 import DefaultPassGroup

        elf = _elf("rv64ui-p-add")
        entry = read_elf_entry(elf)
        dut = O3CoreBareMetalTbCL(
            exit_addr=EXIT_ADDR, max_threads=1, cfg_initial_pc=entry
        )
        dut.apply(DefaultPassGroup())
        dut.sim_reset()
        dut.wire_handlers()
        dut.load_elf(elf)
        cycles = 0
        while not dut.halted and cycles < STALL_PROBE_CYCLES:
            dut.sim_tick()
            cycles += 1
        assert dut.halted, f"rv64ui-p-add did not halt in {cycles} cycles"
        _PAIRING_PERF.update(dut.get_perf_counters())
    return _PAIRING_PERF


class TestFetchTargetPairingLaw:
    """Every fetch target the queue accepted is requested once, staged once and
    leaves once (ADR-0052 D13 ruling 3, D14 rule 3, D15).

    The three residuals are evaluated by the block that owns both of their terms,
    except `fill_pop_residual`, which only FrontEndCL can evaluate: D13 moved the
    pop to the fill, so Fetch's fill count and the FTQ's pop count are ONE act seen
    from two children.  Before this law existed, a broken pairing was only visible
    as a program that stopped halting, which localizes nothing; these are numbers a
    gate can require to be 0.
    """

    def test_every_queued_fetch_target_leaves_the_queue_exactly_once(self):
        perf = _pairing_perf()
        # Non-vacuity first: a run that never fills a stage satisfies every
        # residual at 0 without exercising the law at all.
        assert perf["ftq_inserts"] > 0 and perf["ab_fills"] > 0, perf
        assert perf["ftq_pairing_residual"] == 0, (
            "inserts - pops - cleared - live != 0: an entry left the queue with no "
            "pop and no clear (a skip), or the queue was popped past empty. "
            f"{ {k: v for k, v in perf.items() if k.startswith('ftq')} }"
        )
        assert perf["ftq_pops_dropped"] == 0, (
            "a pop reached the apply phase with no head: its fill freed nothing, so "
            "one target is now staged without ever having left the queue. "
            f"{perf['ftq_pops_dropped']}"
        )

    def test_every_claim_becomes_a_stage_or_is_destroyed_once(self):
        perf = _pairing_perf()
        assert perf["pdb_pairing_residual"] == 0, (
            "allocs - fills - discarded - live != 0: a prefetch entry was staged "
            "twice, freed without being staged, or leaked. "
            f"{ {k: v for k, v in perf.items() if k.startswith('pdb')} }"
        )

    def test_the_fill_is_the_only_pop(self):
        perf = _pairing_perf()
        assert perf["fill_pop_residual"] == 0, (
            "fills != pops + suppressed + dropped: D14 rule 3 makes the fill the "
            "queue's only pop, so any difference is a pop raised and lost between "
            "Fetch and the FTQ, or a pop the queue took on its own. "
            f"fills={perf['ab_fills']} pops={perf['ftq_pops']} "
            f"suppressed={perf['ftq_pops_suppressed']} "
            f"dropped={perf['ftq_pops_dropped']}"
        )

    def test_one_request_per_fetch_target_presented(self):
        """The foundation, on the port side (the user's 'prefetch keeps icache
        request 1:1 to the FTQ entries'): D15's handshake law raises the cursor
        advance, the allocation and the request together or not at all, so the
        three counts cannot differ — and if the cursor ever advances without a
        grant, or a target is passed over, this is the number that moves."""
        perf = _pairing_perf()
        assert (
            perf["peek_consumes"]
            == perf["pdb_allocs"]
            == perf["icache_requests"]
        ), (
            "the requester claimed without consuming, consumed without requesting, "
            f"or allocated without a request: consumes={perf['peek_consumes']} "
            f"allocs={perf['pdb_allocs']} "
            f"requests={perf['icache_requests']}"
        )

    def test_d14s_act_less_row_is_never_reached(self):
        """`AB0` valid and unused with the assembly standing on NOTHING it may
        assemble is the one row of D14's case table with no act, so the cycle stalls
        and only another event (a squash, which forces the slots empty) can rescue it.

        Under D13 that state was the deadlock on `median` and `memcpy`; D15's
        handshake law removes the skip that created it, and the old instrument was the
        `pc_below_stage` count — cycles whose PC sat BELOW the staged target's
        `start_pc`.

        Restated for ADR-0052 D16 step 2 / D17: that range judgement is deleted with
        the assembly PC, so the counter is gone too. The act-less row has one owner
        now, and it is a LAW rather than an accident: a thread whose synchronous fetch
        fault has sealed its assembly (`fetch_fault_seal_cycles`) has a valid, stamped
        `_AB0` and assembles nothing until the trap's squash arrives. On this program
        there is no fetch fault at all, so the same require-0 the old pin carried is
        exactly what this one requires — and it is the number that distinguishes a
        fault consequence from a park: measured, it reads 983 on `rv64ud-p-move` and
        886 on `rv64ui-p-ma_data`, which is precisely the count the deleted address arm
        produced on those programs, and 0 on every fault-free run.
        """
        perf = _pairing_perf()
        assert "fetch_fault_seal_cycles" in perf, (
            "the seal instrument is not exported, so this pin cannot tell a clean "
            f"stream from a park: {sorted(perf)}"
        )
        assert perf["fetch_fault_seal_cycles"] == 0, (
            "the walk spent cycles with a staged target it refused to assemble: D14's "
            "case table gives that state no act, so every one of those cycles was "
            "rescued by something outside the protocol. "
            f"{perf['fetch_fault_seal_cycles']}"
        )


# ---------------------------------------------------------------------------
# 3. Obstacle 1 — the nack-chain / BPU ordering under schedule variation
# ---------------------------------------------------------------------------


_SWEEP_SCENARIO = r"""
import os, sys
sys.path.insert(0, {tb_dir!r})
import conftest  # noqa: F401  (real pymtl3 + `o3` shadow package)
from o3_testbench.o3_core_bare_metal_tb_cl import O3CoreBareMetalTbCL, read_elf_entry
from pymtl3 import DefaultPassGroup

elf = {elf!r}
entry = read_elf_entry(elf)
dut = O3CoreBareMetalTbCL(exit_addr=0x80001000, max_threads=1,
                          cfg_initial_pc=entry)
dut.apply(DefaultPassGroup())
dut.sim_reset()
dut.wire_handlers()
dut.load_elf(elf)

# F-42 makes the v2 core STALL, so the sweep's cap is the stall-probe value
# (12 000, >5x the ~2 000-cycle stall onset) rather than 200 000: the sweep's
# job is to compare seeds against EACH OTHER, and a stalled run's observable is
# fixed long before 12 000 cycles.  A 200 000 cap would make each of the 5
# seeds a ~9-minute livelock.
CAP = 12000
cycles = 0
while not dut.halted and cycles < CAP:
    dut.sim_tick()
    cycles += 1

# The observable: did the run reach the exit store at all, and how many
# cycles of work did it take?  A hang (the obstacle-1 failure mode) shows as
# halted=0 with cycles == CAP; a schedule-dependent fetch walk shows as
# different cycle counts across seeds.
fe = dut.core.frontend
# The sweep is only meaningful on the v2 frontend — refuse to certify a v1
# run.  (RED: this is what fails before the core is re-pointed.)
from o3.frontend_cl import FrontendV2
assert isinstance(fe, FrontendV2), "core.frontend is %s" % type(fe).__name__
print("RESULT", "halted=%d" % int(dut.halted),
      "exit=%s" % dut.exit_code,
      "cycles=%d" % cycles,
      "predicted_ft=%d" % getattr(fe.bac.bpu, "_state_predicted_ft", -1),
      "alloc=%d" % getattr(fe.bac.bpu, "_state_alloc_total", -1))
"""


class TestNackChainOrdering:
    """Obstacle 1: the v1-only `up_bpu_comb` anchor, re-pointed at v2.

    The original hang was reproduced on `PYMTL3_SCHED_PERM_SEED=1` with a
    *working* v1 core whose constraint set named `up_bpu_comb`.  The v2
    replacement must hold on a sweep, not on one lucky order.
    """

    SEEDS = (0, 1, 2, 3, 7)

    def _run(self, seed):
        import subprocess

        tb_dir = os.path.dirname(os.path.abspath(__file__))
        code = _SWEEP_SCENARIO.format(tb_dir=tb_dir, elf=_elf("rv64ui-p-add"))
        # F-42 cost gate must NOT be on here: the sweep's whole point is to
        # exercise the v2 frontend, and under PYO3_V1_FRONTEND=1 the scenario's
        # own `assert isinstance(fe, FrontendV2)` would be the only failure --
        # a red test for the wrong reason.
        env = dict(os.environ, PYMTL3_SCHED_PERM_SEED=str(seed))
        env.pop("PYO3_V1_FRONTEND", None)
        out = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            env=env,
            cwd=tb_dir,
        )
        assert (
            out.returncode == 0
        ), f"seed {seed}: the v2 core crashed\n{out.stdout}\n{out.stderr}"
        line = next(
            ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")
        )
        return line[len("RESULT ") :].split()

    def test_elf_reaches_exit_on_every_schedule_seed(self):
        results = {seed: self._run(seed) for seed in self.SEEDS}
        bad = {
            s: r
            for s, r in results.items()
            if not r[0].endswith("=1")  # halted=1
        }
        assert not bad, (
            "the v2 core failed to reach the exit store on some "
            f"PYMTL3_SCHED_PERM_SEED (obstacle 1's hang returning): {bad}"
        )

    def test_no_seed_stalls_the_frontend(self):
        """Exactly the failure signature the old comment describes: the BPU
        update-walk FSM stalls the frontend forever.  A stalled run shows a
        halted=0 result and a cycle count pinned at the cap."""
        results = {seed: self._run(seed) for seed in self.SEEDS}
        for seed, fields in results.items():
            halted = int(fields[0].split("=")[1])
            assert halted == 1, (
                f"seed {seed}: the frontend stalled (halted=0) — the BPU "
                f"update-walk FSM never drained.  Fields: {fields}"
            )

    def test_the_sweep_actually_executed_the_frontend(self):
        """Self-check: a sweep whose runs never predicted a fetch target would
        compare nothing.  `rv64ui-p-add` must have formed FTs."""
        fields = self._run(self.SEEDS[0])
        predicted = int(dict(f.split("=") for f in fields)["predicted_ft"])
        assert predicted > 0, (
            f"the sweep's core never predicted an FT — the run proves "
            f"nothing.  Fields: {fields}"
        )
