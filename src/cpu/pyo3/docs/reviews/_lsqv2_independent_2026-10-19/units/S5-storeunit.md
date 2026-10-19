## 覆盖范围与总体评价

范围：`LSQv2_StoreUnit_SubBlock_Spec.md` 全文逐行（L1–L324，含 323 行正文与末尾无换行的 L324）；对照 `_TEMPLATE_CL_Block_Spec.md` Appendix A/B/C；点状核对 parent（§1.2b W2/W4/W4a/W4b/W13/W16/W18/W19/W19b/W24）、PSQ §1.1/§2/§3.0/§3.2/§3.6、VSQ §1.1/§1.2/§2、VectorLSQ §1.3/§3.3、StoreSetCL §1/§2/§3、DTLBProbeCL §1.1/§1.6/§3.1、ADR 0043（§12 R1–R4、§14 G-1/G-13、§15 R2/R4、§16/§17、§20 M4/M5/M6/G-1/G-11/G-12/G-16/G-19/G-20/G-21/G-31/G-32/G-38/G-42）、ADR 0027、ADR 0018。

总体：STA/STD 解耦的**接口面**（端口、payload、V2-F2 端点、[g-*] 归署）写得极尽详尽，但**数据通路内部**几乎不闭合：向量 STA 拿不到它必须传给 `write_addr`/`translate_req` 的 `vsq_id`，AMO 的 `amo_op`/`size` 无任何载体，向量 cflow 的 translate 发射规则整体缺失——这三项按文本实现即不可构造（F-01 的 `entry_id` 无来源按主规范裁定口径降为 Major：实现可行但实现者必须自行补齐 entry_id 的来源，或改用 PSQ 的 `vsq_id` 形态）；F-39 属同一节（§2）的同类缺陷，记 Minor。另一侧，同一裁决（cross-line 两 cflow / `is_frag1` 线索引 / 每-cflow 一次 `write_addr`）在文内被重述 5–13 次，且 §8 的 tombstone 已与被修订的 §3.2 #5 漂移。重复叙述与 ADR 史料的体量已超过规范本身；§8 "Open Items" 实际无任何 open item。共 39 条：Blocker 3 / Major 18 / Minor 14 / Editorial 4。

### F-01. STD/VStd 的 `write_data(entry_id,…)` 在本块无任何 entry_id 来源
- 严重度: Major
- 类别: 5
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:75 / §1.2、:158 / §3.3 #1、:169 / §3.4 #2a、:180 / §3.5 #2、:97-105 / §2
- 证据: L75 `PSQ write_data … (tid, entry_id, byte_lanes, data) — per-cflow`；L158 `scalar accept (execute_store_data, squashed=False): … call PSQ write_data(tid, entry_id, byte_lanes, data, …)`；L70 `The returned entry ids are the links the PSQ keeps; this block does NOT key sc_rec/amo_rec on them`
- 问题: §2 的字段表里没有任何保存本 uop cflow `entry_id` 的状态（`sta[]` 是流水闩、`std[p]` 未列字段、`vstd[u]` 只有 `{uop_id, vs_value, delivered}`），而 §1.3 又声明"所有 store 侧结构只经 §1.2 的调用到达"。于是标量 STD、SC 决议写、AMO RMW 写、向量 per-cflow 路由循环四个写点都要传一个本块无从获得的 `entry_id`（cflow 链在 VSQ `link_head` + PSQ `link_next` 上，本块既不持有也不被允许读）。
- 建议: 二选一并只留一处规范：(a) 在 §2 增加 `cfows[vsq_id] = [entry_id…]`（并说明其由 §3.2 #1a 的返回值填充、在 §3.9 kill/回收时清空）；(b) 把 STD 侧全部改写为 callee 的 `vsq_id` 形态（PSQ §1.1 的 early form `(tid, vsq_id, …)` 已存在），由 PSQ 走链。禁止把判别留给实现者。（严重度口径：文本已足以指导实现者自行补齐 entry_id 来源或改用 `vsq_id` 形态，属"可实现但需猜测"，故记 Major 而非 Blocker。）

### F-02. 向量 STA 路径的 `vsq_id` 没有来源，且 §1.3 明文禁止唯一能提供它的读边
- 严重度: Blocker
- 类别: 5
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:56 / §1.1 `execute_vec_store`、:89 / §1.3、:142 / §3.2 #1a
- 证据: L56 payload 为 `(tid, rob_idx, uop_idx, base_vaddr, …, cluster_id, iq_local_id)` — 无 `vsq_id`；L89 `Own reservation registers …; the committed redirect register; nothing else — all store-side structures are reached through the §1.2 calls`
- 问题: §3.2 #1a 的 `write_addr(tid, vsq_id, …)`、§1.2 的 `translate_req`（`idx` = VSQ id）、`mark_store_addr_ready(vsq_id)`、`alloc_tlb_txn(tid, vsq_id, …)` 全都要求向量路径先知道 `vsq_id`，但该端口只带 `(rob_idx, uop_idx)`。VSQ §1.2 确实声明了 `vsq_id_of(rob_idx, uop_idx)` 的读消费者含 StoreUnit，而本文 §1.3 又禁止任何组合读——两半互相抵消，向量 STA 不可实现。
- 建议: 明确唯一来源：要么在 `execute_vec_store` 上补 `vsq_id`（与标量孪生端口对称，走 W2），要么在 §1.3 显式列入 `vsq_id_of(rob_idx, uop_idx)` 读边并把"nothing else"改为白名单。同处一并说明标量 `sc_eval(tid, rob_idx)` 的 arm 如何用本块状态定位 `sc_rec`。

