# LSQ v2 规范集 独立综合评审报告

- 评审日期：2026-10-19 启动，2026-10-20 定稿
- 评审对象：`src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md`（15 个文件，约 2.18 MB，逐行覆盖）
- 评审问题：这套规范是否 (1) 一致（consistent）、(2) 清晰无歧义且可实现（clear）、(3) 自包含（self-contained）、(4) 逻辑自洽可构造（logically coherent）、(5) 无重复规范/冗余功能，以及哪些高度相似项应当合并
- 评审性质：**独立评审**。全程未读取 `docs/reviews/` 下任何既有评审报告、`status.md`、`session_log.md`、`docs/superpowers/plans/**`，未读取或修改 `pymtl3/` 实现代码，未修改任何规范文件
- 证据链：24 个评审单元 + 9 份对抗复核，均在本目录 `units/` 与 `verify/` 下，第三方可逐条复核
- 结论一句话：**规范主干（标量 load/store 生命周期、age-key/frontier 框架、ORB-PSQ 两段结构、cflow 分解）设计是自洽且可实现的；但交付文本在"每拍速率-容量预算"、"信息载体是否真实存在"、"同一规则多副本已漂移"三处成体系地破了口，21 条经复核确认的 Blocker 使本规范集目前不能作为唯一实现依据定版。**

---

## 1. 评审方法与覆盖率（含可信区间声明）

### 1.1 四波流水线

| 波次 | 单元数 | 分工 |
|---|---|---|
| Wave 1 文件单元 | 11 | 主规范 §0–§2 / §3 / §4–§6 / §§–§9 四段；LSQParentCL §0–§2 与 §3–§8 两段；VLQ+LQSupport；RAR+RAW（含姊妹对照表）；LoadQueueReplay；LoadUnit；跨文件重复盘点 |
| Wave 2 文件单元 + 横轴 | 11 | VSQ；PSQ §0–§2 / §3 / §4–§8 三段；StoreUnit；StoreSetCL；MergeBuffer；VectorLSQ；TestbenchInjection；接口闭合性普查；术语/参数（后因 API 错误拆为两单元重发）；自包含/引用完整性普查 |
| Wave 3 对抗复核 | 7 | 配置与信用算术；squash/排序/每拍上界；向量数据面与 MergeBuffer 存亡；load 通路结构闭合；store 通路结构闭合；权威序与自包含 |
| Wave 4 补充复核 | 3 | id 宽度与孤儿边；端口 arity 与孤儿端口；重复站点实测 + 合并建议裁决 |

评审单元按"文件/分节"切分，横轴单元按"接口闭合 / 重复冗余 / 术语参数 / 自包含"切分，二者正交，可互相印证。

### 1.2 对抗复核漏斗（本报告可信度的核心）

单元评审天然会产出假阳性（长行密集文本中"看着矛盾"的比例很高）。因此所有 Blocker 级指控都经过**独立复核员回到原文推翻尝试**：复核员被明确授权"设法推翻"，并要求自验行号、实算数值。

| 阶段 | 数量 |
|---|---|
| 单元评审提出发现总数 | **747 条**（其中编号 F- 条目 718 条） |
| 单元评审提出的 Blocker 指控 | 约 81 条 |
| 送入对抗复核的高危指控 | **63 条**（按 9 个簇） |
| 复核后确认为 Blocker | **21 条** |
| 复核后降级为 Major | 26 条 |
| 复核后**推翻**（不应再提出） | 15 条 |
| 结构性裁决（非缺陷类） | 1 条（MergeBuffer 存亡） |

**结论：单元级 Blocker 的假阳性率约 62%（50/81 未成立）。** 本报告正文只采用复核确认或 ≥2 个单元独立命中且相互印证的条目；未复核的单元级发现集中在 §7 与 §9，作为参考而非结论。

### 1.3 覆盖与未覆盖

已覆盖：15 个 LSQv2 文件的分节结构、§0/§1/§2/§3/§4 全部规范性陈述（逐行）、§6/§7/§8 的角色与引用完整性、跨文件端口普查（52 个端口名 count 级 + 46 条边站点级）、§2 参数抽表 68 项 + 不等式 38 条（实算 54 项）、术语约 80 项、重复站点实测。

未覆盖（须诚实标注）：
- 各文件 §5（Simplifications）与 §8（Open Items）未做逐行深读，仅做角色与引用核对；
- 主规范 §1（Scope and Role）、§5（memoryType）只做了分类器完备性专项检查，未做全文论证审计；
- v1 规范（`LSQ_Block_Spec.md` 等 5 个文件）仅核对存在性与被引用站点，**其文本正确性不在本次范围**；
- ADR 0043 自身的裁决是否合理不在范围内——本报告只判"规范文本能否独立成立"；
- 实现代码与测试是否已按规范落地，未查（独立性约束）。

---

## 2. 五个维度的总体判断

| 维度 | 判定 | 依据摘要 |
|---|---|---|
| **一致性** | **不合格（局部冲突成体系）** | 21 条确认 Blocker 中 8 条是"同一事实两种规定、按哪种实现结果不同"（B-01/04/08/09/14/15/16/18）。冲突不是随机散布，而是集中在三类：每拍调用/速率预算、id/宽度空间、向量语义单位 |
| **清晰性** | **勉强可用，但有系统性噪声** | 裁决史污染可量化：LSQParentCL 79 对删除线、PSQ 61 对、MergeBuffer 52 对；复核结论是"读者仍能判定现行规则"（故记 Major 而非 Blocker），但 `interface` 与 `port` 全程未区分，导致 "≤1 call/interface/cycle" 这类承重规则**不可判定**（B-04） |
| **自包含** | **不合格** | 三处硬缺口：(a) v1 文件被声明 "deleted" 却仍在目录中被 v2 活引用 6 处；(b) `sre_id` 等关键 id 的定义实际只存在于 v1 `LSQ_Block_Spec.md:331`；(c) 幻影引用实测坐实 `ADR §302`×4、`ADR §2.3`×8、`§9.2` 死引用×12 文件、`RAR §110`、`LRQ §3.10`、Block 行号锚点 3 处全部错位 |
| **逻辑自洽可构造** | **不合格** | 21 条 Blocker 归为五类（计数见 §6）：速率/每拍预算不闭合 4、跨结构信息无传输边 4、假不变量导致死锁或死码 5、同一语义两套单位/两个所有者 7、门槛与编号不完整 1 |
| **重复/冗余** | **重复严重但多为形式性；结构性冗余 6 处，其中 3 处不应合并** | 跨文件 >100 字符逐字重复全集仅 2 行（形式性为主），但已坐实 6 处**实质性**冲突（副本漂移后含义不同）；§0 并非整句抄写（原指控不成立），真正该处理的是"引用纪律"与 6 处应上提/去重的簇 |

---

## 3. 已确认 Blocker（21 条，全部经对抗复核回到原文核实）

> 说明：每条给"冲突双方站点 + 后果 + 建议落点"。引用与行号均由复核员实测。

### 组一：每拍速率 / 容量 / 调用预算不闭合（4 条）

