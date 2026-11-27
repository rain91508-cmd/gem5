# LSQv2 规格集独立综合评审（2026-11-27）

> 评审人：主代理独立评审（未读取任何其他评审报告；仅列出 reviews 目录以避免文件名冲突）。
> 评审对象：`src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md` 共 15 个文件（约 3.1 MB / 5390 行）。
> 评审轴：一致性（consistent）、清晰性（clear）、自包含性（self-contained）、逻辑自洽（logically coherent）；
> 以及架构功能正确性、硬件实现友好性、性能/成本改进建议。
> 执行环境：所有命令在 WSL `/home/cp/gem5` 下执行。
>
> **状态：已完成。下文为综合结论与分级发现；文末附录为逐文件发现登记（A–O）。**

---

## 一、覆盖度声明（诚实边界）

**评审对象**：`block_spec_cl/LSQv2_*.md` 共 15 个文件（约 3.1 MB / 5390 行）。本评审为**设计阶段规格评审**：`pymtl3/o3/lsq_v2/` 实现目录尚为空（已在 WSL 核实），各文件的 "Implementation:" 行命名的是未来文件；盘上仅 2 个 LSQv2 测试文件（`test_w0_frozen_ports.py`、`test_wrow_census.py`，已核实），与 Block §0 I8 "PENDING" 的诚实声明一致。因此"功能正确性"在**架构层**评估，而非代码层。

**阅读深度**：
- **全文逐行读完**：Block（1006 行）、VLQ（228）、VSQ（396）、PSQ（519）、LQSupport（196）、MergeBuffer（320）、LoadUnit（354）、StoreUnit（375）、RAW（251）、RAR（219）、LRQ（336）。
- **核心节读完、其余抽样**：LSQParentCL（390 行；§1.2a/b 网格与 W 表 census、§3.1–3.7、§4.2 全读；§4.4 延迟表/§5–8 抽样）、StoreSetCL（277；§0/§1/§3.1–3.5 全读；§3.6/§4–8 抽样）、VectorLSQ（284；§2/§3.1/§3.5/§3.6 全读；§3.2–3.4/§4–8 抽样）、TestbenchInjection（239；§3 全读；§0–2/§4–8 抽样）。
- **未读**：任何其它评审报告（保持独立；仅列出 reviews 目录以避免文件名冲突）；StoreSet §3.6 引用的 `review_2026-08-31-lrsc-storeset-effectiveness.md` 验收基线（属其它评审，未读）；ADR 原文（0043/0058/0020 等，仅核实 0045/0058 文件存在）；邻居规格（Commit/ROB/IQ/Dispatch/ReadOperand/WriteBack/PhysRegFile/L1DCache/PL2/MMU/DTLBProbeCL）——仅就 LSQv2 集引用的接口点做交叉核对（如 L1DCache §3.9 Sbuffer 已 grep 核实）。

**未读区域可能藏匿的缺陷**：Parent 的 W 表 60 行逐行 payload 与子块 callee 的逐字段对称性（Gate 2 wrow census 声称 GREEN，本评审未逐行复算）；各文件 §6 测试义务表与 §7/§8 的逐条 tombstone 完整性；VectorLSQ §3.2–3.4 的 per-uop free-edge 解析细节；TestbenchInjection §4 responder 的逐条断言。这些区域的缺陷以"引用/homing/计数"类为主，架构级矛盾已在已读核心节覆盖。

---

## 二、总体结论（四轴 + 正确性 + 硬件）

**一句话**：这是一套**架构上高度自洽、机制上经过反复裁决打磨**的 LSQ 设计规格，其核心排序架构（VSQ-id 年龄空间、六 frontier、visibility 键控 RAW、R5 程序序 hold + nuke 修复、信用守恒、mark-and-drain squash、commit-gated NC）在已读范围内**逻辑成立且跨文件交叉一致**；主要问题不在架构本身，而在**裁决落地的一致性滞后**与**文档形态的可读性/自包含性**。

| 评审轴 | 评级 | 依据 |
|---|---|---|
| **一致性 consistent** | **中**（机制层强，裁决落地层弱） | 核心机制跨 15 文件一致；但存在若干**新裁决未全集对齐**的硬矛盾：ADR 0045 Sbuffer（D2/L1，高）、2026-11-26 commit-gate（G1/K1，中-高）、PSQ deferred_fired 措辞（D1，中）、VSQ tail-retract 残留（C1，中）、load-trap vstart homing（N1，中）、RAR §7 lrq_idx 残留（J1，中）。 |
| **清晰性 clear** | **弱** | 规范文本与海量删除线历史、修订 blockquote、"cited not restated" 外引混杂；§0 概念行单行 6000+ 字符；多处 blockquote 插入表/列表/句子中间（A2/B2/C7/D3/F1/H2）。读者须自行剥离 struck 文本并跨文件追引才能重建现行规则。 |
| **自包含 self-contained** | **有条件**（诚实声明，但清单滞后） | Block §0 明示 "qualified"，LQSupport 无自包含声明，Block §9 列七项外部依赖。集内多数规则有 home 或被引用；但 (a) 七项清单滞后（漏 Commit W46/skip-and-release/U-012、ADR 0045 L1D Sbuffer，F3/L4）；(b) 若干被引 home 为 phantom/陈旧（N1 load-trap vstart、J1 RAR lrq_idx）；(c) 重度依赖外部 ADR。 |
| **逻辑自洽 logically coherent** | **强** | 关键证明齐备且结构成立：PT01 信用守恒、g-21 六 frontier 单调、post-ORB liveness、Q-38 AMO/SC 不共存、RAR 生命周期、RAW matched-delay 对。R5 重设计（无 load park、store-side hold + nuke）自洽。缺口主要是 homing/一致性，非架构矛盾。 |
| **功能正确性（架构层）** | **基本正确，有落地风险** | RVWMO + RVV 的难点均被认真处理（pre-STA vacuity M1、replay limbo、无 stamp 的 TLBI freshness、kill-then-drop echo hold、cross-line split、bank-conflict cflow、zero-participation、first-fault truncation、AMO-DRAIN 空窗）。**风险**：上述未对齐矛盾若被实现者按不同文件分别实现，可能变成正确性 bug（尤其 fence-over-Sbuffer 与 NC commit-gate）。 |
| **硬件友好性** | **中** | 设计有硬件意识（banked LRQ selection、per-lane RAR CAM port、multi-interface write_addr、FreeList 排水 pacing、有界单遍 walk、预计算 ready mask）；但若干成本/吞吐瓶颈显著（见第五节）。 |

---

## 三、分级发现汇总（详见附录登记）

### 高（应在实现前裁决/对齐）

- **H-1（D2/L1）ADR 0045 Sbuffer 三方不一致**：PSQ §3.5 称 `has_stores_to_wb = SQ-not-empty OR Sbuffer-not-empty`、sbuf_empty "joins at the parent"、"now mandatory"；但 **Parent §3.4 聚合无 sbuf_empty 项、§5 "No Sbuffer … drain direct PA TB-served"**；Block §1/§3.7 称 Sbuffer 为 PL2 future work；L1DCache spec 已 accept ADR 0045（已核实文件存在）。**后果**：若 L1D Sbuffer 进入 v2 而 Parent 的 has_stores_to_wb 不见 Sbuffer-empty，fence 可越过 buffered writes 退休——PSQ 自己点名的危险。需裁决 v2 究竟是否含 L1D Sbuffer，并统一 Block/Parent/PSQ/L1D 四处。

