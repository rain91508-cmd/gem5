## 覆盖范围与总体评价

- 范围：`LSQv2_LSQParentCL_SubBlock_Spec.md` 第 1–117 行（§0 Inherited Frozen Decisions、§1 Interfaces、§2 Internal State）。用 `_TEMPLATE_CL_Block_Spec.md` Appendix A（Variant B 子块契约）与主规范 `LSQv2_Block_Spec.md` §3（278–446）逐条点状核对，未通读主规范全文，未读 reviews/status/plans/pymtl3。
- 结构符合性总体合格：§1 标题为 `Interfaces`、§2 为 `Internal State`、§1 以显式 `§1.3 CallerIfcCL Outputs` 结尾、§2 末尾有 state-mutation-discipline callout（行 116）。Variant B 硬要求基本满足。
- 端口闭合性核对结论：本块 §1.1（行 26）声明"所有对外端口 = Block §3.1 表 verbatim，本节不复述签名"，故端口集合按构造（by-reference）与主规范 §3.1 相等，无"仅在子块定义"的孤儿端口。但显式枚举发生在 §1.3，且两处差集非空：**主 §3.1 CallerIfcCL out 集合 − 子块 §1.3 枚举 = {`iq_dispatch_echo`}（漏）**；**子块 §1.3 枚举 − CallerIfcCL-out 应含集 = {`translate_result`(实为 in，误置)、`snoop_resp`(实为 combinational out，非 CallerIfcCL，误置)}**。二者构成闭合性/分类缺陷（F-06/F-08/F-09）。
- 总体判断：可实现，但存在 1 个 Blocker（V10 与 cflow 路由行直接冲突）、多条 Major（mesh 列语义反转、reader_guard 自相矛盾、I5 与 W4 多调用冲突、§1.1 verbatim 的自包含宣称与 §3.1 权威外移矛盾、双"最终权威"），需实现者猜测处较多。

### F-01. §0 V10 "parent 从不见 cflow" 与 W6a/W4/W5 携带 cflow 的路由行直接冲突
- 严重度: Blocker
- 类别: 1 / 2
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:20 / §0；证据行 LSQv2_LSQParentCL_SubBlock_Spec.md:67,65,66 / §1.2b
- 证据: 行 20「**V10:** … the parent never sees flows **or cflows**」；行 67 W6a「`generation_alloc(tid, cflows: [(cflow, uop, …)] ≤ MaxFlowNum)` — One LRQ entry per load cflow」；行 65 W4「a **per-cflow call: ONE slot per call**」
- 问题: V10 用绝对措辞宣称 parent 从不接触 cflow，但父块自己的 §1.2b 路由行让父块逐 cflow 转发（W6a 载荷即 `cflows` 列表）。规则直接冲突：按 V10 实现会让父块拒绝/透传不掉带 cflow 标识的消息，按 W6a 实现则违反 V10。
- 建议: 将 V10 改写为"parent 不计算 cflow、不持有任何 per-entry cflow 队列状态"，明确"路由 cflow-keyed 消息 ≠ 持有 cflow 状态"；唯一权威表述落在 §0 V10，路由行不重复该口号。

### F-02. §1.2a reader_guard 行自相矛盾：既"PSQ-INTERNAL、parent 不持有该行"，又"经本 mesh 行读"
- 严重度: Major
- 类别: 1 / 7
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:38 / §1.2a
- 证据: 行 38「**PSQ-INTERNAL, g-PE RULED** … **there is no publication and nothing else acts on it — the parent holds NO row for it.** This mesh row is therefore the read surface ONLY: five of the nine readers … read the PSQ's per-entry guard bit combinationally **through this row**」
- 问题: 同一行既说父块不持有该行、guard 完全 PSQ 内部，又说跨结构读者（RAW P0–P3、StoreSet LFST walk）"通过本行"组合读该位。若 guard 不经父块，父块 mesh 表不应列出它（冗余且误导）；若经父块，则"PSQ-INTERNAL、parent holds NO row"为假。二者不可同时成立。
- 建议: 二选一并删另一面。若 guard 纯 PSQ 内部，则从 §1.2a 删除此行（改由 PSQ §3.6 声明读面），§1.2a 只保留真正经父块 mediate 的行；若经父块，则去掉"parent holds NO row"，在 §2 说明父块对该读面不持 FF 仅做 alias。

