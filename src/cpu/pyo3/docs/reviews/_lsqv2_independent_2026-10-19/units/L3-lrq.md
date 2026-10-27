## 覆盖范围与总体评价

- 评审对象：`LSQv2_LoadQueueReplay_SubBlock_Spec.md`（LRQ，279 行）全文逐行通读；点状核对 `_TEMPLATE_CL_Block_Spec.md`（Appendix A/B）、`LSQv2_Block_Spec.md`（§0 谓词行/§2 参数表/§3.6 发布表/Variant 声明）、`LSQv2_LSQParentCL_SubBlock_Spec.md`（§1.2b W 表 + §3.4 发布表 + §6 census）、`LSQv2_LoadUnit_SubBlock_Spec.md`（§1.0/§1.1/§1.2/§3.1a/§3.4/§4）、`LSQv2_LoadQueueRAR_SubBlock_Spec.md`、`LSQv2_VectorLSQ_SubBlock_Spec.md`、ADR 0043 的 §6a/§11/§12–§20 条目存在性。
- 结论：**(a) 不一致**——5 处规则级冲突（`scheduled` 写入、`cause=killed` 编码、kill 是否走 s3 边、generation hold 的 k 定义、G-16 hold 的可观测性）；**(b) 不可直接实现**——retry scheduler 的若干核心判据（stale 重翻译准入、VSQ `allocated` 位读、re-issue 被 s0 拒绝后的持有）在接口/状态清单中无落点；**(c) 不自包含**——`cflow` 这一中心名词全文无定义，主输出边在 wiring parent 的 exhaustive W 表中无行；**(d) 不完全闭合**——marked-but-held 条目与 stale 标记的回收路径未闭环，Level-1 优先级与"无饥饿"断言互相削弱；**(e) 重复严重**——同一 fate/kill/wake 规则在 §0/§2/§3.1/§3.5/§3.7/§6/§7/§8 复述且已出现具体漂移（§3.5 仍引用已删除的 `early_fired`）。
- 结构上基本符合 Variant B（§1.4 CallerIfcCL Outputs 存在、§2 收 mutation discipline、§5/§6/§7/§8 角色正确），但 §0 指向被父规范明令取消的 §9.2。

---

### F-01. `scheduled` 出生写入规则自相矛盾（正文允许 birth=False）
- 严重度: Blocker
- 类别: 1
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:111 / §3.1 Birth at generation + enqueue at s3
- 证据:
  > "**and `scheduled` (§2 — ADR §20, RULED: the birth edge is `scheduled`'s SETTER …)** , and `False` for a cause-free generation that proceeds straight to the query/data path"
- 问题: §2/§4/§6 把"birth 必置 True"当作排除双 pass 的承重前提（§4:193 "the birth sets `scheduled`, so the entry is excluded by §3.3's `¬scheduled` conjunct"），§3.1 却同时允许"cause-free generation"写 False；此时 §3.3 谓词（`allocated ∧ ¬scheduled ∧ ¬blocking ∧ ¬pass_in_flight`）会立刻选中一个首 pass 仍在流水线中的 cflow，正是 §20 判为错误的 two-pass hazard（重复完成、double free、重复 scatter）。此外"cause-free generation"在全文与 §1.1 payload（`cause` 为必填成员）中都没有定义。
- 建议: 删除 "and `False` for a cause-free generation …" 半句；唯一规范来源落在 §2 的 `scheduled` 行（定义 + 写入者对），§3.1/§3.3/§4 一律引用该行。若确实存在"无 cause 出生"这一类，须在 §2 新增一行明确 `cause`/`blocking`/`scheduled` 三者的初始组合并给出 §3.3 谓词的对应排除项。

### F-02. `cause=killed` 无编码可用来（8 个 cause 已占满 3 bit）
- 严重度: Blocker
- 类别: 1
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:45,161,167,240 / §1.1 `squash_cancel`、§3.5、§3.5 free rule、§6 `test_squash.py`
- 证据:
  > §0:25 "`C_FF=0, C_TM=1, C_MA=2, C_ST=3, C_SMF=4, C_SO=5, C_RAR=6, C_RAW=7` (3 bits, one cause per entry …)"
  > §3.5:161 "all cflows of every flushed uop die; **cause=killed**"
- 问题: cause 域为 3 bit 且 8 个码位全部被锁定占用（并声明 UNCHANGED），而正文把 squash 的"标记"实现为写 `cause=killed`（§3.5:167 "the mark (the squash's cause=`killed` write) lands in one cycle"）——该值不存在；同时 §2:95 的"one-hot at free"断言对第 9 状态无法成立。
- 建议: 二选一并只写一处：(i) 引入独立的 `entries[i].killed` 位（进 §2 状态清单，作为 §3.5 mark 的唯一载体），或 (ii) 扩 cause 到 4 bit 并在 §0:25 更新锁定集合（则需同步 §5 "no C_UNCACHE/C_DM…" 与 LoadUnit §3.4 row 3 的 cause 列表）。推荐 (i)，因为 cause 在 free 时用于 one-hot 归因，killed 不是一条 wake 原因。

### F-03. 被杀 pass 是否经过 s3 `enqueue`，同一文件给出两套互斥规则
- 严重度: Blocker
- 类别: 1（并 2）
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:41,45,113,118,161 / §1.1 `enqueue`/`squash_cancel`、§3.1、§3.5
- 证据:
  > §1.1:41 "A flushed return frees without rewrite (§3.5)."
  > §1.1:45 "a killed pass reaches s3 with no fate and drives no `enqueue` (§1.1), so its entry frees **here**, not from the fate edge."
  > §3.5:161 "a return from a squashed cflow is dropped at the enqueue (a `uop.lq_idx` in the flushed range → free, no rewrite)"
- 问题: 四处（41/118/161 及 §1.1 payload 讨论）保留了"flushed return 在 fate 边 free"的旧臂，另一处（45/113）声明 kill 完全不驱动 `enqueue`；`LSQv2_LoadUnit_SubBlock_Spec.md:78` 站后者（"the KILL fate (row 1) drives this port ZERO times"）。按前者实现，同一 slot 会既被 §4 step (1) 的 `squash_cancel` free、又被 step (2) 的 enqueue free，即 double free（且与 §3.5 的 G-16 held-slot 规则叠加后 free 一个仍被占用的 slot）。
- 建议: 删除 41/118/161 三处 "frees without rewrite / dropped at the enqueue" 措辞；唯一规范来源 = §1.1 `squash_cancel` 行（kill 只走 mark 路径）+ LoadUnit §3.4 row 1（kill 不驱动 enqueue），§3.5 仅引用。

