# LSQv2 规格集 — 独立综合评审（一致性 / 清晰性 / 自包含 / 逻辑自洽 / 重复冗余）

> 评审日期：2026-10-26
> 基线 commit：`5bab4207d9e8b4db262f8df35f184448cc78e1d4`
> 评审对象：`src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md`（15 份，4,869 行 / 2,329,609 字节）
> 独立性声明：**本报告未阅读 `docs/reviews/` 下任何既有评审、分析、fixlog 或 consolidation 文档**，也未读取任何子代理产出。全部结论由主代理直接通读规格文本 + 自建机械检查脚本得出。
> 方法来源：`.trae/skills/pyo3-debug`（spec-first；ADR 0043 为权威；不读实现代码下结论）。
> 命令执行：全部经 WSL，路径 `/home/cp/gem5`。

---

## 0. 摘要

LSQv2 规格集是一份**机制内核自洽、可追溯性极强**的规范：每一个非平凡规则都挂着一个 ADR 条号（ADR 0043 的 Q1–Q40 / §12 R1–R4 / §13 R5–R6，以及 §14/§15/§16/§17/§18/§19/§20 的 G-n 与 M-n 裁决），机械卫生（CRLF、BOM、tab、同形字符、块级复制粘贴）全部干净。

但它同时也是一份**被修订史严重沉积的文档**。其主要风险不在"规则错"，而在"同一条规则有很多份，且读者不知道哪份是当前的"。本次评审的核心结论是：

1. **存在一处实质性的重复规范应当合并**：`visibility` 与 `retire_ready` 两条 VSQ-id 前沿在 PSQ §3.8 的定义下是**同一个条件的两份命名**（见 D-1）。规格只为 `visibility` vs `st_addr_ready` 写过"不得合并"的论证（C-E07），从未为 `visibility` vs `retire_ready` 写过。
2. **"single home" 是名义承诺、不是事实状态**：`sta_done` conjunct 自封 Block I18 为 single home，实际在 ≥10 处各自展开（CL-2 / D-4）。这与本项目此前记录的"按文件分波修订在结构上无法保证跨文件传播"是同一形态的缺陷。
3. **清晰性被内联修订史主导**：Block 112 处、Parent 105 处、PSQ 91 处 `2026-10-DD amendment` 注记；74/83/72 对删除线。规范性句子与"本句曾为何被推翻"交织在同一段落。
4. **自包含声明（Block §0："a reader needs no v1 spec and no XiangShan source"）不完全成立**：至少 5 处规范行为落在 LSQv2 集之外的邻居规格（Commit / WriteBack / IQ / DTLBProbeCL / ADR 0043），且其中一条（Commit §1.6 的 `nc_head_auth`）已被 strike 而 `Commit §3.7` 仍被引用为生产者。

### 缺陷计数

| 等级 | 数量 | 含义 |
|---|---|---|
| **B**（阻塞 / 结构性） | 3 | C-1（=D-1）、CL-1、L-1 |
| **M**（重要） | 14 | 应排入裁决队列 |
| **m**（次要 / 卫生） | 17 | 可随下一次文本 pass 清理 |

### 维度评分（1–5）

| 维度 | 分 | 一句话理由 |
|---|---|---|
| 一致性 Consistency | 3.5 | 跨文件核对基本闭合；2 处真悬空引用、1 处参数三方不一致、1 处 "both/five" 残留 |
| 清晰性 Clarity | 2.5 | 修订史内联 + ≥8 组同义别名 + 死符号，规范性文本被噪声包围 |
| 自包含 Self-containment | 3.0 | 内部交叉引用密集且健康；对外依赖 Commit/WriteBack/IQ/DTLB 未闭合 |
| 逻辑自洽 Logical coherence | 4.0 | 因果链（credit → frontier → retire → drain → nuke）闭合且可推演；真空性/carve-out 枚举是唯一脆弱点 |
| 重复与冗余 Duplication | 2.5 | 无块级复制粘贴，但**语义重复率极高**：同一规则平均 4–10 个重述点 |

---

## 1. 评审方法与覆盖度

### 1.1 通读

主代理直接通读（未使用子代理）：

- `LSQv2_Block_Spec.md` 894 行中的 §0（32–109）、§1（111–136）、§2（138–300）、§2.6（274–300）、§3.1–§3.5（303–478）、§4（479–506）、§5（506–557）、§6（561–632）、§6.7（630–632）、§7（636–730）。
- 全部 15 份文件的标题树（§0–§9 全量枚举）。
- PSQ §3.8 全文（frontier 定义家）、Parent §3.4 全文（frontier 发布表）。

### 1.2 机械检查（自建脚本，未复用既有工具）

| 检查 | 结果 |
|---|---|
| CRLF / lone CR / BOM / tab | 15/15 文件：CRLF=0，lone CR=0，无 BOM，tab=0 |
| 行尾空白 | 2 处（LSQParentCL:1、PhysicalStoreQueue:1） |
| 同形字符扫描（西里尔 / 希腊 / 格鲁吉亚 / 泰文 / 亚美尼亚 / 希伯来 / 阿拉伯 / 假名 / 全角 / 组合符） | **0 命中**。全部非 CJK 非 ASCII 字符均为合法数学/箭头/排版符号（第 U+00A7、U+2192、U+2264、U+2227、U+2265、U+21D2、U+2013、U+00AC、U+2228、U+2260、U+2032、U+00D7、U+2208、U+2229、U+2194、U+2261、U+21D4、U+2205、U+2308/2309、U+27FA、U+2190、U+21D0、U+00B1、U+03A3、U+2200、U+2286、U+03B2、U+2248、U+27F9、U+2295、U+2080、U+222A、U+21A6、U+230A/230B、U+226B） |
| 跨文件完全重复行（归一化、≥45 字符、≥2 文件） | **9 条**，全部为模板 boilerplate（C-I02 修正案 15/15、`## 0. Inherited Frozen Decisions` 14/14、`## 5. Simplifications` 13/13、variant 声明 13/13、i5/i6 5/5、ADR §16/§17 grill 头 3/3 等） |
| 文件内连续重复块（≥3 行） | **0** |
| 跨文件节引用可解析性（`X §n.m` 形式，17 个文件别名） | 6 处不可解析，其中 **2 处为真缺陷**（见 C-5） |
| 全节索引一致性 | 15 份均为 §0–§8（Block 为 §0–§9）；子块 §8 = Open Items，Block §8 = v1 Delta |
| §8 Open Items 存活标志 | 子块 §8 中 OPEN/PENDING/TBD/TODO/UNRESOLVED/FLAGGED 命中 **0 条有效**（LRQ 1 条、LoadUnit 1 条、MergeBuffer 5 条均为已 RULED 的删除线历史条目；StoreSetCL/TestbenchInjection 各 1 条为已 CLOSED/RULED 条目） |

> 结论：这份规格**没有**复制粘贴型冗余。它的冗余是**语义型**的——同一条规则用不同措辞在不同文件里被重新论证一遍。这正是机械检查抓不到、也只能靠通读发现的部分。

---

## 2. 一致性（Consistency）

### C-1 **[B]** `visibility` 与 `retire_ready` 是同一条件的两份命名 —— 应合并

**证据。** PSQ §3.8（定义家）逐条给出：

- `retire_ready` = 最老的、**带 store bytes** 的、LIVE（未 retire/free/dealloc）的、且尚未满足 `sta_done ∧ all cflows PSQ-resident ∧ check-complete` 的 VSQ entry；携带 settled escape（drained / freed / deallocated 退出候选集）。
- `visibility` = I18 条件：**既不** (`sta_done ∧ PSQ-resident ∧ RAW check complete`) **也不** `drained` 的最老 VSQ entry；零 cflow placeholder 由 `drained` carve-out 排除；零参与 store 由 settled `psLsElem = 0` 读法排除。