### 中-高

- **H-2（G1/K1/O1）2026-11-26 commit-gate 未全集对齐**：IO/device load 与 NC LR 改为**自身 commit 后**发射（LRQ §3.3 `entries[i].committed` ∧ drain past sq_snap；LoadUnit/StoreUnit 同），但 **Block §0 I11/§7 G-44 仍写 ROB-head 模型**（"holds at the ROB head … completes and retires" + F04(d)）；LRQ §1.2 L65、TB §3 NC-head 散文亦残留。Block §3.8 async_fault_record 反而与新模型一致。需把 Block I11/§7 及相关散文对齐到 commit-gated。

### 中

- **M-1（D1）PSQ §3.9 L345 `deferred_fired` 措辞矛盾**：L345 称 fresh-result handler "**clears** deferred_fired"，与 §2 ctrl 行/L351/L363（"cleared by the mark, **set by the fire**"）及 F1-B once-per-(cflow,generation) 矛盾。若实现者在 fire 后清位，同代第二次 fresh result 会重复 fire。
- **M-2（C1）VSQ §1 L36 tail-retract 残留**："on a squash the tail id retracts with the tail pointer" 与 §20 G-42 forward-only（同文件多处 + Block §2）直接矛盾。
- **M-3（N1）load-trap vstart homing 缺口**：被引 home（VectorLSQ §3.5#3）给的是 store 公式（去 +elem）；VLQ/LoadUnit 写 +elem 并引该节；load-trap 公式（chunk_base+elem）与计算 owner 无文件明确陈述（VSQ 拥有 store vstart 且称 "no other structure computes"；MB/Block 推给 "parent/commit rules" 却不陈述）。
- **M-4（J1）RAR §7 lrq_idx 残留**：2026-11-26 ruling(b) 已删 RAR `entries[i].lrq_idx`（§0/§2），但 §7 L198/200/203/209 仍把它当活字段/association carrier。
- **M-5（A4）§2.6 "≤8 vector store uops in flight (VStdEntries)" 疑似过强**：vstd 仅约束 STD 交付中并发（背压 = ReadOperand stall，非 dispatch 准入项）；向量 store uop 可在 NSQ/VSQ 等待而不占 vstd。load 侧 ≤16 成立（mb_free_count 是准入项），store 侧断言需修正或限定语义。

### 低（编辑/引用/术语，建议批量清理）

- **L-1 逐字重复行**：Block §2.2 PhysRegFile 行（A1）、MB §1.2 truncation-squash/drop-naming 行（F1）、StoreUnit §1.1 snoop_inv 行（H1）、PSQ §2 read-before-write 句（D3）。
- **L-2 blockquote 插入表/列表/句中**：Block §2.1/§2.6/I1（A2）、VLQ §3.5（B2）、PSQ §4（D3）、StoreUnit §7 空首格行（H2）。
- **L-3 陈旧 epoch/stamp 语言**：LRQ §1.1 L49（K2）、RAW "subsumes" 用词（I1，Block C-E07 已改 "strictly stronger"）、RAW §7 L241 "W4a" 残留（I3）。
- **L-4 误引/漂移**：signal-only 引为 "ADR §20 G-02(a)"（F2/N3，实为 2026-10-26 consolidation）；uop SHAPE 元组枚举 Block=10/StoreUnit 散文=8/§7=6（H3）；LQSupport F-48 引 VLQ 被撤回的 "never wrapped" 措辞（E1）；TB L148 "'s fifth mutator" 缺 ADR 号（O2）。
- **L-5 计数/编号**：VSQ carve "fifteen" vs "twenty"（C2）、VSQ §3.2#1b 双重 1–4 编号（C7）、Parent W-census 计数叙述繁复（L5）、MergeBufferSize tier "不缩放" 却 16→8（A5）。
- **L-6 死规则文本**：PSQ §3.5 G-26 stale-defer 臂在 canWB-only + settled-outcome guard 下不可达，"a node deferred here is always unretired" 与选择前提矛盾（D5）。

---

## 四、架构功能正确性评估（要点）

**成立的核心论证**（已读且结构成立）：
1. **R5 程序序 hold + nuke 修复**：取消 load-side visibility park，改由 store-side retire gate（`executed ∧ cflow-resident ∧ check-complete ∧ commits`，均带 `sta_done`）hold ROB head；已完成 load 由 RAW nuke（squash+refetch，fresh instance）修复。RAW 注册/释放键 visibility（严格强于 addr-ready），覆盖 TLB-miss 与 replay-limbo 两类。逻辑闭环。
2. **pre-STA vacuity（M1）**：`sta_done` 合取项阻止零 cflow store 的空集全称真空通过——这是 R5 两根支柱的共同前提，处理正确。
3. **信用守恒（PT01）**：五 mutator 穷尽、data-only park 无信用、partial-run residual（G-1/Q-34）、eorn cap 簿记、sq_empty reset 仅在 outstanding=0。证明结构完整。
4. **无 stamp 的 TLBI freshness**：store 侧 transaction-slot invalidated flag、load 侧 per-entry serialization（in-flight response 先落地丢弃再 re-issue），结构性拒绝 pre-invalidation result。2026-11-26 裁决自洽。
5. **kill-then-drop echo hold（G-16/G-41/G-48）**：lrq_idx/lq_idx 在 echo 落地前不回收，late response 丢弃不被 recycled slot 消费；VLQ hold 与 LRQ hold 同一条件两半。
6. **AMO-DRAIN 空窗可证**：sq_snap pre-own-reserve 采样 ⇒ 自身 SQ half 在窗外，C_ST 只需严格更老 store drain。Q-38 AMO/SC set_executed 不共存证明成立。
7. **RAR 生命周期**：注册释放键 ld_wb_ptr，按序 dequeue 保证更老 load 查询时年轻注册必存活；id 复用只在 dequeue 后——无别名窗口（A15/B1/J2 闭合）。
8. **cross-line / bank-conflict / zero-participation / first-fault**：两 ordinary cflow（R4）、bank multiplicity split law、vacuous completion（R2/G-12/G-21）、min-faulted-element + e_first finality gate（Grill 3(a)）——均自洽。

**正确性风险（来自一致性而非架构）**：H-1（fence-over-Sbuffer）、H-2（NC commit-gate 双模型）若被分别实现会成 bug；M-1（deferred_fired 重复 fire）、M-3（load-trap vstart 无 owner）是实现期会暴露的规格洞。

**架构上值得肯定的非常规选择**：commit-gated NC/device load（commit 后发射、post-commit writeback、skip-and-release 保护目的寄存器、async fault record）——对 IO 无投机、one-shot，是 sound 的设计；MB 直接 partial-write VRF（G-35，signal-only create_vec_load）省去 gather 数组与 writeback 值通路，代价是 VRF 字节使能端口（见下）。

---

## 五、硬件友好性评估

