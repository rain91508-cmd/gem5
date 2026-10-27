# A3 — LSQv2_Block_Spec.md §4 Sub-block Map / §5 memoryType / §6 End-to-end Flows（447–595 行）

## 覆盖范围与总体评价

- 逐行通读 `LSQv2_Block_Spec.md:447–595`（§4/§5/§6 全部，含密集表格与单行超长段落），并对 §4 声明的 14 个子块逐一在磁盘 `LSQv2_*_SubBlock_Spec.md` 点状核对标题、§4 Timing、被 §6 引用的机制小节是否存在。
- §4 子块清单与磁盘文件是**闭合的**（14 行 vs 14 个 LSQv2 子块/注入文件，无缺文件、无多余文件）；问题集中在**行内职责描述陈旧**（snapshot recovery、recovery staggering、9-step）与**跨块所有权重叠**。
- §5 分类器对已声明的 3 个 pbmt 值是完备的（8 组输入全覆盖），但**输入域本身少一个值（PBMT=11 保留态）**、**3 个未用编码未声明 reserved 且 `isCacheable` 谓词在 `b100` 上返回 1**，与 "(only `b000`)" 直接冲突。
- §6 是本次最弱的一节：它一边自称"自包含/fan-out contract"，一边把 §0/§3.6/子块 §3 的规则**二次复述且已漂移**（trigger 数、sta_done 真值、squash 粒度、LRQ 释放键、cause=killed、NSQ 取 credit 的边），其中 2 处构成规则级直接冲突（Blocker）。
- 模板符合性：§0 声明遵循 Variant B（"as-is, including its §6/§8 shape"，`:30`），而 Variant B 明令丢弃 §5 Data Flows/§6 FSM（Template Appendix A 6/8）；本文 §6 却是 End-to-end Flows、§7 是 Cutover Gate —— 声明与实际结构互斥，且 FSM 类行为的安放完全外包给子块。
- 合计 35 条：Blocker 2 / Major 19 / Minor 12 / Editorial 2。

---

### F-01. §4 时序委派声明把 `@update_ff` 计入 "9-step `@update_once` order"
- 严重度: Minor
- 类别: 2, 10
- 位置: LSQv2_Block_Spec.md:449 / §4 Delegation note (M-16)
- 证据: "intra-pass order and per-operation latencies — each sub-block's own §4 (PSQ §4 incl. its 9-step `@update_once` order …)"；实际 `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:305`："…(8) ORB promotion/swap …; **(9) `@update_ff`**."
- 问题: 被引用的 9 步中第 9 步是 `@update_ff`，而同一句强调的 §9 约定是 "`@update_ff` **before** `@update_once`"。§4 用"9-step @update_once order"命名，等于把一个 ff 步骤当作 once 序列的第 9 项，读者无法判断 PSQ 的 once 序列到底是 8 步还是 9 步。
- 建议: 改为"PSQ §4 的 8 步 `@update_once` intra-pass order + `@update_ff` 提交点"，并在 §4 注明 intra-pass 列表若含 ff 项须单列。唯一来源仍是 PSQ §4，本文只改计数口径。

### F-02. §4 称父块"sole owner of the external ports"，但 §5/§6 让子块直接驱动这些端口
- 严重度: Major
- 类别: 1, 2
- 位置: LSQv2_Block_Spec.md:453 / §4 row 3（并见 505–517、538、549、577）
- 证据: row 3 "**top-level wiring; sole owner of the external ports (§3)**"；§5.3 `:515` "LoadUnit … `memory_type` on `LoadToDCacheReq`"、`:517` PSQ "…`StoreToDCacheReq`"；§6.1 `:538` "s0→s1: `translate_req`"；§6.2 `:549` "Drain: cflow beats issue via `dcache_store_pa_req`"。子块侧 `LSQv2_LoadUnit_SubBlock_Spec.md:72/74`（§1.2 CallerIfcCL outputs）把 `translate_req`/`dcache_load_pa_req` 列为自己的 CallerIfcCL outputs，父块 §1.1（`:28`）又写 "owned here, **no child touches them**"。
- 问题: §3.1 census 里 `translate_req`/`dcache_*_pa_req` 都是 Block 外部端口（Dir=out），而 §5.3/§6 一致地把**发起方写成 LoadUnit/StoreUnit/PSQ**。"sole owner / no child touches" 与流程文本、`DTLBPorts=7` 的 requester census（其计数对象正是各子块的 translate 边）三者互斥。
- 建议: 在 §4 row 3 把"sole owner of the external ports"限定为"sole owner of the **CalleeIfcCL** intake + status outputs"，外部 CallerIfcCL 端口按 §3.1 `Dir` 列逐个标注 driver（LoadUnit / StoreUnit / PSQ / parent），并与父块 §1.1 同步改写。所有权唯一来源应落在 §3.1 的 Dir 列。

### F-03. §4 三行把同一个 `visibility` 读取分别指派给 RAW、LRQ、LoadUnit
- 严重度: Minor
- 类别: 7
- 位置: LSQv2_Block_Spec.md:457 / :458 / :461（§4 rows 7、8、11）
- 证据: row 7 "**the registration/release keyed on the `visibility` condition (§13 R5 …)**"；row 8 "**the `visibility` frontier as the RAW key read — NOT a load-completion gate (§13 R5, §3.2a)**"；row 11 "the `visibility` frontier as the RAW registration/release **read**"。
- 问题: 同一条"读 visibility 做 RAW 登记/释放"的所有权写在三行里，而 §0 I18 与 §3.6 明确该键的机制 home 是 RAW §3.1 #1/§3.2 #1（LRQ §3.2a 只保留 poll 并自称"owned by RAW §3.2"）。三处并列使读者无法判断谁是单一来源，后续任一改动都可能只改其中一行。
- 建议: row 7 保留唯一表述，row 8/row 11 改为纯指针（"visibility 由 RAW §3.1 #1/§3.2 #1 消费；本块只 poll/只调用 register"），删去重复的机制归属句。