把两者展开：

```
retire_ready 指针 = min{ e : with_store_bytes(e) ∧ live(e) ∧ ¬(sta_done ∧ resident ∧ checked)(e) ∧ ¬settled(e) }
visibility  指针 = min{ e : ¬(sta_done ∧ resident ∧ checked)(e) ∧ ¬drained(e) }
```

其中 `settled`（drained/freed/deallocated）与 `drained` 在 VSQ §3.2 / PSQ §3.5 下指向同一事件集合；`with_store_bytes` 与 `drained` 的 placeholder carve-out 排除的是同一类对象（零 cflow placeholder）。**两个指针在同几乎所有可达状态下取同一个值。**

**规格自己没有为这一对写过"不得合并"的论证。** Block §0 `visibility` 行只为 `visibility` vs `st_addr_ready` 写过（C-E07 修正案："`visibility` is strictly stronger than `st_addr_ready` … **do not merge the two predicates**"，并给出 RAW P0–P3 的 3 周期早清理由）。`retire_ready` 从未出现在这段论证里。

**影响。** 两条前沿由不同消费者读（RAW 注册/释放 + `C_SMF` vs VSQ retire walk），因此"合并"不是删掉一个名字，而是：**把条件归一为 `PSQ §3.8` 的一个 `retire_ready` 折式，`visibility` 成为它的别名或只读投影**。当前形态下，任何一次对 `sta_done` / settled-escape / `psLsElem = 0` 读法的修订都必须同时落到两处，而这两处**不在彼此的 "Homes:" 清单中互为引用**（Block §0 `visibility` 行引 PSQ §3.8；Block §0 `retire_ready` 行也引 PSQ §3.8，但 PSQ §3.8 的两条 bullet 之间没有互相 anchor）。这正是"分波修订丢传播"的结构性温床。

**建议裁决。** 二选一：(a) 合并为一条 + 命名别名，并在 §3.6 发布表标注两个消费者；(b) 保留两条，但必须在 PSQ §3.8 内**显式证明它们可以取不同值**（给出一个状态反例），否则 (a)。

---

### C-2 **[M]** `RarP0Slots` 的界在三个地方给出三个不同的数

| 位置 | 表述 |
|---|---|
| Block §2.3 :244（自称"one width/parameter home"） | `RarP0Slots` = **≥ `LoadPorts`**（= 3），**且"no numeric default"** |
| RAR §3.5 :125（机制家） | `rar_full = free_count < 2 × LoadPorts`（= 6）—— "the margin is load-bearing, not paranoia" |
| Block §7 §20 G-37 :667 | "`rar_full` stays sized for a maximal call (**≥ `2×LoadPorts`** margin, RAR §3.5)" |

同一份 Block 内部，§2.3 说 ≥3、§7 说 ≥6；且 §2 自称参数唯一之家却不给数值默认值。§7 sweep (c) 的"declared-set equals used-set"断言**覆盖宽度（`XIdxW`）但不覆盖容量/深度参数**，所以这个洞不在现有 sweep 的覆盖范围内。

**建议。** 把 `RarP0Slots` 的默认值定为 `2 × LoadPorts`（= 6）写入 §2.3，并把 RAR §3.5 的公式改为引用该行；或明确声明 §2.3 的 ≥`LoadPorts` 是下界、`2×LoadPorts` 是 RAR 侧 margins 选择，二者不冲突（当前文本没有这句话）。

---

### C-3 **[M]** `ORBSize` 公式里 "scaled" 一词两义，导致 §2.2 表格自相矛盾

§2.2 容量表的列头是 `Parity (VLEN=128)` / `Scaled-down (§2.4)`，而 §2.4 的标题是 "Scaled-down parity configuration" 且内容就是 `MinimalLsqV2Config`（`ORBSize = 8 = PSQSize/2`）。同一格内的注脚却写：

> "**8** = `PSQSize/2` (**tier override, ADR §20 G-46** — minimal only; **parity/scaled keep `PSQSize/4`**)"

即：这一格的值是 `/2`，注脚说 "scaled 保持 `/4`"。而 §2.6 :285 又说：

> "`ORBSize = PSQSize/4` **at the parity and scaled tiers** (`MinimalLsqV2Config` takes the ADR §20 G-46 override …)"

**根因**：`scaled` 在 §2.2 **VLEN 层级表**（x=2 / x=4 列）里指"VLEN 放大档"，在 §2.2 **容量表** + §2.4 里指"缩减档 `MinimalLsqV2Config`"。两个相反方向，同一个词。

§7 的 ADR §17 sizing 义务按 "`ORBSize == PSQSize/4` (16 parity) / `== PSQSize/2` (8 scaled-down)" 写，是对的；但 §2.6 的机器可检等式原文用的是 "parity and scaled tiers"，会让 sweep 实现者选错档。

**建议。** 引入两个不重叠的词：`VLEN-tier`（x=2/x=4，用 `/4`）与 `MinimalLsqV2Config`（用 `/2`），废弃 "scaled"；或者把 §2.6 的行改写为 "`ORBSize = PSQSize/4` at the parity and VLEN-scaled tiers"。

---

### C-4 **[M]** PSQ §3.8 内 "Both ordering frontiers" 与 "The **five** ordering frontiers" 并存

同一节：

> "The **five** ordering frontiers — `st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready` — are VSQ-id prefix pointers …"
> …
> "**Both** ordering frontiers hold at stale/Nacked entries (a stale store cflow is not address-visible …)"

"Both" 是两-frontier 时代（`st_addr_ready` + `drain`）的残留。当前语义上这句想表达的其实是"**所有**读 cflow 全集的前沿都在 stale/Nacked 处把持"，但 `drain`、`visibility`、`retire_ready`、`data_ready` 各自的把持条件并不相同（`drain` 由 drained carve-out 放行 placeholder，`data_ready` 明确"no barrier clause"）。**照字面执行 "both" 会漏掉三条前沿。**

Block §0 :57 的措辞是对的（"A **pre-STA** entry is live and HOLDS; a **drained** entry is live-and-finished and LEAVES"），PSQ §3.8 这句应当对齐到 Block §0，而不是保留历史数量词。

---

### C-5 **[m]** 两处真实的跨文件节引用悬空

| 位置 | 引用 | 目标实际节范围 | 性质 |
|---|---|---|---|
| `LSQv2_StoreUnit_SubBlock_Spec.md:158` | `PSQ §3.1a` | PSQ 有 §3.0/§3.1/§3.2…**无 §3.1a** | 真悬空（在 §3.2 #4 Fault 的 two-placed clip 叙述中，指"第二处 clip"） |
| `LSQv2_VectorLSQ_SubBlock_Spec.md:266` | `Block §1.2` | Block 有 §1，无 §1.1/§1.2 | 真悬空（在 §8 第 6 条 L10 关闭登记里） |

另外 4 处命中（Block:30 → `RAR §110` ×2、`LRQ §3.10`；Block:654 → `LRQ §3.10`；Block:667 → `RAR §110`）全部位于 C-I06 修正案与 `~~STRUCK~~` 注记内部，是"记录已作废引用"的合法用法，**不需修复**，但会让任何基于正则的引用检查器持续报错——建议在扫描工具里加"strike-span 豁免"。

---

### C-6 **[m]** 宽度定义越界：PSQ §1 与 Block §0 各写了一份 `PsIdxW/OrbIdxW` 公式

- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:39`：`PsIdxW = ceil(log2(PSQSize))`, `OrbIdxW = ceil(log2(ORBSize))`, …
- `LSQv2_Block_Spec.md:55`（§0 `sq_phys_idx` 行）：同样写出这两个等式。

而 Block §7 sweep (c) 的通过条件是：**"no `XIdxW = ceil(log2(...))` definition exists outside §2"**。

Block §0 :55 自己预判了这个冲突并写了豁免理由（"the PSQ re-states them only as a cross-reference … a pointer back to §2, not a second home"）。但：**(a)** §7 sweep (c) 的原文没有把这个豁免写进去，所以按字面跑 sweep 会 FAIL；**(b)** 一处是 §0（Block 自己）、一处是 PSQ §1，两处都不是 §2。

**建议。** 要么把两处改成纯引用（`PsIdxW` — §2's row），要么在 §7 sweep (c) 里显式列出这两个豁免点。当前状态是"规则说 0 处、实际 2 处、理由写在第三个地方"。

---

### C-7 **[m]** `LQIdW` 公式在 6 个文件里被重写

`LQIdW = IdxW(VLQSize) + 2` 出现于：Block §2（定义家）、VLQ (:8/:20/:31/:78/:211)、RAR (:78/:118/:189)、LRQ (:278)、MergeBuffer (:75)。每处都标了 "Block §2's row / ADR §20 G-33"，因此**不算第二定义家**；但 5 份文件各写一遍公式，等于把"改一处必须改六处"的义务留给了人。

对比：`VSQIdW` 只在 Block §2 与 §0 出现，形态更健康。

---

### C-8 **[m]** `st_addr_ready` 的"定义家 / 发布家 / 设置者"三者分散且措辞重复

- 定义家：PSQ §3.8（Block §0 :58 三次 "Definition: PSQ §3.8 (cited, not restated here)"）。
- 发布家：Parent §3.4 publication table（Block §3.6）。
- 设置者：Block §0 :58 写 "its setter is RULED — the parent's rob-keyed ROB-head walk, `g-10` CLOSED by ADR §19, §6.5 companion (1)"。

问题："published by the parent" 与 "setter = the parent's rob-keyed ROB-head walk" 在文本上是两句话、两个 ADR 条号（Q38 §3.6 vs ADR §19 g-10），但描述的是同一件事。读者会以为有两个机制。

---

### C-9 **[m]** `bc_free_sq_entries` 与 I1 admission conjunction 都被描述为"admission 相关"

Block §3.1 `bc_contribution` 行已声明它是 "an early-indication gate only, since admission itself is §2.6's credit-edge conjunction"，Parent §3.4 也复述了。措辞是清楚的，但由于两者都出现在"dispatch / admission"语境，且 `bc_free_sq_entries` 的公式 `min(VSQ_free[tid], free_credits_global)` 与 I1 的三个 conjunct 结构相似，存在被实现者误当成 admission 判定的风险。建议在 Parent §3.4 该行加一句 cross-ref 到 §3.1 #2 的 conjunction（当前只有单向引用）。

---

## 3. 清晰性（Clarity）

### CL-1 **[B]** 修订史内联，规范性文本与"修史"不可分离

按文件统计（脚本计数）：

| 文件 | `2026-10-DD` 日期注记 | `SUPERSEDED` | `STRUCK` | 删除线成对（`~~`） | `CLOSED`/`RULED` 行 |
|---|---|---|---|---|---|
| Block | **112** | 25 | 21 | 74 | 34 |
| LSQParentCL | **105** | 8 | 17 | **83** | 63 |
| PhysicalStoreQueue | **91** | 4 | 16 | 72 | 43 |
| StoreUnit | 63 | 6 | 12 | 44 | 41 |
| LoadUnit | 54 | 13 | 24 | 36 | 26 |
| MergeBuffer | 46 | 8 | 28 | 53 | 35 |
| VectorLSQ | 44 | 6 | 4 | 14 | 18 |
| LoadQueueReplay | 34 | 18 | 13 | 23 | 28 |
| StoreSetCL | 31 | 1 | 0 | 2 | 30 |
| RAR / RAW | 28 / 28 | 2 / 1 | 4 / 7 | 8 / 7 | 4 / 6 |
| VirtualStoreQueue | 27 | 7 | 1 | 38 | 36 |
| TestbenchInjection | 18 | 2 | 0 | 16 | 19 |
| LQSupport | 14 | 0 | 4 | 8 | 7 |
| VirtualLoadQueue | 6 | 9 | 1 | 29 | 5 |

典型形态（Block §0 I1，一条规则里同时存在：当前规则 + 被 strike 的旧规则 + 两次修正案 + 一个 ADR 引用 + 一个"此引用已作废"的说明）：

> `… ∧ (avail ≥ nsLsElem ∨ NSQ-slot-free)` — … **evaluated in PROGRAM ORDER against a RUNNING `avail` (ADR §20 G-27), the head-priority conjunct POST-TAKE on `avail − its_takes` (ADR §20 G-28 — the pre-take ~~`(NSQ-empty ∨ avail ≥ head.nsLsElem)`~~ is struck)** … ADR §302's within-bundle-subtraction rejection is **STRUCK** — its rationale presupposed this running balance …
> > **2026-10-19 amendment (C-E05):** …
> > **2026-10-19 amendment (C-I01):** the live-premise `ADR §302` cite is struck …

**这不是风格问题，是可判定性问题。** §7 的多个 sweep 都声明"pass = 文本属性，不是命中计数"（例如 sweep (d) frontier spelling 明确说 "the pass condition is over NORMATIVE text, not token absence"）。但当规范性句子内部嵌套 `~~struck~~` 时，"normative text" 本身成了一个需要人工判定边界的概念。

**建议（结构性，非文本性）。** 建立一条集合级约定：**作废内容移出规范性段落**，在原地只留一行 supersession note（`[SUPERSEDED by ADR §20 G-28 — 见 §8 v1 Delta / 修订登记]`）。这与本项目 CL spec 骨架标准 "**不留变更史**（作废处只留一行 supersession note）" 是同一条规则——当前 LSQv2 集对这条标准的遵守度明显低于其他 block spec。

---

### CL-2 **[M]** "single home" 是名义承诺、不是事实状态（以 `sta_done` 为例）

规格在 4 处显式声明 single home：

- Block :105（C-E08）："this I18 is the Block-level **single home** of the `sta_done` conjunct and the settled-escape rule; PSQ §3.8 is the definition home."
- Block :54 / :57 / :58 / :60 / :63 / :64：每条 frontier 行都写 "single home: §0 I18 / PSQ §3.8" 或 "cited, not restated here"。
- Block :80（C-E10）：single-homing 修正案。
- LQSupport :15（C-E36）："de-duplicated … to a single home"。

但实际上 `sta_done`  conjunct 在以下位置**各自完整展开（不是引用）**：Block §0 的 6 个表格行（:50 allValid / :53 sta_done / :54 retire-gate facts / :57 frontiers / :58 st_addr_ready / :59 drained / :60 visibility / :63 retire_ready / :64 data_ready）、I4（:89）、I17（:102）、I18（:103）、§2.6（:292）、§6.2 step 4（:584）、§6.4a step 5（:616）、§7 的 §20 M1 相关 3 条（:653/:696/:697），加上 PSQ §3.8、VSQ §3.2 #1b。**≥15 处展开，2 处"single home"声明。**

这不是"写错了"，而是"声明与形态不匹配"。后果：任何一次对 `sta_done` 的修订，其"必须落地清单"没有地方可查——这正是本项目已记录的方法论结论（"按文件分波修订在结构上无法保证跨文件传播"）。

**建议。** 每条裁决自带一个 `**Landing set:**` 字段（必须出现的文件清单），并让 `applied_form_census.py` 的 `Homes:` 语法校验它，而不只是校验存在性。

---

### CL-3 **[M]** 同义别名密度过高（≥8 组）

| 概念 | 并存拼写 | 归属声明位置 |
|---|---|---|
| store 侧年龄键 | `vsq_id`（规范）/ `sq_idx` / `sq_phys_idx` | Block §0 :55（"one key space only"） |
| VSQ 分配前沿快照 | `sq_snap` / `vsq_snap` | Block §0 :56（"single home of the equivalence"） |
| RAW 检查完成事实 | `raw-check-complete`（散文规范）/ `raw_check_complete`（符号）/ `check_complete`（散文别名） | Block §0 :54 |
| 加载侧年龄键宽 | `LQIdW`（年龄键）/ `LQIdxW`（槽索引）/ `LqIdxW`（废弃） | Block §2 :146/:147 + L4 命名注 |
| VSQ 槽索引宽 | `SQIdxW`（现行）/ `VsIdxW`（deprecated） | Block §2 :148/:149 |
| D-Cache/TLB 提示 | `cflow_hint` / `tlb_hint`（load 侧同一 lrq_idx） | Block §2 TlbHintW 行 + §3.1 |
| MergeBuffer 掩码事实 | `has_exec_context`（现行）/ `has_mask`（DELETED by ADR §20） | Block §0 Merge-buffer slot 行 |
| 每 uop 身份 | `uopIdx`（payload）/ `uop_idx`（VSQ-VLQ 字段）/ `uop_id`（StoreUnit） | Block §0 :49 |
| squash 边界计数 | `squashed_num`（冻结端口）/ `squashed_sq_idx`（StoreSetCL） | Block §3.1 :334（PAR-23 seam note） |
| `boundary_pos` | 冻结端口的 vestigial 第三参数 vs VLQ `cancel_after` 的活动 range bound | Block §3.1 :334（C-B04） |

**每一组都有归属声明，所以逐条看是"处理过的"；合起来看是 10 组 × 2–3 拼写 = 规范文本的阅读与 grep 成本显著上升。** 而且 §7 sweep (d) 的通过条件明确依赖"每个前沿恰好 2 种拼写"，说明规格作者自己也把这当成一类缺陷——只是豁免方式（strike note 可以命名被废弃的词）让**废弃拼写永久存活在规范性文件里**。

**建议。** 建立一张集合级 `docs/block_spec_cl/LSQv2_GLOSARY.md`（或 Block §2 的一张表），集中登记"规范拼写 / 允许别名 / 已废弃（仅允许出现在 §7 §8 登记中）"，并把 sweep (d) 升级为"规范性段落不得出现废弃拼写"。

---

### CL-4 **[M]** `is_frag1` 三段式论述占据 6 处文本，净效果是一个"保留但无用"的 class bit

- Block §2 `ReqTagW` 行（:159）：off-tag 论证 + ADR §20 G-11(i) + G-29 + SQ-Q17。
- Block §2.1 后注 1（:171）：`is_frag1` after ADR §15 R4 and ADR §20 M5（含 `g-frag1` CLOSED 的三条理由 i/ii/iii）。
- Block §2.1 后注 2（:173）：M5 — store 侧不用这个 bit。
- Block §2.1 后注 3（:175）：D-Cache response 上那个**同名无关**的 `is_frag1`。
- Block §7 `g-frag1`（:709）：测试义务 + 三条 negative。
- StoreUnit §5（及 §3.2 #3）：Nacked 重试呈现 0。

而结论是：**`ReqTagW` 保留这个 bit（编码稳定性），store 侧永远呈现 0，load 侧用它做两趟 splice 选择符。** 也就是一条 1 bit 的死线 + 一处语义重载（D-Cache response 上的同名位）。

**不是错误**（ADR §16 `g-frag1` 已 CLOSED，理由充分：ADR 0022 的 tag 是冻结面）。但对"清晰性"是负分：一个新读者要读完 6 处才能确认"这个位在 store 侧什么都不做"。建议把 6 处压缩为 Block §2 的一张"tag 字段生命周期表"（字段 / 编码位置 / load 语义 / store 语义 / 冻结状态），其余 5 处改为单行引用。

---

### CL-5 **[m]** 声明但未消费的符号混入"唯一参数之家"

| 符号 | 位置 | 自述 |
|---|---|---|
| `ElemIdxW` | Block §2.1 :192 | "**Reserved**: no LSQv2 normative consumer … (Declared-but-unconsumed; L7.)" |
| `translate_result.l1_data` | Block §3.1 :329 | "Disposition: **RESERVED** — … has no consumer in the set; it is retained solely to preserve the single 8-field form" |
| ~~`ByteMaskW`~~ | Block §2.1 :196 | SUPERSEDED（ADR 0043 §4），但仍在表里占位 |

§2 的标题是 "single source of every constant"，§2.1 的表里却有两个"没有消费者的常数"和一个已废行。建议把"预留/无消费者"的项单独放到一张 `Reserved / no consumer` 附表，正文参数表只放有消费者的项——这样 §7 的 "declared-set equals used-set" sweep 才有明确语义。

---

### CL-6 **[m]** Block §4 / §6 的"委托注"分散，且与 §0 的 Variant B 声明措辞冲突

- Block §4 的标题是 "Sub-block Map"，而模板 §4 是 Timing；理由写在 §4 开头 M-16 委托注（指向 Parent §4.1–§4.4 与各子块 §4）。
- Block §6 的标题是 "End-to-end Flows"，而模板 §6 是 Control FSM；理由写在 §6 开头 M-16 委托注（指向 Parent §2/§4.2 的 recovery FSM、PSQ §3.5、StoreUnit §7）。
- Block §8 是 "v1 Delta and Retirement"，而 14 份子块的 §8 是 "Open Items"；Block 的 open-flag 登记在 §7。

而在 Block §0 :36 的 Variant B 声明里：

> "**(b)** Block §§1–9 do not map 1:1 onto template §0–§9; … The set follows Template Variant B **as-is, including its §6/§8 shape** (Variant B §6 Test Obligations / §8 Open Items — Template Appendix A item 8)."

(b) 说 Block 的节不 1:1 映射，紧接着又说"包括其 §6/§8 形状"。这两句在同一段里，且被后面的 §4/§6 委托注实际否定（Block §6 不是 Test Obligations，Block §8 不是 Open Items）。**声明自相矛盾，实际形态由散落在 §4/§6 的两条委托注定义。** 读者若只读 §0 会误判。

---

### CL-7 **[m]** 缩略语与编号体系缺少集中 glossary

通读中出现的编号族：`W1–W32`（Parent 布线行）、`ADR §20 G-1…G-59`、`M1–M6`、`Q1–Q40`、`R1–R6`、`SQ-Q1…Q31`、`C-A…C-I` 系列修订 id（`C-A06`、`C-B03`、`C-C09`、`C-C21`、`C-C23`、`C-D02`、`C-D03`、`C-D09`、`C-D13`、`C-E01…C-E36`、`C-F13`、`C-G02`、`C-G14`、`C-G20`、`C-H03`、`C-I01`…`C-I13`）、以及跨评审族的 `F-*`（F-56、F-62、F1-A、F1-B）、`MC-*`、`BLK-*`、`PT-*`、`HD-*`、`SG-*`、`LOD-*`、`PAR-*`、`V2-F1…F4`、`B-1…B-16`、`I1–I20`、`g-*`、`[GAP *]`。

其中只有 `C-*` 与 `SQ-Q*` 是本次（2026-10-19 ~ 10-25）新增并在 Block §0/§2/§7 就地解释的；其余全部需要读者回溯 ADR 0043 或其他评审文档。Block §0 顶部有一行 C-I02 说明 `G-n` 的家族前缀规则，但没有一张总表。

---

## 4. 自包含（Self-containment）

### S-1 **[M]** 对外依赖未闭合，且其中一条依赖已被 strike 却仍被引用

Block §0 声明：

> "**Self-contained:** every rule needed to implement this block is stated here or in one of the 14 sub-block / injection specs it maps (§4); a reader needs no v1 spec and no XiangShan source."

但以下规范行为落在 LSQv2 集**之外**：

| 依赖 | 被引用处 | 状态 |
|---|---|---|
| `Commit §1.6`：`squash_vsq_snap[MaxThreads]` / `squash_lq_snap[MaxThreads]` sideband | Block §3.1 :334、§6.6 :628 | **live，需要 Commit 侧确认存在** |
| `Commit §1.6`：`nc_head_auth` | Block §0 I11 :96 | **已被 ADR §20 G-44 strike**（"Commit §1.6's `nc_head_auth` row is struck with it"），但同处仍引 `Commit §3.7` 作为 `rob_head` 的生产者 |
| `WriteBack §3.3/§3.4/§3.7`：`isSquashed` / `rf_write` 抑制 | Block §7 §20 G-15 :648 | live |
| `IQ §9`：`VectorLsIqSize` | Block §2.2 :213 | live（且明确声明"not an LSQv2-owned capacity"） |
| `DTLBProbeCL §1.1/§1.6/§3.2/§3.3`：`translate_req`/`translate_result` 字段序、`atom_w`、epoch 回声、`l1_data` 产出 | Block §3.1 :329/:339/:340、§3.3、§6.7 | live |
| `ADR 0043`（309,247 字节） | 全文 | 权威 |
| `Rename` / `Decode`：`VecLSQUop` 的 `nsLsElem`/`uopNum`/`field_idx` 产出 | Block §3.5(a)、§2.1 | live（V14 契约，Batch VEC-D） |

**结论：** "不需要 v1 与 XiangShan" 是真的；"every rule … stated here or in one of the 14" 是**不成立**的——至少 5 处规则由邻居规格承载。建议把这句话精确化为 "…stated here, in one of the 14 sub-block / injection specs, or in the five named neighbor surfaces (Commit §1.6/§3.7, WriteBack §3.3/§3.4/§3.7, IQ §9, DTLBProbeCL §1.1/§1.6/§3.2/§3.3, Decode/Rename's VecLSQUop contract)"，并加一条 §7 sweep 校验这 5 处外部节在对应文件里真实存在（本次评审未越界读取邻居文件，故不对其内容作结论）。

---

### S-2 **[M]** I8 的验收面当前不可执行，且规格自己承认

- Block §0 banner（C-E24）："**I8 PENDING (F-56 …); Gate 2 not green …** The statuses live at those sites; this banner only surfaces them."
- Block §0 I8 :93："**STATUS: PENDING F-56 — this invariant is a REQUIREMENT, not a met gate.** No `pymtl3/o3-block-tests/LSQv2_*` directory exists yet, so **the pass condition cannot be satisfied today and must not be read as satisfied**."
- Block §7 :638："the set's test rows number 259 … no row is downgraded to draft."

即：规格集定义了 259 条测试义务，而它们的目标目录 0/15 存在。规格对此是**诚实的**（反复声明"不得读作已满足"），但"自包含"的意义上是缺口：一个实现者无法从规格集出发判断自己是否做完。

同样地，Block §7 :679 对 Gate 2 自陈："at this pass the tool is not yet green … the only Block-named row (`W19b`) is UNRESOLVED both before and after this pass"。

---

### S-3 **[M]** 四个 Gate 的验收依赖集合外的三个脚本，且规格自称未全绿

| Gate | 工具 | Block §7 自陈状态 |
|---|---|---|
| Gate 1 | `src/cpu/pyo3/tools/diag/open_flag_census.py` | `live=0 unregistered=0`（exit 0）为验收线 |
| Gate 2 | `src/cpu/pyo3/tools/diag/wrow_census.py` | **"the tool is not yet green"**（残余 mismatch 在 Parent↔child 缝；`W19b` UNRESOLVED） |
| Gate 3 | （与 Gate 4 同为 pre-commit 集） | — |
| Gate 4 | `src/cpu/pyo3/tools/diag/applied_form_census.py` | `failures=0 unparseable=0`（exit 0）为验收线 |

三个脚本不在 `docs/` 内、不在规格集内，其判据（`asserts:` 语法、"`A@File => B`" per-home scoping）的规范定义在 Block §7 的 §20 G-24 / §20 G-47 两条里。也就是：**规格的可判定性外包给了三个未被本评审检查的脚本**。建议把脚本的判据语法移入规格（或 `docs/block_spec_cl/_TOOLING.md`），否则"规格自洽"无法独立验证。

---

### S-4 **[m]** 多线程形态已被大规模重述，但唯一被参数化的配置是 `MaxThreads = 1`

Block §2 `MaxThreads` 行明确："value = 1 — the bare-metal testbench and the parity configuration, **and the only configuration any spec in this set is parameterized for**"。

而 2026-10-22/23 的 SQ 系列裁决（SQ-Q1/Q6/Q10/Q12/Q13/Q16/Q17/Q18/Q19/Q27/Q31）把 PSQ/ORB/LRQ/RAR/RAW/NSQ/MergeBuffer 全部改为**共享单实例 + per-tid 头**、把 `free_credits` 改为**全局单计数器**、把 `lq_idx`/`vsq_id` 保留为 per-thread 值而 `lrq_idx` 全局化。这些重述在 `TidW = IdxW(1) = 0` 的退化配置下**全部不可观测**（结构退化为单实例、owner conjunct 恒真）。

即：多线程语义写了很多，但没有一条断言能在 `MaxThreads = 1` 下被执行。这是自包含性上的"未验证分支"。

---

### S-5 **[m]** 工作区基线不干净（不影响规格文本，影响可复现）

评审基线 `5bab4207d9e8` 下：`M src/cpu/pyo3/riscv-tests`（submodule 脏）、`?? u7_inventory.tsv`（未跟踪）。规格文本本身全部处于 HEAD 状态。

---

## 5. 逻辑自洽（Logical coherence）

总体评价：**高**。核心因果链闭合且可推演：

```
dispatch 信用边 (reserve_credits, running avail)
  → STA 分配 psLsElem 个 cflow（每 cflow 一次 write_addr，置 sta_done）
  → 五条 VSQ-id 前沿由 PSQ per-entry 事实折出、parent 发布
  → retire gate（executed ∧ retire_ready 覆盖）→ set_can_wb
  → drain（VSQ 程序序、defer 不停顿）→ FREE/DEALLOC
  → 信用归还（四条 mutator，PSQ 单家）
