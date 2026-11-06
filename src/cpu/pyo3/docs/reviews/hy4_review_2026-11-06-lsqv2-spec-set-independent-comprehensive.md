# LSQv2 Spec Set — Independent Comprehensive Review

**Date:** 2026-11-06
**Baseline:** `6f70c191087b68c1518cb9fa10e90688df2f6def` (`2026-11-06 09:13:57 -0500`, `add new review`)
**Scope:** all 15 `src/cpu/pyo3/docs/block_spec_cl/LSQv2*` files (5,043 lines)
**Questions asked:** consistent / clear / self-contained / logically coherent / functionally correct / hardware-implementation-friendly
**Result:** **B 3 / M 6 / m 5**. Mechanism core is sound; authority record, correctness evidence, and neighbour seams are not.

---

## 中文执行摘要

本次审查由主代理独立完成：未调用任何子代理，未读取 `docs/reviews/` 下任何既有评审报告正文（仅确认该目录存在），未参考任何历史评审结论。结论均来自对 15 份规格的逐文件机械审计、全文行号化深读、以及磁盘实现/测试/ADR 文件的存在性核对。

六个维度的判定：

| 维度 | 判定 | 依据 |
| --- | --- | --- |
| 一致性 consistent | **部分成立** | 六前沿、credit 单主、accept-release 已全集合对齐；但 `subsumes` 裁决、ORB 残留、`g-21` 状态三处仍有跨文件冲突 |
| 清晰性 clear | **不成立** | 759 处删除线、1,453/5,043 行（28.8%）带裁决/日期叙事；模块声明与实际章节形状自相矛盾 |
| 自包含 self-contained | **不成立** | 所有 ORB 删除裁决归给一个磁盘上不存在的 ADR 0044；61 处「引用不重述」；6 项外部依赖 + 4 项假设全部 parked/owed |
| 逻辑连贯 logically coherent | **基本成立** | 机制内核自洽且多处有显式不变量与有界性证明；断裂集中在邻居边界接缝 |
| 功能正确 functionally correct | **未被证明** | liveness 证明明写「owed and undischarged」；`g-21` UNMET；251 个命名测试中 250 个不存在；实现目录不存在 |
| 硬件友好 hardware friendly | **CL 友好 / RTL 不友好** | 有界 walk、stop condition、resume state 齐备；但 190 处组合逻辑、108 处 CAM、7 个前缀归约单周期完成，且 `W`/`EpochW`/延迟参数未定值，零处时序收敛分析 |

三个 blocker：① ADR 0044 权威文件缺失且状态词自相矛盾（524 处引用、2 条死链）；② 功能正确性证据全链条欠账；③ 0044 替代机制在 IQ/Commit/Dispatch 邻居侧未闭合。最值得肯定的是：六前沿发布、`resp_pending` + outstanding-beat tag 表、`sta_done` 前置 STA 漏洞修补、共享 ready-mask 七折归约，四处都是完整且可追溯的落地。

修复优先级见 §8；根因是**按文件分波修订**在结构上无法保证跨文件传播，建议改为 **per-ruling checklist**（每条裁决自带「必须出现的文件清单」）。

---

## 0. Review basis, method, and independence

### 0.1 Independence statement

- All analysis, extraction, reading, and judgement was performed **in the main agent**. **No sub-agent was used** at any point.
- **No file under `docs/reviews/` was read.** Only the directory's existence (`ls -d docs/reviews/`) was checked, to satisfy the delivery requirement.
- No prior review report, fixlog, response memo, or review-derived conclusion was consulted. Every finding below is stated as an observed property of the current baseline, not as a comparison with a previous review cycle.
- Authority ADRs were read only at the level of filename, status line, and heading list, plus targeted `grep` for topic keywords — never as a substitute for spec text.

### 0.2 Method

1. **Baseline inventory** — git HEAD/status, 15 file names, line/byte counts, ADR paths.
2. **Exhaustive mechanical audit** — a main-agent script over all 15 files: encoding hygiene, homoglyph/invisible characters, Markdown link resolution, ADR target existence, obsolete-token census, frontier names/count, open-flag census, named-test-file existence, parameter constants, cross-file line references, heading/section shapes, hardware/timing vocabulary, §8 heads. Output: `.workbuddy/tmp/lsqv2_audit_20261106.txt`.
3. **Second semantic pass** — struck-span stripping to separate live from historical text, obsolete test obligations, term collisions, citation-debt density, explicit status flags, suspicious section references, parked/neighbour dependencies. Output: `.workbuddy/tmp/audit_live_20261106.txt`.
4. **Full-fidelity deep read** — because many spec lines exceed 10,000 characters, line-number-preserving wrapped copies (`[L<n>]` prefix, 1,100-char wrap) were generated under `.workbuddy/tmp/lsqv2_wrapped/`; core sections were read by exact original line range.
5. **Targeted verification** — exact-line extraction for every cited `file:line` in this report, plus disk existence checks for implementation, tests, testplans, and ADRs. Outputs: `.workbuddy/tmp/final_evidence_20261106.txt`, `.workbuddy/tmp/final_check2_20261106.txt`.
6. **Delivery validation** — CRLF/CR, BOM, non-ASCII character census, and a manual read-through of this report.

