# 香山昆明湖 V3 重排序缓冲区与提交（ROB & Commit）功能规格说明

> **文档性质**：功能规格说明。以「功能模型可复现」为深度标准：写清表项字段、判定条件、时序节拍与已验证常量；不展开电路级实现（SRAM 位片、门控时钟树等）。所有结论均从本仓库源码核对，行号直接可查。
>
> **基线**：昆明湖 V3 源码树（`XiangShan-kunminghu-v3`），参数取 DefaultConfig（`Parameters.scala`）实际生效值。
>
> **姊妹篇**：与以下四份规格互引、互不重叠——
> - 《LSQ 功能规格说明》（`xiangshan-lsq-spec.md`，下称 LSQ 规格）：LSQ 消费 ROB 队头 / 重定向信号的一面在 LSQ 规格 §4.1、§7.0、§14.1 已详述，本文只写 ROB 侧的产生逻辑（§4.4、§10）。
> - 《重命名与分发功能规格说明》（`xiangshan-rename-dispatch-spec.md`，下称重命名规格）：`robIdx` 分配（§4.5）、ROB 压缩（§4.4）、快照存储与选择（§4.6）、RAB 提交/走线在重命名侧的消费（§4.7、§8.2–8.3）均已覆盖；本文只写 ROB 侧的入队握手（§9）与走线信号产生（§6）。
> - 《分支预测与取指目标生成功能规格说明》（`xiangshan-bpu-spec.md`，下称 BPU 规格）：FTQ 接收后端重定向的全流程（§10.3）、`commitPtr` 推进（§3.2）、`backendException` 标记（§3.4）在 BPU 侧已覆盖；本文只写 ROB/CtrlBlock 侧的发送逻辑（§7）。
> - 《取指供给与指令缓冲功能规格说明》（`xiangshan-fetch-to-dispatch-spec.md`，下称 F2D 规格）：后端重定向对 IBuffer/ICache/IFU 的扇出总表（§2.2）与 `toDecode` vtype 恢复信号的消费端（§10.5、§10.8）已覆盖；本文写产生端（§7.6）。
>
> **组织方式**：§3–§6 讲 ROB 本体（表项、提交、异常、走线）；§7–§10 按「前端 / CSR / 分发 / LSQ」四条交互线展开；§11 讲轨迹与调试设施。每章以 `> **概览**` 开头给出非专业读者也能读懂的直白解释。
>
> **术语约定**：本文中「squash」（作废）指把某条指令及其之后进入流水线的所有指令标记为无效并回收其重命名状态（对应源码 `RobPtr.needFlush` 原语与 walk 机制）；「nuke」级冲刷指需要前端重新取指的全流水冲刷（对应 `io.flushOut` 产生的 `RedirectLevel.flush / flushAfter` 两级重定向）。「uop」是宏指令拆出的微操作，「宏指令」= 一条架构指令（可压缩为单个 ROB 表项，见重命名规格 §4.4）。「提交」（commit）= 表项按序离开 ROB 且架构状态生效；「走线」（walk）= 重定向后反向扫过表项以恢复重命名状态。文中所有行号基于本仓库当前源码。

## 1. 设计目标与范围

### 1.1 ROB 的作用

> **概览**：乱序执行让指令「完成」的顺序乱七八糟，但架构状态（寄存器、内存、CSR）必须按程序顺序生效，出错时也必须能精确地退回某条指令之前的状态。ROB（Reorder Buffer）就是干这个的：每条宏指令进入后端时在 ROB 里占一个按程序顺序排号的格子，执行完打钩，等轮到自己是队头且前面全部提交了，才把结果「转正」（提交）。一旦发生中断、异常、分支预测错误、访存违例，ROB 负责把出错点之后的全部格子作废（squash），并驱动整个后端恢复到一致状态；需要重取指时（nuke 级），它向前端发出重定向，让取指从正确的位置重来。经典出处即 Smith & Pleszkun 的精确中断实现（`Rob.scala:19-22` 文件头引文）。

昆明湖 V3 的 ROB 与旧代（如南湖）相比有一个关键结构变化：**寄存器堆写口的架构化提交不在 ROB 内完成**。ROB 只产生提交/走线的「计数与索引」，真正的 RAT 改写、物理寄存器空闲回收由独立的 RAB（Rename Buffer，`rob/Rab.scala`）与 VTypeBuffer（向量 vtype 顺序缓冲）完成，ROB 以 `commitSize / walkSize` 信用数驱动它们（§4.4）。因此本文把 ROB 理解为「提交仲裁 + 异常汇总 + 重定向产生」三件事的核心，而把状态恢复的机械动作交由重命名规格描述。

### 1.2 覆盖范围

| 内容 | 本文位置 | 说明 |
|---|---|---|
| ROB 表项字段与生命周期 | §3 | 含 8-bank 双行读取组织 |
| 提交仲裁与 blockCommit | §4 | 含部分行提交（hasCommitted） |
| ExceptionGen 异常汇总 | §5.1 | 三级流水、合并规则 |
| 中断使能与采样 | §5.3、§8.2 | |
| flushOut 重定向分级与时序 | §5.4、§7 | `flush` / `flushAfter` 两级 |
| walk 状态机与指针 | §6 | 含 `donotNeedWalk`、enqPtr 回卷 |
| 与前端（FTQ/IBuffer/WFI）交互 | §7 | 发送侧 |
| 与 CSR 交互（陷阱链路、侧带、XRet、satp、singleStep） | §8 | |
| 与 Dispatch 入队交互 | §9 | |
| 与 LSQ 交互 | §10 | 只述接口，详见 LSQ 规格 |
| 轨迹（S-Truffle）、difftest、TopDown、性能事件 | §11 | |

**只述接口、详见姊妹篇的内容**：RAB/VTypeBuffer 内部状态机与 arch RAT 改写（重命名规格 §4.7、§8.2–8.3）；RAT 快照的产生与选择（重命名规格 §4.6，本文只引用 `io.snpt` 端口语义）；`needFlush(redirect)` 判废弃原语的下游使用（LSQ 规格 §7.0）；FTQ 收到重定向后的动作与 BPU 恢复（BPU 规格 §10.2–10.3）；IBuffer/Decode 对 `toDecode` vtype 信号的消费（F2D 规格 §10.5、§10.8）；fence 的 NoSpec/BlockBack 语义（LSQ 规格 §14.1）；NewCSR 内部的委托/向量陷阱 CSR 写入细节（本文写到 `TrapHandleModule` 产出的 cause 为止）。

### 1.3 顶层位置

ROB 是 LazyModule，例化于 `CtrlBlock`（`CtrlBlock.scala:122`），与 Decoder、Rename、Dispatch、GPAMem、SnapshotGenerator 同级。对外四组大口径：入队（§9，来自 Dispatch）、写回（`io.writeback` / `io.exuWriteback`，来自各 EXU 经 CtrlBlock 一拍延迟）、提交扇出（`io.commits` → RAB/VTypeBuffer；`io.rabCommits`/`io.vlCommits` → 重命名；`io.lsq` → MemBlock；commit/redirect → 前端）、CSR 侧带（`io.csr`，经 Backend 汇到 CSR FU 包装器）。端口全集见 `Rob.scala:67-148`。

## 2. 关键结构参数（DefaultConfig）

### 2.1 容量与宽度（`Parameters.scala:81-88, 114-116`）

| 参数 | 值 | 说明 |
|---|---|---|
| `RobSize` | 352 | 表项总数；`Rob.scala:174` 断言 `RobSize % 8 == 0` |
| `RabSize` | 352 | RAB 与 ROB 同深（`Rab.scala` `RenameBuffer`） |
| `VTypeBufferSize` | 64 | VTypeBuffer 深度，仅存 vset 类指令 |
| `RenameWidth` | 8 | 每拍最多入队 8 个宏指令（每宏指令一个 ROB 表项） |
| `CommitWidth` | 8 | 每拍最多提交 8 个表项 |
| `RabCommitWidth` | 8 | RAB/VTypeBuffer 提交/走线端口宽度 |
| `MaxUopSize` | 8 | 单宏指令最大 uop 数（决定 `uopNum`/`realDestSize` 位宽） |
| `RenameSnapshotNum` | 4 | 快照数（`io.snpt.snptSelect` 选择） |
| bank 数 | 8 | 硬编码 `bankNum = 8`（`Rob.scala:173`），每 bank 44 表项 |

### 2.2 其他相关参数

| 参数 | 值 | 位置 | 说明 |
|---|---|---|---|
| `maxCommitStuck` | 2^21 | `Parameters.scala:917` | 提交卡死 critical error 阈值 |
| `wfiResume` | true | `Parameters.scala:301` | 启用 WFI 超时唤醒（2^20 拍，`Rob.scala:450-459`） |
| `TraceGroupNum` | 3 | `Parameters.scala:601` | 轨迹分组数 |
| 调试开关 | — | `Parameters.scala:611-630`、`BackendParams.scala:43-52` | `EnableDifftest` / `AlwaysBasicDiff`（默认 true）/ `FullBasicDiff` 派生 `debugEn` / `basicDebugEn`，控制 §11 全部设施是否综合 |

## 3. 表项组织与生命周期

> **概览**：ROB 就是一张 352 格的环形表。每格记录「这条指令提交时要做哪些事」：写哪个浮点/向量状态位、属于哪个取指块（FTQ 索引）、是 load 还是 store、轨迹编码需要什么信息，以及一个「还差几次写回」的计数器。所有格子按 robIdx 环形排列，队头（deqPtr）到队尾（enqPtr）之间是未提交指令。硬件上把 352 格切成 8 个 bank，提交读出按「行」（8 格 = 一拍提交宽度）整行读入行缓冲，以省读取口。**一句话：格子按序排队，写回打钩，队头没钩子就卡住全队。**

### 3.1 物理组织：8-bank 与双行读取（`Rob.scala:171-271`）

