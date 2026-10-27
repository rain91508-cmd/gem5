# X1 — 跨文件接口闭合性（interface closure）审计

评审对象：`src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md`（15 文件，2.1 MB）
审计轴线：每条端口/信号/方法/回路边 —— 契约层定义 ↔ 调用点使用 ↔ 实现层机制 三点是否闭合；方向/时序/位宽/速率/字段序在各书写处是否一致。
基准格式：`_TEMPLATE_CL_Block_Spec.md`（Appendix B.2 传输分类、B.3 命名约定）。

---

## 方法与覆盖率

**取样方式（未逐文件通读）**

1. 行号定位三处接口总表后整段 Read：
   - `LSQv2_Block_Spec.md` §2.3 Ports（221–242）、§2.6 约束（252–275）、§3 External Interface Contract（278–446）；
   - `LSQv2_LSQParentCL_SubBlock_Spec.md` §1 Interfaces（24–117，含 §1.2a read mesh 12 行、§1.2b W 表 38 行、§1.3 输出 13 项）与 §3.1–§3.7（118–237）；
   - 14 个子块的 §1 Interfaces 表首列/调用方列/位宽列/时序列（用 `awk -F'|'` 抽列，不读全文）。
2. 对 **52 个** 端口/方法名做全 15 文件的 count 级站点普查（`grep -oi | wc -l` per file），再对 **46 条边**做 `grep -n` 站点级普查，取得"定义处+调用处+实现处"完整行号。
3. 仅在需要判定漂移时 Read 站点邻域 ≤20 行。

**覆盖到的表**：Block §2.3 / §2.6 / §3.1（28 行、32 个端口名）/ §3.5(a)(b)(c)(d)（含 `VecLSQUop` 16 字段）/ §3.6（3 个命名 free interface + 11 个 publication datum）/ §7 抽样（G-12/13/14/16/17/19/24）/ §8；Parent §1.1 / §1.2a / §1.2b（W1a–W25 全 38 行逐行核对，行数与 "the table holds 38 rows" 自述一致）/ §1.3 / §2 / §3.2 fan-out 表（13 行）/ §3.4 publication 表（12 行）；14 个子块 §1 全部行（含各自 §1.0 contract 表、§1.1 callee、§1.2 output、§1.3 read）。

**未能覆盖（决定总报告可信区间）**

- 子块 §2–§8 的散文正文（仅读被 §3/§1 交叉引用命中的行，如 RAW §3.3、PSQ §1.2/§3.0、LRQ §4）。因此"实现层机制"一列的证据强度不 Uniform：凡机制只在 §2/§3 散文里出现、而 §1 表未登记的边，本单元可能误判为"未闭合"。反向（误判闭合）风险低。
- LSQ 边界的**对侧**不在 15 文件内，只抽查了 `DTLBProbeCL_SubBlock_Spec.md` §1.1/1.4/1.5/1.6 与 `IQ_Block_Spec.md:427`。故 `commit_loads/commit_stores`←Commit/ROB、`lsq_execute_resp`/`sb_setReg`→WriteBack/Scoreboard、`fu_*`/`iq_dispatch_echo`→IQ、`dcache_*`→TB/D-Cache、`bc_contribution`→IEW 这些边，本单元只审到 LSQ 侧端口层，**对侧签名/速率一致性未判定**。
- 未打开 `docs/reviews/**`、`status.md`、`session_log.md`、`superpowers/plans/**`、`pymtl3/**`；未修改任何规范文件。

---

## 主表（仅列有问题的边 + 3 条代表性正例）

