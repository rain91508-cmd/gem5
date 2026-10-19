# 对抗性复核 G1–G8 — 权威序 / 自包含 / 结构层选择

复核基线（HEAD 现值，全部行号本复核实测）：
- `BS/` = `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/`
- `ADR0043` = `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`（395 行，节至 §20）
- `TPL` = `BS/_TEMPLATE_CL_Block_Spec.md`（416 行）
- Block 849 行；Parent 323 行。所有计数用 Grep 复现命令随附。
- 独立性声明：未读 `docs/reviews/` 任何文件、status.md、session_log.md、plans、pymtl3 代码；未修改任何规范文件。

---

### G1 — 判定: 确认(降级为 Major)

- 核对路径: BS/LSQv2_Block_Spec.md:17, :280, :288, :300, :301, :302, :419, :439, :441–443, :49–:56（"Definition: PSQ §3.8 (cited, not restated here)" 于 :51/:52/:53/:54/:55/:56）, :746；BS/LSQv2_LSQParentCL_SubBlock_Spec.md:9, :22, :26, :62(W2), :81(W18a), :84(W19b "not a Block §3.1 external port")；BS/LSQv2_LoadUnit_SubBlock_Spec.md:56, BS/LSQv2_StoreUnit_SubBlock_Spec.md:51, BS/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:37, :258（被委托的 §1.1/§3.8 确实存在）
- 原文事实: §3 前言 :280 设 "this block spec > sub-block specs"（:17、§3.7 :443 重申）；同节 :288 "The exact rows are LoadUnit §1.1 and StoreUnit §1.1 — those are the authorities"；:301/:302 "PSQ §1.1's row is authoritative for the signature"。Parent :26 "does not restate their signatures … verbatim"，而 Parent :62/:81 逐字列出 execute_load/insert_load 全 v2 payload。指控引用的 288/301/302/26/62/81 行号全部命中。
- 反证尝试: (1) 裁定资源并非零——:280 "Internal LSQ interfaces … are free — not part of the contract" + §3.6 :419/:439（free-internal 类可随子块 spec 变更）+ :301 的 "census home vs signature authority" 拆分 + :746 "this spec is the vocabulary authority"，合起来构成"对外契约=Block、callee 签名=子块、词表=Block"的可推读分工；specific-over-general 可裁决已加注解的行。(2) Parent W2 payload 与 Block :297 v2 payload 字段逐字一致，重述目前无实质分叉。(3) 但 H11（Block :300）自证该体制实际失效过一次："this row was missing from the census … Parent:25 binds the parent … verbatim — so the whole response path was unrouted"（且此句引 Parent:25——该行为空行，绑定句在 :26，又一处行号漂移）。
- 结论: 权威排序句与逐行"子块权威"句互相倒置、无一一般性裁定句（分工需由 ≥4 处碎片拼出），但可经行内注解+范围条款裁决；真实站点计数：Block §0 "cited, not restated → 子块" 站点 ≥6 行（:51–:56），倒置对 2 组（Block:280 vs :288/:301/:302；Parent:26 vs :62/:81）。降级 Major。

---

### G2 — 判定: 确认(降级为 Major)

