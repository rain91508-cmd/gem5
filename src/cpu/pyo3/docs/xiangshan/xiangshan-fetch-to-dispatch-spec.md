# 香山昆明湖 V3 取指供给与指令缓冲（ICache / ITLB / IBuffer / 译码）功能规格说明

> **文档性质**：本文是**功能规格**（functional spec），描述取指供给侧（ICache / WayLookup / ITLB / InstrUncache）、指令缓冲（IBuffer）与译码（DecodeStage / FusionDecoder）的职责、状态、流程与对外接口，不展开电路实现细节。  
> **基线**：昆明湖 V3 源码树（本仓库），参数取 `DefaultConfig` 实际生效值。  
> **姊妹篇**：分支预测与取指目标生成详见《BPU / FTQ / IFU 功能规格说明》（`xiangshan-bpu-spec.md`，下称 BPU 规格）；重命名与分发详见《Rename & Dispatch 功能规格说明》（`xiangshan-rename-dispatch-spec.md`，下称重命名规格）。本文起点是 FTQ 的预取/取指请求出口、终点是 rename 入口，与两篇规格互不重叠：**BPU/FTQ/IFU（含预译码与 PredChecker）内部见 BPU 规格 §3–§12，重命名/分发内部见重命名规格 §4–§8**。  
> **术语约定**：一个「取指块」（fetch block / FB）指 64 B 窗口内从 `startPc` 开始的指令序列（BPU 规格术语）；`pf` 指 ICache 预取（prefetch），`fetch` 指正式取指；「2-fetch / 2-prefetch」指相邻两块合批访问；宏指令（mop）指 IBuffer 输出的一条指令，uop 指译码拆分后的单元；模块名与信号名保留英文原名以便对照源码。文中所有行号基于本仓库当前源码。

---

## 1. 设计目标与范围

### 1.1 从取指到分发的「供应链」

> **概览**：前端是一条五段供应链：①**BPU/FTQ** 产出「取指目标流」（BPU 规格 §2）；②**ICache** 按目标流把指令字节从 L2 取回并缓存——它的难点是 SRAM 单口与「预测领跑」的矛盾，解法是**预取先行**：预取流水提前查 ITLB + meta 并把「这一块在哪个 way、是否 MMIO、有没有异常」写进 WayLookup，主流水只用这些现成结论读 data，不再查 meta；③**IFU** 划指令边界、RVC 展开、预译码兜底（BPU 规格 §12）；④**IBuffer** 在取指与译码之间做 48 项弹性缓冲，并顺手维护 vtype 推测链；⑤**译码**（CtrlBlock 内 DecodeStage + FusionDecoder）把宏指令变成 uop、发出 RAT 读地址、做相邻指令融合，交rename。**一句话总结：本文管的是「供给与缓冲」——ICache 保证「要的块已经在手边」，IBuffer/译码保证「后端饿不着、改写不过来」。**

### 1.2 覆盖范围

| 模块 | 文件（`src/main/scala/xiangshan/`） | 本文覆盖程度 | 章节 |
| --- | --- | --- | --- |
| Frontend 顶层连接 | `frontend/Frontend.scala` | 全量（连接与冲刷扇出） | §2 |
| ICache 顶层 / 参数 / 组织 | `frontend/icache/ICache.scala`, `ICacheImp.scala`, `Parameters.scala` | 全量 | §3 |
| ICacheWayLookup | `frontend/icache/ICacheWayLookup.scala` | 全量 | §4 |
| ICachePrefetchPipe | `frontend/icache/ICachePrefetchPipe.scala` | 全量 | §5 |
| ICacheMainPipe | `frontend/icache/ICacheMainPipe.scala` | 全量 | §6 |
| ICacheMissUnit / ICacheMshr | `frontend/icache/ICacheMissUnit.scala`, `ICacheMshr.scala` | 全量 | §7 |
| MetaArray / DataArray / Replacer / CtrlUnit | `frontend/icache/ICacheMetaArray.scala` 等 | 全量 | §8 |
| ITLB / PMP | `cache/mmu/TLB.scala`, `frontend/Frontend.scala` | 接口级（页表遍历概要） | §9 |
| InstrUncache | `frontend/instruncache/*.scala` | 全量（IFU 侧 `IfuUncacheUnit` 见 BPU 规格 §12.4） | §9 |
| IBuffer（含 VTypeGen） | `frontend/ibuffer/*.scala`, `backend/decode/VTypeGen.scala` | 全量 | §10 |
| DecodeStage / DecodeChannels | `backend/vector/Decoder/` | 顶层全量；向量译码表内部到「mop→uop 拆分」粒度 | §11 |
| FusionDecoder | `backend/decode/FusionDecoder.scala` | 全量 | §11 |
| CtrlBlock decode buffer / 流水寄存 | `backend/CtrlBlock.scala` | 全量（decode 侧） | §11.1、§12 |
| BPU / FTQ / IFU | `frontend/bpu/`, `frontend/ftq/`, `frontend/ifu/` | **不在本文**（BPU 规格 §3–§12） | — |
| Rename / Dispatch | `backend/rename/`, `backend/dispatch/` | **不在本文**（重命名规格 §4–§8） | — |
| SimFrontend | `frontend/simfrontend/` | 不覆盖 | — |

### 1.3 顶层结构

`Frontend.scala` 中前端整体连接如下（`Frontend.scala:132-270`；BPU 规格图 §1.3 的供给侧补全）：

```
FTQ ──toPrefetch──▶ ICachePrefetchPipe ──写──▶ WayLookup ──读──┐
 │                     │  ▲ missResp                            │
 │                     │（meta 读 + ITLB + PMP 预解）            ▼
 └──toMainPipe───▶ ICacheMainPipe ◀── data 读(DataArray) ◀──────┘
                        │  ▲ missReq / missResp（MissUnit → L2 TileLink）
                        ▼
                      IFU ──toIBuffer(36 宽)──▶ IBuffer(48 项) ──out(8)──▶ CtrlBlock
                                                                 decode buffer(8) → DecodeStage
                                                                 → decodePipeRename → FusionDecoder → Rename
```

关键宽度与出入（`frontend/FrontendParameters.scala`、`xiangshan/Parameters.scala`）：

- IBuffer 入队宽 `IBufferEnqueueWidth = FetchBlockInstNum + NumWriteBank = 32 + 4 = 36`（`FrontendParameters.scala:91`）——IFU 侧做了写 bank 预对齐，队首带至多 `NumWriteBank-1` 个气泡（BPU 规格 §12.1 的 `compact`），故入队口比最大指令数多 4。
- IBuffer 出队宽 = `DecodeWidth = 8`（`Parameters.scala:81`）。
- `itlbPortNum = 1`、`ipmpPortNum = 2`（`xiangshan/Parameters.scala:224-225`）：整个 ICache 只有 PrefetchPipe 发 ITLB 请求；PMP 检查器 2 个，MainPipe 与 PrefetchPipe 各一（`Frontend.scala:160-191`）。

---

## 2. 取指供给侧总览（Frontend 顶层）

> **概览**：Frontend 顶层要防的问题是「五六个部件各自冲刷、各自反压，谁也不能冲掉别人还没消费的东西」。①取指请求链是单向的：FTQ 预取口 → PrefetchPipe →（WayLookup）→ MainPipe → IFU → IBuffer → CtrlBlock，每段只对上一段反压；②冲刷有三档：后端重定向（redirectFlush，全冲）、BPU s2/s3 override（flushFromBpu，只冲该 ftqIdx 及更年轻的在途块）、fence.i（清 meta + 停 miss）；③CSR 侧的控制都过寄存器延迟（tlbCsr 1 拍、csrCtrl 2 拍、sfence 2 拍、fencei 1 拍），保证跨时钟域稳定。**一句话总结：Frontend = 一条流水 + 三档冲刷 + 一组延迟寄存的 CSR 控制。**

### 2.1 模块连接清单（`Frontend.scala`）

| 连接 | 位置 | 说明 |
| --- | --- | --- |
| `icache.io.fromFtq <> ftq.io.toICache` | `:232` | 预取 + 取指请求 + 冲刷（BPU 规格 §3.4） |
| `ftq.io.fromICache.fromMainPipe := icache.io.toFtq.fromMainPipe` | `:233` | MainPipe 消费 2-fetch 的反馈，决定 `fetchPtr` +2/+1 |
| `icache.io.flush := DontCare` | `:234` | **死输入**（附录 B）；实际冲刷一律走 `fromFtq.redirectFlush` |
| `ifu.io.fromICache <> icache.io.toIfu` | `:237` | 取回的块送 IFU |
| `ifu.io.toIBuffer <> ibuffer.io.in` | `:244` | 36 宽入队 |
| `ibuffer.io.flush := needFlush = RegNext(io.backend.toFtq.redirect.valid)` | `:140, 253` | **仅后端重定向冲 IBuffer**（BPU override 不冲——错误指令尚未入队到错误路径时，IFU 侧已由 flushFromBpu 拦下） |
| `ibuffer.io.fromBackend := io.backend.toIBuf` | `:254` | decodeCanAccept / resumingVType / vtype 恢复信息 |
| `io.backend.cfVec <> ibuffer.io.out` | `:260` | 8 宽出队到 CtrlBlock |
| `icache.io.softPrefetchReq <> io.softPrefetch` | `:215` | 后端 `prefetch.i`（LduCnt 个口） |
| `icache.io.csrPfEnable := RegNext(csrCtrl.pf_ctrl.l1I_pf_enable)` | `:240` | CSR 关硬件预取 |
| `icache.io.fencei := RegNext(io.fencei)` | `:241` | fence.i：清 meta valid + 停 miss 写回 |
| `itlb.io.flushPipe.foreach(_ := icache.io.itlbFlushPipe)` | `:196` | PrefetchPipe s1_flush 冲 ITLB 流水 |
| `pmpChecker ×2 (sameCycle=true)` | `:160-191` | MainPipe / PrefetchPipe 各一口 PMP+PMA 检查 |
| `itlb = Module(new TLB(coreParams.itlbPortNum, nRespDups=1, Seq(false), itlbParams))` | `:194` | 单口非阻塞 ITLB |
| `itlbRepeater1 = PTWFilter(...)`；`itlbRepeater2 = PTWRepeaterNB(...)` | `:209-212` | ITLB miss → PTW 请求链（§9.1） |
| `instrUncache.io.fromIfu <> ifu.io.toUncache` | `:263` | MMIO/NC 取指总线主设备 |
| `io.error <> RegNext(errorReg.bits.toL1BusErrorUnitInfo(...))` | `:267-268` | ECC 检错上报 BEU |
| `wfi` | `:218-222` | wfiReq 延迟 1 拍发 ICache/InstrUncache；两者 `wfiSafe` 相与返回 |

### 2.2 冲刷扇出总表

| 冲刷源 | IBuffer | ICache（Prefetch/MainPipe/WayLookup/MissUnit） | ITLB | IFU |
| --- | --- | --- | --- | --- |
| 后端重定向（`backend.toFtq.redirect`） | `RegNext(redirect.valid)` 全冲（`Frontend.scala:140,253`） | `redirectFlush` 全冲：WayLookup 双指针清零、MainPipe/PrefetchPipe 各级、prefetch MSHR（fetch MSHR 不冲） | `redirect := DontCare`（靠 flushPipe，`Frontend.scala:197`） | backendRedirect 冲全流水（BPU 规格 §10.2） |
| BPU s2/s3 override（`flushFromBpu`） | 不冲 | MainPipe s0 看 stage2+stage3、s1 看 stage3；PrefetchPipe s0 同、s1 同（软预取免疫）；WayLookup `writePtr` 回退 0/1 | — | flushFromBpu（BPU 规格 §10.4） |
| fence.i | 不冲 | `metaArray.flushAll` 清全部 valid；MSHR 置 fencei 停写回（§7.5） | 不冲 | — |
| IFU wbRedirect | 不直接冲 IBuffer（经 FTQ 转 redirect，指向更年轻路径时由后续 redirectFlush 冲） | 同后端重定向（flushAfter level） | — | 自冲 |

> IBuffer 不受 BPU override 冲刷的原因：override 的块尚未经过 IFU s2 的 `enqEnable` 写入（或已写入的错误路径指令会在 redirectFlush 时清掉）；若已入队且随后端重定向，`needFlush` 一拍内清除。详见 BPU 规格 §10.2 表。

---

## 3. ICache 总体组织

> **概览**：ICache 是 64KB、4 路、256 组、64B 行的读-only 缓存，它防的问题是「预测流水每拍要一块，但 SRAM 是单口的」。①把「查 meta（tag 比较）」从取指主路上摘出去：预取流水（PrefetchPipe）先行查 ITLB + meta，把结果写进 32 项 WayLookup；②主流水（MainPipe）只读 data 阵列，按 WayLookup 给的 waymask 直接拿数，省一拍 tag 比较；③相邻块合批（2-prefetch / 2-fetch）提高每拍供给量，meta 阵列按组号奇偶切成两个 interleaved bank 支持双行并发读；④缺失走 14 个 MSHR（4 fetch + 10 prefetch）向 L2 发 TileLink Get，回填同时把 waymask 广播给 MainPipe/PrefetchPipe/WayLookup 三方就地更新。**一句话总结：ICache = 「预取流水预解元数据 + 主流水读数据 + miss 通路回填并广播」三线并行。**

### 3.1 参数与容量（DefaultConfig 实际生效值）

`DefaultConfig` 不覆盖 `frontendParameters`，以下全部取 `ICacheParameters` 默认值（`frontend/icache/Parameters.scala:29-68`；`top/Configs.scala:170-172` 注释确认 64KB）：

