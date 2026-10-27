## 覆盖范围与总体评价

- 评审范围：`LSQv2_LSQParentCL_SubBlock_Spec.md` 第 118–323 行（§3 Functionalities / §4 Timing / §5 Simplifications / §6 Test Obligations / §7 v1 Delta / §8 Open Items）。逐行通读，未读 `reviews/`、`status.md`、`plans/`、`pymtl3/` 代码；跨文件仅点状 Grep 子块 §1/§3 以核对职责归属。
- 结构符合性：章节编号符合模板 Appendix A 条目 5/8（Variant B：§5 Simplifications、§6 Test Obligations、§7 v1 Delta、§8 Open Items）；§4.1 的 CL 五层映射本身写法合规（Layer 5 为唯一 `state_*` 改写点）。
- 主要问题集中在三处：(1) 时序层——`recovering` 窗口清除周期在 §4.2/§4.4/§6 三处互相矛盾，且 `state_tlb_walk_epoch` 的 "post-mark latch" 与 Layer-5 FF 不可同时成立；(2) 职责划界——Parent 大量复述子块算法（PSQ cancel 算术、NSQ/frontier 谓词、StoreUnit rsv clear），并已被证明漂移（§8 仍写 "two-argument call"、`reserve_credits` 上界与 PSQ §1.1 冲突）；(3) 冗余——同一条 admission conjunction 在 §3.1/§3.6/§7/§8/§6 至少 6 处出现，§8 全部条目 CLOSED 却逐条重抄 §3。
- 统计：35 条发现（Blocker 6 / Major 16 / Minor 9 / Editorial 4）。§3 多数条目缺 per-cycle 宽度上限与"同周期多请求竞争同一资源"的仲裁式，§6 部分格子已变成第二规范源。

---

### F-01. reserve_credits 每周期调用预算与配对上界：Parent 与 PSQ 直接冲突

- 严重度: Blocker
- 类别: 2, 5
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:125 / §3.1；:218 / §3.6 rule 2
- 证据:
  > `reserve_credits` 调用 —— **keyed by `vsq_id`: `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`**
  > the dispatch-edge draw and the NSQ-promotion-edge draw (§3.6 rule 2) share this ONE balance — `reserve_credits`'s "two-call decrement" is reconciled here … two edges, one balance, no overdraft
- 问题: Parent 声明每周期可递交 `≤ StoreInsertPorts`（ADR 0043 §20 G-46 确认 `StoreInsertPorts = 4`）个 pair，并且 dispatch 边与 promotion 边各自 "through the PSQ reserve_credits call"；但 PSQ §1.1 声明 `reserve_credits` 为 `(tid, [(vsq_id, nsLsElem)] ≤ 2)`、"**ONE VEC CALL per cycle, up to 2 pairs**"。最坏 bundle `{16,2,2,2}` = 4 pair 再加 promotion 边 = 5 pair，超出子块声明的 2；而若真的发两次调用，`free_credits` 作为子块 Layer-5 FF 在同一周期只能落一次 decrement（后写覆盖），必然丢一次扣减。Parent 只reconcile 了"顺序/竞争"，没有规定"两条边合并成一次调用、上界取 `StoreInsertPorts + 1`"，按文本实现会破坏 §6 自己要求的 `free_credits ≥ 0`。
- 建议: 在 §3.1 #2 唯一落点写明：每周期至多一次 `reserve_credits` 调用，payload 为 dispatch 边与 promotion 边的 pair 并集，上界显式写作 `≤ StoreInsertPorts + 1`；删除 §3.6 rule 2 中"通过 reserve_credits 调用"的第二次调用叙述，改为"并入本次调用"。PSQ §1.1 的 `≤ 2` 必须由本文件（调用方/wiring owner）驱动统一修订，不可两边各自表述。

### F-02. 头寸优先只约束 vector store，scalar store 仍可饿死 parked head；liveness 界未闭合

- 严重度: Major
- 类别: 5, 1
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:125 / §3.1 #2；:216 / §3.6 rule 0；:222 / §3.6 rule 6
- 证据:
  > **store uop:** … a newly-dispatched vector store is admitted **only when the NSQ is empty OR what its own take would LEAVE still covers the parked head's promotion**
  > this conjunct only guarantees no younger arrival is admitted ahead of that claim (the bound is stated as an argument, not measured)
- 问题: rule 0 的 head-priority term 只写在 "Vector variant (E4a)" 的 store uop 条目下，而 §3.1 #1 明确 scalar store 也从同一个 `free_credits` 池取 2（`nsLsElem = 2`，仅 shortfall 时 stall 自己的 scalar IQ）。持续 2-credit 的 scalar 流可把 `avail` 长期压在 16 以下，parked head 永不 promote——§3.6 rule 6/§4.4 声称的"bounded by the drain rate, not by arrivals"因此不成立，而这正是 `[g-P11]` 要关闭的死锁类。同时"the bound is stated as an argument, not measured"使 liveness 界既无规范式也无测试义务（§6 只有 `test_nsq_park_promote.py` 的 vector 侧负例）。
- 建议: 把 head-priority term 从"vector 专属"改为对所有从 `avail` 取 credit 的 admission（scalar+vector）生效，或在 §3.6 rule 0 显式给出 scalar 流不致饿死 head 的证明前提并加进 §6；唯一来源应为 §3.6 rule 0，§3.1 #2/§4.4/§8 只引用。

