# Review: ADR-0047 v2 BAC / BPredUnit block specs

**Status:** 2026-09-19 (round 1 findings) · **2026-09-20 (round 2: all findings
resolved or retired; see §4/§5)**. This document is the single record — later
rulings are applied in place and each finding carries its outcome.

**Artifacts reviewed**

- `docs/block_spec_cl/BAC_CL_v2_Block_Spec.md`
- `docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md`
- `docs/superpowers/o3_core/adr/0047-ft-window-btb-combined-ft-prediction.md`
  (§4/§5 payload / ANB / row model as amended)

**Method.** Line-by-line read of both specs against the landed v1 code
(`bac_cl.py`, `bpred_unit_cl.py`, `gshare_cl.py`, `btb_cl.py`, `ftq_cl.py`,
`storage_manager_cl.py`, `per_thread_fetch_cl.py`, `decode_cl.py`, `commit_cl.py`)
and against ADR-0047 + the 2026-09-19 plan-set. Every claim carries a file:line
anchor or a quoted spec line.

---

## 1. Verdict

**Implementable.** The BAC ⇄ BPredUnit contract (BPU §1.1–§1.6, BAC §1.6) is
genuinely self-contained: the allocation policy (ANB), the I1/I2/I3/I4 invariant
set, and the corrective advance are stated tightly enough to write code and
tests against. The three-centre mechanism — one row per BB, checkpoint = the
BB's read GHR, corrective advance reconstructed from the row — is *better*
specified than what it replaces, and it makes the `v-and` defect class
structurally impossible, as BPU §5.4 claims.

Round 1 raised 13 items (6 blocking rules + 1 contradiction + 6 cross-block/doc).
Round 2 settled every mechanism, retired 4 findings outright and narrowed 3.
**No design question remains open.** What is left is spec text: four rule edits,
three doc/interface edits, and two owed restatements (§6).

### 1.1 Blocking set (as of round 3, 2026-09-20)

| Finding | Item | Outcome |
|---|---|---|
| F-1 | row-release predicate vs `ftq_is_branch` | **RETIRED** (R1/R6) — one restatement owed |
| F-2 | corrective row can never be released | **RETIRED** (R2) — mark-② text owed |
| F-3 | per-member training event | **NARROWED** (R5 + §5) — per-retiring-member event + guard |
| F-4 | RAS/iPred checkpoint contract | **OPEN** — narrowed by R4 + R12; restatement owed |
| F-5 | FTQ insert rule/order | **OPEN** — restated by R5 |
| F-6 | `up_process` intra-pass ordering | **HALF RETIRED** — intra-pass order OPEN |
| F-7 | reset does not seed `_next_ghr` | OPEN (advisory) |
| F-8 | ADR-0047 §5 payload superseded | OPEN (doc) — **residue paragraph corrected in round 3** |
| F-9 | `slots[]` absolute vs FT-relative index | OPEN (doc) — **now required** by §5 |
| F-10 | `k_cnt` producer / decode NT-member rules | **RETIRED** (§5) / decode half OPEN |
| F-11 | Commit mark ② + per-member emit | **REPLACED** (R2 + §5) |
| F-12 | type-0 anchor fields missing | **RESOLVED** (R14) — anchor = `BPU.cur_bb_idx` |
| F-13 | `update_predecode` deletion rationale | OPEN (advisory) |

**Round 3 additions** (grill 2026-09-20, rulings R8–R15; see §4):

| Finding | Item | Outcome |
|---|---|---|
| F-14 | multi-member FTs untested (folding reach) | **RESOLVED** (R8) — cap → 16 + microbench anchor |
| F-15 | dropped corrective is unreconstructable | **RESOLVED** (R9) — `rdy=False` ⇒ retry, never drop |
| F-16 | bitmap home / snapshot lifetime | **RESOLVED** (R11) — row-resident, ending-FT write |
| F-17 | corrective RAS/iPred re-alloc rule | **RESOLVED** (R12) — rule stated, ordering noted |
| F-18 | per-BB member-bearing FT count (I-A) | **CONFIRMED** (R13) — I-A holds |
| F-19 | Tolerant no-op vs "assert, no fallback" | **RESOLVED** (R15) — BPU-side assert; **reverses the round-2 `is_reachable` ruling** |
| — | I1 on the corrective path | **ERRATUM** (§3, F-8) — round-2 "residue" claim was wrong; I1 holds |

---

## 2. Self-containedness

| Axis | Assessment |
|---|---|
| BAC ⇄ BPU contract | **Self-contained.** Request/response field lists, timing (one callee-comb chain per FT), backpressure protocol (`hist_full` = side-effect-free reject + retry, BAC §3.3/§4.5), and the invariant set are complete and non-circular. |
| Intra-block rules | **Self-contained for the common path.** Gaps at the row-release predicate (F-1), the corrective row's release (F-2), the per-member training event (F-3), iPred slot reuse (F-4), FTQ insert gating (F-5), the intra-pass ordering (F-6), `_next_ghr` at reset (F-7). |
| Cross-block plumbing (FTQ / Fetch / Decode / Commit) | **Not self-contained by intent.** BAC §"Model files" says `ftq_ctrl_ifc.py` is "extended", but there is no FTQ/Fetch/Decode v2 spec. Per the grill these are in scope: F-9, F-10 (decode half), F-11, F-12. |
| "v1 §x" provenance cites | Correct and harmless — the preamble declares them provenance-only, and spot-checks (`bac_cl.py:332/1202`, `ftq_cl.py:524`, `decode_cl.py:1610`, `gshare_cl.py:508`) all resolve to what the specs claim. |

