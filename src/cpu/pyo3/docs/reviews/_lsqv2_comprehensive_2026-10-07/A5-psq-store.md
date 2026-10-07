# A5 — PSQ + StoreUnit 评审（Phase 1 / Analyzer）

> 评审对象：`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`（328 行，下称 **PSQ**）与
> `LSQv2_StoreUnit_SubBlock_Spec.md`（301 行，下称 **SU**）。
> 权威源：**ADR 0043**（全文 §1–§19，237 行）+ `2026-10-03-plan-set-lsq-v2-refinement.md`（Rev S3）。
> 交叉核对：`LSQv2_Block_Spec.md`（仅 §2 参数表 / §3 接口契约 / §3.6 内部接口）、`LSQv2_VirtualStoreQueue_SubBlock_Spec.md`、
> `LSQv2_LoadQueueRAW_SubBlock_Spec.md`、`LSQv2_LoadQueueReplay_SubBlock_Spec.md`（仅接口表/字段名与行号锚点）。
> 基线 `eabc1d9e62`。本轮只做分析，未改动任何被评审文件。
> 行号锚点均为 HEAD 状态。

---

## 1. 裁决覆盖矩阵

判定四态：**已落地 / 部分落地 / 未落地 / 与裁决矛盾**。
合计：适用裁决 **54** 条 → **已落地 48 / 部分落地 6 / 未落地 0 / 与裁决矛盾 0**；另有 **3** 条责任在本文件之外（记 N/A）。
6 条「部分落地」的裁决 ID：**ADR §3（链头归属）**、**§5（ORB 条目格式）**、**§14 G-10 / §15 R1（取消返还来源）**、
**§14 F1-B（epoch 存储）**、**§16 g-16 + g-V4-adjacent（W4a/W4b 归属）**、**§16 g-cc-split（双 tag 的 `idx`）**，以及 **§19 g-7（§8 仍标 open）**——
即 7 个主题/6 个裁决对（G-10 与 R1 同一主题）。

