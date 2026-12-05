# STE100 Audit Report 01/16 — `LSQv2_MergeBuffer_SubBlock_Spec.md`

- **Audit date:** 2026-12-05
- **Twin file:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2_MergeBuffer_SubBlock_Spec.md` (115,367 bytes / 18,190 words; 52.9% of source word count)
- **Source file:** `gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md` (224,167 bytes / 34,380 words)
- **Authority checked against:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md`, `COVERAGE_LEDGER.md`, and ASD-STE100 (Issue 9) writing rules.
- **Tooling note:** `.trae/skills/asd-ste100` (`.claude/skills/asd-ste100`) is an uninitialized git submodule (`32511c6992ecb5f1971e46a2943f2e6adceedafe`) on this host, so `scripts/ste-lint.py` could not be executed locally. All mechanical and semantic checks below were run directly against ASD-STE100 Issue 9 rules and `REQUIREMENTS.md`.

---

## Executive Verdict

**PASS WITH FINDINGS (Needs Cleanup).**

MergeBuffer (the pilot twin) is structurally sound and carries ~99% of the source's functional content:
- **Zero banned provenance tokens** (`RULED`, `ADR`, dates, `g-V*`/`G-*`/`C-F*`/`U-T*`/`Q-*`, `.md` filenames, markdown links, semicolons, contractions).
- **1:1 structural, numbered-item, and table-row fidelity** across §0–§5, with §6–§8 properly removed and accounted for in `COVERAGE_LEDGER.md` (201 source units: 113 CARRIED, 32 TEST-MAPPED, 54 DROPPED-provenance, 2 DROPPED-rationale; zero unclassified).
- **98 of 99 external cross-references resolve cleanly** to real headings in the target twins.

However, the audit found:
1. **1 wrong cross-reference** (`§3.4` instead of `LoadUnit §3.1a #1` at L179).
2. **2 minor functional prohibitions omitted from source** (`no memory_type discriminator` on beat/slot; `nf` omitted alongside `vecMode` as excluded from `alloc_slot`/slot state).
3. **Dictionary & part-of-speech non-compliance:** 7 verb-only dictionary terms used repeatedly as nouns (73 total noun uses, led by `fire` 32× and `squash` 24×), plus a broad set of unregistered technical/coined words (`truncation`, `vacuous`, `enqueue`/`dequeue`, `writeback`, `arbitration`, `re-write`, `re-initialisation`, `first-fault`, etc.).
4. **ASD-STE100 Issue 9 prose violations:** 27 sentences > 25 words, 27 non-simple-tense verbs (`would` and present perfect), ~45 genuine passive-voice clauses, and 9 rationale/counterfactual `would` sentences.

---

## Findings Summary