| 参数 | 值 | 行号 | 含义 |
| --- | --- | --- | --- |
| `nSets` | 256 | Parameters.scala:29 | 组数（idxBits=8） |
| `nWays` | 4 | :30 | 路数 |
| `rowBits` | 64 | :31 | 每 data bank 位宽（64B 行 ÷ 8 bank） |
| `blockBytes` | 64 | :32 | 行大小 |
| `Replacer` | `"setplru"` | :35 | 可选 random/setlru/setplru |
| `NumFetchMshr` | 4 | :37 | fetch MSHR 数 |
| `NumPrefetchMshr` | 10 | :38 | prefetch MSHR 数 |
| `MetaEcc` / `DataEcc` | parity / parity | :42-43 | 可选 none/identity/parity/sec/secded |
| `NumInterleavedBank` | 2 | :49 | meta 奇偶组分体 bank 数 |
| `MetaWaySplit` / `MetaDataSplit` | 2 / 1 | :50-51 | meta SRAM 物理切分 |
| `DataPaddingBits` | 1 | :54 | 64 data + 1 parity + 1 padding = 66 位 SRAM |
| `EnableCtrlUnit` | true | :57 | ECC 注入/校验控制器 |
| `PortNumber` | 2 | :68 | 并发访问相邻行的端口数（硬编码 2） |

派生量（`xiangshan/cache/L1Cache.scala:45-70`、`icache/Parameters.scala:103,117-144`）：

- `idxBits=8`、`blockOffBits=6`、`untagBits=14`、`pgIdxBits=12`、`pgUntagBits=12`、`tagBits = PAddrBits − 12`（PAddrBits=48 → tag 36 位）。
- `AliasTagBits = untagBits − pgIdxBits = 2`（vipt 别名位，随 acquire 送给 L2 消别名，`ICache.scala:55-58`）。
- `DataBanks = 512/64 = 8`；`DataSramWidth = 64+1+1 = 66`；`MetaSramWidth = 69`（`ICacheMetadata{phyTag 36 + maybeRvcMap 32} + parity 1`）。
- `MaxInstNumPerBlock = 32`；`NumInterleavedSet = 128`。
- 总线：`beatBits = l1BusDataWidth = 256`（`xiangshan/Parameters.scala:890`）→ 一行 64B 需 **2 beat** 回填。
- ICache 顶层 `sourceId = IdRange(0, 14+1)`（`ICache.scala:39-52`）。

### 3.2 阵列组织

| 阵列 | 组织 | 复位 | 说明 |
| --- | --- | --- | --- |
| meta | 2 个 `ICacheMetaInterleavedBank`（按 `vSetIdx[0]` 选），每 bank `SplittedSRAMTemplate(ICacheMetaEntry, set=128, way=4, waySplit=2, dataSplit=1, singlePort=true)` + 独立寄存器 `validArray[128][4]`（复位 0） | SRAM 内部 shouldReset | 表项 `{phyTag 36b, maybeRvcMap 32b, code 1b}`；**无 dirty/coherence 位**（ICache 恒干净，一致性靠软件 fence.i，`icache/Parameters.scala:99-102`） |
| data | 8 个 `ICacheDataBank`，每 bank 每 way 手工例化 1 片 `SRAMTemplate(ICacheDataEntry, set=256, way=1, singlePort=true)`（共 32 片，逐 way 门控读 valid 省功耗，`ICacheDataBank.scala:56-69`） | 同上 | 表项 `{data 64b, code 1b, padding 1b}` |
| 替换状态 | 2 个 replacer 实例（每 PortNumber 一个），各管 128 组（`getReplacerId = vSetIdx[0]`、`getReplacerSet = vSetIdx[7:1]`，`ICacheReplacer.scala:30-34`） | — | 算法 `setplru`（实现在外部 `utility` 模块，本仓库不含其状态位实现） |

### 3.3 模块组成与数据通路（`ICacheImp.scala:102-215`）

| 生产者 → 端口 → 消费者 | 行号 | 备注 |
| --- | --- | --- |
| MainPipe `dataRead` ↔ DataArray 读口 | :125 | 唯一 data 读口 |
| PrefetchPipe `metaRead` ↔ MetaArray 读口 | :143,147 | CtrlUnit 注入期间被抢占 |
| MissUnit `metaWrite/dataWrite` ↔ 阵列写口 | :113-124,130-148 | CtrlUnit 注入期间被抢占且 miss 侧 ready 拉低 |
| MissUnit `resp` → MainPipe / PrefetchPipe / WayLookup 三方广播 | :153,194,203 | 单 Valid 广播（§7.4） |
| PrefetchPipe `wayLookupWrite` ↔ WayLookup 写口（2 口） | :202 | |
| MissUnit `resp` ↔ WayLookup `update` | :203 | miss 回填就地修正 |
| MainPipe `replacerTouch` ↔ Replacer touch；MissUnit `victim` ↔ Replacer victim | :205-206 | |
| `io.pmp(0)/(1)` ↔ MainPipe / PrefetchPipe | :208-209 | |
| `io.itlb` ↔ PrefetchPipe | :211 | 唯一 ITLB 口 |
| `bus.a ↔ missUnit.io.memAcquire`；`bus.d ↔ missUnit.io.memGrant` | :238,186 | TileLink；b/c/e 恒空（:232-236） |
| `io.toIfu.fetchReady := io.fromFtq.toMainPipe.ready` | :215 | 供性能统计 |
| `softPrefetchReq` 单寄存器缓存后拼入 `prefetcher.io.fromFtq.req(0)` | :156-178 | **软预取优先并压制 FTQ 预取；并发多请求会被覆盖丢弃**（源码 FIXME 自认） |

总线拓扑：`icache.clientNode → MemBlock.frontendBridge.icache_node（TLBuffer×2）→ l1i_logger(TLLogger) → misc_l2_pmu(BusPerfMonitor) → l1_xbar(TLXbar) → xbar_l2_buffer(TLBuffer) → L2(CoupledL2)`（`MemBlock.scala:291-301`、`XSTile.scala:70`、`L2Top.scala:88-92`）。

---

## 4. WayLookup：预解元数据队列

> **概览**：WayLookup 是 PrefetchPipe 与 MainPipe 之间的「结论备忘录」：预取流水提前查完 ITLB/meta 后，把「这块在哪个 way、物理 tag 是多少、可能有哪些 RVC 半字、有无异常」按块写入 32 项队列；主流水每拍从队头取结论读 data。它防的问题是「两个流水节奏不同、还会被重定向冲错」：①读写指针与 FTQ 的 `pfPtr/fetchPtr` 严格同构（每 entry 对应一个 ftqIdx）；②后端重定向把双指针全部清零；③BPU s3 override 只会多冲掉队尾 0 或 1 项（pf1 写入 vs bp3 冲刷的时序差）；④miss 回填通过广播把队内对应项的 waymask 就地改对。**一句话总结：WayLookup = 「预解结论的队列 + 与 FTQ 指针同构的生命周期 + miss 回填的就地修正」。**

### 4.1 组织与指针

- 深度 = `PrefetchDepth = 32`，寄存器堆 `entries`；`readPtr/writePtr` 为 `CircularQueuePtr(32)`；`empty = readPtr === writePtr`（`ICacheWayLookup.scala:50-66`）。
- **写入**（PrefetchPipe s1，`ICachePrefetchPipe.scala:299-343`）：`write.head.fire` 携带 `ftqIdx`；`writePtr += enqCnt`，`enqCnt = Mux(write.last.fire, FetchPorts, 1)`——两口同 fire 时一次写 2 块（2-prefetch）。
- **读出**：`toMainPipe.fire` 时 `readPtr += deqCnt`，`deqCnt = Mux(fromMainPipe.realTwoFetchValid, 2, 1)`——与 FTQ `fetchPtr` 推进规则完全一致（`Ftq.scala:254-256`）。
- **回退规则**（`ICacheWayLookup.scala:71-89`，注释原文要点）：
  - `io.flush`（= redirectFlush）→ `readPtr/writePtr/tailFtqIdx` 全清零。
  - `bpuS3FlushValid = shouldFlushByStage3(tailFtqIdx, true)` → `writePtr := writePtr - 1`。**只回退 1**：WayLookup 在 pf1 级写入，而 bp3 冲刷发出时最多只有 1 条尾项落在 WayLookup 里（bp3 == pf2 的时序关系）；2-prefetch 的第二块由 FTQ `canTwoPrefetch` 保证已过 pnr、在 FTQ 内部作废，无需回退 2。
- `tailFtqIdx`：`write.head.fire` 时记录本次写入最后一项的 ftqIdx，供 s3 冲刷比较（`:99-104`）。

### 4.2 表项字段（`icache/Bundles.scala:319-344`）

| 字段 | 宽度 | 写入者 | 读者 |
| --- | --- | --- | --- |
| `vSetIdx: Vec[2]` | 各 8 | PrefetchPipe s1 | MainPipe s0（data 读地址）；miss 更新比较 |
| `waymask: Vec[2]` | 各 4（one-hot） | PrefetchPipe s1（meta 比较/MissUnit 更新） | MainPipe data 读 way 选择、命中判断、replacer touch |
| `maybeRvcMap: Vec[2]` | 各 32 | PrefetchPipe s1 | MainPipe 组装 `maybeRvcMap` 下发 IFU |
| `metaCodes: Vec[2]` | 各 1（parity） | PrefetchPipe s1 | MainPipe s2 meta ECC 复查 |
| `pTag` | 36 | PrefetchPipe s1（ITLB paddr） | MainPipe s1：PMP 地址、pAddr 下发、miss 请求 `blkPAddr` |
| `isMmio` | 1 | PrefetchPipe s1（PMP mmio ∨ PBMT uncache） | MainPipe s0 禁止 2-fetch |
| `itlbPbmt` | 2（Pbmt） | PrefetchPipe s1 | MainPipe s1 uncache 判定、下发 IFU |
| `debug_ftqIdx / debug_startVAddr` | — | PrefetchPipe s1 | 仅非 FPGA 断言 |

**exceptionEntry**（`:107-114, 139-145, 170-175`）：队列外独立一项 `Valid[WayLookupExceptionEntry]`（`{itlbException: ExceptionType, gpAddr, isForVSnonLeafPTE}`）。取指块异常必然引发重定向冲刷，故只需暂存第一条异常；`write.head.fire` 且首行有异常时置入（ftq/prefetchPipe 保证同一块的两行异常相同）；随读出注入对应项；`io.flush` 或 bp3 恰好冲到 `exceptionPtr` 时清 valid。

### 4.3 miss 回填的就地更新（`Helpers.scala:200-228`）

`io.update`（MissUnit resp）对每个 entry 的两个 port 执行 `updateMetaInfo`：

1. `update.valid && !corrupt && vSetIdx 相同 && pTag 相同` → 用新 `waymask/maybeRvcMap` 覆盖并重编码 metaCodes（该行刚被回填，从 miss 变 hit）。
2. `vSetIdx 相同 && waymask 相同 && pTag 不同` → 命中的旧行已被替换，`waymask` 清零（当作 miss）。
3. 其余忽略。

**update 期间禁止出队**：`updateStall(i) = entryUpdate((readPtr+i).value)`，`canDeq = !empty && !updateStall(0)`；`canDeqTwo` 还需 `!updateStall(1)`（`ICacheWayLookup.scala:132-136`）。

### 4.4 握手与反压

| 端口 | 条件 | 行号 |
| --- | --- | --- |
| 写口 ready（2 口） | `numFreeEntries >= FetchPorts && !exceptionEntry.valid`；**两口必须同 fire**（XSError）；有异常未读出时停止写入等冲刷（省电） | `:159-178` |
| 读口 valid | `canDeq && !io.flush`；第二块 `canDeqTwo` | `:147-152` |
| MainPipe 侧断言 | 消费时与 `fromFtq.req(i).ftqIdx` 逐项比对（与 FTQ 严格同构） | `ICacheMainPipe.scala:181-194` |

---

## 5. ICachePrefetchPipe

> **概览**：PrefetchPipe 是「元数据预解流水」：①输入只有两类——FTQ 硬件预取（`bpuPtr > pfPtr` 时逐块/成对发来）与后端 `prefetch.i` 软预取（抢占 FTQ 口）；②s0 发 ITLB 读 + meta 读，s1 收翻译结果（pTag/异常/PBMT）与 meta（waymask/maybeRvcMap），合并 MissUnit 回填后把结论写 WayLookup，再做 PMP 检查；③s2 只负责「该块 miss 且合法」时向 MissUnit 发预取请求；④命中不动任何阵列——**meta/data 的写只由 MissUnit 回填完成**；⑤内部有个 5 态 FSM（Idle/ItlbResend/MetaResend/EnqWay/EnterS2）处理 ITLB/meta 未就绪的重发。**一句话总结：PrefetchPipe = 「翻译 + 查表 + 写结论 + 触发 miss」，是唯一碰 ITLB 和 meta 的取指部件。**

### 5.1 请求来源

