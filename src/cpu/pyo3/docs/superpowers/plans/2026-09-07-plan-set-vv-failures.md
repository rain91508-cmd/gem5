# Plan-set: `-v-` integration failures from pyo3-ci report (2026-09-07)

Source: pyo3-ci report commit `33b12449fa` — `rv64ua-v-amoadd_d` (ERROR),
`rv64ua-v-lrsc` (ERROR), `rv64ud-v-fmadd` (TIMEOUT). All reproduced /
characterized on canonical HEAD `35272c349f` (ground-truthed 2026-09-07).

Three analyzers returned. **Two independent problems** (the two single-fire
tests share ONE root cause; fmadd is a separate, harder Sv39 class).

---

## Problem A — walk-vs-walk double-release: rv64ua-v-amoadd_d + rv64ua-v-lrsc
(SINGLE problem; both tests share the root cause and fix site)

### Root cause (both analyzers independently confirmed)
An atomic (AMO *and* SC) in this model is a **paired LQ-entry + SQ-entry that
share ONE mem-IQ LDA slot** `(cluster_id, iq_local_id)`. When such an atomic
is still in-flight (not released) at squash time, the single
`up_squash_walk` @update_once block releases that slot **twice in one tick** —
once in the LQ-partition loop (`lsq_parent_cl.py:~2002`, gate
`lda_issued && not _live_completed`) and once in the SQ-partition loop
(`~2041`, G2a gate `is_atomic && not wb_done`). The two per-leg gates are
independent, so neither sees the other's fire →
`[MEMIQ_SINGLEFIRE] ... double fu_real_complete in one tick`
(`mem_iq_cl.py:1332`, §3c, G3 unconditional assert).

### Evidence
```
amoadd_d:  fires ('fire',16748,0,seq=30181,'SQUASH_WALK_LQ:2002') +
           ('fire',16748,0,seq=30181,'SQUASH_WALK_SQ:2041')  (one AMO, both legs)
lrsc:      fires SQUASH_WALK_LQ:2002 + SQUASH_WALK_SQ:2041, seq=63063 (identical)
```
Same `seqnum` in both fires → one atomic's LQ twin and SQ twin each release
the shared slot. Crash cycle/idx drifts with schedule (CI 17599/0, local
16749/0; lrsc CI 25243/7, local 33797/0) — a pure same-tick ordering race.

### Why the just-merged sw fix (35272c349f) does not cover it
`U(up_once_load_translated) < U(up_squash_walk)` orders *completion writers*
ahead of the walk so the walk backs off. Here BOTH writers **are** the walk's
two partition loops inside one @update_once — no scheduling constraint can
order a block against itself. The G2a `wb_done` marker is also set only by
`up_clear` @update_ff **next cycle**; a squashed-before-completion AMO never
gets it, so both walk gates pass.

### Affected block(s)/function
`lsq_parent_cl.py :: up_squash_walk` (LQ-partition + SQ-partition release
branches). The mem_iq §3c assert is the detector, not the fix site.

### Cross-fix overlap (merge order)
This touches the SAME file/function (`lsq_parent_cl.py up_squash_walk`) as the
just-merged Problem-2 sw fix in `35272c349f` — but that fix is already in
canonical, and both `sa-amo-singlefire-pymtl3` / `sa-lrsc-singlefire-pymtl3`
copies were created AFTER it (they include it). No re-merge conflict.
**Consolidated into one implementer** (one mechanism) so the two tests are
fixed together in one pass of `up_squash_walk`.

### Proposed mechanism (functional spec) — restore single-owner release at the WALK SOURCE
Primary (generic dedup, both analyzers converge on it):
- Introduce a local `_walk_released` set at the top of `up_squash_walk`, keyed
  by the slot identity `(cluster_id, iq_local_id)`.
- BOTH the LQ-partition release branch and the SQ-partition release branch use
  check-then-insert: fire `fu_real_complete` only if the key is absent, then
  add it; otherwise skip the fire. `lq_squash_entry` / `sq_squash_entry`
  (the actual squash) are unaffected — only the broadcast is deduped.
- Invariant restored: at most one `fu_real_complete` per mem-IQ slot per walk
  pass; the first leg encountered (LQ loop runs first) owns the release, the
  SQ leg no-ops for that slot.

**Why sound:** pure same-block Python inside one @update_once — no new
scheduling constraint, no cycle, no cross-cycle handoff (does not touch the
pymtl3-modeling SAME-CYCLE rule → no UpblkCyclicError / Trap #14/#16/#17).
It is the sender-side mirror of `_seen_fire_this_tick` already used in mem_iq
§3c — pushing single-owner up to the source so the assert is provably dead
(what G3 intends). HW-friendly: bounded dedup (≤ one entry per atomic slot per
pass).

Alternative (narrower, for grill): designate a single owner **by type** — the
LQ (LDA-lifecycle) half owns the atomic's mem-IQ release; gate the SQ-walk
branch to skip `is_atomic` (keep any class with no LQ twin). More explicit per
ADR 0033 §9 but must confirm which classes (AMO/SC/LR) have an LQ twin
(evidence: both do for AMO and SC → generic dedup is safer).

### Repro recipe + validation
```
export PYO3_PYMTL3_COPY=/home/chenpeng/gem5/src/cpu/pyo3/sa-amo-singlefire-pymtl3
cd /home/chenpeng/gem5/src/cpu/pyo3 && PYMTL3_SEED=0 PYTHONHASHSEED=0 \
  timeout 600 python3 _run_one_test_worker.py rv64ua-v-amoadd_d --max-cycles 200000
```
(and the lrsc twin). Validation: `rv64ua-v-amoadd_d` PASS +
`rv64ua-v-lrsc` PASS + regressions `rv64ui-p-sw` (currently PASS — must stay),
`rv64ua-p-amoadd_d`/`rv64ua-p-lrsc` (machine twins PASS), and LSQParent +
LQCore + SQStore block suites (esp. `test_lsq_parent_cl_adr0033_squash_force_ack.py`).
≥3 schedule seeds / perms.

### Spec/ADR ref + flags
- Restores **ADR 0033 §9/§10** (LDA-lifecycle single-owner `fu_real_complete`),
  round-5 **G1a/G2a/G3**. The single-owner design was written for
  **walk-vs-completion**; it does not specify **walk-vs-walk** across the
  LQ/SQ partitions of one atomic — that's the gap. Recommend a clarifying ADR
  note (round-5 wording).
- **Hard decision (route to grill):** generic `_walk_released` dedup (primary)
  vs. narrower type-owner (LQ owns, SQ skips `is_atomic`).

---

## Problem B — rv64ud-v-fmadd TIMEOUT: Sv39 data-path demand-paging livelock

### Root cause — NOT an FP/FMA bug
The test livelocks in the Sv39 S-mode **demand-paging page-table-walk loop**
(`handle_fault` → `memcmp`, VAs `0xffffffffffe02124`–`...26b0`): on the
**second** pass the D-side walk sees the page-table stores as not-yet-landed
and never converges, so `sret`/tohost is never reached. FP datapath exonerated
(`-p-` twin passes @2034 cycles).

### Evidence
- CL retires 31,512 insts by 200K cycles and still climbing (~2.8× gold's full
  11,429), yet never writes tohost (`ffe01000`=0) — looping in the handler,
  not slow-but-correct.
- First PC divergence at commit **#1053**: gold takes `sret`→`ffe026a0` (walk
  progresses); CL takes `beqz a3`→`ffe026b0` (walk rejects the page).
