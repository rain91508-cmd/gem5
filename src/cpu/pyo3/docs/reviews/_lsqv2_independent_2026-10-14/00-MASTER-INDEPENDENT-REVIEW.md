# LSQv2 规格集 — 独立综合评审报告（Independent Master Review）

- **评审对象**：`src/cpu/pyo3/docs/block_spec_cl/` 下的 15 份 `LSQv2_*.md` 规格（Block / LSQParentCL / StoreUnit / PhysicalStoreQueue / VirtualStoreQueue / LoadUnit / VirtualLoadQueue / LoadQueueRAR / LoadQueueRAW / LoadQueueReplay / MergeBuffer / VectorLSQ / StoreSetCL / LQSupport / TestbenchInjection）。
- **权威来源**：ADR 0043（§1–§20，含 §12–§20 的 grill 裁决 R1–R5、G-1…G-49、M1–M6、g-1…g-cc-split）+ 关联 ADR：0042（seqnum 禁用）、0035（LFST 反转）、0033（集成）、0020/0021/0027/0029/0034/0016（跨切面裁决）+ 计划集（plan-set）cards 2/15 及 GAP-3…GAP-11。
- **方法**：逐裁决核对（per-ruling checklist）。每条裁决的 `Homes:`（取自 A1–A8 目录，作为**下界**）→ 对存活（未删除）正文做 grep → 读取所在行/段 → 判定 PRESENT-AND-CORRECT（P+C）/ PRESENT-BUT-WRONG-ROW / PRESENT-BUT-STALE / PARTIAL / ABSENT。
- **独立性（independence）**：本评审**未读取** `docs/reviews/**` 下任何既有评审/审计报告（除本评审自身的 A1–A8 / B1–B6 / C1–C2 产出）。未运行任何既有 `status.md` 或 `tools/diag/*_census.py` 之外的历史产物。所有结论由本次独立重读推导。
- **日期**：2026-10-15（续 2026-10-14 启动的单元评审）。

---

## 1. 执行摘要（Executive Summary）

**总体结论：机制内核已忠实落地，但存在 4 个 MAJOR 级「权威/接缝」缺口，以及一批文档化/溯源性/拼写漂移级的 MINOR/NIT。无 BLOCKER——没有任何行为性错误。**

| 维度 | 回答 | 证据 |
|---|---|---|
| **Q1：ADR 0043 及相关计划的全部设计变更是否忠实更新进规格？** | **是（内核）**，但 4 处接缝/权威级落地不完整（见 MAJOR 清单） | 废弃的 pre-§20 模型（per-flow PSQ 槽、marker bundle、born-vec_inactive、`paddr2`/`memory_type2`、UnalignQueue、per-uop `uops[]` 记录、整段原子保留）在 15 份文件中**零功能性残留**——所有存活文本均为删除线或显式「禁止复引入」；100% 的 ADR §1–§20 裁决在规格集中有映射 home |
| **Q2：更新后的规格是否一致、清晰、自包含、逻辑自洽？** | **基本一致**；跨文件接缝全部对齐，但存在 4 个 MAJOR 接缝缺口 + 若干 MINOR 拼写漂移 | C1：抽样的 14 条 W-row 全部 AGREE；别名规则每处仅声明一次；flow/cflow 词汇单源；cflow→element map 单一生产者；credit 单一归属；ORB swap 单一归属 |
| **Q3：是否存在重复规格或冗余功能（或应合并的近似规格）？** | **无功能性冗余块**；真正的问题是 ADR 派生样板（boilerplate）的规范性重复——可维护性/漂移风险，**非正确性缺陷** | C2：VLQ/VSQ、LRQ/PSQ-ORB、RAR/RAW、StoreSetCL/RAW 均为不同机制；重复集中于 RAR↔RAW 的 gate-application 同文拷贝 |

**严重度总计：0 BLOCKER · 4 MAJOR · 21 MINOR · 13 NIT（共 38 条发现）。**

> 修正日志：本评审在撰写中发现并**撤销**了 B2 单元报告中的一处误报（原 B2-F1「PSQ:99 ORBSize 矛盾」）。经直接重读 PSQ:99，该行在同一句话中同时给出两个 tier（`PSQSize/4` 基础值 + G-46 `PSQSize/2=8` 最小配置覆盖），自洽无矛盾。B2 单元报告已就地更正（F1 标记 WITHDRAWN，计数由 5 MINOR 降为 4 MINOR）。见 §6。

