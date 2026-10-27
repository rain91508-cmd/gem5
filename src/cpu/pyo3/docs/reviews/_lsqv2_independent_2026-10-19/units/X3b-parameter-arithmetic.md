# X3b — 参数/配置一致性 + 约束算术实算（LSQv2 规范集独立评审）

评审单元：X3b。轴线：`LSQv2_Block_Spec.md` §2（自称 "the folded config spec — single source of every constant"，L122–L277）的**数值与不等式是否真的成立**，以及这 68 个参数在 15 个 `LSQv2_*.md` 文件里的站点一致性。
基准文件：`/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md`（下称 `Block`）。

独立性声明：未打开 `docs/reviews/` 下任何文件；未读 `status.md`、`session_log.md`、`docs/superpowers/plans/**`；未读/未改任何 `pymtl3` 代码；未修改任何规范文件。除 `Block` §2 全文与 §3.1/§7 的定点段落外，其余 14 个文件一律 Grep 普查 + 定点 Read（每次 ≤6 行）。所有算术均已用 `python3` 实际执行（`math.ceil/log2`），算式写在表内。

---

## 方法与覆盖率

**抽取。** 从 §2 抽出 **68 个参数/配置条目**（宽度表 18 行 + `IdxW` 定义本身；§2.1 几何 12；§2.2 容量 17 + tier 表 11 行；§2.3 端口 17；§2.5 PMA 1；表外 note 3：`commitWidth`/`RollbackGroupSize`/`is_frag1`），以及 **§2.6 的 16 条 validation constraint** + §2 正文内嵌的显式/隐式界（`≥`、`≤`、`==`、`%`、"bound"、"must fit"、"dominated by"、"tier invariant"、"exact"）共 **38 条**不等式/等式。另从 §2 之外的兄弟规范捕获 **5 个"声称归 §2 但 §2 没有"的隐含参数**（`P0Slots`、`RarP0Slots`、`alloc_width`、`iq_completion_port_width`、16/24-bit CAM key 宽度）。

**实算覆盖。** 4 组配置代入：`parity(VLEN=128)`、`MinimalLsqV2Config(§2.4)`、`VLEN=256 tier`、`VLEN=512 tier`。共求值 **54 项**（宽度 20 项、不等式/等式 34 项），全部写出算式。**不可求值 10 项**，原因均为"§2 只给符号不给数值"：

| 不可求值项 | 卡住它的操作数 | 站点 |
|---|---|---|
| `EpochW` | "the numeric is fixed by the configuration" — 全集聚合无值 | Block:146 |
| `LsInstEntries` / `ls_insts_free` 的 `remaining ≥ 1` | `VectorLsIqSize` 无值（Block:196 写 *IQ-configured*，`IQ_Block_Spec.md:1290` 也只写 "Configurable"） | Block:197, 261, 608, 663 |
| `VSQSize ≥ its ROB share` | "ROB share" 在 §2 无定义、无数值 | Block:263 |
| `VLQSize ≥ its ROB share` | 同上 | Block:263 |
| `VSQSize > max surviving dispatch-to-dealloc span`（I19 环距界） | span 从未被测/被算，仅说 "must be re-checked" | Block:213, 660 |
| `RarP0Slots` | 只有下界 `≥ LoadPorts`(=3)，无值；两处时延式依赖它 | RAR:81, 128 |
| `iq_completion_port_width` (W) | Block:315 明写 "parameter, value TBD" | Block:315, 623 |
| D-Cache read 往返时延 L | §2.3 无 latency 行；`ResponseBufferDepth ≥ DcacheReadPorts×L` 闭合不了 | Block:230, 233, 312 |
| DTLB 响应/walk 时延 | 同上（`TLBTxnN` 16 slot 与在飞时长的关系式不存在） | Block:144, 232 |
| `commitWidth` | §2 只说 "configurable"，无数值；`commit_loads/stores` 端口 bound 写死 1/cycle | Block:151, 273, 303 |

**站点普查覆盖。** 对 68 个参数逐个 Grep 15 文件（hit-count + 数值比对），并做了一次全集 `*W` token 集合与 §2 声明集合的差集比对（差集为空 → 无未声明的 `*W`，但见 F-06/F-07：该断言只因为"该有的符号从未被造出来"而 vacuously true）。

---

## 参数实算表

记号：`IdxW(N) := ceil(log2(N))`（Block:149）。P = parity，M = Minimal(§2.4)，T2 = VLEN256，T4 = VLEN512。端口取值（§2.3，§2.4 "scales no port"）：`LoadPorts=3, storeAddrPorts=2, storeDataPorts=2, StoreInsertPorts=4, LoadInsertPorts=4, DcacheReadPorts=3, DcacheWritePorts=1, DTLBPorts=7, VLoadPorts=1, VStoreAddrPorts=1, VStoreDataPorts=1, FlowIssueRate=1, free_width=4`。

### A. 宽度类

| 参数/不等式 | §2 位置 | 公式 | P 代入 | M 代入 | T2/T4 代入 | 判定 | 不成立的后果 |
|---|---|---|---|---|---|---|---|
| `LQIdxW` | 130 | `IdxW(VLQSize)` | `IdxW(120)=7` | `IdxW(24)=5` | 8 / 9 | 成立 | — |
| `LQIdW` | 131 | `IdxW(VLQSize)+2` | `7+2=9` | `5+2=7` | 10 / 11 | 成立（值）| — |
| **`LQIdW` 安全距离** | 131（+ RAR:160） | 行内称 "safe distance is `2^(m−1)`"，并称 `2·VLQSize` 形式只在 2 幂时成立 | `2^8=256` id-units；每 era 走 128 个 id、只装 120 次分配 ⇒ **换算成分配数 = 256×120/128 = 240 = 2·VLQSize** | `2^6=64` ⇒ `64×24/32 = 48 = 2·24` | `512→480`；`1024→960` | **不成立（正文判断反了）** | 见 F-04：恒有 `安全距离(分配数) = 2^(m−1)·N/2^n = 2N`。规范把 256 当作可用距离，实现/测试按 256 次分配做，恰好超出 alias 点 16 次 → `is_after` 反向、RAR 误 nuke/漏 nuke |
| `SQIdxW` / `VsIdxW` | 132, 133 | 都是 `IdxW(VSQSize)` | `IdxW(128)=7` | `IdxW(32)=5` | 8 / 9 | 成立，但**同名两个符号** | F-23：§2 自己写 "spelling unified"，8 文件仍并存 |
| `VSQIdW` | 134 | `IdxW(VSQSize)+2`；行内断 "`m=9` at VSQSize=128"、"safe `2^(m−1)=2·VSQSize=256`" | `7+2=9`；`2^8=256=2·128` ✓ | `5+2=7`；`2^6=64=2·32` ✓ | 10/11；512=2·256 ✓ / 1024=2·512 ✓ | 成立 | 仅因 VSQSize 两档都是 2 幂才成立；该行用裸 `log2(VSQSize)` 而非 `IdxW`，非 2 幂配置下无定义（F-24 同族） |
| `PsIdxW` | 135 | `IdxW(PSQSize)` | 6 | 4 | 7 / 8 | 成立 | — |
| `OrbIdxW` | 136 | `IdxW(ORBSize)` | `IdxW(16)=4` | `IdxW(8)=3` | 5 / 6 | 成立 | — |
| `RarIdxW` | 137 | `IdxW(RARSize)` | `IdxW(96)=7`（id 空间 128，**浪费 32 码**） | `IdxW(24)=5`（浪费 8） | 7 / 7 | 成立 | 无越界（free-list 只发 0..N−1），但 §2.6 对 RAR/RAW/VLQ/LRQ **没有任何 2 幂耦合约束**，与 `LFSTEntries==2^SSIDW` 的严谨度不对称 |
| `RawIdxW` | 138 | `IdxW(RAWSize)` | `IdxW(56)=6`（浪费 8） | `IdxW(12)=4`（浪费 4） | 6 / 6 | 成立 | 同上 |
| `ReqTagW` | 143 | `IdxW(max(VLQSize,VSQSize))+2` | `max(120,128)=128→7`；`7+2=9` | `max(24,32)=32→5`；`5+2=7` | `8+2=10` / `9+2=11` | 值成立，**与 tag 载荷宽度冲突** | 见 F-05：`idx` 字段只有 N=7/5/8/9 位，而 `Block:157`、`StoreUnit:192/317` 写 `idx = the VSQ id`、`LoadUnit:127` 写 `idx=lq_idx`，二者在本套规范里都是 `+2` 的 age key（9/7/10/11）→ 每一位都被截 2 bit |
| `TLBTxnN` / 表深 | 144 | `2^TLBTxnN` | `2^4=16` ✓（行内 "value = 4 … = 16" 自洽） | 同 | 同（"Not tiered" ✓） | 成立 | 但 `16 / (storeAddrPorts+VStoreAddrPorts+1 = 4) = 4 拍` 这条隐含在飞窗口从未被写成约束（F-29） |
| `TlbHintW` | 145 | load `IdxW(LRQSize)`；store `TLBTxnN` | `IdxW(120)=7` / 4 | `IdxW(24)=5` / 4 | 8/9 / 4 | 成立 | — |
| `TidW` | 142, 147 | `IdxW(MaxThreads)` | `IdxW(1)=ceil(0)=0` | 0 | 0 | **退化为 0 bit** | F-12：`Block:147` 自认 "`TidW = IdxW(1) = 0` bits"；`§3.1` 各 payload 仍带 `tid`，`Bits[0]` 需实现层特判 |
| `NsLsElemW` | 173, 265 | `ceil(log2(MaxFlowNum))+1` | `4+1=5` ✓（行内断 5）；需容纳 0..16 ⇒ 5 bit 上限 31 ✓ | 5 ✓ | 6 / 7 ✓ | 成立 | — |
| `ElemIdxW` | 174 | `ceil(log2(MaxFlowNum))` | 4 | 4 | 5 / 6 | 成立但**死** | §2 自认 "no LSQv2 normative consumer"；仅 VectorLSQ:90,137 提及（F-20） |
| `BankAddrW` | 175 | `log2(64/VLENB)` | `log2(64/16)=2` ✓ | 2 ✓ | T2 `log2(2)=1` ✓ / **T4 `log2(1)=0` ⇒ 0-bit** | **不成立（T4 档）** | F-11：0 位字段 + 用裸 `log2` 而非 `ceil`；`VLENB>64` 时该式为负，无任何 guard |
| `BytePresentW` | 176 | 常数 64 | 64 | 64 | 64 | 成立（但见 F-17） | 64 是 line size 的裸数字，未登记 `LineSize`；与 `BankAddrW` 里的 64 是两份复写 |
| `SSIDW`/`SSID`/`LFSTEntries` | 140, 141, 199, 262 | `SSIDW:=ceil(log2(LFSTEntries))`；`LFSTEntries == 2^SSIDW` | `6`；`2^6=64 == 64` ✓ | 同 | 同（"unchanged"） | 成立 | — |
| `LrqIdxW`（**不存在**） | — | 应为 `IdxW(LRQSize)` | — | — | — | **不可求值** | F-06：`lrq_idx` 出现在 10 文件、约 90 处，§2 宽度表无行；唯一派生它的是 `TlbHintW`（语义是 hint，不是 entry id） |
| `MbIdxW`（**不存在**） | — | 应为 `IdxW(MergeBufferSize)` | — | — | — | **不可求值** | F-07：`mb_index` 出现在 8 文件、87 处（含 §3.5(d) dispatch echo、`ls_insts[]` 记录） |

### B. 容量/信用类

