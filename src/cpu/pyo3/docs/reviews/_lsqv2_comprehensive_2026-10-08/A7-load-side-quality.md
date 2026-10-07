# A7 — 载入侧六份规格的清晰度 / 自包含 / 自洽审查

Baseline: `27a31556db`（worktree clean，审阅交付态） · 六份文件全部按段读全：LoadUnit(305) / LQSupport(164) / VLQ(196) / RAW(217) / RAR(192) / LRQ(255) · 对照读：`LSQv2_Block_Spec.md`（§0/§2.1–2.6/§3.6/§6.x 抽查）、`_TEMPLATE_CL_Block_Spec.md`(412) · grep runs：10（`block_spec_cl` 内 9 + `docs/` 全目录 1，用于 `kill_real_complete` / `sched_index` / `lrq_idx` / `alloc_ret` / `recovering_step` 等的读者-写者核验） · 未修改任何被审文件。

## Summary

1. 六份文件的机制密度很高、跨文件指针绝大多数可解析（Block §2.1/§2.2/§2.6/§3.6/§6.1/§6.4/§6.7 均存在，`RarIdxW`/`RawIdxW`/`LQIdxW`/`MaxFlowNum`/`sq_empty`/`data_ready`/`BytePresentW` 均能在 Block 中找到，容量数字与 Block §2.2 一致）——**自包含的主要缺口不是"指针悬空"，而是"对象缺写者/读者"**。
2. 最严重的一处是 **LRQ 的 H13 `¬scheduled` 补偿路径 `kill_real_complete`：全 docs 目录无消费者，且 `fu_real_complete` 所需的 `cluster_id`/`iq_local_id` 不在 LRQ 条目上**（B）。
3. 第二档是**四条"有写者无读者 / 有用途无载体"的缝**：LoadUnit `set_early_fired` 未进 §1.2、VLQ 的 `recovering_step`/`free_count_reg` 未进 §2、VLQ 的"recovery done"信号无端口、RAR 的 `alloc_ret` 与 RAR/RAW 的 `lrq_idx`（关联载体）无人读取（M）。
4. RAW §3.4 一句"guard and age keys use `rob_idx`"与 §3.3 P0/P1（VSQ-id 对、`vsq_ref`）直接冲突——该文件 G-1 AMENDMENT 的核心结论正被这句话反向陈述（M）。
5. LRQ 重发通路：`reissue_out` 带 `sched_index`，但 §1.1/§6 又说"不需要"，而 LoadUnit §1.1 的 `lrq_reissue` 载荷根本没列条目 id；`enqueue` 却要求每次 fate 必带 `lrq_idx`（M）。
6. `scheduled` 生命周期本身（generation_alloc 置位 / s3 fate 清除）在 LRQ 内是自洽的（§2/§3.1/§3.3/§3.5/§3.7/§4 六处一致，并给出"首通/停车也读 scheduled"的结论），但 **LoadUnit 侧只引用不定义**，实现者必须跨文件取义（m 级，见 m3/M1）。
7. `ν`(visibility) 与 `sq_snap` 的交互在 RAW/LRQ 间一致（`is_before` 注册 / `is_not_before` 释放），RAR 的注册-释放也对称（`is_after(lq_idx,ld_wb_ptr)` / `¬is_before(ld_wb_ptr,lq_idx)`）——**未发现不对称**。
8. 模板：六份一律 §0=Inherited Frozen Decisions、§5=Simplifications、§6=Test Obligations、§7=v1 Delta、§8=Open Items，**无 §6 FSM / §7 参数 / §8 CL 约定**（set 级 m）。
9. 超长"struck / SUPERSEDED / TOMBSTONED / Hxx-LODxx 修订叙事"普遍超过"一行替代说明"的标准，个别处（VLQ §1.1 的取消行、RAR §0/§7、LRQ §2 的 `rar_reg` 行）已接近修订日志（m）。
10. 计数：**B=1 / M=8 / m=19**（分文件：LoadUnit 0/1/3，LQSupport 0/1/5，VLQ 0/2/1，RAW 0/1/4，RAR 0/2/2，LRQ 1/1/3，set 0/0/1）。

---

## Per-file findings

