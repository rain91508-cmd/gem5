# A6 — VSQ + StoreSetCL 子块规格评审（Phase 1 / Analyzer）

> **评审对象**
> 1. `src/cpu/pyo3/docs/block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md`（283 行；下文称 **VSQ**）
> 2. `src/cpu/pyo3/docs/block_spec_cl/LSQv2_StoreSetCL_SubBlock_Spec.md`（204 行；下文称 **SSCL**）
>
> **权威源**：ADR 0043（`0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`，§1–§19，全文 237 行已通读）；
> 辅助：ADR 0042（位置作年龄键 / 半环比较）、ADR 0035（LFST populate-at-dispatch / clear-at-translation）、
> 计划 `2026-10-03-plan-set-lsq-v2-refinement.md`（Rev S3 —— 其 VSQ/StoreSet 条目均为 ADR 0043 之前的遗留，
> 已被 ADR 0043 §8 整体 supersede，未发现 ADR 之外的独立未落地项）。
> **本文件只做分析，不修改任何被评审文件。** 基线 `eabc1d9e62`。

---

## 1. 裁决覆盖矩阵

判定四态：`已落地` / `部分落地` / `未落地` / `与裁决矛盾`。
“部分落地”= 主体已写但机制闭包缺一环；“与裁决矛盾”= 文字与已生效裁决相反（含本文件内部自相矛盾）。

