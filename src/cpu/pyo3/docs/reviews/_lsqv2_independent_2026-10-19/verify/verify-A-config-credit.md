### A1 — 判定: 推翻（Blocker 表述不成立）；仅降级保留一项 Major（PSQ §2:103 的 "4 scaled" 残留）

- 我的核对路径:
  - `LSQv2_Block_Spec.md:124`（§2 前言：唯一常数之家）与 §2.2 表头/`ORBSize`/`PSQCredits` 行（实际读 `:182,189-191,203,209-211,219`）、`:246`（§2.4 MinimalLsqV2Config）、`:254,255,259,260,266`（§2.6）、`:280`（权威顺序）、`:663`（§7 sizing sweep）
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:29`（§0 V13/I2）、`:103`（§2 `orb_free_list` 行）、`:381`（§7 delta）、`:394`（§8 `[g-2]`）
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:304`、`LSQv2_LQSupport_SubBlock_Spec.md:51`
  - 权威原文（非评审材料，未被禁）：`docs/superpowers/o3_execute/adr/0043-…md:197,235,342`（§17 `g-2`、§20 G-46 全文）
- 原文事实:
  - Block §2.2:190 一格内两值分属两列：Parity `16 = PSQSize/4`，Scaled-down(§2.4) `8 = PSQSize/2`（"tier override, ADR §20 G-46 — minimal only"）。
  - Block §2.4:246 "`PSQCredits` at the scaled config = `PSQSize + ORBSize` = 16 + 8 = 24 ≥ 22"；§2.6:255 "the former 20 < 22 tension is CLOSED by the override"。
  - PSQ §2:103 却写 "Value ruled: `ORBSize = PSQSize/4` … **16 parity / 4 scaled** — … with the minimal-tier override `ORBSize = PSQSize/2` = 8"。
  - ADR:342（§20 G-46）"at `MinimalLsqV2Config` only, `ORBSize` takes `PSQSize/2` … pool 20 → 24"。
- 算式: `MaxFlowNum=16`, `StoreInsertPorts=4` → 界 = 16 + 2·(4−1) = **22**（指控所述表达式属实）。
  - 规范声明的 minimal 配置：PSQSize 16 + ORBSize **8** = **24 ≥ 22** ✓（同时满足 per-uop 24 ≥ 16）。
  - 只有取 `/4` → 16 + **4** = **20 < 22** ✗ —— 而这正是 §2.6:259 明文禁止的读法（"the bare `/4` equality is self-false at the minimal tier and **may not be swept unqualified**"）。
- 反证尝试:
  1. **分级读法成立**：`/4` 是 parity + VLEN 缩放档（x=2/4 → 32/64，见 §2.2 tier 表:210），`/2` 只属 §2.4 MinimalLsqV2Config；§2.2 两列的数值（16/8）本身无歧义，`PSQCredits` 三处（190/246/255）均算得 24，指控的"同表两值互相矛盾 + 20 违反 22"在父规范里不成立。
  2. **术语二义**：同一句里 "scaled" 既指 §2.2 表格的 "Scaled-down (§2.4)" 列（=minimal）又指 VLEN 缩放档，故 "parity/scaled keep `PSQSize/4`" 自指矛盾 —— 这是真实的措辞冲突，但不改变任何数值。
  3. **残留是真的、且非风格问题**：PSQ §2:103 的 "**4** scaled" 是被 §20 G-46 明确作废的字面值（4 只能由 PSQSize=16 得出，即 minimal 档），它与该格后半句 "= 8" 自相矛盾；若实现者取 4，则 20 < 22 违反父规范 §2.6 自身的界。父规范 §3:280 的权威顺序（Block > sub-block）使该矛盾**可判定**，故不构成 Blocker。
