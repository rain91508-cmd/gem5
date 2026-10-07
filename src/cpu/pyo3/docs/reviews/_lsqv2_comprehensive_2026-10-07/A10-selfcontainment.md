# A10 — 自包含性 · 模板合规 · 卫生 专项（LSQv2 15 份 CL 规格）

- **审计日期：** 2026-10-07
- **审计对象：** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md`（15 份）
- **基线提交：** `eabc1d9e62`（本次审计未修改任何被评审文件）
- **判定基准：**
  1. `.trae/skills/pyo3-debug/IMPORTANT.md`（"Spec First"、ADR supersession、`## Status:` 自述优先）
  2. `docs/block_spec_cl/_TEMPLATE_CL_Block_Spec.md`（Variant A 全块 / Variant B 子块；§1–§9 骨架、质量门禁附录 C）
  3. `docs/superpowers/o3_execute/adr/0043-...md` — **其 `## Status:` 行自述为：`Status: Accepted`，且明确宣称 `Application state: ALL SECTIONS APPLIED to the 15 LSQv2_* specs; ZERO OPEN FLAGS`**。这是本次检查 4 的一票否决基准：§8 里任何声称 "ADR-silent / STILL OPEN / 未被裁决" 的条目，都必须与这句自述对撞后判定。
- **项目写作要求（本次基准）：** HW 友好、gem5 可追溯、自包含、不留变更史（作废处只留一行 supersession note）。
- **总体结论：** 15 份文件行尾全部合格；骨架除 VectorLSQ 外全部对齐同一套子块形态；**真正致命的缺陷集中在两类**：(a) `[g-9]/[g-10]/[g-7]` 三批**已被 ADR 0043 §18/§19 裁决的条目在 §8/§0 里仍被写成 OPEN**——其中 4 处构成**同文件互相排斥**；(b) **变更史叙述普遍存在**（约 64 处编辑波次型 "this pass / this wave / Wave-2 / Grill pass / Closure-review pass / fix pass"），并已污染到 §0、§2 参数表、乃至 §7 机器可核验 sweep 的 pass 条件文本里。

---

## 1. 检查 1 — 章节骨架合规

### 1.0 两套合法形态（本项目实际使用的标准）

| 形态 | 适用 | 实际编号骨架 |
|---|---|---|
| **A（全块）** | `LSQv2_Block_Spec.md` | §0 概念+不变量 → §1 Scope and Role → §2 Parameters → §3 External Interface Contract → §4 Sub-block Map → §5 memoryType → §6 End-to-end Flows → §7 Validation and Cutover Gate → §8 v1 Delta and Retirement → §9 CL Modeling Conventions |
| **B（子块，14 份）** | `LSQv2_*_SubBlock_Spec.md` + `LSQv2_TestbenchInjection_Spec.md` | §0 概念/冻结裁决 → §1 接口 → §2 内部状态 → §3 功能 → §4 时序 → §5 出域(Simplifications & Explicitly Out of Scope) → §6 测试(TDD) → §7 v1 Delta → §8 Open Items |

形态 B 与项目要求的 "§0 概念+不变量 → §1 接口 → §2 状态 → §3 功能 → §4 时序 → §5 出域 → §6 FSM/测试 → §7 参数 → §8 CL 约定" 逐项同构（§6 用 TDD 测试义务替代 FSM 章节——子块无自有 FSM，符合模板 Variant B 第 6 条；§7 用 v1 Delta 承载 migration 清单，符合 v2 规范要求；§8 用 Open Items 承载 gap register）。**判定：形态 B 是对模板的合规实例化。**

### 1.1 全 15 份矩阵

| # | 文件 | §0 | §1 | §2 | §3 | §4 | §5 | §6 | §7 | §8 | §9 | 缺/跳/重复 | 判定 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | LSQv2_Block | ✔ §0. Concepts and Invariants (normative) | ✔ Scope and Role | ✔ Parameters and Configuration | ✔ External Interface Contract | ✔ Sub-block Map | ✔ memoryType | ✔ End-to-end Flows | ✔ Validation and Cutover Gate | ✔ v1 Delta and Retirement | ✔ CL Modeling Conventions | **无 §9.2 Assumed decisions；无独立 Open Items 章节** | 合规（形态 A）；见 1.2-① |
| 2 | LSQv2_LQSupport | ✔ Inherited Frozen Decisions | ✔ Interfaces | ✔ Internal State | ✔ Functionalities | ✔ Timing | ✔ Simplifications | ✔ Test Obligations | ✔ v1 Delta | ✔ Open Items | — | 无 | 合规 |
| 3 | LSQv2_LSQParentCL | ✔ | ✔ | ✔ | ✔ (4.1–4.4 齐全) | ✔ | ✔ | ✔ | ✔ | ✔ | — | 无 | 合规 |
| 4 | LSQv2_LoadQueueRAR | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ (None) | — | 无 | 合规 |
| 5 | LSQv2_LoadQueueRAW | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | — | 无 | 合规 |
| 6 | LSQv2_LoadQueueReplay | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | — | **§3.2a 排在 §3.2 之前**（:113 / :125） | 合规（编号倒叙小瑕疵，见 1.2-②） |
| 7 | LSQv2_LoadUnit | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | — | 无 | 合规 |
| 8 | LSQv2_MergeBuffer | ✔ | ✔ | ✔ | ✔ (4.1–4.3) | ✔ | ✔ | ✔ | ✔ | ✔ | — | 无（标题问题见检查 4） | 合规 |
| 9 | LSQv2_PhysicalStoreQueue | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | — | 无 | 合规 |
| 10 | LSQv2_StoreSetCL | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | — | 无 | 合规 |
| 11 | LSQv2_StoreUnit | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | — | 无 | 合规 |
| 12 | LSQv2_TestbenchInjection | ✔ | ✔ RAR Release Injector | ✔ PMA Injection | ✔ Vector Uop Stub | ✔ Responder Obligations | ✔ Determinism | ✔ Test Obligations | ✔ v1 Delta | ✔ Open Items | — | 无（§1–§6 为领域小节而非通用骨架小节，但与 family 形态一致） | 合规 |
| 13 | LSQv2_VectorLSQ | ✔ | ✔ | ✔ | ✔ | **✘ §4 = "Ordering and Policy Rules (normative)"，无 Timing** | ✔ | ✔ | ✔ | ✔ | — | **§4 Timing 整节缺失** | **违规**，见 1.3 |
| 14 | LSQv2_VirtualLoadQueue | ✔ | ✔ | ✔ | ✔ (4.1–4.3) | ✔ | ✔ | ✔ | ✔ | ✔ | — | 无 | 合规 |
| 15 | LSQv2_VirtualStoreQueue | ✔ | ✔ | ✔ | ✔ (4.1–4.2) | ✔ | ✔ | ✔ | ✔ | ✔ | — | **§3.3 → §3.3b → §3.3a → §3.4（字母倒叙）** | 合规（编号倒叙小瑕疵，见 1.2-②） |

### 1.2 骨架层面的不一致清单

- **① Block 缺 open-item 归口，而 §0 I19 携带一条 flagged 架构师选择。**
  `LSQv2_Block_Spec.md:81` 结尾写着 "the alternative is a **generation tag** on `sq_snap` (the ADR 0042 `extended`-counter form) — an **architect choice, flagged, not decided here**"。但 Block 的 §8 是 `v1 Delta and Retirement`、§9 只有 `CL Modeling Conventions`（无 `### 9.2 Assumed Decisions`、无 `### 9.3` 之外的 gap 归口）。模板 §9.2 正是 "Assumed Decisions (grill-reversible, localized)" 的归口，Block 没有实例化它 → 一条 live 的架构师选择落在楔形接缝里，与 ADR 0043 Status 的 "ZERO OPEN FLAGS" 自述也不兼容。
  另外 `LSQv2_Block_Spec.md:584` 的 sweep (f) 要求 "every `[g-*]` flag in this spec has either a tombstone … or an entry in the consolidated register"，但该 sweep 本身依赖 `reviews/` 里的外部 register 文件——这使 Block 的 "自包含" 依赖发布根目录外的物件。

- **② 字母后缀编号倒叙（2 处，表述瑕疵）。**
  - `LSQv2_LoadQueueReplay_SubBlock_Spec.md:113` `### 3.2a The visibility frontier …` 出现在 `:125` `### 3.2 Blocking initial values and wake conditions` 之前。虽然 3.2a 是后加的插入块，但编号 3.2a 在 3.2 之前会让 "§3.2 首个 `#` 出现在 113 行" 的机械扫描失败。
  - `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:131/142/152` 顺序为 `3.3 → 3.3b → 3.3a → 3.4`，同 class 问题（本应是 3.3 → 3.3a → 3.3b）。

- **③ §4 语义统一性：** 除 VectorLSQ 外，14 份的 §4 都是 Timing，且都至少含 "Intra-pass order / Layer mapping / Latencies" 三类内容之一向的 clear statement（见 5.3 的 lat 计数：仅 VectorLSQ `latency` 词频 = 0）。

### 1.3 VectorLSQ 偏离的判定：**模板违规（不是合理偏离）**

**事实：**
1. `LSQv2_VectorLSQ_SubBlock_Spec.md` 的 §4 标题是 `## 4. Ordering and Policy Rules (normative)`（:140），内容是 7 条策略规则（保留 vs 参与、`vstart`、tail、whole-chunk、`EEW = 64`、cflow 完成乱序、no same-uop matching）。**全文件无 Timing 章节**：`@update_once` 出现 1 次（§2 状态变更纪律）、`@update_ff` 1 次、字符串 `latency` **0 次**（其余 13 份子块 + TB 为 1–6 次）。
2. 模板 Variant B 第 2 条明确要求子块 **Keep §1 Interfaces, §2 Internal State, §3 Functionalities, §4 Timing**；把 §4 Timing 列为"保留项"而非"可选/可替换项"。出域 §5 也在可接受的小 YOUR OWN 位置——不能把它前移一位挤掉 Timing。
3. 模板允许"在合理处偏离，但需注明理由"。**本文件没有任何一处注明"为什么这条块不需要 Timing"**（没有 deviation note，没有 pointer 到别的文件的时序合约）。
4. 后果是真实的，不是纸面：VectorLSQ 的 `uops[]` 记录是 "在 `execute_vec_load` accept 时释放"（§3.2 #4）、"STA completion ∧ STD trigger delivered"（§3.3 #3）这类 **多周期生存期** 对象。没有 §4 就没有 CL 层映射（哪一层 buffer `pending_*`、哪一层清 `state_uops[]`）、没有操作延迟表（`accept_vec_uop` → `uops[]` 可见的周期）、没有 per-cycle phase ordering（同一拍里 record free 与 issue 谁先看到谁）。这三个空缺都得去 StoreUnit §4 / parent §4 拼。