---

## 2. 评审范围与方法

### 2.1 评审单元（16 份子报告，均在 `_lsqv2_independent_2026-10-14/`）
- **权威目录（A1–A8）**：从 ADR 0043 与计划集逐条抽取裁决及其 `Homes:`，作为下游保真度核对的「事实库」。A1–A4 覆盖 ADR §1–§20 的 R/G/M/g 裁决；A5–A7 覆盖计划集 mandate；A8 覆盖跨切面 ADR（0042/0035/0033/0020/0021/0027/0029/0034/0016）。
- **保真度单元（B1–B6）**：B1 cflow 模型、B2 PSQ/ORB/NSQ/VSQ、B3 加载侧、B4 向量提交/汇流/MergeBuffer、B5 访存序/squash/StoreSet、B6 参数/数值/父路由/Testbench。
- **一致性与冗余（C1–C2）**：C1 跨文件接缝一致性；C2 重复与冗余。

### 2.2 严重度定义
- **BLOCKER**：规格将使实现者构建错误机制，且无法从其他 home 纠正。
- **MAJOR**：裁决的第三个 `must:` home 缺失、接缝未接线、或权威链路（ADR 级）未记录重定位——实现者能靠推断补齐，但存在权威/溯源性缺口。
- **MINOR**：正确性的**论述/拼写/归属**有缺陷，或 `should:` home 漏载；行为正确。
- **NIT**：排版/可读性/工具未覆盖的微小项。

---

## 3. Q1 — ADR 0043 及关联计划变更的忠实传播

**判定：忠实。机制内核 100% 落地，废弃模型 0% 功能性残留。**

逐权威领域的传播状态（源自 B1–B6 的 P+C 判定）：

| 权威领域 | 代表裁决 | 传播状态 |
|---|---|---|
| cflow 模型（指令→LMUL uop→flow→cflow；bank=VLENB） | §1 R1–R5、§20 M4/M5/M6、G-13 | **P+C**（B1：8/8 裁决 P+C，仅 3 处 MINOR 漏载） |
| PSQ/ORB/NSQ/VSQ 存储结构 | §2、§2a Q5、§3、§5、§6、§12 R1/R2、§13 R5、§20 G-1…G-3/G-18/G-21…G-26/G-31/G-46 | **P+C 24 / P-S 0 / PART 2**（B2；P-S 已随 F1 撤销更正为 P+C） |
| 加载侧（VLQ/LRQ/RAR/RAW/转发） | §4、§6a、§12 R3、§14 G-1/G-4、§20 G-10/G-11/G-14/G-16/G-20/G-30/G-33/G-34/G-36/G-37/G-41/G-44/G-48/G-49 | **P+C 主体**（B3：仅 4 MINOR + 3 NIT，均为拼写/归属） |
| 向量提交/汇流/MergeBuffer | §8 D-1=B/R1–R3、§11 SG-6、§20 G-12/G-15/G-17/G-32/G-35/G-43/G-45、`has_mask`/`elem_to_cflow` | **P+C 主体 + 2 MAJOR**（B4：见 §4） |
| 访存序/squash/StoreSet | §9–§11、§20 G-38–G-44、V2-F3/F4、ADR 0035/0042 | **P+C 主体 + 1 MAJOR**（B5：见 §4） |
| 参数/数值/父路由/Testbench | §2/§7a/§20 G-46/G-17/G-19/G-22/G-39、GAP-3…GAP-11 | **数值全部自洽**；仅 2 MINOR + 1 NIT（B6） |

**废弃模型残留扫描（B1 §2.2，全 15 文件）**：`UnalignQueue`/`uq`/`paddr2`/`memory_type2`/`numLsElem`/`born-vec_inactive`/`marker bundle`/`per-flow PSQ slot` 的**活体（未删除）**文本计数为 **0**。唯一例外是 `Block:19` 的「旧 per-flow 分配模型」以未删除线的指令性 bullet 存在（仅尾部 `[SUPERSEDED ...]` 标记）——属 B1-F3（MINOR）。