**友好之处**：banked LRQ selection（U-010，global alloc / per-bank select，每 bank 一个 reissue口）；RAR per-lane 专用 CAM port（Q-48，LoadPorts+1 读口，无仲裁）；write_addr producer-dedicated multi-interface（C-G01，每 STA lane 一口）；FreeList 全宽接受 + free_width 排水（G-14）；所有 walk 有界单遍（F-17）；frontier 共享 ready-mask 单遍计算（W3-F07）；RAW parallel P1（Q3(b)）。

**成本/时序压力点**：
1. **七条每周期组合前缀折叠**（六 frontier + commit fold）over 128-entry VSQ——每条 O(VSQSize) priority-encode；PT14 预算声称已 discharge，但仍是显著组合深度。
2. **VSQ-id age matrix O(N²)**（128×128）——规格称 "built table or combinational compare"；既然所有比较已用 extended-key sign-of-subtraction，**全 N² 矩阵是否仍必要值得澄清**（可能冗余）。
3. **fu_real_complete IQSize 宽掩码**每周期 OR（U-043）——IQ 大时宽 OR 树。
4. **MB 直接 VRF partial write**：VLEN 宽、每字节写使能、多写者（MB + LoadUnit split-scalar）——端口成本。
5. **~240 处 age 比较各带 liveness-gate valid-bit 读**——比较器面积/读口。
6. **PSQ forwarding CAM**：64 entry × 64-bit bitmap overlap + line match + age，每周期 3 load lane。

**吞吐瓶颈（明示接受的代价）**：
- **DcacheWritePorts=1**：store drain 全局 1 beat/周期（≤16B@VLEN128），最大向量 uop 排空 16 周期。
- **VLoadPorts=1**：向量 load+store 共享 1 uop/周期 dispatch。
- **FlowIssueRate=1** cflow/周期/管线；STA 管线被单 uop 占 psLsElem 周期（≤16）。
- **C_SMF type-blocked 轮询循环**：每周期一次 LoadUnit pass + reissue slot 直到 store drain。
- **NSQ head-priority convoy + global park（U-031(d)）**：信用压力下年轻 store 排在 parked head 后、1/周期 promote。

---

## 六、性能与成本改进建议

**性能**：
1. **提高 store drain 带宽**（DcacheWritePorts 1→2–4 或更宽 beat）——当前 1 beat/周期是 store commit 的硬上限，向量 store 密集流尤甚。这是最值得评估的吞吐旋钮。
2. **提高向量 dispatch 带宽**（VLoadPorts>1 或 load/store 分离预算）——1 uop/周期共享是窄向量前端。
3. **C_SMF 改事件唤醒替代轮询**——规格已有 drain/visibility frontier；type-blocked/partial-cover 等待可改为 frontier  advance 唤醒，省去每周期 LoadUnit pass + reissue slot（当前 NC drain 慢时持续占用重发带宽）。
4. **重审 MergeBufferSize tier 收缩**（A5）：高 VLEN 反而 16→8 降低在飞向量 load uop 并发——与宽向量需要更多在飞 uop 相悖；"不随 VLEN 缩放" 的表述与降值矛盾，建议保持或随 VLEN 增。
5. **NSQ head-priority convoy**：信用压力下年轻 store 全部 park、1/周期 promote + global park 进一步串行化——可评估有界信用预留是否能缓解（须与 SQ-Q10(a) 单全局池权衡）。

**成本**：
6. **澄清 age matrix 必要性**：extended-key sign-of-subtraction 比较已覆盖年龄判定，全 N² 预计算矩阵可能冗余——若可省，面积显著下降。
7. **frontier 折叠共享/流水**：七条前缀折叠可共享更多中间计算或分级流水，缓解组合深度（PT14 预算应给出具体逻辑级数）。
8. **MB 直接 VRF 写 vs 传统 gather-then-writeback 权衡**：G-35 省 gather 数组但增 VRF 字节使能端口与多写者仲裁；建议在实现期量化两者面积/时序差。
9. **fault-record 表（depth VLQSize=120）+ completion queue（≤120）**：record 活到 commit 是 dispatch 停顿点；可评估更紧的生命周期或深度。

---

## 七、结语

架构本身**经得起推敲**：核心排序与修复机制有证明、有对抗性测试义务、有诚实的 open-item 登记（I8 PENDING、g-21 证明已 discharge 但测试文件仍欠、七项外部依赖）。**最紧迫的工作不是改架构，而是把近期裁决（ADR 0045 Sbuffer、2026-11-26 commit-gate、stamp-removal、2026-11-26 RAR lrq_idx 删除）全集对齐**，并补齐 load-trap vstart 的 home。其次是**文档形态重构**：把删除线历史/修订注记移出规范正文（移至独立 changelog 附录），让现行规则可被直接读取——这与用户既定的"简洁、逻辑有序、自包含"规格风格一致。当前形态下，规范的正确性高度依赖读者自行考古，是实现期的重大摩擦源。

---

## 附录：逐文件发现登记（按文件累积）

### A. LSQv2_Block_Spec.md（1006 行，阅读中）

**已读：L1–505（§0 概念/不变量、§1 范围、§2 参数、§3.1–3.6 接口）。**