| 参数/不等式 | §2 位置 | 公式 | P 代入 | M 代入 | T2 / T4 代入 | 判定 | 不成立的后果 |
|---|---|---|---|---|---|---|---|
| `PSQCredits` | 191, 266 | `PSQSize + ORBSize` | `64+16=80` ✓ | `16+8=24` ✓ | `128+32=160` / `256+64=320` | 成立 | — |
| 每-uop 界 | 254, 260 | `PSQCredits ≥ MaxFlowNum` | `80 ≥ 16` ✓ | `24 ≥ 16` ✓ | `160≥32` / `320≥64` | 成立 | — |
| dispatch-bundle 界 | 255, 618, 663 | `PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)` = `16+2·3=22` | `80 ≥ 22` ✓ | `24 ≥ 22` ✓（override 买的 2 credit 属实：无 override 时 `16+4=20 < 22`，overdraw `20−22=−2` 与 §7:618 一致） | `160 ≥ 32+6=38` ✓ / `320 ≥ 70` ✓ | 成立，**但前提可疑** | F-10：`−1` 的理由引用的是 `VLoadPorts`，而 vector uop 走自己的 `accept_vec_uop`；若两条预算并行，最坏 bundle `= 16 + 2·4 = 24`，M 档池恰好 24（零余量） |
| "every tier by construction" | 254 | `PSQSize = 4·MaxFlowNum ∧ ORBSize = PSQSize/4 ⇒ PSQCredits = 5·MaxFlowNum` | `64=4·16 ✓`、`16=64/4 ✓`、`80 = 5·16 ✓` | **`16 ≠ 4·16=64`、`8 ≠ 16/4=4`、`24 ≠ 5·16=80`** | `160=5·32 ✓` / `320=5·64 ✓` | **不成立** | F-02：§2 唯一的构造性证明在 §2.2 自己的 "Scaled-down(§2.4)" 列上全线为假；sweep 若照抄这条推理即漏检 M 档 |
| `PSQSize` tier invariant | 209 | "The parity ratio `PSQSize/MaxFlowNum = 4` is the tier invariant" | `64/16 = 4` ✓ | **`16/16 = 1`** | `4` ✓ / `4` ✓ | **不成立** | F-03：被同节 §2.4 打破；"PSQ 有四分之四个最大 uop 深度" 的 rationale 在 M 档变成 "恰好 1 个" |
| `ORBSize = PSQSize/4` | 190, 210, 259 | — | `16 = 64/4` ✓ | **`8 ≠ 16/4=4`**（走 `/2` override `16/2=8` ✓） | `32`✓ / `64`✓ | 成立（按档） | F-01：`190/259` 说 "parity/scaled keep /4"，`663` 说 "`== PSQSize/2`（8 scaled）" → 同一 assert 语句里 "scaled" 两个互斥含义 |
| `ORBSize ≥ MaxFlowNum` | 190, 210, 219 | "absorb one uop's over-reservation" | `16 ≥ 16` ✓ | **`8 < 16` ✗** | `32≥32` ✓ / `64≥64` ✓ | §2 已自行撤回该 claim | 仅记录：撤回后 M 档靠 `PSQCredits` 存活 ✓（24≥22）；但 `ORBSize ≥ bundle − PSQSize` 这条真正需要的界**没写**：M 档 `22−16=6 ≤ 8` ✓，按 F-10 的 24 算 `24−16=8 = 8`（零余量） |
| `NSQSize = MaxFlowNum` | 192, 216, 259 | — | `16` ✓ | `16` ✓（不随 `PSQSize` 缩 ✓） | 32 / 64 ✓ | 成立 | 但 M 档 `NSQSize=16 = PSQSize=16`：一个最大 vector store uop 就能占满整个 PSQ（F-28） |
| `LRQSize ≥ MaxFlowNum` | 256 | — | `120 ≥ 16` ✓ | `24 ≥ 16` ✓（余量仅 8） | `256≥32` / `512≥64` ✓ | 成立 | — |
| `LRQSize % free_width == 0` | 257 | — | `120%4=0` ✓ | `24%4=0` ✓ | `256%4=0` / `512%4=0` ✓ | 成立 | — |
| `MergeBufferSize ≥ uopNum_max` | 258 | — | `16 ≥ 8` ✓ | `8 ≥ 8` ✓（紧） | tier 列写 `= 8`（floor） | 成立，但**与"不随 VLEN scale"的句子上冲突** | F-15：parity 16 → T2/T4 8，数值确实在 scale；`MergeBuffer:18` 又写 "16 XS-sized / 8 minimal"，三个读法 |
| `VStdEntries = uopNum_max` "exact" | 171, 172, 194 | `8` | 8 | 8 | 8 | **推理不成立** | F-14：`vstd[]` 是 per-uop 表（`uop_id = (vsq_id, uop_idx)`，StoreUnit:254），`uopNum_max` 是 per-instruction 常量 → 与 §2 自己删 `VecUopEntries` 的理由逐字同类；8 只装得下**一条**指令的 uop |
| `uopNum ≤ 8` 的编码律 | 171, 172, 649 | "the field is 3 bits wide ⇒ 不能表达超过 8" | `2^3 = 8` 个码、`max = 7` | — | — | **不成立（原样）** | F-13：3-bit 原值最大 7 < 8 ⇒ `uopNum = 8`（`LMUL=8` unit-stride、widening `LMUL×2×(nf+1)=8`）根本无法编码；只有 count−1 编码才得 8，而 §2 从未声明编码律，`VStdEntries`/`MB ≥ 8` 全架在这一步上 |
| `LsInstEntries` | 195, 197, 261 | `ceil((VectorLsIqSize + NSQSize)/2)` | 不可求值（`VectorLsIqSize` 无值） | 同 | 同 | **不可求值** | F-25：且 `/2` 无推导；`ls_insts_free` 的 `depth − popcount(valid) ≥ 1` 无法 sweep |
| `SSITEntries` 直接映射 | 198, 262 | 无耦合 | 1024 ✓ | 1024 | 1024 | 成立 | — |
| period `< 2^32` | 262 | — | `250000 < 2^32` ✓、`8192 < 2^32` ✓ | 同 | 同 | 成立 | 但 counter 位宽未登记（`ceil(log2(8193))=13`、`ceil(log2(250001))=18`）（F-27） |
| `RARSize ≥ 2` / `RAWSize ≥ 2` | 264 | — | `96`✓ `56`✓ | `24`✓ `12`✓ | ✓ | 成立 | — |
| `VSQSize/VLQSize ≥ ROB share` | 263 | 无操作数 | — | — | — | **不可求值** | F-26 |
| `VSQSize > I19 span` | 213, 660 | span 未测 | — | — | — | **不可求值** | F-26 |

### C. 速率类（到达 vs 服务，含倍数）

| 通道 | §2/兄弟位置 | 服务率 | 合法峰值到达率（算式） | 缓冲/反压 | 判定 | 后果 |
|---|---|---|---|---|---|---|
| RAW `store_addr_writeback` → P1 | RAW:85, 111（引用 Block §2.3/§2.4） | **1/cycle**（"throughput-1-per-cycle"，p1/p2 单寄存器） | site1 `2+1=3` + site2 `1+2+1=4` + site3 `2+1+1=4` = **`3·(storeAddrPorts+VStoreAddrPorts)+DcacheWritePorts+1 = 3·3+1+1 = 11`** | `P0Slots = MaxFlowNum+storeAddrPorts = 16+2 = 18`；无 NACK、无反压声明 | **不闭合：净 +10/拍**，18 槽约 2 拍耗尽；`11 > 1` 为 **11 倍** | F-09：RAW:111 断言 "nothing is dropped"，其前提（"有 free p0 slot"）在持续峰值下 2 拍即失效 → 漏 nuke = 用陈旧内存读数提交。对照 RAR 有 s3 park 反压（RAR:81），RAW 无对应机制 |
| RAW 检测时延 | RAW:133 + Block:267 | — | `≤ N+3+P0Slots−1 = N+3+17 = N+20` | — | §2.6 只写 "≥ 3 cycles" | F-18：retire gate 的实际窗口在两档都是 ≤20 拍，§2 无数值 |
| RAR query → scan | RAR:81, 128 | 1/cycle（scan admission） | `LoadPorts = 3` | `RarP0Slots ≥ 3`（**无值**）+ s3 park 反压 | 闭合（有反压） | 但 `≤ N+1+RarP0Slots−1` 不可求值（F-08） |
| `translate_req` → DTLB | 232, 271 | `DTLBPorts = 7` | `LoadPorts+storeAddrPorts+VStoreAddrPorts+1 = 3+2+1+1 = 7` ✓（cross-line store 两拍、load 高侧 s1→s0 注回，各 instance "one pass"） | — | 成立 | F-30：`one instance one pass` 与 cross-line 两拍律支撑 census，但这条律不在 §2.3；若允许同拍两 pass，load 侧上界 `3×2=6` ⇒ 总 `6+2+1+1=10 > 7`（超 43%） |
| `write_addr`（per-cflow） | 177(M6)、266 | `storeAddrPorts+VStoreAddrPorts = 3`/cycle | 一个最大 vector uop `psLsElem ≤ 16` ⇒ `16/1 = 16` 拍（vector 侧 1 拍 1 条） | credit + NSQ | 闭合 ✓ | 与 §2.6 "run 是 `psLsElem` 拍"（16）一致 ✓ |
| `write_data` | §3.1:302 | `storeDataPorts+VStoreDataPorts = 3`/cycle | 每 cflow 1 call | vstd 8 槽 | 闭合 ✓ | — |
| `dcache_load_pa_req` → resp FIFO | 230, 233, §3.1:308/312 | `DcacheReadPorts = 3`/cycle | 3/cycle × 往返 L ⇒ 在飞响应 `3L` | `ResponseBufferDepth = 3`（**全集聚合 0 消费者**） | **不闭合除非 `L ≤ 1`** | F-20/F-21：`3 ≥ 3L` ⟹ `L ≤ 1`；§2.6 只有永真的 `ResponseBufferDepth ≥ 1`，无 `≥ DcacheReadPorts × latency` |
| `kill_cflow` → `fu_real_complete` | §3.1:315, Block:623 | W/cycle，W = "value TBD" | 单次 ≤ `LRQSize` = 120（P）/ 24（M） | "queued, never dropped"，队列深度未登记 | **不可求值** | F-19：排空需 `120/W` 拍；W 无值 → 无法判定 dispatch/IQ 侧最长 stall |
| store TLB txn 表 | 144 | 16 slot（`2^4`） | 4/cycle（`2+1+1`） | full ⇒ RETRY（§20 G-11 iv）✓ | 闭合（有 retry） | 隐含 `窗口 ≤ 16/4 = 4 拍` 未写成约束（F-29） |
| DTLB in-flight identity 空间 | 143, 145 | — | load 侧 `IdxW(LRQSize)`=7 ⇒ ≤120；store 侧 16 ⇒ **合计 136** | 归 DTLBProbeCL | 未登记 | F-29：`§2` 声明 `DTLBProbeCL owns the arbitrated service`，但 136 这个由 §2 参数直接算出的量在两处都没出现 |
| 每-uop `PSQCredits ≥ MaxFlowNum` | 254 | 见 B 段 | `80≥16`✓ `24≥16`✓ | — | 成立 | — |

### D. tier/variant 一致性

| 检查 | §2 位置 | 算式 | 判定 |
|---|---|---|---|
| 三档命名：parity / scaled-down(§2.4=Minimal) / VLEN-tier | 182 vs 190 vs 259 vs 663 | "scaled" 在 182/663 = Minimal（ORB `/2`），在 190/259 = 非 Minimal（ORB `/4`） | **不成立**（F-01） |
| `NSQSize` 不缩 + `MaxFlowNum` 不缩 | 192, 246 | M 档 `NSQSize=16=MaxFlowNum=16` ✓ | 成立 |
| `SSITEntries/LFSTEntries/period` 在 scaled 不变 | 198–201, 246 | 1024/64/250000/8192 两处一致 ✓ | 成立 |
| `DcacheWritePorts` 等端口不缩 | 246（"§2.4 scales no port"）+ RAW:111 同调 | 一致 ✓ | 成立 |
| §2.2 tier 表 RAR/RAW "unchanged" | 217 | 96/56 三列同值 ✓ | 成立 |
| `LRQSize` 120 非 `8·MaxFlowNum` | 211 | `8·16=128 ≠ 120`；行内自认 "7.5·MaxFlowNum" ✓ | 成立（诚实声明） |
| `VLQSize = (15/2)·MaxFlowNum` 恒等 | 212 | `7.5·16=120`✓ `7.5·32=240`✓ `7.5·64=480`✓；M 档 `24 = 1.5·16`（不属该 invariant） | 成立（P/T2/T4）；M 档不受该式约束 ✓ |

