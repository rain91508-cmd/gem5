# B1 — id 家族 / 字段宽度 / 未声明输出边（对抗性复核）

复核材料：`/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/` 下 15 个 `LSQv2_*.md`（另核验 `LSQ_Block_Spec.md`、`Commit_Block_Spec.md`、`ROB_Block_Spec.md`、`LQCoreCL_SubBlock_Spec.md`、`LSQParentCL_SubBlock_Spec.md` 中的 sre_id 定义/说明站点）。
独立性：未打开 `docs/reviews/**` 下任何他人报告；未读 status.md / session_log.md / plans / pymtl3。所有行号均为本次实测行号。

---

### B1-1 — 判定: 推翻（保留一条澄清型 Minor）

- 核对路径:
  - `LSQv2_Block_Spec.md:124`（"Widths are symbolic (`ceil(log2(N))`)"）、`:126`、`:128`–`:138`（one width home 表）、`:149`（`IdxW(N) := ceil(log2(N))`）、`:66`（Space/predicate row）、`:131`（LQIdW 行）、`:133`（VsIdxW 行）、`:134`（VSQIdW 行）、`:184`/`:187`/`:188`/`:189`（§2.2 容量）、`:209`/`:211`/`:212`/`:213`（§2.3 分档）、`:256`–`:257`、`:272`–`:274`（§2.6）、`:282`、`:622`（§7 sweep 的 LQIdW 条目）
  - `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:18`、`:29`、`:72`、`:73`、`:203`
  - `LSQv2_LoadQueueRAR_SubBlock_Spec.md:75`、`:107`、`:115`
- 原文事实（≤5 行）:
  1. `VLQSize` = 120（parity）/ 24（§2.4 缩放）/ 240 / 480（Block:184、:212）；`LRQSize` = 120/24/256/512（:187、:211）；`VSQSize` = 128/32/256/512（:188、:213）；`PSQSize` = 64/16/128/256（:189、:209）——**store 侧全部是 2 的幂**。
  2. "低位即 slot" 确有其文：Block:130（`LQIdxW` = "the low `IdxW(VLQSize)` bits of the load-side key"）、Block:131（"the slot index stays the low `IdxW(VLQSize)` bits"）、VLQ:73（"the slot is the low `IdxW(VLQSize)` bits"）。
  3. 同一句里 Block:131 给出另一构造："The `IdxW(VLQSize)` entry bits are extended with `e = 2` extra high bits, **incremented whenever the ring's allocation pointer wraps**"；VLQ:29/:72 给出 "the physical slot is `ptr mod VLQSize`"。
  4. Block:66/:131、VLQ:29/:203、RAR:75 一致写明 "Safe distance is 2^(m−1); the `2·VLQSize` form holds only when VLQSize is a power of 2 (at VLQSize=120, 2^(m−1)=256 ≠ 240)"。
  5. Block:622 直接点名并驳回本类异议："'not a power of two, no width implements it' was a **category error**: the +2 extension is a width, and `LQIdxW` remains the slot index, never a compare width"。
- 反证尝试:
  - **packed 读法（成立）**：把年龄键读成 `{wrap:2, slot:7}`，wrap 域随环回（每 120 次分配）+1、低位域即 0..119 的槽号，则 Block:130/131 与 VLQ:73 的"低位=槽"**为真**，且 VLQ:72 的 `ptr mod VLQSize` 同时为真（`ptr` = 原始分配计数器，槽 = ptr mod 120 = 低位域）。此读法下 `is_after` 的 MSB 律仍精确：活窗口 ≤ 120 项，跨一次环回时 packed 距离 = d + 8k ≤ 119 + 8 = 127 < 2^(m−1) = 256，不发生符号翻转；所谓"id 空洞"（每个 128 块有 8 个不可达值）不产生错判，且 Block:66 与 RAR:107 的 liveness gate（先读 `allocated`/valid，stale 目标一律释放而不过比）覆盖跨 480 次分配的混叠。
  - **contiguous 读法（被自身文本否定）**：若年龄键是 Block:134 为 VSQ 陈述的 "modulo-2^m sequence number"，则 VLQSize=120 时低位 ≠ 槽——这正是指控所依赖的读法；但 Block:134 的那句话属于 `VSQIdW` 行（VSQSize=128 时二者重合，行 133 明确注明 "128 is a power of two, so the modulo lines up"），load 行 131 并未复述"连续序号"，只说"e=2 高位随环回递增 + 低位仍是槽"。
  - 结论：存在使全部站点同时成立的读法，故"非 2 幂 → 低位抽取失效 → 年龄比较错判/id 空洞"这一 Blocker 链条不成立；规范甚至预先反驳了它（Block:622）。
