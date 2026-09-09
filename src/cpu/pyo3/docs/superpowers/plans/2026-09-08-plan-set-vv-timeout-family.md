# Plan-set: `-v-` Sv39 timeout family from pyo3-ci report #34215350878 (2026-09-08)

Source: pyo3-ci run #34215350878 — 7 `-v-` TIMEOUTs (all cycle-cap @200K, all
under CI det=1): `rv64ui-v-sll` (perm 39921592), `rv64uzbkx-v-xperm4` (462547094),
`rv64ui-v-ma_data` (845850951), `rv64uzbkx-v-xperm8` (273455955), `rv64uzbb-v-rol`
(78139175), `rv64uzbb-v-ror` (234656113), `rv64ud-v-fcvt_w` (429417554).

User tasked the debug of THREE of these (`rv64ui-v-sll`, `rv64uzbkx-v-xperm4`,
`rv64ui-v-ma_data`). Ground-truthed on canonical HEAD `3a28c9c748` (effective
CI tree — CI ran post-FIP-ring-fix; lrsc PASS@55214 + fmadd PASS@55998 prove it).

**Phase-1 complete: three analyzers returned + one A/B verifier ran the pivotal
experiment. This plan-set has a CROSS-CUTTING root-cause unification and a
hard conflict with previously-HELD grill-authorized work (M-L1a).**

---

## Cross-cutting synthesis — one shared root cause, plus two secondary layers

### The unifying root cause (A/B-proven)
All three tasked tests point at the SAME Sv39 trap-handler memcmp loop
(`handle_trap` → memcmp, phys `0x80002120`–`0x8000216c`, VA
`0xffffffffffe02xxx`), and specifically at its **word-loop bound branch**
`bgeu a5,a6` at VA `0xffffffffffe0212c`:

- **pyisa hi-VA branch-resolution sign bug (the M-L1a class).** The
  pyisa-generated B-type `compute()` tests `branch_taken = (NPC !=
  operands.npc_val)` with signed Python-int equality; the not-taken else-arm
  runs `NPC = rvSext(NPC)`, which returns a NEGATIVE int for high-VA addresses
  (bit-63 set). So an architecturally-**not-taken** branch whose fallthrough
  is a high VA (`0xffffffffffe0xxxx`) resolves **spuriously-taken**. Source:
  `pymtl3/pyisa/riscv/isa/formats/standard.isa:585` (BOp template); generated
  `pyisa/out/riscv/isa_header.py` (six `rvSext(NPC)` else-arms). CL M4 mask
  (`fu_pool_cl.py:1079`) normalizes `actual_target` only, NOT `branch_taken` →
  the bug persists in canonical.
- **Effect:** the memcmp word-loop's `bgeu a5,a6` bound check misfires
  (a5 < a6 yet resolves taken) → the loop falls through to the **byte loop**
  for the whole page instead of the 8-byte word loop. Each byte-iteration
  back-edge (a mid-block never-FT-exit branch, ADR-0014) is unpredicted →
  mispredict + squash + replay per iteration → the crawl is ~54 cycles/byte
  → cycle-cap TIMEOUT.
