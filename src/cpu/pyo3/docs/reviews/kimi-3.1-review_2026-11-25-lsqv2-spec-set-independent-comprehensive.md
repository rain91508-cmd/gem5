# LSQv2 规格集独立综合评审（2026-11-25）

> 一份报告，独立评审，不引用任何既有评审者的结论。

## 0. 范围、基线与独立性声明

| 项 | 内容 |
|---|---|
| 审查基线 | `3c6e7dfbaba2cdd7596a64bf8047c8357bfaca48`（`3c6e7dfbab`），WSL 路径 `/home/cp/gem5` |
| 审查对象 | `src/cpu/pyo3/docs/block_spec_cl/LSQv2*.md` 共 **15 份**，合计 **5293 行 / 约 3.0 MB** |
| 权威依据 | `docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`（410 行）+ 3 份 plan-set（663 / 374 / 458 行） |
| 独立性 | **未打开、未检索、未引用** `src/cpu/pyo3/docs/reviews/` 下任何既有评审报告；该目录仅用于确认报告存放位置与测试计划文件是否存在（只列目录名） |
| 执行方式 | 全部判断在主代理完成，**未使用子代理**；所有 git/shell/python 命令经 WSL 在 `/home/cp/gem5` 执行；文本编辑在 Windows 侧完成后由 WSL 复制落盘 |
| 方法 | 机械化全局普查（章节骨架、§ 引用、术语残留、链接、字符、CRLF、参数、TDD 落盘率）+ 主代理逐份精读关键章节（§0 不变量、§1 接口、§2 参数、§3 功能、§4 时序、§6 端到端流、§8 未决登记、ADR 0043 §1–§13/§20） |

因单行最长接近 7000 字符，先在 WSL 生成带「原始行号.分段号」的只读审查副本再精读，避免读取截断。所有引用均给出「文件:行号」。交付前另对报告内 77 个 `文件:行号` 引证、以及全部量化结论（行数/字节/链接/字符/引用数/测试落盘率/ADR 计数）做了脚本化回查，并据回查结果修正了 §2 字符清单、M7 的计数与举例行号。

---

## 1. 结论摘要

**机制内核是严谨、自洽且硬件可表达的**，并且已经过大量裁决修补（下文 §4 列出 6 类已闭合的正确性洞）。cflow 合并、free-list PSQ + 单一属主 credit、VSQ-id 序空间、RAW nuke + refetch、post-commit per-uop drain 等主干设计没有发现结构性错误，且刻意避免了队列级 FSM。

**但不能判定为「已验证的功能正确」**，理由不是找到了一个确定性功能 bug，而是：

1. **规格集自身的核心不变量 I8（red tests first）未满足**：279 个被 §6/§7 点名的 `test_*.py` 中，主测试树仅有 **2 个**存在（全仓 3 个）；而 §0 I8 要求「被点名路径集合 ⊆ 磁盘测试集合」，规格自己也承认「existence on disk is a separate, **currently unmet fact**」。没有任何可执行验证基础，正确性只能作为设计论证成立。
2. **一条关键正确性论证被外包到规格集之外**：PSQ §3.5 把 store 的本地可见性、barrier/release/CBO 排序证明移到 **L1D Sbuffer absorb-completion（ADR 0045）**，而 Block §0 I10 / §1 声明 LSQ 内无 Sbuffer、三条内存接口 TB-served，TB §4 的响应器也没有该行为的模型或断言。
3. **仍有若干跨文件传播/登记缺陷未收敛**（M3、M4、M6、M7），且「ZERO OPEN FLAGS」不成立。

四个维度的判断：

| 维度 | 判断 | 主要依据 |
|---|---|---|
| 一致性 | **有缺陷** | NSQSize 三种写法、§9.2 跨文件矛盾、age_matrix 双表示、ADR 编号 0044/0058 错引、状态行与正文相反 |
| 清晰性 | **较弱** | 约 28.6% 的正文行是裁决/变更史，多层删除线与反转；Block §8 157 行含 9 张裁决映射表 |
| 自包含性 | **不足** | 现行规范需串 ADR 0043 §20（82+ bullets）、ADR 0045/0058、U-/Q-/C-/SQ-Q- 裁决；137 处 § 引用为无路径裸引用 |
| 逻辑自洽 | **主干自洽** | 6 类正确性洞已由裁决闭合；残留为传播卫生与参数/深度规则，不是机制矛盾 |

发现计数：**B（阻断）2 / M（重大）7 / m（轻微）3**。客观 gate 全部 PASS（§2）。

---

## 2. 客观 gate（PASS）