### F-03. 同一条 admission/stall 规则在 6+ 处复述且措辞已漂移

- 严重度: Major
- 类别: 6, 1
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:125, 127, 212, 214, 216, 219 / §3.1 #2、§3.6
- 证据:
  > stall ⇔ `VSQ-full ∨ ¬(NSQ-empty ∨ avail − its_takes ≥ head.nsLsElem) ∨ (avail < nsLsElem ∧ NSQ-full)`（:125 与 :219 各一份，逐字）
  > When the PSQ's `free_credits` cannot admit a vector store uop's worst case (`free_credits < nsLsElem`, read combinationally — R2)（:212）
- 问题: 完整合取式与它的 negation 同时出现在 §3.1 #2、§3.6 rule 0、rule 3、`[g-P11]` 段、§7、§8，§6 两处再抄一遍；而 §3.6 preamble（:212）用的是**原始计数器** `free_credits < nsLsElem`，与 running `avail` 版本不一致（正是 G-27 判为错误的旧形式）；§3.1 #2 末尾的 "§20 G-13 participation" 条目（:127）零规范内容，只是自我说明"This item is the admission-conjunction home, not the formula home"。
- 建议: 唯一来源定为 §3.1 #2（合取式与其 negation 同处给出），§3.6 rule 0/3、§7、§8 一律改为指针；修正 :212 的 park 触发条件为 running `avail`；删除 :127 的空条目或并入 :126。

### F-04. Parent 正文规定 Dispatch 的内部集成方式

- 严重度: Minor
- 类别: 2, 6
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:122 / §3.1 #1
- 证据:
  > Dispatch computes the pair after IQ allocation returns the local index — ADR 0033's returning `iq_dispatch`, integrated — and puts it on the insert ports
- 问题: "integrated"（改造 `iq_dispatch` 为返回值式）是 Dispatch/IQ 侧的实现决策，写在 LSQ Parent 的 §3 里形成跨文件重复规范；Parent 只需声明 insert payload 必须携带 `{cluster_id, iq_local_id}`。
- 建议: 本文件只保留"ports carry `{cluster_id, iq_local_id}`；parent stores it on the uop record；W1e echo 由此有源"，把 Dispatch 侧改造要求的唯一来源交给 Dispatch spec / ADR 0033。

### F-05. squash fan-out 缺 per-cycle 宽度上限，且 recovering 窗口内第二个 squash 未定义

- 严重度: Major
- 类别: 3, 8
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:131–133, 149–163, 251 / §3.2、§4.2
- 证据:
  > the parent writes the mark to **every** child **in the same pass**（:133）
  > During that (single) recovering window: inserts NACK (`rdy()` false), execute/commit calls are buffered（:251）
- 问题: §3.2 的 12+ 行 fan-out 是 Parent 的核心功能，却没有任何 per-cycle 宽度/调用数上限（模板 Appendix C #4 要求每个 §3 功能给出 caller、trigger、per-cycle width limit、resume point）；只有 row 7c 单独给出 `≤ VLQSize`。同时 §4.2 只规定 insert/execute/commit 在 recovering 窗口的行为，未规定"窗口内再来一个 `ic_squash`"或"mark pass 与 commit/retire 同周期"时的丢弃/合并/排队规则。
- 建议: 在 §3.2 开头补一句 per-pass 调用预算（每 callee ≤1 次、总 ≤ child 数、无多步 resume），并在 §4.2 增加"recovering 窗口内 `ic_squash` 到达"的处理规则；同周期 squash↔commit 竞争见 F-26。

### F-06. Parent 复述 PSQ cancel 算术，并已出现漂移（"two-argument call"）

- 严重度: Major
- 类别: 6, 1
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:153 / §3.2 order 3；:306 / §8 [g-20]；:283 / §6
- 证据:
  > STA'd uop returns `+1` per allocated entry … **PLUS the latched residual psLsElem_latched[vsq_id] − k**（:153）
  > No parent action beyond fanning out the two-argument call.（:306）
- 问题: order 3 一格把 PSQ §3.7 的三分支 credit 计算（含 `sta_nsLsElem`/`psLsElem_latched` 键、zero-participation 特例）整段搬进 Parent，并声明"the parent only fans the call out"；同一算术在 §6 `test_squash_fanout.py` 再抄一遍。漂移已发生：§8 [g-20] 称该 callee 为 "two-argument call"，而 §3.2/§6 的 ruled payload 是 4 参 range 形式 `(tid, boundary_rob_idx, vsq_snap, include)`（PSQ §1.1 亦为 4 参）。
- 建议: Parent 侧唯一保留 payload 形状与"parent 不做 credit 算术"两句，其余计算删除并指向 PSQ §3.7；§6 的对应断言改为"断言 payload 字段/ arity"，credit 数值断言归 PSQ §6 `test_redirect_clean.py`。修正 :306 的 "two-argument"。

### F-07. LRQ held slot 的第二阶段 free 无 W-row、无 liveness 兜底