**seqnum 禁用（ADR 0042）独立复跑（B5 跨切面检查）**：15 文件中所有活体 `seqnum` 出现均为（a）禁用陈述、（b）诊断/透传端口字段（`youngest_seqnum`、MergeBuffer `alloc_slot` 载体、g-V8）、或（c）消费者侧 `sq_idx`/`vsq_id` 别名名。**无活体功能性 seqnum 比较或排序键残留**——ADR 0042 满足。

---

## 4. 四个 MAJOR 发现（详细）

### MAJOR-1（B5-1）— ADR 0035 §3「LFST 在地址翻译时清除」的重定位未记录
- **事实**：ADR 0035（Status: Accepted）Decision 3 强制「LFST 在 store 地址翻译时清除」，即不变量 `LFST valid ⟺ store 已 dispatch 但尚未翻译`，在 `set_phys_addr`/`fsm='translated'` 处清除（`0035-lfst-reverse-0024-d5.md:54-55`）。
- **缺口**：LSQv2 `StoreSetCL` 仅在 squash（§3.4 #2）与 `free_store`（§3.4 #5）处清除 LFST，**从不**在翻译时清除；`mark_store_addr_ready`（在 `write_addr`/STA 触发）显式**不**触碰 LFST（`StoreSetCL:115`）。规格仅引用「ADR 0035 addendum」（即 V2-F3 的 `clear_lfst` 无条件化），**未显式声明对 ADR 0035 §3 清除点的 supersession**。
- **后果**：按 ADR-supersession 铁律 ADR 0043 隐式胜出，新行为**保守正确**（LFST 有效期更长 ⇒ load 等待更久 ⇒ 安全），但读者无法从规格得知 ADR 0035 §3 的清除点被**刻意迁移**。属权威性/溯源性缺口，非行为错误。
- **修复**：在 `StoreSetCL §3.4`（或 §0）加一句——ADR 0043 的 cflow 模型将 LFST 清除从「翻译时」迁至「squash/free-store 时」，supersede ADR 0035 §3 清除点，同时保留 ADR 0035 的 dispatch-populate 点。

### MAJOR-2（B4-MAJOR-1）— G-35 的 `dst_initialised` 标志有 clear 但**无 setter（跨块边未接线）**
- **事实**：`VLQ:65` 声明 `entries[i].dst_initialised`，其 clear 在 `enq_alloc`（§3.1 #2），并声明其 set 归属 MergeBuffer 的「首次到达初始化」。
- **缺口**：15 份规格中**没有任何端口/W-row/导出**承载该 set。父级 W5 行（`ParentCL:59`）是 `mark_committed(tid, marks: [(lq_idx, rob_idx)])`——在**完成**时触发，而非首次到达。VLQ §8 已诚实记录：「携带该 set 的 MB→ledger 端口/W-row **尚不存在**（MB 当前的 W5 边是 per-uop `mark_committed`，完成触发，非首次到达）」。MergeBuffer §8 自称「无 `[g-*]` 标志开放、无开放项」，故 MB 也未承认承载 `dst_initialised` 的 set。
- **后果**：该标志「已规格但未接线」——实现者无端口可 set 它。属 G-35 的第三个 `must:` home 缺失。
- **修复**：在 MergeBuffer 的首次到达写入处新增 MB→VLQ 的 W-row（或显式裁定该标志由 MergeBuffer 首次到达写入承载，并命名该 W-row）。

### MAJOR-3（B4-MAJOR-2）— `StoreUnit:16`/`:54` 以**已删除的** per-uop `uops[]` 记录及其已删除生命周期作为活体规范性依据
- **事实**：两行均以 ADR §20 M4（uop SHAPE 随 `execute_vec_store` 端口携带）为由，引用「VectorLSQ `uops[]` 记录在**本次 accept 即释放**（ADR §14 G-11）——故 shape 不仅被『读取』，更被『带入』该端口」。
- **缺口**：§20 拆分（RC-A2-33）后**已无 per-uop `uops[]` 记录**；存活的 `ls_insts[rob_idx]` 在**指令最后一个** uop 的 accept 处释放。因此对所有非末尾兄弟 uop，该论述前提不成立。全集中其余 34 处 `uops[` 出现均位于删除线/墓碑式中；唯独 `StoreUnit:16`/`:54` 以**活体**依据使用已删除名与已删除生命周期。
- **后果**：M4 结论（shape 随端口携带）本身正确，但**论述前提为假**，且该论述经引用复现于 `Block:559`/`:627`/`:629`/`:749`。属规范性行文的**正确性缺陷**（非行为）。
- **修复**：将 `StoreUnit:16`/`:54` 重指向 §20 重界定（在指令最后一个 `execute_vec_store` accept 处释放），与 `LoadUnit:108` 的同行重界定一致。