- Walk-loop body `ffe026a0` commits: gold=124, CL=3 (one pass) → then CL enters
  the memcmp byte-tail (`ffe02150`): gold=3, CL=3931. Deterministic TIMEOUT at
  seeds (0,0) and (7,7), schedule-independent.

### Affected block(s)
The bare-metal TB Sv39 data-path walker **`_sv39_walk`/`_two_stage_walk`
(D-branch)** + **dcache store→load response / PTE-store visibility** in
`o3_testbench/o3_core_bare_metal_tb_cl.py`; secondarily
`lq_core_cl.py`/`sq_store_cl.py` store-response. NOT `fu_pool`/FMA/WriteBack
FP path.

### This is a KNOWN, GRILL-BLOCKED class (status.md Open Issues)
Matches the "Sv39 DATA-path demand-paging recovery (rv64uc-v-rvc,
rv64uziccid-v-ziccid)" Open Issue (R5 live) and the Sv39 ITLB fault-recovery
livelock lineage. The analyzer notes fmadd's `handle_fault` memcmp-page-walk
may be the **same** blocked issue or a distinct trigger.

### Proposed mechanism (functional spec, NOT a cap raise) — FLAGGED, needs grill
Restore the **same-cycle store→page-walk data visibility** the TB already
grants fetch (via `_dcache_fwd_probe`): a PTE store committed in the trap path
must be seen by the next D-side Sv39 walk of the same page within the
convergence window, so `handle_fault`'s `ld a3,0(a3)` reads the updated (non-
zero) PTE → the walk progresses. Invariant: *after `handle_fault` writes a PTE
and `sfence.vma`, a subsequent D-side walk of a mapped leaf must return the
post-store PTE.*

### Flags
- **FLAG 1 — hard decision:** NOT a cap-throughput fix; a cap raise cannot make
  a never-converging walk halt (CL already 2.8× gold without tohost).
- **FLAG 2 — scope:** confirm whether fmadd-v's `handle_fault` memcmp-page-walk
  is the *same* grill-blocked Open Issue as rvc-v/ziccid-v (one fix) or a
  separate trigger. The CI `-v-` timeout cluster (fmadd/fcmp/fcvt/ma_data/sll/
  orn/ror/xperm8) is one family, all Sv39-demand-paging.
- **FLAG 3 — spec gap:** block specs do not define a D-side same-cycle
  store→walk visibility contract (only fetch's `_dcache_fwd_probe`); a D-branch
  analog is a design decision, not a code patch. This is the same class that
  previously reached "implementation BLOCKED by grill-timeout."

---

## Problem B — CORRECTED DIAGNOSIS (design round 2, 2026-09-07)

**Round-1 root cause REFUTED by direct measurement.** The D-side Sv39 walk is
NOT reading stale PTEs and fmadd-v is NOT a demand-paging livelock:
- `_sv39_walk` D-branch already consults the store buffer via the same
  `_dcache_fwd_probe` as fetch (0 stale reads / ~35,000 watched; store→walk
  lag 0–2 cyc; leaf-PTE value timeline matches Spike exactly). The "#1053
  divergence" was a commit-logger artifact (CL logs the faulting fetch as a
  commit; streams realign immediately).
- Control flow is Spike-identical (handle_fault 4v4, handle_trap 5v5,
  pop_tf/sret 5v5, memcmp entries 2v2).
- **Actual failure = throughput:** stuck window (cyc 20–30K) IPC 0.13,
  `cpred_predicted` FROZEN while `all_squashes`/`load_committed` both grow
  (+426 each ≈ 1 late-resolve squash per load), zero page faults — the exact
  documented ziccid-v "never-predicted S-handler loop-back" signature
  (`vm.c:136` evict() memcmp, VA 0xffffffffffe02124–2164). **fmadd-v is a
  second instance of the OPEN ziccid-v residual #4** (BAC/FT-exit
  predict-reachability; `2026-09-02-plan-set-ziccid-v-memcmp-bpred.md`).
  The Open-Issue label "Sv39 DATA-path demand-paging recovery" is
  mechanism-mislabelled → rename.
- Options (b) walk-through-LSU / (c) commit-time write-through / (d)
  sfence-invalidates-line: all rejected (same-cycle cross-boundary loop /
  breaks TSO-canWB discipline / caches nothing — the probe reads backing mem
  + SQ overlay directly).
