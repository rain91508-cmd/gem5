# LSQv2 规格保真度 + 一致性综合审查报告

**审查对象：** commit `edcbfe4d96` -> `343ccf84b6` -> `f06637c91` 形成的 15 个 `LSQv2_*` 规格
**设计权威：** `ADR 0043`（14 节）及其相关计划 `2026-10-03-plan-set-lsq-v2-refinement.md`（Rev S3）
**方法：** 遵循 pyo3-debug skill 的 Phase-1 纪律——主 agent 不自行大量阅读，并行派出 5 个保真度分析器，按规格族独立审查再汇总。原始分族报告见同目录 `_lsqv2_fidelity_audit/`。
**结论日期：** 2026-10-06

## 1. 总体结论（Verdict）

| 维度 | 评级 | 说明 |
|---|---|---|
| ADR 0043 设计变更是否忠实落到规格 | 大体忠实，存在缺口 | 绝大多数 R/G 裁决实质已落地；但有 1 处缺失（向量未对齐 RAISES 未在向量规格陈述）、若干字面裁决未应用（G-5 收窄、G-10 修正算术、G-12 字段枚举、G-6 在 Parent 未陈述、G-6 与向量规格冲突）。 |
| 一致性（内部/跨规格） | 基本自洽，2 处实质矛盾 | 命名/键空间/载荷/前沿面整体一致；但存在 credit_return 算术自相矛盾（BLOCKER）与 write_addr 返回语义矛盾（MAJOR）。 |
| 清晰性 | 良好，文档完整性有瑕疵 | 大量 stale [g-*] 标记、ADR 正文漂移。 |
| 自包含性 | 部分自包含 | 多个接口载体未声明（retranslate 标志、C_FF 唤醒键、g-V4 通知面、g-21 父发布行、store 侧 aq_class 载体）。 |
| 逻辑连贯性 | 良好 | 由 Block §0 单一锚点驱动，子规格可读；唯一跨族缝隙为 G-12 与若干 ADR 自留 open 项。 |

一句话结论：规格集对 ADR 0043 是高保真且大体连贯的，但尚未达到「实现就绪 / 完全自洽」。存在 1 个 BLOCKER（credit_return 算术自相矛盾）与约 9 个 MAJOR（其中 2 个是真正的规格内矛盾：ORB 驻留语义、向量 nuke/replay；其余为 ADR §14 自己标注为留作 flag 未裁决的 open 项）。这与 ADR 0043 自身 §14 状态注记「the spec set closed claim is DOWNGRADED」完全吻合。

## 2. 忠实度矩阵（ADR 章节 -> 规格落点）

| ADR 章节 | 机制 | 落点状态 | 备注 |
|---|---|---|---|
| §1 分层 + cflow + 银行几何 + B-6 操作数 | 全部 PRESENT | Block/LSQ/VL |
| §2 free-list PSQ（nsLsElem 预留/psLsElem 释放） | PRESENT | PSQ/VSQ/VL/Parent |
| §2a drain 顺序 Q5 | PRESENT | PSQ/VSQ |
| §3 VSQ-id 年龄矩阵 | PRESENT | VSQ/PSQ |
| §4 统一转发键 + intra-uop 守卫 | CONTRADICTED | PSQ §0/§3.3 仍列 G-5 已删除的 RAW registration eligibility（见 F-B2） |
| §5 ORB（全双向 swap / 可见性前沿 / reader-guard） | PRESENT（实质） | PSQ；reader-guard 与 Load 侧交互未陈述 |
| §6 NSQ 仅向量 | PRESENT | VL/VSQ/Parent；VLD-NSQ 已撤销 |
| §6a Load 侧重构（VLQ per-uop / LRQ per-cflow） | PRESENT | LRQ/VLQ/LoadUnit |
| §7 单地址 + UnalignQueue（标量）/ 向量未对齐 RAISES | MISSING | 向量未对齐 RAISES 在三个向量规格中完全缺失（见 F-M1） |
| §7a 命名 nsLsElem/psLsElem | PRESENT | 全规格 |
| §8 D-1=B + R1/R2/R3 + vstart 三态 | PRESENT | VSQ/VL/Block |
| §9 向量 LFST CSR-gated | PRESENT | VL/StoreSetCL |
| §10 aq/rl/FENCE + AMO-DRAIN + C-2..C-10 | PRESENT | VSQ/StoreUnit/Parent |
| §11 v1 收尾 | PRESENT | PSQ/StoreUnit/LRQ/RAR/Parent |
| §12 R1-R4 | PRESENT | PSQ/VSQ/Parent/LRQ |
| §13 R5/R6 | PRESENT（实质）；向量规格与 G-6 冲突 | 见 F-B10 |
| §14 G-1..G-13 | 多数 PRESENT；G-5 收窄/G-10 修正算术/G-12 字段枚举/G-6 在 Parent 缺位 未完全应用 | 见 F-B1/B2/B3/B9/B10 |

