# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** All completed-task
> narratives (cl_checker fv-strict sweep, R_VAR/R14b/R17 cleanups, the
> rv64ui-p-add nondeterminism + main-cluster constraint fix, sub-agent copy
> feasibility, the 2026-07-29 IQ-seqnum/SRE work, the seed-31 resolution, and
> the **2026-08-02 Round-1 multi-test debug sweep**) now live there in
> reverse-chronological order. This file is a live status board: Current Focus
> + Test Status + Open Issues + active Diverge-from-Spec entries only.

---

Last updated: 2026-08-03 (session: **DEFECT D RESOLVED. Root cause: W-ext
ISA `compute()` methods missing `sext(..., 32)` sign-extension. The .isa
source for RI-format W-ext instructions (addiw, slliw, srliw, sraiw,
roriw) used `Rd_sw`/`Rs1_uw` patterns that the generator only
sign-extends in `execute()`, NOT in `compute()`. The RR-format sraw/rorw/
rolw also lacked explicit `sext()`. Fix: changed all W-ext RI-format
instructions in `decoder.isa` to use `Rd = sext(..., 32)`, and added
`& 0xFFFFFFFF` masking for srliw/roriw/rorw/rolw where `Rs1_uw` was not
auto-masked. Regenerated `isa_header.py` via `gen_riscv.py`. All 10
previously-failing tests now PASS (add/addi/addiw/sub/subw/sllw/srlw/
sraw/lw + slliw/srliw). Validated across PYMTL3_SCHED_PERM_SEED 0-9
(40/40 PASS). beq TIMEOUT remains (separate DEFECT C issue). No
regressions.**)

Prior: 2026-08-03 (isa-regen follow-up. jal confirmed FUNCTIONAL,
lbu/or do NOT reproduce. Canonical `isa_header.py` replaced with
fresh-generated file. DELETED stale legacy `util/pyisa/out/`.)

## Current Focus

**2026-08-03 DEFECT D RESOLVED.** The "RR-op bypass race" was actually a
W-ext ISA `compute()` sign-extension bug, not a model-side bypass race.
The fresh `isa_header.py` correctly applied `signed_word(Rd & 0xFFFFFFFF)`
in `execute()` for `addiw` (via the `Rd_sw` + `int32_t` .isa pattern), but
the generator did NOT propagate this to `compute()` - `compute()` returned
`Rd & 0xFFFFFFFF` (zero-extended). Additionally, `slliw`/`srliw`/`sraiw`
lacked `sext(..., 32)` entirely in the .isa source, and `srliw`/`roriw`/
`rorw`/`rolw` used `Rs1_uw` without masking to 32 bits before shift/rotate.
Fix applied to `pymtl3/pyisa/riscv/isa/decoder.isa` (source), then
regenerated `pymtl3/pyisa/out/riscv/isa_header.py` via `gen_riscv.py`.
All changes are in the .isa source and generated output, NOT hand-edited
on the generated file.