- **A/B proof (verifier aa81ff9c9e6e40a25, current M-C tree):** applying the
  M-L1a pyisa fix makes `rv64ui-v-sll` PASS@51,641 and
  `rv64uzbkx-v-xperm4` PASS@31,373 (both TIMEOUT@200K in canonical,
  reproduced exactly). `rv64ui-v-ma_data` was NOT discriminated (both sides
  PASS on the verifier's layout — see §ma_data).

### Two secondary layers (present but NOT the primary driver)
1. **Layout-sensitive schedule nondeterminism** (xperm4 analyzer, genuine
   separate observation): the bare `_run_one_test_worker.py` deterministically
   TIMEOUTs while the identical model+schedule PASSes if the worker calls
   `random.seed()` or makes any Python allocation — the documented signature of
   missing same-cycle M<U/U<U scheduling constraints (DefaultPassGroup comment).
   A real layer, but the pyisa fix clears xperm4 regardless.
2. **ma_data bimodality** (ma_data analyzer): ma_data is layout/bimodal —
   PASS ~101,725 OR a true TO300K livelock at ~530K committed. Whether its
   livelock regime is the same pyisa bug or a distinct store-routing issue is
   unresolved (the livelock regime did not reproduce on the verifier's layout
   for either side).

### The hard conflict — M-L1a was previously HELD for a ziccid-v regression
The M-L1a fix (hi-VA B-type branch_taken unsigned recompute) is NOT new — it is
grill-authorized prior work (2026-09-08, plan-set 2026-09-07 Problem B v3),
verified correctness-real, but **HELD/reverted** because it deterministically
regressed `rv64uziccid-v-ziccid` (8/8 TIMEOUT @360K with L1 vs 4/4 PASS @184,484
without). The A/B CONFIRMS this regression **persists on the current M-C tree**:
under M-L1a, ziccid-v TIMEOUTs 4/4 perms @220K (incl. CI perm 373326939) vs
canonical PASS@184,484. The M-C FIP fix did NOT resolve it. All other guards
pass under M-L1a (fmadd @51,218, rvc @39,673, lrsc @60,514).

**So the central grill question is NOT "does the fix work" (it does, for
sll/xperm4) but "why does correcting branch_taken regress ziccid-v, and can a
fix clear the timeouts WITHOUT that regression."** Two live hypotheses (grill
must choose a direction):
- **(H2 FALSIFIED by Site-B A/B, 2026-09-08):** the sll analyzer's alternative
  (Site B — mask `NPC` to unsigned INSIDE the generated `compute()` BOp
  template, `standard.isa:585`, + regen `pyisa/out/`) produces the SAME
  branch_taken values as Site A (probe-proven; only the 6 B-type `.compute()`
  methods differ from a fresh canonical regen) and the SAME 4/4 ziccid-v
  regression (TO@220K vs canonical PASS@184,484). **The regression is inherent
  to the branch_taken VALUE change, not an implementation-site artifact.**
  Both candidate fix sites are equivalent in outcome; neither is a viable
  standalone fix.
- **(H1, now live):** correcting the hi-VA not-taken branches genuinely changes
  ziccid-v's fetch/predictor trajectory (its handler loop's spurious-taken
  resolutions train the predictor in a way canonical's green crawl depends
  on), so ziccid-v needs its own root-cause before any pyisa fix can land.
  The mechanism is UNKNOWN — the central open question.

---

## Problem A — `rv64ui-v-sll` TIMEOUT (pyisa hi-VA sign bug; FIX A/B-PROVEN)

### Root cause
The pyisa-generated `Bgeu.compute()` at the memcmp word-loop bound
(VA `0xffffffffffe0212c`) resolves a not-taken branch as taken because
`rvSext(NPC)` sign-flips the high-VA fallthrough → signed `!=` against the
unsigned `operands.npc_val` is spuriously True. Direct measurement:
`Bgeu(0x0107f863) npc_val=0xffffffffffe02130: branch_taken=True` (WRONG, must
be False); `rvSext(0xffffffffffe02130) = -2088656`.

### Evidence (sll analyzer, CI perm 39921592)
```
[EXE_DBG] seq=44105 pc=0xffffffffffe0212c Bgeu ... bt=True (a5=0x30b0 < a6=0x4000, must be not-taken)
CL commits 5.8× Spike's total by 40K; Spike's memcmp byte-tail runs 0× (both memcmp 0x1000-aligned),
CL runs it 891× → cycle-cap TIMEOUT.
```

### Proposed mechanism (functional spec)
Restore the invariant **"`branch_taken` = actual branch direction, independent
of Python int representation"** by making the compute's direction test compare
**64-bit patterns**, not signed ints. TWO candidate sites (grill choice, H2):
- **Site A (extractor, = M-L1a):** in `pyisa/riscv/phase_executor.py`
  `_extract_branch(result, operands=None)`, recompute
  `branch_taken = (actual_target & MASK64) != (operands.npc_val & MASK64)`
  guarded by `result.branch_taken` (only ever clears). **A/B-PROVEN to fix
  sll/xperm4 but REGRESSES ziccid-v.**
