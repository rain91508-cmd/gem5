# verify-B2 — 端口契约类 Blocker 指控的对抗性复核（verifier: B2）

范围纪律：仅 `docs/block_spec_cl/LSQv2_*.md`（15 文件）+ peer `DTLBProbeCL_SubBlock_Spec.md`；未打开任何 `docs/reviews/` 下他人报告；未改任何规范文件。所有行号与站点数为 Grep/定点 Read 实测（2026-10-20）。

---

### B2-1 — 判定: 确认(降级为 Major)（复合指控：部分子项成立、三项被推翻、定性错误）

- 核对路径（全部实测）：
  - `dcache_va_probe_req/_pa`（15 个 LSQv2 文件内共 3 站点）：`LSQv2_Block_Spec.md:314`（§3.1 普查行，out，`VAProbeReq(tag, vaddr, memory_type)`/`VAProbePA(tag, paddr, memory_type)`）；`LSQv2_LSQParentCL_SubBlock_Spec.md:98`（§1.3：登记为 **parent-held、DTLBProbeCL-driven**）；`LSQv2_TestbenchInjection_Spec.md:131`（TB §4#2 断言监视 `VAProbeReq/VAProbePA` 必发）。
  - `dcache_va_probe_resp`：**1 站点**（仅 `LSQv2_Block_Spec.md:308` 普查 in 行 `VAProbeResp(tag, hit, data)`）；Parent 路由站点 **0**（`Parent:98` 只列 req/pa；`Parent:73` W11 只路由 load/store resp）；15 文件内消费者 **0**。
  - 字段集冲突：`DTLBProbeCL_SubBlock_Spec.md:75-76`（`dcache_va_probe_req(tag, vaddr)`/`_pa(tag, paddr)`，**无 memory_type**）vs `Block:314`+`Block:343`（§3.4 明文 carry memory_type）vs `DTLBProbeCL:239`（承认 E3 的 memory_type 不受 CG-1 影响）。Block 两处自洽；冲突在 v1 文件 §1.4 表未随附注更新（DTLBProbeCL 自我矛盾 75-76 vs 239）。
  - `translate_result.l1_data`：**6 站点、全为八字段签名引用**（`Block:157`/`300`/`339`、`StoreUnit:120`、`TB:132`），功能消费者 **0**；LoadUnit 内 `l1_data` **0 次**；`LoadUnit:103` s1_l 闩锁集合不含 l1_data；`LoadUnit:252` "only `l1_hit` consumption lives here"；`LoadUnit:247` 数据源归约为 forward > cbo_zero > D-Cache（bypass 数据源被删）。
  - `violation_ack`：**3 站点**（`Block:306` 普查；`Block:324` "Frozens inherited verbatim from v1（ADR 0003 sticky+ack…）… semantics unchanged"；`Parent:203` 被取代规则引用），父侧 §3.5 arbiter（`Parent:199-208`）即 sticky+ack 机制之家。
  - `translate_req.force_virt`：LSQv2 内 **6 站点**（`Block:295/296/311`、`Parent:81/86`、`TB:132`）；生产在 insert 口；但 LSQ 内部存储位点 **0**（`Parent:111` pending 表字段列不含 force_virt；LoadUnit 全文 0 次；`StoreUnit §1.2:68` 的发射行枚举 `(tag,vaddr,tid,cmd,epoch,tlb_hint)` **不含** force_virt；`Parent:86` W4a 重发只 "takes its declared default"）⇒ LSQ 无法从已声明状态供应该字段。
  - `sb_setReg` vector variant：Block 站点 `316`/`371`；生产站点存在：`Parent:77`（W15 per-uop vector scoreboard set）、`Parent:98`（"+ vector variant, W15 — Q40"）、`LoadUnit:267/300`（carve-out 明确三件套归 **MergeBuffer per-uop fire**，Q40）、`LSQv2_MergeBuffer_SubBlock_Spec.md:21/103/125`。消费者本就在块外 scoreboard（所有 out 口同构）。