**Open threads (pick one):**
- **DEFECT A (rv64ui-p-sh FAIL):** pre-existing; prime suspect
  `mem_iq_cl.py` `paired_idx` STA->STD wakeup propagation (linked 1182/1185,
  reset 351, propagated 1243/1342/1428). Missed/mis-paired wakeup is the
  leading hypothesis. Both fixes (iq age-order sort, rename trap-squash) are
  **MERGED to canonical** 2026-08-02; neither causes DEFECT A (cleared via
  sh-debug2's `sa-shbase-pymtl3` ablation). Doc:
  `docs/reviews/defect_a_store_head_deadlock.md`.
- **DEFECT B (rv64ui-p-sd test-21):** causal link retracted; ticket at
  `docs/reviews/sw-trap-semantics-residual.md` §8.

## Test Status

Run tests in SEPARATE Python processes (or with the `reset_pymtl3_test_state`
fixture) - sharing one process causes state leakage and spurious failures.
Use `run_all_rv64ui_p.sh` (spawns a subprocess per test).

### DEFECT D resolution run (2026-08-03, canonical, default schedule)

All previously-failing W-ext tests now PASS after fixing `sext(..., 32)` in
`compute()` methods:

| Test | Status | Cycles | Notes |
|------|--------|--------|-------|
| rv64ui-p-add | PASS | 2015 | was FAIL exit=15 |
| rv64ui-p-addi | PASS | 1143 | was FAIL exit=15 |
| rv64ui-p-addiw | PASS | 1137 | was FAIL exit=11 |
| rv64ui-p-sub | PASS | 1999 | was FAIL exit=17 |
| rv64ui-p-subw | PASS | 1991 | was FAIL exit=17 |
| rv64ui-p-sllw | PASS | 2135 | was FAIL exit=29 |
| rv64ui-p-srlw | PASS | 2147 | was FAIL exit=93 |
| rv64ui-p-sraw | PASS | 2159 | was FAIL exit=25 |
| rv64ui-p-slliw | PASS | 1199 | was FAIL exit=13 (known W-shift bug) |
| rv64ui-p-srliw | PASS | 1217 | was FAIL exit=7 (known W-shift bug) |
| rv64ui-p-lw | PASS | 1225 | was FAIL exit=7 |
| rv64ui-p-beq | TIMEOUT | 5000 | still TIMEOUT (DEFECT C, separate issue) |

Seed validation (PYMTL3_SCHED_PERM_SEED 0-9, 40/40 PASS):
- add: 10/10 PASS (~1978-2015 cyc)
- addi: 10/10 PASS (~1106-1143 cyc)
- sub: 10/10 PASS (~1962-1999 cyc)
- sraw: 10/10 PASS (~2122-2159 cyc)

No regressions: sltiu, sltu, and, or, xor, lbu, jal, jalr, lb, lh, ld,
auipc all PASS.

### Round-1 measured baselines (2026-08-02, max-cycles=20000 unless noted)

**rv64ui-p-sw** (canonical = unmodified o3; patched = `sa-sw-pymtl3` rename fix):
- canonical: **7/12 TIMEOUT + 5/12 FAIL (exit=7 @565cy)** - NOT 12/12 TIMEOUT.
- patched: 11/12 FAIL (wrong tohost @699cy) + 1/12 TIMEOUT (seed 5, hard livelock).
- Net hang removal = **6/12** (seeds 0,3,6,7,9,10). Seeds 1,2,4,8,11 never hung
  on canonical (patch changes their exit=7@565cy -> wrong tohost @699cy).
- **sw rename fix (ADR 0005 trap-squash checkpoint) MERGED to canonical
  `pymtl3/o3/rename_cl.py` 2026-08-02** (from `sa-sw-pymtl3`/`sa-comb-pymtl3`).
  Still PARTIAL for sw (6/12), so not a standalone sw fix; tracked in
  `docs/reviews/sw-trap-semantics-residual.md`.

**rv64ui-p-sh:** FAIL, wrong PC (DEFECT A).

**rv64ui-p-sd:** DEFECT B - 2 observed facts (sn=1911 & sn=1915 both wrote dest
labelled 227; store sn=1912 wrong base 0x2468ad vs 0x80002040), causal link
retracted; blocked-on-instrumentation (§8 ticket).

**rv64ui-p-lb:** partial livelock (FE stall ~1 instr/cy), HOLD.

**rv64ui-p-jal (2026-08-03 bisection):** schedule-sensitive TIMEOUT on
`PYMTL3_SCHED_PERM_SEED` 3, 6, 7, 9 (canonical); passes 0,1,2,4,5,8. Proven
FUNCTIONAL, not a missing-constraint bug - minimal `U<U` sets per seed each
fix their target seed while breaking passing seeds (seed 0 breaks under all
three). Stalls at PC 0x800001e8 (BEQ) in a redirect/commit loop after the
`fence.i` at 0x800001e4. See DEFECT C below and
`docs/reviews/jal-sched-bisect-finding.md`. **lbu / or do NOT reproduce** (21
seeds each, all PASS on canonical and fresh isa); their `sa-*-pymtl3`
constraint patches are speculative and unmerged.

**rv64ui-p-add seed-31 deadlock:** RESOLVED 2026-08-01 (ROB `squash_seq`
Phase-3 walk fix). See session_log.md 2026-08-01 entry.

### Older full-suite snapshot (2026-07-29, for reference only - superseded)

The 2026-07-29 full rv64ui-p run (PASS 38 / FAIL 4 / TIMEOUT 4) is archived in
session_log.md context; treat the round-1 baselines above as authoritative for
store-path tests. Branch/load/arith tests are stable PASS.

### Block-level unit tests (verified 2026-07-30, +ROB 2026-08-01)

| Block | Tests | Notes |
|-------|-------|-------|
| FUPool | 51/51 PASS | incl. ADR0033 squash tests |
| FTQ | 82/82 PASS | |
| Rename | 34/34 PASS | |
| Dispatch | 26/26 PASS | |
| IQ | 132/132 PASS | incl. adr0033 + ADR 0034 SRE |
| IEW | 111/111 PASS | |
| RenameMap | 27/27 PASS | |
| LQCore | 116/116 PASS | R14b `next_lq` refactor |
| SQStore | 111/116 PASS | 5 pre-existing `forward_query` failures |
| LSQParent | 265/265 PASS | |
| ROB | 59/59 PASS | +`squash_seq` Phase-3 walk fix (2026-08-01) |

Constraint checker (all 0 violations): PendingVarCheckPass, R14b, R17.

## Diverge from Spec

Code changes that DIVERGE from the block specs or ADRs. Verified 2026-07-30.

### ADR 0033 §1 - IQ slot recycling spec gap (D1)

`producer_mask` (active filter) + `producer_seqnums` (assertion checker) in
`int_iq_cl.py` / `mem_iq_cl.py`. Verification (2026-07-29): disabling the
filter still yields 8/8 PASS + zero SEQNUM_MISMATCH -> `consumer_mask` clearing
invariant holds. Store failures are NOT from IQ wakeup (separate root cause,
see DEFECT A/B).

### LSQ spec §3.10 - strictly-ordered load (D2)

`lq_core_cl.py:1599-1611` polls instead of rescheduling. Spec says
clear+reissue. Keeps `eff_addr_valid=True` (visible to CAMs).

### SQStore spec §3.8 - broadcast per-cycle bound (D3)

`sq_store_cl.py:1037-1100` caps broadcasts to `cfg_load_ports` per cycle. Spec
iterates unbounded. Hardware-realistic; semantics unchanged.

## Open Issues / TODOs

### HIGH - DEFECT B instrumentation (rv64ui-p-sd), text-only ticket, needs owner

`docs/reviews/sw-trap-semantics-residual.md` §8. Five debug-gate widenings:
1. `read_operand_base_cl.py:219` - add seq 1912,1913,1915 (ONLY source-preg log).
2. `rename_cl.py:1842` - add preg 227,226,228.
3. `rename_cl.py:873` - add 227,226,228 (free-list reclamation gate).
4. `free_list_cl.py:351` (FL_ALLOC) - add 227,226,228.
5. `free_list_cl.py:424` (FL_FREE) - add 227,226,228.
Repro: `BGE_DEBUG=1 PYO3_SCHED_SEED=0` on `rv64ui-p-sd`, seed 0, ~1405cy, exit=21.
All five edits touch fenced files (free_list_cl / rename_cl / read_operand_base_cl)
- apply + run by an UN-FENCED owner.

### HIGH - DEFECT A root cause (rv64ui-p-sh), mem_iq_cl.py paired_idx wakeup

Leading hypothesis: missed/mis-paired STA->STD wakeup via `paired_idx`.
Investigate linkage (1182/1185), reset-to-(-1) on squash/realloc (351), and
propagation firing (1243/1342/1428). NOT in fenced sq_store_cl.py /
lsq_parent_cl.py.

### HIGH - DEFECT C (rv64ui-p-jal / rv64ui-p-beq), zombie IQ entries + branch serialization deadlock

Schedule-sensitive TIMEOUT (`PYMTL3_SCHED_PERM_SEED` 3, 6, 7, 9 for jal; 1,2,4-9
for beq). Root cause identified 2026-08-03 (two layers):

**Layer 1 - Zombie IQ entries**: Entries that have already completed and
committed remain in the IQ with `valid=True, issued=False, sq=False,
all_srcs_ready=False`. The instruction's `fu_complete` was fired (WriteBack
processed it, commit retired it), but `fu_real_complete` was NOT fired for
the IQ entry (or was fired with wrong `iq_local_id`). The entry is never
deallocated, consuming an IQ slot forever. Confirmed: seq=41 (csrr+bnez in
reset vector) shows as committed in the commit log but still appears as a
stuck entry in the IQ.