### F-04. generation hold 的门限用 per-generator k、callee 的硬断言用 union k，合法流可达 hard raise
- 严重度: Blocker
- 类别: 1 / 5
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:42,43,111,181 / §1.1 `generation_alloc`、`generation_hold`、§3.1、§3.8
- 证据:
  > §1.1:43 "`free_count < k` ⇒ the generator holds … where k = the cflows **it** would generate this cycle"
  > §1.1:42 "The call … covers the **union** of all sources' generation sets for that cycle … the whole union is admitted or **NACKed** as one … k is the union's total"
  > §3.1:111 "reaching `generation_alloc` with `free_count < k` is a **protocol bug — hard raise**"
- 问题: 每个 generator 只能看 `free_count` 与自己的 k（§1.2 声明的 combinational read），无法预见其他 generator 同周期的请求；两个各需 1 slot、`free_count==1` 的合法请求会都不 hold，union k=2 却到达 callee → 触发被 §1.1/§3.8 宣称"永不发生"的 hard raise。这正是 §1.1:43 声称已闭合的 C1-4 race，只是把竞态从"per-generator poll"改写成"callee 端 union 断言"。并且文中出现 "NACKed"，但 §1.1 的返回规范只有组合返回 `[(lq_idx, lrq_idx)]`，无 NACK 形式/被 NACK 源的再举规则。
- 建议: 明确单一 reservation 仲裁者并给出其算法：要么 (a) 由父级（W6a 的 caller 侧）在调用前汇总 union k 并对 `free_count < union_k` 统一 hold（则 `generation_hold` 的语义、caller、payload 都要改写，删掉 "NACKed"）；要么 (b) callee 返回显式 NACK 且规定 NACK 后各 source 的行为（重试周期、顺序）。规则唯一来源建议落在 §1.1 `generation_hold` 行，§3.1/§3.8 仅引用。

### F-05. §20 G-16 的 slot-hold 判据在本结构内不可观测（无状态、无输入）
- 严重度: Blocker
- 类别: 3 / 4
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:45,167 / §1.1 `squash_cancel`、§3.5
- 证据:
  > §1.1:45 "**`lrq_idx` is HELD, and the slot stays out of the FreeList, until the `translate_req` issued under that identity has landed and its `translate_result` has been matched-and-dropped — AND until every D-Cache echo issued under that identity has landed and been matched-or-dropped**"
  > §3.5:167 "free = marked ∧ no-in-flight-echo (§20 G-16)"
- 问题: 该判据要求逐 entry 跟踪"该身份下发出的 translate 请求 / D-Cache echo 是否已落地并被丢弃"，但 §2 的 entry 字段表中没有任何 outstanding/response-pending 位，§1.1/§1.2 也没有把 `translate_result` 或 `LoadDCacheResp` 的落地事件送到 LRQ 的端口（这两个响应按 §1.2/W11 只进 LoadUnit）。因此 free 条件按本文本无法求值——不可构造。
- 建议: 二选一：(i) 在 §2 增加 `entries[i].outstanding` 计数/位并在 §1.1 增加一条"response landed/dropped"的 callee 边（写明 payload、速率、与 §4 顺序的位置），或 (ii) 把 hold 判据整体归到能观测响应的一方（LoadUnit/父级），本文件只声明"由 X 通知后归还 slot"。若取 (ii)，§1.1/§3.5/§6 的 `test_squash.py` 需同步改为引用外部权威。

### F-06. `reissue_out` 主输出边在 wiring parent 的 exhaustive W 表与 Block 中均无行
- 严重度: Major
- 类别: 2 / 4
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:4,67,71 / preamble、§1.3 Output
- 证据:
  > §1.3:67 "### 1.3 Output (free internal interface, Block §3.6)"
  > §1.3:71 "The selected candidate goes **DIRECTLY to LoadUnit s0** … — **NOT to the issue router's load entry and NOT on parent W2.**"
- 问题: 本文件的头线把 parent §1.2b 的 W6a/W6b/W13/W14 声明为 wiring 权威，但 `LSQv2_LSQParentCL_SubBlock_Spec.md:51` 宣称该表 38 行 exhaustive 并由 `test_wrow_census.py` 校对，其全表中 `reissue`/`lrq_reissue` 命中数为 0；`LSQv2_Block_Spec.md` 全文亦无 `reissue` 命中，故 §1.3 标题里的 "Block §3.6" 是无法核实的引用。retry scheduler 的唯一输出边没有布线归属。
- 建议: 在 parent §1.2b 增补一行（建议 `W6c` LoadUnit s0 ← LRQ `reissue_out`，payload 与本文 §1.3 逐字段一致），并把 §1.3 标题的 "Block §3.6" 改为该行 W#；若刻意不走 parent，则须在 parent 的 census 段显式声明"LRQ→LoadUnit 直连、不入表"并给出该直连的 §1.2a mesh 归属。唯一来源 = parent W 表。

### F-07. stale 重翻译的"选择类"未进入 §3.3 候选谓词，两处准入规则互斥
- 严重度: Major
- 类别: 1 / 3
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:153,171,173,203 / §3.3、§3.6
- 证据:
  > §3.3:153 "Candidates = `allocated ∧ ¬scheduled ∧ ¬blocking ∧ ¬pass_in_flight ∧ ¬head_gated`"
  > §3.6:171 "(i) is not selectable **by normal selection** … it is selectable **only as the re-translation selection class**, admitted **on the mark**"
- 问题: §3.3 声称给出完整候选谓词，但其中既无 `¬stale`（无法实现"stale 不参与普通选择"），也无 stale 类的准入项；`blocking`/`head_gated` 是否被 mark 绕过亦未说明。§4 step (3) 只用 "stale entries excluded from selectable-by-staleness" 一句带过，不是可实现的谓词。同时该新类与 Level 1/Level 2 仲裁、1/cycle 端口的相对优先级完全未定义（普通类与重翻译类同抢一条 `reissue_out`）。
- 建议: 把 §3.3 谓词改写为带类的形式（例如 `… ∧ (¬stale ∨ retranslate_class)`，并明确 `retranslate_class` 是否要求 `¬blocking`/`¬head_gated`），同时在 §3.3 的 Level 1/Level 2 之上或之下给出该类的固定优先级与 1/cycle 争用结果。唯一来源 = §3.3，§3.6 只引用。

