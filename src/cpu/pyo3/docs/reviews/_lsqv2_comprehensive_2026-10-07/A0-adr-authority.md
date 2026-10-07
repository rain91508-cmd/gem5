# A0 — ADR 0043 权威性 / 自一致性 / 前置一致性评审（权威裁决清单）

- **Agent**：Analyzer（Phase 1，只读）
- **日期**：2026-10-07
- **对象**：`src/cpu/pyo3/docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`（实际 238 行，Status 行自述 237）
- **基线**：`eabc1d9e62`（干净）；本次未新增/修改除本文件外的任何仓库文件
- **用途**：供其余并行分析 agent 作为**逐条核对基准**。本文件不裁决改法，只给出「哪一条裁决存在、落在哪、能不能被客观判定、以哪一节为准」。

---

## 0. 一句话结论

ADR 0043 是**LSQv2 的唯一最高权威**，其机制内核（cflow / 自由表 PSQ / ORB / NSQ / VLQ / LRQ / VSQ-id 前沿 / D-1=B+R1–R3）**自洽且已被 15 份 `LSQv2_*` 规格正确落地**；但 **ADR 0043 作为「可逐条核对的权威清单」是失效的**：

1. 它自述的 **Q1–Q40 在 ADR 本体与 CONTEXT.md 中都不存在可枚举清单**（ADR 正文只出现 11 个 Q 号，CONTEXT.md 只有 8 个：Q6/Q7/Q12/Q13/Q14/Q21/Q26/Q30；全 `docs/` 树缺 Q17–Q20、Q22–Q24）；
2. 它自述的 **36 个 open flag 无法在 ADR 内被枚举**（ADR 正文 53 个 `g-*` 标识，无一处标注 open/closed 状态，且 `36+15+3=54 ≠ 55`）；
3. 它**至少 4 处正文与它自己的后续节/已落地规格矛盾**，且**未加 supersede 标记**（最严重：UnalignQueue —— §7/§11/§14 G-13 仍描述 UQ 存在，§15 R4 已删除 UQ，ADR 从不标注 G-13 被取代；§13 R5 的 "stored VA" 与 §14 G-6 的 "squash+refetch" 并存且 G-6 要求的改写从未落地）。

⇒ **"ZERO OPEN FLAGS / ALL SECTIONS APPLIED" 为真（对规格集而言），但 "ADR 0043 本身可被当作核对基准" 为假。** 下游 agent 若直接拿 ADR 0043 正文逐条核对，会在至少 4 处与已落地规格冲突。

---

## 1. 方法

- 主对象分块全文读取（4 次 Read，覆盖 1–238 行）。
- 交叉核对：`CONTEXT.md`（分块全文 1–826 行）、三份 plan-set（Rev S3 / spec-set / v2）、8 份前置 ADR（0042 / 0041 / 0035 / 0034 / 0027 / 0024 / 0020 / 0021）。
- 标识枚举：WSL `grep -o` 对 ADR / CONTEXT / plans / reviews 做 ID 频次与差集统计（不读 15 份规格全文，仅做单点 grep 以消歧）。
- 分级：**B** = 会导向错误实现；**M** = 会误导（可导致错误理解/重复劳动）；**m** = 表述瑕疵。

---

## 2. 权威裁决清单（原子条目）

**列含义**
- **落地规格文件与章节**：ADR 原文指名（`Apply:` / 正文点名）则照录；ADR 未指名则标 `【ADR 未指名 normative home】`。
- **客观判定**：`✅` 可客观判定（存在具名信号/参数/状态位/常量/公式/时序约束可被 grep）；`⚠️` 半可判定（主体可 grep，但策略量词/取值未定）；`❌` 不可客观判定（仅文字承诺）。

### §1 分层与几何（5 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §1.1 | 分层 = instruction → LMUL uops(decode) → flows(静态) → cflows(运行时) | Block §0/§4；VectorLSQ §3.1 | ✅ | `flowNum` 公式、`numLsElem`→`nsLsElem` 可 grep |
| §1.2 | cflow = 一个 vector-store uop 中落入**同一 64B line** 的全部活跃字节，按 dcache bank 合并 | PSQ §1/§3；StoreUnit §3.1a | ✅ | banks=VLENB、bankaddr=`log2(64/VLENB)` 位可 grep |
| §1.3 | bank 几何：banks = VLENB（16/32/64 @ VLEN=128/256/512）；buffer byte n 硬对齐 bank n；**一 cflow 一 beat**；同 bank 不同 bankaddr 冲突**分裂**新 cflow | Block §2；PSQ §1.2 | ✅ | 三个常量取值可 grep |
| §1.4 | 最坏 cflows/uop = flow count（dispatch 最坏保留仍是真上界） | Block §2.6；VSQ §1.2 | ✅ | `nsLsElem = flowNum(...)` 可 grep |
| §1.5 | load 侧对称：Vector-LDU 把活跃 flow 合并为 cflow（一翻译一 beat；64B line 不跨 4K 页），回程 beat 经反向 bank map 散射进 MergeBuffer | LoadUnit §1/§3；MergeBuffer §3 | ✅ | 反向 bank map / `mb_link` 可 grep |

**§1 操作数交付（B-6 fix，cflow 形态）**

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §1.6 | `execute_vec_load`/`execute_vec_store` 携带 `base_vaddr`、`stride`(signed,STRIDED)、`idx_operand[≤VLEN]`(INDEXED)、`vma_mask[VLEN]` beside `old_vd`，由 **ReadOperand (Phase A)** 读 | Block §3.5(a)；LoadUnit §1.1；StoreUnit §1.2 | ✅ | 五个具名字段可 grep |
| §1.7 | VectorLSQ **永不读寄存器**、dispatch 不携带寻址用寄存器值；重放的 cflow 从 **LRQ entry 的已解析地址（line + bank map）** 重翻译，操作数组永不重读 | VectorLSQ §1；LoadUnit §2 | ✅ | LRQ entry 字段 + "operand group is never re-read" 可 grep |

### §2 PSQ 自由表 / 预留 / STA 释放（7 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §2.1 | PSQ 自由表管理；dispatch 按最坏 `nsLsElem` 递减计数器；STA 计算 cflow 后释放 `nsLsElem − psLsElem`；STA 时按 cflow 分配实体条目 | PSQ §2/§3.2；StoreUnit §1.2 | ✅ | `free_credits` 四个 mutator + 算术可 grep（PSQ §3.0） |
| §2.2 | 每个 uop 在 dispatch 分配 **一个 VSQ entry**，按序 | VSQ §1.2/§3.2 | ✅ | `enq_alloc` 一行一 entry 可 grep |
| §2.3 | **ORB 容量只服务于 dispatch→STA 窗口（常量，与 PSQSize 无关）** | 【ADR 未指名 normative home】 | ❌ **且自相矛盾** | §17 定 `ORBSize = PSQSize/4` —— 与"独立于 PSQSize"直接冲突（见 §D.6） |
| §2.4 | masked-off / skipped flow **不分配任何东西**；born-`vec_inactive` 约定删除；load 侧对称（无 cflow、无 LRQ entry） | PSQ §3.2；LRQ §1.1；MergeBuffer §3.2 | ✅ | "no entry exists" 可 grep；`vec_inactive` 全集合应为 0 |
| §2.5 | `dest_vec_reg` 搭 MergeBuffer `alloc_slot` payload（B-5）；`reg_offset` 作废（一 uop 恰写一 VLEN 寄存器） | MergeBuffer §1.2/§3 | ✅ | payload 字段可 grep |
| §2.6 | STD 交付节奏 = `VStoreDataPorts`，Block §2 具名上界 `VStdEntries`（一 in-flight vector store uop 一个） | Block §2.2；StoreUnit §3.5 | ✅ | 两个常量可 grep |
| §2.7 | VectorLSQ uop 表由 Block §2 参数界定，准入并入 W1 预留回执，**在 loop-end ∧ all-STA-acked 释放** | VectorLSQ §2；parent W1 | ✅ | 释放条件可 grep（**但与 plan D-5 差一项 "∧ STD arrival"，见 §H.3**） |

### §2a 排空顺序（4 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §2a.1 | cflow 按 **VSQ 程序序**排空；同一 VSQ entry 内最多 K 个 beat 同时在飞（K = `DcacheWritePorts`） | PSQ §3.5 | ✅ | K 绑定具名参数 |
| §2a.2 | VSQ entry 仅在**整条 cflow 链表 drained ∧ freed ∧ ORB 空**时 retire/free | PSQ §3.5；VSQ §3.2 | ✅ | 三合取可 grep |
| §2a.3 | `storesInFlight` 计数 **已分配 cflow 条目**，非已预留信用 | PSQ §2/§8 | ✅ | 计数对象可 grep |
| §2a.4 | I4 在 **uop 粒度**成立（无 store 在其 VSQ entry 于 ROB head 变为非推测前离开 LSQ） | Block I4；VSQ §3.2 | ✅ | 不变量条目可 grep |

### §3 转发年龄（2 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §3.1 | 转发最年轻匹配用 **VSQ-id 预计算年龄矩阵**；每个 PSQ entry 携带 VSQ id | PSQ §1.2/§3.3 | ✅ | `age_matrix` / `vsq_id` 字段可 grep |
| §3.2 | 同一 VSQ 的 entry 链表化；VSQ entry 持有链表头（供整 uop 释放等事件用） | PSQ §1.2；VSQ §1.2 | ✅ | link head 字段可 grep |

### §4 统一键 + intra-uop guard（5 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §4.1 | 每个 PSQ entry 呈现统一转发键 `{line PA (64B), 64-bit byte-present bitmap}` | PSQ §3.3；LQSupport §1.1a | ✅ | 两字段可 grep |
| §4.2 | 覆盖判定 = 请求字节集 ⊆ entry bitmap；**单 entry** 最年轻匹配；**不跨 entry 合并** | PSQ §3.3 | ✅ | 单 entry 约束可 grep |
| §4.3 | 未覆盖（含同一 uop 的两个 cflow）→ `C_SMF`，wake on promote-or-drain | LoadUnit §3.4；Replay §2 | ✅ | `C_SMF` cause 行可 grep（后被 §14 G-8 改写为 drain∨visibility） |
| §4.4 | RAW 在 **line 粒度**，每 cflow 一个 payload slot（保守，XS §7.3 parity，折叠 F-59/F-60 的 per-fragment slot） | RAW §3.3 | ✅ | slot 数与键可 grep |
| §4.5 | **intra-uop match guard**：cflow-vs-cflow 匹配要求 line 匹配 ∧ bitmap 重叠 ∧ **不同 VSQ uop**；取代 v1 AMO self-skip / HD-2 / C-1 转发半 | PSQ §3.3 + RAW §3.3（**§14 G-5 收窄为 match-site-only**） | ✅ | guard 谓词可 grep；**站点集合以 §14 G-5 为准** |

### §5 ORB（7 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §5.1 | ORB = PSQ 的智能扩展：自由表 + 链表，per-thread，**年龄有序** | PSQ §1.2/§3.6 | ✅ | 链表/顺序可 grep |
| §5.2 | 缺地址或缺数据的 entry **倾向留下**；oldest-**best** entry promote 进 PSQ | PSQ §3.6 | ⚠️ | "prefer"/"best" 无定义排序函数，无法客观判定策略 |
| §5.3 | 新 issue 可把 PSQ 最年轻 entry 换入 ORB（PSQ 保留 youngest 记录）；"移动保持 PSQ 处于 best use" | PSQ §3.6 | ⚠️ | "best use" 不可判定 |
| §5.4 | **允许完全双向 swap，含驱逐 addr-ready entry**；正确性唯一支柱是 **visibility frontier**（addr-ready 前沿不越过任何 cflow 在真实 PSQ 外的 VSQ entry） | PSQ §3.6；parent §3.4 | ✅ | frontier 谓词可 grep |
| §5.5 | **reader-guard**：目标 entry 有九个 reader 站点中任一同 cycle 在飞则 swap stall | PSQ §3.6（§16 g-PE：PSQ-internal，不发布） | ⚠️ | **ADR 从未枚举"九个站点"**；若规格未枚举则不可判定 |
| §5.6 | free counter 初值 = **PSQ + ORB 条目数** | PSQ §2（`PSQSize + ORBSize`） | ✅ | 常量可 grep |
| §5.7 | ORB entry **永不转发、永不翻译** | PSQ §3.6/§8 | ✅ | 可 grep 断言（PSQ:261 有测试） |

### §6 NSQ（4 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §6.1 | NSQ **仅 vector**：信用不足时 vector store 的 STA/STD 半停在 NSQ；scalar store 在其独立 scalar IQ stall | VSQ §1.2；parent §3.1 | ✅ | "NSQ vector-only" 可 grep（§19 g-7 复用此律） |
| §6.2 | 提升按 **VSQ 序**，当计数器覆盖 head uop 最坏情况时；STA+STD 半**一起**提升 | NSQ §2/§3；parent §3.1 | ✅ | 提升条件可 grep |
| §6.3 | **VLD-NSQ 已 WITHDRAWN**（load 侧无需 NSQ） | Block §0/§4；LoadUnit §0 | ✅ | "withdrawn" 可 grep；全集合不应有 VLD-NSQ |
| §6.4 | dispatch 的 vector-store 背压 = **VSQ full OR NSQ full** | parent §3.1 | ✅ | 二合取可 grep |