**B-01 `reserve_credits` 每拍上界两处互斥，强制激励下测试不可执行**
- 一方：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:41` + `LSQv2_LSQParentCL_SubBlock_Spec.md:60`（W1f）——"≤2 pairs / **ONE VEC CALL** per cycle"
- 另一方：`LSQv2_Block_Spec.md:266`（§2.6）、`:8:717`、`LSQv2_LSQParentCL_SubBlock_Spec.md:125`（§3.1 #2）、**PSQ 同文件** `:145`（§3.0）、`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:292`——"≤`StoreInsertPorts`"(=4)
- 后果：dispatch bundle `{16,2,2,2}` 实算需 **4 pairs/一拍**，是"≤2"的两倍；`LSQv2_Block_Spec.md:618` 又把该 bundle 写成强制激励 ⇒ 按 ≤2 实现则该激励无法发出，按 ≤4 实现则违反 PSQ/Parent 的 callee 契约。ADR §20 G-55 自身即含此矛盾，不能用作裁决。
- 建议：以 §2.6 的 bundle 界为唯一数值之家，把 PSQ §1.1 与 W1f 的 "≤2 pairs / ONE VEC CALL" 改为"单 call 携带 ≤`StoreInsertPorts` pairs"；同时保留 Parent §3.1 #2 已封堵的"两 edge 共享同一 `avail` 余额"表述（该句是对的，勿删）。

**B-02 RAW 检测的合法到达峰值 11/拍，服务率 1/拍，且无满时规则**
- 站点：`LSQv2_LoadQueueRAW_SubBlock_Spec.md:111`（§3.3，三 fire site 合计）、`:85`（§2，`P0Slots=18`）、`:133`（§4，服务 1/拍）
- 实算：3+4+4=11/拍 vs 服务 1/拍 ⇒ 净积压 +10/拍，`P0Slots=18`（本身即声明的单 call 容量）**2 拍填满**；PSQ `:245`/`:283` 明文拒绝再加队列；对照 RAR `:81` 有 s3 park 回压闭合。
- 后果：文中 "nothing is dropped" 无支撑；要么丢 nuke（漏检 → 旧值可提交），要么按未声明的 drop 实现。
- 建议：在 RAW §4 补"p0 满时的行为"三选一（回压 fire site / 提升服务率 / 显式 assert），并把选择与 §2 的 `LoadPorts`/`StoreAddrPorts` 一起登记为速率预算表；若选回压，须同步给出 fire site 的持有规则。

**B-03 PSQ→RAW 交换的每拍触发条件建立在已被划掉的前提上，且无速率界**
- 站点：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:245`（§3.6 site-2 的 (b) 项 "one swap per new issue"）vs 同文件 `:237`（G-25 已将该触发划掉）；standing exchange 无速率上界，单周期可达 `min(ORB,PSQ)`
- 实算：parity 档 `ORBSize=16` 时总到达 24 > RAW `P0Slots=18`
- 后果：容量校验整体失据；RAW §3.3 site-2 逐字复制了同一失效前提（见 §6 重复簇 R-4）。
- 建议：删 (b) 项，为 standing exchange 设每拍上界并把该上界登记进 Block §2.6 与 RAW §2 两处（只写一次、另一处引用）。

**B-04 "≤1 call/interface/cycle" 不可判定，且被自家 W4 行明文违反**
- 站点：`LSQv2_Block_Spec.md:76`/`:843`（"multi-call FORBIDDEN, never by repeated calls on one interface"）vs `LSQv2_LSQParentCL_SubBlock_Spec.md:65`（W4 `write_addr` "≤ storeAddrPorts+VStoreAddrPorts(=3) calls/cycle, superseding single-call list-payload"）vs Parent `:49` 前导（"≤1 call/port/cycle"，与同表 W4 行互斥）
- 关键：全套文本**从未定义** `interface` 与 `port` 是否为同一单位；callee 表列头 12 处写 "Port"、2 处写 "Method"、Caller 表又分裂为 "Port"/"Signal"（术语单元 X3a 实测）。PSQ 只有一条接口、无 per-lane 接口声明。
- 后果：多 caller 边（W19/W24）与多实例边（LoadUnit/StoreUnit 的 "per pipeline instance" 后缀）的每拍调用预算是 ×N 还是恒 1，实现者无从判定；StoreSet 侧 STA 一拍可达 3 次 `mark_store_addr_ready`、dispatch 一拍可达 4 次 `check_inst`/`alloc_store`（按 Block `:226`/`:228`/`:237` 端口宽推导；复核勘误：`check_inst` 上界应为 ≤8），与"单 `pending_*` 寄存器 + ≤1 call/interface/cycle"三者不能同时成立。
- 建议：在 Block §0 增加一条**计量单位定义**（"interface = 一条 CalleeIfcCL 方法；port = 一条 CallerIfcCL 物理边；每拍上界以 port 计"），把 I5 改写为该定义下的单一陈述，并逐边给出预算表；此项同时解决 C-组多条速率冲突。

### 组二：声明了机制，却没有信息载体（4 条）

**B-05 `ic_squash` 签名冻结为 3 参，无法承载 fan-out 所需的 2 个实参**
- 站点：`LSQv2_Block_Spec.md:305`（3 参冻结）vs `LSQv2_LSQParentCL_SubBlock_Spec.md:133-138`（§3.2 fan-out 需 4 实参）；`lq_snap` 已裁定占用 `boundary_pos`（Parent `:137`），**`vsq_snap` 与 `include_inst` 无载体**
- 放大面：`ic_include_squash_inst` 被 13 个文件 39 处消费，而 Block §3.1 登记 **0 处**；Parent `:26` 的 verbatim 绑定又把签名锁死
- 后果：order-8 的 at-or-after 覆盖（B-18）与 VSQ mark-walk 的边界语义都无法从输入获得——按文本不可构造。
- 建议：二选一并写进 Block §3.1（唯一契约之家）：(a) 把 `ic_squash` 加宽为 4 参并同步 Parent W1* 与 TB §3 的注入元组；(b) 让 parent 通过已声明的 VSQ 读边取 `vsq_snap`、把 `include_inst` 固化为常量并删除 39 处条件消费。方案 (b) 需先裁决 B-18。

**B-06 PSQ 的 `write_addr` 直接写 VSQ 状态，但无任何传输边**
- 站点：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:155`（§3 明写首 call 直接写 VSQ `entries[i].link_head`）；`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:38-42`（§1.1/§1.2/§1.3 无该入边）；Parent 全文 `grep link_head` = **0 命中**；PSQ `:124`/`:79` 又禁止 PSQ 自建该值
- 后果：跨结构写无 transport、无时序、无仲裁；同时双重违反 CL 分层纪律（Layer-1 只缓冲 / 不得直写他块 `state_*`）。
- 建议：把 `link_head` 的写入移到 VSQ 自身：由 VSQ 已声明的 insert/accept 输入推导（若信息不足，则在 Block §3.1 增补一条 VSQ→PSQ 或 PSQ→VSQ 显式边），并删除 PSQ 侧"直接写"的措辞。这是 §4 模板契约（`@update_ff` 唯一改写处）被文本破坏的最严重实例。

**B-07 LRQ 的 slot-hold 判据（G-16）不可观测**
- 站点：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:45`/`:167`——"free = marked ∧ no-in-flight-echo"；但该文件 §2 字段表（`:87-103`）**无任何 outstanding 状态**，§1.1/§1.2 端口表（`:41-63`）**无 echo 落地边**；被杀 pass 不驱动 enqueue（`:45` 自述），`tlb_hint_id` 出生为 None（`:98`）
- 后果：释放条件无从求值，条目要么永不释放、要么提前释放（与 PSQ `:42`/`:89`/`:94` 的 `tlb_txn` 表形成对照：store 侧声明了实现方式，load 侧没有）；VLQ `:213` 把 G-48 的全部交付压在此处。
- 建议：在 LRQ §2 增加 `in_flight_echo` 位（或复用已声明的 echo 边），并在 §1 登记该落地输入；若设计上决定"LRQ 不持 echo 状态"，则必须把 free 条件改写为可由现有输入合成，并同步修正 VLQ `:213`。

