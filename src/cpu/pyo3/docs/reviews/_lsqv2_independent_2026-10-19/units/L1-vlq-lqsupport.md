# L1 — VLQ (`LSQv2_VirtualLoadQueue_SubBlock_Spec.md`) + LQSupport (`LSQv2_LQSupport_SubBlock_Spec.md`) 独立评审

## 覆盖范围与总体评价

- 全文逐行通读两文件（VLQ 215 行、LQSupport 184 行，含全部密集表格与 strikethrough 文本）；结构契约对照 `_TEMPLATE_CL_Block_Spec.md` Appendix A #3/#4/#5、Appendix B.1/B.3、Appendix C #2/#3/#5/#12；端口/术语/参数以点状 Grep 核对 `LSQv2_Block_Spec.md`、`LSQv2_LoadQueueReplay_SubBlock_Spec.md`、`LSQv2_LoadUnit_SubBlock_Spec.md`；ADR 0043 只核 §20 G-33/G-35/G-38/G-42/G-48/G-14/G-16、§15 R2、§16 的相关 bullet。
- 总体：两块的**单一职责划分本身可成立**（VLQ = 程序序账本、LQSupport = 槽 id/匹配 parts library），但**交付文本尚不可实现**。四个 Blocker 全部落在"分配/回收闭合"与"关键符号宽度"上：`lq_idx` 一名两宽（本文件说槽索引、LRQ/Block 按年龄键比较）；§20 G-48 的 hold 使 `ld_wb_ptr` 停在已完成/已死 entry 上、直接推翻 §3.3 自己的 normative 定义；hold 的唯一交付面 `lq_free_edge` 在两文件 §1 中都没有任何端口或读条目；LQSupport §3.6 对环形 ROB slot 使用被同文件 §1.1 F-48 明令禁止的裸 `≥` 谓词。
- 重复/冗余面确有应合并者：`release_violation_match` 与 `release_match` 谓词完全相同（F-17）；空闲度三处并行表示无一致性不变式（F-15）；credit/C20 一条规则在四处重述且 live 规范无可观察 owner（F-21）。hash CAM 与 mask CAM **不应**合并（key 空间与谓词不同、mask 不含行地址），但二者的合成规则在自称 match definitions home 的文件里缺失（F-18）。
- Variant B 契约：两文件 §2 末尾均有 state-mutation-discipline callout，LQSupport §1.4 与 VLQ §1.3 均显式声明 "None / purely reactive"（合规）；但 VLQ §1 未以 CallerIfcCL Outputs 结尾，LQSupport §1 全部子节缺 per-interface latency rationale（F-23），VLQ 的 rationale 文本还与 B.1 层次规则冲突（F-24）。
- 统计：Blocker 4 / Major 17 / Minor 9 / Editorial 3（共 33 条）。

---

### F-01. `lq_idx` 一名两宽：本文件声明为 slot index，消费者按 `LQIdW` 年龄键比较

- 严重度: Blocker
- 类别: 1 / 2 / 9
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:29（§1 前导）/ :36（§1.1 `mark_committed`）/ :98（§3.3）/ :203（§7 G-33 行）；对照 LSQv2_LoadQueueReplay_SubBlock_Spec.md:142、LSQv2_Block_Spec.md:130–131
- 证据:
  - VLQ:29 "**`LQIdxW` (the slot index — the width every returned `lq_idx` carries)**"
  - VLQ:203 "the returned `lq_idx` (§1.1) **is the slot index**"
  - LRQ:142 "`¬rar_full ∨ ¬is_after(uop.lq_idx, ld_wb_ptr)` — the compare is over **`LQIdW`**, the load age key"
  - Block:131 "`LQIdW` … the width every `is_before`/`is_after`/`is_not_before` compare over `lq_idx` runs at"
- 问题: 同一 token `lq_idx` 在本文件被固定为 `LQIdxW`（VLQSize=120 → 7 bit），而 LRQ 的 `C_RAR` wake 与 RAR 的 `deq_not_block` 都在 `LQIdW` 年龄键空间对它做 `is_after`。7 bit 槽索引不含 §20 G-33 存在的 2 位扩展，跨 ring wrap 后该比较必错；ADR §20 G-33 恰恰把"一个符号同时指槽索引与年龄键"列为**已拒绝**方案（"the ambiguity §20 G-18 removed on the store side"）。同时 :98 用同一 token 表达"lifetime-protected"的持有对象（槽），:36 用它做 entry 寻址（槽），:203 又用它做年龄引用。
- 建议: 拆成两个符号并把唯一定义处锁在 Block §2 宽度表：`lq_idx`（`LQIdxW`，槽索引 —— `mark_committed` payload、MB `entry_id`、§3.3 hold 的持有对象、`dst_initialised[lq_idx]`）与 `lq_id`/`lq_pos`（`LQIdW`，年龄键 —— `ld_wb_ptr`、`lq_snap`/`boundary_pos`、RAR/LRQ 存储并参与比较的引用）。本文件 §1.1 payload 列与 §1.2/§2 每处引用须显式标注二者之一；:203 的"the returned `lq_idx` is the slot index" 若保留，则必须同时改写 LRQ/RAR 的比较对象，二者不可并存。

### F-02. §20 G-48 的 hold 把 `ld_wb_ptr` 冻在"已完成"或"已死"entry 上，推翻 §3.3 自己的 normative 定义

- 严重度: Blocker
- 类别: 1 / 2 / 5
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:100 / :98 / :46 / :123 / :110（§3.4 step 1）
- 证据:
  - :100 "`ld_wb_ptr` must mean *"the oldest load uop that has not finished executing"* … Freeing at ROB retire would lag completion and **over-register**"
  - :98 "**`state_deq_ptr` does not advance over it** and `free_count` does not return its slot — until every D-Cache response issued under that uop's cflows has landed"
  - :46 "`ld_wb_ptr` … = the oldest not-yet-completed load **uop**"
  - :123 "a cancel-MARKED hole holds `state_deq_ptr`"
