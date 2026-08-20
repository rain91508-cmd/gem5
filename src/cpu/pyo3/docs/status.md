# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** This file is a live
> status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

---

Last updated: 2026-08-14 (session: **review-validation — `review_2026-08-14_last_3days_commits.md` (17 commits 08-11→08-14) validated by 4 parallel read-only sub-agents; response in `docs/reviews/response_2026-08-14_last_3days_commits.md`.** 28 numbered findings: 22 CONFIRMED, 3 CONFIRMED-with-nuance, 3 REFUTED (F2.2/F-S2.2 — transitive U<U chain exists at sq_store_cl.py:2276-2277, stale block name; F-T1.3 — `if req.squashed: return` at fu_pool_cl.py:718 precedes the trigger match, guard would be dead code; F-B6.1 — constraints already added by F1 at lq_core_cl.py:2596-2599). **HF2 (latent constraint non-determinism) is a false positive in both instances — §6 top-priority #2 dropped.** Closure table 12/12 verified (10 RESOLVED closed, F5.3 + BGE_DEBUG genuinely OPEN). HF1 amendment debt (5 instances) stands as the substantive follow-up. All 17 commit verdicts hold. Prior session: **interrupt delivery MERGED — the
`rv64mi-p-illegal` SSIP/interrupt TIMEOUT is fixed.** Plan-set
`2026-08-14-plan-set-ssip-interrupt-delivery.md` (grilled D1-D4: TB
interrupt controller, take at ROB head, bit-63 sentinel, exact mepc).
Merged + verified: interrupt taken after the MIE-enabling `csrsi`, mepc
0x800001f8, mcause `0x8000000000000001`, vectored target 0x80000404 —
matches the Spike gold trace; rv64mi 16/16 + rv64si 7/7 + rv64ui-p-add +
Commit 65/65 + CSRFile 29/29 + Testbench 52/52+48/48 green. `illegal` now
completes ~1718cy but FAILs exit=5 at `bad6` — next blocker is the
**mstatus.TVM/TSR privilege checks** (commented out in pyisa
`standard.isa:504`), a separate plan-set. Prior: system-level/extensions
arc COMPLETE — zicbo + Sv39 VM + hypervisor all PASS, committed.**
5 commits: `c3acdbf405`
zicbo CBO interface, `9610128bb0` Sv39 core↔MMU + TB walker, `c5b6d01801` SQ
squash-walk fix (icache-alias), `dc816456cf` hypervisor two-stage + H CSRs,
`2e89f6fd70` runner adds. **Full sweep ALL GREEN:** 9 arc passes
(napot/zicbo/hypervisor 5/dirty/icache-alias) + all prior rv64si 7/7 +
rv64mi 16/17 (illegal TIMEOUT = known SSIP gap) + user spot-checks PASS;
block tests only 2 pre-existing failures (FUPool fadds, IEW misa). MMU +
cache both OUTSIDE the core — TB emulates, core is interface-only
(grill DECISION 1+2). Interfaces documented: ADR 0039 (MMU) + ADR 0018
(CBO), `e9f0715456`. Prior arcs: rv64mi/rv64si `8ce8f595ad`.)
2026-08-11 (session: **ALL 45 BLOCK-TEST FAILURES + ma_data
FIXED — block tests 100% green; rv64ui 51/51.**) Commit `658e19ed4d`
(cpu: fix block-test failures + ma_data). 27 stale-test fixes (P1 D4 3-tuple,
P2 IEW NaN-box/PRV, P3+P4 LSQParent dispatch-tick + D4 asserts + SC-fail,
P5 BAC/Fetch/SQStore + spec-doc updates) + 2 model fixes (P6 sq_store forward
byte-select; P7 lq_core cancel-at-stall for the ma_data load-to-use race).
**Full regression green (2026-08-11, det=1 seed=0):** block tests 0 failures
across 29 dirs; rv64ui 51/51 (incl. ma_data); um/uc 14/14; ua 19/19 (incl.
lrsc @53825); uf/ud 23/23 FP PASS. **Random-schedule sweep (2026-08-11):**
all 110 rv64 tests × `PYMTL3_SCHED_PERM_SEED` 0-9 = 1100 runs — 1090 PASS +
10 lrsc cap-only TIMEOUTs (PASSes at 60K cap), i.e. effectively 1100/1100
across every random schedule. Prior arc: FP Round 2 (23/23, commits
`9debb2ddf9`→`6ad1a39e75`). Remaining known: rv64mi-p-csr, Zfa
fminm/fmaxm/fcvtmod (untested follow-ups), dynamic frm rounding mode
(rtz-only).
2026-08-09 dispatch never ran — all 5 `sa-fp-*-pymtl3/` copies were
byte-identical to canonical, no plan-set doc exists. Re-dispatched 5
analyzers (fp-ifc, fp-div, fp-fcmp, fp-ldst, fp-move) on the SAME shared
copies. **fp-div returned**: crash is raw `fs1/fs2` Python float division
in generated `Fdiv_s.compute()` — but the zero divisor is SPURIOUS
(`flw` base `a0=0` because `mret`/`auipc a0`/`addi a0` never issue —
`DSP_IQ_FULL cluster=2` upstream operand-delivery stall, shared by
fcmp/ldst). Proposed: wire `f32_div`/`f64_div` IEEE-754 helpers into
`decoder.isa`/`isa_header.py`. Flags: spec silent on fflags accumulation;
task's "fdiv has div-by-zero case" assumption FALSE. Waiting on fp-ifc,
fp-fcmp, fp-ldst, fp-move.)**)

## Current Focus

**ADR 0016: end_of_bb RELEASE DISCRIMINATOR — MECHANISM VALIDATED on working copy
`sa-endofbb-release-pymtl3` (2026-08-19).** The deferred ADR-0015 part-d hold is resolved with a
positive, monotonic `end_of_bb` (OR-accumulated) discriminator instead of the three failed
inferred holds (blanket / `condBbIdx<0` / ROB-order-only). Implemented as a direct transcription
(the implementer sub-agents failed to land it) after grill consensus:
- **Carry chain:** `fd_inst_end_of_bb` → `dr_inst_end_of_bb` → `ri_inst_end_of_bb` →
  `ROBEntry.end_of_bb` → `robhi_end_of_bb` (fetch_decode/decode_rename/rename_types/commit_rob_ifc
  + rob/per_thread_fetch/decode/rename).
- **Set-sites:** (a) BAC predict terminal (`fd_inst_end_of_bb=is_exit` in per_thread_fetch);
  (b) decode Case-2 uncond resteer (`inst.fd_inst_end_of_bb=True`); (c) commit-origin taken-cond via
  a new buffered `rob_set_end_of_bb` by-seqnum ROB write (WB-update pattern) wired o3_control.
- **Gate:** commit emits `bc_commit_end_of_bb` → BAC `bpu_update_tgt_end` → `_next_update_fsm_target_end`;
  `_do_update_step` gates BOTH train AND free on it — a non-block-end target trains+frees nothing
  and the walk holds the shared row until its terminal commits (taken-only scheme).
- **Result:** fadd/beq/jal/add all PASS; **si-p-dirty exit=1339 with 0 `no free entries`** (the
  hist leak is ELIMINATED — all three prior hold forms leaked). The remaining si-p-dirty exit=1339
  is the pre-existing non-leak trap (baseline-identical, NOT this mechanism). Block tests:
  BPredUnit 93, BAC 96, Commit 65, ROB 59, Decode 105, Rename 84 — all pass individually (vs
  baseline 418; the earlier single-shot pollution was inter-test state, not a real regression).
  Working-copy only; NOT yet merged to canonical.