- 表项为寄存器堆 `robEntries: Vec(RobSize, RobEntryBundle)`（`Rob.scala:175`）。按 `robIdx % 8` 分成 8 个 bank，每 bank 44 格（`Rob.scala:213-217`）。
- 提交/走线读出以**行**（8 格，对齐 `CommitWidth`）为粒度：`robBanksRaddrThisLine` 是每 bank 内的行选择 one-hot 寄存器（`Rob.scala:218`）。所有 bank 共用同一读地址；同一拍可读「当前行」与「下一行」两份（`robBanksRdataThisLine/NextLine`，`Rob.scala:229-235`），以支持一拍内跨行提交。
- 读出的行装入 8 个 `robDeqGroup` 行缓冲寄存器（`Rob.scala:262-271`），提交仲裁全部基于行缓冲进行（§4）。行缓冲只在整行提交完（`allCommitted`）或发生走线换行时才刷新（`Rob.scala:243-261`）。
- 行内已部分提交的槽位用 `hasCommitted` 位图记忆（`Rob.scala:239-249`），避免行缓冲未刷新时重复提交。

### 3.2 表项字段（`RobEntryBundle`，`RobBundles.scala:55-118`）

| 字段 | 宽度/类型 | 写入者 | 用途 |
|---|---|---|---|
| `valid` | 1 | 入队置 1；提交或被冲刷置 0（`Rob.scala:1002-1019`） | 表项有效 |
| `uopNum` | log2Up(2·MaxUopSize+1)=5 | 入队首 uop 写 `numWB`；每次写回减去对应计数（`Rob.scala:1079-1089`） | **未写回 uop 计数**；`isWritebacked = !uopNum.orR` |
| `realDestSize` | log2Up(MaxUopSize+1)=4 | 入队累计 `needEnqRab`（`rfWen‖fpWen‖vecWen‖v0Wen`）的 uop 数（`Rob.scala:1056-1062`） | 该宏指令在 RAB 中占用的 (ldest,pdest) 对数，提交/走线按它折算信用（§4.4） |
| `needFlush` | 1 | 入队写 `hasException‖flushPipe`（`RobBundles.scala:168`）；写回侧异常再 OR（`Rob.scala:1071-1077`） | 该表项提交时需先冲刷（异常/flushPipe） |
| `commitType` | 2 | 入队 | NORMAL/BRANCH/LOAD/STORE（`package.scala:147-157`），决定 LSQ 提交计数与中断安全性 |
| `ftqIdx` / `ftqOffset` / `isRVC` | FtqPtr / FetchBlockInstOffsetWidth / 1 | 入队（压缩宏指令沿用首 uop 的 ftqPtr，`Rename.scala:478`） | 提交上报 FTQ、异常时定位 PC 与 GPA |
| `interrupt_safe` | 1 | 入队（`Rob.scala:1176-1191`） | 非 load/store、非 fence、非 CSR、非 vset、非 AMO 才为 1；中断只能在 safe 表项为队头时触发 |
| `rfWen` / `fpWen` / `dirtyVs` | 1 | 入队 | 提交侧带：`dirty_fs = fpWen‖fflagsWen`（`RobBundles.scala:228`） |
| `fflagsWen` / `fflags` / `vxsat` | 1 / 5 / 1 | 入队置 wen；写回 OR 累积（`Rob.scala:1091-1105`） | 提交时合成一次 CSR 写（§8.3） |
| `mmio` | 1 | 入队清 0（`Rob.scala:490`），**全仓库无置位路径**（疑似遗留字段，仅随 connectCommitEntry 复制） | 无实际作用 |
| `vls` / `isHls` / `needVTB` | 1 | 入队（`Rob.scala:491`、`RobBundles.scala:162-163`） | 向量 load/store、Hypervisor 访存、vset 表项标记 |
| `traceBlockInPipe` | `TracePipe(IretireWidthEncoded)` | 入队；分支写回把 NonTaken 改成 Taken（`Rob.scala:1107-1112`） | 轨迹编码的 itype/iretire/ilastsize（§11） |
| debug_*（`debug_pc/instr/fuType/perfDebugInfo/...`） | Option | 入队/写回 | 仅 `debugEn` 时存在；生成期剪掉 |

另有 topdown 系列字段（`topdownIssued/Canceled/IssueTime/...`，`RobBundles.scala:104-114`），仅 `debugEn`，服务 §11.4 的队头停顿归因。

**两个计数器的关系**：`uopNum` 数的是**全部 uop 写回次数**（决定 commit_w，即「执行完成」）；`realDestSize` 数的是**需要 RAB 记账的目的寄存器对数**（决定 RAB 信用）。单发普通指令两者同值；向量/访存宏指令可能只有部分 uop 写 RAB。

### 3.3 入队（`Rob.scala:190-212, 464-507`）

- 每拍 `RenameWidth` 个槽位，只有 `firstUop` 槽位占表项：`canEnqueue(i) = req.valid && req.bits.firstUop && canAccept`（`Rob.scala:203`）；分配指针 `allocatePtrVec` 按 firstUop 前缀折叠（`Rob.scala:199`）。
- `io.enq.canAccept = allowEnqueue && !hasBlockBackward && rab.io.canEnq && vtypeBuffer.io.canEnq && !io.fromVecExcpMod.busy`（`Rob.scala:200`）。**注意 ROB 满不 alone 决定拒收**：RAB、VTypeBuffer、向量异常合并模块（VecExcpMod）忙任何一个都会卡入队。
- `connectEnq`（`RobBundles.scala:155-206`）写入 §3.2 各字段；同时置 `perfDebugInfo` 各时间戳、复位 debug_ls 系列（`Rob.scala:470-480`）。
- 入队副作用：`waitForward`（fence 类）置 `hasWaitForward`；`blockBackward` 置 `hasBlockBackward`；WFI uop（无异常且非调试触发）置 `hasWFI`（`Rob.scala:481-500`）。
- 快照入队：本拍任一入队 uop 带 `snapshot` 标志则 `snptEnq`，把 `enqPtr` 对应的 robIdx 压入 RAT/RAB/VTypeBuffer 共用的快照环（`Rob.scala:320-326`；快照产生与选择见重命名规格 §4.6）。

### 3.4 写回更新（`Rob.scala:570-596, 1046-1113`）

每个 EXU 写回口按 `robIdx` 直接索引表项：

- `uopNum -= wbCnt`：`wbCnt` 来自 `io.writebackNums`（CtrlBlock 按写回 uop 数折算，`CtrlBlock.scala:192-226`）。若表项已带 `needFlush`（异常待冲刷），剩余写回走「异常冲刷」分支继续递减，直至允许走线或提交释放。
- `fflags |= wb.fflags`、`vxsat |= wb.vxsat`（OR 累积，首 uop 入队时清零）。
- 分支写回 `taken` 时把轨迹 itype 从 NonTaken 改为 Taken（`Rob.scala:1107-1112`）。
- 同时维护一份双行读出侧的镜像更新（`needUpdate`，`Rob.scala:1115-1173`），保证行缓冲读出的值不陈旧。
- 写回按 robIdx 要求一拍内不重复（`Rob.scala:1066-1069` 注释），CtrlBlock 侧写回延迟一拍并丢弃被更老重定向杀掉的写回（`CtrlBlock.scala:154-162`）。

### 3.5 表项出口三态

一个 valid 表项最终只有三种结局：

1. **提交**：`io.commits.isCommit && commitValid(i)` → `valid := false`，同时触发 §4.4 的全部对外动作；
2. **走线作废**：处于重定向点之后，被 §6.3 的范围清除（重命名状态由 RAB walk 恢复）；
3. **原地作废（flushItself）**：重定向点即本表项本身（异常/中断/重放），表项被范围清除且 `enqPtr` 回卷到该 robIdx，指令经前端重取后**以同一 robIdx 重新入队**（§6.3）。

## 4. 提交（Commit）

> **概览**：提交 = 队头表项「有效且全部 uop 写回完」，且没有任何东西拦着。拦着的东西（blockCommit）包括：刚发的分支预测错误还在路上、上一拍刚冲刷过、WFI 在睡、CSR 进了致命错误态、轨迹缓冲满了、重定向正在传播。队头一拍最多提交 8 个，但当队头自己要异常/中断、或中断悬而未决时，一拍只许提交 1 个——因为后面的动作会改变机器状态，必须一个一个来。**一句话：提交是「按序放行 + 每放行一个做一串记账」。**

### 4.1 提交的四个前提（`Rob.scala:825-874`）

`io.commits.isCommit = (state == s_idle) && !blockCommit`（`Rob.scala:826`）。每个槽位 `commitValidThisLine(i) = commit_v(i) && commit_w(i) && !isBlocked && !isBlockedByOlder && !hasCommitted(i)`（`Rob.scala:842`）：

- `commit_v`：行缓冲中的 `valid`；`commit_w`：`uopNum == 0`（写回完）。二者来自 §3.1 的行缓冲（`RobBundles.scala:209-211`）。
- `isBlocked`（仅槽 0）= `intrEnable || (deqNeedFlush && !deqHasFlushed)`（`Rob.scala:840`）：队头要触发异常/中断（§5）、或队头带 flush 尚未发过冲刷时，本拍队头不能提交。
- `isBlockedByOlder(i≠0)` = 行内更早槽位存在 `(!commit_w && !hasCommitted)`，或 `allowOnlyOneCommit` 且更早槽位未全部提交完（`Rob.scala:841`）。
- `allowOnlyOneCommit = ∃(commit_v && needFlush) || intrBitSetReg`（`Rob.scala:833`）：队头附近有异常待发或中断悬起时**一拍一个**。

### 4.2 blockCommit 来源汇总（`Rob.scala:793-826`）