- 原文事实 ≤5 行：Block:308/314 登记三口；Parent:98 持 req/pa；DTLB §1.4/§1.5 表题 = "DTLBProbe → D-Cache" / "D-Cache → DTLBProbe"；Block:324 继承 ADR 0003 sticky+ack 逐字；W15/Q40 为 vector sb_setReg 的生产行。
- 反证尝试：(a) "probe 三口皆为 DTLBProbeCL 内部边" — **错**：是 DTLB↔D-Cache 跨界边，且 req/pa 有 parent-held 归属 + TB 监视，非孤儿。(b) violation_ack — **推翻**：消费者=冻结 v1 sticky+ack 语义（324 逐字继承 + Parent §3.5）。(c) sb_setReg vector variant — **推翻**：MB/W15 生产站点确凿。(d) 字段冲突按 `Block:280` 权威序（block spec > 子块 > v1 附注）可裁决，属 v1 文件同步债。(e) `_resp` 在 v1 有明确消费者（`DTLBProbeCL:82` §1.5），LSQv2 内零路由因 DTLB 非 v2 子块。
- 结论：成立部分是 `dcache_va_probe_resp` 普查有行、路由/消费者 0（正确行号 Block:308、Parent:98 缺 resp）、`l1_data` 零功能消费者（LoadUnit:247/252 佐证死数据位）、`force_virt` 缺内部载体（StoreUnit:68 发射行不含）——为真实跨文件缺口的 Major 级卫生缺陷；"孤儿端口 + 零生产零消费"的 Blocker 定性与 3 个子项被推翻。

---

### B2-2 — 判定: 确认(Blocker)（指控细节需修正两处，核心机制成立）

- 核对路径：签名冻结 3 参：`LSQv2_Block_Spec.md:305`（`(squashed_num, tid=0, boundary_pos=None)`，"UNCHANGED and gains NO source field"）+ `Block:588`（§6.6 "the squash emission carries them alongside `ic_squash_rob_idx`"）；fan-out 所需：`Parent:133/135`（`boundary_rob_idx, vsq_snap/lq_snap, include_inst`）、`Parent:137`（**boundary_pos 已被裁定装 lq_snap**）、`Parent:138`（order 2/3 需要 vsq_snap 实参）、`Block:266`（redirect_clean 四参含 vsq_snap+include）；`ic_include_squash_inst` 消费面：**39 站点/13 文件**（实测 grep；含 `Parent:37/110` "latched at the `ic_squash` edge"、`LQSupport:132`、`StoreUnit:62`）；TB：`LSQv2_TestbenchInjection_Spec.md:105` API 为 **3 元组** `(boundary_rob_idx, include_inst, tid=0)`（指控称"4 元组"不实），`TB:107` "arity stays (squashed_num, tid, boundary_pos)"。
- 原文事实 ≤5 行：Block:305 同时说"签名不变"又说"emission carries vsq_snap/lq_snap"；Parent:135 "no source could feed… the parent does not have"；Parent:110 include 位在 ic_squash 边闩锁；§3.1 表内 `ic_squash_rob_idx`/`ic_include_squash_inst` 登记站点 **0**。
- 反证尝试：squashed_num→boundary_rob_idx（成立）；boundary_pos→lq_snap（Parent:137 已裁定）；include_inst 可否由 parent 自持的 violation 记录推导——仅对自身 nuke/breaker（`Parent:208` include=True）成立，mispredict/trap 场景 G-40 剥夺源字段，不可推；vsq_snap 由 VSQ rob_idx 扫描推导被 `Parent:135` "no CAM over rob_idx" 明文禁止且 order 2/3 调用签名硬要 vsq_snap 实参。⇒ **vsq_snap 与 include_inst 两个已裁定的字段在冻结 3 参签名上无载体**，而 `Parent:26` 绑定 §3.1 表"verbatim"。
- 结论：Blocker 成立（正确行号 Block:305 / Parent:133-138；修正：TB:105 为 3 元组注入，且 lq_snap 已有 boundary_pos 载体，缺口恰为 vsq_snap+include_inst 两字段）。

---

### B2-3 — 判定: 确认(降级为 Major)