- 指控表述有误之处: "**store 侧 24 同样非 2 幂**" 不实。24 是 **load 侧** `VLQSize`/`LRQSize`/`RARSize` 的 §2.4 缩放值（Block:184/:185/:187）；store 侧 `VSQSize`=128/32/256/512、`PSQSize`=64/16/128/256、`ORBSize`=16/8/32/64 全为 2 的幂，故 "128 是 2 的幂"（Block:133）的论证没有被任何 store 侧非 2 幂值反驳。`RAR`/`RAW`/`LRQ`/`PSQ` 槽位来自 FreeList 索引（Block:185/:186/:187/:189），本就不做模/低位映射，不受该问题触及。
- 残留（记 Minor，不作 Blocker）：Block:131 的 "mirrors `VSQIdW`" 与同句 "低位=槽" 只有在 packed 构造下并存，而规范从未**命名**该构造（只有 VSQ 行给出"连续序号"的相反范式）。建议一句澄清：load 年龄键 = {随环回递增的 2 位 wrap, `LQIdxW` 位槽}，非连续 mod-2^m 序号；否则实现者按 VSQ 行套用会得 8 个幻影槽。
- 结论：非 2 幂问题在 §2（Block:130/131/:184/:187）已被同句与 §7 sweep（Block:622）双向预置反驳，年龄比较与 id 空洞两臂均不成立，指控应作**推翻**，只保留"load 侧 id 构造未命名（低位=槽 只在 packed 读法下成立）"这一 Minor 澄清项；"store 侧 24"为指控自身的事实错误。

---

### B1-2 — 判定: 确认(降级为 Major)

- 核对路径:
  - `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:29`、`:35`、`:203`（生产端宽度声明）、`:46`（`ld_wb_ptr` 导出）、`:72`、`:73`
  - `LSQv2_LoadQueueReplay_SubBlock_Spec.md:142`（`C_RAR`）、`:161`、`:240`、`:267`（§7/§8 复述）、`:90`（entry 身份含 `lq_idx`）
  - `LSQv2_LoadQueueRAR_SubBlock_Spec.md:75`、`:115`、`:122`、`:107`
  - `LSQv2_MergeBuffer_SubBlock_Spec.md:49`、`:71`、`:87`
  - `LSQv2_Block_Spec.md:130`、`:131`、`:66`；`LSQv2_StoreSetCL_SubBlock_Spec.md:32`
- 原文事实（≤5 行）:
  1. 生产端：VLQ:29 "**`LQIdxW`** (the slot index — **the width every returned `lq_idx` carries**)"；VLQ:203 "the returned `lq_idx` (§1.1) is **the slot index**"；Block:130 把 `lq_idx`/`entry_id` 归入 `LQIdxW` 行的 Names。
  2. 消费端：LRQ:142 "the compare is over **`LQIdW`**"；LRQ:161/:240/:267、RAR:75/:115/:122、Block:131/:66 同调。
  3. RAR:75 同时给出分工句："compares `lq_idx` **as the load age key at width `LQIdW = IdxW(VLQSize) + 2`** … **`LQIdxW` remains the slot index**"。
  4. MergeBuffer:49/:71 却把同一个值**存成** `LQIdW`："`entry_id` = the uop's VLQ entry (`lq_idx`, **at `LQIdW` width**) … stored at `LQIdW`"。
  5. MergeBuffer:87 给出危害判定："The compare runs over the full `LQIdW` age key (§2), **not the `LQIdxW` slot index** — **a slot-index-only equality would alias across VLQ ring wraps**"。
