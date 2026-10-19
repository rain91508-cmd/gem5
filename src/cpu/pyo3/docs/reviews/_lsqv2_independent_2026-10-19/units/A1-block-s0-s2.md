# A1 — LSQv2_Block_Spec.md §0–§2 独立评审（unit reviewer）

## 覆盖范围与总体评价

- 逐行通读 `LSQv2_Block_Spec.md` 第 1–277 行：preamble（1–25）、§0 Concepts and Invariants（28–91，含 37 个 concept 行 + I1–I20 全部 20 条不变量）、§1 Scope and Role（95–118，含 out-of-scope 表与 replay-cause 助记块）、§2 Parameters and Configuration（122–274，宽度表 15 行、§2.1 12 参数、§2.2 18 行 + VLEN tier 表 12 行、§2.3 16 参数、§2.4–§2.6）。登记规范性条目约 210 条（concept 行按子句拆分计数）。
- 已核对且干净的方面（覆盖率证据）：§0 不变量 I1–I20 编号连续无缺口；§2.2 parity 列 120/96/56/120/128/64/16 与 line 21 的 V13 列表逐值一致；§2.4 MinimalLsqV2Config 的 9 个值与 §2.2 "Scaled-down" 列逐值一致；`NSQSize ≥ MaxFlowNum + 2·(StoreInsertPorts−1) = 22` 与 `PSQCredits` 计算（parity 80 / scaled 24）算术自洽；`NsLsElemW = 5`、`VSQIdW = 9`、`2^(m−1) = 256`、`BankAddrW = 2/1/0`、`SSIDW = 6 = log2(LFSTEntries)` 均可从 §2 公式重算得出；I17 的 stall 公式确为 I1 admission 合取式的逻辑否定；line 42/49 的 VSQ-id/sq_phys_idx 宽度声明与 §2 表一致；`drain → C_ST`、`visibility → C_RAW` 等 frontier 消费者映射与 §3.6（line 424–425）大部分一致；§0 的 `§6.2 step 6`、`§3.5(a)`、`§3.6`、`§7` Hygiene（685）、`§4` 的 `g-testplan` note（470）等内部交叉引用均可解析；line 13 的"14 个 sub-block/injection specs"与 §4 实际条目（14 个不同文件）相符；I10 引用的 `StoreToDCacheReq` 8 字段签名与 §3.1 line 313 逐字段一致。
- 总体判断：**不一致、不完全自包含、存在重复漂移**。§0/§2 的语义密度已超出可单遍实现的范围：三条 Blocker 级直接冲突（load 侧 age key 的位段抽取在非 2 幂容量下不成立、同一 ORB 单元格给出两个互斥值、`canWB ⇒ allValid` 与 retire gate 互斥），另有 14 条 Major 集中在"定义外包给子块 / 同规则多副本已漂移 / §2 自称唯一常量来源却缺关键常量"。ADR 0043 只能救 F-14（ticket 编号）以外的大部分引用悬空问题——但它自己也参与了一个循环引用（F-15）。

---

### F-01. 非 2 幂 `VLQSize` 下 `LQIdW`/`LQIdxW` 的"低位即 slot index"不成立
- 严重度: Blocker
- 类别: 1 / 3
- 位置: LSQv2_Block_Spec.md:130 / :131 / :133（对照 :134）— §2 宽度表
- 证据:
  > `LQIdxW` … the VLQ **slot index** — the low `IdxW(VLQSize)` bits of the load-side key
  > `LQIdW` … the slot index stays the low `IdxW(VLQSize)` bits … the `2·VLQSize` form holds only when VLQSize is a power of 2 (at VLQSize=120, 2^(m−1)=256 ≠ 240)
  > `VsIdxW` … `n` bits … (128 is a power of two, so the modulo lines up)
- 问题: store 侧明确以"128 是 2 的幂"为位段抽取的前提，load 侧却把同一句话写成无条件规则；`VLQSize = 120`（parity）与 `24`（scaled）都不是 2 的幂，`id mod 120 ≠ id & 0x7F`，且 9-bit id 序列在 120–127、240–247 等处出现空洞，与 line 134 "the sequence stays contiguous" 冲突。按文本实现会得到错误的 VLQ slot 与 age 比较。ADR 0043 §20 G-33 只裁定了宽度与 liveness gate，未给出非 2 幂的 id↔slot 映射，救不了。
- 建议: 以 §2 `LQIdW` 行为唯一来源，改写为 `slot = id mod VLQSize`（显式取模，非位段）或强制 `VLQSize` 为 2 的幂并把该约束写进 §2.6；同步修正 line 134 的 contiguity 论断与 `LQIdxW` 行的"low bits"措辞。

### F-02. `ORBSize` 同一单元格给出两个互斥值，且"scaled tier"是不存在的第三方
- 严重度: Blocker
- 类别: 1 / 7
- 位置: LSQv2_Block_Spec.md:190（对照 :246、:259、:210、:663）— §2.2 / §2.4
- 证据:
  > | PSQ ORB | `ORBSize` | **16** = `PSQSize/4` | **8** = `PSQSize/2` (**tier override, ADR §20 G-46** — minimal only; parity/scaled keep `PSQSize/4`) |
  > §2.4：`MinimalLsqV2Config`: … **`ORBSize=8` (= `PSQSize/2` … parity/scaled keep `PSQSize/4`)**
  > §7:663：`== PSQSize/2` (8 scaled — the §20 G-46 override)
