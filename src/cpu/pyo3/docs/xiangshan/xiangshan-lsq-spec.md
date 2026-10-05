# 香山昆明湖 V3 访存队列（LSQ）功能规格说明

> **文档性质**：本文是**功能规格**（functional spec），描述 LSQ 各子模块的职责、状态、流程与对外接口，不展开电路实现细节。  
> **基线**：昆明湖 V3 源码树（本仓库），参数取 `DefaultConfig` 实际生效值。  
> **与上一版的关系**：上一版由《2025 香山入门指南 · 我在 827 做访存》第七、八章重组而成，描述的是**昆明湖 V2**（提交 `6318236`），且原文两章均标注 WIP。本版改为**以源码为准重新提取**，V2 的概念性论述在仍然成立时予以保留并压缩。两版差异见附录 B，修订记录见附录 C。  
> **术语约定**：文中「更老 / 更年轻」指程序序；「队头」指出队指针所指表项；`sqIdx` / `lqIdx` 为 Store / Load 队列循环索引；模块名与信号名保留英文原名以便对照源码。

---

## 1. 设计目标与范围

### 1.1 LSQ 的作用

LSQ（Load/Store Queue）是访存单元中保证**乱序访存正确且高效**的核心结构，地位类比乱序处理器中的 ROB。它必须同时满足两个目标：

1. **正确性**：在乱序执行下维持 RISC-V RVWMO 内存模型要求的顺序约束。
2. **高效性**：尽可能让 Load 提前执行以掩盖访存延迟，同时避免过度的冲刷与重发。

一个关键的先验约束是：**Store 的撤销是困难的**。Load 出错可以重新执行取得新数据；Store 一旦写入内存系统，数据可能在任意时刻被任意核心或外设读取，无法通过重新执行撤销。因此 Store 必须等到「不再可能出错」——即到达 ROB 队头、进入非推测状态——才允许对核外可见。

### 1.2 覆盖范围

| 指令类别                            | 是否经由 LSQ | 说明                                                |
| ------------------------------- | -------- | ------------------------------------------------- |
| 标量 Load / Store                 | 是        | 主路径                                               |
| 向量 Load / Store                 | 是        | 译码级按 LMUL/EMUL 拆为多条 ≤16 B uop 后与标量同路径（§4.3）；向量 Load 走同一批 LoadUnit（§5.5），向量 Store 数据由 `VStd` 单元写入 SQ（§6.9）；strided/indexed 逐元素迭代与向量异常执行侧**开发中**（§4.3.5） |
| 非对齐（misaligned）Load / Store     | 是        | 硬件在流水线内拆分为头/尾两半，Store 跨页时借助 SQ 的 `UnalignQueue`   |
| 非缓存（NC）/ MMIO Load、Store        | 是        | Load 经 `LoadQueueUncache`，Store 经 SQ 的非缓存出队通路     |
| CMO（CBO clean/flush/inval/zero） | 是        | 由 SQ 出队模块的专用状态机驱动                                 |
| 原子访存（LR/SC、AMO、AMOCAS）          | **否**    | 由独立的 `AtomicsUnit` 处理，**绕过 SQ/LQ 数据通路**，见 §12     |

### 1.3 顶层位置

LSQ 位于 `MemBlock` 内部，通过 `LsqWrapper` 封装，与 LoadUnit / StoreUnit / Sbuffer / DCache / 总线 Uncache 通道并列：

```
MemBlock
├── NewLoadUnit  × 3   (LDU0-2，标量与向量 Load 共用)
├── NewStoreUnit × 2   (STA0-1，Store 地址；兼原子访存地址 MOU)
├── StdExeUnit   × 2   (STD0-1，Store 数据；兼 MOUD)
├── AtomicsUnit  × 1   (原子访存，独立通路)
├── LsqWrapper         ← 本文主体
│   ├── LoadQueue   = VirtualLoadQueue + LoadQueueRAR + LoadQueueRAW
│   │                 + LoadQueueReplay + LoadQueueUncache
│   └── StoreQueue  = VirtualStoreQueue + PhysicalStoreQueue
├── Sbuffer            (Store Buffer，16 行)
├── DCacheWrapper      (含 MainPipe / MissQueue)
├── Uncache            (总线非缓存通道，独立 LazyModule，与 DCacheWrapper 并列)
└── (后端侧) MemCtrl    = SSIT + LFST，访存依赖预测器 MDP
```

> **实现说明**：`HybridUnit` 已从源码移除（仅遗留空文件与 `MemBlock` 中 `require(HyuCnt == 0)` 防护），当前配置下向量 Load 由 `NewLoadUnit` 承担。

---

## 2. 内存序约束与责任划分

RVWMO 的顺序要求可归纳为四条约束。LSQ 按「约束对象」分工：

| 约束      | 定义                                                   | 约束对象  | 由谁保证                                                                                 |
| ------- | ---------------------------------------------------- | ----- | ------------------------------------------------------------------------------------ |
| **WAR** | 新的 Store 不能越过存在依赖的老的 Load                            | Store | StoreQueue：Store 仅在 `committed`（ROB 队头预提交或已退休）后才对核外可见；前递遇到歧义时判定失败并让 Load 重发          |
| **WAW** | 新的 Store 不能越过同地址的老的 Store                            | Store | StoreQueue：出队严格按程序序从队头进行；Sbuffer 按到达序合并同一 Cache Line；前递始终返回**最年轻**的匹配 Store          |
| **RAW** | 新的 Load 不能越过存在依赖的老的 Store                            | Load  | 两级：`LoadQueueRAW`（已执行完的 Load，事后检出则 Nuke 重取）＋ LoadUnit 流水线内的即时检查（Store 地址同拍出现则快速重发）   |
| **RAR** | 程序序上先后两条同地址 Load，不能让老 Load 读到新数据、年轻 Load 读到旧数据（多核场景） | Load  | `LoadQueueRAR`：记录年轻 Load 读过的地址，DCache 收到同地址 release/probe 时置 `released`，老 Load 执行时查询 |

WAR / WAW 是对 Store 的约束，违例形式直观、代价小；RAW / RAR 是对 Load 的约束，需要额外的地址保存与事后检查，是 LSQ 复杂度的主要来源。

---

## 3. 关键结构参数（DefaultConfig）

### 3.1 队列容量

| 结构                       | 参数名                                                              | 容量               | 组织形式              | 主要职责                          |
| ------------------------ | ---------------------------------------------------------------- | ---------------- | ----------------- | ----------------------------- |
| VirtualLoadQueue (VLQ)   | `VirtualLoadQueueSize`                                           | 120              | FIFO              | Load 顺序与生命周期，提供退休指针 `ldWbPtr` |
| LoadQueueRAR             | `LoadQueueRARSize`                                               | 96               | 相联 + FreeList     | 多核 RAR 违例检测                   |
| LoadQueueRAW             | `LoadQueueRAWSize`                                               | 56               | 相联 + FreeList     | RAW 违例检测（已执行的 Load）           |
| LoadQueueReplay (LRQ)    | `LoadQueueReplaySize`                                            | 120              | 分 bank + FreeList | 保存未能执行完毕的 Load，择机重发           |
| LoadQueueUncache         | `LoadUncacheBufferSize`                                          | 16               | FreeList          | MMIO / NC Load 暂存与串行化         |
| VirtualStoreQueue (VSQ)  | `StoreQueueSize` = `StoreQueuePhysicalSize × StoreQueueMultiple` | 64 × 2 = **128** | FIFO + 快照         | Store 顺序、分配/退休/预提交、重定向恢复      |
| PhysicalStoreQueue (PSQ) | `StoreQueuePhysicalSize`                                         | **64**           | 循环队列（数据项 + 控制项分离） | Store 地址/数据实体、前递、出队           |
| SQ UnalignQueue          | `SQUnalignQueueSize`                                             | 2                | FIFO              | 跨页 Store 的第二物理地址              |
| Sbuffer                  | `StoreBufferSize` / `StoreBufferThreshold`                       | 16 行 / 阈值 9      | 按 Cache Line 相联   | 已提交 Store 的写缓冲，兼作前递源          |
| 总线 Uncache 缓冲            | `UncacheBufferSize`                                              | 16               | 表项 + 合并逻辑         | NC/MMIO 请求发出与 NC 写合并          |

### 3.2 带宽与微架构参数

| 项目                      | 值                      | 参数                               |
| ----------------------- | ---------------------- | -------------------------------- |
| Load 流水线                | 3 条                    | `LoadPipelineWidth`（LDU0-2）      |
| Store 地址流水线             | 2 条                    | `StorePipelineWidth`（STA0-1）     |
| Store 数据流水线             | 2 条                    | STD0-1                           |
| SQ → Sbuffer 出队带宽       | 2 条 / 周期               | `EnsbufferWidth`                 |
| PSQ 提交扫描宽度              | 4 条 / 周期               | `PhysicalStoreQueueCommitSize`   |
| Load 流水线级数              | s0 … s4（5 级）           | `LoadStage`                      |
| Store 流水线级数             | s0 … s4（5 级）           | `StoreStage`                     |
| DCache                  | 64 KB、4 路、256 组、64 B 行 | `WithNKBL1D(64, ways = 4)`       |
| DCache Bank 数           | **32**                 | `DCacheBanks`                    |
| DCache MissQueue (MSHR) | 16 项 MissEntry         | `nMissEntries`                   |
| ROB                     | 352 项                  | `RobSize`                        |
| MDP（Store Sets）         | SSIT 1024 项、LFST 64 组  | `SSITSize` / `LFSTSize`，默认**启用** |
| 路预测 (WPU)               | mmru 算法，默认**关闭**       | `enWPU = false`                  |

### 3.3 乱序窗口

- **Store 乱序窗口**：由 PSQ 容量决定，最多 64 条 Store 的物理数据同时驻留（VSQ 可登记 128 条）。Store 因此同时受 ROB 与 SQ 双重限制：**ROB 空但 SQ 满时，Store 仍无法分配**。
- **Load 乱序窗口**：由 VLQ 决定，最多 120 条 Load 在飞。
- **Nack**：当 RAR / RAW / Uncache 队列无空闲表项时，Load 无法完成本次执行，称为 Nack。RAR / RAW Nack 经 `C_RAR` / `C_RAW` 转入 LRQ 等待资源释放后重发；Uncache Nack 则触发**前端 rollback**（`nack_rollback`），该 Load 从取指重新执行。
- LRQ 容量刻意等于 VLQ 容量（120），其设计前提是：**只要一条 Load 持有 LQ 表项，它就一定能进入 LRQ**，因此 LRQ 对流水线不构成反压（其入队 `ready` 恒为真，溢出视为错误）。

### 3.4 向量相关参数

| 参数                          | 值                  | 含义                                                       |
| --------------------------- | ------------------ | -------------------------------------------------------- |
| `VLEN`                      | 128 bit（`VLENB` = 16） | 向量寄存器宽度；一条向量访存 uop 恰搬运一个 `VLEN` 切片（§4.3）              |
| `maxSplitUopNum`            | 8（`uopNumWidth` = 3） | 单条向量指令拆分 uop 上限                                          |
| `maxLMUL` / `maxFlowNum`    | 8 / 16             | LMUL 上限；uop（一个 16 B VLEN 切片）内**元素级** flow 计数上限（sew = 8 时为 16；`maxElemNum` = 128，`elemIdxBits` = 8） |
| `maxElemPerVreg`            | 16（= VLEN/minVecElen=8） | 单寄存器最大元素数；决定 `NumLsElem` 位宽 = 5                     |
| `numLsElem`（运行值）             | **恒 1**（Rename 置位）  | 每 uop 占 LQ/SQ 槽位数；多槽机制见 §4.3.2                          |
| `VlMergeBufferSize` / `VsMergeBufferSize` | 16 / 16（DefaultConfig；MinimalConfig 为 16 / 8） | 向量 Load / Store 合并缓冲深度；v3 **未例化合并缓冲**，参数仅决定 `mbIndex` 位宽（`VecReplayInfo`，§7.4） |
| 字节掩码宽度                      | `VLEN/8` = 16 B     | 向量 uop 的访问掩码粒度（与标量共用；`alignedType` 5 值编码见 §5.5）        |

---

## 4. 顶层结构与数据通路

### 4.1 LSQ 对外接口分组

| 接口组                     | 主要信号                                                                                                                                    | 功能                                                                   |
| ----------------------- | --------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| **分配（来自后端）**            | `enq`（`LsqEnqIO`：`canAccept` / `recoverStall` / `needAlloc` / `req` / `iqAccept` / `resp`；`sqCanAccept` 为 LsqWrapper 顶层独立输出）                                                            | Dispatch 阶段为 Load/Store 分配 `lqIdx` / `sqIdx`；实际分配门控为 `iqAccept` 与 Dispatch 侧预计算终点指针检查（`allowDispatch` 前缀链），`canAccept` 仅用于停顿归因 |
| **指针反馈（到后端）**           | `toLsqEnqCtrl.{lqDeq, sqDeq, lqRedirectPtr, sqRedirectPtr, lqRecoverStall, sqRecoverStall}`                                             | 告知后端出队数量与恢复后的尾指针，使后端的影子指针与 LSQ 同步                                    |
| **Load 流水线**            | `ldu.ldin`（s3 写回）、`ldu.rawNukeQuery`、`ldu.rarNukeQuery`、`replay`（到 s0）                                                                  | 接收 Load 执行结果、接受违例查询、输出重发请求                                           |
| **Store 流水线**           | `sta.storeAddrIn`（s1/s2）、`std.storeDataIn`（s0）                                                                                          | 接收 Store 地址与数据写回                                                     |
| **ROB**                 | 入：`fromRob.robHeadPtr`（= ROB `pendingPtr`）、`redirect`；出：`toRob.mmioBusy`、`writeBack`、`exceptionInfo`、`sqEmpty` / `lqEmpty`              | ROB 队头指针驱动预提交与退休；`mmioBusy` 仅豁免 ROB 的 commit-stuck 关键错误计数（非缓存访存靠写回依赖卡退休，不门控提交）                      |
| **DCache / 一致性**        | 入：`release`（Cache Line 被释放/probe）、`loadWakeup`（TileLink-D 数据返回）、`l2_hint`、`tlb_hint`、`fast_tlb_hint`；出：DCache 访问请求                      | 驱动 RAR 的 `released` 标记与 LRQ 的 `C_DM` / `C_TM` 唤醒                     |
| **Sbuffer**             | `writeToSbuffer`（2 端口）、`sbufferCtrl.{req.forceWrite, req.flush, resp.empty}`                                                            | 已提交 Store 写入 Store Buffer；`forceWrite` 加速排空，`flush` 用于 fence/CMO     |
| **总线 Uncache**          | `uncache.{req, resp, idResp}`                                                                                                           | NC / MMIO 访存出入核外                                                     |
| **MDP**                 | 出：`updateLFST`（`sqIdx` / `ssid` / `storeSetHit`）、`mdpTrain`；入：`wakeupToLRQ`                                                             | 训练 Store Sets 预测器；接收发射队列唤醒以提前解除 LRQ 阻塞                               |
| **CSR / PMP / Trigger** | `csrCtrl.{ldld_vio_check_enable, cache_error_enable, uncache_write_outstanding_enable, hd_misalign_ld/st_enable, mem_trigger}`、`sfence` | 运行时开关与调试触发                                                           |
| **调试 / 性能**             | `debugTopDown`、`debug_ls`、`memInfo.{sqFull, lqFull}`、difftest 接口                                                                        | 顶层瓶颈归因与差分测试                                                          |


### 4.2 队列索引的分配与恢复

LSQ 表项的分配是**两段式**的，由后端的 `LsqEnqCtrl` 与 LSQ 协作完成：

1. **Rename 预计算**：Rename 把每条 uop 的访存元素个数（`numLsElem`，当前恒 1，见 §4.3.2）送给 `LsqEnqCtrl`，后者按前缀和预先算出每条 uop 的 `lqIdx` / `sqIdx` 区间（`respStartPtr` / `respEndPtr`）。向量指令先在译码级拆成多条 uop（§4.3），每条 uop 按其 `numLsElem` 占用**连续多个**表项。
2. **Dispatch 实际分配**：Dispatch 通过 `enqLsq` 提交分配请求，LSQ 真正写入表项并推进尾指针；同时校验实际分配的索引与预计算值一致（该断言仅 LQ 侧存在）。
3. **资源不足**：任一队列满则 `canAccept` 拉低，Dispatch 整体停顿，不存在部分分配。

**重定向恢复**：预测错误冲刷时，尾指针冻结，`LsqEnqCtrl` 进入 `waitLsqRecover` 状态并对 Dispatch 拉起 `recoverStall`。

- LQ 侧：`lqRedirectPtr` 直接给出恢复后的尾指针（约 4 周期）。
- SQ 侧：需遍历 `VirtualStoreQueue`——将比重定向目标更年轻的表项标记 `needCancel`，回滚虚拟入队指针，再据快照推算出恢复后的**物理** SQ 尾指针 `sqRedirectPtr`，同时回灌 `LsqEnqCtrl` 与 PSQ。遍历期间 `sqRecoverStall` 保持有效。

### 4.3 背景：向量访存指令如何拆分并到达 LSQ（LSQ 之外）

> **概览**：LSQ 眼中没有「向量指令」，只有一条条 **uop（flow）**。RVV 向量访存指令按 `LMUL`/`EMUL` 在**译码级**被拆成 1–8 条 uop，每条 uop 恰好搬运一个 `VLEN`（128 bit = 16 B）的寄存器切片；向量寄存器组的多切片读写由 uop 序号（`uopIdx`）+ 寄存器号偏移在译码表里静态展开，LSQ 与 Load/Store 流水线只面对「一条 ≤16 B 的访存」。LSQ 侧再以 `numLsElem` 为「每 uop 占几个 LSQ 槽位」的伸缩参数预留了多槽机制（当前恒为 1）。**一句话：LMUL 拆分发生在 LSQ 之外的译码级，LSQ 只按 uop 收费，每 uop 一条 ≤16 B 的 flow。**

#### 4.3.1 拆分公式（译码级）

拆分由向量访存 uop 表 `UopInfoField.genUopSeqImpl`（`backend/vector/Decoder/DecodeFields/VecDecodeChannel/UopInfoField.scala`）完成（`UopNumModule.scala` 的 `UopNumDecoder` / `UopNumSegDecoder` 未接入流水线，仅独立生成/验证用），每条向量指令按 SEW/LMUL/NF 静态查表：

- **非索引型**（unit-stride `vle*`/`vle*ff`、strided `vlse*`、`vse*`/`vsse*`）：`EMUL = LMUL × EEW/SEW`（对 vle/vse，EEW 即指令宽度且通常 = SEW，故 EMUL = LMUL）；`uopNum = max(EMUL, 1) × NF`。
- **索引型**（`vlox*i`/`vlux*i`/`vsox*i`/`vsux*i`）：`iEMUL = LMUL × EEW/SEW` 为**索引**寄存器组的 EMUL，`dEmul = LMUL` 为**数据**寄存器组的 EMUL；`uopNum = max(iEMUL, dEmul, 1) × NF`。
- **整寄存器 / 掩码**（`vlr/vsr`、`vlm/vsm`）：整寄存器按 `segNum` = NF + 1 逐 uop 展开（NF=1..8 → 1..8 条 uop）；`vlm` / `vsm` 恒为 1 条 uop。（`GenUSWholeEmul` 为死代码，未被使用）
- uop 数上限 `maxSplitUopNum` = **8**（`uopNumWidth` = 3）；超出（如 SEW 与 LMUL 组合非法）判非法指令。

例：`vle64.v` 且 LMUL=4（VLEN=128）→ 数据占 4 个 128 bit 寄存器 → **4 条 uop**，每条搬运 16 B（2 个 64 bit 元素）；`vlse32.v` LMUL=1 → 1 条 uop 搬运 4 个 32 bit 元素。所有 uop 的 `fuOpType` 相同（携带 `VlduType`/`VstuType` 编码与 EEW），仅 `uopIdx`（0..uopNum−1）不同；向量寄存器组切片（`vd+i`、`vs3+i`、索引组 `vs2+i`）在译码表里按 uop 静态指定，因此各 uop 可**独立乱序发射**。一条向量指令的所有 uop 共享一个 `robIdx`（ROB 按 `uopNum` 计数回收），但各自持有**独立连续**的 `lqIdx`/`sqIdx`。

#### 4.3.2 LSQ 槽位计费：`numLsElem`

每条 uop 通过 `RenameOutUop.numLsElem`（宽度 = log2(`maxElemPerVreg`)+1 = **5**，`maxElemPerVreg` = VLEN/minVecElen = 128/8 = 16）声明自己占用的 LSQ 表项数。**当前源码在 Rename 中恒置 `numLsElem := 1.U`**（`backend/rename/Rename.scala`，注释标明未来改为由译码按指令提供）——即每条 uop 占 1 个 LQ/SQ 表项，LMUL 分组被 4.3.1 的 uop 拆分吸收。LSQ 内部（VLQ/VSQ/`LsqEnqCtrl`）仍完整实现了按 `numLsElem` > 1 的多槽分配 / 回收 / 快照机制（见 §7.1、§7.7），是面向「单 uop 多元素槽」演进的预留设施。

#### 4.3.3 索引预计算与 Dispatch 分类

`LsqEnqCtrl`（`mem/lsqueue/LSQWrapper.scala`）按 §4.2 对**每条 uop**（而非每条指令）做前缀和：`loadQueueElem(i) = isLoad ? numLsElem : 0`，`loadFlowPopCount` 给出各口在前序流之后的槽位偏移，`respStartPtr/respEndPtr` 即该 uop 的 `[lqIdx, lqIdx+numLsElem)` 区间。Dispatch 侧 `needAlloc` 不区分标量/向量：`2 = store|vstore`、`1 = load|vload`（`backend/dispatch/Dispatch.scala`）；每周期 Load 分发上限 `LSQLdEnqWidth`、Store `LSQStEnqWidth`，向量指令只受 uop 粒度限制。

#### 4.3.4 发射路径（谁把向量 uop 送进流水线）

| uop 类型 | 发射队列 | 执行单元 | 到 LSQ 的写入口 |
| --- | --- | --- | --- |
| 向量 Load uop | 整数区访存发射队列（`LduCfg`，含 `readVl/readV0/readVType`、写向量 RF） | `NewLoadUnit`（LDU0-2，与标量共用） | s3 `ldu.ldin`（`LqWriteBundle`） |
| 向量 Store **地址** uop（STA） | 整数区访存发射队列（`StaCfg`） | `NewStoreUnit`（STA0-1，与标量共用） | s1 `sta.storeAddrIn` → PSQ 地址项 |
| 向量 Store **数据** uop | **向量区**专用 VStd 发射队列（uop 经整数区 Dispatch 转发：`intRegion.io.toVecRegionVStd` → `vecRegion.in.fromIntRegion.vstdUops`） | `VStdWrapper`（`vstd` FU，单周期） | `StoreQueueDataWrite`（data=128 bit + sqIdx）→ `StdExeUnit.vstdIn`（优先于标量 std）→ PSQ 数据项 |

即向量 Store 同样走 §6.1 的 STA/STD 拆分，只是数据侧由向量区的 `VStd` 承担：它读取向量 RF 的一个 128 bit 切片，连同该 uop 的 `sqIdx` 直接成形为 `StoreQueueDataWrite`，**不写回 ROB、不占用标量 STD 的写回口**（`StdExeUnit` 中 `vstdIn.valid` 优先仲裁并抑制标量 `out.toRob`）。

#### 4.3.5 当前实现状态（v3 源码快照）

向量访存的「登记—记账—出队」骨架已全线贯通，但**执行侧仍在开发中**，源码留有显式标记（下表）。规格描述以「机制已建、按设计意图工作」为准，并逐处标注未接线项。

| 环节 | 状态 | 依据 |
| --- | --- | --- |
| 译码 / uop 拆分 / Rename / Dispatch / LSQ 分配 | **已接线** | §4.3.1–4.3.3，全部链路存在 |
| VStd 数据写 PSQ、PSQ 向量掩码 / inactive 槽机制、VSQ `reqNum` 记账 | **已接线** | §6.9、§7.7、§7.8 |
| 向量 Load 写回向量 RF（`vldout`/`toVecRf/toV0Rf`）与向量 IQ 唤醒（`vldS3WakeUp`） | **已接线** | §5.5 |
| LDU/STA 的 `vectorIssue` 专用入口 | **仅枚举保留**（`LoadEntrance/StoreEntrance` 含 `vectorIssue`，s0 仲裁源列表未接入；`vecldin_valid` 等性能计数硬接 false） | §5.2、§6.2 |
| strided / indexed 等非连续访存的逐元素迭代 | **未完成，且不设陷阱**：按「`rs1` 处单次 16 B 访问」执行，错误结果**静默**产生（行为细节见下注） | §5.5、§7.4、下注 |
| 向量异常 / 非缓存向量访存 | **未完成**：向量访存命中 Uncache 区直接产生访问错（`afVectorUncache`）；向量 STA 不上报异常（`Todo[Vector]: support vector ls exception`） | §5.5、§6.9、§7.5 |
| `vecInactive`（掩码屏蔽元素）置位者 | **未接线**（PSQ 侧机制完整，置位逻辑在未接入的向量拆分路径中） | §7.8 |

