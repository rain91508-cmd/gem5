# LSQv2 spec set — comprehensive review of the ADR-0043 spec changes (2026-10-06)

**Reviewed artifact.** The three docs-only commits
`edcbfe4d96` (ADR 0043 + the Gate-2 cflow-era re-audit of all 15 `LSQv2_*` specs),
`343ccf84b6` (Gate-2 review fixes + ADR §12 R1–R4 + §13 R5/R6), and
`f06637c911` (the 2026-10-06 closure-review text pass + ADR §14 G-1…G-13).

**Verified precondition:** `git diff --stat f06637c911..HEAD -- block_spec_cl/ superpowers/`
is **empty** — no spec byte has changed since `f06637c911`, so the working tree
**is** the artifact under review.

**Questions asked** (the user's, verbatim in substance):
1. Have **all** design changes in ADR 0043 and the related plans been **faithfully**
   updated into the spec?
2. Is the updated spec **consistent** — no cross-file or intra-file contradiction?
3. Is it **clear, self-contained and logically coherent**?

**Method.** Five family reviewers ran in parallel against a shared brief
(`00_BRIEF.md`), each owning a disjoint file set with the Block spec as the
vocabulary authority: **Block** (`01_block.md`), **S store** (`02_store.md`),
**L load** (`03_load.md`), **V vector** (`04_vector.md`), **P parent**
(`05_parent.md`). Each built a ruling→spec coverage table, ran a grep-driven
supersession audit over ~25 retired terms across all 15 specs, and cross-checked
shared names and the ADR's numeric constants. The main agent then re-verified
every BLOCKER, every cross-family finding and every "the sibling is wrong"
claim against the raw working tree, and added the record-layer and
cross-cutting pass in `06_mainagent_crosscut.md`. Every finding in this report
carries a `file:line` in the working tree **and** has been re-confirmed by a
second reader (family reviewer → main agent, or the reverse).

**Total findings: 3 BLOCKER · 17 HIGH · 33 MEDIUM · 19 LOW · 10 EDITORIAL = 82**
(raw, across the six reports; per-family breakdown and ID inventory in §6).
Three are cross-confirmed reports of the same seam — the G-3 carrier note
(`MC-3` = `STO-4`), the G-12 carrier (`PAR-1` = `MC-12` = `LOD-6`) and the G-5
I16 site list (`STO-3`) — so the distinct count is **79**.

---

## Verdict

### Q1 — Fidelity: **PASS, with two exceptions.**

All five reviewers independently reach the same conclusion, and it is the same
conclusion the three prior review waves reached: **at the mechanism level there
is no ruling that is missing, mis-homed, or contradicted.** Every ADR §1–§14
mechanism — the cflow split hierarchy and bank geometry, the free-list PSQ with
`nsLsElem`/`psLsElem` credit reservation and STA release, the ORB and its
no-drain liveness invariant, the uniform line+bitmap forwarding key with the
intra-uop guard, the VSQ-id age space and the four ordering frontiers, the
load-side redesign (VLQ per-uop, LRQ per-cflow, generation-side backpressure),
the D-1=B commit model with R1/R2/R3 and the three-case `vstart`, the AMO-DRAIN
package, VSQ-only barrier placeholders, the TLBI stale-on-entry + epoch model,
the class-pending violation register, the scalar-only UnalignQueue, credit-metered
sizing — has a normative home with the ruled content, and every supersession is
struck with a note. `PSQ:195`'s check-complete conjunct, the `st_addr_ready`
barrier clause, the `RAW:21` release key, the `uop_id` dual definition,
`allValid`, LQSupport's R2 residue, the MergeBuffer `entry_id` stale filter and
the LoadUnit `uop_idx` selector — the five closure-reviews' headline defects —
are all **genuinely fixed**.

The two exceptions are **rulings whose own text was not brought current**, and
they are the shape worth naming:

- **G-6 ordered "Reword ADR §13 R5" and did not reword it.** ADR `:128` still
  reads "the load replays from its LRQ entry's stored VA" — the exact phrasing
  G-6 (`:144`) struck as wrong. The authority now contradicts its own latest
  ruling, and `LOD-5`/`PAR-6` show the struck phrasing surviving downstream at
  `RAW:168` (though the main agent's re-read finds that one an index-row *label*
  rather than a normative sentence — downgraded to MEDIUM, see §4.8).
- **G-1's deferred fire was closed as a rule and re-opened as a payload**
  (`STO-1`, below) — the ruling is in every spec, but the structure the ruling
  names cannot form the call it is told to make.

### Q2 — Consistency: **FAIL. Live contradictions survive in every family.**

This is the review's central result, and it is a *repeat* of the finding the
2026-10-06 closure reviews already made, now for the **third consecutive wave**:

| Wave | Claim made in the commit | Falsified by |
|---|---|---|
| Gate-2 (`edcbfe4d96`) | "cross-consistency sweep clean"; "all superseded-term stragglers classified … no live normative uses" | retracted in `audit_2026-10-04-gate2-consolidated.md` CORRECTIONS (H6/H7/H2/M2/M11/M12; three live uses) |
| Gate-2 fixes (`343ccf84b6`) | "all 15 specs consistent end-to-end"; "every superseded term now clears"; "shared names uniform" | retracted in `response_2026-10-06-lsqv2-closure-reviews.md` §1/§4 (A–O, 15 confirmed) |
| Closure pass (`f06637c911`) | "the set is now consistent end-to-end (the closures' defects fixed at the seams)"; `status.md` "Verification: … ALL confirmed FIXED" | **this review** — §4.1–§4.4 below |

The surviving contradictions are live normative text, not editorial residue:

1. **`PSQ:296` and `VSQ:238` both assert the parent never published the G-3
   carrier, and it did.** Both notes say the parent's publication table "still
   lists the three old frontiers and names no `retire_ready` row, and its
   `st_addr_ready_frontier` row does not carry the barrier clause … the parent
   spec **must** add the `retire_ready` row". `LSQParentCL:140` carries that row,
   `:137` carries the barrier clause, `:169` reads "**[g-R5-facts — CLOSED
   (ADR §14 G-3)]**". Found independently by the store reviewer and the main
   agent. An implementer following the PSQ/VSQ note is sent to the direct
   PSQ→VSQ interface **that G-3 explicitly rejects**.
