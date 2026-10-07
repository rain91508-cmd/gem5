# A1 — LSQv2_Block_Spec.md 评审（保真度 / 一致性 / 清晰性）

- **评审对象**：`src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md`（720 行，基线 `eabc1d9e62`）
- **权威源**：ADR 0043（Status：Accepted，§1–§19 全部已实施、零 open flag）+ `plans/2026-10-03-plan-set-lsq-v2-refinement.md`（Rev S3；其 vector 部分已被 ADR 0043 取代）
- **骨架**：`_TEMPLATE_CL_Block_Spec.md`（§0 概念+不变量 → §1 接口 → §2 状态 → §3 功能 → §4 时序 → §5 出域 → §6 FSM → §7 参数 → §8 CL 约定）
- **方法**：全文通读；对 ADR §1–§19 逐条判定；对遗留术语、`seqnum`、章节自引用、相对链接做 grep 审计；与其余 14 份 `LSQv2_*` 子块规格做 §1 接口表与标题级交叉核对（未读全文）。
- **只读约束已遵守**：除本报告外未新增/修改任何仓库文件。

---

## 1. 裁决覆盖矩阵

判定口径：**已落地** = 机制在本文件 normative 文本中可查且有唯一归口；**部分落地** = 提到了但缺必要的一半（契约 / 测试义务 / 端到端分支 / 命名）；**未落地** = ADR 要求归属本文件而本文件没有；**矛盾** = 文本与已生效裁决相反。**N/A（无 Block 站点）** = 裁决本身把机制分给子块规格，且本文件正确登记为 cross-ref。