- Side finding worth its own small task (does NOT fix fmadd-v):
  `_dcache_fwd_probe` (TB, `o3_core_bare_metal_tb_cl.py:666`) matches
  `& ~0x7` and returns whole `st.data` — no byte-lane semantics for
  sub-dword/split PTE stores; and a non-speculative-store-in-SQ window it
  doesn't cover (needs a read-only SQ snoop port). Phase A = TB-only lane fix
  + an ADR writing the visibility contract ("PTE read = backing mem overlaid
  by canWB-not-drained stores, lane-accurate, youngest wins"); Phase B = SQ
  snoop port (real rv6ua regression surface). Analyzer recommends defer B.

Re-grill decision required: the user's earlier "design + implement the D-side
visibility fix now" was given against the now-refuted premise.

## Problem A — plan revision round 1 (2026-09-07) + round-2 analyzer verdict

Implementer faithfully realized the narrower type-owner rule (SQ-walk gate →
`is_sc and ...`; AMO release owned by LQ leg). Results: amoadd_d PASS @29107
(both seeds), p-twins pass, LSQParent 265/LQCore 118/SQStore 117 pass, sw
still pass — but **rv64ua-v-lrsc HANGS @300K both seeds**. Stop-rule plan gap
declared; round-2 analyzer dispatched.

**Round-2 verdict (overturns the leak hypothesis):**
- **NO leak from the narrower rule.** The only atomic SQ-leg fire the rule
  removed (seq 63063 — the round-1 crash pair) had its LQ twin in fire-state
  and firing in the same pass. Zero `!lda_issued` / `_live_completed`
  sub-cases anywhere.
- **The lrsc-v hang is a DIFFERENT, pre-existing wedge (M-C):** at the wedge
  there are NO valid IQ/LQ/SQ/ROB entries — but the **Int physical-register
  free list decays monotonically 224→0** (~0.5 regs/cycle from cyc 2000);
  rename can't allocate → dispatch quiesces → fetch freezes holding an
  unconsumed I-page-fault response (fault=12, demand-paging path). The
  narrower rule merely lets the sim survive past the crash to hit this
  pre-existing register-depletion wedge canonical never reaches (canonical
  dies first).
- **Canonical itself is broken under deterministic schedules:** it crashes
  24/24 `PYMTL3_SCHED_PERM_SEED` at cyc 23216 with `[MEMIQ_SINGLEFIRE]` — the
  G3 assert ("written to be provably dead") is ALIVE in canonical; the CI
  pass was id-order schedule luck.
- **A second, independent shared-slot hole (Crash-2):** `up_process`
  complement sites `PARENT_LQ_INVALID_SLOT:1538` + `PARENT_SQ_INVALID_SLOT_AMO:1711`
  fire the same slot/seq 29533 in one tick at cyc 19584 — present identically
  in canonical, NOT covered by any walk-gate choice.
- Decoupling proof: replaying canonical's removed second fire at the walk tick
  produced `mask=0x0` (a pure no-op — the first fire already covered the
  broadcast) — so the removed fires are not what hangs lrsc-v.

**Revised mechanism (functional spec):**
- **M-A (in-spec, plan's own PRIMARY = generic `_walk_released` dedup):** at
  the top of `up_squash_walk`, a local per-pass set keyed
  `(cluster_id, iq_local_id)`; BOTH legs (LQ gate unchanged, SQ gate restored
  to canonical `(is_sc or is_atomic) && ...`) use check-then-insert; LQ loop
  runs first → owns shared atomic slots; SC keeps its fire (never enters the
  set). = canonical fire set minus in-pass duplicates → no-leak by
  construction (canonical leaked nothing). Strictly dominates the narrower
  type-ban. HW: per-pass per-slot one-shot latch.
- **M-B (NEW structure → re-grill):** extend the same per-execution
  check-then-insert discipline to `up_process`'s complement fire sites
  (1478/1538/1677/1711/1862); fixes Crash-2. New mechanism element.
- **M-C (NEW problem → re-grill):** the lrsc-v TIMEOUT is NOT fixable by any
  walk/complement ownership rule — it's the register-depletion wedge. Needs a
  rename-alloc/free analyzer (FIP ring, commit-retire frees under the -v
  trap/demand-paging storm). p-lrsc completes before exhaustion (18.7K/53K);
  v-lrsc lives >46K.

**Meta:** `rv64ua-v-lrsc` outcome is a per-process schedule lottery under
BOTH rules (canonical: PASS-draw vs assert-draw; narrower: wedge-draw vs
complements-crash-draw) — unconstrained same-cycle races at the LSQ/IQ/FUPool
boundary (Trap #14 family). G3 assert is NOT provably dead in canonical.

**Re-grill needed:** (1) M-A vs keep narrower rule; (2) M-B now or defer;
(3) M-C (lrsc-v TIMEOUT) — tackle now, or re-baseline Problem-A acceptance
(fix the asserts, assign lrsc-v hang to M-C as a separate problem).

---

## Problem B — CORRECTED DIAGNOSIS v3 (predict-reachability analyzer, 2026-09-07)

**The fmadd-v "never-predicted residual #4" framing is REFUTED; real root cause
is a hist-pool reject-deadlock (L2) + a deterministic L1 functional divergence.**

- **L2 (the throughput collapse, per-iter ~46-50 cyc):** once the 64-deep
  `hist_buf` SM saturates, `BPredUnit._predict` rejects every predict
  (`bpu_hist_full`). BAC's rejection handling violates the spec's own state
  table: instead of stalling it emits a wrong-path fall-through FT with
  hardcoded `bb_idx=0` (`bac_cl.py:850`); the corrective squash then targets
  row 0, which is INVALID → `_do_squash` silently returns before
  `_bulk_squash_to`/train/install → pool never drains → reject → anchor-invalid
  → no drain. **Self-sustaining deadlock.** (install-on-first-taken works but
  is irrelevant: the install gate is never reached.)
- **L1 (deterministic functional divergence — FLAG):** memcmp's word loop exits
  the page legitimately via `bgeu@0x212c`, but at `0x213c-0x2148` the CL's
  `a1/a2` aren't equal where gold's are → the byte loop runs ~1,930 real
  committed iterations per memcmp call (gold: 2), yet memcmp returns "equal".
  Present identically in both perf regimes. Needs its own gold-trace-first
  analyzer (load/register-restore at 0x8000213c-2164).
- **ziccid-v NOW PASSES** in the current tree: measured 134,116 (squash) /
  168,497 (commit) / 149,014 (det=1 perm=3) — all < 200K. **status.md's
  279,975/185,369 baselines are STALE** (later merged fixes improved them).
  fmadd-v bad-regime = 215,355 (>200K ⇒ TIMEOUT at cap).

**Proposed mechanism (functional spec):**
- **M-A (recommended):** predict-rejection = true backpressure — restore the
  BPredUnit spec §2 contract ("BAC stalls on `bpu_hist_full`"): on a rejected
  predict, emit no FTQ entry / don't advance `bacPC` / retry next cycle (same
  shape as the existing FTQFull break). Invariant: no instruction carries
  `bb_idx=0` as a corrective-squash anchor because of a rejected predict; every
  BTB-hit branch is fetched with a prediction or a stall. Projected fmadd-v
  ~66-130K (<200K), HW-faithful (gem5 `bac.cc` `predictReady()` throttle).
- **M-E (companion, cheap):** never hardcode `bb_idx=0` for a rejected-predict
  FT — treat as non-branch for FTQ anchoring so inheritance supplies a live
  anchor (self-heal).
- **M-B (parallel root-of-root):** the release-starvation/cadence race (Open
  Issue 2026-09-06) that lets the pool hit 64/64.
- Rejected: FT-boundary redesign, predict-at-redirect, mid-FT placeholder,
  hist-depth bump, M5 GHR-coherence (counters saturated; not the blocker).

**Spec gaps (grill):** BAC §3.4 pseudocode (`if hist_full: return
(bb_idx=0,...)`) contradicts BPredUnit §2 ("BAC stalls"); and no ADR defines
`_do_squash` type-1 behavior when the corrective anchor row is invalid (silent
drop of release+train+install).

**Note on the Phase A probe fix:** the fmadd-v PASS@66,004 from the probe fix
is a DIFFERENT (good) regime — it does not fix the L2 deadlock or L1
divergence (those need the predict-reachability mechanism). Both are real.

---

## Problem A — Crash-2 single-owner design (round-3 analyzer, 2026-09-07)

**Live-reproduced** (not code reasoning): `rv64ua-p-lrsc`, seed 42, both
complement sites fire for the same shared slot `(cl=4, iq=0)` seq=1694 in one
tick at cyc 812 → `[MEMIQ_SINGLEFIRE]`.
- Mechanism: a single `MemUopType.AMO` bundle (fu_pool_cl.py:2283+2293) fires
  BOTH `fu_complete_lsq_load` (LQ half) AND `fu_complete_lsq_store` (SQ half)
  in the same cycle, both carrying the same `wbinfo.cluster_id/iq_local_id`.
  Squashed between issue and execute, both complement slots land in
  `up_process`; the load loop (lsq_parent_cl.py:1538) and store loop (1711)
  each free the shared slot → double-fire. Purely up_process-internal (both in
  one @update_once block) → ordering cannot fix it.
- **Design (user direction: single-owner, no dedup):** LQ half owns the AMO's
  shared slot (mirrors the Crash-1 walk narrower rule). Gate the SQ-invalidate
  site (1711) from `(is_sc or is_atomic)` → **`is_sc` only**.
  - SC is store-only (no LQ execute leg; fu_pool fires only
    `fu_complete_lsq_store`) → SQ owns SC's slot.
  - AMO always fires both legs together → the LQ complement (1538) is
    structurally guaranteed to own → no leak. If the LQ entry were recycled
    (H3 guard `seqnum != slot["seqnum"]`, the only LQ-not-fire case), a SQ fire
    would free the NEW occupant — wrong anyway, so suppressing is correct.
  - Discriminator `is_sc` vs `is_atomic` (insert-time, mutually exclusive, no
    new state). No dedup set.
- Validation: rv64ua-p-lrsc (currently crashes) must PASS + both single-fire
  asserts never fire; p-amoadd_d/_w, amoadd, lrsc (300K); p-twins; LSQParent/
  LQCore/SQStore block suites; ≥30 seed sweep (no orphan AMO slot).
- **Spec-gap (grill):** ADR 0033 §9/§10/Q13 assign LSQ `fu_real_complete`
  ownership for LDA but do NOT state which half of a paired atomic owns the
  shared slot at INVALIDATE time. Recommend an ADR 0033 §9 addendum (or new
  ADR) naming LQ/LDA as the AMO shared-slot release owner, SC as sole owner of
  its own slot.

## Problem M-C — rv64ua-v-lrsc register depletion (round-1 analyzer, 2026-09-07)

### M-C spec-vs-code clarification (2026-09-07, user review)
- **Is it a spec gap or a misaligned implementation?** It is a SPEC GAP created
  by an unreconciled interaction: ADR 0006 explicitly validates the FIP-clear
  ("clearing FIP is safe" on superseding squash) on the premise that cleared
  FIP entries are already-drained, but ROB 6i sets `reclaimed=True` at BEAT
  PRODUCTION (when handed to FIP), not at drain. So a superseding-squash clear
  drops not-yet-drained entries that are already marked reclaimed → stranded.
  The code follows §3.10/ADR 0006; the ADR's lifecycle premise is what's wrong.
- **Assertion (user request):** add a conservation/leak assert. The tractable
  check: at every FIP-clear site, assert the ring is EMPTY (head==tail /
  count==0) — a non-empty clear is a leak-by-construction. This catches missing
  frees (the current model only asserts double-frees). Pair with the fix
  (remove the clear) so the invariant "every allocation freed exactly once" is
  enforced going forward.
- **Fix (unchanged):** remove the FIP ring clear at the 3 superseding-squash
  sites; carry-forward + streaming drain + `cmt_fip_full` backpressure (matches
  gem5 `freeInstances` drain-across-squash; ADR 0002 already the governing
  backpressure). Plus the leak assert. Amend Commit_Block_Spec §3.10 (remove
  the clear mandate) + ADR 0006 (correct the "cleared = drained" premise).

### Round-1 analyzer findings

**Root cause (closed accounting, no speculation):** Commit's "FIP clear on
superseding squash" destroys in-flight squash-frees.
- class-0 Int allocs 19,660 vs frees 19,436 = net **+224 stranded** (wedge at
  cyc 44976); class-1 net +54. FIP pipeline: reqs_built=appended=13,277,
  popped=13,046, **deficit 231 = 39 clear events × ~5.9 regs**. Every stranded
  register (ecall-trap-storm PCs + trap-vector) was delivered into the FIP ring
  and vanished — the only place entries disappear (ring overflow=0, commit
  free-port drops=0, double-alloc=0).
- Mechanism: `commit_cl.py up_commit` clears the per-thread FIP ring
  (head=tail=count=0) at 3 superseding-squash sites (trap_squash ~L851,
  squashAfterPending ~L894, IEW-squash ~L967; Commit spec §3.10 "FIP empty
  before the new walk begins"). But ROB rev 6i marks each walked entry
  `reclaimed=True` at beat production (free-once across ranges), so the
  restarted walk NEVER re-emits the dropped entries → their newPhysRegs strand.
  The -v demand-paging/trap storm back-dates squash boundaries every ~1.5K
  cycles (39 clears), leaking ~6 Int regs each.
- `rv64ua-p-lrsc` leaks too (+40) but exits before depletion — why it passes.
  Any long -v run with superseding trap squashes bleeds ~0.005 reg/cycle →
  224-reg pool exhausts by ~45–100K. Explains the broader -v timeout family.

**Proposed mechanism (functional spec):** restore the invariant "every phys-reg
allocation is freed exactly once (commit-overwrite OR squash-recovery via FIP),
nothing discarded in transit". **Remove the FIP ring clear at all three
superseding-squash sites** — carry the ring across squash initiations, let the
existing streaming drain (§3.10 full `N_free` bandwidth during ROBSquashing)
plus `cmt_fip_full` back-pressure handle it. Correct because FIP entries are
dead-instruction dests (squash is never resurrected; ranges cumulative per 6i),
and free-once is guaranteed by `reclaimed` at push time. HW-faithful (gem5
`freeInstances` drains across squash). Rejected alternative (clear + reset
`reclaimed`) = double-free, HW-unfriendly.

**Affected:** `commit_cl.py` up_commit (3 sites); spec edit Commit_Block_Spec
§3.10 FIP-clear paragraph + pseudocode + trapSquash paragraph.

**Flags (grill):**
1. **Spec gap / spec-code conflict:** spec §3.10 POSITIVELY mandates the clear,
   while ROB rev 6i (USER-AUTHORIZED, undocumented in ROB_Block_Spec) makes it
   destructive. Resolution = amend §3.10 to the carry-forward rule
   (ADR-worthy). ADR 0002's "restart walk at new boundary" assumed re-emission,
   which 6i forbids.
2. Explains the broader -v timeout family (ziccid-v, fencei-v, demand-paging
   tests).
3. Run-to-run nondeterminism persists under det=1+PYTHONHASHSEED=0 (Trap #2/#13
   family) — flagged separately.
4. The `[MEMIQ_SINGLEFIRE]` assert on v-lrsc at HEAD is Problem-A's concern
   (separate); the copy's `MREG_KEEPGO` skip is diagnostic-only, never merged.

**Validation set:** rv64ua-v-lrsc TIMEOUT-cleared (expect PASS <150K +
`regs_dropped_by_clear==0`); p-lrsc unchanged; v-amoadd_d; trap-heavy -v tests
(ziccid-v, fencei-v); Commit/Rename/FreeList/ROB block suites.

---

## Problem B — M-B release-cadence (round-1 analyzer, 2026-09-08)

**Corrected premise:** the pinner is the **hist_buf row pool, NOT the
checkpoint SM** (task said "rej_chkptfull dominant"; measured: `rej_chkptfull`
frozen at 96, `chkpt_rows=56<64`, checkpoint SM has headroom; `hist_valid_rows=64`
pinned).

**Root cause = release-GATE (sub-case b), not a missing constraint (a) and not
pool sizing (c):**
- Commit runs fast (`commit_done=1/cyc`) → cadence-race (a) ruled out; no
  SCHED_BISECT / no missing U<U/M<U.
- The only steady-state hist drain is `hist_release_head` gated by the
  ADR-0016 block-end gate (`bpred_unit_cl.py:1316`): `if not
  _next_update_fsm_target_end and not endBlocked: return False`.
- **Type-0 (trap/simple) squash leaks held heads:** `_bulk_squash_to` releases
  the anchor's younger chain but never marks a committed mid-block conditional
  head as `endBlocked` (only type-1 corrective sets it, ~:1670). Storm heads
  (byte-loop `beq@0x2138`, `own=1 uncond=0 endBlocked=0`) are held indefinitely
  → fill trajectory `hist_alloc_pred=+3175 vs hist_rel_commit=+1764 +
  hist_rel_squash=+615` ⇒ net +796 leak → pool ratchets to 64 → M-A's stall
  caps fetch MLP → ziccid-v/fmadd-v collapse.
- Why M-A made it worse: pre-M-A the illegal bb_idx=0 fall-through kept BAC
  emitting → corrective-squash drained the pool (`hist_rel_squash`) → fast but
  wrong. M-A removed that drain channel and replaced it with a hard stall.

**M-B mechanism (functional spec):** invariant — "a hist row frees when its own
owning branch's basic block retires, not merely when the newest commit happens
to be end-of-bb." Two coordinated parts:
1. **Type-0/trap squash promotes the anchor head** (`_do_squash`/`_bulk_squash_to`,
   ~1550/1653-1680): when a type-0 squash truncates younger rows, if the anchor
   row is a committed conditional owning its checkpoint (`condOwnAlloc=1`) and
   its younger chain is gone, set `endBlocked=True` (mirrors type-1 :1670,
   ADR-0016 §2 "effective terminal of its own block").
2. **Release-key re-anchor** (`up_bpu_comb` adds a latched `commit_eob_boundary`
   from `bpu_update_tgt_end`; `_do_update_step` releases the head if
   `head_is_terminal_or_endBlocked OR boundary_passed_head`). Decouples release
   from the instantaneous newest-commit flag → backlog drains at up to 1
   row/cycle instead of 1/block-end.
HW-faithful (gem5 bpred_unit.cc commits per-branch, not per-end-of-bb);
spec §2.4 pseudocode already walks `while curr != target: release_head`. No new
cycle, no @update_ff interface call, NOT a scheduling constraint (Traps
#14/16/17 not engaged).

**Flags (grill):**
- **Spec gap / ADR-0016 tension:** the mechanism loosens "free only at
  end_of_bb commit". ADR-0016 §1 ties release to the ROB entry's monotonic
  `end_of_bb`; the implementation conflated "youngest-live end_of_bb" with
  "instantaneous newest commit flag". Recommend a new ADR / 0016 amendment:
  release keyed to a latched committed-block-end boundary; type-0 squash sets
  `endBlocked`. Confirm shared `[beq,jal]` rows (ADR-0015 promote) stay
  protected via `condOwnAlloc`/`cpredSquashTrained`.
- **Hard decision:** Part 1 (type-0 promote) only vs Part 1+2 (latched
  boundary). Recommend Part 1 first, measure, add Part 2 only if the pool still
  saturates. Do NOT bump `cfg_max_hist_depth` (defers the ceiling).
- **Premise corrected:** update plan-set Problem B v3 ("rej_chkptfull
  dominant") → hist_buf is the pinner.

**Validation:** ziccid-v + fmadd-v <200K across det=0 + perm{1,3} + both
cpred train modes; rvc-v no +32%; rv64si-p-dirty (ADR-0016 shared-row
protection must not regress); BPredUnit/FrontEnd/BAC/FTQ/StorageManager block
suites; gate assert: hist_rows < 64 with >4 free headroom sustained in the
former freeze window.

---

## L1 (M-L1a) — implemented, SELF-CORRECTED, re-validating (2026-09-08)

First implementer pass was over-broad: the uniform `branch_taken ⇔ (actual &
MASK64) != (npc_val & MASK64)` at `_extract_branch` also changed `c_beqz`/
`c_bnez` (they share category="BRANCH"; their generated compute() never sets
the flag → hard-wired not-taken), causing `rv64uziccid-v-ziccid` to slow 176,738
→ 261,593 (+48%). Corrected: the recompute is now **guarded on
`result.branch_taken`** so it can only CLEAR a poisoned taken flag, never raise
one — exactly the six generated B-types. Verified 1,050 B-type cases → 0
disagreements; `C_beqz` direction unchanged. fmadd-v PASS@51,218; rvc-v
39,673 (canonical 70,156); block suites green; `pyisa/out/` byte-identical.
Re-validating the full regression + ziccid sibling + memcmp-vs-gold commit log
before merge.

## M-C (revised assert) — implemented, VERIFIED, ready to merge (2026-09-08)

Point-in-time empty-ring assert REMOVED; revised discard-site set added
(`[FIP_OVERFLOW]` push-overflow unreachable, `[FL_PORT_DROP]` free-port cap,
`[FIP_RING_STATE]` drain-port cap). All silent in legitimate runs; negative
test (clear restored) catches the real leak (`regs_dropped_by_clear=231` →
conservation assert fires). v-lrsc PASS@60,655 (det/perm 0-3); regressions
green; Commit 65/Rename 84/FreeList 23/ROB 59. FreeList_Block_Spec §6.4 + ADR
0002 amended. ONE doc-sync flag: `Commit_Block_Spec.md` L390/L443 still carry
the old "empty-ring assert" wording — replace with the discard-site set before
merging.

---

## L1 (M-L1a) — FINAL (2026-09-08)

**Merge-ready for the mechanism, with one measured cost for the grill to own.**
- Fix: `_extract_branch` recomputes `branch_taken ⇔ (actual_target & MASK64) !=
  ((pc+inst_size) & MASK64)`, GUARDED on `result.branch_taken` (clears a
  poisoned taken flag only, never raises one → exactly the six generated
  B-types; `c_beqz/c_bnez` unchanged, proven 1,050 cases → 0 disagreements).
  Threaded through `fu_pool_cl.py` (the sole CL consumer). No `pyisa/out/`
  edits (byte-identical); ADR 0003 (pyisa_Execute_Adaptation) note written.
- Correctness: PERFECT — 293 hi-VA memcmp PCs match gold, byte loop 2 iters
  (gold 2), poisoned-flag census 1,919/6,001 → 0/4,208, fmadd-v TIMEOUT→PASS
  (49,154/51,218 across seeds), regressions green (FUPool/Decode/BPredUnit,
  rvc-v faster, lrsc, p-sw), block suites pass.
- **COST (grill):** `rv64uziccid-v-ziccid` 176,738 → **261,593** (+48%,
  PASS under the raised 360K cap) — attributable to M-L1a itself (removing the
  false-taken events changes legitimate direction-predictor training), NOT the
  compressed-branch over-reach (both forms measure the same). It is a
  performance/plan-set observation, not a correctness regression. Root fix at
  the generator (`standard.isa:585` BOp + regen) left open — once regen'd the
  extractor recompute becomes an identity.

---

## M-B (Part 1+2+3) — implementer PLAN GAP, needs a trap-vs-resteer discriminator (2026-09-08)

**Part 1 regresses the ADR-0016 shared-row guards (the exact risk the plan
flagged); Part 2 alone is sound.** Implementer evidence:
- Part 1 (`_do_squash` type-0 promotes `endBlocked` on a committed conditional
  anchor) fires on ANY `bpu_squash_type=0`, but type-0 conflates the TRAP
  squash (the analyzer's leak case) with the plain FETCH-RESTEER/DRAIN squash.
  On the resteer case it stamps `endBlocked` on the `[beq,jal]` SHARED row
  (ADR-0015 promote-in-place, condOwnAlloc=1) → premature train+release →
  predictor corruption. rvc-v 39K→250K TIMEOUT, dirty TIMEOUT.
- Part 2 alone (latched commit_eob_boundary; P1 OFF): rvc-v PASS@59,418 —
  SOUND. fmadd-v full M-B PASS@48,027 (Part-3 assert silent). ziccid-v full
  M-B still TIMEOUT@250K (target unmet). Negative (P1,P2 OFF): Part-3 assert
  FIRES on beq@0x80002078 held-committed-head (>4 cyc) — the assert catches
  the leak. Block suites 96/28/96/130/72 all pass.
- **Plan gap (mechanism change):** Part 1 needs a **trap-vs-resteer
  discriminator** in `BPU.Squash` (a `bpu_squash_is_trap`/origin field) so
  `endBlocked` promotes ONLY on trap squashes. The authorized wording has no
  discriminator → faithful translation regresses. Route back to grill.
- **Part-2 flag:** "boundary_passed_head" must be evaluated for THIS head, not
  "any live boundary" (implemented as head-is-oldest⇒live-latch; if a chain
  walk were needed it would close an `hist_buf.up_process ↔ up_bpu_comb`
  cycle → a scheduling constraint (forbidden). rvc/fmadd say the head-oldest
  drain suffices.
- **Open resolution candidates for grill:** (a) add the trap discriminator,
  keep Part 1+2+3; (b) drop Part 1, ship Part 2+3 only (rvc/dirty safe, but
  does ziccid-v converge <200K? — the P1-OFF/P2-ON ziccid run was in flight);
  (c) keep Part 2+3 + a NARROWED Part-1 (trap-only via the discriminator).

---

## L1 (M-L1a) — HELD (user decision 2026-09-08), revert complete

**Characterization conclusive: L1 is a GENUINE deterministic ziccid-v
regression, not schedule noise.**
- WITH L1 on canonical: **8/8 deterministic TIMEOUT @360K** (perms 0-7).
- Pre-L1 control (stash): **4/4 PASS @184,484** (exact, schedule-invariant).
- Copy-vs-canonical seed42 gap (271,522 PASS vs 360K TIMEOUT) = `id()`/ASLR
  cross-process nondeterminism in DynamicSchedulePass (`PYTHONHASHSEED=0`
  pins string hashing only); it matters ONLY because L1 inflates ziccid-v
  184,484 → near/over the 360K cap, putting it where variance flips
  PASS↔TIMEOUT. Base at 184K is too far below to flip.
- Mechanism: L1 reclassifies the six hi-VA B-types taken→not-taken when
  target==fallthrough; semantically correct, but ziccid-v does not tolerate
  the >96% runtime blow-up.
- **User decision: HOLD L1.** Reverted from canonical (phase_executor.py +
  fu_pool_cl.py + ADR 0003 note restored to HEAD `13e71481c9`). The L1 work
  is preserved in `sa-l1-pyisa-branch-pymtl3/` for a follow-up once M-B's
  training-cadence fix can make it viable (the fix is correctness-real; the
  blocker is the predictor-training churn it exposes on ziccid-v's hot
  B-types). fmadd-v passes at 128,940 locally regardless (CI timeout was env
  artifact).

---

## M-B — Part-1 trigger CONFIRMED, refutes several premises (round-2 analyzer, 2026-09-08)

**The regressing squash is a FETCH-RESTEER via `bac_resteer` (BAC priority 4,
up_tick → `_squash_bpu_histories` → `bpu_squash_to`, bac_cl.py:996), NOT a
trap, NOT a decode-resteer, NOT a BTB-miss uncond resteer.** It is an
FTQ-lower-bound / stale-FTQ-head resteer to fetch's current PC — not a branch
resolution. First promote at cyc 18567 (seeded, reproduced), anchor = ordinary
BTB-hit conditional (pc=0x...e024c4, condOwnAlloc=1) with its own checkpoint;
NOT a shared `[beq,jal]` row (that premise REFUTED — jal rows separately owned
per ADR-0015 §2).

**Canonical semantics confirmed:** type-0 Simple `_do_squash` = only
`_bulk_squash_to` (no endBlocked, no train, no BTB update); `endBlocked=True`
exists only under type-1. So canonical already keeps the user's semantic — a
resteer installs BTB but never trains/releases the ANCHOR (it does truncate
younger rows, correctly undoing younger speculation). Part 1 is PURELY
ADDITIVE corruption (promoted row's commit-walk trains cPred + shifts GHR +
releases hist + releases checkpoint + re-installs BTB for a branch that never
resolved).

**Deeper findings (re-scope):**
1. **Part 1 is UNREACHABLE for traps in the current wiring** — the BPU has ONE
   pending-squash slot/thread; `_buffer_squash` overwrites; the commit-origin
   Simple sends `bb_idx=-1` (always OOB early-return); the decode Simple never
   fires. → a "trap-only" gate = dead code; it CANNOT fix the +796 leak it was
   written for.
2. `rv64si-p-dirty` TIMEOUT is NOT a Part-1 regression (times out with P1 off
   too) — separate pre-existing defect.
3. **Spec gaps (grill):** (a) one-slot squash-overwrite handshake gap (BAC
   emits 2 squashes/cycle, BPU has 1 slot → trap-history-truncation silently
   never happens); (b) ADR-0015's causal story needs revision (promote-on-
   non-resolution, not shared-row); (c) dirty needs its own analysis.

**Consequence:** M-B as-designed cannot work. The trap-vs-resteer discriminator
is either dead code (Part 1 unreachable for traps) or requires fixing upstream
defects (the squash-overwrite + `bb_idx=-1`) that are themselves spec-gap
territory. The leak mechanism needs re-examining given Part 1 is unreachable.

---

## M-B revision (P2+P3 only) — clean plan gap: target still unmet (2026-09-08)

**Faithful revision realized** (Part 1 dropped — type-0 promote removed, rvc-v
regression ELIMINATED: rvc-v PASS@59,418 squash / 59,468 commit; block suites
96/72/96/130/28 pass; Part-3 asserts silent in 20 legitimate runs + fire on
the negative check; no constraints added).
**BUT the primary target is NOT met:** ziccid-v TIMEOUT in all 8 configs
(<200K); fmadd-v PASS only in squash mode, TIMEOUT in commit mode. The Part-3
held-head assert stays SILENT (drain works) — so it's NOT the +796 held-head
leak anymore. Two NEW stall signatures:
- squash-mode: `BPU:hist=41 FTQ:[cnt=0] fetch parked FtqWait` at
  0xffffffffffe02124 — a DIFFERENT deadlock (forward progress frozen, pool NOT
  pinned at 64).
- commit-mode: hist=64 = checkpoint-SM pin → M-A stall.
**Conclusion:** P2+P3 alone does not fix ziccid-v/fmadd-v; the predictor
training problem is deeper than the release gate. Both targets already PASS in
the current tree WITHOUT M-A/M-B (fmadd 128,940 / ziccid 184,484). This is a
multi-round predictor-architecture issue, not a quick fix. Per the workflow,
report UP (do not iterate further without user direction).

---

## Execution / merge order
- **Problem A** (lsq_parent_cl.py `up_squash_walk`) — one consolidated
  implementer on `sa-amo-singlefire-pymtl3`; the sw fix (35272c349f) is already
  in the copy. No conflict with Problem B (different files: TB vs lsq_parent).
- **Problem B** (Sv39 data-path walk visibility) — grill-blocked class; do NOT
  implement without a resolved design decision (FLAG 2/3). Likely belongs to the
  existing Open Issue rather than this fix batch.

## Problem B — RESOLUTION v2 (verification sub-agent, 2026-09-07)

**Phase A probe fix: merge hygiene PASS, but the ~2× fmadd-v speedup claim is
REFUTED — the fix is a genuine PTE-read correctness bug fix, NOT a fmadd-v
fix.**

Independent canonical verification:
- The OLD `_dcache_fwd_probe` was genuinely WRONG: it returned the full 8-byte
  `st.data` even for sub-dword stores, with no exit-store suppression and no
  CBO handling → wrong PTE reads. (The "0 stale reads / behavior-neutral"
  round-2 conclusion was refuted by the sub-dword case.)
- The NEW lane-accurate probe mirrors the real writeback path (exit-store
  suppression, CBO.ZERO/INVAL/CLEAN/FLUSH, oldest→youngest lane overlay,
  memory fallback for uncovered lanes).
- **BUT the "fmadd-v 128,940→66,004" was an artifact:** on canonical, fmadd-v
  is 128,940 cycles BOTH pre- and post-fix (bit-reproducible). A controlled
  same-directory A/B (probe fix vs base, in /tmp) showed ZERO cycle effect on
  fmadd-v/rvc (55,998 vs 55,998). The 66,004 reading was tree-location /
  schedule sensitive, not a fix property. The probe DOES affect paging tests
  (dirty 2279 fix vs 2201 base), so it's live — just not on fmadd-v.
- Regressions green: rv64si-p-dirty@2333, rv64ui-p-add@2453, rv64uc-v-rvc@70156.
- `rv64ua-p-lrsc` ERROR is the SAME pre-existing `[MEMIQ_SINGLEFIRE]` (Problem
  A) — confirmed via A/B on pre-fix AND post-fix trees; M-mode never reaches
  the probe (walkers return early at `bare or satp_mode==0`).
- CORRECTED MOTIVATION: merge justification = the real PTE-read correctness
  bug (sub-dword/exit/CBO mishandling). It does NOT fix or speed up fmadd-v;
  fmadd-v's timeout is the predict-reachability deadlock (M-A) + L1
  divergence (see v3 above), exactly as that analyzer concluded.
- New lane test `test_dcache_fwd_probe_lane.py` (8 cases) passes, binds the
  real unbound probe (not a mock).
- Merge hygiene: fix-only (54+/16−, two hunks inside `_dcache_fwd_probe` +
  contract), NO diag leak (grep clean), py_compile OK, probe byte-identical to
  copy.
- Status: working-tree edit + untracked test NOT yet committed (awaits the
  user's confirmation given the refuted speedup premise). Phase B (SQ snoop)
  stays deferred.

## Grill gate (2026-09-07) — user decisions

- **Problem A:** NARROWER type-owner mechanism — the LQ (LDA-lifecycle) half
  owns the atomic's mem-IQ slot release; gate the **SQ-walk branch to skip
  `is_atomic`** (keep the fire for `is_sc` — evidence: SC fires only the SQ leg
  77× / LQ 0×, so SC's release must stay on the SQ leg). The implementer MUST
  verify no leak/hang: the LQ leg must reliably free the AMO's mem-IQ slot in
  every case the SQ leg used to (validate amoadd_d + lrsc + machine twins +
  LSQParent/LQCore/SQStore across ≥3 seeds/perms; a hang = plan gap).
- **Problem B:** DESIGN + IMPLEMENT the D-side visibility fix now (not deferred).
  Since FLAG 3 (spec-gap: no D-side same-cycle store→walk visibility contract)
  is unresolved, run one design-analyzer round to produce the concrete mechanism
  (D-side analog of fetch's `_dcache_fwd_probe`) BEFORE implementing.

## Consolidation note
The amoadd_d and lrsc analyzers independently reached the SAME root cause and
fix site (`lsq_parent_cl.py up_squash_walk`), so they are merged into ONE
Problem-A implementer (single mechanism, one pass). `sa-lrsc-singlefire-pymtl3`
is retired; the lrsc regression is run from the amo copy.