- A1（编辑缺陷，低）：§2.2 表 L220–221 "PhysRegFile write port (neighbour obligation)" 行**逐字重复两次**。
- A2（编辑缺陷，低）：L194 的 C-D09 修订 blockquote 插在 §2.1 表中间（uopNum_max 行与 NsLsElemW 行之间），Markdown 表被截断；同类问题：L83/85/87（I1 列表中间）、L318/321（§2.6 列表中间）。
- A3（清晰性，中）：全文大量内联删除线历史 + 修订注记 + "cited, not restated here" 外引。规范文本与历史文本混杂，读者须自行剥离 struck 文本才能得到现行规则；§0 一行可达 6000+ 字符。对"清晰、自包含"目标是实质负担（详见总评）。
- A4（疑似逻辑不一致，待验证）：§2.6 L325 "at most 8 vector store uops in flight at once (VStdEntries)"——vstd 只约束 **STD 交付中**的并发（L218：背压 = ReadOperand 路径 stall，不是 dispatch 准入项）；向量 store uop 可在 NSQ/VSQ 中等待而不占 vstd。该"在飞 ≤8"断言疑似过强/错误（load 侧 ≤16 成立，因 mb_free_count 是准入合取项，L458）。需在 StoreUnit/Parent 中验证。
- A5（小不一致，低）：§2.2 tier 表 L241 MergeBufferSize 声称 "does not scale with VLEN"，但 x=2/x=4 列取值从 16 降到 8（floor）——"不随 VLEN 缩放"与跨 tier 降值表述矛盾（性能上高 VLEN 反而更少在飞向量 load uop，值得商榷）。
- A6（清晰性，低）：L383 `LoadToDCacheReq` 读请求携带 `data` 字段（VLENB 宽 beat），读路径上该字段无生产者/消费者语义说明（对称冻结形状），建议标注 don't-care。
- A7（待验证）：I5（L91）禁止同一接口每周期多次调用且"无豁免"；但 `write_addr` 是 per-cflow 调用、≤ storeAddrPorts+VStoreAddrPorts = 3 次/周期（L47）。须确认 PSQ §1.1 将 write_addr 声明为 multi-interface（每 STA lane 一口），否则与 I5 冲突。`alloc_tlb_txn` 已显式 MULTI-INTERFACE（L372）。
- A8（性能/成本观察）：DcacheWritePorts=1 ⇒ 一个最大向量 store uop 排空需 16 周期（L259，明示接受）；VLoadPorts=1 ⇒ 向量 load+store 共享 1 uop/周期 dispatch 预算（L264）；FlowIssueRate=1 cflow/周期/管线。这些是明确的吞吐瓶颈点（总评给建议）。
- A9（架构观察）：向量目的寄存器由 MergeBuffer/LoadUnit **直接按字节掩码部分写物理寄存器堆**（L220/472/480），`create_vec_load.data` 为 signal-only。绕过 WriteBack 的写路径 + 每字节写使能是显著硬件成本点；正确性依赖"目的为私有物理寄存器、commit 前不可见"。
- A10（数值核对，通过）：P0Slots=(2+1)+1=4；DTLBPorts=3+2+1+1=7；PSQCredits parity 80≥22、minimal 24≥22；VSQIdW=9/safe 256；LQIdW=9/safe 256≠240 的说明正确；N=2 worked instance 宽度计算正确；free_width=4 整除 120/24。
- A11（新近裁决一致性，待全局 grep）：2026-11-26 stamp-removal 删除 `epoch`/`EpochW`/`state_tlb_walk_epoch`；需检查全套文件无残留活引用。
- A12（**内部矛盾，中-高**）：§8 §11 行（L953）写 "the mark reaches a retired-but-not-yet-drained store"，与 §6.7（L697，U-002/U-009 RULED 2026-11-12：retired store **豁免** stale mark、按旧映射排空）及 §7 g-21 证明 stale-window 段（L765 "except a retired one"）**直接矛盾**。L953 为陈旧文本。
- A13（已解决）：A7 的 write_addr 多调用问题——§8 M6 行（L940）明确 write_addr 为 MULTI-INTERFACE（每 STA lane 一口，口数可配置），与 I5 一致；仍需在 PSQ §1.1 验证落地。
- A14（清晰性/编辑，低）：§7 census（L703）自述 279 个测试名仅 2 个在盘；I8 PENDING 诚实声明。§9 外部依赖 7 项（其中 IQ dispatch echo "OPEN in CL"）+ 2 项未决假设（frontier samplers、L1/L2_HIT_LAT 无值）。自包含性是**有条件的**（qualified self-contained），声明诚实但读者必须跨 7 个邻居文件。
- A15（待验证的功能点）：RAR registration 持有 `lq_idx` 且可** outlive  registrant 的完成**（§3.2 L410、I19 第五载体）；G-48 的 VLQ hold 只保到 D-Cache echo 落地，而 snoop/release 可在 echo 之后任意晚到达。VLQ 完成即按序 free、id 可回收——RAR 注册的 age/release 比较如何防 id 复用别名？需在 RAR §2/§3.3 与 VLQ 中核实（liveness gate 对 RAR 注册豁免，§14 G-4）。
- A16（小不一致，低）：MB 完成仲裁 tie-break 两处拼写：§3.5(a)#3（L460）"ascending uopIdx" vs §6.4 step 4（L672）"ascending entry_id"。二者在程序序分配下等价，但应统一措辞。
- A17（性能观察）：store 排空全局带宽 = DcacheWritePorts = 1 beat/周期（≤16B@VLEN=128），且单 uop 最多 K=1 beat/周期；最大向量 uop 排空 16 周期。load 侧 FlowIssueRate=1 cflow/周期/管线 + VLoadPorts=1 共享向量 dispatch。均为明示接受的吞吐上限（总评给改进建议）。
- A18（硬件成本观察）：六条 frontier 每周期对 PSQ entry 集做组合前缀折叠（§0 L58 自述 timing/area 预算"separately owed"，后称 PT14 已在 PSQ §4/VLQ §5 discharge——需验证）；VSQ-id 年龄矩阵 O(N²)；fu_real_complete 为 IQSize 宽掩码每周期 OR；~240 处 age 比较均带 liveness gate（先读 valid 位）——比较器面积/时序成本显著。
- A19（引用核查）：L767 提到 "Since ADR 0045 … Sbuffer order mechanisms (PSQ §3.5's amendment)"——ADR 0045 不在文件头 ADR 列表（L9）；需在 PSQ §3.5 验证该 amendment 存在且一致。
- A20（证明审查，初步通过）：§6.3 Q-38 AMO/SC set_executed 不共_cycle 证明（L660–665）逻辑成立（older：head tenure 在序；younger：SC 未 drained ⇒ drain frontier 未过其 id < 年轻 AMO 的 sq_snap ⇒ C_ST 门关）。§7 g-21 六 frontier 单调性证明（L761–772）结构完整：walk 构造 + persistence 引理（stale mark 唯一例外）+ victim-exclusion + settled escape + min-rule；需在 PSQ §3.8 核对被引用的事实定义后终判。

### B. LSQv2_VirtualLoadQueue_SubBlock_Spec.md（228 行，已全读）

- B1（A15 的解答，通过）：RAR 注册以 `ld_wb_ptr` 为释放键（`deq_not_block`，VLQ §5/§3.3），而 VLQ **按序** dequeue——年轻 load 的注册只有在所有更老 load 完成后才可能被释放；更老 load 的 RAR 查询发生在其自身完成之前，故查询时年轻注册必然存活。id 复用只发生在 dequeue（物理 free）之后，注册恰在指针越过时释放——无别名窗口。设计自洽（G-48 hold 进一步延迟 dequeue，只加强保护）。
- B2（编辑缺陷，低）：§3.5 item 2（L134–136）句子被 C-E19 blockquote 从中间截断（"so the assert holds trivially;" → 插入注记 → "the younger-instruction stall…"），Markdown 渲染断裂。
- B3（待验证的小不一致）：§3.2 #2（L101）写 trap-resume `vstart = chunk_idx·(VLEN/SEW) + elem`，引 VectorLSQ §3.5 #3；Block Grill 4(a)（2026-11-25）已对 **store** trap 删除 `+ elem`。VLQ 是 load 侧，load trap 保留 elem 精度可能是对的——需在 VectorLSQ §3.5/VSQ §3.2 #3 核对两侧公式是否各自一致。
- B4（待验证）：§4.3 recovery timeline 仍写 "Cycle 1 mark → cycle 3 report + FSM exit"，而 §20 G-42/Block §6.6 称 "marks written ⇒ recovering clears"（一周期 mark pass）。三周期叙述与一周期声明是否矛盾，需对照 Parent §4.2。
- B5（性能观察）：AMO load-half `amo_hold` 持到 store half drain（W38），期间 `ld_wb_ptr` 停滞 ⇒ 所有年轻已完成 load 的 VLQ entry 无法释放、RAR 注册不释放（Q-30(c) 明示接受）。AMO 密集流下 VLQ/RAR 占用被单个 AMO 的 drain 延迟放大——可接受但值得在性能节注明。
- B6（通过）：free_count_reg pre-scan、all-or-nothing、mark 下一周期可见、cancel-before-scan 顺序、三类 walk（normal/cancel-hole/amo_hold）及其豁免（fault/amo/cancel 三类不触发 retire 断言）内部一致；PT14 scan 预算（≤VLQSize 次常数测试 + 对数深度 leading-run encode）已给出。