- 核对路径: BS/LSQv2_Block_Spec.md:284（§3.1 标题）, :295–:322（§3.1 表全部行名实测枚举）, :301（"same edge class as write_addr"）, :302（write_data 有行）, :630（W0）, :667（g-18 widening）, :291（"APPROVED by ADR §17 (g-18 CLOSED)"）, :699（"every §3.1 port maps 1:1 (unchanged signature); E2/E3 add fields"）, :811（§8 M6 "write_addr is MULTI-INTERFACE (F6-4)"）
- 原文事实: `grep -c '^| \`write_addr\`' LSQv2_Block_Spec.md` = 0——§3.1 普查表 27 行（实测枚举 insert_load…bc_contribution）无 write_addr 行；同类的 write_data(:302)、alloc_tlb_txn(:301) 均有行，且 :301 明说 alloc_tlb_txn "与 write_addr 同一边类"、§8:811 已裁定 write_addr 为多接口端口事实。四句签名互斥全部命中且行号精确：:284 "v2 extension fields appended" / :699 "unchanged signature"（同句又自否 "E2/E3 add fields"）/ :630 W0 断言 "v1 signature (arity…)" 且 negative "adds a field to a frozen port … fails" / :667+:291 barrier 加宽已批准。
- 反证尝试: :286 "The v1 argument list … retained verbatim" 给出自洽读法（v1 前缀保留 + 尾部追加），:699/W0 可解释为该读法的失字表述；且 write_addr 系 child→child 内部边（Parent W4 :65 为签名载体、PSQ §1.1 权威），§3.1 本可声明只收外部口——但 :301 已把同类的 alloc_tlb_txn/write_data 收进 §3.1 并自称 "§3.1 is this spec's port census"，按自家判例 write_addr 缺行即 H11 型缺陷类。W0 按字面写出的测试对规范自己批准的 payload（barrier、memory_type、epoch、tlb_hint、cflow_hint）必然失败。
- 结论: write_addr 未入普查=1 处确认缺行；四句式互斥=4 站全命中、W0 测试按字面不可满足。属可实现合同内的文字矛盾而非语义空白，降级 Major。

---

### G3 — 判定: 确认(Blocker)

- 核对路径: BS/LSQv2_Block_Spec.md:638（"Parent §1.2b's W-rows (W1–W21)"；同句 W19b "no Block port row matches"）, :615（"while Gate 3 passed"）, :636（"the gate suite completes — Gates 1, 2 and 4's acceptance assertions join Gate 4's"）, :639（"Gates 3–4 as the pre-commit set"；"four gates, four artefacts"）, :630（W0）, :628（裸 W1 作具体行："the parent's W1 carries all five fields"）, 另 Block 裸 W1 具体指针 :191/:266/:295/:317/:367/:403/:405(×3)/:813/:816；BS/LSQv2_LSQParentCL_SubBlock_Spec.md:51（"there is NO bare W1; the W1 set is W1a–W1g"）, :291, §1.2b 表 :55–:92；ADR0043:344（§20 G-47 同样写 "W1–W21" 且 "two were never written … neither Gate 3 (file-listed) nor Gate 4 … can see"）；BS/LSQv2_Block_Spec.md:423（§3.6 set_store_delivery_done / W19b 行确在）；Parent:84（W19b "not a Block §3.1 external port"）
- 原文事实: parent §1.2b 表实测 38 行行名全集合 = `W1a W1b W1c W1d W1e W1f W1g W2 W2a W3 W4 W5 W6a W6b W7 W8 W9 W10 W11 W12 W13 W14 W15 W16 W17 W18 W18a W18b W19 W19b W20 W4a W4b W21 W22 W23 W24 W25`；无裸 W1、无裸 W6、无 W0。Block §7 引用形式全集与它的真实差集 = {裸 W1（不存在，12+ 站当作具体行）, "W1–W21" 区间（丢 W22–W25 与 8 个 suffixed 行、含不存在的 W1/W6）, W0（Block 独有标签，parent 无此行）}；Block §7 其余 W 引用（W4a/W13/W14/W16/W17/W18a/W19b/W24/W25 等）可解析。
- 反证尝试: (a) parent 自身 11 处裸 W1 全部是"组/槽位名"元用法，与自家声明自洽——"跨块 10 站"低估（非 parent 文件实测 61 处，其中 Block 14、VectorLSQ 21、StoreSetCL 9、PSQ 6；具体行指针型违规 Block 内 ≥12）。(b) W19b 子指控过强：:638 说的是 "no Block **port** row"，而 §3.6:423 恰声明其为 free-internal、Parent:84 声明 "not a Block §3.1 external port"——技术上自洽，仅措辞误导。(c) Gate 3 在 ADR:344 有一个括号性描述 "(file-listed)"——但无工具、无 acceptance assertion、无设计：§7 全篇只定义 Gate 1(open_flag_census)/Gate 2(wrow_census)/Gate 4(applied_form_census) 三工具，"four gates, four artefacts"(:639) 与"three tools"(:639) 自数不符；:636 标题句 "Gates 1, 2 and 4 … join Gate 4's" 为自指残句（应为 Gate 3）。(d) 错误区间 "(W1–W21)" 源头在 ADR:344 自身，Block 系照抄。
- 结论: Gate 3 被 :615/:639 当前提引用而全集无定义、"gate suite completes"(:636) 为假（ADR 自认 "two were never written"）、§7 的 W 区间普查比真实 38 行表少 4 个基干行并含幽灵 W1——按 §7 文本无法构造完整 pre-commit 集。W19b 子项判"过强"，其余全部确认；维持 Blocker。

