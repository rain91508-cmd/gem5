# ADR 0015: Unconditional Resteer Owns a Hist Row + Deferred Conditional Placeholder

**Status: Active (2026-08-19: parts a-c merged; 2026-08-26: no-branch FT inherits previous bb_idx — see addendum)**

## Context

`rv64uf-v-fadd` / `rv64uc-v-rvc` exit `0x41` traced to a **BB`, the initial shared anchor of a
no-branch FT (ADR 0014 "definitive root-cause", 2026-08-18). A single no-branch FT
(`is_branch=False` → `bb_idx=0` default, `bac_cl.py:817`) contains **two** BTB-missed
branches: a **conditional `beq`** (0x2138) and, later in the same block, an **unconditional
`jal`** (0x214c). Today:

- The conditional `beq` gets a decode-time **placeholder** (type=2, `is_btb_miss`), which
  allocates a fresh hist+checkpoint row and patches the branch's ROB `bb_idx` via
  `_cfg_bac_get_last_valid_bb_idx` (`decode_cl.py:1690-97`, gated `if is_btb_miss`).
- The unconditional `jal`'s Case-2 resteer (`decode_cl.py:1559-76`) issues a type-1
  corrective squash that **collapses into the shared `bb=0`** — the same row the `beq`'s
  placeholder owns — writing *its* target `0x2160` over the `beq`'s `0x2124`
  (`_bulk_squash_to(tid,0)` + `entry["target"]=...` at `bpred_unit_cl.py:1344-70`). The BTB
  then trains `0x2138 → 0x2160`, fetch emits six `0x2124`/cycle, and a misaligned `memcmp`
  yields exit `0x41`.

## Decision

Two coupled changes, arrived at iteratively across this design session:

**1. The conditional BTB-miss placeholder is deferred from decode to resolve-time — or
dropped.** The `beq` does not pre-allocate a row at decode (`not taken` allocates nothing;
`taken` → the resolve/commit squash anchors on the FT's own bb and restores the GHR from the
**current running GHR**). Under ADR-0013 **taken-only** GHR, the placeholder's pre-branch GHR
== the current running GHR, so a `condBbIdx=-1` (ADRs 0013 §6/0014) anchor is valid — no
predecessor-clone, no both-lists mid-insert. Since the BTB is taken-only, a not-taken
conditional contributes no row and no train.

**2. The unconditional `jal` resteer allocates its OWN hist + sub-predictor checkpoints at
resteer time** (the session's key proposal). The Case-2 resteer already carries
`dec_bpu_pc`(jal PC), `dec_bpu_next_pc`(target), `dec_bpu_is_call`, `dec_bpu_is_uncond`
(`decode_cl.py:1673-78`) — everything to seed a row. It gets a **fresh `bb_idx`**, patched
into the branch's ROB entry via the SAME `_cfg_bac_get_last_valid_bb_idx` mechanism the
conditional placeholder uses — extended from the Case-3 (`is_btb_miss`) gate to the Case-2
(uncond resteer) gate. The `jal` thus owns a distinct row: its type-1/BTB update targets its
own block, and RAS/iPred checkpoints (for `jal` as call/link) restore from its own row.

## Why this is coherent (and simpler than today)

Each of the two branches now has a distinct ownership of the hist/checkpoint structures:

| branch | today | proposed |
|---|---|---|
| **`beq`** (cond, BTB-miss) | Case-3 placeholder allocates row+chkpt | **no pre-allocation**; taken → resolve-squash anchors on FT bb, GHR from running GHR; not-taken → nothing |
| **`jal`** (uncond, always-taken) | Case-2 squash collapses into shared `bb=0`, poisons `beq`'s row | **owns its own row + checkpoints at resteer**, patched into ROB |

Net: the uncond resteer has its own hist row + sub-predictor checkpoints; the conditional has
no decode-time row; the two no longer share `bb=0` → the `0x2124→0x2160` poison is
**structurally impossible**.

**This also cleanly resolves the ADR-0014 "plan-gap"** (`_do_predict_for_predecode` carrier is
dead code; the "real missing link" was that a DirectUncond in a no-branch FT shares `bb=0`):
instead of keying the corrective squash by PC (fix (b), a CL hardening), we give the uncond
resteer its own row (closer to gem5's per-branch `PredictorHistory`).

## Consequences / what this supersedes

- **`_bulk_squash_to(tid, bb)` requires a `valid` entry** (`bpred_unit_cl.py:1339-44`). A taken
  conditional with NO row would leave the resolve/commit squash with no GHR-restore anchor —
  so (1) still needs the taken branch's FT bb to be `valid`/allocatable *at resolve*. This is
  the "deferred placeholder" form: the row appears at the taken-squash, not decode. For a
  truly anchor-less taken branch, the resolve-squash must allocate the row (the promotion).
- **The `_lvb`/`_cfg_bac_get_last_valid_bb_idx` patch must be widened to Case-2** (the sole
  implementation delta): currently gated `if is_btb_miss` (`decode_cl.py:1690-97`); the uncond
  resteer needs the same fresh-row-alloc + ROB-bb_idx-patch. Without it, the `jal` still
  collapses into `bb=0`.
- **GHR restore for the taken conditional** uses the running GHR (taken-only ≡ pre-branch),
  no predecessor clone — reinforcing ADR 0013 §6 clone-drop; supersedes any both-lists
  mid-insert complexity for the deferred case (ADR 0014 consequences §implementation).
- **The `jal`'s RAS/iPred checkpoints** (when `is_call`) restore from its own row — a call/indirect
  branch owns its checkpoint like any BTB-hit branch.

## Grill resolution (2026-08-18)

**Q1 — taken conditional (DECIDED):** the taken conditional **inherits the FT's own bb** (the
FT's block ends at the cond), `condBbIdx=-1` → GHR restore from the **current running GHR**
(ADR 0013 taken-only). **No new row** for the cond; not-taken → nothing. This is the
"defer + inherit" form (option A). The analyzer confirmed on clean master the FT-bb entry
(`bb=0`) is `valid` at first resolve and `_bulk_squash_to` already re-trains the anchor row in
place, so no new allocation primitive is needed for the *cond* — it reuses the existing row.

**Q2 — uncond `jal` (DECIDED, extended 2026-08-18):** allocates a **fresh row + sub-predictor
checkpoints at its Case-2 resteer**, patched into the branch's ROB `bb_idx` via the
`_cfg_bac_get_last_valid_bb_idx` mechanism, widened from the `is_btb_miss` (Case-3) gate to the
Case-2 gate. The two branches in the same FT are then **distinct rows** → `0x2124→0x2160` exists
is impossible. Scope: this is automatically BTB-miss-only (a predicted-taken uncond found by the
BTB redirects at predict and never hits Case-2), so widening targets exactly the BTB-missed
uncond without over-allocating. **Ordering decision (the implementer hit a design collision:
BAC's priority-3 treats placeholder (no-redirect) and corrective (redirect) as mutually
exclusive):** the uncond resteer does BOTH, in ORDER — first **allocate** the fresh row
(own bb_idx patched to the ROB via `_lvb`), THEN **issue the corrective squash** targeting that
row (redirect fetch + train the jal's own entry). This mirrors a BTB-hit uncond (own
PredictorHistory + redirect).

**PLAN-GAP (2026-08-18, implementer ab08e21a faithfully translated Q2):** the type=2 placeholder
machinery CANNOT express "allocate a fresh row then same-cycle corrective squash."
(1) The CL has a single-slot `_pending_squash_req` + StorageManager squash-to capacity=1 → cannot
do type=2-alloc + type=1-corrective in one cycle; even with a FIFO, the type=2 `write_entry` is
committed NEXT cycle so the same-cycle type=1 sees the fresh row invalid and no-ops.
(2) A type=2 alloc for a taken uncond trains the BTB (gated `cfg_update_btb_at_squash=True`),
changing the mid-block jal from pristine's always-mispredicted "deferred TODO" state into a
BTB-hit branch → fetch livelock (auipc loop); suppressing the BTB update removed that livelock
but the fresh-row commit-walk still disturbs beq/jal/si-p-dirty commit timing → hangs.
(3) fadd/rvc also hit a SEPARATE pre-existing `0xffffffffffe00xxx` PC-sign-extension defect at
high cycles. Result: rv64uc-v-rvc 0x41 structurally removed (0x41 gone → TIMEOUT@60000),
rv64uf-v-fadd NOT fixed, regressions beq/jal/si-p-dirty PASS→TIMEOUT, 235 block tests PASS.
**Recommendation: re-design Q2 — the "fresh row for the jal" cannot ride the type=2 machinery
without (a) a same-cycle-visible write or a 1-cycle-deferred corrective, or (b) accepting the
BTB-train side effect and fixing the mid-block-branch livelock it introduces. May need a
dedicated BAC-side allocation that does NOT go through the placeholder/BTB path.**

**REVISED MECHANISM (2026-08-19, analyzer ac30bef1) — Direction 2 wins: 1-cycle-deferred
corrective via a pre-filled fresh row + BTB-neutral alloc.**
The implementer's "type=2 write not same-cycle visible" is TRUE only because `_buffer_squash`
passes `None` to `hist_insert_after`; **passing the FULLY-SEEDED placeholder data in the insert
makes the row same-cycle visible** (`get_by_index` checks `_pending_pi_data` before the
next-cycle `_next_data_upd_*`). Then:
- **Cycle N (decode Case-2 resteer):** decode sets `dec_bpu_uncond_alloc`; BAC priority-3 issues
  a **type=2 placeholder squash** whose `_buffer_squash` does `hist_insert_after(tid, anchor,
  <fully-seeded data>)` (pc=jal pc, target, type, call, uncond, actuallyTaken, `condBbIdx=-1`).
  The row is `valid` same-cycle via `_pending_pi_data`. BAC re-anchors `_last_valid_bb_idx` →
  fresh row and `_squash(corrected_pc, tid)` redirects. **BTB-neutral:** skip the BTB update for
  the uncond-alloc (`_do_placeholder_alloc` BTB block gated off) so the mid-block jal stays in
  pristine's "always-mispredicted" state — no auipc livelock.
- **Cycle N+1 (decode re-drains the target FT):** the jal re-decodes with `fd_inst_bb_idx`
  patched to ITS OWN row (the `_lvb` patch extended to Case-2 — ADR-0015's sole implementation
  delta). Decode/BAC issues a **type=1 corrective squash targeting the now-valid fresh row** —
  marks mispredict, corrects the row, trains sub-predictors. This is a 1-cycle-deferred
  corrective, structurally the same as the existing commit-time corrective path.
- **Hard decision (analyzer recommendation):** the type=1 corrective fires at DECODE (next
  cycle), matching the existing Case-2 resteer semantics — the jal IS the redirect. Not commit.
- No new StorageManager capacity: one insert (N) + one squash (N+1) in different cycles
  (`cfg_max_inserts_per_cycle=1` sufficient). New interface field `bpu_squash_uncond_alloc_flag`
  on `BPUSquashReq` (already threaded by the implementer).
- **Spec-gap to add an ADR addendum:** the same-cycle-visible `insert_after(data)` path is the
  legitimate alloc mechanism (the spec §1.3a implies it; the code defers write_entry).

**PLAN-GAP 2 (2026-08-19, implementer ac0cadfbac1c8cdc3 — mechanism-level, NOT a translation
error):** the revised "1-cycle-deferred corrective via seeded fresh row" is **un-implementable as
specified**. The seeded `hist_insert_after(tid, anchor, insert_data)` (same-cycle-visible via
`_pending_pi_data`) landed and block tests pass (394/0), but the "cycle N+1 re-decode + REUSE"
assumption is structurally false: a mid-block **one-shot `jal`** (0x80002078, 0x80002964,
0x800000bc) redirects fetch PAST itself, so the same PC is never re-decoded, and the deferred
type=1 corrective riding `_state_last_placeholder_bb_idx` REUSE **never fires**
(`reused=False` on every alloc; rows 3,5,8,13,18,... monotonically grow) → **each uncond resteer
leaks a hist row until the 64-entry hist_buf exhausts (`no free entries`)**. Interleaved
bne btb-miss placeholders re-anchor `_last_valid_bb_idx` away from the jal's row, so REUSE
cannot match even a live row; the seeded rows + vm_boot `0x8000294c bne` corrupt the
0x80002950 FTQ entry (`is_branch=True` → fetch livelock). Results: fadd `ERROR no free
entries`, rvc/beq/jal `TIMEOUT@60000`, si-p-dirty `FAIL exit=9`, block tests 394 PASS/0 FAIL.
**Escalated (cap reached).** The fresh-row mechanism needs either (a) a genuine same-cycle
alloc+corrective (the PG-1 collision), or (b) a decode-side corrective keyed by PC not REUSE, or
(c) re-scope to the separate `0xffffffffffe00xxx` PC-truncation defect.

**REVISED MODEL (2026-08-19, user design + analyzer a4f7715c) — shared-bb PROMOTE-IN-PLACE,
NO new row (abandons the fresh-row alloc that leaked).**
In a no-branch FT (`bb_idx=0` on all instructions), NO branch pre-allocates a hist row:
- **(fetch/decode)** cond branches are ignored (no placeholder); uncond branches resteer (existing
  Case-2).
- **The uncond PROMOTES the inherited bb=0 to itself** at its Case-2 resteer — writes its own
  pc/target/taken into the shared row.
- **At the cond's RESOLVE time (IEW/commit), if taken, IT re-promotes bb=0 to itself.**
- Ordering holds (jal promotes at decode, cond at IEW/commit — later), so last-promoter-wins is
  correct: beq taken → cond overrides (jal was wrong-path); beq not-taken → bb stays the jal's.
- Block shape `[conds...][uncond?]` holds for the live path (uncond terminates the block, always
  last decoded branch).
**Key finding (the poison mechanism made precise):** today the type-1 corrective writes
`entry["target"]`/`entry["actuallyTaken"]` but NEVER `entry["pc"]` (bpred_unit_cl.py:1311-17), so
the jal's resteer at bb=0 updates the BEQ's row's target → BTB trains `beq→0x2160`. The promote
mechanism's single new line — `entry["pc"]=req.bpu_squash_pc` in the type-1 body, with
`bpu_squash_pc` threaded on BOTH the decode-origin (bac_cl.py:615-627, for the jal) and the
commit-origin (bac_cl.py:505, for the taken cond) squash paths — makes each promoter overwrite
the shared row with its OWN pc, so the poison is impossible.
**Minimal changes:** (a) remove the cond's Case-3 placeholder alloc (cond keeps bb=0);
(b) uncond Case-2 resteer promotes bb=0 (thread `bpu_squash_pc` + the `entry["pc"]` write);
(c) cond resolve-time re-promote (commit-origin type-1 carries cond pc, same write). The `_lvb`
widening to Case-2 is NOT needed (no fresh row). Affected: decode_cl.py:1580-1615 (Case-3),
decode_cl.py:1690-97 (removal of the placeholder anchor), bac_cl.py:615-627 + :505 (pc
threading), bpred_unit_cl.py:1311-17 (the one `entry["pc"]` write).
**Flags:** (1) bb=0 can be INVALID at the cond's resolve-squash (empty hist / head=-1) — the
type-1 returns silently, so a taken cond gets no promotion and no GHR restore; the "allocate the
shared row on demand or skip" is the one remaining decision. (2) The `0xffffffffffe0xxxx`
PC-sign-extension defect is PRE-EXISTING and SEPARATE — the promote fixes the beq/jal aliasing
but fadd may still fail on it. (3) bb=0-as-shared-anchor is a deliberate CL-only deviation from
gem5's per-branch PredictorHistory (record, do not "fix back").

**Q4 RESOLUTION (2026-08-19, user design) — RELEASE AT BLOCK-END, not first-instruction.**
The invalid-bb=0 race root cause: the commit-walk `_do_update_step` releases an entry when
`curr == target_bb_idx` (`bc_commit_bb_idx` = the committing head's `robhi_bb_idx`), and since
every instruction in a no-branch FT carries the same bb=0, the walk releases bb=0 as soon as the
block's FIRST instruction commits — BEFORE the cond's (younger, wrong-path) resolve-squash tries
to re-promote it → `hist_get_by_index(0)` valid=False → type-1 no-ops. **Fix: hold bb=0's entry
until the block's TERMINAL instruction commits** (the FTQ's `end_pc`/`is_branch` boundary —
ftq_cl.py:65-78), so bb=0 stays valid through the cond's resolve-squash (which fires within the
block), then is released at block-end commit. This makes the shared bb valid through resolve BY
CONSTRUCTION — eliminating the "allocate-on-resolve or skip" fork. It changes the commit-walk's
release condition from per-`bb_idx` to per-block-end; the data exists (FTQ `end_pc`, `is_branch`),
but it touches the release timing the commit-walk, `_bulk_squash_to`, and placeholder REUSE all
depend on → needs the standard validation set.

**PLAN-GAP 3 (2026-08-19, implementer ad9c8619 — parts a-c WORK, part d leaks).** The full
mechanism was implemented: (a) cond Case-3 placeholder `_lvb` re-point removed (cond keeps bb=0);
(b) decode-origin type-1 threads `bpu_squash_pc`; (c) commit-origin type-1 threads the cond's pc;
(b/c core) `entry["pc"] = req.bpu_squash_pc` in the type-1 body (bpred_unit_cl.py:1353); (d)
`ft_end_pc` plumbed Fetch→...→Commit, `bc_commit_bb_idx=-1` on non-terminal commits, `block_end`
threaded to the walk hold. **Results: the 0x2138→0x2160 POISON IS CONFIRMED GONE** (0 writes of
0x2160 in trace). beq/jal/si-p-dirty PASS, block tests ~baseline. **But fadd/rvc now
`ERROR StorageManager: no free entries`, and rv64ui-v-add regressed PASS→ERROR(leak).** Root
cause (mechanism-level, not translation): the Q4 block-end gating (`bc_commit_bb_idx=-1` on
non-terminal commits) suppresses the INCREMENTAL every-commit walks this codebase RELIES ON to
drain predict-allocated rows — loop branches (0x8000294c) allocate a fresh row per iteration via
`_lvb`, and only the every-commit walk drains them; block-end-only gating leaks them. Matches
ADR-0015 Q3 guardrail 2. **The release-at-block-end cannot be expressed in this commit-walk FSM
without a hist leak** — the walk's drain role conflicts with the hold. Also flagged: the
**CORRECTED DIAGNOSIS (2026-08-19, user): the leak is the FREE CONDITION, not the FSM.**
`release_head` is a plain head-pop (StorageManager:84) — a hist row is freed when the ROB
commits the block's TERMINAL (branch) instruction, marching in program order. The implementer's
flaw was the `bc_commit_bb_idx=-1` GLOBAL gate on non-terminal commits (commit_cl.py:1498-1501):
it suppressed the ENTIRE per-step drain for most commits, so rows unrelated to the shared bb=0
(loop branches allocate a fresh `_lvb` row per iteration) were never stepped/freed → hist fills.
**Correct free condition (user's model): free THIS block's row when the ROB commits that block's
last instruction (`robhi_pc == robhi_ft_end_pc`), and otherwise let the walk's normal per-step
drain continue for non-held rows.** The failure was "suppress all non-terminal drains" instead of
"hold the shared row, keep draining the rest" — a wrong free condition, not structural. Also
flagged: the
pre-existing `0xffffffffffe0xxxx` PC-sign-extension defect is ACTIVE on this master and dominates
fadd/rvc (baseline itself is TIMEOUT/livelock, not the ADR's 0x41@35757 which was on the
pre-5-round-fix commit).

**Q3 — residual safety-rules (the analyzer's flags, to confirm):**
1. No non-conditional / NoBranch squash path may write the FT `bb=0` target — the cond owns it
   exclusively (re-opens aliasing otherwise).
2. A no-branch FT with N uncond branches needs N fresh rows — "one row per uncond resteer,"
   never a shared live `bb=0` retained for a second uncond.
3. The uncond's `_lvb` allocator must return a fresh index, never the cond's inherited `bb=0`.

## Open questions to resolve at the grill

1. **Anchor-validity at resolve-time.** (Resolved by Q1: the taken cond inherits the valid FT-bb
   row; the resolve-squash re-trains it in place — no new primitive.)
2. **Case-2 row-alloc scope.** (Resolved by Q2: BTB-miss-only, by construction — a predicted-taken
   uncond found by the BTB redirects at predict and never reaches Case-2. Widening `_lvb` to
   Case-2 targets exactly the BTB-missed uncond, no over-alloc.)
3. **Interaction with the ADR-0013/0014 spec-gap** — the ADR-0014 note that "neither ADR
   specifies what bb_idx a decode-time corrective squash targets in a no-branch FT": this ADR
   now supplies that rule (uncond resteer owns its own row; conditional deferred/inherited).

**RESOLUTION — free-condition fix WORKS (2026-08-19, implementer a3d7179, user diagnosis).**
Replaced the global `bc_commit_bb_idx=-1` gate on non-terminal commits with: ALWAYS emit the
committed head's `bb_idx`, set `block_end` only when this head IS the FT terminal
(`robhi_ft_end_pc==0 or robhi_pc==robhi_ft_end_pc`). BAC fires `BPUUpdateReq` on EVERY commit;
`_do_update_step`'s hold releases only when `reached_target AND block_end` — deferring ONLY the
shared bb=0 row to its terminal commit while every other row's per-step drain continues
("hold-the-shared-row-only, drain-everything-else"). **`rv64uf-v-fadd`: status=PASS @59134**
(was baseline 0x41@35757); block tests 366 passed/0 failed; leak eliminated; 0x2138→0x2160
poison confirmed gone. **`rv64uc-v-rvc` still FAIL exit=0x41 @16461** — attributed to the
SEPARATE pre-existing `0xffffffffffe0xxxx` PC-sign-extension defect (out of scope; fails at
16461, far short of a hist leak). Unverified before handoff: beq/jal/v-add/si-p-dirty
regression + full sweep; validated on the working copy, not yet merged to canonical.
**si-p-dirty LEAK root-caused (2026-08-19, analyzer ab9fd18): BLANKET hold, not per-row.**
The failing condition (`bpred_unit_cl.py:1176-1181`): `release_head` happens only when BOTH
`curr==target` AND `block_end`. `block_end` is set only when the committing head IS the FT
terminal (`robhi_pc==robhi_ft_end_pc`, commit_cl ~1505-07). In si-p-dirty's store-forward loop,
EVERY per-iteration commit is a NON-terminal head → `block_end=False` each iteration → every
loop row that becomes the walk target is HELD, never freed → 64 hist rows exhaust. **The hold
must engage ONLY for the single shared bb=0 held row (a per-row "held-shared-cond" flag), not
blanket on every `reached_target && !block_end`.** Non-held rows must drain on their own commit
(the normal per-step `release_head`), so loop rows free immediately. Affected: the hold predicate
in bpred_unit `_do_update_step` + the block_end/held-row identity emit in commit_cl/BAC.
**PER-ROW HOLD IMPLEMENTED (2026-08-19, implementer a63622d) — LEAK FIXED but OVER-HOLDS beq.**
The hold is now gated per-row: only hold when
`reached_target && !block_end && entry.get("condBbIdx",-1) < 0` (the shared/no-checkpoint row
Q4 protects); a row with `condBbIdx >= 0` releases normally and drains. **Result: `rv64uf-v-fadd`
PASS @59689 (hold goal holds), `rv64ui-v-jal` PASS @34080, `rv64ui-v-add` PASS @35457;
`rv64si-p-dirty` no longer `no free entries` (the ERROR is gone; now fails a different way,
exit=1339@1323). BUT `rv64ui-v-beq` REGRESSED to TIMEOUT @60000 (was PASS@34835).** Root: the
`condBbIdx<0` gate holds the BEQ's shared row too (a conditional with a shared/no-checkpoint row
is also `condBbIdx<0`), so beq stalls — over-hold. **The held-shared-row test must be sharper
than `condBbIdx<0`.**
**MERGED (2026-08-19, user decision): the POISON FIX (parts a-c) merged to canonical
`/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/`; the HOLD (part d) DEFERRED.** The promote-in-place
mechanism is the accepted fix for the `0x2138→0x2160` poison: the type-1 `entry["pc"]` write +
`bpu_squash_pc` threading (both Corrective paths) + the Case-3 `_lvb` re-point removal (cond
keeps bb=0). Merged (addb71bug): bpred_unit, bac, commit, decode — 4 files, +39/-10, no
hold/block_end/ft_end_pc lines. **Deferred (part d): the release-at-block-end hold — blanket
hold leaks si-p-dirty; `condBbIdx<0` gate stabilizes fadd (PASS@59689) but beq flips
TIMEOUT/`no-free`; the ROB-order theoretical fix did not hold empirically.** Also deferred: the
separate `0xffffffffffe0xxxx` PC-sign-extension defect. Keep the promote PRE-ASSUMPTION satisfied:
the two branches in a no-branch FT get distinct squashing (own pc), poison impossible.
**RESOLVED (2026-08-19, analyzer a0529c2 + user insight): DROP the `condBbIdx<0` gate; the ROB
program-order ordering makes the hold UNNECESSARY, and the discriminator is block-end identity.**
CONFIRMED: the ROB retires in program order (commit_cl.py:634), a branch RESOLVES at IEW before
it retires, and the block's terminal instruction retires only after every earlier block
instruction (incl. the cond) — so `cond.resolve < cond.commit < block-end.commit` ALWAYS. Therefore
releasing the shared bb=0 row at the block's TERMINAL commit (block_end, commit_cl.py:1505-07) is
self-escorting: bb=0 stays valid through the cond's resolve by construction, then frees at
block-end. **The a3d7179 form (`release only when reached_target AND block_end`) is correct and
beq PASSED@34835 under it.** The `condBbIdx<0` predicate is a WRONG surrogate for
terminal-commit ordering and is what regressed beq (it matches any condBbIdx<0 row, incl. beq's
shared row, parking the walk head on bb=0 forever). **Fix: reduce the hold predicate back to the
release-at-blockend form (`reached_target && block_end`) with the block_end identity emitted on
every commit (commit_cl.py:1502), NO per-row condBbIdx test.** This drains loop rows (they are
never the walk target with a held block_end) AND keeps bb=0 valid through the cond's resolve.
**Regression VERIFIED (2026-08-19, verifier aad61d): 3/4 PASS but `rv64si-p-dirty` LEAKS.**
beq PASS@34835, jal PASS@35522, v-add PASS@35381, **rv64si-p-dirty `status=ERROR`
`StorageManager: no free entries depth=64`** — the corrected free condition fixes fadd + the
non-loop tests but si-p-dirty still leaks under the hold (deferred shared-row/loop-drain still
not right for the dirty test's store-forwarding loop). NOT ready to merge; a further round is
needed on the si-p-dirty leak.

## Related

ADR 0013 (taken-only FDP GHR), ADR 0014 (BTB-miss no-hist; definitive root-cause; guardrail —
only conditional branches carry a cpred `condBbIdx`), `bac_cl.py:817` (no-branch FT bb=0
default), `decode_cl.py:1559` (Case 2 uncond resteer), `decode_cl.py:1658`/`:1690` (`is_btb_miss`
gate for the `_lvb` patch), `bpred_unit_cl.py:1339-70` (type-0/1 squash reads `entry["valid"]`
+ `entry["condBbIdx"]`).

---

## Addendum 2026-08-26: cold-start boot hist entry + uncond promote — the full fix

### Trigger
After the promote-in-place `entry["pc"]` fix (parts a–c, merged 2026-08-19) fixed the
`pc`/`target` aliasing, the `-v-` re-sweep on the cpred-fixed model showed add/addw TIMEOUT@80K
under det=0 (livelock: the uncond `j` at 0x80002078, memset byte-fill loop terminator, was
permanently mispredicted as not-taken). The test PASSes under det=1 at ~35K — the model's
schedule-dependent bpred livelock, not a functional failure.

After three implementer rounds and iterative analysis, the full root cause and fix are now
understood. The problem has THREE layers:

**Layer 1 — no hist entry on cold start.** Before any predict has run, the hist StorageManager is
empty. The first no-branch FT defaults to `bb_idx=0` (BAC line 826), and since there is no prior
branch FT, `_next_last_anchor_bb_idx` is -1 — the FTQ does not override. `hist_get_by_index(0)`
returns `valid=False`. The decode-origin type-1 corrective that fires on the uncond `j`'s Case-2
resteer reaches `_do_squash` line 1396 (`entry is None or not entry["valid"]`) and **returns
silently**. No promote, no BTB update, no training. The j stays mispredicted forever.

**Layer 2 — missing `or is_uncond` on Case-2.** Even if a valid entry existed, the decode-origin
Corrective `BPUSquashReq` carries `bpu_squash_taken = dec_bpu_branch_taken = fd_inst_pred_taken`
(False for the uncond j, which was not predicted). The `or is_uncond` exists only inside the
`if is_btb_miss:` block (Case-3), not on the Case-2 uncond resteer path. So `bpu_squash_taken=False`
→ the BTB update at `_do_squash` line 1468 (`if req.bpu_squash_taken`) never fires.

**Layer 3 — type/uncond not written in promote.** The type-1 corrective promotes `pc`/`target`/
`actuallyTaken` but not `type`/`uncond`. Even if the BTB update fired, it would read the stale
`type=4(DirectCond)/uncond=0` from the row (inherited from the preceding `beqz` in the same
no-branch FT's shared row), so the BTB entry would never carry `type=5(DirectUncond)/uncond=1`.

### The cold-start problem

On cold reset:
- The first fetch target (0x80000000, `j handle_reset`) creates a no-branch FT — no BTB hit on
  the cold BTB, so `branch_found=False`, `bpu_hist_valid=False`.
- BAC sets `bb_idx=0`. FTQ `_next_last_anchor_bb_idx[tid] = -1` (no prior branch) → FTQ does NOT
  override. The FTQ entry carries `ft_bb_idx=0`.
- `hist_get_by_index(0)` → **INVALID** (no entry ever allocated here).

When the Case-2 uncond resteer fires:
1. BAC calls `_squash_bpu_histories(tid)` → `get_oldest_bpu_anchor()` finds the head FTQ entry
   with `ft_bb_idx=0` → `bpu_squash_to(anchor=0)` → `_do_squash` type=0 with `bb_idx=0` →
   `hist_get_by_index(0)` → invalid → **returns silently**. The hist/bpu state is untouched.
2. BAC sends the type-1 Corrective with `bb_idx=0` → `_do_squash` type=1 → `hist_get_by_index(0)`
   → invalid → **returns silently**. No promote, no BTB update, no training.
3. BAC redirects fetch via `_squash(corrected_pc, tid)`. Fetch re-issues from the loop top.
4. The j is re-decoded. No BTB entry, no hist state → same sequence repeats → **livelock**.

### Fix

**Part 0 — allocate a boot hist entry at first fetch (new).**
BAC allocates ONE hist entry at the first fetch cycle (before any FT is created), seeded with
`valid=True` and all predictor checkpoint indices set to -1:
```python
# bpred_unit_cl.py or bac_cl.py — at model reset / first fetch entry:
boot_entry = {
    "valid": True,
    "condBbIdx": -1,     # no cpred checkpoint → squash_to clears the entire SM
    "rasBbIdx": -1,      # no RAS checkpoint → squash_to clears the entire SM
    "indBbIdx": -1,      # no iPred checkpoint → squash_to clears the entire SM
    "type": 0,           # populates at first promote
    "uncond": 0,
    "pc": 0,
    "target": 0,
    "actuallyTaken": False,
}
bb_idx = s.hist_alloc(tid, data=boot_entry)
```
This entry is never explicitly freed; it is the implicit boot anchor. When the first uncond
resteer fires, `_bulk_squash_to` reads `condBbIdx=-1` → clears cpred (gshare resets to initial
state), `rasBbIdx=-1` → clears RAS, `indBbIdx=-1` → clears iPred. The entry stays valid for
the promote to write into.

The first no-branch FT now inherits a VALID `bb_idx` (the boot entry's index). The decode-origin
type-1 corrective finds a valid entry and proceeds past line 1396.

**Part 1 — decode-squash taken-flag (decode_cl.py).**
`bpu_req.dec_bpu_branch_taken = inst.fd_inst_pred_taken or bool(getattr(inst, "fd_inst_is_uncond", False))`
for ALL decode-origin squashes (both Case-2 uncond resteer and Case-3 btb-miss placeholder).
Unified assignment, no `if is_btb_miss:` separation.

**Part 2 — type/uncond promote (bpred_unit_cl.py + bac_cl.py).**
(a) In `_do_squash` type-1 corrective, ALSO write:
```python
entry["type"] = req.bpu_squash_branch_type   # DirectUncond (5) for the j
entry["uncond"] = req.bpu_squash_is_uncond    # True for the j
```
(b) Thread `bpu_squash_branch_type` and `bpu_squash_is_uncond` on the decode-origin Corrective
`BPUSquashReq` in `bac_cl.py` (line ~646-652), reading from `tick_req.dec_bpu_branch_type` and
`tick_req.dec_bpu_is_uncond`.
(c) ALSO thread these fields on the **commit-origin** Corrective path (`bac_cl.py` line ~514-524).
The commit path goes through the same `_do_squash` type-1 code and will write default values
(`type=0/NoBranch`, `uncond=False`) if not threaded, corrupting the shared row. Add
`bc_misp_inst_branch_type` and `bc_misp_inst_is_uncond` to `BcMispredictInst`
(`backward_ctrl_ifc.py`), populate from the ROB head entry in `commit_cl.py`, and thread on the
commit-origin Corrective `BPUSquashReq`.

### Why this works

After Parts 0+1+2:

1. **Cold start**: `hist_alloc` returns the boot entry's `bb_idx=B`. The FTQ stores `ft_bb_idx=B`
   for the first no-branch FT. `_next_last_anchor_bb_idx = B`, subsequent no-branch FTs in the
   first cluster inherit B.

2. **First uncond j resteer**: Case-2 sends a type-1 Corrective targeting `bb_idx=B`.
   - `_squash_bpu_histories`: `get_oldest_bpu_anchor()` returns B → `bpu_squash_to(B)` → `_do_squash`
     type=0 → `hist_get_by_index(B)` = valid → `_bulk_squash_to(B)`: reads `condBbIdx=-1` → clears
     cpred. RAS/ind similarly. Resets all predictor speculative state to initial.
   - Type-1 Corrective: `hist_get_by_index(B)` = valid → `_bulk_squash_to(B)` again (idempotent:
     already truncated to anchor) → promotes `pc`/`target`/`actuallyTaken=True`/`type=DirectUncond`/
     `uncond=True` into hist[B].
   - BTB update at line 1468: `req.bpu_squash_taken=True` (Part 1) → `btb_update_type=entry["type"]`
     = DirectUncond → BTB learns `{pc=j, type=DirectUncond, uncond=1, target=j_target}`.

3. **Next prediction of the j**: BTB hit + `type=DirectUncond` → `_complete_prediction` forces
   `pred_taken=True` → fetch redirects to j_target. **One mispredict, done.** No gshare training
   for the uncond (correct — `condBbIdx=-1` gate at line 1431 skips it).

4. **Commit-origin correctives**: When a conditional branch (e.g. `bnez` in `vm_boot`) resolves as
   mispredicted, its commit-origin Corrective fires with the branch's own `type=DirectCond=4`,
   `uncond=False` → `_do_squash` writes those into the row. A shared row is promoted correctly by
   each branch type → no aliasing.

5. **No cross-FT aliasing**: The boot entry gives bb_idx=B to the first cluster. When the j
   terminates its FT, `predict()` allocates fresh entries for subsequent branch FTs. Those branch
   FTs' `_next_last_anchor_bb_idx` points to the fresh bb_idx. Later no-branch FTs inherit that
   fresh index. The boot entry B is never shared with clusters after the first branch FT.

### Key design invariants
- The boot entry's `condBbIdx/rasBbIdx/indBbIdx = -1` makes `_bulk_squash_to` clear each
  predictor's checkpoint SRAM to initial state — exactly correct for a cold-start squash.
- `condBbIdx >= 0` gates gshare train/commit operations. This is a **checkpoint-index** test, not
  a branch-type test. It correctly identifies only entries that own a cpred checkpoint (conditional
  branches). An uncond branch gets `condBbIdx=-1`, so gshare is never trained for unconds — correct
  per hardware semantics. The ADR-0014 guardrail (only conditional branches allocate cpred
  checkpoints) upholds this invariant.
- The unconditional j does NOT train gshare (no `cpred_train_req`). It trains only the BTB
  (target + type = DirectUncond). This matches hardware: an unconditional branch is always taken,
  no predictor state needed.

### Training and BTB update conditions for the uncond resteer

**At resteer time (decode-origin type-1 corrective, `_do_squash` line 1467-1489):**
```
cPред train:  SKIP  — gated on entry["condBbIdx"] >= 0, which is -1
BTB update:   FIRE  — gated on bpu_squash_taken AND cfg_update_btb_at_squash.
                        bpu_squash_taken=True (Part 1, pred_taken OR is_uncond).
                        cfg_update_btb_at_squash=True (default config).
                        Reads entry["type"]=DirectUncond(5) and entry["uncond"]=True (Part 2).