| 端口/信号 | 定义处(file:line §x) | 方向 | 传输类型 | 时序 | 位宽/字段 | 调用处(站点数) | 实现/机制处 | 闭合判定 |
|---|---|---|---|---|---|---|---|---|
| `ic_squash` → W13 fan-out | Block:305,588 §3.1/§6.6；Parent:30,135,151–163 §1.1/§3.2 | in | CalleeIfcCL | mark 一拍 | 冻结 3 参 vs fan-out 需 4 量 | 11 子块 callee 行（VLQ:39 VSQ:40 PSQ:47 RAR:46 RAW:48 LRQ:45 MB:53 VectorLSQ:52 StoreSet:51 LoadUnit:35 StoreUnit:34）；TB:105 | Parent §3.2 全表 | **不闭合 Blocker**（vsq_snap / include_inst 无 ingress） |
| `snoop_inv` → RAR `release` | Block:319,333 §3.1/§3.2；RAR:44 §1.1 | in | CalleeIfcCL | registered(+1) | `(addr,is_resp)` → `(pa)` | 4（Block×2、TB:33,37,42）；**Parent W 表 0 行** | RAR §3.2 | **不闭合 Blocker**（E1 边未登记 + 字段丢） |
| `alloc_tlb_txn` | Block:301,610 §3.1/§7；PSQ:42 §1.1；StoreUnit:69 §1.2 | in | CalleeIfcCL | STA s0 组合返回 | `(tid,vsq_id,is_frag1)→id` | StoreUnit:69,120；PSQ:42,§3.9 | PSQ §2 tlb_txn 表 | **不闭合 Blocker**（Block 说"NOT a W-row"，两子块标"W4"，W4 无此行） |
| `store_addr_writeback`（RAW） | RAW:46 §1.1；Parent:65(W4),87(W4b) §1.2b；StoreUnit:71 §1.2 | in | CalleeIfcCL | 1 call/cycle | 3 个 fire site 共用 | site1 StoreUnit:71 / site2,3 PSQ:§3.6,§3.9（Parent:87） | RAW §3.3 P0–P3 | **不闭合 Blocker**（3 生产者 > 1 call，无合并/仲裁） |
| `reserve_credits` | PSQ:41 §1.1；Parent:60(W1f),125,218；Block:266 §2.6；§2.3:228 | in | CalleeIfcCL | 1 vec call/cycle | ≤2 pairs vs ≤StoreInsertPorts(4) | W1f、§3.1#2、§3.6 rule2 | PSQ §3.0 | **不闭合 Blocker**（容量互斥 + "one call" vs "two-call"） |
| PSQ zero-participation credit release | Parent:83(W19) §1.2b；PSQ:49 §1.1；Block:612 §7(G-12/G-22) | — | 无端口名 | coalesce 边 | `(tid,uop_id)` | W19 fan-out | PSQ §3.0 mutator2 | **不闭合 Blocker**（parent 要 PSQ 声明、PSQ 就地否认、Block 说已声明） |
| `dcache_va_probe_req`/`_pa`/`_resp` | Block:314,308,343 §3.1/§3.4；Parent:98 §1.3 | out/in | Caller/Callee | — | Block 3 字段 vs DTLBProbeCL 2 字段 | **LSQ 侧 0 消费者/0 生产者** | DTLBProbeCL:75,76,82,112,128,133 | **不闭合 Blocker**（所有权双写 + resp 孤儿定义） |
| `fu_real_complete` 速率参数 | Block:315 §3.1；Parent:90(W23)；LoadUnit:53 | out | CallerIfcCL | 1 call/cycle | `vec[W]`，W="value TBD" | W23、LoadUnit §3.8、MB §1.2 | 无（§2 未登记） | **Blocker**（速率不可确定，违反 §3.1 唯一宽度之家） |
| `write_resolved_addr` | LRQ:44 §1.1；Parent:67(W6a)；LoadUnit:73 §1.2 | in | CalleeIfcCL | s1 边 | `[(lrq_idx,addr,mem_type)]≤LoadPorts` | LoadUnit:73 / LRQ:44 | LRQ §2/§3.6 | **不闭合 Major**（LRQ 称"W 表无 W#"，W6a 实有该行） |
| W3 查询束（`alloc_and_query`/`register`/`forward_query`） | Parent:64 §1.2b；RAR:43,48；RAW:45；PSQ:45,57,69 | in | CalleeIfcCL | Parent:"combinational within the pass" vs 三 callee:"registered, read at s3" | ≤LoadPorts | LoadUnit:75,76,77 | RAR §1.2/RAW §1.2/PSQ §1.2 | **不闭合 Major**（时序互斥） |
| `reissue_out` → `lrq_reissue` | LRQ:71,193 §1.3；LoadUnit:50,62,236 | in | 内部 caller | 1/cycle → s0 next | payload 含 `retranslate` | LoadUnit:62 | LRQ §3.3 | **不闭合 Major**（Parent W 表 0 行，census 自称 exhaustive） |
| TLBI fan-out（`tlbi_inv` vs `mark_stale`） | Block:307,339,596；Parent:78(W16),190 | in | CalleeIfcCL | mark 边 | `(tid)` | LRQ:46 / LoadUnit:64 / StoreUnit:61 用 `tlbi_inv`；PSQ:48,60,128,277 用 `mark_stale` | 各 §3.x | **不闭合 Major**（一边两名，W16 目标列表只列 LRQ/PSQ+ORB） |
| `has_stale`（pipeline 项）→ `tlbi_sync_comp` | Block:318,322 §3.1；Parent:78,190 | out | combinational | 每拍 | bool per tid | LoadUnit:88,220 / StoreUnit:78,204 输出 | LRQ:72 / PSQ:60 | **不闭合 Major**（parent §3.4 无该行，聚合式只含两源） |
| `ls_insts_free` | Block:72,382,608；Parent:126 §3.1#2 | read | — | 组合 | 记录表 remaining | Parent:126,282；MB:62 | **VectorLSQ 无 export 行、§3.4 无 publication 行** | **不闭合 Major** |
| `generation_hold`/`rar_full`/`raw_full` cross-read | LRQ:43,59,60,63；RAR:55；RAW:66 | read | combinational | 每拍 | — | LoadUnit:42(s2),73 | Parent §1.2a 无对应 mesh 行 | **不闭合 Major**（mesh 自称"every cross-child read goes through the parent"） |
| `execute_load`/`execute_store_addr`/`execute_vec_*` 签名 | Block:288,297–299,392–393 §3.1/§3.5(a)；Parent:26,62,81 | in | CalleeIfcCL | Layer 1 | 15/10/20/18 字段（四处逐字相同） | LoadUnit:60,61；StoreUnit:55,56,57 | 子块 §3 | **Major**（Parent:26 自称"不重述签名"却被 W2/W18a 违反；§288 又称子块为 authority） |
| `write_addr` | PSQ:43 §1.1；Parent:65(W4)；StoreUnit:70,142；Block:301(在 alloc_tlb_txn 行内描述),267 | in | CalleeIfcCL | 1 slot/call | 11 元组 slot | 324 次（15 文件） | PSQ §3.1 | **Major**（§3.1 无独立行，兄弟 `write_data`:302 有；§3.1 preamble 又判 internal 为 free） |
| `dst_initialised_set` | Parent:89(W22),51,291 | in/out | CallerIfcCL→CalleeIfcCL | 首次 arrival | `(tid,lq_idx)` | MB:43,61 与 VLQ:37 均写 "Parent W-row (new)" | VLQ §3.2 | **Major**（两处子块引用不存在的行标签，未引 W22） |
| `write_data` caller 归属 | Block:302；Parent:91(W24),83；PSQ:44；StoreUnit:75 | in | CalleeIfcCL | per-cflow | 4 元组+trailing | StoreUnit:75 写 "PSQ (W2/W4)" | PSQ §3.2 | **Major**（三处归属不一致） |
| `alloc_slot`（VectorLSQ→MB） | VectorLSQ:58,154；MB:38,49 | in | CalleeIfcCL | 同 pass 组合返回 | 15 字段 | MB:49 caller=VectorLSQ | MB §2 | **不闭合 Major**（Parent W 表 0 行） |
| cflow return beat / fault（LoadUnit→MB） | MB:40,51,52；LoadUnit:82,83 | in | CalleeIfcCL | s3 | `(mb_index,rob_idx,uop_idx,entry_id,keys,data)` | LoadUnit:82,83 | MB §3.1 | **不闭合 Major**（W11:73 把同一条边归给 D-Cache resp 路由） |
| `set_reservation` | LoadUnit:85,208；StoreUnit:58,167 | in | CalleeIfcCL | s3 一次 | `(tid,paddr,size,rob_idx)` | 2 callee + 2 caller | StoreUnit §3.4 | **不闭合 Major**（同族 `amo_old_value` 有 W18，此边 Parent 0 行） |
| `sc_eval` / `set_barrier_processed` | StoreUnit:60,168；VSQ:41；Parent:169 §3.3 | in | CalleeIfcCL | arm/poll | `(tid,rob_idx)`/`(tid,vsq_id)` | Parent §3.3  prose | VSQ §3.6/StoreUnit §3.4 | **不闭合 Major**（parent→child 调用无 W 行） |
| `redirect_clean` | PSQ:47 §1.1 caller="VSQ recovery(VSQ §3.3)"；VSQ:49 §1.2 output；Parent:138,153 order3 caller=parent | in | CalleeIfcCL | recovery | 4 元组 range | 3 处不同 caller | PSQ §3.7 | **不闭合 Major**（同签名同名端口挂两处，caller 三方互斥） |
| `translate_req` 字段集 | Block:311(7)；DTLBProbeCL:42(7)；Parent:86,98(7)；LoadUnit:72(6)；StoreUnit:68(6)；StoreUnit:120(5)；PSQ:67(6) | out | CallerIfcCL | s0 issue | 5/6/7 字段五种拼法 | 6 处 | DTLBProbe §3 | **Major**（`force_virt` 在 LSQ 内 0 生产站点；`tid` 在 StoreUnit:120 缺） |
| bare `W1` 引用 | Parent:51 "there is NO bare `W1`" | — | — | — | — | VLQ:35 VSQ:38 PSQ:41 VectorLSQ:5,41,49,61 StoreSet:5,47,48,85 LoadUnit:60 MB:62 Block:317 TB:65 IQ:427 | Parent W1a–W1g | **Major**（14 处引用被自己宣告为不存在的行号） |
| `vsq_ids` | Block:322 §3.1 "Status reads / out" | out | combinational | — | — | Parent:76(W14) 内部；LRQ:48 callee；StoreSet:58 producer | — | **Major**（内部 W14 数据被登进对外契约，违反 §3.1:280 "internal 为 free"） |
| `sb_setReg` vector variant | Block:316,413；Parent:77(W15),98；MB:59；LoadUnit:53 | out | CallerIfcCL | 同拍 | 签名无 | 4 引用 0 定义 | — | **Major**（"vector-scoreboard variant" 在任何书写处都没有 payload） |
| `l1_data` | Block:300,339；DTLBProbeCL:88 | in | 字段 | — | — | **LSQ 内 0 消费者**（LoadUnit:41,135 只收 `l1_hit`；LoadUnit:252 明言"only `l1_hit` crosses"） | — | **Major**（八字段中一个无消费者） |
| `violation_ack` | Block:306,324；Parent:203(prose) | in | CalleeIfcCL | 1/cycle | `(tid)` | 0 消费/0 清除站点 | Parent §3.5 arbiter | 孤儿定义 **Minor** |
| **正例** `mark_committed` | Block §3.6 free；Parent:66(W5)；VLQ:36；LoadUnit:79；MB:60 | in | CalleeIfcCL | s3/完成拍 | `(tid,[(lq_idx,rob_idx)]≤LoadPorts+VLoadPorts)` | 4 处逐字一致，均注"callee 权威" | VLQ §3.2 | **闭合** |
| **正例** `set_store_delivery_done` | Block:423 §3.6；Parent:84(W19b)；VectorLSQ:73；StoreUnit §3.5#3 | in | 内部 | VStd 完成 | `(tid,uop_id)` | 3 处一致且互引 | VectorLSQ §3.3#3 | **闭合** |
| **正例** `vec_exec_context` | Block:422 §3.6；Parent:63(W2a)；MB:39,50；VectorLSQ:59(M17 否认) | in | CallerIfcCL | 随 `execute_vec_load` | `(tid,mb_index,vma_mask[VLEN],old_vd[VLEN])` | 5 处一致，单生产者被显式裁定 | MB §3.1#2 | **闭合** |

---

## 逐条发现

### F-01. `ic_squash` 冻结签名无法承载 §3.2 fan-out 必需的 `vsq_snap` 与 `include_inst`
- 严重度: **Blocker**
- 类别: 孤儿调用 / 多写漂移（字段缺失）
- 位置: `LSQv2_Block_Spec.md:305` §3.1（`ic_squash(squashed_num, tid=0, boundary_pos=None)`，"the port is UNCHANGED and gains **NO** source field"）、`:588` §6.6（"the squash emission carries that ROB entry's dispatch-time frontiers `vsq_snap`/`lq_snap`"）、`:327`；`LSQv2_LSQParentCL_SubBlock_Spec.md:30`（"no child touches them"）、`:135` §3.2 preamble、`:137,138,140,141,142,143,144,145,151–163`（13 个 order 行，均取 `vsq_snap`/`lq_snap`/`include`）、`:110`（`state_redirect_rob_idx` "latched at the `ic_squash` edge … plus `ic_include_squash_inst`'s comparison"）；子块 callee：`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:39`、`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:40`、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:47`、`LSQv2_LoadQueueRAR_SubBlock_Spec.md:46`、`LSQv2_LoadQueueRAW_SubBlock_Spec.md:48`、`LSQv2_LoadQueueReplay_SubBlock_Spec.md:45`、`LSQv2_MergeBuffer_SubBlock_Spec.md:53`、`LSQv2_VectorLSQ_SubBlock_Spec.md:52`、`LSQv2_StoreSetCL_SubBlock_Spec.md:51`、`LSQv2_LoadUnit_SubBlock_Spec.md:35`、`LSQv2_StoreUnit_SubBlock_Spec.md:34`；`LSQv2_TestbenchInjection_Spec.md:105`（`redirect(boundary_rob_idx, include_inst, tid=0)` "drive Block §3.1's frozen `ic_squash(squashed_num, tid=0, boundary_pos=None)`"）。
- 证据: 端口 3 个实参 → fan-out 需要 4 个量（boundary_rob_idx、vsq_snap、lq_snap、include_inst）；`boundary_pos` 被 order 1 独占为 `lq_snap`。
- 问题: `vsq_snap` 与 `ic_include_squash_inst` 在全规范集内没有任何 ingress——既不在冻结签名里（Block 明文"NO source field"），也没有 §1.2a mesh 行让 parent 去读 ROB/Commit。parent 又声明 `state_redirect_rob_idx` 的 include 位"在 ic_squash 边沿 latch"，等于假定了不存在的参数。TB 直接按 4 元组注入，掩盖了该缺口。
- 建议: 唯一权威落在 Block §3.1 的 `ic_squash` 行——要么把该行的实参显式扩为 `(squashed_num, tid, lq_snap, vsq_snap, include_inst)`（并撤销"NO source field"措辞），要么在 parent §1.2a 增一行 mesh read（Reader=parent，Read=`{vsq_snap,lq_snap,include_inst} of the boundary ROB slot`，Producer=Commit/ROB）；其余 11 处 callee 行改为引用该 home。

### F-02. E1 `snoop_inv → RAR release` 边既无 W 行也丢字段
- 严重度: **Blocker**
- 类别: 孤儿调用 + 多写漂移
- 位置: 定义 `LSQv2_Block_Spec.md:319` §3.1（`snoop_inv(addr, is_resp)`，"Routing: to LoadQueueRAR (the parent fans it out)"）、`:320`（`snoop_resp`）、`:333` §3.2；callee `LSQv2_LoadQueueRAR_SubBlock_Spec.md:44`（`release(pa)`，caller="Parent, E1 route (Block §3.2)"）、`:17,97,141,173`；TB 生产侧 `LSQv2_TestbenchInjection_Spec.md:33,37,42`；parent 侧仅 `LSQv2_LSQParentCL_SubBlock_Spec.md:30`（"`snoop_resp` is the one combinational same-cycle output"）与 `:98`，**§1.2b 的 38 行 W 表中零行**。
- 证据: RAR:44 payload 只有 `(pa)`；端口有 `(addr, is_resp)`；parent §1.2b 自称 "who calls whom … The census is EXHAUSTIVE — the table holds 38 rows"（:51）。
- 问题: 唯一被 Block 明文"parent fans it out"的外部输入在 parent 的穷尽 wiring 表里没有行；`is_resp` 在链上无人读取亦无人声明丢弃。
- 建议: 在 parent §1.2b 增一行（W-snoop：parent → RAR `release(pa)`，含 `is_resp` 的处置规则），并把 `snoop_resp` 的 ack 组成规则同置于此；RAR:44、Block:319/333 改为引用该行。

### F-03. `alloc_tlb_txn` 的"是否登记为 W 行"三处互斥
- 严重度: **Blocker**
- 类别: 多写漂移 + 权威倒置
- 位置: `LSQv2_Block_Spec.md:301` §3.1（"**NOT a Parent W-row:** §20 G-19 rejects a new parent W-row for this edge"）、`:610` §7（G-19 断言以"this §3.1 census row"为 home）；`LSQv2_StoreUnit_SubBlock_Spec.md:69` §1.2（`PSQ alloc_tlb_txn` \| PSQ **(W4)**）；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:42` §1.1（caller="StoreUnit STA s0 **(W4 — the write_addr family)**"）；`LSQv2_StoreUnit_SubBlock_Spec.md:120` §3.1#3（发起点）；对照 parent `LSQv2_LSQParentCL_SubBlock_Spec.md:65`（W4 行全文不含 `alloc_tlb_txn`）、`:51`（census 穷尽声明）。
- 证据: 同一边，Block 说"不是 W 行"，两个子块都说"(W4)"，而 W4 行没有它。
- 问题: 该边的 wiring 归属不可判定；若实现按 W4 走 parent 路由，则与 §20 G-19"direct callee"冲突；若按 direct callee，则违反 §1.2b"who calls whom"的穷尽性与 §1.2a"every cross-child read goes through the parent"的精神。
- 建议: 唯一权威 = Block §3.1 该行（保留 G-19 的"非 parent 路由"裁定），在 parent §1.2b 表格下方补一行"deliberate exclusions"清单（把 direct callee 边显式列为 census 的例外），StoreUnit:69 / PSQ:42 把"(W4)"改为"direct callee, Block §3.1:301"。