| # | 裁决（ADR 0043） | 判定 | 本文件证据锚点 | 备注 |
|---|---|---|---|---|
| §1.1 | instruction → uop → flow → cflow 分层；cflow **按 64B line 成员资格**合并（非地址连续） | 已落地 | §0 `Cflow` 行 L33；§1 范围 L87；§6.4a L521 | "by **line membership**, not address contiguity" 明文 |
| §1.2 | bank 几何 = `VLENB`；`bankaddr = log2(64/VLENB)` 位；line offset = n + VLENB·bankaddr | 已落地 | §0 `Cflow` L33；§2.1 `VLENB` L145 / `BankAddrW` L151 | 见 m-2（宽度未走 §2 单一来源） |
| §1.3 | 同 line 同 bank 不同 bankaddr 时**再切分**；cflows-per-(uop,line) = max bank multiplicity；最坏 = flow count | 已落地 | §0 `Cflow` L33；§7 MC-9 split law L546 | 含对抗式断言，强于 ADR 要求 |
| §1.4 | One beat per cflow；load 侧对称、返回 beat 按反 bank_map 散射 | 已落地 | §0 `Cflow` L33；§3.5(c) L370；§6.4 L513 | |
| §1.5 | B-6/Q-2 操作数集走 execute 端口并由 ReadOperand Phase A 读；**禁止 dispatch 时读寄存器** | 已落地 | §3.5(a) 端口表 L355-356 + `VecLSQUop` 说明 L341 | "VectorLSQ never reads a register" 明文 |
| §1.6 | 重放从 **LRQ entry 已解析地址**重翻译/重查；操作数组不重读 | 已落地 | §3.5(a) two replay kinds L366；§6.1 L486 | |
| §2.1 | PSQ **空闲表管理**；dispatch 预留 `nsLsElem`；STA 分配 `psLsElem` 并释放 `nsLsElem − psLsElem` | 已落地 | §0 `PSQCredits` L39、I1 L63；§2.2 PSQ L165 / PSQCredits L167；§6.2 step1-2 L491-492；§6.4a step2 L521 | |
| §2.2 | `nsLsElem`：scalar **store = 2**、scalar load = 1（§15 R4） | 已落地 | §0 `Flow` L32 / `nsLsElem` L37 / I1 L63 / I15 L77；§1 L87；§2.6 L227；§6.2 L491；§7 L562 | `grep "nsLsElem = 1"` = 0，历史缺席缺陷已修复 |
| §2.3 | masked-off / 跳过 flow **零分配**；marker bundle 与 born-`vec_inactive` 作废 | 已落地 | §0 `Flow` L32、I1 L63；§7 L545 / L661 | 残留项仅在作废表/strike 语境 |
| §2.4 | store-side B-mechanics：`dest_vec_reg` 走 MB `alloc_slot`；`VStdEntries`；uop 表有界、接纳折回 W1 echo | 已落地 | §3.5(a) `dest_vec_reg` L332；§2.2 `VStdEntries` L170 / `VecUopEntries` L171；§3.5(a) `entry_id` L330 | |
| §2a | 排空按 **VSQ 程序序**；单 VSQ 内 K = `DcacheWritePorts`；`storesInFlight` 数已分配 cflow entry | 已落地 | §2.3 `DcacheWritePorts` L205；§6.2 step5 L495 | |
| §3 | 年龄键 = **VSQ id + 预算年龄矩阵**；PSQ entry 携 VSQ id；同 VSQ cflow 成链，链头在 VSQ entry | 已落地 | §0 `VSQ id (age key)` L40；§3.6 L379；§6.4a L521 | VSQ §1.3 确有 `age_matrix` 导出 |
| §4.1 | 统一 forwarding key = {line PA, 64-bit bitmap}；覆盖 = requested ⊆ bitmap；single-entry youngest | 已落地 | §2.1 `BytePresentW` L152；§4 row10 L411；§7 L546 | |
| §4.2 | **intra-uop guard**；站点按 G-5 收窄为 forward CAM + RAW P1（剔除注册资格） | 已落地 | §0 I16 L78；§8 G-5 行 L697；§7 L546 | 与 ADR §14 G-5 一致（两站点） |
| §4.3 | RAW 行粒度（每 cflow 一 payload 槽）；不合并 ⇒ `C_SMF` | 已落地 | §2.2 RAW 行 L162；§6.2 step2 L492；§0 I17 L79 | |
| §5.1 | ORB = PSQ smart extension：空闲表 + 链表、按年龄排 | 已落地 | §0 `ORB` L50；§6.4a step4 L523 | |
| §5.2 | 缺地址/数据的 entry **倾向留下**；oldest-best 提升；新 issue 可把 youngest PSQ entry 置换入 ORB | 已落地 | §0 `ORB` L50；§0 I18 L80 | |
| §5.3 | **完全双向 swap（含 addr-ready eviction）** | 已落地 | §0 `ORB` L50；§6.4a step4 L523；§7 L546 | |
| §5.4 | 正确性柱 = **可见性前沿**；ORB 永不转发、永不翻译 | 已落地 | §0 ORB L50 / I18 L80；§6.4a step4 L523 | |
| §5.5 | reader-guard（含 LFST walk 站点） | 已落地 | §0 I18 L80（六类站点）；§8 g-PE 说明 L646 | 与 StoreSetCL 的"九站点"计数口径差异同 ADR 正文 |
| §5.6 | free counter init = PSQ + ORB entries | 已落地 | §2.2 `PSQCredits` L167；§2.6 L235 | |
| §6 | NSQ **vector-only**；按 VSQ 序提升；STA+STD 双半同升；VLD-NSQ 撤回 | 已落地 | §0 `NSQ` L51；§2.2 `NSQSize` L168；§4 row3 L404；§6.4a step1 L520 | 背压 = I1 接纳合取的否定式 |
| §6a.1 | VLQ = **per-uop** 账本；取缔 per-flow range 与整段标记 | 已落地 | §2.2 VLQ 行 L160；§0 `~~Range~~` L61 | |
| §6a.2 | LRQ = per-cflow 物理结构（scalar-uniform），generation 时分配、completion 时释放、乱序 | 已落地 | §0 I12 L74；§2.2 LRQ 行 L163；§6.1 step4 L485；§6.4 step3 L514 | 与 LRQ §3.1 一致 |
| §6a.3 | LRQ-full 在**源头**阻塞 generation；无 load NSQ / load ORB；`LRQSize` 独立（I12 tie 作废） | 已落地 | §0 I12 L74；§2.2 L163；§2.6 L241 | |
| §6a.4 | MDP/顺序门 **per-uop**；MB 形状不变；per-uop `create_vec_load` | 已落地 | §6.4 step3 L514；§3.5(b) L368；§7 L546 | |
| §7.1 | PSQ entry **单地址**；取缔 `paddr2`/`cross` | 已落地 | §0 Cross-line L56；§3.4 L306；§8 L661 / L686 | 仅作废语境出现 |
| §7.2 | **向量非对齐 raise**（取代 F-61/F-62 方向；UQ 由 §15 R4 删除） | 已落地 | §1 in/out-of-scope L87 / L105；§4 row11 L412 | |
| §7a | `nsLsElem` / `psLsElem` 命名 | 已落地 | §0 L37-38；§2.1 `NsLsElemW` L149 | |
| §8.1 | D-1=B：一条指令一个 ROB entry；`rob_idx` 非 uop 唯一 | 已落地 | §0 `Uop` L34、`uop_id` L41；§3.5(a) #3 L346 | |
| §8.2 | R1 head-early per-uop drain（活性来源；关 B-3 死锁） | 已落地 | §0 I4 L66；§6.2 step4 L494；§6.4a step5 L524 | |
| §8.3 | R2 drain-then-trap；`vstart = uop_idx·(VLEN/EEW) + elem`；owner = VSQ head walk（§17 g-13） | 已落地 | §6.4a step5 L524；§8 g-13 行 L644 | owner 未旁置，明写"其它结构不得计算" |
| §8.4 | R3 post-vstart cancel + vstart 三例语义 | 已落地 | §0 vstart 三例 L59；§6.4a step5 L524；§6.6 L532 | 三例齐备（含 interrupt mid-drain） |
| §8.5 | STD uop-granular + per-cflow 路由；STD-before-STA 暂存 ORB | 已落地 | §3.5(c) L370；§6.4a step3 L522 | |
| §9 | vector store 取 LFST entry，**CSR 门控**、per-uop；load SSIT 仍按 PC | 已落地 | §2.3 vector-store LFST enable L213；§4 row15 L416 | 见 M-6（兄弟件口径落后） |
| §10.1 | **VSQ-only** barrier placeholder（无 PSQ 槽/信用，不进 NSQ/ORB） | 已落地 | §0 L60；§6.5 L528 | |
| §10.2 | 六条 companion（含 `barrier_processed`、双前沿保持、drain 门、scalar-only、rl/aq 保留真 PSQ entry） | 已落地（setter 状态除外） | §6.5 L528 六条齐全；§0 L48；§3.6 L385 | 见 B-1 |
| §10.3 | VSQ-id 前缀前沿取代 PSQ-position 前沿 | 已落地 | §0 `VSQ-id frontiers` L48；§0 I17 L79；§2.6 L242 | |
| §10.4 | AMO-DRAIN（scope AMO+LR+SC、`aq_class`、复用 `C_ST`、RMW 一次） | 已落地 | §6.3 L500-508；§0 I17 L79 | |
| §10.5 | AMO 机制包 C-2/C-3/C-4/C-6/C-7/C-8/C-9/C-10/C-11/C-12 | 已落地 | §3.6 首条 L376；§6.3 L508；§5.3 表 L469 | `atom_w` / addr_misaligned / NC fault 均在 |
| §10.6 | G-5/G-6 retention package（拒绝 XS NoSpec+BlockBack；aq-disable timing 保留并记 delta） | 已落地 | §6.5 L528；§8 L661 | |
| §11.1 | TLBI stale-on-entry + epoch；三大结构 housing；`tlbi_sync_comp` | 已落地 | §6.7 L536；§3.3 L302 | |
| §11.2 | violation register class-pending bits（A-21/HD-1） | 已落地 | §3.6 L388；§4 row3 L404 | |
| §11.3 | CBO = 真 PSQ entry；FENCE 与 CBO 从不在同一 VSQ entry；无地址 CBO 仍 VSQ-only | 已落地 | §3.1 L293；§6.2 step1 L491 | |
| §11.4 | scalar misaligned：line 内原生 / 跨行（由 §15 R4 改为双 cflow） | 已落地 | §0 Cross-line L56；§3.4 L306；§4 row12 L413 | UQ 删除后的正确形态 |
| §11.5 | admission = VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)（信用沿取） | 已落地 | §0 I1 L63 / NSQ L51；§2.6 L227；§6.4a step1 L520 | |
| §11.6 | cflow translate Nack = **entry-driven retry** | 已落地 | §6.4a step2 L521；§6.7 L536 | |
| §11.7 | `fu_early_complete` entry-deduped（`early_fired` bit） | 已落地 | §7 L546 | 机制 home：LRQ §3.7 |
| §11.8 | credit-metered sizing：无指令级 PSQ 约束；PSQCredits ≥ MaxFlowNum；LRQ ≥ MaxFlowNum；MB ≥ 8；RAR/RAW 吞吐旋钮 ≥ 2 | 已落地 | §2.6 L227-233 | |
| §11.9 | parent publication table：`rob_head` + `tlb_walk_done` + `mb_free_count`；`st_data_ready_vec` RETIRED | 已落地 | §3.6 L378；§3.6 retired 段 L386 | 退役说明含"勿与第五前沿混淆"的消歧，好 |
| §11.10 | exec-context `vec_exec_context(tid, mb_index, vma_mask, old_vd)` | 已落地 | §3.6 L377；§6.4 step2 L513 | |
| §11.11 | per-uop `create_vec_load`（uop k 的 bitmap 满即发）+ per-uop scoreboard bit | 已落地 | §3.5(b) L368；§6.4 step4 L515 | |
| §12 R1 | `sq_snap` = **pre-own-reserve** VSQ 前沿（破 AMO-DRAIN 环、证明空窗口） | 已落地 | §0 `sq_snap` L47；§6.3 L502-506；§8 L610；§7 L548 | 含"证明而非断言"的两条前提 |
| §12 R2 | PSQ 独占 `PSQCredits`；parent 无 FF、组合读 | 已落地 | §0 PSQCredits L39；§2.2 L167；§2.6 L235；§7 sweep(b) L580 | 四 mutator 齐全 |
| §12 R3 | LRQ 在 **generation** 分配；s3 `enqueue` 仅 fate 边 | 已落地 | §0 I12 L74；§8 L613；§7 L550 | 句柄部分见 B-2 / m-4 |
| §12 R4 | VSQ RETIRE ≠ FREE/DEALLOC；retire 不清 `allocated`；slot 保留至 fully-drained | 已落地 | §0 `canWB` L58；§6.2 step4/6 L494/496；§7 L551 | 与 VSQ §3.2/§3.3 一致 |
| §13 R5-a | 可见性条件统一（既非 PSQ-resident∧check-complete 也未排空），**包住 addr-ready** | 已落地 | §0 I18 L80；§0 frontiers L48；§6.1 step4 L485 | |
| §13 R5-b | RAW 注册/释放键 = visibility；load **完成不再被门**；row-6b park 删除 | 已落地 | §0 I18 L80；§6.1 step5 L486；§6.4 step3 L514；§8 L661 | 三处一致地 struck |
| §13 R5-c | **R1 AMENDED**：store 退休需 PSQ-resident ∧ check-complete；ORB-resident 占住 ROB head ⇒ 按程序序压住年轻 load | 已落地 | §0 I4 L66 / R1-amended L49；§6.2 step4 L494；§6.4a step5 L524 | |
| §13 R5-d | ORB-no-drain 活性不变式（ORB 无 D-Cache 口；提升是唯一通路；monotone） | 已落地 | §0 I18 L80；§6.4a step4-5 L523-524；§7 L559 | |
| §13 R6 | `SEGMENT ∧ nf = 0` 硬 raise | **部分落地** | 仅 §7 测试义务 L565 + §8 引述；§3.5(a) 契约断言列表 L343-347 无此条 | ADR 指定站点是 VectorLSQ §3.1 #1；但 §3.5(a) 是本节 uop 契约权威，宜同步一句 |
| §14 G-1 | 第三个 fire 站点（PSQ §3.9 新鲜 epoch 结果）+ `has_exception` 空完成豁免 | 已落地 | §6.4a step2 三 fire L521；§6.2 step4 L494；§7 L555；§8 L694 | 含"每 (cflow, epoch) 一次、替换而非重复" |
| §14 G-2 | `StoreToDCacheReq` 增 `VLENB`-wide beat + bank map；D-Cache 数据宽度对齐 `VLEN` | 已落地 | §2.1 `ElemDataW` L153；§2.3 L211；§3.1 L279-280；§7 L557 | |
| §14 G-3 | 第四前沿 `retire_ready`；parent 发布，VSQ walk AND 自身 `executed` | 已落地 | §0 frontiers L48；§3.6 L378-384；§2.6 L236；§8 L696 | 含"不得与 visibility 合并"的提醒 |
| §14 G-3 AMEND | SETTLED ESCAPE（drained/freed/retired 出集合）+ "drained ⇒ freed" 事实单一归口 | 已落地 | §0 frontiers L48；§2.6 L236；§3.6 L381；§6.2 step6 L496；§6.4a step5 L524 | 散点齐全、口径一致 |
| §14 G-4 | RAR 生命周期归 RAR 自身；`rar_reg` 删除 | N/A（无 Block 站点） | §8 L704 登记为 family 机制 | 与 §17 g-L13 一致（LRQ 侧已删） |
| §14 G-5 | I16 站点集 = match sites only | 已落地 | §0 I16 L78；§8 L697 | |
| §14 G-6 | nuke = squash + refetch（新动态实例）；"存储 VA 重放"只限 live-entry 重放 | 已落地 | §3.5(a) L366；§6.1 step5 L486；§6.4 step3 L514；§7 L559 | |
| §14 G-7 | `tlb_walk_done` 双载体：per-request `tlb_hint_id`（C_TM）+ 每 tid epoch LEVEL（stale re-arm） | 已落地 | §3.3 L302；§3.6 G-7 段 L382；§6.7 L536 | 与 LRQ §2 `tlb_hint_id` 字段一致 |
| §14 G-8 | `promoted(block_ref)` 折入 visibility；`C_SMF` = drain ∨ visibility | 已落地 | §0 I17 L79；§3.6 L379 / L387；§8 L700 | phantom `promoted()` 在本文 0 次 |
| §14 G-9 | ORB data-only entry 不新增扣减（自已预留池取） | **部分落地** | 仅 §8 L704 一句 "G-9 stands unchanged"；§2.6 自称完备的"四 mutator"清单 L235 未列此规则 | 机制 home 在 PSQ §3.0/§3.2，但 §2.6 宜加一行引述 |
| §14 G-10 | credit return 由 PSQ 计算、`redirect_clean` 不带 `credit_return` 字段 | 已落地（§15 R1 后形态） | §0 PSQCredits L39；§2.6 L235；§8 L620 | 正确区分 not-yet-STA / 已 STA 两种 return |
| §14 G-11 | load uop record 在 `execute_vec_load` accept 释放 | 已落地 | §2.6 L239；§6.4a step2 L521；§7 L558；§8 L701 | store/load 两条均已明示 |
| §14 G-12 | 向量 uop 顺序标记载于 parent 的 Q-5′ 待决表（含 load 侧 identity 解析的 latch） | 已落地 | §3.6 G-12 段 L383；§6.4 step3 L514 | 与 §16 g-L15 合并后口径统一（但见 B-2） |
| §14 G-13 | 跨行 store 高侧 Nack / `xhold` | **已作废且登记正确** | §0 Cross-line L56；§8 L704 | ADR §15 R4 已取代，本文明示"勿再引入 pipeline half" |
| §14 R4 AMEND | 无别名靠**环距离界**（`span < VSQSize/2` + hard assert），非 free rule；generation tag 为架构备选 | 已落地 | §0 I19 L81；§0 predicate 行 L57；§6.2 step6 L496；§7 L564 | 见第 3 节架构师清单 #3 |
| §14 R3 AMEND | `generation_alloc` 返回 `lrq_idx`（组合、D1 纪律） | **部分落地** | §8 L627 仅作 need 陈述且与 H10 混写 | LRQ §1.1/§3.1 已正确落地；见 B-2 / m-4 |
| §14 F1-B / [g-22] | RAW fire = once per **(cflow, epoch)**（非 sticky） | 已落地 | §6.4a step2(iii) L521；§7 L555；§8 L628 | |
| §15 R1 | PSQ 计算 cancel return（覆盖 G-10 的 VSQ-computes 表述） | 已落地 | §0 PSQCredits L39；§2.6 L235；§8 L620 | [g-20] 随之关闭 |
| §15 R2 | **零参与** load uop 空完成（无内存访问直接 complete） | **部分落地** | §8 L612 / L621 双表陈述 + §7 L561 义务；但 §6.4 step4 L515 的完成触发仍是 "bitmap 满" | 见 M-2 |
| §15 R3 | `DTLBPorts = 7`（requester census） | 已落地 | §2.3 L206；§2.6 L240；§8 L622 | 见第 3 节架构师清单 #2 |
| §15 R4 | 跨行 scalar store = **两个普通 cflow**；UQ 删除；scalar `nsLsElem = 2` | 已落地 | §0 Cross-line L56 / Flow L32 / nsLsElem L37 / I1 / I15；§1 L87 与 L105；§2.1 `ReqTagW` L130 及注 L135；§3.4 L306；§4 row12 L413；§6.2 L491-492；§7 L562 | [g-6]/[g-12]/F-62 by construction 关闭 |
| §15 R5 | G-11 的作用域仅 VectorLSQ `uops[]`（LoadUnit coalesce record 生命周期不变） | 已落地 | §2.6 L239；§4 row13 L414；§8 L624 | |
| §16 g-P5 | PSQ drained 事实经**新 parent W-row** 路由到 VSQ FREE/DEALLOC | 已落地（登记 + 交叉引用） | §3.6 L381 / L384；§6.2 step6 L496；§8 L646 | parent W20 已实现 |
| §16 g-1 / g-P6 | pacing 三处联动：`FlowIssueRate=1` / LRQ alloc_width=MaxFlowNum / LQSupport 同 | 已落地 | §2.3 `FlowIssueRate` L212；§7 L569 | I12 no-cycle 前提已闭合 |
| §16 g-15 | element→cflow map builder = **StoreUnit STA** | 已落地 | §4 row12/13 L413-414；§6.4a step2/3；§8 L641；§7 L570 | VectorLSQ row13 同步改写为 NOT builder |
| §16 g-16 | 新 parent W-row W4a 承载 entry-driven translate re-issue | N/A（无 Block 站点） | §8 L646 登记 | parent 侧已加行 |
| §16 g-PE | `reader_guard` PSQ 内部；tag idx = VSQ id / epoch / guard 三机制辨析 | 已落地 | §0 I18 L80；§8 L646 | |
| §16 g-L15 | `mb_index` + 向量 `lq_idx` 挂在 `execute_vec_load` 上 | 已落地 | §3.5(a) 端口行 L355 + 说明 L358-360；§8 L637 | 见 B-2（§8 旧行与之矛盾） |
| §16 g-cc-split | 跨行双标签为普通标签 ⇒ `DTLBPorts = 7` 成立 | 已落地 | §2.3 L206；§8 L646 | |
| §16 g-V6 / g-V7–g-V10 / g-L11 / g-L13 / g-L14 / g-P4 / g-P7 / g-V4 / g-V5 | 由子块承载 | N/A（无 Block 站点） | §8 L646 census note；其中 g-L11 独立行 L638 | g-L11 第五前沿在本文完整定义 |
| §17 g-2 / g-3 / g-4 / g-V3 / S1a | `ORBSize=PSQSize/4`；`NSQSize=MaxFlowNum`；`VecUopEntries=uopNum_max`；`MaxThreads=1` 明值；VLEN tier 公式 | 已落地 | §2.2 L166 / L168 / L171；§2.1 MaxThreads L131；§2.2 tier 表 L177-193；§2.4 L219；§2.6 L230；§7 L567 | 见 M-5（tier 断言与 §2.4 冲突） |
| §17 g-22 | StoreSet 四 size + XS/gem5 溯源 | 已落地 | §2.2 L172-175；§2.6 L231；§7 L568 | §2.1 `SSID` 行已配平 |
| §17 g-P9 | `UNIT_STRIDE_WHOLE` 增 `EEW = 64` domain | 已落地 | §3.5(a) #1 L344；§8 L639 | |
| §17 g-P2 | ratify `updateLFST` → `mark_store_addr_ready` | **部分落地** | §6.2 step2 L492 仍使用旧名 `updateLFST` | 见 m-5 |
| §17 g-18 | `barrier` 字段加宽 v1 frozen `execute_store_addr` 批准 | 已落地 | §3.1 L260；§7 L571；§8 L640 | |
| §17 g-frag1 | `ReqTagW` 保留死 bit | 已落地 | §2.1 `ReqTagW` L130 + 注 L135；§7 L572；§8 L642 | |
| §17 g-21 | `test_frontier_monotone.py` 作为证明义务 | 已落地 | §7 L556（五前沿含 settled escape 与 `data_ready` 独立性） | |
| §17 g-testplan | 15 份 testplan **推迟**到各批次 | 已落地 | §4 note L421；§7 L573 | 判为"已裁决的推迟"而非未完成 |
| §18-1 g-9 | CSR 身份 = `slvpredctl.VEC_LFST_ENABLE` bit 9（`0x5C2`），reset 0 | 已落地 | §2.3 L213 | 兄弟件落后（M-6）；§7 状态标注矛盾（B-1） |
| §18-2 | `accept_vec_uop` 命名约定（local port name vs parent W-row route name） | **未落地** | 本文仅旁附带过（L209 / L215），无约定陈述 | ADR 指定 VectorLSQ §8 #7；但本文是 set 的词汇权威，宜存一条 |
| §18-3 g-store-pc-carrier | PSQ 侧重发 `vsq_id`、StoreSetCL 解析 `store_pc` | N/A（无 Block 站点） | 本文无此名；机制 home PSQ/RAW/StoreSetCL | |
| §19 g-7 | `bc_free_sq_entries` = `min(VSQ-free, floor(free_credits / 2))` | **部分落地** | §3.1 L286 公式 + "early-indication only"；缺 `publish == 0 ⟺ rdy()` 契约句与 `test_backward_bus_sq.py` 义务；§7 L584 仍称 open | 见 B-1 / M-3 |
| §19 g-10 | `barrier_processed` 置位者 = parent 现有 rob-keyed ROB-head walk（无 CAM、无表比对） | **矛盾（形态为部分落地）** | 正确形式见 §6.5 L528；但 §0 L48、§3.6 L385、§7 L584 仍称 "ADR 未裁定 / open" | 见 B-1 |

