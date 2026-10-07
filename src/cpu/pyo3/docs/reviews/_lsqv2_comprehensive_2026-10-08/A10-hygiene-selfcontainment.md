# A10 — 文本卫生 / 自包含 / 模板合规

Baseline: `27a31556db` · worktree clean · 2026-10-08
Corpus: `docs/block_spec_cl/LSQv2_*.md` — 15 files, 4238 lines, 1 575 246 bytes (1.58 MB)
Template: `docs/block_spec_cl/_TEMPLATE_CL_Block_Spec.md` (412 lines)

Scan method: all measurements are literal counts produced by Python scripts run against the
delivered bytes on `Z:` (scripts at `%TEMP%\a10_scan1..13.py`, UTF-8 decode, no normalisation).
Line endings measured on the raw bytes; character census per codepoint with `unicodedata`;
§-reference resolution by building each file's heading-section set and resolving each
`{Alias} §n` / bare `§n` against it (ADR `§nn` and XS `§n` refs — 2207 of them — are external and
excluded); tables checked by modal column count, with `\|` verified as a legitimate escape on
every flagged row before dismissal. Coverage note for §3 (English-substitution): the corpus
contains **zero** CJK codepoints (see §2), so the "English word in place of a Chinese word"
defect class has no substrate — that check is N/A, reported as such rather than as a pass.

## Summary (≤10 lines)

1. **Line endings are clean**: 0 CRLF, 0 lone CR, 0 tabs, all 15 files LF-only and newline-terminated.
2. **Homoglyphs: 1** (U+2011 NON-BREAKING HYPHEN inside the normative identifier `G‑L11`,
   `TestbenchInjection:125`). No Cyrillic / Georgian / Thai / CJK anywhere; the 39 distinct
   non-ASCII codepoints are math/logic symbols (§, —, →, ∧, ≤ …) plus Σ/β as symbols.
3. **Placeholder residue: 3** literal `TBD` (all in closed-history phrasing); `hy_*`, `{{`,
   `<placeholder>`, `TODO`, `FIXME`, `XXX`, `<block>`, `<name>` all = 0.
4. **Dangling references: 1** (a malformed link target, `VectorLSQ:247`). 6532 in-set §-refs
   resolve; 92 relative links resolve except that one.
5. **Self-containment: 2 material gaps** — `is_before/is_not_before/is_after` used in 6
   sub-blocks without pointing at the Block §0 sole definition (51/56 uses); `ls_insts[]` depth
   declared "open parameterization item" at 4 sites.
6. **Template: the family runs a house numbering scheme**, not the template's. Sub-blocks are
   compliant modulo renumbering; the Block spec permutes all nine roles and has **no §4 Timing
   and no §6 FSM**; `TestbenchInjection` has none of §1–§4.
7. **Change history: the dominant defect.** 1396 supersession-marker occurrences, 685 of them
   on lines >300 chars, and 14 §8 "Open Items" registers totalling 160 lines / 121 bullets /
   141 tombstone markers.
