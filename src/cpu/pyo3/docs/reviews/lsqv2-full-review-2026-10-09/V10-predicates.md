# Age/precedence predicate layer — LSQv2 review 2026-10-09 (V10, adversarial)

## Verdict
The **arithmetic** definition of `is_before` at HEAD is CORRECT and the last round's fix did land
(`Block:58` now subtracts `a − b` and reads MSB==1 as "`a` older"; operand order verified at 16
consumer sites across 9 files — none inverted), and `is_after` is genuinely defined exactly once and
used consistently. But the *same row* now carries a **second, permissive definition — the "quadrant
form" — which provably inverts the relation** (~50 % of the legally reachable pairs), and the
**predicate's space clause is unsound for the load space**: at parity `LQIdxW = IdxW(VLQSize) = 7`
gives a safe distance of 64 against a live window of 120, so every RAR/LRQ load-age gate is built on
a width that cannot order its own live entries. Three spaces (`lq_idx`/`ld_wb_ptr`, StoreSet's
`vsq_id` keys, `rob_idx`) therefore have no consistent modulus; the frontier set has one
membership-deviating enumeration (`PSQ:246`, four vs five) and the set's own census numbers do not
reproduce. Slice is **not** self-contained (C) and **not** coherent (D) at the layer the ~178 gates
depend on.

Method for all arithmetic: `IdxW(N) := ceil(log2(N))` (`Block:139`); sign law
`is_before(a,b) ⇔ MSB((a−b) mod 2^m)==1`, safe distance `2^(m−1)`; quadrant reading tested as
`(a<b)` inverted iff `top2(a) ≠ top2(b)` (the literal reading of the sentence).

## Findings

### F-01 [MAJOR][D+E] `Block:58`'s "quadrant form" is a second, permissive definition that inverts the age relation
- Where: `LSQv2_Block_Spec.md:58` (only occurrence set-wide — `grep -n "quadrant" LSQv2_*.md` → 1 hit)
- Quote: "**Where the tag is small the quadrant form is equivalent and may be used instead: compare
  the top two bits as a mod-4 quadrant and invert only when they differ** — the same relation, and
  still no wrap-bit equality branch."
- Truth table (m=7, N=128, half=64) — sign = `Block:58` arithmetic; strict = the form `status.md:74`
  records as the fix (`0 < ((b−a) mod 2N) < N`); quad = the quadrant reading:

  | a | b | (b−a) mod N | reading | sign | strict | quad |
  |---|---|---|---|---|---|---|
  | 100 | 20 | 48 | wrap, `a` older | T | T | T |
  | 7 | 8 | 1 | adjacent | T | T | T |
  | **0** | **32** | **32** | **gap < half, `a` older** | **T** | **T** | **F ← inverts** |
  | 0 | 119 | 119 | live pair, VLQ full | F | F | F (`a` older → wrong) |
  | 0 | 64 | 64 | ANTIPODE gap = half | **T** | F | T (both directions T) |
  | 64 | 0 | 64 | antipode reversed | **T** | F | F |
  | 50 | 50 | 0 | equal | F | F | F |

  Exhaustive: quadrant ≠ sign on **4064 / 8064** reachable legal pairs at m=7 and **65408 / 130560**
  at m=9 (VSQIdW parity) — 50.4 % / 50.1 %. By tag difference D=(ta−tb) mod 4 the disagreements are
  D=3: 3072, D=2: 992 (m=7). The *correct* 4-way rule is D=0 plain compare, D=1 always FALSE,
  D=3 always TRUE, D=2 ambiguous — i.e. "invert only when `a`'s tag is one *behind*" plus a separate
  ambiguous case, **not** "when they differ".