---

### G4 — 判定: 确认(降级为 Major)（抽样 11 项：7 项坐实，2 项推翻，2 项部分）

- 核对路径（抽样实测）: ADR0043 标题枚举（§1–§20，无 §302、无 §2.3；§2.3 系 "Block §2.3" 的引用残片，ADR:132/:153/:177 上下文证实）；"§302" 站点 = BS/LSQv2_Block_Spec.md:72,:255 + BS/LSQv2_LSQParentCL_SubBlock_Spec.md:125,:295（恰 4 站）；"ADR §2.3" 站点 = Block:190,:210,:219,:254,:260,:731 + PSQ:103,:394（恰 8 站）；"RAR §110" = Block:626（1 站；RAR 文件止于 §8，标题实测）；"LRQ §3.10" = Block:613（1 站；LRQ §3 实有 3.1–3.9，机制真实 home 为 LoadUnit §3.10——该处并存引用，属错块名+对行号）；Block:519 与 :593 实文 = :519 为表行 "RAR (indirect) | NC/device loads exempt…"、:593 为空——而 Block:679 断言 "Block:519 is a blank line at HEAD"、Block:782 断言 st_addr_ready_ptr 在 "Block:593"（token 实测在 :679）：两条行号元断言双双为假（近于对调）；§2 公式 `IdxW(N) := ceil(log2(N))` 实测在 :149，而 :678 引 "§2:134"（:134 实为 VSQIdW 行）；§9.2 boilerplate 精确 12 文件命中 "this file's §0/§§ structure and §9.2 follow that declaration"（RAR/RAW/LRQ/LoadUnit/LQSupport/MergeBuffer/PSQ/StoreSetCL/StoreUnit/VectorLSQ/VLQ/VSQ），与 Block §0:30(c) "no sub-block carries a template §9.2" 直接矛盾，且 12 文件标题实测止于 §8、均无 §9.2；幻影 flag id 实测（specs 站点 / ADR 出现）: g-P10=9/0（Block:428,:797、Parent:43 等以 "[g-P10] CLOSED, RULED 2026-10-07" 引用）, g-19c=4/0, g-P3=2/0, g-P8=1/0, g-V2=1/0；另 Block:300 引 "Parent:25"（空行，绑定句在 :26）。
- 反证尝试（成立即推翻）: CONTEXT.md **存在**（docs/superpowers/{o3_execute,o3_core,o3_testbench,…}/CONTEXT.md 共 7 份）——该项推翻。block_testplan/I8 指控**不成立**：I8（Block:79）明示 "[g-testplan]'s deferral … does not relax this invariant for the test files themselves" 并自标 "STATUS: PENDING F-56"，即 I8 恰恰不以 testplan 为前提；g-testplan（Block:669,:740）为 DEFERRED 计划，从未断言存在；实测 `docs/block_testplan/` 仅 4 份非 LSQ 文件，"15 个 LSQv2 testplan 不存在" 为真但不构成 I8 前提违规——该项推翻。**g-V1 非幻影**：ADR 出现 6 次、specs 25 次——指控点名 g-V1 错误。§2:134 引错但所指公式确在 §2 内——位置错、内容真。
- 结论: 幻影段号/行号断言确凿（§302×4、ADR§2.3×8、RAR§110×1、LRQ§3.10×1、§9.2 空引×12 文件、Block:519/593 与 §2:134 三处行号断言为假、5 个 closed-flag id 在 ADR 无源）；唯 testplan/I8、CONTEXT.md、g-V1 三点被推翻——整体从 Blocker 降为 Major（悬空引用真实但读者多可就近纠偏）。

