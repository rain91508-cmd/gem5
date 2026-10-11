# V2 — adversarial verification: the squash/cancel credit-return path — LSQv2 review 2026-10-09

Phase-2 verifier slice: re-derived from primary text at HEAD `720fef444f` (branch `pycpcpu`→`pycpu`). Read-only;
no spec/ADR/code edited. Every line below read via `sed -n '<n>p'` or `grep -n` at HEAD; none inherited.

## Cluster verdict

**REAL.** One root cause, two distinct defects. **(D1)** ADR §20 G-1 (adr:255) rules a **three-branch** cancel
return and PSQ §3.0/§3.7 implement it and conserve exactly; the superseded **two-branch** taxonomy nevertheless
still stands at **six** sites (three named by Phase 1 — Parent:137, Block:662, VSQ:47 — and three MISSED:
Parent:258, Parent:281, VSQ:149), and Parent:137's parenthetical asserts the rationale G-1 struck while the
same cell's zero-participation sub-case applies the G-1 formula. Parent §6's `test_squash_fanout.py` pins the
two-branch form; PSQ §6's `test_redirect_clean.py` pins the three-branch form — the set's own acceptance
artifacts are mutually unsatisfiable on one edge. **(D2)** G-1's new latch has no lifecycle: `psLsElem_latched`'s
claimed §3.7 clear does not exist, its claimed §3.0 re-latch does not exist, and the branch key `sta_nsLsElem`
is never reset at admission — a recycled VSQ id mis-returns credits after any occupant that drained or vacuously
retired. A11/A6/A14/A17 all describe the same cluster correctly; the A11-vs-A17 "15 vs 1" is not a disagreement.

## Step 1 — the authority, verbatim

