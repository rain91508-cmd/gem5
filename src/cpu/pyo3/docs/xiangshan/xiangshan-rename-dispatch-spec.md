# 香山昆明湖 V3 重命名与分发（Rename & Dispatch）功能规格说明

> **文档性质**：本文是**功能规格**（functional spec），描述重命名与分发两级的职责、状态、流程与对外接口，不展开电路实现细节。  
> **基线**：昆明湖 V3 源码树（本仓库），参数取 `DefaultConfig` 实际生效值。  
> **姊妹篇**：访存侧详见《LSQ 功能规格说明》（`xiangshan-lsq-spec.md`）；发射队列侧详见《IQ 功能规格说明》（`xiangshan-iq-spec.md`）。本文 §6 展开 Dispatch→IQ 的交互，§7 展开 Rename/Dispatch→LSQ 的交互，与两篇规格互引。  
> **术语约定**：「宏指令」指译码输出的一条指令（向量指令可能已拆成多个 uop）；`uop` / 「uop」指重命名处理的基本单元；「组」指同一拍进入 RenameWidth 个槽位的 uop 集合；模块名与信号名保留英文原名。文中所有行号基于本仓库当前源码。

---

## 1. 设计目标与范围

### 1.1 重命名与分发的作用

> **概览**：重命名（Rename）解决**假依赖**：把架构寄存器（x5、f3、v7…）翻译成物理寄存器（p123…），每条写寄存器的指令领一个全新的物理寄存器，从而让相邻指令不再互相卡住。分发（Dispatch）做**分诊**：查一查每条指令的源操作数现在是否已经就绪（BusyTable），决定它该进哪个发射队列，然后连人带票（robIdx、lqIdx/sqIdx、源状态）一起送过去——队满了就在这里排队等，不挤占后面的窗口。这一级还是全处理器的「资源分配总台」：物理寄存器、ROB 表项、LQ/SQ 槽位都在这里预分配，所以任何一种资源短缺都会在这里变成流水线停顿。

两级必须同时满足：

1. **正确性**：RAT 的推测态与架构态分离，重定向后能恢复；所有分配（pdest / robIdx / lsqIdx）必须可撤销（flush）或可回收（walk）。
2. **高效**：同一组内的 RAW 依赖走 0 拍旁路（组内 psrc := 前序 pdest）；Move 消除；ROB 压缩（多宏指令折叠进一个 ROB 表项）；IQ 负载均衡把 ALU 类指令摊到 6 个 IQ。

### 1.2 覆盖范围

| 模块 | 文件 | 本文 |
| --- | --- | --- |
| `Rename`（含 4 × `StdFreeList` + `RenameTableWrapper`） | `backend/rename/Rename.scala` 等 | §4 |
| `CompressUnit` / `SnapshotGenerator` | `backend/rename/CompressUnit.scala`, `Snapshot.scala` | §4.4, §4.6 |
| `Dispatch`（含 5 张 BusyTable + `RegCacheTagTable`） | `backend/dispatch/Dispatch.scala` | §5 |
| `LsqEnqCtrl`（LQ/SQ 指针预分配器，物理上位于 CtrlBlock） | `mem/lsqueue/LSQWrapper.scala:351-512` | §7 |
| 译码（`DecodeStage`）、ROB 本体、RAB、LFST/SSIT 内部 | `backend/vector/Decoder/`, `backend/rob/`, `mem/mdp/` | 只述接口（§3、§8、§5.4） |

### 1.3 顶层位置

`CtrlBlock`（`backend/CtrlBlock.scala:113-123`）持有 dispatch、decode（向量 `DecodeStage`）、fusionDecoder、rename、redirectGen、lsqEnqCtrl、pcMem、rob、memCtrl（MDP：SSIT + LFST）：

```
前端 (IFU) ──mop──▶ DecodeStage（向量宏指令拆 1/2/4/8 uop）
                        │  (读 RAT 地址在本级发出)
                        ▼
                 decodePipeRename 寄存 ──▶ FusionDecoder（相邻配对融合）
                        │
                        ▼
                    Rename ◀── rabCommits/vlCommits（ROB 提交/走线）
                    │  │  └─ toLsqEnqCtrl（LQ/SQ 指针预分配, §7.2）
                    │  └─ snpt 快照端口（RAT/Freelist/ROB/RAB 共享, §4.6）
                    ▼
                 renamePipeDispatch 寄存（PipeGroupConnect, flush 即清）
                        │
                        ▼
                    Dispatch ◀── wakeUpInt/wakeUpFp/wakeUpVec（发射级唤醒, §5.2）
                    │  │  └─ lfst ↔ memCtrl(LFST)（§5.4）
                    │  ├─ enqRob → 寄存一拍 → rob.io.enq（§8.1）
                    │  └─ toIssueQueues → CtrlBlock.toIssueBlock → 三调度器 Region（§6）
                    ▼
                  （uop 数据面继续流向 IQ；LQ/SQ 控制面经 io.toMem.lsqEnqIO 直达 MemBlock, §7.4）
```

---

## 2. 关键结构参数（DefaultConfig）

### 2.1 宽度与容量

| 项目 | 值 | 参数 / 出处 |
| --- | --- | --- |
| 译码 / 重命名 / 提交宽度 | 8 / 8 / 8 | `DecodeWidth` / `RenameWidth` / `CommitWidth`（`Parameters.scala:81-86`） |
| RAB 宽度 / 容量 | 8 / 352 | `RabCommitWidth` / `RabSize`（= RobSize 352） |
| 向量单宏指令最大 uop 数 | 8 | `MaxUopSize` |
| ROB 入队缓冲 | ROB 满判定保留 `RenameWidth`（判满用 `2×RenameWidth` 给 dispatch 视角） | `Rob.scala:968-972` |
| 重命名快照数 | 4（默认启用） | `EnableRenameSnapshot=true`, `RenameSnapshotNum=4`（`Parameters.scala:87-88`） |
| MDP | SSIT 1024 项 / LFST 64 组，StoreSet 默认启用 | LSQ 规格 §11.1 |