### §6a load 侧重设计（5 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §6a.1 | **VLQ = per-uop 账本**（镜像 VSQ）：dispatch 一 entry，uop 完成释放；作废 per-flow 范围预留与 whole-range marking；关闭 A-2 与 B-13 | VLQ §1/§3.5 | ✅ | per-uop 粒度可 grep |
| §6a.2 | **LRQ = load 侧 per-cflow 物理结构**：每个 load cflow（scalar 或 vector）在 **generation** 分配一 entry，完成时释放，乱序；重放复用同 entry + cause；RAR registration 挂在 entry 上；**LRQ-full 在源端 stall generation**；无 load NSQ / 无 load ORB；`LRQSize` 独立（**I12 `LRQ==VLQ` 被 supersede**）；scalar 均匀 1 flow=1 cflow=1 LRQ entry | LRQ §1.1/§2；LoadUnit §1.2 | ✅ | `generation_alloc` / `LRQSize` / I12 supersede 可 grep |
| §6a.3 | load 提交镜像 R1–R3：ROB head 处 per-uop MergeBuffer 写回；parked/failing uop 挂住 entry；load 自身 fault 或 vleff 的 vl 截断承担 R2/R3 角色 | MergeBuffer §3.2；VLQ §3.5 | ✅ | 可 grep；但 "Spike VI_LD leaves vd[0..i-1] dirty" 属文字承诺 |
| §6a.4 | MDP/顺序门是 **per-uop**（ss_dep/C_MA，`block_ref` = 预测的 VSQ entry，C_SO，C_ST）：uop 的整个 cflow generation 被门控 | LoadUnit §1.1/§3；parent W3 | ✅ | per-uop 门可 grep |
| §6a.5 | MergeBuffer **形状不变**：一 uop 一 slot、per-element byte bitmap；cflow 回程 beat 经反向 bank map 写字节；重发 cflow 幂等重写；exec-context call 搭 uop 级 execute call | MergeBuffer §1/§3 | ✅ | 形状字段可 grep |

### §7 单地址 / UnalignQueue / vector 未对齐（3 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §7.1 | PSQ entry **一个地址**（XS 式；删除 v1 槽内 `paddr2`/`cross`） | PSQ §1.2；StoreUnit §2 | ✅ | `paddr2`/`cross` 全集合应为 0 |
| §7.2 | **UnalignQueue 只服务 SCALAR 跨页 store**（ADR 原文 "cross-page"） | 【ADR 指名：StoreUnit §2/§3.6、PSQ §2/§3.5、Block §0/§4/§11】 | ❌ **已被 §15 R4 删除，ADR 未标注** | 全 15 份规格 `grep UnalignQueue` = **0 命中**；ADR §7/§11 正文仍描述其存在 |
| §7.3 | **vector 未对齐不支持**：元素/flow 未按 EEW 自然对齐即 raise address-misaligned（s0 对齐检查增 vector 项）；supersede F-61 合并规则与 F-62 `memory_type2` 修法 | LoadUnit §3.1；StoreUnit §3.1 | ✅ | 具名 fault + s0 vector term 可 grep（StoreUnit:19 已落地） |

### §7a 命名（1 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §7a.1 | `nsLsElem`(non-scheduling) = dispatch 静态最坏信用预留；`psLsElem`(post-scheduling) = STA 时实际分配数；E4a payload、准入检查、计数器算术在 Gate 2 换名 | 全集合（Gate-2 机械重命名） | ✅ | 全集合 `grep numLsElem` 应为 0（除历史引用） |

### §8 向量提交 D-1=B + R1/R2/R3（7 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §8.1 | **D-1=B**：一个 vector **instruction** 一个 ROB entry（XS parity）；D-1=A（per-uop）被拒（≤8× ROB） | Block §2/§6；ROB/parent | ✅ | `rob_idx` 共享可 grep |
| §8.2 | **R1 head-early per-uop drain**：ROB head 处每个 EXECUTED uop 的 VSQ entry 立即 retire 并 drain，释放 PSQ 信用；这是关闭 B-3 死锁的活性机制 | VSQ §3.2；PSQ §3.5；parent §3.4 | ✅ | retire/drain 事件可 grep；**"executed" 定义以 §13 R1-AMENDED 为准** |
| §8.3 | **R2 drain-then-trap**：后发 fault 的 uop 等所有更老兄弟 uop 的 cflow drain 完才 trap，`vstart = uop_idx·(VLEN/EEW) + elem` | VSQ §3.2（§17 g-13：VSQ head walk 拥有之） | ✅ | 公式可 grep；`elem` 来源以 §17 g-13 为准 |
| §8.4 | **R3 post-vstart cancel**：fault 取消更年轻兄弟的 VSQ entry 与未 drain 的 cflow；从 `vstart` 重执行时完全低于 vstart 的 uop 作 no-access no-op | VSQ §3.3；parent W13 | ✅ | 取消边界可 grep |
| §8.5 | **vstart 三例语义**：(1) redirect/RAW-nuke ⇒ vstart=0（可断言）；(2) trap-resume ⇒ 即 R2/R3 机制；(3) 中断 ⇒ drain-then-interrupt | VSQ §3.2/§3.3；LoadUnit §3 | ✅ | 三例可 grep；"assertable" 需有断言测试 |
| §8.6 | **STD 路由**：STD 保持 uop 粒度（`vstd[uop]` latch）；per-cflow `write_data` 循环按 STA 计算的 element→cflow map 路由；ORB entry 自带数据字节；**STD-before-STA** 的早期 STD 数据暂存在 ORB 的 data-only entry | StoreUnit §3.5；PSQ §3.7 | ✅ | `write_data` 路由 + ORB data-only entry 可 grep |
| §8.7 | **"head 处部分 drain 不安全" 的主张被驳回**（I4 下 ROB head 指令不会被更年轻路径事件 squash） | Block I4 / §6 | ✅ | 驳回条目可 grep |

### §9 StoreSet / LFST（1 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §9.1 | vector store **得到 LFST entry**（反转原 no-vector-MDP 立场），**CSR-gated**；entry 是 **per-uop**（非 per-cflow，SSIT 是 PC 索引）；vector-load SSIT 查询/训练仍在 instruction PC；正确性由 per-cflow RAW 兜底，LFST 仅性能 | StoreSetCL §1.1/§5；Block §2.3 | ✅（**CSR 名/位以 §18 g-9 为准**） | §18 g-9 定 `slvpredctl`(0x5C2) bit 9 `VEC_LFST_ENABLE`，reset 0 |

### §10 aq/rl/FENCE + AMO（11 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §10.1 | **VSQ-only barrier placeholder**（supersede ADR 0041 的 PSQ-slot 形状）：FENCE / aq-load anchor 只占 VSQ entry —— 无 PSQ slot、无信用、永不进 NSQ/ORB | VSQ §1.1/§3.6；parent §2 | ✅ | "VSQ-only placeholder" 可 grep；`fence_store` bit 应为 0 |
| §10.2 | 六条伴随规则：`barrier_processed` 在 VSQ ctrl；addr-ready 前沿在 `barrier ∧ ¬processed` 处 hold；visibility 前沿增 barrier 子句；drain gate 按 VSQ flag hold/skip（processed barrier 带其 `rob_idx` retire，无 pop）；H1 no-op-pop 类丢失 barrier 类；placeholder 是 **scalar-only** | VSQ §3.6/§5；parent §3.4 | ✅ | 六个具名点可 grep |
| §10.3 | rl-store / aq-AMO **保留真实 PSQ entry**（一 cflow） | PSQ §1.2；StoreUnit §3 | ✅ | 可 grep |
| §10.4 | **VSQ-id 排序前沿**：`st_addr_ready` / `drain` / `visibility` 是 parent 发布的 VSQ-id 前缀指针；`sq_snap` 成为 VSQ id；`C_ST/C_SMF/C_MA/AMO-DRAIN` 算术 = `is_not_before(frontier, sq_snap)` | parent §3.4；VSQ §1.2 | ✅ | 三个指针名 + 谓词可 grep（**`sq_snap` 取值点以 §12 R1 为准**） |
| §10.5 | **AMO-DRAIN，scope = AMO+LR+SC**：atomic 的 load half 在 dispatch 由 frozen `is_atomic` 派生 `aq_class`，复用现有 `C_ST` cause 等 `drain_frontier ≥ sq_snap`；通过时转发窗口构造性为空；RMW hook 只 fire 一次 | LoadUnit §1.1/§3.9；RAW §3.3 | ✅ | `aq_class` + cause 可 grep |
| §10.6 | NC/MMIO atomic **不 drain-gate，而是 fault**（C-8）：谓词 `¬isCacheable(memory_type)`；load half 以 access-fault 完成，store half 走 `write_addr(has_exception=True)` + no-op drain；LR/SC 同 | LoadUnit §3；StoreUnit §3 | ✅ | 谓词具名可 grep |
| §10.7 | **C-2 RMW hook**：LoadUnit §1.2 增内部 `amo_old_value(sq_phys_idx, data, size)`，在完成中的 `is_amo_half` cflow 的最终 completion fire（与 `set_reservation` 同纪律）；StoreUnit 持 `amo_rec[sq_phys_idx]={rs2,amo_op,size,old,fired}`；pair 运输经 **Q-5′ dispatch-latched pending table**（key `lq_idx`） | LoadUnit §1.2；StoreUnit §3.3；parent W1 | ✅ | 具名 call + 表可 grep |
| §10.8 | **C-3 single-write**：`is_atomic` slot 的 STD accept **不调用** PSQ `write_data`；RMW 结果是该 slot 唯一数据写（PSQ §3.2 双写硬断言构造性成立） | PSQ §3.2；StoreUnit §3.3 | ✅ | "does NOT call" 可 grep |
| §10.9 | **C-4 由 R1 作废**：retire-but-never-`committed` 挂死由 R1 的 executed-gated per-uop retire 关闭 | VSQ §3.2 | ✅ | 可 grep |
| §10.10 | **C-9 misaligned AMO raise**：AMO/SC 地址未按 size(2/4/8B) 对齐 → `FaultInfo(addr_misaligned)`，无 fragment split、无二次翻译 | LoadUnit §3.1；StoreUnit §3.1 | ✅ | 具名 fault 可 grep |
| §10.11 | **C-10 原子翻译命令类**：`translate_req.is_load` 变三值 `ld`/`st`/`atom_w`（XS `TlbCmd.atom_write` parity，非 LR 原子），属 DTLBProbeCL E2 addendum | DTLBProbeCL E2；StoreUnit §1.2 | ✅ | 三值枚举可 grep（StoreUnit:66/116 已落地） |
| §10.12 | **Retention package**：XS 的 blanket NoSpec+BlockBack **被拒**；保留 per-instruction aq/rl 标记 + placeholder + ROB-head aq-disable 时序；placeholder VSQ entry 携带 anchor 的 `rob_idx`（aq-load anchor 共享 load 的）；squash fan-out 增 LoadUnit/StoreUnit 行（rsv clear via rob_idx 边界）；C-6（SC 判决 = `valid ∧ same-line ∧ LR-older`）与 C-7（`sc_eval` armed-intent，在 `sc_rec.valid ∧ addrValid` 下轮询）不变 | parent §2/§8；LoadUnit §3.4；StoreUnit §3.4 | ⚠️ | 主体可 grep；**"younger loads held longer; Q-8 absorbs"（性能承诺）不可判定** |

