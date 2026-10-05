# 香山昆明湖 V3 发射队列（Issue Queue）功能规格说明

> **文档性质**：本文是**功能规格**（functional spec），描述发射队列的职责、状态、流程与对外接口，不展开电路实现细节。  
> **基线**：昆明湖 V3 源码树（本仓库），参数取 `DefaultConfig` 实际生效值（`EnableBackendV2Config = false`，见 §2.4）。  
> **姊妹篇**：访存侧详见《香山昆明湖 V3 访存队列（LSQ）功能规格说明》（`xiangshan-lsq-spec.md`）。本文 §6 专门展开 IQ 与 LSQ 的全部交互，并与 LSQ 规格的章节互引。  
> **术语约定**：「发射」指出队（dequeue）并进入执行流水；「og0 / og1 / og2」指发射后的寄存级（见 §3.2）；`IQ` 默认指整数调度器的 `IssueQueue` 实现，浮点 / 向量实现另有说明（§8）；模块名与信号名保留英文原名以便对照源码。文中所有行号基于本仓库当前源码。

---

## 1. 设计目标与范围

### 1.1 IQ 的作用

> **概览**：发射队列（也叫保留站，Reservation Station）位于重命名 / 分发之后、功能单元（FU）之前。它先把乱序发射可能用到的指令**存起来**，等所有源操作数就绪（被别人写回 / 旁路），再**按最老优先**把就绪指令送到 FU 执行。IQ 是乱序窗口的一半：ROB 管「按序退休」，IQ 管「按序等待、乱序发射」。IQ 本身不产生数据、不改变架构状态——它只做三件事：**保存 uop**、**跟踪每个源操作数是否就绪**、**挑最老的就绪 uop 发出去**；以及一件必须做对的事：当某个上游（尤其是一次推测发射的 Load）被证明「其实没成」时，把错误唤醒的所有后果**撤干净**。

IQ 必须同时满足：

1. **正确性**：唤醒（wakeup）与取消（cancel）必须精确配对。多唤醒只是性能问题，少唤醒或未撤回的错误唤醒是死锁 / 数据错误。
2. **性能**：最老优先（oldest-first）选择；就绪表项与唤醒当拍旁路（canIssueBypass）；Load 采用推测早期唤醒 + 事后撤销，把 load-to-use 延迟压到最短。
3. **可扩展**：IQ 的容量、入队端口数、出队端口数、表项类型均参数化（`IssueBlockParams`），同一 `IssueQueue` 模块例化出 13 种不同配置。

### 1.2 覆盖范围：三套发射器实现

昆明湖 V3 的后端按调度器类型拆成三块，**每块使用不同的 IQ 实现**——这是阅读源码时最容易被误导的一点：

| 调度器 | Region 封装 | IQ 实现 | 表项结构 | 唤醒模型 | 本文深度 |
| --- | --- | --- | --- | --- | --- |
| 整数 `IntScheduler` | `Region`（`backend/Region.scala`）+ `DataPath` + `BypassNetwork` + `ExeUnit` | **`IssueQueue`**（`backend/issue/`，本文主体） | `EnqEntry` + `OthersEntry`（simp/comp），共享唤醒/选择逻辑 | IQ-to-IQ 唤醒（`MultiWakeupQueue`）+ WB 唤醒 + Load 早期唤醒 | 全文详述 |
| 浮点 `FpScheduler` | `FltRegionModule`（`backend/float/`） | **`FltIssueQueue`**（`backend/float/FltIssueQueue.scala`） | `enqEntries` + `fastEntries` 纯寄存器堆 | 仅 WB 唤醒（带延迟标注）+ I2F/F2I | §8.2 简述 |
| 向量 `VecScheduler` | `VecRegionModule`（`backend/vector/`） | **`VecIssueQueue`**（`backend/vector/VecIssueQueue.scala`） | `enqEntries` + `fastEntries` 纯寄存器堆 | 仅 WB 唤醒（带延迟标注）+ `vldS3WakeUp` | §8.3 简述 |

三套实现共享同一套参数来源（`SchdBlockParams` / `IssueBlockParams` → fp/vec 侧经 `IssueParam` 转换，`vector/RegionParam.scala:126`），但 `IssueQueue`（整数）承担了**全部**与 LSQ 的直接交互——LDU / STA / STD 三类访存 IQ 都在整数调度器中（§6）。

### 1.3 顶层位置

```
CtrlBlock (rename → dispatch)
   │ toIssueBlock.{intUops, fpUops, vfUops}          (Dispatch → 各 Region, 1:1)
   ▼
Backend (LazyModule, Backend.scala)
├── intRegion  = Region(intSchdParams)              ← 本文主体：13 个 IssueQueue
│   ├── IssueQueue × 13  (enq ← dispatch; deq → DataPath)
│   ├── DataPath            (og0/og1 寄存级、RF 读地址、WB 旁路源)
│   ├── BypassNetwork       (FU 前最后一级数据选择、ImmExtractor)
│   ├── ExeBlock (ExeUnit)  (ALU/BJU/LDU(控制面)/STA/STD/Mul/Div/Csr...)
│   └── WbDataPath          (写回仲裁 → 寄存器堆)
├── fpRegion   = FltRegionModule                     ← 4 个 FltIssueQueue + FltIssuePipe
├── vecRegion  = VecRegionModule                     ← 6 个 VecIssueQueue + IssuePipe + Og2ForVector
└── MemBlock   (LSQ、LoadUnit/StoreUnit 流水线)      ← intRegion 的 toMemExu 送来访存 uop
```

- 整数 Region 的 `io.toMemExu` 把 LDU / STA / STD 的 uop 送入 `MemBlock`（`Region.scala:527-545`，`Backend.scala:572`）。
- 浮点 / 向量 Region 不直接与 MemBlock 交互；向量 Load 的唤醒经 `MemBlock → Backend → vecRegion.in.fromMem.vldS3WakeUp` 进入向量 IQ（§6.5）。

---

## 2. 关键结构参数（DefaultConfig）

### 2.1 整数调度器：13 个 IQ（`Parameters.scala:341-452`）

容量分布三种：18（= 2 enq + 10 comp + 6 simp）、20（= 2 + 12 + 6）、16（= 2 + 12 + 2）。所有 IQ 均 `numEnq = 2`。

| # | IQ（`getIQName`） | EXU（出队端口） | FU | 容量 | comp/simp | deq | 写回端口 | 反馈端口 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | `IssueQueueAluCsrFenceLinkBrhNjmp` | ALU0 + BJU0 | alu, csr, fence, link / brh, njmp | 18 | 10/6 | 2 | IntWB(0,0) | og0, og1 |
| 1 | `IssueQueueAluDivBrhNjmp` | ALU1 + BJU1 | alu, div / brh, njmp | 18 | 10/6 | 2 | IntWB(1,0) | og0, og1 |
| 2 | `IssueQueueAluI2fBrhNjmp` | ALU2 + BJU2 | alu, i2f / brh, njmp | 18 | 10/6 | 2 | IntWB(2,0) + **FpWB(0,1)** | og0, og1 |
| 3 | `IssueQueueAluBkuVset` | ALU3 | alu, bku, vset | 20 | 12/6 | 1 | IntWB(3,0) + **VlWB(0,0)** | og0, og1 |
| 4 | `IssueQueueAluMul` | ALU4 | alu, mul | 20 | 12/6 | 1 | IntWB(4,0) | og0, og1 |
| 5 | `IssueQueueAluMul` | ALU5 | alu, mul | 20 | 12/6 | 1 | IntWB(5,0) | og0, og1 |
| 6 | `IssueQueueLdu` | LDU0 | ldu | 20 | 12/6 | 1 | IntWB(6,0) + FpWB(4,0) + VfWB(0,0) + V0WB(4,0) | og0, og1, **sn** |
| 7 | `IssueQueueLdu` | LDU1 | ldu | 20 | 12/6 | 1 | IntWB(7,0) + FpWB(5,0) + VfWB(1,0) + V0WB(5,0) | og0, og1, **sn** |
| 8 | `IssueQueueLdu` | LDU2 | ldu | 20 | 12/6 | 1 | IntWB(8,0) + FpWB(6,0) + VfWB(2,0) + V0WB(6,0) | og0, og1, **sn** |
| 9 | `IssueQueueStaMou` | STA0 | sta, mou | 16 | 12/2 | 1 | FakeIntWB（无真实写回） | og0, og1, **s0, fakeS1, s2** |
| 10 | `IssueQueueStaMou` | STA1 | sta, mou | 16 | 12/2 | 1 | FakeIntWB | 同上 |
| 11 | `IssueQueueStdMoud` | STD0 | std, moud | 16 | 12/2 | 1 | 无 | og0, og1, **s0, s1** |
| 12 | `IssueQueueStdMoud` | STD1 | std, moud | 16 | 12/2 | 1 | 无 | 同上 |

要点：

