# LSQv2 spec-set review — post-grill, comprehensive (2026-10-06/07)

**Reviewer:** main agent + a reviewer panel (family reviewers for Block, Store, Load,
Vector, Parent, Support; two cross-cut reviewers; one authority-layer reviewer), with
the **main agent independently verifying every BLOCKER/HIGH-class finding** that
appears in this report.

> **Panel-completion note.** The API endpoint failed repeatedly mid-run
> (`400 All target providers failed`), killing eight of ten reviewers at least once —
> several resurrected themselves and flushed complete reports late (`05_vlq_lrq.md`,
> `06_loadunit.md`, `09_vector_mergebuffer.md`, `04_storeunit_storeset.md`,
> `08_parent_support_tb.md`). **Every family is now covered by a complete report.**
> Recovery path: the main agent re-derived the Load family's headline items and wrote
> a synthesis (`03_load.md`) before the specialist reports landed, completed the
> Vector family (`04_vector.md`, later extended by `09_vector_mergebuffer.md`), and
> covered the whole authority layer itself (`00_MAINAGENT_FINDINGS.md`) — the
> authority reviewer never wrote. **Residual gap: the authority layer has no dedicated
> reviewer**; it is covered only by the main agent's `MA-*` findings.

**Subject.** The 15 `src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md` specs at HEAD
(`eabc1d9e62`); the ruling record (ADR 0043 §1–§19); the vocabulary authority
(`CONTEXT.md`); the related plan-sets and ADRs.

**The question.** *Are all the design changes in ADR 0043 and the related plans
faithfully reflected in the spec, and is the result consistent, clear,
self-contained and logically coherent?*

## Method

- The peer review is **read-only and evidence-based**; every finding carries a
  working-tree `file:line`, and the exact string was re-grepped immediately before
  filing.
- The main agent **independently re-derived** each BLOCKER/HIGH and **dismissed
  three candidate findings as false positives** (recorded below) — the panel was
  treated as a source of hypotheses, not of conclusions.
- **Blast radius of the edits under review:** `62797e0b89` touched all 15 specs
  (+463/−254); `0443565e1c` touched all 15 (+574/−343); `eabc1d9e62` touched 4.
  **All 15 files are LF-only (CRLF = 0) and keep their §0–§9 heading structure** —
  verified mechanically, so the review focused on content, not structural damage.

## Verdict

**Faithfulness — PASS with exceptions.** Every ruling in ADR 0043 §1–§19 that has a
home in the specs is present at a real site with the ruled content. The §14
amendments (G-1/G-3/G-10/G-12 + F1-B/R4/R3), the §15 R1–R5 overrides, and the
§16–§19 grill rulings all landed. **Four ruled mechanisms are nonetheless
unimplementable as written** (STG-1/2's cross-line request identity, STG-3's cancel
return for the not-yet-STA'd class, XC-2's unhoused `xlate_epoch`, BLK-09's missing
admission term) — each a place where two ruled statements cannot both hold, not a
missing ruling.

**Supersession — PASS for mechanism, FAIL for the register layer.** No retired
mechanism survives as live *normative* text in any of the 15 specs: `UnalignQueue`,
`uq`/`uq_pending`, `xhold`, `paddr2`, `memory_type2`, `ByteMaskW`, `vec_inactive`,
`st_data_ready_vec`, `reg_offset`, `flow_map`, `reqNum`, `rar_reg`, `sc_released`,
`credit_return`, `numLsElem`-as-allocated, `promoted(`, `set_can_wb_range`,
`lsqIdxStart/End`, `is_fence_store` (dual-class), `possible_load_violation`, the
`LRQSize == VLQSize` tie — every hit is a strike note, a tombstone, a
definition-by-repurposing, or the frozen v1 port argument. **But the artefacts a
reader consults still contradict the rulings:** the specs' own **§8 open-flag
registers list closed flags as open** (MA-8), the **vocabulary authority still
teaches the deleted UnalignQueue** (MA-2), and the **plan-set and CONTEXT.md are
stale about their own completion** (MA-3, MA-4).

