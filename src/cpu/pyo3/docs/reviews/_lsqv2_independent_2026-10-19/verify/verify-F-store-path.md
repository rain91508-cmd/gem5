# verify-F — store 通路（PSQ/ORB/drain/StoreUnit/StoreSet）Blocker 指控对抗性复核

复核范围：`docs/block_spec_cl/LSQv2_{PhysicalStoreQueue,VirtualStoreQueue,Block,LSQParentCL,StoreUnit,StoreSetCL,LoadQueueRAW,LoadUnit}_SubBlock_Spec.md`；可判定性参照 `docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`（仅用于裁定"是否有权威可引用"）。未打开任何 `docs/reviews/` 下既有文件，未修改任何规范。
所有行号均为复核时用 Read/Grep 自验的当前行号（`file:line`）。

---

### F1 — 判定: 确认(降级为 Major)（fault 分支推翻；nack 分支与 F2 同源）

- 核对路径
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:157`（§3.1 三臂效果集）
  - 同文件 `:127`（§2 `addrValid` 写者 census）、`:128`（`no_valid_translation`）、`:130`（`has_exception`）
  - 同文件 `:186`（§3.4 "the mark is set regardless of `has_exception` (an excepting store still retires and drains as a no-op pop)"）、`:191`（`cflow-resident` 定义）、`:197`（EXCEPTING AT STA → PASSES）
  - 同文件 `:207`（§3.5 光标 DEFERS 而非 stall，可越过 resident 集为空的 VSQ）、`:209`（drain 引擎无 ORB 接口）、`:213`（条目资格 `allocated ∧ canWB ∧ (allValid ∨ has_exception ∨ sc_failed)` + G-42 排除）、`:219`（no-op pop 类）、`:223`（pop 清 ctrl）
  - 同文件 `:233/:236/:237`（§3.6 两类 ORB 条目；`eligible = allocated ∧ addrValid ∧ ¬no_valid_translation ∧ ¬data-only`；standing exchange）
  - 同文件 `:256`（§3.7 mark/async free）、`:267/:269`（`drained` 需 ORB-empty；visibility 条件）、`:277/:279`（§3.9 fresh result；retry-fault 臂）
  - 同文件 `:328/:332`（§6 drain/stale_nack 测试义务）
  - `LSQv2_Block_Spec.md:44`（`allValid := addrValid ∧ dataValid`）、`:45`（addrValid 只由 `write_addr` 置位）、`:58`（ORB 行：eligibility requires addrValid）
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:163`（§3.2 data-only 只有 STA 消费 / squash 两条出口）

- 原文事实
  1. §2:127 明写 `addrValid` 的 setter 是 `write_addr`，**唯一例外是 `nack:1` 臂**（"except on the `nack:1` arm, which does NOT"）。
  2. §3.1:157 的 arm(b)（fault）只写 "the fault mark"，**并未写"不置 addrValid"**；arm(c)（nack）才明写 "do NOT set `addrValid`"。
  3. §3.6:236 `eligible` 需要 `addrValid ∧ ¬no_valid_translation`；§3.5:209 ORB 条目只能靠晋升到达 memory。
  4. §3.4:197 与 §3.5:219 使 excepting 条目"retiring and drains as a no-op pop"。

- 反证尝试
  - **(推翻 fault 分支)** 指控的前提"§3.1 的 fault/nack arm 明写不置 addrValid"只对 nack 成立：§2:127 的例外只点名 nack ⇒ fault 臂的 `write_addr` 置 `addrValid` 且不取 `no_valid_translation` ⇒ 满足 `eligible` ⇒ 可晋升 ⇒ §3.5:219 no-op pop ⇒ 与 §3.4:186 一致，指控所称"与 §3.4 冲突"不存在。旁证：§3.5:219 的 no-op pop 条目**根本不发 `dcache_store_pa_req`**，故 `paddr` 是否有意义无关正确性；§6:327/`:332` 亦把"excepting store 已 retire 且 no-op pop"写成测试义务，说明作者立场正是如此。
  - **(行号错置)** 被引用的"excepting store still retires and drains as a no-op pop"在 **§3.4:186**（另见 :197、:285），191 行是 `cflow-resident` 定义；指控把两处混为一谈。
  - **(结构层面已化解)** "ORB 无 drain 接口 ⇒ 永不晋升 ⇒ link list 永不空"只对不满足 `eligible` 者成立；§3.5:207（defers，never stalls；可越过空 resident 集的 VSQ）、§3.5:209 的单调性论证与 §3.6:237 的 evict-youngest 证明覆盖全部 `eligible` 类；§3.8:271 另为 zero-participation 与 :260/:267 为 placeholder 给出显式 carve-out。
  - **(其它出口确实不存在)** §3.2:163 只给 data-only 两条释放路径；§3.7:256 的 free-without-drain 只在 squash；集合内无 VB/flush 边可清 ORB。故 nack 落入 ORB 时仍无解 —— 但其**根因是 F2**（§3.9 无 `addrValid` 生产者），不是"PSQ/ORB 双结构 + 无 drain 接口"这一设计本身。

- 结论：结构层面不成立（PSQ:127/157/186/197 已自洽）；仅在 F2 前提下经 PSQ:236 + :209 触发永久钉死，属 F2 的后果，降级 Major 并与 F2 合并处理。

---

### F2 — 判定: 确认(Blocker)

- 核对路径
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:127`（`addrValid` 行）、`:125`（`xlate_epoch` 行）、`:128`（`no_valid_translation` 行）、`:130`（`has_exception` 行）、`:135`（`raw_check_settled` 行）
  - 同文件 `:157`（arm(c) "do NOT set `addrValid`"）、`:277`（"the fresh result clears the mark and **writes the address fields**"）、`:285`（"the entry's now-valid PA"）、`:281`
  - 同文件 `:236`（`eligible` 需 `addrValid`）、`:243`（site 2 gated `addrValid ∧ ¬no_valid_translation`）、`:237`（"eligibility requires `addrValid`, so a stale/Nacked head self-resolves via §3.9"）、`:191`（"the fresh epoch-stamped result that clears a stale/Nack mark" 使 `cflow-resident` 转 true）
  - 同文件 `:213`（§3.5 条目资格需 `allValid`）、`LSQv2_Block_Spec.md:44`（`allValid := addrValid ∧ dataValid`）、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:301`（§4 fresh result 行）
  - 同文件 `:332`（§6 `test_stale_nack.py`：断言该路径 "the previously-deadlocked TLB-miss path" 通过）
  - 全集合检索（`addrValid|addr_valid`，覆盖 PSQ/VSQ/Block/Parent/StoreUnit/RAW/LRQ/MB）：**除 `write_addr` 外无任何置位事件**；StoreUnit 侧只有本地 `sc_rec.addr_valid`（`LSQv2_StoreUnit_SubBlock_Spec.md:103/:147/:168`），不写 PSQ 字段。