- 双出队 IQ（#0-2）两个端口的 FU 集完全不相交（`deqFuDiff`），各自独立做最老优先选择；本配置**没有** `deqFuSame` 的 IQ（`DeqPolicy` 例化路径不被触发）。
- LDU IQ 的 FU 是 `LduCfg`：IQ 只负责把 uop 送进 LoadUnit 流水线，地址计算、TLB、DCache 访问都在 MemBlock 侧（LSQ 规格 §5）。三个 LDU IQ 还读 v0/vl（掩码 / vl 依赖）。
- STA IQ 的 `FakeIntWB` 表示它不写任何寄存器堆，但占一个「写回端口」槽位用于响应/唤醒通路对齐。STA0/1 也读 v0/vl（`vlRD(7/8,0)`、`v0RD(7/8,0)`，供 MOU 向量原子操作）。
- STD IQ 只有一个源（Store 数据），且可能来自浮点寄存器堆（`FpRD(12/13,0)`），因此 STD IQ 同时 `readIntRf` 与 `readFpRf`。

### 2.2 浮点 / 向量调度器：10 个 IQ

浮点（`Parameters.scala:454-481`，经 `IssueParam` 转换后 `numFastEntry = numComp = 18`、`numSlowEntry = 0`）：

| IQ | EXU | FU | 容量 | 写回端口 |
| --- | --- | --- | --- | --- |
| FEX0 | FEX0 | falu, fmul, fcvt, fcmp | 20 | FpWB(0,0) + IntWB(3,1)（F2I） |
| FEX1 | FEX1 | falu, fmul, fdiv | 20 | FpWB(1,0) |
| FEX2 | FEX2 | falu, fmul, fdiv | 20 | FpWB(2,0) |
| FEX3 | FEX3 | falu, fmul | 20 | FpWB(3,0) |

向量（`Parameters.scala:483-551`，`numFastEntry = 14`、`numSlowEntry = 0`）：

| IQ | EXU | FU | 容量 | 写回端口 |
| --- | --- | --- | --- | --- |
| VFEX0 | VFEX0 | vialu, vimac, vmove, vfcvt, vfmac | 16 | VfWB(3,0) + IntWB(4,1) + FpWB(6,0) + V0WB(0,0) |
| VFEX1 | VFEX1 | vialu, vidiv, vfmac, vfdiv | 16 | VfWB(4,0) |
| VFEX2 | VFEX2 | vialu | 16 | VfWB(5,0) |
| VFEX3 | VFEX3 | vialu | 16 | VfWB(6,0) + V0WB(3,0) |
| VSTD0/1 | VSTD0/1 | vstd | 16 | 无（数据写 SQ） |

注意：向量算术 FU 的写回经 og2 寄存级（`needOg2 = isVecArith || isVecMem`，`FuConfig.scala:216`），因此其 `fuLatencyMap` 比标称延迟 +1（`ExeUnitParams.scala:214-217`）。

### 2.3 公共位宽与参数

| 项目 | 值 | 出处 / 说明 |
| --- | --- | --- |
| 每 IQ 入队端口 `numEnq` | 2 | `IssueQueue.scala:82` 强制 `numEnq <= 2` |
| 每 IQ 出队端口 `numDeq` | ≤ 2 | `IssueQueue.scala:81`；`numDeq = numDeqOutside + EXU 数`（`IssueBlockParams.scala:165`） |
| `LoadDependencyWidth` | **2 bit / 每条 Load 流水线** | `Parameters.scala:179`；每源 `Vec(LoadPipelineWidth=3, UInt(2.W))` |
| 寄存器堆 | int 224 项 × 4 bank；fp 256；vf 128；v0 22；vl 32 | `Parameters.scala:121-149` |
| EXU 总数 | 26（整数 16 + 浮点 4 + 向量 6） | EXU 编号按 IQ 展平顺序分配，ALU0=0 … VSTD1=25 |
| EXU 总线 `ExuVec()` | 26 bit one-hot | og0Cancel / og1Cancel 按目标 EXU 索引 |
| `issueTimerWidth` | 由反馈端口数决定（§3.3） | `IssueBlockParams.scala:250` |
| RegCache | 启用（`regCacheEn = true`，`BackendParams.scala:50`） | 见 §5.8 |
| 分发负载均衡 | `EnableDispatchIQBalanceOpt = true` | 影响 `validCntDeqVec` 语义（§4.2） |

### 2.4 BackendV2Config 变体

`BackendV2Config`（`Configs.scala:497`）切换到 `BackendV2SchdParams`（`BackendParams.scala:683-823`）：整数侧 11 个 IQ（ALU0+BJU0 / ALU1+BJU1 / ALU2(I2f,VSet,I2v,Bku,Mul)+BJU2 / ALU3(Bku,Mul)，LDU0-2 / STA0-1 / STD0-1，容量 20 或 16）、浮点 3 个、向量 2 个，寄存器堆 224/192/128，取指 / 译码宽度 6，ROB 208 项。**本文其余部分均以 DefaultConfig 为准。**

---

## 3. 发射流水线与各级职责

### 3.1 概览：一条 uop 的发射五步

> **概览**：一条 uop 从分发进入 IQ 后经历五个阶段：①**入队**——占住 2 个专用入队表项之一（当拍即被唤醒、可被选中）；②**迁移**——空出入队表项，搬到主阵列（simp 或 comp 表项）；③**等待**——每个源操作数盯着总线上广播的「某物理寄存器被写好了」消息，凑齐后成为候选；④**选择**——年龄矩阵在所有候选里挑出最老的，每个出队端口一个；⑤**发射**——选中的表项把 uop 推进 DataPath 的 og0 寄存级（读寄存器堆地址在此拍算好），下一拍 og1 从寄存器堆 / 旁路网络取到真数据送进 FU。FU 收下后通过响应消息告诉 IQ「成了」（表项释放）或「没成」（表项回到等待状态重来）。Load 特殊：IQ 一旦把 load 送进 LoadUnit 就当它「成了」，但 load 可能失败，所以 IQ 同时广播一个「倒计时炸弹」（loadDependency），失败时全后端一起拆弹（§5.4）。

| 步骤 | 所在级 | 模块 | 关键动作 |
| --- | --- | --- | --- |
| ① 入队 | s0（分发拍） | `EnqEntry` | `io.enq` 握手；源状态来自分发时 BusyTable 读（`SrcState.busy/rdy`）；`srcLoadDependency` 已含 2 拍偏移（`IssueQueue.scala:324`） |
| ② 迁移 trans | 入队后 1 拍 | `EnqPolicy` + `Entries` | 入队表项 → simp/comp 表项；all-or-none（§4.3） |
| ③ 等待 + 唤醒 | 驻留期 | `OthersEntry` | WB / IQ 唤醒置 `srcState.rdy`；ldCancel 回退 |
| ④ 选择 | 驻留期组合逻辑 | `AgeDetector` / `NewAgeDetector` | `canIssue = srcReady && !issued && !blocked`，再被 FuBusyTable 屏蔽（§4.6、§5.7） |
| ⑤ 发射 | og0 → og1 (→ og2) | `deqDelay` → `DataPath` → `BypassNetwork` → `ExeUnit` | og0 = RF 读地址级；og1 = FU 输入寄存级；向量算术再经 og2（§8.3） |

### 3.2 流水级归属（整数侧）

```
IQ 内部
  select（组合） → deqBeforeDly（线） → deqDelay = RegNext（= og0）
DataPath
  s0（= og0 同拍：读地址 / WB 仲裁） → s1_toExuData = Reg（= og1）
BypassNetwork
  数据选择（RF 读数据 / 各延迟旁路 / forward / imm / zero / regcache）→ toExus
Region
  普通整数 EXU：再 RegNext 一拍进 ExeBlock
  访存 EXU：toMem = RegNext（带 LoadUnit 忙保持寄存器）→ MemBlock（§6）
ExeUnit / MemBlock
  og1 拍进入 FU 执行；响应沿 og0/og1/s0/s1/s2/sn 各级回 IQ
向量（vecRegion）
  IssuePipe：is0/is1 响应；算术 FU 经 Og2ForVector 额外寄存级（og2）
```

- `deqDelay` 即整数调度器术语中的 **og0**：`IssueQueue.scala:889-922`，`deq.ready` 恒真（例外见 §7.3），内容保持寄存（`when(validVec.orR)`），使 IQ 出口成为流水线主锁存点。
- **og1** 是 FU 输入级：`DataPath.scala:515-520`（`s1_toExuValid/s1_toExuData`）。
- **og0 不搬运数据**：只有控制载荷 + 读地址进 og1 寄存器，寄存器堆数据在 og1 拍读取（`DataPath.scala:522-548`）。

### 3.3 响应端口与 issueTimer 映射

IQ 的每个出队端口有一条按「发射后经过的级数」索引的响应链。表项发射后用 `issueTimer` 计数，当拍采样 `resps(issueTimer)(deqPortIdx)`（`Entries.scala:252-256`）。`allResps` 的拼接顺序固定（`Entries.scala:33-41`）：

| IQ 类型 | needOg2 | needS0 | needS1/fakeS1 | needS2 | needSn | `issueTimerMaxValue` | timer → 端口 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 普通 int IQ（ALU/BJU/Mul/Div…） | – | – | – | – | – | 1 | 0=og0，1=og1 |
| LDU IQ | – | – | – | – | ✓ | 2 | 0=og0，1=og1，2=sn |
| STA IQ | – | ✓ | fakeS1 | ✓ | – | 4 | 0=og0，1=og1，2=s0，3=fakeS1，4=s2 |
| STD IQ | – | ✓ | s1 | – | – | 3 | 0=og0，1=og1，2=s0，3=s1 |

