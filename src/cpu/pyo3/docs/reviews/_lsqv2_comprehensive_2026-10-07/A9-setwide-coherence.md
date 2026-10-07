# A9 — 全集合跨文件一致性专项（符号 / 参数 / 交叉引用 / 术语）

> **角色**：Analyzer（Phase 1）。本文**只交付分析结论**，未修改任何被评审的规格文件。
> **审计对象**：`src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md` 全 15 份（4008 行）。
> **权威参照**：`src/cpu/pyo3/docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`（237 行，下文简称 ADR）。
> **基线**：`eabc1d9e62`（干净）。
> **方法**：章节骨架全量抽取（15 份 heading 树）+ 全集合符号/参数 `grep` 计数矩阵 + 引用目标自动回验（按 heading 集合判定 `§x.y` 是否存在）+ 逐条人工复核。
> **本轮不重复结论（已确认关闭）**：`rar_reg` 全 16 处均为 strike/墓碑语境，无僵尸；`credit_return` 全 5 文件均为"载荷不含该字段"的否定语境；`xhold` / `UnalignQueue` 全为删除语境；`promoted(` 仅 1 处为 Block:700 的"删除 phantom"表述，其余为 `re-promoted`/promotion 散文；父块 `W6` 行已拆为 `W6a`/`W6b`，集合内**无**裸 `W6` 活引用（仅 parent:60/250 的引述与 LRQ:28 的"SPLIT"说明）。

---

## 专项 1 — 接口符号一致性

### 1.1 符号 → 出现点索引（核心符号全量；空白处 = 0 次）

| 符号 | Block | Parent | PSQ | VSQ | VLQ | LRQ | RAR | RAW | LoadUnit | StoreUnit | VectorLSQ | MergeBuffer | StoreSetCL | LQSupport | TB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `generation_alloc` | 1 | 1 |  |  |  | ✓ | 1 |  | ✓ |  |  |  |  |  |  |
| `uop_drained` |  | ✓ | ✓ | ✓ |  |  | 1 | 1 |  | 1 |  |  | ✓ |  |  |
| `set_executed` |  | ✓ | 1 | ✓ |  |  |  |  |  | ✓ |  |  |  |  |  |
| `set_store_delivery_done` |  | ✓ | ✓ | ✓ |  |  | 1 |  |  | ✓ | ✓ |  |  |  |  |
| `free_store` |  | ✓ |  | 1 |  |  |  |  |  |  |  |  | ✓ |  |  |
| `kill_real_complete` |  |  |  |  |  | ✓ |  |  | ✓ |  |  |  |  |  |  |
| `has_stale` |  |  |  |  |  | ✓ |  |  | ✓ | ✓ |  |  |  |  |  |
| `stale_count` |  |  |  |  |  | ✓ |  |  |  |  |  |  |  |  |  |
| `stale_epoch` | ✓ | ✓ |  |  |  | ✓ |  |  |  |  |  |  |  |  | ✓ |
| `tlb_hint_id` | ✓ | ✓ |  |  |  | ✓ |  |  | ✓ |  |  |  |  |  |  |
| `mdp_wakeup` |  | ✓ |  |  |  | ✓ |  |  | 1 |  |  |  | ✓ |  |  |
| `mark_store_addr_ready` |  | ✓ |  |  |  |  |  |  |  | ✓ |  |  | ✓ |  |  |
| `updateLFST`(废弃名) | ✓ | ✓ |  |  |  |  |  |  |  | ✓ |  |  | ✓ |  |  |
| `amo_old_value` | ✓ | ✓ | 1 |  |  |  |  |  | ✓ | ✓ |  |  |  |  |  |
| `vec_exec_context` | ✓ | ✓ |  |  | 1 |  |  |  | ✓ |  | ✓ | ✓ |  |  | ✓ |
| `mb_index` | ✓ | ✓ |  |  |  | ✓ |  |  | ✓ |  | ✓ | ✓ |  |  | ✓ |
| `lq_idx_of`(不存在) | 1 | 1 |  |  |  |  |  |  | 1 |  |  |  |  |  |  |
| `vsq_id_of` | ✓ | ✓ | ✓ | ✓ |  |  |  | ✓ |  |  |  |  |  |  |  |
| `age_matrix` |  | ✓ | ✓ | ✓ |  |  | 1 |  |  |  |  |  |  | ✓ |  |
| `sq_phys_idx` | ✓ | ✓ | ✓ | ✓ |  |  |  |  | ✓ | ✓ | ✓ |  | ✓ |  |  |
| `ps_idx` / `orb_idx` | ✓ |  | ✓ |  |  |  |  |  |  | ✓ |  |  | ✓ |  |  |
| `is_frag1` | ✓ | ✓ | ✓ |  |  |  | ✓ | ✓ | ✓ | ✓ |  |  |  |  | ✓ |
| `epoch` | ✓ | ✓ | ✓ | 1 |  | ✓ |  | ✓ | ✓ | ✓ |  |  |  |  | ✓ |
| `rar_reg`(已删) |  | 1 | 1 | 1 |  | ✓ | ✓ | 1 |  |  |  |  |  |  |  |
| `st_data_ready_vec`(已退役) | ✓ | ✓ | ✓ |  |  | ✓ |  |  | ✓ | 1 |  |  | 1 |  |  |

（✓ = 有规范语境；数字 = 仅 strike / 墓碑 / 引述语境；空白 = 0 次）

### 1.2 不一致清单