### §11 v1 遗留收尾（11 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §11.1 | **TLBI stale-on-entry + epoch**：stale 标记住在 LRQ（load cflow）/ PSQ+ORB（store cflow）entry 上；两个前沿在 stale entry 处 hold；per-entry 重翻译；翻译响应带 epoch stamp（ADR 0022 tag + epoch）；`tlbi_sync_comp` = 三结构零 stale | LRQ §2；PSQ §3.9；parent §3.4 | ✅ | `stale_epoch` / `tlbi_sync_comp` 可 grep（**`tlb_walk_done` 拆分以 §14 G-7 为准**） |
| §11.2 | **违规寄存器 = class-pending bits**：一 payload 寄存器 + RAW/RAR 两个 class-pending bit；detector 从不丢弃自身检测；同类重试仅在其窗口被覆盖时丢弃（RAW 总是；RAR 仅 vs 更老或相等 pending anchor）；StoreSet 按 PRESENTED payload 训练 | parent §3.4/§8；RAW/RAR §3 | ✅ | 两个 bit 名可 grep |
| §11.3 | **addressed CBO 是真实 PSQ entry**：cbo.zero = 真实零字节 cflow；clean/flush/inval = 真实 entry + whole-line bitmap + 无数据字节，drain 发 maintenance action；**FENCE 与 CBO 永不同一 VSQ entry**（dual-class 编码消解）；addressless 操作仍 VSQ-only | PSQ §1.2/§3.5；VSQ §1.1 | ✅ | 可 grep；`fence_store` bit 应为 0 |
| §11.4 | **scalar misaligned：line 内原生、跨 line 用 UnalignQueue**（refine Q15 note；supersede `paddr2`） | 【ADR 指名 StoreUnit §2/§3.6、PSQ §2/§3.5】 | ❌ **已被 §15 R4 取代，ADR 未标注** | 与 §7.2 同：规格中 UQ = 0 命中 |
| §11.5 | **store 准入 = credit edge + NSQ slack**：VSQ-free ∧ (credits ≥ `nsLsElem` ∨ NSQ-slot-free)；信用在准入同一边检查并扣除；`psLsElem ≤ nsLsElem` ⇒ 空闲表永不为负 | parent §3.1 | ✅ | 合取式可 grep |
| §11.6 | **cflow 翻译 Nack = entry-driven retry**：Nacked cflow 的标记留在 PSQ/ORB entry 上并自行驱动重翻译；VectorLSQ uop record 在 loop end 释放 —— entry 是重试生产者 | PSQ §3.9；parent W4a（§16 g-16） | ✅ | `W4a` 行可 grep |
| §11.7 | **`fu_early_complete` = entry-deduped 补偿**：每次 early 恰一次真实完成补偿，由 LRQ entry 去重（`early_fired` bit）；在最终 completion 或 kill 时 fire；重放不重 early；NC cflow 永不 probe | LoadUnit §3；LRQ §1.3 | ✅ | `early_fired` 可 grep |
| §11.8 | **信用计量化 sizing**：正确性约束只有 per-uop 界（`PSQCredits = PSQ+ORB ≥ MaxFlowNum`；`LRQ ≥ MaxFlowNum`；`MB ≥ 8`）；**无 instruction 级 PSQ 约束**；RAR/RAW 是吞吐旋钮（硬规则 ≥2） | Block §2.2/§2.6 | ✅ | 四个不等式可 grep |
| §11.9 | **parent 状态发布表（Q38）**：`rob_head`（`C_SO` wake）、`tlb_walk_done`、`mb_free_count` 加入；**`st_data_ready_vec` 被 RETIRED**（唯一消费者被 Q21 per-uop gate 取代） | parent §3.4 | ✅ | `st_data_ready_vec` 全集合应为 0（**但 §16 g-L11 引入 `data_ready_frontier` 承担同功能，见 §D.7**） |
| §11.10 | **exec-context call 批准（B-4）**：`vec_exec_context(tid, mb_index, vma_mask, old_vd)` 与 `execute_vec_load` 同发；MB slot 增 mask/has_mask；完成计数 `[vstart, min(vl, vl_eff)) ∩ mask` | MergeBuffer §1.2/§3.2；LoadUnit §1.1 | ✅ | 签名 + 计数区间可 grep |
| §11.11 | **per-uop `create_vec_load`（Q40）**：uop k 的 `create_vec_load` 在 **uop k 的 bitmap 填满时** fire（非整个 instruction 完成）；scoreboard ready-bit 是 per-uop-destination；vstart-resume 中低于 vstart 的 uop 以 no-access 语义重发 | MergeBuffer §3.2；LoadUnit §3 | ✅ | per-uop 触发条件可 grep（**"re-write vs skip" 以 §16 g-V6 为准：SKIP**） |

### §12 Gate-2 裁决 R1–R4（4 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §12.R1 | **`sq_snap` = 指令 dispatch 位置的 VSQ 分配前沿，且在该指令自身 SQ/LQ 半预留之前取** ⇒ (a) AMO 自身 SQ half 落在 `vsq_id ≥ sq_snap`，`C_ST` 只等严格更老 store，**无环**；(b) 转发窗口 `vsq_id < sq_snap` 构造性排除自身对（"provably empty" 被**证明**非断言）；(c) 普通 load 不变；(d) aq-load anchor 同理排除自身 placeholder | Block §3.5(a)/§6.3、LoadUnit §1.1/§3.9、VSQ §2/§3.2 | ✅ | 取值边可 grep；`sq_snap` 语义**以此条为准**（覆盖 §10.4 的字面） |
| §12.R2 | **PSQ 拥有 `PSQCredits`**：`free_credits` 住在 PSQ（init `PSQSize+ORBSize`）；parent 的 `state_psq_credits` FF **删除**，parent 组合读；所有 mutator 在 PSQ 侧（parent W1 `reserve_credits(−nsLsElem)`、StoreUnit STA 释放、PSQ drain free、cancel 增量搭现有 fan-out 行） | PSQ §2；parent §2/§3.1；LQSupport §1.1a | ✅ | `state_psq_credits` 全集合应为 0（PSQ:265 `test_credit_owner.py`） |
| §12.R3 | **LRQ entry 在 generation 分配**；s3 `enqueue` 边**只是重放重入队**（cause/`block_ref` 重写，`sched_index` 复用，永不二次分配）；"FreeList 空 ⇒ hard raise" 从 s3 移到 **generation**；多生成器竞争用 `free_count ≥ k`（k = 本 cycle 生成的 cflow 数，≤ `LoadPorts`）的原子组合预分配闭合 | LRQ §1.1/§2；LoadUnit §1.2 | ✅ | 分配边 + k 界可 grep（**handle 以 §14 R3-AMENDMENT 为准：`generation_alloc` 返回 `lrq_idx`**） |
| §12.R4 | **VSQ RETIRE 与 FREE 是两个具名事件**：RETIRE（R1 head walk，executed-gate）fire `set_can_wb`、推进 retire pointer、feed `stores_to_wb`/fence.i，entry **仍 allocated**；FREE/DEALLOC（链表 drained ∧ freed ∧ ORB 空）清 `allocated`、推进 dealloc pointer（= `state_deq_ptr`）、feed `vsq_free` 与 drain frontier | VSQ §3.2/§3.3；PSQ §3.8 | ✅ | 两个指针 + 两个事件可 grep（**no-aliasing 依据以 §14 R4-AMENDMENT 为准**） |

### §13 R5/R6 + R1 修订 + 活性（6 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §13.R5 | **visibility hold 统一**：load 的 RAW **registration 与 release** 都以 visibility 条件为键（更老 store 既非（PSQ-resident ∧ check-complete）也未 drained）；**subsumes addr-ready**（地址未知的 store 尚无 PSQ entry）；**store 的 RAW check 在进入 PSQ 时 fire**（直通 STA s1；ORB 路由则在 **promotion**） | RAW §3.3；StoreUnit §1.2；PSQ §3.6 | ✅ | 键条件可 grep（RAW:21 已验证） |
| §13.R1am | **R1 修订**：store **仅在其 cflow PSQ-resident ∧ RAW check 完成时 retire**（`set_can_wb` 增两个合取）；ORB-resident store **占住 ROB head** 直到 promote；更年轻 load 被程序序 hold，**无需独立 load retire-gate** | VSQ §3.2；parent §3.4 | ✅ | 两合取可 grep |
| §13.R5b | **row-6b park 被替换**：visibility 情形无 in-place s2 重查询循环（park 保留给 D-Cache 等待）；违规时 RAW nuke squash load（及更年轻），load **从其 LRQ entry 的 stored VA 重放** | LoadUnit §3.4/§3.5；RAW §2 | ❌ **与 §14 G-6 直接冲突，ADR 未改写** | §14 G-6 明令 "Reword ADR §13 R5"，改写从未落地（见 §D.4 / §E.2） |
| §13.R5c | **接受的成本**：ORB 的 ROB 释放收益被削弱（ORB-resident store 占住 head 直到 promote），以 PSQ drain 进展为界 | 【ADR 未指名 normative home】 | ⚠️ | 成本声明，无界定量；"bounded, provable" 由 §13 活性段主张但为**断言**（外部评审亦指出 liveness asserted not implied） |
| §13.R6 | **`vecMode = SEGMENT ∧ nf = 0` 是 hard-raise**（契约违规）；Spike 证据：`nf = v_nf()+1`，编码 0 ⇒ 1 field ⇒ non-segment | VectorLSQ §3.1 #1 | ✅ | hard-raise 断言可 grep |
| §13.LIV | **活性不变量**：(1) ORB 无 D-Cache 接口，只能经 promote 达内存；(2) promote-oldest/evict-youngest 保证 PSQ 持有最老 in-flight cflow ⇒ 单调无死锁；起始由 "PSQ 先填满才 ORB 溢出（信用最多准入 `PSQSize`）" 保证 | PSQ §3.5/§3.6；VSQ §3.2 | ⚠️ | (1) 可 grep（PSQ:261 断言无 `dcache_store_pa_req`）；(2) "monotone; no deadlock" 是**断言**，无形式化界 |