- 问题: §2.2 只有 Parity 与 Scaled-down(§2.4) 两列，而 §2.4 唯一的非 parity 配置名字就是 `MinimalLsqV2Config`；因此"minimal only；parity/scaled 保持 /4"与同行 Scaled 列填 8（=/2）不能同时成立。line 255 自证其后果：取 /4 ⇒ ORB=4 ⇒ `PSQCredits = 20 < 22`，直接违反 §2.6 的 dispatch-bundle 约束。文本无法同时满足。
- 建议: 删除"parity/scaled"这一幽灵 tier 措辞，把配置统一命名为 `Parity` 与 `MinimalLsqV2Config`，并在 §2.2 表格内只保留一处取值（8）；唯一规范来源定为 §2.4，§2.2/§2.6/§7 的对应句改为一行指针。

### F-03. `canWB ⇒ allValid` 与 R1-amended retire gate 冲突，并使 PSQ drain 判据退化为死条件
- 严重度: Blocker
- 类别: 1 / 5
- 位置: LSQv2_Block_Spec.md:44（对照 :67、:75、:547、:548）— §0 `allValid` 行
- 证据:
  > the PSQ drain cursor's eligibility test is `allocated ∧ canWB ∧ (allValid ∨ has_exception ∨ sc_failed)` (PSQ §3.5) and `canWB` … is never set for a uop whose cflows are not `allValid`.
  > §6.2 step 4（:548）"only when **all three conjuncts hold**: `executed` …, its cflows are **PSQ-resident** …, and its **RAW check has completed**"
  > §6.2 step 3（:547）"STD … (order-independent vs STA, ADR 0027)"
- 问题: retire gate 在三处（§0 canWB 行、I4、§6.2 step 4）都不含 `dataValid`，而 STD 明确可与 STA/retire 异序；故 "canWB 只在 allValid 时置位" 为假。若按 line 44 实现，PSQ §3.5 的 `(allValid ∨ …)` 项恒真，drain gate 中唯一等数据的条件变成永不可达的死规则。
- 建议: 删除 line 44 后半句，唯一来源定为 §0 `canWB` 行 + §6.2 step 4；`allValid` 只保留 `addrValid ∧ dataValid` 的定义与 drain 用法。

### F-04. 跨 line 的 scalar load 被规定为"1 flow / 1 cflow"，与 cflow 自身定义矛盾
- 严重度: Major
- 类别: 1 / 3
- 位置: LSQv2_Block_Spec.md:34（对照 :35、:64、:83、:86）— §0 Flow / Cflow 行
- 证据:
  > a scalar **load** is one flow (one cflow; a line-crossing load keeps its two-pass high-side completion splice, which is a pipeline splice and **not** a second cflow)
  > **Cflow** … ALL active element bytes of one uop that fall into ONE 64 B cache line … **One dcache beat per cflow.** … coalescing is by **line membership**
  > I12 *Check:* scalar loads are uniform (1 flow = 1 cflow = 1 LRQ entry)
- 问题: 跨 64 B line 的 load 必须访问两个 line、发两次 beat（store 侧同理被裁定为 2 flows/2 cflows，理由"alignment is runtime-unknowable at dispatch"对 load 同样成立却被否定）。按 cflow 定义它应为 2 个 cflow：占 2 个 LRQ entry、需 2 次 `translate_req`、`dcache_load_pa_req` 的 `is_frag1` 与 `nsLsElem = 1` 的记账关系全部悬空。实现者只能二选一，且两种选择给出不同的结构占用。
- 建议: 在 §0 `Flow` 行二选一并写明：(a) 跨 line load = 2 cflow（则 `nsLsElem(load) = 2`、I12 检查行与 §2.1 需同步）；或 (b) 保留 splice 语义，则必须在 `Cflow` 行显式加"scalar load 跨 line 是 line-membership 规则的例外"并给出 LRQ/beat/translate 的计数规则。唯一来源 = §0 `Flow`+`Cflow` 行；§1 line 97、§6.1、LoadUnit 侧只作指针。

### F-05. §0 把五个 frontier 的定义整体外包给子块，与自身权威排序和"自包含"声明互斥；`drain` frontier 在 §0 无定义行
- 严重度: Major
- 类别: 4 / 1 / 2
- 位置: LSQv2_Block_Spec.md:51（并 48、52、53、54、55、56）对照 :13、:17 — §0
- 证据:
  > **VSQ-id frontiers** … **Definitions: PSQ §3.8 (cited, not restated here).**
  > line 17：**Authority order: plan-set R9 > spec-set S3 > this block spec > sub-block specs**
  > line 13：**Self-contained:** every rule needed to implement this block is stated here or in one of the 14 sub-block / injection specs
- 问题: line 52/54/56 各自再声明 "Definition: PSQ §3.8"，line 53 声明 "Definition: PSQ §3.5"——即本 spec 的 §0 vocabulary 只是 gloss，真正的定义在**层级更低**的文档；这与 line 17 的排序（block spec > sub-block specs）构成方向性倒置：子块文本与 §0 冲突时，权威归 block spec，内容归子块。另外五个 frontier 里 `drain` 没有独立 concept 行（只有语义不同的 `drained`），而 `C_ST`/AMO-DRAIN 的正确性依赖它。§0/§2 还引用 `DTLBProbeCL §3.5`（line 146）等不在"14 个"名录内的 spec。
- 建议: 把五个 frontier 的 fold 定义上收为 §0 的唯一规范来源（PSQ §3.8 改为指针），并补 `drain` 行；或在 line 17 显式声明"定义归属可下沉，冲突时以子块定义为准"的例外，二者必须择一。同时把 line 13 的 "14" 更正为实际被引用的 spec 全集。

