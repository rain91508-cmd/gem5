# A5 — Mandate Catalog: what plan-set `2026-10-02-plan-set-lsq-v2-spec-set.md` (S4) requires of the LSQv2 spec set

**Unit:** A5 (Phase 1, read-only analyzer) · **Source document:** `src/cpu/pyo3/docs/superpowers/plans/2026-10-02-plan-set-lsq-v2-spec-set.md` (459 lines, S4 / coverage-audit C34)
**Role:** checklist only. No spec, ADR or code was edited. No review/audit output, `status.md` or `tools/diag/*_census.py` was consulted; independence maintained.
**Scope note:** "applied" below means *the plan-set text itself records the item as carried out*. It is NOT a verdict on whether `docs/block_spec_cl/LSQv2_*.md` actually complies — that is a later wave's job.

## Method / how status was decided

| Label | Meaning used here |
|---|---|
| `Applied` | The plan-set's own text demonstrates/records the outcome (e.g. the decision row says RESOLVED *and* §1's inventory rows visibly follow it). No file reading involved. |
| `Not applied` | The plan-set records the action as **future / deferred** (cutover row, Q7 deferral). |
| `Unverifiable from the plan text` | The mandate is addressed to spec *content*; the plan records no per-file compliance evidence. (Header L8/L13 claims "all 15 written" — existence only, not content.) |

Home aliases: Block = `LSQv2_Block_Spec.md`; LSQParentCL, StoreUnit, PhysicalStoreQueue, VirtualStoreQueue, LoadUnit, VirtualLoadQueue, LoadQueueRAR, LoadQueueRAW, LoadQueueReplay, MergeBuffer, VectorLSQ, StoreSetCL, LQSupport refer to the correspondingly-named `LSQv2_<X>_SubBlock_Spec.md`; TestbenchInjection = `LSQv2_TestbenchInjection_Spec.md`.

---

## Global placement rules (§0)

### RC-A5-01 — File naming and the closed set of spec kinds
- **Source**: §0 table rows "Spec file" / "Kinds used", L22–23
- **Mandate**: "`docs/block_spec_cl/LSQv2_<Block>_<Kind>_Spec.md`" with "Kinds used `_Block_Spec` (…also carries params, the interface contract, and cross-cutting functionalities), `_SubBlock_Spec`, `_Injection_Spec`. **No `_Config_Spec`/`_Interface_Spec` files** — that content lives in the block spec (§2/§3)."
- **Key identifiers**: `LSQv2_<Block>_<Kind>_Spec.md`, `_Block_Spec`, `_SubBlock_Spec`, `_Injection_Spec`; *banned*: `_Config_Spec`, `_Interface_Spec`
- **Homes**: `must:` Block; each sub-block; TestbenchInjection
- **Cross-fix conflict**: pairs with the Q6 folding ruling (RC-A5-22) — Q6 is the *reason* the two kinds are banned; Q6 first.
- **Status**: Applied
- **Check hint**: ls `docs/block_spec_cl/LSQv2_*`; assert zero files ending `_Config_Spec`/`_Interface_Spec`.

### RC-A5-02 — Code file and block-test directory per spec
- **Source**: §0 rows "Code file" / "Block tests", L24–25
- **Mandate**: "`pymtl3/o3/lsq_v2/<snake_case>_cl.py` (one file per `_SubBlock_Spec`, same `<Block>` name)"; "`pymtl3/o3-block-tests/LSQv2_<Block>/test_*.py`"
- **Key identifiers**: `pymtl3/o3/lsq_v2/`, `o3-block-tests/LSQv2_<Block>/`
- **Homes**: `must:` every sub-block (13); `should:` TestbenchInjection (no code file — it names the `conftest.py` monkey-patch surface instead); n/a Block
- **Cross-fix conflict**: —
- **Status**: Unverifiable from the plan text
- **Check hint**: each spec's header line `Code:` (skeleton L70) vs an actual `ls pymtl3/o3/lsq_v2/`.

### RC-A5-03 — Per-block test-plan file
- **Source**: §0 row "Test plan", L26
- **Mandate**: "`docs/block_testplan/LSQv2_<Block>_Test_Plan.md` (matches the existing `BAC_Test_Plan.md` convention)"
- **Key identifiers**: `docs/block_testplan/LSQv2_<Block>_Test_Plan.md`, `BAC_Test_Plan.md`
- **Homes**: `should:` every LSQv2 block family
- **Cross-fix conflict**: same artifact as Q7/ADR 0043 §18 `g-testplan` (conflict C6); plan assigns order ADR ruling > §0 row → deferred to each family's implementation batch.
- **Status**: Not applied (plan records the files as deferred, see RC-A5-24)
- **Check hint**: ls `docs/block_testplan/ | grep LSQv2` (expected empty today).

### RC-A5-04 — v1 coexistence until cutover
- **Source**: §0 row "Coexistence", L27
- **Mandate**: "v1 specs (`LSQ_Block_Spec.md`, `LQCoreCL_*`, `SQStoreCL_*`, `LSQParentCL_*`, `StoreSetCL_*`) stay valid **until cutover** — v1 code lives until then. New `LSQv2_` files are added alongside; v1 specs are deleted at cutover (§6)."
- **Key identifiers**: the five v1 spec stems above; `until cutover`
- **Homes**: `must:` every LSQv2 §7 must say "replaces … **at cutover**", never "retired"; `must-not:` any LSQv2 file declaring the v1 spec already dead
- **Cross-fix conflict**: —
- **Status**: Applied (inventory rows carry "replaces … " wording + cutover qualifier)
- **Check hint**: `LSQv2_*` files, section "## 7. v1 delta"; confirm qualifier `cutover` present.

### RC-A5-05 — Cross-reference form and file hygiene
- **Source**: §0 rows "Cross-references" / "Hygiene", L28–30
- **Mandate**: "by **file + section** (`LSQv2_VirtualLoadQueue_SubBlock_Spec.md §3.2`), never by line number (line refs rot; see the 2026-09-28 audit)"; "CRLF = 0 on every new file; det=1 for every test referenced by a spec"
- **Key identifiers**: `file + section` reference form; `det=1`; `CRLF = 0`
- **Homes**: `must:` all 15
- **Cross-fix conflict**: —
- **Status**: Unverifiable from the plan text
- **Check hint**: grep for `line \d+`/`L\d+`/`#L` inside `LSQv2_*`; `file` on each LSQv2 file reports "no CRLF".

### RC-A5-06 — No locally invented numeric constants
- **Source**: §0 row "Numbers", L29
- **Mandate**: "every capacity/width/latency constant must be **referenced** to `LSQv2_Block_Spec.md §2`; a spec may not invent a local constant"
- **Key identifiers**: capacity/width/latency; anchor `LSQv2_Block_Spec.md §2`
- **Homes**: `must:` every sub-block; `must:` Block §2 owns the table
- **Cross-fix conflict**: restatement of I2 (RC-A5-16) and of Block §2 card (RC-A5-27); order: Block §2 written first (hard sequencing rule 1, L391).
- **Status**: Unverifiable from the plan text
- **Check hint**: grep bare digits in `LSQv2_*_SubBlock_Spec.md` vs presence of a "Block §2" pointer.