**B-08 squash mark 的载体 `cause=killed` 不在被锁定的 8 项编码内**
- 站点：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:25`（§0：8 个 cause 恰占满 3 bit，标注 UNCHANGED，实测集合为 `C_FF..C_RAW`，**不含 killed**）vs `:167`（§3.5："The mark (the squash's cause=`killed` write)"）；`:95`（§2 "one-hot at free"）随之不可满足
- 后果：mark 无编码之家。要么 3 bit 不够（宽度需 +1，牵动 §2 数值之家），要么需新增独立的 marked 位（§2 没有）。
- 建议：优先方案是在 LRQ §2 增设独立 `marked` 位并把 `cause` 用途限定为"释放原因"（这也符合 VLQ/RAR/RAW 已有的 marked-vs-freed 两态叙述）；若坚持 cause 编码方案，则必须同步 Block §2 的宽度条目并撤销 "UNCHANGED" 声明。

### 组三：不变量本身为假，导致门条件死锁或死码（5 条）

**B-09 `allValid` ⇒ canWB 的断言与三合取门定义互斥**
- 站点：`LSQv2_Block_Spec.md:44`（§0 `allValid` 行：canWB 仅在 allValid 时置位）vs `:67`/`:75`/`:548`（canWB = 三 conjunct，不含 dataValid），`executed` 落在 STA 边（VSQ `:84`、StoreUnit `:73`）；VSQ `:130-133`/`:141`（含 `:259` 测试义务）同口径
- 后果：按 `:44` 读，`has_exception` 的 entry（PSQ `:130`）永不得 canWB ⇒ head 永久卡死；同时 PSQ `:213` 的 `(allValid ∨ …)` 析取项成为**恒真死条件**。两处（`:44` 与 VSQ `:141`）是**假不变量**却带测试义务。
- 建议：以三合取定义为唯一真值，把 §0 `allValid` 行改为"allValid 是 canWB 的必要条件之一**吗**——否；其作用是 X"，并删除 VSQ `:141`/`:259` 的相应断言与测试。

**B-10 `addrValid` 除 `write_addr` 外无任何重新置位者 ⇒ TLB-miss 路径字面死锁**
- 站点：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:127`（§2 setter census，仅 `write_addr`，且只把 `nack:1` 列为例外）vs `:277`（§3.9 重试成功只说 "writes the address fields"）
- 后果：`:236`（§3.6 晋升门）与 `:213`（§3.5 `allValid`）都依赖 `addrValid`；TLB-miss 后重试成功的条目无法重新变 eligible ⇒ 永久滞留 ORB。
- 建议：把 §3.9 明确为 "`write_addr` 的第二次调用"（即重试走同一条 setter），并在 §2 census 中把该事件登记为 `write_addr(retry)`；这与 §6 的 `cflow-resident` 断言（`:191`）自然一致。

**B-11 `canWB` 的 walker 既不在九步相位序中，又与 §6 的 sole-setter 审计直接冲突**
- 站点：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:305`（§4.3 九步序无 walker，§3 称其 "runs on its own schedule"）、`:223`（§3.5 pop 清 `allocated`，无 re-seed 边）vs `:327`（§6 测试义务："`set_can_wb` sets exactly the uop's linked entries; sole-setter audit — no other writer"）与 `:46`/`:132`/`:188`（callee 只置 head，第二写者就是本结构 walker）
- 后果：两种实现（head 逐跳传播 vs 一次性集合置位）行为不同，且 §6 的测试**必失败**；若 head 先被 pop，后继永久失去 canWB ⇒ 不可恢复 wedge。
- 建议：先在 §3 定死一种机制（建议保留 walker 并改 §6 断言为"walker 是第二写者，其集合等于 uop 的 linked entries 之剩余"），再把 walker 纳入 §4.3 相位序并明确其在 pop 之前执行，否则 §3.5 与 §3.6 的先后不可判定。

**B-12 `scheduled` 的出生规则允许 `False`，而其前提词 "cause-free generation" 全文无定义**
- 站点：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:111`（"False for a cause-free generation"；该词全集仅 1 次命中，ADR 0043 中 0 次）vs `:96`（blocking 初值假）、`:153`（§3.3 谓词无 cause 项）、`:230`（反证测试：two-pass/double-free 是 §20 判为错误的行为）
- 后果：出生即可被选 ⇒ 重新打开 two-pass / double-free 危险，直接推翻 §2/§4/§6 的"birth 置 True ⇒ 排除双 pass"承重前提。
- 建议：删除 `:111` 的例外从句；若确有"零 cause 生成"这一合法情形，必须在 §0 定义它并给出与 `:230` 测试一致的谓词，否则按文本该例外只会被实现成缺陷。

**B-13 MergeBuffer 只有 1 个 `valid` 位，无法表达其规则所要求的两态**
- 站点：`LSQv2_MergeBuffer_SubBlock_Spec.md:68`（§2 仅 `valid`，且清除者含 squash）vs `:103`（§3.3 "marked-not-yet-freed 计为 occupied"）、`:96`（§3.2 #3）、`:138`（§4 物理释放）
- 后果：`mb_free_count` 的占用口径按文本不可实现（全库无计数式；对照 VLQ `:64`/`:47` 已把两态写清）。
- 建议：照 VLQ 模式补 `marked`/`occupied` 两位（或复用 `complete_pending`），并把 `mb_free_count` 的计数式写入 §4；同时给 `dst_initialised` 补读点（复核确认其"永不可读"）。

### 组四：同一事实两处规定，语义必须二选一（6 条）

**B-14 重命名目标寄存器的 partial write 被两个块同时以第一人称主张**
- 站点：`LSQv2_LoadUnit_SubBlock_Spec.md:121`/`:43`/`:267`（本块 direct partial write）vs `LSQv2_MergeBuffer_SubBlock_Spec.md:88`/`:136`（同一写）+ MB `:6`/`:43` 独占 `dst_initialised_set`（Parent W22 `:89`）；LoadUnit §1.2 `:82` 又把该数据边的 consumer 写成 MergeBuffer
- 实测站点共 **13 处**（非单元初报的 5 处）。无任何排除或优先句。
- 后果：两位实现者会造出两个写驱动者（双重写同一物理寄存器）或零个（都以为对方做）。
- 建议：**裁定写驱动归 LoadUnit，MB 降为 arrival observer**（与复核员 V-H 的独立结论一致），据此改 LoadUnit §1.2 的 consumer 字段、MB §3.1 #2 的第一人称句、以及 Parent W22 的归属说明。

**B-15 `create_vec_load.data` 的内容无生产者，而 WriteBack 仍按旧生产者取用**
- 站点：`LSQv2_Block_Spec.md:413`（§3.5(b) 规范写 "`data` is `VLEN` bits"，值写留 WriteBack N+1）vs MB `:95`/`:193`（装配已被划掉，并明示"data 内容是 Block §3.5(b) 的问题，此处不改"）；消费方 `WriteBack_Block_Spec.md:69` 指名"MergeBuffer §3.2 装配"——**该生产者已不存在**
- 后果：普通/zero-participation 完成路径 `squashed=False` 时，N+1 会用一个无生产者的字段覆盖到达路径已写入的寄存器（静默错值）。
- 建议：在 Block §3.5(b) 一次性裁定完成通道是"数据载体"还是"仅完成信号"；若为后者，必须改写 `WriteBack_Block_Spec.md:69` 并在 Block §3.5 声明值只经到达路径写入；若为前者，则须指定装配责任的唯一 home。这是全集中最典型的"三处都以为别人负责"。

**B-16 `vstart > vl` 同时被判为合法 RVV 与 hard-raise，且两侧都有红测**
- 站点：`LSQv2_TestbenchInjection_Spec.md:72`/`:162`（hard-raise，契约引 Block `:384` #4、VectorLSQ `:108`）vs 同文件 `:18`/`:166`/`:167`（all legal RVV、stub 必须能造）+ MB `:94`、VLQ `:188`、StoreUnit `:249`
- 后果：两条测试义务不可能同时满足；TB 注入器行为与块行为分叉。
- 建议：以 Block §3.5(a) 的 `vstart ≤ vl` 为唯一契约，把 TB §0/§6 的"legal"表述改为"越界值不得由 stub 产生"。