| 裁决 ID | 四态 | 文件 + 章节 + 行号锚点 | 备注 |
|---|---|---|---|
| **§1** cflow 层級：按 64B line 成员资格合并、bank 几何=VLENB、`bankaddr`=log2(64/VLENB)、bank 冲突切分、一 beat/cflow、最坏=flow count | 已落地 | PSQ §0 L15；PSQ §1 宽度段 L33；PSQ §3.5 L159/L166；SU §3.1a L121 | 与 Block §2.1 一致 |
| **§1** B-6/Q39 向量 operand set（`base_vaddr`/`stride`/`idx_operand`/`vma_mask`，ReadOperand Phase A） | 已落地 | SU §0 L16；SU §1.1 L54；Block §3.5(a) | **缺 `nsLsElem` 载体 → 见 B-2** |
| **§2** 空闲表：dispatch 预留 `nsLsElem`、STA 分配 `psLsElem` 并释放 `nsLsElem−psLsElem` | 已落地 | PSQ §0 L16；PSQ §3.0 L112–L116；PSQ §3.1 L120；SU §0 L17；SU §3.1a L121；SU §3.2 #1a L131 | 计数口径与 ADR 一致 |
| **§2** masked-off 不分配；marker bundle / born-`vec_inactive` 删除 | 已落地 | PSQ §0 L16；PSQ §2 L106；PSQ §3.5 L171；PSQ §8 | grep 无残留模型 |
| **§2** STD pacing = `VStoreDataPorts` + `VStdEntries`；uop 表释放（loop-end ∧ all-STA-ack） | 已落地 | PSQ §0 L23；SU §3.5 L164–L166；Block §2.2 `VStdEntries`=8 | uop 表属 VectorLSQ，两文件均已排除自身责任 |
| **§2** ORB 尺寸为 dispatch→STA 窗口常量 vs **§17 g-2** `ORBSize = PSQSize/4` | 已落地 | PSQ §0 L27；PSQ §2 L77；PSQ §8 L314；Block §2.2 L166/L184 | 同一行内存「independent of PSQSize」与「=PSQSize/4」措辞冲突 → m-4 |
| **§2a** 排放序（VSQ 程序序）+ 同 VSQ 内 K beat + `storesInFlight` 计已分配 cflow + fully-drained∧ORB 空才 free + I4 | 已落地 | PSQ §1.2 L54；PSQ §3.5 L157–L173；PSQ §8 test L260；SU §3.7 L182；parent W10 | 与 ADR §2a 逐句对齐 |
| **§3** VSQ id 作为年龄键 + 预算好的年龄矩阵 + 条目带 `vsq_id` + 链表 | **部分落地** | PSQ §2 L66/L97；PSQ §3.3 L135；PSQ §3.8 L210；PSQ §5 L242 | 条目侧完整；**「VSQ 条目持链头」在 VSQ §2 无对应字段行** → M-8 |
| **§4** 统一 line+bitmap 键、单条目 youngest match、no merge、`C_SMF` | 已落地 | PSQ §0 L18；PSQ §3.3 L130–L143；PSQ §3.8 | 键宽 `BytePresentW=64` |
| **§4 / §14 G-5** I16 仅限两处匹配点（forward CAM + RAW P1），删掉 registration eligibility | 已落地 | PSQ §0 L18；PSQ §3.3 L135；SU §0 L18；RAW §0 L17/§3.1 L93 一致 | 三文件同一份两站点清单 |
| **§5** ORB：空闲表+链表、promote-oldest / evict-youngest、全双向 swap、可见性边界、reader-guard 九站点、free counter init = PSQ+ORB | **部分落地** | PSQ §3.6 L181–L195；PSQ §2 L79；PSQ §0 L21 | 政策/守卫齐全；**ORB 条目字段表缺失（`orb[j]` 无 2.x 结构表）** → M-6 |
| **§7 + §15 R4** 单地址条目、向量非对齐 raise、`paddr2`/`cross`/`memory_type2` 作废、UnalignQueue 删除 | 已落地 | PSQ §0 L19；PSQ §2 L85/L104/L106；PSQ §5 L243；SU §0 L19；SU §3.1 #2c L115；SU §3.6 L168–L175 | 一致性良好 |
| **§7a** `nsLsElem`/`psLsElem` 命名 | 已落地 | 全文件（grep `numLsElem` = 0） | |
| **§8** STD uop 粒度 + per-cflow `write_data` 路由 + ORB data-only 暂存 + map 由 STA 构建 | 已落地 | PSQ §0 L23；PSQ §3.2 L126；SU §3.5 L165/L166；SU §3.1a L123–L126 | g-15 归位正确 |
| **§9** 向量 store 的 LFST 条目 CSR-gated、per-uop | 已落地 | SU §1.2 L69；Block §2.3 CSR 行 | PSQ 无责任点 |
| **§10** FENCE/aq 锚点 = VSQ-only placeholder：无 PSQ 槽、无 credit、永不上 ORB | 已落地 | PSQ §0 L24；PSQ §2 L106；PSQ §3.6 作废说明 L179；SU §3.1 #4 L117 | 旧 §3.6 barrier 文本已作废并标注 |
| **§10** AMO-DRAIN + C-2/C-3/C-4/C-8/C-9/C-10 | 已落地 | SU §0 L21；SU §3.2 #4 L139；SU §3.3 #3 L146；SU §3.4 L150–L160；PSQ §0 L24 | RMW 单次写、`atom_w`、NC/MMIO fault、非对齐 raise 均在位 |
| **§11** stale-on-entry + epoch + Nack 同一状态 + entry-driven retry | 已落地 | PSQ §2 L99；PSQ §3.9 L214–L220；PSU §1.3 L60；SU §3.8 L188 | 重试 owner = PSQ（M8）明确 |
| **§11** addressed CBO 为真条目；cbo.zero=零字节 cflow；clean/flush/inval=整行 bitmap 无数据 | 已落地 | PSQ §3.1 L120；PSQ §3.5 L168；PSQ §2 L90 | |
| **§11** 标量 in-line 非对齐原生表达（含 16B-crossing） | 已落地 | PSQ §0 L19；SU §3.1 #2a L113；SU §3.6 #1 L170 | |
| **§11** 接纳 = VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ 槽空)，credit 在接纳边取值 | 已落地 | PSQ §0 L16；PSQ §3.0 L112；PSQ §3.1 asserts L120 | 判决在 parent，PSQ 只提供 `free_credits` FF |
| **§11** `st_data_ready_vec` 退役 | 已落地 | PSQ §3.8 L210（明确 RETIRED）；SU §3.3 #2 L145 | Block §3.6 L386 亦记 dead name |
| **§12 R1** `sq_snap` = 本指令自身预留之前的 VSQ 前沿 | 已落地 | PSQ §1.1 L42；PSQ §3.3 L135；PSQ §7 表 L282；SU §3.3 #3 L146；SU §7 表 L259 | |
| **§12 R2** PSQ 独占 `PSQCredits`，parent 组合地读、无 parent FF | 已落地 | PSQ §1.1 L39；PSQ §2 L76；PSQ §3.0 L114；PSQ §5 L250；PSQ §6 L265；SU §7 表 L260 | 四 mutator 清单封闭且多次重述 |
| **§12 R3** LRQ generation-side 分配 | N/A | PSQ §8 L310 已登记 | 本组无责任点 |
| **§12 R4** RETIRE vs FREE/DEALLOC 两个具名事件；drained → free 而非 retire | 已落地 | PSQ §1.2 L56；PSQ §3.5 L173；PSQ §3.8 L206；SU §3.7 L182 | 与 VSQ §2/§3.2 #1a 一致 |
| **§13 R5** 可见性 = (PSQ-resident ∧ check-complete) ∨ drained；退休=True 三分 conjunct；铁路 batches | 已落地 | PSQ §3.4 L149–L155；PSQ §3.8 L207/L208；SU §3.2 #4 L139 | load-side row-6b park 已 struck |
| **§14 G-1** 第三个 RAW fire 站点（§3.9 fresh epoch-stamped result，once per (cflow, epoch)）+ has_exception/NC vacuous carve-out | 已落地 | PSQ §3.4 L153；PSQ §3.6 L191；PSQ §3.9 L216/L218；SU §1.2 C1-10a L77–L82；SU §3.2 #4 L139 | 三站点清单三处一致 |
| **§14 G-1 AMENDMENT** fire payload 用 `vsq_id` 作年龄键；RAW P0 重键 | 已落地（措辞过时） | PSQ §3.9 L218；PSQ §7 表 L293；RAW §2 L76/L110 确认已重键为 `is_after(entries[i].sq_snap, S.vsq_id)` | 引用的 RAW 文本/行号已过时 → M-7 |
| **§14 G-2/E5** `StoreToDCacheReq` 增 `VLENB`-wide beat + per-byte bank-address map；D-Cache 宽度对齐 VLEN | 已落地 | PSQ §1.3 L60；PSQ §3.5 L165/L166；PSQ §8 L315；Block §3.1 L279/L280 | `[g-5]` 墓碑完整 |
| **§14 G-3** 第四个 VSQ-id 指针 `retire_ready`，由 parent 发布、VSQ walk 读取 | 已落地 | PSQ §1.2 L52；PSQ §3.8 L207；PSQ §7 表 L286；Block §3.6 L378/L381；parent §3.4 L152 | |
| **§14 G-3 AMENDMENT** settled escape（drained/freed 离开前沿候选集） | 已落地 | PSQ §3.4 L155；PSQ §3.5 L173；PSQ §3.8 L207；Block §3.6 L381 | 三文件同一份 escaping 表述 |
| **§14 G-4** RAR 生存期归 RAR | N/A | PSQ §8 L310 `g-L13` 已登记 | 本组无 `rar_reg`（grep = 0） |
| **§14 G-6** nuke = squash+refetch | 已落地（消费侧） | PSQ §3.3 L145；PSQ §3.8 L208 | 机制主场 RAW/LoadUnit |
| **§14 G-7** `tlb_walk_done` 双载体拆分 | N/A | Block §3.6 L382；parent §2 `state_tlb_walk_epoch` L99 | PSQ/SU 均未误并 |
| **§14 G-8** `C_SMF` 唤醒折入可见性、删除 phantom `promoted()` | 已落地 | PSQ §3.3 L142；PSQ §3.6 L188–L191；PSQ §3.8 L208 | |
| **§14 G-9** ORB data-only 条目不产生新的 credit 递减；四 mutator 保持穷举 | 已落地 | PSQ §3.0 L116；PSQ §3.2 L126；PSQ §3.7 L199；PSQ §7 表 L287；PSQ §6 L261/L265 | 旧「and its credit」条款已删 |
| **§14 G-10 → §15 R1** 取消返还由 **PSQ 计算**，`redirect_clean` 载荷无 `credit_return` | **部分落地** | PSQ §1.1 L44；PSQ §2 L68；PSQ §3.0 L114；PSQ §3.7 L199；VSQ §1.1 L38/§1.2 L47/§3.3 L137（三处同口径） | 载体/所有权正确，但**未 STA 的 uop 无数据来源** → **B-3** |
| **§14 G-11** load uop record free at `execute_vec_load` accept | N/A | SU §7 表仅涉自身；PSQ 无此 record | |
| **§14 G-12** ordering marks 载体 = parent Q-5′ 表 | N/A | parent W18a/W18b L74/L75 | SU 显式不用 `VecLSQUop` 携带 marks（§1.2 L70） |
| **§14 G-13** 跨行高半「pipeline half」规则 | 已落地（作废） | SU §7 表 L267「SUPERSEDED … Do not re-introduce」；SU §2 L103 `xhold` 删除；SU §3.6 L172 | ADR §15 R4 覆盖 G-13，两文件处理正确 |
| **§14 F1-B** once per (cflow, epoch)，re-promote 重发，清旧 epoch 事实 | **部分落地** | PSQ §3.6 L191；PSQ §3.9 L216/L218；SU §1.2 L80 | 「PSQ clears the old-epoch fact when the epoch advances」**在 §2 无 `xlate_epoch` 存储行** → M-9 |
| **§15 R1** PSQ 计算全部取消返还（同 G-10 主题） | **部分落地** | 同 §14 G-10 行 | **B-3** |
| **§15 R3** `DTLBPorts = 7` | 已落地（交叉引用） | SU §3.6 结算说明 L177；PSQ §3.9 L214「parent holds the DTLB port and aliases it」 | 未在本地重启端口计数 |
| **§15 R4** 跨行标量 = 两个普通 cflow（同一 VSQ 条目、VSQ 链序排放）；UQ/`uq`/`xhold` 全删；标量 `nsLsElem = 2`；`is_frag1` load-only | 已落地 | PSQ §0 L16/L19；PSQ §2 L85/L104/L106；PSQ §3.0 L112；PSQ §3.5 L167；PSQ §5 L243；SU §0 L19；SU §1.0 L47；SU §3.6 L168–L177；SU §5 L217 | **grep 无 `= 1` 残留**；`is_frag1=0` 到处一致 |
| **§16 g-P5** drain pop 触发新 W-row `uop_drained(tid, vsq_id)` | 已落地 | PSQ §1.2 L56；PSQ §3.5 L175；PSQ §8 L324；parent W20 L78 | 与主 Shelób 侧一致 |
| **§16 g-1 / g-P6** 生成节拍器 + `alloc_width = MaxFlowNum` | 已落地（无站点） | PSQ §8 L310 登记 | 与其他结构划界清晰 |
| **§16 g-15** element→cflow map 由 **StoreUnit STA** 构建 | 已落地 | PSQ §0 L23；PSQ §8 表 L304；SU §3.1a L123–L126（规范主场）；Block §4 rows 12/13 | VectorLSQ 已被排除 |
| **§16 g-16** entry-driven `translate_req` re-issue 走新 W-row `W4a` | **部分落地** | PSQ §1.3 L60；PSQ §3.9 L220；PSQ §8 L321；SU §1.2 L66；parent W4a L79 | site-3 的 RAW fire 应归 **W4b**（parent 已新增该行），PSQ 内两处说法互斥 → **M-2** |
| **§16 g-PE** `reader_guard` PSQ 内部、无发布；tag-`idx`/epoch/guard 三机制澄清 | 已落地 | PSQ §2 L79；PSQ §3.6 L195；PSQ §6 L261 | 负面控制（parent 无该行）已写成测试义务 |
| **§16 g-L11** 第五前沿 `data_ready`（由本结构的 `dataValid` 折出） | 已落地 | PSQ §1.2 L52；PSQ §3.8 L203；Block §3.6 L378/L380；LRQ L53/L129 | 但同一张表里仍留 Dahinter 的 `entry_ctrl` per-entry poll → **M-3** |
| **§16 g-cc-split** 两个普通 tag、`DTLBPorts=7` 不变 | **部分落地** | SU §3.1 #3 L116；SU §3.6 #2 L171；SU §3.6 结算说明 L177；SU §8 L295 | **「distinct `idx`」与「`idx` = VSQ id」直接冲突** → **B-1** |
| **§17 g-2/g-3/g-4** 尺寸公式（ORB=PSQ/4、NSQ=MaxFlowNum、VecUopEntries=uopNum_max） | 已落地 | PSQ §0 L27；PSQ §2 L77；PSQ §8 L314 | 全部指向 Block §2.2/§2.4 |
| **§17 g-11** `sc_released`/`non_spec_release` FULLY RETIRED | 已落地 | PSQ §2 L106；PSQ §7 L272；PSQ §8 L319；SU §7 L248；SU §7 表 L281（grep = 0） | |
| **§17 g-13** R2/R3 drain-then-trap 归 VSQ head walk | 已落地（无站点） | SU §7 末尾「no text site」清单 L288 | |
| **§17 g-17** ORB data-only 双事件释放规则确认 | 已落地 | PSQ §3.2 L126；PSQ §8 L322；PSQ §6 L261 | Leak 检查已写成测试义务 |
| **§17 g-19b** 混合 hit/Nack 按 slot 处理（绝不 under-register） | 已落地 | SU §3.2 #5 L140；SU §3.6 #2 L173；SU §6 L231/L239；SU §7 表 L282；SU §8 L301 | 与 PSQ §8 L327 的 `[g-19-carry]` 口径一致 |
| **§17 g-V4** `set_store_delivery_done(tid, uop_id)` 为通知面 | 已落地（锚点不精） | PSQ §0 L23；PSQ §8 表 L306；SU §1.2 L70；SU §7 表 L278；parent W19b L77 | 该名称**实存于 parent W19b，不在 Block §3.6** → m-7 |
| **§17 g-V4-adjacent** split：`set_executed` 形状归 g-V4，PSQ 两个 RAW fire 的端口归属归 g-16 | **部分落地** | PSQ §3.6 L191；PSQ §3.9 L220；PSQ §8 L323；SU §1.2 L82 | 同 **M-2**（W4a vs W4b） |
| **§17 g-P2** `updateLFST` → `mark_store_addr_ready` | 已落地 | SU §1.0 L36；SU §1.2 L69；SU §3.2 #1c L135；SU §7 表 L284 | 三处一致 |
| **§17 g-frag1** 保留 store 侧死位 | 已落地 | SU §1.2 L66；SU §3.1 #3 L116；SU §5 L217；SU §7 表 L285 | 与 Block §2.1 L135 一致 |
| **§17 g-18** `barrier` 字段加宽 APPROVED | 已落地 | SU §1.1 L53；SU §3.1 #4 L117；SU §8 L298；Block §3.1 L267/§7 L640 | v1 调用者兼容性陈述完整 |
| **§17 寄存器完整性** `g-21`/`g-22`/`g-V4-adjacent` 双订纠正 | 已落地 | PSQ §8 L326（自杀本单位 `[g-22]`、`[g-21]`）；PSQ §8 L328；SU 不使用这两个 ID | 与 StoreSetCL 的 `[g-22]` 已划界 |
| **§18 g-9** vector-LFST CSR 名/位（`slvpredctl` bit 9） | N/A（StoreSetCL 主场） | SU §1.2 L69 仅以「CSR-gated」引用 | PSQ/SU 未误设 owner |
| **§18 g-store-pc-carrier** 两个 PSQ 侧 fire 发表 `vsq_id`，StoreSetCL 自解析 `pc` | 已落地（隐含） | PSQ §3.6 L191；PSQ §3.9 L218 | 生产侧（fire 不带 pc）成立；消费侧说明属 RAW/StoreSetCL |
| **§19 g-7** `bc_free_sq_entries` 发布 `min(VSQ-free, floor(free_credits/2))`，且仅为早期指示闸门、权威接纳组合地读活 counter | **部分落地** | PSQ §1.2 L54（含公式，并声明「computed by the parent」）；PSQ §7 L273；PSQ §3.0 L114（parent 组合读） | **PSQ §8 L317 仍写「still OPEN」**，与本文件 §1.2/§7 自相矛盾 → **M-1**；「权威读湿值」的契约句可由 PSQ §3.0 覆盖但 §8 未重述 |
| **§19 g-10** `barrier_processed` 置位者 = parent rob-keyed ROB-head walk | N/A（VSQ/parent 主场） | VSQ §1.1 L39 已落地 `(tid, vsq_id)` ← parent walk；SU §1.2 L70 明确 placeholder 不归本块 | 本组无反向 ownership |

