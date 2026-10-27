# ORB/NSQ liveness — Phase-2 ADVERSARIAL verification (2026-10-09, V5)

HEAD `720fef444f`, branch `pycpu`. Every `file:line` below was read at HEAD in this session;
no line number is reused from a Phase-1 report. Authority quoted from
`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` (317 lines).

## Verdict

Two of the three BLOCKER-class ORB/NSQ liveness claims survive adversarial attack and are
**NEW-CONFIRMED** as real absorbing states reachable by quoted rules only: A17 F-01 (the
invariant is stated for the single oldest **cflow**, consumed for the oldest **uop**, so a
full-PSQ + full-ORB straddling head with `free_credits = 0` is a rule-reachable deadlock) and
A17 F-02 (the NSQ head-priority term is the *same predicate* as promotion-fit on the *same*
combinational read, so it cannot reserve anything and one 16-credit arrival absorbs the parked
head's whole claim). A2 F-04 is **CONFIRMED on its mechanism** (no credit ↔ slot coupling for a
`data_only` ORB entry, no rule for an empty `orb_free_list`, `data_only` declared with no setter
and in no clear list) but **REFUTED on its literal wording** — the population is transitively
bounded by `VStdEntries = 8`, which the set never states as a constraint against `ORBSize`.
A7 F-03, A1 F-13 are **REFUTED as spec defects** (the spec-side harmonisation is correct and
authority-ordered; the residual is ADR hygiene). A1 F-04 is a true counterexample but a gloss,
not a rule. The VectorLSQ gate (A10 F-04 / A6 F-02 / A7 F-01) is **NEW-CONFIRMED**: a named
`Homes:` site of ADR §20 still states the superseded two-term conjunction. Both A3 MB items are
real; F-02 is the BLOCKER. §13's "Monotone; no deadlock" is **unsound as an argument**.

## 1. Verdict table

| id | claim (short) | verdict | vs claim | needs architect ruling |
|---|---|---|---|---|
| A17 F-01 | ORB invariant: oldest cflow ≠ oldest uop → straddling-head deadlock | **CONFIRMED** | NEW-CONFIRMED (BLOCKER stands) | yes `[gap]` |
| A17 F-02 | NSQ head-priority term is not a priority → head starved | **CONFIRMED** | NEW-CONFIRMED (BLOCKER stands) | yes `[gap]` |
| A2 F-04 | `data_only` ORB: slot w/o credit, unbounded, empty-list undefined | **PARTIAL** | slot/credit decoupling + empty list + no setter = NEW-CONFIRMED; "bounded by nothing" = REFUTED (`≤ VStdEntries = 8`) | yes `[gap]` |
| A7 F-03 | §5 "never translate" vs §11 PSQ+ORB re-translation | **REFUTED** (as a spec defect) | claimant overreached; the ADR amendment note is missing → ADR item | ADR only |
| A1 F-04 | `Block:52` gloss "admitted even when the NSQ is full" | **CONFIRMED, downgrade to MINOR** | counterexample real; no rule adopts the false reading | no |
| A1 F-13 | §20 G-2's "must not recreate the `retire_ready` defect" is vacuous | **PARTIAL → MINOR** | analogy is cross-frontier and loose; the carve-out itself is required and independently justified | no |
| A10 F-04 | head-priority term missing at `VectorLSQ §0/§3.1` (named home) | **CONFIRMED** | NEW-CONFIRMED (MAJOR) | no |
| A6 F-02 | same as above from the parent/vector slice | **CONFIRMED** | corroborated, same evidence | no |
| A7 F-01 | same conjunction stated 3-term elsewhere, 2-term at VectorLSQ | **CONFIRMED** | corroborated (axis B contradiction) | no |
| A16/A12 | "ADR §2.3" as ORB-sizing authority at 8 sites | **CONFIRMED as a dangling citation; REFUTED as a sizing error** | the size rule is right at HEAD (`ORBSize = PSQSize/4`); §2.3 does not exist | no (citation fix) |
| A3 F-01 | MB element index space uop-local vs instruction-global | **CONFIRMED (MAJOR)** | NEW-CONFIRMED | no |
| A3 F-02 | MB slot never re-initialised on reuse → completes on predecessor's bits | **CONFIRMED (BLOCKER)** | NEW-CONFIRMED | no |