**汇总**：共核对 **78** 条适用裁决。

- 已落地（含 N/A 正确归口）：**69**
- 部分落地：**7** → `§13 R6`、`§14 G-9`、`§14 R3 AMEND`、`§15 R2`、`§17 g-P2`、`§19 g-7`、`§19 g-10`
- 未落地：**1** → `§18-2 accept_vec_uop 命名约定`
- 与裁决矛盾：**1** → `§19 g-10`（三处文本与已生效裁定相反）；另 `§19 g-7`、`§18-1 g-9` 在 §7 的"仍 open"标注亦是矛盾态，并入 B-1

**遗留/作废模型 grep 审计**：`UnalignQueue`（14 处）、`paddr2`（3）、`memory_type2`（4）、`st_data_ready_vec`（6）、`marker bundle/-bundle`（2）、`vec_inactive`（2）、`LRQSize == VLQSize`（2）、whole-chunk splice（0，仅 `UNIT_STRIDE_WHOLE` 模式名 3 处）——**全部位于作废表、struck 行、"there is no …" 否定句或 `~~…~~` 语境，live normative 用法为 0**。
**链接审计**：本文件 38 条相对链接全部命中（sweep (g) 通过）；同类问题只出现在"章节锚点"层（见 M-4）。

---

## 2. 发现清单