### 0.3 Severity scale

| Class | Meaning |
| --- | --- |
| **B (blocker)** | Prevents a "yes" answer to one of the six questions; must be closed before the spec can be called complete or used as an implementation contract. |
| **M (major)** | A live normative contradiction, a misleading gate status, or a structural defect that will produce a wrong implementation if read literally. |
| **m (minor)** | Traceability / readability / naming debt; no direct mechanism error. |

---

## 1. Objective mechanical baseline

| Check | Result |
| --- | --- |
| Files / lines | 15 / 5,043 |
| Encoding hygiene | **15/15** `crlf=0`, `loneCR=0`, `BOM=False`, `trailingWS=0`, `tabLines=0`, `NUL=0` |
| Homoglyph / invisible chars | **none** (14 distinct characters, 584 occurrences, are all legitimate math symbols: `−` `·` `′` `⇔` `⌈` `⌉` `⟺` etc.) |
| Markdown links | 97 total, **2 dead** |
| Dead links | `Block:9`, `LSQParentCL:7` → `../superpowers/o3_execute/adr/0044-lsqv2-orb-elimination-by-nsq-replay.md` (**file does not exist**) |
| ADR 0044 literal occurrences | **524** across all 15 files; `ADR 0044 §3.4` (5 lines), `ADR 0044 §4.4` (`StoreUnit:217`), `ADR 0044 §2` (`LSQParentCL:242`) |
| Explicit status flags | `STATUS: UNMET` 3, `STATUS: PENDING` 3, `STATUS: OPEN` 0, `owed and undischarged` 1 (`PhysicalStoreQueue:270`), `PARKED` 80 |
| Named test files | **251 distinct**; present on disk **1** (`test_w0_frozen_ports.py`); **250 missing** |
| Test / implementation dirs | `o3-block-tests/LSQv2/` exists (2 `.py` files); `pymtl3/o3/lsq_v2/` **does not exist**; `docs/block_testplan/` exists but has no LSQv2 plan |
| Hardware vocabulary | `combinational` 190, `fold` 116, `CAM` 108, `age matrix` 20, `credit` 321, `iff` 168; **`priority encoder` 0, `timing closure` 0, `critical path` 1** (`StoreSetCL`), `RTL` 3 |
| `unbounded` | 12 occurrences — **all 12 are negative/bounded guarantees** (e.g. `PhysicalStoreQueue:353` "bounded single-pass prefix advance, NOT an unbounded loop"; `StoreSetCL:160` "no unbounded iteration"). No genuine unbounded loop found. |
| History density | **759** struck `~~...~~` spans; **1,453 / 5,043 lines (28.8%)** carry a date, `RULED`, `STRUCK`, `TOMBSTONED`, `SUPERSEDED`, `LANDED` or `CLOSED` marker |
| Citation debt | **61** explicit "cited, not restated here" / "cited not restated here" sites |
| Section shapes | 14 sub-block specs: §0–§8 with §6 Test Obligations / §8 Open Items. **Block spec**: §6 `End-to-end Flows`, §7 `Validation and Cutover Gate`, §8 `v1 Delta and Retirement`, §9 `CL Modeling Conventions`. |

---

## 2. Verdicts on the six questions

| # | Question | Verdict | Short justification | Findings |
| --- | --- | --- | --- | --- |
| 1 | Consistent? | **PARTIAL** | Core invariants propagate cleanly (six frontiers, single-owner credits, accept-release, `sta_done`); three live cross-file contradictions remain. | M1, M2, M3 |
| 2 | Clear? | **NO** | 759 struck spans and 28.8% history-marked lines force the reader to adjudicate live vs dead per line; the template declaration contradicts the actual chapter layout; one gate obligation carries three different statuses. | M3, M4, m5 |
| 3 | Self-contained? | **NO** | `Block:13` claims "every rule needed to implement this block is stated here or in one of the 14 sub-block / injection specs", but the governing ORB-elimination ruling is attributed to a non-existent ADR, 61 sites cite rather than restate, six external dependencies and four assumptions explicitly "claim no mechanism". | B1, B3, M5 |
| 4 | Logically coherent? | **MOSTLY YES** | cflow geometry, credit accounting, VSQ-id age algebra, visibility/drain/resp frontiers, and squash mark-and-drain form a coherent mechanism; the breaks are at the neighbour boundary, not inside the design. | B3 |
| 5 | Functionally correct? | **NOT PROVEN** | No liveness proof, no frontier-monotonicity proof, no red tests, no implementation directory. The spec is honest about this — which is why the correct verdict is "unproven", not "wrong". | B2 |
| 6 | Hardware implementation friendly? | **CL: YES / RTL: NO** | Bounded walks, stop conditions and resume pointers are explicitly specified (good CL modelling); but 7 prefix reductions over a shared mask, full-table CAM passes, and three undefined widths/latencies have no timing/fan-out/banking analysis. | M6 |

