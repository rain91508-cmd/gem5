# 香山昆明湖 V3 分支预测与取指目标生成（BPU / FTQ / IFU）功能规格说明

> **文档性质**：本文是**功能规格**（functional spec），描述分支预测单元（BPU）、取指目标队列（FTQ）、取指单元（IFU/预译码检查）三个子系统的职责、状态、流程与对外接口，不展开电路实现细节。  
> **基线**：昆明湖 V3 源码树（本仓库），参数取 `DefaultConfig` 实际生效值。  
> **组织方式**：BPU 子预测器（Tage/SC/ITTAGE/RAS/ABTB/MBTB/UTage/uBTB）内部逻辑在 §6–§8 按「结构 → 预测流水 → 训练 → 恢复」展开；§10、§11 是两个专题章节，分别回答「误预测如何处理、预测状态如何恢复」与「BTB 如何安装、训练路径如何组织」；块内多分支并行预测机制集中在 §5。  
> **术语约定**：文中「更老 / 更年轻」指程序序；一个「取指块」（fetch block / FB）指 64 B 对齐窗口内从 `startPc` 开始、到预测的第一条 taken 分支（含）或块尾为止的指令序列；`s0–s3` 为 BPU 流水级，`t0–t3` 为训练流水级，`a0–a2` 为 UTage 内部级；模块名与信号名保留英文原名以便对照源码。

---

## 1. 设计目标与范围

### 1.1 前端的核心问题

前端必须在两条相互冲突的约束下工作：

1. **预测要深**：分支解析（resolve）发生在后端，从取指到解析相隔十余拍。为填满流水线，BPU 必须在解析结果回来之前连续推测生成取指目标（run-ahead），因此预测结果与取指动作必须**解耦**——预测流水线只负责产出「取指目标」，由队列缓冲，取指流水线按队列异步消费。
2. **取指要宽且准**：每个周期要从一个 64 B 窗口内取出最多 32 条（RVC 压缩后）指令，窗口内可能有多条分支、分支可能不是 4 B 对齐、可能跨 32 B 半块甚至跨页。这要求**块内多分支一次性并行预测**（一个 FTB 风格的表项包含多条分支槽位），并在预译码后用硬件检查修正。

由此，昆明湖 V3 前端由三个解耦的部分组成：

- **BPU**（`frontend/bpu/`）：四级流水（s0–s3）的预测器栈，输入「当前取指块起始 PC + 折叠历史」，输出「本块内第一条 taken 分支的位置 / 方向 / 目标」（或顺序跨块），并在 s2/s3 用更强预测器**覆盖（override）**先前级的结果。
- **FTQ**（`frontend/ftq/`）：64 项的取指目标队列，是前端的「程序序账本」：保存每个块的 startPc/taken/endPosition 与 BPU 各预测器训练所需的 meta，接收后端 resolve/commit/redirect，驱动 ICache 预取与取指。
- **IFU**（`frontend/ifu/`）：从 ICache 取回数据后做指令边界划分、RVC 展开、预译码，用 `PredChecker` 检查 BPU 预测是否与指令语义一致（如 jal 没被预测为 taken），不一致则发 IFU 重定向。

### 1.2 覆盖范围

| 模块 | 本文覆盖程度 | 说明 |
| --- | --- | --- |
| BPU 顶层（`Bpu.scala`） | 全量 | §4 |
| 块级预测模型 / 多分支并行 | 全量 | §5 |
| ABTB / MBTB / UTage / uBTB / WriteBuffer | 全量 | §6 |
| Tage / SC | 全量 | §7 |
| ITTAGE / RAS（RasStack + MicroRas） | 全量 | §8 |
| PHR / CommonHR 历史管理 | 全量 | §9 |
| FTQ | 全量 | §3、§10 |
| IFU / PredChecker / InstrBoundary / RvcExpander | 全量（uncache 路径简述） | §12 |
| ICache / ITLB / IBuffer / InstrUncache | **接口级** | 只描述与 BPU/FTQ/IFU 的交互（§3.4、§12.1），内部结构不在本文范围 |
| SimFrontend（仿真前端） | 不覆盖 | `env.EnableSimFrontend` 时替换整个 Frontend |

### 1.3 顶层结构

`Frontend.scala` 中前端整体连接如下（`Frontend.scala:132-265`）：

```
Frontend
├── Bpu          ──prediction/meta──▶ Ftq ──redirect/train/commit──▶ Bpu
│                                   │
│                                   ├─ toPrefetch ──▶ ICache.PrefetchPipe ──▶ WayLookup ─┐
│                                   └─ toMainPipe ──▶ ICache.MainPipe ──req──▶ Ifu ◀─────┘
│                                                                        │
│                                                                        ├─ toIBuffer ▶ IBuffer ▶ 后端译码
│                                                                        └─ wbRedirect ▶ Ftq（预译码修正）
├── ITLB（非阻塞端口，由 ICache PrefetchPipe/MainPipe 共用）
├── PMP / PMPChecker × ipmpPortNum
├── InstrUncache（IFU 的 MMIO/NC 取指通路）
└── IBuffer（36 宽入队 / 8 宽出队）
```

关键约定：

- **BPU → FTQ** 只有三种信息：`prediction`（每块一条：startPc/target/taken/endPosition）、`meta`（每块三份 meta：redirectMeta / resolveMeta / commitMeta）、`s2FtqPtr`/`s3FtqPtr`（override 回写的目标项）。
- **FTQ → BPU** 也有三种：`redirect`（携带恢复 meta）、`train`（resolve 训练）、`commit`（RAS 提交训练）。
- FTQ 自身不产生预测，只做：目标缓存、指针管理、预取/取指请求生成、resolve/commit 训练编排、重定向扇出（`Ftq.scala:64-774`）。

---

## 2. 解耦取指目标生成模型

> **概览**：早期前端把「预测下一条 PC」与「发起取指」放在同一级，预测器变深后时序无法收敛，且每个取指块只能预测一次。昆明湖 V3 的解法是 FTB/FTQ 式解耦：①BPU 每级只输出一个五元组「startPc + 是否 taken + taken 分支位置 `endPosition`」——块内所有分支在预测器内部并行比选，对外只暴露第一条 taken；②FTQ 把五元组按程序序排队，取指侧（ICache 预取/主流水）按自己的节奏从队列读；③块内其他分支的信息以 meta 形式随行，供误预测后训练；④后端解析/提交时按 `ftqIdx` 回溯训练与恢复。**一句话总结：BPU 产出「目标流」，FTQ 是目标流与取指流之间的缓冲区兼账本，IFU 在取指流末端做预译码兜底修正。**

### 2.1 取指目标的表示

BPU 对每个取指块输出（`bpu/Bundles.scala:205-219` `BpuPrediction`）：

| 字段 | 宽度 | 含义 |
| --- | --- | --- |
| `startPc` | GuardedPc（50+guard 位） | 本块起始 PC（32 B 半块对齐，见 §5.1） |
| `target` | GuardedPc | 预测目标：taken 时为第一条 taken 分支的目标；not-taken 时为顺序跨块地址（fall-through） |
| `taken` | 1 | 本块内是否有 taken 分支 |
| `endPosition` | 5 | taken 时 = 第一条 taken 分支的 `cfiPosition`；not-taken 时 = 顺序块边界位置（§5.3） |

`s2Override`/`s3Override` 两个标志随行，标记这条预测是 s1 原生结果还是被 s2/s3 覆盖过（供性能统计；`Bpu.scala:518-519`）。

FTQ 把它存为 `FtqEntry`（`ftq/Bundles.scala:35-39`）：`startPc / taken / endPosition` 三个字段（target 不存——下一块的 startPc 就是它；需要时由后端 PC mem 按 ftqIdx 重建）。

### 2.2 目标流的消费

- **预取指针 `pfPtr`**：只要 `bpuPtr > pfPtr`，FTQ 就向 ICache 预取流水发请求（`Ftq.scala:301`），因此 ICache 可以领先 BPU 流水在幕后填 SRAM（预取深度上限 32，见 §3.6）。
- **取指指针 `fetchPtr`**：向 ICache 主流水发正式取指请求（`Ftq.scala:332-333`），请求里带上 `taken/endPosition/bankSel/vSetIdx`（`FtqFetchReq.fromFtqEntry`，`ftq/Bundles.scala:151-159`）。
- **后端 PC mem**：每次预测写入时，FTQ 同时向后端 PC mem 写入 `ftqIdx → startPc`（`Ftq.scala:358-361`），后端解析分支时用它把 `ftqOffset` 还原成分支 PC（`Resolve` 中的 `pc` 字段由后端生成）。

### 2.3 与旧版（V2）的差别（概念性）

- V2 的 BPU 每级输出完整 FTB 风格的分支列表并在 FTQ 保存多条分支；V3 改为「对外单条 taken + 对内 8 槽位并行比选」（§5），FTQ 表项因此只剩 3 个字段。
- V2 无 2-fetch/2-prefetch 合并；V3 在 FTQ 内做相邻块合并（§3.4）。
- V2 训练只有 resolve 一条路；V3 增加了 s3 预测直接训练 s1 预测器的 `fastTrain` 通路（§11.1）。

---

## 3. FTQ：取指目标队列

> **概览**：FTQ 要防的问题是「前端各部件速度不同、且都会重定向」。①它用一组环形指针（bpuPtr/pfPtr/fetchPtr/commitPtr/pnrPtr）把「预测—预取—取指—提交」四段流水解耦，任何一段都可以独立推进或回卷；②每个表项除了 3 字段预测结果外，还挂三份 meta：redirectMeta（推测态快照，重定向时还原给 BPU）、resolveMeta（训练用表项元数据）、commitMeta（RAS 提交训练）；③重定向（后端或 IFU）一次性把所有指针回卷到 `newFtqIdx`，并把恢复 meta 发给 BPU、把冲刷信号发给 ICache/IFU；④resolve 训练通过 16 项 ResolveQueue 按块归并分支、按序发给 BPU，commit 训练通过 CommitQueue 只送 call/ret。**一句话总结：FTQ = 前端的 ROB，指针组管理生命周期，三份 meta 分管「恢复、训练、提交」。**

### 3.1 存储组织

FTQ 参数：`FtqSize=64`、`ResolveQueueSize=16`、`CommitQueueSize=64`、`BpTrainStallLimit=8`（`FtqParameters.scala:23-27`）。存储全部为寄存器阵列（`Ftq.scala:110-127`）：

| 阵列 | 表项 | 写入者 | 读取者 |
| --- | --- | --- | --- |
| `entryQueue[64]` | `FtqEntry{startPc: GuardedPc, taken, endPosition: UInt(5)}` | BPU prediction 写 | 预取/取指请求生成 |
| `metaQueueRedirect[64]` | `BpuRedirectMeta{phr, commonHRMeta, ras}` | BPU meta 写 | 重定向时发回 BPU |
| `metaQueueResolve[64]` | `BpuResolveMeta{mbtb, tage, sc, ittage, phr, commonHR, utage}` | BPU meta 写 | resolve 训练时发给 BPU |
| `metaQueueCommit[64]` | `BpuCommitMeta{ras: RasCommitMeta{ssp, tosw}}` | BPU meta 写 | commit 训练时发给 RAS |
| `perfQueue[64]` | `PerfMeta`（性能统计） | BPU + resolve 更新 | 性能计数 |
| `ResolveQueue`（独立模块） | 16 项 `ResolveEntry` | 后端 resolve + IFU resolve | BPU train |
| `CommitQueue`（独立模块） | 64 项 `CallRetCommit{rasAction, ftqPtr}` | 后端 callRetCommit | BPU commit |