---

## 2. `vsq_id` 出现点全清单 + `g-7 / g-9 / g-10 / g-13` flag 出现点全清单

### 2.1 PSQ 侧 `vsq_id` 全出现点（28 行命中，`grep vsq_id` = 28）

| 行 | 位置 | 角色 |
|---|---|---|
| 9 | ADRs carried | 引用 ADR §3 年龄键（`V13`/`§3` 叙述） |
| 23 | §0 §8-STD-routing | `set_store_delivery_done(tid, uop_id)` 的 `uop_id := (vsq_id, uop_idx)` |
| **40** | §1.1 `write_addr` | **入参键**：`(tid, vsq_id, nsLsElem, slots[...])` |
| **41** | §1.1 `write_data` | 早到形式 `(tid, vsq_id, vs_value[VLEN])` |
| **43** | §1.1 `set_can_wb` | `(tid, vsq_id)` |
| **44** | §1.1 `redirect_clean` | `(tid, boundary_vsq_id)` |
| 56 | §1.2 注 drained→free | `uop_drained(tid, vsq_id)` 事件的载荷 |
| **68** | §2 `sta_nsLsElem[vsq_id]` | R1 取消返还记录（**数据来源缺陷见 B-3**） |
| 70 | §2 M6 | 本结构只存 `vsq_id`，不拥有年龄矩阵 |
| **97** | §2 ctrl `vsq_id` / `link_next` | **每个 PSQ 条目携带 VSQ id + 链 next** |
| 120 | §3.1 `write_addr` | 按 `vsq_id` 链接 + 记录报 Fortran |
| 126 | §3.2 | ORB data-only 早到形式的键 |
| **135** | §3.3 `in_window` | `vsq_id` 严格老于 `Q.sq_snap`（走 VSQ age_matrix） |
| 149 | §3.4 `set_can_wb` | 对该 VSQ 条目全部链属条目置 `canWB` |
| 175 | §3.5 | drain pop 触发 `uop_drained(tid, vsq_id)` |
| **199** | §3.7 `redirect_clean` | 「`vsq_id` 年轻于 boundary」为取消判据 |
| 206 | §3.8 `drain` 前沿 | VSQ-id 前缀指针定义 |
| **218** | §3.9 G-1 AMENDMENT | **两 PSQ 侧 fire 的年龄键 = `vsq_id`**（并声明本文件无 `rob_idx`） |
| 242 | §5 M6 | age_matrix 来自 VSQ 导出 |
| 260 / 262 / 264 | §6 测试义务 | `test_drain` / `test_redirect_clean` / `test_frontiers` 断言用的键 |
| 274 | §7 New | `sta_nsLsElem[vsq_id]` 作为本单位新机制 |
| 288 / 293 / 300 | §7 裁决表 | G-10/R1（键）、G-1 AMENDMENT（键）、g-P5（载荷） |
| 323 / 324 | §8 墓碑 | `[g-V4-adjacent]` / `[g-dealloc-source]` |