### MAJOR-4（C2-1）— RAR 与 RAW 各持一份近乎逐字的 ADR §13 R5 / §12 R1 gate-application 同文拷贝
- **事实**：`RAR:129↔RAW:129`（sim 1.000）、`RAR:44↔RAW:46`（0.971）、`RAR:29↔RAW:31`（0.902）均为 ADR §13 R5 / §12 R1 的 gate-application 表/谓词叙事的**同文复制**。
- **性质**：属 LEGITIMATE-PARALLEL（同一裁决、两种机制），但构成**具体漂移风险**——若 ADR 0043 的 gate 措辞变更，两份拷贝须手工同步，无机制强制。
- **当前状态**：三对当前逐字节相似，无隐藏 per-queue 分歧（两者均正确 key 于 `visibility_frontier` 并对 `sq_snap` 重 key 为 VSQ id）。
- **修复**：抽取一份共享「§13 R5 / §12 R1 gate-application」附录（或共享 §0 谓词块），RAR/RAW 各仅陈述其**机制专属 delta**（RAR：older-load-complete 释放；RAW：violation nuke）。

---

## 5. Q2 — 一致性 / 清晰 / 自包含 / 逻辑自洽

### 5.1 跨文件接缝一致性（C1）— **一致**
- 抽样 14 条 W-row（W2a/W3/W5/W6b/W8/W9/W10/W13/W15/W17/W18/W19/W20/8+8b）**全部 AGREE**：父级 §1.2b 边索引与子级 §1.1 端口表的载荷字段一致。
- **无死接口面**：每个子级 CalleeIfcCL 方法均追溯到某 W-row 或父级内部调用。
- **无缺失生产者**：唯一不对称（Block §6.6 `squashed_num` vs StoreSetCL §1.1 `squashed_sq_idx`）是**命名**接缝，载荷相同（VSQ-id 冲刷边界），属 C1-1（MINOR）。
- **别名规则每处仅声明一次**：`sq_phys_idx ≡ vsq_id`、`ss_dep.sq_idx`/`producer_sq_idx` 保留 LoadUnit 侧消费名、不存在 `st_addr_ready_vec` 等均有单点声明。**无未声明命名分歧**。

### 5.2 词汇与生产者单源（B1 §2、B2 §2.2–§2.5）
- **flow vs cflow 词汇**：单源（`Block:32-33` 为规范定义），全 15 文件 `flow` 仅用于静态义、`cflow` 仅用于运行时义，**零误用**。
- **cflow→element map 生产者**：**唯一**（StoreUnit §3.1a，ADR §16 `g-15`）；VectorLSQ 显式非生产者。
- **credit 单一归属**（ADR §12 R2）：仅 PSQ 的 `free_credits` 拥有并变更；父级仅组合读；`state_psq_credits`（旧）仅存于删除线。干净。
- **ORB swap 单一归属**：仅 `PSQ §3.6`（STANDING + ATOMIC 交换 + 九站点读者守卫 + 证明）；Block/LQSupport 均显式 defer。
- **NSQ 提升单一归属**：仅 `Parent §3.6`；3 个重述 + 1 处活体拼写漂移（B2-F4，MINOR）。

### 5.3 自包含性
- 每份子规格以「Parent spec / Wiring parent / Consumes / Behavioral reference / ADRs carried」头部自描述依赖，多数裁决可单文件闭环。跨文件裁决（如 G-35、R5）有明确所有者 home + 引用 home，符合「spec-first / 自包含」纪律。
- 例外：C1-1 的命名接缝与若干 `should:` home 漏载（B3/B4 的 MINOR）削弱了「完全自包含」——需到他文件补全上下文。