| 来源 | 机制 | 拍数 |
|---|---|---|
| 分支误预测写回 | `misPredWb`（`redirectWBs` 中 `isMisPred`）置 3 位移位计数器，`misPredBlock = counter(0)`（`Rob.scala:795-803`） | 3 拍 |
| 队头待冲刷未发 | `deqNeedFlush && !deqHasFlushed`；flushAfter 类冲刷发出后置 `deqHasFlushed` 解锁（`Rob.scala:804-820`） | 直到 flushOut |
| 冲刷命中队头后的余波 | `deqHitRedirectReg`（重定向 robIdx==deqPtr 的 1–2 拍延迟）置另一计数器 `deqFlushBlock`（`Rob.scala:809-815`） | 每次 3 拍（命中可持续 2 拍） |
| 上一拍发过冲刷 | `lastCycleFlush = RegNext(flushOut.valid)`（`Rob.scala:674`） | 1 拍 |
| 重定向传播中 | `io.redirect.valid`（即 CtrlBlock `s1_s3_redirect`，§7.2） | 当拍 |
| WFI 睡眠中 | `hasWFI`（§8.6） | 到事件 |
| CSR 致命错误态 | `io.csr.criticalErrorState`（§8.8） | 永久 |
| 轨迹背压 | `traceBlock = io.trace.blockCommit`（§11.1） | 到缓冲腾空 |

源码在此处留有警示注释「Blocking commit. Don't change this before we fully understand the logic.」（`Rob.scala:807-808`）。

### 4.3 组内仲裁与部分行提交

- 发布的 `io.commits.commitValid` 经 `PriorityMux` 截断（`Rob.scala:835`）：以**第一个可提交槽位**对齐到槽 0，保证提交前缀无空洞；`io.commits.robIdx(i) = deqPtrVec(i)`（`Rob.scala:844`）。
- 行内部分提交：`hasCommitted(i)` 逐槽累积，直到 `allCommitted = isCommit && commitValidThisLine.last`（`Rob.scala:250`）清零位图并推进 bank 读地址（`Rob.scala:255-256`）。`deqPtr` 在行内由 `NewRobDeqPtrWrapper` 按 `canCommit = deq_v&&deq_w || hasCommitted` 优先级前移（`RobDeqPtrWrapper.scala:71-94`）。
- `NewRobDeqPtrWrapper` 同时输出 `redirectOutValid`（队头异常/中断判定，与 §5.2 同源）与 `blockCommit` 门控下的 `next_out`；其 `commitCnt / canCommitPriorityCond / commitEn` 输出端口在 Rob 主体未消费（`Rob.scala:913-926` 只接了状态与指针），属调试保留。
- 队头指针推进条件里显式排除异常/中断拍与 blockCommit 拍：`deqPtrVec_next = (state==idle && !redirectOutValid && !blockCommit) ? 前移 : 不动`（`RobDeqPtrWrapper.scala:92`）。

### 4.4 提交时的对外动作总览

提交生效的一拍（`isCommit && commitValid`），ROB 同时做以下记账（各下游详述于对应章节）：

| 动作 | 信号 | 消费者 |
|---|---|---|
| RAB 信用 += Σ`realDestSize`（含 `hasCommitted` 槽） | `rab.io.fromRob.commitSize`（`Rob.scala:384-397`） | RAB → 重命名 arch RAT 改写（重命名规格 §8.2） |
| VTypeBuffer 信用 += 提交槽中 `needVTB` 数 | `vtypeBuffer.io.fromRob.commitSize`（`Rob.scala:420-423`） | VTypeBuffer → vtype 恢复（§5.7、F2D §10.5） |
| LSQ：`lcommit`（LOAD 数）、`scommit`（STORE 数，剔除 vls）、`commit`（首槽）、`pendingPtr/pendingPtrNext`（deqPtr 打一拍） | `io.lsq`（`Rob.scala:883-890`） | MemBlock LSQ（LSQ 规格 §4.1） |
| CSR 浮点/向量脏位与 fflags/vxsat/vstart | `io.csr.*`（§8.3） | CSR FU |
| FTQ：最老已提交指令的 `ftqIdx`（**减 1**，见下） | `io.frontend.toFtq.commit`（`CtrlBlock.scala:413-422`） | FTQ `commitPtr`（BPU 规格 §3.2） |
| RAS 训练：每槽 `ftqPtr + rasAction(push/pop)`，取自轨迹块 itype | `io.frontend.toFtq.callRetCommit`（`CtrlBlock.scala:437-444`） | FTQ CommitQueue → BPU RAS（BPU 规格 §3.5） |
| 轨迹编码：每槽 itype/iretire/ilastsize | `io.trace.traceCommitInfo`（§11.1） | Trace → 编码器 |
| 退休计数：`retiredInstr`、`instrCnt`、fused 计数 | `io.csr.perfinfo` 等（`Rob.scala:1280-1290`） | CSR perf、difftest |
| walk 信用同步清（无） | — | — |

**提交时 FTQ 索引的 −1 修正**（`Rob.scala:305-308`）：提交信息中 `ftqOffset := 0`、`ftqIdx := 原值 − 1`。原因：一条提交指令所在的取指块 F 内可能还有更晚的同块指令未提交，FTQ 的 `commitPtr` 只能安全推进到 F−1（块 F 需等 F+1 块的指令提交时才释放；FTQ 侧消费见 `Ftq.scala:496-506`）。对比：flushOut 走的是**原始** `deqPtrEntry.ftqIdx`（`Rob.scala:680`），重定向侧按 `Redirect.newFtqIdx` 决定从本块还是下一块重取（`Bundle.scala:216-221`）。

## 5. 异常与中断：RedirectOut 流水

> **概览**：异常可能来自任何阶段——取指带入的页故障、译码发现的非法指令、执行算出的除零/访存错……它们随写回进入一个叫 ExceptionGen 的「最老异常收集器」。ExceptionGen 始终维护一个「当前最老异常」状态；等这条指令爬到队头、写回完，ROB 就发起冲刷：不是直接改状态，而是发一个 flushOut 重定向给前端重取指，同时把异常信息包（pc、cause 用的 exceptionVec、tval 原料）递给 CSR，由 CSR 做真正的陷阱进入（写 mepc/mcause，跳 handlers）。中断则更简单：CSR 一直告诉 ROB「现在有没有中断悬着」，ROB 在合适的队头（非访存指令）处代为触发。**一句话：异常排队等队头，中断看队头脸色，真正进陷阱的是 CSR。**

### 5.1 ExceptionGen：异常的收集与合并（`rob/ExceptionGen.scala`）

- **入口**：入队口（`RenameWidth` 个，携带取指/译码期异常：`decodeSet` 集合，`package.scala:805-812`）与写回口（`numException` 个，= `needExceptionGen` 的 EXU：CSR、load、store/AMO、向量运算四类，`ExceptionGen.scala:102-107`）。入队口 `flushPipe` 在已有异常时被清（`ExceptionGen.scala:89`），写回口可携带 `satpFlush / replayInst / trigger`。
- **三级流水选最老**（`ExceptionGen.scala:97-123`）：s0 把写回口按 CSR/load/store/varith 四组各自选最老（递归两两比较 `robIdx`，同 robIdx 比 `vuopIdx`，`ExceptionGen.scala:53-77`）；s1 四组合一并与入队口比较；s2 与寄存的 `current` 状态合并。每一级都会丢弃被 `io.redirect / io.flush` 作废的候选（`needFlush` 原语）。
- **current 状态合并规则**（`ExceptionGen.scala:130-174`）：新更老则整体替换（并清 `isEnqExcp`）；同 robIdx 则按位合并——`exceptionVec` 取「vstart 更小者」（向量场景同指令多 uop 逐步报错），`flushPipe` 在有真异常时清零，`satpFlush / replayInst / singleStep` 取 OR，`trigger` 与向量参数取 vstart 更小者。
- **两个出口**：`io.out`（s1/enq 的瞬时最老，供 `can_writeback` 场景）与 `io.state`（粘滞的 current，ROB 队头判定只认它，`Rob.scala:368, 610-619`）。`isEnqExcp` 区分取指期异常与执行期异常（影响 `isPcBkpt` 判定，`Rob.scala:701-707`）。

### 5.2 队头异常/中断判定（`Rob.scala:604-636`）

```
deqNeedFlush   = 队头表项 needFlush && commit_v && commit_w
deqHitExceptionGenState = exceptionGen.state.valid && state.robIdx == deqPtr
deqHasException   = deqNeedFlush && 命中 && (exceptionVec.orR || singleStep || dmode)
                    && RegNext(RegNext(commit_w))     // 等 ExceptionGen 两拍流水
deqHasFlushPipe   = 同上 && state.flushPipe && !deqHasException
deqHasReplayInst  = 同上 && state.replayInst
deqIsVlsException = deqHasException && 队头.vls && !state.isEnqExcp
```

注意 `RegNext(RegNext(commit_w))`（`Rob.scala:613-614`）：写回完成信号要等两拍才与 ExceptionGen 的输出对齐，源码注释即「delay 2 cycle wait exceptionGen out」。队头 flushed 标志 `deqHasFlushed` 见 §4.2。

### 5.3 中断的使能条件（`Rob.scala:606-608, 1176-1191`）

```
intrBitSetReg = RegNext(io.csr.intrBitSet)      // CSR「有中断悬起」电平（Backend.scala:271）
intrEnable    = intrBitSetReg && !hasWaitForward && 队头.interrupt_safe && !deqHasFlushed
```

- `hasWaitForward`：ROB 内还有 fence 类 NoSpec 指令未提交时不许中断（`Rob.scala:195, 436-438`）。
- `interrupt_safe`：**一切 load/store（含 MMIO/AMO）、fence、CSR、vset 表项都不是 safe**（`Rob.scala:1184-1188`）。原因：这些指令可能在写回前已对外产生副作用，其上触发中断会造成不可重放的现场（源码 TODO 注释承认非 MMIO 访存本可放行，现一律保守）。
- 中断悬起时提交降为一拍一个（§4.1 `allowOnlyOneCommit`），且中断本身走 flushOut（level=flush）而不随指令提交。

### 5.4 flushOut：重定向的产生与分级（`Rob.scala:663-689`）

```
io.flushOut.valid = state==s_idle && 队头有效 && (intrEnable || deqHasException(含 VLS 门控) || isFlushPipe)
                    && !lastCycleFlush
io.flushOut.bits.level = (deqHasReplayInst || intrEnable || deqHasException) ? RedirectLevel.flush
                                                                          : RedirectLevel.flushAfter
io.flushOut.bits.interrupt = !isFlushPipe        // 区分中断/异常 与 普通冲刷
io.flushOut.bits.satpFlush = isFlushPipe && state.satpFlush
```

