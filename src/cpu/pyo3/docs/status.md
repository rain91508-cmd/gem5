# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** All completed-task
> narratives (cl_checker fv-strict sweep, R_VAR/R14b/R17 cleanups, the
> rv64ui-p-add nondeterminism + main-cluster constraint fix, sub-agent copy
> feasibility, the 2026-07-29 IQ-seqnum/SRE work, the seed-31 resolution, and
> the **2026-08-02 Round-1 multi-test debug sweep**) now live there in
> reverse-chronological order. This file is a live status board: Current Focus
> + Test Status + Open Issues + active Diverge-from-Spec entries only.

---

Last updated: 2026-08-03 (session: **isa-regen follow-up. (1) rv64ui-p-jal
schedule bisection: jal confirmed FUNCTIONAL (BEQ/FENCE.i redirect loop at
0x800001e8), NOT a missing-constraint bug — no patch merged. lbu and or do
NOT reproduce (21 seeds each, all PASS); their sa-* sub-agent patches are
speculative and NOT merged. Doc: `docs/reviews/jal-sched-bisect-finding.md`.
(2) Canonical `pymtl3/pyisa/out/riscv/isa_header.py` REPLACED with the
fresh-generated file (regenerated via `pymtl3/pyisa/gen_riscv.py` from
current `.isa` sources; raw generator md5 d6360ff0977877d6eba7db397bd99e9b,
hook-formatted committed md5 b25f2a99b69d4e17910a50cf0f064387). Carries the
3 Spike-correct fixes the stale working file lacked — W-ext
`signed_word(Rd & 0xFFFFFFFF)`, mret/sret/mnret `_result.new_npc = new_npc`,
csrrsi/csrrci raw `CSRIMM` (no `rvSext`) — and removes the hand-added
`SLTIU_DBG` debug block. `decoder.py` / `__init__.py` were already identical to
the generator output (unchanged). Pre-commit hooks (isort/black/pyupgrade)
reformatted the generated file (import order, quotes, whitespace) without
changing semantics. **REGRESSION:** the fresh file exposes the pre-existing
RR-op bypass race documented in
`docs/reviews/isa-regen-bypass-race-handoff.md` — default-schedule failures on
add/addi/addiw/sub/subw/sllw/srlw/sraw (exit=15/17/29/93/25), lw (exit=7),
beq TIMEOUT. sltu/and/or/xor/lbu/jal/sltiu PASS. This matches the handoff's
"TEST_RR_OP bypass race" signature and is NOT an ISA generation bug. (3)
DELETED stale legacy `src/cpu/pyo3/util/pyisa/out/` directory and its `riscv`
symlink — it was not on any runtime `sys.path`, used an older generation style
(`phase_dataclasses` imports), and the handoff doc's "copy to both" instruction
was obsolete. Diff: isa_header.py +36/-33; 3 deletions + 1 symlink deletion in
util/pyisa.**)

