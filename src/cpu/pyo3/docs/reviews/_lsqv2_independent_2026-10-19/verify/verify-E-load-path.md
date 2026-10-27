# LSQv2 独立评审 — load 通路结构闭合 Blocker 指控对抗性复核（E1–E9）

复核日期：2026-10-19/20。材料根目录（下文 `$R`）：
`$R = /home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl`
ADR（下文 `$A`）：`$A = /home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`
本文件仅引用规范文本与 ADR，未打开 `docs/reviews/` 下任何文件；未修改任何规范。

---

### E1 — 判定: 推翻

- 核对路径
  - `$R/LSQv2_LoadUnit_SubBlock_Spec.md`:11, 52, 74, 119, 127, 128, 129, 186, 187, 189, 192, 262
  - `$R/LSQv2_Block_Spec.md`:34, 35, 39, 64, 86, 97, 115, 155, 187, 539
  - `$R/LSQv2_LoadQueueRAR_SubBlock_Spec.md`:20, 142, 144, 158；`$R/LSQv2_VirtualStoreQueue_SubBlock_Spec.md`:81
- 原文事实
  - Block §0「Flow」行（Block:34）明文：标量 load 是 one flow（one cflow；跨线 load 保留 its two-pass high-side completion splice, which is a pipeline splice and **not** a second cflow），标量 store 是 two flows。
  - Block:39：`nsLsElem` 标量 store=2、标量 load=1，且 "a load uop reserves no PSQ credit"。
  - LoadUnit:189（§3.6 #4）"ONE LRQ entry for the pair"；:192（§3.6 #7）RAR 1 entry / RAW 1 slot；Block:187 LRQ 行 "one LRQ entry per load cflow (scalar-uniform)"。
  - LoadUnit:187（§3.6 #2）自行声明 store 侧无对应物："The store side has no analogue at all under R4 … two ordinary cflows with two PSQ entries"。
- 反证尝试
  1. 「与 Block §0 cflow 定义互斥」不成立：Block:35 的 "ONE 64 B cache line" 定义主语是 vector uop 的 coalesce 输出；同一表格相邻的 :34 行即为标量 load 的显式 carve-out，两行并存而非互斥。
  2. 「与 store 侧 nsLsElem=2 同类论证互斥」不成立：store cflow 在 STA 分配、对齐在 dispatch 时不可知 → 静态预留取最坏 2；load LRQ entry 在 generation 分配且不占 PSQ credit（Block:39/86 I15/I12）→ 无预留问题。该不对称在 Block:34/64/115/97 与 LoadUnit:187 三处均被当作**规则**陈述，不是遗漏。
  3. 「1 flow = 1 cflow 使 flowNum/translate/beat 计数悬空」不成立：`flowNum` 只作用于 vector uop（Block:39/86、VectorLSQ:21/84），标量 load 的 nsLsElem 为常量 1；跨线的第二拍/第二次 translate 由 `dcache_load_pa_req.is_frag1`（LoadUnit:74、Block:155/312）与 `translate_req` tag 的 `is_frag1`（LoadUnit:127）显式承载，计数不悬空。
  4. 与 LRQ/RAR 的 per-cflow 机制可共存性已由各主页钉死：RAR:20/142（1 registration）、LoadUnit:192（1 RAW slot）、Block:187（1 LRQ entry）。
- 残留（非 Blocker）：LoadUnit:11 的总述句 "one translation + one dcache beat per cflow … on BOTH sides" 未加限定，与同文件 :128/:187 的两拍事实字面冲突；:119/:129/:262 三处同短语均在 vector/§3.1a 语境，不构成机制矛盾。属编辑级缺限定。
- 结论：推翻。跨线标量 load = 1 cflow / 1 LRQ entry 是 Block §0:34 的明文规定，与 :39/:64/:115/187 及 LoadUnit:189/192 自洽；唯一缺陷是 LoadUnit:11 总述句缺"vector 侧"限定。

---

### E2 — 判定: 确认 (Blocker)

- 核对路径
  - `$R/LSQv2_Block_Spec.md`:44, 45, 46, 67, 75, 548, 778
  - `$R/LSQv2_VirtualStoreQueue_SubBlock_Spec.md`:42, 84, 94, 118, 130–133, 141, 259
  - `$R/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`:43, 129, 130, 132, 186, 188, 213, 324
  - `$R/LSQv2_StoreUnit_SubBlock_Spec.md`:73, 147, 292
