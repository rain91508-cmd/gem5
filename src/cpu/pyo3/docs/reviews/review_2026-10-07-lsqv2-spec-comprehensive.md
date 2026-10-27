# LSQv2 规格集综合评审 —— ADR 0043 保真度 / 一致性 / 自包含性

**日期**：2026-10-07
**基线**：`eabc1d9e62`（`docs(lsq-v2): ADR §19 — the final two flags ruled; the grill list is now EMPTY`，2026-10-06 23:33 UTC）
**评审对象**：`src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md` 共 **15 份**（4008 行 / 1.24 MB）
**权威参照**：`src/cpu/pyo3/docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`（237 行）+ `docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md`（Rev S3）+ `o3_execute/CONTEXT.md`
**方法**：`.trae/skills/pyo3-debug` 的 Phase 1 —— 主 agent 只做编排与综合，**11 个并行分析单元**分别独立阅读与分析，各自有明确边界、互不重叠。明细见 §9 附录。

> **重要：本次评审为只读。** 除新增本文件与 `_lsqv2_comprehensive_2026-10-07/` 下的 11 份单元明细外，未修改任何仓库文件（`git status` 于 `block_spec_cl/` 干净）。

***

## 1. 结论摘要

### 1.1 总体判定

**机制内核：忠实。已裁决事项的横向传播：严重且成体系地遗漏。**

ADR 0043 的**核心机制**（cflow 按 line 成员资格合并、空闲表 PSQ + dispatch 预留 + STA 释放、VSQ-id 年龄矩阵、ORB、NSQ、五前沿/可见性前沿、masked-off 不分配、B-6 操作数投递）在 15 份规格里**确实落地了**，而且落地得很扎实——逐条 grep 确认，已作废的旧模型（per-flow PSQ 槽、marker bundle、born-`vec_inactive`、槽内 `paddr2`/`cross`、LRQ==VLQ、`st_data_ready_vec`、whole-chunk splice、F-59~F-62）在整个集合里**无功能性残留**，15 份文件全部 LF-only。这一部分的工程质量是高的。

**但「ALL SECTIONS APPLIED / ZERO OPEN FLAGS」这个自述只在「每条裁决至少有一处文字」的意义上成立，在「一个读者能无歧义地被导向正确实现」的意义上不成立。** 三个层次的缺陷同时存在：

| 层次 | 判定 | 一句话 |
|---|---|---|
| **ADR 0043 本身** | ✗ 不合格作为核对基准 | 它的主体裁决集 Q1–Q40 **在任何文件里都不可枚举**；且它自己至少有 4 处正文与它自己的后续节（或已正确落地的规格）矛盾且未标 supersede。 |
| **规格集：横向传播** | ✗ 不成体系 | 已裁决事项的**传播是手工的、无 enforcement 的**，导致同一裁决在不同文件的登记状态互斥（`g-10` 在 VSQ 同一文件内一处 RULED、一处 STILL OPEN）。 |
| **规格集：内部逻辑** | △ 有 10 处真实缺陷 | 另有若干影响可实现性的逻辑洞：VSQ 占位符永不释放、标量 credit 返还无数据源、LRQ `scheduled` 允许重复在飞、MergeBuffer 无掩码不可判定。 |

### 1.2 与上一次评审的关系

上一轮（Gate-2 fix pass）的方法论补丁是：**把「跨文件核对」确立为独立的检查单元，因为它是当时唯一抓到缺陷的手段**（它抓到了 RAW 的 `vsq_id` 半落地、三处指向不存在 `W6`、parent `W6a` 残留 `rar_reg`）。

**本轮把该单元制度化后，它又抓到了同一形态的新缺陷**——见 §4。这不是巧合，而是说明：**当前的修改方式（按文件分波）在结构上就无法保证跨文件传播的完整性，必然反复产生 half-apply**。这是本轮最重要的方法论结论，见 §7.1。

### 1.3 缺陷计数（去重后）

| 级别 | 条数 | 含义 |
|---|---|---|
| **B**（阻断） | **17** | 忠实实现者会造出错误/不可实现的东西，**进入实现前必须修** |
| **M**（误导） | **39** | 会引发返工或两份互不兼容的实现 |
| **m**（瑕疵） | **41** | 表述、卫生、引用约定 |
| 合计 | **97** | 单元报告原始条数约 205 条，去重后 97 |

***

## 2. 覆盖范围与方法

### 2.1 单元划分

| 单元 | 负责文件 | 核对裁决数 | 已落地 | 部分 | 未落地 | 矛盾 |
|---|---|---|---|---|---|---|
| A1 | `LSQv2_Block_Spec.md` | 78 | 69 | 7 | 1 | 1 |
| A2 | `LSQParentCL` + `LQSupport` | 92 | 83 | 5 | 0 | 0 |
| A3 | `LoadUnit` + `LoadQueueReplay` | 57 | 49 | 3 | 0 | 0 |
| A4 | `LoadQueueRAW` + `LoadQueueRAR` | 40 | 33 | 6 | 0 | 0 |
| A5 | `PhysicalStoreQueue` + `StoreUnit` | 54 | 48 | 6 | 0 | 0 |
| A6 | `VirtualStoreQueue` + `StoreSetCL` | 34 | 26 | 5 | **1** | **2** |
| A7 | `VectorLSQ` + `MergeBuffer` + `VirtualLoadQueue` | 46 | 42 | 4 | 0 | 0 |
| A8 | `TestbenchInjection` | 35 | 18 | 6 | **8** | **2** |
| **合计（按文件计次，同一裁决可被多个文件重复计入）** | 15 份 | **436** | **368** | **42** | **10** | **5** |

另三个专项单元（检查维度与上表不同，故不计入该表）：

| 单元 | 维度 | 产出 |
|---|---|---|
| A0 | ADR 0043 权威性 + 自一致性 + 与前置 ADR/计划的关系 | 拆出 **127 条原子裁决**，其中 **18 条不可客观判定**；B6 / M7 / m5 |
| A9 | 跨文件符号 / 参数 / 引用 / 术语一致性 | B4 / M7 / m9 |
| A10 | 自包含性 + 模板合规 + 卫生 | B4 / M14 / m7 |

