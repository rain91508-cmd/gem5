# verify-C — squash 粒度 / 排序比较 / 每拍调用上界 / 状态位编码（对抗性复核）

复核基准：`/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/` 下 2026-10-19 版原文。未读任何 reviews 文件。`BS` = LSQv2_Block_Spec.md，`PA` = LSQv2_LSQParentCL_SubBlock_Spec.md，`SS` = LSQv2_StoreSetCL_SubBlock_Spec.md，`VQ` = LSQv2_VectorLSQ_SubBlock_Spec.md，`LRQ` = LSQv2_LoadQueueReplay_SubBlock_Spec.md，`LU` = LSQv2_LoadUnit_SubBlock_Spec.md，`PSQ` = LSQv2_PhysicalStoreQueue_SubBlock_Spec.md，`VSQ` = LSQv2_VirtualStoreQueue_SubBlock_Spec.md，`DT` = DTLBProbeCL_SubBlock_Spec.md（同目录）。

---

### C1 — 判定: 推翻（残留为措辞陈旧，非集合冲突）

- 核对路径：BS:70, BS:570, BS:586, BS:588, BS:627, BS:670, BS:845；VQ:18, VQ:25, VQ:43, VQ:52, VQ:79, VQ:141, VQ:158, VQ:199。指控所引行号全部自验无误。
- 原文事实：
  1. BS:845（§9 表格行）"squash is uop-granular（per-uop marks — no ranges to split）"；BS:70 同句带语境 = 每-uop VLQ/VSQ 条目取代 per-flow range（`lsqIdxStart/End` 退役）。
  2. BS:586/588（§6.6）标题即 "instruction-granular — the boundary is a ROB slot"，正文明确"**No squash source emits a uop_idx**"，旧 `(rob_idx,uop_idx)` 对句已加删除线。
  3. BS:627（G-38）：接受条件是 **range match 而非 pair match**，`ic_include_squash_inst` 选 `≥`/`>`；BS:670：mid-instruction kill **不存在**（squash 可观测量层面）。
  4. VQ:18（§0 冻结句）保留 "Squash/redirect is uop-granular" 未划销；但 VQ:52/141/199 的端口 payload、§3.5#1 成员判定、§6 测试全部为 instruction-range `(tid, boundary_rob_idx, include_inst)`，旧 pair-set 均划销；VQ:79 记录本身就是 per-INSTRUCTION（`ls_insts[rob_idx]`，per-uop 表已 DELETED）。
- 反证尝试：把 "uop-granular" 读成"边界/锚点粒度"，则取消集合会不同（可杀指令中间 uop）。不成立：该读法与 BS:588（无任何源发 uop_idx）、BS:627/670、VQ 三处划销+现行范围规则正面冲突，且 §9 行自身括注 "per-uop marks — no ranges to split" 与 BS:70 的 I1 语境把该词锁定在**条目打标粒度**。两粒度陈述对象不同（打标=per-uop 条目；边界=ROB slot），取消集合在任何 include 位取值下逐一相同。
- 结论：不存在"取消集合不同"的实质冲突；指控不成立。残留缺陷仅为 VQ:18 与 BS:845/70 的未划销旧措辞（编辑性问题，最多 Minor），真正裁决句在 BS:586/588/627。

---

### C2 — 判定: 确认 (Blocker)

- 核对路径：SS:19, SS:32, SS:120, SS:121–122, SS:124, SS:129, SS:182–183, SS:191；BS:65, BS:627；PA:135, PA:144, PA:162（§3.2 row 8）, PA:163（row 8b）。
- 原文事实：
  1. BS:65 定义 `is_after(a,b)` 为**严格**："`is_after(a, a)` is false"。
  2. SS:124（§3.4 #1）只以 `is_after(entry.vsq_id, squashed_sq_idx)` 失效化 → 边界 store **自身**（`vsq_id == squashed_sq_idx`，BS:50 证"own half lands at vsq_id ≥ snap"）不进取消集；SS:19/32/191 均写死该严格比较，payload `squash(squashed_sq_idx, tid)` 两参数、**无 include 位**（PA:162 同）。
  3. PA:162 row 8：invalidation 须覆盖 "the VSQ ids **at or after** it, **per ic_include_squash_inst**"；PA:144 同义。
  4. SS:121–122 序言自证后果："a live LFST entry left standing would block younger loads on a store that will never be addr-ready … cleared at the mark rather than drained"，并声明"no async component in this handler — nothing waits on a physical free"。
  5. 兜底句存在但不同拍：SS:129 `free_store`（PA:163 row 8b）在 VSQ FREE/DEALLOC（异步、G-42 物理释放拍）才清边界条目；SS:182–183 两个测试均未覆盖"边界 store 自身在 mark 拍被清"。