### F-04. §4 的 recovery 职责与委派注释仍是被 §6.6 废止的 snapshot/多步模型
- 严重度: Major
- 类别: 1, 6
- 位置: LSQv2_Block_Spec.md:459 / :449（§4 row 9、Delegation note）
- 证据: row 9 "VSQ … snapshot recovery"；`:449` "**per-cycle phase ordering** — LSQv2_LSQParentCL §4.3 (with … §4.2 **recovery staggering** …)"；对照 `:588` "~~LQ recovery ≤ 3 cycles, SQ recovery ≤ 4 cycles (**snapshot-based VSQ restore**, VSQ §3.3)~~ **Recovery is the ADR §20 G-42 one-cycle mark pass**"；VSQ `:149` 标题 "`cancel_after` — the ONE-CYCLE mark … **NO ROLLBACK**"，父块 §4.2 亦已 strikethrough `snapshot physical-pointer restore`。
- 问题: §4 同时把"snapshot recovery"记为 VSQ 的职责、把"recovery staggering"记为读者要找的时序来源，而 §6.6 与被引用的子块都已宣告该模型废止；父块 §4.2/VLQ §4.3 标题与正文里仍残留 `LQ_R/SQ_R`、"cycle 1 … cycle 3 report + FSM exit" 的相位叙述。三处口径互斥，实现者无从判定 recovery 到底是一拍还是三到四拍。
- 建议: row 9 的 "snapshot recovery" 删除，改 "one-cycle cancel-MARK（§20 G-42），physical free 异步"；`:449` 的 "§4.2 recovery staggering" 改 "§4.2 one-cycle mark window"；并把 recovery 时序的唯一来源钉在父块 §4.2（§6.6 只留 fan-out 契约），同时要求 VLQ §4.3 去掉残留相位编号。

### F-05. §4 row 13 与 §6.4a step 2 的 record free 条件仍是 §20 前的"per-uop record"表述
- 严重度: Major
- 类别: 6
- 位置: LSQv2_Block_Spec.md:463 / :575（§4 row 13、§6.4a step 2）
- 证据: row 13 "**the record free conditions — store: STA-complete ∧ STD-trigger-delivered (C1-2); load: `execute_vec_load` accept (ADR §14 G-11)**"；`:575` "**The uop record frees when** its STA completion … ∧ its STD trigger delivered"；对照 §2.6 `:269` "**The record is now the per-INSTRUCTION `ls_insts[rob_idx]` … so the free edge is composed with "and it was the last sibling to free"**"。
- 问题: 两处复述都漏掉"仅当该 uop 是最后一个 free 的 sibling"这一复合条件，且 `:575` 仍以 "the **uop** record" 称呼已删除的 per-uop 表。照 §4/§6 的文本实现会在每个 sibling 的 STA/STD 边重复释放同一条 instruction record，正是 §2.6 警告的 over-subscribe 反向缺陷（槽位提前归还）。
- 建议: 两处改写为 §2.6 的合成式（"the instruction's **last** uop reaches … ⇒ free `ls_insts[rob_idx]`"），`uop record` 改为 `instruction record`；唯一规范来源为 §2.6 的 record-free 条目，§4 row 13 只保留指针。

### F-06. §4 的测试计划文件数（15）与其自身清单（14 行）不一致
- 严重度: Minor
- 类别: 4, 9
- 位置: LSQv2_Block_Spec.md:470 / §4 MC-17 note（清单见 451–466）
- 证据: "**The path above names 15 test-plan files**; **0 of the 15 exist**"；而 `:451–466` 的表只有 14 行（row 2、3–15），`:13` 也写 "one of the **14** sub-block / injection specs it maps (§4)"。
- 问题: "15" 与 §4 清单和本文自述的 14 个 spec 都不吻合，且无法从文本判断第 15 个计划是否对应某个未列入 §4 的对象（`docs/block_testplan/` 现仅有 BAC/BPredUnit/Fetch/FTQ，无从校验）。同时编号列 `3…15` 后跟 `2`，缺 `#1`，读者会以为漏了一行。
- 建议: 把计数改为与 §4 行一致的 14（或显式列出第 15 项及其对应 spec），并将编号列重排为 1–14 或注明该编号继承自外部登记表的既有 ID；测试计划义务的唯一来源仍在 §4 note + §7，不应有两套计数。

### F-07. §5.1 未声明 3 个保留编码，且 `isCacheable` 谓词在 `b100` 上为真
- 严重度: Major
- 类别: 3, 1
- 位置: LSQv2_Block_Spec.md:480–488 / §5.1
- 证据: 表只列 `b000/b001/b010/b101/b111`；`:488` "Derived predicates: … **`isCacheable = ¬bit0 ∧ ¬bit1`** (only `b000`)"。
- 问题: `b011/b100/b110` 既未声明 reserved，也无"memory_type ∈ 5 值"的断言；按 `:488` 的公式，`b100` 会得出 `isDeviceRegion=1` 且 `isCacheable=1`，与括注 "only `b000`" 矛盾。而 §5.3/§0 I11/C-8 的谓词正是 `¬isCacheable(memory_type)`，注入面（§2.5 "Each test declares its own …"、TestbenchInjection §2/§4 的 PMA 注入）允许 TB responder 直接给 `memory_type`，一个非法编码会让 device 访问被当作 cacheable，NC head-hold 与 NC-atomic-fault 双双失效。
- 建议: 在 §5.1 加一行闭合式声明：这 3 个编码 **reserved / unreachable**，任何接收方以 `memory_type ∉ 5 值` 触发 assertion（并列入 §7 的 responder 义务）；同时把派生谓词写成 5 值枚举的显式集合（或以 `isCacheable := (code == b000)`）取代位式公式，使 "only b000" 在编码空间内恒真。唯一来源保留在 §5.1。

### F-08. §5 未定义 `bit2/bit1/bit0` 的位序，也没有 §2 的宽度登记行
- 严重度: Minor
- 类别: 3, 8
- 位置: LSQv2_Block_Spec.md:488 / §5.1（并见 §2 宽度表 `:128–147`）
- 证据: "`isDeviceRegion = bit2`; `isMMIO = bit1`; `isPbmtNC = bit0 ∧ ¬bit1`"；§2 宽度表含 `LQIdxW…EpochW` 等行但**无任何 `MemoryTypeW`**，且 `:124` "No `LSQv2_*` spec may define a local capacity/width constant"。
- 问题: 位序只能从表里 `b101/b111` 是 Device 这一事实反推（最左 = bit2），文本从未声明；反向读取会得到完全错误的派生谓词。同时 §5.1 用字面量 "3 bits" 定义了一个跨 §3.1/§3.4 多个端口携带的字段宽度，违反 §2 的 one-width-home 规则（§7 sweep (c) 正是查这一类残留）。
- 建议: §5.1 增补位序定义（"`bXYZ`：X=bit2…Z=bit0"）并在 §2 宽度表加 `MemoryTypeW = 3` 行，由 §5.1/§3.3/§3.4 引用而非各自写字面量。