> 注意：仓库中另有 `ftq/EntryQueue.scala`、`ftq/CfiQueue.scala`、`ftq/MetaQueue.scala`、`ftq/SpeculationQueue.scala` 四个文件，**均未被 `Ftq.scala` 实例化，是重构遗留死代码**（全文检索无使用点）；现行 FTQ 直接用上面的 Reg 阵列。

### 3.2 指针组与推进规则

所有指针语义为「指向**待处理**表项」（`Ftq.scala:91-97`）：

| 指针 | 指向 | 推进 | 回卷 |
| --- | --- | --- | --- |
| `bpuPtr` | BPU 将写入的项 | 正常入队 +1；s2/s3 override 时跳到 `s2FtqPtr+1`/`s3FtqPtr+1`（`Ftq.scala:202-208`） | redirect → `newFtqIdx` |
| `pfPtr`（宽 2） | 下一个预取块 | `toPrefetch.fire` +1（2-prefetch 时 +2） | redirect → `newFtqIdx`；BPU override 时若 ≥ ftqIdx 回卷到 ftqIdx（`Ftq.scala:267-274`） |
| `fetchPtr`（宽 3） | 下一个取指块 | `toMainPipe.fire` +1（2-fetch 时 +2） | 同上 |
| `commitPtr`（宽 2） | 下一个待提交块 | 后端 commit 指针到达时 +1（`Ftq.scala:503-506`） | 不回卷 |
| `pnrPtr` | **point of no return**：BPU 仍可收回的最老项 | `io.fromBpu.meta.valid`（s3 离场）时 := `s3FtqPtr+1`（`Ftq.scala:232-234`） | redirect → `newFtqIdx` |

`passedPnr(ptr) = pnrPtr > ptr`（严格更老），2-prefetch / 2-fetch 的第二块必须 `passedPnr`（§3.4）。`pnrPtr` 之所以能在 s3 meta 发出时推进：s3 表项下一拍必然离开 s3（无论是否 override——override 直接改写 FTQ 表项而不是重新绕流水线），之后 BPU 无法再改它（`Ftq.scala:228-231` 注释）。

不变式检查（`Ftq.scala:103-105, 238-241`）：`fetchPtr/pfPtr ≤ bpuPtr`、`pnrPtr ≤ bpuPtr`、pnr 不得越过仍在 s3 的表项。

### 3.3 BPU 写入路径

`io.fromBpu.prediction.valid = s1_valid && s2_ready || s2_override || s3_override`（`Bpu.scala:510`），即 **s1 离场一拍或任一 override 都会写 FTQ**。写入逻辑（`Ftq.scala:186-226`）：

- 正常入队：`bpuEnqueue = prediction.fire && !redirect.valid`，写 `entryQueue[bpuPtr]`，`bpuPtr+1`。
- s2/s3 override：写入位置不是 `bpuPtr` 而是 `io.fromBpu.s2FtqPtr`/`s3FtqPtr`（该块当初的 ftqIdx），`bpuPtr` 直接回卷到该位置 +1——**介于其间的更年轻表项被隐式作废**（它们由 ICache/IFU 的 flushFromBpu 信号清除，见 §10.4）。override 与 redirect 同拍时 redirect 优先（不写）。
- meta 写入：`io.fromBpu.meta.valid`（= s3_valid）时按 `io.fromBpu.s3FtqPtr` 写三份 meta 阵列（`Ftq.scala:217-226`）。meta 与 prediction 的写入时刻相差两拍（s1 预测先到、s3 meta 后到），由 `s3FtqPtr` 对齐。

### 3.4 预取 / 取指请求生成（含 2-prefetch、2-fetch）

**请求字段**（`ftq/Bundles.scala:122-159`）：预取请求 `FtqPrefetchReq{startVAddr, nextLineVAddr=startPc+64, isCrossLine, vSetIdx×2, backendException}`；取指请求 `FtqFetchReq` 再加 `taken/endPosition/bankSel×2/hasBackendException/hasSatpFlush`。`vSetIdx = get_idx(startVAddr) 与 +1`（跨行时第二 set）；`bankSel` 由起始地址与 endPosition 计算命中哪些 64 B 数据 bank。

**2-prefetch**（`Ftq.scala:281-315`）：把 `pfPtr(0)`、`pfPtr(1)` 两个连续块一次发给预取流水。条件 `canTwoPrefetch`：①第二块 `passedPnr(pfPtr(1))`（简化 ICache/IFU 的冲刷逻辑——第二块必须在 FTQ 内部就能作废，不再需要 ICache 自己冲；第一块可能仍被 override，由 ICache/IFU 用 flushFromBpu 自行冲）；②两块同虚页（`vPageNumber` 相等，避免占用第二个 ITLB 口）；③两块都没有未消化的 backend 异常/satpFlush 标记。不满足则 `twoPrefetchCase := Conflict`，只预取第一块。

**2-fetch**（`Ftq.scala:321-352`）：同理合并 `fetchPtr(0)`、`fetchPtr(1)` 发给 ICache 主流水，额外要求两块指令总数 ≤ 32（`(size0+size1) ≤ FetchBlockInstNum`，`size` 为半字数）。ICache 主流水侧还会因 SRAM bank 冲突、MMIO、ITLB 异常降级为单块（`realTwoFetchValid`，`ICacheMainPipe.scala:141-147`），FTQ 按 `io.fromICache.fromMainPipe.realTwoFetchValid` 决定 fetchPtr +2 或 +1（`Ftq.scala:254-256`）。

**异常标记**（`Ftq.scala:148-166`）：后端带故障的重定向（指令页错误/客户页错误/访问错误）或 `satpFlush` 发生时，`backendException/backendFlagPtr` 记下受影响的 ftqIdx；该标记随取指/预取请求发给 ICache/IFU，使异常注入到**正确的块**上。标记在 `fetchPtr` 与标记点距离 ≥ 3（IFU 流水长度，magic number）后清除——太早清除会被 BPU override 冲掉。

### 3.5 与后端的接口

| 信号 | 方向 | 语义 |
| --- | --- | --- |
| `toBackend.wen/ftqIdx/startPc` | FTQ→后端 | 每次预测入队/override 时写后端 PC mem（`Ftq.scala:358-361`） |
| `fromBackend.resolve × BrhCnt` | 后端→FTQ | 分支解析结果（`Resolve{ftqIdx, ftqOffset, pc, target, taken, mispredict, attribute}`，`Bundle.scala:273-282`），送 ResolveQueue |
| `fromBackend.commit` | 后端→FTQ | ROB 提交指针 `FtqPtr`，`commitPtr` 逐项追平（`Ftq.scala:498-506`） |
| `fromBackend.callRetCommit × CommitWidth` | 后端→FTQ | 提交的 call/ret 信息（`CallRetCommit{rasAction, ftqPtr}`），送 CommitQueue → RAS 提交训练 |
| `fromBackend.redirect` / `ftqIdxAhead` | 后端→FTQ | 重定向请求与提前一拍的 ftqIdx（§10.3） |

### 3.6 反压与满条件

BPU 侧入队反压（`Ftq.scala:172-183`）：

```scala
io.fromBpu.prediction.ready :=
  distanceBetween(bpuPtr, commitPtr) < FtqSize        // 队列本身不满
  && distanceBetween(bpuPtr, fetchPtr) < PrefetchDepth // BPU 领先取指不超过 32 块（PrefetchDepth=32）
  && bpTrainStallCnt < BpTrainStallLimit               // 训练连续卡死不超过 8 拍
```

第三条是防饿死机制：若 BPU 训练接口（`io.toBpu.train`）因预测器 bank 冲突持续反压，而 BPU 继续领跑，老分支的 meta 会被新表项覆盖而永久丢失训练窗口，故训练卡顿达 8 拍即停止领跑。

取指侧发请求条件：预取 `bpuPtr > pfPtr && !redirect.valid`；取指 `bpuPtr > fetchPtr && !redirect.valid && distanceBetween(fetchPtr, commitPtr) < FtqSize-1`（提交指针追上取指指针说明后端已清空该块，不再取指）。

---

## 4. BPU 顶层

> **概览**：BPU 顶层（`Bpu.scala`）要防的问题是「快预测器与准预测器时序矛盾」。①它把 12 个子模块排成 4 级：s1 用寄存器/SRAM-提前读出的 ABTB+UTage（辅以 uBTB 兜底、uRAS 出返回地址、fall-through 出顺序地址）给一个「尽量准」的快速预测；s2 用 MBTB+Tage 快速向量复核方向/位置/属性；s3 用完整 Tage+SC+ITTAGE+RAS 合成最终方向与目标；②每级结果与上一级比较，不一致就发 override——s2/s3 override 都会**直接改写 FTQ 中对应表项并回卷 bpuPtr**，而不是让错误预测流下去；③训练有三条入口：FTQ resolve train（全预测器）、s3 fastTrain（ABTB/UTage）、FTQ commit train（RAS）；④预测器使能由 CSR 分位控制（延迟 2 拍生效）。**一句话总结：四级流水就是四个置信度递增的过滤器，每次修正都以「改写 FTQ + 冲刷 ICache/IFU 在途块」的方式即时生效。**

### 4.1 流水线控制

实例化的子模块与使能（`Bpu.scala:59-108`）：

| 级 | 模块 | 使能信号 |
| --- | --- | --- |
| s1 | `ubtb`(MicroBtb), `abtb`(AheadBtb), `utage`(MicroTage), `uras`(MicroRas), `fallThrough` | `ubtbEnable / abtbEnable（utage 跟随 abtbEnable）/ rasEnable&&mbtbEnable / 恒真` |
| s2 | `mbtb`(MainBtb), `tage`(仅 fastTakenVec 参与) | `mbtbEnable / tageEnable&&mbtbEnable` |
| s3 | `tage`, `sc`, `ittage`, `ras` | 同上 + `scEnable&&mbtbEnable / ittageEnable&&mbtbEnable / rasEnable&&mbtbEnable` |
| 历史类 | `phr`, `commonHR` | 恒开 |

流水控制（`Bpu.scala:110-278`）：

```scala
s0_fire := s1_ready && sramResetDone            // 所有 SRAM 复位完成才启动
s1_fire := s1_valid && s2_ready && io.toFtq.prediction.ready   // 受 FTQ 反压
s2_fire := s2_valid && s3_ready
s3_fire := s3_valid

s3_flush := redirect.valid
s2_flush := s3_flush || s3_override
s1_flush := s2_flush || s2_override

s0_stall := !(s1_valid || s2_override || s3_override || redirect.valid)
// s0 无 PC 有效位：s0_startPc 常驻有效，由 4 选 1 Mux 提供下一块 PC
```

`s0_startPc` 选择（`Bpu.scala:532-541`）：**redirect > s3_override > s2_override > s1_valid（取 s1 预测目标）> 保持 s0_startPcReg**。复位时 `s0_startPcReg` 载入 `resetVector`（`Bpu.scala:141-143`）。`s0_startPc` 为 `GuardedPc`（多 1 位 guard，用于 fall-through 加法溢出检测，见 §5.5）；子预测器内部用 `.unGuard` 裁剪后的 `Pc`。

`startPc` 在 BPU 内三份寄存（`s1/s2/s3_startPc`），与预测一起流动；override 时用对应级的 startPc 写 FTQ（`Bpu.scala:512-517`）。

### 4.2 各级预测合成

**s1**（`Bpu.scala:280-337`）：

1. ABTB 给出最多 4 条候选分支（`abtb.io.result.entries`），逐条判 taken：`isJump（直接/间接跳转）恒 taken`；条件分支 `Mux(utageHit, utageTaken, abtbTakenCtr 方向)`（`Bpu.scala:296-310`）。
2. 用 `CompareMatrix.getLeastElementOH` 取**位置最早**的 taken 分支作为 `s1_abtbFirstTakenBr`；`s1_abtbResult.taken = 任一 taken`。
3. 返回类分支的目标用 `uras.io.specOut.retTarget` 替换（`isReturn && isCanUse`，`Bpu.scala:320-324`）。
4. 最终：`s1_prediction = abtb 有效 ? (abtb taken ? abtb 结果 : fallThrough) : (ubtb taken ? ubtb 结果 : fallThrough)`（`Bpu.scala:325-329`）。uBTB 仅在 ABTB 全 miss 时兜底。

