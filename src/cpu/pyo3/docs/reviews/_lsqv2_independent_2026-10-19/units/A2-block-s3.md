# A2 — LSQv2_Block_Spec.md §3（278–446 行）外部端口契约独立评审

## 覆盖范围与总体评价

- 逐行通读 `LSQv2_Block_Spec.md:278–446`：§3 前言（280/282）、§3.1 冻结端口普查表（284–329，28 个端口行）、§3.2 E1（331–335）、§3.3 E2（337–339）、§3.4 E3（341–343）、§3.5 E4(a)/(d)/(b)/(c)（345–415，含 `VecLSQUop` 15 字段与向量执行端口 2 行）、§3.6 自由接口（417–439）、§3.7 权威序（441–443）。登记规范性陈述约 160 条（30 个端口行、15 个 payload 字段、4 条 dispatch 断言、§3.6 的 5 个 frontier + 10 条内部条款）。
- 点状核对且**干净**的方面：`translate_req` 字段序与 `translate_result` 八字段顺序与 `DTLBProbeCL_SubBlock_Spec.md:42/§1.6(88)` 完全一致；`ReqTagW` 公式与 §2:143 一致；`VLoadPorts`/`VStoreAddrPorts`/`VStoreDataPorts`/`DcacheReadPorts`/`DcacheWritePorts`/`LoadPorts`/`storeAddrPorts`/`storeDataPorts`/`MaxFlowNum`/`NsLsElemW`/`ElemIdxW`/`VStdEntries`/`ResponseBufferDepth` 在 §2 均有唯一宽度/参数 home（未见 §3 内本地 `ceil(log2())` 定义）；`W13`/`W14`/`W19b`/`W4` 在 Parent §1.2b 存在。
- 总体判断：**不一致且不自包含**。§3 自称"端口普查/唯一契约来源"，却在同一节内把签名权威下放给 LoadUnit/StoreUnit/PSQ §1.1、把内部边登记为边界端口、并至少 3 处对同一端口的语义给出互斥陈述（epoch 消费者、`tlbi_sync_comp` 门控、`squashed` 存废）。端口表缺时序列与 latency rationale，多个端口无上限/无接受-拒绝规则。按文本实现会产出不闭合的 DTLB/snoop/TLBI 三条外部协议。共 35 条发现：Blocker 3、Major 18、Minor 12、Editorial 2。

---

### F-01. §3 同时自称唯一契约来源又把签名权威下放给子块，权威序自相矛盾
- 严重度: Blocker
- 类别: 1, 4, 8
- 位置: LSQv2_Block_Spec.md:280 / §3.1 Frozen v1 ports；LSQv2_Block_Spec.md:288 / §3.1 前言注；:301、:302 / §3.1 表行
- 证据:
  > :280 "Authority order: plan-set R9 > spec-set S3 > this block spec > sub-block specs"
  > :288 "**The exact rows are LoadUnit §1.1 and StoreUnit §1.1 — those are the authorities**; the v1 rows below are retained only to show which callers stay compatible."
  > :301/:302 "PSQ §1.1's row is **authoritative for the signature**"
- 问题: 前言宣布 block spec 高于子块 spec，随后 4 个端口行宣布子块行才是权威，且 :300 记载 "Parent:25 binds the parent to this table **verbatim**"（父块逐字绑定本表）。当 §3.1 的行与 LoadUnit/StoreUnit/PSQ §1.1 不一致时（本评审已在 F-17/F-05 等处发现不一致），文本未提供任何优先级可判定谁胜出。
- 建议: 二选一并写成唯一规则：要么 §3.1 为唯一签名来源、子块只引用不改写（则在 :288/:301/:302 删除 "authoritative" 措辞，改为 "sub-block restates §3.1"）；要么承认 §3 是索引、子块是签名 home（则修改 :280 的权威序，并让 :300 撤销 parent 对本表的 verbatim 绑定）。本节标题与 :280 应指明哪个位置是端口签名的唯一规范来源。

### F-02. `translate_result` 的 epoch 消费者集合与 §3.6 G-7 裁定直接冲突
- 严重度: Blocker
- 类别: 1, 2
- 位置: LSQv2_Block_Spec.md:300 / §3.1 `translate_result` 行；LSQv2_Block_Spec.md:428 / §3.6 "`tlb_walk_done` split"
- 证据:
  > :300 "Its three consumers of record: … **§14 G-1's deferred RAW fire at the PSQ §3.9 fresh epoch-stamped result** (§6.4a step 2 (iii))"
  > :428 "**the store side latches no `stale_epoch` and makes no level comparison** — a stale **store** cflow re-translates from its PSQ/ORB entry on the **mark alone** (PSQ §3.9, **where no epoch compare appears**) … **The latch-and-carrier clause is the LRQ's ALONE**"
- 问题: :300 把 PSQ/RAW 侧列为 epoch 的消费方（"fresh epoch-stamped result"），:428 明令 PSQ §3.9 不出现 epoch 比较、且禁止把该 clause 扩到 store 侧。store 侧到底是否检查响应 epoch，两处文本给出相反答案，直接影响 stale 响应能否被 store 消费。
- 建议: 以 :428（RULED 2026-10-07 + ADR §20 G-10/G-30）为唯一来源；:300 的三消费者列表改为 "E2 classify、LRQ epoch 门（§3.3/§6.7）"，把 deferred RAW fire 的触发条件改写为"由 mark/promotion 事件驱动，不读 epoch"，并显式删除 "epoch-stamped" 定语。

### F-03. `tlbi_sync_comp` 的门控条件在三处被写成三种互斥量
- 严重度: Blocker
- 类别: 1, 10
- 位置: LSQv2_Block_Spec.md:318 / §3.1 `tlbi_sync_comp`；:322 / §3.1 Status reads；:428 / §3.6 G-7 (ii)
- 证据:
  > :318 "`(tid)` — **asserts at zero stale entries across LRQ/PSQ/ORB (§6.7)**"
  > :322 "`stale_count[tid]` … `has_stale[tid]` = `stale_count != 0`; **read by the parent's `tlbi_sync_comp` aggregation**, §6.7"
  > :428 "the **walk-drain aggregation — no outstanding `translate_req` of `tid` unanswered — that feeds `tlbi_sync_comp` is a separate quantity**"