```
配一条反向修复链：`RAW registration(visibility) → nuke → squash+refetch → fresh LRQ entry`。

以下几处是需要留意的脆弱点，而非错误。

### L-1 **[B]** `sta_done` 的写者集合未在任一 `Set / cleared by` 表中闭合

I20（clear-at-admission 教义）要求：**每个 per-occupancy 字段都在其 admission/alloc 边被置位或清零**，且"any per-occupancy writer table in this set uses the head `Set / cleared by`"。

而 `sta_done[vsq_id]`：

- **置位**：PSQ，在 `write_addr` 边（ADR §20 M6：per-cflow，一次一个 slot）。
- **清零**：`reserve_credits` 的 accept（ADR §20 G-3），即 **admission 边**。

`reserve_credits` 是 parent W1 → PSQ 的 callee（Parent §1.2b / §3.1）。规格说 "the PSQ latches the reservation at the admission edge and **remains the single `free_credits` owner** (R2 stands)"——这句话只保证了**信用计数器**的单家，没有保证 **`sta_done` 位**的单家。

同时 I20 点名的"canonical per-structure forms"清单是：VSQ 的 `executed`/`barrier_processed`/`fault`/`link_head`、PSQ 的 `psLsElem_latched`/`data_only`、StoreUnit 的 ~~`amo_rec`~~、MergeBuffer 的 per-slot fields。**`sta_done` 不在这个清单里**，尽管它是 I20 教义的**首个裁定对象**（"This is the shape ADR §20 G-3 first ruled for `sta_done`, now general"）。

**后果。** R2（信用单家）与 I20（per-occupancy 字段在 admission 边清零）两条教义在 `sta_done` 上相交，但相交处没有一张 writer 表。若实现者把 `sta_done` 的 clear 放在 parent 的 admission pass 里（因为它observably 发生在 `reserve_credits` 调用处），则违反"PSQ 拥有该边"；若放在 PSQ 的 `reserve_credits` handler 里，则需要 Parent W1 的 payload 携带 `vsq_id`（ADR §20 M2 确实加了），但没有一张表记录"PSQ 的 `reserve_credits` handler 是 `sta_done` 的 clearer"。

**建议裁决。** 在 PSQ §2 的状态表里为 `sta_done[vsq_id]` 增一行，表头 `Set / cleared by`，内容：`Set: PSQ §3.1 write_addr 边（per-cflow 首次调用）` / `cleared by: PSQ §3.0 reserve_credits handler 在 admission 边（ADR §20 G-3）`。并在 I20 的 canonical forms 清单里补上这一行。

---

### L-2 **[M]** 四类"零 cflow"对象各有各的逃生通道，词汇不统一

| 对象 | 通过/把持的机制 | 用语 |
|---|---|---|
| **pre-STA** store（TLB miss / walk pending） | `sta_done = 0` ⇒ **把持** | "pre-STA HOLDS"（ADR §20 M1） |
| **drained** entry | `drained` fact ⇒ **离开** | "settled escape"（§14 G-3 AMENDMENT / F1-A） |
| **零 cflow placeholder**（FENCE / aq-load anchor） | `drained` 的 placeholder carve-out + `barrier_processed` ⇒ 通过 | "zero-cflow placeholder carve-out"（ADR §20 G-2） |
| **零参与 store**（`vl = 0` / `vstart ≥ vl`） | settled `psLsElem = 0` 读法 ⇒ 通过 | "the settled `psLsElem = 0` reading"（ADR §20 G-12 / G-21） |

四者都是"这条 entry 的 cflow 全集为空 ⇒ 全称量化真空为真"这一**同一个洞**的补丁，但补丁用了**四套词汇**、分散在 `visibility`/`retire_ready`/`drain`/`data_ready`/`st_addr_ready` 五条前沿的不同行里，且每条前沿的补丁组合不同（`data_ready` 明确"carries no barrier clause"、`st_addr_ready` 用 "(with store bytes)" 测试、`drain` 用 drained carve-out、`visibility` 用 ¬drained + barrier clause、`retire_ready` 用 settled escape + "(with store bytes)"）。

**规则总量正确**（每条都有 ADR 裁号），但**枚举式逃生口是回归高发区**：新增第六条前沿或第六类零 cflow 对象时，没有一张表告诉作者"必须回答这五个问题"。

**建议。** 在 PSQ §3.8 建一张矩阵：行 = 五条前沿，列 = 四类零 cflow 对象 + Nacked/stale，格 = 通过 / 把持 / 不适用 + 依据裁号。这能把当前散在五段散文里的 20 个判定收敛成一张可机检的表。

---

### L-3 **[M]** ORB 交换的两条强度不同的 liveness 不变式并存

- Block §0 ORB 行："each exchange advances the head by ≥ 1, **because `evict-youngest` takes the youngest same-owner PSQ entry, never the head's**"。
- Block §6.4a step 4 / PSQ §3.6（SQ-Q13(a)）：promote-oldest/evict-youngest 保持的是 **"per-owner minimum — the oldest in-flight cflow of the same owner — PSQ-resident"**，并注明 "stated on that weaker premise — **the stronger 'the PSQ holds the oldest' fails after one swap**"。

即：强不变式（PSQ 持有最老）在**一次交换后即失效**，规格承认并改用弱不变式。但 §0 的措辞（"advances the head by ≥ 1 … never the head's"）读起来仍像强不变式。实现者若按 §0 写断言，会在第一个 swap 后 fail。

**建议。** §0 ORB 行把 "the head advances by ≥ 1" 显式标注为**交换步内的性质**，并 cross-ref 到 PSQ §3.6 的弱不变式作为**跨交换**的存活性质。

---

### L-4 **[m]** `DTLBPorts = 7` 的 census 与 `VLoadPorts = 1` 的 accept 预算之间存在未断言的耦合

§2.3 `DTLBPorts` 行的推导是：`LoadPorts(3) + storeAddrPorts(2) + VStoreAddrPorts(1) = 6`，加上 entry-driven 重翻译 1 ⇒ 7；并声明 "the count is **not** `VLoadPorts + LoadPorts`：a vector **load** uop's translation is issued by the Vector-LDU cflow former, so its requests are *not* a separate requester class"。

这个推导依赖 `FlowIssueRate = 1`（§2.3，ADR §16 `g-1`/`g-P6` RULED）：vector STA/LDU 每周期各出 1 个 cflow，所以 vector 侧每周期只贡献 1 个 `translate_req`。

但 §2.6 的验证约束清单里**没有** `DTLBPorts` 与 `FlowIssueRate` 的耦合等式（只有 `DTLBPorts = LoadPorts + storeAddrPorts + VStoreAddrPorts + 1 = 7` 与 `ResponseBufferDepth ≥ 1`）。若 `FlowIssueRate` 被调到 2，census 立刻不足而没有任何 sweep 会报。

**建议。** §2.6 增加一条：`DTLBPorts ≥ LoadPorts + storeAddrPorts + VStoreAddrPorts + FlowIssueRate`（当前值 7 = 6 + 1），或明确写 "the census is stated at `FlowIssueRate = 1` and must be re-derived if the pacer changes"。

---

### L-5 **[m]** 计数型断言随时间漂移

- §0 :73：`is_before/is_not_before/is_after` — "~71 uses set-wide, ~21 as `is_before`, ~37 as `is_not_before`, plus `is_after`"。
- §7 :638："the set's test rows number 259"。
- §7 :680："`status.md`'s gate-count line — four gates, four artefacts"。
- §7 :704 的 sizing 断言用具体数字（16 / 16 / 80 ≥ 22 / 24 ≥ 22）。

这些都是**快照**而非**不变量**：下一次文本 pass 后它们必然失真，而失真后无法被任何工具发现（§7 自己也承认 "the `clean=` count grows as rulings land; the acceptance is the absence of failures, never a literal count"）。建议把这类计数改为"由工具在运行时输出"或直接删除，只保留不变量形式。

---

## 6. 重复与冗余（Duplication / Redundancy）

### D-1 **[B]** `visibility` ↔ `retire_ready`（= C-1，此处给出合并方案）

**合并方案（若架构师采纳 (a)）：**

1. PSQ §3.8 只保留一条折式：`retire_ready_fold`（= 现有 `retire_ready` 定义）。
2. `visibility` 改为该折式的**只读别名**，在 §3.8 内加一句："`visibility` ≡ `retire_ready` 的同一指针值；两个名字服务于两组消费者（RAW 注册/释放 + `C_SMF` vs VSQ retire walk），语义上不是两个条件。"
3. Parent §3.4 发布表的 `visibility_frontier` / `retire_ready_frontier` 两行加 cross-ref，注明同指针。
4. Block §0 `visibility` / `retire_ready` 两行改为一行 + 别名说明；删除各自独立展开的条件。
5. §7 `g-21` frontier monotonicity 义务里"五条"改为"四条独立折式 + 一个别名"。

**收益：** 消除一处"改一处必须改两处、而两处互不引用"的传播风险；`sta_done` / settled-escape / `psLsElem = 0` 三条修订的落地清单各减 1。

**风险：** 若架构师能给出两者取值不同的状态反例（例如 `retire_ready` 的 "LIVE" 谓词与 `visibility` 的 "¬drained" 谓词在某个中间态不一致），则不应合并，而应把反例写入 PSQ §3.8——**当前文本没有这个反例**。

---

### D-2 **[M]** 五条前沿是同一 fold 模式的五次实例化（规格自陈）

Block §0 :64 对 `data_ready` 的自述："a **fifth instance of an existing pattern**, not a new mechanism."

但五条前沿在 PSQ §3.8 里是**五段独立散文**，每段各自重述：`sta_done` conjunct、`(with store bytes)` 测试、settled/drained escape、zero-cflow carve-out、barrier clause、per-cycle walk bound。保守估计这五段的重复内容占该节篇幅的 40% 以上。

**建议。** PSQ §3.8 改写为：

```
frontier_fold(fact) := min{ vsq_id : live ∧ with_store_bytes ∧ ¬fact(vsq_id) ∧ ¬escaped(vsq_id) }
```
加一张**事实表**：

| 前沿 | `fact(e)` | `escaped(e)` | barrier clause | 消费者 |
|---|---|---|---|---|
| `st_addr_ready` | 所有 arrived cflow 地址可见 ∧ 无 stale/Nack | settled | **有**（`barrier_processed` 前把持） | `C_MA` |
| `drain` | `drained` | placeholder carve-out | 无 | `C_ST` / AMO-DRAIN / `C_SMF` 的 drain 半 |
| `visibility` | `sta_done ∧ PSQ-resident ∧ check-complete` | `drained`（含 psLsElem=0 读法） | 有 | RAW 注册/释放、`C_SMF` 的 promote 半 |
| `retire_ready` | 同上（= visibility） | settled | 无（placeholder 非候选） | VSQ retire walk |
| `data_ready` | 所有 cflow `dataValid` | settled | 无 | `C_FF` |

一张表替代五段散文，同时让 C-1 的同义性**在结构上显形**（第 3、4 行的 `fact` 列立刻可见相同）。

---

### D-3 **[M]** dispatch admission conjunction 四处重述，且 pre-take / post-take 两形态并存

出现位置：

1. Block §0 I1 :82（含 C-E05 / C-I01 两条修正案）
2. Block §2.6 :279（§20 G-27 bundle bound，含 C-I01 修正案）
3. Block §6.4a step 1 :612
4. Parent §3.1 #2 / §3.6 rule 0（Block 引用，未直读）

四处的 conjunction 文本：

```
VSQ-free ∧ (NSQ-empty ∨ avail − its_takes ≥ head.nsLsElem) ∧ (avail ≥ nsLsElem ∨ NSQ-slot-free)
```

其中**第二个 conjunct 同时存在被 strike 的 pre-take 形态**（`NSQ-empty ∨ avail ≥ head.nsLsElem`）与**生效的 post-take 形态**（`avail − its_takes ≥ head.nsLsElem`）。也就是说，读者在 4 个地方会看到 8 个版本的 conjunct，其中 4 个是作废的。

**建议。** conjunction 只在 Block §0 I1 定义一次（含一次 supersession note），其余 3 处改为 "I1 的 conjunction，post-take 形态（ADR §20 G-28）" 的单行引用。

---

### D-4 **[M]** `sta_done` conjunct 的重述（= CL-2 的另一面）

≥15 处展开。见 CL-2。建议：在 Block §0 建一张 `sta_done` 的 "Landing set" 表（文件 / 节 / 该处承担的角色：定义 / 引用 / 测试义务），并把"展开"降级为"引用 + 该处特有的推论"。

---

### D-5 **[m]** clear-at-admission 教义（I20）七处

Block §0 I20 :107（教义 + banned 表头清单）、Block §7 §20 G-23 :655（测试义务）、VSQ §2/§3.1/§6、PSQ §2、StoreUnit §2、MergeBuffer §2。

I20 已经是一条例行的"集合级不变量"，却在每个子块各写一遍（因为每个子块要列出自己的 canonical forms）。这本身合理；问题是**清单本身在 I20 里已经列全了**，子块再列一遍就成了双份清单，需要同步维护。建议子块改为引用 I20 + 只列自己特有的字段。

---

### D-6 **[m]** `uop_id` 定义与使用八处，其中三处仍携带已删除记录的作废注

Block §0 :49（定义家）、§3.5(a) #3、§6.4 step 3 :606、§6.4a step 3 :614、§7 H4/H5 :691、PSQ §2、StoreUnit §3.5、MergeBuffer §2。

其中 §6.4 :606 与 §6.4a :614 都带着"（**ADR §20 removed two members from this list:** the VectorLSQ `uops[]` record … and the VectorLSQ record key (the record itself is eliminated — SQ-Q19)）"这样的括号说明；§0 :49 也有一段 "**`uop_id` is NO LONGER the VectorLSQ record's key (ADR §20)**: that table is eliminated (SQ-Q19, 2026-10-22) …"。

即：**一个已被删除的结构，在三处仍以"曾经存在过"的形态占用篇幅。** 建议 SQ-Q19 删除后，把这三段压缩为 §0 一处（"SQ-Q19 eliminated the VectorLSQ record；因此 `uop_id` 的消费者是以下四项：…"），另两处直接删。

---

### D-7 **[m]** 14 份子块共享的 boilerplate（语义重复而非文本重复）

机械检查只找到 9 条跨文件完全重复行，全部是模板 boilerplate。但**语义**重复远多于 9 条：

- `## 0. Inherited Frozen Decisions (no re-litigation)`：14/14 分各有此节，且内容高度同构（都继承 ADR 0043 §1/§2/§6/§11 的同一组冻结决策）。
- `## 5. Simplifications and Explicitly Out of Scope`：13/13。
- C-I02 修正案（bare `G-n` 引用加家族前缀）：15/15 全文复制。
- "Variant: LSQv2 variant declared at Block §0 (variant statement)"：13/13。
- "i5/i6: ≤ 1 call per interface per cycle; det=1."：5/5。
- ADR §16/§17 grill 头（"as applied by this spec"）：PSQ/StoreUnit/VSQ 3 份 + RAR/RAW 2 份（load 家族变体）。

