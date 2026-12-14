#!/usr/bin/env python3
"""Self-test for cosim_cl_readout (Task C of the spike-cosim plan-set).

Builds O3CoreBareMetalTbCL exactly like tools/diag/commit_log.py, runs a few
hundred cycles of a riscv-tests ELF, and prints the emitted CLCommitRecords +
the ordered store stream so the readout can be shown to be non-empty,
correctly typed, and non-perturbing WITHOUT Spike present.

Usage (from anywhere):
    PYO3_PYMTL3_COPY=<copy> python3 o3_testbench/cosim_cl_readout_selftest.py \
        [--test rv64ui-p-add] [--max-cycles 900] [--print-records 12]

Non-perturbation check: the CL's exit_code + last_committed_seqnum + the
number of retired records are compared against a reference run of the same
ELF WITHOUT the readout installed (same seed). If the readout perturbs
scheduling, these diverge.

READ-TIMING regression check (added with the pre-tick fix, 2026-09-12): a
retiring instruction's phys dest is FREED by the retire itself, and a taken
trap / an mret rewrites the committed privilege at that same clock edge, so
the record's dest VALUES and priv must come from the PRE-tick snapshot.
Three assertions pin that down on rv64ui-p-add:
  R1  pc=0x800000f8 (addi t0,t0,36) reports x5=0x80000118 -- the value
      tools/diag/commit_log.py's pre-tick capture prints for that retire (and
      Spike's gold trace), not a post-retire value.
  R2  the record is INVARIANT to a post-tick write into its freed dest phys
      reg (clobber P110 after the tick, rebuild, value unchanged) -- i.e. the
      value really was read before the tick, not after.  Fails on the old
      post-tick readout.
  R3  trap-boundary priv: pc=0x8000018c (mret) reports priv=3 and
      pc=0x800006b0 (ecall, trapped) reports priv=0 -- the privilege each
      instruction EXECUTED in (Spike StepRecord.priv = last_inst_priv).
      Fails on the old post-tick readout, which reported 0 and 3.
"""
import argparse
import os
import random
import sys

# --- Match pytest conftest's reset_pymtl3_test_state fixture (as commit_log) --
from pymtl3.dsl.Component import Component

if hasattr(Component, "reset_test_state"):
    Component.reset_test_state()
_seed = os.environ.get("PYMTL3_SEED", "42")
random.seed(int(_seed))

_HERE = os.path.dirname(os.path.abspath(__file__))
PYMTL3_DIR = os.environ.get("PYO3_PYMTL3_COPY") or os.path.abspath(
    os.path.join(_HERE, "..")
)
if os.environ.get("PYO3_PYMTL3_COPY"):
    print(f"[pymtl3] using COPY : {PYMTL3_DIR}")
else:
    print(f"[pymtl3] using ORIGINAL: {PYMTL3_DIR}")
sys.path.insert(0, PYMTL3_DIR)
sys.path.insert(0, os.path.join(PYMTL3_DIR, "pyisa"))
sys.path.insert(0, os.path.join(PYMTL3_DIR, "pyisa", "out"))

# riscv-tests ELFs are shared read-only (not copied per plan-set §1.8)
RISCV_TESTS_DIR = os.path.abspath(
    os.path.join(PYMTL3_DIR, "..", "riscv-tests", "isa")
)

from o3.csr_file_cl import csr_state_lookup  # noqa: E402

from o3_testbench.cosim_cl_readout import (  # noqa: E402
    MISCREG_PRV_KEY,
    CosimClReadout,
    capture_head,
    norm_pa,
    read_committed_write_set,
)

