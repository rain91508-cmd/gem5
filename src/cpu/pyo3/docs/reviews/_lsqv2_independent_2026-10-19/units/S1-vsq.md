# S1 — LSQv2_VirtualStoreQueue_SubBlock_Spec.md 独立评审报告

## 覆盖范围与总体评价

- 评审对象：`src/cpu/pyo3/docs/block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md`（347 行）全文逐行通读；模板 `_TEMPLATE_CL_Block_Spec.md` Appendix A（Variant B 契约）+ Appendix B（CL 五层/传输分类）已对照；peer 仅做点状 Grep 核对（Block §0/§2 谓词行与宽度行、LSQParentCL §1.2b W19/W19b/W20/§3.2/§3.4、PSQ §1/§3.5/§3.7、StoreSet §1 free_store、StoreUnit §1.2、ADR 0043 §12–§20）。
- 登记发现 24 条：Blocker 2、Major 12、Minor 6、Editorial 4。
- 查过且基本干净的方面（覆盖率证据）：age 比较引用与 Block §0 唯一谓词行（MSB 减法律、m=VsIdxW+2）一致（L32/L61，核对 Block L65）；五 frontier 计数在 §0/I17 与 parent/Block 一致（但有两处复写副本漂移，见 F-15）；§3.6 六个 companion 与 ADR §10 placeholder 范围（FENCE/aq-load anchor，rl-store 与 aq-AMO 保真实 PSQ entry，无 "AMO placeholder" 残留）一致；两触发 + 不重载 `uop_drained` 与 ADR §20 M3、parent W20 一致；scalar `nsLsElem=2` 与 ADR §15 R4 一致；I4 squash∩canWB=∅ 在 §3.2 #5/§3.3/§6 三处引用口径一致；同拍 squash-vs-dispatch 有 §4.1 序 1→2→2a→3 + NACK 双闸闭合；§5/§6/§7/§8 角色符合 Variant B 编号；§1 以显式 CallerIfcCL Outputs 结尾、§2 以 state-mutation callout 收尾（但 callout 内容自违五层律，见 F-12）。
- 总体判断：生命周期（alloc→executed→retire→free / cancel→mark→async free）骨架闭合、ADR 救得住大部分 gate/settle 规则；但存在两处按文本不可构造的接口级缺陷（free_store 消费者错配 + link_head 跨结构写无传输），一组同拍/walk bound 的数值矛盾，以及 mutation discipline 与 CL 五层律的正面冲突。需修后方可作为可实现规范。

### F-01. settled escape 的落点自相矛盾：pointer 定义引用了被明文禁止的 `retired` 位
- 严重度: Major
- 类别: 1（内部矛盾）
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:135 / §3.2 #1b；对照 :62 / §1.3、:85 / §2、:266 / §6 `test_age_matrix.py`
- 证据: L135 "`retire_ready` is not … over all allocated entries; it is the oldest **live (not yet retired / freed / deallocated)** entry … **'Not yet retired' in that definition is the per-entry `entries[i].retired == False` (§2): the walk reads the bit as its candidate-set test**"；L62 "…the walk's own per-entry record, read by the walk's candidate-set test (§3.2 #1b), and **the parent derives no frontier from it**"。
- 问题: pointer 由 parent 推导（§1.2 明说 "the parent's fold"），但其定义把 candidate set 的 live 过滤押在 `retired` 位上，而 §1.3/§6 两处明文禁止 parent 读该位；parent §3.4 实际用的是 "settles via the FREE/DEALLOC event" 机制（不是 retired 位）。同一 escape 在本文内被安置到两个互斥主体，wedged-pointer 反例（"the walk wedges at it permanently"）的解释只对 naive-re-derivation 成立，而该 derivation 并非本文任何行文的义务——实现者无法判断 escape 究竟归 walk 侧断言还是 parent 侧 settle-event。ADR §14 G-3 AMENDMENT（已查，L166）要求 escape "state in PSQ §3.4/§3.8 + parent §3.4 + VSQ §3.2 #1b"，救得了内容、救不了本文把机制错误归位为 pointer 定义一部分的表述。
- 建议: 以 parent §3.4 `retire_ready_frontier` 行（dealloc 事件 settle，`retired` 位不参与 frontier 推导）为唯一规范来源；把 L135 改写为 "pointer 由 parent 依 settle-event 推导；本结构的 `retired` 位只是 walk 的 belt-and-braces 断言（walk head 见 retired=True 即 hard raise）"，删除 "in that definition" 一句对 retired 的定义性引用，并同步 L62/§6 的措辞。