### F-04. RAW `store_addr_writeback`：三生产者共用 1 call/cycle，无合并/仲裁/NACK 规则
- 严重度: **Blocker**
- 类别: 速率与容量不匹配
- 位置: `LSQv2_LoadQueueRAW_SubBlock_Spec.md:46` §1.1（bound "1 call"，capacity "≤ MaxFlowNum + storeAddrPorts slots per call"）、`:133` §4、§3.3 首部（"one call per cycle — I5 … Site 1 ≤ `storeAddrPorts+VStoreAddrPorts` slots；Site 2 ≤ `DcacheWritePorts+storeAddrPorts+VStoreAddrPorts` slots/cycle"）；`LSQv2_LSQParentCL_SubBlock_Spec.md:65`（W4 = site 1）、`:87`（W4b = site 2+3，"a **single shared call taken by three producers** … the one-call bound is a capacity statement about the callee"）；`LSQv2_StoreUnit_SubBlock_Spec.md:71`（site 1）；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §3.6（site 2）/§3.9（site 3），其 fire 点见 `LSQv2_Block_Spec.md:300`（G-1 deferred fire）。
- 证据: W4（STA s1）与 W4b（promotion / deferred）是两行、两条时序，均落到 bound=1 call/cycle 的同一 callee；三 site 的 slot 上界之和（3 + 4 + ?）从未与 capacity 18 对齐。
- 问题: 文本既没说三个 producer 的 slot 会 merge 进同一个 call，也没给同拍并发时的仲裁、hold 或 drop 规则——"capacity statement about the callee"恰恰是待证的，不是裁定。
- 建议: 唯一权威 = parent W4/W4b 合并为一条"RAW ingress arbiter"行（谁在何时可提交 slot、超量时 hold 还是 retry），RAW §1.1 bound 与 §3.3 census、PSQ §3.6/§3.9、StoreUnit §3.2 全部改为引用该行。

