## 覆盖范围与总体评价

逐行通读 `LSQv2_MergeBuffer_SubBlock_Spec.md` 全文（1–251 行，§0/§1/§2/§3/§4/§5/§6/§7/§8 全部），并按 ADR 0043 §14/§15/§16/§17/§18/§20（G-13/G-23/G-33/G-35/G-38/G-42/G-43/G-44/G-45/G-48/G-49/G-60）核对被引用的裁决原文；对 `LSQv2_Block_Spec.md` §2/§3.5(b)/§6.1/§6.4/§7/§8、`LSQv2_LoadUnit_SubBlock_Spec.md` §1.2/§3.1a/§3.4/§3.7/§3.8、`LSQv2_VirtualLoadQueue_SubBlock_Spec.md` §1.1/§2/§8、`LSQv2_VectorLSQ_SubBlock_Spec.md` §1.2/§3、`LSQv2_LSQParentCL_SubBlock_Spec.md` §1.2b W22、`LSQv2_TestbenchInjection_Spec.md` §4 #9/§6 做了点状核对。总体判断：本文件是 ADR §20 G-35（gather 被撤销）之后**未被相应重构**的一份规范——标题与 §2 已把 gather 划掉，但数据面职责、接口清单与时序条款仍按"gather 时代"的形状书写，导致三处按文本实现即出错的问题（目标寄存器写入无端口且归属与 LoadUnit 冲突；`create_vec_load.data` 语义被明示为未裁决而 N+1 `rf_write` 仍在；squash 的 mark/物理释放两段状态在 §2 无落点）。其余为大面积重复规范（participation 公式在本文件内 12 处、五个 `[g-*]` 裁决各 4 处、§7/§8 双 register）、自包含性外包给 ADR、以及 Variant B 结构缺项。发现共 26 条：Blocker 3、Major 13、Minor 7、Editorial 3。

## 本块是否应存在（结构存亡判断）

**结论：本块在 v2 交付文本中已不再承载与其实名相符的独立职责；若保留，只能缩为"per-uop 完成位图 + 首故障截断 + fire 仲裁"的薄控制结构，且其数据面（mask/`old_vd`/first-arrival 初始化）应整体并入 `LSQv2_LoadUnit`，控制面（`elem_valid`/`complete_pending`/`done`/fault 记录）应并入 `LSQv2_VirtualLoadQueue`。建议判为类别 7「冗余/应合并结构」。**

证据（全部为本文件文本）：
1. 标题与 §2 已自我撤销：line 1 `the vector ~~gather~~ cflow-return stage`；line 12 "the gather is SUPERSEDED — ADR §20 G-35: the MB **stops gathering**"；line 77 `~~data_bytes[VLENB]~~` STRUCK。而 line 7 自陈该块的存在理由正是 "the per-element bitmap is the load-bearing structure (plan-set §1: "the main reason the merge buffer is a real structure rather than a counter")" —— 该理由依附的 gather 已被撤销，剩下的就是位图与完成判定。
2. 槽位状态已退化为"另一个 per-uop 记录"：line 71 `entry_id` **就是** VLQ 的 `lq_idx`（"the slot's uop-unique identity"），line 68 另存 `rob_idx/uop_idx/tid`，line 69/70 另存 `dest_vec_reg/seqnum`；同一组字段 VLQ §2 已按 `lq_idx` 持有（`entries[i].dst_initialised`、`rob_idx`、`isvec`、mark/committed），且 `dst_initialised` 的 home 被本文件自己让给 VLQ（line 88 "the flag's home is VLQ §2 — not this block's"）。
3. 数据面职责已被 LoadUnit 认领：LoadUnit §1.2 "vector return-beat scatter" 行、§3.1a #4、§3.4 row 6、§3.7、§3.8 一致声明 "This block contributes **only** the partial write for a vector cflow"；本文件 line 88/146 却称 "the initialising write is this block's" / "the byte-merge happens **here**"（见 F-02）。两处只能有一处成立。
4. 写入者/读取者已指向别处：本块唯一的"输出"是三个完成标记 + 一个 free count（line 57–62），无数据输出口；line 21/59/193 更承认其唯一携带数据的成员 `data` 语义"是 Block §3.5(b)'s payload question，本文件不改"。
5. 谁调用它：`alloc_slot`（VectorLSQ line 49）、`vec_exec_context`（**由 parent W2a 触发**，line 50，M17 —— 本块连自己的输入生产者都不拥有）、cflow return beat/fault（LoadUnit s3）、`squash`（W13）。四个入口中三个由别的块决定形状与发射时机。
6. 合并方向与义务归并（建议）：控制面并入 VLQ —— VLQ 已按 per-uop `lq_idx` 分配/回收（VLQ §3.1 #2）、已持 `dst_initialised`、已是 `mark_committed` 的接收方；`elem_valid`、`complete_pending`、`done`、`fault_info/fault_elem/has_fault`、`vl_eff`、`mb_free_count` 改为 VLQ 的 per-entry 字段与一个完成/fire 仲裁 pass，`MergeBufferSize` 由 `VLQSize` 取代（消除一条独立容量与一条独立 squash 规则）。数据面并入 LoadUnit —— `mask[VLEN]`/`old_vd[VLEN]`/first-arrival 整寄存器初始化/EEW→SEW 扩展/`elem_of(key)` 与 reverse bank map 全部落在 s3 写路径上（LoadUnit 已声明持有）。接口归并：`alloc_slot` 消亡（VLQ 分配即槽位分配）、`vec_exec_context` 落到 `execute_vec_load` 的既有 payload（该 payload 已带 `vma_mask[VLEN]`/`old_vd[VLEN]`/`mb_index`/`lq_idx`）、`dst_initialised_set` 变成 VLQ 内部 set 边（Parent W22 可删）。测试义务归并：本文件 §6 的 20 行中，`test_ooo_arrival/test_reverse_bank_map/test_extension/test_exec_context_merge/test_whole_chunk` 属 LoadUnit 写路径，`test_per_uop_writeback/test_w5_mark_payload/test_alloc_backpressure/test_seqnum_passthrough/test_squash/test_mark_drain/test_completion_arbitration/test_zero_participation/test_stale_arrival` 属 VLQ per-uop 账本，仅 `test_first_fault/test_multi_uop_vl_new/test_vstart/test_vstart_resume/test_mask/test_unmasked_uop/test_elem_alignment_invariant/test_rewrite_mismatch_hard_error` 需要以"逻辑归属"保留（可留在被合并块）。若 architect 判定必须保留独立块，则前置条件是 F-01/F-02/F-03 三条 Blocker 先被唯一化裁决。