各端口的驱动方与语义：

| 端口 | 驱动方 | `failed` | `finalSuccess` | 备注 |
| --- | --- | --- | --- | --- |
| og0Resp | DataPath s0（`DataPath.scala:652-659`） | `s0.valid && !s0.ready`（RF 读口 / WB 口仲裁失败） | 恒 false | 失败 → 表项 `issued` 复位重选 |
| og1Resp | DataPath s1（`DataPath.scala:661-690`） | `s1.valid && !toExuReady`（不定延迟端口另有在跑判定） | **普通整数 IQ：s1 收下即为 true（表项在 timer=1 释放）**；访存 / 向量 IQ 恒 false（成功判定后移） | `og1Cancel` 供 is0Lat 唤醒撤销 |
| og2Resp | `Og2ForVector`（仅向量） | s2 级未收 | s2 级收下 | 整数 IQ 无此端口 |
| s0Resp | `Region.scala:548-554`（`toMem` 握手） | `toMem.valid && !ready` | 对 STA/STD 恒 false（成功判定推迟到 s1/s2） | 入 MemBlock 流水线握手 |
| fakeS1Resp | 占位常量（`Entries.scala:32`） | – | – | 只为对齐 STA 的 timer 槽位 |
| s1Resp | STD 单元 `feedBackSlow`（`Region.scala:193-200`） | `valid && !hit` | `valid && hit` | Store 数据写入 SQ 的结果 |
| s2Resp | STA 单元 `feedBackSlow`（`Region.scala:176-183`，S1 反馈 RegNext） | `valid && !hit` | `valid && hit` | STA 地址级结果（TLB 等），失败 → 表项重发 |
| snResp | `Region.scala:556-562`（`toMem.fire`） | 恒 false | `toMem.fire`，携带 `lqIdx` | Load 专属：IQ 表项凭 `lqIdx` 匹配释出（§6.1） |

**释放判定**（`EntryBundles.scala:212-216`）：

```scala
finalSuccess = if (isLdAddrIQ) issueTimer == max && og1Payload.lqIdx == issueResp.lqIdx && resp.finalSuccess
               else             resp.finalSuccess
deqSuccess   = issued && finalSuccess && !srcLoadCancel
```

即：普通 IQ 看 finalSuccess；Load IQ 额外要求反馈的 `lqIdx` 与表项一致（因为 3 条 Load 流水线共用响应链，防止错位配对）。

### 3.4 Flush 与重定向

- 来源：CtrlBlock 的 `s1_s3_redirect`（分支误预测 / 异常 / fence 等）经 `Region.flushCopyRegVec`（每 IQ 一个独立寄存器，`Region.scala:155-157`）进入 `io.flush`。
- 作用点：
  1. **入队屏蔽**：发射当拍 `s0_enqNotFlush = !io.flush.valid`（`IssueQueue.scala:208`），flush 拍不收新 uop。
  2. **表项清除**：`common.flushed := robIdx.needFlush(flush)`（`EntryBundles.scala:211`），`clear = flushed || deqSuccess || transSel`，flushed 的表项当拍释放（优先于 trans，`Entries.scala:558-563`）。
  3. **唤醒队列清除**：`MultiWakeupQueue` 的每级 pipe 用同一 flush 判定（`robIdx.needFlush` + `LoadShouldCancel` + og0/og1 失败，`IssueQueue.scala:124-133`）。
- `ldCancel` 是另一类「局部 flush」，只撤与某条 Load 相关的唤醒，见 §5.4。

---

## 4. 表项组织与生命周期（整数 IssueQueue）

### 4.1 三类表项

| | `EnqEntry` × numEnq(=2) | `OthersEntry`(simp) | `OthersEntry`(comp) |
| --- | --- | --- | --- |
| 位置 | 阵列头部 | 阵列中部（仅 18/20 容量 IQ 有） | 阵列尾部 |
| 数量（18/20/16 容量） | 2 / 2 / 2 | 6 / 6 / 2 | 10 / 12 / 12 |
| 唤醒时机 | 当拍 + 1 拍延迟（`enqDelayIn1`）+ 2 拍延迟（`enqDelayIn2`）三份（`Entries.scala:116-133`） | 当拍 | 当拍 |
| `canIssueBypass`（唤醒当拍即可发射） | 否（走延迟路径） | 否 | **是**（`CommonOutConnect`，`EntryBundles.scala:474`） |
| 唤醒数据来源覆盖 | 延迟路径只标 `DataSource.bypass` | – | 当拍旁路可标 `forward`（§5.5） |
| 职责 | 抵消分发→IQ 的流水延迟 | 低成本等待 | 全功能 |

设计动机：uop 在分发拍就可能被唤醒（例如紧邻的 ALU 结果），若只在主阵列里唤醒就会错过。`EnqEntry` 用 1/2 拍延迟的唤醒副本兜住这个窗口；comp 表项再加「唤醒当拍即可发射」的旁路把消费延迟压到最短。

### 4.2 入队与 enq.ready

- 入队握手：`io.enq`（2 个 `DecoupledIO[RegionInUop]`）→ `EnqEntry.io.commonIn.enq`。分发侧 `uopSelIQ` 按 FuType 路由（单目标 FU 固定路由；{Alu}/{Mul}/{Brh,NJmp}/{Ldu}/{Sta,Mou} 五组多目标 FU 分别在各自的 IQ 集合间做负载均衡，含 `EnableDispatchIQBalanceOpt`，详见重命名分发规格 §6），保证**同一 IQ 内按程序序入队**（Dispatch.scala:853 注释）。
- `enq.ready` 的实现是**提前一拍**的：`GatedValidRegNext((!othersCanotIn || !enqHasValidRegNext) && !enqHasIssuedRegNext)`（`IssueQueue.scala:1039-1057`）。语义：主阵列（others 部分）**必须至少留出 numEnq 个空位**且入队表项下拍没有在发射，才允许分发推进。因此「IQ 满」从不表现为挤占主阵列，而是表现为 ready 拉低、uop 停留在 Dispatch。
- 占位判断（`othersCanotIn`）：others 全满、或只剩 1 个空位（`othersLeftOne`）；有 simp 表项时以 simp 段为准（`IssueQueue.scala:1043-1055`）。
- 占用数反馈：`io.validCntDeqVec`（每个出队端口一个）= 「该端口 FU 类型可接受的表项数」−「已发射数（截断到 3）」−「即将完成数」（均衡模式，`finalResp` = og1 即最终响应的端口上 `deqBeforeDly.valid`）；非均衡模式 = 可接受表项数 − `deqDelay.fire`（`IssueQueue.scala:1032-1038`）。经 Region `IQValidNumVec` 上送分发侧负载均衡（重命名分发规格 §6.5）。
- **STD / VSTD IQ 不直接接收分发**：它们的入队 uop 从 STA IQ 的入队端口派生（`Region.scala:269-333`）：
  - STA 入队 valid 屏蔽 `isDropAmocasSta`（AMOCAS 的 STA 半拍被丢弃，改走其他路径）；
  - STD 入队条件：标量 Store（`LSUOpType.isScalaOp`）或 AMO；**数据源复用 STA 的 src(1)**（`stdIQEnq.bits.src*(0) := staIQEnq.bits.src*(1)`，源码注释图 `Region.scala:291-296`）；
  - VSTD 入队条件：向量连续 Store（`isVecMemContinousOp`），数据源取 STA 的 **src(2)（vs3）**，跨 Region 送入 vecRegion（`Backend.scala:440-449`）；
  - 握手链：`sta.ready := staReady && stdReady && vstdReady`（`Region.scala:278-280`）——三者任一满，Store 的分发整体停摆。

### 4.3 迁移（trans）

- 目标选择由 `EnqPolicy`（环形优先 `SelectOne("circ", ...)`，`EnqPolicy.scala`）给出：`canEnq` = 各表项空闲位；两个入队表项依次取第 1、第 2 空位。若入队表项 [0] 无效而 [1] 有效，[1] 复用 [0] 的选择结果（`Entries.scala:163-170` 注释）。
- **all-or-none**：仅当「两个入队表项都待迁移」且目标段空位足够时才整体迁移（`enqCanTrans2Others/2Comp/2Simp`，`Entries.scala:155-194`）。18/20 容量 IQ 中，若 simp 段非空则只能迁去 simp；simp 全空且 comp 空位足够才直迁 comp（低延迟路径）。
- simp → comp 的二次迁移：simp 表项可被 `simpEntryDeqSelVec`（由入队选择结果复用）选中迁入 comp（`Entries.scala:137-139, 232-234`），腾出 simp 空位。
- 迁移当拍表项保留原状态：`transEntry.valid = validReg && !flushed && !issued`（`EntryBundles.scala:558`），已发射 / 已释放的表项不迁移。

### 4.4 表项状态机（`Status`，`EntryBundles.scala:19-49`）