### 2.2 寄存器堆与空闲表

| 寄存器堆 | 架构寄存器数 | 物理寄存器数 | 空闲表容量（= 物理 − 架构） | 初始可分配起始 |
| --- | --- | --- | --- | --- |
| int | 32（`IntLogicRegs`） | 224（4 bank） | **223**（`IntPhyRegs − 1`，p0 永不分配） | 1 |
| fp | 32 | 256 | 224 | 32 |
| vec (vp) | 47（`VecStdLogicRegs`=32 + `VecInnerLogicRegs`=15，`Parameters.scala:92-97,321`） | 128 | 81 | 47 |
| vl | 1 | 32 | 31 | 1 |

- 四张空闲表都是 `StdFreeList`（环形队列式，`rename/freelist/StdFreeList.scala`）：`headPtr`（分配）/`tailPtr`（释放回收）/`archHeadPtr`（架构态）三指针。**int 表例外**：`checkArchFreeListFull = false`（`Rename.scala:117`）——因为 Move 消除会绕过分配，架构空闲表不再恒满。
- `canAllocate = GatedValidRegNext(空闲数 ≥ RenameWidth)`——**提前一拍**判决（`StdFreeList.scala:65`）。
- int 表分配请求剔除 Move（`Rename.scala:459`）；Move 的 pdest 直接取 psrc（`Rename.scala:736`），不占物理寄存器。

### 2.3 RAT 与 BusyTable 端口

| 表 | 读端口（每 uop） | 写端口 |
| --- | --- | --- |
| intRAT | 2（rs1/rs2） | spec 8（rename + walk 复用）+ arch 8（commit） |
| fpRAT | 3（fs1/fs2/old_vd） | 同上 |
| vecRAT | 3（vs1/vs2/old_vd） | 同上 |
| vlRAT | 1（vl，恒地址 0） | 同上 |

Dispatch 侧 5 张 BusyTable 的读端口数 = `numRegSrcX × RenameWidth`（`Dispatch.scala:237-241`）：`numRegSrcInt = 2`（ALU/BJU/Div 各 2 int 源；STD 的 1 int 源因复用 STA 的 src(1) 而额外 +1，恰好持平）、`numRegSrcFp = 3`（Fmul 覆盖 FMA 类，3 个 fp 源）、`numRegSrcVf = 3`（vs1/vs2/旧 vd）、`numRegSrcV0 = numRegSrcVl = 1`。即 int 16、fp 24、vp 24、v0 8、vl 8 个读口。

### 2.4 LSQ 分配带宽

| 项目 | 值 | 出处 |
| --- | --- | --- |
| LSQ 入队槽位 | `LSQEnqWidth = RenameWidth` = 8 | `Parameters.scala:781` |
| Load 子带宽 | `LSQLdEnqWidth = min(8, numLoadDp=6)` = **6**（3 个 LDU IQ × numEnq 2） | `Parameters.scala:782`, `BackendParams.scala:146` |
| Store/AMO 子带宽 | `LSQStEnqWidth = min(8, numStoreDp=4)` = **4**（2 个 STA IQ × 2） | `Parameters.scala:783`, `BackendParams.scala:148` |
| LQ / SQ 容量 | VLQ 120 / VSQ 128（64 物理 ×2） | LSQ 规格 §3.1 |

---

## 3. 流水线位置与各级职责

### 3.1 概览：一条 uop 从译码到 ROB

> **概览**：一条指令的「入伙」要过四道登记。**译码**把向量宏指令拆成 uop 并发出 RAT 读地址；**重命名**把逻辑寄存器号换成物理号、领新 pdest、分配 robIdx 和 LQ/SQ 槽位；**分发**查 BusyTable 决定源是否就绪、选目标 IQ，并正式发起 ROB 入队。四道登记任何一道缺资源，整组就在当前级停住（各资源判决都是提前一拍的 `canXxx`，所以停顿信号比资源真正耗尽早一拍出现）。

| 级 | 寄存点 | 内容 |
| --- | --- | --- |
| decode buffer | `decodeBufBits/Valid` 寄存器组 | 前端 → 译码的缓冲（`CtrlBlock.scala:503-590`） |
| decode → rename | `decodePipeRename`（`PipelineConnect`） | uop；RAT 读地址已在本级发出（`CtrlBlock.scala:592-616`） |
| rename → dispatch | `renamePipeDispatch`（`PipeGroupConnect`） | 完成重命名的 uop |
| dispatch → ROB | CtrlBlock 内 `RegNext` | `EnqRobUop`（`CtrlBlock.scala:795-805`） |

**Kill 规则**：`s1_s3_redirect`（ROB 冲刷或 RedirectGenerator，`CtrlBlock.scala:127-152`）同拍清除 decode buffer、decode→rename、rename→dispatch 两级寄存、rename 内推测写、dispatch 的 ROB 入队寄存（`CtrlBlock.scala:796-798`）与 LSQ 入队请求（§7.6）。s2_s4 重定向只杀数据通路侧，不再杀前端。

---

## 4. 重命名（Rename）

### 4.1 四套 RAT（`RenameTable.scala`）