**B-17 `vstart` 单位公式 SEW 与 EEW 两版并存，widening 指令的 trap-resume 位置必有一族全错**
- 站点：`LSQv2_Block_Spec.md:578`/`:741`（`VLEN/SEW`）vs `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:142`/`:262`/`:317` 与 `LSQv2_VectorLSQ_SubBlock_Spec.md:143`（`VLEN/EEW`）
- 复核实算：VLEN=128、SEW=32、EEW=8、`uop_idx`=1、`elem`=0 ⇒ SEW 式得 **4**，EEW 式得 **16**；EEW 式使参与窗 `[16,8)` 为空，该 uop 走 vacuous 完成而**静默丢失续读**。MB `:22` 的 G-60 已裁定 SEW 单位，但四处公式未改。
- 建议：把 `vstart` 换算式收进 Block §0 作为单一规范式，其余站点改为引用；这是一次纯粹的文本订正，代价极小、收益极高。

**B-18 `is_after` 的严格语义与 order-8 要求的 at-or-after 覆盖互斥**
- 站点：`LSQv2_Block_Spec.md:65`（`is_after(a,a)`=false）；`LSQv2_StoreSetCL_SubBlock_Spec.md:124` 只用 `is_after` 且 squash payload 无 include 位；`LSQv2_LSQParentCL_SubBlock_Spec.md:162` 要求 "at-or-after per `ic_include_squash_inst`"
- 后果：include=1 时边界 store 自身的 storeList/LFST 项要等到异步 `free_store`（Parent row 8b）才清，违反 StoreSet `:121` 自证的 "nothing waits on a physical free"。
- 建议：与 B-05 合并处理（同一根因：payload 缺 `include_inst`）；若选固化常量的路线，则必须把 StoreSet §3.4 #1 改为 `is_at_or_after` 并在 §0 定义该谓词。

**B-19 `ls_insts[]` 记录 10 个字段无任何声明读点，且 store 侧无容量闸门**
- 站点：`LSQv2_VectorLSQ_SubBlock_Spec.md:110`/`:155`（"config holder"、"siblings still read"）vs `:116`/`:118` 与 LoadUnit `:121`（"never consulted / pure config holder / nothing downstream reads"）自相否定；`ls_insts_free` 只出现在 load admission 合取（Parent `:125`/`:126`、Block `:261`），store uop 也 latch 同一表 ⇒ 唯一后果是 Parent `:128` 的 tripwire hard raise
- 后果：一条正常 store 序列可触发硬 raise；同时 7 个 shape 字段实测无 reader（复核确认），属可删冗余。
- 建议：(i) 把 store 侧纳入同一 free 合取或明确 store 不 latch；(ii) 删除无读点字段，把保留字段的读者逐一点名（这是 §2 状态条目应满足的最低可追溯性）。

### 组五：流程放行早于状态就绪（1 条）

**B-20 多 cflow store 在"部分到达"即被四条 frontier 齐放行**
- 站点：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:294`（自认 "`sta_done` precedes the uop's full residency"）；而 `:191`/`:266`/`:268`/`:269` 的量词域都是"已链接集合"；`:194-197` 无 PARTIAL case；`:83` 的 `psLsElem_latched` 声明 "nothing outside §3.7 reads it"；`:371` 否认 run 不可分
- 后果：`M6` 使 `write_addr` 逐 cflow 分 `psLsElem`(≤16) 拍到达，第 1 拍即可满足 `st_addr_ready`/`data_ready`/`visibility`/`drain` 的全称量词 ⇒ 与 M1 当年封堵的 vacuity 漏洞同型，且被 §6 `:330` 证明该中间态可达。
- 建议：在 §3 引入显式 "run-complete" 判据（用已声明的 `psLsElem_latched` 即可，无需新状态），并把四条 frontier 的量词域改为"已完整链接的 uop"。

### 组六：切换门槛自身不完整（1 条）

**B-21 Gate 3 被当前提引用却无定义；W 行编号体系在 Block 与 Parent 之间断裂**
- 站点：`LSQv2_Block_Spec.md:615`/`:639`（把 Gate 3 当"gate suite completes"的前提）vs 全集仅一个 ADR 括号残词 "(file-listed)"，无工具、无断言；Parent §1.2b **实测 38 行真实集合**：`W1a–W1g, W2, W2a, W3, W4, W4a, W4b, W5, W6a, W6b, W7–W18, W18a, W18b, W19, W19b, W20–W25`；而 Block §7 使用 `(W1–W21)` 区间（丢 W22–W25 与 8 个带后缀行）并引用裸 `W1`（Block 内具体行指针 12+ 站、全集非 Parent 文件 61 处），`W0` 又是 Block 独有
- 后果：切换门槛不可判定（"completes" 为假），且 61 处 `W1` 引用在权威表中不存在——任何按行号核对的自动化 gate 都会误判。
- 建议：(i) 在 §7 补 Gate 3 定义或删除其前提地位；(ii) 由 Parent §1.2b 生成 W 行清单作为唯一真值，Block §7 与所有子块改为引用生成的行 id；(iii) 禁止裸 `W1`。

---

## 4. 已确认的 Major 清单（复核后仍成立，按主题聚类）

**A. 配置/参数（复核确认）**
1. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:103`（§2 free-list 行）仍写 "ORBSize 16 parity / **4** scaled"，与同格 "=8" 自相矛盾；这是 A-1 簇推翻后唯一残留（取 4 才真致 `PSQCredits=20 < 22`）。**必删。**
2. `Block §2.6:254`（"the ONLY liveness constraint"）与 `:255`（"strictly dominates"）同节互斥；`PSQ §8:394` 只是转述父规范。
3. `MaxFlowNum` / `LoadPorts`（`Block §7:646` 残留）/ `FlowIssueRate=1` 三套生成界并存；整集合原子生成 + scalar s0 之和 16+3=**19 > 16**，使 "k>MaxFlowNum 不可达故不 hard raise" 失效。
4. `RarP0Slots` 无 Block §2 行、只给 `≥LoadPorts`(≥3)，违反 `Block §2:124` 的"宽度/容量之家"纪律 ⇒ RAR `:128` 的 `N+1+RarP0Slots−1` 与 `test_staged_query.py` 数值不可钉。
5. `VectorLsIqSize` 全目录无取值（含 `IQ_Block_Spec.md:52`/`:1290` "no numeric default of its own"）⇒ `LsInstEntries` 与 `Block §7:608/663` 的 sweep 退化为同义反复。
6. 被单元/参数单元共同命中、算术独立复核支持的宽度退化：`BankAddrW = log2(64/VLENB)` 在 VLEN=512 档 = **0 bit**；`TidW = IdxW(1) = 0 bit`（两处独立提出：A1 与 X3b）。
7. `LQIdW` 行的安全距离表述与实算不符（256 id-unit ≡ 240 分配 = 2·120），RAR `:160` 的测试正是按 256 写——**结论被写反**（X3b 实算，未经二次复核，建议实现前手算确认）。

**B. 接口与端口（复核确认，已从 Blocker 降级但仍须修）**
8. `dcache_va_probe_resp`、`translate_result.l1_data` 实测**零消费者**；`translate_req.force_virt` 在 LSQ 侧**零载体**（发射行 StoreUnit `:68` 不含）⇒ 三个真孤儿。
9. `alloc_tlb_txn` 的"W 行身份"三处冲突（`Block:301` "NOT a Parent W-row" vs StoreUnit `:69` "(W4)" vs PSQ `:42` "(W4—write_addr family)"），签名三处逐字一致 ⇒ 判为记账不一致。
10. 向量 STA 的 `vsq_id` 未接线：Block `:401`/`:407`/`:409` 三次裁定经 `vsq_id_of` 且 store 侧 "closed"、VSQ §1.3 `:60` 明文列 StoreUnit 为消费者，但 StoreUnit §1.3 `:89` 的 "nothing else" 与之矛盾。
11. `reissue_out` / `lrq_reissue` 无 Parent W 行，但属**已裁定的设计选择**（LRQ `:71` "NOT on parent W2"、消费端 LoadUnit `:62` 有行）——只需在 Parent §1.2a 加一条 free-internal 说明，不算机制缺失。
12. PSQ zero-participation 信用返还挂在 PSQ `:51` 自陈"listener 不是本结构"的 `free_store`(W-8b) 上，**确无触发方**。
13. `free_store` 的 listener 在 VSQ `:148` 写 PSQ，与 PSQ `:51`、StoreSet `:52`、Parent g-P7 冲突（根源是 ADR `:350` 用词），且声明的 home「Parent §1.2b」经实测**不存在该边**（该边只在 §3.2 `:163`）。