- 问题: 同一输出的置起条件分别是 (a) stale 条目为零、(b) `has_stale` 聚合、(c) 未完成 `translate_req` 为零。三者是不同集合（stale ≠ unanswered）。TB/TLBI 流程依赖该端口判定 TLBI 完成，取错条件即死等或提前宣告完成。
- 建议: 在 :318 给出唯一的合取式（例如 `has_stale[tid]==0 ∧ outstanding_translate[tid]==0`）并把 :428 与 :322 的措辞改为引用 :318；§3.6 :428 不得再声明 walk-drain 单独 "feeds" 该端口。另需声明该输出是脉冲还是电平（见 F-10/F-09）。

### F-04. `write_addr` 被 §3 多处当作关键机制引用，却从未在端口普查登记
- 严重度: Major
- 类别: 4, 7, 8
- 位置: LSQv2_Block_Spec.md:301、:427、:433 / §3.1 `alloc_tlb_txn` 行、§3.6 `retire_ready`/`visibility`
- 证据:
  > :301 "the same edge class as **`write_addr`**, … **the sibling W4 edge**, whose payload PSQ §1.1 owns"
  > :427 "a FENCE / aq-load anchor **never calls `write_addr`**, so `sta_done` stays 0"
  > :433 "**`sta_done` means `write_addr` ran**"
- 问题: §3.1 自称 port census 并登记了同为内部边的 `write_data`(:302) 与 `alloc_tlb_txn`(:301)，却没有 `write_addr` 行（全文件仅 :811 M6 提及其 MULTI-INTERFACE 事实）。五个 frontier 与 `addrValid`/`sta_done` 的定义都建立在这个未登记端口的调用事件上：方向、每周期调用上限、多 STA lane 同时写入同一条目的仲裁全部缺失。
- 建议: 在 §3.1 增加 `write_addr` 行（Dir=in、CalleeIfcCL、per-STA-lane 多接口、bound、payload 指向 PSQ §1.1 但由本行登记存在性），使普查闭合；否则删去 :301 中 "§3.1 is this spec's port census" 的自我声明。

### F-05. §3.5(d) 宣称 "W1 carries all five / 需求已满足"，但父块普查明文规定不存在裸 `W1`
- 严重度: Major
- 类别: 2, 9
- 位置: LSQv2_Block_Spec.md:405 / §3.5(d)；:317 / §3.1 `iq_dispatch_echo`；:367 / `VecLSQUop.entry_id`
- 证据:
  > :405 "W1 is declared in LSQv2_LSQParentCL_SubBlock_Spec.md; … **W1 carries all five**, and … this echo writes to an address the same dispatch edge received"
  > Parent:51 "**there is NO bare `W1`; the W1 set is W1a–W1g**"（W1e = `accept_vec_uop`，W1g = IQ dispatch echo）
- 问题: 本 block spec 用同一个名字 `W1` 指三件事：dispatch→VectorLSQ 的入口（:367 "the W1 reservation echo"）、LSQ→IQ 的写边（:317 "(W1's payload)"）、以及父块的行索引（:405）。父块禁止裸 W1，因此 :405 的"已满足"无法对照任何真实行验证；字段实际分散在 W1e/W1g 两条行上。
- 建议: 把 :317/:367/:403/:405 全部改写成精确行名（`W1g` = `iq_dispatch_echo`、`W1e` = `accept_vec_uop`/`enq_alloc`），并把 :405 的满足性断言改为"W1g 携带 `{cluster_id, iq_local_id, entry_id, mb_index, dest_vec_reg}`"；§3 内禁止再以 `W1` 作为可引用名。

### F-06. 形状字段的"唯一携带者"论断与 MergeBuffer `alloc_slot` 的实际载荷矛盾，形成双载体
- 严重度: Major
- 类别: 1, 6, 2
- 位置: LSQv2_Block_Spec.md:397 / §3.5(a) 形状段；:395 / `old_vd` 段；:392 / `execute_vec_load` 行
- 证据:
  > :397 "**Both ports also carry the uop SHAPE … because nothing else in the design carries it to the two computations that need it**"
  > :392 端口形状集为 `(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)` — 不含 `vma`/`vta`/`sew`/`lmul`/`fof`/`sext`
  > :395 "initialises every remaining element … masked-off with `vma = 0` and tail with `vta = 0` … **ones** for the agnostic cases"
- 问题: (1) `alloc_slot`（MergeBuffer §1.1: `(… sew, eew, vma, vta, vl, vstart, fof, sext, entry_id …)`）已在 dispatch 携带同一批形状字段，"nothing else carries it" 为假，两处的 `vl/vstart/eew` 谁是权威未定；(2) :395 的首次到达初始化需要 `vma/vta`，:413 的 `vl_new` 需要 `fof`，但这些位不在 :392 的形状元组里，M4 的 8 字段元组无法覆盖它所宣称支持的两个计算。
- 建议: 在 :397 修正唯一性论断，写明"MB slot 于 dispatch 携带策略位（`vma/vta/fof/sext/sew`），端口于 issue 携带 slice-shape 8 字段"，并逐字段声明唯一 home；若确认策略位只经 `alloc_slot`，则在 :392 行显式注明 `vma/vta/fof/sext` 故意不载并给出 §3.5(a) 的对应说明位置。

### F-07. `VecLSQUop.entry_id` 是调用入参却定义为"被调方返回值"，形成循环依赖
- 严重度: Major
- 类别: 5
- 位置: LSQv2_Block_Spec.md:367–368 / `VecLSQUop.entry_id`；:295/:296 / §3.1 `insert_load`/`insert_store`
- 证据:
  > :367 "`entry_id: int  # the W1 reservation echo: the uop's ONE VSQ (stores) / VLQ (loads) entry id —`"
  > :367–368 "`same value as the insert_* return; admission is folded into this echo (B-10)`"
  > :295/:296 "`… → lq_idx`" / "`… → sq_idx`"