- 每套 `RenameTable` 含 **spec_table（推测态）与 arch_table（架构态）**两份平面寄存器阵列，加上 `old_pdest/need_free` 回收寄存器（`:108-109`）。
- **时序约定**（`:111-115` 注释）：读地址 T0 打入、数据 T0 读出（`t1_raddr = RegEnable(addr, !hold)`，配 `hold` 保持）；T0 的写 T1 生效；T0 写 T1 经 bypass 直达读端（`t0_bypass/t1_bypass`，`:142-145`）——同组先写后读的依赖由此补齐。RAT 读地址由译码级输出发出（`CtrlBlock.scala:592-616`），rename 拍取数。
- vlRAT 只有一个表项（地址恒 0）；vsetvl 类指令同时写 intRAT（rd）与 vlRAT（`Rename.scala:814-816`）。
- 提交时 `archWritePorts` 写 arch_table；**走线（walk）时 `specWritePorts` 重放 (ldest, pdest)**（`RenameTableWrapper.scala:259-271`）；redirect 时 spec_table 整表恢复：优先快照 `snapshots(snptSelect)`，否则 arch_table（`:128-138`）。
- `old_pdest`：commit 后 RAT 查旧映射；`need_free = arch_table 中再无他人指向 old_pdest && 组内无重复`（`:159-166`）。int 的回收经 `RegNext` 送回 intFreeList（`Rename.scala:819-820`，注释：这些寄存器下一拍不会被使用，因为 `canAllocate` 只在空闲数 > RenameWidth 时有效）。

### 4.2 分配就绪与跨表耦合

```scala
canOut = dispatchCanAcc && intFL.canAllocate && fpFL.canAllocate
         && vecFL.canAllocate && vlFL.canAllocate
         && !rabCommits.isWalk && !vlCommits.isWalk && toLsqEnqCtrl.canAccept   // Rename.scala:290
```

四张空闲表的 `doAllocate` **互相耦合**（`Rename.scala:284-287`）：任一表分配的前提是其余三表均可分配、dispatch 可收、LsqEnqCtrl 可收——保证一条 uop 不会在一个堆里领到 pdest 而在另一个堆里饿死。走线期间 `doAllocate` 恒真（walkReq 走同一分配口恢复 headPtr）。

### 4.3 组内旁路与特殊改写（`Rename.scala:659-752`）

| 机制 | 规则 | 位置 |
| --- | --- | --- |
| 组内 RAW 旁路 | `psrc(j) := 前序 uop 的 pdest`（`bypassCond(srcIdx)(i)`：`lsrc == ldest && 写同类寄存器`） | `:716-727` |
| Move 消除 | `pdest := psrcIntForMove`（int 源 0 的映射），不占新 pdest，不入 IQ | `:680, 736` |
| LUI | `psrc(0) := 0` | `:549, 771-773` |
| JAL/JALR 跨拍链接 | link uop 在组尾时捕获其 `psrc(0)` 到 `linkPsrc0Reg`，下拍组首的 jr uop 使用（避免 RAT 已被 link 改写而读错） | `:415-419, 545-552, 754-762` |
| link→jr 假依赖屏蔽 | link 的 pdest 不得旁路给 jr 的 psrc(0)（`linkToJrFalseDep`） | `:705-709` |
| fused_lui_load | LUI+Load 相邻且目标=基址时，Load 的 src(0) 改为立即数（`srcType := imm`，imm 打包两个立即数）——这是 IQ 侧 `deqImmTypesMaxLen=32` 的原因（IQ 规格 §4.7） | `:739-751` |
| fence | `imm := Cat(lsrc(1), lsrc(0))`（源码注释自称 dirty code） | `:554-557` |
| AMO | 不参与 LSQ 预分配（`port.valid &&= !isAMOVec`，`:372`） | §7.7 |

### 4.4 ROB 压缩（CompressUnit）

`CompressUnit`（`CompressUnit.scala`）把相邻可压缩宏指令折叠为一个 ROB 表项（CROB，Latorre et al.）：

- 输入 `canRobCompress`（译码标注）+ 无异常 + 非 dmode；输出 `needRobFlags / instrSizes / masks`（表驱动译码，`DecodeLogic` + Espresso 最小化）。
- **融合对强制压缩**（`isFusion` 覆盖 `robCompressEn`，`Rename.scala:315`）；跨 FTQ 边界的对（`oddFtqVec`）不压缩。
- 被折叠组的**最后一个** uop 持 `needRobFlag`；组内共享 `ftqPtr/isRVC/commitType`，`numWB` 合计（Move/fusion 不计入 WB 数，`Rename.scala:468-488`）。
- singleStep 期间禁用压缩（`:313`）。

### 4.5 robIdx 分配

`robIdxHead` 寄存器（`Rename.scala:322-330`）：redirect → `redirect.robIdx`（`flushItself` 时下拍 +1）；正常推进 → `+ validCount`（本拍 `lastUop && needRobFlag` 的数量）。每 uop 的 `robIdx = robIdxHead + 组内前序宏指令数`（`:465`）——**一宏指令一个 robIdx**，向量多 uop 共享。

### 4.6 快照（Snapshots）

- **生成**：rename 出口处，条件 = `EnableRenameSnapshot && notInSameSnpt && !lastCycleCreateSnpt && firstUop` 且 uop 为 **jump 类**（`Rename.scala:764-771`）；相邻快照最小间距 `RobCommitWidth × 4 = 32`。
- **存储**：四处各存一份——ROB（walk 起点选择）、RAB、4 张 freelist（`headPtr` 快照，`BaseFreeList.scala:75-86`）、4 张 RAT（`spec_table` 全量快照，`RenameTable.scala:124`）。CtrlBlock 的 `SnapshotGenerator` 另存 `CFIRobIdx` 列表用于管理（入队于 rename.fire，提交快照 robIdx 时出队，redirect 时冲掉 ≥ 该 robIdx 的快照并选最新可用者，`CtrlBlock.scala:622-657`）。
- **恢复**：redirect 下一拍 `lastCycleSnpt.useSnpt` 决定 RAT/freelist 恢复到快照还是 arch 态；`redirectedHeadPtr = 快照 + PopCount(walkReq)`（freelist 恢复与 walk 重放叠加，`BaseFreeList.scala:68-86`）。

### 4.7 提交与走线（walk）