| # | 类型 | 符号 | 结论 |
|---|---|---|---|
| 1.1 | **孤儿（无消费者行）** | `stale_count` / `has_stale`（LRQ §1.3 的输出） | LRQ:68 声明"被父块的 `tlbi_sync_comp` 聚合消费 + 被 LoadUnit 的 `has_stale` OR 消费"，但 **parent 该文件 0 次出现** `has_stale`/`stale_count`（§1.2a 读网格无此行），**PSQ 亦 0 次**。见 F-01 |
| 1.2 | **孤儿（无生产者）** | PSQ/ORB 的 stale 计数 | Block §6.7 与 PSQ §3.9/§3.8 均称 `tlbi_sync_comp` = "LRQ/PSQ/ORB 三结构零 stale"，但 PSQ 未声明任何 stale 计数导出，parent 也未声明聚合行。同 F-01 |
| 1.3 | 同名不同义 | `sq_idx` vs `vsq_id` vs `sq_phys_idx` vs `producer_sq_idx` | 四个拼写指向**同一键空间**（VSQ id）。Block §0/§2 已声明"三者同一、legacy `sq_idx` 同义"，但 StoreSetCL:17 仍写"re-keyed to `sq_idx`/`rob_idx`"，其 §1.1 返回 `producer_sq_idx`/`ss_dep.sq_idx`，而 g-P2 后的规范名是 `vsq_id`（StoreSetCL §1.1 `alloc_store`/§3.3 已改）。同一文件内两套命名并存 |
| 1.4 | 同义不同名 | `raw_check_complete` / `raw-check-complete` / `check_complete` / `check-complete` | Block §0 的"canonical spelling"行已规定：符号形 `raw_check_complete`，散文连字符形 `raw-check-complete`，短形 `check_complete`；但 VSQ §3.2 #1b 的标题用 `check-complete`，parent §3.4 用 `raw_check_complete`，RAW §0 用 `raw_check_complete`。**功能等价，但"canonical 三形"本身违反 §7 sweep (d) 的"每个前沿/事实仅两种拼写"规则** |
| 1.5 | 僵尸（已确认无） | `rar_reg`、`credit_return`、`xhold`、`UnalignQueue`、`promoted()`、`st_data_ready_vec/ptr`、`updateLFST` | **全部为 strike / 墓碑 / 否定语境**，无活引用。本轮未发现新的僵尸符号 |
| 1.6 | 孤儿 | `lq_idx_of` | Block:678 自述"`lq_idx_of` = 0 occurrences set-wide"，且 §3.5(a) 的 H10 note 已由 `g-L15` 关闭（`lq_idx`/`mb_index` 走 `execute_vec_load` 载荷）。但 Block:678 的 PT-H10 residual 仍把这写成"未决"口吻，与 §3.5(a) H10 note 的"CLOSED"并列同文件 |
| 1.7 | 孤儿（无生产者） | VSQ §1.1 `uop_drained` 输入行 | parent W20 是生产者（PSQ 的 drain pop），VSQ §3.2 #1a 是消费者，StoreSetCL §4/§1.1 的 `free_store` 也挂在 W20→8b 上——**链路完整**。本项列为"已核对通过"以作对照 |
| 1.8 | 缺陷（消费者无生产者） | `epoch` 在 store 侧的 latch | `stale_epoch` 仅出现在 Block/parent/LRQ/TB；**PSQ 与 StoreUnit 0 次**。G-7 (ii) 的"条目在打标记时 latch epoch、与发布 level 比较后重武装"只落地在 load 侧（LRQ §2）。见 F-11 |

---

## 专项 2 — 参数定义漂移

### 2.1 Block §2 参数表 ↔ 使用点（双向核对；"未用"以 §2 定义名为准做全集合 grep）

| 参数 | Block §2 定义 | 使用点（文件数 / 关键处） | 判定 |
|---|---|---|---|
| `VLEN` | §2.1 = 128 | 全集合以公式引用，无裸常量 | 一致 |
| `VLENB` | §2.1 = `VLEN/8` | Block/PSQ/MergeBuffer/VectorLSQ/TB/LoadUnit/StoreUnit/Parent（8 份） | 一致 |
| `MaxFlowNum` | §2.1 = `VLEN/8` | 12 份 | 一致 |
| `uopNum` / `uopNum_max` | §2.1（clamp {1,2,4,8} / 8） | Block、MergeBuffer、VectorLSQ | 一致 |
| `NsLsElemW` | §2.1 = `ceil(log2(MaxFlowNum))+1` | Block、VectorLSQ | 一致 |
| `BankAddrW` | §2.1 = `log2(64/VLENB)` | Block、PSQ、MergeBuffer、LoadUnit、StoreUnit、TB | 一致 |
| `BytePresentW` | §2.1 = 64 | Block、PSQ | 一致 |
| `ElemDataW` | §2.1 = 64（标量形） | Block（G-2 后已明确"beat 不是这个宽度"） | 一致 |
| `ElemIdxW` | §2.1 — **自述"Declared-but-unconsumed"** | MergeBuffer §3.1 #2 明确 `elem_valid` **不**由 `elem_idx_inside_vd/(EEW/8)` 导出 | 定义但未用（已自我声明，L7） |
| `VLQSize` / `RARSize` / `RAWSize` | §2.2 = 120 / 96 / 56 | VLQ(7)/RAR(4)/RAW(5)/Block | 一致 |
| `LRQSize` | §2.2 = 120（独立旋钮） | Block/LRQ/RAR/RAW/VectorLSQ/VLQ/LQSupport | 一致 |
| `VSQSize` / `PSQSize` | §2.2 = 128 / 64 | VSQ(10)/PSQ(10)/Block/RAR/RAW/StoreSetCL/VLQ | 一致 |
| `ORBSize` | §2.2 = **16 = `PSQSize/4`**，同一行又称"**independent of `PSQSize`**" | Block/PSQ/Parent/LQSupport/VSQ | **自相矛盾**，见 F-07 |
| `PSQCredits` | §2.2 = `PSQSize+ORBSize` | Block/PSQ/Parent/StoreUnit/LQSupport | 一致 |
| `NSQSize` | §2.2 = `MaxFlowNum` = 16 | Block/Parent/PSQ/VSQ | 一致 |
| `MergeBufferSize` | §2.2 = 16 / 8 | Block、MergeBuffer | 一致 |
| `VStdEntries` | §2.2 = `uopNum_max` = 8 | Block/StoreUnit/VectorLSQ | 一致 |
| `VecUopEntries` | §2.2 = `uopNum_max` = 8 | Block/VectorLSQ/LoadUnit/TB | 一致 |
| `SSITEntries` / `LFSTEntries` / `strictResetPeriod` / `StoreSetClearThreshold` | §2.2 = 1024 / 64 / 8192 / 250000 | Block + StoreSetCL（§2 状态行 + §6 两个测试） | 一致 |
| `MaxThreads` | §2.1 width 表 = **1** | **仅 Block 一处**；其余 14 份从未出现 | 定义了、集合内几乎未用（S1a 已 tombstone，可接受） |
| `LoadPorts` / `storeAddrPorts` / `storeDataPorts` | §2.3 = 3 / 2 / 2 | 11 / 3 / 5 份 | 一致 |
| `VLoadPorts` | §2.3 = 1（"the shared vector-dispatch budget"，**VEC-2 名称是历史遗留**） | Block/LoadUnit/MergeBuffer/VectorLSQ/VLQ | 一致（命名问题已 flag，未改） |
| `VStoreAddrPorts` / `VStoreDataPorts` | §2.3 = 1 / 1 | Block/StoreUnit/Parent | 一致 |
| `DcacheWritePorts` (= K) | §2.3 = 1 | Block/Parent/PSQ/StoreUnit/VectorLSQ/TB | 一致 |
| `DTLBPorts` | §2.3 = **7**（ADR §15 R3 的 requester census） | Block/Parent/StoreUnit | 一致；**但 census 依赖 `LoadPorts+storeAddrPorts+VStoreAddrPorts+1`，而 §2.3 同段的文字推导把"6 个 translate_req 边"说成 `LoadPorts(3)+storeAddrPorts(2)+VStoreAddrPorts(1)`，再加 entry-driven 1 = 7；`VLoadPorts` 被显式排除。StoreUnit 的 §1.2 translate_req 行需与之对齐**（已对齐，列为通过） |
| `FlowIssueRate` | §2.3 = 1（generation pacer） | Block/Parent/LRQ/LoadUnit/PSQ/VectorLSQ/VSQ/LQSupport | 一致 |
| `LoadInsertPorts`/`StoreInsertPorts` | §2.3 = 4 / 4 | Block/Parent | 一致 |
| `DependentBroadcastWidth` | §2.3 = 4 | Block/Parent/StoreSetCL | 一致 |
| `DcacheReadPorts` / `ResponseBufferDepth` / `NumFUs_Mem` | §2.3 = 3 / 3 / 5 | Block（个别） | 一致 |
| **Vector-store LFST enable** | §2.3 = 0（= `slvpredctl.VEC_LFST_ENABLE` bit 9，`0x5C2`） | Block §2.3 + StoreSetCL §5 | 一致 |

