# LSQv2 Spec Set — Independent Comprehensive Review

**Date:** 2026-10-27
**Scope:** the 15 `src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md` files (1 Block spec + 13 sub-block specs + 1 injection spec)
**Baseline:** working tree at `ebe1f3920c` (`LSQv2: repair PSQ §6 test_data_only_placement truncation`)
**Reviewer stance:** independent. **No other reviewer's report was read** for this review — no file under `docs/reviews/` was opened, and no conclusion below is inherited from one. Every finding is derived from the spec text itself, plus mechanical censuses whose scripts and outputs are reproducible (listed in §2).
**Question asked:** is the set *consistent*, *clear*, *self-contained* and *logically coherent*; and is there *duplicated specification / redundant functionality* (including near-identical mechanisms that should be merged).

---

## 摘要(中文)

- **总体结论:机制内核是可靠的,但“零缺陷/零残留”不成立。** 15 份规格共 2.30 MB,我逐份通读 Block Spec 全文 + VectorLSQ 全文,其余 13 份做了 §0/§1/§2/§5/§8 全文 + 关键裁决 cohort 取证;另跑了 6 个机械普查(标题树、重复行、编码卫生、链接/锚点、废弃 token 残留、变更史密度)。
- **4 条阻塞级(B)**:① SQ-Q19 已删除的 `ls_insts[]` 仍在 6+ 份规格的规范性文字中存活,VLQ 甚至保留了 Block 已删除的 `ls_insts_free` 准入项(**直接矛盾**);② `uop_drained` 的 vec 载荷裁决只在 ~32 处中的 1 处落地(Parent/VSQ/PSQ/StoreSetCL 全是被 struck 的标量形式);③ W 行登记表有 4 种互相冲突的枚举,3 种是错的;④ `sc_rec` 轮询门的拼写:Block(词汇权威)写 PSQ 的 `addrValid`,机制宿主 StoreUnit 明令禁止读它并要求本地 `sc_rec.addr_valid`,StoreUnit 自己的 §4 又写回 `addrValid`。
- **9 条重要级(M)**:含“变更史内嵌于规范性正文”的量化证据(**509 处删除线 / 44 K 字符、215 条带日期的 amendment 注、2040 个作废类 token、§7+§8 占全集 18.5%**)、行号引用(`RAW:37`、`StoreSetCL:30`、`Block:519`…本集合自己已判定其中若干为陈旧/幻影)、`kind` 词表不在其声明的归属地、`VsIdxW` 废弃别名在年龄键宿主文件中是运作符号、`breaker` 未进 Block §3.1/§3.2 等。
- **冗余/重复**:核心模式是**“每条裁决 × N 个落点”的逐点重述**(`sq_snap` 373 次 / 15 文件,`sta_done` 201 次 / 15 文件,五前沿段落在 10 个文件),外加两级“裁决—落点”登记表、~10 条“登记式缺席”行、4 组刻意保留的别名家族(每组自带 2–4 行“单一归属地”声明)、以及一条裁决被 6 份规格分别列测试义务。**未发现**跨文件整段复制(逐行重复只有 19 组,且全部是表头/样板)。
- **建议**:改用 **per-ruling checklist**(裁决 → 必须出现的文件清单)交付,并把全部变更史外迁到单一 supersession 登记文档;先按裁决做 4 次跨文件清扫(ls_insts / uop_drained / W-row / sc_rec)。

---

## 1. Verdict

| Dimension | Verdict | Evidence |
|---|---|---|
| **Consistency** | **FAIL (4 blocking contradictions)** | B1–B4; each is a same-fact divergence between two files (or inside one file) |
| **Logical coherence** | **PASS with reservations** | the mechanism kernel (cflow / credits / ORB / five frontiers / `sta_done` / zero-participation / two-cflow cross-line / squash mark-and-drain) is coherent and complete; reservations are about *where* it is stated, not *whether* |
| **Self-containment** | **OVERSTATED** | the intro's "self-contained … a reader needs no v1 spec" is true for v1/XS but false for ADR 0043 §§14–§20 and 8+ neighbour specs (M8) |
| **Clarity** | **MIXED — degraded by history density and by mega-cells** | M6, M7, m5, m6 |
| **Duplication / redundancy** | **SIGNIFICANT, structural (not copy-paste)** | §6; metrics: `sq_snap` 373/15, `sta_done` 201/15, `is_frag1` 184/15, five-frontier paragraph in 10 files, §7+§8 = 18.5% of bytes |

