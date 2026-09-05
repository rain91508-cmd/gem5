# Plan-set: rv64uziccid-v-ziccid TIMEOUT — memcmp branch-prediction squash storm

Date: 2026-09-02
Author: main agent (per pyo3-debug two-phase workflow)
Status: **PHASE 2 IMPLEMENTED + VERIFIED (mechanism #1 works), BUT PLAN GAP — target still
TIMEOUTs @360K. STOP per no-iteration rule. Awaiting re-grill on residual #2.**

## Phase-2 outcome (2026-09-03, implementer report)

### Fix #1 (FUPool unsigned compare) — CORRECT + VERIFIED, regression-free
- Change (1 line, `fu_pool_cl.py:1311`): `branch_mispredict = ((actual_target & ((1<<64)-1))
  != (pred_target & ((1<<64)-1)))`. ONLY source diff vs canonical.
- A/B vs canonical (BGE_DEBUG, memcmp `bgeu @0xffffffffffe0212c`, 200K): mispredict=True dropped
  669(100%) → 2(0.14%). **The signed/unsigned false-mispredict storm is confirmed eliminated.**
- Regressions all PASS: `rv64uziccid-p-ziccid` 14071, `rv64uc-v-rvc` 82545, `rv64ui-p-add` 2414,
  `rv64ui-p-sw` 2383. Block tests green (FUPool 51, BPredUnit 93, BAC 96, Decode 105, Fetch 186,
  FrontEnd 72).

### PLAN GAP — target still TIMEOUTs @360K
`RESULT rv64uziccid-v-ziccid exit=None cycles=360000 status=TIMEOUT wall=1420.7s`. The ~352K
projection was FALSIFIED: with the per-iteration false mispredict removed, memcmp runs ~2.16×
faster but still does not retire all 89,364 inst within 360K. **Residual = the #2 concern the grill
explicitly deferred** (predict-lookup reachability / taken-side `beq 0x2138` convergence under
ADR-0014/0018). Cap change HOLD (360K would produce a FAIL not PASS). **Recommend: merge #1 on its
merits; re-grill #2.**

## GRILL DECISION (2026-09-03): RESIDUAL #2 — M1+M2 AUTHORIZED
User authorized **M1+M2** (not M3, which was already a no-change). Implementer to translate
faithfully. Identity-carrier + ≤1-update-per-occurrence discipline are implementation
decisions within the mechanism (must not regress the P1 lrsc-vv amendment path / real
BTB-hit branches). Verify ziccid-v PASS ~185-225K within 360K + no regressions.

## RESIDUAL #2 — M1+M2 IMPLEMENTED (plan gap, 2026-09-03): predict-reachability residual

M1+M2 faithfully implemented (3 files: `cPred_train_no_lookup` on `CPredTrainReq`,
`gshare_cl._do_train` gating, `bpred_unit_cl._do_squash`/`_do_update_step` provenance).
**Regression-free**: BPredUnit 93/93, `rv64uziccid-p-ziccid` 8332, `rv64ui-p-add` 2414,
`rv64uc-v-rvc` 81739, `rv64ua-v-lrsc` 76849 (P1 lrsc still PASS). **Target STILL TIMEOUTs
@360K** (`cycles=360000`).

**Diagnostics (env-gated):** M1 works LOCALLY — the beq counter saturates 0→1→2→3 (4,975 M1
fires at idx 3938/ghr 0xfffff), the install gate passes 4,973/4,975. BUT `[PRED] beq
btb_hit=True` fires only **16 times in 360K** — BAC issues a `predict_req` for the beq on
~16/~8,713 iterations. **The residual is DOWNSTREAM of direction-train reachability**, in
the predict / FT-exit-persistency layer: once BTB-admitted, the beq does not become a
sustained FT-exit that BAC predicts. Consistent with the round-3 FLAGGED items:
`bac_cl.py:850` `bb_idx=0` no-branch-FT default vs the ADR-0015 addendum, and BTB
residency/thrash. **Explicitly OUT of M1+M2 bounds** (M3 = no BAC/install-gate change).

**Recommendation:** merge M1+M2 on its merits (regression-free, unblocks counter
self-admission) + re-grill the BAC/FT-exit predict-reachability residual as a SEPARATE
mechanism. The ~185-225K projection assumed install→predict; the actual cost is higher
(~16 predicts/8,713 iters suggests the squash storm persists) — the "beq-squash-limited,
not throughput-limited" claim needs revisiting once predict fires.

## RESIDUAL #4 — ROUND-5 ANALYZER (2026-09-04): never-predicted S-handler loops (train≠lookup GHR)

### Root cause (round 5)
The ~1073 remaining mispredicts are class **(a) never-predicted**: short, trap-reentered
S-handler loop-branches (0x2770 ht-copy 99%, 0x800020a4 memset 97%, 0x24c4 beqz-fwd 94%) whose
gshare direction counter is M1-trained at the **placeholder's inherited-anchor checkpoint GHR** (a
per-trap transient: effff/dffff/6a7ea) but looked-up + gated at the **taken-only 0xfffff fixed
point**. train-index ≠ lookup/gate-index → `counter_at(pc, 0xfffff)` stays 0 → never BTB-installed
→ never FT-exit → 89-99% resolve-mispredict. M4's BTB sign class is CLOSED (these now probe
sgn=POS, probe-hit ~97% once installed). **det=0-schedule NONDETERMINISTIC** (0x2770 misp swings
127↔5 across 3 SCHEDHASHes on identical input — the alternate commit-walk train that reaches
fffff races the trap's type-0 bulk squash).

### Proposed mechanism (round 5 — M5, functional spec)
**M5 — Coherence of corrective-squash training GHR with the predictor lookup GHR.** For a branch
whose corrective-squash carries `cPred_train_no_lookup=True`, the direction counter must be updated
at the GHR the predictor will later use (the committed running GHR `cpred_curr_ghr`, the 0xfffff
fixed point) — closing train-index == lookup-index == gate-index. Invariant: *no-lookup corrective
training lands where predict()/counter_at/_btb_install_allowed read.* Alternate (grill may prefer):
a GHR-independent per-branch taken-occurrence saturating counter keyed on `last2byte(pc)` OR'd into
the install gate (decouples short-loop admission from the shared-XOR counter; risk: reopens the P1
"don't install not-taken" guard).

### Flags (round 5 → grill)
- **FLAG 1 (spec-gap, decisive):** no ADR/spec defines the GHR the M1 no-lookup corrective-squash
  counter-train must use. Reopens the M1+M2 bounds → grill decision, not implement-now.
- **FLAG 2 (blocks the diagnosis):** residual #4 is det=0-schedule NONDETERMINISTIC → any cap/PASS
  claim is unsound until the schedule is pinned (commit 836a18a10e added det=1 + per-test perm).
  Validate under the pinned schedule only.
- **FLAG 3 (honest projection):** fixing #4 removes ~1073 mispredicts (7.4% of resolves) — likely
  NOT enough to make ziccid-v finish. The run is still mid demand-paging @360K with no retirement.
  **Fixing #4 is necessary-but-insufficient**; the remaining wall-time needs a separate
  commit-rate/throughput diagnosis. Nondeterminism (FLAG 2) must be closed first.

## GRILL DECISION (2026-09-04): RESIDUAL #3 — M4 at FUPool + ADR AUTHORIZED
User authorized **M4** at the single FUPool branch-result producer site: normalize the resolved
redirect target (`Result.new_npc`/`actual_target`) to u64 where it enters the CL pipeline, so BAC
`bacPC`, FT boundaries, scan probes, and BTB tags are all consistently unsigned. Plus a small ADR
addendum documenting the CL PC-representation invariant ("all cross-block PC fields are
u64-normalized at their producing boundary"). Implementer on `sa-ziccid-r3-pymtl3`.

## RESIDUAL #3 — ROUND-4 ANALYZER (2026-09-04): the BTB tag sign split (low predict correct-rate)

### Root cause (round 4)
The memcmp `beq`'s BTB entry is installed under a **POSITIVE (u64) PC tag**, but BAC scans/probes
it under a **NEGATIVE (sign-flipped) PC**: the resolved taken target (`rvSext`-negated by pyisa)
flows UNMASKED through IEW `ic_next_pc` → commit `bc_commit_pc` → BAC `_squash` and poisons
`bacPC` negative, while the squash inst-PC is re-positivized by rename→dispatch `to_dict` `_u64`
mask. `BTBCL._tag(pc)=(pc>>1)>>10` carries the Python sign → every negative probe misses the
positive-tagged entry → the installed `beq` never becomes an FT-exit → almost never predicted.
Fix #1 masked only the mispredict COMPARE, not the redirect VALUE — same PC-representation class.

### Evidence (round 4, instrumented 200K)
```
SQ1     pc=0xffffffffffe02138 sgn=POS taken=1 tgt=0x-0000000001fdedc ok=1
BTB_UPD pc=0xffffffffffe02138 sgn=POS set=12 way=0 tgt=0x-0000000001fdedc
SCAN_MISS pc=0xffffffffffe02138 sgn=NEG start=0x-0000000001fdedc     ; probe misses
beq: 521 SQ1 | 378 installs(all POS,set12 way0) | 1042 NEG probes ALL MISS | 2 HITs,0 correct
```
beq predict coverage 2/521 (~0.4%, matches ~16/8,713 @360K); loop cost 29 cyc/iter (was 50.8
pre-Fix #1). `bac_cl.py:850` bb_idx=0 EXONERATED (correctives land on valid anchors bb=7..62).
BTB residency NOT the cause (stable set/way, 0 flushes).

### Proposed mechanism (round 4 — M4, functional spec)
**M4 — PC-representation invariant completion ("normalize the redirect VALUE, not just the
compare").** The resolved branch redirect target (`Result.new_npc`/`actual_target`) must be
normalized to **u64 at its entry into the CL pipeline** (FUPool branch-extraction / WriteBack
bundle producer — the same site Fix #1 masked for the compare). Then BAC `bacPC`, FT start/end,
scan probes, fetch-stream inst PCs, hist-row PCs and BTB update PCs all carry the single unsigned
form — exactly a 64-bit RTL bus. Invariants: (i) every cross-block PC field is u64 (ADR addendum);
(ii) BTB tag equality ⇒ same instruction. Out of scope: BTB replacement, `bac_cl.py:850`, bpred
training, ADR-0014/0018 (M3-style no-BAC-change holds).

### Flags (round 4 → grill)
- **Spec-gap (decisive, supersedes round-2 FLAG1's open half):** no spec/ADR states the CL PC
  integer-representation invariant. Fix #1's plan "accepted" the pyisa sign-flip for the redirect
  target — this residual shows the redirect VALUE must be normalized, not just compared. Recommend
  an ADR addendum: "all cross-block PC fields are u64-normalized at their producing boundary."
- **Hard-decision:** normalization site (FUPool extraction vs WriteBack bundle vs IEW `ic_next_pc`)
  + scope (also mret/sepc redirect values?). Analyzer recommends the single branch-result producer
  site.
- **Secondary:** `cfg_updateBTBAtSquash` True-vs-params-FALSE drift; 64-entry (16-set) composed BTB
  vs 4096 — residency margin to re-check post-fix.
- **HW-friendly:** one wire reinterpret; the negative int is a Python-int/CL artifact.
- **Projection:** beq coverage 0.4%→~100%, loop 29→6-10 cyc/iter; **360K-PASS reasonable, 200K-PASS
  unclaimable without measurement**.

## M4 IMPLEMENTATION + RESULTS (2026-09-04 implementer, copy `sa-ziccid-r3-pymtl3`)

**Fix (authorized mechanism, realized verbatim):** u64-normalize `extracted.actual_target`
(`Result.new_npc`) at the FUPool branch-result producer — `fu_pool_cl.py` `_fu_operand`
method, immediately after `extracted = _extract_results(category, result)`
(`& ((1 << 64) - 1)`). ONE site sufficed: the value flows bundle→WB `_invoke_mispredict_handler`
→ IEW `ic_next_pc` → commit `_next_bc_commit_pc` → `o3_control_cl` `ci.pc` → BAC `_squash`/
`bpu_squash_target` as plain Python-int assignments with NO re-negation (verified);
`bc_misp_inst_pc` already arrives u64-masked via the ROB. The same bundle field also feeds the
mret/sepc `fault_addr` consumer — normalized as a side effect at the SAME site (grill's
"trivially the same site" allowance). No other file changed; Fix #1's compare mask kept
(now identity for actual, still guards pred_target). Spec anchor: FUPool_Block_Spec §2.5
`completionActualTarget: unsigned<PCWidth>` — the code now matches the spec.

**Discriminator (env-gated M4_PROBE on the BAC scan probe, STRIPPED after measurement):**
beq 0xffffffffffe02138 probes @360K: **4647 HIT / 15 MISS, ALL sgn=POS** (pre-fix: 1042 probes,
2 hits, all NEG). Sign split ELIMINATED; beq resolve-mispredicts 25/1427 ≈ 2% (was 100%).

**Results (seed=0 hashseed=0 det=0, copy):** p-ziccid PASS 8529; p-add PASS 2416; p-sw PASS
2383; uc-v-rvc **PASS 34323 (was ~85K — 2.5x faster, M4 also fixes rvc's high-VA redirects)**;
BPredUnit 93 / FUPool 51 / Fetch 186 block tests PASS.
**ua-v-lrsc: 3 identical-command samples = TIMEOUT 200K / PASS 69182 / TIMEOUT 200K with three
DIFFERENT SCHEDHASHes (…, 406973de2df9, 32f18452cc28) — the documented det-0 id()-schedule flake
class (D1), NOT attributable to M4; pinned-schedule reruns needed for a clean verdict.**
**Target rv64uziccid-v-ziccid: TIMEOUT @360000 (exit=None) — the round-4 projection
(185-225K) did NOT hold despite ~98% beq coverage.** Partial BGE_DEBUG characterization:
~1073 branch-resolve mispredicts remain, distributed over OTHER handler branches
(0xffffffffffe02494 ×149, 02770 ×127, 02164, 023e8, 024bc/024c4, 0x800020a4, 0x5054 …) — a
general S-handler predict-coverage/thrash residual OUTSIDE M4 scope (M4 = the redirect-VALUE
sign invariant; fixed as designed). → re-grill needed for the next residual; do not re-litigate
M4.

**Proposed ADR addendum (o3_core, for grill ratification):** *PC-representation invariant — all
cross-block PC fields (fetch PC, FT start/end, redirect/target, squash PC, BTB/hist-row PCs) are
carried as unsigned 64-bit Python ints, normalized at their PRODUCING boundary (the component
that first materializes them: FUPool for resolved targets, rename/dispatch `to_dict` `_u64` for
inst PCs, BAC for next-PCs). Consumers must not re-sign or re-mask. Rationale: `BTBCL._tag` and
dict keys carry the Python sign, so a mixed-sign PC representation silently splits every tag
space. (`rvSext`-negated values may exist only INSIDE pyisa `compute()`; the FUPool extraction
boundary normalizes before the value enters the CL pipeline.)*

## TASK 2 GRILL DECISION (2026-09-05): config option — squash-time OR commit-time (no split)

**User decision:** squash-time training with counter pollution on the speculative path is
ACCEPTABLE. Add a config option selecting between squash-time vs commit-time training, where
**ALL** cpred counter training happens at EITHER squash-time OR commit-time — NO SPLIT (a branch's
counter update must not be half-at-squash, half-at-commit).
- **Default = SQUASH-TIME** (all counter training in the squash arm; commit-walk does not train) —
  preserves the M1 fast-feedback throughput (ziccid-v @169,863), pollution accepted.
- **Config = COMMIT-TIME** (Candidate A: all counter training in the commit-walk; squash only
  replays GHR) — deterministic/pure (committed table = fn of retired stream), ziccid-v ~185K.
- The CURRENT code is the rejected SPLIT (installed/nlk=0 → commit trains; never-installed/nlk=1 →
  squash trains). The config forces one uniform mode.

**IMPLEMENTATION (authorized):** a `cfg_train_mode` knob (default `"squash"`, option `"commit"`)
on BPredUnitCL → passed to GshareCL. In gshare `_do_train`:
- SQUASH mode: the squashed arm ALWAYS trains the counter (drop the `if cPred_train_no_lookup`
  guard); the commit arm does NOT train (only GHR-replays).
- COMMIT mode: the squashed arm does NOT train (only GHR-replays); the commit arm ALWAYS trains
  (drop the `if not cPred_train_no_lookup` guard).
The `no_lookup`/`cpredSquashTrained` bookkeeping becomes moot for the routing (the mode decides),
but the M1 §3.5.3 comment should note the squash-mode behavior is the default. Thread the cfg:
BPredUnitCL construct param `cfg_cpred_train_mode` → GshareCL `cfg_train_mode`. (Designer's
prototype in `sa-task2-counter-pymtl3` used an env-gated `PYO3_COMMIT_ONLY_TRAIN` for the commit
side; the config formalizes it.)

## GRILL GATE (2026-09-03) — on the lrsc-regression diagnosis / M1+M2 re-merge
IN PROGRESS (grill-with-docs). Questions being resolved one at a time with recommendations:
re-merge M1+M2? pin the schedule? fix runner TIMEOUT conflation? F2/F3 M1+M2 edges?
Decisions recorded inline below as they land.

**D1 (re-merge M1+M2): YES — re-merge M1+M2.** It's a genuine fix for the dead counter-self-
admission spec path. BUT the user REVISED D2: do NOT just pin the schedule to hide the artifact —
**dispatch the M1+M2 implementer (full context) to SCHED_BISECT the ACTUAL missing constraint /
update_once split** that resolves the schedule-nondeterminism (lrsc under M1+M2 + the shared det=0
flake class incl. fence_i). Fix the root cause, don't mask it. In progress.

## M1+M2 lrsc REGRESSION — DIAGNOSED as SCHEDULE ARTIFACT (2026-09-03)
The M1+M2 canonical lrsc TIMEOUT was diagnosed as a **schedule-selection artifact, NOT an
M1+M2 code defect** (analyzer, ~35 sampled orders all pass ≤115K on the copy; M1+M2 is pure
data-flow, no new blocks/constraints). CI's `DynamicSchedulePass` non-deterministic branch
picks order by id()/heap layout (worker never seeds random) → byte-identical copy vs canonical
execute different schedules; M1+M2's legit counter-trajectory change widens lrsc's distribution
enough that an unlucky order OR a wall-timeout (1800s under 4-way xargs contention, printed
identically as "TIMEOUT") crosses 200K. **M1+M2 itself is NOT regressive.** Re-merge path:
pin the schedule (A: `PYMTL3_DETERMINISTIC_SCHED=1` / fixed PERM_SEED in runners), fix runner
TIMEOUT conflation (B), and run the C discriminator (re-apply M1+M2, lrsc det=0×5 + det=1 +
PERM 0-5) before re-merging.

## RESIDUAL #2 — ROUND-3 ANALYZER (2026-09-03): the beq self-admission loop is dead

### Root cause (round 3)
The taken-side memcmp `beq 0xffffffffffe02138` mispredicts **100% of its 8,713 iterations**
because its gshare direction counter is **never updated by any path**. The spec
§3.4/§3.5.3 placeholder counter-train amendment is gated in `gshare_cl._do_train` on
"checkpoint row at `bb_idx` is INVALID", but under P3 record-all-idxs the placeholder
**inherits a live anchor checkpoint row**, and under ADR-0015 promote-in-place the corrective
**lands on a BTB-hit branch's own live row** → `chkpt_valid=True` on all 1,444 observed
squashed trains → the counter update never fires → `_btb_install_allowed`'s `counter ≥ 2`
gate never passes → the branch is never BTB-installed → never FT-exited (ADR-0014) → never
predicted → per-iteration resolve-mispredict + full resteer (~50.8 cyc/iter).

### Evidence (round 3, instrumented 200K)
```
MISP taken=True actual=0xffffffffffe02124 pred=0xffffffffffe0213c   ; 50.8 cyc/iter
PH  anchor=0 anchor_cond=41 taken=False sz=1                         ; placeholder inherits live row 0
TRAIN_SQ bb=2 chkpt_valid=True ghr=fffff taken=True                  ; all 1444 → amend dead
SQ1 bb=4 cond=2 own=True taken=True ghrsrc=chkpt cnt_at_gate_ghr=0   ; ADR-0015 promoted row
ret_loop=8667 misp=1444 sq1=1444 train_sq_fire=0 pred=0 lkup=0       ; every taken iter mispredicts
```

### Proposed mechanism (round 3 — M1 core, M2, M3)
- **M1 (core):** the type-1 corrective cPred train MUST update the direction counter at
  (last-2-byte key, restored checkpoint GHR) whenever the corrected branch **had no
  predict-time cpred lookup** (BTB-miss conditional — placeholder-origin or
  ADR-0015-promote-origin). Carry placeholder/no-lookup identity **explicitly** on
  `CPredTrainReq` (new boolean `cPred_train_no_lookup`, set by BPredUnit from hist-row
  provenance: type-2 placeholder bit, or `promoted-pc ≠ predict-time owner-pc`), replacing
  gshare's "checkpoint invalid" proxy (always False since P3/ADR-0015).
- **M2:** `_do_update_step` placeholder-with-inherited-idx case (`condBbIdx ≥ 0`,
  `condOwnAlloc False`) trains the counter at the current-GHR index with the entry's
  recorded direction; NO checkpoint release (implements the in-code "P1 train half" promise).
- **M3:** NO change to ADR-0014 (predict-only-on-BTB-hit), the install gate, or BAC.
  With M1 the `beq` counter saturates in ~3 iterations at the stable `0xfffff` context →
  next corrective passes `≥ 2` → BTB install → `beq` becomes the FT exit → predicted taken →
  squash-free loop (loop-phase 50.8 → ~6-10 cyc/iter).

### Flags (round 3 → grill)
- **FLAG spec-gap (narrow):** the spec defines the placeholder counter-train but no
  ADR/interface specifies HOW placeholder/no-lookup identity crosses the BPU→gshare
  boundary under P3 record-all-idxs + ADR-0015 promote-in-place. The `bb_idx=0` no-branch-FT
  default at `bac_cl.py:850` also contradicts the ADR-0015 addendum → needs a grill/addendum
  decision.
- **FLAG hard-decision:** identity carrier choice (train-req flag vs hist-row provenance bit
  vs DynInst `fd_inst_pred_taken`) + the ≤1-counter-update-per-occurrence discipline across
  the squash and commit halves (must NOT double-fire for real BTB-hit branches — P1 lrsc-vv
  regression).
- **HW-unfriendly:** none — one boolean + an existing combinational counter update.
- **Honest projection:** unfixed, this test needs ≈ 126.6K + 8,713×50.8 ≈ **570K cycles — no
  cap saves it**. Fixed: ≈ 126.6K + 8,713×(6-10) + tail ≈ **185-225K → PASS within 360K is
  genuinely achievable**; the `-v-` test is beq-squash-limited, NOT throughput-limited.

## Grill-gate decisions (2026-09-03, user) [Phase-2 authorized]
- **Fix location: FUPool compare (CL-only).** Mask the branch mispredict compare in
  `fu_pool_cl.py` to unsigned on BOTH sides (`actual_target & ((1<<64)-1)` ==
  `pred_target & ((1<<64)-1)`). NO pyisa `.isa`/regen change (the pyisa `branch_taken`
  sign-flip for the redirect target is accepted for now; the FUPool compare owns the
  actual mispredict and is where the per-iteration squash originates).
- **Cap: raise ziccid-v's cap to ~360K** (rv64ua-p-lrsc 60K precedent) so the test can
  actually PASS and be verified. This is a test-harness change (runner + any cap table).

Cross-fix conflict: none (single problem). Implementer: on copy `sa-ziccid-v-pymtl3`.

## Cross-fix conflict summary

Single problem; one analyzer. No cross-fix conflicts. The one mechanism touches
`bpred_unit_cl.py` + `gshare_cl.py` (the P1/fetch-side files are exonerated). See
the FLAGS in §"Spec/ADR ref + flags" — two items need a user decision at the grill
before implementation.

---

## Problem B: rv64uziccid-v-ziccid TIMEOUT @200K

### Symptom
`rv64uziccid-v-ziccid` (Sv39 `-v-`) TIMEOUTs past the 200,000-cycle cap. Baseline on
canonical confirmed: `status=TIMEOUT cycles=200000 exit=None wall=731.7s`
(`PYMTL3_SEED=0 PYTHONHASHSEED=0 det=0`). Its `-p-` twin PASSes @14K. Known open
since 2026-08-25; previously attributed to the Sv39 fetch/straddle class.

### Root cause (analyzer, gold-trace-first — ROUND-2 RE-DIRECTION, supersedes round-1)
**ROUND-2 (2026-09-03) redirects the root cause AWAY from round-1's GHR train/lookup
mismatch to a signed/unsigned PC-representation bug at branch RESOLUTION.** The user's
predict-lookup hypothesis is partially confirmed: the memcmp branches ARE never
cpred-looked-up at predict time — but because BAC never issues a `predict_req` for a
mid-FT (never-FT-exit) branch (per-spec ADR-0014: BTB-miss ⇒ no hist/cpred), NOT a
wrong lookup key. The REAL squash driver is upstream:

- The CL pipeline carries PCs as **unsigned positive** ints (masked by `_u64`,
  `interfaces/types.py:18`). Under Sv39 the S-mode handler code is at high VAs ≥ 2^63
  (e.g. `0xffffffffffe0212c`).
- pyisa generated `compute()` (`pyisa/out/riscv/isa_header.py`) sets
  `branch_taken = NPC != operands.npc_val`; a not-taken branch sets `NPC =
  rvSext(npc_val)` (**signed** 64-bit). When `npc_val` is positive `0xffffffffffe02130`,
  `rvSext` flips it to **negative** `-2088656` → `branch_taken` spuriously True.
- FUPool compare (`fu_pool_cl.py:1311-13`): `branch_mispredict = actual_target !=
  (pred_target & ((1<<64)-1))` — compares the **negative** `actual_target` vs the
  **masked-positive** `pred_target` → unequal in Python → **false mispredict**.
- The memcmp `bgeu 0x212c` is not-taken 616/617 iterations (loop continues to 0x2130) →
  false-taken-and-mispredicted EVERY iteration — a per-iteration squash **no predictor
  fix can remove**. Low VA (`-p-`, bit 63=0) → `rvSext` never flips → `-p-` and all
  non-high-VA tests pass. This explains the `-p-`/`-v-` asymmetry precisely.
- **INDEPENDENTLY VERIFIED (main agent, 2026-09-03):** `rvSext(0xffffffffffe02130)` →
  `-2088656` (negative; bit 63 set). The high-VA not-taken path `NPC = rvSext(npc_val)`
  yields `branch_taken = (-2088656) != (0xffffffffffe02130) = True` (spurious). Low-VA
  control `0x80002130` → `rvSext` = `2147492144` (positive) → `branch_taken = False`
  (correct). Root cause CONFIRMED.

Round-1's "counter saturated at short GHR 0x163/0x169, lookup at 0xfffff" was an
ARTIFACT of reading `_btb_install_allowed`'s committed-GHR counter gate; the full run
shows ZERO lookup/train at the memcmp keys at all (never FT-exits). **Round-1 GHR story
is superseded.**

### Root cause (analyzer, gold-trace-first — REFINED on follow-up) [SUPERSEDED by round-2 above]
The CL model retires the ziccid-v instruction stream **architecturally identically
to Spike** — verified identical counts (handle_fault invocations 38, handle_trap
copy-loop execs 1408, page mappings) — but **cannot retire the full 89,364-instruction
program within 200K cycles** because Sv39 IPC collapses to ~0.075 in the final
`handle_trap` S-mode **memcmp re-validation phase**. The collapse is a
**branch-mispredict squash storm on the memcmp loop-back branch**.

**REFINED root cause (full GHR scan overturns the first reading):** the memcmp
branch's gshare counter is NOT untrained — it is **fully saturated to 3, but at the
WRONG GHR index**. The prediction lookup reads the committed `_state_ghr` = 0xfffff
(all-ones fixed point, accumulated because memcmp is called 18× in a row from
`handle_trap` with NO intervening trap), where the counter is 0. The corrective-
squash training lands at the **short squash-restored checkpoint GHR** (0x163/0x169),
where the counter IS 3. So **train ≠ lookup → the branch predicts not-taken (counter 0
at 0xfffff) and mispredicts on essentially every taken iteration.** handle_fault's
branch "works" only because it is entered fresh via a page-fault trap each time, so
its committed GHR at prediction (~0x49, short) matches its training GHR 0x49.

### Evidence (quoted ≤10 lines)
```
Spike gold = 89,364 retired inst; CL retires 39,264 in 200K (0.196 avg IPC).
Rate collapse: 0.26 IPC (20-120K demand-paging) → 0.213 (140K) → 0.075 (160K+).
CL completes only 8% of memcmp re-validation (3,939 of 52,464 Spike memcmp-body retirements).
GHR3 scan (all 2^20 GHR values at cyc 150K) — counters ARE saturated, at short GHRs:
  committed ghr (lookup index) = 0xfffff
  mem_2138: max counter=3 at ghr=0x163   (counter at lookup idx 0xfffff = 0)
  mem_212c: max counter=3 at ghr=0x169   (counter at lookup idx 0xfffff = 0)
  hf_2494:  max counter=3 at ghr=0x49    (counter at lookup idx 0xfffff = 0)
[ZCID_SQ] type=1 pc=0xffffffffffe02138 bb_idx=21 VALID condBbIdx=19 taken=True  (reaches corrective-squash train)
Both memcmp branches reach the corrective-squash training path with VALID entries
and taken=True — they are NOT dropped at _do_squash's validity gate.
```

### Affected block(s)/functions (ROUND-2)
- **`pyisa/out/riscv/isa_header.py`** (GENERATED — Beq/Bgeu/Bne + 3 other branch
  classes, ~52175-52555): `branch_taken = NPC != operands.npc_val` sign-flips for
  high-VA not-taken branches. Fix via `.isa` source + regen (Trap #1).
- **`fu_pool_cl.py` :1311-1313**: `branch_mispredict = actual_target !=
  (pred_target & ((1<<64)-1))` — compare signed `actual_target` vs masked-unsigned
  `pred_target`; mask `actual_target` too (or both to `_u64`).
- **`bac_cl.py` `_generate_fetch_targets` :811** — predict issued only on BTB hit;
  mid-FT branches in a no-branch FT get no `predict_req` (per-spec ADR-0014; the
  "lookup never fires" half — NOT a bug per se).
- **`bpred_unit_cl.py` `_predict` :961-966** + `_btb_install_allowed` :1687 — the
  last-2-byte lookup key is correct (ADR0018); the beq convergence residual is the
  direction-train-reachability / GHR-source coherence.
- (The R5/R6/ADR0017/ADR0018 fetch-line machinery in `per_thread_fetch_cl.py` is
  NOT the cause — the fetch/PTE path is exonerated.)

### Proposed mechanism (functional spec — ROUND-2, the invariant to restore)
Two invariants:

1. **PC representation invariant (THE root cause):** branch resolution must compare
   **unsigned 64-bit** values. `branch_taken` and `mispredict` must be computed on the
   masked-unsigned form of `new_npc`/`actual_target` and `npc_val`/`pred_target`, so
   high-VA (bit 63 set) S-mode branches are not spuriously taken. Restoration options:
   - (a) at the pyisa boundary — compare `npc_val` sign-consistently so
     `rvSext(npc_val) == npc_val` for the CL's unsigned representation, or mask both
     sides of `branch_taken` and of the FUPool compare to `& ((1<<64)-1)`; or
   - (b) at the FUPool compare only — mask `actual_target` the same way `pred_target`
     is already masked.
   (a) is cleaner (also fixes pyisa's own `branch_taken` used for the redirect).
   **Trap #1:** pyisa `out/` is GENERATED — any pyisa-side change goes through the
   `.isa` source + regen (`pymtl3/pyisa/gen_riscv.py`), never hand-editing `out/`.

2. **Predict-lookup reachability (the user's half — per-spec, NOT a bug):** a mid-FT
   conditional never an FT-exit is never cpred-looked-up in the decoupled model
   (ADR-0014: BTB-miss ⇒ no hist). A never-predicted-taken loop branch can only be
   learned once admitted to the BTB as taken; the admission gate `_btb_install_allowed`
   reads the counter via the checkpoint/current GHR. So the beq half is not a lookup-key
   bug (the key is correct per ADR0018) but a direction-train-reachability issue.
   **Fixing #1 alone removes the per-iteration false bgeu mispredict, the dominant
   irreducible cost**; #2 is the residual convergence issue.

Reference: the 2026-09-02 P1 LRSC fix (`fa53e1f63c`) touched the same class
(direction-gated BTB install + last-2-byte key); this is the high-VA sign / PC
representation residual.

### Repro recipe + validation test set
- **Repro:** `PYO3_PYMTL3_COPY=/home/chenpeng/gem5/src/cpu/pyo3/sa-ziccid-v-pymtl3
  PYMTL3_SEED=0 PYTHONHASHSEED=0 /home/chenpeng/gem5/venv/bin/python3
  tools/sched_bisect/pyo3_run_one.py rv64uziccid-v-ziccid --max-cycles 200000` →
  TIMEOUT. Cheap discriminator: read `gshare._state_counters[_compute_index(
  last2byte(0xffffffffffe02138,4), 0xfffff)]` at cyc 150K — expect 0 (bug) vs 3 (fixed).
- **Target:** `rv64uziccid-v-ziccid` PASS within the (possibly raised) cap.
- **Regression (must stay PASS):** `rv64uziccid-p-ziccid` (PASS @14K),
  `rv64uc-v-rvc` (PASS @113K), `rv64ua-v-lrsc` (PASS @136K), `rv64ui-p-add`,
  `rv64ui-p-sw`; full `-p-` (204) + `-v-` (173) sweeps; BPredUnit / BAC / Decode /
  Fetch / FrontEnd block tests (the training change is bpred-side).

### Spec/ADR ref + flags (→ grill) — ROUND-2
- **Spec:** BPredUnit_Block_Spec §3.1 (predict trigger — BAC on BTB hit), §3.5.3;
  ADR-0014 (BTB-miss ⇒ no hist — cpred lookup only on BTB hit); ADR-0013 (taken-only
  GHR); ADR-0018 (last-2-byte key — the LOOKUP key is correct, not the bug);
  pyisa_Execute_Adaptation docs (`pure_compute_monolithic_fallback_requirements.md`,
  `fu_cl_integration_gap_analysis.md`) — they document `branch_taken`/`new_npc` as
  pyisa outputs and FUPool as the compare owner, but **do NOT specify the PC sign
  convention** across the CL(unsigned)/pyisa(signed) boundary.
- **ADR:** 2026-09-02 P1 mechanism (commit `fa53e1f63c`) — same class
  (direction-gated BTB install + last-2-byte key); this is the high-VA sign residual.
- **FLAG 1 — spec-gap (THE root cause):** no spec/ADR documents the required PC
  integer representation (unsigned-masked vs signed `rvSext`) at the pyisa↔CL
  boundary, nor that branch-resolution compares must be sign-consistent.
- **FLAG 2 — round-1 SUPERSEDED:** round-1's GHR train/lookup mismatch was an
  artifact; the full run shows the memcmp counters are never looked-up OR trained at
  their own keys (never FT-exits). Round-2 root cause stands.
- **FLAG A — hard-decision (still open):** even with both fixes, the projected
  ~352K cycles > the 200K cap; the cap/annotation decision is a user call.
- **HW-friendly:** fix #1 is a masking fix at two comparison points (pure
  combinational, RTL-clean); no new state.