### 2.2 未在 Block §2 定义却被使用 / Block §2 未定义

- **`P0Slots` (= `MaxFlowNum + storeAddrPorts`)**：RAW §2 的 `nuke_pipe.p0[0 .. P0Slots-1]` 行新引入的容量常量，**Block §2.2/§2.3 无此行**，且它是 `store_addr_writeback` 调用界的派生量。→ 违反 "Block §2 is the single source of every constant"（**M**）。
- **`k`（generation 集合宽度，`k ≤ MaxFlowNum`）**：parent W6a / LRQ §1.1 / LoadUnit §3.1a #3 三处使用，无 Block §2 行；它以 `FlowIssueRate` 与 `alloc_width = MaxFlowNum` 为界，属"派生量"，但同 `P0Slots` 一样未登记。→ **m**。
- **`psLsElem ≤ MaxFlowNum`** 的 slot 界（PSQ §3.1 / StoreUnit §3.2 #1a）是 Block §2.6 约束的实例化，有据可依 → 通过。
- Block §2 定义但**从未被使用**：`ElemIdxW`（自我声明）、`MaxThreads`（仅 Block 自身）。

### 2.3 三个已知可疑点的确定结论

| 项 | 结论 |
|---|---|
| **`nsLsElem`（标量经 §15 R4 翻倍为 2）** | **半落地**。Block §0（Flow 行、nsLsElem 行、I1、I15）、§2.6、§6.2 step 1、§7（split-law complement）共 5 处，PSQ §0/§3.0/§3.1、VSQ §2（`entries[i].nsLsElem`）/§3.1 #1、parent（1 处）均已承载。**但 StoreUnit（`write_addr` 的 `nsLsElem` 字段生产者，且 §3.6 是判定"1 cflow 还是 2 cflow"的地方）0 处；VectorLSQ（flowNum 公式与 §3.5(a) assertion #1 的宿主）0 处；TestbenchInjection（`credit_conservation_counter` 断言"reserved − STA-released − drained = 0"）0 处；LQSupport 0 处。** 即：10 份消费/生产 `nsLsElem` 的文件中只有 4 份承载"标量=2"。见 F-04 |
| **`ORBSize`** | **同一行自相矛盾**。Block §2.2 的 ORB 行同时写 (a) "its size is a constant for the dispatch→STA window only, **independent of `PSQSize`** (ADR 0043 §2)" 与 (b) "**Sized by ADR §17: `ORBSize = PSQSize/4`** — 16 parity / 4 scaled"，并以"`PSQCredits ≥ MaxFlowNum`"作为 (b) 的正当性。矛盾源头在 ADR 本身（§2 vs §17）。PSQ §0/§2/§3.0 只继承了 (b) 的公式，未继承 (a) 的"独立"表述 → 集合内漂移。见 F-07 |
| **`psLsElem`** | 一致。7 份出现（Block/Parent/PSQ/StoreUnit/VectorLSQ/VSQ/LQSupport/TB），全部在 `psLsElem ≤ nsLsElem` 与 STA 释放 `nsLsElem − psLsElem` 的同一语义下使用。 |

---

## 专项 3 — 交叉引用完整性（悬空引用）

### 3.1 全量悬空引用清单（逐条回验 heading 集合）

| # | 引用点 | 引用目标 | 目标是否存在 | 判定 |
|---|---|---|---|---|
| D-01 | `LSQv2_Block_Spec.md:48`（§0 **VSQ-id frontiers** 行） | `PSQ §3.1a` | **不存在**（PSQ 只有 §3.0–§3.9） | 悬空 |
| D-02 | `LSQv2_Block_Spec.md:687`（§8 struck-row 表） | `PSQ §3.1a` | **不存在** | 悬空 |
| D-03 | `LSQv2_LoadQueueReplay_SubBlock_Spec.md:28` | `parent §1.2` | **不存在**（parent 已拆为 §1.2a / §1.2b） | 悬空 |
| D-04 | `LSQv2_MergeBuffer_SubBlock_Spec.md:20` | `LSQParentCL §1.2` | 不存在 | 悬空 |
| D-05 | `LSQv2_MergeBuffer_SubBlock_Spec.md:47`（`vec_exec_context` 行） | `LSQParentCL §1.2` W2a | 不存在（W2a 在 **§1.2b**） | 悬空 |
| D-06 | `LSQv2_MergeBuffer_SubBlock_Spec.md:227` | `LSQParentCL §1.2` | 不存在 | 悬空 |
| D-07 | `LSQv2_StoreSetCL_SubBlock_Spec.md:16` | `parent §1.2` W1 | 不存在（W1 在 **§1.2b**） | 悬空 |
| D-08 | `LSQv2_VectorLSQ_SubBlock_Spec.md:230` | `LSQParentCL §1.2`（实际锚 `LSQv2_…md:74`） | 不存在（74 行 = **§1.2b** 的 W18a 行） | 悬空 |
| D-09 | `LSQv2_VectorLSQ_SubBlock_Spec.md:231` | `Block §1.2` | **不存在**（Block §1 无子节） | 悬空 |
| D-10 | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:35` | `parent §1.2` | 不存在 | 悬空（strike 行内） |
| D-11 | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:196` | `parent §1.2` | 不存在 | 悬空 |
| D-12 | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:86` | `MergeBuffer §4` | 存在，但 **§4 = Timing 表，无编号条目** | 悬空（指不到内容） |
| D-13 | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:121` | `MergeBuffer §4 #7` | **不存在**（应为 `MergeBuffer §3.4 #7`） | 悬空 |