---

## 参数站点普查表

`复写站点` 只列**在 §2 之外再次写出数值或公式**的位置；`一致` = 数值与 §2 相同。

| 参数 | §2 定义 | 复写站点 (file:line) | 数值是否一致 | 死/活 | 建议 |
|---|---|---|---|---|---|
| `VLQSize` | 184, 212 | VLQ:18, 19 | 120 / 24 ✓ | 活 | 保留 |
| `VSQSize` | 188, 213 | VSQ:25 | 128 / 32 ✓ | 活 | 保留 |
| `LRQSize` | 187, 211 | LRQ:24 | 120 / 24 ✓ | 活 | 保留 |
| `RARSize` | 185 | RAR:27 | 96 / 24 ✓ | 活 | 删 "16-bit" 修饰（见 `RarKeyW`） |
| `RAWSize` | 186 | RAW:29 | 56 / 12 ✓ | 活 | 删 "24-bit" 修饰 |
| `PSQSize` | 189, 209 | PSQ:29, 35 | 64 / 16 ✓ | 活 | 保留 |
| `ORBSize` | 190, 210 | PSQ:9, PSQ:29 | 16(P)/8(M) ✓ | 活 | 公式行只留一档基准；tier 名统一（F-01） |
| `PSQCredits` | 191 | Parent:125, PSQ:145, VLQ/VSQ 各 3–10 处 | `80`/`24` ✓ | 活 | "by construction" 论证改数值 sweep（F-02） |
| `NSQSize` | 192, 216 | Parent:220, 286, 295, 301 | `= MaxFlowNum = 16` ✓ | 活 | 保留 |
| `MergeBufferSize` | 193, 214 | MB:18, 247 | 16/8 ✓，但 MB:18 "16 XS-sized / 8 minimal" 与 tier 表 "VLEN↑ ⇒ 8" 三种读法 | 活 | tier 列改为 16 或删 "does not scale" 句（F-15） |
| `VStdEntries` | 194, 215 | StoreUnit:27, 179, 254 | 8 ✓ | 活 | 重新 sizing 基准（F-14） |
| `VecUopEntries` | 172, 195, 259（DELETED） | VectorLSQ:3, 31, 79, 216, 245, 255；LB-LoadUnit:110 语境 | 全部标 DELETED ✓ | 死（墓碑） | 保留一处墓碑即可 |
| `LsInstEntries` | 195, 197, 215 | VectorLSQ:3, 79, 216 | 公式一致，**无数值** | 活（不可求值） | §2.2 补 `VectorLsIqSize` 数值 + `/2` 推导（F-25） |
| `VectorLsIqSize` | 196 | VectorLSQ:3；`IQ_Block_Spec.md:52, 1290` | "Configurable" — 两侧都无值 | 活 | §2 要么登记数值要么删除该公式基准（F-25） |
| `MaxFlowNum` | 170, 207 | 13 文件共 106 处（Parent 10、LRQ 8、LQSupport 7、PSQ 7 …） | 一致（都写 `VLEN/8` 或引用） | 活 | 保留（唯一真正活的派生基准） |
| `VLENB` | 169, 208 | MB 11、PSQ 11、TB 8、VectorLSQ 7 | 与 `MaxFlowNum` **数值恒等**（16/16, 32/32, 64/64） | 活 | 二者合一或让 `VLENB := MaxFlowNum`（F-22） |
| `NsLsElemW` | 173, 265 | PSQ 1、StoreUnit 1、VectorLSQ 3、VLQ 1 | `5` ✓ | 活 | 保留 |
| `ElemIdxW` | 174 | VectorLSQ:90, 137 | 4 ✓ | **死**（§2 自认无消费者） | 删除（F-20） |
| `BankAddrW` | 175 | LoadUnit 1、MB 1、PSQ 4、StoreUnit 1、VectorLSQ 1 | 2（P/M）✓；T4=0 无人处理 | 活 | 改 `IdxW` 并加 `VLEN ≤ 512` 域或下限 1（F-11） |
| `BytePresentW` | 176 | PSQ:113, LQSupport:71, 170（"64"） | `64` ✓ | 活 | 由 `LineSize` 派生（F-17） |
| `ElemDataW` | 177 | MB/PSQ/TB/VectorLSQ 各 1 | 64 ✓ | 活 | 保留 |
| `ByteMaskW` | 178（SUPERSEDED） | LQSupport:71, 170；LRQ:266 | 全部为否定引用 ✓ | 死 | 保留墓碑 |
| `LQIdxW` / `LQIdW` | 130, 131 | VLQ:18, 29；RAR:22, 103, 107, 113, 115, 122, 184 | ✓ | 活 | 安全距离表述改正（F-04） |
| `LqIdxW`（非规范） | 161（L4 统一拼写） | Block:161, 775, 782；StoreSetCL 1；VLQ 1 | 拼写残留 | 死 | 全删（F-24） |
| `SQIdxW` / `VsIdxW` | 132, 133 | VSQ 8、StoreSetCL 4、Parent/PSQ/StoreUnit/LRQ/VLQ 各 1–3 | 同值 `IdxW(VSQSize)` | 活 | 合并为一（F-23） |
| `VSQIdW` | 134 | VSQ、StoreSetCL 4、VLQ 3、StoreUnit 1 | ✓ | 活 | `log2` 改 `IdxW` |
| `PsIdxW` / `OrbIdxW` | 135, 136 | **PSQ:35 复写 `PsIdxW = ceil(log2(PSQSize))`** | 值同 | 活 | 违反 §3:282 "no local `...IdxW = ceil(log2(...))` definition"，改为 `IdxW(...)` 引用（F-24） |
| `RarIdxW` / `RawIdxW` | 137, 138 | RAR:37、RAW:39（已声明"无本地定义"）✓ | ✓ | 活 | 保留 |
| `ReqTagW` | 143 | §3:282 复写公式；StoreUnit 8、LoadUnit 1、PSQ 1、RAW 1、TB:136 | 值一致，**idx 载荷宽度冲突** | 活 | 见 F-05 |
| `TlbHintW` / `TLBTxnN` | 144, 145 | PSQ 各 1 | ✓ | 活 | 补 in-flight 窗口约束（F-29） |
| `EpochW` | 146 | **无任何站点** | — | **死** | 给值或删除；`epoch` 字段现无宽度之家（F-20） |
| `MaxThreads` / `TidW` | 142, 147 | StoreSetCL:2, 1 | 1 / 0 ✓ | 活（退化） | 声明 `max(1, IdxW(N))`（F-12） |
| `ROBIdxW` | 139（not owned） | §2 以行号引 `StoreSetCL:30`（**实际为 `StoreSetCL:32`**） | 值在他块 | 活 | §2 改 §号锚点（F-33） |
| `SSID` / `SSIDW` | 140, 141 | §2 引 `StoreSetCL:30/:66`；实际 `StoreSetCL:32`（"Widths per Block §2"）、`:68`（`ssid[SSIDW]`）、`:26/:157/:201/:215/:238`（sizes 归 §2.2） | 6 / 64 ✓，但 **cross-ref 行号全部错位** | 活 | 改 §号锚点（F-33）；宽度之家留 §2.2 行 199 |
| `SSITEntries`/`LFSTEntries`/`StoreSetClearThreshold`/`strictResetPeriod` | 198–201 | StoreSetCL:12, 22, 26, 48, 68, 69, 71, 72, 106 | 全部一致 ✓ | 活 | 补 counter 位宽（F-27） |
| `LoadPorts`/`storeAddrPorts`/`storeDataPorts` | 225–227 | StoreUnit:27 复写数值 `2/2`、`1/1` | ✓ | 活 | 保留 |
| `LoadInsertPorts`/`StoreInsertPorts` | 228 | Parent:55, 125；VSQ:38, 292 | ✓（≤4） | 活 | 见 F-10 前提 |
| `DependentBroadcastWidth` | 229 | LRQ 1、Parent 1、StoreSetCL 5 | ✓ | 活 | 未与任何产生速率闭合（F-21） |
| `DcacheReadPorts` | 230 | 仅 §3.1:312（同文件） | — | **半死** | 与 `ResponseBufferDepth` 一起给关系式（F-21） |
| `DcacheWritePorts` | 231 | RAW:111、Parent、PSQ、StoreUnit、TB、VectorLSQ、StoreSetCL、VLQ | `K=1` ✓ | 活 | 保留 |
| `DTLBPorts` | 232, 271 | Parent:310、StoreUnit:302、Block:831、Block:719 | `= 7` ✓ | 活 | census 前提入 §2.3（F-30） |
| `ResponseBufferDepth` | 233, 271 | **0 个兄弟站点** | — | **死** | 删除或补 `≥ DcacheReadPorts × latency`（F-20） |
| `NumFUs_Mem` | 234 | **0 个兄弟站点** | — | **死** | 删除（F-20） |
| `VLoadPorts`/`VStoreAddrPorts`/`VStoreDataPorts` | 235–237 | VectorLSQ:25、StoreUnit:27、Parent、PSQ | `1/1/1` ✓ | 活 | 保留 |
| `FlowIssueRate` | 238 | 9 文件 20+ 处（含 RAW:111、LRQ:262、Parent:319） | `1` ✓ | 活 | 保留 |
| `free_width` | 239 | RAR、LRQ、LQSupport、VLQ、VSQ | `4` ✓ | 活 | 保留 |
| `alloc_width` | 238 内嵌（无独立行） | LQSupport:32, 37, 88, 124, 169, 174, 178；Parent:319 | `= MaxFlowNum` ✓ | 活 | 升为 §2.3 独立行（F-26） |
| `P0Slots`（RAW） | **§2 无行** | RAW:85, 111, 163, 167, 207 | `= MaxFlowNum + storeAddrPorts = 18 ≥ 11` ✓（该比较本身成立） | 活 | 补 §2.2 行（F-08） |
| `RarP0Slots`（RAR） | **§2 无行** | RAR:81, 113, 128 | 仅 `≥ LoadPorts = 3`，无值 | 活 | 补 §2.2 行并给值（F-08） |
| `iq_completion_port_width` | **§2 无行**（"value TBD"） | §3.1:315、Block:623、LRQ:231 | TBD | 活 | §2 给值（F-19） |
| 16-bit RAR key / 24-bit RAW key | **§2 无行** | Block:185, 186；RAR:5, 28, 77, 93, 140, 168；RAW:5, 30, 157；LQSupport:94, 104, 113, 157 | 各处一致但无家 | 活 | 建 `RarKeyW=16`、`RawKeyW=24`（F-16） |
| 64 B line / 4 K page | **§2 无行**（埋在公式与散文里） | Block:34, 35, 64, 97, 157, 176, 381, 567, 642, 658；RAR:18；LoadUnit:11, 119, 126, 131, 186, 262；LQSupport:11 | 一致（64/4K） | 活 | 建 `LineSizeB=64`、`PageShift=12`（F-17） |
| `num_w_delay = 1 / 2`、RAW P0–P3=3、RAR 2-cycle、XS `ColdDownCycles=16`/threshold 12 | **§2 无 latency 行** | RAR:5, 28, 77, 130；RAW:5, 30, 45, 83, 114, 132；LQSupport:94, 104；LRQ:210；Block:109, 267, 625 | 一致 | 活 | 建 §2.3 latency 小节（F-18） |
| `RollbackGroupSize = 8` | 153 | RAW:143（"no such constant in v2"） | ✓ 否定引用 | 死 | 保留墓碑 |
| `StoreQueueMultiple` | 273 | VSQ:9, 25（SUPERSEDED） | ✓ | 死 | 保留墓碑 |
| `commitWidth` / `CommitWidth` | 151 / 273 | **0 个兄弟站点** | 两种拼写、无值 | 死 | 合一 + 给值或删除（F-20） |