- 原文事实
  1. §2:127 的 "Set / cleared by" 只列 `write_addr`（set，nack 臂除外）与 clean/drain（clear）。
  2. §3.9:277 的 fresh-result 处理器只说 "clears the mark and writes the address fields"，**未说置 `addrValid`**。
  3. §2 的相邻行按同一格式明列 §3.9 处理器为写者：`:125`（`xlate_epoch` "§3.9's fresh epoch-stamped result rewrites it"）、`:130`（`has_exception` "§3.9's retry-fault handler sets it too"）、`:128`（`no_valid_translation` 由 fresh result clear）。
  4. §3.9:287 用 "sole setter / sole clearer" 语言审计 `no_valid_translation`，说明本集合把该列当作穷尽 census。

- 反证尝试
  - **读法一**："writes the address fields" 蕴含 §3.1 arm(a) 的效果集（含 set `addrValid`）——语义上自然，但被同表写法惯例否证：作者为 `xlate_epoch`/`has_exception`/`no_valid_translation` 三个字段都显式登记了 §3.9 写/清者，唯独 `addrValid` 不登记；若为简写，census 的 "sole setter" 审计（:287、§6:327 风格）就失去意义。
  - **读法二**：nack 条目其实永远在 PSQ 而非 ORB——被 §2:139 直接否证（"§3.9's entry-driven re-issue reads `vaddr`/`xlate_epoch` from a **stale/Nacked ORB entry**"），也被 :233/:243 承认。
  - **读法三**：即使 `addrValid` 不复位，no-op pop 类可绕过——否证：§3.5:213 的绕过项只有 `has_exception`/`sc_failed`，nack 后的 success 条目两者皆 0。
  - 两条失效通道都可达：**(PSQ 侧)** §3.5:213 需 `allValid = addrValid ∧ dataValid`（Block §0:44）⇒ 任何 TLB-miss（Nack）store 永不 drain ⇒ link list 永不空 ⇒ VSQ FREE（§3.5:223/§3.8:267）与 `drain`/`visibility` 永久钉死；**(ORB 侧)** §3.6:236 `eligible` 永假 ⇒ 永不晋升 ⇒ §3.4:191 `cflow-resident` 永假 ⇒ `set_can_wb` 永不触发 ⇒ ROB head 停。两者都与 :237/:285/§6:332 声称的"self-resolves"直接矛盾。

- 结论：正确行号为 PSQ `:127`（census 缺 §3.9 写者）对 `:277`（唯一应有的生产者）/`:236`/`:213`/`:191`（依赖它的四处门）——按正文不可判定且字面必死锁，**Blocker**（一行 census 补写即可闭合，但不得由实现方擅自补语义）。

---

### F3 — 判定: 确认(Blocker)

- 核对路径
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:186`（head-mark only）、`:188`（§3.4 walker 全段："runs on its own schedule"、"No backpressure"、谓词含 `valid = allocated`）
  - 同文件 `:46`（§1.1 `set_can_wb`："ingress sets `canWB` on `link_head[vsq_id]` ONLY"）、`:132`（§2 `canWB`："`set_can_wb` (**sole setter**) … head-mark only … the walker propagates it"）、`:133`（`canwb_propagated` Walker only）
  - 同文件 `:213`（每条目资格需自身 `canWB`）、`:207`（光标选择 VSQ id 后按 link list 发射）、`:219`（no-op pop 类不发 PA 请求）、`:223`（**pop 清 ctrl entry，含 `allocated`**）
  - 同文件 `:305`（§4.3 intra-pass 九步：(1) redirect_clean (2) drain engine (3) mark_stale (4) write_addr/write_data (5) set_can_wb (6) frontier walks (7) forward_query (8) ORB promotion/swap (9) @update_ff —— **无 walker 步**）
  - 同文件 `:327`（§6 `test_retire_mark.py`："**`set_can_wb` sets exactly the uop's linked entries; sole-setter audit (no other writer)**"）
  - `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:48`、`LSQv2_LSQParentCL_SubBlock_Spec.md:74`、`LSQv2_Block_Spec.md:75`（均写 head-mark + walker，与 §6:327 相反）
  - 全集合检索 `canwb_propagated|propagat`：**无站点声明 walker 必须先于 pop**；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:123`（`allocated` 由 drain pop / redirect clean 清）。

- 原文事实
  1. `canWB` 的 seed 只有 `link_head`；后继仅靠 walker 一跳一跳传播，walker 不在九步序中且"runs on its own schedule"。
  2. walker 的传播源要求 `allocated`（:188），而 §3.5:223 的 pop 正清 `allocated`。
  3. §6:327 把该边写成"callee 置全部 linked entries + 无第二写者"。

- 反证尝试
  - **时序侥幸读法**：TB resp 延迟 ≥1 拍 ⇒ seed→pop 之间通常有 ≥2 拍，walker 若每拍跑则一跳已完成。不成立：(i) no-op pop 在**同一拍**即清（:223 "or immediately for no-op pops"），(ii) walker 的拍内位置完全未定义（:305 无该步），(iii) 一个 uop 最多 `MaxFlowNum`=16 跳（:237/§3.1:157），需 16 拍，而跨行 scalar 的 pop 可在 2–3 拍内开始（§4:298 "TB responder latency + 1"）。
  - **重播 seed 读法**：VSQ 再发一次 `set_can_wb` 可重新 seed。不成立：§3.4:186 明写该调用"fires only from the VSQ's rob-keyed ROB-head retire walk"，每 uop 一次；§3.2:144 与 VSQ:144 的断言把"walk head 处 `retired` 已置"定为 hard raise（即不存在第二次合法调用）。
  - **§2:132 自洽读法**："sole setter" 可理解为"唯一的外部/端口写者"，walker 是本结构内部。但该读法对 §6:327 的"sole-setter audit (no other writer)"同样必须成立，而 :188/:133 明确 walker 直接写 `canWB` 到 `link_next` ⇒ 测试断言与规范正文互相否决（照 §6 写的断言必恒失败）。
  - 未发现任何 re-seed 边、pop 前置条件或 walker 排位规则可化解。

- 结论：PSQ `:188`（walker 无拍内排位、源需 `allocated`）+ `:223`（pop 清 `allocated`）+ `:305`（九步序缺 walker）构成不可恢复的后继 `canWB` 丢失，且 `:327` 与 `:46/:132/:188` 为硬矛盾 —— **Blocker**。