### F-09. §5.2 分类函数的输入域缺 PBMT=11，伪码也无 default 分支
- 严重度: Major
- 类别: 3
- 位置: LSQv2_Block_Spec.md:492–501 / §5.2
- 证据: "`classify(paddr, pbmt)` with `pbmt ∈ {PMA(00), NC(01), IO(10)}` from the PTE (Svpbmt…)"；伪码只有 `if pbmt == NC: …` `if pbmt == IO: …`，其后以注释 "# pbmt == PMA: the table decides" 直接落到 PMA 表。
- 问题: PBMT 是 2 bit 字段，保留值 `11` 既不在声明域内，也没有 else/默认分支——按伪码字面读，`11` **静默等同于 PMA(00)**，而 RISC-V Svpbmt 对保留值应视为访问错误。§5 自称"the single authority for the encoding and classification"，因此该缺口不能靠"上游 DTLB 应该会拦"来补（上游是 §5.3 里"not an LSQv2 file"的 v1 addendum）。
- 建议: 在 `:492` 把域写成完备集合（含 `RESERVED(11)`）并新增一条分支：`pbmt==11 ⇒ access-fault`（或明确声明 reserved PBMT 由本规范外的 MT 检查拒绝，并把该拒绝点登记进 §5.3 slice 表 + §7 的 responder 义务）。同时把 "# pbmt == PMA" 注释改为显式 `else:`。

### F-10. §5.2 对 device region 的 `pma.cacheable` 未声明为 don't-care
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_Block_Spec.md:495–500 / §5.2（输入定义见 `:250` §2.5）
- 证据: "`pma = PMA_REGIONS.lookup(paddr)  # (is_device_region, cacheable)`" … "`if pma.is_device_region: return deviceIo`"。
- 问题: §2.5 的 region 条目携带独立的 `cacheable` 位，但 classify 在 `is_device_region=1` 时完全忽略它（device+cacheable=1 静默变成 `deviceIo`）。这条"被忽略"的规则从未写出，实现者可能保留 `cacheable` 作为第二条件，产生 device 区返回 `cacheable` 的第三种行为。
- 建议: 在 §5.2 末加一句规范式说明："`pma.cacheable` 仅在 `is_device_region=0` 时参与判定；device∧cacheable=1 是合法输入表配置，其结果恒为 `deviceIo`"，或在 §2.5 把 device 条目的 `cacheable` 定义为必须为 0 并加注入断言。

### F-11. §5.1 赋予 `memoryPbmtNc` "write-through" 属性，但全规范无任何机制消费它
- 严重度: Minor
- 类别: 7
- 位置: LSQv2_Block_Spec.md:483 / §5.1（并见 `:523`、`:103–114`）
- 证据: "`b001` | `memoryPbmtNc` | Memory | Non-cacheable (PBMT=NC, **write-through**) | RVWMO weak"；`:523` "Out of scope here: … NC write-combining (8 B window)…"。
- 问题: "write-through" 是编码表里唯一不属于 memoryType 实际消费者（`isCacheable`/`isMMIO`/`isDeviceRegion` 三个派生谓词 + ordering 列）的属性，§5.3 的传播链、§6 各流程与 out-of-scope 清单都不含任何 write-through 行为或归属者；它既不是被建模的性质，也没写"由 PL2/总线负责"，属无消费者的规范文本。
- 建议: 删除该括号或在 `:523` 的 out-of-scope 行显式改述为"write-through/write-back 语义由总线（TB responder / 未来 PL2）负责，本规范不建模"，使 memoryType 的可判定属性集与三个派生谓词一致。

### F-12. §5.3 的 RAR 行引用了不含该规则的小节
- 严重度: Editorial
- 类别: 4
- 位置: LSQv2_Block_Spec.md:519 / §5.3 slice 表 RAR 行
- 证据: "NC/device loads are exempt from release tracking (`released` preset — **LoadQueueRAR spec §1**)"；实际位于 `LSQv2_LoadQueueRAR_SubBlock_Spec.md:90`（§3.2 #2）与 `:29`（§0 I3 行），§1 是 Interfaces。
- 问题: 指向 RAR §1 的引用落在接口表上，读者按引用找不到"born released"规则，需自行再检索。
- 建议: 改引 `LoadQueueRAR §3.2 #2`（机制 home）+ `§0 I3`，与 §5 其他 slice 行的"小节精确到 item"写法一致。

### F-13. §5 末段是纯变更史，并在 §5 内第四次复述同一条 CG-1 结论
- 严重度: Minor
- 类别: 6, 8
- 位置: LSQv2_Block_Spec.md:521 / §5（其余三处见 `:476`、`:509`、`:515`）
- 证据: "**The probe-skip sentence this paragraph used to carry is STRUCK by CG-1 (see §5.3):** `¬isCacheable` ⇒ the L1 probe still fires (no probe-skip decision port exists); the C-8 NC-atomic-fault rule … is likewise untouched."
- 问题: §5 在同一条款上出现 4 处 "probe-skip STRUCK by CG-1"（标题、传播图、slice 行、本段），其中本段整段是"本段从前写了什么"的历史叙述，不含新规范信息；Template 规则 3(f)/checklist 12 明令 no change-history narrative，且这类四副本一旦 CG 口径变化只会被改一处。
- 建议: 删除 `:521` 段中与 probe-skip 重复的部分（保留其对 G-44 只改 ordering 的澄清即可），probe-skip 唯一来源留在 §5.3 传播图 + LoadUnit slice 行；§0 I3/I11 已有的复述改为纯指针。

### F-14. §6 的节位与 §0 的 Variant B 声明互斥，FSM 类行为在 Block 层无处安放
- 严重度: Major
- 类别: 8
- 位置: LSQv2_Block_Spec.md:527 / :531（声明见 `:30`）
- 证据: `:30` "The set follows Template Variant B **as-is, including its §6/§8 shape** (Variant B §6 Test Obligations / §8 Open Items — Template Appendix A item 8)"；`:531` "**this spec carries no §6 *Control FSM* section** — v2 has no queue-level FSM to tabulate"；实际本文 `:596 §7 Validation and Cutover Gate`、`:837 §9 CL Modeling Conventions`，而 Template Variant A 的 §5 才是 Major Data Flows、§6 是 Control FSM。
- 问题: Variant B（子块变体）按 Template Appendix A 6/8 是**丢弃** §5 Data Flows/§6 FSM 并把 §6/§8 用作 Test Obligations/Open Items；本文件把 §6 用于 End-to-end Flows、§7 用于 Cutover Gate，与自己的 §0 声明直接冲突。后果不只是编号：recovery FSM 的转移表/同拍仲裁被整体外包给父块 §2/§4.2（`:531`），而 `:13` 仍宣称 self-contained，Block 层不再有任何承载"状态—事件—转移—优先级"的表格槽位。
- 建议: 二选一并全文对齐：(a) 声明为 Variant A（Block spec），§5/§6 回到 Data Flows/Control FSM 的角色，memoryType 作为 §5 的子节或独立功能节；(b) 保留现结构，则在 §0 把 deviations 增补为"(d) Block §§4/5/6 承载 Sub-block Map/功能分类/Data Flows，模板 §4/§5/§6 的角色分别委派至…"，并把 `:30` 的 "as-is, including its §6/§8 shape" 删掉。FSM 转移表的唯一 home 需在 §0/§6 明确写成父块 §2/§4.2，否则 §6 的 delegation note 与 `:13` 的自包含声明互相消耗。