- 结论与最终措辞建议: 「A1 的 Blocker 表述应予推翻：Block §2.2 的 `PSQSize/4`/`PSQSize/2` 是**已限定的分档**（parity/VLEN 档 vs §2.4 minimal），代入 `PSQSize=16` 的规范值是 `ORBSize=8` → `PSQCredits=24 ≥ 22`，并不违反界；仅保留一项 Major：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md §2:103` 仍写 "16 parity / **4** scaled"，与同格及 Block §2.4 的 8 直接矛盾，且若按此实现会使 `PSQCredits=20 < 22`，须删该字面值并统一 "scaled" 的所指。」

### A2 — 判定: 确认(Blocker)（"每拍调用上界"两处数值互斥；"丢一次 decrement" 子项被文本化解）

- 我的核对路径: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:41`（§1.1 `reserve_credits`）、`:145`（§3.0 第一/二段）、`:149`（§3.0 四 mutator）、`:30`（I5/I6 ≤1 call/接口/拍）；`LSQv2_LSQParentCL_SubBlock_Spec.md:60`（W1f）、`:125`（§3.1 #2）、`:218`（§3.6 rule 2）、`:264`；`LSQv2_Block_Spec.md:228`（`StoreInsertPorts`=4）、`:235`（`VLoadPorts`=1）、`:255`、`:266`、`:618`、`:717`；`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:38,292`；权威原文 `adr/0043-…md:360`（§20 G-55 全文）。
- 原文事实:
  - PSQ §1.1:41 = `(tid, [(vsq_id, nsLsElem)] ≤ 2)` + "**ONE VEC CALL per cycle**, up to 2 pairs (bound = draw rate)"；PSQ §3.0:149 复述 "ONE VEC CALL per cycle, up to 2 pairs"。
  - Parent §1.2b:60 同写 `≤ 2`，并注 "two at the ruled draw-rate width (ADR §20 G-55)"。
  - 但 PSQ §3.0:145 / Parent §3.1 #2:125 / Block §2.6:266 / Block §8:717 / VSQ §8:292 全部写 `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`（=4）。
  - ADR §20 G-55 本身即自相矛盾："up to 2 pairs … the bound is the admission draw rate (**≤ `StoreInsertPorts` reservations per cycle**, two at the ruled width)"。
- 算式: 最坏合法 bundle = 1 个 vector uop（`VLoadPorts`=1 限 1 个，`nsLsElem ≤ MaxFlowNum`=16）+ `StoreInsertPorts − 1` = 3 个 scalar store（各 `nsLsElem`=2）→ `{16,2,2,2}` = 22 credits = **4 个 (vsq_id, nsLsElem) 对**，须在同一拍的 admission pass 内取走（Block §7:618 明文要求 "dispatch a legal worst-case bundle … in one cycle"）。`4 pairs > 2 pairs/call × 1 call/cycle` ⇒ 界 2 承载不了界 22 的推导前提；若界 2 为真，则 §2.6:255 的最坏 bundle 应为 `{16,2}`=18，G-46 为凑 24 而放大 ORB 的动作也随之失去依据。
- 反证尝试:
  1. "≤2 是每边、两边共 4" —— 被 PSQ §1.1:41 的 "ONE VEC CALL per cycle" 与 PSQ §0:30 的 I5（≤1 call/接口/拍）否证；且即便如此 dispatch 单边仍需 4 对。
  2. "bundle 实际最多 2 个 store" —— 被 §2.3:228（`StoreInsertPorts`=4，与 `LoadInsertPorts` 分行）与 §2.6:255/§7:618 否证。
  3. "G-55 晚于 G-27，故 2 为准" —— 可作裁决依据，但 2 一旦为准，父规范 §2.6:255/§7:618 的测试激励即为非法调用（超出声明的 payload 界即 §1.1 的 hard raise），仍须架构裁决；不能靠阅读顺序消解。
  4. "丢 decrement" 子项：**不成立** —— Parent §1.2b:60 与 §3.1 #2:125 明文 "the two call sites cannot both spend the same credits in one cycle / the promotion edge's take also debits `avail` in the same combinational pass — two edges, one balance, no overdraft"（ADR §20 G-27）。
- 结论与最终措辞建议: 「A2 确认：`reserve_credits` 的每拍 payload 上界在规范集内存在 2 与 `StoreInsertPorts`=4 两组互斥取值（PSQ §1.1:41 与 §3.0:145、Parent §1.2b:60 与 §3.1 #2:125 各自同文件自相矛盾，ADR §20 G-55 自身亦然）；而 §2.6:255/§7:618 的 dispatch-bundle 界 22 恰恰要求一拍内递交 4 对，`≤ 2 pairs × 1 call/cycle` 无法承载，故 §7 的 mandatory bundle 测试按界 2 不可执行 —— 需一次裁决（把界统一为 4，或把 bundle 界重推为 18 并撤销 G-46 的 ORB 放大依据）。"两 call site 会丢一次 decrement" 一项应丢弃，Parent §3.1 #2 已用同一 `avail` 余额明文封堵。」