### F-02. free_store 边：消费者错配（PSQ vs StoreSet）+ §1 无该接口行 + "order 8b" 状态自相矛盾
- 严重度: Blocker
- 类别: 2（跨文件矛盾）+ 4（不自包含）
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:148 / §3.2 末（游离 bullet）；对照 :28 / §0、:316 / §7 `g-P5` 行；peer：PSQ §1:51、StoreSet §1:52、Parent §8 [g-P7]:311
- 证据: L148 "**`free_store` listener (ADR §20 G-50):** the PSQ declares itself the `free_store` listener on this FREE/DEALLOC edge; Parent order 8b fires for squashed pre-STA uops too."；PSQ:51 "(free_store — listener declaration, not a callee of this structure) … **The VSQ FREE/DEALLOC edge's listener is StoreSet**"；L28 "the ordered 1…8b sequence is retired"，而 L148/L316 仍把 "order 8b" 当现役机制引用。
- 问题: 三处按文本互相打脸：(a) 唯一一处描述 VSQ dealloc fan-out 的正文说 listener 是 PSQ，peer（PSQ/StoreSet/parent/ADR g-P7）一致说 listener 是 StoreSet——照 L148 实现会接错线；(b) 该 FREE/DEALLOC→parent→StoreSet 的 fan-out 完全不在 §1（无输出行、§1.4 称 "None external"），违反 §1 完备性 sweep；(c) §0 宣布 1…8b 序列退役，L148/L316 又引用 order 8b 为现役行（parent 侧的调和句 "orders are delivery targets, not a sequence" 不在本文）。ADR 有正确裁决（g-P7：free_store 到 StoreSet、row 8b），但本文正文没有复述，反而携带错误版本——ADR 救不了这段文本。
- 建议: 删除 L148 游离 bullet，在 §1.2/§1.3 增加唯一的规范行：VSQ 的 FREE/DEALLOC advance 同时是 parent row-8b `free_store(tid, vsq_id)` fan-out 的触发源，消费者是 StoreSet（LFST removal），并覆盖 cancel-path async free（squashed pre-STA uop 的 dealloc 也 fire）；L28 与 L316/L148 统一为 "8b 是交付目标编号（非序列），ordered-sequence 语义已退役"。

### F-03. `link_head` 由 PSQ 写入 VSQ state，但 §1 不存在任何传输端口——按文本不可构造
- 严重度: Blocker
- 类别: 5（逻辑不闭合）+ 8（结构）
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:83 / §2 `entries[i].link_head` 行；对照 :94 / §2 mutation discipline、§1.1（无对应 Callee 端口）；peer：PSQ:79
- 证据: L83 "…set by **the PSQ's `write_addr`, at the FIRST such call for this `vsq_id`**… Written by the PSQ and read by nothing in this structure"；PSQ:79 "§3.1's `write_addr` writes the field on the call that allocates the uop's first cflow"。
- 问题: 一个外部块在（它自己的）CalleeIfcCL 方法内直接改写本结构的 `state_*` 数组字段——§1 无 `set_link_head`/回写端口，parent §1.2b 无对应 W 行，且该写法同时违反本文自引的 CL 律（Layer 1 禁改 state_*、外部结构不得触碰他块 state）。§2 mutation discipline（L94）试图用 "link_head, whose writer is the PSQ's first write_addr" 一句豁免，但没有给出任何合法传输；`test_alloc.py`（L258）断言 "the VSQ itself never writes or reads the field"，等于承认写者在界外。ADR §3 只裁定 "head 归 VSQ entry" 这一事实，未给传输机制——ADR 救不了。
- 建议: 唯一规范来源应落在 §1：新增一条 VSQ Callee（或 parent 中继 W 行）"PSQ→VSQ: `set_link_head(tid, vsq_id, ps_idx/orb_idx)`，first-write-per-occupancy，经 pending_* 缓冲、@update_ff 提交"；§2 该行与 mutation discipline 同步改为引用此端口；若裁定走 parent 中继，则 parent W 表补行并在此引用行号。