- 问题: 按文本，(a) 一个 **已 mark 完成**但 echo 未落地的 uop、以及 (b) 一个被 squash **逻辑死亡**、永远不会完成的 uop，都会把 `state_deq_ptr` 冻结在其位置上；于是导出的 `ld_wb_ptr` 既不是"oldest not-yet-completed"，也不是任何活 uop 的位置，而 RAR 注册条件与 LRQ `C_RAR` unblock 正是以该 frontier 为唯一判据（:100 明确如此）——结果就是本行自己判定为错误的 over-registration，且无界分析、无 §6 断言。ADR §20 G-42(ii) 另规定 "a marked entry never holds a frontier, so retire/drain/visibility advance over it before it frees"，与本文件"marked hole 停住 deq_ptr"直接冲突。
- 建议: 二选一并给出唯一来源。(i) 采纳 G-42 的 skip 术语：`state_deq_ptr`（即 `ld_wb_ptr`）**越过** marked 及 completed-but-held entry，另设独立的 recycle cursor 决定槽何时可再分配——则 §3.3 需重写为两个 frontier。(ii) 保留现规则，则必须改写 :46/:100 的语义定义（"oldest not-yet-released"），并在 §3.3/§5 给出 RAR/LRQ 的受影响的界（hold ≤ D-Cache latency）与 §6 的 over-registration 断言。当前文本两种读法互斥。

### F-03. hold 的唯一交付面 `lq_free_edge` 在两文件的 §1 都没有任何端口或读条目

- 严重度: Blocker
- 类别: 4 / 5 / 8
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:98 / :213 / :44–49 / :53；对照 LSQv2_LoadQueueReplay_SubBlock_Spec.md:167、:75–77
- 证据:
  - :213 "the §3.3 hold … **reads `lq_free_edge` and nothing else**"
  - :98 "the LRQ delivers it as the `lq_free_edge(lq_idx)` condition (LRQ §3.5)"
  - :53 "**None.** The VLQ never calls out"（§1.2 四行全为对外的 export）
  - LRQ:77 唯一的 CallerIfcCL 输出是 "calls the LoadUnit's `kill_cflow`"
- 问题: 本结构**每一次**物理 free（全部 squash mark、全部 fault 完成、§4.1 step 2 的扫描）都改读 LRQ 的 `lq_free_edge`，但 §1.1 没有 LRQ→VLQ 的输入端口、§1.2 没有"读兄弟结构 committed 状态"的条目、§1.3 声明从不 call out；LRQ 侧也只在 §3.5 散文里"delivers"，其 §1 无对应输出。该条件在两侧都无承载面 → 按文本不可构造；同时 §1 的完整性 sweep（Appendix C #2）不通过。
- 建议: 在 §1.2 增行 "combinational read of LRQ committed state: `lq_free_edge(tid, lq_idx)` → bool（宽度/更新时刻/哪一步读）"，或在 §1.1 增 LRQ→VLQ 的 CalleeIfcCL 输入（含 per-cycle bound 与 payload），并在 §4.1 指定它被消费的步骤号；唯一规范来源应为该接口行，:98/:213 只作引用。ADR G-48 的 homes 写的是 "VLQ §3.2/§3.4"，与本文实际落点（§3.3/§8）也需一并对齐。

### F-04. §3.6 用裸 `rob_idx ≥` 在环形 ROB slot 空间做 range 判定，与同文件 F-48 纪律及 ADR homes 冲突

- 严重度: Blocker
- 类别: 1 / 2
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:130–132；对照 :39（F-48）
- 证据:
  - :132 "**`entries[i].rob_idx ≥ boundary_rob_idx` when `include_inst`** … strictly after (`>`) when `¬include_inst` … the test keys on `rob_idx` alone"
  - :39 "A bare modular `<` on wrapped pointers is wrong across a wrap; the comparison is on the extended (never-wrapping) count space"
  - :130 "The shared squash-mark rule (RAR + RAW — F5-27; **the home**)"
- 问题: 本文件自己把裸模比较列为缺陷类（F-48），却在被声明为 home 的 §3.6 对 ROB slot 索引（环形，必然 wrap）使用裸 `≥`/`>`：跨 wrap 的 squash 会漏杀较老的 entry 或误杀较新的 entry，属功能性错误。此外 ADR §20 G-38 把 `LoadQueueRAR` 记为 **NOT dependent** 并规定 "No CAM over `rob_idx`"，§20 G-42 把 `LQSupport` 记为 NOT dependent（"this library's slot-id primitive is untouched by it"），而 G-42 给 RAR/RAW 的 home 是"各自的 §3 free laws"——本文件无权为该两结构裁定该谓词。
- 建议: 删除 §3.6 的 `rob_idx` 裸比较，改为引用 Block §0 的 wrap-aware range 谓词（`is_not_before`/`is_after` 在 ROB-id 空间的对应行，或 §20 G-38 给 VLQ 的 `lq_snap` 同类机制），并把 mark/free law 的 home 交回 RAR §3 / RAW §3；§3.6 至多保留一句"本 primitive 只提供 FL-2 的异步 drain"。若坚持保留 §3.6 为 home，需先由 ADR 显式授权。

### F-05. 扫描停止条件自相矛盾：hole "无条件终止" 与 marked hole "被越过"

- 严重度: Major
- 类别: 1 / 3
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:96 / :98 / :142
- 证据:
  - :96 "it **stops at the first entry that is not `allocated ∧ committed`** — … the first hole terminates the walk **unconditionally**"
  - :98 "a cancel-MARKED hole … **stops the walk exactly as any hole does, and is passed** — its physical free — only on a pass whose hold has cleared"
- 问题: 同一 pass 内，hole 既"无条件终止扫描"又"可被越过"；越过 marked/fault-held hole 之后扫描是否继续（其后 entry 能否一并释放）、`freed_count` 如何计数均未定义。§4.1 step 2 只重复"stops it and passes only when its hold has cleared"，同样给出两个互斥读法。
- 建议: 在 §3.3 写单一谓词并作为唯一来源，例如："scan advances over slot at position p while `(allocated[p] ∧ committed[p] ∧ hold_cleared(p)) ∨ (¬allocated[p] ∧ marked ∧ hold_cleared(p))`；否则停止"，并显式说明越过的 marked hole 不计入 `freed_count` 但计入 deq_ptr 位移；§4.1 step 2、§3.4、§4.2、§6 各行改为引用该行。

### F-06. "free pool" 幽灵机制与 "identical to FL-2" 的失实类比