**死参数计数：7 个** —— `NumFUs_Mem`、`ResponseBufferDepth`、`ElemIdxW`、`EpochW`、`commitWidth`/`CommitWidth`（合算 2 条拼写）、外加墓碑类 `VecUopEntries`/`ByteMaskW`/`StoreQueueMultiple`/`RollbackGroupSize`（4 条，但均为**有意**墓碑，不计入问题）。真正需要清理的死参数为 **6 项**（`NumFUs_Mem`、`ResponseBufferDepth`、`ElemIdxW`、`EpochW`、`commitWidth`×2 拼写）。

---

## 逐条发现

### F-01. sweep assert 里 "scaled" 一名两义，使 ORB 的 `/4` 与 `/2` 公式互相否决
- 严重度: **Blocker**
- 类别: 数值复写冲突（同名两档、取值不同）
- 位置: `Block:182`（§2.2 列头 "Scaled-down (§2.4)"）、`Block:190`（"parity/scaled keep `PSQSize/4`"）、`Block:246`（§2.4 = `MinimalLsqV2Config`，`ORBSize=8 = PSQSize/2`）、`Block:259`（"`ORBSize = PSQSize/4` at the parity **and scaled** tiers"）、`Block:663`（§7：assert "`ORBSize == PSQSize/4` (16 parity) / `== PSQSize/2` (**8 scaled** — the §20 G-46 override）"）
- 证据:
  - 190: "minimal only; parity/**scaled** keep `PSQSize/4`"
  - 663: "`== PSQSize/2` (8 **scaled** — the §20 G-46 override)"
  - 182: 列头 "Scaled-down (§2.4)"，而 §2.4 即 Minimal
- 问题: 同一个词 "scaled" 在两条**规范性 sweep 语句**里分别指"非 Minimal 档"和"Minimal 档"，二者对 `ORBSize` 的公式恰好相反（`/4` vs `/2`）。按 663 写实现得到 M 档 `ORBSize=8`；按 190/259 写得到 `16/4=4`，进而 `PSQCredits=20 < 22` 违反 bundle 界（§7:618 记的正是 `20−22 = −2` overdraft）。
- 建议: §2 只允许一套档名：`parity` / `minimal(§2.4)` / `VLEN-tier(§2.2 tier 表)`。190、259、210 三处的 "parity/scaled"、"parity and scaled tiers" 全部改成 "parity and VLEN-tier"；663 的 "(8 scaled)" 改成 "(8 at `MinimalLsqV2Config`)"。`ORBSize` 的唯一数值之家保持 §2.2 行 190 + tier 行 210，§2.4/§7 只引用不重复公式。

### F-02. §2.6 "every tier satisfies it by construction" 的构造性证明代入 Minimal 档全线为假
- 严重度: **Blocker**
- 类别: 算术不成立
- 位置: `Block:254`（推理句）；基准数值 `Block:189, 190`（P：64/16）、`Block:246`（M：16/8）、`Block:260`
- 证据: 254: "**Every tier of §2.2's table satisfies it by construction** (`PSQSize = 4·MaxFlowNum` and `ORBSize = PSQSize/4` ⇒ `PSQCredits = 5·MaxFlowNum ≥ MaxFlowNum`"
- 问题: 实算（M 档，`MaxFlowNum=16` 不缩）：`PSQSize = 16 ≠ 4·16 = 64`；`ORBSize = 8 ≠ 16/4 = 4`；`PSQCredits = 24 ≠ 5·16 = 80`。三条前提在 §2.2 自己的 "Scaled-down(§2.4)" 列上全部 false。不等式结论本身侥幸成立（`24 ≥ 16`），但"by construction"这句被 §7 sweep 当成推理依据（663 也复写 "both satisfied"），实现若照抄推理就会在 retune 时漏检。
- 建议: 把 254 的推理降级为"P/T2/T4 三档 by construction；`MinimalLsqV2Config` 不满足 `PSQSize = 4·MaxFlowNum` 前提，须数值检查"，并在 §2.6 明确列出"M 档不参与 `5·MaxFlowNum` 这条构造式"。数值之家：`PSQSize`/`ORBSize` 留在 §2.2 行 189/190 + tier 行 209/210；`5·MaxFlowNum` 只作为 P/T2/T4 的推论出现一次。

### F-03. `PSQSize/MaxFlowNum = 4` 被宣称为 tier invariant，却被 §2.4 打破（比值 = 1）
- 严重度: Major
- 类别: 算术不成立（invariant 声明与注册配置矛盾）
- 位置: `Block:209`（"The parity ratio `PSQSize/MaxFlowNum = 4` is **the tier invariant**… if a future pass changes one, it changes the other"）、`Block:189`（P 64）、`Block:246`（M `PSQSize=16`）、`Block:210`（"16 ≥ 16, 32 ≥ 32, 64 ≥ 64"）
- 问题: 实算 M 档 `16/16 = 1`；`PSQ 有四分之一个…` 的 rationale（"four maximal uops deep"）在 M 档变成"恰好一个最大 uop 深"——一个 16-cflow vector store uop 就能占满整个 PSQ 物理阵列，`ORBSize=8` 成为唯一余量。§2.2 的列头把 M 档也叫 "Scaled-down" 并列在同一张表里，所以这不是"另一根轴"能豁免的。
- 建议: 209 改为 "the VLEN-tier invariant（不约束 §2.4 的 `MinimalLsqV2Config`）"，并在 M 档行（246）显式写出 `PSQSize/MaxFlowNum = 1` 及其后果（单 uop 占满 PSQ）。数值之家：比值规则留 §2.2 tier 行 209，M 档例外留 §2.4。

### F-04. `LQIdW` 的安全距离算式被写反：以分配数计，`2·VLQSize` 恒成立，`2^(m−1)=256` 才是需要换算的量
- 严重度: Major
- 类别: 算术不成立（正文判断与实算相反）
- 位置: `Block:131`（"Safe distance is `2^(m−1)`; the `2·VLQSize` form holds **only when VLQSize is a power of 2** (at VLQSize=120, `2^(m−1)=256 ≠ 240`)"）；同调复写 `RAR:160`（"the `lq_idx` compare still orders correctly across VLQ wraparound **up to `2^(m−1)`**"）；对照 `Block:134`（store 侧 `VSQIdW` 同款句式，VSQSize=128 为 2 幂故侥幸无误）
- 问题: 实算：id 构造成 `(era, slot)` 拼接，slot 在 `0..N−1` 递增、每满 `N` 次分配 era 进 1、id 进 `2^n`（n=`IdxW(N)`）。故 **`2^(m−1) = 2^(n+1) = 2·2^n` 个 id-unit ≡ `2·2^n · N / 2^n = 2N` 次分配**。P：`2^8 = 256 ≡ 256·120/128 = 240 = 2·120`；M：`2^6 = 64 ≡ 64·24/32 = 48 = 2·24`；T2：`512 ≡ 480`；T4：`1024 ≡ 960`。即 `2·VLQSize` 形式对**任意** N 成立，行内那句 caveat 恰好把结论说反；而把 256 直接当可用距离（RAR:160 的测试断言就是照 256 写的）会让实现多容忍 `256 − 240 = 16` 次分配，跨过 alias 点后 `is_before/is_after` 判定反向。此外 §2.6 **没有任何一条界约束 "被 RAR 持有的 `lq_idx` 的存活分配跨度"**（131 只给出动机，未给出数值前提）。
- 建议: 131 改写为 "safe distance = `2^(m−1)` **id-units** = `2·VLQSize` **allocations**（对非 2 幂尺寸亦成立，因为每 era 只推进 `2^IdxW(VLQSize)` 个 id 而只装 `VLQSize` 次分配）"；RAR:160 的断言基准从 `2^(m−1)` 改为 `2·VLQSize`。并在 §2.6 增补一条 `LQIdW` 存活跨度界（操作数：`flushAfter` store 的 dispatch→resolve 跨度上限），否则仍不可判。数值之家：§2 宽度行 131；新界入 §2.6。

### F-05. `ReqTagW` 的 `idx` 位宽比 load/store 侧实际要放的 id 少 2 位（age key vs slot index）
- 严重度: Blocker
- 类别: 算术不成立 / 宽度截断
- 位置: `Block:143`（`ReqTagW = IdxW(max(VLQSize,VSQSize)) + 2`，`+2` 已用于 `is_sq`/`is_frag1`）、`Block:130/131`（`lq_idx` 是 `LQIdW`-宽的 age key，slot 只是其低 `IdxW(VLQSize)` 位）、`Block:133/134`（VSQ 同构）、`Block:157`（M5："on a store `translate_req` … `idx` is **the VSQ id**"）、`StoreUnit:192, 317`（"SAME `idx` (= the VSQ id)"）、`LoadUnit:127`（"`idx=lq_idx`"）、`Block:282`（§3 notation 复写公式）
- 问题: 实算 P：`idx` 字段 = `IdxW(max(120,128)) = 7`，而 `LQIdW = IdxW(120)+2 = 9`、`VSQIdW = 9` ⇒ **差 2 位**；M：`idx` = `IdxW(max(24,32)) = 5` vs `LQIdW = 7` ⇒ 同样差 2 位；T2/T4 差 2 位（`8 vs 10`、`9 vs 11`）。`§20 G-29` 的重复请求测试（`Block:619`）要驱动 "two same-line cflows whose requests share the routing `idx`" 并断言两个独立响应——但如果哪个实现把 tag 的 `idx` 拿来和自己持有的 age key 比对，跨 era 的两个 entry 就会同码（128 个码里只用了 120 个，era 位丢失）。两种读法（`idx` = slot 7 位 / `idx` = age key 9 位）导致 `ReqTagW` 取 9 或 11 —— 实现结果不同。
- 建议: §2 宽度行 143 增补一句并锁定："`idx` 携 **slot index**（`VsIdxW`/`LQIdxW`），**不是** age key；任何消费者不得从 tag `idx` 推 age，age 归属一律由 off-tag `tlb_hint` 承担（G-11(i)/G-29）"。若反过来要 age，则 `ReqTagW = IdxW(max(VLQSize,VSQSize)) + 2(e) + 2(class) = 11` 必须整表改。删 `Block:282` 的公式复写（只留引用）。

### F-06. `lrq_idx` 是全集最高频的实体 id，却没有 §2 宽度行（one-width-home 自破）
- 严重度: Major
- 类别: 未登记常量 / 宽度无家
- 位置: 声明侧缺失——`Block:128–147` 宽度表含 `LQIdxW/SQIdxW/PsIdxW/OrbIdxW/RarIdxW/RawIdxW`，**无 `LrqIdxW`**；`Block:126`（"The one width home"）、`Block:149`、`Block:282`（"no `LSQv2_*` spec may carry a local `...IdxW = ceil(log2(...))` definition"）、`Block:678`（§7 sweep (c) "every `XIdxW` symbol used anywhere resolves to a row in §2"）。使用侧：`LRQ` 31 处、`LoadUnit` 23、`Parent` 10、`RAR` 10、`VectorLSQ`/`MB`/`VSQ`/`TB`/`PSQ`/`VLQ`；`Block:145` 只用 `TlbHintW = IdxW(LRQSize)` 间接出现。
- 问题: 全集 `*W` token 差集比对结果为空——不是因为都有家，而是因为 `LrqIdxW` **从未被造出来**，各 sibling 只能引用 `TlbHintW` 或本地推导；`lrq_idx` 被 `generation_alloc` 组合返回、被 `cflow_hint`/`tlb_hint`/`kill_cflow`/`lrq_reissue` 携带（`Block:308, 312, 315`、`LoadUnit:73, 78`），是至少 5 条接口上的字段。sweep (c) 因此是 vacuous pass。
- 建议: 在 §2 宽度表补一行 `LrqIdxW := IdxW(LRQSize)`（P=7 / M=5 / T2=8 / T4=9），并让 `TlbHintW` 的 load 侧**引用**它而不是重复公式；`Block:145` 相应去掉 `IdxW(LRQSize)` 复写。数值之家：§2 宽度表。

