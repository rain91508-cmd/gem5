# A9a — Self-containment and hygiene across the 15 `LSQv2_*` specs

**Scope reviewed.** The 15 `docs/block_spec_cl/LSQv2_*.md` at `HEAD=27a31556db`. Mechanical, checkable
properties only: skeleton/structure census, LF-only, table well-formedness, referenced-artifact
existence (test paths, impl paths, v1 spec artifacts, CONTEXT terms, cross-spec §citations),
single-source-of-constants hygiene, self-attestation audit, `§8` ownership, `§5` completeness.
Clarity and reader-level coherence are A9b's; ADR-to-spec fidelity is the other reviewers'.

**Method.** `grep -n` / `awk` windows / a Python pass that counts *unescaped* pipes (the files escape
`\|` inside table cells). Every claim below was re-measured this session; nothing is taken from
`status.md` or the prior review reports. No file was read whole; `LSQv2_Block_Spec.md` (285 KB) was
read in `sed -n 'N,Mp'` windows.

---

## 1. Per-file table

| # | file | §0–§9 complete/ordered | §4 Timing | LF-only | tables OK | worst hygiene problem |
|---|---|---|---|---|---|---|
| 1 | `LSQv2_Block_Spec.md` | ✓ 0–9 | ✓ | ✓ | ✓ | 4 self-attestations false/over-stated (§4 below); `ls_insts[]` open depth never registered as an owned open item |
| 2 | `LSQv2_LSQParentCL_SubBlock_Spec.md` | ✓ 0–8 | ✓ | ✓ | ✓ | `g-7`'s named test obligation (`test_backward_bus_sq.py`) retracted, replacement row lacks the boundary assert |
| 3 | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | ✓ 0–8 | ✓ | ✓ | ✓ | `[ring-distance-sizing]` = unowned architect item; two un-registered constant restatements |
| 4 | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` | ✓ 0–8 | ✓ | ✓ | ✓ | clean (only restates `VLQSize`, cited) |
| 5 | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | ✓ 0–8 | ✓ | ✓ | ✓ | clean on my axes |
| 6 | `LSQv2_LoadQueueReplay_SubBlock_Spec.md` | ✓ 0–8 | ✓ | ✓ | ✓ | clean; its `g-11` attestation is *true* and explicitly handles the self-falsifying-literal trap |
| 7 | `LSQv2_LoadQueueRAW_SubBlock_Spec.md` | ✓ 0–8 | ✓ | ✓ | ✓ | clean |
| 8 | `LSQv2_LoadQueueRAR_SubBlock_Spec.md` | ✓ 0–8 | ✓ | ✓ | ✓ | clean |
| 9 | `LSQv2_LoadUnit_SubBlock_Spec.md` | ✓ 0–8 | ✓ | ✓ | ✓ | `§5` states an accepted correctness hole (park-window RAR staleness) rather than a simplification |
| 10 | `LSQv2_StoreUnit_SubBlock_Spec.md` | ✓ 0–8 | ✓ | ✓ | ✓ | clean |
| 11 | `LSQv2_MergeBuffer_SubBlock_Spec.md` | ✓ 0–8 | ✓ | ✓ | ✓ | one *unsatisfiable* grep claim (§8 #7) + one false file-partition claim (#6) |
| 12 | `LSQv2_VectorLSQ_SubBlock_Spec.md` | ✓ 0–8 | ✓ | ✓ | ✓ | one dead link target (`…_Spec.md:74–75`) |
| 13 | `LSQv2_StoreSetCL_SubBlock_Spec.md` | ✓ 0–8 | ✓ | ✓ | ✓ | `§8` "Flagged to the coordinator … NOT edited here" residual; two local constant restatements |
| 14 | `LSQv2_LQSupport_SubBlock_Spec.md` | ✓ 0–8 | ✓ | ✓ | ✓ | clean |
| 15 | `LSQv2_TestbenchInjection_Spec.md` | ✓ 0–8, custom map | ✓ | ✓ | ✓ | one unsatisfiable grep claim; `ARCHITECT ITEM` (interrupt source class) has no owner |

**Claim tests (independent):**

- **"15/15 LF-only"** (`status.md:22`, and `Block §7:599` "Hygiene: CRLF = 0 on every file") —
  **TRUE.** `grep -c $'\r'` = 0 and `file` = ASCII/UTF-8 text on all 15. (`Block:599` is not a
  falsifiable numeric attestation; no `CRLF = <n>` count appears anywhere.)
- **"0 malformed tables"** (`status.md:22`) — **TRUE, once escapes are accounted for.** A naive
  pipe-count gives 3 hits (`LSQParentCL:66`, `LSQParentCL:250`, `VSQ:40`); all three are `\|`
  escapes *inside* cells (`payload=rob_idx+sre_id`, `is_frag1=0 ⇒ ('i0s0f0','i0s0f1')`, etc.).
  Escape-aware count: **0 malformed rows across all 15 files.**
- **"15/15 §0–§9 skeletons verified correct"** (`status.md:22`) — **misleading as written.** All 15
  files carry §0–§8 in order, and `LSQv2_Block_Spec.md` carries §0–§9. But 14 of the 15 files have
  **no §9 at all**; the claim is only true if it means "the §0–§9 *scheme*" (Block §0–§9, sub-blocks
  §0–§8). No heading is missing, duplicated or out of order in any file. → S3 phrasing.
- **"15/15 §0–§9" vs the plan-set** — `2026-10-02-plan-set-lsq-v2-spec-set.md:63-79` mandates
  `§0–§8` for `_SubBlock_Spec`/`_Injection_Spec`, so the files are correct and `status.md` is the
  loose one.
- **`:146` "which is why the files are correct and status.md is the loose one"** — the plan-set text
  at `:60-80` confirms §0–§8 for sub-blocks and an extended structure for Block.

---

## 2. S1 findings

### S1-1 — A nonexistent test file is mandated by an invariant, and the retraction leaves the obligation unstated
- **Where:** every `_SubBlock_Spec` `§6` heading (`LSQv2_LoadQueueRAR_SubBlock_Spec.md:144` etc.) and
  `LSQv2_Block_Spec.md:71` (I8's check).
- **What the text says:** I8's check: *"the named-path set is a subset of the on-disk test set — every
  `test_*.py` a sub-block §6 row or this file's §7 names exists at that exact path"*; `Pass = zero
  dangling test paths`.
- **Measured:** `pymtl3/o3-block-tests/` contains **zero** `LSQv2_*` directories and **no** LSQv2 test
  file; of the **179** distinct `test_*.py` names mandated by the 15 `§6` sections (plus
  `pymtl3/o3-block-tests/Testbench/conftest.py`, which does exist), **179 do not exist at the named
  path**. `Block §7:599` even asserts the hygiene that the invariant depends on.
- **Consequence:** the spec's own acceptance test, run mechanically, fails for every sub-block; a
  reader following "every file in `o3-block-tests/LSQv2_<Block>/` is named by an obligation row"
  finds no directory.
- **Mitigation present (partial, and it is the reason this is not a flat contradiction):**
  `Block:432` marks `[MC-17 / g-testplan]` as **DEFERRED by RULING** — *"the hard home is the §6 row,
  which is normative; the `docs/block_testplan/` file is the deferred artifact"*. That rule is
  self-consistent — *if* the §6 row is the home, then "red tests exist before code" is a
  TDD-timeline obligation, not a current-state fact. But neither `Block:71` nor any `§6` heading
  says so, and neither does the deferred-status text qualify I8.
- **Suggested fix:** one clause in `Block:71`'s check — "the named-path set is a subset of the
  on-disk test set **at the row's batch**, not at HEAD; at HEAD the set is empty by the `g-testplan`
  deferral (`§4`'s note)".

### S1-2 — `LSQv2_StoreUnit_SubBlock_Spec.md` §7 cites a v1 section that does not exist
- **Where:** `LSQv2_StoreUnit_SubBlock_Spec.md:7`.
- **What the text says:** *"**v1 reference:** `SQStoreCL_SubBlock_Spec.md` §3.2 (the execute path this
  replaces); `LSQ_Block_Spec.md` §1.2/§3.9"*.
- **Measured:** `SQStoreCL_SubBlock_Spec.md`'s headings are §1.1–§1.13, §2, §3.1–**§3.11**; §3.2 is
  `set_phys_addr(idx, phys_addr, fault, is_frag1)`, not the execute path (that is §3.4
  `store_execute`). `LSQv2_StoreUnit_SubBlock_Spec.md:248` states the correct target — *"Replaces
  `SQStoreCL_SubBlock_Spec.md` §3.2's execute path"* — carrying the same error into the body.
- **Consequence:** an implementer tracing the v1 execute path to §3.2 lands on the DTLB-completion
  bullet and mis-attributes the replaced mechanism; a delta row citing a nonexistent target is
  exactly the class the brief calls out.
- **Suggested fix:** `SQStoreCL §3.4` (execute) in both places, keeping §3.2 only where the
  `set_phys_addr` retirement is what is meant.

### S1-3 — ADR §19 `g-7`'s named test obligation was retracted; the replacement row does not carry the boundary assert
- **Where:** `LSQv2_LSQParentCL_SubBlock_Spec.md:258` (retraction) vs `:245` (the row it points at).
- **What the text says:** parent §8 `g-7`: *"the originally-cited `test_backward_bus_sq.py` does not
  exist — no such file was ever declared. The obligation belongs on the parent's existing
  `test_status_aggregation.py` row … the boundary assertion `publish == 0 ⟺ rdy() refuses a scalar
  store` is **added to that row**"*.
- **Measured:** `test_status_aggregation.py`'s row at `:245` (2303 chars) contains **no** `rdy()`,
  no `publish == 0`, no `refuses` and no `scalar store` boundary text; set-wide,
  `publish == 0|refuses` occurs nowhere except `:258`'s own retraction. The ADR (`ADR 0043:211`)
  still claims the assertion.
- **Consequence:** the backward bus's *only* falsifiable contract (`== 0 ⟺ the parent's `rdy()`
  refuses one more scalar store`) has no test obligation anywhere in the set — the claim moved and
  the assert did not.
- **Suggested fix:** either add the clause to `:245`'s row or strike the sentence at `:258`.

*(No S1 of the "false attestation with load-bearing effect" class was found: every attestation I
tested that is false is a record-hygiene claim, not a claim a `§3` rule depends on — see §4. Note
that `Block:71`'s I8 and `Block:599`'s `CRLF = 0` **are** load-bearing and **are** true.)*

---

## 3. S2 findings

### S2-1 — `[ring-distance-sizing]` is open, addressed to the architect, and owned by nobody
- **Where:** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:319`; mirrored at `LSQv2_Block_Spec.md:82` (I19).
- **What the text says:** *"**PARTLY CLOSED; the residual is an ARCHITECT ITEM** … **What remains
  open, and is the architect's:** … The ruling owed is the sizing proof (or the **generation tag on
  `sq_snap`**…)"*.