- 严重度: Major
- 类别: 5, 3
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:141, 157 / §3.2 order 5
- 证据:
  > **its slot stays out of the FreeList until that response has landed and been matched-and-dropped** — it enters LQSupport's free mask on that later edge, never on this one
- 问题: order 5 声明两阶段释放，但本 §（fan-out contract 的落点）只定义第一阶段（mark）；"that later edge"由哪条 W-row 承载、若 translate response 永不落地（被 parent 丢弃/被 squash 吞掉）slot 如何回收，均无规则，形成 slot 泄漏的死状态。
- 建议: 在 §3.2 order 5 明确第二阶段的路径（引用具体 W-row 号）与 liveness 规则（response 到达即 free，或恢复窗口内强制 drop-and-free）；若该规则属于 LRQ/LQSupport，Parent 只保留指针。

### F-08. "order N" 命名与 parallel mark 语义冲突

- 严重度: Minor
- 类别: 9, 1
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:131, 133, 149, 165 / §3.2
- 证据:
  > ### 3.2 Squash / redirect fan-out (~~ordered~~ **parallel mark deliveries** …)
  > | Order | Child | Action |（:149）
  > Orders keep their numbers as delivery targets, not as a sequence（:133）
- 问题: 表格列名与全部行名仍叫 "order 1…8b"，且正文反复用"rows 2/3"、"listed after row 8 for numbering only"来自辩；读者/实现者极易把列名当执行序，尤其 §3.2 同时又规定"the clear precedes nothing and follows nothing it can race"（:161）。
- 建议: 将列名改为 `Row`/`Target`，正文统一 `row N`；保留编号仅作 W-引用锚点。

### F-09. `state_redirect_rob_idx` 名称不覆盖其值（含 include bit）

- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:139, 154 / §3.2
- 证据:
  > read the parent's **`state_redirect_rob_idx[tid]`** (§2, §1.2a), whose **value is the boundary ROB slot `rob_idx` plus the include comparison**
- 问题: 单个 `*_rob_idx` 名字承载 `(rob_idx, include)` 两元信息，kill filter 的 `≥`/`>` 判定来源被名字掩盖。
- 建议: 改名为 `state_redirect_boundary`（struct `{rob_idx, include}`），或在 §3.2 注明该 state 是 struct 且字段名。

### F-10. `pop_by_retire_pos` 的权威键不在被声明的 payload 上

- 严重度: Major
- 类别: 3, 4
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:169 / §3.3
- 证据:
  > `commit_loads` → VLQ `pop_by_retire_pos(tid, retire_pos)` (…**advisory watermark** — the authoritative key is youngest `rob_idx`…)
- 问题: 声明的 callee 只有 `(tid, retire_pos)`，正文却宣布权威判定键是 youngest `rob_idx`，并说 `seqnum` 是"never a functional match key"。实现者无法从本段得知 `rob_idx` 如何到达 VLQ（随 payload？VLQ 自查 head？），而这正是 commit 路径的功能规则。
- 建议: 把 `pop_by_retire_pos` 的 payload 补全为实际字段（含 `rob_idx` 或"walk 用 VLQ 自己的 head 记录"），并明确 `retire_pos` 只用于加速/校验；唯一来源：本 §3.3 + VLQ §1.1 二者取一。

### F-11. `state_tlb_walk_epoch` 的 post-mark latch 与 CL 五层不可同时成立

- 严重度: Blocker
- 类别: 10, 1
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:190 / §3.4 carrier (ii)；:246 / §4.1；:257 / §4.3
- 证据:
  > `state_tlb_walk_epoch[tid]`（monotone FF）… **at each TLBI mark, before the entry latches `stale_epoch` — ADR §20 G-30: AT THE MARK**
  > the latch takes the post-mark value, so `level ≠ latch` is false at the re-arm instant（:190）
  > `state_tlb_walk_epoch` … `@update_ff` (Layer 5)（:246）
- 问题: epoch 被 §4.1 归为 Layer-5 FF（本周期末才可见），而 TLBI mark 对子块的 fan-out 发生在同一周期的 `@update_once`（§3.2/§3.4）。因此 LRQ 在 mark 那一拍读到的只能是 **pre-mark** 电平，"latch 取 post-mark 值"不可能成立；除非把 epoch 作为 mark 调用的实参随 payload 传递——那就不再是"LEVEL carrier"，与 M4 的 carrier 声明冲突。
- 建议: 二选一并写进正文：(a) epoch 值作为 `tlbi_inv` 调用的实参（则 §4.1 的 FF 仅作历史/统计，不作为消费源）；或 (b) 明确 re-arm 延迟一拍、latch 取当拍已提交电平，并删除"post-mark value"句。唯一落点：§3.4 carrier (ii) + §4.3 同周期 hazard 表。

### F-12. generation tag 无消费者规则，且响应 payload 未声明 era 字段（测试不可构造）

- 严重度: Blocker
- 类别: 5, 4, 1
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:189, 190 / §3.4；:286 / §6
- 证据:
  > carrying the latched `stale_epoch` on the re-issue as a GENERATION TAG so a response can never be consumed by a pre-invalidation walk（:190）
  > the published datum is the DTLB response itself … which **carries `tlb_hint` as its own field**（:189）
  > a response stamped in the **pre-mark** era is refused against the latched **post-mark** tag（:286）
