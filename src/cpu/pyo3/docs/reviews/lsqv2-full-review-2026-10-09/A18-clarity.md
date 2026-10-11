# Axis E — clarity / self-containedness — LSQv2 review 2026-10-09

Reviewer: Phase-1 axis E (read-only). Files: the 15 `LSQv2_*.md` specs (alias table BRIEF §1).
All line numbers below were re-read or re-grepped at HEAD `720fef444f` this session; `wc -l`
totals 4,360 lines (BRIEF §1's per-file column sums to 4,360; the task prompt's "4,677" does not
match the tree — the per-file table is correct, the sum in the prompt is not).

## Verdict

The set is **not yet clear and self-contained**, and the failure is concentrated in three places.
First, six behavioural rules can be read two ways with an observable architectural difference, and
two of them (RAR's admission rate, MergeBuffer's NC idempotence) are *self-declared* contradictions
that instruct the implementer not to choose — as written those two are not implementable. Second,
the ordering law that the whole set hangs on (`is_before`/`is_not_before`/`is_after`) is defined
with an optional alternative form that inverts the relation, and the load-side space in which ~37
of its uses run has three mutually exclusive declared moduli. Third, the amendment layer is woven
into the normative body at a density that obstructs reading: 74 table cells exceed 1,500 characters
(max 7,270), 382 blocks exceed 1,200, 17 lines have an unbalanced `**` emphasis run, and the worst
single cell carries 85 `§`-references and nesting depth 5. Normative *force* is comparatively
healthy (must/never dominate; "should" appears 10 times set-wide, mostly inside quoted rulings),
and no §8 register carries a live ruled-open flag. Presentation is the tax; the ambiguities are
the risk.

## Censuses

### E-1 Normative-force words (whole file, word-boundary, case-insensitive)

| file | must | shall | should | may | required | forbidden | never | always | total |
|---|---|---|---|---|---|---|---|---|---|
| Block_Spec | 84 | 0 | 1 | 25 | 10 | 1 | 159 | 9 | 289 |
| LoadQueueRAR | 9 | 0 | 0 | 4 | 1 | 0 | 27 | 2 | 43 |
| LoadQueueRAW | 11 | 0 | 0 | 1 | 2 | 0 | 32 | 4 | 50 |
| LoadQueueReplay | 18 | 0 | 0 | 12 | 4 | 1 | 108 | 6 | 149 |
| LoadUnit | 13 | 0 | 0 | 8 | 5 | 0 | 83 | 1 | 110 |
| LQSupport | 6 | 0 | 0 | 4 | 1 | 0 | 17 | 0 | 28 |
| LSQParentCL | 22 | 0 | 2 | 5 | 1 | 0 | 78 | 8 | 116 |
| MergeBuffer | 15 | 0 | 1 | 6 | 6 | 0 | 63 | 7 | 98 |
| PhysicalStoreQueue | 38 | 0 | 0 | 16 | 4 | 0 | 130 | 10 | 198 |
| StoreSetCL | 16 | 0 | 1 | 7 | 1 | 0 | 46 | 1 | 72 |
| StoreUnit | 11 | 0 | 0 | 9 | 5 | 0 | 55 | 6 | 86 |
| TestbenchInjection | 37 | 0 | 0 | 5 | 1 | 4 | 58 | 0 | 105 |
| VectorLSQ | 20 | 0 | 2 | 4 | 7 | 0 | 59 | 0 | 92 |
| VirtualLoadQueue | 11 | 0 | 0 | 1 | 1 | 0 | 28 | 3 | 44 |
| VirtualStoreQueue | 14 | 0 | 0 | 9 | 3 | 0 | 85 | 2 | 113 |
| **set** | **325** | **0** | **10** | **116** | **53** | **7** | **1014** | **61** | **1586** |

`shall` is unused; `must`/`never` carry the obligations. `should` = 10 sites, all but one inside a
quoted ruling or a tombstone (`Block:448`, `Parent:213/246`, `MB:85`, `StoreSet:232`,
`VectorLSQ:60`, `Block`/`PSQ`/`StoreSet` §-quotes). "may" is overwhelmingly **epistemic** ("a stale
id may sit beyond…"), not permissive; the true permissive permissions are
`Block:402` ("These may change without an ADR"), `Block:362` ("What the LSQ may assume"),
`Block:58` (the quadrant form, F-02), `PSQ:33` ("implementation detail the ADR does not rule", F-07)
and `StoreSet:100` ("implementation-defined", F-22).

§3-only force density (heuristic, reproducible): lines in `## 3` of the file with ≥40 chars; a line
"carries force" if it matches
`must|shall|required|require|forbidden|never|always|only setter|hard raise|hard error|RULED|assert|normative|invariant|NOT adopted|is not`;
otherwise it is counted "narration-risk" if it is a declarative present-tense action sentence
(`The X sets/fires/clears/latches/…`).

| file | §3 lines | with force | force % | narration-risk |
|---|---|---|---|---|
| Block_Spec | 112 | 51 | 45% | 10 |
| LQSupport | 15 | 3 | 20% | 2 |
| LSQParentCL | 77 | 46 | 59% | 8 |
| LoadQueueRAR | 19 | 13 | 68% | 0 |
| LoadQueueRAW | 21 | 12 | 57% | 2 |
| LoadQueueReplay | 41 | 24 | 58% | 3 |
| LoadUnit | 69 | 41 | 59% | 5 |
| MergeBuffer | 33 | 25 | 75% | 0 |
| PhysicalStoreQueue | 79 | 49 | 62% | 5 |
| StoreSetCL | 36 | 22 | 61% | 3 |
| StoreUnit | 64 | 39 | 60% | 3 |
| TestbenchInjection | 38 | 24 | 63% | 2 |
| VectorLSQ | 29 | 19 | 65% | 0 |
| VirtualLoadQueue | 30 | 17 | 56% | 2 |
| VirtualStoreQueue | 70 | 43 | 61% | 9 |

Sites where a behavioural rule carries no force marker at all (narration read as description, not
obligation) are concentrated in `Block §6` (flows), `VSQ §3.2` and `Parent §3.2`; examples are
F-13 (`Block:505` "cycle annotations are typical") and F-14 (`LRQ:86` reset value stated as data,
not as an obligation). No case was found where force attaches to a *comment* instead of the rule —
the set's habit is the opposite (force inside the parenthetical archaeology, plain narration
outside it); `Block:49` is the clearest instance, quoted in F-24.

### E-2 Hedge census (the words the brief names)

| word | set total | attribution | decision made in the set? |
|---|---|---|---|
| roughly | 0 | — | — |
| typically | 1 | LRQ:110 | yes — §5 "the 1/cycle re-issue rate is the conservative stand-in (assumed decision, §3.3)"; the port bound itself is stated `1/cycle` (F-20) |
| usually | 0 | — | — |
| effectively / basically / of course / obviously / unsettled / one could | 0 | — | — |
| simply | 15 | Block:57, RAR:17, RAW:22, LRQ:158, LoadUnit:116/167/213, PSQ:79/108/132/134, StoreUnit:122, VectorLSQ:109, VSQ:104 | emphasis only; no decision hidden |
| note that | 2 | LRQ:253, VSQ:307 | inside tombstone prose; rule is stated |
| TBD | 3 | Block:137, Parent:197, StoreSet:225 | all three are quotations of a discharged flag ("the former 'value TBD' is closed") — clean |
| not settled | 3 | Block:81 (×3) | one is the technical "allocation phase has not settled"; the other instance in `Block:377` is the live one (F-…) — see F-04's sibling note below |
| advisory | 7 | Block:310/517, Parent:67/153, VSQ:37/121/249 | technical status of `retire_pos`; rule is explicit (advisory watermark; `retire_pos = −1` is a hard error) — clean |
| in practice | 1 | VectorLSQ:109 | inside "In practice the shape reaches the cflow formers off the ports" — a reasoning aside, rule is stated — clean |
| reported, not | 2 | Block:377, MergeBuffer:85 | **both are live open decisions** — Block:377 "the question is **reported, not settled**" (load-side `field_idx`/`chunk_idx` carrier, no ruling anywhere in ADR §12–§20 — grep `field_idx` shows it only on `execute_vec_store`); MergeBuffer:85 → F-04 |
| pending (as status) | 14 of 272 | RAW:20, LoadUnit:38/292/304, Parent:149, MB:116, PSQ:158/378/385, StoreUnit:104/306, VectorLSQ:91/218, VSQ:317 | the other 258 are the `pending_*` buffer idiom (pymtl3 CL discipline) and are not hedges. The 14 lines matched a status-shaped pattern (`pending` + ruling/flag/decision/register/item); of those I read `PSQ:378`, `PSQ:385`, `VectorLSQ:218`, `LoadUnit:304` and `StoreSet:225` individually — every one is a CLOSED/tombstone sentence or a negation ("recorded, **not pending**", "**neutral pending ruling** → now HARD RAISE"). The remaining nine were not individually read, so this row is a pattern count, not a verdict on all 14. |