## 3. 发现明细（按严重度）

### 3.1 BLOCKER

F-B1 — credit_return 在 PSQ 规格内被定义成两种互相矛盾的算术（PhysicalStoreQueue）
- 非守恒（字面）定义：§1.1 redirect_clean（L44）、§3.0 第4变更器（L110）、§6 测试（L252,255）均写 credit_return = VSQ 对取消 uop 的 entries[i].nsLsElem 之和。
- 守恒（修正）定义：§3.7（L191）+ [g-20] 写明正确形式为「取消时仍 outstanding 的信用」（未 STA 的 uop 贡献整 nsLsElem；已 STA 的 uop 因 nsLsElem−psLsElem 已在 STA 释放，故贡献 0）。
- 二者共存于同一文档，读者无法判断哪条是规范。这正是 G-10 AMENDED 要堵住的过返还漏洞——但 AMENDED 算术只作为 open flag 记录，未落到规范正文接口文本。
- 建议：删除 §1.1/§3.0/§6 的字面 ΣnsLsElem 表述，统一为 outstanding-credit 守恒式，并闭合 [g-20]。

### 3.2 MAJOR

F-B2 — intra-uop 守卫仍列出 G-5 已删除的站点（PhysicalStoreQueue）
- PSQ §0（L18）、§3.3（L131）仍写 cflow-vs-cflow 匹配（forward CAM, RAW violation query, RAW registration eligibility）要求…。ADR §14 G-5 明确把 RAW registration eligibility 从 I16 站点列表移除。PSQ 文本未收窄到 {forward CAM, RAW query P1} 两站。
- 建议：把 PSQ §0/§3.3 站点列表对齐 G-5；ADR §4 自身三站列表也需同步收窄。

F-B3 — StoreUnit「s1 无法观测 ORB 驻留」与 PSQ write_addr 返回签名矛盾（StoreUnit vs PhysicalStoreQueue）
- StoreUnit §1.2 C1-10a（L81）、§3.2 #1b（L128）主张 RAW s1 触发无法区分 PSQ-resident vs ORB-routed，因为 write_addr 返回携带 entry links、无驻留位。
- 但 PSQ §1.1 write_addr（L40）返回索引空间为 ps_idx（PSQ 槽）vs orb_idx（ORB 槽）——索引种类本身就是驻留判别符。返回 ps_idx 即 PSQ 驻留，返回 orb_idx 即 ORB 路由。
- 建议：在 StoreUnit 直接采用 ps_idx/orb_idx 作为驻留判别，闭合 [g-19]。

F-B4 — StoreSetCL.storeList 仅在 squash 清除、drain 时不清除 -> VSQ-id 复用破坏唯一性不变量（StoreSetCL）
- §2 不变量 #2（L73）：每个 vsq_id 至多一个 live entry。
- §3.4（L110-116）仅在 squash 时清除 storeList，未在 VSQ entry retire/drain/dealloc 时清除。
- §8 [M11]（L186）自认：完全 drain 后 dealloc 引发的 VSQ-id 复用会插入第二个同 vsq_id live entry，破坏 §2#2；清除边归属未裁决。