- 问题: §3.4 同时规定"epoch compare is removed from the wake condition entirely"，却要求 tag 保证 pre-mark 响应不被消费——没有任何一处说明谁比较、比较失败后做什么（丢弃？重发？计数？）。更直接：§6 断言响应必须"stamped in an era"，而本文件声明的 `translate_result` payload 只有 `tlb_hint`，无 era 字段。按文本实现要么保留 doomed response，要么实现一个字段不存在的比较。
- 建议: 若 tag 有效，在 §3.4 carrier (i)/(ii) 补：响应 payload 字段清单含 `tlb_hint` + era，及"era 不匹配 → 丢弃并回 drop 事件"的确定规则（唯一落点 §3.4 + §1.2a 路由行）；若 tag 无效，删除 §6 :286 的该断言并把 `stale_epoch` 判为冗余 state。

### F-13. 五条 frontier 的判定谓词全部外引，且无 per-cycle 宽度与时序行

- 严重度: Major
- 类别: 4, 8
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:175–193 / §3.4；:259–266 / §4.4
- 证据:
  > the address-visibility condition is stated at Block I18 / PSQ §3.8 — cited, not restated here（:183）
  > **`drained` is PSQ §3.5's definition (cited, not restated here**（:184）
  > the visibility condition is PSQ §3.8's (cited, not restated here — including the `sta_done` conjunct)（:185）
- 问题: 本表自称是 five frontiers 的 "publication home"，但 5 条谓词一条都不在本文（全部外引 Block I18 / PSQ §3.5 / §3.8 / VSQ §3.2 #1b），而相邻的 adjudication 叙述占了绝大多数篇幅；§4.4 也没有 frontier 计算的时序行，正文未给这些每周期 prefix walk 的宽度上限（`VSQSize` 按 tier 可达 480，另加 §3.2 7c 的 `≤ VLQSize` 并行比较与 :126 的 `ls_insts[]` popcount，全部同周期）。
- 建议: 在 §3.4 增加一张最小判定式表（每行一条 frontier 的布尔式，含 `sta_done`/`drained`/`barrier_processed` 合取），并在 §4.4/§4.1 标注每周期宽度上限与是否允许分步；外引只留出处，不留空白。

### F-14. "`psLsElem > 0` excludes, `psLsElem = 0` carves out" 方向写反

- 严重度: Major
- 类别: 3
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:195 / §3.4
- 证据:
  > **RULED: `psLsElem > 0` excludes, `psLsElem = 0` carves out** — the same object-level quantity in its two directions
- 问题: 紧随其后的解释是"`psLsElem = 0` 者被 drop from candidate sets / drained 读 TRUE"，即 `>0` 才是纳入、`=0` 才是排除；被标为 RULED 的那一句把两个方向对调，字面实现会把有 store bytes 的 entry 全部排除、把 zero-participation placeholder 当作候选（frontier 直接失能）。
- 建议: 改写为 "RULED: `psLsElem = 0` is excluded from the candidate sets and reads `drained` TRUE; `psLsElem > 0` is a normal candidate"，并保留后一句"SETTLED 不可反读"的警告。

### F-15. `data_ready` 关键限定的权威等级：本文说是 Block 的推断，§8 说已 RULED

- 严重度: Major
- 类别: 1, 4
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:187 / §3.4；:314 / §8 [g-L11]
- 证据:
  > the ADR names the frontier, the fold and the wake, but **not** the "(with store bytes)" restriction, the settled escape or the no-barrier-clause rationale — those three are **Block's stated inference**（:187）
  > the **`data_ready_frontier`** publication row states its definition, producer, sole consumer `C_FF`, the dropped `drain` disjunct, the settled escape, the no-barrier-clause rationale（:314）
- 问题: 同一行内容一处自认"ADR 未裁、由 Block 推断"（并引 "Block's fixlog item 3"，属变更史而非规范），另一处（§8）当作已裁规则登记。规范来源不明时，实现者无法判断这三项限定是必需还是可省。
- 建议: 由本文件（publication home）把三项限定正式写入 §3.4 的判定式（见 F-13）并删除"inference/fixlog"叙述；§8 [g-L11] 仅留指针。

### F-16. `retire_ready` 的 barrier clause 被同格自认为无作用对象

- 严重度: Minor
- 类别: 7, 6
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:186 / §3.4
- 证据:
  > **Under the carve-out this clause has no candidate to act on** (a placeholder never enters the set), so it is **subsumed, not contradicted**
- 问题: 同一格先加 PAR-11 barrier clause，再用 BLK-1 carve-out 说明它永远不触发；保留一条永真/无效的规范条款会诱导实现者写出冗余门（并被后续评审反复追问）。
- 建议: 删除该 clause 句，改为一句历史说明（或直接删）：placeholder 的保护只来自 candidate-set 排除 + VSQ walk 自身的 `executed = barrier_processed`。

### F-17. §3.4 残留 v1 术语：`update_next_cycle` = "PSQ head popped this cycle"