### F-03. §1.2a 首行把 Reader 列与 Read 列写反，与其余各行语义相反
- 严重度: Major
- 类别: 9 / 3
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:34,36 / §1.2a
- 证据: 表头行 34「| Reader | Read | Producer (owner) |」；行 36 首格 Reader=「**Q-5′ dispatch-latched pending table**」、次格 Read=「LoadUnit …, StoreUnit …」；对比行 37 Reader=「LoadUnit / StoreUnit kill filters」、Read=「committed-redirect register」
- 问题: pending table 是被读的数据（应落 Read 列），LoadUnit/StoreUnit 才是读者（应落 Reader 列）。首行与第二行起所有行的列语义正好颠倒，实现者无法判定"谁读什么"。
- 建议: 把行 36 首格改为读者（LoadUnit/StoreUnit/向量 per-uop gate），次格改为 `state_pending_lq` 及其字段。列语义统一为 Reader=消费者、Read=数据、Producer=owner。

### F-04. §0 I5 "每 interface ≤1 call/cycle" 与 §1.2b 前导及 W4 多调用界冲突
- 严重度: Major
- 类别: 1 / 10
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:16 / §0；证据行 49,65 / §1.2b
- 证据: 行 16「**I5:** ≤ 1 call per interface per cycle everywhere … (multi-entry payloads)」；行 49「each row ≤ 1 call/port/cycle」；行 65 W4「superseding the former single-call list-payload inference … ≤ **storeAddrPorts + VStoreAddrPorts calls/cycle**」
- 问题: I5 用"interface"+"multi-entry payload"约束每周期 1 次调用，但 W4 明确**废弃** list-payload、要求 per-cflow 多次调用（≤N calls/cycle），且 write_addr 未在任一处声明为 MULTI-INTERFACE（不同于 §3.1 的 `alloc_tlb_txn`）。interface 与 port 混用导致 I5 字面与 W4/§1.2b 冲突。
- 建议: 统一术语为"per-port ≤1 call/cycle"，并在 §1.2b 或 PSQ §1.1 显式声明 `write_addr` 为多接口（每 STA lane 一 port）；I5 的"(multi-entry payloads)"限定改为描述 W6a 类合并调用，不再作为全局唯一形式。权威落 §0 I5 + §2.3 port census。

### F-05. §1.1/§0 的"本 spec + Block §3 定义整个对外面"与主 §3.1 把 execute 载荷权威外移到 LoadUnit/StoreUnit §1.1 矛盾
- 严重度: Major
- 类别: 4 / 2
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:9,26 / §0 preamble, §1.1；证据 LSQv2_Block_Spec.md:288 / §3.1
- 证据: 行 9「**Self-contained for the external surface:** this spec + Block §3 define the whole external surface」；行 26「All external ports are the Block §3.1 table verbatim」；主行 288「**The exact rows are LoadUnit §1.1 and StoreUnit §1.1 — those are the authorities; the v1 rows below are retained only to show which callers stay compatible**」
- 问题: §1.1 声称 verbatim 绑定 §3.1 表即可完整确定对外面，但 §3.1 自己的 execute_load/execute_store_addr 行标注为 v1-frozen baseline、非契约，真正载荷在 LoadUnit §1.1/StoreUnit §1.1。故"self-contained for the external surface"为假：实现者必须另开子块 spec 才能拿到 v2 scalar execute 签名。
- 建议: §1.1 改为"外部 execute 载荷的权威在 LoadUnit/StoreUnit §1.1（经本 spec 引用纳入），本 spec 不复述"，删去"define the whole external surface"的绝对宣称；或在本 §1.2b 给出权威指针表。唯一来源应为子块消费者 spec，父块只引用。

### F-06. §1.3 CallerIfcCL Outputs 枚举漏掉 `iq_dispatch_echo`
- 严重度: Major
- 类别: 6 / 8
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:98 / §1.3；证据行 61 / §1.2b W1g
- 证据: 行 98 枚举「…`tlbi_sync_comp`, `bc_contribution`, `snoop_resp`」无 `iq_dispatch_echo`；行 61 W1g「`iq_dispatch_echo(cluster_id, iq_local_id, entry_id, mb_index, dest_vec_reg)` — … Layer 1 → IQ」；主行 317 有该 CallerIfcCL out 行
- 问题: `iq_dispatch_echo` 是主 §3.1 的 CallerIfcCL 输出、且本块 W1g 实际从父块发起，但作为对外输出汇总的 §1.3 未列出。枚举不完备，与 §1.1"verbatim 含所有对外口"闭合性冲突。
- 建议: 在 §1.3 补入 `iq_dispatch_echo`，并注明其由 W1g 发起；唯一枚举落 §1.3（签名仍指回 §3.1/§3.5(d)）。