- 严重度: Major
- 类别: 1 / 4 / 6
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:102；另见 :63 / :64 / :98 / :110 / :190；对照 :85 / :111
- 证据:
  - :102 "Freed entries return to the **free pool** at the next edge … **identical to LQSupport FreeList FL-2** per drained slot"
  - :111 "**The enqueue pointer does NOT roll back: new dispatch allocates forward-only**"
  - :85 "one extended position per request starting at `state_enq_ptr`"
- 问题: §2 无任何 free list / free pool 状态，分配严格是 `state_enq_ptr` 前向单调 + window wrap；"returned to the free pool" 暗示第二个分配来源，与 forward-only 规则冲突（5 处 + 一条测试义务 :190 都要求断言 "free-pool return"，不可执行）。同时 FL-2 的实质是 ≤ `free_width`/cycle 的 drain，本结构一次 pass 可释放 ≤ `VLQSize`，"identical" 为假。
- 建议: 全部改写为"槽在 `state_enq_ptr` wrap 至其位置且 `free_count` 覆盖它时变为可分配"；:102 改为 "same next-edge visibility rule as FL-2, **but with no drain**（本结构一次释放整个连续前缀）"；§6:190 的 "free-pool return" 断言改为 deq_ptr 位移 + `free_count` 回升。唯一来源：§3.3。

### F-07. 谓词使用未定义的 `alloc_pos`，且把 extended counter 当数组下标

- 严重度: Major
- 类别: 3 / 4
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:114 / :110 / :96；对照 :72 / :2（§2 字段表）
- 证据:
  - :114 "**`alloc_pos ≥ boundary_pos` when the boundary instruction dies**, `alloc_pos > boundary_pos` when it survives"
  - :96 "(`entries[i]` for `i` from `state_deq_ptr` to `state_enq_ptr − 1`…)"
  - :72 "the physical slot is **`ptr mod VLQSize`**, wrap legal"
- 问题: §2 的 entry 字段（allocated/rob_idx/isvec/committed/dst_initialised/retired/debug_paddr）中**没有 `alloc_pos`**，也未声明"如何由物理槽 i 反查其 extended position"；§3.3/§3.4 直接把 `LQIdW` 单调计数空间的值写成 `[0,VLQSize)` 的循环下标。跨 wrap 后谓词与循环边界都会错，且 §3.4 step 1 的单 pass 窗口 `[squash_from, state_enq_ptr)` 无法映射到物理槽。
- 建议: 两种落法择一：(a) §2 增 `entries[i].alloc_pos`（`LQIdW`）字段行（写入者 `enq_alloc`、无清除者、唯一读者 §3.4 谓词）；(b) 全文统一写成显式形式 `pos = state_deq_ptr + k`、`slot = pos mod VLQSize`。定义唯一 home 为 §2（字段）+ §3.4 step 1（谓词）。

### F-08. cancel 窗口未钳位，`cancel_count ≤ VLQSize` 可被合法输入违反

- 严重度: Major
- 类别: 3 / 5
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:110 / :114 / :39
- 证据:
  - :110 "`squash_from` = `boundary_pos` or `boundary_pos + 1` … up to `state_enq_ptr` — `cancel_count = state_enq_ptr − squash_from ≤ VLQSize` entries, in the one pass"
  - :114 "The exact snapshot convention … is the emitter's — Commit §2/§3, Block §6.6 — cited here, not re-derived"
- 问题: 若 `lq_snap`（= `boundary_pos`）落在 `state_deq_ptr` 之下（已 dequeue 的位置，本文件既未禁止也未声明由谁保证），则 `cancel_count` 超过 `VLQSize`，单 pass 上界与"walk covers exactly the canceled window"同时失效，且扫描会触及已释放位置；`boundary_pos > state_enq_ptr` 时该式为负，未定义行为。
- 建议: §3.4 step 1 写明 `squash_from := max(squash_from, state_deq_ptr)`、`cancel_count := max(0, state_enq_ptr − squash_from)`，并加一条硬断言 `state_deq_ptr ≤ boundary_pos ≤ state_enq_ptr`（若该断言由发射方保证，则由 Block §6.6 持有并在本文件仅引用；两处不可都当自己的）。

### F-09. 字段闭合性：`debug_paddr` 无写入源、`dst_initialised` 无读取者、`dst_initialised_set` 无法表达多 uop 同周期

- 严重度: Major
- 类别: 5 / 7 / 3
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:71 / :36 / :68 / :37 / :211；§6 全体 :183–193
- 证据:
  - :71 "`debug_paddr` … `mark_committed` (**optional**) — … no admission-edge write and no clearer"
  - :36 payload 为 "`(tid, marks: [(lq_idx, rob_idx)]`"（无 paddr）
  - :68 "the per-uop 'has the destination been initialised' fact **lives here, on the ledger**"
  - :37 `dst_initialised_set` payload "`(tid, lq_idx)`"，"1 call"
- 问题: `debug_paddr` 唯一声称的写入者 `mark_committed` 不携带 paddr → 该字段永不可写（死字段，且 §6 无任何义务）；`dst_initialised` 只有 set/clear，既无 §1.2 export、也无 §3 任何 gate、§6 无测试，而真正需要该判定的 MergeBuffer 用自身 per-element bitmap 作 first-arrival 检测器（:211 被划掉的句子仍如此说）→ 该字段是 MB 状态的无读者副本；`dst_initialised_set` 每次只带一个 `lq_idx` 且 1 call/cycle，同周期多个 uop 首次初始化无法表达（丢失还是硬错误，未写）。
- 建议: `debug_paddr` 二选一（在 `mark_committed` payload 增列 paddr，或删除字段并在 §7 记 XS 差异）；`dst_initialised` 要么连同端口一并删除（唯一 home 回归 MB per-element bitmap），要么在 §1.2 增 export 行 + §3 指明读取者 + §6 增断言；`dst_initialised_set` 的 payload 改为与 `mark_committed` 同构的列表形式，或写明"同周期多于一个即硬错误"。

### F-10. §8 宣告 "CLOSED / 无 open item"，同文件却说 Parent W-row 编号仍未赋