### F-01. squash 的 mark 与物理释放两段状态在 §2 无落点

- 严重度: Blocker
- 类别: 5
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:53 / §1.1 `squash` 行；:68 / §2 Slot State `valid` 行；:103 / §3.3
- 证据: line 53 "**Semantics are MARK, not free (ADR §20 G-42):** the mark lands in this call's cycle and makes the slot logically dead; the physical free drains asynchronously at this block's pace"; line 103 "`mb_free_count` counts a marked-not-yet-freed slot as occupied"; line 68 `valid` 行的清除者写的是 "`alloc_slot` / completion / `squash`"
- 问题: §3.3 需要同时表达"逻辑已死"与"仍占容量/尚未回收"两种事实（`mb_free_count`、liveness、§3.1 #1 filter 各自读不同的一段），但 §2 只有一个 `valid` 位且其清除者包含 `squash`。按 §2 实现，`squash` 一旦清 `valid`，`mb_free_count` 就把被 mark 的槽算作空闲，容量背压与 §6 `test_mark_drain.py` 的"marked-not-yet-freed 计为 occupied"直接不可实现；反之若不清 `valid`，§3.1 #1 的 filter 与 §3.2 候选集无法区分死活。
- 建议: 在 §2 增加两个点名字段并给唯一来源：`state_dead[i]`（mark，set by `squash`，cleared only at physical free）与 `state_occupied[i]`（容量占用，`mb_free_count` 唯一读取源），并把 line 68 `valid` 行的 "`/ squash`" 清除者删掉、改为 "set by `alloc_slot`, cleared by the physical-free pass"。三处读取者（§3.1 #1 读 logical、§3.2 #6 候选集读 logical、§1.2 `mb_free_count` 读 occupied、liveness 读 mark-or-freed）在 §2 的行上逐个点名。

### F-02. 目标寄存器的 partial write 归属与 LoadUnit 冲突，且本块无该写入的接口

- 严重度: Blocker
- 类别: 2
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:88 / §3.1 #2；:146 / §5；:51 / §1.1 cflow return beat 行；:57–62 / §1.2 CallerIfcCL outputs
- 证据: line 88 "write the byte **into the renamed destination register (`dest_vec_reg`) ... a direct partial write, NOT a write into a slot-held gather array"; line 146 "the byte-merge happens **here, on the arrival path** (§3.1 #2 — §20 G-35's per-cflow partial write + first-arrival initialisation; ... PhysRegFile write mechanics stay with WriteBack)"; §1.2 表内只有 `create_vec_load` / VLQ mark / `dst_initialised_set` / `mb_free_count`
- 问题: 本文件把 §20 G-35 的到达路径写寄存器说成本块行为，同时 §5 又说 PhysRegFile 写机制属于 WriteBack，而 §1.2 根本没有到 PhysRegFile/WriteBack 的写端口——该块最核心的新职责在接口层不存在。`LSQv2_LoadUnit_SubBlock_Spec.md` §1.2/§3.1a #4/§3.4 row 6/§3.8 却一致声明 "This block contributes **only** the partial write for a vector cflow"，并把它列入 §7 `test_coalesce.py`/`test_vector_fire_carveout.py` 义务。ADR §20 G-35 的 homes 同时列了 MergeBuffer §3 与 LoadUnit §3.1a #4，因此这是两个块各写一遍同一个写。
- 建议: 唯一化写入归属（推荐落 LoadUnit，因其 §3.4 row 6 的 s3 决策表已持有 beat 的 keys/data 与 `mb_link`），本文件把 §3.1 #2 改为"本块只据 keys 更新 `elem_valid` 并发 `dst_initialised_set`；写目标寄存器由 LoadUnit §3.1a #4 执行"；§5 line 146 的 "the byte-merge happens here" 与 "PhysRegFile write mechanics stay with WriteBack" 二选一保留。若裁定写由本块执行，则 §1.2 必须新增该输出口（transport/timing/payload/每周期写端口预算与 WriteBack N+1 写的仲裁），并同步 LoadUnit 删除其相应声明。

### F-03. `create_vec_load.data` 语义未裁决而 N+1 `rf_write` 仍生效——双写或 gather 复辟