- **§20 G-1 (adr:255):** "**§20 G-1 — a partially-allocated uop's cancel return is `+1` per freed entry PLUS the
  latched residual** (five-review round, BLK-2; **amends §15 R1 and §20 M6(a)**). … A cancel after `k < psLsElem`
  calls therefore nets `k − psLsElem < 0` — cross-line scalar strands 1, a maximal vector uop up to 15 …
  **RULED:** the PSQ **latches `psLsElem` at the allocation-beginning `write_addr` call** … and §3.7's mutator 4
  returns, per canceled uop: full `nsLsElem` if not-yet-STA'd; **`+1` per allocated entry PLUS `psLsElem_latched − k`**
  if STA'd. §15 R1's two-branch taxonomy gains this third branch. Indivisibility of the run is **not** assumed."
  Ruled return, symbolically: `R = nsLsElem` if `sta_nsLsElem` unwritten; `R = k + (psLsElem_latched − k) =
  psLsElem_latched` if written and mid-run; `R = psLsElem` if fully allocated. Full-life sum
  `−nsLsElem + (nsLsElem − psLsElem) + k + (psLsElem_latched − k) = 0` (PSQ:144 verbatim: "`−nsLsElem` (mutator 1)
  `+ (nsLsElem − psLsElem)` (mutator 2) `+ psLsElem` (mutator 3 + mutator 4) = 0").
- **§15 R1 (adr:170)** as amended carries the same RULED text ("three branches, not two"); its pre-amendment
  sentence — "a **STA'd** uop returns `+1` per allocated entry … returning it again would over-return by exactly
  that delta" — is the lineage Parent:137 froze in place.
- **§14 G-1 (adr:147)** is **not** a credit ruling — it is "the third `raw-check-complete` fire site". The task
  brief's "amending §15 R1 and §14 G-1" mis-frames the lineage; the true chain is §14 **G-9/G-10** (adr:155/156) →
  §15 R1 → §20 M2/M6 → §20 G-1. No later amendment supersedes §20 G-1 (§20 G-12/G-21/G-22 build on it, at PSQ:142,
  :311, :351).

## Step 2 — every rule-stating site, marked (grep run: `grep -rn "psLsElem\|nsLsElem\|sta_nsLsElem\|psLsElem_latched\|redirect_clean" docs/block_spec_cl/`)

Line-hits per file (15 specs): Block 58, PSQ 49, VecLSQ 32, VSQ 31, Parent 30, StoreUnit 23, TBInject 14,
LQSupport 9, LoadUnit 3, StoreSet 2, MB 2, VLQ 1, LRQ 1, RAW 1, RAR 0 (+ external `ReadOperand` 4). Raw substring
occurrences (`grep -o`; tokens nest): PSQ 234, Block 147, Parent 92, StoreUnit 81, VSQ 76, VecLSQ 61, TBInject 40,
LQSupport 17, StoreSet 4, LoadUnit 5, LRQ 2, MB 2, VLQ 1, RAW 1, RAR 0. Sites that state **the return rule**:

| Site | Formula (verbatim, abridged) | Form |
|---|---|---|
| PSQ:140 §3.0 | "the cancel path (mutator 4) returns the outstanding credit computed here (§3.7 — **the three-branch form** … amended by §20 G-1)" | G-1 ✓ |
| PSQ:142 §3.0 | zero-participation: "`k + (psLsElem_latched − k) = 0 + 0 = 0`"; writes `sta_nsLsElem := nsLsElem`, `psLsElem_latched := 0` | G-1 ✓ |
| PSQ:144 §3.0 | STA'd "`+1` per allocated entry **PLUS the latched residual `psLsElem_latched[vsq_id] − k`**"; conservation identity | G-1 ✓ |
| PSQ:242 §3.7 | "contributes **one per allocated entry … PLUS the latched residual** … returns **exactly `psLsElem_latched`**"; clear list = "`nsLsElem_resv / sta_nsLsElem / sta_done`" | G-1 ✓ (clear list gap → D2) |
| PSQ:71/77/79 §2 | record rows; :79 "cross-line scalar strands 1, a maximal vector uop up to 15"; clears as in D2 | G-1 ✓ text, unsound clears |
| PSQ:39/45/98/150/275/311/338/351 | keying/carrier/latch/test rows incl. §6's "**THIRD, PARTIALLY-ALLOCATED case (ADR §20 G-1)**" | G-1 ✓ |
| Block:251 §2.6 | "`+1` per allocated entry **PLUS the latched residual `psLsElem_latched − k` (ADR §20 G-1 — R1's third branch)**" | G-1 ✓ |
| Block:39/755/756 | vocabulary/M2/M6 rows — keying only, no amount | OK (pointer) |
| **Block:662 §8** | "**STA'd** uop returns `+1` per allocated entry on the normal drain free"; cites only "amended by ADR §20 M2"; title "the PSQ computes `credit_return`" | **two-branch ✗** |
| **Parent:137 §3.2 order 3** | general: "`+1` per allocated entry … **(returning more would over-return by the `nsLsElem − psLsElem` STA already released)**"; same cell's sub-case: "`k + (psLsElem_latched − k) = 0 + 0 = 0`" | **two-branch ✗ + mixed** |
| **Parent:258 §6** | test: "not-yet-STA'd ⇒ the whole `nsLsElem`; **STA'd ⇒ `+1`/entry** … free_credits closes" | **two-branch ✗** |
| **Parent:281 §8** | "the conserving composition (… STA'd ⇒ **one per allocated `psLsElem`**) is what the PSQ implements" | **two-branch ✗ (not enumerated by A11/A6/A1)** |
| **VSQ:47 §1.2** | "a STA'd one returns `+1` per allocated entry on the ordinary per-entry free" | **two-branch ✗** |
| **VSQ:149 §3.3 step 3** | "a **STA'd** uop returns `+1` per allocated `psLsElem` entry on the ordinary per-entry free" | **two-branch ✗ (not enumerated by Phase 1)** |
| VSQ:252/273/280/321 | carrier/keying rows, no amount | OK (pointer) |
| LQSupport:43/§5:140 | "credit arithmetic lives with … the **PSQ**" | OK |
| TBInject:115 | mutator census, no amount | OK |
| StoreUnit, VecLSQ, LoadUnit, MB, StoreSet, VLQ, LRQ, RAW, RAR | no return-rule statement (StoreUnit §0:9 "nothing here computes or carries it"; grep) | N/A |

## Step 3 — arithmetic at real numbers (inputs quoted from Block §2)

Quoted: `PSQSize` **64** parity / **16** minimal (`Block:175`, `:232`); `ORBSize` **16** / **4** = `PSQSize/4`
(`:176`); `PSQCredits = PSQSize + ORBSize` (`:177`) ⇒ **80** parity / **:232** verbatim "`PSQCredits` at the scaled
config = `PSQSize + ORBSize` = **20** ≥ `MaxFlowNum` = **16** … **does not scale down**"; `MaxFlowNum = VLEN/8` = 16
at VLEN=128 (`:156`, `:193`); scalar `nsLsElem` = **2** for every scalar store (`PSQ:41` "(2 for every scalar
store)"; ADR §15 R4 adr:173); per-uop max `psLsElem` = `MaxFlowNum` = 16 (`:156` "worst-case cflow count per uop", `:250`).
Net `free_credits` over the uop's life, cancel landing after `k` of `psLsElem` calls:

| Case | two-branch (Parent/Block§8/VSQ text) | G-1 (PSQ §3.7) |
|---|---|---|
| (i) cross-line scalar cancelled mid-run (`ns=ps=2`, k=1) | `−2 +0 +1` = **strands 1** (any tier; 1/20 = 5 % of the minimal pool) | `−2 +0 +1 +(2−1)` = **0** |
| (ii) maximal vector uop (LMUL=8, VLEN=128 unit-stride: `ns=ps=16`, k=1) | `−16 +0 +1` = **strands 15** — **15 of 20 = 75 % of the minimal pool** (A11's number); 25 % at parity | `−16 +0 +1 +(16−1)` = **0** |
| (iii) fully-allocated uop cancelled (k = psLsElem) | `−ns +(ns−ps) +ps` = **0** | **0** — agree (why the leak is intermittent) |
| (iv) zero-participation store (`ps=0`) | `−ns +ns(coalesce) +0` = **0** | **0** — agree |
| (v) recycle overlay (A14): after (ii)-occupant drains, next occupant pre-STA cancel | returns `0 +(16−0)` = **over-returns 14** for a scalar occupant | correct 2 (if records were clean — they are not, see Step 4) |

A11 vs A17: **no disagreement to adjudicate.** A17's "+1 per cross-line scalar" and A11's "1 … up to 15 of 20"
are the same formula `psLsElem − k` on different cases, and ADR:255 itself states both ("cross-line scalar
strands 1, a maximal vector uop up to 15"). A11's "15 of 20" applies only to case (ii) at the minimal tier.

## Step 4 — A14 F-03, mechanically

1. `sta_nsLsElem` reset at admission? **No.** PSQ:140 (the §3.0 admission sentence): the accept "latches the
   reservation in `nsLsElem_resv[vsq_id]` … and at that same edge it **CLEARS `sta_done[vsq_id] = 0`**" — only.
   PSQ:39's `reserve_credits` row likewise. `sta_nsLsElem`'s only writers: `write_addr` first call (PSQ:150) and
   the coalesce zero-participation edge (PSQ:142). Its only clear: §3.7's list (PSQ:242, verified) — cancel only.
   PSQ:77's claimed clear "at the uop's free/dealloc" has **no PSQ edge**: §3.5's pop "clear the ctrl entry, free
   its credit" (+1) only, and §1.1's callee set (`reserve_credits`, `alloc_tlb_txn`, `write_addr`, `write_data`,
   `forward_query`, `set_can_wb`, `redirect_clean`, `mark_stale`, W19-listener) contains no free/dealloc input.
2. §3.7 clear of `psLsElem_latched`? **Absent.** PSQ:242's clear list verbatim = "`nsLsElem_resv[vsq_id]` /
   `sta_nsLsElem[vsq_id]` / `sta_done[vsq_id]`" — `psLsElem_latched` not named; `grep -on "clear…psLsElem_latched"`
   over PSQ → 0 hits. PSQ:79's further claim "re-latched at the next admission, §3.0" is also false — §3.0 (PSQ:140)
   has no such re-latch. The only writer is the allocation-beginning call (PSQ:150) — after admission.
3. Other route? **Partially, which is why "every recycle" overclaims.** The branch selector is "`sta_nsLsElem[vsq_id]`
   being WRITTEN" (Parent:137; PSQ:142 "§3.7 picks its branch by *which* record is written"). After a **canceled**
   occupant the key is cleared (it is in :242's list) ⇒ next occupant clean. An occupant that **reaches STA**
   rewrites both latches ⇒ its own return clean. The mis-return is triggered by every occupant that **wrote the
   key but exited via drain** (§3.5 clears no per-uop record) **or via vacuous retire** (zero-participation store:
   PSQ:142 writes `sta_nsLsElem := nsLsElem` and `psLsElem_latched := 0`, and there is no pop and no cancel to
   clear them — legal `vl = 0` RVV poisons the id). Consequences recomputed: recycled-id pre-STA cancel after a
   zero-participation occupant returns `0 + (0−0) = 0` instead of `nsLsElem_resv` → **whole reservation stranded**,
   and §3.7 then clears `nsLsElem_resv` anyway (the leak is permanent); after a maximal-vector drained occupant
   returns `psLsElem_latched_stale` = up to **16** for a 2-credit scalar → over-return past `PSQSize + ORBSize`.
   PSQ:81 (G-3) explicitly rejects FREE/DEALLOC-clear for the sibling bit and rules the **admission edge** —
   the ruling the two latch fields never received.

## Step 5 — adjudications

- **A11 vs A17 (15 vs 1):** illusory; same formula, different cases; both verified (Step 3 table).
- **A6 vs A11 (Parent:137 "forbids G-1" vs "restates an older rule"):** A6's reading is the operative one.
  Parent:137's parenthetical forbids returning **more than `+1`/entry** — G-1's ruled arm returns exactly more
  than that — and the same file's §6 row (`Parent:258`) converts the two-branch form into the acceptance assert,
  which a G-1-compliant PSQ fails (`PSQ:311` asserts the opposite form). Merely "restating" would be MAJOR; a
  fan-out row + test row that reject the sound mechanism is the BLOCKER class. A11's own report note, however,
  contains a **provenance violation**: the sentence it quotes as G-1 — "Returning `nsLsElem − psLsElem` itself
  again would still over-return by exactly that delta; the extra term is the residual, never the delta" — is
  **not in the ADR** (grep over ADR 0043 → 0 hits for "the residual, never the delta" / "still over-return"); it
  is verbatim at PSQ:144/PSQ:242/Block:251 (i.e. the spec applying G-1), with the first half traceable to the
  superseded §14 G-10 amendment (adr:156). Substance survives on ADR:255's actual words; the misattributed
  quote must be fixed in A11's report. A6's "the parent register has no §20 G-1 entry" verified:
  `grep -c "§20 G-1" Parent` = **0**; `grep psLsElem_latched Parent` = **1 hit**, and it is inside :137 itself
  (the three-branch sub-case in the same cell as the two-branch general rule).

## Step 6 — verdict table

| Claim | Verdict | Load-bearing evidence (all re-read at HEAD) | Minimal repair |
|---|---|---|---|
| A11 F-01 (Parent:137) | **CONFIRMED** (quote verbatim ✓; its ADR cite fabricated → provenance error) | Parent:137 vs adr:255 + PSQ:242 | text fix |
| A11 F-05 (Block:662 + VSQ:47) | **CONFIRMED** — plus 3 sites they missed (Parent:258, Parent:281, VSQ:149) | lines quoted, Step 2 table | text fix (six sites) |
| A1 F-02 (Block:662 §8 row) | **CONFIRMED**; title cites deleted `credit_return` | Block:662 vs Block:251 | text fix |
| A6 F-01 [BLOCKER] (two outcomes at one cycle) | **CONFIRMED as contradiction + pinned-test conflict**; PSQ side sound | Parent:137/:258 vs PSQ:242/:311 | text fix |
| A14 F-03 [BLOCKER] (latch lifecycle) | **CONFIRMED**, corrected scope: after drained or vacuously-retired occupants, not literally every recycle | PSQ:71/77/79 vs :242, :140, §3.5, §1.1 | admission-edge clear mirroring G-3 + add `psLsElem_latched` to §3.7 list — extends fields G-3 never ruled ⇒ **[gap]** (one-line architect ratification) |
| A17 corroboration | **CONFIRMED** (S-6 inputs, +1 cross-line scalar; A11/A17 "disagreement" refuted as category error) | Step 3 | — |

## Checked and clean

§15 R1/§20 G-1 authority chain coherent (incl. "indivisibility not assumed" anchored at PSQ:286's §4 order:
`redirect_clean` step 1, `write_addr` step 4); PSQ §3.0 four-mutator list exhaustive (G-9 data-only row PSQ:146
holds); zero-participation composition (PSQ:142, Parent:137, Block:585) conserves; VSQ/LQSupport/TBInject carrier
rows agree (`(tid, boundary_vsq_id)`, no `credit_return` — PSQ:45, VSQ:47, Parent:137); StoreUnit N/A as A11 said.

## Not covered / out of reach

No CL model or test run (not authorized); the mis-return traces are state constructions from spec text.
The §6.6/`ic_squash` boundary-key seam (A14 F-22) and Parent:137's `sta_done`-vs-`sta_nsLsElem` key choice vs
G-12's own reasoning were checked only insofar as the credit arithmetic depends on them.