### 2.2 明确 out of scope

- **代码一致性**：本次不核对 `.py` 实现。按 `IMPORTANT.md` 的铁律，spec 为真值来源；代码偏差不在本报告范围。
- **§3.1 列出的 18 条「不可客观判定」裁决**：本报告不替作者补全裁决内容（那是架构师的职责），**只记录其存在并标为「不可核实」**。

***

## 3. 保真度：ADR 0043 的设计变更是否都落地了？

### 3.1 结论

**ADR 0043 的 127 条原子裁决中，能在 15 份规格里找到至少一个落地点的占绝大多数；但：**

- **18 条（14%）本身无法被客观核验（grep 或执行都无法给出判定依据）**（ADR 只承诺了方向，没承诺可识别的形式），因此「是否落地」无法核实——这些最容易在后续波次静默漂移。
- **有 1 条裁决（`§18 g-store-pc-carrier`）判闭但机制可能不存在**（存在争议，见 F-06）。
- **有 5 处状态记为「与裁决矛盾」**，全部是同一种形态：**登记的口径停留在 ADR 裁定之前**。

### 3.2 高危项逐条核验表（手动 grep 确认）

| ADR 裁决 | 核验结果 | 证据 |
|---|---|---|
| PSQ 空闲表 + dispatch 预留 + STA 释放 | ✓ | PSQ §3.0/§3.1/§3.5；`free_credits` 单一 owner 已落实（PSQ §3.0 R2） |
| cflow 按 **line 成员资格**（非地址连续）+ bank 冲突切分 | ✓ | LoadUnit §3.1a / StoreUnit §3.1a；`bankaddr = log2(64/VLENB)`；LoadUnit:189、MergeBuffer:48 明确「reverse bank map」 |
| 标量 `nsLsElem` **翻倍为 2**（§15 R4） | △ **部分传播** | Block / PSQ / VSQ / parent 已为 2；**StoreUnit / VectorLSQ / TestbenchInjection 未同步**（见 F-08） |
| 年龄键 = **VSQ id + 预算年龄矩阵**（§3） | ✓ | RAW:110 `is_after(entries[i].sq_snap, S.vsq_id)`；PSQ:218；RAR 侧 `vsq_id=0` 是正确的（load↔load 用 VLQ `lq_idx`） |
| **`seqnum` 不得参与功能语义** | ✓ functional use = 0 | 唯一出现是被明确标注的签名穿透 |
| ORB（§5）/ NSQ 仅向量（§6）/ 可见性前沿 | ✓ | PSQ §3.6、VSQ §3.x、parent §3.x；均以 struck/tombstone 形态出现，**无功能性残留** |
| `g-7` `bc_free_sq_entries = min(VSQ-free, floor(free_credits/2))`（§19） | ✓ 机制已落地 / ✗ 存档未更新 | parent §3.4、PSQ §1.1 已实现；**PSQ §8:317、parent §2:94、VSQ §7:264 仍标 OPEN**（见 F-01） |
| `g-10` `barrier_processed` 置位者 = parent rob-keyed ROB-head walk（§19） | ✓ 机制已落地 / ✗ 存档未更新 | VSQ §1.1:39 明确写了 parent rob-keyed walk 且标 **RULED**；但 **VSQ §8:269 同文件写 STILL OPEN**（见 F-01） |
| 旧模型作废（8 项） | ✓ 全集合 grep 无功能性残留 | 仅存 strike / tombstone / supersession note，形态正确 |
| `W6` 拆分 / `rar_reg` 删除 | ✓ 已闭环 | 上一轮的三处缺陷确已修复；无悬空 `W6` 引用 |

### 3.3 「半落地」——本轮最应警觉的形态

上一轮的 RAW `vsq_id` 事故本轮**没有重演**（A4、A5 独立确认 PSQ→RAW 两侧都在 VSQ-id 空间；A5 还给了 PSQ 侧 28 个出现点的全清单作为证据）。

**但同一种形态换了三个地方出现**：

1. **`g-store-pc-carrier` 判闭、机制存疑**（RAW §8:215 判 CLOSED，但 StoreSetCL `storeList` 无 `pc` 字段）—— F-06
2. **ADR 自身被要求改写而没改**：ADR §14 G-6 明文写「**Reword ADR §13 R5**」，该改写从未落到 ADR §13 —— F-14
3. **`nsLsElem = 2` 只传到 4/8 个相关文件** —— F-08

> 这不是执行不认真的问题。**按文件分波修订，在结构上就无法保证跨文件传播的完整性。**

***

## 4. 一致性：跨文件核对（本轮抓缺陷最多的单元）

### 4.1 【✓ 已验证】VSQ 同文件互斥口径

```markdown
VSQ §1.1:39   | `set_barrier_processed` | **parent — the rob-keyed ROB-head walk
                 (RULED, ADR §19 `g-10`)** | `(tid, vsq_id)` | ≤ 1/cycle | ...
VSQ §8:269    - **[g-10 — STILL OPEN; the parent's]** `barrier_processed` setter:
                 ADR 0043 names the flag and its companions but not its producer
                 ... **Not ruled by ADR §16/§17** ...
```
同一份文件里，`g-10` 一处 **RULED** 一处 **STILL OPEN**。（技术性说明：§8 说「未被 §16/§17 裁定」字面为真，因为它是在 §19 裁的；但它同时说 **STILL OPEN**，这与 §1.1 直接冲突。）→ **F-01**

### 4.2 【✓ 已验证】前沿个数：4 vs 5

```markdown
Block §0:48    The **five** ordering frontiers — `st_addr_ready`, `drain`,
               `visibility`, `retire_ready`, `data_ready` — ...
PSQ §3.8:203   The **four** ordering frontiers — `st_addr_ready`, `drain`,
               `visibility`, `retire_ready` — ...
parent:145     The frontier count is **FIVE** … (谁写成 four 就是旧副本)
```
ADR §16 `g-L11` 裁定了第五个 `data_ready` 前沿。PSQ 与 TestbenchInjection 未跟进：**TestbenchInjection 全文 `data_ready` / `g-L11` 出现 0 次 ⇒ 第五前沿在 testbench 里不可观测**。→ **F-07**