模板化本身是正确的（保证结构一致），但 **C-I02 那条 15 份全文复制的修正案**是唯一一条"每次新裁决都可能需要在 15 个文件里同步"的机制——如果未来出现 C-J 系列，又是 15 份。建议把这类集合级修正案集中到 Block §0 的一张"集合级修正案登记"表，子块只写一行 `（见 Block §0 C-I02）`。

---

### D-8 **[m]** `tlb_hint` / `epoch` / TLBI 三件套的解释重复展开 ≥10 次

Block §2（宽度表 3 行：`TLBTxnN`、`TlbHintW`、`EpochW`）、Block §3.1（`translate_req` / `translate_result` / `alloc_tlb_txn` / `dcache_load_resp` 四行）、Block §3.3、Block §6.7、Block §7 的 §20 G-10 / G-11 / G-20 / G-29 / G-30 五条、LRQ §3.6、PSQ §3.9、StoreUnit §3.2。

其中 `epoch` 的"requester 盖章、DTLB 原样回声、响应报告 asked-in-era-N"这一句在 Block §3.1 :340、§3.3 :370、§7 :652 三处完整展开。

建议：Block §3.3 定为 `epoch` 语义家，其余改为引用 + 该处特有的推论（G-10 的 mark-time latch、G-20 的 request-carries、G-30 的 doomed-response）。