两级语义（`package.scala:159-167`，`flushItself = level(0)`）：

| level | 触发者 | 目标 | 表项下场 |
|---|---|---|---|
| `flush`（=1，flushItself） | 异常、中断、重放（replayInst） | 该指令**自身**（异常/中断最终由 CSR trapTarget 在 s4 改写，§7.3） | 表项作废，`enqPtr` 回卷到 `robIdx`，指令重取后**原 robIdx 重入队** |
| `flushAfter`（=0） | flushPipe（fence/satp/vsetvl 类） | 队头**下一条**指令（pc + 2/4 按 isRVC，`CtrlBlock.scala:458-461`） | 队头随后**照常提交**（`deqHasFlushed` 解锁 blockCommit），其后表项作废并走线 |

`flushOut` 发出后一拍内禁止再发（`lastCycleFlush`），期间也禁止提交（§4.2）。

### 5.5 异常信息包（`io.exception`）与 GPA 读取（`Rob.scala:691-720`）

`io.exception.valid = RegNext(exceptionHappen)`，比 flushOut 晚一拍（CtrlBlock 注释时序 T1，`CtrlBlock.scala:445-451`）。载荷：`pc`（debug_pc）、`instr`、`commitType`、`exceptionVec`（cause 原料）、`isInterrupt`、`singleStep`、`trigger`、`crossPageIPFFix`、`isFetchMalAddr`、`satpFlushFirstFetchFault`、`isHls/vls`。`gpaddr / isForVSnonLeafPTE` 不在寄存器里，而是异常当拍向 **GPAMem** 发读请求（`ftqPtr+ftqOffset+isRVC → gpa`，`Rob.scala:717-720`、`CtrlBlock.scala:472-475`），下一拍取数（`Rob.scala:694-695`）——所以 tval 的 guest 物理地址比 valid 晚到，由 CSR 侧容忍（§8.1）。完整 `ExceptionInfo` 定义在 `Bundles.scala:1709-1725`。

### 5.6 向量访存异常的延迟提交（VLS）（`Rob.scala:616-636, 771-782`）

向量 load/store（strided/indexed/whole）异常时，该宏指令的部分 uop 可能已写回部分寄存器，直接走陷阱会留下半成品寄存器。ROB 的处理：

1. `deqIsVlsException` 且非入队期异常时，提交被推迟到 `deqVlsCanCommit = … && rab.io.status.commitEnd`（RAB 把该表项全部 reg pair 记账完，`Rob.scala:619`）；
2. `deqVlsExceptionNeedCommit` 锁存一拍，把 `realDestSize` 作为一次**强制 commitSize** 推给 RAB，并附带 `vecLoadExcp{isStrided, isVlm}` 标志（`Rob.scala:394-401, 621-636`）；
3. RAB 据此进入 special-walk，把已写的逻辑寄存器映射经 `io.toVecExcpMod.logicPhyRegMap` 交给向量异常合并模块（VecExcpMod）做结果合并/清洗，同时 ROB 把 `vecExcpInfo`（vsew/veew/vlmul/vstart/nf 等）一并发出（`Rob.scala:771-782, 1293-1294`；`Backend.scala:560-563` 汇到 VecExcpMod）。
4. 合并完成前 `io.fromVecExcpMod.busy` 卡入队（§3.3）。

### 5.7 vsetvl 冲刷与 vtype 恢复（`Rob.scala:508-552, 663-671`）

vsetvl 指令带 flushPipe（改变 vtype 需清后端），但后续向量指令必须以**新 vtype** 重新取指。ROB 用 `vsetvlState` 三态机（idle/waitVinstr/waitFlush）记录 vsetvl 之后第一条向量指令的位置（`firstVInstrFtqPtr/Offset/RobIdx`）；提交 vsetvl 时 `isVsetFlushPipe` 打一拍并置 `io.toDecode.isResumeVType`，由 VTypeBuffer 提供恢复值（`vtypeBuffer.io.toDecode`，经 `io.rabCommits/io.vlCommits` 同样的 RegNext 管道，`Rob.scala:406-407, 426-428`）。IBuffer 侧的冻结/恢复消费见 F2D 规格 §10.5/§10.8。**注**：把重取位置改到 firstVInstr 的 `needModifyFtqIdxOffset` 目前被硬编码为 `false.B`（`Rob.scala:669`），旧逻辑已注释，flushOut 仍以队头表项的 ftqIdx 为准（见 §12 注记 2）。

## 6. Walk（走线）与 ROB 状态机

> **概览**：一旦重定向发生（无论来自 ROB 队头还是 EXU/访存），ROB 从 s_idle 切到 s_walk：把重定向点之后的表项从新到旧扫一遍，按每表项的 realDestSize 给 RAB 发「走线信用」，让重命名侧把投机分配的物理寄存器收回、映射回滚。走线从哪里开始？如果重定向前恰好存有快照（RAT 状态的存档），从快照位置开始，几拍就走完；没有快照则从队头开始全量走线。**一句话：walk 是「倒带」，快照是「读档」。**

### 6.1 状态机（`Rob.scala:330-334, 897-908`）

- `s_idle → s_walk`：`io.redirect.valid` 或其延迟一拍（连击保护）。
- `s_walk → s_idle`：`walkFinished && rab.io.status.walkEnd && vtypeBuffer.io.status.walkEnd`——ROB 自己扫完还不够，RAB 与 VTypeBuffer 的信用也必须清空（`Rob.scala:744-746, 900`）。
- walk 期间 `io.commits.isWalk = 1`、提交冻结（isCommit=0）；`tip_state`（ChiselDB 观测）把 computing/stalled/walk/drained 四态记录成表（`Rob.scala:337-365`）。

### 6.2 走线指针与 donotNeedWalk（`Rob.scala:732-767, 935-967`）

时序约定（源码注释 `Rob.scala:732`）：T 拍 `redirect.valid`，T+1 用 walkPtr 读表项，T+2 才有 `shouldWalkVec`。

- **起点**：`io.snpt.useSnpt` 为真（有可用快照且未被冲掉）则从 `snapshotPtrVecForWalk`（快照 robIdx 的行首）开始；否则从 `deqPtrVecForWalk`（队头行首）开始（`Rob.scala:938-945`）。
- **终点**：`lastWalkPtr = redirect.robIdx − 1`（flushItself）或 `= redirect.robIdx`（flushAfter）（`Rob.scala:974-977`）。`walkFinished = walkPtrTrue > lastWalkPtr`。
- **步进**：每拍 `walkPtrVec += CommitWidth`，`io.commits.walkValid(i) = walkingPtr(i) <= lastWalkPtr && !donotNeedWalk(i)`（`Rob.scala:733-743, 851`）。
- **donotNeedWalk**（`Rob.scala:953-964`）：重定向当拍全 1；下一拍置为 `i < walkPtrLowBits`——把走线起点行首到队头（或快照选择点）之间**早已提交/作废**的槽位剔除，避免把已转正的映射再回滚一遍。这些被剔除槽位的 `realDestSize` 仍计入 `walkSizeSum`（条件 `walkValid || donotNeedWalk`，`Rob.scala:384-392`），以便 RAB 无快照重定向时把未入账的提交信用先排干（special walk，重命名规格 §8.3）。
- RAB/VTypeBuffer 各自维护 walkPtr/状态机并回传 `walkEnd`；向量 load 异常时 RAB 先经 s_special_walk 处理合并再进正常 walk（`Rab.scala:105, 223-253`）。

### 6.3 表项作废与 enqPtr 回卷（squash 语义）（`Rob.scala:988-1019`；`RobEnqPtrWrapper.scala:52-58`）

重定向次拍（`redirectValidReg`）对所有表项做范围清除：

```
redirectBegin = flushItself ? redirect.robIdx − 1 : redirect.robIdx
redirectEnd   = enqPtr.value
needFlush(i)  = (i ∈ (redirectBegin, redirectEnd) 环形) || redirectAll
```

即 `flushAfter` 保住重定向点本身（它随后提交）、清其后全部；`flushItself` 连同重定向点一起清。同时 `enqPtr` 回卷：

- `flushItself`：`enqPtr := redirect.robIdx + i`——**重定向点的 robIdx 被复用**，重取的指令以同一 robIdx 重新入队（配合 §5.4 level=flush 语义，实现「精确地重做这一条」）；
- `flushAfter`：`enqPtr := redirect.robIdx + 1 + i`。

这配合 `RobPtr.needFlush` 原语（`RobBundles.scala:248-253`，「比 robIdx 新、或就是它自己（flushItself）」）构成全机统一的 squash 判定；各队列（IQ/LSQ/Sbuffer）的用法见 LSQ 规格 §7.0、IQ 规格 §3.4。

### 6.4 walk 结束的会合条件

ROB、RAB、VTypeBuffer 三方各自有 walk 状态机；ROB 的 `walkFinished` 只管自己的指针扫完，真正回 s_idle 还需 `rab.io.status.walkEnd && vtypeBuffer.io.status.walkEnd`（§6.1）。RAB 侧有 `robWalkEndReg` 吸收 ROB 先行结束的窗口（`Rab.scala:109-117`），VTypeBuffer 同构（`VTypeBuffer.scala:157-164`）。

## 7. 与前端的交互（重点）

> **概览**：ROB 与前端的对话只有三件事：①「这里错了，从 XX 重新取指」（重定向）；②「这些指令我按序提交完了」（commit 上报，喂给 BPU 训练与 FTQ 释放）；③「向量 vtype 变了 / 我在睡觉」（IBuffer 恢复与 WFI）。重定向是全机最敏感的信号：它从 ROB 队头判定产生，经过 CtrlBlock 的多级寄存与「陷阱目标改写」，五拍后才落到 FTQ，路径上每一拍都有明确的分工。**一句话：ROB 说「从哪重来」，FTQ/BPU/ICache/IBuffer 各自认领恢复动作（那张扇出表在 F2D 规格 §2.2）。**