| 来源 | 路径 | 说明 |
| --- | --- | --- |
| FTQ 硬件预取 | `Ftq.toPrefetch`（`bpuPtr > pfPtr && !redirect.valid`，`Ftq.scala:301`），2-prefetch 成对（`passedPnr(pfPtr(1)) && 同页 && 无 backendFlag`，`Ftq.scala:286-295`；BPU 规格 §3.4） | `FtqToPrefetchBundle{req×2, twoPrefetchCase}` |
| `prefetch.i` 软预取 | 后端 softPrefetchReq → `ICacheImp` 单寄存器缓存 → 拼到 `prefetcher.io.fromFtq.req(0)`（`ICacheImp.scala:156-178`） | **优先级高于 FTQ**（压制其 ready）；不进 WayLookup、不受 BPU flush；并发请求覆盖丢弃（FIXME） |
| 2-prefetch 合并模式 | `TwoPrefetchCase`：SameLine/Overlap1/Overlap2/Interleave/Conflict（`TwoFetch.scala:98-160`） | 决定 meta 读哪两行（`selectMetaVAddr/SetIdx/IsCrossLine`，`:35-69`）与结论广播到两块（`generateReqMetaInfo`，`:79-93`）；Conflict 时只预取第一块 |

CSR 门控：`s1_realFire = s1_fire && io.csrPfEnable`——CSR 关预取时 s1 结果不进 s2（不触发 miss，`ICachePrefetchPipe.scala:425`）。

### 5.2 流水级表（`ICachePrefetchPipe.scala`）

| 级 | 动作 | 关键信号 | 行号 |
| --- | --- | --- | --- |
| s0 | 收 FTQ 请求；计算 meta 读坐标（按 TwoPrefetchCase 选择 1–2 行）；拉起 ITLB 与 meta 读请求 | `s0_valid`；`s0_readMetaVAddr/readMetaSetIdx/readDoubleLine`；`fromBpuS0Flush = !软预取 && (stage2 ∨ stage3 冲刷)`；`s0_flush = io.flush ∨ fromBpuS0Flush ∨ s1_flush`；`fromFtq.ready = s1_ready && toItlb.ready && toMeta.ready && !s0_flush` | 71-103 |
| s1 | 收 ITLB 响应（pTag/异常/pbmt/gpAddr）；收 meta 响应算 waymask；合并 MissUnit 回填；**写 WayLookup**；PMP 检查；5 态 FSM 处理重发 | `s1_pTag/s1_itlbExceptionRaw/s1_itlbPbmt/s1_gpAddr`（DataHoldBypass，`tlbValidPulse`）；`s1_itlbException = s1_backendException ∨ itlb 异常`（backend 带故障 redirect 传来的页错误并入）；`getWaymask`（tag 比较，`Helpers.scala:110-114`）；`s1_isMmio = pmpMmio ∨ Pbmt.isUncache`；FSM `S1FsmState{Idle, ItlbResend, MetaResend, EnqWay, EnterS2}`；`s1_flush = io.flush ∨ fromBpuS1Flush(=stage3)` → FSM 回 Idle 且发 `io.itlbFlushPipe` 冲 ITLB 流水 | 114-425 |
| s2 | 监视 MissUnit（MSHR 命中合并，corrupt 视为未命中重新预取）；向 MissUnit 发预取请求（2:1 Arbiter） | `s2_mshrHits`（ValidHoldBypass）；`s2_miss = !hits && (port0 ∨ doubleline) && 无异常 && !isMmio`；`s2_hasSend` 防重复；`s2_flush := io.flush`；`s2_ready = s2_finish ∨ !s2_valid` | 427-503 |

**单 ITLB 口的使用**（`:160-164` 注释）：昆明湖 V3 保证单取指请求不跨页（跨页块由 IFU 拆分处理），故 s1 只发第一条 cacheline 的 vAddr 翻译，第二行复用同页结论。

### 5.3 WayLookup 写入内容（`:299-343`）

写条件：FSM 处于 EnqWay 或（Idle 且 ITLB 完成）∧ `!fromMiss.valid`（meta 正在更新）∧ `!s1_flush` ∧ `!s1_isSoftPrefetch` ∧（2-prefetch 需 `twoPrefetchCase.valid`）。写入内容见 §4.2 字段表（写入者列）；多命中（同组多 way tag 相同）有 XSError 断言。

### 5.4 与其他部件的资源关系

- **meta 读口独占**（CtrlUnit 注入除外）；**MainPipe 不读 meta**（结论全部来自 WayLookup）。
- **ITLB 独占**：`io.itlb <> prefetcher.io.itlb`（`ICacheImp.scala:211`），MainPipe 复用翻译结果。
- **MissUnit**：fetch 口（4 MSHR）天然优先于 prefetch 口（10 MSHR），prefetch 与在飞 fetch 同块同组时算命中去重（§7.2）。
- **不产生 replacer touch**、不写 meta/data。

### 5.5 冲刷语义

| 冲刷源 | 效果 |
| --- | --- |
| `io.flush`（redirectFlush） | s0/s1/s2 全冲；FSM 回 Idle |
| flushFromBpu stage2+stage3 | 冲 s0；stage3 冲 s1；**软预取免疫**（`:96-98, 418`） |
| `s1_flush` | 额外发 `io.itlbFlushPipe` 冲 ITLB 流水（`Frontend.scala:196`） |

---

## 6. ICacheMainPipe

> **概览**：MainPipe 是正式取指流水，它的特殊性在于**不查 meta**：s0 同时收 FTQ 请求与 WayLookup 结论，直接按 waymask 发 data 读；s1 收数，与在飞 MSHR 旁路合并、做 PMP/异常合成，miss 则当拍向 MissUnit 发请求（4:1 仲裁），最后组装 toIfu 响应；s2 只做 meta/data parity 复查并上报 BEU。2-fetch 在 s0 由三件事降级：data SRAM 读冲突（同 bank 同 way 不同 set 无法一拍双读）、含 MMIO 行、WayLookup 第二项无效或带 ITLB 异常——降级结果 `realTwoFetchValid` 同时反馈给 WayLookup（出队 1 或 2）与 FTQ（`fetchPtr` +1 或 +2）。**一句话总结：MainPipe = 「读 data → 补 PMP/异常 → 发 miss → 交付 IFU」，命中路径两拍、miss 由 MissUnit 接管。**

### 6.1 流水级表（`ICacheMainPipe.scala`）

| 级 | 动作 | 关键信号 | 行号 |
| --- | --- | --- | --- |
| s0 | 收 FTQ req + WayLookup entry；生成 `maybeRvcAlignInfo`；检测 data SRAM 读冲突；判定 `s0_realTwoFetchValid`；发 data 读 | `s0_valid = fromFtq.valid && fromWayLookup.valid`；冲突判定：任一 `bankOverlap && sameWay && differentSet` 组合；`s0_hasMmio/s0_hasItlbException`（禁 2-fetch）；`s0_canAccept = toData.ready && s1_ready`；`s0_flush = io.flush ∨ stage2 ∨ stage3` | 102-208 |
| s1 | 收 data 响应；MSHR 命中合并（`allowCorrupt=true`）；PMP 检查（`toPmp.valid := s1_valid`，即使 ITLB 异常也发，时序考虑）；异常合成；**miss 时发请求**（4 输入 Arbiter = 2 req × 2 line）；组装 toIfu 响应；replacer touch（命中时） | `s1_sramHits = waymask.orR`；`s1_mshrValid = checkMshrHitVec(...)`；数据选择 `DataHoldBypass(Mux(bankMshrValidReg, s1_mshrDatasReg, s1_sramDatas))`；`s1_exception = itlbException ‖ pmpException`（ITLB 优先，pAddr 无效时 PMP 结果不可信）；`s1_isMmio = pmpMmio ∨ Pbmt.isUncache`；`s1_shouldFetch = !hit && lineValid && 无异常 && !isMmio`；`s1_hasSend`（ValidHold）防重复；`s1_tlException = ExceptionType.fromTileLink(corrupt, denied)`（denied→Af，corrupt∧¬denied→Hwe）；`s1_fetchFinish = 全部行已取完或无需取`；`s1_flush = io.flush ∨ stage3`；`s1_ready = (fetchFinish && toIfu.ready) ∨ !s1_valid` | 210-473 |
| s2 | meta/data parity 复查 → BEU + `toIfu.corrupt`（晚 1 拍、无握手）；`EnableCorruptRefetch` 时发 metaFlush 清 valid（**该功能默认关闭且未完成**） | `checkMetaEcc/checkDataEcc`（`Helpers.scala:48-106`）；`io.error`（L1CacheErrorInfo，source=tag/data，opType=fetch）；`s2_flush := io.flush` | 475-584 |

`toIfu.req.valid = s1_valid && s1_fetchFinish && !s1_flush`；`corrupt: Vec[2][2]` 比请求晚一拍发出（时序修复，`Bundles.scala:276-280`）。

### 6.2 2-fetch 的降级与反馈

| 降级条件 | 判定处 | 行号 |
| --- | --- | --- |
| data SRAM 读冲突（同 bank 同 way 不同 set） | s0 `s0_dataSramReadConflict` | `:134-152` |
| 任一行 MMIO | s0 `s0_hasMmio` | `:154-157` |
| WayLookup 第二项无效 / 含 ITLB 异常 | s0 | `:154-159` |

反馈：`io.toWayLookup.realTwoFetchValid`（出队 1/2 项）、`io.toFtq.realTwoFetchValid`（FTQ `fetchPtr` 推进）；失败原因编码 `perf_twoFetchFailReason{NoMeta, DataConflict, HasMmio, HasItlbException}`（`Bundles.scala:471-479`）。

### 6.3 miss 请求与去重

- 请求体仅 `{blkPAddr = Cat(pTag, vAddr[pgUntagBits-1:6]), vSetIdx}`（`:422-424`）；`s1_hasSend` 防同块重发；MissUnit 侧再按 `(vSetIdx, blkPAddr)` 查 MSHR 去重，且 prefetch 请求与在飞 fetch 同块也算命中（§7.2）。
- MMIO 块不发 miss（`s1_shouldFetch` 排除），数据走 IFU 的 InstrUncache 通路（§9.3、BPU 规格 §12.4）。

### 6.4 toIfu 响应字段（`icache/Bundles.scala:241-280`）

`MainPipeToIfuReq`：

| 字段 | 含义 |
| --- | --- |
| `firstRange/totalRange: UInt(32)` | 指令有效范围（IFU 边界划分输入，BPU 规格 §12.1） |
| `maybeRvcMap` | 对齐到取指坐标的「可能 RVC 半字」位图 |
| `info: Vec[2]`（FetchBlockInfo） | 每块 `{valid, startVAddr, ftqIdx, takenCfiOffset(valid+bits), size=takenCfiOffset+1, data: 512b, perf_isCrossLine, icacheMeta}` |
| `info(i).icacheMeta` | `{exception: ExceptionType, pmpMmio, hasSatpFlush, isBackendException, isForVSnonLeafPTE, itlbPbmt, pAddr, gpAddr}`；`isUncache = pmpMmio ∨ Pbmt.isUncache(itlbPbmt)` |
| `corrupt: Vec[2][2]` | 晚 1 拍的 ECC 检错标志（无握手） |

### 6.5 冲刷语义

- `io.flush`（redirectFlush）作用于 s0/s1/s2 全部。
- flushFromBpu：s0 看 stage2+stage3，s1 只看 stage3，s2 不看（s2 有效期由 IFU 控制，`:480-482`）。
- s1_flush 清 `s1_valid` 与 `s1_hasSend` 等。

---

## 7. MissUnit 与 MSHR

> **概览**：缺失通路要防三件事：重复请求、冲刷时刻的半成品回填、fetch 与 prefetch 互相饿死。①14 个 MSHR 分两组：4 个 fetch MSHR **永不因 redirect 冲刷**（fetch 是正式取指，冲了也没人再发；写回由 `writeSramValid` 拦），10 个 prefetch MSHR 冲刷时整组作废；②每拍 fetch/prefetch 请求同时对全部 MSHR 做相联查找，命中即拒绝入队（去重），prefetch 还把「与在飞 fetch 同块」算命中；③TileLink Get 一次 64B、2 beat，D 通道永不反压，回填时 meta 写占 1 个 interleaved bank、data 写占全部 8 个 bank；④回填结果以一条无握手广播（带 512b 数据与 waymask）同时发给 MainPipe（旁路给 IFU）、PrefetchPipe（修正 waymask）、WayLookup（就地更新）。**一句话总结：MissUnit = 「两组 MSHR + 去重 + 一次广播三方共享」。**

### 7.1 结构（`ICacheMissUnit.scala:59-119`）

```
fetchReq(1口) ──fetchDemux(DeMultiplexer, 低 index 优先)──▶ MSHR 0..3（fetch，flush 恒 false）
prefetchReq(1口) ──prefetchDemux──▶ MSHR 4..13（prefetch，接 io.flush）
                                        │ priorityFIFO(10 项 FIFOReg，记录 MSHR 序号)
                                        ▼
        acquireArb(Arbiter，5 输入 = 4 fetch MSHR + prefetchArb 汇总) ──▶ bus.a（TileLink Get）
bus.d ──▶ readBeatCnt/respDataReg ──▶ resp 广播 + meta/data 写
```

### 7.2 MSHR 字段（每表项，`ICacheMshr.scala:56-72`）

| 字段 | 宽度 | 复位 | 写者 | 读者 |
| --- | --- | --- | --- | --- |
| `valid` | 1 | false | req.fire 置位；io.invalid 清；fencei/flush 且 ¬issue 时清 | lookup、req.ready、acquire |
| `flush` / `fencei` | 1/1 | false | io.flush/io.fencei 置位；req.fire 清 | 屏蔽 hit/acquire/回填 |
| `issue` | 1 | false | acquire.fire 置位；req.fire 清 | 防重发、wfiSafe |
| `blkPAddr` | 42（PAddrBits−6） | 0 | req.fire | Get 地址 |
| `vSetIdx` | 8 | 0 | req.fire | aliasTag、info |
| `way` | 2 | 0 | acquire.fire 锁存 victim | info（→waymask） |
| `aliasTag` | ≤2 | — | 组合 `vSetIdx 高 2 位` | acquire user[AliasKey] |
| `perf_latency` | 16 | 0 | acquire.fire 清零；valid∧issue 递增 | 性能 |