**半落地结论：PSQ 侧发布完整（26 个有效出现点覆盖了键空间的所有消费入口），具名消费者已跟随。**
核验证据：`LSQv2_LoadQueueRAW_SubBlock_Spec.md` L76 明确「`rob_idx` … **NOT the age operand** (MC-13)」、
L110 的 P0 已是 `is_after(entries[i].sq_snap, S.vsq_id)`；LRQ L90 `block_ref` 亦为 VSQ id。
**未出现「PSQ 发布、消费者没改」的半落地。** SU 侧同样一致（`amo_rec[vsq_id]`、`sc_rec[vsq_id]`、`uop_id=(vsq_id,uop_idx)`、`mark_store_addr_ready(vsq_id, …)`）。

> 附：PSQ 声称「本文件 `rob_idx` 出现 0 次」——实测 2 次，均在该句自述 Saintse 中（L218、L293），语义上成立。

### 2.2 `g-7 / g-9 / g-10 / g-13` 出现点全清单

| 文件 | 行 | flag | 是否仍标 open | 判定 |
|---|---|---|---|---|
| PSQ | **54** | `g-7` | 否 | 已标 RULED 并给出公式（ADR §19） |
| PSQ | **273** | `g-7` | 否 | 同上，§7 v1 Delta 再次 RULED |
| PSQ | **317** | `g-7` | **是** | `**[g-7 — still OPEN; the parent spec's]**` → **与 §1.2/§7、Block §3.1 L286、parent L254 全部矛盾** |
| PSQ | 175 | 提及 `` `bc_free_sq_entries` is [g-7] — the parent spec's, open, not this file's`` | **是**（同一 rocket-317 家族的旧说法） | 需随 §8 一并改 |
| PSQ | 9 / 287 / 116 / 126 / 199 | `G-9`（ADR §14 的 ORB data-only credit） | 否 | 全部标 RULED/CLOSED ✔（注意：与 ADR §18 的 `g-9`（CSR）是**同名不同题**，建议在寄存器里显式区分） |
| PSQ | 288 / 325 | `G-10` | 否 | 标 SUPERSEDED by §15 R1 ✔ |
| PSQ | 310 | `g-13` | 否 | 标「无本站，属 VSQ head walk」✔ |
| SU | 288 | `g-13` | 否 | 同上 ✔ |
| SU | 9 / 267 / 103 / 172 / 217 / 252 | G-13 的删除 | 否 | 与 R4 一致的作废处理 ✔ |

**结论：本组两份文件里唯一「仍标 open」的是 PSQ §8 L317 / §3.5 L175 的 `g-7`；`g-9`/`g-10`/`g-13` 均已按裁决更新。**
跨文件提示（非本组文件）：`LSQv2_Block_Spec.md` §3.6 L48/L385 仍写「the flag's producer is still `[g-10]`（ADR 0043 names `barrier_processed` but not its setter）」、§2 L94 仍写 `state_free_sq` 语义「**[g-7]** … Flagged, not invented」，而 parent L254 已将其标为 CLOSED/RULED；`VSQ §1.1 L39` 也已把 `g-10` 的置位者写为 parent 的 rob-keyed walk。这三处属同一「已裁定 vs 仍标 open」形态，应由 Block/parent 组统一收口。

### 2.3 `youngest_seqnum` 措辞排查

两份文件 `grep seqnum` = **0**（含 `youngest_seqnum`）。✓ 无「authoritative retire key」类措辞。
（Block §3.1 L270 的 `commit_stores(tid, youngest_seqnum, retire_pos)` 是 v1 冻结端口的 pass-through 参数，其 §7 L577 已把「seqnum 只作冻结签名 pass-through」写为成套禁令；两组文件均未把它用于任何功能语义。）

### 2.4 「已裁定的 keep 被回退成选项」排查

grep（两份文件，大小写不敏感）：`option / TBD / pending ratification / awaiting / recommend / architect choice / for the architect`。
命中项全部是**裁决已经落地之后的叙述性措辞**（如「the alternative is **not adopted**」、「记录的 residual 是 register-side，不是 mechanism question」），**没有把已裁定事项改写为「待定/建议/选项」的实例**。唯一需登记的是 `[g-19]`/`[g-19-carry]`（PSQ §8 L327、SU §8 L299）：二者明确写入「ADR §16/§17 **未对此裁决**，本剪裁因 `write_addr` 回值的类型区分而闭合」——这是**无 ADR 裁决而自行闭合**的情况，已属 Phase-2 可实施，但建议列入「需架构师/寄存器确认」清单（见 §5）。

---

## 3. 空闲表守恒性 — alloc / free 配对表

PSQ 的空闲资源分两类：`free_credits`（计数器，初始化 = `PSQSize + ORBSize`）与两条条目池（`psq_free_list` / `orb_free_list`）。