**Overall:** the spec set is a **high-quality, internally detailed CL behavioural contract** whose *mechanism core* is sound and whose *authority, evidence, and integration layers* are incomplete. It is suitable as a design record; it is **not** yet suitable as a sign-off gate or as an RTL implementation contract.

---

## 3. What the spec set gets right (verified positives)

These are not assumptions; each was checked at the cited lines.

1. **Six-frontier propagation is complete.** `resp_frontier` is published in the Parent §3.4 table (`LSQParentCL:217`) with its consumers (CBO/barrier issue gates, FENCE arms of drain/visibility), and the count is consistently six at `Block:58/103/466/706/733/800`, `LSQParentCL:44/206/322/356`, `PhysicalStoreQueue:65/281/287/296`, `LoadQueueReplay:29`. **Zero live "FIVE frontiers" claims remain.** Explicit `frontier count is SIX` at `LSQParentCL:356`.
2. **Accept-release is coherent end to end.** Slot + credit free at D-Cache accept (`PhysicalStoreQueue:258`, `Block:596`), response attribution via a `PSQSize`-bounded tag table keyed by transaction id, not slot id (`PhysicalStoreQueue:123`), `resp_pending` cleared only at the entry's last outstanding response (`PhysicalStoreQueue:262/296`, `VirtualStoreQueue:100/123`), and the VSQ free condition carries the resp-wait conjunct (`Block:597`, `VirtualStoreQueue:123`). The single-bit/K-in-flight-beat concern is resolved by the table's per-`(tid, vsq_id)` record count.
3. **The pre-STA vacuity hole is closed with a full argument.** `sta_done` holds the frontier before STA (`Block:104`, `PhysicalStoreQueue:292`); the zero-participation store carve-out prevents FENCE/zero-element stores from pinning the frontier forever (`Block:104/711`, `PhysicalStoreQueue:173/292`). Both halves are restated where they are consumed, not merely cited.
4. **Bounded combinational work is explicitly designed.** `PhysicalStoreQueue:287` (W3-F07, RULED 2026-11-06) computes per-entry facts **once** into a shared ready mask, then performs seven prefix reductions over bit-planes, with an explicit start pointer, stop condition, `≤ VSQSize` window, and the pointer itself as resume state. `StoreSetCL:135` bounds the LFST walk at `VSQSize + LFSTEntries` (128 + 64 at parity) and derives the invalidation bound.
5. **Sizing debts that used to be open are closed.** `NSQSize = MaxThreads × VSQSize` = 128 parity / 32 minimal (`Block:214/240`, `LSQParentCL:367` marked CLOSED); `ORBSize`, `PSQCredits`, `IORN`, `P0Slots`, `VSQIdW` all have numeric rows in `Block §2`.
6. **Obsolete ORB mechanism is genuinely deleted at the mechanism level.** `PhysicalStoreQueue:270` deletes §3.6 in full; `Block:626/814`, `PhysicalStoreQueue:377`, `TestbenchInjection:135` strike the exchange, swap stream, promotion RAW fire and reader guard. The residual live text is confined to test-obligation prose (M2), not to state, ports, or FSM.
7. **Encoding discipline is perfect** — 15/15 files clean, no homoglyphs, 95/97 links resolve.

---

## 4. Blockers (B)

### B1 — The governing ADR 0044 authority record does not exist, and its status is self-contradictory

**Evidence.**