**判定：违规。** 但**违规的修复方向不是删除这些规则**——它们是有 norm value 的（尤其 #5 whole-chunk `EEW = 64` 与 #6 `DcacheWritePorts` 同拍上限）。**合理偏离的形式**应是：保留 `## 4. Timing`（即使 slim，也要给 CL 层映射 + 延迟表 + phase ordering），把 7 条策略规则下沉为 `### 3.x Ordering and Policy Rules` 或 `### 4.x`，并在 §4 顶部加一行 deviation note 说明策略为何与时序并置。若确实选择 "本块无状态时序"，则按模板 "如果某节真空就写 `N/A: {reason}`" 的要求，写成 `## 4. Timing — N/A:` + 理由并指向 StoreUnit/parent §4，**而不是把另一个不同性质的节在 §4 槽位里**。

---

## 2. 检查 2 — 不留变更史（重点）

### 2.1 全集合命中矩阵（词频 = 出现次数，非行数）

| 文件 | this pass | this wave | Wave-2 | Grill pass | Closure-review | fix pass | renamed | was previously | used to | until/before this pass | 合计 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| LSQv2_Block | 9 | 1 | 1 | 1 | 1 | 0 | 3 | 0 | 1 | 3 | **20** |
| LSQv2_LQSupport | 1 | 0 | 1 | 0 | 0 | 1 | 0 | 1 | 0 | 0 | **4** |
| LSQv2_LSQParentCL | 5 | 1 | 3 | 2 | 1 | 1 | 1 | 1 | 1 | 1 | **17** |
| LSQv2_LoadQueueRAR | 3 | 2 | 1 | 0 | 1 | 1 | 0 | 0 | 0 | 0 | **8** |
| LSQv2_LoadQueueRAW | 11 | 1 | 3 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | **16** |
| LSQv2_LoadQueueReplay | 2 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 3 | 0 | **6** |
| LSQv2_LoadUnit | 3 | 2 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **6** |
| LSQv2_MergeBuffer | 3 | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 1 | **7** |
| LSQv2_PhysicalStoreQueue | 1 | 0 | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | **4** |
| LSQv2_StoreSetCL | 6 | 1 | 1 | 6 | 1 | 1 | 4 | 0 | 0 | 0 | **20** |
| LSQv2_StoreUnit | 5 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **6** |
| LSQv2_TestbenchInjection | 3 | 1 | 2 | 2 | 0 | 1 | 2 | 0 | 0 | 0 | **11** |
| LSQv2_VectorLSQ | 5 | 1 | 1 | 1 | 0 | 0 | 2 | 0 | 0 | 1 | **11** |
| LSQv2_VirtualLoadQueue | 2 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **3** |
| LSQv2_VirtualStoreQueue | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **2** |
| **合计** | **60** | **12** | **18** | **17** | **7** | **5** | **13** | **2** | **5** | **6** | **≈145 词次** |

（"this pass" 合计 74 为 grep 全集合计数，含 grep 跨行重复；表中分文件计数 60 为 `-c` 行数口径；二者差异来自单行多次出现。）

### 2.2 合法 vs 违规的判定口径

先划一条分界——**流水线 pass 语义是合法的**（"这一次通过流水线的那一遍"），**编辑波次语义是违规的**（"这次改文档的那一波"）。

**合法（`this pass` = pipeline pass，保留）：**
`RAW:67`("the load must land in LRQ this pass, not the next")、`RAW:95`("this pass produced a readable")、`RAW:131`("this pass's revokes")、`LRQ:14`("a cflow that cannot complete this pass")、`LoadUnit:139/143/156`、`StoreUnit:66/132`、`VLQ:113`("covered by this pass's scan")。约 10 处。

**违规（编辑波次叙述）：约 64 处，覆盖 15/15 文件。** 典型形态是「在某 PASS[X] 之前数据结构是 Y，本波改成 Z」——这正是本套最常被违反的一条，因为它把"当前真值"埋进了"上一版是什么"的叙述里。

### 2.3 最重要的违规（按严重度排序）

