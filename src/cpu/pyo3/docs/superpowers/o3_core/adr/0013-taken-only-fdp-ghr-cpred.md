# ADR 0013: Taken-Only FDP GHR for All Conditional Predictors

**Status: Accepted (2026-08-17)**

**Context:** The branch-predictor Global History Register (GHR) drives the index
hash for the conditional predictors (gshare, TAGE). Historically the model used
**all-branch history**: `params.py:121` `TakenOnlyHistory = False`, and every
detected branch — taken or not-taken — shifted the GHR
(`gshare_cl._do_update_hist`: `(_next_ghr << 1) | (1 if taken else 0)`). The
result was that a never-taken branch contributes a 0 bit that permanently shifts
the history.

This all-branch convention collides with the decode-time BTB-miss **placeholder**
mechanism (ADR 0002 / BPredUnit §3.6). When a cold (BTB-miss) branch is
discovered at Decode, it is not in the BTB, so it was never speculatively
reflected in the GHR. At its commit-time corrective squash, the restored GHR must
equal the branch's own **pre-branch** value. Under all-branch history, the
predecessor branch's direction bit (0 or 1) sits in the GHR, so a placeholder
that cloned the immediate predecessor's checkpoint was **off-by-one** (the round-13
finding): the clone carried the predecessor's pre-branch GHR but not the
predecessor's direction bit. Fixing that required threading the predecessor's
taken bit into the clone, which is fragile and per-path.

The user's architectural decision (2026-08-17): **implement the taken-only FDP
(fetch-directed prediction) GHR convention for all conditional predictors in the
CL model** — only a *taken* branch shifts the GHR; a never-taken branch
contributes nothing (no bit, no shift, and — already the case — no BTB entry).
This is the convention gem5's TAGE-family uses (`tage-base.cc` "for taken-only
history we update only if the branch was taken"), and it **eliminates the
placeholder GHR-coherence gap by construction**: a never-taken predecessor no
longer injects a spurious 0 bit, so the placeholder's own pre-branch GHR is the
running GHR at its allocation, with no per-path predecessor-bit correction.

**Decision:** The model adopts **taken-only FDP GHR** for all conditional
predictors (gshare + TAGE). Concretely:

1. **Config:** `params.py:121` `TakenOnlyHistory` is flipped to `True`. A live
   `cfg_taken_only_history` parameter is threaded from `BPredUnitCL` into
   `GshareCL` and `TAGECL` (default `True`).
2. **GHR shift gate:** the GHR shift (`gshare_cl._do_update_hist`,
   `tage_cl._do_update_hist` — including TAGE's path history) is skipped when the
   branch is **not-taken**: `if cfg_taken_only_history and not taken: return`.
   The `cpred_update_hist_req` may still be issued for a not-taken branch; the
   predictor's update method drops it.
3. **Training replay gate:** the GHR/path-history replays in `_do_train`
   (squashed and non-squashed) are likewise gated on `taken`.
4. **BTB:** unchanged — it is already taken-only (both BTB-update sites gate on
   taken: `bpred_unit_cl.py:1114` commit walk, `:1305` corrective squash).
5. **Checkpoint list:** per-branch checkpoint allocation is retained (the
   hist↔checkpoint index alignment the placeholder mechanism depends on). A
   never-taken branch's checkpoint stores the unchanged GHR.
6. **Placeholder clone (superseded by the clone-DROP, 2026-08-17):** under taken-only the
   placeholder does **NOT allocate a distinct cPred clone** — it gets `condBbIdx=-1` and trains
   from the current running GHR. The clone is provably redundant under taken-only (its value
   snapshot equals the current GHR, which the `-1` fallback already uses) **and harmful** (the
   middle-inserted clone breaks the head-aligned `chkpt_release_head` invariant, leaking a
   checkpoint per placeholder — gshare has no middle-release primitive). Original rationale
   (superseded): a clone snapshotting the current running GHR = the placeholder's own pre-branch
   GHR. **Do NOT clone the predecessor's `entry.ghr`, do NOT apply the round-13
   `(entry.ghr << 1) | A_taken` advance.** The commit-time corrective-squash train replays the
   branch's taken mark from the running GHR.
7. **Scope boundary:** applies to **cpred** (gshare + TAGE). **bimodal has no GHR**
   (its update is a no-op) — excluded. **iPred** (indirect/jump predictor) is out
   of scope — its branches are unconditional (always taken), so it is behaviorally
   unaffected.

**Why this diverges from gem5 GshareBP (must not be "fixed back"):** gem5's
`GshareBP` uses all-branch history (`gshare.cc updateGlobalHistReg` always shifts
the taken bit; it has no `takenOnlyHistory` parameter — that parameter is
TAGE-family-only). This ADR is a **deliberate divergence** for the CL model: it
matches the FDP loop-predictor accuracy goal and resolves the placeholder GHR
coherence gap without fragile per-path correction. A future reader must NOT
revert this to all-branch to "match gem5 GshareBP."

**Consequences:**
- Counter indexes change for branches with a never-taken predecessor in history
  (data-dependent, intended). GHR width (`GshareGHRWidth=20`) is unchanged.
- The round-13 `(entry.ghr << 1) | A_taken` clone recommendation recorded in
  `plans/2026-08-14-plan-set-rv64vv-suite.md` is **superseded**.
- BPredUnit block tests that assert a never-taken branch shifts the GHR must be
  rewritten (e.g. `test_gshare_cl.test_update_hist_shifts_ghr_not_taken`).
- Spec updates: `BPredUnit_Block_Spec.md` §3.5/§3.6/§7, `Frontend_Block_Spec.md`
  §6, `params.py:121` comment, ADR 0002 (placeholder clone GHR bullet).

**Related:** ADR 0002 (placeholder, decode-time BTB-miss), BPredUnit §3.5/§3.6,
Frontend §6, `params.py:121`, gem5 `gshare.cc`/`tage_base.cc` (reference).

**Extension (2026-08-17) — BTB-miss allocates NO hist (gem5-decoupled-aligned):**
The CL model is **decoupled-front-end only** (this must not be confused with gem5's
coupled mode, where `bpred_unit.cc` looks up every conditional branch regardless of BTB).
In gem5's decoupled front-end (our analogue), `BAC::generateFetchTargets` only calls
`predict` when `branch_found = BTBValid` — a BTB-miss branch is **never looked up**, so
no `BranchInfo`/history/checkpoint is allocated for it. **Aligned rule:** a cPred
(gshare/TAGE) checkpoint is allocated **only for a BTB hit**. For a BTB miss, the lookup
returns `cond_taken=False`, `cond_bb_idx=-1`, and **no checkpoint is consumed** — so the
placeholder (which stores nothing, `condBbIdx=-1`) has nothing to orphan, and the
predict-time checkpoint-leak is eliminated by construction. This completes the
ADR-0013 arc: taken-only GHR + no-hist-on-btb-miss, both matching gem5's decoupled TAGE.
Implementation: gate `cpred_lookup_req` on `btb_hit` (only issue when `btb_hit ||
!requiresBTBHit`), `cond_bb_idx=-1` on miss — for **all cpred predictors (gshare + TAGE)**.
A new ADR `0014-btb-miss-no-hist-gem5-aligned.md` records this for ease of reference.