---

## 6. 修正日志（Correction Log）

| 项 | 原结论 | 复核结论 | 处置 |
|---|---|---|---|
| **B2-F1**（原 MINOR：「PSQ:99 ORBSize『16 parity / 4 scaled』与 §0/§8 的 8 矛盾」） | 误报：据部分读取判定 PSQ:99 仅给基础值，与最小配置 8 矛盾 | **撤销**：直接重读 PSQ:99，该行在同一句中给出两 tier——「`ORBSize = PSQSize/4` … 16 parity / 4 scaled — … 最小配置覆盖 `ORBSize = PSQSize/2` = 8（ADR §20 G-46 … parity/scaled 保留 `PSQSize/4`）」；PSQ §0(:27) 与 §8(:381) 独立确认 16-parity / 8-minimal 拆分。自洽无矛盾 | B2 单元报告就地更正：F1 标 WITHDRAWN，row #5 由 P-S 改 P+C，计数 5→4 MINOR，row-level defect 1→0 |

> 说明：本评审的 MINOR/NIT 总计已按 B2-F1 撤销后重算（见 §7）。

---

## 7. 汇总的严重度分级发现（Consolidated Findings）

**总计：0 BLOCKER · 4 MAJOR · 21 MINOR · 13 NIT。**

### 7.1 MAJOR（4）——见 §4 详述
| ID | 单元 | 裁决/位置 | 一句话 |
|---|---|---|---|
| M-1 | B5-1 | ADR 0035 §3 / `StoreSetCL §3.4` | LFST「翻译时清除」重定位未记录（行为保守正确，权威缺口） |
| M-2 | B4-MAJOR-1 | G-35 / `VLQ:65`+`ParentCL:59` | `dst_initialised` 有 clear 无 setter，跨块 W-row 未接线 |
| M-3 | B4-MAJOR-2 | §20 M4 / `StoreUnit:16`/`:54` | 以已删除的 `uops[]` 记录及其生命周期作活体规范性依据 |
| M-4 | C2-1 | §13 R5 / §12 R1 / `RAR↔RAW` | RAR/RAW 近逐字 gate-application 同文拷贝（漂移风险） |

### 7.2 MINOR（21）——索引（详细见各单元报告）
| 单元 | 发现 ID | 位置 | 主题 |
|---|---|---|---|
| B1 | F-1 | `VectorLSQ`（全文件 0 命中） | §15 R4（UQ 删除/两 cflow）在 VectorLSQ 无 home |
| B1 | F-2 | `VectorLSQ:114,169` | 载 bank-conflict 拆分但未载 `banks=VLENB` 几何 |
| B1 | F-3 | `Block:19` | 旧 per-flow 分配模型**未删除线**存活（仅尾部 `[SUPERSEDED]` 标记） |
| B2 | F-2 | `RAW:19-21,65,102` | RAW 0 处 `sta_done`，遗漏 §20 M1 合取项 |
| B2 | F-3 | `LQSupport:43,153,168` | 容量式 `credits ≤ …` 在 C20 后无归属（孤儿不变量） |
| B2 | F-4 | `Block:52` vs `ParentCL:198` | NSQ 失速否定第三析取项的操作数拼写漂移 |
| B2 | F-5 | `LoadQueueReplay`（全文件） | LRQ 未陈述 masked-off flow 不分配 |
| B3 | G-38 | `VLQ:36` | squash 端口 `include` vs `include_inst` 令牌分歧 |
| B3 | I16 | `ParentCL:57` | W3 仅命名 RAW 查询 P1 站点，未声明九站点守卫 |
| B3 | G-33 | `MergeBuffer:67` | `must` home 零 `LQIdW` 令牌（Gate 4 grep 无命中） |
| B3 | G-44 | `MergeBuffer:99` | 未陈述 head-authorization / NC-at-ROB-head |
| B4 | M-3 | `LoadUnit:119,267` | G-43 写路径仍称「值相同重写」，未注值等式移至 TEST 层 |
| B4 | M-4 | `VSQ`（0 命中） | VSQ 未陈述 STD-before-STA / ORB-park 生命周期 |
| B4 | M-5 | LoadUnit/StoreUnit/VLQ（0 命中） | vstart 三态未传播到三个 `should:` home |
| B4 | M-6 | `ParentCL`（无行） | Parent 未声明 D-1=B「一条向量指令一个 ROB 项」 |
| B5 | M-2 | `VSQ:37`/`ParentCL:155` | seqnum「权威键」措辞含糊（功能键实为 `rob_idx`） |
| B6 | B6-1 | `lqRecoverStall` | 未钉值（VSQ recover-stall 已钉 4，GAP-11） |
| B6 | B6-2 | `PSQ:27` | ORBSize 子句可读性（两 tier 同句，建议加粗覆盖半句） |
| C1 | C1-1 | `Block §6.6` vs `StoreSetCL §1.1` | PAR-23 命名接缝 `squashed_num`/`squashed_sq_idx`（载荷同） |
| C2 | C2-2 | `LQSupport:128` | 重述 RAR/RAW 行（0.514 相似），成第二来源 |
| C2 | C2-3 | `Block:418`/`ParentCL:64` | Block/子块接口级重叠无工具化校验 |