The one genuinely open item this census produced is `Block:377` (load-side `field_idx`/`chunk_idx`
carrier). It is honest — the ADR has not ruled it (grep of ADR 0043 §12–§20 for `field_idx` finds no
ruling) — so it is an axis-C gap, not an axis-A faithfulness defect, but it is the only place where
the set says "reported, not settled" about a *mechanism* rather than a bookkeeping id.

### E-3 Oversized table cells (class 6)

Per file: max single-cell length, count of cells > 1,500 chars, total cells.

| file | max cell | at | cells > 1500 | all cells |
|---|---|---|---|---|
| Block_Spec | 6223 | :49 | 8 | 907 |
| LoadQueueRAR | 1125 | :72 | 0 | 143 |
| LoadQueueRAW | 3185 | :44 | 2 | 204 |
| LoadQueueReplay | 2821 | :69 | 7 | 274 |
| LoadUnit | 3011 | :59 | 6 | 299 |
| LQSupport | 1103 | :153 | 0 | 141 |
| LSQParentCL | 5199 | :166 | 20 | 336 |
| MergeBuffer | 1914 | :69 | 3 | 257 |
| PhysicalStoreQueue | 3593 | :313 | 9 | 306 |
| StoreSetCL | 1875 | :46 | 2 | 158 |
| StoreUnit | 3063 | :66 | 7 | 286 |
| TestbenchInjection | 3931 | :155 | 3 | 134 |
| VectorLSQ | 7270 | :70 | 3 | 239 |
| VirtualLoadQueue | 1730 | :34 | 1 | 166 |
| VirtualStoreQueue | 3174 | :250 | 3 | 277 |
| **set** | **7270** | | **74** | 4127 |

Top 15 set-wide (chars · file:line · cell index · opening text):

1. 7270 · VectorLSQ:70 · #4 · "**The cross-uop config of ONE in-flight vector INSTRUCTION** — the eleven fields…"
2. 6223 · Block:49 · #2 · "The **five** ordering frontiers — `st_addr_ready`, `drain`, `visibility`, `retire_ready`, …"
3. 5199 · Parent:166 · #3 · "**ADR §14 G-3 — the 4th VSQ-id prefix pointer; closes g-R5-facts and g-dealloc-source:** …"
4. 4583 · Block:58 · #2 · "**The three ordering predicates every frontier/age test in this spec set is written in**…"
5. 3931 · TBInject:155 · #2 · "type recorded on every PA request; probe-skip counter > 0 on NC accesses…"
6. 3737 · Parent:81 · #3 · "**`(rob_idx, uop_idx) → lq_idx` (+ the uop's `mb_index` echo) — g-V5 RULED (ADR §17).**…"
7. 3672 · Block:181 · #5 · "**`ls_insts[]`** is the per-INSTRUCTION record that **REPLACES the VectorLSQ `uops[]` table**…"
8. 3593 · PSQ:313 · #2 · "VSQ-id frontier facts (addr-visible / drained / visible / **`cflow-resident` / `raw_check_…"
9. 3463 · TBInject:67 · #2 · "For loads: the stub calls `execute_vec_load(tid, rob_idx, **uop_idx**, base_vaddr, stride,…"
10. 3403 · Block:157 · #3 · "**Uops per vector instruction** — decode's split factor (XS §4.3.1…)"
11. 3360 · VectorLSQ:78 · #3 · "the whole-chunk uop — `VLENB/8` flows of 8 B each at `base + 8·slice`…"
12. 3185 · RAW:44 · #5 · "The store-side CAM query driver (§3.3) — ONE payload slot per store **cflow**…"
13. 3174 · VSQ:250 · #2 · "**The R4 split, tested end to end:** after the head walk the entry is still `allocated`…"
14. 3063 · StoreUnit:66 · #3 · "`(tag=ADR 0022 `is_sq=1` + **`is_frag1` = the cross-line LINE INDEX** (ADR §20 M5…)"
15. 3053 · Parent:261 · #2 · "backward-bus fields vs child state; the two fence.i ordering constraints…"

Counting non-table prose lines as well, the set has **382 blocks over 1,200 characters**, of which
the five largest are `TBInject:169` 8,022 · `VectorLSQ:70` 7,270 · `Parent:270` 7,867 ·
`TBInject:125` 6,759 · `TBInject:124` 6,949.

### E-4 Worst 10 sites by obstruction (chars · nesting depth · `[` asides · `**` pairs · `§` refs)

| # | site | chars | depth | `[` | `**` | `§` | the rule the reader needs, in one line |
|---|---|---|---|---|---|---|---|
| 1 | TBInject:169 | 8022 | 2 | 9 | 69 | 66 | The harness's v1-delta list: which four monkey-patched TB callers each v2 obligation replaces. |
| 2 | Parent:270 | 7867 | 2 | 0 | 81 | 58 | The parent spec replaces v1 `LSQParentCL_SubBlock_Spec.md` wholesale; its W-table is the only wiring. |
| 3 | VectorLSQ:70 | 7270 | 3 | 4 | 44 | 28 | `ls_insts[rob_idx]` holds only cross-uop config; per-uop state rides the IQ entry; free at the instruction's last uop. |
| 4 | TBInject:124 | 6949 | 2 | 1 | 39 | 30 | The DTLB responder must run `classify(paddr, pbmt)` and stamp the echoed `epoch`/`tlb_hint`. |
| 5 | TBInject:125 | 6759 | 4 | 2 | 55 | 21 | Expose per-`memoryType` request counters and assert zero `VAProbeReq` when `¬isCacheable`. |
| 6 | Block:49 | 6223 | 2 | 0 | 35 | 26 | Each of the five VSQ-id frontiers: its object set, its hold condition, its settled escape, its consumer. |
| 7 | VSQ:9 | 5379 | 5 | 6 | 17 | 50 | ADR cross-reference header only — no rule; delete-or-move candidate. |
| 8 | Parent:166 | 5199 | 2 | 2 | 39 | 23 | `retire_ready` = oldest **live** VSQ entry **with store bytes** not yet (`sta_done` ∧ resident ∧ check-complete). |
| 9 | PSQ:9 | 5029 | 3 | 7 | 22 | 85 | ADR cross-reference header only — the single densest `§` load in the set (85). |
| 10 | PSQ:232 | 4967 | 3 | 5 | 33 | 26 | RAW fires at three sites; sites 2 and 3 are the PSQ's, both on `W4b`, once per `(cflow, epoch)`. |