**Layer 2 - Branch serialization deadlock**: The Branch IQ
(`cfg_serialize_branches=True`) blocks ALL younger CondBranches when there's
an older valid CondBranch in the IQ (regardless of readiness). Zombie
CondBranches (not ready, not issued, not squashed) block all younger
CondBranches. The 8-entry Branch IQ fills up, causing a permanent deadlock.

**Partial fix applied (squashed entry bypass)**: Changed the IQ issue logic
to bypass `all_srcs_ready` for squashed entries (`if not entry_sq and not
entry["all_srcs_ready"]: continue`). Squashed entries are issued as NOPs
without needing source values - the `producer_seqnums` filtering (cleared on
dealloc) handles stale wakeups for recycled slots. This fix is correct but
insufficient: zombie entries are NOT squashed (they're on the correct path),
so the bypass doesn't help them.

**Remaining fix needed**: Investigate why `fu_real_complete` is not fired
for some entries. The FUPool's `up_fire_completions` should fire both
`fu_complete` and `fu_real_complete` for each completion. The issue may be
in the completion buffer's `iq_local_id` tracking - if the ID is lost or
incorrect, the IQ can't find the entry to deallocate. Focus on
`fu_pool_cl.py:up_fire_completions` (line 1251+) and the fast-path
completion buffering in `pending_fast_path_completes`.

**SRE counter trace**: 18 increments but 19 decrements for SRE-1 (one extra
decrement) - the counter reaches 0 prematurely, allowing the SRE to be
recycled while zombie entries are still in the IQ. The extra decrement comes
from a zombie entry being deallocated via a different path (e.g., slot
re-use after fu_real_complete for a different instruction at the same
`iq_local_id`).

Doc: `docs/reviews/jal-sched-bisect-finding.md` (jal bisection).

### LOW - PendingVarCheckPass host filtering bug

pymtl3 submodule `23ec3ea5` misattributes reader host for some same-host
violations (reporting text only, count=0). Fix in pymtl3 submodule.

### LOW - FENCE / No_OpClass spec compliance

NoOp routes through Int IQ (not spec-compliant). FENCE `IsNonSpeculative=False`
(ISA flag missing). No test failures.

## Reference

- Historical session-by-session log: [session_log.md](session_log.md)
  (Round-1 sweep = top entry).
- Defect docs: `docs/reviews/defect_a_store_head_deadlock.md`,
  `docs/reviews/sw-trap-semantics-residual.md` (§8 = DEFECT B ticket).
- Skill: `pyo3-debug`. Runner: `src/cpu/pyo3/run_pending_var_check.py`.