### RC-A5-07 — Authority order and non-contradiction of ADR 0043
- **Source**: §0 row "Authority order", L31 (reinforced in the header, L8–13)
- **Mandate**: "**ADR 0043 (…0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md §1–§20) > plan-set R9 > this spec-set > `LSQv2_Block_Spec.md §2/§3/§5` > individual sub-block spec.** … A spec may **not** silently contradict ADR 0043; deviations go to ADR 0043 first, then the plan-set §7."
- **Key identifiers**: ADR 0043 §1–§20, plan-set R9, the 5-level order
- **Homes**: `must:` all 15 (each should carry/repeat the order or reference it)
- **Cross-fix conflict**: every card is subordinate to it; the §2 skeleton §0 (RC-A5-09) is the place the order is consumed.
- **Status**: Unverifiable from the plan text
- **Check hint**: each file's authority-order sentence; then diff against ADR 0043 §1–§20.
- **PLAN-GAP:** all three citations to ADR 0043 here are to the *document* (`§1–§20`), never to a **ruling id**; contrast L445, which does name one (`§18 g-testplan`, plus the `MC-17` tombstone). A reviewer cannot tell which ADR 0043 ruling governs a given card.

---

## Skeleton obligations (§2)

### RC-A5-08 — Mandatory 9-section skeleton, four sections new vs v1
- **Source**: §2 preamble + skeleton block, L62–84
- **Mandate**: "Every `_SubBlock_Spec` and `_Injection_Spec` uses this skeleton." §0 Inherited frozen decisions · §1 Interfaces · §2 Internal State · §3 Functionalities (Layer-1 buffer / `@update_once` / `@update_ff` split) · §4 Timing · §5 Simplifications & out of scope · §6 Test obligations (TDD) · §7 v1 delta · §8 Open items (must be empty, or listed with an owner and a blocking batch). v1 only had §1–§5 "and that is exactly why they drifted".
- **Key identifiers**: `## 0. Inherited frozen decisions` … `## 8. Open items`; Layer-1 buffer / `@update_once` / `@update_ff`
- **Homes**: `must:` 13 sub-blocks + TestbenchInjection; Block uses "its own extended structure" instead
- **Cross-fix conflict**: —
- **Status**: Unverifiable from the plan text
- **Check hint**: `grep -n "^## " LSQv2_*_SubBlock_Spec.md` yields 0..8 in order.

### RC-A5-09 — §0 must enumerate the plan-set decisions consumed
- **Source**: §2 extra obligations bullet 1, L87–88
- **Mandate**: "**§0 is mandatory** and must list every plan-set decision the spec consumes (e.g. VLQ spec §0 lists: R2 D1-R2, R5, V13, V6, V9). A reviewer checks §0 first."
- **Key identifiers**: decision ids `R*`, `V*`, e.g. `R2 D1-R2`, `R5`, `V13`, `V6`, `V9`
- **Homes**: `must:` all 14; worked example names VirtualLoadQueue explicitly
- **Cross-fix conflict**: —
- **Status**: Unverifiable from the plan text
- **Check hint**: VirtualLoadQueue §0 lists `D1-R2`, `R5`, `V6`, `V9`, `V13`.

### RC-A5-10 — Per-cycle call bound in §1 (+ one call per interface per cycle, + det=1)
- **Source**: §2 bullet 2, L89–90; invariants I5 L410, I6 L411
- **Mandate**: "**§1 must state a per-cycle call bound** for every CalleeIfcCL (project rule: at most one call per interface per cycle; multi-entry payloads, not repeated calls)." Plus I5 (same rule) and I6 "det=1 for every test a spec names; no `id()`-based scheduling in anything compared."
- **Key identifiers**: `per-cycle call bound`, `CalleeIfcCL`, `det=1`, `id()`
- **Homes**: `must:` all 14 (§1 tables), `must:` LSQParentCL (internal wiring table "one call per interface per cycle"), `must:` LoadUnit/StoreUnit (per-stage ports)
- **Cross-fix conflict**: —
- **Status**: Unverifiable from the plan text
- **Check hint**: every `## 1. Interfaces` row has a call-bound column with value 1.

### RC-A5-11 — memoryType is owned by Block §5; sub-specs own only a slice
- **Source**: §2 bullet 3, L91–92; invariant I3, L408
- **Mandate**: "a spec that touches memory must not restate the encoding — it references `LSQv2_Block_Spec.md §5` and owns only its slice (stated in its §1/§3)." I3 adds: encoding, PMA+PBMT semantics and the probe-skip rule live in Block §5; the type travels on the D-Cache PA access (E2/E3).
- **Key identifiers**: `memoryType`, E2/E3, probe-skip, `slice`
- **Homes**: `must:` Block §5; LoadUnit (probe decision + type on `LoadToDCacheReq`); StoreUnit (record at STA); PhysicalStoreQueue (entry field + type on `StoreToDCacheReq`); non-LSQv2 addendum `DTLBProbeCL_SubBlock_Spec.md`; `should:` VectorLSQ, VirtualStoreQueue
- **Cross-fix conflict**: conflict C3/C4 — four files touch one functionality; order = Block §5 (W0) first, then slices; hard rule 5 (L396) blocks any probe-skip/memoryType test until Block §5 exists.
- **Status**: Unverifiable from the plan text
- **Check hint**: no `LSQv2_*_SubBlock_Spec.md` re-declares the 5-value encoding tokens `cacheable`/`memoryPbmtNc`/`memoryPbmtIo`/`devicePbmtNc`/`deviceIo` outside Block §5.

### RC-A5-12 — Mandatory no-Uncache line (I11/Q8) in every memory-touching §5
- **Source**: §2 bullet 4, L93–95; §5 I11, L416; §7 Q8, L446
- **Mandate**: any memory-touching spec's §5 carries verbatim: *"No Uncache buffer in v2 (S3): NC/MMIO requests take the normal pipeline (L1 probe skipped per Block-Spec §5) and replay through LRQ; no MMIO ROB-head ordering, no bus side-effect modelling (TB-served memory)."*; and there is no LoadQueueUncache queue or spec.
- **Key identifiers**: LoadQueueUncache (deleted concept), `no C_UNCACHE` cause in LoadQueueReplay
- **Homes**: `must:` LoadUnit, StoreUnit, PhysicalStoreQueue, VirtualStoreQueue, VectorLSQ, LoadQueueReplay (cause set must omit `C_UNCACHE`); `must-not:` any `LSQv2_LoadQueueUncache_SubBlock_Spec.md`
- **Cross-fix conflict**: #8's cause list vs #13/#14 vector paths (no Uncache branch anywhere) — same clause re-stated in 6 files; order irrelevant, wording must be identical.
- **Status**: Unverifiable from the plan text (decision itself is recorded RESOLVED at S3)
- **Check hint**: grep `No Uncache buffer in v2` in every memory-touching LSQv2 spec.