### 1. LSQv2_LoadUnit_SubBlock_Spec.md（B0 / M1 / m3）

**A7-M1 · M · LoadUnit 触发了 `set_early_fired`，但 §1.2 接口表没有这一行（也未进 §4）**
- 证据：`LSQv2_LoadUnit_SubBlock_Spec.md:193` — "`fu_early_complete(...)`: fired at **s2** … **through the LRQ's `set_early_fired` callee port** (LRQ §1.1): this is that bit's declared write edge"；§1.2 的 CallerIfcCL 表（`:69`–`:85`）逐行列到 `has_stale`，**无 `set_early_fired`**。
- 为什么：Q36 的 dedupe 位写边是本块唯一的对外写动作之一；接口完备性扫尾（模板 §1 要求"块边界上每条线恰好出现一次"）漏了它，实现者只能从 §3.8 散文里捞出来。LRQ §1.1:45 声明了该端口并把本块列为 caller，故属于本块的声明缺口。
- verified（同文件 §1.2 逐行核对 + `grep -n set_early_fired` 仅命中 :193/:255）。

**A7-m1 · m · §4 时序表里一个单元格给两个值**
- 证据：`LSQv2_LoadUnit_SubBlock_Spec.md:223` — "| s3 completing pass → `mark_committed` visible / writeback bundle | edge of the s3 cycle / same cycle |"。
- 为什么：两个对象（VLQ 的 `committed` 位 vs 写回包）挤在一格，读作"同一周期可见"会与 VLQ §4.2 的"`mark_committed` → 对 dequeue 扫描可见 = 下一周期"冲突；应拆两行。
- verified（VLQ §4.2:145 对照）。

**A7-m2 · m · §4 未列出 §1.2/§3 新加的两个边**
- 证据：`LSQv2_LoadUnit_SubBlock_Spec.md:216`–`:227` 的延迟表无 `generation_alloc`、`write_resolved_addr`（后者在 §3.2 #1:131 规定"s1 HIT 时写"）。
- 为什么：§4 与 §3/§1.2 的时序面不完整；`write_resolved_addr` 的时序由 LRQ §4 侧写、本文件未声明，属"§4 与 §3 不同步"。
- verified。

**A7-m3 · m · `early_fired` 有两份拷贝，却没有同步/清除规则**
- 证据：`LSQv2_LoadUnit_SubBlock_Spec.md:105` — "| `early_fired` | False | s2 sets … final completion or kill clears — **the LRQ entry's dedupe bit is authoritative (Q36)** |"；§3.8:193 "The load-side `state_pipe` mirror of the bit is per-instance bookkeeping"。
- 为什么：s3 的 `fu_nack`/`fu_real_complete` 判定要读该位；两份拷贝+"远端为准"但没有"何时同步、谁清哪一份"的规则，是 §4.3 同周期 hazard 应覆盖而未覆盖的内容。
- verified。

### 2. LSQv2_LQSupport_SubBlock_Spec.md（B0 / M1 / m5）

**A7-M2 · M · `free` 的每周期宽度（4）低于消费者的 uop 粒度 squash 宽度**
- 证据：`LSQv2_LQSupport_SubBlock_Spec.md:31` — "| `free` | … | 1/cycle, `popcount ≤ free_width` |"；`:34` "**free width** = 4 (XS)"。对照 LRQ §3.5:152 "W13 order 5: free entries whose `uop.rob_idx` is flushed — uop-granular (all cflows of a flushed uop die…)"、LRQ §4:186 的 intra-pass 第 (1) 步一次 `pending_squash_cancel` 完成释放；RAR §1.1:44 / RAW §1.1:46 同为 1 call。
- 为什么：一个向量 uop 的 cflow 数 ≤ `MaxFlowNum`（parity 16，Block §2.1），一次 squash 调用要释放的条目数可达 16 > 4。规格既未说 squash 会分多周期，也未说 `free_width` 可按消费者配置——实现者只能猜。
- verified（数值取自 Block §2.1 `MaxFlowNum = VLEN/8 = 16`）。