### F-03. 向量 cflow 的 `translate_req` 发射数量、时刻与预算完全未定义
- 严重度: Blocker
- 类别: 3
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:38 / §1.0、:120 / §3.1 #3、:125 / §3.1a、:192 / §3.6 settled note、:218 / §4
- 证据: L38 `STA s1 | translate_result (3-way…)`（单数）；L125 `Then at s1 (hit): one PSQ write_addr call per cflow … psLsElem calls in all`；L192 `the census charges one translate per pass = one per line`
- 问题: 文内只为标量 cross-line 规定了"一次 pass 发两条 translate、跨周期收结果"；向量 uop 的 cflow 集可跨多条 line/页（§3.2 #5 明确承认"a per-cflow outcome, since the cflow set can hit several pages"），但没有任何一处说明向量 pass 发几条 `translate_req`、由哪个 stage 发、`psLsElem` 条 translate 与 §4 的"s0→s1 = 1 cycle"及 `DTLBPorts = 7` 预算如何共存。按 §1.0/§4 实现等于假设并行多条 translate，违反 I5 与 census；按 §3.1a 的"at s1 (hit)"实现则没有第二、第 N 个 translate。
- 建议: 在 §1.0 与 §3.1 #3 各补一行受控表述：向量 uop 在其 STA run 内每周期发 1 条 `translate_req`（共 = 本 uop 的 distinct-line 数），s1 为逐 cflow 到达的结果状态机，并把它计入 DTLBPorts census；`§3.1a` 的"at s1"改述为"at each cflow's own s1"。规则唯一 home 建议落在 §3.1a + §4。

### F-04. `amo_rec` 的 `amo_op` 与 `size` 无任何载体，RMW 无法计算
- 严重度: Blocker
- 类别: 4
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:104 / §2、:160 / §3.3 #3、:57 / §1.1 `execute_store_data`、:59 / §1.1 `amo_old_value`
- 证据: L104 `STD accept writes {rs2, amo_op, size, old, fired}`；L160 `this block computes new = f(old, rs2)`；L57 scalar STD payload = `(tid, vsq_id, data, squashed=False)`
- 问题: `amo_op` 只在本文 L104/L160 出现，全 store 路径（本文、parent W2/W18/W18b、PSQ、VSQ）无任何端口、标志或 Q-5′ 字段承载它；`size` 在 STD accept 时刻同样无源（唯一携带 `size` 的是随后到达的 `amo_old_value`）。因此 `f(old, rs2)` 与 RMW 的字节宽/对齐判定都缺操作数，AMO 包不闭合。
- 建议: 明确 `amo_op`/`size` 的载体（STA flags 或 Q-5′ pending 表的一条读出边），并在 §3.3 #3 写出"`amo_rec` 的这两项在哪个事件写入"；若裁定 `amo_op` 属 LoadUnit/FU 侧计算，则应改写 §3.3 #3 为"本块只搬运 old/new，不计算 f"，并删掉 `amo_op` 字段。

### F-05. STD accept 无法判定自己属于哪条臂（`is_atomic`/`is_sc` 只存在于 STA payload）
- 严重度: Major
- 类别: 1
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:55 / §1.1、:57 / §1.1、:160 / §3.3 #3、:161 / §3.3 #4、:17 / §0
- 证据: L55 flags `{is_sc, is_atomic, is_release, is_cbo, cbo_class, barrier}` 全在 `execute_store_addr`；L160 `AMO (is_atomic) — STD accept writes amo_rec … and calls NO PSQ write_data`；L17 `The halves arrive order-independently`
- 问题: 同一条 STD accept 要分普通 `write_data` / AMO 只闩不写 / SC 首写不带 `dataValid` 三臂，而判据 `is_atomic`/`is_sc` 只有 STA 已跑过才可得；ADR 0027 的序无关性使"STD 先到"成为合法输入。文内没有说明 STD 侧从哪里读到标志、也不允许查 STA 闩。
- 建议: 规定唯一机制（例如：STD accept 一律先闩入 `std[p]`/ORB，臂选择在 §4 intra-pass order 的 (3) 之后由本块用同 uop 的 STA 标志做一次判定；或把两标志并入 STD payload），并指明该规则的规范 home 只在 §3.3。

### F-06. SC 决议与 AMO 完成所需的 entry 链接不在 `sc_rec`/`amo_rec` 字段集内
- 严重度: Major
- 类别: 5
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:103 / §2、:104 / §2、:169 / §3.4 #2a、:172 / §3.4 #2
- 证据: L103 `STA s1 (is_sc) records {paddr, rob_idx, addr_valid, armed, cluster/iq ids}`；L169 `Resolution write: PSQ write_data(tid, entry_id, sc_outcome=success|failed)`；L172 `The sc_rec entry (written at STA s1) supplies paddr/completion ids`
- 问题: 决议写按 callee 权威签名需要 `entry_id`，但 `sc_rec` 字段表里没有它（L70 还禁止把 entry id 当 key），`amo_rec` 同样只有 `{rs2, amo_op, size, old, fired}`；L172 的"supplies completion ids"与字段清单不一致。
- 建议: 把 `entry_id`（作为 link，不作 key）显式加入 §2 的 `sc_rec`/`amo_rec` 字段集与写入时刻（§3.2 #1a 的返回），或在 §3.4 #2a/§3.3 #3 声明改用 `vsq_id` 形态。唯一 home 建议留在 §2 字段表。

### F-07. "admission edge" 是本块唯一的清零条件，却无定义、无触发来源
- 严重度: Major
- 类别: 4
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:103、:104、:105 / §2、:109 / §2
- 证据: L104 `cleared at the admission edge (ADR §20 G-23 — a recycled vsq_id is born AMO-free; no exit-path clear is relied on)`；L109 `… sc_rec/amo_rec write-once-per-occupancy`
- 问题: `sc_rec`/`amo_rec`/`fault_latch` 的清零全部押在"admission edge"上，但本文没有任何一处说明该事件对本块意味着什么（VSQ `enq_alloc` 由 dispatch 经 W1 调用，本块不在其上），也没有引用 Block §0 I20 的 set-wide 表述。实现者无法判断清零发生在哪个时钟/哪个输入上，记录会跨占用者残留。
- 建议: 在 §2 之前补一句定义（建议："本块在第一次见到该 `vsq_id` 的 accept（§3.1 s0）时执行 clear-at-admission，等价于 Block §0 I20"），并把 §2 三处 "the admission edge" 统一改为指向该定义。

