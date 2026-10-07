# A7 — 向量三件套评审（VectorLSQ / MergeBuffer / VLQ）

> 评审对象：`LSQv2_VectorLSQ_SubBlock_Spec.md`（235 行）、`LSQv2_MergeBuffer_SubBlock_Spec.md`（227 行）、`LSQv2_VirtualLoadQueue_SubBlock_Spec.md`（196 行）
> 权威源头：ADR 0043（`0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`，237 行，全文已读）+ plan-set Rev S3 + `_TEMPLATE_CL_Block_Spec.md`
> 交叉核对：`LSQv2_Block_Spec.md`（仅 §2 参数表 / §3 接口契约 / §4 子块表 / §6 端到端流）、`LSQv2_LSQParentCL_SubBlock_Spec.md`（仅接口行与字段名）、`LSQv2_LoadUnit_SubBlock_Spec.md`、`LSQv2_StoreUnit_SubBlock_Spec.md`、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`、`LSQv2_LoadQueueReplay_SubBlock_Spec.md`、`LSQv2_VirtualStoreQueue_SubBlock_Spec.md`
> 基线：`eabc1d9e62`（干净）；本轮未新增/修改任何被评审规格（仅新增本文件）

---

## 1. 裁决覆盖矩阵

判定口径：**已落地** = 三件套中责任归属本组的文本已按裁决写成规范；**部分落地** = 主体已落地但存在缺口/陈旧措辞/契约字段未闭合；**未落地** = 无文本；**与裁决矛盾** = 文本与裁决相反。**N/A** = 裁决责任不在本组三件套（在他处已核对存在）。

| 裁决 ID | 判定 | 锚点（文件 § / 行号） | 备注 |
|---|---|---|---|
| §1 分解层次（instruction→uop→flow→cflow） | 已落地 | VectorLSQ §0 I15(L18)、§2 流数表(L73–81)、§3.4(L118–126) | `nsLsElem` 静态函数表述正确 |
| §1 cflow 合并（按 64B line 成员资格，非地址连续） | 已落地 | VectorLSQ §2(L87) 自然对齐不变量、§3.4 末段(L128)；MB §1.1 beat 行(L48) | 合并计算本身在 L/STA（§1 下条） |
| §1 bank 几何（banks=VLENB，bankaddr=log2(64/VLENB)，一 cflow 一 beat） | 已落地 | MB §1.1(L48)、§0(L24)、§6 `test_reverse_bank_map.py`(L165) | 2/1/0 位与 VLEN 三档均在测试义务内 |
| §1 B-6 操作数投递（execute 端口携带完整地址操作数集） | 已落地 | VectorLSQ §0(L23)、§1.1(L47–48)、§5 "No register reads here"(L155) | 「VectorLSQ 永不读寄存器」三处一致 |
| §1 replay 从 LRQ 存储地址重译、操作数不重读 | 已落地 | VectorLSQ §0(L23)、§3.2 #3(L108)；MB §3.1 #3(L84)、§3.4 #8(L116) | 与 MB `g-V10` 硬错断言同源 |
| §2 free-list PSQ / dispatch 预留 / STA 释放 | 已落地 | VectorLSQ §0(L16)、§3.1 #2(L100)、§3.3 #2(L114) | `free += nsLsElem − psLsElem` 指向 PSQ 单计数器（§12 R2） |
| §2 masked-off 不分配任何东西 | 已落地 | VectorLSQ §0(L16)、§3.1 #4(L102)、§4 #1(L142)；MB §2 参与式(L76)、§3.1 #2(L83)、§7  struck 表(L195) | born-`vec_inactive` 仅以 supersession note 形式出现（3 处，全部为作废声明），无残留 |
| §2 B-5（`dest_vec_reg` 搭 `alloc_slot`；`reg_offset` 退休） | 已落地 | VectorLSQ §1.2(L55)；MB §0 B-5(L21)、§2(L65) | |
| §2 B-9（`VStdEntries` / `VStoreDataPorts`） | 已落地 | VectorLSQ §0 V10(L22)、§0 E4a(L25)；Block §2.2 `VStdEntries=8`(L170) | |
| §2 B-10（`VecUopEntries` 有界 + W1 echo 折入） | 已落地 | VectorLSQ §2(L70)、§3.1 #3(L101) | `=uopNum_max=8`（§17 g-V3） |
| §2 「loop-end ∧ all-STA-acked」释放 | 已落地（修正形式） | VectorLSQ §3.3 #3(L115)、§7 表(L194) | 采用 §12/§15 的 STA-ack ∧ STD-trigger；旧措辞已 struck |
| §2a 排空顺序（VSQ 序，K=DcacheWritePorts） | 已落地（交叉引用） | VectorLSQ §4 #6(L147) | 责任在 PSQ/VSQ |
| §6 NSQ 仅向量 | 已落地 | VectorLSQ §3.1 #2(L100) | 与 Block §4 row 3(parent) 一致 |
| §6a VLQ per-uop / LRQ = per-cflow 物理结构 | 已落地 | VLQ §0/§1.1/§3.3(L86–94)；VectorLSQ §3.2 #2(L107) | `LRQSize == VLQSize` 仅以 SUPERSEDED 形式出现 |
| §6a MB 形状不变（per-uop slot + 逐元素位图） | 已落地 | MB §0(L25)、§2(L71–72) | |
| §7 向量非对齐 raise | 已落地 | MB §0(L24) 不变量段 + §6 `test_elem_alignment_invariant.py`(L171)；VectorLSQ §2(L87) | F-61 仅以作废声明出现（MB L24） |
| §7a 命名 `nsLsElem`/`psLsElem` | 已落地 | VectorLSQ §2(L73)、§3.3 #2(L114) | |
| §8 D-1 = B（一条 ROB entry per 指令） | 已落地 | VectorLSQ §0(L28) | 并据此 struck `uops[rob_idx]` |
| §8 R1 head-early per-uop drain | 已落地 | VectorLSQ §3.6(L138)；MB §3.2 #5(L97)（Q40 per-uop） | store 侧 drain 责任在 PSQ/VSQ |
| §8 R2 drain-then-trap | 已落地（交叉引用） | VectorLSQ §3.5 #3(L134)；MB §3.4 #7(L115) | 与 §17 g-13（owner = VSQ head walk）一致，本组只做 cross-ref，**未越权归属** |
| §8 R3 post-vstart cancel | 已落地 | VectorLSQ §3.5 #3(L134)、§4 #3(L144)；MB §3.5(L118–127) | |
| §8 vstart 三情形 | 已落地 | VectorLSQ §3.5 #3(L134) | |
| §8 STD 路由（uop 粒度 + 逐 cflow `write_data`） | 已落地 | VectorLSQ §1.3(L64)、§3.3 #2(L114) | 元素→cflow map 构建者归 StoreUnit STA（§16 g-15） |
| §9 向量 LFST CSR-gated | 已落地（交叉引用） | VectorLSQ §5(L154) | 机制 home 在 StoreSetCL / Block §2.3 |
| §11 credit-metered sizing | 已落地 | VectorLSQ §2(L70) 引用 Block §2.2 | |
| §11 exec-context 调用 ratified（B-4） | 已落地 | MB §0(L20)、§1.1(L47)、§6 `test_exec_context_producer.py`(L172) | 唯一生产者 = parent W2a（M17） |
| §11 每 uop `create_vec_load`（Q40） | 已落地 | MB §1.2(L56)、§3.2 #5(L97) | |
| §11 cflow translate Nack 条目驱动重试 | 已落地 | VectorLSQ §3.3 #3(L115)、§5(L152) | |
| §12 R2（PSQ 拥有 `free_credits`） | 已落地 | VectorLSQ §3.3 #2(L114) "from the PSQ's `free_credits` — the single counter" | |
| §12 R3（LRQ 在 generation 分配） | 已落地（交叉引用） | VectorLSQ §3.2 #2(L107) | |
| §13 R6（`SEGMENT ∧ nf=0` 硬 raise） | 已落地 | VectorLSQ §2(L89–93)、§3.1 #1(L99)、§6 `test_nf_encoding.py`(L176) | 含 Spike 依据与「非 segment 的 nf=0 正常接受」反例 |
| §14 G-2（beat 宽度 = VLENB + 逐字节 bankaddr） | 已落地 | MB §1.1(L48)、§0(L12) | |
| §14 G-11（load 记录在执行 accept 释放） | 已落地 | VectorLSQ §3.2 #4(L109)、§3.6(L138)、§8 #1(L226) | |
| §14 G-12（ordering marks 走 parent 的 pending 表） | 已落地 | VectorLSQ §1.1(L47)、§3.2 #2(L107)、§7 表(L198) | 记录保持 shape-only |
| §15 R2（零参与 uop vacuous 完成） | 已落地 | MB §3.2 #1(L89)/#3(L95)、§6 `test_zero_participation.py`(L155)；VLQ §3.2 #2(L86)、§3.5(L121)；VectorLSQ §2(L85)、§3.2 #4(L109) | 三处触发边一致（见 §4 专项） |
| §15 R5（G-11 作用域仅 `uops[]`） | 已落地 | VectorLSQ §2 记录行(L70)；MB §0(L22) | 两组都写了去混淆说明 |
| §16 g-1 / g-P6（`FlowIssueRate=1`） | **部分落地** | VectorLSQ §0(L22) 仍写 "pending a ruling (Block §2.3 gap g-1)"；Block §2.3(L212) 已写 "RATIFIED by ADR §16 (`g-1`/`g-P6` closed)" | 陈旧 open 措辞，见 V-M2 |
| §16 g-15（元素→cflow map 构建者 = StoreUnit STA） | 已落地 | VectorLSQ §0(L25)、§1.1(L48)、§1.3(L64)、§3.3 #2(L114) | |
| §16 g-L15（`mb_index` + 向量 `lq_idx` 上 `execute_vec_load`） | **部分落地** | Block §3.5(a)(L355) 与 Block §17 表(L637) 已加；**VectorLSQ §1.1(L47) 的 payload 行两者皆无** | 见 V-M1 |
| §17 g-V3（`VecUopEntries=8`） | 已落地 | VectorLSQ §2(L70)、§8 #3(L228) | 含「每指令 vs 在飞」concern 的正面回答 |
| §17 g-V4（`set_store_delivery_done`） | 已落地 | VectorLSQ §1.3(L64)、§3.3 #3(L115)、§8 #4(L229) | 消费方为本块，生产方 parent `W19b`（已核对存在，parent L77） |
| §17 g-V5（W2→STA/LDU 传输） | **部分落地** | VectorLSQ §8 #5(L230) 表述为「operand tuple 走 parent pending 表」，与 parent §7(L192) 的规范读法（identity 在表、values 在 execute 端口）冲突；且 store uop 无 `lq_idx` 键 | 见 V-M3 |
| §17 g-V6（below-vstart 重发跳过值写） | 已落地 | MB §3.5(L122–126)、§1.2(L56)、§6 `test_vstart_resume.py`(L159) | 且与零参与完成做了显式区分（L126(ii)） |
| §17 g-V7（min-faulted-element 规则） | 已落地 | MB §3.4 #1(L108)、§5(L144)、§6 `test_first_fault.py`(L160) | 推导三步 (i)–(iii) 完整 |
| §17 g-V8（`seqnum` = `alloc_slot` 上的 dispatch pass-through） | **部分落地** | MB §1.1(L46)、§2(L66)、§8 #3(L222) 已落地；**VectorLSQ §1.2 alloc_slot payload(L55) 与 §1.1 accept_vec_uop payload(L46) 均未列 `seqnum`** → 上游两跳缺失 | 见 MB-M1 / V-M4（MB §8 #6 自报了 alloc_slot 一跳，未报 accept_vec_uop 一跳） |
| §17 g-V9（仅截断 uop 发 `vl_new`） | 已落地 | MB §3.4 #6a(L114)、§1.2(L56)、§6 `test_multi_uop_vl_new.py`(L161) | |
| §17 g-V10（重写不一致 = 硬错） | 已落地 | MB §3.1 #3(L84)、§0(L25)、§3.4 #8(L116)、§6 `test_rewrite_mismatch_hard_error.py`(L154) | |
| §16/§17 g-5（beat 宽度 vs 冻结 64 位） | 已落地（tombstone） | MB §7(L214)、§8 #7(L226) | UQ 已随 §15 R4 删除，MB 无任何 UQ 引用 |
| §18 `accept_vec_uop` 命名裁决 | 已落地 | VectorLSQ §1.1 port-name 调和段(L60)、§8 #7(L232) | 双名字保留，符合裁决 |
| §18 g-9（CSR `slvpredctl` bit 9）/ g-store-pc-carrier | N/A | — | 责任在 StoreSetCL / RAW |
| §19 g-7 / g-10 | N/A | — | 责任在 parent/PSQ/VSQ |
| seqnum 禁令（不得进入功能语义） | 已落地 | MB §1.1(L46)「pass-through ONLY」、§2(L66)「functionally inert」、§6 `test_seqnum_passthrough.py`(L174)；VLQ §3.5 #3(L115)「diagnostic mirror … ignored functionally」 | 三件套内**无** `youngest_seqnum` 被称为 "authoritative key" 的措辞（该措辞在 Block §6.1 step 6，不在本组） |
| 废止模型残留（per-flow PSQ 槽 / marker bundle / born-`vec_inactive` / 槽内 `paddr2`/`cross` / LRQ==VLQ / `st_data_ready_vec` / whole-chunk splice / F-59~62） | 已落地（无残留） | VectorLSQ 3 处 `vec_inactive` + 1 处 marker bundle 全在 supersession 句（L16/L102/L182）；MB 1 处 F-61 为作废声明(L24)；VLQ 1 处 `LRQSize==VLQSize` 为 SUPERSEDED | 逐项 grep 通过 |

**汇总：核对 46 条裁决 → 已落地 42 · 部分落地 4（`§16 g-1`、`§16 g-L15`、`§17 g-V5`、`§17 g-V8`） · 未落地 0 · 与裁决矛盾 0。**

---

## 2. MergeBuffer §8 + VectorLSQ §8「ADR-silent 待裁决项」逐条复核

结论先行：**两个 §8 里没有一条是真的 ADR-silent。** 两条都不是「待架构师裁决」清单，而是**已裁定项的墓碑区 + 跨文件 follow-up 区**；但两者的小节标题仍写着「Open Items (flagged — **ADR-silent**; for the architect)」，与正文直接矛盾——这正是「已裁定但存档没更新」的形态（见 MB-M2 / V-M5）。

### 2.1 MergeBuffer §8（L216–227，共 8 条）

| # | 条目 | 是否真 ADR-silent | 覆盖它的裁决 |
|---|---|---|---|
| 1 | Q40 重写-vs-跳过 pin `[g-V6]` | 否 | ADR §17 `g-V6` — RULED：跳过值写。机制 home §3.5 |
| 2 | whole-chunk first-fault 切片映射 `[g-V7]` | 否 | ADR §17 `g-V7` — RULED：min-faulted-element 规则。机制 home §3.4 #1 |
| 3 | `create_vec_load` 的 `seqnum` 字段 `[g-V8]` | 否（已裁定，但**遗留一条未闭合的线**） | ADR §17 `g-V8` — RULED：dispatch pass-through，功能惰性。**残余**：VectorLSQ 侧未列出该字段（即 §8 #6） |
| 4 | 多 uop 的 `vl_new` 归属 `[g-V9]` | 否 | ADR §17 `g-V9` — RULED：仅截断 uop 发。机制 home §3.4 #6a |
| 5 | 错值/推理恢复 `[g-V10]` | 否 | ADR §17 `g-V10` — RULED：硬错（raise）。机制 home §3.1 #3 |
| 6 | `seqnum` 上游腿缺失 | **不是架构师问题，是组内契约缺口** | 由 `g-V8` 派生；责任在同一批的 VectorLSQ §1.2/§1.1 行 |
| 7 | `[g-5]` tombstone 复核 | 否（且无需文本位） | ADR §14 G-2 + §15 R4 |
| 8 | `alloc_slot` 界 / `mb_free_count` 准入 | 否（自证一致） | ADR §11 Q38；Block §2.6 / §3.6 / parent §3.1 #2 均已核对存在 |

**判定：8/8 已被裁决覆盖，0 条真 ADR-silent。**

### 2.2 VectorLSQ §8（L224–235，共 10 条）

| # | 条目 | 是否真 ADR-silent | 覆盖它的裁决 |
|---|---|---|---|
| 1 | load 记录释放条件 `[g-V1]` | 否 | ADR §14 G-11 |
| 2 | uop 记录释放条件措辞 `[g-V2]` | 否 | ADR §12（ratified 形式）/ Block §2.6 |
| 3 | `VecUopEntries` 规模 `[g-V3]` | 否 | ADR §17 `g-V3`；concern 已在正文正面回答 |
| 4 | STA-ack/STD-trigger 通知面 `[g-V4]` | 否 | ADR §17 `g-V4` → `set_store_delivery_done` + parent `W19b` |
| 5 | 操作数集传输 `[g-V5]` | 否（但**表述与规范读法冲突**） | ADR §17 `g-V5`；parent §7(L192) 的「identity 在表、values 在端口」才是可执行读法 |
| 6 | `[L10]` `+1` struck | 否 | Block §2.3 `VLoadPorts` 行（L209）已声明该界 |
| 7 | `[Q1]` `accept_vec_uop` 命名 | 否 | ADR §18 收尾裁决（约定，双名保留） |
| 8 | `SEGMENT ∧ nf=0` | 否 | ADR §13 R6 硬 raise |
| 9 | `field_idx`/`chunk_idx` 载荷 | 否（已 LANDED） | Block §3.5(a) 已载两字段 |
| 10 | `[g-P9]` `UNIT_STRIDE_WHOLE` 的 `EEW=64` 域 | 否 | ADR §17 `g-P9`；Block §3.5(a) #1 已加同域 |

**判定：10/10 已被裁决覆盖，0 条真 ADR-silent。**

---

## 3. `mb_index` 存在性专项

**结论：`mb_index` 在本组内确实存在、被导出、且有三处消费者；但 parent 侧的「latch 记录」与「状态行」字段清单里没有它，构成一条未闭合的线。**

证据链（全部核对到具体行）：

| 环节 | 文件 / 行 | 内容 |
|---|---|---|
| 产生 | VectorLSQ §1.2(L55)、§0 V15(L26) | `alloc_slot`（load）返回 `mb_index`；「`mb_index` is born here（the `alloc_slot` echo）」 |
| 记录 | VectorLSQ §2(L70) | `uops[uop_id]` 记录含 `mb_index? (load)` |
| 消费 1 | MB §1.1(L46) | `alloc_slot` 组合返回 `(ok, mb_index)`；slot 身份 = `(mb_index, entry_id)`（§0 L23） |
| 消费 2 | parent §1.2 **W2a**(L56) | `vec_exec_context(tid, mb_index, vma_mask[VLEN], old_vd[VLEN])` —— **载荷里确有 `mb_index`** |
| 消费 3 | Block §3.5(a)(L355) | `execute_vec_load` payload 显式含 `mb_index, lq_idx`（ADR §16 `g-L15` 已 landed，Block §17 表 L637 亦记录） |
| 缺口 A | VectorLSQ §1.1(L47) | 该块的 `execute_vec_load` payload 行**未列 `mb_index`/`lq_idx`**（→ V-M1） |
| 缺口 B | parent §1.2 **W18a**(L74) / §2 `state_pending_lq`(L186) | latch 记录与状态字段清单 = `{valid, lq_idx, rob_idx, uop_idx, sq_snap, ss_dep{...}, aq_class, strictly_ordered, pc, is_vector_uop, amo_sq_phys_idx, sc_rec_ref}` —— **无 `mb_index`** |
| 放大点 | parent §7(L192) | 该段散文声称「the table carries the tuple's identity … plus the **`mb_index` echo**」「the table **is** the dispatch-edge latch for the `lq_idx`/`mb_index` pair」——与 L74/L186 的字段清单直接冲突 |

**即：另一组上报的「parent W18a 载荷缺 `mb_index`」在本组侧被证实**——`mb_index` 不是虚构字段（W2a 与 Block §3.5(a) 都在用它），而是 parent 的 latch 边/状态行没有为它留出位置。修复方向应落在 parent（W18a 记录 + `state_pending_lq` 补 `mb_index`），本组三件套只需保持 VectorLSQ §1.1 的 payload 行与 Block §3.5(a) 对齐。

---

## 4. participating 集合三处一致性专项

**结论：集合公式三处完全一致；触发边三处一致；但「元素」与「流」在 whole-chunk 模式下不是同一东西，且 `vl_eff` 的定义只在其中一份文件里。**

| 位置 | 原文公式 | 一致 |
|---|---|---|
| 自适应/预留侧 — VectorLSQ §2(L83)、§4 #1(L142) | `element indices in [vstart, min(vl, vl_eff)) ∩ mask` participate | ✔ |
| cflow 生成侧 — Block §6.4 step 4(L515) | `participating = [vstart, min(vl, vl_eff)) ∩ mask` | ✔ |
| MB 回填侧 — MB §2(L76) | `e participates iff vstart ≤ e < min(vl, vl_eff) AND mask[e]` | ✔ |
| 完成判定侧 — MB §3.2 #1(L89) | `every participating element valid ([vstart, min(vl, vl_eff)) ∩ mask)` | ✔ |
| ledger 侧 — VLQ §3.2 #2(L86)、§3.5(L121) | 同式，且零参与 vacuous 完成 | ✔ |

触发边三处一致（`alloc_slot` / `vec_exec_context` 边，非 arrival）：MB §3.2 #1(L89)、VLQ §3.2 #2(L86)+§3.5(L121)+§7(L190)、VectorLSQ §2(L85)+§3.2 #4(L109)+§7(L210)。VLQ §3.5(L121) 甚至显式声明「The two homes agree on the trigger (VERIFIED)」。

两处需注意（不构成集合不一致，但影响可判定性）：

1. **`vl_eff` 只在 MB 定义**（MB §3.2 #2(L94)：slot 自己的装配期局部量，= §4 截断值，否则 = `vl`）。VectorLSQ §2/§4 #1 与 VLQ §3.2 #2 都直接引用它而无定义或指向 → 自包含性缺陷（V-m2）。
2. **whole-chunk 模式下「流」≠「元素」**：`UNIT_STRIDE_WHOLE` = `VLENB/8` 个 8B slice 流，而元素数 = `VLEN/EEW`。三处公式都按**元素**表述，这一点是正确的（参与是元素概念），但 VectorLSQ §2(L78) 的流数表与 MB §2 的 `elem_valid[MaxFlowNum]` 索引基数不同，读者容易混淆；建议在 VectorLSQ §2 补一句「参与集按元素计，与流数无关」。

---

## 5. 发现清单

分级：**B** = 阻断（可导致错误架构结果 / 契约不可实现）；**M** = 中（误导实现者或下一轮审计、跨文件不一致）；**m** = 轻微（措辞、引用、自包含性）。

### 5.1 `LSQv2_MergeBuffer_SubBlock_Spec.md`

#### [B] MB-B1 — §2 / L69、L76 — 无掩码（vm=1）情形的参与判定不可判定；`has_mask` 声明了但零消费者

```
| `mask[VLEN]` + `has_mask` | 0 / False | `vec_exec_context` (only) |
  The exec-context mask (B-4/Q39) — the participation test's mask source …
  **`mask[e]` = 1 ⟺ element `e` is mask-active** …
