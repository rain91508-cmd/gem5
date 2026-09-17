# PyO3 CL Model - Project Status

> **History moved to** **[session\_log.md](session_log.md).** This file is a live
> status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

***

Last updated: 2026-09-16 (fv-strict campaign: Wave A merged+verified, Wave B in flight).

## Current Focus

**2026-09-16 — Task: clear ALL `cl_checker --fv-strict` violations for the CL model. DONE except 1 reported item: tree went 208 records/140 err/68 warn -> 1 err/0 warn, STAGED + INDEPENDENTLY VERIFIED.** Progress: **208 (140 err) → 152 records (91 err)**; 7 files merged+STAGED: `rename_cl` `storage_manager_cl` `per_thread_fetch_cl` `csr_file_cl` `write_back_cl` `read_operand_base_cl` `decode_cl`; each file individually `No violations found.`, **only 1 waiver added in total** (`sm:193 allow=R_VAR`, the `_pair_out` diag cell). Independent verification of Wave A = 44 OLD/NEW pairs, zero divergence (perms {1,2,3,7,11,42,99}, incl. `rv64si-p-icache-alias`/`fence_i` flush paths + `TRACE_D2R` stdout byte-identical). Policy amendments from the user this session: **P4b-AMENDED** — VAND-PAIR/`_pair_cur_max` and everything iterating that call log are DIAG → WAIVED, not restructured (but `R_FV*` rules never call `is_suppressed`, so an FV diag site still needs restructuring: `bac_cl:1015` R_FV02 is the one such case); **ROB squash ranges** — new `cfg_squash_ranges_max` (NOT rob_size) + **stall dispatch when full** + **release aligned with ROB release**, spec/ADR amendment first (analyzer `fv-rob-spec` dispatched for the exact predicate/bound proof/dispatch channel), so `rob_cl` implementation waits for the card. **§1.1 MANDATORY gate change** (measured, see plan-set §1.1): cycle COUNT is not an oracle on trap ELFs — unmodified code flips `rv64mi-p-illegal` 4376↔4390 run-to-run with an identical schedule hash, refuting the implementer's `DynamicSchedulePass` line-number story; the discriminating gate is the normalized **value stream** (`sed -E 's/ seq=[0-9]+//; s/=P[0-9]+/=P/g'`), which I re-verified myself = 0 diff on `illegal`/`dirty`/`lrsc` ×3 seeds while counts moved. Wave B in flight: `fv-sq` (state_sq R15/R_VAR = risky, aliasing), `fv-commit` (5 R17 resets + `open()` in up_commit + R20 waived), `fv-lsq` (13 sites/3 files, `FaultInfo`/`VMContext` per merged idiom), `fv-bpred` (7 files; R19/R26 callee-clears → `@update_ff` = the cycle-visibility question, gated by ADR-0042/43/44), `fv-bac` (waive diag + fix R_FV02 @1015). Side findings filed (plan-set §7): illegal-not-run-to-run-reproducible, `sa-*-pymtl3` conftest harness bug breaking ReadOperandInt/Mem, `per_thread_fetch_cl:649` phantom attribute. Note: whole-`o3/` checker run now exceeds 120 s (background it).

## Prior focus (complete — moved to session_log)

**2026-09-14 — `rv64uzbs-v-bclri` ERROR FIXED + VERIFIED + STAGED (uncommitted).** Full chain:
Name: "bclri-alloc". (1) **Orphan-checkpoint / hist:ck 1:1 fix** (grill-authorized check-all-before-any):
`bpred_unit_cl.py` gains an atomic pre-commit pool gate (`_sm_can_cover`+`_bpred_atomic_pool_gate`) that
rejects the whole predict before committing any alloc if a needed pool can't cover its per-path need
(cold=2hist+2ck, warm=1hist+1ck); `storage_manager_cl.py` gains `_count_free_available()`. Restores exact
1:1 (hist:ck alloc = 3636:3636), ck pool never pins. (2) **Residual TIMEOUT = SCHEDULING constraint, not a
liveness bug** (SCHED_BISECT-verified): missing `U<U` edge `U(<iq>.up_fu_early_complete) < U(lsq.up_bc_contribute)`
for all 5 IQ clusters in `o3_core_cl.py` — on bad perms the BC bus misses that cycle's completion so the
commit-walk release never fires → hist fills 63/64 → `hist_is_full()` early gate stalls an empty frontend.
Canonical VERIFIED-PASS: bclri PASS @18296 at perm 711016624 AND perm 0 (+ sweep 1-9), twin + 7 siblings +
guards (rvc/add/fadd-v) PASS, block suites no net-new. STAGED (index = last known good). Copy
`sa-bclri-alloc-pymtl3` kept (holds env-gated diagnostics + the not-merged `_ras_head` change). Plan-set
`2026-09-14-plan-set-bclri-alloc-budget.md`.

## Prior focus (complete — moved to session_log)

**2026-09-14 — debug15 P1 + P2 both FIXED, VERIFIED and COMMITTED on canonical.**
**P2 (rv64uzbb-v-clz) — FIXED + COMMITTED `e40d24ebb2`.** Root cause: `bpred_unit_cl.py::_complete_prediction`
cold-start `_own_ck` unbound (`cpred_chkpt_alloc_ghr` pool full → `RuntimeError` was swallowed →
`UnboundLocalError`). GRILLED fix: pool-full → BAC backpressure
(`BPUPredictResp(valid=False, bpu_hist_full=True)`, mirroring entry gate + hist-alloc-fail path),
`_own_ck=None` defensive. Spec-gap closed in BPredUnit_Block_Spec §3.1/§3.4. Canonical VERIFIED:
v-clz PASS@18278 (was ERROR), tc-p twin 1497, 10/10 targets/neighbors/guards PASS, block suites
15/177 (== baseline, no new).

**P1 (rv64mi-p-illegal) — FIXED + COMMITTED `5452e0027e`.** Full root-cause chain pinned:
0x1f8 (`jal x0,self`) self-loop allocates a hist row/iteration; every commit-origin Simple
(trap/CSPR serialize-after) squash carried bb_idx=-1 (commit defaults bc_bb_idx=-1 for
non-mispredict; BAC fallback `_next_last_valid_bb_idx` is only seeded by BTB-miss placeholder →
-1 for BTB-hit) → bpred `_bulk_squash_to` bb_idx<0 early-return released nothing → hist/ck pool
full → BAC hist_full stops fetch → frontend starves → TIMEOUT. **Fix:** commit_cl.py adds a
persistent per-thread latch `_state/_next_cmt_simple_bb_idx` capturing `head.robhi_bb_idx` at
trap/squashAfter SET time and charging it into `bc_bb_idx` at fire (correcting round-21's
"one -1 for another -1"); bac_cl (round-21, user-directed) no longer uses
`ftq_get_oldest_bpu_anchor` — uses bc_bb_idx + BAC-maintained `_next_last_valid_bb_idx` fallback.
Canonical VERIFIED: **rv64mi-p-illegal PASS exit=1 cycles=4358** (was TIMEOUT), rv64ui-p-add
PASS@2453 leaks=0. Env-gated leak probe `PYO3_LEAK_ASSERT` / round-6 assertion now reusable.

## Prior focus (M5 rounds 3-7, superseded — see session_log)
M5b REJECTED; reconstruction + two-sided restore explored; ADR-0015 supersession gap (decode placeholder); lifecycle spec; both primitives built (ROB re-point + BTB delivery diagnosed fine); rvc = fetch-geometry gap. **Superseded by the fetch-geometry + ROB-question analyses.**

## Prior focus (2026-09-08, complete — moved to session_log)

**2026-09-08 debug13 — `-v-` Sv39 timeout family: interim land VERIFIED on canonical + STAGED + COMMITTED `e974a3a55e`.** Root cause: pyisa hi-VA branch-taken sign bug at the Sv39 memcmp word-loop bound (`bgeu` VA `0xffffffffffe0212c`) → 200K TIMEOUTs. Site-B fix (standard.isa BOp 64-bit mask + clean regen) + ziccid-v per-test cap raise (ZICCID_CYCLES=270000). Canonical VERIFIED-PASS: sll@51,641, xperm4@31,373, ziccid-v@261,593, guards fmadd/rvc/lrsc all PASS. Full arc recorded in session_log.

**Committed:**
- **`13e71481c9`** — Problem A: single-owner atomic slot release (paired AMO/SC fix). `rv64ua-v-amoadd_d` + `rv64ua-v-lrsc` `[MEMIQ_SINGLEFIRE]` ERRORs fixed. Root cause: a paired atomic's LQ half + SQ half both fired `fu_real_complete` for the same shared mem-IQ slot in one tick, at the squash-walk SQ leg (Crash-1) and the `up_process` SQ-invalidate site (Crash-2). Fix: the LQ/LDA half owns an AMO's shared slot at BOTH sites (SQ side gated to `is_sc` only); SC is store-only so the SQ side owns SC's slot. ADR 0033 §9 addendum names the rule. Verified: p-lrsc 10/10 hashseed + 4/4 det-perm PASS, v-amoadd_d PASS, v-lrsc assert-free, block suites green.
- **`25b8d12ded`** — M-C: carry FIP ring across superseding squash. `rv64ua-v-lrsc` TIMEOUT fixed. Root cause: Commit cleared the FIP ring at 3 superseding-squash sites; ROB 6i's `reclaimed`-at-beat-production made the clear drop not-yet-drained newPhysRegs → Int free-list depletion (224→0) under the Sv39 trap storm. Fix: carry the ring (streaming drain + `cmt_fip_full`), plus revised leak-conservation asserts at the REAL discard sites. Verified: v-lrsc PASS @55,214 (det/perm 0-3), regressions green, suites 65/84/23/59. (Explains the broader -v timeout family.)
- **`eb798ef908`** — TB `_dcache_fwd_probe` byte-lane PTE-read correctness (from the earlier batch).