### F-08. `vstd[]` 槽位回收与 `delivered` bitmap 的索引域未定义
- 严重度: Major
- 类别: 5
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:101 / §2、:179 / §3.5 #1、:181 / §3.5 #3、:208 / §3.9
- 证据: L101 `vstd[u] … {uop_id, vs_value[VLEN], delivered-cflow bitmap}`，Reset 为 free；L181 `delivered is set-only per uop occupancy`；L208  killed pass `drops silently — no write_addr/write_data/… effects`
- 问题: `VStdEntries` 是有界池，但全文没有 `vstd[u]` 的释放事件（delivery 完成？被 kill？被 §1.1 的 back-pressure 阻塞时?）；同时 map 已按 ADR §20 分解到 per-entry，`delivered` 的位序（cflow 在本 uop 内的序号？element？）再无任何定义，"skip already delivered" 无法实现。
- 建议: 在 §2/§3.5 各补一行：`vstd[u]` 在 delivery 完成或被 kill 时释放（与 `delivered` 一并清零），并声明 `delivered` 的索引域（例如"本 uop cflow 的分配序号，与 §3.2 #1a 的调用顺序一致"）。附录 C #5 要求 squash 路径覆盖 §2 每一结构，目前 `vstd[]` 缺位。

### F-09. 带 `barrier` 标志的 store 在 §3.1 #4 与 §3.3 #1 得到互斥指令
- 严重度: Major
- 类别: 1
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:121 / §3.1 #4、:158 / §3.3 #1、:55 / §1.1
- 证据: L121 `a barrier-flagged pass needs no translation and no effects at all … no write_addr, no PSQ slot, no credit`；L158 标量 STD accept 无条件 `call PSQ write_data(…)`
- 问题: 占位 store 只走 STA 端口标志，STD 端口不带 `barrier`（§1.1 L57 payload 无该位）。其 STD 若到达，按 §3.3 #1 会写一个并不存在的 entry；文内没有"barrier store 的 STD 一律丢弃/非法"的条款。
- 建议: 在 §3.3 #1 增加唯一条款："本块若该 `vsq_id` 的 STA 走了 §3.1 #4 短路（或 STD 先于 STA 到达且无法判定），该 STD 调用按 §3.9 的丢弃规则静默丢弃并回报 back-pressure"，并把占位 store 的 STD 行为只在 §3.3 写一次。

### F-10. 两遍式 fault clip 与单遍 cflow 枚举互相矛盾，且故障时 `psLsElem` 未知
- 严重度: Major
- 类别: 1
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:125 / §3.1a、:127 / §3.1a、:142 / §3.2 #1a、:150 / §3.2 #4、:119 / §3.1 #2c
- 证据: L125 `… at s1 (hit): one write_addr call per cflow … the cflow count and the element→cflow map are both known at s1, so psLsElem is available on that first call`；L150 `the clip is TWO-PLACED … every later cflow of the same uop — whenever its own s1 lands, now or after a retry — is sent write_addr(has_exception=True)`
- 问题: 单遍枚举/单遍分配（s1 一次性算出 `psLsElem` 并连发 N 个 slot）无法表达 fault 后"later cflow 以 `has_exception=True` 重写"；而两遍模型下，fault 发生在第一个 cflow 时 uop 的 cflow 集与 `psLsElem` 尚未算出，信用释放 `nsLsElem − psLsElem` 无法计算，且 fault 路径明确"不发 RAW、不发 LFST"，`mark_store_addr_ready` 也就永不发出。该 corner case 文内完全没有裁决。
- 建议: 先裁定枚举/分配模型（推荐"地址枚举为纯函数，在 s0/first-s1 一次性算完并闩存"），再据此改写 §3.2 #4：明确 fault 后剩余 cflow 是否仍发 slot、`psLsElem` 取"全集"还是"已分配集"、信用释放落在哪一边，并给出 `mark_store_addr_ready`/LFST 在 fault uop 上的处置。唯一 home 建议：§3.1a（枚举/计数）+ §3.2 #4（clip）。

### F-11. §8 的 [g-19b] tombstone 保留了已被 ADR §20 M6 推翻的"in the same write_addr call"
- 严重度: Major
- 类别: 2
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:323 / §8、:151 / §3.2 #5
- 证据: L323 `the hit slots take #1b … the Nacked slots take #3's mark, in the same write_addr call`；L151 `ADR §20 M6 makes each slot its own call, so the "same call" is now the same pass`
- 问题: 同一 mixed hit/Nack 规则在两处书写，§8 版本仍用 per-call 模型被废止前的措辞——按 §8 实现会试图在一个单-slot 调用里同时携带 hit 与 Nack slot，直接违反 §1.2 L70 的"slot is ONE tuple, not a list"。
- 建议: 删除 §8 该条中的重复规则文字，仅保留"[g-19b] CLOSED（ADR §17）；规则见 §3.2 #5"。mixed hit/Nack 的 per-slot 规则唯一 home 是 §3.2 #5（§3.6 #2 只做引用）。

