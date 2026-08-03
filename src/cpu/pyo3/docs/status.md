# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** All completed-task
> narratives (cl_checker fv-strict sweep, R_VAR/R14b/R17 cleanups, the
> rv64ui-p-add nondeterminism + main-cluster constraint fix, sub-agent copy
> feasibility, the 2026-07-29 IQ-seqnum/SRE work, the seed-31 resolution, and
> the **2026-08-02 Round-1 multi-test debug sweep**) now live there in
> reverse-chronological order. This file is a live status board: Current Focus
> + Test Status + Open Issues + active Diverge-from-Spec entries only.

---

Last updated: 2026-08-03 (session: **SRE→ROB migration (ADR 0034 §2)
MERGED to canonical. Trap #5 fix applied to both int_iq_cl.py and
mem_iq_cl.py (squashed entries wait for all_srcs_ready — no bypass).
Counter machinery removed. `rob_sre_query` wired ROB→O3Control→O3Core→
IEW→IQ. `sre_id` threaded rename→dispatch→IQ entry. `producer_in_flight`
check in iq_cl prevents lost-wakeup. WAKEUP_TRACE debug instrumentation
cleaned up (8 blocks removed). 18/22 det=1 tests PASS. NEW: branch/jump
schedule-sensitivity (DEFECT E) — bne 4/10, jalr 3/10, jal +2 seeds fail
under PERM_SEED; all pass under det=1. User chose "merge now, fix
regressions later."**)

Prior: 2026-08-03 (DEFECT D RESOLVED — W-ext `compute()` sext fix; 10/10
tests pass, 40/40 across seeds 0-9. Logged to session_log.md.)

## Current Focus

**2026-08-03 SRE→ROB migration MERGED + DEFECT E opened.** The SRE→ROB
migration (ADR 0034 §2) is MERGED to canonical `pymtl3/o3/`. All gaps
closed: A (sre_id wiring), A+ (rob_sre_query wiring), B (counter machinery
removal), Trap #5 (squashed bypass removed from int_iq_cl.py:842 and
mem_iq_cl.py:882). 18/22 det=1 tests PASS (add, addi, sub, and, or, xor,
beq, jal, lbu, lw, ld, sllw, srlw, sraw, slliw, srliw, auipc, lui).
**DEFECT E (NEW):** branch/jump schedule-sensitivity introduced by the
migration — bne (4/10 PERM_SEED fail), jalr (3/10), jal (6/10 vs canonical
4/10). Failing seeds overlap (2,4,7 for bne+jalr), suggesting a common
missing M<U constraint on `up_distribute_sre_shadow`. All pass under det=1.
Investigation pending (user deferred: "fix regressions later"). Note: the
default schedule (det=0) is PATH-DEPENDENT — same source at different
paths produces stably different results (Trap #13). Always use det=1 or
PYMTL3_SCHED_PERM_SEED for reliable A/B comparison.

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

### HIGH - DEFECT C (rv64ui-p-jal TIMEOUT), FENCE.i redirect loop

**rv64ui-p-beq: RESOLVED** (10/10 seeds PASS) via zombie flush + squashed bypass
(commits 389dae2fef + fed2077938). These are WORKAROUNDS, not the proper ADR
0034 fix. Trap #5 says the squashed bypass is wrong. The proper fix (ADR 0034
§2: replace counter-based SRE drain with `committed_seqnum >= sre.youngest`)
was attempted but could not be implemented - the `doneSeqNum` signal can't
reach the IQ parent through the gated `backward_ctrl_in` (rdy returns False
during squash pending). Cross-component writes from `backward_ctrl_in` to
`s.iq.pending_done_seqnum` caused PyMTL3 constraint cycles that prevented
`up_backward_bus` from running. Future work: add a dedicated, always-ready
signal path for `doneSeqNum` that doesn't create constraint cycles, or move
SRE drain detection into the ROB (per ADR 0034 §2 "SRE Lives in ROB").

**rv64ui-p-jal: still TIMEOUT** on seeds 3, 6, 7, 9 (4/10 fail). The jal test
has a FENCE.i instruction that causes a different stall pattern (redirect/
commit loop at BEQ 0x800001e8). The zombie flush fix doesn't help because the
jal stall is not caused by zombie entries but by a FENCE.i flush/refetch PC
race with BEQ redirect. Next step: trace FENCE.i refetch PC + BEQ redirect
target in frontend (fetch/BAC/FTQ).

Doc: `docs/reviews/jal-sched-bisect-finding.md` (jal bisection).

### HIGH - DEFECT E (branch/jump schedule-sensitivity, NEW from SRE→ROB migration)

**Introduced by:** SRE→ROB migration (ADR 0034 §2) merge on 2026-08-03.
The migration changes squash-detection timing (ROB-owned SRE query vs
IQ-owned counters), shifting which PERM_SEED values trigger the
FENCE.i/BEQ redirect race (same family as DEFECT C/jal).

**Symptom:** branch/jump tests fail on certain `PYMTL3_SCHED_PERM_SEED`
values but pass on det=1 and other seeds. Canonical passes all these seeds.

| Test | Canonical fails (PERM_SEED 0-9) | SRE-ROB fails | Delta |
|------|-------------------------------|---------------|-------|
| bne  | 0/10 | 4/10 (0,2,4,7) | +4 NEW |
| jalr | 0/10 | 3/10 (2,4,7) | +3 NEW |
| jal  | 4/10 (3,6,7,9) | 6/10 (1,3,5,6,8,9) | +2 worse (fixes 7, breaks 1/5/8) |

**Root cause hypothesis:** Missing `M<U` constraint on the new
`up_distribute_sre_shadow` update block relative to the branch/squash
pipeline. Failing seeds overlap (2,4,7 for bne+jalr), suggesting a common
root cause.

**Key finding (2026-08-03):** The default schedule (det=0) is
PATH-DEPENDENT — byte-identical source at different directory paths
produces stably different results (e.g., beq: TIMEOUT at `sa-sre-rob-pymtl3/`
path, PASS at `sa-beq-deadlock-pymtl3/` path, 4/4 stable each). The default
"stable min-key tie-break" depends on `id()`/memory layout. **Always use
det=1 or `PYMTL3_SCHED_PERM_SEED` for reliable A/B comparison.**

**Investigation:** Deferred per user direction ("merge now, fix regressions
later"). Bisection of bne PERM_SEED=0 (most failing test) is the
recommended next step — hypothesis: a single constraint fix may resolve
bne+jalr simultaneously.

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