- 问题: 该字段由调用方放进 payload，而其值由被调方（本 LSQ 的 insert_*）产生；文本未说明 id 的产生者（VLQ/VSQ free-list 的 combinational 返回？）与"payload 已含 id"的先后关系。§3.5(a) 断言 3（:383）与 :401 又要求 `(rob_idx,uop_idx)→(entry_id,uop_idx)` 恰好解析一次，但 entry_id 的来源正是这个循环。
- 建议: 在 :367 明确 entry_id 的产生者与携带路径（推荐：由 `insert_*` 的 ADR-0024 组合返回产生、`VecLSQUop` 中删除该字段，或改称 "echo-back，仅在校验用途上出现"），并声明"调用方在首次 insert 调用时不得已知该 id"。

### F-08. §3.1 把自我声明"非 block-boundary"的内部边登记为边界端口，而 §3.6 宣布内部接口不受契约约束
- 严重度: Major
- 类别: 8, 1
- 位置: LSQv2_Block_Spec.md:280 / §3 前言；:301 / `alloc_tlb_txn`；:302 / `write_data`；:419、:439 / §3.6
- 证据:
  > :280 "Internal LSQ interfaces (`forward_query`, …) are free — **not part of the contract**"
  > :301 "**Internal edge (StoreUnit → PSQ, ADR §20 G-19) — NOT a block-boundary port**, carried here because … §3.1 is this spec's port census"
  > :439 "These may change without an ADR as long as sub-block specs are updated in the same batch"
- 问题: 边界契约（:319/:323 的 `snoop_inv`、:321 `bc_contribution`）与子块间内部边（:301/:302）混列同一张表，而 :301 一边否认边界性一边引用 :280 的普查规则；:439 又允许内部接口"无需 ADR 即可变更"，但 §3.6 里实际承载着 I17/I18 级契约（:425 "A gate that reads a frontier other than the one listed here is a defect"）。哪些行是跨 block 冻结契约、哪些可自由改动，文本无法判定。
- 建议: 把 §3.1 拆成 3.1a "Block-boundary ports"与 3.1b "Registered internal edges (census only, contract lives at the callee spec)"，:301/:302 移入后者并删去 "NOT a block-boundary port" 与普查规则的互相援引；§3.6 的 frontier/消费者表移出"free interfaces"改为独立 §3.x "Published status contract"，并撤销 :439 对其适用。

### F-09. 端口表无时序列，绝大多数端口未声明 registered/combinational，缺 Latency rationale
- 严重度: Major
- 类别: 8, 10
- 位置: LSQv2_Block_Spec.md:293 / §3.1 表头；:390 / §3.5(a) 表头；:301、:320、:322
- 证据:
  > :293 "| Port | Dir | Transport | Signature (condensed) | Bound |"（无 Timing 列）
  > :301 "combinational one-id return"（仅此一列式说明）
  > :324 "ADR 0024 dispatch-time combinational index return"
- 问题: 30 个端口行中只有 3 行顺带说明时序（:301 combinational、:320 combinational、:322 combinational），其余仅靠 Transport 名推断。`insert_load`→`lq_idx` 究竟组合返回还是 1 周期缓冲，只出现在 :324 的 frozens 散文里；父块 Parent §1.1 才说明"CalleeIfcCL buffered、CallerIfcCL 由 `@update_once` 发起"。模板 Appendix B.2/B.3 与 checklist 2 要求每个接口带 timing + `> Latency rationale:`，本节一个都没有。
- 建议: 为两张表增加 `Timing` 列（`registered 1-cycle` / `combinational (same cycle)` / `bc_* registered`），把 :324 的 ADR-0024 组合返回逐行落到 `insert_*` 行；并在 §3.1 末尾按模板补一段整体 latency rationale（谁组合、谁打拍、谁同周期 ack）。

### F-10. 三个响应端口的 Bound 写成 "≥ port width"，只有下界、无上界，且未落 FIFO 深度
- 严重度: Major
- 类别: 3
- 位置: LSQv2_Block_Spec.md:300 / `translate_result`；:308 / `dcache_load_resp` 等三行；:318 / `tlbi_sync_comp`
- 证据:
  > :300 "≥ port width, FIFO'd — one response per outstanding `translate_req` … bounded by the same `DTLBPorts` census (§2.3)"
  > :308 "≥ port width, FIFO'd"
- 问题: "≥ port width" 不是速率约束：接收侧无法据此定形 fan-in 与缓冲。:300 试图用 `DTLBPorts` 兜住，但 `DTLBPorts` 是请求速率而非响应速率（§2.3 :232 自己写明 "bounds the call rate, not the DTLB's own service latency"）；:308 三个 D-Cache 响应端口只写 "≥ port width"，`ResponseBufferDepth` 从未在 §3 出现。脉冲/电平亦未声明。
- 建议: 每个响应端口给出显式上限（如 `≤ DTLBPorts` 响应/cycle、`≤ DcacheReadPorts + DcacheWritePorts` 响应/cycle）并注明溢出/背压行为（stall 发送方 or 丢弃=hard error）；把 `ResponseBufferDepth` 的归属在本行写明；`tlbi_sync_comp` 声明电平或单周期脉冲。

### F-11. execute 类"accept"端口没有接受/拒绝语义；STD 却声称"call stalls"，与 CalleeIfcCL 传输定义冲突
- 严重度: Major
- 类别: 3, 10, 1
- 位置: LSQv2_Block_Spec.md:297、:298、:392、:393 / execute 端口行；:415 / §3.5(c)；:301 / `alloc_tlb_txn`
- 证据:
  > :415 "delivery back-pressure = **the ReadOperand-path call stalls**"
  > :301 "Table full ⇒ no id ⇒ **the caller RETRIES** the TLB transaction"
  > :392 bound "`VLoadPorts`/cycle"（无返回、无拒绝路径）
- 问题: :270 用 "execute_vec_load accept" 作为记录释放触发，但 §3 从未定义 accept 失败会怎样（端口无 ready/返回状态；CalleeIfcCL 依 Appendix B.1 是缓冲入 `pending_*`，不可 stall）。同一节里 `alloc_tlb_txn` 有 no-id+retry 规则、STD 有 "stalls" 规则，三者互不兼容。
- 建议: 在 §3.1 前言或新增 Timing rationale 段落统一声明：execute 类 accept 为无条件（LSQ 必须收下，容量由 dispatch 侧 credit/VLQ 预留保证），并把 :415 的 "call stalls" 改写为可实现的机制（ReadOperand 路径不发起下一次调用 / `vstd` 满则不 accept 的具体握手）；:270 的 "accept" 术语同步定义。