- Why it is a defect: premise — the row permits it ("may be used instead") and asserts equivalence
  ("the same relation"); inference — the table above refutes equivalence on half the legal domain,
  and the permitted form is exactly the branch the same row forbids: "There is no 'if the wrap bits
  are equal, then …' branch anywhere in this set"; contradiction — a consumer that takes the
  permission inverts every gate it touches. (c) It is **normative-permissive, not a note**: it is
  inside the definition row, bolded, asserted equivalent, and phrased as an allowed substitute.
  (d) "**where the tag is small**" is bounded **nowhere** (`grep -n "tag is small" LSQv2_*.md` → the
  one hit at `Block:58`; §2's only `tag` is `ReqTagW` at `Block:133`, a different object), so no
  reader can tell when the permission applies — and it never applies.
- Fix direction: delete the quadrant sentence; keep exactly one arithmetic definition.

### F-02 [MINOR][D] the arithmetic form silently re-admits the antipode that the verified fix excluded
- Where: `Block:58` vs `status.md:74` ("Fixed to `0 < ((b − a) mod 2N) < N` and verified three ways")
  and ADR 0042:82 / :119-121 (two-sided `-SQSize < d_sq < SQSize`, "strict because `|d_sq| == SQSize`
  is the ambiguous half-range boundary").
- Quote: "`is_before(a, b) ⇔ MSB((a − b) mod 2^m) == 1`"
- Why: at gap `= 2^(m−1)` the MSB rule is TRUE in **both** operand orders (`sign(0,64)=sign(64,0)=T`),
  i.e. it asserts `a` older than `b` and `b` older than `a` at once; the strict gloss asserts neither.
  Harmless in the VSQ space (the assert `span < VSQSize`, `VSQ:160`, keeps the boundary unreachable)
  and **live** wherever `2^(m−1) < window` — see F-03. The row's own sentence "and the counted-forward
  reading … `b`'s id lies in the first half of the ring" is strict ("first half"), so the two halves of
  the same sentence disagree.
- Fix direction: state the boundary explicitly as an asserted-impossible case (`gap == 2^(m−1)` ⇒ hard
  error), not as a value the predicate silently answers.

### F-03 [BLOCKER][D+B] the `lq_idx`/`ld_wb_ptr` (load) space is declared three mutually exclusive ways, and no reading gives safe distance ≥ live window — CONFIRMS A5 F-04 independently
- Where: `Block:121`, `Block:58` (Space clause), `RAR:73`, `VSQ:172`, `VLQ:27/43/68`, `Block:170/198/232`
- Quotes: `Block:121` "`LQIdxW` | `IdxW(VLQSize)` | the VLQ entry id (`lq_idx`, `entry_id` for a load)" ·
  `Block:58` "the VLQ's `ldWbPtr`/`lq_idx` space … uses the same law over the **`lq_idx` key's own
  declared width**" · `RAR:73` "the §3.4 younger-than filter therefore compares `lq_idx`, in the VLQ
  space (`is_not_before`/`is_after` over **`2·VLQSize`** …)" · `VSQ:172` "`lq_idx`, its age **and**
  release key in the **VLQ** space (**`2·VLQSize`**, RAR §2/§3.3)" · `VLQ:27` "internal pointers are
  **monotone extended counters** (never wrapped; the physical slot is `ptr mod VLQSize`)" ·
  `VLQ:68` "Monotone extended dequeue frontier = `ld_wb_ptr`".
- Arithmetic (window from `VLQ:166` "the valid window `enq_ptr − deq_ptr` (≤ `VLQSize`)"):
  parity `VLQSize=120` → `LQIdxW=ceil(log2 120)=7` → modulus 2^7=**128**, safe distance **64** vs
  window **120** → deficit 2×; tier-2 `240` → width 8 → safe 128 vs 240 → deficit 2×; tier-3 `480` →
  width 9 → safe 256 vs 480 → deficit ~2×; `MinimalLsqV2Config VLQSize=24` (`Block:232`) → width 5 →
  safe 16 vs 24 → deficit 1.5×. **Unsafe at every one of the four declared configurations.**
  Concrete live inversion at parity: VLQ full, `deq_ptr=120`, `enq_ptr=240` → oldest live `lq_idx=0`
  (alloc 120), youngest live `lq_idx=119` (alloc 239); `is_before(0,119)` = MSB((0−119) mod 128)=MSB(9)=0
  → FALSE, i.e. the predicate calls the oldest live load the younger. Both operands are live, so the
  liveness gate (`Block:58`, `RAR:104`, `LRQ:142`) cannot rescue it. `2·VLQSize`=240 is not a power of
  two, so it cannot be the modulus of an MSB test either; if read (as in `Block:124`) as the *safe
  distance*, it demands a 9-bit key that §2 does not declare; and "monotone extended, never wrapped"
  makes the frontier operand a different, wider type than the 7-bit `entries[i].lq_idx` it is compared
  against — mixed-width operands in `is_after(req.lq_idx, ld_wb_ptr)` (`RAR:86`).
- Restores: ADR 0043 §20 G-18 (the key+gate ruling) — the load space was ruled with the store space and
  only the store space got the `+2` row.
- Fix direction: declare a load age-key row mirroring `VSQIdW` (`LQIdW = IdxW(VLQSize) + 2`, parity 9
  bits → safe distance 256 ≥ 120), state that every `lq_idx` carrier (RAR §2 `entries[i].lq_idx`,
  LRQ §2 `uop.lq_idx`, `ld_wb_ptr`) is carried in that key and reduced mod `VLQSize` only for slot
  addressing, and delete the `2·VLQSize` phrasing from `RAR:73`/`VSQ:172` (or restate it as the safe
  distance of that key).

### F-04 [MAJOR][B] StoreSet stores its age keys at the slot width but compares them wrap-aware at the age-key width
- Where: `LSQv2_StoreSetCL_SubBlock_Spec.md:30` (+ `:119`), against `Block:40` and `Block:123`
- Quote (`StoreSet:30`): "**`VsIdxW`** — the VSQ **slot-index** width (Block §2's `VsIdxW` row: the low
  `n` bits of the age key), **which this spec's keys are written at**, **and `VSQIdW` — Block §2's
  age-key width — for every wrap-aware age comparison here** (`is_after(entry.vsq_id,
  squashed_sq_idx) …`, §3.4)"
- Why: `Block:123` says "**`VsIdxW` is NOT the age-key width**" and `Block:40` says the VSQ id's width
  **is** `VSQIdW`; a key written at the low `n`=7 bits cannot be compared at `m`=9 — the two extension
  bits are unrecoverable — and if the compare actually runs at 7 bits the arithmetic is the F-03
  failure: safe distance 64 vs live window ≤ `VSQSize`=128, so `squash`'s "invalidate every entry with
  `is_after(entry.vsq_id, squashed_sq_idx)`" (`:119`) silently keeps or drops the wrong half of the LFST.
  No rule in the set says which reading is meant.
- Fix direction: state that StoreSet's `vsq_id`/`squashed_sq_idx` carriers are `VSQIdW`-wide keys
  (`Block:40`'s object), not slot indices; `SSID`/`LFST` indexing stays at the slot bits.

### F-05 [MAJOR][C+D] the `rob_idx` modulus is required by two gates and owned by nobody; and an unanchored cyclic min-select is not a defined operation — CONFIRMS A18 F-08
- Where: `RAW:113`, `StoreUnit:164`, `Block:58` (Space clause), `Block:129`; grep `ROBSize|ROBIdxW|rob_idx width|RobSize|rob_entries` → only `Block:129`, `Block:725`, `StoreSet:30`
- Quotes: `RAW:113` "Among matches select the **oldest** load (**smallest `rob_idx` under Block §0's law
  over that counter's own modulus** — an oldest-wins single-pass scan …)" · `Block:129` "**`ROBIdxW`** |
  **not owned here** — the ROB's own `rob_idx` width … so no row of this table derives it; a
  configuration states it" · `Block:58` "a site that names another monotone counter uses **that
  counter's own modulus**".
- Why the select does not work: (i) the two clauses are circular — `Block:58` points the modulus at the
  counter's own declaration and `Block:129` declines to declare it; nothing in the 15 files states a
  `rob_idx` width or capacity, so `m` is unknown and `2^(m−1)` uncomputable; (ii) even with `m` known,
  "smallest under a half-range cyclic law" needs an **anchor** to linearise: the law orders pairs only
  within `2^(m−1)`, so a candidate set spanning more than that has no least element and a single-pass
  oldest-wins scan returns a result that depends on scan index order. `RAW:113` names no anchor or
  frontier (compare the load-space equivalents, which do — `ld_wb_ptr` at `RAR:100`, the frontier
  operand at `Block:80`); (iii) `rob_idx` is **not uop-unique** under D-1=B — the reason RAR re-keyed
  its age off `rob_idx` (`RAR:112` "The pre-fix form was `is_after(entries[i].rob_idx, Q.rob_idx)`" …
  "all uops of one vector instruction share **ONE** `rob_idx`") — the identical argument applies to
  `RAW:113`, which still selects on it. Same unowned space at `StoreUnit:164`
  (`is_after(sc_rec.rob_idx, rsv.rob_idx)`).
- Fix direction: either fix the modulus by name (state the ROB's `rob_idx` width and wrap law, or import
  it from the ROB spec by `file:line`) and anchor the select to a named reference (e.g. the nuke's own
  oldest-candidate position, or `vsq_id` as ADR §14 G-1 did elsewhere), or re-key `RAW:113` to `vsq_id`
  /`lq_idx` as `RAR` was re-keyed.

### F-06 [MINOR][B] the frontier SET is enumerated with a different MEMBERSHIP at `PSQ:246`, and the file contradicts itself three ways — settles A5 F-04 / A8 F-04 / A2 F-11
Enumeration built from every file that lists it (all quote-verified):
`Block:49` five ✓ · `Block:80` I17 five ✓ · `Block:403` five ✓ · `Block:405` (`data_ready` stated in
full) ✓ · `Block:597` five ✓ · `Block:624` five ✓ · `Parent:38` five ✓ · `Parent:159` "**The frontier
count is FIVE**" ✓ · `Parent:166/167` rows ✓ · `LRQ:25` five ✓ · `VSQ:19` "FIVE pointers" ✓ ·
`VSQ:263` five ✓ · `PSQ:54` "**The count is FIVE, not four** … (§3.8)" ✓ · `PSQ:247` "the facts driving
the **five** pointers" ✓ · `PSQ:368` "the FIFTH parent frontier `data_ready`" ✓ ·
**`PSQ:246` four ✗**: "The **four** ordering frontiers — `st_addr_ready`, `drain`, `visibility`,
`retire_ready` — … **Each of the four carries the `sta_done` conjunct of ADR §20 M1**".
Why the deviation is membership, not count: the four-name list omits `data_ready` **and** scopes
`M1`'s `sta_done` obligation to four, while `Block:405` defines `data_ready` as "the oldest VSQ entry
**(with store bytes) whose `sta_done` holds**" and `Block:80` I17 requires it of "every frontier whose
fold reads a cflow universe (`… data_ready`'s 'all cflows `dataValid`')". `PSQ:246` then enumerates
how each of its four folds `sta_done` and stops, so the one frontier whose fold is a cflow universe
owned by this structure has no `sta_done` rule at its fact-production home; the §3.8 walk's stop list
(pre-STA holder / ORB-resident / stale-Nacked / RAW-in-flight / barrier placeholder) likewise omits
"cflow still missing data". `PSQ:54` even cross-references "§3.8" as the five-count site — it is not.
- Fix direction: restate `PSQ:246` over the five-member set with `data_ready`'s fold and add its holder
  to the walk's stop list.

### F-07 [MINOR][E] the predicate census printed in the set does not reproduce under any stated method — CONFIRMS A1 F-19; A16's number reproduces
- Where: `Block:58`, `Block:728`, `status.md:73`
- Quote (`Block:58`): "this row is the set's ONLY definition; **~71 uses** set-wide, **~21 as
  `is_before`**, **~37 as `is_not_before`**, plus `is_after`".
- My method (`grep -o | wc -l` per token over the 15 `LSQv2_*.md`, `dir=docs/block_spec_cl`):
  **`is_before` 50 · `is_after` 41 · `is_not_before` 87 · total 178.** Per-file: Block 21/9/30=60,
  RAW 17/13/11=41, LRQ 5/1/16=22, RAR 3/11/1=15, PSQ 2/2/4=8, StoreSet 0/4/4=8, Parent 1/0/6=7,
  VSQ 1/0/6=7, VLQ 0/0/3=3, LoadUnit 0/0/4=4, StoreUnit 0/1/0=1, LQSupport 0/0/1=1, TBInject 0/0/1=1,
  MB 0, VecLSQ 0. Alternative methods tested and rejected as the source of 71/21/37: lines-not-tokens
  (34/31/67), call-paren only (30/28/62), excluding `Block` (29/32/57), excluding the definition row
  (38/35/80). `~21` equals `is_before`'s count **inside `LSQv2_Block_Spec.md` only** — i.e. the figure
  is a single-file count labelled set-wide; `~37` and `~71` match nothing. At the fix commits
  (`1d3c55aaca`, `47453ac276`) the Block-file counts were 21/9/30 — unchanged, so the numbers were
  already wrong when written. **A1's 178/50/41/87 and A16's 50 both reproduce; the spec's do not.**
- Fix direction: restate as measured, or drop the census (it is the evidence an implementer uses to
  judge blast radius).

### F-08 [NIT][C] two citation slips in the definition row and its consumers
- `Block:58` says `is_after` is "used at RAR §3.1/§3.3/§3.5"; actual RAR sites: §3.1 (`:86`), **§3.4**
  (`:110`, `:112`), §3.5 (`:118`) — `RAR:100` in §3.3 uses `is_before`, not `is_after`.
- `LRQ:24` lists the cited predicates as "**`is_before` / `is_not_before`** … Cited, not redefined, in
  every wake row of §3.2" but §3.2's `C_RAR` row (`LRQ:137`) uses `is_after`, which the bullet never
  names. (Content is correct; the pointer list is incomplete.)

## Checked and clean
- **Arithmetic definition direction is correct at HEAD**: `is_before(a,b) ⇔ MSB((a−b) mod 2^m)==1`,
  "`a` is strictly **older**", matches ADR 0042:82's instantiation and the `(frontier, reference)`
  convention; `is_before(a,a)`/`is_after(a,a)` false, `is_not_before(a,a)` true are all as stated.
- **Operand order sampled at 16 sites, 9 files — no inversion, and no site mixes the two forms**
  (the quadrant sentence has zero consumers, F-01): `Block:80` ×4, `Block:81`, `Block:412`, `Block:515`,
  `RAR:86` (`is_after(req.lq_idx, ld_wb_ptr)`), `RAR:100` (`¬is_before(ld_wb_ptr, entries[i].lq_idx)`),
  `RAR:110`, `RAR:118`, `LRQ:133/134/135/137/138`, `RAW:111` (`is_after(entries[i].sq_snap, S.vsq_id)`),
  `StoreSet:119`, `StoreUnit:164`, `LoadUnit:142/143`, `VSQ:180`, `VLQ:120`. Every
  `is_before`/`is_not_before` call is `(frontier, reference)`; every `is_after` call is
  `(younger, older)`. `grep -rn "is_after" docs/block_spec_cl/` shows no competing definition:
  `Block:58` is normative, `RAW:23` is an explicitly-labelled restatement consistent with it, and
  RAR/LRQ/StoreSet cite it — **claim 2 CONFIRMED as fixed** (one definition, used consistently).
- **`ps_idx`/`orb_idx` are correctly barred from being ages**: `Block:125` "the PSQ **entry** id
  (`ps_idx`) — a physical cflow entry, **never an age**", `Block:126` same for `orb_idx`, `Block:80`
  "*Check:* no PSQ-position pointer is used as an age anywhere" — no site violates it. Claim 5's
  "four state holders require it, no discriminator rule exists" is **partly REFUTED**: a decision rule
  does exist — `StoreUnit:83` "This block decides which case a slot is **by the slot's returned entry
  id**: `write_addr` returns **one structure-qualified id per slot**" and `StoreUnit:138` (fires site 1
  "for every slot whose returned id is a `ps_idx`, and **nothing** for a slot returned as an
  `orb_idx`"). What remains is a real `[gap]`, recorded below.
- **`sq_snap` space is clean**: `Block:47`/`Block:80` I17 and `LRQ:87` all make `sq_snap` a VSQ id, and
  `Block:124`/`Block:582` (G-18) give it `m = IdxW(128)+2 = 9` → modulus 512, safe distance 256 vs live
  window ≤ 128 (`VSQ:162`) → **2× margin, sound at every tier** (128→256, 256→512, 512→1024, 32→64).
  Independently agrees with V4's conclusion for this space; I did not reuse their figures.
- **`isCacheable` (claim 7 / A1 F-12) — REFUTED as a functional defect.** The field's producer set is
  closed: `Block:455` "### 5.1 Encoding (**3 bits, 5 values** — XS §10.2)" enumerates `b000/b001/b010/
  b101/b111`, and `classify()` (`Block:472-477`) returns only the five named constants (no branch yields
  `b100`, `b011` or `b110`); `TBInject:124` forbids a second producer ("the TB never re-implements
  classification") and `TBInject:53/54` injects only `pbmt ∈ {PMA,NC,IO}` and PMA regions, i.e. inputs to
  `classify`. Over the legal five, `¬bit0 ∧ ¬bit1` is true only for `b000`, and `isMMIO = bit1` /
  `isPbmtNC = bit0 ∧ ¬bit1` match the table's semantics row-for-row. The reviewer's `b100` case is
  unproducible; only the explicit "reserved ⇒ hard error" rule is missing (→ `[gap]`).

## Not covered / out of scope
- `docs/block_testplan/*` do not exist (0/15 per `Block:449`) — the F-01/F-03 gate tests have no plan
  file to check against; §6/§7 test-obligation rows were read as spec text only.
- `DTLBProbeCL_SubBlock_Spec.md` / `IQ_Block_Spec.md` producers of `rob_idx` and `memory_type` were not
  opened (V11's slice) — F-05's "no modulus" is proven for the 15-file set only; if the ROB spec states
  `rob_idx`'s width and wrap, F-05(i) reduces to a missing pointer, and F-05(ii)/(iii) still stand.
- XS reference (`XiangShan-kunminghu-v3/`) not opened; `2·VLQSize` was evaluated against the specs' own
  width law and ADR 0042, not against XS `LQStoreQueue.scala`.
- No CL model or test was run; all arithmetic is table/`python3` evaluation of the declared widths.

## [gap] items (spec gaps to route through the grill gate, not fixes I may make)
1. **Cross-structure entry-id encoding is unruled and circular** — `PSQ:33` "the cross-structure id
   encoding is an implementation detail the ADR does not rule" (re-acknowledged `StoreUnit:138`), yet
   the discriminator is defined *as* that encoding ("by the id's structure", `StoreUnit:83`), and
   `PsIdxW = IdxW(PSQSize)` = 6 vs `OrbIdxW = IdxW(ORBSize)` = 4 (`Block:125/126`, `Block:175/176`)
   overlap by value, so an `orb_idx` of 0–15 is numerically identical to a `ps_idx` of 0–15. Holders
   needing it: StoreUnit site-1 fire (`:83`), VSQ `entries[i].link_head` ("naming that entry
   **wherever it lives (PSQ array or ORB)**", `VSQ:80`, `VSQ:295`), the PSQ per-uop link lists
   (`PSQ:69`, `PSQ:75`), and the §3.6 promote/evict swap, which re-homes an entry between arrays and
   so must re-qualify every id that names it — no spec states how. Nothing says whether the field is
   one width, a `{is_orb:1, idx:OrbIdxW}` union, or a single `max(PsIdxW,OrbIdxW)` field.
2. **No reserved-code rule for `memoryType`** — the three unlisted 3-bit codes are unproducible via
   `classify`, but nothing marks them illegal, and `Block:466`'s bit formulas give the contradictory
   pair `isDeviceRegion ∧ isCacheable` for `b100`. Needs "codes not in §5.1 are a hard error".
3. **No modulus/anchor anywhere for a `rob_idx`-space compare** (F-05) — including `Block:403`'s
   `rob_head` and RAR's `(rob_idx, uop_idx)` squash key (`RAR:71`), which are in the same undeclared
   space.
4. **Mixed operand widths in the load-space compare** — `ld_wb_ptr` is "monotone extended… never
   wrapped" (`VLQ:27/68`) while `entries[i].lq_idx` is `LQIdxW` (`Block:121`); no rule says which
   width the pair is compared at (F-03).