**C. 结构与模板符合性（复核确认）**
14. **Block §0 自称遵循 Variant B，而 Variant B（模板 Appendix A 第 6 条）明令丢弃 §5 Data Flows / §6 FSM**；实测本文件 §6=End-to-end Flows、§7=Cutover Gate、§8=v1 Delta（`Block:30` 同行 "as-is incl §6/§8 shape" 与偏差声明 (b) 及实测自相矛盾）。FSM 类行为在 Block 层无槽位，只有 `:531` 一条显式 M-16 delegation。
15. §3.1/§3.5 两张端口表**无 Timing 列、无 latency rationale**（模板 Appendix B.2/B.3 与质量清单第 2 条要求）；3 个响应端口的速率写成 "≥ port width"（只有下界）；execute accept 无拒绝/背压语义。
16. `PSQ §2` 末尾缺 state-mutation-discipline callout，`@update_ff` 在该文件首现于 `:305`（§4）——与模板 Appendix A 第 4 条不符。
17. `VSQ`（`:148` 附近）与 `L1` 簇共同命中：§1 结尾的 CallerIfcCL Outputs 位置不合规、per-interface latency rationale 缺失。
18. §9（Block）与模板 Appendix B **重复抄写** CL 约定，且缺正文实际依赖的命名/可见性约定。

**D. 自包含（复核确认）**
19. **v1 "deleted" 声明与存活文件硬冲突**：`Block §8:693-697` 声明 5 个 v1 文件 "deleted"，实测文件仍在（380,030 字节）且被 v2 活引用 6 处；`§8:700` 退役 non-strict StoreSet 而 I17/I1/W2/C_MA 仍活引用。
20. 幻影引用实测坐实：`ADR §302`×4、`ADR §2.3`×8、`RAR §110`、`LRQ §3.10`、§0 boilerplate 声称"见本文件 §9.2"而 Variant B 无 §9.2（**×12 文件**）、`Block:519` 应为表行非空行、`:593` 才是空行、`:679` 的 token 位置、`§2:134` 引用的公式实在 `:149`。
21. `LSQv2_TestbenchInjection_Spec.md:29` 自称 "sole external producer spec"，而 PSQ/VSQ/VLQ/VectorLSQ/StoreUnit/RAW/LRQ/LQSupport 的 §6 对它**反向引用实测 0/0/0/0/0/0/0/0**；`pbmt_map` 在 `:54` 有一行定义但匹配式欠定（原判"全篇未定义"已修正）。
22. 权威序无最终裁决句：`Block:280`（free 不属于契约）+ `:301`（census/signature 拆分）+ `:302` + §3.6 `:439` 可拼出分工，但没有一句直接裁定"对外契约 home vs 内部 callee home"，冲突时仍无解（原判 Blocker 已降为 Major，此定性很重要：**分工是可推的，只是没写出来**）。
23. `Block §9:845` 与 `VectorLSQ §0:18` 的 "uop-granular" 是 G-38 之后**未划销的旧措辞**（复核 C1 判推翻：其实质取消集合与 §6.6/§6.4a 逐点相同，因全集无源发 `uop_idx`）⇒ 只作清理项，不作设计冲突。**但** `LRQ §1.1:41` 尾句与 `§3.1:118` 首句 vs `§1.1:45`/`§3.1:113` 末句 + LoadUnit `:78` 的"被杀 pass 是否走 s3 enqueue"两套规则**同段并存**（复核 C5），限定句可裁决但死句必须划销。

**E. 其它须修的机制缺口（复核确认）**
24. `amo_rec` 的 `amo_op`/`size` **无任何入边载体**（StoreUnit `:55`/`:57`/`:59` + Parent `:111` vs `:104`/`:160`）⇒ `new = f(old, rs2)` 不可计算。这是向量之外 store 侧唯一"完全无输入"的机制。
25. 向量 cflow 的 `translate_req` 发射数量/时刻/预算未成文（StoreUnit `:38` vs `:125` vs `:192`/`:218` 与 `DTLBPorts=7` census、s0→s1=1cycle 的相容性需补一段推导；可由 `Block:232` census 反推 ⇒ 判"缺陈述"）。
26. `StoreSetCL §2:69` 多列 "threshold clear" 为 LFST 写者，与 `§3.2 #5:106` 及不变量 `:77` 冲突（照 §2 实现违反不变量 #1 的 ⇐ 方向）。
27. `Block §6.2 step 6`/`§6.4a step 5` 把 dealloc 推进写成封闭的 "TWO TRIGGERS"，与 VSQ `:108`/`:19`/`:222` 的"两 trigger + 第三 landing"不一致；`:550` 已引 mechanism home，故降 Major，但**数字必须改**。
28. `PSQ §5:311` 的 `is_frag1` 自相矛盾句 + `:328` 悬空交叉引用（原判"三立场互斥"已被推翻）。
29. `lq_idx` 一名两宽（槽索引 `LQIdxW` vs 年龄键 `LQIdW`）：`LQIdW` 实测 32 行/7 文件、`LQIdxW` 19 行/6 文件，**全集聚合无任何扩展/截断规则**；唯一自洽解可判（`enq_alloc` 返回扩展位置）⇒ 判 Major，但须在 Block §0 写成一句显式规则。
30. `lq_free_edge` 无 Parent §1.2a 载体行，与表头 `:32` "every cross-child read goes through the parent" 相抵（`:44` 是反向对照的正例）。
31. `VectorLSQ:79` 的 `uopNum = min(…,8)` 伪称引自 Block §2.1（Block `:171` 无 min 且明写 "reject, not a clamp"）；且 3-bit 字段原值最大 7 ⇒ `uopNum=8` 不可编码（X3b 实算，两单元独立命中）。`VLENB/8 = 16`（`:87`）算术错，真值 2。
32. `PSQ §6:327`（§6 声明的测试目录 `pymtl3/o3-block-tests/LSQv2_PhysicalStoreQueue/` 与实际约定 `o3-block-tests/LSQv2/` 不符）——影响测试可定位性。

---

## 5. 重复规范 / 冗余功能（用户明确要求的轴线，含站点实测与合并裁决）

### 5.1 重复站点实测（原始指控 vs 复核实测）