### 7.0 交互信号总览

| 信号 | 方向 | 产生处 | 内容 |
|---|---|---|---|
| `io.frontend.toFtq.redirect` | ROB/CtrlBlock → 前端 | `CtrlBlock.scala:430-431, 452-468` | `Redirect`：target、level、robIdx、ftqIdx/Offset、isRVC、backendIAF/IPF/IGPF、satpFlush、interrupt、isMisPred |
| `io.frontend.toFtq.commit` | → 前端 | `CtrlBlock.scala:413-422` | 最老提交指令的 `ftqIdx−1`（§4.4） |
| `io.frontend.toFtq.callRetCommit[CommitWidth]` | → 前端 | `CtrlBlock.scala:437-444` | 每槽 `{ftqPtr, rasAction}`，供 RAS 训练 |
| `io.frontend.toFtq.ftqIdxAhead` | → 前端 | `CtrlBlock.scala:433-435` | 最老 EXU 重定向的 ftqIdx，提前一拍给 FTQ 做恢复准备（BPU 规格 §10.3 的「Magic」时序） |
| `io.frontend.toIBuf.{commitVType, walkVType, walkToArchVType, isResumeVType}` | → IBuffer | `CtrlBlock.scala:483-487` ← `rob.io.toDecode` | vtype 恢复四件套（消费见 F2D §10.5） |
| `io.frontend.wfi.wfiReq` / `safeFromFrontend` | 双向 | `Rob.scala:446-449`；`CtrlBlock.scala:886-887` | WFI 请求与前端安全确认 |
| `io.frontend.backendEmpty` | → 前端 | `CtrlBlock.scala:424-428` | 译码/重命名/分发/ROB 全空（WFI 安全、门控用） |
| `io.toTop.cpuWfi` | → 顶层 | `CtrlBlock.scala:878`（延迟 5 拍） | 核心级 WFI 指示 |

### 7.1 ROB 冲刷到达前端的五级时序（T0–T5）

`CtrlBlock.scala:445-451` 的注释给出官方时序，各级实际电路：

| 拍 | 事件 | 电路 |
|---|---|---|
| T0 | `rob.io.flushOut`（s0）| `Rob.scala:676`；同时 pcMem 以 ftqIdx 发起读（`CtrlBlock.scala:133-135`） |
| T1 | `s1_robFlushRedirect` 寄存；`rob.io.exception.valid` 升起；`s1_robFlushPc` = pcMem 读数 + pcOffset | `CtrlBlock.scala:127-140` |
| T2 | CSR 收到陷阱请求（XRet 场景 CSR 出 redirect） | §8.1 |
| T3 | `csr.exception.valid`（陷阱进入事件完成） | §8.1 |
| T4 | `csr.trapTarget` 就绪；`s2_robFlushPc` 寄存 | `CtrlBlock.scala:456-461` |
| T5 | `io.frontend.toFtq.redirect` 有效 | `CtrlBlock.scala:430-431, 462-468` |

前端实际采样的 valid 是 `s5_flushFromRobValid = DelayN(s1,3) 打一拍`（`CtrlBlock.scala:404-405`），与 `s3_redirectGen`（EXU/访存重定向，只晚两拍）取或——两类重定向合流后同一端口下发（§7.2）。

### 7.2 两级重定向的来源与合并（`CtrlBlock.scala:113-162`；`ctrlblock/RedirectGenerator.scala:25-61`）

- **ROB 冲刷流**（本节主线）：`flushOut → s1_robFlushRedirect`（RegNext）。
- **EXU/访存流**：EXU 写回的分支误预测（delayedOldestExuRedirect）与 MemBlock 的 load 违例（`io.fromMem.violation`，PC 由 pcMem 补齐）进入 `RedirectGenerator`，用 `Redirect.selectOldestRedirect` 选最老者，再打一拍成 `stage2Redirect`（= `s3_redirectGen`）。ROB 冲刷（`robFlush`）在 RedirectGenerator 内有最高优先权：当拍直接压制 EXU/访存候选（`RedirectGenerator.scala:33-37, 58`）。
- **合流**：`s1_s3_redirect = Mux(s1_robFlushRedirect.valid, s1_robFlushRedirect, s3_redirectGen)`（`CtrlBlock.scala:142`）。它就是全后端看到的 `io.redirect`：喂回 ROB 自己（squash/walk）、重命名（RAT walk）、Dispatch、LsqEnqCtrl、MemBlock、Decode；再延迟成 `s2_s4`（IQ/datapath 冲刷用）与 `s3_s5`。
- **到前端**：`toFtq.redirect.valid = s5_flushFromRobValid || s3_redirectGen.valid`，bits 二选一（`CtrlBlock.scala:430-431`）。前端收到后的完整动作表（FTQ 回卷、BPU meta 恢复、ResolveQueue 清理等）见 BPU 规格 §10.3。

### 7.3 陷阱目标改写（s4）（`CtrlBlock.scala:452-468`）

ROB flushOut 携带的 `target` 是占位（DontCare，`Rob.scala:677`）。真正的目标在 s4 注入：

- `s4_csrIsTrap = DelayN(rob.io.exception.valid, 3)`：确实是陷阱（异常/中断）而非普通冲刷；
- 是则 `target := io.robio.csr.trapTarget.pc`（CSR 算出的 xtvec 向量地址，§8.1），并携带 `backendIAF/IPF/IGPF`（陷阱目标本身取指失败时让前端以对应异常重取）；
- 否则 `target := s2_robFlushPc`：replay 取自身 PC，flushPipe 取 `PC + (isRVC ? 2 : 4)`。

### 7.4 flushWithoutCommit：提交与冲刷的次序（`CtrlBlock.scala:409-422`）

注释原文点明要害：flushPipe 指令**不能**先提交给前端再冲刷（前端不接受 commit 之后再 flush 同一位置）。于是 ROB 冲刷当拍 `frontendCommit` 被压制（`&& !s0_robFlushRedirect.valid`）：flushAfter 场景下冲刷先到前端（重取 pc+4），该指令随后再走正常提交流程补上 FTQ 记账；flush/异常场景该表项永不提交（§5.4）。这与 §4.2 的 `deqHasFlushed` 解锁机制互为表里。

### 7.5 提交信息上报 FTQ

- `toFtq.commit`：每拍至多一个 FtqPtr（最老提交槽的 `ftqIdx−1`，§4.4）。FTQ 侧 `commitPtr` 用 `DataHoldBypass` 锁存后逐拍推进，见 `Ftq.scala:496-506`（BPU 规格 §3.2）。
- `toFtq.callRetCommit`：宽度 8，每槽 `rasAction = itype.isPush##isPop`，源自 ROB 轨迹块（`Rob.scala:1305-1323`）——这是**唯一**从 ROB 到 BPU 的逐指令训练通道（RAS；方向/目标训练走 resolve，见 BPU 规格 §11.1）。
- `ftqIdxAhead`：来自 EXU 重定向而非 ROB（§7.0），列出以完整对照。

### 7.6 VType 恢复与 WFI

- **vtype 四件套**：`rob.io.toDecode.{isResumeVType, walkVType, walkToArchVType, commitVType}` 由 VTypeBuffer 产生（`VTypeBuffer.scala:321-387`：走线中逐槽给最新 walkVType；走完回 arch vtype 时置 `walkToArchVType`；正常提交给 commitVType 并带 `hasVsetvl`）。CtrlBlock 直连 IBuffer（`CtrlBlock.scala:483-487`）。消费语义见 F2D 规格 §10.5/§10.8。
- **WFI**：见 §8.6（请求侧在 ROB，安全确认来自前端 + 内存两侧）。

## 8. 与 CSR 的交互（重点）

> **概览**：ROB 与 CSR（NewCSR）是「触发者」与「执行者」的关系。异常/中断在 ROB 队头定性，但写 mepc/mcause/mtval、委托到 M/HS/VS、进调试模式全是 CSR 的事，算好陷阱目标再递回给前端口。反方向，CSR 持续给 ROB 递三样东西：「有没有中断悬起」「陷阱目标算好了」「有没有致命错误」；ROB 则在提交时把 fflags、脏位、vstart、退休指令数这些「架构可见副作用」侧带给 CSR 落账。**一句话：ROB 定时定序，CSR 定性定值。**

### 8.0 交互信号总览

| 信号 | 方向 | 路径 | 内容 |
|---|---|---|---|
| `io.robio.exception` | ROB → CSR | `Rob.scala:691-714` → `CtrlBlock.scala:881-882`（`bits.pc := s1_robFlushPc`）→ `Backend.scala:550` → CSR 包装器 `CSR.scala:129-144` → `NewCSR.io.fromRob.trap`（`NewCSR.scala:139-154`） | 陷阱请求全包（§5.5） |
| `csrio.memExceptionVAddr/GPAddr/IsForVSnonLeafPTE` | Mem → CSR | `Backend.scala:552-554` | tval 的访存地址侧（与 ROB 的 GPA 读取互补） |
| `io.robio.csr.intrBitSet` | CSR → ROB | `Backend.scala:271` ← `intRegion.io.csrio.interrupt` | 中断悬起电平（§5.3） |
| `io.robio.csr.trapTarget` | CSR → ROB | `Backend.scala:272` ← `NewCSR.trapTargetPc`（`NewCSR.scala:1194-1211`） | `TargetPCBundle{pc, raiseIAF/IPF/IGPF}`，经 §7.3 注入前端 |
| `io.robio.csr.wfiEvent` | CSR → ROB | `Backend.scala:273`；语义 `NewCSR.scala:1183-1186` | `debugIntr || NMI || 任一 topei.IID≠0`，唤醒 WFI |
| `io.robio.csr.criticalErrorState` | CSR → ROB | `Backend.scala:274`、`CtrlBlock.scala:899` | 致命错误态，冻结提交 |
| `io.csr.{fflags, vxsat, vstart, dirty_fs, dirty_vs}` | ROB → CSR | `Rob.scala:751-791, 877-880` → 包装器 `CSR.scala:146-163` `fromRob.commit` | 提交侧带（§8.3） |
| `io.csr.perfinfo.retiredInstr` | ROB → CSR | `Rob.scala:1290`（7-bit 每拍退休数） | CSR 指令计数 perf |
| `io.robio.robDeqPtr` | ROB → CSR | `Rob.scala:371` → 包装器 `CSR.scala:163` | 队头 robIdx（mhpmevent 归属等） |
| CSR FU 写回的 `redirect`（XRet/satp 类） | CSR → EXU 写回网 | 包装器 `CSR.scala:336-350` | `level=flushAfter` 的重定向，走 EXU 通路（§8.4/8.5） |