- **提交**：ROB 的 `rabCommits.isCommit` → RAT arch 写 + freelist `archAlloc`（推进 archHeadPtr）+ 旧 pdest 回收；`vlCommits` 单独驱动 vlRAT/vlFreeList（`Rename.scala:141-175`）。
- **走线**：ROB 进入 walk 后逐条发 `rabCommits.walkValid`；rename 侧把它当作**分配**送进 freelist（`walkReq`，恢复 headPtr），同时把 (ldest, pdest) 写回 spec_table——即「重放历史映射直到回到错误点之前的状态」。走线期间 `canOut = false`，整个 rename/dispatch 停摆。
- **special walk**：redirect 时无可用快照的场景，RAB 把待提交表项转成 `isCommit && isWalk` 同时有效，一次性对齐架构态（`Rab.scala:145-150`）。

### 4.8 停顿原因

rename 把停顿/气泡归因后随流水线下传（`PipelineStallReason`）：redirect（ctrl / memvio / other）、recovery walk、空闲表（int/fp/vec/vl/multi）、lsq 恢复、rob-head 等（`Rename.scala:889-987, 1009-1026`；优先级 walk > dispatch > intFL > fpFL > vecFL > vlFL > lsq）。

---

## 5. 分发（Dispatch）

### 5.1 输入输出总览

| 方向 | 端口 | 语义 |
| --- | --- | --- |
| 入 | `fromRename`（8 × Decoupled） | 重命名后的 uop |
| 入 | `wbPregsInt/Fp/V0/Vl` | 写回置 ready |
| 入 | `wakeUpAll.wakeUpInt` / `wakeUpFp` / `wakeUpVec` | 发射级快速唤醒（置 ready） |
| 入 | `og0Cancel` / `ldCancel` | 撤销错误唤醒 |
| 入 | `IQValidNumVec`（每 EXU） | 各 IQ 占用数反馈（§6.6） |
| 入 | `fromLsqEnqCtrl.lsqHeadPtr` / `toLsqEnqCtrl.lsqEnqIO` | LSQ 队头指针 / 入队请求（§7） |
| 入 | `lfst.resp` | LFST 预测结果（§5.4） |
| 入 | `redirect` / `singleStep` | 冲刷 / 单步 |
| 出 | `toIssueQueues`（`IQEnqSum` = 15 × Decoupled） | 13 个 IQ（STD/VSTD 除外）× numEnq 2（§6） |
| 出 | `enqRob`（RobEnqIO） | ROB 入队（§8.1） |
| 出 | `lfst.req` | LFST 登记 store |

### 5.2 BusyTable：源就绪状态（`rename/BusyTable.scala`）

- 表体：每物理寄存器 1 bit busy（`table`，仅被触碰的项更新，`:144-146`）。int 表 p0 恒 ready（`:154-157`）。
- **置 busy**：rename 分配（`allocPregs`，来自 Dispatch 的 `fromRename.valid && rfWen && !isMove` 等，`Dispatch.scala:248-256`）；int/fp 表还接收 `ldCancelMask`（§5.2 末）。
- **置 ready**：写回（`wbPregs`，int 表的数据源合并了数据通路 EXU 与 mem 写回，`Region.scala:457`）；快速唤醒 `wakeUpInt/wakeUpFp`。
- **唤醒过滤**（`:80-87`）：int 表只收「写 int 且（含 Load 或 ALU）」的 EXU 唤醒；fp 表收「写 fp 且非 int EXU」；**vl 表完全不收快速唤醒**（ldCancel 未接入 vl 表，避免 vsetvli 错唤醒，`:84-85`）；v0/vl 的唤醒口在 Dispatch 被绑 0（`Dispatch.scala:285-288, 301-304`）。
- 唤醒资格：`valid && 对应 Wen && !LoadShouldCancel(dep) && !(is0Lat && og0Cancel)`（`:113-116`）——错误唤醒在写表前被过滤。
- **读旁路**：`readBypass` = 本拍 `allocPregs` 命中 → resp 强制 ready（`:164-168`）——组内 RAW（重命名旁路已改 psrc）在分发拍直接判 ready，实现 0 拍依赖。**本拍到达的唤醒不做读旁路**：该源以 busy 进入 IQ，由 IQ 侧唤醒逻辑补齐（IQ 规格 §4.1 入队窗口设计正为此）。
- **loadDependency 倒计时**（`:88-133`）：每物理寄存器 × 每 LDU 流水线一个 2 bit 倒计时。load 类唤醒置 `1.U` 于自身 LDU 位；非 load 唤醒继承生产者的倒计时 `<< 1`；此后每拍 `<< 1`；读出时不移位（由消费端再移）。该值随 uop 进入 IQ 成为 ldCancel 撤销链的起点（IQ 规格 §5.4）。
- vp 表（`vector/BusyTable.scala`）是简化版：alloc 置 busy、唤醒清 busy，无 wbPregs/ldCancel；同样有 alloc 读旁路。

### 5.3 `allSrcState` 矩阵与旧 vd 消除（`Dispatch.scala:359-405`）

- `allSrcState(uop)(src)(regType)` = `读使能 && 读响应 || 立即数`——立即数源恒 ready；v0/vl 源单独一张（`!v0Ren/vlRen` 时恒 ready）。
- **分发侧旧 vd 消除**：`ignoreOldVdVec = vl 就绪 && (ignoreTail || ignoreWhole) && !isStore`（`:386-405`），条件与 IQ 侧 `ignoreOldVd` 相同（IQ 规格 §5.6）但**数据源不同**：这里读 `VlBusyTable` 的 `vlmaxTable`（vl 值是否 vlmax，仅 int 调度器 vl 写回可更新，`BusyTable.scala:186-223`）。消除生效时把该源 `srcType` 改写为 `SrcType.no`（`:599-603`）。与 IQ 侧互补：分发侧处理「vl 在分发拍已就绪」的指令，IQ 侧处理「vl 在驻留期间才写回」的指令。

### 5.4 MDP 合并（Store Sets）