2. **`PSQ:18` and `StoreUnit:18` still list G-5's dropped third match site.**
   G-5 narrowed I16 to the forward CAM + the RAW query P1; Block:73 and
   LoadUnit:26 were aligned; these two §0 rows were not.
3. **`LSQParentCL:164` contradicts `LSQParentCL:163`.** §3.6 rule 3 says
   "backpressure = VSQ full OR NSQ full"; §3.1 #2 in the same file gives the
   ruled conjunction `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`. Block
   §0 resolves the semantic ("exactly the negation of I1's admission
   conjunction") — so the parent's own rule 3 is the outlier.
4. **The Testbench and the LSQ define `tlb_walk_done`'s epoch differently.**
   `TestbenchInjection:71/:72` advances the epoch on `tlbi_inv`; every LSQ-side
   file (parent `:143`, LRQ §2 `:125`, Block `:143`) defines it as advancing at
   a **walk-drain** event. Under the TB's reading G-1's "once per (cflow, epoch)"
   key is wrong.
5. **`PSQ:197` contradicts `PSQ:202`'s next paragraph**; **`VSQ:103`'s
   "FREE can only follow RETIRE"** is false for the G-10 cancel path;
   **`VSQ:60` exports a per-entry `retired` field §2 never defines**;
   **`Block:78`'s I17** still routes `C_SMF`/AMO-DRAIN through `st_addr_ready`
   while I18/§3.6/§6.4 put promotion on `visibility` (≤3-cycle early clear —
   the last pre-R5 residue of G-8).

**The root cause, stated once.** Both prior CORRECTIONS sections diagnosed it
already and it has not been acted on: **the sweeps are keyed on struck
identifier *spellings*, and the residues are superseded *semantics* under
surviving names.** `retire_ready` was published, so a grep for
`retire_ready_frontier` in the parent *succeeds* — the note that says otherwise
is a sentence, not an identifier. This review adds a **second** root cause
distinct from that one:

> **The fix waves edit per-file and never re-read the sibling files that cite
> them.** The parent family added the `retire_ready` row in `f06637c911`; the S
> family's two notes *pointing at that row* were in the same wave and were not
> revisited. The same pattern produced the `status.md` residue (MC-1) and the
> `[g-21]` collision. Three waves, same shape.

### Q3 — Self-contained / coherent: **FAIL at the margins.**

The set is well-structured, honest about its own gaps (the `[g-*]` discipline is
genuine — 37 IDs, none invented), and the hard coherence arguments hold up: the
pre-own-reserve empty-forward-window proof, the ORB no-drain monotonicity
argument, the three-conjunct retire gate, the RAR lifetime story, the
generation-side-backpressure no-cycle argument.

But **four ruled mechanisms have no producer**, which is the same defect class
the closure reviews' R1 labelled "unhoused data" — and it is what makes the set
not implementation-ready:

- **G-12's Q-5′ ordering-mark table is owned by no file** (`PAR-1`, BLOCKER):
  Block `:337` says "the parent's", parent `:71` says "Block §3.6", and neither
  specifies it (`grep ss_dep\|strictly_ordered` in the parent = 0). LoadUnit
  §3.3 #1's per-uop ordering gate reads it.
- **G-1's deferred RAW fire cannot be formed** (`STO-1`, BLOCKER): `PSQ:208`
  must fire `store_addr_writeback`, whose payload (`RAW:41`) leads with
  `rob_idx`, which RAW's P0 filter dereferences (`RAW:102`) — and the PSQ holds
  **no `rob_idx` anywhere** (`grep -c` = 0; absent from the `write_addr` slot
  tuple at `PSQ:40` and both §2 field tables; no reverse `rob_idx_of` exists).
- **R3's s3 fate edge cannot name the entry** (`LOD-2`, BLOCKER): `LRQ:37`'s
  `enqueue` payload carries no entry id, yet `LRQ:103/:104` free/reuse
  `sched_index`, which only `reissue_out` (`LRQ:64`) ever supplies — so a
  **first-pass** cflow has nothing to free. `LoadUnit:100` declares the missing
  `lrq_entry_id` with no producer because `LRQ:38`'s `generation_alloc` returns
  nothing.
- **The G-4 association carrier does not exist where cited** (`LOD-4`):
  `LRQ:28/:87/:221` rest the whole lifetime story on "RAR's own `lrq_idx`", and
  `RAR:67–70` has no such §2 field.

Plus two set-wide underspecifications that no family could fix alone:
**`is_before`/`is_not_before` — the predicate under every ordering rule in the
cflow era — is defined nowhere** in the 15 specs, the ADR, or CONTEXT.md
(~42 uses), and **the beats-per-cflow count is never stated** (see §4.7), which
the `K = DcacheWritePorts` discipline depends on.

### Bottom line

**ADR 0043's design is faithfully and completely reflected in the spec set; the
spec set is not yet internally consistent, self-contained or implementation-ready.**
The gap is not mechanism — no reviewer re-opens a settled ruling — it is **seam
hygiene, four unhoused producers, two rulings that did not reword themselves, and
a record layer that certifies completion it has not verified.** This is the third
consecutive wave with that exact certification failure, so the recommendation is
not "do another text pass" but "**change the verification unit**".

---

## 2. The rulings that were *closed as rules* and *re-opened as seams*

These three are the highest-value rows in the report, because each is a G-ruling
the fixlog records as applied and the closure-response records as closing a
blocker.

| Ruling | Recorded as | Reality at HEAD | Sev |
|---|---|---|---|
| **G-1** the third `raw-check-complete` fire site | "closed — the #1 blocker" | The **rule** is everywhere; the **call cannot be formed** (PSQ has no `rob_idx`, the payload's age key). `STO-1`/`MC-13` | **BLOCKER** |
| **G-3** the retire-fact carrier | "closes g-R5-facts" | The carrier **is** published (parent `:140`) — and two sibling files still say it is not, pointing at the carrier G-3 **rejects**. `MC-3`/`STO-4`/`PAR-2` | **HIGH** |
| **G-12** the ordering-mark carrier | "closes the R2 ownership question" | The carrier is **owned by no file** — circular attribution. `PAR-1`/`MC-12`/`LOD-6` | **BLOCKER** |

And one where the **applied form contradicts the ruling text**: **G-10's
`credit_return`**. The ADR amended it after the S family found the literal
`Σ nsLsElem` over-returns, and both `PSQ:191` and `VSQ:129` now require the
conserving composition (whole `nsLsElem` for a not-yet-STA'd uop; **one per
allocated `psLsElem` entry** for a STA'd one) — but the VSQ's callee port list is
`enq_alloc`/`retire_walk`/`cancel_after`/`set_barrier_processed`/`set_executed`/
`set_can_wb` (**no STA-ack**) and its entry field table (`:75–:81`) has
`nsLsElem` but **no `psLsElem`**. Both files then forbid the PSQ to re-derive it
("this structure only adds it"). So the conserving composition is
**unimplementable as homed**: on a post-STA cancel the set must return either the
whole `nsLsElem` (over-return by `Σ psLsElem`) or nothing. `STO-2`/`MC-14`, **HIGH**.

---

## 3. Findings — BLOCKER

| ID | File:line | Finding |
|---|---|---|
| **STO-1** | `PhysicalStoreQueue:208` (+ `:40`, `:81–100`); `LoadQueueRAW:41`, `:102` | The G-1 deferred fire's payload cannot be formed by the structure that fires it: `store_addr_writeback` leads with `rob_idx`, which RAW's P0 filter dereferences, and the PSQ holds no `rob_idx` anywhere. |
| **LOD-2** | `LoadQueueReplay:37` + `:103` vs `LoadUnit:100` | R3's s3 fate edge cannot name the entry it must free/reuse for a **first-pass** cflow: the `enqueue` payload has no entry id and `generation_alloc` returns nothing. |
| **PAR-1** | `LSQParentCL:71`; `Block:337`; `LSQParentCL:52`, `:93` | G-12's Q-5′ dispatch-latched pending table — now carrying the load side's entire ordering gate — is owned by no file: the parent defers to Block §3.6, Block §3.6 defers to the parent. |

## 4. Findings — HIGH

**4.1 `MC-1` — `status.md`'s Current Focus is stale on the very sections the pass edited.** The 2026-10-06 entry still records, as the pass's open finding, that "the parent's publication table … names no `retire_ready` row, and its `st_addr_ready_frontier` row does not carry the barrier clause" — false at HEAD.

**4.2 `MC-3` / `STO-4` — the two live "parent unedited" notes.** `PSQ:296`, `VSQ:238`. See §1-Q2 item 1. This is the one finding two independent passes reached from opposite directions (V-family store reviewer + main agent).

**4.3 `MC-3b` — `[g-21]` and `[g-22]` are each allocated to two unrelated gaps.** `g-21`: parent `:234` = "frontier monotonicity not proven" (matches the register) vs PSQ `:296`/VSQ `:238` = "the parent side is unedited". `g-22`: PSQ `:294` = "RAW exactly-once fire" (matches the register, `audit…consolidated.md:77`) vs `StoreSetCL:185` = "the four predictor sizes' Block §2 home" (matches `fixlog_2026-10-06-textpass-P-parent-support.md:70`). In both cases the register recorded **one** side and silently absorbed the other. The register has corrupted its ID space in two of the last two waves (`g-8` tombstone retracted in this same file).

**4.4 `STO-3` — G-5's narrowed I16 site set is re-opened by live §0 text.** `PSQ:18` and `StoreUnit:18` still carry the three-site list; Block `:73` and LoadUnit `:26` were aligned.

**4.5 `STO-2`/`MC-14` — the `[g-20]` composition is unimplementable as homed.** See §2.

**4.6 `PAR-2`, `PAR-3`, `PAR-4`, `PAR-5` — four more in-family contradictions.** The TB still calls `[g-5]` unresolved (`:74`, `:104`) while four other files mark it CLOSED by G-2 (and the main agent's §4.7 shows the TB is the one file that is *right*); the parent's backpressure rule contradicts its own admission conjunction (§1-Q2 item 3); the TB's epoch producer contradicts the LSQ's (§1-Q2 item 4); `sq_empty` is derived from the store-byte **drain** walk, which is vacuous at an unprocessed barrier — exactly the state that holds the drain gate.

**4.7 `MC-7b` — the beats-per-cflow count is never stated, and the K-beat discipline depends on it.** `VLENB` at VLEN=128 is 16 B, so one cflow beat is 16 B; a 64 B line therefore takes 4 beats at VLEN=128, 2 at 256, 1 at 512 — and no spec says so. ADR §2a, PSQ §3.5 and the `test_drain.py` assertion all bound "up to K = `DcacheWritePorts` beats in flight **within one VSQ entry**"; whether that bound counts cflows or beats (and whether a single multi-beat cflow can violate it alone) is unstated, as is the D-Cache line-ownership / port-sharing rule the G-2 width change implies.

**4.8 `LOD-1` — `k ≤ LoadPorts` is asserted five times as the premise of the no-cycle argument and derived nowhere.** `LOD-3` — LoadUnit §3.4 row 6 fires `fu_real_complete` + `sb_setReg` unconditionally, including for vector cflows, contradicting row 2's own carve-out and Q40's per-uop MergeBuffer fire. `LOD-4` — G-4's association carrier (`RAR §2`'s `lrq_idx`) does not exist. `LOD-5`/`PAR-6` — G-6's strike did not reach RAW:168; **main agent's re-read downgrades this**: the line is an index-row *label*, not a normative sentence (main agent's re-read is the more charitable one and is the one this report uses).

**4.9 `VEC-1` — `UNIT_STRIDE_WHOLE`'s slice flow is 8 B regardless of the uop's `eew`.** `VectorLSQ:78`/`:119` define `VLENB/8` flows of 8 B each with no EEW restriction and no natural-alignment term. For a legal `vl1re8.v`-class uop every byte is EEW-aligned so ADR §7's raise never fires, yet an 8 B flow at an EEW-aligned base can straddle the 64 B line, so line-membership coalescing yields **2 cflows from 1 flow** — falsifying the ruled `cflow_count ≤ issued flows ≤ nsLsElem` that Block §2.6's per-uop sizing and the whole credit-conservation argument rest on. The plan-set's B-16 already names `VLENB/8 ≠ VLEN/EEW` as the latent route, but guards only mode *selection*. **`VEC-2`** — one wire, two declared rates (`accept_vec_uop` ≤ `VLoadPorts` vs the MB beat ≤ `LoadPorts`).

**4.10 `BLK-01`–`BLK-03`** — `I17`'s pre-R5 frontier set; `is_not_before` undefined; §7 sweep (c)'s pass condition cannot be met (`RarIdxW`/`RawIdxW`/`ROBIdxW` cited to a §2 table with no rows for them) and its measurement is stale.

**4.11 `MC-8` — the plan-set still carries ADR-superseded sizing as live instruction.** §5 Gate 2's `B-11` row (`RAWSize ≥ MaxFlowNum`; `RARSize ≥ 2·MaxFlowNum`) and §3.4's capacity table are superseded by ADR §11's "throughput knobs, hard rule ≥ 2" (which Block §2.6 implements), but neither is struck, while the plan-set's Status line declares the pass applied.

**4.12 `MC-9`, `MC-10`, `MC-11`** — no test for the bank-conflict **split law** (the invariant `psLsElem ≤ nsLsElem` — and therefore credit conservation — rests on it); `[g-22]`'s RAW exactly-once question sits **on the retire path** and is explicitly left unadopted; `is_not_before` undefined.

**4.13 `block_testplan` absence** — Block §7 requires one `LSQv2_<Block>_Test_Plan.md` per block; **0 of 15 exist** (`docs/block_testplan/` holds BAC/BPredUnit/Fetch/FTQ only). The closure review's item N was never actioned.

---

## 5. MEDIUM / LOW / EDITORIAL — index

| Sev | IDs |
|---|---|
| MEDIUM | `STO-5` (FREE-before-RETIRE claim false for the cancel path), `STO-6` (`st_addr_ready` self-contradiction), `STO-7` ("monotone; no deadlock" rests on an unstated sizing premise), `STO-8` (`retired` field undefined), `LOD-6` (Q-5′ table, same seam as PAR-1), `LOD-7` (LoadUnit omits the birth edge it calls; nobody assembles "the union of all sources"), `LOD-8` (G-7's latch on the LRQ but not LoadUnit's in-flight stale pass), `LOD-9` (uop-granular translate tag vs per-cflow resident), `LOD-15` (VLQ §8 reports two already-closed residuals as open), `VEC-3` (`dest_vec_reg` producer), `VEC-4` (fof fault-completion delivery), `VEC-5` (G-2 precision), `VEC-6` (replay split omitted), `VEC-7` (record free edge vs `std_trigger`), `PAR-6`…`PAR-13`, `BLK-01`…`BLK-03`, `MC-4` (four frontier spellings, no equivalence rule), `MC-7d` (TB stale g-5), `MC-8`, `MC-9`, `MC-10`, `MC-11` |
| LOW | `STO-9`…`STO-12`, `LOD-10`, `LOD-11`, `LOD-14`, `VEC-8`…`VEC-11`, `PAR-14`…`PAR-17`, `BLK-04`, `BLK-05`, `BLK-06`, `MC-7c` |
| EDITORIAL | `STO-13`, `LOD-12`, `LOD-13`, `VEC-12`, `VEC-13`, `PAR-18`…`PAR-20`, `BLK-07`, `MC-5` |

Notable MEDIUMs worth the architect's eye: **`STO-7`** (the ORB liveness argument's
"the starter is guaranteed because the PSQ fills before the ORB overflows" is a
sizing premise — `PSQSize + ORBSize` vs the number of simultaneously-live
dispatch-ordered uops — that no constraint states); **`LOD-7`/`PAR-10`** (nobody
owns "the union of all sources" for R3's atomic prealloc, and `k ≤ LoadPorts` is
the premise of the no-cycle argument); **`MC-4`** (the four frontier symbols have
no stated equivalence rule, and RAW — R5's primary consumer — mentions
`st_addr_ready` zero times after the re-key).

## 5b. `[g-*]` inventory — is it honest?

**Yes, with one caveat.** 42 unique `g-` IDs are referenced across the 15 specs;
the consolidated register lists 40 open items / 37 unique IDs and every ID used
in a spec appears on the register (verified mechanically). The `[g-*]` discipline
is real: the gaps are genuine ADR-silent points, not invented mechanism. Three
caveats:
- the **two collisions** (`MC-3b`) mean the ID space resolves 2 of 37 IDs to two
  statements each;
- **one ID is used for something other than its register entry** — `g-5` is
  marked "CLOSED" in five files and "flagged, none stated" in the TB (`MC-7d`);
- `g-5-adjacent`, `g-19-carry` and `g-19c` are ad-hoc sub-IDs that the register
  does not list, so the "40 open / 37 g-IDs" count is not reproducible from the
  spec side.

## 6. Per-family verdicts and counts

Counts are `BLOCKER / HIGH / MEDIUM / LOW / EDITORIAL` per the ID inventory in each
report — the IDs, not the reports' prose summaries, are the ground truth, since
`03_load.md`'s and `04_vector.md`'s summaries each mis-tally one row against
their own tables.

| Family | Files | Verdict | B / H / M / L / E |
|---|---|---|---|
| **Block** | `LSQv2_Block_Spec.md` | Faithful; supersession honest; **two of its own §7 sweeps are unmeetable and stale**, and its §2 "one width home" table is missing the `RarIdxW`/`RawIdxW`/`ROBIdxW` rows other specs cite it for. Its authority role is otherwise well founded — every `Block §X` citation from the other 14 specs resolves to an existing section that says what the citer claims. | 0 / 0 / 3 / 3 / 1 |
| **S store** | PSQ, VSQ, StoreUnit | Faithful on G-1/G-2/G-3/G-9/G-10/G-13, R1-amended, R4's two-event split, §2a, the ORB liveness invariant. **The G-1 payload and the `[g-20]` composition are the two unhoused halves.** | 1 / 3 / 4 / 4 / 1 |
| **L load** | VLQ, LRQ, LoadUnit | Faithful on §6a/§12/§13/§14; the row-6b park is struck at five sites while row 5 stays live and scoped; the G-4 birth defect and the missed-`flushAfter` window are closed. **R3's two edges name a return for neither**, and the load side is where the G-12 carrier gap bites. | 1 / 4 / 6 / 3 / 2 |
| **V vector** | VectorLSQ, MergeBuffer | Faithful on §1/§2/§6a/§7/§8/§13-R6/G-2/G-11/G-12; supersession clean (0 live stale uses across the full retired-term sweep); the two hardest fixes (`entry_id` stale filter, `(rob_idx, entry_id)` arbitration) are correct and mutually consistent. **The whole-chunk count is EEW-independent, which breaks the cflow ≤ flow invariant.** | 0 / 2 / 5 / 4 / 2 |
| **P parent** | LSQParentCL, LQSupport, RAR, RAW, StoreSetCL, TestbenchInjection | Faithful on R2/R3/R4/G-3/G-4/G-5/G-7/G-10 with the ruled content; supersession nearly clean (17 retired terms, all strike-note-only, + 4 live residues). **G-12's carrier has no owner**, and the TB diverges from the LSQ on the epoch producer. | 1 / 4 / 8 / 4 / 3 |
| **Main agent** | cross-cutting + record layer | See `06_mainagent_crosscut.md`. 1 of its own findings (`MC-7`) was **retracted** after re-read — recorded in place, because "verified" must survive an adversarial re-read including the reviewer's own. | 0 / 4 / 7 / 1 / 1 |

## 7. What is genuinely solid (so it is not lost)

Recorded because three review waves have now confirmed it and it is the reason
the recommendation is "change the verification unit", not "redo the design":

- **ADR 0043's fidelity** — five independent reviewers, clause by clause, no
  missing/mis-homed/contradicted mechanism (the same result the five 2026-10-06
  closure reviews reached).
- The **13 struck mechanisms** have substantially zero live identifier residue;
  the survivors are semantics under surviving names (the two "parent unedited"
  notes), not identifiers.
- The **pre-own-reserve empty-forward-window proof**, the **ORB no-drain
  monotonicity invariant**, the **three-conjunct retire gate** (present and
  identical in five files), the **RAR lifetime story**, the
  **generation-side-backpressure no-cycle argument**, the **nine-site
  reader-guard** (identical list twice).
- **CRLF = 0 / bare CR = 0** on all 15 specs (re-verified); **0 dead relative
  `.md` links**; **every cross-spec `§N` citation resolves** but one
  (`VectorLSQ:205` cites "Block §1.2" for the `VLoadPorts` row — it is in
  **§2.3**; EDITORIAL, and introduced by the pass itself).
- The **`[g-*]` discipline**: 37 IDs, all genuine, none invented.
- **One of the main agent's own findings was wrong** and was retracted on
  re-read (`MC-7` — Block §2.1's `ElemDataW` row *does* specify G-2 in full,
  including the D-Cache width change and the 16 B beat field). Recorded as
  evidence that the "verified" bar was applied symmetrically.

## 8. Recommendation

1. **Fix the three BLOCKERs first** — they are unhoused producers, not design
   questions: home G-12's pending table in the parent (with the state row and
   the fire sites); give the G-1 deferred fire its age key (either widen the PSQ
   entry's `write_addr` slot with `rob_idx`, or re-key RAW's compare on
   `vsq_idx` for that site); close R3's return contract (name what
   `generation_alloc` returns and put the entry id on `enqueue`).
2. **Then the `[g-20]` carrier** (let the PSQ do the STA'd half, or add the
   missing VSQ link) — it is the one ruling whose applied form contradicts its
   own authority.
3. **Then one interlocking pass** for the HIGH/MEDIUM list, with the explicit
   rule: *when you edit file X, re-grep every file that cites X.* That single
   rule closes `MC-3`, `MC-1`, `STO-3`, `VEC-2`, `PAR-3`, `PAR-4` and `VEC-8` —
   the entire "sibling not revisited" class — and it is the class that has
   survived three waves.
4. **Change the verification unit** (this is the systemic fix). Four waves of
   file-scoped sweeps have produced four "clean" certifications and four
   retractions. The unit should be the **W-row / producer→consumer seam**, and
   the check should be mechanical: for every published/consumed name, assert a
   producer row exists and every field the consumer dereferences is in the
   producer's payload. `STO-1`, `LOD-2`, `PAR-1`, `LOD-4` and `LOD-7` are all
   found by that one assertion and all four survived every prose audit.
5. **Re-verify the record layer against the artifact before the next "closed"
   claim.** Specifically: `status.md`'s Current Focus (`MC-1`), the ADR/plan-set
   Status lines, the gap-ID space (`MC-3b`), and the six `[g-5]`/"none stated"
   contradiction (`MC-7d`). Delete the "consistent end-to-end" claim from
   `status.md` and the `f06637c911` message until items 1–2 land.
6. **Not** re-open any settled mechanism. No reviewer did; none should.