| 级别 | 位置 | 原文要点 | 为什么违规 / 应当怎么改 |
|---|---|---|---|
| **M** | `LSQv2_LSQParentCL_SubBlock_Spec.md:250`（§7 v1 Delta **整节**） | "…the W1–W21 wiring table (**W19b/W4a/W20 added at the grill pass; W4b/W21 at this pass**)…**Wave-2 review pass (the ADR §15 rulings + the P-family review; this pass — spec-fix implementer)**…**Grill pass (ADR §16/§17 — this pass, family P)**…" — 单行内 **7 次** "this pass"，且用三个 review wave 名作为段落组织者 | **确认为"（这次审查波）按 pass 组织"**——用户线索命中。v1 Delta 是给 migration 审计看的单次结算表，不是 changelog。应压平成一张 "v1 artifact → 当前处置" 表，行内只留 § 落点与 ADR 依据；任何 "某环节是在哪一波加的" 都删掉。修复方向：把每个 wave 名换成对应 ADR §（如 §16/§17 → ADR 0043 §16/§17 的具体裁决名），并在必要时保留**一行** `**SUPERSEDED (ADR §15 R1):** …`。 |
| **M** | `LSQv2_LQSupport_SubBlock_Spec.md:150`（§7 v1 Delta **整节**） | "Gate 2 (ADR 0043): … **Gate-A/B/C fix pass:** … **Wave-2 review pass (ADR §15 + the P-family review):** …" | 同上，用户线索确认。同类的还有 `:33`("This row was previously an *interim reconciliation*…")、`:156`("removed by this pass")。 §7 的读者只想拿到"当前外部接口的处置是什么"，不需要知道 reconciliation 是 interim 还是 ruled。修复同 parent。 |
| **M** | `LSQv2_LoadQueueRAW_SubBlock_Spec.md:22`（在 **§0 Inherited Frozen Decisions** 里） | "ADR 0043 §14 G-1's AMENDMENT (MC-13) — the age operand is `vsq_id`, NOT `rob_idx`. **THIS SPEC IS THE CONSUMER-SIDE HOME of the re-key, and the wave-2 pass did NOT land it here (it landed in the PSQ only) — this pass closes it.**" | 变更史污染到 §0 概念/冻结裁决区。§0 只该出现"当前真值 + (ADR 依据)""。应改写为纯规范性陈述 + 一行 supersession note 指向该 ADR 条款；"wave-2 没落到这里" 是 process 事实，不属于 spec。同类：`RAW:37/213/215/217`、`RAR:35/174/177`、`VectorLSQ:203/217/222/227`。 |
| **M** | `LSQv2_Block_Spec.md:581/584/682/684`（**§7 机器可核验 sweep 的 pass 条件文本**） | "…those rows are **added by this pass**: `RarIdxW`…"; "are **stale as of this pass** — read-only here"; "**Re-measured this pass (BLK-03/BLK-04):**" | 最隐蔽的一类：sweep 被要求"machine-checkable parameter/property relations"，却把 pass 条件写成"本波重测"。机器可核验断言必须写成**对文本状态的属性**（"the set of declared `IdxW` symbols equals the set of used ones"），绝不能写成"本波已修正"。同样 :582 的 "(d) frontier spelling" 也嵌了 "Re-measured this pass"。 |
| **M** | `LSQv2_Block_Spec.md:125/126/131`（§2 **参数表单元格**） | "`RarIdxW` … — **MC-18/BLK-03: this row is the home RAW:34 and RAR:32 cite …; it was missing until this pass.**"；"`MaxThreads` … **S1a CLOSED by ADR §17 (this pass): the value is stated, not left TBD.** …**Tombstone:** the former `[GAP S1a]`…" | 参数表的单元格是实施者的取值来源，不是审计史。删除 "it was missing until this pass" / "(this pass)" / "Tombstone: the former …"，只留 `RarIdxW = IdxW(RARSize)` + 指向 Block §2 one-width-home 规则。S1a 那条可保留 **一行**：`**Formerly [GAP S1a] — SUPERSEDED (ADR §17): value = 1, parameterized (P.MaxThreads), not LSQv2-owned.**` |
| **M** | `LSQv2_Block_Spec.md:335`（§3.5(a) 的**代码块内部**） | `# before this pass NOTHING fed it in (Block's listing had no field and the…` | 出现在一张代码/Listing 注释里——实施者会把它当逻辑注释抄进去。代码块内不允许出现编辑史，只允许 shipping 语义注释。 |
| **M** | `LSQv2_Block_Spec.md:215` > **[L10] note** | "**The `+1` slack this note used to carry** was local arithmetic on a Block parameter with no named parameter and no ADR ruling behind it…" | 属于"作废处"——但叙述了三行，不是"一行 supersession note"。压缩为一行 `**SUPERSEDED (ADR §16/§17; Block §2.3): `accept_vec_uop` bound = `VLoadPorts`, no `+1`**`。 |
| **M** | `LSQv2_StoreSetCL_SubBlock_Spec.md:184/190/201/204`（§7 + §8） | "**Grill pass (ADR §16/§17 — the `[g-*]` grill; this pass):**"; "**Re-verified this pass: ADR §16 and §17 … contain no CSR name**"; "exactly the per-file edit-without-the-sibling defect **this pass exists to avoid**"; "no new `[g-*]` id was coined **by this pass**" | §8 的 open-item 登记被写成本文档的编辑自我叙述（"这一遍为了避免 X 缺陷所以不改"）。Open Items 应登记**待裁决的事实 + 机制住地**，不登记写作纪律。 |
| **M** | `LSQv2_MergeBuffer_SubBlock_Spec.md:225`（§8 item 6） | "VectorLSQ §1.2's `alloc_slot` payload row — this file's sender, **mirrored verbatim before this pass** — does not list `seqnum` … **that hop is VectorLSQ's row to state and this pass may not edit it**" | open item 被"本文档这一遍不能跨文件改"这一工作流约束包住。应抽掉 "this pass may not edit it"，只留 "`<carrier>` 未在任何 file-state'的 `alloc_slot` payload row 上说明——归口 VectorLSQ §1.2"。 |
| **m** | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:280`（§8 末） | "**The staler cross-file claims in this file — corrected this pass (they were false at HEAD).** Three earlier notes are **struck**, not re-flagged:" | 理解其意图（三条 struck notes 以 tombstone 形式保留尚可接受），但标题句本身就是变更史叙述。应改为 "**Struck notes (superseded claims — retained as tombstones):**"，三项各一行。 |
| **m** | 其余单句：`VectorLSQ:203/222`、`VLQ:190`、`TB:107/111/115`、`PSQ:44`、`LSQParentCL:50/244/246/269`、`StoreUnit:172/236/300` | "this wave / this pass / Added this pass" | 逐句压缩成 supersession note 或删掉。 |

### 2.4 合规的部分（应保留）

- 全集合 **135 处 `SUPERSEDED`** 标记中，绝大多数是**单行**形式（`**SUPERSEDED (ADR 0043 §x/§y):** <旧规则的替代表述>`），附在 §0 冻结裁决列表、§2 struck 字段表、§7 strike 表上——这**符合"作废处只留一行 supersession note"**，处置方向正确，不属于违规。
- 需要区分：本套的违规不是"有 supersession note"，而是"**在[A] 的位置上写了比对 [A 的前身] 的段落**"。

---

## 3. 检查 3 — 自包含

### 3.1 逐份矩阵（自包含 = 核心术语首次出现处有定义，或明确指向定义所在的 文件 §）

符号：**D** = 本文件定义；**P✔** = 明确指向 `Block §0`（或其他命名处的具体小节）；**P~** = 文件内某处提到 "Block §0" 但**不在首次使用处**、且无 "part of this spec by inclusion" 声明；**✘** = 既无定义也无指向。

核心术语取全集合高频、且构成 cflow 机制骨架的六个：`cflow`、`flow`、`ORB`、`VSQ id`（= `sq_phys_idx`）、`nsLsElem`、`is_before/is_not_before`。

| # | 文件 | cflow | flow | ORB | VSQ id / sq_phys_idx | nsLsElem | is_before/is_not_before | 自包含判定 |
|---|---|---|---|---|---|---|---|---|
| 1 | Block | **D** §0:33 | **D** §0:32 | **D** §0:50 | **D** §0:40/46 | **D** §0:37 | **D** §0:57（自述 "set's ONLY definition"） | ✔ 词汇权威 home |
| 2 | LSQParentCL | **✘**（32 次 ORB/72 次 cflow/8 次 "VSQ id"， preamble 只点 Block §3/§4，**未点 Block §0**） | ✘ | ✘ | ✘ | P~ §3.6 | P~ | **✘ 失败**（preamble:9 明写 "Self-contained: this spec + Block §3 …"，与其用法矛盾） |
| 3 | LQSupport | **✘**（18/31/3 次；preamble 只点 Block §2/§4；§3.5 反而断言 "this library never sees a VSQ id"，却不告诉他爹那是啥） | ✘ | ✘ | ✘ | P~ §1.1a | n/a | **✘ 失败** |
| 4 | LoadQueueRAR | P~ (§0 + Block §0 引用共 4 处) | D §0 等价 | P~ | n/a | P~ | P~ | ⚠ 部分（无 first-use pointer） |
| 5 | LoadQueueRAW | P~ (Block §0 引用 4 处 + §0 专门 MC-13 bullet) | P~ | P~ | **D/P✔** §0 MC-13 bullet 明示的 vsq_id key space | P~ | P~ | ⚠ 部分（口径正确但 first-use 未锚定） |
| 6 | LoadQueueReplay | P~ (§0 I17 bullet 点 Block §3.6/§0) | P~ | P~ | P~ | P~ | **P✔** §0/§1.2 写明 "Block §0's predicate — cited, not redefined" | ⚠ 部分偏良 |
| 7 | LoadUnit | P~ (Block §0 引用 9 处) | P~ | P~ | P~ | P~ | P~ | ⚠ 部分 |
| 8 | MergeBuffer | **P✔** preamble 点 §0 (merge-buffer slot) | P✔ | n/a | n/a | P✔ | n/a | ✔ 良 |
| 9 | PhysicalStoreQueue | **P✔** preamble 点 §0 (concepts/invariants) | P✔ | **D** §3.6 机制 home | **P✔** §1 entry-identity note（并且通过 `PsIdxW`/`OrbIdxW` 显式区分 sq_phys_idx） | P✔ | P✔ | ✔ 良 |
| 10 | StoreSetCL | P~ | P~ | P~ | **P✔** §0/§1.1 明示 `vsq_id` = 每 uop VSQ id（并声明 `ss_dep.sq_idx` 别名声明一次） | P~ | P~ | ⚠ 部分 |
| 11 | StoreUnit | **P✔** preamble 点 §0 (cflow concept) | P✔ | P✔ | **P✔** §1 key 明示（与 PSQ §1 一致） | P✔ | P✔ | ✔ 良 |
| 12 | TestbenchInjection | P~ (§0 多处引用) | P~ | P~ | n/a | **P✔** §3 "The stub computes `nsLsElem` from `(VLEN, EEW, vecMode, nf)` per the VectorLSQ spec §2 formula" | n/a | ⚠ 部分 |
| 13 | VectorLSQ | **P✔** preamble 点 §0 (Flow/Uop/Cflow, `uop_id`, `nsLsElem`/`psLsElem`, I1/I12/I15/I16) | P✔ | P~ | P✔ | P✔ | n/a | ✔ 良 |
| 14 | VirtualLoadQueue | P~ | P~ | P~ | n/a | n/a | **P✔** :117 明写 "**is_not_before** is Block §0's predicate (MC-11 — cited, not redefined)" | ⚠ 部分 |
| 15 | VirtualStoreQueue | **P✔** preamble 点 §0 (concepts/invariants) | P✔ | P✔ | **D**（本结构体即 VSQ-id 空间的所有者，§3.3b ring bound） | P✔ | P✔ | ✔ 良 |

### 3.2 用户线索核实（parent / LQSupport）

**线索成立。** 两处均为「既无定义、也无到 Block §0 的首次使用指向」：

- `LSQv2_LSQParentCL_SubBlock_Spec.md`：`cflow` 72 次、`ORB` 32 次、`VSQ id` 8 次。**§0（:11–21）全文无一处术语定义，也没有"Block §0 概念以引用形式并入本 spec"的声明**；§0:19 只是说 "the parent never sees flows **or cflows** (cflow computation is VectorLSQ/STA-LDU territory)"——这是**职责声明**，不是定义。而 preamble `:9` 又写了 "**Self-contained:** this spec + Block §3 define the whole external surface"。**自包含声明与术语来源缺失直接冲突。**
- `LSQv2_LQSupport_SubBlock_Spec.md`：`cflow` 18 次、`ORB` 31 次、`VSQ id` 3 次。§0:18 使用 the ORB Is Free-list + Linked-list managed"却不定义 ORB 是什么、为何存在；§1.1 使用 "STA-time **cflow** allocation" "one uop's whole **cflow** set" 作为论据核心；§3.5 甚至断言 "the VSQ-id space is the VSQ's own, and this library **never sees** a VSQ id" —— 用了一个没定义的词去划边界。preamble 只点 Block §2（sizes）/§4（map），**未点 §0**。全文件 "Block §0" 仅出现 1 次。

**补全项（用户线索之外）：** 另有一类"软自包含失败"是 **P~**（全文件某处引用 Block §0，但不在首次使用处、且缺 "part of this spec by inclusion" 声明）。涉及 RAR(4 处引用)、RAW、LRQ、LoadUnit、StoreSetCL、TB、VLQ。风险等级低于 ✘，但在模板要求 "shared concepts may be inherited by explicit reference ({Other} spec §0 — part of this spec by inclusion)" 的口径下仍未达标。推荐的一次性修复：在每份子块的 §0 首行加一句 `"Block §0 (concepts and invariants) is part of this spec by inclusion; every undefined named term below is defined there."`——一行，全集瞩目。

### 3.3 同文件互斥口径清单（最危险的一类，全列）

以下 5 组，全部是**同一个文件内部**对同一事实给出不能同时为真的两种口径。这类缺陷比跨文件冲突严重：跨文件还能靠"两#ifdef 两份 Main"仲裁，同文件互斥会让单一读者直接导出错误实现。

---

#### 【同文件互斥 #1】`LSQv2_VirtualStoreQueue_SubBlock_Spec.md` — `g-10`（`barrier_processed` setter）

三处共存：

- **否定侧（§8:269）**
  > `- **[g-10 — STILL OPEN; the parent's]** `barrier_processed` setter: ADR 0043 names the flag and its companions but not its producer (v1's `fence_complete` is dead). §1.1 carries a `set_barrier_processed` callee with the producer marked TBD — the parent's release path must own it. **Not ruled by ADR §16/§17** …`

- **肯定侧 A（§1.1:39，接口表）**
  > `| `set_barrier_processed` | **parent — the rob-keyed ROB-head walk (RULED, ADR §19 `g-10`)** | `(tid, vsq_id)` | ≤ 1/cycle | …`

- **肯定侧 B（§3.6:168）**
  > `1. `barrier_processed` lives on the VSQ entry ctrl (setter: `set_barrier_processed` …). **The producer is RULED (ADR §19 `g-10`): the parent's rob-keyed ROB-head walk.**`

**为什么是错：** ADR 0043 §19 确实裁决了 —— "`barrier_processed` setter rides the parent's existing rob-keyed ROB-head walk … **Closes `g-10` (VSQ §1.1/§3.6, parent §2/§8, Block §6.5)**"。§8:269 的三句话全部为假：(i) "ADR 0043 names … but not its producer" 假；(ii) "§1.1 … with the producer marked TBD" 假（§1.1 就写着 RULED）；(iii) "Not ruled by ADR §16/§17" 是稻草人（裁决在 §19，不在 §16/§17）。**读 §8 的实施者会认为 setter 无生产者而去自造一条 "parent release path"，与 §1.1/§3.6 的 rob-keyed walk 冲突。**

**纠正方向：** 把 §8:269 替换为一行 tombstone：`~~**[g-10]**~~ — **CLOSED: RULED by ADR §19** — the setter's producer is the parent's rob-keyed ROB-head walk (§1.1, §3.6 #1)；do not invent a release-path producer.` 同时在 §8 顶部加一句 "本档 S8 仅保留未被 ADR 覆盖的条目；已裁决项只在单个 tombstone 行中登记"。

---

#### 【同文件互斥 #2】`LSQv2_Block_Spec.md` — `g-10`（同上，但在全块的 §0 概念表里）

- **否定侧（§0:48，VSQ-id frontiers 概念行内）**
  > `…**and it holds at a barrier VSQ entry until `barrier_processed`** (ADR §10 companion (2) … ; **the flag's producer is still `[g-10]` — ADR 0043 names `barrier_processed` but not its setter**)…`

- **肯定侧（§6.5:528，Fence & non-spec 流程）**
  > `Six companions: (1) `barrier_processed` on the VSQ entry ctrl **[g-10 — CLOSED: RULED by ADR §19.** the setter's producer is the **parent'**s [rob-keyed ROB-head walk]…`