### B 级（会导出错误实现）

#### [B-1] §0 L48 / §3.6 L385 / §7 L584 — `g-7`/`g-9`/`g-10` 的 "open vs ruled" 在同一文件内正反并存

```markdown
§3.6 L385：... the same predicate applied to both, not two mechanisms; the flag's producer is `[g-10]`
           (ADR 0043 names `barrier_processed` but not its setter).
§7   L584：**`g-7`, `g-9`, `g-10`, `g-13` remain open** — each is an id whose *mechanism home is another
           spec*: `g-7` (`bc_free_sq_entries`'s published quantity, parent §8), `g-9` (the vector-LFST
           CSR's name/address, §2.3), `g-10` (`barrier_processed`'s setter, VSQ) ...
§6.5 L528：`barrier_processed` ... **[g-10 — CLOSED: RULED by ADR §19.** the setter's producer is the
           parent's rob-keyed ROB-head walk, which resolves the placeholder by the `rob_idx` it already
           carries — no CAM, no map, no new state
```

**为什么错**：ADR §19 已裁定 `g-7` 与 `g-10`，§18 已裁定 `g-9`；本文件三处（§0 前沿行、§3.6 前沿行、§7 间隙登记表）仍记为"ADR 未裁定 / open"，与自身 §6.5 的完整机理、§3.1 的 g-7 公式、§2.3 的 CSR 地址正反对立；而这三处恰是读者最优先读的（§0 是家族词汇权威、§7 是验收清单）。后果有二：若后续批次遵从 §0/§7，`barrier_processed` 永远没有生产者，FENCE 与 aq-load anchor 永久占住 ROB head（挂死）；若有人绕过裁定自行"补一个"，最省事的实现就是 `rob_idx → vsq_id` 的 CAM 或全表比对，正是 §19 g-10 明令禁止的形状。g-7 同理会让后向总线的 quantity 被当作未决而迟滞。