### 4.3 【✓ 已验证】`PSQ §3.1a` 悬空引用（2 处）

全集合 `grep -o 'PSQ §3.1a'` = **2**（均位于 `LSQv2_Block_Spec.md`，行 48 与行 687）。
PSQ 实际仅 §3.0–§3.9，**无 §3.1a**。

注意一个易混淆点：`§3.1a` 是**真实存在的章节**——但在 `LoadUnit` 与 `StoreUnit` 里（向量 cflow 计算一节），不在 PSQ。Block 那两处想指的很可能是 **PSQ §3.8（Ordering frontiers）**。→ **F-09**

### 4.4 悬空引用全集

| 目标 | 引用方 | 数 | 判定 |
|---|---|---|---|
| `PSQ §3.1a` | Block:48、Block:687 | 2 | **悬空**（B） |
| `parent §1.2` / `LSQParentCL §1.2` / `Block §1.2` | 多份 | 9 | **悬空**（M）——该节下无对应子条目 |
| `MergeBuffer §4 #7` | VLQ §3.2#2、§3.5 | 2 | **悬空**（M）——正确应为 §3.4 #7 |
| `W6` | 多处 | 0 | ✓ 已由 W6a/W6b 完全承接 |
| RAW §0:32 自引 §3.3 | RAW | 1 | 目标存在（仅冗余） |
| `StoreSetCL:17` | RAR §3.4:110 | 1 | 行号引用且偏题（m） |

**另有约 32 处使用 `文件:行号` 形式**，违反本项目「引章节、不引行号」的约定，其中**约 10 处行号已失效**（例：PSQ §3.9 引用 `RAW:41` / `RAW:102` 做年龄比较论证，两行均已易位，且该论证形式本身已被 MC-13 改用 `vsq_id` 取代）。→ **F-11**

### 4.5 参数定义漂移

`Block §2` 自称「全常量唯一来源」，实测：

- **漏登**：`P0Slots`、生成宽度 `k` 在 Block §2 无定义却被使用。
- **自相矛盾**：`ORBSize` 同一行同时写「独立于 PSQSize（ADR §2.3）」与「由 §17 定为 `PSQSize/4`」。ADR §2.3 与 §17 确有权级冲突，需 ADR 层裁定。
- **未传播**：标量 `nsLsElem = 2` 只在 4/8 个相关文件落地（StoreUnit 全文 8 处 `nsLsElem` 无一处标注标量=2）。

### 4.6 僵尸 / 孤儿符号

- **孤儿**：LRQ §1.3 声明 `stale_count` / `has_stale` 供 parent 聚合，但 parent §1.2a 无对应 mesh 行、PSQ/ORB 零导出 ⇒ 按现状实现会在 LRQ-only 0 上断言失败。→ **F-12**
- **僵尸**：已删除/取代的符号（`rar_reg`、`credit_return`、`UnalignQueue`、`promoted()` 等 7 个）**全部**处于删除线/墓碑语境，**无活引用**。这一项是健康的。

***

## 5. 清晰度 / 自包含性 / 模板合规

### 5.1 不留变更史 —— 最严重的合规违反

本套规格的明规则是「**不留变更史；作废处只留一行 supersession note**」。实测：

>`this pass` / `this wave` / `Wave-2` / `Grill pass` / `Closure-review pass` / `fix pass` 合计约 145 词次，其中 **约 64 处属编辑波次叙述，15/15 文件全覆盖**。

最恶劣的几处：

- **`LSQParentCL:250` §7 整节按 review wave 组织**（单行出现 7 次 "this pass"）——直接把编辑史写成了规格正文。
- **`LQSupport:150` §7** 同样按 "Gate-2 / Gate-A/B/C fix pass / Wave-2 review pass" 分波。
- **`LoadQueueRAW:22`** 变更史写进了 **§0 冻结裁决区**（"...the wave-2 pass did NOT land it here — this pass closes it"）——§0 是全集合最不该出现这种话的地方。
- **`Block:581/582/584/682/684`** 机器可核验 sweep 的 **pass 条件**里掺入 "added/stale/re-measured this pass" ⇒ 使 markdown 自动验收脚本带上了编辑史语义。
- **`Block:125/126/131`** §2 参数表单元格内写审计史；**`Block:335`** 代码块注释写 "before this pass NOTHING fed it in"。

→ **F-15**

### 5.2 §8 Open Items 真实性

全集合约 **106 条 §8 条目**。逐个回 ADR 0043 查证：

- **真实 open ≈ 8 条**
- **其中 0 条是「ADR-silent 的架构师问题」**
- **「假 open」（已被 ADR 覆盖却仍写 OPEN）= 5 条**

特别地：`MergeBuffer` 与 `VectorLSQ` 的 §8 标题都写着 **「Open Items (flagged — ADR-silent; for the architect)」**，而正文 8/8 与 10/10 **全部已被裁决覆盖**。标题与正文矛盾。（唯一例外：MergeBuffer item 6 是**真实实施缺口**——`g-V8` 裁决的 `seqnum` pass-through 缺上游腿，`VectorLSQ §1.2 alloc_slot` 载荷未列该字段，owner 明确。）→ **F-02**

### 5.3 自包含性

 经 A10 单元核实确认：`LSQParentCL` 与 `LQSupport` 里 `cflow`（parent 72 次 / LQSupport 18 次）、`ORB`（32/31）、`VSQ id`（8/3）**既无定义也无首次使用指向**——而 parent 的前言明写 "Self-contained"。这是「声称自包含但实际不自包含」的典型。→ **F-16**

另 7 份为「某处引了 Block §0，但不在首次使用处」，属 m 级。

### 5.4 HW 友好性

**12 个被称作 "walk" 的过程中，7 个缺每拍上界或停止条件**：