- SSIT / waittable 的读结果在 rename 已并入 uop（`storeSetHit/ssid/loadWaitStrict/loadWaitBit`，`Rename.scala:427-435`，CtrlBlock.scala:743-750）。
- Dispatch 再用 **LFST** 修正（`Dispatch.scala:775-789`）：store（`storeSetHit`）发射前登记 `lfst.req`（ssid、sqIdx）；load 的 `loadWaitBit := LFST.resp.shouldWait`、`waitSqIdx := LFST.resp.sqIdx`（`StoreSetEnable` 时覆盖 waittable 结果）。LFST 位于 CtrlBlock 的 `memCtrl`（`CtrlBlock.scala:733`），其 store 侧由 STA 单元发射时更新（IQ 规格 §6.6）。这些标记随 uop 一路带到 LoadUnit 的 store-wait 检查（LSQ 规格 §11.1）。

### 5.5 RegCacheTagTable（`regcache/RegCacheTagTable.scala`）

- Dispatch 持有 Int / Mem 两张标签表（`RegCacheIdxWidth` 最高位区分区域，`:44-48`）。每行 = {valid, tag=pdest, loadDependency}。
- 读（仅 int 源，`Dispatch.scala:351-356`）：`tag := psrc` 相联匹配 → `useRegCache / regCacheIdx` 写入 uop；本拍 rename 分配同 pdest 则失效（`matchAlloc`）。
- 写：来自 `wakeUpInt` 中「`needWriteRegCache` 的 EXU」的唤醒，行号 `rcDest` 由发射级的 RegCache 替换逻辑产生（经 IQ 的 `replaceRCIdx` 附在唤醒上，IQ 规格 §5.8；数据阵列在 int DataPath）。
- 失效：load 取消 / og0 取消 / 被新唤醒替换（`:87-109`）。无需随 walk 恢复（有效性绑定在物理寄存器上）。

### 5.6 singleStep（`Dispatch.scala:408-431, 790-791`）

两态状态机保证 dret 后只有**下一条**指令获得 singleStep 异常：发射组首条指令进入 ROB 时记录 `robidxStepHold`，此后 `robIdx ≠ robidxCanCommitStepping` 的 uop 被打上 singleStep 异常且**不进 IQ**（`fromRenameUpdate.valid` 屏蔽，`:596`）。融合在 singleStep 期间被禁用（CtrlBlock 级）。

### 5.7 停顿 / 气泡与 TopDown

- **组内顺序约束**（`:853-886`）：`thisCanActualOut = !blockedByWaitForward && notBlockedByPrevious && enqRob.canAccept`。`waitForward`（fence 类：仅当 ROB 已排空且自己是组内最老时才放行）阻塞自身及其后；`blockBackward`（CSR 等特殊指令）阻塞其后所有 uop。
- 停顿归因（`stall_cycle_*` / TopDown）：ROB 满（`RobStall`）、LQ/SQ 满（`LqStall/SqStall`，经 `allowDispatch`）、IQ 满（按 FU 类型细分 `IntIQFullStallAlu` 等）、均衡策略停顿（`BalanceDispatchPolicyStall*`）、带宽气泡（`Load/StoreDispatchPolicyStall`）、特殊指令（`SpecialInsts`）。IQ 侧归因明细见 `Dispatch.scala:933-1090`（源码注释自认按 FuType 统计有归因误差）。

---

## 6. 分发与 IQ 的交互

（IQ 侧的接收逻辑见 IQ 规格 §4.2；本节是 Dispatch 视角。）

### 6.0 交互信号总览

| 信号 | 方向 | 说明 |
| --- | --- | --- |
| `toIssueQueues`（15 口） | Dispatch → IQ | 13 IQ × 2 enq；`DispatchOutUop` 含全部发射所需字段 |
| `toIssueQueues(*).ready` | IQ → Dispatch | IQ `enq.ready`（提前一拍预测，IQ 规格 §4.2） |
| `IQValidNumVec`（26） | IQ → Dispatch | 每出队端口的 `validCntDeqVec`（均衡用，§6.6） |
| `wakeUpInt`（经 CtrlBlock 转发） | intRegion → Dispatch | IQ 唤醒直通 BusyTable / RegCacheTagTable（§5.2、§5.5） |
| `og0Cancel` / `ldCancel` | 数据通路 / MemBlock → Dispatch | BusyTable 唤醒过滤 + loadDependency 失效 |

### 6.1 路由：FuType → IQ

- 构建期静态算出 `fuMapIQIdx`（每个 FU → 含它的 IQ 集合，`Dispatch.scala:65-83`）。映射唯一的 FU（CSR/Div/Fence/Link/I2f/Bku/VSet、FEX 系列、VFEX 系列…）走 `needSingleIQ` 固定 one-hot 路由；**{Alu}、{Mul}、{Brh,NJmp}、{Ldu}、{Sta,Mou} 五组属于 `needMultiExu`**（FU 按「所属 EXU 集合相同」分组，组内每个 FU 都映射到 >1 个 IQ）——即 ALU 类在 6 个 IQ、Load 在 3 个 LDU IQ、Store 在 2 个 STA IQ 之间**都做负载均衡**。

### 6.2 负载均衡算法（`Dispatch.scala:433-515`）

1. **占用估计提前一拍**：`issueQueueCountReg = IQValidNumVec + 本拍将入队的 uop 数`（`needAppendIQValidNumVec` 按 `uopSelIQ && fuType 匹配 && fire` 统计后再 RegNext）；再加本拍 `needAppend` 得 `issueQueueCountAddEnq`。
2. **排序网络**：候选 IQ 两两比较构造 `compareMatrix`，`IQSort` 寄存器保存全序；每 3 个 IQ 一段增量更新（`updateInterval=3`），平衡时序与新鲜度。
3. **选择**：组内第 i 条多目标 uop 取当前排序的第 (i mod iqNum) 小者（`minIQSel`）——同组同类 uop 天然摊开。
4. **选择结果寄存**（`uopSelIQ`，三态更新 `:562-580`）：`toRenameAllFire`（整组放行）时用 `renameIn`（上一拍视图）重算；部分阻塞且开启均衡时按 `fromRename` 重算；fire 后清零。

### 6.3 端口提取（`Dispatch.scala:581-653`）