### 8.1 陷阱链路全图

```
ROB 队头定性（§5）          CSR 定性定值                        回前端
┌ io.flushOut(T0) ─→ 前端 redirect（level/robIdx/ftq）
├ io.exception(T1) ─→ NewCSR.fromRob.trap ─→ TrapHandleModule
│     · exceptionVec 按 ExceptionNO.priorities 选最高优先异常
│       （doubleTrap > breakPoint > IPF > IGPF > IAF > softwareCheck
│         > illegalInstr > virtualInstr > IAM > ecall(M,S,VS,U)
│         > SAM/LAM > SPF/LPF > SGPF/LGPF > SAF/LAF > hardwareError，
│         package.scala:760-780）
│     · 委托判定：medeleg/hedeleg/hideleg → 目标特权级
│     · 向量中断：xtvec 模式（vectored 基址+cause×4）
│     · singleStep 强制 cause=EX_BP（TrapHandleModule.scala:77）
│     └→ TrapEntry{M,MN,HS,VS,D}Event（NewCSR.scala:839-898）：
│        写 xepc←trapPc, xcause←causeNO, xtval←trapInst/memExceptionVAddr,
│        xtval2/htinst←gpaddr 相关, xstatus.PIE/PP 等
│        （TrapEntryMN 仅 NMI/双陷阱；TrapEntryD 进调试模式）
├ GPAMem 读数(T1 发请求, T2 回) ─→ io.exception.gpaddr ─→ xtval2/htinst
└ trapTargetPc(T4) ─→ io.robio.csr.trapTarget ─→ s4 注入前端(T5, §7.3)
```

要点：

1. **cause 的最终选择在 CSR**：ROB 只给 `exceptionVec`（哪个异常位成立）；`TrapHandleModule` 结合委托 CSR 决定「交给谁、cause 编号几」。中断号同样取自 CSR 自身 pending 状态（`intrVec` 来自 topei/intRegion），ROB 只带 `isInterrupt` 标志。
2. **tval 分三路**：非法指令/断点类用 `io.trapInst`（译码期 `trapInstInfo` 经 `CtrlBlock.io.toCSR` 汇入，`CtrlBlock.scala:1001-1003`，产生见 F2D §11.1）；访存类用 MemBlock 直通的 `memExceptionVAddr`；guest 场景的 `gpaddr/htinst` 用 ROB 的 GPAMem 读数。
3. **双陷阱（double trap）与 NMI 走 MN 容器**（`TrapHandleModule.scala:82-87`、`TrapEntryMNEvent`），调试模式陷阱由 `debugMod.io.out.hasDebugTrap` 触发 `TrapEntryD`（`NewCSR.scala:1259-1282`）。
4. 陷阱进入当拍 CSR 会发出 `redirectFlush` 杀掉 in-flight 的 AIA 访问（`NewCSR.scala:1084-1109`），避免陈旧 CSR 读数。

### 8.2 中断采样与使能

ROB 只采样一拍寄存的 `intrBitSetReg`（`Rob.scala:607`）。完整使能链 = CSR 中断全局使能（sstatus/mstatus/hie… 都折进 `intRegion` 的 `interrupt` 输出）→ `intrBitSet` → ROB 四条件（§5.3）→ flushOut(level=flush, interrupt=true) → CSR 按 `isInterrupt` 走中断陷阱路径（不写 xtval）。**中断不做「带外抢断」**：它必须等队头是 interrupt_safe 指令，最坏等一条长延迟访存/AMO 完成——这是精确中断的代价。悬起期间提交降速为一拍一条（§4.1）。

### 8.3 提交侧带信号（`Rob.scala:750-791, 877-880`）

| 信号 | 合成 | CSR 落账 |
|---|---|---|
| `fflags` | 提交槽中 `fflagsWen` 者的累积 `fflags` OR（`Rob.scala:751-760`） | fCSR.fflags |
| `dirty_fs` | 任一提交槽 `fpWen‖fflagsWen`（`RobBundles.scala:228`） | mstatus.FS=Dirty |
| `dirty_vs` | 任一提交槽 `dirtyVs` | mstatus.VS=Dirty；同时触发 vstart 复零（下行） |
| `vxsat` | 提交槽 vxsat OR（`Rob.scala:787-791`） | vxsat CSR |
| `vstart` | 异常且 `vstartEn` 写异常 vstart；否则 `dirty_vs && vstart≠0` 时写 0（`Rob.scala:769-785`） | vstart CSR |
| `retiredInstr` | 每拍真实退休指令数（iretire 解码和，7-bit） | minstret/perf |

全部经 `RegNextWithEnable/GatedValidRegNext` 打一拍后由 CSR FU 包装器并入 `csrMod.io.fromRob.commit`（`CSR.scala:146-163`）。**这些写发生在提交后的 CSR FU 流水级**，与 CSR 指令本身的执行共用 CSR 模块端口，故 ROB 提交不会与在飞的 CSR 指令冲突。

### 8.4 XRet：不经 ROB 队头的重定向

`sret/mret/mnret/dret` 在 CSR FU 内完成状态恢复后，由包装器直接产生一个 **`level=flushAfter` 的重定向**随 EXU 写回发出（`CSR.scala:336-350`，target=`xretTargetPc`，`NewCSR.scala:1213-1228`；critical error 恢复时 target=DebugEntry）。它**不走 ROB flushOut**，而是进入 EXU 重定向通道 → `oldestExuRedirect` → `RedirectGenerator`（§7.2）。两点时序注记：CSR 输出 valid 对 XRet 不打 3 拍延迟（`CSR.scala:323` 的 Mux 分支）；XRet 重定向 `isMisPred=false`、不训练 BPU（BPU 规格 §10.1）。

### 8.5 satp 冲刷（satpFlush）

satp/vsatp 写使 CSR 内部 `flushPipe` 聚合（`NewCSR.scala:995-1046`），经 CSR FU 写回的 `satpFlush` 位进入 ExceptionGen 写回口（`Rob.scala:1256`）→ 队头 `flushOut.bits.satpFlush`（`Rob.scala:684`）→ 前端 redirect → FTQ `backendException` 标记（BPU 规格 §3.4）→ ICache/ITLB 相关刷新。ROB 自己不区分「这是 satp」，只透传标志。

### 8.6 WFI 全流程（`Rob.scala:443-462, 486-507`）

1. WFI uop 入队（无异常、非调试触发）置 `hasWFI`；`hasWFI` 置位期间 blockCommit（§4.2），即 **WFI 提交被冻结**；
2. `io.wfi.wfiReq := hasWFI` 发给前端与内存，两者都安全（`wfiSafe`）后 `io.cpu_wfi` 上报顶层（`CtrlBlock.scala:886-889, 878`）；
3. 唤醒三路：CSR `wfiEvent`（两拍延迟，事件=调试中断/NMI/任一中断 pending）、任何 flushOut、超时——`wfiResume` 时 2^20 拍计数满（`Rob.scala:450-459`）；
4. `io.wfi_enable`（来自 `srnctl.WFI_ENABLE && !singleStepFlag && !debugMode`，`CSR.scala` toDecode custom）为假时强制清 `hasWFI`（`Rob.scala:505-507`）；
5. 唤醒后 WFI 表项照常提交，随后悬起的中断在下一个 safe 队头触发（§5.3 注释：WFI 本身不触发中断）。

### 8.7 singleStep 与调试模式入口

- **置入**：dispatch 侧把 singleStep 挂到 uop（两态 FSM，重命名规格 §5.6），入队时 `hasException |= singleStep`、`numWB := 0`（`Bundles.scala:333-334`，即 singleStep uop 不写回）；
- **定性**：入队口进 ExceptionGen → 队头 `deqHasException`（含 singleStep 位，`Rob.scala:612`）→ flushOut(level=flush) → `io.exception.singleStep`；
- **进入**：CSR `TrapHandleModule` 收到 singleStep 强制 cause=EX_BP；若 dcsr.STEP 使能则 `debugMod` 触发 `TrapEntryD` 进调试模式（`NewCSR.scala:1259-1282`）；随后 `toDecode.singlestep`/`custom.wfi_enable` 反馈回前端管线（禁 fusion、禁 dispatch 入 IQ——重命名规格 §5.6）。
- **触发器（trigger）**：执行期 trigger 命中随写回进 ExceptionGen（`Rob.scala:1261-1262`），`io.exception.bits.trigger` 带给 CSR；`TriggerAction.canFire` 在 CSR/Trigger 模块消费（`CSR.scala:1316`）。

### 8.8 criticalErrorState 与 rob_commit_stuck（`Rob.scala:810, 821-823, 1864-1878`）

- **收**：CSR 致命错误态（如总线致命错）经 `io.csr.criticalErrorState` 直接冻结提交（blockCommit）——机器进入不可恢复前的凝固；
- **发**：ROB 自己的 critical error 只有 `rob_commit_stuck`：非 MMIO 忙碌（`mmioBusy` 豁免）且连续 2^21 拍无提交即触发 `generateCriticalErrors()`；`wfiResume` 时 WFI 睡眠不计入。

## 9. 与分发（Dispatch）的交互

> **概览**：Dispatch 把重命名完的 uop 推进 ROB。V3 的握手是「Dispatch 前端一拍寄存 + ROB 侧再判接收」，且接收与否由 ROB、RAB、VTypeBuffer 三者共同决定。真正的表项写入发生在 ROB 的 `allocatePtrVec` 处，而 `robIdx` 本身在重命名阶段就已分配（重命名规格 §4.5）——入队响应指针只是给下一批用的。**一句话：ROB 说「能收几个」，Dispatch 就推几个；推过来的路上有一拍寄存，重定向当拍全部丢弃。**