### F-06. `sta_done` / 空集虚真论证在 §0–§2 内重复约 14 处，且副本已漂移
- 严重度: Major
- 类别: 6
- 位置: LSQv2_Block_Spec.md:47、48、51、52、53、54、55、56、57、67、75、88、89、267 — §0 / §2.6
- 证据: 前 277 行内 "vacuous" 13 次、"empty-set" 4 次、"sta_done" 49 次；同一条 maxim "**A pre-STA entry HOLDS; a drained entry LEAVES**" 完整出现在 47、51、75、88（57 为变体）。
- 问题: 同一规则被 14 处分别重述，且措辞已实质分叉——line 53 用 "settled `psLsElem = 0`" 表述 placeholder/零参与 store 的豁免，line 55 用 "candidate set 排除 (with store bytes)"，line 88 又补 "never settled out of one either"；line 55 与 line 88 对 zero-cflow placeholder 的排除理由分别写成 "never calls write_addr" 与 "the `st_addr_ready`/`data_ready` '(with store bytes)' form"。多副本 + 分叉是最高危的重复形态。
- 建议: 唯一来源 = §0 `sta_done` 行（定义 + 虚真论证 + HOLD/LEAVE 格言）与 `drained` 行（carve-out）。其余 12 处删除论证，只留 "见 §0 `sta_done`"；§2.6 line 267 只保留 assert 句。

### F-07. 同一 §0 内两行给出 squash 回授所需 `nsLsElem` 的两个不同来源
- 严重度: Major
- 类别: 6 / 1
- 位置: LSQv2_Block_Spec.md:41（对照 :266、:47）— §0 `PSQCredits` / §2.6
- 证据:
  > **The squash increment's AMOUNT is computed by the PSQ** (ADR §15 R1: it knows `nsLsElem` from `write_addr` …)
  > §2.6:266 "**`reserve_credits` is keyed by `vsq_id` … as R1 was originally written the **pre-STA** branch had no key at all — `reserve_credits`' payload carried no `vsq_id` and `sta_nsLsElem[vsq_id]` is written only by `write_addr`, which a pre-STA-squashed uop never reached**"
- 问题: line 266 明确指出"从 write_addr 取 nsLsElem"正是 M2 关闭的缺陷，line 41 仍把该说法作为规范正文，未附 pre-STA 分支；两处对同一 mutator 给出不同数据源。且 line 47 引用的 `nsLsElem_resv[vsq_id]` 在 §0/§2 无定义行（悬空字段名）。
- 建议: 以 §2.6 line 266 为唯一来源，把 line 41 改写为"`nsLsElem` 取自 admission-edge 锁存（`nsLsElem_resv[vsq_id]`，见 §2.6），pre-STA 全额返回、post-STA 按 `psLsElem_latched − k` 返回"；并在 §2 或 PSQ §2 给 `nsLsElem_resv` 一个正式字段行。

### F-08. 用 per-instruction 常数声称 per-in-flight 表"exact"，与删除 `VecUopEntries` 的理由自相矛盾
- 严重度: Major
- 类别: 1 / 7
- 位置: LSQv2_Block_Spec.md:171（对照 :194、:193、:195、:259、:214）— §2.1 / §2.2 / §2.6
- 证据:
  > line 171: `VStdEntries = 8` covers **every instruction decode can legally emit** — it is exact for those tables.
  > line 194: `VStdEntries` … one entry **per in-flight vector store uop** in STD delivery
  > line 195/259（删 `VecUopEntries` 的理由）: `uopNum_max` is a **per-instruction** constant … the table it sized held **one record per in-flight UOP across all instructions**
- 问题: §2 用完全相同的论证判定 `VecUopEntries = uopNum_max` 是 category error 并删除之，却同时宣称 `VStdEntries`（同一"per-in-flight-uop"语义）等于 `uopNum_max` 为 exact；`MergeBufferSize`（"one slot per in-flight vector load uop"）也只被 §2.6 的 `≥ uopNum_max` 约束。三条陈述不能同时成立。
- 建议: 统一按"per-in-flight"重算 `VStdEntries`/`MergeBufferSize`（上界应为 `VectorLsIqSize` 侧量），删除 line 171 的 "it is exact for those tables"；把 sizing 理由的唯一来源定为 §2.6，§2.1 `uopNum` 行不再声明表深度。

### F-09. §2 自称"every constant 的唯一来源"，但多个被规范性使用的常量无条目
- 严重度: Major
- 类别: 7 / 1
- 位置: LSQv2_Block_Spec.md:122、:124（对照 :35、:175、:176、:39、:40、:88、:267、:185、:186）
- 证据:
  > §2 标题：the folded config spec — single source of every constant / line 124: No `LSQv2_*` spec may define a local capacity/width constant
  > line 35: ONE 64 B cache line … a 64 B line never crosses a 4 K page
  > line 88/267: up to 3 cycles (RAW P0–P3) / `raw-check-complete` only ≥ 3 cycles