### F-12. site-1 RAW 触发条件在 §1.2 端口行与 §3.2 #1b / [g-19] 之间漂移
- 严重度: Major
- 类别: 2
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:71 / §1.2、:143 / §3.2 #1b、:145 / §3.2、:321 / §8
- 证据: L71 `STA s1 for the slots this block owns (site 1: a cflow whose translation succeeded)`；L145/L321 `this block fires site 1 for every slot whose returned id is a ps_idx … and fires nothing for an orb_idx`
- 问题: 判别式已由 [g-19] 的 closure 从"translate 成功"改为"返回 id 为 `ps_idx`"，但 §1.2 的端口行仍是旧判据。ORB-parked 但翻译成功的 cflow 按 L71 会被本块 fire 一次、再被 PSQ 在 promotion 时 fire 一次——正是 [g-19] 声称已消除的 double fire。
- 建议: 把 §1.2 端口的 Fired 列改写为"site 1：仅当 `write_addr` 该 slot 返回 `ps_idx`"，并删除括号里的旧判据；"translation succeeded"作为条件只允许出现在 §3.2 #1b。

### F-13. `ps_idx`/`orb_idx` 如何在同一返回值中被判别，全文当作已定义却无任何定义
- 严重度: Major
- 类别: 3
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:31 / §1、:145 / §3.2、:321 / §8
- 证据: L145 `those ids are STRUCTURE-QUALIFIED — ps_idx for a real PSQ slot, orb_idx for an ORB slot … the two widths are PsIdxW/OrbIdxW`；L145 同段 `the concrete encoding … remains the flagged implementation detail`
- 问题: 两种不同宽度的 id 装进同一个返回值、且要求实现据其"structure"判别，这在周期级模型里是一个尚未作出的设计决定（本块看不到 callee 的内部类型）；文内却把它当作已闭合事实并据此撤掉了旧缺陷。整个 site-1/site-2 分派、`[g-19]`、`[g-19b]` 的"已 CLOSED"都建立在该未定义编码上。
- 建议: 要么由 PSQ 声明一个可观察判别位/tag 并把 `write_addr` 返回值形式化（建议 home：PSQ §1.1 返回值 + 本文 §1.2 行），要么在本文 §3.2 #1b 保留为显式 open item（不得进 §8 的 CLOSED 列表）。

### F-14. `write_data` 与 `alloc_tlb_txn` 的 parent 行归属与 parent 的 W-census 不一致
- 严重度: Major
- 类别: 2
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:75 / §1.2、:69 / §1.2、:4 / 头部
- 证据: L75 `PSQ write_data | PSQ (W2/W4)`；L69 `PSQ alloc_tlb_txn | PSQ (W4)`；parent L91 `| W24 | StoreUnit STD / VStd → PSQ | write_data …`
- 问题: 本文把 `write_data` 归到 W2（inbound issue 边）/W4（STA s1 边），而 parent 明确它是独立行 W24；`alloc_tlb_txn` 本文自称是"§20 G-19 留下的唯一新边"，parent 的 38 行 W 表里根本没有该行，本文却把它塞进 W4（`write_addr` 家族）。跨文件的接线 census 因此不闭合，`test_wrow_census.py` 无法覆盖这条实际存在的边。
- 建议: 本文改为 W24（`write_data`）；`alloc_tlb_txn` 在 parent 获得自身 W 行之前，本文应将其标注为"待 parent 编行的新边"，不要在本文单方面宣布 W4 归属。归属唯一 home 应落在 parent §1.2b。

### F-15. zero-participation 的整额信用释放没有载体，且与 L310 的自我声明冲突
- 严重度: Major
- 类别: 2
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:127 / §3.1a、:163 / §3.3 #6、:310 / §7、:73 / §1.2
- 证据: L127 `that same edge releases the full nsLsElem reservation … the arithmetic stays the PSQ's (PSQ §3.0)`；L310 `g-17 … g-P5 … This block is neither their producer nor their consumer`
- 问题: 该 arm 不发 `translate_req`、不发 `write_addr`，唯一发出的端口是 VSQ `set_executed`；parent W19 行则写着"(+ the PSQ, for the zero-participation credit release)"，即同一 `set_executed` 边还要被呈现给 PSQ，而本文 §1.2 的 `set_executed` 行只列 VSQ 一个消费者。信用返还因此无声明的边可走；L310 又把 ORB/credit 类裁决整体划给"与本块无关"。
- 建议: 在 §1.2 `set_executed` 行补第二个消费者（PSQ，经 W19 fan-out）或在 §1.2 增一行显式的 `reserve/return` 调用；同时删除 L310 与本块相关的项。释放算式的 home 保留在 PSQ §3.0，本文只声明"发出哪条边"。

### F-16. ADR §20 G-1 对 M6(a) 的修订未落入本文，且 §3.9 不谈取消时的部分分配
- 严重度: Major
- 类别: 2
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:70 / §1.2、:142 / §3.2 #1a、:208 / §3.9、:9 / 头部
- 证据: L70 `The credit release nsLsElem − psLsElem fires ONCE, on the call that BEGINS the uop's allocation … no counter, no partial-release rule — ADR §20 M6(a)`
- 问题: ADR §20 G-1 明确"amends §15 R1 and §20 M6(a)"，规定 PSQ 闩存 `psLsElem` 并对已分配 k 个 entry 的取消返回 `+1`×k 加 `psLsElem_latched − k`，其 home 列表包含 `StoreUnit §1/§4`；本文仍原样引用 M6(a) 的"no counter, no partial-release rule"，也未在 §3.9 说明本块是否要报告 k。头部 ADR 清单同样不含 G-1。
- 建议: 把 L70/L142 的"no partial-release rule"改为引用 §20 G-1 的三分支取消模型（算式 home 在 PSQ §3.0/§3.7），并在 §3.9 明确"k 由 PSQ 从 `write_addr` 到达数推得，本块无需报告"（或反向规定）。