- 严重度: Major
- 类别: 1 / 4
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:215 / :211 / :37 / :4 / :38
- 证据:
  - :215 "**No open item remains in this file** — both register entries above are closed"
  - :211 / :37 "the Parent W-row number is **the Parent owner's to assign** / is the Parent owner's **to number**"
  - :4 头注只写 "plus the Parent **W-row (new)** routing MB → VLQ"（无 W 号）
- 问题: 该 W-row 在本文件内被两次明确说成他人尚未给出，而 §8/结尾把它记为 CLOSED 并宣称全文件无开放项；按交付文本这是一条无标识的悬空引用（§1.1 端口的传输面）。同类问题见 :38 "**no residual remains**"，其成立完全依赖 MB/parent 文本、本文件无法自证。
- 建议: §8 恢复一条带 owner 的 open item（"parent W-row 编号待赋"），或直接在 §1.1/§4 写明已分配的 W 号；所有 "no residual / closed" 型跨文件断言改为 "引用 X §Y（本文件不裁定其闭合）"。

### F-11. §3.1 #4 的准入断言依赖未声明的 redirect 输入，并违反 "never a lookup key"

- 严重度: Major
- 类别: 1 / 4
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:87；对照 :39、:114
- 证据:
  - :87 "the request's `rob_idx` is **not flushed by the active redirect** … this is the backstop"
  - :39 / :114 "`boundary_rob_idx` rides for asserts/diagnostics only, **never a lookup key**"、"**no CAM over `rob_idx`**"
- 问题: 要在 admission pass 判定 "not flushed by the active redirect"，本结构必须拿到当前 redirect 的 boundary（§1 无该端口、§2 无该状态、§1.2 的 `recovering` 只是 parent FSM 的视图，不含 boundary 值）；一旦拿到，它就是拿 `rob_idx` 做准入判据，与同文件两处绝对禁令正面冲突。ADR §20 G-38 给 VLQ 的是 "range in position space"，rob_idx 只作诊断。
- 建议: 删除 §3.1 #4 后半句（准入级 rob_idx backstop），把"新分配不得落在被标死的位置上"降级为 §4.1 step 5 的位置断言（`new_pos ≥ state_enq_ptr` 且 window 未满），并把 same-cycle enqueue-cancel 的过滤责任明确写在 parent §3.1（唯一来源）；本文件不得保留需要 boundary 的判据。

### F-12. R2 零参与集合的枚举在本文件内有两个不同版本，测试按少一类的版本写

- 严重度: Major
- 类别: 6
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:92 与 :131（三类）对照 :188 与 :202（两类）
- 证据:
  - :92 / :131 "`vstart ≥ vl` — legal RVV — every element masked off, **or the uop's range lying wholly outside the window**"
  - :188 "a vector uop whose participating set is EMPTY (`vstart ≥ vl` — legal RVV — **or every element masked off**)"
  - :202 "a uop with an empty participating set (`vstart ≥ vl`, **or all-masked**)"
- 问题: 同一条裁定的触发集合出现 3 类 / 2 类两个版本，§6 的 `test_zero_participation_completion.py` 与 §7 的 delta 都只覆盖 2 类 → 第三类（uop range 完全落在窗口之外）无任何断言，而它正是 LoadUnit §3.1a #1 participation 公式的第三个交集项。ADR §15 R2 本身只列 2 类，故还需裁定第三类是否属本规则。
- 建议: 以 LoadUnit §3.1a #1 的 participation 公式为唯一来源，§3.2 #2/§3.5/§7 改为引用该公式而非重列枚举；若保留枚举则 :188 补齐第三类并加对应 case，:202 同步。

### F-13. §4.3 仍保留 cycle 1 → cycle 3 的恢复时间线，与"单周期 mark"裁定冲突

- 严重度: Major
- 类别: 1 / 10
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:166 / :168；对照 :24 / :112 / :116 / :157 / :53
- 证据:
  - :166 "### 4.3 Recovery timeline (**matches parent §4.2, XS P0/P2/P3**)"
  - :168 "**Cycle 1**: the cancel-MARK … → **cycle 3** report + FSM exit"
  - :24 "the multi-step phase sequence and its `≤ 3` bound are **retired**"
  - :112 / :53 step 3 的 report 是 "**a combinational read**"
- 问题: report 既被声明为同周期组合读（§1.3/§3.4 step 3），又被放进 cycle 3；§4.3 作为时序 home 保留了已废止的三步相位叙述，实现者无法确定恢复期长度（也影响 §3.4 step 2 的 "no dispatch in flight" 与 NACK 确定性论证）。
- 建议: §4.3 改为一行："mark 与 report 同周期（组合），`recovering` 的退出时刻归 parent §4.2"；标题删除 P0/P2/P3；§4 的唯一时序来源为 §4.1 的步骤序。

### F-14. FreeList 复位值缺失，初始可分配性按文本无法闭合

- 严重度: Major
- 类别: 3 / 5
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:80–88（§2 表无 Reset 列）/ :30 / :82 / :84
- 证据:
  - :30 "`headPtr + prior_confirmed_this_cycle + offset < tailPtr`"
  - :82 "`state_free_list[size]` | FF list[int] | idle entry ids; **reset `0..size−1`**"
  - :84 "`state_fl_count` | FF int | free slot count"（无复位值）
- 问题: `state_fl_head`/`state_fl_tail`/`state_fl_count`/`state_free_mask`/`state_cam_*`/`state_alloc_window` 均无复位值；`can_allocate` 是严格不等式，若 tail 复位为 0 则复位后**没有任何槽可分配**（五个消费者全停），若为 `size` 则须与 "reset 0..size−1（全部 idle）" 建立明确对应。模板 Appendix C #5/#8 要求复位覆盖 §2 全部结构。
- 建议: §2 增 Reset 列并给出 `head = 0, tail = size, free_slot_cnt = size, free_mask = 0`（CAM key 复位策略一并写明），或在 §3.5 首行给出复位不变式 `free_slot_cnt == tail − head == size`。该复位规则唯一 home 应为 §2（或 §3.5），不能留在描述性括号里。

### F-15. 空闲度由三种并行表示承担，无一致性不变式

- 严重度: Major
- 类别: 7 / 1 / 3
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:30 / :34 / :84 / :85
- 证据:
  - :30 判据用 `headPtr`/`tailPtr`
  - :34 "`empty` / `valid_count` … `free_slot_cnt == 0` / `size − free_slot_cnt`"
  - :85 "**the mask, not the `free` call, gates reuse**"
