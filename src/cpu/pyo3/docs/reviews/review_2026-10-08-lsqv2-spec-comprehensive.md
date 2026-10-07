# LSQv2 规格集综合评审（2026-10-08）— ADR 0043 与计划落地保真度、一致性、清晰度、自包含、逻辑自洽

- **基线**：git HEAD `27a31556db`（工作区干净），评审对象为**已交付状态**，非历史。
- **日期**：2026-10-08（相对 2026-10-07 综合评审的再评审；中间仓库经历了 Pass-1→Pass-5、九项 grill 裁决、round-3 验证共 6 个提交）。
- **方法**：沿用 `pyo3-debug` 的 Phase-1 只读编排 —— 主 agent 只综合，派发 **11 个并行只读分析单元**（A0 权威层 + A1–A5 按裁决跨文件保真 + A6–A8 按文件质量 + A9 跨文件一致性 + A10 卫生），详见 §9。每个单元写独立明细到 `reviews/_lsqv2_comprehensive_2026-10-08/`。
- **口径**：采用 ADR §20 收尾流程裁决规定的两道机械闸门 —— (i) 按**语义状态**而非被划掉的标识符拼写做"已关闭却仍显式 OPEN"普查；(ii) W-row / 端口接缝矩阵（生产者↔消费者：行存在、载荷字段名/次序/宽度一致）。
- **范围声明**：本评审是**文档评审**，未运行 gem5/pymtl3 测试，未读 `pymtl3/` 实现与测试代码；"保真"指规格文本之间的相互一致以及与 ADR 0043 的相互一致，不证明实现正确。
- **语料规模**：15 份 `block_spec_cl/LSQv2_*.md`，4238 行 / 1.58 MB；ADR 0043（281 行，§1–§20）+ 4 份相关 plan-set。

---

## 1. 结论摘要（Verdict）

**机制内核已忠实落地**：本轮再评审确认，旧作废模型（per-flow PSQ 槽、marker bundle、born-`vec_inactive`、槽内 `paddr2`/`cross`、LRQ==VLQ、`st_data_ready_vec`、整块 splice、F-59/F-60/F-61/F-62 修法、seqnum 作功能键）在 15 份规格中**功能性残留 = 0**；CRLF/CR/缩进、seqnum 功能键、ADR §20 全部裁决的命名 home 落地、UnalignQueue 现场命中、live-open-flag 普查等"正向指标"全部通过（§7）。

**但"完整 / 一致 / 自包含 / 逻辑自洽"仍不成立**，本轮去重后：**B = 6（其中 1 项属权威层）、M ≈ 28、m ≈ 60**。缺陷分布相对 2026-10-07 显著收敛，但**根因同形**：(a) 一条裁决未能传播到它的全部 home（尤其 §20 M5 的 store-side `is_frag1` 行索引角色漏到 PSQ 的出域行）；(b) ADR 自身/历史 plan-set 的陈旧陈述未在该被划掉处同步（§13 R5、§15 R1、plan-set 的 UnalignQueue 句）；(c) 已删除字段/名称仍在少数位置残留（Block 的 `has_mask`、StoreUnit 的 `write_addr` 缺 `tid`）；(d) 卫生层——废止标记（tombstone）与"grep=0/verified"佐证成册，淹没规范合约。

---

## 2. 阻塞级发现（B）— 必须裁决/修订后才能称"一致"

> 每条给出：证据 file:line（已亲核或单元 verified）、冲突的权威、建议修订 home。