**A7-m4 · m · `state_alloc_window` 无写者**
- 证据：`LSQv2_LQSupport_SubBlock_Spec.md:81` — "| `state_alloc_window[2·alloc_width]` | FF (prealloc only) | the registered allocate window snapshot |"；§1.1:36 只说 prealloc 模式下 `can_allocate` 是"registered 形式"，未说谁在何时快照。
- 为什么：写者缺失（§2 的 mutation discipline 只覆盖 `state_*` 在 `@update_ff` 改，未覆盖该寄存器的产生边）。
- verified。

**A7-m5 · m · 同一数量三个名字，且 `free_entries` 从未声明**
- 证据：`:32` "`empty` / `valid_count` … `free_slot_cnt == 0` / `size − free_slot_cnt`"；`:78` "`state_fl_count` | FF int | free slot count"；`:45` 守恒不变量 "`credits == psq_free_list.free_entries + orb_free_list.free_entries`"。
- 为什么：不变量用了 §1.1/§2 都没声明的属性名 `free_entries`；`free_slot_cnt`/`state_fl_count` 又是同一量的两种拼写。守恒不变量是 H25 的核心断言，属性名必须唯一。
- verified。

**A7-m6 · m · 每消费者 alloc-width 表漏了 ORB**
- 证据：`:34` "**Alloc width** per consumer: RAR = `LoadPorts`, RAW = `LoadPorts`; LRQ = **`MaxFlowNum`** …; PSQ = **`MaxFlowNum`-derived** …"; `:24` 标题把 ORB 列为实例化者之一，但未给其 `alloc_width`。
- 为什么：ORB 是声明的消费者却无宽度，属"参数用于未声明者"。
- verified。

**A7-m7 · m · §8 的 `[g-P1]` 条目标为 CLOSED 却未加删除线**
- 证据：`LSQv2_LQSupport_SubBlock_Spec.md:164` — 该条以 "- **[g-P1 … — CLOSED by ADR §20…]**" 出现在 "## 8. Open Items" 下，未像同节前两条那样 `~~…~~`。
- 为什么：§8 标题是 Open Items，读者逐条扫时会把未删除线者当成未决项（同节另两条已 TOMBSTONED，形成不一致的书写约定）。
- verified。

**A7-m8 · m · `lrq_idx` 的返回来源说法与 LRQ 不一致**
- 证据：`LSQv2_LQSupport_SubBlock_Spec.md:30` — `do_allocate` = "`(count)` — confirm; `headPtr += count` at `@update_ff`"（无返回值），id 来自 `:29` 的 `allocate_slot(offset) → entry_id`；而 LRQ §1.1:40 写 "`lrq_idx` is the `do_allocate` slot **return value**, LQSupport §1.1's `allocate_slot(offset) → entry_id`"。
- 为什么：同一句话里"do_allocate 的返回值"+"allocate_slot"两个来源并存；本库的表里 `do_allocate` 不返回 id。
- verified。

### 3. LSQv2_VirtualLoadQueue_SubBlock_Spec.md（B0 / M2 / m1）

**A7-M3 · M · §2 的状态表漏掉两个承重寄存器：`recovering_step` 与 `free_count_reg`**
- 证据：`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:56` — "`state_vlq[tid] = { entries, enq_ptr, deq_ptr, retire_pos, recovering_step }`"；§2 表（`:60`–`:70`）**无 `recovering_step` 行**（全文件 `grep` 仅此一处出现），而 `:33`/`:78`/`:135`/`:136` 反复使用 `free_count_reg`（准入判据 + `@update_ff` 提交）却无 §2 声明/复位值/写者。
- 为什么：准入门 "`not recovering` AND `free_count_reg ≥ len(reqs)`" 是本结构唯一的背压判据，两个操作数在 §2 里都不存在；`recovering`（§1.2:46 导出）也没有写者或端口（§1.1 四个 callee 都不置位）。实现者无法从本文件建出恢复期的 NACK 行为。
- verified（`grep -n recovering_step|free_count_reg|valid_count` 结果如上）。