- **Site B (compute template, sll analyzer's alternative):** in
  `pyisa/riscv/isa/formats/standard.isa:585` BOp post-code, mask both sides:
  `branch_taken = ((NPC & MASK64) != (operands.npc_val & MASK64))`; regen
  `pyisa/out/` (Trap #1). Same branch_taken VALUES as Site A, but leaves the
  extractor path and all non-branch consumers byte-identical. **NOT yet
  measured** — the pivotal unknown for the ziccid-v question.

### Repro + validation
```
cd /home/chenpeng/gem5/src/cpu/pyo3
PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SCHED_PERM_SEED=39921592 PYMTL3_SEED=0 PYTHONHASHSEED=0 \
  python3 _run_one_test_worker.py rv64ui-v-sll --max-cycles 200000   # TIMEOUT at HEAD
```
Validation: sll PASS@<200K; `rv64ui-v-slli/slliw/sllw` (PASS) stay;
`rv64uziccid-v-ziccid` guard stays PASS@~184K; fmadd-v/rvc-v/lrsc-v guards;
FUPool + BPredUnit + BAC block suites.

---

## Problem B — `rv64uzbkx-v-xperm4` TIMEOUT (same pyisa bug; FIX A/B-PROVEN)

### Root cause
Same pyisa hi-VA sign bug at the same memcmp word-loop bound
(VA `0xffffffffffe0212c`): the model runs the byte loop for ~4,016 iterations
(24,100 commits) where gold runs 8 byte-loop commits. Model's committed stream
is otherwise functionally correct vs Spike gold. Secondary genuine layer:
layout-sensitive schedule nondeterminism (bare worker TOs; `random.seed()` →
PASS@53,593) — but the pyisa fix clears it regardless.

### Evidence (xperm4 analyzer, CI perm 462547094)
```
GOLD  total=11833  memcmp word-loop=6144  byte-loop=8
MODEL total=32882  memcmp word-loop=3132  byte-loop=24104
committed 0x2124 word-loop-head seq gaps: [70,70,6,67,130,70,70,6,67]  # per-iter mispredict replay
```

### Proposed mechanism
SAME as Problem A (one shared pyisa fix). Site A (M-L1a) A/B-PROVEN to clear
xperm4 (PASS@31,373). The mid-block-branch bpred gap (M5-class) is a SEPARATE
perf item (see Problem D) that this fix does not require.

### Repro + validation
xperm4 + xperm8 (sibling, same mechanism — expect BOTH cleared by the one
fix), `-p-` twins already PASS@2767, ziccid-v + fmadd-v + rvc-v + lrsc-v
guards, BPredUnit/BAC/FUPool/FrontEnd block suites.

---

## Problem C — `rv64ui-v-ma_data` TIMEOUT (bimodal livelock; NOT discriminated)

### Root cause
BIMODAL at CI perm 845850951: PASS ~101,725 OR a TRUE non-terminating livelock
(TO300K @ ~530K committed, 3.5× PASS total, never writes tohost — a cap raise
cannot fix it). Livelock = ROB head cycles forever in the Sv39 final evict()
memcmp byte-loop (PA 0x80002150-0x8000216c, called from handle_trap
CAUSE_USER_ECALL at PA 0x800026f4), pages compare equal → full 4096-byte scan
per page, evict never finishes. The livelock regime did NOT reproduce on the
A/B verifier's layout for EITHER side (canonical and M-L1a both PASSed
@101,725 / @96,127) → **ma_data's CI-livelock is not attributable to or fixed
by M-L1a on the evidence so far.**

### Two live hypotheses (grill)
- **(C1) Same pyisa bug** at scale: if the CI livelock regime is the pyisa
  sign bug crawling all 62 evict pages, the M-L1a fix would clear it — but the
  verifier could not reproduce the CI regime locally to test this.
- **(C2) Distinct store-routing bug:** ma_data is the only misaligned-access
  test in the failing set; the analyzer's hypothesis is a store-aliasing
  divergence where misaligned Sv39 stores update the wrong physical page
  (kernel-mirror vs allocated), so verification passes but evict full-scans.
  This needs a design decision on Sv39 misaligned-store physical-page routing.

### Repro + validation
```
cd /home/chenpeng/gem5/src/cpu/pyo3   # canonical
PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SCHED_PERM_SEED=845850951 PYMTL3_SEED=0 PYTHONHASHSEED=0 \
  python3 _run_one_test_worker.py rv64ui-v-ma_data --max-cycles 300000   # EITHER PASS@~101,725 OR TO300000 (layout-dependent)
```
Repeat ~5-10× to observe both regimes. Validation: ma_data-v PASS<200K across
≥10 seeds; `-p-` ma_data (PASS@7858) stays; LSQParent/LQCore/SQStore suites.
**Since the CI livelock does not reproduce on this machine, a fix for ma_data
cannot be locally verified — it needs a CI/remote run or a narrowed repro.**

---

## Problem D — (Context) ziccid-v / fmadd-v guards + the wider 7-timeout family

Not tasked for direct fix, but grill-relevant:
- The CI report's OTHER 4 `-v-` timeouts (`xperm8` 273455955, `rol` 78139175,
  `ror` 234656113, `fcvt_w` 429417554) are all in the same memcmp-family.
  xperm8 shares xperm4's exact structure (both TIMEOUT; both should be cleared
  by the one pyisa fix). rol/ror/fcvt_w likely share the same pyisa bug — the
  fix sweep scope is a grill decision.