- 问题: 同一"可分配槽集合"由 `tail − head`、`free_slot_cnt`/`state_fl_count`、`state_free_mask` 三处表达，文本未给三者关系或写入次序；`can_allocate` 读前者、`empty`/`valid_count` 读中者、复用门读后者。三者漂移时，`rdy()` 与 `can_allocate` 会给消费者不同答案 —— 而 LRQ/PSQ 的 atomic combined `do_allocate(k)` 门（"`free_count ≥ k`"）正建立在其中之一的值上。
- 建议: 合并为两态（保留 `head/tail` + `state_free_mask`），令 `free_slot_cnt` 定义为 `tailPtr − headPtr` 的组合式导出（§2 该行删字段、改为 derived）；并在 §3.5 写 invariant "每 edge 满足 `free_slot_cnt == tail − head == size − PopCount(mask) − outstanding_allocations`"（可检查式，含检查时刻）。唯一 home：§3.5。

### F-16. `free` 直写 committed state，且同周期 alloc/free 的优先与可见性规则缺失

- 严重度: Major
- 类别: 1 / 8 / 10
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:85 / :33 / :90 / :147 / :168（§2 无 `pending_free` 行）
- 证据:
  - :85 "`free(mask)` **writes the accepted bits here** at full width"（`state_free_mask` 是 FF）
  - :90 "all `state_*` mutated **only in `@update_ff`**; `write`/`free`/`do_allocate` **buffer into pending lists** (Layer 1)"
  - :168 "no slot allocatable in the cycle its `free` call landed"
- 问题: Layer-1 的 `free` 同时被描述为"写入 committed `state_*`"和"buffer into pending lists"，二者不可同时成立（Appendix B.1 禁止 Layer 1 变更 state_*，而 §2 根本未声明任何 `pending_free_*`）；若 mask 在 accept 周期即成 committed，则同周期 `can_allocate` 可见该位，直接与 :168 的断言冲突。同一周期 squash `free` 与 generation `do_allocate` 并存时谁先、`can_allocate` 是否含 `prior_confirmed_this_cycle` 之外的本周期 free，也全无规则。
- 建议: §2 增 `pending_free_mask`（Layer 1 wire，`@update_ff` 合并进 `state_free_mask`），§3.5 增同周期仲裁一行："accept 的位自下一 edge 起参与 drain；本周期 `can_allocate` 不可见；`do_allocate` 与 `free` 同周期时 head 增量先于 tail 增量结算"。唯一 home：§3.5 + §4 phase ordering（:147 需相应改写）。

### F-17. `release_violation_match` 与 `release_match` 谓词完全相同，应合并

- 严重度: Major
- 类别: 7
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:62 / :63 / :113–114 / :165 / :100–101
- 证据:
  - :62 "`release_violation_match` | combinational read | `(query_key) → one-hot mask` — match kind 2"
  - :63 "`release_match` | combinational read | `(line_key) → one-hot mask` — match kind 3"
  - :113–114 kind 2 "exact equality `entry_key == query_key` (16-bit hashed)"；kind 3 "exact equality against the hashed release line address"
  - :165 测试把 "kind-2/3 exact-equal + near-miss" 写成**一张**真值表
- 问题: 两 kind 在同一实例、同一 16-bit 空间（§3.1 只定义**一个** RAR hash）、谓词字面相同，仅参数名 `query_key`/`line_key` 不同 —— 典型的"高度相似应合并"。若设计本意是两条不同 hash（load 端 vs release 端），则 §3.1 缺第二个公式，按文本无法实现区分；§6 的合并真值表也证明交付文本没有可实现的差异。
- 建议: 合并为单一 `exact_match(key)`（§1.2 一行 + §3.3 一行），两个调用点分别在 RAR §1 / §3 注明传入 key 的来源；唯一 home：§3.1（hash 公式）+ §3.3（谓词定义）。若保留两名，必须先在 §3.1 增补第二条 hash 公式并把 §6 的真值表按 kind 拆开。

### F-18. hash 假阳性/假阴性 policy 与两个 CAM 的合成粒度规则双双缺失

- 严重度: Major
- 类别: 3 / 4
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:94–106 / :112 / :72 / :116 / :9
- 证据:
  - :100 "`low[i] = paddr[6+i] ^ paddr[49−i]`"（44 位折成 16 位）；:106 "Key = `paddr[27:4]`"（丢弃 `paddr[63:28]`）
  - :72 "entry matches iff `(query_mask & entry_mask) != 0`"（key 仅 64-bit byte-present，**不含行地址**）
  - :116 "the consumer applies its own `allocated`/age/flag filters **on top**"
- 问题: (i) 两个 key 都是必然产生别名的折叠，文件既未声明假阳性的后果上界（只造成保守注册/多一次 replay？还是可能造成漏检？），也未声明是否存在 full-PA 复核面（§2 只存 hashed key），更未声明"假阴性不可能（等式保持的纯函数）"这一安全前提；也未声明支持的 PA 位宽上限（`paddr[49]` 之上、`paddr[27]` 之上的行为）。(ii) `overlap_match` 的 key 不含行地址，单独使用可跨行假命中；它与 kind-1（line+word 比较）的先后/合成规则（是否 `kind1 ∧ overlap`、是否 kind-1 选候选后 mask 精判、结论冲突时以谁为准）在自称持有 "the match definitions"（:9）的本文件完全缺席。因此两个 CAM **不应**合并（key 空间与谓词不同），但"谁先、谁精"这一条必须补写。
- 建议: 在 §3.3 之后增设小节 "Alias and granularity policy (normative)"：写明 RAR/RAW 各自 key 的位覆盖与别名方向、`no false negatives` 的论证（折叠保持等式）、假阳性对消费者的后果上界、以及是否提供 PA 复核面（若需提供，§1.2 须有对应方法）；合成式建议下放 RAW §3（消费者语义）为唯一 home，本文件只声明两个谓词与别名 policy，并让 §6 各加一条别名/跨行负向用例。

### F-19. 五个实例的参数不闭合：`free_width` 越位重述、`require` 无落点、ORB/PSQ 实例无参数