### F-07. `mb_index` 同样没有 §2 宽度行（MergeBuffer slot id）
- 严重度: Major
- 类别: 未登记常量 / 宽度无家
- 位置: 使用侧 `Block` 22 处（含 §3.5(d) `iq_dispatch_echo` 的 `mb_index` 字段、`ls_insts[]` 记录）、`VectorLSQ` 19、`MergeBuffer` 13、`LoadUnit` 11、`Parent` 11、`LRQ` 5、`TB` 5、`StoreUnit` 1；声明侧 §2 宽度表无 `MbIdxW`，§2.2 只有 `MergeBufferSize` 容量行（193）
- 问题: 该字段宽度只能是 `IdxW(MergeBufferSize)`（P=`IdxW(16)=4`、M=3、T2/T3=3），但 §2 从未登记，`MergeBufferSize` 变 8→16 时字段宽度变化无 assert；`F-06` 的 sweep (c) 同样罩不住它。
- 建议: §2 宽度表补 `MbIdxW := IdxW(MergeBufferSize)`；所有 `mb_index` 字段的接口行（§3.5(d)、`ls_insts[]` 记录）引用它。数值之家：§2 宽度表 + §2.2 行 193。

### F-08. `P0Slots` / `RarP0Slots` 被兄弟规范写作 "§2's"，但 §2 全卷 0 次出现
- 严重度: Major
- 类别: 不可求值的关键界 / 未登记常量
- 位置: §2 缺失（`grep -c P0Slots LSQv2_Block_Spec.md` = 0）；引用侧 `RAW:85`（"§2's `nuke_pipe.p0[]` array (`P0Slots = MaxFlowNum + storeAddrPorts`)"）、`RAW:111`（同调 + "§2's **`P0Slots`**"）、`RAW:163`（"the CAPACITY **§2's** `P0Slots` sizes"）、`RAW:167, 207`；`RAR:81`（"**`RarP0Slots ≥ LoadPorts`**"）、`RAR:113, 128`（时延式 `≤ N+1+RarP0Slots−1`）；违反 `Block:124`（"No `LSQv2_*` spec may define a local capacity/width constant"）
- 问题: 两处依赖：RAW 检测时延 `≤ N+3+P0Slots−1`，代入 `P0Slots = 16+2 = 18` ⇒ **`N+20`**（M 档同样 18，因 `MaxFlowNum` 不缩），而 `Block:267` 的 retire gate 只写 "≥ 3 cycles (RAW P0–P3)"；RAR 时延 `≤ N+1+RarP0Slots−1` 因 `RarP0Slots` 无值而**完全不可求值**（只有 `≥ LoadPorts = 3` 的下界）。
- 建议: §2.2 增 `P0Slots`（`MaxFlowNum + storeAddrPorts`，P=M=18）与 `RarP0Slots`（给具体值，建议 `LoadPorts`×2 或 `FlowIssueRate` 闭合后的最小值）两行；RAW:85/111/163 与 RAR:81 改为纯引用。数值之家：§2.2；删除 RAW/RAR 的公式复写。

### F-09. RAW P0 的"生产峰值 11/拍 vs 服务 1/拍"不闭合，且规范断言 "nothing is dropped" 却无 NACK/反压
- 严重度: Blocker
- 类别: 速率不匹配
- 位置: `RAW:111`（三站点 census 全式）、`RAW:85`（`P0Slots = 18 ≥ 11`）、`RAW:133`（时延）、`Block:267`（retire gate 依赖 `raw-check-complete`）；对照有反压的 `RAR:81`（"a pass whose query is staged parks at s3 … back-pressures the pipeline, so the arrival rate falls to the scan rate"）
- 问题: 实算（P 与 M 相同，因 §2.4 scales no port 且 `MaxFlowNum` 不缩）：site1 `storeAddrPorts+VStoreAddrPorts = 3`；site2 `DcacheWritePorts+storeAddrPorts+VStoreAddrPorts = 4`；site3 `storeAddrPorts+VStoreAddrPorts+1 = 4` ⇒ 峰值 **`3·(2+1)+1+1 = 11`**/拍，而 P1 是单寄存器 ⇒ 服务 **1**/拍，净 **+10/拍**（**11 倍**失配）。`P0Slots=18` 只在 2 拍内吸收（`18/10 ≈ 1.8`），此后无 free slot；RAW:111 的 "nothing is dropped" 前提失效且该端口无反压/NACK（`I5` 只限 call 数不限槽数）。漏 nuke ⇒ 违规 load 提交 = 读到陈旧内存。
- 建议: §2.3 增一条 `RawDetectRate`（服务率）并把它与三站点上界写成闭合式（`RawDetectRate ≥ 3·(storeAddrPorts+VStoreAddrPorts) + DcacheWritePorts + 1 = 11`），或给 `store_addr_writeback` 一个明确的 NACK/hold 规则并在 §2.6 登记其背压前提。同时把 `P0Slots` 从"容量优势"表述改为"吸收深度 = `P0Slots/(arrival − service)` 拍"。

### F-10. dispatch-bundle 界用 `VLoadPorts` 去论证 `StoreInsertPorts − 1`，是 non-sequitur；正确最坏值可能是 24
- 严重度: Major
- 类别: 算术不成立（界推导）
- 位置: `Block:255`（"`VLoadPorts = 1` caps the bundle at one vector uop … with `StoreInsertPorts − 1` of them beside it"）、`Block:618`、`Block:190/246`（"24 ≥ 22"）、`Parent:55`（`enq_alloc(… ≤ StoreInsertPorts)`）、`Parent:125`（"the true worst case is `MaxFlowNum + 2·(StoreInsertPorts−1)` because `VLoadPorts = 1` caps a bundle at one vector uop"）、`VectorLSQ:49`（`accept_vec_uop` 是独立 callee，来自 Dispatch router W1）、`Block:228`（insert 端口定义 "dispatch insert slots/cycle/thread"）、`Block:235`（`VLoadPorts` = "the shared vector-dispatch budget"）
- 问题: `VLoadPorts` 限制的是 **vector uop 的条数**，并不占用 `StoreInsertPorts` 的 4 个标量槽；§2.3 明写二者是不同预算（`Block:235` "the accept port and the cflow-generation path are separate budgets"）。若 vector store uop 的 VSQ entry 是走 `accept_vec_uop` 之外再单独 `enq_alloc`，则合法最坏 bundle = `MaxFlowNum + 2·StoreInsertPorts = 16 + 8 = **24**`，界应从 22 抬到 24；此时 M 档 `PSQCredits = 24` **恰好等于 24（零余量）**，而 §7:663 的 sweep assert 只查 `≥ 22`，会放过一个真实超支 2 credit 的配置。
- 建议: §2.6 二选一：(i) 在 255 明确登记"一个 dispatch bundle 内 store 侧总请求 ≤ `StoreInsertPorts`，vector store uop 计入其中一项"，则 22 成立并把 `VLoadPorts` 那句错引删掉；(ii) 否则把界改为 `MaxFlowNum + 2·StoreInsertPorts = 24`，并同步 §2.2/§2.4/§7 的 "24 ≥ 22" 叙述为 "24 ≥ 24（紧）"。数值之家：§2.6 一条式子；删除 190/246/618/663 的重复推导。

### F-11. `BankAddrW` 在 VLEN=512 档算出 0 bit，且公式用裸 `log2` 而非 `IdxW`，无域守护
- 严重度: Major
- 类别: 宽度退化为 0 / 未登记常量
- 位置: `Block:175`（`log2(64/VLENB)`，"2/1/0 bits at VLEN=128/256/512"）；消费者 `PSQ:113`（`bankaddr[BankAddrW]`）、`LoadUnit`/`StoreUnit`/`MB`/`VectorLSQ` 各 1
- 问题: 实算 `VLENB = VLEN/8` ⇒ T4：`log2(64/64) = log2(1) = 0` ⇒ **0 位字段**（`bankaddr[0]`），而 `Block:175` 把它当作"哪个 line 位置"的选择器并让 `bank_map` 逐字节携带；`VLENB > 64` 时该式给负数，§2 没有 `VLEN ≤ 512` 或 `BankAddrW ≥ 1` 的任何 assert（§2.6 的 config sweep 只 assert `MaxFlowNum`、`NsLsElemW`，见 F-33）。另外该式用裸 `log2`，与 149 行的 `IdxW := ceil(log2(N))` 记法不统一，非 2 幂 `64/VLENB` 时无定义。
- 建议: §2.1 行 175 改 `BankAddrW := max(1, IdxW(LineSizeB / VLENB))`（或明确 `T4` 档该字段整体删除并在 §3 声明），并在 §2.6 加 `VLEN ∈ {128,256,512}` 的域 assert。数值之家：§2.1 行 175 + §2.5/§2.6 的域约束。

### F-12. `TidW = IdxW(1) = 0` 位：§2 自认退化却仍让 `tid` 出现在每条接口 payload 上
- 严重度: Minor
- 类别: 宽度退化为 0
- 位置: `Block:142`（`TidW = IdxW(MaxThreads)`）、`Block:147`（"MaxThreads = 1 is what makes `TidW = IdxW(1) = 0` bits … harmless"）、`Block:126`；使用侧 `§3.1` 各行的 `(tid, …)`（`Block:295–317`）、`StoreSetCL` 的 `TidW` 1 处
- 问题: `IdxW(1) = ceil(log2 1) = 0`（实算）——所有 `tid` 字段是零宽；CL 模型里可当作"字段折叠"，但 `§3.1` 的 frozen v1 签名把 `tid=0` 作为**带值的实参**（`Block:305` "`tid=0`"），一个 0 位端口字段无法携带值 0 与非法值的区分；多配置（`MaxThreads>1`）时 §2 只说"must re-check"，未给 re-check 的 assert 式。
- 建议: §2 宽度行 142 改 `TidW := max(1, IdxW(MaxThreads))`，或在 147 明确 "v1 单线程下 `tid` 字段在接口层折叠为常量，不出现在端口位宽里"，并把"multi-thread 必须重算"写成 §2.6 的一条 assert（`TidW == IdxW(MaxThreads)`）。数值之家：§2 宽度行 142/147。

### F-13. `uopNum ≤ 8` 由 "3-bit 字段" 推出，算式对不上：3 bit 原值最大是 7
- 严重度: Blocker
- 类别: 算术不成立（未声明编码律）
- 位置: `Block:171`（"the `uopNum` field is **3 bits wide** with `maxSplitUopNum = 8`, so **no encoding can express more than 8 uops**"）、`Block:172`（"Valid **because the field cannot encode more than 8**"）、`Block:649`（§7 assert 复写同句）；下游依赖：`Block:193/194/214/215`（`MergeBufferSize`、`VStdEntries`）、`Block:258`
- 问题: 实算：3 bit 有 `2^3 = 8` 个码、原值最大 `2^3 − 1 = 7`。所以：(a) 若为原值计数，`uopNum = 8`（§2.1 明列为合法：`LMUL×2×(nf+1) = 8` 的 widening、8 段 `nf+1 = 8`）**根本无法编码**，与 "the largest legal decode output" 矛盾；(b) 若为 count−1 编码则 max=8 ✓ 但 §2 从未写；(c) 若为 log2 编码则 3 bit 多余且 max 可达 128，§2 结论失效。整个 `VStdEntries = 8` / `MergeBufferSize ≥ 8` 的"exact"论证架在这一步。
- 建议: §2.1 行 171/172 必须写死编码律（建议 `uopNum = (field_value + 1)` 或 `field = log2(uopNum)` 且 `maxSplitUopNum = 8`），并把 §7:649 的 assert 改为对该编码律的直接测试（`field=7 ⇒ uopNum=?`）。删除 §7 里的推理复写，只引用 §2.1。