- 原文事实
  - Block:44 断言 "`canWB` … is never set for a uop whose cflows are not `allValid`"；VSQ:141 复述 "R1 never retires an un-`allValid` store (C-4 closed by construction)"，并被 VSQ:259 写成 `test_retire_walk_r1.py` 的断言。
  - canWB 的实际门在三处均为三 conjunct、无 dataValid：Block:67、Block:75 (I4)、Block:548 (§6.2 step 4)、VSQ:130–133 (§3.2 #1b)、PSQ:186 (i)–(iii)。
  - PSQ:213 drain 游标判据：`allocated ∧ canWB ∧ (allValid ∨ has_exception ∨ sc_failed)`。
- 反证尝试
  1. 「executed 蕴含数据落地」失败：VSQ:42/84 与 StoreUnit:73/147 一致把标量 store 的 `executed` 定在 **`write_addr`（STA）效应边**，而 `dataValid` 由 `write_data`（STD）置位（PSQ:129）；PSQ:324 明确 "STA-before-STD and STD-before-STA both reach allValid"，即 executed 可在 dataValid 之前若干拍。
  2. 「canWB walker 补了门」失败：PSQ:188 的传播谓词只有 `canWB ∧ ¬canwb_propagated ∧ allocated`。
  3. 「占位/SC 例外另有解释」失败并把问题放大：PSQ:130 的 has_exception entry "never issues a PA request; drains as a no-op pop"（其 dataValid 永假），PSQ:186 又规定 "The mark is set **regardless of `has_exception`**"。若按 Block:44 读，这类 entry 永远拿不到 canWB → ROB head 永久卡死；同时 PSQ:213 的 `(allValid ∨ …)` 析取项在 canWB⇒allValid 下恒真，`has_exception`/`sc_failed` 两支成为死码。
- 结论：确认(Blocker)。正确承重文本是 Block:67/75/548 + VSQ:130–133 + PSQ:186（三 conjunct、无 dataValid），假不变量在 Block §0:44 末子句与 VSQ §3.2:141（连带 VSQ:259 的测试义务不可满足），并令 PSQ §3.5:213 的 `(allValid ∨ …)` 退化为死条件。

---

### E3 — 判定: 确认 (Blocker)

- 核对路径
  - `$R/LSQv2_LoadQueueReplay_SubBlock_Spec.md`:33, 41, 88, 89, 98, 111, 134–144, 153, 193, 222, 230
  - `$R/LSQv2_LoadUnit_SubBlock_Spec.md`:120 (§3.1a #3), 50, 52
  - `$A`（全文 grep "cause-free" = 0 命中）
- 原文事实
  - LRQ:111 出生段在列出 birth 写 `scheduled` 之后追加例外：「**and `False` for a cause-free generation that proceeds straight to the query/data path**」。
  - "cause-free" 在 15 个 LSQv2 文件中仅出现 1 次（即 :111 自身），在 ADR 0043 中 0 次 → 无定义处。
  - 承重前提三处一致：LRQ:88（`scheduled` 默认 `True`，"generation_alloc sets it (the birth edge)"）、:153（"¬scheduled ∧ ¬pass_in_flight 合起来才等于 no pass in flight … 这是谓词的 load-bearing premise"）、:193（"NOT selectable at that edge … the birth sets scheduled"）、:230（`test_no_double_inflight.py`：birth 到首个 s3 fate 之间不得出现在 `reissue_out`）。
- 反证尝试
  1. 候选谓词是否有 cause 项挡住：LRQ:153 的谓词是 `allocated ∧ ¬scheduled ∧ ¬blocking ∧ ¬pass_in_flight ∧ ¬head_gated`，无 cause 项；§3.2 表(:134–144) 只为**有 cause** 的 entry 置 `blocking` 初值，cause-free 出生 `blocking=False`（:96），Level-1 分类(:153) 只在存在 data-class 候选的周期排除它 → 出生即成为候选，重开 two-pass（:153 自述后果："two passes for one cflow — a duplicated completion, a duplicated LRQ free (double free) and a duplicated MergeBuffer scatter"）。
  2. 试图把 "cause-free generation" 解释为"已分配但 pass 尚未入管"的合法中间态：被 LoadUnit:120 排除——LRQ-full 与 per-uop ordering gate 都 hold **generation 本身**（"a stalled generator holds no LRQ entry"），不存在先出生后进管的窗口；:111 同段亦写 "the scalar s0 accept IS the pass"。
  3. 该 clause 是否只影响可观测性而无正确性后果：否。:89 表明同类窗口在 re-issue 侧要用 `pass_in_flight` 单独封堵，出生侧正是靠 `scheduled=True` 封堵。
- 结论：确认(Blocker)。LRQ §3.1:111 末尾的未定义例外与 §0:33 / §2:88 / §3.3:153 / §4:193 / §6:230 五处承重陈述互斥，按 :111 实现即重现 double-free/double-pass；该词无任何定义处。

---

### E4 — 判定: 确认 (Blocker)

- 核对路径
  - `$R/LSQv2_LoadQueueReplay_SubBlock_Spec.md`:45, 41–49 (§1.1 全端口), 54–63 (§1.2 全状态读), 71–73 (§1.3), 77 (§1.4), 87–103 (§2 全字段), 98, 165, 167, 240
  - `$R/LSQv2_Block_Spec.md`:308, 312, 605, 607, 640
  - `$R/LSQv2_VirtualLoadQueue_SubBlock_Spec.md`:98, 213
  - 对照实现：`$R/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`:42, 89, 94, 96（store 侧 `tlb_txn` 表 + `alloc_tlb_txn` callee 承载同一 §20 G-16 条件）
- 原文事实
  - LRQ:45/:167 要求：killed entry 的 slot **held** 直至 "the `translate_result` has been matched-and-dropped — AND until every D-Cache echo issued under that identity has landed and been matched-or-dropped"（free = marked ∧ no-in-flight-echo）。
  - §2 字段全表（:87–103）无任何 outstanding/echo/hold 状态位；本文件中 "echo" 一词只出现在 :45 与 :167 两段叙述里。
  - §1.1 端口全集（:41–48）不含任何 echo 落地输入；§1.2 状态读全集（:54–63）不含 D-Cache 响应。
- 反证尝试
  1. 「由 `write_resolved_addr`(:44) 间接给出 translate 半」：该边只在 s1 translate **命中**时由拥有该 entry 的 pass 驱动（:92/:93），fault/Nack 臂与被杀 pass 不驱动，且 :167 要的是"matched-and-dropped"这一专用事件，非地址刷新。
  2. 「由 §1.2:61 的 per-request `translate_result` 匹配（carrier (i)）给出」：该行消费方限定为 `C_TM` wake，匹配键 `tlb_hint_id` 依 :98 在出生时为 `None`、只由 s3 replay kind(C_TM) 写入 → 首 pass 出生即被杀者根本没有可匹配的 outstanding 键；被杀 entry 的 cause 是 `killed`，不走 `C_TM` 行。
  3. 「由 `fu_real_complete`/`kill_cflow` 间接给出」：:73/:77 表明 `kill_cflow` 方向是 LRQ→LoadUnit（通知被杀），`fu_real_complete` 是 LoadUnit→IQ（Block:315/W23），两者都不向 LRQ 报告 echo 落地；D-Cache 的 `LoadDCacheResp`（Block:308、parent W11）只路由到 LoadUnit，而 LoadUnit 对被杀 pass "reaches s3 with no fate and drives no `enqueue`"（LRQ:45 自述）。
  4. 外溢确认：VLQ:213 的 close-out 明确把 G-48 的交付形式判给 LRQ（"every LRQ entry … is itself held by §20 G-16 until its echoes drop"），并**否决** per-uop 计数替代方案（"a second copy of state the LRQ already owns"）——而 LRQ §2 恰恰没有这份 state，故 VLQ 的 free/`lq_free_edge` 亦失去依据。
- 结论：确认(Blocker)。LRQ §1.1:45 与 §3.5:167 的 slot-hold 判据在 §1（:41–63、:71–77）与 §2（:87–103）中既无状态载体也无落地端口，唯一可构造对照（PSQ:42/89/94 的 `tlb_txn` 表）在 load 侧没有声明。

---

### E5 — 判定: 确认 (降级为 Major)

- 核对路径
  - `$R/LSQv2_VirtualStoreQueue_SubBlock_Spec.md`:148
  - `$R/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`:51
  - `$R/LSQv2_StoreSetCL_SubBlock_Spec.md`:52, 129, 152, 239
  - `$R/LSQv2_LSQParentCL_SubBlock_Spec.md`:133, 157, 163 (row 8b, 位于 §3.2), 291, 308, 311；§1.2b 全表 :49–92（grep `free_store` = 0 命中）
  - `$A`:350（§20 G-50）
- 原文事实
  - VSQ:148：「the **PSQ** declares itself the `free_store` listener on this FREE/DEALLOC edge」。
  - PSQ:51 行首即标 "listener declaration, **not a callee of this structure**"，正文：「The VSQ FREE/DEALLOC edge's listener is **StoreSetCL's** `free_store(tid, vsq_id)` … The callee itself is StoreSetCL §1.1's」。
  - StoreSet:52 + parent:163 + parent:311（g-P7）三处一致：callee 与投递对象 = StoreSetCL。
  - ADR:350 的 homes 列表写「**Parent §1.2b (order 8b)**」。
- 反证尝试
  1. 「三重矛盾」被削弱为「一处措辞错置」：权威归属在 callee 主页 + fan-out 行 + g-P7 三处一致，PSQ 自身在 :51 明确否认 callee，实现者不会把 `free_store` 建到 PSQ；VSQ:148 是对 ADR:350 字面的忠实引用，缺陷源在 ADR 用词（把 G-22 的 "listener-declaration shape" 与 callee 归属混写）。
  2. 「order 8b 一边宣布退役一边被当现役引用」**推翻**：parent:133 明文 "Orders keep their numbers as delivery targets, not as a sequence"，被退役的是顺序语义（:131 标题、VSQ:28），编号仍为有效投递目标；:163 亦自陈 "listed after row 8 for numbering only"。
  3. 「parent §1 无接口行」**成立且可第三方复核**：§1.2b 的 38 行（:55–92）不含 `free_store`（grep 0 命中），而 ADR:350 把 home 写成 §1.2b——即该 ADR 声明的 home 不存在，Gate-2 的 `wrow_census`（Block:638）与 parent:291 的 `test_wrow_census` 都覆盖不到此边。
- 结论：确认(降级为 Major)。实质缺陷 = VSQ §3.2:148 把 listener 错置给 PSQ（源自 ADR:350 自身用词）+ ADR:350 声明的 home「Parent §1.2b」与 §1.2b 实际行集不符（该边只在 §3.2:163）；"order 退役" 与"三重矛盾"两 prong 应丢弃。

---

### E6 — 判定: 确认 (Blocker)

- 核对路径
  - `$R/LSQv2_VirtualStoreQueue_SubBlock_Spec.md`:83, 94, 101, 38–42 (§1.1 callee 全集), 46–53 (§1.2 全集), 55–63 (§1.3 全集), 310, 342
  - `$R/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`:43 (§1.1 `write_addr`), 79, 124, 155, 186, 188, 205–209, 294
  - `$R/LSQv2_LSQParentCL_SubBlock_Spec.md`:74 (W12), 32–48 (§1.2a mesh), 55–92 (§1.2b)——全文件 grep `link_head` = 0 命中
- 原文事实
  - VSQ:83/94/310/342：`entries[i].link_head` 的 setter 是 "the PSQ's `write_addr`（first call）"，且 "**Written by the PSQ and read by nothing in this structure**"。
  - PSQ:155 末句：uop-granular 效应含 "**and the VSQ entry's `link_head`** — written on this same first/allocation-beginning call"；PSQ:79："**no second copy is kept here** … What this structure owns is the edge that fills it"。
  - 消费侧在 PSQ：PSQ:186 "set `canWB` on `link_head[vsq_id]`"、:188 walker seeds on `link_head`、:205–209 drain cursor。
- 反证尝试
  1. 「可解释为 VSQ 由已声明输入内部推导」失败：VSQ §1.1 五个 callee（:38–42）与 §1.2（:48–53）的全部 payload 都不含首槽 `ps_idx`/`orb_idx` 身份；`enq_alloc` 在 dispatch 时刻、`uop_drained` 只带 `vsq_id`。
  2. 「PSQ 自建 head 记录」被规范明文排除：PSQ:124 "The head of the list is NOT here — the VSQ entry holds it"、:79 "no second copy is kept here"，VSQ:342 "No duplicate state"。
  3. 「parent 有 transport」失败：W12（:74）只写归属注记 "(no physical-range arithmetic — the VSQ entry holds the link head)"，不是边；§1.2a mesh（:32–48）无 link_head 行；§1.2b 38 行无 link_head；PSQ §1.2 读表（:55–61）亦无对 VSQ `link_head` 的读行——即写、读两个方向都无传输。
  4. VSQ:342 的自证「the split (head here, writer there) is stated on both sides」把**声明对称**误当**传输闭合**：两侧都有句子，没有任何端口/ mesh 行。
- 结论：确认(Blocker)。跨结构写 PSQ→VSQ 无 callee（VSQ §1.1:38–42 无该端口）、parent W 表零命中，且唯一消费者 PSQ（§3.4:186/188）对该 VSQ 字段的读同样无 §1.2/parent §1.2a 载体；正确修复位置是 VSQ §1.1 + PSQ §1.1/§1.2 + parent §1.2b。

---

### E7 — 判定: 推翻

- 核对路径
  - `$R/LSQv2_LoadQueueRAR_SubBlock_Spec.md`:20, 43, 89, 113, 115, 124–131 (§4 表), 134 (intra-pass order), 136 (visibility matrix), 142, 152, 158, 160, 182
  - `$R/LSQv2_LoadUnit_SubBlock_Spec.md`:192；`$R/LSQv2_Block_Spec.md`:36 (D-1=B)
- 原文事实
  - 不可见规则的原文是**同拍**而非**同 call**：RAR:130 "entry allocated at N → visible to queries … N+1"；:136 "a load registered at N is invisible to a query at N — **the intended scenario cannot hit this** (the older load executes later than the younger's registration by construction), and the residual window is XS behavior"。
  - H18（:115）针对的是 **两个 sibling uop**（共享 `rob_idx`、`lq_idx` 不同）的注册/查询；:160 的测试只要求 "the younger sibling's released registration matches an older sibling's query and the violation fires"。
- 反证尝试
  1. 检查"本轮不含本次 call 自身但含兄弟"式措辞：不存在该措辞——:136 的排除主语是 "a query at N"，与是否同一 call 无关；且 :113/:134 的 `rar_p0` staging 使同 call 的多余 query 在后续拍被扫描，而 :136 定义 Q = **扫描拍**，故 Q ≥ N+1 的同 call query **能**看到本 call 的 N 边注册。
  2. 时序可达性：younger uop 先执行、其注册在早拍；older uop 的 s2 query 在晚拍（这正是 RAR 场景定义，:115），故 H18 场景的两个事件天然分处不同拍；:89 的注册条件 `is_after(req.lq_idx, ld_wb_ptr)` 亦要求注册时存在更老的未完成 load，方向一致。
  3. 同 uop 的 bank-conflict 分裂 cflow 共享 `lq_idx` → `is_after` 等值 false 不触发，但那是「同一 uop」而非 H18 的 sibling-uop 场景，:115 陈述的失效原因是 `rob_idx` 等值。
  4. 测试可行性：:152 硬规则要求 release 由 TestbenchInjection §1 注入器驱动，测试可在不同拍分别驱动两 sibling 的注册与 release，断言可成立。
- 残留（编辑级）：:136 把 residual window 的出处指向 §5，而 §5（:138–148）无对应条目——悬空引用。
- 结论：推翻。RAR §3.4:113/§4:130/:136 的排除范围是"同拍分配对同拍 query"，且 :136 已给出场景不可命中该窗口的论证；与 §6:160 的测试义务可同时为真。

---

### E8 — 判定: 确认 (降级为 Major)

- 核对路径
  - `$R/LSQv2_LoadQueueReplay_SubBlock_Spec.md`:71 (§1.3 `reissue_out`), 89, 147 (§3.2 liveness gate), 153, 197
  - `$R/LSQv2_LoadUnit_SubBlock_Spec.md`:50, 62 (`lrq_reissue` callee), 236
  - `$R/LSQv2_LSQParentCL_SubBlock_Spec.md`:49–92 (§1.2b 全部 38 行；W25=:92), 32–48 (§1.2a mesh), 291 (`test_wrow_census`), 308/311
  - `$R/LSQv2_Block_Spec.md`:638 (Gate 2 定义), 71 (§1.3 无 reissue 行)
  - `$R/LSQv2_VirtualStoreQueue_SubBlock_Spec.md`:55–63 (§1.3 export 全集), 77 (`allocated` 行)
- 原文事实
  - `reissue_out` 在 parent §1.2b 与 Block 全文均无行（Block grep `reissue_out` = 0）；parent 中 "re-issue" 14 处命中全属 store 侧 `translate_req` re-issue（W4a:86）与叙述，无 LRQ→LoadUnit 边。
  - LRQ:147 规定 liveness gate 逐 compare 读目标 VSQ entry 的 `allocated` 位，并称其为 "the VSQ's §1.3 export, this structure's normal status mesh, no new port"；但 VSQ §1.3（:59–63）的 export 行不含 `allocated`，其 "entry fields" 行（:60）消费方列为 RAW / VectorLSQ / StoreUnit；parent §1.2a mesh（:32–48）的 LRQ 行只覆盖五个 frontier(:39)、`sq_empty`(:41)、`translate_result`(:42)、epoch level(:43)、`ld_wb_ptr`(:44)；LRQ §1.2（:54–63）亦无该读行。
- 反证尝试
  1. 「parent 自称 exhaustive」**推翻**：:291 的 census 断言是「行索引与表列出同一 38 行 / 无重复 W# / 后缀规则」，Block:638 的 Gate 2 只比对**已存在** W 行的 payload 反引号字段集；两者都不声明覆盖全部跨 child 边，故"自相矛盾"不成立。
  2. 「阻塞构造」也推翻：两端点已互名互配（LRQ:71 ↔ LoadUnit:62 `lrq_reissue`，:153/:197 给出同拍选出、N+1 被 s0 接受），LoadUnit:5 亦把 `reissue_out` 列入 Consumes；缺的是 parent 布线索引行。
  3. `allocated` 位读无需"端口"：组合读按 parent:32 的规则必须经 parent mesh 登记，但无数量上限（120 次的代价是 :153 全表扫描既有形态），故指控的"120 次读无端口"表述过强，其实质是**注册缺失**。
- 结论：确认(降级为 Major)。事实性缺失两处——parent §1.2b 无 `reissue_out`/`lrq_reissue` 行（现有 38 行，:55–92），LRQ §3.2:147 的 `allocated` 位读在 LRQ §1.2:54–63、parent §1.2a:32–48、VSQ §1.3:59–63 三处皆无行；"exhaustive 自相矛盾"与"无端口即不可实现"两 prong 应丢弃。

---

### E9 — 判定: 确认 (Blocker)（第一 prong 推翻，第二 prong 成立）

- 核对路径
  - `$R/LSQv2_Block_Spec.md`:284–330 (§3.1 census，含 :301)、419–424 (§3.6)、44, 45, 47, 52, 53, 55, 56, 89, 267, 539, 540, 548, 610, 811
  - `$R/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`:43, 83, 85, 124, 127, 129, 155, 157, 186, 191, 192, 194–197, 260, 266–269, 271, 294, 305, 371
  - `$R/LSQv2_StoreUnit_SubBlock_Spec.md`:70, 73, 147, 246；`$R/LSQv2_VirtualStoreQueue_SubBlock_Spec.md`:84, 130–133
  - `$A`（§20 M6 / §20 G-1）
- 原文事实
  - PSQ:155/294：uop-granular 效应（`sta_nsLsElem`、`psLsElem_latched`、credit release、`sta_done`、VSQ `link_head`）全部落在**第一**个 `write_addr` call，:294 更自陈 "**so `sta_done` precedes the uop's full residency**"，同时定义 "a uop's address-visible point is the **LAST** of its `psLsElem` calls"。
  - PSQ:191 `cflow-resident` = `sta_done` ∧ "every cflow **linked** to the VSQ entry holds a real PSQ entry"；:266 `st_addr_ready`、:268 `retire_ready`、:269 `visibility` 均以同一"已到达/已链接集合"上的量词书写。
  - PSQ:194–197 列举的三 case 只有 PRE-STA / DRAINED / EXCEPTING AT STA，无"部分到达"case；:371（ADR §20 G-1）承认 "The run's indivisibility is NOT assumed"，且 M6 使一次 STA 运行长达 `psLsElem` 拍（:157 "a store uop occupies its STA pipeline for `psLsElem` cycles"）。
- 反证尝试
  1. 「Block §3 未登记 write_addr 即缺陷」**推翻**：Block:811 的 M6 home 列表自陈 "**Cross-ref only** — PSQ §1.1/§3.1/§3.2 own it"，其 Block 侧 home 是 §0 两行 + §2.6(:267) + §6.2 step4(:548) + §7 census；§3.1 的登记规则（:301 `alloc_tlb_txn` 先例）只在"ADR 指名 Block §3.1 为 census home"时收内部边，且 :301 正文已在本普查内写明 `write_addr` 的多接口同族性与三臂 payload（"the same edge class as `write_addr` … **The `write_addr` slot this census's discipline covers is THREE-ARMED**"）。
  2. 「有期望计数项挡住部分到达」失败：唯一候选 `psLsElem_latched`（:83）自陈 "**nothing outside §3.7 reads it**"（只用于 cancel credit 的 `psLsElem − k` 支），:271 的 `psLsElem > 0` 只做候选集排除，不进入 residency 量词。
  3. 「VSQ `executed` conjunct 挡住」失败：VSQ:84 / StoreUnit:73/147 把标量 store 的 executed 定在"the `write_addr` effect edge"，而跨线标量 store 是**两次** call（:157）且每 lane ≤1 call/cycle → 第一次效应边即可置 executed，三 conjunct 全绿。
  4. 「只影响 retire_ready，因而受 ROB head 保护」失败：`visibility`(:269) 独立被 RAW 注册/释放键消费（Block:89 I18、Block:539 §6.1 step 4 的 RAW 注册键、Block:540 step 5 的"forward miss ⇒ 完成"），后果与 M1 关闭的洞同型——年轻 load 在第二 cflow 尚未分配时完成、该 cflow 落地时无在飞对象可 nuke。
- 结论：确认(Blocker)。承重缺口在 PSQ §3.4:191 与 §3.8:266/268/269 的量词域（应改为对 `psLsElem_latched` 的到达计数判定），并由 §3.5:294 与 §4:305 的"first-call 效应 vs last-call 可见点"自证；"Block §3/§3.6 未登记 write_addr" prong 应丢弃。

---

## 汇总

| 项 | 判定 | 关键行 |
|---|---|---|
| E1 | 推翻 | Block:34/39/115；LoadUnit:187/189/192（仅 :11 缺限定） |
| E2 | 确认(Blocker) | Block:44 vs Block:67/75/548 + VSQ:130–133 + PSQ:186/213 |
| E3 | 确认(Blocker) | LRQ:111 vs :88/:153/:193/:230；"cause-free" 全文唯一命中即 :111 |
| E4 | 确认(Blocker) | LRQ:45/167 vs §1 :41–63/71–77 与 §2 :87–103；VLQ:213 外溢 |
| E5 | 确认(降级 Major) | VSQ:148 + ADR:350 homes「Parent §1.2b」不存在（实际 §3.2:163） |
| E6 | 确认(Blocker) | VSQ:83/342 + PSQ:155/79；parent grep link_head = 0 |
| E7 | 推翻 | RAR:130/136/115/160（排除主语是同拍而非同 call） |
| E8 | 确认(降级 Major) | parent §1.2b 38 行无 reissue_out；LRQ:147 的 allocated 读三处皆无行 |
| E9 | 确认(Blocker)（第二 prong） | PSQ:155/294/191/266/268/269/83/371；§3 普查 prong 推翻 |

应丢弃的指控成分：E1 全部（仅存编辑级缺限定）、E7 全部、E5 的"order 8b 退役互斥"与"三重矛盾"、E8 的"parent 自称 exhaustive 故自相矛盾"与"无端口即不可实现"、E9 的"Block §3 未登记 write_addr / M6 无 Block 描述"。