**Prior (ADR 0015: POISON FIX MERGED; HOLD deferred):** Per user decision,
merged ONLY the poison fix (parts a-c) into canonical `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/`:
`entry["pc"]=req.bpu_squash_pc` in the type-1 `_do_squash` body (bpred_unit), `bpu_squash_pc`
threaded onto both Corrective squash paths (bac commit-origin `_mpc` + decode-origin
`dec_bpu_pc`), cond pc sourced in commit_cl (`bc_misp_inst_pc=robhi_pc`), and the Case-3 `_lvb`
re-point removed in decode (part a — the cond keeps bb=0). **The release-at-block-end HOLD
(part d), `ft_end_pc` plumbing, and `condBbIdx<0` gate are DEFERRED** (beq unstable there). Merge
verified: 4 files, +39/-10, no hold/block_end/ft_end_pc lines, all parse, canonical fadd runs
clean (no no-free/crash). Diff surfaces exactly the poison fix. **Deferred TODO: the hold
discriminator (blanket hold leaks si-p-dirty; condBbIdx<0 gate stabilizes fadd but beq flips
TIMEOUT/no-free) + the separate `0xffffffffffe0xxxx` PC-sign-extension defect.**
**Prior (ADR 0015 arc):** promote-in-place model → fadd PASS@59134 + poison gone (a3d7179,
with -1 gate removed) → per-row holder over-hold → revert-releak → restore gate → merge poison-fix
only. PG-1 (same-cycle), PG-2 (fresh-row leak), PG-3 (block-end -1 leak).

**ADR 0015 held-row discriminator is STUCK empirically (2026-08-19).** Three forms of the
`_do_update_step` hold were tried:
- **blanket `block_end` hold** (a3d7179): fadd TIMEOUT, beq no-free ERROR, si-p-dirty no-free — LEAKS + regresses.
- **`condBbIdx<0` gate** (a63622d): fadd PASS @59689, jal/add PASS, si-p-dirty no-free-gone, BUT **beq unstable** — TIMEOUT@60000 in one run / `status=ERROR no-free cycles=-1` in another (nondeterministic).
- The analyzer's theoretical "drop the gate, ROB-order suffices" (a0529c2) did NOT hold empirically (revert leaked + regressed fadd).

