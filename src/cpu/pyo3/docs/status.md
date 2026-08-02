# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** All completed-task
> narratives (cl_checker fv-strict sweep, R_VAR/R14b/R17 cleanups, the
> rv64ui-p-add nondeterminism + main-cluster constraint fix, sub-agent copy
> feasibility, the 2026-07-29 IQ-seqnum/SRE work, the seed-31 resolution, and
> the **2026-08-02 Round-1 multi-test debug sweep**) now live there in
> reverse-chronological order. This file is a live status board: Current Focus
> + Test Status + Open Issues + active Diverge-from-Spec entries only.

---

Last updated: 2026-08-02 (session: **Round-1 fixes merged to canonical
(commit 6934148e8f). Post-merge integration run verified on canonical: load/
arith/jump PASS, subw+sltiu now PASS, sraw 12/12 PASS, sw all-hang-removed
(12/12 FAIL@807 vs 7/12 TIMEOUT canonical), sb/fence_i TIMEOUT (store path),
sh/sd still open (DEFECT A/B).**)

## Current Focus

**Ready for next task.** Round-1 sweep (team pyo3-debug-round1) closed
2026-08-02. No teammate holds undelivered work. Outstanding actionable item is
the **DEFECT B instrumentation ticket** (text-only, needs an un-fenced owner to
apply 5 debug-gate widenings and re-run `rv64ui-p-sd` seed 0).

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
fixture) — sharing one process causes state leakage and spurious failures.
Use `run_all_rv64ui_p.sh` (spawns a subprocess per test).

### Round-1 measured baselines (2026-08-02, max-cycles=20000 unless noted)

**rv64ui-p-sw** (canonical = unmodified o3; patched = `sa-sw-pymtl3` rename fix):
- canonical: **7/12 TIMEOUT + 5/12 FAIL (exit=7 @565cy)** — NOT 12/12 TIMEOUT.
- patched: 11/12 FAIL (wrong tohost @699cy) + 1/12 TIMEOUT (seed 5, hard livelock).
- Net hang removal = **6/12** (seeds 0,3,6,7,9,10). Seeds 1,2,4,8,11 never hung
  on canonical (patch changes their exit=7@565cy -> wrong tohost @699cy).
- **sw rename fix (ADR 0005 trap-squash checkpoint) MERGED to canonical
  `pymtl3/o3/rename_cl.py` 2026-08-02** (from `sa-sw-pymtl3`/`sa-comb-pymtl3`).
  Still PARTIAL for sw (6/12), so not a standalone sw fix; tracked in
  `docs/reviews/sw-trap-semantics-residual.md`.

**POST-MERGE integration run (canonical, PYMTL3_SEED=0, max-cycles=20000,
2026-08-02)** — verified after merging iq_cl/rename_cl/lq_core_cl fixes:
- PASS: add, jal, jalr, lb, lh, ld, lw, subw, sltiu, sraw, (and full load/arith set)
- FAIL: sh exit=17@829 (DEFECT A, open); sd exit=21@1405 (DEFECT B, open);
  sw 12/12 FAIL @807 (all hangs removed vs 7/12 TIMEOUT canonical baseline);
  slliw exit=13, srliw exit=7 (W-shift bugs, known)
- TIMEOUT: sb @20000, fence_i @20000 (store-path dependent, DEFECT A/B family)
- NOTE: subw + sltiu now PASS (were FAIL in the 2026-07-29 snapshot); sw shows
  the round-1 "patched" signature (exit=15@807 / FAIL, was exit=7@565 FAIL or
  TIMEOUT on canonical) confirming the rename fix is live. slliw/srliw are
  known sub-word W-extension shift bugs outside round-1 scope.

**rv64ui-p-sraw:** 12/12 PASS (ADR 0005 clean).

**rv64ui-p-sh:** FAIL, wrong PC (DEFECT A).

**rv64ui-p-sd:** DEFECT B — 2 observed facts (sn=1911 & sn=1915 both wrote dest
labelled 227; store sn=1912 wrong base 0x2468ad vs 0x80002040), causal link
retracted; blocked-on-instrumentation (§8 ticket).