> **strided / indexed 的当前行为（重要细节）**：这三类 mop（strided、indexed-unordered、indexed-ordered）的编码**存在且译码合法**（`VlduType`/`VstuType` 四种 mop 齐全），但执行侧：
> ① **地址生成是纯标量式的**——`vaddr = rs1 + SignExt(imm[11:0])`（`NewLoadUnit.scala:182`，向量 uop 的 imm 为 0，故即基地址 `rs1`）；没有任何 stride/index 运算，rs2（stride / 索引寄存器）不参与寻址；
> ② **无逐元素迭代**——`isLastElem / usSecondInv / is_first_ele / uop_unit_stride_fof` 在 LDU s3 全部 `DontCare // TODO`（`elemIdx / elemIdxInsideVd` 已正常透传）；
> ③ **不设非法指令陷阱**——`isStrided` / `isIndexed` 谓词的唯一使用者是触发器分类与寄存器写回侧的 MGU（`isIndexedVls` 仅决定写回掩码按 SEW 还是 EEW 解释，`NewMgu.scala:27`，不影响访存侧），因此一条 strided/indexed uop 会**正常发射，并按「`rs1` 处单次 16 B 访问」执行，错误数据静默写回/读入，无任何异常**。
> **例外（退化为正确的情形）**：stride 恰等于元素宽度且所有元素落在该 16 B 窗口内（如 `vlse32.v` LMUL=1、stride=4 ≡ `vle32.v`）；仅元素 0 有效（vl=1）；indexed 全零索引。
> **功能模型要点**：复现当前快照时，应将 strided/indexed 建模为「`rs1` 处单次 16 B 访问」（或在模型中按「未实现、结果未定义」关闭），而非按 RVWMO 语义建模，也非陷阱。

---

## 5. Load 处理流程

### 5.1 流水线各阶段功能

| 阶段     | 功能                                                                                                                                                                                     |
| ------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **s0** | 入口仲裁（§5.2）；计算 vaddr 与字节掩码；对齐性三判定（是否对齐、是否跨 16 B bank 内字、是否跨 bank 需拆分）；发出 TLB 请求、DCache 请求（虚地址）以及 SQ / Sbuffer 前递查询（仅 NC 重发 / `C_DM` 重发另发 Uncache 缓冲 / MSHR / TileLink-D 前递查询）；发出投机唤醒                            |
| **s1** | 接收 TLB 结果（命中/缺失、paddr、PBMT、异常）；用物理地址更新 DCache 与前递请求；执行 Load 触发器（断点）；**非对齐头**在此注入 `unalignTail` 回到 s0；对同拍在飞的 STA s1/s2 地址做第一次 Store→Load 违例比较（`C_NK` 来源之一）                              |
| **s2** | 接收 PMP 结果并分类 NC / MMIO；生成最终异常（访问错、非对齐 MMIO、Tag 错误、前递被拒等）；接收 DCache 结果（缺失 / bank 冲突 / MSHR 拒绝）与全部前递结果，判定是否还需访问 DCache；向 RAR / RAW 发出违例查询；**汇总 13 位 Replay 原因向量**并判定快速重发资格；数据合并通路并行工作    |
| **s3** | 决定最终归宿三选一：**快速重发**回 s0 / **慢速重发**（写 LRQ）/ **写回**（标量 `ldout`、向量 `vldout`）；除快速重发外的请求一律写 LQ 表项（地址、NC/MMIO 属性、重发信息；非对齐头首次经过 s3 例外——先去 s4，头尾合并后随尾一并写入）；接收 RAR 违例应答与前递 `matchInvalid`，据此发出 rollback；撤销 s2 已发出的无效查询；输出唤醒取消与异常信息 |
| **s4** | 仅服务于非对齐头：将头保持一拍，回送 s3 与尾拼接后统一写回                                                                                                                                                        |

### 5.2 s0 入口仲裁优先级

s0 每周期从下列来源中按固定优先级选一个请求（高 → 低）：

| 优先级 | 来源               | 含义                                        |
| --- | ---------------- | ----------------------------------------- |
| 1   | `unalignTail`    | 非对齐拆分的后半，由 s1 注入。**最高优先级**以避免拆分对死锁        |
| 2   | `replayHiPrio`   | LRQ 判定的高优先级重发（含 NC/MMIO 非缓存重发）            |
| 3   | `fastReplay`     | s3 直接回环的快速重发                              |
| 4   | `replayLoPrio`   | LRQ 其余重发；若其比在飞的首次发射 Load 更年轻则被压后          |
| 5   | `prefetchHiConf` | 高置信度硬件预取（当前配置下预取已移入 DCache MainPipe，此源关闭） |
| 6   | `vectorIssue`    | 向量发射（枚举中保留）                               |
| 7   | `scalarIssue`    | 发射队列送来的新 Load                             |
| 8   | `prefetchLoConf` | 低置信度硬件预取（同上，关闭）                           |

### 5.3 Load 的数据来源与前递

Load 的最终数据可能来自多个源，s2 的数据合并通路按固定优先级选择：

**SQ 前递 > Uncache 缓冲前递（仅 NC 重发） > Sbuffer 前递 > MSHR 数据 > TileLink-D 数据 > DCache / Uncache 旁路兜底数据**

前递的详细规格见 §8。

### 5.4 非对齐 Load

v3 **不使用独立的 MisalignBuffer**，而是在流水线内拆分：

1. s0 判定 `crossBank`（跨越 16 B 对齐 bank，含跨 4 KB 页）则标记为非对齐头 `unalignHead`。
2. s1 生成尾请求（下一 bank 地址、剩余掩码，并**强制重新查询 TLB**，因此跨页可正确翻译），以最高优先级注入 s0。
3. 头尾各自独立走完流水线；头在 s4 等待，回到 s3 与尾拼接（数据移位后合并、异常取或、重发原因合并、唤醒与写回取与）。
4. 若尾无法注入，头转为快速重发。
5. 非对齐**异常**仅对标量 NC 访存产生；非对齐 MMIO 产生访问错。

> `EnableHardwareLoadMisalign` / `EnableHardwareStoreMisalign` 仅决定 CSR `smblockctl` 中能力位的复位值；v3 的访存流水线**无条件**执行硬件拆分，软件只能读取该能力位。

### 5.5 向量 Load 的执行

> **概览**：向量 Load 对流水线而言就是「一条最多 16 B 的宽 Load」。一条向量指令经 §4.3 拆成多条 uop 后，每条 uop 独立走与标量完全相同的 s0–s4 流水线（TLB、DCache、前递、非对齐拆分全部共用），只是写回目标换成向量寄存器堆；失败同样进 LRQ 重发。**一句话：LSQ 与 LDU 不感知 LMUL，只逐条执行 ≤16 B 的向量 uop，向量语义由译码拆分 + 写回侧保证。**

**访问粒度编码**：向量 Load uop 的 `fuOpType`（`VlduType`）中，`size` 域（`op[3:1]`）为向量宽度编码 `VB/VH/VW/VD`，在 `MemorySize` 译码中与 `Q`（16 B）同组匹配（`b1??`），即**整条 uop 按 16 B 整 bank 访问**；元素粒度 EEW 另由 `vecElemSize`（`op[2:1]`）给出，供数据移位 / 对齐分类使用。掩码为 16 位字节掩码，理论上按 vl 与 v0 展开到字节（active 元素置位）；掩码生成与逐元素地址计算属于未接线的 `vectorIssue` 路径（§4.3.5）。

**各阶段要点**（差异项，其余同 §5.1）：

| 阶段 | 向量相关行为 |
| --- | --- |
| s0 | 与标量共用仲裁（当前无独立 `vectorIssue` 源）；unit-stride uop 的地址 = base + uopIdx×16 B 语义由发射侧提供；`MemorySize` 将 `size` 归一为 16 B，`crossBank`/`cross4KPage` 判定与标量一致，**向量 uop 同样适用 §5.4 的非对齐拆分**（16 B 内跨 bank / 跨页走 unalignHead/tail） |
| s2 | 向量访存命中非缓存区直接产生访问错：`afVectorUncache = isVector && isUncache`（**v3 不支持向量 NC/MMIO Load**，见 §7.5）；元素对齐类型被压成 3 位 `alignedType`（1/2/4/8/128 bit 五值）供 LRQ 保存 |
| s3 | `uop.vecWen` 为真时走**向量写回口 `vldout`**：数据按 `s3ShiftData` 移位后写向量 RF（`toVecRf`；`vlm` 类掩码 Load 写 V0 RF `toV0Rf`），同时发 `vldS3WakeUp`（经 MemBlock → 向量区 `vpWbM3WakeUp`）唤醒依赖该向量寄存器的发射队列；`lqWrite.updateAddrValid = ldoutValid ∨ vldoutValid` 驱动 VLQ 完成（§7.1）。`lqWrite` 中 `isvec := accessType.isVector()`，`is128bit := size == Q`，`elemIdx / mbIndex / reg_offset / elemIdxInsideVd` 透传自流水线（生产端当前为 `DontCare`，§4.3.5） |

**完成与退休**：一条向量 uop 在 s3 成功（`!need_rep && updateAddrValid`）即置 VLQ 对应槽 `committed`；向量指令的 ROB 项在其**全部 uop** 写回（`vldout.toRob`）后完成，VLQ 出队按 uop 粒度逐槽进行（每 uop 恰 1 槽，§4.3.2）。

**重发**：向量 uop 失败与标量同路径进 LRQ；LRQ 重发时按 `vecReplay` 重建向量语义——`instrType := vector`、`size := alignedType`、`mask := vecReplay.mask`（不再用 `genVWmask` 重算），并回填 `elemIdx / mbIndex / reg_offset / elemIdxInsideVd`（§7.4）。设计的完整意图是：strided / indexed 等非连续访存由 LRQ 按 `elemIdx` 迭代逐元素重发（`isLastElem` 标记收尾），当前该迭代生产端未接线（§4.3.5）。

---

## 6. Store 处理流程

### 6.1 STA / STD 拆分

Store 需要地址与数据两个操作数，二者的依赖关系与就绪时间通常不同，且要做的事差异很大：数据操作一般仅需位操作（单周期可完成），地址操作需 TLB 翻译、PMP/PMA 权限检查、违例检测等（无法单周期完成）。因此昆明湖将 Store 拆为两条 uop，分别由 **STA（Store Addr）** 与 **STD（Store Data）** 流水线执行。

**收益**：任一方就绪即可执行，提高执行单元利用率。  
**代价**：（1）Store 发射队列需容纳两倍 uop；（2）执行地址操作时拿不到数据，此时若检出与年轻 Load 的依赖，也无法前递数据（这正是 `C_NK` 快速重发存在的原因）。

### 6.2 STA 流水线各阶段功能

| 阶段     | 功能                                                                                                                                                                                                                                                                         |
| ------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **s0** | 入口仲裁（`unalignTail` > `scalarIssue` > sbuffer 预取）；vaddr 与掩码；对齐判定（`cross16Byte` → 非对齐头，`cross4KPage`）；若 `sqIdx` 不在 `[sqDeqPtr, sqDeqPtr+64)` 物理窗口内（已出队，或 64 槽被未排空 Store 占用——`p` 与 `p+64` 共槽）判 `illegalIssue`，经 `feedBackSlow` 重发（§7.8）；发出 TLB 请求与 DCache 地址请求                                                                                                             |
| **s1** | TLB 结果与异常；Store 触发器；**广播违例查询** `staNukeQueryReq`（paddr / mask / 匹配类型）给所有 LoadUnit；同一拍写入 SQ 的 `storeAddrIn` 同时送入 `LoadQueueRAW` 做违例 CAM；向 MDP 发出 `updateLFST`；注入非对齐尾；**写 SQ 控制/数据项的地址部分**（paddr、vaddr、mask、size、`tlbMiss`、非对齐标记）；跨页尾把第二物理地址存入 `UnalignQueue`；向 STA 发射队列反馈慢速重发（TLB miss、非法、年轻跨页头、UnalignQueue 满） |
| **s2** | PMP 检查；NC/MMIO 分类；最终异常（含 NC 非对齐的 `storeAddrMisaligned`、非对齐 MMIO / 向量 / CBO 的访问错）；DCache 响应；**补写 SQ 控制项**（nc / mmio / exception / `memBackTypeMM`）                                                                                                                          |
| **s3** | 非队头请求在此终止；写回载荷（尾与 s4 保持的头拼接）经一段与 RAW 违例检测对齐的延迟后，作为 **STA → ROB 写回**；输出异常信息。无异常的 MMIO / CBO Store **不在此写回**（带异常仍走 s3 写回），正常完成由 SQ 在提交态通过 `mmioStout` 写回                                                                                                                                          |
| **s4** | 保持非对齐头一拍，供 s3 拼接                                                                                                                                                                                                                                                           |

> 为保证顺序，**年轻的跨页头若不在 SQ 地址就绪队头会被杀掉**（`youngCrossHead`），确保跨页拆分按序发生。

### 6.3 STD 流水线

STD 实质为单级：接收标量 Store 数据（向量数据由 `vstdIn` 预成形送入并优先仲裁），校验 `sqIdx` 在范围内，然后（1）**写 SQ 数据项**（data + sqIdx）；（2）对标量非 AMO 的 std **写回 ROB**（表示「Store 数据已就绪」）；（3）将 AMO 数据旁路给 `AtomicsUnit`；（4）向发射队列反馈。

### 6.4 Store 在 SQ 中的生命周期

| 状态位              | 含义                  | 置位时机                                                                             |
| ---------------- | ------------------- | -------------------------------------------------------------------------------- |
| （VSQ）`allocated` | 虚拟表项已分配             | Dispatch 入队                                                                      |
| `addrValid`      | 地址已写入               | STA s1                                                                           |
| `dataValid`      | 数据已写入               | STD 写回（CBO.zero 强制数据为 0）                                                         |
| `hasException`   | 该 Store 带异常         | STA s2                                                                           |
| `committed`      | 可安全对核外可见            | 提交扫描（宽度 4）：表项早于 `preCommitPtr`（需其 valid）/`retiredPtr`、且 STA s2 更新已完成（`!waitStoreS2`）、无异常、地址与数据均有效                         |
| `handleFinish`   | NC/MMIO/CBO 已完成核外交互 | 写回 fire 或 NC `idResp` 到达                                                         |
| （出队）`deqPtr` 前进  | 表项释放                | Cacheable：Sbuffer 写成功；向量 inactive 项：直接跳过；NC/MMIO/CBO：`handleFinish && committed` |

**预提交（pre-commit）**：VSQ 把 `robIdx` 等于 ROB 队头的表项标为 `preCommitPtr`，使 Store **可以在 ROB 真正退休之前**就开始排空，缩短提交到写缓冲的间隔；`retiredPtr` 则对应已退休的更老表项。

PSQ 内部维护两个指针：`rdataPtr`（读取/拆分指针，可超前）与 `deqPtr`（出队指针）。二者在 MMIO / CBO 处必须重合，因为这类操作只能在队头执行。

### 6.5 出队目的地选择

队头表项按其 `memoryType` 与 `isCbo` / `cboType` 选择去向：

| 条件                        | 目的地                            | 完成条件           |
| ------------------------- | ------------------------------ | -------------- |
| Cacheable 且非 CBO          | **Sbuffer**（2 端口，严格顺序）         | Sbuffer 接收成功   |
| NC（PBMT 非缓存，主存/设备区均可）          | **Uncache 缓冲**，`nc = true`     | 收到 `idResp` 确认 |
| MMIO（设备 / IO 区）           | **Uncache 缓冲**，`nc = false`    | 收到 `resp` 并写回  |
| CBO.zero                  | 以整行零写入 Sbuffer，再触发 Sbuffer 排空  | Sbuffer 排空完成   |
| CBO.clean / flush / inval | 先排空 Sbuffer，再向 DCache 发 CMO 请求 | 收到 CMO 响应      |

出队严格保序：第 `i` 端口的有效以第 `i-1` 端口有效为前提；队头若是 NC/MMIO/CBO，会**阻塞所有更年轻的 Store**。

**CBO 状态机**：`idle → writeZero → flushSb → writeback`（zero）或 `idle → flushSb → sendReq → waitResp → writeback`（clean/flush/inval）；`flushSb` 需等待 Sbuffer 与出队数据队列皆空。  
**非缓存 Store 状态机**：`idle → sendReq →`（NC）`waitReqAck → idle`（收到 `idResp`）或（MMIO）`waitResp → writeback`；写回携带总线返回的 `hardwareError` / `storeAccessFault`。  
仅当 `!isCacheable && !isCbo && allValid && !hasException && committed` 时才允许进入非缓存处理。

### 6.6 非对齐 Store 与 UnalignQueue

跨页 Store 的 SQ 数据项只保存第一页的物理地址高位；第二页地址由 STA s1 存入深度为 2 的 `UnalignQueue`（仅在地址就绪队头处按序入队）。出队时，跨页队头取出第二地址以构造第二个 Sbuffer 写端口请求。

该队列同时向前递模块暴露 `forwardEntries` / `forwardValid`：若 Load 命中某条更老跨页 Store 的第二页，前递判定为 `forwardInvalid`，让 Load 重发——**v3 不支持跨页前递**。UnalignQueue 满时 STA s1 反馈慢速重发。

### 6.7 Sbuffer

Sbuffer 按 Cache Line 累积已提交的 Cacheable Store（16 行，每行含数据、字节掩码、物理/虚 Tag、状态）：

- **写入**：物理 Tag 命中活动行则按字节合并；否则插入空闲行（按奇偶均衡挑选空闲行），**从不替换有效行**；PLRU 仅用于在可发往 DCache 的行中挑选**排空 victim**。
- **排空到 L1D**：满足以下任一条件——活动行数达阈值（SQ 拉起 `force_write` 时阈值下调）、活动行数达 `size-1`、有效行数满、单行驻留超时、DCache replay（missq）超时的单行强制驱逐、或收到显式 `flush`（fence / AtomicsUnit / CMO）。
- **状态机**：`idle / replace / drain_all / drain_sbuffer`。`drain_all` 同时排空 SQ 与 Sbuffer；`drain_sbuffer` 阻止 SQ 写入、仅排空 Sbuffer（用于 Tag 不一致等微架构排空）。
- **前递角色**：Sbuffer 是 Load 的**第二前递源**，做虚 Tag（s1）+ 物理 Tag CAM 匹配，返回字节级 `forwardMask` / `forwardData`；CAM 不一致时给出 `matchInvalid`。

### 6.8 WAR / WAW 的保证方式

- **WAW**：出队严格按程序序；Sbuffer 按到达序合并（同字节后写覆盖前写）；前递永远返回最年轻的匹配 Store，因此对外可见值即最新写入值。
- **WAR**：Store 只有在 `committed`（ROB 队头预提交或已退休）之后才对核外可见，此时更老的 Load 必然已完成；MMIO / CBO / NC 仅在队头排空，并靠「写回未到达则 ROB 不能退休」卡住 ROB（`mmioBusy` 仅豁免 commit-stuck 计数，且不含 CBO）；任何可能读到陈旧或歧义数据的 Load（多匹配、跨页、虚实地址别名）都会被判前递失败并重发，从而在 Store 可见之后重新读取。

### 6.9 向量 Store 的执行（STA + VStd）

> **概览**：向量 Store 的地址与数据同样二分（§6.1）：地址 uop 走与标量共用的 STA 流水线写 PSQ 地址项；数据 uop 由向量区的 `VStd` 执行单元把一个 128 bit 寄存器切片直写 PSQ 数据项。PSQ 以 16 位字节掩码 + 128 bit 数据描述一条向量 uop，向 Sbuffer 排空时与标量同一套旋转 / 合并逻辑。**一句话：向量 Store = 共用的 STA 写地址 + 专用的 VStd 写数据，PSQ 出队通路完全复用标量。**

**STA 侧**（NewStoreUnit）：

- `size` 归一为 16 B（同 §5.5），TLB / PMP / 非对齐拆分与标量一致；向量连续型访存（`isVecMemContinousOp` = unit-stride / whole-register / mask，即 `vle/vlr/vlm/vse/vsr/vsm` 家族）写 PSQ 时 `byteMask` 按**零偏移**生成（`byteMaskFromSize`，不随 `vaddr[3:0]` 平移）——因为 VStd 供给的数据保持寄存器序，SQ→Sbuffer 通路稍后统一按地址旋转数据与掩码（§7.8）。
- 向量 Store 命中非缓存区产生访问错：`afVectorUncache = isVector && isUncache`（**v3 不支持向量 NC/MMIO Store**）。
- 向量 STA **不写回 ROB、不上报异常信息**（`stout.toRob.valid := sxValid && !sxVector`，`Todo[Vector]: support vector ls exception`）；ROB 侧该 uop 的完成计数由 VStd 数据 uop 的写回抵扣（见下）。

**VStd 侧**（数据通路，已接线）：

1. 向量 Store 指令拆出的每条数据 uop 经整数区 Dispatch 转入向量区专用 VStd 发射队列（§4.3.4），持有自己的 `sqIdx`（`lsqIdxStart` 预计算值）。
2. 发射后 `VStdWrapper` 把读到的 128 bit 向量 RF 数据成形为 `StoreQueueDataWrite{fuType, fuOpType, data, sqIdx}`（`src(0)` 即寄存器切片，`vecDebug` 仅供调试）。
3. `StdExeUnit` 以 `vstdIn` 为最高优先级仲裁（`in.ready := !vstdIn.valid`）：VStd 到达的拍标量 STD 让路；`sqData` 统一出口按 `vstdIn.valid` 选择向量数据，经 `storeDataIn` 写 PSQ 数据项（`sqIdx.value` 定位）并置 `dataValid`。源码注明向量元素可能因重发而**二次写 `dataValid`**（TODO 待去除）。
4. VStd 发射即产生 ROB 写回（`robWbNext`，IssuePipe 直通）抵扣该指令的 ROB uop 计数；标量 STD 的 `out.toRob` 则被 `vstdIn.valid` 抑制，二者不会重复计费。

**提交与排空**：向量 uop 在 PSQ 中与标量同表项类型（§7.8）；`committed` 判定、Sbuffer 写端口（`vecValid` 恒 true——Sbuffer 用作数据写使能，非向量标识，源码标注待移除）、跨 16 B 拆两笔等全部复用标量通路。被 v0/vl 屏蔽的「inactive 元素」规划为占用 `vecInactive` 槽：既无地址也无数据，提交扫描与出队直接跳过（§7.8）——该置位路径当前未接线（§4.3.5）。

---

## 7. 各队列功能规格

> 本章按「可复现功能模型」的粒度展开：每个队列给出**表项字段表**（字段、复位、写入/清除时机、功能）、**指针组织**、**生命周期**（分配 / 更新 / 释放 / 冲刷恢复的精确条件与时序）与**对外接口**。每节开头的 **概览** 段用平实语言说明该队列的存在理由与工作方式，可不依赖实现细节独立阅读；其后的正文才是可复现粒度的规格。信号名、常量名与源码一致；除特别注明外，端口宽度取 `DefaultConfig` 生效值。
>
> **公共时序约定**：
>
> - `needFlush(redirect)`：`uop.robIdx.needFlush(io.redirect)` 表示该 uop 的 `robIdx` **晚于**重定向目标（`isAfter`），或等于目标且冲刷级别为 `flush`（`flushAfter` 级别保留目标自身）——即会被本次冲刷杀掉。这是所有队列判「表项作废」的统一原语。
> - `RegNext` / `GatedRegNext` / `RegEnable`：`GatedValidRegNext` 在无事件时保持低。源码大量采用「P0 事件拍组合出结果 → P1 更新状态寄存器」的两拍指针更新，本章以 P0 / P1 / P2 … 标注相对时序。
> - `LqPtr` = flag + value 循环指针，value **不要求 2 的幂**（120/96/56 由 `addWrapCircles` 的回绕计数处理）；`SqPtr` = `MultiFlagCircularQueuePtr`（first_flag + second_flag + value，64 物理槽 ×2 = 128 虚拟编号）。
> - 字节掩码统一宽度 `VLEN/8` = **16 B**（`VLEN` = 128）；`DCacheVWordOffset` = log2(VLEN/8) = 4；`DCacheLineOffset` = 6（64 B 行）。


### 7.0 LoadQueue / StoreQueue 的组成与互连

```
LoadQueue（LoadQueue.scala，纯互连层）
├── VirtualLoadQueue   控制状态：顺序、ldWbPtr、冲刷恢复
├── LoadQueueRAR       RAR 违例检测（released 标记 + CAM）
├── LoadQueueRAW       RAW 违例检测（Store 侧 CAM 查询 + rollback + mdpTrain）
├── LoadQueueReplay    重发表（阻塞 / 唤醒 / 重发选择 / 特殊模式）
└── LoadQueueUncache   MMIO/NC Load 串行化（16 个独立 UncacheEntry + 总线通路）
```

