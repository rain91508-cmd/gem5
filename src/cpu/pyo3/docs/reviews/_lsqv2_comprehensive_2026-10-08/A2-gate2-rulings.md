# A2 — Gate-2 裁决（§12 R1–R4 / §13 R5–R6 + §20 修正）跨文件保真度

Baseline: `27a31556db` · worktree clean · 2026-10-08
Unit: ADR 0043 §12 R1–R4（行 121–129）、§13 R5–R6（行 130–140）、§20 M1/M2 修正（行 221–222）
files read: 15/15 `LSQv2_*`（4238 行，全部 grep + 关键行 fold 展开）；authority: ADR 0043 §12/§13/§20
grep runs: 16 次模式普查（`sta_done` / `visibility_frontier` / `retire_ready` / `nf` / `free_credits|reserve_credits|state_psq_credits` / `sq_snap` / `generation_alloc` / `dealloc_ptr` / `uop_drained` / `write_addr` / `seqnum` / `net drift` / `STILL OPEN|OPEN|TBD|pending|未决` / `FLAGGED|[GAP|ARCHITECT` / `nuke|flushAfter` / `psLsElem|redirect_clean`）

## Summary (≤10 lines)

1. R1–R6 在 **ADR 点名的全部 home** 上均已落地且表述正确：R1（pre-own-reserve `sq_snap`）Block §0/§6.3、LoadUnit §1.1/§3.9、VSQ §2/§3.2 三处齐备；R2（PSQ 独占 `PSQCredits`、父层 `state_psq_credits` FF 已删、`reserve_credits` 按 `vsq_id` 键）四处 home 齐备；R3（生成期分配 + `lrq_idx` 组合返回）LRQ/LoadUnit/Block 齐备；R4（RETIRE/FREE 双事件双指针）VSQ §2/§3.2 齐备；R5（可见性保持 + nuke=重取指）Block/LoadUnit/RAW/RAR 齐备；R6（`SEGMENT ∧ nf=0` 硬报错）VectorLSQ §2/§3.1 #1/§8 + Block §7/§8 + TB 齐备。
2. `sta_done`（§20 M1）在 **ADR 点名的三个 home 全部在位**：Block §0 两条 fact 行、PSQ §2 声明 + §3.1 写入边 + §3.4/§3.8 两 fact 读取、parent §3.4 `visibility` 与 `retire_ready` 两行；`has_exception`/NC carve-out 的 at-or-after-STA 限定亦在 Block/PSQ/parent/StoreUnit 四处写明。**唯一缺口是 VSQ**——retire walk 的属主文件既无 `sta_done`，又以修正前的形式重述了两条 fact（A2-M1）。
3. §20 M2 的落地质检全部通过：`reserve_credits` 载荷 `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` 在 parent W1/§3.1、PSQ §1.1/§2(`nsLsElem_resv`)/§3.0/§3.7、VSQ §1.1/§3.6/§8、StoreSetCL、TB 一致；未达 STA 的 uop 归还整个 `nsLsElem`、已达 STA 的按每分配条目 +1 的守恒算法在 PSQ §3.7/§6 与 parent §3.2 一致；`redirect_clean` 保持 `(tid, boundary_vsq_id)`，VSQ 侧无 `credit_return` 字段。
4. 信用所有权：**单 `free_credits` 属主成立**——PSQ §2 是唯一存储点，parent 读为组合读，StoreUnit 只写释放算术（其文件内 `free_credits` 出现 0 次，正确），VSQ/StoreSetCL/RAW 均显式声明"不持有计数器"。
5. 无"零净漂移"的裸断言：全集合仅 PSQ:288 一处，且紧邻 M2 的键存在性断言，机制齐备。
6. `seqnum` 未作为功能键出现：仅冻结端口字段 / 派发直通 / 诊断镜像三种形态。
7. 开口标记普查（按语义状态，非按被划掉的拼写）：**未发现"裁决已关闭但规格仍写作 open"的残留**。`STILL OPEN` 命中 3 处均为"opens"动词或墓志描述；`TBD` 3 处均为"已关闭"陈述；`OPEN` 2 处为 ADR §20 自身未定值（`ls_insts[]` 深度，Block:177 与 VectorLSQ:70 口径一致）；`[ring-distance-sizing]`（VSQ:319 / Block I19）与 MergeBuffer:83 为 ADR §20 明确保留的 residual，规格与裁决一致。
8. 端口接缝矩阵：`reserve_credits`、`uop_drained(tid, vsq_id)`（PSQ §3.5 → W20 → VSQ §3.2 #1a）、`generation_alloc`（含组合返回）、五个前沿（parent 发布 → RAW §1.3 / VSQ §1.3 / LRQ §1.3 均有输入行）两侧齐备且载荷一致；**唯 `write_addr` 调用方行漏 `tid`**（A2-M2）。
9. 三条 M 级缺陷的共同形态：都是"机制在生产者侧正确、在**某个消费者/属主侧以旧形式重述或未声明**"——与 ADR §20 结语诊断的失效模式同类，但本次规模显著小于前代。
10. 计数：B=0 · M=3 · m=5。未出现"实现者会建错/死锁"级的裁决违背。

