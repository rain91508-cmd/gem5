# S4 — LSQv2 PhysicalStoreQueue：§4 Timing / §5 Simplifications / §6 Test Obligations / §7 v1 Delta / §8 Open Items

## 覆盖范围与总体评价

- 范围：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` 第 290–408 行（§4 时序表 + intra-pass 顺序、§5 简化与 out-of-scope、§6 十一条测试义务、§7 v1 Delta 与两张 ruling→§ 映射表、§8 十五条 tombstone）。§3 仅作 Grep 点状核对（§3.4 walker、§3.7 mark、§3.8 frontier/walk bound、§3.9 epoch）；跨文件核对 `LSQv2_Block_Spec.md` §2.4/§2.6/§3.1/§8。
- 总体判断：**§4 与 §5/§6/§7/§8 之间不是"表述粗糙"，而是存在四处会直接产出错误实现的规则冲突**（部分分配 run 的 frontier 真空、`redirect_clean` mark 生效拍、`is_frag1` 三种立场、`set_can_wb` 的 sole-setter 断言与 §3.4 walker 互斥）。
- 结构问题严重：§7 标题为 v1 Delta，但 2/3 篇幅是与主规范 §8 同构的 ADR 追溯矩阵；§8 名义 Open Items 实际 0 条 open、15 条裁决史，并夹带两条"留给下一次 consolidated pass"的未成行动。
- 五层 CL 映射：§4 未给出 Layer Mapping 表（模板 §4.1）与 Critical Paths（§4.2/4.3/4.4 结构缺失），intra-pass 顺序把 CalleeIfcCL 入口当作同拍 state 改写步骤，且把 `@update_ff` 排在第 (9) 步，与 Appendix B.1 的 ff-before-once 直接抵触。
- 共 23 条：Blocker 4、Major 12、Minor 5、Editorial 2。

---

### F-01. M6 分拍 call 的部分分配中间态无任何 frontier 持留判据
- 严重度: Blocker
- 类别: 1 / 5 / 10
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:294 (§4 `write_addr` row) / :191 (§3.4 `cflow-resident`) / :264 (§3.8 walk stopper list) / :266–268 (§3.8 三条 frontier) / :330 (§6 G-1 义务)
- 证据:
  > §4:294 "the uop-granular effects (credit release, … `sta_done` set, …) land on the **first** call, so `sta_done` precedes the uop's full residency"
  > §3.8:264 stopper 只有 "a pre-STA holder (`sta_done = 0`), an entry with an ORB-resident or stale/Nacked cflow, an entry whose RAW check is still in flight, or a barrier placeholder"
  > §6:330 "drive a `psLsElem`-call `write_addr` run to `k < psLsElem` calls … a cancel may land between two calls of the run"
- 问题: `cflow-resident` / `raw_check_complete` / `st_addr_ready` / `visibility` 都是"对已 linked 的 cflow 求全称"，而 M6 使 run 长达 `psLsElem`（最大 16）拍；第 1 拍后 `sta_done=1` 且已到的 1 个 cflow 全部 PSQ-resident，三条 frontier 同时放行，§194–198 与 §269 所防的" younger load 的 RAW registration 在 stale memory 上释放"对剩余 15 个 cflow 原样复现。§6:330 证明该中间态可达，但没有任何一处给出"run 完成"判据。
- 建议: 唯一规范来源落在 §3.4 的 `cflow-resident` 定义（并在 §3.8:264 的 stopper 列表加同一条目）：增加合取 "该 `vsq_id` 已到达的 cflow 数 == `psLsElem_latched[vsq_id]`"；§4:294 只保留延迟数值。§6 增补一条非 cancel 的正向义务：驱动 16-call vector store 在第 k<16 拍停住，断言 `visibility`/`st_addr_ready`/`retire_ready` 三者均不放行。

### F-02. `redirect_clean` mark 的生效拍三处互相矛盾
- 严重度: Blocker
- 类别: 1 / 10
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:299 (§4) / :256 (§3.7) / :47 (§1.1) / :330–331 (§6)
- 证据:
  > §4:299 "`redirect_clean` (the **MARK**) → entries cancel-marked (logical death) … | the mark lands next cycle (recovery, VSQ §3.3)"
  > §3.7:256 "the marked entry's LOGICAL DEATH IS IMMEDIATE: this pass applies the cancel's field-clears"
  > §6:331 "the mark lands in one cycle and makes the marked entries logically dead at it"
- 问题: 同一条 mark 被同时写成"本拍生效"与"下一拍生效"，而 §4:305 又把 `redirect_clean` 列为 intra-pass 第 (1) 步、排在第 (2) 步 drain engine 之前——三处结论不同。可实现后果：被 cancel 的 cflow 在本拍是否仍被 §3.5 cursor 发出 `dcache_store_pa_req`、frontier walk 本拍是否已跳过它，均不可判定。
- 建议: 以 §3.7:256（本拍生效，与 intra-pass (1)→(2)→(6) 顺序自洽）为唯一来源；删除 §4:299 的 "the mark lands next cycle"，改为"`redirect_clean` 的 mark 于 intra-pass 第 (1) 步生效；物理 free 与 credit 于后续拍异步落地"；§6:331 同步删掉 "in one cycle"。

### F-03. store `translate_req` 上的 `is_frag1` 在本段内留有三种互斥立场
- 严重度: Blocker
- 类别: 1 / 2 / 6
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:311 (§5) / :328 (§6 test_drain) / :332 (§6 test_stale_nack) / :359 (§7 R4 row) / :374 (§7 G-9 row)
- 证据:
  > §5:311 "the initial cross-line pair's two requests still carry M5's LINE INDEX on the tag (StoreUnit §1.2/§3.1 #3)"
  > §6:328 "a store `translate_req` presents the cross-line LINE INDEX instead, asserted in `test_stale_nack.py`"
  > §6:332 "assert the re-issue presents `is_frag1 = 0`, uniformly with the §3.5 drain request, and that no `line_idx` field exists"
  > §7:359 "on a store `translate_req` the bit is the cross-line line index … the `translate_req` tag carries it"; §7:374 "STRUCK (G-31 — the field is DELETED)"
- 问题: 同一张 §7 表内 R4 行与 G-9 行给出相反的 tag 语义；§6 两个测试文件按两种语义各写一条断言，必有一测恒失败。§0:9 与 §1.3:67、§2:126 已把 line index 用法整体废止（"the M5/§20 G-9 line-index use is superseded"），§5/§6/§7 的残留是漂移而非有效规则。
- 建议: 删除 §5:311 的 "initial cross-line pair … carry M5's LINE INDEX" 从句、§6:328 的 scoped-to-drain 例外子句、§7:359 行内的 line-index 括注；`translate_req` 的 `is_frag1` 语义唯一来源归 StoreUnit §1.2/§3.1，本文件只在 §1.3 声明自己那一条 re-issue 的取值（现文已正确），不再代父裁决。

### F-04. §6 对 `set_can_wb` 的 sole-setter 断言与 §3.4 的 walker 直接冲突
- 严重度: Blocker
- 类别: 1 / 6
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:327 (§6 test_retire_mark) / :188 (§3.4) / :132 (§2 `canWB`) / :46 (§1.1) / :297 (§4)
- 证据:
  > §6:327 "`set_can_wb` sets exactly the uop's linked entries; sole-setter audit (no other writer)"
  > §3.4:188 "the vec call above **seeds** `canWB` on each `link_head`; a background scanner — the walker … sets `canWB` on `link_next` (one hop)"
- 问题: §3.4/§1.1/§2 一致规定 callee 只写 link head、`canWB` 的第二写者就是本结构的 walker；§6 却要求"精确置位全部 linked entries"且"无其他写者"。按正文实现，该测试必然失败；反之按测试实现则 §3.4 的 F6-5 transport 裁决作废。
- 建议: 改写 §6:327 为两条可判定断言："callee 只置 `link_head[vsq_id]` 一位"、"`canWB` 的写者集合恰为 {`set_can_wb` head-mark, walker, drain pop, §3.1 reallocation clear}"；`canWB` 唯一性的规范来源保留在 §2:132。

### F-05. `canWB` walker 的节拍与延迟完全未定义
- 严重度: Major
- 类别: 3 / 5
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:188 (§3.4) / :305 (§4 intra-pass) / :297 (§4 表)
- 证据:
  > §3.4:188 "one hop per scan pass, with no queue and no ordering state beyond the per-entry flag … the walker runs on its own schedule"
  > §4:297 "`set_can_wb` (N) → `canWB` visible | edge N"
- 问题: "scan pass" 的每拍次数/覆盖范围没有声明，§4 既无该 walker 的 latency row，intra-pass 九步里也没有它的位置（它与 §3.5 drain cursor、§3.7 cancel clear 都读写同一批 ctrl 位）。多 cflow uop 从 head-mark 到末位 cflow 可 drain 的实际延迟在 1..∞ 之间自由取值。
- 建议: 在 §4 表补一行 "`set_can_wb` head-mark → 第 k 个 link 节点的 `canWB`：⌈k / hops-per-pass⌉ 拍，hops-per-pass = `PSQSize+ORBSize` 单遍扫描（与 §3.5 cursor 同拍序）"，并把 walker 作为显式步骤插入 §4:305 的顺序中（建议紧邻 (2) drain engine 之前）；唯一来源落 §3.4:188，§4 只报数值。

### F-06. intra-pass 顺序把 Layer-1 入口当作同拍 state 改写，且 `@update_ff` 排序与 B.1 相反
- 严重度: Major
- 类别: 8 / 10 / 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:305 (§4) / :297 (§4)
- 证据:
  > §4:305 "Intra-pass order (`@update_once`, det=1): (1) `redirect_clean`; … (5) `set_can_wb`; (6) frontier-fact walks on **post-write state**, registered at edge; (7) `forward_query` evaluation on **committed state** …; (9) `@update_ff`"
  > 模板 B.1: Layer 1 只 "Buffer request into `pending_*`"；Layer 2–4 "Read committed `state_*`"；`@update_ff` 在同一个 sim_tick 内 **runs before** `@update_once`
- 问题: (1)(2)(3)(4)(5) 全是 CalleeIfcCL 入口，被列为顺序改写步骤；同一段又同时声明 (6) 读 "post-write state"、(7) 读 "committed state"，两套读域并存而无判据（例如同一拍到达的 `write_addr` 是否对本拍 `forward_query` 可见，直接决定 forward hit/miss）。`@update_ff` 被排为第 (9) 步，与 B.1 的 ff-before-once 顺序冲突。`det=1` 未定义。
- 建议: 将 §4:305 重写为模板 §4.1/§4.3 两张表：Layer-1 入口只标 "buffer into pending_*"；显式声明 (6)/(7) 各自的读域（建议 (6) 读本拍 pending+committed 合并视图并注明，(7) 只读 committed，并写出"同拍新到 cflow 不参与本拍 forward 匹配"这一可见性规则）；`@update_ff` 移出顺序表并在表下注明其相对位置；`det=1` 改为一句可读的确定性声明或删除。

### F-07. `retire_ready` 的 latency row 归属错误且少算一拍
- 严重度: Major
- 类别: 10 / 2
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:303 (§4) / :260 (§3.8) / :333 (§6)
- 证据:
  > §4:303 "`retire_ready` … → the VSQ retire gate | the pointer registers one cycle behind the fact's change … the VSQ walk reads it at its next pass"
  > §3.8:260 "the five ordering frontiers … are VSQ-id prefix pointers per thread, **published by the parent**; this structure produces the per-VSQ-entry facts"
  > §6:333 "assert the pointer's value is the oldest LIVE VSQ entry failing the AND, and that the PSQ exposes only the per-entry facts (it does not compute the pointer)"
- 问题: PSQ 侧事实本身要到 edge 才 committed，parent 再计算并寄存该 pointer，VSQ walk 读取——总链路至少 2 拍，而本行把它记成本结构的一处 "one cycle"。该 row 的 subject 也不是本结构的输出，属越界声明。
- 建议: 从 §4 删除该行（或改为 "per-entry fact change → parent-published `retire_ready` 可见：parent 一拍；VSQ walk 消费：其下一 pass——归 Block §3.6/§2.6 与 VSQ §3.2 唯一来源"），跨结构 pointer 的数值只在主规范记一处。

### F-08. ORB 晋升 → `C_SMF` waiter 重查询的时序链在 §4 中被压缩掉一拍
- 严重度: Major
- 类别: 10 / 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:302 (§4) / :305 (§4 intra-pass (7)(8)) / :313 (§5) / :296 (§4 forward row)
- 证据:
  > §4:302 "ORB promote-or-drain → the `C_SMF` waiter's re-query sees the entry | the frontier facts register one cycle behind the event (§3.6/§3.8)"
  > §4:305 "(7) `forward_query` evaluation on committed state → response register; (8) ORB promotion/swap …"
- 问题: promotion 发生在同拍第 (8) 步、query 求值在第 (7) 步，故 N 拍的晋升最早只能被 N+1 拍的 query 读到、响应在 N+2 才可读；§4:302 的 "one cycle" 与 §4:296 的 "N+1 (load s3)" 相加后实际为两拍，实现者按任一行都会得到不同的唤醒拍数。
- 建议: 把该行拆成 "promotion 事件 → frontier facts 可见：1 拍" 与 "被唤醒的 `C_SMF` 重查询 → hit 响应：唤醒拍 +1"，并在 §4 注明唤醒由 parent 的 frontier 变化发出（唯一来源 §3.6/§3.8 + 主规范 §3.6 发布表）。

### F-09. 本结构直接改写 VSQ 的 `entries[i].link_head`，无 transport、无时序、无仲裁
- 严重度: Major
- 类别: 8 / 10 / 4
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:294 (§4) / :79 (§1.2) / :155 (§3.1) / :370 (§7)
- 证据:
  > §4:294 "the uop-granular effects (… **the VSQ entry's `link_head` write**) land on the **first** call"
  > §7:370 "the VSQ entry's `link_head` WRITTEN here at the first `write_addr`"
  > §1.2:79 "the `link_head` FIELD is the VSQ entry's … so no second copy is kept"
- 问题: 别的结构拥有该 FF，本结构却在自己的 Layer 2–4 写它——违反 CL 单结构单写者纪律；§4 只给了一个拍点（"first call"），没有说明是 CallerIfcCL 调用、还是 parent 转写，VSQ 与 squash 路径谁先看到该字段、与本结构同拍读 `link_head`（§3.4 head-mark、§3.5 cursor）用哪个版本，全部未定。§6 也无对应义务。
- 建议: 若确需本结构做该写，则在 §1.3 CallerIfcCL Outputs 增加一条显式端口（`set_link_head(tid, vsq_id, entry_id)`）并在 §4 给出延迟与 VSQ 侧可见拍；否则把写权归还 VSQ（由 `write_addr` 的首拍返回值在 VSQ §3.1 落地）。唯一来源应落在 §1.3 + VSQ 侧，§4/§7 只引用。

### F-10. §8 关于 ORB 尺寸约束的陈述与主规范 §2.6 矛盾，且引用了不存在的本文件 §2.6
- 严重度: Major
- 类别: 2 / 4
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:394 (§8 `[g-2]`)
- 证据:
  > :394 "**The only liveness constraint is §2.6's per-uop `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum`**, and it holds at every tier (parity 80 ≥ 16; minimal 24 ≥ 22 — the §20 G-46 override)"
  > Block §2.6:255 "**`PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)` — the DISPATCH-BUNDLE bound (ADR §20 G-27), which strictly dominates the per-uop bound above** … parity `80 ≥ 16 + 2·3 = 22`"
- 问题: "唯一 liveness 约束"漏掉了严格支配它的 bundle bound（正是它决定 22），而 "24 ≥ 22" 是 bundle 的数值却被写成 per-uop 的检查（per-uop 应为 24 ≥ 16）。照 §8 实现 config sweep 会接受 `PSQSize=16/ORBSize=4`（pool 20）并在一个 bundle 内把 `free_credits` 打成负值——主规范 §2.6:255 明确记录了该失败。另外本文件没有 §2.6，"§2.6" 未标 Block 前缀，是自指悬空。
- 建议: 参数/约束的唯一来源归主规范 §2.4/§2.6；本行删除"only liveness constraint"的裁决语，改为"尺寸与约束见 Block §2.6（含 per-uop 与 dispatch-bundle 两条，后者严格支配）"。§0:29 已声明 "no local constants"，与此一致。

### F-11. `bc_free_sq_entries` 公式在本文件双写且丢失 vector 限定
- 严重度: Major
- 类别: 6 / 2
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:342 (§7) / :397 (§8 `[g-7]`) / Block §3.1:321、§8:828
- 证据:
  > :342 "`bc_free_sq_entries` is RULED (ADR §19 `g-7`): `min(VSQ-free, floor(free_credits / 2))`, computed by the parent"
  > :397 "This file's §1.2/§3.5 export `stores_to_wb` and name the quantity — **nothing here derives its value**"
  > Block §8:828 "… `min(VSQ-free, floor(free_credits / 2))` — **scalar = exactly 2, vector = `flowNum` up to `MaxFlowNum`**; over-publish absorbed by NSQ"
- 问题: 两处（§7/§8）重复发布该公式，且都省掉主规范给出的"仅对标量成立、vector 按 flowNum、超发布由 NSQ 吸收"限定；按本文件文本，16-cflow 的 vector store 会被按 2 credits/uop 过度发布 8 倍。§8 又自称"此处不推导该值"，与 §7 的推导式陈述自相矛盾。
- 建议: 删除 §7:342 后半句与 §8 `[g-7]` 条目的公式，只保留"该 quantity 由 parent 计算并发布，见 Block §3.1 `bc_contribution` / §8 g-7 行"。唯一来源：主规范 §3.1。

### F-12. frontier walk 的 bound/stop/resume 在 §5 与 §3.8 近乎逐字双写
- 严重度: Major
- 类别: 6 / 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:315 (§5) / :264 (§3.8)
- 证据:
  > §5:315 "it starts at the frontier's current position, **stops at the first entry that does not advance it** …, examines **at most the entries in `[current pointer, first non-advancing entry)` (≤ `VSQSize`)**, and never re-scans … **the resume state is the frontier pointer itself** (monotone … re-based only by the I19 min-rule on squash)"
  > §3.8:264 同一段的完整版（另含 cancel-MARKED 的 skip term）
- 问题: 同一规则两处正文并存且已不等价——§3.8 含 ADR §20 G-42 的 "marked entry never a stopper" skip term，§5 的重述没有；实现者读 §5 会得到与 §3.8 不同的 stopper 集合。§5 还夹带 "review R3 `F-17` … STRUCK on both counts … VLQ §5 is no longer an unbounded-walk citation" 的裁决史。
- 建议: §5 该条收缩为一句简化声明（"单一 CL 模型：frontier 以单遍前缀推进，bound/stop/resume 见 §3.8"），规则唯一来源固定 §3.8；删除 §5 的复述段与裁决史。

### F-13. §7 的两张 ruling→§ 映射表与主规范 §8 同构双写，已发生实质漂移
- 严重度: Major
- 类别: 6 / 8 / 2
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:345–390 (§7) / :336–343 (§7 正文) / Block §8:754–828
- 证据:
  > :352 "**R1 AMENDED (§13 R5)** — … | §0 …; §1.2 …; §3.4 …; §4 (the `retire_ready` latency row); §6 …"
  > :389 "**`g-V4-adjacent`** — SUPERSEDED on the port question by ADR §20's `W4a`/`W4b` reconciliation …"
  > Block §8:754/792 亦各有一行 R1 AMENDED / §14 G-1 的 "where stated" 映射
- 问题: §7 名义 "v1 Delta (what this retires)"，实际 46 行里只有 6 条是 v1 退役陈述，其余是 ADR 追溯矩阵，且与主规范 §8 的对应行重复维护（W4a/W4b、G-9/G-31、g-7、G-42 都在两处）。漂移已经发生：见 F-03（R4 行 vs G-9 行）、F-11（g-7 行）。追溯矩阵属于 review/登记册性质，不是实现规则。
- 建议: 保留 §7 的 6 条 v1 退役陈述；把两张映射表整体移出规范正文（并入 reviews 的登记册或主规范 §8 单一处），本文件只留一行"本结构适用的 ruling 清单见 Block §8"。若必须保留，至少删除与主规范重复的行并声明主规范为唯一来源。

### F-14. §8 "Open Items" 无一条 open，且把未成行动伪装为 CLOSED
- 严重度: Major
- 类别: 4 / 8 / 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:392–408 (§8)
- 证据:
  > :406 "**[PSQ-17 / `[g-22]`] — CLOSED by ADR §14 F1-B** … Register action, for the next consolidated pass: record the collision and the tombstone"
  > :408 "**[g-21] — STRUCK (false at HEAD, and the id is double-booked)** … register action for the next consolidated pass: record the collision and keep the parent's monotonicity meaning"
- 问题: 15 条全部 CLOSED/STRUCK，本节对实现者零信息；同时 406/408 各自仍要求"下一次 consolidated pass 做登记"，这是未完成的动作却挂在 CLOSED 标题下。多条还内嵌对 ADR 的评价性叙述（:395 "**That is false.**"；:403 "the conflict's origin was ADR §17's own sentence"），属裁决史占据正文。
- 建议: 整节改写为真正的 Open Items 清单；已闭合者连同其裁决叙述移入 reviews 登记册，两条"register action"若未执行就留在 open 列表内并写明归属与判据。删除 :395/:403/:405 的历史口吻。

### F-15. §7 以"Replaces"引用已删除的 v1 文件及其 § 编号
- 严重度: Major
- 类别: 4 / 9
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:338 (§7) / Block §8:695
- 证据:
  > :338 "**Replaces `SQStoreCL_SubBlock_Spec.md` §3.4 (forwarding), §3.5 (commit/`canWB` walk data-side), §3.6 (write engine/drain)**"
  > Block §8:695 "`SQStoreCL_SubBlock_Spec.md` | **deleted** — split into VSQ / PSQ / StoreUnit"
- 问题: 被引用的文件既不在 `docs/block_spec_cl/` 中、又被主规范判为 deleted，"Replaces 其 §3.4/3.5/3.6" 的退役边界无法核对；§7 其余各条（F-59/F-60/F-62/Q21/Q38/H10/C1-9/C1-10a）同样是悬空的评审轮次 id。
- 建议: 改为就地一句话列出被取代的 v1 行为（ forwarding 的三拍 VA 匹配、`state_sq_canWB` 数组、Sbuffer write engine），并只在必要时给出归档路径；§6 中的 "supersedes H10/C1-9's single-wide-call form" 等 id 全部删除。

### F-16. §6 多数条目复述 §3/§5 正文而非陈述可判定观测
- 严重度: Major
- 类别: 6 / 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:324 / :328 / :334 / :333 (§6)
- 证据:
  > :324 "assert `byte_lanes` precedes `data` and every call carries `tid` … **this supersedes H10/C1-9's single-wide-call form**"
  > :328 "the drain stays at 0 because `dcache_store_pa_req` carries its own `phys_addr`, `dcache_store_resp` is FIFO'd and each cross-line entry has its own `in_flight` (§5)"
  > :334 "conservation across **exactly four** mutators … no double-decrement/double-increment path"
- 问题: 测试表里塞规范论证（:328 直接重述 §5 的安全性证明，正是它造成 F-03 漂移）；"assert NO `uq`/`uq_pending` state exists **anywhere**" 判定域超出本 block；"exactly four mutators" 未给出 census 机制（如何在一套测试里判"恰为四个"）。§3 声称的关键不变量中，walk bound（§3.8:264）、forward 的同拍可见性（F-06）、`link_head` 写入（F-09）都无对应义务。
- 建议: §6 每条只留"驱动 + 可观测断言 + 期望值"，把理由与 supersession 叙述删回 §3；为 mutator census 定义机制（例如统计 `free_credits` 写点的 instrumentation 列表）；补上 walk-bound、partial-run（F-01）、walker 传播（F-05）三项义务。

### F-17. `test_mark_drain.py` 与 `test_redirect_clean.py` 的 G-42 义务重复
- 严重度: Minor
- 类别: 7 / 6
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:330 / :331 (§6)
- 证据:
  > :330 "assert the counter does NOT move at the mark and moves as the frees land"
  > :331 "conservation: `free_credits` moves **with** the slot frees, never at the mark, and store dispatch resumes once the frees land … eventual-free liveness for every marked entry"
- 问题: 同一条 §20 G-42 守恒断言在两个文件各写一遍，措辞不同、判据相同，后续修订必然只改一处。
- 建议: 合并——mark 的即时生效/异步物理 free 归 `test_mark_drain.py`（保留 eventual-free liveness），credit 数值守恒归 `test_redirect_clean.py`，另一方仅交叉引用。

### F-18. §4 时序表不完备：多处 §3 声明的时序无对应行
- 严重度: Minor
- 类别: 3 / 8
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:292–303 (§4) 对照 :188/:215/:245/:277/:283 (§3)
- 问题: 表中缺 (a) `canWB` walker 传播（F-05）；(b) `translate_req` re-issue 与 `tlb_txn` slot 的 alloc-at-issue→match-and-drop-free 生命周期（§1.1/§3.9 声明为跨拍）；(c) `uop_drained` 边的发射拍与 VSQ FREE 的先后；(d) `stale_count`/`has_stale` 导出对 parent `tlbi_sync_comp` 聚合的可见拍（§3.9:287 声明为组合导出但 §4 无行）；(e) 五个 frontier 各自的 per-cycle walk 宽度（§3.8:264 只给单一 bound）。
- 建议: 按模板 §4.2 补齐五行，每行只写数值与 §3 出处；不可判定者进 §8 作为真正的 open item。

### F-19. §4 未按模板给出 CL Layer Mapping / Phase Ordering / Critical Paths 三个小节
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:290–305 (§4) / 模板 §4.1–§4.4、Appendix C 第 6 项
- 问题: 现有 §4 只有一张裸 latency 表加一段 intra-pass 文字，无 §4.1 层级映射表、无 §4.3 同拍危险规则小节、无 §4.4 critical path。Appendix C 明确要求"同拍危险规则在 §4.3 显式"，F-06 的读域歧义正因此无处安放。
- 建议: 保留现有表为 §4.2，新增 §4.1（Layer 1/2–4/5 与 §3.x 各站点映射）与 §4.3（把 :305 的顺序纳入并注明读写版本 + 多写者仲裁），§4.4 列出 `forward_query` 单遍匹配与 frontier walk 两条关键路径。

### F-20. 同一 ruling id `§20 G-18` 在本段与 §3.8 指两件事，且其 assert 无测试义务
- 严重度: Minor
- 类别: 9 / 5
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:310 (§5) / :262 (§3.8)
- 证据:
  > §5:310 "**(ADR §20 G-18: the key is the VSQ's `(n+2)`-bit serial number; this structure reads the export, never a local table.)**"
  > §3.8:262 "**Lemma R/V — ring-distance non-alias (ASSERT WITH RESIDUAL, ADR §20 G-18 …)** … **ASSERT [ring-distance-non-alias]:** every surviving reference's dispatch-to-dealloc span < `VSQSize`"
- 问题: 一个 id 被用作两处不同命题（age key 宽度 / ring-distance 断言），术语追溯失效；且 §3.8 声明本节的比较"依赖该 assert"并保留 named residual，而 §6 十一条义务与 §8 都没有把该 assert 落成可执行测试（只出现在 §3.8 正文）。
- 建议: §5:310 的括注改引 §3.8 或删除（宽度唯一来源应为 Block §2.2 的 `VsIdxW` 行）；在 §6 `test_frontiers.py` 增一条 [ring-distance-non-alias] 义务或明确它由 VSQ §8 的 residual 登记承担。

### F-21. §4 对 `xlate_epoch` 的"读 committed state"声明与同拍 handler 顺序矛盾
- 严重度: Minor
- 类别: 10 / 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:294 (§4) / :43 (§1.1) / :277 (§3.9) / :243 (§3.9)
- 证据:
  > §4:294 "The slot's `xlate_epoch` is stored on the entry in its own call (per-entry state, §2), so §3.9's handler and the F1-B re-fire read it from committed state rather than from a pipeline-latent value"
  > §3.9:277 "and rewrites the entry's stored `xlate_epoch` with the new epoch … the write that makes the §14 G-1/F1-B once-per-(cflow, epoch) rules evaluable from the entry's own state"
- 问题: 写入按 Layer 5 在 edge 提交，而 §3.9 handler 与 §3.6 的 fire 都排在同一 @update_once 内（intra-pass (8)），同拍读 committed 只能读到旧 epoch；本行断言的"读到 committed 而非 pipeline-latent 值"恰好描述了它读不到的那一拍。
- 建议: 在 §4:294 改为 "`xlate_epoch` 于 edge N+1 可见；§3.9/§3.6 的比较读取 edge 值，同拍改写不自读"，并在 §3.9 注明 once-per-(cflow, epoch) 判定用的是上一拍 committed epoch。

### F-22. §6 表头声明的测试目录不存在，且引用了未声明的测试文件
- 严重度: Minor
- 类别: 3 / 8
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:320 (§6 标题) / :328
- 证据:
  > :320 "## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_PhysicalStoreQueue/`"
  > :328 "(cross-structure with `test_r4_retire_vs_free.py`)"