**A7-M4 · M · §3.4 第 3 步"向父 FSM 报告恢复完成"没有载体**
- 证据：`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:104` — "| 3 | redirect report | Expose the recovered `state_enq_ptr` to the dispatch router … **and signal LQ-recovery done to the parent FSM.** |"；而 `:50` §1.3 明确 "None. The VLQ never calls out"，§1.2:43–46 的读列表里也没有"recovery done"。
- 为什么：恢复序列的收尾信号（父 `LQ_R` 状态的退出条件、dispatch 重新准入的前提）在本文件既非 CallerIfcCL 输出、也非组合读，与 §1.3 的"None"直接冲突。
- verified。

**A7-m9 · m · 被删除的 `mark_range_committed` 行携带多句跨家族修订叙事**
- 证据：`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:35` — 整行删除线 + 方括号内约 4 句"the earlier caveat is struck / That residual too is resolved / no residual remains…"。
- 为什么：标准是"一行替代说明"；此处是修订日志体（且叙事对象在 MergeBuffer 文件里）。同类：`:17`、`:20`、`:190`–`:196`。
- verified。

### 4. LSQv2_LoadQueueRAW_SubBlock_Spec.md（B0 / M1 / m4）

**A7-M5 · M · §3.4 说"guard 与 age 键使用 store 的 `rob_idx`"，与 §3.3 P0/P1 冲突**
- 证据：`LSQv2_LoadQueueRAW_SubBlock_Spec.md:118` — "`store_rob_idx` therefore does not survive on this payload either …; it remains in `store_addr_writeback`, **where the guard and age keys use it** (§1.1/§3.3 P0)"。对照 `:110` "P0 … **`is_after(entries[i].sq_snap, S.vsq_id)`** … **The age operand is the VSQ-id pair, NOT `rob_idx`**"；`:111` "P1 … `match[i]` additionally requires `entries[i].vsq_ref ≠ S.vsq_id`"；`:76` "`entries[i].rob_idx` … **NOT the age operand**"。
- 为什么：本文件的 G-1 AMENDMENT（MC-13）整篇结论就是 age 键改挂 VSQ-id、guard 用 `vsq_ref`；这半句把它反过来说，读者会以为 `rob_idx` 仍是 age/guard 操作数。属同一文件内两条规范陈述互相矛盾。
- verified。

**A7-m10 · m · 流水线级数在 §2 与 §3.3/§0/§6 之间不一致（3 级寄存器 vs P0–P3 四级）**
- 证据：`:83` — "| `nuke_pipe.p0/p1/p2` | invalid | … |"（只声明 p0 数组 + p1/p2 两个寄存器）；`:113` "4. **P3 (fire, cycle N+3)**: `nuke_out.valid = detected`"；`:32`/`:150`/`:207` 均称"P0–P3 四个 site"。
- 为什么：P3 是发射级却无寄存器行；"`reader_guard` 的四个 site（P0–P3）"因此缺一个状态行可依附。
- verified。

**A7-m11 · m · `slot` 未定义**
- 证据：`:43` `register` 载荷 "(tid, reqs: [(**slot**, lq_idx, lrq_idx, …)] ≤ LoadPorts)"；`:50` "`resp[slot] = (alloc_id: RawIdxW or None, nacked: bool)` — one slot per `register` request"。全文件无 `slot` 的定义（= 请求在本次调用内的下标？= pipeline instance？）。
- 为什么：H17 修的正是"id 无生产者"，而 id 的寻址下标本身未定义。
- verified（`grep -n slot` 仅出现在上述载荷/响应/测试处）。

**A7-m12 · m · 响应寄存器两种命名**
- 证据：`:50` "`resp[slot]`"、`:71` "`state_raw[tid] = { entries, free_list, nuke_pipe, resp }`"、`:84` "| `state_raw_resp` | invalid | … |"。
- 为什么：§1.2 用 `resp[slot]`、§2 用 `state_raw_resp`，§4:131 第 (5) 步又说 "populate `resp`"——同一对象三名，且 §2 行名与 §1.2 不同。
- verified。

**A7-m13 · m · §8 "Open Items" 下是一条长篇 CLOSED 条目（未加删除线）**
- 证据：`:213`–`:217`（"`**No open item** — the single entry below is CLOSED …`" 后接约 30 行 ADR §18/§20 叙事 + Tombstones 段）。
- 为什么：§8 标题与实际内容（全 closed）不符，且篇幅远超"一行 tombstone"。
- verified。