8. **Attestation residue: 41 lines / 12 files** — zero literal `grep = 0` stamps survive, but 29
   semantic equivalents do (`grep X = 0`, "`grep`-verified", "`RE-MEASURED`", "`LANDED
   (verified there)`").
9. **Fence parity 15/15 even**; 0 duplicate section numbers; 0 heading-level skips; 2 trailing-whitespace lines.
10. **Counts: B=0 · M=11 · m=8.**

---

## 1. Line endings (per-file table)

LF-only is the project standard. Counts are of raw bytes.

| File | lines | bytes | `\r\n` | lone `\r` | `\n` | ends with `\n` | tabs | UTF-8 |
|---|---|---|---|---|---|---|---|---|
| LSQv2_Block_Spec.md | 747 | 285 388 | **0** | **0** | 747 | yes | 0 | ok |
| LSQv2_LQSupport_SubBlock_Spec.md | 164 | 27 800 | **0** | **0** | 164 | yes | 0 | ok |
| LSQv2_LSQParentCL_SubBlock_Spec.md | 281 | 133 944 | **0** | **0** | 281 | yes | 0 | ok |
| LSQv2_LoadQueueRAR_SubBlock_Spec.md | 192 | 44 121 | **0** | **0** | 192 | yes | 0 | ok |
| LSQv2_LoadQueueRAW_SubBlock_Spec.md | 217 | 70 538 | **0** | **0** | 217 | yes | 0 | ok |
| LSQv2_LoadQueueReplay_SubBlock_Spec.md | 255 | 100 755 | **0** | **0** | 255 | yes | 0 | ok |
| LSQv2_LoadUnit_SubBlock_Spec.md | 305 | 106 961 | **0** | **0** | 305 | yes | 0 | ok |
| LSQv2_MergeBuffer_SubBlock_Spec.md | 234 | 99 106 | **0** | **0** | 234 | yes | 0 | ok |
| LSQv2_PhysicalStoreQueue_SubBlock_Spec.md | 357 | 163 791 | **0** | **0** | 357 | yes | 0 | ok |
| LSQv2_StoreSetCL_SubBlock_Spec.md | 234 | 90 477 | **0** | **0** | 234 | yes | 0 | ok |
| LSQv2_StoreUnit_SubBlock_Spec.md | 305 | 114 232 | **0** | **0** | 305 | yes | 0 | ok |
| LSQv2_TestbenchInjection_Spec.md | 176 | 80 287 | **0** | **0** | 176 | yes | 0 | ok |
| LSQv2_VectorLSQ_SubBlock_Spec.md | 252 | 100 001 | **0** | **0** | 252 | yes | 0 | ok |
| LSQv2_VirtualLoadQueue_SubBlock_Spec.md | 196 | 38 285 | **0** | **0** | 196 | yes | 0 | ok |
| LSQv2_VirtualStoreQueue_SubBlock_Spec.md | 323 | 119 560 | **0** | **0** | 323 | yes | 0 | ok |
| **TOTAL** | **4238** | **1 575 246** | **0** | **0** | **4238** | 15/15 | **0** | 15/15 |

**Finding: none.** CRLF = 0 across all 15 files. (Note: `LSQv2_Block_Spec.md:599` asserts
"CRLF = 0 on every file" as an in-spec hygiene line — see §8, A10-m6.)

---

## 2. Homoglyphs & placeholders

### 2.1 Character census

39 distinct non-ASCII codepoints, 17 045 occurrences. Full inventory of the non-Latin-1 set:

| Char | CP | Name | Count | Verdict |
|---|---|---|---|---|
| § | U+00A7 | SECTION SIGN | 8752 | intentional |
| — | U+2014 | EM DASH | 5612 | intentional |
| → ← ↔ | U+2192/2190/2194 | ARROWS | 772/6/18 | intentional |
| ≤ ≥ ≠ ≡ ≈ ≫ | U+2264/2265/2260/2261/2248/226B | RELATIONS | 329/196/47/19/2/1 | intentional |
| ∧ ∨ ¬ | U+2227/2228/00AC | LOGICAL | 317/78/96 | intentional |
| ⇒ ⇐ ⇔ ⟹ ⟺ ↦ | U+21D2/21D0/21D4/27F9/27FA/21A6 | DOUBLE ARROWS | 150/6/9/2/5/1 | intentional |
| – … · ′ ‑ “ ” | U+2013/2026/00B7/2032/2011/201C/201D | PUNCT | 143/61/70/67/**1**/4/4 | **U+2011 = finding** |
| − × ± ∈ ∩ ∅ ⊆ ⊕ ∀ Σ β ₀ | misc math | — | 138/45/5/36/30/9/3/3/1/3/3/3/1 | intentional |

**Scripts present: LATIN, COMMON (math/punctuation), GREEK (Σ ×3, β ×3 — used as symbols,
not as Greek text).**
**Scripts absent: CYRILLIC = 0 · GEORGIAN = 0 · THAI = 0 · HEBREW/ARABIC = 0 · HIRAGANA/KATAKANA/HANGUL = 0 · CJK UNIFIED IDEOGRAPHS = 0 · CJK PUNCTUATION = 0.**

Per-file non-ASCII totals: Block 2850 · LQSupport 294 · LSQParentCL 1470 · RAR 435 · RAW 757 ·
LRQ 1086 · LoadUnit 1090 · MergeBuffer 985 · PSQ 1824 · StoreSetCL 1090 · StoreUnit 1398 ·
TestbenchInjection 785 · VectorLSQ 1204 · VLQ 359 · VSQ 1418.

### 2.2 The one homoglyph

**A10-M1 · M · `LSQv2_TestbenchInjection_Spec.md:125`**
Evidence — the ruling identifier is written with U+2011 NON-BREAKING HYPHEN, not U+002D:

```
4. **Counters:** … plus the Gate-2 ru…  **`data_ready_frontier_sample`** (**NEW — R1/G‑L11:
   the FIFTH VSQ-id prefix pointer.** ADR …
                                              ^^ U+2011
```

Verified: `unicodedata.name` = NON-BREAKING HYPHEN; exactly 1 occurrence in the whole corpus
(all other 14 files use U+002D in the same identifier — `g-L11` occurs 4× as ASCII at
VectorLSQ:242, VSQ:299, TB:137 and LRQ §8). Consequence that makes this more than cosmetic:
this spec set performs its own hygiene by grep (see §8), and a grep for `G-L11` over
`TestbenchInjection` returns **0** — the file's own census mechanism cannot see the ruling it
states. Inside a normative sentence (a "NEW" obligation for a counter), not in a comment.

### 2.3 Placeholder residue

| Pattern | Hits | Sites |
|---|---|---|
| `hy_place`, `hy_*` | **0** | — |
| `{{` / `}}` | **0** | — |
| `<placeholder>` | **0** | — |
| `TODO` | **0** | — |
| `FIXME` | **0** | — |
| `XXX` | **0** | — |
| `TBD` | **3** | Block:133, LSQParentCL:181, StoreSetCL:220 |
| `<block>` / `<name>` / `<BlockName>` | **0** | — |
| `{PascalCase}` brace placeholders | 0 real — 3 hits are payload notation (`{data}` at LoadUnit:103/180, `ss_dep{sq_idx}` at VSQ:165) | not residue |

**A10-m7 · m · `TBD` ×3.** All three are phrased as *closed* history, not as open slots, so no
implementer would read them as real content:
- `LSQv2_Block_Spec.md:133` — `| MaxThreads | config (P.MaxThreads); value = 1 …` (the word
  TBD sits in the "declared not owned here" tail; the value **is** given as 1).
- `LSQv2_LSQParentCL_SubBlock_Spec.md:181` — "**ADR §17 `g-3` — RULED; the former "value TBD"
  is closed**" — a supersession note, and the value (`NSQSize = MaxFlowNum = 16`) is given.
- `LSQv2_StoreSetCL_SubBlock_Spec.md:220` — "the "default TBD at parameterization" that Block
  §2.3 and this file used to carry is **discharged**" — again a supersession note, with the
  discharged value (`bit 9 of slvpredctl (0x5C2), reset 0`).

Severity m, not M: each is accompanied by the resolved value.

---

## 3. English-substitution defects

**N/A — no substrate.** The defect class ("a long Chinese deliverable shipping an English word
where a Chinese one belongs") requires Chinese prose. This corpus contains **0 CJK Unified
Ideographs and 0 CJK punctuation codepoints** (§2.1): all 15 files are written in English, per
`_TEMPLATE_CL_Block_Spec.md:22` ("Language: English, present tense, normative mood").

**Coverage stated rather than exhaustive-prose:** I did not read all 4238 lines word by word.
I verified non-CJK-ness exhaustively by codepoint census (17 045 non-ASCII occurrences
classified individually), which is a complete proof that no Chinese/English mixing site can
exist. I additionally read in full: the preamble + §0 of all 15 files, and all of
`LSQv2_LQSupport_SubBlock_Spec.md` (164 lines) as an end-to-end prose sample. **Finding: none.**

(Adjacent observation, not a defect: the prose is consistently normative — "X reads / buffers /
commits" — matching template rule 5.)

---

## 4. Dangling references

Method: heading-derived section sets per file; every `{Alias} §n.n` and bare `§n.n` resolved
against the target file's set; `{Alias}` resolved through the family alias map
(Block/PSQ/VSQ/VLQ/LRQ/RAR/RAW/LoadUnit/StoreUnit/VectorLSQ/MergeBuffer/StoreSet(CL)/parent/
LQSupport/Testbench…). Bare refs with `n ≥ 10` or a top-level letter suffix (`6a`, `7a`, `2a`,
`5b`) are ADR 0043 sections, not spec sections, and were excluded.

| Metric | Count |
|---|---|
| `§` references checked against in-set targets | **6532** |
| `§` references excluded as external (ADR 0043 `§nn`, XS `§n`) | 2207 |
| **Dangling in-set `§` references** | **0** |
| Relative markdown links checked | 92 |
| **Dead link targets** | **1** |
| `History` / `Changelog` / `Revision` headings | 0 |

**A10-m3 · m · `LSQv2_VectorLSQ_SubBlock_Spec.md:247` — dead link.**
```
both present at [LSQParentCL §1.2b W18a/W18b](LSQv2_LSQParentCL_SubBlock_Spec.md:74–75)
                with the state row at its §2 `state_pending_lq`.
```
The link target embeds a line range (`…md:74–75`, en-dash U+2013), so the path
`LSQv2_LSQParentCL_SubBlock_Spec.md:74–75` does not exist on disk → the only pointer to the
W18a/W18b home for this normative obligation renders as a broken link. Verified:
`os.path.exists` false for the full string, true for the bare filename. Severity m: the file
exists and the reader can find it; only the resolver fails.

Worst *near*-misses (all resolve, listed because they are the fragile ones):
- `LSQv2_Block_Spec.md:419–423` — five `§13` refs inside the sub-block map table are ADR 0043
  §13, visually indistinguishable from the Block spec's own §13 (which does not exist; the Block
  spec ends at §9). A reader resolving "§13" against the Block spec finds nothing.
- `LSQv2_StoreSetCL_SubBlock_Spec.md:10/12/19/45/46/76/190` — 9 `§9` refs, all ADR 0043 §9;
  `LSQv2_StoreSetCL` has no §9 of its own.
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md:138`, `LRQ:6/198`, `LoadUnit:233` — XS `§9.x` refs
  (external XiangShan spec), correctly prefixed but unresolvable from this tree.

---

## 5. Self-containment gaps

Per-file preamble check (does it open with identity/role + state what it defers to?):

| File | Identity/role in preamble | States what it defers to | Verdict |
|---|---|---|---|
| Block_Spec | yes (:13, one paragraph + "Self-contained: every rule … is stated here or in one of the 14 sub-block / injection specs (§4)") | yes (:13 + §4 sub-block map, :95 deferred-to-future table) | **OK** |
| LQSupport | yes (:11) | yes — **explicitly declines**: "this file makes NO self-containment claim; it is a parts library" + "terms … are **Block §0's** (concepts and invariants, part of this spec by inclusion)" | **OK (declared)** |
| LSQParentCL | yes (:9) | yes (children named, Block §4 map rows 4–15) | OK |
| RAR / RAW / LRQ / LoadUnit / PSQ / StoreUnit / VLQ / VSQ | yes (:9–:12 each) | yes — Block §2 for sizes, Block §0 for cross-cutting | OK |
| MergeBuffer / StoreSetCL / VectorLSQ / TestbenchInjection | yes | yes | OK |

Two material gaps:

**A10-M7 · M · `is_before` / `is_not_before` / `is_after` used without pointing at their sole definition.**
`LSQv2_Block_Spec.md:58` declares itself the *only* home:
> "(MC-11 — this row is the set's ONLY definition; ~71 uses set-wide … used at RAR §3.1/§3.3/§3.5,
> LRQ §3.2 and StoreSetCL §3.4 and **defined nowhere else**)."

Measured distribution (56 uses outside the Block spec):

| File | `is_before` | `is_not_before` | `is_after` | inline/near pointer to Block §0 |
|---|---|---|---|---|
| Block_Spec | 19 | 28 | 6 | n/a (home) |
| LSQParentCL | 1 | 6 | 0 | 0/7 |
| LoadQueueRAR | 2 | 1 | 11 | 3/14 (lines 73, 110, 154) |
| LoadQueueRAW | 18 | 11 | 10 | 1/39 (line 110) |
| LoadQueueReplay | 5 | 15 | 1 | 1/21 (line 131) |
| LoadUnit | 0 | 4 | 0 | **0/4** |
| MergeBuffer | 0 | 0 | 0 | — |
| PSQ | 2 | 4 | 2 | 0/8 |
| StoreSetCL | 0 | 4 | 3 | 1/7 (line 17) |
| StoreUnit | 0 | 0 | 1 | **0/1** |
| TestbenchInjection | 0 | 1 | 0 | **0/1** |
| VectorLSQ | 0 | 0 | 0 | — |
| VLQ | 0 | 3 | 0 | 1/3 (line 117 — "**`is_not_before` is Block §0's predicate (MC-11 — cited, not redefined)**") |
| VSQ | 1 | 6 | 0 | 0/7 |
| LQSupport | 0 | 1 | 0 | 0/1 |

**51 of 56** uses carry no pointer. The one correct form is VLQ:117. Worst cases:
`LSQv2_LoadUnit_SubBlock_Spec.md:141` (`aq_class ∧ ¬is_not_before(drain_frontier, sq_snap)` —
a verdict expression whose operand order the Block spec explicitly warns is "the thing an
implementer gets backwards") and `LSQv2_LoadQueueRAW_SubBlock_Spec.md:102`
(`is_not_before(visibility_frontier, entries[i].sq_snap)`). Both are load-bearing ordering
predicates used with no definition and no pointer. Severity M (self-containment failure),
not B, because the definition does exist one file away.

**A10-M8 · M · a parameter used with no value: `ls_insts[]` depth (4 sites).**
- `LSQv2_Block_Spec.md:177` — "**`ls_insts[]`** (bounded by the in-flight vector-**instruction**
  count; **the exact value is an open parameterization item**)" and the two size columns read
  "**NOT a fixed constant — see the cell**".
- `LSQv2_Block_Spec.md:195` — `8 / *(open — see §2.2)*` in all three config columns.
- `LSQv2_Block_Spec.md:225` — `MinimalLsqV2Config` lists `VStdEntries=8` but says "`ls_insts[]`,
  whose exact depth is an open parameterization item".
- `LSQv2_Block_Spec.md:238` — "the depth is an **open parameterization item** and no equality is
  claimed for it".

Partially mitigated: `:238` supplies a dispatch-time gate in place of a number, so the structure
is implementable-but-unsized. Still, §7's own sizing-equality test (`:578`) explicitly *drops*
the assertion for this table, so nothing machine-checkable pins it. One other near-miss:
`LSQv2_Block_Spec.md:133` declares `MaxThreads` "not owned here" but does give `value = 1`, and
`LSQv2_LSQParentCL_SubBlock_Spec.md:181` gives `NSQSize = MaxFlowNum = 16` — both fine.

**Non-findings worth recording:** every sub-block that needs a size points at Block §2
(e.g. `LRQ:20` "`LRQSize = 120` parity, 24 scaled (Block §2.2/§2.4)"), and the Block spec
forbids local constants outright (`Block:115` "No `LSQv2_*` spec may define a local
capacity/width constant"). So the constant-valuelessness is confined to A10-M8.

---

## 6. Template compliance matrix

Template roles: **§0** concepts+invariants · **§1** interfaces · **§2** internal state ·
**§3** functionalities · **§4** timing · **§5** data flows (Variant B: Simplifications) ·
**§6** FSM (Variant B: none unless FSM owned) · **§7** parameters · **§8** CL conventions.

Legend: ✅ present with the template's role · 🔁 present under a different number ·
➖ present but role differs · ❌ absent · — not applicable to the variant.

| File | §0 | §1 | §2 | §3 | §4 | §5 | §6 | §7 | §8 | verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| **Block_Spec** | ✅ 0 Concepts & Invariants (I1–I19) | ❌ §1 = Scope and Role; interfaces at §3 | ❌ §2 = Parameters & Config; state folded | ❌ §3 = External Interface Contract | **❌ no Timing section at all** | ❌ §5 = memoryType classifier; flows at §6 | ❌ §6 = End-to-end Flows (**no FSM**) | ❌ §7 = Validation & Cutover Gate | ❌ §8 = v1 Delta; CL conventions at §9 | **M — A10-M5** |
| LQSupport | ➖ 0 Inherited Frozen Decisions | ✅ 1 Interfaces | ✅ 2 Internal State | ✅ 3 Functionalities | ✅ 4 Timing | ✅ 5 Simplifications & Out of Scope | 🔁 6 Test Obligations (no FSM owned) | 🔁 7 v1 Delta (= template §9.3) | 🔁 8 Open Items | compliant (Variant B) |
| LSQParentCL | ➖ | ✅ | ✅ | ✅ | ✅ | ✅ | 🔁 | 🔁 | 🔁 | compliant (Variant B) |
| LoadQueueRAR | ➖ | ✅ | ✅ | ✅ | ✅ | ✅ | 🔁 | 🔁 | 🔁 | compliant |
| LoadQueueRAW | ➖ | ✅ | ✅ | ✅ | ✅ | ✅ | 🔁 | 🔁 | 🔁 | compliant |
| LoadQueueReplay | ➖ | ✅ | ✅ | ✅ | ✅ | ✅ | 🔁 | 🔁 | 🔁 | compliant |
| LoadUnit | ➖ | ✅ | ✅ | ✅ | ✅ | ✅ | 🔁 | 🔁 | 🔁 | compliant |
| MergeBuffer | ➖ | ✅ | ✅ 2 Slot State | ✅ | ✅ | ✅ | 🔁 | 🔁 | 🔁 | compliant |
| PhysicalStoreQueue | ➖ | ✅ | ✅ | ✅ | ✅ | ✅ | 🔁 | 🔁 | 🔁 | compliant |
| StoreSetCL | ➖ | ✅ | ✅ | ✅ | ✅ | ✅ | 🔁 | 🔁 (+7.1 Current rules) | 🔁 | compliant |
| StoreUnit | ➖ | ✅ | ✅ | ✅ | ✅ | ✅ | 🔁 | 🔁 | 🔁 | compliant |
| VectorLSQ | ➖ | ✅ | ✅ | ✅ | ✅ | ✅ | 🔁 | 🔁 | 🔁 | compliant |
| VirtualLoadQueue | ➖ | ✅ | ✅ | ✅ | ✅ | ✅ | 🔁 | 🔁 | 🔁 | compliant |
| VirtualStoreQueue | ➖ | ✅ | ✅ | ✅ | ✅ | ✅ | 🔁 | 🔁 | 🔁 | compliant |
| **TestbenchInjection** | ➖ | **❌** §1 = RAR Release Injector | **❌** §2 = PMA Injection | **❌** §3 = Vector Uop Stub | **❌** §4 = Responder Obligations | ✅ 5 Determinism | 🔁 6 Test Obligations | 🔁 7 v1 Delta | 🔁 8 Open Items | **M — A10-M6** |

Ordering: **0 duplicate section numbers and 0 heading-level skips in all 15 files.** One
subsection ordering nit (§9, A10-m2).

Missing template call-outs (Variant B requires them):

| Required call-out | Files with it | Files without |
|---|---|---|
| `> **Latency rationale:**` per interface subsection | 9 (RAR, RAW, LRQ, LoadUnit, PSQ, StoreUnit, TB, VLQ, VSQ) | 6 (Block, LQSupport, LSQParentCL, MergeBuffer, StoreSetCL, VectorLSQ) — m, not flagged individually: all 6 carry the timing in §4 latency tables instead |
| §2 closes with the state-mutation-discipline call-out | 10 (Block:739, LQSupport:83, LSQParentCL:103, RAR:80, RAW:86, LRQ:40/86/100, LoadUnit:109, StoreUnit:105, VLQ:72, VSQ:90/104/120) | **5** — MergeBuffer, PSQ, StoreSetCL, TestbenchInjection, VectorLSQ → **A10-m4** |
| §1 ends with an explicit `CallerIfcCL Outputs` subsection | **15/15** (spelled "CallerIfcCL outputs" in 6) | none |
| Traceability line citing gem5 C++ or XiangShan source | 10 (Block, LQSupport, LSQParentCL, RAR, RAW, LRQ, PSQ, TB, VLQ, VSQ) | **5** — LoadUnit, MergeBuffer, StoreSetCL, StoreUnit, VectorLSQ (0 occurrences of `gem5` *and* 0 of `XiangShan` in each) → **A10-m5** |
| `\| Concept \|` table | 1 (Block) | 14 sub-blocks → folded into §0; see A10-m8 |
| `Complete Transition Table` | **0/15** | all — no file owns a state FSM to tabulate; LRQ/PSQ entry FSMs live inline in §2/§3 per Variant B rule 6. Noted, not flagged. |

**A10-M5 · M · `LSQv2_Block_Spec.md` permutes all nine template roles and omits §4 and §6.**
Verified by heading enumeration (`:28, 86, 113, 255, 411, 436, 487, 551, 603, 735`). The file
is internally consistent, self-documenting and is the family's authority — and all 14 siblings
follow the same house scheme, so this is a deliberate scheme rather than drift. It is still a
template failure on two counts that matter: (i) **there is no Timing section anywhere in the
Block spec** — no CL layer mapping, no per-cycle phase ordering, no operation-latency table, no
critical paths (`@update_ff` appears twice in 747 lines); (ii) **no FSM section**, although the
template's Variant A requires one. Rated M, not B: no implementer is blocked, because the
sub-blocks carry their own §4 Timing and the Block spec's §6 flows carry cycle annotations.

**A10-M6 · M · `LSQv2_TestbenchInjection_Spec.md` has none of §1–§4.** Its §1–§4 are
"RAR Release Injector / PMA Injection / Vector Uop Stub / Responder Obligations" (`:30, 46, 58,
118`). It is an injection spec rather than a block spec, so the mismatch is defensible — but it
ships in the same `LSQv2_*_Spec.md` family with the same §0/§5/§6/§7/§8 skeleton, so a reader
applying the family convention will look for Interfaces/State/Functionalities/Timing and not
find them. Rated M with the note that re-titling the file out of the `*_Spec.md` family (or
renumbering to §10–§13) would resolve it.

---

## 7. Change-history residue

Standard: no change history; a superseded passage keeps a **one-line** supersession note only.

### 7.1 Marker census

| File | supersession-marker occurrences¹ | lines >300 chars carrying one |
|---|---|---|
| LSQv2_Block_Spec.md | 239 | 120 |
| LSQv2_PhysicalStoreQueue_SubBlock_Spec.md | 181 | 77 |
| LSQv2_LSQParentCL_SubBlock_Spec.md | 143 | 62 |
| LSQv2_VirtualStoreQueue_SubBlock_Spec.md | 139 | 69 |
| LSQv2_StoreUnit_SubBlock_Spec.md | 126 | 63 |
| LSQv2_VectorLSQ_SubBlock_Spec.md | 106 | 51 |
| LSQv2_StoreSetCL_SubBlock_Spec.md | 94 | 42 |
| LSQv2_LoadQueueReplay_SubBlock_Spec.md | 77 | 43 |
| LSQv2_MergeBuffer_SubBlock_Spec.md | 73 | 43 |
| LSQv2_LoadUnit_SubBlock_Spec.md | 55 | 34 |
| LSQv2_LoadQueueRAW_SubBlock_Spec.md | 46 | 25 |
| LSQv2_LoadQueueRAR_SubBlock_Spec.md | 41 | 17 |
| LSQv2_TestbenchInjection_Spec.md | 33 | 17 |
| LSQv2_VirtualLoadQueue_SubBlock_Spec.md | 27 | 13 |
| LSQv2_LQSupport_SubBlock_Spec.md | 16 | 9 |
| **TOTAL** | **1396** | **685** |

¹ `SUPERSEDED|superseded|supersedes|AMENDED|amended|STRUCK|struck|CLOSED|TOMBSTONE|DELETED|
deleted|RETIRED|retired|no longer|formerly|previously|used to|moved from|renamed|LANDED|landed`

### 7.2 §8 "Open Items" — tombstone registers

**A10-M2 · M.** 14 of 15 files carry a `## 8. Open Items` (the Block spec's §8 is "v1 Delta and
Retirement", a different role). Their content is dominated by resolved items kept as
tombstones — i.e. change history with the resolution attached.

| File | §8 span | lines | bullets | tombstone markers |
|---|---|---|---|---|
| LSQv2_LSQParentCL_SubBlock_Spec.md | 256–281 | 26 | **24** | 30 |
| LSQv2_VirtualStoreQueue_SubBlock_Spec.md | 304–323 | 20 | **18** | 19 |
| LSQv2_StoreSetCL_SubBlock_Spec.md | 217–234 | 18 | **16** | 15 |
| LSQv2_PhysicalStoreQueue_SubBlock_Spec.md | 341–357 | 17 | **15** | 21 |
| LSQv2_MergeBuffer_SubBlock_Spec.md | 219–234 | 16 | **10** | 11 |
| LSQv2_VectorLSQ_SubBlock_Spec.md | 241–252 | 12 | **10** | 12 |
| LSQv2_StoreUnit_SubBlock_Spec.md | 294–305 | 12 | **10** | 10 |
| LSQv2_TestbenchInjection_Spec.md | 170–176 | 7 | 5 | 6 |
| LSQv2_LoadQueueReplay_SubBlock_Spec.md | 249–255 | 7 | 5 | 5 |
| LSQv2_LoadUnit_SubBlock_Spec.md | 300–305 | 6 | 4 | 4 |
| LSQv2_LQSupport_SubBlock_Spec.md | 158–164 | 7 | 3 | 3 |
| LSQv2_LoadQueueRAW_SubBlock_Spec.md | 211–217 | 7 | 1 | 5 |
| LSQv2_LoadQueueRAR_SubBlock_Spec.md | 190–192 | 3 | 0 | 0 |
| LSQv2_VirtualLoadQueue_SubBlock_Spec.md | 194–196 | 3 | 0 | 0 |
| **TOTAL** | | **160** | **121** | **141** |

Worst three:
- **`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:341–357`** — 15 bullets, every one a
  `~~[g-n]~~ — CLOSED (ADR §xx)` entry. e.g. `:355` "**~~[PSQ-17 / `[g-22]`]~~ — CLOSED by ADR
  §14 F1-B; the id is RENUMBERED.** … The gap id `[g-22]` previously allocated here is
  **retired from this file**" — a disposition log about a flag id, not a rule.
- **`LSQv2_LSQParentCL_SubBlock_Spec.md:256–281`** — 24 bullets; `:274` "**ATTESTED here by the
  new `W4b`" and `:276` are rulings-then-history bundles.
- **`LSQv2_MergeBuffer_SubBlock_Spec.md:219–234`** — 10 numbered items, introduced by two
  framing sentences of pure history: `:221` "**No genuine open architect ruling remains in this
  file.** Items **9** and **10** … are **RULED by ADR §20** and are now their tombstones below"
  and `:223` "**The `[g-*]` grill closed this file's open list (ADR §16 `g-V6`; §17 …,
  2026-10-06).** … items 1–5 below are their **TOMBSTONES**". The heading itself carries the
  change-history marker: "## 8. Open Items (register — all closed by ADR §16–§18 unless noted)".

### 7.3 Inline supersession notes far exceeding one line

**A10-M3 · M.** 685 lines longer than 300 characters carry a supersession marker; 56 of those
are actual `SUPERSEDED`/`AMENDED` anchors. Worst (measured line length in characters):

| File:line | len | opening |
|---|---|---|
| `LSQv2_Block_Spec.md:49` | **4094** | `| **VSQ-id frontiers** | The **five** ordering frontiers … **AMENDED by the §14 G-3 AMENDMENT — the SETTLED ESCAPE:** …` |
| `LSQv2_Block_Spec.md:177` | 3370 | `| VectorLSQ **instruction** record table | **`ls_insts[]`** (… open parameterization item) | **NOT a fixed constant** …` |
| `LSQv2_Block_Spec.md:505` | 2278 | `4. **Retire (R1 … the gate AMENDED by §13 R5):** …` |
| `LSQv2_Block_Spec.md:532` | 2278 | `2. Issue/STA: `execute_vec_store` (… ADR §20 M4 …)` |
| `LSQv2_LSQParentCL_SubBlock_Spec.md:123` | 1874 | `| 3 | PSQ (+ORB) | **the whole cancel IS this row** (M13 — the v1 positional "keep-window" is STRUCK …)` |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:134` | 1344 | `**Slot bound — superseded by the per-cflow ruling (§20 M6).** ~~The `slots` payload is bounded by …~~ **STRUCK (ADR §20 M6).** …` |

A 4094-character table cell whose supersession note is one clause among many is not a one-line
supersession note; a reader cannot tell which clauses are live.

### 7.4 Narrative revision markers

| Pattern | Hits | Worst examples |
|---|---|---|
| `previously` | **28** | `LSQv2_LoadQueueReplay_SubBlock_Spec.md:117` "**This section previously stated the I18 load-completion gate (F1-1/H8). That gate is STRUCK**" — a 545-char paragraph; `LSQv2_LoadQueueRAR_SubBlock_Spec.md:35` "this file previously carried `RarIdxW = ceil(log2(RARSize))`"; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:357` "This note previously claimed … **Every clause is false at HEAD**" |
| `formerly` / `former` | 192 (3 as `formerly`) | `LSQv2_TestbenchInjection_Spec.md:18`, `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:196` "the cross-family notes this register **formerly** carried as "two residuals" are resolved, not open" |
| `moved from` | 1 | `LSQv2_Block_Spec.md:407` — inside the authority-order note |
| `was renamed` / `renamed from|to` | 4 | `LSQv2_VectorLSQ_SubBlock_Spec.md:60`, `LSQv2_TestbenchInjection_Spec.md:168` |
| `used to be` | 0 | — |
| `no longer` | 69 | spread across §0/§7/§8; e.g. `LSQv2_Block_Spec.md:53` "`uop_id` is NO LONGER the VectorLSQ record's key" |
| dated edit note `(2026-…)` inside a section | **6** | see A10-M9 |
| `History` / `Changelog` / `Revision` heading | **0** | none — no file carries a literal revision log |

**A10-M9 · M · dated edit notes inside normative sections — 6 sites.**
- `LSQv2_Block_Spec.md:17` — `(2026-10-04, Q1–Q40)` (preamble; acceptable as an ADR date, but it is an edit note)
- `LSQv2_Block_Spec.md:153` — `(2026-10-07)` inside §2.1's parameter table
- `LSQv2_LSQParentCL_SubBlock_Spec.md:21` — `(2026-10-04, Q1–Q40)` inside **§0**
- `LSQv2_VectorLSQ_SubBlock_Spec.md:235` — `(2026-10-07)` inside §7
- `LSQv2_VectorLSQ_SubBlock_Spec.md:243` — `(2026-10-07)` inside §8
- `LSQv2_VectorLSQ_SubBlock_Spec.md:245` — `(2026-10-07)` inside §8

(The template *does* sanction dated rulings — `(normative; user ruling YYYY-MM-DD)` — so these
are borderline; they are listed because they sit inside normative bodies rather than in a
ruling citation.)

**A10-M10 · M · `previously`/`formerly`/`moved from`/`renamed` narrative — 36 sites** (28 + 3 +
1 + 4). Worst single: `LSQv2_LoadQueueReplay_SubBlock_Spec.md:117`, where an entire
section-opening paragraph narrates what the section used to say before giving the replacement.

---

## 8. Attestation residue

ADR §20's closing process ruling orders in-spec `grep = 0 / verified` style attestations
**deleted rather than re-certified**.

Literal patterns, all measured:

| Pattern | Hits |
|---|---|
| `grep = 0` / `grep=0` | **0** |
| `attest` / `attestation` | **0** |
| `census: 0` / `0 hits` / `0 matches` | **0** |
| `已核验` / `核验` | **0** |
| `verified` | 8 (all prose: "adversarially verified", "`grep`-verified", "LANDED (verified there)", "verified in the sibling this session", "Other verified defects fixed", "verified-defect table", "CONFIRMED consistent, recorded not flagged") |

**No literal stamp survives. But 41 lines / 12 files carry a semantic survivor — a recorded
scan, hit-count or measurement about the spec text itself.**

**A10-M4 · M.** Grouped, with the measured survivors:

*grep-count attestations (29 lines):*
- `LSQv2_Block_Spec.md:65` — "*Check:* grep audit — the only numeric literals are in §2 tables"
- `LSQv2_Block_Spec.md:393` — "**`grep stale_epoch` in the PSQ is 0** because that state is genuinely not there"
- `LSQv2_Block_Spec.md:573` — "**`grep UnalignQueue` in live code = 0**"
- `LSQv2_Block_Spec.md:696` — "the §7 sweeps stated as hit-count greps (`LqIdxW`/`bank map` = 0 …), **both false (35 and 6)**"
- `LSQv2_LSQParentCL_SubBlock_Spec.md:66` — "**`grep UnalignQueue\|uq_pending\|xhold` in this file = 0 live mechanisms**" (sits *inside* the W11 row of the §1.2b wiring table)
- `LSQv2_LSQParentCL_SubBlock_Spec.md:123` — "`grep psLsElem` in the VSQ = 0"
- `LSQv2_LSQParentCL_SubBlock_Spec.md:275` — "**`grep stale_epoch` in the PSQ = 0**"
- `LSQv2_LoadQueueRAR_SubBlock_Spec.md:188` — "None has a RAR-side mechanism site — **`grep`-verified**"
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md:118` — "PSQ §3.9: **`grep pc` = 0**"
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md:209` — "`grep`-verified"
- `LSQv2_LoadQueueReplay_SubBlock_Spec.md:69` — "`grep -c reissue` over the parent's W-row table is 0"
- `LSQv2_LoadQueueReplay_SubBlock_Spec.md:208`, `:218` — "grep-level assert"
- `LSQv2_MergeBuffer_SubBlock_Spec.md:217` — "(`unalign`/`uq` greps hit only ADR §7's …)"
- `LSQv2_MergeBuffer_SubBlock_Spec.md:231` — "**`grep -in 'unalign|uq_|uq\b'` over the whole file returns zero hits** to the deleted structure"
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:284` — "grep the parent's publication table for a guard row = 0"
- `LSQv2_StoreSetCL_SubBlock_Spec.md:126` — "the earlier claim … was **false** — `st_addr_ready_ptr` has **3** surviving occurrences"
- `LSQv2_StoreSetCL_SubBlock_Spec.md:158` — "a reader grepping for the gate finds this section cited by …"
- `LSQv2_StoreUnit_SubBlock_Spec.md:53` — "**Check performed, stated as required:** `grep ssid` over this spec returns this row, §1.2's callee row and §3.2 #1c"
- `LSQv2_StoreUnit_SubBlock_Spec.md:241` — "assert `grep UnalignQueue` in live code = 0"
- `LSQv2_TestbenchInjection_Spec.md:18` — "**`grep G-1|G-3|G-12` in this file returned 0 before it**"
- `LSQv2_TestbenchInjection_Spec.md:20`, `:23` (×3), `:168` (×3), `:173` — "`grep UnalignQueue` in this file = deletion notes only" and variants
- `LSQv2_VectorLSQ_SubBlock_Spec.md:17`, `:183` — "(Block §2 grep audit)" / "(I2 grep audit)"
- `LSQv2_VectorLSQ_SubBlock_Spec.md:186` — "a grep-level assertion over the record's field list"

*verified / re-measured stamps (12 lines):*
- `LSQv2_Block_Spec.md:78` — "adversarially verified across every legal RVV mode"
- `LSQv2_Block_Spec.md:592`, `:593` — "**the measured status, RE-MEASURED against the current file (R2 `BLK-07`)**"
- `LSQv2_Block_Spec.md:696` — "counts re-measured per R2 `BLK-07`"
- `LSQv2_Block_Spec.md:599` — "**Hygiene:** CRLF = 0 on every file; det=1 always" (→ also A10-m6)
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md:213` — "the sibling-file residual it named has since **LANDED (verified there)**"
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md:215` — "has since landed — **verified in the sibling this session**"
- `LSQv2_LoadUnit_SubBlock_Spec.md:298` — "**Other verified defects fixed (not §14 rulings):** …"
- `LSQv2_StoreUnit_SubBlock_Spec.md:140` — "row O of its verified-defect table"
- `LSQv2_MergeBuffer_SubBlock_Spec.md:232` — "**CONFIRMED consistent, recorded not flagged**"
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:124` — "the parent's FF census must show zero credit FFs" (a test obligation, weakest of the set)

Files with **zero** attestation residue: `LSQv2_LQSupport_SubBlock_Spec.md`,
`LSQv2_VirtualLoadQueue_SubBlock_Spec.md`, `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`.

Note the self-referential hazard: `LSQv2_Block_Spec.md:589` argues that "a spelling grep proves
only that a string was renamed" and restates the sweeps as semantic assertions — yet `:592`,
`:593` and `:696` still record measured counts, and 26 other sites still record grep results.
The ruling was applied to §7 only.

---

## 9. Structural nits

| Check | Result |
|---|---|
| Fence parity (``` count per file must be even) | **15/15 even** — Block 6, LQSupport 2, all others 0 |
| Files not ending in a newline | **0** (15/15 end with `\n`) |
| Tabs | **0** in all 15 files |
| Trailing whitespace | **2 lines** — `LSQv2_LSQParentCL_SubBlock_Spec.md:153`, `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:237` (1 trailing space each) → **A10-m1** |
| Duplicate section numbers within a file | **0** in all 15 |
| Heading-level skips (h1→h3 etc.) | **0** in all 15 |
| Duplicate heading text | **0** |
| Tables with inconsistent column counts | **0** — 129 tables checked; the 3 rows flagged by raw-pipe count (`LSQParentCL:66`, `VSQ:40`, and the `LSQParentCL:250` 4-vs-3 case) all resolve once `\|` escapes are honoured. Verified individually: `LSQParentCL:66` has 7 raw pipes / 2 escaped → 5 effective (matches the 4-column mode); `VSQ:40` has 7 raw / 1 escaped → 6 effective (matches the 5-column mode). |
| Subsection ordering | **1** — `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`: `### 3.3b` at :151 precedes `### 3.3a` at :178 → **A10-m2** |

Findings:

- **A10-m1 · m · trailing whitespace ×2.** `LSQv2_LSQParentCL_SubBlock_Spec.md:153` and
  `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:237`, one space each. Verified by
  `len(l) != len(l.rstrip())`.
- **A10-m2 · m · subsection order.** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:151`
  (`### 3.3b The no-alias condition — the RING-DISTANCE BOUND`) appears before `:178`
  (`### 3.3a `sq_snap` (R1 …)`). Reading order is therefore b-then-a.
- **A10-m3 · m · dead link** (see §4).
- **A10-m4 · m · state-mutation-discipline call-out missing in 5 files** — MergeBuffer,
  PhysicalStoreQueue, StoreSetCL, TestbenchInjection, VectorLSQ. Template §2 / Variant B rule 4
  require §2 to close with it; 10 of 15 have it (e.g. `LSQv2_LQSupport_SubBlock_Spec.md:83`).
- **A10-m5 · m · gem5 / XiangShan traceability line missing in 5 files** — LoadUnit,
  MergeBuffer, StoreSetCL, StoreUnit, VectorLSQ (0 occurrences of either string in each).
  Template §C.10 requires the preamble to cite the source the block is derived from; the other
  10 files do.
- **A10-m6 · m · in-spec hygiene attestation** — `LSQv2_Block_Spec.md:599`
  "**Hygiene:** CRLF = 0 on every file; det=1 always." A measured-status line about the corpus
  inside a normative gate section; should be a gate condition, not a recorded result.
- **A10-m7 · m · `TBD` residue ×3** (see §2.3).
- **A10-m8 · m · no explicit "Block §0 — part of this spec by inclusion" statement in 13 of 14
  sub-blocks.** Only `LSQv2_LQSupport_SubBlock_Spec.md:11` states it ("the terms below … are
  **Block §0's** (concepts and invariants, part of this spec by inclusion)"). All 14 sub-blocks
  title §0 "Inherited Frozen Decisions (no re-litigation)" and reference Block invariants by
  bare id (`I2`, `I5`, `I11` …) without declaring the inclusion. The template sanctions
  inheritance "by explicit reference" — 13 files do it implicitly.

---

## Findings index

| ID | Sev | File:line | One line |
|---|---|---|---|
| A10-M1 | M | LSQv2_TestbenchInjection_Spec.md:125 | U+2011 non-breaking hyphen inside the normative identifier `G‑L11`; greps for `G-L11` cannot see it |
| A10-M2 | M | 14 files' §8 (worst PSQ:341–357) | "Open Items" are tombstone registers: 160 lines / 121 bullets / 141 tombstone markers |
| A10-M3 | M | worst LSQv2_Block_Spec.md:49 (4094 chars) | 685 lines >300 chars carry a supersession marker; 56 are `SUPERSEDED`/`AMENDED` anchors, none one-line |
| A10-M4 | M | 41 lines / 12 files (worst LSQParentCL:66) | Zero literal `grep = 0` stamps, but 29 semantic grep-count survivors and 12 verified/re-measured stamps |
| A10-M5 | M | LSQv2_Block_Spec.md:28/86/113/255/411/436/487/551/603/735 | All nine template roles permuted; **no §4 Timing and no §6 FSM** anywhere in the Block spec |
| A10-M6 | M | LSQv2_TestbenchInjection_Spec.md:30/46/58/118 | No §1 Interfaces / §2 State / §3 Functionalities / §4 Timing despite the `*_Spec.md` family skeleton |
| A10-M7 | M | worst LSQv2_LoadUnit_SubBlock_Spec.md:141, LSQv2_LoadQueueRAW_SubBlock_Spec.md:102 | `is_before`/`is_not_before`/`is_after` used 56× outside their sole home; 51 uses carry no pointer to Block §0 |
| A10-M8 | M | LSQv2_Block_Spec.md:177, :195, :225, :238 | `ls_insts[]` depth — "open parameterization item" / "NOT a fixed constant" at 4 sites; no sizing equality |
| A10-M9 | M | LSQv2_VectorLSQ_SubBlock_Spec.md:243, :245; Block:153; LSQParentCL:21 | 6 dated edit notes `(2026-…)` inside normative sections |
| A10-M10 | M | worst LSQv2_LoadQueueReplay_SubBlock_Spec.md:117 | 36 narrative revision markers (`previously` 28, `formerly` 3, `moved from` 1, `renamed` 4) |
| A10-M11 | M | LSQv2_StoreSetCL_SubBlock_Spec.md:126, LSQv2_Block_Spec.md:277, :293 | Attestation corrections kept as text: "the earlier claim … was **false** — `st_addr_ready_ptr` has **3** surviving occurrences" |
| A10-m1 | m | LSQv2_LSQParentCL_SubBlock_Spec.md:153; LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:237 | 2 trailing-whitespace lines |
| A10-m2 | m | LSQv2_VirtualStoreQueue_SubBlock_Spec.md:151 vs :178 | `### 3.3b` precedes `### 3.3a` |
| A10-m3 | m | LSQv2_VectorLSQ_SubBlock_Spec.md:247 | Link target `LSQv2_LSQParentCL_SubBlock_Spec.md:74–75` does not resolve |
| A10-m4 | m | MergeBuffer, PSQ, StoreSetCL, TestbenchInjection, VectorLSQ | §2 lacks the state-mutation-discipline call-out |
| A10-m5 | m | LoadUnit, MergeBuffer, StoreSetCL, StoreUnit, VectorLSQ | No gem5 / XiangShan traceability line |
| A10-m6 | m | LSQv2_Block_Spec.md:599 | "Hygiene: CRLF = 0 on every file" as a recorded measurement |
| A10-m7 | m | LSQv2_Block_Spec.md:133; LSQv2_LSQParentCL_SubBlock_Spec.md:181; LSQv2_StoreSetCL_SubBlock_Spec.md:220 | 3 `TBD` strings (all in supersession phrasing, values given) |
| A10-m8 | m | 13 of 14 sub-blocks' §0 | No explicit "Block §0 — part of this spec by inclusion" statement |

## Counts: B=0 M=11 m=8

**B = 0.** No file is unparseable: fence parity is even in 15/15, all 15 decode as UTF-8,
no CRLF corruption, every table column count is internally consistent once `\|` escapes are
honoured, and every placeholder-shaped string either does not occur or is accompanied by the
value it once stood for.

## Not verified / out of scope for A10

- **ADR 0043's own §-numbering** (the 2207 external `§nn`/`g-*`/`M*` references) — the ADR file
  exists on disk (`docs/superpowers/o3_execute/adr/0043-…md`, link resolves) but I did not open
  it, so 2207 references are *unresolved*, not *verified*.
- **Whether the 141 tombstone markers in §8 are factually correct** — only their presence,
  count and length were measured.
- **Semantic correctness** of any normative statement (other units' remit).
- **The XiangShan spec `§9.x` references** (LRQ:6, LRQ:198, RAW:138, LoadUnit:233) point outside
  this tree; not checked.
- **Prose coverage**: exhaustive for codepoints, line endings, fences, headings, tables, links
  and §-refs; **sampled** for prose (all 15 preambles + all 15 §0 sections + one complete file,
  `LSQv2_LQSupport_SubBlock_Spec.md`). §3's defect class is nonetheless settled by the zero-CJK
  census rather than by sampling.