### F-08. re-issue 被 LoadUnit s0 仲裁拒绝时无持有/重发规则，`pass_in_flight` 已置位将导致条目永久不可选
- 严重度: Major
- 类别: 5
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:71,89,153,203 / §1.3、§2、§3.3、§4
- 证据:
  > §3.3:153 "The winner appears on `reissue_out` this cycle … and the selection pass **sets its `pass_in_flight`** …; LoadUnit s0 accepts it next cycle"
  > LoadUnit §1.0:55 "Losing sources stay pending (never dropped)"（priority 1 = misaligned high side 高于 priority 2 = LRQ re-issue）
- 问题: 文本假设"s0 下一周期必接受"，但 LoadUnit 的固定优先级允许 re-issue 源落败并"stay pending"，而 LRQ 侧没有输出 hold/skid 寄存器（§2 无该状态）、没有 ready/ack、且 `pass_in_flight` 只在 s3 fate 清除。一次落败即令该 entry 永远 `pass_in_flight=True`、既无 pass 在流水线也不会被再次选中：条目泄漏 → LRQ 逐步填满 → generation 永久 stall。
- 建议: 明确该边的握手（推荐：`reissue_out` 为带 ready 的注册输出，`pass_in_flight` 只在 s0 真正 accept 的周期置位），或规定落败时 selection 撤销置位。规则唯一来源 = §3.3（写入时机）+ §1.3（握手形态），并在 §4 时序表加一行落败/持有延迟。

### F-09. 生成宽度与 pacer 直接冲突：1 cflow/cycle 无法承载"一个 uop 的 whole set 原子生成"
- 严重度: Major
- 类别: 1
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:42,43 / §1.1 `generation_alloc`、`generation_hold`
- 证据:
  > §1.1:43 "(i) **`FlowIssueRate = 1`** (Block §2.3) is **ratified as the generation pacer** — 1 cflow/cycle **per pipeline**; and (ii) the LRQ FreeList is declared **`alloc_width = MaxFlowNum`** … so the one atomic generation-edge call can take **a maximal uop's whole cflow set**"
  > §1.1:42 "the call is **one call per cycle** and covers the union of all sources' generation sets **for that cycle**"
- 问题: 若生成为 1 cflow/cycle/pipeline，则一周期内不可能出现"一个最大 uop（parity 下 `MaxFlowNum`=16）的整组 cflow"，whole-set 原子预约成为无生产者的死规范；反之若整组可一次生成，则 pacer 断言被违反。文本声称两者"ruled together and must be read together"，却没有任何调和机制（例如跨周期预约/部分 admitted），因而 §3.8 的 no-cycle 论证前提仍不成立。
- 建议: 由架构裁定其一并改写：推荐"生成以 uop 为原子单位、pacer 定义为 1 **uop-set**/cycle/pipeline"（则须同步 Block §2.3 的 FlowIssueRate 行）；或"pacer 为 1 cflow/cycle，取消 whole-set 原子性，改为跨周期预约 + 保留 reservation 语义"。唯一来源 = §1.1 `generation_hold` 行，Block §2.3 只作参数声明。

### F-10. union k 的上界 `k ≤ MaxFlowNum` 与"scalar 3 路 + 一个最大 vector uop"相加矛盾
- 严重度: Major
- 类别: 1
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:42,43 / §1.1 `generation_alloc`、`generation_hold`
- 证据:
  > §1.1:43 "`k > MaxFlowNum` is unreachable by construction (a uop's cflow count is bounded by its flow count — LoadUnit §3.1a #2) and is a hard raise."
  > §1.1:42 "covers the **union** of all sources' generation sets … k is the union's total"
- 问题: 该不可达性论证只覆盖**单个 uop**，而 payload 规则要求 union：`LoadPorts`=3 个 scalar s0 accept（各 1 cflow）加上一个 `MaxFlowNum`=16 的 vector uop 集合 = 19 > 16 = 裁定的 generation width/`alloc_width`（Block §2.2/§2.3、`MaxFlowNum = VLEN/8`）。即按本文本，union 可在合法流上超出被声明为硬上界的宽度。
- 建议: 在 §1.1 把宽度定义改成对 union 成立的表达式（例如 `k ≤ LoadPorts + MaxFlowNum`，并据此重声明 `alloc_width`），或显式规定 scalar 与 vector 源不共享同一 cycle 的 union（则需删掉 "union of all sources"）。与 F-04 同源，建议合并为一条仲裁规则。

### F-11. `enqueue` 的 per-cycle 界 `≤ LoadPorts` 与"每 pass 恰好一次 fate"及向量通路不匹配
- 严重度: Major
- 类别: 3
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:41,118 / §1.1 `enqueue`、§3.1
- 证据:
  > §1.1:41 "`(tid, reqs: [(lrq_idx, cflow, cause, block_ref, tlb_hint_id?)] ≤ LoadPorts)` | 1 call"
  > §3.1:118 "**Every pass that reaches this edge terminates here exactly once** (free or reuse)"
- 问题: `LoadPorts`=3 是 **scalar** load accept 槽位（Block §2.3），而向量 cflow 也按 §3.7 走同一 s0–s3 流水线并在此报 fate；一个 uop 最多 `MaxFlowNum`=16 个 cflow 同时 resident，多流水线下同周期可超过 3 个 fate。文本既未给出向量 fate 的独立预算，也未给出溢出时的排队/背压（`enqueue` 只有 1 call/cycle，且 §3.1 硬 assert"恰好一次"），超限即意味着丢 fate → entry 永留 `scheduled`。
- 建议: 把 §1.1 `enqueue` 的界改成与生产者 census 一致的表达式（例如 `≤ LoadPorts + VLoadPorts`，或按 Block §2.3 的 DTLBPorts 式 census 写法给出完整推导），并规定超出时的持有方。唯一来源 = §1.1 行，parent W6b 同步。