**纠正方向**：把"flag 状态"的唯一口径放在 §7 sweep (f) 的间隙登记表，其余位置只引用不另下判断；§0 L48 的 "The flag's producer is still `[g-10]` …" 改为 "producer = parent 的 rob-keyed ROB-head walk（ADR §19 g-10）"，§3.6 L385 的 barrier 行改为只陈述双前沿谓词并把 producer 指向 §6.5；§7 L584 的 open 列表删除 `g-7`/`g-9`/`g-10`，交叉引用 §6.5 / §3.1 / §2.3 的已裁定形态。并补一条通用规则：§19 之后不得再出现 "ADR names X but not its producer"。

#### [B-2] §8 L627 / §8 L678 — 两处"载体待架构师裁决"的旧行与 §3.5(a) L364 / §8 L637 的已裁定形态冲突

```markdown
§8 L627：| **R3 AMENDMENT (ADR §14, from LOD-2)** — `generation_alloc` returns the `lrq_idx` per cflow ...
         | §3.5(a)'s H10 note names the **analogous** load-side identity-resolution requirement ...
           **This spec states the *need*, not the carrier — the VLQ-export-vs-pending-table choice is flagged** |
§8 L678：| ... **PT-H10 residual:** the **store**-side bridge (`vsq_id_of`) exists; the **load**-side one does
           not (`lq_idx_of` = 0 occurrences set-wide) — §3.5(a)'s H10 note now states the requirement and
           flags the two candidate carriers (VLQ export vs the parent's pending table) as an architect choice |
§8 L637：| **`g-L15` (the load-side identity join)** — `mb_index` **and** the vector `lq_idx` ride the
           dispatch-latched echo on `execute_vec_load` | §3.5(a) ... H10 note (**closed**, the carrier chosen) |
```