关键互连（复现功能模型时必须保持）：

| 源 → 目的                                                     | 内容              | 说明                                                                                                             |
| ---------------------------------------------------------- | --------------- | -------------------------------------------------------------------------------------------------------------- |
| `ldu.ldin`（Load s3 写回，`LqWriteBundle`）                     | 同一拍**三路分发**     | VLQ（写 `committed`）；LRQ（`rep_info.need_rep` 者入队 / `isLoadReplay` 者复用或释放表项）；Uncache（`rep_info.mmioOrNc` 者入非缓存缓冲） |
| `io.release`（DCache 行释放/probe）                             | 仅进 RAR          | 驱动 `released` 标记（1 拍延迟可见，见 §7.2）                                                                               |
| `io.loadWakeup` / `l2_hint` / `tlb_hint` / `fast_tlb_hint` | 仅进 LRQ          | `C_DM` / `C_TM` 的唤醒源；`loadWakeup` / `tlb_hint.resp` 在 LRQ 内延迟 1 拍，`l2_hint` / `fast_tlb_hint` 到达拍即用（`l2_hint` 的到达拍匹配由 MemBlock 端寄存提供）                                                                          |
| `sta.storeAddrIn`（STA s1 地址写回）                             | 仅进 RAW          | Store 侧违例查询输入                                                                                                  |
| RAR / RAW 的 `lqFull`                                       | → LRQ           | 作为 `C_RAR` / `C_RAW` 的唤醒条件                                                                                     |
| RAW 的 `nuke_rollback`、Uncache 的 `nack_rollback`            | → MemBlock → 后端 | 前端重取型重定向（§9.4）                                                                                                 |

StoreQueue 顶层（`StoreQueue`）封装 VSQ + PSQ：VSQ 向 PSQ 输出 `preCommitPtr`（带 valid）、`retiredPtr`、`redirectPtr`（带 valid）、`physicalQueueEnqPtr`、`headRobIdx`；PSQ 向 VSQ 回授 `deqPtr`（=`sqDeqPtr`）与 `deqCount`（=`sqDeq`）。`sqEmpty` = VSQ 空且 PSQ 空；`sqFull` = PSQ 满（物理不满则虚拟必不满）。

### 7.1 VirtualLoadQueue（VLQ）

> **概览**：VLQ 不存数据、不判违例，它只维护一本「Load 程序序账本」。乱序执行下，Load 的完成顺序与程序序无关，必须有人记住每条 Load 排在第几、完成了没有——RAR 与重发机制都要据此判断「更老的 Load 是否都已完成」。做法：每条 Load 从分发起占一个按程序序排列的槽位（向量占多个）；执行成功写回后在槽位上打「已完成」标记（与 ROB 提交无关）；队头起连续的已完成槽位按序释放，出队指针即「最老的未完成 Load」的位置，作为全队的程序序参考点 `ldWbPtr`。**一句话：记序、记账、给出程序序参考点。**

**职责与组织**：Load 的**逻辑队列**。每条 Load flow（向量 uop 占 `numLsElem` 个连续表项）从 Dispatch 分配到执行完毕占一项，限定在飞 Load 数量，并提供程序序参考指针 `ldWbPtr`（= 出队指针）给 RAR / LRQ 判断「更老的 Load 是否都已完成」。120 项，严格 FIFO。

**表项字段**（`VirtualLoadQueueSize` = 120 项）：

| 字段                           | 复位              | 写入时机                    | 功能                                                                       |
| ---------------------------- | --------------- | ----------------------- | ------------------------------------------------------------------------ |
| `allocated`                  | RegInit false   | 入队置位；出队/冲刷清除            | 表项被占用                                                                    |
| `robIdx`                     | Reg（无复位）        | 入队写入                    | 该 Load 的 ROB 项；冲刷判定与调试一致性检查的键                                            |
| `isvec`                      | RegInit false   | 入队（按 `fuOpType` 是否向量访存） | 向量 Load flow 标记（仅统计/调试用）                                                 |
| `committed`                  | Reg（无复位，入队时清 0） | Load s3 写回              | **命名歧义**：此处含义是「该 Load 已执行完成、结果有效（`updateAddrValid`），可按序出队」，**不是** ROB 提交 |
| `debug_mmio` / `debug_paddr` | Reg（仅调试）        | Load s3 写回              | 差分测试信息                                                                   |

**指针**：`enqPtrExt`（`LSQEnqWidth` = RenameWidth = 8 个 LqPtr 的寄存器向量，头指针即队尾）、`deqPtr`（Wire + RegEnable）。`validCount = distanceBetween(enqPtrExt(0), deqPtr)`；`allowEnqueue = enqPtrExt.head >= deqPtr`（未绕圈即可入队，不预留余量）。

**生命周期**：

1. **分配（Dispatch → enq）**：索引由 `LsqEnqCtrl` 预计算（§4.2），VLQ 只做两件事：
   - `canAccept := allowEnqueue`（只校验「未绕圈即有空位」，满 → Dispatch 停顿）；
   - 对每个物理表项 `i`，用区间命中判定 `[req.lqIdx, req.lqIdx + numLsElem)`（显式处理跨回绕：`enqCrossLoop` 时改为 `low ≤ i ∨ i < up`）从最多 8 个分发请求中选择归属者，写 `allocated / robIdx / isvec` 并清 `committed`。同拍被冲刷的入队请求（`enqCancel = req.valid ∧ req.robIdx.needFlush(redirect)`）不分配。
   - `resp(i) = enqPtrExt(0) + 前序有效流数`，断言与预计算 `lqIdx` 一致；断言不得重复分配已占用表项。
2. **写回（Load s3，`io.ldin`，`ready` 恒真）**：`when (valid && !need_rep && updateAddrValid) → committed := true`。`updateAddrValid` 由 LoadUnit 给出（`= ldoutValid || vldoutValid`，即本次确有标量/向量写回）；需要重发或带异常未完成的 Load **不置位**，继续占用表项等待重发成功后的下一次写回。断言写回 `robIdx` 与表项一致、表项必已分配且未 `committed`。
3. **出队（程序序完成驱动，非 ROB 提交驱动）**：每拍从 `deqPtr` 起扫描 `CommitWidth` = 8 项，`deqLookup(i) = allocated && committed && ptr ≠ enqPtr`，并**屏蔽同拍正被冲刷的表项**（`deqInSameRedirectCycle`，防止刚被杀的表项带指针走）；`commitCount = PriorityEncoder(true ## ~deqCountMask)` 即前导可出队个数。P0：`allocated` 清除；P1：`deqPtr += lastCommitCount`（两拍指针更新，`GatedRegNext` 使无提交时不更新）。`io.lqDeq`（valid + 计数）再寄存一拍反馈后端 `LsqEnqCtrl.lqDeq`。
4. **冲刷恢复**：`needCancel(i) = robIdx(i).needFlush(redirect) && allocated(i)`，P0 清除 `allocated`。入队指针在 **P2**（`lastLastCycleRedirect`）按 `redirectCancelCount = 被杀表项数 + 同拍被杀的在飞入队流数` 回滚；期间断言不得有新入队。`io.lqRedirect.valid = RegNext(lastLastCycleRedirect.valid)`（P3），`bits = enqPtrExtNext.head`（恢复后的队尾），回灌 `LsqEnqCtrl.lqRedirectPtr`；`io.lqRecoverStall` 覆盖 P1–P3 共 3 拍。

**对外汇总**：`ldWbPtr := deqPtr`（RAR / LRQ 各取一份）；`lqDeq`、`lqRedirect`、`lqRecoverStall` → 后端；`lqFull := !allowEnqueue`、`lqEmpty := RegNext(validCount === 0)` → 顶层资源状态。

**向量 Load 相关**：

- **多槽分配机制（按 `numLsElem`）**：入队指针按 `enqNumber = Σ validVLoadFlow` 前进，每条 uop 计 `numLsElem` 个槽；分配以区间命中 `[lqIdx, lqIdx+numLsElem)` 写表（`enqCrossLoop` 显式处理跨回绕）；冲刷时 `redirectCancelCount = 被杀表项数 + 同拍被杀在飞入队 uop 的槽位数（lastEnqCancel）`。当前 `numLsElem` 恒 1（§4.3.2），该机制退化为「每 uop 一槽」。
- **`isvec` 置位**：入队时按 `LSUOpType.isVecMemOp(fuOpType)` 判定向量访存并写入（多槽时同一 uop 的所有槽同值）；仅用于性能统计（`QueuePerf` 单独统计向量占用）与调试打印，不参与任何控制判定。
- **完成写回**：向量 uop 经 `vldoutValid`（`uop.vecWen`，§5.5）置 `committed`，与标量共用 `updateAddrValid = ldoutValid ∨ vldoutValid`；出队、冲刷恢复对向量 / 标量 uop 完全同构。

### 7.2 LoadQueueRAR

> **概览**：RAR 防的是多核场景下「老 Load 读到了比年轻 Load 更新的数据」。乱序执行下，年轻 Load 可能先执行并从 L1 读到旧值（如 5）；随后其他核改写该地址并把它从本核 L1 拿走；老 Load 这时才执行，从 L2/内存读到新值 7——程序序在前的反而看到更新的值，违反内存模型。做法分四步：① **记录**——Load 执行时若身后还有未完成的老 Load，登记「我读过这个地址」；② **标记**——每当一行缓存离开 L1（被其他核的 snoop 拿走，或本 Cache 自己逐出），DCache 广播该地址，把读过该行的记录标记「你读的值可能已过期」；③ **检查**——每个 Load 执行时问一句：比我年轻的记录里，有没有人读过「已被拿走」的行？④ **修复**——有则老 Load 自己的结果是对的（保留），把它**之后**的所有指令（包括读到旧值的那个年轻 Load）全部冲掉重执行。**一句话：记录年轻 Load 读过的行，行被拿走时打标；违例时只重执行读到旧值的年轻指令，老 Load 的结果保留。**

**职责与组织**：96 项相联表 + FreeList（分配宽度 = `LoadPipelineWidth` = 3，释放宽度 4，**不预分配** `enablePreAlloc = false`）。地址以**哈希后的 16 位部分物理地址**存入 `LqPAddrModule` CAM（`numRead = numWrite = 3`，写 bank 数 `LoadQueueNWriteBanks` = 8，写延迟 `numWDelay` = 1，CAM 端口 3），不做 Cache Line 粒度检查。

**地址哈希 `genPartialPAddr`**（paddr 低 6 位——页内 64 B 行偏移——被完全丢弃；bit i 为若干位的异或折叠）：

- 低 5 位：`ppaddr_low(i) = paddr[6+i] ^ paddr[15-i]`，i = 0..4（即 paddr[6..10] ⊕ paddr[15..11]）；
- 高 11 位：`ppaddr_high(i) = paddr[6+i] ^ paddr[17+i] ^ paddr[28+i] ^ paddr[39+i]`，i = 0..10（第 4 项在 i = 9、10 时因 paddr[48]/[49] 不存在——`PAddrBits` = 48——被 `boundary` 丢弃，故实际覆盖 paddr[6..47] 各一次）；
- 结果 `Cat(high, low)`。

**表项字段**：

| 字段              | 复位            | 写入时机                                     | 功能                                            |
| --------------- | ------------- | ---------------------------------------- | --------------------------------------------- |
| `allocated`     | RegInit false | s2 分配置位；释放/撤销清除                          | 表项有效                                          |
| `uop.robIdx`    | Reg           | s2 分配                                    | 违例年龄比较（表项 Load 是否比查询 Load 老）                  |
| `uop.lqIdx`     | Reg           | s2 分配                                    | 释放判定键（`ldWbPtr` 是否已越过）                        |
| 哈希 paddr（CAM 内） | —             | s2 分配写入，**1 拍后** CAM 可见（`numWDelay = 1`） | release / 违例查询的匹配键                            |
| `released`      | RegInit false | 分配时给初值；release CAM 命中置位                  | 该 Load 读过的行副本已被其他核取走（DCache 收到 release/probe） |

**生命周期**：

1. **分配（Load s2 查询）**：`needEnqueue = query.req.valid ∧ isAfter(lqIdx, ldWbPtr) ∧ ¬cancelEnqueue`——**仅当该 Load 之后仍有未写回的更老 Load** 才需登记（都写回了就没有更老者可被坑）。`enq.ready = needEnqueue ? FreeList.canAllocate(offset) : true`；接受则 `doAllocate`、写 `allocated / uop / CAM`，并给 `released` 初值：  
   `released := nc ∨ (dataValid ∧ (release 同行命中于本拍 ∨ 上一拍))`。  
   NC Load 不参与一致性释放，永不违例，直接置 `released`；`release2Cycle = RegEnable(release, release.valid)` 把 1~2 拍窗口内的 release 折入初值，弥补 CAM 写入延迟（CAM 写入 1 拍后才可见，若不折初值，与分配几乎同时发生的 release 会漏标）。
2. **置 released（运行时）**：`io.release` 每拍占用 3 个 CAM 端口中的**最后 1 个**（`releaseMdata.takeRight(1)`）做整队行匹配，P1 `released(i) := RegNext(releaseMmask(last)(i) ∧ allocated(i) ∧ release.valid)`。每拍至多一条 release（`io.release` 是单 Valid），单端口足够。`released` 只置不清（表项释放即整体作废）。置位**不要求该 Load 已拿到数据**——miss 等待回填的 Load 同样被置位（源码注释明确要求）。
3. **释放**：`allocated ∧ (deqNotBlock ∨ needFlush)` → 清除并归还 FreeList，其中 `deqNotBlock = ¬isBefore(ldWbPtr, uop.lqIdx)`（所有更老 Load 已写回）。
4. **撤销**：Load s3 若发现该查询本无必要（该 Load 要重发 / 异常），经 `revokeLastCycle` / `revokeLastLastCycle` 释放 P-1 / P-2 拍分配的表项（`lastAllocIndex` 为寄存的分配结果）。

**违例查询（Load s2 发起，s3 收到应答）**：`resp.valid = RegNext(req.valid)`；匹配向量 `matchMask(i) = allocated(i) ∧ CAM.releaseViolationMmask ∧ isAfter(uop(i).robIdx, 查询.robIdx) ∧ released(i)`，寄存一拍后 `nuke = ParallelORR(matchMask)`。消费者为 Load s3，经 CSR `ldld_vio_check_enable` 门控后转为 `RedirectLevel.flushAfter`、目标为该 Load 自身 PC 的 rollback（§9.4）。

**判满与性能**：`io.lqFull := !(空闲数 ≥ 2 × LoadPipelineWidth)`——刻意保守，因为非对齐重发会一次性占用头尾一对表项，若只留最后几个槽，头占了槽尾立刻 Nack，会造成同一重发自旋。`io.validCount` = FreeList 已占数；`allowEnqueue`（占用数 ≤ size − 3，即空闲 ≥ LoadPipelineWidth）仅用于性能统计。

### 7.3 LoadQueueRAW

> **概览**：RAW 防的是「Load 漏读更老 Store 的写入」。Load 执行时，程序序在它之前的某条 Store 可能地址还没算出来，Load 抢先读了内存里的旧值；等 Store 地址算出来发现两者地址重叠，Load 读到的数据就是错的。做法：① Load 执行时若存在「地址未知的更老 Store」，登记自己读了什么、是否真拿到了数据；② 所有更老 Store 的地址就绪后，记录自动作废；③ Store 地址写回时回头查：比我年轻、且真拿到数据的记录中，地址与字节范围重叠者即违例；④ **从违例 Load 自身开始**冲刷重取——它读到的数据本身是错的，连自己一起作废（与 RAR 保留老 Load 相反），同时把这次违例报告给访存依赖预测器，下次让同类 Load 提前等待。**一句话：Store 地址一出现就回头查年轻的 Load，谁读了重叠数据就把谁连自己一起冲掉重取。**

**职责与组织**：56 项相联表 + FreeList（`enablePreAlloc = true`，见 §7.6）。两套 CAM，CAM 端口数 = `StorePipelineWidth` = 2，写 bank 8、写延迟 `numWDelay` = 2：

- `LqPAddrModule`：键 = `paddr[DCacheVWordOffset+23 : DCacheVWordOffset]` 即 **paddr[27:4]**（24 位，丢弃 64 B 行内 16 B 字偏移以下的 4 位）。`enableCacheLineCheck = true`：violation 比较时高 22 位（paddr[27:6]，行号）必须精确相等，低 2 位（行内 16 B 字偏移）在 `violationCheckLine`（= CBO 类访存的 `wlineflag`，`LSUOpType.isCboAll`，整行操作）时被通配；
- `LqMaskModule`：键 = 16 B 字节掩码，匹配 = `(查询掩码 & 表项掩码).orR`（重叠即命中）。

**表项字段**：

| 字段                                                | 复位            | 写入时机                    | 功能                                              |
| ------------------------------------------------- | ------------- | ----------------------- | ----------------------------------------------- |
| `allocated`                                       | RegInit false | s2 分配置位；释放/撤销清除         | 表项有效                                            |
| `uop.robIdx`                                      | Reg           | s2 分配                   | 年龄比较（Load 须比 Store 年轻）                          |
| `uop.sqIdx`                                       | Reg           | s2 分配                   | 释放判定键（`stAddrReadySqPtr` 是否越过）                  |
| `uop.isRVC / ftqPtr / ftqOffset / pc / debugInfo` | Reg           | s2 分配                   | 构造 rollback 重定向（目标 = Load 自身 PC、ftq 信息）与 MDP 训练 |
| CAM paddr                                         | —             | s2 分配写入，**2 拍后** CAM 可见 | Store 侧匹配键                                      |
| CAM mask                                          | —             | 同上                      | 字节重叠判定                                          |
| `datavalid`                                       | RegInit false | s2 分配（= 查询 `dataValid`） | 该 Load **确实取到了数据**（否则读到错值无从谈起）；未取数据的 Load 无需回滚  |
| `willRevoke`                                      | Wire（瞬态，不寄存）  | 撤销当拍                    | 撤销当拍屏蔽违例匹配，防止刚要释放的表项触发误回滚                       |

**生命周期**：

1. **分配（Load s2）**：`needEnqueue = query.req.valid ∧ stAddrReadySqPtr.isBefore(lqIdx) ∧ ¬cancelEnqueue`——**存在地址尚未就绪的更老 Store** 才登记。分配、写 CAM / uop / datavalid，`enq.ready` 同 RAR。
2. **释放**：`allocated ∧ (stAddrReadySqPtr.isNotBefore(uop.sqIdx) ∨ needFlush)`——所有更老 Store 地址就绪即可释放。撤销同 RAR。
3. **违例检测（Store 侧，STA s1 地址写回驱动，`detectRollback`，每 STA 端口一套）**：
   - P0：锁存 Store 的部分 paddr、`wlineflag`、掩码进 CAM 比较端口；`entryNeedCheck(j) = allocated(j) ∧ storeIn.valid ∧ isAfter(uop(j).robIdx, store.robIdx) ∧ datavalid(j) ∧ ¬needFlush(j) ∧ ¬willRevoke(j)`（寄存一拍）。
   - P1：`addrMaskMatch = paddrCAM ∧ maskCAM`；按 `RollbackGroupSize` = 8 分组做年龄矩阵选最老违例 Load，组间递归，`TotalSelectCycles = ceil(log2(56)/log2(8)) + 1 = 3` 拍。
   - P3：`rollbackLqWb.valid = 检出 ∧ DelayN(storeIn.valid ∧ ¬store.tlbMiss, 3)`——**Store 自身 TLB miss 时抑制回滚**（其地址尚不可信）。发出 `RedirectLevel.flush`、目标 = 违例 Load 自身 PC（附 ftq / isRVC / Store 侧 ftq 信息）的 `nuke_rollback`；两端口重定向经 `Redirect.selectOldestRedirect` 归并，最老者同时送 `io.mdpTrain` 训练 MDP（§11.1）。
4. **判满**：`io.lqFull := FreeList.empty`，反馈给 LRQ 作为 `C_RAW` 的唤醒条件之一；`allowEnqueue` 仅性能统计。


### 7.4 LoadQueueReplay（LRQ）

> **概览**：LRQ 是 Load 的「失败收容所 + 重试调度器」。Load 失败的原因五花八门：TLB 未命中、Cache 未命中、MSHR 满、bank 冲突、前递失败、等某个 Store 的地址/数据、等总线返回……若只在流水线里原地重试，要么堵死流水线，要么活锁。做法：① **收容**——所有本次执行不成功的 Load 进 LRQ，记下失败原因和「在等谁」；② **唤醒**——按原因分别盯着各自的解除条件（TLB hint、数据回填、Store 地址/数据就绪、RAR/RAW 有空位、总线完成……），条件一到解除阻塞；③ **重发**——每拍从解除阻塞者中挑「最重要的」（数据类原因优先，再挑程序序最老的）送回流水线入口重跑，失败就回来继续等，成功才释放表项；④ **兜底**——ROB 队头的 Load 卡了太久（2048 拍）就进入特殊模式强制放行，防止活锁。**一句话：记下每条失败 Load 在等什么，条件满足后按优先级把它们送回流水线，保证 Load 终会成功。**

**职责与组织**：保存所有无法在流水线内完成的 Load（s3 判定 `need_rep`），阻塞条件解除后重发；保证前进性。120 项 + FreeList（预分配），**按 `LoadPipelineWidth` 分 bank**：表项号 = `bank 内序号 × 3 + port`，每条 Load 流水线独占一个 bank 列（读/选择按 `getRemBits` 取 `i % 3 == port` 的表项），互不干扰。`enq.ready` 恒真，不可反压；溢出（新分配时 FreeList 空）为断言错误——依赖「LRQ 容量 = VLQ 容量」（§3.3）。

**表项字段**（120 项，每项一份）：

| 字段                                     | 复位                                                                   | 写入时机                                                                                     | 功能                                                                                                                                                                            |
| -------------------------------------- | -------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `allocated`                            | RegInit false                                                        | 新分配置位；重发成功 / 冲刷清除                                                                        | 表项有效                                                                                                                                                                          |
| `scheduled`                            | RegInit false                                                        | s0 选中置位；重发返回（`isLoadReplay`）清除                                                           | 已被选中、正在/即将重发，不参与再次选择                                                                                                                                                          |
| `uop`（`DynInst` 全量）                    | Reg                                                                  | 入队/复用时写入（异常向量清零）                                                                         | 重发所需全部信息：`robIdx / lqIdx / sqIdx / pc / ftqPtr / ftqOffset / isRVC / fuOpType / loadWaitBit / loadWaitStrict / ssid / storeSetHit` 等                                          |
| `vaddr`                                | Reg                                                                  | 入队                                                                                       | 重发虚地址（重发时 `fullva` 同填）                                                                                                                                                        |
| `cause`                                | RegInit 0（13 位）                                                      | 入队/复用时 = `rep_info.cause`                                                                | 重发原因向量（§9.1 编码即优先级）；正常释放时断言为 one-hot                                                                                                                                          |
| `blocking`                             | RegInit false                                                        | 入队时按原因给初值；运行时按唤醒条件清除                                                                     | 阻塞标志，`blocking = 1` 不参与重发选择                                                                                                                                                   |
| `strict`                               | RegInit false                                                        | 仅 `C_MA` 入队时 = `uop.loadWaitStrict`                                                      | MDP 严格等待（等**全部**更老 Store 地址，而非单条）                                                                                                                                             |
| `blockSqIdx`                           | Reg                                                                  | `C_MA`：`rep_info.addr_inv_sq_idx`；`C_FF`：`data_inv_sq_idx`；`C_RAW` / `C_SMF`：`uop.sqIdx` | 所等待的 Store                                                                                                                                                                    |
| `isNC`                                 | RegInit false                                                        | 入队 = `nc ∧ cause(C_UNCACHE)`                                                             | NC 重发标记（决定 `ncReplay`）                                                                                                                                                        |
| `vecReplay`（`VecReplayInfo`）           | Reg                                                                  | 入队                                                                                       | 向量重发字段：`isvec / isLastElem / is128bit / uop_unit_stride_fof / usSecondInv / elemIdx / alignedType / mbIndex / elemIdxInsideVd / reg_offset / vecActive / is_first_ele / mask` |
| `missMSHRId`                           | RegInit 0（log2Up(16+1) 位）                                            | 仅 `handledByMSHR` 时 = `rep_info.mshr_id`                                                 | `C_DM` 等待的 MSHR 编号（TileLink-D / l2_hint 匹配键）                                                                                                                                  |
| `tlbHintId`                            | RegInit 0（log2Up(loadfiltersize+1) 位）                                | `C_TM` 入队 = `rep_info.tlb_id`                                                            | `C_TM` 等待的 TLB hint 编号                                                                                                                                                        |
| `replacementUpdated` / `missDbUpdated` | RegInit false                                                        | 入队                                                                                       | 仅 `missDbUpdated` 透传给重发请求（避免重复计数）；`replacementUpdated` 只写不读（死状态）                                                                                                                                            |
| `replayCarryReg`                       | RegInit（`ReplayCarry`，路预测载体）                                         | 入队 = `rep_info.rep_carry`                                                                | 仅保存、不随重发请求发出（WPU 关闭，字段预留）                                                                                                                                                  |
| `dataInLastBeatReg`                    | RegInit false                                                        | 入队 = `rep_info.last_beat`                                                                | `l2_hint` 首/末拍选择依据                                                                                                                                                            |
| `storeIssueScoreBoard`                 | RegInit 0（每 Store 端口一个 4 位移位寄存器，`LoadDependenceScoreBoardWidth` = 4） | 有 Store 唤醒时载入低位，否则左移；无相关原因清零                                                             | 记录唤醒发生至今的「年龄」，与发射级取消信号（`og0/og1/s0/s1Cancel`）比对，识别**取消了的虚假唤醒**                                                                                                                |
| `replayResidenceCycles`                | RegInit 0（16 位饱和）                                                    | 新分配清零；驻留每拍 +1（饱和不回绕）                                                                     | 性能计时：首次分配到释放的驻留周期，重发不清零                                                                                                                                                       |
| `perfReplayCounter`                    | Reg（8 位）                                                             | 首次入队置 1；重发 +1                                                                            | 性能：单条 Load 累计重发次数直方图                                                                                                                                                          |