| # | 事件 | 位置 | 条目池动作 | `free_credits` 动作 | 配对/对冲 |
|---|---|---|---|---|---|
| 1 | dispatch 接纳边 `reserve_credits` | §1.1 L39 / §3.0 L112 | 无 | **−nsLsElem** | 与 #2/#3/#4 之一对冲 |
| 2 | STA `write_addr` 分配（每 cflow 一条，含 Orion：cross-line 两槽、CBO 一槽、`has_exception` 一槽、Nack 一槽） | §3.1 L120 | 取 `psLsElem` 个 PSQ 槽 | **+(nsLsElem − psLsElem)** 释放超预留 | 与 #5（每槽 +1）或 #6 配对 |
| 3 | ORB data-only（STD 早于 STA） | §3.2 L126 / §3.6 L181 | 取 1 个 **ORB** 槽 | **0**（ADR §14 G-9） | 与 #7a 或 #7b 配对 |
| 4 | ORB 满时的 post-STA cflow 停放（年轻-side 换出/新 issue 替换） | §3.6 L183–L185 | 取 ORB 槽 | 0（已有计数器 Whiteout） | 由 #8 促销或 #6 释放 |
| 5 | drain pop（正常/异常 no-op pop，每 cflow 一次） | §3.5 L173 | 归还 PSQ 槽 | **+1 / pop**（cross-line = 恰好两次 pop） | 与 #2 配对 |
| 6 | `redirect_clean`（VSQ-id 年轻于 boundary） | §3.7 L199 | 归还该 uop 全部 PSQ+ORB 槽 | **+= 本单位计算的未偿信用**（mutator 4） | 与 #1 配对（未 STA）/与 #5 复用（已 STA） |
| 7a | ORB data-only 在 STA 路径被读出并路由后释放 | §3.2 L126 / §4 L237 | 归还 ORB 槽 | 0 | 与 #3 配对 |
| 7b | ORB data-only 被 squash 释放 | §3.2 L126 / §3.7 L199 | 归还 ORB 槽 | 0（已含于 #6 的 nsLsElem 整额返回） | 与 #3 配对 |
| 8 | ORB → PSQ 促销 | §3.6 L186/L189 | ORB→PSQ 换槽 | 0（信用早已由该 uop 的预留池承担） | 与 #4 配对 |

**标量 Split 律（ADR §15 R4）**：aligned = `−2 / +1 / +1`；line-crossing = `−2 / 0 / +1 / +1`（PSQ §3.0 L112、§6 L265 的明确断言）。

**守恒性结论（一句）：除 #6 中「尚未 STA 的 uop」这一支外，空闲表与 credit 的 alloc/free 三条路径（吸附、STA 释放、pop/squash 释放）闭包良好、无重复扣除或重复加成；唯一缺口是 #6 对未 STA uop 所需的 `nsLsElem` 在本结构无数据来源（`sta_nsLsElem` 只由 `write_addr` 写入，而 `reserve_credits` 载荷不带 `vsq_id`），即发现项 B-3。**

补充的所有权/完备性检查：
- **ORB 满时的处置缺失**：#3（early-STD 的 data-only 条目）在 `orb_free_list` 已空时既不阻塞也不拒绝 StoreUnit 的 STD，PSQ 通篇未写任何规则 → 见 M-5。
- **同拍多事件优先级**：PSQ §4 L237 给出 8 步 intra-pass 顺序；SU §4 L213 给出 6 步。两份文件的顺序表均覆盖了「先 cancel/kill、后 allocate/emit」与「写优先于前沿 walk」，未发现未覆盖的同拍组合（kill 先于一切，符合 I4）。
- **写权限唯一性**：`canWB` 唯一 setter（`set_can_wb`，VSQ walk）✓；`free_credits` 四 mutator ✓；`ctrl.allocated`（分配/pop/cancel）✓；`vsq_id`/`link_next`（仅分配）✓；`reader_guard`（仅本结构）✓；ORB data-only 释放仅两事件 ✓。

---

## 4. 发现清单

分级：**B** = 会导出错误实现；**M** = 会误导（实现者可能走错）；**m** = 表述瑕疵。

### 4.1 `LSQv2_StoreUnit_SubBlock_Spec.md`

#### [B-1] SU §3.1 #3 / §3.6 #2 / §3.6 结算说明 L116 / L171 / L177 — 跨行标量 store 的两个 `translate_req` 不可能有 distinct `idx`

```text
3. Issue `translate_req(tag, vaddr, cmd)` (`is_sq=1`, `idx` = the VSQ id; `cmd = st`, or `atom_w`
   for a non-LR atomic/SC — C-10; **`is_frag1 = 0` always on the store side** — ADR §15 R4; ...).
   A line-crossing scalar pass issues one request **per line** (§3.6) — **two ordinary tags, same
   `ReqTagW` shape, distinct `idx`** (`g-cc-split` RULED, §3.6's settled note).
```
**为什么错**：ADR §15 R4 规定跨行标量的两条 cflow **同属一个 VSQ 条目**；而 §3.1 #3 把 store 侧 tag 的 `idx` 钉为「就是 VSQ id」。两相对照，同一 pass 发出的两个请求必然得到 **相同的 tag**（`is_sq=1, is_frag1=0, idx=vsq_id`），这与同段落要求的「distinct `idx`」直接冲突；§3.6 的 settled 说明又把 distinct `idx` 当作已裁定项。Block §3.1 L269 的 `translate_result` 载荷只有 `(tag, paddr, fault, l1_hit, l1_data, memory_type, epoch)`，**不回显 vaddr**，因此同一 pass 在 s1 收集的两个结果线无法区分「哪条 PA 属于哪条 line」——每一次跨行标量 store 都踩。
**建议纠正方向（提机制）**：二选一并在 SU/PSQ/parent 三处同改——(a) 引入 per-request 区分：`idx` 改为「VSQ id」+ 1 位或多位的 line-index 派生值（需在 Block §2.1 `ReqTagW` 的 `N` 位内预留，并说明しない普通请求的 line-index=0）；(b) 要求该 pass 的两条 breed translate **分拍发出**（则该 g-cc-split 原话「two translates across cycles」从人口统计口径升级为结构规则，s1 两拍收集）。建议优先 (a)，因为它不改变 §3.6 的「one pass, no holding state」。

#### [B-2] SU §3.1a / §3.2 #1a / §1.1 L54 / L67 / L121 — `write_addr` 需要的 `nsLsElem` 在本块没有任何来源