**为什么是错：** §0 是 15 份文件共享的词汇权威（自称 "family's vocabulary"），其子子孙孙采信的就是 §0:48。§0:48 与同文件 §6.5 互斥，因此"false open"会经由 §0 向全集合扩散（ADR §19 的 "Closes `g-10` … Block §6.5" 明确点名了 §6.5，正是这一处）。这是本组里辐射面最大的一条。

**纠正方向：** 把 §0:48 尾句从 "the flag's producer is still `[g-10]`" 改为指向 §6.5 的.iterator 引用：`the setter is the parent's rob-keyed ROB-head walk (ADR §19 `g-10` — §6.5)`；并在 §7 的 (f) gap-register sweep 里把这条加进"易复发清单"。

---

#### 【同文件互斥 #3】`LSQv2_StoreSetCL_SubBlock_Spec.md` — `g-9`（vector-LFST CSR）

- **肯定侧 A（§8:190 标题）**
  > `- **[g-9 — CLOSED: RULED by ADR §18 (the architect's ruling after the grill pass).]** The vector-LFST CSR's **name/address** (**and default** …)`

- **肯定侧 B（§8:204, item 5）**
  > `5. **`[g-9]` was the only flag in this file that had to reach the architect — it is now CLOSED (ADR §18: `slvpredctl.VEC_LFST_ENABLE` = bit 9 of `0x5C2`, reset 0).**`

- **否定侧（§8:189 intro）**
  > `**…this spec carried five `[g-*]` flags — `g-22`, `g-P7`, `g-P5`, `g-dealloc-source`, `g-9` — and the grill CLOSED four of them… `[g-9]` is the ONE flag that SURVIVES, and it survives because the grill did not rule it, not because it was overlooked.**`

- **并且 §8:190 的正文与其自身标题互斥**
  > `**Re-verified this pass: ADR §16 and §17 … contain no CSR name, address or default for it** … **This is an architect parameterization ruling, not a spec fix:** set at parameterization; **no name, address or default is invented here** (§5). Consequence for tests: `test_vector_lfst_csr.py` (§6) must take the CSR identity as a **parameter injected at construction** … it must **not** hardcode a register number.`

即：**标题宣布已裁决，正文宣布名字/地址/默认值都不存在**。而 ADR 0043 §18 白纸黑字给了全部三项（`slvpredctl.VEC_LFST_ENABLE`，bit 9，`0x5C2`，reset 0）。

**为什么是错：** 直接导致两侧错误实现。读 intro/正文的实施者会把 CSR 做成"构建期注入参数 + 测试不硬编码"；读 item 5 的实施者会直接写 `0x5C2` bit 9。两 berserk Magistrate 无法共存：ADR §18 同时规定了 "StoreSetCL §5 gains the interface row"（|---- let me 见下 | 检查发现 StoreSetCL §5 并未 nets gain 该行，只有 Block §2.3:213 写了 "CSR-gated" 与值 0，未写 CSR bit 名/地址）。

**纠正方向：** (1) 删 §8:189 的 "the ONE flag that SURVIVES" 句；(2) 把 §8:190 正文改为陈述裁决值本身（`slvpredctl.VEC_LFST_ENABLE`，`0x5C2` bit 9，reset 0），删除 "no name/address/default is invented here" 与 "must not hardcode a register number"（与 TestbenchInjection §8:113 的"可写、可寻址 A/B 目标"硬性互斥，见 #4）；(3) 在 §5 真正补上这条 interfaces row（`VEC_LFST_ENABLE` 作为 StoreSetCL 的 static config input），因为这是 ADR §18 明确要求的 manufactures 动作，目前尚未落地。

---

#### 【同文件互斥 #4】`LSQv2_TestbenchInjection_Spec.md` — `g-9`（同上，四处口径）

| 位点 | 口径 |
|---|---|
| preamble:7 | "§16/§17 (the `[g-*]` grill — `g-5`/`g-6` re-verified as tombstones, **`g-9` left OPEN**; §0's grill bullet, §8)" |
| §0:24 前半 | "**`[g-9]` — CLOSED (RULED by ADR §18 after the grill).** **`slvpredctl.VEC_LFST_ENABLE` = bit 9 of `slvpredctl` (`0x5C2`), reset 0** — a writable, addressable target for A/B tests, with no testbench-only shadow." |
| §0:24 后半（同一 bullet 尾部） | "…so **no name, address or default is invented here** — … if the CSR must be **testbench-writable** for an A/B, **its identity has to be ruled first**, and **until then the harness injects it by construction** the way it injects the PMA table, **never by address**." |
| §8:113 前半 | "**[g-9 — CLOSED: RULED by ADR §18 `g-9`.]** **`slvpredctl.VEC_LFST_ENABLE` = bit 9 of `slvpredctl` (`0x5C2`), reset 0.** The TB therefore has a **writable, addressable target for A/B tests** — it writes bit 9 of `0x5C2`; **no testbench-only shadow exists**…" |
| §8:113 尾 | "…**This is the one flag in this file that needs an architect.**" |
| §8:115 汇总 | "**`g-9` OPEN — the grill does not rule it and nothing is invented.**" |

**四种互相排斥的口径**（CLOSED-已给值 / OPEN-待裁决 / 按地址写 `0x5C2` bit9 / 永不按地址、注入式）。其中 §0:24 是**单句内部自相矛盾**：前半句给出名字+地址+默认值，后半句说"没有名字/地址/默认值被发明、且身份待裁决"。

**为什么是错：** TB 是这一个品种里最客户可执行的文档（"怎样写 vector CSR 的 A/B 测试"）。四个口径会导致三种不同的 harness：(a) 写 `0x5C2` bit 9；(b) 构建期注入开关、测试绝不硬编码；(c) 什么也不做等裁决。而 ADR §18 的答案明确是 (a)。

**纠正方向：** 统一到 ADR §18：删除 preamble:7 与 §8:115 的 OPEN 表述，删除 §0:24 后半段与 §8:113 尾句；§0/§8 各留一行 `**RULED (ADR §18 `g-9`):** `slvpredctl.VEC_LFST_ENABLE` = `slvpredctl`(`0x5C2`) bit 9, reset 0 — TB writes that bit for A/B; no TB-only shadow.`

---

#### 【同文件互斥 #5】`LSQv2_MergeBuffer_SubBlock_Spec.md` 与 `LSQv2_VectorLSQ_SubBlock_Spec.md` — §8 标题 vs 正文

- **标题：** `## 8. Open Items (flagged — **ADR-silent**; for the architect)`
- **MergeBuffer §8:218 正文：** "The `[g-*]` grill closed this file's open list … The five flags this file carried … are all RULED; items 1–5 below are their TOMBSTONES … The three items that remain live (6, plus 7–8 added by this pass) are **cross-file follow-ups and confirmations, not architect questions**."
- **VectorLSQ：** 10/10 条全部以 "CLOSED" 开头（`:226`–`:235`），无一条 ADR-silent。

**为什么是错：** 标题断言 "ADR-silent; for the architect"，正文断言 "无一条是架构师问题"。这是**归结给自己提供要及时 revising**的错误——读者按标题会认为存在需要架构师裁决的缺口。

**纠正方向：** 标题改为 `## 8. Open Items (all resolved — TOMBSTONES + implementation follow-ups)`；MergeBuffer item 6（`seqnum` 上游腿缺失）明确归类为 "implementation follow-up, owner: VectorLSQ §1.2"，与 tombstone 分开两段。

---

### 3.4 跨文件互斥（次危险，一并登记）

| 组 | A 侧 | B 侧 | ADR 裁决 | 判定 | 级别 |
|---|---|---|---|---|---|
| **g-7** | PSQ §8:317 "`[g-7]` — **still OPEN; the parent spec's**"；VSQ §7:264 "`(cross-ref, OPEN — the parent's)`"；VSQ §8:279 "**STILL OPEN; the parent's**" | parent §8:254 "**CLOSED: RULED by ADR §18-era §19**" + 已 `bc_free_sq_entries = min(VSQ-free, floor(free_credits/2))`；Block §2.3/§3.1:286 已 publish 同值 | **ADR §19 g-7 明确裁决并给了公式** | A 侧 3 处假 open；应由 PSQ/VSQ 各换一行 tombstone | **M** |
| **g-14** | VSQ §8:271 "`[g-14]` — **STILL OPEN**; a register-side confirmation" | PSQ §8:318 / StoreUnit §8:296 "`~~[g-14]~~` — **CLOSED** (all three files agree…)" | ADR 0043 中 `g-14` 出现 **0 次** | 三份文件自相左：2 说 CLOSED、1 说 OPEN，**且无任何 ADR 依据支撑任一侧** | **M** |
| **g-9 测试写法** | StoreSetCL §8:190 "must **not** hardcode a register number" | TestbenchInjection §8:113 "it **writes bit 9 of `0x5C2`**; no testbench-only shadow exists" | ADR §18 支持 B 侧 | 同上 2 组 Spread到一个原因 | **M** |
| **g-19 residency notice** | PSQ §8:327 `[g-19-carry]`："§3.2/§3.9 of the **StoreUnit leave the residency notice open**" | StoreUnit §8:299 `[g-19]` **CLOSED**（`write_addr` 返回的 `ps_idx`/`orb_idx` 结构化 id 即为判别器） | ADR §17 行为 batch 裁决 `g-19b`（相邻主题） | PSQ 把 StoreUnit 的已 closed 项登记为 open | **M** |
| **mdp_wakeup 字段名** | StoreSetCL §1.2 拼 `vsq_ids`（生产者） | parent W14 row 与 LRQ §1.2 拼 `sq_idxs`（两个消费者） | 无裁决 | StoreSetCL §8:201 item 2 已诚实记录自身与该接口的两种拼写 —— 登记合规，只是未修 | **m** |

---

## 4. 检查 4 — §8 Open Items 真实性（到 ADR 0043 逐条查证）

### 4.0 查证前提（ADR 0043 Status 行自述）

> `## Status: Accepted — the complete LSQv2 ruling record … **Application state: ALL SECTIONS APPLIED to the 15 `LSQv2_*` specs; ZERO OPEN FLAGS.**`

据此：任何 §8 条目若声称 "ADR-silent / STILL OPEN / not ruled"，必须与公益 trouvé 0043 的具体条款（尤其 §18 的三条closing architect rulings 与 §19 的两条 final rulings）逐字对撞。

### 4.1 全集合 `文件 | §8 条目 | ADR 是否覆盖 | 处置`