- 严重度: Minor
- 类别: 9, 6
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:173 / §3.4
- 证据:
  > Constraints (v1, retained): `M(s.commit_stores) < U(bc_contribution)` … `update_next_cycle` = PSQ head popped this cycle.
- 问题: v2 的 drain 是 per-uop link-list（§3.2 row 3、§3.4 drain row 均用 "whole cflow link list drained + freed"），"PSQ head popped" 是 v1 head-pop 词汇，且未说明 `update_next_cycle` 与哪个 v2 事件（`uop_drained`/W20）等价。
- 建议: 用 v2 事件重定义 `update_next_cycle`（= 本周期存在 W20 `uop_drained` 事件），或删除该行并在 §1.3 的 bc 字段表中给出定义。

### F-18. breaker 与 sticky+ack 单负载端口直接冲突；三个 RAW fire site 无内部仲裁

- 严重度: Blocker
- 类别: 1, 5
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:199–208 / §3.5
- 证据:
  > **one payload register + RAW/RAR class-pending bits**（:199）
  > 5. ADR 0003's frozen sticky+ack port is untouched; nothing is ever silently lost.
  > 6. … the arbiter treats `breaker` as its own class, exempt from violation class-pending — it forwards without waiting on violation ordering（:206）
- 问题: 端口只有一个 payload 寄存器 + class-pending 位。RAW 已 pending 未 ack 时 breaker 到达：要么覆盖 pending RAW（违反 rule 5"从不静默丢失"），要么被 hold（违反 rule 6"不等待 violation ordering"）——两条规则直接冲突。此外 :204 自陈有三个 RAW fire site（STA-s1 + PSQ 两个，经 W4/W4b），§3.5 只规定 "Same-cycle priority RAW > RAR"，未规定同一周期多个 RAW 候选谁胜出（选择结果决定 squash boundary 与 StoreSet 训练对象）。
- 建议: 给 breaker 单列一条优先级与保持规则（例如：breaker 与 violation 互斥，breaker 只在 violation 无 pending 时呈现，否则 held 且记 breaker-pending bit；或为 breaker 规定更高优先级并显式说明 RAW 被 re-assert 的路径），并补 RAW 类内部的 oldest-anchor 选择规则。唯一落点 §3.5。

### F-19. §3.5 rule 6 与其后 RULED 段落逐字重复

- 严重度: Editorial
- 类别: 6
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:206, 208 / §3.5
- 证据:
  > The `violation_signal` kind vocabulary is `{raw_nuke, rar_flush_after, breaker}`（:206 与 :208 各一次，完全相同）
- 问题: 同一段内两次给出同一词表、同一"StoreSet does not train"、同一"own class exempt from class-pending"，后者只是把 rule 4/6 重新宣布一遍。
- 建议: 删除 :208 中与 rule 4/6 重复的分句，仅保留 breaker 的路由事实（W8 form、anchor、Commit 接收方）。

### F-20. `NSQSize = 16` 计数单位不闭合，且常量在四处写死