### 9.0 交互信号总览（`RobEnqIO`，`RobBundles.scala:300-308`）

| 信号 | 方向 | 说明 |
|---|---|---|
| `canAccept` | ROB → Dispatch | 本拍可入队（§3.3 五条件 AND） |
| `canAcceptForDispatch` | ROB → Dispatch | 余量更大的乐观版（差 8 格）：`RobSize − 2·RenameWidth` 判满（`Rob.scala:972`），供 Dispatch 提前决策 |
| `needAlloc[8]` | Dispatch → ROB | 每槽是否占新表项（firstUop 语义，`CtrlBlock.scala:795`） |
| `req[8]` / `resp[8]` | Dispatch ↔ ROB | 入队 uop（`EnqRobUop`，`Bundles.scala:320-339`）/ 分配的 robIdx |
| `isEmpty` | ROB → Dispatch | 空且本拍无新请求（打一拍，`Rob.scala:503`） |

### 9.1 enqRob 一拍寄存与 redirect 屏蔽（`CtrlBlock.scala:790-805`）

Dispatch 与 ROB 之间隔一层显式寄存 `enqRob`：`req.valid := RegNext(source.valid && !rob.io.redirect.valid)`、`bits := RegEnable(...)`。**重定向当拍的入队请求被整体丢弃**（否则会把将被冲刷的指令写进新表项）。寄存带来的代价是 Dispatch 看到的 `canAccept` 是当拍组合值而数据晚一拍，故 `resp`（allocatePtrVec）按寄存后的视角计算（`Rob.scala:199-202`），保证 robIdx 与写入位一一对应。`EnqRobUop` 关键域：`numWB`（uopNum 初值）、`needEnqRab`（realDestSize 累计条件）、`hasException = 异常‖singleStep`、`stdwriteNeed`、`isXSTrap`、`waitForward/blockBackward/snapshot`（fence 与快照语义）。

### 9.2 接收条件与余量

- ROB 本体余量：`numValidEntries + dispatchNum ≤ RobSize − RenameWidth`（保守，`Rob.scala:971`）；`canAcceptForDispatch` 放宽到 `− 2·RenameWidth`（`Rob.scala:972`），差额 8 格吸收 enqRob 寄存拍与新入队 uop 的折算误差。
- **联合接收**：`rab.io.canEnq / vtypeBuffer.io.canEnq` 用同样的「余量 − RenameWidth」公式（`Rab.scala:255-260`、`VTypeBuffer.scala:311-319`），且都要求 `state == s_idle`（walk 中拒收）；`fromVecExcpMod.busy`（§5.6）任一为真全拒。
- `hasBlockBackward`：blockBackward（fence 类「后不许进」）指令入队后直到 ROB 排空，`canAccept` 恒假（`Rob.scala:194, 430-434, 495-500`）；Dispatch 侧还要求本拍请求里没有 blockBackward 才放行（`CtrlBlock.scala:804`）。

### 9.3 入队到三联缓冲的同步

`robEntries`、`rab`（RAB）、`vtypeBuffer` 三者用**同一份** `io.enq.req` 写入（`Rob.scala:206-212, 379-382, 415-418`）：ROB 收全量宏指令，RAB 只收 `needEnqRab` 者，VTypeBuffer 只收 `vlWen` 者。因此三者深度可不同（352/352/64）而指针独立；重定向时 ROB 只发 `redirect.valid` 与快照端口，三边各自回卷。RAB 满/VTypeBuffer 满等价于 ROB 拒收（§9.2），不存在「ROB 收了 RAB 没收」的窗口。

## 10. 与 LSQ / 存储子系统的交互

ROB 对内存侧只有一组窄接口 `RobLsqIO`（`RobBundles.scala:290-298`，经 `CtrlBlock.io.robio.lsq` → `Backend.io.mem.robLsqIO`，`CtrlBlock.scala:892`、`Backend.scala:275`）：

| 信号 | 方向 | 语义 |
|---|---|---|
| `lcommit / scommit` | ROB → Mem | 本拍提交的 LOAD / STORE 宏指令数（`scommit` 剔除 vls，`Rob.scala:885-887`；打一拍） |
| `commit` | ROB → Mem | 首槽提交脉冲（VLQ/VSQ 退休扫描使能） |
| `pendingPtr / pendingPtrNext` | ROB → Mem | 队头 robIdx（打一拍）与下一队头——LSQ 的 `robHeadPtr` 即此（MMIO 等队头、VSQ 退休扫描，LSQ 规格 §4.1、§7.7） |
| `mmioBusy` | Mem → ROB | uncache 访问挂在队头，豁免 commit-stuck 计数（§8.8） |

LSQ 对 ROB 重定向的消费（`needFlush` 原语、指针回卷、`toRob.exceptionInfo` 产生的访存异常如何回流到 ExceptionGen 的 load/store 写回口）在 LSQ 规格 §4.1、§7.0、§7.5 已详述，此处不重复。**核心闭环**：ROB 按序放行 load/store 的「可见性」（store 提交后才许出队到 Sbuffer，LSQ 规格 §1.1/§6.4），LSQ 用队头指针知道自己什么时候不能再等。

## 11. 后端轨迹与调试（trace / difftest / TopDown）

> **概览**：V3 内置一套 S-Truffle 风格的本地轨迹编码前端：ROB 提交时把每条指令的「类型 + 条数 + 是否分支/异常」递给 Trace 模块，压缩成「块」后交给外层编码器生成 NTRACE 格式流。轨迹缓冲满时会**反压 ROB 提交**——调试可观测性不能破坏正确性，但可以暂时拖慢它。difftest 与 TopDown 则是纯仿真侧设施：前者逐拍对账架构状态，后者回答「队头为什么卡住」。**一句话：Trace 给硬件外部看，difftest 给验证看，TopDown 给性能工程师看。**

### 11.1 S-Truffle 轨迹编码前端（`backend/trace/`）

- **结构**：`Trace` 模块四级（`Trace.scala:28-64`）：s0 收 ROB 提交信息 → s1 寄存 → s2 `TraceBuffer` 压缩 + pcMem 查 PC（ftqIdx/Offset → iaddr，`CtrlBlock.scala:350-355` 的 "trace" 读口）→ s3 出 `toEncoder`。特权级来自 CSR `traceCSR.lastPriv/currentPriv`（`CtrlBlock.scala:359-366`）。
- **ROB 侧载荷**（`Rob.scala:1301-1323`；`io.trace.traceCommitInfo`，`Rob.scala:79-82`）：每提交槽 `{ftqIdx, ftqOffset, itype, iretire, ilastsize}`。`iretire/instrSize` 由打包的 `IretireWidthEncoded` 字段经译码真值表还原（压缩宏指令的「一条 ROB 表项 = 1..RenameWidth 条指令」，表见 `Rob.scala:273-304`）。异常/中断当拍把块 0 改写为 `itype=Exception/Interrupt`、`iretire=0`（`Rob.scala:1313-1322`）。
- **itype 编码**（`trace/Interface.scala:62-139`）：含 Taken/NonTaken/Branch、Jump/Call/Return、push/pop 等；分支写回 taken 时在表项内把 NonTaken 改写为 Taken（§3.4）。
- **反压**：`TraceBuffer` 满（3 组×CommitWidth）或编码器 stall 时 `blockRobCommit` → `rob.io.trace.blockCommit` → 计入 blockCommit（§4.2，`Rob.scala:821-823`）。
- **产出**：`io.traceCoreInterface`（`CtrlBlock.scala:1054`）→ Backend → XSCore → L2Top/XSTile 外接编码器；无编译期开关，运行时由 tile 级 enable/stall 控制。
- **复用**：提交信息还喂给 StoreSet 的 CRC 哈希（`CtrlBlock.scala:439-443`）。

### 11.2 difftest 钩子（Rob 内直接例化，`Rob.scala:1715-1829`）

| 模块 | 条件 | 载荷要点 |
|---|---|---|
| `DiffInstrCommit`（delay=3） | `EnableDifftest‖AlwaysBasicDiff` | 每槽 valid/skip/isRVC/rfwen…/wpdest/wdest/otherwpdest（向量对半拆 64 位）/nFused；Full 时加 pc（经 `dt_pcTransType` 非规范地址转换）、instr、robIdx/lqIdx/sqIdx |
| `DiffLoadEvent`（delay=3） | `EnableDifftest` | load/AMO/vload 的 paddr/opType（MMIO skip 豁免） |
| `DiffTrapEvent` | 同上组 | hasTrap（`isXSTrap` 提交）、cycleCnt/instrCnt、hasWFI、trapCode/pc |
| `io.storeDebugInfo` | Full 组 | store 事件回查 robIdx→pc（MemBlock 组装 store difftest 用） |
| `io.diffRatCommitRobIdx(Vec)` | `basicDebugEn` | 提交 robIdx 喂 `DiffRatStateBuffer`（`rob/DiffRatStateBuffer.scala`，在 RenameTable 内例化做 RAT 影子对账） |

异常/中断的 difftest（`DiffArchEvent`/`DiffNonRegInterruptPendingEvent`）与 CSR 快照在 **NewCSR** 内（`NewCSR.scala:1678-1810`），不在 ROB。

### 11.3 TopDown 与性能事件

