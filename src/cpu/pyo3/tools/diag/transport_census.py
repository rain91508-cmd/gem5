#!/usr/bin/env python3
"""Run one ELF and dump the 2A.4' transport census — the acceptance instrument
for the L1/L2 transport (plan 2026-09-28-plan-2a-l1-l2-transport.md, stage T4).

Why this exists rather than a block test: every T1/T2a pin drives the BPU or BAC
directly, so none of them can show that the transport is EXERCISED by a real
program. An L2-on run that silently fell back to the one-cycle path would pass
every suite. This prints the counters that distinguish the two.

Usage:
  python3 tools/diag/transport_census.py rv64ui-p-add --l2 1
  python3 tools/diag/transport_census.py rv64ui-p-bge --l2 1 --max-cycles 20000

When the PyMTL3 model tree cannot be imported (e.g. the `pymtl3` package
is not installed in this environment), the census degrades gracefully: it
prints a clean UNAVAILABLE message and exits 2 instead of dying on an
import traceback. The census itself cannot run without the model — there
is no partial result to report — so "graceful" means a diagnosable
message, not a traceback and not a silent zero.
"""

import argparse
import os
import random
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
PYMTL3_DIR = os.environ.get("PYO3_PYMTL3_COPY") or os.path.abspath(
    os.path.join(_HERE, "..", "..", "pymtl3")
)
sys.path.insert(0, PYMTL3_DIR)
sys.path.insert(0, os.path.join(PYMTL3_DIR, "pyisa"))
sys.path.insert(0, os.path.join(PYMTL3_DIR, "pyisa", "out"))
RISCV_TESTS_DIR = os.path.abspath(
    os.path.join(_HERE, "..", "..", "riscv-tests", "isa")
)

try:
    from o3_testbench.o3_core_bare_metal_tb_cl import (  # noqa: E402
        O3CoreBareMetalTbCL,
        read_elf_entry,
    )
    from pymtl3 import DefaultPassGroup  # noqa: E402
    _MODEL_IMPORT_ERROR: Exception | None = None
except ImportError as exc:  # pragma: no cover - environment-dependent
    # The model tree is optional for IMPORTING this instrument: a missing
    # `pymtl3` (or a missing model module) must not turn the census into an
    # import-time traceback. main() reports it cleanly and exits 2.
    O3CoreBareMetalTbCL = None  # type: ignore[assignment]
    read_elf_entry = None  # type: ignore[assignment]
    DefaultPassGroup = None  # type: ignore[assignment]
    _MODEL_IMPORT_ERROR = exc

# The census fields, by owning block.  Names are `_state_*` because these are
# the @update_ff-committed values: what a cycle actually did, not what a
# pending buffer intends.
_BPU_FIELDS = (
    "accept_count",
    "finalize_count",
    "voided_count",
    "provisional_alloc",
    "alloc_total",
    "predict_refused",
    # T5: the L2 access path. Reported here so the armed acceptance numbers come
    # from the shared instrument rather than a one-off script.
    "l2_reads",
    "l2_hits",
    "fill_count",
    # ADR-0050 D5: the retired `l1_update_dropped` straddled two resources. These
    # are the two legs, one name per resource: the PORT leg is what §3.9's
    # `fill -> update` priority arbitrates (the number T7d/#56 sweeps), and the
    # QUEUE leg is the atomic dual install refused because a bank port was not
    # rdy() — counted once for the pair, recoverable per §1.6.1.
    "btb_l1_fill_port_lost",
    "btb_dual_install_queue_full",
    "l1_subset_violation",
    # T6: cPred-L2. `member_disagreements > 0` is the non-vacuity condition for
    # per-member vetting — at zero the second counter stage is dead weight.
    "member_disagreements",
    # The BTB-SHAPE difference, kept apart from the direction one by T6 on
    # purpose.  T7a's measurement makes it load-bearing: `retry_shape` is 2 on
    # `add` while `member_disagreements` is 0, so the shape retries this package
    # counts are new members arriving from L2, not counters disagreeing — and
    # that attribution is only readable if this number is printed.
    "l2_new_members",
    "cpred_l2_reads",
    # The RULING's two train-write numbers.  These read `_state_*` ATTRIBUTES,
    # not `get_perf()` keys, and the loop below prints nothing at all for a name
    # that has no attribute — so the two rows this file used to carry
    # (`cpred_train_l1`, `cpred_train_l2`) silently printed nothing from T6
    # onwards.  A census the instrument cannot find is worse than one that reads
    # zero, which is why the missing-name case is now reported below.
    "cpred_l1_train_writes",
    "cpred_l2_train_writes",
    "cpred_train_pair_skew",
    # ADR-0050 D6 (2A.8d): events whose write the filter withheld.  ONE count, not
    # one per table: the row carries the conjunction of both tables being saturated
    # in the direction the row takes, so a leg is never filtered alone and the pair
    # word above keeps its port-only meaning (2026-10-03 ruling on R2).
    "cpred_train_filtered",
    # ADR-0050 D5: `cpred_train_eligible` was proposed as a new denominator and
    # rejected — `resolve_train - cpred_train_filtered` is already that quantity,
    # and two names for one number is how a census starts lying. Each table then
    # accounts three legs that the old single `cpred_lN_update_dropped` merged:
    #   _train_writes       placed
    #   _train_law_skipped  refused by §3.8's one-write-per-cycle (a STATISTIC:
    #                       commitWidth is 8, so two resolves in one cycle is
    #                       ordinary traffic)
    #   _train_skid_full    refused by the arrival skid -- a counter has no
    #                       re-attempt, so this stays should-never-fire
    # per-table law: writes + law_skipped + skid_full == resolve_train - filtered
    "resolve_train",
    "cpred_l1_train_law_skipped",
    "cpred_l1_train_skid_full",
    "cpred_l2_train_law_skipped",
    "cpred_l2_train_skid_full",
    # T7a: §3.9's triple compare by reason.  The law is
    # `retry_total == retry_shape + retry_target <= triple_compared <=
    # finalize_count`, checked below rather than eyeballed.
    "triple_compared",
    "l2_abstain_fallback",
    "retry_shape",
    "retry_target",
    "retry_total",
    # 2A.6 T7b B2b: the retry's CONSEQUENCES, which is what turns `retry_total` from a
    # count of disagreements into a count of repairs.  Three laws, checked below:
    #   voided_count == void_squash + void_retry   (the kill set has two causes and a
    #                                              window is discarded by one of them)
    #   retry_total  <= void_retry                 (every retry kills its window at
    #                                              least, so a retry with no void under
    #                                              it is a veto that changed nothing)
    #   bac.retry_consumes == retry_total          (the pulse is one cycle wide and BAC
    #                                              reads it unconditionally, so these
    #                                              two are the same number or a retry
    #                                              was dropped on the floor)
    # `retry_fill_cpred >= retry_total` is the convergence argument in evidence form: a
    # retry that installed nothing re-derives the same provisional triple one cycle
    # later, and `median` at shipped capacity does this 495 times if the leg is missing.
    "void_squash",
    "void_retry",
    "retry_fill_btb",
    "retry_fill_cpred",
    # T7c: §6.1's FinalizeStall, and the level it is read from.  With the armed
    # `hist_full` reject retired, `predict_refused` says only "at the bound"; the
    # pools-short case now shows up HERE, so a run with `finalize_stall_cycles
    # == 0` has not exercised the retire at all and the retired leg would be a
    # dead arm with a green suite.
    "finalize_stalled",
    "finalize_stall_cycles",
)
_BAC_FIELDS = (
    "windows_in_flight",
    # T7c: the in-cycle face of `ready`, which IS `predict_ft.rdy()`.  Driver-side
    # sample below reads the level BETWEEN ticks and therefore misses every cycle
    # BAC actually held on it -- which is exactly how a dead arm can look alive,
    # so the model counts it.
    "ready_hold_cycles",
    # 2A.6 T7b B2b: BAC's half of the retry edge (§4.6's `Retry` row).  Compared
    # against the BPU's `retry_total` above, so a pulse that never reached the
    # consumer is a number and not a silent gap.  `retry_superseded` is the other
    # term: a squash or committed-PC reset in the SAME tick already restored the
    # lookahead to a better front, so the pulse is not acted on but it is not lost
    # either — `retry_total == retry_consumes + retry_superseded`.
    "retry_consumes",
    "retry_superseded",
)