### F-12. §3.2 liveness gate 需要逐 entry 读 VSQ `allocated` 位，但 §1.2 未声明该随机访问读
- 严重度: Major
- 类别: 4 / 8
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:147,50-63 / §3.2、§1.2 Status reads
- 证据:
  > §3.2:147 "before any `is_not_before(frontier, block_ref)` is evaluated, the waiter reads **the target VSQ entry's `allocated` bit** (one bit-read per compare — the VSQ's §1.3 export, this structure's normal status mesh, **no new port**)"
- 问题: §1.2 的读清单只有 5 条前缀指针 + `rar_full`/`ld_wb_ptr`/`raw_full`/`tlb_walk_done`/`sq_empty`/`free_count`，没有任何按 `vsq_id` 随机访问的位读边；而 blocking 评估每周期要覆盖至多 `LRQSize`=120（scaled 256/512）个条目，即最多 120 次跨结构位读。声明"no new port"却无端口，违反 §1 完备性扫描与自包含要求，也使 §4 的单周期时序闭合无从判断。
- 建议: 在 §1.2 增补该读的正式行（源=VSQ §1.3、形式、每周期次数上限、与 `visibility`/`drain` 前缀指针的关系），或改设计为"由 parent 发布一个 `block_ref` 活性位向量/由本结构持有 `target_live` 快照"，并把唯一来源落在 §1.2；同时删除 "no new port" 的口头断言。

### F-13. marked-but-held 条目的 `allocated`/可选性未定义，可能被 §3.3 重新选中
- 严重度: Major
- 类别: 5
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:161,167,87,153 / §3.5、§2 `allocated`、§3.3
- 证据:
  > §3.5:167 "The squash above frees the entry's *contents* (cause=`killed`, `scheduled` cleared …), but **the slot is not entered into the FreeList**"
  > §4:203 "(1) `pending_squash_cancel` frees … a freed entry's `scheduled`/`pass_in_flight` go with it — never a selection candidate after the free"
- 问题: mark 与物理 free 被拆成两个时刻，但文本从未说明 hold 期间 `allocated` 是 True 还是 False。若为 True（slot 未归还），则 `scheduled` 已被清、`blocking` 初值规则也不适用，§3.3 谓词会把一条已被 squash 的 cflow 当作候选重新发射进流水线；若为 False，则 §2 的"只有 `generation_alloc` 置位/complete 与 squash 清位"与 FreeList 仍持有该 slot 的描述冲突，且 `test_no_double_inflight.py` 的计数断言无从执行。
- 建议: 在 §2 `allocated` 行显式定义三态（occupied / marked-held / free）或增加 `entries[i].killed`（与 F-02 合并），并把 §3.3 谓词补上 `∧ ¬killed`；§3.5/§4 只引用 §2。

### F-14. 重试无上限且 Level 1 独占优先级与 §3.8 的"无饥饿"断言互相削弱
- 严重度: Major
- 类别: 5
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:14,153,183,210 / §0 概述、§3.3、§3.8、§5
- 证据:
  > §3.3:153 "**Level 1 — cause class:** if any **data-class** candidate exists (`C_FF ∨ C_TM` …), only data-class candidates are eligible this cycle; otherwise all."
  > §3.8:183 "selection is oldest-wins (no starvation among unblocked candidates), so every blocked cflow eventually re-issues"
- 问题: 1/cycle 端口上，只要每周期都存在 `C_FF`/`C_TM` 候选，`C_MA/C_ST/C_SMF/C_SO/C_RAR/C_RAW` 类候选就永久不得入选；§3.8 的"无饥饿"只在类内成立，跨类没有任何老化/保底机制，而 §5:210 又明确移除了 XS 的 cooldown/throttle（其对象正是端口独占）。同理，一个 wake 条件已成立却在 s3 反复失败（如 `C_RAR` 因 RAR 再次填满而失败）的 cflow，会在 §3.2 的 "`True` unless the wake condition already holds" 下每轮立即可选，形成无限速重试环，消耗端口并可能压制生成侧。
- 建议: 二选一：(i) 保留 Level 1 但在 §3.3 加入可构造的老化规则（如 `age_counter` 阈值或每 N 周期强制放行一类），并在 §2 增加该状态；(ii) 删除 §3.8 的"no starvation"与 §5 的"guard has no object"论断，改为显式承认类间饥饿并交由 §6 有界周期测试设界。唯一来源 = §3.3（优先级/老化），§3.8 只引用。

### F-15. `blocking` 单调"只设不清/不再阻塞"与非单调 wake 条件的组合未闭合
- 严重度: Major
- 类别: 5
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:96,141,142 / §2 `blocking`、§3.2 `C_SO`/`C_RAR`
- 证据:
  > §2:96 "**Set-only at (re)enqueue, clear-only by wake** — no re-block (a canceled wake source never advanced a committed frontier, so there is nothing to re-block on)"
  > §3.2:141 `C_SO` "…`uop.rob_idx == rob_head`"；§3.2:142 `C_RAR` "`¬rar_full ∨ ¬is_after(uop.lq_idx, ld_wb_ptr)`"
- 问题: 论证只对**单调前缀指针**成立，但 `rob_head`、`rar_full`、`raw_full`、`sq_empty` 都不是单调量；§3.2 允许这些行以瞬时为真来清 `blocking`，条目随即成为候选，而其真实条件可能在该周期已回退。文本用"spurious wake 只花一次 round-trip"覆盖，但对 `C_SO`/IO-dev head-gate 类，一次错误放行等价于违反严格序语义的执行时机（是否由 LoadUnit 再阻塞一次并未说明），规则归属不清。
- 建议: 在 §2 `blocking` 行限定"no re-block"仅适用于 5 个 VSQ-id 前缀指针（`C_FF`/`C_MA`/`C_ST`/`C_SMF`/`C_RAW`），对 `C_SO`/`C_RAR` 明确每周期重估（或规定 `blocking` 与 wake 条件同语义），并在 §3.2 各行注明属于"level 条件"还是"前缀指针条件"。

### F-16. `visibility` frontier 在 §1.2 声明两行，来源与消费者不一致
- 严重度: Major
- 类别: 6 / 8
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:56,60 / §1.2 Status reads
- 证据:
  > line 56 "**`visibility` frontier** | Parent publication table (Block §3.6) | … the RAW registration/release key …"
  > line 60 "| `raw_full`, **`visibility` frontier** | RAW / publication table | `C_RAW` (**the visibility form — §13 R5**; the `st_addr_ready` spelling on this row is superseded)"