**去重**：`lookup = valid && !fencei && !flush && (vSetIdx, blkPAddr) 相等`；fetch/prefetch 两路请求每拍同时查找全部 MSHR；`prefetchHitFetchReq` = 同拍 prefetch 请求与 fetch 请求同块同组也计命中；命中时入队口 ready 拉高但拒绝分配（`ICacheMissUnit.scala:84-91, 127-132`）。

**prefetch 发射顺序**：`priorityFIFO`（10 项 FIFOReg，flush 双指针清零）记录 demux 选中的 MSHR 编号，出队作为 `prefetchArb` 的选择（`ICacheMissUnit.scala:145-158`）。

### 7.3 TileLink 请求与 grant

- Acquire：`Opcode=Get`、`lgSize=log2(64)=6`、`fromSource=MSHR 编号`；user 字段 `ReqSourceKey=MemReqSource.CPUInst`、`MemBackTypeMM=true`（回填走主存）、`AliasKey=aliasTag`（`ICacheMshr.scala:109-117`）。
- Grant：`memGrant.ready := true` 永远接受；2 beat 逐拍存 `respDataReg(2×256b)`；任一 beat 的 `corrupt/denied` 置 `corruptReg/deniedReg`，`lastFireNext` 无条件清零（不依赖 mshrValid，防 flush/fencei 后悬挂，`ICacheMissUnit.scala:166-199`）。
- source 回收：`allMshr(i).io.invalid := lastFireNext && (idNext === i)`，`idNext = RegNext(grant.source)`（`:182-206`）。
- victim：acquire.fire 当拍向 Replacer 发 victim 请求（组合返回），way 锁入 MSHR（`ICacheMissUnit.scala:220-222`）。

### 7.4 回填与响应广播

- `writeSramValid = respValid && !corruptReg && !io.flush && !io.fencei`——**被冲刷/损坏的 grant 不写 SRAM，但 resp 仍发出**（修时序设计，下游按各自 valid 丢弃，`:227-233`）。
- meta 写：`MetaWriteBundle.generate(phyTag, maybeRvcMap, vSetIdx, waymask=UIntToOH(way), poison=false)`（内部编 parity），占用 1 个 interleaved bank 写口（bank = `vSetIdx[0]`）。
- data 写：512b 按 8 bank 切分逐 bank 编码，**同拍占用全部 8 bank 写口，单 way**。
- `io.resp: Valid[MissRespBundle] = {blkPAddr, vSetIdx, waymask, data: 512b, maybeRvcMap, corrupt, denied}` 无握手广播三方（§3.3）；`maybeRvcMap = data 每 2B 切片中 `data(1:0)≠3` 的槽位（`:225-226`）。

### 7.5 flush / fencei / wfi

| 条件 | 效果 |
| --- | --- |
| `io.flush`（redirectFlush） | prefetch MSHR 未发射的直接 invalid、已发射的置 flush 标志（info.valid=false，不写 SRAM、resp 被 mshrValid 屏蔽）；fetch MSHR 不冲；priorityFIFO 清空 |
| `io.fencei` | 全部 MSHR 置 fencei；停发 acquire；禁止 SRAM 写（resp 仍发） |
| `io.wfi.wfiReq` | 禁止发出 acquire；`wfiSafe = 所有 MSHR ¬(valid ∧ issue)`（`ICacheMshr.scala:108,144`） |

---

## 8. 阵列、替换与 ECC 控制

> **概览**：阵列层要回答「谁在什么时候能动哪块 SRAM」。①meta：读口常态归 PrefetchPipe（读优先级最低，让位写/flush），写口归 MissUnit 回填，fence.i 走 flushAll 清 valid 寄存器阵列；②data：读口归 MainPipe、写口归 MissUnit，读写互斥（读让写）；③替换器 setplru，touch 只来自 MainPipe 命中路径，victim 在 acquire 发射当拍组合返回；④ECC 全部是 parity：meta 在命中时校验、data 在 MainPipe s2 校验，检出即上报 BEU（硬件不自动纠正正文，`EnableCorruptRefetch` 未完成）；⑤CtrlUnit 是 CSR 挂载的注入器：把坏 parity 写进指定物理地址的 meta/data，供软件测试检错路径。**一句话总结：单口 SRAM 的使用权被静态划分干净——读归读它的流水、写归 MissUnit、测试归 CtrlUnit，冲突只发生在 data 的读写之间（读让写）。**

### 8.1 MetaArray（`ICacheMetaArray.scala`、`ICacheMetaInterleavedBank.scala`）

| 项 | 值/规则 | 行号 |
| --- | --- | --- |
| bank 选择 | `getInterleavedBankIdx(vSetIdx) = vSetIdx[0]`，`getInterleavedSetIdx = vSetIdx[7:1]`（每 bank 128 组） | Helpers.scala:192-196 |
| 读 | 顶层 1 口（携带 2 个 set，isDoubleLine 时两 set 必须落不同 bank，assert）；req.fire 锁存，**次拍返回**；按 bankIdx 旋转/还原顺序（VecRotate） | MetaArray:41-70；InterleavedBank:87-92 |
| 写 | 1 口（MissUnit 回填），SRAM 写 + `validArray |= waymask` | MetaArray:77-90；InterleavedBank:104-106 |
| 单 set flush | `validArray &= ~waymask`（EnableCorruptRefetch 用，当前不可用） | InterleavedBank:110-112 |
| flushAll | fence.i：两 bank validArray 全零 | :115-117 |
| 读优先级 | `read.ready = !write.valid && !flush.valid && !flushAll && sram.ready`（最低） | :80 |

### 8.2 DataArray（`ICacheDataArray.scala`、`ICacheDataBank.scala`）

- 读口 1 个，携带 2 个 fetch 请求 × 2 行（`MaxFetchLineNum=4` 候选）；每 bank 用 `lineSelOH` 从中选 1 行，每 way 再 `PriorityMux` 消冲突（同 way 两请求组号不同则 assert）；`bankSel` 的生成规则（line0 取 `[low,end]`、line1 取 `[start,high]`）在 `Helpers.scala:127-162`。
- 写口 1 个，广播全部 8 bank（单 way）。
- bank 内每 way 独立地址：`read.req.bits.setIdx: Vec[nWays]`，逐 way 门控 SRAM valid（省功耗）。
- 读写互斥：`bank.io.read.req.ready := !io.write.req.valid && ways.ready`（读让写，`ICacheDataBank.scala:73`）。

### 8.3 Replacer（`ICacheReplacer.scala`）

- 2 实例（每 PortNumber 一个），各管 128 组；每实例 2 个 touch 口 + 1 个 victim 口。
- touch：仅 MainPipe 命中路径发起（`s1_sramValid && s1_sramHits`，way=`OHToUInt(waymask)`）；请求先按 replacerId 旋转再转置到各实例。
- victim：MissUnit 在 acquire.fire 当拍查询，**当拍组合返回**；victim 自身作为 touch 被寄存一拍后 access（`:44-47`）。
- 算法 `setplru`：具体状态位实现位于外部 `utility` 模块（本仓库 `utility/` 为空），接口为 `access(sets, ways)` 与 `way(set)`。

### 8.4 ECC 检查与上报

- 编码：parity（meta 1 位、data 每 64b 1 位）；`MetaWriteBundle/DataWriteBundle.generate` 内编码（`icache/Bundles.scala:119-150`）。
- meta 校验规则（`Helpers.scala:35-45`）：恰好 1 way 命中且 `encode(meta) ≠ code` → corrupt；**命中 way 数 >1 直接判 corrupt**；检查点在 MainPipe s2（用 WayLookup 存的 metaCodes 与回读 meta 比对）。
- data 校验（`Helpers.scala:48-106`）：「bank 损坏 && 该 bank 被本 port 选中 && 数据来自 SRAM（非 MSHR 旁路）&& 命中」；检查点 MainPipe s2。
- 上报：MainPipe s2 → `io.error`（L1CacheErrorInfo{paddr, source=meta/data, opType=fetch}）→ Frontend → BEU（`Frontend.scala:267-268`）；同时 `toIfu.corrupt` 晚一拍发给 IFU。
- **不纠错**：检出后正文不修；`EnableCorruptRefetch`（自动重取）处于「being rewritten, not working now」状态（`ICacheMainPipe.scala:567-570`、参数默认 false）。
- 门控：CtrlUnit 的 `eccEnable`（复位 1）。

### 8.5 ICacheCtrlUnit（ECC 错误注入，`ICacheCtrlUnit.scala`）

- 挂载：`TLRegisterNode(AddressSet(0x38022080, 0x7f), beatBytes=8)`，经 `icachectrl_node`（TLBuffer）← `mmio_xbar`（`L2Top.scala:157-176`，TLFilter 把该地址从发往 L3 的 mmio_port 滤除、本地应答）。
- 寄存器（`:295-298`；LSB→MSB）：

| 偏移 | 名称 | 字段 | 复位值 | 语义 |
| --- | --- | --- | --- | --- |
| 0x0 | ecc_control | `iError[2:0]` | 0（NotEnabled） | 只读：0 未使能 / 1 目标非法 / 2 地址不在 ICache |
| | | `iStatus[5:3]` | 0（Idle） | 只读：0 Idle / 1 Working / 2 Injected / 7 Error；读到 Injected/Error 自动清回 |
| | | `iTarget[7:6]` | 0 | 0=MetaArray，2=DataArray |
| | | `inject` | 0 | 写 1 请求注入（读恒 0）；仅 Idle 态被接受 |
| | | `enable` | 1 | ECC 校验使能 |
| 0x8 | ecc_iaddr | `pAddr[47:0]` | 0 | 注入位置物理地址 |

- 注入 FSM（5 态，`:154-228`）：Idle →（iStatus=Working）ReadMetaReq（占 meta 读口）→ ReadMetaResp（`getWaymask(iPTag)`；未命中 → Error/NotFound）→ WriteMeta/WriteData（`poison=true` 写坏 ECC 码）→ Injected。注入期间 `ICacheImp` 把阵列写口与 meta 读口让给 CtrlUnit 并压低 MissUnit/PrefetchPipe 对应 ready（`ICacheImp.scala:113-148`）。
- 生效路径：注入只写坏 ECC 码，MainPipe s2 检出后走 §8.4 上报链。

### 8.6 启动同步

ICache 的 meta/data SRAM 用 `shouldReset=true` 内部复位；**ICache 与 BPU 之间没有 reset-done 握手**——BPU 规格 §4.1 的 `s0_fire := s1_ready && sramResetDone` 中的 `sramResetDone` 只汇总 BPU 自家预测器的 SRAM 复位，不涵盖 ICache。

---

## 9. ITLB 与 InstrUncache

> **概览**：取指有两类「非常规路径」。①**地址翻译**：整个 ICache 只有 PrefetchPipe 一个 ITLB 请求口（V3 保证单次取指不跨页），ITLB 是 48 项全相联寄存器堆（1 拍读），miss 后经两级中继器发往 L2TLB 遍历，期间靠「replay 重放」而不是阻塞；翻译结果（pTag/PBMT/异常）随预取结论进 WayLookup。②**MMIO/NC 取指**：PMP 判 MMIO 或 PBMT 判 uncache 的块不走 data 阵列，由 IFU 的 uncache 单元逐条向 InstrUncache 要——它是 TileLink Get 客户端，1 个 entry、单 beat 8B，跨 8B 边界自动重发一次、跨 4KB 页则回报 IFU 重定向重查。**PMP/PMA 的最终判定不在 ITLB 内**，而是 Frontend 的 2 个 PMPChecker（PrefetchPipe/MainPipe 各一）。**一句话总结：翻译在 PrefetchPipe 前置完成，MMIO 逐条旁路，两路的异常最终都汇进同一个 `ExceptionType` 编码随块下发。**

### 9.1 ITLB（接口级；实例化 `Frontend.scala:194-212`）

- **配置**：`TLB(coreParams.itlbPortNum=1, nRespDups=1, Block=Seq(false), itlbParams)`——单口、**非阻塞**（non-block）、响应单副本；`io.redirect := DontCare`（靠 flushPipe，`Frontend.scala:197`）。
- **表项组织**（DefaultConfig 未覆写，`xiangshan/Parameters.scala:218-223`、`MMUConst.scala:27-42`）：`NSets=1, NWays=48, Associative="fa"`（注释 must be fa），**整个 ITLB 是 1 组 × 48 路全相联寄存器堆，无 SRAM**（`TLBStorage.scala:100-130`）：`validArray` 复位 0，`entries: Vec[48, TlbSectorEntry(normalPage, superPage)]`；替换 plru；1 拍读延迟（`resp.valid := RegNext(req.valid)`）。
- **表项**（`TlbSectorEntry`，`MMUBundle.scala:181-206`）：`tag(sectorvpn)`、`asid 16b`、`vmid 14b`、`level 2b`（4KB/2MB/1GB/512GB）、`ppn(sector)`、`n 1b`（NAPOT，仅 64KB）、`pbmt/g_pbmt 各 2b`、`perm/g_perm/mptperm`（pf/af/v/d/a/g/u/x/w/r）、`valididx 8b + pteidx 8b + ppn_low 8×3b`（sector 化：一条表项覆盖 8 个连续 4K 页，`tlbcontiguous=8`）、`s2xlate 2b`（no/only1/only2/all 两阶段翻译类型）。命中 = `asid_hit（或全局页 g）∧ valididx ∧ vmid_hit ∧ tag 按 level 匹配`。
- **请求**（PrefetchPipe s0 发出，`ICachePrefetchPipe.scala:163-176`）：`size=3`（8B）、`cmd=exec`、`vaddr=第一行 startVAddr`（单次取指不跨页，1 口足够）、`fullva=signExt(vaddr)`、`checkfullva=true`、`req_kill := false`；其余字段 DontCare。
- **响应字段**（`TlbResp`，`MMUBundle.scala:646-665`）：`paddr/gpaddr(XLEN)/fullva/pbmt(2b)/miss/fastMiss/isForVSnonLeafPTE/ptwBack/excp/debug`；`excp.{pf,gpf,af}.instr` 三位即取指异常（`ExceptionType.fromTlbResp`，`frontend/Bundles.scala:248-259`）。异常优先级：af > gpf > pf；`checkfullva` 的 64 位 canonical 检查（pf48/pf39/gpf48/gpf39）次拍覆盖写入并强制 `miss=0`（`TLB.scala:210-248, 517-523`）。
- **miss 通路**（非阻塞重放式，`TLB.scala:556-601`）：

```
ITLB miss ──▶ io.ptw.req ──▶ PTWFilter(itlbRepeater1, 深度=ifilterSize=8；同 vpn 合并)
          ──▶ PTWRepeaterNB(itlbRepeater2) ──▶ Frontend.io.ptw
          ──▶ MemBlock 内 PTWRepeaterNB(itlbRepeater3) ──▶ L2TLB