### F-05. `reserve_credits`：容量 ≤2 与 ≤StoreInsertPorts(4) 互斥，且"ONE VEC CALL"与"Two-call decrement"自相矛盾
- 严重度: **Blocker**
- 类别: 速率与容量不匹配 + 多写漂移
- 位置: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:41` §1.1（payload `(tid,[(vsq_id,nsLsElem)] ≤ 2)`，bound "**ONE VEC CALL per cycle, up to 2 pairs**"，同一 cell 语义首句 "**Two-call** credit decrement: the dispatch admission edge and the NSQ promotion edge"）；`LSQv2_LSQParentCL_SubBlock_Spec.md:60`（W1f `≤ 2`，"two at the ruled draw-rate width (**ADR §20 G-55**）"）、`:125`（§3.1#2 逐请求评估）、`:218`（§3.6 rule2 promotion 边）；`LSQv2_Block_Spec.md:266` §2.6（"`reserve_credits` … `(tid, [(vsq_id, nsLsElem)] ≤ **StoreInsertPorts**)` (ADR §20 M2)"）、`:228`（StoreInsertPorts=4）、`:255`（bundle 上界 `MaxFlowNum+2·(StoreInsertPorts−1)`）；`LSQv2_LSQParentCL_SubBlock_Spec.md:122` §3.1#1（scalar 每 store 取 2 credit）。
- 证据: `G-55` 在整个 LSQv2 集内只出现 1 次（parent:60），Block 无对应裁定文本；Block §2.6 给 4，PSQ/W1f 给 2；一拍最多 4 个 store insert 请求，端口每拍最多收 2 pair。
- 问题: 两处规定互斥且都自称 ruled（M2 vs G-55），且没有为超出的 pair 定义 hold/backpressure；同一 PSQ 行内"one vec call"与"two-call decrement"直接打架。
- 建议: 先裁决容量归属（建议 home = Block §2.3/§2.6 作为唯一 parameter/约束源，G-55 必须在 Block 落地成文），再统一 PSQ:41、Parent:60、§2.6:266 三处；"two-call"改写为"two call sites sharing one per-cycle vec call"或删除。

### F-06. PSQ 的 zero-participation credit release 没有端口名，且"由 PSQ §1.1 声明"被就地否认
- 严重度: **Blocker**
- 类别: 权威倒置 + 孤儿调用
- 位置: `LSQv2_LSQParentCL_SubBlock_Spec.md:83`（W19 标题"+ the PSQ, for the zero-participation credit release — ADR §20 G-12"；结尾"the PSQ-side **callee row** for that release remains **PSQ §1.1's to declare**"）；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:49` §1.1 内的一行（"**Not a call, and not a new port (ADR §20 G-22)** … **this structure declares no port of that name**"）；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:143` §3.0（mutator 2 第二边）；`LSQv2_Block_Spec.md:612` §7（"the parent's fan-out row W19, **which PSQ §1.1 declares as that structure's second listener**"）；`LSQv2_StoreUnit_SubBlock_Spec.md` §3.1a/§3.5#3（fire 点）。
- 证据: parent 说该 callee 行"仍待 PSQ §1.1 声明"；PSQ §1.1 说"我声明零端口"；Block §7 说"PSQ §1.1 已声明"。
- 问题: 一条有 conserved-resource 后果（整笔 `nsLsElem` 归还）的边，三处对"是否存在端口"给出互斥答案，实现无端口可写。
- 建议: 唯一权威只能是 PSQ §1.1 的一条真实 callee 行（名、arity、bound），或 W19 明确降格为"parent 内部 fan-out 直接调 PSQ 既有 `set_executed` 监听"并给出被调端口名；Block:612 与 parent:83 同步为一句引用。

### F-07. `dcache_va_probe_req/_pa/_resp`：LSQ 对外契约与 DTLBProbeCL 内部端口双写，字段集不同，resp 在 15 文件内零消费者
- 严重度: **Blocker**
- 类别: 孤儿定义 + 多写漂移（所有权）
- 位置: `LSQv2_Block_Spec.md:314` §3.1（out：`VAProbeReq(tag, vaddr, **memory_type**)` / `VAProbePA(tag, paddr, **memory_type**)`）、`:308` §3.1（in：`dcache_va_probe_resp` = `VAProbeResp(tag, hit, data)`）、`:343` §3.4（"VAProbeReq/VAProbePA … carry memory_type"）、`:74` I3；`LSQv2_LSQParentCL_SubBlock_Spec.md:98` §1.3（"DTLBProbeCL-driven, parent-held"）；`LSQv2_LoadUnit_SubBlock_Spec.md:20`（"the probe channel and its mechanics belong to [DTLBProbeCL]"）、`:252` §5（"Probe mechanics out of scope (DTLBProbeCL addendum): only `l1_hit` crosses here"）、`:136`（probe-skip STRUCK）；对侧 `DTLBProbeCL_SubBlock_Spec.md:75,76,82,112,128,133`（`dcache_va_probe_req(tag, vaddr)`、`dcache_va_probe_pa(tag, paddr)`、`dcache_va_probe_resp(tag,hit,data)`——**均无 memory_type**，且属于 DTLBProbe↔D-Cache 通道）。
- 证据: 15 文件内 `dcache_va_probe_resp` 仅 1 个站点（Block:308）；`dcache_va_probe_req/_pa` 仅 Block:314 + parent:98，无任何 LSQ 子块生产或消费。
- 问题: Block §3.1 把三条不属于 LSQ 的边登为 LSQ 对外端口，且字段集与真正拥有该边的 DTLBProbeCL 冲突（memory_type 有/无）；`_resp` 是纯死行。
- 建议: 唯一权威 = DTLBProbeCL §1.4/§1.5（该边不是 LSQ 契约），从 Block §3.1 删除这三行，E3 的 `memory_type` 追加改写在 §3.4 里以"DTLBProbeCL 侧端口"为对象描述；若坚持保留 LSQ 视图，必须与 DTLBProbeCL 对齐字段并指定 parent 的持有/路由行。

### F-08. `fu_real_complete` 的速率参数 `iq_completion_port_width` 全集聚合仅一处、且标 "value TBD"
- 严重度: **Blocker**
- 类别: 速率不匹配 + 违反"唯一宽度之家"
- 位置: `LSQv2_Block_Spec.md:315` §3.1（`vec[W]`，"W = `iq_completion_port_width`, **parameter, value TBD**"；同 cell 给 kill 补偿速率"at the IQ completion-port width per cycle; the remainder is QUEUED"）、`:282` §3.1 notation 规则（"index/tag widths … defined once in §2's one width home table; **no LSQv2 spec may carry a local … definition**"）、§2.3:225–239（该表**无**此参数）、§2.2（宽度表）；`LSQv2_LSQParentCL_SubBlock_Spec.md:90`（W23 "Bound: 1 call/cycle; delivers one vec per cycle at the IQ completion-port width"）；`LSQv2_LoadUnit_SubBlock_Spec.md:53` §1.2、`:204` §3.8。
- 证据: `iq_completion_port_width` 在 15 文件中出现 1 次（Block:315），无 §2 行、无默认值、无 tier 表条目。
- 问题: 该边的服务率（进而 LRQ 被 kill 后的补偿排空上界 `⌈LRQSize/W⌉`）按文本不可确定；同时 §2.3:239 的 `free_width` 已示范"declared here because §2 is the one width home"，本参数违反了同族规则。
- 建议: 唯一权威 = Block §2.3 的 Ports 表新增一行（含 parity/scaled 取值），§3.1:315 与 W23 改为引用 §2.3。

### F-09. `write_resolved_addr` 是否登记在 W 表：三处互斥
- 严重度: **Major**
- 类别: 多写漂移 + 权威倒置
- 位置: `LSQv2_LoadQueueReplay_SubBlock_Spec.md:44` §1.1（caller 列明写"**the parent's W-table carries no W# for it**, and LoadUnit §1.2's row claims none"）；`LSQv2_LSQParentCL_SubBlock_Spec.md:67`（W6a 行内实际含 `write_resolved_addr(tid, resolved_addr_writes: … )` 并注"the s1 address-write edge (LRQ §1.1/§2)"）；`LSQv2_LoadUnit_SubBlock_Spec.md:73` §1.2（"LRQ `generation_alloc` / `generation_hold` / `write_resolved_addr` \| LRQ (**parent W6a**; LRQ §1.1)"）。
- 证据: LoadUnit:73 与 parent:67 都把它算进 W6a；LRQ:44 否认。
- 问题: 该 s1 写边的登记位置在三处书写里有两个互斥答案，LRQ 的否认是过时文本。
- 建议: 唯一权威 = parent W6a（与 LoadUnit:73 一致）；LRQ:44 的 caller 列改为"LoadUnit s1（parent W6a 的第二个 fire）"。

### F-10. W3 查询束的时序：parent 写"combinational within the pass"，三个 callee 全写"registered, read at s3"
- 严重度: **Major**
- 类别: 多写漂移（时序）
- 位置: `LSQv2_LSQParentCL_SubBlock_Spec.md:64`（W3 Timing 单元格 = "combinational within the pass"）、`:63`（W2a 与之相邻可对照）；`LSQv2_LoadQueueRAR_SubBlock_Spec.md:43` + `:48–50` §1.2（"Response (**registered**; read by LoadUnit at s3) … valid the cycle after that request's query is scanned"）+ `:63` latency；`LSQv2_LoadQueueRAW_SubBlock_Spec.md:45` + `:50–52` §1.2（"Response (**registered**; read by LoadUnit at s3) — H17: the `revoke` ids' producer"）；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:45` §1.1（"Response registered, read at the load's s3"）、`:57` §1.2 `forward_resp[slot]` (registered)、`:69` latency 段（"`forward_query` is registered (+1)"）；消费者 `LSQv2_LoadUnit_SubBlock_Spec.md:43` §1.0 s3、`:75,76,77` §1.2。
- 证据: 一行 Timing 对三个 callee 的返回时序给出互斥陈述（同拍 vs +1 拍）。
- 问题: s2 发、s3 收是 load 流水线的承重假设（LoadUnit §3.4 决策表、RAW `revoke` id 的来源都依赖 +1）；parent 作为 wiring 权威写"组合于本 pass"会让实现选错。
- 建议: 唯一权威 = parent W3，把 Timing 拆成"request: combinational at s2 / response: registered, consumed at s3"；三个 callee §1.2 保留但改为引用 W3 的响应时序。

### F-11. `reissue_out → lrq_reissue` 未登记于自称 exhaustive 的 W census
- 严重度: **Major**
- 类别: 孤儿调用
- 位置: `LSQv2_LoadQueueReplay_SubBlock_Spec.md:71` §1.3（"**NOT** to the issue router's load entry and **NOT on parent W2**"）、`:193` §4、`:200`；`LSQv2_LoadUnit_SubBlock_Spec.md:50` §1.0 arbitration row 2、`:62` §1.1（`lrq_reissue`，caller="LRQ `reissue_out` (LRQ §1)"）、`:236` §4；`LSQv2_LSQParentCL_SubBlock_Spec.md:51`（census 声明）与 `:53–92`（38 行内 `reissue`/`lrq_reissue` **0 命中**）。
- 证据: parent 全文对 `reissue` 零出现；同方向的 kill 边却有 W25。
- 问题: 一条会重新注入 load 流水线的内部边（含 `retranslate` 1-bit 载荷、与 `tlbi_sync_comp` 活性直接相关）不在"who calls whom"表里，违反 §1.2b 的穷尽自述。
- 建议: 唯一权威 = parent §1.2b 新增一行（建议编号 W26 或与 W25 并列的 LRQ→LoadUnit 组），LRQ:71 与 LoadUnit:62 改为引用该行。

### F-12. TLBI fan-out 一边两名（`tlbi_inv` vs `mark_stale`），且 W16 的目标列表缺两个子块
- 严重度: **Major**
- 类别: 多写漂移（命名）+ 站点缺失
- 位置: 契约 `LSQv2_Block_Spec.md:307` §3.1、`:339` §3.3、`:596` §6.7；路由 `LSQv2_LSQParentCL_SubBlock_Spec.md:78`（W16："`tlbi_inv` → mark stale … (**LRQ load cflows / PSQ+ORB store cflows**)"）、`:112`、`:190`；callee `LSQv2_LoadQueueReplay_SubBlock_Spec.md:46`（`tlbi_inv`）、`LSQv2_LoadUnit_SubBlock_Spec.md:64`（`tlbi_inv`）、`LSQv2_StoreUnit_SubBlock_Spec.md:61`（`tlbi_inv`）、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:48`（**`mark_stale`**）、`:128,277`；TB `LSQv2_TestbenchInjection_Spec.md`（17 处 `tlbi_inv`）。
- 证据: `mark_stale` 在 parent 与 Block 中出现 0 次；W16 的接收者枚举不含 LoadUnit/StoreUnit 的流水线半。
- 问题: 同一条 TLBI mark 边在四处子块用两个端口名，parent 行只用其中一个作动词、且目标列表不完整；命名约定（模板 B.3）要求一名一边。
- 建议: 唯一权威 = Block §3.1 `tlbi_inv` 行（端口名统一为 `tlbi_inv`，PSQ 的 `mark_stale` 作为内部 handler 名保留于 §3.9 而非 §1.1 端口列），W16 补齐四类接收者（LRQ 条目 / PSQ+ORB 条目 / LoadUnit in-flight pass / StoreUnit in-flight pass）。

### F-13. `tlbi_sync_comp` 聚合缺 LoadUnit/StoreUnit 的 in-flight-pass stale 项
- 严重度: **Major**
- 类别: 孤儿调用（回路边不闭合）
- 位置: 生产 `LSQv2_LoadUnit_SubBlock_Spec.md:88` §1.2（`has_stale` \| parent (W16) \| "the OR is over this block's **in-flight pass marks** AND the tid's LRQ entry marks"）、`:220` §3.10；`LSQv2_StoreUnit_SubBlock_Spec.md:78` §1.2（`has_stale` \| parent (W16) \| "**pipeline passes only**; entry marks aggregate at the PSQ"）、`:204` §3.8；消费/裁定 `LSQv2_LSQParentCL_SubBlock_Spec.md:78`（W16："the parent aggregates **the LRQ's** `stale_count`/has_stale AND **the PSQ's**"）、`:190` §3.4（该行只讨论 level 载体的 LRQ 单读者）、§3.4 publication 表 `:183–193`（**无 has_stale/stale_count 行**）；`LSQv2_Block_Spec.md:318` §3.1（"asserts at zero stale entries across LRQ/PSQ/ORB"）、`:322`（status reads 列 `stale_count[tid]` 仅注 LRQ §1.3）、`:596` §6.7；`LSQv2_LoadQueueReplay_SubBlock_Spec.md:72`、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:60`。
- 证据: 两个子块声明"送给 parent W16"，parent 的聚合公式只含两源，§3.4 表内没有该 datum。
- 问题: 按文本 `tlbi_sync_comp` 可在流水线 pass 仍 stale 时 asserted——回路边缺一半，且 §1.1"no child touches external ports"的持有者未登记该读。
- 建议: 唯一权威 = parent §3.4 publication 表新增一行（Producer = LRQ+PSQ+LoadUnit passes+StoreUnit passes，Consumer = W16 聚合），Block:318/§6.7 改为引用该行；W16 的两源表述必须扩成四源。