| 文件 | §8 条目数 | 条目 ID 列表（状态如原文） | ADR 0043 是否覆盖 | 判定 / 处置 |
|---|---|---|---|---|
| Block | **0**（无 §8 Open Items；§0:48 携一 stray 假 open 见 3.3-#2） | I19 的 "generation tag vs ring bound — architect choice, flagged" | 覆盖（§14 R4 AMENDMENT 已给 prefer(the bound)，tag 为备选） | 应改为 tombstone + 指向 §14 R4 AMENDMENT；无 §8 归口 → 建议补 `### 9.2 Assumed Decisions` |
| LQSupport | 3 | `[g-P6]` TOMBSTONE；`[g-1]` TOMBSTONE；**`[g-P1]` ORB linked-list primitive 边界 — Flagged, not resolved** | g-P6/g-1 ✔（§16）；**`g-P1` 在 ADR 0043 中出现 0 次** | **1 条真 open**（非 "ADR-silent"，是"未被裁决"）；保留，但应加上 "ADR §5 称 ORB PSQ-internal ⇒ 本档义务止于 FreeList 原语" 的收敛句 |
| LSQParentCL | 22 | `g-7`CLOSED、`g-10`CLOSED、`g-3`RULED、`g-11`CLOSED、`g-P4`RATIFIED、`g-2`RULED、`g-5`CLOSED、`g-20`CLOSED、`g-6`CLOSED、`g-P5`APPLIED、`g-PE`CLOSED、`g-16`APPLIED、`g-P7`APPLIED、`g-P2`RATIFIED、`g-V5`APPLIED、`g-L11`CLOSED、**W4b 无名 attribution**（非 flag）、`g-V4`APPLIED、`g-1/g-P6`APPLIED、`g-13`cross-ref、`g-L13`cross-ref、census 15 ids | 全部 ✔ | 0 条真 open。范本Memberships：§8 写法最规范（每条给裁决名 + 机制住地 + 无 residual） |
| LoadQueueRAR | 0（"None."） | — | — | ✔ |
| LoadQueueRAW | 1 项 + 4 tombstones | `[g-store-pc-carrier]` **CLOSED: RULED by ADR §18**；`g-12`/`g-frag1`/`g-L13`/`g-PE` tombstones | 全部 ✔（§18 第三条裁决） | 0 条真 open。仅标题 "**One item, NEW this pass**" 与正文 "CLOSED" 互斥（m） |
| LoadQueueReplay | 5 | `g-L11`/`g-L12`/`g-L13`/`g-L14`/`g-1` —— 全 TOMBSTONED | 全部 ✔（§16/§17） | 0 条真 open |
| LoadUnit | 4 | `g-1`/`g-L11`/`g-L14`/`g-L15` —— 全 TOMBSTONED | 全部 ✔（§16/§17） | 0 条真 open |
| **MergeBuffer** | **8** | 1–5 TOMBSTONES（`g-V6/V7/V8/V9/V10`）；**6 = `seqnum` 上游腿未陈述（真实跨文件缺口）**；7 = `g-5` tombstone 复核；8 = `alloc_slot`/`mb_free_count` 一致性确认 | 1–5、7 ✔（§17）；6 不是 ADR 缺口，是 VectorLSQ §1.2 payload row 未列的编辑缺口；8 无缺陷 | **0 条 "ADR-silent"**；**1 条真 open（item 6，implementation follow-up，owner VectorLSQ §1.2）** |
| PhysicalStoreQueue | 16 | 15 tombstones（`g-2/5/6/12/11/16/17/V4-adjacent/dealloc-source/20/PSQ-17[g-22]/19-carry/21`）+ **`[g-7]` still OPEN** | **`g-7` 已被 ADR §19 裁决**（给 `min(VSQ-free, floor(free_credits/2))`） | **0 条真 open；1 条假 open（g-7）** |
| StoreSetCL | 9 + intro | `g-9`CLOSED(190)/CLOSED(204)/**OPEN(intro 189)**；`F-32`CLOSED；`g-P2`CLOSED；`g-22`CLOSED；`g-P7`CLOSED；`g-P5/g-dealloc-source`CLOSED；`M11`RULED；**item 2 `mdp_wakeup` 字段名 2:1（真实未裁决）**；**item 3 `ssid`/`storeSetHit` 无命名 carrier（真实未裁决）**；item 4 外部 register 陈旧 | `g-9` ✔（§18）；`F-32/g-P2/g-22/g-P7/g-P5` ✔（§16/§17）；**item 2、item 3 在 ADR 中无对应裁决** | **2 条真 open（item 2 / item 3，均被本档自称 "not an ADR §16/§17 item"）**；**1 条假 open（intro 的 g-9 SURVIVES）** |
| StoreUnit | 11 | `g-5/6/12/cc-split/14/15/18/19/19c/19b` —— 全 CLOSED | 全部 ✔（§14/§15/§16/§17） | 0 条真 open |
| **TestbenchInjection** | **5** | `g-5`CLOSED、`g-6`CLOSED、**`g-9` CLOSED(113) vs OPEN(115, preamble:7)**、`g-P4`RULED、汇总行 | `g-9` ✔（§18） | **0 条真 open；但 g-9 在本档内有 4 种互斥口径（见 3.3-#4）** |
| **VectorLSQ** | **10** | 1 `g-V1`、2 `g-V2`、3 `g-V3`、4 `g-V4`、5 `g-V5`、6 `L10`、7 `Q1`、8 `SEGMENT∧nf=0`、9 `Q-4 payload`、10 `g-P9` —— **10/10 全部 CLOSED** | 全部 ✔（§13 R6 / §14 G-11 / §16 / §17 / §18） | **0 条真 open、0 条 ADR-silent** —— 标题 "ADR-silent; for the architect" 完全 false |
| VirtualLoadQueue | 0（"None."） + 2 跨族 residual | (i) MB §1.2 payload tuple 需补 `lq_idx`；(ii) Block §6.1 step 6 需接受 F-32 narrowing | 裁决已下（ADR §17 `g-V8`/Blk pressing），**两处是文本未同步** | 0 条 VLQ 侧真 open；2 条诚实的跨文件 residual（与 MergeBuffer item 6 同类） |
| VirtualStoreQueue | 12 | 9 tombstones（`g-13/V4-adjacent/dealloc-source/R5-facts/20/11/L11/21`）+ **`g-10` STILL OPEN** + **`g-14` STILL OPEN** + **`g-7` STILL OPEN** + struck-notes 段 | **`g-10`、`g-7` 均被 ADR §19 裁决**；`g-14` 三方口径不一但机制已一致 | **0 条真 open；3 条假 open** |

### 4.2 独立复核结论（回应用户给出的初步判定）

> 用户线索：MergeBuffer §8 8/8、VectorLSQ §8 10/10 **全部已被裁决覆盖、0 条真 silent**。

**复核结论：确认为真，但需要一处修正。**

- **VectorLSQ 10/10：** 完全确认。逐条都有具名裁决源（`g-V1`→§14 G-11；`g-V2`→§12 ratified form；`g-V3`→§17；`g-V4`→§17（`set_store_delivery_done`）；`g-V5`→§17（Q-5′ 表）；`[L10]`→MC-5/Block §2.3；`[Q1]`→§18 convention；`SEGMENT∧nf=0`→§13 R6；`Q-4 payload`→已 landed；`g-P9`→§17）。**0 条真 silent，0 条真 open。**
- **MergeBuffer 8/8：** 确认。5 条是 §17 `g-V6…g-V10` 的 tombstone；item 7 是 `g-5`/§14 G-2 的 tombstone 复核；item 8 是"已核对一致、非缺陷"记录。**但 item 6 不是 tombstone**——它是一条真实的**实施缺口**（`seqnum` 由 `[g-V8]` 裁决为 `alloc_slot` 上的 dispatch pass-through，但发送方 VectorLSQ §1.2 的 `alloc_slot` payload row 未列该字段，故 ruling 在本档已应用而 wire 缺一跳）。它不构成 "ADR-silent"，但**确实是一条必须落到 VectorLSQ §1.2 的编辑项**。因此准确表述为：**MergeBuffer §8 8/8 条中 0 条 ADR-silent、0 条架构师问题、1 条 implementable follow-up（owner: VectorLSQ §1.2）**。
- **本次扩展发现（用户线索之外）：** 相同症状在 VSQ/PSQ/TestbenchInjection/StoreSetCL 上更危重——
  - **假 open（已被 ADR 覆盖却仍写 OPEN）共 5 条**：VSQ `g-10`、VSQ `g-7`、PSQ `g-7`、TB `g-9`、StoreSetCL `g-9`(intro)。
  - **同一旗标跨文件作出相反处置共 3 组**：`g-7`（VSQ/PSQ OPEN vs parent/Block CLOSED+已 publish）、`g-14`（VSQ OPEN vs PSQ/StoreUnit CLOSED，且 ADR 无其一 references）、`g-9`（TB 里 4 种口径）。
  - **Stray in §0：** `LSQv2_Block_Spec.md:48` 在 §0 概念表里宣称 `g-10` 未裁决——这是假 open 里辐射面最大的一条（§0 是 15 份共享词汇 home）。
- **全集合真实 open 清点：** ∑ ≈ **8 条**（一个口径下），其中 \mathcal 0 条是 "ADR-silent 架构师问题"：
  1. LQSupport `g-P1`（ORB linked-list 原语归属）
  2. MergeBuffer item 6（`seqnum` 上游腿）
  3. StoreSetCL item 2（`mdp_wakeup` 字段名 `vsq_ids` vs `sq_idxs`）
  4. StoreSetCL item 3（`ssid`/`storeSetHit` 无命名 carrier — sentinel is fragile）
  5. VLQ §8 residual (i)（MB §1.2 tuple 缺 `lq_idx`）
  6. VLQ §8 residual (ii)（Block §6.1 step 6 的 F-32 narrowing）
  7. VSQ `g-14`（register 侧确认，机制已一致）
  8. Block I19（generation tag vs ring bound 的架构师选择倾向 —— 已被 ADR §14 R4 AMENDMENT prefer，实质只剩 preference 记录）

---

## 5. 检查 5 — 卫生项

### 5.1 行尾（CRLF / CR）

命令：`python3 -c "b=open(f,'rb').read(); print('CRLF',b.count(b'\r\n'),'CR',b.count(b'\r'))"`（WSL，`/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl`）

| 文件 | bytes | CRLF | CR | 结论 |
|---|---|---|---|---|
| LSQv2_Block_Spec.md | 219972 | 0 | 0 | ✔ LF-only |
| LSQv2_LQSupport_SubBlock_Spec.md | 24836 | 0 | 0 | ✔ |
| LSQv2_LSQParentCL_SubBlock_Spec.md | 110377 | 0 | 0 | ✔ |
| LSQv2_LoadQueueRAR_SubBlock_Spec.md | 42836 | 0 | 0 | ✔ |
| LSQv2_LoadQueueRAW_SubBlock_Spec.md | 67741 | 0 | 0 | ✔ |
| LSQv2_LoadQueueReplay_SubBlock_Spec.md | 85553 | 0 | 0 | ✔ |
| LSQv2_LoadUnit_SubBlock_Spec.md | 99699 | 0 | 0 | ✔ |
| LSQv2_MergeBuffer_SubBlock_Spec.md | 78884 | 0 | 0 | ✔ |
| LSQv2_PhysicalStoreQueue_SubBlock_Spec.md | 122767 | 0 | 0 | ✔ |
| LSQv2_StoreSetCL_SubBlock_Spec.md | 63289 | 0 | 0 | ✔ |
| LSQv2_StoreUnit_SubBlock_Spec.md | 89297 | 0 | 0 | ✔ |
| LSQv2_TestbenchInjection_Spec.md | 41559 | 0 | 0 | ✔ |
| LSQv2_VectorLSQ_SubBlock_Spec.md | 76896 | 0 | 0 | ✔ |
| LSQv2_VirtualLoadQueue_SubBlock_Spec.md | 36314 | 0 | 0 | ✔ |
| LSQv2_VirtualStoreQueue_SubBlock_Spec.md | 85600 | 0 | 0 | ✔ |

**结论：15/15 全部 `CRLF 0, CR 0`，与 ADR 0043 Status 自述的 "Every spec file is verified LF-only (`CRLF = 0`)" 一致。本项唯一合格项。**

### 5.2 §0 不变量的可执行性

扫描方式：把每份文件里以 `- **I<Digits> ` / `- **INV-… ` / `- **XX-N ` 开头的行识别为不变量条目，检查其文本内是否存在 `*Check:*`（模板 §0 guidance 要求 "Each invariant must be OBSERVABLE — state how to check it at runtime (probe/assertion/field equality), not aspirationally"）。

| 文件 | 不变量数 | 有 `*Check:*` | **无** `*Check:*` | 判定 |
|---|---|---|---|---|
| LSQv2_Block | 19（I1–I19） | 11 | **8 → I6, I7, I8, I9, I10, I11, I13, I14** | 见下 |
| LoadQueueRAR | 1（I13）+ LOD-4 | 0 | 1 | 继承型（Block §0 I13） |
| LoadQueueReplay | 2（I11, I17） | 0 | 2 | 继承型 |
| LoadUnit | 3（I11, I12, I16） | 0 | 3 | 继承型 |
| PhysicalStoreQueue | 1（I3） | 0 | 1 | 继承型 |
| VectorLSQ | 1（I15） | 0 | 1 | 继承型 |
| VirtualStoreQueue | 5（I1, I17, I18, I15, I19） | 0 | 5 | 继承型（较集中） |
| LQSupport / LSQParentCL / RAW / MergeBuffer / StoreSetCL / StoreUnit / TestbenchInjection / VirtualLoadQueue | 0（§0 为 Inherited Frozen Decisions，无自有不变量 **ID**） | — | — | OK（ innovates 由引用继承） |

**Block §0 的 8 条无 Check 条款逐条分级：**

| ID | 行 | 陈述是否可翻成可判定断言 | 分级 |
|---|---|---|---|
| I6 确定性 det=1 | 68 | 可判定（`PYMTL3_DETERMINISTIC_SCHED=1` + 双跑比对），但本行未写 Check | m（建议补 Check） |
| I7 v1 delta 命名 | 69 | 可判定（每个子块 §7 是否点名 v1 §/码） | m |
| I8 先写红测 | 70 | 可判定（每个子块 §6 有无真实测试文件路径） | m |
| **I9 vector boundary** | 71 | **不可判定** —— "mask(`vma`) + tail(`vta`) + `vstart` + full first-fault are IN; **anything beyond is §5 out-of-scope in the vector specs**"。"anything beyond" 无外延，无法写成断言 | **M** |
| I10 无 Sbuffer | 72 | 可判定（结构/端口审计），未写 Check | m |
| I11 无 Uncache queue | 73 | 可判定 | m |
| **I13 train/lookup identity** | 75 | **无 Check，且版本在 ADR 0042 anchor law 里**；正确性依赖跨文档 | **M**（缺可观测点：应指定 `violation_signal` payload probe） |
| **I14 older-result preservation** | 76 | **无 Check**；而它是 RAW/RAR 两侧 nuke/flushAfter 边界的唯一仲裁规则 | **M**（应给 probe：`violation_signal.kind` + squash 起点 vs anchor `rob_idx` 的断言） |

**统计：全集合不变量行数 32（Block 19 + 继承型 13）；"不可判定不变量" = 3 条（Block I9 / I13 / I14）；另有 5 条（Block I6–I8、I10、I11）缺 Check 但可机械化补写。**

### 5.3 HW 友好性扫描

扫描词：`unbounded` / `no bound` / `polling` / `poll every cycle` / `indefinitely` / `eventually` / `scan the whole` / `full linear scan` / `full CAM` / `forever` / `properly` / `as needed`。

| 位置 | 原文 | 判定 |
|---|---|---|
| `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:90` | "Every cycle, the dequeue scan walks from `state_deq_ptr` … and frees the **maximal contiguous prefix** … **The walk is unbounded** (a single `@update_once` pass; §5 drops XS's `CommitWidth=8` scan bound)." | **无界循环**（已在 §5:163 作为 simplification 声明，但仍违反模板附录 C 第 13 条 "no unbounded loops"）。并且它是 §3.5:113 那个 hard-raise 断言的前提（"the scan frees the whole completed prefix … by the end of this cycle"）——**若将来按 XS parity 加上 `CommitWidth=8` 上界，该断言会失效而文档未作任何警示** |
| `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:163` | "**Unbounded dequeue walk** (XS scans `CommitWidth=8`/cycle): a single-pass walk frees the whole contiguous completed prefix … XS-parity would need a width cap — **not modelled**." | 诚实声明，但把 hazard 藏在 §5 里，§3.3/§3.5 无任何反向引用 → 读者在 §3.3 看不到"这个无界是有意且 load-bearing 的" |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:247` | "…**unbounded frontier-fact walks** (XS's ≤4-step advance is a hardware artifact — same CL simplification as VLQ §5)." | 同类：frontier 推进无上界，仅 §5 声明 |
| `LSQv2_LQSupport_SubBlock_Spec.md:53` | "the CL model **scans the whole array per query** — the port numbers are recorded because the write-delay and the RAR initial-value fold depend on the timing, not because of arbitration." | **组合逻辑全队列扫描**。已在 §5:128 以 "No banked write ports / `numWBank=8` banking is a hardware floorplanning concern" 声明为 simplification；可接受但应 twin citation（§1.2 ↔ §5） |
| `LSQv2_StoreSetCL_SubBlock_Spec.md:114–115` + `:140` | "1. Walk `state_storeList`: invalidate every entry with `is_after(entry.vsq_id, squashed_sq_idx)` …"; "`| `squash` | 1 call; the `storeList` walk is a **parallel CAM compare on `vsq_id`**; invalidations + `clear_lfst` commit at `@update_ff` |" | **超宽 CAM + 单拍无界写入**。`state_storeList[VSQSize]` = 128 项的单拍全并行比较 + 每失效一项一次无条件 LFST 失效（最多至 `LFSTEntries` 次写入 `@update_ff` 同拍）。**没有任何每拍失效条目数上限**，也没有暂停/续扫点 |
| `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:135` | "1. cancel-clear | Clear `allocated` on entries with VSQ id `> boundary_vsq_id` — **uop-granular**…" | 整环清除，无每拍上界（被 "≤ 4 cycles" 的恢复包裹） |
| `LSQv2_LSQParentCL_SubBlock_Spec.md:131 / :190` | "7c … **invalidate every record whose `rob_idx` is flushed (`storeList`-shaped walk over the `rob_idx` filter)**"; "Records whose `rob_idx` is flushed are invalidated." | `state_pending_lq` 全阵列 walk，无每拍上界，无 resume |
| `LSQv2_LoadQueueReplay_SubBlock_Spec.md:125` | "### 3.2 Blocking initial values and wake conditions (per cause; **poll every cycle**)" + `:142` "**Re-issue rate: 1/cycle**" | 可接受：这是**每条目组合唤醒条件求值**，且**重发率已显式限 1/周期**；不是代替调度的全局轮询（附录 C 第 13 条所指的 polling 指后者）。建议把标题里的 "poll every cycle" 改成 "combinational re-evaluation each cycle" 以免被后续读者判读为轮询 |
| `LSQv2_VectorLSQ_SubBlock_Spec.md:217` | "**properly**" ( `SPIs properly adds the **symm…`) | 唯一一处 sentence-level 模糊副词，属表述瑕疵 |
| `LSQv2_Block_Spec.md:147` | `uopNum` row 含 "unbounded"（取自 clamp 说明片段） | 误报（描述的不是一个运行时过程） |
| `LSQv2_Block_Spec.md:603` / `LRQ:224` / `LRQ:40` | "polling" 出现在 **retired v1 mechanism** 的描述里 | 误报（正确：已退役） |
| `StoreUnit:213` / `LRQ:168` / `PSQ:175` | "polling" / "eventually" | "eventually" 出现在父辈 liveness north argument 里（`&:168`），是合理性论证而非实现；可接受，但建议明写 MT bounds |

### 5.4 每个 "walk" 的每拍上界与停止条件（完整清单）

用户线索：StoreSetCL §3.4 squash walk 与 ROB-head walk 疑似缺上界。**均核实为成立。** 下表为全集 12 个具名 walk/scan。

| # | Walk | 位置 | 停止条件 | 每拍上界 | 判定 |
|---|---|---|---|---|---|
| 1 | **VSQ ROB-head retire walk**（含 R1 amended gate + R2/R3 trap owner + g-10 barrier resolver） | `VirtualStoreQueue §3.2 #1b:111`（parent W12 → `retire_walk`，`:37`；Block §0 `canWB`:58、§6.2/§6.5） | ✔ 谓词失败即停（`rob_idx` 未被 head retire 覆盖 ∨ `executed`=0 ∨ 未被 `retire_ready` 覆盖）；并有 SETTLED ESCAPE（`:118`） | **✘ 无**（全文件唯一 "≤" 是 §0:25 的接口调用纪律 "≤ 1 call per interface per cycle"，那是 I5 而非 walk bound；无 `CommitWidth`/`uopNum` 派生上限，无 resume 状态） | **缺上界 · 缺恢复点** —— 用户线索确认。最坏情况 CommitWidth × `uopNum`(≤8) 项/拍 |
| 2 | **VSQ FREE/DEALLOC 指针推进** | `VirtualStoreQueue §3.2 #1a:103`（`uop_drained` edge） | ✔ (`allocated`=0 或 drained 未到) | **✘ 无**（"past **every** entry whose `uop_drained` has fired"） | **缺上界** |
| 3 | **VSQ age / ring-distance**（"VSQ age walk"） | `VirtualStoreQueue §3.3b:142–150`（`assert max (dealloc frontier − sq_snap) < VSQSize/2`）；age matrix 由 VSQ enqueue 预计算（LQSupport §3.5:113） | 非迭代过程（pre-computed `age_matrix(a,b)`，Block §3.4/VSQ §1.2） | ✔ 无 per-session 遍历（O(1) 查表） | ✔ 合规（唯一正确的 age 处理） |
| 4 | **VSQ cancel-clear** | `VirtualStoreQueue §3.3:135`（`cancel_after` step 1） | ✔（`vsq_id > boundary`） | **✘ 无**（整环 one-pass） | 缺上界（被 "≤ 4 cycles" 恢复窗口包裹，风险较低） |
| 5 | **StoreSet squash walk**（`storeList` + `clear_lfst`） | `StoreSetCL §3.4:114–115`；§4:140 | ✔（`is_after(entry.vsq_id, squashed_sq_idx)` 全比较） | **半✔**：`:140` 称 "parallel CAM compare"，即 1 拍整阵列 —— **缺每拍失效条目数与 LFST 写入次数的上限**，`state_storeList[VSQSize]`=128 项全并行比较 + 至多 `LFSTEntries`=64 次同拍无效化 | **缺定量上界 · 超宽 CAM** —— 用户线索确认 |
| 6 | StoreSet `free_store` 单条移除 | `StoreSetCL §3.4 #5:118` / §4:141 | n/a（单条） | ✔ "1 call per store-uop dealloc" | ✔ 合规 |
| 7 | **PSQ drain cursor** | `PhysicalStoreQueue §3.5:159–161` | ✔（VSQ 程序序 + link list 尾） | **✔** "up to K = `DcacheWritePorts` beats may be in flight simultaneously; **per-cycle issue ≤ `DcacheWritePorts`**" | ✔ 合规（本项 == 全集合最佳范例，其他 walk 应照此 format） |
| 8 | **PSQ frontier-fact 推进 walk** | `PhysicalStoreQueue §5:247` | n/a | **✘ 明示 unbounded**（"XS's ≤4-step advance is a hardware artifact"） | 缺上界（§5 已声明为 simplification） |
| 9 | **VLQ completion-driven dequeue scan** | `VirtualLoadQueue §3.3:90` + §5:163 | ✔（第一个未完成项） | **✘ 明示 unbounded** | 缺上界（§5 已声明；但它是 §3.5:113 hard-raise 的前提，缺反向引用） |
| 10 | LRQ selection oldest-scan / reissue | `LoadQueueReplay §3.3:142` | ✔（level-1 class + level-2 oldest） | **✔** "the CL model is a **single deterministic oldest-scan**, det=1" + "**Re-issue rate: 1/cycle**" | ✔ 合规 |
| 11 | RAR / RAW 注册-释放 window | `RAR §3.3/§3.4`；`RAW §3.1/§3.2` | ✔（`ld_wb_ptr` / visibility frontier 边界） | ✔ 未做full-scan（注册式 + hashed CAM），且不 vs BLOCK §0 I5 冲突 | ✔ 合规（且废弃了 v1 的 full range scan —— RAW:164 明确取代 `violation_check` full per-thread scan） |
| 12 | parent Q-5′ pending-table squash clear | `LSQParentCL §3.2 row 7c:131` / `:190` | ✔（`rob_idx` flushed） | **✘ 无**（`storeList`-shaped 全阵列 walk，无 resume） | **缺上界** |

**汇总：12 个 walk/scan 中，7 个缺每拍上界（#1、#2、#4、#5、#8、#9、#12），其中 #1（ROB-head retire walk）与 #5（StoreSet squash walk）正是用户点名的两个，均已核实成立。** 唯一写出教科书式上界的是 PSQ drain cursor（#7）——建议把它作为模板样板反向应用到其余 6 处。

---

## 6. 发现清单（B / M / m）

评级定义 — **B**：会导出错误实现（照文档写即得错硬件/错 CL）；**M**：会误导（导致错误决策、重复仲裁、或无谓的等待/重试）；**m**：表述瑕疵（不影响实现，影响审阅效率）。

**计数：B = 4 · M = 14 · m = 7（共 25）**

---

### 【B-1】`LSQv2_VirtualStoreQueue_SubBlock_Spec.md` §8 / 行 269 — 标题：`[g-10] STILL OPEN` 与同文件 §1.1/§3.6 互斥

> `- **[g-10 — STILL OPEN; the parent's]** `barrier_processed` setter: ADR 0043 names the flag and its companions but not its producer (v1's `fence_complete` is dead). §1.1 carries a `set_barrier_processed` callee with the producer marked TBD — the parent's release path must own it. **Not ruled by ADR §16/§17** …`

**为什么错：** ADR 0043 §19 已裁决并点名本/三处："`barrier_processed` setter rides the parent's existing rob-keyed ROB-head walk … Closes `g-10` (**VSQ §1.1/§3.6**, parent §2/§8, Block §6.5)"。而本档 §1.1:39 与 §3.6:168 **已经应用了这条裁决**（写着 "RULED, ADR §19 `g-10`：parent — the rob-keyed ROB-head walk"）。§8:269 的三句话全部与事实相反；它还用 "Not ruled by ADR §16/§17" 做稻草人论证（裁决在 §19）。

**纠正方向（机制，非 diff）：** 把 §8:269 换成**一行** tombstones条目：`~~[g-10]~~ — CLOSED: RULED by ADR §19 — setter = parent's rob-keyed ROB-head walk (§1.1, §3.6 #1); 不得自造 release-path producer`。同时给 §8 加一句全局不变量："本档 §8 只登记未被 ADR 覆盖的项；凡已裁决者一律压缩为单行 tombstones 并给出机制住地。"

---

### 【B-2】`LSQv2_Block_Spec.md` §0 / 行 48 — 标题：`VSQ-id frontiers` 概念行内的 `g-10` 假 open（辐射面最大）

> `…**and it holds at a barrier VSQ entry until `barrier_processed`** (ADR §10 companion (2); **H20/PT-H20: this clause belongs on THIS row, which is the family's vocabulary so a sub-spec adopting it adopts the whole rule** …). … **The flag's producer is still `[g-10]` — ADR 0043 names `barrier_processed` but not its setter**);`

**为什么错：** (i) 与 **同文件** §6.5:528 直接互斥（那里写着 "`[g-10]` — **CLOSED: RULED by ADR §19.** the setter's producer is the **parent**[rob-keyed ROB-head walk]"）；(ii) 本行自我宣称为 "the family's vocabulary"，因此这条假 open 会随15 份文件的术语继承扩散；(iii) ADR §19 点名回收点正是 Block §6.5，却被 §0 否定。

**纠正方向：** 把该从句改为 `the setter is the parent's rob-keyed ROB-head walk (ADR §19 `g-10`; §6.5)`。并在 §7 的 (f) gap-register sweep 的"易复发清单"里加入本处（因为它曾 Because of this type of 一次删除后复发）。

---

### 【B-3】`LSQv2_StoreSetCL_SubBlock_Spec.md` §8 / 行 189 vs 190/204 — 标题：`[g-9]` 同时是 CLOSED 与 OPEN，且同条正文自相矛盾

> `:189` `[g-9] is the ONE flag that SURVIVES, and it survives because the grill did not rule it, not because it was overlooked.`
> `:190` `**[g-9 — CLOSED: RULED by ADR §18 (the architect's ruling after the grill pass).]** The vector-LFST CSR's **name/address** (**and default** …) … **Re-verified this pass: ADR §16 and §17 … contain no CSR name, address or default for it** … **no name, address or default is invented here** (§5). Consequence for tests: … it must **not** hardcode a register number.`
> `:204` `[g-9] … is now CLOSED (ADR §18: `slvpredctl.VEC_LFST_ENABLE` = bit 9 of `0x5C2`, reset 0).`

**为什么错：** ADR 0043 §18 明确给全了名称/地址/默认值/读接口。`:190` 的标题宣布已裁决，正文却宣布"三者都没有"。三种口径无法共存，直接产生三种不兼容实现：`0x5C2` bit 9 硬编码 / 构建期注入不可硬编码 / 等待裁决。此外 ADR §18 要求的落地动作（"StoreSetCL **§5 gains the interface row**"）**至今未做** —— `grep VEC_LFST_ENABLE` 全集合只有 Block §2.3:213（`Unit: 0 (disabled)`，未给出 CSR bit 名/地址）、StoreSetCL §8:204、TestbenchInjection §0:24/§8:113，**StoreSetCL §5 没有这条 interface row**。

**纠正方向：** (1) 删 `:189` 的 SURVIVES 表述；(2) `:190` 正文改为陈述裁决值本身，删除 "no name … invented here" 与 "must not hardcode"；(3) 在 **§5 Interfaces/config surface** 真正补出 `VEC_LFST_ENABLE`（静态配置输入，renamed 到 `0x5C2` bit 9，reset 0，`Okay at the next `alloc_store``）——这是 ADR §18 的强制性落地项。

---

### 【B-4】`LSQv2_TestbenchInjection_Spec.md` preamble:7 / §0:24 / §8:113 / §8:115 — 标题：`g-9` 在单文件内四种互斥口径

> `preamble:7` `§16/§17 … `g-5`/`g-6` re-verified as tombstones, **`g-9` left OPEN**`
> `§0:24` 前半 `**[g-9] — CLOSED (RULED by ADR §18 after the grill).** `slvpredctl.VEC_LFST_ENABLE` = bit 9 of `slvpredctl` (`0x5C2`), reset 0** — a writable, addressable target for A/B tests, with no testbench-only shadow.`
> `§0:24` 后半 `…but **its identity has to be ruled first**, and **until then the harness injects it by construction** … **never by address**.`
> `§8:113` `…it writes bit 9 of `0x5C2`; **no testbench-only shadow exists** … **This is the one flag in this file that needs an architect.**`
> `§8:115` `**`g-9` OPEN — the grill does not rule it and nothing is invented.**`

**为什么错：** TB 是本 CL 里唯一"可执行的操作指引"层（"harness 怎么驱动 vector CSR 做 A/B"）。四条口径分别通往"按地址写 / 不可按地址 / 等裁决 / 已裁决"。而 ADR §18 的答案单一且明确。`:24` 甚至是**单句内部自相矛盾**（前给值、后说没有值）。

**纠正方向：** 全文件统一到一行评级语句：`**RULED (ADR §18 `g-9`):** `slvpredctl.VEC_LFST_ENABLE` = `slvpredctl`(`0x5C2`) bit 9, reset 0 — TB 直接写该 bit 做 A/B；无 TB-only shadow。` 删除 preamble:7 / §0:24 后半 / §8:113 尾句 / §8:115 的 OPEN 表述。**同时注意 §8:114 的悬空引用**（见 m-5）。

---

### 【M-1】PSQ §8:317 · VSQ §7:264 · VSQ §8:279 — `g-7` 三处假 open（谣第一条劈 directosto Block/parent 已 publish）

`PSQ:317` "`[g-7]` — **still OPEN; the parent spec's** … **not ruled by ADR §16/§17**"；`VSQ:279` 同；`VSQ:264` `(cross-ref, OPEN — the parent's)`。而 `parent:254` 写着 "`[g-7]` — **CLOSED: RULED by ADR §18-era §19** … publishes **`min(VSQ-free, floor(free_credits / 2))`**"，`Block:286` 的 `bc_contribution` row 也已 publish 同一公式。ADR 0043 §19 `g-7` 明文裁决。**纠正方向：** 三处各换一行 tombstones 并落下 cited formula。

### 【M-2】VSQ §8:271 vs PSQ §8:318 / StoreUnit §8:296 — `g-14` 相反处置，且 ADR 无 references

VSQ 说 "STILL OPEN（register 侧确认）"，PSQ/StoreUnit 说 "CLOSED（三份文件一致）"。`grep -c 'g-14' 0043-*.md` = **0** —— 任一侧都拿不到 ADR 依据。**纠正方向：** 三份统一为一行 tombstones，明确写 "no ADR ruling exists for this id；de facto closed by textual agreement of Block §0 `sq_phys_idx` row / StoreUnit §1 / PSQ §1"；如认为仍需 register 动作，就把它降级为"待 consolidated register 更新"，而不是 "STILL OPEN"。

### 【M-3】PSQ §8:327 vs StoreUnit §8:299 — `[g-19-carry]` 把已 closed 项记成 open

PSQ 称"StoreUnit 留下 residency notice open"；StoreUnit 的 `[g-19]` 已 CLOSED 并给出 `ps_idx`/`orb_idx` 结构化判别器。**纠正方向：** PSQ 把 `[g-19-carry]` 改成 cross-ref tombstones，指向 StoreUnit §8:299 的判别机制。

### 【M-4】MergeBuffer §8 标题 与 VectorLSQ §8 标题 — "ADR-silent; for the architect" 与正文全 closed 互斥

两档 §8 标题均自称 `flagged — ADR-silent; for the architect`，但 MergeBuffer 正文说 "not architect questions"、VectorLSQ 10/10 全 CLOSED。**纠正方向：** 改标题为 `Open Items (all resolved — tombstones + implementation follow-ups)`；把 MergeBuffer item 6 单独归类为 "implementation follow-up, owner: VectorLSQ §1.2"。

### 【M-5】LSQParentCL §7:250 与 LQSupport §7:150 — v1 Delta **整节按 review wave 组织**

（详见 2.3 第一条。）**纠正方向：** 两节壓平成单一的 "v1 artifact → 当前 disposition（§ 落点 + ADR 依据）" 表；wave 名全部替换为对应 ADR §；必要处保留**一行** `**SUPERSEDED (ADR §xx):** …`。

### 【M-6】RAW §0:22 — 变更史写进 §0 冻结裁决区

"THIS SPEC IS THE CONSUMER-SIDE HOME of the re-key, and the **wave-2 pass did NOT land it here (it landed in the PSQ only) — this pass closes it.**" **纠正方向：** 改为纯规范性陈述（"`vsq_id`，not `rob_idx`，is the age operand at all three fire sites"）+ 一行 `**SUPERSEDED (ADR §14 G-1 AMENDMENT, MC-13):** the former `rob_idx` compare is struck.` 同类需处理：`RAW:37/213/215/217`、`RAR:35/174/177`、`VectorLSQ:203/222/227`。

### 【M-7】Block §7:581/582/584/682/684 — sweep 的 pass 条件掺入编辑史

（详见 2.3 第四条。）**纠正方向：** 所有 "added by this pass / stale as of this pass / Re-measured this pass" 从 sweep 的 Check 句里移出，只留 property 表达；measure 结果若需留存，另起一行 "Measured status: …" 而不进 Check 句。

### 【M-8】Block §2:125/126/131 — 参数表单元格里的审计史

（详见 2.3 第五条。）**纠正方向：** 单元格只留值与规则来源；`tombstones` 信息迁出参数表。

### 【M-9】Block §3.5(a):335 — 代码块内的编辑史注释

`# before this pass NOTHING fed it in (Block's listing had no field and the…` **纠正方向：** 代码块内只留 shipping 语义注释；历史信息移到 §8 的 one-line note（若确需保留 provenance）。

### 【M-10】Block §2.3:215 — `[L10]` note 叙述三行才说到结论

**纠正方向：** 压成一行 `**SUPERSEDED (ADR §16/§17; Block §2.3): `accept_vec_uop` bound = `VLoadPorts`, no `+1` slack**` + 一句 "a future shared generation path needs its own §2 row"。

### 【M-11】VectorLSQ §4:140 — 缺 §4 Timing，且无 deviation note

（详见 1.3，判定为模板违规。）**纠正方向：** 恢复 `## 4. Timing`（CL layer mapping + operation latency table + per-cycle phase ordering，可 slim），把 7 条策略规则下沉为 `### 3.x` 或 `### 4.x`；若确无时序，按模板写 `## 4. Timing — N/A: {reason}` 并指向 StoreUnit §4 / parent §4。

### 【M-12】LSQParentCL preamble:9 — 自包含声明与术语来源缺失互斥

"**Self-contained:** this spec + Block §3 define the whole external surface" —— 但本文使用 `cflow` 72 次、`ORB` 32 次、`VSQ id` 8 次，三者**既无定义也无到 Block §0 的首次使用指向**，preamble 也只点 Block §3/§4。LQSupport 同（18/31/3 次，preamble 只点 Block §2/§4，全文件 "Block §0" 仅 1 次）。**纠正方向：** (a) 两档 preamble 的 parent-spec 行加上 `§0 (concepts and invariants)`；(b) 两档 §0 首行加一句 "Block §0 (concepts and invariants) is part of this spec by inclusion"；(c) 建议该句作为全 13 份引用型子块的统一 stack line。

### 【M-13】VSQ §3.2 #1b:111 与 StoreSetCL §3.4:114 — 两个名为 walk 的过程缺每拍上界与 resume

（详见 5.4 #1 / #5。）**纠正方向：** 以 PSQ §3.5:159–161 为样板，给 ROB-head retire walk 补 `≤ CommitWidth × uopNum` 派生上限（或显式 unbounded + 落 N cycles 的暂定点），给 StoreSet squash walk 补 "invalidations/cycle ≤ N（N 由 `LFSTEntries` 与写入端口数派生）" 与 resume 状态；若保持单拍全并行为有意选择，就在 §5 明写成本与回退条件，并在 §4:140 反向引用。

### 【M-14】VLQ §3.3:90 / §5:163 — 无界出队扫描，且是 §3.5:113 hard-raise 的隐含前提

**纠正方向：** §3.3 加一句 "此扫描为 single-pass 全前缀（有意无界，见 §5）；若改为 XS-parity 的 `CommitWidth=8` 有界形式，§3.5 的 retire-ordering assertion 必须同时改写" ——把 load-bearing 关系显式化。PSQ §5:247 的 frontier-fact walk 同 处理方式。

---

### 【m-1】VectorLSQ §8:114 悬空引用 — "**see the new inconsistencies below**" 下方无任何内容（§8 末行仅为汇总句）。

### 【m-2】RAW §8:213 标题 "**One item, NEW this pass**" 与正文 `[g-store-pc-carrier] — CLOSED: RULED by ADR §18` 互斥（措辞级）。

### 【m-3】VSQ §3.3 → §3.3b → §3.3a → §3.4 字母倒叙（`:131/:142/:152`）。

### 【m-4】LRQ §3.2a(`:113`) 排在 §3.2(`:125`) 之前。

### 【m-5】Block 缺 `### 9.2 Assumed Decisions` 归口，而 §0 I19(`:81`) 携带一条 "architect choice, flagged, not decided here"。

### 【m-6】StoreSetCL §8:201 item 2 自身承认 `mdp_wakeup` 字段名 2:1 seam（`vsq_ids` vs `sq_idxs`）未修 —— 登记合规，但建议在该条目上标 owner 与一次性修复计划（否则会像 `g-10` 那样跨浪潮复发）。

### 【m-7】LRQ §3.2:125 标题词 "poll every cycle" 易被后续读者判读为附录 C 第 13 条所禁的轮询；建议改为 "combinational re-evaluation each cycle"。

---

## 7. 建议的一次性收敛动作（供 Phase 2 参考，本次不实施）

1. **一口气解决 g-9/g-10/g-7 三条假 open**：以 ADR 0043 §18/§19 为准，遍历全集合删 5 处理处 OPEN 表述（VSQ §8:269/271/279、PSQ §8:317、TB preamble:7 + §8:115 + §0:24 后半 + §8:113 尾、StoreSetCL §8:189/190 正文、Block §0:48），每处替为单行 tombstones + 机制住地。
2. **补齐 ADR §18 的未落地项**：StoreSetCL §5 增加 `VEC_LFST_ENABLE` interface row（`0x5C2` bit 9，reset 0，comb 静态配置输入）；Block §2.3 的 "Vector-store LFST enable" row 补 CSR bit 名与地址作 architectural source（现仅有默认值 0）。
3. **§0 semantics Inclusion Line**：13 份引用型子块的 §0 首行统一加 "Block §0 (concepts and invariants) is part of this spec by inclusion"。
4. **变更史压平**：优先 parent §7、LQSupport §7、Block §7 sweeps、Block §2/§3.5(a) 四处，其余 60 余处按同样标准逐句处理。
5. **Walk 上界模板化**：以 PSQ §3.5 为样板，给 7 个缺上界的 walk 补 per-cycle bound + resume 条件。
6. **不变量 Check 补齐**：Block §0 的 I6–I8、I10、I11 补 Check 句；I9/I13/I14 改写为可判定形式（I9 把 "anything beyond" 换成枚举式出域清单；I13/I14 补具体 probe/assert 位置）。