- 严重度: Major
- 类别: 2 / 3 / 8
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:21 / :36 / :26；对照 LSQv2_Block_Spec.md:239、:257
- 证据:
  - LQSupport:36 "**`free_width`** = 4 (XS)"；:21 "including `require(size % freeWidth == 0)` are reproduced exactly"
  - Block:239 "`free_width` | 4 | **LRQ FreeList** free DRAIN RATE … Declared **here** because §2 is the one width home … **no sub-block spec re-states it**"
  - Block:257 "`LRQSize % free_width == 0`"（仅此一条约束）
  - LQSupport:26 实例清单含 **ORB**，:36 的宽度清单只有 RAR/RAW/LRQ/PSQ
- 问题: (i) 本文件重述 `free_width = 4` 的字面值，直接违反 Block §2 的 one-width-home 禁令（该值本身即由 ADR §20 G-14 引入并只把 `require` 约束到 `LRQSize`）；(ii) `require(size % freeWidth == 0)` 被声明为逐字复现，但对 RARSize=96/RAWSize=56/PSQSize/ORBSize 无任何校验节约定 —— Variant B 无 §7，本文件也未声明参数继承范围；(iii) ORB 实例只在清单里出现一次，其 `size`/`alloc_width`/free 触发点全无；PSQ 实例的 free 只有 §1.1a 的文字。
- 建议: 删除字面 `= 4 (XS)`，改为 "free_width — 见 Block §2.3"；在 §0 增一条 machine-checkable 约束 "∀ 本 primitive 实例：`instance.size % free_width == 0`，否则配置硬错误"，并请 Block §2.6 补齐 RAR/RAW/PSQ/ORB 各条；为 ORB/PSQ 各补一行（size、alloc_width、free 触发点），或把它们移出实例清单、只在 §1.1a 保留"由 PSQ §1.1/§3.6 实例化"的引用。

### F-20. "pacing pair" 两臂前提互相矛盾，且引用 LoadUnit 章节错位

- 严重度: Major
- 类别: 1 / 2
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:37；对照 :32（`count ≤ alloc_width`）、:124、:174；LSQv2_Block_Spec.md:238；LSQv2_LoadUnit_SubBlock_Spec.md:119（#2）与 :120（#3）
- 证据:
  - :37 "(i) cflow generation is paced at **1 cflow/cycle per pipeline** … and (ii) … the one atomic combined `do_allocate(k)` can take **a maximal uop's whole cflow set** (the coalesce stage **emits one uop's set per pass** — LoadUnit §3.1a **#2**…)"
  - :37 "`k > MaxFlowNum` is unreachable by construction … and is a hard raise" / "no legal generation edge can hard-raise"
  - LoadUnit:120（#3）"this block is the per-cycle **union's assembler** … `generation_alloc`'s **one call per cycle**"
- 问题: 若生成按 1 cflow/cycle/pipeline 节流，则单周期 `k` 是"各 pipeline 本周期所出 cflow 的并集"（scalar ≤ `LoadPorts`=3 + 每 vector pipeline 1），永远取不到"整 uop 的 cflow set"；反之若 coalesce 一次带走整 set，则 (i) 的节流为假，且并集（多个 coalesce record + 3 个 scalar accept）可 > `MaxFlowNum`=16，此时 §1.1 的 `count ≤ alloc_width` 与"legal stream 不会 hard raise"同时失效。该 bullet 自称"改任何宽度前先读的见证行"，但两臂不能同时作规范。引用也错：`#2` 只讲 "one translation + one dcache beat per cflow"，装配与宽度规则在 `#3`。
- 建议: 把该 bullet 改写为单一可判定规则："`k` = 本周期 `generation_alloc` 并集大小；其上界由 LoadUnit §3.1a #3 的 assembler 规则给出；`alloc_width` 取该上界，`MaxFlowNum` 作为过宽安全界保留"；删除 "emits one uop's set per pass" 与 "`k > MaxFlowNum` unreachable by construction"（或改指 #3 的构造性论证）。唯一 home：LoadUnit §3.1a #3 + Block §2.3，本文件只声明 primitive 侧 bound。

### F-21. C20/credit 一条规则在四处重述，且保留的 live 容量界无可观察 owner

- 严重度: Major
- 类别: 6 / 5 / 8
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:45 / :49 / :51 / :169 / :174 / :184
- 证据:
  - :49（被划掉段落内的 bracket）"it remains **the only** credit/free-list relation THIS file states"
  - :45 "What THIS file states is **the capacity bound only**. Gap recorded at §8."
  - :51 "**Capacity bound (LIVE — F5-4):** `credits ≤ psq_free_list.size + orb_free_list.size`"
  - :169 "this block test drives the FreeList PRIMITIVE only; it **cannot observe** the PSQ-owned credit counter"
- 问题: 同一条 strike + 同一条 capacity bound 以三种略有出入的措辞出现在 4–6 处（:49 与 :45 对"是否为本文件唯一声明的关系"表述不一），live 规则与废止文本混排，读者需自行解析才能取出规范内容；而 `credits`/`psq_free_list`/`orb_free_list` 既非本文件状态（:51 自认归 PSQ），§6 又自认不可观察 → 一条无 owner、无接口面、无测试的 live 规范。模板 (f) 与 Appendix C #12 明令"no change-history narrative"。
- 建议: 删除 :45/:49/:174/:184 的历史叙述（§7 保留一行 delta 即可），live 文本只留一句："本 primitive 不声明任何 credit 关系；credit 的 capacity/conservation 唯一 home = PSQ §3.7/§6/§7 + Block §7 R2"，并把 `credits ≤ …` 移入 PSQ。若坚持留在本文件，须给出可观察面（export）与 §6 断言，否则降级为引用而非规范。

### F-22. §1.2 缺 `recovered enq_ptr` 的组合读条目（§1 完整性 sweep 不通过）

- 严重度: Minor
- 类别: 8
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:44–49；对照 :53 / :112 / :135 / :176
- 证据:
  - :53 "the redirect report (§3.4 step 3) is **a combinational read by the dispatch router**"
  - :135 "`ld_wb_ptr` … recovered-`enq_ptr` (§3.4 step 3)"
  - :176 "the dispatch router reads `free_count`/**`enq_ptr`** combinationally (§3.6)"