- 问题: 同一条 combinational read 出现两次，一处分派给 `C_SMF`+RAW key，另一处（与 `raw_full` 挤在同行）分派给 `C_RAW`；来源分别写成"Parent publication table (Block §3.6)"与"RAW / publication table"。这直接违反 §1 的"每条边界 wire 恰出现一次"，并留下"谁发布 `visibility`"的两个答案。此外 §0:27 声称本结构"consumes four of the five"，而 §3.2 的 `C_RAW`/`C_SMF` 实际消费者与 §1.2 的三分派描述口径不一。
- 建议: 合并为单行，消费者列 `C_SMF`（promote half）与 `C_RAW`（second disjunct），来源固定为 parent §3.4 发布表；`raw_full` 独立成行。唯一来源 = §1.2 的行，§3.2 只引用。

### F-17. `C_SO`/replay 原因的规则在 LRQ、LoadUnit、parent 三处各写一遍且已漂移
- 严重度: Major
- 类别: 6 / 2
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:58,141,153 / §1.2 `rob_head`、§3.2 `C_SO`、§3.3 head-gate
- 证据:
  > §1.2:58 "`rob_head` … `C_SO` (a strictly-ordered load completes only when it IS the head) and the IO/device head-gate (§3.3…)"
  > §3.2:141 `C_SO` "`uop.rob_idx == rob_head`"
- 问题: `LSQv2_LSQParentCL_SubBlock_Spec.md:188` 的发布表把 `rob_head` 的消费者写成"**LoadUnit C_SO wake**"（同文件 :40 的 §1.2a mesh 亦只写 "LoadUnit C_SO site"），而本文把 `C_SO` 的 wake 定为自己的 poll（§3.2），LoadUnit §3.4 row 3 又把它当 s2 的 latched cause；三处对"谁判定严格序何时可放行"各有表述，parent 侧甚至没有为 LRQ 的 IO/device head-gate（§3.3 的第二消费者）留名。同一"何时可重放/哪些原因阻塞"规则也重复出现在本文 §0/§3.2/§5 与 LoadUnit §3.4/§5。
- 建议: 固定分工并写入各文件："原因在 LoadUnit s2/s3 判定并 latch（唯一来源 = LoadUnit §3.4）；LRQ 只负责 wake 后的可选性与发射（唯一来源 = LRQ §3.2/§3.3）"；据此修正 parent `rob_head` 行的消费者列表（补 LRQ `C_SO` wake 与 IO/dev head-gate），删除本文 §0/§5 中重复的完成条件语句。

### F-18. `has_stale` 一名两义，且 §3.6 的 producer 链与 LoadUnit 的 source 声明冲突
- 严重度: Major
- 类别: 2 / 9
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:72,171 / §1.3 `stale_count`/`has_stale`、§3.6
- 证据:
  > §3.6:171 "LoadUnit's `has_stale` OR of "the `tid`'s LRQ entry marks" (LoadUnit §1.2) reads a declared export"
  > §1.3:72 "`has_stale[tid]` = `stale_count != 0`"
- 问题: LoadUnit §1.1/1.2（该行 line 88）把 `has_stale` 的 source 写成 **parent (W16)**，其值是"in-flight pass marks ∨ LRQ entry marks"的合成量；本文把同一名字用作仅含 entry marks 的 export，并声称 LoadUnit 直接读它。两个不同语义共用一个名字，且生产者归属互相矛盾（Block §3.6 line 322 只登记了 `stale_count` 与 "has_stale = stale_count != 0"，parent 的 OR 另有其源）。
- 建议: 把本结构的 export 改名为 `lrq_stale_count[tid]`（`has_stale` 只保留给 parent 的合成量），§1.3/§3.6/§6 与 Block §3.6 line 322 同步；producer 链统一为"LRQ export → parent 聚合 → LoadUnit 读 parent"。唯一来源 = parent §3.4 发布表。

### F-19. kill 通知 payload 重新引入 §20 G-38 已退役的 `uop_idx`
- 严重度: Minor
- 类别: 1 / 6
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:77,90,161 / §1.4、§2 `uop`、§3.5
- 证据:
  > §1.4:77 "`(tid, kills: [(lrq_idx, lq_idx, uop_idx, isvec, cluster_id, iq_local_id)] ≤ LRQSize)`"
  > §3.5:161 "`uop_idx` is no longer consumed by any squash test here (§20 G-38)"
- 问题: `kill_cflow` 正是 squash 路径上的通知边，payload 却携带全文声明"无来源发射、无处消费"的 `uop_idx`；同时 §1.1:45 说 squash 端口"no `uop_idx` anywhere on this port"。读者无法判断该字段是否必要，且它是 `entries[i].uop` 的冗余副本（`lq_idx` 已能定位）。
- 建议: 从 `kill_cflow` payload 删除 `uop_idx`（若 LoadUnit 需要 uop 级信息，用 `lq_idx` + `isvec` 反查），并把 §1.4 行改为引用 §3.5 的粒度结论。唯一来源 = §1.4（payload 形状）+ §3.5（粒度）。

### F-20. `tlbi_inv` 的标记谓词恒真（"already carries a translation" 被定义为 VA 有效）
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:46,171 / §1.1 `tlbi_inv`、§3.6
- 证据:
  > §1.1:46 "Marks **stale** every LRQ entry of `tid` that already carries a translation (its `resolved_addr` VA is valid)"
  > §3.1:111 "The birth writes the **VA + bank_map** it has; the **line PA** is written by the s1 translation result"
- 问题: 按 §3.1，每个 born entry 在出生周期就持有有效 VA，因此括号里的定义使筛选条件退化为"所有 allocated 条目"——包括 PA 尚未写入、甚至 pass 仍在 s0/s1 的条目；而 §3.6 又称"every translated thing is housed"。谓词究竟看 VA 还是 `line_paddr` 有效，直接决定哪些条目参与 `tlbi_sync_comp` 的零值条件。
- 建议: 把谓词改为按 `resolved_addr.line_paddr` 是否已写（即是否曾有一次 s1 HIT 经 `write_resolved_addr`），并在 §2 增设"addr complete"判据的字段或明确以 PA 字段非空为判据；§1.1 与 §3.6 用同一措辞，唯一定义落 §3.6。