## Findings (B / M / m)

（无 B 级发现。）

### A2-M1 — VSQ 以 §20-M1 之前的形式重述两条 retire 事实：既无 `sta_done` 合取，`has_exception`/NC carve-out 也未限定为 at-or-after-STA
- **severity**: M · **authority**: ADR 0043 §20 M1（"both facts gain an explicit `sta_done` conjunct … The `has_exception`/NC carve-out therefore applies **at or after STA**"）
- **evidence** — `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:50`：
  `**`cflow-resident` fact** … every cflow of the uop has a **real PSQ entry**`（无 `sta_done`）
  `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:51`：
  `The **vacuous** disjunct is the `has_exception`/NC carve-out (G-1(ii)): such a store has no address to check, so the fact is true from its entry and the head does not stall`（未限定 at-or-after-STA）
- 对照（同集合正确侧）：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:164` `**`cflow-resident`**: true ⟺ **`sta_done[vsq_id]`** ∧ every cflow …`；`:165` `**`raw_check_complete`**: true ⟺ **`sta_done[vsq_id]`** ∧ …`；`LSQv2_LSQParentCL_SubBlock_Spec.md:151–152`（两行均带 `sta_done` CONJUNCT）。
- **影响判定（已核实）**：VSQ 的 retire walk 本体**不会**误放行——`VSQ:118/123` 明确"consumed as ONE read of the parent-published `retire_ready` frontier"，指针由 parent 发布且已带合取，故无死锁。真正的损害面是 VSQ:50/51 自述的两个消费者：**§3.4 的 hold 计数器**（`retire_hold_orb_resident` / `retire_hold_check_pending`）与**"the test that asserts the pointer's derivation"**——按 VSQ 的重述写出的派生断言会让一个 pre-STA 的 store 读作 resident ∧ check-complete，即复现 M1 所关闭的正确性洞。
- **verified**: verified（VSQ 全文 `sta_done` 计数 = 0；已逐行展开 :50/:51 确认）
- **homes to fix**: `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` §1.2/§1.3 的两条 fact 读行（:50/:51）、§3.2 #1b 的 gate 复述（:118/:123）、§6 派生断言；建议在 VSQ §2 增列 `sta_done` 为"PSQ 写入、本结构只读"的字段行（与 A2-m4 合并处理）。

### A2-M2 — `write_addr` 调用方载荷漏 `tid`：StoreUnit 与 PSQ §1.1 / parent W4 / ADR §20 M6 三方不一致
- **severity**: M · **authority**: ADR 0043 §20 M6（`write_addr` 裁决载荷 `(tid, vsq_id, nsLsElem, slot: [(vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch, has_exception, cbo_class, is_sc)])`）+ §20 末条裁决确立的集合约定（"the callee is authoritative … `tid` is spelled on comparable calls"）
- **evidence** — 调用方 `LSQv2_StoreUnit_SubBlock_Spec.md:67`：
  `PSQ §1 payload — **one cflow slot per call** (ADR §20 M6): `(vsq_id, nsLsElem, slot: [(vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch, has_exception, cbo_class, is_sc)])``
  被调方 `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:40`：``(tid, vsq_id, nsLsElem, slot: (vaddr, …))` … **≤ `storeAddrPorts + VStoreAddrPorts` calls/cycle**`
  路由方 `LSQv2_LSQParentCL_SubBlock_Spec.md:58`：``(tid, vsq_id, nsLsElem, slot: [(vaddr, …)])`, bound **≤ `storeAddrPorts + VStoreAddrPorts` calls/cycle**`
- StoreUnit 同文件其余四条 callee 行均拼写 `tid`（:53/:55/:70/:72），故该行是孤立偏差，非本文件约定；`(tid, vsq_id, nsLsElem` 在 StoreUnit 内命中数 = 0。
- **verified**: verified（三方行均已 fold 展开核对）
- **homes to fix**: `LSQv2_StoreUnit_SubBlock_Spec.md` §1.1/§1.3 的 `PSQ write_addr` 行（:67）；次要：PSQ:40 的 `slot: (…)`（单槽元组）与 ADR/parent/StoreUnit 的 `slot: [(…)]`（单元素列表）拼写差一并统一。

### A2-M3 — `lq_idx` 未进入 Block I19 的存活引用枚举，MergeBuffer 的 `entry_id` 陈旧过滤器因此只有"条件成立"的可靠性
- **severity**: M · **authority**: ADR 0043 §14 R4 AMENDMENT（"**enumerate what a live reference IS**" + "the sufficient condition is the half-range/ring-distance bound"）+ §20 的 ring-distance 裁决（枚举与两条引理落地，`< VSQSize/2` 仍是带 residual 的 ASSER）
- **evidence** — `LSQv2_MergeBuffer_SubBlock_Spec.md:83`：
  `**FLAGGED FOR THE ARCHITECT — not determined here:** Block I19's surviving-reference enumeration currently covers `sq_snap`/VSQ/LRQ/PSQ/ORB ids and **does not list `lq_idx`**, and the `VLQSize`-vs-max-in-flight-allocation-span inequality **has no construction guarantee stated anywhere** … Until one of the two lands, the `entry_id` filter is **conditionally** sound.`
  被依赖方 `LSQv2_Block_Spec.md:82`（I19）：`every reference carried by a surviving uop (`sq_snap`, VSQ id, LRQ/PSQ/ORB entry ids)`（确无 `lq_idx`）
- **核实补充**：`LSQv2_VirtualLoadQueue_SubBlock_Spec.md` 全文无 `ring-distance` / `half-range` / `recycled ring` 表述（仅 `VLQSize` 容量与 `ptr mod VLQSize` 环形指针，:27/:90），故"无任何文件陈述该界"成立 —— 这是一条**生产者缺失**（过滤器需要界，无文件供给），而非单纯措辞问题。
- **verified**: verified（MergeBuffer:83 与 Block:82 全文展开；VLQ 三项模式普查均为 0）
- **homes to fix**: `LSQv2_Block_Spec.md` §0 I19（把 `lq_idx` 加入存活引用枚举并陈述或登记 `VLQSize` 的构造保证或 generation-bit 备选）；`LSQv2_VirtualLoadQueue_SubBlock_Spec.md` §1.1/§3.1（环形回收的半程界或 extended-counter 备选）；`LSQv2_MergeBuffer_SubBlock_Spec.md` §3.3 #1（待前述落地后把"conditionally sound"改为已定）。属 R4-AMENDMENT 的 residual，需架构裁决或证明。

### A2-m1 — PSQ §3.8 出现"the **four** ordering frontiers"，与集合"五"的强制口径冲突
- **severity**: m · **authority**: 集合前沿计数（parent/Block/TB 一致为五；ADR §16 `g-L11` 增第五个 `data_ready`）
- **evidence** — `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:224`：`The **four** ordering frontiers — `st_addr_ready`, `drain`, `visibility`, `retire_ready` — are **VSQ-id prefix pointers**`
  对照 `LSQv2_LSQParentCL_SubBlock_Spec.md:145`：`the frontier set is FIVE … a reader who finds "four" anywhere in the set has a stale copy`；`LSQv2_TestbenchInjection_Spec.md:155`：``the frontier set asserted as **FIVE** … a reader finding four is the defect``；PSQ 自身 :52 亦作 **FIVE**。
- 缓解：同段随后括注 `(**A fifth sibling, ADR §16 `g-L11`'s `data_ready` …**)`，且与 :227 的 "five pointers" 同段自洽，故仅列为清晰度缺陷。
- **verified**: verified · **homes to fix**: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §3.8 起句（:224）。

### A2-m2 — 前沿对象存在两套名字：`visibility`/`visibility_frontier`、`retire_ready`/`retire_ready_frontier`
- **severity**: m · **authority**: R5/"ONE object with one name"（§13 R5 + §20 M1 的 home 表）
- **evidence** — 带 `_frontier` 后缀侧（发布方与其端口级消费者）：`LSQv2_LSQParentCL_SubBlock_Spec.md:151` ``visibility_frontier``、`:152` ``retire_ready_frontier``；`LSQv2_LoadQueueRAW_SubBlock_Spec.md:65` `| **`visibility_frontier`** | **input** from the **parent publication table**`；`LSQv2_TestbenchInjection_Spec.md:125` ``visibility_frontier_sample``/`retire_ready_frontier_sample`。
  裸名侧：`LSQv2_Block_Spec.md:49/81` ``visibility``、``retire_ready``；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:224–231`；`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:49` `the parent's `retire_ready` frontier`；`LSQv2_LoadQueueReplay_SubBlock_Spec.md:52–55` 输入行亦用裸名。
- 判定：对象本身是单一的（一个生产者＝PSQ 产出 fact → parent 发布；消费者集合 RAW/LRQ/VSQ/TB 均有对应读行），不存在第二个对象或第二个生产者；此为纯命名分裂，会拖累 `grep` 式核查。
- **verified**: verified · **homes to fix**: 选一侧为规范拼写（建议以发布方 parent 的 `_frontier` 为准），统一 Block §0/§3.6、PSQ §3.8、VSQ §1.3、LRQ §1.3 的裸名。

### A2-m3 — R6 未出现在三个下游 `nf` 消费点
- **severity**: m · **authority**: ADR 0043 §13 R6（"the nf=0 encoding (§13 R6) appears wherever `nf` is consumed"）
- **evidence** — 三个消费点均无 R6 引用：`LSQv2_StoreUnit_SubBlock_Spec.md:54/:121`（§3.1a 按 `vecMode` 枚举 active flows，含 SEGMENT 分支，未声明 `SEGMENT ⇒ nf ≥ 1`）；`LSQv2_LoadUnit_SubBlock_Spec.md:59`（§3.1a #2 的 flow 枚举需要 `vecMode`/`eew`/`nf`）；`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:21`（I15 `nsLsElem = flowNum(vecMode, VLEN, EEW, nf)`）。
  正确侧（ADR 点名的 home，齐备）：`LSQv2_VectorLSQ_SubBlock_Spec.md:89–93/:99/:192/:218/:250`（`nf = 0` 是非段编码，`SEGMENT ∧ nf = 0` 为 HARD RAISE，含 Spike 证据与非段 `nf=0` 的反向对照）；`LSQv2_Block_Spec.md:576/:671`；`LSQv2_TestbenchInjection_Spec.md:66/:71/:154`。
- 判定：raise 发生在 VectorLSQ accept 契约（ADR 指定的唯一 home），下游继承不变量而从未见到该组合，故**功能安全**；仅"消费点未声明所依赖的不变量"。
- **verified**: verified · **homes to fix**: `LSQv2_StoreUnit_SubBlock_Spec.md` §3.1a、`LSQv2_LoadUnit_SubBlock_Spec.md` §3.1a #2、`LSQv2_VirtualStoreQueue_SubBlock_Spec.md` §0 I15 —— 各加一句"SEGMENT 情形下 `nf ≥ 1` 由 VectorLSQ §3.1 #1 的 R6 硬报错保证"。

### A2-m4 — `sta_done` 的宿主与 ADR 措辞不一致：ADR 称"set on the VSQ entry"，实际声明为 PSQ 侧的 `sta_done[vsq_id]`
- **severity**: m · **authority**: ADR 0043 §20 M1（"the PSQ sets `sta_done` **on the VSQ entry** at the `write_addr` edge"）
- **evidence** — 实际形态 `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:77`：``**`sta_done[vsq_id]`** — the M1 conjunct's carrier … **SET by this structure at the `write_addr` edge** — it owns that edge and already retains `sta_nsLsElem[vsq_id]``
  对照：VSQ 的 `sta_done` 计数 = 0，`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:81` 的 §2 条目表亦无该字段行。
- 判定：PSQ 侧按 `vsq_id` 索引的并行数组与"写在 VSQ 条目上"**语义等价**且更符合 R2 的单属主原则（PSQ 拥有 `write_addr` 边），属实现形态偏差而非机制缺陷；但"A2-M1 的修复"必须顺带声明该字段的宿主与跨块可见性，否则 VSQ 侧无从引用。
- **verified**: verified · **homes to fix**: `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` §2（增列"`sta_done`——PSQ 写入、本结构只读"的字段行或明确不声明并指向 PSQ §2）；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §2:77（补一句说明为何按 `vsq_id` 数组而非 VSQ 条目字段）。

### A2-m5 — `youngest_seqnum` 的地位在三个文件间不一致（"权威 retire 键" vs "诊断镜像" vs seqnum 禁令）
- **severity**: m · **authority**: 集合功能键规则（keys = `rob_idx` / `lq_idx` / `sq_phys_idx`≡VSQ id / `(cluster_id, iq_local_id)` / `tid`；`seqnum` 仅冻结签名直通）
- **evidence** — `LSQv2_Block_Spec.md:300`：`the authoritative retire key is `youngest_seqnum` (semantically youngest `rob_idx`)`；`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:37`：`the authoritative key is `youngest_seqnum` ≡ youngest `rob_idx``
  对照同文件下一行 `LSQv2_Block_Spec.md:301`：`**Seqnum ban (Q-6 §8.2, set-wide):** `seqnum` is a frozen-signature pass-through only — never a functional match key.`；`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:115`：`3. `youngest_seqnum` is a diagnostic mirror (v1 parity), ignored functionally`
- **核实**：实际比较是 rob-keyed —— `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:118`：`the entry's `rob_idx` is covered by the head instruction's retire (rob-keyed, per `youngest_seqnum`; `retire_pos` advisory)`。故无功能性违背，仅"权威键"的措辞与禁令在同一文件相邻两行互相抵牾，且 VLQ 称其为诊断镜像。
- **verified**: verified · **homes to fix**: `LSQv2_Block_Spec.md` §3.1（:300）、`LSQv2_VirtualStoreQueue_SubBlock_Spec.md` §1.1/:37 —— 改写为"权威键是 `rob_idx`；冻结端口字段 `youngest_seqnum` 是 rob-idx 语义的直通载体"。

## Coverage & limits

**已逐裁定核实的机制（present-and-correct，逐条列出以防"未列即未查"之嫌）**

- **R1**：Block §0:48 / §6.3:513–516 / §7:559；LoadUnit §1.1:23 / §3.9:203–204 / §6:269；VSQ §2:15 / §3.2 #1a:97 / §3.6:180 / §6:242；RAW §0:18 / §3.2:43；LQR:134/:208；StoreUnit:147；parent §6:248；TB:125。AMO 自身 SQ 半落在 `vsq_id ≥ sq_snap`、转发窗口按构造为空、aq-load anchor 同理、普通 load 不变 —— 四处后果全部在位。
- **R2**：Block §2.2:173 / §2.6:243 / §8:682；parent §2:95（FF 行已划除并声明 DELETED）/ §1.2b / §3.1:112 / §8:245,254；PSQ §1.1:39 / §2:85 / §3.0:122,124 / §6:288；LQSupport §1.1a:156（"the PSQ's counter, read by the parent"）；VSQ §6:235；StoreSetCL:164。**四个 mutator 封闭**：W1 `reserve_credits` / STA 释放 / drain pop +1 / cancel 经 parent §3.2 order-3 扇出；G-9 的数据专用 ORB 条目不增减信用（PSQ:138）。
- **R3**：LRQ §1.1:40（`generation_alloc` 组合返回 `[(lq_idx, lrq_idx)]`）/ §1.1:41（`generation_hold` = `free_count < k`，单条组合预留，非逐 generator 轮询）/ §2:31（`scheduled` 在 birth 置位、s3 fate 清除）/ §1.3:39（fate 边必带 `lrq_idx`）；LoadUnit §1.2:71 / §2:99,101（`lrq_entry_id` 的生产者）/ §3.1a:76；Block §3.5(a):375 / §8:638。
- **R4**：VSQ §0:17 / §2:71（三指针：enq/retire/dealloc）/ §2:84,85 / §3.2 #1a:104–116（FREE/DEALLOC 双触发，含 §20 M3 的 retire 边第二触发；`uop_drained` 不重载）/ §3.2 #1b:118–129（retire walk；**:129 明写 "Do NOT clear `allocated` here (R4)"**，即 VSQ:94 的修正已落地）/ §4:145（两指针不回滚，含 STO-5 的 cancel-then-survive 例外）；PSQ §3.5 / §8:229。
- **R5**：Block §0:81 / §3.6:398 / §6.1:497 / §6.4:525 / §7:570–571 / §8:669,686,710；parent §3.4:151（`visibility_frontier`）/ :152（`retire_ready_frontier`）；PSQ §3.4:161–174（两 fact 定义、三个 fire site、三情形区分）/ §3.8:230–231；RAW §0:9,11 / §1.3:64,65 / §3.1:92 / §3.2:102 / §3.1 #3:96 / §6:147,151 / §7:167,176,187；LoadUnit §3.4:160（row 6b 已 STRUCK，park 仅留 D-Cache 等待 row 5）/ §3.5:172 / §3.4:159（nuke = squash + refetch）/ §7:238,270；LQR:117,135（C_SMF = promote-or-drain）；RAR §0:11,15（`flushAfter` = 从违规 load 自身 PC 重取）；VLQ:119,187；StoreUnit:140,206。
- **R6**：VectorLSQ §2:81,89–93 / §3.1 #1:99 / §4:192 / §8:218,250；Block §7:576 / §8:671；TB §4:66,71 / §6:154。
- **§20 M1**：Block §0:45,46,49,50 / §2.6:244 / §3.6:391 / §6.2:535 / §7:557,570,571 / §8:720；PSQ §0:9,20 / §1.2:52 / §2:77（声明）/ §3.1:130（写入边，含"每 uop 恰好一次"断言）/ §3.1:132 / §3.4:161–174 / §3.7:220（cancel 清除）/ §3.8:224–231 / §6:279,282,287 / §8:317；parent §3.4:151,152 / §8:250；LoadUnit §3.4:89；StoreUnit §1.2:140（carve-out 的 at-or-after-STA 限定 + 指出旧引用 "PSQ §3.1a" 悬空、PSQ 无该节）/ §3.2:206。
- **§20 M2**：Block §2.6:243 / §8:631,724；parent §1.2b:54 / §2:95 / §3.1:112 / §3.6:179 / §8:250,254；PSQ §0:9 / §1.1:39 / §2:69（`nsLsElem_resv[vsq_id]`）/ §2:85 / §3.0:122,124 / §3.7:220 / §6:285,288 / §8:312；VSQ §0:9 / §1.1:36 / §3.6:78 / §6:242 / §8:274；StoreSetCL:164；TB:115。

**机械门 1（开口标记普查）结果**
普查模式：`STILL OPEN|still open`（3 命中，均为动词/墓志描述）、`OPEN`（2 命中，均为 ADR §20 自身未定值的 `ls_insts[]` 深度：Block:177 与 VectorLSQ:70 口径一致）、`TBD`（3 命中，均为"已关闭"陈述）、`pending|PENDING|未决|待定`（全部为机制术语：pending table / class-pending bits / walk pending / `uq_pending`）、`FLAGGED|[GAP|unresolved|no ruled`（全部带墓志或"RULED/CLOSED"）、`ARCHITECT CHOICE|RULING OWED|ARCHITECT ITEM`（4 处：Block:82/507/637 的 generation-tag 备选、VSQ:319 与 Block I19 的 `[ring-distance-sizing]` residual、MergeBuffer:83 的 `lq_idx` 界、TB:106 的 `ic_squash` 源类）。
**结论：无"裁决已关闭、规格仍读作 open"的残留。** ADR §19/§20 自称"flag list EMPTY"在本单元范围内成立。

**机械门 2（端口接缝矩阵，R1–R6 相关边）**

| 边 | 生产者 | 消费者 | 载荷/界 | 结论 |
|---|---|---|---|---|
| `reserve_credits` | parent W1（§1.2b:54） | PSQ §1.1:39 | `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`，1 call | 两侧齐全、一致 |
| `redirect_clean`（cancel 信用） | VSQ §3.3 | PSQ §1.1:44 | `(tid, boundary_vsq_id)`，≤1/cycle；返回由 PSQ 自算 | 一致；VSQ 侧无 `credit_return` |
| `write_addr` | StoreUnit §1.1:67 | PSQ §1.1:40 | 见 **A2-M2** | **调用方漏 `tid`** |
| `uop_drained(tid, vsq_id)` | PSQ §3.5:194（drain pop） | parent W20:78 → VSQ §1.2:48 / §3.2 #1a | `(tid, vsq_id)`，事件边 | 两侧齐全、一致 |
| `generation_alloc` | LoadUnit §3.1a #3 / 标量 s0 | LRQ §1.1:40 | `(tid, cflows[…] ≤ MaxFlowNum)` → `[(lq_idx, lrq_idx)]` 组合返回 | 一致 |
| 五前沿发布 | parent §3.4 | RAW §1.3:65、VSQ §1.3:49、LRQ §1.3:52–55、TB §4 | VSQ-id 前缀指针 | 两侧齐全；命名见 **A2-m2** |
| `sta_done` | PSQ §2:77 / §3.1 | 两 fact（PSQ §3.4/§3.8）→ parent 发布 | per-`vsq_id` | 生产者侧齐全；VSQ 侧缺口见 **A2-M1/A2-m4** |
| `nsLsElem_resv[vsq_id]` | parent W1（admission 边） | PSQ §2:69 / §3.7:220 | 与 `reserve_credits` 同键 | 一致 |

**未能核实 / 本单元边界外**
1. **未运行任何测试或代码核查**（硬性约束）；所有结论均为规格文本层面的静态比对，`verified` 指"已展开该行原文确认"，不等于运行时验证。
2. `Z:/home/cp/gem5/src/cpu/pyo3/docs/block_testplan/` 的 15 份测试计划未纳入（ADR §17 `g-testplan` 将其延后），故 §6 测试行所引用的 `.py` 文件是否存在未核实。
3. TB:106 的 `ic_squash` 源类（R3 Q-15 / F-22 的架构项）在 ADR §12/§13 中无对应裁决，本单元不作判定；仅登记为"预算外的一条活架构项"。
4. ADR §14–§19 的裁决（G-1…G-13、`[g-*]`）只在本单元需要的范围内（G-1 carve-out、G-3/G-3 AMENDMENT、G-6、G-9、G-11、g-P5、g-L11）被交叉核对，其余未逐条复查。
5. Block §2.2 的 `ls_insts[]` 深度（`OPEN`）、`[ring-distance-sizing]`（PARTLY CLOSED）与 MergeBuffer:83 的 `lq_idx` 界属 ADR 自身保留的 residual，未升格为缺陷（A2-M3 仅登记其跨文件供给缺口）。
6. 行宽 >2000 字符的行经 `fold -w 170..190` 展开后阅读；极少数超长行的尾段若被截断，可能漏见行末的例外括注（已对每条 finding 的证据行做整行展开确认）。

## Counts: B=0 M=3 m=5