- 反证尝试一：#5/row 8b 的 dealloc 边覆盖边界条目 → 成立但只成立为**异步清除**，恰是 SS:121 序言明拒的 "drained with the store's entries"；窗口期内 LFST 命名死生产者，违反其自身不变量 §2#1（SS:77）。反证尝试二：parent 传入移界值使严格比较等价 ≥ → PA:162 明言传入的是边界 slot 的 vsq_snap frontier 原值，无 -1 移位；若成立则 include=0（边界存活）一侧反而多杀。均不成立。
- 结论：PA:162/144（at-or-after、按 include）与 SS:124+无 include 的严格 is_after（SS:19/32）是取消集合层面的实质冲突——`include_inst=1` 时边界 store 的 storeList/LFST 项不在 mark 拍清除；真实行号 SS:124 vs PA:162。

---

### C3 — 判定: 推翻

- 核对路径：BS:47, BS:52, BS:53, BS:55, BS:572, BS:578；PA:195；VSQ:294, VSQ:295（引 §3.2 #1b）。
- 原文事实：
  1. BS:47：`sta_done` 唯一置位者是 `write_addr` 边、admission 清零；BS:53（drained 行）对 zero-participation store 明言 "no `write_addr`, so `sta_done` never sets"，并以 carve-out 使 "the pointer covers it and it retires vacuously (G-21)"。
  2. BS:578（§6.4a step 5）原文："`sta_done` ∧ residency ∧ check-complete **hold because `retire_ready` excludes it from its candidate set** (settled `psLsElem = 0`), so the pointer covers it … **It never calls `write_addr`**"。
- 反证尝试：把 step 5 的 "hold" 读成"该 store 的 `sta_done` 位=1"→ 与 BS:47/53/55 及同句自述"never calls write_addr"自相矛盾，读法应弃；正确读法是门条件经**排除+指针覆盖**成立，与 BS:53 carve-out 逐字同构。`st_addr_ready`/`data_ready` 的同名合取各带 "(with store bytes)" 对象测试，且 PA:195/BS:53 已把该测试固定为 settled `psLsElem>0` —— zero-participation store 根本不进这两个 fold，无从污染。VSQ:295 亦独立复述 "sta_done never sets … carve-out reads psLsElem = 0"。
- 结论：§0 与 §6.4a 描述同一机制的两种主语（条目位 vs 门覆盖），行为集合一致，指控不成立；step 5 用词（BS:578）最多算可读性瑕疵。

---

### C4 — 判定: 确认 (Blocker)

- 核对路径：LRQ:25, LRQ:41, LRQ:45, LRQ:87–102（§2 字段行）, LRQ:95, LRQ:161, LRQ:167, LRQ:240；BS:570。
- 原文事实：
  1. LRQ:25 cause 集合实际内容：`C_FF=0, C_TM=1, C_MA=2, C_ST=3, C_SMF=4, C_SO=5, C_RAR=6, C_RAW=7`，8 值恰占满 3 bit，标注 "(locked — UNCHANGED by ADR 0043)"。**`killed` 不在 8 项内**（指控预置的"若在内则推翻"不触发）。
  2. LRQ:45/161/240 三处使用 `cause=killed`；LRQ:167 更钉死机制："The mark (**the squash's cause=`killed` write**) lands in one cycle"——mark 无独立位，就写在 cause 字段。
  3. LRQ §2 字段表（87–102）无任何 `marked`/`killed` 位行；LRQ:95 断言 cause "One of the 8 causes (§0 — the set is UNCHANGED). Asserted **one-hot at free**"，而 squash 路径的 free 正是被标 killed 的条目（LRQ:167 "free = marked ∧ no-in-flight-echo"）。
- 反证尝试：(a) 用 8 值之一代 killed —— 语义不匹配且 8 值均为"等待原因"，非死亡标记；(b) 另有 marked 位 —— 字段表无此行，167 明确 mark==cause 写入；(c) one-hot 只约束非 killed 释放 —— 167 的 `lq_free_edge` 需要区分 "marked OR completed"，若两者 cause 同为 8 值集合成员则无法区分。均不成立。
- 结论：G-42 的核心状态载体（killed mark）在编码上无家可归：要么违反 LRQ:25 的 3-bit locked 集合，要么使 LRQ:95 one-hot-at-free 断言不可满足；另需第三个位，而 §2 未声明。真实行号 LRQ:25/95/167。

---

### C5 — 判定: 确认 (降级为 Major)