**悬空引用合计：13 处**（`PSQ §3.1a` ×2、`parent/LSQParentCL §1.2` ×8、`Block §1.2` ×1、`MergeBuffer §4/#7` ×2）。

### 3.2 已知线索的确定结论

| 线索 | 结论 |
|---|---|
| Block:48 与 Block:687 的 `PSQ §3.1a` | **确认悬空**。PSQ 的 §3 结构为 3.0/3.1/3.2/3.3/3.4/3.5/3.6/3.7/3.8/3.9，无 §3.1a。两处都在讲 barrier 子句的承载方；真正的承载点是 **PSQ §3.8**（Ordering frontiers，其 `st_addr_ready` bullet 逐字带 barrier 子句）与 **VSQ §3.6 #2/#3**。 |
| RAW §0:32 自引 §3.3 | **不悬空**（RAW §3.3 = Store-side violation detection，存在）。RAW §0:32 的实际内容是 `reader_guard` 的 P0–P3 四站点说明，其自引仍指向 §3.3，语义正确。 |
| RAR §3.4:110 引 `StoreSetCL:17` / `parent §1.2a` | `parent §1.2a` **存在**（合规）；`StoreSetCL:17` 是**行号引用**（见 3.3），且该行讲的是"seqnum 键 → `sq_idx`/`rob_idx` 迁移"，并不支撑 RAR 引用的命题"a per-uop key is mandatory under D-1=B" → **引用偏题**（m）。 |
| VLQ §3.2 #2 / §3.5 引 `MergeBuffer §4 #7` | **确认悬空**（§3.5 处写作 `MergeBuffer §4 #7`，§3.2 处写作 `MergeBuffer §4`）。正确目标 = **MergeBuffer §3.4 #7**（"The load's R2/R3 mirror — a parked uop holds its VLQ entry open"）。 |
| ADR 0043 与子块的 `W6` | **已解决**：parent 的 W 表只有 `W6a`（`generation_alloc` 生边）与 `W6b`（s3 fate 边）。集合内裸 `W6` 仅剩 3 处，全是"已拆分"的引述/说明（parent:60 的 W6a 行内历史引述、parent:250 的 delta 文本、LRQ:28 的 "Parent W6 (SPLIT — W6a/W6b)"）。**无活引用**。 |

### 3.3 违反"引章节、不引行号"约定

| 引用行 | 记号 | 回验 |
|---|---|---|
| Block:125 | `RAW:34`、`RAR:32` | **过期**（两行均为空行；`RawIdxW`/`RarIdxW` 现分别在 RAW:37/RAR:35 的 width 说明里） |
| Block:126 | `RAW:34` | 同上，过期 |
| Block:127 / :128 | `StoreSetCL:29` ×3 | **过期**（空行；实际 width 说明在 StoreSetCL:30） |
| Block:269 | `Parent:25` | 存在但非被引的行内容，可疑 |
| Block:581 | `RAW:34`×3、`RAR:32`×3、`StoreSetCL:29` | 全部过期 |
| Block:582 | `StoreSetCL:119`（✓ 正确）、`Block:519`（**过期**，空行）、`Block:130`（✓ 正确）、`VLQ:188`×2（**过期**，实际在 **VLQ:192**） | 5 记号中 3 个过期 |
| Block:682 | `RAW:34`、`RAR:32`、`StoreSetCL:29`、`RAW:34`、`RAR:32` | 全部过期 |
| RAR:110 | `StoreSetCL:17` | 存在，但内容偏题 |
| PSQ:166 | `LoadUnit:79` | **过期**（79 行 = `lsq_execute_resp` 行，非被引的"byte-key set from the reverse bank map"） |
| PSQ:218 | `RAW:41`×2、`RAW:102` | **均过期**（41 = 表头；102 是 `is_not_before(visibility…)` 释放式，不是被引的 `is_after(…rob_idx…)`，且后者已被 G-1 AMENDMENT 弃用） |
| VSQ:101 | `VSQ:94` | **过期**（空行；自引"clear `allocated` at retire"的 struck 文本） |
| VectorLSQ:230 | `LSQv2_LSQParentCL_SubBlock_Spec.md:74` | ✓ 正确（W18a 行），但以 `文件:行号` 形式 |
| Parent:254 | `Rename_Block_Spec.md:334` | 跨到 v1 外部规格的行号引用 |

**统计：14 个引用行、约 32 个 `Name:NN` 记号违反"引章节不引行号"约定；其中 10 个记号经回验已过期（指向空行或错误行）。**

---

## 专项 4 — 事件 / 状态 / 术语一致性

### 4.1 「几个前沿」全集合清单