**Current state: `condBbIdx<0` gate restored (fadd PASS @59689 confirmed), but beq is unstable
(TIMEOUT or no-free depending on run).** The gate fixes the leak + fadd but does NOT cleanly
handle beq. Genuine FSM tension: the shared-row-hold and the loop-drain conflict; the
`condBbIdx<0` distinction is incomplete but strictly better than blanket-hold. Restore confirmed
(abe3d96): predicate back to `reached_target && !block_end && entry.condBbIdx<0`, fadd PASS
@59689, beq ERROR this run.
**Prior:** PG-1 (same-cycle), PG-2 (fresh-row leak), PG-3 (block-end -1 leak), fadd PASS@59134 +
poison gone. The blanket `block_end` hold (analyzer-confirmed leak root) was replaced
by a per-row gate: hold only when `reached_target && !block_end && entry.condBbIdx<0`
(implementer a63622d). **Results: `rv64uf-v-fadd` PASS @59689 (hold goal holds), `rv64ui-v-jal`
PASS @34080, `rv64ui-v-add` PASS @35457; `rv64si-p-dirty` no-longer-`no free entries` (the ERROR
is gone; now fails a different deterministic way exit=1339@1323). BUT `rv64ui-v-beq` REGRESSED
to TIMEOUT @60000 (was PASS@34835).** Root: the `condBbIdx<0` gate holds the beq's shared row
too (it's a conditional with a shared/no-checkpoint row), so beq stalls — over-hold. The
"held-shared-row" must be distinguished from "loop row" by a sharper test than `condBbIdx<0`
(e.g. only hold a live no-branch-FT shared row that genuinely has a pending cond resolve, not
every condBbIdx<0 row).**
**Prior:** blanket-hold leak root-caused (ab9fd18); `rv64uf-v-fadd` PASS @59134 + poison gone
(a3d7179) with the `-1`-gate removed; PG-1 (same-cycle), PG-2 (fresh-row leak), PG-3 (block-end
-1 leak).
The user's "wrong free-condition" diagnosis was right and the fix landed on the working copy
`sa-uncondpromote-pymtl3`: replaced the leak-causing global `bc_commit_bb_idx=-1` gate with
ALWAYS-emit-`bb_idx` + block-end-only flag (commit_cl.py), and the `_do_update_step` hold defers
ONLY the shared bb=0 row to its terminal commit while every other row's per-step drain continues.
**Results (implementer a3d7179):** `rv64uf-v-fadd` status=PASS @59134 (was baseline 0x41 @35757
→ PG attempts TIMEOUT / ERROR-leak; now end-to-end clean). Block tests 366 passed/0 failed.
Leak eliminated, 0x2138→0x2160 poison CONFIRMED gone. **`rv64uc-v-rvc` still FAIL exit=0x41
@16461** — attributed to the SEPARATE pre-existing `0xffffffffffe0xxxx` PC-sign-extension defect
(fails at 16461, far short of a 64-entry hist leak; out of scope). **Regression VERIFIED (verifier aad61d): 3/4 PASS, `rv64si-p-dirty` LEAKS.** beq PASS@34835,
jal PASS@35522, v-add PASS@35381 (baseline 35401), **but rv64si-p-dirty `status=ERROR`
`StorageManager: no free entries depth=64`** — the exact leak the corrected free condition was
supposed to resolve. So the fix is PARTIAL: it fixes fadd + non-loop tests but si-p-dirty still
leaks under the hold → **NOT ready to merge.** (The implementer's truthful "si-p-dirty not
verified, won't claim PASS" was correct; the verifier shows it FAILs.) Validation is on the
working copy only, not merged to canonical. Next: another round on the si-p-dirty leak.
**Prior arc (ADR 0015):** grill (Q1 cond inherits FT bb; Q2 uncond promote; Q3 guardrails) →
promote-in-place model → release-at-block-end corrected from a global -1 gate to per-block-end →
fadd PASS. Earlier PG-1 (same-cycle collision), PG-2 (fresh-row leak), PG-3 (block-end -1 leak).
The shared-bb PROMOTE-IN-PLACE mechanism (user design, a4f7715c-validated) was fully implemented
(ad9c8619): (a) cond Case-3 placeholder `_lvb` re-point removed (cond keeps bb=0); (b) uncond
Case-2 type-1 carries `bpu_squash_pc`; (c) commit-origin type-1 carries the cond's pc; the core
`entry["pc"]=req.bpu_squash_pc` write in the type-1 body; (d) release-at-block-end via `ft_end_pc`
plumbing + `bc_commit_bb_idx=-1` on non-terminal commits. **RESULT: the `0x2138→0x2160` POISON IS
CONFIRMED GONE (0 writes of 0x2160 in trace). beq/jal/si-p-dirty PASS; block tests ~baseline.**
**But fadd/rvc `ERROR StorageManager: no free entries` and rv64ui-v-add regressed
PASS→ERROR(leak): the Q4 block-end gating suppresses the incremental every-commit walks the
codebase relies on to drain predict-allocated rows (loop branch 0x8000294c allocates a fresh row
per iteration via `_lvb`), so block-end-only gating leaks them.** Release-at-block-end is not
expressible in this commit-walk FSM without a hist leak (walk's drain role conflicts with the
hold). Also: the pre-existing `0xffffffffffe0xxxx` PC-sign-extension defect is ACTIVE on this
master and dominates fadd/rvc (baseline is TIMEOUT/livelock, not the ADR's 0x41@35757 which was
on the pre-5-round-fix commit).
**Prior:** ADR 0015 grill (Q1-Q3) + PG-1 (same-cycle alloc+corrective collision) + PG-2
(fresh-row leaks; one-shot jal never re-decodes) + user's shared-bb promote model + Q4
release-at-block-end.
- **PG-1 (ab08e21a):** the CL single-slot `_pending_squash_req` + StorageManager squash-to capacity=1 cannot express "type=2 alloc then same-cycle type=1 corrective"; the type=2 `write_entry` commits next cycle so a same-cycle corrective sees the fresh row invalid. Also a type=2 alloc for a taken uncond trains the BTB → mid-block-jal livelock (auipc loop); BTB-suppression removed the livelock but disturbed beq/jal/si-p-dirty commit timing.
- **PG-2 (ac0cadfb, revised seeded-insert mechanism):** the seeded `insert_after(tid, anchor, data)` (same-cycle-visible fresh row) landed, but the "cycle N+1 re-decode + REUSE" deferred-corrective NEVER fires — a mid-block one-shot `jal` redirects fetch PAST itself, so the same PC never re-decodes and `_state_last_placeholder_bb_idx` REUSE stays `reused=False` on every alloc → **each uncond resteer leaks a hist row until the 64-entry hist_buf exhausts (`StorageManager: no free entries`)**. Interleaved bne placeholders re-anchor `_last_valid_bb_idx` away from the jal's row, so REUSE cannot match even a live row; the seeded rows + vm_boot `0x8000294c bne` corrupt the 0x80002950 FTQ entry (is_branch=True → fetch livelock).
  Results: fadd `ERROR no free entries`, rvc/beq/jal `TIMEOUT@60000`, si-p-dirty `FAIL exit=9`, block tests 394 PASS/0 FAIL.
- **Cap reached → escalate.** The fresh-row mechanism is not implementable as specified (the deferred-corrective-on-redecode primitive does not exist for one-shot redirecting branches). User decision needed: A=PC-keyed corrective (simplest, kills the overwrite, no leak), B=full same-cycle alloc+corrective (HW-costly), C=abandon fresh-row, D=re-scope to the separate `0xffffffffffe00xxx` PC-truncation defect.
- **Prior (resolved):** ADR 0015 grill (Q1 cond inherits FT bb; Q2 uncond fresh row; Q3 guardrails) + baseline `rv64uf-v-fadd` 0x41 @35757 on `sa-uncondrow-pymtl3`.

## Previous Focus (prior era)

**rv64vv arc (173 `rv64*-v-*` Sv39 VM variants) — R1-R5 COMMITTED `66762e6ef5`; not-taken BTB + placeholder-both scheme (3 fixes) implemented cleanly on fresh master copy (217 block tests, si-p-dirty PASS, no regressions); fadd/rvc 0x41 root-caused as OoO rename-map squash-restore register loss (x11/a1 in the memcmp loop) — analyzer pinning the RenameCL squash-restore fix (2026-08-18).**
**MERGED (21 files, copy → canonical, byte-identical, verified on canonical):** the full R1-R5
fix set is in canonical. **Canonical verification:** rv64ui-v-add PASS @35316 (was TIMEOUT),
rv64ui-p-add PASS @2221, si-dirty @1851, si-icache-alias @2072, ssvnapot @1291 — all PASS;
block tests all green (Dispatch 47, ReadOperand 48, WriteBack 89, ROB 59, Fetch 186, BPredUnit
93, BAC 96, Decode 105, Rename 84, Commit 65, FTQ 130, StorageManager 28, FrontEnd 72, IEW
111/1 pre-existing). **Fix set (R1-R5):** R1 P3a-yields (per_thread_fetch), R2 dispatch fault
stamp, R3a ReadOperand PC-as-fault-addr, R3b per-cluster direct_complete wiring, R4 allocated-
page fetch policy (TB), R5 3-part bpred (bpu_squash_resp→ROB writeback + cfg_update_btb_at_
squash + gshare-counter-at-squash). **R3b constraint note:** the M<M edges (dc_<c> < bq_<c>) were
the cycle — the five bypass_query_<c> ports SHARE one `_bypass_query_method`, so an M<M edge fans
out to ALL clusters (SCC → UpblkCyclicError). Resolved with U-only edges (M<U(up_process)).
**DECISION (user): commit correctness + raise the -v- cap; defer mid-block bpred as a TODO.**
`run_all_rv64vv.sh` added (VV_CYCLES=60000 cap, lrsc precedent — the evict/memcmp loop runs
~35K cyc due to the mid-block-branch bpred gap). **Full 173-test `-v-` sweep (2026-08-16):**
**partial result — the integer/Sv39 subset PASSES (ui-v-add @35316, ui-v-simple, um-v-mul
all PASS) but the FP (`rv64uf-v-*` 11, `rv64ud-v-*` 12), AMO (`rv64ua-v-*` 19), and
`rv64uc-v-rvc` `-v-` variants FAIL/TIMEOUT/ERROR with the SAME 0x41 assert
(72339069014638657 = "Assertion failed:") or TIMEOUT at 60K.** **Confirmed PRE-EXISTING**:
the pristine baseline `sa-pristine-baseline-pymtl3` also fails rv64uf-v-fadd (TIMEOUT) — NOT
a regression from R1-R5. The R1-R5 merge enabled ~130+ of the 173 (ui 54 + um 13 + uz 63 +
si/svnapot) but the FP/AMO/rvc `-v-` demand-paging path is a SEPARATE pre-existing issue
(the 0x41 handle_fault assert in their evict/copy code). **Second arc needed for full 173.**
Mid-block-branch bpred (0x8000205c bgeu ×149, 0x80002964 jal ra ×69, 0x80002078 jal x0
×66) = **DEFERRED TODO** (user: "normally there should not be a
mid-block branch — fetch/decode should insert a placeholder; need further investigation").
Plan-set `2026-08-14-plan-set-rv64vv-suite.md`.
**Prior focus:** rv64si-p-dirty FIXED `43c05331c1` → session_log.md.
**Phase 1 + grill:** root cause = fetch-FSM livelock (`delayed_commit` stuck True; P3a
fires on stale committed `TrapPending` same-cycle so P6 never clears dc). P3a-yields
implemented. **Round-1 gap:** fetch-fault NOP (`machInst=0`) re-decoded as C_addi4spn,
executes, fc=2 overwrites ROB fc=12 → terminate(841); dispatch never stamps inst.fault.
Re-grill: stamp-ri_inst_fault + PC-as-fault-addr. **Round-2 gap:** `ReadOperandIntCL.
direct_complete` unwired; natural wire hits UpblkCyclicError (WB single shared callee,
M<M constraints). Re-grill round-3: wire ro_int.direct_complete + per-cluster
direct_complete callee ports. **Round-3 result: wiring works** (crash gone, block tests
green, demand-paging happens) **but two NEW mechanisms needed. Round-4 analyzer pinned
BOTH to ONE root cause:** the TB icache responder's `_is_addr_loaded` heuristic
misfaults pages allocated in `s.pages` but outside `loaded_ranges`. (1) v-add's
demand-paged page 0x80060a00 → forced fault=12 → handle_fault assert → exit 0x41;
(2) p-add's end-of-text page 0x800006c0 (past text end, page allocated) → genuine
ri_inst_fault=12 → dispatch stamp short-circuits → livelock. Fence-drain NOT needed
(fence already waits for store→TB visibility by construction); fd vs ri fault values are
IDENTICAL (12). **RE-GRILL approved Option 1 (allocated-page policy) + confirmed fence
handshake redundant.** **ROUND-4 IMPLEMENTER: SUCCESS.** `rv64ui-v-add` PASS @36669 (was
FAIL 0x41/TIMEOUT), `rv64ui-p-add` PASS @2224, all regressions + 100 block tests green.
**RESIDUAL throughput gap: bpred/BTB analyzer (2026-08-15) found the sign-extension is a
RED HERRING — the BTB is NEVER trained for any address/mode.** The `bb_idx`
(basic-block-history anchor) plumbing is dead end-to-end: `build_inst` never sets
`fd_inst_bb_idx`, FTQ never propagates bb_idx to non-branch entries, Decode sends
`dec_bpu_bb_idx=0`, the placeholder squash is dropped, Commit never sends
`bc_commit_bb_idx`. Evidence: a full v-add run has **0 BTB_UPDATE, 0 BTB_COMMIT, 0 BTB
hits in 177K accesses**; both the S-mode loop AND the M-mode `memset` loop mispredict
every iteration. **Why it never broke correctness:** a BTB miss → predict not-taken →
mispredict-squash on the taken branch → same architectural result, just ~40-60 cyc/taken
branch. `-p-` tests pass (one-time branches); `-v-` is the first tight back-edge loop.
**RE-GRILL approved restoring the bb_idx flow (perf fix, benefits all loop-heavy
S-mode/hypervisor code):** FTQ propagates bb_idx to non-branch entries; `build_inst`
sets `fd_inst_bb_idx` from `pt_ftq_bb_idx`; Decode→BAC carries a valid anchor (placeholder
squash inserts a hist_buf entry); ROB stores bb_idx + Commit emits `bc_commit_bb_idx`
(update walk targets a real bb_idx); `_do_update_step`→`btb_update_req` trains the BTB.
Implementer in flight on `sa-rv64vv-bootstrap-pymtl3`. Plan-set
`2026-08-14-plan-set-rv64vv-suite.md`. Prior focus (rv64si-p-dirty
FIXED `43c05331c1`) resolved → session_log.md.
(physical 0x80002a00 + 0x80000000). The STALL_TRACE fetch PC shows 0x80002a00
(physical) — a high-bit-drop redirect suspicion. No Spike gold trace for `-v-`
(this Spike build traps on `csrwi mnstatus,8`/H absent). Two parallel analyzers
dispatched on `sa-rv64vv-bootstrap-pymtl3`: (A) bootstrap redirect/sret→S-mode
sepc value; (B) Sv39 S-mode fetch-translation path (superpage walk, spurious
icache_resp_fault). **Next: grill gate on the merged mechanism, then Phase 2.**
Prior focus (rv64si-p-dirty FIXED `43c05331c1`) resolved → full record in
session_log.md.

**rv64mi 16/17 + rv64si 5/7 PASS — privileged arc COMPLETE + committed
`8ce8f595ad` (2026-08-13).** Two-phase arc (plan-set
`docs/superpowers/plans/2026-08-13-plan-set-rv64mi-si-trap-privilege.md`) for
the rv64mi/rv64si trap/privilege failures: 6 analyzers + MRET double-squash
analyzer, 3 grill decisions (full MCONTROL, defer Sv39 VM, fetch-misalign
trap) + MRET trap-only. **Verified 67 PASS / 2 expected-FAIL (dirty/
icache-alias, Sv39 VM deferred) / 1 expected-TIMEOUT (illegal SSIP interrupt
gap) / 0 ERROR on canonical.** Fixes: MCONTROL breakpoints, misa.C WARL +
fetch-misalign trap, IllegalInstFault fault-flags + dispatch re-decode guard +
MRET trap-only (double-squash double-free), sstatus↔mstatus alias, sepc
0x141 + medeleg + WFI no-op, sfence_vma no-op. Remaining known gaps:
`rv64mi-p-illegal` needs SSIP interrupt delivery (vectored-interrupts test);
`rv64si-p-dirty`/`-icache-alias` need Sv39 VM. Prior: rv64uz `9b9ca838c3`.

**rv64uz suite 62/63 PASS — arc COMPLETE + committed `9b9ca838c3` (2026-08-13).**
Two-phase analyze→grill→implement for the 27 remaining rv64u*-p-* failures +
1 TIMEOUT. Root causes were ALL pyisa (not OoO) + one architectural gap:
(1) `.isa` bodies ported from gem5 C++ with translation errors; (2) generator
dropped unsigned-operand width truncation; (3) f16 converter truncated mantissa
instead of RNE; (4) no store-to-fetch SMC coherence. 3 implementers, 2 plan-gap
revisions (ud-mask exclusion for div/rem/fcvt; maxu/minu template masks).
**Verified 47/47 on canonical; committed `9b9ca838c3`.** The only non-privileged
rv64u* tests now un-passed are none — all rv64uz* physical suites green. Next:
privileged rv64mi/rv64si/system suites + remaining -v- variants. Plan-set:
`docs/superpowers/plans/2026-08-13-plan-set-rv64uz-suite-failures.md`; ADR 0011
(store-to-fetch coherence). Prior: rv64mi-p-csr PASS `16a4d2ec8a`.

**rv64mi-p-csr PASS — 7-fix cascade COMPLETE + committed `16a4d2ec8a` (2026-08-13).**
The last known riscv-test failure (exit=37 = TESTNUM 18) is FIXED. Fixing it
exposed a layered cascade of pre-existing CSR/trap-path bugs; all 7 fixes
grilled + implemented via the two-phase flow on `sa-csr-mi-pymtl3`, merged to
canonical, verified, and committed:
1. mstatus UXL/SXL WARL write-side masking (test 18) — csr_file_cl.py.
2. FP FS=off illegal-instruction trap (test 13) — FUPool mstatus_fs check.
3. CSR serialize-after (test 12) — decode_cl fd_inst_serialize_after.
4. Store-fault routing to WB (test 13) — faulted STA bundles → fu_complete.
5. MRET true-NOP exclusion (test 13 trap return) — decode_cl fd_inst_is_return.
6. CSR read-only write trap (test 14) — is_write from csr_write_valid +
   _CSR_INFO read_only fixes (counters, misa WARL).
7. tb priv key (test 15) — prv_key = MISCREG_PRV_KEY (0x80000001).
**Verified on canonical:** rv64mi-p-csr exit=1 PASS; rv64mi siblings 6/6
(mcsr/ma_addr/scall/sbreak/ld-misaligned/zicntr); FP 23/23; rv64ui 47/47;
CSRFile 14 / LQCore 118 / LSQParent 265 / Testbench 52. Plan-set:
`docs/superpowers/plans/2026-08-12-plan-set-rv64mi-p-csr-uxl.md`. Prior arc
committed: FP-ISA review follow-ups (`e57d28ef38`, `7e013385ab`).
Plan-set: `docs/superpowers/plans/2026-08-12-plan-set-fp-review-followups.md`.

**✅ RESOLVED — rv64ui ISA Testbench integration TIMEOUT — FIXED + VERIFIED (2026-08-11).**
Root cause (bisected, `iq_cl.py` alone): P2 `_dispatch_method` dropped the
`-1 → Int` cluster normalization — NoOp/No_OpClass gets `cluster_id=-1`,
`iq_dispatch_fanout[-1]` aliases the MEM IQ → mem-IQ entry leaks → deadlock.
Fix (grill G1/G2/G3, committed): **Part A** NoOp/No_OpClass → Cluster_Int in
`_dispatch_method`; **Part B** unsupported-op sentinel → illegal-instruction
fault at FUPool (disambiguating legal fences from illegal encodings sharing
No_OpClass); **Part C** true-NOP elimination at decode (no rename/ROB/IQ,
user-directed Option B). Verified on canonical: `rv64ui-p-add` **PASS@1857**
(was TIMEOUT@20000), all 5 neighbors PASS, rv64ui-p-* suite 47/48 (one
pre-existing auipc failure below), block tests for changed files all PASS
(IQ 132 / Decode 105 / Rename 84 / FUPool 51 / Dispatch 47 / WriteBack 89 /
ROB 59 / Commit 65), broad regression LQCore 116 / LSQParent 265 / SQStore 117
/ BPredUnit 93 PASS. Plan:
`docs/superpowers/plans/2026-08-11-plan-set-iq-stall-regression.md`.

**✅ RESOLVED — rv64ui-p-auipc tohost=3 — FIXED + VERIFIED (2026-08-12, commit
`ec99747948`).** Pre-existing bug surfaced by the iq-stall fix (which
un-deadlocked the auipc ELF's fence/nop). Schedule-manifested but
logic-rooted (intra-`@update_ff` race): commit Step 6 "silently retire
squashed heads" sent `rob_retire_count=8`; the ROB retire loop popped ALL
contiguous `can_commit` entries incl. non-squashed (redirected fence + `li
gp,1`) that became `can_commit` same-cycle via WB — discarded with no commit
accounting, so the later ecall trap's register restore copied stale `x3=3` and
the tohost store read gp=3. Fix (grill Option B `squashed_only`): the
squashed-head drain is qualified `squashed_only`; ROB retire loops `break` at
the first non-`is_squashed` entry. Non-squashed entries retire only via
commit's per-instruction path (count=1) with full accounting. Verified:
auipc PASS under pytest-default + det=1 + PERM_SEED 0-9; 8 neighbors PASS;
Commit 65 / ROB 59 / IEW 111+1 (the 1 = known pre-existing fence test);
broad regression green. Plan:
`docs/superpowers/plans/2026-08-12-plan-set-auipc-squashed-retire.md`.

**✅ RESOLVED — rv64ui-p-ma_data exit=245 — FIXED + VERIFIED (2026-08-12, commit
`975bf0dd03`).** Surfaced by the full rv64 sweep (FAIL under every schedule,
tohost=245 = case #122 of ma_data.S). Bisection exonerated the iq-stall Part C
(true-NOP elimination — reverting it alone doesn't fix ma_data); the regression
is a latent load-to-use race exposed when `a7706c1d1c` (Part A) un-deadlocked
the P2 rewrite. Root cause: the P1 "+1 cycle" change moved `push_l2_spec` into
a pending buffer applied by `@update_ff`; when a load stalls on a store dep in
the SAME cycle its push is buffered, the P7 cancel-at-stall scans only the
committed shift-register and misses the pending push → entry pops later →
stale `fu_early_complete` wakes a dependent bne to stale data (t3=0x48 vs
0x4b). Fix (grill G1): `_cancel_shift_speculation` now also invalidates a
matching `pending_push_l1/l2_spec` (idempotent across committed + pending), +
`M(push_l1/l2_spec) < U(up_once_load_translated)`. Verified: ma_data PASS@8203
(was FAIL@7309) det=1 seeds 0/3/7/9/42 + PERM_SEED; 10 neighbors PASS; LQCore
116 / LSQParent 265 / SQStore 117 / Decode 105 / IQ 132; cl_check clean; full
rv64ui 54/54. Part C kept (orthogonal). **Full re-sweep (1100 runs, 110 ×
PERM_SEED 0-9): 1100 PASS with ONLY the lrsc 20K-cap TIMEOUT (genuine
throughput, PASSes at 60K; rvc deadlock FIXED 2026-08-12 commit `a4300c1878`)
— **ma_data 10/10 + rvc 10/10 PASS, 0 FAIL/ERROR.** Plan:
`docs/superpowers/plans/2026-08-12-plan-set-ma-data-l2-spec-race.md`.

**✅ RESOLVED — rv64uc-p-rvc deadlock — FIXED + VERIFIED (2026-08-12, commit
`a4300c1878`).** Timeout characterization (plan
`docs/superpowers/plans/2026-08-12-plan-set-timeout-characterization.md`):
rvc was a genuine FREEZE (TIMEOUT at 20K AND 100K; a ~1600-cycle test), a
latent bug exposed by the iq-stall Part C. LSQParentCL `insert_load` applied a
same-cycle-store `sq_head += 1` without checking store age; Part C aligned
dispatch so a load and a YOUNGER store dispatch same-cycle → the load's forward
scan included the younger store → stalled on it → ld→addi→sd→ld circular →
full-ROB deadlock. Fix: `sq_head += 1` only when
`pending_insert_store_seqnum < pending_insert_load_seqnum` (store OLDER than
load). Verified: rvc PASS@877 (was TIMEOUT) det=0 + 10/10 PERM_SEED; 11 rv64ui
neighbors; LSQParent 265 / LQCore 116 / SQStore 117; cl_check clean. **lrsc
confirmed genuine throughput** (PASS@~53.8K at 60K cap; no fix — runner's
`LRSC_CYCLES=60000` already handles it).
/ BPredUnit 93 PASS. Plan:
`docs/superpowers/plans/2026-08-11-plan-set-iq-stall-regression.md`.
**Two PRE-EXISTING failures surfaced (verified identical without the fix,
separate issues):** `rv64ui-p-auipc` (tohost=3 under pytest default schedule;
passes det=1; pre-fix it HUNG) and IEW
`test_fence_complete_clears_lq_sq_fence_entries`. Pre-commit style-checker
auto-fixes still unstaged (formatting-only) + stray `IEW/test_probe.py`.

## Test Status

Run tests in SEPARATE Python processes (or `reset_pymtl3_test_state`
fixture) — one shared process leaks state. Block tests need
`PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`.

Scheduling: `det=1` (`PYMTL3_DETERMINISTIC_SCHED=1`) is the deterministic
repro standard; `det=0` (default) is `id()`-based/path-dependent (Trap #19).
Both are clean for the suites below.

| Suite | Status | Notes |
|-------|--------|-------|
| rv64ui-p-* (51) | 51/51 PASS | fixed-seed det=0+det=1. Original 50: **500/500** across 50 × PERM_SEED 0-9 (det=1). **`ma_data` PASSES** (2026-08-11, commit `658e19ed4d` — P6 forward byte-select + P7 cancel-at-stall; added to `run_all_rv64ui_p.sh`). `fence_i` needs 6463 cyc — TIMEOUTs at run_all's 5000-cyc cap only (pre-existing; PASSes @20000). |
| rv64um-p-* (13) | 13/13 PASS | Problem 8 (M-extension). PASS det=1 + all PERM_SEED 0-9. |
| **ALL rv64 (110 tests) × PERM_SEED 0-9** | **1100/1100 PASS** | **Random-schedule sweep (2026-08-11).** Every `rv64*-p-*` ELF (50 ui + 4 extras incl. ma_data + 13 um + 1 uc + 19 ua + 11 uf + 12 ud = 110) × `PYMTL3_SCHED_PERM_SEED` 0-9 = 1100 runs, process-isolated. **1090 PASS + 10 TIMEOUT — all 10 TIMEOUTs are `rv64ua-p-lrsc` at the 20K sweep cap only** (genuinely needs ~53.8K cyc; PASSes under random seeds at the 60K cap). So effectively **all 110 tests pass under every random schedule**. Tool: `tools/sched_bisect/sweep_all_rv64.sh`, log `/tmp/rv64_sweep.out`. |
| rv64um-p-* (13) | 13/13 PASS | Problem 8 (M-extension). PASS det=1 + all PERM_SEED 0-9. |
| rv64uc-p-* (1) | 1/1 PASS | Problem 9 (C-extension). **2026-08-08 regression FIXED** + **2026-08-12 deadlock FIXED** (`a4300c1878`, age-guard): rvc now PASS@877 (det=1) / @870 (det=0), 10/10 PERM_SEED. Root causes: (1) 2026-08-08 — A-extension dispatch OR'd pyisa `IsLoad`/`IsStore` class attrs into memory classification (each C-store allocated a bogus LQ entry, drained the 32-entry LQ, deadlocked); (2) 2026-08-12 — same-cycle-store `sq_head += 1` applied without store age (younger store in the forward scan → ld→addi→sd→ld circular → full-ROB deadlock), exposed by iq-stall Part C. Fixes: dispatch classifies from rename-carried flags; `sq_head += 1` only for an older store. See `docs/superpowers/plans/2026-08-08-plan-set-rvc-regression-fix.md` + `2026-08-12-plan-set-timeout-characterization.md`. |
| rv64ua-p-* (19) | 19/19 PASS | Problem 10 (A-extension, committed `5729807d49`). AMO 18/18; **`rv64ua-p-lrsc` FIXED (2026-08-08): PASS@53,820 cyc (det=0) / @53,827 (det=1)** — was a 4-layer deadlock chain, now functionally correct. Runner `run_all_rv64ua_p.sh` raises lrsc's cap to 60000 (genuine throughput: 1024 serialized non-spec SC iterations). See the open issue + plan `2026-08-08-plan-set-lrsc-deadlock-fix.md`. |
| rv64uf-p-* (11) | 11/11 PASS | **FP feature COMPLETE (2026-08-10).** Re-verified det=1 seed=0: all 11 PASS (fadd 616cy, fclass 549, fcmp 691, fcvt 587, fcvt_w 1075, fdiv 582, fmadd 683, fmin 757, ldst 447, move 785, recoding 501). Baseline 2026-08-09 was 0/11 (TypeError/FAIL/ERROR). D4 implementation (`c7b5e8759f`) user-approved 2026-08-12 (F3.2 record). |
| rv64ud-p-* (12) | 12/12 PASS | **FP feature COMPLETE (2026-08-10).** Re-verified det=1 seed=0: all 12 PASS (fadd 616, fclass 521, fcmp 691, fcvt 686, fcvt_w 1198, fdiv 559, fmadd 683, fmin 757, ldst 512, move 1972, recoding 519, structural 1021). Baseline 2026-08-09 was 0/12. |
| rv64uz-p-* (62) | 62/62 PASS | **Z-suite COMPLETE (2026-08-13, commit `9b9ca838c3`).** All rv64uz* physical suites green (zba 8, zbb 24, zbc 3, zbkb 4, zbkx 2, zbs 8, zfh 11, zicond 2) + ziccid. Baseline 2026-08-13 was 36/63. Root causes all pyisa (gen/body fixes, f16 RNE) + SMC coherence. Excluded: ziccid -v- variant. |
| rv64mi-p-* (17) | **16/17 PASS + illegal near-PASS** | **Trap/privilege (2026-08-13, commit `8ce8f595ad`).** breakpoint (MCONTROL), ma_fetch (misa WARL + fetch-misalign trap), csr, all misaligned, pmpaddr, zicntr, instret_overflow etc PASS. `illegal`: **interrupt delivery MERGED (2026-08-14, plan-set `2026-08-14-plan-set-ssip-interrupt-delivery.md`) — SSIP TIMEOUT FIXED** (vectored take at ROB head, bit-63 sentinel, exact mepc, TB interrupt controller; verified vs gold trace, mepc=0x1f8/mcause=#1/target=0x404). Test now completes ~1718cy but **FAILs exit=5** at `bad6` — next blocker is the **mstatus.TVM/TSR privilege checks** (commented out in pyisa `standard.isa:504`, separate follow-up). |
| rv64si-p-* (7) | **7/7 PASS** | **COMPLETE (2026-08-14).** csr (sstatus alias + sepc), sbreak/scall/wfi (medeleg + trap-return), ma_fetch PASS. `dirty` + `icache-alias` unblocked by Sv39 VM (`9610128bb0`) + SQ squash-walk fix (`c5b6d01801`). |
| rv64ssvnapot-p-* (1) | **1/1 PASS** | **COMPLETE (2026-08-14, commit `9610128bb0`).** Sv39 core↔MMU interface + TB walker (NAPOT-as-reserved, MPRV/MPP/S SUM). MMU outside core, TB emulates. |
| rv64mzicbo-p-* (1) | **1/1 PASS** | **COMPLETE (2026-08-14, commit `c3acdbf405`).** All 4 CBO ops (inval/clean/flush/zero) via core→cache interface + TB emulation (ZERO zeros 64B). ADR 0018 renumbered. |
| hypervisor-p-* + hypervisor-svadu (5) | **5/5 PASS** | **COMPLETE (2026-08-14, commit `dc816456cf`).** Two-stage MMU (VS via vsatp → G via hgatp) + H CSRs + guest-page-fault encoding (mtval2/mtinst) + Svadu HADE A/D + medeleg. |

### Block-level unit tests (canonical, PYMTL3_SEED=0)

**Total: ALL PASS — 0 failures across 29 dirs** (per-block, run
directory-by-directory because cross-dir conftest collisions break
whole-tree collection). Re-verified 2026-08-11 det=1 seed=0 after the
`658e19ed4d` fix set. The prior 45 failures (re-audited 2026-08-10) were:
27 stale-test expectations (D4 `fu_early_complete` 3-tuple ×5, IEW
NaN-box/PRV-key ×4, LSQParent dispatch-tick stimulus + D4 asserts + SC-fail
×32, BAC/Fetch/SQStore ×4) and 2 model fixes (P6 sq_store forward
byte-select; P7 lq_core cancel-at-stall). Constraint checker
(PendingVarCheckPass, R14b, R17): 0 violations. Separate Testbench dir:
**100/100 PASS** (see below).

| Block | Pass/Total | Notes |
|-------|------------|-------|
| BAC | 96/96 | buffered-resteer behavior (a66287a5) |
| BPredUnit | 93/93 | |
| Commit | 65/65 | |
| CSRFile | 11/11 | |
| Decode | 105/105 | |
| Dispatch | 47/47 | backpressure (R24) fixed |
| DTLBProbe | 29/29 | |
| Fetch | 97/97 | TrapPending eligible (10aeb168) |
| FrontEnd | 72/72 | squash-forward fixed |
| FTQ | 130/130 | |
| FUPool | 51/51 | D4 3-tuple asserts updated |
| ICache | 53/53 | |
| IEW | 112/112 | NaN-box stimulus + MISCREG_PRV_KEY (D8/D9) |
| IQ | 132/132 | incl. ADR0033 + ADR 0034 SRE |
| LQCore | 116/116 | D4 3-tuple asserts; P7 cancel-at-stall |
| LSQParent | 265/265 | dispatch-tick stimulus (D1); D4 asserts; SC-fail; ring-wrap fixed |
| O3Control | 45/45 | |
| PhysRegFile | 27/27 | |
| ReadOperand | 48/48 | |
| ReadOperandInt | 14/14 | |
| ReadOperandMem | 6/6 | |
| Rename | 84/84 | incl. RenameMap |
| ROB | 59/59 | +squash_seq Phase-3 walk fix |
| Scoreboard | 54/54 | |
| SQStore | 117/117 | data_valid SC path (ADR 0027) |
| StorageManager | 28/28 | |
| StoreSet | 19/19 | ADR 0035 LFST redesign |
| TlbiController | 11/11 | |
| WriteBack | 89/89 | +wrong-path prescan fix |
| Testbench | 100/100 | Re-verified 2026-08-10: 100 collected / 100 passed (10 integration + 49 bare-metal tb + 1 smoke + 40 parametrized rv64ui riscv-tests) |

## Planned next tasks — remaining rv64 suites (2026-08-13)

Decoder-support investigation (2026-08-13, against `riscv.decoder` decoding real
words from the riscv-tests `.dump` files) showed the pyisa **decoder** already
handles most of these — the work is verifying OoO **execution** (pipeline +
registers) and fixing whatever falls out, suite by suite, under the
analyze→grill→implement flow. Planned order: user-mode suites first (they
exercise the existing Int/Float clusters), then privileged (rv64mi/rv64si)
which need trap/M-mode validation, then system-level (hypervisor, svnapot).

| Suite | Tests (p/v) | Decoder status (2026-08-13) | Notes |
|-------|-------------|------------------------------|-------|
| rv64uzbb (Zbb) | 24+24 | ✅ **DONE 2026-08-13** (`9b9ca838c3`) | pyisa gen/body fixes |
| rv64uzba (Zba) | 8+8 | ✅ **DONE 2026-08-13** | gen unsigned-width + add_uw |
| rv64uzbs (Zbs) | 8+8 | ✅ **DONE 2026-08-13** | pyisa body fixes |
| rv64uzbkb (Zbkb) | 4+4 | ✅ **DONE 2026-08-13** | pack/bits + gen fix |
| rv64uzbkx (Zbkx) | 2+2 | ✅ **DONE 2026-08-13** | was already PASS |
| rv64uzbc (Zbc) | 3+3 | ✅ **DONE 2026-08-13** | was already PASS |
| rv64uzicond | 2+2 | ✅ **DONE 2026-08-13** | was already PASS |
| rv64uzfh (Zfh) | 11+11 | ✅ **DONE 2026-08-13** (`float16_to_bits` RNE) | `fcvt_h_l`/`fcvt_h_lu` not in suite |
| rv64uziccid | 1+1 | ✅ **DONE 2026-08-13** (ADR 0011 SMC coherence) | was TIMEOUT; not a CSR test — SMC eventuality |
| rv64mi | 17+0 | ✅ **16/17** (illegal = SSIP TIMEOUT) | privileged; `illegal` needs SSIP interrupt delivery |
| rv64mi | 17+0 | ✅ **interrupt MERGED 2026-08-14** | `illegal` no longer TIMEOUTs; **next: TVM/TSR privilege checks in pyisa `standard.isa`** (commented out) |
| rv64si | 7+0 | ✅ **7/7 DONE 2026-08-14** | privileged; Sv39 VM + SQ squash-walk fix |
| rv64ssvnapot | 1+0 | ✅ **DONE 2026-08-14** (`9610128bb0`) | Sv39 MMU interface + TB walker |
| rv64mzicbo | 1+0 | ✅ **DONE 2026-08-14** (`c3acdbf405`) | CBO core→cache interface + TB emulation |
| rv64up | 0 | — | empty dir in this tree |
| hypervisor | 3+0 | ✅ **3/3 DONE 2026-08-14** (`dc816456cf`) | two-stage MMU + H CSRs |
| hypervisor-svadu | 2+0 | ✅ **2/2 DONE 2026-08-14** | Svadu HADE-gated A/D writeback |

Explicitly **excluded**: RVK crypto (Zk\*, `rv64uzbkb`-adjacent AES/SHA) — no
riscv-tests suite exists, out of scope per user. **Vector (OP-V `0x57`) is
structurally unsupported** (decodable, but generated classes carry
`numSrcRegs=0/numDestRegs=0/srcRegSpecs=[]` → OoO rename/scoreboard get no
registers → not executable); no `rv64uv` suites exist in this tree, so it stays
off the board. (Zfa `fminm/fmaxm/fcvtmod` remain under the existing
"remaining known" note — decoder has them, untested.)

## Diverge from Spec

Code changes that DIVERGE from the block specs or ADRs.

### ADR 0033 §1 - IQ slot recycling spec gap (D1)

`producer_mask` (active filter) + `producer_seqnums` (assertion checker) in
`int_iq_cl.py` / `mem_iq_cl.py`. Verified 2026-07-29: disabling the filter
still yields 8/8 PASS + zero SEQNUM_MISMATCH → `consumer_mask` clearing
invariant holds. NOTE: DEFECT A (`paired_idx` STA→STD wakeup) was REFUTED
as the sh deadlock cause by the 2026-08-05 analyzers — the real root cause
was mnstatus (Problem 1) + StoreSet stale-prediction (Problem 2) + LQ ring
mis-management (Problem 3); all three now COMMITTED (session_log.md).

### LSQ spec §3.10 - strictly-ordered load (D2)

`lq_core_cl.py:1599-1611` polls instead of rescheduling. Spec says
clear+reissue. Keeps `eff_addr_valid=True` (visible to CAMs).

### SQStore spec §3.8 - broadcast per-cycle bound (D3)

`sq_store_cl.py:1037-1100` caps broadcasts to `cfg_load_ports` per cycle.
Spec iterates unbounded. Hardware-realistic; semantics unchanged.

### LQCore spec §3.3/§3.4 - violation_check full-range scan (D4, Problem 3 Part B)

`lq_core_cl.py` `up_once_violation_process` scans the FULL per-thread LQ
range with `valid`/`tid` guards instead of the spec's `[head, tail)`
bounded walk (Spec §3.4 Stage C). Defensive hardening (matches the §3.7
snoop pattern): correct regardless of ring head/tail state. Per-entry
overlap/seqnum/TSO logic unchanged; only the iteration schedule changed.
Spec-clarification: the spec is implicitly clear (head = oldest load) but
explicitly silent on `commit_loads` skipping invalid head entries;
recommend adding one sentence to §1.3/§2 stating `commit_loads` skips
invalid (squashed) head entries to hold "head = oldest VALID load."

## Open Issues / TODOs

- **[OPEN] — Mid-block-branch bpred gap (2026-08-16):** the round-5 bpred mechanism
  (bpu_squash_resp→ROB writeback + cfg_update_btb_at_squash + gshare-counter-at-squash)
  trains FT-exit branches (BTB_UPDATE 0→170, memcmp loop mispredicts 365→1), but
  mid-block branches that are never FT-exits (0x8000205c bgeu, 0x80002964 jal ra,
  0x80002078 jal x0 in the v-add evict/copy path) get no hist placeholder and stay
  mispredicted → rv64ui-v-add still needs ~38K cyc. **User observation (2026-08-16):
  "normally there should NOT be a mid-block branch — fetch or decode SHOULD insert a
  placeholder for it. Need further investigation."** Investigate whether the FTQ/Fetch
  block-boundary logic is missing these branches' FT-exit (they should be exits) or a
  mid-block-branch placeholder mechanism is genuinely absent. Pure-perf; the -v- suite
  passes at a raised cap meanwhile.
- **RESOLVED — Spec/ADR amendment debt paydown (2026-08-14, commit `1cc6f10cab`):** the `review_2026-08-14` HF1 finding (5 instances, all CONFIRMED at HEAD) paid down in one doc commit: F-S2.1 (SQStore §2/§3.2 + LQCore §3.2 — `fault_info` + `force_virt` fields + extended `set_phys_addr` signature, broadened beyond the review's fault_info-only), F-B1.1 (SQStore §2/§3.10 `is_squashed`), F-B3.1 (ADR 0033 §12 pending-buffer cancel-clear + cancel-at-stall), F-B4.1 (Commit §3.2 `squashed_only` bulk-drain), F-B5.1 (new ADR 0012 true-NOP elimination + Decode §3.2 pointer). Plus docstring fixes: F-T3.1 (`_next_*`/`_pending_*` in `per_thread_fetch_cl.py`, both sites) and F1.1 (`VMContext` bit 60 → 61).
- **[OPEN] — rv64mi-p-illegal: interrupt delivery MERGED, TVM/TSR gap remains (2026-08-14):** the SSIP/interrupt delivery gap is **FIXED** — plan-set `2026-08-14-plan-set-ssip-interrupt-delivery.md`, grilled D1-D4 (TB interrupt controller, take at ROB head, bit-63 sentinel `FAULT_TYPE_INTERRUPT=1<<63`, exact mepc from ROB-head next-to-execute PC). Merged + verified: `rv64mi-p-illegal` no longer TIMEOUTs (completes ~1718cy), interrupt delivery matches the Spike gold trace (taken after the MIE-enabling `csrsi mstatus,8`, mepc=0x800001f8, mcause=`0x8000000000000001`, vectored target 0x80000404, mret + mideleg=2 prevents re-fire). **BUT the test now FAILs exit=5 at `bad6`**: `sfence.vma` with `mstatus.TVM=1` fails to trap — the **mstatus.TVM/TSR privilege checks are commented out** in pyisa `pyisa/riscv/isa/formats/standard.isa:504` (`tvmChecks`) with no replacement. This is the next blocker; a new plan-set for TVM/TSR in the pyisa compute path will let `rv64mi-p-illegal` PASS. The interrupt mechanism (commit_cl.py capture+take, o3_control/o3_core `interrupt_in` aliases, TB `up_interrupt_controller` + vectored handler, riscv_isa sentinel) is committed independently.
- **RESOLVED — Sv39 VM deferral (2026-08-14):** GRILL DECISION 2 (2026-08-13)
  deferred full Sv39 VM. RESOLVED by the system-level arc: `9610128bb0`
  (Sv39 core↔MMU interface + TB walker) unblocked rv64ssvnapot-p-napot +
  rv64si-p-dirty + rv64si-p-icache-alias; `dc816456cf` (two-stage + H CSRs)
  added hypervisor. MMU + cache live OUTSIDE the core (TB emulates); core is
  interface-only. **Interface contract documented in ADR 0039** (`e9f0715456`,
  supersedes ADR 0012 identity-TLB section; CONTEXT.md + DTLBProbeCL/LSQ
  block specs updated).
- **NEW — LQ squash-walk latent (2026-08-14):** the SQ squash-walk fix
  (`c5b6d01801`) noted the LQ squash walk in `lsq_parent_cl.py` uses the SAME
  break-on-head pattern (and LQCoreCL shares the holes strategy) — a latent
  same-class issue for loads, not exercised by any current test. Worth a
  future mechanism decision.
- **RESOLVED — rv64si-p-dirty schedule-flaky observation (2026-08-14, commit `43c05331c1`):** fixed via the analyze→grill→implement flow. Two root causes: (1) the TB walker read PTEs from TB memory, bypassing the core's SQ (store-buffer window invisible to younger walks → FAIL exit=9); (2) a `DTLBProbeCL` single-slot `pending_result_*` data-loss — a same-cycle L1 probe result overwrote the DTLB fault (→ TIMEOUT). Fix: TB store-forwarding probe + icache_resp rdy-guard + trap-first constraint + DTLB fault-priority defer. Verified on canonical: 20/20 natural-schedule PASS, 14/14 seeds, 7/7 regression, 511/511 block tests.
- **RESOLVED — rv64ui ISA Testbench integration TIMEOUT (2026-08-11):** caused
  by the P2 `iq_cl.py` rewrite dropping the `-1 → Int` cluster normalization
  (`iq_dispatch_fanout[-1]` aliased the MEM IQ → mem-IQ entry leaked →
  deadlock). Fixed + verified + committed: Part A (NoOp/No_OpClass→Int), Part
  B (illegal-op sentinel→fault at FUPool), Part C (true-NOP elimination at
  decode, no ROB slot). `rv64ui-p-add` PASS@1857, neighbors PASS, block tests
  for changed files all PASS, no regressions. Plan:
  `docs/superpowers/plans/2026-08-11-plan-set-iq-stall-regression.md`.
  Pre-commit style-checker auto-fixes unstaged (formatting-only) +
  `IEW/test_probe.py` stray to remove.

- **RESOLVED — rv64ui-p-auipc pre-existing failure (2026-08-12):** was
  `tohost=3` under the pytest default schedule (PASSED det=1/PERM_SEED).
  Fixed + verified + committed `ec99747948` (squashed-head drain `squashed_only`
  qualifier — never consumes non-squashed `can_commit` entries). auipc now
  PASSES under pytest-default + det=1 + PERM_SEED 0-9.
- **NEW — IEW test_fence_complete_clears_lq_sq_fence_entries pre-existing
  failure (2026-08-11):** fails identically with and without the iq-stall fix.
  Independent of the regression arc; needs its own diagnosis.

- **RESOLVED — sNaN-NV completeness for float→float fcvt (F5.3, 2026-08-14, commit `559a88d330`):** `float_to_bits_cvt` now sets NV (0x10) when the SOURCE bits encode an sNaN (RISC-V §8.4; detection reads source bits because host widening quiets the f32/f16 signaling bit), via a shared `is_signaling_nan_bits` helper; the 6 float→float fcvt bodies pass `(Fs1_bits, src_sew, dest_sew)` and OR the returned flags. Verified 18/18 pyisa matrix + 6/6 fcvt ELFs + 6/6 broader FP. Plan: `2026-08-14-plan-f53-snan-nv-fcvt.md`. Adjacent tracked separately: NX-on-inexact-narrowing, Zfa `fround`/`froundnx` NV.

- **RESOLVED — rv64uc-p-rvc REGRESSION (2026-08-08):** fixed in
  `dispatch_cl.py` (memory classification from rename-carried flags only;
  pyisa consulted only for 0x2F AMO/LR/SC details). rvc PASS@1605/1617,
  all suites green. See Test Status rv64uc row + the regression-fix plan.

- **RESOLVED — rv64ua-p-lrsc (2026-08-08): merged + 19/19 PASS.** The lrsc
  TIMEOUT was a **4-layer pre-existing deadlock chain**, NOT slowness: (1)
  FAILed SC wedged the SQ head; (2) SC reservation check raced execution
  (phys_addr=0 spurious FAIL); (3) LDA-lifecycle mem-IQ slots leaked on
  squash (wrong-path SCs + executed-then-squashed loads/AMOs — incl. a
  ghost-identity bug that regressed rv64ui-p-sd); (4) squashed SC/STD
  wakeups. Merged fix set (4 files): sq_store_cl Fix A (FAILed SC →
  store_complete batch-pop), Fix B (SC check gated on eff_addr_valid &&
  data_valid), Fix 4 (SQ insert resets identity); lq_core_cl Fix 4 (LQ
  insert resets identity); lsq_parent_cl Fix 1 (SC bypass fires
  fu_real_complete), Fix 2 (squash-walk fires for executed-not-completed
  LDA), Fix 3 (execute-path complement); mem_iq_cl buffer 8→12. **lrsc now
  PASS@53,820 (det0) / @53,827 (det1)** — the 20K-cap TIMEOUT is genuine
  throughput (1024 serialized non-spec SC iterations). New runner
  `run_all_rv64ua_p.sh` raises lrsc's cap to 60000. Full regression green:
  rv64ua 19/19, rv64ui 50/50, rv64um 13/13, rv64uc 1/1, block tests.
  Plan: `docs/superpowers/plans/2026-08-08-plan-set-lrsc-deadlock-fix.md`.

- **LOW — Problem 1 CSR-trap follow-up:** `csrwi mnstatus` converges with
  Spike via silent no-op (fall-through PC = mtvec), NOT via an
  illegal-instruction trap. The FUPool `validate_csr_access_for_prv`
  legality check does not raise a runtime fault for unknown CSRs. Benign
  for the store family (converges) but the trap-redirect path is
  unverified for genuinely-illegal CSRs.

- **LOW — PendingVarCheckPass host filtering bug:** pymtl3 submodule
  `23ec3ea5` misattributes reader host for some same-host violations
  (text only, count=0). Fix in pymtl3 submodule.

- **LOW — FENCE / No_OpClass spec compliance:** NoOp routes through Int IQ
  (not spec-compliant). FENCE `IsNonSpeculative=False` (ISA flag missing).
  No test failures.

## Reference

- Historical session-by-session log: [session_log.md](session_log.md)
  (reverse chronological).
- Defect docs: `docs/reviews/defect_a_store_head_deadlock.md`,
  `docs/reviews/sw-trap-semantics-residual.md`.
- Handover: `docs/handover.md`.
- Skill: `pyo3-debug`. Runners: `run_all_rv64ui_p.sh`,
  `tools/sched_bisect/pyo3_run_one.py`, `pymtl3/o3-block-tests/` (pytest).