- 严重度: Blocker
- 类别: 3
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:59 / §1.2 `create_vec_load` 行；:21 / §0 E4b；:193 / §7 G-35 表
- 证据: line 59 "what `data` carries on a value-writing completion is Block §3.5(b)'s payload question (the signature's home — **flagged for Block §3.5(a)/§3.5(b), not changed here**)"; line 21 "the PhysRegFile value write stays with WriteBack at N+1"; line 193 "`create_vec_load`'s `data` as the **register-value data path** | **STRUCK (§20 G-35)**"
- 问题: 三处文本互不相容：`data` 已不是数据通路（line 193）、N+1 `rf_write` 仍存在并写该 bundle（line 21，且 Block §3.5(b) 明写 `data` 为 `VLEN` bits）、本文件又声明自己不确定 `data` 内容。按文本实现，普通完成会把一个内容未定义的 `VLEN` 字在 N+1 写回目标寄存器，覆盖 line 88 声称的"每 cflow 部分写 + 首到达策略初始化"的结果；若为避免覆盖而令 `data` 等于最终字，则本块必须重新组装 VLEN——gather 复辟，§2 的存储收缩论证失效。
- 建议: 本文件必须自行落一条规则而非外推给 Block：推荐 "`data` 成员在向量路径上不存在/保留但不写（`rf_write` 对向量完成一律不触发，值已由到达路径写入）"，并据此同时删除 line 21 与 Block §3.5(b) 的 N+1 值写条款；唯一规范来源建议在 Block §3.5(b)（签名 home），本文件 §1.2 只引用不再并列第三种说法。§6 需相应新增一条可判定义务（普通完成后 WriteBack 不再对 `dest_vec_reg` 发起第二次写）。

### F-04. 槽位存储算术与 §2 保留的 `old_vd[VLEN]` 自相矛盾

- 严重度: Major
- 类别: 1
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:77 / §2 `~~data_bytes[VLENB]~~` 行；:72 / §2 `old_vd[VLEN]` 行；:189 / §7 G-35 表
- 证据: line 77 "The slot keeps only the **exec-context mask** (`mask[VLEN]`) and the **per-element completion bitmap** (`elem_valid`) — slot storage drops from ~`3·VLEN` to ~`VLEN + MaxFlowNum`"; line 72 "`old_vd[VLEN]` ... consumed **once**, at the **first arrival's policy initialisation**"
- 问题: `old_vd[VLEN]` 是被 §2 保留的活字段（首到达初始化必须在到达前持有它），故实际为 ~`2·VLEN + MaxFlowNum`，"keeps only mask + elem_valid" 与 "~`VLEN + MaxFlowNum`" 两处算术都不成立；同一句在 line 189 又重复一次，重复文本已发生数值漂移。
- 建议: 以 §2 字段表为唯一存储来源，把 line 77 与 line 189 的收缩句改写为对 §2 行的引用（"slot storage = §2 rows `mask[VLEN]` + `old_vd[VLEN]` + `elem_valid[MaxFlowNum]` + …"），或直接给出 `2·VLEN + MaxFlowNum` 并删除 "keeps only" 表述。若裁定期望 ~`VLEN`，则须说明 `old_vd` 由谁在到达前保存（回到 F-02 的写入归属）。

### F-05. §0 的 I5/I6（每接口每周期 ≤1 call）与 §1.1 的到达速率界直接冲突

- 严重度: Major
- 类别: 1
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:28 / §0 I5/I6；:51 / §1.1 cflow return beat 行；:49 / §1.1 `alloc_slot` 行
- 证据: line 28 "**I5/I6:** ≤ 1 call per interface per cycle; det=1"; line 51 Bound 列 "≤ LoadPorts vector cflows"; line 49 Bound 列 "≤ `VLoadPorts`"
- 问题: `LoadPorts` 在 Block §2 定义为 3（scalar load execute accept slots/cycle），因此 beat 接口每周期可达 3 call，与 I5/I6 冲突；同时 "≤ LoadPorts vector cflows" 不是数值界（vector cflows 与 LoadPorts 的关系未声明），实现者无法据此定端口。本文件又从未定义 I5/I6 的 home（是 Block 的不变量还是本块的）。
- 建议: 二选一并写死：或者本块的到达接口就是多 call/周期（则删除 I5/I6 对本文件的适用、改列 "≤ `MBBeatPorts`"，并在 §7/§2 给出该宽度与 `elem_valid` 写端口、目标写端口的算术），或者到达为 1 call/周期（则把 line 51 的 Bound 改为 "1 call"）。§0 的 I5/I6 需注明是继承自 Block §0 还是本块自有；自有则补可观测检查手段。

### F-06. §4 的 "same pass" 写-读回-发出口与 §1 的 Layer-1/FF 纪律矛盾

- 严重度: Major
- 类别: 10
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:32 / §1 首段；:135–137 / §4 Timing；:61 / §1.2 `dst_initialised_set` 行；:90 / §3.1 #4
- 证据: line 32 "All CalleeIfcCL inputs buffer into `pending_*` (Layer 1) and apply in this block's `@update_once`; slot state commits at `@update_ff`"; line 136 "the key set is written and the bitmap re-read in one pass; **since §20 G-35 the same pass also lands the beat's partial write**"; line 61 发边 "`dst_initialised_set` ... the beat that sets the slot's first `elem_valid` bits"
- 问题: 按模板 Appendix B.1，`state_*`（含 `elem_valid`）只能在 `@update_ff` 变更，且 `@update_ff` 内禁止任何接口调用；本文件却要求同一 pass 内写位图、读回位图、判完成、发 `dst_initialised_set` 与 `create_vec_load`。这既是时序矛盾，也让 §3.2 #1 "Assessment is per cycle, not only per arrival" 的实际发生层不确定。§4 又无 CL layer mapping 表可仲裁（见 F-17）。
- 建议: 把到达拆成两 pass 并写明：Layer 1 缓冲 keys/data 到 `pending_beat`；`@update_once` 由 `pending_beat` ∪ committed `elem_valid` 组合计算 next bitmap、判完成、发 CallerIfcCL；`@update_ff` 提交 `elem_valid`/`complete_pending`/`done`。line 136/137 的 "same pass" 改为 "@update_once 决策 + 下一边沿提交"，或明确声明本块使用 bypass（则在 §4 增一节 per-cycle phase ordering，说明 FF 先于 once 时哪个版本被读）。