### §14 G-1…G-13 + 5 条修订（18 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §14.G-1 | **第三个 `raw-check-complete` fire 站点**：PSQ §3.9 的 fresh epoch-stamped 结果处理器**同时** fire RAW slot（`store_addr_writeback`），带新 epoch，**取代**（非重复）TLBI 前的 slot，**once per (cflow, epoch)**；事实定义为 "check 达结果 **或 vacuous**"（`has_exception`/NC store 的 check 平凡完成） | PSQ §3.9；RAW §3.3 | ✅ | 站点 + epoch 键可 grep |
| §14.G-1am | **G-1 修订**：PSQ 无 `rob_idx`（PSQ 内 0 命中），无法填 RAW 的 age 比较载荷；**推荐 (b) 把该 fire 站点的 age 比较重键到 `vsq_id`**（载荷中已有） | RAW §3.3；PSQ §3.9 | ✅ | "pick one, stated in both files" —— 可 grep 二选一是否被选定（**ADR 只 "recommend"，未 RULED ⇒ 见 §C**） |
| §14.G-2 | **第五冻结扩展 E5**：`StoreToDCacheReq` 增 `VLENB`-wide beat 数据字段 + per-byte bank-address map；D-Cache 读/写数据宽度对齐 `VLEN`（`LoadToDCacheReq` 对称）；冻结面由 E1–E4 升为 **E1–E5** | D-Cache 接口；Block §2/§3.5；PSQ §3.5 | ✅ | 字段 + 宽度常量可 grep |
| §14.G-3 | **第四 VSQ-id 前缀指针 `retire_ready_frontier`**（parent §3.4 发布）；VSQ retire walk 读之并与自身 `executed` 合取 | parent §3.4；VSQ §3.2 | ✅ | 指针名可 grep（parent/VSQ/PSQ 已落地） |
| §14.G-3am | **G-3 修订**：`retire_ready` 必须带 **settled escape** —— drained/freed/retired entry **离开前沿集合**（否则首次 drain 后前沿永久停住，ROB-head walk 楔死） | PSQ §3.4/§3.8；parent §3.4；VSQ §3.2 #1b | ✅ | escape 条件可 grep |
| §14.G-4 | **RAR 拥有自身 registration lifetime**：born `None` at `generation_alloc`，s2 `alloc_and_query` 写，由 RAR 自身法则释放（`deq_not_block` = ¬is_before(ld_wb_ptr, lq_idx) / squash / revoke），**非**随 LRQ 释放；LRQ 的 `rar_reg` 变 back-reference 或删除 | RAR §3.4；LRQ §1.1 | ✅ | 生命周期三事件可 grep |
| §14.G-5 | **I16 站点集 = match-site-only**：收窄为 forward CAM（PSQ §3.3）+ RAW query P1（RAW §3.3）；**"RAW registration eligibility" 被 struck**（H12） | Block I16(:73)；LoadUnit §0(:26)；parent W3；RAW §0:17 | ✅ | 两站点可 grep；以**此条**覆盖 §4.5 的三站点 |
| §14.G-6 | **nuke = squash + refetch，无条件**：两个触发（RAW 违规、RAR `flushAfter`）都是重定向到 load 自身 PC（anchor law 的 `rob_idx+sre_id+pc` 载荷），被 nuke 的 load 作为**新动态实例**重执行（新 generation-time LRQ entry）；"replays from its LRQ entry's stored VA" **仅适用于 live-entry LRQ 重放**；**Reword ADR §13 R5** + LoadUnit §3.4/§3.5；修 RAW §2 的悬空 `lrq_idx` | RAW §2；LoadUnit §3.4/§3.5 | ✅ | squash+refetch 路径可 grep（fixlog L-load:168 已改） |
| §14.G-7 | **`tlb_walk_done` 拆分为两个载体**：(i) `C_TM` wake 按 **per-request** TLB 响应匹配 entry 的 `tlb_hint_id`（非 epoch）；(ii) stale re-arm 按 per-tid **epoch LEVEL** `state_tlb_walk_epoch[tid]`（单调计数，线程的 outstanding `translate_req` 归零时 +1），entry 在标记时 latch `stale_epoch`，不等则重 arm | parent §3.4；LRQ §2/§3.2 | ✅ | 两个具名载体 + `stale_epoch` 可 grep |
| §14.G-8 | **`promoted()` 折入 visibility**：`C_SMF` wake = `is_not_before(drain, block_ref) ∨ is_not_before(visibility_frontier, block_ref)`；**删除 phantom `promoted()`**；与 G-1 的 deferred fire 互为两半 | LoadUnit §3.4；PSQ §3.6 | ✅ | 二析取可 grep；`promoted` 应为 0 |
| §14.G-9 | **ORB data-only entry 不产生新信用递减**：它取自 uop 已预留的 `nsLsElem` 池；信用在 **STA** 结算（`psLsElem` 分配，`nsLsElem − psLsElem` 释放）；STA 永不到来则由 cancel 路径（G-10）返还；§3.0 "四个 mutator" 保持穷尽；删除 §3.2/§3.7 的两处 "and its credit" | PSQ §3.0/§3.2/§3.7 | ✅ | mutator 数量可 grep |
| §14.G-10 | **cancel 路径信用返还载体**：VSQ 计算并在 squash fan-out 上携带，`redirect_clean` payload 扩展为 `(tid, boundary_vsq_id, credit_return)`；PSQ 做 `free_credits += credit_return`；修订：`credit_return` = cancel 时**仍未结清**的信用（未 STA 的 uop 全额 `nsLsElem`，已 STA 的按 `psLsElem` 每条目 +1，因其超额预留已在 STA 释放） | VSQ §3.3；PSQ §3.7 | ❌ **已被 §15 R1 取代** | §15 R1 明令 payload 保持 `(tid, boundary_vsq_id)`、**无 `credit_return` 字段**，PSQ 计算全部返还 |
| §14.G-11 | **load uop-record 在 `execute_vec_load` accept 时释放**（store 的 STA-ack ∧ STD-trigger 的类比）；增 `test_uop_record_free.py` 的 load 分支 | VectorLSQ §2（**范围以 §15 R5 为准**）；LoadUnit §2 | ✅ | 释放边可 grep |
| §14.G-12 | **vector uop 的顺序标记载体 = Q-5′ dispatch-latched pending table**（key `lq_idx`，parent W1 路径），携带 `sq_snap`、`ss_dep{valid,sq_idx,strict}`、`aq_class`、`strictly_ordered`、`pc`；`VecLSQUop` 保持 shape-only；**修订：owner 是 PARENT**（Block §3.6 与 parent W18 循环指认是缺陷） | parent §2（新增状态行 + `insert_load`/`insert_store` fire 点）；LoadUnit §1.1 | ✅ | 表 + 五个字段可 grep |
| §14.G-13 | **跨 line scalar store 的高侧是 pipeline half 而非 entry**：高侧 Nack 保留 `xhold` 并经 StoreUnit 自己的 `translate_req` 重发（无 PSQ entry ⇒ B-7 的 entry-driven retry 不适用）；低侧重翻译成功后高侧从 `xhold` 以 s0 优先级 1 重注入；**UQ 只保存成功后高侧 PA**（UQ = post-success 排序；`xhold` = pre-success 挂起；两者不重叠） | 【ADR 指名 StoreUnit §2/§3.6】 | ❌ **已被 §15 R4 完全取代，ADR 未标注** | 规格已判 G-13 SUPERSEDED（StoreUnit:267），`xhold` 已删除（StoreUnit:103），UQ 全集合 0 命中 |
| §14.F1-B | **[g-22] RAW fire 的 exactly-once 规则**：STA → evict → re-promote 会把同一 cflow slot 两次呈现给 RAW；**RULED：re-promotion 时重新 fire 是正确且必需的**（地址/epoch 可能变），故纪律是 **once per (cflow, epoch)**（与 G-1 统一）；check-complete 事实 = "当前 epoch 的 check 已完成"，非 sticky per-slot bit；PSQ 在 epoch 推进时清除旧 epoch 事实 | StoreUnit §3.2 #1b；PSQ §3.6/§3.9；RAW §3.3 | ✅ | epoch 键 + 清除动作可 grep |
| §14.R4am | **R4 修订（no-aliasing 的充分条件）**：free rule 必要但不充分（store 可提交并完全 drain 释放 VSQ id/slot，而更年轻 load 仍在飞并持有该 id）；充分条件是 **ring-distance 界** —— VSQ 的 half-range 纪律仅在"无在飞引用可跨越 ≥ 半个环"时消歧，即 VSQ 环必须大于最大在飞 VSQ 分配窗口；需在 VSQ §3.3/Block I19 声明 (i)(ii) 与 (iii) **硬断言 `surviving-reference span < VSQSize/2`**；若不能构造性保证，备选是 `sq_snap` 加 generation tag（ADR 0042 extended-counter 形式）—— **architect choice，bound 优先** | VSQ §3.3；Block I19 | ⚠️/❌ 混合 | (iii) 断言可 grep；**但在飞跨度能否构造性保证未决，备选方案挂起 ⇒ 半条不可判定** |
| §14.R3am | **R3 修订（generation 分配的 handle）**：`generation_alloc` **每 cflow 返回分配的 `lrq_idx`**（组合，ADR 0024 D1 纪律，同 `insert_*`/`alloc_slot` 形状），LoadUnit 把它 latch 进自己的 pass（`lrq_entry_id`），s3 fate 边带回 | LRQ §1.1/§2；LoadUnit §1.2/§2 | ✅ | 返回值 + latch 字段可 grep |

### §15 Wave-2 裁决 R1–R5（5 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §15.R1 | **PSQ 计算整个 cancel 信用返还**（覆盖 G-10 的 VSQ-computes 措辞，并关闭 [g-20]）：PSQ 知道 `nsLsElem`（自 `write_addr`）与 `psLsElem`（自己分配的）；未 STA 的 uop 返还全额 `nsLsElem`，已 STA 的按正常 drain free 每条目 +1；**`redirect_clean` payload 保持 `(tid, boundary_vsq_id)`，无 `credit_return` 字段**；VSQ 无新状态 | PSQ §3.7；VSQ §3.3 | ✅ | 规格已落地并含"assert 无 `credit_return` 字段"（VSQ:219） |
| §15.R2 | **零参与 load uop 空完成**：参与集为空的 uop（`vstart ≥ vl` 或全部 masked off）在 `alloc_slot`/`vec_exec_context` 边 **无内存访问完成** —— 以 `vta` 策略的未扰动 `old_vd` 调 `create_vec_load`（不 gather 字节），VLQ mark 照 fire，record 与 VLQ entry 正常释放 | MergeBuffer §3.2；VLQ §3.5 | ✅ | 完成边可 grep |
| §15.R3 | **`DTLBPorts` 提到 7**（声明的 requester = `LoadPorts`3 + `storeAddrPorts`2 + `VStoreAddrPorts`1 + entry-driven 重翻译 1 = 7，而 Block §2.2 声明 5 且上界 `LoadPorts+storeAddrPorts`=5） | Block §2.2/§2.6 | ✅ | 常量值可 grep（§16 g-cc-split 确认 7 仍成立） |
| §15.R4 | **跨 line scalar store 变成两个 cflow；UnalignQueue 删除**：PSQ entry 持一个 line PA（`paddr2` struck）⇒ 高侧只能作为第二个 cflow 被检查 ⇒ UQ 冗余（每 cflow 自带 PA + `memoryType`，drain 序是 VSQ 链表序）；**连带关闭 [g-6]（高侧 `memoryType`）、[g-12]（高侧 RAW/forward 覆盖）与 F-62 `memory_type2` 修法**；**代价：scalar store 静态最坏 = 2 ⇒ 每个 scalar store `nsLsElem = 2`**（对齐 store 在 STA 经 `nsLsElem − psLsElem` 释放 1） | Block §0/§4/§11；StoreUnit §2/§3.6；PSQ §2/§3.5；VSQ §1.2 | ✅ | UQ/`uq`/`xhold` 应为 0；VSQ:78 已记 `nsLsElem = 2 for every scalar store` |
| §15.R5 | **G-11 的 free-at-accept 只作用于 VectorLSQ `uops[]` record**；LoadUnit 自己的 coalesce/state record 保持原生命周期（须活过 hold/park） | VectorLSQ §2；LoadUnit §2 | ✅ | 范围注可 grep |

### §16–§17 `[g-*]` grill（16 组）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §16.g-P5 | 新增 parent W-row **"PSQ → VSQ: `uop_drained(tid, vsq_id)`"**，由 PSQ 的 drain pop 触发；**事件边**（非组合读），与 R4 的 "FREE 是独立事件" 一致且单调；[g-dealloc-source] 的残余是同一事件 | parent W-row；PSQ §3.5；VSQ §3.3 | ✅ | 7 份规格已含 `uop_drained`（**Block_Spec 未含，见 §E.6**） |
| §16.g-1/g-P6 | **节奏对**：cflow generation 每 pipeline **1 cflow/cycle**（`FlowIssueRate = 1`）；LRQ FreeList `alloc_width = MaxFlowNum`（一 uop 整组原子预留，`free_count ≥ k`，k ≤ generation width）；LQSupport `alloc_width = MaxFlowNum` | LQSupport §1.1a；LRQ §1.1 | ✅ | `FlowIssueRate`、`alloc_width` 常量可 grep |
| §16.g-15 | **element→cflow map 的构建者是 StoreUnit STA**（§3.1a；它计算 cflow、知道每个元素的 line、持有 `nsLsElem`）；VectorLSQ 只携带 record；修 Block §4 row 13 措辞 | StoreUnit §3.1a；Block §4 | ✅ | owner 可 grep |
| §16.g-16 | 新增 parent W-row **`W4a`** 承载 PSQ/ORB 的 **entry-driven** `translate_req` 重发（区别于 W16 的 TLBI 事件与 W4 的 SU→RAW/PSQ 边） | parent W4a | ✅ | `W4a` 可 grep |
| §16.g-PE | **`reader_guard` 是 PSQ 内部**：PSQ 在 swap 命中带在飞 reader 的 entry 时置位、reader cycle 完成时清位，**不发布**；澄清：翻译/D-Cache 响应经 **ADR-0022 tag（其 `idx` = VSQ id）** 匹配 entry（swap 不变），**epoch** 命名代次（重翻译不变），**reader-guard** 覆盖同 cycle swap 竞争 —— 三机制三 churn 类 | PSQ §3.6 | ⚠️ | guard 位可 grep；**"九个站点"仍未枚举 ⇒ 半不可判定** |
| §16.g-L15 | `mb_index`（dispatch 分配的 MergeBuffer merge-slot handle，generation 时写 LRQ entry 的 `mb_link` 需要）与 vector `lq_idx` **都搭 `execute_vec_load`**；生产者是同一 dispatch-latched echo | Block §3.5(a)；LoadUnit §1.1 | ✅ | 两字段可 grep |
| §16.g-cc-split | 跨 line 两 cflow = **两个普通 ADR-0022 tag**（`is_frag1=0`，不同 `idx`），无新 tag 空间；普查按 **一次翻译/一次 pass = 每 line 一次** ⇒ 跨 line store 是**跨 cycle 两次翻译**，非同 cycle 两个 requester ⇒ `DTLBPorts = 7` 仍成立 | StoreUnit §3.6；DTLBProbeCL | ✅ | `is_frag1=0` 与端口数可 grep |
| §16.g-V6 | **低于 `vstart` 的重发 uop SKIP 值写**（仅 scoreboard-ready 边；目标寄存器首次执行已正确；`vstart` 语义保证） | LoadUnit §3；scoreboard | ✅ | skip 分支可 grep（此前为 architect 显式 deferred，此处关闭） |
| §16.g-L11 | **`C_FF` wake 用新的第五前沿 `data_ready_frontier`**：覆盖 store 数据未就绪的 load 应在数据落进 PSQ 时立刻重转发，而非等 drain；`C_FF` wake = `is_not_before(data_ready_frontier, block_ref) ∨ sq_empty`（**drain 析取丢弃**） | Replay §2；LoadUnit §3.4；parent §3.4 | ✅ | 已落地于 4 份规格（Block/LoadUnit/Replay/parent） |
| §17.sizing | `ORBSize = PSQSize/4`（parity 16，须吸收一个 uop 的超额预留 ≤ `MaxFlowNum` 加余量）；`NSQSize = MaxFlowNum`(16)；`VecUopEntries = uopNum_max`(8)；`MaxThreads` 参数化（**要求"state the value"**）；**VLEN 分层：128 用 XS 尺寸，>128 时 PSQ/LRQ/ORB 由 `MaxFlowNum` 的函数导出（分层表）** | Block §2.2；各子块 §2 | ⚠️ | 前三个常量可 grep；**`MaxThreads` 取值未给、VLEN 分层表不在 ADR ⇒ 两条不可判定** |
| §17.g-22 | Block §2.2 增四行：`SSITEntries = 1024`、`LFSTEntries = 64`、`strictResetPeriod = 8192`、`StoreSetClearThreshold`（取自 gem5 MDU clear period），带 XS/gem5 出处 | Block §2.2 | ✅ | 四常量可 grep |
| §17.behaviour | **g-11** `sc_released`/`non_spec_release` **完全退役**；**g-13** VSQ head walk 拥有 R2/R3 drain-then-trap 并由 faulting cflow 身份算 `elem`；**g-17** ORB data-only 的两事件释放规则（STA-consumed 或 squash）确认 + 测试；**g-19b** 每 slot 安全的混合 hit/Nack 读法批准（hit slot 按 #1b 注册，Nacked slot 走 #3，绝不欠注册）；**g-L13** **删除** `rar_reg`（RAR 的 `lrq_idx` 承载关联） | VSQ §3.2；StoreUnit §3.2；RAR §3.4；LRQ §1.1 | ✅ | 五项均可 grep（`rar_reg` 应为 0） |
| §17.MB/V16 | **g-V7** fault 的键集经 min-faulted-element 规则映射到截断切片的元素范围（V16 不变，仅载体变为 cflow 键集）；**g-V8** `seqnum` 是 `alloc_slot` 上的 dispatch 直通；**g-V9** 只有截断 uop fire `vl_new`；**g-V10** 重放 cflow 的重新读取与已 gather 字节不一致是 **HARD ERROR**（幂等是不变量，断言） | MergeBuffer §3.2；LoadUnit §3 | ✅ | 四规则可 grep |
| §17.calls | **g-V4** STA-ack/STD-trigger 通知是 Block §3.6 自由内部接口 **`set_store_delivery_done(tid, uop_id)`**；**g-V5** 操作数元组 `(tid, rob_idx, uop_idx, operands)` 搭 **Q-5′ dispatch-latched pending table**（key `lq_idx`）；**g-P4** `tlb_walk_done` = epoch LEVEL + latched `stale_epoch`（批准），walk-drain 信号的**名字**归 DTLBProbeCL E2 addendum；**g-P9** Block §3.5(a) #1 的 `UNIT_STRIDE_WHOLE` 行增 **`EEW = 64` 域** | Block §3.6；parent W1；DTLBProbeCL E2；Block §3.5(a) | ✅ | 四接口/字段可 grep |
| §17.single | **g-P7** 移除 callee 是 `free_store(tid, vsq_id)`，parent fan-out 行 **8b**；**g-P2** 批准 `updateLFST` → `mark_store_addr_ready` 改名；**g-18** 批准 v1 冻结 `execute_store_addr` 的 `barrier` 字段加宽（dispatch-latched 的 STA payload 扩展）；**g-L14** `retranslate` 是 `reissue_out` payload 上的 **1-bit 字段**（LRQ §1.3）+ `lrq_reissue` 行；**g-L12** element→byte-key map 从存储的 `mb_index` + `bank_map` **重新导出**（不存储集合）；**g-frag1** **保留** store 侧已死的 `is_frag1` 位于 `ReqTagW`（编码稳定性，不缩位）；**g-21** 接受 `test_frontier_monotone.py` 作为前沿推进 + min-rule 的证明义务；**g-testplan** 15 个 `docs/block_testplan/` 文件 **deferred** 到其批次 | parent §8；StoreSetCL §1.1；Block §3.5(a)；LRQ §1.3；LoadUnit §3 | ✅（g-testplan 为显式 deferred） | 八项均具名可 grep |
| §17.regint | **登记完整性**：关闭 3 个双订 ID（`g-21`、`g-22`、`g-V4-adjacent` 各自拆为两个不同 ID 的主题）；为缺席的 `g-8` 立 tombstone；记录 6 处 register-vs-spec 分歧（登记说 closed、规格仍 open：`g-15`、`g-18`、`g-P4`、`g-V5`、`g-P2`，以及 `g-19`/`g-19b` 分组） | 【ADR 未指名；属登记簿治理】 | ❌ | 无机器可读登记簿；无法 grep 校验 |