**生命周期**：

1. **入队（Load s3）**：`needEnqueue = valid ∧ ¬cancelEnq ∧ rep_info.need_rep`。
   - **新 Load**（`!isLoadReplay`）：从 FreeList 分配表项，写上表全部字段，`allocated := true`、`scheduled := false`；
   - **重发返回仍需重发**（`isLoadReplay ∧ need_rep`）：**复用** `enq.bits.schedIndex` 指向的原表项——`doAllocate = false`，重写 `uop / vaddr / cause / vecReplay` 等，清 `scheduled`；
   - **重发返回成功**（`isLoadReplay ∧ ¬need_rep`）：释放原表项（`allocated := false`，归还 FreeList）。
2. **`blocking` 初值**（按原因）：

| 原因                                                      | 入队时 blocking 初值                                                                                                |
| ------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| `C_BC` / `C_NK` / `C_DR` / `C_WF`                       | **false**（下一拍即可重发）                                                                                             |
| `C_MA`                                                  | true（无入队拍解除分支；同拍命中的地址唤醒最早在下一拍由运行时规则解除）                                                         |
| `C_FF`                                                  | true；但若本拍 `data_inv_sq_idx` 的生产者已就绪（Store 数据唤醒或 `storeDataWrite` 命中）则立即为 false                                 |
| `C_TM`                                                  | `!tlb_full ∧ ¬(本拍 tlb_hint 命中) ∧ ¬(非对齐头可用上一拍 hint) ∧ ¬(fast_tlb_hint 命中)`；`tlb_full`（TLB 满）时**不阻塞**，等资源释放后立即重试 |
| `C_DM`                                                  | 仅当 `handledByMSHR`：`!full_fwd ∧ ¬(本拍 D 通道命中 mshr_id) ∧ ¬(上一拍命中) ∧ ¬(非对齐头可用前两拍命中)`；未入 MSHR 的 miss 不在此置位         |
| 特殊模式（`specialModeRequest ∧ robIdx ≠ robHeadPtr ∧ C_TM`） | false（被 LoadUnit 特意杀掉的年轻队头请求不得等正常 TLB 唤醒）                                                                      |

1. **运行时解除阻塞**（每拍按 cause 逐项评估）：

| 原因          | 解除条件                                                                                                                                       |
| ----------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `C_MA`      | `stAddrReadySqPtr.isAfter(blockSqIdx) ∨ (¬strict ∧ stAddrReadyVec(blockSqIdx) ∧ blockSqIdx < physicalUpperSqIdx) ∨ sqEmpty`                |
| `C_FF`      | `stDataReadySqPtr.isAfter(blockSqIdx) ∨ stDataReadyVec(blockSqIdx) ∨ sqEmpty`                                                              |
| `C_TM`      | （延迟 1 拍的）`tlb_hint.resp` valid ∧ (`replay_all` ∨ `id === tlbHintId`)                                                                       |
| `C_DM`      | TileLink-D `loadWakeup`（延迟 1 拍）的 `mshrId === missMSHRId`；或 `l2_hint` 同拍命中——`isKeyword` 的 hint 选**末拍**生效、非 keyword 选**首拍**当拍生效（末拍命中寄存一拍后解除） |
| `C_RAR`     | `¬rarFull ∨ ¬isAfter(uop.lqIdx, ldWbPtr)`（RAR 有空或自己已是最老 Load）                                                                              |
| `C_RAW`     | `¬rawFull ∨ blockSqIdx.isNotAfter(stAddrReadySqPtr)`                                                                                       |
| `C_UNCACHE` | （延迟 1 拍的）`mmioWakeup` / `ncWakeup` 的 `lqIdx === uop.lqIdx`                                                                                 |
| `C_SMF`     | `blockSqIdx.isNotAfter(sqDeqPtr)`——`blockSqIdx` 为 Load **自己的 `sqIdx`**，即**所有更老 Store 都已出队**（其数据已入 Sbuffer/更下层）后重试，剩余字节由多源拼装补齐（§8.2）          |
| `C_MF`      | 恒假路径，`blocking := false`（源码内 `assert(false)`，待删除）                                                                                          |

另有 `fast_tlb_hint` 快路径：在 s0 每拍直接给匹配 id 的 `C_TM` 表项清 `blocking`（不等运行时评估）。  
**唤醒取消（仅性能计数）**：`storeIssueScoreBoard` 与 `wakeupToLRQCancel`（STA/STD 发射各级 `og0/og1/s0/s1Cancel`）比对产生 `storeAddrWakeupCancelVec` / `storeDataWakeupCancelVec`——当前**只进性能计数，不恢复 `blocking`**（「被取消的 Store 不触发重发」的防护为预留，未接线）。

   > **等待目标的粒度**：每个 LRQ 表项只有**一个** `blockSqIdx` 寄存器——同一时刻至多显式等待**一条** Store；多个 cause 并存时按优先级取指针（`C_MA` 的 `addr_inv_sq_idx` > `C_FF` 的 `data_inv_sq_idx` > `uop.sqIdx`，`LoadQueueReplay.scala` 的 `nextBlockSqIdx`）。「等待多条 Store」只以两种隐式形式出现：① **strict 模式**——`blockSqIdx = load.sqIdx − 1`，配合 `stAddrReadySqPtr.isAfter(...)` 这类**按序推进指针**条件，语义等价于「所有更老 Store 的地址（数据）就绪」；② 各解除条件中以队列为参照的析取项（指针越条件、`sqEmpty`）天然覆盖整个区间。唤醒侧同样每表项只做 one-hot 的单 Store `sqIdx` 匹配（源码断言唤醒源数 ≤ 1）。

1. **出队（重发）两级流水**：
   - **s0（选择）**：候选 = `allocated ∧ ¬scheduled ∧ ¬blocking`，先按原因类分级——高优先类 = `C_DM ∨ C_FF ∨ C_UNCACHE`（含上拍 l2 hint 刚解除者），bank 内任一高优先候选存在则低优先整列让路；每 bank 内再选最老：先按**程序序**（`uop.lqIdx` 匹配 `ldWbPtr + 0..3` 窗口，`OldestSelectStride` = 4，位置 0 命中优先于 1..3），无程序序命中则按 **AgeDetector**（40 项年龄矩阵，入队序最老）；最终 `Mux(程序序有效, 程序序, age)`。选中者置 `scheduled`。
   - **s1（发请求）**：寄存选择结果；取消条件 = 选中表项上一拍已被释放（`s1_flushed`）或本拍冲刷命中其 `robIdx`（`s1_needCancel`）。`s1_can_go = 冷却允许 ∧ (¬valid ∨ req.fire) ∨ 取消`。请求负载：`entrance`（`C_DM ∨ C_UNCACHE` → `replayHiPrio`，否则 `replayLoPrio`）、`uop`（`loadAddrMisaligned` 异常位强制清零）、`vaddr`、`size`（向量 = `alignedType`）、`mask`（向量 = `vecReplay.mask`，标量 = `genVWmask(vaddr, size)`）、`mshrId`、`replayQueueIdx`、`cause`、`forwardDChannel(= C_DM)`、`uncacheReplay(= C_UNCACHE)`、`ncReplay(= C_UNCACHE ∧ isNC)`、向量字段、`hasROBEntry = true`、`missDbUpdated`。
   - **冷却节流**：每端口 4 位计数器，`ColdDownCycles` = 16；阈值 `ColdDownThreshold` 为可调常量（默认 12）。连续重发或处于冷却期时计数递增，`replayCanFire = counter < threshold`，防止一个端口连续垄断重发带宽。
   - **向量重发请求重建**：`vecReplay.isvec` 为真时，重发请求按向量语义重建——`accessType.instrType := InstrType.vector`、`size := vecReplay.alignedType`（元素对齐类 5 值编码，§5.5，**不用** `LSUOpType.size` 重算）、`mask := vecReplay.mask`（**不用** `genVWmask` 重算），并回填 `elemIdx / mbIndex / reg_offset / elemIdxInsideVd` 四个流水线向量字段（`vecBaseVaddr/vecVaddrOffset/vecTriggerMask` 置 DontCare）。`vecReplay` 在**每次入队 / 重发返回时整体重写**（含 `isLastElem / is128bit / uop_unit_stride_fof / usSecondInv / vecActive / is_first_ele` 等保留位），重发返回复用表项时同样刷新。全部 `C_*` 阻塞 / 唤醒逻辑对向量与标量完全一致，LRQ 不因向量而特殊等待。设计意图是 strided / indexed 非连续访存由 `elemIdx` 迭代驱动逐 flow 重发（`isLastElem` 收尾），当前 LDU s3 侧这些字段的生产为 `DontCare`（§4.3.5），逐元素迭代尚未生效。
2. **冲刷**：`needCancel = robIdx.needFlush(redirect) ∧ allocated` → 释放并归还 FreeList。
3. **特殊模式（防活锁）**：观测窗口由「eligible 的 s4 重发请求写入 LRQ 且 `robIdx === robHeadPtr`」触发（`specialModeEligible` = 原因为 `C_TM / C_DR / C_DM` 的 s4 请求）；ROB 队头不动则 12 位计数器累计，达 **2048** 周期置 `specialMode` 并锁定 `specialRobIdx`；ROB 队头一动即清零退出。`io.specialMode` 寄存一拍后送 LoadUnit，由其**强制放行**卡死的队头 Load（配套 `specialModeRequest` 使重入的年轻请求不等 TLB 唤醒）。
4. **可观测性**：`debugTopDown` 用 `robHeadVaddr` 在 allocated 表项中匹配最老者，按 cause 分类上报 ROB 队头卡顿原因（tlbReplay / tlbMiss / loadVio / MSHR / otherReplay）；常驻计时器按 cause 聚合出 `replay_<cause>_release_latency_cycles / release_count / scalar_rob_head_blocked_cycles` 等事件。

### 7.5 LoadQueueUncache

> **概览**：非缓存访存（MMIO/NC）不能走普通 Cache 流水线，Uncache 缓冲是它们的专用小通道。关键区别：MMIO 是设备寄存器，读一次可能有副作用、不能白读，**必须等它走到 ROB 队头（确定不会再被撤销）才能发总线**；NC 是幂等的非缓存主存，**可以提前发**。做法：① MMIO/NC Load 执行后进入 16 个独立表项之一；② 按上述规则发总线；③ 返回的数据与错误码锁存进表项，并通知 LRQ 解除阻塞；④ 重发的 Load 回来时直接从表项旁路取走数据，无需第二次总线事务，表项释放。表项全满时把最老的被拒 Load 从前端重来。**一句话：MMIO 等到队头才发（安全），NC 提前发（高效），数据回来后原地交给重发的 Load。**

**职责与组织**：16 个**独立** `UncacheEntry` 模块（各自含完整状态机）+ FreeList（预分配，分配宽 3、释放宽 4）。NC 请求经 `TwoLevelRRArbiter` 轮询；**MMIO 请求（`mmioSelect` = 任一表项 `状态 ≠ s_idle ∧ req.mmio`）绕过仲裁器，绝对优先**，并直接驱动 `io.rob.mmioBusy`。

**表项字段**（每个 `UncacheEntry`）：

| 字段                        | 复位                  | 写入时机                                  | 功能                                                                                |
| ------------------------- | ------------------- | ------------------------------------- | --------------------------------------------------------------------------------- |
| `req_valid`               | RegInit false       | 入队置位；写回完成 / flush 清除                  | 表项被请求占用                                                                           |
| `req`（`LqWriteBundle` 全量） | Reg                 | 入队锁存                                  | `uop / vaddr / paddr / mask / nc / mmio / memBackTypeMM / rep_info` 等，总线事务与写回的数据源 |
| `uncacheState`            | RegInit `s_idle`    | 状态机转移                                 | 五态总线事务状态机（下表）                                                                     |
| `slaveAccept` / `slaveId` | RegInit false / Reg | `idResp.mid === entryIndex` 时锁存 `sid` | 总线返回的 outstanding id，用于把 `resp` 路由回本表项                                            |
| `uncacheData`             | Reg                 | `uncache.resp.fire` 锁存                | 总线返回数据（XLEN 宽；旁路时复制到 VLEN）                                                        |
| `nderr` / `derr`          | RegInit false       | `uncache.resp.fire` 锁存                | 总线致命错（→ `loadAccessFault`）/ 数据错（→ `hardwareError`）                                |
| `needFlushReg`            | RegInit false       | 在飞期间收到冲刷置位                            | 已发出的总线事务无法取消，冲刷**延迟**到响应返回后生效                                                     |

**状态机**（`s_idle → s_req → s_resp → s_wakeup → s_wait`）：

| 状态         | 动作                                                                                                                 | 转移                                                           |
| ---------- | ------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------ |
| `s_idle`   | 判 `canSendReq = req_valid ∧ ¬needFlush ∧ (req.nc ∨ robIdx === RegNext(rob.pendingPtr))`                            | 满足 → `s_req`；`needFlush` → 清表项（就地 flush）                     |
| `s_req`    | `uncache.req.valid`（cmd=`M_XRD`，addr=`req.paddr`，mask=`paddr[3] ? mask[15:8] : mask[7:0]`，id=表项号，nc、memBackTypeMM） | `req.fire` → `s_resp`；`needFlush` → 清表项                      |
| `s_resp`   | 锁存 `uncacheData / nderr / derr`                                                                                    | `resp.fire` →（`needFlush ∨ needFlushReg` → 清表项）否则 `s_wakeup` |
| `s_wakeup` | 发 `mmioWakeup` / `ncWakeup`（bits = `req.uop.lqIdx`，`¬needFlushReg` 门控），解除 LRQ 的 `C_UNCACHE` 阻塞                     | wakeup fire → `s_wait`；冲刷 → 清表项                              |
| `s_wait`   | 输出 `ncOut` / `mmioOut`（uop、paddr、data、异常位）与 `mmioRawData{lqData, uop, addrOffset=paddr[2:0]}`，等待 LoadUnit 旁路匹配消费   | `writeback = nc ? ncOut.fire : mmioOut.fire` → 清表项；冲刷 → 清表项  |

**入队（容器级）**：输入为 Load s3（`ldu.ldin ∧ rep_info.mmioOrNc`），两级——P1 用 `HwSort` 按 `robIdx` 排序，P2 确认入队：`s2_enqueue = s2_valid ∧ ¬exception ∧ ¬(need_rep ∧ ¬mmioOrNc) ∧ (mmio ∨ nc)`，再经 FreeList 分配写入选中表项；`req.ready` 恒真。

**数据旁路（重发 Load 免二次总线事务）**：每条 Load 流水线一个 `bypass(w)`：s0 携带 `{lqIdx, isNCReplay, isMMIOReplay}`，与各表项在飞的 `ncOut` / `mmioOut`（均要求 `状态 === s_wait`）按 `lqIdx` 做 CAM 匹配；s1 返回 `paddr`，s2 返回 `{data = Fill(VLEN/XLEN, uncacheData), nderr, derr}`；被匹配的表项 `ready` 拉高即完成写回并释放。

**释放**：`(mmioSelect ∧ mmioOut.fire) ∨ ncOut.fire ∨ flush` → 归还 FreeList。

**满（Nack）处理**：FreeList 分配失败时（`reqNeedCheck`），经 `selectOldestRedirect` 选出最老被拒者，P1 过滤「已被当前/前两拍冲刷杀掉」后发 `nack_rollback`：`RedirectLevel.flush`、目标为其自身 PC——该 Load 从前端重取重执行（§9.4）。

**异常上报**：`io.exceptionInfo = RegNext(writeback)` 选出的表项，`nderr → loadAccessFault`、`derr → hardwareError`，附 robIdx / vaddr / gpaddr 等。

**向量访存相关**：LoadUnit s2 对向量访存命中非缓存区直接判访问错（`afVectorUncache = isVector ∧ isUncache`，§5.5），因此**向量 Load 不会以 `C_UNCACHE` 原因进入本缓冲**——LoadQueueUncache 对向量透明，其表项与状态机只服务标量 NC/MMIO。这是 v3 的功能边界：RVV 向量访存不支持 MMIO/NC 地址空间（落入即异常）。

### 7.6 支持结构：LoadQueueData 与 FreeList

> **概览**：这两个是「零件库」而非队列。LoadQueueData 提供带比较器（CAM）的寄存器阵列，供 RAR/RAW 存放**用于匹配的地址键**（不存 Load 数据）；FreeList 是通用的表项号分配器，让 RAR/RAW/LRQ/Uncache 都能「有空位就分配、条件满足就释放」，把物理表项号与程序序解耦。**一句话：一个提供「按地址找表项」的硬件，一个提供「要个空位」的服务。**

**LoadQueueData（LoadQueueData.scala）**：**不是** Load 数据缓冲，而是带 CAM 能力的寄存器堆库族，存放 Load 侧**匹配键**：

| 模块                    | 键内容                           | 比较语义                                                                                                                                                        |
| --------------------- | ----------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `LqPAddrModule`       | 部分物理地址（RAR 16 位哈希 / RAW 24 位） | 三组 CAM 口：`violationMmask`（违例，可选 Cache Line 粒度：高 `cacheLineOffset` 位相等 ∧（整行标记 ∨ 低位相等））、`releaseViolationMmask`（RAR 查询，精确相等）、`releaseMmask`（release 行匹配，精确相等） |
| `LqMaskModule`        | 字节掩码（VLEN/8 = 16 B）           | 重叠比较 `(查询 & 表项).orR`                                                                                                                                        |
| `LqVAddrModule`       | 虚地址                           | 页 Tag + 16 B 字偏移比较（**当前无使用者**）                                                                                                                              |
| `LqRawDataModule`（基类） | 任意数据                          | 纯寄存器阵列：读 = `RegEnable`（1 拍）；写按 `numWBank`（= 8）分 bank、经 `numWDelay`（RAR 1 / RAW 2）拍延迟写入；同拍同址双写断言                                                             |

使用者仅 RAR 与 RAW。Load 的写回数据直接进寄存器堆 / 向量合并缓冲，非缓存 Load 的数据存于 `UncacheEntry`。

**CAM 结构清单**：LSQ 中**实例化的 CAM 阵列共 3 个**，全部出自 `LoadQueueData.scala`（`LqRawDataModule` 基类）。每个模块内部定义三组比较口（`violationMmask` / `releaseViolationMmask` / `releaseMmask`），实际接线的组见下表：

| # | 所属模块 | CAM 阵列 | 键 | 表项数 | CAM 端口 | 接线的比较组 | 用途 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | LoadQueueRAR | `LqPAddrModule` | 16 位哈希部分物理地址 | 96 | 3 | `releaseViolation` ×3；`release` ×1（仅最后端口） | 前者：Load s2 违例查询「谁读过这一行」；后者：DCache 行释放匹配，置 `released`（§7.2） |
| 2 | LoadQueueRAW | `LqPAddrModule` | paddr[27:4]（24 位） | 56 | 2 | `violation` ×2（Cache Line 粒度检查，`wlineflag` 通配行内 2 位） | STA s1 store 地址写回时查「更年轻、已取数的 Load 是否读过重叠行」（§7.3） |
| 3 | LoadQueueRAW | `LqMaskModule` | 字节掩码（16 B） | 56 | 2 | `violation` ×2 | 与 #2 的命中向量相与的字节重叠判定 |

未接线的比较组：RAR 的 `violation` 组（RAR 不做 store 侧检查）、RAW 两模块的 `releaseViolation` / `release` 组，以及整个 `LqVAddrModule`（定义存在、**无任何实例化**）。

**功能等效 CAM 的手写并联比较器**（非 `LoadQueueData` 家族，由普通比较器阵列构成）：

| 位置 | 匹配键 | 用途 |
| --- | --- | --- |
| LoadQueueUncache 旁路 | `lqIdx`，对 16 个表项的在飞 `ncOut` / `mmioOut`（每 Load 流水线端口一路） | 重发的 MMIO/NC Load 就地取回总线数据（§7.5） |
| LoadQueueReplay 唤醒 | `blockSqIdx` vs Store 地址/数据唤醒 `sqIdx`；`uop.lqIdx` vs `mmioWakeup` / `ncWakeup`；`missMSHRId` vs TileLink-D `loadWakeup` 与 `l2_hint` 源 id；`tlbHintId` vs `tlb_hint.id` | 各重发原因的唤醒匹配（§7.4） |
| PSQ ForwardModule | 64 表项虚地址匹配（同 16 B / 跨 16 B / CBO 整行）＋ s2 物理地址复检 | Store→Load 前递的核心查找（§7.8） |
| UnalignQueue | 2 表项 paddr 匹配 ∧ `sqIdx.isBefore` | 跨页第二页命中 → 前递判 `forwardInvalid`（§6.6） |

> 辨析：LRQ 的 `AgeDetector`、RAW 的分层年龄选择、ForwardModule 的 `findYoungest` 是**命中向量上的年龄/优先选择逻辑**，不是 CAM；Sbuffer 前递的 vtag+ptag 匹配是真正的 CAM，但属于 Sbuffer（§6.7），不计入 LSQ。

**FreeList（FreeList.scala）**：RAR / RAW / LRQ / Uncache 共用的乱序表项分配器，把物理表项号与程序序解耦，使表项在条件满足时即可释放。

- **结构**：`freeList`（size 项寄存器，存空闲表项号，复位 0..size−1）+ `headPtr`（分配端）/ `tailPtr`（回收端）循环指针 + `freeSlotCnt`。`validCount = size − freeSlotCnt`，`empty = freeSlotCnt === 0`。
- **分配（两阶段）**：`allocateReq(w)` 常有效做投机预览；`canAllocate(offset)` 判 `headPtr + 前序请求数 + offset` 未越过 `tailPtr`；`allocateSlot(offset) = freeList(headPtr + offset)`；`doAllocate` 确认后 `headPtr += PopCount(doAllocate)`。
- **释放（两段寄存流水）**：`io.free`（size 位掩码，可多位同拍释放）→ `freeMask` 寄存（第一拍）→ 按 `freeWidth` = 4 路余数交织（`getRemBits`）各自 `PriorityEncoderOH` → `freeReq` / `freeSlotOH` 再寄存一拍 → 写 `freeList(tailPtr + offset)`、`tailPtr += 释放数`。即释放的槽号约 **2 拍后**才可被分配。
- **预分配模式（`enablePreAlloc`，RAW / LRQ / Uncache 使用）**：维护 `allocateWindow[2N]`（= `freeList[headPtr .. headPtr+2N−1]` 的快照），`canAllocate = RegEnable(headPtr + 本拍已确认分配数 + offset < tailPtr)`——**寄存后的占用判断**，因此流水线看到的「满 / 可分配」反映的是**上一拍**状态：各队列必须在容量上留余量（如 RAR 的 `lqFull` 要求空闲 ≥ 6），而非精确判满。RAR 用非预分配模式（精确组合判断）。

### 7.7 VirtualStoreQueue（VSQ）

> **概览**：Store 一旦对核外可见就无法撤销，所以只能按程序序、且确认「不会再出错」后才能放行——VSQ 就是 Store 的「程序序账本 + 安全审批处」。做法：① 每条 Store uop 分发时登记一项（向量占多个物理槽），记住 robIdx；② 两种「安全」判定——ROB 退休（彻底安全）与预提交（已是 ROB 队头、更老的都完成了，虽未退休也可提前开始排空）；③ 把「安全的物理位置」传给物理队列去执行放行；④ 预测错误冲刷时，标记要杀的表项、回滚尾指针，并借助「每项一个快照」记录的物理位置直接算出恢复后的物理指针（无需逐项重算）。**一句话：决定每条 Store 何时从「推测」变为「可放行」，并能在冲刷后把账本和物理指针一起恢复。**