Gate-style summary: **the set is implementable today, but not as a single source of truth** — a reader who trusts Block §2.2 and a reader who trusts VLQ §3.1 will build different admission logic; a reader who trusts ParentCL §1.2b and one who trusts Block §7 will build different W-row sets.

---

## 2. Method and evidence base

Reading: Block Spec (`LSQv2_Block_Spec.md`, 894 source lines) **in full**; `LSQv2_VectorLSQ` **in full**; for the remaining 13 files, §0 (Inherited Frozen Decisions), §1 (Interfaces), §2 (State), §5 (Out of scope) and §8 (Open Items) **in full**, plus targeted §3/§6/§7 extraction by cohort.

Mechanical censuses (scripts + outputs under `.workbuddy/tmp/`, all re-runnable):

| Script | Output | What it proves |
|---|---|---|
| `map_headings.py` | `map_headings.txt` | heading tree, section numbering, per-file skeleton |
| `dup_scan.py` | `dup_lines.txt` | 19 cross-file identical-line groups (all table heads/boilerplate); within-file dup counts |
| `hygiene.py` | `hygiene.txt` | CRLF=0, lone-CR=0, dead links=0, dead anchors=0, no homoglyphs, 2 trailing-WS |
| `token_census.py` / `token_contexts.py` | `token_census.txt`, `token_contexts.txt` | retired/renamed token residues, split normative vs strike/history |
| `cohorts.py` | `cohorts.txt` | per-ruling cross-file landing sentences (17 cohorts) |
| `wrows.py` / `wrow_count.py` | `wrows.txt` | W-row table = 45 rows, W1a–W1g + W2…W32; payload forms |
| `history_density.py` | `history_density.txt` | 509 strike spans / 44,203 struck chars / 215 dated amendment notes / 2,040 supersession tokens; §7+§8 = 423,622 B (18.5%) |

---

## 3. Blocking findings (B)

### B1 — `ls_insts[]` is still normative text in ≥6 files after SQ-Q19 eliminated it; VLQ contradicts Block §2.2 outright

**The set's own authority:** Block §2.2's SQ restatement (`LSQv2_Block_Spec.md:219`) — *"SQ-Q19 (2026-10-22): `ls_insts` is ELIMINATED … and the `ls_insts_free` admission conjunct is deleted with it."*

**Contradicting / surviving sites (non-strike, non-history text):**

| Site | Text | Class |
|---|---|---|
| `LSQv2_VirtualLoadQueue:90` | *"…**and the `ls_insts_free` term** — Block §0 I1/§2.2, the per-INSTRUCTION record gate"* | **direct contradiction** (keeps a gate Block deletes) |
| `LSQv2_LoadUnit:20` (§0) | *"the shape rides the PORT, not the VectorLSQ `ls_insts[]` record"* | record treated as existing |
| `LSQv2_LoadUnit:275` (§6) | *"the VectorLSQ instruction record (`ls_insts[]`) frees when the instruction's last load uop reaches …"* | normative lifetime statement for a deleted record |
| `LSQv2_StoreUnit:20` (§0), `:303` (§8) | *"the VectorLSQ `ls_insts[]` instruction record (ADR §20) …"* | normative |
| `LSQv2_TestbenchInjection:84` | *"…(the one the `ls_insts[]` record deliberately omits)"* | normative |
| `LSQv2_Block_Spec:857` (§8 note) | *"The `ls_insts[]` machinery's mechanism home is VectorLSQ §0/§2/§3.1–§3.3…"* | normative home claim |
| `LSQv2_VectorLSQ:224/:253/:263` | cite *"Block §2 `LsInstEntries` depth"* | **dangling**: no `LsInstEntries` row exists in Block §2.2 |