**Participation (normative):** element `e` **participates** iff
`vstart ≤ e < min(vl, vl_eff)` AND `mask[e]`
```

**为什么错：** 一组三处叠加。(a) 参与判定是`∧ mask[e]`，`mask[]` 复位为全 0，且只由 `vec_exec_context` 写入；(b) 全域 grep 显示 `has_mask` 在本文只有**声明、零消费者**（L12/L20/L47/L69 全是「slot gains mask/has_mask」类描述，无任何规则读它）；(c) 全集合（含 Block §3.5(a) L355）**没有任何位置规定无掩码指令的 `vma_mask[VLEN]` 编码**（是全 1？还是不读 v0？）。ADR §2/§11 的公式本身也是 `∩ mask`，把这一格留空了。
**后果被 ADR §15 R2 放大：** 在 vacuous 完成规则落地之前，mask 编码错误的症状是「卡住」；现在症状变成**静默错误答案**——参与集被判空 ⇒ 不访存、直接以 `old_vd` 完成、slot 释放、后续 beat 被 `entry_id` 过滤器丢弃。而**绝大多数向量 load 是无掩码的**，这是最高频路径。
**建议纠正方向（机制，不贴 diff）：** 二选一并写死：(1) 规定生产者契约——无掩码指令的 `vma_mask[VLEN]` 必须为全 1，`has_mask` 仅作诊断镜像（并加一条断言测试）；或 (2) 让 `has_mask` 成为判定的短路项——`has_mask = False ⟹ mask[e] = 1 ∀e`，并在 §2 参与式里写成 `∧ (has_mask ? mask[e] : 1)`。任选其一后，§2 的 `has_mask` 必须有明确消费者，并新增 `test_unmasked_uop.py` 断言无掩码 uop 的每个元素都参与、都从内存取数。
**需要架构师裁决：** 选 (1) 还是 (2)（(1) 改动面在 ReadOperand/execute 端口侧，(2) 改动面在 MB 判定式）。

#### [B] MB-B2 — §3.2 #3(L95) × §3.2 #6(L98) × §5(L147) — 完成发射的仲裁与 slot 释放未分离，落选者的完成载荷无处安放

```
#3: … set `done`; free the slot (available for `alloc_slot` from the next cycle).
#6: multiple slots completing same-cycle → oldest `(rob_idx, entry_id)` first …
     `≤ VLoadPorts` `create_vec_load` per cycle; losers re-fire next cycle
     (they are done — no loss, no re-assembly).