### 7.3 NIT（13）——索引
| 单元 | 发现 ID | 主题 |
|---|---|---|
| B1 | F-4 | G-13 的 StoreUnit 文本在 §3.1a 而非目录所命 §3.2 |
| B1 | F-5 | StoreSetCL 仅载 §15 R4 信用后果，非 cflow 形式 |
| B2 | N-1 | `VSQ:30` `VsIdxW` 局部宽度定义，违反 Block §2 单宽度 home |
| B2 | N-2 | `TestbenchInjection:115` 四 mutator 误归 M2（实为 §12 R2） |
| B2 | N-3 | `StoreUnit` 全文件 0 `psLsElem_latched`（PSQ 内部，无机制缺失） |
| B3 | N-1 | `Block:649` G-4 残存 carve-out 指向 LRQ §3.5，但 LRQ 为 uop 粒度 |
| B3 | N-2 | `LQSupport:128`/`RAR:129`/`RAW:129` FL-2 行三重复制 |
| B3 | N-3 | `RAR:29/RAW:31`、`RAR:44/RAW:46` 复制行仅内部指针不同（合并会错指） |
| B4 | N-7 | 拒绝本身未记录（无「unsound」/「REJECTED」残留） |
| B5 | N-3 | `seqnum` 仍现于冻结 `commit_loads`/`commit_stores` 端口签名（诊断，无释放效应） |
| B6 | B6-3 | 若干 ADR 留开放宽度（NumLsElem/端口数/RollbackGroupSize/MB 槽数）参数化无默认 |
| C1 | C1-2 | 未穷举重跑全 W-row 载荷 diff（采样全 AGREE，建议后续 `wrow_census`） |
| C2 | C2-4 | `StoreSetCL` 文件内 1.000 同文对（`:203↔:226`），应单源化 |

---

## 8. 整改队列（Remediation Queue，按优先级）

| 优先级 | 动作 | 关联发现 | 建议落点 |
|---|---|---|---|
| **P0（MAJOR）** | 记录 LFST 清除点从「翻译时」迁至「squash/free-store 时」 | M-1 | `StoreSetCL §3.4`/`§0` |
| **P0（MAJOR）** | 为 G-35 `dst_initialised` 新增 MB→VLQ 首次到达 set 端口/W-row | M-2 | `MergeBuffer §3.1 #2` + `ParentCL §1.2b` |
| **P0（MAJOR）** | 将 `StoreUnit:16`/`:54` 重指向 §20 重界定（指令末 uop accept 释放） | M-3 | `StoreUnit §0`/`§1.1` |
| **P0（MAJOR）** | 抽取共享 gate-application 附录，RAR/RAW 各留机制 delta | M-4 | 新增 `§0-common` 或 `LQSupport §3-bis` |
| **P1（MINOR）** | `Block:19` 旧模型改为删除线或移除 | B1-F3 | `Block §0` |
| **P1（MINOR）** | RAW 补 `sta_done` 合取项（或显式标注 pre-M1 已弃） | B2-F2 | `RAW §0`/`§3` |
| **P1（MINOR）** | 修复 LQSupport 容量式孤儿不变量归属 | B2-F3 | `LQSupport §1.1a`/`§8` |
| **P1（MINOR）** | 统一 NSQ 失速否定操作数拼写 | B2-F4 | `Block §0`/`Parent §3.6` |
| **P1（MINOR）** | 联合重命名 PAR-23 `squashed_num`→`squashed_sq_idx` | C1-1 | `Block §6.6` + `StoreSetCL §1.1` |
| **P2（其余 MINOR/NIT）** | 见 §7.2/§7.3 各单元报告，批量文案/拼写/可读性修复 | 全部 | 各对应文件 |