L2TLB：missQueue(40 项) → PtwCache(多级 PTE 缓存) → PTW / HPTW(G 阶段) / LLPTW(末级并行, 6 项)
响应：L2TLB → itlb.io.ptw.resp（ready 恒 1）→ 写回表项 + ptw_resp_bypass 旁路下一个在飞请求
```

  ITLB 侧 miss 当拍三选一（`TLB.scala:580-595`）：①PTW 响应恰在本拍/上拍返回 → `tlbreplay`（请求方重放即可命中）；②ITLB 正在为 gpf 收集 GPA（`need_gpa` 态）→ replay；③否则发 PTW 请求。**全程无超时机制**（`timeOutThreshold=100000` 为死常量）。
- **flush / CSR**（`TLB.scala:69-70`、`Bundle.scala:514-564`）：`flush_mmu = sfence.valid ∨ satp/vsatp/hgatp.changed ∨ priv.virt_changed`（触发全表刷）；`flushPipe`（= PrefetchPipe s1_flush）只清响应流水；`tlbCsr/sfence` 输入经 `DelayN` 1/2 拍（`Frontend.scala:142-144`）。`hfence.vvma` 的地址匹配被禁用（等价按 vmid 刷全部两阶段项，`TLBStorage.scala:232-281`）。
- **ITLB 的悬空输出**：`io.pmp`、`io.tlbreplay`、`io.refill_to_mem` 未连接——**ITLB 自身不做 PMP 判定**（`TLB.scala:423-428` 的 pmp_check 结果被丢弃）。

### 9.2 PMP/PMA 检查

- Frontend 内 `PMP` + `ipmpPortNum=2` 个 `PMPChecker(sameCycle=true)`（`Frontend.scala:157-191`）：口 0 接 MainPipe（s1 查，即使 ITLB 有异常也发，时序考虑 `ICacheMainPipe.scala:380-387`）、口 1 接 PrefetchPipe（s1 查，`ICachePrefetchPipe.scala:350-356`）。请求 `size=3, cmd=exec`，地址 = WayLookup `pTag` 拼回的 paddr。
- 响应 `PMPRespBundle{ld, st, instr, mmio, atomic}`：`instr=1` → `ExceptionType.Af`（`fromPmpResp`）；`mmio=1` → `pmpMmio`（进 `isMmio`，触发 uncache 取指）。
- 异常合并优先级：**ITLB（含 backend 异常） > PMP**（`ExceptionType.||` 左优先，`frontend/Bundles.scala:173-175`）——ITLB 异常时 paddr 无效，PMP 结果不可信。
- PTW 走表地址的 PMP 在 L2TLB 内部自检（`L2TLB.scala:99-117`），与本节无关。

### 9.3 InstrUncache（`frontend/instruncache/*.scala`）

- **定位**：IFU s2 判 `isUncache`（PMP mmio ∨ PBMT uncache，BPU 规格 §12.4）后逐条取指的总线主设备；TileLink Get 客户端，`sourceId = IdRange(0, nMmioEntry=1)`，requestFields 带 `MemBackTypeMMField + MemPageTypeNCField`（`InstrUncache.scala:27-40`）。
- **容量**：**1 个 entry**（`nMmioEntry=1`，注释：MMIO 区不能推测取指，多 entry 无用，`Parameters.scala:24-25`）；请求仲裁退化为直连。
- **请求/响应字段**（`instruncache/Bundles.scala:22-34`）：请求 `{addr: PAddrBits, memBackTypeMM（主存上的 NC/MM 页提示）, memPageTypeNC（pbmt.nc）}`；响应 `{data: 32（一条指令）, corrupt, denied, needResend}`。
- **FSM（4 态，`InstrUncacheEntry.scala:47-53, 109-166`）**：

| 状态 | 动作 | 迁移 |
| --- | --- | --- |
| Invalid | `req.ready := 1` | req.fire → RefillReq（锁存 reqReg） |
| RefillReq | 发 TileLink **Get，lgSize=3（8B）**，地址 8B 对齐补 0（受 `!wfi` 门控） | acquire.fire → RefillResp |
| RefillResp | 收 grant（**单 beat**，assert refillDone）；按 `addr[2:1]` 从 8B beat 中切出 4B 指令窗口；判 `needResend`；写 respDataReg（2×16b） | needResend → 回 RefillReq（resend，取下一个 8B）；否则 → SendResp |
| SendResp | `resp.valid`（`needFlush` 时屏蔽——当前不可达，见下） | resp.fire ∨ needFlush → Invalid |

- **needResend 两层语义**（`:139-158`）：
  1. **跨 8B 总线边界自动重发**：`addr[2:1]=11` 时 4B 指令横跨两个 8B beat——条件 `crossBusBoundary && !crossPageBoundary && !corrupt && 非RVC && !resending` 时回 RefillReq 重发一次（resend 锁存防二连发），第二次只拼低 2B。
  2. **跨 4KB 页边界回报 IFU**：`resp.bits.needResend := crossPageBoundary && !corrupt && !isRVC`——物理页不保证连续，不能自动重发；IFU 收到后发 `uncacheFlushWb`（FTQ redirect，`canTrain=false`）让新块重过 ITLB/PMP（BPU 规格 §12.4）。
- **flush 语义**：`instrUncache.io.flush := false.B`（`Frontend.scala:265`）——**在途 MMIO 请求从不作废**，必然走完总线；entry 内的 `needFlush` 逻辑因此不可达（死逻辑）。正确性由 IFU 侧保证：`IfuUncacheUnit.io.flush := s2_flush` 触发重置丢弃等待，且 `fromUncache.ready := true` 永远吸收迟到响应（`Ifu.scala:481`、`IfuUncacheUnit.scala:133`）。
- **wfi**：wfiReq 期间不发新 Get；`wfiSafe = state ≠ RefillResp`（`:79-93`）。
- **总线异常**：`corrupt/denied` → `ExceptionType.fromTileLink`（denied→Af，corrupt∧¬denied→Hwe）随响应回 IFU，与 icacheMeta 异常、RVC 非法合并进 `FetchToIBuffer.exceptionType`（`Ifu.scala:691`）。

### 9.4 取指异常注入路径汇总

| 来源 | 编码时机 | 流向 |
| --- | --- | --- |
| ITLB（pf/gpf/af） | PrefetchPipe s1 `ExceptionType.fromTlbResp` | WayLookup `exceptionEntry` → MainPipe `icacheMeta.exception` → IFU `exceptionType`（`exceptionMask` 标到首条指令，跨页半 RVI 用 `exceptionCrossPage` 归属）→ `FetchToIBuffer` → IBuffer → CtrlFlow（BPU 规格 §12.1） |
| backend 预检（redirect 携带 ipf/igpf/iaf） | FTQ `backendException/backendFlagPtr`（领先 fetchPtr 3 块才清除，BPU 规格 §3.4） | 并入 PrefetchPipe s1 `s1_itlbException`（优先级最高——64 位 canonical 检查后端才有信息） |
| PMP/PMA | MainPipe/PrefetchPipe s1 `fromPmpResp` | 同上（Af + pmpMmio） |
| TileLink corrupt/denied | MissUnit grant → MainPipe s1 `fromTileLink` | MainPipe s1 `s1_tlException` → `icacheMeta.exception`；corrupt 同时经 s2 上报 BEU |
| uncache 总线 | InstrUncache grant → IfuUncacheUnit `fromTileLink` | IFU s2 合并进 `exceptionType` |
| ECC/parity | MainPipe s2 `fromEcc`（Hwe） | `toIfu.corrupt` + BEU；`EnableCorruptRefetch` 未完成，不重取 |
| RVC 非法 | IFU `RvcExpander`（Ill） | BPU 规格 §12.1 |

gpf 时 IFU 额外把 `gpAddr/isForVSnonLeafPTE` 写后端 `gpAddrMem`（`Ifu.scala:631-640`），供异常写入 mtval2/htinst。

---

## 10. IBuffer：指令缓冲队列

> **概览**：IBuffer 是取指与译码之间的「蓄水池」：取指宽（36）与译码宽（8）差异、IFU 突发交付、后端偶发卡顿都由它吸收。①48 项裸寄存器堆，按「4 个写 bank（配合 IFU 预对齐）/ 8 个读 bank（每拍每 bank 至多读 1 条）」组织；②出队是两级：ibuf → `deqEntries`（banked FIFO 读）→ `outputEntries`（8 项输出寄存器）→ `io.out`，vtype 字段只在第二级展开以改善时序；③空且后端可收时走**旁路**（bypass）：入队数据直接穿越到 outputEntries，连写入都省掉，但只要队里有 vset 指令或 vtype 恢复中就禁用旁路；④异常整批只存第一条（`firstException` + 位置指针），出队到对应槽位时注入；⑤入队判决是「提前看下拍」：用 IFU 报告的 `prevInstrCount` 与本拍入队后的空位比较决定 `allowEnq`。**一句话总结：IBuffer = 「banked 寄存器队列 + 一条 bypass 快路 + 一个 vtype 推测器 + 一个异常暂存器」。**

### 10.1 组织参数（`frontend/ibuffer/Parameters.scala`）

| 参数 | 值 | 行号 | 说明 |
| --- | --- | --- | --- |
| `Size` | 48 | :23 | 队列容量（裸寄存器 `ibuf: Vec[48, IBufEntry]`，`IBuffer.scala:89`） |
| `NumWriteBank` | 4 | :24 | 写 bank 数（IFU 预对齐用） |
| `NumReadBank` | 8 | :25 | 读 bank 数（≥ DecodeWidth） |
| `ReadBankSize` / `WriteBankSize` | 6 / 12 | :38-39 | 每 bank 容量 |
| `EnqueueWidth` | 36 | :44（=FrontendParameters） | 入队宽 |
| `MaxBypassNum` | 12（=DecodeWidth+NumWriteBank） | :41 | 旁路计数只统计前 12 槽（高位 enqEnable 数据路径长，砍 PopCount 宽度） |
| `EnqPtrDupNum` | 3 | :45 | enqPtr 复制品数（时序） |

入队坐标 = `bankID + inBankOffset × NumReadBank`（读视图 `bankedIBufView`，`IBuffer.scala:90-92`）；写视图按 `bankID + idx × NumWriteBank` 交错（`:183-188`）。

### 10.2 指针组（`IBuffer.scala:109-124`）

| 指针 | 数量 | 语义 |
| --- | --- | --- |
| `enqPtrVec / enqPtrDup(×3)` | 36 / 3 | 写指针；`enqPtrDup(1)` 推进基准、`enqPtrDup(2)` 低 2 位用于 bypass 槽位选择 |
| `ifuAlignedEnqPtrVec` | 36 | **IFU 预对齐契约**：每拍 `write.fire` 后预存下一拍的 36 个对齐写指针（`baseAlignedPtr = (enqPtrDup(1)+numTryEnq) & ~3` 起步），IFU 侧用它确定每条指令的目标位置（`prevIBufEnqPtr` 断言核对，`:133-136`） |
| `deqPtrVec` | 8 | 读指针（窗口式，`deqPtrVec(i)+numDeq` 推进） |
| `deqBankPtrVec` | 8 | 每条出队指令落在哪个读 bank（mod 8） |
| `deqInBankPtr` | 8（每读 bank 1 个） | bank 内偏移；bank n 持有第 `(n − deqBankPtr mod 8)` 条出队指令，该序号 < numDeq 时 +1（`:447-457`） |

### 10.3 入队（`IBuffer.scala:150-218, 376-416`）

- `io.in` = `FetchToIBuffer`（IFU 出口，字段见 BPU 规格 §12.1 与 §10.7 表）。
- `numTryEnq = numFromFetch = PopCount(enqEnable)`；`numEnq = Mux(in.fire, numTryEnq, 0)`。
- **满判决**：`allowEnq := io.in.bits.prevInstrCount < nextNumInvalid`（寄存器）——`prevInstrCount` 是 IFU 在上一拍（其 s3）报出的本批指令数；`nextNumInvalid = Size − (numValid + numEnq − numDeq)`。`io.in.ready := allowEnq`；`io.full := !allowEnq`。
- 写使能：每槽 `validOH` = 该槽的 `valid && enqEnable && ifuAlignedEnqPtrVec 命中`；`wen = validOH.orR && in.fire && !flush && !(useBypass 命中)`（旁路时对应槽不写）。

### 10.4 出队两级与旁路（`IBuffer.scala:97-331, 432-457`）

**`numOut` 决策**（`:219-227`）：

```
resumingVType                  → 0（vtype 恢复中冻结输出）
decodeCanAccept                → min(numValid, 8)；若 useBypass 则取 numBypass（≤8）
outputEntries 不满             → 用 deq 补足 outputEntries 空位
否则                           → 0
```

**两级输出**：`deqEntries`（banked 读，valid 仅前 numDeq 条且非 bypass）→ `outputEntries`（8 项 `IBufOutEntry` 寄存器；decodeCanAccept 时整体前移、否则只补空位）→ `io.out(i).valid/bits = outputEntries(i)`（bits 经 `toCtrlFlow`）。`io.empty := enqPtr===deqPtr && !io.out.head.valid`；out 无气泡（XSError 保证）。

**旁路（bypass）**：条件 `useBypass = enqPtr===deqPtr && decodeCanAccept && !resumingVType && !enqHasVSet`（`:154`）。`enqHasVSet` = 入队指令中含 VSET{I}VL{I}（`:143-148`）——vtype 传播路径不走旁路。旁路时 `numBypass = min(PopCount(enqEnable[0..11]), 8)`，槽位选择用 `enqPtrDup(2)` 低 2 位对 4 个写 bank 做 one-hot 平移（注释：IFU 保证有效指令在前导气泡后连续排列，`deqEntries` 读窗口无效），异常标志同样平移。旁路指令不写入 ibuf（对应 `wen` 被屏蔽）。

**VTypeGen 的连接**（`:334-371`）：`vtypeGen.in.canUpdateVType = !resumingVType && (decodeCanAccept || outputEntriesIsNotFull)`；指令流取自 `outputEntriesFromDeqNext`（**不含旁路**，vtype 时序路径隔离）；输出 vtype/specvtype 覆盖写进 `outputEntriesNext(i).bits`（旧条目保持原值）。

### 10.5 VTypeGen：vtype 推测链（`backend/decode/VTypeGen.scala`）

> VTypeGen 物理上位于 IBuffer 内部（`IBuffer.scala:70`），维护两条寄存器：`vtypeSpec`（推测态）与 `vtypeArch`（架构态，复位 `VType.init()`）。

- **推测链**：每拍 8 个 `VSetFuncUnit`（VLEN/ELEN/XLEN 参数化）并行解码 vset{i}vl{i}（`isVsetiVec`），`oldVType` 一律取 `vtypeSpec`（并行喂，断链保时序）；输出按槽位级联 Mux 链成 `out.vtype(i)`（非 vset 槽位继承前槽），`vtypeSpec := out.vtype(7)`（`canUpdateVType` 时）。
- **keepVl 修正**：`rd==0 && rs1==0` 的 vsetvl{i} 不改 vl 但可能改 vlmax——用「候选 vlmax vs 前序 vlmax」的并行比较链（`cumVlmax/prevVlmax`）检测 vlmax 变化，变化则置 `vill`（`:72-112`；VSetFuncUnit 因 `oldVType.valid=0` 自己算不出该情形）。
- **specvtype**：`vtypeSpec +: out.vtype` 截取——每条指令携带「它之前最近的 vtype」，供快照/恢复（`:65-67`）。
- **恢复源（优先级从高到低，`:139-148`）**：①`commitVType.hasVsetvl`（vsetvl 提交，同时清流水，用 CSR 侧 `vsetvlVType`）②`walkVType.valid`（走线逐条恢复）③`walkToArchVType`（恢复到架构态 `vtypeArch`）④`canUpdateVType`（正常推测推进）。`vtypeArch` 只被 `commitVType` 更新（`:126-130`）。
- 恢复信号全部来自 ROB（`io.frontend.toIBuf` ← `rob.io.toDecode`，`CtrlBlock.scala:483-487`）；`resumingVType = rob.io.toDecode.isResumeVType` 冻结 IBuffer 输出与 vtype 传播。

### 10.6 异常单表项（`IBuffer.scala:190-199, 463-499`）

- 整批（36 槽）只暂存**第一条**异常：`nextFirstHasException = 当前批异常 && (exceptionMask & enqEnable).orR && (非旁路或旁路无异常)`；寄存 `firstException` + `firstExceptionIdx = ifuAlignedEnqPtrVec(enqExceptionIndex)`。
- 出队匹配：`deqExceptionMatchOH(i) = deqPtrVec(i) === firstExceptionIdx`；命中的槽位在 `toIBufOutEntry(firstException.bits)` 中注入异常字段；出队完成即清 `firstException.valid`（出队优先于新异常登记）。
- 旁路与异常互斥（XSError：`deqHasException && decodeCanAccept && useBypass` 非法）；异常不可多重命中。

### 10.7 表项字段与 CtrlFlow 映射

`IBufEntry`（`ibuffer/Bundles.scala:50-75`）→ `IBufOutEntry`（`:119-136`）→ `CtrlFlow`（`toCtrlFlow`，`:138-167`）：

| 字段 | 宽度 | 来源（IFU） | CtrlFlow 映射 |
| --- | --- | --- | --- |
| `inst` | 32 | `instrs(i)` | `cf.instr` |
| `pc` | PrunedAddr | `pc(i)` | `cf.pc`（`.toUInt`） |
| `foldpc` | MemPredPCWidth | `foldpc(i)`（MemPred 折叠哈希） | `cf.foldpc` |
| `isRvc` | 1 | `isRvc(i)` | `cf.isRvc` |
| `predTaken` | 1 | `instrEndOffset(i).predTaken` | `cf.predTaken` |
| `ftqPtr` | FtqPtr | `ftqPtr(i)`（跨块指令归属第二块） | `cf.ftqPtr` |
| `instrEndOffset` | 5 | `instrEndOffset(i).offset` | `cf.ftqOffset`（后端解析分支据此算 ftqOffset） |
| `triggered` | TriggerAction | `triggered(i)` | `cf.trigger` |
| `isLastInFtqEntry` | 1 | `isLastInFtqEntry(i)` | `cf.isLastInFtqEntry` |
| `exceptionType` | 3（None/Pf/Gpf/Af/Ill/Hwe） | 整块唯一（exceptionMask 定位） | `exceptionVec{instrPageFault, instrGuestPageFault, instrAccessFault, illegalInstr, hardwareError}` |
| `exceptionCrossPage` | 1 | 跨页半 RVI | `cf.crossPageIPFFix` |
| `isBackendException` | 1 | 后端带故障 redirect 标记 | `cf.backendException`（→ DecodeInUop `isFetchMalAddr`） |
| `hasSatpFlush` | 1 | satp 写刷新 | `cf.satpFlushFirstFetchFault = hasSatpFlush && hasException` |
| `vtype / specvtype` | VType×2 | VTypeGen（§10.5） | `cf.vtype / cf.specvtype` |
| `debug_seqNum` | — | IFU | 调试 |

### 10.8 与后端的握手

| 信号 | 方向 | 语义 |
| --- | --- | --- |
| `decodeCanAccept` | CtrlBlock → IBuffer | `!decodeBufValid(0) || !decodeFromFrontend(0).valid`（§11.1）——IBuffer 以此决定 `numOut`（可为 0：outputEntries 未满时仍可补数） |
| `resumingVType / walkToArchVType / walkVType / vsetvlVType / commitVType` | ROB → IBuffer | vtype 恢复（§10.5） |
| `io.stallReason` | IBuffer → CtrlBlock | TopDown：出队空槽位填上游传递的停顿原因，无原因时填 `FetchFragBubble`（`:532-553`） |
| `io.backendRedirectTopdown` | FTQ → IBuffer | 重定向时改写 TopDown 气泡归因（`FrontendTopDownBundle.backendRedirectOverride`） |

---

## 11. 译码（CtrlBlock 内：decode buffer / DecodeStage / FusionDecoder）

> **概览**：译码级防的问题是「后端偶尔堵住，不能把取指憋死」+「向量宏指令太宽，进不了 8 宽流水」。①CtrlBlock 在 IBuffer 出口后放一个 8 项寄存器 **decode buffer**：后端收不下时暂存，缓冲非空时后端只吃缓冲（IBuffer 的 decodeCanAccept 拉低），空时直通；②**DecodeStage**（`backend/vector/Decoder/DecodeStage.scala`）把 8 条 mop 送进 **DecodeChannels**：标量指令查译码表出全部控制字段，向量指令按 1/2/4/8 通道拆成 uop（firstUop/lastUop/uopIdx 标定），同拍发出 int/fp/vec/vl 四组 RAT 读地址（读地址在译码级发出、rename 拍取数，重命名规格 §4.1 的 1 拍约定）；③**FusionDecoder** 在 decode→rename 的一拍寄存间隙里做相邻配对融合：T0 查 28 个融合模式，T1 把第一改写为新 op（fuType/fuOpType/imm/src2）、把第二条清掉（`clear(i+1)`）；④非法指令在译码级即上报 CSR（trapInstInfo）。**一句话总结：译码 = 「缓冲削峰 + 查表/拆分 + RAT 预读 + 相邻融合」，vtype 的推测维护则早已前移到 IBuffer。**

### 11.1 decode buffer（`CtrlBlock.scala:489-590`）

- 结构：`decodeBufBits: Vec[8, DecodeInUop]` + `decodeBufValid: Vec[8, Bool]`（复位全 0），有效项前压缩排列。
- **选择规则**：`decodeBufValid(0)` 为真 → 译码输入全部取自缓冲（IBuffer 出口 ready 拉低）；为假 → 取自 `decodeFromFrontend`（= IBuffer `cfVec`），**但只收缓冲装不下的前缀**（`decodeFromFrontendAcceptNum` 之后的部分前移入缓冲）。
- `decodeFromFrontend(i).ready = decodeFromFrontend(0).valid && !decodeBufValid(0) && valid && !redirect`（`:586`）。
- **redirect**：`decode.in.redirect.valid = s1_s3_redirect.valid || s2_s4_pendingRedirectValid`（`:480-481`）——清缓冲（状态机分支 1）并阻塞前端直通。
- `decodeCanAccept = !decodeBufValid(0) || !decodeFromFrontend(0).valid`（`:590`）回送 IBuffer（§10.8）。

### 11.2 DecodeStage 顶层（`backend/vector/Decoder/DecodeStage.scala`）

- **通道配置**：`DecodeChannels(mopWidth=8, uopWidth=8, numM2M4M8Channel=(8,8,8))`（`:52-56`）。
- **mop 装配**（`:82-113`）：`info.rawInst/vtype`、`info.fromCSR`（CSRToDecode：singlestep/fusion_enable/vstart 相关）、`info.vstart`；`ctrl` 侧原样搬运 foldpc/exceptionVec/satpFlushFirstFetchFault/isFetchMalAddr/trigger/isRVC/predTaken/crossPageIPFFix/ftqPtr/ftqOffset/isLastInFtqEntry/vtype，`ctrl.oldVType := mop.specvtype`（VTypeGen 的推测快照供 vset 使用）。
- **uop 字段装配表**（`:120-190`，DecodeOutUop 定义 `backend/Bundles.scala:138-194`）：

| DecodeOutUop 字段 | 来源 |
| --- | --- |
| `exceptionVec(illegalInstr)` | mop 异常 ∨ `uopInfo.exceptionII`（向量 illegal） |
| `exceptionVec(virtualInstr)` | `uopInfo.exceptionVI`（向量虚拟指令异常） |
| `exceptionVec(breakPoint)` | `TriggerAction.isExp(mop.trigger)`（前端 trigger 升异常在此落地） |
| `srcType(0..2)` | `srcXRen ? srcXType : SrcType.no`（未用的源槽置 no） |
| `v0Ren` / `v0Wen` | `uopInfo.v0Ren` / `vpWen && ldest==0` |
| `lsrc/ldest/fuType/fuOpType/rfWen/fpWen/vecWen/vlWen/vlRen` | uopInfo 对应字段 |
| `waitForward/blockBackward/flushPipe/canRobCompress` | `noSpec/blockBack/flushPipe/canRobCompress` |
| `selImm/imm/frm/vm/src12Rev/fflagsWen/vxsatWen/dirtyVs/isMove/isVset/firstUop/lastUop/isJ/isJr` | uopInfo 对应字段 |
| `uopIdx` | `uopInfo.uopIdx` |
| `numWB` | `uopInfo.numWb + 1` |
| `latency` | `LatDecoder(fuType, fuOpType)`（组合延迟表） |
| `commitType` | `uopInfo.commitType`（ROB 计 LSQ 提交数用） |

- **RAT 读地址在本级发出**（`:192-209`）：int 2 口（lsrc0/1）、fp 3 口、vec 3 口（vs1/vs2/old_vd）、vl 1 口（地址恒 `Vl_IDX`）；`hold = !uop.ready`（流水停顿时保持读地址——重命名规格 §4.1 时序约定的前半）。CtrlBlock 把地址转发给 rename 的 RAT（`CtrlBlock.scala:592-616`），数据不被译码消费。
- **非法指令上报**（`:60-79`）：uop fire 且带 illegalInstr/virtualInstr 异常 → RegNext 一拍 → `out.toCSR.trapInstInfo`（含指令字/ftqPtr/ftqOffset，`backend/Bundles.scala:210-228`），被 redirect 屏蔽。
- `readyCounter = out.uop.head.ready ? RenameWidth : 0`（`:50`）；`stallReason` 直通。
- **死输出**：`out.toFrontend.canAccept`（`:211`）全仓库无消费者（附录 B）；`decode.in.fusion`（In 端口，`:227`）被 CtrlBlock 写入（`CtrlBlock.scala:618, 701`）但 DecodeStage/DecodeChannels 从未读取（附录 B）。

### 11.3 DecodeChannels：mop → uop 拆分与通道分配（`backend/vector/Decoder/DecodeChannels.scala`，752 行）

> 本节粒度到「宏指令如何变成 uop、如何跨拍分配」；逐指令的向量译码表语义（`SplitTable`/各 `DecodeField`）属向量译码子系统内部，本节只给出结构性规则。译码表不用 `utility.DecodeLogic`，而是自建 `util/DecodeTable`（TruthTable + Espresso 最小化 + PLA 生成，`util/DecodeTable.scala:17-43`）。

**四通道 × 8 槽结构**（每条 mop 槽位 i 并联 4 个译码通道，互斥产出，`DecodeChannels.scala:104-117`；`numM2M4M8Channel=(8,8,8)` 只影响模式枚举上界，**实际没有独立的 M2/M4/M8 通道**——每槽一个能出 8 uop 的 VectorDecodeChannel，`:89-92` 注释残骸）：

| 通道 | 输入 | 产出 uop 数 | 说明 |
| --- | --- | --- | --- |
| `VectorDecodeChannel` | 向量算术/访存/AMOCAS | 1–8 | 三张表：`instDecodeTable`（32b 指令→frmRen/DirtyVs/CommitType/IsVstartForceZero/重叠检查标志等）、`instSewDecodeTable`（inst##sew→Src1/2Select、DestSelect）、`instSewLmulNfDecodeTable`（inst##sew##lmul##nf→每 uop 的 UopInfo/Opcode/FuType、NumUop、Illegal 等，`VectorDecodeChannel.scala:108-163`） |
| `VsetDecoder` | vsetvli/vsetivli/vsetvl | 1 | `fuType=vset`、`flushPipe=isVSETVL`、`dirtyVs=true`；vill 不报异常而是编成 `uvset_ill` op 交 VSet FU 执行时处理；译码级唯一 exceptionII = `legalInst && VS off`（`VsetDecoder.scala:41-130`） |
| `SimpleDecodeChannel` | 标量 I/M/A/F/D/…（扩展集剔除 V/Zvbb/Zvknha/Zacas） | 1–2 | 见下文 |
| `PseudoDecodeChannel` | `csrr vl`、`csrr vlenb`、`prefetch.i/r/w`、`J`、`JALR_RD_ZERO` | 1 | 伪指令改码（`PseudoDecodeChannel.scala:48-104, 188-196`） |
| （无产出时）`illegalChannelOut` | 四通道皆空 ∧ mop.valid | 1 | `exceptionII=true`、firstUop=lastUop=true（`DecodeChannels.scala:139-145, 381-391`） |

**uop 序列长度的决定**：

- 向量算术：`SplitTable.table(instBP)(sew##lmul)`（按指令族生成器展开，`Split/SplitTable.scala:546-1131`）——`dup`（lmul 条等分 vd）、`dupM`（uop0 写 vd、其余 NoDestAlloc 只产 mask）、`dupF2W`（加宽，2×lmul）、`dupF2N`（收窄，偶数条 NoDestAlloc）、`redu`（树形归约）、`same`（定长）等生成器；向量访存按 `uopNum = (emul max 1) × seg`（非索引）/`(emul max lmul max 1) × seg`（索引），emul=eew×lmul/sew（`UopInfoField.scala:98-161`）。
- 标量：扩展表 `extensions.map(_.table)`（`backend/decode/isa/Extensions.scala`、表体 `Uop/ScalaUopTable.scala:26-88`）——**JAL→`[link, j]`、JALR→`[link, jr]` 两条 uop**（先写链接寄存器再跳转，与重命名规格 §4.3 的跨拍链接约定对应），其余标量 1 条。
- `NumUopField` = 条数−1（`isLastUop := i === numUop`）；`NumUopOhField` 分桶 N1/N2/N4/N8 供分配算法（0 条非法时输出 N1 以承载异常）。

**`uopIdx/isFirstUop/isLastUop`**：vec/simple 通道 `uopIdx := i`、first=(i==0)、last=(i==numUop)；vset/pseudo/illegal 单 uop 恒 first+last（`VectorDecodeChannel.scala:261-263`、`DecodeChannels.scala:508-510`）。

**接收/缓冲分配算法（UopBufferCtrlDecoder，真值表生成 accept/buffer 控制）**：

- 内部缓冲 `uopBuffer[0..6]`（7 项）+ `bufferedMopCtrl`（最后一条被接收宏的旁路信息）；8 输出 + 7 缓冲 = 单拍在流 uop 上限 **15**（`uopBufferSize = maxSplitUopNum − 1`，`DecodeChannels.scala:61`）。
- 接收粒度是**整条宏**：对每槽 uopIdx 枚举 `(缓冲遗留数, 各 mop uopNum)` 组合，仅当「累计 uop 数 ≤ 当前输出槽号」才允许追加新 mop——故 acceptVec 必为前缀，且**缓冲里只可能属于最后一条被接收的宏**（`ChannelUopSelect.scala:257-319`；`uopBufferNumNext = 接收 uop 总数 − 8`）。
- **输出顺序**：先排空缓冲（槽 0 起），再按 mop 下标、宏内按 port 序（`genDecodeOutPort2`）；跨宏保序由此保证。同一宏的 uop 不保证同拍全出——超过 8 条时尾部进缓冲、下一拍先于新宏输出。
- `mop.ready = acceptVec(i) && renameCanAccept`（`renameCanAccept = out.uop.head.ready`，假设 rename 全收或全拒，`DecodeStage.scala:49-50, 86`）；`out.uops(i).valid = i < uopBufferNum + Σ(被接收宏 uopNum)`。反压时所有状态寄存器（uopBuffer/uopBufferNum/bufferedMopCtrl）使能都含 `renameCanAccept`，**整级原子冻结**（`DecodeChannels.scala:149-159, 246, 293`）。
- `in.redirect`（= s1_s3_redirect 一系）：`uopBufferNum` 清零（缓冲数据不清，计数为 0 后永不选中，无副作用），不影响本拍组合输出（`:64, 149, 245`）。
- 缓冲 uop 的 ctrl 旁路来自单寄存器 `bufferedMopCtrl`——该设计成立正因缓冲只含一条宏的 uop（`BufferSelectModule.scala:77-78`）。

**标量译码字段要点**（`SimpleDecodeChannel.scala:144-173` + 归一化 `DecodeChannels.scala:524-586`）：

- `fuType` 按 Opcode factory 映射 alu/brh/link/jmp/mul/div/ldu/stu/mou/bku/csr/fence/fmul/fDivSqrt/i2f/fcvt/fcmp/falu；`lsrc1/2/3 = RS1/RS2/FS3`；`selImm ∈ {I,S,SB,U,UJ,Z,FI}`，`imm = ImmUnion.minBitsFromInstr`（`backend/decode/DecodeUnit.scala` 的 Imm 助手做符号/拼接展开）。
- `commitType`：load→LOAD、store→STORE、branch/jal→BRANCH、其余 NORMAL；`canRobCompress`：load/store/auipc/jal*/branch/csr/ebreak/ecall/xret/fence/amo 等为否，其余可压缩（`CanRobCompressField.scala:14-48`）。
- `numWb`（条数−1 编码，DecodeStage +1 还原）：store/hyperstore=2、**JAL/JALR=2（两条 uop 共享）**、CBO=2、其余 1。
- `isMove = (rawInst === addi rd, rs, 0 的位型 ∨ 自定义 MOP_R*) && RD≠0`（`SimpleDecodeChannel.scala:38, 170`）——仅此两类；向量/vset/pseudo 恒 false。
- 异常标记：无任何通道产出 → illegal 通道 `exceptionII`；特权/虚拟化敏感指令（sfence.vma/hfence/wfi/cbo 等 `privExceptionSources`）→ `privExceptionII/VI`；`FS off ∧ FP 指令`→II；`frm 非法（RM=5/6 或 DYN 时 CSR.frm 非法）`→II（`:118-145, 171-172`）。
- 源类型不查表：来自 Opcode trait（`genUopInfoRenameSimpleBitPat`，`Opcode.scala:1101-1112`）。