### F-07. participation 公式在本文件 12 处重复为规范，且与指定 home 已漂移

- 严重度: Major
- 类别: 6
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:81 / §2 Participation (normative)；另见 :22, :50, :73(×2), :94(×2), :110, :156, :158, :202, :203
- 证据: line 81 "element `e` **participates** iff `vstart ≤ e < min(vl, vl_eff)` AND `mask[e]` AND `[uop_idx·(VLEN/SEW), (uop_idx+1)·(VLEN/SEW))`";对照 Block §3.5(b)（Block line 413）"Completion counts elements per the §20 G-13 participation formula (**LoadUnit §3.1a #1 — cited, not restated here**)"
- 问题: Block 与 LoadUnit 已指定 LoadUnit §3.1a #1 为 participation 公式唯一 home 并明文"只引用、不复述"；本文件把同一公式作为 normative 复述 12 处，且并非等价：本文件在窗口里用槽内本地 `vl_eff`（line 95 "`vl_eff` remains the slot's own local (the §4 truncation value), NOT a re-read of the `vl` CSR"），LoadUnit §3.1a #1 用的是端口的指令级 `vl`——首故障截断后两处集合不同，属已发生的漂移。
- 建议: 本文件只保留一处（推荐 §2 的 line 81）并显式声明"本块对 §3.4 截断后的窗口使用 `vl_eff` 代替 `vl`，为对 LoadUnit §3.1a #1 公式的**唯一本地扩展**"；其余 11 处改为 § 引用。删去 §6/§7 行内重述的完整公式（改引 §2），避免测试文本与规范文本各写一遍。

### F-08. 形状/元数据四份并存（dispatch payload / slot / `ls_insts[]` / execute port）

- 严重度: Major
- 类别: 6
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:49 / §1.1 `alloc_slot` payload；:71 / §2 shape 行；:144 / §5 `sext` 条目
- 证据: line 49 payload `(tid, rob_idx, uop_idx, seqnum, dest_vec_reg, nsLsElem, sew, eew, vma, vta, vl, vstart, fof, sext, entry_id)`;line 71 "**NOT latched (field audit, 2026-10-18): `vecMode` and `sew` are dropped from the slot ... The `alloc_slot` payload still carries `sew` for that assertion**";Block §2 `ls_insts[]` 行 "the cross-uop fields — `vecMode`, `sew`, `eew`, `nf`, `fof`, `sext` ... `vl`, `vstart`, `vma`, `vta` ... and the field is **not replicated per uop**"
- 问题: 同一批 decode/CSR 元数据同时存在于 (i) Block `ls_insts[]`（per-instruction，且明文禁止 per-uop 复制）、(ii) `execute_vec_load` 的 §20 M4 shape group、(iii) 本块 dispatch 时刻的 `alloc_slot` payload、(iv) 本块槽内 latch。本块在 dispatch 复制 `vl/vstart/vma/vta/fof/sext/eew`，与 Block "not replicated per uop" 直接对撞；`sew`/`vecMode` 的"不 latch"结论又在 line 49、line 71、line 144 三处各写一遍（三处措辞不同）。
- 建议: 明确单一来源：若完成判定只需 `vl/vstart/vma/vta/fof/sext/eew/uop_idx`，则规定它们取自 `vec_exec_context`/`execute_vec_load`（§20 M4 已把 shape 定为 port carrier）并**从 `alloc_slot` payload 删除**，或反向规定"dispatch 快照为本块唯一来源"并在 Block `ls_insts[]` 行加注例外。`sew`/`vecMode` 的审计结论合并成一处（建议 §5 "sext/ sew source" 条目），其余两处改引。

### F-09. "位图永不填满"这一主规范点名的活锁情形在本文件被删且无规则

- 严重度: Major
- 类别: 5
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:116 / §3.4 #7；:212 / §7 Gate-2 表 "a parked/**failing** uop" 行；:94 / §3.2 #1
- 证据: line 212 "narrowed to the **park only** — a never-completing uop ... A **failing** access *completes*";而 Block §6.1 step 6 原文为 "a **parked** uop (or an unfillable vector bitmap) holds the VLQ entry open"
- 问题: 主规范把 "unfillable vector bitmap" 与本块并列作为 VLQ 条目长期占用的合法情形；本文件在 §3.4 #7/§7 只保留 park，删除了本块自己的这一情形，而 §3.2 #1 的完成条件只有 "every participating element valid" 或 fault，没有任何"预期到达不会再发生"的终止项。若某 cflow 被 kill（§3.3/§20 G-16 的 dropped echo）且不被重新生成，槽位既不置 `complete_pending` 也不释放，`mb_free_count` 长期为 0，本文件无任何复位/超时/上报规则，§6 亦无测试。
- 建议: 在 §3.2 增加 #7"expected-arrival closure"：定义本块如何得知剩余 pending 元素数（例如 LoadUnit 在 kill/drop 时通知，或 §3.2 #1 的集合以"已 settle 的 cflow 集合"为界），并规定不可填满时的行为（hold + 由 squash 释放，或 raise）；或明确声明该情形在本规范集下不可能发生，并指名是哪一条别处规则使其不可能（同时把 §3.4 #7 与 Block §6.1 step 6 的措辞对齐）。

### F-10. 异步物理释放与本块所有对 `slots[]` 的扫描都无速率、无端口、无仲裁