### F-17. 向量 uop 若存在任一未落地 cflow，`set_executed` 永不触发（文内自设死锁）
- 严重度: Major
- 类别: 1
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:181 / §3.5 #3、:151 / §3.2 #5、:149 / §3.2 #3、:73 / §1.2
- 证据: L181 `a vector store uop's VSQ executed fires when its delivery completes (all its cflows' write_data have been issued and its STA has landed)`；L149/L151 Nacked cflow 的再翻译由 PSQ 拥有，本块在 s1 不为它发 slot
- 问题: 混合 hit/Nack 是被 §3.2 #5 明确承认的常态；一旦某 cflow Nack（其 entry 在 PSQ §3.9 的延迟时刻才落地），Nack cflow 的 `write_data`/STA "landed" 条件在本块永远不会满足，`set_executed` 即永不发，VSQ retire walk 与 VectorLSQ record free 同时卡死。文内没有任何"Nack cflow 不阻塞 executed 边"的豁免，也没有反向豁免的检查。
- 建议: 把 §3.5 #3 的合取条件改为可判定的本块事件（例如"本块已发出的 `write_data` 全部完成 ∧ 本块的 STA run 结束——含以 `nack:1` 结束的 slot"），并在 §3.2 #3/#5 交叉引用该定义；若裁定"Nack 即视为该 cflow 完成"，必须在 §3.5 #3 明文写出。

### F-18. `set_store_delivery_done` 未成为 §1.2 的行，且"谁消费它"在两处互斥，scalar 也被牵入
- 严重度: Major
- 类别: 2
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:73 / §1.2、:134 / §3.1a、:181 / §3.5 #3、:300 / §7、:270 / §7
- 证据: L73 `…VSQ (§1.1 callee…)` 行内括注 `the completion surface is … set_store_delivery_done(tid, uop_id) … Its sole consumer is VectorLSQ's store-record free condition`；L181 `That edge is also the set_store_delivery_done … one edge, two consumers`
- 问题: 该 surface 在 §1.2 表里没有独立行，只在 `set_executed` 行的括注中出现；同一行既称消费者是 VSQ 的 `executed` setter，又称其"唯一消费者是 VectorLSQ 的 store-record free"，并把全部四个 scalar/RMW/SC 触发点都算作经由该 surface 发出——而 parent W19b 明确它是 `StoreUnit VStd → VectorLSQ`、只在 VStd delivery completion 触发一次，标量 store 根本没有 VectorLSQ record。
- 建议: §1.2 增独立行 `set_store_delivery_done | VectorLSQ (W19b) | (tid, uop_id) | 仅向量 uop 的 delivery completion / §3.1a 的 vacuous 边`，并把 `set_executed`（VSQ/W19）与之彻底分开；同时说明 zero-participation uop 若不发该边，VectorLSQ `ls_insts[]` record 如何释放（该 corner 目前无人写）。

### F-19. 本块读取并比对 `state_tlb_walk_epoch[tid]` level，但 §1.3 禁止其它读且 parent 裁定 store 侧不消费它
- 严重度: Major
- 类别: 2
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:120 / §3.1 #3、:141 / §3.2 #1、:89 / §1.3
- 证据: L141 `the epoch check compares the response's stamp against the CURRENT published state_tlb_walk_epoch[tid] level`；L89 `nothing else — all store-side structures are reached through the §1.2 calls`
- 问题: epoch 的"在 s0 盖章"与 s1 的比较都要求读 parent 的 `state_tlb_walk_epoch[tid]`，本文既没有把它列为 inbound port / combinational read，parent §1.2a 与 §3.4 又按 `[g-P10]` 明写"the store side does NOT consume it … the level's ONLY reader is the LRQ's"。stale/epoch 机制因此在本文件不可实现且与 parent 直接冲突。
- 建议: 由 parent/Block 明确 store 侧 epoch 的取得方式（例如随 `tlbi_inv(tid)` 携带 level，或 W2 的 execute payload 带 stamp），并在本文 §1.1/§1.3 声明；若裁定 store 侧不做 level 比较而只做 response-echo 比较，须改写 L141 与 L120。唯一 home 建议：parent §3.4 carrier 表 + 本文 §3.2 #1。

### F-20. STD-before-STA 的 early-form 读出与重路由的执行者未定义
- 严重度: Major
- 类别: 3
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:180 / §3.5 #2、:75 / §1.2、:196 / §3.7
- 证据: L180 `the early form temp-stores the uop's data in an ORB data-only entry (PSQ §3.2/§3.6); when STA computes the cflows the data is read out and routed into the computed entries`
- 问题: "read out"没有主语：若由本块读 ORB，则需一个本文未声明的读面（§1.3 禁止）；若由 PSQ 内部搬运，则 §3.5/§3.7 把该机制写在本块职责内属越界，并与 PSQ §3.6 `eligible = … ∧ ¬data-only` 的 promotion 规则相接处缺失。标量侧更糟——§3.3 #1 根本没有 early 臂，而 §3.7 第一条宣称 STD-before-STA 双方程都可达 `allValid`。
- 建议: 指定唯一 owner（推荐 PSQ：early 数据落在 entry/ORB buffer，STA 分配后由 PSQ 自行搬入 cflow entry，本块不再"read out"），据此删除 §3.5 #2 的 read-out 句并为 §3.3 #1 增加标量 early 臂的引用。