---

## 7. 建议的裁决队列（按优先级）

| # | 缺陷 | 等级 | 需要的裁决 |
|---|---|---|---|
| 1 | C-1 / D-1 `visibility` ≡ `retire_ready`？ | **B** | 合并为一条 + 别名，**或**给出两者取值不同的状态反例写入 PSQ §3.8 |
| 2 | L-1 `sta_done` 的 `Set / cleared by` 行 | **B** | 在 PSQ §2 增一行，并补入 I20 的 canonical forms 清单 |
| 3 | CL-1 修订史内联 | **B** | 采纳"作废内容移出规范性段落、原地只留一行 supersession note"为集合级约定；一次性 pass 清理 |
| 4 | C-2 `RarP0Slots` 界 | M | 定默认值 `2×LoadPorts`，或写明"§2.3 为下界、RAR §3.5 为 margin 选择" |
| 5 | C-3 "scaled" 一词两义 | M | 引入 `VLEN-tier` vs `MinimalLsqV2Config` 两个不重叠词 |
| 6 | C-4 PSQ §3.8 "Both ordering frontiers" | M | 改为"所有读 cflow 全集的前沿"并逐条列出各自条件 |
| 7 | CL-2 / D-4 `sta_done` Landing set | M | 每条裁决自带 `Landing set:` 字段，纳入 `applied_form_census.py` 校验 |
| 8 | D-2 五条前沿折式归一 | M | PSQ §3.8 改为 `frontier_fold(fact)` + 事实表 |
| 9 | D-3 admission conjunction 四处 | M | 只在 Block §0 I1 定义，其余改引用 |
| 10 | L-2 零 cflow 逃生矩阵 | M | PSQ §3.8 建"前沿 × 零 cflow 对象"矩阵 |
| 11 | S-1 对外依赖清单 | M | 修正 §0 的 self-contained 声明，加 5 个邻居面 + 一条 sweep |
| 12 | S-2 / S-3 I8 与四 Gate | M | 明确"验收面当前不可执行"，并把工具判据移入规格 |
| 13 | L-3 ORB 强弱不变式 | M | §0 ORB 行标注步内/跨步性质并 cross-ref PSQ §3.6 |
| 14 | CL-3 同义别名 glossary | M | 建集中 glossary，并把 sweep (d) 升级为"规范性段落不得出现废弃拼写" |
| 15 | CL-4 `is_frag1` 六处 | M | 压缩为 Block §2 一张 tag 字段生命周期表 |
| 16 | C-5 两处悬空引用 | m | 修正 `PSQ §3.1a`（→ §3.9？）与 `Block §1.2`（→ §2.3？）；扫描器加 strike-span 豁免 |
| 17 | C-6 宽度定义越界 | m | 两处改纯引用，或在 sweep (c) 显式列出豁免 |
| 18 | CL-5 / CL-6 / CL-7 | m | 死符号附表、Variant B 声明改写、glossary |
| 19 | L-4 / L-5 / S-4 / S-5 | m | `DTLBPorts`–`FlowIssueRate` 耦合断言、删除计数型断言、多线程未验证分支的说明、基线清理 |
| 20 | D-5 / D-6 / D-7 / D-8 | m | 四项重述收敛 |