| 文件 | 前沿提法 | 枚举 | 是否含 `data_ready` | 判定 |
|---|---|---|---|---|
| ADR §16 `g-L11` | 裁定第五个 `data_ready_frontier` | — | ✓ | 权威=5 |
| Block §0 / §3.6 / I17 / §7 | "**The five** ordering frontiers"（:48/:79/:378/:556/:582/:645） | 5 | ✓ | 一致 |
| Parent §3.4 / §1.2a / §8 | "**The frontier count is FIVE** … a reader who finds 'four' anywhere in the set has a stale copy"（:145/:275） | 5 | ✓ | 一致 |
| VSQ §0 / §2 | 五（:11/:19） | 5 | ✓ | 一致 |
| LRQ §1.2 / §3.2a | 五（:25，明写 "the **fifth**, ADR §16 `g-L11`, RULED"） | 5 | ✓ | 一致 |
| LoadUnit §1.3 / §3.3 | 消费侧（visibility + st_addr_ready + data_ready） | — | ✓（5 次） | 一致 |
| **PSQ §3.8** | "**The four** ordering frontiers — `st_addr_ready`, `drain`, `visibility`, `retire_ready`" | **4** | 仅以括号"a fifth sibling … enumerated at §1.2"排除在本节外 | **不一致**（措辞自洽但与 parent 的"读到 four 就是旧副本"直接冲突） |
| PSQ §1.2 / §8 | "the **four** VSQ-id prefix pointers"；`retire_ready` 称 "its 4th pointer"（:328） | 4 | 作为"第五同胞折叠"提及 | 同上 |
| **TestbenchInjection** | 采样器 `drain_frontier_sample` / `visibility_frontier_sample` / `retire_ready_frontier_sample`（称"the **fourth** sampler"） | **≤4** | **0 次**（`data_ready` 与 `g-L11` 在该文件均为 0） | **不一致**：第五个前沿在 TB 不可观测 |
| RAW / RAR / VLQ / MergeBuffer / VectorLSQ / LQSupport | 只消费 `st_addr_ready`+`visibility`（RAW 另有 diagnostic read），未做个数声明 | — | 0 次（除 RAW/LRQ 的 C_RAW 侧） | 中性（无消费者义务） |

**结论：集合内"几个前沿"的事实分布为——Block/Parent/VSQ/LRQ/LoadUnit/StoreUnit = 5；PSQ = 4（+括号排除第五）；TestbenchInjection = 停在 4（且实测只采样 3 个前沿 + retire_ready）；其余 6 份未声明。**

### 4.2 核心术语的"定义来源可追溯性"

| 术语 | Block §0 是否定义 | 是否有唯一权威 | 用了术语却给不出定义来源的文件 |
|---|---|---|---|
| `cflow` | ✓（"Cflow (coalesced flow)" 行） | ✓（Block §0；机制家在 StoreUnit §3.1a / LoadUnit §3.1a） | 无（15 份均显式回指） |
| `ORB` | ✓（ORB 行） | ✓（Block §3.6 指 PSQ 为 spec home；PSQ §3.6） | 无 |
| `VSQ id`（age key） | ✓（"VSQ id (age key)" 行 + `sq_phys_idx` 行） | ✓；但存在 4 种拼写（1.3） | StoreSetCL 的 `sq_idx`/`producer_sq_idx` 未回指 Block §0 的 `sq_phys_idx` 行 |
| `visibility frontier` | ✓（I18 + §3.6） | ✓ | 无 |
| `is_before` / `is_not_before` | ✓（§0 唯一定义，MC-11） | ✓（~71 处使用全部回指） | 无（VLQ §3.5 明写"cited, not redefined"） |
| `epoch` | 分散（§3.3/§6.7/§3.6 的 G-7(ii)） | **半**：(i) per-request `tlb_hint_id` 匹配；(ii) per-tid epoch LEVEL。两个 carrier 已在 Block/parent/LRQ/TB 落地 | **PSQ / StoreUnit 0 次 `stale_epoch`** → store 侧 stale 重武装的 latch 值无来源（F-11） |
| `generation` | 两种语义混用 | ✗ | (a) cflow generation 事件（LRQ/LoadUnit/Block/parent）；(b) ADR 0042 的 "generation tag on `sq_snap`" 备选方案（Block §0 I19 / VSQ §3.3b）。两者在同一批文件里同形不同义，仅靠上下文区分 |
| `tag` | ADR 0022 `[is_sq:1][is_frag1:1][idx:N]` | ✓（Block §2.1 `ReqTagW` 行） | 无；但 `is_frag1` 的"store 侧永为 0、LOAD-ONLY"在 Block §2.1 的 note 与 §3.4/§6.2 反复重述，RAW/RAR 两份仍把 `is_frag1` 与 store 侧并列提及（均为删除语境） |

### 4.3 其余跨文件状态一致性

- `retire_ready` 的 SETTLED ESCAPE（G-3 AMENDMENT）：Block §0/§2.6/§3.6、PSQ §3.4/§3.8、VSQ §3.2 #1a/#1b、Parent §3.4、TB §4 #4/§6 六处一致承载 → 通过。
- `data_ready` 的"no barrier clause / (with store bytes) / settled escape"三条款：Block §3.6 明写为 **Block 的推断**（"the ADR names the frontier … but not the (with store bytes) restriction…"），parent §3.4 复述并标注"Scope caveat"。两处一致 → 通过（但它是推断而非裁定，值得在 ADR 侧补一条）。
- 章节编号乱序：VSQ 的 **§3.3b 排在 §3.3a 之前**；LRQ 的 **§3.2a 排在 §3.2 之前** → 引用"§3.3"易歧义（m）。

---

## 发现清单

### B — 会导出错误实现

**[B-1] `tlbi_sync_comp` 的 PSQ/ORB 半边没有生产者，也没有父块聚合行**
涉及：`LSQv2_Block_Spec.md` §3.1 / §6.7 · `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §3.9 · `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §1.3 · `LSQv2_LSQParentCL_SubBlock_Spec.md` §1.2a / §3.4
```
Block §6.7: `tlbi_sync_comp` asserts at zero stale entries across LRQ/PSQ/ORB (the parent aggregates).
PSQ §3.9:   tlbi_sync_comp asserts at zero stale entries across LRQ/PSQ/ORB (the parent aggregates).
LRQ §1.3:   stale_count[tid] = the number of entries with stale set; has_stale[tid] = stale_count != 0.
            Consumed by the parent's tlbi_sync_comp aggregation (Block §6.7) and by LoadUnit's has_stale OR.
```
为什么错：`has_stale`/`stale_count` 在 **parent 与 PSQ 两文件中出现 0 次**——LRQ 声明了导出，父块的读网格（§1.2a）没有对应行，PSQ/ORB 根本没有导出。按此实现，`tlbi_sync_comp` 只能在 LRQ 归零时置起，而 PSQ/ORB 仍有 stale 项 → TLBI 同步序列提前结束，这是对外的 frozen 端口（`Block §3.1` `tlbi_sync_comp out`）。
纠正方向：在 PSQ §1.2 增加与 LRQ §1.3 同形的 `stale_count`/`has_stale` 导出（PSQ+ORB 合计），在 parent §1.2a 读网格增加对应行并在 §3.4 的 `tlbi_sync_comp` 行写出"LRQ.has_stale ∧ PSQ.has_stale"的合取；补一个 `test_tlbi_sync_sources.py` 断言三结构各自有源。