### F-21. `field_idx`/`chunk_idx` 是死字段，SEGMENT/nf 的 cflow 形成规则整体缺失
- 严重度: Major
- 类别: 3
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:56 / §1.1、:125 / §3.1a、:119 / §3.1 #2c
- 证据: L56 payload 尾部 `field_idx, chunk_idx`；L125 枚举仅 `keyed on vecMode (UNIT_STRIDE/WHOLE/STRIDED/INDEXED/SEGMENT) with vl/vstart bounding …`
- 问题: 两字段在全文只出现一次，没有任何一处说明它们参与 flow 枚举、地址计算、element-range 或 bank-conflict 分裂；而 §3.1a 的模式清单含 SEGMENT，`nf>1` 与 chunking 下的 element→byte→line→cflow 映射（以及每-uop 元素区间 `[uop_idx·VLEN/SEW, …)` 之外如何摆放 field group）没有规则。misalign fault 的 `elem` 语义（§3.1 #2c、§3.2 #4 用它做 clip）在 nf>1 下也无定义。
- 建议: 要么在 §3.1a 补 SEGMENT/chunked 的枚举公式并说明 `field_idx`/`chunk_idx` 如何进入元素区间与 `elem` 编号，要么删除这两个字段；同时把"元素区间第三项"与 nf 的关系交给 §3.2 的 participation 引用（保持单点）。

### F-22. §4 时序表用 `addrValid` 作 `sc_eval` gate，与本块局部字段裁决冲突
- 严重度: Minor
- 类别: 1
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:224 / §4、:89 / §1.3、:103 / §2、:168 / §3.4 #2、:253 / §6
- 证据: L224 `fires the first cycle sc_rec.valid ∧ addrValid`；L168 `the poll reads no PSQ state … the former wording named an undeclared cross-child read`
- 问题: `addrValid`（大写 V）在本文其余各处一律指 PSQ entry 字段，正是被废止的读法；§6 的 `test_sc.py` 义务还要断言"不得读 PSQ 的 `addrValid`"。重复表述已发生命名漂移。
- 建议: L224 改为 `sc_rec.addr_valid`；把 gate 的表达统一为 §3.4 #2 一处，其余引用之。

### F-23. §3.9 划掉了 pair key 却保留了依赖该 pair 的 H5 论证
- 严重度: Minor
- 类别: 1
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:208 / §3.9、:31 / §1
- 证据: L208 `~~The filter's key is that pair, never rob_idx alone (H5: … a rob_idx-only filter would kill or spare the wrong sibling)~~ — the boundary key is the instruction range, and a mid-instruction kill does not exist`
- 问题: 被划掉的括号内原因（sibling 共享 `rob_idx`）与划掉它的结论（因此不可能错杀 sibling）互相拆台，且与 §1 仍宣称 `uop_id := (vsq_id, uop_idx)` 为 per-uop key 的理由并存。VStd pass 的身份既称 `(vsq_id, uop_idx)` 又称指令区间，读者无法确定 kill 判别式。
- 建议: 删去保留下来的旧论证残句，在 §3.9 一次性写清：kill 判别 = 指令区间（`rob_idx` vs `state_redirect_rob_idx` + include），`uop_id` 仅用于本块内部记录寻址（§1）。

### F-24. squashed AMO 的 `amo_rec` 残留：§2 的清零规则与 §6 的义务相反
- 严重度: Minor
- 类别: 1
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:104 / §2、:208 / §3.9、:255 / §6
- 证据: L104 `cleared at the admission edge … no exit-path clear is relied on`；L255 `a squashed AMO (redirect between load completion and the RMW) writes nothing and leaves no amo_rec residue`
- 问题: 前者规定没有任何退出路径会清记录，后者要求 kill 之后不留记录；§3.9 的 kill 条款也只列举 `write_addr/write_data/RAW/StoreSet` 四类效果，未涉 `amo_rec`/`sc_rec`/`fault_latch`。
- 建议: 在 §3.9 明确"被 kill 的 pass 不额外清 `amo_rec`，`test_amo.py` 的 no-residue 断言应表述为'到该 `vsq_id` 下次 admission 前不得被使用'"，或反向裁定 kill 即清（则删去 L104 的 no-exit-path-clear）。二者只能择一，且 home 留在 §2。

### F-25. mixed hit/Nack 下 STA pipeline 的占用时长没有规则
- 严重度: Minor
- 类别: 5
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:151 / §3.2 #5、:197 / §3.7、:218 / §4
- 证据: L197 `A uop OCCUPIES its STA pipeline for psLsElem cycles`；L151 `the hit slots take path #1b … and the Nacked slots take #3's mark … within the one pass`
- 问题: 占用时数以 `psLsElem`（分配数）计，而 Nack slot 也走 `write_addr`（§3.2 #3）但不计入 PSQ 分配；一个 run 内混合两类 slot 时，究竟占用 `psLsElem` 还是 `psLsElem + nack 数` 个周期未定，`storeAddrPorts` 的吞吐声明与 §4 的 vector 行随之不可验证。
- 建议: 在 §3.7 把占用周期定义为"本 pass 发出的 `write_addr` 调用数（含 nack slot）"，并在 §4 vector 行引用同一表述（算式 home 单点）。

### F-26. 同一规则在文内多处近重述，构成可漂移的冗余规范
- 严重度: Minor
- 类别: 7
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:68/70/118/120/186/192/221/233/256/291/307/317 / §1.2/§3.1/§3.6/§4/§5/§6/§7/§8、:75/158/169/180/251/254/289
- 证据: cross-line=两 cflow + `is_frag1` 线索引 + 每-cflow 一调用在 13 处近乎整段重复；`write_data` 签名/参数顺序在 7 处重复；标量 `nsLsElem = 2` 在 5 处重复
- 问题: 每处都自带修订说明（STRUCK/CORRECTED/BY ADR §20 …），任何后续裁决需改 7–13 处；F-11/F-12 的漂移正是这种重述的直接产物。
- 建议: 各规则保留唯一 home：cross-line 两-cflow + 线索引 → §3.1 #3；per-cflow 调用与释放 → §3.2 #1a；`write_data` 签名 → §1.2 一行（其余仅引用）；标量 `nsLsElem = 2` → §0 一条（引 Block §0 I15）；并把 §5/§8/§6 内的重复正文压成引用。