### B-1　store-side `is_frag1` 仍是"恒为 0"，与 §20 M5 直接矛盾（功能可错）
- **证据**：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:29` — "the store drain always presents `is_frag1 = 0`, ADR §15 R4"。
- **权威**：ADR §20 M5 明确**修正**了 `g-frag1` 的 store-side 角色——从"class discriminator, always 0"改为"**line index**（低线=0，高线=1）"，并称"与 load-side 对称，非 repurposing hack"。`TestbenchInjection:83` 已据此把跨线标量 store 的两个 cflow 描述为由 `is_frag1` 行索引区分（`ADR §20 M5, §4 #7`）。`status.md:28` 也记录 "M5 the dead `is_frag1` bit as the cross-line line index"。
- **后果**：PSQ:29 仍令 store 出域报 `is_frag1=0`，则跨线 store 的低线/高线两个 cflow 在 `dcache_store_pa_req` 上**标签完全相同** → PA 路由错位 / 静默数据损坏。
- **交叉确认**：A3-B1、A4-B1、A8-M1 三单元独立命中。
- **修订 home**：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:29`（以及该页 W10/W11 的 store 出域行），把"always 0"改为"= 行索引（低 0 / 高 1）"，并改引 §20 M5 而非 §15 R4。

### B-2　PSQ:86 一行内自相矛盾：既说 ORB 尺寸"与 PSQSize 无关"又给公式 `ORBSize = PSQSize/4`
- **证据**：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:86` — "ORB sizing is a dispatch→STA-window constant, **independent of** `PSQSize` … value ruled: **`ORBSize = PSQSize/4`** — ADR §17 `g-2`"。同文件 `:27` 与 `:330` 都正确只给公式。
- **权威**：ADR §20 明确划掉"independent of PSQSize"这一句，保留公式——"§2.3's independence claim is corrected to name the **rationale** … not the resulting number"。
- **后果**：同一条目既给公式又给相反的散文陈述；实现者可能据此在两个 tier 上把 ORBSize 设成与 PSQSize 无关的值（而 §20 已证明 MinimalLsqV2Config 下"吸收 ≤MaxFlowNum"仅是性能期望、不成立）。
- **交叉确认**：A4-B2。
- **修订 home**：PSQ:86（以及 Block §2.2/§2.3/§2.4/§2.6 中同一被划掉的"independent"措辞，A4-B3 因超宽行未能逐字确认，需复核）。

### B-3　VSQ 全文件缺失 `sta_done`，retire 两事实仍以旧形式重述（正确性洞）
- **证据**：`grep sta_done LSQv2_VirtualStoreQueue_SubBlock_Spec.md` = **0 命中**；`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:50/51`（per A2-M1）重述 `cflow-resident` / `raw_check_complete` 两条 retire 事实时**无 `sta_done` 合取**，且 `has_exception`/NC carve-out 未限定 at-or-after-STA。
- **权威**：ADR §20 M1 要求两条 retire 事实都加显式 `sta_done` 合取，`sta_done` 由 PSQ 在 `write_addr` 边写入；A2 已核实 Block §0 两事实行、PSQ §2/§3.1/§3.4/§3.8、parent §3.4 前沿行全部就位——**唯一缺口是 VSQ 自己**（其 retire walk 属主）。
- **后果**：pre-STA 的空量词洞未被 VSQ 自己的定义堵住；以旧定义写的 hold 计数器与派生断言测试会按错误语义写。
- **修订 home**：`LSQv2_VirtualStoreQueue_SubBlock_Spec.md` §3.4（两条事实 + hold 计数器 + 派生断言）。

### B-4（权威层）　ADR §13 R5 被 §20 M1 证伪，但原址未标注
- **证据**：`adr/0043 … :132-133` 仍按原"retire facts"叙述，而 `:221-222`（§20 M1）已证明该叙述的前提（空量词）为假并修正。只读 §13 的人会实现有洞的转发条件。
- **后果**：ADR 自身作为"权威"却在该被修正处未加一行 supersession 注，读者按旧文本实现。
- **修订 home**：ADR 0043 §13（加 §20 M1 修正注），属于权威层修复。

### B-5（权威层）　ADR §15 R1 的关键假设被 §20 M2 证伪，原句仍留错误措辞
- **证据**：`adr/0043 … :168`（§15 R1 "the PSQ computes the whole cancel return … it knows `nsLsElem` … `psLsElem`"）被 §20 M2 证明——对"STA 前被 squash 的 uop"类，`vsq_id` 根本不在 `reserve_credits` 载荷里，故该前提从未成立。
- **修订 home**：ADR 0043 §15 R1（加 §20 M2 修正注），权威层修复。