---

### F4 — 判定: 推翻

- 核对路径
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:237`（standing exchange 条件与 evict-youngest 证明）、`:233`（"Full bidirectional swap is allowed, including addr-ready evictions — correctness rests on the visibility frontier (§3.8, I18)"）、`:236`（`eligible`）、`:238`（V2 B-4 scope note：结论只对 global minimum 陈述）
  - 同文件 `:264`（frontier walk 单调 prefix、resume state 是指针、"no entry is ever re-scanned"）、`:269`（visibility 条件 (a) any cflow outside the real PSQ / (b) check not complete / `¬drained` 逃逸）、`:267`（`drained = sta_done ∧ (link list empty ∧ ORB-empty)`）、`:273`（stale/Nack 处两 frontier 均 hold）
  - 同文件 `:191`（`cflow-resident` 在 ORB-resident 时为 false）、`:302`（frontier facts 落后事件一拍，非回退）
  - `LSQv2_Block_Spec.md:89`（I18 原文）、`:58`（ORB 行：visibility frontier (I18) 为唯一正确性支柱 + reader-guard 只造成暂态停顿）

- 原文事实
  1. 交换的触发条件是"ORB 最老 **eligible** 条目严格老于 PSQ 最年轻条目"，被逐者即 PSQ 的全局最年轻条目（:237）。
  2. visibility 是不回扫的单调 prefix 指针，遇 ORB-resident/stale/Nacked cflow 即停（:264/:269）。

- 反证尝试（自洽读法成立，故推翻指控）
  - 设 E 为触发交换的 ORB 最老 eligible 条目：E 是 ORB-resident ⇒ uop(E) 不满足 `cflow-resident`（:191）⇒ visibility 指针 ≤ uop(E)；且 E 不可能借 `¬drained` 逃逸，因为 `drained` 需 ORB-empty（:267）。
  - 被逐者 Y 满足 uop(Y) 严格晚于 E（或同 uop 的 straddle）⇒ uop(Y) 严格在指针之后 ⇒ **Y 的 uop 从未被指针越过** ⇒ 逐入 ORB 不构成已通过 prefix 的回退，I18 不回退。
  - `canWB` 已置的条目：retire 需 `cflow-resident`（:186 conjunct (ii)），故其全部 cflow 当时 PSQ-resident、已被指针越过；由上一条它不可能是"全局最年轻 PSQ 条目"，因此不可被逐。指控所设"驱逐 `canWB` 已置条目 ⇒ 回退"的构型在此年龄链下不可达。
  - 指控的另一支"standing exchange 无排他条件"也不成立：reader-guard（:247/:249，九站点）+ 交换自身的年龄条件就是排他条件；:238 明确把不变量建立在 global minimum 上，而非建立在"PSQ 内容全部老于 ORB"的强读法（:58/Block §0 已把强读法列为 false）。
  - 附注（**不作为本条判定依据**，值得另案核查）：真正的潜在回退通道是 §3.9 `mark_stale`（:277）重新标记**已被指针越过**的条目 —— :273 只说"frontiers hold at stale entries"而未说明已过段如何处理；此为另一条未指控的通路。

- 结论：按 PSQ `:237/:264/:269/:267` 的年龄链，驱逐不可能使 visibility prefix 回退；指控应**丢弃**（建议把核查重心移向 `mark_stale` 重标这一未被指控的通路）。

---

### F5 — 判定: 确认(降级为 Major)

- 核对路径（宽度/次数）
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:41`（§1.1 `reserve_credits`：payload `(tid, [(vsq_id, nsLsElem)] ≤ 2)`；bound "ONE VEC CALL per cycle, up to 2 pairs (bound = draw rate)"；语义"**Two-call** credit decrement: the dispatch admission edge and the NSQ promotion edge"）
  - 同文件 `:145/:149`（§3.0/§3.0 单主行：payload 写作 `≤ StoreInsertPorts`，而 :149 又写 "ONE VEC CALL per cycle, up to 2 pairs" —— **同一文件内两种宽度**）
  - `LSQv2_Block_Spec.md:266`（§2.6 "`(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`"）、`:717`、`:810`（§8 R1/M2 行同写法）、`:228`（§2.4 `LoadInsertPorts`/`StoreInsertPorts` = 4/4）、`:255`（最坏合法 bundle = `MaxFlowNum + 2·(StoreInsertPorts−1)`，即 1 个 vector + 3 个 scalar 同拍）、`:618`
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:60`（W1f "≤ 2 … two at the ruled draw-rate width (ADR §20 G-55)"）对 `:125`（§3.1 #2 "≤ StoreInsertPorts"）—— **同一文件内两种宽度**；另 `:108/:218/:264/:291/:295`
  - `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:38/:81/:248`（三处写 `≤ StoreInsertPorts`）
  - ADR `0043…md:360`（§20 G-55："one vec call, up to 2 pairs"，同句又注 "(≤ StoreInsertPorts reservations per cycle, two at the ruled width)"，homes 含 Block §0/§2.6/§8 与 Parent §1.2b W1/§3.1）
- 核对路径（缺触发方）
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:256`（§3.7 "this arm **PAYS on the VSQ's FREE/DEALLOC edge (the existing `free_store(tid, vsq_id)` row, W-8b)** … the `nsLsElem_resv[vsq_id]` record is read at that edge"）
  - 同文件 `:51`（§1.1 括注行：free_store 的 **listener 是 StoreSetCL**，"The callee itself is StoreSetCL §1.1's"，本结构不声明该 callee）、`:49`（本结构只被声明为 **W19** 的第二 listener）、`:145/:149`（mutator 4 只在 async physical free 落地）、`:330`（§6 断言 pre-STA squash 返回全额 `nsLsElem`）
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:163`（§3.2 order 8b：callee **仅** StoreSetCL）、`:85`（W20 的三个消费者：VSQ FREE/DEALLOC、8b→`free_store`、drain frontier —— 无 PSQ）
  - `LSQv2_StoreSetCL_SubBlock_Spec.md:52`（§1.1 `free_store` 属 StoreSet）

- 原文事实
  1. 同一 callee 在三处宽度互斥：PSQ `:41` = 2 pairs / 1 vec call；Block `:266`、Parent `:125`、VSQ 三处 = `StoreInsertPorts`（Block `:228` 值 4）。
  2. Block `:255` 的最坏 bundle 明确假设同拍 1 vector + 3 scalar（= 4 pairs）。
  3. §3.7 把 pre-STA 返还挂在 `free_store`/W-8b 上，而 §1.1:51 声明该边的 listener 不是本结构，Parent `:163` 的 fan-out 目标也只有 StoreSetCL。

- 反证尝试
  - **裁定可判定性**：ADR §20 G-55（:360）确实把形式定为"one vec call, up to 2 pairs" ⇒ Block `:266`/Parent `:125`/VSQ 三处属未传播的过期站点，故不属"语义真空"，**降级 Major**。但 ADR 同句自陈 "(≤ StoreInsertPorts reservations per cycle, two at the ruled width)" 与 `:255` 的 4-pair bundle 之间仍无节流规则：4 个 reservation、2 个 pair 载体，谁在下一拍补发未在任何文件陈述 —— 残余缺陷仍真实存在。
  - **两条边同拍读法**：dispatch 边与 NSQ promotion 边由同一 `avail` 组合平衡（Parent `:125`/G-27、PSQ `:41`），故"Two-call"可被理解为同一 vec call 的两段贡献；但 PSQ `:41` 的 "Per-cycle bound = ONE VEC CALL" 与 `:145` 的"either of two admission edges"并存时，若两边同拍确实需要 2 次调用，bound 就被自己否决 —— 该读法不能同时保住三处文本。
  - **返还触发读法**：可辩称 PSQ 把 `:51` 视作"监听声明"，即本结构也在 W-8b 上动作。但 `:51` 的原句是"the listener is StoreSetCL's `free_store`… declared here because this structure's drain pop originates the edge"，明确本结构只是**起源方**而非消费者；Parent `:163` 的 fan-out 表也只列 StoreSetCL。pre-STA uop 无 PSQ/ORB 条目 ⇒ 无 async physical free ⇒ §3.7/G-42 的"credits move with slots"落地事件不存在 ⇒ mutator 4 对该类无触发方（与 §6:330 的断言冲突）。此半部分无自洽读法可化解。

- 结论：宽度三处互斥（PSQ `:41` 对 Block `:266` / Parent `:125`，StoreInsertPorts=4 见 Block `:228`）为 G-55 未传播的 Major；pre-STA 返还挂在 PSQ `:51` 自己声明"非本结构 callee"的 W-8b 边上（Parent `:163` 亦只路由到 StoreSetCL）⇒ 无触发方，Major。

---

### F6 — 判定: 确认(Blocker)（census 分支为主；双射分支部分成立）

- 核对路径
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:237`（**G-25：exchange 是 STANDING，非 issue-triggered**；被划掉的正是 "a new issue may replace the youngest PSQ entry into the ORB"）、`:233`（同类 struck 表述）、`:245`（§3.6 site-2 宽度推导：(a) drain pop ≤ `DcacheWritePorts`，**(b) "a swap taken for a new issue, one per `write_addr` call"**，合计 `1 + 2 + 1` = 4）
  - 同文件 `:305`（§4.3 step 8 "ORB promotion/swap" —— 无每拍上界）、`:247/:249`（reader-guard 只 stall 单个目标条目）
  - 同文件 `:151`（§3.0 "So `free_credits` **never conserves against ORB data-only occupancy**"）对 `:256`/`:145`（"a credit exists iff a slot is free"）与 `LSQv2_Block_Spec.md:588`（同句为 G-42 守恒陈述）
  - 同文件 `:155/:157`（§3.1 从 free list 分配，无失败臂）、`:43`（§1.1 `write_addr` 返回 `ps_idx`/`orb_idx`，无 no-slot 返回）、`:163`（§3.2 data-only 用 uop 已 reserved 的 `nsLsElem` 池）
  - `LSQv2_LoadQueueRAW_SubBlock_Spec.md:111`（§3.3 census 逐字复制 "plus one swap per new issue — `write_addr`'s ≤ `storeAddrPorts + VStoreAddrPorts`"）、`:85`（§2 `P0Slots = MaxFlowNum + storeAddrPorts` = 18；推导到达值 11）、`:163/:167`
  - `LSQv2_Block_Spec.md:189/:190`（PSQSize=64 / ORBSize=16 于 parity；minimal 16/8）、`:255`（minimal 24 = 16+8）、`:266`（`PSQCredits` init = `PSQSize + ORBSize`）
  - 全集合检索：无任何站点为 standing exchange 声明每拍上界。