**职责与组织**：Store 的**逻辑队列**，每条 Store uop 一项（向量 uop 按 `reqNum` 个物理槽一对多映射到 `[reqStartPtr.sqIdx, reqEndPtr.sqIdx)`），负责分配、提交/退休顺序、预提交与重定向恢复；本身不保存 Store 数据。容量 = `StoreQueuePhysicalSize × StoreQueueMultiple` = 128 虚拟表项。

**表项字段**：

| 字段                                 | 类别   | 复位            | 写入时机                   | 功能                                           |
| ---------------------------------- | ---- | ------------- | ---------------------- | -------------------------------------------- |
| `allocated`                        | ctrl | RegInit false | 入队置位；退休 / 预提交跳过 / 冲刷清除 | 虚拟表项占用                                       |
| `robIdx`                           | data | Reg           | 入队                     | 退休判定（`isBefore(robIdx, robHeadPtr)`）与冲刷判定键   |
| `uopIdx`                           | data | Reg           | 入队                     | uop 序号（调试）                                   |
| `reqNum`（`NumLsElem`）              | data | Reg           | 入队 = `numLsElem`       | 该 uop 占用的**物理槽个数**（标量恒 1）；物理指针前进量、退休量的基本单位   |
| `snapshotQueue[128].entryEndSqIdx` | 快照   | Reg           | 入队（每项都是快照点）            | 该表项入队结束时的**物理** `sqIdx`（= `reqEndPtr.sqIdx`） |

**指针**：`enqPtrVec[8]`（`LSQEnqWidth`）、`deqPtrVec[8]`（`CommitWidth`）、`preCommitPtr`、`physicalQueueEnqPtr`（物理尾）、`toPhysicalQueueRetirePtr`（物理退休指针）、状态机 `state ∈ {idle, release, walk}`、`allowEnqueue`。快照间隔 `StoreQueueSnapshotInterval` 源码**硬性要求 = 1**（每项一个快照），因此 `getEntryEndSqIdx(ptr) = snapshotQueue[ptr].entryEndSqIdx` 直读；若放宽需按组内 `reqNum` 前缀和重建（源码已留有通用实现）。

**生命周期**：

1. **分配**：`canEnqueue = valid ∧ needAlloc ∧ canAccept`；`canAccept = allowEnqueue = enqPtr.head ≥ deqPtr.head ∧ state === idle`。逐槽写 `allocated / robIdx / uopIdx / reqNum` 与快照；`resp(i).physicalQueuePtr := reqStartPtr.sqIdx`（预计算值原样回传校验）；`physicalQueueEnqPtr := 本拍最后一个入队 uop 的 reqEndPtr.sqIdx`。遍历期间（`state ≠ idle`）拒绝入队。
2. **退休（ROB 退休驱动；每拍运行、与状态机无关；`release` 态仅用于冲刷恢复时先扫掉队头已退休表项）**：`robHeadPtr = RegEnable(rob.pendingPtr, idle)`；每拍从 `deqPtrVec` 扫 8 项，`retireBaseVec(i) = isBefore(robIdx, robHeadPtr) ∧ allocated`，与「已被物理出队路径提前释放」的 `preCommitRelease(i)`（见 5）合并成进位链 `retireCarryVec`，P1 `deqPtrVec += retireCount`。同时 `toPhysicalQueueRetirePtr += RegNext(Σ retired 表项的 reqNum)` → `io.toPhysicalQueue.retiredPtr`（**物理**退休指针，按槽计数），断言其等于 `getEntryEndSqIdx(deqPtr.head − 1)`。
3. **预提交（事件驱动）**：`preCommitMoveValid = dataEntries(preCommitPtr).robIdx === robHeadPtr ∧ allocated`——`robIdx` 等于 ROB 队头者允许**在退休前**排空。`preCommitPtr` 每拍 +1 推进（不超过 enqPtr；重定向时回退到 `deqPtrNext.head`；落后 deqPtr 时跟随 deqPtr）。输出 `io.toPhysicalQueue.preCommitPtr{valid, bits = getEntryEndSqIdx(preCommitPtr)}`（寄存一拍），PSQ 据此把队头之前的 Store 置 `committed`（§7.8 提交扫描）。
4. **重定向恢复（`idle → release → walk`，P0–P4）**：
   - P0（`redirectReg.valid = RegNext(redirect) ∧ idle ∨ walk`）：逐项 `needCancel(i) = robIdx.needFlush(redirectReg) ∧ allocated` → 清 `allocated`。若有已退休表项压在队头（`headIsRetired`），先进 `release` 态把它们 retirement 扫掉再 `walk`。
   - P1：`cancelCount = PopCount(needCancelReg)`，`enqPtrVec −= cancelCount` 回滚；捕获 `redirectLastValidPtr = enqPtrVec.head − (cancelCount + 1)`（最后一个存活表项）。
   - P2：`redirectRecoverPtr = 非空 ? getEntryEndSqIdx(redirectLastValidPtr) : toPhysicalQueueRetirePtrNext`——存活尾部的**物理结束指针**。
   - P3：`io.toPhysicalQueue.redirectPtr.valid`（同时回灌 `LsqEnqCtrl.sqRedirectPtr`）；PSQ 寄存该指针。
   - P4：PSQ 按 `[deqPtr, redirectPtr)` 保留区间清除越界表项的 `addrValid / dataValid / hasException`，`addrReadyPtr / dataReadyPtr` 跳到 `redirectPtr`。
   - 全程 `io.sqRecoverStall = state ≠ idle ∨ needCancelRegValid ∨ redirectLastValidPtrValid ∨ redirectPtrValid`（共 4 拍）拉住 Dispatch。
5. **preCommitRelease（物理出队反授虚拟队列）**：对 `deqPtrVec` 前 `EnsbufferWidth` = 2 项，若 `PSQ.deqPtr ≥ getEntryEndSqIdx(该项) ∧ deqCount.valid ∧ allocated`，说明该表项已从物理队列排空（如 Sbuffer 写成功），即使尚未「退休」也允许跳过——并入 `retireCarryVec`，防止退休扫描被已空表项卡死。源码 `require(CommitWidth ≥ EnsbufferWidth)` 保证扫描窗口覆盖全部跳过项。

   > **两段释放顺序（与 PSQ 的关系）**：同一条 Store 的**物理槽位**与**虚拟表项**并不同时释放——PSQ 槽位先于 VSQ 表项：槽位在**排空**时释放（最早于预提交，即 ROB 队头处），VSQ 表项在**退休**时释放、或被上面的 `preCommitRelease` 提前跳过。固定顺序为：排空（槽位可复用）→ 退休 / 跳过（表项释放），`preCommitRelease` 是两者的桥——否则退休扫描会滞留在已排空表项之后。被释放的槽位由晚 64 个虚拟位置的 Store（`sqIdx.value` 相同）复用，其可填性由 PSQ 侧发射时的窗口检查保证（§7.8）。全空条件为三指针汇合：`deqPtr === commitPtr === retiredPtr`。

**向量 Store 相关**：

- **表项粒度 = uop**：向量 Store 指令经 §4.3 拆为多条 STA uop，每条各占一个 VSQ 表项（`reqNum = numLsElem`，当前恒 1），`robIdx` 相同、`uopIdx` 递增；ROB 退休时退休扫描按表项逐条消费（`retireBaseVec` 以 `robIdx` 匹配，同指令的多表项同拍或先后成链推进 `retireCarryVec`）。
- **多槽记账（`reqNum` > 1 预留）**：物理退休指针按 `Σ 已退休表项的 reqNum`（`retiredReqNumReg`）前进；`getEntryEndSqIdx` 用「快照组首项 `entryEndSqIdx` + 组内前序 `reqNum` 前缀和」重建任意虚拟表项的**物理**结束 `sqIdx`，冲刷恢复（P2 `redirectRecoverPtr`）与预提交指针均基于它。当前 `reqNum = 1` 时该重建退化为直读快照。
- VSQ 本身不区分标量 / 向量表项（无 `isVec` 字段）；向量语义完全落在 PSQ 表项与出队通路（§7.8）。


### 7.8 PhysicalStoreQueue（PSQ）

> **概览**：PSQ 是 Store 的「实体仓库 + 出货口」。Store 的地址和数据由两条流水线分别送达（STA/STD 拆分），PSQ 负责收料、给 Load 前递、按序出货。做法：① **收料**——地址与数据都到账、无异常、且 VSQ 判定安全（提交扫描）后，标记「可放行」；② **前递**——Load 查询时，在程序序位于它之前的 Store 中找地址重叠、最年轻的一条，把数据按字节对齐后交给 Load；数据没到、地址有歧义、跨页等一律判失败让 Load 重发（宁可重发，不给错数据）；③ **排空**——队头 Store 按类型分流：普通 Store 进 Sbuffer，NC/MMIO 出总线，CBO 缓存管理按各自状态机执行；严格按程序序，队头是 MMIO/CBO 时阻塞所有更年轻 Store；④ 辅助——跨页 Store 的第二页地址存 `UnalignQueue`，出队与 Sbuffer 之间有小 FIFO 解耦时序。**一句话：收地址和数据、给 Load 前递、按序把安全的 Store 送出核外。**

**职责与组织**：64 项循环队列，保存 Store 实体（地址、数据、属性），提供 Store→Load 前递（`ForwardModule`，§8），并按序把已提交 Store 排空到 Sbuffer / 非缓存通路 / CMO 通路（`DeqModule`）。**数据项与控制项分离**；物理出队指针 `deqPtr` 与读指针 `rdataPtr` 分离（出队是多拍过程，`rdataPtr` 可超前以预读后续表项；MMIO/CBO 处二者重合）。

**数据表项 `SQDataEntryBundle`**（无需复位，每条 Store 重写）：

| 字段           | 宽度               | 写入时机                            | 功能                                                                         |
| ------------ | ---------------- | ------------------------------- | -------------------------------------------------------------------------- |
| `uop.uopIdx` | `UopIdx`         | STA s1                          | uop 序号（调试）                                                                 |
| `size`       | 操作数宽度编码          | STA s1                          | 1/2/4/8/16 字节，决定 `byteEnd`                                                 |
| `vaddr`      | `VAddrBits`      | STA s1                          | 全虚地址；**低 12 位兼作物理页内偏移**（`paddr = Cat(paddrHigh, vaddr[11:0])`）             |
| `paddrHigh`  | `PAddrBits − 12` | STA s1（跨页第二地址除外，见 UnalignQueue） | 物理地址高位                                                                     |
| `byteMask`   | 16 位             | STA s1（向量连续访存存无偏移掩码，前递时再旋转）     | 字节写使能                                                                      |
| `data`       | `VLEN` = 128 位   | STD / VStd 写回                          | Store 数据；`cbo.zero` 强制写 0                                                  |
| `memoryType` | 3 位              | STA s2（PMP/PMA + PBMT 判定后）      | 5 值编码（§10.2），由 `Cat(!memBackTypeMM, mmio, nc ∨ !memBackTypeMM)` 合成（源码附真值表） |
| `cboType`    | 2 位              | STA s1                          | clean / flush / inval / zero                                               |
| `prefetch`   | 1 位              | STA s2（= `cacheMiss`）           | 附带预取提示                                                                     |
| `isHyper`    | 1 位              | STA s1                          | Hyper 访存标记                                                                 |

**控制表项 `SQCtrlEntryBundle`**（需复位）：

| 字段             | 复位            | 置位 / 清除时机                                                    | 功能                                 |
| -------------- | ------------- | ------------------------------------------------------------ | ---------------------------------- |
| `addrValid`    | RegInit false | STA s1（`isLastRequest ∧ ¬tlbMiss`）；出队 / 冲刷清除                 | 地址已写入                              |
| `dataValid`    | RegInit false | STD 写回；出队 / 冲刷清除                                             | 数据已写入                              |
| `waitStoreS2`  | RegInit false | STA s1 置位；STA s2（`storeAddrInRe`，寄存一拍）清除                     | 等待 s2 的 PMP / 内存类型回填，期间不许提交        |
| `hasException` | RegInit false | STA s2 置位（或保持）；出队 / 冲刷清除                                     | 带异常的 Store 不许 `committed`          |
| `cross16Byte`  | Reg（每条重写）     | STA s1                                                       | 跨 16 B 非对齐（出队时拆两笔 Sbuffer 写）       |
| `isCbo`        | Reg（每条重写）     | STA s1                                                       | CBO 请求（`cboType` 另存）               |
| `handleFinish` | RegInit false | STA s1 清零；`rdataPtr` 队头处 `writeBack.fire` 或 NC `idResp` 到达置位 | NC/MMIO/CBO 已完成核外交互，允许 `deqPtr` 前进 |
| `committed`    | RegInit false | 提交扫描置位；`deqPtr` 前进后清除                                        | 可安全对核外可见（提交扫描见下）                   |
| `vecInactive`  | RegInit false | 向量拆分路径置位（§4.3.5，当前未接线，运行期恒 false）            | 向量被 v0/vl 屏蔽的 inactive 元素槽：无地址无数据，视为「就绪」直接跳过提交与出队（见下） |
| `allValid`     | 派生            | —                                                            | `addrValid ∧ dataValid`            |

**指针**：`deqPtrExt[2]`、`rdataPtrExt[2]`（`EnsbufferWidth` = 2）、`commitPtrExt[4]`（`PhysicalStoreQueueCommitSize` = 4）、`addrReadyPtr` / `dataReadyPtr`（步长 4 推进）、`enqPtr`（**借用** VSQ 的 `physicalQueueEnqPtr`，本模块不持有）、`physicalQueueUpper = RegNext(deqPtrExtNext.head + 64)`（当前物理窗口上界）。`validCount` = `max(addrReadyPtr, dataReadyPtr)` 与 `deqPtr` 之差；`virtualValidCount` = `enqPtr − deqPtr`（≤ 128）；`allowEnqueue = RegNext(virtualValidCount) ≤ 128`。

**槽位生命周期：Dispatch 预留、按需填充、乱序写 / 按序读**。槽位归属在 **Dispatch** 即定（分配 `sqIdx`；`enqPtr` 借自 VSQ，本模块没有任何分配动作），内容则由 STA s1/s2 与 STD 写回**按需**填充——两半的到达次序任意（甚至「数据先到、地址未到」），`addrValid / dataValid / waitStoreS2` 正是乱序到达与按序消费之间的调和标记。由此产生两个不同含义的「满」：

- **Dispatch 停顿**：`allowEnqueue`（基于**排空指针**，≤ 128）经 `sqFull` 反馈 `LsqEnqCtrl`，令 Dispatch 停止命名新 Store；**已分发的 Store 不受影响**——槽位已预留。
- **发射拒绝**：物理窗口只有 64 槽，发射守卫 `sqIdx.withInPhysicalQueue(sqDeqPtr)`（`NewStoreUnit.scala:139`，在发射队列 sink 处置位）要求槽位落在 `[sqDeqPtr, sqDeqPtr+64)` 之内。当目标槽位仍被未排空的更老 Store 占用（`p` 与 `p+64` 虚拟位置共用同一物理槽是允许出现的典型情形），该 Store 在 s0 被判 `illegalIssue` → `kill` → 经 `feedBackSlow` 从发射队列**重发**（§9.6）——等效于「发射时停顿并重试」。稳态下 Dispatch 停顿通常先于 64 槽上限起作用；`illegalIssue` 是突发路径的兜底（此时 PSQ 侧还会断言 `out of range uop issue`）。

槽位的**去分配** = 被 `deqPtr` 越过（排空信用来源见下）；冲刷路径例外地直接清除 `[deqPtr, redirectPtr)` 之外的表项。所有消费均按序：提交扫描按 `commitPtr` 链式推进、排空只读 `rdataPtr / deqPtr` 队头、就绪指针只越过**连续**就绪的槽位——故 PSQ 是一个**带乱序写端口的按序循环缓冲**：环位置即程序序，竞争的 STA/STD 是写端口。

**写入（来自流水线）**：

- **STA s1（`fromStoreUnit.storeAddrIn`）**：按 `sqIdx.value` 选中表项写 `vaddr / paddrHigh / byteMask / size / uop` 与 ctrl（`addrValid`、`cross16Byte`、`isCbo` + `cboType`、`isHyper`、`handleFinish := false`、`waitStoreS2 := true`）。`byteMask = UIntToMask(selectMask(byteStart, byteStart+size))`；跨 16 B 的第一笔（`!isLastRequest`）写 SQ 地址项；**第二笔**（unalign tail，`isLastRequest ∧ cross16Byte`）不写 SQ 地址项，若跨页（`cross4KPage`）则把第二页物理地址写入 `UnalignQueue`。
- **STA s2（`fromStoreUnit.storeAddrInRe`，s1 寄存一拍）**：写 `prefetch / hasException / memoryType`，清 `waitStoreS2`。`memoryType` 编码即 §10.2 的 5 值。
- **STD（`storeDataIn`）**：写 `data`（`cbo.zero` 强制 0）并置 `dataValid`。
- **冲刷防护**：所有置位均以 `¬needCancel(i)` 门控；`redirectNeedClean`（VSQ redirect 有效且窗口越界）时，保留区间 `[deqPtr, redirectPtr)` 之外的表项清 `addrValid / dataValid / hasException`，且就绪指针推进被 `redirectNeedClean` 冻结（已 `committed` 者除外）。

**就绪指针推进（步长 4）**：`addrReadyPtr` / `dataReadyPtr` 每拍最多 +4，条件 `(addrValid ∨ vecInactive)`（数据侧同）`∧ ptr ≠ physicalQueueUpper ∧ (¬redirectNeedClean ∨ committed)`；重定向时若已越过恢复点则直接跳到 `redirectPtr`。输出 `stAddrReadySqPtr` / `stDataReadySqPtr`（组合，不寄存）与 `stAddrReadyVec` / `stDataReadyVec`（`GatedValidRegNext` 寄存一拍）给 Load 侧，驱动 RAW 的分配/释放与 LRQ 的 `C_MA / C_FF` 唤醒。

**提交扫描（宽度 4）**：`commitVec(i)` 链式（`i` 依赖 `i−1`）置位条件：  
`(commitPtrExt(i).isBefore(VSQ.preCommitPtr.bits) ∧ VSQ.preCommitPtr.valid ∨ commitPtrExt(i).isBefore(VSQ.retiredPtr)) ∧ ptr ≠ physicalQueueUpper ∧ ¬hasException ∧ ¬waitStoreS2 ∧ allValid ∨ vecInactive`  
即：表项严格早于「ROB 队头 Store 的物理结束指针」（预提交）或早于退休指针，且地址数据齐、无异常。置位即 `ctrlEntries.committed := true`；`commitPtrExt += commitCount`；`deqPtr` 前进后对应表项 `committed` 清除（一次生命周期闭环）。

**DeqModule（出队状态机与数据通路）**：

- **force_write**：虚拟占用 `valid_cnt ≥ ForceWriteUpper`（= 64 − 4 = 60）拉起 `sbufferCtrl.req.forceWrite`；`≥ ForceWriteLower`（60 − 5 = 55）时保持，寄存一拍输出。使 Sbuffer 阈值下调加速排空。
- **非缓存 / CBO 仅在队头处理**（`rdataPtr === deqPtr`）：
  - **CBO 状态机**：`idle →(cboCanHandle = allValid ∧ ¬hasException ∧ isCbo ∧ committed)→ zero ? writeZero : flushSb`；`writeZero →(整行零写入 Sbuffer 成功)→ flushSb`；`flushSb`（拉 `sbufferCtrl.req.flush`）`→(Sbuffer 空 ∧ EnterSbufferQueue 空)→ zero ? writeback : sendReq`；`sendReq →(toDCache.req.fire，addr=paddr、opcode=cboType)→ waitResp`；`waitResp →(resp.fire，锁存 corrupt/denied)→ writeback`；`writeback →(writeBack.fire)→ idle`。
  - **非缓存状态机**：`idle →(uncacheCanHandle = ¬cacheable ∧ ¬isCbo ∧ allValid ∧ ¬hasException ∧ committed)→ sendReq`；`sendReq →(toUncacheBuffer.req.fire：cmd=M_XWR，vaddr/paddr，data/mask 按 vaddr[3] 取高低 8 字节半字，robIdx = VSQ.headRobIdx，memBackTypeMM = isMemoryRegion，nc = isNC，id = rdataPtr.value)→ NC ? waitReqAck : waitResp`；`waitReqAck →(idResp 且非 2LQ)→ idle`（置 `handleFinish`，直接完成）；`waitResp →(resp.fire，锁存 corrupt→hardwareError / denied→storeAccessFault)→ writeback`；`writeback →(writeBack.fire 送 ROB)→ idle`。
  - `io.toRob.mmioBusy := 非缓存状态机 ≠ idle`（不含 CBO）：仅豁免 ROB 的 commit-stuck 关键错误计数，**不门控提交**；MMIO/NC 真正卡住 ROB 的机制是写回依赖——SQ 到 `writeback` 态才发 `io.writeBack`，ROB 未收到写回不能退休该 Store。
- **Cacheable 出队（→ EnterSbufferQueue → Sbuffer）**：数据/掩码按 `0 − vaddr[3:0]` 循环右移对齐 16 B；`cross16Byte` 队头拆两笔（port0 低 16 B + port1 高 16 B，`paddrHigh = 队头 16 B 对齐地址 + 16`）；**跨页**队头的 port1 物理地址改取 `UnalignQueue` 队头（要求 `rdataPtr === UnalignQueue.head.sqIdx`）。`toSbufferValid` 门控：`¬uncacheStall（cacheable）∧ ¬cboStall ∧ ¬unalignStall（port1 自身也是跨 16 B 头则让位）∧ committed ∧ ¬vecInactive`；跨 16 B 头还要求 `EnterSbufferQueue` 为空（`require(EnsbufferWidth == 2)`）。`wline = isCbo ∧ cbo.zero`；port0 的 `deqPtrMove = ¬headCross16B ∧ ¬headIsCboZero`。
- **EnterSbufferQueue**：2 深顺序 FIFO，解耦 SQ↔Sbuffer 时序：入队优先于出队（同拍可复用槽）；`deqPtrMove(i) = 该表项 deqPtrMove ∧ toSbuffer.req(i).fire`——**只有 Sbuffer 真正接收才产生出队信用**。
- **指针推进来源**（`sqDeqCnt = PopCount(deqCount)`，`deqPtrExtNext = deqPtrExt + sqDeqCnt`）：  
  `deqCount = Cat(RegNext(EnterSbufferQueue.deqPtrMove), 向量 inactive 移动, uncacheMove)`，其中 `uncacheMove(i) = handleFinish ∧ committed ∧ ¬vecInactive`。`io.sqDeq`（计数）寄存一拍反馈后端 / VSQ。  
  `rdataPtrExt += rdataMoveCnt`，来源：Sbuffer 写 fire（跨 16 B 头只算 port0；cbo.zero 为 0）、向量 inactive、`ncMove（waitReqAck ∧ idResp）∨ writeBack.fire`。

**UnalignQueue（深度 2，`SQUnalignQueueSize`）**：FIFO，表项 `{paddrHigh, sqIdx}`（无需复位）+ `allocated`。入队来自 STA s1（`unalignQueueReq`），`ready = ¬full ∧ addrReadyPtr === req.sqIdx ∧ ¬redirect`——**仅在地址就绪队头按序入队**（§6.2 的 `youngCrossHead` 保证）；出队至 DeqModule（队头且 port0 fire）；`forwardEntries / forwardValid` 全量暴露给 ForwardModule（跨页第二页命中 → 前递判 `forwardInvalid`）；冲刷按 `sqIdx.needFlush` 清除并回滚 `enqPtr`。

**ForwardModule（3 段前递，每 Load 流水线一套）**——详规格见 §8，此处列实现要点：

| 段  | 内容                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| -- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| s0 | `deqMask = UIntToMask(deqPtr.value)`；Load `sqIdx` 越界（`> physicalQueueUpper`）则钳位；年龄窗口两段式：`ageMaskLow = deqMask & loadMask & flag不同`，`ageMaskHigh = ¬deqMask & (flag不同 ∨ loadMask)`；锁存 Load 字节起止与 MDP 信息（`loadWaitBit / Strict / waitSqIdx`）                                                                                                                                                                                                 |
| s1 | 虚匹配 = 同 16 B（`vaddrPageTag ∧ vaddrPageOffset` 相等）∨ 跨 16 B Store 的下一 16 B ∨ CBO 整行（`vaddr` 高于 `DCacheLineOffset` 位相等），∧ `addrValid`；字节重叠（16 B 相对坐标，Load 落在下一 16 B 时平移比较）；`canForward = ageMask ∧ 重叠 ∧ 虚匹配`；`findYoungest`（递归二分选最年轻 + multiHit 检测）选出唯一选中者；`dataInvalid` = 选中者 `¬dataValid`（cbo.zero 除外）；MDP：strict 载荷存在地址无效更老 Store → `strictMdpWait`                                                                                        |
| s2 | 物理校验：同 16 B ∨ 跨 16 B 下一字 ∨ CBO 整行，分「虚匹配但物理不匹配」与「虚不匹配但物理匹配」两情况报 `matchInvalid`；数据合成 = `rotateByteRight(data, byteSelectOffset×8) << loadStart×8`（注释：当前仅支持 128 bit 对齐前递的旋转通路）、掩码同理再 ∧ Load 结束掩码；`s2SafeForward = ¬multiMatch ∨ 完全覆盖`；`forwardInvalid = ¬safeForward ∨ 非零 CBO ∨ UnalignQueue 命中`；`addrInvalid`（C_MA）：strict → `load.sqIdx − 1` 的严格等待，否则对 `waitSqIdx` 做精确 `addrValid` 检查；`dataInvalid`（C_FF）附选中者 `sqIdx`；`s1Resp` 恒无效（TODO 保留） |