### C. LSQv2_VirtualStoreQueue_SubBlock_Spec.md（396 行，已全读）

- C1（**内部矛盾，中**）：§1 宽度行（L36）"on a squash the tail id retracts with the tail pointer, so the sequence stays contiguous" 与 §20 G-42 forward-only（同文件 §1.1 cancel_after L44、§3.3 step 2 L186、§2 state_enq_ptr L112 均明示 **NO ROLLBACK**）及 Block §2 VSQIdW 行（"on a squash the tail id does not retract"）**直接矛盾**。L36 为陈旧文本。
- C2（计数不一致，低）：§2 mutation discipline（L119）称 carve 写/清 "all fifteen" 字段，而 §3.1 #2（L126）与 §7 G-23 行（L339）称 "all twenty（10 written + 10 cleared）"。按字段表实数 = 20（written: allocated/rob_idx/uop_idx/nsLsElem/barrier/amo_op/amo_pair_lq_idx/force_virt/chunk_idx/dest_phys_reg；cleared: barrier_processed/canWB/executed/fault/link_head/marked/retired/resp_pending/sc_verdict_pending/dest_release_pending）。L119 的 15 为陈旧计数（漏 chunk_idx、amo_pair_lq_idx、dest_phys_reg、sc_verdict_pending 等）。
- C3（小疑问，低）：§2 仍保留 `recovery_step` 字段（L115，writer=mark pass），未见读者；VLQ 已按 M-13 删除同名无读者字段。VSQ 的 `recovering` 导出（§1.3 L73）无 Value 描述——应明确它读 parent FSM 还是本地 recovery_step。
- C4（通过，机制审查）：R4 两事件（retire/dealloc）+ M3 双触发 + G-42 第三 landing（cancel-marked 异步物理 free，echo-drop-paced）+ G-21 "FREE follows RETIRE for every class" 三点论证（drain-canWB 链 / placeholder 重合 / cancel 不动指针）自洽；head grant（2026-11-24 第三 canWB setter）的安全性论证（fault 只会落在 blocked uop 或其后；interrupt 由 take gate !iew_has_stores_to_wb + drain-then-interrupt 覆盖）成立。
- C5（通过）：ring-distance bound（§3.3b）：span = sq_snap − dealloc ≤ depth 由 forward-only 指针平凡成立（dispatch 时 sq_snap=enq，dealloc≤enq；此后 dealloc 单增）；liveness gate（先读 allocated∧¬marked，stale/marked 目标 resolve 不 compare）+ sq_snap 豁免 + RAR 第五载体（VLQ 空间，strict < depth）枚举完整。Lemma R/V 表述成立。
- C6（通过）：set_executed ≤5/cycle 的六路径枚举 + AMO/SC 不共存（Block §6.3 证明）一致；vstart store 侧公式 Grill 4(a) 后为 chunk_idx·(VLEN/SEW)（+elem 已删），§3.2 #3/§3.5/§6 golden case/§8 W4-F04-J3 注记全部一致。B3 的 VLQ "+elem" 文本属 load 侧——仍需 VectorLSQ §3.5 #3 确认 load 侧公式。
- C7（编辑，低）：§3.2 #1b 编号混乱：四个 conjunct 列表（1 executed / 2+3 pointer / 4 commits）之后又出现 "1. Normal retire / 2. hold / 3. R2 / 4. R3 / 5. Asserts" 重新编号，同一 #1b 下两套 1–4 编号易误读。

### D. LSQv2_PhysicalStoreQueue_SubBlock_Spec.md（519 行，已全读）

- D1（**内部矛盾，中**）：§3.9 L345 写 fresh result handler "**clears** the entry's `deferred_fired` fire state … so the coming fresh result may fire once for the new generation"，与 §2 ctrl 行（L152："§3.9's deferred fire **sets**; `mark_stale` clears"）、§3.9 L351（"cleared by the mark, **set by this fire**"）、L363 及 F1-B once-per-(cflow,generation) 规则**矛盾**。若实现者在 fire 后清 deferred_fired，同代第二次 fresh result（re-Nack→retry）会重复 fire，违反 once-per 规则。L345 疑为 2026-11-26 stamp-removal 把 key 从 xlate_epoch 改基到 deferred_fired 时的误编辑。
- D2（**跨文件不一致，中-高**）：ADR 0045（Sbuffer 归 L1D、absorb-completion）已被 L1DCache_Block_Spec.md 完整落地（§3.9、sbuf_empty、ORDERED entry），PSQ §3.5 L290 明言 `has_stores_to_wb = SQ-not-empty OR Sbuffer-not-empty` "now mandatory"；但 **Block §1 out-of-scope 表（L120）仍写 "Sbuffer … PL2 … future work"，§3.7（L520）仍把 "PL2 buffer-empty fence visibility" 列为 "Not built in v2 … future consequences"**，且 Block 头部 ADR 列表（L9）未列 0045/0044。Block（词汇权威）与 PSQ/L1D 现状脱节：fence 正确性现在依赖 sbuf_empty 项，Block 却称其未建。需核对 Parent §3.4 是否已聚合 sbuf_empty（待查）。
- D3（编辑，低）：§2 `data` 行（L139）"Intra-cycle order (read-before-write)" 整句**逐字重复两次**；§4 表被 C-G02 blockquote（L370）从中间截断；§3.9 L347 C-C19 blockquote 插入句中。
- D4（A7 关闭，通过）：write_addr 多接口在 §3.1 L210 明确（C-G01 producer-dedicated，每 STA lane 一口，无仲裁，FreeList preview/confirm 分离 U-F04）。但 **alloc_tlb_txn 的 PSQ §1.1 权威行未显式声明 MULTI-INTERFACE**（Block §3.1 行已声明每 STA lane 一口）；其 bound  cell "one call per store translate_req issue"（≤3/cycle）在单接口读法下与 I5 冲突——建议 PSQ 行补齐多接口形式（低-中）。
- D5（清晰性/死规则，低）：§3.5 G-26 "defer stale/Nacked node" 臂在 canWB-only 选择 + settled-outcome guard（§20 G-32）+ retired 豁免 mark（U-002/U-009）下**不可达**（canWB uop 不可能有 stale/Nacked 节点）；同段 "a node deferred here is always unretired" 与 canWB-only 选择自相矛盾。§3.6 L2 证明已正确写 "A marked uop's nodes are never deferred as stale or Nacked"。机制安全，但 G-26 的 stale-defer 文本属残留，易误导实现者加无用逻辑。
- D6（通过，证明审查）：PT01 信用守恒证明（§3.0，10 case + 推论）结构完整：五 mutator 穷尽、data-only 无信用、eorn cap 簿记、sq_empty reset 仅在 outstanding=0。§3.6 post-ORB liveness 证明（L1–L5 + 词典序 measure）成立：head grant 解决同指令 fill 死锁；环境前提（有限 accept/resp）明示；L4(v) 的 "slack strictly shrinks per loop" 论证略简（debit 饱和于 0），但整体归纳可达。
- D7（通过）：六 frontier + commit fold 的共享 ready-mask 单遍计算（W3-F07）、owner-filter、cancel-mark skip、stale-mark HOLD 的区分清楚；zero-participation settled-empty carve-out（executed ∧ ¬sta_done ∧ link list empty）单_home 明确；data_ready full-arrival conjunct（2026-11-24 RULED (a)）修补了 replay 可证伪已发布事实的洞——设计自洽。
- D8（性能观察）：C_SMF type-blocked/NC-store 遮挡时 load **每周期轮询**（一次 LoadUnit pass + 一个 reissue_out slot）直到 store drain——NC drain 慢时持续占用重发带宽；forward_query 每周期对 64 entry 做 line+64bit bitmap CAM + age 比较——面积/时序成本点。
- D9（小疑问，低）：§3.5 drain cursor "within one VSQ entry at most K beats/cycle" 与全局 ≤ DcacheWritePorts=1 一致；ordered-uop carve-out（Q-42(a)）按 elem_set 首索引 defer——与 Q-11 prepend（link head = 最后分配）交互时，"link-list order" 与 "ascending element order" 可能不一致（prepend 使高地址 cflow 为 head），ordered uop 靠 min-element defer 重排——规则自洽但两套顺序（链序 vs 元素序）并存增加实现复杂度。