- 严重度: Major
- 类别: 3, 6
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:220 / §3.6 #4；:291 / §6；:301 / §8；:322 / §8
- 证据:
  > the admission conjunction (§3.1 #2) needs the NSQ to take **one maximal uop's park**, and a uop's worst case is `MaxFlowNum`
  > **Block §2.2 is the single source of the value** (its constant rule); this row states it so the parent's own NSQ state … is readable without a cross-file lookup（:220）
- 问题: rule 5 说 NSQ 槽位是 uop 的 STA/STD 记录（per-uop），而 sizing 论据用"一个最大 uop 的 cflow 数"来推 `NSQSize = MaxFlowNum`：若槽按 uop 计，容纳"one maximal uop's park"只需 1 槽；若按 cflow 计则与 rule 5 矛盾。实现者无法判断 `state_nsq` 的索引单位。同时同一常量在 §6/§8 各写一遍，与本行自声明的"Block §2.2 单源"冲突。
- 建议: 在 §3.6 #4 明确 `NSQSize` 计数单位（槽 = parked uop 还是 parked cflow）并给出与该单位自洽的推导（例如"容纳 StoreInsertPorts 个并发 park"）；数值只留 Block §2.2 + 一处指针，删除 :291/:301/:322 的重复数值（改为 `NSQSize` 由 Block §2.2 决定的断言）。

### F-21. pending table 的记录主体自相矛盾：load-only/`lq_idx`/`VLQSize` vs `insert_store` 也写记录

- 严重度: Blocker
- 类别: 1, 5
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:228, 229, 230 / §3.7
- 证据:
  > one live record per in-flight load uop, `lq_idx`-indexed, bounded by `VLQSize`（:228）
  > **The latch site (W18a): the `insert_load`/`insert_store` edge.** On each accepted insert the parent writes the record（:229）
  > StoreUnit's `amo_rec`/`sc_rec` reach is the same record.（:230）
- 问题: 数组按 `lq_idx` 索引、界为 `VLQSize`、语义为"每 in-flight load uop 一条"，但 latch site 明写 store insert 也写记录，且 StoreUnit（其记录在子块侧按 `vsq_id` 键，见 StoreUnit §2 `sc_rec[vsq_id]`/`amo_rec[vsq_id]`）要"reach the same record"。store 侧没有 `lq_idx`，因此要么越界/键不存在，要么 `VLQSize` 的容量断言（及 §3.2 row 7c 的 `≤ VLQSize` walk 界）失效。按文本无法构造。
- 建议: 三选一并写清：(a) 表只承载 load 记录，store 侧需要的 `sq_snap/ss_dep` 由 store insert 直接随 payload/子块状态给出，则删除 :229 的 `insert_store` 与 :230 的 StoreUnit reach 句；(b) 双键表（`lq_idx` + `vsq_id` 两区），则容量与 squash filter 必须同时覆盖两区；(c) 以 `rob_idx` 为键。唯一落点：§3.7 #1/#2，§3.2 row 7c 与 §6 随之引用。

### F-22. `amo_sq_phys_idx` 双写源、无仲裁规则，且被归为 Layer-5 提交

- 严重度: Major
- 类别: 5, 10
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:229 / §3.7 #2；:246 / §4.1
- 证据:
  > W1a allocates the SQ half **first**, and the SQ half's VSQ id is **written back as `amo_sq_phys_idx` by the store's own insert**
- 问题: 同一记录的 `amo_sq_phys_idx` 由 load insert（建记录）与 store insert（回填）两个源写入；`state_pending_lq` 被 §4.1 归入 `@update_ff` 唯一改写点，同一周期两个写源对同一数组元素没有"多写源仲裁规则"（模板 Appendix C #3 明确要求）。若 AMO 的 L/S 两半在同一 dispatch bundle 内，回填目标记录本周期尚未提交。
- 建议: 在 §3.7 #2 规定单写源形式（例如 load insert 一次性把 L/S 两半的 pair 结果写入本记录，store insert 不写），或显式给出同周期多写的优先级/合并规则，并说明 `pending_*` 阶段的承载方式。

### F-23. "scalar and the vector path alike" 与 LoadUnit §3.3 #1 的载荷划分冲突

- 严重度: Major
- 类别: 2, 6
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:230 / §3.7 #3；:289 / §6
- 证据:
  > LoadUnit §3.3 #1's per-uop ordering gate reads `sq_snap`/`ss_dep`/`aq_class`/`strictly_ordered`/`pc` — **for the scalar and the vector path alike**
- 问题: LoadUnit §3.3 #1（:307）裁定"SCALAR marks ride the `execute_load` payload，the VECTOR twin's marks ride the parent's pending table"，且其 §1.1 的 `execute_load` payload 已列出这些字段。Parent 宣称 scalar 也走表读，等于给同一 datum 造两个源（并已在两处漂移）；§6 :289 又照抄 Parent 的错误版本。
- 建议: 把唯一来源让给 LoadUnit §3.3 #1 的 half-split，Parent §3.7 #3 改为"vector path 由本表提供；scalar path 见 LoadUnit §3.3 #1（不经本表）"，并同步修正 §6。

### F-24. g-V5 标题句与其自设边界相反，且 §3.7 #7 / §8 双写同一裁定

- 严重度: Minor
- 类别: 3, 6
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:234 / §3.7 #7；:313 / §8 [g-V5]
- 证据:
  > The operand tuple `(tid, rob_idx, uop_idx, operands)` rides the **Q-5′ dispatch-latched pending table** … **identity rides the table, operand VALUES ride the execute port**
- 问题: 同一句内先说整个 tuple（含 `operands`）走表，再更正为只走 identity；该"更正 + 警告"在 §3.7 #7 与 §8 [g-V5] 各写一份，两处措辞已不同（§8 版本多出 `g-L15`/Block bullet 叙述）。
- 建议: 标题句直接写 "(tid, rob_idx, uop_idx) identity + `mb_index` rides the table; operand values ride the execute port"；裁定文本唯一留在 §3.7 #7，§8 只留 CLOSED 指针。

### F-25. `recovering` 清除周期三处互相矛盾（同拍 / 次拍 / mark 后次拍 re-admit）

- 严重度: Blocker
- 类别: 1, 10
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:128, 246, 251, 265, 285
- 证据:
  > inserts are admitted only while `state_recovery[tid] is None`（:128）
  > `state_recovery`'s `recovering` condition … `@update_ff` (Layer 5)（:246）
  > **`state_recovery[tid]` clears the cycle the marks are written — marks written ⇒ `recovering` clears.**（:251）
  > `recovering` clears the next cycle and dispatch resumes（:265）
  > inserts NACK while `recovering`; re-admitted the cycle after the mark pass（:285）
- 问题: §4.2 说 mark 写出的同一拍 recovering 即清除；§4.4 与 §6 说下一拍清除、下一拍重新 admit。§3.1 #3 的 admission 门与 §4.1 的 Layer-5 FF 归属使这两种读法不能同时成立（同一 FF 在同一周期被"置位"又被"清除"是双写；而若 recovering 永不为真，则 §3.1 #3 的门与 §6 的 NACK 断言都不成立）。
- 建议: 定为一种：mark pass 于周期 T 在 `@update_once` 发出，`state_recovery` 于 T 末 FF 置位、T+1 末清除（即 T+1 全程 NACK，T+2 起重新 admit），并在 §4.2/§4.4/§6 三处统一改写；唯一来源为 §4.2，其余引用。

### F-26. "buffered and applied after recovery" 未定深度，且未定 mark 之后是否重新判定

- 严重度: Major
- 类别: 5, 3
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:251 / §4.2
- 证据:
  > During that (single) recovering window: inserts NACK (`rdy()` false), execute/commit calls are buffered and applied after recovery, responses are applied normally.
- 问题: (1) 缓冲深度、溢出行为、是否按 tid 分流均未定义；(2) 按文本"applied"意味着一个被本轮 mark 判为 logically dead 的 entry 仍会被 buffered `commit_stores`/`store_complete` 应用（子块的 mark 在自身 edge 生效，parent 无任何"应用前重测 mark"的规则），存在对已 squash entry 的 retire/ack 路径。这正是评审要点里"与 squash/commit 的竞争"。
- 建议: 在 §4.2 规定：缓冲为每 callee 深度 1（与单拍窗口一致），溢出即 hard raise；且 buffered commit/execute 在应用前必须按 §3.2 的 boundary range 重测，落在被 mark 范围内的调用 drop 并回报（明确 drop 是否触发 `fu_real_complete` 类补偿）。

### F-27. §4.3 残留 "recovery FSM advances"，与 §4.2 已删除的 FSM 冲突

- 严重度: Minor
- 类别: 1, 6
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:257 / §4.3；对照 :251
- 证据:
  > `@update_ff` (children commit, **recovery FSM advances**, status latches)
- 问题: §4.2 宣布 multi-step squash phase / `LQ_R`/`SQ_R` 步骤序列已 STRUCK，§4.3 仍以未划删除线的正文形式声明存在一个"recovery FSM"在推进；§7 也已把它改称 "mark-pass recovery condition"。
- 建议: §4.3 改为 "`state_recovery`（单拍窗口）advance"，或删除该短语。

### F-28. ROB-head 相关规则分散三处且互不引用；§5 的 out-of-scope 例外写入子块规则

- 严重度: Minor
- 类别: 6, 3
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:169, 188, 273, 274
- 证据:
  > | `rob_head` (a rob_idx) | LoadUnit C_SO wake | … (v1 `nonSpecInstReady` analog — no new mechanism)（:188）
  > `nonSpecInstReady(rob_idx)` routes to the VSQ placeholder（:169）
  > The parent performs no data-path computation…（:273）；an IO/device … load's cflow waits in the LRQ until its instruction is the ROB head（:274）
- 问题: `rob_head` 与 `nonSpecInstReady` 是否同一发布信号未说明（前者 wake SO load，后者 set `barrier_processed`）；§5 又在"out of scope"条目里代 LRQ 叙述 head-gated 选择规则，使"ROB head 判定"在 §3.3/§3.4/§5 三处各有部分规则而无唯一来源。另 :273 的"no data-path computation"与 §3.1 :126 的 `ls_insts[]` popcount、§3.4 的 prefix walk 未划界。
- 建议: §3.4 `rob_head` 行注明"即 §3.3 `nonSpecInstReady` 的同一 rob_idx 发布（或不同，分别列出）"；§5 :274 只保留"MMIO/IO 排序由 LRQ head-gate 实现，Parent 不建模总线副作用"，把规则交回 LRQ；:273 明确"status/credit 派生不算 data-path"。

### F-29. §6 测试格变成第二规范源，大量重抄 §1.2b/§3 正文

- 严重度: Major
- 类别: 6, 8
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:282, 286, 291 / §6
- 证据:
  > **W4b owns BOTH PSQ-side RAW fires — site 2 (promotion) and site 3 (the §3.9 deferred fire)** … **the `visibility` and `retire_ready` frontier rows both name `sta_done`**, and a **pre-STA** store HOLDS both（:291）
  > `data_ready`: assert the frontier advances when the covering store's last PSQ cflow becomes `dataValid`…（:286）
- 问题: `test_wrow_census.py` 一格承载了 W2 的 10 字段清单、W4a/W4b 归属、`NSQSize=16`、five-frontier 集合、`sta_done` conjunct 等规范性内容；§3.4/§1.2b 一旦修订，本格必然漂移（本文件已有多处实证漂移）。§6 的可判定性本身尚可（多数格给了具体驱动序列与断言点），问题在职责而非可测性。
- 建议: §6 每格只写"驱动场景 + 断言点 + 引用规则号（§3.x #n）"，把字段/归属/常量清单的唯一来源留在 §1.2b/§3；census 测试保留为纯结构核对（行集合相等、无重号）。

### F-30. §6 义务表不完整：§8 裁定的 frontier-monotone 测试与 §3.4 的 ring assert 均未登记

- 严重度: Major
- 类别: 5, 8
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:322 / §8；:179 / §3.4
- 证据:
  > **`g-21`** (`test_frontier_monotone.py` — accepted as the obligation; **this file now publishes five frontiers, so the obligation's scope is five**, §3.4's preamble)（:322）
  > **ASSERT [ring-distance-non-alias]:** every surviving reference's dispatch-to-dealloc span < `VSQSize`.（:179）
- 问题: `test_frontier_monotone.py` 被裁定为本文件的义务，却不在 §6 表中（§6 11 行里没有该文件）；§3.4 的 `[ring-distance-non-alias]` 是"assert with residual"，本文既无对应测试行，也未说明该 assert 由 VSQ §6 承载还是本文件承载。按模板 Appendix A #8，§6 是测试义务登记处。
- 建议: 在 §6 增加 `test_frontier_monotone.py`（5 条 frontier 单调 + I19 re-base）一行；在 §3.4 Lemma 处补一句"该 assert 的测试义务位于 VSQ §6 / 本 §6（择一）"，避免无主断言。

### F-31. §8 全部条目 CLOSED，却逐条复述 §3 规则，名实不符

- 严重度: Major
- 类别: 7, 6
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:297–323 / §8
- 证据:
  > **[g-P11 — CLOSED: RULED 2026-10-07 (head priority on freed credits).]** A newly-dispatched vector store is admitted **only when the NSQ is empty OR the parked head's promotion fits this cycle** — the admission conjunction (§3.1 #2) gains …（:317）
- 问题: §8 没有任何 open item，但每条 CLOSED 项都把 §3 的规则重述一遍（[g-P11] ≈ §3.6 rule 0；[g-20] ≈ §3.2 order 3；[g-P10] ≈ §3.4 carrier (ii)；[g-7] ≈ §3.4 :173），篇幅与 §3 相当，并携带至少两处与正文不一致的残留（:306 "two-argument call"、:313 tuple 标题句）。这不是"open items"而是第二份裁决档案，与 §7 的 v1 Delta 亦大面积重叠。
- 建议: §8 收缩为纯登记表：`[id] — CLOSED by ADR §x — 规则落点 §y`，删除所有规则复述；确有未决者（如 :303 的 DTLB 信号名 documentation debt）单独列为 open，并给出归属文件。

### F-32. 规范正文被变更史叙述占据，违反模板质量门槛

- 严重度: Major
- 类别: 8
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:122, 125, 190, 214, 306（代表）
- 证据:
  > The former "1 PSQCredit / `nsLsElem = 1`" text predated R4 and contradicted Block §6.4/§6.5（:122）
  > ~~(no within-bundle subtraction window; A-6's fix direction subsumed)~~ — **STRIKEN (ADR §20 G-27)**（:125）
  > **The "PSQ/ORB" half of this consumer column is STRUCK**: … was describing a mechanism that does not exist（:190）
- 问题: 模板 Appendix C #1 要求"仅凭本文即可实现"，#12 要求"no change-history narrative"。当前 §3–§8 的主体是 adjudication 叙述（STRUCK/SUPERSEDED/pre-ruling/PAR-n/[g-n] 编号）+ 删除线，规范性内容埋在其间；删除线在纯文本实现流程中不可机读，"哪一条是现行规则"需读者自行推断（F-14/F-21/F-23 等即为此类推断的失败例）。
- 建议: 分两步：现行规则以肯定句写于 §3（含判定式、per-cycle 限制、仲裁），历史与裁决依据整体移到 §7（v1 Delta / ruling log）；§3 内只保留 ADR 编号指针，不再嵌入删除线段落。

### F-33. §6 把计划文档当作规范次序来源

- 严重度: Minor
- 类别: 4
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:281 / §6
- 证据:
  > | `test_walking_skeleton.py` | **first**: … (bring-up step 1 of the plan §1.3) |
- 问题: 用"the plan §1.3"决定测试顺序，而计划文档不属于规范集；测试目录 `pymtl3/o3-block-tests/LSQv2_LSQParent/` 下当前尚无这些文件（本单元只核对目录存在性，不读代码），顺序要求应自包含。
- 建议: 删除对 plan 的引用，改为本文内声明依赖顺序（如"walking skeleton 为其余各测试的前置"）。

### F-34. 裸 `§N` 指代歧义与残句

- 严重度: Editorial
- 类别: 4
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:214, 301 / §3.6、§8
- 证据:
  > **The bound (the flag's option-(b) debt, now discharged):** under §6's in-order promotion the head promotes within a **bounded window**（:214）
  > **RULED by ADR §17 …: `NSQSize = MaxFlowNum` = 16**, does not scale down. Applied at §3.6 #4 (§8 in separate rows below)（:301）
- 问题: :214 的 "§6" 实指 §3.6 rule 2（本文 §6 是 Test Obligations，:165 的裸 "§6" 就按此解），读者会误找测试义务；:301 的 "(§8 in separate rows below)" 是残句，未说明指向哪一行。
- 建议: :214 改为 "§3.6 rule 2"；:301 删除残句或改为具体行号。

### F-35. §8 的 flag-id 簿记自相矛盾

- 严重度: Editorial
- 类别: 3
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:315 / §8
- 证据:
  > **This is the one place in this file where a W-row was owed but no flag recorded it** — the register has no id for it and none is allocated. *(The family-P index it would have taken — `g-P8` — was free at that pass; it has since been **superseded by `g-P10`**, the id this file allocates below.)*
- 问题: 既称"未分配 id"，又称该 id 已被 `g-P10` "supersede"，且 `g-P10` 并非 `g-P8` 的替代；三句互相拉扯，对实现无任何作用。
- 建议: 删除该括注，只保留"此边由 `W4b` 承载，无 flag id"。