**对外汇总**：对 Load 侧输出 `stAddrReadySqPtr/Vec`、`stDataReadySqPtr/Vec`、`sqDeqPtr`、`physicalUpperSqIdx`、`sqEmpty`；对 ROB 输出 `mmioBusy / writeBack / exceptionInfo`；对 Sbuffer 输出 `writeToSbuffer[2]` 与 `sbufferCtrl`；对总线输出 `toUncacheBuffer`；对 DCache 输出 `toDCache`（CMO）；`io.full = !allowEnqueue`；`io.empty = deqPtr === commitPtrExt.head === VSQ.retiredPtr`。

**向量 Store 相关**：

- **地址 / 掩码**：向量 uop 与标量共用同一 PSQ 槽。`isVecMemContinousOp`（vle/vlr/vlm/vse/vsr/vsm 家族）的 `byteMask` 以**零偏移**写入（按 `size` 全宽展开，不平移到 `vaddr[3:0]`），前递（§8）与 Sbuffer 出队再按地址统一旋转，保证「寄存器序数据 + 掩码旋转」对齐到存储器序；断言禁止 `vecInactive` 槽同时携带地址（`inactive vector element allocate!`）。
- **数据**：由向量区 `VStd` 经 `StdExeUnit.sqData` 写入（§6.9），128 bit 整槽写入；重发可能重复置 `dataValid`（源码 TODO）。
- **`vecInactive` 槽的全链路跳过**：提交扫描以 `... ∧ allValid ∨ vecInactive` 放行（不要求地址数据就绪）；就绪指针推进把 `vecInactive` 等同 `addrValid/dataValid`（`stAddrReadyVec(i) = addrValid ∨ vecInactive`，供 LRQ 的 `C_MA/C_FF` 唤醒）；出队 / `rdataPtr` 各有 `deqPtrVectorInactiveValid / rdataPtrVectorInactiveValid` 通路（`rdataPtr` 侧还要求数据队列空），使 inactive 槽不产生任何 Sbuffer / 总线动作直接越过；非缓存出队的 `uncacheMove` 亦排除 `vecInactive`。运行期该位恒 false（置位者未接线，§4.3.5）。
- **Sbuffer 写端口**：`vecValid` 对所有排空写恒为 true（Sbuffer 用作数据写使能 / 预取训练使能，非向量标识，源码标注 TODO 移除）；difftest 另以 `vecElemSize`（EEW）标识；Sbuffer 侧行为与标量写完全一致（按字节掩码合并）。

---

## 8. Store-to-Load Forwarding 规格

### 8.1 为什么需要前递

Store 在 SQ 中的停留时间不可预知，让 Load 等待 Store 写入 Sbuffer 太慢，因此几乎所有使用 SQ 的架构都支持 SQ 前递：Load 查询**程序序上距离它最近的、存在地址依赖的 Store**，若其数据在 SQ 中则直接取用。前递同时也是避免 WAR 违例的手段之一（§6.8）。

### 8.2 匹配与选择

- **年龄窗口**：仅考虑 `deqPtr` 与查询 Load 的 `sqIdx` 之间的表项（循环队列需分低/高两段计算；越界的 Load 钳位到 `physicalQueueUpper`）。
- **地址匹配**：虚地址匹配（页 Tag + 16 B 字内偏移；跨 16 B 的 Store 额外比较 `next16B`；CBO 按整行 `sameLine`），并要求 `addrValid`。
- **字节重叠**：Store 的字节范围与 Load 的字节范围有交集。
- **选择**：在所有匹配者中取**最年轻**的一条（`findYoungest`，one-hot 单选——SQ 至多提供**一条** Store 的数据）。**多匹配本身不判失败**：`s2SafeForward = ¬multiMatch ∨ fullOverlap`——只要最年轻者**完整覆盖** Load 的字节，多个更老 Store 同时重叠无关紧要（其字节被年轻者取代）；多匹配且覆盖不全才失败。
- **数据合成**：把选中 Store 的数据与掩码按 Load 的字节偏移**旋转对齐**，再与 Load 的结束掩码相与，得到字节粒度的 `forwardData` / `forwardMask`。

> **跨 16 B Store 的前递细节**：查询**只发一次**，以 **Load 首字节**所在的 16 B 字为键；Store 侧则有两个匹配窗口——`same16B`（Load 首字节在 Store **首**字）与 `next16B`（Load 首字节在 Store **第二**字，仅 `cross16Byte` Store 具备），s2 物理复检同样二选一（`paddr[high:4]` 相等或 `+1`——`+1` 在页内自然进位穿过 64 B 行号位，故行边界对前递不可见，只在排空时显现为两笔落入不同行条目的 Sbuffer 写，§6.5；页边界则破坏 `+1`，这正是 UnalignQueue 存在的原因）。128 位 `data` 与 `byteMask` 以**紧凑形式**存储（`CalculateSelectMask` 返回字节**数量**，`byteMask` 为连续 `size` 位而非按偏移定位的位图），s2 旋转量为 `loadStart − storeByteStart`（**mod 16 回绕**），因此**一次前递可同时取出 Store 两个 16 B 字中的字节**——跨 16 B / 跨 64 B 行的 Store 对前递而言仍是**一条 Store、一次选择**，完整覆盖一个跨字 Load 也无需第二次查询。Load 自身跨 16 B 时已被拆为头/尾两半（§5.4），各发一次查询，可分别以 `same16B` / `next16B` 命中同一条跨字 Store。

> **与 V2 的重要差异**：V2 支持**从 SQ 中多条 Store 按字节合并**后前递给一条 Load；v3 改为**只从单条最年轻的匹配 Store 前递**；仅当**多匹配且最年轻者不能完整覆盖** Load 所需字节时，才判定前递失败并让 Load 重发（对应新增的重发原因 `C_SMF`）——单匹配而覆盖不全时，其余字节由 Sbuffer / MSHR / TileLink-D / DCache 按优先级补齐，无需重发。这一调整正是 V2 文档中「昆明湖 V3 计划调整前递方式」的落地：以少量重发换取大幅简化的查找逻辑（不再需要对 SQ 全部表项的全部字节做多路地址匹配与顺序比较）。

> **「一条 Store」的准确边界——每源一条，而非每 Load 一条**：SQ 内至多贡献**一条**最年轻匹配 Store 的数据；Load 的**最终数据**在 s2 数据合并通路按**字节**多源拼装——被选中 SQ Store 写过的字节以前递数据为准（最高优先），其未覆盖的字节由更老的 Store（已排空到 Sbuffer）、MSHR/TileLink-D 或 DCache 补齐。`C_SMF` 的真正含义是：**SQ 内存在多匹配、而最年轻者无法给出全部字节**——此时更老 Store 仍在 SQ 中（其字节既不在前递结果里、也不在 Sbuffer 里，不能从更下层取），必须等这些 Store 全部出队后重试，重发即可成功；单匹配而覆盖不全不会触发 `C_SMF`。

### 8.3 三段流水划分

| 段       | 功能                                                                                    |
| ------- | ------------------------------------------------------------------------------------- |
| Stage 0 | 生成 Load 的 `sqIdx` 年龄掩码；计算 Load 的字节起止；锁存 MDP 信息                                        |
| Stage 1 | 虚地址匹配 + 字节重叠 + 年龄筛选 → 选出最年轻匹配者；计算 `dataInvalid`、`multiMatch`、MDP 严格等待、UnalignQueue 命中 |
| Stage 2 | 生成前递数据与掩码；校验物理地址；输出响应（请求后 2 拍）                                                        |

`s1Resp`（早期响应，含 `dataInvalidFast` / `forwardMaskFast`）在当前实现中被恒置无效；实际生效的是 `s2Resp`。

### 8.4 前递失败的分类

| 信号               | 含义                                                     | Load 侧后果                              |
| ---------------- | ------------------------------------------------------ | ------------------------------------- |
| `dataInvalid`    | 匹配到 Store 但其**数据未就绪**，附带应等待的 `sqIdx`                   | 重发（`C_FF`），LRQ 等该 Store 数据就绪后唤醒       |
| `addrInvalid`    | **仅 MDP 预测的 Load 会收到**：等待目标 Store 的地址未就绪（非 strict：`waitSqIdx`；strict：任一更老 Store 地址无效，附 `load.sqIdx − 1`） | 重发（`C_MA`），LRQ 等待目标地址就绪后唤醒            |
| `matchInvalid`   | 虚地址匹配但**物理地址不匹配**（虚实别名）                                | `RedirectLevel.flush` 回滚，从该 Load 重新取指 |
| `forwardInvalid` | 多匹配但最年轻者未完整覆盖 / 非零 CBO（无数据） / 命中 UnalignQueue（跨页不支持前递） | 重发（`C_SMF` 等）                         |

> **`addrInvalid` 的盲区**：普通 Load 的前递虚匹配本身就要求 `addrValid`（§8.2），因此**未预测依赖的 Load 无法通过前递发现「地址未知的更老 Store」**——这一盲区由 LoadQueueRAW 事后发现并回滚（§7.3）。

**`C_FF` 的等待与旁路链路**：s2 前递选中 Store 数据未就绪 → `dataInvalid(data_inv_sq_idx)` → `C_FF`。两条捷径可跳过 LRQ：① 若该 Store 的数据在本拍/上一拍已写入（LoadUnit 的 `stdDataWrite` 前一/当前拍匹配 `data_inv_sq_idx`）→ **快速重发**；② 入队时生产者已就绪（STD 发射级唤醒或 `storeDataWrite` 命中）→ `blocking` 初值即为 false。否则 LRQ 以 `blockSqIdx = data_inv_sq_idx` 阻塞（§7.4），解除后重发，SQ 前递返回 `forwardData / forwardMask` 完成旁路；重发后若 SQ 内出现多匹配且最年轻者仍覆盖不全，则转 `C_SMF`（§8.2）。

### 8.5 前递源汇总

一条 Load 的数据可能来自：**SQ 前递**、**Uncache 缓冲旁路**（NC/MMIO 重发）、**Sbuffer 前递**、**MSHR 数据**、**TileLink-D 返回数据**、**DCache 命中数据**；s2 按 §5.3 的优先级合并。

合并是**按字节**进行的：每个源以自己的字节掩码（如 SQ 的 `forwardMask`、Sbuffer 的 `forwardMask`）声明自己能提供哪些字节，最终数据逐字节取「拥有该字节的最高优先源」。由此得出源数量的准确边界——

- **来自 SQ 的数据至多一条 Store**（最年轻匹配者，§8.2）；
- **来自 Sbuffer 的数据**：按行 Tag 匹配（16 条目 CAM，查询定位于行内一个 16 B 字），Load 访问 ≤ 16 B 且对齐后不跨行，故至多命中**同一行的两类条目**——`valid`（正在积累）与 `inflight`（正在排空）各一，逐字节 **valid（较新 Store）覆盖 inflight（较老 Store）**（`Sbuffer.scala:849-857`）；
- 其余字节由 MSHR / TileLink-D / DCache 补齐。

即「多 Store 数据合并」从未消失，只是**从 SQ 内部移到了源之间**：SQ 内部严守单 Store 选择（覆盖不全即 `C_SMF` 重发），跨源的字节拼装在 LoadUnit 的 s2 合并通路完成。

---

## 9. Replay 与违例处理

### 9.1 Replay 原因（`LoadReplayCauses`）

编码即优先级：**编码越小优先级越高**（源码明确警告不可随意调整，否则可能死锁）。Load s2 汇总原因向量，LoadUnit 在需要重发时选出其中优先级最高者。

| 编码 | 代号          | 原因                                  | 性能计数器名                   | 当前状态                                                   |
| -- | ----------- | ----------------------------------- | ------------------------ | ------------------------------------------------------ |
| 0  | `C_UNCACHE` | 非缓存（NC/MMIO）Load 需等待总线              | `uncache`                | 有效                                                     |
| 1  | `C_SMF`     | SQ 多匹配前递无效（最年轻匹配 Store 未完整覆盖）       | `storeQueue_multi_match` | 有效（v3 新增）                                              |
| 2  | `C_MA`      | 访存依赖预测违例（Store Set 命中的 Store 地址未就绪） | `mem_amb`                | 有效                                                     |
| 3  | `C_TM`      | TLB Miss                            | `tlb_miss`               | 有效                                                     |
| 4  | `C_FF`      | Store-to-Load 前递失败（Store 数据未就绪）     | `forward_fail`           | 有效                                                     |
| 5  | `C_DR`      | DCache 重发（Miss 但无法分配 MSHR）          | `dcache_replay`          | 有效                                                     |
| 6  | `C_DM`      | DCache Miss                         | `dcache_miss`            | 有效                                                     |
| 7  | `C_WF`      | 路预测失败                               | `wpu_fail`               | **恒为假**（路预测已关闭）                                        |
| 8  | `C_BC`      | DCache Bank 冲突 / 非对齐尾拆分失败           | `bank_conflict`          | 有效                                                     |
| 9  | `C_RAR`     | LoadQueueRAR 无空间接收                  | `rar_nack`               | 有效                                                     |
| 10 | `C_RAW`     | LoadQueueRAW 无空间接收                  | `raw_nack`               | 有效                                                     |
| 11 | `C_NK`      | Store→Load 违例（Nuke，流水线内即时检出）        | `nuke`                   | 有效                                                     |
| 12 | `C_MF`      | MisalignBuffer 满                    | `misalign_buffer_full`   | **恒为假**（v3 已无 MisalignBuffer，源码留有 `TODO: remove C_MF`） |

> **Nack 的判定位置**：RAR / RAW 的查询在 Load **s2** 发出，两队列以 FreeList 的 `canAllocate` 驱动 `req.ready`；`rarNack` / `rawNack` 分别置 `C_RAR` / `C_RAW`，该 Load 因此不写回，并在 s3 写入 LRQ。若 s3 随后发现该查询本不必要（异常或其他重发原因），会通过 `revokeLastCycle` / `revokeLastLastCycle` 让 RAR/RAW 释放刚分配的表项。  
> 注意：RAR / RAW 中的 `allowEnqueue` 仅用于性能统计；真正的查询反压是上文 FreeList `canAllocate` 驱动的 `req.ready`，而 `lqFull`（rarFull/rawFull）仅用于 LRQ 中 `C_RAR` / `C_RAW` 项的解锁判定与性能统计。

### 9.2 LRQ 的三种选择逻辑

LRQ 出队时的候选选择由三种逻辑组合（§7.4）：

1. **按原因类别的两级优先**：高优先类 = `C_DM` ∨ `C_FF` ∨ `C_UNCACHE`（这些原因解除后重发收益最大），其余为低优先类。
2. **程序序最老**：在 `ldWbPtr` 起的窗口（步长 4）内匹配 `uop.lqIdx`，选出程序序最老者。
3. **age 矩阵最老**：按入队先后用 `AgeDetector` 选最老。

最终 `Mux(程序序最老有效, 程序序最老, age 最老)`，即**程序序优先于入队序**；再叠加每端口冷却计数节流。逐原因的优先级消解在 LoadUnit 内完成（`hasHigherPriorityCauses`）。

### 9.3 Fast Replay（快速重发）

快速重发是**抢占 Load 流水线入口**的重发机制：原因与资格在 **s2** 判定，`fastReplay.valid` 在 **s3** 发出，直接回环到**同一** LoadUnit 的 s0，无需经过 LRQ 排队。其入口优先级仅次于 `unalignTail` 与 `replayHiPrio`（见 §5.2），高于新发射的 Load。

当前允许快速重发的情况有 **4 种**（比 V2 文档多一种）：

| 情况                      | 原因码    | 说明                                                                                       |
| ----------------------- | ------ | ---------------------------------------------------------------------------------------- |
| DCache MissQueue 满 / 拒绝 | `C_DR` | MissEntry 全被占用且请求无法合并时重发                                                                 |
| DCache Bank 冲突          | `C_BC` | 同一拍多条 Load 命中同一 Bank 时只有一条完成，其余重发；下一拍通常即可成功                                              |
| 流水线内 Store→Load 违例      | `C_NK` | Load 与更老 Store 地址同拍且相同，因 Store 地址/数据拆分执行，此时拿得到地址拿不到数据 → 快速重发；重发后该 Store 要么已失败重发、要么已写入 SQ |
| 前递失败                    | `C_FF` | 前递失败且阻塞 Store 的数据恰在本/上一拍写入 SQ（`stdDataWrite` 命中）时快速重发，否则进 LRQ（v3 新增）                                                                 |

仅 load-load 型（`rr_bank_conflict`）Bank 冲突的快速重发额外经过一个**跨 LDU 的全局两级轮询仲裁**，避免多条流水线同拍抢占（写读等其他 Bank 冲突不经此仲裁）。

**DCache MissQueue（MSHR）**：负责处理 Miss 的 Load、Store 与原子请求，含 16 项 MissEntry，每项负责一个请求并由一组状态寄存器控制其流程。Miss 请求分配空闲 MissEntry，在一定条件下**合并**或**拒绝**；进入后在允许时向 L2 发 Acquire，L2 返回数据后经 DCache MainPipe 回填。因此同时在飞、Miss 在不同 Cache Line 上的访存请求最多 16 个。

**为什么 DCache 要分 Bank**：多 Bank 是为多条访存流水线同时提供多个读口以提高并行度。替代方案要么使用多套真实读口（多个地址解码器、多路选择器与真实多端口 SRAM），要么复制整个 Cache，电路代价都更大。v3 的 Bank 数为 32。

### 9.4 违例与冲刷的退出路径

所有 rollback 来源经 `selectOldestRedirect` 归并后，由 `mem_to_ooo.memoryViolation` 送出；**全部是前端重取型重定向**（携带 ftqIdx / ftqOffset / 目标 PC），而非 ROB 内部冲刷。

| 路径                       | 来源                                                        | 级别           | 目标                  |
| ------------------------ | --------------------------------------------------------- | ------------ | ------------------- |
| **Nuke（RAW 违例）**         | `LoadQueueRAW` → `nuke_rollback`                          | `flush`      | 违例 Load 自身 PC，从前端重取 |
| **RAR 违例**               | LoadUnit s3（RAR 的 `nuke` 应答，受 `ldld_vio_check_enable` 门控） | `flushAfter` | 该 Load 自身 PC        |
| **前递别名（`matchInvalid`）** | LoadUnit s3                                               | `flush`      | 该 Load 自身 PC        |
| **非缓存 Nack**             | `LoadQueueUncache` → `nack_rollback`                      | `flush`      | 最老被拒 Load 的 PC      |
| **异常**                   | 常规写回通路（`exceptionVec`），非 MemBlock 重定向输出                   | —            | 由 ROB/后端生成，跳陷阱处理程序  |

### 9.5 Nuke 的定义

**Nuke** 指产生了严重流水线违例、不得不从**前端取指**重新开始执行（名称取自「核弹」）。在 v3 中它对应 `C_NK` 原因码与 `nuke_rollback` 重定向路径。RAW 违例的检测分两部分：

- **LoadQueueRAW**：检测**已执行完**的 Load——Store 地址写入 SQ 时与 RAW 中更年轻且已取到数据的 Load 做 CAM 比较，命中则 Nuke。
- **LoadUnit 流水线**：检测**正在 STA 流水线中做地址操作**的 Store——StoreUnit s1 广播 `staNukeQueryReq` 给所有 LoadUnit（LoadUnit 在 s1/s2 两级采样比较），若发现同拍在飞、地址相同的更年轻 Load，则让该 Load 快速重发（§9.3）；RAW 队列则从同一拍的 `storeAddrIn` 获得该 Store 地址（§7.3）。

### 9.6 Store 的重发

Store 重发情况较少，**无专门的 Store Replay Queue**，复用 Store 发射队列：Store 发射后不立即从发射队列释放，等待 StoreUnit 执行后的反馈信号（`feedBackSlow`）决定是否可释放；不能释放则重新发射。触发反馈的情况包括 TLB miss、`illegalIssue`、年轻跨页头、UnalignQueue 满。

对比：Load 侧因为有 120 项的 LRQ 兜底，发射后无需在发射队列中保留。

---

## 10. Uncache（MMIO / NC）访存

### 10.1 地址空间与内存属性

物理访存地址空间划分为 **Memory**（可缓存主存）与 **I/O**（不可缓存外设地址空间）。访存指令访问 GPU、网卡等外设的功能称为 **MMIO**——将外设控制与数据寄存器映射到处理器地址空间。I/O 通常要求强序，且 MMIO 访存**不允许在推测执行状态下执行**。由于进入访存流水线前无法得知地址属于主存还是 MMIO，流水线在识别出 MMIO 后让其进入特殊模块，等待到达 ROB 队头。

- **PMA（Physical Memory Attributes）**：物理内存固有属性，通常在芯片/板级设计时确定，不随执行上下文变化，一般不由 OS 或用户软件更改。本实现中 PMA 表由 SoC 配置给出（32 项，4 KB 粒度），可经 YAML 覆盖，也可由 CSR（`pmacfg` / `pmaaddr`）配置；检查结果为 `resp.mmio = !cfg.c`。
- **Svpbmt**：为支持运行时可变的内存属性（主存分区、热插拔设备、不依赖 MMIO 的 CPU-外设通信），RISC-V 通过 Svpbmt 扩展在页表项中增加 **2 bit PBMT** 字段（PTE 第 62:61 位）：`00` = PMA、`01` = NC、`10` = IO、`11` = Reserved。**PBMT 非 0 时覆盖 PMA**。

**NC 与 Non-Cacheable 的辨析**：NC 是一种内存类型/访存模式；Non-Cacheable 是一种内存属性。可以说「NC 具有 Non-Cacheable 属性」，但不能说「Non-Cacheable 就是 NC」——I/O 同样具备 Non-Cacheable 属性。

### 10.2 v3 的内存类型编码

流水线把 PMA 与 PBMT 的判定压缩为 SQ 数据项中的 3 位 `memoryType`：

| 编码     | 名称             | 区域     | 缓存性                         | 内存序      |
| ------ | -------------- | ------ | --------------------------- | -------- |
| `b000` | `cacheable`    | Memory | Cacheable                   | RVWMO 弱序 |
| `b001` | `memoryPbmtNc` | Memory | Non-Cacheable（PBMT=NC，直写主存） | RVWMO 弱序 |
| `b010` | `memoryPbmtIo` | Memory | Non-Cacheable（PBMT=IO）      | I/O 强序   |
| `b101` | `devicePbmtNc` | Device | Non-Cacheable               | RVWMO 弱序 |
| `b111` | `deviceIo`     | Device | Non-Cacheable               | I/O 强序   |

判定辅助：`isDeviceRegion = bit2`；`isMMIO = bit1`（PBMT-IO 与设备 IO）；`isPbmtNC = bit0 ∧ ¬bit1`；`isCacheable = ¬bit0 ∧ ¬bit1`。

> 相比 V2 文档的三模式表（Main Memory / NC / I/O），v3 进一步区分了**主存区与设备区**下的 NC 与 IO，共 5 种取值。

**幂等性（Idempotent）**：多次执行完全相同的访存，结果与执行一次相同。NC 地址的数据不因 Load 行为改变（幂等）——只要两次 NC Load 之间没有 Store 修改该地址，读到的值必然相同；而 I/O 寄存器（如 UART）可能读后自清空（非幂等）。v3 **没有专门的幂等性信号**，最接近的是 `memBackTypeMM`（1 = 主存，0 = IO）与 `memoryType` 的区域位。

### 10.3 处理路径

| 指令类型       | 路径                                  | 是否需到 ROB 队头                        |
| ---------- | ----------------------------------- | ---------------------------------- |
| MMIO Load  | `LoadQueueUncache` → 总线 Uncache 通道  | **是**（`robIdx === rob.pendingPtr`） |
| NC Load    | `LoadQueueUncache` → 总线 Uncache 通道  | **否**，地址与数据就绪即可发出                  |
| MMIO Store | StoreQueue 非缓存出队通路 → 总线（不写 Sbuffer） | 是（`committed`）                     |
| NC Store   | StoreQueue 非缓存出队通路 → 总线             | 是（`committed`）                     |