| 字段 | 含义 | 更新规则 |
| --- | --- | --- |
| `robIdx` | ROB 序号 | 入队后不变；flush 判定用 |
| `fuType` | `IQFuType` one-hot（按本 IQ 的 FU 集合掩码） | 入队写入，读出时 `readFuType` 掩码（`IssueQueue.scala:314`） |
| `srcStatus(numRegSrc)` | 每源 `psrc/srcType/srcState/dataSources/srcLoadDependency/exuSources/regcache` | §5 |
| `blocked` | 预留的阻塞位 | 恒 false（v3 未用） |
| `issued` | 已被选中、在响应链上等待结果 | 置位：`deqSel && 无取消`；复位：`srcCancelByLoad` 或 `respIssueFail`（`EntryBundles.scala:452-455`） |
| `firstIssue` | 是否首次发射（perf / bypass 判定用） | `issueTimer` 走满且 og1 未失败时清零（`EntryBundles.scala:456`） |
| `issueTimer` | 发射后经过的响应级数 | `issued` 期间每拍 +1，封顶 `issueTimerMaxValue`；未发射清 0 |
| `deqPortIdx` | 占用了哪个出队端口（0/1） | `deqSel` 拍写入；响应用它选 `resps(timer)(port)` |

派生量：`srcReady = 所有 srcState 均为 rdy`（含 v0/vl 源，`EntryBundles.scala:34-38`）；`canIssue = srcReady && !issued && !blocked`。

### 4.5 释放与 clear 优先级

表项当拍清空的三个来源按优先级并存（互斥设计，由 `EntryBundles.scala:227` 一处计算）：

1. `flushed`：flush（§3.4）。
2. `deqSuccess`：响应确认成功（§3.3 判定式）。
3. `transSel`：迁移走了（§4.3）。

发射失败（og0/og1 resp failed、ldCancel）**不**清表项，只复位 `issued` 重新参与选择——这是 RS 内重放（replay），与 Load 的 LRQ 重放（绕过 IQ）相对（§6.1）。

### 4.6 最老优先选择（AgeDetector 家族）

- **`AgeDetector`**（`AgeDetector.scala`）：N×N 布尔年龄矩阵寄存器 `age(i)(j)` = 「i 比 j 早入队」，只存上三角。入队时按端口顺序更新：同拍从端口 0、1 进入的两条，端口 0 更老。选择输出 `getOldestCanIssue`：在 `canIssue` 掩码下，**比所有其他候选都老**的那个 one-hot。
- **`NewAgeDetector`**（用于入队表项段）：矩阵规模 `numEnq`，只在入队拍更新，供 enq 段的最老选择（`IssueQueue.scala:531-534`）。
- 分段选择与合并（`IssueQueue.scala:465-592`）：
  - `deqFuDiff` 双端口 IQ（ALU+BJU）：每端口独立 AgeDetector（comp、simp、enq 各一段），再按 `comp > simp > enq` 优先级合并 one-hot；
  - `isAllComp/isAllSimp` 单 FU 组 IQ（LDU/STA/STD/FEX/VFEX…）：others 段一个 AgeDetector + enq 段 NewAgeDetector，`others` 优先；
  - `hasCompAndSimp`（ALU 类 18/20 容量）：simp 段 AgeDetector 额外接收 `numDeq + numEnq` 路请求——包括迁移中的表项（`requestForTrans`），保证「正在迁移的表项当拍也可被选中」。
- 选择门控：`deqSelOH &= canIssueMergeAllBusy`（FuBusyTable 屏蔽后，§5.7）；`deq.valid = finalDeqSelValid && !cancelDeqVec`（`cancelDeqVec` = 选中表项当拍发现源被 ldCancel，旁路撤销以免白发射一次，`Entries.scala:266-303`）。

### 4.7 出队到 og0（deqDelay）

- `deqDelay = Reg(genIssueValidBundle)`（`IssueQueue.scala:889`）——IQ 主阵列到流水线的交接寄存器，载荷见 `Og0InUop`：fuType、pdest、rfBankRen（int 4 bank 读地址分组）、fp/vec/v0/vl 读使能、dataSources、exuSources、loadDependency、ftqPtr/ftqOffset、rcIdx 等。
- `isFirstIssue` 伴随首次发射输出（供 bypass 网络判定转发方向）。
- 表项 payload 中 imm 在入队时已按 `deqImmTypesMaxLen` 截宽存入 `og1Payload`（Load IQ 取 32 bit 以支持 `fused_lui_load`，`IssueBlockParams.scala:359`）；符号扩展在 og1 的 `ImmExtractor` 完成（§3.2）。

---

## 5. 源操作数管理：唤醒与取消

### 5.1 SrcStatus 字段（`EntryBundles.scala:51-61`）

| 字段 | 含义 |
| --- | --- |
| `psrc` | 物理源寄存器号（宽度取本 IQ 读的各寄存器堆最大值 `rdPregIdxWidth`） |
| `srcType` | `SrcType`（reg / imm / xp / fp / vp / v0 / no…） |
| `srcState` | `busy`/`rdy`（1 bit，`package.scala:61-69`） |
| `dataSources` | og1 取数方式，见 §5.5 |
| `srcLoadDependency` | 每条 Load 流水线一个 2 bit 倒计时（§5.4） |
| `exuSources` | 生产者 EXU 索引（`hasIQWakeUp` 的 IQ 才有），供 bypass 网络定位旁路源 |
| `useRegCache` / `regCacheIdx` | RegCache 读判定（§5.8） |

x0 与立即数在入队拍即标定：`srcType.isXp && psrc==0 → DataSource.zero`；`srcType` 非寄存器 → `DataSource.imm`（`IssueQueue.scala:318-324`），这两类源恒 ready。

### 5.2 唤醒来源汇总

| 来源 | 端口 | 时机 / 延迟 | 覆盖对象 |
| --- | --- | --- | --- |
| 写回唤醒（WB） | `wakeupFromWB`（按寄存器堆写端口组织，`IssueBlockParams.scala:479-501`） | FU 写回拍 | 全部 IQ。整数 IQ 的 WB 唤醒按白名单放行（见下） |
| IQ-to-IQ 唤醒 | `wakeupFromIQ`（按生产者 EXU 组织） | 发射后按 FU 固定延迟（§5.3） | `hasIQWakeUp` 的 IQ（整数全部；向量 IQ 无） |
| Load 早期唤醒 | `memIO.loadWakeUp` → `wakeupToIQ` | LoadUnit s0 入队拍 + 1（§6.1） | LDU IQ 广播，全后端消费 |
| 延迟唤醒 | `wakeupFromWBDelayed` / `wakeupFromIQDelayed` | 各 +1 拍 | 只喂 `EnqEntry.enqDelayIn1/2`（§4.1） |
| I2F / F2I | `wakeupFromI2F` / `wakeupFromF2I` | 事件驱动（§7.4） | FEX0（收 I2F）/ ALU3 所在 IQ（收 F2I） |
| vl 类 WB | `wakeupFromWB` 中 `VlData` 子集 + `vlFromIntIsZero/Vlmax` | vsetvl 写回 | 读 vl 的 IQ（§5.6） |

唤醒匹配一律是 **psrc 相等 + 源类型匹配**的全表项广播比较（`wakeUp()` / `wakeUpFromIQ()` 匹配函数，`Bundles.scala:749+`），命中则置 `srcState := rdy` 并记下 `dataSources`/`exuSources`/`loadDependency`。

**整数 IQ 的 WB 唤醒白名单**：`Region` 默认把 `wakeupFromWB` 清零（`Region.scala:167-168`），只放行「写回 bundle 的 exuIndices 与向量/访存 EXU 集合相交」的端口（`vecExuIndices = isVfExeUnit || isMemExeUnit && needVecWen`，`Region.scala:222`、`IssueQueue.scala:385-396`）。实际放行：LDU0-2 的 int/fp 写回（Load 结果对错过早期唤醒的消费者的兜底）与 VFEX 的跨堆写回（vsetvl 等），以及与它们共享写回端口的普通 FU 结果（保守唤醒）。普通 ALU/Mul 等不占独立唤醒口——它们的消费者完全依赖 §5.3 的 IQ-to-IQ 唤醒。

### 5.3 IQ-to-IQ 唤醒网络（MultiWakeupQueue）

唤醒图（`Parameters.scala:556-577`）：

```
ALU0-5, LDU0-2  →  ALU0-5, LDU0-2, STA0/1, STD0/1, BJU0-2   （整数全家）
FEX0-3          →  FEX0-3                                    （浮点内）
LDU0-2          →  FEX0-3                                    （load → 浮点，跨调度器）
FEX0-3          →  STD0/1                                    （浮点 → Store 数据，跨调度器）
```