- ziccid-v (PASS@184,484) and fmadd-v (PASS@55,998) are the regression guards
  that BLOCKED M-L1a before. Any accepted fix must keep both PASSing.

---

## Cross-fix conflict summary (for the grill)

| Plan | Touches | Conflicts |
|------|---------|-----------|
| Problem A+B (pyisa fix) | `pyisa/riscv/phase_executor.py` + `fu_pool_cl.py` (Site A) OR `pyisa/riscv/isa/formats/standard.isa` + regen `pyisa/out/` (Site B) | **ziccid-v regression (A/B-proven for Site A)**; collision with HELD M-L1a |
| Problem C (ma_data) | TB `o3_core_bare_metal_tb_cl.py` store path OR (if C1) the same pyisa fix | unknown until the CI regime is reproduced; NOT locally verifiable |
| Site choice A vs B | the SAME pyisa fix at two sites | **RESOLVED 2026-09-08: both sites regress ziccid-v 4/4 — equivalent, no standalone fix** |

**Merge order:** Problems A+B are ONE shared fix (one pyisa change) — but it is
**BLOCKED** by the ziccid-v regression (both sites). No pyisa fix can land until
the ziccid-v incompatibility is root-caused. Problem C (if C2) is independent
(TB store path) but cannot be locally verified — needs a CI/remote validation
strategy. The M-L1a copies (`sa-l1-pyisa-branch-pymtl3`, `sa-l1-ab-v-pymtl3`,
`sa-l1-siteB-v-pymtl3`) hold the A/B-proven deltas as reference for when the
ziccid-v blocker clears.

---

## Grill decisions (2026-09-08, user)

1. **Blocker path: root-cause the ziccid-v clash.** DISPATCHED → COMPLETE
   (analyzer a41c0bae0115c54b4). Mechanism found — see "ziccid-v clash
   mechanism" below. **GRILL RESOLVED 2026-09-08: measure cap-then-land
   (interim) — MEASURED → AUTHORIZED.** The cap-measurement verifier proved
   the fix-regime ziccid-v crawl COMPLETES at cycle **261,593** (PASS exit=1;
   not a true livelock — the memcmp word-loop beq@0x2138 hit 8,717 ≈ gold's
   finite 8,713, lcs monotonic, zero stalls). Canonical control PASS@184,484
   byte-identical; the +77,109 cycles are purely the fix-regime cost of the
   correct full memcmp. **Phase 2 AUTHORIZED: land Site B + ziccid-v cap raise
   to ~265-270K.** (M5-class mid-FT admission remains the eventual clean fix;
   deferred.)
2. **Fix site: Site B (compute template)** — mask the BOp compare to unsigned in
   `standard.isa:585` + regen `pyisa/out/` — is the chosen landing site when the
   blocker clears (A/B-equivalent to Site A on values/outcome, but fixes at the
   source and leaves the extractor path untouched).
3. **Sweep scope: 3 tasked tests only** (sll / xperm4 / ma_data) for the
   validation set when the fix lands; the other 4 CI timeouts (xperm8/rol/ror/
   fcvt_w) are out of scope for this arc.

## ziccid-v clash mechanism (analyzer a41c0bae0115c54b4, 2026-09-08)