```
The BTB learns `{pc=j, target=j_target, type=DirectUncond, uncond=1}`. The hardware semantics
are correct: an unconditional branch trains only the BTB at decode/resteer, never gshare.

**At commit time (commit-walk `_do_update_step`, lines 1177-1189):**
```
cPред train:  SKIP  — gated on entry["condBbIdx"] >= 0 AND condOwnAlloc. condBbIdx=-1 → skip.
BTB update:   SKIP  — gated on actuallyTaken AND NOT cfg_update_btb_at_squash.
                        cfg_update_btb_at_squash=True → NOT True = False → skip.
```
No commit-time work needed for the uncond. The direction is known from the instruction encoding;
no predictor state is consumed or generated at commit.

**For conditional branches promoted into the same shared row (e.g. `bnez` in `vm_boot`):**
```
Resteer BTB:  skipped (not an uncond, no decode-origin type-1 for a correctly-predicted cond).
Commit-time:  cPред train fires (condBbIdx >= 0, condOwnAlloc); BTB update fires when
              cfg_update_btb_at_squash=False (not the case) OR the commit-time path.
              BUT: condBbIdx >= 0 is a checkpoint-index test — it works only because
              ADR-0014's guardrail guarantees that only conditional branches allocate
              a cpred checkpoint. This is an implicit invariant, not an explicit
              branch-type guard.