- 严重度: Major
- 类别: 3
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:53 / §1.1 `squash` 行；:103 / §3.3；:138 / §4；:87 / §3.1 #1；:99 / §3.2 #6
- 证据: line 53 "the physical free drains asynchronously at this block's pace";line 138 "re-allocatable when the free lands (the ordinary case: next cycle)";line 103 "MARK every slot whose `rob_idx` is in the squashed instruction range (one pass, whole-slot)";line 99 "multiple slots completing same-cycle → oldest `(rob_idx, entry_id)` first"
- 问题: "at this block's pace" 与 "the ordinary case: next cycle" 都不是规则（无每周期宽度、无触发条件、无与 fire pass 的优先级），"the ordinary case" 更使 §4 的时序界不可判定。此外三处独立扫描（squash 的范围匹配、§3.2 #6 的最老 key 仲裁、§3.1 #1 的 `slots[mb_index]` 读）对同一个 `MergeBufferSize ≤ 16` 深结构发生，本文件从未给出该结构的存储类型、读写端口数或扫描宽度，违反"无无界循环、无轮询、端口显式"。
- 建议: 在 §3/§4 补三行硬约束：squash 每周期 mark ≤ `N`（给出 `N` 与 `MergeBufferSize` 的关系，或声明为组合全并行并给出宽度）；free pass 每周期 ≤ 1（或 ≤ `N`），并声明与 §3.2 #6 fire 的优先级；`slots[]` 在 §2 以一行声明为 SRAM/FF array（深度 `MergeBufferSize`，索引 `mb_index`，读端口数 = 到达 + fire + mark 所需，仲裁规则指向 §4.3）。

### F-11. §3.1 #3 的 LIVE raise 不可注入，value 半又留下 DUT 行为未定义

- 严重度: Major
- 类别: 3
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:89 / §3.1 #3 (i)/(ii)；:155 / §6 `test_rewrite_mismatch_hard_error.py`
- 证据: line 89 "a re-write that **un-sets an `elem_valid` bit** (the monotone law) or whose **keys map outside the uop's element range** ... is a **structural RAISE**";:155 "(i) **LIVE structural:** a re-write that un-sets an `elem_valid` bit ... **raises in the DUT**"
- 问题: `elem_valid` 按 §3.1 #2 只被 set（写路径只有置位），"un-set" 只能由实现 bug 产生，测试没有任何注入手段构造 red case（TB 侧 `respond_bytes` 只改 data，不改 keys 语义）；而 (ii) 把 value-equality 划为 TB 义务后，DUT 对一个"cacheable 且字节不同的重复 beat"到底保留哪一份字节，本文件从未规定——line 89 只说"没有第四种行为"，没有说结果。
- 建议: 把 (i) 拆成两句：把 monotone 定为 §2 的 invariant（附可观测检查：`state_elem_valid` 每周期只允许 OR-增长，assertion 而非测试场景），把可注入的那半（keys 越出 uop element range）留在 §6；并在 §3.1 #3 增加一句 DUT 结果规则："cacheable 且 divergent 的重复写，本块按 last-write-wins 落地，RAISE 由 TB §4 #9 触发（本块不 raise）"，与 §20 G-43 (iii) 的 NC 条款并列，使 (ii) 有可判定的 DUT 行为。

### F-12. below-`vstart` 保留值的携带者被同时判给"自己"与"兄弟 uop"

- 严重度: Major
- 类别: 2
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:125 / §3.5 #1；:23 / §0 B-5；:127 / §3.5 #3(ii)；:71 / §2 shape 行
- 证据: line 125 "on a **straddling resume** the participating cflows' first-arrival initialisation covers the below-`vstart` elements (§3.1 #2)";line 23 "**`reg_offset` is retired by construction** — one uop writes exactly one VLEN register";line 127 "The zero-participation completion and this one are the SAME case ... **both write**"
- 问题: 若每个 uop 恰写一个 VLEN 目的寄存器（`dest_vec_reg` per slot），则参与 uop 的首到达初始化只能覆盖它自己那一只寄存器，不可能"cover 完全 below-`vstart` 的兄弟元素"；本文件同时又要求 fully-below uop 自己走 vacuous completion 写自己那一只。二者只能留一。外部证据一致冲突：LoadUnit §3.1a #1 声明 below-`vstart` uop "no MB-slot activity"，而本块要求它有 alloc→`complete_pending`→fire→free 的完整槽活动。
- 建议: 建议保留本块自写路径（与 §3.2 #1/§3.5 #3(ii) 一致），并把 line 125 的"participating cflows 覆盖 below-vstart 元素"限定为"覆盖**本 uop 自己寄存器内**的 below-`vstart` 元素"；同时在 §3.5 明确声明"LoadUnit §3.1a #1 的 no MB-slot activity 仅指 cflow 形成为零，不指本块无槽活动"，或反向修订 LoadUnit 那句话。唯一来源建议落在本文件 §3.5（LoadUnit 侧只做引用）。

### F-13. §8 把规范有效性外包给 ADR，且其标称 authority 范围与实际引用不符

- 严重度: Major
- 类别: 4
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:234 / §8 标题；:236–238 / §8 register 前言
- 证据: line 234 "## 8. Open Items (register — all closed by ADR §16–§18 unless noted)";line 236 "no open item remains either ... are RULED (ADR §20 G-43 / G-45) and APPLIED at their homes"
- 问题: 标题声明由 §16–§18 关闭，但本文件实际依据的裁决绝大多数来自 ADR §20（G-13/G-23/G-33/G-35/G-38/G-42/G-43/G-44/G-45/G-48/G-49/G-60）与 §14/§15；§8 十二条全是 tombstone/落地记录，没有一条自带 normative 内容——读者必须打开 ADR 才能确认规则的效力与形状，违反 Variant B 的 self-contained 要求与"ADR 引用须携带规范要点"的约定。
- 建议: 标题改为只陈述本文件状态（如 "Open Items — register (no open item)"），并删除"all closed by ADR §16–§18"的范围断言；§8 收缩为一张 ≤5 行的"本块自有规则索引 + 依赖的外部 home 清单"，所有 tombstone 叙述（item 1–5 的 ruling 复述、item 6–12 的落地记录）移入 §7 单一表或删除，规则本身只留在其 mechanism home 一节。