### F-27. §8 "Open Items" 无任何 open item，且与 §7 两张表逐条重复；正文把 §8 当规则来源
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:312-323 / §8、:294-310 / §7、:70/106/145 / §1.2、§2、§3.2
- 证据: §8 九个条目全部标注 CLOSED；正文多处写 `§8's [g-5] tombstone now points here`、`[g-14] — CLOSED, §8`
- 问题: Appendix A #8 的 §8 是开放项清单，本文它已退化为第三份裁决台账（头部 L9、§7 表、§8），且正文把裁决的效力指向 §8，使"open items"章节成为事实上的规范 home。
- 建议: §8 只保留真正未闭合项（见 F-13/F-21）；已闭合裁决的复述合并进 §7 单表；正文引用一律改指 §3.x 的规则本体，不指 §8。

### F-28. 文内自引用行号与不实的 grep 断言
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:145、:321、:322 / §3.2/§8、:291 / §7
- 证据: L145 `The contradiction this file carried (SU:80 "this block cannot decide at s1 which case it is" vs SU:127 …)`；L291 `this file never stored a line index on write_addr (grep line_idx = 0)`
- 问题: 被引为"本文旧文"的三句（`SU:80`/`SU:127`/`SU:132`）在现文中并不存在，无法核对；L291 声称 grep 为 0，而 `line_idx` 实际在本文件出现 3 次（L70、L291 等）。
- 建议: 删除以行号为锚的自引用（改为 §引用），并把 grep 断言改成可核对的表述（"本文不再携带 line-index 字段；`is_frag1` 只出现在 `translate_req` tag"）。

### F-29. 悬空的 § 引用指向本文不存在的章节
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:15 / §0、:197 / §3.7
- 证据: L15 `this file's §0/§§ structure and §9.2 follow that declaration`（本文止于 §8）；L197 `recorded here as §13's ORB cost is`（本文无 §13）
- 问题: 两处裸 § 号既不属本文也不标注归属（Block §9.2 / ADR §13），违反 Appendix C #11 的"cross-references use exact § numbers"。
- 建议: 补全限定词（`Block §9.2`、`ADR §13`），或删除该引用。

### F-30. §1.0 stage contract 的 miss 臂漏掉 `write_addr` 分配效果
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:38 / §1.0、:149 / §3.2 #3
- 证据: L38 `miss → entry-driven Nack mark (B-7 — no IQ re-issue)`；L149 `This block still performs the entry allocation at s1 (the entry is the retry producer)`
- 问题: 规范性 stage 表把 miss 描述为只打标记、不分配，与 §3.2 #3 相反；§1.0 自称 normative，读者据其实现会漏掉 G-31 的 nack slot 写入，导致 PSQ 重试无 `vaddr` 可用。
- 建议: §1.0 改为 `miss → write_addr(nack:1 slot) + entry-driven mark`，与 §3.2 #3 用同一措辞（分配规则的 home 在 §3.2 #1a/#3）。

### F-31. participation 公式的"home"在两处表述不一
- 严重度: Minor
- 类别: 1
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:125 / §3.1a、:139 / §3.2
- 证据: L125 `participation is §3.2's formula (the catalog home — stated there, cited here)`；L139 `LoadUnit §3.1a #1 defines the participation formula … this section catalogs the cite`
- 问题: §3.1a 说该公式"陈述于 §3.2"，§3.2 说自己只是目录、定义在 LoadUnit；"stated there"与"catalogs the cite"在同一文件内互相否定，且把 store 侧参与判定的本体放在 load 文件里（store 的 nf/SEGMENT 差异可能无法共用）。
- 建议: 统一为"公式 home = Block §0（或 LoadUnit §3.1a #1，择一），本文 §3.1a 引用之；§3.2 只保留 catalog 一句"，删除"stated there"。

### F-32. 未对本文件自设的死字段检查执行：`is_release`、`pc`、`set_reservation` 的 `size`
- 严重度: Minor
- 类别: 6
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:55 / §1.1、:58 / §1.1、:102/167 / §2/§3.4
- 证据: L55 flags `{is_sc, is_atomic, is_release, …}` 与 payload 中的 `pc`（全文各仅一处，且 L55 自己声明 `A field that exists ONLY to feed a deleted argument is deleted with it`）；L58 `set_reservation(tid, paddr, size, rob_idx)` vs L167 `set rsv.{valid, addr, rob_idx}`
- 问题: 三处入参在本块没有任何消费者（`is_release` 的 release 序在 ADR 0041/VSQ barrier 模型下由 VSQ 处理；`pc` 由 StoreSet 的 `alloc_store` 携带；`size` 既不存入 `rsv` 也不参与 C-6 三项判定），却与已按规则删除的 `ssid` 同处一张表。
- 建议: 按 §1.1 已示范的 grep 流程补记 `is_release`/`pc`/`size` 的检查结论（删除或点名消费者），消费者若在别处则改注"仅路由用，本块不读"。

### F-33. §4 的 1-cycle translate 行与 cross-cycle 裁决并存
- 严重度: Minor
- 类别: 10
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:214-215 / §4、:192 / §3.6、:221 / §4
- 证据: L215 `translate_req (s0) → translate_result (s1) | 1 cycle`；L221 `two translates ACROSS CYCLES`
- 问题: 同一张表既把一次 pass 定义为固定 1 cycle（L214 `STA s0 accept → s1 | 1 cycle`），又要求 cross-line/向量 run 跨多周期收结果，二者未加限定即互斥；L187 还声称"§4 的 re-issue latency row 已被划掉"，而 L227 的 entry-driven re-translate 行仍在（该行的时钟属 PSQ，见 L219/L220 同类措辞）。
- 建议: 给 L214/L215 加"per cflow/per line"限定并指向 §3.7 的占用定义；L187 的"§4 该行已 struck"改为"该行已改述为 PSQ 时钟"。