`uopSelIQMatrix(i)(iq)` = 前 i+1 条 uop 中分给 iq 的累计数。每 IQ 的第 k 个入队端口取「累计数 == k+1」的 uop（`oh = uopSelIQMatrix.map(_(iqidx)).map(_ === (k+1).U)`，`PriorityMux` 提取）——**同一 IQ 内 uop 保持程序序入队**。每端口再按该 IQ 的 FU 源类型重滤 `srcState`（`thisSrcHasInt/Fp/Vec`；STA IQ 的 src(1)/src(2) 分别强制纳入 int/vec 判定以供 STD/VSTD 复用，`maskForStd/maskForVStd`，`:622-634`）。

### 6.4 背压与不进 IQ 的 uop

- `uopBlockMatrixForAssign`（`:643-649`）：对每条 uop 的目标 IQ，若首入队口 ready 则「累计序 > numEnq(=2)」阻塞，否则「累计序 > 0」即阻塞——即 IQ 至少要 2 个空位才放行成对入队。
- 完整放行条件（`:595-597`）：`allowDispatch(LSQ 空间, §7.3) && !uopBlockByIQ && thisCanActualOut(ROB/顺序) && !lsqRecoverStall`。
- **Move 与异常 uop 不进 IQ**（`fromRenameUpdate.valid` 额外剔除 `isMove/hasException/singleStep`），但照常进入 ROB（`:893`）——Move 无需执行，异常 uop 在 ROB 提交时冲刷。

### 6.5 IQ 容量反馈

`IQValidNumVec` 由 Region 转发各 IQ 的 `validCntDeqVec`（IQ 规格 §3.3/§4.2：占用数 − 已发射数 − 即将完成数，`EnableDispatchIQBalanceOpt` 专用口径）。Dispatch 仅用于均衡与停顿归因（`issueQueueSizeVec = numEntries − numEnq`，`:954-958`），**不用于背压**——背压只信 IQ 的 `ready`。

---

## 7. 分发与 LSQ 的交互

### 7.0 交互信号总览

| 信号 | 方向 | 生产者 → 消费者 | 说明 |
| --- | --- | --- | --- |
| `LsqPtrPreCalculateIO`（req/respStartPtr/respEndPtr/canAccept） | rename ↔ LsqEnqCtrl | Rename → CtrlBlock.lsqEnqCtrl | 预分配 `[start, end)` 指针（§7.2） |
| `lsqEnqIO`（needAlloc/req/iqAccept） | Dispatch → LsqEnqCtrl | Dispatch | 入队请求与 IQ 接受确认（§7.3） |
| `lsqHeadPtr`（LSIdx） | LsqEnqCtrl → Dispatch | — | 满/空校验基准（§7.3） |
| `recoverStall` / `canAccept` | LsqEnqCtrl → Dispatch / Rename | — | 恢复期停摆（§7.6） |
| `enqLsq`（再寄一拍） | LsqEnqCtrl → MemBlock.LsqWrapper | — | 控制面入队（§7.4） |
| `lqRedirectPtr` / `sqRedirectPtr` | VLQ / VSQ → LsqEnqCtrl | — | 重定向后权威指针回填（§7.6） |
| `lqStall/sqStall`、`lqCanAccept/sqCanAccept` | LsqWrapper →（CtrlBlock） | 调试 / **未使用**（`CtrlBlock.scala:1066-1067`） | §9 |

### 7.1 LsqEnqCtrl：单调指针分配器（`LSQWrapper.scala:351-512`）

- **没有 lqIdx/sqIdx 空闲表**。`LsqEnqCtrl`（例化于 `CtrlBlock.scala:119`）维护推测尾指针 `lqTailPtr/sqTailPtr` 与提交头指针 `lqHeadPtr/sqHeadPtr`：rename 每收一组 load/store 就把尾指针按 `numLsElem` 累加推进；提交侧由 `lqDeq`（VLQ 提交数）/ `sqDeq`（物理 SQ 写 Sbuffer 数）推进头指针。索引复用 = 指针回绕，撤销 = 指针回滚。
- 每拍为 8 个槽位计算**累积偏移**的 `respStartPtr/respEndPtr`：第 i 条的 start = 前序 load/store 的 end（「last's end is next's start」，`LSQWrapper.scala:444-445`）。AMO 槽位不参与（rename 请求已排除）。
- `canAccept` 只反映「不在恢复态」（`state === State.idle`，`:449`）——**队列满不在此判定**，见 §7.5。

### 7.2 rename 阶段预分配（`Rename.scala:370-385`）

rename 在出口对每条 load/store 发 `req{valid, num=numLsElem, fuType}`（`valid = out.valid && out.head.ready && !isAMO`），取回 `lsqIdxStart/lsqIdxEnd` 写入 uop。此分配是**推测的**：尾指针只有在 rename 真正放行该拍（`dispatchCanAcc` 进了 `doAllocate` 链）才推进；redirect 后尾指针停在原地等待 LSQ 权威指针回填（§7.6）。

### 7.3 dispatch 阶段校验与入队请求（`Dispatch.scala:684-748`）

- `lqIdx/sqIdx := lsqIdxStart`（`:686-687`）随 uop 走数据面（经 IQ 到达 LoadUnit/StoreUnit）。
- **满校验**（`:711-728`）：store 判 `sqIdxEnd > sqHeadPtr`、load 判 `lqIdxEnd > lqHeadPtr`（头指针来自 `fromLsqEnqCtrl.lsqHeadPtr`），且 `allowDispatchPrevious` 链式传播——组内任一条放不下，其后全部放不下。AMO 恒放行。
- **入队请求**（`enqLsqIO`，8 槽）：`needAlloc`：store=2（占 SQ）、load=1（占 LQ）、其他 0；`req.valid = fromRename.fire && !isAMO`，载荷 = uop（robIdx、uopIdx、numLsElem 等）+ Start/End 指针；`iqAccept(i) = !valid || fire`——**只有被 IQ 接受的 uop 才真正在 LSQ 登记**（若分发被 IQ 背压挡住，`iqAccept=0` 抑制该槽入队）。