### F-21. `stale` 的写者：§6 断言 `tlbi_inv` 是 sole writer，与 §2/§3.6 的"fresh result clears"冲突
- 严重度: Minor
- 类别: 1
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:100,171,232 / §2 `stale`、§3.6、§6 `test_tlbi_ports.py`
- 证据:
  > §2:100 "`tlbi_inv` sets (entry already translated); fresh translate result clears"
  > §6:232 "`tlbi_inv` … is the **sole** writer of `stale`"
- 问题: 若测试按 §6 实现，将断言一个 §3.6 规定的清除路径（经 `write_resolved_addr` 的新 result）为非法；"sole setter" 与 "sole writer" 的措辞差异在此是有后果的（清除方是谁，决定 §3.5 hold 情形下 stale 能否归零）。
- 建议: §6 改为 "sole **setter** of `stale`；唯一 clearer 是 §3.6 (iii) 的 fresh translate result（经 `write_resolved_addr`）"。清规则唯一来源 = §3.6。

### F-22. killed 且 slot held 的条目没有 `stale` 清除路径，`tlbi_sync_comp` 可被永久钉住
- 严重度: Major
- 类别: 5
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:167,171,72 / §3.5、§3.6、§1.3
- 证据:
  > §3.5:167 "A response arriving while its slot is held is **dropped**, not consumed"
  > §3.6:171 "(iii) clears `stale` … on the fresh translate result"
- 问题: `stale` 的唯一清除者是 fresh translate result；但被 kill 的条目其响应按 §3.5 必须丢弃，条目也不再被选中（无可发的新 translate）。于是"kill 前已 stale"的条目把 `stale_count[tid]` 钉成非零，parent 的 `tlbi_sync_comp`（Block §6.7）永不成立——除非 §3.5 的 mark 显式清 `stale`/`stale_epoch`，而 §3.5/§2 都没写。
- 建议: 在 §3.5 的 mark 动作清单中加入"clear `stale`/`stale_epoch`（或把 held 条目从 `stale_count` 的统计中排除）"，并说明 `stale_count` 的统计口径（仅 `allocated` 且未 marked？）。唯一来源 = §3.5 的 mark 定义 + §1.3 的 export 定义。

### F-23. `C_TM` 的 wake 是一次性响应匹配，与全文"所有读都是 level、无 pulse-loss race"的原则矛盾
- 严重度: Major
- 类别: 1 / 3
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:65,137,52 / §1.2 设计原则、§3.2 `C_TM`、§1.1 `mdp_wakeup`
- 证据:
  > §1.2:65 "This is why the reads are simple statuses (no pulse-loss races, no wakeup-cancel scoreboard)"
  > §3.2:137 "**the per-request `translate_result` match** — the DTLB response whose `tlb_hint` matches this entry's `tlb_hint_id`"
- 问题: `C_TM` 的 wake 依赖某个特定响应的出现，而 C_TM 条目此时已无 pass 在流水线（其 s3 fate 已报），响应由 DTLB→parent→谁在何周期可见、是否保持多周期，均未声明。与 `mdp_wakeup` 不同（§1.1:48 明确"the frontier poll remains the normative backstop"），`C_TM` 没有任何 level 型 backstop：该周期错过即永久阻塞。原则句与该行直接冲突。
- 建议: 明确 carrier 的持久形式——推荐 parent 发布 per-`lrq_idx` 的 `answered` level（或本结构保存 `translate_answered` 位），在 §1.2 增行、§3.2 `C_TM` 行改为引用该 level；否则须在 §1.2 原则句中把 `C_TM` 列为例外并给出丢失后的恢复规则。唯一来源 = §1.2 的 carrier 行。

### F-24. §4 intra-pass 顺序与 §3.1/§3.2 要求的"按当前状态计算 blocking 初值"矛盾
- 严重度: Major
- 类别: 10
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:203,193,116,42 / §4、§3.1、§1.1
- 证据:
  > §4:203 "(2) the s3 `enqueue` fates …; (3) blocking evaluation (poll §3.2's reads of committed frontiers …); (4) selection → `reissue_out` …; (5) **`generation_alloc`** (birth …)"
  > §3.1:116 "re-evaluate `blocking` (**fresh initial value against current statuses**)"
  > §4:193 "the same-cycle initial-value check covers already-satisfied wakes"
- 问题: replay fate 在 step (2) 处理、blocking 评估在 step (3)、birth 在 step (5)——即 fate/birth 所需的"当前状态初值"其评估发生在其后，本文没有任何 bypass/前递规则；若按顺序实现，replay 条目与新生条目要到下一周期才获得 `blocking` 初值，而 §1.1/§3.2 规定 `blocking` 是"set-only at (re)enqueue"（§2:96），一旦漏设即不可再设。§4:193 的"same-cycle initial-value check"与 §4:203 的顺序直接抵触。
- 建议: 把 §4 顺序改为 (1) squash → (2) enqueue fates 与 generation birth 一并收集到 pending（不做评估）→ (3) blocking evaluation（对 pending 的新 entry/rewrite 计算初值）→ (4) selection → @update_ff；并在 §1.1/§3.2 注明"初值 = 同周期 step (3) 的评估结果"。唯一来源 = §4 的 intra-pass order。

### F-25. §0 指向被父规范明令取消且本文不存在的 §9.2；assumed decisions 无登记处
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:20,71,153 / §0、§1.3、§3.3
- 证据:
  > §0:20 "this file's §0/§§ structure and **§9.2** follow that declaration."
  > §3.3:153 "**Re-issue rate: 1/cycle** (assumed decision, architect-reversible …)"
- 问题: 本文没有 §9.2；而 Block §0 的 Variant 声明 (c) 明确 "no sub-block carries a template §9.2 Assumed Decisions section — assumed decisions are recorded in ADR 0043 and CONTEXT.md"。同时本文把承重假设（re-issue 1/cycle、"no banked organization"、"single table deterministic oldest-scan"）标为"assumed decision, §5"，与 canonical 落点不符，且 §8 Open Items 全为 tombstone，因此该假设在任何登记表中都不存在，而 §1.4/§3.8 的容量与 liveness 论证都以它为前提。
- 建议: 删除 §0 的 "§9.2" 字样，改为"本文件无 §9.2；assumed decisions 见 ADR 0043/CONTEXT.md"；把 re-issue rate=1/cycle 作为唯一开放假设登记进 §8（标注 architect-reversible + 备选方案），§1.3/§3.3/§5 只引用该行。