- 每个 IQ 对每个「本 IQ 出队 EXU」配一个 `MultiWakeupQueue`（`IssueQueue.scala:176-178`）：内部是**按延迟分路的一组 flush-able 流水线**（`PipeWithFlush`，延迟集合 = 该 EXU 各 FU 的 `wakeUpFuLatencyMap` 值），发射时按 `getDeqLat(fuType)` 把唤醒报文投入对应延迟的 pipe，到点从 `io.wakeupToIQ` 广播。
- `getDeqLat`（`IssueQueue.scala:1059-1064`）：确定性 FU 查表；**不确定延迟 FU（Csr/Div/Fdiv/Vfdiv，`FuType.isUncertain`，`FuType.scala:169`）不在发射时唤醒**——但注意该路径只在整数调度器实际生效（Csr/Div）：浮点 / 向量调度器不用 `IssueQueue`，Fdiv/Vfdiv 由各自 IssuePipe 的 FU 忙表 + 写回唤醒处理（§7.3、§8）。
- 跨调度器路径（LDU→FEX、FEX→STD）经 Backend 汇接（`Region.scala:74`：fpRegion 的唤醒源 = 自身 IQ 唤醒 ∪ intRegion 的 load 唤醒）。int IQ 收到来自向量 EXU 的唤醒额外打一拍（`wakeupFromIQ` 整形，`IssueQueue.scala:283-304`，因向量最小延迟为 1）。
- I2F/F2I 与 Fdiv 的特殊追加（`enqAppend`，`IssueQueue.scala:819-847`）：这些唤醒与主 pipe 并行插入、`lat=0`；I2F 唤醒 FEX0 时附带 fp 写标志，F2I 唤醒 ALU3 所在 IQ 时附带 int 写标志。
- 唤醒报文进入表项时**同步记录** `srcLoadDependency`（生产者的炸弹），使消费唤醒本身也可被 ldCancel 撤销（`srcLoadTransCancel`，`EntryBundles.scala:228-232`）。

### 5.4 Load 早期唤醒与 ldCancel 撤销链

Load 的数据到达时刻不可预知（TLB / DCache / 前递都可能失败），因此 v3 采用**推测早期唤醒 + 倒计时撤销**：

1. **唤醒**：LoadUnit 在 s0 接受任何入口（首次发射 / LRQ 重发 / 快速重发 / 非对齐尾半）的当拍就广播 `io.wakeup`（`NewLoadUnit.scala:375-380, 2111`）→ `memIO.loadWakeUp` → LDU IQ 打一拍 → `wakeupToIQ` 广播（`IssueQueue.scala:969-996`，`loadDependency := 0`、`is0Lat := 0`——Load 专属的确定性「我会尽力」）。真实数据稍后经旁路网络在消费 og1 拍注入。
2. **倒计时**：每个消费源携带 `srcLoadDependency(i)(j)`：i = 生产 load 所在流水线（3 条 LDU），j = 2 bit 倒计时。该值在 Dispatch 的 BusyTable 读出（load 唤醒置 1，之后每拍左移），IQ 入队再左移 1 拍，表项内每拍左移（`EntryBundles.scala:233-235`），og0→og1 再左移（`DataPath.scala:635`）——即倒计时随 uop 在流水线中推进同步递减。
3. **撤销**：load 在 S3 发现不会写回（miss / 重发 / 异常 / 非对齐头半）时拉高 `io.cancel`（`NewLoadUnit.scala:1509-1510`），成为 `ldCancel(i).ld2Cancel`（`MemBlock.scala:910-911`；`ld1Cancel` 供向量流水线使用，标量恒 false）。`LoadShouldCancel(dep, ldCancel)`（`Bundles.scala:1838-1843`）判定「dep 的倒计时已走到匹配位」。撤销面覆盖：
   - 表项源状态回退：`srcState := srcState & !srcLoadCancel | ...`（`EntryBundles.scala:387`）；
   - 当拍刚被唤醒的源：`srcLoadTransCancel`（唤醒报文自带的 dep 被 cancel，唤醒一并作废）；
   - 发射中（og0→og1、bypass→EXU、toMem）：对应 uop 直接丢弃（`DataPath.scala:626-633`，`Region.scala:508-524, 534-536`）；
   - 唤醒队列：`WakeupQueueFlush.ldCancel`（§5.3）；
   - BusyTable：load 写回唤醒被 cancel 屏蔽（`rename/BusyTable.scala:113-114`）；
   - IQ 出队当拍：`cancelDeqVec` 旁路撤销（§4.6）。
4. **重发不经 IQ**：失败的 load 写入 LoadQueueReplay，由 LRQ 直接从 LoadUnit s0 的高/低优先级入口重发（LSQ 规格 §7.4、§9.3）；每次重发再次触发第 1 步的早期唤醒。

> 与 STA/STD 的差别：Load IQ 的表项在 `toMem.fire`（snResp）即释放，之后的失败由 LSQ 兜底；STA IQ 的表项在 STA 单元 s2 反馈失败时**回退重发**（§6.2）——两者的「失败恢复责任」一个在 LSQ、一个在 IQ。

### 5.5 DataSource 数据来源状态机（`datapath/DataSource.scala:28-51`）

| 编码 | 含义 | og1 取数 |
| --- | --- | --- |
| `reg` (b1000) | 寄存器堆 | RF 读数据 |
| `regcache` (b0110) | RegCache | RegCache 读（§5.8） |
| `zero` (b0000) | x0 | 常量 0 |
| `imm` (b0100) | 立即数 | `ImmExtractor` |
| `forward` (b0001) | 同拍生产者在 og1 | 生产者 EXU 输出直通 |
| `bypass` (b0010) | 生产者早 1 拍 | 1 级旁路寄存 |
| `bypass2` (b0011) | 生产者早 2 拍 | 2 级旁路寄存 |

迁移规则（`EntryBundles.scala:388-404`）：被 IQ 唤醒 → `bypass`（向量调度器内：mem 生产者标 `bypass2`）；原 `bypass` 老化 → `bypass2`；`bypass2` 老化 → `reg`。**comp 表项在被选中当拍**把 `bypass/bypass2` 的源覆盖为 `forward/bypass`（`CommonOutConnect`，`EntryBundles.scala:497-513`）——因为选中到 FU 取数又隔一拍，等效于生产者又近了一级。分发拍已定的 `imm/zero/regcache` 不再变化（regcache 可被失效，§5.8）。

### 5.6 vl 值依赖消除（ignoreOldVd）

向量指令的 src2（旧 vd）在「尾元素/整元素均不保留旧值」时其实不被读取，可提前视为就绪。判定输入：`vlFromIntIsZero`（vsetvl 算出的 vl 是否为 0，由 ALU3 的 VSet 写回信息经 `Region.scala:446-447` 转发）与 `vlFromIntIsVlmax`（v3 恒 false，`Backend.scala:204`，待 vs3 依赖消除就绪后启用）。规则（`EntryBundles.scala:366-383`）：vl 被 int WB 唤醒且 vl 非零，且（vl=vlmax 时 vm 或 vma 置位，或 vta 置位）→ `srcType := no`、`srcState := rdy`、`dataSources := imm`。vl=0 时**不能**消除（旧值语义仍生效）。

### 5.7 FuBusyTable：同端口背靠背约束

FU 流水线（如 Mul 2 拍、Fmac 4 拍）尚未吐出上一条结果时，不能把同 FU 的新 uop 压进去：

- 每个出队端口一组 `FuBusyTableWrite/Read`（`IssueQueue.scala:104-105`，仅 `latencyValMax > 0` 的端口例化）。表宽 = 最大延迟 +1。
- 写：出队成功（`deqBeforeDly.valid`）置 `bit[lat-1]`（lat = 该 FU 延迟，og2 FU +1）；每拍右移；**og0 失败右移 2 位清除、og1 失败右移 3 位清除**（`FuBusyTableWrite.scala:60-63`）——补偿响应相对出队的流水偏移，失败的那次发射不计占用。
- 读：某延迟位为 1 时，FU 类型命中的所有表项被 `fuBusyTableMask` 屏蔽出 `canIssue`（`FuBusyTableRead.scala:16-40`，`IssueQueue.scala:430-459`）。
- 另有按写回端口划分的 `int/fp/vf/v0/vl WbBusyTable`（同样的置位/移位逻辑，仅在 `deqResp && 对应 Wen` 时置位），处理「同写回端口」的占用（如 I2F 与 FEX0 共享 FpWB(0)）；`busyTableI2F/F2I` 是 3 bit 移位寄存器，把跨调度器写回占用带给对方（`IssueQueue.scala:888-896`）。

### 5.8 RegCache 读写（int RegCache，`regCacheEn = true`）

- 分发拍：`RegCacheTagTable` 给可缓存源打 `regCacheIdx`，`srcState` 若 RegCache 命中即可提前 ready。
- 表项内：`useRegCache` 可被两种事件撤销——源被 ldCancel、或唤醒该源的生产者要**替换**同一 RegCache 行（`replaceRC`，`EntryBundles.scala:416-424`）。
- IQ 侧 `replaceRCIdx` 输入：本 IQ 的 LDU/ALU 发射时若写 RegCache，把新行号广播给其他 IQ 的等待者（`IssueQueue.scala:49, 968`）。
- og1 取数时 `dataSources.readReg && useRegCache` → 标 `regcache`，由 DataPath 的 RegCache 阵列供数。

---

## 6. 与 LSQ 的交互（重点）

### 6.0 交互信号总览