### F-14. `ls_insts_free` 被 admission conjunction 读取，却无 producer 站点、无 publication 行
- 严重度: **Major**
- 类别: 孤儿调用
- 位置: 需求 `LSQv2_Block_Spec.md:72` §0 I1、`:382` §3.5(a)#2（"`mb_free_count` **and `ls_insts_free`** are both terms of the admission conjunction"）、`:197` §2.2、`:261` §2.6、`:608` §7 G-17；使用 `LSQv2_LSQParentCL_SubBlock_Spec.md:126` §3.1#2（load conjunct 含 `ls_insts_free`）、`:282` §6 test；对照 `:191` §3.4 表只有 `mb_free_count` 行；`LSQv2_MergeBuffer_SubBlock_Spec.md:62`（"whose load side is `mb_free_count` ∧ `ls_insts_free` as well"）；owner `LSQv2_VectorLSQ_SubBlock_Spec.md:31,79,109`——**`ls_insts_free` 与任何 free-count export 行在 VectorLSQ 文件中 0 出现**（§1.3 只列 `set_store_delivery_done` 一个 callee）。
- 证据: parent 的 admission 读一个只存在于 Block 散文里的 datum；拥有 `ls_insts[]` 的结构没有导出行，parent §1.2a mesh 与 §3.4 表都没有它。
- 问题: F-7 类"orphan input"在这条边上未被同一套表格闭合；G-17 只给了 depth 的 config-sweep assert，没有给读路径。
- 建议: 唯一权威 = parent §3.4 publication 表新增 `ls_insts_free[tid]`（Producer=VectorLSQ `ls_insts[]` remaining，Consumer=§3.1#2），并在 VectorLSQ §1.2/§1.3 增加对应 export 行。

### F-15. `generation_hold` / `rar_full` / `raw_full` 等跨子块组合读不在 §1.2a mesh
- 严重度: **Major**
- 类别: 孤儿调用
- 位置: `LSQv2_LSQParentCL_SubBlock_Spec.md:32`（preamble："F-12's fix; **every** cross-child read goes through the parent"）与 `:36–47`（12 行 mesh，含 frontiers/`rob_head`/`sq_empty`/`ld_wb_ptr`/`free_credits`/SSIT+LFST，**无** `rar_full`/`raw_full`/LRQ `free_count`/`vsq_free`/`vlq free_count`）；`LSQv2_LoadQueueReplay_SubBlock_Spec.md:43`（`generation_hold` "Not a call: the generator polls `free_count`"）、`:63`；`LSQv2_LoadUnit_SubBlock_Spec.md:42` §1.0 s2（Nack → `C_RAR`/`C_RAW`）、`:53` §1.0 arbitration row 3（"generation-gated by LRQ `free_count ≥ k`"）、`:73`；`LSQv2_LoadQueueRAR_SubBlock_Spec.md:55`（`rar_full`，consumer 列 "LoadUnit s2 … status (W17)"）；`LSQv2_LoadQueueRAW_SubBlock_Spec.md:64`（`raw_full` 同型）。
- 证据: LoadUnit 直接读三个兄弟结构的状态量，mesh 表无对应行；W6a:67 只在文字里提"generation-side backpressure"。
- 问题: parent 自我声明的"every cross-child read goes through the parent"对这三条读边不成立；实现层无端口/桥可用。
- 建议: 唯一权威 = parent §1.2a（补 3–5 行：RAR `rar_full`、RAW `raw_full`、LRQ `free_count`/`generation_hold`、VLQ/VSQ free），把 F-12 的修复规则一致地覆盖它们；各子块 read 行的 consumer 列改引 mesh 行号。

### F-16. parent §1 "不重述签名"的自我声明被 W2 / W18a 违反
- 严重度: **Major**
- 类别: 权威倒置
- 位置: `LSQv2_LSQParentCL_SubBlock_Spec.md:26`（"All external ports are the Block §3.1 table verbatim … **this section does not restate their signatures**"）对照 `:62`（W2 全文重述 `execute_load`/`execute_vec_load`/`execute_store_addr`/`execute_vec_store`/`execute_store_data` 五条 payload）、`:81`（W18a 全文重述 `insert_load`/`insert_store` 的 17/16 参 v1 冻结签名）、`:55,56,59,61,64,65,66,67,68,87,91,92`（内部 callee payload 重述）；被重述的原处 `LSQv2_Block_Spec.md:295,296,297,298,299,392,393`；子块权威行 `LSQv2_LoadUnit_SubBlock_Spec.md:60,61`、`LSQv2_StoreUnit_SubBlock_Spec.md:55,56,57`。
- 证据: 同一 execute/insert 签名在 Block §3.1、parent W2/W18a、子块 §1.1 三处逐字并存（≥4 份副本）。
- 问题: 冗余本身不是错误，但当三处都声称自己是权威（见 F-17），任一处字面修订就会静默漂移；parent 的声明与实际内容自相矛盾。
- 建议: parent §1.2b 保留 W 行的 payload **字段名清单 + 引用**（"signature: Block §3.1 / LoadUnit §1.1 verbatim"），删除逐字签名；把 §1.1 与 §1.2b 的规则分列为"外部签名不重述 / 内部 payload 必须重述"。

### F-17. `execute_load` / `execute_store_addr` 的"signature authority"三重声明互相冲突
- 严重度: **Major**
- 类别: 权威倒置
- 位置: `LSQv2_Block_Spec.md:280` §3 preamble（"Internal LSQ interfaces … are free — **not part of the contract**. Authority order: … this block spec > sub-block specs"）；`:286–288` §3.1 note（"the v1 rows **below** are the v1 frozen baseline … **The exact rows are LoadUnit §1.1 and StoreUnit §1.1 — those are the authorities**"）；`:297`/`:298`（同表内又给出完整 v2 payload，并标 "authority: LoadUnit §1.1"）；`:301`（"PSQ §1.1's row is **authoritative for the signature**"）；`:302`（同语）；parent `:26`（"the Block §3.1 table **verbatim**"）；子块 `LSQv2_LoadUnit_SubBlock_Spec.md:60`、`LSQv2_StoreUnit_SubBlock_Spec.md:55`、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:43,44`（"This signature is AUTHORITATIVE set-wide (ADR §20)"）。
- 证据: 同族端口的权威分别被赋给 Block §3.1、LoadUnit/StoreUnit §1.1、PSQ §1.1 三处，而 §3 preamble 的 authority order 又说 Block > sub-block。
- 问题: 无单一裁定规则说明"外部契约签名"与"内部 callee 签名"分别以谁为准，"verbatim binding" 因此无锚点。
- 建议: 定一条明文规则：`§3.1 = 对外契约的唯一 home（frozen v1 + E1–E4 追加字段）`；`子块 §1.1 = 内部 callee 的唯一 home`；凡在 §3.1 出现的行，子块不得再写 "authoritative set-wide"（PSQ:43/44、Block:301/302 二选一）。

### F-18. `write_addr` 没有 §3.1 census 行，而其两个兄弟边都有；§3.1 preamble 又判 internal 为 free
- 严重度: **Major**
- 类别: 孤儿调用 / 站点缺失
- 位置: `LSQv2_Block_Spec.md:280`（internal free 声明）、`:301`（`alloc_tlb_txn` 行内顺带描述 `write_addr` 的 three-armed slot 与 `line_idx` 删除）、`:302`（`write_data` 有独立行）、`:267` §2.6（"one `write_addr` call per cflow, §20 M6"）、`:546` §6.2；实现/调用 `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:43` §1.1（"authoritative"）、`:294` §4；`LSQv2_StoreUnit_SubBlock_Spec.md:70` §1.2、`:142` §3.2#1a；`LSQv2_LSQParentCL_SubBlock_Spec.md:65`（W4）。
- 证据: 全 15 文件 `write_addr` 不区分大小写共 324 次（PSQ 111 / StoreUnit 98 / Block 51 / VSQ 24 / TB 11 / parent 10 / RAR 7 / StoreSet 5 / LQSupport 5 / LoadUnit 1 / VectorLSQ 1），其中 Block §3.1 没有独立一行；同一族的 `write_data`（Block 17）与 `alloc_tlb_txn`（Block 4）都有 §3.1 行。
- 问题: 全规范中最大的一条契约边缺少 census home，导致 §3.1:301 里对它 slot 字段序的"部分描述"成为唯一 Block 侧文本（部分定义最危险）。
- 建议: 要么在 §3.1 增一行 `write_addr`（与 `write_data` 对称，只列字段名 + "signature authority: PSQ §1.1"），要么把 `alloc_tlb_txn`/`write_data` 一并移出 §3.1 并在 §3.6 建立"内部 callee census home"清单；现状（半进半不进）必须消除。

### F-19. `dst_initialised_set`：两处子块引用 "Parent W-row (new)"，实际行号是 W22
- 严重度: **Major**
- 类别: 站点缺失（失效交叉引用）+ 多写
- 位置: 定义 `LSQv2_LSQParentCL_SubBlock_Spec.md:89`（W22 "MergeBuffer → VLQ，`dst_initialised_set(tid, lq_idx)` — **§20 G-35 BLOCKER wiring (CG-3, RULED)**"）、`:51`（census 索引）、`:291`（§6 census test）；引用 `LSQv2_MergeBuffer_SubBlock_Spec.md:43` §1.0 与 `:61` §1.2（"Parent W-row **(new)** routing MB → VLQ"）、`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:37` §1.1（同语）。
- 证据: 两个子块文件共 3 处仍写 "(new)"，parent 已把该行编号并纳入 census 索引。
- 问题: 契约层已闭合、调用点未接上引用；census 与子块引用不一致正是本行自述要防的缺陷类。
- 建议: 唯一权威 = parent W22；MB:43/61、VLQ:37 三处 "(new)" 改为 "W22（Parent §1.2b）"。

### F-20. `write_data` 的 W 行归属三处不一致
- 严重度: **Major**
- 类别: 多写漂移
- 位置: `LSQv2_StoreUnit_SubBlock_Spec.md:75` §1.2（"PSQ `write_data` \| PSQ **(W2/W4)**"）；`LSQv2_LSQParentCL_SubBlock_Spec.md:91`（**W24** `write_data`，"this pass's addition"）、`:83`（W19 的 sibling edge 也复写 payload）；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:44` §1.1（caller="the Parent W-row carrying `write_data`, Parent §1.2b — **by section, no W-number hardcoded**"）；`LSQv2_Block_Spec.md:302` §3.1。
- 证据: 同一条 STD/VStd→PSQ 边，StoreUnit 指 W2/W4，parent 指 W24，PSQ 拒绝写号。
- 问题: W2 与 W4 都不含 `write_data`（W2 止于 `execute_store_data`，W4 是 `write_addr`+RAW+StoreSet），因此 StoreUnit 的引用是失效行号。
- 建议: 唯一权威 = parent W24（PSQ 持有签名）；StoreUnit:75 改 "(W24)"，parent W19 里重复的 `write_data` payload 删除并改引 W24。