### F-14. 零参与完成的写入值在本文件内被写成三种不同规则

- 严重度: Major
- 类别: 6
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:94 / §3.2 #1；:156 / §6 `test_zero_participation.py`；:219 / §7 §15 R2 表
- 证据: line 94 "the destination is initialised to the policy value at this edge (every element takes an initialisation case: `< vstart` → `old_vd`, masked-off → `vma ? ones : old_vd`, `≥ vl`/`≥ vl_eff` → `vta ? ones : old_vd`";line 156 "fire exactly ONE `create_vec_load` with the undisturbed `old_vd` per `vta`";line 219 同 line 156 措辞
- 问题: 前者是全策略混合写，后两者只提 `vta`/`old_vd`。按 §6/§7 的措辞写出的测试会放过忽略 `vma`-agnostic（ones）与 `< vstart` 分支的实现；而 Block §7 的 R2 行也用后一种窄措辞，等于跨文件同样漂移。
- 建议: 以 §3.2 #1 为唯一来源，§6 line 156 与 §7 line 219 改为 "初始化规则见 §3.2 #1（全策略混合），测试断言逐元素比较"。同时修正 `vma ? ones : old_vd` 中被遮蔽元素的变量（见 F-22 相邻的 `vma`/`mask` 术语问题）。

### F-15. 同一裁决在本文件内被写 2–4 遍，§1.0 与 §1.1/§1.2 双表并存

- 严重度: Major
- 类别: 6
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:36–43 / §1.0 Contract 表；:225–232 / §7 `[g-*]` 表；:240–244 / §8 item 1–5
- 证据: §1.0 五行 "Port | Kind | Timing | Why" 与 §1.1/§1.2 的 "Port | Caller | Payload | Bound | Semantics" 覆盖同一批端口；五个 `[g-V6..V10]` 裁决分别出现在 §0（line 10/21）、mechanism 节（§3.1 #3 / §3.4 / §3.5）、§7 表（225–232）、§8（240–244）
- 问题: 端口清单两份、每条 grill 裁决四份，是本文件膨胀的主因，也已经在 F-14/F-04/F-07 处产生措辞漂移。Block §8 已明文声明 `g-V6`…`g-V10` "No Block-side text site — each is a mechanism owned [by the sub-block]"，即本文件是唯一 home，因此文件内部再写三遍属于自我重复。
- 建议: 删除 §1.0（把 Kind/Timing 并入 §1.1/§1.2 表头，§1.0 若保留则只放"接口分类小结"一句）；`[g-*]` 内容只保留两处：mechanism home（§3.x）+ §8 的一行 register（item 名、RULED by、home 指针、test 名）；§7 的 `[g-*]` 整表（225–232）删除，其"被撤销文本"改由 §3.x 的 strike 承载。

### F-16. `VLoadPorts` 被同时用作 alloc 上界与完成 fire 宽度，主规范禁止该读法

- 严重度: Major
- 类别: 9
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:49 / §1.1 `alloc_slot` Bound；:96, :99, :148, :173, :247；Block §2 `VLoadPorts` 行（Block line 235/242）
- 证据: line 99 "**`≤ VLoadPorts` `create_vec_load` per cycle**";line 94 "`VLoadPorts = 1`, so a vacuous completion and a gathered one in the same cycle arbitrate by the same #6 key";line 247 "this block's `alloc_slot` bound is `≤ VLoadPorts` ... **CONFIRMED consistent**";Block line 235 "**the shared vector-dispatch budget** — vector load *and* store uops accepted/cycle ... a 'vector **load** uops/cycle' reading is wrong"
- 问题: 同一个参数被本文件赋予两种端口含义（dispatch accept 与 vector 完成写出），而主规范明文否定"load uops/cycle"读法；§3.2 #3/#6 的占用算术（"8 个兄弟同周期完成 → 1 个 fire/cycle → 等待 ≤ rank"）完全依赖后一种读法，却没有任何 home 声明 fire 宽度。
- 建议: 为本块的完成输出口取自己的符号（例如 `VecCompletionPorts`），在其首次出现处（§1.2）给出取值来源：若 §20 G-8 / WriteBack §1.2 确有 "VLoadPorts bound"，则引用该 home 并写 "`VecCompletionPorts = VLoadPorts`（由 §20 G-8 规定），二者数值相等但端口不同"；line 247 的 "CONFIRMED consistent" 相应改为对该等式的引用。

### F-17. Variant B 结构符合性缺项：§2 标题、状态变更纪律、Latency rationale、§7/验证约束

- 严重度: Minor
- 类别: 8
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:64 / §2 标题；:81 / §2 末；:45 / §1.1；:55 / §1.2；:130 / §4
- 证据: 模板 Appendix A item 2 "**Section titles: `Interfaces` / `Internal State` (not "Data Structures")**"、item 4 "**§2 closes with the state-mutation-discipline callout**"；Appendix B.3 "**Every interface subsection:** `> **Latency rationale:**` callout";本文件 §2 标题为 "Slot State"，§2 以 participation 段收尾，§1.1/§1.2 均无 rationale callout，§4 无 layer mapping/phase ordering
- 问题: 四项为模板对 Variant B 的强制项，缺失会传播：无纪律 callout 使 F-06 的 same-pass 读法看似合法；无 Latency rationale 使"beat 为何组合可见"无从判定；无 §7 与验证约束使 F-05/F-10/F-16 的端口/容量关系无处落地。
- 建议: §2 标题改 "Internal State (Slot State)" 并在其末补标准 mutation-discipline callout（与模板 §2 同文）；§1.1/§1.2 每行或每子节补 `> **Latency rationale:**`；§4 增 4.1 CL Layer Mapping + 4.3 Per-Cycle Phase Ordering；若参数全继承 Block，则按 Appendix A item 5 显式写 "N/A: parameters inherited from Block §2" 并在 §5 补 `MergeBufferSize`/`elem_valid`/写端口的 machine-checkable 关系。