F-B5 — RAW-check 精确一次 vs 重提升（re-promotion）未裁决（PhysicalStoreQueue）
- ADR §5 允许全双向 swap（含 addr-ready 驱逐），故 STA 触发(i) -> 驱逐至 ORB -> 重提升触发(ii) 为合法序列。
- PSQ §3.6（L183）以 [g-22] 提出候选规则 A（每 entry raw_fired 位 + sticky 事实）/ B（重触发）但均未采纳，未定重提升是否重触发或 raw_check_complete 是否 sticky。
- 影响：重提升可能重复触发或使 raw_check_complete 失粘，威胁 R5 的 canWB 抗 squash 保证。

F-B6 — 混合 hit/Nack 向量 STA uop 未规范（StoreUnit）
- §3.2 #5（L134）[g-19b]：一个向量 STA uop 的槽集部分已翻译/部分 Nack 时未裁决；若走全 Nack 路径会漏注册命中 cflow 的 RAW。

F-B7 — retranslate 标志传输未在接口中接线（LoadQueueReplay / LoadUnit）
- LRQ §3.6（L151-153）要求 stale entry 重发带 retranslate 标志，但 §1.3 输出行未携带该标志；LoadUnit §3.10（L211）消费该标志却未陈述传输，LoadUnit §1.1 lrq_reissue（L60）载荷也缺它。
- 影响：无此 pin，tlbi_sync_comp 无法归零（LRQ 自认 Block §6.7 TLBI sync 会 hang）。已显式标 open [g-L14]。

F-B8 — C_FF 唤醒键在 st_data_ready_vec 退役后未裁决（LoadQueueReplay）
- LRQ §3.2 C_FF（L124）保守地改挂 drain 前沿（is_not_before(drain, block_ref) ∨ sq_empty）；ADR 退役 st_data_ready_vec 仅针对 C_MA 析取，从未为 C_FF 重定键（其唤醒原是 store 数据就绪前沿）。
- 影响：C_FF 现于 store drain 而非数据就绪时清除——严格保守但语义未裁决；[g-L11] open。

F-B9 — Parent 的 G-12 仅部分捕获（unhoused data 缝隙）（LSQParentCL）
- Parent W18（L71）只在 Q-5′ 待定表用于 AMO sq_phys_idx 配对，从未枚举 ADR §14 G-12 要求的完整排序标记字段（sq_snap / ss_dep{valid,sq_idx,strict} / aq_class / strictly_ordered / pc）。
- 而 LoadUnit §1.1/§3.3（L283）把这两类标记都归因于 parent 的 Q-5′ dispatch-latched pending table——构成 producer/consumer 未闭合的 unhoused data 缝隙。
- 建议：在 Parent W1/W18 显式声明 Q-5′ 待定表的字段集，确认 VecLSQUop 仍仅 shape-only。

F-B10 — 向量规格「replay 不重读操作数」与 G-6「nuke=无条件 squash+refetch」冲突（VectorLSQ）
- VL §1（L23）、§3（L104）断言 replayed cflow 操作数组从不重读；VL §3（L130）又写 Re-execution restarts cflow generation from scratch。
- ADR §14 G-6 规定 nuke = 无条件 squash+refetch（全新动态实例，重新执行故重读操作数）；不重读仅适用于 live-entry LRQ replay。
- 向量规格把 replay/re-execution 混用且未限定 live-entry-only，实现者按 L104 字面会在 RAW-nuke 时漏掉操作数重读，破坏 G-6 全新实例契约。
- 建议：拆分 live-entry replay（不重读，从 stored VA 重翻译）与 nuke/redirect（squash+refetch，ReadOperand Phase A 重读操作数），加 G-6 交叉引用。

### 3.3 MISSING（忠实度缺口）

F-M1 — 向量未对齐 RAISES 在三个向量规格中完全缺失（VectorLSQ / VirtualLoadQueue / VirtualStoreQueue）
- ADR §7 明确向量未对齐访问 RAISES（UnalignQueue 仅标量跨页 store），并因此删除 F-61/F-62（向量错位 merge）。
- 三规格中 grep 仅见 B-16「对齐不决定模式」与 I15「运行时对齐不进入预留」，均未陈述 raise 本身。向量规格读者无指针指向 LoadUnit/StoreUnit s0 的向量对齐项。
- 建议：在 VL §5 显式声明「无向量对齐拆分；向量未对齐 => raise；标量 UnalignQueue 不适用」。