## 2. A17 F-01 — CONFIRMED

**ADR text invoked (`ADR:140`, §13, verbatim):** "The ORB's **promote-oldest / evict-youngest**
policy keeps the PSQ holding the **oldest** in-flight cflows, so the VSQ-program-order drain
frontier can always advance: the oldest store's cflows are PSQ-resident ⇒ it retires under the
amended R1 ⇒ `can_wb` ⇒ drains ⇒ frees a slot ⇒ promotes the next-oldest ORB cflow. **Monotone;
no deadlock.** The starter is guaranteed because the PSQ fills before the ORB overflows (credits
admit up to `PSQSize` before any park)."

**Spec text at the cited lines (read at HEAD):**
- `PSQ:21` — "keeps the **GLOBAL MINIMUM — the single oldest in-flight cflow — PSQ-resident** …
  that oldest store is PSQ-resident ⇒ it retires …"; and it concedes: "it does **not** keep the
  PSQ holding *all* the oldest in-flight cflows … after a single swap `min(ORB) < max(PSQ)`".
- `PSQ:200` — "**the oldest in-flight store's cflows are PSQ-resident ⇒ it retires ⇒ a slot frees
  ⇒ the next-oldest ORB cflow promotes. Monotone; no deadlock.**"
- `PSQ:225` — promotion trigger: "**When a real PSQ slot is free (a drain pop, §3.5) or a swap is
  taken**, the ORB's **oldest eligible** entry moves into the PSQ"; `eligible` = `allocated ∧
  addrValid ∧ ¬no_valid_translation ∧ ¬data-only`.
- `PSQ:226` — evict-youngest is triggered by "a **new issue** needing a slot".
- `PSQ:184` — consumed predicate: "`cflow-resident` … ⟺ `sta_done` ∧ **every cflow linked to the
  VSQ entry holds a real PSQ entry** … false while any cflow is **ORB-resident**".
- `Block:553` — reachability premise, stated by the spec itself: "A cflow finding **no free PSQ
  slot** parks in the ORB (post-STA: **data+line, already translated**) until promotion."

**Smallest scenario S-1 (rules quoted only), `MinimalLsqV2Config` (`Block:232`: `PSQSize=16`,
`ORBSize=4`, `PSQCredits=20`, `MaxFlowNum=16`):**
1. U1…U5 admitted, `Σ nsLsElem = 20` ⇒ `free_credits = 0` (`PSQ:98` mutator 1).
2. All STA. A = oldest VSQ entry, 2 cflows; `write_addr` call 1 takes `psq_free_list` slot #1
   (`PSQ:150`, one slot per call, `PSQ:41`); by call 2 the PSQ's 16 slots are gone ⇒ A's cflow 2
   "found no real PSQ slot" ⇒ parked in the ORB as a **post-STA, already-translated** entry
   (`Block:553`, `PSQ:222`) ⇒ **eligible** by `PSQ:225`. The 4 ORB slots fill with the youngest
   post-STA cflows ⇒ PSQ 16/16, ORB 4/4.
3. `retire_ready` holds at A (one cflow ORB-resident, `PSQ:184`) ⇒ no `set_can_wb` for A or any
   younger entry (`PSQ:181`, `Block:59`) ⇒ drain cursor issues nothing (`PSQ:202` needs `canWB`)
   ⇒ **no drain pop** ⇒ `PSQ:225`'s trigger (a) unavailable.
4. `free_credits = 0` ⇒ no admission (`PSQ:16`) and no uop holds an un-spent reservation ⇒ no
   further `write_addr` call ⇒ **no "new issue"** ⇒ `PSQ:225`'s trigger (b) unavailable; and even
   if a swap were wanted, evicting the youngest PSQ entry needs an `orb_free_list` slot (0 left).
   ⇒ absorbing state. Same construction at parity: 64 PSQ + 16 ORB = 80 = `PSQCredits`.
5. First disagreement: the **∀ over one uop's cflows** (`PSQ:184`) vs the **∃/single-minimum**
   guarantee (`PSQ:21`/`PSQ:225`/`PSQ:226`). The chain's first "⇒" at `PSQ:200` is the invalid
   step; no rule is missing, the two rules simply are not the same quantity.

**Refutation attempts (all fail):** (i) *the ADR's starter premise* — "credits admit up to
`PSQSize` before any park" is false on this set's own numbers: `free_credits` resets to
`PSQSize + ORBSize` (`PSQ:98`, `Block:177`) and the park trigger is "no free **PSQ slot**"
(`Block:553`), not "no credit", so the credits admit `ORBSize` further allocations — which is how
the ORB fills; (ii) *credit conservation* — it bounds PSQ+ORB jointly (≤ 80) and so does prevent
an 81st allocation, but it does nothing about *which* array the head's second cflow sits in;
(iii) *the "or a swap is taken" half* — even read generously as a three-way exchange
(promote-oldest ↔ evict-youngest ↔ new issue), it is edge-triggered by a new issue that in state
(4) cannot exist; (iv) *`visibility`/I18* — a hold, not a release; (v) *squash* — a redirect
escapes but is not forward progress. **Verdict CONFIRMED, BLOCKER.** Fix is a design choice —
unconditional head-residency swap vs a restored `ORBSize` coupling vs resident-prefix drain — all
three change ruled mechanisms ⇒ `[gap]`.

## 3. A17 F-02 — CONFIRMED

**Spec text:** `Parent:193` (rule 0) — "admitted **only when the NSQ is empty OR the parked head's
promotion fits this cycle**: … the term **`(NSQ-empty ∨ free_credits ≥ head.nsLsElem)`**";
`Parent:195` (rule 2) — "Promotion is in VSQ order — **only when the counter covers the HEAD uop's
`nsLsElem`** (the **PSQ's** `free_credits` ≥ `head.nsLsElem` — **a combinational read**, R2)";
`Parent:112` carries the conjunction; `Parent:239` — "**NSQ parked head → promotion | bounded by
the credit-drain rate, not by arrivals**"; `Block:64` — "the head's wait is bounded because under
the in-order promotion walk the head's own credits arrive at the rate the LSQ frees them".

**The identity.** Admission-permitting predicate = `free_credits ≥ head.nsLsElem`. Promotion-
permitting predicate = `free_credits ≥ head.nsLsElem`. Same expression, same combinational read
of the same FF (`PSQ:98`, single storage site). A term that is true exactly in the cycles the head
may take the credits cannot express a claim on them; it is a *coincidence detector*, not a
priority. Further, `PSQ:39` bounds `reserve_credits` at "**1 call**"/cycle while `PSQ:140`
requires it at "**either of two admission edges**" — dispatch and NSQ promotion — so the two
edges also collide on the port bound, and `Parent:232`/`Parent:4.3` order nothing between them.

**Scenario S-2** (`MinimalLsqV2Config`, `free_credits = 20`, `NSQSize = 16 = MaxFlowNum`):
1. U_old (older than the eventual head) drains: it is **older** than the parked head, so `retire_ready`
   passes it and its pops return `+1`/entry (`PSQ:212`) ⇒ credits recover to 20.
2. Head H parked earlier (`free < 16` at its dispatch; `Parent:189`); H holds **no** credit — "a
   parked uop's credits were never taken at dispatch" (`PSQ:140`, `Parent:144` row 7b) — and H is
   pre-STA ⇒ `sta_done = 0` ⇒ H **holds** `retire_ready` and `drain` (`Block:45`, `Block:67`).
3. Younger arrival U with `nsLsElem = 16`: conj 2 = `20 ≥ 16` ✓, conj 3 = `20 ≥ 16` ✓ ⇒ **admitted**,
   `reserve_credits(−16)` ⇒ `free = 4`. In the *same* cycle H's promotion test also reads `20 ≥ 16` ✓.
4. After the arrival: `free = 4 < 16` ⇒ H never promotes. The arrival's STA releases
   `nsLsElem − psLsElem = 16 − 16 = 0` (`PSQ:150`); its 16 entries cannot drain (behind H,
   `PSQ:198`) ⇒ mutator 3 never fires ⇒ absorbing. Credits that could still return: only further
   over-reservation releases, but no admission is possible (`4 < nsLsElem`) — so the ceiling is 4.
5. At parity the same wedge needs `16 ≤ free_credits < 32` with a 16-credit arrival (`80 − 16 = 64`
   would be safe, `24 − 16 = 8` is not) — reachable, so this is not a minimal-config artefact.
**Circularity of the stated bound:** "bounded by the drain rate" presumes the drain returns
credits; the parked head **is** the drain blocker (step 2), so once its credits are spent the
rate is 0 and the "bound" is infinite. **Verdict CONFIRMED, BLOCKER.** The fix is either a real
reserve (hold `head.nsLsElem` against the counter) or an ordered promotion whose result the
admission test reads — a design choice ⇒ `[gap]`.

**Related, verified while testing the counterexample (A1 F-04):** `Block:52`'s gloss "such a uop
is admitted even when the NSQ is full (**the NSQ's fullness is irrelevant to it**)" is false under
the same conjunction: NSQ full, `free_credits = 4`, `head.nsLsElem = 16`, arrival `nsLsElem = 4`
⇒ `(F ∨ F)` = false ⇒ **stall**, exactly as the same cell's own negation formula says
(`¬(NSQ-empty ∨ head-fits)`). CONFIRMED as a false gloss; **MINOR**, not MAJOR — the operative
conjunction in the same cell, at `Block:64`, `PSQ:16` and `Parent:112` is correct, and
`Parent:196` quotes only the true half.

## 4. A2 F-04 — PARTIAL (mechanism CONFIRMED, "bounded by nothing" REFUTED)

Grep run for the spelling set: `grep -n "data_only\|data-only" LSQv2_*.md` → **one** hit for the
field name, `PSQ:134`; `grep -rn "orb_free_list" LSQv2_*.md` → `LQSupport:45/47/153`,
`PSQ:69/98/99/361`.

- `PSQ:134` — "**plus one ORB-only discriminator, `data_only`**" — declared, with **no "Written
  by" row anywhere** (the ORB reuses the two tables indexed `j`; `data_only` is outside both).
- `PSQ:242` (§3.7 cancel clear list) clears `allocated/addrValid/dataValid/has_exception/
  no_valid_translation/in_flight` — **`data_only` is not in the list**, and `PSQ:212`'s drain-pop
  clear is "the ctrl entry". So the bit that `PSQ:225`'s `eligible` test reads has no setter and
  no clearer: a recycled ORB slot is born carrying its predecessor's kind — the same defect class
  ADR §20 **G-3** ruled for `sta_done` (`ADR:257`). **CONFIRMED** (V4's independent input verified).
- `PSQ:146`/`PSQ:98` — "An ORB data-only entry **moves no credit at all** … it consumes a slot
  from `orb_free_list`" — versus the set's **one** stated invariant, `LQSupport:45`:
  "**`credits == psq_free_list.free_entries + orb_free_list.free_entries`**". The equality is
  broken the moment a data-only slot is taken (reset satisfies it: `20 = 16 + 4`). So the
  credit pool and the physical pool diverge by (live data-only) minus (unreleased reservation
  headroom), and `free_credits` can be positive with **both** lists empty.
- **Empty `orb_free_list`: no rule.** `write_data`'s early form (`PSQ:42`) declares a *rate*
  bound only ("`≤ storeDataPorts + VStoreDataPorts` calls/cycle") and no `rdy()`; `PSQ:158` names
  exactly one destination; contrast the case the set *does* handle — `alloc_tlb_txn`, `PSQ:40`:
  "**Table full ⇒ no id ⇒ the caller schedules a RETRY**". Nothing analogous exists for either
  free list, and `PSQ:150`'s "allocate the slot's entry from the free list" is silent on both
  lists being empty. **CONFIRMED** — undefined state, BLOCKER class.
- **"Bounded by nothing" — REFUTED.** The temp-store exists only for a uop whose STD has landed
  and whose STA has not; that uop necessarily still holds its `vstd[u]` latch (`StoreUnit:99`
  `{uop_id, vs_value[VLEN], delivered-cflow bitmap}` — delivery completes by routing into the
  STA-built per-entry maps), so live `data_only` ≤ `VStdEntries` = **8** at every tier
  (`Block:180`, `Block:201`). The defect is not unboundedness but that **no rule compares that 8
  against `ORBSize`** — `ORBSize = 4` at `MinimalLsqV2Config` (`Block:232`), and the ORB's 16
  parity slots are shared with parked post-STA cflows (`Block:553`), so 8 data-only + 8 parks =
  full, and the 9th STD-before-STA arrival has no slot and no defined behaviour.
- Arithmetic (minimal): `PSQSize=16`, `ORBSize=4`, `PSQCredits=20`; 4 data-only entries ⇒
  `orb_free_list` empty, `free_credits = 20` untouched (mutator 1 hasn't been spent by them),
  all 16 PSQ slots free ⇒ `credits(20) ≠ free(16)+free(0) = 16` — the `LQSupport:45` equality
  fails numerically. `[gap]` for the resolution (back-pressure the early form / restore a credit
  / a tier-invariant `ORBSize ≥ VStdEntries`).

## 5. A7 F-03 — REFUTED as a spec defect

`ADR:53` (§5, verbatim, end): "The free counter's init = PSQ + ORB entries. **ORB entries never
forward and never translate.**" `ADR:111` (§11, later section, verbatim): "stale marks live on
LRQ (load cflows) / **PSQ+ORB (store cflows)** entries … **per-entry re-translation**". §20
`ADR:229` keeps `W4a` = "the **entry-driven `translate_req` re-issue → DTLB**".
Per the brief's rule "later sections amend earlier ones", §11 governs §5. The specs do not
"patch" silently: the harmonisation is stated at all three consumer sites — `Block:51` ("'never
translate' is true only as 'has no translation path of its own' … an ORB entry **IS** the object
of the entry-driven `translate_req` re-issue"), `Block:553`, `PSQ:222`. No rule conflicts.
**Residual is an ADR item** (§5 carries no supersession marker while §11/§16 contradict its
literal wording), not a spec faithfulness defect. REFUTED-vs-claim.

## 6. A1 F-13 — PARTIAL (MINOR)

`Block:49` (verified verbatim): "without the carve-out a FENCE — which has no `sta_done` either —
wedges `drain` at the first one, so the carve-out is mandatory (**G-2 must not recreate the
`retire_ready` defect**)." `Block:406` (verified): "**`retire_ready`'s candidate set is LIVE
ENTRIES WITH STORE BYTES — a zero-cflow placeholder is outside it (BL-1)**". A1 is right that the
*analogy* is loose — G-2 fixes the `drain` frontier, which has no "(with store bytes)" test, so
the `retire_ready` mechanism A1 points at cannot be "recreated" there. But the rule itself is not
vacuous: the `drain` carve-out's necessity is independently established in the same sentence
("wedges `drain` at the first one") and at `PSQ:251`. Severity MINOR (rationale wording), no gap.

## 7. A10 F-04 / A6 F-02 / A7 F-01 — CONFIRMED (MAJOR, named-home class)

`grep -c "NSQ-empty ∨ free_credits ≥ head" LSQv2_VectorLSQ_SubBlock_Spec.md` → **0**. The file
states the superseded two-term conjunction twice:
- `VectorLSQ:16` — "admission = `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`".
- `VectorLSQ:100` (§3.1 #2) — "stores — ONE VSQ entry (in order) + `nsLsElem` PSQCredits at the
  admission edge (`VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`, I1 / ADR 0043 §11 …)".
Three-term sites verified: `Block` 3, `Parent` 5, `PSQ` 4, `VSQ` 2 (`VSQ:18`, `VSQ:96`).
`ADR:247` "NSQ HEAD PRIORITY closes the starvation" names `Homes: … **VectorLSQ §1 (the
vector-store admission gate)**`. So this is the exact class BRIEF §7.2 flags (ruled but never
applied at its own named home) **and** an axis-B contradiction at the same edge. CONFIRMED,
MAJOR, no ruling needed — the fix is mechanical (add the conjunct at `:16`/`:100`).

## 8. ADR §2.3 / the real ORB sizing rule + arithmetic at every tier

**§2.3 does not exist.** The ADR's section map (verified by heading grep): §2 at line 29, §2a at
line 37 — no §2.3. `ADR:31` (the actual §2 paragraph) reads: "The ORB serves the dispatch→STA
window — **that window, not the resulting size, is what does not scale with `PSQSize`; the size
itself is `ORBSize = PSQSize/4` (§17, reconciled at §20)**." Note that `ADR:230` (§20) *quotes a
sentence that appears nowhere in the ADR* — "for the dispatch→STA window only (constant,
independent of `PSQSize`)" — while in the same bullet ruling "the ADR has **no** §2.3, so the
former 'this section' pointer was phantom". Real authority: **size = `ADR:192` §17 `g-2`
`ORBSize = PSQSize/4`; rationale = `ADR:31`; liveness bound = `Block:240`/§2.6**.
Dangling "ADR §2.3" citations at HEAD: **8 sites** — `Block:176, 196, 205, 240, 245, 676, 754`
(the grep counts 6 lines in `Block`, 2 in `PSQ`: `PSQ:99`, `PSQ:374`; `Block:754` is the §8
reconciliation row itself). CONFIRMED as bad-citation (axis C, MINOR each; the substance is
correct, so this is not a sizing defect).

Arithmetic from `Block` §2.2 / §2.4 / `Block:232` (MaxFlowNum = VLEN/8):

| config | `PSQSize` | `ORBSize` | `PSQCredits` | `MaxFlowNum` | `ORBSize ≥ MaxFlowNum` | `PSQCredits ≥ MaxFlowNum` |
|---|---|---|---|---|---|---|
| parity VLEN=128 | 64 | 16 | 80 | 16 | 16 ≥ 16 ✓ | 80 ≥ 16 ✓ |
| x2 VLEN=256 | 128 | 32 | 160 | 32 | 32 ≥ 32 ✓ | 160 ≥ 32 ✓ |
| x4 VLEN=512 | 256 | 64 | 320 | 64 | 64 ≥ 64 ✓ | 320 ≥ 64 ✓ |
| `MinimalLsqV2Config` | 16 | 4 | 20 | 16 | **4 ≥ 16 ✗** | 20 ≥ 16 ✓ (tightly) |

The ✗ is **not a spec defect at HEAD**: `Block:196`, `Block:245`, `ADR:192`, `ADR:230` each state
in terms that it fails at minimal and that `ORBSize ≥ MaxFlowNum` was struck as a tier-invariant
claim ("it **fails at `MinimalLsqV2Config`** (`ORBSize = 4 < MaxFlowNum = 16`)"). What the struck
claim *did* leave open is the coupling that would have prevented §2 and §4 above — the ORB is now
constrained only by `PSQCredits ≥ MaxFlowNum`, which bounds a uop's **cflows**, never its
**data-only temp-stores**. That is the real surviving gap, not the citation.

## 9. A3 F-01 / F-02 — both real; F-02 is the BLOCKER

**F-02 (`MB:96`, completion on predecessor's bits) — CONFIRMED.** `MB:96` (§3.2 #3) frees the
slot: "set `done`; clear `complete_pending`; **free the slot (available for `alloc_slot` from the
next cycle)**". Greps run: `grep -n "alloc_slot|clear|reset" LSQv2_MergeBuffer_SubBlock_Spec.md`.
The `alloc_slot` payload (`MB:46`) writes identity/shape/`entry_id` only; `MB:67`'s field row is
the whole `alloc_slot` write set. **Never cleared anywhere**: `elem_valid` (`MB:74`, reset `0`,
written only by "cflow return beat"), `data_bytes` (`MB:73`, reset "—"), `has_exec_context`
(`MB:70`), `mask`/`old_vd` (`MB:68`/`MB:69`), `fault_info/fault_elem/has_fault` (`MB:75`), `done`
(`MB:72` — set only, no clearer at all; A3's own F-15). Completion condition (`MB:90`) is
literally "every participating element valid" over `elem_valid`, plus the `has_fault` branch.
Scenario: slot *s* fires for uop A (all 16 `elem_valid` bits set), frees next cycle, is
re-allocated to uop B (different `entry_id`, same `uop_idx` window). B's first arrival sets
`elem_valid[e]` (already 1) and `MB:86` re-evaluates completion → **TRUE on 15 predecessor bits**
→ `create_vec_load` with stale `data_bytes`. Worse and cheaper: if the predecessor's `mask` was
all-zero, the new occupant's participating set evaluates EMPTY at the `alloc_slot`/
`vec_exec_context` edge — which `MB:71` explicitly makes a completion trigger ("also on the
`alloc_slot`/`vec_exec_context` edge for the vacuous and below-`vstart` cases") — and the stale
`has_exec_context` removes the §3.2 #4 wait, so B completes with **no arrival at all**. The
`entry_id` stale filter (`MB:83`) does not help: it drops *late beats*, not *residual state*.
BLOCKER, CONFIRMED.
**F-01 (`MB:69`, index space) — CONFIRMED (MAJOR).** `MB:69`: "`mask[e]` … per-element bit,
**`e ∈ [0, VLEN/EEW)`** of the slot's EEW" (uop-local). `MB:77`/`MB:90`: participation =
"`vstart ≤ e < min(vl, vl_eff)` ∧ `mask[e]` ∧ `[uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))`" and
`MB:110`: "the smallest `e' ≥ vstart` **inside the uop's own range** … with `mask[e'] = 1`" — the
same `e` is instruction-global there (that is the only way ADR §20 **G-13**'s third term can do
its job: "the window is the INSTRUCTION's while this slot is ONE uop's"). For `uop_idx ≥ 1` a
global `e` exceeds `mask[VLEN]`/`elem_valid[MaxFlowNum=16]`: out of range for LMUL>1, so the two
statements cannot both be implemented. Real; fix by naming one space and offsetting
(`mask[e − uop_idx·(VLEN/EEW)]`) at every `mask`/`elem_valid`/`old_vd` index site.