---

### G5 — 判定: 确认(降级为 Major)——(i) 成立；(ii) 推翻；(iii) 事实成立但非缺陷

- 核对路径: v1/v2 并存实测：BS/ 目录含 LSQ_Block_Spec.md、LSQParentCL/LQCoreCL/SQStoreCL/StoreSetCL_SubBlock_Spec.md（v1）与 15 份 LSQv2_*；(i) Block:700（§8 退役表 "non-strict StoreSet (→ strict mode)"）vs Block:88 I17（"block_ref = the predicted VSQ entry, or the load's own sq_snap in strict mode"——非严格路径仍是默认）、Block:72 I1（ss_dep.strict 活字段）、:297/:298（execute payload 携带 ss_dep{…, strict}）、Parent:62（W2 同）、LRQ:138（C_MA 行读 ss_dep）、Block:432（"strict and non-strict both wait…"）；StoreSetCL 简称站点全 "StoreSetCL §" 形态实测 61 站（Block 23/RAW 12…），v1 全文件名外部引用仅 2 站（LSQv2_StoreSetCL:8 自述 relocated-from、:225 §7 delta）；(ii) BS/LSQv2_LoadUnit_SubBlock_Spec.md:201 + §2 表 :229–:231 + v1 文件 BS/LQCoreCL_SubBlock_Spec.md:631（§3.13 确存在）；(iii) Block:18, :684, :693–:701；I7 Block:78（要求 §7 delta "names … the replaced v1 artifact"）。
- 原文事实: §8:700 宣布 non-strict StoreSet 退役 → strict mode，但 I17/I1/W2/LRQ-C_MA 使非严格预测分支保持 operative——v2 正文确实引用 §8 宣布退役之物，成立。(ii)：LoadUnit:201 把 scalar shift-register 规则**全文内联重述**（push/pop 方程、ISS_LAT/L1_HIT_LAT/L2_HIT_LAT 区间内联、负形句 "the reactive s2-on-`l1_hit` form is SUPERSEDED (struck)" 亦在 v2 正文内），并自注 "LQCoreCL §3.13 … is NOT edited here"——"负形规范只寄存将被删除的 LQCoreCL §3.13" 不成立。(iii)：并存系明文计划（Batch 8 硬切换后删）；v1 全文件名在 §8 删除行外共 17 站实测（LSQ_Block 3、LQCoreCL 5、SQStoreCL 4、LSQParentCL 2+1、StoreSetCL 2），几乎全为 I7 **强制**的 delta 引用。
- 反证尝试: (i) 可辩护读法：§8:700 意谓"退役 v1 的 non-strict **机制**、保留 v2 的 strict/non-strict 预测两态"——但 :700 的字面（non-strict StoreSet → strict mode）与 :432 的 "strict and non-strict both wait" 无法同真，字面矛盾坐实。(ii) 已推翻。(iii) 删除悬置系明文 deferred，非隐性失效；但 cutover 删 v1 后，I7 要求的 17 处 §7 引用将全体悬空——后果已知而未处置，属维护债非当前语义歧义。
- 结论: (i) 1 处宣布退役对象被 ≥4 处活文引用（I17/I1/W2/C_MA）坐实；(ii) 推翻；(iii) 自洽处置成立、悬置属计划内——整体降 Major（读者无法仅凭 §8 判定 non-strict 存废，其余可判）。

---

### G6 — 判定: 确认(降级为 Major)