**The pyisa fix makes ziccid-v's Sv39 `handle_trap` memcmp run its
architecturally-CORRECT full 512-word comparison loop, which canonical's
spurious-taken `bgeu`@0xffffffffffe0212c (word-loop bound) silently truncates
to ~54 words.** Under canonical (bug): the bound resolves spuriously-TAKEN on
100% of iterations → each memcmp exits the word loop after ~54 words and
returns a wrong "not-equal" FAST (913 word-loop iters/run) → handle_trap
tolerates the wrong result → ziccid-v PASSes @184,484 on a WRONG (truncated)
memcmp. Under the Site-B fix: the bound resolves correctly (0.2% taken) →
memcmp runs the full 512-word loop (5,941 iters, 6.5× the work; matches Spike
gold) → the model's mid-FT loop throughput (23% mispredict on the back-edge
`beq`@0x2138 + mid-FT decode overhead on the now-uninstalled bgeu) cannot
retire the ~270K-commit workload within 220K → TO.

**Evidence (A/B, det=1 perm=373326939):**
```
FIX (Site B, TO@220K):    bgeu@212c taken=11/5938 (0.2%, CORRECT)  beq@2138 misp=1353/5941  lcs=270323
CANON (bug, PASS@184,484): bgeu@212c taken=912/912 (100%, spurious) beq@2138 misp=491/913    lcs=175085
GOLD: 17 memcmp calls × full 512-word loop = the FIX's behavior (8,713 beq@2138 execs)
```

**The regression = a work-count increase (the fix's correct behavior) compounded
by the model's slow mid-block-loop throughput** — the long-open 2026-08-16
"Mid-block-branch bpred gap" / residual-#4 M5 GHR-coherence item. **The pyisa
fix is correct (matches gold) and is NOT the regression's origin; it exposes
the throughput gap.** Canonical ziccid-v's green resting on a silently-wrong
(truncated) memcmp is a latent correctness concern worth noting.

**Fix direction (functional spec):** ziccid-v inherently needs the M5-class
mid-FT loop-back admission work in tandem — the memcmp back-edge `beq`@0x2138
must become a coherent BTB-hit FT-exit (counter saturating at the committed GHR)
predicted taken each iteration WITHOUT relying on the bgeu's poisoned
spurious-taken install. The pyisa fix alone cannot land without either this M5
work OR a raised ziccid-v cap (~250-330K; completion under the fix UNMEASURED —
whether the crawl finishes at a higher cap or is a true livelock is still open).

## Flags (grill context)

- **ziccid-v incompatibility — RESOLVED (mechanism found).** The regression is
  NOT the poisoned-BTB-entry hypothesis (the working hypothesis was REFINED by
  measurement): it is the spurious-taken bgeu TRUNCATING the memcmp word loop.
  Under the fix the loop runs correctly (full 512-word, gold-matching) and the
  model's mid-block-loop throughput (the 2026-08-16 bpred gap / residual-#4
  M5) cannot retire the added work in 220K. **The pyisa fix is correct; the
  blocker is the model's predictor-reachability gap for mid-FT loop-backs.**
  Canonical ziccid-v green resting on a silently-wrong (truncated) memcmp is a
  latent correctness concern.
- **Fix path — GRILL-RESOLVED + MEASURED (interim, executing).** The cap
  verifier proved the fix-regime ziccid-v crawl is slow-but-terminating
  (PASS@261,593, not a livelock). Landing Site B requires a ziccid-v cap raise
  from 220K to ~265-270K. M5-class mid-FT loop-back admission (ADR-0019
  aligned) remains the eventual clean fix but is deferred (large, HOLD
  history).
- **ziccid-v latent correctness concern — RECORDED (user 2026-09-08).**
  Canonical ziccid-v green rests on a silently-wrong (truncated) memcmp — the
  spurious-taken bgeu exits the word loop after ~54 words and memcmp returns a
  wrong "not-equal" that handle_trap happens to tolerate. Holding the pyisa fix
  to protect ziccid-v preserves this latent wrong-result path. This means the
  "no regression" bar for the pyisa fix is partly an artifact of a buggy
  memcmp. Tracked in status.md Open Issues.
- **ma_data (Problem C):** the CI livelock regime does not reproduce locally.
  No local fix is verifiable for ma_data today; needs a CI/remote run or a
  narrowed repro.
- **Layout-sensitivity layer** (xperm4 analyzer): the bare worker's
  random-seed sensitivity (missing-constraint signature) is a genuine latent
  issue but does NOT block the pyisa fix. Separate follow-up.