**s2**（`Bpu.scala:339-380`）：MBTB 给出 8 条候选（两个对齐 bank 的结果拼接），方向合成 `takenMask(i) = isJump || (isCond && Mux(tage.fastTakenVec(i).valid, tageFastTaken, mbtbCtr 方向))`；first-taken 同 s1 比选；`s2_prediction = taken ? firstTaken : fallThrough`（fall-through 在 s1 出结果后打一拍随行）。

**s3**（`Bpu.scala:382-474`）：方向合成优先级 **SC > Tage > MBTB 计数器**（`MuxCase(entry.bits.taken, Seq(useSc → scTaken, useTage → tageTaken))`，`Bpu.scala:417-432`）；目标合成（`Bpu.scala:449-457`）：

```
s3_prediction.target = MuxCase(fallThrough.target, Seq(
  taken && useRas    -> ras.io.topRetAddr,          // return：RAS 栈顶
  taken && useIttage -> ittage.io.prediction.target,// 非 return 间接：ITTAGE
  taken              -> firstTakenBranch.target))   // 其余：MBTB 目标
useRas    = firstTakenBranch.attribute.isReturn && ras.enable
useIttage = firstTakenBranch.attribute.needIttage && ittage.io.prediction.hit
```

### 4.3 s2 / s3 override 判定

```scala
s2_override := s2_valid && (
  s2_taken =/= s2_s1Prediction.taken                 // 方向不一致
  || (s2_taken && firstTakenBranch.cfiPosition =/= s1 预测位置)   // 位置不一致
  || (s2_taken && firstTakenBranch.attribute =/= s1 预测属性))    // 属性不一致
```

（`Bpu.scala:374-380`。注意 s2 不比较 target——s2 override 本来就换用 MBTB 目标，后续再变只会被 firstTakenBranchDiff 或 s3 的 target 比较捕获，见 `Bpu.scala:396-398` 注释。）

```scala
s3_override := s3_valid && (
  s3_taken =/= s2_prediction.taken
  || s3_firstTakenBranchOH =/= s2_firstTakenBranchOH
  || s3_targetDiff)   // 按 useRas/useIttage/MBTB 分别比较 topRetAddr / ittage.target / targetLower；
                      // 若发生过 s2_override，则与 s2_prediction.target 比较（Bpu.scala:399-415, 469-474）
```

任一 override 的效果：①该级 flush 所有更年轻级；②`io.toFtq.prediction` 以该级结果改写 FTQ（§3.3）；③`flushFromBpu.stage(2/3)` 通知 ICache/IFU 冲掉该 ftqIdx 及更年轻的在途块（§10.4）；④s0_startPc 改取该级 target；⑤s1 预测器（ABTB/UTage）以该级预测做 fastTrain，并重放 s2_state/tagHit（§6.1、§6.2）。

### 4.4 meta 汇出与训练接口

- `io.toFtq.meta`（= s3 级）打包三份 meta（`Bpu.scala:487-530`）：`redirectMeta{phr, commonHRMeta, ras}`、`resolveMeta{mbtb, tage, sc, ittage, phr, commonHR, utage}`、`commitMeta{ras}`。
- 训练入口 `io.fromFtq.train`（`BpuTrain{startPcVec×4, branches×8, meta, perfMeta}`）广播给所有预测器；`train.ready` = 所有预测器 `trainReady` 相与（bank 冲突反压，§11.3）。
- `fastTrain`：`s3_valid` 时携带 `s3_startPc + s3_prediction` 与 `s3_abtbMeta/s3_utageMeta`，供 ABTB/UTage 提前训练（`Bpu.scala:169-174`）。

### 4.5 BranchAttribute 编码（全文档通用）

每条分支槽位带 4 位属性 `BranchAttribute = branchType(2b) + rasAction(2b)`（`bpu/Bundles.scala:41-147`）：

| branchType | 值 | rasAction | 值 |
| --- | --- | --- | --- |
| None | 0 | None | 0 |
| Conditional（beq/bne/blt/bge/bltu/bgeu） | 1 | Pop（return） | 0b01 |
| Direct（j/jal） | 2 | Push（call） | 0b10 |
| Indirect（jr/jalr） | 3 | PopAndPush | 0b11 |

预译码解码规则（RISC-V RAS hints，`BranchAttribute.decode`，`bpu/Bundles.scala:109-137`）：Direct 且 rd∈{x1,x5} 且非 RVC → Push；Indirect 且 rd∈{x1,x5} → Push；Indirect 且 rs∈{x1,x5} 且 rd≠rs → Pop；RVC 下 rd 用 `inst[12]` 区分 c.jal/c.jalr 与 c.j/c.jr。派生判定：`isCall = hasPush`、`isReturn = hasPop`、`isOtherIndirect = isIndirect ∧ ¬hasPop`、`needIttage = isIndirect ∧ ¬hasPop`（ITTAGE 消费条件）。

---

## 5. 块内多分支并行预测

> **概览**：一个 64 B 取指块最多 32 条指令、可能含十几条分支，但对外每拍只能消费「一条 taken」。①所有 BTB 类预测器以「每对齐半块一组槽位」存储块内分支：ABTB 每组 4 路、MBTB 每对齐 bank 4 路×2 对齐 bank=8 条，方向由各自的 taken 计数器给出，跳转类分支无条件 taken；②每级用 `CompareMatrix` 在 taken 集合中选**位置最早**者作为 first-taken，其 `cfiPosition` 即块的 `endPosition`，其目标即块目标；③没有任何 taken 时用 `FallThroughPredictor` 给出顺序跨块地址（自动处理跨页截断）；④训练时同样按位置归并：FTQ resolve 一拍最多送 8 条分支、并截断在第一条误预测分支之后。**一句话总结：多分支并行预测 = 「每槽位独立方向 + 全局最早 taken 比选」，三个预测级重复同一模式，逐级用更强的方向/目标信息覆盖。**

### 5.1 取指块模型与位置编码

- `FetchBlockSize = 64 B`，`FetchBlockInstNum = 32`（RVC，`instBytes=2`），`CfiPositionWidth = 5`（`FrontendParameters.scala:28, 80-85`）。
- **半对齐**：预测块的 `startPc` 按 `FetchBlockAlignSize = 32 B` 对齐（`bpu/Parameters.scala:62`），因此块由两个 32 B 对齐半块组成。MBTB 索引/取指请求均按 32 B 对齐坐标工作（`NumBtbAlignBanks = 2`）。
- `cfiPosition`（5 位）：指令在 32 B 对齐起点内的半字偏移。后端送来的 `ftqOffset`（以块内真实 startPc 为基准的半字偏移）经 `getAlignedPosition` 换算（`bpu/Helpers.scala:80-96`）：`fullPosition = ftqOffset + startPc[4:1]`，低 5 位为 position，第 5 位为越界 carry（预测块不应跨出 64 B 窗口）。
- 槽位数常量：`NumAheadBtbPredictionEntries = abtb.NumWays = 4`、`NumBtbResultEntries = mbtb.NumWay × NumBtbAlignBanks = 8`、`ResolveEntryBranchNumber = 8`（`bpu/Parameters.scala:71-74`，`FrontendParameters.scala:30`）。

### 5.2 takenMask 的三级合成

| 级 | 槽位来源 | 方向判定 |
| --- | --- | --- |
| s1 | ABTB 4 槽 | `isJump ∨ (isCond ∧ (utageHit ? utageTaken : abtbCtr≥0))` |
| s2 | MBTB 8 槽 | `isJump ∨ (isCond ∧ (tageFastTaken ? tage : mbtbCtr≥0))` |
| s3 | MBTB 8 槽（打拍） | `isJump ∨ (isCond ∧ MuxCase(mbtbCtr, Seq(useSc→sc, useTage→tage)))` |

`s2_fastTakenVec` 是 Tage 的「快速 provider」：s2 拍内在 8 张表×路中按「历史最长命中表」优先级 mux 出的方向（`Tage.scala:121-131`），让 s2 override 拥有接近 s3 的方向信息。

### 5.3 first-taken 比选与 fall-through

`CompareMatrix`（`bpu/CompareMatrix.scala`）对 n 个位置的向量生成「谁比谁早」矩阵；`getLeastElementOH(takenMask)` 返回最早 taken 槽位的 one-hot。first-taken 分支的 `cfiPosition` 写入 `BpuPrediction.endPosition`；其 target（或 RAS/ITTAGE 修正）作为块目标。`getFtqOffset` 可从 position 反推 ftqOffset（性能统计用）。

`FallThroughPredictor`（`bpu/FallThroughPredictor.scala`）无状态：s1 计算 `fallThroughPc = align32(startPc + 64)`；若跨页则截到 `alignPage(fallThroughPc)`，`cfiPosition` 取「块尾或页尾前最后一条指令」的位置（`FallThroughPredictor.scala:64-96`）。它同时给 s1/s2/s3 作为 not-taken 兜底（s2/s3 使用的都是它的 s1 结果打拍副本）。

### 5.4 训练侧的归并与截断

- FTQ `ResolveEntry.branches: Vec[8]` 把同一 ftqIdx 的解析分支按 `cfiPosition` 归并进 8 个槽位（`ResolveQueue.scala:135-155`）。
- 发训练前用 `trainCompareMatrix.getLowerElementMask` 把**第一条误预测分支之后**的所有分支置无效（`Ftq.scala:405-436`）——它们在错误路径上，不得训练（`BpuTrain` 注释：`mispredictBranch` 因此 at-most-one-hot，`bpu/Bundles.scala:282-286`）。
- 各预测器再按槽位的 `cfiPosition/attribute` 与自己的 meta（命中位置）配对更新（各节详述）。

### 5.5 目标编码与 GuardedPc

- BTB 内不存全宽目标：`targetLower` 存 `target[max(TargetWidth,22)+instOffsetBits-1 : instOffsetBits]`（2 B 对齐的低 20–22 位），高位用 `startPc` 高位拼接还原（`TargetFixHelper.getFullTarget`，`bpu/Helpers.scala:130-160`）。
- MBTB（`EnableTargetFix=true`）额外存 2 位 `TargetCarry{Fit/Overflow/Underflow}`，当目标相对 startPc 高位有 ±1 进/借位时纠正高位（`bpu/Bundles.scala:370-395`）。ABTB/uBTB 默认关闭该功能（`targetCarry=None`）。
- `PrunedAddr`：所有 PC 以 `Pc = PrunedAddr(VAddrBits)`（49 位存储，低位 2 B 对齐恒 0 被裁剪）表示；`GuardedPc = PrunedAddr(GuardedVAddrBits=51)` 再加 1 位 guard 捕获 fall-through 加法跨出 Sv48×4 canonical 边界（`PrunedAddr.scala:25-31, 118-154, 199-214`）。
- ITTAGE 是唯一存「目标低 20 位 + region 缓存」方案的组件（§8.1）。

---

## 6. BTB 家族：ABTB / MicroTage / uBTB / MBTB