- 核对路径: 全 15 份 LSQv2 文件实测（命令：`grep -oP '~~' f | wc -l`（÷2 取对数）；`grep -cP 'RULED|was ruled|[Ss]truck|SUPERSEDED|flagged, not taken|Batch [0-9]' f`）；抽查判定处 Block:19、Block:65、Parent:14、Parent:86(W4a)。
- 统计表（strike=完整 `~~…~~` 对数；verdict=裁决叙述词命中行数；密度=每 100 行；可判定性=抽该段能否仅凭本文确定现行规则）：

| 文件 | ~~对 | 裁决词行 | strike/100行 | verdict/100行 | 可判定性 |
|---|---|---|---|---|---|
| LSQv2_LSQParentCL_SubBlock_Spec.md | **79** | 72 | **24.5** | 22.3 | 可（:14 双strike均有现行替代句） |
| LSQv2_PhysicalStoreQueue_SubBlock_Spec.md | **61** | 30 | 15.0 | 7.4 | 可 |
| LSQv2_Block_Spec.md | **55** | **75** | 6.5 | 8.8 | 可（:19、:65） |
| LSQv2_MergeBuffer_SubBlock_Spec.md | **52** | 65 | 20.7 | **25.9** | 可 |
| LSQv2_VirtualStoreQueue_SubBlock_Spec.md | **37** | 27 | 10.7 | 7.8 | 可 |
| LSQv2_LoadUnit_SubBlock_Spec.md | 30 | 35 | 9.4 | 11.0 | 可 |
| LSQv2_VirtualLoadQueue_SubBlock_Spec.md | 29 | 14 | 13.5 | 6.5 | 可 |
| LSQv2_VectorLSQ_SubBlock_Spec.md | 24 | 34 | 9.2 | 13.0 | 可 |
| LSQv2_StoreUnit_SubBlock_Spec.md | 23 | 30 | 7.1 | 9.3 | 可 |
| LSQv2_LoadQueueReplay_SubBlock_Spec.md | 23 | 50 | 8.2 | 17.9 | 可 |
| LSQv2_TestbenchInjection_Spec.md | 11 | 16 | 5.8 | 8.5 | 可 |
| LSQv2_LoadQueueRAR_SubBlock_Spec.md | 7 | 16 | 3.5 | 8.0 | 可 |
| LSQv2_LQSupport_SubBlock_Spec.md | 7 | 9 | 3.8 | 4.9 | 可 |
| LSQv2_LoadQueueRAW_SubBlock_Spec.md | 5 | 17 | 2.1 | 7.3 | 可 |
| LSQv2_StoreSetCL_SubBlock_Spec.md | 2 | 18 | 0.8 | 7.3 | 可 |

Top5（按 ~~ 对数）: Parent 79 / PSQ 61 / Block 55 / MergeBuffer 52 / VSQ 37。Top3（按裁决史密度 strike+verdict/100行）: **Parent (~47)、MergeBuffer (~47)、LRQ (~26)**（Block 绝对量最大但摊薄 ~15）。
- 抽查判定 1（Block:19）: 整行 strike + `[SUPERSEDED by ADR 0043 §2/§6a: ONE VSQ entry per uop …]` 内嵌现行规则——仅凭该段可定。抽查判定 2（Block:65）: strike 象限句 + `STRUCK (…NOT equivalent…) … sign-of-subtraction MSB form above is the ONLY permitted comparison`——否定被注记反转，可定。Parent:86(W4a)、Parent:14 同型（strike 均伴随替代句）。
- 反证尝试: 全部 strike 都带 STRUCK/SUPERSEDED/替代句伴随（模板 TPL:377 B.3 "keep the old text struck … do not silently rewrite" 的纪律被执行），"读者无法确定当前有效规则"在抽样中**不成立**；真实成本是 §7/§8 三分之一篇幅为审计叙事、违反 TPL Appendix C item 12（"No change-history narrative"，TPL:408）——但该清单未被任何 LSQv2 文件引用（grep 'Appendix C' 于 15 文件 = 0）。
- 结论: 密度数字与 Top5 坐实（Parent 79 对、24.5/100 行为全集合规极值），但"无法判定有效文本"经两处抽查被否——降级 Major（可维护性/审计污染，非正确性阻断）。