| 裁决 ID | 判定 | 文件 § / 行号锚点 | 备注 |
|---|---|---|---|
| §2（per-uop VSQ 条目 + dispatch 预留 + STA 释放；masked-off 不分配；born-`vec_inactive` 删除） | 已落地 | VSQ §0 I1:18 / §0 I15:21 / §3.1 #1–#2:95–96 / §5:206 | `grep vec_inactive\|marker bundle\|paddr2` 在两文件 = 0（仅他文件的 strike 注） |
| §2a（VSQ 条目释放条件 = 整条 cflow 链表排放完 ∧ freed ∧ ORB-empty） | **部分落地** | VSQ §3.2 #1a:103、§3.3b:142 | 条件写对了，但**释放的触发源只有 `uop_drained` 边**，纯占位符无 cflow ⇒ 无生产者；见 F-VSQ-1（B） |
| §3（VSQ id 作年龄基准 + 预算年龄矩阵；VSQ 是矩阵的 HOME；条目成链，**VSQ 条目持有链表头**） | **部分落地** | VSQ §1.3 `age_matrix`:59（HOME/M6 ✓）、§0 I17:19 | **VSQ §2 没有 link-head 字段**，而 ADR §3、parent W12:67、PSQ §2:66 三处都把链表头归给 VSQ；见 F-VSQ-2（M） |
| §3（年龄矩阵在需要时已可用 —— id 在 dispatch 组合式返回） | 已落地 | VSQ §1.1 `enq_alloc`:36（组合式返回 + `sq_snap` 同拍可读）、§1.4:67 | 矩阵是 id 空间的静态关系，不依赖运行时构建，需要时恒定可用 ✓ |
| §4（统一 line+bitmap 键 / I16 站内保护） | 已落地（无站点） | VSQ §7:265（明确 “no site here”） | 两文件均不承载该机制 |
| §5（ORB 双向 swap / 可见性前沿） | 已落地（消费侧） | VSQ §1.2 cflow-resident:50、§0 R1-AMENDED (d):16 | 机制家在 PSQ；VSQ 只消费事实 |
| §6（NSQ：credit 不足的向量 store 停泊 / 标量 stall） | 已落地 | VSQ §3.1 #1:95（`(credits ≥ nsLsElem ∨ NSQ-slot-free)`）、§0 I1:18 | 与 §19 g-7 的 §3.1 #1/#2 非对称一致 |
| §7 / §7a（单地址；UnalignQueue 删除；`nsLsElem`/`psLsElem` 命名） | 已落地 | VSQ §5:206、§2 nsLsElem:78、§7:228/242 | `nsLsElem = 1` 残留 = 0 |
| §8（D-1=B + R1 逐 uop head drain + R2 drain-then-trap + R3 + vstart 三态 + STD 路由） | 已落地 | VSQ §3.2 #1b–#5:111–129、§3.5:160–162 | R2/R3 + `vstart` 归属见下条 |
| §8 / §17 `g-13`（**VSQ head walk** 拥有 R2/R3 并计算 `elem`；非 §14 G-13） | 已落地 | VSQ §3.2 #3:125、§3.5:162、§7:256、§8:270 | **ID 碰撞核对通过**：全文件 `grep G-13` = 0，只引 §17 `g-13`（head walk），未误引已废的 §14 G-13（跨行高侧） |
| §9（向量 store **有** LFST 条目，CSR 门控，**per-uop**；向量 load SSIT 查训在 instruction PC；RAW 回退） | **部分落地** | SSCL §1.1 `alloc_store`:45（per-uop + CSR gate）、§0:20、§3.1 #4:86、§5:154、§6 `test_vector_lfst_csr.py`:162 | 语义齐；但 **§1 接口表无 `VEC_LFST_ENABLE` 静态配置输入行**，见 F-SSCL-3（M） |
| §10（VSQ-only 屏障占位符 + 六伴侣） | 已落地 | VSQ §3.6 #1–#6:166–173 | 六条逐条对上；`sc_released`/`non_spec_release` 均已退休（`grep` = 0） |
| §10（VSQ-id 排序前沿 + `sq_snap` 变 VSQ id） | 已落地 | VSQ §0 I17:19（**五**个前沿）、§3.3a:152 | 五指针（含 `data_ready`）与 parent §3.4:145 一致 |
| §10（AMO-DRAIN / C-12：aq-load 锚点共享 load 的 `rob_idx`） | 已落地 | VSQ §2 rob_idx:76、§3.6:175 | 与 ADR §19 g-10 的匹配键要求吻合 |
| §11（credit-metered sizing / 无指令级 PSQ 约束） | 已落地（消费侧） | VSQ §3.1 #1:95、§5:208（本结构无 credit） | — |
| §12 R1（`sq_snap` 在指令 dispatch 位置、**自身预留之前**取样） | 已落地 | VSQ §0 R1:15、§3.1 #2:96、§3.3a:152、§6:215 | — |
| §12 R2（PSQ 拥有 `free_credits`，parent 组合式读） | 已落地 | VSQ §3.1 #1:95、§5:208 | VSQ 无 credit FF ✓ |
| §12 R3（LRQ 分配点） | 不适用 | — | 本组无站点 |
| §12 R4（RETIRE ≠ FREE；两个指针；条目保留槽位与年龄键至 fully-drained） | 已落地 | VSQ §0 R4:17、§2:71/73–85、§3.2 #1a/#1b:103/111、§5:207 | 双事件、双指针、STO-5 作用域修正均到位 |
| §13 R5（可见性条件统一 + **R1 AMENDED** 三合取 retire 门） | 已落地 | VSQ §0:16、§1.2:49–51、§3.2 #1b:111–123、§3.4:158 | 含 G-1 vacuous 出罪 + 故障/NC 出罪 + 占位符出罪 ✓ |
| §13（活性不变式：ORB cflow 不能 drain；promote-oldest ⇒ 单调） | 已落地 | VSQ §0 (d):16、§3.2 #1b (a):122 | — |
| §14 G-1（`raw_check_complete` = 到达结论 **或 vacuous**；第三个 fire 点） | 已落地（消费侧） | VSQ §1.2:51、§3.2 #1b 合取 3:116、§7:238 | 三个 fire 点齐（STA-s1 / promotion / §3.9 延迟） |
| §14 G-3（parent 发布第四个指针 `retire_ready`） | 已落地 | VSQ §0 I17:19、§1.2:49、§3.2 #1b:114、§7:239 | walk 读指针而非直接读 PSQ ✓（不新增 PSQ→VSQ 自由内部接口） |
| §14 G-3 AMENDMENT（SETTLED ESCAPE） | 已落地 | VSQ §3.2 #1b:118、§3.2 #1a:103、§7:243 | “drained ⇒ 离开候选集” 与 settling 事件都写明 |
| §14 G-10（VSQ 计算 cancel 的 credit 返还）—— **已被 §15 R1 推翻** | 已落地（正确采用推翻后形式） | VSQ §1.1:38、§1.2:47、§2:78、§3.3 step 3:137、§8:275（`[g-20]` 墓碑） | 未残留 VSQ 求和 |
| §14 F1-B（RAW fire 每 (cflow, epoch) 一次，重提升重发） | 已落地（交叉引用） | VSQ §1.2:51、§7:245 | 机制家在 PSQ §3.6/§3.9 |
| §14 R4 AMENDMENT（no-alias 靠**环距界**，非 free 规则） | **部分落地** | VSQ §3.3b:142–150 | 界**已陈述且是硬 assert**，但明确写着“若构造上无法保证则改用 generation tag，**架构师选择，本文件不裁定**” ⇒ 安全未证明；见 §4 专项 |
| §15 R1（PSQ 计算 cancel credit 返还；`redirect_clean` 无 `credit_return`） | 已落地 | VSQ §1.1:38、§1.2:47、§3.3 step 3:137、§6:219 | 与 PSQ §2 `sta_nsLsElem` 对齐 |
| §15 R4（跨行标量 = 两条 cflow；UQ 删除；**标量 `nsLsElem = 2`**） | 已落地 | VSQ §0 I1:18、§3.1 #1:95、§7:242、§6:219 | 与 parent §3.1 / PSQ 一致 |
| §16 `g-P5`（PSQ drain pop → 新 W-row **W20 `uop_drained`**） | 已落地 | VSQ §1.2:48、§3.2 #1a:103、§4.2:198、§7:255、§8:273；SSCL §0:19、§3.4 #5:118、§1.1:49 | 两文件链条一致：PSQ pop → W20 → VSQ FREE/DEALLOC → parent 8b → `free_store` ✓；parent W20:78 实存 |
| §16 `g-L11`（第五前沿 `data_ready`，VSQ 不产不消） | 已落地 | VSQ §0 I17:19、§1.3:60、§7:262 | 明确“无 VSQ 侧字段喂它” ✓ |
| §16 `g-PE`（reader_guard 是 PSQ 内部，不发布） | 已落地 | SSCL §5:153（声明无 guard 端口，并点名 LFST walk 是第 9 个 reader 站点） | 与 ADR §16 一致 |
| §17 `g-11`（`sc_released`/`non_spec_release` 全退休；VSQ 是声明 HOME） | 已落地 | VSQ §0 ADRs-carried:9、§3.6 #1:168、§7:261、§8:276 | `grep sc_released\|non_spec_release` = 0（仅墓碑） |
| §17 `g-22`（StoreSet 四个尺寸归 Block §2.2，SSCL 为 citor） | 已落地 | SSCL §0:24、§2:65/66/68/69、§5:146、§8:195 | Block §2.2:172–175 四行实存 ✓；本文件不复述数字 ✓ |
| §17 `g-P2`（`updateLFST` → `mark_store_addr_ready`） | 已落地 | SSCL §1.1:47、§5:152、§7:175/184、§8:191/193 | `grep updateLFST` 在 SSCL = 0 ✓ |
| §17 `g-P7`（移除 callee = `free_store(tid, vsq_id)`，扇出行 **8b**） | 已落地 | SSCL §1.1:49、§3.4 #5:118、§4:141、§6:164、§8:196；parent §8:266 | 与 parent W20:78 的 “order 8b” 一致；旧 “order 9” 已划掉 |
| §17 `g-L13`（`rar_reg` 删除） | 已落地 | VSQ §0 ADRs-carried:9、§7:260 | VSQ 无该成员 ✓ |
| §17 `g-V4` / `g-V4-adjacent`（通知面 = `set_store_delivery_done`；路由 W19/W19b；RAW 半归 `g-16` 的 W4a） | 已落地 | VSQ §1.1:40、§7:257/258、§8:272 | parent W19:76、W19b:77 实存 ✓ |
| §18 `g-9`（向量 LFST CSR = `slvpredctl.VEC_LFST_ENABLE`，bit 9，`0x5C2`，复位 0） | **部分落地** | SSCL §5:149（名字/地址/复位以散文写出）、§8:190、§8:204 §8 | **(a)** §1 接口表无 `VEC_LFST_ENABLE` 输入行（ADR 明文要求 “StoreSetCL §5 gains the interface row”）；**(b)** §0:25 / §5:149 / §7:184 仍写 “open / STILL OPEN / LEFT OPEN”，与 §8:190/§8:204 “CLOSED” 自相矛盾 |
| §18 `accept_vec_uop` | 不适用 | — | 本组无站点 |
| §18 **`g-store-pc-carrier`**（PSQ 侧 fire 只带 `vsq_id`，由 **SSCL 用自己的 per-`vsq_id` storeList 解析 `store_pc`**） | **未落地** | SSCL §2 `state_storeList`:67 = `{valid, vsq_id, ssid, rob_idx, addr_ready}`（**无 `pc`**）；§1.1:45 的 `alloc_store` **收 `pc` 但不存**；`grep store_pc\|g-store-pc-carrier` 在 SSCL = 0 | RAW §8:215 已判 CLOSED 并引 “StoreSetCL §1.1:45”，但机制不存在；见 §3 专项 |
| §19 `g-7`（`bc_free_sq_entries` = `min(VSQ-free, floor(free_credits / 2))`） | **与裁决矛盾**（归属在 parent/Block，本文件措辞过期） | VSQ §7:264 “`g-7` (cross-ref, **OPEN** …) **Not ruled by ADR §16/§17**”、§8:279 “[g-7 — **STILL OPEN** … Not ruled by ADR §16/§17” | ADR §19 已裁；parent §3.4:143 与 §8:254 已应用该公式。**VSQ 本身不是该裁决的家**（ADR 只列 parent/Block/PSQ），但本文件把它写成“未裁定/仍开放”是错的 |
| §19 `g-10`（`barrier_processed` 置位者 = parent 现有 rob-keyed ROB-head walk） | **与裁决矛盾**（文件内部自相矛盾） | 同一文件里：§1.1:39 “**RULED, ADR §19 `g-10`**”、§3.6 #1:168 “**The producer is RULED (ADR §19 `g-10`)**” **vs** §8:269 “[g-10 — **STILL OPEN** … **Not ruled by ADR §16/§17**” | §1.1/§3.6 与 ADR §19 + parent §8:255 一致；**§8 的 tombstone 未更新**，同一文件两种状态 |

**汇总**：适用裁决 **34 条** —— 已落地 **26**；部分落地 **5**（§2a、§3、§9、§14 R4 AMENDMENT、§18 g-9）；未落地 **1**（§18 `g-store-pc-carrier`）；与裁决矛盾 **2**（§19 `g-7`、§19 `g-10`，均为 §7/§8 的过期 “open” 措辞）。
此外：`seqnum` 功能性使用 = 0（VSQ 仅冻结端口名 `commit_stores(tid, youngest_seqnum, retire_pos)` 与一处措辞问题，见 F-VSQ-4）；已废模型（per-flow PSQ 槽 / marker bundle / born-`vec_inactive` / `paddr2` / `cross` / LRQ==VLQ / `st_data_ready_vec` / whole-chunk splice / F-59–62 修法 / `nsLsElem = 1`）逐项 grep **全部 0 残留**。

---

## 2. LFST 键专项（SSCL 全部相关行 + 定案）

### 2.1 SSCL 中涉及 LFST 键的全部行

| 行 | 原文要点 |
|---|---|
| §0:17 | “v1's seqnum-keyed tables are **re-keyed to `sq_idx`/`rob_idx`**” + 键空间 gloss：`sq_idx`（`ss_dep`/`producer_sq_idx`/§7 历史写法）与 `vsq_id`（StoreUnit §1.2/§3.2、parent W4、本文件字段/端口行）**指同一个 per-uop store 侧身份**；`alloc_store`/`mark_store_addr_ready` 与所有状态表字段写成 `vsq_id` |
| §0:18 | “`alloc_store` writes **`LFST[ssid] ← vsq_id`** at dispatch” |
| §1.1:44 | `check_inst` 返回 `(ssit_hit, ssid, strict, lfst_valid, producer_sq_idx)` |
| §1.1:45 | `alloc_store`（on hit）：“`LFST[ssid] ← {valid, vsq_id, rob_idx}` … + `storeList` insert `{vsq_id, ssid, rob_idx, addr_ready=False}`（`vsq_id` ≡ this `sq_idx`）” |
| §1.1:47 | `mark_store_addr_ready(vsq_id, ssid, storeSetHit)`：“**Does not write the LFST table**” |
| §2:66 | `state_lfst[LFSTEntries]` = FF array `{valid, vsq_id, rob_idx}` —— “**indexed BY the SSID** … `producer_sq_idx` source for `check_inst`; the stored id is a **VSQ id**” |
| §2 #1:74 | 不变式：`state_lfst[s].valid ⇒ state_storeList` 含 `vsq_id == state_lfst[s].vsq_id` 的活条目 |
| §3.1 #2/#4:84/86 | 读 `state_lfst[ssid]`；`alloc_store` 写 LFST |
| §3.3 #4:110 | “The LFST table is **not** modified here” |
| §3.4 #2:115 | `clear_lfst`：仅当 `state_lfst[entry.ssid].vsq_id == entry.vsq_id` 才置 invalid（gem5 式守卫） |
| §3.4 #5:118 | `free_store` 走**同样**的 `clear_lfst` 步骤 |
| §7:173 | “every `state_storeList`/`state_lfst` **field** that names the store key is `vsq_id` — **including LFST's own key field**” |

### 2.2 定案

**现行键 = `vsq_id`（即 VSQ id），且它是 LFST 的“存储值/载荷键”，不是 LFST 的索引。**

- ADR 0035:40 的 “**LFST keyed by `sq_idx`, not `seqnum`**” 在原文里的含义是：“`state_LFST[ssid]` **stores the producer's SQ entry index**”（同 ADR 0035:41 “`check_inst(pc)` returns `(valid, ssid, producer_sq_idx)`”）。即它否定的是**用 seqnum 当载荷**，规定**载荷是 store 索引**；LFST 的**查表索引从头到尾都是 SSID**（SSCL §2:66 “indexed BY the SSID”，Block §2.6:231 `LFSTEntries == 2^SSIDW` 亦以此为据）。
- 因此 ADR 0035 的 “keyed by sq_idx” 与 SSCL §0:18 的 “`LFST[ssid] ← vsq_id`” **不冲突**：`sq_idx` 是 v1 拼写，`vsq_id` 是 v2 拼写，同一个 store 侧身份（§0:17 的 gloss 已声明）。ADR 0043 不引 0035 也不构成矛盾——0035 只被 0043 §9 在“向量是否给 LFST 条目”这一点上扩展，键的问题上 0043 全文用 VSQ id（§3/§10）默认承接。
- **在空闲表 + ORB 双向 swap 下 `sq_idx`/`vsq_id` 不会漂移**：这是本组的关键结论之一。VSQ id 是**dispatch 时按程序序在 VSQ 环上分配**的（VSQ §3.1 #2），与 PSQ/ORB 的**物理槽位**完全解耦；ORB swap 移动的是 **PSQ/ORB 的 `ps_idx`/`orb_idx`**，从不改 `vsq_id`（ADR §16 `g-PE` 的澄清句：“a swap moves the slot, never the VSQ id”）。所以 `LFST[ssid].vsq_id` 在 promote/evict/re-promote 全程稳定，`mark_store_addr_ready(vsq_id,…)` 与 `free_store(tid, vsq_id)` 都能命中。**真正会漂的是 id 的“回收复用”**（§4 专项），不是 swap。

### 2.3 建议 ruling（不改文件）

1. **RULING A**：LFST 的**索引 = SSID**；LFST 的**载荷键 = VSQ id**，集合内唯一拼写为 **`vsq_id`**；`sq_idx` 只允许出现在 `ss_dep.sq_idx` / `producer_sq_idx` 两个 LoadUnit 面向的消费者名上（并在 SSCL §0 一次性声明别名，现已如此）。
2. **RULING B**：把 SSCL §7:173 的 “**including LFST's own key field**” 改为 “including the LFST's **stored producer field**”——LFST 的 key field 是 SSID，现行措辞与 §2:66 直接冲突（F-SSCL-6）。
3. **RULING C**：SSCL §2 `state_lfst` 的 **`rob_idx` 字段无消费者**（不变式 #1 只比 `vsq_id`，`clear_lfst` 只比 `vsq_id`，`check_inst` 只回 `producer_sq_idx`）→ 要么删，要么说明其为诊断/未来用途（F-SSCL-7）。
4. **需架构师知悉（非本组定）**：ADR 0035 §3 的 “**LFST clear at store address translation**” 在 v2 被替换为 “clear at squash / FREE-DEALLOC”（SSCL §3.3 #4 明文“不改 LFST”）。新不变式（§2 #1：LFST valid ⇒ 有活 storeList 条目）是自洽且安全的（对一个已翻译的 store 的等待会被前沿判定为真空），但 **ADR 0035 未被标记 superseded，替换关系也未在任何文件记录**；建议记一条 “ADR 0035 §3 被 ADR 0043 §9/§17 的 per-uop 模型 superseded（clear 点从 translation 移到 removal）”。同理，ADR 0035 §5 的 “squash 后把 LFST 重算为**最老幸存 store**” 在 v2 变成了直接置 invalid（预测质量略降、安全），也未记录。

---

## 3. `[g-store-pc-carrier]` 专项（是否存在 `pc` 载体）

**结论：判闭但未落地 —— SSCL 侧根本没有 `pc` 载体。**

证据：

- SSCL §2:67 的 `state_storeList` = `{valid, vsq_id, ssid, rob_idx, addr_ready}` —— **无 `pc`**；
- SSCL §1 三个表中**没有** `store_pc_of` / `pc_of` / 任何以 `vsq_id` 为键返回 PC 的读口（§1.3:59 明确 “`check_inst` is the only combinational surface”）；
- `grep store_pc` 在 SSCL = **0**；`grep g-store-pc-carrier` 在 SSCL = **0**（该 id 全集合只出现在 RAW §8:215）；
- SSCL §1.1:45 的 `alloc_store(tid, pc, vsq_id, rob_idx, is_vector_uop?)` **接收 `pc` 但只用于 SSIT 哈希，不入 storeList**；
- ADR §18 的原话是 “the **StoreSetCL resolves `store_pc` from its own per-`vsq_id` `storeList`**, which it **already populates** from `alloc_store(tid, pc, vsq_id, rob_idx, …)`” —— “already populates” 这一前提在规格里**不成立**。

后果：PSQ 侧两个 fire（promotion-time、§3.9 延迟 fire，parent W4b:80）即使按裁决只呈 `vsq_id`，SSCL 也无法组出 `violation(store_pc, load_pc)`（W7/SSCL §1.1:46），这两类 nuke 的 MDP 训练仍然丢失。按 ADR §18 自述，影响是**预测器质量**而非正确性，但**被裁决分配到的文件里机制为零**，属于典型 “判闭未落地”。

建议纠正方向（提机制，不贴 diff）：在 `storeList` 里增一个 `pc` 字段（或独立的 `pc` 表，索引 = `vsq_id`，在 `alloc_store` 写入、在 `free_store`/`squash` 与条目同生命周期失效），并在 §1.1 增加一条解析规则：“PSQ 侧 fire 到达时以 `vsq_id` 查 storeList，命中则取 `pc` 组 `violation(store_pc, load_pc)`；未命中（untracked）则不训练”。同时在 §6 加一条测试义务（PSQ-side fire → 训练调用可成形）。涉及 SSCL §1.1/§2/§3.4/§6 与 RAW §8 / parent W4b，属跨文件改动，**需架构师确认后统一落地**。

---

## 4. `vsq_id` 回收复用安全性专项

**结论：对本条目自身的 cflow 是安全的；对“第三方存活引用”不安全（仅有一条会被触发的硬 assert，没有构造性保证）。这是一个必须由架构师裁定后再实现的正确性问题。**

### 4.1 已闭合的部分（安全）

- **何时可复用**：§3.2 #1a 清 `allocated` 后，下一拍 `enq_alloc` 即可复用（§3.1 #1 只看 `vsq_free ≥ |reqs|`；§4.1 order 3 “freed-this-cycle entries allocatable next edge”）。
- **在飞的 cflow 不会拿到被回收的 id**：FREE/DEALLOC 的前提是**整条 cflow 链表 drained ∧ freed ∧ ORB 驻留为空**（§3.2 #1a:103，PSQ §3.5）。因此该条目在被回收时**已无任何在飞 cflow**；分配又是单调环序、且受 `vsq_free` 门控，绝不会把一个仍 `allocated` 的槽重新发出去。
- **SSCL 侧的复用破损已闭合**：`free_store`（VSQ FREE/DEALLOC → parent 8b）使 `storeList` 唯一性与 LFST liveness 在 id 回收后成立（SSCL §3.4 #5:118 + §2 #2:75 + §6:164 的负例测试）。

### 4.2 未闭合的部分（不安全）

存活引用（`sq_snap`、`ss_dep.sq_idx`、`block_ref`、`mdp_wakeup` 载荷、`C_ST`/`C_SMF`/`C_MA` 的 `is_not_before` 比较）**可以合法地活过条目本身**：ADR §14 的 R4 AMENDMENT 给的反例——“store 提交并完全排放、释放其 id，而更年轻的 load 仍在飞并持有该 id”——是 head-early drain 的设计后果，不是病态情形。

唯一的防线是 VSQ §3.3b:146–150 的**环距界**：

> assert: max over live references of (dealloc frontier − the reference's `sq_snap`) < `VSQSize/2`.

问题有三：

1. **它是 assert（绊线），不是保证**。规格自己写明 “If the bound cannot be guaranteed by construction, the alternative is a **generation tag** on `sq_snap` … **an architect choice, flagged here … not decided in this file**”（§3.3b:150）。也就是：文件承认可能越界，越界即 hard raise（模型中止），而替代方案待裁。
2. **给出的“2× headroom”论证不成立**：§3.3b:150 说 “`VSQSize = 128` vs `PSQSize = 64`（2× headroom）… is what makes the bound comfortable”，但 credit（PSQ+ORB = 80）只约束**带字节的 cflow**，不约束 **allocated 的 VSQ 条目数**——纯占位符（FENCE / aq 锚点）占 1 个 VSQ 条目、**0 credit**（§0:18、§3.1 #1:95），只要 `vsq_free ≥ |reqs|` 就能入队。故 allocated 窗口可逼近 `VSQSize = 128`，远大于 `VSQSize/2 = 64`。
3. **存在合法的触发流**：例如一串 FENCE 占位符（或最老 store 因 ORB-驻留/check-pending 而按 R1-AMENDED 长时间占住 ROB 头）把 dealloc 前沿拖后 ≥64，而其间派发的 load 持有 `sq_snap` ⇒ assert 触发。

### 4.3 建议（架构师裁决项，本组不定）

- **方案 1（优先，改造小）**：把环距界变成**构造性保证**——在 dispatch 接纳条件里加一项 “`(enq_ptr − dealloc_ptr) < VSQSize/2`”（即给 VSQ 一个半环背压项），使 assert 恒不成立；代价是 VSQ 有效容量降到 ~64。
- **方案 2（ADR §14 R4 AMENDMENT 已列的备选）**：`sq_snap`（及其派生的 `ss_dep.sq_idx` / `block_ref`）带 **generation tag**（ADR 0042 的 extended 计数器形态），比较改为 (gen, idx) 全序。代价是触及 load 侧最常用字段的宽度。
- **注意别混淆**：SSCL §3.4 #5 里 “Why not a generation-tagged key: … far more invasive than naming the event that already exists” 只是否决了用它修 **storeList/LFST 陈旧**这一个小问题（已被 `free_store` 解决）；它**没有**、也不能用来回答 §3.3b 的**年龄比较重定 target** 问题。读者不应把该段读成“generation tag 已被否决”。

---

## 5. 发现清单

分级：**B** = 阻塞（正确性/活性/可实现性，必须先解）；**M** = 主要（一致性或机制缺口，会误导实现）；**m** = 次要（措辞/清晰度/HW 表述）。

### 5.0 自我指涉引用核查（逐个确认目标存在）

| 引用 | 目标 | 结果 |
|---|---|---|
| VSQ §1.1 → parent **W1 / W12 / W13 / W17** | LSQParentCL §1.2 表：W1:54、W12:67、W13:68、W17:72 | ✅ 均在 |
| VSQ §1.1/§7 → parent **W19 / W19b** | parent:76 / :77 | ✅ 在（`set_executed` / `set_store_delivery_done`） |
| VSQ §1.2 → parent **W20** | parent:78（`uop_drained`，g-P5） | ✅ 在 |
| VSQ §1.1/§3.6 → parent §2 “v1 `nonSpecInstReady` analog” | parent:154 发布表 `rob_head` 行 + §8:255 | ✅ 在 |
| VSQ §8 → Block **§6.4a step 5 / §6.5 / §6.3 / §0 I19 / §3.6** | Block:518 / :526 / :498 / :81 / :372 | ✅ 均在 |
| VSQ §2 → Block §2.2 `VSQSize`、Block §2.1 `VsIdxW` | Block:164 / :122 | ✅ 在 |
| VSQ → PSQ **§3.5 / §3.7 / §3.8 / §3.9 / §3.4 / §3.6** | PSQ:157 / :197 / :201 / :212 / :147 / :177 | ✅ 均在 |
| VSQ §6 → `test_frontier_rebase_min.py` 等 | 本文件自定义义务 | ✅（新测试，非外部引用） |
| SSCL §0 → parent **W4 / W7 / W13(8) / W14 / W20 / 8b** | parent:58 / :62 / :68 / :69 / :78；8b 在 parent §8:266 与 §3.2 | ✅ 均在 |
| SSCL → Block §2.2 四行（SSIT/LFST/clear/strict） | Block:172–175 | ✅ 在 |
| SSCL → Block §2.6 `LFSTEntries == 2^SSIDW`、§2.1 `SSID`、`TidW` | Block:231 / :128 / :129 | ✅ 在 |
| SSCL → Block §2.3 “Vector-store LFST enable” | Block:213（含 `slvpredctl` 位 9 / `0x5C2`） | ✅ 在 |
| SSCL §5:153 → parent §1.2a mesh、PSQ §2/§3.6 | parent:85、PSQ:79 | ✅ 在 |
| SSCL §1.1:45 引 “StoreUnit §1.2/§3.2”、§5:153 引 “VectorLSQ §3.6” | 存在（StoreUnit 有 §1.2/§3.2；VectorLSQ 有 §3.6） | ✅ 在 |
| SSCL §6:169 → “v1 StoreSet block suite” | v1 文件在 cutover 删除（SSCL §7:185 自述） | ⚠️ 引用的是待迁移资产，非悬空 |

**结论：本组未发现指向不存在 row/章节的引用**（历史上出过指向不存在 `W6` 的事故；本组引用的 W1/W12/W13/W17/W19/W19b/W20/W4/W7/W14/8b 全部实存）。VSQ §8:281–283 的三条 “stale cross-file claim — corrected” 也已逐条核对为真（parent §3.4 确有 `retire_ready_frontier` 行、W19/W19b 确存在）。

---

### 5.1 VSQ（`LSQv2_VirtualStoreQueue_SubBlock_Spec.md`）

**[B] VSQ §3.6 #4（171 行） / §3.2 #1a（103 行） — 纯占位符的 FREE/DEALLOC 没有生产者（释放链断裂）**

> §3.2 #1a：**"each cycle this structure advances `state_dealloc_ptr` past every entry whose `uop_drained(tid, vsq_id)` edge has fired"**
> §1.2：uop_drained — **"Fired by the PSQ's drain pop … Fired once per VSQ entry, on the last link-list pop, never per cflow"**
> §3.6 #4：**"a placeholder has no cflow link list to drain, so its free condition is … vacuous … — i.e. the free step (§3.2 #1a) completes in the same cycle the retire fires"**

为什么错：`uop_drained` 的唯一生产者是 **PSQ 的 drain pop**（PSQ §3.5:175）。纯占位符**没有 PSQ 条目、没有链表、永远不会发生 link-list pop** ⇒ 它永远收不到 `uop_drained` 边 ⇒ §3.2 #1a 的条件对它为假 ⇒ `allocated` 永不清除、`vsq_free` 永不回升。STO-5（§3.2:105–109）与 §3.6 #4 却都声称它“立即释放”。后果：连续 VSQSize 个 FENCE/aq 锚点后 dispatch 永久 NACK（活性死锁级别），且与 §6 `test_barrier_placeholder.py`（220 行）声称的可测行为相反。
建议方向：把 #1a 的推进条件写成**析取**——“(a) 该条目收到 `uop_drained` 边，或 (b) 该条目的 free 条件**真空成立**（零 cflow ∧ 从未 ORB 驻留），此时本结构在 retire 同拍自行释放”；并说明 (b) 类不消耗 `uop_drained` 边（它仍计为一次 dealloc 事件，保持双计数器语义）。若选择由 parent 在 `barrier_processed` 当拍补发 `uop_drained`，则需在 parent W20 行明文增列“占位符分支”。

**[B] VSQ §3.3b（142–150 行） — `vsq_id` 回收复用对存活引用不安全（详见 §4 专项）**

> §3.3b：**"The sufficient condition is the ring-distance bound … assert: max over live references of (dealloc frontier − the reference's `sq_snap`) < `VSQSize/2`."**
> **"If the bound cannot be guaranteed by construction, the alternative is a generation tag on `sq_snap` … an **architect choice**, flagged here … **not decided in this file**."**

为什么错：把安全建立在一条**可能触发的 assert** 上，而支撑它“舒适”的论证（128 vs 64）推的是 credit 不是 allocated 窗口；占位符占条目不占 credit，窗口可逼近 128 > 64。
建议方向：交架构师裁定（§4.3 方案 1 半环背压 / 方案 2 generation tag）；在裁定前，本文件至少应把 “2× headroom” 这句**删掉或改成正确的边界论证**（真正的上界是 `min(VSQSize, 由 credit 与占位符共同决定的实际 allocated 窗口)`），并给一个由构造保证的充分条件。

**[M] VSQ §2（73–85 行） — 状态表缺 cflow 链表头字段，与 ADR §3 / parent W12 / PSQ §2 三方矛盾**

> ADR §3：**"entries of one VSQ are linked; the VSQ entry holds the link head"**
> parent W12:67：**"PSQ `set_can_wb` for the retired uop's cflow link list (**the VSQ entry holds the link head** — no physical-range arithmetic)"**
> PSQ §2:66：**"per-VSQ-entry link lists (VSQ-id-keyed; **each VSQ entry's head is held by the VSQ**, §3.6)"**

为什么错：VSQ §2 的 9 行状态里**没有** link head（也没有 element→cflow map 的家），而三处上下游都把链表头归给 VSQ；`set_can_wb(tid, vsq_id)`（§1.2:46）只带 `vsq_id`，PSQ 要遍历链表就必须从某处拿到头。§2 双向检查不闭合，实现者无从下手。
建议方向：要么在 VSQ §2 增加 `entries[i].link_head`（由 PSQ 在 STA 分配时通过某自由内部接口写入，需命名该写者），要么把 “the VSQ holds the link head” 从 parent W12 与 PSQ §2 改为 “the PSQ holds the per-VSQ-entry link lists, keyed by `vsq_id`”（PSQ §2:66 的其余表述已经把链表放在 PSQ 里，改这句最小），并同步修 ADR 引用。

**[M] VSQ §8:269 vs §1.1:39 / §3.6 #1:168 — `[g-10]` 在同一文件里既是 RULED 又是 STILL OPEN**

> §8:269：**"[g-10 — **STILL OPEN**; the parent's] … §1.1 carries a `set_barrier_processed` callee with the producer marked TBD … **Not ruled by ADR §16/§17**"**
> §1.1:39：**"`set_barrier_processed` … **parent — the rob-keyed ROB-head walk (RULED, ADR §19 `g-10`)** … No CAM, no `rob_idx → vsq_id` map, no new parent state"**

为什么错：ADR §19 `g-10` 已裁（且 parent §8:255 已应用）；§1.1/§3.6 是**正确的**，只有 §8 的墓碑没更新。同一文件两种状态 = 读者会按 §8 当成缺口去“发明”机制。
建议方向：把 §8 的 `[g-10]` 行改写为 tombstone（“CLOSED — ADR §19；生产者 = parent 的 rob-keyed ROB-head walk，见 §1.1/§3.6 #1”），删除 “producer marked TBD” 与 “Not ruled by ADR §16/§17”。

**[M] VSQ §7:264 / §8:279 — `[g-7]` 被写成 “OPEN / not ruled”，与 ADR §19 矛盾**

> §8:279：**"[g-7 — **STILL OPEN**; the parent's] … **Not ruled by ADR §16/§17** — registered, not invented"**
> ADR §19：**"RULED: publish `min(VSQ-free, floor(free_credits / 2))`"**（parent §3.4:143 已应用）

为什么错：§16/§17 确实没裁，但 **§19 裁了**；写 “not ruled by ADR §16/§17” 形式真、结论假。VSQ 不是该裁决的家（ADR 只列 parent/Block/PSQ），VSQ 的义务只是 `vsq_free` 语义（§1.3:57 已对）与不误导。
建议方向：改为 “CLOSED by ADR §19（家在 parent §3.4 / Block §2.3 / PSQ §1.2）；本结构只提供 `vsq_free = VSQSize − valid_entries` 这一项输入（§1.3）”，并删掉 “STILL OPEN”。

**[M] VSQ §1.1:37 — `youngest_seqnum` 被称为 “the authoritative key”（违反 seqnum 禁令的措辞要求）**

> **"`retire_pos` is an advisory assertion watermark (Q-6, subsumed by R1 — **the authoritative key is `youngest_seqnum` ≡ youngest `rob_idx`**)"**

为什么错：集合禁令是“seqnum 不得进入任何功能语义，键只允许 rob_idx / lq_idx / sq_phys_idx / (cluster_id, iq_local_id) / tid”。这里把冻结端口参数名 `youngest_seqnum` 称作**权威键**，正是要清点的表述形态（parent §3.3:139 有同样措辞）。VSQ §3.2 #1b:111 也据此写 “per `youngest_seqnum`”。
建议方向：改写为 “the authoritative key is the **youngest `rob_idx`**（冻结端口参数名 `youngest_seqnum` 即该 rob_idx，仅为 v1 形参名）”，并在 §3.2 #1b 同步用 `rob_idx`。端口签名本身是冻结的，不必改。

**[M] VSQ §3.2 #1a（103）/#1b（111）/§1.3 — head walk 与 dealloc 步缺少每拍上界、停止条件与恢复点**

> §3.2 #1a：**"each cycle this structure advances `state_dealloc_ptr` past **every** entry whose `uop_drained` edge has fired"**
> §3.2 #1b：**"Walk VSQ entries from `state_retire_ptr` while …"**

为什么错：模板 §3 要求“每个多拍 walk 都要给 per-cycle 宽度上限、walk 谓词与恢复机制”。`#1b` 的上界（一个 head 指令的 uop 数 ≤ `uopNum_max`）**隐含但未陈述**；`#1a` 的 “past every entry” 读起来像无界循环（实际受 `uop_drained ≤ 1/cycle` 限制，但 §3.2 #1a 自己没说，且与 STO-5 的“占位符/取消幸存者立即释放”叠加后条数不定）。HW 友好性检查项。
建议方向：给两条显式上限——`#1b`：“≤ `uopNum_max` 条目/调用（一次 `commit_stores` 只服务 ROB 头一条指令），谓词失败即停，`state_retire_ptr` 即恢复点”；`#1a`：“≤ 1 条目/拍（`uop_drained` 每拍至多 1 次）+ 真空释放类每拍 ≤ 1”，并在 §4.2 增一行时延。

**[M] VSQ §1.3:59 — `age_matrix` 给出两种互不相容的实现形态，且引用了已不存在的 “dequeue position”**

> **"`age_matrix(a, b)` … The pre-computed age relation over VSQ ids (ADR 0043 §3). **This structure is its HOME (M6)** — it is exported here (**as a built table or a combinational compare over the enqueue/dequeue positions**)"**

为什么错：(a) “built table”（128×128 = 16 Kb）与 “combinational compare” 是两种不同面积/时序的实现，规格必须二选一；(b) R4 之后**没有单一 deq 位置**（§5:207 明文 “No single `deq_ptr`”），“enqueue/dequeue positions” 是已废弃的措辞；(c) “pre-computed” 在本文件里没有任何计算/维护动作，实现者不知道它是纯组合式 id 比较还是一张要维护的表。
建议方向：定一种——推荐 “组合式半环比较 over 扩展计数器（`is_before`/`is_not_before`，Block §0:57 是集合唯一定义），不建表”；并删除 “dequeue positions”，改述为 “over the monotone extended VSQ-id counters”。

**[m] VSQ §1:30 vs §2:71 — “monotone extended counters” 的扩展位无宽度**

> §1:30：**"`VsIdxW = ceil(log2(VSQSize))` — the VSQ id (the store-side age space; **monotone extended**, cyclic half-range per ADR 0042)"**
> §2:71：**"(monotone extended counters in VSQ-id space)"**；Block §2.1:122：**`VsIdxW` = `IdxW(VSQSize)`**

为什么错：ADR 0042 的 HW 形态是 “5-bit index + **1 generation bit** = 6 bits, modulus 2·SQSize”。本文件既说 extended 又用 `IdxW(VSQSize)`（128 → 7 bit，无扩展位），两种半环比较形式未统一。
建议方向：明确 “比较在 `VsIdxW + 1` 位的扩展计数器上进行（或等价的 mod-`VSQSize` 半环规则 `0 < (a−b) mod VSQSize < VSQSize/2`）”，并引用 Block §2.1 的宽度行。

**[m] VSQ §1.2（42–51 行） — 输入 `uop_drained` 被放进 “Outputs to PSQ” 表**

> §1.2 标题：**"Outputs to PSQ (free internal interfaces, Block §3.6)"**；第 48 行：**"**`uop_drained(tid, vsq_id)` — an INPUT the parent delivers …** listed in this table because it is the FREE/DEALLOC half"**

为什么错：接口完备性扫表（模板 §1 要求每个边界信号在 §1 出现**恰好一次**且分类正确）。一个输入放在输出表里会让自动核对与人工阅读都错位。
建议方向：把该行移到 §1.1（CalleeIfcCL）或新增 §1.1a “Inputs from the parent”，§1.2 只留一行交叉引用。

**[m] VSQ §1.1:40 — `set_executed` 载荷两种写法并存**

> **"`(tid, uop_id)` — `uop_id := (vsq_id, uop_idx)`; **or the equivalent `(tid, vsq_id, uop_idx)`**"**

为什么错：端口签名必须唯一（parent W19:76 写 `set_executed(tid, uop_id)`）。“or the equivalent” 会让 StoreUnit 与 VSQ 各自选一种。
建议方向：删掉 “or the equivalent …”，保留 `(tid, uop_id)`，并注明 `uop_id = (vsq_id, uop_idx)`（Block §0 唯一定义）。

**[m] VSQ §3.2:106 vs §3.3 step 1:135 — 取消幸存条目的 `allocated` 状态表述互相冲突**

> §3.2:106：**"an entry canceled by `cancel_after` … **after the cancel its entry is `allocated` again with zero cflows**"**
> §3.3 step 1:135：**"Clear `allocated` on entries with VSQ id > `boundary_vsq_id`"**

为什么错：一处说取消后仍 allocated，一处说取消清 allocated；“allocated again” 应指该 uop **重新派发**拿到新条目，但文件没说清，读者会以为是同一次取消既清又置。
建议方向：改写为 “该 uop 若在 redirect 后重新派发，会拿到一个新条目（零 cflow），其 free 条件真空成立”。

---

### 5.2 SSCL（`LSQv2_StoreSetCL_SubBlock_Spec.md`）

**[B] SSCL §2:67 / §1.1:45 — `g-store-pc-carrier` 判闭未落地（无 `pc` 载体）** —— 详见 §3 专项。

> §2:67：**"`state_storeList[VSQSize]` | FF CAM `{valid, vsq_id, ssid, rob_idx, addr_ready}`"**
> ADR §18：**"the **StoreSetCL resolves `store_pc` from its own per-`vsq_id` `storeList`**, which it **already populates** from `alloc_store(tid, pc, vsq_id, rob_idx, …)`"**

为什么错：`storeList` 五个字段里没有 `pc`，`alloc_store` 收到 `pc` 后不落库；`grep store_pc` / `grep g-store-pc-carrier` 在本文件 = 0。ADR 的前提（“already populates”）在当前规格里为假，裁决无法执行。
建议方向：见 §3 末（storeList 增 `pc` 字段 + §1.1 解析规则 + §6 测试义务）；跨文件（RAW §8 / parent W4b）需架构师确认后统一落地。

**[M] SSCL §0:25 / §5:149 / §7:184 vs §8:190 / §8:204 — `[g-9]` OPEN/CLOSED 自相矛盾（四处说开、两处说闭）**

> §0:25：**"The **one flag that remains open is `[g-9]`**"**
> §5:149：**"**RE-VERIFIED at the ADR §16/§17 grill pass and STILL OPEN**"**
> §7:184：**"`[g-9]` — **LEFT OPEN** (see §8)"**
> §8:190：**"[g-9 — **CLOSED: RULED by ADR §18** … `slvpredctl.VEC_LFST_ENABLE` = bit 9 of `slvpredctl` (`0x5C2`), reset 0]"**；§8:204 亦称 CLOSED

为什么错：ADR §18 已裁名/地址/复位；而且 §5:149 这句话**自己就写着** `slvpredctl.VEC_LFST_ENABLE` bit 9 / `0x5C2` / reset 0 —— 即“已写出裁决内容却仍标 OPEN”。读者按 §0/§5/§7 会以为还要等架构师。
建议方向：把 §0:25、§5:149 的 “STILL OPEN / remains open”、§7:184 的 “LEFT OPEN” 统一改为 “CLOSED（ADR §18）”，并把 §5:149 的裁决内容移到 §1/§5 的正向陈述（而非“待裁”语气）。

**[M] SSCL §1（40–59 行） — 缺 `VEC_LFST_ENABLE` 静态配置输入行（ADR §18 明文要求）**

> ADR §18：**"The LSQ reads one bit, combinationally, as a **static configuration input (`VEC_LFST_ENABLE`) on the StoreSetCL** … **StoreSetCL §5 gains the interface row**"**
> 本文件 §1.3:59：**"`check_inst` is the only combinational surface. Everything else is buffered CalleeIfcCL"**

为什么错：§1.0 契约表、§1.1 端口表、§1.3 读口表都没有这一位；§1.3 还明确“唯一组合面是 check_inst”，与该输入是组合式静态配置直接冲突。实现者无从知道该位的端口名、方向、时序。
建议方向：在 §1.0/§1.3 增加一行 `VEC_LFST_ENABLE`（输入，静态配置，组合式读，`alloc_store` 时生效，非投机、非 CSR 文件往返），并修正 §1.3 的“唯一组合面”措辞。

**[M] SSCL §2:67 + §3.4 #1:114 / §1.1:47 — `storeList` 无 tid 维度，但 `vsq_id` 是 per-thread，且 §3.4 要求 “same tid”**

> §2:67：**"`state_storeList[VSQSize]`"**（无 tid）
> §3.4 #1:114：**"invalidate every entry with `is_after(entry.vsq_id, squashed_sq_idx)` (wrap-aware; **same `tid`**)"**
> VSQ §2:71：**"Per-thread: `state_vsq[tid] = {…}`"**（vsq_id 是 per-thread 环）

为什么错：`vsq_id` 是 per-thread 的（VSQ 每线程一套环），而 storeList 是单张 `[VSQSize]` 表、条目也不带 `tid` ⇒ “same tid” 子句**不可求值**；多贴一个 tid 维度前，两个线程的 vsq_id 会撞到同一槽，直接破 §2 #2 的唯一性不变式。`mark_store_addr_ready(vsq_id, ssid, storeSetHit)`（§1.1:47）**连 tid 都不带**，同样无法消歧。当前 `MaxThreads = 1`（Block §2.1:131）使其潜伏，但规格文字自相矛盾。
建议方向：要么把 storeList 写成 `state_storeList[tid][VSQSize]`（并在 `mark_store_addr_ready` 载荷补 `tid`），要么在 §5 明文记 “本集合仅参数化 `MaxThreads = 1`，故 tid 不参与索引（与 SSIT 的既有简化一致）”，并删除 §3.4 #1 的 “same tid” 或给出它的求值方式。

**[M] SSCL §3.4 #1–#2（114–115）+ §4:140 — squash walk 无每拍上界；同一 ssid 多行 LFST 写无仲裁**

> §3.4 #1：**"Walk `state_storeList`: invalidate every entry with `is_after(...)`"**
> §3.4 #2：**"for each invalidated entry, if `state_lfst[entry.ssid].valid ∧ … == entry.vsq_id` → `state_lfst[entry.ssid] ← invalid`"**
> §4:140：**"the `storeList` walk is a parallel CAM compare on `vsq_id`; invalidations + `clear_lfst` commit at `@update_ff`"**

为什么错：(a) 一次 squash 可失效任意多条（满表 128），walk 无上界、无恢复点；(b) 同一拍多条失效条目可能共享同一个 `ssid` ⇒ 对 `state_lfst[ssid]` 的多次写（LFST 是单口 FF 数组）没有仲裁/优先级说明；(c) “parallel CAM” 与 §2 的 `VSQSize` 规模（128 项并行比较器）未给面积/可行性说明。
建议方向：给 walk 上界（如 ≤ `StoreInsertPorts`/拍，未处理完的由 `squashed_sq_idx` 边界单调性保证下一拍继续，或声明“单拍全表并行比较”、并给面积注记）；给同 ssid 多写的仲裁（如“只按最年轻失效条目写一次；或按 vsq_id 升序，最后写者胜”），并在 §4 加一行同拍仲裁优先级（模板 §4.3 要求）。

**[m] SSCL §0:17 vs §7:173 — LFST “key field” 措辞与 §2:66 “indexed BY the SSID” 冲突** —— 详见 §2 专项 RULING B。

> §7:173：**"every `state_storeList`/`state_lfst` field that names the store key is `vsq_id` — **including LFST's own key field**"**
> §2:66：**"**indexed BY the SSID**, which is why Block §2.6 couples `LFSTEntries == 2^SSIDW`"**

**[m] SSCL §2:66 — `state_lfst` 的 `rob_idx` 字段无消费者（死状态）**

> §2:66：**"`state_lfst[LFSTEntries]` | FF array `{valid, vsq_id, rob_idx}`"**；§2 #1:74 只比 `vsq_id`；§3.4 #2:115 只比 `vsq_id`；§3.1 #2 只回 `producer_sq_idx`

建议方向：删除，或标注为诊断字段并说明其读者。

**[m] SSCL §2:67 / §3.3 #1:107 — “FF CAM” 与 `VSQSize` 规模 + 每 vsq_id 唯一 ⇒ 实为直索引数组**

> §2:67：**"FF CAM `{valid, vsq_id, ssid, rob_idx, addr_ready}`"**；§2 #2:75：**"at most one live entry per `vsq_id`"**；§3.3 #1:107：**"`storeList` **CAM lookup** by `vsq_id`"**

为什么错：一张 `VSQSize` 深、且按 `vsq_id` 唯一的条目表，天然可以按 `vsq_id` **直索引**（O(1)、无 CAM）；称其为 CAM 会诱导实现者去造 128 项并行比较器。
建议方向：改为 “FF array indexed by `vsq_id`（因每 id 至多一条活条目，无需 CAM）”；squash 的全表 `is_after` 比较另行说明为“全表并行比较”，与查表区分开。

**[m] SSCL §3.5:123 / §6:166 — 使用 `sq_snap` 但本文件未定义**

> §3.5:123：**"the `st_addr_ready_frontier` must cover its own dispatch `sq_snap`"**

为什么错：`sq_snap` 是 load 侧概念（Block §0 / VSQ §3.3a），本文件 §0–§5 从未定义；自包含性要求首次出现的术语有定义或明确指向。
建议方向：加一句 “`sq_snap` = 该 load 指令派发位置的 VSQ 分配前沿（VSQ §3.3a，ADR §12 R1）”。

**[m] SSCL §7（171–185 行） — §7 “v1 Delta” 混入变更史时间线（五个 pass 标题）**

> §7:180：**"**Gate 2 (ADR 0043 §9/§11):** …"**；§7:181：**"**Wave-2 review pass (ADR §15 + the P-family review):** …"**；§7:182：**"**Gate-A/B/C fix pass (this wave):** …"**；§7:183：**"**Closure-review pass …**"**；§7:184：**"**Grill pass (ADR §16/§17 — this pass):** …"**

为什么错：模板附录 C 第 12 条 “No legacy interfaces, no change-history narrative”；§7 应为**差异清单**（v1 → v2 的处置），这五条是“哪一轮改了什么”的流水账。
建议方向：把 pass 叙事压成无时间的差异条目（或移入 §8 的墓碑区），§7 只留 “X 被 Y 取代 / 新增 / 删除” 的处置表。（VSQ §7 同类问题较轻：只有两张 “裁决 → 本文件位置” 映射表，无 pass 标题，建议保留但标明其为“裁决落地索引”而非 delta。）

**[m] SSCL §0:17 / §1.1:45 vs parent W1:54 — `alloc_store` 的 `vsq_id` / `sq_idx` 拼写未同步**

> parent W1:54：**"StoreSet `alloc_store(tid, pc, **sq_idx**, rob_idx, is_vector_uop?)`"**；SSCL §1.1:45 写 `vsq_id`

为什么错：已在 §0 声明别名（PAR-28），但 W1 侧的调用签名仍用旧拼写；两文件逐字段闭合要求签名一致。
建议方向：一次改名过（parent W1 + SSCL §1.1 + StoreUnit），保留 `ss_dep.sq_idx`/`producer_sq_idx` 的消费者侧名称。

---

### 5.3 跨文件观察（不在本组两文件内，需路由给对应 owner）

- **[M，PSQ §1.2:52]** PSQ 的 “Frontier facts” 行仍写 **“the **four** VSQ-id prefix pointers”**，而 VSQ §0 I17:19、parent §3.4:145 均明确**五个**（含 ADR §16 `g-L11` 的 `data_ready`）。PSQ 侧计数落后一格，与 VSQ §6 `test_age_matrix.py`:221 的“五个指针”断言直接冲突。→ 路由 PSQ owner。
- **[m，parent §3.3:139]** 与 VSQ §1.1:37 同样的 “the authoritative key is `youngest_seqnum`” 措辞（parent 侧，非本组文件）。
- **[m，parent §2:94]** `state_free_sq` 行仍写 “**`state_free_sq` semantics under credit metering: [g-7]** … Flagged, not invented”，而同文件 §3.4:143、§8:254 已应用 §19 的公式 —— 与 VSQ §8:279 同类的一文件两调 → 路由 parent owner。

---

## 6. 就绪度结论

两份规格对 ADR 0043 的整体落地质量**高**：34 条适用裁决中 26 条完全落地，R1/R4 双事件、R1-AMENDED 三合取 retire 门、G-1/G-3 及 SETTLED ESCAPE、`g-P5`/`g-P7`/`g-P2`/`g-22`/`g-11`/`g-V4`/`g-13`（**且未误引已废的 §14 G-13**）全部对得上锚点，`seqnum` 与全部已废模型 grep 零残留，交叉引用**无悬空目标**；但**不建议直接进入 Phase 2 实施**：有 2 个必须先在架构层面定案的正确性/活性问题——(1) 纯占位符的 FREE/DEALLOC 缺少生产者（`uop_drained` 只由 PSQ drain pop 产生，占位符无 PSQ 条目 ⇒ 释放链断裂，可致 dispatch 永久 NACK），(2) `vsq_id` 回收复用对存活引用只有一条会被合法触发的环距 assert 而无构造性保证（且其 “128 vs 64” 论证推的是 credit 而非 allocated 窗口）；另有 1 个判闭未落地（`g-store-pc-carrier`：SSCL 的 `storeList` 无 `pc`、无 `store_pc_of`，ADR §18 的前提在规格里不成立），2 条与已生效裁决矛盾的过期 “STILL OPEN” 措辞（§19 `g-7`、§19 `g-10`，其中 `g-10` 在本文件内部自相矛盾），以及若干机制闭包缺口（VSQ §2 缺 cflow 链表头字段、SSCL 缺 `VEC_LFST_ENABLE` 输入行、`storeList` 无 tid 维度却要求 “same tid”、两处 walk 缺每拍上界与同拍仲裁）。**就绪度判定：条件性就绪 —— 上述 B 级 3 项（占位符释放链、`vsq_id` 复用裁定、`g-store-pc-carrier` 载体）与 M 级的 4 个过期/矛盾状态项闭环后即可实施；其中 `vsq_id` 复用的补救方案（半环背压 vs generation tag）与 `g-store-pc-carrier` 的跨文件落地方式需要架构师裁决。**