### F-04. retire walk 每拍上界 "≤ uopNum_max" 与同段 skip 规则（可越 ≤VSQSize 个 marked 位）直接冲突
- 严重度: Major
- 类别: 1（内部矛盾）
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:128 / §3.2 #1b；复写副本 :240 / §4.2
- 证据: L128 "The walk is **bounded by the head instruction's uop count: ≤ `uopNum_max` entries per call** … examined ≤ `uopNum_max` entries"；同段 "**the walk advances over marked positions** … the entries skipped this way are bounded by the closed cancel window (≤ `VSQSize` …)"。
- 问题: 一次 `retire_walk` 在最坏情形（retire_ptr 之后紧跟整窗 marked 洞）要访问 `uopNum_max` + （最多 `VSQSize`）个位置；"每 call 检查 ≤ uopNum_max entries" 作为组合逻辑预算是错的，且 §4.2 把同一错误数值复写了一遍。skip 是否计入 examined/budget 无任何说明。
- 建议: 以 §3.2 #1b 为唯一来源，改写为 "每 call：被 retires 的 live 条目 ≤ `uopNum_max`；被跳过的 marked 位 ≤ 已闭合 cancel window（≤ VSQSize），skip 是纯位点 advance 不评估 conjunct"；§4.2 行只做引用不复述数值（或删除该行改 cite）。

### F-05. §4.2 dealloc bound 漏掉 landing (c)，与 §3.2 #1a 的 bound 公式漂移
- 严重度: Major
- 类别: 6（重复且副本已漂移）
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:240 / §4.2；对照 :108 / §3.2 #1a
- 证据: L240 "FREE/DEALLOC advance: ≤ N (trigger (a) …) + `uopNum_max` (trigger (b)) freed entries/cycle, **no scan**"；L108 "…plus landing (c) … i.e. **≤ N + `uopNum_max` + (marked frees landed this cycle)** freed entries per cycle"。
- 问题: 同一 per-cycle bound 写两处，§4.2 副本丢失 §20 G-42 landing (c) 项——照 §4.2 实现会把 dealloc advance 的每拍吞吐钉死在 N+uopNum_max，marked async free 洪泛时无处安放（与 §3.2 的 echo-paced 语义冲突）。
- 建议: 删除 §4.2 的数值复写，仅保留 "bounds: see §3.2 #1a/#1b"；bound 唯一来源 = §3.2 #1a。

### F-06. §1 宽度行仍写 "squash 时 tail id 随尾指针 retract"，与 §3.3 step 2 的 forward-only（G-42）矛盾
- 严重度: Major
- 类别: 1 + 6
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:32 / §1；对照 :154 / §3.3 step 2、:87 / §2 `state_enq_ptr` 行
- 证据: L32 "on a squash the tail id retracts with the tail pointer, so the sequence stays contiguous"；L154 "**the enqueue pointer does NOT roll back: new dispatch allocates forward-only, behind the marked entries**"。
- 问题: L32 是 pre-G-42 残留，直接与 §20 G-42 的 no-rollback 律冲突；且它承担的论证（sequence 连续性⇒ring-distance 成立）被 §3.3b 换成 live-window 论证，旧句留在宽度定义处会误导实现者回退 enq_ptr。
- 建议: 删除 L32 末句，连续性理由统一引 §3.3b（唯一来源）。