---

### G7 — 判定: 确认(降级为 Major)

- 核对路径: BS/LSQv2_Block_Spec.md:30（Variant B 声明 + 偏差 (a)(b)(c) + "as-is, including its §6/§8 shape … Template Appendix A item 8"——注：该声明在 §0 :30，指控所称"约 13 行"实为 :13 自包含句，行号偏移 17）, :474（§5 memoryType）, :527（§6 End-to-end Flows）, :531（§6 内 Delegation note M-16 "this spec carries no §6 Control FSM section … the one real FSM is the parent's recovery FSM"）, :596（§7 Gate）, :689（§8 v1 Delta）, :837（§9）；TPL:334–336（Appendix A item 6 "No §5 Data Flows / §6 FSM unless the sub-block owns an FSM"）, TPL:339–342（item 8 "§6 Test Obligations … §8 Open Items … §5/§6 Data-Flows/FSM of Variant A are dropped"）, TPL:398–404（Appendix C items 7 "§5 replays every scenario" / 8 "FSM: complete transition table"——确要求 Variant B 丢弃的节）；grep 'Appendix C|checklist' 于 LSQv2_*.md = 0 站。
- 原文事实: Block 实测结构 §5=memoryType、§6=End-to-end Flows（即被丢的 Data-Flows 内容）、§7=Cutover Gate、§8=v1 Delta（非 Open Items）——与 :30 同一行内自书的两语（偏差 (b) "§§1–9 do not map 1:1" 与 "follows Variant B **as-is, including its §6/§8 shape**"）直接自相矛盾；12 份子块反而按 B 形（§6 Test/§7 Delta/§8 Open，实测 RAR 标题 :150/:170/:199）。
- 反证尝试: (1) "as-is" 句可读为仅约束子块集合——但同句主语是 "The set follows"，而偏差 (b) 主语是 "Block §§1–9"，同行两读互斥，矛盾坐实为文字级。(2) "FSM 全靠外包与自包含互相消耗"——被 :531 显式 delegation note（有理由、点名唯一 FSM 的 home 在 parent §4.2/state_recovery）+ :13 自包含定义（"stated here **or in one of the 14** sub-block/injection specs"）双重化解：外包不违背其自包含定义。该子指控推翻。(3) Appendix C 子指控落空：清单确实内嵌 Variant-A 假设（items 7/8/14），但 LSQv2 集全篇未引用之，不构成规范集内部缺陷——此半项推翻（属模板自身问题）。
- 结论: :30 单行自相矛盾 + Block §§5–9 与 Variant B 名义形制错位坐实（约 3 站互指）；FSM 槽位外包系已声明有据的处置——降级 Major。

---

### G8 — 判定: 确认(降级为 Major)