### F-12. `fu_real_complete` 的 `vec[W]` 宽度在契约内写成 "value TBD"，补偿队列位置与深度亦缺
- 严重度: Major
- 类别: 3, 4
- 位置: LSQv2_Block_Spec.md:315 / §3.1 `fu_real_complete`/`fu_early_complete`/`fu_nack`
- 证据:
  > ":315 `vec[W]` of `{valid, cluster_id, iq_local_id}` — one call/cycle … **W = `iq_completion_port_width`, parameter, value TBD**"
  > :315 "one per killed LRQ entry, at the IQ completion-port width per cycle; **the remainder is QUEUED, never dropped**"
- 问题: 端口向量的深度是本 block 对外契约的一部分，TBD 意味着接收侧与发送侧无法独立定形；"remainder is QUEUED" 未说明队列在 LSQ 还是 IQ、容量下界（一次 `kill_cflow` 可点名至 `LRQSize` 条）与仲裁顺序（是否程序序）。`fu_early_complete`/`fu_nack` 的 `[seqnum]` 可选参数亦无取值规则。
- 建议: 在 §3.1 该行给出 W 的确定值或引用 §2 参数 home（并把 `iq_completion_port_width` 登记进 §2.3 端口参数表），补偿队列声明 owner+下界 `≥ LRQSize − W`+排空速率；`[seqnum]` 改为显式两签名并各标用途。

### F-13. `update_next_cycle` 在 Status reads 中登记，但全规范集无任何定义、生产者或消费者
- 严重度: Major
- 类别: 7, 4
- 位置: LSQv2_Block_Spec.md:322 / §3.1 Status reads 行
- 证据:
  > :322 "`free_lq_entries[tid]`, `free_sq_entries[tid]`, `has_stores_to_wb[tid]`, **`update_next_cycle`**, `stale_count[tid]` …"
- 问题: 该行是 §3 对外状态读的唯一登记处，其余四项都在父块 §1.3/IEW 侧有对应物，唯独 `update_next_cycle` 在 LSQv2 全部规范中仅出现这一次，无 tid 参数、无位含义、无消费者。实现者只能猜测或删除，属死端口/未定义术语。
- 建议: 若确有消费者，补 `(tid)` 参数、定义（哪一个结构下一周期变化）、消费者；若无，从 :322 删除该行元素并在 §7 sweep 记录其 retirement，避免与 :324 "v1 dead interfaces stay dead" 清单不一致。

### F-14. VA-probe 端口组（req/resp/PA）登记了签名却无任何流程使用，且与 LoadUnit 声明的归属冲突
- 严重度: Major
- 类别: 7, 2, 5
- 位置: LSQv2_Block_Spec.md:314 / `dcache_va_probe_req`/`dcache_va_probe_pa`；:308 / `dcache_va_probe_resp`；:343 / §3.4
- 证据:
  > :314 "`VAProbeReq(tag, vaddr, memory_type)` / `VAProbePA(tag, paddr, memory_type)` — E3"
  > :308 "`VAProbeResp(tag, hit, data)` … ≥ port width, FIFO'd"
  > :343 "the L1 probe fires regardless; it is VA-indexed and never reaches the bus"
- 问题: 三个端口在 §3 之外不再出现：§5/§6 流程、:343 的 E3 叙述都只说"probe 照发"，未说明由谁驱动 `dcache_va_probe_req`、`VAProbeResp` 命中数据由谁消费、`dcache_va_probe_pa` 与 `dcache_load_pa_req`(:312) 的职责边界（两者都用同一 `tag`）。而 LoadUnit §0 记 ADR 0015："probe channel and its mechanics belong to DTLBProbeCL" — 若 probe 属 DTLB，本 block 不应拥有这 3 个边界端口。
- 建议: 要么把这 3 行标注为 "v1-carried, DTLB-owned alias"（并给出 §3 内的消费者引用），要么删除 `dcache_va_probe_pa` 与 `VAProbeResp` 的 LSQ 归属；同时在 :343 补一句"probe 由 DTLB 发起，LSQ 不驱动该 req"，使端口普查与实际拓扑闭合。

### F-15. `violation_signal` 的 `kind` 取值域未闭合：`breaker` 只在 §3.6 出现，`load_seq` 与 seqnum 禁令冲突
- 严重度: Major
- 类别: 3, 4, 9
- 位置: LSQv2_Block_Spec.md:310 / §3.1 `violation_signal`；:333 / §3.2；:434 / §3.6；:327 / §3.1 后注
- 证据:
  > :310 "`(tid, load_seq, load_pc, load_rob_idx, load_sre_id, kind)` — **`kind` added by E1 (§3.2)**"
  > :333 "`kind='rar_flush_after'` … `kind` defaults to `'raw_nuke'`"
  > :434 "A **`kind=breaker`** presentation carries no class-pending bit — breaker is its own class"
- 问题: 端口行把取值域的定义完全推给 §3.2，而 §3.2 只登记两个值；第三个值 `breaker` 在 §3.6 出现且无任何语义/触发条件/来源描述。另外 `load_seq` 字段无任何用途说明，而 :327 规定 `seqnum` "never a functional match key"，读者无法判断该字段是否允许携带。`violation_ack(tid)`(:306) 是否按类清除（RAW/RAR class-pending 两位）也未定义。
- 建议: 在 :310 直接列出 `kind ∈ {raw_nuke, rar_flush_after, breaker}` 及其含义与产生者（`breaker` 若无 v2 来源则标注 "reserved, never emitted in v2"）；`load_seq` 注明 "frozen-signature echo, checker-only" 或从 v2 载荷移除；在 :306 补 `violation_ack` 的清除粒度（全部类 or 单一类）。

