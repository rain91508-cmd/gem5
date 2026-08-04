# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** All completed-task
> narratives (cl_checker fv-strict sweep, R_VAR/R14b/R17 cleanups, the
> rv64ui-p-add nondeterminism + main-cluster constraint fix, sub-agent copy
> feasibility, the 2026-07-29 IQ-seqnum/SRE work, the seed-31 resolution, and
> the **2026-08-02 Round-1 multi-test debug sweep**) now live there in
> reverse-chronological order. This file is a live status board: Current Focus
> + Test Status + Open Issues + active Diverge-from-Spec entries only.

---

Last updated: 2026-08-04 (session: **Full test-suite validation + `_run_one_test_worker.py`
restored.** Restored the deleted `_run_one_test_worker.py` from git (was deleted in
`3dd6b98e2c`, breaking `run_all_rv64ui_p.sh`). Ran the full rv64ui-p regression
(42 PASS / 4 TIMEOUT / 1 FAIL) and all 29 block-test dirs (~1871 pass / ~62 fail).
Key findings: jal/jalr/bne/beq all PASS (DEFECT C+E fixes confirmed); all W-ext
tests PASS (DEFECT D); **sb regressed to TIMEOUT** (was not tracked — needs
investigation); block-test failures are mostly pre-existing test-infra issues
(renamed attrs, MockCpuTrap signature, stale test assertions). Also fixed
`PYO3_SCHED_SEED` no-op references in docs (see TRAPS.md Trap #19).

Prior: 2026-08-04 (FreeList double-free ASSERTION added + third masked
double-free fixed via `rename_cl.py` `_next_*` read. DEFECT E FULLY RESOLVED
— jalr 3/10 functional fixed via `rob_cl.py` Phase-2 squash_seq re-stamp
guard. DEFECT C jal + DEFECT E bne + jalr-timeout resolved 2026-08-03.
SRE→ROB migration ADR 0034 §2 MERGED; Trap #5; DEFECT D RESOLVED — W-ext
`compute()` sext fix.)

## Current Focus

**2026-08-04 FreeList double-free assertion + third (masked) double-free FIXED.**
A new defensive assertion in `free_list_cl.py` `up_free_list` (post-Step-D,
scans free region for duplicate `flat_index`) caught a previously-masked
double-free of phys reg flat_index=80 on every test. Root cause: `rename_cl.py`
`_process_squash_walk` read stale registered `_state_squash_seqnum` on the first
cycle of a new squash (ROB push model same-cycle beat delivery); fix reads
`_next_*` instead. Assertion now SILENT across 29 full-system runs; 275 block
tests pass. **Three double-free variants now fixed:** (1) seed-31 ROB Phase-3
walk guard (2026-08-01), (2) jalr ROB Phase-2 stamp re-stamp (2026-08-04), (3)
rename stale-`_state_*` survivor misclassification (2026-08-04, found by the new
assertion). The assertion will catch any future recurrence early. No regressions
(add/jal/bne/jalr PASS, IQ 132/132, ROB 59/59, Rename 84). Note: det=0 is
PATH-DEPENDENT — use det=1 or PYMTL3_SCHED_PERM_SEED for reliable A/B.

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

**2026-08-03 IQ block-test harness FIXED.** `make_iq` (conftest.py) was
broken after the SRE→ROB migration added the `M(rob_sre_query) <
U(up_distribute_sre_shadow)` constraint to IQCL: the old code tried to set
`dut.rob_sre_query.method` before `apply()`, but PyMTL3 runs `construct`
lazily *during* `apply()`/elaboration, so the port didn't exist yet →
`AttributeError`. Fix: `make_iq` now returns an `_IQCLHarness` (a thin
`Component` wrapper) that instantiates IQCL as a child and connects
`rob_sre_query //= s.sre_stub` (a `CalleeIfcCL` returning an empty SRE
shadow) inside the harness's own construct — before the schedule pass runs.
`__getattr__` delegates IQCL-specific attribute access (`int_iq`,
`iq_dispatch`, `iq_issue_int`, ...) to the inner dut, while `sim_tick` /
`sim_reset` / `apply` run on the harness (the top component owning the
schedule). 131/132 IQ block tests PASS (1 pre-existing riscv-import fail).

## Test Status

Run tests in SEPARATE Python processes (or with the `reset_pymtl3_test_state`
fixture) - sharing one process causes state leakage and spurious failures.
Use `run_all_rv64ui_p.sh` (spawns a subprocess per test).
Block tests need `PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`
for the `riscv` module (Decode/Dispatch/Fetch/FrontEnd import `riscv.decoder`).

### Full rv64ui-p regression (2026-08-04, canonical, PYMTL3_SEED=0, max-cycles=5000)

**42 PASS / 4 TIMEOUT / 1 FAIL** — validated via `run_all_rv64ui_p.sh`
(restored `_run_one_test_worker.py` from git; was deleted in `3dd6b98e2c`).

| Test | Status | Cycles | Notes |
|------|--------|--------|-------|
| rv64ui-p-add | PASS | 2016 | DEFECT D W-ext fix |
| rv64ui-p-addi | PASS | 1144 | |
| rv64ui-p-addiw | PASS | 1138 | |
| rv64ui-p-addw | PASS | 2006 | |
| rv64ui-p-sub | PASS | 2000 | |
| rv64ui-p-subw | PASS | 1992 | |
| rv64ui-p-and | PASS | 2168 | |
| rv64ui-p-andi | PASS | 1118 | |
| rv64ui-p-or | PASS | 2236 | |
| rv64ui-p-ori | PASS | 1102 | |
| rv64ui-p-xor | PASS | 2226 | |
| rv64ui-p-xori | PASS | 1102 | |
| rv64ui-p-slt | PASS | 1994 | |
| rv64ui-p-slti | PASS | 1128 | |
| rv64ui-p-sltu | PASS | 2028 | |
| rv64ui-p-sltiu | PASS | 1128 | |
| rv64ui-p-sll | PASS | 2138 | |
| rv64ui-p-slli | PASS | 1190 | |
| rv64ui-p-sllw | PASS | 2136 | DEFECT D W-ext fix |
| rv64ui-p-srl | PASS | 2168 | |
| rv64ui-p-srli | PASS | 1214 | |
| rv64ui-p-srlw | PASS | 2148 | DEFECT D W-ext fix |
| rv64ui-p-sra | PASS | 2088 | |
| rv64ui-p-srai | PASS | 1178 | |
| rv64ui-p-sraw | PASS | 2160 | DEFECT D W-ext fix |
| rv64ui-p-lui | PASS | 538 | |
| rv64ui-p-auipc | PASS | 524 | |
| rv64ui-p-beq | PASS | 1676 | DEFECT E fix (write_back_cl wrong-path mispredict guard) |
| rv64ui-p-bge | PASS | 1819 | |
| rv64ui-p-bgeu | PASS | 2069 | |
| rv64ui-p-blt | PASS | 1678 | |
| rv64ui-p-bltu | PASS | 1953 | |
| rv64ui-p-bne | PASS | 1701 | DEFECT E fix |
| rv64ui-p-jal | PASS | 501 | DEFECT C fix (GAP-02 decode-squash overwrite guard) |
| rv64ui-p-jalr | PASS | 1173 | DEFECT E fix (int_iq pre-pass + rob_cl squash_seq guard) |
| rv64ui-p-lb | PASS | 1172 | |
| rv64ui-p-lbu | PASS | 1172 | |
| rv64ui-p-lh | PASS | 1198 | |
| rv64ui-p-lhu | PASS | 1173 | |
| rv64ui-p-lw | PASS | 1185 | DEFECT D W-ext fix |
| rv64ui-p-lwu | PASS | 1294 | |
| rv64ui-p-ld | PASS | 1572 | |
| rv64ui-p-sb | TIMEOUT | 5000 | DEFECT A family (store-path) |
| rv64ui-p-sh | TIMEOUT | 5000 | DEFECT A (mem_iq paired_idx wakeup) |
| rv64ui-p-sw | TIMEOUT | 5000 | store-path; sw rename fix partial (6/12) |
| rv64ui-p-sd | FAIL | 513 | exit=5; DEFECT B (store sn=1912 wrong base) |
| rv64ui-p-fence_i | TIMEOUT | 5000 | known FENCE.i-flush race |

**Key changes since last status update (2026-08-03):**
- jal, jalr, bne, beq now PASS (DEFECT C + E fixes merged).
- All W-ext tests PASS (DEFECT D `sext(...,32)` fix).
- FreeList double-free assertion added; third double-free variant fixed
  (rename_cl `_process_squash_walk` reads `_next_*` not stale `_state_*`).
- sb changed from PASS to TIMEOUT — needs investigation (may be DEFECT A
  family or a regression from the DEFECT E fixes; was not individually
  tracked in prior status).

### Block-level unit tests (validated 2026-08-04, PYMTL3_SEED=0)

Run with `PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`
(needed for Decode/Dispatch/Fetch/FrontEnd which import `riscv.decoder`).

| Block | Pass/Total | Notes |
|-------|------------|-------|
| BAC | 94/96 | 2 `resteer_ack` spec-gap failures |
| BPredUnit | 93/93 | |
| Commit | 55/65 | 10 `MockCpuTrap` signature failures (test-infra, `cpu_trap_method` arg mismatch) |
| CSRFile | 11/11 | |
| Decode | 105/105 | |
| Dispatch | 44/47 | 3 backpressure/squash test failures |
| DTLBProbe | 28/29 | 1 VIPT cancellation failure |
| Fetch | 157/186 | 29 failures: `_next_fetch_buf_active` attr removed, `FetchGlobalStatus` enum, bc_commit_info |
| FrontEnd | 71/72 | 1 FTQ re-push-after-squash failure |
| FTQ | 130/130 | |
| FUPool | 51/51 | incl. ADR0033 squash tests |
| ICache | 53/53 | |
| IEW | 100/111 | 11 failures: `state_squash_boundary` attr, op_class routing, `pending_completion_inserts` renamed |
| IQ | 132/132 | incl. ADR0033 + ADR 0034 SRE |
| LQCore | 116/116 | R14b `next_lq` refactor |
| LSQParent | 255/265 | 10 StoreSet/violation-wiring failures |
| O3Control | 45/45 | |
| PhysRegFile | 27/27 | |
| ReadOperand | 48/48 | |
| ReadOperandInt | 14/14 | |
| ReadOperandMem | 6/6 | |
| Rename | 84/84 | (was "34/34 + RenameMap 27/27" — RenameMap tests live in Rename/) |
| ROB | 59/59 | +`squash_seq` Phase-3 walk fix |
| Scoreboard | 54/54 | |
| SQStore | 111/116 | 5 pre-existing `forward_query` failures |
| StorageManager | 28/28 | |
| StoreSet | 19/19 | |
| TlbiController | 10/11 | 1 integration-with-LSQ failure |
| WriteBack | 89/89 | |
| Testbench | 51/53 | 1 integration FAIL; `test_riscv_tests_isa.py` crashes sandbox (heavy) |

**Total: ~1871 pass / ~62 fail across 29 block dirs.**

Most failures are pre-existing test-infra issues (renamed attributes,
MockCpuTrap signature, test assertions not updated for spec changes) — not
model bugs. The IEW `state_squash_boundary` / `pending_completion_inserts`
failures suggest tests reference pre-refactor attribute names.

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
Repro: `BGE_DEBUG=1 PYMTL3_SCHED_PERM_SEED=0` on `rv64ui-p-sd`, seed 0, ~1405cy, exit=21.
All five edits touch fenced files (free_list_cl / rename_cl / read_operand_base_cl)
- apply + run by an UN-FENCED owner.

### HIGH - DEFECT A root cause (rv64ui-p-sh), mem_iq_cl.py paired_idx wakeup

Leading hypothesis: missed/mis-paired STA->STD wakeup via `paired_idx`.
Investigate linkage (1182/1185), reset-to-(-1) on squash/realloc (351), and
propagation firing (1243/1342/1428). NOT in fenced sq_store_cl.py /
lsq_parent_cl.py.

### HIGH - DEFECT C (rv64ui-p-jal TIMEOUT) — FIX MERGED, verifying

**Root cause (FUNCTIONAL, not missing constraint):** In `fetch_cl.py`, when a
commit squash (Priority 2, GAP-01) and a decode squash (Priority 4, GAP-02)
fire in the same cycle for the same thread, GAP-02 unconditionally called
`pt_squash` a second time, OVERWRITING GAP-01's redirect. Fetch Block Spec
§2.11 gates Priority 4 with "if not already squashing", but the code did not
implement that guard. The decode squash is for a *younger* instruction that
the commit squash is already squashing, so letting it overwrite sends fetch
to the wrong PC.

**Evidence:** At cycle 250 (seed 1), mret (seq 211) commits and fires its
`serializeAfter` (commit squash → redirect 0x80000190). In the SAME cycle,
decode fires a decode squash for `j 0x800001d0` at 0x800001bc (seq 264,
younger than mret → redirect 0x800001d0). Fetch calls `squash_ifc` twice:
first new_pc=0x80000190 (commit), then new_pc=0x800001d0 (decode,
OVERWRITES). Fetch skips the JAL test block → `ra` stays 0 → `bne ra,t2`
taken → fail-label infinite loop. (NOT a fence.i race — the instruction at
0x800001e4 is `fence`, not `fence.i`; the earlier bisection finding
misdecoded it.)

**Fix (MERGED to canonical `pymtl3/o3/fetch_cl.py`):** GAP-02 now guards on
`if not s._next_thread_skip[tid]:` (set by GAP-01 when commit squash fired).
The pending decode-squash is still consumed (cleared) so it doesn't linger.
Spec-compliant (§2.11 Priority 4 "if not already squashing"). Schedule-
independent. Also updated `test_f105_commit_squash_priority_over_decode`
(was asserting the buggy "decode overwrites commit" behavior, contradicting
its own name).

**Verification (CONFIRMED on canonical):** jal 10/10 PASS (was 6/10 TIMEOUT;
seeds 1,3,5,6,8,9 now pass, cycles 469-501). add seed 0 PASS (no regression).
test_f105 PASS. **The fix does NOT resolve DEFECT E** — bne still fails
seeds 0,2,4,7 and jalr still fails 2,4,7 (identical to pre-fix). The
commit-vs-decode squash race hypothesis for DEFECT E is DISPROVEN; bne/jalr
have a different root cause. (jalr's failing set {2,4,7} ⊂ bne's {0,2,4,7},
suggesting a shared bne/jalr mechanism distinct from jal.)

**rv64ui-p-beq: RESOLVED** (10/10 seeds PASS) via zombie flush + squashed bypass
(commits 389dae2fef + fed2077938). These are WORKAROUNDS, not the proper ADR
0034 fix.

Doc: `docs/reviews/jal-sched-bisect-finding.md` (jal bisection — note: the
bisection's "fence.i race" conclusion was corrected by the trace analysis;
the real root cause is the GAP-02 overwrite).

### HIGH - DEFECT E (bne/jalr schedule-sensitivity, FUNCTIONAL — bisection complete)

**Introduced by:** SRE→ROB migration (ADR 0034 §2) merge on 2026-08-03.

**Bisection conclusion (2026-08-03): FUNCTIONAL bug, NOT a missing constraint.**
The bne deadlock is a functional bug in the SRE→ROB squash state machine.
Every constraint that fixes a failing seed trades it for a regression on a
passing seed or test (seed-trading). The leading hypothesis (missing M<U on
`up_distribute_sre_shadow`) is DISPROVEN — effective constraints are all
LSQ-internal, not SRE-shadow related. The SRE shadow distribution already has
proper constraints.

**IMPORTANT correction:** det=1 ALSO TIMEOUTs for bne (SCHEDHASH `4f22e36a02c4`).
The earlier claim "all pass under det=1" was INCORRECT for bne — the bug is
NOT purely schedule-sensitive; even the deterministic schedule triggers it.
(The jal GAP-02 fix does NOT help bne — confirmed on canonical.)

**Stall mechanism (seed 0, trace at `/tmp/bne_ifc/`):**
- Last commit: `0x80000228` (BNE `ra,sp,80000224`, NOT taken), seq=880, 171 commits.
- ROB head stuck at seq 881 (PC `0x8000022C` = `li gp,7`), `can_commit=False`,
  never executes — no source deps, should issue immediately but doesn't.
- **All 4 SREs stuck in SQUASHING** (boundaries 892, 974, 1084, 1242) — circular
  deadlock: SREs can't drain (`committed_seqnum=880 < sre.youngest`), ROB head
  can't advance (instruction not executed).
- LSQ calling `nonSpecInstReady(881)` every cycle — pipeline blocked.
- Fetch spinning at PC `0x8000022C`, producing no valid instructions.
- Wrong path (from BNE mispredict at `0x80000220`, seq 836) includes `fence` at
  `0x80000454` → fail handler — same branch-redirect/fence family as jal.

**bne RESOLVED (2026-08-03):** Root cause was NOT the SRE drain condition
itself — it was the WriteBack prescan safety-net. When a wrong-path mispredict
(its own seqnum inside the active squash range `bnd < seqnum <= max_sn`)
appeared in the completion buffer, the prescan used it as the "oldest
mispredict" and squashed all *younger* completions — including CORRECT-PATH
redirect-path instructions that arrived in the same buffer. This dropped their
`wb_rob_update`, so the ROB head never advanced → `committed_seqnum` never
reached `sre.youngest` → SREs stuck SQUASHING → circular deadlock (the symptom
that the stall-mechanism trace above captured).

**Fix (MERGED to canonical `pymtl3/o3/write_back_cl.py:539-552`):** the prescan
now `continue`s past any mispredict whose `bnd < b.seqnum <= max_sn` (it is
itself wrong-path, so its redirect is meaningless). `state_squash_boundary` /
`state_squash_max_seqnum` are already read by the main-loop safety net below,
so no new signal dependencies are introduced.

**Verification (canonical, sub-agent 54670b9a):** bne 10/10 PASS across
`PYMTL3_SCHED_PERM_SEED` 0-9 + det=1 (was 6/10; seeds 0,2,4,7 now PASS at
1673-1709c). No regressions: add 4/4 PASS, jal PASS det=1 (504c, DEFECT C
holds). NOTE: a prior sub-agent's extra changes (committed_seqnum late-arrival
checks in rob_cl/iq_cl/int_iq_cl/mem_iq_cl + SRE recycle-race fix) were
REJECTED — neutral for bne, do not fix jalr, and bundled env-gated debug
prints. The minimal write_back fix is sufficient for bne.

**jalr TIMEOUT RESOLVED (2026-08-03); 3/10 functional FAIL under investigation:**
jalr had a DISTINCT root cause from bne. The IQ select loop
(`int_iq_cl.py` up_process) scans entries in index order and `break`s at the
oldest-ready entry (`best_idx`), so only entries `0..best_idx` get their live
SRE dynamic check each cycle. When the SRE recycles SQUASHING→IDLE (ROB drains
past `youngest`) before the scan reaches younger squashed entries, those entries
never get `was_squashed=True` and permanently participate in the age matrix,
blocking age-order issue — a non-speculative CSR at the ROB head couldn't issue
→ deadlock/timeout.

**Fix (MERGED to canonical `int_iq_cl.py:740-788`):** a PRE-PASS before the
select loop scans ALL valid non-issued entries and buffers
`pending_was_squashed` for any whose live SRE shadow shows SQUASHING
(`state==2`) with `seqnum > boundary`. Only checks `state==2` (NOT IDLE) so it
avoids the stale-shadow bug that broke bne in an earlier attempt. No new signal
dependencies (reads the same `pending_sre_shadow`/`state_sre_shadow` as the
existing inline check).

**Verification (canonical, sub-agent 8dd57c0b):** jalr 0 timeouts (was 3/10 at
seeds 2,4,7); 7/10 PASS; 3/10 functional FAIL (seeds 2,4,7 + det=1, tohost
mismatch, halt properly at ~1174c — NOT hangs). No regressions: bne 5/5 PASS,
add PASS, jal PASS, IQ block tests 132/132 PASS.

**jalr 3/10 functional RESOLVED (2026-08-04) — double-free of physical
registers in ROB Phase-2 squash invalidation:** The earlier hypothesis
(wrong-path redirect race / `state_squash_boundary` still 0) was DISPROVEN.
The real root cause was in `rob_cl.py`. During the Phase-2 squash invalidation
walk, the code unconditionally ran `entry.is_squashed = True` then
`entry.squash_seq = s._state_squashed_seqnum[tid]` — even for entries that were
**already squashed by an EARLIER squash** (`is_squashed` already True). The
Phase-3 free-collection walk uses the guard `not entry.is_squashed OR
entry.squash_seq == SQ` to decide which entries to free: re-stamping an
already-squashed entry with the CURRENT squash's `SQ` makes that guard pass, so
the entry's phys reg gets freed AGAIN via FIP — a **double-free** that pollutes
the FreeList with stale copies of the phys reg. Downstream, a victim instruction
reads the stale reg value → stray store writes a bad tohost → 3/10 seeds FAIL
with tohost != 1 (seeds 2,4,7 halt properly at ~1174c, NOT hangs). This is the
same double-free family as the 2026-08-01 seed-31 `squash_seq` fix, but in the
Phase-2 stamp path rather than the Phase-3 walk guard.

**Fix (MERGED to canonical `pymtl3/o3/rob_cl.py:1473-1495`):** capture
`_was_already_squashed = entry.is_squashed` BEFORE setting `entry.is_squashed =
True`, and guard the `squash_seq` re-stamp with `if not _was_already_squashed:`.
Already-squashed entries keep their original (earlier) `squash_seq`, so the
current squash's Phase-3 walk sees `squash_seq != SQ` and skips them (they were
already freed by the earlier squash's Phase-3 walk). Minimal, schedule-
independent, no new signal dependencies.

**Verification (canonical, sub-agent 202fcaad, 2026-08-04):** jalr 10/10 PASS
across `PYMTL3_SCHED_PERM_SEED` 0-9 (was 7/10 + 3 functional fails on seeds
2,4,7; now 1145-1173c). No regressions: bne 4/4 PASS (seeds 0,2,4,7), add PASS
(1980c), jal PASS (469c), IQ block tests 132/132 PASS, ROB block tests 59/59
PASS. Sub-agent copies `sa-jalr-issue-pymtl3` + `sa-jalr-redirect-pymtl3`
DELETED post-merge (verified no unique unmerged content; only the merged
`rob_cl.py` fix + a discarded cosmetic `commit_cl.py` reflow remained).

| Test | Failing seeds (PERM_SEED 0-9) | det=1 | Status |
|------|-------------------------------|-------|--------|
| bne  | 0/10 (was 0,2,4,7) | PASS (1709c) | **RESOLVED** (write_back prescan fix) |
| jalr | 0/10 (was 3/10 functional 2,4,7) | PASS (1173c) | **RESOLVED** (timeout: int_iq pre-pass; functional: rob_cl double-free fix) |
| jal  | RESOLVED (GAP-02 fix) | PASS (504c) | DEFECT C fixed 2026-08-03 |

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