| walk | 位置 | 问题 |
|---|---|---|
| StoreSet squash walk | StoreSetCL §3.4:114 | 128 项单拍全并行 CAM + 至多 `LFSTEntries` 次同拍 LFST 失效，**无失效数上限** |
| VSQ ROB-head retire walk | VSQ §3.2 #1b:111 | 无上界 |
| VSQ FREE/DEALLOC 推进 | VSQ §3.2 #1a:103 | 无停止条件 |
| VSQ cancel-clear | VSQ §3.3:135 | 无上界 |
| PSQ frontier-fact walk | PSQ §5:247 | 文件自承 unbounded |
| VLQ 出队扫描 | VLQ §3.3:90 | 文件自承 unbounded，且是 §3.5 hard-raise 的隐含前提 |
| parent pending-table squash clear | parent §3.2 row 7c | 无上界 |

教科书式的合规范例存在可作为修法模板：**PSQ drain cursor（§3.5:159，≤ `DcacheWritePorts`/拍）**。→ **F-17**

### 5.5 骨架合规

- 14 份对齐模板形态（§0→§8）。
- **`VectorLSQ` 是唯一违规**：把 §4 槽位换成「Ordering and Policy Rules」，**整份文件无 Timing（`latency` 词频 0）**，且无任何 deviation note。模板 Variant B 明列 §4 Timing 为保留项 ⇒ 判为**违规而非合理偏离**。→ **F-18**

### 5.6 卫生

**15/15 `CRLF 0 / CR 0`** —— 唯一全合格项，与 ADR 0043 Status 自述一致。✓

不可判定不变量 3 条（Block I9/I13/I14）+ 另有 5 条缺可执行的 Check 叙述。

***

## 6. 缺陷登记表（去重后，按严重度）

> 每条标注了来源单元明细文件，便于追溯证据全文。
> **B** = 阻断（忠实实现者会造出错误/不可实现之物）· **M** = 误导 · **m** = 瑕疵

### §6.A 「状态以为 OPEN，实则已裁定」综合征（F-01 ~ F-02）

| ID | 级别 | 位置 | 内容 |
|---|---|---|---|
| **F-01** | **B** | Block §0:48 / §3.6:385 / §7:584 · VSQ §7:264 / §8:269 · PSQ §8:317 / §3.5:175 · parent §2:94 | `g-7` / `g-9` / `g-10` / `g-13` 在上述位置仍称 "open / not ruled / Flagged, not invented"，而 ADR §18–§19 已裁定且**机制本身已落地**。典型如 VSQ 同文件互斥（§4.1 已验证原文）。后果：跳过者为 Barrierless FENCE 永久占住 ROB head；绕过去补则可能长出 ADR §19 明令禁止的 CAM。来源 A1/A2/A5/A6/A10 |
| **F-02** | **M** | MergeBuffer §8:212 标题 · VectorLSQ §8:224 标题 · StoreSetCL §8:189/190/204 · TestbenchInjection §0:7/§0:24/§8:113/§8:115 | 「假 open」5 条；标题称 ADR-silent 但正文全 CLOSED。Testbench `g-9` 一处文件内**四种互斥口径**（preamble OPEN / §0 前 CLOSED+给值 / §0 后"永不按地址" / §8 CLOSED+写 `0x5C2` bit9）。来源 A6/A10 |

### §6.B ADR 0043 自身缺陷（F-13 ~ F-15）

| ID | 级别 | 内容 |
|---|---|---|
| **F-13** | **B** | **Q1–Q40 不可枚举**。ADR Status 行自述 "(§1–§11)" 覆盖 Q1–Q40，并把记录位置指向 `CONTEXT.md`。实测：ADR 正文只出现 11 个 Q 号，CONTEXT.md 只有 8 个，全 `docs/` 树**缺 Q17–Q20、Q22–Q24**。⇒ 主体裁决集无法被核对。来源 A0 |
| **F-14** | **B** | **ADR 要求改写自己而没改写**。§14 G-6:144 明文 "nuke is squash + refetch, unconditionally … **Reword ADR §13 R5**"，而 §13:128 至今仍写 "the load replays from its **LRQ entry's stored VA**"。与 RAW `vsq_id` 同形态，且发生在 ADR 自身。另有 UnalignQueue 三处陈旧文本：§15 R4:165 已废除它，但 §7:63、§11:106、§14 G-13:151 仍以现在时描述且无任何标注（**规格侧 15 份 grep UnalignQueue = 0，是正确的；ADR 是错的**）。来源 A0 |
| **F-15** | **M** | **大小写 ID 碰撞**：`§14 G-13`（跨 line 高侧，已废）vs `§17 g-13`（VSQ head walk，生效）；同类还有 G-1/g-1、G-10/g-10。另 Status 行计数不自洽：「55 flags(36 open / 15 closed / 3 double-booked)」⇒ 36+15+3=54≠55。来源 A0 |

### §6.C 真实逻辑缺陷（会造出错误实现）