- 问题: 缺条目常量至少包括：**cache line 大小 64 B**（进入 `BankAddrW = log2(64/VLENB)`、`BytePresentW = 64`、cflow 定义、M5 的跨 line 触发条件）、**4 K page**、**RAW 检查延迟 3 cycles**（I17/I18/R1-amended 的正确性论证与 §2.6 assert 直接依赖它）、**scalar `nsLsElem` = 2 / 1**（line 39 给出裸数字，无参数、无公式，与 I2"no bare numeric capacity"冲突）、**`psLsElem` 的宽度**（只声明 `nsLsElem` 宽度 `NsLsElemW`）、§2.2 Organization 列里的 **16-bit / 24-bit CAM** 数值（无符号、无随 PA 宽度的推导）。
- 建议: 在 §2.1 增补 `LineSize`（64）、`PageSize`（4096）、`RawCheckLatency`（3）、`ScalarStoreNsLsElem`/`ScalarLoadNsLsElem`（2/1）、`PsLsElemW`、`RarCamW`/`RawCamW` 行；§2 是唯一来源，其余位置改用符号。

### F-10. `VectorLsIqSize` 无值，导致 `LsInstEntries` 及其 config-sweep assert 不可求值
- 严重度: Major
- 类别: 4 / 3
- 位置: LSQv2_Block_Spec.md:196（对照 :197、:261、:72、:608）— §2.2 / §2.6
- 证据:
  > `VectorLsIqSize` | *IQ-configured* | *IQ-configured*
  > `LsInstEntries` = `ceil((VectorLsIqSize + NSQSize) / 2)`
  > §7:608 "**§20 G-17 / `ls_insts_free` now has a value** … config-sweep assert that the record table's depth equals its §2.2 default … in **both** the §2.2 and the §2.4 configurations"
- 问题: 两个强制配置都没给 `VectorLsIqSize` 数值，故 `ls_insts[]` 深度（= 向量 load dispatch 的 stall 界）在 §2 内不可计算，§7 声称"now has a value"实际只能断言一个恒等式。`/2` 亦无推导：`uopNum = 1` 的合法向量指令使 in-flight 指令数等于 `VectorLsIqSize`，深度必然不足（行内已承认"stall bound"，但没承认公式在该模式偏低）。
- 建议: §2.2 为 parity/scaled 各写一个数值（或写 `VectorLsIqSize` 的推导式），并把 `/2` 换成有推导的形式（如按 `uopNum_max` 或对 `uopNum = 1` 取保守上界）。唯一来源 = §2.2 行；§7 的 G-17 条目降为指针。

### F-11. 参数组合可产生 0-bit 字段，编码规则缺失
- 严重度: Major
- 类别: 5 / 3
- 位置: LSQv2_Block_Spec.md:147（对照 :142、:149）/ :175 — §2 宽度表 / §2.1
- 证据:
  > `MaxThreads = 1` is what makes `TidW = IdxW(1) = 0` bits (the degenerate thread-id width) harmless
  > `BankAddrW` | `log2(64/VLENB)` | … (2/1/0 bits at VLEN=128/256/512)
  > `IdxW(N) := ceil(log2(N))`
- 问题: `IdxW(1) = 0` 使所有带 `tid` 的 payload 与 per-tid 结构落到 0-bit 字段，"harmless" 未定义其表示（省略字段？1-bit 常数？空 BitStruct？）；同理 VLEN=512 时 `BankAddrW = 0`。§2.6 也无"宽度 ≥ 1"的约束行。这是 §2 参数组合导致不可构造的一类缺口。
- 建议: 在 §2 定义 `IdxW(N) := max(1, ceil(log2(N)))`（或显式声明 0-width 字段的丢弃规则），并在 §2.6 加 `width ≥ 1` 的 config-sweep assert。唯一来源 = `IdxW` 定义句（line 149）。

### F-12. `head-fits` 一名两式：NSQ promotion 与 dispatch admission 用不同判据
- 严重度: Major
- 类别: 3 / 5
- 位置: LSQv2_Block_Spec.md:59（对照 :72、:88）— §0 NSQ 行 / I1
- 证据:
  > promotion is in VSQ order **when the counter covers the HEAD uop's worst case** … (**`head-fits` is the post-take term `avail − its_takes ≥ head.nsLsElem`**, ADR §20 G-28)
- 问题: promotion 边的自然判据是 `avail ≥ head.nsLsElem`（pre-take），但同一行把 `head-fits` 定义为 post-take。若实现者把 post-take 形式套到 promotion（`its_takes = head.nsLsElem`），条件变为 `avail ≥ 2·MaxFlowNum = 32`，而 §2.4 的 `PSQCredits` 上限只有 24 ⇒ head 永不 promote ⇒ NSQ 永不空 ⇒ dispatch 按同一行规则永久 stall。文本未声明 post-take 仅适用于 arrival。
- 建议: 在 line 59 拆成两条命名判据：`head_promotes` := `avail ≥ head.nsLsElem`（promotion 边）、`arrival_fits` := `avail − its_takes ≥ head.nsLsElem`（admission 边），并让 I1/§2.6 引用后者；唯一来源 = §0 NSQ 行。

### F-13. 单计数器组合读与同周期四个 mutator 的可见性未定义
- 严重度: Major
- 类别: 5 / 10
- 位置: LSQv2_Block_Spec.md:41、:72（对照 :266）— §0 `PSQCredits` / I1 / §2.6
- 证据:
  > the **parent reads it combinationally** for admission and holds no credit FF
  > every mutator is PSQ-side (parent W1 `reserve_credits(−nsLsElem)` at the admission edge, StoreUnit STA release `+nsLsElem − psLsElem`, PSQ drain `+1`/entry, cancel `+` …)
  > each request in a dispatch bundle sees the balance the earlier requests of that bundle left … (no stale-read window)