### F-07. `set_executed` 的 `fault` leg 与其命名 surface `set_store_delivery_done(tid, uop_id)` 二义冲突，且 W19b 端点描述漂移
- 严重度: Major
- 类别: 1 + 2
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:42 / §1.1 `set_executed` 行；对照 :318/:333/:347 / §7-§8；peer：Parent W19:83
- 证据: L42 "the Block §3.6 free-internal interface `set_store_delivery_done(tid, uop_id)` — **the door through which the StoreUnit's four fire points reach this port** … **and W19b** (the `set_store_delivery_done` surface itself, **StoreUnit VStd → VectorLSQ**)"；L333 "the two-argument spelling was an unproduced leg, not a field to delete"。
- 问题: 全集签名（Block/Parent/StoreUnit/VSQ 五处 grep 一致）`set_store_delivery_done(tid, uop_id)` 只有两参，却被告知 fault leg "rides" 这个 door 进三参 `set_executed`；L42 又把 W19b 描述为 StoreUnit VStd→**VectorLSQ** 边（终点不是 VSQ）。fault 记录（`entries[i].fault` 的唯一写者，[fault-carrier] CLOSED 的承重件）按文本没有合法载具；§8 的自辩句承认存在二参拼写但未裁决谁携带 fault。ADR 未直接命名 fault 的传输——救不了。
- 建议: 唯一来源定在 §1.1：明确 completion 通知经 parent W19 三参 `set_executed(tid, uop_id, fault)` 直达 VSQ，`set_store_delivery_done` 仅是 Block §3.6 的 surface 类别名（或正式给它加 fault leg 并同步五文件签名）；删除 W19b 描述中 "→ VectorLSQ" 与 "the door" 二说并存的措辞。

### F-08. `recovery_step` 无清除规则；NACK 读的 "recovering" 主体未指明——首次 squash 即永久拒 admit
- 严重度: Major
- 类别: 5（死状态）+ 3
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:90 / §2 `recovery_step` 行；对照 :100 / §3.1 #1、:156 / §3.3 step 4、:153
- 证据: L90 "`recovery_step` | idle | the mark pass (§3.3)"——无 cleared-by；L100 "NACK unless `not recovering` …"；L153 "recovery NACKs admission (§3.1 #1) **for its duration**"；L156 "The parent FSM's recovery exit … is the parent's own timeline … not a wait this structure performs"。
- 问题: G-42(i) 后 mark 只一拍，但本文没有任何行把 `recovery_step` 清回 idle（全文仅 5 处 recovering/recovery 引用，无一为清除规则）；照 §2 字面（FF 字段）实现，首个 squash 后 `not recovering` 永假、dispatch 永久 NACK。同时 §3.1 的 gate 读的是本结构 `recovery_step` 还是 parent `recovering` 状态也未指明。
- 建议: 裁决 `recovery_step` 为单拍脉冲（mark pass 置位、次拍 @update_ff 自动回 idle，写明）或直接删除该字段、把 NACK gate 改为读本拍 `pending_cancel_after`；唯一来源放 §3.3 + §2 行同步。

### F-09. `cancel_after` 的 `> vsq_snap` 臂会杀死"幸存"边界指令自己的第 2..k 个 uop entry——多-uop 指令 corner case 未定义
- 严重度: Major
- 类别: 3（缺 corner case）
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:40 / §1.1 `cancel_after` 行；对照 :17 / §0（`sq_snap` pre-own-reserve 定义）、:153 / §3.3 step 1
- 证据: L40 "`include` … selects the predicate — **`≥ vsq_snap` (the boundary instruction dies) against `> vsq_snap` (it survives)**"；L17/L192 "sampled **before the instruction's own** SQ/LQ halves reserve"。
- 问题: vsq_snap 是边界指令 reserve 之前的 frontier，故该指令自身全部 store-uop 占据 id 区间 [vsq_snap, …]；include=false 声称"指令幸存"，`>` 臂却把它的 uop_idx≥1 的 entry 一并 mark（对单-uop scalar 恰好无恙，对 vector store/多-uop 指令则指令被腰斩）。本文与 §6 `test_redirect_cancel.py` 只 drive 两个极性，没有任何行处理"幸存指令的后续 uop"。ADR §20 G-38 裁了 ROB-slot range 形状但未定义 post-reserve 端点——救不了。
- 建议: 在 §1.1/§3.3 补一句裁决：include=false 时区间起点应为边界指令的 **post-reserve** frontier（ROB 另存，或等价地 `≥ next-vsq_snap`）；或明文限定 `include=false` 只可能在单-entry 边界出现并给出 assert。唯一来源=§3.3 step 1。