### F-15. §6.1 把 LRQ entry 的分配写在 s2，而机制 home 是 s0 的 `generation_alloc`
- 严重度: Major
- 类别: 10, 1
- 位置: LSQv2_Block_Spec.md:539 / §6.1 step 4（并见 `:458`、`:568`）
- 证据: "**s2:** the query bundle issues … RAR registration (rides the LRQ entry), RAW registration … **The cflow allocates ONE LRQ entry at generation** (scalar-uniform, I12)"；父块 §1.2b W6a："**LoadUnit/Vector-LDU coalesce stage (and the scalar **s0 accept**) → LRQ `generation_alloc` — the birth edge**"。
- 问题: "generation" 从未在 §6 定义为流水级；§6.1 把它放进 s2 条目内，读者只能读作"s2 分配"。但标量路径的 birth edge 在 s0 accept（因此 I12 的 LRQ-full 背压发生在 s0，不是在 s2 hold），§6.4 step 3 的向量路径也在 coalesce 生成点。周期归属不一致会让"LRQ-full stalls generation at the source"被实现成 s2 stall，从而与"stalled generator holds no LRQ entry"（I12 的无环论证前提）冲突。
- 建议: 在 §6.1 step 2 或 step 4 首句显式写 "scalar generation = s0 accept（LRQ §3.1 的 birth edge；vector = coalesce 生成拍）"，step 4 只保留"RAR/RAW 登记发生在 s2，登记所骑的 LRQ entry 已在 s0 出生"。周期与边的唯一来源为 LoadUnit §1.0/父块 W6a。

### F-16. §6.2 的 per-uop `mark_store_addr_ready` 未规定它挂在哪个 per-cflow `write_addr` 上
- 严重度: Major
- 类别: 3
- 位置: LSQv2_Block_Spec.md:546 / §6.2 step 2
- 证据: "…`mark_store_addr_ready(vsq_id)` (StoreSet …); **per-uop**, never per-cflow, and **it arrives at the `write_addr` edge**: it DETECTS address-readiness and wakes…"；同段与 `:41` 均规定 `write_addr` 是 **per-cflow** 调用（§20 M6，一 uop 的 run 长 `psLsElem` 拍）。
- 问题: 一个 per-uop 事件挂在一串 per-cflow 边上，文本没有给出仲裁：跨线标量 store（`psLsElem=2`）与最大向量 uop（16 次 call）究竟在第几次 call 触发、后续 call 如何抑制。§0 `PSQCredits` 行只为 `sta_nsLsElem`/`sta_done` 写了 "latched **on the first call**" 的规则，未覆盖本事件；StoreSet 的 `mdp_wakeup` 若被重复驱动，会违反 I5（multi-call forbidden）或重复唤醒 LFST。
- 建议: 在 `:546` 补一句与 §20 M6(a) 同形的规则："per-uop 的 `mark_store_addr_ready` 仅在该 uop 的**首个** `write_addr`（即分配起始 call，`sta_done` 置位那一拍）触发，其余 `psLsElem−1` 次不再触发"，并声明其唯一来源在 StoreUnit §3.2 的 effect set 或 §6.2；§4 row 12 不加副本。

### F-17. §6.2 与 StoreUnit 对跨线标量 store 两次 translate 的发射周期口径相反
- 严重度: Major
- 类别: 1, 10, 2
- 位置: LSQv2_Block_Spec.md:546 / §6.2 step 2
- 证据: §6.2 "**the two translates are CROSS-CYCLE, not one pass collecting both at s1** (and they pace at `FlowIssueRate` = 1 cflow/cycle/pipeline, §2.3)"；StoreUnit `:51` "a cross-line scalar store's two lines … become **two ordinary cflows in the same STA pass**"，StoreUnit §4 行 "Cross-line scalar pass: **both lines' `translate_req` (s0)** → its two one-slot `write_addr` calls"。
- 问题: §6.2 说两次 translate 跨拍发出、StoreUnit §4 说两条线的 request 都在 s0 发出（同 pass），二者对同一条码流给出互斥的发射时刻。另外 `FlowIssueRate`（`:238`）的定义域只是 **store-side Vector-STA pipeline 与 load-side Vector-LDU/coalesce pipeline**，用它来 pace 标量 STA 属于把向量节奏常数外推到未声明的路径；若标量每 lane 一拍发 2 个 request，§2.3 `DTLBPorts=7` 的 census（`storeAddrPorts=2` 只计 2 个 translate 边）也被突破。
- 建议: 把 `:546` 的括注改为"两 request 的发射由 §2.3 DTLBPorts census + 标量 lane 速率约束（**不引用 FlowIssueRate**）"，并在 §2.3 的 DTLBPorts 推导里显式处理"一条标量 lane 一拍可提出 2 个 request"的取舍；与 StoreUnit §1.0/§4 统一为同一句话（同 pass 提出、跨拍返回，或跨拍提出），唯一来源定为 StoreUnit §1.0，`§6.2` 只引用。

### F-18. §6.2 的 `fence.i` 副作用在 §2/§3 没有任何端口或输出登记
- 严重度: Major
- 类别: 4, 9
- 位置: LSQv2_Block_Spec.md:548 / §6.2 step 4（并见 `:550`）
- 证据: "RETIRE fires PSQ `set_can_wb` (I4 — its only setter), advances the VSQ **retire pointer** and **feeds `stores_to_wb`/fence.i**."
- 问题: 全文（`LSQv2_Block_Spec.md` 本文件）中 `fence.i` 只出现这一次，§3.1 端口 census、§3.6 free-internal 接口、§3.4/§3.2 都无 fence.i 的发起端口、payload、消费者或同拍规则，§6 的其他流程也不提；`stores_to_wb` 的拼写也与 §3.1 的 `bc_iew_has_stores_to_wb` / `has_stores_to_wb`（`:321–322`、`:425`）不一致。流程声明了一个 Block 边界外的架构副作用，却无接口承接，违反 `:13` 的自包含声明。
- 建议: 要么把 fence.i 的触发登记进 §3.1/§3.6（明确是 LSQ 直接发、还是经父块 `has_stores_to_wb` 由 IEW/Commit 发）并在 §6.5/§6.2 同一处引用，要么把 `:548` 的 "/fence.i" 删除、留指针给实际 owner。`stores_to_wb` 统一为 §3.1 census 中的拼写。