§5: multi-`vl` simultaneous completions (> `VLoadPorts` per cycle are queued, §3.2 #6)
```

**为什么错：** 三句话互斥。`VLoadPorts = 1`（Block §2.3 L209），而一个指令最多 8 个兄弟 uop（Block §2.1），一拍内多个 slot 同时填满位图是**常态**（MB §1.1 beat 界是 `≤ LoadPorts`，即一拍最多 3 个 beat）。若按 #3 字面理解「完成 pass 无条件 fire + set done + free slot」，则落选者的 slot 已释放、`done` 已置，次拍**没有任何状态**能再把它发出去——`create_vec_load` 丢失、VLQ mark 丢失 ⇒ 目的寄存器永远不写、VLQ entry 泄漏（正是 MB §3.4 #7 与 VLQ §3.5 费力要避免的那个 hang）。反过来若按 #6 理解「落选者保留并次拍重发」，则 #3 的 free 必须是有条件的，且 #6 的「they are done」与 §2 的 `done` 位（"Exactly-once guard"）语义冲突。§5 说「queued」，但 §2 的 slot 状态表里**没有任何 pending-fire 队列字段**。
**建议纠正方向：** 把「完成判定」与「完成发射」拆成两级：判定仍在同一 pass 完成并置一个 `complete_pending` 真实状态位；#6 的仲裁只挑 ≤ `VLoadPorts` 个发射，发射成功才 `set done` + free；未发射者保留 slot（不 free、不置 `done`），次拍重入仲裁。若确实要「同拍即释放 slot」，则必须声明一个独立于 slot 的完成载荷队列（含 `data`/`fault_info`/`vl_new`/`entry_id`）并给出其容量界与 squash 时的丢弃规则。测试需在 `test_completion_arbitration.py` 中加「同拍 3 个 slot 完成、`VLoadPorts=1` ⇒ 三个 `create_vec_load` 最终都发出、三个 VLQ mark 都落地、无重发、无重复」。
**需要架构师裁决：** 保留 slot 重试（简单、占 MB 容量）vs 独立完成队列（不占容量、需新结构）。

#### [M] MB-M1 — §1.1(L46) / §8 #6(L225) — `seqnum` 上游两跳都未列出，MB 声明锁存的字段其发送方不发送

```
| `alloc_slot` | VectorLSQ (VectorLSQ §1.2) |
  `(tid, rob_idx, seqnum, dest_vec_reg, nsLsElem, … entry_id)` | …
  **`seqnum` … latched on the slot (§2) and re-emitted on the completion's
  `create_vec_load`** … VectorLSQ §1.2's `alloc_slot` payload row does **not**
  list `seqnum` today, so the pass-through has no stated upstream leg
```

**为什么错：** MB §8 #6 已自报 alloc_slot 这一跳，但漏了更早的一跳：VectorLSQ §1.1(L46) 的 `accept_vec_uop` payload（`the full VecLSQUop … + (tid, rob_idx, uopIdx, pc, is_load)`）同样没有 `seqnum`，而 `VecLSQUop`（Block §3.5(a) L327 附近）也不含它。按 ADR §17 `g-V8`，源头是冻结 `insert_load` 的 `seqnum`（Block §3.1）→ parent W1 → VectorLSQ `accept_vec_uop` echo → `alloc_slot`。**中间两跳都无文本**，则「dispatch pass-through」在组内不可实现，而 §6 的 `test_seqnum_passthrough.py` 又断言该字段从 `alloc_slot` 锁存——两条规格互相不可满足。
**建议纠正方向：** 在 VectorLSQ §1.1 的 `accept_vec_uop` payload 与 §1.2 的 `alloc_slot` payload 各补 `seqnum`（标注「冻结 `insert_load` 载荷的 pass-through，功能惰性」）；或反之，由 MB 声明该字段可为任意值并在 §1.1 注明「sender 可不提供」——但后者与现有测试义务冲突，宜取前者。

#### [M] MB-M2 — §8 标题(L216) — 标题称「ADR-silent; for the architect」，正文 8/8 已裁定

```
## 8. Open Items (flagged — ADR-silent; for the architect)
… The five flags this file carried (`g-V6`, `g-V7`, `g-V8`, `g-V9`, and the
`g-V10` note) are all RULED; items 1–5 below are their TOMBSTONES …
```

**为什么错：** 标题与正文直接矛盾，且矛盾方向有害——下一轮审计按标题扫到「Open Items」会把已裁定项重新上报为待裁决（本轮 §2 已验证 0 条真 silent）。
**建议纠正方向：** 标题改为「§8 Ruling tombstones and cross-file follow-ups」，段首一句声明「本节无 ADR-silent 项；1–5 为已裁定墓碑，6–8 为跨文件 follow-up」，并给每条加 `CLOSED/FOLLOW-UP` 前缀标记。

#### [M] MB-M3 — §3.2 #1(L89) vs §3.2 #4(L96) — 零参与完成的触发边写成「`alloc_slot` / `vec_exec_context`」，与 `has_exec_context` 前置条件只在括号里调和

```
#1: … it completes at the **`alloc_slot` / `vec_exec_context` edge** — i.e.
    the pass that makes both `has_exec_context` … available …
#4: if any assembly case reads `old_vd` or the participation test needs `mask`,
    and `has_exec_context` is still False, completion **waits**
```

**为什么错：** 参与判定必须读 `mask`（§2），而 `mask` 只在 `vec_exec_context`（issue 边）到达；dispatch 边（`alloc_slot`）**在原理上无法判定「全 masked-off」**，只能判定 `vstart ≥ vl`。把两条边并列命名为触发边，实现者完全可能实现成「dispatch 边即完成」——那对一个「稍后 mask 显示有参与元素」的 uop 会造成 slot 提前释放、后续 beat 被 `entry_id` 过滤丢弃的**静默数据丢失**。§3.2 #4 的前置条件救了它，但只在括号里，且 VLQ/VectorLSQ 两处都照抄了这个双命名。
**建议纠正方向：** 把触发边收敛为单一表述：`vec_exec_context` 边（context 到达的那一 pass）是唯一的 vacuous 完成触发点；`vstart ≥ vl` 可在 dispatch 边**预标记**但仍须等 `has_exec_context`。三份文件的措辞同步。

#### [m] MB-m1 — §3.1/§3.2/§3.3 — 同拍多事件（squash / `vec_exec_context` / beat / fault）无显式优先级

**为什么错：** §3.3 只说「同拍到达的 beat 被 §3.1 #1 过滤器丢弃」，但过滤器判据是 `valid ∧ entry_id`，而 squash 是否在同一 `@update_once` 内先于 beat 处理未声明；CL 约定（`@update_ff` 先于 `@update_once`）不足以固定同一层内多 callee 的先后顺序。fault 与 beat 同拍到达的次序也未声明。
**建议纠正方向：** 在 §3.1 前加一段优先级：squash > `vec_exec_context` > fault > beat（或实际设计次序），并给一条测试。

#### [m] MB-m2 — §3.2 #6(L98) vs §2(L64) — `rob_idx` 的两种身份描述冲突

**为什么错：** §2 明确「`rob_idx` … **never** used as the stale-arrival key … not uop-unique」，但 §3.2 #6 的仲裁键是「oldest `(rob_idx, entry_id)`」，即用 `rob_idx` 做**功能性排序键**。两者并不矛盾（`rob_idx` 是允许的键，且按指令序排序是对的），但同一字段在文件内被描述为「只是 squash filter」与「仲裁主键」会让读者困惑。
**建议纠正方向：** 在 §2 的 `rob_idx` 行补一句「仅在 squash 与完成仲裁两种场合作为指令级键；永不作为 uop 级身份/陈旧键」。

### 5.2 `LSQv2_VectorLSQ_SubBlock_Spec.md`

#### [M] V-M1 — §1.1(L47) — `execute_vec_load` payload 行缺 `mb_index` 与 `lq_idx`（ADR §16 `g-L15`）

```
| `execute_vec_load` | Issue router (W2) |
  `(tid, rob_idx, **uop_idx**, base_vaddr, stride, idx_operand[≤VLEN],
   vma_mask[VLEN], old_vd[VLEN])` | ≤ `VLoadPorts` / cycle | …
```

**为什么错：** ADR §16 `g-L15` 裁决「`mb_index` and the vector `lq_idx` ride `execute_vec_load`. Add both to Block §3.5(a) + LoadUnit §1.1」。Block §3.5(a)(L355) 已写成 `(…, old_vd[VLEN], mb_index, lq_idx)`，Block §17 表(L637) 也记录为 landed；但**本块的同一端口 payload 行两者皆无**，而该行是本块对该边的权威局部声明。VectorLSQ §1.1(L47) 与 Block §3.5(a)(L355) 因此逐字段不闭合。
**建议纠正方向：** 在本行 payload 补齐 `mb_index, lq_idx`，并注明「本块不需要二者（`mb_index` 已在 dispatch 的 `alloc_slot` echo 上），列出是为了与 Block §3.5(a) 的端口定义逐字段一致」——这样既不改变本块行为，也闭合契约。

#### [M] V-M2 — §0(L22) — `FlowIssueRate` 仍标「pending a ruling (Block §2.3 gap g-1)」

```
`FlowIssueRate` is retained as a cflow-generation pacing knob pending a ruling
(Block §2.3 gap g-1).
```

**为什么错：** ADR §16 `g-1`/`g-P6` 已裁定（`FlowIssueRate = 1` stays, as the generation pacer），Block §2.3(L212) 已写「**RATIFIED by ADR §16 (`g-1`/`g-P6` closed)**」。本块的「pending a ruling」是陈旧 open 措辞——与「同批其他组上报的 g-7/g-9/g-10/g-13 仍标 open」属同一形态，只是本组落在 `g-1` 上。
**建议纠正方向：** 改为「`FlowIssueRate = 1` — RULED（ADR §16 `g-1`/`g-P6`），the generation pacer；Block §2.3 为该值的单一来源，本块不再置评」。

#### [M] V-M3 — §8 #5(L230) / §1.1(L47) — `g-V5` 的落地表述与 parent 规范读法冲突，且键对 store 侧不存在

```
#5: The operand tuple **`(tid, rob_idx, uop_idx, operands)`** rides the
**parent's Q-5′ dispatch-latched pending table, keyed `lq_idx`** …
```

**为什么错：** 两条。(a) parent §7(L192) 给出的是可执行读法：「the table carries the tuple's **identity** … plus the `mb_index` echo — it does **not** carry the **operand values** … 'the operand tuple rides the pending table' must be read as **identity on the table, values on the port**」。本块 §8 #5 的字面表述会让读者把寄存器源操作数（`base_vaddr`/`stride`/`idx_operand`/`vma_mask`）也放到 dispatch-latched 表上，这**正是 Q-2/B-6 边界所禁止的**（dispatch 时刻不读寄存器）；本块 §0(L23) 与 §1.1(L47) 自己又写对了（操作数在 execute 端口），因此文件内部也不一致。(b) 键是 `lq_idx`，而 store uop 没有 `lq_idx`（store 的身份是 `vsq_id`），§1.1(L48) 的 `execute_vec_store` 也走同一张表却无此键可用。
**建议纠正方向：** 把 §8 #5 改写为 tombstone + 一句澄清：「`g-V5` 裁定的是**身份**走 parent 的 Q-5′ 表（`lq_idx` 键，load 侧；store 侧身份为 `vsq_id`），**操作数**走 execute 端口（Q-2/B-6）」，并引用 parent §7(L192) 的读法为规范。

#### [M] V-M4 — §1.2(L55) / §1.1(L46) — `alloc_slot` 与 `accept_vec_uop` payload 均未列 `seqnum`
与 MB-M1 同一条缺陷的发送方一侧。VectorLSQ 是 MB `alloc_slot` 的唯一发送者（MB §1.1 的 Caller 列明为 VectorLSQ），其 payload 行(L55) 为 `(tid, rob_idx, dest_vec_reg, nsLsElem, sew, eew, vma, vta, vl, vstart, vecMode, fof, sext, entry_id)`，无 `seqnum`；更早一跳 `accept_vec_uop`(L46) 也无。**建议：** 两行各补 `seqnum` 并标注为冻结 `insert_load` 的惰性 pass-through（与 MB-M1 同一处修复）。

#### [M] V-M5 — §8 标题(L224) — 同 MB-M2，10/10 已裁定却仍标「ADR-silent; for the architect」
**建议纠正方向：** 同 MB-M2（改为 tombstone 区标题 + 段首声明 0 条 ADR-silent）。

#### [m] V-m1 — §7(L195) vs §5(L153) — 同一文件对 Block §4 行的引用自相矛盾

```
L153: … belong to the vector STA/LDU paths … (Block §4 rows **11–12** = the
      compute site, row **13** = this file …)
L195: | Any residual claim that this block computes cflows (M2) |
        the compute site is **StoreUnit/LoadUnit §3.1a** (Block §4 row 13)
```

**为什么错：** Block §4 表(L412–414) 中 row 11 = LoadUnit、row 12 = StoreUnit（含「Vector-STA cflow computation + the element→cflow」）、row 13 = **本文件** VectorLSQ。因此「compute site = Block §4 row 13」是错的，正确应为 rows 11–12（本文件 §5 自己写的就是 11–12）。
**建议纠正方向：** §7(L195) 改为「Block §4 rows 11–12（row 13 是本块，记录 M2 更正）」。

#### [m] V-m2 — §2(L83)/§4 #1(L142) — `vl_eff` 未在本文件定义，也无指向
三份文件里只有 MB §3.2 #2(L94) 定义 `vl_eff`（slot 自己的装配期局部量：截断值，否则 `vl`）。VectorLSQ 与 VLQ 直接使用该符号。**建议：** 首次出现处加「`vl_eff` = 该 slot 的截断上界（MergeBuffer §3.2 #2）：无 first-fault 截断时等于 `vl`」。

### 5.3 `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`

#### [M] VLQ-M1 — §8(L196) — 两条 cross-family residual **均已落地**，且与本文 §3.5(L121) 自相矛盾

```
The residuals now (two, both outside this file):
(i) the MB §1.2 payload tuple — `(tid, rob_idx)` must gain the `lq_idx` …
    (C1-6/M16, the V family's edit); and
(ii) **Block §6.1 step 6's "a failing or parked uop holds the VLQ entry open"**
     must take the same **F-32 narrowing** … Both are recorded as cross-family
     notes, not as VLQ-side open items
```

**为什么错：** 两条都已落地，且本文 §3.5(L121) 自己证明了其中一条：
- (i) MB §1.2(L57) 现已是 **`(tid, [(lq_idx, rob_idx)])`**，并且 L57 明写「**The prior `(tid, rob_idx)` payload is struck**」；§8(L196) 前半句也承认「the port-name migration … has **landed** … in MergeBuffer §1.2's edge」，后半句却又说 payload 必须再加 `lq_idx`——**同段自相矛盾**。
- (ii) Block §6.1 step 6(L487) 已是「a **parked** uop (or an unfillable vector bitmap) **holds the VLQ entry open** … a scalar **fault** is a *completion* … so 'failing' here means never-completing only (**F-32 narrowing**)」；本文 §3.5(L121) 也写「**Block §6.1's wording carries the same narrowing**」——§3.5 说已落地，§8 说仍需补，**内部直接冲突**。
**后果：** 下一轮审计按 §8 的清单去重改两处已正确文本，是典型的「已裁定但存档没更新」。
**建议纠正方向：** §8(L196) 改为「两条 residual 均已由 MB 家族的那一轮落地（MB §1.2 payload = `(tid, [(lq_idx, rob_idx)])`；Block §6.1 step 6 已含 F-32 收窄），此处仅作墓碑，不再是 follow-up」。

#### [M] VLQ-M2 — §3.2 #2(L86) / §3.5(L121) — 引用「MergeBuffer §4 #7」「MergeBuffer §4」是悬空引用

```
L86:  … is marked like any other completion (LoadUnit §3.4 row 2 / MergeBuffer §4)
L121: … marked like any other completion (LoadUnit §3.4 row 2; MergeBuffer §4 #7)
```

**为什么错：** MergeBuffer 的 §4 是 **Timing** 表（L129–138，6 行、无编号），**不存在 §4 #7**。真正的目标是 **MergeBuffer §3.4 #7**（「The load's R2/R3 mirror」，L115）——正是这两处要引的内容。这正是历史事故（三处引用指向不存在的行）的同类；本轮对全部跨文件引用做了逐条核对，这是本组唯一一条悬空引用。
**建议纠正方向：** 两处均改为「MergeBuffer §3.4 #7」。（同轮已核对存在的引用：LoadUnit §3.4 row 2 = 「latched fault → Complete with exception」L155 ✔、LoadUnit §3.4 row 5 = Park L158 ✔、parent §4.2 L207 ✔、Block §6.1 step 6 L487 ✔、MB §3.2 #1/#3 ✔、VectorLSQ §3.2 #4 ✔、LoadUnit §3.1a L113 ✔、StoreUnit §3.1a L119 ✔、LRQ §1.1/§2/§3.1/§3.2/§3.5 ✔、VSQ §1.1/§1.3/§3.2 ✔、parent W2a L56 ✔、W18a L74 ✔、W18b L75 ✔、W19b L77 ✔、Block §2.3 `VLoadPorts` L209 ✔、Block §3.5(a) L355 ✔、Block §3.6 ✔、Block §4 rows 11–13 L412–414 ✔、Block §6.4 step 3/4/5 L514–516 ✔、Block §6.4a step 2/5 L521/524 ✔。）

#### [m] VLQ-m1 — §3.2 #2(L86) — 「Block §6.4 step 3」误引

```
… **A never-completing uop holds the entry open** … (Block §6.4 step 3; …)
```

**为什么错：** Block §6.4 step 3(L514) 讲 LRQ 在 generation 分配 + per-uop 排序门，不是「never-completing 占住 entry」。该论断的正确出处是 **Block §6.1 step 6(L487)**（本文 §3.5(L121) 自己引的就是它）。
**建议纠正方向：** 改为「Block §6.1 step 6」。

#### [m] VLQ-m2 — §3.3(L90) — 无界单 pass 前缀扫描的 HW 友好性

```
Every cycle, the dequeue scan walks from `state_deq_ptr` over the committed-state
entries … and frees the maximal contiguous prefix … The walk is unbounded
(a single `@update_once` pass; §5 drops XS's `CommitWidth = 8` scan bound).
```

**为什么错：** 有意取舍（且已文档化），但组合逻辑最长链 = `VLQSize`（parity 120），且释放计数可达 120/拍；规格未给出时序上界断言或分段方案，也没有性能计数器之外的最坏延迟声明（`deq_per_cycle` 只做观测）。
**建议纠正方向：** 保留取舍但补一句工程约束：说明前缀扫描是可综合的 priority-chain（O(n) 而非 CAM），给出目标频率下的上界或「必要时按 `CommitWidth` 分段且分段仅影响延迟不影响语义」的措辞；并让 `deq_per_cycle` 的最坏值成为一条断言而非仅观测。

### 5.4 跨文件 / 清单 D 专项结论（阴性结果已核实）

- **D1（`g-7`/`g-9`/`g-10`/`g-13` 仍标 open）：** 三件套中这四个 flag **出现次数为 0**（逐文件 grep 确认）。本组同类问题只有 V-M2（`g-1` 的陈旧 "pending a ruling"）。
- **D2（`youngest_seqnum` 被称为 authoritative key）：** 三件套**无此措辞**。VLQ §3.5 #3(L115) 为「diagnostic mirror (v1 parity), ignored functionally」；MB §2(L66) 为「Functionally inert」并配 `test_seqnum_passthrough.py` 的「nothing reads it」反向断言。（该违规措辞位于 Block §6.1 step 6(L487)「the authoritative key is `youngest_seqnum`」，不在本组三件套内，但建议同批修。）
- **D3（已裁定 keepAO 被写成待定/建议/选项）：** 三件套中 `keepAO`/「aq-rl 待定」类措辞 **0 次**；`aq_class`/`strictly_ordered` 在 VectorLSQ 中的 4 处（L47/L70/L107/L198）全部是「由 parent 的 dispatch-latched 表承载、本块不持有」的正确归属。
- **D4（`mb_index`）：** 存在且被 W2a / Block §3.5(a) 使用；缺口在 VectorLSQ §1.1 与 parent W18a/`state_pending_lq`（详见 §3）。
- **M 领域（用间接位判定「有无在飞实体」）：** 三件套**未见同类形态**。MB 的陈旧到达判定用真实状态 `slots[mb_index].valid ∧ entry_id ==` （§3.1 #1，L82），VLQ 用 `allocated ∧ committed`（§3.3，L90），VectorLSQ 用记录 `valid`；PSQ 的 `in_flight` 也是真实 per-entry 位。最接近的近似形态是 MB §2 的 `done`（「Exactly-once guard for `create_vec_load`」）——它是真实锁存而非调度位，但它与 §3.2 #6 仲裁落选路径的耦合正是 MB-B2 的根因，修 MB-B2 时须避免把 `done` 语义滑向「已调度」。
- **MergeBuffer slot 分配/归还闭包：** 除 MB-B2（仲裁 vs 释放）外，分配（dispatch，`alloc_slot`，与 VLQ entry 同属 all-or-nothing 准入）与归还（完成 / squash 两种，§3.2 #3 / §3.3）是闭合的；零参与、fault 截断、below-vstart 重发三类特殊完成都显式走同一归还路径（§3.2 #3、§3.4 #5、§3.5 #3(i)）。

---

## 6. 就绪度结论

**向量三件套在「保真度」上基本就绪：46 条适用裁决中 42 条已落地、4 条部分落地（`§16 g-1` 陈旧措辞、`§16 g-L15` 端口载荷缺两字段、`§17 g-V5` 表述与规范读法冲突、`§17 g-V8` 的上游两跳缺失），无「未落地」、无「与裁决矛盾」——两个 §8 的 18 条「ADR-silent 待裁决项」经逐条回查 ADR §1–§19 后确认 **0 条真 silent**（全部为已裁定墓碑或跨文件 follow-up），废止旧模型、seqnum 禁令、`masked-off 不分配`、`参与集三处一致` 等清单 A 高危项全部通过。但「一致性/自洽」上**尚不具备实现就绪度**：两条 B 级缺陷都落在 MergeBuffer 的核心完成路径上——(1) 无掩码指令的参与判定不可判定且 `has_mask` 零消费者，在 vacuous 完成规则落地后其症状已从「卡住」恶化为「静默错误答案」，而这是最高频路径；(2) 完成发射仲裁（`VLoadPorts = 1`）与 slot 无条件释放在同一 pass 内互斥，落选者的 `create_vec_load` + VLQ mark 无任何状态承载，一个指令最多 8 个兄弟 uop 同拍完成时是常态路径，症状是丢失写回 + VLQ entry 泄漏。其余 8 条 M 级（两个 §8 标题与内容矛盾、VLQ §8 两条 residual 已落地却仍列 follow-up 并与本文 §3.5 自相矛盾、VLQ 的 `MergeBuffer §4 #7` 悬空引用、`seqnum` 上下游两跳缺失、`execute_vec_load` 载荷与 Block §3.5(a) 不闭合、`g-V5` 表述冲突、`FlowIssueRate` 陈旧 open 措辞、零参与触发边双命名）和 5 条 m 级（引用自相矛盾、误引、`vl_eff` 未定义、同拍优先级缺失、无界扫描）均为存档/措辞类，不改变机制。**建议：修复 2 条 B 级（其中 MB-B1 需架构师在「生产者填全 1」与「`has_mask` 短路」之间裁决，MB-B2 需架构师在「保留 slot 重试」与「独立完成队列」之间裁决）后进入实施；4 条部分落地与 8 条 M 级可作为一个「存档同步批次」与 V 家族同批改，不单独阻塞。**