### 3.4 MINOR / 文档完整性（doc-integrity）

- F-M2 — TestbenchInjection §8（L104）stale [g-5] 仍标记 OPEN，而 Block §2.1（L146）+ §8（L592）已通过 G-2 闭合它。建议 tombstone [g-5]。
- F-M3 — VSQ §8 [g-21]（L238）stale：声称 Parent §3.4 无 retire_ready_frontier 行，但 Parent §3.4（L140）已有且 §3.6（L169）已闭合 [g-R5-facts]。建议重指 [g-21]/[g-R5-facts]。
- F-M4 — ADR 正文漂移（三处）：(a) ADR §13 R5（L128）仍写 load replays from its LRQ entry's stored VA，与 §14 G-6 矛盾——规格已正确按 G-6 执行，ADR 自身该行应删除；(b) ADR §2（L29）仍写 frees at loop-end ∧ all-STA-acked，但规格已改为 STA-ack ∧ STD-trigger（VL:111/189/201）；(c) ADR §6「backpressure = VSQ full OR NSQ full」不精确，vs VSQ §5（L95）准入合取 vsq_free ∧ (credits≥nsLsElem ∨ NSQ-slot-free)。
- F-M5 — credit_return 措辞分歧：Parent 用 outstanding credits（正确，修正 G-10），而 VSQ §1.2/§3.3（L47,129）仍字面 Σ nsLsElem 并 defer 到 [g-20]。对齐 VSQ 措辞到 Parent。
- F-M6 — Block §2.7 参数表缺失：plan-set Gate-4 F-11 要求的专用 §2.7 不存在；数值本身已在 §2.1-§2.3，属结构性缺口（ADR 未强制）。
- F-M7 — 命名 sq_phys_idx 不一致：commit 统一命名表称 sq_phys_idx = VSQ id，但规格中 sq_phys_idx 是 PSQ 物理槽号（LoadUnit §1.1/§1.2/§3.9）。规格内部一致（均作 PSQ id），commit 措辞疑为笔误——建议复核并统一。
- F-M8 — 开放参数（已登记，非矛盾）：ORBSize/NSQSize TBD [g-2]/[g-3]；向量 LFST CSR 名/地址 [g-9]；FlowIssueRate [g-1]；MaxThreads S1a；updateLFST 端口误命名 [F-32]。

### 3.5 OPEN / UNRATIFIED（ADR §14 自留 flag，与 closed claim DOWNGRADED 一致）

- g-20 credit_return 守恒算术（见 F-B1）
- g-22 RAW-check 精确一次 vs 重提升（见 F-B5）
- g-19b 混合 hit/Nack 向量 STA uop（见 F-B6）
- g-21 父 retire_ready 发布行（见 F-M3）
- g-V4 store 完成/STA-ack/STD-trigger 通知面形状（VL:64/203 + VSQ:40，ADR 沉默）
- g-dealloc-source PSQ->VSQ drained-fact 路由行（VSQ:235）
- g-L14 retranslate 标志传输（见 F-B7）
- g-L11 C_FF 唤醒键（见 F-B8）
- g-V6/g-V7/g-V10 MergeBuffer replay/rewrite-vs-skip（已标 open）
- [M11] StoreSetCL storeList drain 清除边（见 F-B4）

## 4. 跨规格一致性评估

一致面（COHERENT）：命名/键空间（uop_id、nsLsElem/psLsElem、sq_snap、四前沿、st_data_ready_vec 退役、nuke=squash+refetch、向量未对齐 RAISES、AMO-DRAIN 范围）全规格引用一致；载荷/接口（updateLFST / write_addr / set_can_wb / redirect_clean(tid,boundary_vsq_id,credit_return) / reserve_credits）调用-被调用双方键、时序、语义一致；信用归属 PSQ 拥有 free_credits、父组合读、无父 FF（R2 落地）；Load 侧五规格互相印证 LRQ 语义、nuke-vs-replay 区分、G-7 拆分、intra-uop 守卫范围、MergeBuffer 字节键。