- 原文事实
  1. site-2 的 (b) 项触发条件（"new issue"）已被 §3.6:237 与 ADR G-25 划掉。
  2. standing exchange 无每拍速率陈述；条件为不动点式（"whenever the PSQ is full and…"），一次交换后 PSQ 仍满、条件可再成立。
  3. §3.0:151 与 §3.7:256 对"credit ↔ free slot"给出相反陈述。

- 反证尝试
  - **(census 分支不可化解)** 上界只能取自"promotion 的两个来源"：pop ≤ `DcacheWritePorts`=1（:245/§3.5:205）与 standing exchange ≤ `ORBSize`。parity 下 `ORBSize`=16（Block `:190`）⇒ site 2 ≤ 1+16 = 17 ⇒ 三个 site 之和 = site1 3 + site2 17 + site3 4 = **24 > `P0Slots` 18**（RAW `:85`）。RAW `:111` 的"the retained capacity dominates the derived one-call arrival (slack 7)"因此不成立；即便按 minimal 档（ORB=8）总数 16 ≤ 18 侥幸通过，推导前提也仍是错的。唯一可为其辩护的读法（"standing exchange 每拍至多 1 次"）在 PSQ/Block/Parent 中都找不到陈述句，属补语义。
  - **(双射分支部分可化解)** 指控"data-only ORB 条目否认双射"过强：§3.0:151 说明 data-only **不新增 decrement**，它占用的是该 uop 在 admission 边已扣的 `nsLsElem` 池（§3.2:163），故守恒在稳态成立；真正的矛盾只在两处措辞（`:151` 的"never conserves" vs `:256`/Block`:588` 的"a credit exists iff a slot is free"）与**早 STD + 跨行 scalar** 的瞬态（2 credits 对 3 个 slot，data-only 在同一 STA pass 才释放，§3.2:163）。
  - **(alloc 无失败分支)** §3.1:155/§1.1:43 确实无"两表俱满"臂，而 §3.6:237 自己以 "PSQ 16/16 + ORB 4/4 + free_credits = 0" 讨论占用 ⇒ 设计隐含占用与 credit 等价；一旦按 `:151` 的例外，credits>0 而无 free slot 的角落没有规定行为。此半部分为真但属边角（transient 可在一 pass 内消解）。