### F-19. §6.2 step 6 / §6.4a step 5 把 dealloc 推进写成"TWO TRIGGERS"，机制 home 是三（含 marked 异步 free）
- 严重度: Major
- 类别: 6, 5
- 位置: LSQv2_Block_Spec.md:550 / :578（并见 `:588`）
- 证据: `:550` "**The advance takes TWO TRIGGERS (ADR §20 M3):** (a) `uop_drained` … (b) the RETIRE edge for an entry with **no cflow link list** (a zero-cflow placeholder — FENCE, aq-load anchor)"；`:578` "**The advance takes the two ADR §20 M3 triggers**"；VSQ `:108` "**TWO triggers, ADR §20 M3, plus §20 G-42's THIRD LANDING** … the cancel-MARKED entry's ASYNCHRONOUS physical free — **without it `state_dealloc_ptr` wedges behind a marked hole**"。
- 问题: Block 层两处复述漏掉第三条 landing，而 §6.6 又规定 marked entry 异步 free 且 enqueue 指针不回滚；只按 §6 的两句实现，marked-not-yet-freed 槽位永远无法越过 `state_dealloc_ptr`，§6.6 所称"capacity backpressure"会变成永久死状态。此外 `:550` 对 trigger (b) 的类列举只写 placeholder，未含 `:578` 依赖的 zero-participation store（VSQ §3.2 #1a (b) 已明列为第二成员）。
- 建议: 两处改为"TWO triggers + §20 G-42 的 third landing"，或（更符合委派原则）删除 §6 的枚举、只保留 "触发/落地点集合与每拍上界见 VSQ §3.2 #1a（唯一来源）"；`:550` 的 (b) 类列举补上 zero-participation store，或直接省去列举。

### F-20. §6.3 的原子异常分支留白：SC fail 的后果与 misaligned AMO 的 store half 均未闭合
- 严重度: Minor
- 类别: 3, 4
- 位置: LSQv2_Block_Spec.md:562 / §6.3
- 证据: "SC verdict = `valid ∧ same-line ∧ LR-older` (C-6); `sc_eval` is armed-intent, polled under `sc_rec.valid ∧ addrValid` (C-7) … a misaligned AMO/SC raises `addr_misaligned` (C-9 — no fragment split, no second translate)"。
- 问题: 流程给出 SC 判决式却不说 fail 时 SQ half 的结局——是否仍走 §6.2 step 4 的 retire gate、是否照常 `dcache_store_pa_req` drain（`sc_failed` 只出现在 §0 `allValid` 行与 PSQ §3.5 的 drain 资格式里，§6 完全未提）；misaligned AMO 只说"raises"，未写 store half 是否同 C-8 那样取 `write_addr(has_exception=True)` + no-op drain（§5.3 的 C-8 行仅覆盖 `¬isCacheable`）。`addr_misaligned` 这一 fault 名也未在 §2/§3 或 `FaultInfo` 登记处出现。
- 建议: §6.3 增两条分支句：SC-fail ⇒ SQ half 不写数据、以 `sc_failed` 走 no-op drain 且照常 retire（指针指向 PSQ §3.5）；misaligned AMO/SC ⇒ 与 C-8 同形的 load-half fault + store-half `write_addr(has_exception=True)` + no-op drain；并把 `addr_misaligned` 挂到 `FaultInfo`  descriptor 登记处（§3.1 frozens 的 ADR 0039 行）。

### F-21. §6.4 把 C_SO/C_ST 也写成 `is_not_before(frontier, block_ref)`，与 I17/§3.6 的分配冲突
- 严重度: Major
- 类别: 1, 2
- 位置: LSQv2_Block_Spec.md:568 / §6.4 step 3
- 证据: "MDP/ordering gates are per-uop (`ss_dep`/C_MA with `block_ref` = the predicted VSQ id … and compared as `is_not_before(frontier, block_ref)` … in VSQ-id space; **C_SO; C_ST**)"；对照 `:88` I17 "`C_ST` (and the AMO-DRAIN gate that rides it) waits on **`drain`** (`is_not_before(drain, sq_snap)`)"、`:88`/`:424` "`C_SO` … a strictly-ordered load completes only when it **IS the head** (`rob_head`)"。
- 问题: 该句把三种 gate 折叠进一个"`(frontier, block_ref)`"模板，而 C_ST 的第二操作数按 §0/§3.6/I17 是 `sq_snap`、C_SO 根本不是 frontier 比较而是 `rob_head` 相等。按 §6.4 实现会让 aq/AMO 的 drain 等待去比 `block_ref`（StoreSet 预测的 store），等待条件被换成与自身 `sq_snap` 无关的项，AMO-DRAIN 的无死锁论证（§6.3）随之失效。
- 建议: 删去 "C_SO; C_ST" 的折叠写法，改为逐条引用 I17/§3.6 的 per-frontier consumer 表（C_MA→st_addr_ready(block_ref)、C_ST→drain(sq_snap)、C_SMF→drain∨visibility(block_ref)、C_RAW→visibility(sq_snap)、C_FF→data_ready(block_ref)、C_SO→rob_head 相等）。比较式的唯一来源为 §0 I17/§3.6，§6 不再自造式子。

### F-22. §6.4 step 4 的 MergeBuffer 仲裁 tie-break 与 §3.5(a) #3 已漂移
- 严重度: Minor
- 类别: 6
- 位置: LSQv2_Block_Spec.md:569 / §6.4 step 4
- 证据: "**re-arbitrates next cycle under the existing arbitration key — oldest `(rob_idx, entry_id)` first, ascending `entry_id` for siblings**"；`:383` §3.5(a) #3 "…the MergeBuffer's completion arbitration (oldest-`rob_idx`-first, **tie-broken by ascending `uopIdx`**)"；MB `:99` 取 `entry_id` 式并反过来声称它等于 §3.5(a) #3。
- 问题: 同一条仲裁键在两处以不同字段表述（`entry_id` vs `uop_idx`）。二者仅在"同指令 sibling 的 `entry_id` 随 `uop_idx` 单调分配"这一未写成规范的性质下等价；一旦 dispatch 顺序或 sibling 分配前提变化（§6.6 的 forward-only 分配、`lq_snap`/`vsq_snap` 范围），两式给出不同优先次序。
- 建议: 由 §3.5(a) #3 与 MB §3.2 #6 协商出唯一形式（推荐 `uop_id` 的显式 `(entry_id, uop_idx)` 有序对，并写明单调分配前提为规范性），另两处改为指针；§6.4 不重复键定义。