### F-10. trigger (a) 的每拍宽度符号 `N` 全文无定义，与 PSQ 侧互为循环引用
- 严重度: Major
- 类别: 4（不自包含）
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:50 / §1.2 `uop_drained` 行；复用处 :108 / :240；peer：PSQ:225
- 证据: L50 "ONE VEC CALL per cycle, up to **N** `vsq_id`s (**bound = PSQ pop rate**)"；PSQ:225 "fires … ONE VEC CALL … carrying up to **N** `vsq_id`s (**bound = PSQ pop rate**)"。
- 问题: 两个文件都写 "N（= PSQ pop rate）"，谁都没把 pop rate 落成参数或常数；§1 Notation 只定义 VsIdxW/e/m/n。dealloc advance 的 vec 宽度、`set_can_wb` 的 "≥ store retire number per cycle (configurable)" 同名参数一样无 home——硬件队列宽度无从生成。
- 建议: 令 N ≡ PSQ §3.5 drain cursor 的每拍 pop 上限（给出参数名并写入 Block §2 宽度/参数表），VSQ §1.2 cite 不复述；§1.1 的 notation 开头补 `N` 的定义行指向 Block §2 唯一 home。

### F-11. `retire_walk` 的 authoritative key：本文称 `youngest_seqnum`，parent 称 seqnum 为 "frozen pass-through, never a functional match key"
- 严重度: Major
- 类别: 2（跨文件矛盾）
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:39 / §1.1 `retire_walk` 行；对照 Parent §3.2:169（Q-6）
- 证据: L39 "the **authoritative key is `youngest_seqnum`** (semantically youngest `rob_idx`)"；Parent:169 "`youngest_seqnum` is its **frozen pass-through echo** (Q-6 §8.2: `seqnum` is a frozen-signature pass-through only — **never a functional match key**)"。
- 问题: 同一接口字段一处称唯一权威键、一处明文禁止其作 match key；VSQ 括注 "semantically youngest rob_idx" 实为改写语义。实现者无法判断 walk 的 rob-keyed coverage 到底匹配哪个量。ADR 0042/parent Q-6 的裁决（seqnum 仅 echo）存在——本文未复述反而对立。
- 建议: 以 parent Q-6 为唯一来源：§1.1 改为 "authoritative key = 边界 `rob_idx`（经 W12 冻结签名透传的 `youngest_seqnum` 仅诊断/audit；`retire_pos` advisory，−1 hard error）"，删除 "authoritative" 措辞。

### F-12. mutation discipline 违反模板 Appendix B.1 五层律："pointers move only inside @update_once" + Callee 方法体内直接写 state
- 严重度: Major
- 类别: 8（结构符合性）+ 10
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:94 / §2 callout；:101 / §3.1 #2；对照 :220-224 / §4.1、Appendix B.1/B.2
- 证据: L94 "**pointers move only inside the VSQ's `@update_once`**"；L101 "Carve: … one virtual entry at `state_enq_ptr` (write …), then `state_enq_ptr += 1`. **Return the VSQ id … combinationally**"；§4.1 却列 "3. `pending_enq_alloc` … 4. `@update_ff`"。
- 问题: 同一状态变更被安置在三个互斥位置：§2 callout 说 @update_once（B.1 明令 @update_once 禁止 commit state，唯一改写点是 @update_ff）；§3.1 读起来是 Callee 方法（Layer 1）当场写 state_*；§4.1 又暗示经 pending_* 于 @update_ff 提交。"born-clean carve 在 admission edge"（G-23）到底是方法调用拍还是 ff 沿写，无裁决；`pending_*` 表（§2 类型列要求 pending wire 行）几乎为空。ADR/模板救不了——这是本文自引契约的直接违背。
- 建议: 以 §4.1 + Appendix B.1 为唯一时序来源，重写 §2 callout："@update_once 计算 next state 入 `pending_*`（含 carve 的写值与 id 组合返回的 shadow 计算），@update_ff 为唯一 state_* 提交点"；§3.1 #2 措辞改为 "写入 pending_entries[pending_enq_ptr]"；§2 表补 pending_* 行。