### F-07. §0 同时把 ADR 0042 列为 carried authority 又将 ADR 0043 称为"唯一权威"，最终仲裁者未定义
- 严重度: Major
- 类别: 1 / 4
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:7,22 / §0（header, §0 bullet）
- 证据: 行 7「**ADRs carried:** … 0042 (anchor law), [0043] … **the authority for every vector/cflow mechanism in this spec**」；行 22「**ADR 0043 …: the ruling authority for every vector/cflow mechanism this spec wires**」
- 问题: 一处把 0042 列为被携带 authority，另一处称 0043 为唯一最终 authority。当 0042 anchor law 与 0043 某裁断冲突时无仲裁顺序说明，实现者需猜测。
- 建议: 在 §0 增一句 authority order（对齐主 §3.7：plan R9 > spec S3 > block spec > sub-block，ADR 0043 覆盖其冲突的 vector 章节），明确 0042 是否被 0043 局部 supersede；唯一权威顺序落 §0。

### F-08. `snoop_resp` 被放入 CallerIfcCL Outputs 小节，但其传输类型是 combinational
- 严重度: Minor
- 类别: 2 / 9
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:98 / §1.3；对照行 30
- 证据: 行 30「`snoop_resp` is the one combinational same-cycle output」；行 98 把 `snoop_resp` 列在「CallerIfcCL Outputs」；主行 320 传输列为「combinational」
- 问题: 同一端口在两节传输类型标注不一致（combinational vs CallerIfcCL 小节归类），违反 Appendix B.2 transport taxonomy。
- 建议: §1.3 标题保持 CallerIfcCL，将 `snoop_resp` 移出并单列"(combinational output)"，或在 §1.3 明确"snoop_resp 为 combinational，非 CallerIfcCL"。唯一来源：主 §3.1 transport 列。

### F-09. `translate_result`（in/CalleeIfcCL）被列在 §1.3 "CallerIfcCL Outputs"
- 严重度: Minor
- 类别: 8 / 9
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:98 / §1.3
- 证据: 行 98「`translate_result` (**the DTLB response — the input direction: the parent receives it and fans it out** …)」
- 问题: Variant B §1 末节应枚举本块对外的 CallerIfcCL 输出；把输入方向端口塞进 Outputs 小节，虽自注为 input，但破坏小节语义与端口闭合性核对。
- 建议: 将 `translate_result` 移出 Outputs，归入 §1.1 的 CalleeIfcCL 输入处置说明；§1.3 只保留真正 out。

### F-10. W18a 完整复述 `insert_load`/`insert_store` 外部签名，与 §1.1"不复述签名"重复且形成第二份易漂移副本
- 严重度: Minor
- 类别: 6
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:81 / §1.2b W18a；对照行 26,62
- 证据: 行 26「this section does not restate their signatures」；行 81 W18a「`insert_load(seqnum, tid, pc, strictly_ordered, …, sre_id)` … `insert_store(…)`」逐项列出
- 问题: W2/W18a 全量复述外部 insert/execute 签名（虽经核对与 §3.1 当前一致），构成对外签名的第二处副本，违反"no legacy/dup"；一旦 §3.1 或 LoadUnit/StoreUnit §1.1 改动即漂移。
- 建议: W18a/W2 载荷列改为引用（"签名见 §3.1/LoadUnit §1.1，仅新增 pending-latch 语义"），不复述字段清单。唯一来源：外部签名落 §3.1，v2 scalar 落 LoadUnit/StoreUnit §1.1。

### F-11. §1.2b 行内引用 `W4:58 / W4a:79 / W4b:80` 与实际文件行号（65/86/87）不符
- 严重度: Minor
- 类别: 4
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:51 / §1.2b
- 证据: 行 51「W4a/W4b are deliberately placed AFTER W20 (`W4:58` vs `W4a:79`/`W4b:80`)」；实际 W4 在行 65、W4a 在行 86、W4b 在行 87
- 问题: 括号内数字是历史行号锚点，交付文本中无处对应，属悬空引用，误导定位。
- 建议: 删除该数字锚或改为语义描述（"W4a/W4b 排在 W20 之后"）。