### F-21. `alloc_slot`（VectorLSQ → MergeBuffer）无 W 行
- 严重度: **Major**
- 类别: 孤儿调用
- 位置: `LSQv2_VectorLSQ_SubBlock_Spec.md:58` §1.2、`:154` §4（"accept_vec_uop → MergeBuffer `alloc_slot` \| same pass"）、`:109` §3.1#2；`LSQv2_MergeBuffer_SubBlock_Spec.md:38` §1.0、`:49` §1.1（caller="VectorLSQ (VectorLSQ §1.2)"）；`LSQv2_Block_Spec.md:370`（VecLSQUop.dest_vec_reg 注）、`:382` §3.5(a)#2、`:400`；`LSQv2_LSQParentCL_SubBlock_Spec.md:53–92`（38 行内 `alloc_slot` 0 命中）、`:36–47`（mesh 亦无）。
- 证据: 该边携带 `entry_id`/`dest_vec_reg`/`seqnum` 等 15 字段，且是 `mb_index` 的唯一生产者，却在 parent 两处表里都不存在。
- 问题: 与 F-11 同类——W19b/W22 等同类跨子块边都被登记，唯独此边缺席；census 的穷尽声明不成立。
- 建议: 唯一权威 = parent §1.2b 新增 W 行（建议与 W1e 同组，标注 "dispatch-edge 内的 sibling 调用"），VectorLSQ:58/154 与 MB:49 改引该行。

### F-22. cflow return beat / cflow return fault 的生产者归属与 W11 冲突
- 严重度: **Major**
- 类别: 多写漂移（生产侧归属）+ 站点缺失
- 位置: `LSQv2_MergeBuffer_SubBlock_Spec.md:40` §1.0、`:51`、`:52` §1.1（caller="**Vector-LDU s3** (LoadUnit §3.7-class; LoadUnit §3.1a #4)"）；`LSQv2_LoadUnit_SubBlock_Spec.md:82`、`:83` §1.2（LoadUnit 作为 fire 侧，且声明 `entry_id` REQUIRED）；`LSQv2_LSQParentCL_SubBlock_Spec.md:73`（W11："D-Cache resp ports → LoadUnit / PSQ / MergeBuffer … **vector return beats scatter to the MergeBuffer via the reverse bank map**"）；`LSQv2_Block_Spec.md:395`（§20 G-35 "each cflow writes its own elements … into the renamed destination"）、`:564` §6.4。
- 证据: W11 把 MB 的 beat 交付说成 parent 直接路由 D-Cache 响应；两个子块说 beat 由 LoadUnit 在 s3 匹配 `cflow_hint` 后发出。
- 问题: 谁在 s3 做 `cflow_hint` 匹配、谁承担该边的 `entry_id` 过滤，按文本二义；且该边本身无 W 行。
- 建议: 唯一权威 = parent §1.2b（新增或改写 W11，明确 "D-Cache resp → LoadUnit s3 → MB beat" 的两跳结构），MB:51/52 与 LoadUnit:82/83 统一引用。

### F-23. `set_reservation`（LoadUnit → StoreUnit）无 W 行，而其同族 RMW 边有 W18
- 严重度: **Major**
- 类别: 孤儿调用
- 位置: `LSQv2_LoadUnit_SubBlock_Spec.md:85` §1.2（4 参形式，注 M-1 曾为 arity break）、`:208` §3.9、`:283`；`LSQv2_StoreUnit_SubBlock_Spec.md:58` §1.1（callee，caller="LoadUnit s3 (LoadUnit §3.9)"）、`:102` §2、`:167` §3.4#1；`LSQv2_LSQParentCL_SubBlock_Spec.md:80`（W18 只带 `amo_old_value`）、`:53–92`（`set_reservation` 0 命中）；`LSQv2_Block_Spec.md:421` §3.6（把 `amo_old_value` 列为 free internal，未列 `set_reservation`）。
- 证据: LR 完成时写 StoreUnit 的 `rsv` 寄存器，是跨子块 side-effect 边，但既无 W 行也不在 §3.6 名单里；W13 order 3c 还要靠它清 `rsv`。
- 建议: 唯一权威 = parent §1.2b 与 W18 并列一行（LoadUnit→StoreUnit `set_reservation`），并在 Block §3.6 名单中登记，保持与 `amo_old_value` 同构处理。

### F-24. parent→child 的 `sc_eval` 与 `set_barrier_processed` 两条调用无 W 行
- 严重度: **Major**
- 类别: 孤儿调用（census 穷尽性）
- 位置: `LSQv2_StoreUnit_SubBlock_Spec.md:60` §1.1（caller="**parent §3.3** (`nonSpecInstReady` SC branch)"）、`:168` §3.4#2、`:224`；`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:41` §1.1（caller="parent — the rob-keyed ROB-head walk (RULED, ADR §19 g-10)"）、`:239`；`LSQv2_LSQParentCL_SubBlock_Spec.md:169` §3.3（两条 fire 都在此散文出现）、`:53–92`（W12/W13 均不含这两个端口）、`:183–193`（§3.4 表亦无 `barrier_processed` 之外行）；`LSQv2_Block_Spec.md:304`（`nonSpecInstReady` 对外契约）、`:431` §3.6（setter 裁定）；`LSQv2_TestbenchInjection_Spec.md:94`（`barrier_processed` driver）。
- 证据: parent 直接调两个子块端口，但 §1.2b 自称的"who calls whom"表里没有对应行。
- 问题: 一旦 `nonSpecInstReady` 的路由被拆分（SC vs placeholder），无行号可引用的两条 fire 最容易漏实现；与 W19b/W20/W22 的处理方式不一致。
- 建议: 在 parent §1.2b 补两行（或一条 W12b"commit routing 的 sub-fires"），把 §3.3 的两处 fire 上收到表内，子块 caller 列改引行号。