| ID | 级别 | 位置 | 缺陷 |
|---|---|---|---|
| **F-03** | **B** | VSQ §3.2 #1a / §3.6 #4 | **占位符释放链断裂**：placeholder 无 PSQ 条目 ⇒ 永无 drain pop ⇒ `allocated` 永不清除 ⇒ **128 个 FENCE 后 dispatch 永久 NACK**。来源 A6 |
| **F-04** | **B** | LoadQueueReplay §3.3:142 / §1.1:38 / §3.5:150 + LoadUnit §3.4 row 1 | **`scheduled` 不代表「有 pass 在飞」**：候选取 `allocated ∧ ¬scheduled ∧ ¬blocking`，但首遍在飞的 pass 与 park 中的 pass 都满足该式 ⇒ 同一 cflow **两份在飞**（重复完成/重复释放）；且 kill 补偿按 `scheduled` 互斥不成立 ⇒ 双开火打破 Q36「ONE per early」。**另**：§6:203 的测试断言与 §1.1:38 的规范**相反**（把「从不分配」误写成「从不调用」），照此实现会条目泄漏。来源 A3 |
| **F-05** | **B** | LoadQueueRAW §0:16 | **`whole_line` 极性与权威库反向**：RAW 写 "`…drops the 2-bit sub-line field [1:0] **unless** `whole_line` is set`"，而 LQSupport §3.3:99 是 `line ∧ (whole_line ∨ [1:0]==[1:0])`。照此实现 **CBO 会漏 nuke**。来源 A4 |
| **F-06** | **B**（有争议） | LoadQueueRAW §8:215 vs StoreSetCL §2:67 | **`g-store-pc-carrier` 判闭，机制存疑**。RAW 判 CLOSED；但 StoreSetCL `storeList = {valid, vsq_id, ssid, rob_idx, addr_ready}` **无 `pc`**，且 `alloc_store` 虽收 `pc` 却不入库。**反驳证据**：RAW `nuke_out`（§1.1:56）已载 `(load_rob_idx, load_sre_id, load_pc, store_rob_idx, store_pc)` —— 该 violation payload 可能本就自足。**两种读法都成立 ⇒ 需架构师裁定**，见 §7 Q-2。来源 A4/A6 + 主 agent 复grep |
| **F-07** | **B** | PSQ §3.8:203 / TestbenchInjection:18 | 前沿个数 4 vs 5 冲突（§4.2 已验证原文）；第五前沿 `data_ready` 在 TB 不可观测。来源 A6/A8/A9 |
| **F-08** | **B** | StoreUnit / VectorLSQ / TestbenchInjection | **标量 `nsLsElem = 2`（ADR §15 R4）未传播** ⇒ 会实现出少订一份 credit 的标量 store。来源 A5/A9 |
| **F-09** | **B** | `LSQv2_Block_Spec.md:48`、`:687` | **`PSQ §3.1a` 悬空**（§4.3 已验证，全集合精确 2 处）。来源 A1/A5/A9 |
| **F-10** | **B** | MergeBuffer §2:69/76 + §3.2#3/§3.2#6 + §5 | **(a) 无掩码参与判定不可判定**：`has_mask` 零消费者，vm=1 时 `vma_mask` 编码未规定；完成会 vacuous 化 ⇒ 症状由「卡住」变为**静默错误答案**（不访存、直接回 `old_vd`、beat 被 `entry_id` 丢弃），而这是**最高频路径**。**(b) 完成仲裁落选者无状态承载**：`VLoadPorts=1` 而一指令最多 8 兄弟 uop，§2 状态表无 pending-fire 队列 ⇒ 落选者的 `create_vec_load` + VLQ mark 无载体（丢写回 + entry 泄漏）。来源 A7 |
| **F-11** | **M** | ~32 处 | `文件:行号` 引用违反本项目约定，约 10 处已失效（§4.4）。来源 A5/A9 |
| **F-12** | **M** | LRQ §1.3 vs parent §1.2a / PSQ / ORB | `stale_count`/`has_stale` **孤儿符号**，无生产者。来源 A9 |

### §6.D Store 侧正确性（A5 组）

| ID | 级别 | 位置 | 缺陷 |
|---|---|---|---|
| **F-19** | **B** | StoreUnit §3.1 #3 / §3.6 #2 | 跨行标量 store 的两个 `translate_req` **必然同 tag**（`idx` = VSQ id，两条 cflow 同属一个 VSQ 条目），而 `translate_result` **不回显 vaddr** ⇒ s1 无法分辨两条线；与同段「distinct `idx`」直接冲突。 |
| **F-20** | **B** | StoreUnit §3.1a / §3.2 #1a / §1.1:54 | `write_addr` 所需的 **`nsLsElem` 在本块无来源**：§2 无该字段，两个 execute 端口都不带它（也不带 `vecMode/EEW/nf`），§1.3 又禁止读别的结构 ⇒ 向量 store 的 `nsLsElem − psLsElem` **释放额不可导出**，不能用 active flows 数替代否则 credit 泄漏。 |
| **F-21** | **B** | PSQ §2:68 / §3.7:199 | 未 STA uop 需返还全额 `nsLsElem`，但 `sta_nsLsElem[vsq_id]` 只由 `write_addr` 写入，而 **`reserve_credits` 载荷 `(tid, counts:[nsLsElem])` 不带 `vsq_id`** ⇒ 未 STA 向量的 squash **每次漏还** credit。（追溯：ADR §15 R1 自身同缺陷。） |

### §6.E Testbench 支撑性缺口（A8 组 —— 最成规模的差距）

**32 个各子块 §6 要求的场景 → ✔11 / △7（只可观测不可构造）/ ✘14。**

| ID | 级别 | 缺口 |
|---|---|---|
| **F-22** | **B** | **`squash` 全文 0 出现** —— `squash`/`trap`/`exception`/`interrupt`/`mispredict` 均 0。归属空白，比缺口更危险：全部 §6 的 squash 断言不可构造。 |
| **F-23** | **B** | §4 #6 (L79) beat 载荷写成 `(mb_index, rob_idx, entry_id, keys, data)`，但 Block §3.1:279/280 的 `LoadToDCacheReq`/`StoreToDCacheReq` **只带 `idx`，不带这三个 id** —— 该元组属 LoadUnit→MergeBuffer 的内部回程 scatter。按此造的 responder 会断言一个 DUT 永不到达该口的载荷（正是 §4 #6 自己在 C1-22/M10 警告的失败模式复现）。 |
| **F-24** | **B** | §3 (L64) `execute_vec_load(...)` 缺 `g-L15` 已裁决的 **`mb_index` 与 `lq_idx`**（Block §3.5(a):355 / LoadUnit §1.1:59 均有）；`lq_idx` 全文 0 出现 ⇒ `mb_link` 与「解析恰好一次」两条 §6 断言失去构造入口。 |
| **F-25** | **M** | §4 #3 (L76) × §6 (L99)：responder 只签当前 epoch（不得伪造 tag），而 §6 要求断言「stale-epoch 响应被 DUT 丢弃」⇒ 两者互斥，`epoch_stale_drop_count` 在任何实现下恒为 0。 |
| **F-26** | **M** | 无标量 store/load 注入面 ⇒ 跨线/跨 4K 页混合属性、标量 `nsLsElem=2` 信用拆分律、跨线标量 load 单次 RAR 注册**全不可构造**。 |
| **F-27** | **M** | 无 FENCE/CBO/aq-rl 占位符注入 ⇒ 连本文 §4 #8 自己要求的「FENCE 与 CBO 不共占 VSQ entry」也不可构造（`barrier_processed` 全文 0）。 |
| **F-28** | **M** | 无 `tlbi_inv` + translate Nack/fault/延时响应控制面 ⇒ ADR §11 的 stale→重译→G-1 延迟 fire 在 TB 无入口。 |
| **F-29** | **m** | `bc_free_sq_entries` 边界无设施；ADR §19 g-7 点名的 `test_backward_bus_sq.py` 在 15 份规格中 0 出现。 |
| **F-30** | **m** | `nf=0` 编码（ADR §13 R6）不在 stub 负例清单；`vstart_resume`/`vl_eff`/`vl_new` 无旋钮。 |