### F-26. §3.5 标题仍写 "Squash (uop-granular)"，与正文 instruction-granular 相反
- 严重度: Minor
- 类别: 9
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:159,161 / §3.5
- 证据:
  > "### 3.5 Squash (uop-granular)" / 正文 "**instruction-granular (ADR §20 G-38: the squash boundary is a ROB slot; no squash source emits a `uop_idx`**"
- 问题: 标题是本节唯一的检索入口，却与被 §20 G-38 改判的粒度直接相反，按标题实现会去找 `(rob_idx, uop_idx)` 配对键（§3.5 已声明该键 retired）。
- 建议: 标题改为 "Squash (instruction-granular, range-keyed by `lq_idx`)"；§6 `test_squash.py` 的引用同步。

### F-27. `generation_hold` 被列在 §1.1 CalleeIfcCL 表中但自身声明"不是 call"
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:43,50 / §1.1、§1.2
- 证据:
  > §1.1:43 "… | combinational read | — | … **Not a call: the generator polls `free_count`** (§1.1/§1.2)."
- 问题: 该行的 transport 既不是 CalleeIfcCL 也不是 CallerIfcCL，放在 §1.1 与 template Appendix B.2 的传输分类冲突，并使"§1.1 = CalleeIfcCL"的表义失真（`write_resolved_addr`/`squash_cancel` 等真 callee 与它混列）。§1.2 又重复声称 `free_count` 是自己的 internal read。
- 建议: 把 `generation_hold` 从 §1.1 移到 §1.2（作为"derived read"），或在 §1.1 表格增加 Transport 列以显式区分；`free_count` 的读只在 §1.2 保留一处。

### F-28. §1.1 各端口与 §1.2 缺 per-subsection Latency rationale；§1.4 计数与 §1.3 行数不符
- 严重度: Editorial
- 类别: 8
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:39,52,69,77 / §1.1、§1.2、§1.3、§1.4
- 证据:
  > §1.4:77 "**§1.3 carries two outputs (H14's `stale_count`/`has_stale`), plus one caller output below.**"
- 问题: template Appendix B.3 要求每个接口小节自带 `> **Latency rationale:**` callout，本文只在 §1.4 末尾有一段合并 rationale，§1.1 的 7 个 callee（组合返回 vs 注册语义差异极大）与 §1.2 的多条 poll 无逐条理由；§1.4 的"two outputs"也与 §1.3 的实际行数（`reissue_out` + stale export + 一条 struck 行）不自洽。
- 建议: 为 `generation_alloc`（组合返回的关键路径）、`write_resolved_addr`（s1→entry 同周期）、`squash_cancel`（mark vs drain）各补一句 rationale；§1.4 改为"§1.3 carries `reissue_out` + the `stale_count`/`has_stale` export"。

### F-29. §3.4 整节复述 §3.1/§3.5 的规则，并代述 MergeBuffer/LoadUnit 的写回行为
- 严重度: Minor
- 类别: 7
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:157 / §3.4 Return path
- 证据:
  > §3.4:157 "**complete** (→ direct partial write into the renamed destination (ADR §20 G-35) or scalar writeback; LRQ free via §3.1's s3 `enqueue` complete kind)"
- 问题: 三种 fates 的归属在 §1.1/§3.1/§3.5 已各写一遍，§3.4 无新增规范却把数据写回（LoadUnit §3.1a #4 / MergeBuffer §1 的领域）再述一次，形成第三处副本；其中"merge-buffer slot 只在整 uop 完成时释放"的断言与本文 §2 `mb_link`（"this row is the ruling's NORMATIVE HOME"）并列出现，读者无从判断哪一处是权威。
- 建议: §3.4 缩为一句话指向 §3.1 的 fate 表 + 一条真正新增的规范（`mb_index` 跨 round-trip 稳定，来源应落在 §2 `mb_link` 行），删除写回描述。

### F-30. `scheduled` 的 Reset 值取 `True`，使"birth 是唯一 setter"不可观测
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:88,230 / §2 `scheduled`、§6 `test_no_double_inflight.py`
- 证据:
  > §2:88 "| `entries[i].scheduled` | `True` | **`generation_alloc` sets it (the birth edge)** …"
  > §6:230 "**The bit's writers, asserted directly:** `scheduled` is **True** from the `generation_alloc` edge (not from any selection)"
- 问题: 复位为 True 时，"birth 写 True" 与"复位残留"在实现与测试上不可区分，§6 要求的"直接断言写者"无法执行；且与 §2:87 `allocated` 复位 False 搭配，形成 `¬allocated ∧ scheduled` 这一语义矛盾状态（"有 pass 在飞"却无 entry）。
- 建议: 复位改为 `False`，并在 §2 `allocated` 行加一条不变式 "allocated ⇒ scheduled ∨ pass_in_flight ∨ marked"（由 §6 的 probe 检查）；`True` 的唯一写入者保持为 birth edge。

### F-31. §1.2 把 `rar_full` 与 `ld_wb_ptr` 挤在同一行、来源写成"RAR / VLQ"，而 §3.9 又把 `ld_wb_ptr` 当作 VLQ head
- 严重度: Minor
- 类别: 3 / 9
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:59,187 / §1.2、§3.9
- 证据:
  > §1.2:59 "| `rar_full`, `ld_wb_ptr` | RAR / VLQ | `C_RAR` |"
  > §3.9:187 "the oldest IO/device load is NOT at the VLQ head (the oldest VLQ entry — read via the VLQ's published head pointer, §1.2's `ld_wb_ptr` read)"
- 问题: 一行两源无法判定 `ld_wb_ptr` 究竟由 RAR 还是 VLQ 发布（RAR §1.2 明确"RAR reads it, never owns it"，源应为 VLQ→parent）；更关键的是 §3.9 把它等同于"the VLQ head / the oldest VLQ entry"，而其名字与 Block §0 predicate 行的用法是 writeback 指针（`is_after(entries[i].lq_idx, ld_wb_ptr)`），二者是否同一概念决定 breaker 的触发条件。
- 建议: `ld_wb_ptr` 独立成行，来源固定"VLQ，经 parent 发布（Block §0/§3.6）"，并给出它与"oldest VLQ entry"是否同一的裁定；若不同一，§3.9 的 (iii) 须显式使用 VLQ 的 head 指针并新增一行 read。