### F-34. 不存在的 ADR 章节引用
- 严重度: Minor
- 类别: 2
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:237 / §5、:284 / §7
- 证据: L237 `No AtomicsUnit block (§10 G-3(a), ADR 0043 §10 …)`
- 问题: ADR 0043 的章节止于 §20，不存在 §10 G-3(a)；同段的 R4/G-13 表述另在 §0/§3.6/§5/§7/§8 五处重述。删除该伪引用，并在 §0 一处集中承接"无 AtomicsUnit"的裁决来源。

### F-35. Markdown 结构违规：粗体不成对、标题紧贴列表、§1 未按 Appendix A 结尾
- 严重度: Editorial
- 类别: 8
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:55、:68、:95、:145 / §1.1、§1.2、§2、§3.2；:155-156 / §3.2→§3.3
- 证据: 四行 `**` 计数为奇数（33/45/5/25）；L155 列表项之后 L156 直接是 `### 3.3 STD …`，无空行
- 问题: 未成对粗体使强调溢出到后续表格单元，破坏 §1/§2 表的可读性与可机器抽取性；标题紧贴列表违反模板 §3/§4 的分节形式；Appendix A #3 要求 §1 以 CallerIfcCL Outputs 收尾，本文以 §1.3 收尾（且 §1.1/§1.2 无 B.3 要求的 `> **Latency rationale:**` callout）。
- 建议: 修正四行粗体配对；在 L155/156 间补空行；把 §1.3 并入 §1.2 之后作为同节的 callout 或标注为 §1.2a，并在 §1.1/§1.2 各加一条 Latency rationale。

### F-36. `set_executed` 的"四路径五臂"计数自相矛盾
- 严重度: Editorial
- 类别: 3
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:73 / §1.2
- 证据: L73 `one port, four store paths, five arms` 与同段 `The four fire points above reach this port through that one surface`
- 问题: 列举的触发点实际为五个（含 §3.1a 的 vacuous 臂），同段又坚称 vacuous 臂"不是第五条路径"，两处计数无法同时成立。
- 建议: 统一为"一个端口、四条 store 路径、五个触发臂"，并把"four fire points"改为 five。

### F-37. "Table full ⇒ schedules a RETRY" 与本块"无重试状态"的声明措辞冲突
- 严重度: Editorial
- 类别: 3
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:120 / §3.1 #3、:69 / §1.2、:109 / §2
- 证据: L120 `Table full ⇒ this pass schedules a RETRY of the TLB transaction`；L109 `no IQ re-issue state exists`
- 问题: 本块没有任何可承载"retry"的闩（§2 只有 stage latch），"schedules a retry"未说明该 pass 是保持 s0、被丢弃后重新准入、还是 stall 仲裁；三义差别直接影响 `sta[]` 的占用与 I5。
- 建议: 改写为明确的仲裁行为（推荐"该 pass 保持在 s0，不消耗 `translate_req` 端口，下一周期重仲裁"），并在 §1.0 的 s0 行加一句。

### F-38. 头部单行 4838 字符的历史叙述违反模板质量清单第 12 条
- 严重度: Editorial
- 类别: 8
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:9 / 头部 ADRs carried
- 证据: L9 一条 bullet 内嵌套 10+ 层粗体与 30+ 个裁决括注，并含未闭合的 `)**`
- 问题: Appendix C #12 禁止 change-history narrative；该行的信息量与 §0/§7/§8 三处台账重复，却不可读、不可 diff、不可核对。
- 建议: 头部只保留 ADR 编号清单（一行一 ADR + 一句被本文承接的点），叙述内容删除——正文 §0/§3.x 已有等价表述。

### F-39. §2 的 `sta[]`/`std[]` 字段与释放规则未被字段表完整覆盖
- 严重度: Minor
- 类别: 5
- 位置: LSQv2_StoreUnit_SubBlock_Spec.md:95、:99、:100、:101 / §2；:109 / §2 mutation discipline
- 证据: L95 `state_su[tid] = { sta[], std[], vstd[], rsv, sc_rec, amo_rec }`（无尺寸；`fault_latch` 未列入）；L99 `sta[i].s0_l / s1_l | invalid | stage edges`；L100 `std[p] | free | execute_store_data accept → PSQ write | per-port pending scalar STD slot (v1 pending_exec_store_data shape)`
- 问题: 本块流水闩是 STA/STD 解耦的持有结构，但 §2 只给了"stage edges"这一句：`sta[i]` 的数组长度（是否 = `storeAddrPorts`/`VStoreAddrPorts`，向量 run 期间一条 pass 占几个 `i`）、s1 闩在 pass 结束/被 §3.9 kill/被 §3.8 标 stale 之后由哪个事件回到 invalid，均无表述；`std[p]` 既无字段清单（只写"v1 shape"，把定义外推到 SQStoreCL）也无释放事件。L109 的 mutation discipline 只说"stage latches by their stage only"，不构成 free/invalidate 规则；同段还漏掉 §2 自己新增的 `fault_latch`。这与 F-08（`vstd[]` 无回收规则）同属模板 Appendix C #5"每条 squash/reset 路径必须覆盖 §2 的每个结构"未满足，只是后果较小（可推断）。
- 建议: 在 §2 为 `sta[i]`/`std[p]` 补完整字段清单（含索引域与长度：`sta[i]` i ∈ [0, storeAddrPorts+VStoreAddrPorts)）、Set/cleared 列写明"s0 accept 置、s1 效果发完或 §3.9 kill 后清 invalid"，并在 L109 mutation discipline 内把 `fault_latch`、`sta[]`、`std[]`、`vstd[]` 四项补齐，形成唯一的复位/回收来源（§3.9 只引用该表）。