### §18 三条收尾裁决（3 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §18.g-9 | **vector-LFST CSR 有名有址且不是新寄存器**：enable 搭 XS 现有 **`slvpredctl`**（supervisor custom R/W，**`0x5C2`**，CSRCustom.scala:27–28），位是 **`VEC_LFST_ENABLE` = bit 9**（下一个空闲位，0–8 已分配），**reset = 0（默认禁用）**；读接口定义在 **LSQ**：StoreSetCL 组合读一个静态配置输入 `VEC_LFST_ENABLE`（非每指令操作数、无 CSR 文件往返、无推测；写在下一个 `alloc_store` 生效） | StoreSetCL §5；Block §2.3 | ✅ | 地址 + 位号 + reset 值三个常量可 grep |
| §18.avu | **`accept_vec_uop` 命名 pin 作为 CONVENTION 收口，两个名字都保留**：结构的本地端口名与 parent 的 W-row **路由名**是不同命名空间，无需一致（先例：LRQ 声明 `enqueue` 而 parent W6b 用散文描述同一边）；**双向重命名都被拒**；VectorLSQ §1.1 已同时陈述两者 —— 该陈述**就是**解决 | VectorLSQ §1.1/§8 #7 | ✅ | 双名陈述可 grep |
| §18.g-spc | **`g-store-pc-carrier`**：两个 PSQ 侧 fire 站点（promotion-time fire 与 §3.9 deferred fire）**重键到 `vsq_id`** —— 它们持有它 —— 由 **StoreSetCL 从自己的 per-`vsq_id` `storeList` 解析 `store_pc`**（已由 `alloc_store(tid, pc, vsq_id, rob_idx, …)` 填充）；无新 PSQ 状态、无载荷增长、无 `pc` 布线；影响仅限**预测器质量**（nuke 本身走 load entry 的字段） | RAW §8；StoreSetCL §1.1 | ✅ | `storeList` per-`vsq_id` 可 grep；PSQ 内 `grep pc` = 0 是既有事实 |

### §19 两条最终裁决（2 条）

| ID | 裁决实质 | 落地规格与章节 | 客观判定 | 判定依据 |
|---|---|---|---|---|
| §19.g-7 | **`bc_free_sq_entries` 发布 `min(VSQ-free, floor(free_credits / 2))`** —— `/2` 是 scalar store 的信用成本（§15 R4）；vector 情形**故意宽松**（NSQ 吸收，且 NSQ 也满时权威门是 parent §3.1 #3 的合取，**组合读活 `free_credits`，永不锁存广播**）；**契约**：`== 0 ⟺ parent 的 `rdy()` 拒绝再来一个 scalar store uop**；由 `test_backward_bus_sq.py` 在边界断言 | parent §2/§3.4；Block §2.3；PSQ §1.2/§8 | ✅ | 公式 + 契约 + 测试名可 grep |
| §19.g-10 | **`barrier_processed` 的 setter 搭 parent 现有的 rob-keyed ROB-head walk**：该 walk 已按程序序访问 entry 并驱动 `commit_stores` + `set_can_wb`（R1 的 walk）；当它到达 anchor `rob_idx` 匹配且 `nonSpecInstReady` 成立的 placeholder 时 fire **`set_barrier_processed(tid, vsq_id)`**；**无 CAM、无 `rob_idx → vsq_id` 映射、无新 parent 状态** | VSQ §1.1/§3.6；parent §2/§8；Block §6.5 | ✅ | setter 名 + 无新状态可 grep |

**合计：127 条原子裁决**（§1:6、§2:7、§2a:4、§3:2、§4:5、§5:7、§6:4、§6a:5、§7:3、§7a:1、§8:7、§9:1、§10:12、§11:11、§12:4、§13:6、§14:18、§15:5、§16–§17:16 组、§18:3、§19:2）。

---

## 3. 【专节】不可客观判定的裁决（18 条）

这些条目**无法用 grep/常量/公式证真或证伪**，是后续几轮最容易半途漂移的地方（RAW `vsq_id` 半落地、§15 R4 未传到 parent，都是此类先例）。

| ID | 为什么不可判定 | 需要的裁决 |
|---|---|---|
| §2.3 | ORB 容量"常量、独立于 PSQSize"—— 与 §17 `ORBSize = PSQSize/4` 直接冲突；两者不能同真 | ADR 级：删 §2.3 或改 §17 |
| §5.2 / §5.3 | "prefer to stay" / "oldest-**best**" / "keep the PSQ in **best use**" —— 无排序函数定义 | ADR 级：给出 promote/evict 的具名比较函数或声明为微架构自由 |
| §5.5 / §16.g-PE | "九个 reader 站点"在 ADR 中**从未枚举**；若规格也未枚举则 guard 完整性不可验证 | ADR 或 PSQ §3.6：列出九个站点 |
| §7.2 / §11.4 / §14.G-13 | UnalignQueue：`grep UnalignQueue` 在 15 份规格 = **0 命中**，但 ADR §7/§11/G-13 正文仍描述其存在与语义 | ADR 级：struck §7.2、§11.4，标注 G-13 SUPERSEDED |
| §13.R5b | "load replays from its LRQ entry's stored VA" —— G-6 已判为错（仅适用 live-entry 重放）并要求改写，改写未落地 | ADR 级：改写 §13 R5 那半句 |
| §14.G-10 | 已被 §15 R1 取代（无 `credit_return` 字段），但 §14 正文仍以 RULED 语气陈述 | ADR 级：struck（规格已正确） |
| §14.G-1am | "**Resolution (pick one, stated in both files)**: (a) … **or (b)** … **Recommend (b)**" —— 是建议不是裁决；RAW 的 age 比较键仍未定 | ADR 级：RULED (b) |
| §14.R4am | no-aliasing 的**充分条件**是 ring-distance 界，但"在飞跨度能否构造性保证"未决；备选 generation tag 挂起为 architect choice | ADR/Block：给出 `VSQSize` 与最大在飞跨度的界，或选定 generation tag |
| §13.R5c / §13.LIV | "bounded, provable"、"Monotone; no deadlock" 是**断言**（外部评审亦指出 liveness asserted not implied），无形式化界 | ADR/Block：给出排队论/不变式证明义务或具名测试 |
| §10.12 | "younger loads held longer; Q-8 absorbs" —— 性能承诺，无量化 | 记为已接受成本即可，不需新裁决 |
| §17.sizing（部分） | `MaxThreads` "state the value"（值未给）；VLEN >128 的 PSQ/LRQ/ORB **分层表不在 ADR** | ADR/Block §2.2：给出值与分层表 |
| §17.regint | 55 个 flag 的 open/closed 状态、3 个双订 ID 的拆分结果、6 处 register-vs-spec 分歧 —— **无机器可读登记簿** | ADR 级：附登记表或指向登记簿路径 |
| §6a.3（部分） | "Spike `VI_LD` leaves `vd[0..i-1]` dirty at traps" —— 外部事实主张，未在仓内可验证 | 保留 Spike 行号引用即可 |
| §11.8（边界） | "RAR/RAW 是吞吐旋钮（硬规则 ≥2）" —— "≥2" 是硬界（可判定），但"吞吐旋钮"无量化 | 无需裁决 |

---

## 4. 同一事实在多节被改写 / 重复陈述（以哪一节为准）