```text
| `execute_vec_store` | Vector issue router (W2; Block §3.5(a) E4a) |
  `(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN])` | ... |
| PSQ `write_addr` | PSQ (W4) | PSQ §1 payload — the cflow slot set:
  `(vsq_id, nsLsElem, slots: [(vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch,
   has_exception, cbo_class, is_sc)])` → entry ids (`ps_idx`/`orb_idx`) | STA s1 (§3.2 #1a).
```
**为什么错**：`nsLsElem` 出现在 SU 唯一的**输出**载荷里，但：§2 的状态表没有该字段（`sta[i]` 只记 vaddr/byte_set/flags/translate outcome）；两个输入端口（`execute_store_addr`、`execute_vec_store`）都不携带它，也不携带 `vecMode/EEW/nf`（无法本地按 I15 重算）；SU §1.3 明令「只读自己的寄存器 + redirect 寄存器，别的都不读」，所以也不能去 Q-5′/VectorLSQ 表取。标量侧可用常量 2 兜底，**向量 store 的 `nsLsElem − psLsElem` 释放数额无法确定**；更不能用「active flows 数」替代（被 mask 关闭的 flow 的 credit 已预留，那样会少放 → credit 泄漏）。
**建议纠正方向**：给 `execute_vec_store` 增加一个 dispatch-latched 的 `nsLsElem` 字段（与 `g-18` 批准 `barrier` 同一形状：dispatch 携带预留所需的信息，不违反 Q-2 的寄存器读取禁令），并在 Block §3.5(a)/parent W2 同步；或明确允许 SU 通过 parent 的 Q-5′ read edge（W18b）读取该 uop 的 `nsLsElem`（则须同步修改 SU §1.3 的 combinational-read 白名单）。

#### [M-1] SU §1.2 write 系列载荷缺 `tid` / 缺 `sc_outcome`、`cbo_zero` 字段（与 PSQ §1.1 不闭合）

```text
| PSQ `write_data` | PSQ (W2/W4) | per-cflow: `(entry_id, byte_lanes, routed data)` (§3.5); the AMO
  RMW result; the SC resolution write | STD/VStd accept; `amo_old_value`; `sc_eval` resolution |
```
PSQ §1.1 L41 的同名载荷是 `(tid, entry_id, byte_lanes, data ≤ VLEN bits …)`，且 §2/§3.2 依赖 `sc_outcome`、`cbo_zero` 两个实参（SU §3.3 #1、§3.4 #2a 也确实这么发）。SU 侧的表格既漏 `tid` 也漏这两个实参。
**建议纠正方向**：把 SU §1.2 的两个 PSQ 调用行改为「引用 PSQ §1.1 的完整署名 + 本块填入的实参枚举」，避免两份广东省常出现漂移。

#### [M-2] SU §1.0 / §1.1 每周期调用上界与 PSQ §1.1 的「1 call」列冲突

```text
STA s0 source arbitration (fixed priority, high → low):  1 | Vector store-address uop |
  `execute_vec_store` (the uop's whole cflow set, §3.1a)   2 | New scalar STA |
  `execute_store_addr` (W2)
```
SU 有 `storeAddrPorts = 2` + `VStoreAddrPorts = 1` 个 STA 实例（§0 L25），同一拍最多三个实例抵达 s1，各自发一次 `write_addr`/`store_addr_writeback`/`mark_store_addr_ready`；STD/VStd 侧同理最多 `storeDataPorts + VStoreDataPorts = 3` 次 `write_data`。而 PSQ §1.1 的 Per-cycle bound 列对 `write_addr`/`write_data` 一律写「1 call」（虽然 payload 列却写 `≤ storeDataPorts + VStoreDataPorts`，自身即矛盾）。
**建议纠正方向**：把 PSQ §1.1 的 bound 列改为实例/端口推导式（`write_addr ≤ storeAddrPorts + VStoreAddrPorts`、`write_data ≤ storeDataPorts + VStoreDataPorts`），或在 Block §3.6 声明「these are parent-arbitrated per port」，并在 PSQ §1.1 注明 i5/i6 是按实例的。

#### [m-1] SU §1.1 `execute_store_addr` 载荷中的 `pc` 无消费者（§2 双向检查）

该载荷按 M10/g-18 引入 `barrier`，同时列出 `pc`；但 SU 全文没有一处把 `pc` 用于任何输出（`mark_store_addr_ready` 只需 `vsq_id/ssid/storeSetHit`；MDP training 由 StoreSetCL 自持 `alloc_store` 旁路，ADR §18 g-store-pc-carrier）。建议删除或注明「pass-through, no consumer here」。

#### [m-2] SU §7 表 L267 表格出现悬空列

该行末尾为 `… **Do not re-introduce a cross-line "pipeline half".** | |`（三列 vs 表里两列），Markdown 渲染出一个空 markdown 单元格。建议补主语评测或删掉尾部竖线。

#### [m-3] SU §8/SU §7 对同一 flag（`g-19b`）双处完整陈述

SU §7 表 L286 与 §8 L301 各有一整段 g-19b 的完整陈述，且 §3.2 #5 已有 normative 句。属冗余（不影响正确性）；建议 §8 只留「指向 §3.2 #5 的墓碑」一行。

### 4.2 `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`

#### [B-3] PSQ §2 L68 / §3.7 L199 / §3.0 L114 — 未 STA uop 的取消返还（`credit_return`）在本结构无数据来源

```text
**`sta_nsLsElem[vsq_id]` — the R1 cancel-return record (ADR §15 R1).** One field per in-flight store
uop, written by `write_addr` (which carries `nsLsElem` on every call, §1.1) and cleared at the uop's
free/dealloc. It is the **`nsLsElem` half** of the cancel arithmetic: `psLsElem` for a `vsq_id` is
already derivable here ... (VSQ §2 holds the same number for its own record ...)
```
```text
What the return is, per canceled uop, is the credit **still outstanding at the cancel**: a
**not-yet-STA'd** uop contributes its whole `nsLsElem` (it has no PSQ entry from which this structure
could infer it, and no drain pop will ever return it — the leak G-10 closed); a uop that **did** reach
STA contributes **one per allocated `psLsElem` entry** through the ordinary per-entry free above ...
```
**为什么错**：§3.7 的算术需要「未 STA uop 的整额 `nsLsElem`」，而唯一的载体 `sta_nsLsElem[vsq_id]` **只能由 `write_addr`（STA）写入**——未 STA 的 uop 从未发生该调用，记录不存在；`reserve_credits` 的载荷是 `(tid, counts: [nsLsElem] ≤ StoreInsertPorts)`，**不带 `vsq_id`**，因此接纳边也无法归因到具体 VSQ 条目。结果：普通未 STA 向量的 squash 会少还 `nsLsElem`（PSQ §6 L262 的「post-cancel `free_credits` 等于 dispatch 前值」断言必然失败 → credit 泄漏逐步累积 → 接纳永久 NACK）。ADR §15 R1 自身也含同一处自洽缺陷（它一边说 PSQ 「knows `nsLsElem` (from `write_addr`)」，一边要求未 STA uop 返回全额），因此这条同时属于**需架构师裁决**事项。
**建议纠正方向**：把 `reserve_credits` 载荷升级为逐 uop 的 `(vsq_id, nsLsElem)` 对（`StoreInsertPorts` 上界不变），由它在接纳边写入 `sta_nsLsElem[vsq_id]`（`write_addr` 侧改为幂等覆写），从而「PSQ 自算、VSQ 无新状态」的 R1 目标仍成立；或在 VSQ 已有的 `entries[i].nsLsElem`（VSQ §2 L78，dispatch 边写入）上开一个组合读，并在 PSQ §1.3 的白名单里登记该可读性。

#### [M-3] PSQ §8 L317 — `[g-7]` 仍写作「still OPEN」，与本文件 §1.2 L54 / §7 L273 直接矛盾