**[B-2] PSQ §3.9 仍以已废弃的 `rob_idx` 年龄比较为论证，并指向两个过期行号**
涉及：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §3.9（:218） · `LSQv2_LoadQueueRAW_SubBlock_Spec.md` §2/§3.3
```
PSQ:218 … while RAW's `store_addr_writeback` payload and its **P0 age compare** are written in
terms of `rob_idx` (`RAW:41`/`RAW:102`'s `is_after(entries[i].rob_idx, S.rob_idx)`) — so a fire
keyed on `rob_idx` is **unformable here** … **Adopted resolution …: RAW's age compare is
re-keyed on `vsq_id` for this fire site.**
```
为什么错：G-1 的 AMENDMENT（MC-13）已经把 RAW 的 P0 年龄比较换成 `is_after(entries[i].sq_snap, S.vsq_id)`，并在 **RAW §2 的 `entries[i].rob_idx` 行**（"NOT the age operand"）与 §3.3 P0 落地。PSQ §3.9 仍把废弃形式当作"现行 RAW 文本"来论证，并把读者指向 `RAW:41`（表头）与 `RAW:102`（那是 `is_not_before(visibility_frontier, …)` 释放式，与被引内容无关）。实现者照 PSQ §3.9 会把 P0 写成 `rob_idx` 键，在两个 PSQ 侧 fire 站点上不可成形 → `raw_check_complete` 在普通 TLB-miss 路径上不可满足，ROB 头卡死。
纠正方向：把 PSQ §3.9 的引文改成"RAW 的**修订前**形式"，并改为章节引用（`RAW §2` 的 `entries[i].rob_idx` 行 / `RAW §3.3` P0），同时加一句"当前形式为 `is_after(entry.sq_snap, S.vsq_id)`，见 RAW §2/§3.3"。

**[B-3] 悬空 `PSQ §3.1a`：barrier 子句的"两个已逐字承载的消费方"指不到权威行**
涉及：`LSQv2_Block_Spec.md` §0 **VSQ-id frontiers** 行（:48）与 §8（:687） · `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`（无 §3.1a）
```
Block:48 … **H20/PT-H20: this clause belongs on THIS row, which is the family's vocabulary so a
sub-spec adopting it adopts the whole rule** … the two consumers that already carry it verbatim
are PSQ §3.1a and the parent §3.4 `st_addr_ready_frontier` row.
```
为什么错：PSQ 无 §3.1a（只有 §3.0–§3.9）。Block §0 自述是"集合的词汇权威"，它把 barrier 子句的两处承载点之一指到一个不存在的行 → 实现 FENCE/aq 占位符的"前沿不被空洞越过"时，读者无法定位权威文本，最可能的结果是只实现 parent 侧而漏掉 PSQ §3.8 的 `st_addr_ready` bullet（该 bullet 才是逐字承载者），于是 stale/Nacked 或占位符场景下的 `st_addr_ready` 越过未处理的 barrier。
纠正方向：改指 `PSQ §3.8`（其 `st_addr_ready` bullet 逐字带 barrier 子句）与 `VSQ §3.6 #2/#3`（flag 的持有者）；或在 PSQ 增补一个 §3.1a 小节承载该子句。两处 Block 引用同步修。

**[B-4] 标量 store 的 `nsLsElem = 2`（ADR §15 R4）未传播到 StoreUnit / VectorLSQ / TestbenchInjection**
涉及：`LSQv2_Block_Spec.md` §0/§2.6/§6.2/§7 · `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §0/§3.0 · `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` §2/§3.1 · `LSQv2_LSQParentCL_SubBlock_Spec.md` W1 · **缺失**：`LSQv2_StoreUnit_SubBlock_Spec.md` §1.2/§3.2/§3.6 · `LSQv2_VectorLSQ_SubBlock_Spec.md` §2 · `LSQv2_TestbenchInjection_Spec.md` §4 #4
```
Block §6.2 step 1: **nsLsElem = 2 for EVERY scalar store** (ADR §15 R4: alignment is
runtime-unknowable at dispatch …; an **aligned** store forms one cflow at STA and releases the
second credit via nsLsElem − psLsElem)
StoreUnit §1.2: PSQ `write_addr` | … the cflow slot set: `(vsq_id, nsLsElem, slots[...])`
   → 全文 8 处 nsLsElem，无一处出现标量 = 2
TB §4 #4:  **`credit_conservation_counter`** (per-uop `nsLsElem` reserved − STA-released −
   drained = 0 — the R2 conservation check …)