> **概览**：四个 BTB 类组件按「快 vs 全」分工。①ABTB（1024 项）在 s1 给出块内前 4 条分支的骨架（位置/属性/目标），SRAM 读在 s0 发出、s1 拍内比 tag 并把结果锁进 s2 状态寄存器，比常规 s2 预测器早一拍出结果——它是 MicroTage 的 base table；②MicroTage（2×512 set）只对 ABTB 命中的条件分支给 TAGE 式方向修正，通过 BypassShadowBuffer 合并写并旁路读；③uBTB（32 项全相联寄存器）是 ABTB 全 miss 时 s1 的兜底；④MBTB（8192 项，两层 bank）在 s2/s3 给出完整 8 槽位块视图，并且只在 **mispredict** 时写表——它是 resolve 训练的主要安装点。**一句话总结：ABTB/UTage 用 fastTrain 抢先自我修正，MBTB 用 resolve train 稳定安装，uBTB 兜底，四者共享 WriteBuffer 缓解单口 SRAM 读写冲突。**

### 6.1 AheadBtb（ABTB）

**参数**（`abtb/Parameters.scala:23-64`）：1024 项 = 4 bank × 64 set × 4 way；tag 24 位；targetLower 22 位（`EnableTargetFix=false` → 无 TargetCarry）；taken 计数器 2 位（寄存器阵列，不进 SRAM）；索引哈希 `startPc[7:0] ^ 折叠历史[3:0]`（复用 UTage 表 0 的折叠分量，高 6 位为 setIdx、低 2 位为 bankIdx）。

**条目**（`abtb/Bundles.scala:85-93`）：`{valid, tag(24), position(5), attribute(4), targetLowerBits(22)}`——每 way 存**单条**分支，不存 FTB 块视图。

**预测流水**（`AheadBtb.scala:87-223`）：

- s0：按 bank one-hot 发读请求。
- s1：取回 4 way 条目与计数器，组装 `s1_normalState{startPc := io.newStartPc（= s1_prediction.target，即下一块）, hitMask, ...}`；若 `bpuS2Override` 则复用当前 s2_state、若 `bpuS3Override` 则复用 `bpuS3ReplayState`（s2_fire 时锁存的快照），用 `overrideStartPc` 重算 hitMask。同时把 `fastPositions` 提前一拍送给 UTage。
- s2：输出 `result`（4 × Valid[Prediction]，taken=ctr.isPositive）、`meta`、`toMicroTage`。

**「ahead」的本质**：结果在 s1 周期末锁入 `s2_state`，顶层 s1 就能采样 `abtb.io.result`——比常规「s0 读 s2 出」的 SRAM 预测器早一拍（`AheadBtb.scala:170-172` 注释）。

**训练**（fastTrain，t0→t2 写；`AheadBtb.scala:225-377`）：

- 门控 `t0_fire = fastTrain.valid && abtbMeta.valid && enable`。
- **只有 taken 分支可分配**：`!hit && taken` 时用 PLRU victim 写新条目（把 s3 预测到的 taken 分支抢先装进 s1 预测器）；hit 时仅间接分支目标错误才纠 target（`isIndirect && targetLowerBits 不匹配`）。
- 计数器：对 meta 命中的条件分支——实际 not-taken 或（taken 但该槽位 position 更靠前）→ `selfDecrease`；taken 且 position 相等 → `selfIncrease`。
- multi-hit：两 way 同 set 同 position 命中时，s2 检测并把较低 way 清零（`abtb/Helpers.scala:52-69`）。
- 替换：每 bank 一个 PLRU replacer；分配 touch 与训练 touch 走不同接口（`AheadBtbReplacer`）。

**redirect 交互**：`io.redirect` 清 s1/s2_valid 与 replay 快照；s2/s3 override 时按 §6.1 所述重放状态（`Abstracts.scala:49-55`）。

### 6.2 MicroTage（UTage）与 BypassShadowBuffer

**角色**（`MicroTage.scala:265-268` 注释）：不是独立的下一行预测器，而是 **ABTB 的方向修正器**——只对「存在于 ABTB 中的条件分支」给 TAGE 式预测；ABTB 未命中时它无意义。顶层把它的 `hitVec/takenVec` 拼进 s1 takenMask（§4.2）。

**参数**（`utage/Parameters.scala:23-39`）：2 张表，各 512 set × 1 way × 4 bank（way=1 为时序硬编码）；表信息 `(NumSets, HistoryLength, HistBitsInTag, TagWidth)` = `(512,5,5,8)`、`(512,9,8,8)`；taken 计数器 3 位、useful 2 位；LowTick/HighTick 7/8 位。

**预测流水 a0–a2**（对应 BPU s0–s2，`MicroTage.scala:49-250`）：a0 发读（索引 = PC 去掉 instOffset 后异或折叠历史）；a1 取回条目、算 tagHit、与 ABTB 提前送来的 `fastPositions` 做位置匹配选命中表；a2 输出 `takenVec/hitVec` 与 meta（`readIndex、abtbResult×4、foldedPathHistForTrain`）。meta.valid = 任一 abtbHit；redirect 后一拍不产出预测。

**训练**（仅 fastTrain）：取**最早一条**误预测条件分支（`CompareMatrix.getLeastElementOH`，假定同拍至多一条）；分配表 = 历史比 provider 更长且 useful=0 的表，LFSR 随机优先；分配时计数器初始化 Weak±，useful 低半表 WeakNegative/高半表 WeakPositive；tick 计数器推进清除长期未分配项。

**BypassShadowBuffer**（`utage/BypassShadowBuffer.scala`）：8 项写缓冲 + 读旁路缓存，服务于 UTage 的单口 SRAM：写请求先入队（同索引连续两拍写时直接旁路新条目作为读结果）；队头 dirty 项在距离 > 6 时 `forceWrite` 提前写回；读响应优先级 buffer 命中 > SRAM。

### 6.3 MicroBtb（uBTB）

32 项全相联**寄存器**阵列（`MicroBtb.scala:48`），tag 22 位、单 slot（slot2 预留无效）。在 ABTB 无有效项时兜底（§4.2），命中恒预测 taken。训练（`MicroBtb.scala:106-193`）：resolve mispredict 优先于 fastTrain；hit 且属性/位置/目标全匹配且实际 taken → useful+；hit 失配或 not-taken → useful−，饱和负则重初始化；未 hit 且 taken → 分配。hit 项恰被同拍 fastTrain 覆盖视为 miss。**它参与 RAS 联动：预测为 return 时目标由 uRAS 提供**（§8.2）。

### 6.4 MainBtb（MBTB）

**为什么两层 bank**（`mbtb/Parameters.scala:25-26`）：`alignBank` 按取指块内 32 B 对齐半块划分（`NumAlignBanks = 64/32 = 2`），每个条目只存半块内低 4 位 position（`CfiAlignedPositionWidth = 4`），顶层拼 `posHigherBits` 还原完整 cfiPosition；`internalBank`（每 alignBank 4 个）是物理 SRAM 分 bank，解决读写冲突并降功耗；每个 internalBank 内每 way 一片独立条目 SRAM + 一片独立计数器 SRAM（计数器更新频繁，分离省电）。

**参数**：8192 项 = 2 alignBank × 4 internalBank × 256 set × 4 way；tag 16 位；targetLower 20 位 + TargetCarry（`EnableTargetFix=true`）；taken 计数器 2 位；替换器 LRU。地址切分 `[instOffset|internalBankIdx(2)|setIdx(8)|tag(16)]`（`mbtb/Helpers.scala:30-45`）。

**预测**（`MainBtb.scala:62-100`，`MainBtbAlignBank.scala:97-191`）：s0 顶层按 `startPc` 的 alignBank 序号把两个半块地址旋转发给两个物理 alignBank（第一个保留低位、第二个取对齐地址），同时发 `posHigherBits` 与 `crossPage` 标记；bank 内按 internalBankIdx one-hot 读一片。s1 比对 tag 得 `rawHitMask`，过滤 `position < alignedInstOffset` 与 `crossPage` 的命中（跨页时整个 bank 的条目全部无效，满足 ICache 单页要求），输出该半块的 4 条 `Valid[Prediction]`；`s1_positions` 提前送 Tage 做 tag 计算。s2 打拍输出 `predictions × 8` 与 `metas`。

**训练**（resolve train，`MainBtb.scala:104-142`，`MainBtbAlignBank.scala:193-300`）——**BTB 安装的核心路径**：

- **只在 mispredict 时写条目**：`t1_entryNeedWrite = mispredict && (!hit || attribute.needIttage || attribute 变化)`。未命中 → 用 LRU victim 分配新条目（安装）；命中且是 OtherIndirect（MBTB 兼作 ITTAGE 的 base table，条目要记录 `needIttage` 属性供预测时选择 ITTAGE）或属性变化（疑似自修改代码）→ 重写；命中且普通条件/直接分支 → **不写条目**，只更计数器。
- 计数器：每 meta way 若被本次写覆盖 → 重置 WeakPositive；否则按与该 position 匹配的条件分支实际方向 `getUpdate(actualTaken)`。计数器更新走 `Queue(pipe,flow)`，与条目写入不合并，flush 不作用于计数器。
- 条目写经 `entryWriteBuffer`（WriteBuffer，4 项 × 4 way 口），写请求先 RegNext 一拍再入 buffer；SRAM 写仍要让位读口。
- multi-hit：s2 检测同 position 多 hit → flush victim way；与条目写同 set 同拍且写的是清零项时丢弃 flush。
- `io.s3_takenMask` 端口已接线但顶层从未消费——replacer touch 实际用 `t1_actualTakenMask`（死端口，见附录 B）。

### 6.5 WriteBuffer 通用机制（`bpu/WriteBuffer.scala`）

ABTB / MBTB / Tage / SC 的单口 SRAM 都经它缓冲写：

- 每端口 4 项；写请求**无条件入队**，满时按 PLRU 覆盖最旧 dirty 项（不反压）。
- 读优先于写：SRAM 读口空闲时才排队写回；写命中已在 buffer 的项时比较数据变化再置 dirty；`tag` 字段用于跨端口同项冲突检查。
- `needResetCtr`（ABTB 计数器复位）/ `writeResp`（replacer touch）随写回一起驱动。

---

## 7. 方向预测：Tage 与 SC

> **概览**：Tage/SC 只回答「条件分支 taken 吗」。①Tage 8 张 512 组×4 bank×2 路的标记表（历史 4→397 几何分布）在 s0 读出、s2 完成 provider/alt 选择，另给 s2 一个 fastTakenVec 参与 override；②训练走 resolve train 的 t0–t3 流水，t0 用 meta 免读表或发起训练读，t3 才写 SRAM（经 WriteBuffer），误预测时向比 provider 更长的表分配新项，useful 位由「分配失败计数器」驱动周期性全清；③SC（统计校正器）8 张 128 组×8 路的 6 位有符号计数器表（path/global/bw/imli/bias 五类索引）在 s2 累加 percsum 并与自适应阈值比较，超过阈值则覆盖 Tage；④方向合成最终优先级 s3 内为 SC > Tage > MBTB 计数器。**一句话总结：Tage 管「历史相似的方向」，SC 管「Tage 犹豫时的精修」，两者都只在 s2/s3 生效，s1 的快速方向由 ABTB/UTage 负责。**

### 7.1 Tage

**参数**（`tage/Parameters.scala:23-84`）：8 表统一 (Size=4096, Ways=2, Banks=4) → 每表 512 组；历史长度 4/9/17/29/56/109/211/397；tag 13 位（全表统一，无「表越大 tag 越宽」）；takenCtr 3 位（SaturateCounter，WeakPositive=4/WeakNegative=3）；usefulCtr 2 位初 0（FoldedSRAM 折叠存储）；`UseAltOnNa` 16 个 5 位计数器；WriteBuffer 深度 4；useful 全清触发计数器 8 位。

**哈希**（`tage/Helpers.scala:26-66`）：每表三个折叠历史——`forIdx = fold(HL, min(HL,9))`（索引）、`forTag0 = fold(HL, min(HL,13))`、`forTag1 = fold(HL,12)<<1`。`setIdx = pc[11:3] ^ forIdx`（bankIdx=pc[2:1] 全表共用）；预测 tag `= pc[24:12] ^ forTag0 ^ forTag1 ^ cfiPosition`；训练 rawTag 同式减 position，t1 再补异或 position。