### 5. LSQv2_LoadQueueRAR_SubBlock_Spec.md（B0 / M2 / m2）

**A7-M6 · M · `alloc_ret` 是孤儿状态**
- 证据：`LSQv2_LoadQueueRAR_SubBlock_Spec.md:66` — "`state_rar[tid] = { entries, free_list, last_release, resp_buf, alloc_ret }`"。全文件 `grep alloc_ret` **只命中这一行**：§2 表（`:70`–`:78`）无对应行，无写者、无读者、无复位值。
- 为什么：状态集合里声明了一个既无行也无用途的对象；要么删除，要么补行（实现者无法判断它是否承载分配返回值）。
- verified。

**A7-M7 · M · 关联载体 `entries[i].lrq_idx` 只有写者、没有任何读者（RAW 同）**
- 证据：RAR `:72` — "**THE association carrier** … **Its liveness is the registration's liveness … nothing here dereferences it**"；RAR 内 `grep lrq_idx` 的所有命中都是该行/§0/§6 测试断言，无功能读取路径；RAW `:77` 的 `lq_idx / sq_snap / lrq_idx` 行同样写而不读（RAW 的 P0/P1/释放/撤销均不用它）；LRQ §2:94 明确"`rar_reg` is DELETED … no LRQ-side handle exists"。
- 为什么：三份文件都把它称为"the association carrier / 承重"，但集合内没有任何一处读它——它承载的关联是纯名义的。要么给出消费者（如 squash 侧的交叉断言），要么把它降级为 debug 字段并明说；现在的状态是"声明了功能角色却无读者"，正是孤儿字段的定义。
- verified（三文件 grep + LRQ §0:29/§2:94 对照）。

**A7-m14 · m · `slot` 未定义**
- 证据：RAR `:41` 载荷 "(tid, reqs: [(**slot**, lq_idx, lrq_idx, rob_idx, paddr(line), is_nc_or_device, data_valid)] ≤ LoadPorts)"；`:48` "`resp[slot] = (alloc_id …, violation: bool)`"；`:78` "`resp_buf[slot]`"。
- 为什么：同 RAW m11；`alloc_id` 的寻址依赖 `slot`，而 `slot` 的取值域/来源（pipeline instance？req 下标？）未说明。
- verified。

**A7-m15 · m · §0/§7 的替代说明与"gap-ID 登记表"体量过大**
- 证据：`:20`–`:22`（G-4 / g-L13 两条各约 10 行的 STRUCK 叙事）；`:188` "**Not this file's to apply (registered, not invented):**" 后接 20 余个 `[g-*]` ID 的清单。
- 为什么：属修订/登记性质的历史文本，超过"一行替代说明"标准；且这些 ID 的归属核对是别的小组的事，放在 §0 会稀释规范性。
- verified。

### 6. LSQv2_LoadQueueReplay_SubBlock_Spec.md（B1 / M1 / m3）