### F-23. §6.4/§6.6 使用 "cause=killed"，但该值不在 LRQ 锁定的 cause 集合内
- 严重度: Major
- 类别: 2, 3
- 位置: LSQv2_Block_Spec.md:570 / :588（并见 `:118`）
- 证据: `:570` "in-flight cflows die via the redirect kill filter (**LRQ freed with cause=killed**)"；`:588` 同句重复；`:118` 的 mnemonics 表 "The cause set is locked (3 bits, one per LRQ entry; `C_DM`/`C_DR`/`C_BC`/**`C_NK`**/`C_WF`/`C_MF` **do not exist in v2**)"；LRQ §0 "`C_FF=0 … C_RAW=7`（3 bits）"。
- 问题: 被废止的 `C_NK` 正是 kill/nuke 语义的位置，而 §6 两处把 "cause=killed" 当作 LRQ 的 cause 写出；8 个编码中无此值，§4 row 8 也称 cause 集由本块拥有。实现者要么新造第 9 个 cause（破坏 3-bit 锁定与 §2.6 的约束），要么发现该字段只是自由文本，"freed with cause=killed" 成为不可执行的描述。
- 建议: 把 §6 两处改为不涉 cause 的表述（"marked 后随 §3.5 的 free 规则释放，不占用 cause 编码；cause 仅描述未完成 pass 的等待原因"），并在 LRQ §2 的 entry 字段行确认 killed 是否为独立 `killed` 标志位；cause 集合的唯一来源保持在 LRQ §0/§3.2。

### F-24. §6.4a step 1 同时规定 park 前取 credit 与 park 后取 credit
- 严重度: Major
- 类别: 1, 3
- 位置: LSQv2_Block_Spec.md:574 / §6.4a step 1
- 证据: "ONE VSQ entry (in order) + **`nsLsElem` PSQCredits taken at the admission edge** (I1: `VSQ-free ∧ (NSQ-empty ∨ avail − its_takes ≥ head.nsLsElem) ∧ (avail ≥ nsLsElem ∨ NSQ-slot-free)` …) …；on credit shortfall the uop's STA/STD halves park in the NSQ (vector-only) … **(a parked uop takes its credits at that promotion edge, not at dispatch — LSQParentCL §3.6 rule 2)**"。
- 问题: 同一个步骤既说"在 admission 边取 `nsLsElem`"，又说"park 的 uop 在 promotion 边才取"，而第二个合取 `(avail ≥ nsLsElem ∨ NSQ-slot-free)` 正是允许"credit 不足但有 NSQ 空位"入队的通道——即被 admission 的 uop 不一定取 credit。文本没给出判别式（取 credit 的条件 = 未 park？），也没说 park 情况下 `its_takes` 是否为 0（head-priority 项的减数），信用守恒断言（§2.6/I1 的 TB 义务）无法唯一求值。
- 建议: 在 `:574` 首句限定 "`nsLsElem` 仅在**不 park** 的 admission 边扣减；park 者 `its_takes=0` 且于 promotion 边经 `reserve_credits` 扣减（父块 §3.6 rule 2）"；§0 I1 与父块 §3.1 #2 的合取式补同一限定，或把 I1 作为唯一来源、§6.4a 只引用（当前 §6.4a 与 I1 已各写一份完整合取，属重复文本）。

### F-25. §6.4a step 5 断言 zero-participation store 的 `sta_done` 成立，与 §0 直接矛盾
- 严重度: Blocker
- 类别: 1
- 位置: LSQv2_Block_Spec.md:578 / §6.4a step 5
- 证据: "a **ZERO-PARTICIPATION STORE** (`vl = 0` / `vstart ≥ vl` …) satisfies this gate **VACUOUSLY**: `executed` comes from StoreUnit §3.1a's `set_executed`, **and `sta_done` ∧ residency ∧ check-complete hold** because `retire_ready` excludes it…"；对照 `:53` "`vl = 0` / `vstart ≥ vl`: **no `write_addr`, so `sta_done` never sets**"，`:55` "**Never implement that by granting a placeholder `sta_done`**"。
- 问题: 该句把三个合取都判为"成立"，其中 `sta_done` 依 §0/§5.3/§6.2 永不为真；真正让该 store 通过的是候选集排除（settled `psLsElem=0`）与 `drained` 的 G-12 carve-out。按字面实现者最自然的补救是"在 coalesce 边置 `sta_done`"，而这正是 §0 明令禁止、会同时污染 `st_addr_ready`/`data_ready` 的 `sta_done` 合取（使未翻译 store 被放行）的错误构造。
- 建议: 删除 "`sta_done` ∧ residency ∧ check-complete hold"，改写为 "该 store **不是 `retire_ready` 的候选**（settled `psLsElem=0`），pointer 越过它；`executed` 由 StoreUnit §3.1a 的 coalesce 边给出；其 free 走 §3.2 #1a trigger (b)"，并显式加一句 "`sta_done` 对其恒为 0，不得为其置位"。合取真值的唯一来源保留 §0/§2.6 的 M1 条目。

### F-26. §6.5 的 aq-load placeholder 没有登记 VSQ entry 的分配边
- 严重度: Major
- 类别: 4, 5
- 位置: LSQv2_Block_Spec.md:584 / §6.5（并见 `:545`）
- 证据: "`FENCE and aq-load anchors occupy ONLY a VSQ entry … A placeholder VSQ entry carries the anchor's `rob_idx` (an **aq-load anchor SHARES the load's rob_idx** — C-12; this is what makes `nonSpecInstReady` routing work)"；对照 `:536` 标量 load 只走 `insert_load … → lq_idx`、`:545` 只有 `insert_store` 产生 VSQ entry、`:556` AMO 明确 "dispatch allocates the **SQ half first** (§3.6 Q-5′ pair transport)"。
- 问题: aq **load** 没有 `insert_store` 调用、`insert_load` 只返回 `lq_idx`，因此"该占位 VSQ entry 由哪条边、在什么拍、返回什么 id、由谁的 `vsq_snap` 计入"在 §3/§5/§6 全部空白（AMO 有 Q-5′ pair transport 可借，普通 aq-load 无）。这使 `nonSpecInstReady` 路由、VSQ 的 `vsq_free`/`VSQIdW` 年龄空间以及 §6.2 step 6 的 trigger (b) 都建立在一个无生产者的 entry 上。
- 建议: 在 §6.5 增一句生产规则并登记到 §3.1/§3.6（例如 "`insert_load` 检测到 `is_acquire` 时同拍额外保留一个 VSQ 槽（无 credit），其 `vsq_id` 记入该 load 的 pending 表；`rob_idx` 复用 load 的"），并说明该槽是否计入 dispatch bundle 的 `StoreInsertPorts` 与 `vsq_snap`；唯一来源应为 §3.1 `insert_load` 行 + 父块 §3.1。