- **Consequence:** the plan-set (`2026-10-02-plan-set-lsq-v2-spec-set.md:79`) requires §8 be empty
  *or every item carry an owner and a blocking batch*. This item is neither: no owner, no batch, no
  parent-file registration (`Block §9`'s §15/§16/§17/§18/§20 ruling tables do not list it).
- **Suggested fix:** an explicit owner row (architect) and a batch, or close it.

### S2-2 — `ls_insts[]`'s depth is an open parameterization item that is not registered as one
- **Where:** `LSQv2_Block_Spec.md:177`, `:195`, `:225`, `:238`.
- **What the text says:** *"bounded by the in-flight vector-instruction count; **the exact value is an
  open parameterization item**"*; *"ADR §20 states the bound and fixes no constant"*.
- **Consequence:** four live normative rows tell an implementer a sizing number is undefined, but
  `Block §9` has no entry for it and no sub-block `§8` lists it — so nothing in the set records the
  decision as owed, and the `§2.2`/`§2.4` tables have two cells that read `(open — see §2.2)`,
  which is not a size. For any test that must instantiate the config, the number is unbuildable.
- **Suggested fix:** register it in `Block §9` with an owner/derivation source (the ROB's in-flight
  vector-instruction window).

### S2-3 — An "accepted" correctness hole is stated in `§5`, presented as a simplification
- **Where:** `LSQv2_LoadUnit_SubBlock_Spec.md` §5, item *"Park-window RAR staleness (accepted,
  recorded)"*.