```text
- **[g-7 — still OPEN; the parent spec's]** `bc_free_sq_entries` under credit metering: the internal
  admission conjunction is ruled (`VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`, §3.0/§3.1); the
  **published backward-bus quantity** is **not ruled by ADR §16/§17** — Block §8's gap census lists it
  among the ids that "remain open, each an id whose mechanism home is another spec" (its home is
  parent §8).
```
**为什么错**：同一份文件 §1.2 L54 与 §7 L273 已写明 `min(VSQ-free, floor(free_credits/2))` 且标 **RULED (ADR §19 `g-7`)**；Block §3.1 L286、parent L254 亦为 RULED。ADR §19 明确 `Closes g-7 (parent §2/§3.4, Block §2.3, PSQ §1.2/§8)`——PSQ §8 正是裁定点名的落地章节之一。此外文中对 Block §8「gap census」的引述也已经过时。**危害**：实现者按 §8 的旧口径会把 parent 的发布量当成未决问题挂起。
**建议纠正方向**：改为墓碑行「`~~[g-7]~~ — CLOSED (ADR §19)：公式、计算方=parent、早期指示闸门属性（权威接纳必须组合地读活 `free_credits`，不得读被打拍广播）」，并把最后的契约句写进来（ADR §19 要求 `publish == 0 ⟺ rdy() refuses one more scalar store`）。

#### [M-4] PSQ §3.9 L220 / §3.6 L191 / §8 L323 — PSQ 两个 RAW fire 的 W-row 归属自相矛盾（W4a vs W4b）

```text
**The entry-driven re-issue rides the parent's W-row `W4a`** (ADR §16 `g-16`, `[g-16]` **CLOSED** ...)
— and **the deferred re-query edge ITSELF is the parent's `W4b`** (added by the parent's grill pass:
`W4` = STA-s1, `W4a` = TLB re-issue, `W4b` = this post-translation re-query; a reader following `W4a`
alone lands on a TLB row, so cite **`W4b`** for this fire) — the ADR §17 `g-V4-adjacent` split rules
that **the PSQ's two RAW-fire port owners are `g-16`'s, i.e. **`W4a`**'s** ...
```
同一句话先说 deferred fire 应 cite `W4b`，又说两个 fire 的 owner 都是 `W4a`；§8 L323 的墓碑更进一步引用 parent W4a 行文本把 site-2/site-3 双双归给 W4a。而 parent 的实际表格是：**W4a = PSQ/ORB entry-driven `translate_req` → DTLB（L79）、W4b = PSQ §3.9 deferred fire → RAW（L80）**。危害：接线者把 deferred RAW fire 挂到 DTLB 的 row 上。
**建议纠正方向**：PSQ 统一为「site-2（promotion fire）＝ W4a；site-3（§3.9 deferred fire）＝ W4b」，并在 §3.6/§3.9/§8 三处同步；同时请 parent 组修正 W4a 行里「also carries the formal attribution of the PSQ's TWO RAW fires」这段过载表述（它与随后新增的 W4b 重叠）。

#### [M-5] PSQ §2 / §3.6 — ORB 条目（`orb[j]`）没有结构表；且 ORB 满时 data-only 分配无处置

```text
| Field | Reset | Written by | Meaning |
| `psq_free_list` / `orb_free_list` | full | allocation/frees | Entry id pools. ORB sizing is a
  dispatch→STA-window constant, independent of `PSQSize` (ADR 0043 §2; **value ruled:
  `ORBSize = PSQSize/4` — ADR §17 `g-2`, `[g-2]` CLOSED**). |