Structural observation: the specs are **two documents plus a third that still
disagrees** — ADR-0047 §5's payload sentence. Until F-8 is applied, an
implementer reading the ADR first (as both preambles instruct, "**Implements:**
ADR-0047") gets the wrong payload rule. That alone justifies a spec-text edit,
not just a review note.

---

## 3. Findings

Severity is the round-1 assessment; **Status** is the round-2 outcome.

### F-1 [was BLOCKING] Row-release predicate vs `ftq_is_branch` — RETIRED

**As written** BAC §0/§1.1 read: "① fetch attach `end_of_bb = is_exit ∧
ftq_is_branch`", with `ftq_is_branch` = "FT has ≥1 member". Under an all-NT FT
(`is_branch=1, terminal_idx=-1`) that marks the FT's last instruction
`end_of_bb`, and BPU §3.3's "if `ev.end_of_bb`: release row" would free the BB
row while the BB is still in flight.

**Ruling R1 retires it.** An all-NT ending FT *does* end the BB, at the aligned
window edge — "it may not be a branch at all" — so `ftq_is_branch` meaning "this
FT ends the BB" is correct and attach's mark ① is right as written. Landed
evidence that this is the intent and not merely a choice:
`per_thread_fetch_cl.py:1398-1405` treats "not `fd_inst_is_branch` ∧
`fd_inst_end_of_bb` ∧ `ftq_predicted_taken`" as a control miss, which is only
reachable if a **non-branch** instruction can carry `end_of_bb`. ADR-0047 §4's
"a BB ends at a predicted-taken branch" is the stale text.

**Owed (restatement, not a rule change):** BAC §1.1 must say `ftq_is_branch` =
"this FT ends the BB", not "this FT contains a branch". One sentence.

### F-2 [was BLOCKING] Corrective row can never be released — RETIRED

**As written**, with the round-1 reading (Z stays in the *next* BB):

1. Z (BTB-miss, predicted NT) inherits `bb_idx = R` (the previous BB's row).
2. Z resolves taken → commit-origin corrective → BAC §3.2 P1 → BPU §3.4:
   `squash_to(R)`, `ANB←1`. R is "NOT released here" (§3.4-5/R).
3. Z retires marked ② → BPU §3.3: `hist.release_head(tid)`.

The release is unconditional in the model — `release_head` frees the SM's
(tid,0) slot whatever idx was passed — but only correct if the head is R. With
`ANB←1` still outstanding at step 3 (`release_head` frees immediately, BPU
§4.3, while the redirected BB's first `predict_ft` allocates a cycle later), the
head is the *successor* row, so R would leak: I4 violated, `drain_complete`
never asserts, one hist row lost per BTB-miss-taken branch. The ADR-0016
release-starve in a new shape.

**Ruling R2 retires it.** A corrective BTB-miss branch is **promoted to inherit
its BB and become its BB end**; `ANB←1` is for the *new* BB starting at the
redirect target. So R belongs to the BB that Z ends, Z's own commit releases R,
and no successor can be confused with it. The head-gate fix proposed in round 1
(`ev.bb_idx == hist.head(tid)`) is **not needed** and should not be added.

**Owed (spec text):** mark ② is set at Z's commit *even though attach marked
nothing for it*; and `release_head` on a head that is not `ev.bb_idx` should be
stated as unreachable-but-not-a-leak. BPU §3.3's release rule should also say
"release at mark ②", not "release when `ev.bb_idx` names the head".

### F-3 [was BLOCKING] Per-member training event — NARROWED

BPU §3.3 (squash mode, the default) trains **only** at `update_req` events, and
§1.3's request carries `train_branch, train_pc, train_size, train_pred` — "this
retiring inst is a cond branch to train at `row.ckpt` image". Nothing in either
spec, or in the landed `bac_ctrl_ifc.py`, produces `train_branch`. And in v1 the
commit-arm train fires **once per walked BB row** using the row terminal's
`_train_pc` (`bpred_unit_cl.py:1866`, the only `cPred_train_squashed=False`
site), so v1 trains **no leading member at all** — a leading member is never the
terminal.

**Ruling R5 + §5 narrow it.** The event carries the **FT offset of the branch**
(not a PC), and the row's bitmap supplies the image and the offset. Member
*identification* is then free: a retiring instruction is a cpred member iff
`row.ft_bitmap[(pc − row.ft_wbase) >> 1]` is set. What remains open is the
**event source and the double-train guard**:

- a Commit-side emit for each retiring instruction the row marks as a member,
  carrying only `{bb_idx, pc}` — replacing the current one-event-per-commit gate
  (`bc_commit_bb_idx is not None` fires on every commit, `commit_cl.py:2015`);
- a **trained-at-resolve guard** for members that mispredicted — v1's
  `cpredSquashTrained` bookkeeping role (`bpred_unit_cl.py:1856`).

**Why it mattered:** only leading members are affected, and they are exactly the
population the combined-FT design exists to exploit. Untrained, the ADR-0042
"read index ≠ train index" defect is re-created for every not-taken branch of
every multi-member FT.

### F-4 [BLOCKING] RAS/iPred checkpoint contract — OPEN

§1.6.4 keeps iPred "unchanged from v1", but v1's `indirect_pred_cl` returns
`bb_idx` from `lookup`; the v2 row has one `indCkIdx` slot and §3.4-5 truncates
at the **raw** `R.indCkIdx`. Unspecified: (a) two indirects in one FT — the
second lookup overwrites `indCkIdx` and orphans the first's ckpt; (b) a lookup
miss returning `bb_idx=0` (a placeholder value, not an allocation — v1 guards
this explicitly, `bpred_unit_cl.py:1522-1524`), which if stored makes truncation
free slot 0 unconditionally.

**Ruling R4 supplies the rule shape:** RAS/iPred checkpoints are allocated when
the **BB-end** instruction is a corresponding branch, trained at resolve or
commit, released at the BB-end commit — "similar to other cond branch". So:
≤1 slot per row, `−1` miss sentinel, truncate at the *stored* `idxCkIdx` only
when it is a real allocation.

**R12 supplies the missing allocation rule.** RAS/iPred checkpoints are
allocated **at the ending FT's cycle, for the BB-end branch**, when that branch
is a call/return/indirect; and **independently, a corrective that needs a
RAS/iPred state change also allocates** ("if a resteer needs RAS/ipred, also
need allocate"). The second half is landed v1 behaviour being carried forward:
`_ras_correct` Case 1 fires a *fresh* `ras_push_req`/`ras_pop_req`
(`bpred_unit_cl.py:2607-2645`), each of which allocates a checkpoint; a
BTB-miss `jalr` is exactly this case (measured `jalr=3`, plan-set OD-1).

**Ordering rule to state:** the corrective's fresh alloc happens **after**
§3.4-5's truncation, so the new checkpoint lands immediately after the anchor.
That is correct rather than a hazard — the correction re-applies the anchor's
own event, so the new checkpoint's position right after the anchor is its
proper list position. v2 §3.4 step 6 currently says "apply correct
push/pop" without saying it **allocates**; add that.

**Owed (restatement):** BPU §2.4's sub-predictor table is **terminal-only**,
which contradicts R4/R12 whenever the BB end is not the terminal — the all-NT
case (R1) makes a *leading member* the BB end, and that member is a cond, so
the practical rule is: allocation fires on the BB-end branch's class
(call/return/indirect) plus on any corrective that needs the state change.
Restate §2.4 accordingly, and restate §1.6.3/§1.6.4's child-returned `bb_idx`
meaning under the v2 row model (≤1 slot per row, −1 miss sentinel, truncate at
the *stored* `idxCkIdx`).

### F-5 [BLOCKING] Per-cycle FTQ insert rule and order — OPEN

BAC §1.1's preamble (copied from v1 §1.1) says "≤1 per cycle", but §3.3 says
`bacPC = next_pc` unconditionally and never states the insert is gated when
`ftq_full[tid]`. FTQ's landed `bac_to_ftq` is a single pending slot, and §3.3
*ends generation* after setting FTQFull, so the two are compatible **only** if
the insert precedes the fullness check. As written an implementer can read §3.3
as "emit, then notice full" and drop the FT — breaking the §4.5/§3.3 invariant
that a rejected predict must never be followed by a fall-through FT. §3.3 also
has no *entry* test for `ftq_full` (v1 §3.3 P9 has one).

**Ruling R5 restates it:** insert when prediction is not stalled **and** FTQ is
not full; insert order is predicted program order per thread.

**Owed:** write that order into §3.3 explicitly (evaluate → insert → advance
`bacPC` → FTQFull), and state the entry test.

### F-6 [was BLOCKING] `up_process` ordering — HALF RETIRED

v1's `up_process` is explicitly ordered `update_hist → squash_to → train`
(`gshare_cl.py:508-528`) and `_do_squash_to` sets `_next_ghr ← ckpt[anchor].ghr`
(`gshare_cl.py:741`). BPU v2 §3.4 computes `g'` at squash time and calls
`set_ghr_req(g')` (step 3) while the *same* corrective also issues `squash_to`
(step 5). With no intra-pass order stated, if step 5 runs after step 3, `g'` is
clobbered and I3 silently becomes the anchor row's stored H₀.

**R5 retires the cross-cycle half:** squash takes priority and cancels the
current cycle's prediction — already structural, since P1's `bc_commit_squash`
drives status to `Squashing`, so P2's `if bacStatus == Running` is false that
cycle. **The intra-pass half stands** and needs one of: (a) drop the GHR restore
from v2's `squash_to_req` (truncation-only; `set_ghr_req` is then the sole
register writer besides the `update_hist` drain — which is what §1.6.2's "single
writer" wording already implies), or (b) state the order explicitly.

### F-7 [ADVISORY] Reset does not seed `_next_ghr` — OPEN

§3.7 says `_ghr ← 0`; §1.6.2 lists `set_ghr_req` as the only register writer.
The `_state_ghr`/`_next_ghr` pairing that makes a reset stick is unstated
(v1 seeds both, `gshare_cl.py:548`). One sentence.

### F-8 [contradiction] ADR-0047 §5 payload — OPEN (doc)

**ADR-0047 §5:** `stored = (H₀ << k) | member-bits-in-program-order` = the next
FT's start GHR.
**BPU v2 §2.1 / §3.1 `entry` / §4.1 / §4.7:** `ckpt.ghr := live _ghr` = H₀, with
the advance computed as `g' = (H₀ << (k_cnt + 1)) | taken` (§3.4-2).

**Ruling: v2 wins; ADR-0047 §5's payload sentence is superseded.** Rationale,
verified:

- v1 already stores the pre-advance value: allocation and lookup are the same
  call, `_state_ghr` is still pre-shift, and the immediately-following
  `cpred_chkpt_write_entry(tid, cond_bb_idx, cpred_curr_ghr(tid))`
  (`bpred_unit_cl.py:1691`) overwrites the alloc's `(R<<1)|taken` provisional
  payload with the live read GHR. Net landed behaviour = store H₀.
- The v2 pivot (ANB entry-alloc) preserves that value and changes *who reads it*
  — all FTs of the BB, not just the predicting FT. That is the point of I1.
- `(H₀ << k) | bits` **is** `H₀(BB_{n+1})`, the *next* BB's H₀. Stored in row_n's
  single checkpoint it would violate row_n's own I1 for every member of BB_n
  (plan-set OD-2, option P-B).

**Recorded nuance (the user's timing rationale, corrected).** "The ckpt
allocation lands on the cycle after the BTB-hit branch, by which time the BHR
has shifted" is **correct as a timing statement** (BAC §4.3, BPU §4.2) but is
*not* the operative reason to store H₀: the operative reason is I1. The shift
argument alone would justify storing `(H₀<<k)|bits` — it is the per-BB image
invariant that selects H₀.

**ERRATUM (round 3) — the round-2 "residue" claim was wrong; I1 holds.**
Round 2 asserted I1 is "exact only on the normal path". Re-derivation refutes
that:

- every predict of BB_n happens before the corrective, and before the ending
  FT's pushes are committed — so live `_ghr == H₀(BB_n)` at each of them ✓;
- the post-redirect BB gets a **new** row at its first `predict_ft` with
  `ckpt = live _ghr = g'`, so live == that BB's own H₀ ✓;
- the intervening wrong-path BBs each saw live == their own H₀ at their own
  predicts ✓.

So `row.ckpt.ghr == H₀(BB) == live _ghr` holds at every predict of every BB,
corrective path included. **The I1 wording stands as written.**

**What is true, and is worth stating** (it is what makes §3.4-1 correct): the
retained row **outlives its BB's predict window**. §3.4/R frees R at Z's marked
retire commit, while §3.4-3 has already moved the register to `g'`. From S+1
until that commit, R is live with `R.ckpt.ghr = H₀(BB_n) ≠ live _ghr`. Any
consumer in that window must ask for **H₀ of the BB the row bounds**, not the
live register — which is precisely why §3.4-1's train at `R.ckpt.ghr`
reproduces Z's lookup image, and why commit-mode training of BB_n's surviving
members at `row(ev.bb_idx).ckpt_idx` is right. The rule to write down is
"**the row supplies its own BB's H₀**"; the register clause is a derived
convenience that holds, not the load-bearing part.

**Owed:** (a) a normative line in §2.1/§3.1 — "the checkpoint is a per-BB GHR
snapshot, written exactly once at ANB entry from the live `_ghr`, never
re-written"; (b) "the row supplies its own BB's H₀" as the consumer rule;
(c) a §9 line — "supersedes ADR-0047 §5's `stored = (H₀<<k)|member-bits`
payload wording".

### F-9 [doc] FTQ `slots[]` insert-entry rule — OPEN, and now REQUIRED

BAC §1.1's table gives `slot = (pc − window_base) >> 1` — the **absolute
window** index (0..15, pre-filter, BAC A-1) — while BPU §1.1's `records[i]` are
**FT-relative 0..count−1**, and `count` **is** used (§3.1 steps 1–5 index
`records[0..terminal]` in program order). An implementer who fills `slots[]`
with `records[i]` in order gets absolute/relative indices transposed.

**§5 makes absolute indexing mandatory**, not merely preferable: `ft_off` must
be absolute in the window for `k_cnt`'s prefix popcount to be correct under an
over-cap split (a sibling FT's bits live in a different row, so only the
absolute index keeps each row's prefix right).

**Owed:** state the fill rule on both sides — BAC places member `i` at
`slots[records[i].offset]` (absolute, `count = len(recs)`), the FTQ terminal is
the FT-level `ftq_pred_target`/`ftq_branch_taken` for `ftq_is_branch` slots
rather than any per-slot fact, and `ftq_window_base = align_down(ftq_start_pc,
FT_SIZE)` (already consistent in §1.1/§4.2).

### F-10 [BLOCKING→RETIRED] `k_cnt` producer — RETIRED by §5

Round 1: `k_cnt` was carried from fetch attach through
`fd_inst → dr_inst → ri_inst → ROB → commit → squash_req`, named at no hop, and
absent from the ROB entry — a blocking cross-block requirement.

**§5 retires it entirely.** `k_cnt` is derived at BPU from `(row, pc)`; no field,
no producer, no carriage. Same for the training identity (`ft_off`) and thus for
`train_size`. See §5 for the mechanism and its invariants.

**Still open from this item (cross-block, decode):** Decode's NT-member rules.
ADR §6 says "Decode matches decoded branches against the bitmap; type mismatches
resteer as today", but v2 BAC §1.5 keeps only the type-mismatch resteer (P3a),
and there is no v2 Decode spec. Decode's landed Case-1 (`fd_inst_pred_taken and
not is_control`, `decode_cl.py:1563`) and Case-2 uncond resteer
(`decode_cl.py:1596-1606`) must be re-derived for "predicted-NT leading member",
which v2 introduces as a first-class state: a member is predicted NT but is
*still* a member carrying a `bb_idx` that now names a **live** row, where v1's
Case-1 assumes only the FT exit carries a prediction. This is the most likely
source of a silent regression.

### F-11 [BLOCKING→REPLACED] Commit mark ② and the per-member emit

Round 1: BPU §3.3's release depends on a retiring corrective branch being marked
`end_of_bb`; ADR-0047's amendment says this "generalizes ADR-0016 site (c)", and
v1's site (c) exists (`rob_cl.py:1001-1009`, applied at `:2292-2314`), but v1's
producer is `_do_squash`'s promote-in-place setting `entry["endBlocked"]` plus
`_do_update_step`'s gate — machinery v2 deletes (§2.1, §9). The producer needs
re-specifying in a block that owns it.

**R2 + §5 replace it.** R2: mark ② is set at Z's commit (Z is the BB end it
inherits). §5: the same Commit-side path also emits the per-retiring-member
training events, identified via the row bitmap. Reference evidence (not spec):
`commit_cl.py:2015` already emits `bc_commit_bb_idx = robhi_bb_idx` on every
commit alongside `robhi_end_of_bb`.

### F-12 [BLOCKING→RESOLVED] Type-0 squash anchor — R14

v2 §1.2/§3.2 anchors type-0 squash at the FTQ head's `bb_idx` (§1.3's
`ftq_anchor_idx`), which is wrong in two independent ways:

- v1's real type-0 source is **not** the FTQ: `_squash_bpu_histories`
  (`bac_cl.py:1218`) reads BAC's own `_next_last_valid_bb_idx`, and the
  commit-simple path (`:570-572`) reads `bc_bb_idx` then falls back to it. The
  comments are explicit that the FTQ source returns −1 when the FTQ is empty
  and that "the bpred bb_idx<0 early-return would release nothing, pinning the
  hist/ck pool full" (`bac_cl.py:332`, `:1202-1206`). `ftq_anchor_idx` is
  **wired but never called** in v1 by design.
- `_next_last_valid_bb_idx` is written **only** by the PlaceholderOnly (type-2)
  paths (`:403-405`, `:660-662`), which v2 deletes — so BAC would hold no row
  state for the anchor at all.
- A branch-less FT carries a **duplicate** `bb_idx` (BAC §1.1), so head.`bb_idx`
  can name the current *partial* BB's row — not "the oldest live row".
- **And the producers cannot supply it.** `bac_resteer` is raised when the PC
  is **outside the FTQ range** (`per_thread_fetch_cl.py:1130-1142`) — exactly
  when the head's `bb_idx` is stale or wrong — and drain is raised while the
  FTQ is being discarded. "Pass down the head's row" is wrong exactly when it
  matters.

**R14 resolves it: the anchor is `BPU.cur_bb_idx`** — the live in-flight BB row.
No producer field is needed in any of the three bundles, one query port suffices,
and it is correct by construction because it *is* the row a squash should
truncate to. The `squash_req` contract becomes: `bb_idx ≥ 0` always, sourced
from `cur_bb_idx`; `valid = 0` only when no row is live anywhere (fresh thread,
no FT issued), where there is nothing to truncate. This supersedes R6's
"passed down from upstream" for the *sourcing* half — R6's requirement that
every FT carry a valid `bb_idx` stands.

### F-13 [ADVISORY] Deletion-audit rationale — OPEN

BAC §8 / BPU §9 delete `dec_bpu_btb_miss` + the whole PlaceholderOnly path and
`update_predecode` as "composed-dead". Verified:

- `dec_bpu_btb_miss` **is** composed-dead — decode's Case-3 block returns False
  and never calls `_initiate_decode_squash` (`decode_cl.py:1610-1637`); the only
  setter sits inside the dead `_initiate_decode_squash` (`:1685`). ✓
- `update_predecode` is **not** unconditionally dead — it is driven by BAC's own
  `update_pc` (`bac_cl.py:1639`, used at `:1377`). Grep finds no *external*
  caller, so the claim holds only under "no external producer", which the spec
  does not say. Restate or keep.

---

### F-14 [BLOCKING→RESOLVED] Multi-member FTs are outside the tested space

R7's mechanisms — the bitmap, I-B, the multi-bit corrective advance, the
per-member train events — are exercised **only** at k≥2. ADR-0047 §5's
bit-parity invariant covers only the degenerate case, so if the corpus never
produces two branches in one aligned 32B window, all of R7 lands untested and
the first defect surfaces in the remote suite.

**R8 resolves it:** `cfg_ft_max_branches` → `FT_SIZE/min_inst_size = 16` ("all
FT slots can be NT"), and a branch-dense microbench (two 2B conds inside one
32B window) becomes a **required** TDD anchor. ADR-0047 §9 already contemplates
`=16` ("makes the split unreachable"), so this aligns with the ADR's own note.

**Knock-ons:**
- **Stale field text (both specs).** `k_cnt` is already deleted as an interface
  field by R5/§5, so nothing is added: delete BPU §1.4's `k_cnt | 4` request row
  and BAC §1.5's `bc_k_cnt` entry (replaced by the derived formula), and rewrite
  BAC §9's cap row as *"`cfg_ft_max_branches` = 16 (FT_SIZE/minInstSize); max
  corrective shift = cap ⇒ the derived local needs 5 bits"*.
- **A-2 (over-cap truncated FT) becomes dead spec text at the default.**
  `num_records ≤ 16 = cap` always, so the truncation path is unreachable at
  `cfg_ft_max_branches=16`. Keep the rule for other configurations but say the
  default makes it unreachable — otherwise an implementer writes and tests a
  path that can never fire.
- **16 all-NT members is now reachable**: an FT can push 16 zeros in one shot,
  so `k_cnt = 16` is live and I-B has the most room to be silently wrong. This
  strengthens the microbench beyond "k≥2".

### F-15 [BLOCKING→RESOLVED] A dropped corrective cannot be reconstructed

v2 §1.4 allows ≤1 outstanding squash per tid (`rdy()` False while one is
unprocessed), and BPU §3.4-2/3 writes the register from the **corrective's own
H₀** — not from the live register. A corrective that is *discarded* rather than
retried therefore cannot be replayed later, unlike v1 whose restore reads the
live anchor row.

**R9 resolves it:** `rdy=False` means **retry, never drop** — a hard rule in
BAC §1.4, with BAC buffering rather than discarding (v1's resteer already
buffers unconditionally, `BAC §1.4`'s `_pending_bac_resteer` rule). State that
a backpressure-dropped squash is a **bug**, not a policy.

### F-16 [BLOCKING→RESOLVED] Bitmap home and snapshot lifetime

The bitmap has two jobs that pull apart: the **snapshot lifetime** (it must
survive until every member of its BB has retired) and **in-flight tracking**
(which BB is current). A `cur_bb_bitmap` register alone fails the first: BB_n's
ending FT writes it, then BB_{n+1}'s FTs predict and overwrite it, and BB_n's
pre-Z members — which BPU §3.4 itself says retire normally and "die untrained"
only if post-Z — then train at BB_{n+1}'s bitmap. Worked case (3-member FT
M1, M2, Z with Z taking to a BTB-miss branch): the corrective needs `k_1 = 0`,
`k_2 = 1` from **BB_n's** bitmap, which is gone.

**R11 resolves it (row-resident, the original R7):** the bitmap is constructed
on the BB's **ending FT** (only an ending FT has BTB-hit cond members) and
stored into **that FT's hist row at the ending-FT cycle**; on the next cycle a
new row is allocated for BB_{n+1}, the live bitmap is cleared, and BB_n's
bitmap is untouched. Snapshot lifetime == row lifetime, which §3.3 already ends
at the BB-end commit — i.e. **after** every member of that BB has retired.
Correct by construction, no depth assumption. **Reverts C4's register proposal
and keeps I-C/I-E as written obligations.**

Two things the register form does *not* break, recorded so C4's analysis is not
lost: the corrective's own `g'` (it needs only Z's BB, which is current in every
ordering), and the release path (both `ANB←1` sites already carry the row idx).

### F-17 [BLOCKING→RESOLVED] Corrective RAS/iPred re-allocation

Resolved by R12; see F-4. The rule is: allocate at the ending FT's cycle for a
BB-end call/return/indirect, **and** allocate on any corrective that needs a
RAS/iPred state change, **after** §3.4-5's truncation.

### F-18 [CONFIRMED] One member-bearing FT per BB

I-A ("BB = leading branch-less FTs + exactly one ending FT") was questioned
because a taken terminal's target may land mid-window, letting the next FT
carry its own members — which would break the bitmap's prefix-popcount
assumption. **R13 confirms I-A holds as stated**, so the assumption is sound.

### F-19 [RESOLVED — reverses a round-2 ruling] Tolerant no-op vs "assert, no fallback"

C8's posture — "add an assertion or fail the simulation when an unexpected case
occurs, no back-compatibility or fallback" — reinstates the need for a
reachability check in the **opposite role** from round 2: not a silent guard,
but the **input to the assertion**.

**R15 resolves the boundary: BPU-side assert.** The Tolerant no-op lives in the
**shared** `StorageManager` (`storage_manager_cl.py:725-749`) and is used by
FTQ, hist_buf, every checkpoint SRAM, LSQ and ROB, so making it an assert there
would change every block's behaviour and surface latent cases elsewhere. Keep
the SM's policy; the v2 BPU asserts **before** calling, so the SM's tolerant
path becomes unreachable-from-BPU with other blocks untouched.

**This reverses the round-2 `is_reachable` ruling** ("v2 is structurally
immune, the guard is dead"). It is needed again: §2.2's port list must keep
`is_reachable` (or an equivalent), and `_bulk_squash_to`'s early-return becomes
an assert.

### F-20 [DESIGN BUG — found at L0] The V2 amendment dropped commit mode's direction source

**Found by:** L0's interface freeze (2026-09-20). **Status: RESOLVED by deferral (D11) — commit mode is out of the first landing.**

**The defect.** v1's hist row carries per-branch `actuallyTaken` — set at predict
(`bpred_unit_cl.py:1641`) and **overwritten by the corrective** with
`bpu_squash_taken` (`:2210`). The commit arm trains with it:
`cPred_train_taken=entry["actuallyTaken"]` (`:1871`). It is the branch's
**ACTUAL** resolved direction, not the predicted one.

v2's BB row carries no such field — BPU §2.1 states the choice explicitly:
"**Born pointer-only; never filled with branch identity data.**" `ft_bitmap` is
valid-only: it says a member *exists* at a slot, not which way it went. So
commit mode has no direction to train with.

**Root cause — two decisions, each defensible alone.** ADR-0047 §6 originally
specified the FTQ slot as `{slot_valid, br_type, pred_taken, inst_size}`. The V2
amendment reduced it to `{valid, inst_size}`, reasoning that per-slot pred is
redundant because "leading members are not-taken direct conds by construction",
with "terminal facts are the FT-level fields". That argument covers the
**predict** path. It does not cover the **train** path, which needs a direction
per member — so the reduction silently dropped a field a second consumer needed.
Same class as the earlier `trained[]` error: a property assumed from one
consumer's perspective, silently false for another.

**Why squash mode is unaffected.** The corrective carries
`bpu_squash_taken` (§3.4-1), which *is* the actual direction, so §3.4-1's train
is correct without any per-member field. Only the commit arm lacks a source.

**Resolution (D11).** Commit mode is **deferred** — BPU §9 already scopes it as
TAGE-only ("commit mode is required for TAGE"), so the first landing is
squash-mode-only and `cfg_cpred_train_mode != "squash"` raises at construct.
§3.3's commit arm stays specified but unimplemented; L4.4 is `xfail(strict=True)`
so it cannot be silently deleted, and R11 records the reason if commit mode is
later wanted (restore a per-slot direction and carry the actual outcome to the
row).

### F-21 [SPEC BUG — found at L0] Two `inst_size` declarations, one unimplementable

§1.2 declared `inst_size(2b: bytes)`. A 2-bit field holds 0–3; **4 bytes does not
fit**. §3.6 declared `(1b: 2B/4B)`, and the landed BTB agrees
(`btb_cl.py:58`: `inst_size: int = 1  # 1=32-bit (4 bytes), 0=16-bit (2 bytes)`).

**Fixed:** one convention everywhere — **1 bit, `0` = 2 bytes, `1` = 4 bytes**,
stated normatively in §1.2 and cross-referenced from §3.6 and BAC §1.1. The
`_last2byte_key` ambiguity the L0 agent worried about is *not* real (values 0
and 2 both mean 2B, 1 and 4 both mean 4B — `bpred_unit_cl.py:95-109`); the width
was the only defect. L0's frozen interface updated to match, plus a boundary
test.

### F-22 [SPEC BUG — found at L0] §3.1 step 1 read a non-existent field

`keys[i] = _last2byte_key(records[i].pc, records[i].inst_size)` — `pc` is not a
`BTBWindowRecord` field; the same spec says it is derived. **Fixed** to
`_last2byte_key(window_base + 2*records[i].offset, records[i].inst_size)`, with
a comment marking `pc` as derived so L3 does not add a second source of truth.

### L0 outcome (verified, canonical)

Test dirs `BPredUnitV2` (38 passed, 4 intended-RED for L2/L2b, 1 xfail parity
gate) and `BACV2` (2 passed). Baselines unchanged: `BPredUnit` 58 passed
(`test_bpred_unit_cl` + `test_btb_cl` + `test_gshare_cl`). The parity harness is
real and verified end-to-end (`rv64ui-p-add`, PASS, 382-entry value stream, diff
confirmed to bite). L0 also confirmed plan risk R2: the BAC backward bundle has
no per-retire `inst_size` (data exists upstream in the ROB — plumbing, not data).

---

### F-23 [SPEC GAP — found at L2/L2b] The v2 counter-table index rule is unstated

**Found by:** two sibling L2/L2b implementers independently making **opposite**
choices on the same unstated rule — the strongest evidence a spec gap exists.

The spec never says how a **caller-derived key** maps to a counter index. What
exists:

- §1.6.2's `batch_lookup_req` says only "pure read of counters at `(key_i, _ghr)`".
- §3.1 step 2 indexes "at `H₀`" without an index expression.
- ADR-0018 fixes the *key*: `_last2byte_key(pc, inst_size) = (pc+sz-1) & ~1`.
- v1's rule (`gshare_cl.py:608-615`) takes the **raw pc**: `((pc >> inst_shift) ^ ghr) % N`,
  and `_compute_index_keyed` applies `_last2byte_key` **first**, then `>> inst_shift`.

**The divergence, measured:**

| Impl | Rule | Consequence |
|---|---|---|
| L2 `gshare_v2_cl.py:465` | `((key >> inst_shift) ^ ghr) % num_counters` | **bit-identical to v1** for the same (pc, size, ghr) — verified `v1(0x1000,4,0x1234) == l2(key,0x1234) == 1588` |
| L2b `bimodal_v2_cl.py:434` | `(key >> inst_shift) % num_entries` | same as v1's shift form ✓ |
| **L2b's reported choice** | *"drop the shift: `key % num_entries`, since the key is already normalised"* | **WRONG — destroys half the table and aliases every window** |

L2b's own report says it dropped the shift; the file as landed keeps it. Either
way the *reasoning* is on record and it is a reasoning trap worth killing: for a
4B branch the key is always **even**, so `key % N` addresses only even indices —
**odd indices become unreachable**, halving effective capacity. Measured: 2048
distinct 4B branches map to **1024** indices under the drop form vs **2048**
under the shift form; and one 32B window's 8 branches collapse to
`{2, 6, 10, …, 30}`.

**Normative rule (to be written into §1.6.2 / §3.1 step 2), = landed v1:**

```
index_i = ((key_i >> instShift) ^ ghr) % num_entries     # gshare
index_i = (key_i >> instShift) % num_entries             # bimodal
key_i   = _last2byte_key(pc_i, inst_size_i)              # ADR-0018
```

The `>> instShift` is **not** redundant with the key conversion and must not be
dropped — it is the "2 branches per 4 bytes" density factor, independent of the
2-byte normalisation.

### F-24 [harness bug — found at L2b] Shared test looks up the wrong class name

`test_cpred_v2_port_surface.py:90,110` look up the literal `"GSHAREV2CL"`, but
the landed class is `GshareV2CL` (`gshare_v2_cl.py:65`). Three port-surface tests
fail on that alone (the bimodal one passes). One-line fix on the test side.

### L2b outcome (verified)

`bimodal_v2_cl.py` (419 lines, `BimodalV2CL`) + `test_bimodal_v2_cl.py` (34
tests): **33 passed, 1 xfailed**, stable across 10 schedule seeds; `cl_checker
--fv-strict` clean. Notable practice: several tests passed first-run, so the
agent **reverted the mechanism and re-ran** to prove each test bites (6 red,
then green) — that is the TDD discipline working as intended.

L2b also reported six under-specifications, all worth spec text:
1. **§1.6.2 ports carry no `tid` but the state is per-tid** (`chkpt` per-tid,
   `_ghr[tid]`). Chose implicit-tid (single-thread default). **Multi-thread must
   not be reached without a ruling** — the tid-carrying queries are the exception.
2. **`_state_ghr`/`_next_ghr` exist for bimodal** even though nothing hashes
   them — they are the H₀ snapshot store that `chkpt_ghr_at` reads back. An
   implementer could reasonably delete them and break the query.
3. **The index rule** (F-23).
4. **No `valid` flag on the ckpt SM entry** — chose `(True, ghr)` tuples in the
   SM's `None` slot, mirroring v1's bundled entry.
5. **Pending-op clearing on reset is unspecified** (§3.7 lists counters/GHR/lists
   but not pending buffers). Chose **clear, don't drain** — and unlike v1 this
   path is now test-covered. A train arriving in the reset cycle would otherwise
   be committed by the post-flip `@update_once`.
6. **Commit mode** specified but unimplemented per D11; the counter-write half
   works and is tested, the direction source (F-20) does not exist.

Not tested, reported rather than assumed: `chkpt_alloc.rdy()=False` at a full SM
(the 8-deep SM asserts on exhaustion and the frozen port has no `is_full` query);
`set_ghr_req` multi-thread.

---

### F-25 [INCORRECT SPEC CLAIM — found at L2] ADR-0047 §5's k=1 "bit-identical" claim is false for payloads and counter indices

**Found by:** L2's k=1 parity test (`test_gshare_v2_cl.py:665`,
`TestK1ParityWithV1`), which could not reproduce v1's trajectory without
injecting v1's image — and said so.

ADR-0047 §5 claims: *"for one-member FTs the whole path (alloc, payload, push,
counter update, restore, release) is bit-identical to today."* **The payload is
not**, therefore neither is any counter index:

| | checkpoint image | why |
|---|---|---|
| v1 | **store-time-advanced** — ADR-0023's `(H₀ << 1) \| pred` payload | `gshare_cl.py:_lookup_req_method` allocates it, and (post the 2026-09-15 rework) `bpred_unit_cl.py:1691` overwrites with the live register — net: rows carry an **advanced-at-store** image |
| v2 | **H₀** — the live register at the ANB entry-alloc cycle | BPU v2 §3.1 `entry`, §0 I1 |

**Measured** (same `pc`, same register, 4096-entry table): v1 indexes **104 /
106**, v2 indexes **1588 / 1590**. They cannot agree, because the image is the
high half of the index and the two images differ by a shift.

**Why the design is still correct.** Each is self-consistent: within v1, lookup
image == train image; within v2, lookup image == train image (that is I1). So
respecting ADR-0047's spirit, the right claim is **structural** parity — same
trajectory *given the same image* — not value equality.

**Consequences (all now recorded):**

1. **The acceptance gate must be a value-stream diff** (L0.4/L9), never a
   counter-index comparison. Plan D3 corrected.
2. **L2's unit parity test injects v1's `adv` into v2's `chkpt_alloc`** to make
   indices comparable. Documented in the test; a future reader must not
   "fix" the divergence by changing v2's payload — that would break I1.
3. **§3.4-2's literal `g' = (H₀ << (k_cnt+1)) | taken` needs an L5
   confirmation.** v1's equivalent restores from the **advanced** image and
   replays (`((H₀<<1)|pred) << 1) | actual`). v2's form uses raw **H₀**. Both
   are self-consistent *if* v2's lookup also uses H₀ — which §3.1 step 2 does.
   But this is exactly the kind of one-shift transcription error ADR-0042's
   history is full of, so **L5 must assert the round trip explicitly**: for a
   member at offset k, `index(pc, H₀ << k | 0^k)` (the predict image) must equal
   `index(pc, (row.ckpt.ghr << k_cnt) | 0^k_cnt)` (the reconstructable image).

**Also carried from this claim:** ADR-0047 §5's "one-pass-delayed" and
"bit-parity invariant" sentences are the same paragraph; both need the
structural re-wording, not just D3.

---

### F-26 [SPEC GAP — corrected] Pool depth vs `ways × slots`; slot-consumer set underivable

**Found by:** L1, then **diagnosed wrongly by L1 and re-diagnosed here after
measurement.** Status: **answered — no change needed at current densities**,
with a permanent guard test so any future change is made against data.

**The spec text.** §3.6 says *"per SET shared slot pool: `targets[16]`"* while
also promising *"`needed ≤ 16 = S` ⇒ hard-fail is an assert, never a drop"*.

**L1's report was wrong about what it built.** It claimed to have implemented
slots as *window-offset-indexed* (`slot = offset+1`, "so overwriting a record
reuses its slot") and concluded the rules were unsatisfiable. **The landed code
does the opposite, and correctly**: `_first_free_slot` is a genuine
allocate/steal scan over the live records of **every way in the set**, pool
index 0 is a reserved null slot (`_cfg_pool = _cfg_slots + 1`;
`_read_target_at` returns None for `slot < 1`), and occupancy is recomputed each
call with no refcounts. Verified by direct probe:

| probe | result |
|---|---|
| two windows at the SAME offset | distinct slots (1 and 2) — **not** offset-indexed |
| one dense window fills the pool, then a 1-record window in the same set | the dense window is **evicted** and the new one gets its real target — a per-way scheme would not need this, so the pool **is** shared across ways |
| pool declared shape | `cfg_pool = cfg_slots + 1` = 17, **16 usable** |
| 16 dense installs, settled | all 16 offsets committed and readable |

**The real defect is narrower than "self-contradictory":** the pool holds
`cfg_slots` = 16, but one set can host `ways × cfg_slots` = **64** slot
consumers at 4 ways. The spec's `needed ≤ 16` silently assumed *one window per
set* consumes slots.

**Does that matter? — measured, not assumed.**

`toolchain/riscv/bin/riscv64-unknown-elf-objdump -d --no-show-raw-insn` over
**172 ELFs** (rv64ui/rv64ua/rv64uc/rv64si/rv64mi, `-p` and `-v`; 9311 windows
containing ≥1 branch):

| branches per aligned 32B window | windows |
|---|---|
| 1 | 4341 |
| 2 | 2664 |
| 3 | 1660 |
| 4 | 425 |
| 5 | 211 |
| 6 | 4 |
| 7 | 2 |
| 8 | 4 |
| **16 (pathological)** | **0** |

**Max observed = 8 — exactly half the slot count.** So two windows at the
real-code worst case fit one 16-slot pool, and the pathology needs an
all-branch-dense 32B span that the corpus never produces. The current
`cfg_slots`-deep pool is **adequate for the measured corpus**, and eviction past
it is graceful (older ways destroyed, survivors keep their own targets — never a
foreign one).

**Pinned by tests** in `test_btb_v2_cl.py` (3 new, F-26 group):
- a measured-worst-case window (8 consumers) plus a second one coexist with no
  eviction, both reading their own targets;
- the pool's declared shape (`cfg_slots + 1`, index 0 = null, never handed out);
- the pathological 3×16 case: every install still succeeds and every surviving
  window reads **its own** targets — pinning "graceful", not "no eviction", so
  the test survives either pool-sizing decision.

**Recommended spec text:** state the pool as `cfg_slots + 1` declared / 
`cfg_slots` usable with index 0 reserved, note that one set can host
`ways × cfg_slots` consumers and that admission evicts ways past the pool depth,
and **record the measured density** so the sizing is a documented decision
rather than an assumption. No code change recommended at this density.

**Still open from this item (unchanged):** the slot-consumer set is underivable
from flags alone — `BTBWindowRecord` has no "target stored" bit and `br_type`'s
numeric encoding is unstated. L1 pinned **consumers = conds, direct unconds,
DIRECT calls; returns and all indirects metadata-only**, with a direct
unconditional *call* encoded `br_type=2`. Parsimony supports it: with
`requiresBTBHit=true` a predicted branch is always a BTB hit, so the
`NoTarget → not-taken` override is unreachable and a return/indirect terminal
always has a real provider (RAS/iPred) — they never need a BTB target. **Needs
spec text** for both the `br_type` table and the consumer set.

**Also flagged:** `IndirectCond` vs `CallIndirect` are indistinguishable from a
record (identical `(br_type, is_call, is_indirect, is_return)`). Harmless at L1;
matters at **L3's terminal/RAS logic**.

### F-27 [INCORRECT CLAIM — L1's model finding] "`@update_ff` blocks execute only partially" did NOT reproduce

L1 reported that a `@update_ff` for-loop committing four arrays copied only the
last, and that "the analogous pattern in `up_process` ran only its first
statement" — attributing 20 red tests to it. **I probed this directly on this
model's pymtl3 and it is false:**

| probe | form | result |
|---|---|---|
| 1 | three whole-array `list(...)` assignments | **all three committed** |
| 2 | elementwise `for i in range(3)` over three arrays | **all three committed** |
| 3 | L1's exact structure (reset-arm writes + `return`, then two whole-array assignments) | **both committed** |

So partial execution is a **misdiagnosis**. The real cause of the 20 red tests is
unknown and its fix may be incidental — the agent's switch to whole-array
assignment also changed the *data* semantics (aliasing, ordering, and whether
`_next_*` was re-seeded per pass). That is fine if the tests genuinely pin the
behaviour (they do: 23 passed, and the mutation table shows each mechanism
killed), but **the recorded cause is wrong and must not be propagated to L3–L5 as
a pymtl3 constraint**. L1 asked for it to be relayed to the sibling agents — that
relay must not happen.

### F-28 [HARNESS BUG — found at L1] The L0 fixture poked private storage

L0's `install_window` wrote `btb._state_windows[wbase]` and the harness tests read
via a test-only `btb.window_read(...)` — both of which L1 correctly deleted when
it replaced the dict-keyed hook with the real set-associative design. That left 2
`test_harness_v2.py` tests red. **Fixed by me** (harness-side, no behaviour
change): `install_window` now drives the real `update_req` port (one per record,
then a 2-cycle tick for §3.6's 1-cycle visibility), and both harness tests read
via the real `window_req`. The lesson for L0-style harness work: **fixtures must
use the real interface, or they silently become tests of the hook they were built
against.**

### L1/L2/L2b outcome (all verified on canonical)

| Layer | File | Tests | Notes |
|---|---|---|---|
| L1 | `btb_v2_cl.py` (950 L) | **23 passed** | seed sweep {0,1,2,3,7,42,99}; mutation table proves every behaviour bites |
| L2 | `gshare_v2_cl.py` | **27 passed** | 8 mutants incl. v1's fused-alloc and register-writing `squash_to`; all 4 port-surface tests |
| L2b | `bimodal_v2_cl.py` (419 L) | **33 passed, 1 xfail** | 10 seeds; mechanisms reverted to force RED where tests passed first-run |

`BPredUnitV2`: **125 passed, 2 xfailed**. `BACV2`: 2 passed. v1 baselines
unchanged: `BPredUnit` **99 passed**. `cl_checker --fv-strict` clean on all three
new files.

**L1's notable find:** §3.6's `_state_lru = s._next_lru` is a **whole-list
aliasing** assignment, and `_read_slot_records`'s source argument is
unobservable under mutation (the shadow mirrors committed state for shared cells).
L1 reported the latter rather than faking a test — correct call.

---

### F-29 [RULED] Terminal-less FT's ending instruction

**Ruling (user, 2026-09-20):** *for a terminal-less FT, the ending instruction is
the one that ends at the last byte of the FT's aligned address, **or crosses** the
FT aligned end boundary.*

**Normative:** `is_exit = (pc + inst_size >= end_pc)` — a `>=` test, not an
equality. It means "the last instruction of this FT", covering the exact-end and
crossing cases alike. `>=` and `==` select the same instruction whenever the FT
has a terminal (contiguous instructions, `end_pc = terminal + inst_size`); they
differ **only** for terminal-less FTs, which is the intended scope.

**The prediction-attach rule must NOT change with it** — and does not need to:
a terminal-less FT carries `ftq_predicted_taken = 0` and `pred_target = 0`, so
broadening `is_exit` cannot leak a prediction onto the crossing instruction.
`pred_taken` stays `ftq_predicted_taken ∧ is_exit`; `pred_pc` stays gated on
`is_exit ∧ is_branch ∧ pred_target ≠ 0`. The FT-pop test was already `>=`
(single-owner `pop_owner_ft`); only the *mark* was lagging.

**Measurement caveat carried into the delta** (10101 windows / 132 ELFs, 1.0 % of
windows and 0.19 % of branch-containing windows show no exact-edge instruction):
that count is over the **linear disassembly**, so a window straddling two
functions can show a gap the linear layout does not fill. It is therefore an
**upper bound on how often `==` alone is wrong**, not a leak rate — but it
establishes the equality is insufficient in general.

### F-30 [CORRECTED — not a bug] `clear_head_history` and `bb_idx`

**My original finding was over-stated; the review's reasoning is right.** I
claimed clearing the head's `bb_idx` would stamp `bb_idx = 0` downstream and make
the commit-walk train row 0. **Measured** on the landed FTQ:

```
after insert: head valid=True  bb_idx=55  history_valid=True
after clear : head valid=True  bb_idx=0   history_valid=False   <-- looks alarming
after pop   : head valid=False bb_idx=0
```

The `bb_idx = 0` window exists but is **not observable by any consumer**, for two
independent reasons:

1. **The clear is always paired with a pop in the same cycle.** All six landed
   Fetch sites that clear also set `pt_ftq_pop_req` in the same response
   (`per_thread_fetch_cl.py:1141/1162/1356/1406/1430/1464`). FTQ applies the clear
   in Phase 3 and the pop in Phase 5 of the **same `@update_once` pass**, so
   `_next_head_valid` ends `False`.
2. **Fetch reads committed state** (`_build_tick_req` reads `_state_ftq_head`,
   updated only by that pass's `@update_ff`), so it never observes
   `head_valid=True ∧ bb_idx=0` — exactly the "FTQ not valid ⇒ decode stalls"
   argument.

**No behavioural change required.** What v2 owes instead, because the pairing is
now load-bearing (in v1 nothing read the head's `bb_idx`): **state** the
clear-must-be-paired-with-pop convention, **assert** it (a clear pending without a
same-cycle pop pending is a protocol violation, not a no-op — R15's
assert-no-fallback posture), and **keep the consumer-side L7 test** that a
cleared-and-popped FT never yields a `head_valid ∧ bb_idx == 0` read.

### FTQ / Fetch / Decode v2 delta spec authored

`docs/block_spec_cl/FTQ_Fetch_Decode_CL_v2_Delta_Spec.md` (365 lines). Shape:
**a delta, not a rewrite** — per plan D10 these three blocks are *edited in
place*, so their v1 specs remain authoritative for everything not listed. It
covers: FTQ entry `window_base` + `slots[16]` and the **`is_branch` semantic
flip**; **deletion of the `bb_idx` inheritance machinery** (every FT carries the
BPU's index — so `get_oldest_bpu_anchor` is no longer a unique-row anchor and
`_entries_by_bb_idx` collides across a BB's FTs, both of which forbid keying any
squash/lookup on `bb_idx`); the `clear_head_history` change (F-30); Fetch's
absolute-slot attach and the **`end_of_bb = is_exit ∧ is_branch`** mark;
`pred_target = 0` with `is_branch = 1` as a legal, common state (the all-NT edge
FT) that v1's grammar could not express; the **control-miss predicate
re-expression** (v1's `not is_branch` conjunct becomes unreachable, so the
trigger must become "a predicted-taken FT whose exit is not a branch"); and
Decode's unchanged early-mispredict rule with the v2 facts (predicted-NT leading
members are first-class). §5 records the audit: **7 verified-consistent claims**
and **2 claims flagged for re-verification rather than assumption**
("Rename/ROB/Dispatch/FUPool need zero change" was never checked against the
*combined* FT — specifically whether any block infers "is the FT terminal" from
`is_branch` alone; and the `IndirectCond`/`CallIndirect` record ambiguity from
F-26, which becomes load-bearing at the RAS/iPred boundary).

### L7 outcome + the `br_type` collision was a live bug (verified)

**L7 (FTQ v2 delta) landed.** `ftq_cl.py` + the two FTQ interfaces carry
`window_base`, `slots_valid`, `slot_size`; the `bb_idx` inheritance machinery and
`_entries_by_bb_idx` are **deleted**; `clear_head_history` clears
`bpu_history_valid` only and **asserts** the same-cycle pop pairing (F-30);
`get_oldest_bpu_anchor`'s docstring is corrected to "the oldest BB still queued —
NOT a squash anchor". New `test_ftq_cl_spec_v3_window.py` (23 tests) plus 12 call
sites in the three existing FTQ files rewritten to the **paired** clear+pop form,
and the one test that asserted the *old* clear-`bb_idx` behaviour inverted
(`test_clear_head_history_preserves_bb_idx`).

**F-32 [LIVE BUG — found at L7] `br_type` numbering collided with the landed enum
on every value.** `btb_v2_cl.py:70-80` defined a private table whose comment
claimed it was *"shared with the landed v1 BTB (btb_cl.py) and the rest of the O3
bpred family"*. It was shared with nothing — and **all five values collided**:

| value | private table | landed `BranchType` |
|---|---|---|
| 0 | COND | **NoBranch** |
| 1 | DIRECT | **Return** |
| 2 | CALL | **CallDirect** |
| 3 | INDIRECT | **CallIndirect** |
| 4 | RETURN | **DirectCond** |

**This was not latent — it broke 19 of L1's 26 tests the moment the encoding was
corrected.** L1's suite was green only because it was self-consistent with its own
wrong numbering: its `install()` default `br_type=1` meant "conditional" privately
but is `Return` in the landed enum, so returns consumed no target slot and
**every window lost its target** (`assert 0 == 40960 … target=0, br_type=1`).
Only **1 of 26** tests had coincidentally encoded a landed-correct value
(`br_type=2` = `CallDirect` both ways); 25 used the private numbering. The false
comment is what made it invisible — it asserted the one property that would have
caught it. **Fixed:** the constants are now aliases of `BranchType`, the comment
points at the normative table (BPU v2 §1.6.2, F-26r), and L1's 7 literals are
rebound with no assertion weakened.

**F-33 [stale tests, resolved] The 13 BAC `_update_pre_decode` failures.**
`ftq_get_by_bb_idx` now asserts by design (F-26/delta §1.2: a BB's FTs share one
`bb_idx`), and its only caller is `BAC._update_pre_decode`, reached from
`update_pc`. **Verified dead in the composed model:** `bac.updatepc` is declared
(`bac_cl.py:1634`) but **wired to nothing** — no `CallerIfcCL` connects to it, and
it appears nowhere in `frontend_cl.py` or `o3_core_cl.py`. That matches BAC v2
§1.7's "`update_predecode` **deleted** (unwired dead in v1)". The 13 tests are
therefore testing v1 machinery the v2 design removes, and they are **archived as
`xfail(strict=True)`** with a reason naming the deletion — **not deleted**, so
`strict=True` fails the moment the machinery returns or the reason goes stale.
L6 (`bac_v2_cl.py`) drops the machinery and this section with it.

**F-34 [open, for L6] `bac_cl.py:1488` clears history unpaired.** The normal-match
path calls `ftq_clear_bpu_history` → `clear_head_history` **without** a same-cycle
`pop_head`, which trips F-30's new pairing assert. v1 tolerated it because nothing
read the head's `bb_idx`; v2 Fetch does. The v2 BAC must replace that clear-only
protocol — not patch the assert.

**Full suite after L7** (one dir per session):

| suite | result |
|---|---|
| `FTQ` | **153 passed** (was 130; +23 new, 0 lost) |
| `BPredUnitV2` | **128 passed, 2 xfailed** |
| `BPredUnit` (v1) | 99 passed |
| `BAC` | 83 passed, **13 xfailed** (F-33) |
| `BACV2` | 2 passed |
| `Fetch` | 186 passed |
| `FrontEnd` | 72 passed |
| `Decode` | 105 passed |
| `cl_checker --fv-strict` | 0 errors, 0 warnings, 167 waivers |

### F-35 [SPEC GAP — found at L6, resolved by ruling] A retried squash held `Squashing` with no spec text

L6 reported: a squash blocked by `squash_req.rdy() == False` left the status in a
state that let P2 form an FT through an un-applied redirect. Diagnosed as a gap
between §1.4's retry rule (new in v2) and §3.2's priority chain (written earlier,
without backpressure in mind).

**Ruling (user, 2026-09-20): merge, do not hold — one winner per cycle.**
Per tid, **exactly one `squash_req` issues per cycle**, and it is the **oldest**
outstanding squash: the pending one if the slot is occupied, else the oldest
event the chain selects. **Every other squash in that cycle merges into it** —
nothing queues, nothing is lost, they fuse into the single older squash. Why the
older dominates: every v2 squash anchors at `BPU.cur_bb_idx` (R14), so a younger
anchor is at least as new, and truncating to it frees a **strict subset** of what
the older already frees.

**Three corrections to my own analysis, each caught by a test:**

1. **The status DOES hold `Squashing` while a squash is un-issued** — and it is
   load-bearing, not cosmetic. I had told the user the hold was unnecessary.
   P8's auto-transition is gated on the pending slot being empty, so an un-issued
   squash keeps `Squashing` and P2 cannot generate through it. The FSM still has
   **no retry state** (4 states, §6); the hold is §3.2's "the status IS the
   cancellation" applied across cycles.
2. **The per-cycle budget must be an explicit flag, not slot occupancy.** The
   landed `_squash_this_cycle` returned "slot occupied?" — but the retry empties
   the slot on success and P0a runs *before* the priority chain, so a later chain
   source saw a free slot and issued a **second** squash. Found by a test
   asserting one call (`assert 2 == 1`). Fixed with a per-tick issue budget set in
   the single `_issue_squash` choke point.
3. **The retry must NOT shorten the latency.** I added a line closing the pending
   status to `Running` on landing; it broke a test (`assert 20512 == 20480`), and
   BPU v2 §4.4 fixes why: "commit 2 cycles (N signal → N+1 squash + FTQ flush →
   **N+2 Running**)". A retried squash restores `Running` the cycle *after* it
   lands, not the cycle it lands. Reverted.

**Implementation notes for the record:** the budget had to be a **per-tick local
mutated in place**, not an `s._` attribute (cl_checker R_VAR: it lacks a
`pending_/next_/state_` prefix — and v1 keeps the analogous `num_taken` a plain
local at `bac_cl.py:723`), and **not rebound** inside `up_tick` (rebinding shadows
the closure cell, so `_squash_this_cycle`/`_issue_squash` kept seeing the stale
list and the budget never cleared — caught by the anchor test).

**Spec text written** into BAC v2 §3.2 (the merge rule in full), §1.4 (one winner
per cycle, retried to completion), §2.1 (both state rows) and §6 (the hold, with
§4.4's latency). **Three new tests** pin it: the younger squash merges to one
call, the redirect applies immediately under backpressure, and the status holds
`Squashing` until landing then restores per §4.4.

### F-36 [MODELING ERROR — found in review] The outstanding squash was not register state

**Found by the user**, reviewing the F-35 fix: *"the pending vars can't keep value
across cycle, an on-going squash need to store in state vars."* Correct, and it
was a real defect in the landed L6 code.

**The error.** L6 held the un-issued squash in `s._pending_retry_local`, an
`s._`-prefixed list written in `@update_once` and **never committed by
`@update_ff`**. In this CL discipline that is not a register: it is a per-tick
local that merely lived on `s`. Three consequences:

1. **No defined lifetime.** `cl_checker`'s R_VAR complaint (no
   `pending_/next_/state_` prefix) was pointing at exactly this — the value had no
   contract. It survived only by accident of being a mutable list attribute and
   never being re-initialised at the top of a tick.
2. **One `_next_`-style refactor from a silent R9 violation.** Any reset path or
   shadow conversion that didn't know about it would drop an in-flight squash —
   and dropping is precisely what §1.4/R9 forbids, because v2's corrective writes
   the register from its own `H₀` and cannot be reconstructed later.
3. **Invisible to fv.** Nothing tied it to `bacStatus`, so a permanently stuck
   pending squash holding `Squashing` would not have been caught by any assert.

**Fix (user ruling: the minimal option, including `rc_pc`).**
`_state_pending_squash` / `_next_pending_squash`, `[tid] = (anchor, squash_type,
payload, rc_pc) | None`, committed by `up_commit` alongside the other state,
mirrored exactly in the reset arm (R17), and **seeded `_next_` ← `_state_` at the
top of `up_tick`** — without that seed a second tick starts from `None` and the
latched squash is never retried, which is the same R9 violation in a new
disguise. `cl_checker --fv-strict` is clean with **no new waiver** after the
conversion (previously 2 waivers, still 2).

**Four test corrections the conversion exposed**, each a case of my assertion
checking the wrong view or contradicting its own setup:

1. The test read the retired attribute name — retargeted to the register.
2. I asserted `_state_pending_squash is not None` on the event cycle; wrong,
   because the write is in `_next_` and commits at the tick boundary (§2.2).
3. I asserted the state *clears* while `squash_rdy` was still `False` — it
   correctly could not issue, so the state correctly **stayed latched**. My
   assertion contradicted the setup; the corrected form asserts persistence,
   which is the property the register buys.
4. The clear commits one tick after the issuing tick — asserted on `_next_`
   first, then `_state_`.

**New test** (`test_the_outstanding_squash_survives_many_ticks_of_backpressure`):
holds the squash off for **5 consecutive ticks**, asserting each cycle that it is
still latched, that `squash_calls == []`, and that the status still holds
`Squashing` — then releases the BPU and asserts exactly one issue with the
registration's anchor. That is the register property stated directly; a per-tick
local (or a `pending_*` buffer) fails it by losing the squash.

**Spec updated** (§2.1): the state table now lists `pending_squash` as **register
state** with the reason it cannot be a buffer or a local, and `issued_tick` as a
plain per-tick local with v1's `num_taken` precedent.

**BACV2 final: 72 passed.** BAC 72 + 24 xf, FTQ 153, BPredUnitV2 128 + 2 xf.

### F-37 [RETRACTED DESIGN — moved here from the spec] `trained[]`: a compensating field for a missing gate

**Moved out of BPU v2 §1.3/§3.3 on the user's direction** (2026-09-20): *"move
them to the review record, keep the spec clean."* The spec now states only what
**is**; the narration of what was tried and rejected lives here.

**The draft.** One-update-per-occurrence for the counter table was to be enforced
by a per-member `trained[16]` row field: the resolve-time corrective would set
the member's bit, and the commit arm would skip a member whose bit was set.

**Why it was wrong.** The field was **compensating for a missing gate**, not
closing a real gap. `cfg_cpred_train_mode` is *already* the single routing
decision for which arm writes counters, verified in landed v1:
`gshare_cl.py:684` (the squashed arm trains in `squash` mode) and `:714` (the
non-squashed arm trains only in `commit` mode). The two arms are therefore
**mutually exclusive**, so every occurrence gets exactly one update and no
per-member state is needed. The draft's §3.3 had gated the commit arm on
**nothing**, which is what produced the duplicate the field was invented to
suppress; gating the arm on `cfg_cpred_train_mode == "commit"` removes the
duplicate at its source.

**A second, independent error in the same finding.** Its premise was also wrong:
I had written that a mispredicted branch "is flushed from the commit stream".
It is **not** — commit marks the mispredicting branch's ROB entry `end_of_bb`
(`commit_cl.py:1050-1063`, ADR-0016 site (c), which is R2's mark ②) and that entry
**retires**, so its `update_req` does arrive. The mode gate is what stops that
event from double-training; had the branch really been flushed, the field would
have been unnecessary for a different reason and the defect would have been
invisible.

**Corrected rule (now in BPU v2 §1.3/§3.3):**

| mode | §3.4-1 corrective train (resolve) | §3.3 commit train |
|---|---|---|
| `squash` (**default**) | writes counters | does **not** |
| `commit` | does not write | writes counters |

No `trained[]` field exists on the row or anywhere else. §3.4-1's justification
was corrected alongside it (the gate was right; "Z is flushed from the commit
stream" was the wrong reason). Pinned by plan test **L4.6** (mode routing:
exactly ±1 counter delta per occurrence in both modes).

**Provenance:** found in the round-2 grill; removed from the spec then, with the
retraction notes left inline in §1.3/§3.3 until this move.

### F-40 [FRONTEND BUG — found and fixed at L9a] The FTQ never re-supplied its head, parking Fetch permanently

**Found by:** L9a attempt 1's stall trace, correctly reproduced by attempt 2, then
root-caused here after two wrong readings of my own.

**The defect.** The FTQ pushed its head to Fetch on the five **head-change**
events only (squash, `reset_state`, `clear_head_history`, `pop_head`,
insert-into-empty). A consumer that dropped its cached copy **after** that one
push was never re-supplied: the FTQ held a valid head while Fetch's cache was
empty, and Fetch parked in `FtqWait` forever. Measured on the composed frontend
(a decode-squash redirect makes Fetch drop the head via its own required pop +
`clear_head_history` pair):

```
cyc | ftq_count ftq_head_valid ftq_head | fetch_cached | Fetch status
  6 |     4        True          0x1004   | 0x1004       | Squashing
  7 |     5        True          0x1004   | None         | FtqWait   <- dropped
  8 |     6        True          0x1004   | None         | FtqWait   <- stuck
  9 |     7        True          0x1004   | None         | FtqWait   <- stuck forever