---

## 8. 不被判为缺陷的项（已核查）

以下项经核查**不是**缺陷，列出以免后续评审重复投入：

1. **文件编码**：15/15 无 CRLF、无 lone CR、无 BOM、无 tab、无同形字符。终端里偶尔看到节号被显示成两个乱码字符，是 shell 按 Latin-1 解码 UTF-8 的显示假象，文件本身是干净 UTF-8。
2. **块级复制粘贴**：跨文件完全重复行仅 9 条且全为模板 boilerplate；文件内连续重复块 0。
3. **`§` 符号高频率**（14,652 次）：是节引用符号，非同形字符。
4. **`execute_load` / `execute_store_addr` 的 "v1-frozen baseline" 行含 `cluster_id`/`iq_local_id`**：经核对，这一对在 v1 已随 ADR 0033 存在；ADR §20 G-5 (ii) 是把它们**加到 vector 行**，不是加到 scalar 行。故 baseline 行未被污染。
5. **Block §4 无 Timing / §6 无 FSM**：是 Variant B 的委托设计，理由写在 §4/§6 的 M-16 委托注里（虽与 §0 的 Variant B 声明措辞冲突，见 CL-6，但设计本身是有意的）。
6. **`LRQSize` parity 120 ≠ `8·MaxFlowNum` = 128**：§2.2 明确声明 120 是"adopted XS literal, NOT an instance of that formula"，且 `LRQSize % free_width == 0` 在 120/24/256/512 四档均成立。不是缺陷。
7. **子块 §8 无存活 open flag**：已全部 RULED/CLOSED（剩 7 条命中全为删除线历史条目或有明确裁定）。
8. **`sq_phys_idx` 与 `ps_idx`/`orb_idx` 的区分**：§0 :55 与 §7 seqnum-ban 行都已明确，且 §7 有专门 sweep。不是缺陷。
9. **`is_before` 的 quadrant form 被 STRUCK**：§0 :73 明确定性为"NOT equivalent; it inverts 50.4% of reachable pairs"，并禁止任何 quadrant escape。处理正确。