| 信号 | 方向 | 生产者 | 消费者 | 时序要点 |
| --- | --- | --- | --- | --- |
| `enq`（带 lqIdx/sqIdx/MDP 标记） | Dispatch → IQ | Dispatch | LDU/STA IQ（STD/VSTD 派生） | 分发拍；`waitSqIdx/loadWaitBit` 来自 LFST |
| `deqDelay` → `toMemExu` | IQ → MemBlock | Region | LoadUnit / STA / STD 各单元入口 | og0 后经 bypass、再 RegNext |
| `snResp`（含 lqIdx） | MemBlock 路径 → IQ | `toMem.fire`（Region 生成） | LDU IQ 表项释放 | uop 进入 LoadUnit 流水线的拍 |
| `s2Resp` | STA 单元 → IQ | StoreUnitS1 `feedBackSlow`（RegNext） | STA IQ 表项 | s2 timer 槽 |
| `s1Resp` | Std 单元 → IQ | StdExeUnit `feedBackSlow` | STD IQ 表项 | s1 timer 槽 |
| `memIO.loadWakeUp` → `wakeupToIQ` | LoadUnit → LDU IQ → 全后端 | LoadUnitS0 | 所有 IQ 的等待源 | s0 入队拍 +1 |
| `ldCancel` | LoadUnit → 全后端 | LoadUnitS3 | 见 §5.4 | S3 拍 |
| `wakeupToLRQ`（sqIdx） | STA/STD IQ → LRQ | IQ 出队 | LoadQueueReplay 记分板 | STA @og1、STD @og0 |
| `wakeupToLRQCancel` | IQ → LRQ | IQ / ldCancel | LRQ 记分板 | 对应级未真发射 |
| `staIqFeedback` / `stdIqFeedback` | MemBlock → Region → IQ | 各单元 | 响应链 | 见 §3.3 |

### 6.1 Load IQ（LDU IQ）

**入队**：Load uop 从 Dispatch 直达（携带 `lqIdx`、MDP 的 `storeSetHit/waitSqIdx/loadWaitBit/loadWaitStrict/ssid`）。IQ 侧不做访存特有的入队检查——Nack / 队列满的问题全部由 LSQ 侧（VLQ/LRQ 分配）在更早的阶段把关（LSQ 规格 §3.3、§7.4）。

**发射与释放**：`og0 → og1 → bypass → toMem（带保持寄存器：LoadUnit 忙时 uop 原地等待，`Region.scala:539-546`）→ LoadUnit s0`。`toMem.fire` 生成 snResp（`finalSuccess`，携带 lqIdx），IQ 表项校验 lqIdx 一致后释放（§3.3）。**此后 load 的任何失败都与 IQ 无关**——由 LRQ 记录重发（LSQ 规格 §7.4），重发请求绕过 IQ 直接进 LoadUnit。

**早期唤醒广播**：`loadWakeUp` 在 LoadUnit s0 接受请求的当拍产生，IQ 打一拍后经 `wakeupToIQ` 广播给 16 个整数出队 EXU 对应的等待者与 4 个 FEX（§5.3 唤醒图）。也就是说，**依赖 load 的消费者在 load 尚未查 TLB 时就已被唤醒并计入调度**，其 og1 取数经旁路网络等待 load 的写回数据（`DataSource.forward/bypass`）。

**错误唤醒的代价与回收**：即 §5.4 的 ldCancel 撤销链。从性能角度，这个机制的净收益是 load-to-use 提前约 3 拍；从正确性角度，**任何新的唤醒路径都必须接入 ldCancel 撤销链**，否则消费者拿到的是旧数据。

**与 LRQ 的关系**：LDU IQ 自身不与 LRQ 直接握手（`wakeupToLRQ` 仅 STA/STD IQ 有，`IssueQueue.scala:42-43`）。LRQ 里的 load 重发完全由 LSQ 调度，IQ 只被动接受「重发的 load 又产生了唤醒与取消」。

### 6.2 STA IQ（StAddr IQ）

**入队**：与 STD/VSTD 三联入队（§4.2）。STA uop 的**寄存器读源只有地址基址 `rs1`**（`StaCfg` 单源 + `Imm_S` 立即数）；rs2（Store 数据，已重命名）在 STA uop 中占 src(1) 但**不由 STA IQ 读取**——Dispatch 把 STA 入队 uop 的 src(1) 复制给 STD IQ 作为其 src(0)（标量），或把 src(2)（vs3）复制给 VSTD IQ（向量）。AMO 与标量 Store 共用 STA IQ（`MouCfg` 同端口），AMOCAS 的 STA 半拍被 `isDropAmocasSta` 丢弃（其地址/数据路径特殊，LSQ 规格 §12）。

**发射路径**：`og0 → og1 → bypass（ImmExtractor 在此提取 store offset）→ toMem → STA 单元`。STA 单元 s0/s1 完成地址计算（`src(0) + SignExt(imm)`，`NewStoreUnit.scala:86-87`）与 TLB 查询。

**响应（这是 STA IQ 与 Load IQ 的关键差别）**：

- `s0Resp`：进入 STA 单元的握手，失败（单元忙）即回退；
- `s2Resp`：STA 单元 S1 的 `feedBackSlow` 打一拍后回 IQ（`NewStoreUnit.scala:932-933`；`Region.scala:176-183`）。`feedBackSlow.hit = tlbHit`（非对齐还要求两页 TLB 均命中且 UnalignQueue 有空位）；`force_replay`（`illegalIssue / youngCrossHead`）等也走此路径，`sourceType` 携带 `RSFeedbackType`（tlbMiss / lrqFull / mshrFull / dataInvalid / bankConflict…，`Bundle.scala:61-73`）。**失败时 STA 表项复位 `issued`，从 IQ 重新选择发射**——RS 级重放，整个地址计算重来。
- 成功后 STA 表项经 timer 走满释放；**此后 STA 不再回 IQ**（Store 的 WAR/WAW 保证由 SQ 出队顺序保证，LSQ 规格 §6.8）。

**wakeupToLRQ（STA 侧）**：`RegNext(deqDelay.fire)`——即 **og1 拍**（STA uop 已进入执行路径）拉高，携带 `entries.io.deqOg1Payload(i).sqIdx`。LRQ 用它清除「等待 C_MA（store 地址未就绪）」的 load 记分板位（§6.4）。若 STA 自身又被撤销（`og1Cancel` 或 STA 的基址生产 load 被 ldCancel），`wakeupToLRQCancel.og1Cancel` 同步撤销该唤醒（`IssueQueue.scala:945-958`）。

### 6.3 STD IQ（StData IQ）

**入队**：由 STA 入队派生（§4.2），单源 = Store 数据（`rs2` 或浮点 `fs2`，STD0 读 `IntRD(0,1)+FpRD(12,0)`）。

**发射路径**：`og0 → og1 → toMem → StdExeUnit`，把数据写入 SQ 的数据阵列（`StdExeUnit.scala:91-97`：`sqData.bits.data := src(0)`）。`CertainLatency(0)`——STD 不产生后续唤醒（无 pdest 写回）。

**响应**：`s0Resp`（入单元握手）+ `s1Resp`（单元 `feedBackSlow`：写 SQ 成功与否）。

**wakeupToLRQ（STD 侧）**：`RegNext(deqBeforeDly.fire)`——**og0 拍**即通知 LRQ「store 数据已上路」。比 STA 早一级，因为 STD 的数据通路更短。撤销同样经 `og0Cancel/og1Cancel` 转发（`IssueQueue.scala:955-960`）。

**跨调度器唤醒**：STD 的数据源可能是浮点计算结果——`FEX0-3 → STD0/1` 的 IQ 唤醒路径（§5.3）保证 fp store 的数据依赖走快速唤醒而非等写回。

### 6.4 wakeupToLRQ 与 LRQ 的闭环

LRQ（LoadQueueReplay）为每条被重发的 load 维护 `storeIssueScoreBoard`（LSQ 规格 §7.4）。两个方向的握手：

1. **解除等待**：STA（C_MA）或 STD（C_FF，前递失败/等待 store 数据）唤醒到达且 `sqIdx` 与表项的 `blockSqIdx` 匹配时，清除对应记分板位；全部位清零后该 load 变为可重发（`LoadQueueReplay.scala:383-409, 527-549`）。LRQ 内部把 IQ 的唤醒再打一拍（`delayWakeup`，`:327-343`）。
2. **撤销误报**：`StoreWakeupShouldCancel`（`:189-209`）按记分板位对应的流水级检查取消向量——STD 的取消可能发生在 og0/og1/s0/s1，STA 的在 og1/s0/s1——被取消的 store 不解除等待者，等待者继续老化。

这个闭环的意义：**IQ（Store 侧）与 LRQ（Load 侧）共同实现「load 等 store」的发射级依赖**——Store 何时就绪由 IQ 出队时刻定义，load 何时重试由 LRQ 记分板定义，两者之间只传 `sqIdx` 与取消位，不传数据。

### 6.5 向量访存的 IQ 通路（VSTD IQ 与 vldS3WakeUp）