### F-14. `VStdEntries = uopNum_max` 的 sizing 论证与 §2 自己用来删除 `VecUopEntries` 的理由逐字同类（per-instruction 常量 size 一张 per-uop 表）
- 严重度: Major
- 类别: 算术不成立（类别错误）
- 位置: `Block:171`（"`VStdEntries`/`MergeBufferSize` … sized off `uopNum_max = 8` … `VStdEntries = 8` covers **every instruction decode can legally emit** — it is exact for those tables"）、`Block:194`（"one entry per **in-flight vector store uop** in STD delivery"）、`Block:172`（承认 `VecUopEntries` 死于该错误）、`Block:195`（DELETED 理由）、`StoreUnit:254`（"key = `(vsq_id, uop_idx)`"）、`StoreUnit:179`；§2.6 **无** `VStdEntries` 约束
- 问题: `vstd[]` 按 `uop_id` 索引、容纳**所有在飞指令**的 uop；`uopNum_max = 8` 是**单条指令**的分裂因子。两条各 8-uop 的 vector store 指令同时在飞 ⇒ 需要 16 槽 > 8。§2 在 172/195 用完全同样的话（"they only read the same number"）删掉了 `VecUopEntries`，却把 `VStdEntries` 留在原论证里，并额外冠以 "it is exact"。且 §2.6 没给 `VStdEntries` 任何下界式，只有 §2.2 的 "= uopNum_max"。
- 建议: 要么按在飞 vector store uop 数（可引用 `ceil(VectorLsIqSize/uopNum_max)` 之类有据的量）重定 `VStdEntries`，要么删掉 "exact" 并把 §2.6 的界写成 `VStdEntries ≥ (同时在飞 vector store uop 上界)`；`MergeBufferSize ≥ uopNum_max` 同理（它有 `mb_free_count` admission 项兜住，降为 Minor）。数值之家：§2.2 行 194 + §2.6 新界。

### F-15. `MergeBufferSize` 在 tier 表里 16 → 8，同时 Rule 句写 "does not scale with VLEN"
- 严重度: Major
- 类别: 数值复写冲突
- 位置: `Block:193`（P 16 / M 8）、`Block:214`（tier 表：16 / "`uopNum_max` = 8 (floor)" / "`uopNum_max` = 8 (floor)"，Rule 句 "does **not** scale with VLEN (the floor is the binding constraint and stays binding)"）、`Block:219`（"tier values are **derived from those formulas**"）、`MB:18`（"Block §2: 16 XS-sized / 8 minimal; bound ≥ 8"）
- 问题: 若按 tier 公式，VLEN≥256 时该结构**缩小一半**（16→8），与同句 "does not scale with VLEN" 直接矛盾；`MB:18` 的第三种说法（16 XS / 8 minimal）也没提 VLEN 档。三个读法给出三个值：16（P 与所有档）、8（T2/T4）、按 `≥8` 自由调。
- 建议: 唯一之家 = §2.2 行 193；tier 行 214 改为"unchanged at 16（floor `≥ uopNum_max = 8` 不构成 binding）"，或保留 8 但把 Rule 句改成"scales **down** to the floor"。`MB:18` 删数值复写只留引用。

### F-16. RAR/RAW 的 CAM key 宽度（16-bit hash / 24-bit key）被 §2.2 的组织列写死，却没有 §2.1 宽度行
- 严重度: Major
- 类别: 未登记常量
- 位置: §2 缺行（§2.1 只有 `BytePresentW`/`BankAddrW`/`ElemDataW`；无 `RarKeyW`/`RawKeyW`，`grep` 全集也无这两个符号）；复写站点：`Block:185`（"**16-bit** hashed partial-PA CAM"）、`Block:186`（"**24-bit** partial-PA CAM"）、`RAR:5, 28, 77, 93, 140, 168`、`RAW:5, 30`、`LQSupport:94`（"→ **16 bits**"）、`LQSupport:104`（"→ **24 bits**"）、`LQSupport:113, 157`、`LQSupport:170`
- 问题: 16 与 24 是决定 CAM 误匹配率的几何宽度（`LQSupport:170` 甚至把它们做成测试断言），却在 §2 无家；违反 `Block:124` 与 `Block:126`。另外二者与 64B line/4K page 的关系（`RAR:140` "intentionally drops `paddr[5:0]`"）依赖未登记的 line size（F-17）与 paddr 宽度：24 + 6 = 30 ⇒ 隐含 30-bit PA 空间，同样无登记。
- 建议: §2.1 增 `RarKeyW = 16`、`RawKeyW = 24` 两行（含"partial PA 位段 = `paddr[RawKeyW+5:6]`"一类的推导式与 `PaddrW` 登记）；`Block:185/186` 的组织列改为符号引用；`LQSupport:94/104` 的裸数字改引用。数值之家：§2.1。

### F-17. `64 B` line 与 `4 K` page 是裸数字，被 `BankAddrW`/`BytePresentW` 两处各自复写
- 严重度: Major
- 类别: 未登记常量
- 位置: `Block:175`（`log2(**64**/VLENB)`）、`Block:176`（`BytePresentW = **64**`，"one bit per byte of the 64 B line"）、`Block:157`（"The trigger is the **64 B** LINE boundary, not a page boundary: a single cflow never crosses a **4 K** page (lines are **64 B**-aligned)"）、`Block:34, 35, 64, 97, 381, 567, 642, 658`；`RAR:18`；`LoadUnit:11, 119, 126, 131, 186, 262`；`LQSupport:11`
- 问题: 两个 64（一个在 `BankAddrW` 分母、一个是 `BytePresentW` 常量）是同一物理量（line size）的**两份复写**，改 line size 时不会同步；4 K page 完全无登记却承担 `§20 M5` 的"单 cflow 不跨页"论证前提。§2 无 `LineSizeB`/`PageShift`/`PaddrW` 任何行。
- 建议: §2.1 增 `LineSizeB = 64`（`BytePresentW := LineSizeB`、`BankAddrW := max(1, IdxW(LineSizeB/VLENB))`）与 `PageShift = 12`；§2.1/§2.2 的散文里所有 "64 B"/"4 K" 改符号引用。数值之家：§2.1。

### F-18. 检测/CAM 时延常量（`num_w_delay` 1/2、RAW P0–P3 = 3、RAR 2-cycle、XS `ColdDownCycles=16`/threshold 12）无 §2 之家，而 §2.6 的 retire gate 直接引用 "≥ 3 cycles"
- 严重度: Major
- 类别: 未登记常量 / 不可求值的关键界
- 位置: `Block:267`（"`raw-check-complete` only **≥ 3 cycles (RAW P0–P3)** after the cflow's fire"）、`Block:88`、`Block:57`、`Block:625`（"`num_w_delay = 2`"）、`Block:109`（"LRQ cooldown (**16c**) and special mode (**2048c**)"）、`RAW:5, 30, 45, 83, 114, 132`（`num_w_delay = 2`）、`RAW:69`（"3 cycles"）、`RAW:133`（`N+3` / `≤ N+3+P0Slots−1`）、`RAW:143`（XS `TotalSelectCycles = ceil(log2(RAWSize)/log2(8)) + 1`）、`RAR:5, 28, 77, 130`（`num_w_delay = 1`）、`RAR:161`（"2-cycle detect timing"）、`LRQ:210`（`ColdDownCycles=16`, threshold 12）
- 问题: §2.3 是 ports/rates 之家但没有 latency 小节；`Block:267` 用裸 "3 cycles" 作为**正确性 gate** 的操作数，`Block:656` 进一步把 "still in P0–P3" 当作不许 retire 的窗口。实算真实窗口：`3 + P0Slots − 1 = 3 + 18 − 1 = **20**` 拍（P/M 同）——与 §2 的 "≥ 3" 不矛盾（是下界），但"gate 何时可判"完全没有可 sweep 的数值。`RAWSize=56` 的 XS 式 `ceil(log2(56)/log2(8)) + 1 = ceil(6.14/3) + 1 = 3` 也说明 3 这个数字本来就该由参数导出而非硬写。
- 建议: §2.3 增 `RawCheckCycles := 3`（或 `= ceil(log2(RAWSize)/log2(RawGroupSize)) + 1`）、`RarDetectCycles := 2`、`CamWriteDelay(Rar=1, Raw=2)`、`LrqCooldown = 16`/`threshold 12` 的行；§2.6 的 gate 改写 `raw-check-complete ≥ RawCheckCycles + (P0Slots − 1)`。数值之家：§2.3 + §2.6。

### F-19. `iq_completion_port_width` "value TBD" 却是 kill 补偿排空率的除数；`kill_cflow` 一次点名 ≤ `LRQSize`
- 严重度: Major
- 类别: 不可求值 / 速率不匹配
- 位置: `Block:315`（"`vec[W]` … W = `iq_completion_port_width`, **parameter, value TBD**"；"one per killed LRQ entry, **at the IQ completion-port width per cycle**; the remainder is QUEUED, never dropped"；"`kill_cflow(tid, kills ≤ **LRQSize**)`"）、`Block:623`（测试 "naming **k > the IQ completion-port width** killed entries"）、`LRQ:231`；§2 无该参数行
- 问题: 实算 P：一次 kill 可点名 120 条，排空需 `120/W` 拍，W 无值 ⇒ 不可求值；"queued, never dropped" 的队列深度未登记（需要 ≥ 120 才能不背压，但 §2 无该常数）。M 档 `LRQSize=24` ⇒ `24/W`。这是全集单事件最大的一处未闭合产消比。
- 建议: §2.3 给 `IqCompletionPortWidth` 具体值（或引用 IQ 块并写死"LSQv2 读到的值"），§2.2 增 kill-compensation queue 深度 ≥ `LRQSize` 的行，§2.6 加 `kill_queue ≥ LRQSize` assert。数值之家：§2.3/§2.2。

### F-20. 死参数：`NumFUs_Mem`、`ResponseBufferDepth`、`ElemIdxW`、`EpochW`、`commitWidth`/`CommitWidth`
- 严重度: Minor
- 类别: 死参数
- 位置与命中数（对 15 文件统计，含 §2 自身）：
  - `NumFUs_Mem`（`Block:234`）——**1 处，即其定义行本身**；`grep -l` 兄弟文件 0。
  - `ResponseBufferDepth`（`Block:233`，§2.6 `Block:271` 仅 "≥ 1"）——兄弟文件 0；§3.1 的 response 行（`Block:308`）只写 "FIFO'd" 不引它。
  - `ElemIdxW`（`Block:174`，§2 自认 "Reserved: no LSQv2 normative consumer"）——仅 `VectorLSQ:90, 137` 提及。
  - `EpochW`（`Block:146`）——兄弟文件 0，而 `epoch` 是 `translate_req`/`translate_result` 两条 live 端口的字段（`Block:300, 311`），字段宽度实际无家。
  - `commitWidth`（`Block:151`）与 `CommitWidth`（`Block:273`）——同一外部参数两种拼写，兄弟文件 0 消费者，且 §3.1:303 把 retire 口写死 "1/cycle/thread"。
- 问题: 六条登记在"single source of every constant"里却无人使用；`ResponseBufferDepth` 尤其危险——见 F-21 的响应 FIFO 溢出。`EpochW` 是"有符号无值 + 无消费者"，但字段本身 live。
- 建议: 删 `NumFUs_Mem`（它只是 `3+2=5` 的一次性算式）与 `ElemIdxW`；`ResponseBufferDepth` 要么删除要么按 F-21 补约束；`EpochW` 必须给值并把 `Block:300/311` 的 `epoch` 字段宽度改为引用；`commitWidth`/`CommitWidth` 统一拼写，并把值归属 Commit §7 之外在此登记"LSQv2 读到的档位"。