### F-12. pending table AMO 字段命名 `amo_sq_phys_idx` 与 W18b/§1.2a 的 `amo_pending`/`sq_phys_idx` 不一致
- 严重度: Minor
- 类别: 9
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:111 / §2；对照行 82,36
- 证据: 行 111「Fields: {…, `amo_sq_phys_idx`, `sc_rec_ref`, mb_index}」；行 82 W18b「`amo_pending` (`lq_idx → sq_phys_idx`)」；行 36「StoreUnit (`amo_rec`/`sc_rec` …)」
- 问题: 同一 AMO/SC 配对数据在三处用三种名字（amo_sq_phys_idx / amo_pending / sq_phys_idx；sc_rec_ref / sc_rec），且 `sq_phys_idx` 在主 §3.1 明确"= VSQ id 不是 PSQ slot"，命名漂移易致接线错误。
- 建议: 统一字段名（记录字段用 `amo_sq_phys_idx`，读端口/查询名用 `amo_pending`，并注明二者同指一 datum）；sc_rec/sc_rec_ref 统一。唯一来源：§2 记录字段定义。

### F-13. `state_stores_to_wb[tid]` 未声明写入者/聚合事件（对比 `state_free_sq` 有 §3.4/§19 来源）
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:106 / §2
- 证据: 行 106「`state_stores_to_wb[tid]` | FF int | aggregated PSQ canWB-not-yet-acked count (drives `has_stores_to_wb`)」
- 问题: 只说"aggregated"，未说明在哪个 @update 点、从 PSQ 哪个字段聚合写入，读者与写者闭合不完整；而同类 `state_free_sq`（行 107）标明了来源与发布式。
- 建议: 补写入者（PSQ canWB 未 ack 计数）与聚合事件（@update_ff latch 自 §3.4 组合读），并说明与 §3.1 status read `has_stores_to_wb`（combinational）的关系，避免与 §3.4 发布表重复承载。

### F-14. §1 小节编号 1.1 → 1.2a → 1.2b → 1.3，缺基线 §1.2
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:28,32,49,96 / §1
- 证据: 行 28「### 1.1 External」；行 32「### 1.2a Combinational-read mesh」；行 49「### 1.2b Internal wiring table」；行 96「### 1.3 CallerIfcCL Outputs」
- 问题: Appendix A rule 7 允许字母后缀，但前提是保留原基线小节；此处 1.2a/1.2b 无 §1.2 父节，编号语义不完整。
- 建议: 增设 `### 1.2 Internal interfaces` 作为父节，或把二者并入 §1.2/§1.3 常规编号。

### F-15. `state_free_sq` 自称"child free count 的 latched snapshot"，但发布式含 PSQ `free_credits`，非单一 child snapshot
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:107 / §2；对照主行 321
- 证据: 行 107「latched per-cycle snapshots of child free counts … **`state_free_sq` semantics …: the backward bus publishes `min(VSQ-free, floor(free_credits / 2))`**」
- 问题: "snapshot of child free counts"暗示直接锁存 VSQ 空闲计数，但实际是 VSQ-free 与 PSQ `free_credits` 的跨两 child 组合函数，且 `[g-7]` 是"早指示"非最后防线（行 107 后注），措辞与语义有张力。
- 建议: 改述为"per-cycle latch of the §3.4 发布的 `min(VSQ-free, floor(free_credits/2))` 组合值"，删除"snapshot of child free counts"的单源暗示。

### F-16. `dcache_load_pa_req` 列为 parent 发起的 CallerIfcCL 输出，但 §1.2b 无对应 W-row
- 严重度: Minor
- 类别: 3 / 7
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:98 / §1.3；对照行 72 W10
- 证据: 行 98「… `dcache_load_pa_req`, `dcache_store_pa_req` (cflow-beat payload width …)」；行 72 W10 仅覆盖「PSQ write engine → D-Cache port … `dcache_store_pa_req`」
- 问题: store 侧 PA 请求有 W10 承载边，load 侧 `dcache_load_pa_req` 无 W-row 承载边，§1.2b 覆盖不闭合（不对称）。
- 建议: 增补 load 侧 D-Cache PA 请求的 W-row（或说明其由 LoadUnit 直通、经 parent alias 的具体边），使 §1.3 声明的输出与 §1.2b 承载边一一对应。