**A7-B1 · B · H13 的 `¬scheduled` 补偿路径 `kill_real_complete`：无消费者，且 `fu_real_complete` 无法成形**
- 证据：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:71` — "| **`kill_real_complete`** | `(tid, lrq_idxs ≤ LRQSize)` … | ≤ 1/cycle | Fired by this structure's own squash pass (§3.5): for a killed entry that is `early_fired ∧ ¬real_fired` **and has no pass in flight** … the owed compensating `fu_real_complete` is fired **here**"；`:75` §1.4 "this structure now declares … (ii) the **`kill_real_complete`** compensation"。
- 为什么：
  1. **无消费者**：`grep -rl kill_real_complete` 覆盖 `docs/` 全目录只命中本文件与 LoadUnit §6 的一行测试引用（以及 `reviews/` 下的历史文档），没有任何规格声明谁读它（§1.3 表也没有 Consumer 列）；
  2. **无法成形**：`fu_real_complete` 的载荷是 `(cluster_id, iq_local_id, …)`（LoadUnit §3.8:193 的 `fu_early_complete` 签名 + §1.2:82 "v1 payloads"），而 LRQ §2:87 的 `uop` 只有 `rob_idx, lq_idx, sq_snap, pc, size, tid, isvec`——**没有 `cluster_id`/`iq_local_id`**（`grep -n cluster_id\|iq_local_id` 在本文件 0 命中），`(tid, lrq_idxs)` 也无法反查。
  因此 H13 拆分的一半（本文件自称"否则 IQ 条目与 scoreboard 永久挂起"的那条路径）在两个文件里都建不出来。
- verified（`docs/` 全目录 grep + LRQ §2 字段表逐行核对）。

**A7-M8 · M · 重发通路缺少 `lrq_idx` 的声明来源**
- 证据：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:69` — "`reissue_out` | (cflow payload incl. the entry's resolved-address identity, **`sched_index`**, `retranslate: 1 bit`)"；`:39` — "`lrq_idx` is **REQUIRED on every req** … it is what names the entry this edge frees or reuses"；`:212` — "assert a **first-pass completing** cflow frees exactly the entry its own generation returned (**no `sched_index` from `reissue_out` is needed**)"；LoadUnit `:60` 的 `lrq_reissue` 载荷 "the LRQ entry's cflow payload (incl. its stored resolved address …) + cause echo + `retranslate: 1 bit`"——**未列任何条目 id**。
- 为什么：§1.0/§2 规定 `lrq_entry_id` 只由 generation 边（`generation_alloc` 返回）产生（LoadUnit `:99`/`:254`），而 s0 的 row 2（重发）不再调用 `generation_alloc`（LRQ `:108` "replay → reuse，never an allocation"）；于是**重发后新增的那一次 pass 在 s3 报 fate 时没有声明的 `lrq_idx` 来源**，而 §1.1 又说每个 req 必带。§1.3 的 `sched_index` 是候选但被 §6 明确"不需要"，且名字与全集合的 `lrq_idx` 不一致。需作者裁定：重发载荷到底带不带 id、由谁 latch。
- verified（`grep -n sched_index` 仅命中 LRQ:39/69/212；LoadUnit §1.1:60 逐字段核对）。

**A7-m16 · m · `scheduled` 的复位值与"pass in flight"语义（及 free 路径）不一致**
- 证据：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:86` — "| `entries[i].scheduled` | **`True`** | **`generation_alloc` sets it …; any s3 fate clears it** |"; `:100` mutation discipline 与 `:108` 均称 free/squash 会"clears `scheduled` with the entry"。
- 为什么：复位值 `True` 与"复位时无 pass in flight"矛盾；且与释放后（清为 False）的未分配状态不一致。功能上被 `allocated` 门控所以不至于出错，但同一未分配条目经两条路径得到两个不同值。
- verified。

**A7-m17 · m · §3.1 有一处"and `False`"悬空（未指明字段）**
- 证据：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:106` — "The entry's birth writes `uop`, `resolved_addr`, `mb_link` (vector), the per-cause initial `blocking` (§3.2), **and `scheduled` (…)**, **and `False` for a cause-free generation** that proceeds straight to the query/data path"。
- 为什么：并列宾语里最后一个没有字段名（读起来应是 `blocking=False`，但 §3.2 的初始值是"True unless the wake condition already holds"，两句话的可执行形式不一致）。
- verified。

**A7-m18 · m · "1/cycle 重发率是 assumed decision" 未登记**
- 证据：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:196` — "the 1/cycle re-issue rate is the conservative stand-in (**assumed decision**, §3.3)"；§1.3:69 把它写成硬边界 "**1/cycle** (assumed decision, §5 — …)"。
- 为什么：模板要求"无用户裁定的本地可逆转决定"集中登记（§9.2）；此处只在 §5/§1.3 各半句说明，§8 里没有条目，读者会当成已裁定值。
- verified。

### 7. Set-level（跨六份，B0 / M0 / m1）

**A7-m19 · m · 六份文件的 §0/§6/§7/§8 角色与模板不符（统一偏离）**
- 证据（六份同构）：LoadUnit `:13/245/274/300`、LQSupport `:13/142/154/158`、VLQ `:12/169/183/194`、RAW `:13/143/162/211`、RAR `:13/144/163/190`、LRQ `:18/201/225/249` —— 一律为 `## 0. Inherited Frozen Decisions (no re-litigation)`、`## 5. Simplifications and Explicitly Out of Scope`、`## 6. Test Obligations (TDD)`、`## 7. v1 Delta`、`## 8. Open Items`。
- 为什么：模板（Variant B）要求 §0 = 概念表 + 可观测不变量 I1…（六份里只有 LQSupport `:3` 写了 "Block §0 — part of this spec by inclusion"），§6 FSM（若块拥有 FSM）、§7 参数、§8 CL 建模约定；现在 FSM/参数/CL 约定三节全部缺失（FSM 内容散在 VLQ §3.4/§4.3、LRQ §3、RAW §3.3 的 P0–P3），§7/§8 被 v1 delta 与 open-items 占用。这是整套的统一约定，故按 1 条 set 级 m 记录，不逐文件重复计数。
- verified（六份 `grep -n "^## "` 对比 + 模板 §0/§6/§7/§8 与 Appendix A 的 Variant B 规则）。