**HELD (documented, predictor-session):**
- **L1 (M-L1a)** — hi-VA B-type `branch_taken` unsigned-64 recompute. Correctness-real (fmadd-v wrong-data gone, byte-loop matches gold) but **deterministically regresses ziccid-v** (8/8 TIMEOUT @360K with L1 vs 4/4 PASS @184,484 without). User decision: HOLD (reverted from canonical; work preserved in `sa-l1-pyisa-branch-pymtl3/`).
- **M-A + M-B** — hist-pool backpressure + release-cadence. After 3 faithful implementer rounds, no mechanism meets the ziccid-v target without a regression; the revision (drop Part 1, keep P2+P3) still TIMEOUTs ziccid-v (a NEW FtqWait stall, hist=41, different from the pinned-pool) and fmadd-v in commit mode. **User decision: HOLD + document.** Part 1 proved unreachable for traps (one-slot squash-overwrite handshake + `bb_idx=-1`) and the regression source (fetch-resteer promotes a never-resolved branch). Spec-gaps tracked: BPU one-slot squash handshake, `bb_idx=-1` on commit-origin Simple, ADR-0015 causal story, `rv64si-p-dirty` independent defect.
- Both fmadd-v (128,940) and ziccid-v (184,484) PASS in the current tree WITHOUT M-A/M-B/L1.

## Current Focus

**2026-09-07 Block-test fixes from pyo3-ci report — BOTH MERGED + VERIFIED + STAGED.**
Two independent problems (plan-set
`docs/superpowers/plans/2026-09-07-plan-set-block-test-fixes.md`, user
grilled 2026-09-07):
1. **ro_inst_issued bare-tid: 15 stale tests fixed (test-only).** Model fires
   `ro_inst_issued(inst.tid)` (one arg, `read_operand_base_cl.py:475`);
   consumer `write_back_cl.py def method(tid)`. The ReadOperandInt/Mem
   conftests mocked `lambda seqnum, tid: None` and the ReadOperand producer
   tests asserted `(seqnum, tid)` — stale against the Phase-0/DEBT_PAYDOWN
   S1 bare-tid contract. Fixed: conftest mocks → `lambda tid: None`,
   producer asserts → `(inst.tid,)`. Stale-doc corrections:
   `ReadOperand_Block_Spec.md` §1.5 + ADR 0025 (bare-tid status note).
   VERIFIED on canonical: ReadOperand 48, ReadOperandInt 14, ReadOperandMem
   6, WriteBack 89, IEW 112 — all 0 failed.
2. **rv64ui-p-sw MEMIQ_SINGLEFIRE: genuine model bug fixed (scheduling
   constraint).** Root cause: the G1a squash-walk gate
   (`lsq_parent_cl.py up_squash_walk`) was ordered after `up_process` but
   NOT after `up_once_load_translated` — the forward-hit LDA completion
   writer (`lq_core_cl.py:2568` writes `completed=True` then fires
   `fu_real_complete`). Under a legal schedule the walk ran between them,
   read the not-yet-completed shared `completed` dict, fired
   `fu_real_complete`, then the real completion fired it again → genuine H2
   double-fire → unconditional `[MEMIQ_SINGLEFIRE]` assert. User approved
   after RAW-dependency verification (shallow-aliased dict objects make it a
   true same-cycle U<U write→read). Fix: `U(up_once_load_translated) <
   U(up_squash_walk)` added (lsq_parent_cl.py:2128) alongside the existing
   G1a constraint; ADR 0033 G1a text amended to name BOTH writers.
   VERIFIED on canonical (CI-equivalent mode): sw passes hashseeds 0-20
   (was 41/41 fire), LSQParent 265, LQCore 118, IQ 132, neighbors 8/8, zero
   cycle/pending-var.
Copies `sa-ro-inst-issued-tid-pymtl3`/`sa-sw-singlefire-pymtl3` deleted
after merge. STAGED (index = last known good).