### F-18. §1 完整性清扫未过：三个边界效应挤在一行内，combinational read 被列作 CallerIfcCL

- 严重度: Minor
- 类别: 8
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:59 / §1.2 `create_vec_load` 行；:62 / §1.2 `mb_free_count` 行
- 证据: line 59 payload 列含 "`(seqnum, tid, dest_vec_reg, data, squashed=..., fault_info=..., vl_new=...)` + `fu_real_complete` + the **per-uop-destination** vector-scoreboard set (Q40)";line 62 `mb_free_count` 行正文 "Combinational read; part of the load admission conjunction"
- 问题: `fu_real_complete` 与 scoreboard set 是本块对 IQ/FUPool/Scoreboard 的独立边界输出（ADR §20 G-45 明确它们是本块 fire 的一部分），却未各占一行 transport/timing/consumer；`mb_free_count` 依 Appendix B.2 属 "Method/Combinational read"，放在 "CallerIfcCL outputs" 表内使接口清单不可核对（Appendix C item 2）。
- 建议: §1.2 拆为四行（`create_vec_load` / `fu_real_complete` / `sb_setReg(vector)` / VLQ `mark_committed`），并把 `mb_free_count` 移入新的 §1.3 "Combinational reads / status outputs"；每行按 Appendix A item 3 声明调用站点（"called from `@update_once` only"）。

### F-19. 大量外部记号在本文件内无定义即作规范使用

- 严重度: Minor
- 类别: 4
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:7 / Behavioral reference；:20 / V16 条；:88 / §3.1 #2；:146 / §5；:28 / I5/I6
- 证据: line 7 "XS `VlMergeBuffer` + the Mgu merge stage (XS spec §5.4 vector slice) — ... (plan-set §1: "the main reason the merge buffer is a real structure rather than a counter")";line 20 "(plan-set §1 risk 1c)";line 88 "the former spliced-fragment special case stays retired, Q-10 §8.4";line 146 "(card 14)"
- 问题: `plan-set §1`、`XS spec §5.4`、`card 14`、`Q-10 §8.4`、`I1/I5/I6/I19`、`D-1=B`、`H13`、`LOD-3`、`R1-load`、`M16/M17/M20`、`E4b/E5` 在本文件内均无定义或被当作规范性依据（line 7 更把"该块为何存在"的根据外包给 plan-set），只按交付文本读无法判定。
- 建议: 把结论就地重述（例如 line 7 改为一句自己的理由："the per-element bitmap, not a counter, defines done because …"），对必须外引的记号统一在 §0 增加一张 "Inherited shorthand" 定义表（每个记号一行 + home §），删除无 home 的（`card 14`、`Q-10 §8.4`）。

### F-20. `dst_initialised_set` 的发射边与父规范 W22 行不一致

- 严重度: Minor
- 类别: 2
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:43 / §1.0；:61 / §1.2；:88 / §3.1 #2
- 证据: line 61 "On the first-arrival initialisation edge (§3.1 #2) ... **and the vacuous / below-`vstart` completion edge (§3.2 #1 / §3.5)**";Parent §1.2b W22 行 "**One fire per vector load uop, at first arrival.**"
- 问题: 本文件把发射边扩为两类（首到达 / vacuous-completion），父行的限定语只有 "at first arrival"；虽然 VLQ §2 对零参与情形也有对应说明，但端口的 exactly-once 语义在两份文本里由不同的边集合定义，接线者按父行会漏掉 vacuous 边。
- 建议: 保留本文件的更完整规则（首到达 ∪ vacuous/below-`vstart`，每 uop 恰一次），并在 §1.2 该行加注"与 Parent W22 的措辞差异：W22 需相应扩为两类边（已提请）"，由父规范成为端口语义唯一来源；本文件不再在其他处复述该端口的 payload。

### F-21. §3.2 #4 的"等待"无界且测试判据不可定

- 严重度: Minor
- 类别: 3
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:97 / §3.2 #4；:157 / §6 `test_mask.py`
- 证据: line 97 "completion **waits** ... the wait is a defensive backstop, **asserted short in tests**";line 157 "a mask arriving only at issue unblocks completion (the B-4 deadlock regression)"
- 问题: "asserted short" 没有周期界、没有触发条件、没有错误动作；§6 的 `test_mask.py` 又说 mask 只在 issue 到达——与本行"由管线构造必然先于完成"的断言重复且互相含混，读者无法判断哪个是义务。
- 建议: 把 §3.2 #4 改为二选一：要么声明"结构上不可能（`vec_exec_context` 与 `execute_vec_load` 同边由 Parent W2a 发射，必早于任何 s3 到达），故本检查为 assertion-only，界 = 0 周期"，要么给出具体界（如 `has_exec_context` False 持续 > `K` 周期则 raise，`K` 由参数给出）。§6 的 mask 义务相应收敛为一条可判定的正向断言（context 到达前后 `complete_pending` 的变化）。

### F-22. `old_vd` 同一格内既称 "born stale" 又称 "cleared"，且 Reset 列与 `mask` 行不一致