**向量异常（VecExceptionGen）**（`VecExceptionGen.scala:187-213`；同宏所有 uop 拉起）：VS off；FS off∧向量 FP；frm 非法∧向量 FP；拆分序列为空（IllegalField）；`vill ∧ ¬isVtypeIgnore`；`vstart≠0 ∧ isVstartForceZero`（算术类要求 vstart=0）；vs1/vs2/vd 的 EMUL 对齐；寄存器号越界（≥32）；v0/mask 与 vd、vs1/vs2 与 vd 的重叠检查（含 EEW 差与 strict 变体）；segment（NF>1）重叠。**「vstart > vlmax」检查被注释掉**（`:76-85`）。`csrAllowSrcDstOverlap` 恒 false。

**AMOCAS**：走向量通道（ScaMultUop），按 sew 出 1–4 条 uop，`exceptionII` 用表字段（仅 AMOCAS.Q 非法形）。

**vtype/vl 的数值不在 DecodeChannels 计算**：`MopCtrlBundle.vtype/oldVType` 原样旁路（值来自 IBuffer 内 VTypeGen 的预计算，§10.5），vset uop 在执行级写 vtype/vl CSR（`DecodeChannels.scala:653-669`）。

**全标量拍的典型行为**：8 条 1-uop 标量恰好填满 8 输出槽、无缓冲；含 JAL/JALR（2 uop）时总数超 8 → 前缀接收（如 7×JAL + 1×ADD：收前 7 条=14 uop，8 输出+6 缓冲，第 8 条下拍重试）。