- 核对路径: BS/LSQv2_TestbenchInjection_Spec.md:29（verbatim "this file is the **sole external producer spec** for all of them, so a sub-block that finds a §6 scenario unconstructible … has found a defect **here**"——指控引语精确命中 :29）, :54（pbmt_map 唯一定义行）；反向引用实测："TestbenchInjection" 计数 PSQ/VSQ/VLQ/VectorLSQ/StoreUnit/RAW/LRQ/LQSupport = 0/0/0/0/0/0/0/0（"TB §" 形态亦全 0；引用者仅 Block 4、RAR 3 含 §6:152、MergeBuffer 3、Parent 1）；Block:490–:496（§5.2 "classify(paddr, pbmt) with pbmt ∈ {PMA(00), NC(01), IO(10)} from the PTE (Svpbmt; carried in the DTLB response path)"）。
- 原文事实: 八文件 §6 对 TB 的具名反向引用数为 0，TB 完备性主张（"Every injection surface the sub-blocks' §6 tests consume is declared here"）无任何双向 join 校验（§7 sweep (e)/(g) 只覆盖 Block 自身链接与 publication 表）——坐实。pbmt_map **并非全篇未定义**：TB:54 给出一行式契约（匹配式 "the TB MMU walker returns the given PBMT value in translate_result for matching translations"，键为 `vaddr_or_pte_tag`）——"未定义"指控字面不成立；但键的匹配宽度（页对齐？前缀？冲突优先级？）全篇确无规定，Block §5.2 只定 PBMT 语义、不涉注入匹配。
- 反证尝试: 子块 §6 大量使用 "TB responder/TB-served" 非具名措辞（Block §1:104 等），说明注入服务在正文以惯例而非链接存在；"唯一规范来源"效应限于注入面（DUT 外），不污染功能规则本身。故"0 反向引用"为真实结构缺陷、pbmt_map 为 under-specified 而非 missing。
- 结论: 具名 "sole external producer" 命中 :29、0/8 反向引用坐实、pbmt_map 存在一行定义但匹配式欠定（1 站）——降级 Major。

---

## 总判

| 项 | 判定 | 一句话 |
|---|---|---|
| G1 | 确认(降 Major) | 倒置真实（:280 vs :288/:301/:302；Parent:26 vs :62/:81）但分工可由 :280/:439/:301 碎片拼出，H11 证明会坏、未证明不可裁 |
| G2 | 确认(降 Major) | write_addr 0 普查行坐实、四句式互斥 4/4 命中，W0 按字面不可满足，:286 提供自洽读法 |
| G3 | **确认(Blocker)** | Gate 3 被 :615/:639 当前提而全集合无定义、"gate suite completes" 自假、"(W1–W21)" 区间与 38 行实表差集确含幽灵 W1；W19b 子项过强 |
| G4 | 确认(降 Major) | §302×4、ADR§2.3×8、§110、§3.10、§9.2×12 文件、Block:519/593/§2:134 行号断言全假坐实；testplan/I8、CONTEXT.md、g-V1 三点推翻 |
| G5 | 确认(降 Major) | (i) non-strict 退役句被 ≥4 活文反证；(ii) 推翻（LoadUnit 内联重述全部规则）；(iii) 计划内悬置非缺陷 |
| G6 | 确认(降 Major) | 密度 Top5 Parent79/PSQ61/Block55/MB52/VSQ37 实测成立；两处抽查现行规则均可仅凭该段判定 |
| G7 | 确认(降 Major) | :30 同行自相矛盾 + §6/§8 形制错位成立；FSM 外包有 :531 显式宣告与据；Appendix C 未被任何文件引用（该半项推翻） |
| G8 | 确认(降 Major) | 0/8 反向引用与 verbatim :29 引语坐实；pbmt_map 有一行定义（TB:54），"全篇未定义"改判"匹配式欠定" |

应丢弃/勿再引用的指控子项：
1. "block_testplan 被 I8 当前提且 15 文件缺失即违规"——I8 明文排除 testplan 且自标 PENDING（Block:79）。
2. "CONTEXT.md 不存在"——存在（7 份，含 docs/superpowers/o3_execute/CONTEXT.md）。
3. "g-V1 是幻影 closed-flag id"——ADR 6 次出现。
4. "负形规范只寄存 LQCoreCL §3.13"（G5(ii)）——LoadUnit:201/:229–:231 全文内联。
5. "W19b 无 Block 对应行 = 矛盾"（G3 子项）——§3.6:423 存在且 :638 措辞限于 "port row"，Parent:84 自洽。
6. "裁决史导致无法判定有效规则"（G6 定性半句）——抽样全部可判定，只可诉密度/审计成本。
7. "parent ~13/:17 行自包含 vs 权威排序倒置"（G1 子项）——实位于 :9/:22，且两语不互斥。