```
The commit-origin Corrective (Part 2c) carries the conditional's true type=DirectCond(4) and
uncond=False, so the shared row is re-promoted with the correct conditional attributes. No aliasing.

### Training condition audit (all sites using condBbIdx as a branch-type proxy)

| Site | Gate | What it gates | Proxy validity |
|------|------|---------------|----------------|
| `_do_squash` line 1320 | `entry["condBbIdx"] >= 0` | cpred squash_to — truncates checkpoints | Valid only because ADR-0014: only cond branches allocate cpred checkpoints |
| `_do_squash` line 1431 | `entry["condBbIdx"] >= 0` | cpred corrective train | Same — works for cond; uncond has -1 and skips correctly |
| `_do_update_step` line 1177 | `entry["condBbIdx"] >= 0 AND condOwnAlloc` | cpred commit train | Same — the boot entry has condBbIdx=-1, so uncond never trains through this path |

**Open:** these `condBbIdx >= 0` gates should be hardened to explicit `entry["type"] == DirectCond`
(or a `is_conditional` flag) to decouple from the ADR-0014 invariant. Not a correctness issue for
current use because no uncond branch can receive `condBbIdx >= 0` under the current allocation
rules, but a latent trap for future design changes. Recommend a separate cleanup pass.

### Supersedes
- ADR-0015 Decision 2 (fresh-row alloc per branch): abandoned.
- ADR-0015 Q4 release-at-block-end hold: not needed.
- The previous "FTQ already inherits" analysis (addendum initial draft): superseded by the
  cold-start analysis. The FTQ inheritance is correct for post-branch clusters, but the FIRST
  cluster (before any branch has predicted) still got bb_idx=0 with no valid hist entry.
- The implementer's "decode-only" fix (Part 1 alone): superseded — Part 0 (boot entry) enables
  Parts 1+2 to work correctly rather than silently no-oping.

### Validation
- Target: rv64ui-v-add / rv64ui-v-addw PASS at ~35K under det=0, det=1, perm=1 — no livelock.
- No boot regression: no `exit=841` at cycle ~400 (commit-origin threading prevents row corruption).
- Guard set: rv64si-p-dirty PASS, rv64uf-v-fadd PASS, rv64ua-v-amoxor_d PASS, rv64uc-v-rvc PASS.
- Block tests: baseline.

### Open / deferred
- The mid-block-branch bpred gap (perf TODO) remains — the -v- suite's ~35-40K cycle count is
  still gated by the deferred ADR-0015 placeholder, not by any correctness issue.
- The `0xffffffffffe0xxxx` PC-sign-extension defect (pre-existing, separate).
- The `condBbIdx >= 0` gate across commit-walk train/correct/commit is a checkpoint-index proxy
  for branch type. Replace with an explicit `entry["type"] == BranchType.DirectCond` guard when
  bpred training is revisited (separate clean-up, not a correctness issue for uncond promotes).