### 7.4 控制面管线：到 VLQ / VSQ

```
Dispatch.enqLsqIO ─▶ CtrlBlock(lsqEnqCtrl.io.enqLsq) ──RegNext──▶ io.toMem.lsqEnqIO
   ─▶ MemBlock.ooo_to_mem.enqLsq ─▶ LsqWrapper（按 needAlloc 拆 LQ/SQ 请求, LSQWrapper.scala:180-201）
        ├─ LoadQueue（VLQ）: 写 [lqIdx, lqIdx+numLsElem) 的表项, 校验 enqPtr 一致
        └─ StoreQueue（VSQ）: 记 robIdx/uopIdx/reqNum, resp.physicalQueuePtr = reqStartPtr.sqIdx
```

与 uop 数据面的关系：**控制面登记先行**（dispatch fire 后 2 拍内到达 VLQ/VSQ），uop 本体随后经 dispatch→IQ→og0→og1→toMem 到达 LoadUnit/StoreUnit；LoadUnit 执行时以 lqIdx 查 LSQ 状态（LSQ 规格 §5）。表项内容（地址、数据、状态）由执行单元回填。

### 7.5 满、背压与「ROB 有空但 LQ/SQ 满」

- LQ/SQ 满在 **dispatch 拍**由 §7.3 的指针比较判定（VLQ/VSQ 自己的 `lqCanAccept/sqCanAccept` 不参与此判定，见 §9）。由于 `allowDispatch` 是逐槽链式的，LQ 满时同组的 load 及其后所有 uop 都停在 dispatch，`fromRename.ready` 拉低反压 rename——**uop 不会越过分发点去挤 IQ**。
- 因此「ROB 有空但 SQ 满」时，store 停在 dispatch 等待 sqHeadPtr 前进（提交释放），重命名继续推测推进 LSQ 尾指针，直到推测窗口触及上限由校验拦下。
- LSQ 子带宽独立校验：单拍 load 数 > 6 或 store+AMO 数 > 4 时由 `loadBlockVec/storeAMOBlockVec` 记录（仅调试归因，`Dispatch.scala:690-692`）。

### 7.6 重定向恢复

- `s1_s3_redirect` → `LsqEnqCtrl` 进入 `waitLsqRecover`：`fromRename.canAccept` 拉低（rename 停止预分配），`recoverStall` 拉低 dispatch 放行。
- 权威指针回填：VLQ 按 robIdx 撤销误分配、回滚 enqPtr，3 拍恢复并发出 `lqRedirectPtr`（`VirtualLoadQueue.scala:94-157`）；VSQ 走完整 release→walk 状态机（P0 撤销 → P1 回滚 → P2 计算物理尾 → P3 发 `redirectPtr`，时间线注释 `VirtualStoreQueue.scala:333-361`）。两者约 4 拍后到达 `LsqEnqCtrl` 覆盖推测尾指针，恢复 idle。
- 分发拍已在途的入队请求被 redirect 屏蔽（`LSQWrapper.scala:499`）；`XSError` 保证恢复指针不会越过 headPtr。

### 7.7 AMO 与 uncache 的例外

- **AMO 不占 LQ/SQ**：rename 预分配排除（`!isAMOVec`）、dispatch `needAlloc=0` 且 `allowDispatch` 恒过、`AtomicsUnit` 直连 STA 发射口执行并直写 ROB（LSQ 规格 §12）。AMOCAS 的 STA 半拍在 dispatch 被 `isDropAmocasSta` 标记、在 Region 入 IQ 时丢弃（IQ 规格 §6.2）。
- **uncache load** 的 `nack_rollback` 不是分配拒绝，而是 LoadQueueUncache 缓冲满时发起的**取指级冲刷重定向**（LSQ 规格 §3.3），与本文的分配路径无关。

---

## 8. 与 ROB 的交互

### 8.1 分发发起入队

- `io.enqRob.req(i).valid := fromRename(i).fire`（`Dispatch.scala:890-895`），CtrlBlock 再寄一拍进 `rob.io.enq`（redirect 屏蔽，`CtrlBlock.scala:795-805`）。**robIdx 已在 rename 分配**，ROB 的 `RobEnqPtrWrapper` 只做指针校验式推进（`Rob.scala:928-933`）。
- 一宏指令一表项：仅 `firstUop` 申请分配，后续 uop 按 robIdx 折叠进已有表项（`uopNum` 倒计时、`realDestSize` 累计，`Rob.scala:1048-1089`）；ROB 压缩组同理由 `needRobFlag` uop 代表。
- **判满**：`allowEnqueue = numValidEntries + dispatchNum ≤ RobSize − RenameWidth`；dispatch 视角 `canAcceptForDispatch ≤ RobSize − 2×RenameWidth`（`Rob.scala:968-972`）——保证 dispatch 停顿期间 rename 侧仍可推进一拍。`blockBackward` 之后的 uop 经 `notBlockedByPrevious` 不得出队（§5.7），ROB 入队随之停摆。

### 8.2 RAB（RenameBuffer）与 rabCommits

ROB 表项携带 (ldest, pdest, rfWen/fpWen/vecWen/v0Wen, isMove)，经 `rabCommits`（提交或走线）回送 rename（§4.7）。`vlCommits` 单独走 vl 通道。RAB 满会反压 ROB 入队（`Rab.scala:255-260`）。

### 8.3 快照与 walk 起点

ROB 收到 redirect 时按快照选择 walk 起点（`io.snpt`，`Rob.scala:940-956`）：有可用快照则从快照 robIdx 开始走，否则从 deqPtr 全量走（special walk）。快照的冲刷/选择在 CtrlBlock 的 SnapshotGenerator 统一裁决后分发（§4.6）。

---

## 9. 实现注记与已识别的坑