**rv64ui-p-lb:** partial livelock (FE stall ~1 instr/cy), HOLD.

**rv64ui-p-add seed-31 deadlock:** RESOLVED 2026-08-01 (ROB `squash_seq`
Phase-3 walk fix). See session_log.md 2026-08-01 entry.

### Older full-suite snapshot (2026-07-29, for reference only — superseded)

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

### ADR 0033 §1 — IQ slot recycling spec gap (D1)

`producer_mask` (active filter) + `producer_seqnums` (assertion checker) in
`int_iq_cl.py` / `mem_iq_cl.py`. Verification (2026-07-29): disabling the
filter still yields 8/8 PASS + zero SEQNUM_MISMATCH -> `consumer_mask` clearing
invariant holds. Store failures are NOT from IQ wakeup (separate root cause,
see DEFECT A/B).

### LSQ spec §3.10 — strictly-ordered load (D2)

`lq_core_cl.py:1599-1611` polls instead of rescheduling. Spec says
clear+reissue. Keeps `eff_addr_valid=True` (visible to CAMs).

### SQStore spec §3.8 — broadcast per-cycle bound (D3)

`sq_store_cl.py:1037-1100` caps broadcasts to `cfg_load_ports` per cycle. Spec
iterates unbounded. Hardware-realistic; semantics unchanged.

## Open Issues / TODOs

### HIGH — DEFECT B instrumentation (rv64ui-p-sd), text-only ticket, needs owner

`docs/reviews/sw-trap-semantics-residual.md` §8. Five debug-gate widenings:
1. `read_operand_base_cl.py:219` — add seq 1912,1913,1915 (ONLY source-preg log).
2. `rename_cl.py:1842` — add preg 227,226,228.
3. `rename_cl.py:873` — add 227,226,228 (free-list reclamation gate).
4. `free_list_cl.py:351` (FL_ALLOC) — add 227,226,228.
5. `free_list_cl.py:424` (FL_FREE) — add 227,226,228.
Repro: `BGE_DEBUG=1 PYO3_SCHED_SEED=0` on `rv64ui-p-sd`, seed 0, ~1405cy, exit=21.
All five edits touch fenced files (free_list_cl / rename_cl / read_operand_base_cl)
— apply + run by an UN-FENCED owner.

### HIGH — DEFECT A root cause (rv64ui-p-sh), mem_iq_cl.py paired_idx wakeup

Leading hypothesis: missed/mis-paired STA->STD wakeup via `paired_idx`.
Investigate linkage (1182/1185), reset-to-(-1) on squash/realloc (351), and
propagation firing (1243/1342/1428). NOT in fenced sq_store_cl.py /
lsq_parent_cl.py.

### MEDIUM — jalr target computation (tohost=5)

`rv64ui-p-jalr` FAIL. Target computation or link-register writeback wrong.

### MEDIUM — subw (tohost=67)

`rv64ui-p-subw` FAIL. 32-bit subtraction bug.

### MEDIUM — sltiu comparison (tohost=13)

`rv64ui-p-sltiu` FAIL. 12-bit immediate sign/zero-extend before unsigned compare.

### LOW — PendingVarCheckPass host filtering bug

pymtl3 submodule `23ec3ea5` misattributes reader host for some same-host
violations (reporting text only, count=0). Fix in pymtl3 submodule.

### LOW — FENCE / No_OpClass spec compliance

NoOp routes through Int IQ (not spec-compliant). FENCE `IsNonSpeculative=False`
(ISA flag missing). No test failures.

## Reference

- Historical session-by-session log: [session_log.md](session_log.md)
  (Round-1 sweep = top entry).
- Defect docs: `docs/reviews/defect_a_store_head_deadlock.md`,
  `docs/reviews/sw-trap-semantics-residual.md` (§8 = DEFECT B ticket).
- Skill: `pyo3-debug`. Runner: `src/cpu/pyo3/run_pending_var_check.py`.