**Consistency — FAIL on one BLOCKER, otherwise good.** §0's `is_before` definition
— the set's self-declared *only* definition, used ~114 times — **has its operands
swapped and inverts every gate** (MA-11). With that one fix, the shared-name
contract (`uop_id`, `sq_phys_idx`, `sq_snap`, `ps_idx`/`orb_idx`) and every
ADR-fixed number check out set-wide.

**Self-containment — PASS with holes.** An implementer can build from the set, but
a few surfaces are unowned or unproduced: the PSQ stores no `xlate_epoch` although
G-1/F1-B key on it (XC-2); `VecUopEntries` is bound but is not an admission term
(BLK-09); `g-P1` was never harvested (MA-10).

**Coherence — PASS with two internal contradictions.** The I18/ORB-no-drain
liveness argument, the G-3 settled escape, the R1-amended retire gate and the §6.3
`sq_snap` proof all state their preconditions. Two pairs cannot both hold: the ORB
"independent of `PSQSize`" reason vs `ORBSize = PSQSize/4` (MA-1), and Block's "ORB
entries never translate" vs `W4a`/§6.6 (MA-6).

## The five questions, answered

| Question | Answer |
|---|---|
| All ADR changes faithfully updated into the spec? | **Yes, with 4 unimplementable-as-written spots** (STG-1/2, STG-3, XC-2, BLK-09) |
| Consistent? | **One BLOCKER** (inverted `is_before`); otherwise consistent |
| Clear? | **Yes** — but the §8 registers and CONTEXT.md mislead about open/closed state |
| Self-contained? | **Mostly** — a few unowned/unproduced surfaces |
| Logically coherent? | **Yes, bar two internal contradictions** (MA-1, MA-6) |

## Findings roll-up

**4 BLOCKER · ~36 HIGH · ~70 MEDIUM · ~40 LOW/EDITORIAL** (deduped across reports; a
shared root cause may be counted once per reporting reviewer). The findings cluster
into **four systemic classes**, which is the most useful way to read them:

| Class | Instances | Nature |
|---|---|---|
| **A. Stale-open register** — a closed flag printed as open, or an unruled-status phrase on a ruled item | MA-8, XC-1/XC-2, PAR-103/104/104b, PST-2/3/4/13, VSQ-3/VSQ-6, VLQLRQ-8, VM-3, RA-6 | The ADR is closed; the spec's §8 and inline markers still say otherwise |
| **B. Half-applied edit** — a rename/rule applied at the named site, missed in its sibling | MA-13 (the `1-credit` residue), VLQLRQ-1 (`rar_reg` header), VLQLRQ-5 (Block I18's "nuke + replay"), VM-1 (the `g-15` attribution), SET-1/SET-2 (`g-9`), RA-1/RA-3/RA-4 (the `vsq_id` re-key reached the compare, not the payload) | Exactly the pattern the ADR Status line itself confesses |
| **C. Unimplementable as written** — two ruled statements that cannot both hold, or a mechanism with no producer | STG-1/2 (cross-line tag), STG-3 / VSQ-2 (the cancel return for the never-STA'd class), XC-2 (`xlate_epoch` unhoused), LDU-1/LDU-4 (load-side interface), VSQ-1 (placeholder free), VSQ-4 (`set_store_delivery_done` cited to a Block row that does not exist), BLK-09 (missing admission term) | Each needs an architect decision |
| **D. False positive self-claim** — a `grep = 0`/`only occurrence`/`verified` assertion that is untrue | MA-7, STG-13, PAR-109/110, PST-14, VLQLRQ-10, VM-16, RA-13, BLK-07, VSQ-13 | Reinforces that the record layer must be re-measured, not trusted |

### BLOCKER

These are the findings that block implementation — the spec states something an
implementer cannot build, or a rule that computes the wrong thing.

| ID | Location | Finding |
|---|---|---|
| **MA-11 = BLK-01 = RA-5** | `LSQv2_Block_Spec.md:57` (restated-by-citation at `LSQv2_LoadQueueRAW_SubBlock_Spec.md:23`) | The set's **only** definition of the ordering primitive states `is_before(a, b) ≡ 0 < ((a − b) mod 2·N) < N` "— `a` is strictly older than `b`", which computes the **opposite** (ADR 0042:82's form is `((sq_snap − store_sq_alloc)` = `(b − a)`). Every `is_not_before(frontier, sq_snap)` gate resolves to the wrong half of the ring. **Found independently by three reviewers.** |
| **VSQ-1** | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:171` (with `:103`, `:48`) | The FREE/DEALLOC step **has no producer for a zero-cflow entry**: §3.2 #1a fires only on the `uop_drained` edge (a PSQ drain pop), but §3.6 #4 says of a placeholder "**no PSQ pop exists**" *and* "the free step (§3.2 #1a) completes in the same cycle the retire fires". Both cannot hold — as written every FENCE/aq-anchor **leaks one `allocated` entry permanently** and `vsq_free` never recovers it. |
| **LDU-1** | `LSQv2_LoadUnit_SubBlock_Spec.md:72`; `LSQv2_Block_Spec.md:279` | ADR §14 G-2's beat extension was applied **asymmetrically**: the store side got the full E5 treatment (`data` = `VLENB`-wide beat + `bank_map`), but the load side's `LoadToDCacheReq` carries **no `bank_map`** and `LoadUnit:72` has **no data field at all** — yet "one beat per cflow" with the reverse bank map is the load path's whole mechanism. The load side of the ruled extension is missing. |
| **CC-1 = SET-1** | `LSQv2_StoreSetCL_SubBlock_Spec.md:149` (also `:20`, `:25`, `:182`, `:189`) | **ADR §18 `g-9` is half-applied, leaving the file self-contradictory.** The bullet states the ruling (`slvpredctl.VEC_LFST_ENABLE` = bit 9 of `0x5C2`, reset 0) and then, in the same bullet, re-asserts the *pre-§18* reading: "ADR 0043 §9 … does **not** rule the register's name, address, or default … `[g-9]` carries the name/address". It does now. (Rated HIGH by its family reviewer, BLOCKER by the cross-cut reviewer — I keep the stricter grade because the same bullet both states and denies the ruled value.) |

### HIGH

| ID | Location | Finding |
|---|---|---|
| **MA-2** | `CONTEXT.md:707–709` (+`:797`) | The **vocabulary authority** still teaches the **deleted** UnalignQueue cross-line model, un-struck, plus a live G-13 `xhold` record — against the ADR's explicit "do not re-introduce". |
| **STG-1/2** | `LSQv2_StoreUnit_SubBlock_Spec.md:116`, `:177` | The cross-line store's two `translate_req`s are required to have **distinct `idx`** while `idx` = the VSQ id (one entry) — so the tags are identical; and the same note says both the "one pass issues both" and "two translates **across** cycles" (contradicting I5 and Block §2.3's `DTLBPorts = 7` census). |
| **STG-3** | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:68`, `:120`, `:199` | The R1 cancel-return record `sta_nsLsElem[vsq_id]` is "written by `write_addr`" — so the **not-yet-STA'd** class, the one ADR §15 R1 exists for, has no record; and `reserve_credits`' payload carries **no `vsq_id`** to fill it. |
| **XC-2** (06b) | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:40`, §2 tables | **Unhoused state:** `xlate_epoch` rides into every PSQ entry at STA (`write_addr` payload, StoreUnit:67) and is **never stored** — yet G-1's deferred fire and F1-B's once-per-(cflow, epoch) key on it. |
| **MA-8 = XC-1** | 5 sites: `VSQ:269`, `:271`, `:279`; `PSQ:317`; `MB:209–213`+`:216` | The specs' own §8 registers **list flags ADR §17/§19 closed as STILL OPEN** — in files whose own §2/§3 state them RULED. An implementer skimming VSQ §8 does not build the `g-10` setter. |
| **MA-13 = PAR-112 = PST-1** | `LSQv2_LSQParentCL_SubBlock_Spec.md:175` | The **fourth defect the ADR Status line claims fixed was half-fixed**: §3.1 #1 was corrected to `nsLsElem = 2`, but §3.6 :175 still says scalar stores "fail the **1-credit** reservation" — the sole live `nsLsElem = 1` residue set-wide, in the file that drives the credit reservation. |
| **LDU-1** | `LSQv2_LoadUnit_SubBlock_Spec.md:72`; `LSQv2_Block_Spec.md:279` | **ADR §14 G-2's beat extension was applied asymmetrically.** The store side got the full E5 treatment (`data` = `VLENB`-wide beat + `bank_map`, `Block:280`); the load side's `LoadToDCacheReq` carries **no `bank_map`** (`Block:279` lists `data_out?` while its prose claims the `VLEN` width), and `LoadUnit:72` has **no data field at all** — yet "one beat per cflow" with the reverse bank map is the load path's whole mechanism (`MB:48`). |
| **LDU-4** | `LSQv2_LoadUnit_SubBlock_Spec.md:60`, `:16`, `:156`, `:225` | **No declared edge writes the cflow's resolved address into its LRQ entry** — `resolved_addr` is mutated by `generation_alloc`/re-translation per LRQ §2, but LoadUnit's output table names no such edge. (Second, independent load-side self-containment gap.) |
| **VLQLRQ-1** | `LSQv2_LoadQueueReplay_SubBlock_Spec.md:9` | `rar_reg`'s deletion is **incomplete in the file that declares it** — the ADRs-carried header still reads "`rar_reg` is a **back-reference only**", which is the *rejected* alternative; ADR §17 `g-L13` ruled DELETION and `LRQ:92` strikes the field. |
| **VLQLRQ-5** | `LSQv2_Block_Spec.md:80` (I18) | The vocabulary authority still names the **G-6-struck** repair: a load that completed ahead of an invisible store "is repaired by the **RAW nuke + replay**" — `LoadUnit:225` says a nuke *never* takes the live-entry replay path. |
| **VM-1** | `LSQv2_LSQParentCL_SubBlock_Spec.md:19` | The parent still assigns cflow computation to "**VectorLSQ**/STA-LDU territory" — ADR §16 `g-15` ruled the builder is the **StoreUnit STA**, and `VectorLSQ §3.3 #2` explicitly disclaims it (`Block:413` states the ruling). |
| **VM-3** | `LSQv2_VectorLSQ_SubBlock_Spec.md:22` | `FlowIssueRate` is still called "a cflow-generation pacing knob **pending a ruling** (Block §2.3 gap g-1)" — ADR §16 `g-1`/`g-P6` RULED it (the generation pacer). |

### Representative MEDIUM

`MA-1` (ORB "independent of `PSQSize`" vs `= PSQSize/4`) · `MA-6 = STG-12` (Block
"ORB never translates" vs `W4a`) · `MA-10` (`[g-P1]` never ruled; "ZERO OPEN FLAGS"
overstated) · `MA-3` (CONTEXT missing `slvpredctl`/`VEC_LFST_ENABLE`/`W4a`; §19 under
a "§16–§18" heading) · `MA-4` (plan-set stale about its own completion) · `STG-4`
(StoreUnit `youngCrossHead` guard dropped on the **deleted** UQ model) · `STG-8`
(scalar `nsLsElem = 2` absent from the file that must put it in the call) · `BLK-06`
(`snoop_inv` missing from the §3.1 census) · `BLK-07` (the §7 sweep's own counts are
wrong again) · `BLK-09` (`VecUopEntries` not an admission term) · `BLK-11` (the
`uopNum` clamp attributed to XS decoders the source says are not wired) · `XC-3`
(deferred RAW fire cited as `W4a` by one file, `W4b` by another) · `XC-5`/`XC-7`.

### Representative LOW/EDITORIAL

`MA-5` (MB "the OPEN …" wording) · `MA-7 = STG-13` (three literal `grep = 0` claims
are false) · `MA-9` (ADR Status: "10 fixlogs", 11 exist) · `MA-12 = BLK-17` (Block
§0 says "the other three frontiers") · `BLK-12` (undefined `SSIDW`) · `BLK-13` (dead
`PSQ §3.1a` / `PSQ §2` pointers) · `XC-4` (unresolvable `§` citations) · `XC-8`.

## Three candidate findings dismissed (false positives)

Recorded so they are not re-litigated:

1. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:203` "the **four** ordering frontiers"
   — **not stale**: it enumerates `data_ready` as an explicit fifth sibling in the
   same paragraph.
2. `LSQv2_LoadQueueReplay_SubBlock_Spec.md:133`'s `C_SMF` prose "promoted into the
   real PSQ or drained" — **not** a live use of the G-8-deleted `promoted()`
   predicate; the Wake cell correctly implements it as two frontiers, and
   "promote-or-drain" is ADR §4's own wording.
3. The ADR Status line's "the complete LSQv2 ruling record, **8 sections**" — accurate
   (8 enumerated *groups*, not 8 headings; the doc has 19).

## What this means for the "is it done?" question

The architecture is faithfully translated; the set is **not yet implementation-ready**.
Three things must be fixed first, in this order:

1. **The 4 BLOCKERs.** `MA-11` is a one-line operand swap in the set's most-used
   definition (`Block:57`), restated by citation at `RAW:23` — until fixed, every
   ordering gate is wrong in a uniform direction, and the test that would catch it
   (`test_frontier_monotone.py`) is accepted but **not authored**. `VSQ-1` leaks one
   VSQ entry per FENCE/aq-anchor. `LDU-1` leaves the ruled load-side beat extension
   unbuilt, and `CC-1` leaves the `g-9` ruling half-stated at its own home.
2. **Class C — the ruled-but-unbuildable spots** (STG-1/2, STG-3/VSQ-2, XC-2,
   LDU-1/LDU-4, VSQ-1, VSQ-4, BLK-09). Each is small (a payload field, a writer, a
   stored field, an interface width, an admission term, a free condition) but each
   needs an architect decision, because the spec does not contain the answer.
3. **Classes A, B, D — the register/edit sweep.** Mechanical, and it is the
   difference between "the design is closed" and "the design reads as closed". The
   prior pass's own headline was that the record layer overstates; **that is still
   true, one generation later** — the ADR's Status line's four claimed fixes number
   three complete and one half-applied (MA-13).

The good news is proportionate: the mechanisms are right, the numbers check out
set-wide, and the failures are concentrated in **the prose that describes state**
(open/closed, applied/pending, one/two) rather than in the architecture.

## Files in this directory

| File | State |
|---|---|
| `00_BRIEF.md` | the panel brief (method, authorities, severity rubric) |
| `00_MAINAGENT_FINDINGS.md` | **main agent, `MA-1`…`MA-14`** — all independently verified |
| `00_CONSOLIDATED_REVIEW.md` | this report |
| `01_block.md` | Block family (1 BLOCKER, 3 HIGH, 8 MED, 4 LOW, 2 ED) |
| `02_store.md` | Store family (4 HIGH, 8 MED, 4 LOW) |
| `03_load.md` | Load family — main-agent synthesis |
| `03a_loadunit.md` | LoadUnit specialist (1 HIGH, 4 MED, 4 LOW) — corroborates `06_loadunit.md` |
| `03_vsq.md` | VirtualStoreQueue specialist (1 BLOCKER, 4 HIGH, 6 MED, 4 LOW, 1 ED) |
| `03b_vlq_lrq.md` | VLQ + LRQ specialist — second independent pass (1 HIGH, 2 MED, 4 LOW, 2 ED) |
| `04_storeunit_storeset.md` | StoreUnit + StoreSetCL (6 HIGH, 4 MED, 5 LOW) |
| `04_vector.md` | Vector family — main-agent pass |
| `05_vlq_lrq.md` | VLQ + LRQ specialist (5 HIGH, 4 MED, 2 LOW) |
| `05a_parent_cl.md` | Parent wiring + LQSupport (`PAR-100`…`PAR-115`) |
| `06_loadunit.md` | LoadUnit specialist (1 BLOCKER, 4 HIGH, 5 MED, 2 LOW, 1 ED) — second independent pass |
| `06a_crosscut_deletion.md` | deletion sweep — complete; numeric sections partial |
| `06b_crosscut_citations.md` | citations/ownership (2 HIGH, 3 MED, 3 LOW) |
| `07_raw_rar.md` | RAR + RAW specialist (5 HIGH, 8 MED, 2 LOW, 1 ED) |
| `10_crosscut_wrows.md` | **W-row / seam cross-cut — the "demonstrated unit"** (2 BLOCKER, 5 HIGH, 6 MED, 4 LOW). Independently corroborates the whole systemic set (stale-open flags, CONTEXT, the 1-credit residue, ORB sizing) |
| `08_parent_support_tb.md` | Parent/Support/TB (4 HIGH, 9 MED, 2 LOW, 1 ED) |
| `09_vector_mergebuffer.md` | VectorLSQ + MergeBuffer specialist (4 HIGH, 9 MED, 6 LOW) |

> **Reviewer IDs were assigned ad hoc during the flaky-endpoint recovery;** several
> reports carry their own scheme (`PAR-*`, `PST-*`, `VLQLRQ-*`, `LDU-*`, `VM-*`,
> `SU-*`/`SET-*`, `VSQ-*`, `RA-*`). Two parent/support reviewers covered overlapping
> scopes (they corroborate each other), and three reporters independently found the
> `is_before` inversion. Both cross-cut reviewers used `XC-n` — cite as `06a:XC-n`
> and `06b:XC-n`. The authority-layer reviewer never wrote a file; that layer is
> covered in `00_MAINAGENT_FINDINGS.md`.

**ID collision to note:** the two cross-cut reviewers both used `XC-n`. Cite them as
`06a:XC-n` and `06b:XC-n`.

## Confidence and limits

- **In scope:** the 15 specs, ADR 0043, CONTEXT.md, the plan-sets, the adjacent ADRs.
- **Out of scope:** whether the design is *good*; conformance to XiangShan/Spike by
  other means; test execution (the specs' `LSQv2_*` test dirs do not exist — I8's
  "drafted, not authored" state, a legitimate deferral).
- **Not a correctness proof.** This review checks that the spec says what each ruling
  says and that the rulings do not contradict each other or themselves. It does not
  prove the architecture implements ISA semantics — that is the test suite's job, and
  the five `test_*.py` names this review would pin (MA-11's golden case, the
  split-law matrix, the frontier monotonicity, the cancel arithmetic, the reverse
  bank map) are exactly the obligations the specs already declare.
- **Panel incompleteness is a coverage limit, not a clean bill.** Every family now
  has a complete dedicated report (several arrived late as the endpoint recovered).
  The one layer **without** a dedicated reviewer is the **authority layer** (ADR
  self-consistency, CONTEXT, plan-sets, adjacent ADRs) — covered only by the main
  agent's `MA-*` findings. `00_BRIEF.md` was written for the first dispatch; the
  reviewer-ID scheme drifted during recovery and is documented in the file index.