### F-27. §6.5 的 barrier hold 与 §0 `drained` 的 zero-cflow carve-out 相互抵消
- 严重度: Major
- 类别: 1, 5
- 位置: LSQv2_Block_Spec.md:584 / §6.5 companions (2)+(3)
- 证据: "(2) the addr-ready frontier holds at `barrier ∧ ¬processed` **and the visibility frontier carries the same clause** … because a zero-store-byte placeholder would otherwise be passed vacuously by **each** of them (BLK-06; §0's VSQ-id-frontiers row carries the canonical form)"；对照 `:53` `drained` = "`sta_done ∧ (link list empty ∧ ORB-empty)`，carved out for a **zero-cflow placeholder**" 与 `:54` `visibility` = "oldest VSQ entry not (…)**and not drained** …plus the barrier clause"。
- 问题: 依 §0 公式，FENCE 的 settled `psLsElem=0` 使其读作 `drained` 为真 → `visibility` 的 `¬drained` escape **在 `barrier_processed` 之前**就把它放行；§6.5 companion (3) 想表达的"处理前保持 hold"因此无法由所引用的 canonical form 达成。两处对"placeholder 被放行需要 processed"与"carve-out 无 processed 门"给出互斥条件，直接影响 fence 之后 younger load 的 RAW 登记/释放时机。
- 建议: 统一为一条带条件的 carve-out：`drained` 的 placeholder 例外仅在 `barrier_processed` 时成立（`psLsElem=0 ∧ barrier_processed`），并把该式写在 §0 的 `drained`/`visibility` 行（唯一来源），§6.5 companion (2)+(3) 改为引用而不重述；同时检查 I18 的同一 carve-out 句是否一致。

### F-28. §6.6 的 instruction-granular 边界与 §6.4/§6.4a 的 uop-granular 取消并存
- 严重度: Major
- 类别: 1, 9
- 位置: LSQv2_Block_Spec.md:586–588 / :570 / :578
- 证据: `:586` 标题 "**Squash / redirect (instruction-granular — the boundary is a ROB slot, ADR §20 G-38)**"，`:588` "~~the architectural pair `(rob_idx, uop_idx)`, one boundary key~~ … **No squash source emits a `uop_idx`** … "what is gone is the **mid-instruction boundary**"；而 `:570` "**Redirect before completion ⇒ uop-granular cancel**"、`:578` "**Squash is uop-granular.**"（另 §0 `:70`、row 5/row 8 亦用 "uop-granular"，VLQ §3.4 / LRQ §3.5 标题同名）。
- 问题: "uop-granular" 在本文同时承担两个含义——取消单位是整条 uop entry（§6.6 仍成立）与边界可落在指令中间（§6.6 明确废止）。§6.4/§6.4a 的裸句按字面允许"只 squash 某指令的一个 uop、保留 sibling"，这与 §6.6 的 `vsq_snap`/`lq_snap` 范围语义不可同时实现。
- 建议: §6.4/§6.4a 两处改为"取消以 **uop entry 为单位**，边界为 **ROB slot**（见 §6.6/VSQ §3.3）"，并在 §0 的 Range/I1 行同步替换 "squash is uop-granular" 的表述；fan-out 粒度的唯一来源为 §6.6（其自身声明），子块标题中的 "uop-granular" 应视为取消单位而非边界。

### F-29. §6.6 把 LRQ 与 RAR/RAW 并列为按 `rob_idx` 范围释放，与 LRQ 的 `lq_snap` 机制冲突
- 严重度: Major
- 类别: 1, 2
- 位置: LSQv2_Block_Spec.md:588 / §6.6
- 证据: "**RAR/RAW/LRQ free the matching entries by boundary-instruction range membership on `rob_idx`**"；对照 LRQ §1.1 `squash_cancel(tid, **lq_snap**, include_inst)`、§3.5 "free entries whose `uop.lq_idx` lies in the flushed range … compared at `LQIdW`"，父块 §3.2 order 5 同述，而 order 4 只把 RAR/RAW 挂在 rob_idx 上。
- 问题: §6.6 用一句话把三个子块的释放键归为 `rob_idx`，但 LRQ 的机制 home 明确用 `lq_idx`/`LQIdW` 范围（且 §6.6 自己在前文说 VLQ 走 `lq_snap` 自有键空间）。照 §6.6 实现需要给 LRQ entry 增加按 rob_idx 判范围的路径（entry 虽携带 `uop.rob_idx`，但其 `squash_cancel` payload 根本没有 `boundary_rob_idx`），两条规则不可同时满足。
- 建议: 拆成两句：RAR/RAW 按 rob_idx 的指令范围（父块 order 4）；VLQ/LRQ 按 `lq_snap` 的 `LQIdW` 范围（order 1/5 + LRQ §3.5）。per-queue 键空间的唯一来源为 §6.6 的行表（应逐行给键）与父块 §3.2，不得再合并表述。

### F-30. §6.6 宣告"无 dispatch admission gate"，与其引用的父块 §4.2/VSQ §3.3 相反
- 严重度: Blocker
- 类别: 1, 5
- 位置: LSQv2_Block_Spec.md:588 / §6.6
- 证据: `:588` "**There is no done-gate and no dispatch admission gate:** eventual physical free is §7's liveness obligation" 且把 "dispatch stalls via insert `rdy()` during the window" 整体划掉，并注明 "(§20 G-42 — **parent §4.2**)"；父块 `:251` "**During that (single) recovering window: inserts NACK (`rdy()` false)**, execute/commit calls are buffered…"，VSQ `:153` "**No dispatch may be in flight while it runs: recovery NACKs admission (§3.1 #1) for its duration**, which is what makes the window a closed set"。
- 问题: §6.6 一边取消 insert NACK、一边引用声称存在 insert NACK 的同一个小节为 authority，且 VSQ 把该 NACK 作为其一拍闭区间 mark-walk 的前置条件；按 §6.6 实现，marked 窗口在 walk 期间会被新 dispatch 移动，VSQ 的有界性与"enqueue 指针不回滚 + marked-not-yet-freed 是 backpressure"三者的推导同时失效（同拍 squash-vs-dispatch 无任何仲裁规则）。
- 建议: 先裁定一拍 recovering 窗口的 admission 语义（NACK 或 forward-only 不 NACK），再单点落文：建议唯一来源为父块 §4.2（窗口的 admission 与 W-row 缓冲）+ VSQ §3.3（闭区间前提），§6.6 只保留 fan-out 契约并显式引用该裁决；若裁定为"不 NACK"，必须为 §6.6/VSQ §3.3 补上窗口在 walk 期间被延长时的闭合规则（例如按 `state_enq_ptr` 快照定界）。