- 问题: "running `avail`" 只被保证在 bundle 内部（同一 cycle 多次 admission 之间）成立；同一 cycle 内 STA release / drain free / cancel 对 admission 是否可见完全未写。在 CL 5-layer（line 8）的 next-state 语义下，`free_credits` 是 FF，组合读只能看到 cycle 起始值 ⇒ "no stale-read window" 与"组合读"不能同时为真，除非 parent 内有一个未声明的组合累加器（而 line 41 又规定 parent 不持有 credit 状态）。
- 建议: 在 §0 `PSQCredits` 行写死一条同周期仲裁规则（建议：admission 只见 cycle 起始值 + bundle 内自身累加；release/free 自下一周期生效），并在 §2.6 的 single-owner 条目补 assert。唯一来源 = §0 `PSQCredits` 行。

### F-14. 规则以外部评审 ticket 编号为锚点，且 §7 的 gap census 不覆盖这套编号
- 严重度: Major
- 类别: 4 / 8
- 位置: LSQv2_Block_Spec.md:43、49、88、140、141、171、174、195、254（另 65、77–79、118、143）— §0 / §2 全域
- 证据: 前 277 行内 `BLK-*` 11 次、`F-41` 8 次、`C1-*` 3 次、`L2/L4/L7/L10`、`MC-11/MC-18`、`PT-H11/PT-H20`、`SG-5/SG-8`、`H4/H5/H6/H20`、`Q-5′`、`B-9/B-13` 各自成串；§7 line 681 的 census 只声明 "every `[GAP …]`/`[g-*]` flag"。
- 问题: 这些编号是被禁止阅读的 `docs/reviews/` 文档里的条目号，实现者无法解引用；而 line 254 的 "SG-8 closes"、line 88 的 "(BLK-01 — the operand is split…)" 实际承担了规则的正当性职能。另一处同类误锚：line 118 把"不存在的原因码"归给 **I10（no Sbuffer）**，与 I10 正文无关。
- 建议: 把规则本体写全后删除 ticket 编号（或统一降为文末非规范附录清单）；把 §7 的 census 扩展为"所有引用型编号必须有解析处"；修正 line 118 的 I10 引用为 LRQ §0/§3.2。

### F-15. "ADR §302" 与 "ADR §2.3 的引文" 均为悬空/循环引用
- 严重度: Major
- 类别: 4
- 位置: LSQv2_Block_Spec.md:72、:255（ADR §302）；:190、:210、:219、:254、:260（ADR §2.3）
- 证据:
  > ADR §302's within-bundle-subtraction rejection is restated on this premise
  > ADR §2.3's "independent of `PSQSize`" is the RATIONALE, not the size (reconciled at ADR §20)
- 问题: ADR 0043 只有 §1–§20，无 §302（该内容实为 §20 G-27）；"§2.3"在 ADR 0043 内也不存在——ADR line 235 把 "§2.3" 解释为 **Block §2.3**，而 Block §2.3 是 Ports 表，全文不含被引语句。两处引用互为出处、都指向不存在的位置，ORB sizing 的"已 reconcile"论证因此失去可定位前提。
- 建议: 把 §302 改为 `ADR §20 G-27`；删除"ADR §2.3's 'independent of PSQSize'"这一引用（或改写为本 spec 自足的 rationale 句），唯一来源 = §2.2 `ORBSize` 行。

### F-16. ROB-head 门控条件被两条独立机制携带，优先级未写
- 严重度: Major
- 类别: 7 / 3
- 位置: LSQv2_Block_Spec.md:82（对照 :118、:97、:297、:424）— §0 I11
- 证据:
  > the `head-authorization` term the NC pass derives locally … from the parent status publication table's `rob_head` row … AND its own `¬isCacheable(memory_type)` — no new port, no new FF
  > line 118: `C_SO` = **s**trictly **o**rdered (the load must BE the ROB head)；line 424: `rob_head` (a rob_idx — the C_SO wake …)
  > line 297：`execute_load` payload 含 `strictly_ordered, aq_class`
- 问题: 同一"等 ROB head"语义有三处来源——软件侧 `strictly_ordered`/`aq_class`（随 payload 传入）、`C_SO` 原因码、I11 新裁定的本地派生项。二者对一个既 `strictly_ordered` 又 `¬isCacheable` 的 load（NC atomic、`aq` NC load）谁生效、是否重复产生等待、`C_SO` 是否仍登记，均未写；功能重叠的两套机制应合并。
- 建议: 在 I11 增一句"NC 的 head hold 复用 `C_SO` 的 `rob_head` wake，`head-authorization` 仅是 `rob_head ∧ ¬isCacheable` 的组合缩写，不产生第二个等待"，并规定 `strictly_ordered` 与 `¬isCacheable` 不一致时以 `¬isCacheable` 为准（或反之）。唯一来源 = §0 I11。

### F-17. I17 的"每 gate 只读一个 frontier"律被 §3.6 的 `C_ST` 双 frontier 读法违反
- 严重度: Major
- 类别: 2 / 1
- 位置: LSQv2_Block_Spec.md:88（对照 :424–425）— §0 I17
- 证据:
  > *Check:* … **no gate reads a frontier other than the one named here.**（`C_ST` … waits on **`drain`**）
  > §3.6:425：`st_addr_ready` → **`C_MA`** … **and `C_ST`'s residual address-visible half**；`drain` → **`C_ST`**