### RC-A5-13 — §6 must name real test files (+ red-tests-first rule I8)
- **Source**: §2 bullet 5, L96; invariant I8, L413
- **Mandate**: "**§6 must name concrete test files** under `pymtl3/o3-block-tests/LSQv2_<Block>/`."; I8: "Every spec §6 names real test files; a spec without red tests is not authored, only drafted."
- **Key identifiers**: `LSQv2_<Block>/` test dir, red tests before code
- **Homes**: `must:` all 15
- **Cross-fix conflict**: —
- **Status**: Unverifiable from the plan text
- **Check hint**: each `## 6. Test obligations` lists ≥1 existing path.

---

## Inventory, ordering, invariants, retirement (§1, §4, §5, §6, §7)

### RC-A5-14 — The set is exactly the 15 inventoried files (+ two explicit exclusions)
- **Source**: §1 master inventory table, L35–58
- **Mandate**: exactly rows #1–#15 with the stated Kind / New-or-replaces / Source-of-truth / Batch / Wave; each row's "Source of truth" column is the authority its content must be derived from. Explicitly: **no** `LSQv2_LoadQueueUncache_SubBlock_Spec.md` (I11); PL2 Sbuffer and O3↔PL2 wiring are owned elsewhere and only recorded as *future consequences* in Block §3.7; the DTLB-side memoryType field is an **addendum to the existing v1 `DTLBProbeCL_SubBlock_Spec.md`**, not an LSQv2 file.
- **Key identifiers**: the 15 file names; batch tags `0`, `0/R/MEM`, `1`, `R/L`, `L`, `R`, `S`, `VEC`, `M`, `0 + 8`; waves `W0…W5`
- **Homes**: `must:` one entry per named file; `must:` Block §3.7 (future consequences); excluded non-LSQv2 file `DTLBProbeCL_SubBlock_Spec.md`
- **Cross-fix conflict**: conflict C4 — the DTLB file is touched by §1 row note (addendum) and by §6 row (keep + amend); same v1 file, merge order: amend for E2 now, never retire it at cutover.
- **Status**: Unverifiable from the plan text
- **Check hint**: compare `ls docs/block_spec_cl/LSQv2_*` against the 15-row table; count == 15.

### RC-A5-15 — Authoring DAG and the five hard sequencing rules
- **Source**: §4, L366–396
- **Mandate**: fixed DAG W0→W5 plus: "1. **Block §2 before anything** — no spec may contain a bare constant. 2. **Block §3.5(a) before #13** … 3. **#2 §1 before #6's tests are considered valid** … 4. **#3 §1–§2 before W2** … 5. **Block §5 before any test that asserts probe-skip or a memoryType field.**"
- **Key identifiers**: `W0`…`W5`, dependency edges (e.g. `9 LoadUnit (needs 5/4/6/7/8/11/1§5)`)
- **Homes**: `must:` Block (§2/§3.5a/§5 before anything), TestbenchInjection §1 before LoadQueueRAR's tests, LSQParentCL §1–§2 before W2, VectorLSQ after Block §3.5(a)
- **Cross-fix conflict**: source of conflicts C1, C3, C7 — every merge order below is quoted from these five rules / the DAG.
- **Status**: Unverifiable from the plan text
- **Check hint**: each file's header line `Batch:` / order claims vs the DAG.

### RC-A5-16 — One entry per flow + whole-range cancel (P-I1) and derived flow constants (I2)
- **Source**: §5 rows P-I1 L406, I2 L407
- **Mandate**: "One LSQ entry per **flow**; `numLsElem = flowNum`; dispatch reserves the range atomically; redirect cancels whole ranges (R5)." / "All flow-count/width constants derived from VLEN and **referenced to Block §2**; never hardcode XS's `maxFlowNum = 16` (V6)."
- **Key identifiers**: `numLsElem`, `flowNum`, `maxFlowNum = VLEN/8`, `GenRealFlowNum`, `ldWbPtr`
- **Homes**: `must:` VirtualLoadQueue, VirtualStoreQueue, VectorLSQ, LSQParentCL (fan-out), Block §2 (constants); `should:` MergeBuffer (per-flow record)
- **Cross-fix conflict**: touched by card #5 §1 (`numLsElem` consecutive range), card #10 §1 (`reqNum`), card #13 §2 (flow count) — same identifiers re-defined in three files; order #5/#10 (W2) then #13 (W4), all reading Block §2 first.
- **Status**: Unverifiable from the plan text
- **Check hint**: grep `maxFlowNum` / `numLsElem` in the three specs; each occurrence must cite Block §2.

### RC-A5-17 — Post-commit drain only; `squash ∩ canWB = ∅` (P-I4)
- **Source**: §5 row P-I4 L409; card #10 §3 L264
- **Mandate**: "Post-commit drain only; `squash ∩ canWB = ∅` preserved (D1-R2)." — VSQ has "**no `preCommitPtr`** (D1-R2 pure post-commit)".
- **Key identifiers**: `preCommitPtr` (must be absent), `canWB`, `squash`
- **Homes**: `must:` VirtualStoreQueue, PhysicalStoreQueue; `should:` LSQParentCL §3 (commit fan-out)
- **Cross-fix conflict**: —
- **Status**: Unverifiable from the plan text