| 检查 | 结果 |
|---|---|
| 15 份规格 CRLF / CR / BOM | **15/15 = 0 / 0 / 0** |
| 本地 Markdown 链接 | **97 个目标，0 死链** |
| 非汉字字符注入 | 44 种非 CJK 非 ASCII 字符，全部为合法排版/数学符号（`§ — → ≤ ∧ − ≥ ¬ ⇒ · ∨ × … ′ ≠ ∈ ∩ ≡ ↔ ⇔ ⟺ ∅ ⌊⌋⌈⌉ “” ⇐ ± Σ ⟹ ↦ ⊕ ∀ ≫ ₀ ² β ’ ≈` 等）；**无西里尔/格鲁吉亚/泰文、无零宽、无 U+2011** |
| 骨架合规 | 15/15 子块规格均带 §0–§8；Block 为 Variant B（§0–§9.1） |
| 参数单一属主 | Block §2 为常量单一来源，`PSQCredits` 由 PSQ 独占、parent 组合读（ADR 0043 §12 R2） |
| 队列级 FSM | 无；唯一 FSM 是 parent 的 `state_recovery[tid] ∈ {None, recovering}`（§20 G-42 已删多步相位） |
| 确定性 | `det=1`（I6），无 `id()` 调度依赖 |

这些 PASS 说明**文档卫生基线是好的**；本次发现的问题集中在「语义传播」而非排版或链接。

---

## 3. 发现明细

### B1 — I8（red tests first）不变量未满足，且状态登记自相矛盾

**证据**

- Block §0 I8（`:94`）规定：*the named-path set is a subset of the on-disk test set*，并自承 *existence on disk is a separate, **currently unmet fact**（see STATUS）*；plan-set spec-set §2 骨架要求 §6 的 red tests *must exist BEFORE code*。
- 主代理普查：15 份规格共点名 **279 个**不同的 `test_*.py`；`src/cpu/pyo3/pymtl3/o3-block-tests/` 下 .py 基名 165 个，**仅 2 个命中**（`test_w0_frozen_ports.py`、`test_wrow_census.py`）；按全仓（含 `sa-*-pymtl3` 副本）统计命中 3 个（多一个 `test_extension.py`），缺失 276 个。`o3-block-tests/LSQv2/` 目录只有 9 个文件，其中测试仅上述 2 个。
- `docs/block_testplan/` 实际只有 5 份（BAC/BPredUnit/FTQ/Fetch/MMU），**没有一份 LSQv2 测试计划**；Block:518 自述 *0 of the 15 exist*，并说明 ADR §17 将其裁定为 DEFERRED。
- Block:663 自述规格集有 **296 条测试义务行 / 279 个不同测试名**，并声明「no row is downgraded to draft」。
- 状态互相矛盾：Block:34 横幅 **I8 PENDING (F-56)**；Block §8:772 却写 **Status: 0 live items in this register**；RAW §8:28 又写 *Set-wide open items (Block §0 I8 PENDING; Block §7 g-21 — test file still owed) remain tracked at their own sites*。VSQ §8:105、Block §8:829 均承认 `test_frontier_monotone.py` 的 **test obligation** 仍未落盘（proof 已由 U-019 discharge，测试文件仍欠）。
- Parent §8:357 **Status: 1 OPEN item**（ADR 0058 Gate-2 seam，W33 `replay_notify` 的 IQ 侧 callee mirror 未落地，*Until it lands, W33's payload is a landing decision, not a cross-checked seam*）。

**影响**：规格集宣称的 TDD 验收链形同虚设；任何「功能正确」结论都无法被证伪，§7 的 Gate/cutover 断言也失去执行基础。**「ZERO OPEN FLAGS」不成立**。

**建议**：把 I8 的状态统一为 PENDING 并给出 owner + 阻塞批次；按 §6 的 M-8 义务 id 生成测试文件清单，至少先落盘覆盖 §4 六类正确性洞的最小红测集（credit 守恒、AMO 空窗口、pre-STA vacuity、placeholder 两触发、zero-participation、redirect alias），再谈 cutover。

---

### B2 — store 可见性/屏障排序的证明依赖规格集外的 L1D Sbuffer，接口契约与验证环境都不提供它

**证据**