`VectorLSQ` itself is correctly re-based (its §2 state row, §3.2 #4, §3.3 #3, §6 `test_iq_entry_record.py` all say "the record is the IQ entry"); the residue is in its *consumers and cross-references*.

**Impact.** Two implementers — one following Block §2.2 + VectorLSQ, one following LoadUnit §0/§6, VLQ §3.1, StoreUnit §8 — disagree on (a) whether an LSQ-side per-instruction record exists, (b) whether the load admission conjunction has a record-depth term. The VLQ case is a behavioural divergence, not wording.

### B2 — the `uop_drained` vec-payload ruling landed at 1 of ~32 sites

**Authority:** Block §6.2 step 6 (`:586`) + the 2026-10-19 amendment (`:588`): `uop_drained` is now the **vec form** — one call/cycle carrying up to N `vsq_id`s, N = the PSQ pop rate; *"the scalar `(tid, vsq_id)` spelling is superseded"*.

**Actual spellings (mechanical count over the set):**

| Spelling | Sites |
|---|---|
| `uop_drained(tid, vsq_id)` (struck form) | Block `:853` (history row), **ParentCL ×7** (incl. the live **W20** row `:96`), **PSQ ×7** (§0 `:9`, §1.2 `:69`, §3.8 `:284`, §6 `:349`, §8 `:409/:433`), **VSQ ×10** (incl. the §1.1 *port row* `:52` and §2 `:95`), StoreSetCL ×7 |
| `uop_drained(tid, vsq_id[N])` (ruled form) | Block `:586` only; PSQ §3.5 (`:240`) describes the vec call in prose but its own rows print the scalar form |

**Impact.** (i) The set's own Gate-2 acceptance test (`wrow_census.py`) compares each W-row's backticked payload against the callee's port row — W20 (scalar) vs VSQ §1.1's port row (scalar) would "pass" while both contradict the PSQ producer and Block §6.2. (ii) The drain-rate property (N `vsq_id`s per call, `LRQSize`-style multi-entry) is unimplementable from the VSQ side as written.

### B3 — the W-row register has four mutually inconsistent enumerations; three are wrong

Mechanically, `LSQParentCL §1.2b` contains **45 rows: W1a–W1g + W2, W2a, W3…W32** (no gaps in 1..32; `W1` and `W6` are split into `W1a–W1g` / `W6a,W6b`).

Four places state the register:

| Site | Statement | Correct? |
|---|---|---|
| ParentCL §1.2b intro (`:62`) | "Rows **W1a–W1g, W2–W32**" | ✅ matches the table |
| ParentCL §6 `test_wrow_census.py` (`:313`) | "the census and the table list the **SAME 45 rows** (**W1a–W1g, W2–W25** …)" | ❌ 7+24 ≠ 45; stops at W25 |
| ParentCL §7 (`:317`) | "the **W1a–W1f, W2–W24** wiring table" | ❌ omits W1g; stops at W24 |
| Block §7 Gate-2 (`:679`) | "For each of Parent §1.2b's W-rows (**W1–W21**)" | ❌ bare `W1` does not exist; range stops at W21 |

**Impact.** Block §7's Gate-2 line is the *acceptance assertion* for a gate; it sweeps a range that covers 21 of 45 rows. ParentCL's own test row states an assertion (45 == W1a–W1g + W2–W25) that is false against its own table — so the census test as specified cannot pass.

### B4 — `sc_rec`'s poll gate: Block (the declared vocabulary authority) names the PSQ's `addrValid`; the mechanism home forbids it — and the home contradicts itself

- Block §0 `sc_rec` row (`:43–44`): *"`sc_rec[vsq_id] = {valid, addr_valid, …}` … the `sc_eval` armed-intent bit polled under `sc_rec.valid ∧ addrValid` (C-7)"* — **two spellings in one cell**, and `addrValid` is defined two rows earlier (`:50`) as the **PSQ entry flag**.
- StoreUnit (the home) §1.3 `:93`, §2 `:109`, §3.4 `:155`, §8 `:283`: the gate is the **local** `sc_rec.addr_valid`, *"both fields LOCAL to this block — the former `addrValid` read was an undeclared cross-child read of PSQ state"*, and §6 `:268` asserts *"the poll gate is LOCAL — assert it reads `sc_rec.valid ∧ sc_rec.addr_valid` and NOT the PSQ entry's `addrValid`"*.
- StoreUnit §4 timing row (`:238`): *"fires the first cycle `sc_rec.valid ∧ addrValid`"* — **contradicts its own §3.4/§6/§8**.

**Impact.** A reader implementing from Block §0 (the declared vocabulary authority) will wire a cross-child read of PSQ state that StoreUnit's own test explicitly fails; a reader implementing from StoreUnit §4 will do the same.

---

## 4. Major findings (M)

### M1 — VectorLSQ §1.3's port table row is stale relative to its own prose
`LSQv2_VectorLSQ:76` — *"`(tid, uop_id)` … the call sets **`sta_acked` and `std_trigger_delivered`** on the addressed record"*. Both fields and the record are deleted (Block §8 `:691`: *"the `sta_acked`/`std_trigger_delivered` flags were per-uop fields on the deleted record and are gone with it"*; SQ-Q19). The prose two paragraphs above (`:70`) says the opposite: *"no flag is stored here (SQ-Q19: there is no record to hold flags)"*.

### M2 — Block §8's §16/§17 sizing row contradicts Block §2.2 and §7
`LSQv2_Block_Spec:772` (the Sizing row): the per-instruction record's depth is *"`the `LsInstEntries` row = `ceil((VectorLsIqSize + NSQSize) / 2)`"*, and *"the VectorLSQ record is now the per-instruction `ls_insts[]`…"* — while Block §2.2 `:219` eliminates `ls_insts`, Block §7 `:704` **drops** the record-depth equality, and Block §8 `:854` says the same record is eliminated. `LsInstEntries` occurs exactly once in Block (this row) and three times in VectorLSQ (all tombstone notes) → **a dangling parameter name in the sizing table**.

### M3 — the `violation_signal` `kind` vocabulary is not in its declared home
I14 (Block `:99`) states *"§3.2 owns the `kind` semantics"*. Block §3.1's port row (`:339`) and §3.2 (`:364`) enumerate only `raw_nuke` (default) and `rar_flush_after`. The third value and the non-training rule live in ParentCL §0 (`:21`) and §3.5 #6 (`:224`): *"The `violation_signal` kind vocabulary is `{raw_nuke, rar_flush_after, breaker}` … A breaker presentation … is explicitly non-training (ADR §20 G-63)"*, mirrored in StoreSetCL §3.2 (`:100`). Block §3.6 mentions `breaker` once, in a different context. The port contract's own home is incomplete.

### M4 — E2 states a 6-field `translate_result`; the census home states 8
Block §3.3 (`:370`) shows `(tag, paddr, fault, l1_hit, l1_data, memory_type)` and only *narrates* the two later additions (`epoch`, `tlb_hint`); §3.1 (`:329`), which §3.3 itself names as the authoritative row, shows the eight-field form. An implementer reading E2 alone builds the pre-`tlb_hint`/`epoch` response — precisely the era the two rulings exist to close.

### M5 — the deprecated width alias `VsIdxW` is the operative symbol in the age-key home file
Block §2 (`:149`) declares `VsIdxW` a **DEPRECATED alias of `SQIdxW`** and *"NOT the age-key width"*. VSQ uses `m = VsIdxW + 2` as its working formula in **6 normative sites** (§1 preamble `:34`, §1.3 `:63`, §3.3b `:177`, §3.4 `:205` and `:207`, §6 `:277`, §7 `:282`); Block itself uses `VsIdxW` in §2's `LQIdW` row (`:147`) and §0's Space row (`:74`). 29 occurrences set-wide. Numerically harmless (`VsIdxW + 2 == VSQIdW`), but the deprecated alias is load-bearing in the one file that owns the age key, and §7's sweep (c) "declared-set equals used-set" is argued rather than true in spirit.

### M6 — change history is embedded in normative text at scale
Measured: **509 strikethrough spans (44,203 chars)**, **215 dated "amendment" notes** (`2026-10-XX amendment (C-xx)`), **2,040 supersession/closure tokens** (`STRUCK/SUPERSEDED/DELETED/RETIR/TOMBSTONE/CLOSED/RULED/…`), and **§7 + §8 = 423,622 bytes = 18.5% of the set** (Block §8 alone = 32.1% of that file). Examples of the hazard already realised *inside this set*:
- phantom references struck: `ADR §2.3`, `RAR §110`, `LRQ §3.10` (Block `:30`);
- stale line citations corrected in place: `Block:519`, `VirtualLoadQueue:188`, `RAW:34/RAR:32 → RAW:37/RAR:35`, `StoreSetCL:29 → :30`, `Block §1.2's VLoadPorts row → §2.3` (Block `:822`, VectorLSQ §8 #6);
- rules superseded twice over, with both supersessions still readable (e.g. `is_frag1`: ADR §20 M5's line index → struck by §20 G-31/C-C23, restated in ≥8 sites).

The project's own skeleton rule (Block §0's Variant-B declaration) is that a CL spec states the current rule, not its history.

### M7 — line-number citations inside prose are unstable and partly already dead
Representative: `RAW:37`, `RAR:35`, `PSQ:33`, `VSQ:30`, `StoreSetCL:30`, `Block:235`, `Block:269`, `Block:519`, `Block:709`, `Block:60/:62`, `Rename_Block_Spec.md:334`, `conftest.py:209-219`. Several were corrected in-place by the set itself (see M6). A citation that names a line cannot survive the next edit of the cited file, and the set has already paid this cost at least five times.

### M8 — the self-containment claim is overstated
Block's intro: *"**Self-contained:** every rule needed to implement this block is stated here or in one of the 14 sub-block / injection specs it maps (§4); a reader needs no v1 spec and no XiangShan source."* True w.r.t. v1/XS; false in general. The set normatively depends on:
- **ADRs**: 0043 plus the §14/§15/§16/§17/§18/§19/§20 ruling families (100+ citations; several rules are "ADR §20 G-xx says X" with X not reproducible from the spec);
- **neighbour specs**: `WriteBack` §3.3/§3.4/§3.7, `Commit` §1.6/§2/§3.7, `IQ_Block_Spec` §9, `DTLBProbeCL` §1.1/§1.6/§3.3, `ReadOperand`, `Rename_Block_Spec:334`, `Scoreboard`;
- **missing artifacts**: the 15 `docs/block_testplan/` files (deferred, 0 exist) and `pymtl3/o3-block-tests/LSQv2_*` (I8 is declared **PENDING F-56**).
- Block §7's own census (`:638`): of 272 test rows, **23 have no §/ADR/ruling home cite** and **5 assert behaviour with no single normative home**.

### M9 — retired names survive as per-site negations instead of one tombstone
`st_data_ready_vec` — 30 occurrences set-wide; every surviving use is a negation ("RETIRED", "no `st_data_ready_vec` path exists") in LRQ `:145/:236`, PSQ `:290`, LoadUnit `:295`, StoreUnit `:167`, StoreSetCL `:140/:212/:227`, ParentCL `:211`. Same pattern for `LqIdxW` (8) and `"bank map"` (6). Block §7's sweep (d) blesses this ("a strike note necessarily names the term it strikes"), but the result is that each of ~10 sites must be maintained to keep saying the same negative.

---

## 5. Minor findings (m)

| # | Finding | Evidence |
|---|---|---|
| m1 | Section numbering is not uniform: `Replay §3.2a` **precedes** `§3.2`; `StoreUnit §3.1a` **follows** `§3.1`; `VSQ §3.3a/§3.3b`; `LQSupport §1.1a`; `LoadUnit/StoreUnit/VectorLSQ/MergeBuffer` carry `§1.0 Contract` while RAR/RAW/LRQ/PSQ/VSQ/VLQ do not; `StoreSetCL` nests a `### 7.1` under `## 7` | `map_headings.txt` |
| m2 | `TestbenchInjection` has a different skeleton (no §1 Interfaces / §2 State / §4 Timing; its §5 is Determinism) — it is a harness spec filed among block specs with no note saying so | heading map |
| m3 | Four alias families, each with its own "single home"/equivalence row: `sq_phys_idx`/`vsq_id`/`sq_idx`; `sq_snap`/`vsq_snap`; `raw-check-complete`/`raw_check_complete`/`check_complete`; `tlb_hint`/`cflow_hint` | Block §0 `:49/:55/:54/:161` |
| m4 | §0 cells are essays: `sta_done` ≈ 1,300 words, `is_before/is_not_before/is_after` ≈ 700, `uop_id` ≈ 500, VSQ §2's iq-idx-latch cell ≈ 700 | Block §0; VectorLSQ §2 |
| m5 | `PSQCredits`/mutator arithmetic is restated in Block §0, §2.2, §2.6, §6.2, §6.4a, §7, §8 and in PSQ/LQSupport/Parent/VSQ/StoreUnit — "four mutators" vs the zero-participation edge appears as both "four, not five" and as a fifth edge in prose | Block `:653`, PSQ `:162` |
| m6 | `RarP0Slots`, `free_width`, `DeferredFirePorts`, `TLBTxnN`, `VLoadPorts` (a "vector **load**" budget that carries both directions) are named against their semantics — each carries a note saying so, which is a smell rather than a fix | Block §2.3 |
| m7 | The 2026-10-19/21/22/23/24/25 amendment notes are prefixed inline at the point they amend (215 total); a reader cannot tell a current rule from a 4-pass-old correction without reading the strike | `history_density.txt` |
| m8 | Two trailing-whitespace lines (ParentCL, PSQ) — cosmetic; CRLF/lone-CR/homoglyph/dead-link counts are all zero | `hygiene.txt` |

---

## 6. Duplication and redundancy

**There is no copy-paste duplication.** Literal cross-file identical lines number 19 groups, and every one is an intentional boilerplate head (`Ruling | Where this spec states it`, `Field | Reset | Set / cleared by | Meaning`, `Port | Caller | Payload | Bound | Semantics`, the Variant line, the `§0 Inherited Frozen Decisions` head). Within-file duplication is 0–2 groups per file.

The redundancy is **structural**: the same rule is *re-derived with its rationale* at every site it touches.

| Pattern | Measurement | Example |
|---|---|---|
| **Ruling × N-sites** | `sq_snap` 373 occurrences / 15 files; `sta_done` 201 / 15; `is_frag1` 184 / 15; `UnalignQueue` 84 / 15; the five-frontiers paragraph in 10 files; the `sta_done` conjunct is stated ≥8 times in Block alone (§0 ×5 rows, I4, I17, I18, §2.6, §3.6, §6.2, §6.4a, §7) | "a pre-STA entry HOLDS; a drained entry LEAVES" appears verbatim in ≥6 places |
| **Two-level ruling ledgers** | "Ruling / Where this spec states it" tables: Block §8 ×5 (15+ rows each), PSQ ×2, VSQ ×3, plus per-file §8 `[g-*]` tables — the same closure recorded twice | Block `:746/:756/:770/:791/:831/:845/:863` |
| **Registered absences** | ~10 rows whose entire content is "this ruling has no site here": RAW §8 (`§15 R2 … NO obligation in this spec, registered so the absence is explicit`), StoreSetCL §8 (`REGISTERED, no open flag`), RAR §8 (`Not this file's to apply`), StoreUnit §8 (`The rulings with NO StoreUnit text site`), ParentCL §8 (`no site in this file` ×1) | RAW `:215`, StoreSetCL `:238`, RAR `:202` |
| **One ruling, six test obligations** | the zero-participation rule is driven by MergeBuffer, VLQ, TestbenchInjection (load + store), StoreUnit, PSQ and cross-checked by VSQ — plus 3 files registering that they do *not* test it | `cohorts.txt` |
| **Alias families with dedicated rows** | 4 families × 2–4 "single home" rows each (m3) | Block §0 `:49/:54/:55/:161` |
| **History sections** | §7 + §8 = 18.5% of the set's bytes | `history_density.txt` |
| **"Single home" declarations themselves duplicated** | e.g. the `sta_done` conjunct's home is declared at Block §0 I18, §0's `cflow-resident` row, §0's frontiers row, §2.6, §3.6, §8 — 6 declarations of one home | Block |

**Merge candidates (things that are the same mechanism under two descriptions and should be collapsed):**

1. **The five frontier rows in §0 and the publication table in §3.6 (Block) + §3.4 (Parent).** The §0 rows currently *define* and *justify*; §3.6 defines again and adds consumers; Parent §3.4 defines a third time for the publication. Collapse to: §0 = one row per frontier (definition + `sta_done` + escape + carve-out, ≤80 words each); Parent §3.4 = the only consumer map; delete Block §3.6's restatements.
2. **`st_addr_ready`'s barrier clause and `visibility`'s barrier clause** — already declared "one predicate on two frontiers, not two mechanisms" (Block `:463`), but each is written out separately in ≥4 sites. Keep one statement + two consumer pointers.
3. **The retired-name negations** (M9): one tombstone row per retired name, in one register; delete the ~10 per-site sentences.
4. **The "registered absence" rows**: collapse into a single per-file list of "rulings this file does not carry" (one table, one line each).
5. **§7 (v1 Delta) + §8 (Open Items)**: keep §7 as the *cutover checklist* (what is deleted when v1 goes away — genuinely forward-looking), and move every tombstone/strike/"where this spec states it" row out of the spec set into one `LSQv2_Supersession_Register.md`.
6. **Alias families**: pick one normative spelling each; move the equivalence statements to a glossary row; delete the per-site "alias of …" glosses.

---

## 7. Self-containment assessment

- **Within the LSQv2 set**: good. Every normative concept I sampled has a declared home, and the "cited, not restated" discipline is applied consistently (PSQ §3.8 for frontier definitions, VSQ §3.2 #1b for the retire gate, LoadUnit §3.1a #1 for the participation formula, VectorLSQ §2 for `flowNum`). Dead links and dead anchors are **0**.
- **Across the project**: overstated (M8). The set is a *slice* of a larger ADR-driven design, and it says so in §3.7 — the intro's absolute "self-contained" sentence should be narrowed to match §3.7.
- **Executability**: I8 (red tests first) is declared PENDING and unmet (no `o3-block-tests/LSQv2_*` exists); the 15 test-plan files are deferred. This is recorded honestly (Block §4 note, §0 I8) and is not a spec defect — but it means the "spec → test" closure cannot be verified today, and §7's own census (23 + 5 rows without a home) is the visible symptom.

---

## 8. Clarity assessment

Strengths: single-sentence block charters at the top of every file; consistent `§0 Inherited Frozen Decisions (no re-litigation)`; explicit "cited, not restated" discipline; normative vs history is *labelled* (strike + dated amendment), so a careful reader can separate them.

Weaknesses, in order of cost to a new reader:
1. **History interleaved with rules** (M6) — the single biggest clarity cost; the `is_frag1` story alone spans 8 sites across 3 supersessions.
2. **Mega-cells in §0** (m4) — a "definition table" whose cells are 500–1,300 words defeats the lookup the table exists for.
3. **Line-number citations** (M7).
4. **Three-spelling concepts** (m3) — each safe once you have read the equivalence row, expensive before that.
5. **Numbering instability** (m1) — `§3.2a` before `§3.2` makes "the §3.2 row" ambiguous in cross-references.

---

## 9. Sweeps that pass (so the picture is balanced)

| Check | Result |
|---|---|
| Encoding hygiene (CRLF, lone CR, tabs, trailing WS) | 0 / 0 / 0 / 2 — pass |
| Relative `.md` links resolve | 0 dead — pass |
| Markdown anchors resolve | 0 dead — pass |
| Homoglyph / stray-script contamination | 0 (all non-ASCII are legitimate symbols) — pass |
| Cross-file literal duplication | 19 groups, all intentional boilerplate — pass |
| Sub-block skeleton adherence | 15/15 carry §0–§8 with the same section titles; 15/15 carry the Variant line — pass |
| Five-frontier model | consistent in all 10 files that name it — pass |
| `data_ready` (fifth frontier) + `C_FF` re-key | consistent (Block §0/§3.6/§7, Parent §3.4/§8, LRQ §0/§1.2/§3.2/§8, LoadUnit §8) — pass |
| `sta_done` pre-STA hold | consistent in Block/PSQ/VSQ/Parent/StoreUnit — pass |
| Zero-participation (load + store halves) | consistent, incl. the credits-at-coalesce-edge timing — pass |
| Cross-line scalar store = two ordinary cflows (UnalignQueue deleted) | consistent in Block/StoreUnit/Parent/RAR/PSQ — pass |
| `cflow_hint ≡ lrq_idx` per-cflow attribution | consistent (Block §3.1, Parent W11, LoadUnit §1.1/§1.2/§3.4) — pass |
| `LQIdW` load age-key split (§20 G-33) | consistent (Block §2, VLQ, RAR, LRQ, MergeBuffer, StoreSetCL) — pass |
| `barrier_processed` setter = parent ROB-head walk | consistent (Block §6.5/§7, Parent §8, VSQ §1.1/§2, TB §3) — pass |
| `set_store_delivery_done(tid, uop_id)` / W19b | consistent (Block §3.6, Parent, StoreUnit, VectorLSQ, VSQ) — pass |
| `breaker` non-training (§20 G-63) | consistent (Parent §0/§3.5, StoreSetCL §3.2) — but see M3 for its absence at Block §3.1/§3.2 |
| Clear-at-admission doctrine (§20 G-23) | consistent, incl. the `Set / cleared by` head convention — pass |

---

## 10. Recommended decision queue

Ordered by cost of *not* doing it. Each item is a **per-ruling cross-file sweep**, not a per-file pass — per-file passes are structurally unable to keep N sites in step (B1–B4 are all propagation failures of exactly that kind).

1. **Ruling sweep: SQ-Q19 / `ls_insts` elimination.** Checklist = {Block §2.2 ✅, Block §7 ✅, Block §8 ✗ (`:772`, `:857`), VectorLSQ ✅ (except the `LsInstEntries` cites), LoadUnit §0/§6 ✗, StoreUnit §0/§8 ✗, VLQ §3.1 ✗ (**contradiction**), TestbenchInjection §3 ✗}. Action: delete or re-point every `ls_insts`/`LsInstEntries` normative use; remove the `ls_insts_free` admission term from VLQ.
2. **Ruling sweep: `uop_drained` vec form (§20 G-2-payload / C-E03).** Checklist = {Block §6.2 ✅, PSQ §3.5 ✅(prose)/✗(rows), ParentCL W20 ✗, VSQ §1.1 port row ✗, VSQ §2/§3.2 ✗, StoreSetCL ✗}. Action: pick the vec form, update the W-row and the VSQ port row together, and re-run `wrow_census`.
3. **Ruling sweep: the W-row register.** Action: declare ParentCL §1.2b (45 rows, W1a–W1g + W2–W32) as the single enumeration; fix Block §7 `:679`, ParentCL §6 `:313`, ParentCL §7 `:317`; make the census assert the count *and* the id set rather than a stated range.
4. **Ruling sweep: `sc_rec` poll gate.** Action: Block §0's row takes `sc_rec.addr_valid`; StoreUnit §4 `:238` takes the same; add the "must not read PSQ `addrValid`" clause to Block §0 so the authority and the home agree.
5. **Add the missing contract facts at their homes**: `kind ∈ {raw_nuke, rar_flush_after, breaker}` + breaker non-training → Block §3.1's `violation_signal` row and §3.2; the 8-field `translate_result` → Block §3.3.
6. **Naming**: retire `VsIdxW` from VSQ's working formula (use `VSQIdW`); keep the alias in the glossary only.
7. **Excise history from normative text**: create `LSQv2_Supersession_Register.md` (or move into `docs/reviews/`), and reduce each surviving site to: current rule + one pointer. Target: strike spans → 0 in §§0–§6, §8 → a one-line pointer table.
8. **Ban line-number citations** in favour of §/symbol citations; add a mechanical check (the set has already corrected ≥5 of them).
9. **Cap §0 row length** (suggest ≤150 words) and move derivations to the owning sub-block/appendix.
10. **Collapse the redundancy patterns** of §6 items 1–6.
11. **Re-word the intro's self-containment sentence** to match §3.7's authority order.
12. *(status, not a defect)* Keep I8/`[g-testplan]` as recorded PENDING/deferred; do not let §7's census read as satisfied while 23 + 5 test rows have no normative home.

---

## Appendix — files reviewed

`LSQv2_Block_Spec.md` (full), `LSQv2_VectorLSQ_SubBlock_Spec.md` (full), and §0/§1/§2/§5/§8 + cohort extraction for: `LSQv2_LQSupport`, `LSQv2_LSQParentCL`, `LSQv2_LoadQueueRAR`, `LSQv2_LoadQueueRAW`, `LSQv2_LoadQueueReplay`, `LSQv2_LoadUnit`, `LSQv2_MergeBuffer`, `LSQv2_PhysicalStoreQueue`, `LSQv2_StoreSetCL`, `LSQv2_StoreUnit`, `LSQv2_TestbenchInjection`, `LSQv2_VirtualLoadQueue`, `LSQv2_VirtualStoreQueue`.