- 结论：PSQ `:245` 的 site-2 上界 (b) 项建立在 `:237` 已划掉的触发条件上，并被 RAW `:111` 逐字继承，导致 RAW `:85` 的 `P0Slots` 校验在 parity 档可被 `ORBSize`=16 的 standing exchange 突破 —— **Blocker**；双射分支按 `:151` 降为措辞级 Major。

---

### F7 — 判定: 推翻（残留仅文字级）

- 核对路径
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:311`（§5 同一句内：划掉"every store `translate_req` presents the cross-line LINE INDEX"，又保留"the initial cross-line pair's two requests still carry M5's LINE INDEX"，末尾又说"the bit is kept only for `g-frag1`'s encoding stability"）、`:328`（§6 `test_drain.py`："a store `translate_req` presents the cross-line LINE INDEX **instead, asserted in `test_stale_nack.py`**"）、`:332`（§6 `test_stale_nack.py` RE-SCOPED：断言 re-issue 呈 `is_frag1 = 0` 且无 `line_idx` 字段）、`:359`/`:374`（§7 两行）、`:126`/`:137`/`:139`（`line_idx` DELETED）、`:215`/`:217`（drain 呈 0）、`:277`（§3.9 re-issue 呈 0）
  - `LSQv2_Block_Spec.md:143`（§2.1 `ReqTagW` 行："on the STORE side the bit is LIVE as the cross-line LINE INDEX (ADR §20 M5)"）、`:155`/`:157`（§2.1 表下注）、`:64`（§0：两个普通 cflow 各自发 `translate_req`，携带 line index；"the DRAIN still presents 0"）
  - `LSQv2_StoreUnit_SubBlock_Spec.md:68`（§1.2 `translate_req` 行：`is_frag1` = 跨行 LINE INDEX）、`:69/:70`（`alloc_tlb_txn`；"the entry-driven retry presents `is_frag1 = 0`"）、`:118/:120`（§3.1 #2b/#3）、`:186/:192`（§3.6/#2）、`:221`（§4 timing）、`:233`（§5）、`:256`（§6 断言低/高两条 tag 的 0/1）、`:307/:317`（§8 `[g-frag1]`/`[g-cc-split]`）
  - ADR `0043…md`（§20 M5 / G-9 / G-31 的分工：G-31 删 **字段**，M5 保留 **tag 位**；G-9 把 M5 限定在 `translate_req`）

- 原文事实
  1. Block `:143` 与 StoreUnit `:68` 的口径**相同**（store 侧初始跨行 pair 的两条 `translate_req` 以 `is_frag1` 作 line index；load 侧保留 splice 选择子）。
  2. 集合内实际存在三分而非三分互斥：drain 恒 0；初始跨行 scalar pair 的 `translate_req` 携带 line index；§3.9 entry-driven re-issue 恒 0；`line_idx` ctrl **字段**删除。
  3. PSQ `:328` 与 `:332` 断言对象不同（drain vs re-issue），可同时成立。

- 反证尝试
  - 指控称"两条测试断言必有一测恒失败"：核查 `:328` 与 `:332` 后不成立 —— `:328` 断言所有 **drain** 请求 `is_frag1 = 0`（与 `:215`/§5:311 一致），`:332` 断言 **re-issue** 为 0 且无 `line_idx` 字段（与 §3.9:277、StoreUnit:70 一致）；两者无冲突。`:328` 的问题只是把"初始 pair 携带 line index"的断言指向了 `test_stale_nack.py`，而该文件的该断言已被 `:332` RE-SCOPED 掉（该断言实际在 StoreUnit `:256`），属**失效交叉引用**，非矛盾。
  - 指控称"Block §2.1 与 StoreUnit §1.2 持相反口径"：直接否证（Block `:143`/`:155`/`:157`/`:64` 与 StoreUnit `:68`/`:120`/`:192`/`:221`/`:233`/`:256`/`:307`/`:317` 一致）。
  - 残余真实缺陷：PSQ `:311` 单句自相矛盾（划掉 M5 的 translate_req 半句、句子后半又重述它、结尾又说"只保留编码稳定性"），`:359` 同样以删除线包裹 §20 M5/G-9 引用；PSQ `:328` 的交叉引用悬空。这些是**定位/表述级**问题，不影响可实现性。

- 结论：有效立场唯一且跨文件一致（Block `:143`/`:155`、StoreUnit `:68`/`:256`、PSQ `:359`/`:374`），指控的"三种互斥立场 + 必失败测试"不成立，应**丢弃**；仅保留 PSQ `:311` 与 `:328` 两处文字级修正。

---

### F8 — 判定: 推翻

- 核对路径
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:47`（§1.1 `redirect_clean`：mark 立即逻辑死亡、物理 free 异步、credit 在 free 落地时增）
  - 同文件 `:256`（§3.7："LOGICAL DEATH IS IMMEDIATE: **this pass** applies the cancel's field-clears"；free-without-drain 臂；"a mark-time effect: the §3.8 walk skips the cancel-marked positions the moment the mark lands"）
  - 同文件 `:299`（§4 latency 行："the mark lands **next cycle** (recovery, VSQ §3.3)"）、`:305`（§4.3 九步：step 1 = `redirect_clean`，step 2 = drain engine，step 9 = `@update_ff`）
  - 同文件 `:330`（§6 `test_redirect_clean.py`："a cancel-marked entry **never issues a drain write** and a racing write's ack is dropped by `idx`"）、`:331`（§6 `test_mark_drain.py`："the mark lands in **one cycle** and makes the marked entries logically dead at it"）
  - 同文件 `:213`（§3.5 的 G-42 排除条款：marked 条目永不被 cursor 选中）、`:264`（§3.8 skip term）
  - `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:40`（§1.1 `cancel_after`：mark 语义）、`:28`（§0：G-42(i) "the squash contributes the **one-cycle mark**"）、`:154`（§3.3 step 2：mark 不推进指针，物理 free 才推进）
  - `LSQv2_Block_Spec.md:588`（§6.6：fan-out 一拍并行写 mark；credits 随 free 返还）、`:632`（§7 `test_mark_drain.py` 五性质：mark 1 cycle）
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:153`（parent 侧同一字段清单）

- 原文事实
  1. 三处分别写"this pass 应用字段清除"（:256/:47）、"the mark lands next cycle"（:299）、"the mark lands in one cycle"（:331）。
  2. §4.3 把 `redirect_clean` 排在 step 1、drain engine 排在 step 2。

- 反证尝试
  - **CL 语义参照面读法（成立）**：本集合的 §4 latency 表以"入边 N → 效应可见 N+1"为约定（见同表 :294/:295 与 StoreUnit `:216/:222`）；`@update_once` 内 step 1 处理 ingress、step 9 `@update_ff` 提交，因此"同一 pass 应用清除"与"下一拍对外可见"是同一事件的两个参照面，`:331` 的"one cycle"则来自 G-42(i) 的**一拍并行 fan-out**（VSQ `:28`、Block `:588/:632`），指 parent→children 的标记节拍而非 PSQ 内部延迟。三句可同真。
  - **"同拍是否发出被 cancel 的写不可判定"（反向不成立）**：正是指控引用的 intra-pass 顺序使该问题可判定 —— mark 在 step 1 清 `allocated/addrValid/…`（:256），drain 在 step 2 读资格，且 §3.5:213 单列"cancel-MARKED 条目永不被选中 for drain"、§6:330 把它写成断言、:256 另规定 racing ack 依 `idx` 丢弃。把 mark 排在 drain **之前**恰恰消除了歧义；指控把它当作歧义来源是误读。
  - 唯一残留：:299 的行名（"the mark lands next cycle"）与 :256 的"this pass"用词不统一，属可读性问题。

- 结论：PSQ `:299`/`:256`/`:331` 三句在同一 CL pass 约定下互相一致，且 `:305` + `:213` + `:330` 已确定"被 cancel 的写不发"；指控应**丢弃**。

---

### F9 — 判定: 确认(降级为 Major)（(b) 为实质缺陷；(a) 为缺陈述；(c) 推翻）

- 核对路径 (a) 向量 cflow 的 `translate_req`
  - `LSQv2_StoreUnit_SubBlock_Spec.md:37`（§1.0 s0：cflow computation（vector）+ `translate_req` issue）、`:38`（§1.0 s1：**一个** `translate_result` → §3.2 效果集）、`:115`（§3.1 #1：Vector 先算 active flows 再做对齐三分）、`:120`（§3.1 #3：`translate_req(tag, vaddr, cmd, epoch, tlb_hint)` 单 vaddr + `alloc_tlb_txn` 每 issue 一次）、`:125`（§3.1a："then at s1 (hit): one PSQ `write_addr` call per cflow … `psLsElem` calls in all"，未提该 uop 共发几条 translate、跨几拍）、`:142`（§3.2 #1a）、`:214/:215`（§4：s0→s1 = 1 cycle；`translate_req`→`translate_result` = 1 cycle）、`:218`（§4：Vector STA = 首条 `write_addr` 1 拍，之后 pipeline 被占 `psLsElem` 拍）、`:221`（跨行 scalar："two translates ACROSS CYCLES"）、`:197`（§3.7：`write_addr` per-cflow 的 latency 陈述）
  - `LSQv2_Block_Spec.md:232`（§2.3 `DTLBPorts` = LoadPorts 3 + storeAddrPorts 2 + **VStoreAddrPorts 1** + entry-driven 1 = 7，"A legal cycle never presents more than 7"）、`:271`（同 census）、`:64`（"each of the two ordinary cflows … issues its OWN `translate_req`"）、`:546`（cross-cycle + `FlowIssueRate = 1`）
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:42`（`alloc_tlb_txn` "one call per store `translate_req` issue（≤ the store side of `DTLBPorts`）"）、`:43`（`write_addr` ≤ `storeAddrPorts + VStoreAddrPorts` = 3/cycle）
- 核对路径 (b) `amo_rec` 的 `amo_op`/`size`
  - `LSQv2_StoreUnit_SubBlock_Spec.md:104`（§2 `amo_rec[vsq_id]`："**STD accept** writes `{rs2, amo_op, size, old, fired}`"）、`:160`（§3.3 #3 同一写法）、`:57`（§1.1 `execute_store_data`：scalar `(tid, vsq_id, data, squashed=False)`；vector `(tid, uop_id, vs_value[VLEN])`）、`:55`（§1.1 `execute_store_addr`：`(tid, vsq_id, vaddr_operands, size, rob_idx, pc, flags{is_sc,is_atomic,is_release,is_cbo,cbo_class,barrier}, cluster_id, iq_local_id)` —— 有 `size`/`is_atomic`，**无 `amo_op`**）、`:59`（`amo_old_value`：`(sq_phys_idx, data, size)`）、`:89`（§1.3 组合读只允许"own reservation registers + committed redirect register"）
  - `LSQv2_Block_Spec.md:296`（§3.1 `insert_store` 携带 `amo_op`、`mem_size` —— 该边到 VSQ/dispatch）、`:421`（§3.6："`amo_rec` … written at STD accept"）、`LSQv2_LSQParentCL_SubBlock_Spec.md:111`（Q-5′ pending table 字段清单含 `amo_sq_phys_idx`，**无 `amo_op`/`size`**）、`:81`（W1a/W1d 的 `insert_store` payload）
  - `LSQv2_StoreUnit_SubBlock_Spec.md:255`（§6 `test_amo.py` 要求 RMW 结果为唯一 `write_data`）
