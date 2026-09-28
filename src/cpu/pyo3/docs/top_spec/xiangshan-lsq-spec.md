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

| 指令类别 | 是否经由 LSQ | 说明 |
| --- | --- | --- |
| 标量 Load / Store | 是 | 主路径 |
| 向量 Load / Store | 是 | 向量 Load 走同一批 LoadUnit；向量 Store 数据由 `VStd` 单元写入 SQ |
| 非对齐（misaligned）Load / Store | 是 | 硬件在流水线内拆分为头/尾两半，Store 跨页时借助 SQ 的 `UnalignQueue` |
| 非缓存（NC）/ MMIO Load、Store | 是 | Load 经 `LoadQueueUncache`，Store 经 SQ 的非缓存出队通路 |
| CMO（CBO clean/flush/inval/zero） | 是 | 由 SQ 出队模块的专用状态机驱动 |
| 原子访存（LR/SC、AMO、AMOCAS） | **否** | 由独立的 `AtomicsUnit` 处理，**绕过 SQ/LQ 数据通路**，见 §12 |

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
├── DCacheWrapper      (含 MainPipe / MissQueue / Uncache 总线通道)
└── (后端侧) MemCtrl    = SSIT + LFST，访存依赖预测器 MDP
```

> **实现说明**：`HybridUnit`（可执行向量访存的混合 Load 单元）在源码中存在但被硬性关闭（`MemBlock` 中 `require(HyuCnt == 0)`），当前配置下向量 Load 由 `NewLoadUnit` 承担。

---

## 2. 内存序约束与责任划分

RVWMO 的顺序要求可归纳为四条约束。LSQ 按「约束对象」分工：

| 约束 | 定义 | 约束对象 | 由谁保证 |
| --- | --- | --- | --- |
| **WAR** | 新的 Store 不能越过存在依赖的老的 Load | Store | StoreQueue：Store 仅在 `committed`（ROB 队头预提交或已退休）后才对核外可见；前递遇到歧义时判定失败并让 Load 重发 |
| **WAW** | 新的 Store 不能越过同地址的老的 Store | Store | StoreQueue：出队严格按程序序从队头进行；Sbuffer 按到达序合并同一 Cache Line；前递始终返回**最年轻**的匹配 Store |
| **RAW** | 新的 Load 不能越过存在依赖的老的 Store | Load | 两级：`LoadQueueRAW`（已执行完的 Load，事后检出则 Nuke 重取）＋ LoadUnit 流水线内的即时检查（Store 地址同拍出现则快速重发） |
| **RAR** | 程序序上先后两条同地址 Load，不能让老 Load 读到新数据、年轻 Load 读到旧数据（多核场景） | Load | `LoadQueueRAR`：记录年轻 Load 读过的地址，DCache 收到同地址 release/probe 时置 `released`，老 Load 执行时查询 |

WAR / WAW 是对 Store 的约束，违例形式直观、代价小；RAW / RAR 是对 Load 的约束，需要额外的地址保存与事后检查，是 LSQ 复杂度的主要来源。

---

## 3. 关键结构参数（DefaultConfig）

### 3.1 队列容量

| 结构 | 参数名 | 容量 | 组织形式 | 主要职责 |
| --- | --- | --- | --- | --- |
| VirtualLoadQueue (VLQ) | `VirtualLoadQueueSize` | 120 | FIFO | Load 顺序与生命周期，提供退休指针 `ldWbPtr` |
| LoadQueueRAR | `LoadQueueRARSize` | 96 | 相联 + FreeList | 多核 RAR 违例检测 |
| LoadQueueRAW | `LoadQueueRAWSize` | 56 | 相联 + FreeList | RAW 违例检测（已执行的 Load） |
| LoadQueueReplay (LRQ) | `LoadQueueReplaySize` | 120 | 分 bank + FreeList | 保存未能执行完毕的 Load，择机重发 |
| LoadQueueUncache | `LoadUncacheBufferSize` | 16 | FreeList | MMIO / NC Load 暂存与串行化 |
| VirtualStoreQueue (VSQ) | `StoreQueueSize` = `StoreQueuePhysicalSize × StoreQueueMultiple` | 64 × 2 = **128** | FIFO + 快照 | Store 顺序、分配/退休/预提交、重定向恢复 |
| PhysicalStoreQueue (PSQ) | `StoreQueuePhysicalSize` | **64** | 循环队列（数据项 + 控制项分离） | Store 地址/数据实体、前递、出队 |
| SQ UnalignQueue | `SQUnalignQueueSize` | 2 | FIFO | 跨页 Store 的第二物理地址 |
| Sbuffer | `StoreBufferSize` / `StoreBufferThreshold` | 16 行 / 阈值 9 | 按 Cache Line 相联 | 已提交 Store 的写缓冲，兼作前递源 |
| 总线 Uncache 缓冲 | `UncacheBufferSize` | 16 | 表项 + 合并逻辑 | NC/MMIO 请求发出与 NC 写合并 |

### 3.2 带宽与微架构参数

| 项目 | 值 | 参数 |
| --- | --- | --- |
| Load 流水线 | 3 条 | `LoadPipelineWidth`（LDU0-2） |
| Store 地址流水线 | 2 条 | `StorePipelineWidth`（STA0-1） |
| Store 数据流水线 | 2 条 | STD0-1 |
| SQ → Sbuffer 出队带宽 | 2 条 / 周期 | `EnsbufferWidth` |
| PSQ 提交扫描宽度 | 4 条 / 周期 | `PhysicalStoreQueueCommitSize` |
| Load 流水线级数 | s0 … s4（5 级） | `LoadStage` |
| Store 流水线级数 | s0 … s4（5 级） | `StoreStage` |
| DCache | 64 KB、4 路、256 组、64 B 行 | `WithNKBL1D(64, ways = 4)` |
| DCache Bank 数 | **32** | `DCacheBanks` |
| DCache MissQueue (MSHR) | 16 项 MissEntry | `nMissEntries` |
| ROB | 352 项 | `RobSize` |
| MDP（Store Sets） | SSIT 1024 项、LFST 64 组 | `SSITSize` / `LFSTSize`，默认**启用** |
| 路预测 (WPU) | mmru 算法，默认**关闭** | `enWPU = false` |

### 3.3 乱序窗口

- **Store 乱序窗口**：由 PSQ 容量决定，最多 64 条 Store 的物理数据同时驻留（VSQ 可登记 128 条）。Store 因此同时受 ROB 与 SQ 双重限制：**ROB 空但 SQ 满时，Store 仍无法分配**。
- **Load 乱序窗口**：由 VLQ 决定，最多 120 条 Load 在飞。
- **Nack**：当 RAR / RAW / Uncache 队列无空闲表项时，Load 无法完成本次执行，称为 Nack；该 Load 转入 LRQ 等待资源释放后重发。
- LRQ 容量刻意等于 VLQ 容量（120），其设计前提是：**只要一条 Load 持有 LQ 表项，它就一定能进入 LRQ**，因此 LRQ 对流水线不构成反压（其入队 `ready` 恒为真，溢出视为错误）。

---

## 4. 顶层结构与数据通路

### 4.1 LSQ 对外接口分组

| 接口组 | 主要信号 | 功能 |
| --- | --- | --- |
| **分配（来自后端）** | `enq`（`LsqEnqIO`：`canAccept` / `sqCanAccept` / `needAlloc` / `req` / `resp`） | Dispatch 阶段为 Load/Store 分配 `lqIdx` / `sqIdx`；`canAccept` 反压 dispatch |
| **指针反馈（到后端）** | `toLsqEnqCtrl.{lqDeq, sqDeq, lqRedirectPtr, sqRedirectPtr, lqRecoverStall, sqRecoverStall}` | 告知后端出队数量与恢复后的尾指针，使后端的影子指针与 LSQ 同步 |
| **Load 流水线** | `ldu.ldin`（s3 写回）、`ldu.rawNukeQuery`、`ldu.rarNukeQuery`、`replay`（到 s0） | 接收 Load 执行结果、接受违例查询、输出重发请求 |
| **Store 流水线** | `sta.storeAddrIn`（s1/s2）、`std.storeDataIn`（s0） | 接收 Store 地址与数据写回 |
| **ROB** | 入：`fromRob.robHeadPtr`（= ROB `pendingPtr`）、`redirect`；出：`toRob.mmioBusy`、`writeBack`、`exceptionInfo`、`sqEmpty` / `lqEmpty` | ROB 队头指针驱动预提交与退休；`mmioBusy` 阻止 ROB 在非缓存访存未完成时前进 |
| **DCache / 一致性** | 入：`release`（Cache Line 被释放/probe）、`loadWakeup`（TileLink-D 数据返回）、`l2_hint`、`tlb_hint`、`fast_tlb_hint`；出：DCache 访问请求 | 驱动 RAR 的 `released` 标记与 LRQ 的 `C_DM` / `C_TM` 唤醒 |
| **Sbuffer** | `writeToSbuffer`（2 端口）、`sbufferCtrl.{req.forceWrite, req.flush, resp.empty}` | 已提交 Store 写入 Store Buffer；`forceWrite` 加速排空，`flush` 用于 fence/CMO |
| **总线 Uncache** | `uncache.{req, resp, idResp}` | NC / MMIO 访存出入核外 |
| **MDP** | 出：`updateLFST`（`sqIdx` / `ssid` / `storeSetHit`）、`mdpTrain`；入：`wakeupToLRQ` | 训练 Store Sets 预测器；接收发射队列唤醒以提前解除 LRQ 阻塞 |
| **CSR / PMP / Trigger** | `csrCtrl.{ldld_vio_check_enable, cache_error_enable, uncache_write_outstanding_enable, hd_misalign_ld/st_enable, mem_trigger}`、`sfence` | 运行时开关与调试触发 |
| **调试 / 性能** | `debugTopDown`、`debug_ls`、`memInfo.{sqFull, lqFull}`、difftest 接口 | 顶层瓶颈归因与差分测试 |

### 4.2 队列索引的分配与恢复

LSQ 表项的分配是**两段式**的，由后端的 `LsqEnqCtrl` 与 LSQ 协作完成：

1. **Rename 预计算**：Rename 把每条 uop 的访存元素个数送给 `LsqEnqCtrl`，后者按前缀和预先算出每条 uop 的 `lqIdx` / `sqIdx` 区间（`respStartPtr` / `respEndPtr`）。向量指令按元素数占用**连续多个**表项。
2. **Dispatch 实际分配**：Dispatch 通过 `enqLsq` 提交分配请求，LSQ 真正写入表项并推进尾指针；同时校验实际分配的索引与预计算值一致。
3. **资源不足**：任一队列满则 `canAccept` 拉低，Dispatch 整体停顿，不存在部分分配。

**重定向恢复**：预测错误冲刷时，尾指针冻结，`LsqEnqCtrl` 进入 `waitLsqRecover` 状态并对 Dispatch 拉起 `recoverStall`。

- LQ 侧：`lqRedirectPtr` 直接给出恢复后的尾指针（约 4 周期）。
- SQ 侧：需遍历 `VirtualStoreQueue`——将比重定向目标更年轻的表项标记 `needCancel`，回滚虚拟入队指针，再据快照推算出恢复后的**物理** SQ 尾指针 `sqRedirectPtr`，同时回灌 `LsqEnqCtrl` 与 PSQ。遍历期间 `sqRecoverStall` 保持有效。

---

## 5. Load 处理流程

### 5.1 流水线各阶段功能

| 阶段 | 功能 |
| --- | --- |
| **s0** | 入口仲裁（§5.2）；计算 vaddr 与字节掩码；对齐性三判定（是否对齐、是否跨 16 B bank 内字、是否跨 bank 需拆分）；发出 TLB 请求、DCache 请求（虚地址）以及全部前递查询（SQ / Sbuffer / Uncache 缓冲 / MSHR / TileLink-D）；发出投机唤醒 |
| **s1** | 接收 TLB 结果（命中/缺失、paddr、PBMT、异常）；用物理地址更新 DCache 与前递请求；执行 Load 触发器（断点）；**非对齐头**在此注入 `unalignTail` 回到 s0；对同拍在飞的 STA s1/s2 地址做第一次 Store→Load 违例比较（`C_NK` 来源之一） |
| **s2** | 接收 PMP 结果并分类 NC / MMIO；生成最终异常（访问错、非对齐 MMIO、Tag 错误、前递被拒等）；接收 DCache 结果（缺失 / bank 冲突 / MSHR 拒绝）与全部前递结果，判定是否还需访问 DCache；向 RAR / RAW 发出违例查询；**汇总 13 位 Replay 原因向量**并判定快速重发资格；数据合并通路并行工作 |
| **s3** | 决定最终归宿三选一：**快速重发**回 s0 / **慢速重发**（写 LRQ）/ **写回**（标量 `ldout`、向量 `vldout`）；除快速重发外的请求一律写 LQ 表项（地址、NC/MMIO 属性、重发信息）；接收 RAR 违例应答与前递 `matchInvalid`，据此发出 rollback；撤销 s2 已发出的无效查询；输出唤醒取消与异常信息 |
| **s4** | 仅服务于非对齐头：将头保持一拍，回送 s3 与尾拼接后统一写回 |

### 5.2 s0 入口仲裁优先级

s0 每周期从下列来源中按固定优先级选一个请求（高 → 低）：

| 优先级 | 来源 | 含义 |
| --- | --- | --- |
| 1 | `unalignTail` | 非对齐拆分的后半，由 s1 注入。**最高优先级**以避免拆分对死锁 |
| 2 | `replayHiPrio` | LRQ 判定的高优先级重发（含 NC/MMIO 非缓存重发） |
| 3 | `fastReplay` | s3 直接回环的快速重发 |
| 4 | `replayLoPrio` | LRQ 其余重发；若其比在飞的首次发射 Load 更年轻则被压后 |
| 5 | `prefetchHiConf` | 高置信度硬件预取（当前配置下预取已移入 DCache MainPipe，此源关闭） |
| 6 | `vectorIssue` | 向量发射（枚举中保留） |
| 7 | `scalarIssue` | 发射队列送来的新 Load |
| 8 | `prefetchLoConf` | 低置信度硬件预取（同上，关闭） |

### 5.3 Load 的数据来源与前递

Load 的最终数据可能来自多个源，s2 的数据合并通路按固定优先级选择：

**SQ 前递 > Uncache 缓冲旁路 > Sbuffer 前递 > MSHR 数据 > TileLink-D 数据 > DCache / 旁路数据**

前递的详细规格见 §8。

### 5.4 非对齐 Load

v3 **不使用独立的 MisalignBuffer**，而是在流水线内拆分：

1. s0 判定 `crossBank`（跨越 16 B 对齐 bank，含跨 4 KB 页）则标记为非对齐头 `unalignHead`。
2. s1 生成尾请求（下一 bank 地址、剩余掩码，并**强制重新查询 TLB**，因此跨页可正确翻译），以最高优先级注入 s0。
3. 头尾各自独立走完流水线；头在 s4 等待，回到 s3 与尾拼接（数据移位后合并、异常取或、重发原因合并、唤醒与写回取与）。
4. 若尾无法注入，头转为快速重发。
5. 非对齐**异常**仅对标量 NC 访存产生；非对齐 MMIO 产生访问错。

> `EnableHardwareLoadMisalign` / `EnableHardwareStoreMisalign` 仅决定 CSR `smblockctl` 中能力位的复位值；v3 的访存流水线**无条件**执行硬件拆分，软件只能读取该能力位。

---

## 6. Store 处理流程

### 6.1 STA / STD 拆分

Store 需要地址与数据两个操作数，二者的依赖关系与就绪时间通常不同，且要做的事差异很大：数据操作一般仅需位操作（单周期可完成），地址操作需 TLB 翻译、PMP/PMA 权限检查、违例检测等（无法单周期完成）。因此昆明湖将 Store 拆为两条 uop，分别由 **STA（Store Addr）** 与 **STD（Store Data）** 流水线执行。

**收益**：任一方就绪即可执行，提高执行单元利用率。
**代价**：（1）Store 发射队列需容纳两倍 uop；（2）执行地址操作时拿不到数据，此时若检出与年轻 Load 的依赖，也无法前递数据（这正是 `C_NK` 快速重发存在的原因）。

### 6.2 STA 流水线各阶段功能

| 阶段 | 功能 |
| --- | --- |
| **s0** | 入口仲裁（`unalignTail` > `scalarIssue` > sbuffer 预取）；vaddr 与掩码；对齐判定（`cross16Byte` → 非对齐头，`cross4KPage`）；若 `sqIdx` 已离开 PSQ 则判 `illegalIssue`；发出 TLB 请求与 DCache 地址请求 |
| **s1** | TLB 结果与异常；Store 触发器；**广播违例查询** `staNukeQueryReq`（paddr / mask / 匹配类型）给所有 LoadUnit 与 `LoadQueueRAW`；向 MDP 发出 `updateLFST`；注入非对齐尾；**写 SQ 控制/数据项的地址部分**（paddr、vaddr、mask、size、`tlbMiss`、非对齐标记）；跨页尾把第二物理地址存入 `UnalignQueue`；向 STA 发射队列反馈慢速重发（TLB miss、非法、年轻跨页头、UnalignQueue 满） |
| **s2** | PMP 检查；NC/MMIO 分类；最终异常（含 NC 非对齐的 `storeAddrMisaligned`、非对齐 MMIO / 向量 / CBO 的访问错）；DCache 响应；**补写 SQ 控制项**（nc / mmio / exception / `memBackTypeMM`） |
| **s3** | 非队头请求在此终止；写回载荷（尾与 s4 保持的头拼接）经一段与 RAW 违例检测对齐的延迟后，作为 **STA → ROB 写回**；输出异常信息。MMIO / CBO Store **不在此写回**，而由 SQ 在提交时通过 `mmioStout` 写回 |
| **s4** | 保持非对齐头一拍，供 s3 拼接 |

> 为保证顺序，**年轻的跨页头若不在 SQ 地址就绪队头会被杀掉**（`youngCrossHead`），确保跨页拆分按序发生。

### 6.3 STD 流水线

STD 实质为单级：接收标量 Store 数据（向量数据由 `vstdIn` 预成形送入并优先仲裁），校验 `sqIdx` 在范围内，然后（1）**写 SQ 数据项**（data + sqIdx）；（2）对标量非 AMO 的 std **写回 ROB**（表示「Store 数据已就绪」）；（3）将 AMO 数据旁路给 `AtomicsUnit`；（4）向发射队列反馈。

### 6.4 Store 在 SQ 中的生命周期

| 状态位 | 含义 | 置位时机 |
| --- | --- | --- |
| （VSQ）`allocated` | 虚拟表项已分配 | Dispatch 入队 |
| `addrValid` | 地址已写入 | STA s1 |
| `dataValid` | 数据已写入 | STD 写回（CBO.zero 强制数据为 0） |
| `hasException` | 该 Store 带异常 | STA s2 |
| `committed` | 可安全对核外可见 | 提交扫描（宽度 4）：表项早于 `preCommitPtr`/`retiredPtr`、无异常、地址与数据均有效 |
| `handleFinish` | NC/MMIO/CBO 已完成核外交互 | 写回 fire 或 NC `idResp` 到达 |
| （出队）`deqPtr` 前进 | 表项释放 | Cacheable：Sbuffer 写成功；向量 inactive 项：直接跳过；NC/MMIO/CBO：`handleFinish && committed` |

**预提交（pre-commit）**：VSQ 把 `robIdx` 等于 ROB 队头的表项标为 `preCommitPtr`，使 Store **可以在 ROB 真正退休之前**就开始排空，缩短提交到写缓冲的间隔；`retiredPtr` 则对应已退休的更老表项。

PSQ 内部维护两个指针：`rdataPtr`（读取/拆分指针，可超前）与 `deqPtr`（出队指针）。二者在 MMIO / CBO 处必须重合，因为这类操作只能在队头执行。

### 6.5 出队目的地选择

队头表项按其 `memoryType` 与 `isCbo` / `cboType` 选择去向：

| 条件 | 目的地 | 完成条件 |
| --- | --- | --- |
| Cacheable 且非 CBO | **Sbuffer**（2 端口，严格顺序） | Sbuffer 接收成功 |
| NC（PBMT 非缓存，主存区） | **Uncache 缓冲**，`nc = true` | 收到 `idResp` 确认 |
| MMIO（设备 / IO 区） | **Uncache 缓冲**，`nc = false` | 收到 `resp` 并写回 |
| CBO.zero | 以整行零写入 Sbuffer，再触发 Sbuffer 排空 | Sbuffer 排空完成 |
| CBO.clean / flush / inval | 先排空 Sbuffer，再向 DCache 发 CMO 请求 | 收到 CMO 响应 |

出队严格保序：第 `i` 端口的有效以第 `i-1` 端口有效为前提；队头若是 NC/MMIO/CBO，会**阻塞所有更年轻的 Store**。

**CBO 状态机**：`idle → writeZero → flushSb → writeback`（zero）或 `idle → flushSb → sendReq → waitResp → writeback`（clean/flush/inval）；`flushSb` 需等待 Sbuffer 与出队数据队列皆空。
**非缓存 Store 状态机**：`idle → sendReq →`（NC）`waitReqAck → idle`（收到 `idResp`）或（MMIO）`waitResp → writeback`；写回携带总线返回的 `hardwareError` / `storeAccessFault`。
仅当 `!isCacheable && !isCbo && allValid && !hasException && committed` 时才允许进入非缓存处理。

### 6.6 非对齐 Store 与 UnalignQueue

跨页 Store 的 SQ 数据项只保存第一页的物理地址高位；第二页地址由 STA s1 存入深度为 2 的 `UnalignQueue`（仅在地址就绪队头处按序入队）。出队时，跨页队头取出第二地址以构造第二个 Sbuffer 写端口请求。

该队列同时向前递模块暴露 `forwardEntries` / `forwardValid`：若 Load 命中某条更老跨页 Store 的第二页，前递判定为 `forwardInvalid`，让 Load 重发——**v3 不支持跨页前递**。UnalignQueue 满时 STA s1 反馈慢速重发。

### 6.7 Sbuffer

Sbuffer 按 Cache Line 累积已提交的 Cacheable Store（16 行，每行含数据、字节掩码、物理/虚 Tag、状态）：

- **写入**：物理 Tag 命中活动行则按字节合并；否则插入空闲行（奇偶均衡 + PLRU 替换）。
- **排空到 L1D**：满足以下任一条件——活动行数达阈值（SQ 拉起 `force_write` 时阈值下调）、活动行数达 `size-1`、有效行数满、单行驻留超时、或收到显式 `flush`（fence / CMO）。
- **状态机**：`idle / replace / drain_all / drain_sbuffer`。`drain_all` 同时排空 SQ 与 Sbuffer；`drain_sbuffer` 阻止 SQ 写入、仅排空 Sbuffer（用于 Tag 不一致等微架构排空）。
- **前递角色**：Sbuffer 是 Load 的**第二前递源**，做虚 Tag（s1）+ 物理 Tag CAM 匹配，返回字节级 `forwardMask` / `forwardData`；CAM 不一致时给出 `matchInvalid`。

### 6.8 WAR / WAW 的保证方式

- **WAW**：出队严格按程序序；Sbuffer 按到达序合并（同字节后写覆盖前写）；前递永远返回最年轻的匹配 Store，因此对外可见值即最新写入值。
- **WAR**：Store 只有在 `committed`（ROB 队头预提交或已退休）之后才对核外可见，此时更老的 Load 必然已完成；MMIO / CBO / NC 仅在队头排空并以 `mmioBusy` 阻塞 ROB；任何可能读到陈旧或歧义数据的 Load（多匹配、跨页、虚实地址别名）都会被判前递失败并重发，从而在 Store 可见之后重新读取。

---

## 7. 各队列功能规格

### 7.1 VirtualLoadQueue（VLQ）

- **职责**：Load 的**逻辑队列**。每条 Load flow 从分配到执行完毕占一项，限定在飞 Load 数量，并提供程序序参考指针 `ldWbPtr`（= 出队指针），供 RAR / LRQ 判断「更老的 Load 是否都已完成」。
- **容量与组织**：120 项，严格 FIFO，循环入队/出队指针；向量 uop 占 `numLsElem` 个连续表项。
- **表项状态**：`allocated`（占用）、`committed`（**注意命名歧义：此处含义是「Load 已执行完成、可写回」**，并非 ROB 提交）、`robIdx`、`isvec`。
- **生命周期**：Dispatch 分配 → Load s3 写回且无需重发时置 `committed` → 队头连续满足 `allocated && committed` 时清除 `allocated` 并推进 `deqPtr`（每周期最多 `CommitWidth` = 8 项）→ 冲刷时清除所有 `needFlush` 表项并回滚入队指针。
- **入队**：索引由 `LsqEnqCtrl` 预计算，VLQ 只校验「未绕圈即有空位」，并断言实际索引与预计算一致。失败 → `canAccept = 0` → Dispatch 停顿。
- **出队**：**不由 ROB 提交驱动**，而由程序序完成驱动。
- **对外**：`ldWbPtr` 输出给 RAR / LRQ；`lqDeq` / `lqRedirect` / `lqRecoverStall` 反馈给后端入队控制；`lqFull` / `lqEmpty` 作为资源状态。

### 7.2 LoadQueueRAR

- **职责**：检测**多核场景**下的 Load-Load 顺序违例。年轻 Load 读过的 Cache Line 若随后被其他核更新（DCache 收到 release/probe 而释放副本），则更老 Load 若读到更新值即构成违例，需冲刷重执行。
- **容量与组织**：96 项相联表 + FreeList（分配 3 端口 = `LoadPipelineWidth`，释放 4 端口）。地址以**哈希后的 16 位部分物理地址**存入 CAM（`LqPAddrModule`），以省面积；不做 Cache Line 粒度检查。
- **表项状态**：`allocated`、`uop{robIdx, lqIdx}`、哈希 paddr、`released`。
- **生命周期**：
  - **分配**：Load s2，且仅当该 Load 之后仍有未写回的更老 Load（`isAfter(lqIdx, ldWbPtr)`）时才需登记；若表项为 NC，或数据已有效且同 Cache Line 的 release 正在飞行（1~2 拍窗口内），则分配时即置 `released`。
  - **置 released**：DCache 的 `release` CAM 端口命中。
  - **释放**：`ldWbPtr` 越过其 `lqIdx`（所有更老 Load 已写回）；或冲刷；或流水线在 1~2 拍后撤销查询（`revokeLastCycle` / `revokeLastLastCycle`，例如 s3 发现该 Load 其实要重发或异常）。
- **违例查询**：每端口做 CAM 地址匹配 ∧ `allocated` ∧ `released` ∧ 表项 `robIdx` 比查询 Load 更老 → 下一拍输出 `nuke`。消费者是 Load s3，经 CSR `ldld_vio_check_enable` 门控后转成 `flushAfter` 级 rollback。
- **满与 Nack**：`req.ready` 来自 FreeList 的 `canAllocate`；`lqFull` 刻意保守（要求空闲 ≥ 2 × `LoadPipelineWidth`），因为非对齐重发需要头尾一对表项。

### 7.3 LoadQueueRAW

- **职责**：强制 Store→Load 顺序。Load 执行时若存在地址未知的更老 Store，则可能读到陈旧数据；当该 Store 地址出现且与 Load 重叠时，回滚该 Load。同时为 MDP 提供训练信息。
- **容量与组织**：56 项相联表 + FreeList（预分配模式）。两套 CAM：`LqPAddrModule`（DCache 字偏移以上的 24 位部分物理地址，支持 Cache Line 粒度匹配，CAM 端口数 = `StorePipelineWidth` = 2）与 `LqMaskModule`（字节掩码重叠判定）。
- **表项状态**：`allocated`、`uop{robIdx, sqIdx, pc, ftqPtr/Offset, isRVC, …}`、`paddr`、`mask`、`datavalid`（Load 确实取到了数据）；另有瞬态 `willRevoke`。
- **生命周期**：
  - **分配**：Load s2，条件为 `stAddrReadySqPtr.isBefore(load.sqIdx)`，即**存在地址尚未就绪的更老 Store**；否则无需登记。
  - **释放**：`stAddrReadySqPtr` 到达或越过其 `sqIdx`（所有更老 Store 地址已知）；或冲刷；或 1~2 拍后撤销。
- **违例检测（Store 侧）**：输入是 STA s1 的地址写回。匹配条件为 `allocated` ∧ 物理地址匹配（`cbo.zero` 带整行标记时按 Cache Line 匹配）∧ 字节掩码重叠 ∧ Load 的 `robIdx` 比该 Store **更年轻** ∧ `datavalid` ∧ 未被冲刷 ∧ `!willRevoke`。
- **最老违例者选择**：以 `RollbackGroupSize` = 8 为一组做分层年龄矩阵选择，跨 `TotalSelectCycles` 拍完成；随后发出 `RedirectLevel.flush`、目标为该 Load 自身 PC 的重定向（若 Store 本身 TLB miss 则抑制），并经 `mdpTrain` 送出同一重定向用于训练 MDP。
- **对外**：`lqFull`（= FreeList 空）供 LRQ 解除 `C_RAW` 阻塞。

### 7.4 LoadQueueReplay（LRQ）

- **职责**：保存所有无法在流水线内完成的 Load，在阻塞条件解除后重新发射；并保证前进性（含全局「特殊模式」防活锁），使 LQ 最终必然排空。
- **容量与组织**：120 项 + FreeList；按 `LoadPipelineWidth` 分 bank（表项号 = `i × 3 + port`），每条 Load 流水线一个重发端口。
- **表项状态**：`allocated`、`scheduled`（已选中，正在/即将重发）、`blocking`（等待唤醒事件）、`strict`（MDP 严格等待）、`cause`（13 位原因向量）、`uop`、`vaddr`、`isNC`、`vecReplay`（向量元素/掩码信息）、`blockSqIdx`（等待的 Store）、`missMSHRId`、`tlbHintId`、`replayCarry`、`dataInLastBeat`、`replayResidenceCycles`（性能计时）。
- **生命周期**：Load s3 且 `need_rep` 为真、且本次请求本身不是 LRQ 重发时分配；重发返回后若仍需重发则复用原表项并清 `scheduled`；重发成功则释放；冲刷则释放 `needFlush` 表项。`blocking` 初值按原因分类：`C_BC` / `C_NK` / `C_DR` / `C_WF` 立即解除；`C_TM`（等 TLB hint）、`C_DM`（等数据已回填）、`C_FF`（等 Store 数据同拍就绪）按条件解除。
- **唤醒条件（按原因）**：

| 原因 | 解除阻塞条件 |
| --- | --- |
| `C_MA` | 所等待的 Store 地址就绪（`stAddrReadySqPtr` / `stAddrReadyVec` / `sqEmpty`） |
| `C_FF` | 所等待的 Store 数据就绪 |
| `C_TM` | `tlb_hint` id 匹配或全局 `replay_all`；`fast_tlb_hint` 可在 s0 直接唤醒 |
| `C_DM` | TileLink-D `loadWakeup` 的 mshrId 匹配，或 `l2_hint`（按 `isKeyword` 选首/末拍） |
| `C_RAR` | RAR 不再满，或该 Load 已成为最老（`!isAfter(lqIdx, ldWbPtr)`） |
| `C_RAW` | RAW 不再满，或 `blockSqIdx` 已退休 |
| `C_UNCACHE` | `mmioWakeup` / `ncWakeup` 的 lqIdx 匹配 |
| `C_SMF` | `blockSqIdx` 已越过 `sqDeqPtr` |

- **出队（重发）**：两级——s0 做选择（先按原因类优先级，再按程序序最老，否则按 age 最老），s1 驱动请求并打上 `replayHiPrio` / `replayLoPrio` 入口标记，携带 `mshrId`、`replayQueueIdx`、`cause`、`forwardDChannel`、`uncacheReplay` / `ncReplay` 及向量字段。每端口有冷却计数器（`ColdDownCycles` = 16，阈值默认 12）限制连续发射；s1 遇冲刷或表项释放则取消。
- **不可反压**：`enq.ready` 恒为真，溢出按错误处理（依赖 §3.3 的容量等同关系）。
- **特殊模式**：当 ROB 队头对应的表项驻留 2048 周期而 ROB 队头未推进时置 `specialMode`，由 LoadUnit 强制放行卡住的队头，防止活锁。

### 7.5 LoadQueueUncache

- **职责**：串行化非缓存 Load。**MMIO Load 只允许在 ROB 队头（非推测状态）发往总线；NC Load 允许提前发射**。同时保存返回数据供重发的 Load 取用，并上报总线异常。
- **容量与组织**：16 个独立 `UncacheEntry` + FreeList。NC 请求经 `TwoLevelRRArbiter` 轮询仲裁；**MMIO 请求绕过仲裁，具有绝对优先级**。
- **表项状态**：`req_valid`、`req`、`slaveAccept` / `slaveId`（总线返回的 outstanding id 路由）、`uncacheData`、`nderr` / `derr`、`needFlushReg`、`uncacheState`。
- **状态机**：

| 状态 | 含义 | 转移条件 |
| --- | --- | --- |
| `s_idle` | 等待 MMIO 到达 ROB 队头 / NC 请求有效 | `canSendReq` = `req_valid ∧ ¬needFlush ∧ (req.nc ∨ robIdx === rob.pendingPtr)` → `s_req` |
| `s_req` | 等待被选中并送上总线通道 | `uncache.req.fire` → `s_resp` |
| `s_resp` | 等待总线响应（锁存 data / nderr / derr） | `uncache.resp.fire` → `s_wakeup`；被冲刷 → `s_idle` |
| `s_wakeup` | 通知 LRQ 该 Load 可解除阻塞 | `mmioWakeup` / `ncWakeup` fire → `s_wait` |
| `s_wait` | 等待 LoadUnit 来取写回数据 | 写回 fire（`ncOut` / `mmioOut` 被旁路匹配消费）或冲刷 → `s_idle` |

> `s_req` / `s_resp` 期间的冲刷通过 `needFlushReg` **延迟**到总线响应返回后才生效——已发出的总线事务无法取消。

- **入队**：来自 Load s3（`ldu.ldin` 中 `mmioOrNc` 的请求），按 `robIdx` 排序后寄存一拍入队；条件为有效、未冲刷、无 Load 异常、无其他重发原因、且（`mmio` ∨ `nc`）。
- **满时的处理**：`req.ready` 恒为真，若 FreeList 无法分配，则选出最老者发出 `RedirectLevel.flush`、目标为其自身 PC 的 rollback（即 `nack_rollback`），从前端重新取指执行。
- **数据旁路**：`bypass(w)` 端口——s0 携带 `{lqIdx, isNCReplay, isMMIOReplay}` 查询，与在飞的 `ncOut` / `mmioOut` 做 CAM 匹配，s1 返回 paddr、s2 返回 `{data, nderr, derr}`，使重发的 Load **无需重发总线事务**即可取得数据；随后该表项 fire 并释放。
- **对外**：`rob.pendingPtr` 入、`rob.mmioBusy` 出（阻止 ROB 在非缓存访存未完成时提交）；`exceptionInfo` 出（`nderr` → load access fault，`derr` → hardware error）。

### 7.6 支持结构：LoadQueueData 与 FreeList

- **LoadQueueData**：**不是** Load 数据缓冲，而是一组带 CAM 能力的寄存器堆库，用于存放 Load 侧的**匹配键**：`LqPAddrModule`（精确 / Cache Line 粒度 / release 违例三种地址比较）、`LqMaskModule`（字节掩码重叠比较）、`LqRawDataModule`（分 bank 多写口数据阵列）、`LqVAddrModule`（虚地址比较，当前未使用）。使用者仅 RAR（哈希 16 位 paddr）与 RAW（24 位 paddr + 掩码）。Load 的写回数据直接进寄存器堆 / 向量合并缓冲，非缓存 Load 的数据存于 `UncacheEntry`。
- **FreeList**：RAR / RAW / LRQ / Uncache 共享的乱序表项分配器，把物理表项号与程序序解耦，使表项在条件满足时即可释放。采用 `allocateReq`（投机预览）+ `doAllocate`（确认）两阶段协议，释放宽度 4；`enablePreAlloc` 模式下 `canAllocate` 来自寄存的预分配窗口（RAW / LRQ / Uncache 使用），因此流水线看到的「满」反映的是上一拍占用——这是各队列预留余量而非精确判满的原因。

### 7.7 VirtualStoreQueue（VSQ）

- **职责**：Store 的**逻辑队列**，每条 Store uop 一项，负责分配、提交/退休顺序、预提交与重定向恢复；本身不保存 Store 数据。
- **表项内容**：`robIdx`、`uopIdx`、`reqNum`（该 uop 占用的物理槽数）、`allocated`。向量 uop 一对多映射到连续的物理槽区间 `[reqStartPtr.sqIdx, reqEndPtr.sqIdx)`。
- **派生指针**：`retiredPtr`（早于 ROB 队头者）、`preCommitPtr`（`robIdx` 等于 ROB 队头者，允许**在退休前**开始排空）、`redirectPtr`（恢复）、`physicalQueueEnqPtr`（物理尾指针）。
- **快照机制**：`StoreQueueSnapshotInterval` = 1，即**每个虚拟表项都是一个快照**，记录其结束时的物理 `sqIdx`，使 VSQ 无需遍历全部表项即可重建物理指针——这是恢复正确性的前提（源码硬性要求为 1）。
- **恢复流程**：三态遍历状态机 `idle / release / walk`——先释放已退休的队头，再对比重定向目标标记 `needCancel`、回滚虚拟入队指针，最后在流水 P3 级输出 `sqRedirectPtr`（存活尾部的物理结束指针，若已空则为退休指针），同时回灌 `LsqEnqCtrl` 与 PSQ；整个过程 `sqRecoverStall` 有效。

### 7.8 PhysicalStoreQueue（PSQ）

- **职责**：保存 Store 实体（地址、数据、属性），提供 Store→Load 前递，并按序把已提交 Store 排空到 Sbuffer / 非缓存通路 / CMO 通路。
- **容量与组织**：64 项循环队列，**数据项与控制项分离**：`dataEntries`（`uopIdx`、`size`、`vaddr`、`paddrHigh`、`byteMask`、`data`、`memoryType`、`cboType`、`prefetch`、`isHyper`，无需复位）与 `ctrlEntries`（`addrValid`、`dataValid`、`waitStoreS2`、`vecInactive`、`cross16Byte`、`hasException`、`committed`、`handleFinish`、`isCbo`，需复位）。
  - 地址只保存页内偏移以上的 `paddrHigh`，低 12 位复用 `vaddr`，以省面积。
- **子模块**：`ForwardModule`（前递，§8）、`DeqModule`（出队与非缓存/CBO 状态机）、`EnterSbufferQueue`（2 深顺序 FIFO，解耦 SQ↔Sbuffer 时序，仅在 Sbuffer 真正接收后才归还出队信用）、`UnalignQueue`（§6.6）。
- **对 Load 侧输出**：`stAddrReadySqPtr` + `stAddrReadyVec[64]`、`stDataReadySqPtr` + `stDataReadyVec[64]`、`sqEmpty`、`physicalUpperSqIdx`。前两者驱动 **RAW 的分配与释放**，后两者与 vec 一起驱动 **LRQ 的 `C_MA` / `C_FF` / `C_SMF` 唤醒**。
- **对 ROB**：入 `fromRob.robHeadPtr`（直接接 ROB 的 `pendingPtr`，SQ 内部没有独立的逐条提交端口）与 `redirect`；出 `toRob.mmioBusy`、`writeBack`（MMIO/CBO 带异常的写回）、`exceptionInfo`、`sqEmpty` / `sqFull` / `sqDeq` / `sqDeqPtr`。

---

## 8. Store-to-Load Forwarding 规格

### 8.1 为什么需要前递

Store 在 SQ 中的停留时间不可预知，让 Load 等待 Store 写入 Sbuffer 太慢，因此几乎所有使用 SQ 的架构都支持 SQ 前递：Load 查询**程序序上距离它最近的、存在地址依赖的 Store**，若其数据在 SQ 中则直接取用。前递同时也是避免 WAR 违例的手段之一（§6.8）。

### 8.2 匹配与选择

- **年龄窗口**：仅考虑 `deqPtr` 与查询 Load 的 `sqIdx` 之间的表项（循环队列需分低/高两段计算；越界的 Load 钳位到 `physicalQueueUpper`）。
- **地址匹配**：虚地址匹配（页 Tag + 16 B 字内偏移；跨 16 B 的 Store 额外比较 `next16B`；CBO 按整行 `sameLine`），并要求 `addrValid`。
- **字节重叠**：Store 的字节范围与 Load 的字节范围有交集。
- **选择**：在所有匹配者中取**最年轻**的一条（`findYoungest`）。
- **数据合成**：把选中 Store 的数据与掩码按 Load 的字节偏移**旋转对齐**，再与 Load 的结束掩码相与，得到字节粒度的 `forwardData` / `forwardMask`。

> **与 V2 的重要差异**：V2 支持**从 SQ 中多条 Store 按字节合并**后前递给一条 Load；v3 改为**只从单条最年轻的匹配 Store 前递**，若该 Store 不能完整覆盖 Load 所需字节，则判定前递失败并让 Load 重发（对应新增的重发原因 `C_SMF`）。这一调整正是 V2 文档中「昆明湖 V3 计划调整前递方式」的落地：以少量重发换取大幅简化的查找逻辑（不再需要对 SQ 全部表项的全部字节做多路地址匹配与顺序比较）。

### 8.3 三段流水划分

| 段 | 功能 |
| --- | --- |
| Stage 0 | 生成 Load 的 `sqIdx` 年龄掩码；计算 Load 的字节起止；锁存 MDP 信息 |
| Stage 1 | 虚地址匹配 + 字节重叠 + 年龄筛选 → 选出最年轻匹配者；计算 `dataInvalid`、`multiMatch`、MDP 严格等待、UnalignQueue 命中 |
| Stage 2 | 生成前递数据与掩码；校验物理地址；输出响应（请求后 2 拍） |

`s1Resp`（早期响应，含 `dataInvalidFast` / `forwardMaskFast`）在当前实现中被恒置无效；实际生效的是 `s2Resp`。

### 8.4 前递失败的分类

| 信号 | 含义 | Load 侧后果 |
| --- | --- | --- |
| `dataInvalid` | 匹配到 Store 但其**数据未就绪**，附带应等待的 `sqIdx` | 重发（`C_FF`），LRQ 等该 Store 数据就绪后唤醒 |
| `addrInvalid` | 匹配到 Store 但其**地址未就绪**，附带 `sqIdx` | 重发；亦是 MDP 等待的依据 |
| `matchInvalid` | 虚地址匹配但**物理地址不匹配**（虚实别名） | `RedirectLevel.flush` 回滚，从该 Load 重新取指 |
| `forwardInvalid` | 多匹配但最年轻者未完整覆盖 / 非零 CBO（无数据） / 命中 UnalignQueue（跨页不支持前递） | 重发（`C_SMF` 等） |

### 8.5 前递源汇总

一条 Load 的数据可能来自：**SQ 前递**、**Uncache 缓冲旁路**（NC/MMIO 重发）、**Sbuffer 前递**、**MSHR 数据**、**TileLink-D 返回数据**、**DCache 命中数据**；s2 按 §5.3 的优先级合并。

---

## 9. Replay 与违例处理

### 9.1 Replay 原因（`LoadReplayCauses`）

编码即优先级：**编码越小优先级越高**（源码明确警告不可随意调整，否则可能死锁）。Load s2 汇总原因向量，LoadUnit 在需要重发时选出其中优先级最高者。

| 编码 | 代号 | 原因 | 性能计数器名 | 当前状态 |
| --- | --- | --- | --- | --- |
| 0 | `C_UNCACHE` | 非缓存（NC/MMIO）Load 需等待总线 | `uncache` | 有效 |
| 1 | `C_SMF` | SQ 多匹配前递无效（最年轻匹配 Store 未完整覆盖） | `storeQueue_multi_match` | 有效（v3 新增） |
| 2 | `C_MA` | 访存依赖预测违例（Store Set 命中的 Store 地址未就绪） | `mem_amb` | 有效 |
| 3 | `C_TM` | TLB Miss | `tlb_miss` | 有效 |
| 4 | `C_FF` | Store-to-Load 前递失败（Store 数据未就绪） | `forward_fail` | 有效 |
| 5 | `C_DR` | DCache 重发（Miss 但无法分配 MSHR） | `dcache_replay` | 有效 |
| 6 | `C_DM` | DCache Miss | `dcache_miss` | 有效 |
| 7 | `C_WF` | 路预测失败 | `wpu_fail` | **恒为假**（路预测已关闭） |
| 8 | `C_BC` | DCache Bank 冲突 / 非对齐尾拆分失败 | `bank_conflict` | 有效 |
| 9 | `C_RAR` | LoadQueueRAR 无空间接收 | `rar_nack` | 有效 |
| 10 | `C_RAW` | LoadQueueRAW 无空间接收 | `raw_nack` | 有效 |
| 11 | `C_NK` | Store→Load 违例（Nuke，流水线内即时检出） | `nuke` | 有效 |
| 12 | `C_MF` | MisalignBuffer 满 | `misalign_buffer_full` | **恒为假**（v3 已无 MisalignBuffer，源码留有 `TODO: remove C_MF`） |

> **Nack 的判定位置**：RAR / RAW 的查询在 Load **s2** 发出，两队列以 FreeList 的 `canAllocate` 驱动 `req.ready`；`rarNack` / `rawNack` 分别置 `C_RAR` / `C_RAW`，该 Load 因此不写回，并在 s3 写入 LRQ。若 s3 随后发现该查询本不必要（异常或其他重发原因），会通过 `revokeLastCycle` / `revokeLastLastCycle` 让 RAR/RAW 释放刚分配的表项。
> 注意：RAR / RAW 中的 `allowEnqueue` 仅用于性能统计，真正的资源反压来自 `lqFull`。

### 9.2 LRQ 的三种选择逻辑

LRQ 出队时的候选选择由三种逻辑组合（§7.4）：

1. **按原因类别的两级优先**：高优先类 = `C_DM` ∨ `C_FF` ∨ `C_UNCACHE`（这些原因解除后重发收益最大），其余为低优先类。
2. **程序序最老**：在 `ldWbPtr` 起的窗口（步长 4）内匹配 `uop.lqIdx`，选出程序序最老者。
3. **age 矩阵最老**：按入队先后用 `AgeDetector` 选最老。

最终 `Mux(程序序最老有效, 程序序最老, age 最老)`，即**程序序优先于入队序**；再叠加每端口冷却计数节流。逐原因的优先级消解在 LoadUnit 内完成（`hasHigherPriorityCauses`）。

### 9.3 Fast Replay（快速重发）

快速重发是**抢占 Load 流水线入口**的重发机制：原因与资格在 **s2** 判定，`fastReplay.valid` 在 **s3** 发出，直接回环到**同一** LoadUnit 的 s0，无需经过 LRQ 排队。其入口优先级仅次于 `unalignTail` 与 `replayHiPrio`（见 §5.2），高于新发射的 Load。

当前允许快速重发的情况有 **4 种**（比 V2 文档多一种）：

| 情况 | 原因码 | 说明 |
| --- | --- | --- |
| DCache MissQueue 满 / 拒绝 | `C_DR` | MissEntry 全被占用且请求无法合并时重发 |
| DCache Bank 冲突 | `C_BC` | 同一拍多条 Load 命中同一 Bank 时只有一条完成，其余重发；下一拍通常即可成功 |
| 流水线内 Store→Load 违例 | `C_NK` | Load 与更老 Store 地址同拍且相同，因 Store 地址/数据拆分执行，此时拿得到地址拿不到数据 → 快速重发；重发后该 Store 要么已失败重发、要么已写入 SQ |
| 前递失败 | `C_FF` | Store 数据未就绪导致前递失败（v3 新增） |

Bank 冲突的快速重发额外经过一个**跨 LDU 的全局两级轮询仲裁**，避免多条流水线同拍抢占。

**DCache MissQueue（MSHR）**：负责处理 Miss 的 Load、Store 与原子请求，含 16 项 MissEntry，每项负责一个请求并由一组状态寄存器控制其流程。Miss 请求分配空闲 MissEntry，在一定条件下**合并**或**拒绝**；进入后在允许时向 L2 发 Acquire，L2 返回数据后经 DCache MainPipe 回填。因此同时在飞、Miss 在不同 Cache Line 上的访存请求最多 16 个。

**为什么 DCache 要分 Bank**：多 Bank 是为多条访存流水线同时提供多个读口以提高并行度。替代方案要么使用多套真实读口（多个地址解码器、多路选择器与真实多端口 SRAM），要么复制整个 Cache，电路代价都更大。v3 的 Bank 数为 32。

### 9.4 违例与冲刷的退出路径

所有 rollback 来源经 `selectOldestRedirect` 归并后，由 `mem_to_ooo.memoryViolation` 送出；**全部是前端重取型重定向**（携带 ftqIdx / ftqOffset / 目标 PC），而非 ROB 内部冲刷。

| 路径 | 来源 | 级别 | 目标 |
| --- | --- | --- | --- |
| **Nuke（RAW 违例）** | `LoadQueueRAW` → `nuke_rollback` | `flush` | 违例 Load 自身 PC，从前端重取 |
| **RAR 违例** | LoadUnit s3（RAR 的 `nuke` 应答，受 `ldld_vio_check_enable` 门控） | `flushAfter` | 该 Load 自身 PC |
| **前递别名（`matchInvalid`）** | LoadUnit s3 | `flush` | 该 Load 自身 PC |
| **非缓存 Nack** | `LoadQueueUncache` → `nack_rollback` | `flush` | 最老被拒 Load 的 PC |
| **异常** | 常规写回通路（`exceptionVec`），非 MemBlock 重定向输出 | — | 由 ROB/后端生成，跳陷阱处理程序 |

### 9.5 Nuke 的定义

**Nuke** 指产生了严重流水线违例、不得不从**前端取指**重新开始执行（名称取自「核弹」）。在 v3 中它对应 `C_NK` 原因码与 `nuke_rollback` 重定向路径。RAW 违例的检测分两部分：

- **LoadQueueRAW**：检测**已执行完**的 Load——Store 地址写入 SQ 时与 RAW 中更年轻且已取到数据的 Load 做 CAM 比较，命中则 Nuke。
- **LoadUnit 流水线**：检测**正在 STA 流水线中做地址操作**的 Store——s1/s2 广播 `staNukeQueryReq` 给所有 LoadUnit 与 RAW 队列，若发现同拍在飞、地址相同的更年轻 Load，则让该 Load 快速重发（§9.3）。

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

| 编码 | 名称 | 区域 | 缓存性 | 内存序 |
| --- | --- | --- | --- | --- |
| `b000` | `cacheable` | Memory | Cacheable | RVWMO 弱序 |
| `b001` | `memoryPbmtNc` | Memory | Non-Cacheable（PBMT=NC，直写主存） | RVWMO 弱序 |
| `b010` | `memoryPbmtIo` | Memory | Non-Cacheable（PBMT=IO） | I/O 强序 |
| `b101` | `devicePbmtNc` | Device | Non-Cacheable | RVWMO 弱序 |
| `b111` | `deviceIo` | Device | Non-Cacheable | I/O 强序 |

判定辅助：`isDeviceRegion = bit2`；`isMMIO = bit1`（PBMT-IO 与设备 IO）；`isPbmtNC = bit0 ∧ ¬bit1`；`isCacheable = ¬bit0 ∧ ¬bit1`。

> 相比 V2 文档的三模式表（Main Memory / NC / I/O），v3 进一步区分了**主存区与设备区**下的 NC 与 IO，共 5 种取值。

**幂等性（Idempotent）**：多次执行完全相同的访存，结果与执行一次相同。NC 地址的数据不因 Load 行为改变（幂等）——只要两次 NC Load 之间没有 Store 修改该地址，读到的值必然相同；而 I/O 寄存器（如 UART）可能读后自清空（非幂等）。v3 **没有专门的幂等性信号**，最接近的是 `memBackTypeMM`（1 = 主存，0 = IO）与 `memoryType` 的区域位。

### 10.3 处理路径

| 指令类型 | 路径 | 是否需到 ROB 队头 |
| --- | --- | --- |
| MMIO Load | `LoadQueueUncache` → 总线 Uncache 通道 | **是**（`robIdx === rob.pendingPtr`） |
| NC Load | `LoadQueueUncache` → 总线 Uncache 通道 | **否**，地址与数据就绪即可发出 |
| MMIO Store | StoreQueue 非缓存出队通路 → 总线（不写 Sbuffer） | 是（`committed`） |
| NC Store | StoreQueue 非缓存出队通路 → 总线 | 是（`committed`） |

NC Load 之所以可以推测执行，正因 NC 幂等且只要求 RVWMO 弱序。

### 10.4 NC 写合并

总线 Uncache 通道对 **NC Store** 实现写合并，窗口为 **8 字节**（`XLEN/8`）：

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

| 表 | 索引 | 容量 | 功能 |
| --- | --- | --- | --- |
| **SSIT**（Store Set Identifier Table） | PC | 1024 项（直接映射） | 每条 Load/Store 有一个（不一定唯一的）SSID 标记其所属 Set；表项含 `valid` / `ssid` / `strict` |
| **LFST**（Last Fetched Store Table） | SSID | 64 组 × 2 位 | 给出该 Set 中最新一条 Store 的信息，即 Load 需要等待的 Store |

**流程**：SSIT 在 **Decode** 阶段按 PC 读出，结果随 uop 送到 Rename；LFST 在 **Rename** 阶段按 SSID 读出 `shouldWait` 与 `sqIdx`；Dispatch 据此设置 `loadWaitBit` / `waitSqIdx` / `loadWaitStrict`，使该 Load 在发射队列中等待指定 Store。

**违例惩罚**：Load 执行时若 `storeSetHit` 且所等待的 Store 地址仍无效，则置重发原因 `C_MA`，转入 LRQ，待该 Store 地址就绪（`stAddrReadySqPtr` / `stAddrReadyVec`）后唤醒。SQ 侧另有 `strict` 模式的精确等待逻辑。

**训练**：STA s1 通过 `updateLFST` 上报 `sqIdx` / `ssid` / `storeSetHit`；RAW 违例发生时经 `mdpTrain` 送出重定向信息，用于更新 SSIT/LFST（PC 经 XOR 折叠哈希索引）。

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
- **流程**：TLB 翻译（轮询至命中）→ PMP 与内存类型检查 → **排空 Sbuffer 并等待其空** → 经 DCache 专用原子端口发出请求（LR 在 `block_lr` 期间被阻塞以抵御 LR 风暴）→ Miss/重发则重发直至 MissQueue 完成 → 锁存响应数据（按 size 符号扩展；SC 返回成功位）→ 写回整数寄存器堆与 ROB。
- **NC / MMIO 与权限违例**：`pmp.mmio ∨ Pbmt.isIO ∨ Pbmt.isNC`（或 PMP 读/写违例）**不执行原子操作**，直接产生 load/store access fault；非对齐原子产生对应的地址非对齐异常（在 MMIO/NC 情况下让位于 access fault）。
- **重定向**：AMO 发射永不从发射队列重发（反馈恒命中），重定向只是复位其状态机。

---

## 13. 相关 RISC-V 扩展

| 扩展 | 名称 | v3 实现情况 |
| --- | --- | --- |
| **Zicclsm** | Misaligned Loads And Stores（非对齐访存） | RVA23 要求实现主存区域的非对齐访存（不要求 AMO 非对齐），且只保证正确性不保证性能。v3 **不再使用独立 MisalignBuffer**：Load 在流水线内拆分为头/尾两半（尾以最高优先级重注入 s0，头在 s4 等待并于 s3 拼接），Store 跨页时把第二物理地址存入深度 2 的 `UnalignQueue`。非对齐异常仅对标量 NC 产生，非对齐 MMIO 报访问错，非对齐原子报地址非对齐异常。能力位由 `smblockctl` 暴露，但硬件拆分是无条件的 |
| **CMO** | Base Cache Management Operation（缓存管理） | 引入一组 Cache 的 Inval / Clean / Flush 指令，实现软件对 CPU 内 Cache 的管理。v3 由 SQ 出队模块的 CBO 状态机驱动（`CboType` = clean / flush / inval / zero）：zero 走 Sbuffer 整行置零再排空；其余先排空 Sbuffer 再向 DCache 发 CMO 请求。CBO 仅在 SQ 队头执行，并以 `mmioBusy` 阻塞 ROB |
| **Svpbmt** | 基于页表的内存属性 | PTE 第 62:61 位 2 bit PBMT 字段，非 0 时覆盖 PMA；派生出 §10.2 的 5 种 `memoryType` |
| **Svnapot** | NAPOT Translation Contiguity（连续页表管理） | naturally aligned power-of-2，允许 OS 通过页表项将多个连续基准页合并为一个更大的逻辑页映射。标准 sv39 仅 4 KB / 2 MB / 1 GB 三种页大小：过多 4 KB 小页会加剧 TLB 负担，直接用 2 MB / 1 GB 大页又可能浪费内存或因内存不足无法分配，NAPOT 提供了中间态页大小 |

---

## 附录 A：源码索引

| 功能域 | 文件（相对 `src/main/scala/xiangshan/`） |
| --- | --- |
| 访存顶层 | `mem/MemBlock.scala` |
| LSQ 封装与入队控制 | `mem/lsqueue/LSQWrapper.scala`（`LsqWrapper`、`LsqEnqCtrl`） |
| Load 队列顶层 | `mem/lsqueue/LoadQueue.scala` |
| VLQ / RAR / RAW / LRQ / Uncache | `mem/lsqueue/VirtualLoadQueue.scala`、`LoadQueueRAR.scala`、`LoadQueueRAW.scala`、`LoadQueueReplay.scala`、`LoadQueueUncache.scala` |
| Load 侧 CAM 与分配器 | `mem/lsqueue/LoadQueueData.scala`、`FreeList.scala` |
| Store 队列 | `mem/lsqueue/NewStoreQueue.scala`（`StoreQueue`、`PhysicalStoreQueue`、`ForwardModule`、`DeqModule`、`EnterSbufferQueue`、`UnalignQueue`）、`VirtualStoreQueue.scala` |
| LSQ 公共定义 | `mem/lsqueue/LSQCommon.scala`（`MemoryType`、`CboType`）、`LSQBundle.scala`（各类 IO Bundle）、`ExceptionInfoGen.scala` |
| 访存流水线 | `mem/pipeline/NewLoadUnit.scala`、`NewStoreUnit.scala`、`StdExeUnit.scala`、`VStdExeUnit.scala`、`AtomicsUnit.scala`、`package.scala`（`LoadStage` / `LoadEntrance` / `StoreStage` / `StoreEntrance`） |
| 接口 Bundle | `mem/Bundles.scala`（`SQForward`、`SbufferForward`、`UncacheForward`、`LoadForwardQueryIO`、`StoreNukeQueryReq`、`LoadNukeQueryReq/Resp`） |
| Store Buffer | `mem/sbuffer/Sbuffer.scala` |
| 访存依赖预测 | `mem/mdp/StoreSet.scala`（`SSIT`、`LFST`）、`mem/mdp/WaitTable.scala`（未接线）、`backend/ctrlblock/MemCtrl.scala` |
| DCache / MSHR / 路预测 | `cache/dcache/DCacheWrapper.scala`、`cache/dcache/mainpipe/MissQueue.scala`、`cache/dcache/loadpipe/LoadPipe.scala`、`cache/wpu/WPU.scala` |
| 总线非缓存通道 | `cache/dcache/Uncache.scala` |
| PMA / PMP / PBMT | `backend/fu/PMA.scala`、`backend/fu/PMP.scala`、`cache/mmu/MMUBundle.scala`、`cache/mmu/MMUConst.scala`、`system/SoC.scala` |
| 参数与配置 | `Parameters.scala`、`top/Configs.scala`（`DefaultConfig` = `BaseConfig` + `WithNKBL1D(64, ways=4, numMemChannels=2)`） |
| 后端执行单元配置 | `backend/BackendParams.scala`（LDU0-2 / STA0-1 / STD0-1）、`backend/fu/FuConfig.scala`（`ldu` / `sta` / `std` / `vstd`） |

> **配置提示**：`top/Configs.scala` 中的 `MinimalConfig` 会大幅缩小各队列（VLQ/RAR/RAW/LRQ = 24/24/12/24、PSQ = 16、Uncache = 8）并把 L1D 降为 32 KB，仅用于快速仿真。本文所有数值取 `DefaultConfig`。

## 附录 B：与昆明湖 V2 文档版的主要差异

| # | V2 文档描述 | v3 源码实际 |
| --- | --- | --- |
| 1 | SQ 56 项单一 FIFO | PSQ 64 项 + VSQ 128 项两级结构（数据/控制项分离、快照恢复、预提交） |
| 2 | VLQ 72 / RAR 72 / RAW 32 / Uncache 4 / Replay 72 | 120 / 96 / 56 / 16 / 120 |
| 3 | DCache 每组 8 个 Bank | `DCacheBanks = 32`（64 KB、4 路、16 MSHR 不变） |
| 4 | 前递支持 SQ 中**多条 Store 按字节合并** | 只从**单条最年轻**匹配 Store 前递；覆盖不全则判 `C_SMF` 失败并重发（即 V2 所称「V3 计划调整前递方式」） |
| 5 | 11 种 Replay 原因，`C_MA` 在 bit 0 | **13 种**，编码即优先级：新增 `C_UNCACHE`(0) 与 `C_SMF`(1)，其余整体后移；`C_NK` 语义是 Store→Load 违例（Nuke）而非 SLF 违例 |
| 6 | Fast Replay 3 种情况，S3 → S0 | **4 种**（增 `C_FF`），流水线为 s0…s4 五级；Bank 冲突另有跨 LDU 全局 RR 仲裁 |
| 7 | MDP「已实现但未启用」 | **默认启用**（`StoreSetEnable` / `LFSTEnable` / `EnableMdp` 均为真）；反而 LWT（WaitTable）成为未接线的死代码 |
| 8 | 路预测「已实现但未启用」 | 仍然成立（`enWPU = false`），且 `C_WF` 恒为假、LoadUnit 不再暴露路预测端口 |
| 9 | LVP / LAP「初步实现」 | **无任何对应实现**；`lvpred_*` 标识符实为访存依赖预测 CSR，易混淆 |
| 10 | 非对齐用各 1 项的 Load/Store MisalignBuffer | 无 MisalignBuffer：Load 流水线内头尾拆分 + s4 保持拼接；Store 用深度 2 的 `UnalignQueue`；`C_MF` 恒为假且源码标注待删除 |
| 11 | 三种访存模式（Main Memory / NC / I/O） | 5 值 `memoryType`（区分主存区/设备区 × PMA/PBMT-NC/PBMT-IO） |
| 12 | 向量 Load/Store 由 LSQ 保证 | 仍成立，但 `HybridUnit` 被 `require(HyuCnt == 0)` 关闭，向量 Load 走 `NewLoadUnit`、向量 Store 数据走 `VStd` |
| 13 | `allowEnqueue` 为资源判满依据 | RAR/RAW 的 `allowEnqueue` 仅用于性能统计，真正反压来自 `lqFull` / FreeList |
| 14 | 未提及 | 新增：LRQ「特殊模式」防活锁（队头驻留 2048 周期）、LRQ 容量等于 VLQ 容量故不可反压、AtomicsUnit 独立通路、VSQ 预提交 |

## 附录 C：原文遗留问答题的当前答案索引

上一版附录 A 收录了原指南以「请完成任务」留下的问题。基于 v3 源码，其中若干已可回答：

| 编号 | 问题 | 现状 |
| --- | --- | --- |
| A-1 | Store 拆成 STA 与 STD 进入不同 IssueQueue 有什么好处？ | 见 §6.1：二者就绪时间与工作量差异大，独立发射可提高执行单元利用率；代价是 Store IQ 需容纳双倍 uop |
| A-2 | Load Forward 的数据共有几个来源？ | 见 §8.5：SQ、Uncache 缓冲旁路、Sbuffer、MSHR、TileLink-D、DCache，共 6 个，按固定优先级合并 |
| A-3 | 为什么 SQ 通过控制 Forward 就可以避免 WAR 违例？ | 见 §6.8：Store 仅在 `committed` 后对核外可见；任何歧义/陈旧的前递都被判失败并让 Load 重发，使 Load 在 Store 可见后重新读取 |
| A-9 | LoadQueueReplay 的仲裁逻辑是怎样的？ | 见 §9.2：原因类两级优先 + 程序序最老（`ldWbPtr` 窗口）+ age 矩阵最老，三者组合并叠加冷却节流 |
| A-10 | Store Sets 原始方法与香山实现的差异？ | 部分可答：SSIT 为 1024 项**直接映射**（非组相联）、PC 经 XOR 折叠哈希索引、增加 `strict` 位与 `strictResetPeriod` 严格期机制、LFST 表项宽度仅 2 位；另有独立的 `EnableMdp` 运行时开关 |
| A-4 / A-5 / A-6 / A-7 / A-8 | RAR 执行结果枚举、DCache 侧 RAR 处理、RVWMO 下 I/O 属性、Svpbmt 基础、NC 直写主存的好处 | 属体系结构/手册范畴，源码无法直接给出；其中 A-5 相关的 `release` CAM 端口与 RAR `released` 置位时机见 §7.2 |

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