### F-21. D-Cache 响应侧无闭合：`DcacheReadPorts = 3`/cycle × 往返 L 与 `ResponseBufferDepth = 3` 仅在 `L ≤ 1` 时成立
- 严重度: Major
- 类别: 速率不匹配
- 位置: `Block:230`（`DcacheReadPorts` 3）、`Block:233`（`ResponseBufferDepth` 3）、`Block:271`（"`ResponseBufferDepth ≥ 1`"）、`Block:312`（"`≤ DcacheReadPorts`/cycle"）、`Block:308`（"≥ port width, **FIFO'd**"）、`Block:300`（同调）
- 问题: 实算：在飞响应 = `DcacheReadPorts × L = 3L`；`3L ≤ 3 ⇒ L ≤ 1`。§2 无 `DcacheLatency` 行、无 `ResponseBufferDepth ≥ DcacheReadPorts × latency` 的 assert，且该深度**零消费者**（F-20）⇒ 唯一约束 "≥ 1" 永真、不构成守护。响应溢出规则（NACK/drop/hold）在 §2 也不存在，而 `VLQ:64/190`、`Block:308` 又要求晚到响应能按 `cflow_hint` 被匹配或丢弃——"drop" 只在 kill 语境被授权。
- 建议: §2.6 增 `ResponseBufferDepth ≥ DcacheReadPorts × DcacheRespLatency`（并把 `DcacheRespLatency` 入 §2.3 的 latency 小节，与 F-18 同批）；或明确"在飞 read 由 LRQ 的 per-cflow slot 天然限制到 `LRQSize`"并把 `ResponseBufferDepth` 重定义为该 FIFO 的真实深度。数值之家：§2.3（端口+时延）、§2.6（不等式）。

### F-22. `VLENB` 与 `MaxFlowNum` 是同一个公式、同一个数值的两个参数名
- 严重度: Minor
- 类别: 同一含义两个参数名并存（应合并）
- 位置: `Block:169`（`VLENB = VLEN/8`）、`Block:170`（`MaxFlowNum = VLEN/8`）、`Block:207`（tier 行 16/32/64）、`Block:208`（tier 行 16/32/64 —— **两行数值完全相同**）
- 问题: 语义不同（bytes-per-chunk/bank 数 vs 每-uop flow 上限），但两行 tier 值恒等、公式恒等，§2.6 只对 `MaxFlowNum == VLEN/8` 立 assert（`Block:265`），`VLENB` 无任何 assert，tier 表要维护两遍同一列。
- 建议: 保留两个符号（语义确实不同）但把 169 改成 `VLENB := MaxFlowNum`（单向定义），并在 `Block:265` 的 assert 里加 `VLENB == MaxFlowNum`。数值之家：§2.1 行 170。

### F-23. `SQIdxW` 与 `VsIdxW` 两个符号同一个值，§2 自己写了 "spelling unified" 却两行并存
- 严重度: Minor
- 类别: 同一含义两个参数名并存（应合并）
- 位置: `Block:132`（`SQIdxW = IdxW(VSQSize)`）、`Block:133`（`VsIdxW = IdxW(VSQSize)`，"same width as `SQIdxW` … sub-block specs saying `VsIdxW` mean this row"）；使用侧 `VsIdxW` 8 文件、`SQIdxW` 仅 LoadUnit/StoreSetCL 各 1
- 问题: 15 文件里 `VsIdxW` 有 49 处、`SQIdxW` 只 7 处，§2 却保留两行同公式定义；§7 sweep (c) 的"declared 集合 == used 集合"因此永远需要两行。
- 建议: 删 `Block:132` 行，把 `SQIdxW` 作为 133 行的历史别名（tombstone 一句）。数值之家：§2 宽度表 133。

### F-24. 拼写/记法残留：`LqIdxW`、`log2` vs `IdxW`、兄弟规范里复写的 `ceil(log2(...))` 定义（违反 §3:282 禁令）
- 严重度: Minor
- 类别: 数值复写冲突（记法） / Editorial
- 位置: `Block:161`（L4：`LQIdxW` 为规范拼写）、`Block:775/782`（承认残留）；残留 `LqIdxW`：`Block:161, 775, 782`、`StoreSetCL` 1 处、`VLQ` 1 处；`SsIdxW`（不存在的符号）：`Block:140`；`NumLsElemW`（历史名）：`Block:173`。**复写定义**：`PSQ:35`（"Widths per Block §2: `PsIdxW = ceil(log2(PSQSize))`, `OrbIdxW = ceil(log2(ORBSize))`, `BytePresentW = 64`"）、`VectorLSQ:35`（"`NsLsElemW = ceil(log2(MaxFlowNum))+1`"）——两条都带 "per Block §2" 前缀，但字面形式正是 `Block:282` 禁止的 "local `...IdxW = ceil(log2(...))` definition"。§2 内部也混用：`Block:134`（`log2(VSQSize)`）、`Block:175`（`log2`）、`Block:173/174`（`ceil(log2(...))`）、`Block:265`（assert 里 `ceil(log2(MaxFlowNum))`），而基准记法是 149 的 `IdxW`。
- 问题: 对非 2 幂尺寸（`VSQSize` 若 retune、`64/VLENB`）裸 `log2` 无定义，`IdxW` 有定义；两者混写会让实现选错。RAR:37/RAW:39 已按 L7 清理，PSQ/VectorLSQ 未清理。
- 建议: §2 内 134/173/174/175/265 全部改用 `IdxW`；`PSQ:35`、`VectorLSQ:35` 改成 "`PsIdxW`/`OrbIdxW`/`NsLsElemW` 见 Block §2"（不写公式）；§7 sweep (c) 增加一条 grep："兄弟文件里 `IdxW *= *ceil` 命中数 = 0"。数值之家：§2 宽度表 + §2.1。

### F-25. `LsInstEntries = ceil((VectorLsIqSize + NSQSize)/2)` 不可求值且 `/2` 无推导
- 严重度: Major
- 类别: 不可求值
- 位置: `Block:195, 196, 197, 215, 246, 259, 261, 608, 663, 731`；`VectorLSQ:3, 79, 216`；`IQ_Block_Spec.md:52, 1290`（"Configurable"，无数值）
- 问题: 实算能做的一半：`NSQSize = MaxFlowNum = 16` ⇒ `LsInstEntries = ceil((VectorLsIqSize + 16)/2)`，`VectorLsIqSize` 未知 ⇒ 深度未知；`ls_insts_free` 的 `remaining = depth − popcount(valid) ≥ 1` 因此无法 sweep，而 §7:663 却把它列为"asserted in both configs"。此外 `/2` 与"在飞 vector **instruction** 数"的关系没有任何推导：若每条指令平均 1 个 uop（scalar-shaped vector uop 合法），在飞指令数就等于在飞 uop 数 = `VectorLsIqSize`，此时 `ceil((V + 16)/2) < V`（例 `V = 32`：`ceil(48/2) = 24 < 32`）⇒ gate 会常态化 stall dispatch；§2 只说"stall bound, never a capacity proof"，没有给出 `V` 的合法域使二者匹配。
- 建议: §2.2 行 196 登记 `VectorLsIqSize` 的实际档位值（或明确"配置必须声明，且 §2.6 加 `LsInstEntries` 的数值 assert 前置条件"），行 197 给出 `/2` 的推导（假设"每指令平均 ≥ 2 uop 在飞"就要写明并给出该假设被违反时的后果）。数值之家：§2.2 行 196/197 + §2.6 行 261。

### F-26. `VSQSize/VLQSize ≥ their ROB share`、`VSQSize > max surviving dispatch-to-dealloc span` 三条正确性界无操作数；`alloc_width` 无独立 §2.3 行
- 严重度: Major
- 类别: 不可求值 / 未登记常量
- 位置: `Block:263`（"≥ their ROB share (**unchanged**）"——"unchanged" 而非"undefined"）、`Block:213`（I19 环距界）、`Block:660`（"every surviving reference's dispatch-to-dealloc span < `VSQSize`"）、`Block:131`（同一存活跨度用于 load 侧）、`Block:238`（`alloc_width = MaxFlowNum` 只出现在 `FlowIssueRate` 行散文里，无独立行）；使用侧 `LQSupport:32, 37, 88, 124, 169, 174, 178`、`Parent:319`、`LRQ:262`、`VSQ:9, 320`
- 问题: 三条界都是 correctness-adjacent（I19 直接决定 sign-of-subtraction 是否可信），但在 §2 不可判定 ⇒ §7 sweep 无法执行，gate 不可判定。`alloc_width` 被 §2.6/LQSupport 当作与 `free_width` 对偶的机制参数使用（8 处），却没有 §2.3 行，违背 `Block:126` 的"§2.3 the ports"之家声明。
- 建议: §2.2/§2.6 把 "ROB share" 定义为可算的量（例 `ceil(ROBSize × load 比例上界)` 或直接 `ROBSize`），并给 `MaxSurvivingSpan` 一个登记值或明确"由 `VSQSize`/`VLQSize` 的档位反推并 assert"；§2.3 增 `alloc_width := MaxFlowNum` 独立行（与 `free_width` 并列）。数值之家：§2.3 + §2.6。

### F-27. StoreSet period 只做 `< 2^32` assert，counter 位宽与 decay 闭合未登记
- 严重度: Minor
- 类别: 未登记常量
- 位置: `Block:200, 201, 262`；`StoreSetCL:71, 72, 106`
- 问题: 实算：`StoreSetClearThreshold = 250000` 需 `ceil(log2(250001)) = 18` bit、`strictResetPeriod = 8192` 需 `ceil(log2(8193)) = 14` bit，§2 未登记任何 counter 宽度（只断 `< 2^32`，永真）。decay 闭合只能靠 `alloc_store` ≤ `StoreInsertPorts = 4`/cycle 推出"最迟 `8192/4 = 2048` 拍内全清"，这条式子在 §2 里不存在。
- 建议: §2.2 两行补 `counter width = IdxW(threshold+1)`，§2.6 增 `strictResetPeriod ≤ 2^32 ∧ clearCounterW == IdxW(StoreSetClearThreshold + 1)` 并把 2048 拍的推导写明（或删除该永真 assert）。数值之家：§2.2 行 200/201 + §2.6 行 262。

### F-28. Minimal 档 `PSQSize = NSQSize = MaxFlowNum = 16`：一个最大 vector store uop 即可占满整个 PSQ，NSQ 只能再 park 一个 uop
- 严重度: Major
- 类别: 算术不成立（组合导致的容量塌缩）
- 位置: `Block:189`（`PSQSize` 16）、`Block:192`（`NSQSize` 16 = `MaxFlowNum`）、`Block:246`（M 档全表）、`Block:209`（"four maximal uops deep" rationale）、`Block:254`（"NO instruction-level PSQ constraint exists"）、`Parent:125`（NSQ park/promote 同余额）
- 问题: 实算：M 档单 uop 峰值占用 `psLsElem ≤ MaxFlowNum = 16 = PSQSize`（100% 物理阵列）；此时 `ORBSize = 8` 是唯一 pre-STA 空间，而 bundle 里 3 个标量 store 的 `psLsElem`（cross-line 时 2 each = 6）也要落进 ORB ⇒ 需要 `6 ≤ 8` ✓ 但 `ORBSize ≥ bundle − PSQSize` 这条界从未写在 §2（F-10 的 24 版本下恰好 8 = 8，零余量）。第二条 vector store uop 无处 park（NSQ 深度按"一个最大 uop"设计）⇒ dispatch 在该档被单 uop 串行化。§2 的"no instruction-level constraint"结论在 M 档实际上是靠这个串行化达成的，应写明而非留白。
- 建议: §2.6 增一条 `ORBSize ≥ (bundle worst) − PSQSize`（P: 6？实算 P `22−64 < 0 ⇒ 0` ✓；M: `24−16 = 8 = ORBSize`）并把 M 档标为"零余量档，任何再缩 `ORBSize` 非法"。数值之家：§2.6。