- 问题: BLK-01 把"操作数分裂"当作缺陷并逐 gate 指派单一 frontier，而 §3.6 给 `C_ST` 加了第二个（address-visible）半边，等于恢复被禁止的"一个 gate 读两个 frontier"。两处必有一处错误，实现者无从取舍。
- 建议: 在 I17 明确 `C_ST` 的完整判据（`is_not_before(drain, sq_snap) ∧ is_not_before(st_addr_ready, block_ref)` 或删除 residual half），并让 §3.6 只作指针；唯一来源 = §0 I17。

### F-18. `is_not_before ⇔ is_before ∨ ==` 恒等式在对径点失效，前提未写成律
- 严重度: Minor
- 类别: 3 / 1
- 位置: LSQv2_Block_Spec.md:65（对照 :66、:90）— §0 predicate 行
- 证据:
  > `is_not_before(a, b) ⇔ ¬is_before(a, b) ⇔ is_before(b, a) ∨ a == b`
  > **The three are one predicate in three operand orders — stated so no reader has to re-derive them**
- 问题: 当 `(a − b) mod 2^m = 2^(m−1)`（对径点）时 `MSB(a−b) = MSB(b−a) = 1`，于是 `is_before(a,b)` 与 `is_before(b,a)` 同时为真，行内给出的两条等价式不成立；行文把它们写成无条件恒等。排除该点的条件是 line 66 的 liveness gate 与 `2^(m−1)` 安全距离，但那被写成"纪律"和另一行的说明，不是本行的前提。
- 建议: 在 predicate 行首加"以下等价式仅在 `|a − b| < 2^(m−1)` 且目标 live 时成立；对径点不可达由 I19 保证"，并把 §7 sweep 加一条 assert。唯一来源 = §0 predicate 行。

### F-19. 同一对象多个名字（含 §2 内部双符号与命名风格不统一）
- 严重度: Minor
- 类别: 9
- 位置: LSQv2_Block_Spec.md:49、:42、:132、:133、:50、:60、:66、:143、:151、:273、:250 — §0 / §2
- 证据:
  > `sq_phys_idx` | **The VSQ id** — one key space only（而 line 42 称之为 "VSQ id (age key)"、line 47/266 用 `vsq_id`、line 132 用 `sq_idx`）
  > `SQIdxW` = `IdxW(VSQSize)`；`VsIdxW` = `IdxW(VSQSize)`（同公式两符号）
  > sq_snap ≡ vsq_snap … spelled sq_snap in Block §2 and vsq_snap on the squash path / `ldWbPtr`（:60）vs `ld_wb_ptr`（:66）/ `commitWidth`（:151）vs `CommitWidth`（:273）/ `PMA_REGIONS`（:250）与全表 camelCase 风格不一致
- 问题: 名字含 "phys" 的键实际是虚拟 entry id（line 42 自己说"physical slot order is not program order"），§0 用 disclaim 而不是改名；`SQIdxW`/`VsIdxW` 是两个同值符号（重复目录条目）；`sq_snap/vsq_snap`、`ldWbPtr/ld_wb_ptr`、`commitWidth/CommitWidth` 均由文本主动合法化为两种拼写。
- 建议: §2 宽度表只留 `VsIdxW`（删 `SQIdxW` 行，`sq_idx` 作为字段名保留），在 §0 `sq_phys_idx` 行改为 `(alias) vsq_id — 历史拼写 sq_phys_idx`；全文统一 `ldWbPtr`、`commitWidth`、`PmaRegions`。唯一来源 = §2 宽度表 + §0 `uop_id`/`sq_phys_idx` 行的 alias 声明。

### F-20. 冻结接口"除 E1–E4 外不变"与 §2/§3 的 E5 + `cflow_hint` 冲突
- 严重度: Minor
- 类别: 1 / 8
- 位置: LSQv2_Block_Spec.md:13（对照 :177、:313、:312、§3 结构 331–416）
- 证据:
  > keeping the v1 **external interface frozen** except for the approved extensions E1–E4 (§3.2–§3.5)
  > line 177：ADR **§14 G-2** rules the **5th frozen-port extension**：`StoreToDCacheReq` gains a `VLENB`-wide beat-data field …
  > line 312：`cflow_hint` added by ADR §20 G-41
- 问题: §3 只有 E1–E4 四个小节，E5 无归属节；`dcache_load_pa_req` 另加 `cflow_hint` 实为第 6 处扩展。preamble 的冻结声明与计数已失效，会让 §1/§3 的读者低估接口变更面。
- 建议: preamble 改为 "E1–E5 + `cflow_hint`（§3.1 行内声明）"，并在 §3 增设 E5 小节或在 §3.1 表头统一列"扩展登记表"。唯一来源 = §3 的扩展小节 + preamble 一句指针。

### F-21. Variant 声明与文件实际结构互斥，且无 Timing / Control FSM 章节承载同周期断言
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_Block_Spec.md:30（对照 _TEMPLATE_CL_Block_Spec.md:6–9、:54–298、Appendix A:324–350）
- 证据:
  > This spec set follows `_TEMPLATE_CL_Block_Spec.md` **Variant B** … The set follows Template Variant B **as-is, including its §6/§8 shape**（Variant B §6 Test Obligations / §8 Open Items）
  > 本文件 §6 = End-to-end Flows、§7 = Validation and Cutover Gate、§8 = v1 Delta and Retirement