**为什么错**：同一文件的 §3.5(a) H10 注（L364）与 §8 §17 表行（L637）已把 load 侧身份桥判为 CLOSED（载体 = `execute_vec_load` payload，并明示"superseded：不加 VLQ export"），而 §8 的 L627、L678 仍把同一问题写成开放选项并推荐"VLQ export 或 parent 待决表"。照 §8 作废表读进去的实现者会额外做一个 VLQ `lq_idx_of()` 导出，与已有端口 payload 形成两个提名者，正是 `g-L15` 要消灭的形态。附带：L627 把 R3 AMENDMENT（LRQ 分配句柄）与 H10 身份桥需求混在同一格，还将已裁定的句柄误写成"仅陈述需求"。

**纠正方向**：L627、L678 的右侧改为一行 supersession note（"已由 §16 `g-L15` 裁定，见 §3.5(a) 与 §8 §17 表行；本节不重开选项"）；L627 单独只讲 R3 AMENDMENT 的句柄形态（`generation_alloc` 组合返回 `lrq_idx`，D1 纪律），H10 身份桥交由 L637 承载。

#### [M-1] §7 L577 vs §3.1 L291 / §6.1 L487 — `seqnum` 禁令与自身两处"权威 retire key"表述互斥

```markdown
§3.1 L291：**Retire key (Q-6, §8.1):** ... the authoritative retire key is `youngest_seqnum`
           (semantically youngest `rob_idx`).
§6.1 L487：`retire_pos` is advisory (Q-6 — the authoritative key is `youngest_seqnum` ≡ youngest `rob_idx`)
§7   L577：**Seqnum ban (set-wide audit):** `grep seqnum` in functional code = 0 matches — seqnum is a
           frozen-signature pass-through only; functional keys are `rob_idx` / VSQ id / ...
```

**为什么错**：L291/L487 把一个名为 `seqnum` 的量写进功能语义（"the authoritative retire key"），与 L292/L577 的禁令（功能键只允许 `rob_idx` / VSQ id / `lq_idx` / `sq_phys_idx` / `(cluster_id, iq_local_id)` / `tid`）在同一叙述里打架。更实际的是 L577 的验收命题 `grep seqnum in functional code = 0 matches` 不可满足：本文件自己有四行 frozen 签名名字里带 `seqnum`（L264/L265/L270/L282），retire key 正是其中之一；照字面执行 sweep 会产生假失败，或反过来被 maintainer 当作"禁令不适用"。

**纠正方向**：L291/L487 改写为"retire 的语义键是最年轻的 `rob_idx`，它以 frozen 端口参数名 `youngest_seqnum` 抵达；任何比较都不得对 `seqnum` 取值进行"；L577 的命题由"grep = 0"改为"没有任何比较 / 匹配 / 指针推进以 `seqnum` 取值为键（frozen 签名上的 pass-through 不算）"，并与 §3.1 对同一事物用同一句话。

#### [M-2] §6.4 step 4 L515 — ADR §15 R2 的"零参与 uop 空完成"在端到端流程里没有分支

```markdown
§6.4 L515：4. On uop completion (bitmap fills — participating = `[vstart, min(vl, vl_eff)) ∩ mask`):
              ONE `create_vec_load` per uop (E4b/Q40) + per-uop-destination vector scoreboard set; the VLQ
              entry frees.
§8   L612：  ... it **completes with no memory access at the `alloc_slot` / `vec_exec_context` edge** —
              ONE `create_vec_load` carrying the undisturbed `old_vd` per the `vta` policy ...
```

**为什么错**：§6 是唯一可执行的端到端叙事，其完成触发只有"bitmap 满"；而零参与（`vstart ≥ vl`，或全部元素被 mask 掉）的情形永远不会有 arrival，正是 ADR §15 R2 判定会 hang 的那个例子。ADR 把机制 home 放在 MergeBuffer §3.2 / VLQ §3.5（两文件确有对应小节），本文件只需 cross-ref；但本文件序言自称 self-contained，且 §8 明确写"§6.4 step 4 fires the completion"——把一个 arrival-only 的边说成已覆盖空集情形。照 §6.4 实现，零参与 uop 会永久占住 VLQ entry 与 uop record，8 条之后 dispatch 楔死。

**纠正方向**：在 §6.4 step 4 加一条并列分支（不改机制）："若参与集为 ∅，则该 uop 不生成 cflow、不分配 LRQ entry，在 `alloc_slot` / `vec_exec_context` 边直接完成（一次携带 `old_vd` 的 `create_vec_load`，按 `vta` 策略），VLQ 标记与 record / VLQ entry 正常释放；MergeBuffer §3.2 + VLQ §3.5 是该机制 home。" 并把 §7 L561 的义务从 cross-check 升级为"断言 §6.4 存在该分支"。

#### [M-3] §3.1 L286 — `g-7` 只落了一半：有公式，缺 ADR §19 的契约句与 named test

```markdown
§3.1 L286：| `bc_contribution` | ... `bc_free_sq_entries[tid] = min(VSQ-free, floor(free_credits / 2))`
           (**RULED, ADR §19 `g-7`** — largest count of further scalar stores admissible; an early-indication
           gate only, since admission itself is §2.6's credit-edge conjunction read on the live `free_credits`) |
```

**为什么错**：ADR §19 g-7 的裁定不是一个数式，而是一条双边契约——"publish == 0 ⟺ 父块的 `rdy()` 拒绝再收一个 scalar store"，并由 `test_backward_bus_sq.py` 断言。本文件给了数量与"早期指示口"的性质说明，却没有契约句，§7 也没有 `test_backward_bus_sq.py` 义务（grep = 0）。缺少等价式，"早期指示口"与"最终闸门"的边界不可测：实现者无法判断究竟允许乐观多收还是必须保守。

**纠正方向**：§3.1 该行补一句 contract（"`== 0` 等价于 parent `rdy()` 不再接收一个 scalar store uop；矢量情形刻意宽松、由 NSQ 吸收，最终闸门是 §3.1 #3 在 live `free_credits` 上的 conjunction"）；§7 增一条 `test_backward_bus_sq.py` 义务，覆盖等价式两侧。

#### [M-4] §0 L48 / §8 L687 — 引用了不存在的锚点 `PSQ §3.1a`

```markdown
§0  L48：... the two consumers that already carry it verbatim are **PSQ §3.1a** and the parent §3.4
         `st_addr_ready_frontier` row.
§8  L687：| the `st_addr_ready` row without the barrier clause (PT-H20 — **PSQ §3.1a** and the parent §3.4
           carried it, Block §0 — the declared vocabulary authority — did not) | ...
```