- **VSTD IQ**（vecRegion）：入队 uop 由 intRegion 的 STA 入队派生、跨 Region 送入（§4.2），单源 = vs3（vp 寄存器堆）。出队经 IssuePipe 读 vp，写 SQ 数据口（`VecRegionModule.scala:385`：`out.toMem.vstd ← IssuePipe.out.sqWbNext`）。向量 Store 的地址半与标量共用 STA（LSQ 规格 §6.9）。
- **向量 Load 的唤醒**：不走整数侧的 s0 早期唤醒，而是**真实写回唤醒**——`vldS3WakeUp` 在 S3 写 vp 寄存器堆时产生（`NewLoadUnit.scala:1734-1736, 2188`），经 `Backend.scala:493,753` 进入 vecRegion 的 `vpWbM3WakeUp` 唤醒组（`VecRegionModule.scala:213`），延迟标注 `BypassDelay.delay0`。因此向量侧消费 vp 的 uop 唤醒较晚但**无需撤销**（写回即成事实）；消费整数/浮点寄存器堆的部分仍走标量 s0 唤醒 + ldCancel。
- 向量 IQ 自身无 ldCancel 撤销（WB 语义），但其 IssuePipe 的 is0/is1 响应带 `srcCancel`（对 bypass 延迟对齐后的 ldCancel 匹配，`vector/IssuePipe.scala:53-159`）。

### 6.6 与 MDP（SSIT / LFST）的分工

v3 的访存依赖预测在**分发时**一次性打标：`waitSqIdx / loadWaitBit / loadWaitStrict / ssid / storeSetHit` 随 uop 进入 IQ 并保持到发射（`RegionInUop`，`Bundles.scala:475-479`；LFST 填充于 Dispatch.scala:783-786）。IQ 与发射通路**不实现** V2 的 staWaitTable / SSIT 运行时拦截（本树无对应代码）；STA 的 `updateLFST`（tlbHit 后，`NewStoreUnit.scala:474-478`）与 load 的 store-wait 检查都在 MemBlock 侧完成。换言之：**MDP 决定 load 要不要等，IQ 只负责把标记原样送到**。

---

## 7. 与其他功能单元的交互

### 7.1 EXU 端口与发射握手

每个出队端口 = 一个 `ExeUnitParams`。握手全程用响应而非反压：IQ 把 uop 推入 og0 后不再反压（`deq.ready` 恒真），FU 侧不收 → og1Resp failed → 表项重发。唯一的 ready 例外见 §7.3。EXU 输出（`ExuOutput`）同时是旁路网络的数据源（`fromExus.connectExuOutput`，`Region.scala:502-503`）与写回数据源（WbDataPath）。

### 7.2 BJU（分支 / 跳转）

- BJU0-2 与 ALU0-2 共 IQ（`deqFuDiff` 双端口，分支不受 ALU 阻塞）。
- 分支解析结果（redirect）从 ExeBlock 汇出 → CtrlBlock 生成 `s1_s3_redirect` → 回灌所有 IQ 的 `io.flush`（§3.4）。误预测路径上的表项按 `robIdx` 全清；IQ 本身不做分支特异性处理。
- BJU 的 RAS 解析（`toFrontendBJUResolve`）与目标缓冲写在 ExeBlock 侧，与 IQ 只共享发射通路。

### 7.3 不定延迟 FU：Csr / Div / Fdiv / Vfdiv

这四个 FU 的完成时刻不可预知（`needUncertainWakeupFuConfigs`，`FuConfig.scala:867-871`），但按调度器分两套处理：

- **整数调度器（Csr / Div）**：发射时不唤醒（`MultiWakeupQueue` 入队 valid 明确排除 uncertain FU，`IssueQueue.scala:771`），等待者靠 EXU 完成时的 `wakeupFromExu` 事件补唤醒（`lat=0`、`fuType := div`、`robIdx` 置 0——完成即成事实，无需取消）。含 Div/Csr 的 IQ 在 `wakeupFromExu` 有效当拍让出出队：`deq.ready := false`、`deqDly.valid` 屏蔽（`IssueQueue.scala:911-917`，注释「fdiv has high priority than alu」）——唤醒队列当拍被 EXU 报文占用，ALU 发射推迟一拍，避免唤醒报文冲突。og1 响应对不确定端口还有「上一条尚未离开 FU」的失败判定（`DataPath.scala:669-674` 的 `lastUncertainFire`）。
- **浮点 / 向量调度器（Fdiv / Vfdiv）**：不经 `IssueQueue` 的 wakeupFromExu 通路（该调度器不用此模块），由 `FltIssuePipe` / `IssuePipe` 内的 FU 忙表（如 `FltIssuePipe.scala:102-104` 的 `outFuBusy` 对 fdiv 拉 fail）阻止背靠背发射，依赖者在 fdiv 真实写回时按 WB 唤醒（`FltIssuePipe.scala:215-218` 将 fDivSqrt 排除在固定延迟唤醒之外）。
- Csr 还会触发异常 / fence 类 flush，走 §3.4 通道。

### 7.4 I2F / F2I 跨调度器唤醒

int↔fp 的类型转换结果写对方寄存器堆，产生跨调度器依赖：

- `ALU2`（含 I2f）写 FpWB(0,1) → FEX0 所在 IQ 收 `wakeupFromI2F`；`FEX0`（含 Fcmp/Fcvt）写 IntWB(3,1) → ALU3 所在 IQ 收 `wakeupFromF2I`（`IssueBlockParams.scala:257-271` 按写回端口匹配）。
- 唤醒经 `enqAppend` 旁路注入 MultiWakeupQueue（`lat=0`）；同时 `busyTableI2F/F2I`（3 bit 移位寄存器）把「写回端口占用」状态传给对方（§5.7），数据本身经 cross 通路（`io.cross.I2FDataOut/F2IDataIn`）在 og1 注入。

### 7.5 乘法 / 矩阵单元（Mul / Bku / Vfmac 等确定性多拍 FU）

无特殊握手，两个机制保证正确与高效：FuBusyTable 阻止背靠背溢出（§5.7）；MultiWakeupQueue 按延迟分路唤醒（§5.3）。Vfmac 等经 og2 的 FU 延迟 +1（§2.2 注）。

### 7.6 VSet 与 vl 写回（ALU3）

ALU3 的 `VSetCfg` 执行 vsetvl 类指令：写 IntWB(3,0)（rd = 新 vl）与 VlWB(0,0)（vl 寄存器）。其 IQ 出队唤醒经 `vlFromIntIsZero/Vlmax` 旁路把「vl 的值类别」广播给向量 IQ（§5.6）。`intSchdVlWbPort = 0`（`Parameters.scala:153`）固定 vl 唤醒在 vl WB 组的第 0 位。

---

## 8. 浮点与向量发射器（FltIssueQueue / VecIssueQueue）

### 8.1 设计差异总表

| | `IssueQueue`（int） | `FltIssueQueue`（fp） | `VecIssueQueue`（vec） |
| --- | --- | --- | --- |
| 模块风格 | 常规 `XSModule`，表项为独立 Module 实例 | LazyModule；`Entry` 纯寄存器向量 | LazyModule；`Entry` 纯寄存器向量 |
| 表项分段 | EnqEntry + simp/comp OthersEntry | enqEntries + fastEntries（+slowEntries，本配置 0） | 同 fp |
| IQ-to-IQ 唤醒 | 有（MultiWakeupQueue 按延迟 pipe） | 无（只有 WB 唤醒 + `fpWbM2` 延迟变体） | 无（WB 唤醒组 + `vpWbM3` + `vldS3WakeUp`） |
| 响应链 | og0/og1 (+s0/s1/s2/sn/fakeS1) | IssuePipe `is0Resp/is1Resp` | IssuePipe `is0Resp/is1Resp`（og2 在 Og2ForVector） |
| 年龄矩阵 | AgeDetector / NewAgeDetector 复用 | 同左（`float/FltIssueQueue.scala:24` import） | 同左 |
| ldCancel 撤销 | 全链（§5.4） | FltIssuePipe 内按 bypass 延迟匹配 | IssuePipe `srcCancel` |
| RegCache | 支持 | 无 | 无 |
| 与 LSQ 关系 | LDU/STA/STD（§6） | 无 | VSTD + vldS3WakeUp（§6.5） |

### 8.2 FltIssueQueue（fp）

`FltRegionModule` 例化 4 个 `FltIssueQueue.LazyMod` + 每 EXU 一条 `FltIssuePipe`（`FltRegionModule.scala:52-58`）。表项入队后迁移到 fastEntries；唤醒源为浮点写回组 `fpWbVec` 及其打一拍副本 `fpWbD1WakeUp`（入队窗口补偿，`FltIssueQueue.scala:103-113`）与 `fpWbM2` 变体；选择复用 AgeDetector。出队经 FltIssuePipe（is0 = 读 fp 寄存器堆 / 失败重选；is1 = 进 FU），I2F/F2I 的跨堆数据由 Region 的 cross 通路供给。

### 8.3 VecIssueQueue（vec）