## 10. Meta — is §13's "Monotone; no deadlock" sound *as an argument*?

**First, a citation correction: the phrase is not in §5.** `grep -n "Monotone" ADR` → the sentence
"**Monotone; no deadlock.**" is at **`ADR:140`** (§13's liveness invariant), not in §5. §5
(`ADR:53`) supplies only the mechanism ("entries lacking address or data prefer to stay; the
oldest-best entry promotes into PSQ; a new issue may replace the youngest PSQ entry into ORB …
The free counter's init = PSQ + ORB entries") and the "never forward and never translate" clause.
Any argument attributed to "§5's monotone/no-deadlock" is quoting a sentence that does not exist
there — report as absent, not paraphrased in from a neighbour.

**The argument is unsound as written**, for two independent reasons, both provable from the text:
1. **Quantifier slip.** The premise guarantees the PSQ holds "the **oldest** in-flight cflows"
   (plural ⇒ every cflow of the oldest store) or, weakened by the specs to what the policy
   actually preserves, "**the single oldest in-flight cflow**" (`PSQ:21`). The conclusion needs
   the **∀ over the oldest uop's cflow set** (`PSQ:184`, `Block:46`). No rule bridges them, and
   §2/§4 above show the gap is reachable.
2. **The defence's own mechanism inverts the premise.** The 2026-10-08 criticism is right:
   evict-youngest is precisely the rule that puts a *younger* entry in the PSQ and an *older* one
   in the ORB — `PSQ:226` now concedes it ("**It does not preserve 'the PSQ's contents are all
   older than the ORB's'**") and `PSQ:21` concedes `min(ORB) < max(PSQ)`. So the policy invoked
   as the guarantee is the policy that destroys the invariant the chain needs; the chain survives
   only by quietly re-basing on the global minimum, which is insufficient.
3. **The starter clause is false on this set's numbers**: "credits admit up to `PSQSize` before
   any park" vs `free_credits` init `PSQSize + ORBSize` (`PSQ:98`) and a park trigger of "no free
   PSQ slot" (`Block:553`).
   `ADR:137` §13's accepted-cost bullet — "the ORB's ROB-freeing benefit is **reduced** — an
   ORB-resident store holds the ORB head until it promotes, **bounded by PSQ drain progress**.
   This is a deliberate trade against the row-6b park's pipe-instance stall" — carries the same
   circularity: an ORB-resident *store* (not cflow) is un-retirable, hence undrainable, hence the
   "PSQ drain progress" it is bounded by is the very quantity its hold sets to zero.

So: sound in shape (a monotone-potential argument), unsound in its premise, and its two stated
safety nets (the credit starter, the drain-progress bound) both fail on the set's own arithmetic.
This is the "ADR's own 'no deadlock' assertion is not evidence" case — three of the four items in
§§2–4 above need an architect ruling, not a spec edit.

## 11. Where Phase-1 reviewers disagree, and who is right on the text

A3's slice closes the **FENCE / zero-participation** chain as clean; A17/A2 attack the
**resource machines**. Both are right, and they are not talking about the same rules:
- A3's discharge is supported at HEAD: the placeholder path is genuinely fixed — `ADR:225` M3
  gives the VSQ free a second trigger; `Block:406` removes placeholders from `retire_ready`'s
  candidate set; `ADR:256` G-2 carves them out of `drained`; `Block:554`/`ADR:142`-era G-21 make
  the zero-participation store retire vacuously-but-correctly, and `PSQ:142` (G-12) releases its
  full reservation on the W19 edge. I found no counterexample to that chain.
- A17/A2 are right that the **resource** machines do not discharge: `PSQ:21` vs `PSQ:184`
  (quantifier), `Parent:193` vs `Parent:195` (identical predicate), `PSQ:146` vs `LQSupport:45`
  (equality broken by an unaccounted slot). Each of these is a chain premise, not a chain
  conclusion, and the ADR's own liveness paragraph is the source of two of them.
- Disagreement resolved against A2 on one point only: `A2 F-04`'s "bounded by nothing" is refuted
  by the transitive `VStdEntries = 8` bound (§4), while `A1 F-04`'s MAJOR should be MINOR (§3).

## 12. Checked and clean (this session, same evidence rules)

- `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` verified by hand at all four configurations in
  §8; the `PSQSize = 4·MaxFlowNum` ⇒ `PSQCredits = 5·MaxFlowNum` derivation at `Block:240` is
  correct.
- Single-owner credit accounting: `PSQ:98` is the only storage site; `state_psq_credits` is
  DELETED at `Parent:95`; the four-mutator list `PSQ:144` is closed at four, and the G-1 residual
  term (`psLsElem_latched − k`) and the G-9 data-only no-decrement are consistently restated at
  `PSQ:146`/`PSQ:98`/`PSQ:212` (the problem is the *invariant*, not an inconsistent mutator list).
- ORB-no-drain: `PSQ:200`, `PSQ:222`, `Block:553`, `PSQ:225` all agree the ORB has no D-Cache
  interface and that `eligible` excludes data-only and stale/Nacked entries; `ADR:140`'s clause
  (1) is faithfully translated.
- `sta_done`'s admission-edge clear (G-3) is present at `Block:45`, `PSQ:140`, `Parent:95`'s
  neighbourhood and `VSQ` §7 row — the recycled-VSQ-id hole is closed.
- §20 M6's per-cflow `write_addr` form, `≤ storeAddrPorts + VStoreAddrPorts` bound, first-call
  release/latch effects: `PSQ:41`, `PSQ:150`, `PSQ:152`, `PSQ:154`, `ADR:228` agree.
- The three-term admission conjunction is stated identically and correctly at `Block:64`,
  `Block:550`, `PSQ:16`, `PSQ:140`, `Parent:112`, `Parent:196`, `VSQ:18`, `VSQ:96` — the only
  divergent site is VectorLSQ (§7).

## 13. Not covered / out of reach

Model or test execution (none run, per BRIEF §8). Items outside these claims: A17 F-03 (TLBI
re-translation discriminator), A17 F-04/F-06 (trap-vs-drain, `is_before` liveness gate), A2
F-05/F-08/F-09, A3 F-03–F-08, and the DTLB/IQ external-file obligations. `VStdEntries`'s exact
free edge was reasoned from `StoreUnit:99`/`StoreUnit:169`, not from a stated rule — if the vstd
latch is released before STA, §4's bound of 8 also disappears and A2's "bounded by nothing"
becomes literal.