- 问题: 实际仓库只有 `pymtl3/o3-block-tests/LSQv2/`（`conftest.py`、`pytest.ini` + 扁平 test 文件），既无 `LSQv2_PhysicalStoreQueue/` 也无子目录约定；11 个义务文件的目标位置未定，`test_r4_retire_vs_free.py` 不在本表且未标归属文件，按字面创建会落在 collection 路径之外。
- 建议: 与主规范 §7 的测试目录约定统一后改写本节标题（若沿用 `o3-block-tests/LSQv2/` 扁平结构则直接改路径）；cross-assert 目标一律写成 `<spec-file> §6 <file>::<case>` 形式。

### F-23. §4 latency 记号与术语在本段内不一致
- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:294 / :297 / :300
- 问题: 同一表内混用 "edge N / N+1"（:294/:295）与 "edge N"（:297），前者可解、后者无定义；:294 用 "The **slot**'s `xlate_epoch`" 而 §2/§3.9 称之为 entry ctrl 字段；:300 的 "≥ 2 cycles" 未说起点是 mark 拍还是 re-issue 拍。
- 建议: 统一为 "issue cycle N → 可见 N+1"；slot/entry 用词对齐 §2；:300 写明端点（mark 拍 = 第 0 拍）。

### F-24. §5 的 UnalignQueue 条目 Markdown 结构破损、规则藏在多层 strike 之后
- 严重度: Editorial
- 类别: 8
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:311
- 问题: 该行叠加了三层 supersession（M5 → G-9 → G-31）且粗体标记不闭合，渲染后 strike/加粗错位；当前有效规则只能从 "the entry-driven retry re-issue (§1.3/§3.9) presents `is_frag1 = 0`" 这一从句恢复，与 "Do not widen the drain to carry the bit"（已无对象）混排。
- 建议: 在 F-03 的删除动作之后，把该条重写为三句：删除 UQ / cross-line = 两个普通 cflow / 两侧 `is_frag1` 恒为 0（并只留 §1.3 的引用）；strike 与 supersession 记录移入 reviews 登记册。