### F-25. `redirect_clean` 同名同签名挂两处，caller 三方互斥
- 严重度: **Major**
- 类别: 多写漂移 + 权威倒置
- 位置: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:47` §1.1（callee，caller="**VSQ recovery (VSQ §3.3)**"）、`:299` §4；`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:49` §1.2（VSQ 把它列为**自己的 output to PSQ**）；`LSQv2_LSQParentCL_SubBlock_Spec.md:138` §3.2 preamble + `:153` order 3（caller=**parent** 的 squash fan-out）；`LSQv2_Block_Spec.md:266` §2.6（payload 由 §20 G-38 重定）。
- 证据: 同一 4 元组 range payload，三处书写分别把 caller 写成 VSQ、parent、以及"VSQ §1.2 的 producer row"（PSQ:47 括注）。
- 问题: 一边两 owner（VSQ 与 PSQ 都声明 `redirect_clean`），且 parent order 3 会重复触发同一 cancel；credit 归还由 PSQ 计算，重复调用会双退。
- 建议: 唯一权威 = parent §3.2 order 3（W13 fan-out 直调 PSQ）；VSQ §1.2 删除该 output 行，PSQ:47 caller 列改为 "parent W13 order 3"；`cancel_after` 与 `redirect_clean` 的分工在 §1.1/§3.2 各写一次。

### F-26. `translate_req` 字段集在 7 处书写里有 5 种拼法，`force_virt` 无生产站点
- 严重度: **Major**
- 类别: 多写漂移（字段序/字段集）
- 位置: 契约 `LSQv2_Block_Spec.md:311`（7 字段：`tag, vaddr, tid, cmd, epoch, tlb_hint, force_virt`）、`:341` §3.4；对侧 `DTLBProbeCL_SubBlock_Spec.md:42`（7 字段，`force_virt = False` 默认）；parent `LSQv2_LSQParentCL_SubBlock_Spec.md:86`（W4a 6+default）、`:98` §1.3；生产 `LSQv2_LoadUnit_SubBlock_Spec.md:72` §1.2（6 字段，缺 `force_virt`）；`LSQv2_StoreUnit_SubBlock_Spec.md:68` §1.2（6 字段）；`LSQv2_StoreUnit_SubBlock_Spec.md:120` §3.1#3（**5 字段：`translate_req(tag, vaddr, cmd, epoch, tlb_hint)`，连 `tid` 都缺**）；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:67` §1.3（6 字段）。`force_virt` 在 LoadUnit/StoreUnit/PSQ/RAR/RAW/LRQ/MB/VLQ/VSQ/LQSupport/StoreSet/VectorLSQ 全部 0 命中（仅 Block:295,296,311 与 TB 有）。
- 证据: `force_virt` 在 LSQ 侧的冻结来源是 `insert_load/insert_store`（Block:295/296），但没有任何行说明它如何从记录到达 `translate_req`。
- 问题: 同一条对外 request 的字段序/字段集在书写处不一致，地址空间的 `tid` 在 §3.1#3 被漏；`force_virt` 事实上是"契约有、实现无"。
- 建议: 唯一权威 = parent §1.3 的 `translate_req` 行（引用 Block §3.1 并给出三个 alias path 的字段来源）；StoreUnit:120 补齐字段，`force_virt` 要么在 LoadUnit/StoreUnit §1.1 的 uop-record 行登记来源，要么从 Block §3.1 移除。

### F-27. bare `W1` 引用（集内 15 处 + 跨文件 1 处）撞上 parent "there is NO bare `W1`" 的自我声明
- 严重度: **Major**
- 类别: 多写漂移（引用完整性）
- 位置: 声明 `LSQv2_LSQParentCL_SubBlock_Spec.md:51`（"**there is NO bare `W1`**; the W1 set is W1a–W1g"）；引用方 `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:35`、`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:38`、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:41`、`LSQv2_VectorLSQ_SubBlock_Spec.md:5,41,49,61`、`LSQv2_StoreSetCL_SubBlock_Spec.md:5,47,48,85`、`LSQv2_MergeBuffer_SubBlock_Spec.md:62`、`LSQv2_LoadUnit_SubBlock_Spec.md:60`（"dispatch `check_inst`, W1"）、`LSQv2_Block_Spec.md:317`（`iq_dispatch_echo` **(W1's payload)**）、`LSQv2_TestbenchInjection_Spec.md:65`（TB 的 `emit_vec_uop` 以 bare W1 描述 insert→echo 路由）、跨文件 `IQ_Block_Spec.md:427`（"written by the dispatch echo (**W1**)"）。
- 证据: 每处引用的 callee 实际分别落在 W1a/W1b/W1c/W1d/W1e/W1f/W1g 之一，且 Block:317 的 "(W1's payload)" 与 parent W1g 冲突。
- 问题: parent 自称唯一 wiring home 却允许全家族用不存在的行号引用它；Block §3.1 自己也用 bare W1 标注 payload 归属，形成"权威用旧名"。
- 建议: Block:317 与 parent §3.1#1/§3.5(d) 先改为 W1g/W1a–W1f；随后 15 处子块/契约引用逐一改号；若刻意保留"W1 组"作为集合名，须在 parent:51 定义该集合名可被引用。

### F-28. `vsq_ids` 被登记进 §3.1 对外 "Status reads / out"，实为内部 W14 数据
- 严重度: **Major**
- 类别: 多写漂移（方向）+ 违反自身 internal-free 规则
- 位置: `LSQv2_Block_Spec.md:322` §3.1（"Status reads \| out \| combinational \| … `vsq_ids` (W14 `mdp_wakeup` payload field — the VSQ ids the wake names)"）、`:280`（"Internal LSQ interfaces … violation push/check, **dependents broadcast** … are free — not part of the contract"）；真实边 `LSQv2_LSQParentCL_SubBlock_Spec.md:76`（W14 StoreSet→LRQ，`mdp_wakeup(tid, vsq_ids ≤ DependentBroadcastWidth)`）、`:322` 对应的 §2.3:229；`LSQv2_StoreSetCL_SubBlock_Spec.md:41,58`；`LSQv2_LoadQueueReplay_SubBlock_Spec.md:48`；`LSQv2_Block_Spec.md:310`（对外 violation 边）与 §3.6:419。
- 证据: 一个纯内部 wake payload 被放进"out + 外部状态读"列，而同 preamble 宣布 dependents broadcast 不属于契约。
- 问题: 对外端口表混入内部 datum，方向（out of LSQ）与真实方向（StoreSet→LRQ，LSQ 内部）互斥。
- 建议: 唯一权威 = parent W14（内部）；从 §3.1:322 删除 `vsq_ids`，如需对外可见请在 §3.6 名单登记。

### F-29. `sb_setReg` 的 "vector-scoreboard variant" 在任何书写处都没有签名
- 严重度: **Major**
- 类别: 站点缺失（孤儿调用）
- 位置: `LSQv2_Block_Spec.md:316` §3.1（"vector dests use **the vector-scoreboard variant** (E4b) — ready-bit is per-uop-destination"）、`:413` §3.5(b)（"the per-uop-destination vector-scoreboard ready-bit"）、`:369`（`dest_vec_reg` 需求）；`LSQv2_LSQParentCL_SubBlock_Spec.md:77`（W15 "per-uop-destination vector scoreboard set"）、`:98` §1.3（"`sb_setReg` (+ vector variant, W15)"）；`LSQv2_MergeBuffer_SubBlock_Spec.md:59` §1.2（"the **per-uop-destination** vector-scoreboard set (Q40)"）；`LSQv2_LoadUnit_SubBlock_Spec.md:53` §1.2（v1 payload）。
- 证据: 四处提到该变体，零处给参数（`dest_vec_reg` vs `dest_phys_reg`? 宽度? 是否 per-uop 多播?）；scalar 变体只有 `(dest_phys_reg)`。
- 问题: 该 fire 是 vector load 完成的必要条件（Q40 语义），契约层却只存在名字，实现无法据文本确定字段与位宽。
- 建议: 唯一权威 = Block §3.1 `sb_setReg` 行补出两种变体的完整签名，W15/MB:59/LoadUnit:53 改引该行。

### F-30. `l1_data` 是 `translate_result` 八字段之一，却在 LSQ 侧零消费者
- 严重度: **Major**
- 类别: 孤儿定义
- 位置: `LSQv2_Block_Spec.md:300` §3.1（`translate_result(tag, paddr, fault, l1_hit, **l1_data**, memory_type, epoch, tlb_hint)`）、`:339` §3.3；对侧 `DTLBProbeCL_SubBlock_Spec.md:88` §1.6；消费者侧 `LSQv2_LoadUnit_SubBlock_Spec.md:41` §1.0 s1（"hit(`paddr, memory_type, l1_hit, epoch`)"——无 `l1_data`）、`:103` §2 `s1_l`、`:135` §3.2#1、`:252` §5（"only `l1_hit` crosses here"）；`LSQv2_StoreUnit_SubBlock_Spec.md`（0 命中）；TB `LSQv2_TestbenchInjection_Spec.md:132`（E2 responder 义务亦未列 l1_data）。
- 证据: 八字段的第 5 个在 14 个子块里没有任何读取点；D-Cache 数据另有 `dcache_load_resp`/`LoadDCacheResp` 通道（Block:308、LoadUnit:43,74）。
- 问题: L1 hit 数据的返回路径有两个候选载体（`translate_result.l1_data` vs `dcache_load_resp.data`），契约层未择一；`l1_data` 是死字段或有未登记的快速路径。
- 建议: 若 DTLB 投机返回数据，唯一权威 = Block §3.1 + LoadUnit §1.1 增加 s1 数据消费行；若不返回，删除该字段并在 §3.3 声明"L1 data 只经 `dcache_load_resp` 返回"。

### F-31. `violation_ack` 无消费站点，也没有声明它清除哪个状态
- 严重度: **Minor**
- 类别: 孤儿定义
- 位置: `LSQv2_Block_Spec.md:306` §3.1（`(tid)`，1/cycle）、`:324`（"`violation_ack`/`ic_squash`/`nonSpecInstReady` semantics unchanged"）、`:310`（sticky+ack）；`LSQv2_LSQParentCL_SubBlock_Spec.md:203`（§3.5 rule 3 只在被取代的 v1 规则里提到该名字）、`:113`（`state_violation_hold` FF）。
- 证据: 15 文件共 3 处出现，无任何站点说明"ack ⇒ 清 `state_violation_hold` / 清 class-pending bits"。
- 问题: sticky+ack 握手的一半没有落地机制，其余 §3.5 规则（rule 2/3/4）都以"pending 何时清"为前提。
- 建议: 唯一权威 = parent §3.5 增一条 rule（ack 清除位图与顺序），Block:306 行补 "consumer: Parent §3.5"。

### F-32. `dcache_*_resp` 的 bound 写作 "≥ port width, FIFO'd"，与 `ResponseBufferDepth=3` 无连接
- 严重度: **Minor**
- 类别: 速率声明不清
- 位置: `LSQv2_Block_Spec.md:308` §3.1（load/store/va_probe resp，Bound="≥ port width, FIFO'd"）、`:233` §2.3（`ResponseBufferDepth` \| 3 \| "D-Cache response FIFO depth"）；`LSQv2_LSQParentCL_SubBlock_Spec.md:73`（W11，无速率）、`:114`（`pending_*` "resp FIFOs"）；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:67` §1.3；`LSQv2_LoadUnit_SubBlock_Spec.md:43` §1.0 s3、`:173` §3.5（park 循环）。
- 证据: "≥ port width" 不是上界；深度 3 与 `DcacheReadPorts=3`/`DcacheWritePorts=1` 的关系（谁溢出、溢出是否丢响应）未在任何站点规定。
- 问题: 结合 §20 G-16 的 held-slot 规则（LRQ:45），响应溢出/丢弃会直接改变 slot 释放上界，但契约层没有背压声明。
- 建议: 唯一权威 = Block §2.3（把 `ResponseBufferDepth` 定义为 per-port 深度并给出满时的背压），§3.1:308 的 Bound 改为 "≤ `DcacheReadPorts`/`DcacheWritePorts` per cycle, FIFO depth `ResponseBufferDepth`"。