`VecRegionModule` 例化 6 个 IQ + IssuePipe + `Og2ForVector`（向量算术的 og2 寄存级）。唤醒组：`gpWb`（int EXU 写 int 堆，如 vsetvl 经 ALU3）、`fpWb`、`v0Wb`、`vlWb0`、`vpWbM3`（vp 写回 + 向量 load S3 写回合并，`VecRegionModule.scala:213`），各带 D1 寄存副本供入队窗口（`VecIssueQueue.scala:98-146`）。入队双源：Dispatch（向量算术，`fromDispatch.uops`）与 intRegion（VSTD，`fromIntRegion.vstdUops`）。出队：算术 → IssuePipe → Og2ForVector → Exu；VSTD → IssuePipe → SQ 数据口。vl 依赖消除的输入（`vlWriteBackInfoIn`）来自 intRegion 的 ALU3（§7.6）。

### 8.4 交叉唤醒路径汇总

| 生产者 | 消费者 | 路径 | 语义 |
| --- | --- | --- | --- |
| LDU0-2（s0 早期唤醒） | 16 个 int EXU 端口 + FEX0-3 | LDU IQ `wakeupToIQ` → int 各 IQ；intRegion → fpRegion 转发 | 推测唤醒，配 ldCancel |
| ALU2 / I2F | FEX0 | `wakeupFromI2F` + `busyTableI2F` | 事件在 IQ 出队时已知，确定性 |
| FEX0 / F2I | ALU3 所在 IQ | `wakeupFromF2I` + `busyTableF2I` | 同上 |
| FEX0-3 | STD0/1 | iqWakeUpParams 显式配置 | fp store 数据依赖 |
| ALU3 / VSet | vecRegion 各 IQ | `vlWriteBackInfo` + gpWb/vlWb 唤醒 | vl 值类别消除旧 vd 依赖 |
| 向量 Load S3 | vecRegion 各 IQ | `vldS3WakeUp`（vpWbM3 组） | 真实写回唤醒，无需取消 |
| Csr/Div/Fdiv/Vfdiv | 各自 IQ 的等待者 | `wakeupFromExu`（事件） | 完成时唤醒 |

---

## 9. 实现注记与已识别的坑

1. **`DataArray.scala` 与 `DeqPolicy.scala` 在本配置下是死代码**：`IssueQueue`/`Entries` 未例化 `DataArray`（payload 全部驻留表项寄存器）；`DeqPolicy` 仅 `deqFuSame` 路径使用，而 DefaultConfig 的双端口 IQ 全是 `deqFuDiff`。
2. **`fakeS1Resp` 是纯占位**：STA 的响应链在 s1 位置没有真实事件（Store 单元无 s1 反馈），插入哑槽只为让 `issueTimer` 与 `allResps` 对齐（`Entries.scala:32`）。
3. **`enq.ready` 是一拍前的预测**：基于 `validRegNext/issuedRegNext`（表项输出的下拍状态），意味着 IQ 满/发射的边界情况各有一拍窗口；分发侧因此也有对应的保守判定（`Dispatch.scala:954-958`）。
4. **`vlFromIntIsVlmax` 恒 false**（`Backend.scala:204` Todo）：v3 的 vl=vlmax 依赖消除实际未启用，ignoreOldVd 只在 `vl 非零 + vta/vma` 条件下生效。
5. **STA 的 `s0Resp.finalSuccess` 恒 false**（`Region.scala:550`）：Store 的最终成功以 s2（STA）/ s1（STD）为准，s0 只报失败。
6. **AMO 复用 STA/STD IQ 但半拍特殊**：AMOCAS 的 STA 份额在入队拍被丢弃（`isDropAmocasSta`），其完整执行走 AtomicsUnit 独立通路（LSQ 规格 §12）；普通 AMO 仍占 STA IQ 出队。
7. **整数 IQ 的 `wakeupFromWB` 默认清零、白名单使能**：普通 FU 的整数写回唤醒被关闭（依赖 IQ-to-IQ 唤醒），白名单按「写回 bundle 的 exuIndices 与向量/访存 EXU 集合相交」筛选（§5.2），因此 Load 写回与 VFEX 跨堆写回走 WB 唤醒。
8. **`IssueQueue` 内的 `inFpSchd` 分支与 `FdivCfg enqAppend` 分支是死代码**（`IssueQueue.scala:786-802, 839-846`）：本配置浮点调度器用 `FltIssueQueue`，从不例化 `IssueQueue(inFpSchd)`；整数侧也没有含 Fdiv 的 IQ。阅读时不要据其推断 fp fdiv 行为（实际见 §7.3）。
9. **取消与唤醒的当拍耦合**：`cancelDeqVec` / `canIssueBypass` / `srcLoadTransCancel` 都在同拍组合求值，阅读波形时注意「唤醒与取消同一拍到达」时取消赢（`wakeup && !cancel` 语义遍布 `EntryBundles.scala`）。

---

## 附录 A：信号速查表

| 信号 / 概念 | 定义处 | 一句话语义 |
| --- | --- | --- |
| `RegionInUop` | `backend/Bundles.scala:438` | Dispatch → IQ 入队载荷（全字段 Option 化，按 IQ 裁剪） |
| `Og0InUop` | `backend/Bundles.scala` | IQ → DataPath 出队载荷（og0） |
| `IssueQueueRespBundle` | `EntryBundles.scala:81-88` | 各级响应：`failed / finalSuccess / fuType / isFmac / lqIdx(仅 Load IQ)` |
| `LoadCancelIO` | `xiangshan/Bundle.scala:418-421` | `ld1Cancel / ld2Cancel`（每条 Load 流水线一对） |
| `LoadShouldCancel` | `backend/Bundles.scala:1838-1843` | dep 倒计时与 cancel 匹配判定 |
| `MemWakeUpBundle` | `backend/Bundles.scala:739-746` | Load 早期唤醒载荷（各 Wen + pdest，无数据无 dep） |
| `IssueQueueIQWakeUpBundle` | `backend/Bundles.scala:837-868` | IQ 唤醒载荷（+loadDependency、is0Lat、exuIdx、copy 副本、rcDest） |
| `IssueQueueWBWakeUpBundle` | `backend/Bundles.scala:829-835` | WB 唤醒载荷（+dataConfig 标注寄存器堆类型） |
| `IssueQueueLRQWakeUpBundle` | `backend/Bundles.scala:870-873` | STA/STD → LRQ：`sqIdx` |
| `IssueQueueLRQWakeUpCancelBundle` | `backend/Bundles.scala:874-877` | `og0Cancel / og1Cancel` |
| `ExuSource` | `datapath/` | 生产者 EXU 索引编码（bypass 定位） |
| `DataSource` | `datapath/DataSource.scala:28-51` | og1 取数方式编码（§5.5） |
| `IQFuType` | `EntryBundles.scala:577-587` | FU one-hot 的 IQ 内掩码形式 |
| `IQCancelSource` | debug 枚举 | 最后一次发射取消的原因（ld / og0 / og1 / st） |

## 附录 B：源码索引

| 主题 | 文件 |
| --- | --- |
| IQ 主体 / IO | `backend/issue/IssueQueue.scala` |
| 表项阵列与迁移 | `backend/issue/Entries.scala` |
| 表项状态机 / 唤醒取消核心 | `backend/issue/EntryBundles.scala` |
| 表项实例 | `backend/issue/EnqEntry.scala`, `OthersEntry.scala` |
| 年龄矩阵 / 选择 | `backend/issue/AgeDetector.scala`, `NewAgeDetector.scala`, `EnqPolicy.scala`, `DeqPolicy.scala` |
| FU 忙表 | `backend/issue/FuBusyTableRead.scala`, `FuBusyTableWrite.scala` |
| 参数 | `backend/issue/IssueBlockParams.scala`, `SchdBlockParams.scala`；DefaultConfig 在 `Parameters.scala:341-596` |
| Region / 数据通路 | `backend/Region.scala`, `backend/datapath/DataPath.scala`, `BypassNetwork.scala`, `DataSource.scala` |
| 分发侧 | `backend/dispatch/Dispatch.scala`（BusyTable 读、FU→IQ 路由、负载均衡） |
| 浮点 / 向量发射器 | `backend/float/FltIssueQueue.scala`, `FltRegionModule.scala`, `FltIssuePipe.scala`；`backend/vector/VecIssueQueue.scala`, `VecRegionModule.scala`, `IssuePipe.scala`, `IssueParam.scala` |
| LSQ 侧对应 | `mem/lsqueue/LoadQueueReplay.scala`（storeAddr/storeDataWakeup、记分板）；LSQ 规格文档 §7.4 |
| 唤醒图配置 | `Parameters.scala:556-577`（`iqWakeUpParams`） |

## 附录 C：修订记录

| 日期 | 说明 |
| --- | --- |
| 2026-10-04 | 首版：以昆明湖 V3 源码为准提取。覆盖整数 `IssueQueue` 全流程（入队/迁移/唤醒/取消/选择/响应）、FuBusyTable、RegCache、vl 依赖消除；IQ↔LSQ 交互专章（Load 早期唤醒 + ldCancel 链、STA/STD 的 s2/s1 响应与 wakeupToLRQ 闭环、VSTD 与 vldS3WakeUp、MDP 分工）；fp/vec 发射器（FltIssueQueue / VecIssueQueue）结构差异。 |