### §6.F 其余 Major 级发现

| ID | 级别 | 内容 |
|---|---|---|
| **F-31** | **M** | VSQ §3.3b：环距界是**绊线而非构造保证**。对条目自身 cflow 安全；对**存活引用不安全** —— 唯一防线是可被合法触发的环距 assert，且其「128 vs 64」论证推的是 credit 而非 allocated 窗口（占位符占条目 0 credit，窗口可逼近 128 > 64）。来源 A6 |
| **F-32** | **M** | VSQ §2 缺 cflow link head，而 ADR §3 / parent W12:67 / PSQ §2:66 **三方都把链表头归 VSQ**；`set_can_wb(tid, vsq_id)` 无头可遍历。（链表实际在 PSQ ⇒ 应改那句措辞。）来源 A6 |
| **F-33** | **M** | StoreSetCL §2:67 / §3.4 #1：`storeList[VSQSize]` **无 tid 维度**却要求 "same tid"，且 `mark_store_addr_ready` 载荷不带 tid；`MaxThreads=1` 下潜伏。来源 A6 |
| **F-34** | **M** | parent §3.1 #2 / §3.6：新派发向量 store 与 NSQ 队头 parked uop **争同一批 credit 且无优先级**（回压只在 NSQ **满**时停，非空不停）⇒ younger 持续到达可致队头饥饿。来源 A2 |
| **F-35** | **M** | parent W4a:79 与 W4b:80 **同时声称归属 site-3**（PSQ §3.9 延期 RAW fire）；W4a 未随 W4b 回填。来源 A2 |
| **F-36** | **M** | LQSupport §1.1a:41 vs §6:145：同一 H25 修补写成**两条不同不变量** —— 容量式（恒真、测试永不失败）vs 动态 `.free_entries` 式（真正的守恒式）。来源 A2 |
| **F-37** | **M** | Block §6.4 step 4：完成触发只有 "bitmap 满"，**零参与 uop（ADR §15 R2）无分支** ⇒ 端到端叙事会 hang。来源 A1 |
| **F-38** | **M** | Block §2.4 vs several: `ORBSize` 自相矛盾（§4.5）；且 scaled 配置 `ORBSize=4 < MaxFlowNum=16` 否证「吸收一个 uop 溢出」。来源 A1/A9 |
| **F-39** | **M** | Block §0:48 / §8:687 的 "VSQ-id frontiers" 行写 five，而 PSQ 用 four（并入 F-07），且引用 `PSQ §3.1a`（并入 F-09）。此外 Block §0 自称 family vocabulary ⇒ F-01 从这里辐射最广。来源 A1 |

### §6.G 模板与合规

| ID | 级别 | 内容 |
|---|---|---|
| **F-15** | **M** | 变更史违规约 64 处（15/15 文件全覆盖）；最恶劣：parent §7:250 整节按 wave 组织；RAW:22 变更史写进 §0 冻结裁决区；Block:581-684 机器 sweep 的 pass 条件含 "this pass"。来源 A10 |
| **F-17** | **M** | 7/12 个 walk 缺每拍上界/停止条件（§5.4）。来源 A10 |
| **F-18** | **M** | VectorLSQ 无 Timing 节且无 deviation note（§5.5）。来源 A10 |
| **F-40** | **M** | parent / LQSupport 声称 Self-contained 但 `cflow`/`ORB`/`VSQ id` 既无定义也无指向（§5.3）。来源 A10 |
| **F-41** | **m** | Block I9/I13/I14 共 3 条不变量不可判定；另 5 条缺可执行 Check。来源 A10 |

***

## 7. 需要架构师裁决的事项

以下既不是规格能自决的，也不是靠局部实现技巧就能绕过的 bug —— 它们需要 ADR 层的判断。

### 7.1 【方法论】首先建议审视的是修改方式本身，而不是这 17 条 B

上一轮的 Gate-2 fix pass 抓到 3 个缺陷，全部靠跨文件核对。
本轮把跨文件核对制度化后，又抓到同一形态的新缺陷 —— F-06 / F-08 / F-14，**外加 F-01（5 处状态互斥）和 F-07（4 vs 5 前沿）**。

**共同点完全一样：一条裁决被写进 ADR 后，没有任何机制保证它被传播到所有责任文件。**
按文件分波修订（block / L / P / S / V 五个 family）在结构上无法保证跨文件传播——它保证的只是「每个文件都被人读过一遍」。

> **建议（不在本报告范围内执行，供裁决）**：把「某条裁决落到某个规格文件」这件事的交付方式，从 per-file wave 改为 **per-ruling checklist** —— 每条裁决在 ADR 里自带「必须出现的文件清单」，修订则以 per-ruling checklist 交付，而非 per-file wave。这与 F-13（Q1–Q40 不可枚举）是同一个根：**ADR 目前没有一份 Machine-checkable 的责任矩阵。**

### 7.2 具体裁决队列