- **队头停顿归因**（`debugEn`）：`TopdownRobInfoCollect` 汇聚各 IQ 的发射/取消信息进表项 topdown 字段（`Rob.scala:1571-1630`），队头停顿按优先级给 `debugRobHeadStall`：RobHeadNotIssued / Atomic / Store / load 八细分（ldReason：L3/L2/L1 miss、TLB、MSHR、VIO、MemNotReady，`Rob.scala:1551-1559`）/ Div / Int|FP NotReady / IssueDelay / IssueCancelOg0/Og1/Ld/St / Other（`Rob.scala:1631-1700`）。消费在 Dispatch/Rename 的 TopDown 汇总。
- **队列画像**：`debugTopDown`（队头 vaddr/paddr、robTrueCommit、robHeadLqIdx）、`debugRolling.robTrueCommit`（供 prefetcher monitor）、`rob_1..4_4_valid` 占用率四档（`Rob.scala:1841-1861`）。
- **事件清单**（`generatePerfEvent`，`Rob.scala:1841-1861`）：interrupt/exception/flushPipe/replay 次数、commitUop/commitInstr/Fused/Load/Branch/Store、walkInstr/walkCycle、BRANCH_JUMP/BR_MIS_PRED/TOTAL_FLUSH、IPC 滚动窗口等；另有逐 FU 的 `ipc_futype_*` 与全链路延迟分解（dispatch→enqRs→select→issue→execute→commit，`Rob.scala:1438-1450`）。
- **ChiselDB 表**：`Tip_*`（每拍 ROB 状态，`Rob.scala:357-365`）、`InstTable*`（写回拍记录延迟与异常，`Rob.scala:1478-1514`）、`LoadDebugTable`（load 提交拍记录 vaddr/paddr/miss/TLB 延迟，`Rob.scala:1516-1538`）。
- **仿真触发**：`debug_sim_trig`（SIM_TRIG 指令提交时 dontTouch 引出，`Rob.scala:1467-1472`）。

## 12. 实现注记与已识别的坑

1. **提交路径的「双保险寄存」**：EXU 写回到 ROB 有 CtrlBlock 一拍延迟（并杀掉被新重定向命中的写回，`CtrlBlock.scala:154-162`），commit/rabCommits/vlCommits 又各打一拍（`Rob.scala:406-407`）——跨模块时序对账时务必数清寄存级数，difftest 的 delay=3 也源于此。
2. **`needModifyFtqIdxOffset = false`**（`Rob.scala:669`）：vsetvl 冲刷本想把重定向位置改到 vsetvl 后第一条向量指令（`vsetvlState`/`firstVInstr*` 一整套状态机，`Rob.scala:508-552`），目前改写被禁用，flushOut 恒用队头表项的 ftqIdx/Offset。firstVInstr 寄存器仍在维护但只在被禁用的 Mux 分支被引用——近似死码，动 vsetvl 重取逻辑前先确认此处。
3. **`redirectWalkDistance` 无消费者**（`Rob.scala:974`，声明后未使用）；`NewRobDeqPtrWrapper` 的 `commitCnt/canCommitPriorityCond/commitEn` 输出同样悬空（§4.3）。
4. **`deqHitExceptionGenState` 的两拍对齐**：`deqHasException/deqHasFlushPipe` 依赖 `RegNext(RegNext(commit_w))`（`Rob.scala:613-614`），而 `deqHasReplayInst` 没有这一项——读代码时容易误判为笔误，实际是 ExceptionGen 各来源到达拍数不同。
5. **misPredBlock 是「拍数魔数」**：分支误预测写回冻结提交 3 拍、重定向命中队头再各冻 3 拍（3 位移位计数器，`Rob.scala:795-815`），与 FTQ/BPU 的 resolve 延迟耦合（BPU 规格 §10.3 的 ftqIdxAhead 时序），调整任一侧都需联动验证。
6. **提交时 ftqIdx−1（§4.4）**：commit 上报与 flushOut 上报差一 block，任何新加的「按提交推进 FTQ」逻辑都要先想清楚用哪个。
7. **interrupt_safe 的保守面**：所有 load/store/AMO/CSR/fence/vset 队头都不放行中断（`Rob.scala:1176-1191`），中断延迟下界受最长访存约束；源码 TODO 表明这是有意简化。
8. **walk 起点行首对齐**：walkPtr/快照指针都取 `lineHeadPtr`（行首），配合 `donotNeedWalk` 掩蔽行内已提交槽位——自绘时序图时不要把 walk 起点画成 deqPtr 本身。
9. **`hasWFI` 冻结的是提交不是取指**：WFI 之后的指令仍可入队填满 ROB（WFI 是 NoSpec 时则被 fence 语义挡住，见 LSQ 规格 §14.1 的 waitForward 表）；唤醒条件任一满足即解冻，超时仅 `wfiResume` 有效。
10. **ROB/RAB/VTypeBuffer 深度不一致**（352/352/64）：VTypeBuffer 只存 vset 类，满不等于 ROB 满；三者接收条件必须同时成立才可入队（§9.2），调 Dispatch 停顿归因时先看三者谁是瓶颈。

## 附录 A：信号速查表

| 信号 | 源码位置 | 一句话语义 |
|---|---|---|
| `io.enq.{canAccept, req, resp}` | `Rob.scala:200-202` | 入队握手；resp=本拍分配的 robIdx |
| `io.enq.canAcceptForDispatch` | `Rob.scala:201` | 余量 +8 的乐观接收 |
| `io.writeback / exuWriteback` | `Rob.scala:74-77` | EXU 写回（异常口/普通口），CtrlBlock 已延迟一拍 |
| `io.writebackNeedFlush` | `Rob.scala:77` | 写回携带的「需冲刷」位，OR 进表项 needFlush |
| `io.commits` | `Rob.scala:78`、`Bundle.scala:338-351` | 提交/走线广播（isCommit/commitValid/isWalk/walkValid/info） |
| `io.flushOut` | `Rob.scala:676-684` | 队头冲刷重定向（level=interrupt/satpFlush） |
| `io.exception` | `Rob.scala:691-714` | 陷阱信息包（→ CSR） |
| `io.rabCommits` / `io.vlCommits` | `Rob.scala:406-407` | RAB/VTypeBuffer 提交/走线广播（打一拍） |
| `io.lsq` | `Rob.scala:883-890`、`RobBundles.scala:290-298` | lcommit/scommit/commit/pendingPtr/mmioBusy |
| `io.csr.*` | `RobBundles.scala:274-288` | intrBitSet/trapTarget/wfiEvent/criticalErrorState + 侧带 |
| `io.snpt` | `Bundle.scala:393-399` | 快照端口（enq/deq/useSnpt/select/flushVec） |
| `io.toDecode.*` | `Rob.scala:426-428`、`VTypeBuffer.scala:376-387` | vtype 恢复四件套 → IBuffer |
| `io.wfi` / `io.cpu_wfi` | `Rob.scala:446-449` | WFI 请求与安全上报 |
| `io.trace.*` | `Rob.scala:79-82` | 轨迹提交信息 + 编码器背压 |
| `io.robDeqPtr` | `Rob.scala:371` | 队头指针（CSR/调试） |
| `io.robFull` | `Rob.scala:1291` | `!allowEnqueue`，TopDown 用 |
| `io.isVsetFlushPipe` | `Rob.scala:670` | vsetvl 提交冲刷脉冲 |
| `io.toVecExcpMod.*` | `Rob.scala:1293-1294` | 向量异常合并的寄存器映射与 vset 参数 |
| `io.readGPAMemAddr/Data` | `Rob.scala:717-720` | 异常 gpaddr 读取（GPAMem） |
| `io.fromVecExcpMod.busy` | `Rob.scala:110-112` | 向量异常合并中，卡入队 |
| `Redirect`（flushOut 载荷） | `Bundle.scala:192-258` | level/robIdx/ftqIdx/target/backendIAF/IPF/IGPF/satpFlush… |
| `RobCommitInfo` | `Bundle.scala:336`、`RobBundles.scala:120-153` | 提交槽全字段（ftqIdx 已 −1、ftqOffset=0） |

## 附录 B：源码索引

| 文件 | 行数 | 内容 |
|---|---|---|
| `backend/rob/Rob.scala` | 1926 | ROB 本体：表项/bank、提交仲裁、flushOut、walk、性能 |
| `backend/rob/RobBundles.scala` | 370 | `RobEntryBundle/RobCommitEntryBundle/RobPtr/RobCSRIO/RobLsqIO/RobEnqIO/RobExceptionInfo` |
| `backend/rob/RobEnqPtrWrapper.scala` | 61 | 入队指针（含 flushItself 回卷） |
| `backend/rob/RobDeqPtrWrapper.scala` | 110 | 提交指针（行内推进、异常/中断冻结） |
| `backend/rob/ExceptionGen.scala` | 181 | 异常收集/合并（三级流水） |
| `backend/rob/Rab.scala` | 301 | RenameBuffer：idle/special_walk/walk，RAB 信用 |
| `backend/rob/VTypeBuffer.scala` | 429 | vtype 顺序缓冲与恢复 |
| `backend/rob/DiffRatStateBuffer.scala` | 186 | difftest RAT 影子缓冲 |
| `backend/CtrlBlock.scala` | 937+ | ROB 挂载、enqRob 寄存、重定向合并、前端/CSR 布线 |
| `backend/ctrlblock/RedirectGenerator.scala` | 64 | EXU/访存重定向选最老 |
| `backend/fu/NewCSR/NewCSR.scala` | 1800+ | CSR 本体（陷阱事件、xret、wfiEvent、critical） |
| `backend/fu/NewCSR/TrapHandleModule.scala` | 150 | 异常优先级/委托/cause 选择 |
| `backend/fu/NewCSR/CSREvents/TrapEntry*Event.scala` | 5 件 | M/MN/HS/VS/D 陷阱进入 |
| `backend/fu/wrapper/CSR.scala` | 600+ | CSR FU 包装（fromRob 汇聚、XRet redirect） |
| `backend/trace/{Trace,TraceBuffer,Interface}.scala` | — | S-Truffle 轨迹前端 |
| `frontend/ftq/{Ftq,CommitQueue,BackendRedirectReceiver}.scala` | — | 提交/重定向的接收侧（BPU 规格 §3.5/§10.3） |

## 附录 C：修订记录

| 版本 | 日期 | 内容 |
|---|---|---|
| 1.0 | 2026-10-05 | 初版：ROB 本体（表项/提交/异常/走线）与前端、CSR、Dispatch、LSQ、轨迹五条交互线；基于源码逐行核对，参数取 DefaultConfig 实际值 |