**Recommendation (not a rewrite):** the set would be materially clearer with a **normative body +
amendment notes split** — the rule in the body/table cell, the ruling id / supersession / reviewer
provenance in a per-section notes block or the §8 register it already maintains. Evidence that the
split is what the reader needs, not a style preference: (i) 10 of the top-15 cells are §8/§7
audit prose living inside behavioural tables; (ii) `PSQ:9` and `VSQ:9` carry 85 and 50 `§`-citations
in a header that contains no rule; (iii) the worst cells interleave *three* speech acts — the rule,
the argument for the rule, and the history of a superseded rule — so the reader must first decide
which layer wins. `Parent:213` and `Block:228` already model the alternative ("Nothing here reads as
open", "the flag's `Homes:` is a floor"), and `Block:739` states the desired convention explicitly:
"**Amendment history of this clause … is recorded in §8's G-3 row, not in this cell; the full rule
and its rationale live at §3.6**" — the set has the rule; it is applied inconsistently.

### E-5 Markup / table integrity

* **0** column-count mismatches across all 15 files (script re-counts `|` after removing escaped
  `\|`; every `…none \| (faulting-cflow id…)` style cell is correctly escaped — see "Checked and
  clean").
* **17** lines carry an **odd number of `**` markers**, i.e. an emphasis run that does not close on
  its own line. All 17, verified by `l.count('**') % 2` (marker count in brackets): `PSQ:232` [67],
  `Parent:50` [53], `PSQ:9` [45], `PSQ:158` [45], `StoreUnit:66` [45], `Block:626` [35],
  `StoreUnit:53` [33], `StoreUnit:138` [25], `RAR:17` [21], `PSQ:205` [17], `Block:623` [31],
  `PSQ:192` [13], `StoreUnit:93` [5] (with
  `**(**~~`uq`~~** and **~~`xhold`~~` bold nested around strikethrough), `StoreSet:201` [3],
  `StoreSet:224` [3], and `TBInject:110` / `TBInject:111` [1] each.
* Struck-text-inside-bold sites (`**~~…~~**`) are 4 (`Parent:14/18/20`, `RAR:140`); these still
  render struck, so they are a NIT, not a live-text error. The real live-text errors are the
  marker-swallows-the-paren cases in F-24 (`Block:758` `§3.5(a**)`, `Block:623` `exists.)**`).

## Findings

### F-01 [BLOCKER][E/B/D] RAR states two irreconcilable per-cycle admission rules and forbids choosing either
- Where: `LSQv2_LoadQueueRAR_SubBlock_Spec.md:110` (+ `:41` §1.1 `alloc_and_query` bound, `:48` §1.2
  `resp[slot]`, `:118` §3.5 `rar_full`)
- Quote: "**Per-cycle bound — the two halves of this claim are recorded as a CONTRADICTION, not
  reconciled (reported for a ruling; no mechanism is added here).** This spec says two things that
  cannot both hold." … "Until that ruling lands, a reader must not silently pick one side: neither
  \"the call is answered combinationally in one cycle\" nor \"requests beyond the first are dropped\"
  is supported by the text as it stands."
- Why it is a defect (premise → inference → contradiction): premise 1, §1.1 admits
  "`reqs ≤ LoadPorts`" (Block §2.3 `LoadPorts = 3`) and §1.2 gives "each request its own
  `resp[slot]`", §3.5 sizes `rar_full` for "up to `LoadPorts` registrations in one call"; premise 2,
  §3.4 bounds the scan at "one query per cycle, irreducibly one query's worth of work per cycle"
  over the `RARSize` table. Inference: readings (a) and (b) build different machines — (a) needs
  `LoadPorts` table passes or a staging array, (b) needs a queue that this spec "declares no
  equivalent array, no `P0Slots`-analogue parameter and no queue". Contradiction: the sibling
  `RAW:109` resolved the identical shape by ruling `nuke_pipe.p0[] / P0Slots = MaxFlowNum +
  storeAddrPorts` (11 arrivals vs 18 slots) and RAR is told it may not copy it without a ruling.
  Observable difference: registrations 2–3 of a cycle are either staged (state that does not exist)
  or silently absent → missed `flushAfter` detections and a different `all_squashes` count.
- Restores: nothing in ADR §12–§20 rules this (ADR grep `RAR|ldld|staging|P0Slots` → `G-4` lifetime
  only); so this is a genuine open decision, but the spec's own "must not pick" makes the file
  unimplementable at §3.4 → BLOCKER per BRIEF §5 ("as written the spec is not implementable");
  MAJOR if the consolidator scores every two-way parse as MAJOR.
- Fix direction (functional): rule the admission rate and name the carrier (a RAR-side staging
  array with its own `P0Slots`-style capacity bound, or `≤ 1 query/cycle` with a `C_RAR`-class
  re-query path), then make §1.1's bound, §1.2's per-slot response and §3.5's margin agree with it.

### F-02 [MAJOR][E/B/D] `is_before` authorises a "quadrant form" that inverts the ordering relation
- Where: `LSQv2_Block_Spec.md:58` (§0 predicate row — the set's ONLY definition, ~71 uses)
- Quote: "**Where the tag is small the quadrant form is equivalent and may be used instead: compare
  the top two bits as a mod-4 quadrant and invert only when they differ** — the same relation, and
  still no wrap-bit equality branch."
- Why: two readings. (a) "invert when they differ" = `is_before(a,b) ⇔ q(a) > q(b)` when the top-two
  bits differ, plain compare when equal; (b) the conventional serial-number quadrant compare =
  `is_before(a,b) ⇔ q(a) < q(b)` with no inversion. Under (a) with `m = 4`: `a = 1 (0001)`,
  `b = 9 (1001)` → `(a − b) mod 16 = 8`, MSB = 1, so the sign law says **a is older**; the
  "invert-when-differ" reading gives `q(a)=00 < q(b)=10` → inverted → **a is younger**. So (a) is
  not "the same relation"; it silently contradicts the sentence 12 lines earlier in the same cell
  ("**There is no \"if the wrap bits are equal, then …\" branch anywhere in this set**") and the
  same cell's own warning that an operand-order error "inverts every one of the ~21 `is_before`
  sites set-wide". The gating phrase "Where the tag is small" names no width (`m = VSQIdW = 9` at
  parity, `m = n + 2` elsewhere), so an implementer cannot even decide whether the permission
  applies. Observable difference: frontier/age decisions (`visibility`, `retire_ready`, `C_ST`,
  `sq_snap`, RAW's P0 age filter) go the wrong way at wrap boundaries.
- Restores: ADR 0043 §20 G-18 (the sign-of-subtraction law is the ruled form).
- Fix direction: one rule. Either delete the permission, or state the quadrant form exactly and the
  widths at which it provably equals the sign test — the reader needs a single compare to write.

### F-03 [MAJOR][E/B] ORB promotion: "entries lacking address **or data** prefer to stay" is not the `eligible` test, and Block claims it is
- Where: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:222` + `:225` (+ `:134`); `LSQv2_Block_Spec.md:51`
- Quote (PSQ:222): "The ORB is a smart extension of the PSQ, not a mere parking lot: **free-list +
  linked-list managed per-thread with age order**; entries lacking address or data prefer to stay;"
  Quote (PSQ:225): "**`eligible` (defined here; §3.6 used the word undefined) = `allocated ∧ addrValid
  ∧ ¬no_valid_translation ∧ ¬data-only`**"
  Quote (Block:51): "An entry lacking address or data **prefers to stay** in the ORB, i.e. it is not
  a promotion candidate — an entry is promoted only when it is *not* the preferred-to-stay kind (PSQ
  §3.6 states the same rule verbatim)."
- Why: `eligible` has no `dataValid` conjunct, so an addr-ready-but-data-less cflow (a normal
  post-STA cflow whose STD has not landed) **is** promotable under the test and **is not** under the
  prose; `¬data-only` excludes only the data-without-address kind. Two machines: which ORB entry
  promotes first, hence when `visibility`/`cflow-resident` advance, when the promotion-time RAW fire
  (§3.6 site 2) runs, and how long the ROB head is held. Block §0 — the declared vocabulary
  authority — asserts the two are verbatim identical, which is false, so a reader who trusts the
  legend and reads the mechanism home gets opposite answers on the same input. "Prefer to stay"
  also has no normative force at all (no must/MUST), so a third reading ("a hint, implementer may
  ignore") is available. ADR §5 line 53 uses the same hedged wording and does not decide it.
- Fix direction: rule the promotion predicate once, with the data term present or absent, and make
  Block §0's parenthetical say what it actually matches. The reader needs: is a data-less
  address-ready cflow promotable, yes or no.

### F-04 [MAJOR][E/C] MergeBuffer declares its own normative assert wrong-but-live and defers the fix
- Where: `LSQv2_MergeBuffer_SubBlock_Spec.md:85` (+ `:48` §1.1, `:62–75` §2 have no type field)
- Quote: "**As written the HARD ERROR therefore fires on a legitimate NC re-write.** Whether it
  should be exempted for `¬isCacheable` cflows — and if so where the discriminator would live (on
  the beat, on the slot, or upstream at LoadUnit §3.4 row 6) — is a design decision: **REPORTED for a
  ruling, not invented here.**"
- Why: the rule is labelled "(normative; ADR §6a + §17 `g-V10`, RULED)" and the same sentence says
  it fires on legal traffic. Two readings: (a) implement the raise as ruled → the CL model aborts on
  a re-issued NC/MMIO cflow whose second read differs; (b) exempt NC → requires a discriminator that
  §1.1's beat payload and §2's slot table do not carry, i.e. new state the file says it will not
  invent. Observable difference: a hard-raise vs a completed gather on the same NC replay trace.
  The set already contains a premise that arguably decides it — `Block:23` / `Block:74` (I11) "no bus
  side-effect modelling (TB-served memory)" and `Block:97` ("MMIO ROB-head ordering, bus side
  effects | TB-served memory") — and no file joins that premise to the assert, so the implementer
  cannot tell whether the question is open or already answered at the model boundary. ADR §17 line
  195 rules only "a replayed cflow's re-read disagreeing … is a HARD ERROR (idempotence is an
  invariant; assert)" and does not scope cacheability, so this is not a ruled item presented as open
  — it is a live gap stated inside a normative rule.
- Fix direction: either state "the TB responder is deterministic, therefore NC re-reads are
  value-identical and the raise is correct unconditionally" and delete the report, or add the
  discriminator field and say which carrier owns it. The reader needs: does this assert ever fire on
  a legal trace.

### F-05 [MAJOR][E/B/D] VectorLSQ frees the shared per-instruction record on ANY sibling match, contradicting its own last-uop rule and Block's redirect test
- Where: `LSQv2_VectorLSQ_SubBlock_Spec.md:132` (§3.5 #1) vs `:70` (§2 FREE CONDITION), `:109`
  (§3.2 #4) and `:115` (§3.3 #3); consumer-side test `LSQv2_Block_Spec.md:615`
- Quote (VectorLSQ:132): "For every instruction record **the flushed uop set names** — i.e. whose
  `rob_idx` appears as the first component of a `(rob_idx, uop_idx)` member of the set: **whole-record
  kill** — the record frees; no further effect from this instruction's uops"
  Quote (VectorLSQ:109 §3.2 #4): "**Why \"last uop\" and not \"any uop\":** with one record per
  instruction (ADR §20), freeing at the first sibling's completion would drop the cross-uop config
  that the remaining siblings' cflow computations still read"
  Quote (Block:615): "a redirect whose boundary is the younger sibling `(rob_idx, uop_idx)` kills
  exactly that sibling — … while the older sibling's in-flight cflows, its Q-5′ marks and its
  MergeBuffer slot **survive**"
- Why: the record is keyed `rob_idx` and shared by all siblings, so "whose `rob_idx` appears as the
  first component" matches the surviving older sibling's own record; §3.5 #1 then frees it and
  declares "no further effect from this instruction's uops", while §3.2 #4 states in the same file
  that freeing early loses the config survivors read, and Block's G-4 test obligation requires the
  older sibling to survive. Readings: (a) squash kills the record on any member → the surviving
  uop has no `vecMode/vl/vstart/nf` (its cflow formation and §3.1 participation read are
  unformable); (b) the record survives until the last sibling exits the machine. Observable
  difference: a mid-instruction redirect either corrupts/aborts the survivor or does not.
- Fix direction: state the squash rule as the intersection of the two (record frees when the last
  *surviving-or-flushed* sibling is gone), and re-word §3.5 #1 so the `rob_idx` match is not a free
  edge. The reader needs: after a boundary inside an instruction, is `ls_insts[rob_idx]` still
  readable by the older sibling.

### F-06 [MAJOR][E/B/D] The `lq_idx` / `ld_wb_ptr` comparison space is declared three incompatible ways
- Where: `LSQv2_LoadQueueRAR_SubBlock_Spec.md:73`; `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:172`;
  `LSQv2_Block_Spec.md:58` (Space clause) + `:121` (`LQIdxW` row) + `:123` (power-of-two condition);
  `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:27`
- Quote (RAR:73): "the §3.4 younger-than filter therefore compares `lq_idx`, in the VLQ space
  (`is_not_before`/`is_after` over `2·VLQSize`, Block §0's predicate row — the same space
  `ld_wb_ptr` lives in)"
  Quote (Block:58): "the VLQ's `ldWbPtr`/`lq_idx` space … uses the same law over the `lq_idx` key's
  own declared width"
  Quote (Block:121): "`LQIdxW` | `IdxW(VLQSize)` | the VLQ entry id (`lq_idx`, `entry_id` for a load)"
  Quote (VLQ:27): "internal pointers are **monotone extended counters** (never wrapped; the physical
  slot is `ptr mod VLQSize`)"
- Why: three moduli for one compare. (i) "the key's own declared width" = `LQIdxW =
  ceil(log2(120)) = 7` ⇒ safe distance `2^(m−1) = 64`, which is **less than `VLQSize = 120`** —
  so a legal occupancy of the VLQ already exceeds the exactness bound and the sign test silently
  inverts (the very failure Block:58 warns about). (ii) "`2·VLQSize`" = 240, which is not `2^m` for
  any `m`, so it cannot be a sign-of-subtraction modulus at all. (iii) "monotone extended counters
  (never wrapped)" have no modulus, so `MSB((a−b) mod 2^m)` is undefined. `Block:123` states the
  power-of-two requirement only for the store side ("128 is a power of two, so the modulo lines
  up") and `§2.4`'s scaled `VLQSize = 24` is not a power of two either. Consumers of the compare
  are `RAR §3.1 #1` (`need_enqueue = … is_after(req.lq_idx, ld_wb_ptr)`), `§3.3 #1`
  (`deq_not_block`) and `§3.4` (the younger-than filter) — i.e. which loads register, which
  registrations ever free, and which `flushAfter` fires.
- Fix direction: rule one space for `lq_idx` (either declare an extended load-side age key with its
  own width row in Block §2, the VSQ-id form, or state that RAR's compares run over the wrapped slot
  index and bound `VLQSize` accordingly). The reader needs: `m` for the load side, and whether
  `ld_wb_ptr` and `lq_idx` are the same kind of number.

### F-07 [MAJOR][E/C] The PSQ/ORB cross-structure entry id is load-bearing in four places and ruled in none
- Where: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:33` (+ `:41` `write_addr` return, `:75`
  `link_head`, `:85` `tlb_txn.location`, `:120` `ctrl.link_next`);
  `LSQv2_StoreUnit_SubBlock_Spec.md:138`
- Quote (PSQ:33): "a cflow entry is identified by its structure + index — **`ps_idx`** (`PsIdxW`) for a
  PSQ slot, **`orb_idx`** (`OrbIdxW`) for an ORB slot; the cross-structure id encoding is an
  implementation detail the ADR does not rule."
  Quote (StoreUnit:138): "The *concrete encoding* of the per-slot typed id across the two structures
  remains the flagged implementation detail it always was (PSQ §1: \"the cross-structure id encoding
  is an implementation detail the ADR does not rule\") — but the **discriminator itself exists**"
- Why: the encoding is not a detail — four declared state holders must store or transport it:
  `write_addr`'s return ("→ the allocated entry id (`ps_idx`/`orb_idx`)"), the VSQ-held `link_head`
  plus each entry's `link_next` (PSQ:75: "the head may be an **ORB entry** … the `vsq_id` keys both
  arrays … the reverse direction of the chain is the PSQ entry's own `link_next`"), the drain cursor
  ("VSQ-id + link position") and `tlb_txn.location` ("names where that cflow lives *now*"). StoreUnit
  §3.2 #1b then makes the **site-1-vs-site-2 RAW fire** decision depend on reading the structure off
  the id. Grep set-wide for any rule that supplies the encoding:
  `grep -niE 'structure bit|structure-bit|union (id|index|encoding)|is_orb|orb_flag|entry_kind'
  LSQv2_*.md` → **no hits**; Block §2 declares `PsIdxW = IdxW(PSQSize)` and `OrbIdxW = IdxW(ORBSize)`
  as two separate widths and no combined one. Two machines: (a) per-array index + a structure tag
  (port/field widths `max(PsIdxW,OrbIdxW)+1`), (b) one flat index over `PSQSize+ORBSize`. Different
  `write_addr` return width, different `link_next`/`location` widths, and under (b) the residency
  decode becomes a range compare.
- Restores: ADR §20's link-list ruling (line 244) created the cross-array chain without homing an
  encoding.
- Fix direction: give the cross-structure id a Block §2 width row and say how the structure bit is
  carried. The reader needs: the bit pattern that says "this entry id is an ORB one".

### F-08 [MAJOR][E/C] RAW's oldest-select keys on a `rob_idx` comparison whose modulus the set refuses to own
- Where: `LSQv2_LoadQueueRAW_SubBlock_Spec.md:113` (§3.3 P1); `LSQv2_Block_Spec.md:129`
- Quote (RAW:113): "Among matches select the **oldest** load (smallest `rob_idx` under Block §0's law
  over that counter's own modulus — an oldest-wins single-pass scan; XS's `RollbackGroupSize=8` age
  matrix is a hardware artifact, §5)."
  Quote (Block:129): "`ROBIdxW` | **not owned here** — the ROB's own `rob_idx` width (core-config
  parameter, v1 carry-over) … no row of this table derives it; a configuration states it."
- Why: "smallest `rob_idx`" (a plain minimum) and "Block §0's law over that counter's own modulus"
  (a modular sign compare) are different relations once the counter wraps, and the modulus has no
  value in the 15 files, so neither form is evaluable as written. The same cell set-wide re-keys
  every *other* age comparison off `rob_idx` (`vsq_id` at RAW §3.3 P0 per G-1's AMENDMENT; `lq_idx`
  at RAR §3.4 per H18), which makes this surviving `rob_idx` compare look like the residue of that
  sweep rather than a decision. Observable difference: which violating load becomes the nuke anchor
  — hence the squash range and the `flushAfter`/`raw_nuke` payload — on a wrapped `rob_idx`.
- Fix direction: state the operand (or extend the I19/§0 Space clause to name `rob_idx`'s modulus).
  The reader needs: the exact select predicate for P1.

### F-09 [MAJOR][E] Provenance layer is inside the normative body at a density that hides the rule
- Where: `LSQv2_TestbenchInjection_Spec.md:169` `:124` `:125` · `LSQv2_LSQParentCL_SubBlock_Spec.md:270`
  `:166` `:81` `:261` · `LSQv2_VectorLSQ_SubBlock_Spec.md:70` `:78` · `LSQv2_Block_Spec.md:49` `:58`
  `:157` `:181` · `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:9` `:232` `:313` ·
  `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:9` `:250` (full metrics + one-line rule for each: E-4/E-3 tables)
- Quote (`Block:49`, the 6,223-char definition of all five frontiers — the sentence boundary
  collapses mid-rule): "the two consumers that already carry it verbatim are PSQ §3.8 and the parent
  §3.4 `st_addr_ready_frontier` row. its setter is RULED — the parent's rob-keyed ROB-head walk,
  `g-10` CLOSED by ADR §19, §6.5 companion (1));"
- Why it is a defect: the reader must reconstruct which layer wins inside one cell — the clause, its
  supersession, the reviewer id that produced it, and a cross-file "who carries it verbatim" audit —
  and the cell's own grammar breaks (a sentence ending in `row.` followed by lower-cased `its`, an
  unbalanced `)`), so even the punctuation no longer marks the boundary. At the file level the same
  pattern repeats: `Block:228` and `Block:739` show the intended discipline ("the amendment history
  … is recorded in §8's G-3 row, not in this cell"), so the set contains the fix but applies it to
  some cells only. Quantified: 74 cells > 1,500 chars, 382 blocks > 1,200, worst cell 7,270, worst
  prose line 8,022, max 85 `§`-citations in a single header cell (`PSQ:9`).
- Fix direction (recommendation, not prose): move amendment/ruling-id/reviewer archaeology out of
  the behavioural tables into the §8 register or a per-section notes block, one line per rule in the
  body, and keep the existing `Block:739` convention as the rule rather than the exception.

### F-10 [MINOR][E] "measured status" citations in the §7 sweeps and in LoadUnit mis-point at HEAD
- Where: `LSQv2_Block_Spec.md:623` · `:624` · `:727` · `LSQv2_LoadUnit_SubBlock_Spec.md:72`
- Quote (Block:624): "the previously cited `Block:519` and `VirtualLoadQueue:188` were **stale
  citations** (`Block:519` is a blank line at HEAD;"
- Verified mismatches (each re-grepped/re-read this session):
  - `Block:623` cites "§2:134, `IdxW(N) := ceil(log2(N))`" — the formula line is **Block:139**; 134 is a table row.
  - `Block:624` asserts Block:519 is a blank line — **Block:519 is `### 6.2 Scalar store`**.
  - `Block:727` asserts `LqIdxW` = "8 occurrences on 6 lines in 3 files (Block:143/593(×2)/689/696(×2),
    StoreSetCL:30, VirtualLoadQueue:192)" — the count (8/6/3) is right, but the four Block lines named
    contain none of them (143 = the `is_frag1` M5 note, 593 = the C1-2 row, 689 = the `g-P2` row,
    696 = a table rule row); the actual Block sites are **147 / 624 / 720 / 727**, and VLQ is **195**, not 192.
  - `Block:727` asserts the third `st_addr_ready` spelling sits at "StoreSetCL:126 (×3)/176/194/208 +
    Block:593" — actual sites are **StoreSetCL:129/179/197/211 + Block:624** (every one off by ~3).
  - `LSQv2_LoadUnit_SubBlock_Spec.md:72` cites "`PSQ:60` states the same" — **PSQ:60 is blank**; the
    statement is PSQ:63 (§1.3).
  - The `"bank map"` census in the same cell (54 occurrences / 47 lines / nine files with the exact
    per-file split) **is** correct — re-measured — so the drift is confined to the `file:line` forms.
- Why it matters beyond a bad link: these lines are the set's own evidence that the sweep was
  re-measured per R2 `BLK-07`; a reader (or a gate script) that re-runs the named line instead of the
  pattern gets a false negative, which is precisely the failure mode BRIEF §4.1 records.
- Fix direction: cite patterns/section numbers, not line numbers, in the audit cells.

### F-11 [MINOR][E/B] VSQ re-declares a width Block §2 forbids locally, and names the age key with the symbol Block says is not it
- Where: `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:30` · `:59`; rule at `LSQv2_Block_Spec.md:119–124` (`:123` `:139`); audit claim at `Block:623`
- Quote (VSQ:30): "Widths: `VsIdxW = ceil(log2(VSQSize))` — the **entry-id** half of the store-side age key. **The age key proper is wider:** **`e = 2` extra high bits** … with **`m = VsIdxW + 2`**"
  Quote (Block:123): "**`VsIdxW` is NOT the age-key width** — the full age key is the `VSQIdW` row below."
- Why: Block §2:139 says "Every sub-block spec cites these rows for its widths rather than opening
  with a local `XIdxW = ceil(log2(...))` line", §7(c)'s pass condition is "zero free-standing
  definitions outside §2", and §7(c) describes VSQ:30 as one of "the **PSQ:33** / **VSQ:30** widths
  lines (`Widths per Block §2: …`)" — but PSQ:33 does say "Widths per Block §2" and VSQ:30 does not;
  it states the formula locally and then derives `m` from a symbol declared not to be the key width
  (`VSQ:59` repeats it: "Its key is the `m = VsIdxW + 2` sequence number of §1's width line").
  Numerically identical (`7+2=9`), so no behaviour differs → MINOR, but two names for one width in
  the port table is the synonym-rotation class the set elsewhere bans (L4/`LQIdxW`).
- Fix direction: cite `VSQIdW`; drop the local `ceil(log2(...))`.

### F-12 [MINOR][E] PSQ restates a Block-owned constant as "typical 3 or 4 (8 or 16 entries)"
- Where: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:87`; ruling at `LSQv2_Block_Spec.md:134`
- Quote (PSQ:87): "**Size — `2^n`, `n` a parameter, typical 3 or 4** (8 or 16 entries). This structure
  states the requirement; **the `n` parameter and the hint's field width are Block §2's** … which is
  also where the value stops being \"typical 3 or 4\" and becomes stated."
  Quote (Block:134): "`TLBTxnN` | config (`n`); **value = 4** … the table holds **`2^TLBTxnN` = 16** slots … **Not tiered**"
- Why: the decision is made (16 slots, both tiers) and the pointer is given, so this is not a gap —
  but the local sentence still admits two machines (8 or 16 slots) and violates the file's own "no
  local constants" rule (`PSQ:27`), so a reader who starts at PSQ §2 can size the table wrong.
  Observable: `tlb_txn` occupancy ⇒ when the full-table RETRY arm fires.
- Fix direction: state "Block §2: `TLBTxnN = 4` ⇒ 16 slots at both tiers" and drop the range.

### F-13 [MINOR][E] §6's cycle annotations are demoted by a single word
- Where: `LSQv2_Block_Spec.md:505` (with `:427` as the pointer that makes it survivable)
- Quote: "Each flow names its owning spec; cycle annotations are typical (CL, det=1)."
- Why: §6.1–§6.7 are the flows an implementer reads first ("s0 accept", "at s1", "s2 asks, s3
  answers"), and one word of narration ("typical") removes their obligation status without naming
  where the binding timing lives. `Block:427` (§4 delegation note) does say timing lives in each
  sub-block's §4, but §6 carries no such pointer, so the same stage names appear twice with different
  force. Observable if read as normative vs not: nothing in §6 changes, but an implementer cannot
  tell whether §6's "s1" may be moved.
- Fix direction: one clause — "stage names in §6 are normative; per-cycle counts are in each
  sub-block §4".

### F-14 [MINOR][E] `scheduled`'s reset value contradicts the meaning ADR §20 just ruled for it
- Where: `LSQv2_LoadQueueReplay_SubBlock_Spec.md:86` (state table) — `| `entries[i].scheduled` | `True` |`
- Quote: "| `entries[i].scheduled` | `True` | **`generation_alloc` sets it (the birth edge); any s3 fate clears it** … | **\"This cflow has a pass in flight\" — set at generation, cleared at the s3 fate.** The name is historical"
- Why: the row's own ruled meaning is "a pass is in flight", which is false for every unallocated
  entry at reset, yet the Reset column reads `True` — and no sentence explains the choice (the
  sibling rows reset `allocated`/`blocking`/`stale` to `False`). Two readings: (a) reset the FF to 1
  (harmless because `allocated` gates selection, but the value now contradicts the definition),
  (b) treat `True` as drift from the pre-§20 semantics ("was not yet selected"). The register
  contents differ.
- Fix direction: either set the reset to `False` with the ruled meaning, or keep `True` and state why.

### F-15 [MINOR][E/B] `test_frontiers.py` says "all four frontiers" and then names three; §3.8 and §1.2 disagree on the count
- Where: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:313` · `:246` · `:54`
- Quote (PSQ:313): "**M1 (`sta_done`): assert a PRE-STA VSQ entry (live, zero cflows) HOLDS all four
  frontiers — `st_addr_ready`, `visibility` and `retire_ready` all refuse to advance past it**"
  Quote (PSQ:246): "The **four** ordering frontiers — `st_addr_ready`, `drain`, `visibility`,
  `retire_ready` — … (**A fifth sibling, ADR §16 `g-L11`'s `data_ready`, … this section's four are the
  ones this structure's *residency, drain, check-complete* facts drive.**)"
  Quote (PSQ:54): "**The count is FIVE, not four: ADR §14 G-3 named four, and ADR §16 `g-L11` added
  the fifth `data_ready` afterwards**"
- Why: the obligation's count and its enumeration disagree (four vs three named), so neither `drain`
  nor `data_ready` is covered by the assert as written, while Block §0:49/§3.6:405 say the `sta_done`
  conjunct "is shared with the other four" folds and applies to **all five** including `data_ready`.
  Observable: the pre-STA hole in `data_ready` (the `C_FF` wake) has no test owner in this file.
- Fix direction: name the frontiers the assert drives, per frontier.

### F-16 [MINOR][E] VSQ's walk bound is justified by a derivation Block §2.1 withdrew
- Where: `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:123`; withdrawal at `LSQv2_Block_Spec.md:157` and `:718`
- Quote (VSQ:123): "The walk is **bounded by the head instruction's uop count: ≤ `uopNum_max` entries
  per call** (Block §2.1's `{1,2,4,8}` clamp — one `commit_stores` serves ONE ROB-head instruction …)"
  Quote (Block:157): "the earlier \"the decoders re-encode into the same `{1,2,4,8}` and the field
  clamps\" derivation is **withdrawn as the basis**: it described a wiring that does not exist."
  Quote (Block:718): "(BLK-11: the `{1,2,4,8}` \"clamp\" wording is withdrawn, the value 8 is unchanged)"
- Why: the number survives (`uopNum_max = 8`) but the cited mechanism does not, and the substitute
  basis is the decoder contract + illegal-instruction reject (Block:157), which VSQ does not cite.
  A reader checking the bound looks for a clamp that the authority says is not there.
- Fix direction: cite the decoder contract / 3-bit field ceiling as Block §7's own obligation row
  (`Block:594`) already restates.

### F-17 [MINOR][C/E] Terms used as if defined and not defined in the file, in Block §0, or in CONTEXT.md
- Where + evidence (each grepped):
  - `LSQv2_Block_Spec.md:157` — "a uop consumes one `MPB`/`VStd` record": **`MPB` never expanded
    anywhere**; `grep -c MPB docs/superpowers/o3_execute/CONTEXT.md` → 0.
  - `LSQv2_LQSupport_SubBlock_Spec.md:114` — "Reads via `read` present committed keys (RegEnable
    semantics)": **`RegEnable`** is a Chisel construct; `grep -ic RegEnable CONTEXT.md` → 0, and no
    spec defines the read-visibility rule by that name (§3.4 states it separately, so the term is
    decorative and unverifiable by a CL implementer).
  - `sre_id` / "SRE" — used normatively at `Block:76` (I13 "identity anchors are commit-cancellable
    via SRE epochs"), `Block:294`, `LoadUnit:58` ("the violation/nuke identity, SRE anchors");
    **the acronym is never expanded** in the 15 files; CONTEXT shows usage (`load_sre_id (the load's
    SRE epoch …`) but no definition line.
  - `LSQv2_LoadQueueReplay_SubBlock_Spec.md:198` + `Parent:194` — "the VLD-NSQ was withdrawn":
    **`VLD`** unexpanded in the set (CONTEXT has 4 hits, all as `VLD-NSQ`, so a reader of the 15
    files alone cannot expand it).
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:171` — "the younger store data may not be reordered
    ahead of the **CMO**": the set's own name is `CBO` (`cbo_class`, ADR 0018); `CMO` appears twice
    with no equivalence note — synonym rotation for one artifact.
  - `Block:220` `AGU`, `Block:101`/`LoadUnit:242`/`LRQ:176` `MSHR`, `Block:186`/`StoreSet:103` `MDU`:
    not in CONTEXT
    (`AGU` 0, `MSHR` 0), industry-common and inferable → recorded as inferable, i.e. MINOR, not gaps.
- Why: BRIEF §2/Block:13 promise "a reader needs no v1 spec and no XiangShan source"; four of these
  (`MPB`, `RegEnable`, `SRE`, `VLD`) are terms the set uses normatively and defines nowhere.
- Fix direction: one expansion at first use each; drop `CMO` in favour of `CBO`.

### F-18 [MINOR][E] "the optional cache-line granularity check" — the modifier has no bound operand
- Where: `LSQv2_LQSupport_SubBlock_Spec.md:106` (§3.3 kind 1) with `:100` (§3.2)
- Quote: "entry matches iff `entry_key[23:2] == query[23:2]` (line number) **and** (`whole_line`
  **or** `entry_key[1:0] == query[1:0]`) — the optional cache-line granularity check; `whole_line`
  is set for a CBO-zero-style whole-line write"
- Why: "optional" could attach to (a) the `[1:0]` sub-word compare (implementer may drop it) or (b)
  the `whole_line` bypass (the compare is skipped when `whole_line`). Reading (a) makes the RAW
  store-side match coarser than the key §3.2 defines (`paddr[27:4]`), so a same-line different-word
  pair matches → extra `nuke_out` fires and extra squashes; reading (b) is what the formula says.
  The heading ("bit-identical to XS `LqPAddrModule`") is evidence for (b) but is not a rule.
- Fix direction: name which disjunct is conditional.

### F-19 [MINOR][E/B] A "recorded, not implemented" fallback names a cause the same set locks out
- Where: `LSQv2_LoadUnit_SubBlock_Spec.md:175` (§3.5) vs `LSQv2_LoadQueueReplay_SubBlock_Spec.md:23` and `LSQv2_Block_Spec.md:109`
- Quote (LoadUnit:175): "**Fallback (recorded, not implemented):** a 9th cause `C_DM` + LRQ retry,
  converting park into replay — take it if parity work shows the stall dominating."
  Quote (LRQ:23): "**Cause set (locked — UNCHANGED by ADR 0043):** `C_FF=0 … C_RAW=7` (3 bits, one
  cause per entry …)" · Quote (Block:109): "The cause set is locked (3 bits, one per LRQ entry;
  `C_DM`/`C_DR`/`C_BC`/`C_NK`/`C_WF`/`C_MF` do not exist in v2 — I10)."
- Why: the fallback both adds a 9th cause (not encodable in 3 bits over 8 causes) and hands the
  decision to an unnamed party at an unnamed trigger ("if parity work shows"). An implementer cannot
  tell whether to reserve the capacity; the two branches differ in replay latency and in whether the
  parked instance's s2→s3 handoff is blocked at all.
- Fix direction: move it to the §5 out-of-scope register with the re-entry condition, or delete it.

### F-20 [MINOR][E] `reissue_out`'s per-cycle bound is labelled an "assumed decision"
- Where: `LSQv2_LoadQueueReplay_SubBlock_Spec.md:69` (+ `:202` §5)
- Quote (LRQ:69): "| `reissue_out` | … | **1/cycle** (assumed decision, §5 — generation pacing is the
  separate `FlowIssueRate` knob, RATIFIED by ADR §16 `g-1`/`g-P6`) |"
  Quote (LRQ:202 §5, "No banked organization"): "the CL model is a single table with a
  deterministic oldest-scan; the 1/cycle
  re-issue rate is the conservative stand-in (assumed decision, §3.3)."
- Why: the same quantity is stated once as a port bound (normative) and twice as an assumption; the
  file never says whether an implementation may reissue 2/cycle. Observable difference: replay
  throughput → the cycle count of every replay-heavy trace, i.e. the §7 perf window.
- Fix direction: mark it a model bound (must-be-1 for the CL) or a knob, and point at the ruling.

### F-21 [MINOR][E] NSQ head-promotion "bounded window" is asserted with its proof disclaimed
- Where: `LSQv2_LSQParentCL_SubBlock_Spec.md:112` · `:193` (rule 0) · `:199` (rule 6)
- Quote (Parent:112): "a parked head under it promotes within a **bounded window** — under §3.6 rule
  2's in-order walk the head promotes as soon as the R1 head-early drain frees its `nsLsElem`, and
  this conjunct only guarantees no younger arrival is admitted ahead of that claim (**the bound is
  stated as an argument, not measured**)."
  Quote (Parent:199, rule 6): "**Bound:** the head's promotion window is bounded by the drain rate,
  not by arrivals."
- Why: rule 0's whole purpose (`[g-P11]`'s closure) is a liveness guarantee, and the file says the
  bound is argued, not measured, while §7 has no obligation that would measure it (grep:
  `test_*nsq*`/promote-liveness → no NSQ liveness test named; §6's rows cover park/promote shape
  only). A reader cannot tell whether a stall-behaviour assert is required or the argument suffices.
- Fix direction: either name the test that measures the bound or state it as a proof obligation like
  `g-21`'s monotonicity row does.

### F-22 [MINOR][E] StoreSet leaves SSID allocation "implementation-defined" inside a byte-exact A/B acceptance
- Where: `LSQv2_StoreSetCL_SubBlock_Spec.md:100` (rule 2) with `:136` (§3.6 acceptance)
- Quote (StoreSet:100): "**SSID link:** both SSIT slots ← one shared SSID — the store's if it already
  had one, else the load's, else a freshly allocated one (**allocation policy is implementation-defined
  — lowest-free/round-robin; the only contract is linkage**)."
  Quote (StoreSet:136): "**Acceptance (Block §7):** … prediction ON must beat OFF in byte-exact det=1 A/B."
- Why: the allocation choice determines which PCs share a set, hence which loads wait and how many
  violations train — the empirical claim in §3.6 is policy-dependent while the policy is unbounded
  discretion. It does not break determinism within one build (so no I6 violation), but two legal
  implementations produce different `violations trained` / cycle numbers, and §7's StoreSet-size
  obligations assert against named behaviour tests.
- Fix direction: pin the policy (or state it as a knob with a default) so the acceptance number is
  reproducible. The reader needs: which `ssid` a fresh allocation returns.

### F-23 [MINOR][E/A] Two §8 rows still ask for a register action that ADR §17 says was taken
- Where: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:386` · `:388`; rule at
  `docs/superpowers/o3_execute/adr/0043-…md:198`; closure claim at `LSQv2_Block_Spec.md:626`
- Quote (PSQ:386): "**This file uses no `[g-22]`.** (Register action, for the next consolidated pass:
  record the collision and the tombstone; the register-level invariant \"no id is used for two
  statements\" is the check that catches it.)"
  Quote (PSQ:388): "**The id `[g-21]` is also double-booked** — `LSQParentCL` uses `[g-21]` for the
  frontier-monotonicity test — so this file **uses no `[g-21]`**; register action for the next
  consolidated pass: record the collision and keep the parent's monotonicity meaning."
  Quote (ADR 0043 §17, line 198): "**Register integrity:** close the 3 double-booked IDs (`g-21`,
  `g-22`, `g-V4-adjacent` — each splits into its two subjects with distinct IDs); tombstone the absent
  `g-8`; …"
  Quote (Block:626): "**`g-7`, `g-9`, `g-10`, `g-13` are all RULED — no id in this file is open.**"
- Why: the ADR ruled the collisions closed, and Block §7(f) claims the pass condition is met, but two
  sibling rows still present the collision as awaiting a future pass — a reader cannot tell whether
  `g-21`/`g-22` are still ambiguous ids. Not a design decision (bookkeeping), so MINOR, but it is
  exactly the "presented as unsettled" shape, one layer down.
- Fix direction: restate both rows as closed by ADR §17's register-integrity line.

### F-24 [NIT][E] Markup defects that move an emphasis boundary
- Where + verbatim (all re-read):
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:54` — "**`sta_done` is **set by this structure at the
    `write_addr` edge** (§2/§3.1) …" (nested `**` inside an open bold run; the row carries 45 markers).
  - `LSQv2_Block_Spec.md:758` — "…both vector rows carry `cluster_id`/`iq_local_id`, §3.5(a**) ; the"
    — the bold-closer is swallowed by the parenthesis, so the emphasis run continues past the clause.
  - `LSQv2_Block_Spec.md:623` — "…now affirm the row exists.)** This assertion is the acceptance test"
    — stray `)` plus closer.
  - `LSQv2_Block_Spec.md:49` — "…`st_addr_ready_frontier` row. its setter is RULED — …" — a sentence
    boundary destroyed inside the set's vocabulary definition (see F-09).
  - 17 lines carry an odd `**` count (E-5 list).
- Fix direction: mechanical; the two `Block` sites are inside cells whose text is quoted by other
  findings, so fix them before the citations drift further.

### F-25 [NIT][E] Self-referential status sentences that give the reader no action
- Where: `LSQv2_Block_Spec.md:448` · `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:378` (+ `StoreUnit:306`, `VSQ:317` identical wording)
- Quote (Block:448): "**The status is: the plan-set path is a forward obligation by design, and no
  reviewer should read it as a satisfied one or as an unmet one.**"
  Quote (PSQ:378): "**~~[g-14]~~ — CLOSED (all three files agree; the confirmation is recorded, not
  pending).**"
- Why: both are meta-claims about the review process rather than statements of a rule; the underlying
  facts (0 of 15 test-plan files exist; the re-key is agreed by three files) are already stated in
  the same sentences. They cost reading time and invite the reader to wonder whether a status is
  being withheld.
- Fix direction: keep the fact, drop the instruction about how to read it.

## Checked and clean

Evidence rules per BRIEF §4; each item verified by reading the cited line or by the grep named.

1. **Table integrity across all 15 files: 0 malformed tables.** Script counts `|` per row after
   deleting escaped `\|`, compares every table body row to its header. All **1,434 pipe rows**
   (4,127 cells) match their header column count. Two apparent hits are false positives, refuted not
   softened:
   `VSQ:40` uses `fault: none \| (faulting-cflow id, elem, FaultInfo)` and
   `Parent:266` uses `` `W<base><a\|b>` `` — both correctly escaped, both render in one cell.
2. **`§8` open-marker register is clean.** `grep` over each `## 8` block: `LoadQueueRAR` "None.";
   `VirtualLoadQueue` "None — …"; `PhysicalStoreQueue` 15 rows, all struck/tombstoned with the
   resolver named; `LoadQueueRAW`, `LQSupport`, `MergeBuffer`, `VectorLSQ`, `TestbenchInjection`
   likewise. No file presents a ruled-open flag as live (F-23 is the only residue, and it is a
   bookkeeping action, not a design flag).
3. **`is_after` is defined and used consistently.** `Block:58` defines
   `is_after(a,b) := is_before(b,a)`; uses at `RAR:86/100/110/118`, `LRQ:3.2` rows, `StoreSet:119`
   — every site cites Block §0 rather than restating (`StoreSet:119`, `LRQ:24`, `RAW:23`). The
   BRIEF §7.6 "once undefined" concern does not reproduce at HEAD.
4. **The three RAW fire-site widths add up.** `PSQ:234` site 2 `≤ DcacheWritePorts +
   storeAddrPorts + VStoreAddrPorts` = 4; `PSQ:265` site 3 `≤ storeAddrPorts + VStoreAddrPorts + 1`
   = 4; site 1 = 3 (`Block:283`/StoreUnit §3.2 #1b). `RAW:109` sums them to
   `3·(storeAddrPorts+VStoreAddrPorts)+DcacheWritePorts+1` = 11 and checks
   `P0Slots = MaxFlowNum + storeAddrPorts` = 18 ≥ 11 at both tiers (`Block:212–213`, `Block:24`).
   Arithmetic verified against Block §2.3 values; consistent.
5. **`NSQ` admission conjunction is stated identically at all four homes.** `Block:52` (§0 NSQ),
   `Block:64` (I1), `PSQ:16`/`:39`/`:140`, `Parent:112`/`:193`/`:196`, `VSQ:18`/`:96` — all read
   `VSQ-free ∧ (NSQ-empty ∨ free_credits ≥ head.nsLsElem) ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`,
   and Parent §3.6 rule 3 carries the negated stall form. No divergence found (contrast F-03).
6. **Vocabulary rows the brief worries about are present and single-homed.** `allValid := addrValid ∧
   dataValid` (`Block:42`), `sta_done` (`Block:45`, `PSQ:81`), `vl_eff` (`Block:35`, first normative
   use `Block:393`/§3.5(b) as the row promises), `sc_rec` (`Block:36`), `uop_id` (`Block:41`),
   `sq_phys_idx ≡ VSQ id` (`Block:47`, `PSQ:33`, `StoreUnit:29`, `VSQ:58` — the `[g-14]` three-file
   agreement claim checks out).
7. **`"bank map"` census accuracy.** `Block:727`'s claim "54 occurrences on 47 lines across nine
   files (LoadUnit 16, Block 11, MergeBuffer 8, TB 6, PSQ 5, StoreUnit 3, VectorLSQ 3, parent 1,
   LRQ 1)" re-measured: per-file counts match exactly and the line total is 47. (The neighbouring
   `LqIdxW` line numbers in the same cell do not — F-10.)
8. **`SU:80` / `SU:127` cross-citations inside StoreUnit:138/309 are accurate at HEAD** (80 = the
   ORB-routed promotion-fire bullet, 127 = the per-entry map-home bullet), so the `[g-19]` closure's
   own line citations are sound even though sibling files' citations drifted.
9. **Force discipline is present where it matters most.** All five frontier definitions, `sta_done`,
   the settled escape, the placeholder carve-outs and the credit-mutator list carry must/never/hard
   raise/assert or "RULED" in the same sentence; `shall`'s absence is a house style, not a gap
   (`must` = 325). The 10 `should` sites were individually inspected and none is a soft form of a
   behavioural obligation.
10. **`pending` is a technical term, not a hedge, in 256 of 272 uses** — matches the pymtl3 CL
    5-layer `pending_*` naming the `pymtl3-modeling` skill requires; the 16 status-like uses were
    each read and all but none are negations or CLOSED tombstones.

## Not covered / out of reach

* **Partial reads.** Full continuous reads: `Block_Spec` (lines 1–779, i.e. the whole file),
  `PhysicalStoreQueue` (1–135, 136–270, 271–388 = whole file), `VirtualStoreQueue` §0–§3.3
  (1–150) and §3.3b–§3.3a (154–184). **Sampled only** (headings + §0/§1 + selected §3/§7/§8 blocks):
  `LSQParentCL` (§1.2b W-table rows 48–82, §3.1/§3.2, §3.4–§3.7, §6/§7 partial), `LoadUnit` (§0–§1.3,
  §3.4 table openings, §3.5, §5/§8 partial), `StoreUnit` (§0–§1.1, §3.1–§3.2, §8 partial),
  `MergeBuffer` (§1–§3.2 #4), `VectorLSQ` (§1.3–§3.3, §4, §7 row 206), `LoadQueueReplay` (§0–§2,
  §5, §8 partial), `LoadQueueRAW` (§0–§1 openings, §3.3–§3.4), `LoadQueueRAR` (§0–§3.5),
  `LQSupport` (§3–§5), `StoreSetCL` (§3.1–§3.6, §7.1/§8 partial), `TestbenchInjection` (§3–§4
  openings, §7/§8). **`VirtualLoadQueue` was read only through its heading map and grepped lines
  (16/27/33/43/60–68/80/93/128/166/183/192/195) — its §3 behaviour rules were not read end to end**,
  so no finding is filed against it beyond the width/space items where its lines are the cited
  evidence. `StoreSetCL §4–§5`, `TBInject §5–§6`, `LRQ §3.2`'s full cause table and `Parent §4` were
  likewise read only in part.
* **Line-count discrepancy not resolved.** The task prompt says 4,677 lines; the tree is 4,360
  (`wc -l`, and the BRIEF §1 per-file column sums to 4,360). I reviewed the tree.
* **Not run:** `tools/diag/homes_dependent_census.py`, the §7 sweeps, any CL model or test (BRIEF §8
  and my task do not authorise it). The `file:line` citations were cross-checked only for the sites
  this report relies on, deliberately not as a general checker (another reviewer owns that).
* **Out of axis:** whether the ORB liveness premise ("credits admit up to `PSQSize` before any park",
  `PSQ:21`) is actually true given `PSQCredits = PSQSize + ORBSize` — premise quoted here only as an
  example of an "asserted, not proven" clause; the arithmetic is axis D. Similarly the `data_ready`
  vs `drain` consumer re-key, and the v1/v2 file-authority question (BRIEF §7.4), were left to the
  reviewers who own them.