### E. LSQv2_LQSupport_SubBlock_Spec.md（196 行，已全读）

- E1（引用陈旧，低）：F-48（L46/L90）引 VLQ "monotone extended counters, never wrapped" 作为模式，但该措辞已被 VLQ §1（G-33）明示 SUPERSEDED（物理 wrap 合法，extended counter 是 wrap-aware 序列号）。语义相同，引用的是被撤回的原话。
- E2（通过）：RAR 16-bit hash（low 5b = paddr[6..10]⊕[49..45]，high 11b 四段 XOR 覆盖 6..49 各一次）、RAW 24-bit folded key（[23:2]=paddr[27:6]⊕[49:28]，[1:0]=paddr[5:4]，kind-1 只比 [23:2]）公式自洽；fail-safe 方向（仅假阳性）论证成立；Q-06 删除 word-equality 后 kind-1 纯行匹配。
- E3（通过）：FreeList 两阶段（preview/confirm）、pending-free mask 全宽接受 + free_width 排水、FL-1/FL-2、C-G06 exactly-once、共享单实例、§3.6 squash-mark（rob_idx 范围 + include 极性，ROBIdxW+2）与 Block §6.6/G-38 一致。C20 两项守恒不可在本文件表述的边界记录诚实。
- E4（性能观察）：RAW folded key 的确定性别名（bit j 与 j+22 同时差）→ 伪 violation（安全方向但有性能代价）；shared free list 单线程 burst 可延迟另一线程 slot 复用整个排水时间（明示）。

### F. LSQv2_MergeBuffer_SubBlock_Spec.md（320 行，已全读）

- F1（编辑，低）：§1.2 表 "truncation squash request" 与 "drop naming" 两行**逐字重复**（L69–70 与 L71–72）。
- F2（引用卫生，低）：signal-only 裁决多处引为 "ADR §20 G-02(a)"（L44/L65/L132/§8#14），但 §20 G-2 是 drained-fact 裁决；signal-only 实为 2026-10-26 consolidation（Block §3.5(b)）。疑误引。
- F3（自包含性，低-中）：U-049 fault record 依赖 Commit 的 W46 `fault_state_free` 四 disjoint 边（含 "REQUIRED FOR LSQ V2" 的 fault-retire/interrupt-take 臂），U-012 依赖 Commit §3.4 的 tail-dest 非提交+释放——这些是**Block §9 七项外部依赖清单未列**的邻居义务。清单声称穷尽（"seven external items"）但已滞后。
- F4（通过，机制审查）：G-35 partial-write 架构内部自洽：first-arrival init + dst_initialised（MB 消费/VLQ 记录）、entry_id stale filter + G-48 lifetime hold、Q-43 同周期 merge、U-007 write queue（offer≤grant，depth=LoadPorts staging）、SQ-Q24 clean-queue/faulted-slot 分流、g-V9 truncating-uop-only vl_new、Grill 3(a) e_first finality gate（ctx_arrived 低于 faulting chunk 全到才判决）。U-012 tail-uop 时序安全（tail uop 先完成写 policy 值，指令后 commit 才释放其物理寄存器——写先于释放）。
- F5（性能/成本观察）：MB slot 338b×16；fault record 表 depth=VLQSize=120（record 活到 commit，可满→dispatch NACK，新增停顿点）；completion queue ≤120；VRF 写端口 WritePorts[Vec] 需容纳 WriteBack 流 + MB LoadPorts=3 流（byte-enable、VLEN 宽）——显著端口成本。
- F6（清晰性，低）：零参与完成触发边写作 "alloc_slot/vec_exec_context edge"（两个边并提），实际操作边是 vec_exec_context（has_exec_context 前提）；alloc_slot 在 dispatch、context 在 issue，并提易误读为 dispatch 即完成。

### G. LSQv2_LoadUnit_SubBlock_Spec.md（354 行，已全读）

- G1（**跨文件不一致，中-高，待 LRQ §3.3 确认**）：2026-11-26 "commit gate" 裁决把 IO/device load 与 NC LR 改为**自身 commit 之后**才发射（s1 divert 到 LRQ → commit walk retire 其 rob_idx 后释放 → post-commit writeback + async fault record；skip-and-release 保护目的寄存器）。LoadUnit §0 I11/§3.2#6/§3.3#3/§3.4 row6/§3.9/§6 全部按新模型写；但 **Block §0 I11（L97）与 §7 G-44（L742）仍写旧模型**："holds at the ROB head … issues EXACTLY ONE access, completes and retires" + F04(d) interrupt 组合（"the load is not retired"）。Block §3.8（async_fault_record，2026-11-26）反而与新模型一致。Block 内部及 Block↔LoadUnit 不一致。
- G2（编辑，低）：§3.1a #1（L134）残留小写孤句 "the record that also holds it is freed at that accept…"（前文被删后遗留）；L14 修订 blockquote 尾部混入 "; slash-inherited forms expanded…"（C-I02 文本误并入 ADR 0058 注记）。
- G3（通过，机制审查）：s3 决策表 row1–6 + 3b/5c/5d 自洽；cause 仲裁 C_TM>C_SO>C_ST>C_MA>C_RAW>C_RAR>C_FF>C_SMF>C_DM；row-6b visibility park 已删（R5）；park 仅 cacheable D-Cache accept 等待；split-load 每半 partial write + 单完成（state_split_done==11）；early/nack/real 纪律（Q36 scalar、split 与 vector 均 per-uop，G-45）；WAKE_LEAD=ISS_LAT+1=3，NACK 在 read 周期组合门控（G-61）；U-005 RULED(a) 2026-11-26：ReadOperand 无 readiness 门控，多 piece early-fire 形式是正确性机制（保证 consumer read 时目的寄存器完整）——论证成立。
- G4（性能观察）：park 占住一个 LoadPorts 实例整个 D-Cache 等待（s0/s1 随之停）；最小 load 延迟 4 周期（s0–s3），向量 5 级；C_SMF 轮询循环（见 D8）。
- G5（诚实声明）：L1_HIT_LAT/L2_HIT_LAT 为无值平台参数（Block §9 假设登记项 2）；DTLB hit 默认 1、miss 可变。
- G6（homing 疑问，低）：load-trap vstart = chunk_idx·(VLEN/SEW)+elem 在 VLQ §3.2/LoadUnit §3.1a 被引用（"VectorLSQ §3.5 #3"/"parent/commit rules"），但计算 home 不明确；VSQ §3.2#3 声称 "No other structure computes vstart"（store 语境）。load 侧公式与 store 侧（Grill 4(a) 去 +elem）不同是合理的（load 保留 fault-element 精度），但 load 侧 vstart 的计算 owner 需在 VectorLSQ §3.5 确认。