- 问题: 被四处引用的组合读面在 §1.2 表格中无行（无宽度、无消费者列、无取值时刻），而 §1.2 是唯一声明"谁读我"的位置。
- 建议: §1.2 增行 "`enq_ptr` | dispatch router (rdy()/NACK) | `state_enq_ptr`（`LQIdW` 年龄键空间）"，并把 :112/:135/:176 改为引用该行（唯一 home = §1.2）。

### F-23. Variant B §1 结构：结尾位置与 per-interface latency rationale

- 严重度: Minor
- 类别: 8
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:53 / :55；LSQv2_LQSupport_SubBlock_Spec.md:26–41 / :55–65 / :67–72 / :76
- 证据:
  - VLQ:53 `### 1.3 CallerIfcCL Outputs` 之后，:55 仍有一段 "**Latency rationale (per port):** …"
  - LQSupport §1 的 :26/:55/:67 三个子节均无 "> **Latency rationale:**" callout（两文件的 "None" 声明本身合规）
- 问题: Appendix A #3 要求 §1 **以** `CallerIfcCL Outputs` 结尾；Appendix B.3 要求每个接口子节各带一条 latency rationale。VLQ 的 §1 以集中式 rationale 收尾且未按子节拆分；LQSupport 完全没有 rationale callout（其 §4 表与 :147 phase note 不能替代）。
- 建议: VLQ 把 :55 前移至 §1.2 之后、§1.3 之前，或拆成 §1.1/§1.2 各自的 callout；LQSupport 为 §1.1（alloc/free 两条路径）、§1.2（write delay 与 match 同周期）、§1.3 各补 "> **Latency rationale:**"。

### F-24. mutation discipline 与 §4.1 step 6 / Appendix B.1 正面冲突

- 严重度: Minor
- 类别: 8 / 1
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:78；对照 :146 / :76
- 证据:
  - :78 "pointers move **only inside the VLQ's `@update_once`**"
  - :146 "6. `@update_ff`: commit `entries`/**pointers**/watermark/`free_count_reg`"
  - LQSupport:90 的写法是正确形式（"mutated only in `@update_ff`"）
- 问题: B.1 规定 Layer 5 是唯一变更 `state_*` 的 site；该行按字面允许 `@update_once` 改指针，并与自己的 step 6 冲突，属可传播的结构违规（实现者可能把 next-state 直接写回 FF）。
- 建议: 改为 "pointers' **next state** is computed only in `@update_once` and **committed only in `@update_ff`**"，并把 pending 命名与 §2 的 `pending_*` 行对齐。

### F-25. 容量导出三行语义互斥或名不副实（`free_count` / `free_count_reg` / `valid_count`）

- 严重度: Minor
- 类别: 6 / 9
- 位置: LSQv2_VirtualLoadQueue_SubBlock_Spec.md:47 / :76 / :48
- 证据:
  - :47 "`free_count` … `VLQSize − valid_count` (**committed state**; freed-this-cycle entries count from the next edge)"
  - :76 "`free_count_reg` … the **registered, pre-scan** free count … as taken at the previous `@update_ff`, read **before** this pass's scan runs"
  - :48 "`valid_count` … `enq_ptr − deq_ptr`"
- 问题: 任一周期的 `free_count` 读点就是上一 edge 注册的 committed 值，两行实为同一数，却分别标注两种时刻并声明"不是第二个 owner"，读者会以为存在两套门限；`valid_count` 实为 window 占用（含 marked-not-yet-freed、completed-but-held 的 entry），与其名字及 :96 "the free pool guarantees no `allocated` entry lies outside it" 的 occupancy 含义不同，直接影响 `empty`/`full` 的可信度。
- 建议: 删除 `free_count_reg` 字段行、令 §3.1 #1/§4.1 step 5 直接读 §1.2 的 `free_count`；或保留并在 :76 明写 "alias of §1.2 `free_count`（同一时刻同值）"。`valid_count` 改名 `window_count` 并在 :48 补 "≠ `allocated` 计数：marked-not-yet-freed 与 held entry 均计入"。

### F-26. `free_slot_cnt` 与 `state_fl_count` 双轨命名，§8 的 "declared spelling" 声明为假

- 严重度: Minor
- 类别: 9 / 1
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:34 / :84 / :184
- 证据:
  - :34 "`empty` / `valid_count` … `free_slot_cnt == 0` / `size − free_slot_cnt`"
  - :84 "`state_fl_count` | FF int | free slot count"（§2 唯一声明的计数变量）
  - :184 "the undeclared symbol `free_entries` is gone — **the declared spelling is `free_slot_cnt`** (§1.1's table)"
- 问题: §2 声明的名字是 `state_fl_count`，§1.1 的公式与 §8 的断言都用 `free_slot_cnt`，该符号在 §2 无行 → §8 的"declared spelling"按文本不成立，且 `empty`/`valid_count` 定义在未声明符号上。
- 建议: 统一为 `state_fl_count`（§2 为唯一 home），或把 §2 行改名 `state_free_slot_cnt` 并保持 §1.1 引用一致；:184 的 "undeclared symbol … is gone" 属变更史，一并删除。

### F-27. parts library 越位承载消费者语义：§3.6 的 mark law 与 `free` 行的 G-16/G-14 细节

- 严重度: Minor
- 类别: 6 / 9
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:130–136 / :33 / :168；对照 :9
- 证据:
  - :9 "it … **holds no LSQ semantics** beyond the match definitions"
  - :33 "under ADR §20 G-16 an entry whose **TLB response** is still in flight is *marked*, not freed … a one-call return covers `LRQSize` only when nothing is held"
  - :134 "**MARK is not free (§20 G-42):** … The physical FreeList return is asynchronous"
- 问题: 通用 primitive 的接口行嵌入 LRQ 的 G-16 释放策略（ADR 把 G-16 的 homes 列为 PSQ/LRQ/StoreUnit/LoadUnit，不含 LQSupport），§3.6 又把 G-42 的 mark-vs-async-free 时序搬进一个被 ADR 明确记为 NOT dependent 的库；:136 一面说"structure-specific pointers 写在消费者侧"，一面在本节写 RAR/RAW 的 mark 语义。同一条 G-16 scoping 在 :33/:168/:184 三处重述。
- 建议: §3.6 收缩为"本库只提供 FL-2 的异步 drain；squash mark 与 free law 的唯一 home 在 RAR §3 / RAW §3"（与 ADR G-42 homes 对齐）；:33 只保留 "accept 全宽、drain ≤ `free_width`"，G-16 措辞移入 LRQ §3.5，:168 改为引用。