---

## 9. 覆盖度声明与局限

**已覆盖：** 15/15 文件的标题树；Block 全文 §0–§7（894 行中的 32–730 行连续覆盖，另加 §8 起始）；PSQ §3.8 全文；Parent §3.4 全文；4 类机械检查（卫生 / 同形字符 / 重复 / 跨文件引用）。

**未覆盖（诚实声明）：**

- Block §8（v1 Delta，730–878）与 §9（CL Modeling Conventions，878–894）未逐行通读。
- 14 份子块规格的 §2（内部状态）/ §3（功能）/ §4（时序）/ §6（测试义务）**未逐行通读**——本报告对这部分的结论来自标题树、跨文件引用矩阵、single-home 声明扫描和 targeted grep，不是全文通读。这意味着：**子块内部的自洽性缺陷（例如某个状态字段在 §2 与 §3 的写法不一致）可能未被发现。**
- ADR 0043（309 KB）**未被通读**；本报告不判断"规格是否符合 ADR 0043"，只判断"规格内部是否自洽"。凡涉及 ADR 裁号的地方，本报告假设规格对该裁号的引述是准确的。
- 邻居规格（Commit / WriteBack / IQ / DTLBProbeCL / Rename / Decode）**未读取**，故 S-1 只列依赖不断言其内容正确。
- 三个 Gate 脚本（`open_flag_census.py` / `wrow_census.py` / `applied_form_census.py`）**未运行也未读取**；S-3 只复述规格自陈状态。
- 实现代码（`pymtl3/o3/lsq_v2/`）**未读取**（按 pyo3-debug 的 spec-first 铁律，本次是规格评审，代码一致性不在范围内）。

**建议的下一步：** 若要达到"完整覆盖"，需要一次以**子块 §2/§3/§4/§6 全文通读**为主的第二轮评审（约 3,000 行），重点查"状态字段在 §2 定义 / §3 使用 / §6 测试义务之间的一致性"。本报告的第 7 节裁决队列不因第二轮而失效。

---

*报告结束。全部结论独立于 `docs/reviews/` 下的任何既有评审文档。*