### B-6（权威层）　历史 plan-set 仍把已删除的 UnalignQueue 当"live"描述
- **证据**：`superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md:374` 仍含 "UnalignQueue scalar-only" 类句；而 ADR §15 R4 已删除 UnalignQueue，且 15 份规格现场 `grep UnalignQueue` = **0 功能性命中**（全部为 struck/tombstone）。
- **后果**：该 plan-set 虽标 "superseded by ADR"，但仍有 live 句；读者若以 plan-set 为辅助权威会**重新引入已删除机制**——这正是 §20 点名的"权威写错、规格正确"的反向陷阱。
- **修订 home**：`2026-10-03-plan-set-lsq-v2-refinement.md:374`（加 §15 R4 supersession 注）。

> 注：B-4/B-5/B-6 是**权威层**（ADR / plan-set）缺陷；规格文本本身对这几条是干净的。它们仍记为 B，因为评审标准是"ADR 0043 能否作为核对基准"。

---

## 3. 主要发现（M）— 需作者/架构师裁决或修订（按主题分组）

### 3.1　裁决传播缺口（per-ruling checklist 未闭环）
- **M-1　`has_mask` 残留**：`Block_Spec.md:56` 与 `:175` 仍以 "`mask/has_mask`" 描述 MergeBuffer 槽位字段，而 `LSQv2_MergeBuffer_SubBlock_Spec.md:70` 已**删除**该字段、并入 `has_exec_context`（ADR §20）。跨文件命名残留（A5-M2 / A9-M1）。
- **M-2　`write_addr` 调用方缺 `tid`**：`LSQv2_StoreUnit_SubBlock_Spec.md:67` 列 `(vsq_id, nsLsElem, slot:[…])`，而 PSQ §1.1:40、parent W4:58、ADR §20 M6 均为 `(tid, vsq_id, nsLsElem, slot:[…])`；同文件其余 callee 行都拼 `tid`（A2-M2）。
- **M-3　`lq_idx` 未进入 Block I19 存活引用枚举**：合并/陈旧过滤的正确性前提（R4 环形距离）未被 `Block §2.2:177/195` 的 I19 覆盖；子块已向架构师标记（A2-M3 / A8-M2）。
- **M-4　intra-uop 守卫站点数跨文件分裂**：`LSQv2_VectorLSQ_SubBlock_Spec.md:164` 写"at all **three** match sites"，而 PSQ:18、RAW:17/93、LoadUnit:26、parent:57、Block:557 全写 **TWO**（§14 G-5/H12 已划掉"注册资格"第三站点）。ADR §4 正文仍列三站点，故是 §4-vs-§14 的分裂（A1-M1）。
- **M-5　PSQ 两处"残留 OPEN"陈述**：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:356`（residency-notice 仍显式 OPEN）、`:357`（"父块发布前沿的 W-row 是真正遗留开放项"，但该行已存在：parent §1.2a W17 + §3.4 五前沿表）——两处与 StoreUnit:303 的 `[g-19] CLOSED`、VSQ:321 的"两侧已关闭"矛盾（A1-M2/M3）。闸门 (i) 命中。
- **M-6　`mdp_wakeup` 的 `vsq_ids` vs `sq_idxs` 已统一，但 Block 旧名残留**：parent W14 / LRQ §1.2 / StoreSetCL §1.2 三处一致用 `vsq_ids`；`sq_idxs` 仅存墓碑（A5-m3 确认）——仅在少数散文/表头残留，降到 M。

### 3.2　内部不一致 / 字段孤儿（单文件自洽）
- **M-7　LRQ `kill_real_complete` 补偿路径的载体缺口**（load 侧）：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:71`（H13）的 `kill_real_complete` 通向 `fu_real_complete`，但 `fu_real_complete` 所需的 `cluster_id`/`iq_local_id` 不在 LRQ 条目上（LRQ §2:87 的 `entries[i].uop` 仅含 `rob_idx, lq_idx, sq_snap, pc, size, tid, isvec`）。`¬scheduled` 补偿路径无法落地（A7-B1，单元 verified；建议架构师确认 never-issued-pass 的 kill 路径如何携带外部标识）。
- **M-8　VSQ ring-distance 尺寸的"证明"是架构师未决项**：`LSQv2_VirtualStoreQueue_SubBlock_Spec.md §3.3b / §8` 的硬断言 `< VSQSize/2` 的尺寸证明被标记为 architect-sizing item——"cancel-then-survive free"与"predicted-store carriers"两类未被引理绑定；ADR §20 已把该断言降级为带命名残留的 ASSERT（A6-M1）。
- **M-9　StoreSetCL §8 open/closed 分歧**：`LSQv2_StoreSetCL_SubBlock_Spec.md §8 item4` 声明 `g-dealloc-source/g-P7/g-P5/g-22` 已 CLOSED，但只读的 consolidated gap register 仍列 open——涉及 `free_store`/`uop_drained` 等布线 id（A6-M2）。
- **M-10　`VStdEntries = uopNum_max` 陈旧常量残留**：`Block_Spec.md:195` 仍回响被划掉的常量（A4-M2）。
- **M-11　RAW 守卫/age 键的 "rob_idx" vs "vsq_id" 冲突**：`LSQv2_LoadQueueRAW_SubBlock_Spec.md:118` 写 "the guard and age keys use [store] rob_idx"，与 §3.3 P0（VSQ-id 对）/P1（`vsq_ref`）直接冲突（A7-M5）。
- **M-12　`reissue_out` 带 `sched_index` 但重发条目 id 无来源**：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:69/39/212`（A7-M8）。
- **M-13　`recovering_step`/`free_count_reg` 未进 §2 却作准入判据；"signal LQ-recovery done to parent FSM" 与 §1.3 "None" 冲突**（A7-M3/M4，VLQ）。
- **M-14　`LoadUnit:193` 的 `set_early_fired` 仅在 §3.8 散文出现，§1.2 接口表与 §4 均无此行**（A7-M1）。
- **M-15　`LRQSize = 8·MaxFlowNum`(Block:191) vs 所述 parity `120 = 7.5·MaxFlowNum` 的内部漂移**（A9-m4，应为 M）。

### 3.3　清晰度 / 规范合约被淹没（卫生层，见 §6）
- **M-16　Block 缺 §4 Timing / §6 FSM 且九个 role 全错位**：`LSQv2_Block_Spec.md` 作为顶层却不提供时序/FSM 章节，角色段落顺序错乱（A10-M5）。
- **M-17　"grep = 0 / verified" 佐证残留**：ADR §20 要求**删除**而非重认证，但 `StoreUnit:53`（grep ssid）、`TestbenchInjection:18/20`（grep G-1|G-3|G-12）、`LSQParentCL:66`（W11 内嵌 "grep UnalignQueue … = 0"）等仍存活；A10 实测 41 行/12 文件、29 条语义等价（A5-M1 / A10-M4）。
- **M-18　`Block:49` 4094 字符的表格单元内嵌 AMENDED 取代注**，远超"一行"标准（A10-M3）。
- **M-19　`is_not_before` 在唯一定义（Block §0）之外被用 56 次、51 次无指针**（A10-M7）。
- **M-20　§8 "Open Items" 实为墓碑登记册**：14 份文件的 §8 共 141 个 tombstone 标记、约 121 条 CLOSED 条目，规范性合约被历史记录淹没（A10-M2）。
- **M-21（权威层）　ADR §1–§11 不可枚举**：11 段原始机制叙述**无稳定裁决 ID / 无 Homes 列**，§20 大量非 M 编号裁决仅靠段落标题——尚非"自足核对基线"；§12–§20 已可用（A0）。

---

## 4. 次要发现（m）— 措辞 / 命名 / 引用 / 格式（摘要）

- 同形字符：仅 `TestbenchInjection:125` 的 `G-L11` 用了 U+2011 不换行连字符（其余 14 文件为 ASCII `-`）；全库 CJK/西里尔/格鲁吉亚/泰文 = 0（A10）。
- 悬空引用：仅 `VectorLSQ:247` 链接目标 `…md:74–75` 不可解析（A10）。
- 命名漂移：`uopIdx` 驼峰（`VectorLSQ:46`）应 `uop_idx`；少数散文残留旧名（A9-m1/m2，多为已标记 seam，降级 m）。
- 模板/格式：13 份文件的 §8 含残留 tombstone 内联；Block 的 `ls_insts[]` 精确容量仍为 open parameterization（`:177/195`）；`enq_alloc(uop)` vs `accept_vec_uop`（Q1 已裁决可不一致，降级 m）。
- 清晰度小项：A7 报告 m≈19（载入侧），A8 m≈6（顶层/向量），A10 m≈8，A1 m≈3，A2 m≈5，A3 m≈3，A4 m≈2，A5 m≈3，A6 m≈4，A9 m≈4。逐项见各单元明细文件（§9）。

---

## 5. 跨文件接缝矩阵（最高收益检查，A9）

- **功能级接缝缺口 = 0**；仅 2 个**已文档化**命名 seam（PAR-23 `squashed_num`↔`squashed_sq_idx`、Q1 `enq_alloc`↔`accept_vec_uop`），payload 相同，已分别在 ParentCL:132 / VectorLSQ:46 标注，属"待统一改名"而非现行矛盾。
- **seqnum 功能键功能性使用 = 0**（仅在 VSQ/VLQ 冻结端口名与 MergeBuffer:66 直通说明中显式声明"功能惰性 ≡ rob_idx"）。
- 参数/常量扫描：绝大多数一致；唯一漂移为 M-15（LRQSize 行内 8· vs 7.5·）。

---

## 6. 卫生层（A10）要点

- **CRLF = 0、孤立 CR = 0、tabs = 0**；15/15 LF-only、以换行结尾；**markdown fence 奇偶 15/15 通过**。
- **正向**：见 §7。
- **负向**：§8 tombstone 登记册（M-20）、"grep=0/verified" 佐证残留（M-17）、Block 缺 §4/§6 且角色错位（M-16）、超宽 AMENDED 单元（M-18）、`is_not_before` 无指针（M-19）、跨文件 OPEN/closed 分歧残留（M-5/M-9）。

---

## 7. 现已干净的项（正向清单 — 本轮确认）

1. **旧作废模型功能性残留 = 0**：`vec_inactive`、`paddr2`/`memory_type2`、`UnalignQueue`/`uq`/`uq_pending`/`xhold`、`per-flow PSQ-slot` 与 marker bundle、born-`vec_inactive` 约定、`numLsElem`（仅退役语境 2 处）、`seqnum`（仅 2 处显式"惰性"声明）、`ssid`/`storeSetHit`、`VecUopEntries`/`uops[]`/`elem_to_cflow`（PSQ 之外）、`sq_idxs`、`store_pc`/`store_rob_idx`（nuke_out 之外）——全集每一处命中都在 struck/superseded/deleted 语境，无功能性残留（A1/A3/A4/A5/A9 交叉确认）。
2. **CRLF/CR/缩进 = 0**，15/15 LF-only（A10）。
3. **seqnum 功能键功能性使用 = 0**（A3/A9）。
4. **ADR §20 全部 ≈24 条裁决均落在所有命名 home**（A5：0 条部分落地）。
5. **UnalignQueue 现场命中 = 0 功能性**（A3；全部为 tombstone）。
6. **live-open-flag 普查 = 0 处"仍 OPEN"呈现**（A4/A5 闸门 (i) 通过）——但 **B-4/B-5/B-6 揭示 ADR/plan-set 自身**存在"已修正却原址未标"的反向陈旧。
7. **W-row 接缝功能缺口 = 0**（2 个已文档化命名 seam）。
8. **同形字符 = 1**（且非规范路径），英文替中文 = 0（全库无 CJK 码点，N/A）。

---

## 8. 建议（按优先级）

1. **先修 B-1/B-2/B-3**（规格层功能/正确性洞）：store-side `is_frag1` 行索引、ORBSize 行内去矛盾、VSQ 补 `sta_done`。这三项是实现者会直接读错的唯一功能路径。
2. **修 B-4/B-5/B-6**（权威层）：在 ADR §13/§15 与 plan-set:374 加 supersession 注——让 ADR 0043 真正成为"自足核对基线"。
3. **闭环 M 级传播缺口**（M-1~M-6）：`has_mask`→`has_exec_context`、`write_addr` 补 `tid`、`lq_idx` 进 I19、intra-uop 守卫统一为 TWO、PSQ:356/357 的 OPEN 残留清除、`sq_idxs` 散文残留清除；并按 ADR §20 的"per-ruling checklist"机制为每条裁决登记 home，再用两道闸门验收。
4. **修单文件自洽**（M-7~M-15）：LRQ kill 路径载体、ring-distance 尺寸证明、StoreSetCL open/closed、RAW age 键、reissue/recovery 孤儿、Block 参数漂移。
5. **卫生清理**：删除"grep=0/verified"佐证（M-17），把 §8 tombstone 登记册压缩为指针而非内联（M-20），Block 补 §4/§6 或显式说明其委托关系（M-16），消解超宽 AMENDED 单元（M-18），`is_not_before` 加定义指针（M-19）。
6. **权威层**：给 ADR §1–§11 每段补稳定 ID + Homes 列，使整份 ADR 成为可机械核对的基线（M-21）。

---

## 9. 单元明细与计数（11 份独立报告）

明细目录：`src/cpu/pyo3/docs/reviews/_lsqv2_comprehensive_2026-10-08/`

| 单元 | 主题 | B | M | m | 文件 |
|---|---|---|---|---|---|
| A0 | ADR 0043 + plan-set 权威层、裁决清单、可枚举性 | 3 | 14 | 4 | `A0-adr-authority.md` |
| A1 | §1–§11 核心机制跨文件保真 | 0 | 3 | 3 | `A1-core-mechanism.md` |
| A2 | §12–§13 R1–R6 + §20 修正保真 | 0 | 3 | 5 | `A2-gate2-rulings.md` |
| A3 | §14 G-1…G-13 + §15 R1–R5 保真 | 1 | 4 | 3 | `A3-closure-wave2-rulings.md` |
| A4 | §16–§19 `[g-*]` grill + 结项裁决保真 | 2 | 3 | 2 | `A4-grill-rulings.md` |
| A5 | §20 全部裁决跨文件保真 | 0 | 2 | 3 | `A5-adr20-rulings.md` |
| A6 | 存储侧四份文件质量 | 0 | 2 | 4 | `A6-store-side-quality.md` |
| A7 | 载入侧六份文件质量 | 1 | 8 | 19 | `A7-load-side-quality.md` |
| A8 | 顶层/向量/测试注入五份文件质量 | 0 | 2 | 6 | `A8-top-vector-quality.md` |
| A9 | 15 份跨文件一致性与接缝矩阵 | 0 | 3 | 4 | `A9-crossfile-consistency.md` |
| A10 | 文本卫生 / 自包含 / 模板合规 | 0 | 11 | 8 | `A10-hygiene-selfcontainment.md` |
| **去重合计** | | **6** | **≈28** | **≈60** | |

> 计数说明：B 去重后为 6（B-1~B-6，其中 B-4/B-5/B-6 属权威层）；单元内 m 计数存在重叠口径，去重后约 60，按主题归入 §4/§6，明细见各文件。

---

## 10. 范围与限制

- 未运行任何 gem5/pymtl3 测试，未读实现代码；"保真/一致"指规格文本之间及与 ADR 0043 之间，不证明实现正确。
- 宽表行（>2000 字符）在 `Read`/`Grep` 下被截断，多个单元对超宽单元（如 Block §2.2 ORB 行、§3.5、§6.4a、LRQ:71、StoreUnit:67 周边）以交叉引用/预览确认一致但未逐字 verified——本总报告在 B/M 中已显式标注未逐字项（B-2、M-7）。
- 外部 ADR/XS 引用（6532 条集合内 § 引用全部命中；2207 条指向 ADR/外部文档的未逐一打开）；2026-10-07 既有六份评审、response/adjudication 与本评审交叉印证，取材合并。