### H. LSQv2_StoreUnit_SubBlock_Spec.md（375 行，已全读）

- H1（编辑，低）：§1.1 `snoop_inv` 行**逐字重复**（L66–67）。
- H2（编辑，低）：§7 delta 表 L336–338 三行首格裁决 id 丢失（"** — B-7 overturned…"/"**/Q2/Q7/Q8…"/"** — the PSQ-owned replay search"），疑为 ADR 0058 Q13/Q1/Q10 token 在编辑中脱落。
- H3（小不一致，低-中）：uop SHAPE 元组枚举跨文件不一：Block §3.5(a) = 10 字段（含 field_idx/chunk_idx）；StoreUnit §0 M4/§3.1a 散文 = 8 字段；§7 v1-delta = 6 字段。payload 本身均含 10 字段，但"shape"定义枚举应统一（Block 为权威）。
- H4（通过，机制审查）：STA/STD 顺序无关、SC/AMO two-write、chain-iteration routing（C-C12(2)，routing-time 解析不 latch entry id）、park-first（Q5）、cross-line two-cflow（g-cc-split，s0 latch 持 2 周期、跨周期两 translate、同 idx/is_frag1=0、tlb_hint 归属）、mixed hit/Nack per-slot（g-19b）、fault_latch s0 first-arrival clear（Q-18(b)，G-23 doctrine 例外有正当理由：admission edge 不到本块）、SC verdict poll（U-038 chain walk + C-6 三项 + NC post-commit arm）、snoop clear（Q-24(a) 同周期 clear-wins + poll 前序）、reservation age guard（Q-36(a) older-or-equal replaces）——内部及与 PSQ/VSQ/LoadUnit 交叉一致。
- H5（性能观察）：STA 管线被单 uop 占 psLsElem 周期（≤16）；cross-line scalar 占 s0 两周期；VStdEntries=8 交付并发；storeAddrPorts=2/VStoreAddrPorts=1。与 D8/G4 同属吞吐瓶颈族。

### I. LSQv2_LoadQueueRAW_SubBlock_Spec.md（251 行，已全读）