- 核对路径：`Block:301`（"**NOT a Parent W-row** … not a parent-routed one"）；`LSQv2_StoreUnit_SubBlock_Spec.md:69`（§1.2 表 Consumer(parent row) 列 = "PSQ (**W4)**"）；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:42`（Caller (parent row) 列 = "StoreUnit STA s0 (**W4 — the `write_addr` family**)"）；parent W4 行实际在 `Parent:65`，其 payload 枚举 = RAW `store_addr_writeback` + `write_addr` + `mark_store_addr_ready` + free-list 调用，**不含 alloc_tlb_txn**；`Parent:51` 38 行普查索引亦无该边专用行。alloc_tlb_txn 全文件行数：Block 2（301/610）、PSQ 4、StoreUnit 5。
- 原文事实 ≤5 行：Block:301 "§20 G-19 rejects a new parent W-row"；同句又称该边 "the same edge class as `write_addr`"；PSQ:42 签名 `(tid, vsq_id, is_frag1)` → id/no-id，SU:69 逐字相同。
- 反证尝试：善意读法——子文件 "(W4)" = "W4 的 write_addr 边族"（Block:301 自己的措辞），与"不新建行"不互斥；且三处签名/发射时点/表满 RETRY 语义**完全一致**，按 `Block:280` 权威序 Block 文本可压过子块标注 ⇒ "三处互斥"的 Blocker 框架被削弱。残余缺陷：W4 payload 枚举未列该边、组合返回（F-12 "every cross-child read goes through the parent"）无 mesh 行，路由归属三处措辞互相矛盾，属需一次性清扫的跨文件不一致。
- 结论：三处标注确实冲突（正确行号 Block:301 vs StoreUnit:69 vs PSQ:42，parent 的 W4 在 Parent:65 且未列该边），但可经权威序裁决且不阻塞实现语义——降为 Major。

---

### B2-4 — 判定: 确认(降级为 Major)（"不可实现"被推翻；"未声明载体"成立）

- 核对路径：`StoreUnit:56`（`execute_vec_store` payload 无 vsq_id，但同句 "**(rob_idx, uop_idx) plus the dispatch-reserved VSQ id** form this block's per-uop key uop_id"）；`Parent:62`（W2 同列该口，无 vsq_id）；`StoreUnit:89`（§1.3 combinational reads "…nothing else — all store-side structures are reached through the §1.2 calls"）；但 VSQ 导出行 `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:60` 声明 `vsq_id_of(rob_idx, uop_idx)`，消费者列 **RAW / VectorLSQ (uop record) / StoreUnit**；Block 三处裁定 store 侧身份环已闭：`Block:401`（"the store side has `vsq_id_of` (VSQ §1.3)"）、`Block:407`（"resolved … exactly once, by `vsq_id_of(rob_idx, uop_idx)` store-side"）、`Block:409`（"**The store side is closed**"）；`Parent:88` W21 同语。发射侧需 vsq_id 的行：`StoreUnit:142`（write_addr）、`StoreUnit:68/120`（translate_req/alloc_tlb_txn）、`StoreUnit:146`（mark_store_addr_ready）。
- 原文事实 ≤5 行：Block:409 "store side is closed"；VSQ:60 列 StoreUnit 为 vsq_id_of 消费者；StoreUnit:89 却禁一切对 VSQ 的组合读；`Parent:32-47` §1.2a mesh **无 vsq_id_of 行**；`StoreUnit:57` STD vector 形携带 `uop_id=(vsq_id,uop_idx)` 但 STD/STA 双通道顺序无约束（`PSQ:44` early form "STD-before-STA" 存在，反向无规则）。
- 反证尝试：(1) 由 STD 口反推 vsq_id — 不可靠：STA s0 的 alloc_tlb_txn/translate_req 可能先于 STD 到达（无 STA-等-STD 规则）。(2) 由 ls_insts[rob_idx]（`Block:407` per-instruction、键 rob_idx）——记录无到 StoreUnit STA 的声明边，且 `execute_vec_store` 收件归属本身双写（W2:62 写 "→ VectorLSQ"，SU:56 写 "into s0 (row 2)"）。(3) 合法取得路径确实存在：vsq_id_of 是被 Block 三次裁定的 store 侧载体、VSQ §1.3 已声明 StoreUnit 为其消费者 ⇒ "不可实现"推翻；缺的只是 mesh 行/闩锁声明，属"未接线"而非"无信息源"。
- 结论：降级 Major——信息源已裁定存在（Block:401/407/409、VSQ:60），但 STA 触发点无声明载体且 `StoreUnit:89` 与 `VSQ:60` 互相矛盾（正确行号：StoreUnit:56/89 vs VSQ §1.3:60 vs Block:407）。

---

### B2-5 — 判定: 推翻（"缺席"是已裁定的 Cross-ref-only 纪律，非信息缺源）

- 核对路径：`LSQv2_Block_Spec.md:811`（§8 M6 行："**`write_addr` is MULTI-INTERFACE (F6-4)** … **Cross-ref only** — PSQ §1.1/§3.1/§3.2 own it"）；write_addr 全集合行数实测：Block 32、StoreUnit 58、PSQ 68、VSQ 22、Parent 7、其余 5 文件（RAW/StoreSet/LQSupport/TB/LRU 等）。§3 普查内实际行：`Block:301`（alloc 行两处指认 write_addr：same edge class；且**直接载明 write_addr slot 的三臂 payload 与 nack/has_exception**，"whose payload PSQ §1.1 owns"）+ §3.6 的 `Block:427`（"`sta_done` means `write_addr` ran, the PSQ owns that edge"）。完整签名+绑定在路由之家：`Parent:65`（W4 per-cflow 元组、`≤ storeAddrPorts + VStoreAddrPorts`、三臂、信用释放）、`StoreUnit §1.2:70`、`PSQ §1.1:43`。
- 原文事实 ≤5 行：M6:811 逐字 "Cross-ref only"；Parent:51 "the table is the home" 指 §1.2b W 表；W4:65 完整登记 write_addr；对照 `Block:302`（write_data 有 §3.1 行，因其 PSQ callee 身份被裁进普查）。
- 反证尝试：用 `Block:300` H11 先例（"a missing census row is the defect class"）攻击——但 H11 的对象是**块边界外部端口**（translate_result）且后果是"whole response path was unrouted"；write_addr 是内部边，其 W 路由行**存在且完备**（Parent:65），sta_done/addrValid/五个 frontier 的生产者逐一有名（`Block:267/426/427`、`Block:45`、PSQ §1.1/§2），不存在"依赖悬空"。真正的不对称（write_data/alloc_tlb_txn 有 §3.1 行而 write_addr 只靠 M6+alloc 行转引）是 M6:811 **有意裁定**的引用纪律。
- 结论：推翻——write_addr 非缺席：§3.1 无独立行是 M6(:811) 明文 "Cross-ref-only" 裁定，且其签名/绑定/语义在 Parent:65、StoreUnit:70、PSQ:43 三处完备（正确行号即此四处）。

---

## 汇总

| 项 | 判定 |
|---|---|
| B2-1 端口孤儿/字段冲突复合指控 | 确认，降级 Major（req/pa 非孤儿；violation_ack、sb_setReg-variant 子项推翻；_resp/l1_data/force_virt 子项成立） |
| B2-2 ic_squash arity | **确认 Blocker**（vsq_snap+include_inst 无载体；细节修正：TB 为 3 元组、lq_snap 已占 boundary_pos） |
| B2-3 alloc_tlb_txn W 行归属 | 确认，降级 Major（三处措辞冲突真实；签名一致、权威序可裁决） |
| B2-4 向量 STA vsq_id | 确认，降级 Major（"不可实现"推翻——vsq_id_of 已被 Block:407/409 裁定为闭合载体；缺接线+StoreUnit:89 vs VSQ:60 矛盾） |
| B2-5 write_addr 普查缺席 | **推翻**（M6:811 "Cross-ref only" 有意裁定；W4/PSQ/SU 三处完备登记） |