### F-17. "sole owner … children have none"（§0/§1）与 §1.3 "child through a parent-provided bridge"及 W10/W15 由 child 驱动并存，own 与 drive 术语未分层
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:9,28,98 / §0,§1.1,§1.3；对照行 72,77
- 证据: 行 9「owns **every** external port … (children have none)」；行 98「(or by a child through a parent-provided bridge …)」；行 72 W10 Edge「PSQ write engine → D-Cache port」；行 77 W15「MergeBuffer → WriteBack ports」
- 问题: 绝对宣称"children have none"，但实际 store/load 写回与 dcache 请求由 PSQ/MergeBuffer 驱动、parent 仅名义持有/桥接。own（声明所有权）与 drive（物理发起）未区分，易误读为所有外部口都由父块逻辑发起。
- 建议: 把"children have none"精确化为"children 不**声明/拥有**外部端口；可由 child 经 parent-owned bridge 物理发起"。唯一来源：§1.3 前言一句定义 own/drive。

### F-18. pending table "holds … no age key of its own" 与其携带 `sq_snap`/`ss_dep.sq_idx`（VSQ-id，用于 is_not_before 序判）张力
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:111,116 / §2
- 证据: 行 111「{…, `sq_snap`, `ss_dep{valid, sq_idx, strict}`, …}」；行 116「it holds no address, no data and no age key of its own, and it is not an ordering frontier」
- 问题: `sq_snap` 是 dispatch 时的 VSQ-id 快照、正是 §3.4 frontier 谓词 `is_not_before(frontier, sq_snap)` 的比较键，称"无 age key"与本块自身用法矛盾，易使实现者误删该字段。
- 建议: 将"no age key"限定为"不自行**建立**年龄（不持有 VSQ 序结构）"，明示它**携带** VSQ-id 快照作为引用键；唯一来源：§2 该行措辞。

### F-19. §0 首段"the parent … owns the request fan-in/fan-out (… TLBI)"与主 §4 子块计数及"twelve"关系不清
- 严重度: Editorial
- 类别: 4
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:9 / §0 preamble
- 证据: 行 9「instantiates the **twelve** v2 child sub-blocks (Block §4's map, rows 4–15) plus the amended v1 DTLBProbeCL」
- 问题: "twelve … plus the amended v1 DTLBProbeCL"是否意味着 DTLBProbeCL 不在这 12 之内、实为 13 个被实例化块？计数关系需一句澄清，否则 §4 行区间与"twelve"对齐不明。
- 建议: 明确"12 个 v2 子块 + 1 个 amend 的 v1 DTLBProbeCL = 13 实例"，并确认 rows 4–15 恰为 12 行。

### F-20. 正文充斥 strike-through/追踪器编号（F-12/H11/PT-H11/PAR-26/g-* /RULED/CLOSED/STRUCK）构成变更史叙述
- 严重度: Editorial
- 类别: 6
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:30,42,51 等 / §1 全域
- 证据: 行 42「**H11/PT-H11 (CLOSED for this file):** …」；行 51「(the earlier "above" pointer was an insertion artifact — PAR-26)」；行 9「~~recovery staggering FSM~~」
- 问题: Appendix C.12 要求"no change-history narrative"，本文以大量裁决/缺陷编号与删除线承载历史，规范点被叙述性批注淹没，降低可实现清晰度（非误导，属冗长）。
- 建议: 保留必要 supersession（Appendix B.3 允许），将纯过程性缺陷编号与"this pass 的改动/CLOSED for this file"类批注移入 §8 Open Items 或删除；规范正文只留最终规则。

### F-21. §0 D1-R2/I4 用"retire_ready_frontier"，与 §1.2a/主 §3.4 的"retire_ready"同物异名
- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_LSQParentCL_SubBlock_Spec.md:17 / §0；对照行 39
- 证据: 行 17「the parent publishes the last two as `retire_ready_frontier`, §3.4」；行 39「the **five** VSQ-id frontiers (`st_addr_ready`, `drain`, `visibility`, `retire_ready`, **`data_ready`**)」
- 问题: 同一 frontier 在 §0 称 `retire_ready_frontier`、在 §1.2a 称 `retire_ready`，命名不统一。
- 建议: 统一为 `retire_ready`；唯一来源 §3.4 发布表。