- 核对路径 (c) misaligned AMO/SC
  - `LSQv2_LoadUnit_SubBlock_Spec.md:126`（§3.1 #1 四分类 (a)aligned (b)in-line misaligned (c)line-crossing head (d)vector-unaligned raise，"Classes (b) and (c) are scalar-only; class (d) is vector-only"）、`:215`（§3.9 LR/AMO："**A misaligned AMO/SC raises `addr_misaligned`** (C-9 — no fragment split, no second translate…)"）、`:263`（§6 `test_alignment_classes.py` F-63 的 totality 断言）、`:280`（§6 AMO 测试义务亦含 "misaligned AMO raises (C-9)"）
  - `LSQv2_StoreUnit_SubBlock_Spec.md:119`（§3.1 #2c："**Misaligned AMO/SC raises the same way** (C-9 …)；the faulting element index `elem` is known HERE, at s0"）
  - `LSQv2_Block_Spec.md:562`（§6.3：C-9 "a misaligned AMO/SC raises `addr_misaligned` — no fragment split, no second translate"）

- 原文事实
  1. §1.0 的 s0/s1 行把 `translate_req` 写作"每 pass 一条、1 拍后回结果"，§3.1a 只把 `write_addr`/RAW 的 `psLsElem` 多拍性写清（:38/:125/:214/:218）。
  2. `amo_rec` 的三个声明点（:104/:160/:421）都要求 `amo_op` 与 `size` 在 **STD accept** 可得，而 STD 入边载荷（:57）与 STA 入边载荷（:55）都不含 `amo_op`，parent 记录（:111）亦无。
  3. C-9 的 raise 在 LoadUnit §3.9:215、StoreUnit §3.1 #2c:119、Block §6.3:562 三处均有正文入口。