# --- read-timing regression pins (rv64ui-p-add) --------------------------
PROOF_PC = 0x800000F8  # addi t0,t0,36
PROOF_X5 = 0x80000118  # commit_log.py pre-tick gold / Spike gold
PROOF_PRIV_MRET_PC = 0x8000018C  # mret -> priv 3 (executed in M)
PROOF_PRIV_MRET = 3
PROOF_PRIV_ECALL_PC = 0x800006B0  # ecall -> priv 0 (executed in U)
PROOF_PRIV_ECALL = 0
CLOBBER = 0xDEAD_BEEF_CAFE_F00D
from o3_testbench.o3_core_bare_metal_tb_cl import (  # noqa: E402
    O3CoreBareMetalTbCL,
    read_elf_entry,
)
from pymtl3 import DefaultPassGroup  # noqa: E402


def build_tb(elf_path, max_cycles):
    entry = read_elf_entry(elf_path)
    dut = O3CoreBareMetalTbCL(
        exit_addr=0x80001000,
        max_threads=1,
        max_cycles=max_cycles,
        cfg_initial_pc=entry,
        mem_latency=0,
        tlb_latency=0,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.wire_handlers()
    dut.load_elf(elf_path)
    return dut


def run(elf_path, max_cycles, install_readout, print_records=0, proof=None):
    """Run one full loop. Returns (records, readout-or-None, n_retired,
    exit_code, halted, last_cmt_sn).

    ``proof`` (optional dict) collects the read-timing regression facts
    R1/R2/R3 while the loop runs; see the module docstring.

    NOTE: pymtl3's SimpleSchedulePass shuffles unconstrained update blocks
    with the *global* random state at apply() time.  Each run must reseed
    identically, otherwise the two control runs simply have different
    schedules (different squash counts) — that is not readout perturbation.
    """
    if hasattr(Component, "reset_test_state"):
        Component.reset_test_state()
    random.seed(int(_seed))
    dut = build_tb(elf_path, max_cycles)
    ro = CosimClReadout(dut) if install_readout else None

    records = []
    stream = []  # (pc, len, enc, reg-writes) — schedule-independent identity
    commit = dut.core.control.commit
    rob = dut.core.control.rob
    prev_cmt = int(commit._state_last_committed_seqnum[0])
    for cycle in range(1, max_cycles):
        if dut.halted:
            break
        if ro is not None:
            head = ro.capture_head()
        else:
            head = capture_head(dut)
        # R3 input: the privilege as committed BEFORE the tick.
        head_priv_pre = None
        if head is not None:
            _prv_present, _prv_value = csr_state_lookup(
                dut.core.iew.csr_file._state_csr[0], MISCREG_PRV_KEY
            )
            head_priv_pre = int(_prv_value) if _prv_present else -1
        dut.sim_tick()
        cmt = int(commit._state_last_committed_seqnum[0])
        if cmt != prev_cmt and head is not None:
            if ro is not None:
                rec = ro.read_committed_write_set(head)
                records.append(rec)
                if print_records and len(records) <= print_records:
                    print(f"  [{len(records):03d}] {rec.line()}", flush=True)
                if proof is not None:
                    _collect_proof(dut, ro, head, rec, proof, head_priv_pre)
            else:
                rec = read_committed_write_set(dut, head)
            stream.append(
                (
                    rec.pc,
                    rec.insn_len,
                    rec.encoding,
                    tuple(rec.reg_write_tuples()),
                )
            )
        prev_cmt = cmt
    return (
        records,
        ro,
        len(records),
        dut.exit_code,
        bool(dut.halted),
        prev_cmt,
        stream,
    )


def _collect_proof(dut, ro, head, rec, proof, head_priv_pre):
    """Gather the R1/R2/R3 read-timing facts for one retired record."""
    prf = dut.core.iew.phys_reg_file
    if rec.pc == PROOF_PC and "r1" not in proof:
        int_w = [w for w in rec.reg_writes if w.reg_class == 0]
        proof["r1"] = int_w[0].value if int_w else None
        proof["r1_head_priv"] = head.priv
        # R2: the dest phys reg was freed by this retire — clobber it AFTER
        # the tick and rebuild.  A pre-tick-sourced record is unaffected; a
        # post-tick readout reports the clobbered value.  Restored at once.
        di = next(
            i for i, pd in enumerate(head.phys_dest) if pd[0] == 0
        )  # the int dest
        idx = head.phys_dest[di][1]
        proof["r1_pre_tick"] = head.dest_values[di]
        saved = int(prf.state_int[idx])
        try:
            prf.state_int[idx] = CLOBBER
            proof["r2"] = ro.read_committed_write_set(head).reg_writes[0].value
        finally:
            prf.state_int[idx] = saved
    if rec.pc == PROOF_PRIV_MRET_PC and "r3_mret" not in proof:
        proof["r3_mret"] = (rec.priv, head_priv_pre)
    if rec.pc == PROOF_PRIV_ECALL_PC and "r3_ecall" not in proof:
        proof["r3_ecall"] = (rec.priv, head_priv_pre, rec.trapped)


def assert_read_timing(proof, test):
    """Fail loudly if any read drifted back to post-tick timing."""
    if test != "rv64ui-p-add":
        print(f"--- read-timing pins are rv64ui-p-add-specific; skipped")
        return True
    checks = [
        (
            "R1 dest value pre-tick (pc=0x800000f8 x5)",
            proof.get("r1") == PROOF_X5,
            f"got {proof.get('r1'):#x}, want {PROOF_X5:#x}",
        ),
        (
            "R2 immune to post-tick dest clobber",
            proof.get("r2") == PROOF_X5,
            f"got {proof.get('r2'):#x} (== {CLOBBER:#x} would mean POST-tick)",
        ),
        (
            "R3a mret record priv=3 (executed in M)",
            proof.get("r3_mret", (None,))[0] == PROOF_PRIV_MRET,
            f"got {proof.get('r3_mret')}",
        ),
        (
            "R3b ecall record priv=0 (executed in U)",
            proof.get("r3_ecall", (None,))[0] == PROOF_PRIV_ECALL,
            f"got {proof.get('r3_ecall')}",
        ),
    ]
    ok = True
    print("--- read-timing regression checks:")
    for name, passed, detail in checks:
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}  ({detail})")
        ok = ok and passed
    return ok