**为什么错**：PSQ 规格的 §3 小节枚举为 3.0/3.1/3.2/3.3/3.4/3.5/3.6/3.7/3.8/3.9，**没有 3.1a**（有 §3.1a 的是 LoadUnit 与 StoreUnit，§3.2a 的是 LRQ）。这与历史上"三处引用指向不存在的 W6 行"同型：`st_addr_ready` 的 barrier clause 是六条 companion 中较易漏的一条，核对者按图索骥会扑空而失去交叉校验。相对链接层是干净的（38/38），所以这类失误只出现在章节锚点层，伪装性更强。

**纠正方向**：把 PSQ 侧引述改到真实小节——候选是 PSQ §3.8（Ordering frontiers）或 PSQ §3.1（STA write）；修订时须在 PSQ 文件内确认真正承载 barrier hold 的那条，而不是猜。并在 §7 sweep (g)（dead links）旁边加一条 anchor-existence 扫描：对所有外部 "§x.y" 引用做标题级存在性断言（本文其它落地示例：LoadUnit §3.1a / §1.0、StoreUnit §3.1a、LRQ §3.2a 均存在）。

#### [M-5] §2.2 L166 / L184 vs §2.4 L219 — ORB 选型理由与强制的 scaled 配置矛盾

```markdown
§2.2 L166：... the ORB must absorb **one uop's over-reservation** (≤ `MaxFlowNum` cflows) **plus slop** ...
§2.2 L184：| PSQ ORB | `ORBSize` | 16 | `PSQSize/4` = 32 | ... the "absorb one uop's over-reservation
           (≤ `MaxFlowNum`) plus slop" reading **holds at every tier** (`ORBSize ≥ MaxFlowNum`: 16 ≥ 16 ...) |
§2.4 L219：`MinimalLsqV2Config`: ... `PSQSize=16 ... ORBSize=4` (= `PSQSize/4`) ... **`PSQCredits` at the
           scaled config = 20 ≥ `MaxFlowNum` = 16** — the §2.6 per-uop bound still holds
```

**为什么错**：在必须跑 parity suite 的 scaled 配置里 `ORBSize = 4` 而 `MaxFlowNum = 16`，即 ORB 连一个最大 uop 的溢出都装不下，直接否证 §2.2 的选型理由与 tier 表的 "holds at every tier"。§2.4 只证明了另一条（信用下界），却用"这正是 `PSQSize/4` 公式要满足的检查"把两者混为一谈。若"吸收一个 uop 的 over-reservation"是活性前提而非单纯性能期望，则 scaled 配置的 ORB swap 行为需要重审——这不是纯文字问题。

**纠正方向**：先裁定"ORB 须容纳一个 uop 的整溢出"是活性约束还是性能期望。若是前者，在 §2.6 增一条等式/不等式（如 `ORBSize ≥ MaxFlowNum`）并给 scaled 配置一个例外或重算 `PSQSize`；若是后者，把 §2.2/§2.4 改为"约束是信用池 `PSQCredits ≥ MaxFlowNum`；ORB 只承载 PSQ 溢出的一部分，`/4` 是经验比例"，并删除 "plus slop" / "holds at every tier" 这类伪等式。

#### [M-6] §2.3 L213 — Block 已采用 ADR §18 `g-9` 身份，兄弟件 StoreSetCL 仍写 "STILL OPEN / 勿臆造"

```markdown
§2.3 L213：... **Identity now RULED (ADR §18 `g-9`):** the enable is **`slvpredctl.VEC_LFST_ENABLE`
           — bit 9** of XS's `slvpredctl` CSR (`0x5C2`) ... reset value **0** ...
           Read interface: ... see StoreSetCL §5.
（兄弟件 StoreSetCL L149，非本文）: RE-VERIFIED at the ADR §16/§17 grill pass and **STILL OPEN** ... it does
           **not** rule the register's name, address, or default. Block §2.3 records **"default TBD at
           parameterization"** ... **Do not invent a name, address or default.**
```

**为什么错**：这不是本文件的机制错误（L213 是正确的 ADR §18 形态），而是跨文件一致性问题：套装读者同时看到 "`0x5C2`/bit 9/reset 0" 与"未裁定且禁止臆造"两条互斥指令，而本文件恰好把读取接口 home 指向 StoreSetCL §5。属于"后落地 ADR 章节只更新了 Block、兄弟件未同步"的残留。

**纠正方向**：本文件加一句 guard（"该 identity 由 ADR §18 `g-9` 裁定；任何仍标 `[g-9]` open 的子块规格以本节为准，属 stale"），并把 sweep (e)（published-consumer completeness）扩展为"已裁定裁决的跨片对齐"：所有 §18/§19 之后仍声称 open 的行应被判为 defect。真正的文本修改落在 StoreSetCL 的批次（与 B-1 同一次对齐处理）。

---

### m 级（表述瑕疵 / 清晰度）

#### [m-1] §2.2 L166 — 同一 ORB 行既说"size 与 `PSQSize` 无关"，又在同行定义 `ORBSize = PSQSize/4`
"its size is a constant for the dispatch→STA window only, independent of `PSQSize` (ADR 0043 §2)" 是 ADR §2 的旧口径，已被 §17 覆盖。建议在该引述处加 "formula superseded by ADR §17"，或直接删掉该句。

#### [m-2] §0 L33 / §2.1 L151 — `BankAddrW` 定义了却无人使用；真正用到的地方 inline 写公式
§0 的 cflow 行仍写 "per-byte `bankaddr = log2(64/VLENB)` bits"，绕过了 §2 的 "one width home"，也与 I2（不出现裸容量/宽度字面量）自相摩擦。另有 `NumFUs_Mem`(1 次)、`DependentBroadcastWidth`(1 次) 只在其定义行出现，宜像 `ElemIdxW` 那样明写 "completeness / 未消费"。

#### [m-3] §8 L612 与 L621 — 同一条 ADR §15 R2 的表行在 §12 表和 §15 表里各出现一次，且 §12 表内出现两个都叫 "R2" 的行
§12 表的 R2 是 `PSQCredits` owner，紧接的 "R2 (ADR §15)" 不是 §12 的 R2；只读表格的读者会以为 §12 有两个 R2 裁定。建议把 L612 合并进 §15 表，§12 表留一句 cross-ref。

