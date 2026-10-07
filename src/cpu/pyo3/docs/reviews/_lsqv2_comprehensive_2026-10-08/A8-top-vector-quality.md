# A8 — 顶层/向量/测试注入五份规格的清晰度/自包含/自洽审查

**单元：** A8 — 顶层、向量、测试注入五份规格的清晰度 / 自包含 / 逻辑自洽审查
**基线：** git HEAD `27a31556db`，工作区干净，日期 2026-10-08（交付状态，非历史）
**审查范围（5 份）：** `LSQv2_Block_Spec.md`(747)、`LSQv2_LSQParentCL_SubBlock_Spec.md`(281)、`LSQv2_VectorLSQ_SubBlock_Spec.md`(252)、`LSQv2_MergeBuffer_SubBlock_Spec.md`(234)、`LSQv2_TestbenchInjection_Spec.md`(176)
**权威基准：** 模板 `_TEMPLATE_CL_Block_Spec.md`；ADR `0043` §0/§2/§8/§11/§14/§15/§16/§17/§18/§20（尤其 §20 八项裁决 + 两项权威调和）

---

## Summary

- 五份规格整体**内部一致、可自包含实现**：ADR §20 的八项裁决在 Block / VectorLSQ / MergeBuffer / TestbenchInjection 中已被一致落地（`uops[]`→`ls_insts[]`、`VecUopEntries` 删除、`elem_to_cflow` 移入 PSQ/ORB、`has_mask` 删除、`write_addr` 逐 cflow、NSQ head priority、`is_frag1` 存侧行索引、`sta_done` 合取、零 cflow 占位由 retire 触发 free）。
- **B=0**：未发现任何“单文件无法正确实现”的阻断性缺陷（功能对象均有 writer/reader、无死锁 FSM、无两处矛盾规范、无悬空定义）。
- **M=2**：(M1) MergeBuffer §3.1 陈旧到达过滤的正确性前提（R4 环形距离修正）未被 Block I19 的存活引用枚举覆盖（`lq_idx` 缺失），子块自身已向架构师标记；(M2) `is_frag1` 令牌在 ReqTagW / PA-请求端口 / PA-响应端口上承载三种不同语义，仅响应端口站点被显式消歧，请求/响应语义分裂易致静默接线错误。
- **m=6**：均为措辞/命名/审计残留类瑕疵（详见下）。
- 早先担心的 “Block §2.2 `ORBSize` 行同时含 struck 性能期望与 §20 校正” **经核对已正确调和**（line 172/190/199）：该行列明 `PSQCredits≥MaxFlowNum` 是逐层成立的活性约束，而 “吸收一个 uop 超预留” 显式标记为仅性能期望且 minimal 下为假 —— **非发现**。
- 未裁决 ADR 正确性，仅标记已定机制在交付态的内部不清晰。

---

## Per-file findings

### `LSQv2_Block_Spec.md`（顶层）
- **A8-M2 (M) — `is_frag1` 令牌三义重载，请求/响应分裂欠文档** — `file:line` §2.1:141（注记“D-Cache 响应端口的 `is_frag1` 为 v1 load splice、load-only、不被 R4/M5 触及”）、§3.1:283（`dcache_load_resp`/`dcache_store_resp` 响应端口 `is_frag1`）、§3.1:288（`dcache_store_pa_req` 请求端口 `is_frag1` 即 M5 行索引）、§2.1 `ReqTagW=[is_frag1:1]`（ADR 0022 标签位，存侧行索引）。同一名字在 (a) 标签位、(b) **请求**端口、(c) **响应**端口承载不同语义：请求端口 = 存侧高低行索引（M5），响应端口 = v1 load splice（与行索引无关，且 store 不走 splice）。仅响应站点被显式消歧；一个实现者读到 `dcache_store_pa_req.is_frag1`（行索引）可能误以为等于 `dcache_store_pa_resp.is_frag1`（splice）而静默接错。Block §2.1:113 的 “No LSQv2_* spec may define a local …” 单一命名纪律同样应约束令牌语义唯一性。**why：** 跨通道同名异义、消歧仅部分覆盖，属需作者确认其实质性歧义。**verified**（五处行号均直接核对）。
- **A8-m1 (m) — `ls_insts[]` 精确容量仍是 open parameterization** — `file:line` §2.2:177、§2.2:195。VectorLSQ 引用的 per-instruction 记录 `ls_insts[rob_idx]` 在 Block 中显式标注 “exact value is an open parameterization item / NOT a fixed constant”，ADR §20 未给数值。自包含维度：对象已命名但无数值边界，实现者须参数化（非阻断，因记录按 “在飞向量指令数” 概念有界且准入门的 `ls_insts_free` 项已引用）。**why：** 交付态留白，需在实现批次定参。**verified**。
- **A8-m3 (m) — §2.2/§7/§8 大量内联 “struck (ADR §20)” / “SUPERSEDED” / “~~…~~” 变更史残留** — `file:line` 如 §2.2:172、§2.2:177、§7、§8。模板禁止变更史；这些内联划除注释虽是 ADR §20 追踪所需，但大量留存读来像变更史。最终陈述已存在且自洽；建议未来清理 pass 剥离划除注释，仅留裁决文本。**why：** 死文本/清晰度。**verified**。