**预测流水**（`Tage.scala:61-195`）：s0 发读（port 0，历史用 `phr.io.s0_foldedPhr`）；s1 取回并按 MBTB 提供的 `s1_positions` 逐分支算 tag 命中；s2 选择——provider = 历史最长命中表、alt = 次长；`useProvider = hasProvider && !(USE_ALT_ON_NA[provider,altConf] 为正 && providerCtr 弱)`；每分支输出 `takenVec(i) = (useProvider ∨ hasAlt) && enable → (useProvider ? provider : alt)`；同时给 SC 送 `providerTakenCtrVec`。meta 每分支记录 `useProvider/hasProvider/hasAlt/providerTableIdx(3b)/providerWayIdx/providerTakenCtr(3b)/providerUsefulCtr(2b)/altOrBasePred/altConf`（`tage/Bundles.scala:114-128`）。

**训练**（`Tage.scala:197-659`，写请求在训练输入后 **3** 拍发出）：

- t0：`needRead = 任一分支（mbtbHit ∧ isCond ∧ (mispredicted ∨ (¬useProvider ∧ hasAlt)))`——meta 只够 provider-only 训练；需要读 alt/分配信息时向 port 1 发训练读（setIdx 用 `trainFoldedPhr`）。训练读与 s0 预测读同 bank 冲突时拉低 `trainReady`。
- t1/t2：重算 tag（`^cfiPosition`）、（必要时）从 SRAM 重读 provider/alt；生成 `TrainInfo{provider/alt 新旧 ctr、needAllocate、needUpdateProviderCtr（方向饱和则不写）、needUpdateProviderUseful（provider 对∧alt/base 错才 inc）、trainUseAltOnNa}`。
- t3：分配表 = 历史**长于** provider 的表（无 provider 则全部）；路优先级 空项 > ctr 弱∧useful 饱和负 > useful 饱和负；15 位 LFSR 随机过滤后 PriorityEncoderOH（偏向短历史表）。分配初值 `takenCtr=Weak±actual, useful=0`。同拍可对不同 way 混合「计数器更新/useful 更新/分配」。
- **useful 位清除**：`usefulResetCtr`（8 位）在「需分配但失败」时自增，饱和（255）后逐 bank 逐 set 扫描清零 useful（每拍一个 set），复位期间读出 useful=0。无时间驱动的衰减。
- USE_ALT_ON_NA（16×5 位）：t3 按 8 分支聚合 inc/dec 饱和步进。

### 7.2 SC（统计校正器）

**参数**（`sc/Parameters.scala:23-101`）：8 张表 = path×2 + global×2 + backward×2 + imli×1 + bias×1；除 bias 外每表 128 组 × 2 bank × 8 路（`NumWays(SC) = NumBtbResultEntries = 8`），bias 表 128 × 2 × 32 路（`BiasUseTageBitWidth=2` → way 数 = 8<<2）；条目 6 位**有符号**饱和计数器；每 way 一份 13 位阈值计数器（初值 1130，合法域 [832, 8064]，`MinThreshold=(8+5)<<6`、`MaxThreshold=8×63<<4`）；写经 WriteBuffer(4)。

**索引**（`sc/Helpers.scala:34-153`）：`setIdx = pc[11:5] ^ fold(HL,7)`——path 表折叠 path 历史（PHR）、global/bw 表折叠 `commonHR` 的 ghr/bw、imli 表折叠 IMLI、bias 表纯 PC。wayIdx = `cfiPosition[4:3]^cfiPosition[2:0]` 折叠 5 位 position 为 3 位。

**预测**（`Sc.scala:108-347`，s0 读 s2 判）：每计数器贡献 `Cat(ctr,1)`（=2·ctr+1）按路求和 percsum；总分 = `biasPercsum[Cat(wayIdx, {providerWeak, providerTaken})] + Σ(各表对应路组 7 个计数器)`；`scPred = 总分 ≥ 0`；阈值按 Tage provider 置信度分级右移——饱和→`>>4`、中→`>>5`、弱→`>>6`（弱置信要求总分绝对值 ≥ NumTables+5）；`useScPred = 超阈 && enable`。meta 记录每分支 `scPred/tagePred/tageCtr/tagePredValid/useScPred/sumAboveThres/scBiasLowerBits`。

**训练**（`Sc.scala:349-688`，写请求在训练输入后 **2** 拍）：t0 重算训练 idx、按 MBTB meta 找分支 way、判 `writeValid`（SC 用了且对了就不训练）；t1 更新阈值——`scWrong` 则 inc、`(scCorrect ∧ ¬sumAboveThres)` 则 dec，钳位 [832, 8064]；表项更新规则 `needUpdate = tagePredValid ∧ (scPred≠taken ∨ ¬sumAboveThres)`，同表多分支 inc/dec 合并为一步（SignedSaturateCounter 步进）；t2 写回。bank 冲突同样拉 `trainReady`。

### 7.3 方向合成优先级汇总

| 级 | 条件分支方向优先级 | 备注 |
| --- | --- | --- |
| s1 | UTage > ABTB 计数器；ABTB 全 miss 时 uBTB（恒 taken） | uBTB 非 taken 时 fall-through |
| s2 | Tage fastTakenVec > MBTB 计数器 | s2_override 数据源 |
| s3 | SC > Tage > MBTB 计数器 | SC 需超阈才启用 |

---

## 8. 间接目标预测：ITTAGE 与 RAS

> **概览**：直接分支（jal/条件）目标由 BTB 低 20–22 位还原即可，但间接跳转（jr/jalr）与 return 的目标每次可能不同。①ITTAGE 5 张表存「目标低 20 位 + 16 项 region 缓存」的分解编码，预测时在 BPU s2 选 provider（历史最长命中表），s3 重组完整目标，仅对 `needIttage`（非 return 间接）分支生效；训练在 mispredict 且 provider 非正确时向更长历史表分配。②return 由两级 RAS 处理：s3 的 RasStack（16 项提交栈 + 32 项推测环队列 + 3 位同址合并计数）在预测到 call/ret 时推/弹出返回地址（call 的 `PC+2`，即 RVC 返回地址），每块预测把 5 个栈指针+栈顶存入 FTQ redirectMeta，重定向时按快照恢复并重做被冲掉的 push/pop；s1 的 MicroRas 跟踪 s2/s3 在途 call/ret 配对抵消，给 s1 的 return 预测一个无冒险的栈顶。**一句话总结：间接目标 = ITTAGE（带 region 缓存），return 目标 = RAS（推测栈 + 指针快照恢复），二者在 s3 目标 MuxCase 中互斥且 RAS 优先。**

### 8.1 ITTAGE

**参数**（`ittage/Parameters.scala:23-82`）：5 表 (Size, HL) = (256,4)/(256,8)/(512,13)/(512,16)/(512,32)，每表按 NumBanks=2 分 bank（FoldedSRAM，单口+WriteBuffer 4）；tag 9 位；置信计数 2 位；useful 1 位；`TargetOffsetWidth=20`；region 缓存 16 项 × 2 读口、PLRU 替换；`RegionBits = VAddrBits − 20`（本配置 VAddrBits=50 → 30 位）。

**条目**（`ittage/Bundles.scala:44-51`）：`{valid, tag(9), confidenceCnt(2), targetOffset{offset:20, pointer:4, usePcRegion:1}, usefulCnt(1), paddingBit}`，共 38 位。

**目标重组**（`Ittage.scala:232-243`）：`targetOffset.offset` 是**绝对目标低 20 位**（非块内偏移）；高 30 位查 region 缓存——命中且 `!usePcRegion` 用缓存 region，否则用当前取指块 PC 的 region（同页跳转场景零缓存成本）。

**预测流水**（`Ittage.scala:82-269`）：s1 无条件发读（`s1_isIndirect = true.B`，功耗门控被注释）；s2 `ParallelSelectTwo` 选历史最长命中表为 provider、次长为 altProvider；`providerNull = cnt 饱和负`，providerNull 且有 alt 时用 alt 目标；s3 打拍输出 `hit/target`。meta 记录 `provider/altProvider 表号、altDiffers、providerUsefulCnt、providerCnt、altProviderCnt、allocate、providerTarget、altProviderTarget`（t0→t1 各字段按 valid 门控采样省电）。

**消费**：仅当 first-taken 分支 `attribute.needIttage && ittage.hit`（§4.2）；`useAltOnNa` 寄存器在本版**未使用**（退化为「providerNull 必用 alt」）。

**训练**（`Ittage.scala:116-402`，2 拍流水 + WriteBuffer）：取 `needIttage ∧ taken` 的第一条训练分支；provider 更新 `ctr.getUpdate(providerTarget == 实际目标)`；alt 惩罚——providerNull 用了 alt 且 mispredict 时也训练 alt 表；**分配**条件 `mispredict ∧ ¬(provider 对但无信心)`，分配表在**预测时**记入 meta（未命中∧useful=0∧历史长于 provider 的表，LFSR 随机选），分配初值 `ctr=WeakPositive, useful=0` 并写实际 targetOffset，同时把实际目标 region 写入 region 缓存（PLRU）；每 2^8 次分配失败 tick 后全表逐 set 清 useful。

### 8.2 RAS

**主 RAS（`Ras` + `RasStack`）**，纯寄存器实现（`Ras.scala:55-56`）：

- **栈结构**（`RasStack.scala:67-84`）：`commitStack[16]`（已提交镜像）+ `specQueue[32]`（推测环队列，元素 `RasEntry{retAddr: GuardedPc, ctr: 3b}`）+ `specNos[32]`（next-of-stack 指针）；指针 `nsp`（提交栈顶）/`ssp`（推测视角提交栈顶）/`sctr`（同址合并计数）/`tosr/tosw`（specQueue 读/写顶）/`bos`（最老有效）。
- **push/pop**：`ras.io.specIn` 在 s3_fire 时携带 s3 预测属性（`Bpu.scala:226-229`）；`specPush/Pop = valid && attribute.isCall/isReturn`（PopAndPush 两者都做），受 `stackNearOverflow`（`distanceBetween(tosw,bos) > 30`）门控。push 地址 = `getCfiPcFromPosition(startPc, cfiPosition) + 2`——**call 指令 PC+2（RVC 返回地址）**（`Ras.scala:70-73`）。
- **同址合并**：push 时栈顶 retAddr 相同且 `ctr<7` 则只 `sctr+1`，否则 ssp++ 且 ctr=0；pop 对称递减（`RasStack.scala:134-171`）。
- **快照与恢复**：每块预测把 `RasRedirectMeta{ssp, sctr, tosr, tosw, nos, topRetAddr}` 存入 FTQ redirectMeta（`Ras.scala:76-90`）；FTQ redirect 时回送，RAS 条件恢复 4 指针并——**call 误预测重做 push（callAddr=cfiPc+2）、ret 误预测重做 pop**（`Ras.scala:92-103`，`RasStack.scala:389-413`）。下一拍栈顶 `timingTop` 组合处理 redirect/spec-pop/realPush 等六种情形保证 `io.topRetAddr` 无冒险；真实写栈用两拍流水 + 写旁路（`RasStack.scala:173-315`）。
- **提交维护**：FTQ commit train（`CommitQueue` 出队 → `io.toBpu.commit{meta.ras, attribute.rasAction}`）驱动 commitStack 同步 push/pop（数据取 `specQueue[metaTosw].retAddr`）；commit 时若 `metaSsp ≠ nsp` 强制 `nsp := metaSsp` 防 RAS 永久损坏（`RasStack.scala:335-382`）。