| # | 问题 | 为什么规格不能自决 | 相关 finding |
|---|---|---|---|
| **Q-1** | **`g-7` / `g-9` / `g-10` 的归档状态如何归一** —— 是全部改为 RULED + tombstone（推荐），还是保留一处 open 标记？ | 涉及本套规格是否允许以 supersession note 形式保留历史口径；且这三个 flag，机制其实已经在 spec 里了，只是 §8 没更新 | F-01, F-02 |
| **Q-2** | **`g-store-pc-carrier` 到底 CLOSED 还是 OPEN** —— RAW `nuke_out` 已载 `store_pc`（读法 A：已自足，可判闭）；但 StoreSetCL `storeList` 无 `pc`、`alloc_store` 收了 pc 却不存（读法 B：需补 `storeList.pc` 字段）。**两 agents 给出相反结论，我已复 grep 确认两种证据并存。** | 需确定载体形态 | F-06 |
| **Q-3** | **`ORBSize` 以 ADR §2.3（独立于 PSQSize）还是 §17（`PSQSize/4`）为准**？且「ORB 须容纳一个 uop 溢出」是**活性约束**还是**性能期望**（scaled `ORBSize=4 < MaxFlowNum=16` 下二者不可能同时真）？ | ADR 内部权级冲突 | F-38 |
| **Q-4** | **VSQ 占位符的 FREE/DEALLOC 触发方式** —— VSQ 内部真空释放 vs parent 补发 `uop_drained`？ | 需改动三个文件的职责划分 | F-03 |
| **Q-5** | **`vsq_id` 复用安全性** —— 半环背压 vs `sq_snap` generation tag？ | 需要在「新增背压约束」与「新增地址空间 generation」之间取舍 | F-31 |
| **Q-6** | **LRQ `scheduled` 是否改为「cflow 有 pass 在飞」**（由 `generation_alloc` 置位、s3 fate 清除）？ | 一次性修掉 F-04 的 3 条 B，但需同改两份文件 6 处 + 1 条测试断言翻转 | F-04 |
| **Q-7** | **MergeBuffer 无掩码参与判定** —— 生产者填全 1 vs `has_mask` 短路？ | 影响**所有向量 load 这条高频路径**的性能与装载正确性 | F-10a |
| **Q-8** | **MergeBuffer 完成仲裁落选者的承载方式** —— 保留 slot 重试 vs 独立完成队列？ | 需要新状态 | F-10b |
| **Q-9** | **每周期生成数 `k` 的上界** —— `FlowIssueRate=1` 是「每条流水线」，但每个标量实例都能发 vector cflow 且兄弟 uop 的 coalesce 无串行化 ⇒ `k > MaxFlowNum` 可能合法可达，与 LRQ §1.1「不可达+hard raise」矛盾。需 Block §2.3 / LQSupport §1.1 / LRQ §1.1 **三处同改**。 | 跨三份文件且不属任一方 Owner | A3 上报 |
| **Q-10** | **PSQ 未 STA 返还的 `nsLsElem` 数据源** —— `reserve_credits` 带 `(vsq_id, nsLsElem)` 对 vs 允许 PSQ 读 VSQ 既有 `entries[i].nsLsElem`？（**注意 ADR §15 R1 自身带同缺陷** ⇒ 需连 ADR 一起修） | 需改 ADR + 载荷 | F-21 |
| **Q-11** | **StoreUnit 跨行标量 translate 的 idx 方案** —— 加 line-index 派生位 vs 跨拍发请求？ | 影响 DTLB tag 语义 | F-19 |
| **Q-12** | **`write_addr` 的 `nsLsElem` 运输** —— `execute_vec_store` 加字段 vs 走 Q-5′ W18b？ | 影响 B-6 操作数集 | F-20 |
| **Q-13** | **NSQ 公平性** —— 是否加「NSQ 非空 ⇒ 新向量 store 派发 stall」守卫？ADR §6/§11 均未覆盖。 | 饥饿 vs 吞吐 | F-34 |
| **Q-14** | **VSQ cflow 链表头归属** —— 改 VSQ §2 增字段 vs 改 PSQ/parent 措辞？ | 三方互相勾稽，改任何一处都要连带另两处 | F-32 |
| **Q-15** | **Testbench 的 squash/redirect 注入归本文还是各子块自驱**？ | 目前 15 份中 0 出现，无人认领 | F-22 |
| **Q-16** | **W4a/W4b site-3 归属**？ | 两行同时声称 | F-35 |

***

## 8. 建议的修复顺序

不应同时修 —— 有些修补会连带改写被引用的锚点，顺序很重要：

1. **先修 ADR 0043 本身**（F-13/F-14/F-15）。在 ADR 不可枚举之前，任何后续的规格修订都是在对一个移动的靶子做校对。
   - 内联 Q 清单或声明 Q 编号无独立约束力
   - 执行 §14 G-6 要求的「Reword §13 R5」
   - 给 UnalignQueue 三处陈旧文本加 tombstone（规格已正确，**只改 ADR**）
   - 解决 G-n / g-n 大小写 ID 碰撞
2. **归一 flag 状态**（F-01/F-02）。纯文本修订，无机制风险，但它是口径不一致向外辐射的 #1 来源。**推荐方案：全部改为 tombstone + 指向机制已落地处。**
3. **修 17 条 B**（F-03 ~ F-12、F-19 ~ F-24）。建议按 F-04 → F-10 → F-03 → F-05 的顺序：LRQ `scheduled` 与 MergeBuffer 掩码/仲裁是**最可能被实现者碰到**的两处，且 Q-6/Q-7/Q-8 已在 §7.2 列队待裁。
4. **传播类修复**（F-07/F-08）。`nsLsElem=2` 与第五前沿都是必须同步到 3 份以上文件的——**建议这一步就改用 §7.1 的 per-ruling checklist 方式交付**，作为对该方法的试点。
5. **引用与锚点**（F-09/F-11/F-12）。建议在本项目「引章节不引行号」约定的基础上，加一条 CI 检查：抽取全部交叉引用并校验目标是否存在。
6. **合规与自包含**（F-15/F-17/F-18/F-40/F-41）。变更史清理面最大（64 处）但风险最低。