### F-16. `ic_squash` 行自称"端口不变且未增字段"，同句又声明发射携带两个新字段，且 `boundary_pos` 全节无定义
- 严重度: Major
- 类别: 1, 3
- 位置: LSQv2_Block_Spec.md:305 / §3.1 `ic_squash`
- 证据:
  > :305 "`(squashed_num, tid=0, boundary_pos=None)` — **the port is UNCHANGED and gains NO source field**"
  > :305 "the squash emission carries that ROB entry's dispatch-time frontiers **`vsq_snap`/`lq_snap`** (two fields …)"
- 问题: 同一行内"不增字段"与"携带 `vsq_snap`/`lq_snap` 两字段"直接对撞；`boundary_pos` 只有 `None` 默认值、没有取值域，也没有任何条款说明它与 `retire_pos`(:303) 的区别（两者都是位置类参数，一个是 advisory watermark）。`tid=0` 默认在 `MaxThreads>1` 时是否表示"广播全部线程"未定义，而同表其它线程端口一律显式带 tid。
- 建议: 把该行拆成 signature 与 fan-out payload 两条规范并各自说明谁携带 `vsq_snap`/`lq_snap`（ROB 侧读取，非端口参数）；给 `boundary_pos` 定义取值与 sentinel（或删除该参数并在 §9.3 记其 disposition）；明确 `tid=0` 的多线程语义。

### F-17. `squashed` 在 §3.1 被宣布"已丢弃"，却在同表 STD 行与 §3.5(b) 被保留/新增
- 严重度: Major
- 类别: 1, 6
- 位置: LSQv2_Block_Spec.md:288–289 / §3.1 注；:299 / `execute_store_data`；:312 / `LoadToDCacheReq`；:413 / §3.5(b)
- 证据:
  > :288 "v2 **drops** `squashed` and **`predicated`**"；:289 "`squashed` is dropped the same way for the same reason"
  > :299 "scalar `(tid, vsq_id, data, **squashed=False**)`"
  > :413 "`create_vec_load(seqnum, tid, dest_vec_reg, data, **squashed=False**, …)` — the field **DEFINED here**"
- 问题: :288–289 是不带端口限定的全局陈述，:299/:413 却在同一契约里保留同名参数，另 :312 又出现字面近似的 `squashed = None`。实现者按 :288 删除 STD 参数会破坏 StoreUnit §1.1（其 :57 行确有 `squashed=False`），反之则违反 :288 的禁令。
- 建议: 把 :288–289 明确限定为 "`execute_load` 与 `execute_store_addr` 的 v2 载荷不再携带 `squashed`/`predicated`"；在 :299/:413 分别标注该字段的状态（STD 为"保留、恒为 False、v1 caller 兼容"；`create_vec_load` 为"新增、由 §3.5(b) 定义"），使同一名字只有一个 home。

### F-18. `write_data` 一次登记两种载荷形式且无选择规则，并与 §3.5(c) 的 ORB 暂存机制重复
- 严重度: Major
- 类别: 3, 6, 1
- 位置: LSQv2_Block_Spec.md:302 / §3.1 `write_data`；:415 / §3.5(c)
- 证据:
  > :302 "Per-cflow: `(tid, entry_id, byte_lanes, data ≤ VLEN bits …)`; caller-only extras trail (`sc_outcome`, `cbo_zero`); **early form: `(tid, vsq_id, vs_value[VLEN])`**"
  > :415 "**STD-before-STA:** early STD data is temp-stored in an ORB entry (data-only, no line yet) and read out + routed when STA computes the cflows"
- 问题: "early form" 何时呈现、由谁呈现、`vsq_id` 如何映射到 cflow `entry_id` 全无规则；同时 §3.5(c) 对同一 pre-STA 场景给出另一套机制（先入 ORB 暂存，后由 per-cflow 循环路由），两条路径都写 STD 早到数据。另 :302 的 bound "1 call per caller port" 与"per-cflow 循环"之间的关系（一个 uop 的 VLEN 字节铺到多条 cflow 需要几次调用、跨几周期）未定义。
- 建议: 删除 :302 的 "early form" 或将 §3.5(c) 作为唯一 pre-STA 规范来源（:302 只留一行引用）；在 :302 或 :415 补 per-cycle 路由速率（引用 `VStoreDataPorts` = per-cflow 1/cycle）与"一 uop 的字节跨多周期铺完时 `vstd` 条目的占用规则"。

### F-19. CBO 相关字段四种拼写并存且无映射/位宽，端口契约无法据以生成 drain 动作
- 严重度: Major
- 类别: 9, 3
- 位置: LSQv2_Block_Spec.md:296 / `insert_store`；:298 / `execute_store_addr` flags；:313 / `StoreToDCacheReq`；:301 / Nacked slot 保留字段
- 证据:
  > :296 "`is_sc, is_fence_store, **cache_maintenance**, **cbo_type**, is_release, **barrier**, …`"
  > :298 "`flags{is_sc, is_atomic, is_release, **is_cbo**, **cbo_class**, barrier}`"
  > :313 "`StoreToDCacheReq(…, **cbo_type**, …)`"
- 问题: dispatch 侧是 `cache_maintenance`+`cbo_type`，STA 侧是 `is_cbo`+`cbo_class`，drain 侧又回到 `cbo_type`；哪个是编码后的动作枚举、哪个是布尔、位宽多少、`cache_maintenance` 与 `is_cbo` 是否同一事实，均未定义。:328 的 CBO/FENCE 条款还规定 addressed CBO 是真实 PSQ 条目"drain issues the maintenance action"，动作编码正来自这些字段。
- 建议: 在 §3.1 增加一行 CBO/FENCE 字段映射表（名称、位宽、来源 ADR 0043 §11 编码、producer→consumer 路径），并统一 `cbo_type` 为唯一动作字段名（`cbo_class`/`is_cbo` 若仍需则注明派生关系）。

### F-20. 跨行标量 load 被规定为"一个 cflow"，但其字节落在两条线上，无法用单个 `LoadToDCacheReq` 表达
- 严重度: Major
- 类别: 5, 3
- 位置: LSQv2_Block_Spec.md:343 / §3.4 末句；:312 / `dcache_load_pa_req`
- 证据:
  > :343 "Loads are unaffected (**a scalar load is one cflow**; its high-side completion splice at line granularity is a pipeline splice, not a second cflow)"
  > :312 "`LoadToDCacheReq(paddr, size, …)` — **one beat per cflow**"
  > :312 "`bank_map` is the per-byte bank-address key set … a `[paddr, paddr+size)` range cannot name them"