| # | 事实 | 出现节 | **以哪节为准** | 能否无歧义确定 |
|---|---|---|---|---|
| D.1 | **UnalignQueue 是否存在** | §7.2（"cross-page scalar only"）· §11.4（"cross-line UQ"，且 §7 说 cross-**page**、§11 说 cross-**line**，内核内部亦冲突）· §14 G-13（UQ = post-success 排序，`xhold` = pre-success）· **§15 R4（UQ DELETED，跨 line = 两个普通 cflow）** · §16 g-cc-split（两个普通 tag）· §17 g-frag1（保留已死 `is_frag1` 位） | **§15 R4**（规格一致：UQ/`uq`/`xhold` 全 0；StoreUnit:267 明写 G-13 SUPERSEDED） | **否** —— ADR 内**无任何 supersede 标注**；§15 R4 只点名关闭 `[g-6]`/`[g-12]`/F-62，**不提 G-13、不提 §7/§11** |
| D.2 | **scalar store 的 `nsLsElem`** | §15 R4（= 2）· §19 g-7（引用 §15 R4 的 `/2`）· Status 行（"§19 修了 parent 仍写 1 的问题"） | **§15 R4**，经 §19 传播 | **是**（但传播是**外部**的：ADR 正文无 `nsLsElem = 1` 残留，修正只发生在规格侧） |
| D.3 | **cancel 信用返还的归属** | §14 G-10 + G-10 AMENDED + [g-20]（VSQ 计算，payload 带 `credit_return`）· **§15 R1（PSQ 计算，payload 无 `credit_return`）** | **§15 R1**（明确写了 "Supersedes G-10's … wording and the [g-20] composition flag"） | **是**（唯一一处标注良好的跨节改写） |
| D.4 | **nuke 后 load 从哪重放** | §13 R5（"replays from its LRQ entry's stored VA"）· **§14 G-6（squash + refetch，无条件；明令 Reword §13 R5）** | **§14 G-6** | **否（半）** —— 方向明确（G-6 胜），但**要求的改写从未落地**，ADR 正文仍含被判错的句子 |
| D.5 | **`retire_ready` 是否含 settled escape** | §14 G-3（= visibility 减 drain 合取）· **§14 G-3 AMENDMENT（须含 settled escape）** | **G-3 AMENDMENT** | **是**（明写 "That is wrong and wedges the walk"） |
| D.6 | **ORB 容量是否依赖 PSQSize** | §2.3（"constant, independent of PSQSize"）· §17 sizing（`ORBSize = PSQSize/4`） | **§17**（更具体、有数值） | **否** —— 两处都无 supersede 标注，方向只能靠"更具体的数值胜过形容词"推断 |
| D.7 | **`st_data_ready_vec` 退役 vs `data_ready_frontier`** | §11.9（Q38：`st_data_ready_vec` **RETIRED**）· §16 g-L11（新增**第五前沿** `data_ready_frontier`，`C_FF` wake 用之） | 两者**不冲突**（退役的是 v1 单槽 vector 析取的发布信号；新前沿是 per-entry data-ready 事实的 VSQ-id 前缀指针） | **是，但反向风险**：读者可能误以为 `data_ready_frontier` 是被退役信号的复活而 struck 它 —— ADR 未说明二者关系 |
| D.8 | **intra-uop guard 的站点集** | §4.5（三站点：forward CAM、RAW query、**RAW registration eligibility**）· **§14 G-5（收窄为 match-site-only，两站点，eligibility struck，H12）** | **§14 G-5**（明写 "ADR §4's list narrows to"） | **是** |
| D.9 | **R1（drain）的 "executed" 定义** | §8.2（EXECUTED 即 fault-resolved）· **§13 R1 AMENDED（+ cflows PSQ-resident ∧ RAW check complete）** | **§13 R1 AMENDED**（§8 内有 `[AMENDED by §13 R5]` 内联标记） | **是**（唯一一处带内联修订标记的 kernel 条目） |
| D.10 | **LRQ generation 分配的 handle** | §12 R3（分配到 generation，s3 是 fate 边）· **§14 R3 AMENDMENT（`generation_alloc` 返回 `lrq_idx`）** | **§14 R3 AMENDMENT** | **是** |
| D.11 | **no-aliasing 的依据** | §12 R4（free rule：entry 持有 slot 与 VSQ-id 年龄键直到 fully-drained）· **§14 R4 AMENDMENT（free rule 必要不充分；充分条件是 ring-distance 界 + 硬断言）** | **§14 R4 AMENDMENT**（明写 "That inference is invalid on its own"） | **是，但结论未闭合**（充分条件的选择仍是 architect choice） |
| D.12 | **`sq_snap` 的取值点** | §10.4（"becomes a VSQ id"）· **§12 R1（指令 dispatch 位置的 VSQ 分配前沿，且在自身 SQ/LQ 半预留之前取）** | **§12 R1** | **是**（细化而非冲突） |
| D.13 | **G-11 的 free-at-accept 范围** | §14 G-11（load record 在 `execute_vec_load` accept 时释放）· **§15 R5（只作用于 VectorLSQ `uops[]`，LoadUnit 的 coalesce record 生命周期不变）** | **§15 R5** | **是**（明写 "The two were conflated"） |

**小结**：13 处跨节改写中，**9 处**"以哪节为准"可无歧义确定（有显式 supersede/AMENDED 标记），**4 处不可**（D.1 UnalignQueue、D.4 §13 R5 的改写未落地、D.6 ORB 容量、以及 D.2 的传播只发生在 ADR 之外）。这 4 处正是下游最容易实现错的地方。

---

## 5. 编号与条数核对（Status 行自述 vs 实际）

| Status 行自述 | 实际 | 判定 |
|---|---|---|
| "8 sections" | 8 组（§1–§11 / §12 / §13 / §14 / §15 / §16–§17 / §18 / §19） | ✅ 对得上 |
| "**Q1–Q40**（§1–§11）" | ADR 正文仅出现 **11 个 Q 号**：Q-1、Q-2(b)、Q-3、Q-5′、Q-8、Q-10、Q15、Q21、Q30、Q38、Q40（且书写形式不统一：`Q-2` vs `Q15`）；**CONTEXT.md 仅 8 个**（Q6/Q7/Q12/Q13/Q14/Q21/Q26/Q30）；全 `docs/` 树的 Q 号集合为 Q0–Q40 但**缺 Q17、Q18、Q19、Q20、Q22、Q23、Q24** | ❌ **对不上**：Q1–Q40 **不是可枚举清单**，在 ADR 与其指名的 CONTEXT.md 中都不存在 |
| "**R1–R4**（§12）" | §12 确有 R1–R4；但 **R1 还在 §8（commit 规则）、§13（R1 AMENDED）、§15（Wave-2 R1）出现**，**R3/R4 还在 §14 出现（R3/R4 AMENDMENT）** | ⚠️ 章节映射不完整：Status 行未提示 R 标签在三套命名空间中复用 |
| "**R5/R6**（§13）" | §13 有 R5、R6，另含 **R1 AMENDED** 与两条成本/活性段 | ⚠️ 同上 |
| "**G-1…G-13 + amendments**（§14）" | §14 确含 G-1…G-13 全部 13 号（无跳号/重复），外加 5 条修订（G-1 AMENDMENT、G-3 AMENDMENT、F1-B/[g-22]、R4 AMENDMENT、R3 AMENDMENT） | ✅ 编号完整 |
| "**R1–R5**（§15）" | §15 有 R1–R5（无跳号） | ✅ |
| "**the `[g-*]` grill, all 36 open flags**（§16–§17）" | §16 明写 "The **55** `[g-*]` flags … (36 open / 15 closed / 3 double-booked)"，**36+15+3 = 54 ≠ 55**；ADR 正文共 **53 个不同 `g-*` 标识**，**无一处标注 open/closed 状态** | ❌ 两处错：(a) 加法不成立；(b) "36 open" 无法在 ADR 内枚举核对 |
| "**the three closing architect rulings**（§18）" | §18 = g-9、`accept_vec_uop` 命名 pin、`g-store-pc-carrier` | ✅ |
| "**the two final rulings**（§19）" | §19 = g-7、g-10 | ✅ |
| "**ZERO OPEN FLAGS**" + §17 "**the grill list CLOSED**" | §17 声称清单已闭，§18 开头却说 "**The grill pass left three items flagged because no authority ruled them**"，§19 又裁两条 | ❌ **自相矛盾**：§17 的 "CLOSED" 被 §18/§19 立刻否证（见 §E.4） |

---

## 6. 与前置 ADR 的一致性（未标 superseded 者）

ADR 0043 正文**只引用 ADR 0003 / 0022 / 0024 / 0041 / 0042**（`grep 'ADR [0-9]\{4\}'` 结果），**完全不引用 ADR 0035 / 0027 / 0020 / 0021 / 0034**，尽管它实质上改写了它们的机制。

| 前置 ADR | Status | 关系 | 判定 |
|---|---|---|---|
| **0042**（seqnum 不得作功能键 / 位置作年龄键） | Accepted，**未标 superseded**，自述 "Extended by ADR 0043 §3/§10" | ADR 0043 §3/§10/§12 R1 把年龄键从物理槽位置移到 **VSQ-id 年龄矩阵**、前沿移到 **VSQ-id 前缀指针**、`sq_snap` 改取 **VSQ 分配前沿且在自身预留前** —— 这**改变了 ADR 0042 Design B 的字面形式**（`sq_snap` = SQ 分配快照） | ⚠️ **M**：ADR 0042 仍以"live for the v1 model"名义存活，但其 B 项在 LSQv2 下已被 ADR 0043 §12 R1 重写而未标注。ADR 0041 有 "Superseded (partial) by ADR 0043 §10" 的显式标注，**0042 没有** |
| **0041**（fence aq/rl 经 SQ barrier placeholder） | Implemented，**已显式标** "Superseded (partial) by ADR 0043 §10 (LSQv2 only)" | ADR 0043 §10.1–§10.3 一致（纯占位 VSQ-only；rl-store/aq-AMO 保留真实 PSQ entry；barrier 概念经 `barrier`/`barrier_processed` + visibility 前沿 barrier 子句保留） | ✅ 标注清晰，无复活歧义 |
| **0035**（LFST 以 `sq_idx` 为键） | Accepted，**未标 superseded**，ADR 0043 完全不引用 | ADR 0043 §9 让 vector store 取 LFST entry（per-uop），§18 g-store-pc-carrier 说 StoreSetCL 有 **per-`vsq_id` `storeList`**；规格侧 `LSQv2_StoreSetCL:18` 已写 "`alloc_store` writes `LFST[ssid] ← **vsq_id** at dispatch`"，而 ADR 0035:40 是 "**LFST keyed by `sq_idx`**" | ❌ **B/M**：在自由表 PSQ + ORB 双向 swap 下，物理 `sq_idx` 会随 swap 变化；ADR 0035 的 `sq_idx` 键与 LSQv2 的 `vsq_id` 键**并存且无裁决**。`LSQv2_StoreSetCL:17` 甚至仍写 "re-keyed to **`sq_idx`/`rob_idx`**" —— 与同文件第 18 行的 `vsq_id` 自相矛盾 |
| **0027**（STA/STD 是唯一路径；SQ FSM 含 `committed`） | Accepted，**未标 superseded**，ADR 0043 完全不引用 | ADR 0043 §8.6 把 STD 改为 uop 粒度 + per-cflow `write_data` + **ORB temp-store（STD-before-STA）**；§15 R4 让跨 line scalar store 变**两个 cflow**（非 micro-op，故不违反 "no SplitStoreMicroOps"）；§12 R4 把 RETIRE 与 FREE 拆成两事件，取代 FSM 的 `committed` 终态 | ⚠️ **M**：机制被实质改写但无引用、无标注；ADR 0027 的 FSM 状态机（`idle→…→committed`）在 ADR 0043 下无对应物 |
| **0024**（dispatch-time insert 组合返回；D1 纪律） | Accepted；D5 被 0035 反转 | ADR 0043 §14 R3am 与 §14 G-1am 都**明确援引** "ADR 0024 D1 discipline" | ✅ 一致 |
| **0022**（ReqTag / tag 匹配） | 未单列检查，但 ADR 0043 多次引用 "ADR 0022 tag" | §11.1（epoch stamp = ADR 0022 tag + epoch）、§16 g-PE（`idx` = VSQ id）、§16 g-cc-split | ✅ 一致 |
| **0021**（TLBI 全 flush / Snoop / 分页边界 split） | Accepted，**未标 superseded**，ADR 0043 完全不引用 | ADR 0043 §11.1 的 stale-on-entry + epoch 是**演进**（把 flush 换成 per-entry stale + epoch stamp），但 ADR 0021 的 "TLBI 全 flush eager + 子块拥有 + sync barrier" 与 "C10 分页边界 split 无 forward" 在 cflow 模型下**无对应裁决** | ⚠️ **M**：ADR 0021 仍 live，其 C10（per-fragment CAM、split 无 forward）与 ADR 0043 的 "64B line 不跨 4K 页 → 一 cflow 一翻译" 是不同前提；无裁决说明哪条管辖 LSQv2 |
| **0020**（LSQ owns re-execution） | Accepted，**未标 superseded** | ADR 0043 §11.6 的 entry-driven retry 强化了它（重试生产者是 entry 而非 IQ） | ✅ 一致（无冲突，但亦无引用） |

---

## 7. 已作废模型：表述清晰度与"复活风险"

ADR 0043 明文/隐含作废的旧模型，逐项评估：