**MicroRas（uRAS）**（`MicroRas.scala`）：无栈存储，只跟踪 s2/s3 在途的 `hasPush/hasPop`；s1 预测遇 RET 时与在途操作配对抵消，输出下一拍可用栈顶 `{retTarget, isCanUse}`（取自主 RAS 的 `topRetAddr`）；`redirectDelay1` 强制 isCanUse=false。s1 的 ABTB/uBTB return 预测目标都经它替换（`Bpu.scala:283-287, 320-324`）。

---

## 9. 历史管理：PHR 与 CommonHR

> **概览**：预测器需要两类历史：路径哈希历史（PHR，喂 Tage/ITTAGE/SC-path/UTage 的索引与 tag）和块级全局方向历史（CommonHR，喂 SC 的 global/bw/imli 表）。①PHR 不是移位寄存器而是 532 位循环位向量 + 指针：每次块级 taken 用 15 位 `pathHash(pc^target)` 重写低 15 位窗口并前进 2 位（非 taken 不进历史），更新经一拍 pending 缓冲以便 override 取消；②47 个折叠历史分量（8+5 张表×3 + SC 2 + UTage 2×3）由 PHR 增量维护，s1/s2/s3 各持一份快照，s2/s3 override 用「预读最老位」快路径即时修正；③重定向恢复靠 FTQ 存的 `PhrMeta{phrPtr, phrLowBits(13)}`：高位 519 位从物理 PHR 按指针重构、低 13 位用快照纠错，得到「预测时刻完整 PHR」后**全量重算**折叠历史；④CommonHR 用 8 项 HistQueue 管理块级 GHR(16b)/BW(8b)/IMLI(8b)，按块内命中分支的相对位置压缩移位。**一句话总结：PHR 用「指针 + 低位快照」把 532 位历史的恢复成本压到 13 位 meta，CommonHR 用块队列把「多分支同拍」的 GHR 语义做对。**

### 9.1 PHR 结构与更新

- 宽度：`PhrHistoryLength = ceil((397 + 2×64 + 4)/4)×4 = 532`（397=最大表历史；`Shamt×FtqSize+FtqFullFix=132` 为 FTQ 满时溢出保护，`FrontendParameters.scala:40-58`）。
- 逻辑视图：`getPhr(ptr) = (Cat(phr,phr) >> (ptr+1))[531:0]`，位 0 最旧、位 531 最新（`Phr.scala:57-58`）。
- **更新单位是「块」，不是「分支」**：取本块 first-taken（或块级预测）的 `pathHash = Cat(pc(9,1),0000) ^ target(16,2)`（15 位，magic numbers，`phr/Helpers.scala:60-63`）。taken：`phrPtr -= 2`，低 15 位窗口整体重写为 `Cat(hashHigh^旧低13位, shiftBits)`；非 taken：原样写回旧低 13 位（幂等）（`phr/Helpers.scala:84-95`，`Phr.scala:288-297`）。
- **pending 机制**：s1/s2-override/s3-override 的更新先锁 pending，下一拍提交；redirect 取消所有 pending，高级 override 取消低级 pending；读侧组合旁路 `pendingPhrValue`（`Phr.scala:47-74, 262-281`）。

### 9.2 折叠历史与各级快照

折叠集合 `AllFoldedHistoryInfo` 共 **47 项**（`bpu/Parameters.scala:90-102`）：Tage 8×3 + ITTAGE 5×3 + SC-Path 2×1 + UTage 2×3，每项按 `compLen` 分块异或折叠（`PhrHelper.computeFoldedHist`）。增量更新为「移位 + 环绕位 XOR + hash XOR」；s2/s3 用预读的最老位（`PhrAllFoldedHistoryOldestBits`）走快路径，并用 XSError 断言与全量重算一致（`Phr.scala:209-250`）。

各级快照：`s1/s2/s3_foldedPhrReg = RegEnable(上一级, fire)`，s0 输出由 `redirect > s3_override > s2_override > s1_taken` 四路 Mux 选胜者（`Phr.scala:89-96, 303-311`）。训练历史：`phr.io.trainFoldedPhr`（resolve 时刻历史）与 `train.meta.phr`（预测时 meta）两套并存。

### 9.3 redirect 恢复（PHR）

`PhrMeta = {phrPtr, phrLowBits(13b)}` 在 s1 生成、随 s1 预测写 FTQ（`Phr.scala:102-108`）。恢复公式（`Phr.scala:60-63, 200-207`）：

```
redirectPhr = Cat(getPhr(meta.phrPtr)[531:13], meta.phrLowBits)
// 高位 519 位：年轻错误路径只污染低位，物理 PHR 高位仍可信，按快照指针重构
// 低 13 位：用预测时快照纠错
redirectS0FoldedPhr = getNextFoldedPhr(redirectPhr, computeAllFoldedPhr(redirectPhr), ...)
// 不依赖增量折叠，直接全量重算 47 个折叠分量
```

### 9.4 CommonHR

- 寄存器 `commonHR{ghr:16, bw:8, predStartPc}` + `imli:8` + `HistQueue[8]`（每块一项），4 指针 `enqPtr/predPtr/writePtr/recoverPtr`（`CommonHR.scala:57-72`）。
- 块内更新 `getNewHR`（`commonhr/Helpers.scala:25-35`）：`numShift = taken ? numLess : numHit`（位置早于当前 CFI 的命中条件分支数 / 总命中数，s2 按 position 去重预计算）；`ghr = old << numShift`，若该分支 cond∧taken 再拼 `histBit`（bw 仅后向 taken 才拼 1；后向判定 = `cfiPc 低 20 位 > target 低 20 位`）。IMLI：后向条件 taken 饱和 +1 否则清零。
- s0 读优先级：`r0(redirect) > r1(redirect 延迟拍) > s3_override→histQueue(recoverPtr) > s2_override→s1_commonHR > s3 同拍旁路 > histQueue(predPtr)`（`CommonHR.scala:393-406`）。
- redirect 恢复：r0 锁存（携带 `CommonHRMeta{ghr,bw,imli,hitMask,attribute,position×8}`），r1 用同一 `getNewHR` 重算并覆盖 `commonHR/s1/s2_commonHR`，同时写 `histQueue(recoverPtr)`。
- 训练 meta：`BpuResolveMeta.commonHR`（SC global/bw/imli 训练索引用）；s3 的 `s3ResolveMeta` 汇入 `BpuRedirectMeta.commonHRMeta`。

---

## 10. 专题：误预测处理与预测状态恢复

> **概览**：误预测在四个位置被发现，越晚代价越高。①BPU s2/s3 override（+s1~+2 拍）：只改写 FTQ 表项、冲掉 ICache/IFU 中该 ftqIdx 的在途块（由 `pfPtr < bpuPtr` 不变式保证在途块只可能是该块本身），并重放 s1 预测器状态——**后端无感**；②IFU PredChecker（+4~5 拍）：预译码发现 jal/jalr/ret 未被预测 taken、或非 CFI 被预测 taken，发 `wbRedirect`（level=flushAfter），FTQ 视为一次带训练的重定向；③后端 resolve mispredict：真正的高代价重定向，FTQ 收到后回卷全部指针、把 redirectMeta 发回 BPU 恢复 PHR/CommonHR/RAS、把冲刷发给 ICache/IFU，同时该分支经 ResolveQueue 训练 BPU；④异常/中断/satpFlush/访存违例重定向：同 ③ 但 `isMisPred=false`（不训练预测器，PHR/RAS 仍要恢复）。**一句话总结：恢复 = 指针回卷（FTQ）+ 表项改写（BPU override）+ meta 回放（PHR/CommonHR/RAS）+ 冲刷扇出（ICache/IFU/IBuffer），训练与恢复共用同一次 redirect 事件。**

### 10.1 发现时刻与代价

| 发现者 | 时刻（相对 s1 预测） | 代价 | 训练？ |
| --- | --- | --- | --- |
| BPU s2_override | +1 拍 | 冲 s1、改写 FTQ、ICache/IFU 在途块 | fastTrain（ABTB/UTage） |
| BPU s3_override | +2 拍 | 冲 s1/s2、改写 FTQ | fastTrain |
| IFU PredChecker | +4~5 拍（IFU s2→wb） | FTQ 重定向（flushAfter），冲 ICache/IFU | resolve train（`canTrain` 的部分） |
| 后端 resolve | +10~20 拍 | 全前端冲刷 + 后端 walk | resolve train + redirect 恢复 |
| 异常/中断/访存违例 | 后端 | 同上 | 不训练（PHR/CommonHR/RAS 仍恢复） |

### 10.2 恢复动作总表

| 状态 | 恢复机制 | 触发 |
| --- | --- | --- |
| FTQ 指针 | `bpuPtr/pfPtr/fetchPtr/pnrPtr := newFtqIdx`（`Ftq.scala:367-373`） | 任何 redirect |
| ICache（预取/主流水/WayLookup） | `redirectFlush` 全冲 + `flushFromBpu.stage2/3`（冲 ftqIdx ≥ X 的在途块，`BpuFlushInfo.shouldFlushBy`，`ftq/Bundles.scala:74-91`） | redirect / BPU override |
| IFU | `backendRedirect` 冲 s0–s2 全流水 + `flushFromBpu`；s0_flushFromBpu 用 stage3 判定（`Ifu.scala:110-135`） | 同上 |
| IBuffer | `ibuffer.io.flush = RegNext(backend redirect valid)`（`Frontend.scala:140, 253`） | 后端 redirect |
| BPU 内部流水 | s3_flush/s2_flush/s1_flush 层级（§4.1）；s1 预测器用 s2/s3 override 数据重放 | override / redirect |
| PHR | `PhrMeta{phrPtr, phrLowBits}` 回放 + 全量重算折叠历史（§9.3）；pending 全清 | redirect（含 IFU redirect） |
| CommonHR | `CommonHRMeta` 回放 r1 重算 + HistQueue 恢复（§9.4） | redirect |
| RAS | `RasRedirectMeta{ssp,sctr,tosr,tosw,nos,topRetAddr}` 回放 + 按 mispredict 属性重做 push/pop（§8.2） | redirect；commit 校正 `nsp := metaSsp` |
| uRAS | `redirectDelay1` 强制一拍不可用 | redirect |
| backendException 标记 | `backendFlagPtr` 持有至 fetchPtr 距离 ≥3（§3.4） | 后端带故障 redirect |

### 10.3 后端误预测重定向全流程

1. 后端解析发现 mispredict，发出 `Redirect{ftqIdx（误预测分支所在项）, ftqOffset, pc, target, taken, attribute, isMisPred, level, backendIPF/GPF/AF...}`；同时提前一拍发 `ftqIdxAhead` 让 FTQ 预读 meta 阵列（`BackendRedirectReceiver.scala:23-53`：ahead 命中时 redirect 当拍生效，否则延一拍——"Magic! Do not touch!!!"）。
2. `newFtqIdx = ftqIdx + 1`（重定向分支自身 flushItself 且 offset 0/1 时为 ftqIdx，`Bundle.scala:224-228`）。
3. FTQ：指针全回卷；`io.toBpu.redirect` 发出 `{cfiPc = getCfiPcFromOffset(pc, ftqOffset), target, taken, attribute, meta := RegNext(metaQueueRedirect[newFtqIdx 前一拍读出])}`（`Ftq.scala:379-385`）——meta 是 **newFtqIdx 项**的，即恢复到「重定向目标块预测时」的推测态。
4. `io.toIfu.redirect`（仅后端 redirect）冲 IFU；`io.toICache.redirectFlush` 全冲 ICache；ResolveQueue 标记 `ftqIdx > redirectPtr` 的表项 flushed（延迟 3 拍传播，`ResolveQueue.scala:38-45`）。
5. BPU：`s3_flush` → s0_startPc := redirect.target；PHR/CommonHR/RAS 按 meta 恢复。
6. 训练：该分支（及其之前未解析的同项分支）经 ResolveQueue → `trainCache`（一拍缓冲 + 重定向即时作废，`Ftq.scala:397-445`）→ `io.toBpu.train`；**第一条 mispredict 之后的分支已被 `trainFirstMispredictMask` 截掉**；各预测器按 §6–§8 规则更新/安装。