### `LSQv2_LSQParentCL_SubBlock_Spec.md`（W-row 接缝所有者）
- **A8-m5 (m) — §1.2b W-row 普查自述算术不一致** — `file:line` §1.2b:50。该段称 “the table holds 28 rows” 且枚举 22 个基础行（W1–W21，W6 拆为 W6a/W6b）+ 6 个后缀行 = 28（与实际表 28 行一致）；但同句 prose 写 “20 numbered rows W1–W21 … plus the six suffixed rows”（20+6=26），与所声称的 28 及实际枚举均不符。表本身穷尽且每行命名 producer→consumer 完整，故为自审措辞错误。**why：** 自审计行数自相矛盾，易误导一致性校验。**verified**。
- 其余：W-row 表（28 行）完整且与 ADR §20 一致（W2a `vec_exec_context`、W19b `set_store_delivery_done`、W20 `uop_drained`、W4a/W4b 拆分、W21 `g-V5`）；无 B/M 发现。

### `LSQv2_VectorLSQ_SubBlock_Spec.md`（向量）
- 已核对：正确落地 ADR §20 —— `ls_insts[rob_idx]`、删除 `VecUopEntries`、`uops[]` 仅以 struck/superseded 形式出现在 §7/§8 对照表（§7:204–206、§8:244），无遗留活动引用；`execute_vec_load`/`execute_vec_store` 含 `uop_idx`（M18）与 shape 字段（M4）。**无 B/M 发现**（内联 struck 残留同 A8-m3 性质，已在 Block 计）。

### `LSQv2_MergeBuffer_SubBlock_Spec.md`（gather 阶段）
- **A8-M1 (M) — 陈旧到达过滤的正确性前提未被 Block I19 覆盖（`lq_idx` 缺失）** — `file:line` §3.1 #1（line 83 起）显式标记：“Block I19's surviving-reference enumeration currently covers `sq_snap`/VSQ/LRQ/PSQ/ORB ids and **does NOT list `lq_idx`** … FLAGGED FOR THE ARCHITECT — not determined here”。该过滤以 `entry_id`(=`lq_idx`) 为键，其 soundness 依赖 R4 环形距离修正（半环比较前提）；但 Block I19（Block §0:82）的存活引用枚举未把 `lq_idx` 列入，故子块所述前提尚未被顶层不变量覆盖。属跨文件内部不一致（子块正确性论证 vs 顶层不变量范围）。**why：** 需架构师裁决把 `lq_idx` 补入 I19 枚举或另给环形距离论证。**verified**（MergeBuffer §3.1 #1 与 Block §0:82 均直接核对）。
- **A8-m6 (m) — 内联 “RULED (ADR §17/§20)” / “DELETED” 审计残留** — `file:line` §1.1、§2（`has_mask` 删除、`g-V6/7/9/10`）、§3.4 #8 等。与 A8-m3 同类：裁决已落定，残留注释为变更史相邻文本。**verified**。

### `LSQv2_TestbenchInjection_Spec.md`（测试注入 harness）
- **A8-m7 (m) — §0/§4 大量 “Tombstone”/“CLOSED by …”/“left open … ruled by ADR §18” grill 旗记账** — `file:line` §0:22–24、§8:172–176。属刻意审计闭环，但旗状态散文体量过大，易遮掩实际 harness 契约（谁驱动哪个冻结端口）。**verified**。
- **A8-m8 (m) — redirect 源类字段缺口为已声明 architect 项（非缺陷）** — `file:line` §3 redirect 段（line 106）。`ic_squash` 冻结端口无 `kind` 源字段，trap-vs-mispredict 不可构造；spec 正确**拒绝**发明冻结端口变更，仅声明为 ARCHITECT 项。记录为观察性 m（非阻断），证明 harness 不越权。**verified**。

---

## Coverage & limits

- **已通读全文/分段核对的章节：** Block §0（全表）、§2.1/§2.2/§2.3/§2.6、§3.1、§3.5(a) 签名、§4 子块映射；ParentCL §0/§1.1/§1.2a/§1.2b（W-row 全表 28 行）/§1.3/§2/§3 关键段；VectorLSQ §0–§8（全）；MergeBuffer §0–§3.5（全）；TestbenchInjection §0–§8（全）。ADR §20 区（行 217–262）已核对。
- **未能逐字验证的内容（因宽表行 >2000 字符被工具截断，仅见 preview 片段）：** Block §3.5(b) `vl_new` 侧带签名全文、§6.4/§6.4a 端到端向量流全文、§7 cutover gate 全文、§9 CL 建模约定全文；ParentCL §3 全功能段（§3.1–§3.7 长段）；以及各 §2.2 宽表单元格中超出 preview 的尾部。这些段落的签名/数值与 ADR §20 的勾稽通过交叉引用（如 ParentCL W2/W15、MergeBuffer §1.2、TestbenchInjection §3/§6）已侧面确认一致，但**非逐字 verified**，故相关结论（如 M4 签名、g-V9 `vl_new` 仅截断 uop 触发）标注为已交叉核对而非全文读取。
- **未重新裁决 ADR 正确性**：所有 M/m 仅针对已定机制在交付态的内部清晰度/自包含/自洽；不评判 ADR 决策本身。
- **无变更史类发现**（模板禁止）：仅以一行 supersession 注记存在；上述 struck 注释属 ADR §20 追踪所需，作为 m 计为清晰度/死文本而非变更史裁决。

---

## Counts

- **B = 0**
- **M = 2**（A8-M1 `lq_idx`/I19 枚举缺口；A8-M2 `is_frag1` 令牌三义重载）
- **m = 6**（A8-m1 `ls_insts[]` open 容量；A8-m3 Block 内联 struck 残留；A8-m5 ParentCL W-row 普查算术；A8-m6 MergeBuffer 内联 ruled 残留；A8-m7 TestbenchInjection 旗记账残留；A8-m8 redirect 源字段已声明缺口）