不一致面：F-B1（credit_return 双重定义）、F-B3（write_addr 返回语义矛盾）、F-B2（intra-uop 守卫站点未收窄）、F-B9（G-12 字段未枚举）、F-B10（向量 nuke/replay 冲突）、F-M2/F-M3（stale [g-*]）。

## 5. 自包含性评估

规格集按设计把大量机制委托给兄弟规格（ORB 链表原语、TLBI epoch 生产者、retire_ready 父发布行），本身合理。但以下接口载体在消费侧被消费、却未在任何规格的接口行中声明，导致子规格单独不可实现：retranslate 标志（LRQ<->LoadUnit，F-B7）；C_FF 正确唤醒键（g-L11，F-B8）；g-V4 store 完成通知面形状；g-21 父 retire_ready 发布行（VSQ 已消费，父未发布）；store 侧 aq_class/ss_dep/strictly_ordered 载体在 VSQ §2 状态表未命名；state_tlb_walk_epoch[tid] 生产者仅在父规格命名，未在本五文件定义。

## 6. 建议修复优先级

P0（BLOCKER，阻断实现就绪）：1. F-B1 — 统一 credit_return 为守恒式，闭合 [g-20]。
P1（MAJOR，实质矛盾或缺失）：2. F-B3 — 用 ps_idx/orb_idx 作为 ORB 驻留判别，闭合 [g-19]。3. F-B10 + F-M1 — 拆分向量 nuke/replay 并重读操作数；在 VL §5 显式陈述向量未对齐 => raise。4. F-B9 — 在 Parent 枚举 Q-5′ pending 表排序标记字段集。5. F-B2 — PSQ §0/§3.3 收窄 intra-uop 守卫到 G-5 两站。
P2（MAJOR，ADR 自留 open 项，需架构裁决）：6. F-B4 ([M11])、F-B5 (g-22)、F-B6 (g-19b)、F-B7 (g-L14)、F-B8 (g-L11) — 按各自 open 标记排期裁决。
P3（MINOR / 文档完整性）：7. F-M2/F-M3 — tombstone stale [g-5] / 重指 [g-21]。8. F-M4 — 修正 ADR §13 R5 / §2 / §6 三处漂移。9. F-M5/F-M7 — 对齐 credit_return 措辞、复核 sq_phys_idx 命名。10. F-M6 — 补 Block §2.7（可选）。

## 7. 分族审查小结

| 族 | 结论 | 关键发现 |
|---|---|---|
| Block + Support | 无 BLOCKER/MAJOR；忠实度高 | 仅 stale [g-5]、§2.7 缺、G-10 守恒式未显现（已委托 PSQ/VSQ） |
| Store 物理 (PSQ/StoreUnit/StoreSetCL) | 含 BLOCKER (F-B1) + 5 MAJOR | F-B1 信用算术矛盾、F-B2 守卫、F-B3 驻留矛盾、F-B4 storeList、F-B5 精确一次、F-B6 混合 hit/Nack |
| Load 侧 (LoadUnit/RAR/RAW/Replay/MergeBuffer) | 无 BLOCKER；2 MAJOR | F-B7 retranslate 标志、F-B8 C_FF 键；G-rulings 均落地 |
| Parent | 1 MAJOR (F-B9) + 文档滞后 | G-12 字段未枚举；[g-21] stale；R2/R3/G-3/G-7/G-10 均落地 |
| Vector (VL/VLQ/VSQ) | 1 MAJOR (F-B10) + 1 MISSING (F-M1) | nuke/replay 冲突；向量未对齐 RAISES 缺失；R1/R4/R5/R6/G-11/G-12 均 PRESENT |

原始分族报告（各含完整 file:line 证据表）：src/cpu/pyo3/docs/reviews/_lsqv2_fidelity_audit/{block_support,store_physical,load_side,parent,vector}.md