NC Load 之所以可以推测执行，正因 NC 幂等且只要求 RVWMO 弱序。

### 10.4 NC 写合并

总线 Uncache 通道对 **NC 请求**实现合并（RTL 合并条件不含 `isStore`：同 cmd 的 NC Load 之间同样可合并；实践中主要是 NC Store 写合并），窗口为 **8 字节**（`XLEN/8`）：

- 合并条件：同一 8 字节块地址、相同命令、**双方均为 NC**（MMIO 永不合并）、`memBackTypeMM` 相同、且合并后的字节掩码仍是**连续且自然对齐**的（只接受 1、2、4、8 字节的对齐组合）。
- SQ 侧在发送前已按 8 字节半字选择数据，并断言 NC 请求不得跨 16 字节。
- Sbuffer 的合并仅服务于 Cacheable Store。

> PBMT 理论上可覆盖任意地址段的 PMA 属性。手册提醒：依赖 I/O 强序的驱动若把该地址空间映射为 PBMT=NC 会导致一致性错误，此配置**不被推荐**；但把物理 I/O 区域映射为 PBMT=NC 以启用写合并与推测访问，在谨慎使用下往往有实际价值。

---

## 11. 访存优化机制（v3 现状）

### 11.1 MDP（访存依赖预测，Store Sets）—— **默认启用**

**问题背景**：若提前执行 Load，可能因 RAW 冒险读到过期数据；若保守等待所有先序 Store 提交，则严重限制指令级并行。MDP 动态预测 Load 与前序 Store 是否存在地址重叠：预测有依赖则挂起 Load 直到相关 Store 完成，预测无依赖则允许推测执行；Store 最终执行时硬件仍会检查是否发生 RAW 违例以保证正确性。

**Store Sets 的核心假设**：程序中的内存依赖关系通常是确定的——若 Load A 曾依赖 Store B，则大概率再次执行时仍依赖 B。通过维护 `Load ↔ Store Set` 映射预测依赖：某 Load 所属 Store Set 为空即认为其前面没有未完成的依赖 Store，可以执行；否则再等。

**两张表**：

| 表                                    | 索引   | 容量                                 | 功能                                                                                                                             |
| ------------------------------------ | ---- | ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| **SSIT**（Store Set Identifier Table） | PC   | 1024 项（直接映射）                       | 每条 Load/Store 有**一个** `ssid`（原论文的「双 SSID」设计未实现）；表项含 `valid` / `ssid` / `strict`                                                 |
| **LFST**（Last Fetched Store Table）   | SSID | 64 组 × **2 槽**（每槽 `valid` + `SqPtr`） | 记录该 Set 内**尚未发射**的 Store（循环缓冲 + `allocPtr`，溢出计数）；Load 读出**最新的仍有效槽位**作为等待目标                                                        |

**流程**（`MemCtrl` 位于后端 ctrlblock；实现见 `StoreSet.scala` / `Dispatch.scala`）：SSIT 在 **Decode** 阶段按折叠 PC 读出 `ssid` / `strict`，随 uop 送 Rename（`Rename.scala:428`：`loadWaitStrict` 先验地等于 `SSIT.strict`）；LFST 在 **Dispatch** 阶段读写——Store 分发时把 `sqIdx` 写入所属 Set 的 2 槽循环缓冲（同组多条同 SSID Store 按 `olderSameSsidStores` 偏移槽位），STA s1 写回时经 `updateLFST`（条件：TLB 命中、标量、非非对齐尾）清除自己的槽位；Load 读出 `shouldWait`（Set 内存在未发射 Store，或同拍更早分发的同 SSID Store）与 `sqIdx` = **该 Set 最年轻的未发射 Store**（倒序扫描取最新有效槽）。Dispatch 据此覆写（`Dispatch.scala:783-787`）：`loadWaitBit := LFST.shouldWait`、`waitSqIdx := LFST.sqIdx`、`loadWaitStrict := SSIT.strict ∧ shouldWait ∧ strictShouldWait`（`strictShouldWait` 要求 Set 内未发射 Store **> 1**，否则 strict 过滤退化为普通等待——有专门 perf 事件 `lfst_strict_pred_filtered`）。冲刷恢复时 LFST 按 `sqRedirectPtr` 清除被杀 Store 的槽位并修复 `allocPtr`。

**关键语义：预测目标是单条 Store，且不阻塞发射**。`loadWaitBit` 不进发射队列反压——Load **照常发射**，等待由 SQ 前递裁决：s2 若 `waitSqIdx` 的 `addrValid = false` → `addrInvalid(waitSqIdx)` → `C_MA` → LRQ（execute-then-replay）。因此「Set 内有多条未发射 Store」只会让预测目标收敛到最年轻的一条；「等待多条 Store」只有 strict 一种形式（见下）。

**strict 升级**：同一 SSID 内的 load/store 再次违例（`strictTrain` = 双方均已分配且 `ssid` 相同，`StoreSet.scala:229`）→ SSIT 该 Load 表项的 `strict` 位置位，并经 Dispatch 的三重过滤（上式）生效；strict Load 的 `waitSqIdx = load.sqIdx − 1`，用**按序推进**的 `stAddrReadySqPtr` 判「所有更老 Store 地址就绪」。`strictResetPeriod` 计数器周期性清零全部 strict 位，防止永久保守。

**违例惩罚**：`C_MA` 入 LRQ 后 `blockSqIdx` = 非严格 `waitSqIdx`（MDP 预测的那条 Store）、严格 `load.sqIdx − 1`；解除条件与唤醒取消见 §7.4。

**训练**：STA s1 经 `updateLFST` 上报 `sqIdx` / `ssid` / `storeSetHit`（供 LFST 清槽）；RAW 违例发生时经 `mdpTrain` 送出含 load/store 双方 PC 的重定向，SSIT 按四情形更新（`StoreSet.scala:271-330`）——① 均未分配：各分配一个 SSID（取双方 XOR 折叠值的**较小者**）；② 仅一方已分配：未分配方并入对方；③ 双方已分配且 SSID 不同：合并为较小 SSID 的「胜者」；④ SSID 相同：触发 strict（见上）。PC 经 XOR 折叠哈希索引。

**开关**：`StoreSetEnable = true`、`LFSTEnable = true`，另有运行时记录 `EnableMdp`（默认 true）与 CSR 位 `LVPRED_DISABLE`（复位为不禁用）、`STORESET_WAIT_STORE`、`STORESET_NO_FAST_WAKEUP`（复位均为 0）。

> **与 V2 文档的重要差异**：V2 文档称 MDP「已实现但未正式启用」；v3 中 MDP 是**默认启用**的，且 SSIT/LFST 被无条件实例化。

### 11.2 LWT（Load Wait Table）—— 已实现但未接线

`WaitTable`（1024 项、2 位饱和计数器）是 Store Sets 之外的另一种「保守等待」预测器。源码中该类存在，但**没有任何实例化**，其后端接口被赋为 `DontCare`。参数注释亦说明「SS 启用时 LWT 被禁用」。

### 11.3 路预测（Way Prediction）—— 已实现但默认关闭

**动机**：组相连 Cache 中，标准 N 路访问需用 Index 定位组后**同时激活该组全部 N 路的 Tag** 做读取与比对，N 次中只有 1 路有效，其余皆为无效功耗；DCache 访问频率极高，累积功耗压力可观。路预测器维护路预测表，预测本次访问可能命中哪一路并**定向激活**，预测失败则在下一拍做 Tag 检查、失败后重新同时激活所有路读取。

**v3 实现**：`WPU` 模块支持 `mru` / `mmru` / `utag` 三种算法，I-Cache 与 D-Cache 各一份参数。当前配置下 **`enWPU = false`**：DCache 因此使用分 Bank 数据阵列而非路预测数据阵列，Load 流水线的预测路直接等于 Tag 匹配路、`wpu_pred_fail` 恒为假，重发原因 `C_WF` 恒为假，且 `NewLoadUnit` 不暴露任何路预测端口。

> 补充：现代处理器多用 VIPT 的 DCache 查询方式，需 TLB 翻译后的物理地址才能查 Tag。AMD 曾尝试用虚拟地址经非线性哈希直接生成预测 Way ID 的确定性路预测，其假设与 TLB 所做的假设类似；但外界对其确切机制并不确定，现有描述主要来自一篇安全论文。

### 11.4 LVP / LAP / Memory Rename —— v3 无对应实现

- **LVP（Load 值预测）**：利用程序运行时的**值局部性**（频繁加载相同常量、循环控制变量、稀疏矩阵中的零值等）。四阶段为预测、推测执行、验证、验证失败后恢复：Load 在主流水线较前期（Decode / Dispatch）查预测表得到预测数据，直接**推测唤醒**依赖它的指令；到达 Load 流水线时真正执行并与预测比对，不匹配则从该 Load 开始冲刷。可选算法包括最后一次值预测器、Stride 值预测器等。**v3 源码中不存在任何值预测表**。
  > **命名易混淆**：源码中所有 `lvpred_*` / `Slvpredctl` 标识符指的是 **load violation prediction（访存依赖预测）** 的 CSR，与「Load 值预测」无关。
- **LAP（Load 地址预测）**：在 Load 源操作数就绪前给出预测地址，试图部分消除 Load 延迟。但即使正确预测出源操作数，Load 仍需真正走一遍流水线访问才能得到数据，因此单纯预测地址的收益可能不大。**v3 无对应实现**；与之最接近的是 L1 预取器（Stream / Stride / SMS / Berti），但那是预取而非地址预测，不应混同。
- **Memory Rename**：既然 MDP 能预测 Load 依赖哪条 Store，就可直接把该 Store 的数据送给 Load（常见做法是把 Load 的目的寄存器重命名为 Store 的数据源寄存器，将 Load 转为一次 Move）。更激进的方式是与 LVP 结合、把预测窗口放大到乱序窗口之外，并用专门结构保存可能被依赖的 Store 结果。**v3 无对应实现**。

### 11.5 设计取舍

现代处理器往往采用更简单的 Store Set 变种，或更「粗暴」的违例预测方式，这是硬件实现的考虑——复杂 MDP 收益大，但为最后一点边界收效要在电路代价上花更多钱。**边际效用递减规律在处理器硬件中同样生效**：某一种优化对整体的提升是有限度的，例如把 StoreQueue 直接开大一倍并不会带来质的提升（甚至可能下降），任何优化措施都需要结合整个系统评估。对任何值预测器而言，由于其激进的原理，只有准确率达到极高水平才可能带来性能收益——这也是 LVP/LAP 类技术长期停留在探索阶段的原因。

---

## 12. 原子访存（AtomicsUnit）

原子访存**不经过 SQ/LQ 数据通路**（`sqIdx` / `lqIdx` 仅用于反馈与差分测试），由独立的 `AtomicsUnit` 完成：

- **支持指令**：LR/SC、全部 AMO、AMOCAS.B/H/W/D/Q（多 uop：最多 2 个 sta + 4 个 std uop，通过 `pdest1` / `pdest2` 与 `stdCnt` 跟踪）。
- **阻塞行为**：MemBlock 把带 AMO 标记的 STA 发射导入该单元并进入阻塞状态——屏蔽 Store 流水线、关闭 LoadUnit 预取、占用 LDU0 的写回端口与 dTLB 请求端口。
- **流程**：TLB 翻译（轮询至命中）→ PMP 与内存类型检查 → **排空 Sbuffer 并等待其空** → 经 DCache 专用原子端口发出请求（LR 在 `block_lr` 期间被阻塞以抵御 LR 风暴）→ Miss/重发则重发直至 MissQueue 完成 → 锁存响应数据（按 size 符号扩展；SC 写回 0/1 失败标志——布尔成功位在响应 `id` 中，仅差分测试用）→ 写回整数寄存器堆与 ROB。
- **NC / MMIO 与权限违例**：`pmp.mmio ∨ Pbmt.isIO ∨ Pbmt.isNC`（或 PMP 读/写违例）**不执行原子操作**，直接产生 load/store access fault；非对齐原子产生对应的地址非对齐异常——非对齐分支在 TLB 应答后直接进 `s_finish`，不经过 PMP/PBMT 检查，故 **MMIO/NC 下仍报非对齐而非 access fault**（`s_pm` 内「让位于 access fault」的覆盖代码对非对齐情形不可达；**疑似 RTL 疏漏，待确认**）。
- **重定向**：AMO 发射永不从发射队列重发（反馈恒命中）；重定向仅清除 `atom_override_xtval`（抑制该次异常上报），不复位状态机。

---

## 13. 相关 RISC-V 扩展

| 扩展          | 名称                                    | v3 实现情况                                                                                                                                                                                                                                            |
| ----------- | ------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Zicclsm** | Misaligned Loads And Stores（非对齐访存）    | RVA23 要求实现主存区域的非对齐访存（不要求 AMO 非对齐），且只保证正确性不保证性能。v3 **不再使用独立 MisalignBuffer**：Load 在流水线内拆分为头/尾两半（尾以最高优先级重注入 s0，头在 s4 等待并于 s3 拼接），Store 跨页时把第二物理地址存入深度 2 的 `UnalignQueue`。非对齐异常仅对标量 NC 产生，非对齐 MMIO 报访问错，非对齐原子报地址非对齐异常。能力位由 `smblockctl` 暴露，但硬件拆分是无条件的 |
| **CMO**     | Base Cache Management Operation（缓存管理） | 引入一组 Cache 的 Inval / Clean / Flush 指令，实现软件对 CPU 内 Cache 的管理。v3 由 SQ 出队模块的 CBO 状态机驱动（`CboType` = clean / flush / inval / zero）：zero 走 Sbuffer 整行置零再排空；其余先排空 Sbuffer 再向 DCache 发 CMO 请求。CBO 仅在 SQ 队头执行，ROB 依赖其 `writeBack` 才能退休该 Store（`mmioBusy` 不含 CBO）                          |
| **Svpbmt**  | 基于页表的内存属性                             | PTE 第 62:61 位 2 bit PBMT 字段，非 0 时覆盖 PMA；派生出 §10.2 的 5 种 `memoryType`                                                                                                                                                                               |
| **Svnapot** | NAPOT Translation Contiguity（连续页表管理）  | naturally aligned power-of-2，允许 OS 通过页表项将多个连续基准页合并为一个更大的逻辑页映射。标准 sv39 仅 4 KB / 2 MB / 1 GB 三种页大小：过多 4 KB 小页会加剧 TLB 负担，直接用 2 MB / 1 GB 大页又可能浪费内存或因内存不足无法分配，NAPOT 提供了中间态页大小                                                                          |

## 14. 屏障（Fence）、原子序（aq/rl）与 snoop 的处理

> 这三件事回答同一个问题：**弱序核里的「顺序」到底由谁保证**。v3 的答案分三层：① **体系结构级**——fence 与全部原子指令被解码为 `NoSpec + BlockBack`，靠「排空整台机器」获得顺序（§14.1 / §14.2）；② **微架构级**——Fence FU 与 AtomicsUnit 在执行前排空 Sbuffer 与总线非缓存缓冲；③ **一致性级**——其他核的 snoop（TileLink Probe）进入 DCache 主流水线处理，并经 `release` 脉冲联动 LoadQueueRAR（§14.3，Load 侧后果见 §7.2）。

### 14.1 Fence 家族的处理

**指令与解码属性**（`backend/decode/opcode/Opcode.scala` `FenceOpcodes`，全部为 `NoSpec + BlockBack + FlushPipe`；由 `FenceCfg` 功能单元执行，挂载于 ALU0 执行单元，`BackendParams.scala:700`）：

| `FenceOpType` | 指令                                        | 编码      | 备注                             |
| ------------- | ----------------------------------------- | ------- | ------------------------------ |
| `fence`       | FENCE（含 PAUSE）                            | `10000` | 纯内存屏障                          |
| `fencei`      | FENCE.I                                   | `10010` | 指令同步                           |
| `sfence`      | SFENCE.VMA / SINVAL.VMA                   | `10001` | 两种指令解码均含 FlushPipe、提交后均 flushAfter（源码注释称 SINVAL 不触发，**注释与解码不一致，疑似未落实**） |
| `hfence_v`    | HFENCE.VVMA / HINVAL.VVMA                 | `10011` | 虚拟机扩展                          |
| `hfence_g`    | HFENCE.GVMA / HINVAL.GVMA                 | `10100` |                                |
| `nofence`     | SFENCE.W.INVAL / SFENCE.INVAL.IR（Svinval） | `00000` | 细粒度失效**未实现**；解码含 FlushPipe，提交后仍 flushAfter（**与「廉价失效」注释意图不符，疑似未落实**）            |
| `mfence`      | 自定义指令（`HasMptCheck`）                      | `10111` | 未完成（源码 TODO）                   |

三个解码属性的含义与作用点：

- **NoSpec（`waitForward`，「非推测」）**：该 uop 必须等 **ROB 全部排空**才能被 Dispatch 收入（`Dispatch.scala:863`：`blockedByWaitForward = ¬enqRob.isEmpty ∧ isWaitForward`）——执行时所有更老指令已提交，与 MMIO 同等的不推测地位。
- **BlockBack（`blockBackward`，「阻断后方」）**：该 uop 在 ROB 期间 **ROB 拒绝一切新入队**（`Rob.scala:200`：`io.enq.canAccept := allowEnqueue ∧ ¬hasBlockBackward ∧ …`；`hasBlockBackward` 直到 ROB 重新变空才清除）——它退休前没有任何更年轻指令能进入流水线。
- **FlushPipe**：fence 在 ROB 队头提交时，ROB 发出 `RedirectLevel.flushAfter` 的 `flushOut`（`Rob.scala:682`）——保留自身、冲掉所有更年轻的推测状态，从下一条重新取指。

**执行流程（`backend/fu/Fence.scala`，6 态 FSM）**：

```
s_idle → s_wait（拉起 sbuffer.flushSb，轮询 sbIsEmpty）
       → fencei:                  s_icache（脉冲 fencei 一拍）
       → sfence/hfence_*/mfence:  s_tlb（脉冲 sfence 一拍）
       → fence:                   s_fence（空转一拍——排空 Sbuffer 本身就是全部效果）
       → nofence:                 s_nofence（空转）
       → 写回 ROB（结果恒 0）
```

- **`sbIsEmpty` 的构成**（`MemBlock.scala:1178`）：`sbuffer.io.flush.empty`（**Sbuffer 空 ∧ MSHR 内无 store miss**——含 miss 请求流水寄存器，`MissQueue.scala:1258`）`∧ uncache.io.flush.empty`（总线非缓存缓冲空），整体再寄存一拍。即 fence 等到**所有 store 都离开本核**才放行。
- **`fencei` 脉冲**送前端（`XSCore.scala:140`）：I-Cache `metaArray.flushAll` 失配全部行、`missUnit.fencei` 清除在飞取指（`Frontend.scala:241`）。
- **`sfence` 脉冲**送两处：`backend.io.mem.sfence` → MemBlock（寄存 2 拍）→ dTLB 与 PTW（`MemBlock.scala:603`）；`backend.io.frontendSfence` → 前端 ITLB。`sfence.bits` 携带：`rs1/rs2 是否为 x0`（决定按地址/按 ASID 刷新还是全刷，取自 imm 位域）、`addr = src1`（vaddr）、`id = src2`（asid）、`hv/hg`（虚拟化）、`flushPipe`。
- **排空来源互斥**：Sbuffer 的 `flush` 有三个来源——fence（本节）、AtomicsUnit（§12 / §14.2）、SQ 的 CBO 状态机（§7.8），三者共用同一 `SbufferFlushBundle`，源码断言三者不会同时有效（`MemBlock.scala:1183`）。

**逐指令效果汇总**：

| 指令                 | 等 Sbuffer 排空 | ICache 失配 | TLB 刷新       | 提交后 flushAfter |
| ------------------ | ------------ | --------- | ------------ | -------------- |
| FENCE / PAUSE      | ✔            | —         | —            | ✔              |
| FENCE.I            | ✔            | ✔         | —            | ✔              |
| SFENCE.VMA         | ✔            | —         | ✔（按 rs1/rs2） | ✔              |
| HFENCE.VVMA / GVMA | ✔            | —         | ✔            | ✔              |
| Svinval（`nofence`） | ✔            | —         | —（未实现细粒度失效）  | ✔（解码含 FlushPipe）        |

### 14.2 aq / rl 的处理

**结论：aq / rl 位在解码中被完全忽略**。AMO 指令的匹配模式只覆盖 funct5 / size / opcode（`IntRType(SCALAR, NoALU.*, size, …)`），`inst[26:25]`（aq/rl）是无关位——`RiscvInst` 位域中没有对应的 aq/rl 字段，AtomicsUnit 也不接收任何 aq/rl 信息。uop 不区分原子是否带屏障位。

取而代之的是**对所有原子指令统一施加最强顺序**（`Opcode.scala:717-765`）：LR、SC、全部 AMO 一律 `NoSpec + BlockBack`；AMOCAS.B/H/W/D 拆为两个 uop（`_0` 带 `NoSpec`、`_1` 带 `BlockBack`）；AMOCAS.Q 拆为 **4** 个 uop（`_0` 带 `NoSpec`、`_1` / `_3` 带 `BlockBack`、`_2` 无屏障属性——屏障仍由 `_0` / `_1` / `_3` 完整覆盖；`_2` 是否应带属性**待确认**）。排序效果：

| 语义要求                  | 由什么保证                                                                                                |
| --------------------- | ---------------------------------------------------------------------------------------------------- |
| **rl**（先序访存不得重排到原子之后） | **NoSpec**：原子等 ROB 排空才进入流水线 → 执行时所有更老 Load/Store 已提交；AtomicsUnit 执行前还排空 Sbuffer（store 全部推进 L1/总线，见下） |
| **aq**（后继访存不得重排到原子之前） | **BlockBack**：原子在 ROB 期间拒绝一切新入队 → 它退休前没有任何年轻指令被重命名，更不可能执行                                            |

- **微架构补充**（§12 流程的一部分）：AtomicsUnit 在发 DCache 请求前的状态机里拉 `flush_sbuffer` 并等待 `stIsEmpty`（Sbuffer + MSHR store + 总线 Uncache 缓冲全空，`AtomicsUnit.scala:508-512`）——把 rl 从「提交即可见」细化为「原子执行前对核内所有层级可见」。MemBlock 同时屏蔽 Store 流水线、关闭 LoadUnit 预取并占用 LDU0 写回端口。
- **代价与取舍**：每条原子 / fence 都是一次「整核排空 + 前端重取」，顺序最强、实现最简单——等效于把所有原子都按 `aq.rl` 处理。对软件而言，带与不带 aq/rl 的原子在微架构行为上没有差别。
- LR/SC 的进一步约束（LR 锁定、`sblock_lr` 防 LR 风暴）见 §12 与 §14.3。


### 14.3 Snoop（一致性探测）的处理

**通路**（L2 → 本核；L2 本体 HuanCun/coupledL2 不在本仓库，L2 侧行为不在本规格范围）：

```
L2 TileLink Probe
  → probeArb（DCacheWrapper:1628，被 MissQueue 阻塞时挂起）
  → ProbeQueue（nProbeEntries = 8 个 ProbeEntry：s_invalid → s_pipe_req → s_wait_resp）
  → MainPipe probe_req（s0 仲裁最高优先级：probe > refill > prefetch > store > atomic）
  → s1 读 Tag/Meta → s3 降权并应答 → WritebackQueue → ProbeAck（±data）回 L2
```

**阻塞与推迟条件**：

- **MSHR 冲突**：同块且该块 MSHR **已收到最后一拍授权**（`w_grantlast`，回填完成但表项尚未释放）时，probe 被挂起（`MissQueue.scala:1042-1045`、`1863` 的 `io.probe.block`，经 `block_decoupled` 反压 probeArb）——避免与回填竞争同一行。
- **LR/SC 保留锁**：本核 LR 命中并锁定期间（MainPipe 的 `lrsc_valid / lrsc_count`，带 `LRSCBackOff` 退避），命中同一块的 probe 被推迟（`ProbeEntry` 的 `lrsc_blocked`，`Probe.scala:87-96`；`MainPipe.scala:225` 为注释）——保护原子性，同时防 LR 风暴饿死 snoop。

**s3 的动作**：按 `probe_param` 经 `s3_coh.onProbe` 降权（Trunk→Branch→Invalid），命中且权限变化则更新 Meta（`probe_update_meta`，`MainPipe.scala:641`）；需要数据（`probe_need_data`）时把 L1 行数据经 WritebackQueue 以 ProbeAckData 回 L2；未命中则无数据应答。`io.wb.valid` 显式包含 probe 情形（`MainPipe.scala:813,825`）。

**对 LSQ 的联动**：WritebackQueue 接受逐出行请求（`wb.req.fire`）后寄存一拍发出 `io.lsu.release` → LoadQueueRAR 把读过该行的表项置 `released`（§7.2）——**snoop 是 released 标记的非自愿来源**（自愿来源是本核逐出，同一信号合流）。对 StoreQueue / LoadQueueRAW 无直接影响（RAW 只关心本核 store 的地址写回）。

