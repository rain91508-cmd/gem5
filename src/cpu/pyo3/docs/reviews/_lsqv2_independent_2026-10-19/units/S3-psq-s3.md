## 覆盖范围与总体评价

- 范围：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` 第 141–289 行（§3.0 credit accounting、§3.1 STA、§3.2 STD、§3.3 forwarding、§3.4 retire mark、§3.5 drain、§3.6 ORB、§3.7 redirect clean、§3.8 frontiers、§3.9 TLBI/Nack）。
- 参照：`_TEMPLATE_CL_Block_Spec.md` Appendix A/B（B.1 五层）、ADR 0043（§2/§2a/§4/§5/§11/§12/§14/§15/§16/§20）、ADR 0018、ADR 0019；点状 Grep 核对同文件 §1/§2/§4、LoadUnit、VirtualStoreQueue、Block、LSQParentCL、LoadQueueRAW。
- 总体判断：§3 是**不可直接实现**的一段。文本以 ADR 裁决史（STRIKEN/STRUCK/DELETED/superseded）替代规范语句，导致同一规则在 §3 内部留下多份互相冲突的残留表述；更严重的是存在多条**可达死状态**（ORB 中 `addrValid=0` 的条目永不晋升、walker 传播可被 drain pop 抹掉、evict-youngest 可驱逐已 retire 未 drain 的条目使单调 frontier 无法回退）以及**算术不成立**（credit↔slot 双射被 data-only 条目破坏、RAW census site-2 建立在已 struck 的触发条件上）。
- 统计：37 条 —— Blocker 5、Major 18、Minor 10、Editorial 4。类别覆盖 1/2/3/4/5/6/7/8/9/10（F-01…F-37 编号不严格对应严重度，Blocker 在最前）。

---

### F-01. ORB 中无 `addrValid` 的条目永不晋升 → 该 uop 永久卡死
- 严重度: Blocker
- 类别: 5
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:157 / §3.1 "One call, one cflow"（arm b/c）；并见 :236（§3.6 `eligible`）、:223（§3.5 fully drained）、:197（§3.4 EXCEPTING AT STA 声称可 no-op pop）
- 证据:
  - §3.1 arm (b)：`"fault (has_exception:1) — the fault mark"`；arm (c)：`"skip only line_paddr/memory_type … do NOT set addrValid (§2)"`
  - §3.6：`"eligible (defined here …) = allocated ∧ addrValid ∧ ¬no_valid_translation ∧ ¬data-only … Nothing else excludes an entry."`
  - §3.5：`"An ORB-resident cflow reaches memory only by being promoted into the real PSQ (§3.6)"`
- 问题: 当 PSQ 满、`write_addr` 返回 `orb_idx`（§1.1 明确允许）且该 slot 走 fault 或 nack arm 时，条目 `addrValid=0` ⇒ 永远不满足 `eligible` ⇒ 永不晋升 ⇒ 永不 drain（§3.5 规定 drain 引擎无 ORB 接口）。该 uop 的 link list 永不为空、ORB residency 永不为空 ⇒ `drained` 永假 ⇒ VSQ FREE/DEALLOC 永不触发、`drain`/`visibility` frontier 永久钉死。standing evict-youngest 也救不了：它只换 `eligible` 的 ORB 条目（§3.6 line 237 重申 eligibility 需 `addrValid`）。这与 §3.4 "the mark is set regardless of has_exception（an excepting store still retires and drains as a no-op pop）" 直接冲突。
- 建议: 把 §3.6 `eligible` 改为 **`(addrValid ∧ ¬no_valid_translation) ∨ has_exception ∨ no_valid_translation-after-settle`** 的显式三类，或新增一条晋升例外："fault-marked（arm b）ORB 条目无需地址即可晋升，因为它只需被 no-op pop"。唯一规范来源应落在 §3.6 `eligible` 定义处，§3.1 arm (b)/(c) 与 §3.5 只引用不重述。

### F-02. Nack/stale 重试成功后没有任何文档化的 `addrValid` setter
- 严重度: Blocker
- 类别: 1
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:277 / §3.9 第一段（对照 §2:127 的 addrValid 行与 §3.1 arm (a) 的措辞）
- 证据:
  - §2:127：`"addrValid | False | write_addr sets — except on the nack:1 arm, which does NOT …; clean/drain clears"`
  - §3.1 arm (a)：`"write all address fields incl. line_paddr/memory_type, set addrValid"`（"address fields" 与 "set addrValid" 是两件事）
  - §3.9：`"the fresh result clears the mark and writes the address fields (stale-clear = the fresh result)"`
- 问题: 按 §2 的 setter census，`addrValid` 的唯一 setter 是 `write_addr`；§3.9 的 fresh result 只说"writes the address fields"，沿用上文词汇即**不含** `addrValid`。于是 retry producer 永远 `addrValid=0`：不满足 §3.6 `eligible`（不可晋升，见 F-01）、不满足 §3.3 supplier/blocker 的 `addrValid`（永不 forward）、不满足 §3.4 `cflow-resident`（永不 retire）。§3.4 line 191 却声称 `cflow-resident` "flips true … on the fresh epoch-stamped result that clears a stale/Nack mark" —— 该翻转所需的 `addrValid` 没有任何写入者。
- 建议: 在 §3.9 明确 "the fresh result **sets `addrValid`**（arm (a) 的完整效果：`line_paddr`/`memory_type` + `addrValid`）"，并把 §2:127 的 setter 列成 `write_addr arm (a)` ∪ `§3.9 fresh-result handler` 两项，使 setter census 完备。setter census 的唯一来源应为 §2 的 `addrValid` 行。

### F-03. `canWB` walker：head 先被 drain pop 掉则后继条目永久失去标记（无可达恢复路径）
- 严重度: Blocker
- 类别: 5
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:188 / §3.4 "The canWB walker"（对照 §3.5:213、:223、§3.4:186）
- 证据:
  - §3.4:188：`"per hit sets canWB on link_next (one hop) + sets canwb_propagated on the current entry"`；`"No backpressure — the retire walk never stalls on the walker: the walker runs on its own schedule"`
  - §3.4:186：`"set canWB on link_head[vsq_id] ONLY — the head-mark"`
  - §3.5:213：`"Entry eligibility at the cursor: allocated ∧ canWB ∧ …"`；§3.5:223：`"pop the cursor past it, clear the ctrl entry"`
- 问题: `set_can_wb` 只标 head；非 head 条目的 `canWB` **只有一个生产者**（walker 的一跳传播）。walker 传播的前提是 source 仍满足 `allocated`。文本既未规定 walker 每轮必在 pop 之前完成一跳，也未规定 "head 在 `canwb_propagated` 置位前不得 pop"。一旦 head 在某次传播之前被 pop（cross-line scalar 的 2 条目、vector uop 的 16 条目都会遇到），后继节点的 `canWB` 永远为 0：head-mark 已消失、walker 失去 source、没有任何端口能重新 seed ⇒ link list 永不排空 ⇒ FREE/DEALLOC 永不触发。这是不可恢复的 wedge。
- 建议: 二者择一并写在唯一来源处 §3.4 walker 段：(i) 加前置条件 "`link_head` 仅当 `canwb_propagated` 已置位才可被 §3.5 pop"（把 walker 变成 drain 的正确性依赖，取消"无背压"的说法）；或 (ii) 取消逐节点 `canWB`，改为 §3.5 按 VSQ-entry 粒度读取 head 的 `canWB`（则 `canwb_propagated` 与整个 walker 应删除，见 F-07）。

### F-04. evict-youngest 可驱逐"已 retire 未 drain"的 PSQ 条目，使单调 prefix frontier 无法回退（I18 破口）
- 严重度: Blocker
- 类别: 5
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:233 / §3.6 首段（对照 :237、:264、:191、§3.4:201）
- 证据:
  - §3.6:233：`"Full bidirectional swap is allowed, including addr-ready evictions — correctness rests on the visibility frontier (§3.8, I18), never on bounded swap"`
  - §3.6:237：`"whenever the PSQ is full and the ORB's oldest eligible entry is older than the PSQ's youngest, they are exchanged"`（对被逐出侧无任何限制，只有 reader-guard 的九个 mid-flight 站点）
  - §3.8:264：`"monotone prefix advance … Resume state is the pointer itself … no entry is ever re-scanned"`
- 问题: 已置 `canWB`（已通过 §3.4 三 conjunct、被 `retire_ready` 覆盖）但尚未 drain 的条目（`DcacheWritePorts = 1`，drain 是最慢一级，此状态极常见）仍是 "the PSQ's youngest"，可被 standing exchange 逐入 ORB。此时 `cflow-resident` 转 false（§3.4:191 只承认 "drain pop" 会造成 false-again，未承认 eviction），条目既 live 又非 settled ⇒ 重新成为 `retire_ready`/`visibility` 候选；但 frontier 是单调 prefix pointer 且"从不重扫"，指针不会退回。结果：`visibility` 声称"从不越过有 cflow 在 real PSQ 之外的 VSQ 条目"，实际已越过 ⇒ 更年轻的 load 的 RAW registration 被释放并前滚，正是 §3.4 要防的 "reads stale memory / nothing in flight to nuke"。§3.6 line 233 把正确性全押在一个构造上不能回退的结构上。
- 建议: 在 §3.6 evict-youngest bullet 增加排他条件："**`canWB` 已置位或 `retire_ready` 指针已覆盖的 PSQ 条目不得被驱逐**"（PSQ 保留一个 per-entry "已越过 frontier" 位）。规则唯一来源 = §3.6 的 exchange 资格；§3.8/§3.4 不再重述，只引用。

### F-05. credit 与 slot 的双射被 data-only ORB 条目破坏，且 admit/alloc 无失败分支
- 严重度: Blocker
- 类别: 1
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:145 / §3.0（对照同节 :151、§3.2:163、§3.1:155）
- 证据:
  - §3.0:145：`"credits move with slots — a credit exists iff a slot is free, so admission never sees returned credits against still-occupied slots"`
  - §3.0:151：`"its allocation and its per-event free are slot-pool movements, not credit movements; free_credits therefore never conserves against ORB data-only occupancy"`
  - §3.2:163：`"the (tid, vsq_id, vs_value[VLEN]) payload temp-stores the uop's data in an ORB data-only entry"`（无失败分支）
- 问题: 同一节先以 "a credit exists iff a slot is free" 作为 admission 安全性的证明前提，再在同一节明确否认它（data-only 条目占 ORB slot 而不扣 credit）。代入实际配置：parity `PSQCredits = PSQSize + ORBSize = 64 + 16 = 80`，则 `free_credits` 可比真实空闲 slot 多 N（N = 当前 data-only 条目数）。admission 因此可在 `orb_free_list` 已空时放行，而 §3.2 的 early-STD 与 §3.1 的 `write_addr` 都只写 "allocate … from the free list"，没有任何"无空闲 slot"分支（assert？stall？丢弃？）。§3.0 的 `free_credits ≥ 0` assert 也失去意义。
- 建议: 三选一并按唯一来源落点执行：(a) data-only 条目也扣 credit（§3.0 承认第五/修正 mutator，删掉 line 151 的否认句）；(b) 把 `free_credits` 定义改为 `PSQSize + ORBSize − data_only_occupancy`，在 §2:102 与 §3.0 单点声明；(c) 给 early-STD 单独一个小 pool 并声明 `VStdEntries` 式上限。同时在 §3.1/§3.2 补 "free list 空时的失败分支"。

### F-06. §3.6 site-2 每周期上界建立在已 struck 的触发条件上，standing exchange 无速率界
- 严重度: Blocker
- 类别: 1
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:245 / §3.6 "Per-cycle width of the promotion fire"（对照 :237 的 struck 形式）
- 证据:
  - §3.6:237：`"the exchange is STANDING, not issue-triggered … both free lists are unchanged by it, so no free ORB slot and no external trigger are required"`
  - §3.6:245：`"(b) a swap taken for a new issue, one per write_addr call and therefore ≤ storeAddrPorts + VStoreAddrPorts calls/cycle … Summed: this fire presents ≤ DcacheWritePorts + storeAddrPorts + VStoreAddrPorts payload slots per cycle (1 + 2 + 1 = 4)"`
- 问题: 245 的 (b) 项正是 237  struck 掉的 "a new issue needing a slot" 形式，因此 site-2 的界失去生产者：standing exchange 一旦 PSQ full 就按年龄反复交换，每交换都晋升一个条目、都 fire 一次 site-2 RAW（§3.6 明文），而文中没有任何"每周期最多 N 次交换"的界。代入配置：parity PSQ=64/ORB=16、minimal PSQ=16/ORB=8，单周期合法交换次数上界可达 `min(ORBSize, PSQSize)` = 16 或 8，远大于 4。下游 `RAW §2 P0Slots` 用这个错误的 census 做容量校验（RAW §3.3 site-2 逐字重复了同一 `(b) one swap per new issue` 前提，两处同源漂移）。另注：`W4b` 同时承载 site-2 与 site-3，两式各自 ≤4，但两处都未声明 W4b 的单周期合并上限（最坏 8）与"1 call"如何容纳，I5 的 "one call per cycle" 亦未说明三个 fire site 如何共享。
- 建议: 删除 245 的 (b) 项，改为在 §3.6 exchange bullet 内直接声明 standing exchange 的**每周期交换上限**（例如 `≤ DcacheWritePorts` 或独立参数 `OrbSwapPorts`），site-2 界 = 该上限 + drain-pop 晋升数；同一处声明 `W4b` 单周期合并 payload 上限并交由 RAW §2 `P0Slots` 复核。规范唯一来源 = §3.6，RAW §3.3 只引用。

### F-07. `reserve_credits` 端口宽度与调用次数三处不一致（StoreInsertPorts=4 vs ≤2 vs "ONE VEC CALL"）
- 严重度: Major
- 类别: 1
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:145 / §3.0（对照 :149、§1.1:41）
- 证据:
  - §3.0:145：`"payload (tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts), §1.1"`
  - §1.1:41 界列：`"ONE VEC CALL per cycle, up to 2 (vsq_id, nsLsElem) pairs"`；语义列：`"Two-call credit decrement: the dispatch admission edge and the NSQ promotion edge"`
  - §3.0:149：`"(1) reserve_credits(−nsLsElem) (parent W1 call … ONE VEC CALL per cycle, up to 2 pairs — §1.1)"`
- 问题: 代入 Block §2.3:228 `StoreInsertPorts = 4`，与 §1.1 的 "≤ 2 pairs"（parent W1f 亦为 ≤2）直接冲突：按 §3.0 文本实现会把端口做成 4-wide，而 §1.1 与 parent 只允许 2。更严重的是 §3.0 声明**两个** admission edge 都通过同一 callee 扣减、§1.1 语义列自称 "Two-call"，但界列与 §3.0 mutator (1) 都写 "ONE VEC CALL per cycle"，且 mutator census 只登记了 W1 一侧。dispatch edge 与 NSQ promotion edge 同周期各带 2 pair 时，端口既无宽度界也无仲裁优先级，G-27 的 "running `avail` 自减" 也只对 dispatch bundle 定义，混合周期的自减顺序未知。
- 建议: 以 §1.1 为唯一来源改写：payload 上界统一写 `2·StoreInsertPorts` 或 "≤ `MaxStoreDraws`（= dispatch 2 + promotion 2）"，删除 §3.0 里的 `≤ StoreInsertPorts`；并在 §3.0 增加同周期双 edge 的竞争规则（promotion 优先/合并为一个 vec call 二选一）。

### F-08. §3.7 not-yet-STA'd 信用返还声称"在 VSQ FREE/DEALLOC 边支付"，但该边的 listener 明确不是本结构
- 严重度: Major
- 类别: 1
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:256 / §3.7（对照 :149 mutator 4、§1.1 free_store 行）
- 证据:
  - §3.7:256：`"this arm PAYS on the VSQ's FREE/DEALLOC edge (the existing free_store(tid, vsq_id) row, W-8b) … the nsLsElem_resv[vsq_id] record is read at that edge"`
  - §1.1：`"(free_store — listener declaration, not a callee of this structure) … The callee itself is StoreSetCL §1.1's"`
  - §3.0:145：`"the increment FIRES at the marked entry's asynchronous physical free, never at the mark"`
- 问题: 本结构在 §1.1/§1.3 都没有 VSQ FREE/DEALLOC（W-8b/W20）的 listener 行，`free_store` 行明确声明 listener 是 StoreSetCL，不是本结构，因此这条 `+nsLsElem` 返还**没有触发方**。同时它与 §3.0/G-42 的通则矛盾：not-yet-STA'd uop "no entry exists"（§3.0:149），根本没有 "marked entry 的异步物理 free" 可作为 increment 事件。§3.7 自己承认 "no drain pop will ever return it"。结果该分支为死机制，§6 的 post-cancel conservation assert 不可满足。
- 建议: 把 (a) 本结构作为 W-8b 的第二 listener 显式补进 §1.1（并在 §4 timing 表加一行），或 (b) 将该返还改由 §3.7 的 **mark-time latch + 该 `vsq_id` 无条目时的"立即（同一异步窗口）支付"** 规则承担，并在 §3.0 mutator 4 处单点写明"无条目类 uop 的 increment 事件 = VSQ free"，两处措辞统一。

### F-09. 零参与 store 同时被写成 "`sta_nsLsElem` 已写" 与 "not-yet-STA'd ⇒ unwritten"，取消分支判定自相矛盾
- 严重度: Major
- 类别: 1
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:147 / §3.0 第二段（对照 :149、§3.7:256）
- 证据:
  - §3.0:147：该 edge 取走 `"the two cancel-return latches (sta_nsLsElem[vsq_id] := nsLsElem, psLsElem_latched[vsq_id] := 0)"`
  - §3.0:149：`"a not-yet-STA'd uop returns its whole nsLsElem out of nsLsElem_resv[vsq_id] … write_addr never ran, so sta_nsLsElem[vsq_id] is unwritten"`
  - §3.7:256 分支命名仍是 `"not-yet-STA'd"` vs `"STA'd"`
- 问题: 零参与 uop **从未调用 `write_addr`**，按 §3.0/§3.7 的 "not-yet-STA'd" 命名应走 arm 1（返还整个 `nsLsElem`），但 §3.0:147 又强制该 edge 写下 `sta_nsLsElem`，使其落入 arm 2，且 line 147 明确说 arm 1 的读法是"会二次返还"的错误。于是 §3.0:149 的判据（"unwritten"）对这一类是假的，两处给出不同的分支选择函数；实现者按 §3.7 的 "not-yet-STA'd" 措辞即触发 line 147 所警告的双重返还。
- 建议: 统一分支判据为**记录是否写入**（非 "STA 与否"）：在 §3.7 单点定义三分支 "arm1: `sta_nsLsElem` unwritten；arm2: written ∧ `psLsElem_latched>0`；arm3: written ∧ `psLsElem_latched=0`（零参与）"，并把 §3.0:149 的 parenthetical 改为 "arm1 的条件是记录未写，不是 `sta_done=0`"。

### F-10. §3.5 出现两个不同版本的 `drained` 公式（缺 `sta_done` 的旧式残留）
- 严重度: Major
- 类别: 1
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:207 / §3.5 cursor 段（对照 :223、§3.8:267、§1.2:58、Block I18:89）
- 证据:
  - §3.5:207：`"Release is unchanged: drained = link list empty ∧ ORB-empty (§1.2/§3.8)"`
  - §3.5:223：`"(§1.2's drained fact is sta_done ∧ this condition …)"`
  - §3.8:260：`"ADR §20 G-2 corrects the earlier 'all four facts carry it' blanket … before §20 G-2 it read TRUE for a pre-STA store"`
- 问题: 207 写的正是 G-2 已经废除的 pre-fix 形式，且自称引用 §1.2/§3.8——两处都是带 `sta_done` 的版本。同节两段互斥；同一规则有四个 home（§1.2 事实行、§3.5 两处、§3.8 bullet、Block I18），已发生实质漂移：按 207 实现，pre-STA store 被判为 drained，`visibility` 的 `¬drained` escape 直接放行 M1 所要 hold 的条目（§3.8:260 明说这正是当初的 correctness hole）。
- 建议: 删除 207 的重述，改为 "`drained` 见 §1.2 事实行"；把 §3.5 内两处释放条件合并为一句。唯一定义来源 = §1.2 的 `drained` 事实行（Block I18 引用之），§3.5/§3.8 不再重抄公式。

### F-11. `has_exception` 同时是 Blocker 的合取项与"两类皆非"
- 严重度: Major
- 类别: 1
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:170 / §3.3 Blockers 定义（对照 :182）
- 证据:
  - Blockers：`"allocated ∧ addrValid ∧ ¬no_valid_translation ∧ PSQ-resident ∧ cbo(clean/flush/inval) ∧ in_window ∧ key-match"`（无 `has_exception=0`，而 Suppliers 有）
  - §3.3:182：`"has_exception entries are not candidates of either class"`
- 问题: 一个带 fault mark 的 clean/flush/inval 条目按 Blockers 合取式（§3.1 arm (b) 的 fault entry 不写 `addrValid`，但 CBO 走 whole-line bitmap，读者无法确定该 arm 是否也不置 `addrValid`）可同时满足 blocker 全部合取项并被 182 排除，两处规则直接冲突；且 `cbo_blocked` 与 `miss` 的分歧会决定年轻 load 是被 hold 还是直接读 D-Cache。
- 建议: 把 §3.3 的两个类改为共享前缀谓词 `candidate_base = allocated ∧ addrValid ∧ ¬no_valid_translation ∧ ¬has_exception ∧ PSQ-resident ∧ in_window ∧ key-match`，再分 `∧ ¬cbo(…)`（supplier）/ `∧ cbo(…)`（blocker），删除 182 的独立句子；来源单一化到 §3.3 的类定义。

### F-12. uop 内部 drain 顺序：一处说"自由"，两处说"必须按 link-list 序（低线在前）"
- 严重度: Major
- 类别: 1
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:207 / §3.5（对照 :217 与 §3.1:157）
- 证据:
  - §3.5:207：`"Order WITHIN a uop is free (cflows are disjoint byte ranges …); order ACROSS uops is what the rule justifies"`
  - §3.5:217：`"they drain in the VSQ link-list order (the low-line cflow is the link head, the high-line cflow follows)"`
  - §3.1:157：`"linked in arrival order so the low line is the VSQ link head — the drain then issues them in VSQ link-list order (§3.5)"`
- 问题: 同一 §3.5 内先声明 uop 内任意序，再用两条 bullet 规定 cross-line scalar 必按 link-list 低线先行。跨线 store 的两个 cflow 恰是同一 uop 的两个 disjoint byte range，两种说法互斥；§3.1 还把该顺序作为 §3.5 的既有事实引用，形成循环引用。
- 建议: 在 §3.5 单点定为 **"`is_frag1=0` 的统一路径下，uop 内顺序对 D-Cache 不可观测，因此不规定"**，删掉 217 的顺序断言与 §3.1:157 的 "the drain then issues them in VSQ link-list order"（link head 仅用于 §3.4 的 head-mark 与 §3.3 的 chain 遍历，不再兼作 drain 序）。

### F-13. forwarding 数据合成写 "byte rotation"，与本节自证的 bank-scatter/byte-key-set 事实冲突
- 严重度: Major
- 类别: 1
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:177 / §3.3 rule 2（对照 :216 §3.5 H13 与 §2:113）
- 证据:
  - §3.3:177：`"hit: assemble data/mask by byte rotation against Q's offset (v1 forwarding algebra)"`
  - §3.5:216：`"The beat's bytes are bank-scattered, so the request carries a byte-KEY SET, not a contiguous range … A split cflow's bytes sit at unrelated line offsets, so a [paddr, paddr+size) reading is wrong for exactly the conflict-split case"`
  - §2:113：`"bank_map / byte_present — Per-byte {present, bankaddr[BankAddrW]} map"`
- 问题: 若 supplier 条目是 bank-conflict 拆分出的 cflow，其字节在线内位置不连续，"byte rotation against Q's offset" 无法产生正确 lane 对齐；§3.5 自己论证了这一点并要求走 reverse bank map。同时 "v1 forwarding algebra" 在本规范集内无定义处。mask 合成同理（mask 应来自 `byte_present`/key set，而非 rotation 的副产品）。
- 建议: 把 177 改写为 "`hit` 的 data/mask 由 **Q 的 byte-key set 与 entry 的 `bank_map` 反向映射**逐 byte 装配（与 §3.5:216 的 byte-key set 同一形态，LoadUnit §1.3 'byte-key set from the reverse bank map'）"；"v1 forwarding algebra" 改为可解析的 §引用或删除。装配规则唯一来源应为 §3.3。

### F-14. `block_ref` 到底指向 entry 还是 VSQ id —— 同一 §3 内两处相反
- 严重度: Major
- 类别: 1
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:176 / §3.3 rule 2（并见 :179、:178；对照 §3.6:249）
- 证据:
  - §3.3：`"cbo_blocked → LRQ C_SMF with block_ref = that CBO entry"`；`"data_invalid → … block_ref = that entry"`；`"incomplete → … block_ref = that entry"`
  - §3.6:249：`"Site (6) C_SMF block_ref is swap-invariant by construction: it names a VSQ id, and a swap moves the slot but never the VSQ id"`
- 问题: `block_ref` 三处指 entry（slot）级、一处指 VSQ id 级，而 §3.6 的 swap-invariance 论证完全依赖 VSQ-id 读法。若实现按 §3.3 存 slot id，则 §3.6 的 standing exchange（G-25 后为常态动作）会让所有 `C_SMF`/`C_FF` 的 `block_ref` 悬空，而 reader-guard 只能"transiently stall"，无法保证不悬空。另 §3.8:262 的 residual class (b) 也假设 `block_ref` 是 VSQ id。
- 建议: 在 §3.3 三处统一改为 `block_ref = <该条目所属的 vsq_id>`，并注明"entry 级 id 不得作为 wake/hold 的键（§3.6 reader-guard 的 site-6 由此自动满足）"。键类型的唯一来源 = §3.3。

### F-15. `st_addr_ready` 的 subject 是 "with store bytes"，却又规定 barrier placeholder hold 该 frontier
- 严重度: Major
- 类别: 1
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:266 / §3.8 bullet 1（对照 §3.6:231 supersession note、§3.8:264 的 walk stop 条件、§3.8:268 的 placeholder carve-out）
- 证据:
  - §3.8:266：`"st_addr_ready = the oldest VSQ entry (with store bytes) … and it also holds at a barrier VSQ entry until barrier_processed (a zero-cflow placeholder would otherwise be vacuously passed)"`
  - §3.6:231：`"Pure ordering placeholders … are now VSQ-only — no PSQ slot, no credit, never ORB … The PSQ no longer models barriers at all"`
  - §3.8:264：walk 的 stop 条件把 `"a barrier placeholder awaiting barrier_processed"` 列为 frontier 通用 stopper
- 问题: 三处互相拆台：(i) 该行用 "(with store bytes)" 定义指针域，barrier placeholder 无 store bytes，按定义根本不在集合内，却又被加进来 hold；(ii) 本结构已声明不再建模 barrier，PSQ 却仍把 placeholder 作为自己 frontier 的 stopper（且 `barrier_processed` 是 VSQ 侧标志）；(iii) 264 的通用 stop 条件把它当作**五个** frontier 的 stopper，而同节 `drain` bullet（267）与 `retire_ready` bullet（268）明确要求 placeholder 必须被 pass/exclude（"without it `drain` wedges at every FENCE"，"the ROB head wedges at the first FENCE"）。按 264 实现即重现 BLK-1。
- 建议: 删除 §3.8 全部 barrier 相关条款（`st_addr_ready`/`visibility` 的 barrier clause、264 的 stopper 项），把 placeholder 的 ordering 语义整体交还 VSQ §3.6/§3.2；frontier 的唯一 stop 条件来源 = §3.8 的 walk 段，且只列 pre-STA holder、ORB/stale、RAW-in-flight 三项。

### F-16. §3.3 对 stale/Nacked 条目缺少与 ORB 条目对应的 hold/nuke 说明
- 严重度: Major
- 类别: 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:169 / §3.3（对照 :182、§3.8:273）
- 证据:
  - Suppliers/Blockers 合取项：`"¬no_valid_translation"`（stale/Nacked 条目被整体剔出候选集）
  - §3.3:182：`"ORB-resident cflows are never candidates … and if it already completed, the promotion's deferred RAW check nukes it (§3.6/C1-10a)"`
- 问题: 对 ORB-resident 条目，文中给出了"年轻 load miss 之后由谁负责"的完整论证（program-order hold + deferred nuke）；对 stale/Nacked 条目（同样被从候选集剔除、同样可能落在 load 与已命中 supplier 之间）**没有任何等价说明**。此时 load 会 hit 更老的 supplier 并带旧值完成，而中间那条未翻译的 store 稍后可能落到同一 line。§3.8:273 只说 frontier hold，不解释 load 已完成后的修复路径（site-3 fire 是否覆盖该 load 的 RAW registration 未在此声明）。
- 建议: 在 §3.3:182 后补一句对称规则："a stale/Nacked cflow is likewise invisible to the match; the younger load's completion is protected by the `visibility`/`st_addr_ready` hold (§3.8) and, if it already completed, by §3.9's site-3 deferred fire, which is the same nuke path"。若该保护不成立，则必须把 stale/Nacked 提升为 Blocker 类。唯一来源 = §3.3。

### F-17. drain 合格性的主合取项 `allValid` 在 §0–§2 无任何定义
- 严重度: Major
- 类别: 4
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:213 / §3.5（并见 §3.4:186 的 "un-`allValid` slot"、§6:324）
- 证据:
  - §3.5:213：`"Entry eligibility at the cursor: allocated ∧ canWB ∧ (allValid ∨ has_exception ∨ sc_failed) (H1's two-level split, minus the deleted classes)"`
  - §2 只有 `addrValid`（:127）、`dataValid`（`data` 行）、`sc_state`；全文 `allValid` 仅出现在 186/213/324 三处使用点，无 setter、无定义行
- 问题: 这是决定"条目能否向 D-Cache 发写"的核心合取项，却未定义。最合理解读是 `addrValid ∧ dataValid`，但对 clean/flush/inval CBO（§3.1 明文 "whole-line bitmap and **no data**"）`dataValid` 语义不明（Block §0:46 说 "a CBO delivers a marker write"，本文件未采纳），于是"maintenance action beat 是否满足 `allValid`"只能猜。同句还使用 `sc_failed`（§2 的字段是 `sc_state=failed`）与未定义的 `H1` 标签。
- 建议: 在 §2 增补派生量定义 `allValid ≡ addrValid ∧ (dataValid ∨ cbo_class∈{clean,flush,inval})`（或明确 cbo 的 marker-write 规则），并把 `sc_failed` 改写为 `sc_state=failed`。定义唯一来源 = §2 派生量区；§3.5/§3.4 只引用。

### F-18. `canWB` walker 无每周期宽度、无 resume 点、且不在 §4.3 intra-pass 顺序中
- 严重度: Major
- 类别: 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:188 / §3.4（对照 §3.8:264 的同类声明、§4.3:305）
- 证据:
  - §3.4:188：`"a background scanner — the walker, NO FIFO — propagates it down the link list: it scans the PSQ + ORB arrays … the walker runs on its own schedule"`
  - §3.8:264 同类扫描给出了 `"examines at most the entries in [current pointer, first non-advancing entry)"` 与 `"Resume state is the pointer itself"`
  - §4.3:305 的 9 步 intra-pass 顺序列出 `redirect_clean`/drain/`mark_stale`/`write_addr`/`set_can_wb`/frontier walk/`forward_query`/ORB promotion/`@update_ff`，**无 walker**
- 问题: walker 会改写 `state_*`（`canWB`、`canwb_propagated`），却没有：每周期扫描宽度（PSQSize+ORBSize = 80 parity / 160–256 scaled / 24 minimal）、多周期 resume 点、在 intra-pass 中的位置。"runs on its own schedule" 不是可实现规范；且与 §4.3 det=1 的声明冲突（一个改状态的动作不在唯一顺序表里，就没有确定性顺序）。
- 建议: 按 §3.8 模板补齐：声明 walker 为 §4.3 的一个显式步骤（建议紧接 `set_can_wb` 之后、drain 之前，并与 F-03 的 pop 前置条件一致），每周期 `≤ DcacheWritePorts`（或独立 `WalkerPorts`）个 hop，resume state = per-entry `canwb_propagated`。唯一来源 = §3.4 walker 段 + §4.3 步骤表。

### F-19. store→D-Cache 无 ready/背压/retry 规则，`in_flight` 只有单一清除事件
- 严重度: Major
- 类别: 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:215 / §3.5（对照 :205 `storesInFlight`、§2:134 `in_flight`、§4:298）
- 证据:
  - §3.5:215：`"issue dcache_store_pa_req(paddr, size, data[VLENB], bank_map, cbo_type, memory_type, idx, is_frag1=0) — one uniform path"`
  - §3.5:223：`"On the final resp of an entry … pop the cursor past it, clear the ctrl entry, free its credit"`
  - §4:298：`"drain issue → resp → pop + credit free | TB responder latency + 1"`
- 问题: 全文（§141–289）只出现一次 "backpressure"（指 walker），没有任何规则说明 responder 未 ready、拒绝或 resp 丢失时的行为：无 enable/ready 输入、无 retry 分支、无 `in_flight` 的重发条件（§2:134 的 `in_flight` 只有 drain engine 置位与 "cleared at §3.1 write_addr's allocation"）。"final resp" 隐含多 beat resp，但未定义 beat 数与 `DcacheWritePorts`/`VLENB` 的关系。ADR 0019 规定 store `store_pa_req` 独立端口以防 HOL，本段亦未与 ADR 0019 对齐（v1 端口数 2 vs v2 `DcacheWritePorts=1`，无 deviation 标注）。
- 建议: 在 §3.5 增补"issue 条件 = responder ready ∧ 本条目 `¬in_flight`"与"NACK/replay 分支：保留 `allocated`、清 `in_flight`、下周期按同序重发"，并把 `in_flight` 的 setter/clearer 写回 §2。唯一来源 = §3.5 + §2 `in_flight` 行。

### F-20. CBO 作为 forwarding blocker / RAW candidate，与 ADR 0018 的三条 Decision 直接冲突且未标注 deviation
- 严重度: Major
- 类别: 2
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:170 / §3.3 Blockers + :157 §3.1（"a forward/RAW candidate by the uniform key"）
- 证据:
  - §3.1:157：`"clean/flush/inval = a real entry with a whole-line bitmap and no data — a forward/RAW candidate by the uniform key"`
  - ADR 0018 Decision：`"1. Excluded from forwarding CAM — CBOs have no data to forward to loads … 3. No violation scan — CBOs don't create memory-ordering violations"`
  - §3.3:167 的授权写作 `"C1-7/M21"`（review 条目号，非 ADR §/文件行）
- 问题: ADR 0018 从未被 0043 §11 废除（§11 只规定 CBO 是真实条目、drain 发 maintenance action，未谈 CAM/violation scan），而本文件把 CBO 同时变成 forward blocker 和 RAW candidate，与 0018 的 1/3 两条正面对撞；被引用的权威 "C1-7/M21" 在规范集内不可解析。模板 Appendix C #10 要求偏离须显式标注。
- 建议: 在 §3.3 类定义处显式写 "**Deviation from ADR 0018 (reason: 内存序需要 CMO 阻止年轻 load 越序)**"，并把该 deviation 回送 ADR 0018 加 amendment；`C1-7/M21` 替换为可解析的 ADR §/spec §。唯一来源 = §3.3 的 Blockers 定义。

### F-21. `addrValid` 生命周期在 Block §0 与 PSQ §2/§3 之间已漂移
- 严重度: Major
- 类别: 2
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:127 / §2（对照 Block §0:45）
- 证据:
  - Block §0:45：`"addrValid — PSQ-entry address-written flag, set by write_addr at STA … Cleared only by redirect_clean on a canceled uop's cflows"`
  - PSQ §2:127：`"write_addr sets — except on the nack:1 arm, which does NOT …; clean/drain clears; cleared at [reallocation]"`
- 问题: 同一条 setter/clearer census 写了两处且已分叉：Block 漏掉 nack arm、漏掉 drain/clean 清除与复用清除；PSQ 漏掉 §3.9 fresh-result（见 F-02）。Block §0 被本规范集当作共享概念定义（"inherited by explicit reference"），实现者读到 Block 版会做出错误的 drain 行为。
- 建议: Block §0 的 `addrValid`/`dataValid` 行降为一句概念描述 + 指针（"setter/clearer census: PSQ §2"），把完整 census 唯一化到 PSQ §2:127；§3.1 arm (a)/(b)/(c) 与 §3.9 只引用不重抄。

### F-22. drain 顺序/K/`storesInFlight` 规则有四个 home
- 严重度: Major
- 类别: 6
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:205 / §3.5（另见 Block §2.3:231、Block §5 flow:549、Block §5:577、ADR 0043 §2a）
- 证据:
  - §3.5:205：`"within one VSQ entry up to K = DcacheWritePorts beats may be in flight simultaneously; per-cycle issue ≤ DcacheWritePorts. storesInFlight counts allocated cflow entries outstanding"`
  - Block §2.3:231 与 Block §5:549 各自重抄同一句（"K = DcacheWritePorts … in flight simultaneously"、"within one VSQ entry up to K … storesInFlight counts allocated cflows"）
- 问题: 同一条规则在 ADR §2a、Block §2.3、Block §5、PSQ §3.5 各写一遍，且已漂移（F-10 的 `drained`、F-12 的 uop 内序、以及 §3.5:207 与 :217 的顺序矛盾都发生在这一簇重抄点上）。多 home 使任何后续修订都必须改 4 处。
- 建议: 唯一来源 = PSQ §3.5（机制 home）；Block §2.3 只保留参数定义与 `K ≡ DcacheWritePorts` 的一行；Block §5 flow 改为 § 引用，不再重述约束句；ADR §2a 保留为裁决记录。

### F-23. §3 内部对 M1 "三 case / settled escape" 的规则重述 5 次，其中 1 次已漂移
- 严重度: Major
- 类别: 6
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:194、:201、:260、:268、:271 / §3.4 与 §3.8
- 证据:
  - §3.4:194–198 "Three cases, three behaviours — a reader must not collapse them"
  - §3.4:201 "The settled case and the M1 pre-STA case are opposite and must never be conflated"
  - §3.8:260 "the three cases … are stated at §3.4 and must not be conflated"
  - §3.8:268 "a reader must not read `sta_done` as an escape … (§3.4's warning)"
- 问题: 同一分类规则在 §3.4 完整陈述、§3.4 尾部再述、§3.8 三次部分重述，其中 §3.8:267 的重述（F-10）与 §3.5:207 的第二次重述（F-10）已发生实质漂移；§3.8:271 的 zero-participation 段又与 §3.0:147 完整重述同一 G-12 裁决。规范密度不是靠复述维持的。
- 建议: 保留 §3.4 为 M1 三 case 的**唯一** home，§3.8 各 frontier bullet 一律改为 "按 §3.4 的三 case 判定"，删除全部再述句与 "a reader must not" 类警告；G-12 的唯一 home 定为 §3.8（frontier 侧）+ §3.0（credit 侧），两处只保留各自独有的那一半。

### F-24. §3.5 "passing over a VSQ whose resident set is empty" 是不可达分支，且可达时破坏程序序
- 严重度: Minor
- 类别: 5
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:207 / §3.5 cursor 段（对照 :209 liveness 段）
- 证据:
  - §3.5:207：`"defers — rather than blocks — on ORB-resident or stale/Nacked nodes, including passing over a VSQ whose resident set is empty"`
  - §3.5:209：`"the oldest in-flight store's cflows are PSQ-resident ⇒ it retires ⇒ its beats drain"`；§3.6:236：`"the policy is what keeps the global minimum — the oldest in-flight cflow — PSQ-resident"`
- 问题: 若 promote-oldest/evict-youngest 保证"全局最旧 in-flight cflow 必在 real PSQ"，则任何有 cflow 的 VSQ 条目 resident set 必非空 ⇒ 该 clause 只对零 cflow 条目成立，而零 cflow 条目按 §3.4/§3.5 从不到达 cursor ⇒ 死分支。反之若不变式被破坏（见 F-04 的驱逐），该 clause 就是"跳过更老 uop 先 drain 更年轻 uop"，直接违反本节首句 "Cflow beats issue in VSQ program order"。两种读法都有问题，且文中未说明选哪一种。
- 建议: 删除该 clause，改为 assert："`allocated` ∧ link list 非空的 VSQ 条目，其 resident set 恒非空（§3.6 global-minimum 不变式）"；把"empty resident set"的处置交给 §3.8 的 stop 条件。

### F-25. 同一 `write_data` callee 有两套签名，early form 缺 `entry_id`/`byte_lanes`
- 严重度: Minor
- 类别: 9
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:163 / §3.2 首段
- 证据:
  - §3.2:163：`"this callee's signature is the set-wide one — (tid, entry_id, byte_lanes, data), with caller-only extras trailing; every caller adopts this order and this tid prefix"`
  - 同段：`"Early form (STD-before-STA): the (tid, vsq_id, vs_value[VLEN]) payload temp-stores the uop's data in an ORB data-only entry"`
- 问题: "set-wide" 与 "every caller adopts" 的断言立刻被同段的 early form 违反：`vsq_id` 不是 `entry_id`（此时还没有任何 entry），`vs_value[VLEN]` 不是 `byte_lanes + data`。实现者需自行判断这是同一 callee 的 tagged union 还是第二条 callee。§1.1 也在一行内并列两式而未说明判别方式。
- 建议: 在 §3.2 首段把该句限定为"**per-cflow form** 的签名"，并另起一句定义 early form 的参数语义（`vsq_id` = 归属键、`byte_lanes` 隐含为全 VLEN、目标 = 新建的 data-only 条目），或直接定义 `entry_id = -1` 表示"data-only 分配"。签名唯一来源 = §1.1 行 + §3.2 一段。

### F-26. `cbo_zero` 的 `dataValid` 来源与 `hit` 判据中的 `∨ cbo_zero` 互斥冗余
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:177 / §3.3 rule 2（对照 §3.2:163 与 §3.1:157）
- 证据:
  - §3.1:157：`"cbo.zero = a real cflow of zero bytes (bitmap = the zeroed range; forwards zeros)"`
  - §3.2:163：`"cbo_zero forces data=0 and is forwardable as zeros"`（即 cbo.zero 仍走 `write_data`）
  - §3.3:177：`"covers B fully (B ⊆ entry.bitmap) ∧ (dataValid ∨ cbo_zero) → hit"`
- 问题: 若 cbo.zero 的数据由 `write_data(cbo_zero)` 提供，则其 `dataValid` 会正常置位，`∨ cbo_zero` 为死分支（且 §3.3 的 supplier 合取里根本没有 `cbo_zero` 位，只有 `¬cbo(clean/flush/inval)`）；若 cbo.zero 不需要 `write_data`，则 §3.2 的 "forces data=0" 无触发方。二者取一未定，直接影响"cbo.zero 何时可 forward"。
- 建议: 在 §3.1 cbo classes 句内单点裁定（推荐："cbo.zero 无需 STD，其字节恒为 0；`dataValid` 在 `write_addr` arm (a) 时直接置位"），并据此删除 §3.3 的 `∨ cbo_zero` 或改为 `dataValid` 单条件。

### F-27. `forward_query` 一次调用携带 `LoadPorts`(=4) 个查询，§3.3 无查询间竞争规则
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:167 / §3.3 首句（对照 §1.1 forward_query 行、§1.3 latency rationale）
- 证据:
  - §3.3:167：`"For query Q (load line L, requested byte set B ⊆ 64, age bound sq_snap), the matched set is built in one pass"`
  - §1.1：`"(tid, reqs: [(slot, line_paddr, byte_set, sq_snap, pair_vsq_ref?)] ≤ LoadPorts) | 1 call"`
- 问题: 端口一次携带最多 4 个独立查询，但 §3.3 只定义了单个 Q 的算法："one pass" 是 4 个 Q 共享一次 PSQ 扫描还是 4 次并行匹配，未说明；4 个 Q 同时命中同一 entry 时是否存在资源竞争（entry 只有一份 `data` buffer，能否向 4 个 load 同时供数）也没有规定。§1.3 只说"the match scans the full window"因而 registered。
- 建议: 在 §3.3 首段补一句："per-cycle ≤ `LoadPorts` 个查询并行求值，各自独立读 entry 的 `data`/`byte_present`（read-only，无端口竞争）；one pass 指单次数组扫描内完成全部查询的匹配"。

### F-28. 同一 VSQ id 的多个 cflow 并列命中时"youngest"无 tie-break，`incomplete` 的 `block_ref` 任意
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:175 / §3.3 rule 2（对照 :179 的 partial 分支）
- 证据:
  - §3.3:175：`"Youngest match over the union of the two classes (by VSQ-id age, not slot order) decides"`
  - §3.3:179：`"youngest supplier covers B only partially — includes two cflows of the same uop covering B together → incomplete → LRQ C_SMF with block_ref = that entry"`
- 问题: 年龄键是 `vsq_id`，同一 uop 的两个 cflow 拥有同一 `vsq_id` ⇒ "youngest" 出现并列，tie-break 未定义；`incomplete` 分支的 `block_ref` 在并列的两个 entry 中如何取（以及若两者一为 supplier 一为 blocker 呢）没有规则。§3.3 的 intra-uop guard（I16）只排除 load 自己的 pair，不排除同 uop 的并列。
- 建议: 在 §3.3 补 tie-break："`vsq_id` 并列时视为同一 uop 的 match 集合，先在该集合内做 union 覆盖判定；覆盖 ⇒ `hit`（该 uop 的字节互不重叠，可安全合并），不覆盖 ⇒ `incomplete`，`block_ref` = 该 uop 的匹配集合（VSQ id 级）"。这同时消解 F-14 的歧义。

### F-29. once-per-(cflow, epoch) 规则在 §3.6/§3.9 写四遍，其中两处逐字重复
- 严重度: Minor
- 类别: 6
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:243、:249、:253、:285、:289 / §3.6 与 §3.9
- 证据:
  - §3.6:243：`"RULED: the second fire is intended and required … the discipline is once per (cflow, epoch)"`（整段推导）
  - §3.6:253 bullet：`"the promotion-time RAW fire (site 2) fires once per (cflow, epoch); a re-promotion re-fires only under a fresh epoch"`
  - §3.9:289 bullet：与 253 逐字同形（仅 site 号不同）
- 问题: 同一条纪律在 §3.6 段落 + 两个 bullet、§3.9 段落 + bullet 中重复 5 次；§3.6:253 与 §3.9:289 两个 bullet 是纯冗余（其内容已被 243 与 285 的段落完整覆盖），并造成 §3.6 末尾出现两个孤立同级 bullet 的结构断裂。
- 建议: 唯一来源 = ADR §14 F1-B + 本文件 §3.6 的"Exactly-once is per (cflow, EPOCH)"段落；删除 253、289 两个 bullet，§3.9:285 只保留 "the `xlate_epoch` rewrite is what makes the rule evaluable"。

### F-30. `bc_free_sq_entries` 的 "§1.2/§3.5 state it above" 是指向自身的悬空引用
- 严重度: Minor
- 类别: 4
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:225 / §3.5 g-P5 段
- 证据:
  - §3.5:225：`"the published quantity bc_free_sq_entries is [g-7] — RULED (ADR §19): min(VSQ-free, floor(free_credits / 2)), computed by the parent spec, not this file (§1.2/§3.5 state it above)"`
- 问题: 全文 `bc_free_sq_entries` 只出现在 225 与 §8:397；§1.2 与 §3.5 的"above"都没有该公式。且同句先说"由 parent 计算、不在本文件"，又称本文件上方已陈述，规则归属自相矛盾。另外 `floor(free_credits/2)` 中的 2 是"scalar store 的 `nsLsElem` 最坏值"，此处未定义，属跨节隐式常量。
- 建议: 删除括号引用，改为 "公式与推导 home：parent §3.x（本文件只提供 `free_credits` 读口，见 §1.2）"，并把常量 2 写成 `nsLsElem_scalar`（其定义 home = §3.0/ADR §15 R4）。

### F-31. §3.9 引用 "§3.6's payload shape" 的 `byte_present`/`whole_line`，§3.6 未定义该 payload 且 `whole_line` 无处定义
- 严重度: Minor
- 类别: 4
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:281 / §3.9 site-3 段
- 证据:
  - §3.9:281：`"The payload carries the entry's now-valid PA (and its byte-present/whole_line fields, §3.6's payload shape)"`
  - §3.6:243 C1-10a：`"same form as the STA-time fire (store_addr_writeback, one payload slot per cflow, line-granular, I16-guarded)"`（无字段列表）
  - `whole_line` 在本文件仅出现于 281；§1.1/§2 字段表无该行
- 问题: RAW 侧确实有 `whole_line` 载荷位（RAW §1.1），但本文件既未声明该字段来自哪一个 entry 状态，也没有指向可解析的"§3.6 payload shape"。实现者无法从本规范得知 fire 载荷的 `whole_line` 应从何取（`cbo_class`? `bank_map.present` 全 1?）。
- 建议: 在 §3.6 C1-10a note 内列出完整 fire payload 字段与来源（`paddr ← entry.line_paddr`、`byte_present ← entry.byte_present`、`whole_line ← cbo_class∈{clean,flush,inval} ∨ bank_map.present 全 1`），§3.9:281 仅引用；或在 §2 增补派生量 `whole_line`。

### F-32. §3.4 "Three cases" 下列出四个 bullet
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:194 / §3.4 M1 段（第三个 bullet 在 :198）
- 证据:
  - §3.4:194：`"Three cases, three behaviours — a reader must not collapse them:"`，随后 195 PRE-STA、196 DRAINED、197 EXCEPTING AT STA、**198 "The two cases M1 distinguishes must not be conflated"**
- 问题: 第 4 个 bullet 是元评论而非 case，破坏了 §3.8:260 与 :268 对该列表的锚定引用（两处均按"三 case"引用），也使读者可能把第四个 bullet 当作第三种 case 的变体。
- 建议: 把 198 移出列表作为段落句（并入 201 的同主题陈述），列表保持 3 项。

### F-33. §3.9/§3.0 的嵌套删除线使已被 struck 的规则仍可被读作规范
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:277 / §3.9（同形问题见 :145、:215、:233、:237）
- 证据:
  - §3.9:277：`"~~**is_frag1 here is the cross-line LINE INDEX (0 low, 1 high), ADR §20 M5/G-9, NOT the "always 0" of ADR §15 R4**~~ **STRUCK (ADR §20 G-31): ~~line_idx~~ is DELETED …**"`
  - §3.0:145：`"~~no within-bundle subtraction window; A-6's direction is not adopted~~ **STRIKEN (ADR §20 G-27 — … the dispatch bundle DOES subtract within itself)**"`
- 问题: 外层 `~~…~~` 内再嵌 `~~line_idx~~`，Markdown 不渲染嵌套删除线，被 struck 的断言在渲染后仍以正常字重出现在正文中；277 的 struck 句还包含与裁定相反的规范内容（"`is_frag1` here is the line index"），紧接 §3.5/§1.3 的 "hard-wired 0"。145 的 "STRIKEN"（否定一个已被划掉的句子）在双重否定下语义翻转，读者需自行做布尔化简才知道 `avail` 是否自减。
- 建议: 按模板 Appendix B.3 的规范形式统一改写为单条 `> **SUPERSEDED (ADR nnnn; was: …)**` blockquote 或把旧文移入 §7/§8 的 change log，正文只留裁定；禁止嵌套 `~~…~~`，禁止在正文使用 "STRIKEN(被划掉的句子)" 这类二阶否定。

### F-34. 以行号做跨文件引用且该引用已失效
- 严重度: Minor
- 类别: 4
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:216 / §3.5 H13 bullet
- 证据:
  - §3.5:216：`"This is the same shape the load side already uses (LoadUnit:79's "byte-key set from the reverse bank map")"`
  - 实际文本在 `LSQv2_LoadUnit_SubBlock_Spec.md:82`（§1.3 "vector return-beat scatter" 行）
- 问题: 行号引用偏移 3 行即失效，且模板 Appendix C #11 要求 cross-reference 使用精确 § 号。同段还把 ADR §14 G-2 写成 "§14 §14 G-2" 类重复前缀（见 :192、:243），检索性差。
- 建议: 改为 `LoadUnit §1.3`（"vector return-beat scatter" 行）。全文件行号型引用统一替换为 §引用。

### F-35. §3.6 用 "no translation path of its own" 重写 ADR §5 的 "ORB entries never translate"
- 严重度: Editorial
- 类别: 2
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:233 / §3.6 第二段
- 证据:
  - §3.6:233：`"ORB entries never forward and never run the STA-time first translation — "never translate" is exact only as no translation path of its own: the §3.9 entry-driven translate_req re-issue … is the sole translate path that touches one"`
  - ADR 0043 §5 末句：`"ORB entries never forward and never translate."`
- 问题: 对 ADR 的 flat claim 做 re-interpretation 而非显式 amendment；Block §0:58 与 §3.3:182 各自按不同读法引用同一句。建议在 ADR §5 加一行 amendment 说明"§11 的 entry-driven re-translation 是唯一例外"。

### F-36. `K = DcacheWritePorts` 在三个配置档下恒为 1，句子成为同义反复
- 严重度: Editorial
- 类别: 7
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:205 / §3.5 首句
- 证据:
  - §3.5:205：`"within one VSQ entry up to K = DcacheWritePorts beats may be in flight simultaneously"`
  - Block §2.3:231：`"DcacheWritePorts | 1 | store PA-write width; K = DcacheWritePorts cflow beats may be in flight simultaneously"`（Block §2.3 端口表不 tier）
- 问题: parity/scaled/minimal 均为 1 ⇒ "up to K beats in flight" 恒等于"一次一个"，该能力在任何配置都不可观测（与 §3.5:207 的 uop 内并行/自由序叠加更易误读）。建议保留但注明"当前三档 K=1，此句仅在 `DcacheWritePorts>1` 配置下生效"，或删除。

### F-37. §3.1 小节标题与 §1.1 保留已被 struck 的旧接口表述
- 严重度: Editorial
- 类别: 7
- 位置: LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:159 / §3.1 "Slot bound — superseded by the per-cflow ruling"（并见 §3.3 的 `Q.pair_vsq_ref`）
- 证据:
  - §3.1:159 整段（含 `[g-5-adjacent — the supersession, recorded: …]` 的裁决史叙述）
  - §3.1:153 标题仍写 `write_addr — allocation + single-phase address write`
- 问题: 标题里的 "single-phase" 与 §3.1 自己裁定的 "uop-granular effects on the beginning call + per-cflow effects" 已不对应；159 的整段是 change-history 叙述（模板 HOW TO USE #3(f)：no change-history narrative）。§3.3 的 `pair_vsq_ref` 命名亦与 §1.1 的 `pair_vsq_ref?` 一致但 "Q.pair_vsq_ref" 与 "`vsq_id` equals" 的比较方向需读者自证。建议把 159 压缩为 §8 的一条 flag 记录，正文只留界值 `≤ storeAddrPorts + VStoreAddrPorts`。