### F-32. §3.9 的 breaker 触发用 VLQ head，而被它要解开的 head-gate 用 `rob_head`
- 严重度: Major
- 类别: 5
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:187,153 / §3.9 Detection、§3.3 NC-head hold
- 证据:
  > §3.3:153 "an entry whose cflow is **IO/device** … is a candidate ONLY when its instruction is ROB head (`uop.rob_idx == rob_head`)"
  > §3.9:187 "(iii) the oldest IO/device load is NOT at the VLQ head"
- 问题: 两个判据位于不同 id 空间。当"最老的 IO/dev load 恰是 VLQ head，但其指令不是 ROB head"（ROB head 是一条更早的非 load 指令，且该指令需要 LRQ 释放某资源/需要新生成 cflow 才能推进）时，条件 (iii) 为假 → breaker 不发火，而该 IO/dev entry 又因 §3.3 门控永不可选；§3.8:183 声称"the LRQ-full case … is the §3.9 squash-breaker, not a liveness hole"，但该象限既不在门控放行路径、也不在 breaker 覆盖范围。
- 建议: 把 §3.9 (iii) 改为与 §3.3 同一判据（`oldest IO/dev cflow 的 uop.rob_idx != rob_head`），或增补一条"ROB-head 指令本身在等待被 LRQ-full 阻塞的生成"的复合条件；唯一定义落 §3.9，§3.8 只引用。

### F-33. §0 声称 `is_before` 系列"VSQ-id space throughout"，但 §3.2/§3.5 的多数比较在 `LQIdW`
- 严重度: Minor
- 类别: 1
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:26,142,161 / §0 I17/谓词行、§3.2 `C_RAR`、§3.5
- 证据:
  > §0:26 "**Cited, not redefined**, in every wake row of §3.2 … **VSQ-id space throughout** (ADR §20 G-18…)"
  > §3.2:142 "the compare is over **`LQIdW`**, the load age key"; §3.5:161 "compared at **`LQIdW`**"
- 问题: "throughout" 与 §3.2 的 `C_RAR` 行、§3.5 的 squash 范围比较（lq 空间）直接不符；虽然 §3.2:145 补了"the same law over the VLQ's monotone counters where a row names one"，但 §0 的绝对措辞会被实现者当作把 squash 比较放到 VSQ-id 空间的依据（两侧空间宽度/安全距离不同，误用会静默反转符号）。§3.2:149 的 Lemma R/V 与 ring-distance 边界也只对 VSQ-id 成立，未对 `LQIdW` 给出等价残差登记。
- 建议: §0 改为"前缀指针类 wake 在 VSQ-id 空间；`C_RAR` 与 squash 范围在 `LQIdW` 空间，谓词律同一、宽度各按 Block §2 行"；并在 §3.2:149 明确 Lemma R/V 是否覆盖 `LQIdW`（若不覆盖，登记为残差）。

### F-34. epoch"先自增、后 latch"的跨结构同周期可见性违反 CL 层序
- 严重度: Minor
- 类别: 10
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:46,61,101 / §1.1 `tlbi_inv`、§1.2 carrier (ii)、§2 `stale_epoch`
- 证据:
  > §1.2:61 "the TLBI router increments it AT THE MARK, **before latching `stale_epoch`** (ADR §20 G-30) … so the latch takes the post-mark value"
- 问题: `state_tlb_walk_epoch[tid]` 是 parent 的注册状态（parent §2 line 112 列为 FF），其自增在 parent 的 @update_ff 生效；本结构在同一 sim_tick 的 Layer-1 收到 `tlbi_inv` 并在 step (3)/(6) latch 时，读到的仍是 mark 前的值（Appendix B.1："Registered interface outputs therefore present this-cycle inputs at the next cycle's @update_once"）。"before latching"在跨结构上没有可实现的次序。因 epoch 已降为 generation tag，暂无功能后果，但该句被用作排除 compare-based wake 的论据之一。
- 建议: 改为"latch 的是 mark **前** 一值（本次 mark 的自增不可见），tag 语义不受影响"，或直接规定由 parent 在 `tlbi_inv` payload 内组合携带该 level（则 §1.1 payload 增字段，parent W16 同步）。

### F-35. 同一 supersession 叙事在 §0/§2/§3.1/§3.5/§3.7/§6/§7/§8 重复八处，已出现可执行漂移
- 严重度: Major
- 类别: 6 / 7
- 位置: LSQv2_LoadQueueReplay_SubBlock_Spec.md:167,102,33,250 / §3.5、§2 `early_fired`（struck）、§0、§7
- 证据:
  > §3.5:167 "frees the entry's *contents* (cause=`killed`, `scheduled` cleared, **`early_fired` compensated per §3.7**)"
  > §2:102 "**STRUCK** … the entry no longer carries an early-fired bit"
- 问题: "kill 归 LoadUnit 所有 / `kill_real_complete` DELETED / `early_fired` 已删" 这条已被 LoadUnit-owned kill 取代的规则，在本文以完整段落形式重复出现在 §0:33、§1.1:45、§1.3:73、§1.4:77、§2:88/91/102、§3.1:113、§3.5:161/167、§3.7:177、§6:231/240、§7:250/256、§8 等多处；§3.5:167 就在其中一处仍把 `early_fired` 当作 mark 时的生效动作，属于已发生漂移的副本。template 3(f) 与 Appendix B.3 要求历史集中一处、正文只留现行规范。
- 建议: 保留唯一规范来源 = §1.4（`kill_cflow` payload 与时机）+ §3.7（dedupe 归属，一句话）；§0/§2/§3.1/§3.5 只写现行动作并以引用指向二者；全部 struck 叙述与 ADR 履历集中到 §7（v1/历史 delta），§8 仅保留真正开放项（现为空，宜显式写 "None"）。删除 §3.5:167 括号里的 `early_fired compensated` 与 §2:250 末尾"the TLBI stale mark and `early_fired` dedupe bit on the entry"（后者自相矛盾）。