### RC-A5-18 — §7 must name the v1 artifact it retires (I7)
- **Source**: §5 row I7, L412 (+ each card's §7 bullet)
- **Mandate**: "Every spec §7 (v1 delta) names the v1 spec section or code mechanism it replaces; nothing is 'new' without saying what it retires."
- **Key identifiers**: v1 files `LQCoreCL_SubBlock_Spec.md`, `SQStoreCL_SubBlock_Spec.md`, `LSQParentCL_SubBlock_Spec.md`, `StoreSetCL_SubBlock_Spec.md`, `LSQ_Block_Spec.md`
- **Homes**: `must:` all 15 (VectorLSQ §7 = "entirely new (v1 has zero vector memory)"; MergeBuffer §7 = "new")
- **Cross-fix conflict**: conflict C2 — cards #7 and #9 both retire `LQCoreCL_SubBlock_Spec.md §3.3`; merge order per DAG: #7 (W2) first, #9 (W3, which depends on #7) second.
- **Status**: Unverifiable from the plan text

### RC-A5-19 — Vector semantics boundary (I9)
- **Source**: §5 row I9, L414
- **Mandate**: "Vector semantics boundary: mask + tail(`vta`) + `vstart` + full first-fault are **in**; anything beyond that is §5 out-of-scope (V15/V16)."
- **Key identifiers**: `mask`, `vta`, `vstart`, first-fault, `vl` truncation
- **Homes**: `must:` VectorLSQ, MergeBuffer; `should:` LoadUnit §4, StoreUnit §3 (vector paths)
- **Cross-fix conflict**: —
- **Status**: Unverifiable from the plan text

### RC-A5-20 — No Sbuffer; the drain carries memoryType (I10)
- **Source**: §5 row I10, L415 (+ card #11 §4, card #10 §5)
- **Mandate**: "No Sbuffer in the LSQ; the drain interface just carries memoryType (R3/V4)." VSQ §5 explicitly drops XS's `EnsbufferWidth` early-release feedback ("that exists only because XS has an Sbuffer; v2 drains direct").
- **Key identifiers**: `EnsbufferWidth` (excluded), `dcache_store_pa_req`, drained direct
- **Homes**: `must:` PhysicalStoreQueue, VirtualStoreQueue; `must:` Block §3.7 records PL2 Sbuffer only as a future consequence
- **Cross-fix conflict**: —
- **Status**: Unverifiable from the plan text

### RC-A5-21 — Retirement actions at cutover (Batch 8)
- **Source**: §6 table, L420–431
- **Mandate**: at cutover delete `LSQ_Block_Spec.md`, `LQCoreCL_SubBlock_Spec.md`, `SQStoreCL_SubBlock_Spec.md`, `LSQParentCL_SubBlock_Spec.md`, `StoreSetCL_SubBlock_Spec.md`; retire v1 block tests `LQCore/`, `SQStore/`, `LSQParent/`; `DTLBProbeCL_SubBlock_Spec.md` = keep + amend; add the LSQv2 test plans.
- **Key identifiers**: the five v1 files; `keep + amend`
- **Homes**: affects v1 artifacts only; `must-not:` any LSQv2 file deleted
- **Cross-fix conflict**: `LQCoreCL` and `SQStoreCL` are split across several LSQv2 replacements (L425–426) — one deleted file, many successors; merge order: all successors authored first (W2–W4), single deletion at Batch 8.
- **Status**: Not applied (recorded as a future cutover gate)

### RC-A5-22 — Q1/Q6: one top-level Block spec absorbing params + interface contract; classifier withdrawn
- **Source**: header L9–13; §7 Q1 L439, Q6 L444
- **Mandate**: top-level is **`LSQv2_Block_Spec.md`** (no "LSQ" infix); config folded in as §2, interface contract (incl. the E4a vector uop hand-off) as §3.5(a); memoryType is a **functionality** (§5 + per-spec slices) so "the standalone classifier spec is withdrawn"; the standalone VectorUopHandoff file is likewise withdrawn; everything stays in `docs/block_spec_cl/`.
- **Key identifiers**: `LSQv2_Block_Spec.md`; `VectorUopHandoff` (withdrawn file); classifier spec (withdrawn); footer references `plan §0.5–0.7, §1.4, V6/V10/V13`
- **Homes**: `must:` Block; `must-not:` standalone param/interface/classifier/hand-off spec files
- **Cross-fix conflict**: resolves the ban in RC-A5-01 and the partial absorption in RC-A5-14 row #1.
- **Status**: Applied

### RC-A5-23 — Q2/Q3/Q4/Q5: file-granularity rulings
- **Source**: §7 Q2 L440, Q3 L441, Q4 L442, Q5 L443
- **Mandate**: MergeBuffer **standalone** (#14, "V15/V16 are the largest correctness risk and need their own test plan"); VStdExeUnit **folded into StoreUnit** (#12 §3); LoadUnit and StoreUnit get **own specs** (#9/#12, "v1's drift came from pipelines living inside the queue specs"); StoreSetCL gets a **new `LSQv2_` file** while "v1 code lives until cutover and its spec must keep describing it until then".
- **Key identifiers**: `Standalone MergeBuffer`; folded `VStdExeUnit`; own pipelines
- **Homes**: `must:` MergeBuffer, StoreUnit, LoadUnit, StoreSetCL
- **Cross-fix conflict**: Q4 interacts with the coexistence rule (RC-A5-04) — the new file must not delete or overwrite the v1 StoreSetCL spec.
- **Status**: Applied

### RC-A5-24 — Q7: per-block test plans are a settled deferral (ADR 0043 §18 `g-testplan`)
- **Source**: §7 Q7, L445
- **Mandate**: "the 15 `docs/block_testplan/` files are **deferred** to their batch (stated) … The per-block default above stands as the deferred layout; no format decision remains pending." Recorded at Block §4's `MC-17` tombstone.
- **Key identifiers**: ADR 0043 §18 `g-testplan`, `MC-17`, deferred layout
- **Homes**: `should:` all 15 families (nothing to author in this batch); `must:` Block §4 carries the tombstone record
- **Cross-fix conflict**: conflict C6 — direct pair with §0's "Test plan" row (RC-A5-03); the ruling wins.
- **Status**: Not applied (deferred by ruling)
- **PLAN-GAP:** the deferral names no per-family owner or batch id beyond "each family's implementation batch".

### RC-A5-25 — Q9: authoring start gate
- **Source**: §7 Q9, L447 vs header L8 and L13
- **Mandate**: "**HOLD (user, 2026-10-02): do not start authoring yet.** When it opens: `LSQv2_Block_Spec.md` §2/§3/§5 (W0 …), or #2 TestbenchInjection if the harness must unblock first."
- **Key identifiers**: Q9 HOLD, W0 entry option, plan-set R10
- **Homes**: affects all 15 (authoring order), especially Block §2/§3/§5 and TestbenchInjection
- **Cross-fix conflict**: —
- **Status**: Unverifiable from the plan text
- **PLAN-GAP:** direct contradiction inside the same plan-set: L447 records the authoring HOLD as still standing, while L13 strikes through "Authoring not started (Q9 = HOLD)" with "**Authoring complete: 15/15 (S4, plan-set R10 2026-10-03)**" and L8 declares Status AUTHORED. The plan never records the HOLD being lifted.

---

## Per-spec content mandates (§3 cards)

### RC-A5-26 — Card #1 Block §1 scope / §4 map / §6 flows / §7 gate / §8 v1 delta (the W5 pass)
- **Source**: §3 card 1 lines L104–112 (§1), L132 (§4), L143–146 (§6–§8), L147–149 (tests)
- **Mandate**: §1 out-of-scope must state no Sbuffer in the LSQ (R3/V4), no O3↔PL2 wiring, no LoadQueueUncache; §4 one paragraph + link per #3–#15; §6 end-to-end flows (scalar load/store, LR/SC V2-F1, vector uop, fence & non-spec, squash/redirect range cancel, TLBI); §7 parity suite **and** scaled-down config, no v1 fallback; §8 retires `LSQ_Block_Spec.md` + the four v1 sub-block specs.
- **Key identifiers**: `bc_free_lq_entries` etc. live in card #3; flows list; `LSQv2_Block/` tests
- **Homes**: `must:` Block (§1/§4/§6/§7/§8 written in W5 only after #2–#15 exist)
- **Cross-fix conflict**: W5 pass vs card #3 §3–§5 (both close out against the children) — DAG L386 puts them in the same wave; no order between them is assigned beyond "needs #2-#15".
- **Status**: Unverifiable from the plan text

### RC-A5-27 — Card #1 §2 parameters & configuration table
- **Source**: §3 card 1 §2, L113–119
- **Mandate**: "VLEN; EEW set {8,16,32,64}; `maxFlowNum = VLEN/8`; `NumLsElem` width; queue sizes (VLQ 120 / RAR 96 / RAW 56 / LRQ 120 / VSQ 128 / PSQ 64 — V13); vector port params `VLoadPorts`/`VStoreAddrPorts`/`VStoreDataPorts` = 1 each (V10); scalar ports; PMA injection surface (V11); the **scaled-down parity config** (…24/24/12/24, PSQ 16 — risk 1b). Derived-constant formulas; XS's hardcoded `maxFlowNum = 16` inconsistency is explicitly *not* copied (V6)." Acceptance: "no `LSQv2_*_SubBlock_Spec.md` contains a bare numeric capacity; grep audit clean."
- **Key identifiers**: `VLEN`, `EEW`, `maxFlowNum`, `NumLsElem`, `VLoadPorts`, `VStoreAddrPorts`, `VStoreDataPorts`, `PMA`
- **Homes**: `must:` Block §2; referenced by every other spec (RC-A5-06)
- **Cross-fix conflict**: —
- **Status**: Unverifiable from the plan text
- **PLAN-GAP:** three numeric holes — (a) the scaled-down tuple lists 5 values for 6 queues (VSQ absent); (b) `NumLsElem` **width** has no value; (c) the scalar port count is unnumbered while the vector ports are pinned to 1 each.

### RC-A5-28 — Card #1 §3 external interface contract (§3.1–§3.7, incl. E4a uop hand-off)
- **Source**: §3 card 1 §3, L120–131
- **Mandate**: §3.1 frozen v1 port list one row per port with exact signature + per-cycle call bound; §3.2 E1 snoop/release (RAR); §3.3 E2 `DTLBToLSQResp.memoryType`; §3.4 E3 memoryType on `VAProbeReq`/`VAProbePA`, `LoadToDCacheReq`/`StoreToDCacheReq` + probe-skip for uncached/device; §3.5(a) the vector uop hand-off bundle `numLsElem`/`vl`/`vstart`/`sew`/`lmul`/`eew`/`nf`/`uopIdx`/`lsqIdxStart/End`/mask/`vma`/`vta` with atomic range reservation, all-or-nothing, whole-range cancel on redirect, per-uop completion and "the assertion that fires on violation"; §3.5(b) `vldout`, (c) VStd store-data producer; §3.6 free interfaces; §3.7 authority order + future consequences.
- **Key identifiers**: the uop bundle fields above; `vldout`; `DTLBToLSQResp.memoryType`; `VAProbeReq`, `VAProbePA`, `LoadToDCacheReq`, `StoreToDCacheReq`
- **Homes**: `must:` Block §3; `must:` LSQParentCL §1 ("**mirrors Block §3**, with call bounds"); consumers: LoadUnit, StoreUnit, PhysicalStoreQueue, VectorLSQ
- **Cross-fix conflict**: conflict C1 — LSQParentCL §1 mirrors Block §3 (same rows in two files); merge order: Block §3 in W0, Parent §1–§2 in W1.
- **Status**: Unverifiable from the plan text

### RC-A5-29 — Card #1 §5 memoryType encoding, precedence and propagation map
- **Source**: §3 card 1 §5, L133–142
- **Mandate**: the 5-value encoding (`cacheable`/`memoryPbmtNc`/`memoryPbmtIo`/`devicePbmtNc`/`devicePbmtIo`) + predicates (`isDeviceRegion`, `isMMIO`, `isPbmtNC`, `isCacheable`); classification = injected PMA range table (V11) + PTE PBMT from the DTLB response; "**precedence: PBMT ≠ 0 overrides PMA**"; "the propagation map (DTLB resp → entries → probe decision → PA access) with **the slice each spec owns**". Out of scope here: PMP, NC write-combining, `memBackTypeMM`.
- **Key identifiers**: the 5 tokens, 4 predicates, PBMT, PMA, `memBackTypeMM` (excluded)
- **Homes**: `must:` Block §5; slices: DTLBProbeCL addendum (E2 field + skip mechanics), LoadUnit (probe decision + type on `LoadToDCacheReq`), StoreUnit (record at STA), PhysicalStoreQueue (entry field + type on `StoreToDCacheReq`)
- **Cross-fix conflict**: conflict C3 — four homes, one functionality; hard rule 5 fixes the order.
- **Status**: Unverifiable from the plan text

### RC-A5-30 — Card #2 TestbenchInjection obligations
- **Source**: §3 card 2, L152–166
- **Mandate**: §1 RAR release injector (V2) — deterministic, scriptable, counts releases, plus the negative case; §2 PMA injection (V11) address-range table per test + PBMT override cases; §3 vector uop stub (V14) emitting synthetic VLEN-sized uops to Block §3.5(a); §4 responder obligations (assert the D-Cache PA request carries memoryType; assert **zero** `VAProbeReq` for uncached/device); §5 det=1/seed discipline, "the injection API must not perturb scheduling". Acceptance: `conftest.py` monkey-patch surface extended; every injection point has a counter asserted in ≥1 test.
- **Key identifiers**: `conftest.py`, RAR release injector, PMA table, uop stub
- **Homes**: `must:` TestbenchInjection; `must:` LoadQueueRAR §6 tests depend on §1 (hard rule 3, L394)
- **Cross-fix conflict**: —
- **Status**: Unverifiable from the plan text

### RC-A5-31 — Card #3 LSQParentCL wiring and the only external-port owner
- **Source**: §3 card 3, L170–182
- **Mandate**: §1 frozen+extended external interface mirroring Block §3; §2 sub-block instance list + internal wiring table; §3 dispatch/insert, squash/redirect fan-out (**whole-range cancel** for vector uops), commit fan-out; §4 status aggregation (`bc_free_lq_entries`, `bc_free_sq_entries`, `bc_iew_has_stores_to_wb`, `has_stores_to_wb`); §5 timing/recovery (multi-cycle walk; `lqRecoverStall`/`sqRecoverStall`-equivalent staggering); §7 replaces `LSQParentCL_SubBlock_Spec.md` wholesale. Two passes: §1–§2 in W1, §3–§5 in W5.
- **Key identifiers**: the four status signals; `lqRecoverStall`/`sqRecoverStall`
- **Homes**: `must:` LSQParentCL
- **Cross-fix conflict**: conflicts C1 (§1 mirrors Block §3) and the two-pass split vs all children (card #3 §3–§5 waits for #5–#15).
- **Status**: Unverifiable from the plan text
- **PLAN-GAP:** the recovery-stagger cycle count is unnamed here, although the parallel card #10 gives "4-cycle `sqRecoverStall` equivalent" — an implementer following this card alone has no number.

### RC-A5-32 — Card #4 LQSupport shared helpers
- **Source**: §3 card 4, L184–196
- **Mandate**: §1 FreeList (alloc width, free width, pre-alloc on/off per user, `empty`→full signal); §2 `genPartialPAddr` hash — "RAR: 16-bit, paddr[6..49] XOR-folded; RAW: paddr[27:4]" — and the CL CAM model (`numRead`/`numWrite`, write-delay model); §3 `LqMaskModule` overlap `(q & e).orR`; §4 the three match kinds (`violationMmask` w/ optional cache-line check, `releaseViolationMmask`, `releaseMmask`); §5 no banked write ports — "CAM is a dict/list scan in the CL model, but the **match semantics must be bit-identical** to XS".
- **Key identifiers**: `genPartialPAddr`, `LqMaskModule`, `violationMmask`, `releaseViolationMmask`, `releaseMmask`, FreeList
- **Homes**: `must:` LQSupport; consumers `must:` LoadQueueRAR, LoadQueueRAW, LoadQueueReplay
- **Cross-fix conflict**: three consumers re-deriving the same hash; the plan assigns one implementer (Batch R) and requires the consumers to reference this spec rather than restate it.
- **Status**: Unverifiable from the plan text
- **PLAN-GAP:** §2's `numRead`/`numWrite` port counts and the write-delay model carry no values.

### RC-A5-33 — Card #5 VirtualLoadQueue order ledger
- **Source**: §3 card 5, L201–214
- **Mandate**: §1 dispatch enqueue (vector uop reserves `numLsElem` **consecutive** entries; wrap-aware range hit test; same-cycle enqueue-cancel), writeback mark, dequeue ("program-order completion driven, **not** ROB-commit driven"), redirect cancel (whole-range), `ldWbPtr` export; §2 entry fields (`allocated`, `robIdx`, `isvec`, `committed`, per-uop completion state); §3 wrap/FreeList-free FIFO pointer model, no `LSQEnqWidth=8` precomputed pointer vector; §4 recovery timing; §7 replaces `state_lq` in LQCoreCL + the `lq_idx` allocation in LSQParentCL. Trap to state: "XS `committed` here means 'executed', **not** ROB commit."
- **Key identifiers**: `ldWbPtr`, `LSQEnqWidth=8` (excluded), `committed`=executed
- **Homes**: `must:` VirtualLoadQueue; changes ripple to LSQParentCL (lq idx owner moves)
- **Cross-fix conflict**: §7 retires part of two different v1 files (`LQCoreCL_SubBlock_Spec.md`, `LSQParentCL_SubBlock_Spec.md`) — same class as conflict C2; order: VLQ authored in W2, both v1 files deleted only at cutover (Batch 8).
- **Status**: Unverifiable from the plan text
- **PLAN-GAP:** §4 names an "`lqRecoverStall` equivalent" with no cycle count, while the sibling card #10 pins its own at 4 cycles.

### RC-A5-34 — Card #6 LoadQueueRAR
- **Source**: §3 card 6, L216–227
- **Mandate**: §1 allocate at load s2, "**NC/device loads exempt — `released` preset**, type per Block §5", E1 release/probe port, deallocate, query (younger-than filter vs `ldWbPtr`), violation output; §2 fields (`allocated`, `robIdx`, `released`, hashed paddr key); §3 "any younger entry that read a released line?" → `flushAfter` from the **violating load's own PC**, older load's result **preserved**; §4 "2-cycle detect + rollback"; §5 keeps XS's false-positive behaviour (low 6 bits hashed away) and documents it.
- **Key identifiers**: `released`, `flushAfter`, `ldWbPtr`, E1
- **Homes**: `must:` LoadQueueRAR; `should:` LoadUnit s2 (alloc site), LQSupport (hash)
- **Cross-fix conflict**: tests cannot be valid before TestbenchInjection §1 (hard rule 3, L394).
- **Status**: Unverifiable from the plan text

### RC-A5-35 — Card #7 LoadQueueRAW
- **Source**: §3 card 7, L229–241
- **Mandate**: §1 allocate on `needEnqueue` (an older un-translated store exists), release when all older store addresses are ready, store-side CAM query driven by STA writeback, violation output; §2 fields (`robIdx`, `sqIdx`, `datavalid`, `willRevoke`, paddr/mask CAM keys); §3 selection is **oldest**-first, not youngest-first (`RollbackGroupSize` age matrix; CL: oldest-wins scan with the same-cycle determinism rule); §4 suppression (store TLB-miss suppresses rollback; `willRevoke` masks the freeing entry); §5 payload `rob_idx` + `sre_id` "per the anchor law (ADR 0042)" + MDP training output; §7 replaces `violation_check` in LQCoreCL §3.3 / SQStoreCL — "v1 scans every load; v2 registers only loads at risk".
- **Key identifiers**: `needEnqueue`, `willRevoke`, `datavalid`, `RollbackGroupSize`, `rob_idx`, `sre_id`
- **Homes**: `must:` LoadQueueRAW; `must:` StoreUnit (STA drives the CAM query); `must:` LoadUnit s2 (RAR/RAW check site); training consumer `must:` StoreSetCL
- **Cross-fix conflict**: conflict C2 (shared LQCoreCL §3.3 target with card #9) and the MDP pair with card #15 (conflict C7).
- **Status**: Unverifiable from the plan text
- **PLAN-GAP:** `RollbackGroupSize` is cited as the mechanism but no size/value is given anywhere in the plan-set.

### RC-A5-36 — Card #8 LoadQueueReplay
- **Source**: §3 card 8, L243–257
- **Mandate**: §1 enqueue all non-completing loads, "`ready` always true — never back-pressures the pipeline"; §2 cause bits + `vecReplay` fields (`elemIdx`, `mbIndex`, `elemIdxInsideVd`, `vecActive`, mask); §3 cause set and priority `C_MA`, `C_FF`, `C_TM`, `C_SO`/`C_ST`, `C_RAW`, "**no `C_UNCACHE`** … (I11)", "data-cause-first then oldest"; §4 liveness argument — XS's 2048-cycle special mode is **not** modelled, CL polls next cycle; §7 replaces v1's in-entry polling + `fu_nack` retry.
- **Key identifiers**: `C_MA`, `C_FF`, `C_TM`, `C_SO`, `C_ST`, `C_RAW`, `C_UNCACHE` (deleted), `vecReplay` fields
- **Homes**: `must:` LoadQueueReplay; `must:` StoreSetCL (LFST wakeup → `C_MA`); `must:` VectorLSQ/MergeBuffer (`mbIndex` round-trip)
- **Cross-fix conflict**: conflict C7 — the cause set is written by three different homes; DAG order = #8 (W2) → #15 (W3) → #13/#14 (W4).
- **Status**: Unverifiable from the plan text

### RC-A5-37 — Card #9 LoadUnit pipeline
- **Source**: §3 card 9, L292–303
- **Mandate**: §1 s0 accept/address → s1 translate (+ L1 probe, **skipped for uncached/device**) + forward query → s2 RAR/RAW checks + forward/merge resolution → s3 writeback or LRQ enqueue; §2 per-stage latched state + misaligned two-fragment path (ADR 0005); §3 completion decision table (forward OK / D-Cache data / replay / fault); §4 "a flow inside a uop is one pass through this pipeline; flow issue rate default 1/cycle inside a uop (V10)"; §5 out of scope: way prediction, MSHR/bank, DCache arrays + the I11 line; §7 replaces LQCoreCL §3.3.
- **Key identifiers**: s0–s3, probe-skip, two-fragment (ADR 0005)
- **Homes**: `must:` LoadUnit; `should:` LSQParentCL (wiring), LQSupport (no — other blocks touch too)
- **Cross-fix conflict**: conflict C2 with card #7 over LQCoreCL §3.3; probe-skip shared with Block §5/DTLB (C3).
- **Status**: Unverifiable from the plan text

### RC-A5-38 — Card #10 VirtualStoreQueue
- **Source**: §3 card 10, L259–270
- **Mandate**: §1 dispatch enqueue (`reqNum` = `numLsElem` physical slots; scalar = 1; barrier placeholders per ADR 0041), retire walk driven by ROB commit, redirect recovery, pointer/physical-ptr export; §2 fields (`allocated`, `robIdx`, `uopIdx`, `reqNum`, snapshot of the physical end pointer); §3 "**no `preCommitPtr`** (D1-R2 pure post-commit)" and the `squash ∩ canWB = ∅` invariant; §4 snapshot-based physical pointer restore, "4-cycle `sqRecoverStall` equivalent"; §5 no `EnsbufferWidth` early-release feedback; §7 replaces the SQ order ledger + `commit_stores` walk in SQStoreCL.
- **Key identifiers**: `reqNum`, `preCommitPtr` (must be absent), `EnsbufferWidth` (excluded), ADR 0041 placeholders
- **Homes**: `must:` VirtualStoreQueue; `must:` PhysicalStoreQueue (physical pointer owner)
- **Cross-fix conflict**: —
- **Status**: Unverifiable from the plan text

### RC-A5-39 — Card #11 PhysicalStoreQueue
- **Source**: §3 card 11, L272–288
- **Mandate**: §1 STA/STD write paths, forwarding query, drain to `dcache_store_pa_req`, completion ack, squash/redirect clearing; §2 data entry (`size`, `vaddr`/`paddrHigh`, `byteMask`, `data`, **`memoryType` recorded at STA**, `cboType`, `is_sc`) + ctrl entry (`addrValid`, `dataValid`, `committed`, `canWB`, `hasException`, sent-but-unacked); §3 forwarding "**single youngest full-coverage match**; incomplete coverage ⇒ fail-and-replay, no multi-store merge" + "**V2-F1: an issued successful SC may forward** … `sc_failed` still never forwards"; §4 drain in-order from head direct to the D-Cache PA interface, memoryType carried, non-spec/fence gating, `storesInFlight` cap; §5 out of scope: Sbuffer, NC write-combining, UnalignQueue (ADR 0005 stays), CBO FSM beyond ADR 0018 + the I11 line.
- **Key identifiers**: `memoryType`, `cboType`, `is_sc`, `sc_failed`, `storesInFlight`, `has_stores_to_wb`, `dcache_store_pa_req`
- **Homes**: `must:` PhysicalStoreQueue; `should:` StoreUnit (produces STA/STD), LSQParentCL (`has_stores_to_wb` aggregation)
- **Cross-fix conflict**: `has_stores_to_wb` is asserted both here (tests) and in card #3 §4 (aggregation) — order #11 (W2) then #3 §3–§5 (W5).
- **Status**: Unverifiable from the plan text
- **PLAN-GAP:** §4's `storesInFlight` cap has no numeric value in the plan-set.

### RC-A5-40 — Card #12 StoreUnit (VStdExeUnit folded in, V12)
- **Source**: §3 card 12, L305–318
- **Mandate**: §1 `execute_store_addr` / `execute_store_data` stages — "address writeback drives the RAW CAM query (#7) and **records memoryType at STA**"; §2 data capture, `is_sc`/SC handling; §3 vector store data path — "a dedicated VStd producer delivers a uop's flows through the same STD interface, ≤64 bit per flow, once per flow, with the flow-readiness broadcast (`stDataReadyVec` equivalent)"; §4 "STA may run before STD; a store is drainable only when both are valid"; §7 replaces SQStoreCL §3.2.
- **Key identifiers**: `execute_store_addr`, `execute_store_data`, `stDataReadyVec`, VStd producer, ≤64 bit/flow
- **Homes**: `must:` StoreUnit; `must:` LoadQueueRAW (RAW CAM query input), PhysicalStoreQueue (STA/STD write paths), VectorLSQ (flow consumer)
- **Cross-fix conflict**: the folded VStd producer's broadcast meets card #13's readiness broadcasts — order #12 (W3) before #13 (W4, "needs … 12").
- **Status**: Unverifiable from the plan text

### RC-A5-41 — Card #13 VectorLSQ
- **Source**: §3 card 13, L336–348
- **Mandate**: §1 uop accept via Block §3.5(a), per-flow entry allocation in VLQ/VSQ, flow issue into the pipelines, `vldout` writeback, readiness broadcasts (`stAddrReadyVec`/`stDataReadyVec` equivalent); §2 flow definition and count (`GenRealFlowNum`: `MulDataSize(emul) >> eew` ⇒ `VLEN/EEW`; "unit-stride aligned may be **one whole-chunk flow**"); §3 **all four** addressing modes (V8): unit-stride (incl. aligned whole-chunk 128-bit), strided, indexed, segment (`nf`); §4 per-flow lifecycle and per-uop completion; §5 `vecReplay` interlock with #8 and #14; §6 out of scope `HybridUnit`, `isLastElem` ("XS leaves it `DontCare` — do not copy"); §7 entirely new.
- **Key identifiers**: `GenRealFlowNum`, `MulDataSize`, `emul`, `eew`, `nf`, `stAddrReadyVec`, `stDataReadyVec`, `HybridUnit`/`isLastElem` (excluded)
- **Homes**: `must:` VectorLSQ; depends on VirtualLoadQueue, VirtualStoreQueue, LoadUnit, StoreUnit, Block §3.5(a)
- **Cross-fix conflict**: Block §3.5(a) must exist first (hard rule 2, L392); interlock with #8/#14 (conflict C7 order).
- **Status**: Unverifiable from the plan text

### RC-A5-42 — Card #14 MergeBuffer
- **Source**: §3 card 14, L350–362
- **Mandate**: §1 one slot per in-flight vector uop, per-flow record keyed by `mbIndex`/`elemIdxInsideVd`, release on whole-register writeback; §2 slot fields (data bytes, **per-element valid bitmap**, `vecActive`, mask, `reg_offset`, `vstart` gating, tail policy); §3 completion → one whole-register `vldout` write through the Mgu-equivalent (mask/`vta`/tail, `vstart`, EEW/SEW narrowing); §4 **V16 first-fault** — elements before the fault commit, `vl` truncated, trap reported ("the per-element bitmap is what makes this possible"); §5 out of scope register-side MGU micro-architecture and the `VlMergeBufferSize`/`VsMergeBufferSize` split ("v2 uses one shared structure").
- **Key identifiers**: `mbIndex`, `elemIdxInsideVd`, `reg_offset`, per-element bitmap, `VlMergeBufferSize`/`VsMergeBufferSize` (dropped)
- **Homes**: `must:` MergeBuffer; `must:` VectorLSQ (producer), LoadQueueReplay (`mbIndex` survives replay to the same slot)
- **Cross-fix conflict**: #13 → #14 order only (DAG L384 "14 MergeBuffer (needs 13, V15/V16)").
- **Status**: Unverifiable from the plan text
- **PLAN-GAP:** dropping both XS named sizes leaves the shared structure's slot count unspecified — no value replaces them in Block §2 either.

### RC-A5-43 — Card #15 StoreSetCL (MDP)
- **Source**: §3 card 15, L320–332
- **Mandate**: §1 unchanged ports + strict-mode config + LFST wakeup → LRQ `C_MA`; §2 SSIT/LFST + `strict` bit + `strictResetPeriod`; §3 dispatch prediction, violation training, issue-store, squash; §4 "**V2-F3 `clear_lfst` gating fix** (the three sites are gated on `fsm=="idle"` and never fire — ADR 0035 deviation)"; §5 "**V2-F4 strict mode** (wait even when the predicted dependency is not certain)"; §6 the zero-net-effect evidence "(2026-08-31: prediction ON/OFF byte-identical, 1007 violations)" as "the **acceptance target**: after V2-F1/F2/F3/F4 the lrsc suite must show violations → near 0."
- **Key identifiers**: `clear_lfst`, `strict`, `strictResetPeriod`, `fsm=="idle"`, SSIT/LFST, V2-F3/V2-F4, baseline `1007`
- **Homes**: `must:` StoreSetCL; `must:` LoadQueueReplay (`C_MA` sink)
- **Cross-fix conflict**: conflict C7 with cards #7/#8 (LFST wakeup + MDP training are one loop split across two files); DAG order #8 (W2) then #15 (W3).
- **Status**: Unverifiable from the plan text
- **PLAN-GAP:** `strictResetPeriod` has no value, and "violations → near 0" is not a numeric acceptance threshold even though the baseline is quantified (1007).

---

## Cross-fix conflicts the plan-set itself flags (file/function touched by >1 mandate, with its assigned merge order)

| id | Pair | Shared surface | Merge order assigned by the plan-set |
|---|---|---|---|
| C1 | Block §3 ↔ LSQParentCL §1 | the frozen external port list, duplicated ("**mirrors Block §3**") | Block §3 in W0, then Parent §1–§2 in W1 (hard rule 4, L395) |
| C2 | Card #7 §7 ↔ Card #9 §7 | both retire `LQCoreCL_SubBlock_Spec.md §3.3` | #7 (W2) before #9 (W3, which "needs 5/4/6/7/8/11") |
| C3 | Block §5 ↔ LoadUnit/StoreUnit/PSQ/DTLB | one memoryType functionality, four slice owners | Block §5 (W0) first; hard rule 5 (L396) blocks any probe-skip/memoryType test until it lands |
| C4 | §1 footnote ↔ §6 retirement row | `DTLBProbeCL_SubBlock_Spec.md` (not an LSQv2 file) — addendum vs keep+amend | amend for E2 now; never delete at cutover |
| C5 | §5 P-I1/P-I4 ↔ Block §0 I1/I4 | identifier collision (coverage-audit C34) | Block §0 keeps bare `I1`/`I4`; this plan-set's ids take the `P-` prefix |
| C6 | §0 "Test plan" row ↔ Q7 | `docs/block_testplan/LSQv2_<Block>_Test_Plan.md` | ADR 0043 §18 `g-testplan` rules: default layout stands, files deferred to their batch |
| C7 | Cards #7 ↔ #8 ↔ #15 ↔ #13/#14 | the replay/MDP loop: `C_MA`, LFST wakeup, MDP training, `mbIndex`/`vecReplay` | #8 (W2) → #15 (W3) → #13, #14 (W4) per the DAG |

## PLAN-GAP index

| id | Kind | Where |
|---|---|---|
| GAP-1 | ADR 0043 cited without a ruling id | L8, L13, L31 (`§1–§20` only) — see RC-A5-07 |
| GAP-2 | Internal contradiction | L447 (Q9 HOLD, "do not start authoring yet") vs L8/L13 ("Authoring complete: 15/15") — see RC-A5-25 |
| GAP-3 | Missing numeric value | VSQ absent from the scaled-down tuple "24/24/12/24, PSQ 16" (L117) — 5 values, 6 queues — see RC-A5-27 |
| GAP-4 | Missing numeric value | `NumLsElem` **width** unnamed (L115) — see RC-A5-27 |
| GAP-5 | Missing numeric value | scalar port count unnamed while vector ports are pinned to 1 each (L116) — see RC-A5-27 |
| GAP-6 | Missing numeric value | `RollbackGroupSize` age-matrix size unnamed (L234) — see RC-A5-35 |
| GAP-7 | Missing numeric value | `strictResetPeriod` unnamed (L324) — see RC-A5-43 |
| GAP-8 | Missing numeric value | `storesInFlight` cap unnamed (L282) — see RC-A5-39 |
| GAP-9 | Missing numeric value | shared MergeBuffer slot count unnamed after both XS sizes are dropped (L358–359) — see RC-A5-42 |
| GAP-10 | Missing numeric value | CAM `numRead`/`numWrite` and write-delay model unnamed (L188–190) — see RC-A5-32 |
| GAP-11 | Asymmetric/unnamed numeric value | `lqRecoverStall` cycle count unnamed in card #5 §4 (L209) and card #3 §5 (L175) although card #10 pins its sibling at 4 cycles (L266) — see RC-A5-31, RC-A5-33 |
| GAP-12 | Non-numeric acceptance criterion | "violations → near 0" (L329) against a quantified 1007 baseline — see RC-A5-43 |
| GAP-13 | Unowned deferral | Q7 names no per-family owner or batch id beyond "their family's implementation batch" (L445) — see RC-A5-24 |
| GAP-14 | No pass criterion | Block §7 validation gate ("parity suite **and** scaled-down config; no v1 fallback", L145) states no numeric acceptance threshold — see RC-A5-26 |