### F-13. `barrier` vs `is_placeholder_anchor`：真实 rl-store/占位符的字段语义与消费规则未定义，存在 frontier 永久 hold 风险
- 严重度: Major
- 类别: 3（未定义术语/缺 corner case）+ 7
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:38 / §1.1（payload 两字段）、:82 / §2、:208/:212 / §3.6 #2/#6、:41 / §1.1 setter
- 证据: L208 "The addr-ready frontier holds at `barrier ∧ ¬processed`"；L41 "`set_barrier_processed` … Sets barrier_processed on **a placeholder entry**"；L212 "rl-stores and aq-AMOs keep REAL PSQ entries (they … hold the frontiers **as ordinary stores**)"。
- 问题: §2 把 `barrier` 定义为 "ADR 0043 §10 placeholder marker"，但 §3.6 #6 的 rl-store/aq-AMO（同为 barrier 类真实 entry）是否携带 `barrier=1` 无任何说明——若携带，则其 `barrier_processed` 永远无人 set（setter 仅限 placeholder），#2 的 hold 与 I18 的 visibility clause 会把两条 frontier 永久钉死；若不携带，payload 中 `barrier` 与 `is_placeholder_anchor` 的关系（前者=纯占位符? 后者=?）全文无定义，且 `is_placeholder_anchor` 不落 §2 任何字段（见 F-16）。
- 建议: 在 §2/§3.6 补唯一裁决：`barrier/is_placeholder_anchor` 仅在纯占位符（FENCE/aq-anchor）置 1，或区分两字段语义（class vs anchor），并写明 rl-store 真实 entry 对 #2/#3 hold 条款不可见（"as ordinary stores" 需落成 "frontier clauses read barrier only on zero-link-list entries" 之类的可判定谓词）。

### F-14. "entry's `rob_idx` is covered by the head instruction's retire" 无判定式——rob-keyed coverage 谓词全文缺失
- 严重度: Major
- 类别: 3（含糊不可执行）
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:126-128 / §3.2 #1b；对照 :39
- 证据: L126 "Walk VSQ entries from `state_retire_ptr` while the entry's `rob_idx` is **covered by the head instruction's retire** (rob-keyed, per `youngest_seqnum`; `retire_pos` advisory)"。
- 问题: walk 只见 (youngest_seqnum, retire_pos) 两个数，而 "covered" 的边界（下界=head rob_idx 如何识别、上界=youngest 是 rob_idx 还是 seqnum、commitWidth>1 时一次调用覆盖几条指令）无定义；L128 又称一次调用只服务 **一条** head 指令（≤uopNum_max）——两条读法产生不同覆盖集。§6 的测试行只测 "hole→hard raise"，不测覆盖谓词本身。
- 建议: 给出唯一可判定式，如 "covered(e) ⟺ e.rob_idx == rob_at(state_retire_ptr) ∧ e.rob_idx ≤ boundary_rob_idx(youngest)"，并说明 W12 保证每调用单指令；引用 Block §6.2 为 caller 侧来源。

### F-15. frontier 计数复写副本漂移：§7 映射表写 "four pointers"、§1.2 写 "the other three frontiers"
- 严重度: Minor
- 类别: 6
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:282 / §7 表 R1-AMENDED 行；:51 / §1.2；对照 :11/:21/:62（FIVE）
- 证据: L282 "§1.3 (frontier-facts row: **four pointers**)"；L51 "the same consumption shape as **the other three** frontiers"。
- 问题: 五-pointer 律在 §0/§1.3 已定（parent/Block 同步），但文件内两处旧计数残留——正是本文自设 "never restated differently in this file"（L32）红线下的漂移副本，误导读者按四/三集合核对。
- 建议: 两处统一改为 cite "Block I17 five pointers"；§7 表行改 "five pointers"。