```

The FTQ was ready and its count was *climbing* (BAC kept inserting); only the
re-supply was missing. **This is a real frontend hole, not a fixture artifact** —
reachable by any path with that shape.

**Fix (user ruling: FTQ-side idempotent re-push — option A).**

```
push if  _pending_push_to_fetch[tid]                 # the five v1 events
      or (_next_head_valid[tid] and _next_ftq_count[tid] > 0)
```

Safe because the push is **idempotent**: Fetch caches the entry, and its
`ftq_from_method` already **discards** invalid-head pushes, so repeating an
unchanged head causes no consumer-side state change. The `count > 0` guard keeps
it off a genuinely empty FTQ. **Result: Fetch leaves `FtqWait` the cycle the
refilled head is available** — measured `FtqWait` at c=7 → `Running` at c=8 →
PC `0x1008 → 0x1014 → 0x101c`. Spec written as delta §1.4.

**Two wrong readings on my way there, both from reasoning over code instead of
the trace:**
1. *"The decode squash doesn't reach the FTQ, so the head stays stale."* — that was
   L9a attempt 2's step 4, and I initially repeated it. **False for v2:** P3a →
   `_squash()` → `ftq_squash(tid)`, and the FTQ's arm **does** clear
   `_next_head_reg`/`_next_head_valid` and `sm_clear`s. The squash semantics were
   already correct — which is why no spec change was needed there.
2. *"The squash nulls the head, and the same-pass push propagates the null."* —
   **also false:** Fetch's `ftq_from_method` explicitly does **not** buffer
   invalid-head pushes, so a null never lands.

The trace, not the code read, settled it: FTQ valid, Fetch empty, **no push**.

**Also relevant:** `_next_head_valid` is legitimately `False` for one cycle after
a **pop** while `_next_sram_read_pending` refills from the SRAM (the v1 read
bubble). The re-push correctly does not fire during that bubble, and a consumer
must not read a single-cycle `False` as an empty queue — which is why the new
test samples on a settled cycle, and why L9a attempt 2's own
`test_frontend_parks_with_a_dropped_head` (asserting the bug as expected
behaviour) was replaced by `test_frontend_recovers_from_a_dropped_head` +
`test_the_frontend_keeps_making_progress_after_the_redirect`.

**Verified:** FrontEnd 88 → **89 passed** (16 → 17 in the new file); FTQ 153,
Fetch 205, Decode 115, BPredUnitV2 183+1xf, BACV2 72, BAC 72+24xf, BPredUnit 99
all unchanged; broad downstream check green (Rename 84, ROB 59, Commit 65,
Dispatch 47, IQ 132, IEW 112, LSQParent 265, O3Control 45);
`cl_checker --fv-strict` clean on `ftq_cl.py`.

### F-41 [BLOCKING — found at L9b, FIXED 2026-09-21] A same-cycle constraint CYCLE prevented the v2 core from scheduling

**Found by:** L9b installing `FrontendV2` into `O3CoreCL`. **Verified independently
here**, and its bisection corrected.

**Symptom.** `O3CoreCL` on `FrontendV2` **elaborates** fine but `apply()` raises:

```
UpblkCyclicError: update_once blocks are not allowed to appear in a cycle.
 - up_backward_bus (@update_once in 'top.control')
 - up_dispatch (@update_once in 'top.frontend.decode')