### 11.4 FusionDecoder（`backend/decode/FusionDecoder.scala`）

**位置与使能**：实例化于 CtrlBlock（`CtrlBlock.scala:116`）；检测输入取自 decode 出口（`in(i).valid = decode.out.uop(i).valid && !decodeHasException(i)`，`:672-679`；`decodeHasException = exceptionVec.orR ∨ trigger 非 None`，`:670`），改写对象是 decodePipeRename 寄存后的 uop（§12）。使能：`disableFusion = singlestep || !csr.custom.fusion_enable`（`:125`），逐对在 fire 时锁存（`:567`）。

**两拍时序**（`:560-569`）：T0 `fire = in(i).valid && inReady(i)`（`inReady(i) = decode.out.uop(i+1).ready`）时锁存 `fusionVec`（28 个模式判定）与 `notHint`（两指令 RD≠0——HINT 不融合）；T1 输出 `out(i).valid = instrPairValid && !thisCleared(i) && fusionVec.orR && notHint && enabled`。

**28 个融合模式**（`:530-559`；全部要求 `withSameDest` 且第二指令目的寄存器作为第一指令的源参与运算）：

| 类别 | 源对 | 目标 op | 改写要点 |
| --- | --- | --- | --- |
| 零扩展/符号扩展 | slli r,0,32 + srli r,32 → `add.uw`；slli,48+srli,48 / slliw,16+srliw,16 → `zext.h`；slliw,16+sraiw,16 → `sext.h` | ALUOpType.adduw / packw / sexth | lsrc2 := 0 |
| 移位加 | slli{1,2,3,4}+add → sh1add/sh2add/sh3add/sh4add | 对应 shXadd | lsrc2 := mux(destToRs1, rs2, rs1) |
| 自定义移位加 | slli32+srli{31,30,29} → szewl{1,2,3}；srli{29,30,31,32}+add → srXXadd；srli8+andi255 → byte2；andi1+add/addw → oddadd/oddaddw；andi f00+or → orh48 | 内部 op | 同上 |
| addw 截取 | (addiw∨addw)+andi255/andi1/zext.h/sext.h → addwbyte/addwbit/addwzexth/addwsexth | 内部 op | |
| 逻辑取 LSB | {andi,and,ori,or,xori,xor,orcb}+andi1 → logiclsb；+zext.h → logiczexth | `ALUOpType.logicToLsb/logicToZexth` | |
| 乘法 | andi127+mulw → mulw7 | **FuType.mul** + MULOpType.mulw7（唯一改 fuType 的融合） | lsrc2 mux |
| 立即数拼接 | lui+addi / lui+addiw → lui32 | ALUOpType.lui32add(lw) | `selImm := IMM_LUI32`、`imm := Cat(inst1[31:12], inst2[31:20])` |

**改写与应用**（`FusionDecodeReplace.update`，`:481-508`）：`fuType/fuOpType/src2Type/selImm/imm` Valid 包裹的替换值；`lsrc2` 三态：`rs2FromZero`（lsrc2:=0）、`rs2FromRs1/rs2FromRs2`（lsrc2 := instr2 的另一源，`lsrc2MuxResult = Mux(destToRs1, rs2, rs1)`，`:57`）。

**清位与联动**（`CtrlBlock.scala:696-716`）：