### F-16. 死字段：`entries[i].nsLsElem` 存储副本无功能读者；`is_placeholder_anchor` 不存储、不消费
- 严重度: Minor
- 类别: 7（冗余/无使用者）
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:81 / §2；:38 / §1.1
- 证据: L81 "…the PSQ computes the return … **nothing reads it for credits**"；L49 "its §2 entry table has `nsLsElem` only because it is the dispatch reservation record"。
- 问题: 自 §15 R1/§20 M2 起 credit 全部由 PSQ 按其自有 `vsq_id`-keyed 副本计算，VSQ 侧 `nsLsElem` 只剩 §3.1 #3 assert 与 test 观测（诊断级）；payload `is_placeholder_anchor` 无落存、无读取点。两个冗余状态面违反 "每个字段有写入者与读取者" 的评审基准。
- 建议: 或删两字段（placeholder 类可由 zero-link-list 动态判别，anchor 由 barrier 隐含）并在 §7 记 delta；或各加一行 "consumer: 仅 X assert/诊断，注明 non-normative"。唯一来源：§2 行。

### F-17. "vsq_id" 一词二义：slot 索引 vs extended age key，端口 payload 宽度不明
- 严重度: Minor
- 类别: 9 + 1
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:32 / §1；对照 :80 / §2、:38/:50/:48
- 证据: L32 "ids form a modulo-`2^m` sequence number"；L80 "a VSQ entry's **own index is its `vsq_id`**"（=低 n 位 slot）。
- 问题: enq 返回值、`uop_drained`/`set_can_wb` vec、PSQ 表 key（深度=VSQSize，只能吃 slot）与 age_matrix（必须吃 m-bit）共用同名符号，各端口未标宽度；Block §2 已区分 VsIdxW/VSQIdW，本文 §2 L80 的说法与 §1 相互覆写。实现者需自行猜测每个 payload 的位宽形态。
- 建议: §1 notation 段一锤定音：`vsq_id` := extended m-bit id；表索引一律 `vsq_id[VsIdxW-1:0]`（或改名 `slot_idx`）；§2 L80 句随之修正；§1.1/§1.2 各 payload 注宽度符号。

### F-18. §1.2 小节名不副实："Outputs to PSQ" 收纳 INPUT 边与两条 (read) 行；§1.1–§1.3 无逐 subsection latency rationale
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:44-53 / §1.2；:69 / §1.4
- 证据: L44 标题 "Outputs to PSQ (free internal interfaces…)"；L50 "**`uop_drained` … an INPUT the parent delivers** … listed in this table because…"；L51/L52/L53 为 (read) 行。
- 问题: Appendix A/B.2 的 Variant B 契约要求按传输+时序分节且每个 interface subsection 配 `> Latency rationale`；本文把三种传输（VSQ 输出 / parent 输入 / combinational read）混进一张 "outputs" 表，rationale 仅在 §1.4 末尾一次性覆盖，§1.1 Callee 表也无时序分类头。
- 建议: §1.2 更名 "PSQ/parent free-internal edges"，把 uop_drained/(read) 行移入 §1.3 或新开 §1.2a（Inputs）；各 §1.x 末尾补一行 Latency rationale（可从 §1.4 拆并）。