**IFU redirect 的差异**（`IfuRedirectReceiver.scala:19-59`）：`wbRedirect` 转成 level=flushAfter 的 redirect；`redirect.target` 在 `attribute.isReturn` 时取 `specTopAddr`（= metaQueueRedirect[ftqIdx].ras.topRetAddr，RAS 栈顶）而不是 IFU 算的 target——保证 RAS 恢复后目标一致；`resolve` 仅在 `canTrain` 时产生（attribute isDirect/isReturn，或 invalidTaken/notCfiTaken）。

### 10.4 BPU 内部 override 的恢复细节

- s2_override 拍：s1_flush 冲掉 s1 在途预测（其 ftqIdx 更年轻）；FTQ 把 entryQueue[s2FtqPtr] 改写为 s2 预测、bpuPtr 回卷到 s2FtqPtr+1；`flushFromBpu.stage2` 发给 ICache/IFU。**不变式保证无遗漏**：任何时刻 `pfPtr < bpuPtr`（预取口在 bpuPtr 前），故 ICache 在途块的 ftqIdx 必 ≤ 被覆盖块 ftqIdx；`shouldFlushBy` 冲「ftqIdx ≥ 被覆盖项」的在途块，交集恰为被覆盖块自身的在途副本（WayLookup 注释：bp3 冲刷只需回退 0 或 1 项，`ICacheWayLookup.scala:70-77`）。
- s1 预测器重放：ABTB 用 `bpuS2Override/bpuS3Override` + `overrideStartPc` 重算 hitMask 重装 s2_state（s3 用 s2_fire 锁存的 `bpuS3ReplayState`）；UTage 用 `overridePathHist`（s3_override 时取 `phr.io.s3_foldedPhr`）重放 a2 tagHit；uRAS 直接消费 s2/s3 override 数据。
- PHR/CommonHR：s2/s3 override 的块级 taken 更新经 pending 机制下一拍生效，高级 override 取消低级 pending（§9.1）。

### 10.5 历史恢复的两个坑（源码注释明示）

- PHR 恢复之所以只存 13 位低位：错误路径只会污染年轻位，但 BPU 领跑时 `phrPtr` 已推进，故高位用「当前物理 PHR + 快照指针」重构（§9.3）。FTQ 满时 PHR 可能溢出，宽度里预留 `Shamt×FtqSize+4` 位保护（`FrontendParameters.scala:52-54` "magic, don't touch"）。
- RAS 恢复条件 `redirect.valid && (isBefore(redirectTOSW, stackTOSW) || !stackNearOverflow)`：仅当快照确实更老（或栈未近溢出）才恢复，防止环队列 wrap 后用错快照（`Ras.scala:92-103`）。

---

## 11. 专题：BTB 安装与训练路径

> **概览**：「BTB 怎么装」没有单一答案——每个组件有自己的安装时机与准入条件。①resolve train（FTQ，分支解析时）：MBTB 只在 **mispredict 未命中**（或 OtherIndirect/属性变化）时分配新条目，这是正确路径上最可靠的安装点；Tage/ITTAGE 在 mispredict 时向更长历史表分配；uBTB 在 taken-miss 时分配。②fastTrain（s3 预测，预测后 2 拍）：ABTB/UTage 用**尚未验证的 s3 预测**抢先训练自己——s3 预测的 taken 分支若 ABTB 未命中就立即安装，让下次 s1 就能预测到，代价是可能装错（后续 resolve 会纠正）；③commit train（FTQ，提交时）：只有 RAS 用它做 commitStack 同步；④IFU 预译码兜底：PredChecker 发现的 direct 分支（jal 未被预测 taken 等）经 IFU resolve 进入 ResolveQueue 走 resolve train 安装。**一句话总结：安装策略 = 「mispredict 驱动的保守安装（MBTB/Tage/ITTAGE）+ s3 预测驱动的激进安装（ABTB/UTage）+ 提交驱动的 RAS 同步 + 预译码兜底」，全部经 WriteBuffer 缓冲写 SRAM，bank 冲突时训练反压。**

### 11.1 三条训练源

| 训练源 | 携带内容 | 消费者 | 时点 |
| --- | --- | --- | --- |
| `io.fromFtq.train`（resolve train） | `BpuTrain{startPcVec×4, branches×8（已按 first-mispredict 截断）, meta（各预测器 meta）}` | 全部预测器 | 分支解析后经 ResolveQueue 按序发出 |
| `fastTrain`（BPU 内部） | `s3_startPc + s3_prediction + s3_abtbMeta/utageMeta` | 仅 ABTB、UTage | s3 有效即发（预测后 2 拍，未验证） |
| `io.fromFtq.commit`（commit train） | `BpuCommit{meta.ras, attribute.rasAction}` | 仅 RAS | CommitQueue 出队（提交序） |

resolve train 的**准入过滤**（`ResolveQueue.scala:86-92`）：后端 resolve 中 `isDirect ∧ ¬mispredict` 与 `isReturn` 不入队——直接分支只有 mispredict 才值得训练，return 归 commit train 管。IFU resolve（预译码发现）不受此限，按 `canTrain = isDirect ∨ isReturn ∨ invalidTaken ∨ notCfiTaken` 放行（`Ifu.scala:742-743`）。

### 11.2 各组件安装/更新条件汇总

| 组件 | 分配（安装）新项 | 更新已有项 | 替换策略 |
| --- | --- | --- | --- |
| MBTB | mispredict ∧ ¬hit；或 hit ∧ (needIttage ∨ 属性变化) | mispredict 时计数器按实际方向；非 mispredict 直接分支不训练 | LRU（replacer 预读 victim） |
| ABTB | fastTrain ∧ taken ∧ ¬hit（**激进**） | fastTrain：taken 同位置 inc / 其余 dec；间接目标纠错 | PLRU（分配/训练 touch 分离） |
| UTage(MicroTage) | fastTrain ∧ ABTB hit ∧ 条件分支误预测 ∧ UTage miss | 命中时按 pred/actual 更新 takenCtr 与 useful | tick 老化 + useful 过滤 |
| uBTB | resolve mispredict ∨ fastTrain，taken ∧ ¬hit | useful 增减，饱和负重初始化 | plru |
| Tage | mispredict ∧ 最终预测错 ∧ provider 不在最高表；分配表=更长历史表，路优先级 空项>弱ctr∧useful饱和负>useful饱和负，LFSR 随机 | provider/alt ctr 饱和更新；USE_ALT_ON_NA | useful 全清（分配失败 255 次触发） |
| ITTAGE | mispredict ∧ ¬(provider 对但无信心)；分配表在**预测时**记录（未命中∧useful=0∧历史更长） | provider ctr 按目标对错；alt 惩罚；targetOffset 仅 alloc 或原 ctr 为 null 时写 | useful 全清（2^8 tick） |
| RAS | 无表项概念 | spec/commit 双栈 push/pop + 同址合并 | 溢出门控（近满停止 push） |

### 11.3 训练反压与冲突

- `io.fromFtq.train.ready = ∧predictors.trainReady`（`Bpu.scala:198`）。Tage/SC 的训练读与 s0 预测读同 SRAM bank 冲突时拉低各自 trainReady（`Tage.scala:238-239`，`Sc.scala:396-397`）；FTQ 侧 `bpTrainStallCnt ≥ 8` 时停止 BPU 领跑（§3.6）。
- WriteBuffer 满不反压（覆盖最旧 dirty），因此训练流水（t0–t3 / t0–t2）永不阻塞，代价是极端情况下丢写——计数器类更新以「最新为准」设计（重算而非增量依赖旧值）。
- `trainCache`：ResolveQueue 出队到 BPU 训练口之间有一拍缓冲；后端 redirect 且缓冲项 ftqIdx 更年轻时立即作废（`flushTrainCache`，`Ftq.scala:402-403`），并对 ResolveQueue 当拍出队项做一拍延迟的二次过滤（`Ftq.scala:419-420` 注释解释时序原因）。

### 11.4 一条新分支从出现到可预测的全过程（示例：直接分支 jal）

1. 首次执行：BPU 各级 miss → fall-through 取指；IFU 预译码发现 jal 未被预测 taken（`jalFault`）→ PredChecker 重定向到 `pc+jalOffset`，`canTrain=true`。
2. FTQ receiveIfuRedirect：冲刷 + resolve（`mispredict=true, attribute=Direct`）→ ResolveQueue 入队（IFU resolve 不过滤 direct）→ resolve train。
3. MBTB t0：`t1_entryNeedWrite = mispredict ∧ ¬hit` → LRU victim 安装 `{tag, position, Direct, targetLower+Carry}`，计数器 WeakPositive；Tage/ITTAGE 若受影响也按各自规则训练。
4. 下次取指：ABTB 若已由 fastTrain 安装则 s1 命中；否则 s2 由 MBTB 命中并 s2_override 修正。
5. 后续解析正确后计数器逐步饱和，分支稳定。

---

## 12. IFU 与预译码检查

> **概览**：IFU 要防的问题是「预测器不认识指令」。①它把 ICache 数据划出指令边界（RVC 混合流，含跨 64 B 窗口的半条 RVI 合并）、按 IBuffer 写 bank 对齐、生成每条指令 PC，然后逐条预译码出 `BranchAttribute` 与跳转偏移；②`PredChecker` 两级检查：stage1 算 `fixedInstrValid`（第一条 fault 之前的指令照常入 IBuffer），stage2 产生 `checkerRedirect` 重定向到正确目标；③write-back 级把检查结果发回 FTQ（可训练的部分进 resolve 流），并维护 `prevEndIsHalfRvi/prevIBufEnqPtr` 两条跨块状态；④MMIO/NC 指令走单指令 uncache 通路，取回后同样发 flushWb 但 `canTrain=false`。**一句话总结：IFU = 「边界划分 → 对齐 → 预译码 → 检查修正」四级，是 BTB 的最终兜底纠错者。**

### 12.1 流水级（`Ifu.scala`）

| 级 | 做什么 |
| --- | --- |
| s0 | 收 ICache 主流水 1–2 个块；`InstrBoundary` 划边界（前半块直接算、后半块按「前半块末条是否 16 位」两分支并行算后选择，`InstrBoundary.scala:33-60`）；维护 `s0_prevEndIsHalfRvi` |
| s1 | `compact` 把 ≤32 条压缩对齐到 36 宽（`IBufferEnqueueWidth = 32+4`）；按 `prevIBufEnqPtr[1:0]` 对齐 IBuffer bank；拼接半条 RVI（`s1_prevEndHalfRviInfo`）；生成指令 PC（`catPC`：低 `PcCutPoint+1=12` 位 + 高位 + 进位位）；合并 ICache 奇偶校验异常；逐条算 `BranchAttribute.decode` 与 `jalOffset/brOffset` |
| s2 | RVC 展开（`RvcExpander`，`fsIsOff` 时 passthrough）；PredChecker stage1 的 `fixedInstrValid` 作为 `enqEnable` 写 IBuffer；前端 trigger；MMIO/NC 走 `IfuUncacheUnit`（单指令、跨页重发） |
| wb（+1 拍） | PredChecker stage2 的 `checkerRedirect` → `checkFlushWb` → `io.toFtq.wbRedirect`；恢复 `prevEndIsHalfRvi/prevIBufEnqPtr`（`wbRedirect/uncacheRedirect` 内部信号用于 IFU 自身状态回卷） |