```
PSQ §2 对 `data[i]`（8 字段）与 `ctrl[i]`（10 字段）给了完整字段表，对 ORB 只有散落散文（「data-only」/「full post-STA cflows」两种条目、`orb_free_list`、九站点守卫）。而 Block §3.6 L389 明确写着 ORB 的 spec home 就是 PSQ。**没有 ORB 条目结构，本 spec 不能「据此文档单独实现」**（违反模板质量要求第 1 条）。另外：#3 的 early-STD data-only 分配在 ORB 满时既不阻塞也不拒绝，PSQ 未给任何规定（对照：load 侧 LRQ-full 有明确的 generation-side backpressure）；`ORBSize = 16` 时，16 个并发 early-STD uop，或一条最大值 uop 的 16 个停放 cflow，就能把 ORB 填满。
**建议纠正方向**：补一个 §2.x「ORB 条目结构」表（`vsq_id`、条目类型、数据字节/位图、already_translated / stale / epoch、`link_next` 等），并给出 ORB-full 的处置（推荐：让 PSQ `write_data` 组合地返回 typed status，由 `VStoreDataPorts` 侧背压，镜像 LRQ 的 generation-side backpressure，不引入新的停止态）。

#### [M-6] PSQ §2 L66 / §3.4 — 「VSQ 条目持链头」在本组声称存在、在 VSQ 侧不存在（ADR §3 半落地）

```text
Per-thread: `state_psq[tid] = { data[i], ctrl[i] ... , per-VSQ-entry link lists (VSQ-id-keyed; each
VSQ entry's head is held by the VSQ, §3.6), sta_nsLsElem (VSQ-id-keyed ...), ... }`
```
VSQ §2 L71 的内核 `entries` 字段表只有 `allocated/rob_idx/uop_idx/nsLsElem/barrier/barrier_processed/executed/fault`，**没有任何 link-head 成员**；VSQ §3.2 #1a/#1b 也只靠 PSQ 的 `uop_drained` 边推进 dealloc。ADR §3 明确要求「the VSQ entry holds the link head（可用作整 uop PSQ 释放之类的事件）」。当前虽可由 PSQ 自持 VSQ-id 键链表兜住 `set_can_wb`，但两文件互相指认的那句话在 HEAD 不成立（读者按 PSQ §2 去 VSQ 找链头会找不到）。
**建议纠正方向**：二选一并跨文件同步：VSQ §2 增加 `link_head`（由 `write_addr` 的返回写入），或把 PSQ §2 的这句话改为「链头由本结构的 VSQ-id 键链表维护（VSQ 不持该成员）」，并同步 ADR §3 的落地备注。

#### [M-7] PSQ §3.9 L218 / §3.5 L166 — 行号型交叉引用全部过期，且违反本套文件的「引章节不引行号」约定

```text
... while RAW's `store_addr_writeback` payload and its **P0 age compare** are written in terms of
`rob_idx` (`RAW:41`/`RAW:102`'s `is_after(entries[i].rob_idx, S.rob_idx)`) — so a fire keyed on
`rob_idx` is **unformable here** ...
```
实测：`RAW:41` 是端口表的**表头行**；`RAW:102` 是释放条件句；真正的 `store_addr_writeback` 载荷行是 **RAW:44**，P0 年龄比较是 **RAW:110** 且其形态**已经是重键后的** `is_after(entries[i].sq_snap, S.vsq_id)`（RAW §2 L76 明文「rob_idx … NOT the age operand」）。另 §3.5 L166 引 `LoadUnit:79` 的「byte-key set from the reverse bank map」实际在 **LoadUnit:80**。
此外 `reviews/lsqv2-closure-2026-10-06/plans.md:147` 与 `:530` 立的规是「cross-refs by file + section, never line numbers」。
**建议纠正方向**：改为 `RAW §1.1`（载荷）与 `RAW §3.3 P0`（已重键后的形态），并补一句「消费者侧已落地」（现在的行文让读者以为 RAW 仍是 `rob_idx` 形态，与 RAW §2 L76 冲突）。

#### [M-8] PSQ §1.2 L53 — `entry_ctrl(entry_id)` 是幻影接口（声明的消费者已不存在）

```text
| `entry_ctrl(entry_id)` | LRQ (`C_FF` per-entry wake polls), status |
  Read of `(addrValid, dataValid, canWB, sc_state, drained)`. |
```
LRQ §3.2 的 `C_FF` 唤醒已被 ADR §16 `g-L11` 改成前沿式（`is_not_before(data_ready_frontier, block_ref) ∨ sq_empty`，见 LRQ L53/L129），per-entry poll 不再存在；全 grep `entry_ctrl` 在本套文件里 **仅此一处**，无任何兄弟文件消费它。而 PSQ §1.2 的另一句又说 `data_ready` 的唯一消费者是 `C_FF` 的前沿——同一张表里对同一唤醒给了两种机制。
**建议纠正方向**：删除该行（若确无消费者），或将其标注为「debug/status only，无功能消费者」，并与模板 §1 的 completeness sweep 要求一致（存在的接口必须写明「为什么存在」）。

#### [M-9] PSQ §1.1 L40 / §3.9 — `xlate_epoch` 进入 `write_addr` 载荷但没有 §2 存储行

`write_addr` 的 slot 元组含 `xlate_epoch`；§3.9 要求「matching responses by ADR 0022 tag + epoch」，§3.6/F1-B 要求「**clears the old-epoch fact when the epoch advances**」与 once-per-(cflow, epoch)。但 §2 的 `data[i]`/`ctrl[i]` 两张字段表都没有 `xlate_epoch` 这一行。**无存储即无从比较 epoch**。
**建议纠正方向**：在 `ctrl[i]` 增加 `xlate_epoch`（由 `write_addr` 写入、由 fresh epoch-stamped result 更新），并把它接入 F1-B 的「清旧 epoch 事实」规则。

#### [m-4] PSQ §2 L77 — 一行内「与 PSQSize 无关」与「= PSQSize/4」并列

ADR §17 g-2 已把尺寸定为公式；ADR §2 的「dispatch→STA 窗口常量、与 PSQSize 无关」只是当时的动机描述。建议把前半句改写为「本来按窗口常量估计，最终值由 ADR §17 裁定为 `PSQSize/4`」。

#### [m-5] PSQ §3.1 L120 — STA 路径未提及 data-only ORB 读出/释放步骤

§3.2 L126 与 §4 L237（intra-pass 第 4 项）都说 STA 路径负责「read-out-and-free of §3.2 的 data-only 条目」，但 §3.1 的规范步骤表没有这一步。实现者照 §3.1 写会漏放释放。建议在 §3.1 的步骤里加一条「若该 `vsq_id` 存在 ORB data-only 条目，先读出并路由其字节，随后释放该 ORB 槽（不动 credit）」。

#### [m-6] PSQ §5 L247 — 「unbounded frontier-fact walks」未给上界/断言

本 spec 坦白地把前沿事实 walk 声明为无界并作为 CL 简化（与 VLQ §5 同款），方向与模板的 HW-friendly（无无界循环）要求相反。建议在保留 CL 简化的同时补一句工程化的边界陈述（例如「RTL 实现按 ≤X 项/拍分段并带 resume 点」），让实现者知道「无界」只是 CL 建模便利、不是硬件形态。

---

## 5. 需要架构师裁决的事项

1. **B-3（ADR §15 R1 / §14 G-10 的自洽缺陷）**：ADR 一边要求 PSQ 自算取消返还、并给未 STA uop 返回全额 `nsLsElem`，一边说该数据来自 `write_addr`。请裁定采用哪种补载体：`reserve_credits` 载荷带 `(vsq_id, nsLsElem)` 对（推荐，保持「VSQ 无新状态」），还是允许 PSQ 组合读 VSQ §2 既有的 `entries[i].nsLsElem`。裁定后需同步 PSQ §1.1/§2/§3.7、VSQ §1.2、parent W1。
2. **B-1（ADR §16 g-cc-split 的「distinct `idx`」未兑现）**：请裁定 AP=(a) `idx` 增加 line-index 派生位（需 Block §2.1 `ReqTagW` 的 `N` 位预算），或 (b) 强制该 pass 的两条 translate 跨拍发出。此议题同时牵动 PSQ §3.9 的 per-entry re-issue（两条同 VSQ id 的 cflow 会用同一个 tag 重试）。
2. **B-1（ADR §16 g-cc-split 的「distinct `idx`」未兑现）**：请裁定采用 (a) `idx` 增加 line-index 派生位（需 Block §2.1 `ReqTagW` 的 `N` 位预算），或 (b) 强制该 pass 的两条 translate 跨拍发出。此议题同时牵动 PSQ §3.9 的 per-entry re-issue（两条同 VSQ id 的 cflow 会用同一个 tag 重试）。
4. **M-4/M-2 的 W-row 归属**：请确认「site-2 促销 fire = W4a，site-3 deferred fire = W4b」，并修订 parent W4a 行里那段「also carries the formal attribution of the PSQ's TWO RAW fires」的过载表述（它已被 W4b 部分取代）。
5. **寄存器级**：`[g-19]`/`[g-19-carry]` 是在无 ADR 裁决的情况下靠 `write_addr` 回值类型自行闭合的（PSQ §8 L327、SU §8 L299 均已明写）；建议在 Consolidated register 里记为「已实现闭合、无新裁决」，避免再被视为 open flag。

---

## 6. 一段话就绪度结论

两份子块规格对 ADR 0043 的整体落地度高：54 条适用裁决 48 条已落地、6 条部分落地、0 条未落地或逆裁决；所有高危禁令项（`seqnum` 禁令、标量 `nsLsElem = 2`、UnalignQueue/`xhold`/`paddr2`/`memory_type2`/`sc_released`/`st_data_ready_vec` 清理、I16 两站点、`vsq_id` 重键及其具名消费者 RAW/LRQ 跟随）全部干净，`vsq_id` 发布链是完整的（28 处出现点覆盖所有消费入口，未发现此前那种「PSQ 发布、消费者没改」的半落地）。

然而，**尚不建议直接进入实施**：三处共处需要先收口——（i）未 STA uop 的取消返还无数据来源，会让 credit 在每次未 STA 向量的 squash 时泄漏并最终吸死接纳（B-3，含 ADR 自身的自洽缺陷，需架构师裁决）；（ii）跨行标量 store 的两个 translate 请求必然同 tag 而响应不带 vaddr，每一次跨行 store 的 s1 都无法分辨两条线（B-1）；（iii）StoreUnit 缺少 `nsLsElem` 的任何来源，向量 store 的 `nsLsElem − psLsElem` 释放数额不可导出（B-2）。

除这三条 B 之外，还有 6 条 M（PSQ §8 的 `g-7` 自相矛盾、W4a/W4b 归属互斥、`entry_ctrl` 幻影接口、ORB 条目结构与 ORB-full 处置缺失、VSQ 链头声称不成立、`xlate_epoch` 无存储行）与 9 条 m；这些不阻断理解但会直接误导实现者，建议在 Phase 2 用同一批次的文本 pass 处理（B/M 先、m 尾随）。**判定：可作为「已审查清单」发布，但 3 条 B 必须 gated 于架构师裁决；裁决前不建议据这两份文档生成代码。**
