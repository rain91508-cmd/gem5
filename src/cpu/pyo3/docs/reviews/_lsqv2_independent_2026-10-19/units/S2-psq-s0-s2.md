# S2 — PSQ (PhysicalStoreQueue) §0–§2 独立评审报告

## 覆盖范围与总体评价

- 范围：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` 第 1–140 行（§0 Inherited Frozen Decisions、§1 Interfaces、§2 Internal State）；§3 以后仅用 Grep 点状核对端口/字段的消费者。
- 端口闭合结论：**不完全闭合**。§1.1 八个 callee 均有外部消费者（W1f/W4/W3/VSQ/W13/W16/W19/8b 点状核对通过），无死端口；但本结构亲自发起的两条边——RAW 违规查询 fire（`W4b`/`store_addr_writeback`）与 `uop_drained`（`W20`）——未出现在 §1.3 CallerIfcCL Outputs；`reserve_credits` 的调用行标注 `W1` 在 parent 实际为 `W1f`。
- credit 算术结论：parity（64+16=80 ≥ 22）与 minimal（16+8=24 ≥ 22）两组配置均成立；**但 §2 free-list 行（L103）写有 "16 parity / 4 scaled"，代入 scaled=PSQSize 16 得 PSQCredits=20 < G-27 bundle 界 22（16+2·(StoreInsertPorts−1)）**，该 literal 已被 ADR §20 G-46 明令 tombstone/被 Block §2.4 判为非法配置，且与本文件 §0 L29 直接冲突——Blocker。
- Variant B 结构：§1 以显式 §1.3 CallerIfcCL Outputs 收尾（合规）；§2 标题用 Internal State（合规）；但 **§2（L71–L139）末尾没有 state-mutation-discipline callout**（全文件 `@update_ff` 仅出现在 L305 §4）。
- 术语宽度家族：`PsIdxW/OrbIdxW/BytePresentW/BankAddrW/TlbHintW/TLBTxnN/NsLsElemW` 均能对上 Block §2 的行（无孤儿符号）；`NsLsElemW` 在本文件声明后零使用；存在 `paddr`/`line_paddr`、`byte_present`/`bank_map` 两组一义两名/存储-派生不分。
- 总体：(a) 被 F-01/F-04/F-12 破坏；(b) 需实现者猜测处见 F-02/F-03/F-07/F-13；(c) F-09/F-10 为不自包含热点；(d) F-05 使 R5 活性证明的前提在本文件内不成立；(e) F-08/F-14/F-18 为应合并/重复承载。

### F-01. §2 free-list 行复活已被 G-46 tombstone 的 `ORBSize = 4`，credit 算术违反 bundle 界
- 严重度: Blocker
- 类别: 1（内部矛盾）+ 2（跨文件矛盾）
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:103 / §2 Free-list/credit state；对照 :29 / §0 V13/I2
- 证据: L103: "Value ruled: `ORBSize = PSQSize/4` (ADR §17 `g-2`, `[g-2]` CLOSED) — **16 parity / 4 scaled** — the formula governs the SIZE, with the minimal-tier override `ORBSize = PSQSize/2` = 8 (… MinimalLsqV2Config only; parity/scaled keep `PSQSize/4`)."
  L29 (§0): "**`ORBSize` = 16 at parity (`PSQSize/4` …)** **`ORBSize` = 8 at `MinimalLsqV2Config` (`PSQSize/2` — the tier override, ADR §20 G-46)**"；L9 引言同样只有 "16 parity … / 8 minimal"。
- 问题: Block §2.4 表明唯一的 scaled-down 配置就是 `MinimalLsqV2Config`（PSQSize=16、ORB=8、池 24），并写明 "a configuration that shrank the ORB below what the bound requires while keeping `PSQSize = 16` would be illegal"；ADR §20 G-46 直接 tombstone "`ORBSize = 4` / `20 ≥ 16` minimal literals are superseded"。L103 作为 §2 状态容量归属行却同时声称存在 "scaled=4" 与 "minimal override=8" 两个 tier，代入 bundle 界 `MaxFlowNum + 2·(StoreInsertPorts−1) = 22` 得 16+4=20 < 22：按 §2 该行实现即产出被 Block 判为非法的配置；且 §0 只引用 `PSQCredits ≥ MaxFlowNum`（20≥16 假通过），未引用 G-27 支配界，使漂移得以存活。
- 建议: 删除 L103 的 "— 16 parity / 4 scaled —" 与 "parity/scaled keep PSQSize/4" 表述，L103 只保留指针 "ORBSize 见 Block §2.2/§2.4（唯一数值来源）"；配置数字的唯一规范来源落在 Block §2.2/§2.4，本文件 §0 L29 作 tier 摘要；同时在 §0 L18 把 Block §2.6 的引用从 `PSQCredits ≥ MaxFlowNum` 改为（或加上）G-27 bundle 界。

### F-02. RAW 违规查询 fire（P1 / W4b）在 §1 无端口声明
- 严重度: Major
- 类别: 5（逻辑不闭合）+ 8（结构符合性）
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:20, :67 / §0 ADR §4；§1.3 CallerIfcCL Outputs
- 证据: L20: "cflow-vs-cflow matching at the **forward CAM** and at the **RAW violation query (P1)** …"
  L67: "**`W4b` owns BOTH PSQ-side RAW fires** … §3.6 site 2, §3.9 site 3 … the post-translation RAW re-query is the parent's `W4b`".
- 问题: 本结构是 site 2/site 3 的发起方（§3.6 L243 甚至给出 payload 形态 `store_addr_writeback` 与 per-cycle 宽度 "≤ `DcacheWritePorts + storeAddrPorts + VStoreAddrPorts` … = 4"），但 §1.3 只声明了 `dcache_store_pa_req` 与 `translate_req` 两条输出；模板 Appendix A #3 要求 §1 以完整 CallerIfcCL Outputs 收尾、每根边界 wire 在 §1 恰好出现一次。仅读 §1 的人不知道该端口存在，I16 guard 所需的 pair 标识（forward CAM 有 `pair_vsq_ref`，RAW fire payload 无对应声明）也无从闭合。
- 建议: 在 §1.3 增加 RAW fire 输出小节：端口名（`store_addr_writeback`）、payload（line PA + byte-present bitmap + vsq_id + I16 guard 所需字段）、per-cycle 界（引 §3.6 L245 的 4-slot census）、transport 行 `W4b`；§0/§3 只引用该行。

### F-03. `uop_drained`（W20）由本结构 drain pop 发起，却未进入 §1.3 输出清单
- 严重度: Major
- 类别: 5 + 8
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:63（及 :51）/ §1.2 末段；§1.3
- 证据: L63: "**The transport is now named (ADR §16 `g-P5`):** the free/dealloc event arrives at the VSQ on the parent's NEW W-row **`uop_drained(tid, vsq_id)`, fired by this structure's drain pop**."
  L51: "(drain pop → parent W20 `uop_drained` → VSQ FREE/DEALLOC → parent row 8b → `free_store`; §3.5)".
- 问题: 这是本结构发出的事件边（parent W20 行与 StoreSetCL §1.1 均确认 PSQ 为 producer，§3.5 还给出 "ONE VEC CALL per cycle carrying up to N `vsq_id`s" 的形态），但 §1.3 的输出枚举不含它，payload/界只散落在 §1.2 叙述与 §3.5；接口普查（census）在 §1 层面对不上。
- 建议: 在 §1.3 增加 `uop_drained` 输出行：payload `(tid, vec[vsq_id])`、vec-call 形态与 per-cycle 界（与 §3.5 L225 段一致）、transport W20；§1.2 L63 段改为指向该行。

### F-04. §0 I5/I6 "≤ 1 call per interface per cycle" 与 §1.1 多调用上界直接冲突
- 严重度: Major
- 类别: 1
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:30 / §0；:41, :43, :44 / §1.1
- 证据: L30: "- **I5/I6:** ≤ 1 call per interface per cycle; det=1."
  L43: "`write_addr` … **≤ `storeAddrPorts + VStoreAddrPorts` calls/cycle**"；L44: "`write_data` … **1 call per caller port ⇒ ≤ `storeDataPorts + VStoreDataPorts` calls/cycle** (… the former bare `1 call` … contradicted both that payload and StoreUnit §3.5 #2's per-cflow loop)"。
- 问题: §1.1 各行按 §20 M6 裁定为每周期多 call（2/3 个 callee accept），而 §0 把未加限定的 "≤1 call per interface per cycle" 作为 frozen 不变量保留；L44 自己说 "bare 1 call" 与 payload 矛盾，L30 却原样冻结。按 §0 实现会拒绝合法的多 call 到达，按 §1.1 实现则违反 §0——规则直接冲突。
- 建议: 把 L30 改为 "I5: 每个 **caller 端口实例** ≤1 call/cycle；callee accept 界见 §1.1 各行（M6）"，或直接从 §0 删除该复述（唯一来源应在 Block §0/§2.3）。

### F-05. R5 活性证明前提 "credits admit up to PSQSize before any park" 与本文件 credit 模型不符
- 严重度: Major
- 类别: 1 + 5
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:23 / §0 R5 liveness；对照 :18, :102
- 证据: L23: "The starter is guaranteed because the PSQ fills before the ORB overflows (**credits admit up to `PSQSize` before any park** — asserted here and at ADR 0043 §13's liveness invariant …)".
  L18: "`PSQCredits` init = `PSQSize + ORBSize`"；L102: "An ORB data-only entry … consumes a slot from `orb_free_list`, and **its bytes' credit was reserved by the uop at admission**"。
- 问题: 按本文件自己的 credit 规则，admission 受 `free_credits`（界 PSQSize+ORBSize）约束、且早期 STD 的 data-only ORB entry 在 PSQ 尚有空位时就占用 ORB slot——"credits 只放行到 PSQSize"与"park 前 PSQ 先填满"都不由该机制保证，此句作为活性链前提算术上不成立。结论（global-minimum resident）实际靠 G-25 standing swap 独立支撑，但文本把不成立的推导当既成事实冻结。
- 建议: 将 L23 的括注降级为"由 G-25 standing-atomic exchange 保证"，删除或改写 "credits admit up to PSQSize before any park"（同步修 ADR §13 同一句），并把 data-only 早占 ORB 与 swap 前提的相容性交给 §3.6 给出可检查的引理。

### F-06. `sta_done` 未列入 §2 开头的 `state_psq[tid]` 枚举
- 严重度: Major
- 类别: 5
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:73 / §2 枚举；:85 / §2 sta_done 段
- 证据: L73: "`state_psq[tid] = { data[i], ctrl[i] … } + { orb[j] … } + { free_credits, psq_free_list, orb_free_list, per-VSQ-entry link lists …, nsLsElem_resv …, sta_nsLsElem …, psLsElem_latched …, tlb_txn …, youngest_psq_record, reader_guard, drain_cursor … }`"（无 `sta_done`）。
  L85: "**`sta_done[vsq_id]` — the M1 conjunct's carrier** … **It is one bit per in-flight uop here**"。
- 问题: L73 是本结构内部状态的完备枚举（L104 也自称 "§0's `state_psq[tid]` enumeration" 是 youngest 的 name-home），但按 L73 分配状态的实现根本不会得到 `sta_done`，而 §3.4/§3.8 两个 retire-gate 事实都读它；状态清单与字段段落不闭合。
- 建议: 把 `sta_done (VSQ-id-keyed — the M1 carrier, §3.4/§3.8)` 补入 L73 枚举；其余 VSQ-id-keyed 记录与枚举的一致性以此为唯一清单来源。

### F-07. `entry_ctrl(entry_id)` 元组含 `drained`，§2 无 per-entry drained 字段
- 严重度: Major
- 类别: 5 + 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:59 / §1.2；对照 :58、:121–135
- 证据: L59: "Read of `(addrValid, dataValid, canWB, sc_state, **drained**)`. **The LRQ declares no such poll** …".
  L58: "`drained` (PSQ §3.5's full definition — `sta_done` ∧ link list empty ∧ ORB-empty …)" — 定义为 **per-VSQ-entry** 事实。
- 问题: entry_ctrl 是 per-`entry_id` 读口，其元组最后一个元素在 §2 的 ctrl 表（13 个字段）中不存在；per-VSQ 定义（L58）与 per-entry 读取（L59）粒度冲突，实现者只能自行猜测"该 entry 的 drained"指什么（pop 过？link 出清？）。
- 建议: 要么在 ctrl 表补一个被 §3.5 写/清的 per-entry `drained`（并说明与 `in_flight` 的关系，疑与 L7/L137 struck `uq_pending` 同型），要么从 L59 元组删除 `drained` 并把该事实留在 L58 的 per-VSQ frontier；唯一来源：字段级归 §2 ctrl 表，uop 级归 §1.2 L58。

### F-08. `nsLsElem_resv` 与 `sta_nsLsElem` 承载同一数字，W19 行甚至显式在两者间拷贝
- 严重度: Major
- 类别: 7（应合并）
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:75, :81, :49 / §2、§1.1
- 证据: L75: "`nsLsElem_resv[vsq_id]` … latches each uop's reserved `nsLsElem` against its `vsq_id` at the admission edge".
  L81: "`sta_nsLsElem[vsq_id]` … latched at the SAME allocation-beginning `write_addr` call (which carries `nsLsElem` on every call)".
  L49: "plus `sta_nsLsElem[vsq_id] := nsLsElem` … taking `nsLsElem` from `nsLsElem_resv[vsq_id]`".
- 问题: 两个 VSQ-id-keyed 记录存的是同一个 `nsLsElem`（write_addr payload 就是 admission 时 reserve 的值），且都在 free/dealloc 清除；"该 uop 是否已 STA" 已经由 `sta_done[vsq_id]` 表达，§3.7 三分支完全可用 `nsLsElem_resv` + `sta_done` 计算；L49 的 `:=` 拷贝是冗余的直接自证。
- 建议: 合并为单一 `nsLsElem_resv[vsq_id]`（admission latch、free/dealloc clear），`sta_nsLsElem`  struck 并在 §3.7/R1 文本中改指；若坚持两字段，必须写出二者可被观测区分的具体场景（目前无消费者能区分）。

### F-09. STD 路由循环要读本结构 `data` buffer 中的 element set，§1 无对应读面，却声称 "No new port"
- 严重度: Major
- 类别: 4 + 5
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:77, :115 / §2；对照 :25
- 证据: L115: "the STD routing loop (§3.5) **reads that set** to route the uop's `vs_value` bytes …".
  L77: "**No new field and no new port** — the buffer and its `dataValid` gate already existed; only the window's tenancy is newly specified."
- 问题: `write_data` payload 是 `(tid, entry_id, byte_lanes, data)`——调用方（StoreUnit VStd 循环）必须先获得 entry 的 element set 才能算出 lanes；这是一个 StoreUnit→PSQ entry buffer 的跨结构读，§1.1/§1.2/§1.3 均未声明该读口（§1.2 只列 forward_resp/frontier/entry_ctrl/stale/§drain 五面）。"no new port" 的断言与所裁定机制相抵。
- 建议: 二选一并落唯一来源：(a) 在 §1.2 增加 "element-set combinational read（StoreUnit §3.5 #2 per-cflow loop，同周期读 entry `data` buffer，addrValid ∧ ¬dataValid 窗口内）" 行；(b) 改为 `write_data` payload 自带 element set/byte_lanes 由 StoreUnit 寄存器侧推导，并删除 L77/L115 "路由循环读 PSQ buffer" 的表述。同时修正 L115 "(§3.5)" 指向（见 F-23）。

### F-10. `reserve_credits` 的 caller 行标注 `W1`，parent 实为 `W1f`；:4 引言 wiring-row 清单缺 5 条实际使用的行
- 严重度: Major
- 类别: 2 + 4
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:41, :4 / §1.1、头部
- 证据: L41: "| `reserve_credits` | Dispatch router (**W1**) | …".
  L4: "**Wiring parent:** … §1.2b rows **W1/W3/W4/W10/W11/W13/W16/W17**"。
- 问题: parent §1.2b 的 dispatch→PSQ 行是 `W1f`（"two at the ruled draw-rate width (ADR §20 G-55)"），`W1` 在 parent 语境是 dispatch→VSQ/StoreSet 行；引文悬空会破坏端口 census。且 §1 实际引用 `W4a/W4b/W19/W20/8b`，L4 清单全部缺失（W13 反而只在 L4 出现一次）——头部清单与正文用行不闭合。
- 建议: L41 caller 改 `W1f`；L4 清单改为与 §1/§3 实际引用一致（W1f/W3/W4/W4a/W4b/W10/W11/W13/W16/W17/W19/W20/8b），由 parent §1.2b 作为行号唯一来源。

### F-11. 对 ADR §20 M5 的 overstrike：宣称 `translate_req` 的 line-index 用法 "superseded"，与 Block §2.1/StoreUnit §1.2 相反
- 严重度: Major
- 类别: 2
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:9, :126 / §0 头部 struck 段、§2 struck line_idx 行
- 证据: L9: "**STRUCK in part (ADR §20 G-31)** … **the M5/§20 G-9 line-index use is superseded**".
  L126: "`is_frag1`'s stated job … was **superseded by §20 G-11** … *routing is not identification*".
- 问题: Block §2.1 `ReqTagW` 行现在写道 "on the STORE side the bit is **LIVE** as the cross-line LINE INDEX (ADR §20 M5)"；StoreUnit §1.2 同言并且 `alloc_tlb_txn` payload 仍含 `is_frag1`（L42）。G-31 删除的是 PSQ **slot 上的 `line_idx` 字段**（"the line index lives only on the translate_req tag"），本文件却把它扩大为 tag 用法整体作废——两份文件对同一裁定给出相反处置。
- 建议: 把 L9/L126 的 strike 限定为 "the **slot field** `line_idx` is DELETED; the M5 tag-bit usage on the StoreUnit initial cross-line path survives"；M5 disposition 的唯一来源在 ADR §20 + Block §2.1 `ReqTagW` 行。

### F-12. `reserve_credits` "two-call decrement"（admission + promotion）与 "ONE VEC CALL per cycle" 无同周期仲裁
- 严重度: Major
- 类别: 1 + 10
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:41 / §1.1
- 证据: L41: "**Two-call** credit decrement: the **dispatch admission edge** and the **NSQ promotion edge** …" 与同格 "**ONE VEC CALL per cycle, up to 2 (`vsq_id`, `nsLsElem`) pairs**"。
- 问题: parent §3.6 rule 0/2 明言两个 edge "could both hold in the same cycle"（其侧以单一 running `avail` 调和），则 callee 同周期可能收到 2 次调用、合 carry ≤4 pairs——与本行 one-call/2-pair 界冲突；本行未写仲裁（merge、先后、还是 promotion 独立 call）。§3.0 是 credit 归属地，但接口界应先自洽。
- 建议: 在 L41 增补一句唯一规则："admission vec 与 promotion take 若同周期均成立，合并为同一 call 的 ≤2 个 pair 位（超出即 promotion 顺延一拍）"，或声明 callee 接受两 call 并废除 one-call 界；与 parent §3.6/G-55 对齐后由本行为准。

### F-13. `entry_id`（PSQ|ORB 联合 id）编码被推给 "implementation detail"，但多个接口载荷依赖它
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:35, :44, :59 / §1
- 证据: L35: "the cross-structure id encoding is an implementation detail the ADR does not rule."
  L44/L43/L59: `write_data(tid, entry_id, …)`、`write_addr → ps_idx/orb_idx`、`entry_ctrl(entry_id)`。
- 问题: `PsIdxW`(6/4) 与 `OrbIdxW`(4/2) 宽度不同、需结构 tag 才能比较/路由（tlb_txn.location、reader_guard、drain_cursor 均以 entry_id 为键）；§1 作为接口章应当给出 tag 位的存在性与语义（宽度可比实现留白），"implementation detail" 使 §6/§8 测试也无法对 id 空间立断言。
- 建议: 在 L35 给出最小规范：`entry_id = {structure:1, idx:max(PsIdxW,OrbIdxW)}`（或等价形式）并注明跨结构比较只经 `vsq_id` 年龄、不依赖 idx 值序。

### F-14. 非本结构 callee 的 "listener" 行（W19、free_store）混入 §1.1 CalleeIfcCL 表
- 严重度: Minor
- 类别: 8 + 6
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:49, :51 / §1.1
- 证据: L49: "**Not a call, and not a new port (ADR §20 G-22)** … this structure declares no port of that name".
  L51: "(free_store — **listener declaration, not a callee of this structure**) … The callee itself is StoreSetCL §1.1's."。
- 问题: 两行自称不是端口却占据 CalleeIfcCL 端口表，破坏 "§1.1 = 本结构 callee 全集" 的普查语义；free_store 的链路与 8b 行在 StoreSetCL §1.1/§0 与 parent §3.2 已有完整现文（三处复述，漂移风险最高处即 payload/行号）。
- 建议: 保留一行脚注（"本结构是 parent W19/8b fan-out 的 listener；callee 规范见 VSQ §1.1 / StoreSetCL §1.1"），从 §1.1 表中移出；W19 的 **动作**（zero-participation release）应迁到 §3.0 mutator 2 条目内。

### F-15. `redirect_clean` caller 标 "VSQ recovery (VSQ §3.3)"，实际 transport 是 parent W13 parallel-mark fan-out
- 严重度: Minor
- 类别: 2
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:47 / §1.1
- 证据: L47: "| `redirect_clean` | **VSQ recovery (VSQ §3.3)** | … **（§20 G-42 — the call delivers the MARK …）**"。
- 问题: 同格引用的 G-42 规定 mark 由 parent squash fan-out（W13）并行投递（VSQ 自己的同名 range 行也标注 "Squash fan-out (W13, order 2)"）；caller 归属写 VSQ 会让人以为存在 VSQ→PSQ 直连边。
- 建议: caller 列改为 "Parent squash fan-out (W13, parallel marks, G-42)，range 由 VSQ §1.1 `cancel_after` 同 payload 产生"。

### F-16. §2 末尾缺 state-mutation-discipline callout（Variant B 契约）
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:71–139 / §2 全体
- 证据: 模板 Appendix A #4: "**§2 closes** with the state-mutation-discipline callout"；全文件 `@update_ff` 仅出现在 L305（§4），L140 前无任何 "state_* mutated only in @update_ff" 字样。
- 问题: §2 声明了 13 个 ctrl 字段 + 多个 VSQ-id-keyed 记录且写者横跨 Layer 1/4/5（如 `free_credits` 的 "at each entry's async physical free"），没有 mutation-discipline 复述则 §4 的 Layer 表成为无锚的孤立声明。
- 建议: 在 L139 之后补 Appendix A 规定的 callout（与模板同文），归属唯一来源仍是 §4.1 Layer 映射。

### F-17. ctrl 表 "clean/drain clears" 的 "clean" 未定义
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:127, :129 / §2 ctrl 表
- 证据: L127: "`addrValid` … clean/drain clears"; L129: "`dataValid` … clean/drain clears".
- 问题: "clean" 既非本文件定义的事件名（§3.7 叫 mark/redirect_clean，§3.5 叫 drain pop，CBO 里 clean 又是命令类），两处清位触发事件因此不可判定——尤其 addrValid 是否在 §3.7 mark 边即清（logical death "immediate"）只靠这个模糊缩略语支撑。
- 建议: 改写成具名事件 "§3.7 redirect-clean mark; §3.5 drain pop"（或各自的实际归属），全文唯一来源为 §3.5/§3.7 的边名。

### F-18. `stores_to_wb` 被列为本结构的 Drain/free status 输出，但 VSQ 规范称由 VSQ retire walk "feeds"
- 严重度: Minor
- 类别: 2 + 7
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:61 / §1.2
- 证据: L61: "| Drain/free status | Status aggregation (W17) … | `stores_to_wb` (retired-not-drained), …".
- 问题: VSQ §0 R4 行写 retire walk "advances the retire pointer and feeds `stores_to_wb`/fence.i"；PSQ §2 也没有 backing 该计数的状态。同一量出现两个 owner，W17 聚合到底读谁的定义不明。
- 建议: 从 L61 删除 `stores_to_wb`（或改为 "derived from L58 的 per-VSQ drained fact, 与 VSQ 计数同源"的注），唯一来源落在 VSQ §2/§3.2。

### F-19. `bank_map` 与 `byte_present` 同行两名、存储/派生不分
- 严重度: Minor
- 类别: 9 + 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:113 / §2 data 表；对照 :20, :45
- 证据: L113: "| `bank_map` / `byte_present` | `write_addr` | Per-byte `{present, bankaddr}` map; **expands combinationally to** the uniform `BytePresentW = 64` line bitmap (the forwarding key, §3.3). |".
- 问题: 表把派生量 `byte_present` 列为 data 字段（且 L43 nack 臂只承诺写 `bank_map`），而 §3.3 CAM key、L45 `byte_set` 用的是 64-bit bitmap——读者无法确定它是寄存、线网还是 entry 字段；`bank_map` 的 per-byte 位域宽度也未给出（1+BankAddrW 位 ×64？）。
- 建议: 行拆分：存储字段 `bank_map`（给宽度 `64×(1+BankAddrW)`），派生注释 "byte_present := combinational expansion"；forwarding key 处引用 expansion，而非字段名。

### F-20. `[g-14]` 在 §0 记为 CLOSED，正文却承认 residual 未落
- 严重度: Minor
- 类别: 4
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:43 / §1.1 write_addr 行
- 证据: L43: "**`[g-14]` — set-wide the re-key is stated, not merely flagged: … **the residual is the register-side confirmation, not a mechanism**".
- 问题: 冻结裁定段与端口行都称 `[g-14]` CLOSED，但同一句承认 register 侧（哪个寄存器组以 vsq_id 而非 phys idx 为键）尚未确认——把仍有残留的条目按既成事实呈现，Gate 检查时无从追踪该 residual 的归属文件。
- 建议: CLOSED 标注降级为 "CLOSED (mechanism) / residual tracked at Block §8 or StoreUnit §8"，在 §8 Open Items 落一个可核对条目。

### F-21. `line_paddr`（payload）与 `paddr`（字段）一义两名
- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:43 vs :112 / §1.1、§2
- 证据: L43 slot 载荷含 `line_paddr`；L112 字段名为 `paddr`（"this cflow's own line PA"）。
- 问题: 同一值的两端名字不同，nack 臂 "skips only `line_paddr`/`memory_type`" 需要读者自行映射到 `paddr` 行。
- 建议: 统一为 `line_paddr`（payload、字段、§3.9 引用三处同名）。

### F-22. `NsLsElemW` 在 §1 声明后全文件零使用
- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:35 / §1 Notation
- 证据: L35: "Widths per Block §2: `PsIdxW = …`, `OrbIdxW = …`, `BytePresentW = 64`, `BankAddrW`, `NsLsElemW`;"。
- 问题: 模板要求 §1 开头的宽度公式是"下表所用"的公式；`nsLsElem` 在 L41/L43 出现但从未用 `NsLsElemW` 标注宽度，成为孤儿符号（Block §2.1 已有行，L74 `ElemIdxW` 亦注明 "declared-but-unconsumed" 的先例）。
- 建议: 删除该符号，或在 L41/L43 payload 处实际使用。

### F-23. L115 的 "the STD routing loop (§3.5)" 交叉引用指错章节
- 严重度: Editorial
- 类别: 4
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:115 / §2 data 行
- 证据: L115: "the STD routing loop (§3.5) reads that set …"；而 L44 把 per-cflow byte routing 归 §3.2，caller 循环在 **StoreUnit** §3.5 #2（L44 括号引的正是它）。
- 问题: 本文件 §3.5 是 drain engine；按 §-号默认解析即指错块，加剧了 F-09 的读面混乱。
- 建议: 改为 "the STD routing loop (§3.2; caller side StoreUnit §3.5 #2)"。

### F-24. 头部 "ADRs carried" 为单条 ~4000 词句子
- 严重度: Editorial
- 类别: 8
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:9 / 头部 blockquote
- 证据: L9 从 "ADR 0043 (the authority…" 一直到 "…see §2/§7/§8**)." 无换行，内含 §14/§15/§16/§17/§20 全部裁定与 strike 注记。
- 问题: 该长句同时充当 §0/§1/§2 各条的裁定索引（多处正文以 "§20 G-xx 落点" 反向依赖它），无法逐条核对/测试；与模板 "concise — no change-history narrative" 相悖且极易与正文漂移（F-01 的 ORBSize 漂移即是一例）。
- 建议: 按 ADR 小节拆成 bullet 列表，每条只留 "ruling → 本文件落点 §" 两元组；strike 叙述迁入 §7/§8 的 delta 表（文件后部已有同类表可承接）。

---

### 统计

| 严重度 | 数量 |
|---|---|
| Blocker | 1 (F-01) |
| Major | 11 (F-02–F-12) |
| Minor | 10 (F-13–F-20, 含 F-17/F-18) |
| Editorial | 4 (F-21–F-24) |
| 合计 | 25 |

类别分布: 1×3(F-01/F-04/F-12) 2×6(F-01/F-10/F-11/F-15/F-18/F-08邻) 3×4 4×4 5×6 6×3 7×3 8×5 9×4 10×1（多重类别条目取主类别计数略）。