- 问题: 模板把 Variant B 定义为 sub-block 形态（`{Name}CL_SubBlock_Spec.md`），且 Variant B 要求 §1 Interfaces / §2 Internal State 并丢弃 §5/§6 Data-Flows/FSM；本文件是 `{BlockName}_Block_Spec.md`、有 §6 数据流、§1 是 Scope and Role，既非 Variant A 亦非 Variant B。deviation (a) 又把 Variant A 自带的 "§0 Concepts and Invariants" 当作偏离来申报。(b) 的"§§1–9 不 1:1"是 blanket 豁免，使模板契约不可判。结果是 Variant A 的 §4 Timing / §6 Control FSM 无章节，而 §0/§2 里有 20+ 处 per-cycle / same-cycle / ATOMIC / combinationally-read 断言（41、58、72、157、238、239）。
- 建议: 把声明改为"Variant A，申报两处偏离：§4 Timing 内容并入 §3.1 表列与 §6；FSM 分散于子块"，并为 §0/§2 的时序断言指定一个 Timing 归集处（新增 §4 或在 §9 内开 "Cycle-atomic claims" 小节）。唯一来源 = 该偏离声明本身。

### F-22. §2 目录中的无消费者/无值参数
- 严重度: Minor
- 类别: 7
- 位置: LSQv2_Block_Spec.md:174、:229、:234、:233、:146、:153（另 178、272–274）
- 证据:
  > `ElemIdxW` … **Reserved**: no LSQv2 normative consumer（但 line 34 正文用 `elemIdxInsideVd` 规定字节落位）
  > `DependentBroadcastWidth` | 4 | dependents-broadcast rate limit（全文仅此一处出现）
  > `NumFUs_Mem` | `LoadPorts + storeAddrPorts` = 5 | AGU count（scalar）
  > `EpochW` | config (`n`)；"never wraps"
- 问题: `ElemIdxW` 的"无消费者"声明与 §0 `Flow` 行的实际使用矛盾；`DependentBroadcastWidth`、`NumFUs_Mem` 在本 spec 无端口、无流程、无 §2.6 约束引用（`NumFUs_Mem` 还是另一对参数的纯别名，且属 IQ/FU 侧）；`ResponseBufferDepth` 默认 3 而 §2.6 只约束 ≥ 1，数值无规范作用；`EpochW` 既无值也无公式，且"monotone never wraps"与任意有限宽度不可能同时成立；`RollbackGroupSize` 行是"v2 不存在的常数"的墓碑，仍占目录位。
- 建议: 删除 `DependentBroadcastWidth`、`NumFUs_Mem`、`RollbackGroupSize` 三行（或移入 §1 out-of-scope/§9 conventions）；`ElemIdxW` 要么声明消费者（`elemIdxInsideVd`）要么删除；`EpochW` 给出公式或值并写清"CL 侧无界 int、RTL 侧由配置声明"的分工；`ResponseBufferDepth` 的约束改为 `≥ DTLBPorts` 之类可判式。

### F-23. §2.6 "machine-checkable" 清单含不可求值项，并漏掉已声明的 must
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_Block_Spec.md:263（对照 :167）
- 证据:
  > `VSQSize` / `VLQSize` ≥ their ROB share (unchanged).
  > line 167: `VLEN` … Must equal `VecDataWidth` of the register file.
- 问题: "their ROB share" 无定义、无参数行、无公式，出现在标榜 machine-checkable 的小节里；而 §2.1 的 `VLEN == VecDataWidth`（跨块 must）与 line 133/131 的幂次前提都未列入 §2.6 的 sweep 断言，等于清单既含不可测项又漏掉可测项。
- 建议: 把 line 263 改写为可判式（引用 ROB 深度参数或明确删除）；把 `VLEN == VecDataWidth`、`2^(m−1) > 存活跨度` 加入 §2.6；§2.6 为约束唯一来源，§2.1 行只留指针。

### F-24. tier 表的构造式与"tier invariant"被 §2.4 直接违反
- 严重度: Minor
- 类别: 1
- 位置: LSQv2_Block_Spec.md:254（对照 :209、:246、:219、:211）
- 证据:
  > **Every tier of §2.2's table satisfies it by construction** (`PSQSize = 4·MaxFlowNum` and `ORBSize = PSQSize/4` ⇒ `PSQCredits = 5·MaxFlowNum ≥ MaxFlowNum`; the scaled config's 24 ≥ 16 …)
  > line 209: The parity ratio `PSQSize/MaxFlowNum = 4` is the tier invariant.
  > §2.4: `PSQSize=16` 且 `MaxFlowNum` 不缩减（=16）⇒ ratio = 1
- 问题: scaled/minimal 配置同时违反 `PSQSize = 4·MaxFlowNum` 与 `ORBSize = PSQSize/4`，line 254 却称"every tier by construction"；line 219 又称未决项包含 LRQ tuning，而 line 211 已 rule `LRQSize = 8·MaxFlowNum` 为 tier default。另 line 254 的括注把 per-uop 界（≥ 16）与 bundle 界（≥ 22）混为同一数字（"80 ≥ 22 / 24 ≥ 16 / 80 ≥ 16" 交错出现），§7 line 663 同误。
- 建议: 删去"by construction"，改为"各 tier 逐一求值满足"；把 `PSQSize/MaxFlowNum = 4` 降为"仅适用于 VLEN ≥ 128 的 derived tier"；统一 §2.6/§7 的界表达式（分别标 `per-uop` 与 `bundle`）。唯一来源 = §2.6 的两条界。