**CI-robustness note (deferred, not part of this fix):** the block-test CI
job runs pytest with no det/perm env, so `PYO3_BASE_SEED=run_id` does NOT
reach the Testbench suite — the schedule is genuinely random per CI run,
which is how this sw failure slipped through local det+perm validation.
Consider setting `PYMTL3_DETERMINISTIC_SCHED=1` + a perm seed in the
block-test job (Trap #19 / SCHED_BISECT discipline).

## Current Focus

**2026-09-07 P3 round-5 (H2 single-fire) MERGED + VERIFIED + staged.** The user grilled the
MEMIQ_SINGLEFIRE finding to a sender-side root fix (single-owner release): G1a — squash walk
relocated to its own `@update_once` block constrained after `lq_core.up_process`, LQ gate reads
live `next_lq_A` completed (same-tick D-Cache completion wins, walk backs off); G2a — explicit
per-SQ `wb_done` marker set at SC-fail/SC-ack/AMO-completion release sites (reset at insert), SQ
walk gates on `not wb_done` (AMO slot freed at LQ-completion but SQ `completed` set later at
store-ack was the stale-identity mis-fire); G3 — single-fire duplication is now an unconditional
`assert` in mem_iq/int_iq §3c, MERGED TO CANONICAL. Canonical VERIFIED-PASS: the assert NEVER fires
on lrsc (was 13 double-fires), 8/8 ISA, AMO/LRSC tohost=1, 923/923 block tests (LSQParent 265,
LQCore 118, SQStore 117, FUPool 51, ROB 59, Commit 65, IEW 112, WriteBack 89, Dispatch 47), 3
schedule seeds. ADR 0033 round-4 amendment's H2 bullet updated to RESOLVED. Copy
`sa-iq-assert-pymtl3` deleted. NEXT: Phase 2 — P2 (sq_idx/lq_idx LSQ identity) → P4 (fence
placeholder ADR 0041) → P5 (store-set positional); full regression → remote farm.

**2026-09-06 P3 round-4 (drain invariant) MERGED + VERIFIED + COMMITTED `9d684b1726`.** The user-directed root fix for
the wakeup stale-delivery bug: Q16 force-ack FIRE deleted (liveness proven — acceleration only),
shift-register-clear half retained/narrowed to in-flight loads; Q13 squash walk gated on
`lda_issued and not completed`; Q12-for-LDA (squashed loads fire fu_real_complete at NOP-issue);
round-2 dispatch-time LQ identity deleted; early-complete seqnum receiver check deleted; mem_iq
§3d/§3g seqnum asserts demoted to flag+skip. Canonical VERIFIED-PASS (verification sub-agent): the
prior rv64ui-p-lw failure fixed, 8/8 ISA, 9 block suites (Dispatch back to 47), AMO/LRSC tohost=1,
zero MISMATCH/EAC_STALE/seqnum_mismatch_error/[LQ_FORCE_ACK]. ADR 0033 round-4 amendment appended
(drain invariant + §1 outcome + H2 deferred). Copy `sa-iq-assert-pymtl3` preserved (fix merged;
diagnostics kept in copy, not canonical). Staged. NEXT: commit, then Phase 2 (P2 LSQ identity →
P4 fence placeholder ADR 0041 → P5 store-set positional).

**2026-09-06 P1 rob_idx identity MERGED + VERIFIED + COMMITTED `b1be8cf9e6`.** ROB slot index is now
the instruction identity for all completion/recovery EQUALITY matches (rob_find, wb_rob_update+tid,
end_of_bb, fault-slots); rob_idx plumbed ROB alloc→rename→dispatch→IQ→issue/FU→LSQ→WB; seqnum kept
everywhere as diagnostic payload; age/arbitration/squash/checkpoint seqnums untouched (P6/P7/P8).
Verified on canonical: ROB 59, Commit 65, FUPool 51, Rename 84, Dispatch 47, O3Control 45, LQCore
118, SQStore 117, LSQParent 265, IEW 112, WriteBack 89, rv64ui-p ×6, amoadd_w tohost=1.

**Phase 0 regression FOUND & FIXED in the same round:** Phase 0's ro_inst_issued seqnum-param
removal missed 13 test call sites in test_write_back_cl.py → WriteBack 9F/80P since `d6411e6aaf`
(Phase 0's verification gate omitted the WriteBack suite). Worktree test at `d6411e6aaf^` confirmed
89P pre-Phase-0. Fixed (kwarg dropped), 89P. LESSON: verification gate must include every suite
whose files a change touches (test call sites included).

**P3 IQ assertion-demotion: PLAN GAP — premise falsified by experiment; analyzer round 2 done;
A/B grill PENDING user decision.** The early-complete seqnum check fires ~72×/6-test spread on
unmodified canonical: the fires come from the ADR 0033 §12 Q16 squash force-ack walk
(`force_ack_squashed_speculation`), NOT shift-register pops — never-executed loads carry (0,0)
default LQ identity (→ "dozens vs int slot 0"), completed loads carry already-freed IQ slots
(→ payload-older-than-occupant). The check is FUNCTIONAL on this path (suppressing variant-2
prevents acked-bit corruption on recycled slots → hang). Analyzer mechanism options:
(A) minimal — dispatch-time LQ identity + fire-gate completed loads + keep seqnum payload
(functional exception), or (B) IQ-local squash-drain ack (delete LQ walk; recommended — HW-clean,
P7 builds on it). Copy `sa-iq-assert-pymtl3` holds the analyzer diagnostics; implementer's faithful
P3 edits are there but NOT merged. Also: in-copy pytest mechanics — PYO3_PYMTL3_COPY is NOT
honored by pytest conftest; in-copy validation requires running pytest with test paths under the
copy dir (both P1/P3 implementers independently hit this).

## Current Focus

**2026-09-05 Task-2 config COMMITTED `64e2065b45` (cfg_train_mode knob) + RAW edge `d82b861905` + baseline `3e545373eb`.** (merged from origin/pycpu)
- **`d82b861905`**: the genuine decode→rename same-cycle RAW edge (`U(decode.up_dispatch) < U(rename.up_rename)`) — the schedule nondeterminism is FIXED (deterministic; 6/6 PERM_SEEDs converge to the correct-data-flow baseline 169,863; the faster 124,300 was a stale-read artifact).
- **`64e2065b45`**: the Task-2 cpred `cfg_train_mode` knob — **uniform-squash default** (squash arm always trains the counter; commit arm never) OR **commit option** (env `PYO3_CPRED_TRAIN_MODE=commit`; commit arm always trains; squash only GHR-replays). No per-branch split. User accepted squash-time pollution; new baselines: ziccid-v 279,975 (squash) / 185,369 (commit), rvc-v 34,149 (squash) / 60,643 (commit). Block tests updated to the uniform contract (BPredUnit 96). Spec `BPredUnit_Block_Spec` §3.4/§3.5.3 updated.
- **`3e545373eb`**: install-on-first-taken (ON by default) + M4 u64-PC + icache double-buffer.

**TWO OPEN follow-ups (remote regression will exercise the committed baseline):**
- commit-mode verification on the remote farm + full-suite sweep.
- The lrsc det=1 attribution (task #23) + any residual-#4 admission tuning.
Three model changes merged + committed for the ziccid-v residual-#4 work:
1. **Install-on-first-taken** (bpred_unit_cl.py `_btb_install_allowed`): cond branch installs on its
   FIRST actually-taken resolution (replaces the `cpred_counter_at>=2` wait). **ON by default**;
   `PYO3_INSTALL_ON_FIRST_TAKEN=0` disables (back to >=2 gate). Makes genuinely-taken short
   S-handler loop-backs self-admit (ziccid-v TIMEOUT→PASS under the pinned schedule).
2. **M4 u64-PC normalize** (fu_pool_cl.py `_fu_operand`): resolved redirect target normalized to
   u64 at the CL boundary (fixes the pyisa sign split; rvc-v 85K→~34K).
3. **I-Cache double-buffer** (per_thread_fetch_cl.py): `_pending_icache_buf_*` → proper
   `_next_`/`_state_` double-buffer (pure CL-discipline fix, behaviorally identical).
User is launching full remote-server-farm regression on this baseline.

**2026-09-05 seqnum-removal Phase 0 (baseline cleanup) DONE and VERIFIED.** Plan-set
`docs/superpowers/plans/2026-09-05-plan-set-seqnum-removal.md` (goal: all functional seqnum uses
replaced by hardware-friendly mechanisms; ADR 0041 written for fence/AQ/RL). Phase 0 implemented via
implementer sub-agent on copy `sa-phase0-cleanup-pymtl3`, merged to canonical, verification sub-agent
VERIFIED-PASS (FUPool 51, IEW+Commit 177, rv64ui-p add/bne/jal/lw/sd/fence_i 6/6, amoadd_w via
run_elf). Staged (git index = last known good): dead code (`_ins_seq`, `commit_last_committed_sn`),
unused `seqnum` params (fu_pool getUnit end-to-end, ro_inst_issued end-to-end), stale
literal-gated debug prints (rename _dbg_*, REN_CAP 2580, dispatch src_flat==214, read_operand
literal tuples) — 12 files, −130/+28, zero behavior change. Physreg-literal trace family
(P175/P180/...) deliberately KEPT (re-triggerable, not stale). Copy deleted. NEXT: Phase 1 — 1a
P1 rob_idx identity tags + 1b P3 IQ epoch tags (parallel, disjoint files). Note: BTB plan-gap
session (below) runs in parallel on its own copy; Phase 0 merge touched none of its files.

## Current Focus

**2026-09-06 BTB install→visibility 1-cycle fix MERGED + VERIFIED on canonical (staged, uncommitted).**
Root cause (round-2 analyzer): the M-form edge `U(up_bpu_comb) < M(s.btb_update_req)` was dead
scheduling code (GenDAGPass never sees helper-transitive calls — Trap #20), so BTB installs took 2
cycles to become visible and the N+1 post-redirect re-scan missed 36/36. Fix: explicit
`U(up_bpu_comb) < U(s.btb.up_process)` (bpred_unit_cl.py:888, sibling of cpred/ras). Validated in
copy `sa-btb-vis2-pymtl3`: BTBVIS delayed_apply=0 / access_hit_false=0 across det=0 AND all 10
PERM seeds; rv64ui-p spread 8/8 PASS; BPredUnit 96; loop self-loop first-hit 6→1 cyc. Canonical
verification: edge live in derived schedule (up_bpu_comb:60 → btb::up_process:63), spread 8/8
PASS (cycles within ±7 of copy), BPredUnit 96. STAGED (git add; commit pending user). Acceptance
metric for BTB changes = BTBVIS counters, NEVER cycles/cpred-mispred-squash (det=0 id() coin-flip
+ cadence race — see Open Issues). Deferred items in Open Issues.
## Current Focus

**`rv64ua-p-amoadd_d` RESOLVED (harness, no model change) — see session_log.
Now: `rv64uziccid-v-ziccid` two-phase debug.** Problem A turned out to be a
test-infra regression: the 2026-09-02 perf-counters commit made workers emit a
trailing `PERF <k=v,…>` line after `RESULT`, but three serial runners still did
`| tail -1` + `grep status=PASS` → every PASS misclassified as FAIL. Fixed
`run_all_rv64ua_p.sh`/`run_all_rv64ui_p.sh`/`run_all_rv64vv.sh` to the
whole-stdout + `grep '^RESULT '` pattern (matching the fixed CI runners),
appending `perf=` tokens. VERIFIED: rv64ua-p suite now PASS:19 FAIL:0 (was
PASS:0 FAIL:19). Problem B (ziccid-v) is a genuinely-open Sv39 issue; its
history is tangled across R5/R6/ADR0017/ADR0018 (ADR 0018 itself is
`Status: Proposed`). **Baseline CONFIRMED TIMEOUT on canonical**: `rv64uziccid-v-ziccid`
`status=TIMEOUT cycles=200000 exit=None wall=731.7s` (PYMTL3_SEED=0
PYTHONHASHSEED=0 det=0) — genuinely open. **Phase-1 analyzer COMPLETE (report in)** on copy
`sa-ziccid-v-pymtl3` (gold-trace-first vs `spike-traces/rv64uziccid-v-ziccid.trace`).
**Root cause:** ziccid-v retires architecturally identically to Spike (89,364 inst,
no divergence) but TIMEOUTs at 200K because Sv39 IPC collapses (0.26→0.075) in the
final `handle_trap` memcmp re-validation phase — a branch-mispredict squash storm.
gshare direction counter for memcmp's `beq` (0x2138, taken 511/512) is STUCK at 0
(measured cyc 145K/150K/155K) while the structurally-identical handle_fault loop
branch (0x2494) saturates at 3 → every memcmp iteration mispredicts. Affected:
`bpred_unit_cl.py` + `gshare_cl.py` training path for BTB-miss-origin / mid-FT
branches (mirror case of the 2026-09-02 P1 LRSC fix, on the TAKEN side). Fetch/PTE
path exonerated (R5/R6/ADR0017/18 not the cause).
**FLAGS → grill:** (a) even with the fix the analyzer projects ~352K cycles needed >
200K cap (cap/IPC hard decision); (b) spec-gap: BPredUnit_Block_Spec §3.5.3 does not
cover convergence for conditional branches that are never FT-exits.
Next: plan-set doc + grill gate.

**2026-09-02 UPDATE (grill round 1):** User requested detail; round-1 analyzer's
follow-up REFINED the root cause — the memcmp counter is NOT untrained, it is
saturated at 3 but at short GHRs (0x163/0x169); the predict lookup reads committed
GHR 0xfffff (counter 0) → **GHR train/lookup mismatch**, not an untrained counter.
User then gave a NEW hypothesis to analyze: "cpred/BTB trained at branch end 2-byte
address is correct; suspect the issue is with cpred PREDICT-TIME LOOKUP." **Round-2
analyzer COMPLETE — REDIRECTED the root cause** (supersedes round-1 GHR story):
memcmp branches ARE never cpred-looked-up (BAC only predicts on BTB hit; mid-FT
never-FT-exit branches get no predict_req — per-spec ADR-0014, NOT a lookup-key bug).
**Real squash driver = signed/unsigned PC compare at branch RESOLUTION**: pyisa
`compute()` `branch_taken = NPC != npc_val` with `rvSext` flips high-VA (bit63)
not-taken `npc_val` to negative → spuriously taken; FUPool compare
(`fu_pool_cl.py:1311-13`) compares negative `actual_target` vs masked-positive
`pred_target` → false mispredict EVERY memcmp bgeu iteration (not-taken 616/617).
Low-VA `-p-` never flips → passes. Fix: sign-consistent unsigned compare at the
pyisa↔CL boundary (mask both sides), pyisa `out/` is GENERATED (Trap #1 → `.isa`
source + regen). **FLAG A (cap ~352K > 200K) still open** → grill.

**2026-09-03 GRILL GATE PASSED — Phase 2 authorized.** User decisions: (1) **Fix in
FUPool compare (CL-only)** — mask `fu_pool_cl.py:1311-13` to unsigned on BOTH sides
(`actual_target & ((1<<64)-1)` == `pred_target & ((1<<64)-1)`); NO pyisa regen. (2)
**Raise ziccid-v cap to ~360K** (lrsc 60K precedent) so it can PASS + be verified.
Plan-set `2026-09-02-plan-set-ziccid-v-memcmp-bpred.md`. Implementer dispatched on
`sa-ziccid-v-pymtl3`.

**2026-09-03 FIX #1 MERGED + VERIFIED + STAGED.** Fix #1 (FUPool unsigned compare) merged
into canonical `fu_pool_cl.py:1311`, verified by sub-agent on canonical (regressions all
PASS: ziccid-p 14012, ui-p-add 2453, ui-p-sw 2418, uc-v-rvc 86408; FUPool block 51/51),
STAGED as the verified checkpoint. **Residual #2 analyzer DISPATCHED** (round-3, on a fresh
`sa-ziccid-v-pymtl3` copy that includes Fix #1): investigate the taken-side memcmp `beq
0x2138` convergence / BTB-admission / predict-lookup-reachability under ADR-0014 as a NEW
mechanism, plus an honest cycle-cost projection (is ziccid-v genuinely throughput-limited?).
**2026-09-03 ziccid-v RESIDUAL #2 — M1+M2 lrsc "regression" RESOLVED (no missing constraint).**
SCHED_BISECT FINAL: 14 distinct legal lrsc schedules under M1+M2 (perm 0-8, 10-14) → 14 PASS,
0 FAIL. The perm knob genuinely diverges orders (10 seeds → 10 distinct HQHASHes, flipping ~400-600
of 4,140 block-pairs) yet every perturbed order retires correctly (only benign 2-regime timing
variance: 89125 vs 114976). LSQ suspects already constrained. **NO missing M<U/U<U constraint or
update_once split exists.** The canonical TIMEOUT@200K is most consistent with a wall-clock/CI-
contention artifact or a one-off det=0 id-layout (the runner's wall-vs-cycle TIMEOUT conflation),
NOT a code/schedule defect. **M1+M2 is safe to re-merge** (it's a genuine fix; the "regression" was
harness). Awaiting decision on re-merge (Fix #1 already staged; M1+M2 + P3-guard both verified in
copies).

**2026-09-03 ziccid-v RESIDUAL #2 — M1+M2 MERGED into canonical (diagnostics stripped),
verification sub-agent dispatched.** M1+M2 was regression-free in the copy (BPredUnit 93/93,
ziccid-p 8332, ui-p-add 2414, uc-v-rvc 81739, ua-v-lrsc 76849) but the target still TIMEOUTs
@360K (plan gap #2 — residual moved downstream to BAC/FT-exit predict reachability: only ~16
predict_reqs / 8,713 iters once BTB-admitted). Per user decision, M1+M2 merged on its merits +
analyze #3 (the BAC/FT-exit residual) next. Awaiting canonical verification of M1+M2.

**2026-09-03 ziccid-v RESIDUAL #2 — M1+M2 AUTHORIZED + IMPLEMENTER DISPATCHED.** Round-3
analyzer root cause: taken-side memcmp `beq` counter NEVER updated — placeholder counter-train
gated on always-False `chkpt_valid` proxy (P3 record-all-idxs + ADR-0015 promote-in-place make
the placeholder inherit a LIVE row) → never BTB-installed → never predicted → ~50.8 cyc/iter,
100% mispredict on 8,713 iters. **User authorized M1+M2**: (M1) type-1 corrective cPred train
updates the counter when the branch had NO predict-time lookup (explicit `cPred_train_no_lookup`
flag replaces the proxy); (M2) `_do_update_step` placeholder-with-inherited-idx trains the
counter. Must not regress P1 lrsc. Projected ziccid-v PASS ~185-225K @360K (NOT throughput-limited).
Implementer dispatched on `sa-ziccid-v-pymtl3`.

**2026-09-03 NEW PROBLEM — `rv64ui-v-fence_i` TIMEOUT @200K (user-requested). ANALYZER COMPLETE.
TRUE deterministic (det=1) frontend livelock, NOT throughput-limited (completes @55556 on good
schedules ≪200K). Root cause: per-thread I-Cache linked buffer mutated in-place during the
combinational phase (CL-discipline violation) by multiple producers (demand, FTQ-peek, flush
re-request) whose allocation isn't kept in step with the per-cycle dispatch slot → entries
Allocated-but-never-dispatched → `_icache_buf_has_pending()` blocks re-fetch of the just-
invalidated SMC (fence.i body) line → fetch stalls. det=0 is flaky (CI flake source); det=1
repros 100%. Affected: `per_thread_fetch_cl.py` + `fetch_cl.py` + ordering constraints. Mechanism
options (A) scheduling constraints [SCHED_BISECT] / (B) finish double-buffering / (C) widen
request handoff. Spec-gap: §2.6/ADR-0011 no allocate-vs-dispatch contract. Plan-set
`2026-09-03-plan-set-fencei-v-icache-alloc-dispatch.md`.
**fence_i GRILL SEQUENCE (2026-09-03): Option (B) double-buffer AUTHORIZED → implementer REFUTED
it (root cause is NOT the icache buffer — every entry IS dispatched; the freeze is a Fetch-FSM
issue).** Causal source CONFIRMED: the trap + squash are ONE `sret` commit event (sepc=0x2a14)
split across two dispatch cycles — P3 (trap_pending) self-inflictedly clobbers the same sret's
Squashing transient → `delayed_commit` stranded → the legit 0x2a14 insn-page-fault never surfaces
→ fetch spin. **GRILL: Defer P3 while Squashing (R1-style) AUTHORIZED. Implementer dispatched** on
`sa-fencei-v-pymtl3` (P3 must not overwrite Squashing-with-delayed_commit). P3-guard applied,
verification in flight.
**DOUBLE-BUFFER (separate, on its own merits): VERIFIED as a real CL-discipline violation**
(`_pending_icache_buf_*` mutated in-place by @update_once producers, NEVER committed to `_state_*`
via @update_ff despite the file header's own discipline statement at :21-24). User: apply it on its
own merits, **SEQUENCED AFTER the P3-guard lands** (same file). Dedicated implementer to follow.

**O3 可扩展性能计数器 + CI 采集 — COMPLETE (2 commits: `2a369990b8`, `446f6f7ac6`)。**
1. **模型侧 (task #2, `2a369990b8`)**: 在每个 owning block 加 `_state_perf_*` 计数器,testbench
   (O3CoreBareMetalTbCL) 通过 registry (`pymtl3/o3/perf_counters.py`,13 counters) 在 halt 时打印
   `PERF_COUNTERS` block。VERIFIED on canonical: lrsc PASS @51346 cyc (LR 1039/SC 1042/squashes 819/
   store-violations 37),add PASS @2453; BPredUnit 93/93,FrontEnd 72/72,Testbench 100/100。
   store-violation 计数修名 `state_perf_store_violation` → `_state_perf_store_violation`(TB 读对齐)。
2. **CI 采集 (task #3, `446f6f7ac6`)**: worker 在 RESULT 行后发一行 `PERF <k=v,...>`;两个 runner
   捕获完整 stdout、抽出 RESULT+PERF、每测试单行附加 `perf=` token(保持 atomic one-line-per-test);
   `make_ci_report.py` 新增 `--out-perf-tsv` 写**独立** `pyo3-perf-counters.tsv`(每 counter 一列,
   O3 ISA 测试一行,registry-driven);主 `pyo3-ci-results.tsv` 8 列不变(CI gate awk $2 不受影响);
   MD 报告加 "Performance counters" section;ci-tests.yaml + publish_ci_report.sh 挂 4th release asset。

Ready for next task.

## Test Status

**M1 — StoreSet 依赖释放门控修复,已合入 canonical(STAGED,2026-09-01)。**
`sq_store_cl.py` 广播门控追加 `eff_addr_valid and data_valid`(恢复 SQStoreCL §3.8
条件)。副本验证 p-lrsc violation 1007→57(↓94%)、cycles 54572→28844、ON/OFF 显著
不同、sw 零回归;canonical 合并后块测试 StoreSet 19/SQStore 117/LSQParent 265/
LQCore 118 全绿。用户裁决:只合 storeset,fetch 侧由并行会话负责。**已知耦合**:
M1 单独存在时 p/v lrsc 会 TIMEOUT(触发既有潜伏 fetch/decode bug:数据字节误解码 →
毒化 redirect → fault 被 discarded-drain 吞掉),待并行会话 fetch 修复合入 master 后
由用户触发复测。plan-set: `docs/superpowers/plans/2026-08-31-plan-set-storeset-squash-reduction.md`。

**rv64uc-p-rvc FIXED + committed (`f270ad69df`).** **`-v-`** **Sv39 livelock class
DIAGNOSED but implementation BLOCKED by grill-timeout (2026-08-31).** Two-phase
workflow round 1 (commit-side wrong-path guard) PROVEN WRONG; round 2 root cause:
0x4ffe is an architecturally **correct** redirect (Spike also retires `addi
a1,a1,1` at `0x4ffe`, gold line 12488) — the real bug is an **Sv39 instruction-TLB
fault-RECOVERY failure**: after `handle_fault` maps page 0x4fc0 and `sret`
returns to `0x4ffe`, the ITLB holds a stale negative/fault entry, so the refetch
never translates → livelock (`scause=0xc`, `stval=0x4fc0`). Proposed mechanism:
sfence.vma/fence.i must invalidate the ITLB entry + ICache re-probe must yield an
`itlb_resp_valid` completion. This is a NEW mechanism with a **spec-gap** (ITLB
re-map recovery contract unspecified); per user instruction "stop if the grill
gate times out", implementation is **halted awaiting user direction**. No
canonical code change. Plan-set
`2026-08-31-plan-set-vv-sv39-fetch-fault-livelock.md`. Previous focus (rvc -p-)
in session\_log.md.

Run tests in SEPARATE Python processes (or `reset_pymtl3_test_state` fixture) —
one shared process leaks state. Block tests need
`PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`.

Scheduling: `det=1` (`PYMTL3_DETERMINISTIC_SCHED=1`) is the deterministic repro
standard; `det=0` is `id()`-based/path-dependent (Trap #19).

**All rows below were re-run on 2026-08-31** on canonical `aa4c9f9a3e`
(= lrsc Revision 7 `c0098f384b` + script updates), `PYMTL3_SEED=0
PYTHONHASHSEED=0`, `det` unset (=0), parallel `-j 8` on 16 cores. Cycle counts
are only quoted where that sweep recorded them; the parallel runners printed
wall-seconds then, and now also emit `cyc=<n>` per PASS line.

**2026-09-02 CI 复测 (HEAD `277d631e1d` 之后,ADR0018+M1 合入后) — 3 项回归全修 + VERIFIED on canonical (STAGED, 未 commit):**
- **rv64ua-p-\* (19):** 19/19 PASS — **lrsc FIXED** (was TIMEOUT@60K, now PASS @51346 cyc)。P1(bpred/gshare)。
- **`-v-` 系统性 exit=841:** FIXED — P2 within-line fetch-fault surfacing (per_thread_fetch_cl.py)。
  VERIFIED: rv64ua-v-lrsc PASS(136162)、rv64uf-v-fadd PASS(110284)、rv64uc-v-rvc PASS(113454)。
- **FrontEnd 块测试:** FIXED — P3 stale-test (test-only), 72 passed / 0 failed。
- 回归: rv64ui-p-add/sw PASS (零回归)。
- 行数 2026-08-31 表为上一状态;本会话新增验证如上。

| Suite                       | Result (2026-08-31) | Prev. | Notes                                                                                                                                                                                                                                        |
| --------------------------- | ------------------- | ----- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| rv64ui-p-\* (54)            | **54/54 PASS**      | 54/54 | auipc + rvc regressions fixed (`5e47c902e6`); fence\_i/ld\_st hold.                                                                                                                                                                          |
| rv64um-p-\* (13)            | **13/13 PASS**      | 13/13 | <br />                                                                                                                                                                                                                                       |
| rv64uc-p-\* (1)             | **1/1 PASS**        | 1/1   | **rvc FIXED (2026-08-31): predictor indexing granularity (cfg\_inst\_shift=1) + true-width BTB training. exit=1 @1227 cyc, 2 runs.** Was FAIL\@1319 exit=1343.                                                                               |
| rv64ua-p-\* (19)            | **19/19 PASS**      | 19/19 | **lrsc PASS** (222 s wall, 60K cap) — Revision 7 re-verified in machine mode.                                                                                                                                                                |
| rv64uf-p-\* (11)            | **11/11 PASS**      | 11/11 | FP feature COMPLETE.                                                                                                                                                                                                                         |
| rv64ud-p-\* (12)            | **12/12 PASS**      | 12/12 | FP feature COMPLETE.                                                                                                                                                                                                                         |
| rv64uz-p-\* (63)            | **63/63 PASS**      | 63/63 | Z-suite COMPLETE (`9b9ca838c3`); uziccid-p passes (only its `-v-` twin fails).                                                                                                                                                               |
| rv64mi-p-\* (17)            | **17/17 PASS**      | 17/17 | illegal + ma\_fetch + breakpoint all PASS.                                                                                                                                                                                                   |
| rv64si-p-\* (7)             | **7/7 PASS**        | 7/7   | dirty + icache-alias PASS.                                                                                                                                                                                                                   |
| rv64ssvnapot-p-\* (1)       | **1/1 PASS**        | 1/1   | Sv39 MMU interface + TB walker (`9610128bb0`).                                                                                                                                                                                               |
| rv64mzicbo-p-\* (1)         | **1/1 PASS**        | 1/1   | CBO ops via core→cache interface (`c3acdbf405`).                                                                                                                                                                                             |
| hypervisor-p-\* + svadu (5) | **5/5 PASS**        | 5/5   | `*_hs` variants hold (ROB-head trap-gen, medeleg delegation).                                                                                                                                                                                |
| rv64ui-v-\* (54)            | **53/54 PASS** ⚠    | 53/54 | **REGRESSION: ld\_st FAIL, tohost=`0x0101000000000041`** **@30531 cycles.** Was PASS\@97129 at the raised cap. add/addw det=0 still PASS.                                                                                                    |
| rv64um-v-\* (13)            | **13/13 PASS**      | 13/13 | M-suite under VM.                                                                                                                                                                                                                            |
| rv64uc-v-\* (1)             | **0/1 TIMEOUT** ⚠   | 1/1   | **v-rvc still stalls (2026-08-31): deterministic no-commit stall at seq=22804, kernel VA 0xffffffffffe00150 — known** **`-v-`** **Sv39 livelock class (see ziccid-v), separate from the fixed** **`-p-`** **BTB aliasing.** Was PASS\@70584. |
| rv64ua-v-\* (19)            | **19/19 PASS**      | 19/19 | **lrsc PASS** (491 s wall at the 200K cap) — Revision 7 re-verified under Sv39.                                                                                                                                                              |
| rv64uf-v-\* (11)            | **11/11 PASS**      | 11/11 | fadd + fcvt\_w within the 200K cap.                                                                                                                                                                                                          |
| rv64ud-v-\* (12)            | **12/12 PASS**      | 12/12 | fcvt\_w within the 200K cap.                                                                                                                                                                                                                 |
| rv64uz\*-v-\* (63)          | **62/63 PASS**      | 62/63 | uziccid-v-ziccid TIMEOUT again (705 s, 200K cap) — unchanged known bug, still open.                                                                                                                                                          |

**`-v-`** **root cause (2026-08-25): cpred/gshare checkpoint StorageManager leak —
MERGED + VERIFIED on canonical.** Old sweep (36/105 PASS, 64 ERROR) ERRORs were
`StorageManager: no free entries (depth=64)` from the checkpoint release-starve,
NOT page-walk traffic (REFUTED by analyzers). Fix in `bpred_unit_cl.py` (Part 1
endBlocked mispredict-as-block-end release + Part 2 checkpoint-full backpressure).
**CAP NOTE:** `run_all_vv_80000.sh` runs the whole `-v-` suite at
`VV_CYCLES=200000` (it was 80000 when the note above was written) to cover the
slow Sv39 tail — fcvt\_w, ma\_data, fadd, rvc. Whether 200K is enough is exactly
what the two `-v-` regressions above are now questioning.

**Full sweep 2026-08-31 (canonical** **`aa4c9f9a3e`,** **`run_regression_status.sh`** **+
`run_all_vv_80000.sh`, PYMTL3\_SEED=0 PYTHONHASHSEED=0, parallel** **`-j 8`):
`-p-`** **203/204 (1 FAIL: uc-p-rvc — now FIXED, see above) and** **`-v-`** **170/173
(1 FAIL: ui-v-ld\_st, 2 TIMEOUT: uc-v-rvc, uziccid-v-ziccid); block tests 2279
passed / 5 failed.**
Both lrsc tests PASS in both modes — the Revision 7 fix held under re-sweep.
Prior sweeps for context: 2026-08-25 204/204 `-p-`; 2026-08-27 `-p-` 204/204 and
`-v-` 171/173 (lrsc + ziccid, since fixed/known). Earlier narrative in
`session_log.md`.

### Block-level unit tests (canonical, PYMTL3\_SEED=0)

**2026-08-31 re-sweep: 2279 passed / 5 failed** — all 5 diagnosed as STALE TESTS and
fixed (merged + verified on canonical): **now 2284/2284 PASS.** The 5 were:

- `LSQParent/test_lsq_parent_cl.py` — 3 SC-path tests
  (`TestN2DecodeInfoAtInsert::test_sc_fast_complete_path_via_parent`,
  `TestEndToEndIntegration::test_e2e_sc_failure_fast_complete`,
  `TestEndToEndIntegration::test_e2e_ll_sc_success`): stale — drove `commit_stores`
  but lrsc Revision 6 made SC SQ `canWB` RELEASE-ONLY (set only by
  `non_spec_release`). Updated to drive `nonSpecInstReady(seqnum=...)`.

- `O3Control/test_o3_control_cl.py` — 2 squash-propagation tests
  (`TestBackwardBusPropagation::test_squash_reaches_rename`,
  `test_squash_seqnum_reaches_rename`): oversensitive — asserted transient rename
  Squashing status that exits within one tick (walk completes in one beat).
  Updated to assert `commit.get_bc_rename_squash(0) is True` (bus signal).

Post-fix canonical verification (one pytest process per suite dir): LSQParent 265 /
O3Control 45 / SQStore 117 / LQCore 118 / Commit 65 / ROB 59 / Rename 84 — all PASS.
Details in plan-set `2026-08-31-plan-set-block-test-stale-fix-sc-squash.md` +
`session_log.md`.

Everything else is green, including every dir the lrsc merge touched:
ROB 59 / Rename 84 / Commit 65 / SQStore 117 / LQCore 118 / WriteBack 89 = 532
passed (SQStore incl. the 6b `clear_youngest_pointer` mock + Rev-6 release-only
tests; ROB incl. the 3 walk tests). All 4 stale-test fixes listed below still
pass — note the two O3Control ones there (`test_fault_sets_trap_pending`,
`test_squash_walk_bridge_activated`) are DIFFERENT tests from the two
squash-propagation failures above.

**Runner note:** 5 of the 30 dirs (`Dispatch`, `IEW`, `IQ`, `ReadOperandInt`,
`ReadOperandMem`) have **no** **`pytest.ini`**, so anything that filters on that file
silently skips them (311 tests). Run per-dir with
`python3 -m pytest -q -p no:pymtl3 -p no:hypothesis` to cover all 30 uniformly;
that is what the `pyo3-block-tests` CI job does.
The 4 previously-failing tests are fixed:

- FUPool `test_end_to_end_fadds_through_fupool` — stale test updated
  (stamp `mstatus_fs=DIRTY` per ReadOperandBaseCL Execute-time capture)

- IEW `test_csr_read_returns_misa_default` — stale test updated
  (assert `MISA_DEFAULT` 0x...112D per Fetch\_Block\_Spec §2.5 GRILL
  DECISION 3)

- O3Control `test_fault_sets_trap_pending` — stale test updated (assert
  the 1-cycle TrapPending transient per Commit\_Block\_Spec §3.6)

- O3Control `test_squash_walk_bridge_activated` — **real model bug**
  (cold-start squash CAM-miss double-alloc) fixed with a boot checkpoint
  (slot 0 seeded at reset; plan-set
  `2026-08-25-plan-set-block-test-stale-fixes.md`)

IEW `test_branch_cluster_has_dedicated_fus` updated for NumFUs\_Branch 2→3
(ADR 0040 CSR SFU).

## Diverge from Spec

Code changes that DIVERGE from the block specs or ADRs.

### ADR 0033 §1 - IQ slot recycling spec gap (D1)

`producer_mask` (active filter) + `producer_seqnums` (assertion checker) in
`int_iq_cl.py` / `mem_iq_cl.py`. Verified 2026-07-29: disabling the filter
still yields 8/8 PASS + zero SEQNUM\_MISMATCH.

### LSQ spec §3.10 - strictly-ordered load (D2)

`lq_core_cl.py:1599-1611` polls instead of rescheduling. Spec says
clear+reissue. Keeps `eff_addr_valid=True` (visible to CAMs).

### SQStore spec §3.8 - broadcast per-cycle bound (D3)

`sq_store_cl.py:1037-1100` caps broadcasts to `cfg_load_ports` per cycle.
Spec iterates unbounded. Hardware-realistic; semantics unchanged.

### LQCore spec §3.3/§3.4 - violation\_check full-range scan (D4)

`lq_core_cl.py` `up_once_violation_process` scans the FULL per-thread LQ
range with `valid`/`tid` guards instead of the spec's `[head, tail)` bounded
walk. Defensive hardening; per-entry overlap/seqnum/TSO logic unchanged.

### ADR 0040 - CSR SFU vs Commit\_Block\_Spec §3.6

The spec says Commit calls `do_ecall()/do_mret()/do_sret()/do_wfi()` directly;
the model places the trap semantics in the CSR SFU's compute (the instruction
executes there, Commit retires the fault) — functionally equivalent,
hardware-faithful. Recommend a one-line spec amendment.

## Working copies (sa-\*-pymtl3)

Per-problem copies created by `tools/make_pymtl3_copy.sh` — NOT canonical, NOT
committed. Canonical is always the source of truth; copies are reference/debug
state.

| Copy                | Holds                                                 | What's in it                                                                                                                                                                                                                           |
| ------------------- | ----------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `sa-vv-lrsc-pymtl3` | **MERGED + COMMITTED (2026-08-31,** **`c0098f384b`)** | The full lrsc mechanism stack (6a/6b/6c/6i/6j + Revision 7) is MERGED + VERIFIED + COMMITTED in canonical `pymtl3/o3/`. Copy DELETED (problem complete). History: plan-set `2026-08-27-plan-set-vv-lrsc-ziccid.md` + `session_log.md`. |

**Merge discipline:** sub-agents work only in copies; canonical is edited only
by the main agent after a verified merge. Copies are deleted after a problem's
fix is verified+merged.

## Open Issues / TODOs
- **[OPEN, 2026-09-16 — measured, latent, independent of the fv-strict work] — FIXC hand-off arms are silently DROPPED when two corrective squashes land before a predict.** `bpred_unit_cl.py` `_pending_vfx_pend[tid]` is a single-slot hand-off (arm 1, consume 0). Measured overwrite counts: `rv64ui-v-lb` 24/350 arms, `rv64ui-p-bne` 54/108, `rv64ui-p-jalr` 45/69, `rv64mi-p-illegal` 33/114. Of the overwritten arms, most in bne/jalr carry a resolved GHR that **no later consumed arm ever carries** (independently re-verified from the event stream: bne 11/18 lost, jalr 13/15 lost, v-lb 4/24 lost — values e.g. 7, 31, 255, 1023, 947081). So FIXC's stated intent ("the *next* prediction gives the new BB its own row checkpointed with the resolved GHR") is silently skipped whenever two corrective squashes intervene before a predict (inter-arm gap 2–28 ticks, well past the 1-tick absorption window). The overwriting arm is NOT always equivalent. Not caused by, and not fixed by, the fv-strict cleanup — it exists at HEAD-1 too. Needs its own debug round: decide whether the slot should be a small queue (or the arm should merge into the newest unresolved value) and re-baseline the BPU tests.
- **[OPEN, 2026-09-16 — vfx_pend refactor feasibility: MEASURED, refactor is free] — the last fv-strict error (`bpred_unit_cl.py:563` R_VAR `_pending_vfx_pend`) can be fixed properly instead of waived.** Measured on 6 ELFs × 3 seeds (analyzer `fv-vfx`, artifacts `/tmp/fv-vfx/`): **same-tick arm→consume = 0 in all 19 profiling runs**, min arm→consume gap = 1 tick (v-lb histogram {1:86, 2:220, …65:1}). So an ff-registered hand-off (arm writes `_next_vfx_pend`; `@update_ff` commits `_state_vfx_pend`; consumer reads `_state_` and clears via a `next_` write) re-times an **empty class** — confirmed by a faithful Option-A emulation (18/18 runs: cycle counts + perf-counter hashes byte-identical, `same_tick_rule_fired=0`) and a decision-level diff (12/12 runs identical on every `BPUPredictResp` + squash field). ⚠️ Distinguish this from an *over-deferring* emulation (gives the next predict a 1-tick delay) which DOES change behavior (v-lb 27631→51010) — that is not Option A. Effect-readback distance measured: write→read min 15 / median 40 ticks, 0 same-tick. Ordering is pinned by a **direct implicit WR<RD edge** (`up_tick` pos 60 → `up_bpu_comb` pos 63; absent from `all_U_U_constraints` and from `constraint_objs`, synthesized by `GenDAGPass._process_value_constraints`) — NOT a scheduler tie-break, and confirmed stable under `PYMTL3_DETERMINISTIC_SCHED=0`. Coverage caveat: 6 bare-metal single-thread ELFs, no `bpu_latency=2`, no OOO/TAGE config, and the same-tick class is *unexercised* rather than proven impossible.
- **[OPEN, 2026-09-15 — found by fv-ptf, deliberately NOT fixed here] — `drain_ifc` rdy references a nonexistent attribute.** `per_thread_fetch_cl.py:649` `rdy=lambda: s._state_pending_fetch_queue_count > 0` — the real var is `s._state_fetch_queue_count` (declared 362/393/449, committed 573); a missing attribute on a Component DOES raise `AttributeError` (verified on the installed pymtl3). Reachability: the only caller `fetch_cl.py:828` sits behind `pt.get_fetch_queue_size() > 0`, and that getter returns `_pending_fetch_queue_count` (2348-2349), which CAN be >0 — so the hazard is live if anything evaluates the port's `rdy` (pymtl3 consults `rdy` from the constraint-check/trace machinery, not from `__call__`, which is a bare `s.method(...)`). Not checker-flagged (R20 inspects only pending-var references). Fixing it converts a latent crash into a live guard = a behavior change, so it does NOT belong in an fv-strict batch. Needs its own debug round: pin down whether `rdy` is ever evaluated on this port (and why 186 Fetch + the ISA suite never surface it), then rename-vs-remove-port.
- **[OPEN, 2026-09-15 — audit round] — module-level FUNCTIONAL mutable state across o3 blocks.** `train-combined` root-caused `bpred_unit_cl.py::_VFX_PEND` (FIXC hand-off) to cross-instance state poisoning block-test CI ordering (fixed per-instance this round). bpred_unit_cl.py is now clean (verified only functional module dict); OTHER blocks unexamined. Audit: grep all `pymtl3/o3/*.py` for module-level mutable containers (dicts/lists) read/written from CL methods (exclude IntEnum/consts/factories/diag-only env-gated) and convert or file per instance. Diagnostic-only dicts (PYO3_*-gated) are exempt but should be named in the inventory.
- **[FIXED 2026-09-15] — the 2 `test_combined_training_pipeline` reds were NOT stale tests**: MODEL bug (module-level `_VFX_PEND` leaking across BPredUnitCL instances; poisoner pair = perf-mispredict + placeholder tests ending on unresolved corrective squash; deterministic residue, analyzer-proven; suite-only-clear probe → 96/96). Fix = per-instance component state + cold-at-reset (plan-set ROUND 2; user "model fix + audit issue"). The 2026-09-14/15 "34/0 green" claim was per-FILE ordering luck.
- **[FIXED 2026-09-15] — third failure in that run: `rv64ui-v-lb` TIMEOUT** → resolved (Current Focus `v-lb-timeout`, ADR-0044; STAGED). The 2 BPredUnit train-cl reds above REMAIN OPEN.
- **[OPEN, 2026-09-15 — constraint audit round (ADR-0044 consequence)] — the bclri-era precedent edges `U(<iq>.up_fu_early_complete) < U(lsq.up_bc_contribute)` ×5 order a literal `pass` marker block** (`int_iq_cl.py:1071-1074` — the real work moved into `_fu_early_complete_method`), so they are dead-node tie-breaks in the Trap-#20 sense, not verified RAW edges. The GHR cleanup was done correctly for v-lb-timeout (the 4 RAW-true `SM.up_process < bac.up_tick` edges were landed INSTEAD of the cosmetic bisection winner); this item covers the bclri precedent itself + re-auditing its bclri@711016624 dependence before any removal.
- **[OPEN, 2026-09-15] — latent assert exposure in 2-cycle BPU mode:** `_bpred_atomic_pool_gate` covers the predict ENTRY, but 2-cycle mode's stage-2 completion lands in `up_bpu_comb` a cycle later (outside the entry gate's cover window). No config uses latency 2 (default 1) and the block suites' 2-cycle tests passed (assert never fired) — but if latency-2 is ever enabled, re-derive cover for the stage-2 allocs.
- **[OPEN, 2026-09-15 — pyo3-ci @ `6d98dbae71` still red on 2 BPredUnit block tests]** `test_bpu_update_train_cl.TestBPUTrainPipeline::test_combined_training_pipeline` (AssertionError cycle 12: should be not-taken) + `::test_combined_training_pipeline_commit_mode` (cycle 2) — despite the 2026-09-14/15 "34/0 green" claim; the lazy-successor redesign apparently re-broke (or CI caught) `train_combined`, and block-test CI runs with a RANDOM schedule (no det/perm env — known CI-robustness note above). Needs a debug-flow round. Third failure in that run (`rv64ui-v-lb` TIMEOUT) is FIXED — see above.
- **[INCOMPLETE, 2026-09-11] — ADR-0023 bundle landing (previous Current Focus):** the bundle + perf-counter-honesty fix is now **COMMITTED as `460efd022e`** (10 model files; diagnostics stripped; `bpred_unit_cl.py` hand-rebuild after the strip accident is the merge-hygiene risk — diff against a known-good tree before trusting). Still-open follow-ups from that focus are the pre-existing entries below: stale block tests (user-approved red), the ~2.3x perf gap (**this session's Phase-1 target**), the ziccid-v TIMEOUT, and the BUG-2 `head_ready` design gap. The `sa-bb-lifecycle-pymtl3` evidence copy was **deleted**; `sa-vand-*` are its replacement.
- **[RESOLVED 2026-09-14 — 18 of ~20 ADR-0023-left-red block tests REWRITTEN (test-only), MERGED + VERIFIED + STAGED]** — see Current Focus + plan-set `2026-09-14-plan-set-block-test-ci-audit.md`. Only the finding-C alloc-buffer-full set remains red (REAL model hist-cap undersizing; see the bclri Current Focus + the alloc-full OPEN entry above/below). Classes fixed: BAC squash_to anchor source(7) + end_pc exclusive(2), BPredUnit placeholder/drain/BTB-skip/combined-train(5), FrontEnd placeholder/btb-miss(4).
- **[RESOLVED 2026-09-14/15 — the block-test portion of the alloc-buffer-full cluster was ILLEGAL-HARNESS + stale tests; all now GREEN]** — 8 block tests that crashed `StorageManager: alloc buffer full` were driven with 2 predicts/cycle (no `sim_tick`, violating the 1-predict/cycle contract) → re-paced; plus 2 stale RAS-timing tests + 5 stale row-count asserts (pre-ADR-0023 `==2` → `==3`). All verified green on canonical (BPredUnit 34/0, BAC 96/0, Fetch 89/0, FrontEnd 72/0). **OPEN remainder: only the 4 real-rv64ui-p Testbench ISA CRASHES (addw/sltiu/srai/sub) are a genuine composed-model coalescing (predict own+target + resolve-promote = 3 allocs/cyc > cap 2) — finding C, owned by the parallel `sa-bclri-alloc-pymtl3` session.** Model hist SM cap `cfg_max_allocs_per_cycle=max(threads*2,2)=2` (`bpred_unit_cl.py:510`); recommended raise to `threads*2+threads`(=3)/`threads*4`. Do NOT mask via test edits. Plan-set `2026-09-14-plan-set-block-test-ci-audit.md`. **FOLLOW-UP (bclri session): the merged bclri fix (atomic pre-commit pool gate + the 5 `U<U` IQ-complete→BC scheduling edges) attacks this exact composed-model coalescing; re-verify the 4 real-rv64ui-p Testbench ISA rows (addw/sltiu/srai/sub) on canonical with the fix staged — likely now PASS without any cap raise.**
- **[RESOLVED 2026-09-12 — `rv64ui-v-and` 2.40× regression FIXED and MERGED to canonical (uncommitted)]** — the ADR-0023 landing was 2.40× slower than `12a023909b` (47772 vs 19901). **Landed fix = ADR 0042 (conditional-only GHR advance + checkpoint payload = the register's post-event value) + the round-2 route-1 in-place checkpoint heal.** Result: **20874 cycles PASS**, `all_squashes` **367** (baseline 412, HEAD 949). Canonical is byte-identical to the verified work copy; LF; `py_compile` clean; no diagnostics carried over. **Root cause (line level):** `o3/gshare_cl.py::_lookup_req_method` changed the cond checkpoint payload from `s._state_ghr[tid]` (the exact value the predict-time index uses) to `(s._state_ghr[tid] << 1) | (counters[idx] >= 2)`, so the squash-time train index and the predict-time read index were computed from two GHRs merely *assumed* equal — measured **79.4 %** (12125/15266) disagreement, and a fixed point (`ghr == (ckghr<<1)|1`) on the dominant loop branch; the counter at the read index was never trained (0 in 99.8 % of lookups) ⇒ 637 extra DirectCond corrective squashes. **Round 2's load-bearing finding:** a corrective squash releases the row E pre-allocated for its successor, so the refetched block re-owned E's own row and inherited E's BB-start GHR (one advance too old, 680/812 = 84 %); the fix heals that inherited checkpoint **in place** (reuse the slot, write the live GHR through StorageManager `write_entry`; no fresh alloc ⇒ no pool leak; no submodule state written from the parent's `@update_once`). Evidence: `docs/superpowers/plans/2026-09-11-plan-set-vand-perf.md` §7/§8/§8.2 + `docs/reviews/review_2026-09-11-vand-checkpoint-ghr-source.md`. **Residual (non-blocking):** cond `eq=1` is 84.8 % not 100 % (102 one-advance + 46 dangling-slot); counter reconciliation 130+283=413 vs the 637 DirectCond census. **Refuted, do not re-chase:** BTB install drops (0/694), BAC hist-full stall (0.9 %), FTQ-empty-while-fetch-wants (0 cycles), the "942 decode-origin squashes" arithmetic (really 27), checkpoint-slot recycling (720/720 clean), the promotion path as the dominant cost (198/922), and the "45451 pre-scheme / 23839" baselines (drifted-tree artifacts). **Open:** remote-farm full suite; ADR-0014's missing `btb_hit` gate on `cpred_lookup_req`.
- **[OPEN, regression — user-accepted] — `rv64uziccid-v-ziccid` TIMEOUTs on BOTH perms after the landing (2026-09-11):** pre-merge canonical PASSED@261593 (perm 373326939) and PASSED (perm 0); the landed tree TIMEOUTs@270K on both. Accepted as part of the land-all decision; tracked here so it is not lost.
- **[OPEN, design-gap] — BUG-2 (`head_ready` vs `head_valid` stall gate) (2026-09-11):** the fetch head-invalid stall gates on `pt_ftq_head_valid`, but the spec's own `ftq_head_ready = (status != INVALID and count > 0)` is the correct signal (the FTQ has a documented 1-cycle SM read bubble where `head_valid` drops with an entry present — canonical has it too, 3607 cycles). Bridging the bubble was attempted and REVERTED: forwarding the bubble entry regresses in all four single-state variants (resteer 1→3476 / 1→39; the no-latch control returns 1488 fabricated `end=0x0` events) because the bubble head predates a same-cycle squash clear. **Needs a design decision (BAC re-push a fresh head, or widen the `head_valid` window), not a patch.** Spec gaps: Fetch_Block_Spec §2.11 has no `Running && FTQ empty → FtqWait` row, and no rule for a branch INTERIOR to a branch FT.
- **[SUPERSEDED 2026-09-12 — see the RESOLVED entry above]** — the `sa-bb-lifecycle-pymtl3` bundle measured ~2.3× slower than pre-regression canonical on `rv64ui-v-and` (46140 vs 19901) and was reported to break `rv64uziccid-v-ziccid` (TIMEOUT@270K where committed canonical PASSES@261593). The byte-exact attribution that followed traced the cycle gap to the checkpoint payload / row-inheritance defect fixed by ADR 0042 (canonical now 20874 PASS), **not** to the bundle's FT-end / placeholder items — which is exactly why the forward bisect showed two *substitute* levers (G4 alone = +83 %, {G1,G2} alone = +90 %, non-additive). The ziccid TIMEOUT was measured on a bundle copy whose `up_btb` LRU-commit line differed from canonical; with the fix landed, ziccid is **to be re-checked on the remote farm** rather than treated as a live local regression. The `bpred_unit_cl.py` hand-rebuild concern is also settled: the merged file is the verified copy's content, `py_compile` clean. Full arc: session_log 2026-09-10 → 2026-09-12.
- **[LATENT-CORRECTNESS, user-flagged 2026-09-08] — canonical ziccid-v green rests on a silently-wrong memcmp.** The pyisa hi-VA branch-taken sign bug (rvSext negative NPC vs unsigned npc_val) makes the Sv39 handle_trap memcmp word-loop bound `bgeu@0xffffffffffe0212c` resolve spuriously-taken 100% → each memcmp truncates to ~54 words → returns a wrong "not-equal" that handle_trap tolerates → ziccid-v PASSes @184,484 on a wrong result. The (architecturally-correct, gold-matching) pyisa fix makes memcmp run its full 512-word loop, which the model's mid-block-loop throughput can't retire in 220K → the "regression" that blocks the fix. Holding the pyisa fix to protect ziccid-v preserves a latent wrong-result path. See plan-set `2026-09-08-plan-set-vv-timeout-family.md`. The fix-regime crawl completing at a raised cap is being measured.
- **[OPEN, spec-gap] — BPredUnit_Block_Spec §3.6 install→visibility timing (2026-09-06):**
  §3.6 "BTB is updated immediately so subsequent predictions for this PC hit" is unqualified —
  should state the invariant (install@N visible to access@N+1, guaranteed by the explicit
  U<U edge; M-form edges are dead for helper-called methods, Trap #20). Also document
  `cfg_updateBTBAtSquash=True` construct default vs `params.py:119 UpdateBTBAtSquash=False`.
- **[OPEN, perf-analysis] — commit/backward-bus cadence race → det=0 bimodality (2026-09-06):**
  fast regime (commit every cycle: 9,10,11,12..) vs slow regime (every OTHER cycle: 9,0,10,0..)
  coin-flips on id()/path tie-breaks of unconstrained pairs (write_back/chkpt/dtlb_probe vs BPU
  dispatch group; branch_iq::up_process vs fu_pool::up_fire_completions). Makes cycles and
  cpred-mispred-squash unusable as regression gates; pollutes Task-2-style schedule-divergence
  analysis. Future analyzer round (Task-2 adjacent).
- **[LOW, cleanup] — four dead M-form edges (2026-09-06):** `U(up_bpu_comb) < M(...)` on
  `cpred.update_hist_req`/`cpred.train_req`/`cpred.squash_to_req`/`btb_update_req` generate no
  ordering (helper-only calls, Trap #20); cpred/ras behavior is covered by the explicit U<U edges.
  Annotate or remove — needs PendingVarCheckPass baseline check (grill: annotate vs delete).
- **[LOW, test-infra] — combined block-suite runs fail on fresh copies (2026-09-06):** running
  `pytest Fetch FrontEnd ICache` in one process on ANY fresh sa-* copy fails 75/311 identically
  (`FetchCL` missing `fetch_to_decode` at frontend_cl.py:131); per-suite runs are clean and the
  canonical tree passes combined. First seen on the BTB-visibility copies; pre-existing, not
  caused by any model change.

- **\[RESOLVED, Task 2] — cpred counter-training mode config (2026-09-05, committed `64e2065b45`):**
  the schedule nondeterminism root (wrong-path counter pollution — counters never rolled back on
  squash, so the committed table diverged on the same retired stream) is addressed by a
  `cfg_train_mode` knob on GshareCL/BPredUnitCL: **uniform-squash default** (squash arm always
  trains; commit arm never) OR **commit option** (env `PYO3_CPRED_TRAIN_MODE=commit`). No per-branch
  split. User ACCEPTED squash-time pollution; the commit mode is the deterministic/pure alternative
  (committed table = fn of retired stream). New baselines (canonical): ziccid-v 279,975 (squash) /
  185,369 (commit); rvc-v 34,149 (squash) / 60,643 (commit); block tests updated to the uniform
  contract (BPredUnit 96). The decode→rename RAW edge (`d82b861905`) separately fixed the schedule
  bimodality (deterministic at the correct-data-flow baseline 169,863 under the prior split). Spec
  `BPredUnit_Block_Spec` §3.4/§3.5.3 updated. **Remaining:** full-suite + commit-mode verification
  on the remote regression farm.

- **\[OPEN, residual-#4 admission] — install-on-first-taken churn vs M5 GHR-coherence (2026-09-05):**
  install-on-first-taken (committed `3e545373eb`, ON by default) makes ziccid-v PASS but inflates
  rvc-v +81% / p-ziccid +65% (measured, schedule-bimodality). Root analysis: the stable loop-back
  beq is coherent (trains/predicts at 0xfffff); the +81% is force-installing inherently-
  unpredictable trip-count exits (bgeu 0x212c, 1-in-1674) + final-phase handler churn. Candidate:
  M5 (align the no-lookup discovery squash-train to the committed/lookup GHR) + do NOT broadly
  install short-period exits. ALSO the lrsc det=1 regression attribution (task #23) — does the
  merged M4/dblbuf/proto regress rv64ua-v-lrsc?

- **\[TODO, perf/HW-realism] — ADR 0029 aq/rl dispatch bar-scan (2026-08-29):**
  `is_load_barred`/`is_store_barred` (lsq\_parent\_cl.py:1017-1057, consumed at
  the LSQ dispatch `:1587`/`:1753`) enforce aq/rl/fence ordering by FULL-array
  polling per pending dispatch slot (valid ∧ older-seqnum ∧ flag ∧ ¬completed),
  and a barred op occupies the SINGLE pending insert slot
  (`pending_insert_load`/`pending_insert_store`), backpressuring all younger
  same-type ops at the FU→LSQ handoff. Functionally correct, but too costly and
  not HW-realizable as-is (unbounded-scan CAM per slot per cycle). Optimization
  TODO (e.g. completion-count/vector mechanism). No current test failure.

- **\[OPEN,** **`-v-`** **only, BLOCKED on grill] — Sv39 DATA-path demand-paging
  recovery (2026-08-31):** `rv64uc-v-rvc` and `rv64uziccid-v-ziccid` livelock
  (`scause=0xc`, `stval=0x4fc0`). Four analysis rounds converged to R5:
  R1 commit-guard (wrong), R2 ITLB-invalidate (no TB object), R3 HADE writeback
  (HADE=0 correct), R4 PTE store-visibility (disproven — walker DOES see the
  store and fetch recovers correctly, delivering `addi x11,x0,0` at 0x4ffe).
  **R5 (live): the core stalls on the DATA access of the recovered code** — a
  DATA-path demand-paging / store-page-fault-recovery gap (`_sv39_walk` D-branch,
  dcache store-response / ROB single-slot), matching Spike's continued execution.
  The earlier DTLB "clean" (no negative cache, ADR 0039) did NOT cover this
  data-side demand-paging. Plan-set
  `2026-08-31-plan-set-vv-sv39-fetch-fault-livelock.md`; copy
  `sa-vv-storeloop-pymtl3` (COH/PTEV diagnostics) kept for R5 analysis.

- **\[OPEN, REGRESSION] — rv64ui-v-ld\_st FAIL (2026-08-31 re-sweep):** exit-code
  read back as 72339069014638657 (tohost `0x0101000000000041` — a data/pointer
  value, not a tohost write) at 30531 cycles; previously PASS\@97129 at the raised
  cap. Distinct from the rvc/ITLB failures (different value, different test),
  though all three showed up in the same sweep. Not diagnosed.

- **\[SUPERSEDED — see ITLB above] — rv64uziccid-v-ziccid residual TIMEOUT
  (2026-08-29 hypothesis):** the older ADR 0011 store-flush hypothesis
  (`handle_fault` store-loop; flush invalidating fetch buffers each iteration)
  was **REFUTED** by the 2026-08-31 two-phase analysis (flush ON/OFF reproduce
  the identical stall). ziccid-v is now tracked under the combined Sv39 ITLB
  fault-recovery livelock entry above.

- **\[OPEN] — MCE producer wiring (plan-set 2026-08-25, G-D follow-on):** the
  Commit-side MCE mechanism is complete (step 7 → head-time dict → mcause
  0x13), but the IQ-side `getUnit` at issue (to detect noCapableFU and stamp
  `ri_inst_fault=0xFF`) hit a PyMTL3 constraint — a FUPool method/ref cannot
  be attached to the IQ clusters without tripping `CLLineTracePass`
  elaboration (`MetadataKey` error). Needs a real CallerIfcCL port on the IQ
  parent wired `//=` to FUPool's getUnit. Not exercised by any ISA test.

- **\[OPEN] — fence\_i ADR-0016 hist over-hold leak (2-A):** per-row free
  predicate = design change (spec-gap). Separate grill before implement.

- **\[OPEN] — Mid-block-branch bpred gap (2026-08-16):** mid-block branches
  that are never FT-exits get no hist placeholder and stay mispredicted →
  rv64ui-v-add needs \~38K cyc. User: "normally there should NOT be a mid-block
  branch — fetch/decode SHOULD insert a placeholder." Pure-perf; -v- passes
  at a raised cap.

- **\[OPEN] — LQ squash-walk latent (2026-08-14):** the LQ squash walk in
  `lsq_parent_cl.py` uses the same break-on-head pattern as the fixed SQ walk.
  Latent same-class issue for loads; not exercised by current tests.

- **\[LOW] — PendingVarCheckPass host filtering bug:** pymtl3 submodule
  `23ec3ea5` misattributes reader host for some same-host violations (text
  only, count=0).

- **\[LOW] — FENCE / No\_OpClass spec compliance:** NoOp routes through Int IQ
  (not spec-compliant); FENCE `IsNonSpeculative=False`. No test failures.

## Reference

- Historical session-by-session log: [session\_log.md](session_log.md)
  (reverse chronological).

- Defect docs: `docs/reviews/defect_a_store_head_deadlock.md`,
  `docs/reviews/sw-trap-semantics-residual.md`.

- Handover: `docs/handover.md`.

- Skill: `pyo3-debug`.

- **Runners (parallel, default jobs =** **`nproc`, exit non-zero on any non-PASS,
  optional** **`PYO3_SHARD="k/n"`):** `run_regression_status.sh` (all 204 `*-p-*`
  ELFs) and `run_all_vv_80000.sh` (all 173 `*-v-*` ELFs, 200K cap).
  Per-suite serial runners remain for targeted debugging:
  `run_all_rv64ui_p.sh`, `run_all_rv64ua_p.sh`, `run_all_rv64vv.sh`.

- **Block tests:** `pymtl3/o3-block-tests/` (pytest) — run one process per suite
  dir with `-p no:pymtl3 -p no:hypothesis`; 5 of the 30 dirs have no
  `pytest.ini`, so don't filter on that file.

- Single-ELF driver: `tools/sched_bisect/pyo3_run_one.py`, `_run_one_test_worker.py`.

- **CI:** `.github/workflows/ci-tests.yaml` gates on `pyo3-riscv-tests-p`,
  `pyo3-riscv-tests-v` (4 shards) and `pyo3-block-tests`; the 10 upstream gem5
  jobs are `if: false`. ELFs are built by `pyo3-riscv-tests-build` (they are not
  in git) and shared as an artifact. Shared env:
  `.github/actions/pyo3-env/action.yaml`.
  **Note:** `run_all_vv_80000.sh` and `.github/actions/` are still untracked —
  they must be committed before CI can run the `-v-` job.