| 已作废项 | ADR 中作废表述位置 | 表述是否清晰 | 复活风险 |
|---|---|---|---|
| **per-flow PSQ 槽** | §2（自由表 + STA 时按 cflow 分配）；Consequences §215 | 清晰 | 低（规格一致） |
| **marker bundle（Q-2(b)）** | §2.4 "**the Q-2(b) marker-bundle rule retires**" | 清晰（明确点名 Q-2(b)） | 低 |
| **born-`vec_inactive`** | §2.4 "**the born-`vec_inactive` PSQ convention is deleted**"；Consequences 提 H1 no-op-pop 类随之删除 | 清晰 | 低 |
| **槽内 `paddr2` / `cross`** | §7.1 "**drops v1's in-entry `paddr2`/`cross`**"；§11.4 "supersedes v1's `paddr2`" | 清晰 | 低（§7 本身未 struck，但结论单一） |
| **`LRQ == VLQ`（I12）** | §6a.2 "**I12's LRQ==VLQ tie superseded**" | 清晰 | 低 |
| **`st_data_ready_vec`** | §11.9 "**`st_data_ready_vec` is RETIRED**" | 清晰，**但与 §16 g-L11 的 `data_ready_frontier` 关系未说明** | **中**（反向复活风险：读者可能 struck 新前沿） |
| **whole-chunk splice / F-61 / F-62 修法** | §7.3 "**supersedes the F-61 misaligned-vector-flow merge rules (unreachable; deleted at Gate 2) and the F-62 `memory_type2` fix direction**"；§15 R4 再关 F-62 | 清晰（点名 F-61/F-62） | 低 |
| **seqnum 作功能键** | ADR 0042 禁令保留；ADR 0043 §3/§10 用 VSQ-id/positions | 清晰（但 ADR 0042 未标 superseded，见 §6） | 中 |
| **PSQ 位置排序前沿** | Rejected alternatives "**PSQ-position ordering frontiers — superseded by VSQ-id prefix pointers**" | 清晰 | 低 |
| **PSQ-slot barrier placeholder（ADR 0041 形状）** | §10.1 + Rejected alternatives | 清晰，且 ADR 0041 侧有对称标注 | 低 |
| **VLD-NSQ** | §6.3 "**withdrawn**"；Rejected alternatives | 清晰 | 低 |
| **UnalignQueue** | **§15 R4 "the UnalignQueue is DELETED"** —— 但 **§7.2/§11.4/§14 G-13 仍描述其存在，无 struck、无 supersede 标注** | ❌ **不清晰** | **高**（ADR 正文三处描述一个已删结构，读者可直接照 §7/§11 实现出 UQ） |
| **`uq` / `uq_pending` / `xhold` / 高侧 `is_frag1` pass** | §15 R4 明令删除；§17 g-frag1 又令**保留** `is_frag1` 位于 `ReqTagW`（编码稳定性） | ⚠️ 半清晰：`is_frag1` 的"保留位"与"删除 high-side pass"是两件事，ADR 未在同一个地方区分 | 中（可能复活 high-side pass） |
| **`sc_released` / `non_spec_release`** | §17 g-11 "**FULLY RETIRED**" | 清晰 | 低 |
| **`rar_reg`** | §17 g-L13 "**delete** `rar_reg`" + §14 G-4（变 back-reference 或删除） | 清晰；Status 行承认 parent `W6a` 曾有残留并已修 | 低 |

---

## 8. 计划落实（Rev S3 覆盖核对）

ADR 0043 声明 "Plan-set `2026-10-03-plan-set-lsq-v2-refinement.md` (§3, Rev S3)"。Rev S3 修订行自述 "ADR 0043 supersedes this plan-set's **vector sections**"。

**已覆盖**（ADR 有对应裁决）：D-1（→§8.1 D-1=B）、G-1/G-2（→§10.5 AMO-DRAIN scope AMO+LR+SC）、G-3/G-4/G-5/G-6/G-8（→§10.12 retention package）、HD-1（→§11.2 class-pending bits）、HD-3（→§11.3 addressed CBOs）、HD-4/HD-5（→§11.1 TLBI stale-on-entry）、Q-5/E4a（→§7a 命名）、F-7/C-5（→§10.4 VSQ-id 前沿）、B-4（→§11.10 exec-context）、B-6（→§1.6 操作数集）、B-7（→§11.6 entry-driven retry）、B-10（→§2.7）、B-11（→§11.8 信用计量）、C-6/C-7（→§10.12）、C-8/C-9/C-10（→§10.6/§10.10/§10.11）、C-1/C-2/C-3/C-4（→§10.5/§10.7/§10.8/§10.9）、A-2/A-4/A-6/A-12/A-20/A-21（→§6a.1/§10.4/§11.5/§11.3/§11.1/§11.2）、SG-1/2/3（→§11.1）、SG-5/6/7/8（→Consequences + §11.7/§11.8）、F-61/F-62（→§7.3）、I12（→§6a.2）。

**ADR 0043 完全没提到、且 Rev S3 立下来的决策（覆盖缺口）**：

| # | 计划决策 | 计划原文要点 | 为什么是缺口 |
|---|---|---|---|
| H.1 | **X-1…X-9（九条 cross-fix 冲突决议，plan §1 "READ FIRST"）** | 例：X-1 = `write_addr` payload 的**一次合并编辑**，加入 A 的 `fence_store` bit 与 B-8 的 `vec_active` 字段 | ADR 0043 **零引用 X-\***。ADR §10.1/§11.3 事实上**消解**了 `fence_store` bit（FENCE 与 CBO 永不同 VSQ entry，dual-class 编码消解），但从不说 X-1 被取代 ⇒ 按 plan 施工者会去加一个 ADR 判为不需要的位 |
| H.2 | **D-2**（STD 时刻的 store 侧 flow 身份 = `virtual_pos` + 组合 VSQ `phys_start_of(vpos)`） | plan:284 | ADR §8.6 改用"STA 计算的 element→cflow map（在 uop record / VSQ link head）"路由 —— 机制不同，ADR 从不提 D-2 ⇒ 两套 flow 身份机制并存 |
| H.3 | **D-5**（VectorLSQ uop-record 生命周期 = **loop-end ∧ all STA acks ∧ STD arrival**） | plan:287 | ADR §2.7 写 "frees at **loop-end ∧ all-STA-acked**" —— **少一项 "∧ STD arrival"**，且未说是有意修改 D-5。§8.6 又引入 ORB temp-store 承接 STD-before-STA，逻辑上支持 ADR 的版本，但差异无裁决 |
| H.4 | **D-4**（`vma_mask[VLEN]` 搭在 `execute_store_data` 上） | plan:286 | ADR §1.6 把 `vma_mask[VLEN]` 放在 `execute_vec_load`/`execute_vec_store` 上；`execute_store_data` 与 `execute_vec_store` 是否同一接口在 ADR 中**未澄清**，且 D-4 未被引用 |
| H.5 | **B-2**（SEGMENT flowNum 静态修正 = `VLEN/EEW` + `field_idx`；"H2 accepted, unapplied"） | plan:182/288 | ADR §1 只泛说 "flow count 是 (vecMode, VLEN, EEW, nf) 的静态函数"；§13 R6 只处理 `SEGMENT ∧ nf=0`。**SEGMENT 的 flowNum 公式本身在 ADR 中无裁决**，而 B-2 明确标 "unapplied" |
| H.6 | **B-14 / B-15 / B-16**（Gate-3 Verification 三行） | B-14：删 Block §3.5(a) #1 的 "capped by `vl`-derived participation"；B-15：TestbenchInjection §3 的 `numLsElem` 由 `(VLEN, EEW, vecMode, nf)` 算、**不含 `vl`**；B-16：声明 "`vecMode` 由指令形式在 decode 固定，对齐永不选模式" | ADR 0043 **零引用 B-14/B-15/B-16**。§16 g-P9 只给 `UNIT_STRIDE_WHOLE` 行加 `EEW = 64` 域。由于 Rev S3 说 "ADR 0043 supersedes plan-set 的 **vector sections**"，而 B-14/15/16 属 **Gate-3 verification** 行 —— **"vector sections" 是否覆盖它们不明确** ⇒ 按 "ADR > plan" 施工者可能整批丢弃这三条已立的 verification 决策 |
| H.7 | **A-17**（"SC violation scan kept" 为假；修复是 RAW registration + nuke） | plan:81/302 | ADR 未引用 A-17；§10.12 只是让 C-6 "ride along unchanged"，未否定 SC 侧扫描 |
| H.8 | **SG-4（AMO LQ-half）、SG-9（probe-skip 谓词 vs XS `mmio`，test-visible）、SG-10** | plan:98/101/102 | ADR 覆盖 SG-1/2/3/5/6/7/8，**不覆盖 SG-4/SG-9/SG-10**；SG-9 被明确标 "test-visible"，遗漏会直接漏测试 |
| H.9 | **F-10/F-11/F-12/F-16/F-17/F-18/F-20/F-22/F-23/F-43/F-55/F-56/F-57/F-58**（F 族其余裁决） | plan:320 把这些列入 "remainder" 待办 | ADR 只处理 F-7/F-59/F-60/F-61/F-62；其余 F 族在 ADR 中**无对应条目**，而 plan 已自降为 historical ⇒ 这些已立裁决的权威性悬空 |

---

## 9. 发现条目（分级）

### B 级（会导向错误实现）— 6 条

**B-1. §7.2 / §11.4 / §14 G-13 仍描述已被 §15 R4 删除的 UnalignQueue**

证据（ADR 0043 §7:63，≤8 行）：
```
The PSQ keeps **one address per entry** (XS-style; drops v1's in-entry `paddr2`/`cross`).
The UnalignQueue serves **SCALAR cross-page stores only** — **vector unaligned access is
unsupported in LSQv2**: a vector element/flow whose address is not naturally aligned to its
EEW raises address-misaligned ...
```
证据（ADR 0043 §15 R4:165）：
```
**RULED:** drop the single-address-with-UQ model — a cross-line scalar store emits **two
ordinary cflows**, one per line, linked under one VSQ entry. **Consequences:** the
**UnalignQueue is deleted** (Block §0/§4/§11, StoreUnit §2/§3.6, PSQ §2/§3.5) ...
```
为什么错：ADR 正文三处（§7、§11、§14 G-13）以现在时描述 UQ 的存在与语义，且 §7 说 "cross-**page**"、§11 说 "cross-**line**"（内核内部亦不一致）；§15 R4 已删除 UQ。15 份规格中 `grep UnalignQueue` = **0 命中**，`xhold` 已删（StoreUnit:103），StoreUnit:267 明写 "**G-13 (§14) — SUPERSEDED by ADR §15 R4**"。**规格对、ADR 错。** 按权威链（ADR > spec）施工者会实现出一个不存在的结构，或至少为 §7/§11/§14 G-13 的 UQ 语义写测试。
需要的裁决层级：**ADR 级**（struck §7.2、§11.4；为 §14 G-13 加 "SUPERSEDED by §15 R4"）。

**B-2. §13 R5 的 "stored VA 重放" 与 §14 G-6 的 "squash + refetch" 并存，G-6 要求的改写从未落地**

证据（ADR 0043 §13:128）：
```
- **The row-6b park is REPLACED** — no in-place s2 re-query loop for the visibility case ...
  On a violation the RAW nuke squashes the load (and younger); the load replays from its
  LRQ entry's stored VA.
```
证据（ADR 0043 §14 G-6:144）：
```
**RULED:** a nuke is **squash + refetch, unconditionally** — both triggers (RAW violation,
RAR `flushAfter`) are redirects to the load's own PC ... The "replays from its LRQ entry's
stored VA" phrasing applies ONLY to **live-entry LRQ replays** (cause-driven re-issue).
**Reword ADR §13 R5** + LoadUnit §3.4/§3.5; fix RAW §2's dangling `lrq_idx`.
```
为什么错：G-6 明令改写 §13 R5，但 §13 R5 那半句原封不动留在 ADR 里。外部评审（`_lsqv2_fidelity_audit/load_side.md:136`、`review_2026-10-06-lsqv2-spec-3commit-fidelity-coherence.md:37`）均已记录 "Reword ADR §13 R5 never landed"。规格侧已按 G-6 改（fixlog L-load:168）。这是与 RAW `vsq_id` 半落地**同一类**缺陷，且发生在 ADR 自身。
需要的裁决层级：**ADR 级**（执行 G-6 已判的改写）。

**B-3. ADR 0035 的 LFST `sq_idx` 键与 LSQv2 的 `vsq_id` 键并存，无裁决**

证据（ADR 0035:40）：
```
1. **LFST keyed by `sq_idx`, not `seqnum`.** `state_LFST[ssid]` stores the
```
证据（`LSQv2_StoreSetCL_SubBlock_Spec.md:17-18`）：
```
- **Key migration (V-keys, Block §2):** v1's seqnum-keyed tables are re-keyed to
  **`sq_idx`/`rob_idx`**. ...
- **LFST update point = store DISPATCH ...:** `alloc_store` writes `LFST[ssid] ← vsq_id`
```
为什么错：ADR 0043 §9 让 vector store 取 LFST entry 但**不裁决键**；§18 g-spc 说 StoreSetCL 有 per-`vsq_id` `storeList`。而自由表 PSQ + ORB 双向 swap（§5.4）会让物理 `sq_idx` 在运行时变化 —— ADR 0035 的 `sq_idx` 键在 swap 下不成立。且 `LSQv2_StoreSetCL:17` 与 `:18` 同一文件内自相矛盾。
需要的裁决层级：**ADR 级**（新裁决：LSQv2 下 LFST/SSIT 键统一为 `vsq_id`；ADR 0035 标 "superseded in part for LSQv2"）。

**B-4. Q1–Q40 不是可枚举清单 —— ADR 0043 的主体裁决集无法逐条核对**

