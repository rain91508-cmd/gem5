# Verification: the six reviews re-checked against the delivered state, and ranked

**Task.** For each of the six 2026-10-06/07 LSQv2 reviews: (1) is every **validated** finding now **addressed**? (2) rank the reviews by **usefulness**.

**Method.** One agent per review, each enumerating that review's findings and checking every one against the **current** text at `src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md` + ADR 0043 §20, **by reading** — not by grep, because this set demonstrably defeats token-matching (a fixed site often keeps the old wording as a strike-note). Verified at `2e499f92a4`, i.e. after the five-pass delivery.

**The usefulness rubric** (the user's ordering, made gradable):
**A** functional/correctness bug (a faithful implementation computes wrong behavior) · **B** spec hole (a ruled mechanism with no producer/carrier/field, or two ruled statements that cannot both hold) · **C** cross-file inconsistency (files disagree; each individually buildable) · **D** register/record staleness · **E** completeness/self-containedness (undefined term, unbounded walk, missing citation) · **F** compliance/hygiene.

**Grade = class-A + class-B findings the review caught, weighed by uniqueness** (a bug five reviews found is weaker evidence about *method* than one only a single reviewer spotted).

---

## 1. The grades

| Review (file) | Raw | Real | A | B | C | D | E | F | **Grade** | One-line basis |
|---|---|---|---|---|---|---|---|---|---|---|
| **R2** — `lsqv2-post-grill-2026-10-06/00_CONSOLIDATED_REVIEW.md` (sibling six-family panel; details in the same folder: `00_MAINAGENT_FINDINGS.md` `MA-*`, `02_store.md`, `03_load.md`, `03a_loadunit.md`, `03b_vlq_lrq.md`, `04_vector.md`, `05a_parent_cl.md`, `06a_crosscut_deletion.md`, `06b_crosscut_citations.md`) | 37 | 37 | 1 | 9 | 6 | 15 | 6 | 0 | **A** | The only class-A find; 9 class-B; **three of the nine were defects in the ADR's own prior rulings** — it changed the authority, not just the text |
| **R3** — `review_2026-10-07-lsqv2-spec-comprehensive.md` (11 analysis units; details in `_lsqv2_comprehensive_2026-10-07/` `A0`–`A10`, findings `F-01`…`F-41`) | 41 | 41 | 5 | 11 | 7 | 4 | 11 | 3 | **A** | Traces to **4 of ADR §20's six MECH rulings** (F-03→M3, F-19→M5, F-20→M4, F-21→M2); sole reviewer of `F-04`/`F-10`/`F-34`/`F-38` and the whole A8 testbench matrix |
| **R1** — `lsqv2-post-grill-2026-10-06/20_CONSOLIDATED_REVIEW_PANEL_B.md` (panel of 10 + verification auditor; details `01_block.md`, `02_psq.md`, `03_vsq.md`, `04_storeunit_storeset.md`, `05_vlq_lrq.md`, `06_loadunit.md`, `07_raw_rar.md`, `08_parent_support_tb.md`, `09_vector_mergebuffer.md`, `10_crosscut_wrows.md`, `11_VERIFICATION.md`) | 30 | 29 | 4 | 8 | 7 | 4 | 6 | 1 | **A** | 12 A+B, **~4 unique** — all in the carrier sweep (`nuke_out`'s §18 transport gap, the MB `entry_id` no-alias bound, the missing `LMUL×(nf+1) ≤ 8` contract, `entries[i].fault`'s absent port); also the carrier that put M4/M5/M6 into the architect queue |
| **R4** — `review_2026-10-07-lsqv2-spec-set-full-review.md` (six panels; findings `F1-*`/`C1-*`/`C2-*`) | 22 (+24 C2) | 22 | 2 | 8 | 6 | 5 | 1 | 0 | **A−** | 3/3 F1s real at **100% blocker precision**, and the sole review that both named the F1-1 shape carrier and owned F1-2's disputed status; but **missed 3 of the 6 MECH defects** its siblings found |
| **R6** — `review_2026-10-06-lsqv2-spec-latest-fidelity-coherence.md` (coordinator + 6 workers; findings `H-*`/`M-*`) | 15 | 15 | 1 | 3 | 4 | 5 | 2 | 1 | **A−** | Co-discovered `H-A` but supplied what made it *actionable* (the counter-case, the ~71-site count, the one-char fix); **sole** catcher of the R4 provability gap |
| **R5** — `review_2026-10-07-lsqv2-spec-adr0043-post-grill-fidelity-coherence.md` (single agent, ADR-delta; findings `MS-1`, `RR-1`…`RR-6`) | 7 | 7 | 0 | 1 | 0 | 6 | 0 | 0 | **C+** | 7/7 real but **both** substantive findings were 3–4-way convergent; its durable contribution is a **diagnostic pattern** (`RR-6`, the intra-entry CLOSED-header/OPEN-body two-tone), not an instance |

**What the ranking says about method.** Breadth of the **unit of analysis** predicted value better than finding count did. The reviews that read whole mechanisms *across* files (R2, R3) produced the class-A/B findings; the one that read a single axis hard (R5) was precise but convergent. The corroboration is the point: R1's five BLOCKERs were all independently reached by R2, so R1's A-class value is **corroboration, not discovery** — while its *uniquely*-caught items are all class-B carrier gaps.

**A caveat on the grades.** "Unique" is qualified throughout: ADR §20's own attribution table credits the six MECH rulings to multiple reporters, and no review is the sole discoverer of any A/B item except where noted. R2 and R3 are graded A on **volume of load-bearing finds**, R4/R6 on **precision per read**.

---

## 2. What the verification found: my passes were NOT complete

This is the headline, and it is a correction to my own earlier claims.

Two of my claims were **true but insufficient**: "Gate 1 (live-open census) EMPTY" and "0 malformed tables". They measured the properties I chose to measure. Measured against **buildability**, the set is at roughly **70–85% addressed**, not closed.

**One class-A defect was still live in the delivered state:** `RAW:23` carried the **inverted `is_before` formula** — I fixed the definition at `Block:58` and missed its restatement. (Fixed this session.) And R1 found that **B2's fix moved the defect to a sibling rather than removing it**: `LoadUnit:72` gained the `bank_map`+`VLEN`, but **`Block:284`'s census row still reads `data_out?` with no `bank_map`**.

### The deduplicated OPEN set (~40 items)

**Class A — correctness (3 open after the RAW:23 fix):**
- `LoadUnit:76`'s s3 "exactly once per pass" **hard assert** contradicts its own row 1 ("no enqueues") — a squash-with-pass-in-flight fires the assert (R4 `C1-11`).
- LRQ `entries[i].scheduled` means "selected", not "a pass is in flight" — a first-pass in-flight cflow and a parked one both satisfy the selection predicate ⇒ **two passes in flight for one cflow** (R3 `F-04`).
- MergeBuffer `has_mask` is declared with no consumer, and §2 has **no pending-fire queue** for completion-arbitration losers (`VLoadPorts = 1` vs up to 8 sibling uops) (R3 `F-10`).

**Class B — spec holes (no producer / two statements that cannot both hold) — ~13:**
`Block:284`'s read-census row (R1 B2 remainder) · `xlate_epoch` rides into every PSQ entry at STA and is **never stored** (R2 `XC-2`) · `stale_count`/`has_stale`: LRQ exports them, **parent = 0, PSQ = 0** ⇒ `tlbi_sync_comp`'s store term has no producer (R3 `F-12` / R4 `C1-8`) · the **VSQ cflow link-head field does not exist** though ADR §3 and four sites attribute it (R3 `F-32` / R4 `C1-9`) · `storeList` has **no `tid`** dimension yet §3.4 requires "same `tid`" (R3 `F-33`) · the NSQ has **no non-empty dispatch guard** ⇒ head-of-queue starvation (R3 `F-34`) · the R4 ring-distance bound is a **hard assert with no construction guarantee** and no live-reference enumeration (R3 `F-31`, R6 — R6's sole unique class-B) · parent `W18a`/§3.7 #1 omit `mb_index` (R4 `C1-3`) · parent `W6a` declares **no return** though LRQ:28 asserts it carries the combinational `lrq_idx` (R4 `C1-4`) · `mark_store_addr_ready`'s `ssid`/`storeSetHit` legs have **no dispatch→SU carrier** (R4 `C1-5`) · the G-7(ii) store-side `stale_epoch` latch: PSQ `stale_epoch` = **0** (R4 `C1-7`) · MB's `entry_id` "never aliases" inference + the missing `LMUL×(nf+1) ≤ 8` contract (R1 `P7`/`P7b`) · `nuke_out` carries no `vsq_id` for the PSQ-side fires (R1) · StoreUnit's scalar payload lacks `nsLsElem` (R2 `STG-8`) · `VecUopEntries` is not an admission term (R2 `BLK-09`) · `entries[i].fault` has **no port and no producer** (R1, unique).

**Class C — cross-file (~10):** scalar `nsLsElem = 2` reaches Block/PSQ/VSQ/parent but **not StoreUnit/VectorLSQ/TB** (R3 `F-08`) · `parent:19` + `PSQ:264` still name **VectorLSQ** for cflow production against `VectorLSQ:24` (R2 `VM-1`) · `Block:81`'s G-6-**struck** "RAW nuke + replay" (R2 `VLQLRQ-5`) · "ORB never translates" vs `W4a` (R2 `MA-6`) · `write_data`'s **four shapes** (R6 `M-B`) · TB `cmd`/`atom_w` still 0 (R4 `C1-18`, third round) · TB's dcache port payload vs Block §3.1 (R3 `F-23`) · TB's two-epoch contradiction (R3 `F-25`) · LQSupport's two different "H25 fixes" (R3 `F-36`) · `parent §1.2`→§1.2b citations ×5, `W21` childless (R1 `P5b`).

**Class D — register (~5):** `Block:50` "the other **three** frontiers"; `PSQ:52` "the **four** VSQ-id pointers" (R2 `MA-12`) · `StoreUnit:220`'s `youngCrossHead` rests on the **deleted** UQ (R2 `STG-4`) · Block §7(d)'s sweep counts (R2 `BLK-07`) · CONTEXT:801's heading says "§16–§18" over §19 entries (R2 `MA-3`) · ADR:176's "55 flags (36+15+3)" ≠ 55 (R3 `F-15`).

**Class E — completeness (~15):** **6 unbounded walks** remain (StoreSetCL §3.4 squash; VSQ §3.2 #1b retire, #1a dealloc, §3.3 cancel-clear; PSQ §5 frontier; parent §3.2 row 7c) (R3 `F-17`) · `PSQ §3.1a` **dangles 4×** (Block ×2, parent, StoreUnit) (R3 `F-09`) · `SSIDW` used, only `SSID` declared (R2 `BLK-12`) · `snoop_inv` absent from §3.1's census (R2 `BLK-06`) · the `uopNum` clamp attributed to unwired decoders (R2 `BLK-11`) · parent/LQSupport "Self-contained" with `cflow`/`ORB` undefined (R3 `F-16`/`F-40`) · ~21 live `file:line` citations (R3 `F-11`) · the TB supportability matrix: **14 of 32 scenarios unconstructable** (R3 `F-22`–`F-30`) · Block I9/I13/I14 unjudgeable + 8 missing Checks (R3 `F-41`) · the TB `data_ready` sampler (R1) · `entry_ctrl`'s declared LRQ poll (R1) · `set_store_delivery_done` absent from Block (R1).

**Class F:** ADR:176's count (above) · remaining editorial.

---

## 3. Consequences

1. **Do not re-claim a closed state from a gate.** The gates I ran were true and insufficient. The only completeness test that has ever worked on this set is **reading it against the rulings** — which is why this verification, run by the reviews' own authors' rubric, found ~40 items the file-keyed passes missed.
2. **The five-pass delivery is real but partial.** The six MECH rulings, the `is_before` inversion, the `whole_line` polarity, the register sweep and the record layer all landed and hold. What did not land is the **long tail**: the P3 carrier sweep, the TB supportability matrix, the remaining unbounded walks, and the last class-B holes.
3. **The reviews are the asset.** Ranked R2 ≈ R3 > R1 ≈ R4 ≈ R6 > R5, they collectively caught 4 classes of defect my own passes could not: **defects in the ADR itself** (9 of them), **carriers with no producer**, **walks with no bound**, and **scenarios with no construction path**. A review that reads whole mechanisms across files outperformed a review that reads one axis hard.
4. **Nothing above re-opens a settled mechanism.** Every open item is an application, carrier, register or completeness gap — the architecture has now survived **seven** review generations unchanged.

*Verification-only; the one fix applied was `RAW:23` (the inverted formula restatement). All other open items are unfixed, listed above.*