- 反证尝试
  - **(a) 可反推 ⇒ 降级**：Block `:232` 把 vector STA 计为 **1** 个 requester/拍、PSQ `:43` 把 `write_addr` 聚合上界写成 3/拍、`alloc_tlb_txn` 写成"每 issue 一次"——三者唯一读法就是"向量 uop 按 cflow 逐拍发 translate、`psLsElem` 拍内完成"。因此不是"整体缺失"，而是 StoreUnit 自身 §1.0/§3.1a/§4 未陈述该计数（照 :38 的字面单结果模型甚至可被读成一拍 16 条，违反 :232 census）⇒ **Major（缺陈述，可判定）**。
  - **(b) 无可反推载体 ⇒ 指控成立**：任何指向 StoreUnit 的入边都不携带 `amo_op`（:55/:57/:59、§1.3:89 禁读外部状态、parent :111 无该字段），而三处正文一致要求 STD accept 写它；`size` 只在 STA 边有、STD 边无。故 `new = f(old, rs2)` 的操作码在本结构内不可获得 —— 指控的"无载体"这一半成立，且需一次载荷补写（`execute_store_addr` 或 `execute_store_data` 扩字段，类似 §8 `g-18` 对 `barrier` 的批准流程）。
  - **(c) 推翻**：四分类是几何分类，C-9 的 raise 由 §3.9:215 / StoreUnit:119 独立给出并写进测试义务（LoadUnit:280），`:263` 的 "classification is total (no address falls through unclassified)" 断言的是几何覆盖，atomic 地址仍被 (a)/(b)/(c)/(d) 覆盖，只是 (b) 未加"atomic 例外"限定词。残余仅为措辞：`:126` 的 (b) 与 C-9 对同一地址给出"one cflow / raise"两种动作，建议加一句限定，属 Minor。

- 结论：F9(a) 降为 Major（StoreUnit `:38/:125/:214` 未陈述向量 translate 计数，需引 Block `:232` census）；F9(b) 确认（`amo_op`/`size` 无载体：StoreUnit `:104/:160/:57/:55/:59/:89` + Parent `:111`）；F9(c) 推翻（LoadUnit `:215/:280`、StoreUnit `:119`、Block `:562` 已给出 s0 入口）。

---

### F10 — 判定: 确认(降级为 Major)（§2 写者栏错列；"no number is restated" 分支推翻）

- 核对路径
  - `LSQv2_StoreSetCL_SubBlock_Spec.md:69`（§2 `state_lfst` 写者栏：`alloc_store`；`clear_lfst`（§3.4 squash、§3.4 #5 `free_store`、§3.3 step 3）；**"threshold clear"**）
  - 同文件 `:68`（§2 `state_ssit` 写者栏含 "threshold clear (§3.2 #5)"）、`:106`（§3.2 #5：达 `StoreSetClearThreshold` 时 "clear **the whole SSIT** (all invalid, strict bits included) and reset the counter"）、`:71`（`state_clearCounter`："at the threshold → **SSIT** all-invalid"）、`:136`（§3.5 strict reset 也只清 SSIT strict 位）、`:184`（§6：strict 死于 SSIT threshold clear）
  - 同文件 `:77`（不变量 #1：`state_lfst[s].valid ⟺` (a) storeList 有同 `vsq_id` 活条目 ∧ (b) `addr_ready == False`；"**Three** `clear_lfst` edges maintain it"）、`:78`（#2 唯一性）、`:79`（#3 strict 存活于 LFST invalidation）、`:118`（§3.3 step 3 的 translation clear）、`:125`（§3.4 #2 unconditional clear）、`:52`（§1.1 `free_store`）
  - `LSQv2_Block_Spec.md:198`（`SSITEntries` 1024）、`:199`（`LFSTEntries` 64，`SSIDWidth`=6）、`:200`（`StoreSetClearThreshold` 250000，"the whole SSIT is invalidated"）、`:201`（`strictResetPeriod` 8192）
  - `LSQv2_StoreSetCL_SubBlock_Spec.md:26`（§0 绝对规则："every use cites a Block row and **no number is restated here**"）、`:126`（"VSQSize + LFSTEntries, both Block §2.2 constants (**128 + 64** at parity)"）、`:157`（§7："Formerly this spec carried `strictResetPeriod = 8192`…"）、`:215`（§7 行内复述 `SSITEntries = 1024`、`LFSTEntries = 64`、`strictResetPeriod = 8192`）、`:238`（§8 `[g-22]` tombstone 同样复述）

- 原文事实
  1. §2:69 把 "threshold clear" 列为 `state_lfst` 的写者之一，而 §3.2 #5:106、§2:71、§6:184、Block §2.2:200 全部把 threshold 的清除对象写成 **SSIT**。
  2. §3:77 自陈 LFST 只有**三条** clear 边（squash / `free_store` / translation）。
  3. §7:215、§8:238、§3.4 相关处（`:126`）确实复述了 1024/64/8192/128+64。

- 反证尝试
  - **"threshold 也清 LFST"读法**：可辩称 §2:69 是简写、作者意图是"threshold 时整表复位"。但 `:77` 把 LFST 的 clear 边数目**封闭为 three**，`:79` 又规定 strict 属性存活于 LFST invalidation；若照 §2:69 实现，则 storeList 中 dispatched-untranslated（`addr_ready` 仍 false）条目的 `state_lfst[s].valid` 会被清成 0，直接违反 #1 的 ⇐ 方向；且 §3.2 #5/§2:71 两处正文都不产生该清除 —— 无法在正文内自洽。故第一半成立，是"§2 census 多列一个不存在的写者"。
  - **"复述即违规"读法（推翻第二半）**：`:215/:238/:126` 的数值与权威行 Block `:198/:199/:201/:200` **逐一相等**（1024/64/8192；`VSQSize`=128 + `LFSTEntries`=64），不产生任何取值歧义；`:157/:238` 还在说明" Formerly assumed 8192 → 现在是可引用的 Block 行"，属 provenance 记录。因此该项是 §0 自设"只引不抄"规则的违反，不是可判定性缺陷（本评审不做风格评论）⇒ 第二半**丢弃**。
  - 严重性依据：违规后果是 LFST 预测表可能提前失效（丢预测、不丢正确性）+ 一条不变量被实现破坏；无死锁链 ⇒ Major 而非 Blocker。

- 结论：StoreSet `:69`（`state_lfst` 写者栏）与 `:106`/`:71`/`:77`（threshold 只清 SSIT、LFST 只有三条 clear 边）互斥，按 `:69` 实现即违反不变量 #1（`:77`）的 ⇐ 方向，**降级 Major**；"no number is restated" 分支因复述值与 Block `:198/:199/:200/:201` 完全一致而**推翻**。