- `io.clear(i+1) := out(i).valid` → `rename.io.in(i+1).valid &= !clear(i)`、`dispatch.io.renameIn(i+1)` 同步屏蔽——**融合对的第二条不进 rename/dispatch**（现所有融合都清除第二条，源码 TODO 注明）。
- 命中时 `out.bits.update()` 同时改写 `rename.io.in(i)` 与 `dispatch.io.renameIn(i)` 的 uop 位；`rename.io.isFusionVec(i) := true`。
- **跨 FTQ 融合**：两指令各自 `isLastInFtqEntry`（各占一个 FTQ 表项尾）→ `cross2Ftq` → 两边 `canRobCompress := false`（ROB 压缩不跨 FTQ，重命名规格 §4.4）；仅单侧在 FTQ 尾 → `cross1Ftq` → 合并后 `isLastInFtqEntry` 记在第二条、第一条清零。
- 第二条若是 Move 则放弃 Move 身份（`isMove := false`，防融合+Move 语义冲突）。
- `decode.in.fusion(i) := out(i).valid && rename.io.out(i).fire`（`:701`）——回写 DecodeStage 的死输入（附录 B）。
- TopDown：融合对第二条槽位标 `FusionBubble`（`:762-767`）。
- 同拍同槽多模式命中 XSError（互斥设计，`:570`）。

---

## 12. 译码 → 重命名边界

### 12.1 decodePipeRename 寄存

- `PipelineConnect(decode.out.uop(i), decodePipeRename(i), rename.io.in(i).ready, s1_s3_redirect.valid || s2_s4_pendingRedirectValid, "decodePipeRenameModule")`（`CtrlBlock.scala:681-694`）——redirect（含 ROB flush 与 redirectGen stage2）同拍清寄存。
- `rename.io.in(i).valid := decodePipeRename(i).valid && !fusionDecoder.io.clear(i)`；`dispatch.io.renameIn(i).valid := ... && !isMove`（Move uop 不进 dispatch 但进 rename，重命名规格 §6.4）。

### 12.2 与 MDP / RAT 的交接

| 交互 | 位置 | 说明 |
| --- | --- | --- |
| `mdpFlodPcVec` | `CtrlBlock.scala:720-732` | `decode.out.uop(i).fire` 时把 foldpc 送 MemCtrl（LFST/SSIT 训练索引），仅 isReplay 时更新 |
| `waittable` | `:743-745` | `RegEnable(waittable2rename, decodeOut.fire)`——MDP waittable 读结果打一拍随 uop 进 rename |
| `ssit` | `:746` | `memCtrl.io.ssit2Rename` 直通 rename |
| RAT 读口 | `:592-616` | decode.out.{int,fp,vec,vl}Rat 的 addr/hold 接 rename 的 RAT 读端口（hold=!ready），读数据不回译码 |
| vlRAT 读地址 | `DecodeStage.scala:207` | 恒 `Vl_IDX`（vlRAT 单表项） |

### 12.3 与重命名规格的衔接

`rename.io.in`（8 宽 DecodeOutUop）即重命名规格 §3.1 流水表中的 decode→rename 寄存级出口；`isFusionVec/fusionInfo/fusionCross2FtqVec` 进入 rename 后的行为（融合对强制 ROB 压缩、fused_lui_load 等）见重命名规格 §4.3–§4.4。本文止步于此。

---

## 13. 关键参数总表（DefaultConfig）

### 13.1 宽度与容量

| 参数 | 值 | 出处 |
| --- | --- | --- |
| FetchPorts（并发取指块数） | 2 | FrontendParameters.scala:29 |
| FetchBlockSize / FetchBlockInstNum | 64 B / 32 | :28, :80 |
| IBufferEnqueueWidth / DecodeWidth | 36 / 8 | :91；Parameters.scala:81 |
| IBuffer Size / NumWriteBank / NumReadBank | 48 / 4 / 8 | ibuffer/Parameters.scala:23-25 |
| ICache nSets / nWays / blockBytes | 256 / 4 / 64 B | icache/Parameters.scala:29-32 |
| DataBanks（每行 8B bank 数） | 8 | :138 |
| NumInterleavedBank（meta） | 2 | :49 |
| PrefetchDepth（WayLookup 深度 / BPU 领跑上限） | 32 | FrontendParameters.scala:31 |
| NumFetchMshr / NumPrefetchMshr | 4 / 10 | icache/Parameters.scala:37-38 |
| PortNumber（meta/replacer 分体数） | 2 | :68 |
| MaxPrefetchReqNum / MaxFetchReqNum / MaxFetchLineNum | 2 / 2 / 4 | FrontendParameters.scala:95-98 |
| itlbPortNum / ipmpPortNum | 1 / 2 | xiangshan/Parameters.scala:224-225 |
| beatBits（TileLink）/ 回填 beat 数 | 256 / 2 | Parameters.scala:890；派生 |

### 13.2 关键 SRAM/表项宽度

| 项 | 宽度 | 备注 |
| --- | --- | --- |
| meta 表项（SRAM） | 69 = tag 36 + maybeRvcMap 32 + parity 1 | icache/Parameters.scala:121-124 |
| data 表项（SRAM） | 66 = data 64 + parity 1 + padding 1 | :135-144 |
| WayLookup entry | ≈ 2×(8+4+32+1) + 36 + 1 + 2 ≈ 129b + debug | icache/Bundles.scala:319-344 |
| IBuffer entry | inst 32 + pc + foldpc + ftqPtr + … | ibuffer/Bundles.scala:50-75 |

### 13.3 时延速查（关键路径）

| 路径 | 时延 |
| --- | --- |
| PrefetchPipe：FTQ 请求 → WayLookup 可读 | s0（ITLB+meta 读发起）→ s1 末写 WayLookup → 次拍可读；即请求 fire 后 2 拍（ITLB/meta 命中且无重发时） |
| MainPipe：FTQ 请求 → toIfu 响应（命中） | s0 接受请求，s1（次拍）发出 `toIfu.req.valid`——响应比请求晚 1 拍（WayLookup 排队另计） |
| data SRAM 读 | 1 拍（req 次拍 resp） |
| meta SRAM 读 | 1 拍（`ICacheCtrlUnit.scala:200` 注释） |
| MissUnit：acquire.fire → SRAM 写回填 | grant 2 beat 后当拍写（`writeSramValid`） |
| IFU wb 级 → IBuffer 入队 | IBuffer.in 当拍（BPU 规格 §12.1） |
| IBuffer 出队 → decode 输入 | 同拍直通（decode buffer 空）或 1 拍（经 decode buffer） |
| 译码 → rename | 1 拍（decodePipeRename 寄存；融合改写发生在该寄存后） |

---

## 附录 A：源码索引

| 本文节 | 源码文件 | 备注 |
| --- | --- | --- |
| §2 | `frontend/Frontend.scala`（424 行）、`frontend/Bundles.scala`（471） | FrontendInlinedImp 顶层连接 |
| §3 | `frontend/icache/ICache.scala`、`ICacheImp.scala`、`Parameters.scala`、`Helpers.scala`、`Utils.scala`；`cache/L1Cache.scala` | |
| §4 | `frontend/icache/ICacheWayLookup.scala`（约 200 行） | |
| §5 | `frontend/icache/ICachePrefetchPipe.scala`（约 540 行）、`frontend/TwoFetch.scala` | TwoPrefetchCase 定义 |
| §6 | `frontend/icache/ICacheMainPipe.scala`（约 660 行） | |
| §7 | `frontend/icache/ICacheMissUnit.scala`（约 380 行）、`ICacheMshr.scala` | |
| §8 | `frontend/icache/ICacheMetaArray.scala`、`ICacheMetaInterleavedBank.scala`、`ICacheDataArray.scala`、`ICacheDataBank.scala`、`ICacheReplacer.scala`、`ICacheCtrlUnit.scala` | |
| §9 | `cache/mmu/TLB.scala`、`frontend/instruncache/*.scala`、`cache/mmu/PTWFilter.scala`(Repeater) | |
| §10 | `frontend/ibuffer/IBuffer.scala`（623）、`ibuffer/Bundles.scala`、`ibuffer/Parameters.scala`；`backend/decode/VTypeGen.scala`（189） | |
| §11 | `backend/vector/Decoder/DecodeStage.scala`（260）、`DecodeChannels.scala`（752）、`DecodeChannel/*`、`Select/*`、`UopBufferCtrlDecoder.scala`、`Split/SplitTable.scala`、`backend/decode/FusionDecoder.scala`（644）、`backend/decode/DecodeUnit.scala`（227，仅 Imm 编码助手）、`backend/decode/isa/Extensions.scala`、`backend/decode/opcode/Opcode.scala`、`Decoder/Uop/ScalaUopTable.scala` | |
| §12 | `backend/CtrlBlock.scala:479-833` | decode buffer / 流水寄存 / MDP 交接 |
| 通用 | `backend/Bundles.scala:104-228`（DecodeInUop/DecodeOutUop/TrapInstInfo）、`xiangshan/Bundle.scala:428-440`（FrontendToCtrlIO）、`xiangshan/Bundle.scala:57-69`（BackendToIBufBundle） | |

## 附录 B：死代码与遗留标注（供阅读源码时甄别）

- `ICacheIO.flush` 顶层输入：Frontend 置 DontCare（`Frontend.scala:234`），ICacheImp 内一律用 `io.fromFtq.redirectFlush`。
- `ICacheRespBundle`（`icache/Bundles.scala:221-239`）：全仓库无引用（实际响应走 `MainPipeToIfuReq/ICacheMeta`）。
- `EnableCorruptRefetch`：metaFlush/重取路径存在但未完成（`ICacheMainPipe.scala:567-570` Warn），参数默认 false。
- `ICacheMshr` 构造参数 `isFetch` 声明后未使用；`ICacheMissUnit` 对 `memGrant.valid/bits` 的赋值随即被 `<> bus.d` 覆盖（冗余死赋值）；TileLink B/C/E 通道恒空。
- `decode.in.fusion`（`DecodeStage.In`，`DecodeStage.scala:227`）：CtrlBlock 写入（`CtrlBlock.scala:618,701`）但 DecodeStage/DecodeChannels 从未读取——死输入。
- `decode.out.toFrontend.canAccept`（`DecodeStage.scala:211`）：无消费者——死输出。
- `backend/decode/DecodeUnit.scala` 名不副实：内容是 `Imm_I/S/B/U/J/Z/...` 立即数编码助手与 `ImmUnion`，**不是被实例化的模块**（标量译码表在 vector Decoder 内）。
- `ifu/PreDecode.scala`、`ifu/F3PreDecode.scala` 未实例化（BPU 规格附录 B 已录，此处不重复展开）。
- 软预取路径：单寄存器缓存会覆盖并发请求（`ICacheImp.scala:158-164` FIXME 自认）。
- 测试开关：`ForceMetaEccFail/ForceDataEccFail`（默认 false）、`EnableTrace`（ChiselDB trace 表）。
- CtrlUnit 各枚举的 `Rsvd` 保留项未用（`ICacheCtrlUnit.scala:68-103`）。
- `EnableTwoTaken`（phr/Parameters.scala）等 BPU 侧死代码见 BPU 规格附录 B，不在本文重复。
- **译码侧（vector Decoder）**：
  - `MopSelectDecoder.scala` 整文件空壳（端口声明 + 未完成 alluops，无实例化）；选择算法真身在 `UopBufferCtrlDecoder`。
  - `Select/ChannelUopSelect.scala` 的 `ChannelUopSelect(Vector)Module`、`Select/DecoderUopSelect.scala`、`UopNumModule.scala` 的各 Decoder、`SrcDstSelectDecoder.scala` 均无实例化（仅 main/被死代码引用）；仍在用的是 `genUopNumPatterns2/genDecodeOutPort2/genUopBufferPort2` 与 `object NumUopOH`。
  - `UopSplitType.scala`/`SplitType.scala`：旧拆分框架，绝大部分注释或 @deprecated（`InstLreg` 与 `NumUopOH` 除外）；`Split/VecUopSplitModule.scala` 仅被单独出 Verilog 的 main 使用。
  - `DecodeChannel/VecDecodeChannel.scala` 文件里**没有** `VecDecodeChannel` 模块（只有 SplitCtlDecoderUtil/UopSrcBundle）；`Uop/UopInfoIssue.scala` 整个 bundle 无引用。
  - `DecodeChannels` 内 `insts/inMopCtrl` 未消费、`uopBufferValid` 只写不读；VecExceptionGen 的 `vstartTooLarge`（vstart>vlmax）整体注释；`vecOverlapAgnostic`（mtAgnostic）算出后未转发；`csrAllowSrcDstOverlap` 恒 false。
  - `hfence.vvma` 的地址匹配被禁用（TLBStorage.scala，等价按 vmid 刷全部，§9.1）；ITLB 实例的 `io.pmp/tlbreplay/refill_to_mem` 三输出悬空；`timeOutThreshold=100000` 死常量。
- **InstrUncache**：entry 的 `needFlush` 分支不可达（`io.flush` 恒 false，§9.3）；`respDataReg` 的 `FIXME: 2*rvc` 与 `data` 位宽 magic number 32（TODO）。

## 附录 C：修订记录

| 版本 | 日期 | 内容 |
| --- | --- | --- |
| 1.0 | 2026-10-05 | 初版。以源码为准全量提取：Frontend 顶层连接与冲刷扇出（§2）、ICache 组织/参数/总线（§3）、WayLookup（§4）、PrefetchPipe（§5）、MainPipe（§6）、MissUnit/MSHR（§7）、阵列/替换器/ECC/CtrlUnit（§8）、ITLB 与 InstrUncache（§9）、IBuffer 含 VTypeGen（§10）、DecodeStage/DecodeChannels/FusionDecoder（§11）、译码→rename 边界（§12）；附录 A/B/C。范围与 BPU 规格、重命名规格互补不重叠。 |