- I1（术语不一致，低）：RAW 多处（§0 L10/12/24、§1.4 L71–72、§7 L191/201）仍用 "visibility **subsumes** addr-ready"，而 Block C-E07 已明示删除 "subsumes" 改为 "strictly stronger"。RAW 描述的语义正确（visibility 更保守、释放更晚），但用词是被全集裁决撤回的。
- I2（通过，机制审查）：registration/release 键 visibility（is_before/is_not_before(visibility_frontier, sq_snap)）；matched-delay 对（num_w_delay=2 ↔ P0–P3）+ G-36 同周期 bypass（P0 匹配 pending register payload）+ release-vs-detection 基石（committed frontier 读，last-blocking-store 的 query 先于 free）；age re-key MC-13（vsq_id 对 sq_snap，PSQ 无 rob_idx/pc 所迫）；oldest-wins merge + per-thread deferred[tid] + U-073 训练丢失接受（有界论证 + caveat）；P0Slots=4 census（site1 STA 预算 + site3 DeferredFirePorts）；parallel P1（Q3(b) 弃 H16 staging）；settle pulses（U-021(b')，双通道不合并）。内部自洽，与 PSQ/StoreUnit/LoadUnit/LQSupport 交叉一致。
- I3（编辑/小矛盾，低）：§7 L241 "the two PSQ-side RAW-fire port attributions ride **W4a**" 与同句后半 "the deferred re-query edge … is the parent's **W4b**" 及 ADR §20 reconciliation（W4b 拥有 PSQ RAW fire，W4a 仅 DTLB re-issue）矛盾——前半 "W4a" 为陈旧残留。

### J. LSQv2_LoadQueueRAR_SubBlock_Spec.md（219 行，已全读）

- J1（**内部矛盾，低-中**）：2026-11-26 ruling(b) 已删除 RAR `entries[i].lrq_idx`（§0 g-L13 bullet、§2 L78 struck row：association carried nowhere），但 **§7 多处仍把它当活字段**：L198 "RAR's keys are … `lq_idx`, `lrq_idx` and `released`"；L200 LOD-4 bullet "§2 gains the entries[i].lrq_idx row"；L203/L209 g-L13 行 "RAR's lrq_idx carries the association"。§7 delta/tombstone 未对齐 ruling(b)。
- J2（通过，机制审查）：registration = is_after(lq_idx, ld_wb_ptr)（有更老未完成 load 才注册）；born-released fold（Q-02(a) release-match 双臂 + Q-46(a) NC distinct state，never matchable）；deq_not_block = ¬is_before(ld_wb_ptr, lq_idx) 唯一正常释放律 + liveness gate + U-F28 strict bound（< depth）；violation query = younger ∧ released ∧ same-key ∧ same-tid ∧ ¬NC，age=lq_idx@LQIdW（H18 修 rob_idx 同值漏检）；per-lane parallel scan（G-37/Q-48，LoadPorts+1 读口）；park re-query（U-F12）；同周期闭合（U-070 非 park 臂依赖 L1D I9/P4 同周期单一 freshest view）。A15/B1 的 RAR 生命周期问题在此完全闭合：注册释放键 ld_wb_ptr，按序 dequeue 保证更老 load 查询时年轻注册必存活。
- J3（跨文件依赖）：U-070 非 park 臂的正确性依赖 L1DCache I9/P4（同周期同线单一 freshest view）——邻居前提，合理但属外部依赖。

### K. LSQv2_LoadQueueReplay_SubBlock_Spec.md（336 行，已全读）

- K1（**G1 确认，跨文件不一致，中-高**）：commit-gated 模型（2026-11-26）在 LRQ §3.3/§2（`committed`/`commit_priv`/`release_owed` 由 parent commit walk 写）、LoadUnit、StoreUnit 中为 operative："IO/device cflow is a candidate ONLY when entries[i].committed ∧ drain past sq_snap"，"commit mark subsumes the old ROB-head term … strictly stronger"。但 **Block §0 I11（L97）/§7 G-44（L742）仍写 ROB-head 模型**（"holds at the ROB head … completes and retires" + F04(d)）。LRQ 自身 §1.2 L65 rob_head 行亦残留 "candidate only when ROB head"（§3.3 已 supersede）。
- K2（陈旧 epoch 语言，低）：§1.1 tlbi_inv 行 L49 "the live level is that re-issue's generation tag only — stamped from the level at issue" 与 2026-11-26 stamp-removal（无 level/无 tag，serialization 取代）矛盾；§3.6/§1.3 已正确。L49 残留。
- K3（通过，机制审查）：10 值 cause 集 + wake 表（C_FF→data_ready、C_TM→hint pulse Q-09(a)、C_MA→st_addr_ready+mdp_wakeup bundle、C_ST→drain@sq_snap、C_SMF→drain∨visibility、C_SO→rob_head、C_RAR→¬rar_full∨become-oldest、C_RAW→¬raw_full∨visibility、C_DM unblocked）；block_ref liveness gate（sq_snap 豁免）；banked selection U-010（global alloc/per-bank select，跨 bank age 不比较——明示接受）；scheduled/pass_in_flight writer pair（no-double-in-flight）；echo holds（G-16/G-41/G-48）；free ownership C-G06；breaker G-59/G-63/U-013（one-firing-per-jam R1 M-6）；selection-visibility rule（2026-11-23）；partial accept（2026-11-25）。内部及交叉一致。
- K4（性能/硬件观察）：banked selection 接受跨 bank 年龄倒置；LRQSize=120 共享无 per-thread floor（单线程可占满池）；breaker 为罕见路径 squash（病态 ring 的性能代价）。
- K5（liveness 依赖）：§3.8 C_ST/C_SMF post-commit-drain 腿依赖 PSQ §3.6 证明（U-019 已 discharge）——诚实声明。

### L. LSQv2_LSQParentCL_SubBlock_Spec.md（390 行，核心 §1.2/§3.1–3.7/§4.2 已读）

- L1（**D2 确认，三方不一致，中-高**）：ADR 0045（L1D-owned Sbuffer、absorb-completion）——PSQ §3.5 L290 称 `has_stores_to_wb = SQ-not-empty OR Sbuffer-not-empty`，sbuf_empty "joins at the parent"、"now mandatory"；但 **Parent §3.4 聚合仅 `state_stores_to_wb > 0`，无 sbuf_empty 项；§5 L323 "No Sbuffer … drain is direct PA, TB-served"**；Block §1/§3.7 称 Sbuffer 为 PL2 future work；L1DCache spec 已 accept ADR 0045。PSQ 点名的 "fence 越过 buffered writes" 危险在 Parent 发布的 has_stores_to_wb 中未被覆盖。Block/Parent 未对齐 ADR 0045。
- L2（通过，机制审查）：admission 合取（running avail、head-priority wait-behind U-002、global park U-031(d)）；fan-out mark-and-drain（range/membership 行 + owner filter）；publication 表（六 frontier + psq_cmt_ptr/psq_resv_ptr + rob_head + sc_verdict_pending + nc_sc_held_dests + sq_empty PAR-5 + mb_free_count）；arbiter（RAW>RAR、covered-window U-036(a)、RAR×RAR oldest U-129(a)、breaker class G-63）；NSQ（all-store、per-owner RR promotion、NSQSize=VSQSize 推导）；Q-5′ pending table（lq_idx-keyed、squash clear 7c、replay-free kill point 8）；recovery 一周期 mark（G-42，three-face C-E29）。内部及与子块交叉一致。
- L3（B4 解决）：VLQ §4.3 三周期叙述由 Parent §4.2 three-face convention 调和（mark cycle 写 ⇒ 次周期 visible-clear ⇒ 再次周期 re-admission）。
- L4（自包含性，扩展 F3）：Parent §3.4 nc_sc_held_dests + skip-and-release（2026-11-26）依赖 Commit §3.4 step 3（REQUIRED FOR LSQ V2）——邻居义务，未列入 Block §9 七项清单。
- L5（编辑，低）：W-table census 散文极繁（60 行、多次修订、W30 retired 但计数叙述 "unchanged at 57"→58→60），声称穷尽但难核对。

### M. LSQv2_StoreSetCL_SubBlock_Spec.md（277 行，核心 §0/§1/§3.1–3.5 已读）

- M1（通过，机制审查）：SSIT（PC→SSID+strict）/LFST（SSID→2 slot，D1）/storeList（VSQSize，per-uop vsq_id，pc resolver 字段）；check_inst 组合 dispatch；alloc_store dispatch 写 LFST（从 execute 移来）；violation per-PRESENTED-payload 训练 + store_vsq_id→store_pc resolver（§3.2#0，第三处 rob_idx→vsq_id re-key）；strict set rule（D4+D5：merge 前读 OLD 内容，both-valid-same-ssid 才 set，否则 clear）；clear_lfst 三边（squash/free_store/translation）均 identity-guard 非 execution-gate（V2-F3）；LFST alloc-pointer repair（D1/J3）；replay resurrect（W34，identity-guarded）；CSR-gated vector LFST（g-9，bit9 0x5C2 reset0，per-uop 非 per-cflow）。内部及与 Block/Parent/RAW/StoreUnit 交叉一致。
- M2（独立声明）：§0/§3.6 引 `docs/reviews/review_2026-08-31-lrsc-storeset-effectiveness.md` 为验收基线——本评审未读该文件（保持独立）；验收目标（violations 1007/963→near0）为性能声明，未在本评审验证。
- M3（性能观察）：SSIT 1024 direct-mapped + LFST 64×2 + storeList 128；strict decay 8192、clear period 250000（gem5 MDU 来源）；predictor 为性能-only，正确性由 RAW/RAR 兜底——架构合理。

### N. LSQv2_VectorLSQ_SubBlock_Spec.md（284 行，核心 §2/§3.1/§3.5/§3.6 已读）

- N1（**homing 缺口 + 引用不一致，中；B3/G6 升级**）：load-trap vstart 公式无规范 home。VectorLSQ §3.5 #3（被 VLQ §3.2#2 / LoadUnit §3.1a#1 引用）写 `vstart = chunk_idx·(VLEN/SEW)`（**store** 形式，Grill 4(a) 去 +elem）；但 VLQ/LoadUnit 写 `+ elem` 并引用该节。load-trap 应保留 fault-element 精度（Block §6.4a step5 "the load trap's keeps faulting-element precision … not stated here"），其公式（chunk_base+elem）与**计算 owner** 均无文件明确陈述：VSQ §3.2#3 拥有 store vstart 且称 "no other structure computes vstart"；MB §3.4#7 推给 "parent/commit rules"；Block §6.4a step5 不陈述。自包含性缺口。
- N2（通过）：flowNum 每模式 per-uop VLEN/EEW；UNIT_STRIDE_WHOLE EEW=64 domain（VEC-1）；natural-alignment 不变量 ⇒ cflow_count ≤ flows ≤ nsLsElem；nf=0 segment-kind hard raise（R6/M-14(b)）；zero-participation vacuous completion（R2）；IQ-entry lifetime（SQ-Q19，per-uop 2026-11-22）；§3.6 VectorLSQ 不完成 uops（observational）。内部一致。
- N3（编辑，低）：signal-only 引为 "ADR §20 G-02(a)"（L162）——同 F2 误引。