- 核对路径：LRQ:41, LRQ:45, LRQ:113, LRQ:118, LRQ:161, LRQ:167；LU:78, LU:158。
- 原文事实：
  1. 规则组 A（走 s3 enqueue）：LRQ:41 enqueue 行 "A flushed return **frees without rewrite** (§3.5)"；LRQ:118 首句重复同句。
  2. 规则组 B（零调用）：LU:78 "the KILL fate (row 1) drives this port **ZERO times**. A killed pass reaches s3, is dropped there with no fate to report, and its LRQ entry is ~~freed~~ **marked**"；LRQ:113 "**A KILLED pass … does NOT come through this edge** … its entry is freed by §3.5's squash_cancel, which clears `scheduled` with the entry"；LRQ:118 末句同义。
  3. 两段并存且**同一段落内自斥**（LRQ:118 先句称 flushed return 在该边释放，末句称 killed pass 从不经该边）；A 侧两句均无删除线。
- 反证尝试：把 A 句读成对 §3.5/167 echo-drain 释放的交叉引用（"freed … (§3.5)"）而非 enqueue 调用臂 → 勉强可和，但 A 句位置在 enqueue 的 fate 枚举内（LRQ:41 "Every pass reports its cflow's fate here"），字面上仍是第三到达臂；且 B 组三处（LU:78、LRQ:113、LRQ:118 末句）为显式限定句并给出裁决语义（row 1 零驱动），按具体条款优先原则行为可判定为 B。double free 仅在按 A 实现（callee 备有 flushed-return 释放臂、producer 又漏拦）时发生；主导文本不强制该实现。
- 结论：两套互斥规则在文本上确实并存（LRQ:41 与 LRQ:118 首句 vs LU:78/LRQ:113/118 末句），但存在三重明示的限定句使正确行为可裁决，冲突残留为未划销旧句——够不上 Blocker，降 Major。指控站点全部命中；应划销的是 LRQ:41 尾句与 LRQ:118 首句。

---

### C6 — 判定: 确认 (Blocker)

- 核对路径：BS:76, BS:226, BS:228, BS:237, BS:843；PA:16, PA:49, PA:57, PA:58, PA:65；SS:21, SS:26, SS:38, SS:39, SS:73, SS:113；PSQ:43。
- 原文事实：
  1. I5 三处一致为**接口级禁重复**：BS:76 "Multi-call is FORBIDDEN (F6-4): no I5 carve-out — … consolidating into one call OR … multiple interfaces (one port per lane), **never by repeated calls on one interface**"；PA:16（"everywhere, including parent↔child"）；SS:26。
  2. W4 显式允许重复调用：PA:65 PSQ `write_addr` "ONE slot per call … **bound ≤ storeAddrPorts + VStoreAddrPorts calls/cycle** (ADR §20 M6, **superseding the former single-call list-payload inference**)"；BS:226/237 给出 2+1=3。PSQ:43 只声明**一条** `write_addr` callee 行，全套无任何"每管线一接口"的声明（grep 无 per-lane interface 文本）→ 与 BS:76/843 直接对撞。
  3. 同一表格自斥：PA:49（§1.2b 前导）"each row ≤ 1 call/**port**/cycle" 与其 own W4 行的 ≤3 calls/cycle 不可同真；interface 与 port 从未被区分定义（BS:76 反而以 "one port per lane" 为多接口的同义注）。
  4. StoreSet 侧：mark 参数被裁成单个 `vsq_id`（SS:113、PA:65，list-payload 已被删除）、每 port 仅一个 `pending_*`（SS:73）、CalleeIfcCL buffered same-pass（SS:39），而 STA 3 条管线可同拍完成 3 个 uop（BS:226/237），dispatch 每拍可 4 个 store insert（BS:228 `LoadInsertPorts/StoreInsertPorts=4/4`）→ 至多/至 3×mark、4×alloc_store 打向单接口，无任何条文仲裁为 1/拍、也无任何条文允许多拍并缓冲。
- 反证尝试：port≠interface（每 caller-lane 一个 port、callee 一个 interface）可使 §1.2b 前导与 W4 并存，但 I5 明文 "never by repeated calls on one interface" 仍被 W4 的 PSQ 行违反；"用多接口" 选项从未在 PSQ/StoreSet 文本落地。check_inst 属组合读（SS:38），其是否落入 I5 的 "call" 域文本未裁——这本身就是不可判定的例证而非解围。
- 结论与行号勘误：指控成立——I5/§1.2b/W4 三者互斥、interface/port 不可判定、多次调用在 W4 被明文放行。惟"StoreSet §3（约 100–150 行）写明 3 次/4 次"不实：该数字在本套文本中**不存在于 SS §3**，是由 BS:226/228/237 端口宽度推得（且 check_inst 按 8 插入口上界应为 ≤8/拍，非 ≤4）；此为指控引文的行内误差，不影响判定。

---

### C7 — 判定: 推翻