- Block:22 / §0 I10（`:96`）/ §1 out-of-scope / Parent:320：**No Sbuffer in the LSQ**，*drain is direct PA, TB-served*；Block:120 明确把 Sbuffer 列为 **PL2 future work**。
- PSQ §3.5:278（**[ADR 0045 amendment — the gate's proof moved to the Sbuffer]**）：*Under absorb-completion a beat's response arrives at Sbuffer absorb, so `resp_frontier`-past-older no longer proves "older stores reached PL2"*；正确性改由 (i) barrier 标志使 Sbuffer entry **ORDERED**、只在其为最老 live entry 时排出，(ii) CBO 目标行字节先排出，(iii) NC/IO one-shot 等 L1D 侧机制保证。
- PSQ §3.5:285（**Local visibility at accept**）：store 命中时 *L1D Sbuffer absorbs the write at accept and the freshest-view overlay returns it to the younger load*，未命中时由 L1D relay overlay。PSQ:388 再次声明 *the Sbuffer is the L1D-owned write-merge buffer, ADR 0045*。
- 仓库中确有 `0045-sbuffer-l1d-write-merge-buffer.md`，即该依赖是真实的外部块。
- 但 **TB §4「Responder Obligations」（`:155–:178`）** 只断言 memoryType 可观测、probe-fires-regardless、epoch/tlb_hint 回显、各类计数、cflow beat 形状、CBO maintenance action、脚本化响应控制面、六个 frontier 采样器；§4 #9 明确 *The responders above only ever **succeed***。**没有任何 Sbuffer 吸收、ORDERED 排出、freshest-view overlay 的模型或断言**。

**影响**：store→younger-load 的本地可见性、release/barrier 与 CBO 的排序正确性，依赖一个既不在 LSQ 规格集内、也不在当前 TB 验证环境中的机制；这部分「功能正确」无法由规格集自证或测试。同时 Block §1 的「TB-served memory interfaces」与 PSQ §3.5 的 L1D Sbuffer 语义存在范围张力。

**建议**：二选一并在规格中写死——(a) 把 `absorb_completion` / `ORDERED` / freshest-view overlay 作为明确的 D-Cache 接口契约字段，并在 TB §4 增加可断言的响应器行为；或 (b) 让 LSQ 只负责按 VSQ 序发射，把排序完全交由下游，删除 PSQ §3.5 中以 Sbuffer 为前提的证明段落。当前「证明在别处」的形态不可接受。

---

### M1 — 变更史与裁决传播内嵌在规范性正文，清晰性与可维护性受损

**证据**：含 `SUPERSEDED / STRUCK / DELETED / DISSOLVED / RETIRED / amendment / RULED 20xx / ~~删除线~~` 的行合计 **1515 / 5293 ≈ 28.6%**，删除线行 **537**。分布：Block 259/966（27%）、MB 125/302（**41%**）、Parent 149/387（38%）、VSQ 143/394（36%）、PSQ 167/514（32%）、LoadUnit 120/354（34%）。Block §8 有 **157 行 / 9 张表**，`:776` 自称 (1)(6) 是 HISTORY、(2)–(5)(7)–(9) 是 *NORMATIVE POINTERS, not second homes*。

多层反转示例：Block:606 `uop_drained` 先裁 scalar form、再 `STRUCK (2026-11-08 W4-PF08)` 改回 vec form；Block:807 R5 作用域两次反转；`is_frag1` 的 M5（line index）→ G-31（store 侧恒 0）→ load 侧保留 fragment-splice；Block:85 的 C-E05 又被 Q-41 作废。连 ADR 0043 §5 自身都写着 *text below is preserved as history and is no longer normative*。

**影响**：实现者必须在同一段里分辨「现行规范」与「被作废的历史」，且要跨 ADR 0043 §20（82+ G bullets）、§14 G-1…G-13、§15 R1–R5、§16/§17 g-*、ADR 0045/0058、以及 U-/Q-/C-/SQ-Q-/W2-F- 等裁决编号才能确定行为。这与 plan-set spec-set §2 的骨架约定（作废处只留一行 supersession note）相悖。

**建议**：把 §8 的裁决映射表与所有 dated amendment 迁到独立 `ruling-log.md`；规范性正文只保留现行规则 + 一行 supersession note。

---

### M2 — §9.2 系统性悬空且与 Variant B 声明直接矛盾；裸 § 引用削弱自包含性

**证据**

- **14/15 份子块规格**开头都写 *Variant: LSQv2 variant declared at Block §0 …; this file's §0/§§ structure and **§9.2** follow that declaration*（LQSupport:19、Parent:15、RAR:18、RAW:18、LRQ:22、LoadUnit:18、MB:19、PSQ:19、StoreSetCL:19、StoreUnit:19、TB:16、VectorLSQ:19、VLQ:16、VSQ:19）。
- 但 **整套规格没有任何 `§9.2` 标题**：Block 只到 §9.1，子块只到 §8。更关键的是 Block:36 **Variant B 声明 (c)** 明确写 *no sub-block carries a template §9.2 Assumed Decisions section — assumed decisions are recorded in ADR 0043 and CONTEXT.md, not in per-file §9.2 sections*。
- 章节引用普查：19077 处 § 引用中，**137 处**在本集合 + ADR 0043 范围内找不到对应标题；其中 `XS §4.3.1 / §7.2 / §7.3 / §7.4 / §7.6 / §9.5 / §10.2 / §10.4`、`Q-6 §8.1/§8.2`、`plan §0.2.3`、`response_2026-10-06-… §5b`、`DTLBProbeCL §1.6`、`§302`、`§110` 等均为**无路径、无链接的裸文本引用**；另有 1127 处引用号只在其他文件出现（跨文件跳转）。97 个 Markdown 链接虽然全部有效，但覆盖不了这类裸引用。

**影响**：模板合规声明空转；自包含性不足——实现者无法从规格集内部解析这些章节。`§302`、`§110` 疑似编号/排版错误，需人工确认。

**建议**：删除 14 处 §9.2 措辞；为每个外部引用补可解析链接或「外部文档 + 版本 + 章节」三元组；把 `§302`/`§110` 类异常编号纳入引用 gate。

---

### M3 — `NSQSize` 的公式与状态在文件间未收敛

**证据**

- Block §2.2:215 / :241：**`NSQSize = VSQSize = 8·MaxFlowNum`**，并注明 `VSQSize` 是 **TOTAL array size**（静态分区，`:206/:210`），推导为 `NumEnabledThreads × (VSQSize / NumEnabledThreads)`。
- Parent §8:361 / :385：**`NSQSize = MaxThreads × VSQSize`** = 128 parity / 32 minimal。若 `VSQSize` 已是 TOTAL，该式重复乘线程数。
- Block §2.6:296、§7:744、§8:818 仍写 *~~`NSQSize = MaxFlowNum`~~ STRUCK as the all-store depth (ADR 0058; **re-derived parameter owed**)* / *re-derived all-store parameter*，与 §2.2 已给出推导值不一致。

在 `MaxThreads = 1` 的 parity 配置下两者数值相同（128/32），差异被掩盖；但规格自称 *the SQ rules are the multi-thread form, parameterized at 1 for parity*（Block:166），多线程配置下会给出不同深度。

**建议**：统一为 `NSQSize = VSQSize`（TOTAL 语义），修正 Parent §8 两处，并把 §2.6/§7/§8 的「owed / re-derived」措辞同步为已定值。

---

### M4 — 状态登记传播卫生：状态行与正文相反，「0 live items」不成立

**证据**

- LoadUnit §8:347 **Status: 1 FLAGGED item (`[g-nack-gap]` :334, NOT resolved, UNLANDED)**；但同节 `:349` 正文已写 *RULED by ADR §20 G-61 (2026-10-18). TOMBSTONED*，且行号从 `:334` 漂移到 `:349`。
- Parent §8:357 **Status: 1 OPEN item**（W33 IQ seam，见 B1）。
- Block §8:772 **0 live items** vs Block:34 **I8 PENDING** vs RAW §8:28 *set-wide open items … remain tracked*。
- Parent W9（`:83`）自承：*no tooling covers Block↔sub-block prose overlap (Gate 2 covers W-rows only)* —— 这正是此类缺陷反复出现的结构性原因。
- 另有 §8 标题与 Status 行措辞冗余（MB:50/51、VectorLSQ:93、VSQ:105）。

**影响**：读者按 Status 行判断会误判未决项；按正文判断又会遇到与 Status 冲突。这类缺陷不改变机制，但直接损害「一致性/清晰性」。

**建议**：每条裁决携带「必须出现的文件清单 + 状态行 + 行号」三元组，由脚本做跨文件 gate；Status 行由脚本从同一数据源生成，禁止手写。

---

### M5 — 年龄机制存在三种表述，`age_matrix` 是否是硬件结构不清楚

**证据**

- Block §0:73 定义唯一比较律：`is_before(a,b) ⇔ MSB((a − b) mod 2^m) == 1`，`m = VSQIdW = n + 2`，并声明这是 *the set's ONLY definition*（240 处使用）；I17（`:103`）说 *every ordering gate is … sign-of-subtraction … **the same space as the age matrix***。
- 同时 Block §0:48、PSQ §3.3:229、PSQ §0:11、LQSupport:133、VSQ §3.4:229/231 保留 **pre-computed age matrix over VSQ ids**（VSQ 拥有并导出 `age_matrix(a,b)`，PSQ 转发 youngest-match 消费它）。
- Parent §1.2a:54 把 `age_matrix(a, b)` 登记为 *PSQ (forward_query youngest-match, §3.3; **frontier arithmetic, §3.8**)* 的组合读线；但 frontier arithmetic 在 Block §0/LRQ §3.2/VSQ §3.4 都是减法比较，不读矩阵。Parent:149 又说 parent 不持有该矩阵。
- Block:173 反向表述：*XiangShan's age matrix used `RollbackGroupSize = 8`; v2 carries no such constant — the **single-pass oldest-wins scan replaces it***（与 §0:48「uses a pre-computed age matrix」张力）。

**影响**：同一年龄规则有「减法比较 / 预计算矩阵 / 单遍扫描」三种说法，且 Parent 为此登记了一条可能不需要的 mesh 读线。若 `age_matrix` 真被综合为 `VSQSize²`（128² = 16384）关系表并在 enqueue 时更新整行，是显著的面积与功耗开销；若它只是 CL 软件模型的缓存，则规格没有明说。

**建议**：统一为减法器 + O(N) 比较器树；若矩阵仅用于 Python CL 模型，显式标注「非硬件结构」并删除 Parent:54 的 frontier-arithmetic 读线登记。

---

### M6 — 非 2 幂队列深度与「低 n 位即槽索引」不自洽

**证据**

- parity 深度：**VLQ 120 / LRQ 120 / RAR 96 / RAW 56** 均非 2 幂；VSQ 128、PSQ 64 是 2 幂。
- Block §2:148 `LQIdxW = IdxW(VLQSize / NumEnabledThreads)` 定义为 *the VLQ slot index — the low … bits of the load-side key*；VLQ §3.3:105 同：*an entry's slot is its position's low `IdxW(VLQSize)` bits*。
- 但 VLQ §2:81 写 *the physical slot is `ptr mod (VLQSize / NumEnabledThreads)`, wrap legal*，§3.1 #2（`:94`）写 *Physical wrap is legal and handled by extended arithmetic on monotone counters*。`mod 120` 与「低 7 位」（0..127）**不等价**，会产出 120..127 的非法槽。
- Block:150 只为 `SQIdxW` 注明 *the per-thread depth is a power of two at the stated tiers (128), so the modulo lines up*；load 侧无对应条款。§2.6:300 只断言「总数被 `NumEnabledThreads` 整除」，未覆盖 2 幂性。
- 规格自身已在别处察觉同类问题却未推广：VLQ §0:31 与 §8:216 明确写 *at VLQSize=120, `2^(m−1)=256 ≠ 240`*、*the `2·VLQSize` form holds only when VLQSize is a power of 2*（针对 **safe distance**），且 §0:31 同时写 *physical slot wrap is legal and handled by extended arithmetic (`ptr mod VLQSize`)*；这与 §3.3:105 的「低 `IdxW` 位即槽」并存。即规格已承认年龄空间的非 2 幂后果，却未把该认识推广到槽索引规则与 config-sweep 断言。
- LQSupport FreeList（`:135`）用 `state_fl_tail mod size` 显式取模，说明作者知道需要 mod；但规范正文没把这条规则推广到所有队列，也没给出可综合的 wrap 形式。

**影响**：VLQ/LRQ/RAR/RAW 的指针 wrap、槽索引与 `is_after(lq_idx, ld_wb_ptr)` 年龄比较存在实现歧义；硬件上 `mod 120/96/56` 需要比较-减法或除法器，不能像 2 幂那样用掩码。

**建议**：把这些深度改为 2 幂（120→128、96→128 或 64、56→64），或在 §2.6 增加「指针为扩展计数器、槽索引恒为 `ptr mod depth`、所有比较只在扩展空间进行」的可综合规则并纳入 config-sweep 断言。

---

### M7 — 权威链 ADR 编号错误：ADR 0043 把 ORB 删除误标为 0044（41 行 / 46 处）

**证据**

- 仓库 ADR 文件名：`0044-adopt-lsqv2-31-dcache-request-census.md`、`0045-sbuffer-l1d-write-merge-buffer.md`、`0058-lsqv2-orb-elimination-by-nsq-replay.md`。
- **ADR 0043 正文中 `ADR 0044` 出现在 41 行、共 46 处**，`ADR 0058` 出现 **0 次**；这些 0044 引用用于标注 2026-11-01 的 ORB 数组删除 / NSQ replay / data half 重新投递（实际行号如 `:29`、`:33`、`:41`、`:55`、`:61`、`:63`、`:68`、`:85`、`:89`、`:99`、`:115`、`:120`、`:122`、`:135`、`:137`，其余 26 行落在 `:141`–`:391` 之间）。15 份规格则统一引用 **ADR 0058**：全集合计 `ADR 0058` **240 处**、`ADR 0044` **0 处**（如 Block:66/155/483、PSQ §3.6 标题 `[DELETED — ADR 0058]`、Parent §8:357）。

**影响**：最高权威文档把读者指向一份讲 D-Cache 请求普查的 ADR，而不是真正裁断 ORB 删除的 ADR 0058；权威链可追溯性受损。

**建议**：在 ADR 0043 中把这 41 行 / 46 处统一改为 `ADR 0058`，并在 Status 行加一行 supersession note；用脚本对所有 ADR 编号引用做「编号 ↔ 文件标题」一致性检查。

---

### m1 — 接口冗余字段
Parent §1.2b:107（W27 `alloc_tlb_txn(tid, vsq_id, is_frag1)`）自注：*The tid argument is retained on the form exactly as spelled … and is **redundant**: the store TLB transaction table is one global table … so the returned slot id alone names the transaction and tid keys nothing*。建议在接口契约中标注「冻结兼容保留、不参与功能」，避免实现者误建 per-tid 表。

### m2 — 术语多义
`boundary_pos`（VectorLSQ 出现 21 次、TB/VSQ 亦见）、`xlate_epoch`（PSQ 11 / StoreUnit 7 / VSQ 10）在不同上下文含义不同；`sq_phys_idx` / `vsq_id` / `sq_idx` 是同一键空间的别名，需靠 Block §0:55 的单一 home 才能解析。建议在 §0 增加术语消歧表并给每个符号一个 home。

### m3 — 参数缺口（违反 I2「single source of every constant」）
PSQ §3.5:263/:289 把 outstanding 上限交给 *the outstanding-beat table (the tag pool)*，但 §2.2 参数表没有该表的深度参数；`ResponseBufferDepth ≥ 1` 只在 §2.6:308 以不等式出现。建议把 tag pool 深度列入 §2.2 并给出按 D-Cache 延迟推导的公式。

---

## 4. 架构功能正确性评估

### 4.1 已闭合、且设计上正确的机制（均有规格内证明或裁决）

| 机制 | 闭合的正确性洞 | 证据 |
|---|---|---|
| cflow 合并（同一 64 B line 内 active bytes 合并；bank 冲突再拆） | 避免 per-flow PSQ 槽爆炸；`psLsElem ≤ nsLsElem` 由构造保证，over-reservation 在 STA 释放 | ADR 0043 §1/:25–:27；Block §0:41、§2.6:302 |
| free-list PSQ + 单一属主 `PSQCredits` | 消除双计数器；dispatch-bundle 用 program-order running `avail`，修掉 bundle 超支（规格自述曾出现 `free_credits = −2`） | Block §2.2:213、§2.6:289/:303；Parent W1f |
| `sq_snap` 取于本指令自身 SQ/LQ 预留之前 | 打断 AMO-DRAIN 的「drain ⇐ RMW ⇐ load-completion ⇐ drain」自等待；forward window 由构造排除自身，空窗口是**证明**而非断言 | Block §0:56、§6.3:612–:616 |
| `sta_done` 作为两个 retire-gate fact 的合取项 | 修 pre-STA vacuity：未 STA 的 store 有 0 个 cflow，全称量词会 vacuously TRUE，使年轻 load 读到陈旧值（M1） | Block §0:53/:54；PSQ §3.4:252–:256 |
| FREE/DEALLOC 两触发（`uop_drained` + RETIRE edge for zero-cflow placeholder） | 修 liveness：128 个 FENCE 会永久楔住 dispatch（M3） | Block §8:901；PSQ §3.5:291 |
| RAW nuke = squash + refetch（新动态实例）+ R1-amended store-side retire hold | 消除 load 端 visibility park；未 PSQ-resident / replay-limbo 的 store 由程序序持住 ROB head | ADR 0043 §13:141–:143；Block §0:65、§6.1:592、§6.4:631 |

此外，I19 的 ring-distance bound + liveness gate 防止 VSQ id 复用后的陈旧引用别名（Block §0:107、VSQ §3.3b），zero-participation uop 的 vacuous completion 防止 entry 泄漏（Block §8:796），TLBI 采用 stale-on-entry + epoch 而非 squash-on-TLBI（ADR 0043 §11:127）。**这些都是硬件可表达的**（计数器、位图、链接表、frontier 指针、CAM），且不依赖队列级 FSM。

### 4.2 仍需在架构层面确认的风险

1. **验证基础为零**（B1）：以上全部是纸面论证，没有红测可以证伪。
2. **可见性/排序证明外包**（B2）：依赖 L1D Sbuffer，规格集与 TB 都不提供。
3. **post-commit per-uop drain 与 RVV 精确异常语义的张力**：ADR 0043 §8:83 以 Spike `VI_ST_*` 为依据（*write each element immediately, set vstart before each access, and never roll back*），但 2026-11-14 Q-17 commit rule 把 R2 drain-then-trap **STRUCK**，改为 *a faulting store never commits, so no bytes of IT land*（`:85/:86`）；而 Block §0:76 与 ADR §17 g-13 的 `vstart = chunk_idx·(VLEN/SEW) + elem` 允许 vstart 落在 **uop 内部**。两者对「faulting uop 内 vstart 之前的元素是否已写入内存」给出不同答案。规格用 fault-edge grant（U-001(b)）让低于 faulting uop 的兄弟 uop 落地，等于**按 uop 粒度全或无**，与 Spike 的元素级 vstart 语义不完全一致。对普通内存重写幂等可能掩盖差异，但精确异常/外部可观察性需要架构师明确并用 Spike 差分测试确认（该测试目前不存在）。此项**不作为已确认缺陷**，列为待裁决风险。

---

## 5. 硬件可实现性与成本评估

### 5.1 成本热点（VLEN=128 parity）

| 结构 | 规模 / 并行度 | 成本特征 |
|---|---|---|
| PSQ 转发（§3.3） | 64 entries，全关联 `{line PA, 64-bit byte-present bitmap}` | 单 pass 三分类（supplier / blocker / type-blocked）+ youngest 选择 + `B ⊆ bitmap` 覆盖判定 + byte-rotation 数据组装；s2 发出、s3 消费，**约 2 周期关键路径**，是全套最重组合逻辑 |
| RAW / RAR / StoreSet CAM | RAW 56 × 24-bit partial-PA + mask CAM；RAR 96 × 16-bit hashed CAM；`storeList[128]` CAM | 4 组 CAM 并存，键宽/哈希策略各不相同 |
| 6 个 VSQ-id frontier | `st_addr_ready / drain / visibility / retire_ready / data_ready / resp_frontier`，每周期由 parent 发布 | 每个 fold 带 `sta_done` 合取、barrier clause、settled escape、liveness gate；配合 LRQ **9 个 cause**（C_FF/C_TM/C_MA/C_ST/C_SMF/C_SO/C_RAR/C_RAW/C_DM）逐周期轮询 → 控制面组合深度大 |
| 跨模块连线 | Parent §1.2b **58 条 W-row**（W1a–W46 + 变体） | 大量 1-call/cycle 的窄事件边（W36/W37/W38/W39/W40/W43/W44/W45/W46），布线与控制耦合紧 |
| FreeList 分配 | `alloc_width = MaxFlowNum`（16 / 32 / 64）全宽原子分配 | 与 `FlowIssueRate = 1`（每周期每流水线 1 cflow）并存；在 VLEN=512 档是 64 端口优先分配器，面积/时序瓶颈 |
| NSQ | `NSQSize = 128`，保存完整 Instruction 对象用于 replay | 含 `idx_operand[VLEN]` / `vma_mask[VLEN]` / `old_vd[VLEN]` 级载荷，宽记录 × 128 |
| 年龄矩阵 | 若按 `VSQSize²` 预计算 = 16384 关系 | 与 §0 的减法比较器冗余（M5） |

### 5.2 可实现性判断

**正面**：无队列级 FSM；所有状态为数组/计数器/位图/链接表/指针；credit 守恒有单一属主；排出是「按 VSQ 序的单游标」而非复杂调度；cflow beat 是 `VLENB`-wide + bank_map 的规整数据通路。这些都利于 RTL 化与形式化断言。

**风险**：(a) PSQ 转发的全关联 64×64-bit 比较 + 优先级选择 + 数据旋转放进 2 个周期，频率收敛困难；(b) 6 个 frontier 的 fold 与 9 个 cause 的逐周期轮询构成深组合逻辑，且多个 fold 事实同一组 per-entry 状态，存在重复计算；(c) 58 条 W-row 中大量事件边使跨模块时序闭合复杂；(d) 非 2 幂深度（M6）与 `alloc_width = MaxFlowNum` 带来不必要的算术/分配器成本。

---

## 6. 改进建议（按优先级）

### P0 — 正确性/验证闭环（必须先做）
1. **补齐最小红测集**（B1）：credit 守恒、`sq_snap` AMO 空窗口、`sta_done` pre-STA、placeholder 两触发、zero-participation、redirect alias、`test_frontier_monotone.py`。把 I8 状态统一为 PENDING 并给 owner/批次。
2. **解决 L1D Sbuffer 依赖**（B2）：在接口契约与 TB §4 中显式落地 `absorb_completion` / `ORDERED` / freshest-view overlay 的可断言行为，或把排序完全下移、删除 PSQ §3.5 中悬空的证明段落。
3. **裁决 post-commit drain vs 元素级 vstart**（§4.2 风险 3）：给出明确的精确异常语义并加 Spike 差分测试。

### P1 — 硬件成本与时序
4. **统一年龄比较为减法器**（M5）：删除 `age_matrix` 或标注「仅 CL 软件缓存、非硬件结构」；youngest-match 用 O(N) 比较器树；移除 Parent:54 的 frontier-arithmetic mesh 登记。省 `O(VSQSize²)` 存储与 enqueue 时的整行更新。
5. **转发 CAM 分级**（§5.1）：按 line PA 低位做 set 索引（复用 LQSupport 16/24-bit hash 思路），把 64 项全关联缩到每 set 4–8 ways；bitmap 比较只在 hash 命中后做。line-granular 的保守假阳性不变，关键路径显著缩短。
6. **6 个 frontier 合并为一次扫描**：六者共享同一组 per-entry facts（`sta_done / addrValid / dataValid / drained / resp_pending / barrier_processed`）；只做一次事实向量扫描再派生 6 个 prefix pointer，并把「哪些 fold 必须同周期、哪些可寄存一拍」制度化（规格已有 *a same-cycle fact change is one cycle ahead of the pointer* 的表述可利用）。
7. **取消 `alloc_width = MaxFlowNum` 全宽原子分配**：明确「每周期最多分配 k 个槽」的上界（按 `write_addr` 端口数/STA lane 数），把 FreeList 降为 k-wide 并分拍 STA 写；同时补 I15 `nsLsElem` 与 `FlowIssueRate = 1` 的一致性条款（M6 相关张力）。
8. **深度 2 幂化或显式 wrap**（M6）：VLQ/LRQ 120→128、RAR 96→128/64、RAW 56→64；额外 SRAM 位远小于省下的模运算与控制歧义。
9. **缩减 NSQ holder 宽度**：只保存 replay 必需的最小状态（`tid/vsq_id/rob_idx/uop_idx`、uop shape 索引、PA/epoch 引用、mask/old_vd 的 MB/IQ 引用），数据与操作数由 IQ/ReadOperand 重新投递（ADR 0058 已规定 data half 重新投递）。

### P1 — 性能（吞吐）
10. **提高 cflow 生成/发射并行度**：`FlowIssueRate = 1` 是当前明确上限；对 unit-stride 向量，可按奇偶 bank 交错做 2 cflow/cycle，把 worst-case（bank 冲突拆到 `MaxFlowNum`）的 STA/drain 拍数减半，复用已有 `DcacheWritePorts > 1` 通道。
11. **tag pool 深度参数化并按 D-Cache 延迟配置**（m3）：当前 outstanding 由未列入 §2.2 的 tag pool 限制，慢响应时易 head-of-line 阻塞；把该深度与 `PSQSize/LRQSize` 解耦、按延迟推导。
12. **FreeList `free_width` 可调**（§20 G-14 现为 4）：与 `LoadPorts = 3` 对齐或做成参数，缩短 squash 后恢复拍数（LRQ 一次最多返回 `LRQSize` 项）。
13. **StoreSet 性能窗基准**：strict mode 是纯性能（ADR 0043 §9），规格已承认 lrsc 上零净效应；建议给出 Q-8 ±10% 性能窗与可复现 A/B 脚本，避免「证明已 discharge、测试仍缺」的 g-21 同型问题。

### P2 — 文档与流程
14. **per-ruling checklist**：本次抓到的 M2/M3/M4/M6 全是同一形态——按文件分波修订无法保证跨文件传播。每条裁决自带「必须出现的文件清单 + 状态行 + 行号」，由脚本做 gate；Status 行由数据生成，禁止手写。
15. **规范性正文与裁决史分离**（M1）：§8 的 9 张表、所有 dated amendment / 删除线迁到 `ruling-log.md`，正文只留现行规则 + 一行 supersession note。
16. **修 ADR 编号与引用 gate**（M2/M7）：ADR 0043 的 41 行 / 46 处 0044→0058；删除 14 处 §9.2；裸 § 引用补可解析链接；新增「ADR 编号 ↔ 文件标题」「§ 引用 ↔ 目标标题」两项 CI 检查。

---

## 7. 覆盖矩阵（15/15 份均审查）

| 文件 | 行数 | 重点核对 | 主要发现 |
|---|---|---|---|
| `LSQv2_Block_Spec.md` | 966 | §0 不变量 / §2 参数 / §3.6 frontier / §6 流 / §7 gate / §8 登记 | M1 M2 M3 M4 M5 M6 B1 B2 |
| `LSQv2_LSQParentCL_SubBlock_Spec.md` | 387 | §1.2a mesh / §1.2b 58 W-row / §3.2 squash / §8 | M1 M3 M4 M5 m1 m3 B1 |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | 514 | §3.3 转发 / §3.4 retire / §3.5 drain / §8 | M1 M5 B2 §5.1 |
| `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | 394 | §1.1/1.2 接口 / §3.2 retire walk / §3.3b ring bound / §3.4 exports | M1 M5 M6 |
| `LSQv2_LoadQueueReplay_SubBlock_Spec.md` | 326 | §3.2 9-cause wake / §3.2a visibility / §3.3 selection | §5.1 M1 |
| `LSQv2_LoadQueueRAW_SubBlock_Spec.md` | 248 | §3.1 注册 / §3.2 释放 / §3.3 3-stage / §8 | M2 M4 §5.1 |
| `LSQv2_LoadQueueRAR_SubBlock_Spec.md` | 219 | §3.4 violation / §3.5 full / §8 | M2 |
| `LSQv2_LoadUnit_SubBlock_Spec.md` | 354 | §1.0 stage / §3.4 决策表 / §8 NACK gap | M1 M4 m2 |
| `LSQv2_StoreUnit_SubBlock_Spec.md` | 373 | §3.1a Vector-STA / §3.4 SC / §3.6 跨行 / §8 | M1 m2 |
| `LSQv2_MergeBuffer_SubBlock_Spec.md` | 302 | §3.2 完成信号 / §3.4 first-fault / §8 | M1 |
| `LSQv2_VectorLSQ_SubBlock_Spec.md` | 280 | §2 flow count / §3.4 寻址 / §8 | M1 m2 |
| `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` | 228 | §2 状态 / §3.1 分配 / §3.3 dequeue | M6 |
| `LSQv2_StoreSetCL_SubBlock_Spec.md` | 277 | §3.5 strict / §8 | §6 建议 13 |
| `LSQv2_LQSupport_SubBlock_Spec.md` | 196 | §1.1 FreeList / §3.1/3.2 hash / §3.5 两相分配 / §8 | M2 M5 M6 |
| `LSQv2_TestbenchInjection_Spec.md` | 229 | §3 vector uop stub / §4 responder obligations / §8 | B2 m3 |

权威依据：`0043-lsqv2-…md`（§1–§13、§20）、3 份 plan-set（骨架与裁决背景）。

---

## 8. 修复优先级与验收建议

1. **P0**：B1（红测 + I8 状态统一）、B2（Sbuffer 契约/验证闭环）、§4.2 风险 3（精确异常语义裁决）。未完成前不应进入 cutover / Gate。
2. **P1**：M7（ADR 编号）、M2（§9.2 与裸引用）、M3（NSQSize）、M4（状态行）、M6（深度 wrap）、M5（年龄机制统一）。这些是纯文档/参数修正，成本最低、收益最大。
3. **P2**：M1（历史分离）与 §6 的硬件/性能建议；M1 应与「per-ruling checklist」一起做，否则下一次修订会再次产生传播缺陷。

**建议的验收 gate**（可脚本化）：CRLF=0 / 链接=0 死链 / 字符集合法 / ADR 编号 ↔ 标题一致 / § 引用 ↔ 目标标题 / 所有规格 Status 行与正文一致 / 参数符号在 §2 有唯一 home / **I8：被点名测试文件 ⊆ 磁盘文件集合且反向无孤儿**。

---

## 9. 局限

- 未运行任何仿真或测试（磁盘上也没有可运行的 LSQv2 红测，见 B1）；本报告是**规格与设计论证层面**的独立评审，不对已实现代码的行为下结论。
- 未读取任何既有评审报告（用户要求独立）；`docs/reviews/` 仅用于确认目录与测试计划存在性，未打开内容。
- ADR 0044/0045/0058 仅核对其文件名/标题与规格中的引用，未通读全文；B2 的判断基于「规格集 + TB §4 未给出该依赖的可断言形式」，若 ADR 0045 已在别处把 Sbuffer 行为纳入 LSQ 接口契约，则该项可降级——但这恰恰需要规格集补上引用。
- §4.2 风险 3 是**待架构师确认的语义张力**，不是已确认的功能缺陷。
- 所有行号基于基线 `3c6e7dfbab` 的原始 `.md` 文件；审查副本位于 `.workbuddy/tmp/lsqv2_independent_2026-11-25/`（只读中间产物）。