- 严重度: Minor
- 类别: 1
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:72 / §2 `old_vd[VLEN]` 行；:73 / §2 `mask[VLEN]` 行
- 证据: line 72 "Reset `—` | `vec_exec_context` (only); **born stale at `alloc_slot` — the alloc edge clears it for the new occupant (ADR §20 G-23), so the slot holds only what the call wrote**";line 73 `mask` 行 Reset `0` "cleared at `alloc_slot` (born 0)"
- 问题: "born stale"（don't-care）与"the alloc edge clears it"（置 0）互斥，Reset 列的 `—` 又与两句都不符；`mask` 用 0、`old_vd` 未定，使"未收到 context 前 vacuous 完成读到什么"不可判定（§3.2 #1 的初始化会读 `old_vd`）。
- 建议: 该格统一为一条（建议 "Reset = 0；alloc edge clears"，与 ADR §20 G-23 的"每个占位者出生即被清"一致），并把 Reset 列填 `0`；若确意保留 don't-care，则在 §2 加注"由 `has_exec_context` 门控，值不可被读"，同时确保 §3.2 #4 的门控覆盖 vacuous 分支（现已覆盖，则删 stale 措辞）。

### F-23. 仲裁失败者等待界与最小配置的占用算术不成立

- 严重度: Minor
- 类别: 5
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:96 / §3.2 #3；:99 / §3.2 #6；:18 / §0 V7
- 证据: line 96 "At `VLoadPorts = 1` with up to 8 sibling uops completing in one cycle ..., a losing slot waits ≤ (its rank in the arbitration order) cycles";line 99 "the oldest candidate is selected in a bounded number of cycles and no candidate can be starved by a stream of younger completions";line 18 "`MergeBufferSize` = one slot per in-flight vector load uop (Block §2: 16 XS-sized / 8 minimal; bound ≥ 8 = uopNum_max)"
- 问题: rank 是"完成当周期"的序，但仲裁键是 `(rob_idx, entry_id)` 的全局最老优先，晚到达的更老键候选会重新抢占，故"≤ rank"不成立（正确上界应是"候选集内更老键的候选数 ≤ `MergeBufferSize`"）；另外最小档 `MergeBufferSize = 8` 恰等于一条指令的 8 个兄弟 uop，fire 宽度 1 意味着该指令独占整个 buffer 达 7 个周期，本文件与 §0 的 "bound ≥ 8 = uopNum_max" 从未陈述这一算术后果（line 247 反而称 "CONFIRMED consistent"）。
- 建议: 把界改为 "≤（同周期与后续到达的更老键候选数）≤ `MergeBufferSize − 1`"，并在 §5/§8 补一条容量关系 "`MergeBufferSize ≥ uopNum_max + (fire 宽度为 1 时的排空深度)` 或声明最小档接受该串行化"，由 §7/验证约束（见 F-17）承载，line 247 的结论相应收敛为对该关系的引用。

### F-24. 块名/端口名仍绑定已撤销的 gather 语义

- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:1 / 标题；:5 / Consumes；:64 / §2 标题
- 证据: line 1 "# LSQv2_MergeBuffer — the vector ~~gather~~ cflow-return stage (V7/V15/V16) — SubBlock_Spec";line 5 "`alloc_slot` — the `mb_index` join";§2 通篇 `mb_index`/`MergeBufferSize`/`MergeBuffer`
- 问题: 标题已声明 gather 撤销，但块名、句柄名、参数名仍取自 gather 语义；这不是纯措辞——它使读者（及 F-01/F-02 的判断）默认本块仍持有合并数据。
- 建议: 保留 `MergeBuffer`/`mb_*` 符号（改名会跨 6 份文件），但在 §0 或标题下加一行显式声明："本块自 ADR §20 G-35 起不合并数据，`MergeBuffer`/`mb_index` 为历史名，唯一现行语义见 §2/§3"（与 Block §2 `VLoadPorts` 的 "the name is historical" 处理方式一致）。

### F-25. 继承清单含未使用参数，未编号的 W-row 引用与父规范不一致

- 严重度: Editorial
- 类别: 4
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:3 / Parent spec 行；:43, :61 / `dst_initialised_set` 引用
- 证据: line 3 "**Parent spec:** LSQv2_Block_Spec.md ... §2 (`MergeBufferSize`, `MaxFlowNum`, `BytePresentW`, `BankAddrW`)"；`BytePresentW`/`BankAddrW` 在全文件仅出现该一次；line 43/61 称 "the Parent W-row (new) routing MB → VLQ"
- 问题: 两个从未使用的参数被列入继承清单（读者会去找不存在的用法）；父规范已把该边编号为 **W22**（Parent §1.2b），本文件仍写 "(new)" 未编号，形成跨文件指针漂移。
- 建议: 从 line 3 删除未使用参数；把 "Parent W-row (new)" 全部改为 "Parent §1.2b **W22**"，端口名以 Parent W22 行为唯一来源。

### F-26. 同一信号在两个家族里仍用两个名字，本文件仅记录不解决

- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_MergeBuffer_SubBlock_Spec.md:52 / §1.1 cflow return fault 行；:107 / §3.4 注
- 证据: line 52 "**Naming (M20):** this is the live signal; the pre-Gate-2 names `flow_fault` ... and `flow_data` denote **this** channel ... not a second interface (§7)";line 107 "`flow_fault` survives only as LoadUnit's live signal *name* for the same edge ... a cross-family naming item"
- 问题: 同一端口在 LoadUnit §1.2/§3.4 仍是活名 `flow_fault`，本文件只声明"不是第二个接口"而未指定唯一权威名，后续测试文本（LoadUnit §7 多处 `flow_fault`）与本文件 §3.4 将持续并列。
- 建议: 指定唯一规范名并写清另一名为实现信号名（建议：接口层名 = `cflow return fault`/`cflow return beat`，LoadUnit 端口标识符 = `flow_fault`/`flow_data`，并在本文件 §1.1 行加"端口标识符见 LoadUnit §1.2"），把该对应关系从 §7 的删除表中移出（§7 属 v1 delta，不该承载现行命名映射）。