- **What the text says:** *"the RAR violation query runs at the first s2; a release+younger-load
  sequence landing entirely inside a park window is not re-queried … Fallback: re-query on park
  exit."*
- **Consequence:** a load whose older store gets released *inside* the D-cache wait park never sees
  `rar_flush_after` — a violated same-address ordering not detected. A reader building from `§3.5`
  alone gets the conservative behaviour the fallback names; a reader building from `§5` gets the
  hole. §5 is the wrong home for it: this is a `§3` rule's scope statement, not an out-of-scope
  simplification, and no `§4`/`§3` row names it.
- **Note (positive):** `RAR §3.3` scopes the entry to `deq_not_block` (`LoadQueueRAR:96-105`), so the
  registration *is* alive to be re-queried — the fallback is buildable. The defect is placement, not
  mechanism.
- **Suggested fix:** move it into LoadUnit `§3.4`'s decision table as a stated row (or make the
  fallback the rule).

### S2-4 — Attestations that are unsatisfiable as written
- **Where:** `LSQv2_MergeBuffer_SubBlock_Spec.md:231` (`§8` #7); `LSQv2_TestbenchInjection_Spec.md:23`
  and `:168`.
- **What the text says:** MB: *"`grep -in 'unalign|uq_|uq\b'` over the whole file returns zero hits …
  the only `unalign` occurrences are ADR §7's vector-unaligned raise"* — self-refuting in one
  sentence (the pattern `unalign` *is* in that sentence), and `grep -inE` measures **5** hits /
  **3** `unalign` lines (10, 24, 173). TB: *"`grep -n 'UnalignQueue\|uq_pending\|xhold'` returns
  **deletion notes only**"* — that same sentence + line 20 + line 128 are non-deletion live text, so
  the claim is unsatisfiable by construction.
- **Consequence:** a reader cannot verify either claim, which is the stated reason the class matters
  (it removes trust in the file's other claims).
- **Suggested fix:** restate both as semantic assertions ("no injection model, no state field, no
  port"), the form `Block §7:596` already mandates.

### S2-5 — A false "landed here / not here" file-partition claim
- **Where:** `LSQv2_MergeBuffer_SubBlock_Spec.md` `§8` #6; `MergeBuffer §1.1` row 5.
- **What the text says:** *"VectorLSQ §1.2's `alloc_slot` payload row — **this file's sender, not
  listing `seqnum`** — has since LANDED: that row now carries `seqnum`"*.
- **Measured:** `VectorLSQ §1.2`'s row 5 *does* carry `seqnum` — but that row declares VectorLSQ as
  the **caller** (`| MergeBuffer `alloc_slot` | MergeBuffer (MergeBuffer §1.1) |`), i.e. the
  **receiver**-side declaration of this file's port, not "this file's sender". MergeBuffer's own
  sender row is `MergeBuffer §1.1` row 5 (`| alloc_slot | VectorLSQ (VectorLSQ §1.2) | … seqnum … |`),
  which **also already carries `seqnum`**.
- **Consequence:** wrong column in the producer/consumer seam, with an ironic twist — both rows are
  correct today, so the "residual" the item closes was already closed at both ends; only the
  attribution is wrong. A reader following "my sender" is sent to the receiver's row.

### S2-6 — `§8` "Flagged to the coordinator/register pass — NOT edited here" is a live debt list
- **Where:** `LSQv2_StoreSetCL_SubBlock_Spec.md:229-233` (four numbered items).
- **Measured:** items 1–3 are struck/RESOLVED. Item **4** is live and unowned: *"The consolidated gap
  register still lists `g-22`/`g-P7`/`g-P5`/`g-dealloc-source`/`S1a`-class ids as open … recorded for
  its next pass"*.
- **Consequence:** a `§8` that is not empty and not an owned open item — it is a to-do addressed to
  a file outside the set. Per the plan-set rule it needs an owner and a batch; it has neither, and it
  names a `reviews/` file as its target.

### S2-7 — `§8` "architect item" with no owner (harness)
- **Where:** `LSQv2_TestbenchInjection_Spec.md:106` (`ARCHITECT ITEM` — the redirect source class /
  `ic_squash` payload widening).
- **Measured:** no owner, no batch; not registered in `Block §9`. The same class as S2-1.

---

## 4. Attestation audit

| # | claim (abbrev.) | file:line | verdict |
|---|---|---|---|
| T1 | MB: `grep -in 'unalign\|uq_\|uq\b'` returns zero hits; only `unalign` is ADR §7's raise | `LSQv2_MergeBuffer_SubBlock_Spec.md:231` | **false + unachievable** (measurement gives 5 hits / 3 lines: 10, 24, 173; the sentence itself matches each of the 3 alternations) |
| T2 | TBInj: `grep -n 'UnalignQueue\|uq_pending\|xhold'` returns deletion notes only | `LSQv2_TestbenchInjection_Spec.md:23`, `:168` | **unachievable** (line 20 = live ADR-carried text; line 23/168 = the asserting sentence; line 128 = a live obligation; only 155/173 are genuinely deletion notes) |
| T3 | Replay: `g-11` — no live occurrence of `sc_released`/`non_spec_release`, no load-side consumer | `LSQv2_LoadQueueReplay_SubBlock_Spec.md:247` | **true** — and stated over "live normative use, not token absence", with the self-falsifying-literal trap named. The only 2 token hits are the note itself + §8's unrelated `g-L11` tombstone |
| T4 | PSQ §8 `g-P10`: "`grep stale_epoch` in the PSQ = **0**" | `LSQv2_LSQParentCL_SubBlock_Spec.md:275` | **true** — `grep -c stale_epoch` on the PSQ = 0 |
| T5 | Block: `hasException` is the set's only camel-case occurrence; siblings use `has_exception`; "**PSQ 26, this file 19, StoreUnit 11, parent 8, VSQ 7, RAW 3, TB 2, LRQ 1, LoadUnit 1 = 78**" | `LSQv2_Block_Spec.md:693` | **false on every leg of the breakdown.** Real (whole-file token counts): PSQ **26**, Block **20** (claimed 19), StoreUnit **11**, parent **8**, VSQ **10** (claimed 7), RAW **3**, TB **2**, LRQ **1**, LoadUnit **1** — total **82**, not 78 (80 excluding the asserting line). The *thesis* (only camel-case occurrence is that line) is **true** |
| T6 | Block: `LqIdxW` = "8 occurrences on 6 lines in 3 files"; `"bank map"` = "54 occurrences on 47 lines across nine files (LoadUnit 16, Block 11, MergeBuffer 8, TB 6, PSQ 5, StoreUnit 3, VectorLSQ 3, parent 1, LRQ 1)" | `LSQv2_Block_Spec.md:696` | **true** — both totals and all nine per-file splits reproduce exactly; 6 lines is right counting per-file line counts, 4 is right within `Block` alone |
| T7 | Block: third `st_addr_ready` spelling "struck in every file (7 tokens on 5 lines in 2 files)"; "zero live normative uses" | `LSQv2_Block_Spec.md:696` | **true** — `st_addr_ready_ptr` = 7 tokens / 5 lines / 2 files (`StoreSetCL` 6/4, `Block` 1/1); all are strike notes or rejection assertions |
| T8 | Block §7 (c): "every `XIdxW` symbol used anywhere resolves to a row in §2"; "the set of *declared* `IdxW` symbols equals the set of *used* ones"; "zero live local `XIdxW = ceil(log2(…))` definitions stand set-wide"; "the table now carries **13 rows**"; "**9** `IdxW(...)`-formula rows" | `LSQv2_Block_Spec.md:592` | **false (over-claim).** `SsIdxW` is a token used set-wide (`Block:129`) with **no** §2 row; `LqIdxW` is a used (non-normative) spelling with no row the table declares. The §2 width table has **13** rows of which **8** are `IdxW(...)`/derived-formula rows (`LQIdxW, SQIdxW, VsIdxW, PsIdxW, OrbIdxW, RarIdxW, RawIdxW, TidW`) plus `SSIDW` derived plus `ROBIdxW`, `SSID`, `MaxThreads` declaration-only — the module counts and the literal do not match. The *no-free-standing-definition* half **is** true |
| T9 | TBInj: "(this file was the last hold-out)" on `g-5`; "every UnalignQueue obligation replaced" | `LSQv2_TestbenchInjection_Spec.md:168` | **partly false** — line 155's test row still reads *"replaces the deleted UnalignQueue low-then-high obligation; no UQ sequencing is observable"*, i.e. the UQ is still named in a live obligation row (the ADR asked for the obligation to be *replaced by the two-cflow observation*) |
| T10 | TBInj: "`grep G-1\|G-3\|G-12` in this file was **0** before it" | `LSQv2_TestbenchInjection_Spec.md:168` | **unachievable as a present-tense check** (the line itself now contains `G-1`, `G-3`, `G-12`); as a historical statement it is unfalsifiable |
| T11 | Set: `mdp_wakeup`'s payload field is `vsq_ids` "both consumers now carry it" | `LSQv2_StoreSetCL_SubBlock_Spec.md:231`; `LoadQueueReplay:46`; `LSQParentCL:69` | **true** — both consumers read `vsq_ids`; the three `sq_idxs` hits are the strike text itself |
| T12 | Set: `mark_store_addr_ready` has no `ssid`/`storeSetHit` args ("there are no such arguments") | `LSQv2_StoreSetCL_SubBlock_Spec.md:232` | **true** — every live occurrence set-wide is `mark_store_addr_ready(vsq_id)` (9) |
| T13 | StoreSetCL: parent row 8b "reads `[g-P7] CLOSED` … no trace of the stale 'names the pair' wording remains" | `LSQv2_StoreSetCL_SubBlock_Spec.md:230` | **true** — `grep -c 'names the pair'` on the parent = 0 |
| T14 | Replay `§8`: "`test_rar_lifetime.py` case (c) asserts the deletion" of `rar_reg` | `LSQv2_LoadQueueReplay_SubBlock_Spec.md:249` | **true** — RAR §6's `test_rar_lifetime.py` row does name case (c) |
| T15 | Block §7 (d)/(e): "each of the five frontiers is referred to by one canonical symbol" | `LSQv2_Block_Spec.md:593` | **true in normative text** — all five spellings live; the `*_frontier` pointer forms are the declared second form |

**Verdict counts:** true 9 · false 4 (T1, T5, T8, T9-partial) · unachievable 2 (T2, T10).
**No attestation was found whose falsity is load-bearing for a `§3` rule** — the false ones are all
record-hygiene. The two load-bearing attestations (`Block:71` I8, `Block:599` CRLF) are true.

---

## 5. Artifact-existence table

| cited artifact | exists? | citation site(s) |
|---|---|---|
| `pymtl3/o3-block-tests/LSQv2_<Block>/` (**13 distinct** dirs named by the `§6` headings) + `LSQv2_TestbenchInjection/` (2 sites in TBInj) | **NO** (0 dirs on disk) | the 13 `§6` headings, e.g. `LoadQueueRAR:144`, `LSQParentCL:236`, `PSQ:275`; `TestbenchInjection:6,148` |
| the 179 distinct `test_*.py` names in `§6` | **NO** (179/179 absent) | every `§6` row of all 14 sub-block/injection files; `Block §7`'s 7 obligation rows |
| `pymtl3/o3-block-tests/Testbench/conftest.py:209-219` | **YES** (file 221 lines; 209–219 = the monkey-patched memory-caller region) | `TestbenchInjection:168` |
| `pymtl3/o3/lsq_v2/` and its 13 `*_cl.py` | **NO** (dir absent) | `Block:8,430`; each sub-block's `> **Implementation:**` line (e.g. `LoadUnit:8`, `PSQ:8`, `VSQ:8`) |
| `pymtl3/o3/params.py` | YES | `Block:133` (`P.MaxThreads`) |
| `pymtl3/pl2_cache.py`, `pymtl3/o3/store_set_cl.py`, `…/lsq_parent_cl.py`, `…/lq_core_cl.py`, `…/sq_store_cl.py` | YES (all present; the v1 trio is still on disk, pending cutover per `Block:615`) | `Block:615`, `Block:430` |
| `src/cpu/o3/BaseO3CPU.py` (cited bare as `BaseO3CPU.py`) | YES (path as cited is *relative-ambiguous* but the file exists) | XS-provenance notes |
| `LSQ_Block_Spec.md` (v1) — cited as replaced/deleted | **EXISTS on disk** (`Block:607` says **deleted**) | `Block:10,607`; §7 rows in RAR/LRQ/VLQ/StoreUnit/parent |
| `LQCoreCL_SubBlock_Spec.md` — cited as split | exists; `Block:608` says **deleted** — split is recorded with the replacements named (+ VLQ/RAR/RAW/LRQ/LoadUnit/LQSupport) | `Block:608`; `VLQ:185-187` |
| `SQStoreCL_SubBlock_Spec.md` — cited as split | exists; `Block:609` says **deleted**; replacements named | `Block:609`; `PSQ:292`; `StoreUnit:7,248`; `VSQ:252` |
| `SQStoreCL_SubBlock_Spec.md` **§3.2** (cited as "the execute path") | **§3.2 = `set_phys_addr`; the execute path is §3.4** | `StoreUnit:7`, `StoreUnit:248` → **S1-2** |
| `LSQ_Block_Spec.md §1.2/§1.3/§1.7/§3.9/§3.10` | all exist (§1.2 IQ issue = the LR/AMO pair; §3.9 SC/AMO; §3.10 strictly-ordered) | `StoreUnit:7`; `VLQ:186,187`; `RAR:166` |
| `LQCoreCL §2` (replaced) | exists | `LRQ:227` |
| `CONTEXT.md` term references | **none in the set** — no spec cites `CONTEXT.md` or any of its term names. `grep` for `CONTEXT` over all 15 = 0. So no dangling term citation exists (the class the brief names is **vacuous here**); note the inverse risk: `Block §2.3`'s `[L10]` note and `VectorLSQ §8 #6` both assert a fix because "the citation was the one cross-spec `§N` that did not resolve in the main agent's mechanical check" — with no term list to consult, a reader who cannot resolve a coinage has no fallback. | — |
| `PSQ §3.1a` (StoreUnit §6/§3.2 area) | **DANGLING**, and explicitly acknowledged in-file: *"the former `PSQ §3.1a` cite **dangled**, the PSQ having no such section"* (`StoreUnit:140`) | `StoreUnit:140` |
| `Block §1.2` (VectorLSQ §8 #6) | **DANGLING**, and explicitly acknowledged in-file: *"the earlier citation read 'Block §1.2's `VLoadPorts` row' — Block §1 has no subsections"* (`VectorLSQ:248`) | `VectorLSQ:248` |
| `Block §3.6`, `§2.1`–`§2.6`, `§5`, `§6.x`, `§7`, `§0`; `PSQ §1.1/§2/§3.4/§3.5/§3.6/§3.7/§3.8/§3.9`; `VSQ §1.1/§2/§3.2/§3.6`; `RAW §1/§3.x`; `LRQ §1.1/§1.2/§2/§3.2/§3.8`; `RAR §1/§2/§3.3/§5`; `MergeBuffer §1/§3/§4`; `VectorLSQ §1.2/§2/§3.x/§4`; `StoreUnit §1.2/§2/§3.x`; `LoadUnit §1.1/§3.1a/§3.4/§3.8/§3.10`; `LQSupport §1.1a/§3.1/§3.3`; `parent §3.4/§3.5/§4.2/§8` | all exist as headings (checked programmatically for every qualified `X §n.m` citation in the set — 2 dangling sites, both above) | set-wide |

---

## 6. Constant-restatement list

`Block §2` is declared "single source of every constant" (`Block:113`) and "no `LSQv2_*` spec may
define a local capacity/width constant" (same line). **No file defines a local constant** — every
numeric restatement is either cited or a tautological formula-component. The restatements, ranked:

| restatement | site | form |
|---|---|---|
| `VSQSize = 128 vs PSQSize = 64 gives 2× headroom` | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:138` | **bare parity values in normative prose, no §2 citation in the sentence.** Worst of the set — it is a *cost-note rationale* a reader could carry to another tier. `:176` repeats `VSQSize = 128 vs PSQSize = 64` in a *withdrawal* of an argument (= harmless, actively retiring it) |
| `PSQSize = 64 parity / 16 scaled; ORBSize = PSQSize/4 = 16 parity / 4 scaled` | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:27` | parity literals, but the line cites `Block §2.2/§2.4` and says "the formula, not the literal, is normative"; the ORB tier values agree with `Block §2.2`. Harmless but duplicated |
| `NSQSize = MaxFlowNum = 16 at the VLEN=128 parity point` | `LSQv2_LSQParentCL_SubBlock_Spec.md:181` | parity literal + "does not scale down" — and it is a **second** statement of `Block §2.2`'s row (which already carries `NSQSize = MaxFlowNum` and the non-scaling rationale) |
| `RARSize = 96 parity / 24 scaled; no local constants` | `LSQv2_LoadQueueRAR_SubBlock_Spec.md:25` | cited restatement, self-declaring |
| `RAWSize = 56 parity / 12 scaled; no local constants` | `LSQv2_LoadQueueRAW_SubBlock_Spec.md:27` | cited restatement |
| `LRQSize = 120 parity, 24 scaled (Block §2.2/§2.4)` | `LSQv2_LoadQueueReplay_SubBlock_Spec.md:22` | cited restatement |
| `VLQSize = 120, scaled-down 24 (Block §2.4)` | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:17` | cited restatement (cites §2.4 for both) |
| `MergeBufferSize … (Block §2: 16 XS-sized / 8 minimal; bound ≥ 8 = uopNum_max, Block §2.6)` | `LSQv2_MergeBuffer_SubBlock_Spec.md:16` | cited restatement |
| `BytePresentW = 64` | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:18`; `LSQv2_StoreUnit_SubBlock_Spec.md:29` | restated beside "Widths per Block §2" |
| `SSITEntries = 1024`, `LFSTEntries = 64`, `strictResetPeriod = 8192` | `LSQv2_StoreSetCL_SubBlock_Spec.md:205`, `:225` | **explicit "this spec is a CITOR"** restatement with provenance; §2.2 is stated as the home. The residual is that the §8 register row's depth was hard-coded to 8 |
| `MaxFlowNum = 16 at parity` (×many) | `LQSupport:35`, `VectorLSQ:17`, `parent:181`, `LRQ:22`, … | formula-component gloss "= `VLEN/8`" is present in each case (`VectorLSQ:17` explicitly: *"a formula, not XS's hardcoded `maxFlowNum = 16`"*) |
| `2` (scalar-store credit cost) | `LSQv2_StoreSetCL_SubBlock_Spec.md` §5 (*"The scalar store's static credit count is **2** (ADR §15 R4; Block §0 I15)"*) | cited |

**Citation to a nonexistent constant** — one class found, and it is a *used symbol with no home*, the
inverse of the brief's shape: **`SsIdxW`** appears at `Block:129` and has **no row in §2's width
table**, while `Block §7:592` claims "the set of *declared* `IdxW` symbols equals the set of *used*
ones" (see T8). (`LqIdxW` is the same shape but is explicitly a *retired* spelling.)

**Real defect found while sweeping:** `Block §2.2`'s row for the VectorLSQ record table carries the
literal **`8`** in the "Parity (VLEN=128)" column of the *value* cell while the Parameter cell says
the depth is an open parameterization item; the §2.2 tier row (`Block:195`) correctly writes
"*(open — see §2.2)*". So `§2.2`'s parity table still publishes a number the same file calls
undefined. → S2-2's evidence.

---

## 7. `§8 Open Items` ownership census

Plan-set mandate: `2026-10-02-plan-set-lsq-v2-spec-set.md:79` — *"must be empty, or listed with an
owner and a blocking batch"*. **The phrase "blocking batch" occurs 0 times in all 15 files; no `§8`
entry carries a batch field.** What the files do carry is a *ruling provenance* (`ADR §16/§17/§18/§19/§20`)
instead of a batch, which is arguably the stronger form — but it is not the mandated form, and the
mandate is unverifiable against the delivered text.

| file | §8 state | entries with a resolved verdict | genuinely open | owner stated? | batch stated? |
|---|---|---|---|---|---|
| Block | §9 ruling tables (+`g-testplan` tombstone) | all | — | — | — |
| RAR | `None.` | — | — | n/a | n/a |
| RAW | 1 closed + tombstones | 1 | 0 | n/a | no |
| Replay | 5 closed/tombstoned | 5 | 0 | n/a | no |
| LoadUnit | 4 tombstoned | 4 | 0 | n/a | no |
| LQSupport | 3 tombstoned | 3 | 0 | n/a | no |
| LSQParentCL | 21 closed rows | 21 | 0 | n/a | no |
| MergeBuffer | 10 closed/tombstoned | 10 | 0 | n/a | no |
| PSQ | 17 closed rows | 17 | 0 | n/a | no |
| StoreSetCL | 9 closed + **1 live debt list (#4)** | 9 | **1** | **no** | no | 
| StoreUnit | 11 closed rows | 11 | 0 | n/a | no |
| VectorLSQ | 10 closed rows | 10 | 0 | n/a | no |
| VLQ | `None` | — | — | n/a | n/a |
| VSQ | 16 closed + **1 ARCHITECT ITEM** | 16 | **1** | **no (architect)** | no |
| TestbenchInjection | 5 closed + **1 ARCHITECT ITEM** | 5 | **1** | **no** | no |

**Result: 3 open items, 0 of them with an owner, 0 of them with a blocking batch.** The other ~107
entries are closures with a named ruling. → S2-1, S2-2, S2-6, S2-7.

*(The ownership rule is unverifiable in a second way worth flagging: because no entry states a
batch, "the item is closed by ADR §n" and "the item is owned by X in batch Y" are not
distinguishable forms in this set.)*

---

## 8. `§5 Simplifications` completeness

Checked per file: is anything genuinely out of scope left **unstated** (a reader would build it), or
stated out of scope while a live `§3` rule **depends** on it?

| file | explicit "out of scope" clause | finding |
|---|---|---|
| RAR | ✓ | clean |
| RAW | ✓ | clean |
| Replay | ✓ | clean |
| LoadUnit | ✓ (×3) | **S2-3** — the park-window RAR staleness is a scope statement for a `§3.4`/`§3.5` rule, placed in §5, and it is a correctness hole, not a simplification |
| LQSupport | **no explicit clause** | 7 bullets, all narrowed as "X is *not built*" / "**not here**" / "no …". Equivalent in effect; a reader looking for the phrase finds none. A9b's territory |
| LSQParentCL | **no explicit clause** | 6 "No X" bullets, same form. Equivalent |
| MergeBuffer | ✓ (×2) | **S2-5** is §8, not §5 |
| PSQ | ✓ | clean — the UnalignQueue deletion, `waitStoreS2`, `preCommitPtr`, DeqModule FSMs are all named |
| StoreSetCL | ✓ | clean — LWT, way prediction, store-store prediction, multi-bank SSIT all named |
| StoreUnit | ✓ | clean — the two-ordinary-cflows model, `youngCrossHead`, `waitStoreS2`, the AtomicsUnit block, `mmioStout` all named |
| VectorLSQ | ✓ | clean |
| VLQ | ✓ | clean |
| VSQ | ✓ | clean |
| TestbenchInjection | **no explicit clause** | it is an `Injection_Spec`, and its §5 is *"Determinism and Scheduling Discipline"* — a different mandate per the plan-set's custom skeleton for this file. Acceptable |
| Block | ✓ (PMP, NC write-combining, `memBackTypeMM`, runtime PMA reconfig) | clean |

**Unstated out-of-scope items that a reader would build:** none found beyond S2-3. Two candidates
were checked and cleared: (a) the LRQ's "no cooldown/throttle / no `specialMode`" is stated with the
reason each has no object; (b) the parent's "no Sbuffer / no Uncache queue" is stated with an I10/I11
citation.

**Mandated boilerplate that is absent (plan-set `2026-10-02-plan-set-lsq-v2-spec-set.md:88`):**
*"any memory-touching spec's §5 carries: 'No Uncache buffer in v2 (S3) …'"* — **0 of the 15 files
carry that sentence.** The substance is present at `Block:23,74,96` and `LoadUnit:20,236,237`,
`LRQ:21,197`, `parent:229,233`, `TB:19,126`, so no reader builds an Uncache queue; the literal
mandated line is simply not reproduced. → S3.

---

## 9. Additional hygiene findings (S3)

- **`LSQv2_StoreSetCL_SubBlock_Spec.md:126`** — *"the former names `st_addr_ready_ptr`"* … the same
  paragraph's `M12/F3-2 FIX` framing is a strike note, but `Block §7:696` reports `StoreSetCL:126`
  as (×3) tokens of the third spelling "**all strike notes**". Re-read live: `:126` is a strike note;
  `:176`, `:194`, `:208` are test/retirement assertions. Consistent, worth noting only because the
  counts are the only way to tell.
- **`LSQv2_Block_Spec.md:607-609,615`** — the retirement table says `LSQ_Block_Spec.md`,
  `LQCoreCL_SubBlock_Spec.md`, `SQStoreCL_SubBlock_Spec.md` and the v1 code files are "**deleted**",
  but **all five v1 files are still on disk** (`ls` shows `LSQ_Block_Spec.md` 159 KB,
  `LQCoreCL_SubBlock_Spec.md` 86 KB, `SQStoreCL_SubBlock_Spec.md` 67 KB, and `pymtl3/o3/{lq_core,
  sq_store,lsq_parent}_cl.py` all present). "Deleted at cutover (Batch 8)" is the intended reading
  and the tables' §8 header says so, but the row text reads as done. → S3 (reader could conclude
  the §7 delta cites are dead and stop following them — they are all live and were verified above).
- **`LSQv2_LSQParentCL_SubBlock_Spec.md:66`** — the W-table's *first data row* carries an explicit
  pipe escape (`… = **0 live mechanisms**. \| Layer 4 \|`) that a hand-built pipe-counter flags; the
  escape-aware count is 0 malformed, so the `status.md` claim stands. Not a defect, but it is cell 1
  of row 2 of a 28-row wiring table — worth a spot-check by whoever edits it next.
- **`LSQv2_Block_Spec.md:592`** — the §7 check (c) prose says "*the set of declared `IdxW` symbols
  equals the set of used ones*" then, three sentences later, declares that three used symbols had no
  row and were resolved by *declaration* rather than derivation; `SsIdxW` was not among them. The
  assertion's own pass condition therefore does not hold (T8).

---

## 10. Tally

| class | count |
|---|---|
| S1 | **3** (S1-1 mandated nonexistent artifact set; S1-2 §7 delta citing a nonexistent v1 section; S1-3 retracted test obligation with no landed replacement) |
| S2 | **7** (S2-1 VSQ architect item unowned; S2-2 `ls_insts[]` open depth unregistered; S2-3 §5 correctness hole; S2-4 two unsatisfiable attestations; S2-5 false file-partition claim; S2-6 StoreSetCL §8 live debt list; S2-7 TBInj architect item unowned) |
| S3 | **12** (status.md §0–§9 phrasing; absent mandated No-Uncache boilerplate; v1 "deleted" vs on-disk; absent "blocking batch" form; + the per-file-table hygiene items in §9 and the S3 attestation deltas T5/T8) |
| attestations tested | **15** — 9 true, 4 false, 2 unachievable |
| mandated test paths verified | **179** distinct `test_*.py` names + **13** `LSQv2_*` dirs + `LSQv2_TestbenchInjection/` — **all absent** |
| other artifact citations verified | **40+** — all present except `pymtl3/o3/lsq_v2/` (the new impl tree, correctly future) |
| dangling cross-spec §citations found | **2** (`StoreUnit:140` → `PSQ §3.1a`; `VectorLSQ:248` → `Block §1.2`), both acknowledged in-file |
| dead relative markdown links | **1** (`VectorLSQ:247` → `LSQv2_LSQParentCL_SubBlock_Spec.md:74–75`) |
| boundary stamping | S/A = **applied**; H = **applied**; R = **RULED, not yet applied in practice** (S1-3) |

---

## 11. Flags for the architect

1. **The `§6` test-file home is a standing, unqualified contradiction with the filesystem.**
   `Block:71` (I8) makes "every named test path exists at HEAD" an acceptance test; 179 of 179 named
   paths and 13 of 13 named directories do not exist, and `Block:599` asserts "CRLF = 0 on every
   file" as the hygiene state that the same section treats as evidence. One sentence at `Block:71`
   resolves the whole class — but until it is written, any mechanical reading of I8 fails.
2. **The `§8` ownership mandate is unimplementable as delivered** — "a blocking batch" appears
   nowhere, and three items are open with no owner (VSQ ring-distance sizing, TBInj interrupt-source
   class, StoreSetCL's register-pass debt). This is a plan-set↔text gap, not a drafter error.
3. **`Block §7`'s self-audit numbers are the least trustworthy part of the set.** The two sweeps that
   are obviously hard to fake reproduce exactly (T6, T7), which makes the two that do not (T5's
   `has_exception` census, T8's declared-set-equals-used-set) worse rather than better: a reader who
   spots one wrong count stops trusting the section, and the section is the only place the set
   documents its own mechanical checks.
4. **The `LSQv2_TestbenchInjection_Spec.md` skeleton is not the one the plan-set prescribes** for a
   non-`_SubBlock_Spec` (`§1`-`§4` are RAR-release / PMA / vector-stub / responder-obligations rather
   than Interfaces / Internal State / Functionalities). It is a coherent structure, and `Block:39`
   already says the file "has a custom skeleton" — but every `§N` cross-citation from another file to
   "TestbenchInjection §n" must be read against *this* map, and no file says so. Worth one line at
   the top of that file.