```

**Why a frontend-only test cannot see it.** `elaborate()` passes; the failure is
a *scheduling* error raised by `DynamicSchedulePass` at `apply()`, and the cycle
only closes once `O3ControlCL.up_backward_bus` is in the hierarchy. `FrontendV2`
alone elaborates **and** applies cleanly. So this is invisible to L9a's tests —
which is why L9a shipped green and L9b hit it immediately.

**The cycle (diagnosed here; the agent's bisection was incomplete).** L9b
suspected `frontend_cl.py:981` `M(s.backward_ctrl) < M(s.call_decode_bc)` and
said removing it made the core elaborate. **Removing that edge does NOT fix it** —
reproduced: the same `UpblkCyclicError` persists with the edge gone. The actual
loop needs all three legs:

1. `decode_cl.py:2755` — `M(s.backward_ctrl) < U(up_dispatch)` (decode's own edge;
   present in v1 too, and harmless there),
2. `FrontendV2` — `s.decode.decode_bpu_correction //= s.decode_bpu_correction_sink`
   plus `M(s.decode_bpu_correction_sink) < M(s.backward_ctrl)` (`frontend_cl.py:977`),
3. `DecodeCL.up_dispatch` **calls** `decode_bpu_correction`
   (`decode_cl.py:2238-2243`) — the closing leg that makes it a loop.

So `M(sink) < M(backward_ctrl) < U(up_dispatch) < M(decode_bpu_correction) = M(sink)`.

**Why v1 is immune.** v1's `FrontendCL` routes the decode→BAC correction
differently — it does **not** interpose a `decode_bpu_correction_sink` CalleeIfcCL
between decode's caller port and BAC's `bac_backward_ctrl`. The same edge injected
into v1's `FrontendCL` is harmless (verified: the v1 core elaborates with it). So
the defect is specific to `FrontendV2`'s correction routing.