- `Block:9` and `LSQParentCL:7` are the only two dead Markdown links; both point to `../superpowers/o3_execute/adr/0044-lsqv2-orb-elimination-by-nsq-replay.md`. That file is absent (`.workbuddy/tmp/final_evidence_20261106.txt`, last section).
- **Two** `0044` ADR files exist on disk (alongside two `0043` files): `o3_execute/adr/0044-adopt-lsqv2-31-dcache-request-census.md` (Accepted, 2026-10-31, headings `Context`/`Decision`/`Consequences` only) and `o3_core/adr/0044-atomic-pool-gate-and-raw-sm-edges.md` (Accepted, unrelated topic). **Neither 0044 has a §2, §3.4, or §4.4**, and neither contains the keywords `ORB elimination`, `NSQ replay`, `standing exchange`.
- Yet the specs cite chapter-level provisions of that missing ADR as normative authority: `ADR 0044 §3.4` for the undischarged liveness proof (`PhysicalStoreQueue:27/270/272`), `ADR 0044 §4.4` for STA pipeline occupancy (`StoreUnit:217`), `ADR 0044 §2 + Q7(a)` for all-store NSQ holders (`LSQParentCL:242`).
- **524** literal `ADR 0044` occurrences across the 15 files attribute the ORB deletion, replay/search machinery, reservation/commit pointers, commit gate, and accept-release decisions to this record.
- Status wording is mutually exclusive: **PROPOSED** appears in **five** lines (`Block:9`, `Block:745`, `LSQParentCL:7`, `LSQParentCL:337`, `VirtualStoreQueue:11` — the last says "PROPOSED ... **landed in this file**" in one sentence); 22 lines contain "landed" (including `StoreUnit:362`'s "**LANDED 2026-11-01**"), 86 contain "ruled", 38 contain "DELETED" (overlapping keyword counts, not exclusive categories). `LSQParentCL:7` labels the link "(PROPOSED — ORB elimination by NSQ replay)".

**Why it is a blocker.** Every mechanism that replaced the ORB array — replay/search victim selection, PSQ-full escape, commit gate, W33 replay notification — derives its authority from a document that cannot be opened, while the specs simultaneously describe it as proposed and as landed. An implementer cannot resolve a conflict between spec text and ruling, cannot check whether a ruling was accepted, and cannot trace `§3.4`'s liveness obligation. This alone invalidates the `Block:13` self-containment claim and the authority chain.

**Minimum fix.** Either (a) restore/create `0044-lsqv2-orb-elimination-by-nsq-replay.md` with real §2/§3.4/§4.4 content and an Accepted status, or (b) re-point all 524 references to the actual 2026-11-01 amendments in ADR 0043 and state the supersession once. Then: fix both dead links, replace every `ADR 0044 §x.y` cite with a resolvable location, and collapse PROPOSED/landed to one status. See also m2, m3.

### B2 — Functional correctness is explicitly unproven, and the evidence chain is empty

**Evidence (all from live, unstruck text).**

| Debt | Site | Exact status |
| --- | --- | --- |
| Replay/search liveness proof | `PhysicalStoreQueue:270` | "**The liveness obligation is NOT discharged** ... the replacement proof — with victim order, eligibility, and a monotone measure — is **owed and undischarged** (ADR 0044 §3.4)" |
| Same debt, restated | `PhysicalStoreQueue:27`, `Block:670/814` | "transfers to the replay/search machinery undischarged"; "owed, not asserted here" |
| Six-frontier monotonicity | `Block:706`, `Block:800` | `g-21` / `test_frontier_monotone.py` — **STATUS: UNMET** — "the test file does not exist on disk and the six-frontier proof is owed, not discharged; this obligation must not be read as satisfied" |
| Red-tests-first invariant | `Block:94` | I8 — **STATUS: PENDING F-56** — "the pass condition cannot be satisfied today and must not be read as satisfied"; the only test on disk is `test_w0_frozen_ports.py` |
| Named tests | mechanical audit | 251 distinct `test_*.py` names; **250 absent**; `o3-block-tests/LSQv2/` has 2 `.py` files |
| Test plans | `Block:513` | "the 15 `docs/block_testplan/` files are **deferred** to their batch"; directory has no LSQv2 plan |
| Implementation | `Block:8`, `Block:13` | declares `pymtl3/o3/lsq_v2/` as the implementation home; **directory does not exist** |
| Gate banner | `Block:34` | "I8 PENDING ... **Gate 2 not green** (`§7 g-21`)" |

**Why it is a blocker.** The question asked was "is this architecture functionally correct". The honest answer is **not proven**: the one correctness-critical proof (that PSQ-full replay/search cannot deadlock the head store) is explicitly disclaimed, the frontier monotonicity proof that underpins all six ordering frontiers is UNMET, and no executable test or implementation exists to discharge either. The specs are admirably explicit about this — but explicit debt is still debt. No sign-off, no cutover.

**Minimum fix.** Discharge the liveness proof with (i) a total victim order, (ii) a victim eligibility predicate, (iii) a monotone measure that strictly decreases per replay round under the commit gate; write `test_frontier_monotone.py`; create the red-test set; create the implementation directory or drop the `Implementation:` claim.

### B3 — The 0044 replacement mechanism does not close at the neighbour boundary

**Evidence.**

- `LSQParentCL:367`: "**[ADR 0044 Gate-2 seam — OPEN.]** The W33 replay-notification tuple ... has **no callee-side mirror in this set**: the IQ promotion-path row is owed at the IQ landing (neighbor spec, out of scope). Until it lands, W33's payload is a landing decision, not a cross-checked seam." Also "**Commit-gate neighbor statement — PARKED**".
- `LSQParentCL:200`: the commit gate reads `psq_cmt_ptr` through the cross-child mesh; "**no dedicated commit-gate port is claimed (delivery PARKED)**".
- `Block:907`: "The LSQv2 set depends on **six external items, all parked/owed** in their owners' files; this row is the list only and **claims no mechanism for any of them**": DTLBProbeCL E2 addendum, IQ W33 mirror, Dispatch deferred insertion, Commit/ROB gate, ReadOperand operand delivery, WriteBack signal-only `create_vec_load`.
- `LSQParentCL:256`: "Dispatch atomicity (**PARKED neighbor consequence** — ADR 0044) ... any Dispatch-side deferral of insertion is a neighbor dependency".

**Why it is a blocker.** The post-ORB design rests on a closed loop: PSQ-full → search victim → `replay_notify` → IQ re-issue from the NSQ holder → commit gate holds the ROB head → resident older entries drain → credits free → victim re-STA. Three of those edges (IQ callee, Commit/ROB gate delivery, Dispatch insertion) are declared owed/parked. Without them, the "head case dissolves by waiting" argument (`PhysicalStoreQueue:243`) has no executable producer of the replay and no gate to hold the head. This is an integration hole in the *replacement* mechanism, distinct from B2's missing proof.

**Minimum fix.** Land and cross-check W33's callee mirror, the Commit/ROB gate form, and Dispatch insertion timing; then re-state the waiting composition as a closed cycle with all producers named.

---

## 5. Major findings (M)

### M1 — The C-E07 "subsumes" ruling is contradicted by live normative text at five sites

`Block:83` records the ruling: **"'subsumes' is struck — `visibility` is **strictly stronger** than `st_addr_ready` ... Both predicates are kept; they are not merged."** The struck form is correctly applied at `Block:104`, `Block:475`, `Block:810`, `LSQParentCL:212`. But the unstruck wording survives:

| Site | Live text | Location type |
| --- | --- | --- |
| `Block:501` | "the registration/release keyed on the `visibility` condition (§13 R5 — **subsumes addr-ready**)" | §4 sub-block map (normative table row) |
| `LoadQueueRAW:68` | "the visibility condition **subsumes it**" (of `st_addr_ready_frontier`) | §2 interface input row (normative) |
| `LoadQueueRAW:184` | "the rule **subsumes** the addr-ready form" | §7 Gate-2 follow-up |
| `LoadQueueRAW:194` | "the **subsumption argument**" | §7 test-obligation row |
| `Block:830` | "the RAW registration/release key (**subsuming addr-ready**)" | §8 v1 delta row |

This is more than wording. "Subsumes" licenses an implementer to merge or retire `st_addr_ready` and its `C_MA`/strict-gate consumers; C-E07 requires both predicates and both frontiers to remain independent (`LSQParentCL:51/210` still publishes `st_addr_ready` for `C_MA` and StoreSet's strict gate). Note the defensible distinction that *is* available: `LoadQueueRAW:23` correctly says the **key** is SUPERSEDED by visibility; it is the **condition**/rule that must not be called subsumed. The specs do not hold that distinction consistently.

**Fix:** one ruling sweep — replace all five with "supersedes the addr-ready **key**; `visibility` is strictly stronger and the two predicates are not merged", or strike them with a dated C-E07 note.

### M2 — Live ORB text remains inside §7 test obligations

- `Block:709` is a live validation bullet. It begins with a struck `~~ORB eviction of an addr-ready entry~~` and correctly rewrites the first half to replay-limbo, but the second half asserts: "an EXECUTED head store **whose cflows are ORB-resident** (or whose check is in flight) does not retire". The ORB array is deleted (`ADR 0044`, `Block:66`, `PhysicalStoreQueue:270`); this test assertion has no realisable state. It should read "not PSQ-resident / replay-limbo".
- `Block:670` declares in its header "**STRUCK (ADR 0044 ...) the test below is history**", but its body still describes the `PSQ 16/16 + ORB 4/4 + free_credits = 0` exchange in detail and states "**this bullet is the Block-level obligation**". Header and body give opposite instructions about whether the paragraph is binding.
- By contrast `Block:626`, `Block:814`, `PhysicalStoreQueue:377`, `TestbenchInjection:135` are cleanly struck. So this is a local propagation miss, not a systemic ORB revival.

**Fix:** rewrite `Block:709`'s second conjunct; either delete `Block:670`'s body or convert it to a single-line tombstone with a pointer to `PhysicalStoreQueue §3.6`.

### M3 — One gate obligation carries three mutually exclusive statuses

| Site | Status |
| --- | --- |
| `Block:706`, `Block:800` | `g-21` — **STATUS: UNMET** (six-frontier proof owed, test file absent) |
| `VirtualStoreQueue:351`, `VirtualStoreQueue:366` | `g-21` — **STATUS: PENDING (Block §0 I8)** — "the obligation is unmet" |
| `VirtualStoreQueue:366` (same line) | "~~`[g-21]`~~ — **CLOSED (ADR §17)**; cross-ref only, and the id is **DOUBLE-BOOKED**" |

`VirtualStoreQueue:366` simultaneously says CLOSED and PENDING for the same subject, while the obligation's home says UNMET. A gate reader cannot determine whether Gate 2 is red. The id is also double-booked (`[g-21]` the grill flag vs `ADR §20 G-21` the FREE/DEALLOC-follows-RETIRE ruling), which the file does acknowledge — but the status collision is not acknowledged.

**Fix:** one canonical status at the home (`Block §7` = UNMET); all cross-refs quote it verbatim; retire the double-booked local id.

### M4 — The template declaration contradicts the actual chapter layout; history density defeats clarity

`Block:36` declares: "This spec set follows `_TEMPLATE_CL_Block_Spec.md` **Variant B** ... (b) Block §§1–9 do not map 1:1 onto template §0–§9 ... The set follows Template Variant B **as-is, including its §6/§8 shape** (Variant B §6 Test Obligations / §8 Open Items — Template Appendix A item 8)."

Actual Block chapters (`final_evidence_20261106.txt` §LEVEL-2 SECTION HEADINGS): **§6 = End-to-end Flows**, **§7 = Validation and Cutover Gate**, **§8 = v1 Delta and Retirement (cutover, Batch 8)**, §9 = CL Modeling Conventions. The "as-is, including §6/§8 shape" claim holds only for the 14 sub-block specs, not for the Block spec itself, and directly conflicts with clause (b) of the same sentence.

Compounding this, template checklist item 12 requires "no legacy interfaces, **no change-history narrative**; ADR citations carry the normative point, not just a link" (`_TEMPLATE_CL_Block_Spec.md:411`), while the set carries 759 struck spans and 1,453/5,043 history-marked lines. `Block §8` spans lines 743–894 (~150 lines) of past-ruling rows ("the rows below record past rulings and are preserved as history", `Block:745`). A reader must adjudicate every paragraph's live/dead status before using it.

**Fix:** correct the `Block:36` deviation list to describe the Block spec's actual §6/§7/§8 shape; then, once B1–B3 are closed, move the history layer to a single appendix per file so normative text contains no `~~` spans.

### M5 — Self-containment fails at the authority and neighbour boundaries

`Block:13` claims: "**Self-contained:** every rule needed to implement this block is stated here or in one of the 14 sub-block / injection specs it maps (§4); a reader needs no v1 spec and no XiangShan source." Within the 15-file set this is largely true — but the claim is broader than what is delivered:

- **61** "cited, not restated here" sites, including the six frontier fold definitions: Block §0 and Parent §3.4 both delegate to `PhysicalStoreQueue §3.8` (`Block:58/466`, `LSQParentCL:216/217`, `PhysicalStoreQueue:283`). Delegation inside the set is acceptable; combined with B1 it becomes unresolvable.
- `LQSupport:11` explicitly disclaims: "**this file makes NO self-containment claim**; it is a parts library". `Block:13` anticipates and scopes this ("scoped to that file alone") — but a parts library with no self-containment claim is still a dependency a reader must resolve externally.
- `Block:907` six external dependencies, all parked/owed, "claims no mechanism for any of them".
- `Block:908` assumptions register: four owed derivations, "claims no value for any of them" — cflow return/fault bounds, **six frontier samplers**, `L1_HIT_LAT`/`L2_HIT_LAT`, LRQ re-issue rate.
- The six frontier samplers are described as "carried" at `TestbenchInjection:167` ("§4 #4 now carries the six frontier samplers the parent publishes"), while `Block:908` lists them as "owed, **not taken**"; the same `TestbenchInjection:167` sentence also calls them "samplers this file owes". No single site states whether these probes exist, so the observability needed to test the six frontiers is itself a debt.

**Fix:** narrow `Block:13` to "self-contained within the 15-file set plus ADR 0043 and the named neighbour specs", enumerate the external contract explicitly, and close the frontier-sampler producer gap.

### M6 — CL-friendly, RTL-unfriendly: combinational density plus undefined widths/latencies

The spec is **excellent as a CL model**: bounded walks, explicit stop conditions, resume pointers, `≤1 call/interface/cycle`, `@update_ff` / `@update_once` discipline, and no genuine unbounded loops (all 12 `unbounded` hits are negations). It is **not yet an RTL contract**:

| Item | Evidence | Consequence |
| --- | --- | --- |
| 7 prefix reductions per cycle | `PhysicalStoreQueue:287` shared ready mask over `≤ VSQSize` entries, 7 monotone prefix folds in one evaluation | Worst-case combinational path scales with `VSQSize` × 7; no fan-out/banking/timing analysis |
| Full-table CAM passes | `StoreSetCL:135/160` "ONE pass over the whole `VSQSize`-entry table" (128) + `LFSTEntries` (64) invalidating writes in one cycle | 192 comparators + 64 writes in one cycle at parity |
| Global combinational census | 190 `combinational`, 116 `fold`, 108 `CAM`, 20 `age matrix` across 15 files | No `priority encoder` (0), no `timing closure` (0), only 1 `critical path` mention, 3 `RTL` mentions |
| `W` undefined | 122 `\bW\b` occurrences; `Block:352` uses `vec[W]` for the completion vector; enumerating every Block §2 table row's first column (lines 140–311) yields **no `W` row**. Additionally `PhysicalStoreQueue:189` uses `W` as the *waiting-uop placeholder* in the replay-search window — one symbol, two meanings | A width parameter that a synthesist must invent, and a term collision |
| `EpochW` thin | 1 occurrence total (`Block:165`): "config (`n`); **the numeric is fixed by the configuration**" | `epoch` must be identical on `translate_req` and `translate_result`; no value/width is given |
| Latencies unvalued | `Block:908` explicitly lists `L1_HIT_LAT` / `L2_HIT_LAT` as "**unvalued parameters**"; `LoadUnit` uses them 12 + 6 times | Timing-dependent pipeline stages cannot be sized |
| No closure evidence | `priority encoder` 0, `timing closure` 0, `critical path` 1 | No statement of feasibility at the largest parameterisation |

**Fix:** add a §2 row for `W` (and rename the search-window `W` placeholder), pin `EpochW` and the two latency values, and add one "RTL feasibility" subsection per folding site: max fan-in, pipeline split, and a banked/segmented alternative with a stated cycle cost. The existing shared ready mask (`PhysicalStoreQueue:287`) is the right starting point — it already eliminates seven redundant fact evaluations.

---

## 6. Minor findings (m)

| ID | Finding | Evidence |
| --- | --- | --- |
| m1 | Phantom section references survive inside amendment prose: `ADR §2.3` (5 hits), `ADR §302`, `§110`, `RAR §110`, `LRQ §3.10`. `Block:30` and `PhysicalStoreQueue:15` say they were "re-pointed"/"resolved" in 2026-10-19 amendments, but the old strings remain quoted in the amendment itself, so a text search still returns them. | `Block:30/87/289/680`, `LSQParentCL:335`, `PhysicalStoreQueue:15/450` |
| m2 | Chapter-level cites into a non-existent ADR (`ADR 0044 §2`, `§3.4` ×5, `§4.4`) — sub-sites of B1, listed separately so the fix checklist is complete. | `LSQParentCL:242`, `PhysicalStoreQueue:9/27/243/270/272/377`, `StoreUnit:217` |
| m3 | `PROPOSED` (5 lines) vs `landed`/`LANDED` (22) vs `ruled` (86) vs `DELETED` (38) — sub-sites of B1; `VirtualStoreQueue:11` carries PROPOSED and "landed" in the same sentence. | `Block:745`, `LSQParentCL:7/337`, `VirtualStoreQueue:11`, `StoreUnit:362` |
| m4 | `ORBSize` survives only as an over-reserve depth parameter (`Block:66/155/211/212/234`) but appears **86** times with the deleted array's name; `Block:155` strikes `OrbIdxW` correctly. A rename (e.g. `OverReserveDepth`) would remove the recurring misread risk. | `Block:47/211/212/234/284/789`, `PhysicalStoreQueue:450` |
| m5 | §8 "Open Items" in 13 sub-block files are tombstone registers whose entries are all CLOSED/RULED; the genuinely open items (B1–B3, `Parent:367` "[... — OPEN]") live in §7/§3.x prose instead. A reader looking for open debt in §8 finds none. | `LoadQueueRAW:236` "No open item remains **in this file**", `MergeBuffer:262`, `VirtualLoadQueue:226`, `LSQParentCL:367` |

---

## 7. Cross-cutting observation: propagation hygiene is the root cause

Every Major finding is a **ruling that did not reach all of its sites**:

| Ruling | Correctly landed | Missed |
| --- | --- | --- |
| C-E07 "subsumes is struck" | `Block:83/104/475/810`, `LSQParentCL:212` | `Block:501/830`, `LoadQueueRAW:68/184/194` |
| ADR 0044 ORB deletion | `Block:66/626/814`, `PhysicalStoreQueue:270/377`, `TestbenchInjection:135` | `Block:709` (live assertion), `Block:670` (header/body conflict) |
| `g-21` status | `Block:706/800` (UNMET) | `VirtualStoreQueue:351/366` (PENDING + CLOSED) |
| Six-frontier publication | **all sites** (Block, Parent §3.4, PSQ §3.8, LRQ, VSQ) | none — this one was propagated completely |

The contrast is instructive: the six-frontier ruling reached 100% of its sites; the others reached roughly half. **Per-file waves** cannot guarantee cross-file propagation, because no artefact states the full site list. **Recommendation:** for each new ruling, attach a *per-ruling checklist* — "must appear at: `<file:section>` × N" — and deliver the checklist alongside the edit. Concretely, the next sweep should carry a file list for the ADR 0044 re-point (all 15 files), the C-E07 wording (5 sites), and the `g-21` status (3 sites).

---

## 8. Recommended remediation order

| Priority | Action | Closes |
| --- | --- | --- |
| **P0** | Restore or re-point the ADR 0044 authority record; fix `Block:9` / `LSQParentCL:7` dead links; replace all `ADR 0044 §x.y` cites; unify PROPOSED/landed to one status. | B1, m2, m3 |
| **P0** | Land the W33 IQ callee mirror, the Commit/ROB gate delivery, and Dispatch insertion; restate the waiting composition as a closed cycle. | B3 |
| **P1** | Discharge the replay/search liveness proof (victim order + eligibility + monotone measure); write `test_frontier_monotone.py`; create the red-test set; create or drop the `pymtl3/o3/lsq_v2/` claim. | B2 |
| **P1** | One ruling sweep for C-E07 wording (5 sites), `Block:709`/`Block:670` ORB residue, and the `g-21` status/id collision (3 sites). | M1, M2, M3 |
| **P2** | Correct `Block:36`'s deviation declaration; move history to appendices; narrow `Block:13`'s self-containment claim; close the frontier-sampler producer gap. | M4, M5, m1, m5 |
| **P2** | Add `W` / `EpochW` / latency values, rename the search-window `W` placeholder and `ORBSize`, and add one RTL-feasibility subsection per folding site. | M6, m4 |

**Do not** declare Gate 2 green, cut over, or begin RTL derivation until P0 and P1 are closed. The spec itself already says this at `Block:34`, `Block:94`, `Block:706`, and `PhysicalStoreQueue:270`; this review concurs.

---

## 9. Evidence appendix

### 9.1 Artefacts produced by this review (all under `.workbuddy/tmp/`)

| File | Purpose |
| --- | --- |
| `audit_lsqv2_20261106.py` / `lsqv2_audit_20261106.txt` | 13-section mechanical audit over all 15 specs |
| `audit_live_tokens_20261106.py` / `audit_live_20261106.txt` | struck-stripping, live-token, citation-debt, status-flag, neighbour-dependency pass |
| `wrap_specs_20261106.py` / `lsqv2_wrapped/*.txt` | full-fidelity `[L<n>]` line-numbered wrapped copies |
| `show_spec_20261106.py` | exact original-line-range extraction |
| `final_evidence_20261106.py` / `.txt` | frontier wording, subsumes wording, parameter census, exact lines, section headings, disk presence |
| `final_check2_20261106.py` / `.txt` | template declaration, Block §2 first-column census, `unbounded` contexts, Parent §3.4 rows, key normative lines |

### 9.2 Finding-to-site index

`B1` Block:9, LSQParentCL:7, Block:745, LSQParentCL:337, VirtualStoreQueue:11, StoreUnit:217/362, LSQParentCL:242, PhysicalStoreQueue:27/270/272 · `B2` Block:34/94/513/706/800/8, PhysicalStoreQueue:270, VirtualStoreQueue:351 · `B3` LSQParentCL:200/256/367, Block:907 · `M1` Block:83/501/830, LoadQueueRAW:23/68/184/194, LSQParentCL:212 · `M2` Block:626/670/709/814 · `M3` Block:706/800, VirtualStoreQueue:351/366 · `M4` Block:36/745, `_TEMPLATE_CL_Block_Spec.md:411` · `M5` Block:13/58/466/907/908, LSQParentCL:216/217, LQSupport:11, PhysicalStoreQueue:283, TestbenchInjection §4 #10 · `M6` PhysicalStoreQueue:287/189/353, StoreSetCL:135/160, Block:165/352/908 · `m1` Block:30/87/289/680, LSQParentCL:335, PhysicalStoreQueue:15/450 · `m4` Block:47/66/155/211/212/234/284/789 · `m5` LoadQueueRAW:236, MergeBuffer:262, VirtualLoadQueue:226, LSQParentCL:367.

### 9.3 Explicitly not done

No spec file was edited. No file under `docs/reviews/` other than this report was opened. No sub-agent was invoked. No implementation, test, or ADR file was modified. All `file:line` references use the **original** line numbers of the files at HEAD `6f70c191087b68c1518cb9fa10e90688df2f6def`.

---

## 10. Bottom line

The LSQv2 spec set is a **coherent, unusually explicit CL behavioural model** with clean encoding, complete six-frontier publication, a working accept-release/response design, and bounded combinational walks. Its mechanism core is internally consistent and, where it is incomplete, it says so plainly. What prevents a "complete, self-contained, functionally correct, hardware-friendly" verdict is not a design-concept error: it is that the **authority document for the newest and most consequential ruling is missing**, the **correctness proofs and tests it promises are owed**, and the **neighbour interfaces that close its replacement mechanism are parked**. Fix those three, then sweep the five propagation misses, and the set becomes a defensible implementation contract.