```
为什么错：StoreUnit 是 `write_addr` 的 `nsLsElem` 字段生产者，也是 §3.6 判定"1 cflow 还是 2 cflow"的地方；它若不知道静态预留是 2，就会按 1 发，`nsLsElem − psLsElem` 对 line-crossing 情形算成 −1（越界释放），对 aligned 情形释放 0（泄漏每 store 1 credit）。VectorLSQ 的 §3.5(a) assertion #1 与 TB 的守恒断言同此。这正是 ADR §15 R4 明确记录的"accepted cost"。
纠正方向：在 StoreUnit §1.2 的 `write_addr` 行与 §3.6 增一句"scalar store 的 `nsLsElem = 2`（Block §0 / ADR §15 R4），STA 按实际 cflow 数释放 `nsLsElem − psLsElem`"；VectorLSQ §2 的 flowNum 表补一行标量情形；TB 的 `credit_conservation_counter` 描述与 `test_responder_memtype.py` 增"aligned scalar store 后计数器回到派发前值"与"line-crossing 释放 2"两断言。

### M — 会误导

**[M-5] 「四个前沿 vs 五个前沿」在 PSQ 与 Block/Parent 之间直接冲突**
涉及：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §3.8（:203）与 §1.2（:52） · `LSQv2_LSQParentCL_SubBlock_Spec.md` §3.4（:145）
```
PSQ:203  The **four** ordering frontiers — `st_addr_ready`, `drain`, `visibility`, `retire_ready`
         — are **VSQ-id prefix pointers** … (**A fifth sibling, ADR §16 `g-L11`'s `data_ready`,
         is the same pattern over this structure's per-entry `dataValid` fact …)
Parent:145 **The frontier count is FIVE** … ; a reader who finds "four" anywhere in the set has
         a stale copy (Block §0/§3.6 both state five)
```
为什么错：parent 明确把"集合内任何 four"判为旧副本，PSQ §3.8 恰恰是那个 four；PSQ §1.2 也写"the **four** VSQ-id prefix pointers"，§8 :328 写 `retire_ready` 是 "its 4th pointer"。PSQ 的括号排除虽自洽，但与集合权威文本的判定规则相反，读者会误判哪份是旧副本。
纠正方向：PSQ §3.8 改为"the five …；其中 `data_ready` 由本结构的 `dataValid` 折叠、定义与生产者/消费者见 §1.2/Block §3.6"，并把 §1.2 的"four"同步为"five（本节由本结构 residency/drain/check-complete 事实直接驱动的是前四个）"。

**[M-6] TestbenchInjection 的采样器停在 `retire_ready`，第五个前沿在 TB 完全不可观测**
涉及：`LSQv2_TestbenchInjection_Spec.md` §0/§4 #4/§6
```
TB §0:18  **G-3** — … the TB's `drain_frontier_sample`/`visibility_frontier_sample` probes gain the
         **fourth** sampler (`retire_ready_frontier_sample`, §4 #4) …
（该文件中 `data_ready` = 0 次，`g-L11` = 0 次）
```
为什么错：Block §7 的 `g-21` 单调性义务要求**五个**前沿都可断言，且 `data_ready` 的 (d) 条款专门要求"data 路径单独驱动 `data_ready`，且不得同时牵动 `visibility`/`st_addr_ready`"。TB 没有 `data_ready_frontier_sample`，`C_FF` 在 `data` 落地即唤醒（早于 drain）这条被裁定的行为在 TB 无法验证。
纠正方向：TB §4 #4 增 `data_ready_frontier_sample`，§6 增 `test_data_ready_sampler.py`（断言 data 落地唤醒早于同一 store 的 drain，且 `has_exception`/`sc_failed` 的 store 不得钉住该前沿）。

**[M-7] `ORBSize` 同一行内"independent of `PSQSize`"与"`= PSQSize/4`"并存**
涉及：`LSQv2_Block_Spec.md` §2.2 ORB 行（:166）与 tier 表（:184） · `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §0/§2/§3.0 · ADR §2 vs §17
```
Block:166 … its size is a constant for the dispatch→STA window only, independent of `PSQSize`
         (ADR 0043 §2); … **Sized by ADR §17 (`[g-2]` closed): `ORBSize = PSQSize/4`** — 16 at the
         VLEN=128 parity point … *Consistency note:* … `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum`
```
为什么错：一句说与 `PSQSize` 无关，一句把它定义成 `PSQSize/4`；矛盾源自 ADR 自身（§2 "independent of PSQSize" vs §17 "ORBSize = PSQSize/4"）。PSQ/VSQ 只继承了后者，读者无法判断 scaling 时该保持"1/4"还是"常量"——VLEN tier 表已经按 1/4 推了（32/64），说明实际采用的是后者，但前者的文字仍在权威行里。
纠正方向：在 Block §2.2 的 ORB 行把 ADR §2 的"independent"限定为"其语义是 dispatch→STA 窗口常量（不随 PSQ 占用变化）"，并显式声明"其取值由 ADR §17 定为 `PSQSize/4`"，两句话归一；建议同步在 ADR 侧加一条澄清。

**[M-8] 9 处仍引用已不存在的 `parent §1.2`（parent 已拆为 §1.2a / §1.2b），另 1 处 `Block §1.2`**
涉及：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:28` · `LSQv2_MergeBuffer_SubBlock_Spec.md:20/47/227` · `LSQv2_StoreSetCL_SubBlock_Spec.md:16` · `LSQv2_VectorLSQ_SubBlock_Spec.md:230/231` · `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:35/196`
```
MB:47  | `vec_exec_context` | **Parent W2a row** (LSQParentCL §1.2 W2a; fired on the
       `execute_vec_load` edge) — **M17: ONE producer** | …
```
为什么错：parent 的 §1.2 已拆为 §1.2a（组合读网格）与 §1.2b（内部接线表）；`W2a` 落在 **§1.2b**。引用 `§1.2` 使读者落到 §1.2a/§1.2b 之间的空档，其中 3 处（MB:47、StoreSetCL:16、VectorLSQ:230）明确是在定位某个 W-row，风险最大。另 VectorLSQ:231 的 `Block §1.2` 也不存在（Block §1 无子节）。
纠正方向：把这 9 处改为 `parent §1.2b`（W-row）或 `parent §1.2a`（读网格），按被引内容择一；VectorLSQ:231 的 `Block §1.2` 改指 `Block §2.3`（VLoadPorts 行 / L10 note）。

**[M-9] VLQ 引 `MergeBuffer §4 #7` 指不到内容**
涉及：`LSQv2_VirtualLoadQueue_SubBlock_Spec.md` §3.3（:86）与 §3.5（:121）
```
VLQ:86   … a **parked** uop (or an unfillable vector bitmap) **holds the VLQ entry open** …
         (MergeBuffer §4) —
VLQ:121  … its cflows die in the pipeline … (MergeBuffer §4 #7),
```
为什么错：MergeBuffer 的 `## 4. Timing` 是一张 6 行的延迟表，**没有编号条目、没有 #7**。VLQ 想引的是"parked uop 持有 VLQ 条目"这条，位于 **MergeBuffer §3.4 #7**。引用落空后，VLQ 的 park 语义失去权威支撑（而这正是 `ld_wb_ptr` 定义与 RAR 注册条件的基础）。
纠正方向：两处改为 `MergeBuffer §3.4 #7`。

**[M-10] `P0Slots` 与 `k` 两个派生容量常量未登记进 Block §2**
涉及：`LSQv2_LoadQueueRAW_SubBlock_Spec.md` §2（`nuke_pipe.p0`） · `LSQv2_LSQParentCL_SubBlock_Spec.md` W6a · `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §1.1 · `LSQv2_LoadUnit_SubBlock_Spec.md` §3.1a #3
```
RAW §2: `nuke_pipe.p0[0 .. P0Slots-1]` with **`P0Slots = MaxFlowNum + storeAddrPorts`** (the
        call's own bound …), plus `p0_occupied` … and `p0_age`
```
为什么错：`P0Slots` 是一个新的结构容量（决定 RAW 检测流水线的 staging 深度），Block §2.2/§2.3 无此行，违反 "Block §2 is the single source of every constant"；它由 `store_addr_writeback` 的调用界派生，若 `storeAddrPorts` 重调，两处要同步但没有单一来源。`k`（generation 集合宽度，`k ≤ MaxFlowNum`）同理，三处使用、零处定义。
纠正方向：Block §2.3 增 `P0Slots` 行（= `MaxFlowNum + storeAddrPorts`，注明是 RAW P0 阵列深度，由 `store_addr_writeback` 的调用界派生）；`k` 在 `FlowIssueRate` 行下加一句派生说明（= 本周期生成的 cflow 数，≤ `MaxFlowNum`）。

**[M-11] store 侧 stale 重武装缺 `stale_epoch` latch**
涉及：ADR §14 G-7(ii) · `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §3.9 · `LSQv2_StoreUnit_SubBlock_Spec.md` §3.8 · `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §2/§3.6
```
G-7(ii)  … an entry latches `stale_epoch` at mark time and re-arms iff ≠ (the published level)
PSQ §3.9 … matching responses by **ADR 0022 tag + epoch** … the fresh result clears the mark
           （PSQ 全文 `stale_epoch` = 0 次）
```
为什么错：`stale_epoch` 只在 Block/parent/LRQ/TB 出现。G-7(ii) 的重武装机制在 store 侧（PSQ/ORB 的 stale 项）没有 latch 值可比较，PSQ §3.9 只说"按 tag + epoch 匹配响应、新鲜结果清标记"，未说"何时重新发起"——一旦没有后续 translate 请求，stale 的 store cflow 没有重武装触发条件（`tlb_walk_done` level 变化是唯一裁定触发源，但 store 侧没有 latch 可比）。
纠正方向：PSQ §2 的 ctrl 表增 `stale_epoch` 字段（`mark_stale`/Nack 时 latch 当前 `state_tlb_walk_epoch[tid]`），§3.9 增"re-arm iff 发布 level ≠ latch"，并回指 ADR §14 G-7(ii) / parent §3.4；补 `test_store_stale_rearm.py`。

### m — 表述瑕疵

- [m-12] **14 个引用行、约 32 个 `Name:NN` 记号违反"引章节不引行号"**，其中 10 个已过期：`RAW:34`、`RAR:32`、`StoreSetCL:29`、`Block:519`、`VLQ:188`（实际 `LqIdxW` 在 **VLQ:192**）、`VSQ:94`（自引）、`LoadUnit:79`、`RAW:41`、`RAW:102`、`Parent:25`（可疑）。另 `VectorLSQ:230` 的 `LSQv2_LSQParentCL_SubBlock_Spec.md:74` 与 `Parent:254` 的 `Rename_Block_Spec.md:334` 虽当前正确，但同样违反约定。纠正方向：全部改为 `文件 §x.y` 引用；确需定位行内条目时用 `§x.y #n`。
- [m-13] `PSQ:44` 称 "`grep psLsElem` in the VSQ = 0 after this pass" —— VSQ 实际有 **6 处** `psLsElem`（全部为"VSQ 不持有/不使用"的否定与 strike 语境）。字段数为 0、记号数不为 0，表述会误导 grep 审计。改为"the VSQ holds no `psLsElem` field"。
- [m-14] `Block:582` 自述 "`LqIdxW` is 4 set-wide … `VirtualLoadQueue:188`, where VLQ:188 is the *only* live-text occurrence" —— 实际唯一活文本出现在 **VLQ:192**。
- [m-15] `RAR:110` 引 `StoreSetCL:17` 来支撑"a per-uop key is mandatory under D-1=B"，但该行讲的是 seqnum→`sq_idx`/`rob_idx` 的键迁移，命题不匹配；应改指 `StoreSetCL §1.1`（`alloc_store`/`check_inst` 的 `vsq_id` 键）或 Block §0 的 `uop_id` 行。
- [m-16] 章节顺序乱序：VSQ 的 `§3.3b`（:142）排在 `§3.3a`（:152）之前；LRQ 的 `§3.2a`（:113）排在 `§3.2`（:125）之前。引用 "§3.3" / "§3.2" 时易歧义。
- [m-17] StoreSetCL 内 `sq_idx` / `producer_sq_idx` / `vsq_id` 三拼写并存（:17、§1.1、§1.2、§6 的 `test_v1_suite_migration.py`），g-P2 后的规范名是 `vsq_id`；建议统一并在 `:17` 加一句"= Block §0 的 `sq_phys_idx`/VSQ id 键空间"。
- [m-18] 事实名的"canonical"拼写给了三种（`raw_check_complete` / `raw-check-complete` / `check_complete`），与 §7 sweep (d)"每个前沿/事实两种拼写"的自定规则不符；VSQ §3.2 #1b 的 `check-complete` 与 parent 的 `raw_check_complete` 应统一为两形（符号形 + 连字符散文形）。
- [m-19] `generation` 一词在集合内承担两种语义（cflow generation 事件 vs ADR 0042 的 generation tag 备选），且出现在同一批文件（Block/VSQ/LRQ/LoadUnit），仅靠上下文区分；建议在 Block §0 增一行术语消歧。
- [m-20] `Block:678` 的 PT-H10 residual 仍以"未决"口吻描述 load 侧 `(rob_idx, uop_idx) → lq_idx` 桥接，而同文件 §3.5(a) 的 H10 note（:364）已由 `g-L15` 判为 CLOSED（载波 = `execute_vec_load` 的 `lq_idx`/`mb_index`）。两处同文件自相矛盾。

### 计数

| 级别 | 条数 |
|---|---|
| B（会导出错误实现） | 4（B-1…B-4） |
| M（会误导） | 7（M-5…M-11） |
| m（表述瑕疵） | 9（m-12…m-20） |
| **合计** | **20** |

### 本轮"未发现缺陷"的检查项（供对照）

- 僵尸符号：`rar_reg`、`credit_return`、`xhold`、`UnalignQueue`、`promoted()`、`st_data_ready_vec/_ptr`、`updateLFST` —— 全部为 strike/墓碑语境，无活引用。
- `W6` —— 已拆 `W6a`/`W6b`，集合内无活引用。
- `retire_ready` 的 SETTLED ESCAPE —— 六处一致承载。
- `psLsElem` 语义 —— 7 份全一致。
- `VLENB` / `bankaddr` / `FlowIssueRate` / `DTLBPorts` / `LoadPorts` / `VLoadPorts` / `DcacheWritePorts`(K) / `VStdEntries` / `VSQSize` / `PSQSize` / `LRQSize` / `VLQSize` —— 定义与使用双向一致，无漂移。
- `is_before` / `is_not_before` —— 全集合回指 Block §0 唯一定义，无二义。
- `cflow` / `ORB` / `visibility frontier` —— 每份使用文件都能给出定义来源（Block §0 或指明的 spec home）。