Prior: 2026-08-02 (Round-1 fixes merged to canonical commit 6934148e8f;
post-merge integration run verified on canonical: load/arith/jump PASS,
subw+sltiu now PASS, sraw 12/12 PASS, sw all-hang-removed (12/12 FAIL@807 vs
7/12 TIMEOUT canonical), sb/fence_i TIMEOUT (store path), sh/sd still open
(DEFECT A/B).

## Current Focus

**2026-08-03 NEXT: RR-op bypass race (DEFECT D).** Canonical
`pymtl3/pyisa/out/riscv/isa_header.py` is now the fresh Spike-correct
regeneration (see 2026-08-03 update below). It exposes a model-side bypass/
forwarding race that makes integer RR-op tests fail: add/addi/addiw/sub/subw
(exit=15/17), sllw/srlw/sraw (exit=29/93/25), lw (exit=7), beq TIMEOUT. This
is NOT an ISA bug — the generated semantics are verified against Spike. The
race was first characterized in
`docs/reviews/isa-regen-bypass-race-handoff.md` and is the active blocker
before the fresh ISA file can be considered production-ready. Handoff prompt
for the next agent: `docs/reviews/handoff_rr_op_bypass_race.md`.

**2026-08-03 isa-regen follow-up closed:** the "fix jal/lbu/or" handoff
resolved to — only jal fails (functional, see DEFECT C); lbu/or do not
reproduce and need no fix. Speculative constraint patches left in `sa-*-pymtl3`
copies, unmerged.

**Open threads (pick one):**
- **DEFECT D (RR-op bypass race):** ACTIVE. Fresh `isa_header.py` installed.
  Failure signature: add/addi/addiw/sub/subw/sllw/srlw/sraw/lw/beq fail under
  default schedule. Prime suspects: same-cycle bypass/forwarding path in
  `read_operand_base_cl.py` / FUPool / IEW, or a missing `M<U`/`U<U` constraint
  around execute→writeback forwarding. See handoff doc for detailed starting
  points.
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

**rv64ui-p-jal (2026-08-03 bisection):** schedule-sensitive TIMEOUT on
`PYMTL3_SCHED_PERM_SEED` 3, 6, 7, 9 (canonical); passes 0,1,2,4,5,8. Proven
FUNCTIONAL, not a missing-constraint bug — minimal `U<U` sets per seed each
fix their target seed while breaking passing seeds (seed 0 breaks under all
three). Stalls at PC 0x800001e8 (BEQ) in a redirect/commit loop after the
`fence.i` at 0x800001e4. See DEFECT C below and
`docs/reviews/jal-sched-bisect-finding.md`. **lbu / or do NOT reproduce** (21
seeds each, all PASS on canonical and fresh isa); their `sa-*-pymtl3`
constraint patches are speculative and unmerged.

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

### HIGH — DEFECT D (RR-op bypass race), fresh isa_header installed, active handoff

Canonical `pymtl3/pyisa/out/riscv/isa_header.py` is now the fresh Spike-correct
regeneration. It exposes a model-side bypass/forwarding race causing integer
RR-op tests to fail under the default schedule:

| Test | Result | Exit | Notes |
|------|--------|------|-------|
| rv64ui-p-add | FAIL | 15 | |
| rv64ui-p-addi | FAIL | 15 | |
| rv64ui-p-addiw | FAIL | 11 | |
| rv64ui-p-sub | FAIL | 17 | |
| rv64ui-p-subw | FAIL | 17 | |
| rv64ui-p-sllw | FAIL | 29 | |
| rv64ui-p-srlw | FAIL | 93 | |
| rv64ui-p-sraw | FAIL | 25 | |
| rv64ui-p-lw | FAIL | 7 | load bypass? |
| rv64ui-p-beq | TIMEOUT | — | branch redirect race? |

This is NOT an ISA bug — the generated semantics are verified against Spike.
The race was first described in
`docs/reviews/isa-regen-bypass-race-handoff.md` and is the same signature that
blocked the regenerated file earlier. Next agent should follow the `pyo3-debug`
SCHED_BISECT methodology, but be alert: this may be a **functional** bypass bug
(not just a missing `U<U` constraint) because schedule-only fixes trade seeds.

Starting points:
1. Run schedule bisection on `rv64ui-p-add` (fails under default schedule and
   `PYMTL3_SCHED_PERM_SEED` 0–4) to identify candidate constraints.
2. If minimal constraints trade seeds, instrument the bypass/forwarding path:
   `read_operand_base_cl.py` source-preg lookup, FUPool early/late completion,
   IEW `bypass_query` / `execute` CallerIfcCL wiring, writeback `broadcast`
   vs `ic_squash` ordering.
3. Cross-reference against Spike for a failing instruction's register values at
   the cycle of failure to find the first wrong bypass value.

Handoff prompt: `docs/reviews/handoff_rr_op_bypass_race.md`.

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

### HIGH — DEFECT C (rv64ui-p-jal), functional BEQ/FENCE.i redirect loop

Schedule-sensitive TIMEOUT (`PYMTL3_SCHED_PERM_SEED` 3, 6, 7, 9). Bisection
(2026-08-03) proves FUNCTIONAL, not scheduling: each minimal `U<U` set fixes
its target seed while breaking passing seeds; seed 6's full candidate set
never passes. Stalls at PC 0x800001e8 (BEQ `0x00018063` = `beq x3,x0,+12`)
re-committing in a loop (seq 315→338→360→382, ~22 squashed/iter) right after
`fence.i` at 0x800001e4. Leading suspect: FENCE.i flush refetch PC races with
the BEQ redirect same-cycle (same family as the known `rv64ui-p-fence_i`
TIMEOUT). No constraint patch merged. Doc:
`docs/reviews/jal-sched-bisect-finding.md`. Next step: trace FENCE.i refetch
PC + BEQ redirect target in `frontend` (fetch/BAC/FTQ).

### MEDIUM — jalr target computation (tohost=5)

`rv64ui-p-jalr` FAIL. Target computation or link-register writeback wrong.

### MEDIUM — subw (exit=17 under fresh isa_header, part of DEFECT D)

`rv64ui-p-subw` FAIL. With the fresh `isa_header.py` this is now part of the
RR-op bypass race (exit=17); the earlier suspected 32-bit subtraction semantic
bug appears to be masked/resolved by the fresh Spike-correct semantics. Treat as
DEFECT D until the bypass race is ruled out.

### MEDIUM — sltiu comparison (PASS under fresh isa_header)

`rv64ui-p-sltiu` now PASS (exit=1, ~1127 cyc) with the fresh Spike-correct
`isa_header.py`. The earlier `tohost=13` failure was a stale-isa semantic bug.
Remove from active issues once DEFECT D closes.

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