| # | 主题 | 原始指控 | **复核实测** | 类型 | 危害 |
|---|---|---|---|---|---|
| R-1 | 五个 VSQ-id frontier | 3 处复写 | **6 站**；三份表述文本相似度仅 0.07–0.29 | 语义重复、核心一致、**措辞大幅漂移** | 真缺陷是 `Block §0:51-56` 自称 "cited, not restated" 而正文即定义 |
| R-2 | 年龄空间 Lemma R/V | 3–4 份 | **6 站**（home + 5 copy），copy 近逐字 | **已实质漂移（本簇最高危）** | Parent `L179`/LRQ `L149` 的门**缺 `not-marked`**（G-42）；三份 copy 仍列被 G-21 撤销的 residual class (b) ⇒ 按 copy 实现会多做/少做一类仲裁 |
| R-3 | squash-mark 共享规则 | 7 站；boundary 模板句 6 文件 | 模板句实测 **10 文件 / 19–20 次逐字**（原指控低估）；RAR `L46` 与 RAW `L48` 仅差一个尾指针 | 逐字重复 | 原判"home 被 RAR/RAW 无视"**不成立**：两块都写了 "LQSupport §3.6 — the home"；真相是它们**违反了 §36 L130 的 scope 条款** |
| R-4 | 端口签名多写 | `execute_vec_load` 6 文件；D-Cache 结构体 4 文件；`translate_result` 3 次 | 签名实为 **5 文件**；D-Cache 结构体**实测 1 处**（指控不成立）；`translate_result` 属"同名词非同一规则" | 部分成立 | V10/LDU-2 漏 12 字段、StoreUnit 漏 `tid` 均被文本自证且**当前已修复**——说明该风险是真实的、不是假想 |
| R-5 | 跨线标量 store / 年龄键 / 测试名 | 12 文件 63 行；8 文件 21 处；58/199 测试名 | **11 文件 49 行**；年龄键 **205 次 / 13 文件**；测试名 **21 名 / 50 occurrence** | 复写 + 命名碰撞 | 测试名问题属**目录隔离下的命名碰撞**，非内容重复；附带发现 `Block:65` 的自报用量与实际差 3 倍 |
| R-6 | §0 Inherited Frozen Decisions | 15 文件整句抄写 | **指控不成立**：§0 是 per-块登记表，条目零重合 | 不重复 | 唯一 boilerplate 是 variant 行（×12 逐字），而该行引用**不存在的 §9.2**（死引用 ×12） |
| R-7 | §7 v1 Delta ↔ Block §8 | 同构双写 | **成立**：PSQ §7 的 ADR 追溯表实测 `L345-390` = **46 行**；v1 五文件 380,030 B 未删且被 v2 活引用 6 处 | 双写 + 硬冲突 | 见 D-19 |
| R-8 | hash CAM / mask CAM / PSQ forwarding | 三者重叠应合并 | **不应合并**：key 空间正交（`paddr[27:4]` 含行号 vs `BytePresentW=64` 纯字节位图）；"缺合成规则 home"也**不成立**（`Block §0 I16` 就是 home，已由 G-5 收到两 site） | 指控推翻 | 真缺口只有 3 个文本问题：§3.3 "three match kinds" 漏 `overlap_match`、PSQ `key-match` 未定义、I16 清单双写 |

### 5.2 合并建议逐条裁决

| # | 建议 | 裁决 | 理由 |
|---|---|---|---|
| M-1 | RAR + RAW 合并为单一结构 | **结构合并否决**；删两处逐字 port 行采纳 | 两块逐字相同仅 2 行；共享内容已上提至 LQSupport；六处分叉（driver、age 空间、key 宽度、`num_w_delay`、修复 flavor、W7/W8 路由）是硬事实，合并会得到一个带大量条件分支的伪统一结构，硬件上也不像两个 CAM |
| M-1b | 上提一份"Violation-CAM 上位契约"（mark 契约 / registration-revoke-id / staged-scan-array / liveness-gate 模板 / full+Nack admission / widths boilerplate 六类）到 LQSupport | **采纳（修正后）** | 与 L1 单元"release_violation_match(kind 2) 与 release_match(kind 3) 同实例同 16-bit hash 谓词字面相同，应合并"的独立结论一致；落点就在 §3.6 附近，但须同时修 §3.6 的 scope 条款（R-3 真因） |
| M-2 | MergeBuffer 并入 VLQ（"数据面已空，只剩完成位图"） | **否决。MergeBuffer 保留** | 独立复核（V-H 与 V-D 两次分别得出同一结论，与文件单元 S7 相反）：MB 独占 (a) `elem_valid` 完成位图 + participation 公式的唯一定义处，(b) `complete_pending`/`done` 仲裁槽（`VLoadPorts=1` 对 8 个 sibling 的必要持有），(c) `create_vec_load`/W5/`dst_initialised_set` 的生产者身份，(d) `MergeBufferSize=16` 与 `VLQSize=128` 是两个不同深度。并入会让 VLQ 自产完成 mark，跨块依赖不减反增。**MB 的问题不是冗余，而是内部状态不足（B-13）与所有权被抢（B-14）** |
| M-3 | hash CAM + mask CAM + PSQ forwarding 合并为单一参数化 CAM | **否决** | 见 R-8；改为"补引用、删 I16 副本、扩 §3.3 清单" |
| M-4 | 年龄空间定理 + 五 frontier 上提为 Block §0 单一框，禁框外复写，配 grep gate | **采纳（修正后）** | 框已存在（`Block §0:51-66`），要做的是"去重已有框 + 禁止框外复写"；**gate 必须先修 `:65` 的错误基线数**，否则工具第一天就红 |
| M-5 | per-uop 形状载体唯一化（端口 / MB slot / `ls_insts[]` 三份） | **载体合并否决；字段裁剪采纳** | 三载体粒度与生命周期不同（端口=瞬值、MB slot=per-uop 持有、`ls_insts`=per-指令账本）；但 `ls_insts[]` 的 7 个 shape 字段实测无 reader ⇒ 删字段而非删结构（B-19） |
| M-6 | §0 从整句抄写改为"决策 id 登记表" | **前提不成立；修正后采纳** | 起点不是整句抄写（R-6），而是 id 化不彻底 + §9.2 死引用；改为"只登记决策 id 与一句话摘要 + 修死引用 + 工具禁整句拷贝" |
| M-7 | 接口三层各写一次（签名 home=子块 §1.1；路由/timing home=Parent W 表；对外契约 home=Block §3） | **采纳** | "三层都自称权威"原判**不成立**（Parent `L26`、Block `L302`、Parent `L65` 均有让权句）；真正要改的是 Parent `L51` 越界的 "the table is the home" 一句 + 三处正文（对应 B-01/B-05 的载体声明） |

### 5.3 冗余功能（非"重复文本"，而是"功能本身可疑"）

1. **`ls_insts[]` 的 7 个无 reader 字段**（M-5 采纳部分）——直接可删。
2. **`dst_initialised` 永不可读**（B-13 复核附带确认）——要么补读点要么删位。
3. **三个真孤儿端口**：`dcache_va_probe_resp`、`translate_result.l1_data`、`translate_req.force_virt`（B 组 8）——按"删或补消费者"二选一。
4. **6 个死参数**：`NumFUs_Mem`、`ResponseBufferDepth`、`ElemIdxW`、`EpochW`、`commitWidth`/`CommitWidth`（双拼写）（X3b 实测，另 4 项为有意墓碑不计）。
5. **`nsLsElem_resv` 与 `sta_nsLsElem` 承载同一数字**（W19 `:49` 显式互拷），`sta_done` 已提供 STA 判别位 ⇒ 应合并为单记录。
6. **15 个 v1 文件（380 KB）未删**而 §8 已声明 deleted ⇒ 这是本规范集最大的"冗余负载"，且是 D-19 硬冲突的实体。
7. **§7 v1 Delta 与 Block §8 的同构双写**（R-7）：46 行 ADR 追溯表应只留 disposition 摘要，正文由 Block §8 单点持有。

---

## 6. 逻辑自洽性的五类系统性失效模式（Blocker 的成因归类）

把 21 条 Blocker 按成因归类，比按文件归类更能指导修复：