### F-25. 规范正文保留变更史与删除线叙述
- 严重度: Minor
- 类别: 8 / 6
- 位置: LSQv2_Block_Spec.md:11、19、23、65、69、70、155、157、178、246、272–274（§0/§2 全域）
- 证据:
  > line 65：**STRUCK (the four-review response ordered this sentence DELETED — … it inverts 50.4% of reachable pairs)**
  > line 157: the pre-M5 text's "distinct `idx`" was **false by its own keying**
  > 模板 line 17：concise — no legacy interfaces, no change-history narrative
- 问题: 同一规则常以"旧文（删除线）+ 新文"两份并存（19/23/65/69/70/178/272–274），且 line 65 的删除线句子长达 2 行仍留在"唯一允许的比较式"声明旁边。这既违反模板契约，也直接制造 F-06 型漂移风险（读者可能实现在被划掉的分支上）。
- 建议: §0/§2 只保留当前有效文本，把裁定史统一移入 §8（该文件已有 v1 Delta / 裁定登记两处 home）；`reqNum`/`Range`/`ByteMaskW`/`LRQSize == VLQSize` 等已废条目从概念表删除，只在 §8 留一行退役记录。

### F-26. §0 以尚不存在的测试文件作为规范权威
- 严重度: Minor
- 类别: 5 / 4
- 位置: LSQv2_Block_Spec.md:79（对照 :68、:90、:143、:270）
- 证据:
  > I8 **STATUS: PENDING F-56** … No `pymtl3/o3-block-tests/LSQv2_*` directory exists yet, so **the pass condition cannot be satisfied today**
  > line 68: the test obligation is `test_vstart_resume.py` (`g-V6`) plus `test_first_fault.py`, **which already own it**
  > line 143: retagging … was rejected because the response must echo the tag (`test_translate_req_tag.py`'s round-trip assert)
- 问题: I8 自证所有具名测试均不存在，但 §0/§2 其它行已用"already own it / 的 round-trip assert"把具体测试文件当作正当性来源；规则的可观测性被挂在一个当前必然为假的引用上。
- 建议: 把这些句子改为"§7 登记的义务（尚未建立）"，或直接写出可观测断言本体（tag 必须回显、resume 时不产生 cflow）；权威唯一来源 = §7 义务行 + 本 spec 正文。

### F-27. `vl_eff` 自称"在此定义"，却用两个仅在子块定义的符号
- 严重度: Minor
- 类别: 4 / 3
- 位置: LSQv2_Block_Spec.md:37 — §0
- 证据:
  > `vl_eff := fault_elem` when `fault_elem ∈ (e0, vl)` (MergeBuffer §3.4 #3) … **defined here, not only in the MergeBuffer**
- 问题: `fault_elem` 与 `e0` 在本文件各出现 1–2 次且均无定义（`fault_elem` 的定义在 MergeBuffer 子块）；区间 `(e0, vl)` 的开闭亦未说明。该"唯一行"其实不可独立使用，与同行的 "defined here" 声明冲突。
- 建议: 在 §0 补 `e0`（= 本次执行的起始元素，通常 `vstart`）与 `fault_elem` 的定义及边界开闭，或删去"defined here"并把本行降为指针。唯一来源 = §0 `vl_eff` 行。

### F-28. §0 表格单元格文本结构缺陷（未闭合括号、句读断裂、超长单元格）
- 严重度: Editorial
- 类别: 8 / 3
- 位置: LSQv2_Block_Spec.md:52、:55、:65
- 证据:
  > line 52：… the parent §3.4 `st_addr_ready_frontier` row. its setter is RULED — …
  > line 55：… and not yet (`sta_done` ∧ all cflows PSQ-resident ∧ RAW check complete)** — and that is not **SETTLED**
  > line 65 单元格约 1.6k 词，含 4 层嵌套括号与两处删除线
- 问题: line 52 句号后以小写开始，说明有拼接时被吞掉的主语（读者无法确定 "its" 指 frontier 还是 clause）；line 55 的 `(` 无闭合，`∧` 的作用域因此不确定；`is_before` 单元格把定义、裁定史、误用警告、等价式混于一格，是最易被误读的位点（文本自己承认"the thing an implementer gets backwards"）。
- 建议: 补 line 55 的右括号并明确结合序；line 52 拆句补主语；把 line 65 拆为 `is_before` 定义行 + `is_not_before`/`is_after` 推论行 + 非规范的 misuse 注（移入 §9 conventions）。

### F-29. I16 的匹配律只覆盖 VSQ 侧，并引用无先行词的旧编号
- 严重度: Editorial
- 类别: 9 / 3
- 位置: LSQv2_Block_Spec.md:87 — §0 I16
- 证据:
  > requires line match ∧ bitmap overlap ∧ **different VSQ uop** … One rule replacing v1's AMO self-skip, **A's HD-2**, and the forwarding half of C-1.
  > NOT a load self-skip: two uops of one instruction are different VSQ entries
- 问题: 两个匹配点（forwarding CAM、RAW P1）中 store 侧判据写成 "different VSQ uop"，但 RAR 的 load-vs-load 匹配是否受同一 intra-uop guard 管辖未写（同一 load uop 的两个 cflow 位图重叠时是否匹配）；"A's HD-2" 在本文件无先行词（属外部 gap-report 编号，见 F-14 同类）。
- 建议: 在 I16 补一句 load 侧对应判据（"different VLQ entry"）并显式说明 RAR 是否在本律辖域内；删除 "A's HD-2"。唯一来源 = §0 I16。