- 核对路径：PA:104, PA:105, PA:128, PA:246, PA:251, PA:265, PA:285；BS:841（Layer-5/@update_ff 归属）。
- 原文事实：三处表述为 PA:251/105 "clears **the cycle the marks are written**"、PA:265 "clears **the next cycle**"、PA:285 "re-admitted **the cycle after the mark pass**"。
- 反证尝试（成立）：`state_recovery` 是 Layer-5 FF（PA:104、PA:246），mark 写在 §3.2 的 @update_once 拍 T；"clears the cycle the marks are written" 指**判定/写入发生在 T**，FF 值对 T+1 可见，故 PA:265 的 "next cycle" 与 PA:285 的 "cycle after the mark pass" 是同一波形（T 拍 NACK、T+1 拍 re-admit）的三个视角（commit-cycle / visible-cycle / 测试期望）。PA:251 自身同拍内文 "During that (single) recovering window: inserts NACK" 封死了 T 拍内 re-admit 的读法（否则窗口为空），与 PA:128 的 `state_recovery is None` 门无冲突。指控预设的第三种分歧读法（T 拍即 None、T 拍即 re-admit）被 PA:251 自己的窗口句与 PA:285 测试行否证。
- 结论：三句可判定且行为同构（NACK@T, admit@T+1），无实质冲突；仅措辞视角差。真实行号 PA:251/265/285（指控行号 ±0 命中）。

---

### C8 — 判定: 推翻（含一处文档不完整残留）

- 核对路径：PA:78, PA:112, PA:189, PA:190, PA:246, PA:286；LRQ:46, LRQ:101；BS:592, BS:613, BS:318, BS:322, BS:428；DT:42, DT:88, DT:91, DT:92。
- 原文事实与反证：
  1. **post-mark latch vs Layer-5 FF**：不冲突。增量由 TLBI router 在 mark 判定拍 T 算出（PA:78/112 "at the `tlbi_inv(tid)` landing itself"），epoch FF 于 T+1 提交；子块 tlbi_inv 经 Layer-1 pending 于自身 T+1 pass 施加 mark（LRQ:46、§9 pending 规则），此时读到的 published level 即 post-mark 值——PA:112 "BEFORE the entry latches `stale_epoch`" 描述的正是这个提交次序。指控的"同拍只见 pre-mark"忽略了 callee 缓冲使子块 latch 晚一拍，该前提不成立。
  2. **era-stamp vs "payload 只有 tlb_hint"**：指控对 DT:88 误读。`translate_result(tag, paddr, fault, l1_hit, l1_data, memory_type, epoch, tlb_hint)` —— 8 字段（"seven **plus** `tlb_hint`"），epoch 为响应固有字段（DT:91 "the walk-generation stamp of the request this response answers"；DT:42 请求亦带 epoch）；BS:592 并规定响应须能拒绝 pre-mark era。PA:189 只是强调 `tlb_hint` 为逐请求匹配键，从未声明 payload 仅此一字段。拒绝规则（PA:190/286）有数据可用，不冲突。
  3. **tlbi_sync_comp 三表述**：BS:318 写 "asserts at zero stale entries"；BS:322 只是该 stale 项的数据来源（不构成第三条件）；BS:428/PA:78/PA:112 写 walk-drain aggregation "feeds `tlbi_sync_comp`"。两条件在"stale=0 但 outstanding≠0"时可测地不同（318 令 assert、428 项压住）。BS:613/PA:286 用 "drops `has_stale` and **lets** `tlbi_sync_comp` assert" 的许可句式，读成 合取（outstanding-empty ∧ zero-stale）时全部句子可并存，318 只是省略另一合取项的端口行速记。
- 结论：epoch/latch/payload 两项核心指控被原文否证（DT:88 为决定性证据，指控行号 189 的"只有 tlb_hint"不成立）；sync_comp 残留为 BS:318 端口行欠写合取项（文档不完整，建议行内补 "∧ outstanding-translate aggregation empty"），非行为级矛盾。整体推翻，附一条 Minor 补句建议。

---

## 总判

| 指控 | 判定 | 关键行号 |
|---|---|---|
| C1 | 推翻 | BS:588/627/670 限定句 + VQ:52/141/199；845/18 为措辞残留 |
| C2 | 确认(Blocker) | SS:124 vs PA:162（is_after 严格、无 include 位） |
| C3 | 推翻 | BS:578 自含因果从句 = BS:53 carve-out |
| C4 | 确认(Blocker) | LRQ:25/95/167（killed 不在 8 项，mark==cause 写入） |
| C5 | 确认(降级 Major) | LRQ:41/118 首句 vs LU:78/LRQ:113/118 末句 |
| C6 | 确认(Blocker) | BS:76/843 vs PA:65；PA:49 vs PA:65；数字系推导（勘误） |
| C7 | 推翻 | PA:251/265/285 同波形三视角 |
| C8 | 推翻 | DT:88（8 字段含 epoch）；Layer-1 缓冲解 latch 时序；318 欠写合取项 |