***

## 9. 附录

### 9.1 单元明细文件

全部位于 `src/cpu/pyo3/docs/reviews/_lsqv2_comprehensive_2026-10-07/`，均为 LF-only（`CRLF 0 / CR 0` 已校验）：

| 文件 | 行数 | 大小 | 内容 |
|---|---|---|---|
| `A0-adr-authority.md` | 602 | 84 KB | ADR 0043 权威性 / 自一致性 / 127 条原子裁决清单 + 18 条不可判定清单 |
| `A1-block.md` | 304 | 41 KB | `LSQv2_Block_Spec.md` |
| `A2-parent-support.md` | 373 | 45 KB | `LSQParentCL` + `LQSupport` |
| `A3-load-core.md` | 445 | 50 KB | `LoadUnit` + `LoadQueueReplay` |
| `A4-raw-rar.md` | 411 | 48 KB | `LoadQueueRAW` + `LoadQueueRAR`（含 `vsq_id` 出现点全清单） |
| `A5-psq-store.md` | 364 | 46 KB | `PhysicalStoreQueue` + `StoreUnit`（含 alloc/free 配对表） |
| `A6-vsq-storeset.md` | 380 | 47 KB | `VirtualStoreQueue` + `StoreSetCL`（含 LFST 键专项） |
| `A7-vector.md` | 351 | 41 KB | `VectorLSQ` + `MergeBuffer` + `VirtualLoadQueue` |
| `A8-testbench.md` | 524 | 45 KB | `TestbenchInjection`（含 TDD 支撑性矩阵 32 项） |
| `A9-setwide-coherence.md` | 360 | 40 KB | 跨文件符号 / 参数 / 引用 / 术语四专项 |
| `A10-selfcontainment.md` | 551 | 70 KB | 自包含 / 模板合规 / 卫生五检查 |

### 9.2 复现方式

```bash
wsl -e bash -lc "cd /home/cp/gem5 && git rev-parse HEAD"        # 应输出 eabc1d9e625a...
wsl -e bash -lc "cd /home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl && \
  for f in LSQv2_*.md; do printf '%s ' \"$f\"; python3 -c \"import sys; \
  b=open(sys.argv[1],'rb').read(); print('CRLF',b.count(b'\r\n'),'CR',b.count(b'\r'))\" \"$f\"; done"
```

### 9.3 本报告中由主 agent 亲自复核的证据

为避免把子单元的解读直接当作事实发布，以下 4 条已由主 agent 直接 grep 原文复核，**不依赖单元报告**：

- F-01 的 VSQ 互斥：VSQ §1.1:39 与 §8:269 原文已取回比对 ✓
- F-07 的 4 vs 5：Block §0:48（five）与 PSQ §3.8:203（four）原文已取回比对 ✓
- F-09 的 `PSQ §3.1a`：`grep -o` 精确计数 2，PSQ 章节仅 §3.0–§3.9 ✓
- F-06 的 `g-store-pc-carrier`：两个方向的证据（StoreSetCL storeList 无 pc / RAW nuke_out 已载 store_pc）均已取得，**故本报告将该条标为「有争议」而非断言** ✓

### 9.4 与同日另一份评审的关系

在本次工作进行期间，同一仓库里出现了另一份同日评审
（`review_2026-10-07-lsqv2-spec-set-full-review.md`，生成时间 09:05，自称 generation five，
采用六 panel + 主 agent 一手复核，同为基线 `eabc1d9e62`）。它**不是**本报告的组成部分，
两者是**相互独立的检查工具**。为免读者误以为两报告重复或互斥，这里显式给出交叉对照。

**一、相互印证（两条独立路径得出同一结论，可信度显著上升）**

| 本报告 | 对方 | 事项 |
|---|---|---|
| F-06 | F1-2 | `g-store-pc-carrier` 不可落地（`storeList` 无 `pc`） |
| F-20 | F1-1 | cflow 计算所需的 uop 形态（`nsLsElem` 等）无声明载体 |
| F-01 | Verdict 段 | 「ZERO OPEN FLAGS」在 HEAD 上不成立；`g-7`/`g-9`/`g-10` tombstone 两调，ADR:128 仍留 G-6  struck 句 |
| F-09 | 同样发现 | `PSQ §3.1a` 悬空引用 |
| F-08 | 多处 | `nsLsElem` 传播不全，且部分落地点可被具名指认 |

**二、本报告独有覆盖（对方未涉及）**

- **F-05** RAW `whole_line` 极性与 LQSupport 反向（对方全文 `whole_line` 出现 0 次）
- **F-04** LRQ `scheduled` 不代表「有 pass 在飞」（对方全文 `scheduled` 出现 0 次）
- **F-10a** MergeBuffer `has_mask` 零消费者、无掩码参与不可判定（对方 `has_mask` 出现 0 次）
- **F-38** `ORBSize` 在 ADR §2.3 与 §17 之间的权级冲突（对方 `ORBSize` 出现 0 次）
- **§5 整节**：模板合规、变更史污染（约 64 处）、7/12 个 walk 缺每拍上界、VectorLSQ 无 Timing 节、自包含性缺失
- **§6.E 整节**：Testbench 对 32 个 §6 TDD 场景的支撑性矩阵（可构造 11 / 仅可观测 7 / 不可构造 14）
- **A9 专项**：跨文件符号 / 参数 / 引用的全量表核对（含约 32 处违反「引章节不引行号」的引用）

**三、建议**

两份评审应**合并取材而非择一**。对方在「单点机制的物理 wiring」（如 F1-1 的 G-11 释放边与
载荷 accept 的关系）上挖掘更深；本报告在「集合层面的横向一致性与合规性」上覆盖面更广。
若要发起 Phase 2：以本报告 §7 的裁决队列为主干，并把对方的 F1-1 机理分析并入 Q-10 / Q-12
的背景材料。

***

*本报告由 Phase 1 综合产出。所有 finding 均未修改任何规格文件；如需进入 Phase 2 实施，请先走 §7 的裁决队列，并按 §8 的顺序执行。*