### A3 — 判定: 确认(降级为 Major)，且指控的"站点"home 写错（缺陷在父规范 §2.6，不在 PSQ §8）

- 我的核对路径: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:392-394`（§8 `[g-2]` 全条）、`:102-103`；`LSQv2_Block_Spec.md:254`（per-uop 界 + "ONLY liveness constraint on the ORB's size"）、`:255`（bundle 界 + "strictly dominates"）、`:259-260`、`:246`、`:663`、`:618`。
- 原文事实:
  - PSQ §8:394 "**The only liveness constraint is** §2.6's per-uop `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum`, and it holds at every tier (**parity 80 ≥ 16; minimal 24 ≥ 22** …)"。
  - Block §2.6:254 同一句 "the per-uop bound, **and the ONLY liveness constraint on the ORB's size**"；§2.6:255 "**the DISPATCH-BUNDLE bound … which strictly dominates the per-uop bound above**"。
  - Block §7:663 sweep 同时 assert 两界（"parity 80 ≥ 22; scaled 24 ≥ 22 — both the per-uop and the §20 G-27 bundle bounds"）。
- 算式: per-uop：parity 80 ≥ 16 ✓、minimal 24 ≥ **16** ✓；bundle：80 ≥ 22 ✓、24 ≥ 22 ✓。PSQ:394 的 "24 ≥ 22" 用的是 bundle 的数字去印证 per-uop 的句子（同句又写 "80 ≥ 16"），是标注混淆，非数值错误（24 ≥ 22 ⇒ 24 ≥ 16，保守方向）。可违反性：仅当取被 §2.6:259 明文禁止的 `ORBSize=PSQSize/4=4`（→20 ≥ 16 通过、20 < 22 失败）；§2.4 声明的配置无违反。
- 反证尝试: 把 "ONLY" 读作"唯一**关于 ORB 尺寸本身**的约束"（bundle 界是关于 pool 的），但该读法与 §2.6:255 "strictly dominates the per-uop bound" 直接冲突，且 `ORBSize` 正是 pool 的加数，故不成立；同时该措辞的**源头是 Block §2.6:254**，PSQ §8 只是引用父规范原话，按 §3:280 的权威顺序不构成子块缺陷。
- 结论与最终措辞建议: 「A3 降级为 Major 并改 home：Block §2.6:254 的 "the ONLY liveness constraint on the ORB's size" 与 §2.6:255 的 "strictly dominates" 在相邻两行自相矛盾，PSQ §8:394 继承该措辞并把 per-uop 界写成 "minimal 24 ≥ 22"（应为 24 ≥ 16；22 是 bundle 界）—— 应改为 "per-uop 与 bundle 两界皆为 liveness 约束，bundle 界支配前者"；任何已声明配置均未违反任一式，故不足以 Blocker。」

### A4 — 判定: 确认(降级为 Major)（三个 k 上界并存，且 union 算术确被越界；但无容量/信用数值被破坏）

- 我的核对路径: `LSQv2_LoadQueueReplay_SubBlock_Spec.md:42`（`generation_alloc` payload 界与 "k is the union's total"）、`:43`（`generation_hold`：`k ≤ the generation width` = `MaxFlowNum`，"k > MaxFlowNum is unreachable by construction … and is a hard raise"）、`:111`、`:181`、`:258,262,277`；`LSQv2_LoadUnit_SubBlock_Spec.md:51,52`（§1.0 row 3/4：两源同受 `free_count ≥ k` 约束）、`:73`（"This block assembles the per-cycle union (coalesce emit + scalar s0 accept)"）、`:120`（§3.1a #3）、`:302`、`:316`；`LSQv2_LQSupport_SubBlock_Spec.md:36,37`（alloc_width 与 pacing pair）；`LSQv2_Block_Spec.md:238`（`FlowIssueRate`=1）、`:646`（§7 R3："k = cflows generating this cycle ≤ `LoadPorts`"）、`:665`。
- 原文事实: LRQ §1.1:42 的原子 call "covers the **union** of all sources' generation sets for that cycle … **k is the union's total**"，界 `≤ MaxFlowNum`；LQSupport §1.1:37 同时主张 "(i) 每管线 1 cflow/拍" 与 "(ii) `alloc_width = MaxFlowNum`，故一次原子 call 可取一个 uop 的**整个 cflow set**（最坏 = 16）"，并结论 "no legal generation edge can hard-raise"。
- 算式: 取 (ii) 的字面（一 uop 全集合一拍出）→ `k = 16 (vector whole set) + 3 (LoadPorts 个 scalar s0 accept，各 1 cflow) = 19 > MaxFlowNum = 16`，payload/alloc 界被越，且 `k > MaxFlowNum` 是 hard raise ⇒ 与 "never reachable on a legal stream" 冲突；取 (i) 的字面（vector 1/拍）→ `k ≤ 1+3 = 4`，则 "一次原子取整个 16-集合"永不可达、`alloc_width = MaxFlowNum` 变成无消费者的冗余。两种读法不能同时为真，规范未指定其一；另有 Block §7:646 仍载被 §16 `g-1` 宣布 SUPERSEDED 的第三个界 `k ≤ LoadPorts`。
- 反证尝试: (1) "两源互斥（vector 生成的拍不接 scalar）" —— 全文无此限定，LoadUnit §1.0 row 3 反而说两源 "hold together"；(2) "`k > MaxFlowNum` 的不可达论证（一 uop 的 cflow 数 ≤ 其 flow 数）足以覆盖 union" —— 该论证是 **per-uop** 的，对 **per-cycle union** 无效，这正是指控成立之点；(3) 容量后果：`LRQSize=120`（§2.2）远大于 19，§2.6 的 `LRQSize ≥ MaxFlowNum` 仍成立，故无任何容量/信用数值被违反，仅是宽度/断言的可判定问题。
- 结论与最终措辞建议: 「A4 降级为 Major：`generation_alloc` 的每拍上界在集内并存三式（`MaxFlowNum` / `LoadPorts` / `FlowIssueRate`=1），且父规范的原子"整集合"生成与 scalar `LoadPorts` 相加可达 16+3=19 > 16，使 "k > MaxFlowNum 不可达、故不会 hard raise" 的论证失效 —— 需补一句 union 界（建议 `k ≤ MaxFlowNum + LoadPorts`）或声明两源不同拍；因 `LRQSize=120` 与 §2.6 各数值均未受波及，不到 Blocker。」

### A5 — 判定: 确认(Blocker)（指控的实质成立，但**引用行号有误**）

- 我的核对路径: `LSQv2_LoadQueueRAW_SubBlock_Spec.md:46`（§1.1 `store_addr_writeback`：per-call 容量 `≤ MaxFlowNum + storeAddrPorts` = 18 slots、三到达点）、`:111`（§3.3 census：site1 `storeAddrPorts+VStoreAddrPorts`=3、site2 `DcacheWritePorts+storeAddrPorts+VStoreAddrPorts`=4、site3 `storeAddrPorts+VStoreAddrPorts+1`=4，"= `3·3+1+1` = **11**"，"P0Slots = 16+2 = **18 ≥ 11** … **nothing is dropped**"）、`:85`（§2 `nuke_pipe.p0[]`/`P0Slots`/`p0_occupied`/`p0_age`，"throughput-1-per-cycle with a staging depth"）、`:133`（§4 `≤ N+3+P0Slots−1`）、`:163,167`（§6 两个测试只覆盖"一次 merged call 容量内"）、`:204,207`；生产者侧 `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:245`（site2 宽度）、`:283`（site3 宽度）；对照 `LSQv2_LoadQueueRAR_SubBlock_Spec.md:81`。
- 原文事实: RAW §3.3:111 与 §2:85 均写 "the derived worst-case arrival = **11**（parity 与 MinimalLsqV2Config 同值，§2.4 不缩放端口）"，服务侧 "P1 throughput-1-per-cycle"；§2:85 只说"staged 进**空闲** `p0` slot"，`p0_occupied` 满时无 NACK/hold/退让规则；PSQ §3.6:245 与 §3.9:283 各以 "nothing here adds a port, a queue or a register" 明确拒绝在生产者侧加机制。
- 算式: 净积压 = 11 − 1 = **10 slot/拍** ⇒ `P0Slots`=18 在**第 2 拍**即满（18/10 ≈ 1.8）；即便采最保守的"仅 site1 持续"3/拍，也在第 6 拍满（18/2 = 9 ⇒ 更快）。故 "18 ≥ 11" 只是单拍容量论证，不是速率论证；而声明的 per-call 容量 18 本身就等于 `P0Slots`，一次最大 call 即填满全部槽，次拍再有一次 call 即无处安放。
- 反证尝试: (1) "`P0Slots` ≥ 声明的 per-call 界 ⇒ 永不溢出" —— 只对单次 burst 成立，测试 `test_merged_call_bound.py`/`test_staging_p0.py`（:163/:167）确也只测一次 call，未测持续到达；(2) "生产者被端口宽度自然限速至 1/拍" —— 不成立，site1 的界就是 `storeAddrPorts+VStoreAddrPorts`=3/拍；(3) "reader_guard 即 backpressure" —— 不成立，`reader_guard` 是 same-cycle swap 互锁（RAW §0:34、PSQ §2:106），非速率控制；(4) 有可资对照的正例：同形态的 RAR（§2:81）给出了闭合规则"parked pass 回压产生 further query 的管线，arrival rate falls to the scan rate"，RAW 侧**没有**任何等价句 —— 说明该缺失是 RAW 特有的、而非本集惯例。**指控的站点行号需更正**：`RAW` 全文仅 234 行，"约 291 行"不存在，"约 204 行"是 §7 delta 表行（§14 G-6）；真正的 11/cycle 推导在 §3.3:111 与 §2:85。
- 结论与最终措辞建议: 「A5 确认（Blocker，行号更正后）：RAW 自证到达峰值 11/拍（3+4+4，两档同值）而 P1 服务率 1/拍，`P0Slots=18` 仅证明单拍容量、净积压 10/拍使其在 2 拍内耗尽，全文无 `p0` 满时的 drop/NACK/回压规则，且生产者侧（PSQ §3.6/§3.9）明文拒绝新增任何队列或端口，因而 "nothing is dropped" 是无机制支撑的断言 —— RAW 检查是正确性机制，缺此规则即须由实现者发明（可对照 RAR §2:81 已有的 park-回压闭合）。」

### A6 — 判定: 确认(降级为 Major)

- 我的核对路径: `LSQv2_LoadQueueRAR_SubBlock_Spec.md:81`（§2 `rar_p0[]`："`rar_p0[0 … RarP0Slots−1]` with **`RarP0Slots ≥ LoadPorts`**"）、`:113`（§3.4 两宽度分列：alloc ≤ `LoadPorts`/拍、query ≤ 1/拍 behind staging）、`:119`（§20 G-51 slot valid）、`:128`（§4 "≤ N+1+**RarP0Slots**−1"）、`:134`（intra-pass order）、`:163`（`test_staged_query.py`）、`:201`（§7 delta）；对照 `LSQv2_Block_Spec.md:124`（禁子块自定义容量）、`:126-147`/`:182-201`（§2.1–§2.3 全表）、`:678`（§7 sweep (c) 只覆盖 `XIdxW`，不覆盖容量）。
- 原文事实: `RarP0Slots` 只以不等式出现（"≥ `LoadPorts`"，"the one-call worst case — one `alloc_and_query` admits ≤ `LoadPorts` queries"）；全 15 个 `LSQv2_*.md` 里该符号仅见 RAR:81 与 RAR:128 两处，**Block §2 无对应参数行**（grep 确认，`P0Slots` 亦无 §2 行）。
- 算式: `LoadPorts = 3`（§2.3:228）⇒ 满足不等式的最小值 = 3 ⇒ 延迟上界取 `N+1+3−1 = N+3`；但规范未写"取最小"，取 4/8 亦合法 ⇒ §4:128 的上界与 `test_staged_query.py` 的期望值不能唯一钉死（可判定为符号不等式，不可判定为数值）。
- 反证尝试: 速率闭合**是存在的**（不同于 A5）：RAR §2:81/§3.4:113 明文 "staged, never dropped" + "a pass whose query is staged parks at s3 … that park back-pressures the pipeline … so the arrival rate falls to the scan rate"，且 §6:162 的 `rar_full = free_count < 2×LoadPorts` 另有一套 NACK ⇒ 故 RAR 不因该缺值产生正确性空洞；任何 `RarP0Slots ≥ 3` 都满足行为契约，缺的是**数值 home**，不是机制。
- 结论与最终措辞建议: 「A6 降级为 Major：`RarP0Slots` 无 Block §2 参数行、只给 `≥ LoadPorts` 的不等式，违反 §2:124 的"子块不得自定义容量常数"，并使 §4 的 `N+1+RarP0Slots−1` 上界与 `test_staged_query.py` 无法钉出数值（最小合法值 3 ⇒ N+3）；因行为契约与回压闭合齐备、任取 ≥3 皆安全，不到 Blocker。同一缺陷的孪生站点是 RAW 的 `P0Slots`（§2:85，值为 18，可求值但同样无 §2 行）。」

### A7 — 判定: 确认(降级为 Major)（`VectorLsIqSize` 半项成立；`P0Slots=18` 半项不成立）

- 我的核对路径: `LSQv2_Block_Spec.md:195`（`ls_insts[]` 行）、`:196`（`VectorLsIqSize` = "*IQ-configured*"，"Home: IQ_Block_Spec.md §9"）、`:197`（`LsInstEntries` 公式 + "stall bound, never a capacity proof"）、`:215`、`:246`、`:261`、`:608`（§20 G-17 sweep）、`:663`；`LSQv2_VectorLSQ_SubBlock_Spec.md:79`（§2 record 行）、`:255`（§8 #3 "The `ls_insts[]` depth is NOT open any more"）、`:216,245`；IQ 侧 `IQ_Block_Spec.md:52`、`:1290`；并对 `docs/block_spec_cl/` 全目录 grep `VectorLsIq`/`LsInstEntries`。
- 原文事实: Block §2.2:196 把值推给 IQ §9，IQ:1290 反过来写 "This spec gives it **no numeric default of its own** — the number is a configuration fact of the IQ … **a configuration states it**"；集内没有任何文件给出该数值（含其余 14 个 `LSQv2_*`）。
- 算式: `LsInstEntries = ceil((VectorLsIqSize + NSQSize)/2)`，`NSQSize = MaxFlowNum = 16` ⇒ `= ceil((VectorLsIqSize + 16)/2)`，未知 `VectorLsIqSize` ⇒ 无数值；§7:608/§7:663 的 sweep 判据 `LsInstEntries == ceil((VectorLsIqSize + NSQSize)/2)` 是**同义反复**（用定义断言定义），永不可能失败，也无法给出深度 ⇒ 两档 §7 sweep 在该项上均不可求值。
- 反证尝试: (1) "外部块给值即合规" —— IQ §9 明文拒绝给默认值，故这不是"home 在别处"而是**双向推定后的空值**；(2) "有 admission gate 兜底 ⇒ 无害" —— 部分成立：§2.2:197 与 §2.6:261 声明该项 "HARD bound with an admission term … cannot corrupt"，all-or-nothing NACK，故任取深度都不产生正确性后果，只是 stall 频率未知 ⇒ 这正是把 Blocker 降为 Major 的理由；(3) `P0Slots` 半项**指控有误**：`P0Slots = MaxFlowNum + storeAddrPorts = 16+2 = 18` 完全可求值（RAW §2:85/§3.3:111 已代入 18 ≥ 11），其真实缺陷是"无 Block §2 行的局部容量常数"（同 A6），而非缺值。
- 结论与最终措辞建议: 「A7 降级为 Major 并拆分：`VectorLsIqSize` 在整个 `block_spec_cl` 集（含 IQ §9）确无任何取值处，Block §2.2:196 与 IQ:1290 互相推定，使 `LsInstEntries = ceil((VectorLsIqSize+NSQSize)/2)` 不可求值、§7:608/§7:663 的 sweep 判据退化为同义反复（须由 §2.2 给出两档数值或正式登记为配置义务）；`P0Slots` 一项应改述为"子块自定义容量常数、无 Block §2 行"（与 A6 同类），而非"缺值"。」

---

补充（供总报告裁决引用）：本复核读过的权威原文 `docs/superpowers/o3_execute/adr/0043-lsqv2-….md:197,235,342,360,362` 用于核验 §17 `g-2`、§20 G-46/G-27/G-55；未打开 `docs/reviews/` 下任何文件，未读 `status.md`/`session_log.md`/`plans`/`pymtl3`，未修改任何规范文件。