**与 Sbuffer 的关系（脏数据 vs snoop）**：Sbuffer **没有** probe 端口，probe 也不在主流水线里合并 Sbuffer 的未排空字节。顺序性靠「排空时重检」串行化：

1. Sbuffer 排空（store 合并进 L1 行）经 MainPipe 的 `store_req`，仲裁优先级**低于** probe；
2. 排空时 MainPipe **重新做 tag/状态检查**——若该行在 store 执行（进 Sbuffer）之后被 probe 无效化/降权，排空结果相应变化：BtoT 升级失败回 `replay_resp` 让 Sbuffer 重排队重试（`MainPipe.scala:938`，仅 sbuffer 来源允许 replay）；行已无效则转为 store miss 走 MissQueue **重新获取所有权**后合并排空数据（§9.1 store miss 路径，MSHR 合并 Sbuffer 数据）；
3. 因此无论 probe 与排空谁先谁后，该行数据的最终顺序都由一次明确的核间事务串行化，不存在「probe 带走旧行、Sbuffer 旧值事后无声覆盖」的窗口。

---

| 功能域                             | 文件（相对 `src/main/scala/xiangshan/`）                                                                                                                                                              |
| ------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 访存顶层                            | `mem/MemBlock.scala`                                                                                                                                                                            |
| LSQ 封装与入队控制                     | `mem/lsqueue/LSQWrapper.scala`（`LsqWrapper`、`LsqEnqCtrl`）                                                                                                                                       |
| Load 队列顶层                       | `mem/lsqueue/LoadQueue.scala`                                                                                                                                                                   |
| VLQ / RAR / RAW / LRQ / Uncache | `mem/lsqueue/VirtualLoadQueue.scala`、`LoadQueueRAR.scala`、`LoadQueueRAW.scala`、`LoadQueueReplay.scala`、`LoadQueueUncache.scala`                                                                 |
| Load 侧 CAM 与分配器                 | `mem/lsqueue/LoadQueueData.scala`、`FreeList.scala`                                                                                                                                              |
| Store 队列                        | `mem/lsqueue/NewStoreQueue.scala`（`StoreQueue`、`PhysicalStoreQueue`、`ForwardModule`、`DeqModule`、`EnterSbufferQueue`、`UnalignQueue`）、`VirtualStoreQueue.scala`                                   |
| LSQ 公共定义                        | `mem/lsqueue/LSQCommon.scala`（`MemoryType`、`CboType`）、`LSQBundle.scala`（各类 IO Bundle）、`ExceptionInfoGen.scala`                                                                                  |
| 访存流水线                           | `mem/pipeline/NewLoadUnit.scala`、`NewStoreUnit.scala`、`StdExeUnit.scala`、`VStdExeUnit.scala`、`AtomicsUnit.scala`、`package.scala`（`LoadStage` / `LoadEntrance` / `StoreStage` / `StoreEntrance`） |
| 接口 Bundle                       | `mem/Bundles.scala`（`SQForward`、`SbufferForward`、`UncacheForward`、`LoadForwardQueryIO`、`StoreNukeQueryReq`、`LoadNukeQueryReq/Resp`）                                                             |
| Store Buffer                    | `mem/sbuffer/Sbuffer.scala`                                                                                                                                                                     |
| 访存依赖预测                          | `mem/mdp/StoreSet.scala`（`SSIT`、`LFST`）、`mem/mdp/WaitTable.scala`（未接线）、`backend/ctrlblock/MemCtrl.scala`                                                                                        |
| DCache / MSHR / 路预测             | `cache/dcache/DCacheWrapper.scala`、`cache/dcache/mainpipe/MissQueue.scala`、`cache/dcache/loadpipe/LoadPipe.scala`、`cache/wpu/WPU.scala`                                                         |
| 总线非缓存通道                         | `cache/dcache/Uncache.scala`                                                                                                                                                                    |
| PMA / PMP / PBMT                | `backend/fu/PMA.scala`、`backend/fu/PMP.scala`、`cache/mmu/MMUBundle.scala`、`cache/mmu/MMUConst.scala`、`system/SoC.scala`                                                                         |
| 参数与配置                           | `Parameters.scala`、`top/Configs.scala`（`DefaultConfig` = `BaseConfig` + `WithNKBL1D(64, ways=4, numMemChannels=2)`）                                                                             |
| 后端执行单元配置                        | `backend/BackendParams.scala`（LDU0-2 / STA0-1 / STD0-1）、`backend/fu/FuConfig.scala`（`ldu` / `sta` / `std` / `vstd`）                                                                             |
| Fence 与屏障                       | `backend/fu/Fence.scala`、`backend/decode/opcode/Opcode.scala`（`FenceOpcodes` 与 NoSpec/BlockBack/FlushPipe 属性）、`frontend/icache/ICacheImp.scala`（fencei 失配）                                      |
| 原子序 / NoSpec-BlockBack 机制       | `backend/dispatch/Dispatch.scala`（`blockedByWaitForward`）、`backend/rob/Rob.scala`（`hasBlockBackward`、`flushOut`）                                                                                |
| Snoop（Probe）                    | `cache/dcache/mainpipe/Probe.scala`、`cache/dcache/mainpipe/MainPipe.scala`（probe 仲裁/降权/LRSC 推迟）、`cache/dcache/mainpipe/MissQueue.scala`（probe block）                                            |

> **配置提示**：`top/Configs.scala` 中的 `MinimalConfig` 会大幅缩小各队列（VLQ/RAR/RAW/LRQ = 24/24/12/24、PSQ = 16、Uncache = 8）并把 L1D 降为 32 KB，仅用于快速仿真。本文所有数值取 `DefaultConfig`。

## 附录 B：与昆明湖 V2 文档版的主要差异

| #  | V2 文档描述                                          | v3 源码实际                                                                                       |
| -- | ------------------------------------------------ | --------------------------------------------------------------------------------------------- |
| 1  | SQ 56 项单一 FIFO                                   | PSQ 64 项 + VSQ 128 项两级结构（数据/控制项分离、快照恢复、预提交）                                                   |
| 2  | VLQ 72 / RAR 72 / RAW 32 / Uncache 4 / Replay 72 | 120 / 96 / 56 / 16 / 120                                                                      |
| 3  | DCache 每组 8 个 Bank                               | `DCacheBanks = 32`（64 KB、4 路、16 MSHR 不变）                                                      |
| 4  | 前递支持 SQ 中**多条 Store 按字节合并**                      | 只从**单条最年轻**匹配 Store 前递；多匹配且最年轻者覆盖不全才判 `C_SMF` 失败并重发（即 V2 所称「V3 计划调整前递方式」）                             |
| 5  | 11 种 Replay 原因，`C_MA` 在 bit 0                    | **13 种**，编码即优先级：新增 `C_UNCACHE`(0) 与 `C_SMF`(1)，其余整体后移；`C_NK` 语义是 Store→Load 违例（Nuke）而非 SLF 违例 |
| 6  | Fast Replay 3 种情况，S3 → S0                        | **4 种**（增 `C_FF`），流水线为 s0…s4 五级；Bank 冲突另有跨 LDU 全局 RR 仲裁                                       |
| 7  | MDP「已实现但未启用」                                     | **默认启用**（`StoreSetEnable` / `LFSTEnable` / `EnableMdp` 均为真）；反而 LWT（WaitTable）成为未接线的死代码        |
| 8  | 路预测「已实现但未启用」                                     | 仍然成立（`enWPU = false`），且 `C_WF` 恒为假、LoadUnit 不再暴露路预测端口                                         |
| 9  | LVP / LAP「初步实现」                                  | **无任何对应实现**；`lvpred_*` 标识符实为访存依赖预测 CSR，易混淆                                                    |
| 10 | 非对齐用各 1 项的 Load/Store MisalignBuffer             | 无 MisalignBuffer：Load 流水线内头尾拆分 + s4 保持拼接；Store 用深度 2 的 `UnalignQueue`；`C_MF` 恒为假且源码标注待删除      |
| 11 | 三种访存模式（Main Memory / NC / I/O）                   | 5 值 `memoryType`（区分主存区/设备区 × PMA/PBMT-NC/PBMT-IO）                                             |
| 12 | 向量 Load/Store 由 LSQ 保证                           | 仍成立，但 `HybridUnit` 被 `require(HyuCnt == 0)` 关闭，向量 Load 走 `NewLoadUnit`、向量 Store 数据走 `VStd`（详见 §4.3、§5.5、§6.9） |
| 13 | `allowEnqueue` 为资源判满依据                           | RAR/RAW 的 `allowEnqueue` 仅用于性能统计，真正反压来自 `lqFull` / FreeList                                   |
| 14 | 未提及                                              | 新增：LRQ「特殊模式」防活锁（队头驻留 2048 周期）、LRQ 容量等于 VLQ 容量故不可反压、AtomicsUnit 独立通路、VSQ 预提交                   |
| 15 | V2 VLSU 以 VlMergeBuffer/VsMergeBuffer 按 flow（16 B）逐个迭代执行向量访存 | v3 **未例化合并缓冲**（`Vl/VsMergeBufferSize` 仅存留于参数、决定 `mbIndex` 位宽）；向量访存改为「译码级 LMUL 拆 uop + 每 uop 一次 ≤16 B 访问」模型，逐元素迭代字段（`elemIdx/isLastElem` 等）在 LSQ/LRQ 侧保留、执行侧未接线（§4.3.5） |

## 附录 C：原文遗留问答题的当前答案索引

上一版附录 A 收录了原指南以「请完成任务」留下的问题。基于 v3 源码，其中若干已可回答：

| 编号                          | 问题                                                             | 现状                                                                                                                               |
| --------------------------- | -------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| A-1                         | Store 拆成 STA 与 STD 进入不同 IssueQueue 有什么好处？                      | 见 §6.1：二者就绪时间与工作量差异大，独立发射可提高执行单元利用率；代价是 Store IQ 需容纳双倍 uop                                                                       |
| A-2                         | Load Forward 的数据共有几个来源？                                        | 见 §8.5：SQ、Uncache 缓冲前递（仅 NC 重发）、Sbuffer、MSHR、TileLink-D、DCache/旁路兜底，共 6 档，按固定优先级合并                                                             |
| A-3                         | 为什么 SQ 通过控制 Forward 就可以避免 WAR 违例？                              | 见 §6.8：Store 仅在 `committed` 后对核外可见；任何歧义/陈旧的前递都被判失败并让 Load 重发，使 Load 在 Store 可见后重新读取                                              |
| A-9                         | LoadQueueReplay 的仲裁逻辑是怎样的？                                     | 见 §9.2：原因类两级优先 + 程序序最老（`ldWbPtr` 窗口）+ age 矩阵最老，三者组合并叠加冷却节流                                                                       |
| A-10                        | Store Sets 原始方法与香山实现的差异？                                       | 部分可答：SSIT 为 1024 项**直接映射**（非组相联）、PC 经 XOR 折叠哈希索引、增加 `strict` 位与 `strictResetPeriod` 严格期机制、LFST 表项宽度仅 2 位；另有独立的 `EnableMdp` 运行时开关 |
| A-4 / A-5 / A-6 / A-7 / A-8 | RAR 执行结果枚举、DCache 侧 RAR 处理、RVWMO 下 I/O 属性、Svpbmt 基础、NC 直写主存的好处 | 属体系结构/手册范畴，源码无法直接给出；其中 A-5 相关的 `release` CAM 端口与 RAR `released` 置位时机见 §7.2                                                       |

## 附录 D：修订记录

**本版（V3 源码提取版）**

1. **基准切换**：从「V2 指南文档重组」改为「以本仓库 v3 源码为准提取功能规格」；所有容量、带宽、原因码、状态机均经源码核对，参数取 `DefaultConfig`。
2. **新增章节**：§1.3 顶层位置、§4 顶层结构与数据通路（含接口分组与索引分配/恢复流程）、§5 Load 处理流程（含 s0-s4 与入口仲裁）、§6 Store 处理流程（含 STA/STD 各阶段、生命周期状态、出队目的地、Sbuffer）、§7 逐队列功能规格、§8 前递规格、§12 原子访存。
3. **更正事实错误**：
   - §3 全部容量更新为 v3 值，并补入 VSQ/PSQ 两级、Sbuffer、总线 Uncache 缓冲、DCache Bank=32 等条目。
   - §9.1 Replay 原因表由 11 项更正为 **13 项**，编码与语义按源码重写；标注 `C_WF` / `C_MF` 为恒假的遗留项；`C_NK` 语义由「SLF 违例」更正为「Store→Load 违例（Nuke）」。
   - §8.2 前递方式由「多条 Store 按字节合并」更正为「单条最年轻匹配 Store + 覆盖不全则失败」。
   - §11.1 MDP 由「已实现未启用」更正为「默认启用」；§11.2 补入 LWT 已实现但未接线；§11.4 LVP/LAP/Memory Rename 更正为「v3 无对应实现」，并说明 `lvpred_*` 命名的混淆来源。
   - §13 Zicclsm 由「各 1 项 MisalignBuffer」更正为流水线内拆分 + `UnalignQueue`。
   - §10.2 内存模式表由 3 种扩展为 5 种 `memoryType` 编码，并说明 v3 无独立幂等性信号。
4. **保留并压缩**的概念性论述：Store 撤销困难、RVWMO 四约束、STA/STD 拆分动机与代价、前递代价、Store Sets 假设、路预测动机、DCache 分 Bank 动机、值预测取舍与边际效用递减、NC 幂等性与 PBMT 覆盖 PMA 的风险提示。
5. **删除**的内容：x86 CISC/uop 历史背景与 `add [rdi], rsi` 示例、Intel Skylake 图示引用、AMD 路预测的安全论文细节讨论（仅保留一句结论）、真实多端口 SRAM 电路图述、《超标量处理器设计》与百度百科引用、以及所有无法从源码核实的 V2 配置数值。
6. **附录重组**：A 源码索引（新增）、B 与 V2 文档版差异清单（新增，14 项）、C 原问答题的当前答案索引（由上一版附录 A 改写）、D 修订记录（本节）。上一版附录 B「图示与参考资料」因原图无法转述、且多数引用已随内容删除而移除。
7. **§7 逐队列展开**：由要点式描述改为可复现功能模型的粒度——新增 §7.0 组成与互连总览；每个队列开头增补**概览**段（防的问题 / 工作机制 / 一句话总结，用平实语言独立阅读）；正文补齐表项字段表（复位、写入/清除时机、功能）、指针组织与推进条件、分配/释放/冲刷恢复的精确时序（P0–P4）与关键常量（`CommitWidth`=8、`EnsbufferWidth`=2、`PhysicalStoreQueueCommitSize`=4、`ColdDownCycles`=16/阈值 12、特殊模式阈值 2048、RAR 16 位地址哈希公式、RAW 24 位部分地址与 Cache Line 通配位、`memoryType` 合成逻辑、VSQ 快照恢复流水、PSQ 提交扫描条件与出队指针信用来源、FreeList 预分配语义、`VLEN`=128 → 掩码 16 B）。
8. **新增 §14**：屏障、原子序与 snoop 的处理——§14.1 Fence 家族（`FenceOpcodes` 解码属性、Fence FU 六态状态机、`sbIsEmpty` 构成、逐指令效果表、三种 Sbuffer 排空来源互斥）；§14.2 aq/rl（位被解码忽略、全部原子统一 `NoSpec + BlockBack` 最强序、AtomicsUnit 排空 Sbuffer）；§14.3 snoop（ProbeQueue 通路与仲裁优先级、MSHR/LR-SC 阻塞、s3 降权与 ProbeAck、`io.lsu.release` 联动 RAR、Sbuffer 脏数据靠排空重检串行化）。
9. **补全向量访存**（本版增量）：新增 §4.3「向量访存指令如何拆分并到达 LSQ」——LMUL/EMUL 拆分公式（`uopNum = max(1, iEmul, dEmul) × NF`，译码级完成）、`numLsElem` 槽位计费（当前恒 1、多槽机制预留）、`LsqEnqCtrl` 逐 uop 前缀和、VStd 数据 uop 的发射路径（整数区 Dispatch → 向量区 VStd IQ → `StdExeUnit.vstdIn`）、以及 §4.3.5 当前实现状态表（已接线 / 枚举保留 / 未完成三级标注）；新增 §5.5 向量 Load 执行（`VB/VH/VW/VD` 归一 16 B 访问、`alignedType`、`vldout` 向量写回与 `vldS3WakeUp`、向量 NC 访问错）；新增 §6.9 向量 Store 执行（STA 零偏移掩码、VStd 数据通路、向量 STA 不写回 ROB、`vecInactive` 规划）；§7.1/§7.4/§7.5/§7.7/§7.8 逐队列补入「向量相关」段落（VLQ `isvec` 与多槽机制、LRQ 向量重发请求重建、Uncache 对向量不透明、VSQ `reqNum` 记账、PSQ `vecInactive` 全链路跳过）；§3.4 补入向量参数表。
10. **§7.6 增补 CAM 结构清单**：明确 LSQ 实例化的 3 个 CAM 阵列（RAR paddr CAM、RAW paddr CAM、RAW mask CAM）各自接线的比较组与用途、未接线组（含无实例化的 `LqVAddrModule`），以及功能等效 CAM 的手写并联比较器（Uncache 旁路、LRQ 唤醒匹配、PSQ 前递查找、UnalignQueue），并辨析年龄选择逻辑与 Sbuffer CAM 的归属。
11. **MDP / 前递失败细节修正与补全**：§11.1 更正 LFST 描述（64 组 × 2 槽未发射 Store 循环缓冲、Dispatch 级读写、读出目标 = Set 内最年轻未发射 Store）、补入 `loadWaitBit` 不阻塞发射的 execute-then-replay 语义、Dispatch 三重 strict 过滤、strict 升级与 `strictResetPeriod` 清零、SSIT 四情形训练；§8.4 更正 `addrInvalid` 的适用范围（仅 MDP 预测 Load，普通 Load 的前递匹配要求 `addrValid`，地址未知盲区由 LoadQueueRAW 事后发现）并补入 `C_FF` 的等待与旁路链路（快速重发捷径、LRQ 阻塞、重发旁路）；§7.4 补入「等待目标粒度」辨析（单 `blockSqIdx`，多条 Store 仅经 strict 指针语义隐式表达）。
12. **§4.3.5 增补 strided/indexed 当前行为注记**：明确这三类 mop 编码合法但执行侧按「`rs1` 处单次 16 B 访问」运行（纯标量寻址、无 stride/index 运算、`elemIdx` 等字段 DontCare）、**不设非法指令陷阱**、错误结果静默产生；列出游退化为正确的例外情形（stride = 元素宽度且落在单窗口内、vl=1、全零索引）与功能模型建模要点。
13. **§8.2 / §8.5 / §7.4 前递源数量边界澄清**：§8.2 补入多匹配容忍规则（`s2SafeForward = ¬multiMatch ∨ fullOverlap`，最年轻者完整覆盖即放行）与「每源一条，非每 Load 一条」边界（跨源字节拼装在 s2 合并通路完成，SQ 内部严守单 Store）；§8.5 改写为按字节合并语义——SQ 至多一条 Store、Sbuffer 至多同一行 valid/inflight 两类条目（valid 逐字节覆盖 inflight，`Sbuffer.scala:844-853`）、其余由 MSHR/TileLink-D/DCache 补齐，并注明「多 Store 合并」从 SQ 内部移到了源之间；§7.4 修正 `C_SMF` 行（`blockSqIdx` 为 Load 自身 `sqIdx`，解除 = 所有更老 Store 均已出队）。
14. **§7.7 / §7.8 / §6.2 增补 PSQ 槽位生命周期与两段释放顺序**：§7.8 新增「槽位生命周期」段——Dispatch 预留（借用 `enqPtr`）＋ STA/STD 按需填充（乱序写）、两个不同含义的「满」（Dispatch 停顿 ≤128 排空基 vs 发射拒绝 64 槽窗口：`withInPhysicalQueue` → `illegalIssue` → `feedBackSlow` 重发，`p`/`p+64` 共槽情形）、去分配 = `deqPtr` 越过（排空信用）、「带乱序写端口的按序循环缓冲」定性；§7.7 新增「两段释放顺序」注（PSQ 槽位先于 VSQ 表项释放：排空 → 退休 / preCommitRelease 跳过，三指针汇合为全空）；§6.2 s0 行修正 `illegalIssue` 条件为「`sqIdx` 不在 `[sqDeqPtr, sqDeqPtr+64)` 窗口内」（覆盖过老与过年轻两种情形）。
15. **§8.2 增补跨 16 B Store 前递细节**：查询只发一次、以 Load 首字节所在 16 B 字为键，Store 侧 `same16B` / `next16B` 两个匹配窗口二选一（s2 物理复检同理）；`data`/`byteMask` 紧凑存储（`CalculateSelectMask` 返回字节数 → 连续 `size` 位掩码）、s2 旋转量 mod 16 回绕 → 一次前递可同时取出 Store 两个 16 B 字的字节；64 B 行边界对前递不可见（页内 `+1` 词自然进位）、仅排空时显现为两笔不同行条目的 Sbuffer 写；Load 自身跨字已拆头/尾、各查一次可命中同一条 Store。
14. **全文源码审计修正（2026-10-04）**：逐条核对全部正文与源码后修正约 43 处。要点：`C_SMF` 触发条件收紧为「多匹配且最年轻者未完整覆盖」，单匹配覆盖不全由其他源按优先级补齐、无需重发（§8.2/§8.4/附录 B/附录 C）；s0 仅对 `replayHiPrio` 发 Uncache/MSHR/TileLink-D 前递查询、合并优先级第 2 档为「Uncache 前递（仅 NC 重发）」、旁路数据在末档（§5.1/§5.3/§8.5）；RAR 地址哈希公式更正（低 5 位 `paddr[6+i]^paddr[15−i]`；高位第 4 项在 i=9/10 因 `PAddrBits`=48 被 `boundary` 截断，§7.2）；`l2_hint`/`fast_tlb_hint` 到达拍即用、仅 `loadWakeup`/`tlb_hint.resp` 延迟 1 拍（§7.0）；`mmioBusy` 仅豁免 commit-stuck 计数且不含 CBO、MMIO/NC/CBO 卡 ROB 实为写回依赖（§4.1/§6.5/§6.8/§13）；`staNukeQueryReq` 仅广播 LoadUnit、RAW 从 `storeAddrIn` 取地址（§6.2/§9.5）；RAR/RAW 查询反压为 FreeList `canAllocate`（§9.1）；AtomicsUnit：非对齐原子在 MMIO/NC 下仍报非对齐（`s_pm` 覆盖不可达，疑似 RTL 疏漏）、重定向仅清 `atom_override_xtval`、SC 写回为失败标志（§12）；`nofence`/SINVAL.VMA 解码实含 FlushPipe（注释未落实）、AMOCAS.Q 拆 4 uop 且 `_2` 无屏障属性（§14.1/§14.2）；probe 阻塞条件 `w_grantlast` = 已收到末拍授权（§14.3）；提交扫描补 `preCommitPtr.valid` 与 `!waitStoreS2`（§6.4/§7.8）；UnalignQueue 由第二笔（unalign tail）写入、`stAddrReadySqPtr` 等为组合输出（§7.8）；Sbuffer 排空条件补全（missq 超时驱逐、AtomicsUnit flush）且 PLRU 仅选排空 victim、`vecValid` 恒 true（§6.7/§6.9）；NC 合并不限 Store（§10.4）；LRQ `C_MA` 无入队拍解阻塞、唤醒取消向量仅性能计数、`replacementUpdated`/`replayCarryReg` 为死状态（§7.4）；非对齐头首过 s3 不写 LQ（§5.1）；仅 rr 型 Bank 冲突走跨 LDU 仲裁、`C_FF` 快速重发需 `stdDataWrite` 命中（§9.3）；Uncache Nack 走前端 rollback（§3.3）；带异常 MMIO/CBO 仍在 STA s3 写回（§6.2）；`violationCheckLine` 含全部 CBO、`allowEnqueue` = 占用 ≤ size−3、VSQ 退休扫描与状态机无关、`needFlush` = isAfter ∨ (flush ∧ 相等)（§7.2/§7.3/§7.7/公共约定）；结构与参数更正：`Vl/VsMergeBufferSize` 默认 16/16、HybridUnit 已移除、总线 Uncache 通道独立于 DCacheWrapper、`maxFlowNum` 为元素级 flow、`LsqEnqIO` 实含 `iqAccept`/`recoverStall`、向量拆分实际位于 `UopInfoField.genUopSeqImpl`（`UopNumDecoder` 未接入、`GenUSWholeEmul` 死代码）、`elemIdx/elemIdxInsideVd` 已接线、FreeList 释放为多位掩码两段寄存（约 2 拍）；另更新约 10 处引文行号。