### F-19. `retire_ready` pointer 定义复写缺 conjunct：漏 `sta_done`（M1）、"with store bytes"（BLK-1）、barrier clause
- 严重度: Minor
- 类别: 6
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:51 / §1.2 (read) 行；对照 Parent §3.4:186、本文 :132/:133/:140
- 证据: L51 "a VSQ-id prefix pointer = the oldest VSQ entry **not yet (all its cflows PSQ-resident ∧ its RAW check complete)**"；parent 行含 "(with store bytes …placeholder NOT a candidate)"、"`sta_done` conjunct … a pre-STA store HOLDS"、"holds at a barrier VSQ entry until `barrier_processed`"。
- 问题: 本文 §3.2 #1b 各处单独补齐了三 conjunct，但被 §1.2 引用为 pointer 定义的那一句是 pre-M1/pre-BLK-1 旧式——同规则多处书写且副本落后 parent 权威行。
- 建议: L51 定义句直接改为 "parent §3.4 `retire_ready_frontier` row verbatim（cite）"，删除本地简化式；conjunct 细节只在 §3.2 #1b 存活。

### F-20. `set_executed`/`set_barrier_processed` "≤1/cycle" 无溢出行为定义（无 NACK、无 caller 保证引用）
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:41-42 / §1.1
- 证据: 两行 Per-cycle bound 列 "≤ 1/cycle"；正文未写第二条同拍到达时的处置（对比 `enq_alloc` 有 all-or-nothing NACK、`uop_drained` 有 VEC 约定）。
- 问题: 双 store 同拍完成（多 store 端口/FU）或 parent walk 单拍解出多个非 spec-ready placeholder（commitWidth>1）时，超界事件是丢弃、阻塞还是 caller 侧限速，本文与引用行均未落到唯一来源；I5 "≤1 call/interface/cycle" 只声明了律，没给出违约处置。
- 建议: 加一句裁决：caller（StoreUnit/parent）保证每拍 ≤1，VSQ 侧对第二到达 hard-raise（或升级为 VEC 与 set_can_wb 同形），cite StoreUnit §1.2 的发射侧限速为来源。

### F-21. "R2" 符号二义：ADR §8 R2（drain-then-trap）与 ADR §12 R2（credit 无 parent FF）在本文裸名混用
- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:28/:142/:302
- 证据: L142 "**R2 drain-then-trap**…"；L302 "| **R2** — the PSQ owns `PSQCredits`; the parent reads it, no parent FF |"。
- 建议: 裸 R2/R3/R4 一律加 § 前缀（§8 R2 / §12 R2），沿用 B.3 ADR 标注约定。

### F-22. §2 `barrier` 行 "sets `barrier` and CLEARS both" 措辞失准；payload 字段 Reset 列 "—" 未说明
- 严重度: Editorial
- 类别: 3
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:82；对照 :79-81
- 证据: L82 "`enq_alloc` **sets `barrier` and CLEARS both at the admission edge**"（该行两字段中 barrier 是 set，"both" 只能指 barrier_processed，或指相邻行的 clear 集合）。
- 建议: 改为 "sets `barrier` from the payload and clears `barrier_processed`"；Reset "—" 统一注 "n/a — born defined at the admission carve (§3.1 #2)"。

### F-23. §0 自称 "§9.2"（Variant B 无 §9）；preamble 角色标签 "Body:" 非模板集合
- 严重度: Editorial
- 类别: 8
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:15/:5
- 证据: L15 "this file's §0/§§ structure and **§9.2** follow that declaration"；L5 "**Body:** LSQv2_PhysicalStoreQueue_SubBlock_Spec.md"。
- 建议: 改 cite 实际节（§5 Simplifications/§9→N/A）；"Body:" 改 "Body spec:" 或并入 Sibling/Parent 行，保持模板角色语法。

### F-24. `set_can_wb` 发射形状两处措辞不一："ONE VEC CALL" vs "fire `set_can_wb(tid, vsq_id)` per retired entry"
- 严重度: Editorial
- 类别: 6
- 位置: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:48；对照 :137
- 证据: L48 "ONE VEC CALL per cycle, vec of `vsq_id`s"；L137 "Fire `set_can_wb(tid, vsq_id)` per retired entry"。
- 建议: §3.2 #1b 改为 "collect the pass's retired ids, fire ONE `set_can_wb(tid, vec)`"，避免被读成逐 entry 多次调用（与 I5 冲突）。