| Severity | Category | Count | Key Examples |
|---|---|---:|---|
| **High** | Broken / wrong cross-reference | 1 | L179 (§3.5 #4): bare `(§3.4)` instead of `(LoadUnit §3.1a #1)` |
| **Medium** | Functional coverage omissions (Req 4) | 2 (+1 minor) | Dropped `no memory_type discriminator` (§3.1 #3) and `nf` exclusion (§1.1/§2); minor `VLENB/8` slice count omitted (§5) |
| **Medium** | Dictionary part-of-speech drift (Q1) | 7 terms (73×) | Verb-only terms used as nouns: `fire` (32×), `squash` (24×), `grant` (11×), `drain` (2×), `latch` (2×), `offer` (1×), `park` (1×) |
| **Medium** | Unregistered technical / coined terms (Q1) | ~40 high-freq | `truncation` (28×), `vacuous` (26×), `re-write` (22×), `re-initialisation` (22×), `enqueue`/`dequeue` (20+×), `arbitration` (19+×), `writeback` (17×), `first-fault` (9×) |
| **Medium** | ASD-STE100: Sentences > 25 words | 27 | Up to 38 words (L92, L121, L75, L100, L167, L129) |
| **Medium** | ASD-STE100: Non-simple tenses (`would`, perfect) | 27 | 13× `would`, 4× `has been`, 10× `has/have + past participle` |
| **Medium** | ASD-STE100: Passive voice in prose | ~45 genuine | `is declared`, `is allocated`, `is presented`, `is never dropped`, `is relied on`, `is indexed by` |
| **Medium** | Rationale / counterfactual leakage (Req 3) | 9 | Counterfactual "why-not" arguments (`A second flag would...`, `A wait form would invent...`) |
| **Low** | Reference-form & wiring-row polish | 4 | Informal `§4.2 there` (L75); `Parent W22` / `Parent W46` without `§1.2b` in interface tables |
| **Low** | Spelling / hyphenation consistency | 2 | Mixed `re-allocat*` (9) vs `reallocat*` (3); British spelling (`initialised`, `behaviour`) vs ASD-STE100 US spelling |

---

## Detailed Findings

### 1. [HIGH] Wrong Cross-Reference in §3.5 #4 (Line 179)

- **Location:** `LSQv2_MergeBuffer_SubBlock_Spec.md:179` (§3.5 #4)
- **Twin text:**
  > `LoadUnit emits zero cflows for a below-vstart uop (§3.4).`
- **Source text:**
  > `LoadUnit's half is §3.1a #1: its coalesce stage emits **zero cflows** for such a uop...`
- **Issue:** A bare `(§3.4)` resolves to **MergeBuffer §3.4 (First-fault)**, not LoadUnit. Even if read as `LoadUnit §3.4`, the normative home in the source is **`LoadUnit §3.1a #1`**.
- **Fix:** Replace `(§3.4)` with `(LoadUnit §3.1a #1)`.

---

### 2. [MEDIUM] Functional Coverage Audit (Source §0–§5 vs. Twin §0–§5)

Every section (§0, §1.0, §1.1, §1.2, §2, §3.1–§3.5, §4, §5), every numbered item (`§3.1 #1–#4`, `§3.2 #1–#6`, `§3.3`, `§3.4 #1–#8` including `#6a`, `§3.5 #1–#4`), and every active table row (`§1.0` 8/8, `§1.1` 7/7, `§1.2` 8/8, `§2` 25/25, `§4` 9/9) is preserved 1:1.

Section-by-section word retention (excluding source §6–§8):
- `Header`: 55.1% (957 → 527w) — provenance banners stripped
- `§0`: 63.4% (1,584 → 1,005w; 16 bullets)
- `§1 / §1.0`: 100.0%
- `§1.1 / §1.2 / §2 / §3.1 / §3.2 / §3.3 / §3.4`: 72.7%–82.9%
- `§3.5`: 44.5% (993 → 442w) — test mentions and provenance stripped
- `§4`: 58.4% (358 → 209w)
- `§5`: 31.9% (668 → 213w) — provenance and restated §3.2 #6 arbitration text compressed

A full identifier diff across source §0–§5 (301 unique backticked spans) found 17 single-token identifiers absent from the twin. Fourteen are legitimately dropped (superseded/struck names such as `ROBSize`, `data_bytes`, `has_old_vd`, `old_vd_write`, `uop_id`, `VecUopEntries`, `uops[]`, `vec_active`, XS/Spike references `VlMergeBuffer`/`VI_CHECK_STORE`/`VI_LDST_FF`/`vleff`, and testbench `respond_bytes`). **Two minor functional prohibitions were inadvertently omitted** (plus one minor formula detail):

1. **Omitted prohibition — `no memory_type discriminator` (§3.1 #3):**
   - **Source §3.1 #3:** *"no `memory_type` discriminator is needed on the beat or on the slot."*
   - **Twin §3.1 #3:** Omitted. Under `REQUIREMENTS.md` (*"prohibitions are functional and stay"*), this prohibition should be carried.
2. **Omitted exclusion — `nf` not on `alloc_slot` / not latched (§1.1, §2):**
   - **Source §1.1 (`alloc_slot`):** explicitly narrows the excluded fields to *"`vecMode`/`nf` only."*
   - **Twin §1.1 & §2:** States "`vecMode` is not on this payload" and "`vecMode` is not latched," but omits **`nf`**.
3. **Minor detail — `VLENB/8` slice count (§5):**
   - **Source §5 (Whole-chunk granularity):** *"a whole-chunk uop's `VLENB/8` slice cflows each write their own 8 B range."*
   - **Twin §5:** *"slice cflows write their own 8 B ranges"* (omits the `VLENB/8` count formula).

---

### 3. [MEDIUM] Dictionary & Part-of-Speech Compliance (`PROJECT_DICTIONARY.md`)

`REQUIREMENTS.md` Q1(a) requires coined terms to be registered once in `PROJECT_DICTIONARY.md` with **one meaning and one part of speech**, and then used **exactly as registered** in every file.

#### 3a. Verb-Only Registered Terms Used as Nouns (7 terms, 73 occurrences)
| Term | Registered POS | Noun-like Uses in MergeBuffer | Examples |
|---|---|---:|---|
| `fire` | verb | 32 | `the fire`, `this fire`, `at its fire`, `the fault fire` |
| `squash` | verb | 24 | `the squash`, `at squash`, `a squash`, `the truncation squash` |
| `grant` | verb | 11 | `the grant`, `its grants`, `the port grant` |
| `drain` | verb | 2 | `The drain`, `the drain` |
| `latch` | verb | 2 | `The latch`, `at latch` |
| `offer` | verb | 1 | `one offer` |
| `park` | verb | 1 | `a park`, `the never-completing park` |

*Recommendation:* Either rewrite noun uses into active verb clauses (strict ASD-STE100), or register distinct noun forms / update `PROJECT_DICTIONARY.md` if project policy permits noun entries.

#### 3b. Unregistered Non-STE Technical & Coined Terms
Excluding standard block/architecture acronyms (`VLQ`, `ROB`, `LRQ`, `VRF`, `D-Cache`, `CSR`, `RVV`, `tid`), MergeBuffer uses many domain words and coined compounds absent from `PROJECT_DICTIONARY.md`:
- **Domain verbs/nouns/adjectives:** `truncation` (28×), `vacuous` / `vacuously` (26× — only `vacuous completion` is registered), `enqueue` / `enqueues` / `dequeue` (20+×), `arbitration` / `re-arbitrates` (19+× — only `arbiter` is registered), `writeback` (17×), `cacheable` / `non-cacheable` (14×), `widening` / `narrowing` (10×), `sideband` (6×), `precondition` (6×), `disjoint` (5×), `idempotent`, `combinational`, `asynchronous`, `preempts`, `liveness`, `monotone`, `lexicographic`, `conjunction`, `back-pressure`.
- **Coined compounds:** `re-write` (22×), `re-initialisation` / `re-initialise` (22×), `first-fault` (9× — only `fault-only-first` is registered), `pass-through` (7×), `round-robin` (7×), `last-write-wins` (5×), `bank-conflict-split` (5×), `redirect-squash` (5×), `value-equality` (4×), `whole-register` / `whole-slot` / `whole-uop` / `whole-chunk` (21×).

*Note:* All MergeBuffer-specific terms that *are* in `PROJECT_DICTIONARY.md` (`cflow`, `cflow return beat`, `cflow return fault`, `byte-key set`, `reverse bank map`, `first-arrival initialisation`, `initialising write`, `exec context`, `fault record`, `participating element`, `participation set`, `pending-completion queue`, `truncating uop`, `vacuous completion`, `zero-participation`, `early pair`, `squash mark`, `do-not-care`, `re-issue`, `restore`, `slice`, `slot`, `sibling uop`, `masked-off element`, `tail element`, `tail policy`, `policy value`, `wrap-aware`) are used with their exact registered meanings.

---

### 4. [MEDIUM] ASD-STE100: Sentences Exceeding the 25-Word Limit (27 occurrences)

`REQUIREMENTS.md` (Checklist #3) and ASD-STE100 Rule 5.1 cap descriptive sentences at **25 words** (20 words for procedural). The following 27 sentences/table-cell sentences exceed 25 words:

| Line | Section | Words | Excerpt |
|---:|---|---:|---|
| 26 | §0 | 28 | `**Mask, tail policy, and vstart are initialisation-time concerns.** The element mask (vma), the tail policy (vta), and vstart all take effect at the first-arrival initialisation (§3.1 #2).` *(2nd sentence alone is 19w if lead-in is split)* |
| 39 | §0 | 26 | `The live check on a re-write is structural only: elem_valid never un-sets, and the beat's keys stay inside the uop's element range (§3.1 #3 (i)).` |
| 66 | §1.1 (`cflow_return_beat`) | 27 | `(...) — the beat's bytes come pre-scattered by the reverse bank map, as a set of per-byte keys (line + bankaddr → element byte), not a single contiguous element range.` |
| 75 | §1.2 (`vrf_partial_write`) | 26 | `The initialising form: the byte-key set is an expanded policy-fill range, and data is the policy-fill value for each element in the same scattered VLENB shape.` |
| 75 | §1.2 (`vrf_partial_write`) | 35 | `The fill ranges are the first-arrival fill's whole-register set (§3.1 #2), the vacuous whole-register fill (§3.2 #1), the fault re-initialisation's restored range (§3.4 #1), and the restore's tail range (§3.2 #3).` |
| 75 | §1.2 (`vrf_partial_write`) | 30 | `Each arriving cflow_return_beat (§3.1 #2): the data form, or the initialising form when the arrival is the slot's first arrival or carries the restore, merged per the payload rule.` |
| 77 | §1.2 (`dst_initialised_set`) | 26 | `On the first-arrival initialisation edge (§3.1 #2): the first live cflow writeback to arrive in time — one beat, or the merged edge of same-cycle beats.` |
| 91 | §2 (`fs_idx`) | 26 | `Every consult of the record (§3.1 #2, §3.2 #3, §3.4 #1 and #2, the vec_exec_context e_first write) reaches the record through this index.` |
| 92 | §2 (`instr_fault_state`, Set/cleared) | 38 | `first sibling's alloc_slot (allocation), vec_exec_context (each sibling sets its ctx_arrived bit and offers its e_first candidate), §3.4 #1 (fault latch updates vl_new), freed on the W46 fault_state_free edge (...)` |
| 96 | §2 (`complete_pending`, Set/cleared) | 29 | `a faulted completion ready to fire (§3.4), cleared by that fire or by squash, born clear at alloc_slot (the alloc edge is the one clear every occupant passes)` |
| 97 | §2 (`done`, Set/cleared) | 27 | `the faulted fire pass (§3.4, when this slot's fault completion fires), cleared at alloc_slot (a recycled slot is born not-done, no exit-path clear is relied on)` |
| 100 | §2 (`dst_initialised`, Set/cleared) | 33 | `the first-arrival write (§3.1 #2), the fault-time initialisation (§3.4 #1) and the vacuous / below-vstart degenerate initialising write (§3.2 #1, §3.5), cleared at alloc_slot (...)` |
| 121 | §2 (Storage totals) | 35 | `The fields are seqnum (its width lives on the frozen bundle), fault_info, rob_idx (the ROB-published extended form, its width is neighbor-owned, Block §2), and tid (at TidW — 0 bits at the stated configurations, MaxThreads = 1).` |
| 129 | §3.1 #2 | 31 | `**Byte-key write — a partial write into the renamed destination.** For each key in the beat's byte-key set, write the byte into the renamed destination register dest_vec_reg, at that element's byte offset.` |
| 129 | §3.1 #2 | 26 | `**Truncation guard:** if the per-instruction record (§2) holds a vl_new, a key whose element is at or after vl_new writes the tail-policy value to that element.` |
| 138 | §3.2 #3 | 26 | `That write is presented under §1.2's offer bound (#1): at the context edge if that cycle has slack, else deferred to the first slack cycle.` |
| 148 | §3.3 | 27 | `The tests are the §3.1 #1 arrival filter (whose valid read is the slot's logical validity), §3.2's arbitration candidate set, and liveness (which reads mark-or-freed).` |
| 148 | §3.3 | 26 | `The flush drops a faulted pending completion with the slot: no create_vec_load and no VLQ mark, because both belong to the fired path (§3.2 #3).` |
| 150 | §3.3 | 29 | `Or, if the uop dies first, the settlement is one uop-level kill real through the LoadUnit kill_cflow entry (LoadUnit §1.1, the LRQ notifies, LRQ §3.7, §1.4).` |
| 162 | §3.4 #3 | 26 | `**The already-completed younger sibling:** on a first-fault truncation when the tail policy is undisturbed (vta is 0), the truncating uop's fault also squashes all younger instructions.` |
| 164 | §3.4 #5 | 27 | `The bound that holds is this: with k older same-tid faulted candidates ahead of the waiter and T tids, at most k + (k+1)(T−1) = (k+1)·T − 1 faulted fires precede the waiter.` |
| 164 | §3.4 #5 | 26 | `**Grant gate:** a faulted completion whose fault-time re-initialisation write (§3.4 #1) is still queued in the write queue (§2) fires only after that write's grant.` |
| 165 | §3.4 #6 | 26 | `Item #1's fault-time initialisation stands: the tail-policy value at or after fault_elem, the tail-policy value for masked-off elements below it, and the latched old_vd below vstart.` |
| 166 | §3.4 #6a | 26 | `That covers a non-faulting sibling that completed before the truncating one, a non-faulting sibling that completes after it, and a faulting sibling the record has superseded.` |
| 167 | §3.4 #7 | 32 | `**A parked uop holds its VLQ entry open.** A parked uop is one that never completes: a pass that waits on the D-Cache (LoadUnit row-5 park), or a uop otherwise held pending.` |

---

### 5. [MEDIUM] ASD-STE100: Non-Simple Tenses & Modal `would` (27 occurrences)

- **Conditional modal `would` (13 hits):** L74, L94, L98, L107, L128 (×2), L129 (×3), L136, L160, L164, L172 (`would have occupied`).
- **Present perfect passive `has been` (4 hits):** L77, L100, L129 (×2) — `has been initialised`.
- **Present perfect active `has + past participle` (10 hits):** L19 (`has arrived`), L89 (`has landed and has matched or dropped`), L102 (`has released`), L109 (`has arrived`), L128 (`has landed and has matched or dropped`), L129 (`has arrived`), L136 (`has landed`), L138 (`has landed`), L162 (`has latched`), L166 (`has superseded` — also avoid `superseded` as a legacy-watch word).

---

### 6. [MEDIUM] ASD-STE100: Passive Voice in Descriptive Prose (~45 genuine instances)

Representative genuine passive clauses (excluding state adjectives like `is valid`, `is disjoint`, `is undisturbed`, `is idempotent`):
- L23: `The LSQv2 variant is declared at Block §0.` → `Block §0 declares the LSQv2 variant.`
- L28: `What its data member carries is defined at Block §3.5(b)` → `Block §3.5(b) defines what its data member carries.`
- L37: `The slot is allocated at dispatch.` → `Dispatch allocates the slot.`
- L66: `No per-slot arrival rate is separately stated or needed.`
- L75: `The write is presented at that edge...`, `A write is never dropped...`, `Every write is offered at its producing edge and granted in that same pass`, `That fill is presented only into a cycle...`
- L78, L152, L162: `No trap is taken.`
- L80: `A marked-but-valid slot is not counted until...`
- L95, L97, L98, L101: `no exit-path clear is relied on`
- L98: `The bitmap is indexed by the local element index...`
- L103: `An initialising write is never granted after...`, `A queued write is never dropped...`, `Every offered write is granted in its offering pass`, `No write is staged across a pass boundary.`
- L166: `vl_new is fired by the truncating uop only.`
- L175: `No cflow is generated for a below-vstart uop.`

---

### 7. [MEDIUM] Rationale / Counterfactual Leakage (`REQUIREMENTS.md` Req 3)

Counterfactual `would` sentences explaining why an alternative design was rejected rather than stating a functional requirement:
- L74 (§1.2): `A per-cflow scoreboard set would arm a vd+k consumer against a partially written register.`
- L94 (§2 `mask`): `A second flag would name the same fact, and no rule reads one.`
- L98 (§2 `elem_valid`): `A global index would overflow for chunk_idx ≥ 1 at SEW = 8.`
- L107 (§2 Participation): `Without the third term, every sibling would take credit for the whole instruction's range.`
- L128 (§3.1 #1): `A slot-index-only equality would alias across VLQ ring wraps.` / `A filter on rob_idx alone would pass a fault-discarded late beat from the previous uop into the new uop's bitmap.` (repeated at L164)
- L129 (§3.1 #2): `A wait form would invent a mechanism.`

---

### 8. [LOW] Reference-Form, Wiring-Row & Spelling Polish

- **Informal reference form (L75):** `PhysRegFile (writeReg_<w>, §4.2 there)` → `PhysRegFile (writeReg_<w>, PhysRegFile §4.2)`.
- **Interface-table wiring-row anchors (L64, L77):** Anchor `Parent W46` and `Parent W22` as `Parent §1.2b W46` and `Parent §1.2b W22` to match L65 (`Parent §1.2b W2a`).
- **Mixed hyphenation:** `re-allocat*` (9×) vs `reallocat*` (3×) — standardize to one spelling.
- **British vs. American English (informational):** Consistent British spelling (`initialised` 126×, `behaviour` 2×) matches `PROJECT_DICTIONARY.md`, though official ASD-STE100 Issue 9 specifies American English.

---

## Coverage Ledger Verification

- **Ledger totals (`COVERAGE_LEDGER.md` lines 10–276):** 113 CARRIED + 32 TEST-MAPPED + 54 DROPPED-provenance + 2 DROPPED-rationale = **201 units**, zero unclassified. All 32 source tests in §6 map to valid twin sections.
- **Zero prohibited tokens:** 0 hits for `RULED`, `ADR`, `YYYY-MM-DD`, `g-V*`/`G-*`/`C-F*`/`U-T*`/`Q-*`, `.md`, markdown links `[...](...)`, `source spec`, semicolons `;`, or contractions.

---

### 9. [MEDIUM] Concision & Clarity Audit (`REQUIREMENTS.md` Req 4 & ASD-STE100 Rule 5.5)

**Clarity:** Individual sentences accurately and clearly state the original specification's functional behavior and preserve notation verbatim.
**Concision:** **Does NOT meet "as concise as possible" (Req 4).** Although the file dropped from 34,380 to 18,190 words (52.9%), nearly all of that reduction came from removing §6–§8. Within §0–§5, the twin retains **73%–83%** of the source's word count because the rewrite translated source cells and paragraphs line-by-line without collapsing within-file duplication or breaking up monolithic blocks.

#### 9a. Within-File Repetition (Same Rule Restated 5–12× Inside MergeBuffer)
| Repeated functional rule | Occurrences in MergeBuffer |
|---|---:|
| `squashed = True` only for below-`vstart` re-issue | 12× |
| `entry_id` is stale-arrival key / not `rob_idx` | 11× |
| `seqnum` is pass-through / functionally inert | 9× |
| Parent W2a fires `vec_exec_context` | 9× |
| `vm = 1` caller presents all-ones | 8× |
| No `has_mask` / one context behind one flag | 7× |
| Live check structural only / value-equality is test-layer | 7× |
| Sole writer of VRF partial writes | 6× |
| `create_vec_load` is signal, not data path | 5× |
| No `vecMode` on payload / slot | 5× |
| No `(rob_idx, uop_idx)` pair set on squash | 5× |

*Note:* `REQUIREMENTS.md` Q3(a) preserves restatements *between* files (1:1 per-file mapping), but explicitly states *"Concision is won inside each file (strip + STE)."* State each rule once at its mechanism home in §3 (or §2) and cross-reference it briefly from §0/§1 tables instead of repeating full explanations 5–12×.

#### 9b. Wall-of-Text Paragraphs & Table Cells (ASD-STE100 Rule 5.5: Max 6 Sentences / Paragraph)
Unbroken 300–1,249 word blocks hurt readability for an implementer:
- **L129 (§3.1 #2):** 1,249 words in one paragraph
- **L136 (§3.2 #1):** 927 words in one paragraph
- **L138 (§3.2 #3):** 820 words in one paragraph
- **L92 (§2 `instr_fault_state` table cell):** 642 words in one cell
- **L141 (§3.2 #6):** 599 words in one paragraph
- **L160 (§3.4 #1):** 561 words in one paragraph
- **L164 (§3.4 #5):** 524 words in one paragraph
- **L162 (§3.4 #3):** 498 words in one paragraph
- **L75 (§1.2 `vrf_partial_write` table cell):** 446 words in one cell
- **L148 (§3.3):** 398 words; **L161 (§3.4 #2):** 386 words; **L166 (§3.4 #6a):** 362 words; **L128 (§3.1 #1):** 332 words; **L63 (§1.1 `alloc_slot` cell):** 325 words; **L89 (§2 shape fields cell):** 312 words.

*Recommendation:* Split each monolithic §3 item into short sub-paragraphs (≤ 6 sentences each) or bulleted sub-clauses, and trim §1/§2 table cells to concise 1–3 sentence summaries pointing to their §3 mechanism home.