### F-28. 库内单消费者/无使用者项未标注；"避免三次重述"的立论对每个 match kind 都不成立

- 严重度: Minor
- 类别: 7
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:9 / :67 / :112–114 / :65 / :88 / :38
- 证据:
  - :9 "Without one shared spec the hash and the three match kinds would be **re-derived three times**"
  - :67 "`LqMaskModule` (**instantiated by RAW**)"；:112 kind 1 "(RAW store-side query)"；:113–114 kind 2/3 "(RAR …)"
  - :65 "`num_read`/`num_write` = 3 … recorded … **not because of arbitration**"
- 问题: 每个 match kind 实际只有一个消费者（容器与 write-delay 模型才是共享项），故立论只对结构成立、对 kind 不成立；`num_read`/`num_write` 自认无 normative 用途（模板 Appendix C #2 要求"仅完备性"的接口须明写）；`state_alloc_window`/prealloc 只服务 RAW，却在 §2 全局声明而不绑定实例。结论：hash CAM 与 mask CAM 是**互补**而非重叠（不应合并，mask key 不含行地址），应合并的是 kind 2/3（见 F-17）。
- 建议: intro 一句限定"共享的是容器 + write-delay 模型，match kind 各自单一消费者"；:65 标注 "(informational; no CL-side use)"；:88 加 "(RAW instance only)" 并给 `alloc_width` 的来源。

### F-29. VLQ 不属 FreeList 消费者的分工理由在集合内无处声明，却又以 FL-2 为比对基准

- 严重度: Minor
- 类别: 9 / 5
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:26（实例全集）；LSQv2_VirtualLoadQueue_SubBlock_Spec.md:102 / :63 / :148（FL-2 parity）
- 证据:
  - LQSupport:26 "instantiated by RAR …, RAW …, LRQ …, PSQ …, ORB …"（无 VLQ/VSQ）
  - VLQ:148 "alloc-not-seeing-freed-same-cycle (**FL-2 parity**)"
- 问题: 槽回收在集合内有两套机制（VLQ 的 ring/单调指针 vs LQSupport 的 FreeList），但没有任何文本声明 VLQ/VSQ 被有意排除及其理由；本文件反而两次以 FL-2 为"identical/parity"基准，读者无法判断这是分工还是遗漏，也不清楚为何要对齐一个自己并不实例化的 primitive。这是本次评审的"职责重叠"问题的直接答案：分工可成立，但**分工声明缺失**。
- 建议: 在 LQSupport §1.1 实例清单后补一行 "非消费者：VLQ/VSQ —— 其 entry 顺序即程序序，槽回收由 window wrap 与 free 计数决定，不需 FreeList"（唯一 home 放在列出实例全集处）；VLQ §3.3/:148 把 "identical to FL-2" 改为 "same next-edge visibility, no drain"（与 F-06 合并处理）。

### F-30. `state_cam_key[consumer][size]` 的 `[consumer]` 维度与 CAM "已写入"位未定义

- 严重度: Minor
- 类别: 3 / 5
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:86 / :59 / :71 / :116
- 证据:
  - :86 "`state_cam_key[**consumer**][size]` | FF int | committed keys (hashed PA / mask)"
  - :59 "`write` | CalleeIfcCL | `(entry_id, key)`"（无 consumer 参数）
  - :116 "the consumer applies its own `allocated`/age/flag filters on top"
- 问题: §1.2/§1.3 的签名都不带 consumer 参数（按实例独立），§2 却引入 `[consumer]` 索引维度，未说明它是"实例区分"还是"模块内部多表"；同时 CAM 没有 written/valid 位、复位值也未给（F-14），未写过的 entry 会出现在 match 的 one-hot 结果里 —— 文件把过滤全推给消费者，却没声明消费者凭什么识别"从未写过的 key"。
- 建议: 删除 `[consumer]` 维度（改为 per-instance 声明），或在 :86 说明索引来源；在 §3.3 补一句 "本 primitive 不维护 valid 位；`allocated` 过滤是消费者的义务（引用其 §）"，并让 §6 增一条"未写 entry 不得被 match 结果误用"的负向用例（注明归属消费者的测试文件）。

### F-31. FL-1 的 "at most once per generation" 中 generation 未定义

- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:40
- 证据: "an entry id between `headPtr` and `tailPtr` is handed out at most once **per generation**"
- 问题: 本文件同一节里 "generation" 已被用作 cflow generation（LRQ 分配边），此处却指分配轮次，读者无法把 FL-1 写成可检查断言。
- 建议: 改为 "per occupancy epoch（自该 id 被 free 并被 drain 弹出之前）"，或直接删除该限定（head/tail 单调已蕴含唯一性）。

### F-32. 同一 key 概念三种叫法

- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:1 / :86 / :94 / :104
- 证据: 标题 "partial-PA **hash** CAM"；:86 "committed keys (**hashed PA** / mask)"；:94/:104 函数名 `gen_partial_paddr_*`；:9 "**partial-PA** hashed CAM"
- 建议: 统一为 "partial-PA hashed key"，函数名保留 `gen_partial_paddr_*`；:86 的 "hashed PA" 改为同一术语，避免与 RAR 的 16-bit 折叠 / RAW 的 24-bit 截取被读成两种不同机制。

### F-33. `test_mask_key_width.py` 的义务是文档 lint，不是 block test

- 严重度: Editorial
- 类别: 8
- 位置: LSQv2_LQSupport_SubBlock_Spec.md:170
- 证据: "The assertion is that `ByteMaskW` has **no live normative use**: it may appear only inside strike notes … The test asserts the live-use property, not token absence from the corpus."
- 建议: 把语料 token/引用检查移出 §6（归 docs-lint 或评审脚本），该行改为可执行断言："`LqMaskModule` 的 key 位宽 == `BytePresentW`（Block §2.1）"；`ByteMaskW` 的退役记录合并进 §7 一行。