1. **速率/容量预算没有统一账本（B-01/02/03/04，占 19%）。** 每拍调用上界被三处不同地规定，因为规范同时存在"per interface"与"per port"两套未定义单位，且没有一个把生产峰值与服务率放在一起的表。修一处数字必然漏一处。
2. **机制声明了跨结构信息，但没有传输边（B-05/06/07/08，19%）。** `vsq_snap`/`include_inst`、`link_head`、echo 落地、mark 编码——四条都是"规则写得清楚，载体不存在"。这是"引用式规范（cited, not restated）"文体 + 逐轮裁决叠加的自然产物：每次裁决只补规则、不查接口。
3. **不变量被当定义使用（B-09/10/11/12/13，24%）。** §0 的 "Concepts and Invariants (normative)" 里若干陈述其实是**待证结论**，被下游当门条件后立刻死锁（canWB/allValid、addrValid 重置、walker 集合、scheduled 出生、单 valid 位）。
4. **同一语义的两个单位/两个所有者并存（B-14…B-20，33%）。** SEW vs EEW、写驱动双所有权、data 内容无生产者、`vstart>vl` 合法性、`is_after` 严格性、frontier 全称量词早放。这类是纯粹的"改文本就能消掉"的缺陷，代价最小、收益最大。
5. **门槛与编号体系不完整（B-21，5%）。**

**修复次序建议（按依赖而非严重度）**：先做 6.4 类（一次性把单位/所有权裁定清楚，约 15 处文本改动），再做 6.2 类（补接口行，牵动 Block §3 + Parent §1.2b/§1.2a），再做 6.1 类（引入速率预算表，牵动 §2.6 与 4 个子块），最后做 6.3 类（重写 §0 三条不变量 + LRQ/MB 状态位），收尾 B-21 的编号与 Gate 3。

---

## 7. 复核推翻清单（防止后续评审重复劳动）

以下 15 项**已被独立复核员逐条回到原文推翻**，不应再作为缺陷提出：

1. `ORBSize` 的 `/2` 与 `/4` **不是自相矛盾**，是已限定的分档（parity 16 / minimal 8）；"代入 PSQSize=16 得 20 < 22"用的是被 `Block §2.6:259` 明文禁止的读法。**唯一残留**是 PSQ `:103` 的 "4 scaled" 字面。
2. **"两次调用会丢一次 credit decrement"** —— Parent §3.1 #2 与 `§1.2b:60` 已用"两 edge 共享同一 `avail` 余额"封堵。
3. **跨线标量 load 的 cflow 数并非矛盾** —— `Block §0:34` 明文定 1 flow/1 cflow，splice 不是第二 cflow；flowNum 只作用 vector，beat 由 `is_frag1` 承载。
4. **id 非 2 的幂导致低位抽取错误 —— 推翻**。`Block:131` 同句给出 packed 构造（e=2 高位随环回递增），使"低位=槽"与 VLQ `:72` 的 `ptr mod VLQSize` 同时成立；且原指控**事实错误**：24 是 load 侧缩放值，store/PSQ/ORB 各值全为 2 的幂。
5. **`sre_id` 全规范集零定义 —— 推翻**。定义在 v1 `LSQ_Block_Spec.md:331`（`SREIdW`）+ `Commit:40` + `ROB:716`，v2 经 `Block:284/286` "v1 arguments retained verbatim" 继承；残留只是 `SREIdW` 未进 Block §2（Minor）。
6. **`reissue_out` / `store_addr_writeback`(W4b) / `uop_drained`(W20) "无 W 行"—— 推翻**。Parent `:85`/`:87` 两行俱在，`reissue_out` 属被裁定的 free-internal 类。
7. **squash "uop-granular" vs "instruction-granular" 是设计冲突 —— 推翻**。两者分别指每-uop 条目打标与边界锚点（ROB slot），`BS:588/627/670` 明示无任何源发 `uop_idx`，取消集合逐点相同；只余未划销旧措辞。
8. **"zero-participation store 污染 st_addr_ready/data_ready"—— 推翻**。`BS:578` 的 hold 自带因果从句且同句重申 "never calls write_addr"；两合取有 "(with store bytes)"= `psLsElem>0` 的对象测试（PA `:195`）。
9. **`recovering` 清除拍三处冲突 —— 推翻**。三句是 FF 写入拍 / 可见拍 / 测试期望拍三个视角；`PA:251` 的窗口句封死 T 拍 re-admit 读法，`PA:246` 的 Layer-5 归属反而是 consistency 支撑。
10. **TLBI epoch latch 与 Layer-5 FF 冲突、响应只带 `tlb_hint` —— 推翻**。`translate_result` 实测 8 字段**含 `epoch`**；latch 经 Layer-1 缓冲晚一拍即得 post-mark 值；`BS:318` 与 `:428` 是合取的两项。残留仅 `:318` 欠写另一项（Minor）。
11. **MergeBuffer "unfillable vector bitmap 活锁被删除、存在永不释放路径"—— 推翻**。MB `:116` 收窄的对象是 failing/fault（与 `Block:541` 同句 F-32 一致），并保留 "or otherwise held pending"；kill 自 G-38 起为指令粒度。
12. **PSQ evict-youngest 破坏 I18 —— 推翻**。ORB-eligible 条目必 hold `visibility`（`:269`/`:267`），evict-youngest 取严格更年轻者，prefix 不可能回退。
13. **`is_frag1` 三种互斥立场 —— 推翻**。`Block:143`/`:155` 与 StoreUnit `:69` 同口径；PSQ `:328`(drain) 与 `:332`(re-issue) 断言对象不同可同真。
14. **`redirect_clean` 生效拍三处冲突 —— 推翻**。`:299`/`:256`/`:331` 是同一 pass 约定的三个参照面，intra-pass 把 mark 排在 drain 前反而使"cancel 写不发"可判定。
15. **`write_addr` 缺席 Block §3 端口普查 —— 推翻**。M6（`Block:811`）逐字裁定 "**Cross-ref only** — PSQ §1.1/§3.1/§3.2 own it"；签名/绑定/三臂在 Parent W4 `:65`、StoreUnit `:70`、PSQ `:43` 完备。**但这条"有意引用别处"的纪律本身与 §3 自称唯一契约之家之间的张力仍成立（见 C-22），只是不构成缺源。**

另有 4 项定性被修正（不应再以此措辞提出）：`block_testplan` 15 文件与 I8 前提关系、`CONTEXT.md` 缺失、"裁决史导致无法判定现行规则"、"§0 Inherited 是整句抄写"。

---

## 8. 未经二次复核的单元级发现（参考层，不据此定结论）

以下主题各有 1–3 个单元提出、但未纳入对抗复核（或因属单一来源、或因属风格/结构类）。它们构成规范集**实际质量的第二梯队问题**，建议在 P2 阶段一次性处理；本报告不把它们计入 Blocker 统计：

- **含糊/不可执行类**：§5 memoryType 分类器输入域不闭合（3 个未用编码未声明 reserved；`isCacheable=¬bit0∧¬bit1` 在 `b100` 返回 1，与 "only `b000`" 矛盾；PBMT=11 保留态不在声明域、伪码无 default）——A3 单源，但其推导可自查，建议直接复核这一段。
- **§6 流程 vs 子块机制**：§6.6 "无 dispatch admission gate" vs VSQ §3.3 的 `rdy()` NACK 前置；record-free 条件缺 last-sibling 合成；`fence.i` 无端口登记；aq-load placeholder 无分配边；squash 粒度 instruction/uop 两口径；LRQ 被并成 rob_idx 范围释放——A3 单源，其中一条（admission）与 S1 单元独立命中。
- **§3 端口契约**：`§3` 前言与 `:288/:301/:302` 的权威声明互相倒置（A2 提出，V-G 已确认其"无最终裁决句"部分，但降为 Major）；`entry_id` 定义为"与 `insert_*` 返回值同值"的入参构成循环（A2 F-06/07，M4 的 8 字段元组不含 `vma/vta/fof`）——未复核。
- **结构类**：`VectorLSQ` SEW≠EEW 时 flowNum/窗口/寄存器偏移单位模型不可判定（S8 F-03）；store-side WHOLE 的 hard-raise vs defensive tolerate（S8 F-06）；`chunk_idx` 无定义公式（S8 F-17）。
- **测试义务类**：§6 测试目录命名（`LSQv2_<Block>/` vs 实际 `o3-block-tests/LSQv2/` 扁平约定）；X2 报告的"测试名跨块"经 V-H 修正为命名碰撞。
- **可判定性**：`Block §7` 内多处"行号/命中数"自证断言在本文件即被证伪（A4：`:679`、`:782`、`:678` 的 14 vs 18 行、`:149`）；`X3b` 报告 §2 用行号锚兄弟规范且 `StoreSetCL:30/:66` 全部错位 2 行。
- **死字段/复位**：FreeList 复位值缺失致初始不可分配（L1 F-14）；空闲度三重表示无不变式（L1 F-15）；`free` 直写 committed state 违反 Appendix B.1（L1 F-16）。