异常入队（`Ifu.scala:575-609`）：`exceptionType` 只标在首条指令上（`exceptionMask` 定位）；RVC 非法、ICache 异常、跨页半 RVI 的 `exceptionCrossPage` 等情形都并入 `FetchToIBuffer.exceptionType`。每条指令携带 `ftqPtr`（blockSel 或跨块指令归属第二块）、`isLastInFtqEntry`、`instrEndOffset.predTaken/offset`、`foldpc`（MemPred 哈希）——后端解析分支时据此算 `ftqOffset`。

### 12.2 PredChecker（`PredChecker.scala`）

五类 fault（逐条并行检测）：

| fault | 条件 | 重定向目标 |
| --- | --- | --- |
| `jalFault` | isDirect ∧ ¬isPredTaken | `pc + jumpOffset`（jal 目标） |
| `jalrFault` | isIndirect ∧ ¬hasPop ∧ ¬isPredTaken | `pc + jumpOffset`（间接目标，BTB 若命中给出） |
| `retFault` | hasPop ∧ ¬isPredTaken | `pc + jumpOffset`（实际由 RAS 恢复路径修正，FTQ 侧换 specTopAddr） |
| `notCfiTaken` | ¬isCFI ∧ isPredTaken | `pc + 2/4`（顺序） |
| `invalidTaken` | 预测的 taken 落在半条 RVI 中间（`invalidTaken` 标记） | `pc + 2`（顺序，视为指令结束在半条处） |

处理规则：**remask fault**（含 invalidTaken/notCfiTaken）可与其他 fault 并存，其余互斥；`fixedRange` 保留第一条 fault 及其之前的指令照常入 IBuffer（stage1），stage2 只取 `ParallelPriorityEncoder` 的第一条 fault 做重定向；`fixedTaken` 给 IBuffer 修正 isPredTaken。重定向的 `attribute` 在 invalidTaken 时清为 None。

### 12.3 IFU redirect 的训练语义

`canTrain = attribute.isDirect ∨ isReturn ∨ invalidTaken ∨ notCfiTaken`（`Ifu.scala:742-743`）：jal/jalr/ret 未被 taken、非 CFI 被 taken、taken 落在半条 RVI——这些都能给 BPU 提供确定的新信息（direct 的目标、「这里根本没有分支」等）；而间接目标错误（jalrFault 目标不正确）**不能**训练（BPU 无法从预译码得知正确目标），故 `jalrFault` 本身不在 canTrain 列表（isIndirect 且非 return 时 canTrain=false，训练被抑制，只重定向）。

### 12.4 uncache 取指路径（简述）

`s1_useUncacheFetch`（ICache 元数据 `isUncache ∧ 无异常`）时走 `IfuUncacheUnit`：单指令、可跨页重发（`needResend`）；取回后 `uncacheFlushWb` 发 FTQ（`canTrain=false`，attribute 由 `BranchAttribute.decode` 现算但不训练）；IBuffer 只入队这一条指令（`Ifu.scala:672-715`）。

---

## 13. 关键参数总表（DefaultConfig）

### 13.1 块与位置

| 参数 | 值 | 出处 |
| --- | --- | --- |
| FetchBlockSize / FetchBlockAlignSize | 64 B / 32 B | FrontendParameters.scala:28, bpu/Parameters.scala:62 |
| FetchBlockInstNum / CfiPositionWidth | 32 / 5 | FrontendParameters.scala:80-85 |
| NumBtbAlignBanks / NumBtbResultEntries / NumAheadBtbPredictionEntries | 2 / 8 / 4 | bpu/Parameters.scala:71-74 |
| ResolveEntryBranchNumber / PrefetchDepth | 8 / 32 | FrontendParameters.scala:30-31 |
| IBufferEnqueueWidth（IFU 出口宽） | 36 = 32+4 | FrontendParameters.scala:91 |
| DecodeWidth / FtqSize | 8 / 64 | xiangshan/Parameters.scala:81；FtqParameters.scala:23 |
| VAddrBits / GuardedVAddrBits / PcCutPoint | 50 / 51 / 11 | xiangshan/Parameters.scala:60,708；ifu/Parameters.scala |

### 13.2 BPU 组件

| 组件 | 容量/组织 | tag | 目标 | 计数器 | 替换 | 写缓冲 |
| --- | --- | --- | --- | --- | --- | --- |
| ABTB | 1024 = 4 bank×64 set×4 way | 24 | 22 | 2 b（寄存器） | PLRU | WriteBuffer 4 |
| MicroTage | 2 表 × 512 set × 1 way × 4 bank；HL 5/9 | 8 | —（无目标） | 3 b + useful 2 b | tick 老化 | BypassShadowBuffer 8 |
| uBTB | 32 项全相联（寄存器） | 22 | 22 | useful 2 b | plru | — |
| MBTB | 8192 = 2×4×256 set×4 way | 16 | 20+Carry | 2 b | LRU | WriteBuffer 4×4 way |
| Tage | 8 表 × 512 组 × 4 bank × 2 way；HL 4…397 | 13 | — | taken 3 b + useful 2 b | useful 全清 | WriteBuffer 4 |
| ITTAGE | 5 表 (256/256/512/512/512) × 2 bank；HL 4…32 | 9 | 20 + region 16 项 | conf 2 b + useful 1 b | useful 全清 | WriteBuffer 4/bank |
| SC | 8 表 × 128 组 × 2 bank × 8 路（bias 32 路）；HL 见 §7.2 | — | — | 6 b 有符号 | — | WriteBuffer 4 |
| RAS | commit 16 + spec 32 + sctr 3 b | — | — | — | 溢出门控 | — |
| PHR | 532 位 + ptr；折叠 47 项；Shamt=2 | — | — | — | — | — |
| CommonHR | ghr 16 + bw 8 + imli 8 + HistQueue 8 | — | — | — | — | — |

### 13.3 训练时延速查

| 组件 | 训练输入 → SRAM 写请求 | 通道 |
| --- | --- | --- |
| MBTB | 2 拍（t0→t1 写，条目写再 RegNext 1 拍入 WriteBuffer） | resolve train |
| ABTB | 2 拍（t0→t2） | fastTrain |
| UTage | 2 拍（t0→t1） | fastTrain |
| Tage | 3 拍（t0→t3） | resolve train |
| SC | 2 拍（t0→t2） | resolve train |
| ITTAGE | 2 拍 | resolve train |
| RAS | spec：s3 当拍；commit：CommitQueue 出队当拍 | fastTrain 无；resolve/commit train |

---

## 附录 A：源码索引

| 本文节 | 源码文件（`src/main/scala/xiangshan/frontend/`） | 备注 |
| --- | --- | --- |
| §2–§4 | `bpu/Bpu.scala`（857 行）、`bpu/Bundles.scala`（417） | 组装逻辑全在 Bpu.scala，无独立 Composer |
| §5 | `bpu/CompareMatrix.scala`、`bpu/FallThroughPredictor.scala`、`bpu/Helpers.scala`、`PrunedAddr.scala` | |
| §6.1 | `bpu/abtb/AheadBtb.scala`（405）、`abtb/AheadBtbBank.scala`、`abtb/AheadBtbReplacer.scala`、`abtb/*` | |
| §6.2 | `bpu/utage/MicroTage.scala`（450）、`utage/MicroTageTable.scala`、`utage/BypassShadowBuffer.scala`（281） | |
| §6.3 | `bpu/ubtb/MicroBtb.scala`（221） | |
| §6.4 | `bpu/mbtb/MainBtb.scala`、`mbtb/MainBtbAlignBank.scala`（321）、`mbtb/MainBtbInternalBank.scala`（213）、`mbtb/MainBtbReplacer.scala` | |
| §6.5 | `bpu/WriteBuffer.scala`（290） | |
| §7.1 | `bpu/tage/Tage.scala`（837）、`tage/TageTable.scala`、`tage/*` | |
| §7.2 | `bpu/sc/Sc.scala`（903）、`sc/ScTable.scala`、`sc/*`；`bpu/SaturateCounter.scala`、`bpu/SignedSaturateCounter.scala` | |
| §8.1 | `bpu/ittage/Ittage.scala`（510）、`ittage/IttageTable.scala`（317）、`ittage/RegionWays.scala` | |
| §8.2 | `bpu/ras/Ras.scala`、`ras/RasStack.scala`（428）、`ras/MicroRas.scala`（255） | |
| §9 | `bpu/history/phr/Phr.scala`（416）、`phr/Helpers.scala`、`bpu/history/commonhr/CommonHR.scala`（435） | |
| §3、§10 | `ftq/Ftq.scala`（774）、`ftq/ResolveQueue.scala`（190）、`ftq/CommitQueue.scala`、`ftq/BackendRedirectReceiver.scala`、`ftq/IfuRedirectReceiver.scala`、`ftq/Bundles.scala` | EntryQueue/CfiQueue/MetaQueue/SpeculationQueue 为死代码 |
| §12 | `ifu/Ifu.scala`（820）、`ifu/PredChecker.scala`（207）、`ifu/InstrBoundary.scala`、`ifu/Helpers.scala`、`ifu/RvcExpander.scala`、`ifu/IfuUncacheUnit.scala` | |
| 顶层 | `Frontend.scala`（424）、`Bundles.scala`（471） | |

## 附录 B：死代码与遗留标注（供阅读源码时甄别）

- `ftq/EntryQueue.scala`、`ftq/CfiQueue.scala`、`ftq/MetaQueue.scala`、`ftq/SpeculationQueue.scala`：未被实例化（§3.1）。
- `mbtb.io.s3_takenMask`：顶层接线（`Bpu.scala:445`）但 MainBtb 内部从未读取；replacer touch 实际用 `t1_actualTakenMask`。
- ITTAGE `useAltOnNa` 寄存器声明后未使用（`Ittage.scala:76`）；`s1_isIndirect = true.B`（功耗门控注释掉了，`Ittage.scala:82-85`）。
- `Bpu.scala:550-560` `s1_ubtbPredWithURas / s1_abtbPredWithURas`：赋值后无下游（uRAS 替换已在 283-324 完成）。
- `Sc.scala:293,300` `s2_thresholds/thres`：死代码（旧固定阈值设计残留）；`Sc.scala:121-143` 各 idx 仅 debug meta。
- UTage `BaseTableSize`（自注 currently unused）、`highTickCounter` 及表 2/3 的 usefulReset 连线在 2 表配置下悬空；`MicroTageTablePred.posHit` 恒 false。
- `EnableTwoTaken`（phr/Parameters.scala:22）定义后无引用；`Phr` commit 校验带 TODO（`Phr.scala:348-356`）。
- `ifu/F3PreDecode.scala` 文件头自注 "this seems not used"；`ifu/PreDecode.scala` 的 `PreDecode` 模块同样未被 Ifu.scala 实例化（预译码内联在 s1）。
- `RasBypass` bundle 全仓库无使用；RasStack 的 bos 断言被注释（"Currently this assertion fails"）。
- ABTB `EnableTargetFix=false` → `targetCarry=None`，MBTB 为 true。

## 附录 C：修订记录

| 版本 | 日期 | 内容 |
| --- | --- | --- |
| 1.0 | 2026-10-05 | 初版。以源码为准全量提取：FTQ 指针组与三份 meta（§3）、BPU 四级合成与 override（§4）、块内多分支并行预测（§5）、BTB 家族（§6）、Tage/SC（§7）、ITTAGE/RAS（§8）、PHR/CommonHR（§9）；专题章：误预测处理与状态恢复（§10）、BTB 安装与训练路径（§11）、IFU/PredChecker（§12）；附录 A/B/C。所有参数取 DefaultConfig 实际值并核对源码行号。 |