### F-29. `TLBTxnN`/DTLB 在飞量只有值没有界：`16/4 = 4 拍`、identity 空间 `120 + 16 = 136` 均未被登记为约束
- 严重度: Minor
- 类别: 不可求值 / 未登记常量
- 位置: `Block:144`（"full ⇒ the requester schedules a RETRY"）、`Block:143`（DTLB 以 `(is_sq, tlb_hint)` 索引）、`Block:145`（load hint = `IdxW(LRQSize)` ⇒ ≤ 120 个码；store hint 16）、`Block:232`（census 7）、`PSQ` 1 处
- 问题: 实算：store 侧每拍最多 `storeAddrPorts + VStoreAddrPorts + 1 = 4` 条 `translate_req` ⇒ 16-slot 表在响应往返 `> 4` 拍时必满（只能靠 RETRY）；DTLB 需容纳的 identity 组合上界 = load `LRQSize = 120` + store `16` = **136**，这个由 §2 参数直接算出的量在 §2 和 DTLB 侧都没出现。
- 建议: §2.6 增 `2^TLBTxnN ≥ (storeAddrPorts + VStoreAddrPorts + 1) × DtlbRespLatency`（与 F-18/F-21 的 latency 小节共用操作数），并在 §2.3 `DTLBPorts` 行注明"在飞 identity 上界 `IdxW` 空间 = `LRQSize + 2^TLBTxnN` 由 DTLBProbeCL 承担"。数值之家：§2.3/§2.6。

### F-30. `DTLBPorts = 7` 的 census 依赖"每 instance 每拍一个 pass"与"cross-line 两拍"两条律，而这两条律不在 §2.3
- 严重度: Major
- 类别: 速率不匹配（界不可判）
- 位置: `Block:232`（"A legal cycle never presents more than 7"）、`Block:157`（"the two translates of a cross-line store are **cross-cycle**, not same-cycle"）、`LoadUnit:38`（"one pipeline instance, **one pass**"）、`LoadUnit:40`（"a line-crossing head marks high-side-pending"）、`LoadUnit:41`（"high-side (frag1) **injected to s0**"）
- 问题: 实算：census 的 `3+2+1+1 = 7` 成立**仅**当每个 load instance 每拍至多一条 `translate_req`；而 cross-line load 的高侧在 s1 被注回 s0，若 s0 的源仲裁允许"新高侧 + 老高侧"同拍发出，load 侧上界变 `3 × 2 = 6` ⇒ 总 `6 + 2 + 1 + 1 = **10** > 7`（超出 43%）。这条"census 闭合的前提"（one-pass 仲裁 + 高侧必属不同拍）在 §2.3 完全没写，只在 LoadUnit §1.0 存在；§2 却宣称 "A legal cycle never presents more than 7"。
- 建议: §2.3 行 232 增一句"load 侧贡献受 `LoadUnit` s0 单-pass 仲裁约束，故每 instance 每拍 ≤ 1 条 `translate_req`；cross-line 的两 pass 必属相邻不同拍"，并把该律的 assert 落到 §2.6（`DTLBPorts ≥ LoadPorts×(cross-line 同拍系数) + …` 系数取 1）。数值之家：§2.3 行 232 + §2.6 行 271。

### F-31. §2.6 的 sweep 只 assert 两条几何式，`VLENB`/`BankAddrW`/`BytePresentW`/`ElemIdxW`/`ReqTagW`/各 `*IdxW` 全部无守护
- 严重度: Minor
- 类别: 不可求值 / 覆盖缺口
- 位置: `Block:254–274`（16 条 bullet）与 `Block:265`（仅 `MaxFlowNum == VLEN/8`、`NsLsElemW == ceil(log2(MaxFlowNum))+1`）；对照 §2.1 的 12 行派生量、§2 宽度表的 19 行
- 问题: 本单元实算的 20 项宽度里，只有 2 项有 config-sweep assert；`BankAddrW` 在 T4 算出 0（F-11）、`ReqTagW` 与 age key 差 2（F-05）、`TidW = 0`（F-12）都不会被 §7 的任何 sweep 捕获。§7:678 的 sweep (c) 只管"符号有没有家"，不管"值算得对不对"。
- 建议: §2.6 增一条"派生宽度完备性 assert"：`VLENB == MaxFlowNum ∧ BankAddrW == IdxW(LineSizeB/VLENB) ∧ BytePresentW == LineSizeB ∧ ReqTagW == IdxW(max(VLQSize,VSQSize)) + 2 ∧ ∀X: XIdxW == IdxW(X.Size) ∧ IdxW(X.Size) ≥ 1`，并把 `X.Size` 非 2 幂的档显式列出。数值之家：§2.6。

### F-32. §2 表格内 `IdxW` 定义出现在使用之后，且 `IdxW(0)`/`IdxW(1)` 边界未定义
- 严重度: Editorial
- 类别: 格式 / 可求值性
- 位置: `Block:128–147`（表格大量使用 `IdxW(…)`）晚于 `Block:149`（`IdxW(N) := ceil(log2(N))`）；`Block:147` 依赖 `IdxW(1) = 0`
- 问题: `ceil(log2(1)) = 0` ✓ 与 147 的自述一致，但 `N = 0`（例如某档 `ORBSize = PSQSize/4` 在 `PSQSize < 4` 时整除为 0）未定义：`IdxW(0) = ceil(−inf)`。§2 没有"`Size ≥ 2`"的下界 assert（只有 RAR/RAW 的 `≥ 2`）。
- 建议: 把 `IdxW` 定义上移到 §2 宽度表之前（126 行后），并在 §2.6 加 `∀queue Size ≥ 2`（`ORBSize` 尤需，因它由整除导出）。

### F-33. §2 的 "citation-debt closure" 指向兄弟文件的错行（`StoreSetCL:30`/`:66` 实为 :32/:68）
- 严重度: Minor
- 类别: 数值复写冲突（cross-ref 失效）/ Editorial
- 位置: `Block:139`（"`StoreSetCL:30` cites 'Widths per Block §2'"）、`Block:140`（"`StoreSetCL:30/§1.2`"、再引 "`StoreSetCL:30`"）、`Block:141`（"`StoreSetCL:66` uses `SSIDW` for the `ssit` field width"）、`Block:198/199`（"Spec home: StoreSetCL §1.2/§3.1"）；实际站点：`StoreSetCL:32`（"Widths per Block §2 (`VSQIdW` …)"）、`StoreSetCL:68`（"`state_ssit[SSITEntries]` | FF array `{valid, ssid[SSIDW], strict}`"），而 `StoreSetCL:30` 现在是 `## 1. Interfaces` 标题行、`StoreSetCL:66` 是表头行
- 问题: §2 用**行号**（而非 §号）锚定兄弟规范，且三处引用全部错位 2 行。§2 自称"single source of every constant"并把这些行称为 "citation-debt closure"（139/140/141），行号失效使该 closure 无法机械复核；兄弟文件重排后必然继续漂移。
- 建议: §2 一律改用 §号锚点（`StoreSetCL §1.1 widths 行` / `§2 的 `state_ssit` 行`），删除所有 `文件:行号` 形式的复写；`SSID`/`SSIDW` 的数值之家仍是 §2.2 行 199 + §2 宽度行 140/141，宽度侧只留引用。

---

## 结论摘要（供主 agent）

* **抽到**：§2 参数/配置条目 68 个（宽度 18 + §2.1 12 + §2.2 17 + tier 表 11 + §2.3 17 + §2.5 1 + note 3），§2.6/正文不等式与等式 38 条，另捕获 5 个"声称归 §2 却缺席"的隐含参数。
* **实算**：54 项完成代入（4 档配置）；**不可求值 10 项**（`EpochW`、`VectorLsIqSize`/`LsInstEntries`、`RarP0Slots`、`iq_completion_port_width`、ROB share ×2、I19 span、D-Cache 往返、DTLB 往返、`commitWidth`）。
* **算术不成立清单（参数名 + 两个值 + 被违反的界）**：
  1. `PSQCredits = 5·MaxFlowNum` 构造式：P 80=80 ✓ / **M 24 vs 80 ✗**（§2.6 声称"every tier by construction"）；同时 `PSQSize = 4·MaxFlowNum`：P 64 ✓ / **M 16 vs 64 ✗**（tier invariant 比值 4 → 实为 1）。
  2. `ORBSize` tier 名两义：P/T-tier `/4` vs **M `/2`**；同词 "scaled" 在 `Block:190/259` 与 `Block:663/182` 取值相反（`4` vs `8`）。
  3. `LQIdW` 安全距离：§2 写 `2^(m−1)=256`（并断 `2·VLQSize` 只在 2 幂成立），实算 **256 id-unit ≡ 240 分配 = 2·120**（M：64 ≡ 48）。
  4. `ReqTagW` 的 `idx`：`7`(P)/`5`(M) 位 vs load/store 侧 id 实为 `9`/`7` 位 ⇒ 截 2 位（若按 age 读需 `ReqTagW=11`）。
  5. `uopNum ≤ 8` 出自"3-bit 字段"：3 bit 原值最大 **7** ⇒ `uopNum=8` 不可编码（`VStdEntries`/`MB ≥ 8` 的基准失效）。
  6. `BankAddrW` 在 VLEN=512 档 = **0 bit**（`log2(64/64)=0`）。
  7. `TidW = IdxW(1) = **0 bit**`。
  8. `VStdEntries = uopNum_max = 8` "exact"：per-instruction 常量 size per-uop 表，与 §2 删 `VecUopEntries` 的理由同类（两指令同时在飞需 16 > 8）。
  9. `MergeBufferSize`：§2.2 parity **16** vs tier 表 T2/T4 **8**，而同句声明"does not scale with VLEN"。
  10. RAW 速率：合法峰值 **11/拍** vs 服务 **1/拍**（11 倍，净 +10/拍，`P0Slots=18` 仅 2 拍吸收，无 NACK/反压，"nothing is dropped" 失效）。
  11. bundle 界：推导 `22` 的前提引用错端口，可能应为 `MaxFlowNum + 2·StoreInsertPorts = **24**`（M 档池恰好 24，零余量）。
  12. D-Cache 响应：`3 × L ≤ 3 ⇒ L ≤ 1` 才能闭合，`ResponseBufferDepth` 零消费者且 assert 永真。
  13. `DTLBPorts = 7` 仅在"one instance one pass/cycle"下成立；若 cross-line 两 pass 同拍则上界 **10 > 7**（+43%）。
* **未登记裸常量摘要**：`16-bit` RAR hash、`24-bit` RAW key（§2.2:185/186 + 15 处）、`64 B` line（10+ 处、两处独立复写）、`4 K` page、`num_w_delay = 1/2`、RAW `P0–P3 = 3 cycles`、RAR `2-cycle`、XS `ColdDownCycles=16`/threshold 12/`2048c`、`TotalSelectCycles` 式、`iq_completion_port_width = TBD`、`alloc_width`（8 处）、`P0Slots`/`RarP0Slots`（被写作 "§2's"）、counter 位宽（13/14/18 bit）、隐含 `30-bit PA`（24+6）、`136`（DTLB identity 上界）、`8 B NC 窗口`、`RollbackGroupSize=8`（有意墓碑）。
* **死参数 6 项**：`NumFUs_Mem`（全集仅自身定义行）、`ResponseBufferDepth`、`ElemIdxW`（§2 自认无消费者）、`EpochW`（无值+无消费者，而 `epoch` 字段 live）、`commitWidth` 与 `CommitWidth`（拼写二式、零消费者）。另有 4 项有意墓碑（`VecUopEntries`/`ByteMaskW`/`StoreQueueMultiple`/`RollbackGroupSize`），不计入问题。
* **发现总数**：33 条（Blocker 5 / Major 18 / Minor 9 / Editorial 1）。
* 报告绝对路径：`/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/reviews/_lsqv2_independent_2026-10-19/units/X3b-parameter-arithmetic.md`