#### [m-4] §8 L627 — 把 R3 AMENDMENT（LRQ 句柄）与 H10 身份桥需求混写在同一格
该项在 B-2 修完后退化为可读性建议：拆成两行，句柄行只讲 `generation_alloc` 的组合返回与 D1 纪律。

#### [m-5] §6.2 step 2 L492 — 仍使用 `updateLFST`，与 §17 `g-P2` 批准的改名不一致
`… drive the RAW query …, updateLFST (StoreSet)`。建议首次出现处写 `mark_store_addr_ready`（former `updateLFST`，`g-P2` 批准改名），使 Block 侧消费点与 §8 的 g-P2 行对齐。

#### [m-6] §6.3 L506 — `pair_vsq_ref` 唯一出现且未定义
"The `pair_vsq_ref` / I16 guard stays as the *general* same-instruction rule"。I16 已在 §0 L78 定义，但 `pair_vsq_ref` 无定义。建议加词表条目，或统一表述为 "the I16 same-instruction guard"。

#### [m-7] §3.6 L379 vs §0 I17 L79 — `st_addr_ready` 的第二消费者在两处口径不同
§3.6 写 `st_addr_ready → C_MA **and `C_ST`'s residual address-visible half**`；§0 I17 的 per-frontier 拆分里 `C_ST` 只列 `drain`。sweep (e)（no orphans）是照 I17 写的，两处不一致会让这个多出的消费者被当成 orphan 或漏掉的一侧 disjunct。建议二者取一：在 I17 的 `C_ST` 条目补上 "with `st_addr_ready` as its residual address-visible conjunct"，或删掉 §3.6 的那半句。

#### [m-8] §2.1 L145 — `VLEN` 的约束引用了未经定义的 `VecDataWidth`
"Must equal `VecDataWidth` of the register file"：`VecDataWidth` 在本文件仅 1 次、无定义。建议标注其归属（core config / PhysRegFile），或列入 §2 的 "not owned here" 类 row。

#### [m-9] §8 L684 — v1 Delta 表内混入了"测量史"叙述
"（Measured at authoring: FAIL … **Re-measured this pass (BLK-03/BLK-04):** …）" 这类多批次测量史出现在 §8。按"§8 只留差异、不留变更史"的要求，建议 §8 只保留 supersession note（旧规则 + 取代者 + ADR 号），把"何时测得失败、第几批修复"这类测量史叙述全部回收到 §7 的 sweep 状态字段或 fix log。（同类叙述在 §4 L421 与 §7 L581-584 也有出现，宜在同一次对齐处理。）

#### [m-10] §8 — 缺 ADR §18-2 的 `accept_vec_uop` 命名约定陈述
ADR 明确"结构性 local port name 与 parent W-row route name 是两个命名空间、无需一致、双向改名均被否决"，本文作为 set 的词汇权威（§8 末尾自述）宜存一条，避免下一批某个子块又去"统一命名"。

---

## 3. 总结

这份顶层规格对 ADR 0043 的**保真度很高**：78 条适用裁决中 69 条完全落地且给出可核 jurídico 的锚点，历史高危项全部正确——PSQ 空闲表 + dispatch 预留 + STA 释放；scalar `nsLsElem = 2` 而非 1（grep `nsLsElem = 1` = 0）；cflow 按 line 成员资格合并、bank 冲突再切分、`bankaddr = log2(64/VLENB)`；VSQ-id 年龄矩阵与可见性前沿；ORB（含 reader-guard 与 ORB-no-drain 活性）；NSQ vector-only；五个 VSQ-id 前缀前沿（含 `retire_ready` 的 SETTLED ESCAPE 与第五前沿 `data_ready`）；环距离界；以及八个已作废模型（UQ / `paddr2` / `memory_type2` / `st_data_ready_vec` / marker bundle / born-`vec_inactive` / `LRQSize == VLQSize` / whole-chunk splice）live normative 用法均为 0；38 条相对链接全部有效。真正拦路的是两类问题：**同文件内部的状态自相矛盾**（`g-7`/`g-9`/`g-10` 三处仍称 open，§8 两行把已裁定的 load 侧身份桥退回开放选项），会让 `barrier_processed` 失去生产者或被重新长出 §19 禁止的 CAM；以及 **§2 与 §6 的少量执行裂缝**（ORB 选型理由在 scaled 配置下不成立、零参与 uop 在 §6.4 没有完成分支、`seqnum` 禁令与"authoritative retire key"互斥、`PSQ §3.1a` 为不存在的锚点）。二者都不需要架构师重做设计取舍（第 3 节三项除外），修完后本规格可作为 Phase 2 的实施入口。

### 需要架构师裁决 / 后续批次处理的问题

1. **ORB 选型语义（对应 M-5）**：ADR §17 的 `ORBSize = PSQSize/4` 与 ADR §2 的"ORB 须吸收一个 uop 的 over-reservation（≤ `MaxFlowNum`）"在 `PSQSize` 小时直接冲突（scaled：16 ⇒ ORB 4 < 16）。需裁定前者是**活性约束**还是**性能期望**：若是前者，须给 scaled 配置例外或重算 `PSQSize`。
2. **`DTLBPorts = 7` 的 census 前提（对应 §15 R3 的 Block 落地）**：census 假定"vector load cflow 的 `translate_req` 占用 `LoadPorts` 之一"（否则 3 个 scalar load 与 V-LDU coalesce 同拍发翻译就是 8）。ADR 与本文都未把该共享假设写成约束；建议在 LoadUnit / parent 侧补 assert："V-LDU coalesce 的 `translate_req` 与 `LoadPorts` 实例共用同一 issue budget"。
3. **I19 环距离界的构造保证（对应 §14 R4 AMENDMENT）**：`surviving-reference span < VSQSize/2` 目前只作为 hard assert 存在、无构造性证明，scaled 配置（`VSQSize = 32`）尤其紧张。ADR 保留 "generation tag on `sq_snap`" 作为备选；建议在放行批次前明确：先做线形式 span 度量断言，还是直接上 generation tag。

（附）**跨片 staleness 的处置规则**（M-6 / B-1 的副产物）：建议由主 agent 统一规定"flag 的 open/closed 状态以 ADR §18/§19 与本文登记为准；任何 `STILL OPEN` 标注在下一批一律判为 defect"，否则每次新 ADR 章节落地都会重新产生同型残留。

---

_本报告由 Phase 1 Analyzer agent A1 生成；除本文件外未修改任何仓库文件。_