证据（ADR 0043 Status:3 与 §:6）：
```
## Status: Accepted — the complete LSQv2 ruling record, 8 sections: **Q1–Q40** (§1–§11) ...
Terms recorded in `docs/superpowers/o3_execute/CONTEXT.md` (the 30+ term records under
"LSQv2 gather/scatter" and the 2026-10-04 rulings, Q1-Q40 across three sessions + the audit round).
```
实测：`grep -o 'Q[0-9]\+'` on ADR 0043 ⇒ **11 个 Q 号**（Q-1/Q-2/Q-3/Q-5/Q-8/Q-10/Q15/Q21/Q30/Q38/Q40）；on CONTEXT.md ⇒ **8 个**（Q6/Q7/Q12/Q13/Q14/Q21/Q26/Q30）；全 `docs/` 树 ⇒ Q0–Q40 **缺 Q17–Q20、Q22–Q24**。
为什么错：ADR 把 40 条主体裁决的**唯一记录位置**指向 CONTEXT.md（低一层的术语日志），而 CONTEXT.md 里根本没有 Q1–Q40 清单。10 个下游 agent 无法核对 Q17/Q33 等条目是否存在、落在哪。这是本评审对"可枚举权威清单"这一交付物的**根本性阻断**。
需要的裁决层级：**ADR 级**（把 Q1–Q40 以编号条目形式内联进 ADR §1–§11，或明确声明 "Q 编号仅为历史引用，无独立约束力，约束力以 §1–§19 正文为准"）。

**B-5. §14 G-13 与 §17 g-13 是同号不同主题；G-13/G-10/G-1 与 g-13/g-10/g-1 大小写碰撞**

证据（ADR 0043 §14 G-13:151 与 §17:186）：
```
- **G-13 — the cross-line scalar store's high-side Nack / re-inject.** ...
- **g-13** — the **VSQ head walk** owns the R2/R3 drain-then-trap and computes `elem` from the
  faulting cflow's identity (`vstart = uop_idx·(VLEN/EEW) + elem`).
```
同类：`G-1`（§14 第三 RAW fire 站点）vs `g-1`（§16 cflow generation 节奏）；`G-10`（§14 cancel 信用返还载体）vs `g-10`（§19 `barrier_processed` setter）。
为什么错：四组同号不同主题、仅靠大小写区分，且 ADR 正文引用时大量写作 "`[g-22]`"、"`[g-6]`" 等裸号。下游按 "g-13" 检索会同时命中被取代的 G-13（跨 line 高侧）与生效的 g-13（VSQ head walk），而前者**已被 §15 R4 作废**。
需要的裁决层级：**ADR 级**（为 grill flag 与 closure ruling 建立不相交命名空间，并给 G-13 加 superseded 标记）。

**B-6. §15 R4 删除 UnalignQueue 后，`uop_drained` 等连带事实仍未进 Block_Spec**

证据（`grep -rl uop_drained`）：命中 LSQParentCL / PSQ / VSQ / StoreUnit / RAR / RAW / StoreSetCL **7 份**，**`LSQv2_Block_Spec.md` 不在其中**。
为什么错：§16 g-P5 要求新增 parent W-row "PSQ → VSQ: `uop_drained(tid, vsq_id)`"；Block_Spec 是全集合的 W-row 与不变量登记处（"Block §2 是每个常量的唯一来源"）。该裁决在 Block 层**无 normative home**，与 §17 regint 记录的 "unhoused data" 缺陷同型。
需要的裁决层级：**ADR/Block 级**（指明 `uop_drained` 的 Block §3.6 W-row 归属，或声明它只在 parent 登记）。

### M 级（会误导）— 7 条

**M-1. §2.3 "ORB 容量独立于 PSQSize" 与 §17 `ORBSize = PSQSize/4` 冲突**

证据（ADR 0043 §2:25 / §17:184）：
```
ORB sizing is for the dispatch→STA window only (constant, independent of PSQSize).
...
- **Sizing (g-2, g-3, g-4, g-V3, S1a):** `ORBSize = PSQSize/4` (16 at parity — the ORB must
  absorb one uop's over-reservation, ≤ `MaxFlowNum`, plus slop); ...
```
为什么错：两句不能同真。无 supersede 标注，"以哪节为准"只能靠"数值胜过形容词"推断。
需要的裁决层级：**ADR 级**。

**M-2. §17 "the grill list CLOSED" 被 §18/§19 立刻否证**

证据（ADR 0043 §17:182 / §18:195）：
```
### 17. `[g-*]` grill — batches 3–4 + singletons (2026-10-06) — the grill list CLOSED
...
The grill pass left three items flagged because no authority ruled them. All three are now ruled.
```
为什么错：§17 标题宣称清单已闭，紧接的 §18 说还剩三条无人裁决，§19 又裁两条。Status 行的 "ZERO OPEN FLAGS" 是**终局**结论（对），但 §17 的 "CLOSED" 是**当时**结论（错），且未加时间戳区分。
需要的裁决层级：**ADR 级**（把 §17 标题改为 "batches 3–4 + singletons"，删 "CLOSED"）。

**M-3. 55 / 36 / 15 / 3 的计数不成立**

证据（ADR 0043 §16:170）：
```
The 55 `[g-*]` flags harvested from the 15 specs (36 open / 15 closed / 3 double-booked)
are grilled here, batched.
```
为什么错：`36 + 15 + 3 = 54 ≠ 55`。且 ADR 正文出现 **53 个不同 `g-*` 标识**，无一处标注 open/closed ⇒ "36 open" 既算不对也无法核对。Status 行的 "all 36 open flags" 因此不可验证。
需要的裁决层级：**ADR 级**（修正计数，或附登记表）。

**M-4. ADR 0042 未标 superseded，但其 `sq_snap` 定义在 LSQv2 下已被 §12 R1 重写**

证据（ADR 0042:5 / ADR 0043 §12 R1:119）：
```
**Extended by [ADR 0043] §3/§10 (2026-10-05, LSQv2):** ... re-keys the ordering frontiers to
VSQ-id prefix pointers (§10) ... This ADR remains the live record for the v1 model.
...
**R1 — `sq_snap` includes the instruction's own reserves** ... `sq_snap` = the VSQ allocation
frontier at the **instruction's** dispatch position, taken **before the instruction's own
SQ/LQ halves reserve**.
```
为什么错：ADR 0042 Design B 的 `sq_snap` 是 **SQ 分配快照**；ADR 0043 §12 R1 把它改成 **VSQ 分配前沿且在自身预留前取**。这是改变而非扩展（"extended" 字样会让读者以为两者可叠加）。ADR 0041 有对称的 "Superseded (partial) by ADR 0043 §10" 标注，**0042 没有**。
需要的裁决层级：**ADR 级**（给 ADR 0042 加 "partially superseded for LSQv2 by ADR 0043 §12 R1"）。

**M-5. ADR 0027（STA/STD 路径 + SQ FSM `committed`）被实质改写但零引用**

证据（ADR 0043 §8.6:77 / §12 R4:122）：
```
- **STD routing** — STD stays uop-granular (`vstd[uop]` latch); a per-cflow `write_data` loop
  routes bytes via the STA-computed element→cflow map ... **STD-before-STA**: early STD data
  is temp-stored in an ORB entry (data-only, no line yet) ...
...
**RETIRE** ... the entry **stays `allocated`**. **FREE/DEALLOC** ... clears `allocated` ...
```
为什么错：ADR 0027 的 SQ FSM 终态是 `committed`，ADR 0043 §12 R4 用 RETIRE/FREE 双事件取代；STD 也从单一路径改为 uop 粒度 + per-cflow 路由 + ORB 暂存。ADR 0043 **完全不引用 ADR 0027**（`grep 'ADR [0-9]\{4\}'` 只有 0003/0022/0024/0041/0042/0043）。
需要的裁决层级：**ADR 级**（在 §8/§12 加对 ADR 0027 的 supersede/extend 标注）。

**M-6. ADR 0021（TLBI 全 flush、C10 分页边界 split）与 §11.1 的 stale-on-entry 无裁决关系**

证据（ADR 0043 §11.1:103）与 ADR 0021（Status: Accepted，未 superseded）：
```
- **TLBI: stale-on-entry + epoch** (closes A-20, SG-1/2/3, HD-4/5): stale marks live on LRQ
  (load cflows) / PSQ+ORB (store cflows) entries ... `tlbi_sync_comp` = zero stale entries
  across the three structures.
```
为什么错：ADR 0021 的 C3 是"TLBI 全 flush eager + 子块拥有 + sync barrier"，C10 是"分页边界 split、无 forward、per-fragment CAM"；ADR 0043 用 per-entry stale + epoch 取代 flush，并用 "64B line 不跨 4K 页" 消解 split 前提。两者都 live，无裁决说明哪条管辖 LSQv2。
需要的裁决层级：**ADR 级**。

**M-7. 计划 Rev S3 的 9 条 X-\* 冲突决议与 B-14/B-15/B-16 在 ADR 中零覆盖**

证据（plan §1:44-66 / §5:307-309）：
```
| # | Surface | A | B | C | Resolution |
| **X-1** | `write_addr` payload ... | item 12: add `fence_store` bit | B-8: add `vec_active`
  field | — | **One combined edit.** ...
| **B-14** | Strike "capped by `vl`-derived participation" from Block §3.5(a) #1 ...
| **B-15** | TestbenchInjection §3: `numLsElem` computed from `(VLEN, EEW, vecMode, nf)` ...
| **B-16** | State "`vecMode` is fixed by the instruction form at decode ...
```
为什么错：Rev S3 说 "ADR 0043 supersedes this plan-set's **vector sections**"，但 X-1…X-9 与 B-14/15/16 分别属 §1（cross-fix）与 Gate-3（verification），**不在 "vector sections" 的显然范围内**。ADR 0043 对 X-\* 与 B-14/15/16 **零引用**，而其机制结论（§10.1/§11.3 消解 `fence_store` bit）与 X-1 直接相反。叠加 "ADR > plan" 的权威链，这 12 条已立决策的存活性不确定。
需要的裁决层级：**ADR 级**（明确列出被 supersede 的 plan 决策 ID，或声明 plan 的 Gate-3/X-\* 行仍有效）。

### m 级（表述瑕疵）— 5 条

**m-1. Status 行 "237 行" vs 实际 238 行** — 无害，但 Status 行是权威自述，建议修正。

**m-2. Status 行的章节映射不完整**：写 "R1–R4 (§12)"，但 R1 另在 §8/§13/§15 出现、R3/R4 另在 §14 出现；写 "R5/R6 (§13)"，但 §13 另含 R1 AMENDED。建议在 Status 行加 "（R 标签在三套命名空间中复用：`§8 R1–R3` 提交规则 / `§12 R1–R4` Gate-2 / `§15 R1–R5` Wave-2；引用须带节号）"。

**m-3. Q 编号书写形式不统一**：`Q-2(b)`、`Q-3-amended`、`Q15`、`Q21`、`Q38`、`Q40` 混用连字符与无连字符，且 `Q-2` 与 `Q2` 是否同一条无法确定。

**m-4. §11.9 退役 `st_data_ready_vec` 与 §16 g-L11 新增 `data_ready_frontier` 的关系未说明** —— 建议加一句 "the retired `st_data_ready_vec` was the v1 single-slot vector publication; `data_ready_frontier` is the VSQ-id prefix pointer over the per-entry data-ready fact — not a revival."

**m-5. §17 g-frag1 令"保留已死 `is_frag1` 位"与 §15 R4 "删除 high-side `is_frag1` pass"是两件事**，ADR 未在同一处区分，易被读作"保留 high-side pass"。

---

## 10. 给下游 10 个 agent 的核对提示

1. **不要用 ADR 0043 的 Q 编号做核对** —— 它们不可枚举；用本文件 §2 的 `§x.y` / `§NN.ID` 编号。
2. **遇到 UnalignQueue / `uq` / `xhold` / high-side `is_frag1` pass** ⇒ 一律按 **§15 R4**（已删除）判，规格中应为 0 命中；ADR §7/§11/§14 G-13 是陈旧文本。
3. **遇到 nuke 后的重放地址** ⇒ 按 **§14 G-6**（squash + refetch），§13 R5 的那半句是错的。
4. **遇到 cancel 信用返还** ⇒ 按 **§15 R1**（PSQ 计算，payload 无 `credit_return` 字段），§14 G-10 已废。
5. **引用 `g-N` 时必须带大小写与节号**（`§14 G-13` 已废 vs `§17 g-13` 生效）。
6. **scalar store 的 `nsLsElem` = 2**（§15 R4），不是 1。
7. 若在某份规格中看到仍按 ADR 0035 用 `sq_idx` 键 LFST，或仍写 `sq_idx`/`rob_idx` 重键 ⇒ 那是 B-3 的落地面，需上报。
8. 若在某份规格中看到 X-1 的 `fence_store` bit 或 B-14/B-15/B-16 的古早形态 ⇒ 那是 §H 的覆盖缺口面，需上报。