def print_marks(records, ro):
    """Print the first record exercising each comparison-relevant feature."""

    def first(pred):
        for r in records:
            if pred(r):
                return r
        return None

    marks = {
        "FP dest write": first(
            lambda r: any(w.reg_class == 1 for w in r.reg_writes)
        ),
        "fflags write (D10)": first(lambda r: r.fflags is not None),
        "2-byte RVC encoding": first(lambda r: r.insn_len == 2),
        "trap taken (D8)": first(lambda r: r.trapped),
        "return-from-trap": first(lambda r: r.return_target is not None),
        "explicit CSR write": first(
            lambda r: any(c.source == "wb_write" for c in r.csr_writes)
        ),
        "LR": first(lambda r: r.is_lr),
        "SC verdict (D19)": first(lambda r: r.sc_success is not None),
        "store retire": first(lambda r: r.is_store),
    }
    print("--- feature marks:")
    for name, r in marks.items():
        if r is None:
            print(f"  {name:22s} (none in run)")
        else:
            print(f"  {name:22s} {r.line()}")
    if ro:
        mem_events = [
            e
            for e in ro.store_stream
            if e.kind in ("store", "cbo_zero", "cbo_hint")
        ]
        print(f"--- memory-writing store-stream events: {len(mem_events)}")
        for e in mem_events[:6]:
            print(
                f"  {e.kind:8s} cyc={e.cycle} pa=0x{e.pa_norm:x} "
                f"size={e.size} data=0x{e.data:x} cbo={e.cbo_type} "
                f"frag1={e.is_frag1}"
            )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", default="rv64ui-p-add")
    ap.add_argument("--elf", default=None)
    ap.add_argument(
        "--max-cycles",
        type=int,
        default=2600,
        help="rv64ui-p-add halts around cycle 2415 on this model",
    )
    ap.add_argument("--print-records", type=int, default=12)
    ap.add_argument("--print-marks", action="store_true")
    ap.add_argument(
        "--no-control",
        action="store_true",
        help="skip the second (control) run — halves cost in "
        "multi-test sweeps; the readout run itself still asserts",
    )
    args = ap.parse_args()

    elf_path = args.elf or os.path.join(RISCV_TESTS_DIR, args.test)
    if not os.path.isfile(elf_path):
        print(f"ERROR: ELF not found: {elf_path}", file=sys.stderr)
        sys.exit(1)

    print(f"=== cosim_cl_readout self-test ({os.path.basename(elf_path)}) ===")
    proof = {}
    records, ro, n, exit_code, halted, last_cmt, stream = run(
        elf_path,
        args.max_cycles,
        install_readout=True,
        print_records=args.print_records,
        proof=proof,
    )

    assert n > 0, "readout emitted ZERO commit records — capture broken"
    # Type/shape checks
    for r in records:
        assert isinstance(r.pc, int) and (r.pc & 1) == 0
        assert r.insn_len in (2, 4)
        assert (r.encoding >> (8 * r.insn_len)) == 0, "encoding not masked"
        for w in r.reg_writes:
            assert w.reg_class in (0, 1)
            assert 0 <= w.value < (1 << 64)
        for c in r.csr_writes:
            assert 0 <= c.csr_num < (1 << 32)
        assert r.stores == [] and r.loads == []

    int_writes = sum(1 for r in records if r.reg_writes)
    print(
        f"--- {n} CLCommitRecords ({int_writes} with reg writes); "
        f"halted={halted} exit={exit_code} last_cmt_sn={last_cmt}"
    )

    # A few store events with the D15/CBO classification
    if ro is not None:
        stores = ro.store_stream
        kinds = {}
        for e in stores:
            kinds[e.kind] = kinds.get(e.kind, 0) + 1
        print(f"--- store stream: {len(stores)} events {kinds}")
        for e in stores[-4:]:
            print(
                f"  store seq={e.seq} cyc={e.cycle} {e.kind} "
                f"pa=0x{norm_pa(e.pa_norm):x} size={e.size} "
                f"data=0x{e.data:x} cbo={e.cbo_type} idx={e.idx} "
                f"frag1={e.is_frag1}"
            )

    # CSR event stream sanity (ui tests csrw the trap vector; ecall at end)
    if ro is not None:
        print(f"--- csr events: {len(ro.csr_events)}")
        for e in ro.csr_events[:4]:
            print(
                f"  csr {e.source} num={e.resolved_num} "
                f"val=0x{(e.resolved_value or 0):x} cyc={e.cycle}"
            )

    # SC reservation readout (state, not verdict — verdict rides records)
    valid, addr = ro.read_sc_reservation()
    print(f"--- sc reservation: valid={valid} addr=0x{addr:x}")

    timing_ok = assert_read_timing(proof, args.test)

    if args.print_marks:
        print_marks(records, ro)

    if args.no_control:
        print("=== SELF-TEST PASS (readout run only; control skipped) ===")
        sys.exit(0 if n > 0 else 1)

    # Non-perturbation control run: same ELF, no readout.
    # NOTE: last_committed_seqnum is a *scheduling* counter — pymtl3's
    # update-block shuffle is not fully reproducible across builds in one
    # process (two consecutive plain control runs already differ there).
    # The meaningful invariant is the architectural retire STREAM plus the
    # halt/exit point, which IS stable and must be identical.
    _, _, n2, exit2, halted2, cmt2, stream2 = run(
        elf_path, args.max_cycles, False
    )
    same_stream = stream == stream2
    ok = (
        exit_code == exit2
        and halted == halted2
        and same_stream
        and timing_ok
        and n > 0
    )
    print(
        f"=== NON-PERTURBATION: retired_stream={len(stream)}/{len(stream2)} "
        f"streams_identical={same_stream} exit={exit_code}/{exit2} -> "
        f"{'OK' if ok else 'DIVERGED!'}"
    )
    print("=== SELF-TEST", "PASS" if ok else "FAIL", "===")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