- 问题: 一个跨行 cflow 的 `paddr` 是单值、`bank_map` 是"本条目 line 内"的字节-地址键集，二者都无法覆盖相邻 line 的字节；规范又禁止第二 cflow，于是跨行 load 的高位字节缺少可达路径，"pipeline splice"所需的第二个 PA 读请求在本契约中不存在（§3.23 的 store 侧双 cflow 规则只给了 store）。
- 建议: 在 :343 或 :312 明确跨行 load 的读取方式（同一 cflow 发两拍、每拍带各自 line 的 `paddr`+`bank_map` 并共享 `cflow_hint`，或允许一个 cflow 携带两个 `paddr`），并规定 `cflow_count ≤ issued flows` 不变量在该情形下的计数；同时补上高位 splice 所需响应的匹配规则。

### F-21. `translate_req` 的 "three-way shared" 与请求者普查在 §3 内无法闭合，且引用了未定义术语 "alias paths"
- 严重度: Major
- 类别: 4, 3, 9
- 位置: LSQv2_Block_Spec.md:311 / §3.1 `translate_req`；:300；:282
- 证据:
  > :311 "`(tag, vaddr, tid, cmd ∈ {ld, st, atom_w}, epoch, tlb_hint, force_virt)` — **three-way shared**; field order is DTLBProbeCL §1.1's"
  > :311/:300 "`cmd` is the 3-valued command class" / "bounded by the same `DTLBPorts` census (§2.3)"
- 问题: 同一行里 "three-way" 既可读作 3 个 `cmd` 值、也可读作 3 条请求路径；"alias paths" 一词在 Block/Parent 两份文件中只出现一次且无定义。真正的 7-requester 拆解与"vector load 的 cflow 翻译占用标量 `LoadPorts` 预算"这一关键裁定全在 §2.3(:232)，§3 只留 "(§2.3)" 指针，而 `VLoadPorts` 不出现在该等式中——仅读 §3 无法判定向量 load 是否会超出 `DTLBPorts`。另外 7 条请求边复用同一 port 时的同周期仲裁规则（哪条路径优先、被推迟的路径是否 1 周期后重试）完全没有。
- 建议: 把 :311 改为"该端口由 4 类请求者共享（scalar LD / scalar STA / vector STA / entry-driven re-translation），速率合计 `≤ DTLBPorts`/cycle"，并就地给出仲裁规则（优先级或轮转 + 被拒方行为）；`alias paths` 或定义或删除。

### F-22. `bc_contribution` 与 `Status reads` 用两种传输、两种时序重复发布同一组量
- 严重度: Minor
- 类别: 6, 10, 1
- 位置: LSQv2_Block_Spec.md:321 / `bc_contribution`；:322 / Status reads
- 证据:
  > :321 "`bc_contribution` | out | CallerIfcCL (backward bus) | fills `bc_free_lq_entries[tid]`, `bc_free_sq_entries[tid] = …`, `bc_iew_has_stores_to_wb` | every cycle"
  > :322 "Status reads | out | combinational | `free_lq_entries[tid]`, `free_sq_entries[tid]`, `has_stores_to_wb[tid]`, …"
- 问题: 同一三个量既作 registered `bc_*`（模板 B.2：1 周期）又作 combinational read（0 周期），§3 未说明各自消费者或哪个是权威，两个副本必然漂移；`CallerIfcCL (backward bus)` 同时写两种传输类型（模板把它们列为不同 transport）。
- 建议: 指定唯一 home：backward bus 只保留 `bc_*` 三名并删除 :322 中重复三项；若 combinational read 确为 IEW/其他 block 所需，则在两行各自注明消费者与"读的是 committed 还是 bc 快照"。`bc_contribution` 的 Dir 也应按模板改成 registered broadcast 而非 CallerIfcCL。

### F-23. store 侧键名在 §3 内四种拼写并存，且 `sq_snap`/`vsq_snap`/`lq_snap` 无区分
- 严重度: Minor
- 类别: 9, 4
- 位置: LSQv2_Block_Spec.md:296（`→ sq_idx`）、:298（v1 `sq_idx` → v2 `vsq_id`）、:288（`ss_dep{…, sq_idx, …}`）、:421（`sq_phys_idx`）、:305（`vsq_snap`/`lq_snap`）
- 证据:
  > :298 "**v1-frozen baseline:** `(sq_idx, …)`. **v2 payload** … `(tid, **vsq_id**, …)`"
  > :421 "**`sq_phys_idx` is the VSQ id** — the store-side key space (§0, H6/C1-8)"
- 问题: `sq_idx` / `vsq_id` / `sq_phys_idx` 是同一 key space 的三个名字，§2 表格（:132–133）已声明 "spelling unified"，但 §3 从未指向该 home；`ss_dep.sq_idx`（预测器给出）与 `insert_store` 返回的 `sq_idx` 是否同一命名空间亦未说明。`sq_snap` 与 :305 的 `vsq_snap`/`lq_snap` 三名的关系无定义。
- 建议: 在 :282 的 Notation 段追加一句"store-side 键统一为 `vsq_id`，`sq_idx`/`sq_phys_idx` 为 v1/子块别名，见 §2 宽度表行 VsIdxW"，并在 :305 定义 `vsq_snap` 与 `sq_snap` 是否同一物。

### F-24. §3 内的交叉引用有悬空/错指：`§3.1 的 ElemDataW 行`、`Parent:25`
- 严重度: Minor
- 类别: 4, 8
- 位置: LSQv2_Block_Spec.md:343 / §3.4；:300 / `translate_result` 行
- 证据:
  > :343 "the scalar 64-bit shape is the degenerate case, **§3.1's `ElemDataW` row**"
  > :300 "**`Parent:25` binds the parent to this table verbatim**"
- 问题: `ElemDataW` 实际是 §2.1(:177) 的参数行，§3.1 的表中没有该行，读者按指针找不到内容；:300 用他文件行号（`Parent:25`）作引用，模板 checklist 11 要求使用精确 § 号，行号在编辑后即失效。
- 建议: :343 改指 "§2.1 的 `ElemDataW` 行"；:300 改指父块具体小节（Parent §1.1/§1.3）并在 §3 内自证该绑定，避免行号引用。