---

## 9. 定版建议与门槛

### 9.1 总判定

**不可定版（Not Ready）。** 依 `LSQv2_Block_Spec.md` §7 的自设门槛衡量：

| 门槛维度 | 判定 |
|---|---|
| 可作为唯一实现依据（self-contained） | **不通过** —— 21 条 Blocker 中 8 条需在设计层二选一；另有 4 条机制无信息载体 |
| 规范内部一致 | **不通过** —— 五类失效模式均有实例（§6），其中两类各 ≥5 例 |
| 结构/模板符合性 | **有条件通过** —— Variant B 的硬结构（§1 CallerIfcCL Outputs、§2 mutation-discipline callout）多数合规，PSQ §2 与 §3 系表格缺 Timing 列为主要违规 |
| 重复/冗余可控 | **形式性通过、实质性不通过** —— 逐字重复很少（>100 字符跨文件仅 2 行），但 6 处副本已实质漂移，其中 Lemma 门定义缺 `not-marked` 一项会导致实现多做/少做一类仲裁 |
| 切换（cutover）门槛 | **不通过** —— Gate 3 无定义、W 行编号 61 处引用不存在行、v1 声明删除却存活且被活引用 |

### 9.2 修复优先级

**P0 — 必须先做的设计层裁定（5 项，不做则任何文本修补都会返工）**
1. 计量单位与每拍调用预算：定义 `interface` vs `port`，产出"生产峰值 / 服务率 / 满时行为"三列表，覆盖 `reserve_credits`、RAW/RAR、`write_addr`、standing exchange（B-01…B-04）。
2. 目标寄存器写驱动唯一所有者：**LoadUnit 写、MergeBuffer 观测**（B-14，V-D/V-H 两次独立同结论）。
3. 完成通道语义：`data` 是数据载体还是仅信号，并同步 `WriteBack_Block_Spec.md:69`（B-15）。
4. `vstart` 与 participation 的单位：**SEW**（沿用 G-60 裁定），四处公式一次性订正（B-17）。
5. squash payload 是否加宽以携带 `vsq_snap`/`include_inst`（B-05 与 B-18 同根，必须一起裁）。

**P1 — 文本可定、牵动多文件的补齐（约 12 项）**
补接口行：`link_head` 传输、LRQ echo 落地、`free_store` listener 与返还触发方、`lq_idx` 扩展/截断规则一句、`lq_free_edge` 载体行、向量 STA `vsq_id` 接线声明、`amo_op`/`size` 入边、`psLsElem` run-complete 判据、`cause=killed` vs `marked` 位、`mb_free_count` 计数式 + 两位状态。

**P2 — 一致性与卫生（约 20 项）**
§0 三条不变量重写（allValid/canWB、scheduled 出生、`Block:44`）；PSQ `:103` "4 scaled" 删除；§2.6 两行互斥句合并；`VectorLSQ:79` 伪引用与 `VLENB/8` 算术；幻影引用（§302/§2.3/§9.2×12/RAR§110/LRQ§3.10/3 处行号锚点）；§3.1/§3.5 补 Timing 列与 latency rationale；PSQ §2 补 mutation-discipline callout；§7↔§8 双写收敛；v1 文件删除或改声明；`ls_insts[]` 与 MB 的无读点字段裁剪；三个孤儿端口处置；6 个死参数删除；`StoreSetCL §2:69` 的 LFST 写者栏。

**P3 — 结构性优化（采纳 M-1b / M-4 / M-6 / M-7）**
上提 Violation-CAM 上位契约；年龄框去重 + 先修 `:65` 基线数再上 grep gate；§0 决策 id 化 + 修 §9.2 死引用；三层接口各写一次并删 Parent `L51` 越界句。

### 9.3 建议增设的一致性 gate（可自动化，成本低于返工）

1. **数值唯一之家**：`LSQv2_Block_Spec.md §2` 之外的容量/宽度字面量必须命中白名单（当前实测违规 200+ 站，其中 `P0Slots`/`RarP0Slots`/`alloc_width` 是复写大户）。
2. **"cited, not restated" 可执行化**：声明该句的分节内不得出现被引对象的定义式（当前 `Block §0:51-56` 自身违反）。
3. **W 行 census**：从 Parent §1.2b 生成行 id 清单，禁止裸 `W1`，禁止引用未生成 id（当前 61 站失败）。
4. **每拍预算表**：任何 `calls/cycle` 声明必须在预算表中有一行，且表中每行有"满时行为"字段。
5. **§2 状态字段可读性**：§2 声明的每个位必须至少有 1 个 §3/§1 中的读点（`dst_initialised`、`ls_insts` 7 字段、`debug_paddr` 类可自动捕获）。
6. **裁决史外置**：删除线与 "RULED/G-xx/Batch" 叙述只允许出现在 §7/§8，正文出现即告警（Parent 79 对、PSQ 61 对、MB 52 对）。

---

## 10. 分歧点记录（本次独立评审内部未达成一致的问题，需用户裁决）

1. **MergeBuffer 的存亡**：文件单元 S7 判"应并入 VLQ + LoadUnit"；对抗复核 V-D 与重复裁决 V-H 两次独立判"应保留，其问题在内部状态不足与所有权被抢"。本报告采纳后者（证据更具体：MB 独占完成位图定义、`complete_pending` 仲裁槽、W22/`dst_initialised_set` 生产者身份、且 `MergeBufferSize=16` 与 `VLQSize=128` 深度不同）。**若用户目标是减少结构数量，此结论应重新讨论。**
2. **RAR/RAW 是否合并为单一 CAM 结构**：L2 单元建议"上提上位契约、保留两块"；V-H 进一步否决结构合并。两结论一致，仅落点待确认（LQSupport §3.6 附近 + 需先修其 scope 条款）。
3. **hash CAM 与 mask CAM**：盘点单元曾判"三者重叠应合并"；复核推翻（key 空间正交）。本报告记为**不应合并**，但 L1 单元提出的另一项——`release_violation_match`(kind 2) 与 `release_match`(kind 3) 谓词字面相同——仍应合并。两者是不同对象，请勿混为一谈。
4. **§2 参数是否真"唯一之家"**：X3b 实算出 13 项不成立/不可求值，V-A 复核推翻了其中最严重两项（ORBSize 分档、非 2 幂 id），因此 §2 的实际状况是"数值大体自洽、纪律声明不成立"。本报告按 Major 处理，未按 Blocker 处理。

---

## 11. 证据索引

- 24 份单元报告：`units/`（A1–A4 主规范四段；P1/P2 Parent；L1–L4 load 通路；S1–S9 store/向量/TB；X1 接口闭合；X2 重复盘点；X3a 术语；X3b 参数实算；X4 自包含）
- 9 份对抗复核：`verify/`（A 配置信用、B1 id 宽度、B2 端口 arity、C squash 排序、D 向量与 MB、E load 通路、F store 通路、G 权威与自包含、H 重复与合并裁决）
- 全部评审与复核过程**未读取**任何既有评审报告，未修改任何规范或代码文件；本报告只写入本目录。

> 复核员均被要求"设法推翻"并自验行号、实算数值；本报告中所有 Blocker 与 Major 条目的行号都经过至少一次独立回原文核对。§8 明示的参考层条目未经该流程，请勿直接据以定版。