def _set_ctor_default(fn, name, value):
    """Rebind one keyword default of a component's `construct`, in place."""
    code = fn.__code__
    names = code.co_varnames[: code.co_argcount]
    if name not in names:
        raise KeyError(f"{fn.__qualname__} has no parameter {name!r}")
    defaults = list(fn.__defaults__ or ())
    # `__defaults__` aligns with the LAST N parameters, not with the first.
    pos = names.index(name) - (code.co_argcount - len(defaults))
    if pos < 0 or pos >= len(defaults):
        raise KeyError(f"{name!r} is not a defaulted parameter")
    defaults[pos] = value
    fn.__defaults__ = tuple(defaults)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "test",
        nargs="?",
        default=None,
        help="riscv-tests name, e.g. rv64ui-p-add",
    )
    ap.add_argument(
        "--elf",
        default=None,
        help="explicit ELF path, for a workload outside riscv-tests/isa "
        "(riscv-tests/benchmarks/*.riscv). The -p- ISA tests are "
        "straight-line: 2A.8a's members-per-window histogram needs a real "
        "program before it can say anything about k>=2.",
    )
    ap.add_argument("--l2", type=int, default=None, help="predict latency")
    ap.add_argument("--max-cycles", type=int, default=20000)
    ap.add_argument("--seed", default=None, help="PYMTL3_SCHED_PERM_SEED")
    ap.add_argument(
        "--l1-sets",
        type=int,
        default=None,
        help="starve L1's BTB to N sets (experiment only; L2 stays "
        "multiplier x N, so a capacity miss becomes reachable)",
    )
    ap.add_argument(
        "--l1-ways",
        type=int,
        default=None,
        help="starve L1's BTB to N ways (L2 keeps its own `cfg_l2_ways`, so "
        "this is a one-sided capacity pressure, not a ratio change)",
    )
    ap.add_argument(
        "--l2-ways",
        type=int,
        default=None,
        help="set L2's BTB ways to N (L1 keeps its own `cfg_btb_ways`).  This is "
        "the knob the R11 residual case needs: whether `L1 ⊆ L2` is protected by "
        "geometry is a question about the RATIO of the two way counts, and "
        "`--l1-ways` alone cannot ask it.  NOTE: R11 made `ways(L2) >= "
        "ways(L1)` a CONSTRUCTION law (it raises), so the inverting beds that "
        "produced that finding (`--l1-ways 8 --l2-ways 4`) are now refused here "
        "rather than livelocking — pin the raise in "
        "test_bpu_v2_l2_config.py to re-measure it.",
    )
    ap.add_argument(
        "--btb-banks",
        type=int,
        default=None,
        help="BTB-L1 bank count (ADR-0050 D1). A bank owns whole SETS, so this "
        "is the number that says how many merged window writes L1 can place per "
        "cycle; `btb.total_port_defer_cycles()` is what it buys back. Default is "
        "1 -- the whole array in one bank -- so a run that does not pass this "
        "flag is measuring the bound, not the absence of one.",
    )
    ap.add_argument(
        "--btb-l2-banks",
        type=int,
        default=None,
        help="BTB-L2 bank count. Independent of L1's by R2: the two arrays cut "
        "different things, and a sweep that moves them together cannot tell "
        "which array's port a cycle difference came from.",
    )
    ap.add_argument(
        "--cpred-banks",
        type=int,
        default=None,
        help="cPred-L1 bank count (ADR-0050 D2). The bank field is the PC's 2-byte "
        "slot field, so this moves cells WITHIN banks and never a member between "
        "them: what it changes is index entropy (`log2(N) - b` bits to the hash) "
        "and how many of a k-member batch read one cycle can serve. Default 1.",
    )
    ap.add_argument(
        "--cpred-l2-banks",
        type=int,
        default=None,
        help="cPred-L2 bank count. Independent of L1's by R2, which is the whole "
        "reason the sweep has to move them separately: a cycle difference with both "
        "raised cannot be attributed to a level.",
    )
    ap.add_argument(
        "--cpred-train-buf",
        type=int,
        default=None,
        help="cPred-L1 per-bank train buffer depth (ADR-0050 D3/R3). Expected to "
        "read ZERO defers at any depth, because L1 is 2R1W: a write owns its port "
        "and the RMW read has two, so nothing can be starved by a prediction. The "
        "flag exists so that claim is MEASURABLE rather than asserted — a sweep "
        "that raises depth and moves nothing has shown the structure is dead code "
        "at this level, which is the result, not a null.",
    )
    ap.add_argument(
        "--cpred-l2-train-buf",
        type=int,
        default=None,
        help="cPred-L2 per-bank train buffer depth. This is the level where a "
        "deferred train really waits, so the columns to read together are "
        "train_buf_peak / requeued / residual: depth bounds the queue, and a "
        "residual that never empties is starvation rather than backlog. See the "
        "rate law in `train_buf_overflow`'s assert message: an occurrence costs "
        "its bank TWO port-cycles, so a bank needs two idle cycles per arrival.",
    )
    args = ap.parse_args()

    if _MODEL_IMPORT_ERROR is not None:
        # Graceful degradation: the census needs the PyMTL3 model tree, and
        # this environment does not provide it. Report that plainly (with
        # the import error for diagnosis) instead of a traceback, and do
        # not claim any census numbers.
        print(
            "[census] UNAVAILABLE: cannot import the PyMTL3 model tree "
            f"({_MODEL_IMPORT_ERROR}). The transport census requires the "
            "model to run; no census numbers are reported.",
            file=sys.stderr,
        )
        return 2
        os.environ["PYMTL3_SCHED_PERM_SEED"] = str(args.seed)
    # ADR-0050 #57: pymtl3's DEFAULT intra-cycle order is built from set/dict
    # iteration over block objects, so its iteration order varies across processes
    # and a cycle count is not reproducible — measured on rv64ui-p-add, 1 of 10
    # solo runs of the identical command landed in a 1873-cycle family against
    # 2456, with a byte-identical committed stream. Opt out with
    # PYMTL3_DETERMINISTIC_SCHED=0 when hunting the ordering itself.
    if os.environ.get("PYMTL3_DETERMINISTIC_SCHED", "1") != "0":
        os.environ["PYMTL3_DETERMINISTIC_SCHED"] = "1"
    random.seed(42)

    if args.btb_banks is not None or args.btb_l2_banks is not None:
        from o3.bpred_unit_v2_cl import BPredUnitV2CL

        if args.btb_banks is not None:
            _set_ctor_default(
                BPredUnitV2CL.construct, "cfg_btb_l1_num_banks", args.btb_banks
            )
        if args.btb_l2_banks is not None:
            _set_ctor_default(
                BPredUnitV2CL.construct,
                "cfg_btb_l2_num_banks",
                args.btb_l2_banks,
            )
        # ADR-0050 D1: a bank owns WHOLE SETS, so N banks is only meaningful when
        # the array has N sets to give them. The array asserts that itself; naming
        # it here is what makes a sweep row that died on the assert readable as a
        # geometry problem rather than a crash.
        print(
            f"[census] BTB banks: L1={args.btb_banks or 'default'} "
            f"L2={args.btb_l2_banks or 'default'}"
        )

    if args.cpred_banks is not None or args.cpred_l2_banks is not None:
        # PATCH LEVEL MATTERS, and this is the trap: `_set_ctor_default` rebinds a
        # DEFAULT, so it only reaches the model for a name nobody passes
        # explicitly. BAC owns the BPU and DOES pass both cPred bank counts
        # through from `params.py`, so patching `BPredUnitV2CL.construct` for them
        # would be inert — the first sweep row would read as "banking changes
        # nothing". The BTB bank counts are the opposite case: BAC does NOT pass
        # them, so `--btb-banks` above correctly patches the BPU. A knob's route is
        # a fact about the tree, not about the flag.
        from o3.bac_v2_cl import BACV2 as BACV2CL

        if args.cpred_banks is not None:
            _set_ctor_default(
                BACV2CL.construct, "cfg_cpred_num_banks", args.cpred_banks
            )
        if args.cpred_l2_banks is not None:
            _set_ctor_default(
                BACV2CL.construct,
                "cfg_cpred_l2_num_banks",
                args.cpred_l2_banks,
            )
        # ADR-0050 D3/R3: the train-buffer depths travel the SAME route as the
        # bank counts, because BAC passes both through to the BPU and from there to
        # the engines. Patching `BACV2CL.construct` is the only non-inert place —
        # the same reasoning as the note above about a knob's route being a fact
        # about the tree rather than about the flag.
        if args.cpred_train_buf is not None:
            _set_ctor_default(
                BACV2CL.construct,
                "cfg_cpred_train_buf_depth",
                args.cpred_train_buf,
            )
        if args.cpred_l2_train_buf is not None:
            _set_ctor_default(
                BACV2CL.construct,
                "cfg_cpred_l2_train_buf_depth",
                args.cpred_l2_train_buf,
            )
        # A counter bank is NOT a set partition: it takes the low `log2(b)` index
        # bits, which the hash would otherwise have used. So a sweep row that
        # improves `port_read_collisions` and worsens accuracy is the expected
        # shape of this knob, and the two numbers have to be read together.
        print(
            f"[census] cPred banks: L1={args.cpred_banks or 'default'} "
            f"L2={args.cpred_l2_banks or 'default'}"
            f"  train_buf: L1={args.cpred_train_buf or 'default'} "
            f"L2={args.cpred_l2_train_buf or 'default'}"
        )

    if (
        args.l1_sets is not None
        or args.l1_ways is not None
        or args.l2_ways is not None
    ):
        from o3.bpred_unit_v2_cl import BPredUnitV2CL

        if args.l1_sets is not None:
            _set_ctor_default(
                BPredUnitV2CL.construct, "cfg_btb_num_sets", args.l1_sets
            )
        if args.l1_ways is not None:
            _set_ctor_default(
                BPredUnitV2CL.construct, "cfg_btb_ways", args.l1_ways
            )
        if args.l2_ways is not None:
            _set_ctor_default(
                BPredUnitV2CL.construct, "cfg_l2_ways", args.l2_ways
            )
        # L2's SETS are `multiplier x L1`, so `--l1-sets` shrinks both and keeps
        # their RATIO; its WAYS are a separate knob, so `--l1-ways` starves L1
        # alone and `--l2-ways` moves the RATIO itself.  The ratio is the whole
        # question behind R11's residual case: `L1 ⊆ L2` is protected by geometry
        # only while L1's set is a superset of L2's AND holds no more ways than
        # L2 does, and only a bed that inverts the way counts can say whether
        # that protection is load-bearing or a story told about it.
        print(
            f"[census] BTB geometry: sets L1={args.l1_sets or 'default'} "
            f"ways L1={args.l1_ways or 'default'} "
            f"ways L2={args.l2_ways or 'default'}"
        )

    elf = (
        os.path.abspath(args.elf)
        if args.elf
        else os.path.join(RISCV_TESTS_DIR, args.test)
    )
    if not os.path.isfile(elf):
        print(f"ERROR: ELF not found: {elf}", file=sys.stderr)
        print(
            "[census] `--elf` takes an absolute or cwd-relative path, which is "
            "how riscv-tests/benchmarks/*.riscv reach this instrument: the ten "
            "`rv64ui-p-*` tests are straight-line and cannot form a k>=2 "
            "window, so the members-per-window histogram (2A.8a) needs a real "
            "workload to mean anything.",
            file=sys.stderr,
        )
        sys.exit(1)

    over = (
        {"cfg_l2_enable": True, "cfg_predict_latency": args.l2}
        if args.l2 is not None
        else {}
    )
    dut = O3CoreBareMetalTbCL(
        exit_addr=0x80001000,
        max_threads=1,
        max_cycles=args.max_cycles,
        cfg_initial_pc=read_elf_entry(elf),
        mem_latency=0,
        tlb_latency=0,
        **over,
    )
    dut.apply(DefaultPassGroup())
    if os.environ.get("DUMP_SCHED"):
        # The same fingerprint `pyo3_run_one.py` prints, so a run whose mode
        # is decided by block ORDER can be told apart from one whose mode is
        # decided by the model's own state.
        import hashlib

        # HOST-QUALIFIED, not bare `__name__`. SCHED_BISECT.md method A warns that
        # bare names are ambiguous in this model -- `up_fu_complete` exists on all
        # five IQ instances -- so two dumps matched by an ambiguous key can diff the
        # wrong block. The mode #42 hunts is a block-ORDER effect, where that
        # ambiguity would report two genuinely different schedules as identical.
        _hostmap = {}
        for _c in dut._dsl.all_components:
            for _b in getattr(_c._dsl, "upblks", set()):
                _hostmap[_b] = _c
            for _b in getattr(_c._dsl, "update_ff", set()):
                _hostmap[_b] = _c
        _names = [
            f"{_hostmap.get(_b, dut)._dsl.full_name}::"
            f"{getattr(_b, '__name__', None) or repr(_b)}"
            for _b in (getattr(dut._sched, "update_schedule", []) or [])
        ]
        print(
            "SCHEDHASH",
            hashlib.md5("|".join(_names).encode()).hexdigest()[:12],
            "nblk=",
            len(_names),
        )
        with open(os.environ["DUMP_SCHED"], "w") as f:
            f.write("\n".join(_names))
    dut.sim_reset()
    dut.wire_handlers()
    dut.load_elf(elf)

    def val(obj, name):
        """These censuses are per-tid lists in one block and scalars in
        another; return whichever it is without a try/except per site."""
        v = getattr(obj, name, None)
        if isinstance(v, list):
            return v[0] if v else None
        return v

    bpu = dut.core.frontend.bac.bpu
    bac = dut.core.frontend.bac
    # Peak in-flight is a driver-side observation, not model state: the bound
    # is enforced structurally by a one-deep skid, so the model has no overflow
    # counter to read, and the number that matters is whether a real program
    # ever asked for a second window.
    peak = 0
    ready_low = 0
    refused_cycles = 0
    cyc = 0
    while not dut.halted and cyc < args.max_cycles:
        dut.sim_tick()
        cyc += 1
        live = val(bac, "_state_windows_in_flight")
        if isinstance(live, int) and live > peak:
            peak = live
        # T7c's own non-vacuity count: §1.8's `ready` IS `predict_ft.rdy()`, read
        # here BETWEEN ticks (the value after a tick is the one BAC would have seen
        # issuing next).  A guard that never goes low is the `dec_bpu_btb_miss`
        # mistake in reverse — a real signal with no test behind it — so the
        # instrument counts the cycles it was low rather than trusting the suite.
        # It works against a control tree that has no census, which is how the
        # pre/post comparisons below were read without editing the model.
        if bpu._cfg_l2_enable and not bpu.predict_ft.rdy():
            ready_low += 1
        # Sampling the per-cycle PULSE after every tick turns it into the
        # cumulative count the model's own `predict_refused_cycles` reports --
        # and it works against a tree that has no such census, which is how the
        # pre-T7c control is measured without editing it.
        if isinstance(val(bpu, "_state_predict_refused"), int):
            refused_cycles += val(bpu, "_state_predict_refused")
        elif isinstance(val(bpu, "_state_predict_refused"), list):
            refused_cycles += sum(val(bpu, "_state_predict_refused"))

    print(f"=== transport census: {args.test or os.path.basename(elf)} ===")
    print(f"cfg_l2_enable      = {bpu._cfg_l2_enable}")
    print(f"cfg_predict_latency= {bpu._cfg_predict_latency}")
    print(f"inflight_bound     = {bpu._cfg_inflight_bound}")
    # The geometry a run ACTUALLY used.  `--l1-sets/--l1-ways` rewrite a
    # construct default, and a starvation experiment whose knob silently did not
    # land reads exactly like "capacity misses do not cause retries" — so the
    # numbers are printed, not assumed.
    print(
        f"btb L1             = {bpu.btb._cfg_num_sets} x "
        f"{bpu.btb._cfg_ways} ways"
    )
    if hasattr(bpu, "l2"):
        print(
            f"btb L2             = {bpu.l2._cfg_num_sets} x "
            f"{bpu.l2._cfg_ways} ways"
        )
    print(f"halted             = {dut.halted} cyc={cyc} exit={dut.exit_code}")
    # ADR-0050 D1: the per-bank write-port censuses live on the ARRAYS, because
    # the bound is the array's law and a mirror on the BPU would be a second
    # place for it to be wrong.  A deferred group is neither a drop nor a queue
    # refusal -- it is the port being busy -- and it is the only number that says
    # whether `num_banks` is buying throughput or costing cycles.
    # ADR-0050 D6, ENABLED (2A.8d): the filter's traffic is counted where the
    # decision is made.  2A.8c's two censuses lived on the TABLES because grading
    # the predict-time bit against the cell needed the cell -- the same RMW read
    # that D6 exists to avoid.  With the suppression on, that read does not happen,
    # so `sat_skip_correct` / `sat_skip_wrong` are gone from the tables and what
    # remains is the ONE count of events whose write was never issued.  One and not
    # two, because the row's bit is the conjunction over both provider tables
    # (2026-10-03 ruling on R2): a leg is never filtered alone, so there is no
    # filtered-skew quantity left to subtract before a write-port conflict can be
    # called real traffic -- `cpred_train_pair_skew` above stayed port-only.
    perf = bpu.get_perf()
    print(
        f"  cpred.train_filtered = {perf.get('cpred_train_filtered')}  "
        f"(events; writes: l1={perf.get('cpred_l1_train_writes')} "
        f"l2={perf.get('cpred_l2_train_writes')})"
    )
    # ADR-0050 D5: the three-leg accounting, printed then checked. The law is per
    # table:
    #     writes + law_skipped + skid_full == eligible
    # and its content is that an event cannot be booked as placed in one table and
    # simply absent from the other's ledger. `law_skipped` measures §3.8's one
    # write per cycle biting at the port; measured 0 on the densest workload we
    # have (`median`: 1104 events reaching a port), because the model emits at most
    # one resolve per cycle — the law is enforced upstream, so this leg is the
    # early-warning for a future wide resolve, not a routine count. `skid_full` is
    # the one that matters: a counter has no re-attempt, so an occurrence refused
    # by the arrival skid is gone, and a non-zero count here is an under-sizing,
    # not a statistic.
    reaching = perf["resolve_train"] - perf["cpred_train_filtered"]
    armed = bool(getattr(bpu, "_cfg_l2_enable", False))
    for tname, applies in (("l1", True), ("l2", armed)):
        if not applies:
            continue
        w = perf[f"cpred_{tname}_train_writes"]
        law = perf[f"cpred_{tname}_train_law_skipped"]
        skid = perf[f"cpred_{tname}_train_skid_full"]
        print(
            f"  cpred.{tname}: reaching={reaching} "
            f"(resolve_train={perf['resolve_train']} - "
            f"filtered={perf['cpred_train_filtered']}) writes={w} "
            f"law_skipped={law} skid_full={skid} (legs sum to {w + law + skid})"
        )
        assert w + law + skid == reaching, (
            f"cpred-{tname}: {w} writes + {law} law-skips + {skid} skid-fulls = "
            f"{w + law + skid} but {reaching} events reached a port — a training "
            "occurrence is neither placed nor accounted, which is the silent drop "
            "D5 exists to make impossible"
        )
        assert skid == 0, (
            f"cpred-{tname}: the arrival skid refused {skid} training write(s). A "
            "counter has no recovery path (ADR-0050 D5 row 3), so these "
            "occurrences are permanently lost and every downstream accuracy "
            "number in this run is measured on a predictor that was not trained"
        )
    if armed:
        skew = perf["cpred_train_pair_skew"]
        assert skew == 0, (
            f"cpred_train_pair_skew = {skew}: a resolve trained ONE table. The "
            "legs are attributed at the site (l1 law/skid="
            f"{perf['cpred_l1_train_law_skipped']}/"
            f"{perf['cpred_l1_train_skid_full']}, l2 law/skid="
            f"{perf['cpred_l2_train_law_skipped']}/"
            f"{perf['cpred_l2_train_skid_full']}), so a non-zero skew is the two "
            "tables disagreeing about a cycle's write budget — and a silently "
            "stale L1 makes every L1/L2 compare number in this census an artifact "
            "of the training rule rather than of prediction"
        )
    # The BTB pair, same discipline, one name per resource (D5).
    print(
        f"  btb: fill_port_lost={perf.get('btb_l1_fill_port_lost')} "
        f"(port: §3.9 fill -> update)  "
        f"dual_install_queue_full={perf.get('btb_dual_install_queue_full')} "
        "(queue: atomic pair refused, recoverable by §1.6.1 retry)"
    )
    # ADR-0050 D2: the counter table's OWN port census, read off the tables. Same
    # reason as the BTB banks above — "1R1W per bank" is the array's law, and the
    # requester's `cpred_l2_reads` counts requests issued, not banks addressed.
    # `reads == accesses + collisions` is asserted here rather than eyeballed: a
    # sweep row that does not reconcile is an instrument failure, not a result.
    for label, tab in (
        ("cpred", bpu.cpred),
        ("cpred_l2", getattr(bpu, "cpred_l2", None)),
    ):
        if tab is None:
            continue
        pp = tab.get_perf()
        # The reconciliation identity is PORT-CLASS dependent (ADR-0050 R10), and
        # getting this wrong is not a crash, it is two columns that silently mean
        # different things at the two levels:
        #   2R1W (L1) — the write port is its own facility, so a bank-cycle's ops
        #     are exactly its reads:  reads == served + over.
        #   1RW  (L2) — one port serves everything, so a train's WRITE is port
        #     traffic too:        ops (= reads + writes) == served + over.
        # Asserting the first form on the second class is the bug this run caught.
        demand = (
            pp["port_reads"] if pp["port_class"] == "2R1W" else pp["port_ops"]
        )
        assert demand == (
            pp["port_read_accesses"] + pp["port_read_collisions"]
        ), f"{label}: port census does not reconcile: {pp}"
        # The RMW term has to be printed, not folded silently into `reads`: it is
        # the part of a bank's read demand that comes from MAINTENANCE, and the
        # whole D2 argument is about how much a bank does before the predictor
        # asks for anything. Without it a row that rose only because trains got
        # counted reads like a program that suddenly became branch-dense.
        assert pp["port_rmw_reads"] <= pp["port_reads"], (
            f"{label}: {pp['port_rmw_reads']} RMW reads out of "
            f"{pp['port_reads']} total — the term cannot exceed its own sum"
        )
        print(
            f"  {label}: banks={pp['num_banks']} reads={pp['port_reads']} "
            f"(predict={pp['port_reads'] - pp['port_rmw_reads']} "
            f"rmw={pp['port_rmw_reads']}) "
            f"accesses={pp['port_read_accesses']} "
            f"collisions={pp['port_read_collisions']} "
            f"writes={pp['port_writes']} "
            f"wcoll={pp['port_write_collisions']} "
            f"rw={pp['port_rw_conflicts']} "
            f"train_defers={pp['port_train_defers']}"
        )
        # ADR-0050 D3: the queue's own columns, printed alongside rather than folded
        # into the line above because they answer a different question. `writes` is
        # DEMAND — what the banks were asked to write — and it is the term R9/R10's
        # `train_defers` arithmetic reads. `landed` is what reached a cell. Before D3
        # they were the same number, which is exactly why the census could report a
        # deferral while the array behaved as if the port were free.
        print(
            f"    train_buf: depth={pp['train_buf_depth']} "
            f"asked={pp['port_writes']} landed={pp['port_writes_landed']} "
            f"enqueued={pp['train_buf_enqueued']} "
            f"requeued={pp['train_buf_requeued']} "
            f"drained={pp['train_buf_drained']} "
            f"peak={pp['train_buf_peak']} "
            f"residual={pp['train_buf_residual']} "
            f"overflow={pp['train_buf_overflow']} "
            f"bypass_hits={pp['bypass_hits']}"
        )
        # 2A.6 T7d: the FILL leg, printed apart for the same reason the queue's
        # columns are — it answers a different question, and the two numbers that
        # already exist cannot answer it. `cells` is what a retry installed,
        # `bank_max` is the busiest single bank over the whole run, and
        # `burst_peak` is the one B2b left unasked: how many cells ONE retry asked
        # of ONE bank in ONE cycle. ADR-0050 D1/R3 settled that question for the BTB
        # fill by ruling it ONE window-wide write per bank; a cPred retry issues one
        # request per member, so if this reads > 1 the same question is live here and
        # the answer cannot be borrowed.
        assert pp["cpred_fills"] == sum(pp["bank_installs"]), (
            f"{label}: {pp['cpred_fills']} cells reported but the per-bank vector "
            f"sums to {sum(pp['bank_installs'])} — the fill is counted twice or "
            "not at the bank it wrote"
        )
        # T7d ruling 2: the deferral law is per WRITER, so a 2R1W bank parks an
        # occurrence too when a §3.9 fill took its write port.
        print(
            f"    fill: cells={pp['cpred_fills']} "
            f"bank_max={max(pp['bank_installs'])} "
            f"burst_peak={pp['fill_burst_peak']} "
            f"collisions={pp['fill_train_collisions']} "
            f"(composed={pp['fill_train_composed']} "
            f"deferred={pp['fill_train_deferred']})"
        )
        # The aggregate is only an aggregate if the parts add up. B2b charged
        # `fill_train_collisions` at the bank-cycle, which could not distinguish the
        # two fates an occurrence can have against a fill, so the identity below is
        # the check that the vocabulary now means what §7.1 says it means.
        assert pp["fill_train_collisions"] == (
            pp["fill_train_composed"] + pp["fill_train_deferred"]
        ), (
            f"{label}: {pp['fill_train_collisions']} collisions reported as "
            f"{pp['fill_train_composed']} composed + "
            f"{pp['fill_train_deferred']} deferred = "
            f"{pp['fill_train_composed'] + pp['fill_train_deferred']} — the "
            "aggregate and its outcomes are counting different events"
        )
        # Conservation. Every write asked for either landed or is still queued, so
        # the two columns and the residual close. This is the assertion that
        # separates the three failures that look identical from the outside: a
        # dropped update, a queue that deadlocks, and a census that stopped counting.
        assert (
            pp["port_writes"]
            == pp["port_writes_landed"] + pp["train_buf_residual"]
        ), (
            f"{label}: {pp['port_writes']} writes asked for, "
            f"{pp['port_writes_landed']} landed, "
            f"{pp['train_buf_residual']} still queued — the books do not close, so "
            "an occurrence was neither written nor retained"
        )
        # A run reported at halt must have drained. A non-zero residual here is not a
        # dropped update (the conservation above would have caught that) but a queue
        # that never got its port — starvation, which the rate law in the engine's
        # overflow message describes and `requeued > 0` would predict.
        assert pp["train_buf_residual"] == 0, (
            f"{label}: {pp['train_buf_residual']} occurrence(s) still queued at "
            "the end of the run — the census is reporting a deferral that never "
            "settled, so its `landed` column is not comparable with another row"
        )
        assert pp["train_buf_overflow"] == 0, (
            f"{label}: train_buf_overflow is non-zero, which means the engine's "
            "assert should have fired first — the census counted a full buffer it "
            "did not refuse"
        )
        # R1's bypass is load-bearing, not decorative: a run that deferred trains
        # and never merged one into a read has a queue nothing can see.
        # 2A.6 T7d narrowed this to the deferral it was written about. The license
        # for depth > 1 is the SHARED-PORT case: an occurrence waits there because a
        # prediction holds the only port, it can wait several cycles, and the
        # predictor is reading that bank during exactly those cycles — so a zero here
        # means the bypass really is unreachable. A FILL-parked occurrence on a 2R1W
        # bank is a different mechanism: the step is composed on the cycle it is
        # refused and handed over on the next, so the window a read could land in is
        # one cycle wide and the measured run (L1 at `--cpred-banks 1`: enqueued 3,
        # bypass_hits 0) is a short park, not an invisible one. Report it, do not
        # assert it: an assert here would be a claim that every cell an update waited
        # on was also a cell somebody predicted on.
        if pp["train_buf_enqueued"] > 0 and pp["port_train_defers"] > 0:
            assert pp["bypass_hits"] > 0, (
                f"{label}: {pp['train_buf_enqueued']} occurrence(s) were parked "
                "behind a prediction and no read ever answered from the queue — "
                "R1's bypass is unreachable, so depth > 1 is unlicensed and every "
                "one of those parked updates was invisible to the predictor"
            )
        if pp["train_buf_enqueued"] > 0 and pp["port_train_defers"] == 0:
            print(
                f"    bypass on a fill-parked park: enqueued="
                f"{pp['train_buf_enqueued']} hits={pp['bypass_hits']} — reported, "
                "not asserted (a 2R1W handover is one cycle wide; see the note "
                "above the shared-port assert)"
            )
        print(f"    bank_reads = {pp['bank_reads']}")
    for label, arr in (("btb", bpu.btb), ("btb.l2", getattr(bpu, "l2", None))):
        if arr is None:
            continue
        # #52: a defer is a fact about ONE bank's port, so the array reports the
        # sum and the per-bank vector.  The vector is what a bank sweep (#49) has
        # to read: a total can fall while one bank stays saturated, and a total
        # alone cannot tell that apart from traffic simply not arriving.
        print(
            f"  {label}.cfg_num_banks = {arr._cfg_num_banks}  "
            f"install_port_defer_cycles = {arr.total_port_defer_cycles()}  "
            f"fill_port_defer_cycles = {arr.total_fill_port_defer_cycles()}  "
            # #76 ruling: the cost of "a way hit never destroys its own window" is
            # the window it destroyed INSTEAD.  This is the column that says the new
            # branch is exercised, so the subset assert above is a measurement and
            # not an empty set.
            f"way_hit_evictions = {arr.total_way_hit_evictions()}  "
            f"per_bank_install_defers = "
            f"{[bank._state_port_defer_cycles for bank in arr.banks]}"
        )
    missing = []
    for name in _BPU_FIELDS:
        for prefix in ("_state_", "_next_"):
            if hasattr(bpu, prefix + name):
                print(f"  bpu.{prefix}{name} = {val(bpu, prefix + name)}")
                break
        else:
            missing.append(name)
    for name in _BAC_FIELDS:
        for prefix in ("_state_", "_next_"):
            if hasattr(bac, prefix + name):
                print(f"  bac.{prefix}{name} = {val(bac, prefix + name)}")
                break
        else:
            missing.append(f"bac.{name}")
    if missing:
        # A name this file cannot find is not a zero, it is an unreported number:
        # two T6 rows read exactly this way silently for a whole package.  The
        # instrument's own contract is "loud", so it fails the verdict below.
        print(f"  MISSING ATTRIBUTES (not zeros): {missing}")
    # 2A.8a: the conditional-members-per-window distribution.  ADR-0050 D2's
    # bank count is the one design number sized on `k`, and until this run
    # `k >= 2` had never been produced by any locally-runnable ELF (task #38).
    # Reported with its two identities checked, because a histogram nobody can
    # tie back to a census is a new way to be silently wrong.
    if hasattr(bpu, "_state_ft_k_hist"):
        hist = list(bpu._state_ft_k_hist)
        nz = {i: h for i, h in enumerate(hist) if h}
        kmax = max(nz) if nz else 0
        k2plus = sum(hist[2:])
        pred_ft = val(bpu, "_state_predicted_ft")
        mm = val(bpu, "_state_multimember_ft")
        print(f"  k histogram (members/window) = {nz}  kmax={kmax}")
        print(
            f"  CHECK hist_sum({sum(hist)})==predicted_ft({pred_ft})="
            f"{sum(hist) == pred_ft}  "
            f"CHECK hist[2:]({k2plus})==multimember_ft({mm})={k2plus == mm}"
        )
    else:
        print("  MISSING ATTRIBUTES (not zeros): ['ft_k_hist']")
    print(f"  peak windows_in_flight = {peak}")
    fin = bpu.finalized_record(0) if hasattr(bpu, "finalized_record") else None
    print(f"  finalized_record(0) live now = {fin is not None}")

    acc = val(bpu, "_state_accept_count")
    fin_n = val(bpu, "_state_finalize_count")
    # 2A.6 #33: the over-bound witness, now that dark marks one accept per
    # accepted predict (it used to write a flag, which cannot exceed the bound).
    # §7.1 states `maxFTPerCycle` as an ASSERTED value, so a run that leans on it
    # is an instrument failure, not a result: report it in both configurations.
    multift = val(bpu, "_state_accept_multift")
    print(
        f"  accept_count = {acc}  finalize_count = {fin_n}  "
        f"(unit: accepted predicts; maxFTPerCycle="
        f"{getattr(bpu, '_cfg_max_ft_per_cycle', '-')})  "
        f"accept_multift = {multift}"
    )
    assert multift == 0, (
        f"{multift} cycle(s) accepted more predicts than maxFTPerCycle — the "
        "in-flight bound arithmetic was leaning on S18 instead of proving itself, "
        "and every accept-derived column in this census is measured on a run the "
        "model was not supposed to be able to produce"
    )
    void_n = val(bpu, "_state_voided_count")
    live = val(bpu, "_state_inflight_occupancy")
    prov = val(bpu, "_state_provisional_alloc")
    alloc = val(bpu, "_state_alloc_total")
    if bpu._cfg_l2_enable:
        # RULING 2: §3.9's kill set voids in-flight windows on a squash, so
        # `accept == finalize` was never the law. It held at bound 1 only
        # because the ring is empty at every cycle boundary there.
        # `live` closes the third term: a window accepted before the halt that
        # neither finalized nor was voided is residue, not a leak — measured
        # across add/bge/sw the shortfall was exactly 1 every time, which is
        # one window in the ring when the machine stopped, not a lost window.
        conserved = acc == fin_n + void_n + live
        cmp_n = val(bpu, "_state_triple_compared")
        if cmp_n is None:
            print("  (no triple-compare census in this tree: pre-T7a control)")
        stall_n = val(bpu, "_state_finalize_stalled")
        stall_cy = val(bpu, "_state_finalize_stall_cycles")
        # None-safe: a tree older than T7a simply has no such census, and the
        # `MISSING ATTRIBUTES` line above is the honest report of that -- it must
        # not crash the run, because the pre-T7a tree is exactly the control this
        # instrument is used to compare against.
        shape = val(bpu, "_state_retry_shape") or 0
        tgt = val(bpu, "_state_retry_target") or 0
        tot = val(bpu, "_state_retry_total") or 0
        # T7a's own law, amended by B2b, amended again by 2A.7e: a finalize that
        # COMPARIES either emits or retries, and a finalize that does not compare
        # (L2 abstained) emits. So
        #   `triple_compared + l2_abstain_fallback == finalize_count + retry_total`.
        # Reading B2b's form after the abstention arm went live would call every
        # abstained window a lost finalize; reading the pre-B2b form would have called
        # every retry one. None-safe: a control tree without the abstain census simply
        # abstains zero.
        ab_n = val(bpu, "_state_l2_abstain_fallback") or 0
        compared_ok = (
            cmp_n + ab_n == fin_n + tot and tot == shape + tgt and tot <= cmp_n
        )
        # 2A.6 T7b B2b: the retry's consequences. None-safe for the same reason
        # the compare above is — an older tree has no such census and the
        # `MISSING ATTRIBUTES` line reports that honestly rather than crashing.
        vsq = val(bpu, "_state_void_squash")
        vrt = val(bpu, "_state_void_retry")
        rfb = val(bpu, "_state_retry_fill_btb")
        RFC = val(bpu, "_state_retry_fill_cpred")
        rcv = val(bac, "_state_retry_consumes")
        rsp = val(bac, "_state_retry_superseded")
        retry_ok = True
        if None not in (vsq, vrt):
            # The kill set's two causes sum to the old column, and every retry kills
            # at least the window it vetoes.
            retry_ok = void_n == vsq + vrt and vrt >= tot
        if None not in (rcv, rsp):
            # Every pulse the BPU raised reached BAC, acted on or explained by a
            # same-tick committed-PC reset. A pulse in neither column is a retry that
            # no consumer ever saw.
            retry_ok = retry_ok and (rcv + rsp == tot)
        if RFC is not None:
            # A retry that repaired nothing is a re-do: it re-enters stage 1, reads
            # the same cells and reaches the same disagreement. `>=` not `==` because
            # one retry installs up to k members.
            retry_ok = retry_ok and (RFC >= tot)
        hard = prov == 0 and peak <= bpu._cfg_inflight_bound and not missing
        print(
            f"VERDICT(l2-on): exercised={acc > 0} accept==finalize+voided"
            f"+live={conserved} ({acc}={fin_n}+{void_n}+{live}) "
            f"provisional_alloc==0={prov == 0} peak({peak})<=bound("
            f"{bpu._cfg_inflight_bound})="
            f"{peak <= bpu._cfg_inflight_bound} alloc_total={alloc} "
            f"triple_compared({cmp_n})+abstain({ab_n})"
            f"==finalize({fin_n})+retry({tot})"
            # Print the SAME predicate the verdict is scored on. This line used to
            # carry the pre-2A.7e expression while `compared_ok` carried the new one,
            # so a passing run printed `...=False -> PASS`: the label and the gate
            # disagreed, and the printed False was the lie, not the gate.
            f"={compared_ok} "
            f"retry({tot})==shape({shape})+target({tgt})="
            f"{tot == shape + tgt} "
            f"void({void_n})==squash({vsq})+retry({vrt})"
            f"={void_n == (vsq or 0) + (vrt or 0)} "
            f"retry_consumed({rcv})+superseded({rsp})==raised({tot})"
            f"={(rcv + rsp) == tot if None not in (rcv, rsp) else True} "
            f"fills(btb={rfb} cpred={RFC})>=retry({tot})"
            f"={RFC >= tot if RFC is not None else True} -> "
            f"{'PASS' if conserved and compared_ok and retry_ok and hard else 'FAIL'}"
        )
        # T7c's own non-vacuity line, kept apart from the safety verdict for the
        # same reason the DEPTH CHECK is: a port or a stall that never happens is
        # not a correctness failure, it is a FAILED EXPERIMENT, and the plan's
        # whole `dec_bpu_btb_miss` lesson is that a green suite cannot tell.
        ready_hold = val(bac, "_state_ready_hold_cycles")
        live_ok = bool(ready_low) or bool(stall_cy) or bool(ready_hold)
        live_msg = (
            "exercised"
            if live_ok
            else "DEAD ARMS: neither the ready port nor the stall was taken"
        )
        print(
            f"LIVE CHECK: ready_hold_cycles(BAC)={ready_hold} "
            f"ready_low_cycles(driver sample)={ready_low} "
            f"finalize_stall_cycles={stall_cy} "
            f"predict_refused_pulse={val(bpu, '_state_predict_refused')} "
            f"refused_cycles(driver sum)={refused_cycles} "
            f"bpu_status(last)="
            f"{bpu.bpu_status(0) if hasattr(bpu, 'bpu_status') else '-'} "
            f"-> {live_msg}"
        )
        # Reported apart from the safety law on purpose: a ring that never
        # filled means the configured depth was never exercised, which is a
        # failed experiment, not a working predictor.
        print(
            f"DEPTH CHECK: peak==bound -> "
            f"{peak == bpu._cfg_inflight_bound}"
        )
    else:
        # 2A.6 #33 CLOSED: `accept_count` and `finalize_count` are now marked at
        # ONE post-refusal site per accepted predict here, and per accepted window
        # under the transport — the SAME unit, so the dark run is a like-for-like
        # control for the armed one (add: 1028 dark vs 1057 armed, both "accepted
        # predicts"). Before this the dark pair was marked at the ANB allocation as
        # a FLAG, which counted "cycles with >= 1 allocation" (66 on add), missed a
        # branch-less accepted predict entirely, and collapsed two allocations in
        # one cycle into one. `accept == finalize` is then a real law of the
        # one-cycle configuration rather than an artifact of two counters sharing
        # one site: accept and finalize ARE the same call when there is no
        # transport. What else makes a run "dark" is that nothing is ever
        # outstanding or killed: the ring never holds a window, the kill set never
        # fires, and the triple is never compared because there is no separate
        # finalize to compare at.
        dark = (
            void_n == 0
            and live == 0
            and peak == 0
            and acc == fin_n
            and val(bpu, "_state_retry_total") == 0
            and val(bpu, "_state_triple_compared") == 0
            and not missing
        )
        print(
            "VERDICT(l2-off): the transport must be dark — voided==0, live==0, "
            f"peak==0, accept==finalize ({acc}=={fin_n}, same unit as armed), "
            f"refused_cycles={refused_cycles}, no triple compared "
            f"({val(bpu, '_state_triple_compared')}) -> "
            f"{'PASS' if dark else 'FAIL'}"
        )

    # A should-never-fire assert must not be the reason a run says NOTHING.  This
    # one sat above the whole report, so a bed that violated it — an L2 with fewer
    # ways than L1, say — aborted before `retry_total`, `accept_count` or the
    # per-array cost columns printed, which is exactly the evidence the failure
    # needs to be diagnosable.  Report first, then fail the gate.
    assert perf.get("l1_subset_violation", 0) == 0, (
        "l1_subset_violation fired: L1 carries a record L2 does not.  L2 is the "
        "authority (§3.9), and the retry's fill leg runs ONLY when L2's window is "
        "non-empty, so there is no repair for this shape and the veto re-forms on "
        "every finalize of that window.  ADR-0050 R11 removed the write-law route "
        "in; the geometry condition `ways(L1) <= ways(L2)` is what keeps the "
        "whole-window route out."
    )


if __name__ == "__main__":
    sys.exit(main())