---

### F11 — 判定: 确认(降级为 Major)

- 核对路径
  - `LSQv2_Block_Spec.md:550`（§6.2 step 6："**The advance takes TWO TRIGGERS (ADR §20 M3):** (a) `uop_drained` … (b) the RETIRE edge …"，同段末 "Mechanism home: VSQ §3.2 #1a/§3.6 #4, PSQ §3.5"）、`:578`（§6.4a step 5："The advance takes the **two** ADR §20 M3 triggers (step 6's form)"）、`:769`（§7 对照表："the FREE/DEALLOC advance takes **TWO triggers, not one**"）、`:588`（§6.6 mark-and-drain：各 child 自定节奏 free，credit 随 free 返还）、`:632`（§7 `test_mark_drain.py` 五性质）
  - `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:108`（§3.2 #1a：标题即写 "TWO triggers, ADR §20 M3, **plus §20 G-42's THIRD LANDING** the same advance consumes … without it `state_dealloc_ptr` wedges behind a marked hole"，正文给出 (a) ≤ N、(b) ≤ `uopNum_max`、(c) echo-paced 三项界）、`:19`（§0 R4 bullet：同样三写）、`:222`（§4.1 step 2a：third landing 明确被 advance 消费）、`:154`（§3.3 step 2：marked 条目在 async free 落地时 clear `allocated` 并让指针越过）、`:293`/`:300`（§7 行仍只列两 trigger）、`:240`（§5 界：只写 N + `uopNum_max`）
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:256`（G-42 async free）、`:330/:331`（§6 断言 eventual free 与 conservation）
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:85`（W20 行："this row is **trigger (a) of TWO**"）
  - ADR `0043…md`（§20 M3 的两触发裁定；G-42 的 mark/async-free 裁定）

- 原文事实
  1. VSQ `:108`/`:19`/`:222` 三处把 dealloc advance 写成"两 trigger + G-42 的第三 landing"，并声明缺第三项会 "wedges behind a marked hole"。
  2. Block `:550`/`:578`/`:769` 三处以封闭语气写 "TWO TRIGGERS / not one"；Parent `:85` 亦写 "trigger (a) of TWO"。
  3. VSQ `:240`（成本行）与 `:293`（§7 delta 行）自己也回到两项，未含第三 landing。

- 反证尝试
  - **委托读法（部分成立，故降级）**：Block `:550` 同段落以 "Mechanism home: VSQ §3.2 #1a/§3.6 #4" 明确把机制权威交给 VSQ，Block `:588`/`:632` 也已陈述"各 child 自行 free、credit 随 free 返还、 eventual free 是测试 liveness 义务"；因此"只按 §6 实现必死锁"在文本链上被 home 引用缓解 —— 读者沿引用可达三项事实。但 §6.2/§6.4a/§7 三处把**数量**写成 "TWO … not one"，且 Parent `:85` 的 "(a) of TWO" 也同口径，属 G-42 未传播的过期站点（与 F5(1) 同一失效模式）。
  - **"第三 landing 不算 trigger"读法（可成立）**：VSQ `:108` 刻意用 "landing" 而非 "trigger"，并说 advance 消费它；据此 Block 的 "TWO TRIGGERS" 在术语上无误，缺的是 advance 的第三项输入。即便如此，Block §6 作为流程权威未把第三输入列入任何步骤，实现者无从得知 marked-not-yet-freed 槽位应被指针越过 —— 缺陷实质仍在。
  - VSQ 内部亦不一致（`:108/:19/:222/:154` 三 vs `:293/:240` 二），说明这是跨文件的传播遗漏而非有意分层。

- 结论：Block `:550`/`:578`/`:769`（含 Parent `:85`）的封闭 "TWO" 计数与 VSQ `:108`/`:19`/`:222` 的 "two triggers + a third landing" 不一致；因 `:550` 自身已引 mechanism home 且第三项被称作 "landing" 而非 "trigger"，降级 **Major**（仍须补写，否则按 §6 实现的 `state_dealloc_ptr` 无法越过 marked 槽位）。

---

## 汇总表

| 项 | 判定 | 关键依据（file:line） |
|---|---|---|
| F1 | 确认(降级 Major) | PSQ:127/157/186/197（fault 分支推翻）；PSQ:236+209（nack 分支 = F2 后果） |
| F2 | 确认(Blocker) | PSQ:127 vs :277/:236/:213/:191；全集合无第二 addrValid setter |
| F3 | 确认(Blocker) | PSQ:188/:223/:305（walker 无排位、pop 清 allocated、无 re-seed）+ :327 与 :46/:132/:188 硬冲突 |
| F4 | 推翻 | PSQ:237/:264/:269/:267 年龄链使被逐者必在指针之后 |
| F5 | 确认(降级 Major) | PSQ:41 vs Block:266/Parent:125（StoreInsertPorts=4，Block:228）；ADR 0043:360 提供裁定；PSQ:256 挂 :51/Parent:163 非本结构边 |
| F6 | 确认(Blocker) | PSQ:245 的 (b) 项 = 已 struck 触发（:237）；RAW:111 逐字继承；ORBSize=16（Block:190）可破 RAW:85 的 P0Slots=18 |
| F7 | 推翻 | Block:143/:155 与 StoreUnit:68 同口径；PSQ:328/:332 断言对象不同可同真（残留仅 PSQ:311 文字） |
| F8 | 推翻 | PSQ:4:299/§3.7:256/§6:331 同一 pass 约定的三个参照面；:305+:213+:330 已决定"cancel 写不发" |
| F9 | 确认(降级 Major) | (a) StoreUnit:38/:125/:214 未陈述向量 translate 计数（Block:232 可反推）；(b) amo_op 无载体 StoreUnit:55/:57/:59/:104/:160 + Parent:111；(c) 推翻 LoadUnit:215/:280、StoreUnit:119 |
| F10 | 确认(降级 Major) | StoreSet:69 与 :106/:71/:77 互斥；复述数字与 Block:198-201 全等 ⇒ 第二半推翻 |
| F11 | 确认(降级 Major) | Block:550/:578/:769 "TWO" vs VSQ:108/:19/:222 "two + third landing"；:550 已引 mechanism home |

**建议丢弃的指控分支**：F1 的 fault 分支；F4 全部；F7 全部（降为 PSQ §5:311 / §6:328 文字修正）；F8 全部；F9(c)；F10 的 "no number is restated" 分支；F6 的 "data-only 否认双射" 强表述（保留为 §3.0:151 与 §3.7:256 的措辞冲突）。