1. **`CtrlBlock.io.lqCanAccept/sqCanAccept` 声明而未用**（`CtrlBlock.scala:1066-1067`）：VLQ/VSQ 的 canAccept 只作为信息存在，真正的满校验在 dispatch 用指针比较完成。调 LQ/SQ 满停顿问题时应看 `allowDispatch` 与 `lsqHeadPtr`。
2. **`numLsElem` 恒 1**（`Rename.scala:366-368` 注释「will be changed in the future」）：「一条 uop 占多个 LQ/SQ 槽位」的机制只有脚手架（字段、累加逻辑、VLQ/VSQ 计数），当前每 uop 恰占 1 槽。
3. **唤醒不做读旁路**：BusyTable 的 readBypass 只覆盖同拍分配（组内 RAW）；同拍唤醒的源以 busy 进 IQ，靠 IQ 入队窗口（EnqEntry 延迟唤醒）补齐——改唤醒时序时两处必须一起考虑。
4. **RAT 读的 1 拍约定**：读地址提前一拍寄存、数据同拍返回、写数据经 bypass 补 1 拍——`hold` 信号用于流水线停顿时保持读地址。
5. **int 空闲表不检查架构满**（Move 消除副作用）；fp/vec/vl 仍检查（`XSError(!isFull(tailPtr, archHeadPtr))`）。
6. **v0 通道是 TODO**：`psrcV0/pdestV0` 恒 0（`Rename.scala:509, 531`），v0Wen 的读写暂以掩码方式并入 vecRAT 语义。
7. **分配判决全部提前一拍**（freelist `canAllocate`、IQ `enq.ready`）：停顿信号比资源耗尽早 1 拍出现，读波形时按「判决拍 = 使用拍 − 1」对齐。
8. **均衡归因近似**：TopDown 的 IQ 类停顿按 FuType 聚合，共享 IQ 的 FU 可能被误归因（`Dispatch.scala:1058-1064` TODO 注释）。
9. **fused_lui_load 与 fence 的 imm 打包**在 rename 完成（§4.3），IQ/执行侧按约定拆分——改动 imm 位宽时两侧联动。

---

## 附录 A：信号速查表

| 信号 / 概念 | 定义处 | 一句话语义 |
| --- | --- | --- |
| `DecodeOutUop` / `RenameOutUop` / `DispatchOutUop` | `backend/Bundles.scala:230+/430+` | 三级 uop 载荷；Rename 增 psrc/pdest/robIdx/lsqIdxStart/End/snapshot；Dispatch 增 srcState/srcLoadDependency/useRegCache/waitSqIdx |
| `EnqRobUop` | `backend/Bundles.scala:320` | ROB 入队载荷（含 commitType/numWB/fusionNum 等） |
| `RobEnqIO` | `rob/RobBundles.scala:300-308` | canAccept / req / resp（robIdx 校验回显） |
| `RabCommitIO` | `xiangshan/Bundle.scala:364-377` | 提交/走线信息（isCommit/isWalk/valid/ldest/pdest/isMove） |
| `LsqPtrPreCalculateIO` / `LsqEnqIO` | `mem/lsqueue/LSQWrapper.scala:59-83` | 指针预计算与入队请求 |
| `LSIdx` | `xiangshan/Bundle.scala:183-186` | {lqIdx, sqIdx} 对 |
| `DispatchLFSTIO` | `mem/mdp/StoreSet.scala:443` | dispatch→LFST 的 req/resp |
| `BusyTableReadIO` | `rename/BusyTable.scala:30-34` | req → resp + loadDependency |
| `PipelineStallReason` | `backend/PipeGroupConnect.scala:49-108` | 停顿原因随流水下传的框架 |
| `SnapshotPort` | `backend/rename/Snapshot.scala` | 快照入队/出队/冲刷/选择端口 |
| `RatToVecExcpMod` | rename io | walk 时向量旧 vd 的 pdest 回报（供向量异常处理） |

## 附录 B：源码索引

| 主题 | 文件 |
| --- | --- |
| 重命名主体 | `backend/rename/Rename.scala` |
| RAT | `backend/rename/RenameTable.scala`（`RenameTableWrapper` 含 4 表接法） |
| 空闲表 | `backend/rename/freelist/BaseFreeList.scala`, `StdFreeList.scala` |
| 快照 | `backend/rename/Snapshot.scala`；CtrlBlock 侧 `CtrlBlock.scala:622-657` |
| ROB 压缩 / 融合 | `backend/rename/CompressUnit.scala`；`backend/CtrlBlock.scala:671-716` |
| 分发主体 | `backend/dispatch/Dispatch.scala` |
| BusyTable / VlBusyTable | `backend/rename/BusyTable.scala`；vp 表 `backend/vector/BusyTable.scala` |
| RegCacheTagTable | `backend/regcache/RegCacheTagTable.scala` |
| LSQ 指针分配器 | `mem/lsqueue/LSQWrapper.scala:351-512`（`LsqEnqCtrl`） |
| MDP（SSIT/LFST） | `mem/mdp/`；接法 `CtrlBlock.scala:733, 743-750` |
| ROB 入队 / RAB | `backend/rob/Rob.scala`, `RobEnqPtrWrapper.scala`, `Rab.scala` |
| 管线寄存与 kill | `backend/CtrlBlock.scala:479-805` |

## 附录 C：修订记录

| 日期 | 说明 |
| --- | --- |
| 2026-10-05 | 首版：以昆明湖 V3 源码为准提取。覆盖四级流水（decode buffer → rename → dispatch → ROB）、RAT/快照/走线恢复、ROB 压缩与融合、组内旁路与 Move 消除、BusyTable/RegCacheTagTable、单步与停顿归因；Dispatch↔IQ 专章（路由、负载均衡、背压、srcState 重滤）；Rename/Dispatch↔LSQ 专章（LsqEnqCtrl 单调指针分配、预分配-校验-入队-登记四步、重定向恢复、AMO/uncache 例外）。 |