### F-25. uop 身份律在 :383 与 :407 两处重复且副本已漂移
- 严重度: Minor
- 类别: 6
- 位置: LSQv2_Block_Spec.md:383 / §3.5(a) 断言 3；:407 / §3.5(d) 之后
- 证据:
  > :383 "… `vstd[]`, **the VSQ entry's own `uop_idx`**, LoadUnit's `state_coalesce`, and the MergeBuffer's completion arbitration … all key on `uop_id`"
  > :407 "The `uop_id`-keyed records (`vstd[]`, LoadUnit's `state_coalesce`, the merge buffer's arbitration) are never keyed on `(rob_idx, uop_idx)` directly"
- 问题: 同一条律（架构对 `(rob_idx,uop_idx)` 恰好解析一次 → `uop_id`）两处完整陈述，第二副本删除了 "the VSQ entry's own `uop_idx`"，且两处的 ADR §20 括注措辞不同；§3.5(a) 与 §3.5(d) 又互相引用。
- 建议: 以 §3.5(a) 断言 3 为唯一定义处，:407 缩为一句"identity law: see §3.5(a) assertion 3"，并把 :407 中关于 `ls_insts[]` 键的补注合并进 :383。

### F-26. RAR 条款把 `lq_idx` 说成 "LRQ slot"，与 §3.5 的键定义相冲
- 严重度: Minor
- 类别: 9, 1
- 位置: LSQv2_Block_Spec.md:335 / §3.2 RAR lifetime；:383、:401、:409
- 证据:
  > :335 "a RAR registration holds its **`lq_idx`** … may outlive its **LRQ slot** (§20 G-48's hold keeps the `lq_idx` unreallocatable …)"
  > :401 "**`lq_idx`** = the load-side record key … the **VLQ** entry id the `insert_load` return already produced"
- 问题: `lq_idx` 在本节被定义为 VLQ 条目 id，:335 却用 "its LRQ slot" 指同一保留对象，两种资源的 free-list 与释放时刻不同（LRQ 另以 `lrq_idx`/`cflow_hint` 命名，:308/:312）。§20 G-48 的 hold 究竟冻结 VLQ id 还是 LRQ id 无法判定，直接影响 squash/复用的可达性检查。
- 建议: 统一为 "`lq_idx`（VLQ id）由 RAR registration 生命周期持有，与其 LRQ 条目 `lrq_idx` 的 G-48 hold 是两回事"，:335 改写并显式区分两者。

### F-27. `ReqTagW` 在 §3 前言重复定义，违反其上一句的 "one width home" 规则
- 严重度: Minor
- 类别: 6, 1
- 位置: LSQv2_Block_Spec.md:282 / §3 Notation
- 证据:
  > :282 "index/tag widths (`…, ReqTagW, MaxThreads`) are **defined once in §2's 'one width home' table**; **no LSQv2_* spec may carry a local `...IdxW` definition** … `ReqTagW = IdxW(max(VLQSize, VSQSize)) + 2`"
- 问题: 同一句先宣布 ReqTagW 唯一 home 在 §2（:143 确有同式），随后就地重述公式。目前两处数值一致，但这就是 :282 自己要禁止的漂移形态，且 §7 sweep (c) 的验收断言只覆盖 `...IdxW`，不覆盖此类 tag 宽度重述。
- 建议: 删除 :282 中的等式，改为 "`ReqTagW` 见 §2 宽度表"；把 §7 sweep (c) 的断言范围扩到"任何宽度等式"。

### F-28. §3.5 子节字母顺序错乱（(a)(d)(b)(c)），且 (a) 的裁定内容位于 (d) 之后
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_Block_Spec.md:347 / (a)；:403 / (d)；:413 / (b)；:415 / (c)；:399
- 证据:
  > :347 "**(a) The uop hand-off contract**" … :403 "**(d) The dispatch echo**" … :413 "**(b) The `vldout` writeback channel**" … :415 "**(c) The VStd store-data producer**"
- 问题: 四个子节按 (a)(d)(b)(c) 排列且无 (e)，:399–:401（`mb_index`/`lq_idx` 的 g-L15 裁定）属 (a) 内容却夹在 (a) 与 (d) 之间，:317/:403/:405/:429 多处回指 "§3.5(a)"，读者难以定位唯一规范来源。
- 建议: 重排为 (a)(b)(c)(d)（把 :403 的 (d) 移到 :415 之后），并把 :399–:401 并入 (a) 的正文；模板 Appendix A 第 7 条允许带后缀兄弟节，但不支持乱序字母。

### F-29. `snoop_resp` 无签名/字段表，同周期 ack 的内容与 RAR 同周期检查的可行性未定义
- 严重度: Minor
- 类别: 3, 8
- 位置: LSQv2_Block_Spec.md:319、:320 / §3.1；:333 / §3.2
- 证据:
  > :319 "`snoop_inv` … | 1/cycle, **acked same-cycle**"
  > :320 "`snoop_resp` | out | combinational | **same-cycle ack of `snoop_inv`**"
  > :333 "the RAR check finds a younger released match ⇒ `violation_signal(...)`"
- 问题: ack 携带什么（命中条目数？released 标志置起确认？无 payload？）未写；`snoop_inv` 同周期既要 set `released` 又要做 RAR 匹配并可能同周期发 `violation_signal`(:310 bound=1/cycle，且 :434 类 pending 机制)，同周期与 `violation_ack`/`ic_squash` 并发时的优先级在 §3 内完全没有。
- 建议: 给 `snoop_resp` 一个字段表（至少 `hit_count` 或 `accepted`），并在 §3.1 末尾补一段"同周期外部事件并发规则"或明确指针到父块 §3.2 的 fan-out 序（Parent W13 order 4/8）。

### F-30. §3.1 标题角色漂移：名为 "Frozen v1 ports" 的表实际承载新端口与内部边
- 严重度: Minor
- 类别: 8, 9
- 位置: LSQv2_Block_Spec.md:284 / §3.1 标题；:301、:302、:317、:321
- 证据:
  > :284 "### 3.1 **Frozen v1 ports** (v1 arguments unchanged; v2 extension fields appended; per-cycle call bounds)"
  > :317 "`iq_dispatch_echo` (W1's payload) | out | CallerIfcCL"（v1 无此端口）