---

## 9. 子报告索引（Per-unit Index）

| 文件 | 范围 | 关键结论 |
|---|---|---|
| `A1-ruling-catalog-adr-s1-s15.md` | ADR §1–§15 裁决 + `Homes:` | 权威事实库 |
| `A2-ruling-catalog-adr-s16-s20a.md` | ADR §16–§20a grill | 权威事实库 |
| `A3-ruling-catalog-adr-s20-G1-G26.md` | §20 G-1…G-26 | 权威事实库 |
| `A4-ruling-catalog-adr-s20-G27-G49.md` | §20 G-27…G-49 | 权威事实库 |
| `A5-mandate-catalog-plan-set-spec-set.md` | 计划集 spec-set mandate | 权威事实库 |
| `A6-mandate-catalog-refinement-and-resync.md` | refinement/resync mandate | 权威事实库 |
| `A7-mandate-catalog-plan-set-lsq-v2.md` | 计划集 lsq-v2 mandate | 权威事实库 |
| `A8-cross-cutting-adr-catalog.md` | 跨切面 ADR（0042/0035/0033/…） | 权威事实库 |
| `B1-fidelity-cflow-model.md` | cflow 模型保真度 | 8/8 P+C；3 MINOR + 2 NIT |
| `B2-fidelity-psq-orb-nsq-vsq.md` | PSQ/ORB/NSQ/VSQ 保真度 | 24 P+C；**4 MINOR + 3 NIT**（F1 已撤销） |
| `B3-fidelity-load-side.md` | 加载侧保真度 | 0 BLOCKER/0 MAJOR；4 MINOR + 3 NIT |
| `B4-fidelity-vector-commit.md` | 向量提交/汇流/MergeBuffer | **2 MAJOR** + 4 MINOR + 1 NIT |
| `B5-fidelity-ordering-squash.md` | 访存序/squash/StoreSet | **1 MAJOR** + 1 MINOR + 1 NIT |
| `B6-fidelity-params-numerics-parent.md` | 参数/数值/父路由/Testbench | 数值全自洽；2 MINOR + 1 NIT |
| `C1-cross-file-seam-consistency.md` | 跨文件接缝一致性 | 抽样全 AGREE；1 MINOR + 1 NIT |
| `C2-duplication-and-redundancy.md` | 重复与冗余 | **1 MAJOR** + 2 MINOR + 1 NIT |

---

## 10. 总体裁定（Overall Verdict）

1. **ADR 0043 及关联计划的设计变更已忠实更新进 LSQv2 规格集**——废弃 pre-§20 模型零功能性残留，现行 cflow + free-list PSQ + ORB + NSQ + VSQ + 可见性前沿模型机制内核一致落地。
2. **规格基本自洽、清晰、自包含**：跨文件接缝对齐，别名/词汇/生产者/credit/ORB swap/NSQ 提升均单源；无逻辑矛盾。
3. **不存在功能性冗余块**；真正的可维护性问题来自 ADR 派生样板的规范性重复（RAR↔RAW gate-application 同文拷贝），已构成漂移风险——**建议按 §8 P0 抽取共享附录**。
4. **4 个 MAJOR 均为权威/接缝/溯源性缺口，非行为错误**，且均可在规格层以一次性编辑关闭（§8 P0 队列）。完成 P0 四项后，规格集可达到「零开放裁决（ZERO OPEN FLAGS）」的可交付状态。
5. **独立性声明**：本评审未读取任何既有 `docs/reviews/**` 评审/审计报告（除本评审自身 A1–A8/B1–B6/C1–C2 产出），所有判定由本次独立重读推导。

---

*— 独立综合评审结束（2026-10-15）*