### F-33. `squashed_num`（计数语义）与 `squashed_sq_idx`（VSQ id 边界）被宣称为"同一量的两种拼法"
- 严重度: **Minor**
- 类别: 命名 / 多写漂移
- 位置: `LSQv2_Block_Spec.md:305`（PAR-23 seam note：两个拼法"in one quantity, bridged at Parent §3.2 order 8"）、`:588` §6.6；`LSQv2_LSQParentCL_SubBlock_Spec.md:162`（order 8：`squash(squashed_sq_idx, tid)`，"`squashed_sq_idx` is the boundary slot's emitted `vsq_snap` frontier"）、`:323` §8（"PAR-23 — CLOSED: BY DESIGN, no rename"）；`LSQv2_StoreSetCL_SubBlock_Spec.md:51`、`:19`（key migration 段）。
- 证据: v1 的 `squashed_num` 是"被 squash 的条数"，`vsq_snap` 是 VSQ-id 边界；两者只在"parent 会去读 ROB entry"这一未闭合假设下才等价（见 F-01）。
- 问题: 以"by design"关闭一个语义不等的名字，掩盖了 F-01 的真实缺口。
- 建议: 在 parent §3.2 order 8 保留换算说明并把等价性锚定到 Block §3.1 `ic_squash` 行的字段扩展上；Block:305 的 "one quantity" 改为 "one quantity **after the boundary-ROB-slot lookup**"。

### F-34. `uopIdx` 与 `uop_idx` 双拼写横跨 dispatch/execute/record 三层
- 严重度: **Minor**
- 类别: 命名
- 位置: `LSQv2_Block_Spec.md:356`（`VecLSQUop.uopIdx`）、`:353`（同一 bullet 内同时使用 `uopIdx` 与 "the uop's own slice is derived from `uop_idx`, which rides the port — one name, one meaning"）、`:383`（"consecutive `uopIdx`"）、`:392,393`（execute 端口用 `uop_idx`）；`LSQv2_LSQParentCL_SubBlock_Spec.md:59`（W1e `uopIdx`）、`:62`（W2 `uop_idx`）；`LSQv2_VectorLSQ_SubBlock_Spec.md:49,50,115,122`；`LSQv2_MergeBuffer_SubBlock_Spec.md:49`（"forwarded from `accept_vec_uop`'s own `uopIdx`"）；`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:38`（`enq_alloc` req 用 `uop_idx`）。
- 证据: 同一 dispatch 侧字段名在 Block/parent/VectorLSQ 为 `uopIdx`，在 execute 侧与 `uop_id` key 为 `uop_idx`；VSQ `enq_alloc`（parent W1a 也是 `uop_idx`）与 `VecLSQUop`（`uopIdx`）混用。
- 问题: Block:353 的 "one name, one meaning" 主张在同一段落即不成立；不影响位宽，但增加误接风险。
- 建议: 在模板 B.3 命名约定下统一为 `uop_idx`（snake），仅在 `VecLSQUop` 的历史字段保留别名并注明 alias 行（Block §0 已有 `sq_snap ≡ vsq_snap` 的先例格式）。

### F-35. `dcache_load_pa_req.data` 在读方向没有 producer 规则
- 严重度: **Minor**
- 类别: 字段语义不清
- 位置: `LSQv2_Block_Spec.md:312` §3.1（`LoadToDCacheReq(paddr, size, **data**, bank_map, idx, is_frag1, memory_type, cflow_hint)`，"`data` is the `VLENB`-wide cflow beat"）、`:313`（写方向的同名规则）、`:343` §3.4；`LSQv2_LoadUnit_SubBlock_Spec.md:74` §1.2（逐字重复）；返回路径 `LSQv2_Block_Spec.md:308`（`LoadDCacheResp(..., data, ...)`）、`LSQv2_LoadUnit_SubBlock_Spec.md:43`。
- 证据: 一条 read request 携带一个"beat 宽"的 `data` 输入字段，但没有任何站点说明 s2 发出时该字段填什么（写侧填 byte lanes，读侧无数据可填）。
- 问题: 与 §14 G-2 的"对称套用"叙述一致，但对称只适用于宽度，不适用于方向语义；`data` 在读 request 上是死字段（或应为 `data_out?`，正是文中被 struck 的旧形）。
- 建议: 唯一权威 = Block §3.1 该行，明确"read request 的 `data` 字段 reserved/ignored；返回数据只经 `LoadDCacheResp.data`"，或删除该字段。

### F-36. W 编号说明只覆盖 `W1a–W1f`，漏 `W1g`
- 严重度: **Editorial**
- 类别: 命名 / 内部一致性
- 位置: `LSQv2_LSQParentCL_SubBlock_Spec.md:51`（"**Numbering:** `W1a`–`W1f` carry the `a`–`f` suffixes because they are the per-callee split"）对照同段 `:51`（"there is NO bare `W1`; the W1 set is **W1a–W1g**"）与 `:61`（W1g 行）。
- 证据: 后缀字母解释与集合基数不一致（a–f 六字母 vs 七行）。
- 问题: 仅格式，但 census 是"必须与表同步"的索引（该行自己的要求），解释不全会让后续 W1h 追加失去规则。
- 建议: 改 "`W1a`–`W1g` carry the `a`–`g` suffixes"。

### F-37. VectorLSQ 的 "port-name reconciliation" 引用了不存在的 W1 行形式与不实的 W6b 先例
- 严重度: **Minor**
- 类别: 权威倒置
- 位置: `LSQv2_VectorLSQ_SubBlock_Spec.md:63`（Q1/ADR §18 convention："the parent's **W1 row** names the route (`enq_alloc(uop)`, generic because W1 fans out to VLQ/VSQ/VectorLSQ/StoreSetCL/NSQ) … Precedent in the set: LRQ declares `enqueue` while **W6b describes the same edge in prose**"）、`LSQv2_VectorLSQ_SubBlock_Spec.md:259` §8 #7；对照 `LSQv2_LSQParentCL_SubBlock_Spec.md:51`（无 bare W1）、`:55,56,59,60`（W1a/W1b/W1e/W1f 各自给出具体 callee 端口名，没有 `enq_alloc(uop)` 泛称行）、`:68`（W6b **逐字** 写 `LRQ enqueue(tid, reqs: …)`，非 prose）。
- 证据: 该 convention 的两条支撑引用都与现行 parent 文本不符。
- 问题: 以失效引用确立"a W-row names the wire, not the callee's port"这条豁免规则；F-27 的 bare W1 泛滥正是靠这条规则被正当化的。
- 建议: 把该 convention 的 home 移到 parent §1.2b 的 preamble（由 wiring 所有者声明），并用现存行号（W1a/W1b/W1e/W1f 与 W6b）重新举证；VectorLSQ:63/§8#7 改为引用该 preamble。

---

## 结论摘要（供主 agent）

- 覆盖率：52 个端口/方法名做了 count 级普查，46 条边做了站点级普查（Block §2.3/§2.6/§3/§7/§8 + parent §1/§2/§3 + 14 个子块 §1 全表）；子块 §2–§8 散文与 LSQ 边界对侧文件未全覆盖。
- 8 条 Blocker：F-01 squash ingress 缺字段、F-02 snoop→RAR 无 W 行、F-03 alloc_tlb_txn 归属互斥、F-04 RAW 三生产者 > 1 call、F-05 reserve_credits 容量互斥、F-06 PSQ zero-participation release 无端口名、F-07 VA-probe 三条目所有权/字段冲突、F-08 `iq_completion_port_width` TBD。
- 权威倒置总体结论：**未闭合**——Block §3.1 / 子块 §1.1 / parent §1.2b 三处都声称是同一批签名的权威（`write_addr`/`write_data`/`alloc_tlb_txn`/`execute_*`/`translate_req`），且 parent §1 的"verbatim binding"与"不重述签名"两条自我声明被自身 W2/W18a 违反，没有任何一处文本给出"外部契约 vs 内部 callee"的分工裁定。
- 孤儿定义（零调用/零消费）：`dcache_va_probe_resp`（全集仅 1 站点）、`l1_data`（LSQ 内零消费者）、`violation_ack`（无消费/无清除机制）、`dcache_va_probe_req`/`_pa`（LSQ 侧零生产零消费）、`sb_setReg` 的 vector variant（4 处提及、0 处签名）。
- 孤儿调用（使用未登记）：`snoop_inv→release`、`reissue_out→lrq_reissue`、`alloc_slot`（VectorLSQ→MB）、`set_reservation`、`sc_eval`、`set_barrier_processed`、cflow return beat/fault、`generation_hold`/`rar_full`/`raw_full` mesh 缺行、`ls_insts_free`、LoadUnit/StoreUnit `has_stale`、`write_addr` 无 §3.1 行。