- 问题: 表内含 `iq_dispatch_echo`、`tlbi_sync_comp`、`bc_contribution`、`alloc_tlb_txn`、`write_data` 等非 v1 冻结项，而 DTLBProbeCL 与父块均以 "the **frozen** port census" 引用 §3.1；标题与引用名不副实，读者会据"v1 arguments unchanged"误判这些端口的兼容义务（见 F-31）。
- 建议: 标题改为 "§3.1 Block-boundary port census (frozen v1 rows marked as such)"，并保留每行的 "v1-frozen / new / internal" 标记列。

### F-31. "冻结 surface 由未改动 caller 调用"与已登记的 4 处 v1 签名拓宽相冲，且仅 1 处给出 caller 兼容规则
- 严重度: Minor
- 类别: 1, 6
- 位置: LSQv2_Block_Spec.md:280 / §3 前言；:291（`barrier`）；:308/:312（`cflow_hint`）；:312/:313（`data`+`bank_map`）；:319/:333（`snoop_inv` 换语义）
- 证据:
  > :280 "**Frozen v1 surfaces stay callable by unchanged callers.**"
  > :291 "a v1 caller presents `barrier = 0`, which is the correct value for every non-placeholder store"
  > :312 "**`cflow_hint` added by ADR §20 G-41**"（无 v1 caller 取值规则）
- 问题: `barrier` 有明确的 caller 兼容值，`cflow_hint`、`VLENB` 宽的 `data`、`bank_map` 与换语义的 `snoop_inv` 都没有——"unchanged callers" 无法生成这些必填参数（`bank_map` 对 v1 caller 甚至是全新概念）。
- 建议: 在 §3.1 前言补一张 "frozen-widening table"：端口、新增字段、v1 caller 必须呈现的 sentinel 值（`cflow_hint = lrq_idx`、`bank_map = 1-byte map`、`data` 高位的填法），使 :280 的承诺可执行。

### F-32. `nonSpecInstReady` 无 `tid`，与 §3.1 其余线程作用域端口不一致
- 严重度: Minor
- 类别: 3, 9
- 位置: LSQv2_Block_Spec.md:304 / §3.1；:303、:305–:307；:431 / §3.6
- 证据:
  > :304 "`nonSpecInstReady` | in | CalleeIfcCL | `(rob_idx)` | 1/cycle"
  > :431 "the parent's rob-keyed ROB-head walk fires `set_barrier_processed(tid, vsq_id)` … with **`nonSpecInstReady` held**"
- 问题: 同表 `commit_*`/`ic_squash`/`violation_ack`/`tlbi_inv` 一律带 tid，本端口只带 `rob_idx`；而 :282 明说 `rob_idx` 宽度不归本 spec 所有，多线程下 `rob_idx` 是否全局唯一无法由 §3 判定，:431 又要求 per-tid 判定。
- 建议: 要么补 `tid` 参数，要么在本行声明 "rob_idx 全线程唯一（ROB 侧保证，见 Commit 规范 §）"，并在 :431 的谓词里写明 tid 由 walk 自身提供。

### F-33. `lsq_execute_resp` 的标量变体签名被省略，本节唯一的完成响应载荷无法从 §3 实现
- 严重度: Minor
- 类别: 4, 3
- 位置: LSQv2_Block_Spec.md:309 / §3.1 `lsq_execute_resp`；:413 / §3.5(b)
- 证据:
  > :309 "bundle `LSQExecuteRespBundle` (**`create_load(...)`**, store/AMO/SC variants; + `create_vec_load(...)` per E4b — ONE per load uop, Q40)"
- 问题: `create_load` 与 store/AMO/SC 变体的参数在 LSQv2 全套规范中均未给出（仅 v1 `LSQ_Block_Spec.md`），而 §3 自称自包含并宣称 "v1 argument list … retained verbatim"（:286）；同一行的 `create_vec_load` 却在 :413 给了完整签名，两半标准不一。
- 建议: 按 :286 的做法把 `create_load`/store/AMO/SC 变体的 v1 参数逐项列出（或明确 "verbatim per `LSQ_Block_Spec.md` §x"，写成 § 号引用而非省略号）。

### F-34. "nothing in v2 may read `predicated`" 这类禁令没有可观测检查
- 严重度: Editorial
- 类别: 3
- 位置: LSQv2_Block_Spec.md:289 / §3.1 注 2
- 证据:
  > :289 "the frozen v1 signature keeps the argument for caller compatibility; **nothing in v2 may read it**"
- 问题: 模板 §0 要求规则可观测（"how to check it at runtime"）；该禁令未指定断言/检查点，:327 的 seqnum 禁令至少指向 §7 audit line，此处没有。
- 建议: 追加一句检查方式（如 "§7 sweep: 无 v2 读点，静态 grep `predicated` 在 LoadUnit/StoreUnit §1.1 之后不出现"），或并入 :327 的 audit line 机制。

### F-35. `uopIdx` 与 `uop_idx` 双拼写并存，而同处宣称 "one name, one meaning"
- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_Block_Spec.md:353 / `VecLSQUop.vl/vstart` 注；:356（`uopIdx`）；:392/:393（`uop_idx`）；:383/:407
- 证据:
  > :353 "the uop's own slice is derived from `uop_idx`, **which rides the port — one name, one meaning**"
  > :356 "`uopIdx: int   # uop sequence within the instruction`"
- 问题: 记录字段用 `uopIdx`（父块 W1e 亦用 `uopIdx`），端口与 `uop_id` 键用 `uop_idx`；"one name, one meaning" 的宣称恰好被同节的双拼写削弱，代码生成侧需要额外映射表。
- 建议: 统一为 `uop_idx`（或统一 `uopIdx`），并在 :282 的 Notation 段一行说明派生规则；若为 v1 兼容必须保留 `uopIdx`，则写明 "`uopIdx` ≡ `uop_idx`，仅拼写差异"。

---

**报告路径**: `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/reviews/_lsqv2_independent_2026-10-19/units/A2-block-s3.md`