---

## Coverage & limits

- 已覆盖：六份文件全文（含超长行尾段，用 `sed | cut -c1500-3300` 补齐被 `Read` 截断的部分：LoadUnit 107/117/118/159/212、VLQ 86/121）；每份的 §1 接口行（生产者/消费者/边界）、§2 字段（写者/读者）、§3 与 §4 的一致性、参数与常量（容量数字与 Block §2.2 逐项比对）、FSM/流水线状态的可达性与出口、模板章节角色、以及残留修订叙事。
- 重点专项核对结果：
  - `scheduled` 生命周期（generation_alloc 置位 / s3 fate 清除）：LRQ 内六处一致（§2:86、§3.1:106/108、§3.3:144、§3.5:152、§3.7:164、§4:176/186），H13 拆分在其"已裁定"语义下自洽 —— **仅 LoadUnit 侧只引用不定义**（不另立 finding，见 m3/M1 的接口侧缺口）。
  - H13 拆分的一半（LoadUnit row 1）：本文件内有落点（§3.4:154 与 §3.8:196 明确"kill 路径清补偿、不发 `sb_setReg`"）；**另一半见 A7-B1**。
  - `ν`/visibility 与 `sq_snap`：RAW §3.1 #1 / §3.2 #1（`is_before` 注册 / `is_not_before` 释放）与 LRQ §1.2:54/§3.2 C_RAW 一致；"promotion 未完成不得释放"由 §3.2 #1 的 committed-frontier 时序注承担 —— **未发现不对称**。
  - RAR 注册/释放对称性：`is_after(lq_idx, ld_wb_ptr)`（§3.1 #1）对 `¬is_before(ld_wb_ptr, lq_idx)`（§3.3 #1）—— 对称，无 finding。
  - RAW 注册/释放对称性：`is_before(visibility, sq_snap)`（§3.1 #1）对 `is_not_before(visibility, sq_snap)`（§3.2 #1）—— 对称，无 finding。
- 未做：不重新评判 ADR 裁定本身的正确性（ADR 0043 §6a/§13 R5/§20、`nuke_out.store_vsq_id` 等只在本文件内部是否讲清楚的角度审查）；未跑测试、未派子代理。
- 未能验证的部分：
  1. A7-B1 的"无消费者"是在 `docs/` 全目录（含 `reviews/`）内 grep 的结论；若消费端写在 `pymtl3/` 实现代码里（不在本轮交付面）则本条需降级——但作为**规格集内的自包含缺陷**它成立。
  2. A7-M2（free width 4 vs squash 宽度）依赖"一次 W13 调用释放整个 uop 的 cflow 集"的读法；若 W13 fan-out 会被拆成多周期，则该条降为 m——规格未说明，故保留 M。
  3. `slot`、`alloc_ret`、`recovering_step` 若在 ParentCL 的 W 表里有额外定义（我只抽查了 Block/ParentCL 的标题层，未逐行读 281 行 ParentCL），可能降级为 m；但本单元要求"本文件 + Block 可自建"，故仍记为本文件缺口。
  4. 极宽表格行（最长 3415 字符）只按 2000 字符窗口 + 尾段补齐阅读，中间段若有与已读部分冲突的短句，存在漏检可能。

## Counts: B=1 M=8 m=19