**Fix directions (owner: L9a's `FrontendV2` / `decode_cl.py`; NOT the core):**

- **Drop leg 2's `M(sink) < M(backward_ctrl)` edge** and let the sink be a pure
  same-cycle buffer — the correction is consumed by the *core's* backward-bus
  dispatch, not by decode's `up_dispatch`, so the edge may be unnecessary. Needs
  a check that the correction still lands in the right cycle.
- **Re-route `decode_bpu_correction`** to a CallerIfcCL the **core** drives
  directly (as v1 does), removing the sink from the loop entirely.
- **Split decode's `up_dispatch`** into a phase that calls the correction and a
  phase that consumes `backward_ctrl`, with `U(phase1) < U(phase2)` — the
  `UpblkCyclicError` remedy the project already uses (pymtl3-modeling Trap #15).

Recommendation: the second, because it restores v1's proven routing rather than
adding a phase split that the CL model does not otherwise need.

**LANDED FIX (2026-09-21) — leg 2's EDGE is cut; the sink stays.** The first
attempt went further and deleted `decode_bpu_correction_sink` entirely, binding
Decode's CallerIfcCL straight to `s.backward_ctrl`; **that is wrong** —
`backward_ctrl` is a `BackwardCtrlBus` callee whose body reads
`bc.commit_info[tid]`, and a `DecodeBPUCorrectionReq` has no `commit_info`, so 4
FrontEnd tests died with `AttributeError: 'DecodeBPUCorrectionReq' object has no
attribute 'commit_info'`. **Final shape (v1's routing exactly):** the
`decode_bpu_correction_sink` CalleeIfcCL is **kept** (Decode's correction lands in
a same-cycle single-slot buffer that `_forward_bac_bc_from_backward_bus` — the
`backward_ctrl` body — merges into the BAC bus, v1's merge point verbatim), and
`s.bac_backward_ctrl` is an **alias of `s.backward_ctrl`**. Only the two edges
`M(s.decode_bpu_correction_sink) < M(s.backward_ctrl)` and its `.rdy` twin are
**removed**: v1 carries no such edge (its only sink edge names the unrelated,
externally-driven `bac_backward_ctrl` port), and without them the loop
`M(sink) < M(backward_ctrl) < U(decode.up_dispatch) < M(decode_bpu_correction) =
M(sink)` has no leg 2 and cannot close. Legs 1 and 3 are untouched and harmless,
exactly as in v1. Losing the same-cycle merge race costs nothing — the slot is
cleared only by its consumer, so the merge happens one cycle later instead — and
that tolerance is precisely why v1 is immune. `O3CoreCL` now builds `FrontendV2`
(was `FrontendCL`), and its six former `U(...up_bpu_comb)` edges are re-pointed at
`s.frontend.bac.bpu.up_process`. **Verified:** `O3CoreCL` + `FrontendV2` now
elaborates **and** `apply()`s (was `UpblkCyclicError`); the first three
`Testbench/test_o3_core_v2.py` scaffold tests pass (markers removed); `FrontEnd`
89 and every other block baseline hold; `cl_checker --fv-strict` clean on all
three touched files. **The ELF still does not pass — that is F-42, now
root-caused to the BTB v2 rather than to this cycle.**

### F-42 [STALL — ROOT-CAUSED 2026-09-21; the "wrong-path commit" description was FALSIFIED twice] v2 livelocks because `ftq_is_branch` is never 1

**Found by:** L9b's v1-vs-v2 commit-PC stream diff. **Re-measured and ROOT-CAUSED
2026-09-21, on the F-41-fixed core** (no sink-edge patching). Both earlier
descriptions were wrong.

**Correction 1 — it is a STALL, not a wrong-path commit, and the numbers in the
original entry were fabricated-ish (measured wrong).** `0x800005fc` **never
appears in the v2 commit stream at all.** v1 and v2 are **identical through
commit #386**; v2 then stops. **384 unique commit events, then 0 further commits
across 34 000 cycles**; the last commit is `0x80000598`, the loop back-edge
`bne tp,t0,0x8000057c`. (v1: 473 events, halt `exit=1` at 1837–2453 cycles —
the number varies run to run, as the 2026-09-15 yardstick says cycle counts do.)

**Correction 2 — the FIRST divergence vs Spike is `#38` and it is PRE-EXISTING.**
Spike traps `csrwi mnstatus` at `0x800000e0` as an illegal instruction (the model
implements no such CSR) and resumes at `0x800000e4`; **v1 diverges at exactly the
same instruction, in exactly the same way**. So it is not F-42. F-42 is a pure
v1-vs-v2 divergence, and v1 ≡ v2 over the entire pre-stall stream.

**ROOT CAUSE — `BPredUnitV2CL` never sets `ftq_is_branch = 1`.** Measured on this
ELF: v1's FTQ head carries `is_branch=1` at **33** FT boundaries; **v2 at 0** —
v2 predicts no taken branch at all. The chain, each step traced:

1. BTB v2's window read returns records whose **`valid` is False** (all-zero
   valid set), so in `BAC._generate_fetch_target` `n == 0`.
2. `n == 0` ⇒ `predict_ft` takes its `count == 0` early return
   (`bpred_unit_v2_cl.py:773`, `terminal_idx = -1`, `pred_target = 0`) ⇒ BAC takes
   the **window-edge arm** with `is_branch = n > 0 = False`, and every FTQ insert
   carries `ftq_is_branch=0`.
3. Fetch's mark ① `end_of_bb = is_exit and ftq_is_branch`
   (`per_thread_fetch_cl.py:1942`) therefore **never fires** ⇒ **no committed
   instruction ever carries `end_of_bb`** (v2: 4 eob events, all at `bb_idx == 0`
   — the reset value — and all suppressed by BAC P1; v1: 158, covering every BB).
4. `_do_update`'s `if ev.bpu_update_tgt_end:` release never runs ⇒ **the head
   hist row is never released** (`hist_buf._state_head[tid]` stays `0`,
   `free_head` stays `INVALID`, `_state_rel_commit`/`_state_rel_squash` stay 0).
5. `hist_is_full()` is therefore permanently True (32 allocs == `cfg_depth` 32) ⇒
   `predict_ft` returns its **TRUE-backpressure** response (`hist_full=1`)
   forever ⇒ BAC P2 re-issues the same `bacPC` and emits nothing ⇒ **livelock**
   (measured: `bacPC` frozen at `0x8000057c`, `pred_ft=792` frozen).

**Why the squash path cannot be the release source** (so this is *not* merely a
second F-40-shaped self-recovery hole): the release candidate is
`ev.bb_idx == hist.head(tid)`, and the only producers of an `end_of_bb`-marked
commit event are the normal-commit path (`commit_cl.py:2015-2018`) and the type-1
corrective path (`commit_cl.py:1059`, `rob_set_end_of_bb`). **`BB_0` is only ever
committed normally**, in v1 and v2 alike (its FT boundary is `0x80000040`, after
3 taken `beq`-to-`write_tohost` branches at `0x8000000c/0x14/0x1c`, i.e. long
past). The hardware design is that `BB_0`'s release comes from a *committed*
`end_of_bb` instruction; `ftq_is_branch=1` is exactly what v1's BTB supplies and
v2's does not.

**Fix owner: `btb_v2_cl.py` / `bpred_unit_v2_cl.py`** (BTB v2 membership:
`record.valid`/`offset` as read back from the window, or the BAC `count == 0`
early return). **NOT another layer's block, NOT the squash range, NOT a Commit
producer.** Reported, not fixed — outside this task's scope.

**Acceptance consequence.** `rv64ui-p-add` does **not** reach `exit_code == 1` on
v2, and because the failure is now a *stall* the 200k-cycle tests each take ~9
minutes instead of finishing early — which is why the five dependent
`xfail(strict=True)` markers stay in place (their reasons now name F-42).
`FrontendCL` stays (no ELF passes on v2 yet).

### L9b outcome (verified): `FrontendCL` correctly NOT deleted

Per the ordering rule, the agent got the core elaborating but **never reached
`exit_code == 1` on v2**, so `FrontendCL` was left intact and green —
**avoiding the L9a attempt-1 error** of deleting v1 before v2 worked. `O3CoreCL`
was reverted to pristine v1 after probing. Tree verified restored:
`o3_core_cl.py` clean, `frontend_cl.py` `+411/−0` only. New
`Testbench/test_o3_core_v2.py` (8 tests, all RED) retained as the L9b acceptance
scaffold.

**Obstacle 1 resolved, with an honest finding.** The five
`U(iq.*.up_fu_nack) < U(bpu.up_bpu_comb)` edges were re-pointed to
`s.frontend.bac.bpu.up_process` (v2's only BPU `@update_once`; it drains
`_pending_squash`/`_pending_update`/`_pending_predict`). The agent's further
claim — that the v1 anchor was a **no-op** and the documented hang **cannot**
return in v2 — checks out on inspection: `up_fu_nack` is a documented no-op marker
(`int_iq_cl.py:1085` is `pass`), and `BPredUnitV2CL` has no
`fu_nack`/`wb_nack`/`_state_update_fsm_active` at all, so the "update-walk FSM
stalls the frontend forever" mode is structurally absent. **No seed-sweep evidence
exists** for it, because the sweep could not run (the core does not schedule) —
correctly reported as absent rather than claimed.

**Baselines held:** FrontEnd 89, Testbench 108 pass + 8 RED (L9b's), FTQ 153,
Fetch 205, Decode 115, BPredUnitV2 183+1xf, BACV2 72, BAC 72+24xf, BPredUnit 99,
Rename 84, ROB 59, Commit 65. `cl_checker --fv-strict` clean on all four files
touched or exercised.

### F-43 [SPEC METHODOLOGY — found in review] "Unchanged from v1, restated" is a pointer, not a specification

**Found by:** the user asking whether the BTB install condition is documented in
the v2 spec, with the standing rule that *"the v2 spec should be self-contained,
not just refer to v1 spec."* Auditing the whole BPU v2 spec against that rule
found **two sections that deferred a BEHAVIOUR to v1** while reading as though
they specified it.

**This is the root cause of the arc, not a style nit.** Every functional defect
in this v2 effort was a rule that existed only in v1's *code* and was never
written into v2:

| Defect | Rule that was never written down |
|---|---|
| the BTB install was **entirely missing** (F-42) | §3.5 said "observed-taken gating" — and nothing about where the install happens |
| the direction-counter gate (conditions 6–7) | §3.5 mentioned the env knob but not the `counter >= 2` rule or its image |
| `trained[]` (F-37) | the one-update rule was "the mode is the routing", stated nowhere |
| the `condBbIdx` snapshot read | named in v1's code comment, not in v2 |

**The discriminating test** — and the one worth applying to future spec review —
is whether a deferral phrase is attached to a **signature** or a **behaviour**:

- *Signatures enumerate themselves and defer safely.* "RAS ports unchanged from
  v1 §1.6.1" is fine **because the port list follows immediately**. Same for
  §1.6.4 iPred, §2.5's target priority (the rule *is* the one-line sentence), and
  §1.6.2's index rule (the formula is written out for both predictors).
- *Behaviours do not.* "RAS correction … (v1 §3.4 Step-5 table **verbatim**)"
  names a four-case table and reproduces none of it. "§4.6 … unchanged from v1
  **unless noted**" gives no way to know which v1 edges were dropped.

**Verified fix — four sections rewritten:**

1. **§3.5** — the admission rule as a **six-row normative table** (observed-taken
   outer conjunct; `cfg_update_btb_at_squash`; uncond/call; the non-conditional
   class list; direct conditionals; the port-free condition), plus the polled-port
   loss semantics and the `inst_size` convention.
2. **§3.4 step 6** — the RAS correction in full: only on taken; call →
   `ras_push(pc + inst_size)`, return → `ras_pop()`, else nothing; why not-taken
   needs no correction (step 5 restored to Z's own pre-prediction checkpoint);
   that it allocates and writes back `rasCkIdx`. **Plus why v1's four `rasBbIdx`
   cases have no v2 counterpart** — v2 has no `rasOwnAlloc` per-branch ownership
   flag (a row owns what it points to, §2.1), so v1's Cases 2/4, which existed
   only to keep an *inherited* idx from being corrected twice, are structurally
   absent.
3. **§4.6** — retitled *"NORMATIVE — the complete list"*, with the finding that
   **v1's spec has no scheduling-edge section at all**, so "unchanged from v1"
   referenced something that never existed (the edges were inherited from v1's
   *code*). Adds the **parent-level edge `U(bac.up_tick) < U(bpu.up_process)`**
   called out as required, with its seed-divergence evidence (F-41).
4. **§1.2** — the claim that `_last2byte_key` "accepts the raw byte size
   alongside" the enum, now false since the dual convention was removed
   (F-44 below).

**Audit result:** the spec now states every rule it expects an implementer to
follow. The three remaining "unchanged/as v1" mentions were checked individually
and are self-sufficient (the rule is present; the cite is provenance).

### F-44 [SPEC + CODE — user-directed] `inst_size` unified to the 0/1 enum

**User ruling:** *"unify all locations to use inst size enum of 0/1 to indicate
2 and 4 bytes."*

The v2 model had **two** conventions tolerated at every key derivation — the
`_last2byte_key` helpers in `bpred_unit_v2_cl.py` and `gshare_v2_cl.py` both
accepted the enum *and* a raw byte size (4 or 2), inherited from v1's helper
(`bpred_unit_cl.py:95-109`). That is the same "one convention, two
interpretations" shape as the `br_type` collision (F-32) and the F-23 index trap,
so it was removed:

- `_last2byte_key` (both files) now takes the enum only: `sz = 4 if inst_size
  else 2`, with no raw-size branch.
- **`_size_bytes` was defined TWICE, identically** (`bpred_unit_v2_cl.py:220`
  and `:227`) — collapsed to one, and documented as **the only** enum→bytes
  conversion, existing solely for address arithmetic.
- The **redundant `_sz` round-trip** in the install gate
  (`1 if _size_bytes(inst_size) == 4 else 0`) is removed, and the same
  round-trip in the `_make_btb_update_req` builder is now `inst_size=inst_size`.
- **Audit:** the only two surviving `_size_bytes` calls are `pc + size`
  (RAS push return address — `:943`, `:1350`), which is the legitimate use.
  Every key / hash / index path consumes the enum directly. `grep` for the
  dual-convention pattern across all four v2 files returns nothing.

**Spec §1.2 corrected** to state the enum is the *only* v2 convention.

### F-45 [CONVENTION BOUNDARY — found by re-measuring, user-directed] `bc_misp_inst_size` carried RAW BYTES into the enum field

**Found by** instrumenting the BTB install path after the F-44 unification and
dumping the actual requests. Two of the ten installs for `0x80000000` came
through with `inst_size = 4` — **not a valid enum value** (the enum is 0/1).

**The boundary.** Two producers feed `bpu_squash_inst_size`, and they used
different conventions:

| Path | Field | Convention |
|---|---|---|
| decode-origin (`decode_cl.py:1680`) | `dec_bpu_inst_size` | **enum** — `0 if fd_inst_size == 2 else 1` ✓ |
| commit-origin (`commit_cl.py:1088`) | `bc_misp_inst_size` ← `robhi_inst_size` ← ROB `entry.inst_size` | **raw bytes** (4) ✗ |

Both land in `bpu_squash_inst_size`, which the BPU consumes as the enum (§1.2).

**Why the ROB side must stay bytes.** `commit_cl.py:2053/:2135` uses
`robhi_inst_size` for address arithmetic (`head.robhi_pc + head.robhi_inst_size`),
so it is correct as a byte count. The conversion therefore belongs at the
**BAC boundary**, where the byte domain first meets the enum domain — not in the
ROB.

**Consequence of the leak.** `4` reached `_make_btb_update_req` → the BTB
record's `inst_size`, which is a **1-bit** field: `_u1(4) == 0`, so a 4-byte
branch was recorded as **2 bytes** and filed in the **wrong window slot** on
lookup. A second-order effect: with F-44's enum-only `_last2byte_key`
(`sz = 4 if inst_size else 2`), the raw `4` computed the right *size* by
truthiness, which is why the defect was invisible in the key path and only
showed in the record.

**Fix (user ruling: unify to the enum).** A new `_size_bytes_to_enum(nbytes)`
in `bac_v2_cl.py` — the inverse of `_size_bytes`, and documented as **the only
place a byte count becomes the enum** — converts at the commit-origin payload
construction. Verified: all ten install requests now carry `sz=1`.

**Regression guard:** `TestInstSizeConventionBoundary` in `BACV2`
(`test_a_commit_origin_corrective_converts_bytes_to_the_enum`,
`test_a_two_byte_branch_converts_to_zero`). Both were **proven to bite** by
reverting the fix (2 failed) and restoring it (pass).

### `br_type` — audited, ALREADY unified (no change needed)

Checked because F-32's collision suggested a wider problem. It is not wider:
`branch_type` / `br_type` is **the landed `BranchType` enum on every
component** — the interface audit found one field pair per hop
(`fd_inst_branch_type`, `dr_inst_branch_type`, `ri_inst_branch_type`,
`robhi_branch_type`, `bc_misp_inst_branch_type`, `bpu_squash_branch_type`,
`dec_bpu_branch_type`, `ras_commit_br_type`, the two iPred fields, and the two
BTB v2 fields), all `int` carrying the same enum. **No private branch-type
table survives in the v2 model** (the only `*_TYPE_*` constants left are
`SQUASH_TYPE_BULK/CORRECTIVE`, a different and legitimate enum).
**F-32 was L1's private numbering, already fixed** — it was never a
cross-component disagreement.

### F-46 [CONVERGENCE — measured, still live after F-44/F-45] The BTB is starved, not mistyped

**Re-measured after both `inst_size` fixes: unchanged.** 9 records installed,
first at cycle 9, then a **619-cycle gap**; **2** FTQ heads with `is_branch=1`
(v1: 33); `hist_buf` head stuck at 0. So conditions 6–7 were **never** the
convergence cause (6 was dead code), and the convention bugs — while real and
now fixed — are **not** it either.

**What the counters say.** `predicted_ft: 634`, `rel_squash: 1`, and **zero
mispredict counters**. Almost nothing mispredicts because almost nothing is
*predicted*: 9 BTB entries cannot cover a test with 33 branch boundaries, and
`predicted_ft` counts FTs formed, not branches predicted.

**The structural reason.** Installs happen **only on correctives**; correctives
only on mispredicts; mispredicts only on branches **already in the BTB**. So the
population can only grow through the mispredicts of an already-populated BTB —
a bootstrap that cannot start from empty. v1 reaches 33 boundaries on the same
input, so v1 has a route v2 lacks; **that route is the open question**, and it is
a comparison task with v1 as a clean oracle.

**Recorded, not fixed** — the next step is to find how v1 bootstraps its BTB.

### F-47 [ROOT CAUSE — measured] The stall is `hist_buf`/`ckpt` exhaustion from unreleased rows

**User ruling that framed it:** *"prediction stall can only occur by resource —
e.g. hist buf, ckpt, or FTQ full."* Correct, and measuring the pools names the
stall exactly:

```
hist_buf:   is_full=True   depth=32      <- exhausted
cpred ckpt: is_full=True   depth=32      <- exhausted
FTQ:        is_full=False  count=0       <- drained, not the constraint
bacStatus:  Running
bacPC:      0x8000049c                   <- frozen
```

Both `hist_buf` and the cpred checkpoint pool sit at **capacity (32/32)** because
the rows are allocated and **never released**. `predict_ft` therefore returns its
`hist_full` backpressure response forever, BAC holds `bacPC` and emits nothing,
and the core stops at 304 commits. **FTQ is empty** — it drained, because nothing
new is being produced; it is not the constraint.

**The release chain, each link measured:** the row is freed by `_do_update`'s
`if ev.bpu_update_tgt_end:` (BPU §3.3), which requires a committed instruction
carrying **`end_of_bb`**. Fetch sets mark ① as `end_of_bb = is_exit ∧
ftq_is_branch` (delta §2.1). So `ftq_is_branch = is_branch` from BAC is the
root — v2 produces **2** FT heads with `is_branch=1` against **v1's 18**.

**And the v2/v1 BB-end condition differs — recorded per the user's note.**

| | v1 (`bac_cl.py:911`) | v2 (`bac_v2_cl.py:668`) |
|---|---|---|
| `ftq_is_branch` source | `branch_found` — a **BTB hit** in the scan | `is_branch = n > 0` — the **member count**, or `True` on a terminal |
| terminal case | `branch_found` (BTB hit) | `term >= 0` → `is_branch = True`, `branch_taken = True` |
| no-terminal case | n/a (v1 has ≤1 branch/FT) | `is_branch = n > 0`; window edge |

**The v2 rule is the ADR-0047 semantics (R1): an FT ends the BB when it has ≥1
BTB-resident member, or when it has a predicted-taken terminal.** That is
*deliberately* different from v1's "the FT exited on a BTB hit" — but it means
v2's `is_branch` is **gated on MEMBERSHIP**, i.e. on BTB residency. With few
members installed, `n = 0` for nearly every FT, `is_branch = 0`, no `end_of_bb`,
no row release, pool exhaustion. **The two defects compound: the install
starvation (F-46) causes the `is_branch` starvation (this finding), which causes
the resource stall.**

**Correction to F-46's framing — my "cannot bootstrap from empty" claim was
wrong.** I had measured v1 with a spy bound to the wrong port and concluded v1
makes **0** installs. Re-measured correctly: **v1 populates its BTB normally — 21
live entries and 18 `is_branch=1` boundaries** on the same ELF, via the same
`cfg_update_btb_at_squash=true` corrective path. So the install path is not
structurally unable to bootstrap; **v2's version of it installs 9 where v1's
installs 21.** The bootstrap paradox was a measurement artifact, not a design
property.

**Open question for the dispatch:** why does the same corrective-only install
path yield 21 entries on v1 and 9 on v2? Candidates, to be tested not assumed:
the per-class admission differences (§3.5's class-only rule admits *more* than
v1, so not that), the number of correctives reaching the path (v1's `mispredicts:
21`, `cpred_btb_miss_redirect: 22` — v2's correctives are only ~10), or an
FT-formation difference suppressing the redirects that generate correctives.
Note the user's pointer: **an uncond branch should be installed at the DECODE
resteer** — a distinct event from the resolve-time corrective, and a plausible
source of the missing installs.

## 4. Rulings (round 2, authoritative)## 4. Rulings (round 2, authoritative)## 4. Rulings (round 2, authoritative)## 4. Rulings (round 2, authoritative)## 4. Rulings (round 2, authoritative)

**R1 — All-NT ending FT ends the BB at the aligned window edge.** An FT with
≥1 member terminates the BB; when no member is predicted taken the FT's `end_pc`
is the window edge, "which may not be a branch at all". So BAC §0's "ending FT =
FT with ≥1 member" is the correct BB-end definition and ADR-0047 §4's "a BB ends
at a predicted-taken branch" is stale. Evidence in F-1. *Retires F-1's rule
question; one restatement owed.*

**R2 — A corrective (BTB-miss) branch is promoted to inherit its BB and become
its BB end.** Z's commit releases R; `ANB←1` is for BB_{n+1}, the redirect
target. *Retires F-2; retires the head-gate fix; mark-② text owed for F-11.*

**R3 — Counter identity is the FT window base + the FT-relative member offset**;
the GHR image is the row's. (Recorded because it was the apparent content of
F-3; the actual gap was the event source.)

**R4 — RAS/iPred checkpoints allocate when the BB-end instruction is a
corresponding branch, train at resolve or commit, release at the BB-end
commit** — "similar to other cond branch". *Narrows F-4; §2.4 restatement owed.*

**R5 — The training event carries the FT offset of the branch, and squash takes
priority, cancelling the current cycle's prediction.** Insert happens when
prediction is not stalled ∧ FTQ not full, in predicted program order per thread.
*Narrows F-3; restates F-5; retires F-6's cross-cycle half.*

**R6 — Every FT has a valid `bb_idx` and a valid cpred ckpt; hist_buf and cpred
ckpt stay strictly 1:1.** I2/I4 restated. *Strengthens F-12; licenses §5's
derivations.*

**R7 — the `k_cnt` redesign (§5).** Accepted.

---

## 4b. Rulings (round 3, 2026-09-20)

**R8 — Folding reach.** All FT slots can be NT, so
`cfg_ft_max_branches` → `FT_SIZE/min_inst_size = 16`; a branch-dense microbench
becomes a required TDD anchor. See F-14.

**R9 — `rdy=False` ⇒ retry, never drop.** A dropped corrective is a bug, not a
policy (the register is written from the corrective's own H₀). See F-15.

**R10 — `k_cnt` is dropped** (already an interface deletion); only stale field
text remains. See F-14's knock-ons.

**R11 — The bitmap is row-resident.** Built on the BB's ending FT and written
to that FT's row at the ending-FT cycle; the next cycle's allocation writes a
fresh entry, so the previous BB's bitmap is untouched. See F-16.

**R12 — RAS/iPred allocation.** Allocate at the ending FT's cycle for a BB-end
call/return/indirect; **and** allocate on any corrective that needs a RAS/iPred
state change, **after** §3.4-5's truncation. See F-4/F-17.

**R13 — I-A holds:** a BB has exactly one member-bearing FT. See F-18.

**R14 — Type-0 anchor = `BPU.cur_bb_idx`.** See F-12.

**R15 — Assert, with the strictness at the BPU boundary.** No fallback and no
back-compat: unexpected cases assert or fail the simulation. Because the
Tolerant no-op is in the shared StorageManager, the v2 BPU asserts before
calling. **Reverses the round-2 `is_reachable` ruling** — the port is needed
again, as the assertion's input. See F-19.

## 5. The `k_cnt` mechanism and its redesign

### 5.1 What `k_cnt` is

**A register-reconstruction delta** — not a branch identifier, not a counter
index, not a training input.

**Definition** (BAC §0): per branch, derived at fetch attach,
`k_cnt = popcount(slots[0 : slot(pc)].valid)` — the number of BTB-hit leading
members *older* than this branch in its FT; 0 in branch-less FTs. Width 4 bits
= `cfg_ft_max_branches`.

**Function.** This is the price of one-row-per-BB (I1/I2): the row stores only
`H₀(BB)` and deliberately does *not* store the k bits the ending FT pushed. When
a corrective must restore the register to the state some branch's resolution
implies, it needs the distance — that is `k_cnt`:

```
g' = (H₀ << (k_cnt + 1)) | taken
```

**Why it is exact.** Leading members are *by definition* conditionals predicted
**not-taken**, so every bit they push is 0. The live register at any branch's
own predict is therefore the stored image shifted by that branch's `k_cnt`:

```
live at Z's predict = (H₀ << k_cnt_Z) | 0^{k_cnt_Z}
```

— exactly the value Z indexed its counter read with. Appending Z's resolved bit
gives the formula, with the `0^{k_cnt_Z}` term supplied **implicitly by the
shift** rather than stored. So one stored `H₀` plus one 4-bit integer
reconstructs the register exactly at any branch of the BB, with no per-member
checkpoint and no per-FT snapshot. **The load-bearing assumption is the
all-zeros**: a 1 pushed by an older member would be replaced by a fabricated 0
in the shifted result. That is precisely why the formation rule makes a taken
cond a *terminal* and restricts leading members to predicted-NT conds (I-B
below).

**Uniform across the cases that need it.** `popcount(slots[0:slot(Z.pc)].valid)`
counts the *resident* members older than Z's slot position, and never depends on
Z being resident — so the same expression is correct whether Z is a leading
member, an interior BTB-miss branch, or the FT's terminal. **Correction to a
round-1 claim:** `k_cnt` does *not* drop out for the BB-end (BTB-miss) case. Z
sits after its BB's leading members, so `k_cnt_Z` comes out as that BB's member
count `k_n` — which is required, since Z's predict-time register was already
`H₀ << k_n | 0^{k_n}`.

### 5.2 The redesign (R7, accepted): store the bitmap, derive `k_cnt`

**Row payload:** the BB row gains `{ft_wbase, ft_bitmap[16]}` — 16 bits,
**valid-only** (bit *i* = "slot *i* holds a BTB-hit member"; the pushed bits are
implied by I-B). Written at the **ending FT's predict** via the existing
`hist_write_entry` (`bpred_unit_cl.py:921`; SM applies allocs before
`write_entry`s, so the ordering is safe; `alloc` writes a fresh entry, so row
reuse cannot leak stale bits).

**Consumer:**

```
ft_off = (pc - row.ft_wbase) >> 1      # guard: align_down(pc) != ft_wbase ⇒ 0
k_cnt  = popcount(row.ft_bitmap[0 : ft_off])
```

This is the same expression BAC §0 already gives, computed late from data the
row carries, instead of carried on every event.

**Why it is sound — the invariants the spec must state:**

| # | Invariant | Why it holds / what it buys |
|---|---|---|
| I-A | at most one member-bearing FT per BB | BAC §0: "BB = its leading branch-less FTs + exactly one ending FT" ⇒ the pushed sequence is one FT's leading 0s (+ optional terminal 1) |
| I-B | every member below a branch's offset pushed 0 | leading members are predicted-NT conds by construction; a taken cond is a terminal. **Load-bearing**: with the valid-only bitmap a violation is *silent* — it surfaces as a wrong counter index, not an assert |
| I-C | the bitmap is a **predict-time snapshot**, never re-derived | deriving it from the BTB at commit would be wrong whenever the BTB is retrained between predict and commit — the bits *pushed* are what the row must describe |
| I-D | `align_down(pc) != ft_wbase ⇒ k_cnt = 0` | the branch's BB has no members in its window; its pushed bits live in another row |
| I-E | row reuse is safe | `alloc` writes the entry, so a freed/re-allocated row starts empty; no stale bits survive |

**Case check** (all against the formula, now computed late):

| Case | Result |
|---|---|
| BTB-miss Z in a leading branch-less FT, same window | prefix all-invalid → 0 ✓ |
| BTB-miss Z in a leading branch-less FT, other window | guard → 0 ✓ |
| BTB-miss Z **interior** to the ending FT | real leading count ✓ — **this is the v1 defect case**: Z trained at the leading branch's GHR |
| Over-cap split (`cfg_ft_max_branches`) | two FTs share a window, each with its own row and bitmap marking only its own members; prefix still correct ✓ — and this independently **requires** F-9's absolute slot indexing, since a sibling FT's bits live in a different row |

**Interface payoff (accepted).** `k_cnt` is deleted from `squash_req` (BAC §1.4)
and `bc_k_cnt` from the tick bundle (§1.5); `train_size`/`ft_off` are deleted
from `update_req` (§1.3). All are derived at BPU from `(row, pc)`, and `pc` is
already on both events (`bpu_squash_pc`, `robhi_pc`). The events become
**smaller** than v1's, and no Commit- or Fetch-side producer is ever needed.

**Cost.** +`ft_wbase` and +16 bits per row; one extra row write path per BB
(`hist_write_entry`, already wired). A 32-bit valid+taken bitmap was considered
— it would remove the dependence on I-B for the register math and make an I-B
violation assertable — and was **not** taken.

**Still open after R7:** the commit-mode event shape (F-3) — a per-retiring-member
event carrying `{bb_idx, pc}`, identified via the bitmap, plus a trained-at-
resolve guard.

---

## 6. What is owed — the closing punch list

### 6.1 Spec-text rule edits (BAC / BPU only)

1. **F-4 / F-17** — BPU §2.4: restate the sub-predictor table as **BB-end**
   (not terminal), per R4; **§3.4 step 6**: state that the corrective's RAS/iPred
   re-apply **allocates**, and that the alloc lands **after** §3.4-5's
   truncation; §1.6.3/§1.6.4: ≤1 slot per row, −1 miss sentinel, truncate at
   the *stored* `idxCkIdx`.
2. **F-5** — BAC §3.3: write the FTQ insert order explicitly (evaluate →
   insert → advance `bacPC` → FTQFull) and add the entry test.
3. **F-6 (intra-pass)** — BPU §1.6.2/§3.4: make `squash_to_req` truncation-only
   (preferred) or state the intra-`up_process` order.
4. **F-7** — BPU §3.7: seed both `_state_ghr` and `_next_ghr`.
5. **F-15** — BAC §1.4: `rdy=False` ⇒ retry, never drop; a backpressure-dropped
   squash is a bug.

### 6.2 Doc / interface edits

6. **F-8** — §2.1/§3.1: the normative snapshot line; **"the row supplies its own
   BB's H₀"** as the consumer rule; §9: supersede ADR-0047 §5's payload wording.
   *I1 itself stands unchanged (the round-2 residue claim is retracted).*
7. **F-9** — BAC §1.1 / BPU §1.1: `slots[]` absolute-vs-FT-relative fill rule.
8. **F-12** — BAC §1.2/§1.3/§3.2: anchor = `BPU.cur_bb_idx`; delete the
   `ftq_anchor_idx` read as a type-0 source; state the `bb_idx ≥ 0` contract.
9. **F-14** — delete BPU §1.4's `k_cnt | 4` row and BAC §1.5's `bc_k_cnt`;
   rewrite BAC §9's cap row (cap = 16; derived local = 5 bits) and mark A-2
   dead at the default.
10. **F-19** — BPU §2.2: keep `is_reachable`; §3.4/type-0: assert instead of
    early-return.

### 6.3 Owed restatements

11. **F-1** — BAC §1.1: `ftq_is_branch` = "this FT ends the BB".
12. **F-2** — BPU §3.3/§3.4: mark ② at Z's commit even though attach marked
    nothing; `release_head` on a non-head `ev.bb_idx` is unreachable-not-leaking.

### 6.4 Cross-block spec work (beyond these two documents)

13. **F-10 (decode half)** — Decode's NT-member rules (Case-1/Case-2
    re-derivation for a predicted-NT leading member carrying a live `bb_idx`).
14. **F-3** — the Commit-side per-retiring-member emit + trained-at-resolve
    guard. Note the CL model retires **1/cycle** (`rob_retire_count = 1`,
    `commit_cl.py:1972-1978`) with one `doneSeqNum`/`bb_idx`/`end_of_bb` set per
    cycle, so a per-member emit is a **genuine new mechanism**, not a re-gating
    of an existing one.
15. **F-13** — restate the `update_predecode` deletion justification.

### 6.5 Then

16. Fold R7/R11's row fields (`{ft_wbase, ft_bitmap}`), I-A…I-E and the
    derived-`k_cnt` recipe into BAC §0/§1.1/§2 and BPU §2.1/§3.3/§3.4; add the
    FT write-path, the ending-FT construction cycle and the guard to the TDD
    anchors (ADR-0047 §12) — including **an I-B violation test** (a taken cond
    must be a terminal, so no member below an offset may have pushed 1) and the
    **branch-dense microbench** (R8).
17. Re-grill, then rewrite the v2 plan-set — the 2026-09-19 plan-set is marked
    do-not-implement and this review is its input.

---

## 9. F-48 … F-52 — the last-2-byte convention and the req-4 release chain (2026-09-22)

### F-48 — the BTB offset convention was stated as START; it is LAST-2-BYTE

**Finding.** Every spec site derived the branch address from the record's
`offset` as `pc = window_base + 2*offset` — i.e. treated `offset` as the branch
**start** slot. The ruling (user, 2026-09-22) is that **the BTB is indexed,
tagged, allocated and installed at the branch's LAST-2-byte address**, so
`offset` is the **last-2-byte** slot and the start is `l2b − (sz − 2)`.

**Why it was invisible.** Both conventions fit 16 bits and both yield a
plausible `end_pc`, so nothing failed loudly. The divergence is exactly one slot,
and only for a 32-bit branch (or a 16-bit branch on a 4-byte boundary).

**Arithmetic (verified, exact equivalence for `end_pc`).** With
`l2b = (pc + sz − 1) & ~1 = pc + sz − 2`:

| pc | sz | start-slot `end` | last-2-byte-slot `end` | truth |
|---|---|---|---|---|
| `0x1004` | 4 | `0x1008` | `0x1008` | `0x1008` |
| `0x1006` | 4 | `0x100a` | `0x100a` | `0x100a` |
| `0x1004` | 2 | `0x1006` | `0x1006` | `0x1006` |
| `0x1000` | 4 | `0x1004` | `0x1004` | `0x1004` |

`2*offset_l2b + 2 == pc + sz` identically. **So the FT end is NOT a latent bug —
it is the same address either way.** What the convention buys is that the
end-pc site needs **no `inst_size`**: one formula for all four branch classes and
both sizes, unable to disagree with the key it was derived from.

**Ruled and applied (spec).** BAC §0.2 is new (the normative convention, stated
once); `ftq_end_pc` now reads `window_base + 2*offset + 2`; the BPU records row,
the `keys[i]` derivation, the `train_req` key row, and the delta spec's
`slots_valid` wording all converted. All predictor keys/indexes are at `l2b`
(ADR-0018/F-23) — unchanged in substance, now stated over the same address.

**Open (flagged, NOT ruled).** The BTB's *capacity* accounting — `_wants_slot`
and the per-set shared pool, where `needed <= cfg_slots` — is a BTB-internal
concern distinct from the address convention. Under last-2-byte addressing a
fully-consumed window's last-2-byte slot lies **outside** the window, which
raises a question about pool depth that this ruling does not settle. Carried as
a §6 open item, not folded into the convention.

### F-49 — the stall is the RELEASE GATE, not the ending-FT rule

**Finding (measured, two analyzers, cross-checked at two points).** On
`rv64ui-p-add` (12 000 cyc): BAC drives `tgt_end=1` **12×**; the BPU receives
`tgt_end=1` **12×**; `release_head` fires **1×**. 11 of 12 reject on
`bb_idx != head` with `row_valid=True` throughout; `head` pinned at **0**; every
rejecting arrival carries `bb_idx` **> head** (19…31), never `<`.
`alloc=34 rel_commit=1 rel_squash=1` → 32 rows leaked; both pools 32/32; FTQ
empty; `bacPC` frozen; ~306–314 commits.

**`bpred_unit_v2_cl.py:1159-1160` implements the SUPERSEDED rule**
(`if ev.bpu_update_tgt_end: if ... == s.hist_head(tid)`). Its own comment
concedes *"a stale or unmapped target is a NO-OP, not a leak"* — that no-op **is**
the leak. Spec §3.3's `!=` rule is specified and **unimplemented**.

**This supersedes the earlier F-46/F-47 framing**: the ending-FT rule is real for
assertion A but is **not** on the critical path to the stall. Part 1 + its
feed-forward measured as non-load-bearing: Part 1 alone A 18/321 → 16/305;
Part 1 + feed-forward 392/775 (51%) `is_branch` — **still A=16/305, pools still
32/32, still stalled**. Part 1 is therefore **deleted by ruling** (I2/I3).

### F-50 — the propagation chain is faithful; the missing thing is VALIDITY

**Finding.** An earlier claim ("every hop defaults to 0") is **RETRACTED**.
Measured: **0 of 3690** Fetch-stamped instructions mismatch their own FT's
`ftq_bb_idx`; `commit.bb_idx` names the right FT, **314/314**. Fetch, Decode,
Rename, ROB, Commit all copy verbatim; `decode_cl.py:2051` is inert on v2.

What is absent is any way to say **"invalid"**: `fetch_cl.py:1221` (`else 0`),
`decode_cl.py:1182`, `rename_cl.py:792`, `rob_cl.py:2735` all substitute `0`, and
`0` is a legal allocated index. The FTQ is the only block with a correct sentinel
(`-1`, `ftq_cl.py:573`) and it is **discarded at `:1221`**; `_u8(-1) & 0xFF == 255`,
also legal. `bc_commit_bb_idx = [None]*max_threads` uses `None` for *"no commit
event"*, never for value-validity.

**Ruled:** `None` is the guard (I6). Verified hazard: `bpu_update_ifc.py:41`
does `_u8(self.bpu_update_bb_idx)`, which **raises** on `None`, and `from_dict`
coerces back to `0` — so the wire would reintroduce the bug. Round-trip tests are
required.

### F-51 — `cpred_squash_to_req` is wired and never called

**Finding.** `bpred_unit_v2_cl.py:509-510` wires it; **zero call sites**
anywhere in v2. The ckpt chain has no squash path — only commit-release — so
speculative checkpoints are never freed. v1 precedent: `bpred_unit_cl.py:2071`.
**Ruled:** implement + test via TDD (I4).

### F-52 — measurement-methodology corrections

- **"the `bc_commit_end_of_bb` producer never assigns"** is **FALSE**.
  `commit_cl.py:2018` assigns at indent 28, outside the `robhi_is_store` body
  (indent 32); no local shadows it anywhere in the file. Retracted by the
  analyzer that raised it.
- **"the mark is dropped on 11 of 12 commits"** mis-read its own probe: the mark
  arrives intact on all 12 and is evaluated against the wrong row. Withdrawn.
- **Assertion A denominators unreconciled**: 22/31 (row-transition form) vs
  22/313 (commit-stream form). Reconcile before quoting either.
- **New trap (4th probe-binding instance this arc):** running from
  `o3-block-tests/Testbench` silently loads **canonical**, not the
  `PYO3_PYMTL3_COPY` tree. Verify `[pymtl3] using COPY : <path>` prints.
  → belongs in `TRAPS.md`.

---

## 10. F-53 … F-56 — the merged state, and why the guard's green is degenerate (2026-09-22)

### F-53 — `!=` is RULED CORRECT; `< head` is an anomaly, not an escalation case

**User ruling (2026-09-22):** *"commit is in order, so the commit bb idx should
from old to young in order. keep !=."*

This closes D1. Because the commit stream is program-ordered, a row's commits
arrive before any younger row's — so `bb_idx` is **monotone non-decreasing** in
the commit stream, and `commit.bb_idx < hist.head(tid)` is not "the commit named
an older row legitimately", it is **an anomaly that assertion A must drive to
zero**. `!=` is therefore the correct release predicate *and* `<` is a defect
signal, not a reason to weaken the predicate to `>`. F-49's "overshoot" is
re-classified: the release is right, the 27 `<` events are wrong.

### F-54 — MERGED: Fix 1 + Fix 3 on canonical; verified by the main agent

Canonical now holds the §3.3 `!=` release rule + assertion-A counters (Fix 1/4/7,
`bpred_unit_v2_cl.py`) and the `None` validity guard (Fix 3, 18 files incl. the
`decode_rename_ifc.py` missing-import fix). Verified in the main agent's own shell:

```
HALTED=True EXIT=1 CYCLES=1821   RESULT: PASS        (v1: 1834; copies alone: 1841/1834)
alloc_total=78 rel_commit=53 rel_squash=11
assertion_a_violation = 27   assertion_a_unmarked = 24
```

Regression (per-directory — see F-56): BACV2 77, FTQ 163, Decode 115,
BPredUnitV2 205+1xf, Rename 84, ROB 59, Commit 65, FrontEnd 89, Fetch 208.

**Merge error, recorded:** the first merge copied only `pymtl3/o3/` and not the
agents' updated **test** files, producing 2 spurious failures (the Decode test
still asserted `dec_bpu_bb_idx == 0` where the fix makes it `None`). Both were the
main agent's omission. The `None` guard at `_do_update` was also added by the main
agent: Fix 3 correctly left it as a comment because the file was owned by the Fix 1
dispatch (cross-fix dependency honored).

### F-55 — the guard's XPASS is DEGENERATE; do not read it as req 4 satisfied

`Fetch/test_fetch_cl.py::TestAssertionANoBBLeftUnmarked` now XPASSes against its
`xfail(strict=True)` marker. **It is not evidence that req 4 is met.** Probed:

```
events: 470    distinct bb_idx seen: [0, 1, 2]    marked rows: [0, 1, 2]
```

The guard observes only **three distinct rows**, all marked, so "every superseded
row was marked" is **trivially satisfied on a 3-row premise** — while the BPU's
`assertion_a_unmarked = 24` counts 24 row *transitions*. The two are **different
measurements of different horizons** and must not be quoted interchangeably.

The marker is stale in **both** directions: it reports XPASS (marker wrong) *and*
its `reason` text describes the **old Part-1 plan deleted by rulings I2/I3**.
**Do not simply flip it to PASS** — that is precisely the "green test with the
defect latent" both implementers warned about. F-55's fix is to make the guard
measure the same thing the counter does, over a horizon that reaches more than
three rows.

### F-56 — harness facts confirmed this round

- **Multi-directory pytest from `o3-block-tests/` is broken** (conftest name
  collision, `ImportError: cannot import name 'make_ftq'`). Pre-existing; run
  **per-directory**. The validity agent proved the analogous 229-failure artifact
  reproduces on a *pristine* copy, so it is harness, not the merge.
- **`PYO3_PYMTL3_COPY` is not honored by block-test conftests** — recorded as
  **Trap #30** in `pyo3-debug/TRAPS.md`, verified empirically by the main agent
  (conftest resolves `../..` from its own `__file__`; `import o3.bpred_unit_v2_cl`
  from the Testbench dir loads canonical even with the variable set).
- **BACV2 baseline in the 2026-09-22 plan-set (74) is stale — measured 77.**

---

## 11. F-57 … F-61 — the A instruments are UNSOUND; three numbers WITHDRAWN (2026-09-22)

> **This section RETRACTS measurement claims made earlier in this document and in
> `BPredUnit_CL_v2_Block_Spec.md` §3.3 / `BAC_CL_v2_Block_Spec.md` §0.1. Read it
> before quoting any assertion-A number.**

### F-57 — `bb_idx` is a StorageManager SLOT, so index comparison is not an age test

**Finding.** The `hist` pool **reuses slot indices**: measured on `rv64ui-p-add`,
**82 allocations map onto 3 live indices** (index 0 allocated 17×, index 1 25×,
index 2 17×). A `bb_idx` is therefore a **free-list position, not a row age**.

**Consequence.** `assertion_a_violation` (`ev.bpu_update_bb_idx < hist_head(tid)`)
compares slot indices. It fires when a slot is *lower-numbered*, not when a commit
is stale. **Measured: all 27 hits are index artifacts** — in *allocation-epoch*
space `birth(cmt) ≥ birth(head)`, **0 genuine age inversions**, and 27/27 named
indices are `is_reachable` from the head. A sound epoch-space test finds
**0 premature releases**.

**First event (cycle 126, tid 0):** `ev.bpu_update_bb_idx=0`, `hist.head(0)=1`,
`hist_head_hi=1`, PC `0x800000d0`. The named row (slot 0, `ft_wbase 0x800000c0`)
is the head's **own successor** — *younger*, not older. Before that tick the list
was `head(slot 1)→tail(slot 0)`; the failure is an **index inversion**, not a
stale commit and not a head over-advance.

**F-53's premise is therefore FALSE as written.** The ruling ("commits are
program-ordered ⇒ `bb_idx` monotone non-decreasing") is **correct about the commit
stream** — independently quantified in allocation-epoch space: **up = 37/307,
down = 0, ties = 457/2896**. It is false about *slot indices*, which reorder. The
spec needs a **normative row-identity token** before A can be enforced as written.

**The spec already warned of this.** `BAC_CL_v2_Block_Spec.md:260`: *"`head.bb_idx`
is NOT a reliable 'oldest live row'"* — exactly the precondition §3.3's `!=`
rationale assumes.

### F-58 — `assertion_a_unmarked` is a DEAD INSTRUMENT

**Finding.** `_state_a_mark_bb_idx[tid]` is **never assigned from any event**:
`bpred_unit_v2_cl.py:1273` and `:1607` are both `_next_ ← _state_` self-assigns;
init is `INVALID`. So the predicate's third conjunct (`mark != last`) is
**always true**, and the counter degenerates into a plain count of **upward
row transitions** — using the *same index artifact* F-57 describes.

Its docstring (`:489`) claims it holds *"the bb_idx the last commit event carried"*.
It holds nothing. **`BPredUnit_CL_v2_Block_Spec.md` §3.3's definition of
`assertion_a_unmarked` ("a commit superseded a still-live row that its own commit
had not marked") describes nothing the code computes.**

**WITHDRAWN NUMBERS.** The following all rest on the dead instrument and must be
struck: "**22 of 31**" and "**18 of 32**" (BAC §0, plan §1), "**11–25**" (BAC §0.1),
"**24**" (F-54 / status board). None is a measurement of unmarked rows.

### F-59 — `assertion_a_overrelease` measures NOTHING about A

**Measured:** `freed & re-allocated = 358 / 2605`; `freed & NOT re-allocated =
0 / 2605`. Every hit names a row that was freed **and then handed to a newer live
row**. Separately, `0 of 495 / 3204` events name a row not on the live list. It
measures **index-reuse recency**. The field's own comment called it an
over-approximation; it is in fact *purely* the noise class, with no signal class
at all. **Delete or re-specify.**

### F-60 — the head is read through a 1-phase shadow, and that lag ITSELF releases rows

**Finding.** `head_method` returns `s._next_head[tid]`
(`storage_manager_cl.py:1070-1072`) — `_next_head` is **one update-phase behind**
`_state_head` (the SM commits `_state_head ← _next_head` at the edge, then
`_next_head` is re-derived in the following update phase). **Measured: 61 of 495
events read `next_head < state_head`.**

Because `release_head` takes **only `tid`** (it frees the list head *regardless of
argument*), the gate `bb_idx != hist_head(tid)` is the only thing aiming the
release — and it reads a lagging head. So releases are triggered by the SM's
pipeline lag, not by a commit. The release *operation* itself is sound
(**63/63 releases free the oldest live row**).

**Hard decision (needs a ruling).** (i) Gate the release on the 2-phase-lagged
head — sim-only, not RTL-equivalent, leaves A non-zero over longer runs; or
(ii) read the current head — needs a `@update_once` read of a child SM's
`_next_head` (cross-level / F-33 hazard) and must be paired with F-61.

### F-61 — the Fetch guard's degeneracy is a PROBE artifact, not a horizon bound

**Correction to F-55.** F-55 said the guard observes only 3 rows and called the
premise degenerate. That is the *symptom*; the cause is mechanical: the test
**breaks its loop on `dut.halted`**, and the BPU's `_pending_update` slot drains
only at `sim_tick`, so the post-halt flush is never observed.

**Measured (main agent):**
```
flush=0   : events=470   rows=[0,1,2]
flush=200 : events=575   rows=[0,1,2,3,9,10,11,12,13,14,15,16]     <- 3 -> 12 rows
```
So the guard is **fixable and non-degenerate once flushed** — it must measure the
same quantity the counter does, over a horizon reaching more than 3 rows.

### F-62 — `A == 0` is currently a "pools drained" artifact

**The plan's ordering is INVERTED.** Fix 4 (the instrument) was implemented against
a predicate that computes the wrong thing (F-57/F-58). On this workload form (1)
converges only when the head **freezes** (head 0 at 1868 cyc; head 12 at 7821 cyc).
So **`A == 0` must not be reported as a correctness result** until the predicate is
sound. Fix 2 must not be evaluated against it.

**Proposed sound instrument (both analyzer agents, independently, same shape).**
Per-index `state_freed`/`state_alloc` **counters** (depth = hist depth), so:

    violation  ⇔  bb_idx was FREED and NOT RE-ALLOCATED since
                  ⇔  freed_seen[i] ∧ (alloc_seen[i] older than freed_seen[i])

O(1) per event, scalar, no list walk, no signal-indexed array, one `@update_ff`
writer — synthesizable (an age token is the RTL form; a free-list-index compare
would be unsound in RTL too). Proven non-degenerate: names 12 distinct rows, and
flags exactly 1 on a constructed violation while reading 0 on real runs.

### F-63 — **REFUTED** by its own analysis dispatch: a cross-instance pairing error, not a defect

Instruction `0x800000d0` commits with `rob.bb_idx = 0` while its fetch attribution
is `fd_inst_bb_idx = 1` — a round-trip loss, **not** the FT-start filter and **not**
the BTB-end rule. Verified by the main agent with seqnum-matched ROB lookup (a
head-pointer read is off by one — the binding error this campaign has now hit five
times). Separable; its own dispatch.

---

## 12. F-64 — RESOLVED by user ruling: the predicate is LIST POSITION, not an age token (2026-09-22)

**User ruling:** *"there is no need for age based index. the position index works
with the `!=`. instead compare the commit bb idx with the next row be popped. may
be not the head, figure out the correct pointer to compare."*

**F-61's counter proposal is WITHDRAWN in favour of this.** No age token, no
per-index epoch counters. The investigation the ruling called for produced a
proof, not a fix:

**1. The row `release_head` pops IS the head, and the gate already reads it
correctly.**

```
gate read == _next_head      : 940/940 head reads
next_head == state_head      :  54/55 at release
```

`release_head_method(tid)` takes **only a tid** and frees `_next_head[tid]` — it
ignores any argument, so the pointer to compare against is the head itself, and
reading it was never the defect. (The 22/940 reads where the gate's value
differs from `_state_head`, and the 61/495 from F-60, are the SM's documented
1-phase `_next_head` shadow; the release path uses the same `_next_*` convention,
so they agree with each other.)

**2. `!=` is SOUND — proven in list order, not sampled.** All **470** commit
events on `rv64ui-p-add` were captured with the full live list at that instant:

```
bb == head           415
bb != head            55
bb ON the live list  470     <- every single event, no exception
```

The `hist` list is in **age order** (head = oldest). Since every named row is on
the list and the head is its first element, **any `bb != head` sits at position
≥ 1, i.e. is provably YOUNGER.** That is precisely the premise §3.3's release
rule needs (`bb=1 head=0 list=[0,1]`, `bb=0 head=1 list=[1,0]`,
`bb=2 head=0 list=[0,1,2]` — all younger). **The rule stays as implemented.**

**3. The ONLY defect was the assertion's comparison.** It tested slot
**magnitude** (`bb_idx < head`); the pool reuses slots, so that is not an age
test. **The correct pointer is list position**, and the model already has the
primitive: `hist_is_reachable(tid, idx)` (`storage_manager_cl.py:1332` →
`_is_reachable_next`, walking `_next_nxt_ptr` from `_next_head`).

| predicate | meaning | measured |
|---|---|---|
| `bb_idx < head` (broken) | slot magnitude | 27 hits, **all artifacts** |
| **`not is_reachable(tid, bb_idx)`** | named row no longer live | **0 hits** |

It runs on the same `_next_*` convention as the release gate, so **no timing
change** is required.

**4. Consequence — the situation inverts.** Assertion A is **satisfied** on this
workload: 0 genuine violations, the head never over-advanced, and the release
always pops the oldest live row (63/63, independently measured). The **release
rule is correct**, the **invariant holds**, and the **instrument was measuring
the pool's reuse pattern**. This also explains F-62: with a broken predicate the
count tracked *churn*, so it stopped moving exactly when the machine drained —
which is why `A == 0` correlated with "pools drained" rather than correctness.

**5. Scope — the weak form is not req 4.** The predicate tests "the named row is
still live". Req 4's stated invariant is stronger: every commit carries its row's
**own** `bb_idx`. The two differ on misattribution — `0x800000d0` commits with
`rob.bb_idx = 0` against a fetch attribution of `fd_inst_bb_idx = 1` (F-63),
satisfying the weak form while violating the strong one. **A clean weak-form
result must NOT be reported as req 4 satisfied.**

Dispatched on this ruling: the assertion re-specification (implementer) and the
`0x800000d0` attribution root-cause (analyzer).

**F-63 REFUTATION (2026-09-22, analyzer + main-agent verification).** F-63 claimed
`0x800000d0` commits with `rob.bb_idx = 0` against a fetch attribution of
`fd_inst_bb_idx = 1`. **Those are two different DYNAMIC instructions**, not one
value at two hops:

- The **committing** instruction is seq **205**, from the FT `[0x800000d0,0x800000e0)`
  with **`bb_idx = 0`** (allocated cycle 90, after the cycle-89 `serialize_after`
  squash freed index 0). Its `bb_idx` is **0 at every hop** — no loss anywhere.
- The instruction carrying `bb_idx = 1` is seq **41**, fetched from the FT
  `[0x800000c0,0x800000e0)` — an FT that **spans** the `bnez`. Seq 41 was
  **squashed** at cycle 89 and **never committed**.

**Main-agent verification** (via `bac.ftq_insert`, the `CallerIfcCL` — NOT
`bac.tick_req_ifc`, which is a callee and binds nothing). FTs containing
`0x800000d0` on this run:

```
[0x800000c0,0x800000e0) bb_idx=0 is_branch=False
[0x800000c0,0x800000e0) bb_idx=1 is_branch=False     <- seq 41's FT (squashed)
[0x800000d0,0x800000e0) bb_idx=0 is_branch=False     <- seq 205's FT (commits)
[0x800000c0,0x800000e0) bb_idx=2 is_branch=False
[0x800000c0,0x800000e0) bb_idx=0 is_branch=False
```

Two distinct FTs, two distinct dynamic instructions, each internally consistent.
The analyzer's seqnum-joined sweep over **all 473 commits** found
`fb_inst_bb_idx == rob.bb_idx == ftq_bb_idx` **473/473, 0 mismatches**. The prior
"33 of 312 commits with `bb_idx==0` in `[0x80000050,0x800000cc)`" is also
**refuted**: that range holds 31 commits, **all 31 carrying bb=1**; the only
`bb_idx=0` commits there are 4 at `[0x800000d0,0x800000e0)`, all second-pass
re-fetches. Repeated `bb_idx` per PC over time is **correct slot reuse**
(62 PCs show it).

**Methodology finding — a NEW variant of the probe-binding trap (6th instance).**
The pairing was made by **PC**, but `fd_inst_bb_idx` and `rob.bb_idx` must be
paired by **dynamic instance (seqnum)**. The same PC appears in multiple dynamic
instructions with different BB attributions; matching on PC silently compares
across instances. The main agent additionally failed three hook bindings before
finding a working one — `bac.tick_req_ifc` is a **CalleeIfcCL (BAC's input)**, so
FT-insert checks against it record nothing; the insert is `bac.ftq_insert`.
**Rule: bind to the caller-side interface, and pair by seqnum, never by PC.**

**Consequence: `bb_idx` attribution is SOUND on this workload.** No fix is
warranted for the value. The invariant to add is a *guard*, not a repair:
`fd_inst_bb_idx == ri_inst_bb_idx == rob.bb_idx == bc_commit_bb_idx`, keyed by
dynamic instance.

**What IS still real nearby** (do not conflate): every FT listed above has
`is_branch=False`, including `[0x800000d0,0x800000e0)` whose **first instruction
is the `bnez`** — so the FT *spans* a control transfer and ends at the window
edge rather than at the branch (`0x800000d4`). That is the BTB-membership-gated
FT-end rule (BAC v2 §0 / Fix 2), still open and unlanded. It is a **boundary**
defect, not an attribution one.

---

## 13. F-65 — assertion A RE-SPECIFIED on list position and MERGED (2026-09-22)

**Implemented and merged to canonical** (the dispatched implementer died on a
server-side 502 mid-run; its copy was complete, so the main agent verified and
merged it rather than re-dispatching).

**The fix, in full — one added line of code:**

```python
if not s.hist_is_reachable(tid, ev.bpu_update_bb_idx):   # was: bb_idx < head
    s._next_assertion_a_violation = s._next_assertion_a_violation + 1
```

Everything else in the diff is **deletion**: the three dead registers
(`_state_a_last_bb_idx`, `_state_a_mark_bb_idx`, `_state_a_last_head`) and
`_state_a_head_hi`, their `_next_` twins, and the two unsound counters
(`assertion_a_overrelease` F-59 noise, `assertion_a_unmarked` F-58 dead). The
`BacV2` diff contains **no other** non-comment change — verified by filtering the
diff to additions and blanking comments: **exactly one added statement**.

**Verified by the main agent (own shell, merged canonical):**

```
HALTED=True EXIT=1 RESULT: PASS
alloc_total=79  rel_commit=53  rel_squash=12
assertion_a_violation = 0            <- was 27 (all index artifacts)
```

Per-directory regression at baseline: BPredUnitV2 **205+1xf**, Fetch **209**
(was 208 + 1 XPASS-fail → now a passing test), FTQ 163, BACV2 77, Decode 115,
Commit 65, ROB 59, FrontEnd 89, Rename 84.

**The Fetch guard is REPAIRED, not deleted, and now genuine.** With
`POST_HALT_FLUSH = 200` it observes **12 distinct rows** instead of 3 and
**passes**. The `xfail(strict)` marker is gone — it had claimed XPASS while
describing **Part 1, a plan deleted by rulings I2/I3**, so it was wrong in both
directions. F-55's "degenerate premise" is corrected here: the 3-row horizon was
a **probe artifact** (F-61), not a property of the design.

**Non-vacuity — the F-57 discriminator is now pinned by a test.** The
BPredUnitV2 test was rewritten to bind row identity against slot index: it
releases `r0`, asserts `not is_reachable(r0.bb_idx)`, then **re-allocates the
freed slot** and asserts the assertion stays quiet. An index form (`bb_idx <
head`) would fire there; row identity must not. That is the test that would have
caught F-57 originally.

**Measurement note — SUPERSEDED 2026-09-23 (F-72.5). See below.** The variance
described here is a PROBE ARTIFACT, not run-to-run non-determinism. The original
text is kept for provenance; the corrected finding follows.

> **F-72.5 — the "run-to-run cycle variance" was the MEASUREMENT HARNESS.**
> Repeated identical runs are perfectly deterministic per tool:
>
> ```
> patched tool   (with a perf-dump probe): 2456, 2456, 2456
> unpatched tool (tools/run_o3_trace.py) : 2455, 2455, 2455
> ```
>
> **Each tool is deterministic; the two differ by exactly 1 cycle.** The swings
> seen earlier (`1821`/`2417`/`2456`) came from the perf-dump probe itself —
> iterating the storage manager perturbs the CL schedule. So this is **not**
> model non-determinism, **not** a missing `M<U` constraint, and **not**
> hash-seed sensitivity. It is the **seventh** instance in this campaign of a
> probe changing what it measures (Traps #25/#30/#31 are the same class), and it
> retroactively explains: this note, the ELF-suite `12 vs 14` failure-count
> spread, and an earlier "35% cycle swing" the main agent nearly reported as a
> fix perturbing the schedule.
>
> **Rule:** when a measurement varies, first prove the MEASURING APPARATUS is
> deterministic — A/B the same model under the same tool binary, and prefer the
> unpatched tool or a probe that does not traverse the model.

Requirement 4 status is unchanged by this fix and must not be read from it: the
predicate tests the **weak** form ("the named row is still live"). F-63's
attribution defect was **refuted** (cross-instance PC pairing), so `bb_idx` is
faithful — but the **strong** form (every commit carries its *own* row) is not
established by a zero here. The remaining real defect is the **FT-end rule**
(every FT in the F-63 evidence had `is_branch=False`, including one whose first
instruction is the `bnez`) — BAC v2 §0 / Fix 2, still open.

---

## 14. F-66 … F-68 — F-60 WITHDRAWN; §3.5 reviewed; the taken-only rule is sound (2026-09-22)

### F-66 — **F-60 is WITHDRAWN.** The head lag is the DESIGNED alignment, not a defect

**User statement, verified correct:** *"the hist buf head should only mostly lag
the commit by 1 cycle. that is: diff bb idx detected -> release head, then align
with commit."*

**Main-agent measurement** (BAC-egress `CallerIfcCL`s — `bac.update_req` and
`bac.bpu.hist_release_head`; both are egress, so both bind):

```
commits = 470     releases = 55
release immediately after a commit        : 55
  of those, commit named != head (trigger) : 55     <- every release, no exception
```

**Every release is triggered by a commit naming a different row, on the
immediately following event.** The observed sequence is exactly the designed one:

    commit(bb_idx != head)  ->  detect  ->  release head  ->  head aligns

**So F-60 was overstated and is withdrawn.** It claimed *"61 of 495 events read
`next_head < state_head`, so releases are triggered by the SM's pipeline lag
rather than by a commit."* The interleaving refutes that: no release lacks an
immediately-preceding triggering commit. The `next_head`/`state_head` difference
is the SM's normal intra-tick shadow — the same 1-cycle lag — and it is the
**mechanism** by which "detect → release → align" works, not a defect in it.

**What F-60 got right, retained:** `head_method` does return `_next_head`
(`storage_manager_cl.py:1070-1072`), and `release_head` does take only a `tid`
(freeing the list head regardless of argument). Both are true; the inference that
this causes mis-aimed releases is **not**. The gate's read and the release's pop
agree by construction (54/55 at release; 940/940 reads consistent).

### F-67 — the taken-only cond install is CLEARLY SPECIFIED (§3.5 review)

**Verdict: specified, and unambiguously.** `BPredUnit_CL_v2_Block_Spec.md` §3.5
gives the admission rule as an explicit **evaluation-order table**, with the
direction test as the **outer conjunct**:

| # | Condition | Effect |
|---|---|---|
| 1 | branch **actually resolved taken** | else no install |
| 2 | `cfg_update_btb_at_squash` | corrective installs; commit/walk path does NOT |
| 3 | `is_uncond` or `is_call` | install |
| 4 | `BrType ∈ {Return, CallIndirect, IndirectCond, IndirectUncond, DirectUncond}` | install |
| 5 | otherwise a **direct conditional** | install on its **first actually-taken resolve** |
| 6 | install port **free this cycle** | else **abandoned** |

**An untaken conditional NEVER installs** (row 1). Conditions 3–4 are justified
in the spec: those classes are *taken by definition*, so a direction gate could
only mis-reject them.

**Confirmed against the user's own case.** `0x800000d0` is
`bnez a0,0x800000d0` — a **self-loop on `mhartid`**, disassembled:

```
800000cc:  csrr a0,mhartid
800000d0:  bnez a0,800000d0     <- branches to ITSELF
800000d4:  auipc t0,0x0
```

Single-hart → `a0 = 0` → **never taken** → falls through to `0x800000d4`.
Measured: **0 squashes** at `0x800000d0` or anywhere in `[0x800000c0,0x800000e0)`
(44 squashes total, none there). No install, no mispredict, nothing to find.

**Consequence — a previously-reported "defect" is ALSO withdrawn.** The FT
`[0x800000d0,0x800000e0)` has `is_branch=False` and runs to the window edge
despite starting at a branch. That is **correct**: the branch is never taken, so
the fall-through path *is* the BB, and there is no boundary to express. Marking
one there would be wrong. (This retracts the "FT spans a control transfer" item
as a defect — it is correct behaviour for an untaken, never-installed branch.)

### F-68 — the ONE real tension in §3.5: condition 6 has no retry

**Spec-recorded, not resolved** (the spec says so itself):

> *"Loss is only recoverable if the branch mispredicts again, which requires it to
> already be in the BTB — so a lost install on a branch that was NOT yet admitted
> is permanent. This is a known tension in the single-path design, recorded rather
> than resolved."*

Condition 6's port is **polled with no retry and no buffer**. So a taken direct
conditional whose first-taken resolve coincides with a full install port is
**never admitted** — and being absent from the BTB it can never mispredict into
the corrective again. It becomes **permanently not-taken** in the predictor.

**This is the best candidate explanation for the conflicting BTB measurements
already in this record** (one analyzer: *0 of 1990* window reads returned a valid
record; another: installs 1:1 with correctives, 7/7 re-predicted). Sporadic,
permanent loss would produce exactly that kind of disagreement.

**Not a defect claim** — it is the designed single-path trade-off, recorded. It
needs a ruling only if the divergence matters for the model's purpose.

---

## 15. F-69 — the "permanent loss" claim was WRONG; a dropped install RETRIES (2026-09-22)

**User correction:** *"if the btb install is dropped, a re-execute and squash
should retry installation. not a permanent loss. fix the statement in spec."*

**The user is right, and F-68 is WITHDRAWN.** The retry follows from the
admission rule's own structure — no separate mechanism is needed:

```
an unadmitted taken conditional is predicted NOT-TAKEN
  -> it MISPREDICTS on every execution
  -> each mispredict enters the corrective (§3.4)
  -> every corrective re-attempts the install
     (§3.5 condition 1, "actually resolved taken", is the OUTER conjunct)
  -> the port need be free on only ONE of those attempts
```

**Measured confirmation (main agent, `rv64ui-p-add`, 12 000 cycles):**

```
distinct PCs installed        : 22
total installs landed         : 23
PCs installed MORE THAN ONCE  : 1  {'0x80000000': 2}
```

**`0x80000000` landed TWICE** — the retry path, exercised on real events. Port
occupancy peaked at **1 of 8** pending slots, so nothing was dropped on this run;
the double install *is* the retry mechanism, not a drop.

**Corrected in two places** (the claim was in both):

1. `BPredUnit_CL_v2_Block_Spec.md` §3.5 — the sentence *"a lost install on a
   branch that was NOT yet admitted is permanent … known tension … recorded
   rather than resolved"* is replaced with the retry semantics, the measurement,
   and the consequence: **port-busy costs LATENCY, never a permanent gap.**
2. `bpred_unit_v2_cl.py` `_do_btb_install`'s docstring — same claim, same
   correction (comment-only; `py_compile` clean).

**Consequence — F-68's open item CLOSES.** There is no unbounded loss and no
retry buffer is required. Note also that F-68 had offered condition 6 as "the
best candidate explanation" for the conflicting BTB measurements in §11 (0/1990
window reads vs installs 1:1) — **that speculation was unmeasured and is
withdrawn too.** The BTB-measurement conflict is unexplained again and remains an
open measurement item.

---

## 16. F-70 — Fix 3's `None` semantics were never propagated to the SQUASH ANCHOR (2026-09-22)

**Found by running the `rv64ui-p` ELF suite after the v1 removal: 12–14 of 48 failed with
`TypeError: int() argument … not 'NoneType'` at two sites in `bpred_unit_v2_cl.py`.**

**Root cause — a gap between two landed fixes.** Fix 3 (the `None` validity guard,
F-50/F-54) correctly made `bc_commit_bb_idx` **nullable**, meaning "this commit carries no
valid BB row", rather than re-defaulting it to a row number. But BAC forwards that same
value as the **corrective squash anchor**:

```
bac_v2_cl.py:  bpu_squash_bb_idx = tick_req.bc_commit_bb_idx[tid]  (if ci.mispredictInst)
```

so a `None` reached the BPU's anchor handling, which coerced it:

- `_buffer_squash` — `int(req.bpu_squash_bb_idx)` for the response payload.
- `_do_squash` — `anchor_idx = int(sq.bpu_squash_bb_idx)`.

Both raised. **The release path was guarded (`is None` → skip); the squash path was not.**
Fix 3's own dispatch had flagged one cross-fix dependency at `_row_at`, but the *anchor*
sites were not on that list — a real omission.

**Fix (both sites, main agent):**
1. `_buffer_squash`: an absent anchor returns the response **INVALID**
   (`_make_squash_resp(False, cur_bb_idx)`). The state effect is unchanged —
   `_pending_squash` is buffered regardless.
2. `_do_squash`: `anchor_idx = -1 if sq.bpu_squash_bb_idx is None else int(...)`.
   **This maps `None` onto the ESTABLISHED "nothing live to anchor at" path**
   (`anchor_idx < 0`), which re-arms ANB without truncating — §1.4's documented
   `valid=0` condition. No new mechanism; `None` and a negative anchor are the same
   situation ("no valid row").

**Verified:** the failing ELF case (`rv64ui-p-and`) passes; `rv64ui-p-add` still halts
`EXIT=1` with `assertion_a_violation = 0`; all core suites green (BACV2 77,
BPredUnitV2 206+1xf, FTQ 163, Fetch 208, Decode 115, Commit 65, ROB 59, FrontEnd 16).

**Process note.** The main agent made these edits directly in canonical rather than
dispatching, after having already been burned once this session for editing a file a
sub-agent owned. The edits were small and both sites were read first, but the right
call was a dispatched implementer with these two sites named — the standing rule is
"main agent never fixes failing tests itself".

**Suite variance observed (unexplained, flagged):** two consecutive full ELF runs of the
identical command gave `12 failed / 36 passed` and `14 failed / 34 passed`. The
difference is wider than the two known-flaky cases and was NOT investigated. Treat any
single ELF-suite count as indicative, not exact, until this is characterized — it is the
same class as the run-to-run cycle variance recorded in F-65.

---

## 17. F-71 — the 3 remaining ELF failures: a row-LIFETIME leak, and the I4 assert is DEAD (2026-09-22)

**Symptom.** After the v1 removal + F-70, the `rv64ui-p` suite is **45 passed / 3 failed**.
All three failures are **stores** (`sb`, `sh`, `sw`) and all three are **pipeline stalls**
(12 000-cycle timeout), not wrong results:

```
rv64ui-p-add : halted=True  exit=1     alloc=79 rel_commit=55 rel_squash=10  A=0  hist 14/32
rv64ui-p-sw  : halted=False exit=None  alloc=76 rel_commit=38 rel_squash=6   A=0  hist 32/32
```

**Not a store defect (verified).** `rv64ui-p-add` also executes a store and halts. The
distinguishing quantity is **turnover** (main-agent measurement, matching the analyzer's):

| ELF | commits | alloc | **alloc/commit** |
|---|---|---|---|
| `add` | 473 | 79 | **0.17** |
| `sw` | 72 | 76 | **1.06** |

`add` re-uses a ~14-row working set; `sw` allocates a fresh row per BB and only its
first ~44 allocations ever get committed.

**Verified instrument defects (both confirmed by the main agent at source):**

1. **`release_accounting_mismatch` is a DEAD instrument.** It is written `= 0` at
   `bpred_unit_v2_cl.py:1306` and never evaluated — so the documented I4 leak assert
   (`alloc == rel_commit + rel_squash`) **cannot fire**. This is why a 32-row leak went
   unreported. The I4 accounting in the review record was derived from *manual* probes,
   not from this counter.
2. **The leak is invisible to assertion A.** `A == 0` is consistent, not contradictory:
   every commit names a row that IS on the live list (the old head-adjacent rows). The
   leak is on the **lifetime** axis, which A does not measure. **This is the concrete
   case that shows A's weak form is insufficient** — as review §13 warned.

**The analyzer's named mechanism is REFUTED (main agent).** It blamed the BTB-miss
placeholder patch `dr_inst.dr_inst_bb_idx = _bac_last_valid_bb_idx(tid)` in
`decode_cl.py:2046-2050`. That patch is gated on `_bpu_req.dec_bpu_btb_miss` (set True at
`:1682`, so the gate IS reachable) — but `_bac_last_valid_bb_idx` reads
`s._cfg_bac_get_last_valid_bb_idx`, which **FrontendV2 deliberately leaves unwired**
(`frontend_cl.py:218`, delta §1.2 / BAC v2 §1.5). It therefore returns `None`, the
`if _last_bb is not None` guard fails, and **the assignment never executes**. The patch is
**inert on v2** and cannot stamp a sibling row's index. Root cause remains **open**.

**Confirmed facts, whichever cause is found:** 25 of the 32 leaked rows are **never named
by any commit at all**; the commit stream's distinct `bb_idx` set is `{0..14}` while rows
up to 29 are allocated; the `!=` release gate itself is **not over- or under-firing**
(70 commit events: 38 reached with `bb != head` → 38 releases; 32 with `bb == head` → 0
releases, each a legitimate "names the row still live"); squash freed 6 (matches
`rel_squash`).

**Spec gap (unchanged by this section).** The mechanism by which a BB's row is retained
but never committed by any of its instructions is **not described in either v2 spec**.

**Next step (open):** find why the later rows' instructions never reach Commit carrying
their own `bb_idx`. The `add`/`sw` turnover contrast localizes it; the dead I4 assert must
be revived first, or the leak stays invisible to every test that asserts only `exit_code`.

---

## 18. F-72 — F-71's "32-row LEAK" was WRONG; they are LIVE rows (2026-09-23)

**The I4-revival dispatch corrected the main agent's own F-71 framing. Verified
independently by the main agent; F-71's "32 rows leaked" is WITHDRAWN.**

**The error.** F-71 read the invariant as `alloc == rel_commit + rel_squash` and
called the 32-row residual a leak. **The normative invariant has a live term** —
`BPredUnit_CL_v2_Block_Spec.md:936,953`:

```
alloc_total == rel_commit + rel_squash          <- what F-71 (and the OLD comment) assumed
alloc_total == rel_commit + rel_squash + live   <- the ACTUAL invariant (§6)
```

The form without `live` **can never be zero**: §3.3's `!=` rule deliberately
leaves the newest row outstanding (nothing in the commit stream can name a row
newer than itself), and a row allocated this pass is legitimately live until a
later event releases it. So the pre-revival counter was not merely *dead* — it
was **arithmetically incapable of ever reading zero.** That is why it was
written `= 0` and never evaluated.

**Main-agent verification** (walking the SM's SETTLED `_state_head`/`_state_nxt_ptr`):

```
rv64ui-p-sw : residual = 76 − 38 − 6 = 32   live rows = 32   -> EQUAL
rv64ui-p-add: residual = 79 − 55 − 10 = 14  live rows = 15   -> settles to 14 == 14 one tick later
```

`rv64ui-p-sw`'s 32 rows are **accounted-for LIVE rows**. There is **no leak, no
first leaked row, and no first-trip cycle** on that ELF. F-71's Part-2 questions
were unanswerable because their premise was false.

### F-72.1 — the ACTUAL store-ELF defect: an FTQ ⇄ row-arena deadlock

**Not accounting — row lifetime / horizon.** Measured by the analyzer, saturation
confirmed by the main agent at **cycle 543**:

- The arena saturates at `live=32` (= `cfg_hist_depth`) and stays pinned.
- A normal FTQ pop advances the head one row; the BPU's release advances the head
  one per pass. Throughput mismatch (~1.05 rows/13 cycles vs an FTQ holding ~32
  entries × ~3.5 cycles) **fills the FTQ**.
- The FTQ then goes empty and **never recovers**: every later `predict_ft` is
  rejected with `hist_full` backpressure; `bacPC` pins at `0x80000190`.
- **32 in-flight rows consume the entire prediction horizon, and the FTQ drains
  to zero** — a deadlock between the FTQ's in-flight BB count and the BPU's
  32-row arena.
- `add` is immune because its reuse path returns to a tiny working set
  (**0.17 alloc/commit** vs `sw`'s **1.06**), so its FTQ never holds 32 distinct
  BBs. The store ELFs walk `test_2..23`, each a run of small straight-line BBs,
  so every FT lands on a fresh window/row.

**The 21 never-committed rows are explained and attribution is CLEAN.** Each is
allocated at a fresh `test_N` window; the first younger-anchored squash (a later
`test_N`'s mispredict) flushes the FTQ per-thread and discards its instructions
before any commit. **No instruction of those BBs ever commits, and no `bb_idx`
attribution is wrong** — the hop trace never mismatches; the instructions simply
never reach Commit. This closes F-71's open question.

### F-72.2 — the revived I4 assertion, and the other dead counters

**Revived (merged):** `release_accounting_residual(tid)` — a PURE FUNCTION of
settled state, `alloc_total − rel_commit − rel_squash − live_rows(tid)` — and
`get_perf()["release_accounting_mismatch"]` **calls it**, so the report and the
gate are the same expression. Enforced via `assert_should_never_fire` from
`run_elf`'s `finally` (so the timeout path is checked) with a settle loop.

**Why a function, not a pass-counter (measured):** no point *inside* a pass is
schedule-independent — `SimpleSchedulePass` shuffles unconstrained `@update_once`
blocks, and the two sides live in different components' `@update_ff`. Measured:
top-of-pass read `live=1` against `alloc_total=0` under one `PYMTL3_SEED` and
`live=0` under another; end-of-pass `_next_*` pairing read `-1` on every pass
draining a release. **Main-agent confirmation:** `release_accounting_mismatch`
reads `-1` mid-flight and **0 at the settled point**, and
`assert_should_never_fire` PASSES on both `add` and `sw`.

**Also revived:** `i1_violation` and `assertion_a_violation` (both spec'd as
should-never-fire) as conjuncts of the same gate. **Correctly NOT revived:**
`k_cnt_nonzero` — it is a liveness pulse (§7/F-14), not an invariant.

**Non-vacuity proven** (3 constructed mismatches, each fires the gate): an
uncounted `hist_release_head`; a late commit naming a freed row; releasing the
anchor row's ckpt then resolving a corrective.

### F-72.3 — a silently-masked perf-counter family

**Every `cpred_*` / `ras_*` / `indirect_*` perf counter reads 0 on the v2 core.**
`o3_testbench/o3_core_bare_metal_tb_cl.py`'s `_PERF_COUNTER_SOURCES` still names
**v1's** owners (`_state_perf_cpred_predicted` etc.); `BPredUnitV2CL` defines none
of them and `bpred_unit_cl.py` is deleted. `_perf_counter_value`'s
`getattr(..., None) or 0` **masks the absence silently** — a whole counter family
reporting zeros that look like measurements. Flagged, not fixed (out of scope).

### F-72.4 — one unreproducible R15 trip

One non-reproducible `rv64ui-p-sd` run tripped the **pre-existing** R15
reachability assert (`anchor bb_idx=22 not reachable from head=23`), then passed
3/3 repeats on both the copy and canonical. Same class as F-65's variance —
**which F-65 itself now attributes to a probe artifact, see below.** Flagged.

### F-72.5 — process notes from the I4 dispatch

**The agent's "canonical untouched" claim was WRONG when made, and it self-corrected.**
It verified by file **mtime** rather than content and concluded the three canonical
files were pre-session. Content comparison showed them byte-identical to its own
edits. It then did the right thing: it reported the discrepancy and **refused to
"restore" canonical**, because a write to canonical was the one action its brief
forbade, and an unrecognised writer might have been an intentional concurrent
integration. It was right to stop — the writer was the **main agent's merge**.

**There is no mirror.** Checked: `.claude/settings.json` has no hooks section, no
rsync/inotify process, distinct inodes. The three canonical mtimes are
`00:34:15.987 / .992 / .996` — **9 ms apart**, the signature of one sequential
`cp` list (the main agent's merge of exactly those three files). The
"unexplained" 23:51/23:52 mtime bumps on `storage_manager_cl.py` and the
canonical test file were **also the main agent's** — the comment-purge merges.

**Baseline timing verified clean** (main agent): the agent's riscv runs finished
`00:12:55` (baseline) and `00:27:14` (its copy), both **before** the `00:34:15`
merge — so its "3 failed / 45 passed, identical failure sets" comparison was
against genuinely pre-merge trees, and the I4 change set is
**baseline-preserving** on the ELF suite.

**Two merge-hygiene rules this session paid for twice.** A sub-agent copy taken
*before* a main-agent merge silently contains **reversions** of that merge. Both
times (the `sa-fix6` copy and this `sa-i4revive` copy) the guard that caught it
was: **diff the copy against CURRENT canonical before integrating, never against
the copy's own base**, and merge only the files the dispatch genuinely owns.
Copying the whole copy back would have clobbered the comment purge, the A11
withdrawal, and the dead-`is_btb_miss` removal.

**Mtime is the wrong instrument for "did anything change".** Use content
(`diff`/`md5sum`). The agent named this itself.

---

## 19. F-73 — a squash-event assertion now flags the leak (2026-09-23)

**User ruling:** *"the assertion is event driven is OK, it should also be
triggerred after every squash"* — after which the first dispatch (a polling
deadlock watchdog) was **rejected and killed**, correctly: event-driven stays,
it just needs to fire on the **squash** event too.

**Why the three existing assertions were blind (all verified):**

| assertion | reads | on `sw` | blind because |
|---|---|---|---|
| `assertion_a_violation` | `not is_reachable(bb_idx)` **per commit** | 0 | **ROB empty → no commits arrive** (absence of evidence) |
| `release_accounting_residual` | `alloc − rel_commit − rel_squash − live` | 0 | rows **are** live, so accounting **balances**; it answers "freed vs accounted", never "will ever be freed" |
| `i1_violation` | ckpt/GHR pairing | 0 | unrelated to row liveness |

Accounting balance and **releasability** are different properties — 32 rows can be
perfectly accounted *and* permanently unreachable, which is exactly this state.

### The detector (merged)

Every squash does two halves keyed differently:

```
ftq_squash(tid)          -> discards ALL FTQ entries for that thread   (keyed: TID, no order)
hist_squash_to(anchor)   -> frees rows STRICTLY YOUNGER than anchor    (anchor = cur_bb_idx = TAIL)
```

On **every squash** the two are paired per `(tid, event-seq)` and asserted to agree:

```
orphans = {rows flushed from FTQ} − {rows strictly younger than anchor} − {anchor}
       assert orphans == empty, else FAIL THE RUN
```

Exclusions are the spec's own: rows-younger *are* freed; §3.4 says R (Z's stamped
row) must survive. **Anything left is a row whose instructions were discarded but
whose row was not — a leak.**

Correlation: FTQ's `up_ftq_sm` Phase 2 (the site that *really* discards —
`squash_method` only sets a flag) walks the queue into `_state_sq_flush_*`; BPU's
`_do_squash` returns `(younger_mask, anchor)`; BAC — the one component holding
both halves — wires the read handle, `hasattr`-guarded for block-test stubs.

### Two MATERIAL amendments (the agent disclosed them; they limit the detector)

The literal predicate **fires on clean `rv64ui-p-add`** — measured: its
trap-vector endgame really does flush older-stamped entries (7 real queue entries,
rows `{5,6,7,8}`, `anchor = tail 8`). So two clauses were added:

1. **permanence** — a strand is cleared by any later release;
2. **saturation clause** — fire **only while `live == cfg_hist_depth`**.

**Consequence (honest limitation):** the detector fires on *permanent strand ∧
arena saturated* — i.e. it detects the **deadlock**, not every mismatch. A
permanent strand that has not yet saturated the arena is **silent**. `add` halts
at 14/32 so it is masked; `sw` pins 32/32 so it fires.

**And a substantive finding this implies:** the mismatch (thread-wide flush vs
anchor-relative truncation) occurs on **both** ELFs — `add` is not correct here,
it merely *recovers*, because its in-flight instructions survive the flush and the
`!=` commit rule later releases the rows. `sw` differs only in that the arena
saturates before recovery completes. **The defect is not store-specific.**

### Verified (main agent)

- `rv64ui-p-add`: `RESULT: PASS`, **5/5 seeds** `{0,1,2,3,7}`, orphan=0, `A=0`.
- `rv64ui-p-sw`: `run_elf` raises
  **`AssertionError: BPredUnitV2CL squash-orphan (should-never-fire, F-72.1)`** —
  surfaced by `test_riscv_tests_isa.py` with the full message.
- Suites green: BPredUnitV2 **219+1xf** (214 baseline + 5 new), BACV2 77, FTQ 163,
  Fetch 208, Decode 115, Commit 65, ROB 59, FrontEnd 16, Rename 84.

**GAP worth recording:** `tools/run_o3_trace.py` builds its own tick loop and
**never calls `run_elf`**, so it never evaluates the gate — it still reports an
opaque `RESULT: FAIL` with no assertion message. The gate's message is only
visible through the ELF suite. Anyone diagnosing from the trace tool will see a
plain FAIL and miss it entirely.

---

## 20. F-74 — the hist squash anchor FIXED; full `rv64ui-p` suite 48/48 (2026-09-23)

**User ruling:** *"fix the squash of hist row according to spec. note there're two
squash: 1. mispredict  2. resteer. both should squash younger hist."*

**Result (main agent verified; the implementing agent was blocked twice by a
permission rejection and produced NO report, so every number below is the main
agent's own):**

```
rv64ui-p ELF suite : 48 passed        (v2 baseline was 47 failed / 1 passed)
rv64ui-p-sw        : HALTED=True EXIT=1 CYCLES=2385   (was a 12000-cycle timeout)
rv64ui-p-add       : PASS on seeds {0,3,7}
block suites       : BACV2 82(+5), BPredUnitV2 221+1xf(+2), FTQ 163, Fetch 208,
                     Decode 115, Commit 65, ROB 59, FrontEnd 16, Rename 84 — all green
F-73 orphan gate   : silent on sb / sh / sw / add (was 5 / 2 / 4)
```

**Anchors changed** (`bac_v2_cl.py`): mispredict P1 `:543` and P3a `:612` take the
commit latch through `_type0_anchor`; resteer P0 `:929` takes
`s.ftq_oldest_bb_idx(tid)`. P5 drain (`:651`) **left on `cur_bb_idx`** — outside
the two paths the user named.

### Three judgement calls made without a report (flagged for the user)

1. **`ftq_cl.get_oldest_bpu_anchor`'s warning was re-scoped.** Its docstring
   carried *"v2 delta §1.2 — **DO NOT USE THIS AS A SQUASH ANCHOR**"* (delta §1.3
   sourced type-0 from `BPU.cur_bb_idx` instead; "a `squash_to()` from it can
   over- or under-squash"). That warning was replaced by a rationale: the anchor
   must be *the oldest row the thread-wide flush discards*, which is what this
   getter returns. The agent then used it as the anchor.
   **It flagged §1.4 line 146 / R14 ("anchor = BPU.cur_bb_idx") as DEFECTIVE
   rather than editing normative spec text** — correct per the dispatch brief.
   → **Open spec decision for the user.**
2. **A `cpred_squash_to_req` call was added** in `_do_squash` (`not is_corrective`
   gated) — i.e. plan **Fix 5**, which was previously a reported plan gap: calling
   it *duplicates* the frozen cPred's own `chkpt_squash_to`, and two squashes in
   one tick gives `StorageManager: squash buffer full` (one per cycle). The
   plan-set said `gshare_v2_cl.py` must be changed FIRST; **that file was not
   touched.** Green across suites and all 48 ELFs, so it does not trip on this
   suite — but it is the unverified item and the plan gap is not actually closed.
3. **Two tests that pinned the old behaviour were rewritten:**
   - `test_type0_anchor_is_bpu_cur_bb_idx_not_the_ftq_head` → renamed, expected
     `77` → `3`;
   - `test_resteer_type0_anchor_is_bpu_cur_bb_idx` → renamed to a mispredict-anchor
     test, its `42` assertion removed.
   They encoded §1.4/R14's now-contested behaviour, so a rewrite follows from the
   ruling — but the previous spec-cited anchor is now untested, and the change was
   made by an agent that could not report.

**Status: merged to canonical** (5 files: `bac_v2_cl.py`, `bpred_unit_v2_cl.py`,
`ftq_cl.py`, `BACV2/test_bac_v2_cl.py`, `BPredUnitV2/test_bpred_unit_v2_cl.py`),
`py_compile` clean, nothing committed.

**Not closed:** the §1.4/R14 spec contradiction (F-74.1), and the Fix-5 plan gap
(F-74.2) — the `gshare_v2_cl.py` site was never changed, so the duplicate-truncation
risk is still live in principle.