### F-31. §6.6 声称 `vsq_snap`/`lq_snap` 已"recorded in §2"，§2/§3 实际无登记行
- 严重度: Minor
- 类别: 4
- 位置: LSQv2_Block_Spec.md:586–588 / §6.6
- 证据: "the **ROB entry stores** the dispatch-time frontiers `vsq_snap` … and `lq_snap` … and the squash emission carries them alongside `ic_squash_rob_idx` (Commit §2/§3; **the fields are ROB-owned, recorded in §2 as a cross-reference, not an LSQv2 constant**)"；而 `:50` 只说 "sq_snap ≡ vsq_snap … spelled sq_snap in Block §2"，§2 宽度/容量表内**无 `lq_snap` 行**，§3.1 的 `ic_squash` census 仍是 `(squashed_num, tid, boundary_pos)`（父块 order 1 让 `lq_snap` 复用 `boundary_pos` 参数）。
- 问题: 读者按 §6.6 去 §2 找不到该交叉引用；两个 frontier 的进入路径（是否新增端口/复用 boundary_pos）在 Block 层端口 census 中不可见，`ic_include_squash_inst` 同样只在 §2.6 括注出现。§6.6 自称"the fan-out contract"却把契约的输入形态留给子块。
- 建议: 在 §2 增一行 `vsq_snap`/`lq_snap`（ROB-owned、宽度引用 `VSQIdW`/`LQIdW`、进入路径指向 §3.1 的 `ic_squash` 行），并在 §3.1 的 `ic_squash` 行显式写出 "该冻结签名的 `boundary_pos` 在 v2 复用为 `lq_snap`，`vsq_snap` 经 Commit emission 的具名实参进入"。唯一来源：§2（字段）+ §3.1（transport）。

### F-32. §6.6 的 credit 归还口号与 §2.6 的四个 mutator 不一致
- 严重度: Minor
- 类别: 1, 6
- 位置: LSQv2_Block_Spec.md:588 / §6.6
- 证据: "Each child **frees at its own pace**, and **credits return with the frees, never with the mark**（§0 `PSQCredits`：a credit exists iff a slot is free …）"；对照 `:266` 的四 mutator（admission −`nsLsElem`、**STA release `+nsLsElem−psLsElem`**、drain +1/entry、cancel +（含 **not-yet-STA'd 者一次返还全额 `nsLsElem`** 与 `psLsElem_latched − k` 分支））以及 `:588` 末句 "a §20 G-16-held entry delays only its own slot **and its credits** (LRQ §3.5)"。
- 问题: "credits return with the frees" 无法覆盖 STA 超额释放与 pre-STA cancel 两条既成事实（都不伴随 slot free）；作为守恒断言（§0 I1 的 TB 义务）会给出错误的期望时序。末句更把 load 侧的 LRQ entry 说成持有 credit，而 §0 `nsLsElem` 行规定 "a load uop reserves **no** PSQ credit"，G-16 的 hold 只延后 LRQ 槽与 `lq_idx`。
- 建议: 改为"credits 的归还只与 §2.6 的四个 mutator 事件绑定，绝不与 mark 绑定；STA 释放、cancel 返还、drain 返还三类各自的事件点见 §2.6"，并把末句 "and its credits" 删除或改为 "and its `lq_idx`（§20 G-48 的生命周期 hold）"。

### F-33. §6.7 的 store 侧 epoch 电平比较与 §3.6 的裁定文字相反
- 严重度: Major
- 类别: 1, 2
- 位置: LSQv2_Block_Spec.md:592 / §6.7
- 证据: `:592` "the store side already re-arms on the mark alone and **reads the same per-tid counter (its s1 check compares against the current level, StoreUnit §3.2)**, which is the proof that the mark suffices"；`:428` §3.6 G-7 (ii) "**the store side latches no `stale_epoch` and makes no level comparison** … the PSQ carries no `stale_epoch` state of its own"；StoreUnit `:141` "**the `epoch` check compares the response's stamp against the CURRENT published `state_tlb_walk_epoch[tid]` level**"。
- 问题: §6.7 与 StoreUnit 一致（s1 消费门是电平比较），§3.6 的裁定句却把它否认为"no level comparison"。若按 §3.6 删掉 StoreUnit 的电平比较，pre-invalidation 的 `translate_result` 会被当作 fresh 消费（§20 G-30 已说明这正是被废弃的旧缺陷）；反之若按 §3.6 实现 PSQ，则与 §6.7 的"证明 mark 足够"的论证不自洽。
- 建议: 把 §3.6 的短语收窄为"store 侧**不 latch** `stale_epoch`、不以电平差作为 **wake 条件**"，并显式允许"消费门用当前电平过滤 stale response"（唯一来源：§20 G-10/G-30 的 home 在 §3.6 + StoreUnit §3.2/§3.8）；§6.7 保留事实陈述并删除"which is the proof that the mark suffices"这类只服务于历史论证的措辞。

### F-34. §6.7 括号层级与 strike 混排使该句不可判定
- 严重度: Editorial
- 类别: 3
- 位置: LSQv2_Block_Spec.md:592 / §6.7
- 证据: "**Why the level may not be a trigger …:** ~~it advances only at a walk-drain event …~~; the TLBI router increments … (the walk-drain form compared it at E against E and accepted it as fresh — §20 G-30's defect); **the store side … its s1 check compares against the current level, StoreUnit §3.2) … which is the proof that the mark suffices)**; stale-clear = the fresh result."
- 问题: 一段内括号不成对、strike 区间被塞进 live 括注中，读者无法判定 "the proof that the mark suffices" 究竟是对现规则还是对被划掉规则的说明；Template B.3 的 supersession 写法（保留 strike，但句子须仍可读）在此失效。
- 建议: 将该段拆为三条独立 bullet（电平为何不作 trigger / latch 为 post-mark / store 侧只按 mark 重发），并把历史论证移入 §8 的 v1 Delta 行，正文只留现行规则。

### F-35. §5/§6 大量裸 `§13…§20` 引用与本文 §1–§9 号同形，与自包含声明冲突
- 严重度: Minor
- 类别: 4, 9
- 位置: LSQv2_Block_Spec.md:457 / :461 / :470 / :503 / :531 / :545 / :575 / :584（§4–§6 内共约 40 处）
- 证据: "`(§13 R5 — subsumes addr-ready)`"、"the row-6b completion gate is STRUCK — **§13 R5**"、"**ADR §17**: 'the 15 … files are deferred'"、"matches **XS §10.4**"、"`(ADR 0043 §12 R2)`"、"**§16 `g-15`**"、"RULED by **§19**"。
- 问题: 同一 `§N` 记法在本文既指本文件小节（§3.6、§5.3、§6.2），又指 ADR 0043 的小节（§13–§20，本文件无对应标题，最大为 §9），还指 XS 行为源（XS §10.2/§10.4）。文内无任何"裸 §N = ADR 0043"的记法约定，而 `:13` 宣称 self-contained、Template checklist 11 要求 cross-reference 用精确 § 号。
- 建议: 在 §0 或 §9 增加一条记法约定（"裸 `§n` 且 n>9 ⇒ ADR 0043 第 n 节；`XS §` ⇒ xiangshan-lsq-spec"），或全文一律写 `ADR 0043 §13 R5`；§4–§6 内所有 bare 引用随之规范化，避免与本地 §5/§6 号混淆。
