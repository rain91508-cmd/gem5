# R5b Panel — Flag, Status and Reference Hygiene

Reviewer: short-scope panel (read-only on corpus).
Scope: stale open flags, self-attestations of closure, `§x.y` reference integrity, ADR 0043 §20 case-collision disambiguation.
Corpus: `Z:\home\cp\gem5\src\cpu\pyo3\docs\block_spec_cl\` (15 `LSQv2_*` + `LSQv2_Block_Spec.md` + `DTLBProbeCL_SubBlock_Spec.md`)
Plus: `Z:\home\cp\gem5\src\cpu\pyo3\docs\superpowers\o3_execute\adr\0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`
Cross-check baseline: `Z:\home\cp\gem5\src\cpu\pyo3\docs\reviews\response_2026-10-08-lsqv2-five-review-response.md`

Excluded (confirmed by other panels): VLQ `boundary_pos` producer gap; `execute_vec_store`'s missing `field_idx`/`chunk_idx`; `ls_insts_free`'s store-side scope; the TB's pre-G-10 re-arm rule.

Findings appended below as confirmed.

---

### R5b-F1 · ADR §20's own `G-1…G-22` batch re-collides with §14's `G-1…G-13`, falsifying the disambiguation bullet's standing rule
- **Severity:** F2
- **Where:** `src/cpu/pyo3/docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md:232` (the rule) vs `:3` (Status) and `:255`–`:287` (§20's own `§20 G-n` bullets)
- **Quote:** `:232` — "**Standing rule: `G-n` = the §14 closure-review batch; `g-n` = the `[g-*]` grill.**" · `:255` — "**§20 G-1 — a partially-allocated uop's cancel return is `+1` per freed entry PLUS the latched residual** (five-review round, BLK-2; amends §15 R1 and §20 M6(a))."
- **Defect:** The §20 bullet closes the *capital-vs-lowercase* collision (`G-13`/`g-13`, `G-10`/`g-10`, `G-1`/`g-1`) by declaring `G-n` to be "the §14 closure-review batch" — and the same §20 then introduces **21 new capital-`G` ids, `§20 G-1 … §20 G-22`** (measured: 23 bullet mentions), which collide head-on with §14's `G-1…G-13`. `G-3` is now either "the retire-fact carrier / `block_ref`-as-VSQ-id" (§14) or "`sta_done` clears at the admission edge" (§20); `G-9` is either "the ORB data-only credit" (§14) or "M5 is scoped to `translate_req`" (§20); `G-13` is either the struck `xhold` ruling (§14) or the `vl`/`vstart` granularity ruling (§20). ADR:232's own `Homes:` clause names only the collided pairs it fixed and does not route the pair it creates.
- **Why it matters:** The ADR is the authority layer every spec cites. A reader who meets a bare `G-n` in a register, or an implementer who drops the `§20` qualifier while transcribing, lands on the wrong ruling — and the two rulings in each collided pair are about different structures, so the wrong pick is not a wording error but a different mechanism. The document's own index (`:3`) does not list §20's `G`-batch at all, so there is no place a reader can discover the second batch exists.
- **Fix:** Either rename the five-review batch to a non-colliding prefix (e.g. `F-n`, or `§20.F-n`), or amend ADR:232's standing rule to "`§14 G-n` = the closure-review batch; `§20 G-n` = the five-review batch; `g-n` = the `[g-*]` grill" and require the section prefix on every `G-n` occurrence in both the ADR and the spec registers. Then re-derive ADR:232's `Homes:` list, which currently routes only `G-13/g-13` and `G-10/g-10`.

---

### R5b-F2 · The phantom `LRQ §3.10` citation survives at the ADR's own named home for the ruling that declared it phantom
- **Severity:** F2
- **Where:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md:586` (Homes) · phantom target `LSQv2_LoadQueueReplay_SubBlock_Spec.md` (§3 runs 104–172, ending at §3.8) · the ruling `0043-…md:263` (§20 G-10)
- **Quote:** Block `:586` — "Homes: LRQ §3.6/§3.10, LoadUnit §3.10, LSQParentCL §1.2a/§2/§3.4/§8, Block §3.6/§6.7; ADR §14 G-7 (amended in part…)." · ADR `:263` — "Homes: **LRQ §3.6 (the re-arm rule — both paragraphs; LRQ's §3.x ends at §3.8, so the former "§3.10" citation was phantom)**, LoadUnit §3.10, … Block §6.7 / §7 (test_tlbi.py gains the no-outstanding-walk case)…"
- **Defect:** ADR §20 G-10 identifies `LRQ §3.10` as a phantom reference (the LRQ spec's §3.x ends at §3.8) and its `Homes:` clause names **Block §6.7 / §7** as a home for the correction. Block:586 sits in §7 and is that home — and its `Homes:` line still carries `LRQ §3.10`. The correction landed in the ADR's own sentence but not in the file the sentence routes to.
- **Why it matters:** A dangling section reference at a ruling's named home is exactly the "Homes: clause naming a section that does not carry the mechanism" class: the implementer follows `§3.10`, finds nothing, and cannot tell whether a section was dropped in a later wave or the citation is wrong. The correct target (§3.6) is printed right next to it, so the fix is a one-token edit — which is why it is a hygiene defect rather than a blocker.
- **Fix:** Change `LRQ §3.6/§3.10` → `LRQ §3.6 (both paragraphs)` at Block:586, and grep the whole corpus for `§3.10` to confirm no other file inherited it.

---

### R5b-F3 · The ADR Status line is stale: §20's 22 five-review rulings are unlisted and the grill reads as still open
- **Severity:** F2
- **Where:** `0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md:3`
- **Quote:** "## Status: Accepted — the LSQv2 ruling record, **9 sections**: **§1–§11** … · **G-1…G-13 + amendments** (§14) · **R1–R5** (§15) · **the `[g-*]` grill, all 36 open flags** (§16–§17) · **the three closing architect rulings** (§18) · **the two final rulings** (§19) · **the 2026-10-07 six-review grill — eight rulings + two authority reconciliations** (§20)."
- **Defect:** Two staleness defects in one line. (a) §20 now additionally carries the **2026-10-08 five-review grill** — `M1…M6` plus `§20 G-1 … G-22` — which the Status line does not mention at all; a reader of the ADR's index has no way to know the five-review rulings exist or where they live. (b) "the `[g-*]` grill, **all 36 open flags**" presents §16–§17 as an open queue with no record that the grill ruled and closed every one (ADR:217 records the closure). ADR:232 also claims the Status line's flag-count arithmetic was "corrected in place"; that specific sentence (`55 flags (36 open / 15 closed / 3 double-booked)`, `36+15+3 = 54`) is gone, but no replacement count was written.
- **Why it matters:** The Status line is the entry point for "what has been ruled and what is still open". As written it misroutes in both directions: it hides 21+ live rulings and it advertises a 36-item open queue that no longer exists. That is the same misrouting class as a stale `STILL OPEN` marker, one level up.
- **Fix:** Rewrite the §20 clause to "the 2026-10-07 six-review grill (eight rulings + two authority reconciliations) **and** the 2026-10-08 five-review grill (`M1…M6`, `G-1…G-22`)", change "all 36 open flags" to "the `[g-*]` grill — 36 flags, all ruled and closed by §16–§18", and restate the flag census with arithmetic that adds up.

---

### R5b-F4 · One surviving open flag in the corpus, honestly routed, but its target register is still stale — and it falsifies the ADR's blanket audit claim
- **Severity:** C1
- **Where:** `block_spec_cl/LSQv2_StoreSetCL_SubBlock_Spec.md:238` (§8, item 4) · contradicted claim `0043-…md:217`
- **Quote:** StoreSetCL `:238` — "**The consolidated gap register still lists `g-22`/`g-P7`/`g-P5`/`g-dealloc-source`/`S1a`-class ids as open.** ADR §17 closes them and §16 closes `g-P5`; that register is a `reviews/` file (read-only here) — recorded for its next pass." · ADR `:217` — "…an audit now finds no §8 register presenting a ruled flag as open."
- **Defect:** This is the only open-status entry left in the 17-file corpus, and it is *correctly* routed (it names the register, names the rulings that closed the ids, and marks itself as the next pass's work, with an "Applied here:" continuation). The defect is the pair: the flag's target has not been swept, and the ADR's blanket audit sentence asserts no §8 register anywhere presents a ruled flag as open. One of the two must be false.
- **Why it matters:** Routed-but-unswept cross-boundary flags are how the "§8 register says OPEN while the body says RULED" class survives a wave (ADR:289 names it as the recurrence mechanism). The cheap half of the fix is to narrow the ADR's claim so it stops over-promising; the real half is to run the register pass.
- **Fix:** Run the register pass on the `reviews/` consolidated gap register and tombstone `g-22`/`g-P7`/`g-P5`/`g-dealloc-source`/`S1a`; then re-scope ADR:217's sentence to "no **in-set** §8 register presents a ruled flag as open" so the claim is true of what was audited.

---

## Verified clean (negative results, so the panel does not re-spend calls)

- **Stale open flags (Check 1):** zero hits across all 17 corpus files for `STILL OPEN`, `OUT OF SCOPE`, `TODO`, `FIXME`, `XXX`, `unresolved`, `needs a ruling`, `needs-architect`, `no genuine open`, `OPEN QUESTION`. The only `blocker` hits (`PhysicalStoreQueue:171/:263/:306`) are the CBO `cbo_blocked` predicate and "the closure review's #1 blocker" — both historical, neither an open flag. `TBD` survives 3×, all inside tombstones recording a *closed* `TBD` (`Block:137` MaxThreads S1a, `LSQParentCL:197` NSQSize `g-3`, `StoreSetCL:225` `g-9`). `open item` appears 9×, all in phrases asserting *no* open item.
- **`UnalignQueue` false attestations:** the three `grep UnalignQueue ≈ 0` claims the response doc flagged (`Block:573`, `StoreUnit:241`, `MergeBuffer:217`) are gone. `Block:727`'s remaining "…= 0" sentence is a tombstone restating the struck claim. ADR:289's "the in-spec `grep = 0 / verified` attestations are **deleted rather than re-certified**" **holds**.
- **ADR:217's "closed at the ADR level" attestation:** **holds** for the spec set — no §8 register presents a ruled flag as open; the sampled registers (Block §8, PSQ §8, RAW §8, StoreSetCL §8, VSQ §8, MB §8, VectorLSQ §8) carry tombstones with the resolving ruling named. Only the cross-boundary residue of F4 qualifies it.
- **ADR:217's bracketed self-correction** ("this sentence was true of the ADR but FALSE of the spec text at `eabc1d9e62`") is a correct, load-bearing qualification — not a stale attestation.
- **`Block:71` I8:** the response doc's "Pass = zero dangling test paths … while 0 `LSQv2_*` dirs exist" is **fixed**. The invariant now states its own unmet status ("STATUS: PENDING F-56 — this invariant is a REQUIREMENT, not a met gate… the pass condition cannot be satisfied today and must not be read as satisfied"). Verified: 0 `pymtl3/o3-block-tests/LSQv2_*` directories exist on disk, matching the stated status.
- **`Homes:` reference sampling (Check 3):** verified existing and mechanism-carrying — `PSQ §1.1` (CalleeIfcCL), `PSQ §3.1` (STA `write_addr`), `PSQ §3.7` (mutator 4), `PSQ §3.8` (frontiers), `PSQ §3.9` (TLBI/Nack), `StoreUnit §3.1a` (Vector-STA cflow computation), `LoadUnit §3.10` (TLBI), `RAR §3.3` (entry freeing), `RAW §1.4`, `VSQ §3.3b`, `StoreSetCL §7.1`, `VectorLSQ §3.3`, `Parent §1.2a`/`§1.2b`/`§3.2`/`§3.4`/`§3.6`/`§3.7`, `Block §3.6` (free internal interfaces)/`§6.7` (TLBI flow). M1's phantom `PSQ §3.1a` home and G-9/M5's phantom `Block §2.3` home are **gone** from the ADR's Homes clauses.
- **`StoreSetCL §5` homes** (cited by §20 G-1's and others' `Homes:`): **not** a defect — StoreSetCL:167 does carry the credit-path boundary ("This spec is on NO credit path — `nsLsElem` is cited here, never restated") inside §5, so these are legitimate *not-a-dependent* homes per ADR:289's gate (iii). Checked specifically to avoid a false positive.
- **StoreSetCL §8's own five-flag closure claim** ("this spec carried five `[g-*]` flags (`g-22`, `g-P5`, `g-dealloc-source`, `g-P7`, `g-9`); the grill CLOSED four, and the fifth (`g-9`) was NOT ruled by the grill — the architect ruled it immediately afterwards at ADR §18"): **verified true** — `g-dealloc-source` and `g-P5` are both in ADR §16 (`:180`), `g-P5` also at `:149`, and all five carry `CLOSED` tombstones naming their ruling.
- **Case-collision ids at the spec layer (Check 4):** the §14-vs-grill disambiguation **did** land and no spec uses the ambiguous bare form where it matters. Verified: lowercase `g-10` for `barrier_processed`'s setter (Block:558, VSQ:39/:200/:315, Parent:275, TestbenchInjection:93) and `g-13` for the VSQ head walk (Block:686, VSQ:137/:302/:316, StoreUnit:298, Parent:295); uppercase `G-13` for §14's `xhold` ruling, always marked SUPERSEDED (§15 R4) — VSQ:273, PSQ:337, StoreUnit:274/:104, Block:763; uppercase `G-10` for §14's cancel-return carrier, always marked SUPERSEDED (§15 R1) — VSQ:38/:149/:273, PSQ:337/:385, Parent:281; `G-4` is qualified on both sides — "ADR 0043 §14 G-4 (RAR owns the registration LIFETIME)" (LoadQueueRAR:20) vs "ADR §20 G-4" (Block:615, Parent:119/:125/:140/:141). The residual defect is the *new* §14-vs-§20 capital collision of R5b-F1, not a bare-form slip.

---

### Severity tally
| Severity | Count | Ids |
|---|---|---|
| **F1** | **0** | — |
| **F2** | **3** | R5b-F1, R5b-F2, R5b-F3 |
| **C1** | **1** | R5b-F4 |

No finding in this panel blocks implementation outright; the three F2s are all in the authority/register layer (id-system collision, a dangling cross-reference at a ruling's named home, and a stale Status index) and the one C1 is a routed-but-unswept cross-boundary flag. Nothing here re-reports the four excluded items.

**Ids:** R5b-F1, R5b-F2, R5b-F3, R5b-F4