- 反证尝试:
  - "文本已声明比较宽度，故不存在跨空间误用" — **部分成立**：每一处 `is_after`/`is_before` 站点都显式写了"over `LQIdW`"，因此指控中"把 `LQIdxW` 槽索引当年龄键比较"这一**表述**不准确（应改述为"生产端返回值宽度与消费端存储/比较宽度不一致"）。
  - "可用零扩展化解" — **不成立**：2 个高位是环回计数，**不可能**由 7 位槽值零扩展得到；而 VLQ:29/:203 明文规定返回的就是 LQIdxW 宽的槽索引，全集合无任何截断/扩展/补位规则，Block:131 的 Names 也未把 `lq_idx` 列入 `LQIdW` 行。
  - "多数读法可定案" — **成立，这是降级理由**：MB:49/:71/:87 + RAR:75 + LRQ:142/161/240/267（含 MB:87 的混叠警告）共同要求 `lq_idx` 值是扩展位置；VLQ:35 也说 "allocate ONE **extended position** per request"。唯一一致的解即"`enq_alloc` 返回 `LQIdW` 扩展位置，其低 `LQIdxW` 位用于索引 entry 数组"，可由一句裁决闭合，不需要重设计。
- 结论：`lq_idx` 一名两宽**确证**——生产端 VLQ:29/:203（`LQIdxW` 槽索引）对消费端 LRQ:142/161/240/267、RAR:75/115/122、MergeBuffer:49/71/**87**（存且比于 `LQIdW`，并警告只存槽会跨环回混叠），全集聚合 `LQIdW` 命中 7 文件 32 行、`LQIdxW` 命中 6 文件 19 行，**无一处给出扩展规则**；因唯一自洽解可判且多数站点已偏向扩展读法，定级 **Major**（裁决建议：`enq_alloc` 返回 `LQIdW` 扩展位置，`LQIdxW` 为其低位，Block:130 的 Names 拆分注明）。

---

### B1-3 — 判定: 推翻

- 核对路径:
  - 全集聚合：`LSQv2_*.md` 命中 **8 文件 / 42 行**（RAW 12、Block 7、LSQParentCL 6、LoadUnit 5、LRQ 5、RAR 3、VLQ 2、TestbenchInjection 2）；含 v1 的全目录命中 **15 文件 / 75 行**。
  - 定义处：`LSQ_Block_Spec.md:331`（`sre_id` | **`SREIdW`** | "**SRE-cancel (ADR 0042):** the load's SRE id (**from Dispatch's `iq_req.sre_id`**), persisted so both violation fire sites can hand the invalidated load's epoch to IEW/Commit (`ic_squash_sre_id`). `-1` = not supplied"）；`Commit_Block_Spec.md:40`（`SREIdWidth`，`-1` 哨兵 = hard error，id 0 合法）；`ROB_Block_Spec.md:716`（`_state_sre_list[tid][sid]`、`_state_dispatching_sre_id[tid]` 为 id 空间拥有者）、`ROB_Block_Spec.md:108`；`LQCoreCL_SubBlock_Spec.md:122`、`LSQParentCL_SubBlock_Spec.md:116`（"the load's SRE id, latched for both violation fire sites (Design B)"）
  - v2 侧间接来源/语义说明：`LSQv2_Block_Spec.md:284`–`:286`（"Frozen v1 ports (v1 arguments unchanged…)"、"retained **verbatim**"）、`:295`、`:297`、`:310`、`:324`、`:84`（I13 锚定律：`rob_idx`+`sre_id`、commit-cancellable via SRE epochs）、`:588`；`LSQv2_LoadUnit_SubBlock_Spec.md:60`（"the violation/nuke identity, **SRE anchors**"）；`LSQv2_LoadQueueRAW_SubBlock_Spec.md:9`、`:81`（entry 携带 sre_id 的理由："the violating load is passive"）
- 原文事实（≤5 行）:
  1. `sre_id` 的**宽度行 + 来源行确实存在**：`LSQ_Block_Spec.md:331` 给出 `SREIdW` 与 "from Dispatch's `iq_req.sre_id`"。
  2. v2 明确以 v1 参数表为准：Block:284 标题 "Frozen v1 ports (v1 arguments unchanged…)"、Block:286 "the v1 argument list … is retained **verbatim**"。
  3. v2 内另有两处"由上游携带"式说明：Block:288 "**dispatch-latched** fields … `(tid, rob_idx, sre_id, pc, …)`"、RAW:81（entry 持 sre_id 的动因）。
  4. 全 v2 集内**没有** `SREIdW`/`SREIdWidth` 字样（实测 0 命中），Block §2 的 one-width-home 表（Block:128–149）也无该宽度行。
  5. v2 未在任何 sre_id 站点回指 `LSQ_Block_Spec.md:331`。
- 反证尝试:
  - 指控的强形式"全规范集零定义处"经全 `block_spec_cl` 检索**为假**（LSQ:331 + Commit:40 + ROB:716 三点即构成定义与来源链）。
  - 弱形式"15 个 `LSQv2_*` 文件内零定义"字面为真，但 Block:284/286 的"v1 参数逐字冻结"把 v1 定义行纳入 v2 的规范依据，且 Block:84（I13）与 LoadUnit:60 给出语义与携带方说明，故不构成"来源缺失"。
- 残留（记 Minor）：`SREIdW` 未进入 Block §2 的 one-width-home 表（Block:128–149/:282 自称"index/tag 宽度只在此定义一次"），且 v2 的 42 个使用站点无一站回指 v1:331 —— 属"宽度之家自我声明"的违反项，可由一行引用闭合。
- 结论：**推翻**——sre_id 在 8 个 `LSQv2_*` 文件 42 行使用（全集 15 文件 75 行），其宽度与来源在 `LSQ_Block_Spec.md:331`（`SREIdW`，"from Dispatch's `iq_req.sre_id`"）、`Commit_Block_Spec.md:40`（`SREIdWidth`/哨兵）、`ROB_Block_Spec.md:716`（id 空间拥有者）均有定义，v2 经 Block:284/:286 的 v1 逐字冻结继承；仅残留 "`SREIdW` 未列入 Block §2 宽度之家且 v2 未回指" 的 Minor。

---

### B1-4 — 判定: 确认(降级为 Major)

- 核对路径:
  - `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:98`（§3.3 交付形态）、`:213`、`:215`（§8 裁决记录）、`:51`–`:53`（§1.3 CallerIfcCL Outputs）、`:42`–`:49`（§1.2 组合读表）、`:37`（`dst_initialised_set` 反例：确有端口）
  - `LSQv2_LoadQueueReplay_SubBlock_Spec.md:167`（§3.5 交付方）、`:67`–`:73`（§1.3 输出表）、`:75`–`:77`（§1.4 CallerIfcCL Outputs）
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:32`–`:47`（§1.2a 组合读 mesh，含 :44 的 `ld_wb_ptr` 行）、`:49`–`:92`（§1.2b W 表：实测 W1a–W1g 行 55–61、W2–W25 行 62–92）
  - `LSQv2_Block_Spec.md:417`–`:438`（§3.6 Free (internal) interfaces 清单）、`:640`（§7 `test_vlq_hold.py`）、`:335`（§14 G-4 生命周期）
- 原文事实（≤5 行）:
  1. `lq_free_edge` 全集仅 4 行（VLQ:98/:213/:215、LRQ:167）；Block 全文 0 次，PSQ/VSQ 0 次，parent §1.2a/§1.2b 均无该行。
  2. VLQ:98 "**The hold's DELIVERY FORM** (derived at close-out — **no counter, no new port**) … the LRQ delivers it as the `lq_free_edge(lq_idx)` condition (LRQ §3.5)"。
  3. VLQ:213 "RESOLUTION: **no such count, port, W-row or export is owed**"；LRQ:167 "each entry knows its `lq_idx` at birth; **no new port**, no echo counter"。
  4. VLQ §1.3（:53）"None. The VLQ never calls out"；LRQ §1.3 输出表（:69–:73）只列 `reissue_out`、`stale_count`/`has_stale`；LRQ §1.4（:75–:77）只有 `kill_cflow`。
  5. parent §1.2a 表头自称"**every cross-child read goes through the parent**"（:32），并已为反向的 VLQ→RAR/LRQ 读 `ld_wb_ptr` 立行（:44）。
- 反证尝试:
  - "机制未定义" — **不成立**（此点应驳回指控）：三处一致裁决 + Block:640 的 `test_vlq_hold.py` 测试义务，事件语义被完整定义（"the last of a uop's LRQ entries to free — marked OR completed"，按 `lq_idx` 计数、非按 mark），故 VLQ 的 hold 不是悬空引用，指控所称"无交付面"在语义层面为假。
  - "属 Block §3.6 free-internal 类，故无需行" — **部分成立**：§3.6（:419）以 "readiness vectors / queue-internal pointer shapes" 等开放类覆盖内部边，且 :439 允许同批变更；但 §3.6 清单里既无 `lq_free_edge` 之名，也没有任何一句把它归入该类，而 §1.2a 的 preamble 是无例外的"every cross-child read"，两句直接相抵。
  - 故真实缺陷是"跨 child 条件的**载体**（mesh 行 / §3.6 类成员）缺失"，不是"唯一交付面无定义"。同类问题在 VLQ:37 有正例——`dst_initialised_set` 就同时有端口与 "Parent W-row (new) routing MB → VLQ"。
- 结论：`lq_free_edge` 实测 4 站点（VLQ:98/:213/:215 + LRQ:167），Block §3/parent §1.2a–§1.2b（W 行实测 55–61、62–92）/PSQ/VSQ 均为 0；交付形态被 VLQ:98 与 LRQ:167 三次明文裁决为"no counter, no new port"并有 Block:640 测试锚点，因此"零交付面 → Blocker"不成立，但它与 parent §1.2a "every cross-child read goes through the parent"（:32，:44 为对照正例）相抵，定级 **Major**（补一行 mesh/§3.6 类成员即可）。

---

### B1-5 — 判定: 推翻

- 核对路径:
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:65`–`:67`（§1.3 CallerIfcCL Outputs 全文）、`:53`–`:63`（§1.2 Responses and reads，:63 为 `uop_drained` transport 命名）、`:225`、`:227`（§3.5 pop 与 fire 规则）、`:243`、`:251`、`:253`（§3.6 site 2 + W4b 归属）、`:281`、`:285`、`:287`（§3.9 site 3 + W4b）、`:301`、`:327`–`:333`（§6 测试义务）、`:365`、`:367`、`:380`、`:389`–`:404`（§7/§8 裁决）
  - `LSQv2_LoadQueueRAW_SubBlock_Spec.md:46`（§1.1 `store_addr_writeback` 行：payload 与宽度之家 + 三站点列全）、`:111`、`:126`、`:165`、`:187`、`:226`
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:85`（**W20** 行）、`:87`（**W4b** 行）、`:65`（W4 行内文指 site 2/3 ride W4b）、`:51`（行册注："plus the six suffixed rows W2a, W18a, W18b, W19b, W4a, W4b"）、`:163`、`:186`、`:236`、`:286`、`:291`、`:295`、`:315`
  - `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:89`、`:237`（消费端）；`LSQv2_StoreSetCL_SubBlock_Spec.md:4`（W20 挂接）；`LSQv2_TestbenchInjection_Spec.md:174`
  - `LSQv2_LoadQueueReplay_SubBlock_Spec.md:67`–`:73`（§1.3 `reissue_out` 行，:71）、`:264`；`LSQv2_LoadUnit_SubBlock_Spec.md:62`（§1.1 `lrq_reissue` callee 行）、`:5`、`:50`、`:236`、`:318`；`LSQv2_VectorLSQ_SubBlock_Spec.md:177`
  - `LSQv2_Block_Spec.md:417`–`:438`（§3.6 Free (internal) interfaces；:419 清单、:439 变更规则）、`:284`–`:330`（§3.1 frozen ports 表）、`:622`
- 原文事实（≤5 行，实测名集合与差集）:
  1. PSQ §1.3（仅 :67 一段）按端口名计出现：`dcache_store_pa_req`、`translate_req`（W4a）；差集 = {`store_addr_writeback`, `uop_drained`}。
  2. 但 :67 **同一段**已写 "**`W4b` owns BOTH PSQ-side RAW fires** … §3.6 site 2, §3.9 site 3"；parent §1.2b 实测有 W4b 行（:87）与 W20 行（:85）。
  3. `store_addr_writeback` 的 payload/宽度在 **RAW §1.1 :46**：`(tid, stores: [(rob_idx, vsq_id, paddr(line), byte_present, whole_line)] ≤ MaxFlowNum + storeAddrPorts)`，且该行同一格点名两个 PSQ 侧 fire site。
  4. `uop_drained` 在本体 §1.2 :63、§3.5 :225（"ONE VEC CALL per cycle carrying up to N `vsq_id`s"）、§6 :328/:333、§7 :380 声明；消费端 VSQ :89/:237；`LSQv2_Block_Spec.md` 全文对该名 0 命中。
  5. `reissue_out`：LRQ §1.3 :71 声明并显式裁决"**NOT** to the issue router's load entry and **NOT** on parent W2"，标题即 "Output (**free internal interface**, Block §3.6)"；消费端 LoadUnit §1.1 :62 `lrq_reissue` 有行；parent §1.2b 与 Block 全文实测 0 行/0 次。
- 反证尝试:
  - 指控"payload 与宽度**只**出现在 §3.6 约 243/245 行" —— **为假**：宽度与 payload 的规范之家是 RAW §1.1 :46（PSQ :285 亦回指"RAW §1.1's `store_addr_writeback` row carries …"）；§3.6 :243 只谈"同一 payload 形状、第二站点由 PSQ 自身 Layer 4 发起"。
  - 指控"`uop_drained`/W4b 未列入 §1.3" —— 字面**为真**，但两条边在同文件其余节（§1.2/§3.5/§3.6/§3.9/§6/§7）、parent W 表（:85/:87）、消费端（VSQ :89/:237、StoreSetCL :4）与 TB 义务（:174）四处齐备；§1.3 段首本就写"Via the parent bridge (W10/W11 …)"，即把输出路由交给 W 行。故是**节内枚举不完整/归类不一致**，非"未声明输出边"。
  - 指控"`reissue_out` 在 parent §1.2b 与 Block 全文无行 → 未声明" —— **为假**：Block §3.6 :417/:419 定义的 "Free (internal) interfaces" 类（含 "all queue-internal pointer … shapes"、"stage handshakes"、"readiness vectors"，:439 允许同批变更）按类定义不需要 W 行；LRQ :71 还专门论证该边若走 W2 会被当作新请求重读操作数组（违反 §0 replay-identity 与 ADR 0043 §1），即"无行"是被裁决的设计选择，双端端口（LRQ §1.3 :71 ↔ LoadUnit §1.1 :62）均已声明。
  - 指控行号有误之处：称"parent §1.2b W 表（**38 行**）" —— :38 属 §1.2a 的 `reader_guard` 行；§1.2b 表起于 :49，实测 W 行落在 :55–:61（W1a–W1g）与 :62–:92（W2、W2a、W3、W4、W4a、W4b、W5、W6a、W6b、W7–W19、W18a、W18b、W19b、W20–W25）。
- 结论：三条"未声明输出边"均**推翻**——`store_addr_writeback` 的宽度/payload 之家为 RAW §1.1 :46 且 PSQ §1.3 :67 已把两处 PSQ 侧 fire 归给 parent W4b（:87），`uop_drained` 在 PSQ §1.2 :63/§3.5 :225/§6 :328 与 parent W20（:85）、VSQ :89/:237 全线声明，`reissue_out` 属 Block §3.6（:417–:419）free-internal 类且双端（LRQ :71 ↔ LoadUnit :62）齐备、parent 无行是 :71 明文裁决；仅残留"PSQ §1.3 未把这两条边按端口名列出"与"`uop_drained`/`reissue_out` 在 LSQv2_Block_Spec.md 全文 0 命中"两条版式/枚举 Minor。指控引用的 "parent §1.2b 38 行" 定位有误，正确为 :55–:61 与 :62–:92。

---

## 汇总表

| 编号 | 判定 | 关键实测 |
|---|---|---|
| B1-1 | 推翻（留 Minor 澄清） | Block:131/622/66 已双向预置；store 侧容量 128/64/16/32 全为 2 幂，"store 侧 24" 为指控事实错误 |
| B1-2 | 确认（降级 Major） | VLQ:29/:203 对 LRQ:142/161/240/267 + RAR:75/115/122 + MB:49/71/87；LQIdW 32 行/7 文件，LQIdxW 19 行/6 文件，无扩展规则 |
| B1-3 | 推翻 | v2 内 8 文件 42 行；定义在 LSQ:331（SREIdW + "from Dispatch's iq_req.sre_id"）、Commit:40、ROB:716；Block:284/286 逐字继承 |
| B1-4 | 确认（降级 Major） | 仅 4 站点（VLQ:98/213/215 + LRQ:167）；三处明文"no new port"且 Block:640 有测试；与 parent §1.2a :32/:44 相抵 |
| B1-5 | 推翻 | RAW §1.1:46 为 payload 之家；parent W20:85 / W4b:87 实存；reissue_out 属 §3.6 free-internal（:417–:419），LRQ:71 ↔ LoadUnit:62 双端声明 |
