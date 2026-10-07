# A4 — RAW / RAR 保真度与自洽性评审（LoadQueueRAW + LoadQueueRAR）

> **评审对象（全文通读）**
> - `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md`（217 行）
> - `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueRAR_SubBlock_Spec.md`（192 行）
>
> **权威源头**：ADR 0043（`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`，237 行，§1–§19 全文通读）+ 计划集 `2026-10-03-plan-set-lsq-v2-refinement.md`（Rev S3，按条 grep）。
> **交叉核对（只读接口表/字段名）**：`LSQv2_Block_Spec.md`（§2 参数表、§2.1 宽度表、§2.6 约束、§3.1/§3.2/§3.6/§3.7、§0 概念与不变量、§7 sweep）、`LSQv2_LSQParentCL_SubBlock_Spec.md`（§1.2 W 行表、§1.2a mesh、§3.4 发布表）、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`、`LSQv2_LoadUnit_SubBlock_Spec.md`、`LSQv2_LoadQueueReplay_SubBlock_Spec.md`、`LSQv2_LQSupport_SubBlock_Spec.md` §3、`LSQv2_VirtualLoadQueue_SubBlock_Spec.md`、`LSQv2_VirtualStoreQueue_SubBlock_Spec.md`、`LSQv2_StoreSetCL_SubBlock_Spec.md`、`LSQv2_TestbenchInjection_Spec.md`。
> **模板**：`docs/block_spec_cl/_TEMPLATE_CL_Block_Spec.md`（Variant B 子块 delta）。
> **基线**：`eabc1d9e62`（干净）。本评审不修改任何被评审文件。

---

## 1. 裁决覆盖矩阵

判定四态：**已落地 / 部分落地 / 未落地 / 与裁决矛盾**。只列 ADR 0043 与计划集中**责任归属到 RAW 或 RAR** 的条目；归他块的条目标 `不适用` 并给出归属。

| 裁决 ID | 四态判定 | 文件 + 章节 + 行号锚点 | 备注 |
|---|---|---|---|
| ADR §1（cflow 分解；统一 line+bitmap 键；一 cflow = 一线访问） | 已落地 | RAW §0:16（`a cflow is a line access`；一 payload slot/cflow）；RAR §0:16（同，并注明 64 B 行不跨 4 K 页） | 两份均以 cflow 为登记粒度，scalar = 1 cflow = 1 登记 |
| ADR §1（B-6 运算数交付 / replay 从 LRQ 存储地址重查） | 不适用（LoadUnit/LRQ 责任） | RAW §7 G-6 行:187；§5:138 | RAW 只声明 nuke **不**走 stored-VA 路径 |
| ADR §2 / §2a（PSQ 空闲表、VSQ 序 drain） | 不适用 | — | RAW/RAR 无机制点（`grep`-verified） |
| **ADR §3（算年龄：VSQ id + 预算年龄矩阵）** | **已落地** | RAW §0:23（谓词空间声明 `2·VSQSize`）、§2:76/77（`sq_snap` 行兼年龄操作数）、§3.3 P0:110（`is_after(entries[i].sq_snap, S.vsq_id)`）、§4:129、§5:135；RAR §0:19（g-P3 明确矩阵归 VSQ，本文件不持有） | RAW 用 VSQ-id 循环半程比较，未读预算矩阵（矩阵是 PSQ 转发的 youngest-match 用）；与 §5:135 自述一致，非缺陷 |
| **ADR §4（统一 line+bitmap 键；所有匹配点都要 intra-uop guard）** | **部分落地** | guard：RAW §0:17、§3.1 #1:93、§3.3 P1:111；键粒度：RAW §0:16、§3.3 P1:111、§5:140、§6:160 | guard 只落 P1（G-5 认可，见下）；**键粒度描述与共享权威 LQSupport §3.3:99 反向** → RAW-B1 |
| ADR §4（RAW 行粒度、一 payload slot/cflow，废 per-fragment） | 已落地 | RAW §0:16、§1.1:44、§5:140 | F-59/F-60 仅保留一行 supersession 说明（grep F-59=5、F-60=5，全为 supersession 语境）；F-61/F-62 = 0 |
| ADR §5（visibility frontier；reader-guard 九站点） | 已落地 | RAW §1.4:65（注册/释放键）、§0:32（P0–P3 四站点，读半边）、§6:150；RAR §0:30（明示 RAR 非九站点之一） | RAW 无 `promoted()` 残留（grep = 0，符合 §14 G-8） |
| ADR §6（NSQ） | 不适用 | — | — |
| **ADR §6a（VLQ per-uop；LRQ per-cflow；RAR 登记挂在 LRQ 条目）** | **已落地** | RAR §0:16、§1.1:41、§2:72、§3.1 #1:86；RAW §1.1:43（`lrq_idx` 载荷成员） | `rar_reg` 删除后由 RAR 自己的 `entries[i].lrq_idx` 承载（见 §17 g-L13 行） |
| ADR §7（单地址 + UnalignQueue 仅标量）→ 被 §15 R4 取代 | 已落地（按 R4 形态） | RAR §0:17、§7:174；RAW §7:194、§5:140 | 两份均无 `paddr2`/`cross`/UQ 残留（grep = 0）；cross-line = 两个普通 cflow |
| ADR §8（R1/R2/R3 + vstart 三例） | 不适用（VSQ/StoreUnit/LoadUnit） | RAW §3.2 #2:103 / RAR §3.3 #2:101（仅消费 squash 释放） | — |
| **ADR §9（cflow 下 StoreSet/MDP；per-PRESENTED payload 训练）** | **部分落地** | RAW §0:29、§3.4:118、§6:156、§8:215 | nuke 本体成立；`store_pc`/`store_rob_idx` 载体缺失且 §8 的"CLOSED"无支撑 → RAW-B2 |
| ADR §10（VSQ-id 前沿 / `sq_snap` 是 VSQ id） | 已落地 | RAW §0:24、§0:18、§1.1:43 | 与 Block §0 I17:79、Block §48 一致 |
| ADR §11（TLBI stale-on-entry） | 已落地（适用部分） | RAW §0:29、RAR §0:23（class-pending 仲裁归父块） | 缺口：两份都未说明 stale 重译对登记的影响 → RAW-m5 |
| ADR §11（credit-metered sizing；RAR/RAW 是吞吐旋钮，硬下限 ≥ 2） | 已落地 | RAW §0:26、§1.4:62；RAR §0:22、§3.5:116 | Block §2.6:233 的理由句仍写 "a line-crossing cflow pair"（陈旧）→ RAR-m4（上游） |
| ADR §11（per-cflow 载荷 slot；CBO 是真实 PSQ 条目） | 已落地 | RAW §5:140、§0:33（`whole_line=True`） | — |
| ADR §12 R1（`sq_snap` = 自身预留之前的 VSQ 分配前沿） | 已落地 | RAW §0:18、§1.1:43、§3.3 P0:110（"every store already allocated has `vsq_id < sq_snap`"） | — |
| ADR §12 R2（PSQ 持 `free_credits`） | 不适用 | — | — |
| ADR §12 R3（LRQ 条目在 generation 分配） | 已落地（消费侧） | RAW §1.1:43（`lrq_idx`）、RAR §2:72 | 生成边本身归 LRQ §1.1 |
| ADR §12 R4（retire 与 free 两事件） | 不适用 | — | — |
| **ADR §13 R5（登记/释放键 = visibility 条件，取代 addr-ready）** | **已落地** | RAW §0:19（专条 + subsumption 论证）、§1.4:64/65、§3.1 #1:92、§3.2 #1:102、§4:131、§6:147/148、§7:176 | addr-ready 形式是"被替换"而非"并存"（§0:19 明写 replaced, not supplemented）；§1.4 降为诊断读 |
| ADR §13 R5（row-6b park 取消） | 已落地 | RAW §3.1 #3:95、§6:155 | 与 LoadUnit:160（row 6b STRUCK）一致 |
| **ADR §14 G-1（第三个 fire site + `has_exception` vacuous-complete + `tlb_miss` 作废）** | **已落地** | RAW §0:21、§1.1:44、§3.3 #4:113、§6:153 | `tlb_miss` 字段与抑制器均已 struck |
| **ADR §14 G-1 AMENDMENT（年龄操作数改 `vsq_id`）** | **已落地（1 处残留矛盾句）** | RAW §0:22（消费侧 home，明写"wave-2 未落到本文件，本 pass 关闭"）、§2:76/77、§3.3 P0:110、§4:129、§5:135、§6:149、§7:197 | §1.1:44 残留 "the guard uses `vsq_id` and the age uses `rob_idx`" → RAW-M1 |
| ADR §14 G-2（beat 数据宽度） | 不适用 | — | — |
| ADR §14 G-3（第四前沿 `retire_ready`） | 已落地（非本文件机制） | RAW §7:186 | 该行声称"§1.4 cross-ref"，但 §1.4 无 `retire_ready` 行 → RAW-m1 |
| **ADR §14 G-4（RAR 拥有登记生命周期）** | **部分落地** | RAR §0:20、§3.3 #1:100、§6:158、§7:177/183 | 生命周期法本身完整；"born `None` at `generation_alloc`" 与 g-L13 删除冲突 → RAR-M1 |
| ADR §14 G-5（I16 站点集 = 匹配点 only） | 已落地 | RAW §0:17、§3.1 #1:93（"eligibility form is the same test" 已 STRUCK）、§3.3 P1:111、§7:197 | 与 Block §0 I16:78（两站点）、父块 W3:57 一致 |
| ADR §14 G-6（nuke = squash + refetch） | 已落地 | RAW §3.1 #3:95、§5:138、§6:159、§7:187/195 | "replays from its LRQ entry's stored VA" 已限定为 live-entry 重放 |
| ADR §14 G-7（`tlb_walk_done` 拆分） | 不适用（LRQ/父块） | RAW §7:188 | RAW 无 TLB-walk 载体（正确） |
| ADR §14 G-8（`promoted()` 折入 visibility） | 已落地（间接） | RAW §1.4:65 + Block §700 | RAW 内无 phantom `promoted()` |
| **ADR §14 F1-B（once per (cflow, epoch)）** | **部分落地** | RAW §0:32（仅引述）、§1.1:44（仅 deferred fire 带 epoch 语义） | §3.3 无 re-promotion 规则、payload 无 `epoch` 字段、"§3.3's re-fired on re-promotion" 是自引悬空 → RAW-M2 |
| ADR §15 R1/R2/R3/R5 | 不适用 | — | R2（零参与 load 空完成）由 MergeBuffer/VLQ 承担；RAR 侧推论：无 cflow ⇒ 无登记（自洽） |
| **ADR §15 R4（cross-line = 两 cflow；UQ 删除）** | **已落地** | RAW §7:194、§5:140、§1.1:44；RAR §0:17、§7:174、§6:152 | `[g-12]`/`[g-frag1]` tombstone 两份一致且都只声明自己那一半 |
| ADR §16 `g-PE`（`reader_guard` 是 PSQ 内部） | 已落地 | RAW §0:32、§6:150、§7:207；RAR §0:30、§7:186 | RAW 只取读半边、不加端口/字段/发布；RAR 明示非第九+1 站点 |
| ADR §16（g-1/g-P6、g-16/W4a、g-L11、g-L15、g-cc-split 等） | 不适用（已登记） | RAW §7:209、RAR §7:188 | 均有"非本文件"登记行 |
| **ADR §17 `g-L13`（删除 `rar_reg`）** | **已落地** | RAR §0:21（本文件是裁决 home）、§2:72、§3.3 #1:100、§6:157/158、§7:177/183；RAW §8:217（tombstone） | 全库仅剩删除说明/struck 行：LRQ §2:92（`~~rar_reg~~` DELETED）、LRQ:29、父块:274、VSQ:260、PSQ:310 均为 cross-ref |
| ADR §17（g-11/g-13/g-17/g-19b/g-V*/g-2..g-4/g-22） | 不适用 | RAW §7:209、RAR §7:188 | — |
| **ADR §18 `g-store-pc-carrier`** | **部分落地** | RAW §8:215 | 判为 CLOSED，但被点名的 StoreSetCL 无该载体、RAW §1.3/§3.4/§6 未随裁决改形 → RAW-B2（需架构师裁决） |
| ADR §18（g-9 / `accept_vec_uop`） | 不适用 | — | StoreSetCL / VectorLSQ |
| ADR §19（g-7 / g-10） | 不适用 | — | 父块 / VSQ / PSQ |
| 计划集 Rev S3 **X-4**（RAW 三条：item 4 `sq_snap` 边沿、item 17 P0 self-skip、item 20 陈旧释放） | 已落地 | §0:18 + §1.1:43；§0:17 + §3.3 P1:111；§0:19 + §3.2 #1:102 | A-4/A-17 被 ADR §4/§12 R1 取代，方向一致 |
| 计划集 **B-11**（RAR/RAW 尺寸约束） | 已落地（被取代） | RAW §0:26、RAR §0:22；Block §2.6:233 | ADR §11 credit-metered sizing 取代（ADR Consequences 明写 "B-11 closes"） |

**汇总**：核对 **40** 条（含 8 条计划集条目）。已落地 **33**，部分落地 **6**（§4 键粒度、§9、G-1 AMENDMENT、G-4、F1-B、§18 g-store-pc-carrier），未落地 **0**，与裁决矛盾 **0**（但部分落地里有 2 条会导出错误实现，见 RAW-B1 / RAW-B2），不适用 **8**。

### 1.1 ADR §4 专项：RAW 的**每一个** store→load 匹配点 × intra-uop guard

| # | 匹配点 | 行号 | 是否有 intra-uop guard | 判定 |
|---|---|---|---|---|
| M1 | §3.3 P1 `violation_match` + `mask_overlap`（CAM 行匹配 + 字节重叠） | 111 | **有**：`match[i]` 另需 `entries[i].vsq_ref ≠ S.vsq_id` | ✅ I16 唯一站点，符合 G-5 |
| M2 | §3.3 P0 `need_check` 年龄过滤 `is_after(entries[i].sq_snap, S.vsq_id)` | 110 | 不需要（年龄过滤，非匹配点）；AMO 自身 SQ 半由 `sq_snap` 边界在结构上排除（`vsq_id ≥ sq_snap`） | ✅ |
| M3 | §3.1 #1 登记资格（frontier 测试） | 92/93 | **无，且应当无**：登记时无 store 候选 `S`，`vsq_ref ≠ S.vsq_id` 无操作数（H12/G-5 已裁决） | ✅ 与 G-5、父块 W3:57、Block I16:78 一致 |
| M4 | §3.2 #1 释放（visibility 前沿） | 102 | 不适用（无匹配） | ✅ |
| M5 | §1.1 `register` 载荷的 `vsq_ref` | 43 | 是配对输入，只在 M1 使用（§2:78 "Used ONLY by the match-site guard"） | ✅ |
| M6 | PSQ 的 forward CAM（转发的 store→load 匹配） | 不在本文件 | 归 PSQ §3.3（Block I16 的另一站点） | ✅ 不在 RAW，正确 |
| — | 遗漏检查：是否存在未加 guard 的第二个 RAW 匹配点？ | — | 全文 `violation_match` 仅 §0:16/§3.3:111 两处；无第二处 CAM 匹配 | ✅ 无漏 |

### 1.2 高危项专项：`vsq_id` 换键（历史事故项）

结论：**RAW 侧已完整落地**（PSQ 侧发布 + RAW 具名消费都已改名，见 §2 全清单）；**RAR 侧 `vsq_id` 出现 0 次是正确的**（RAR 是 load↔load 结构，无 store 参与，其年龄空间是 VLQ `lq_idx`，§0:19 g-P3 已明确声明）。两份文件 **`sq_phys_idx` = 0、`seqnum` = 0**，无任何按物理槽号直接比较年龄的地方。残留见 RAW-M1（一处陈旧短句）与 §2 表的"半"标记。

---

## 2. `vsq_id` 出现点全清单

### 2.1 LoadQueueRAW（grep `vsq_id` = 38 处，按位置归组）

| 位置（§x / 行号） | 形态 | 是否完整落地 |
|---|---|---|
| §0:17（intra-uop guard 专条） | guard 配对输入 `None ≠ S.vsq_id`（`vsq_ref` 定义） | ✅ 是 |
| §0:18（§12 R1 专条） | `vsq_id ≥ sq_snap`（AMO 自身 SQ 半被排除） | ✅ 是 |
| §0:22（G-1 AMENDMENT 专条，7 处） | 年龄键裁决全文：`vsq_id_of` 无反向导出、`is_after(...)` unformable、采纳 (b) 改键 | ✅ 是（本文件被指名为消费侧 home） |
| §0:23（MC-11 谓词专条） | 声明所有比较在 VSQ-id 空间（`2N = 2·VSQSize`） | ✅ 是 |
| §0:24（§10 前沿专条） | `sq_snap` 是 VSQ id，非 PSQ 位置指针 | ✅ 是 |
| §1 宽度段:37 | "the age keys are `rob_idx`/`vsq_id`" | ⚠️ **半** — `rob_idx` 已不是 P0 年龄键（仅 oldest-select/anchor）→ RAW-m2 |
| §1.1 `register` 载荷:43 | `sq_snap`（VSQ id）+ `vsq_ref` | ✅ 是（字段名不同但键空间正确） |
| §1.1 `store_addr_writeback` 载荷:44 | 载荷字段 `vsq_id` | ✅ 是 |
| §1.1:44（同格） | "the guard uses `vsq_id` and the age uses `rob_idx`, so it was dead" | ❌ **否** — 与 G-1 AMENDMENT 直接矛盾 → RAW-M1 |
| §1.1:44（同格） | "`vsq_id` is the field that makes the two PSQ-side fires formable at all" | ✅ 是 |
| §2 字段行:76 | `rob_idx` 降级（"NOT the age operand"），P0 改键为 VSQ-id 对 | ✅ 是 |
| §2 字段行:77 | `sq_snap` 行：释放键 **兼** 年龄操作数 | ✅ 是 |
| §2 字段行:78 | `vsq_ref` 行：`None ≠ S.vsq_id` 恒真语义 | ✅ 是 |
| §3.1 #1:93 | 引用 P1 的 `match[i] ⟹ entries[i].vsq_ref ≠ S.vsq_id` | ✅ 是 |
| §3.3 P0:110 | `need_check` 的 `is_after(entries[i].sq_snap, S.vsq_id)`（核心年龄比较） | ✅ 是 |
| §3.3 P0:110（同格） | per-uop/D-1=B 说明 + `vsq_id < sq_snap` 空间检查 | ✅ 是 |
| §3.3 P1:111 | `match[i]` 另需 `entries[i].vsq_ref ≠ S.vsq_id` | ✅ 是 |
| §4 匹配延迟:129 | `is_before(S.vsq_id, entries[i].sq_snap)` | ✅ 是 |
| §5:135 | 区分"VSQ 的年龄矩阵"与"RAW 的 VSQ-id 循环比较" | ✅ 是 |
| §6 `test_detection_pipeline.py`:149 | 断言无 `rob_idx` 的 PSQ 侧载荷仍能检出 + `vsq_id ≥ sq_snap` 不是候选 | ✅ 是 |
| §6 `test_intra_uop_guard.py`:151 | guard 断言（`None ≠ S.vsq_id`） | ✅ 是 |
| §7 MC-13 索引行:197 | 列出改键落点（含 `test_oldest_wins.py`） | ⚠️ **半** — `test_oldest_wins.py`（§6:152）文本只有 `rob_idx`，无 `vsq_id` → RAW-m3 |
| §8:215 | `vsq_id` 作为 `store_pc` 裁决的承载键 | ⚠️ **半** — §1.3/§3.4/§6 未随 ADR §18 改形 → RAW-B2 |
| **应出现而未出现**：§1.3 `nuke_out` 载荷（56） | 缺 `vsq_id`（ADR §18 要求 PSQ 侧火点呈现 `vsq_id`） | ❌ 缺 → RAW-B2 |
| **应出现而未出现**：§3.3 P0/P3 与 `store_addr_writeback` 载荷 | 缺 `epoch`（F1-B 要求 once per (cflow, epoch)） | ❌ 缺 → RAW-M2 |
| **可选**：§1.4 调试观测行 | 无 `vsq_id` 观测行 | 不算缺失（非功能语义） |

### 2.2 LoadQueueRAR

`vsq_id` = **0** 处。判定：**正确，非缺口**。依据：RAR 只做 load↔load 一致性，其年龄键是 VLQ 的 `lq_idx`（§2:73、§3.4:110），释放键是 VLQ 的 `ld_wb_ptr`（§3.3:100），两条都不进入 store 侧键空间；§0:19（g-P3）明确声明"预算 VSQ-id 年龄矩阵是 VSQ 的，本文件只是交叉引用、不持有任何部分"。因此 RAR 侧不存在"PSQ 侧改名而具名消费者未跟随"的事故形态。

### 2.3 其它高危字段

| 字段 | RAW | RAR | 判定 |
|---|---|---|---|
| `seqnum` | 0 | 0 | ✅ 无任何功能语义残留（Block §3.1 冻结端口上的 `load_seq` 是 v1 冻结字段，两份文件均未引用它 → 见 RAR-m5 的接口闭合注记） |
| `sq_phys_idx` | 0 | 0 | ✅ 无任何按物理槽号比较年龄处 |
| `rar_reg` | 2（均在 §8:217 的 tombstone 句内，自述"grep rar_reg here = 0"） | 14（全为删除说明/struck 语境） | ✅ 无活引用；LRQ §2:92 已 struck；父块 W6a 已清除（仅 :274 cross-ref）。**但 RAW:217 的"`grep rar_reg` here = 0"字面为假**（该行自身含 2 处）→ RAW-m6 |
| 已作废旧模型（`paddr2`/`cross`/`vec_inactive`/`marker bundle`/`st_data_ready_vec`/`LRQ==VLQ`/whole-chunk splice/F-61/F-62） | 全部 0 | 全部 0 | ✅ 仅 F-59/F-60 保留 supersession 一行，符合"作废处只留一行" |

---

## 3. 跨文件 row / 章节引用清单（目标是否存在）

### 3.1 LoadQueueRAW

| 引用 | 目标 | 是否存在 |
|---|---|---|
| Block §0（谓词行 / I13/I14/I16/I16/I17/I18/I19） | Block:57（谓词）、:76（I14）、:78（I16 两站点）、:79（I17）、:80（I18）、:81（I19） | ✅ |
| Block §2 / §2.1 / §2.2 / §2.3 / §2.6 | :112（§2）、:126（`RawIdxW`）、:162（`RAWSize=56/12`）、:195（§2.3）、:233（硬下限 ≥2） | ✅（§2.6:233 的理由句陈旧 → RAR-m4） |
| Block §3.1（`violation_signal` 端口） | :277（确在 §3.1 冻结端口表内） | ✅ |
| Block §3.2（`kind` 由 E1 加入） | :296（§3.2 E1 — snoop/release） | ✅ |
| Block §3.6（发布/前沿） | :387（`visibility_frontier` 消费者段） | ✅ |
| Block §7 sweep (c) | :581（宽度 home sweep） | ✅ |
| LQSupport §1.1 / §3.2 / §3.3 / §3.4 | :22 / :91 / :95-103 / :105 | ✅ 存在，但 §3.3:99 的内容与本文件 §0:16 反向 → RAW-B1 |
| LSQParentCL §1.2a（mesh） | :32-46 | ✅ 存在；**但其两行把 RAW 的前沿读写成 "RAW §1.3"（:38、:42），RAW §1.3 是 Outputs，前沿读实际在 §1.4** → RAW-m4（误指，需在父块修） |
| LSQParentCL §3.4 / §3.5 | :151（`visibility_frontier` 行）、:161（§3.5 仲裁） | ✅（父块:38 又称 RAW 是"diagnostic"消费者，与 :151 的"注册/释放键"不一致 → 上游措辞） |
| LoadUnit §2（`s2_l`）/ §3.5（park） | :101（`rar_alloc_id, raw_alloc_id`）/ :168 | ✅ |
| PSQ §1.2 / §3.3 / §3.6 / §3.8 / §3.9 | :47 / :128 / :177 / :201 / :212 | ✅ 全部存在；PSQ `rob_idx` 仅 2 处且均为"不存在"的说明、`pc` = 0 → RAW §0:22 的 formability 论证成立 |
| RAR §1.2 | RAR:48（`resp[slot]`） | ✅ |
| StoreSetCL §1.1（`violation(store_pc, load_pc)`） | StoreSetCL:46 | ✅ 端口存在；**但 §8:215 所引的"per-`vsq_id` `storeList` 解析 `store_pc`"不存在**（StoreSetCL:67 `storeList = {valid, vsq_id, ssid, rob_idx, addr_ready}`，无 `pc`）→ RAW-B2 |
| StoreUnit §1.2 / VSQ §1.3（`vsq_id_of`）/ VSQ §3.4 | 均存在 | ✅ |
| 父块 W 行：W3/W4/W7/W9/W13/W17 | :57 / :58 / :62 / :64 / :68 / :72 | ✅ |
| 父块 W 行：W4a / W4b / W20 | :79 / :80 / :78 | ✅（W4b:80 的载荷只有 4 字段，与本文件 §1.1:44 的 5 字段元组不一致 → RAW-M3） |
| "row O of the closure reviews"（:21、:153） | `reviews/fixlog_2026-10-06-grill-S-store.md`、`reviews/response_2026-10-06-lsqv2-closure-reviews.md` 等确有 row O | ✅ |
| 评审 ID：H12 / H16 / H17 / MC-11 / MC-13 / LOD-5 / C1-18 / C1-9 / H10 / F-50 / LCK-12 | 均可在 `docs/reviews/` 检索到 | ✅ |
| **"§3.3's 're-fired on re-promotion'"（§0:32 自引）** | §3.3 中不存在该措辞（全文 `re-fired` 仅 §0:32 自身） | ❌ **悬空自引** → RAW-M2 |
| **"§7 G-3 行的 §1.4 cross-ref（`retire_ready`）"** | §1.4 只有 `raw_full/free_count/st_addr_ready_frontier/visibility_frontier` 四行，无 `retire_ready` | ❌ 目标章节内容不符 → RAW-m1 |
| 上游软性不一致（非本文件引用） | VSQ:59 把 **RAW** 列为 `age_matrix` 的消费者，而 RAW §5:135 自述用循环比较而非矩阵 | ⚠️ 上游措辞（VSQ 侧修） |

### 3.2 LoadQueueRAR

| 引用 | 目标 | 是否存在 |
|---|---|---|
| Block §0 / §2 / §2.1 / §2.2 / §2.6 | :28 / :112 / :125（`RarIdxW`）/ :161（`RARSize=96/24`）/ :233 | ✅（§2.6:233 理由句陈旧 → RAR-m4） |
| Block §3.2（E1） | :296 | ✅ |
| Block §3.7(iii)（real-snoop 未来） | :396-399，确为 "(iii) a real snoop producer replaces the TB release injector on the same E1 port" | ✅ |
| Block §5（memoryType 分类） | :425 | ✅ |
| Block §7 | :540 | ✅ |
| LQSupport §1.1 / §3.1 / §3.3 / §3.4 / §6 | :22 / :81 / :95 / :105 / :136 | ✅（§3.4:122 明确 "RAR 1, RAW 2"，与两份一致） |
| LSQParentCL §1.2a / §3.5 | :43（`ld_wb_ptr` 行：RAR §3.1 + LRQ `C_RAR`）/ :161 | ✅ |
| LoadUnit §0（`is_frag1` 唯一 setter）/ §3.6 #7（一行一登记） | LoadUnit:184 确为 "7. **RAR: the pair registers ONE RAR entry, not two (C1-5 — RAR's law).**" | ✅ |
| LRQ §1.1 / §2 / §3 | :34 / :83 / :102 | ✅ |
| VLQ §1.1 / §3.3（`ld_wb_ptr`） | :29 / :88；VLQ:43 明确 `ld_wb_ptr` 的消费者含 RAR | ✅ |
| VSQ §3.4 / PSQ §3.6 | VSQ:156 / PSQ:177 | ✅ |
| TestbenchInjection §1 | :27 "## 1. RAR Release Injector (V2)" | ✅ |
| "spec-set §4 rule 3"（§6:146） | `plans/2026-10-02-plan-set-lsq-v2-spec-set.md` §4 "Hard sequencing rules" 第 3 条："**#2 §1 before #6's tests are considered valid**（RAR without an injector is unvalidated）" | ✅（但应写出文件名，当前不可定位 → RAR-m6） |
| 父块 W 行 W3 / W8 / W9 / W13 | :57 / :63 / :64 / :68 | ✅ |
| **"(`StoreSetCL:17`, parent §1.2a: 'a per-uop key is mandatory under D-1=B')"（§3.4:110）** | StoreSetCL:17 现为 "Key migration (V-keys…)"；父块 §1.2a 无该句；该句仅作为引文出现在 `reviews/review_2026-10-06-lsqv2-post-textpass-full-set-audit.md:319` | ❌ **悬空引文** → RAR-m2 |

---

## 4. 结构性核查结论（无缺陷项亦记录）

- **RAW / RAR 边界互斥且完备**：RAW 只吃"store cflow 地址落地 → 已登记的更年轻 load cflow"，键在 store 侧载荷；RAR 只吃"load 登记 → 更老 load 查询"，键在 load 侧 CAM。两者登记对象集互斥（store→load 与 load→load 是不同违规类），**不存在重叠登记**；同拍两者都命中时由父块 W9 类挂起仲裁（RAW 赢、RAR 粘住重断言），不存在重复唤醒。漏登记：RAW 的漏登记由"登记即 C_RAW Nack 回放"兜底，RAR 由 C_RAR 兜底；两者 wake 条件与 LRQ §3.2:135/136 逐字一致。
- **释放路径闭合**：RAW 三条（visibility 前沿越过 / squash / revoke）+ RAR 三条（`deq_not_block` / squash / revoke）。两条 frontier 都是单调的（visibility 随 store 变可见或 drain 推进；`ld_wb_ptr` 随 load 完成推进），故无永久泄漏。**一个值得记录的正确性细节**：RAR 在 `ld_wb_ptr == lq_idx`（登记者自己是未完成的最老者）时释放是对的（不存在更老查询可命中它），但文件未说明 → RAR-m3。
- **双释放**：两份都未显式声明"同拍命中多个释放源时按并集/幂等释放一次"。RAR §6 `test_free_and_revoke.py` 有 "no double-free" 断言，RAW §6 `test_squash_and_revoke.py` 没有 → RAW-m7。
- **squash 语义**：两份都只有统一的 W13 order-4 `rob_idx` 冲刷，未区分 mispred 与异常/中断/trap。核查结论：**本组不需要区分**——两份结构的条目都是"尚未完成的推测读数"或其登记，两类 squash 都表现为同一 rob_idx 边界内的冲刷；异常路径上 LoadUnit 在 s3 走 revoke（RAW §3.2 #3 / RAR §3.3 #3），与冲刷互补而不冲突。**不提架构师裁决项**。
- **与 Block §3 的一致性**：Block §3.1 `violation_signal` 的冻结签名是 `(tid, load_seq, load_pc, load_rob_idx, load_sre_id, kind)`；两份只声明自己产出的 `rob_idx+sre_id+pc+kind`，**没有一处为 `load_seq` 指定生产者** → RAR-m5（接口闭合缺口，Block 侧可能是 v1 冻结穿透字段）。
- **§2 状态字段双向检查**：RAW——声明且使用：`allocated/rob_idx/sq_snap/vsq_ref/sre_id/pc/datavalid/CAM key+mask/free_list/nuke_pipe.p0[]/p0_occupied/p0_age/p1/p2/state_raw_resp`；声明仅作调试：`lq_idx`（§2:77 自标 "VLQ position (debug)"）；**使用但未声明**：`flushed[i]`、`revoking_this_cycle[i]`（§3.3 P0:110 的两个派生掩码，§2 无行）→ RAW-m8。RAR——声明且使用：`allocated/lq_idx/released/CAM key/free_list/last_release/resp_buf`；声明但仅作溯源/测试断言：`lrq_idx`（§2:72 已明示 "nothing here dereferences it"，可接受）；`rob_idx` 声明为 squash 键 + anchor（§2:71）✔。
- **同拍优先级 / 写权限**：RAW §4 七步序（131）、RAR §4 五步序（128）都显式给出；写权限归属：RAW §2:86（写一次/占用期，释放不写键）、RAR §2:80（`released` 恰两个 setter、无清除者）✔。
- **HW 友好性**：无无界循环（P1 是单遍 oldest-wins 扫描；RAR 释放标记是单遍 CAM 扫描，1/cycle）；轮询仅用于已裁决的可见性前沿（RAW §1.4 / RAR §1.3），未超范围扩展；P0 是 `P0Slots = MaxFlowNum + storeAddrPorts` 的有界 staging 数组（§2:83），非无界。

---

## 5. 发现清单

### 5.1 LoadQueueRAW

#### [B] RAW-B1 — §0:16 的 `whole_line` 极性与其权威库 LQSupport §3.3 kind-1 **反向**

```text
- **ADR 0043 §4 (cflow granularity):** … `violation_match` kind 1 compares the line sub-term
  `entry_key[23:2] == query[23:2]` (= `paddr[27:6]`) and drops the 2-bit sub-line field `[1:0]`
  unless `whole_line` is set (LQSupport §3.3), so the two readings are one mechanism: the stored
  word key carries the sub-line bits the line compare ignores.
```
（RAW §0 第 16 行，另见 §3.3 P1:111、§5:140、§6 `test_cbo_line_match.py`:160）

**为什么错**：LQSupport §3.3:99（两份文件共同引用的匹配权威）写的是"`entry_key[23:2] == query[23:2]`（行号）**and**（`whole_line` **or** `entry_key[1:0] == query[1:0]`）"——即 `whole_line=True` 时**丢弃**子行位，普通 store 时**保留**比较。RAW 的 "drops … unless `whole_line` is set" 语义恰好相反（`whole_line=False` 丢弃、`whole_line=True` 比较）。照本句实现：(a) CBO/`whole_line` 的 store cflow 会比较 `paddr[5:4]`，落在同一行不同 16 B 子块的 load 登记**不再匹配 → 漏 nuke**（正确性洞），且直接违背本文件 §6:160 的断言"`whole_line=True` … matches any offset within the line"；(b) 普通 store 被当成纯行粒度，与权威库不一致。

**建议纠正方向**：把 kind-1 的定义逐字从 LQSupport §3.3 抄进 §0/§3.3 P1/§6，并删掉"ordinary store cflows 也按行粒度匹配"的表述（若规格集确实要求普通 store 也行粒度，则必须由 LQSupport §3.3 的 owner 出裁决修改共享库，RAW 不得单方面偏离权威）。

#### [B] RAW-B2 — §8 判 `[g-store-pc-carrier]` 为 CLOSED，但被点名的载体在 StoreSetCL 并不存在，且本文件载荷/测试未随裁决改形

```text
- **`[g-store-pc-carrier]` — CLOSED: RULED by ADR §18. The PSQ-side fires present `vsq_id` (which
  they hold); the StoreSetCL resolves `store_pc` from its own per-`vsq_id` `storeList` (populated by
  `alloc_store(tid, pc, vsq_id, rob_idx, …)`, StoreSetCL §1.1:45) — the same re-key-on-`vsq_id`
  pattern as G-1's amendment, applied to the training operand.** No new PSQ state, no payload growth.
```
（RAW §8:215；对照 StoreSetCL:67、:46）

**为什么错**：ADR §18 的裁决把解析责任放在 StoreSetCL 的 `storeList`，但 `state_storeList[VSQSize]` 的字段是 `{valid, vsq_id, ssid, rob_idx, addr_ready}`——**没有 `pc`**，`alloc_store` 收到的 `pc` 也没有被写入 `storeList`（StoreSetCL §3.1 #4:86 只写 LFST + `storeList{vsq_id, addr_ready}`）。因此"StoreSetCL 从自己的 `storeList` 解析 `store_pc`"在规格集里**不存在**。同时本文件 §1.3:56 的 `nuke_out` 仍声明 `store_pc`/`store_rob_idx`、§3.4:118 仍调用 `violation(store_pc, load_pc)`、§6:156 仍断言该调用，而这两个字段恰恰是 §8 自己承认"PSQ 侧火点无法填充"的字段（PSQ `pc`=0、`rob_idx` 仅存在于"不存在"的说明里——已核验成立）。结果是：实现者或者造不出训练调用（预测器质量损失），或者自行发明一个 pc 载体（越权）。

**建议纠正方向**：二选一并写清——(a) 让 ADR §18 的机制真正落地：StoreSetCL `storeList` 增 `pc`（或提供 `store_pc_of(vsq_id)` 导出 / `vsq_id` 键的训练形态），同时 RAW §1.3/§3.4/§6 把 `store_pc`/`store_rob_idx` 换成 `vsq_id`；(b) 在 StoreSetCL 落地前，§8 保持 OPEN（预测器质量缺口，非正确性缺口，可以在 open item 里写明影响面）。**路线 (a)/(b) 归属哪一个块落，需要架构师裁决（见 §6）**。

#### [M] RAW-M1 — §1.1:44 残留"年龄用 `rob_idx`"，与 G-1 AMENDMENT 的改键直接矛盾

```text
**The former `sq_alloc` payload field is DELETED (F-50/LCK-12): defined nowhere, consumed
nowhere** — the guard uses `vsq_id` and the age uses `rob_idx`, so it was dead.
```
（RAW §1.1 `store_addr_writeback` 行，第 44 行；对照 §0:22、§2:76、§3.3 P0:110）

**为什么错**：G-1 AMENDMENT（MC-13）已把 P0 的年龄操作数改成 `is_after(entries[i].sq_snap, S.vsq_id)`（§0:22 是本文件自认的消费侧 home）。只读 §1.1 的实现者会写出 `rob_idx` 键的 P0 过滤，而两个 PSQ 侧火点根本无法形成该比较（PSQ 无 `rob_idx`、VSQ 无反向导出）——即 §0:22 描述的那个" unsatisfiable ⇒ 漏检"故障会原样复现。

**建议纠正方向**：把该短句改为"guard 用 `vsq_ref`/`vsq_id`、年龄用 `vsq_id`（`rob_idx` 保留为 oldest-select 与 anchor 用）"，与 §2:76/77 对齐。

#### [M] RAW-M2 — F1-B（once per (cflow, epoch)）在 §3.3 无落点，且 §0:32 的"§3.3's re-fired on re-promotion"是自引悬空

```text
… so a PSQ↔ORB swap that moved the target entry mid-flight would let a re-promotion fire a second
check over the first (`ADR §14 F1-B`'s once-per-(cflow, epoch) discipline, §3.3's "re-fired on
re-promotion").
```
（RAW §0:32；全文 `re-fired` 仅此一处，`epoch` 只出现在 §0:21/§1.1:44/§6:153 的 deferred-fire 语境）

**为什么错**：ADR §14 F1-B 明确要求"Align StoreUnit §3.2 #1b, PSQ §3.6/§3.9, **RAW §3.3**"：STA→evict→re-promote 会把同一 cflow 槽两次呈现给 RAW，规则是**重新开火**且纪律是 once per (cflow, epoch)。本文件 §3.3 既无 re-promotion 规则，载荷元组也无 `epoch` 字段，故"(cflow, epoch)"的去重在 RAW 侧无载体；同时它引的"§3.3's re-fired on re-promotion"这句在本文件里不存在（悬空自引，正是历史上出过事故那一类）。

**建议纠正方向**：在 §3.3 增一句 re-promotion 重新开火的规则 + 说明去重纪律的归属（PSQ §3.6/§3.9 负责 epoch 推进与旧 epoch 事实清除，RAW 只按"当前呈现即检查"消费），必要时给 `store_addr_writeback` 载荷加 `epoch` 以便测试可断言；并把 §0:32 的引文改指真实存在的句子或删掉引文。

#### [M] RAW-M3 — §1.1 的 `store_addr_writeback` 载荷与父块 W4b 行的字段集不一致

```text
`(tid, stores: [(rob_idx, vsq_id, paddr(line), byte_present, whole_line)] ≤ MaxFlowNum + storeAddrPorts …)`
```
（RAW §1.1:44；对照 LSQParentCL W4b:80 `store_addr_writeback(vsq_id, paddr(line), byte_present, whole_line)`）

**为什么错**：父块为第三个火点（deferred fire）声明的 W4b 行只有 4 个字段（无 `rob_idx`、无 `tid`），而 RAW 把三处火点统一成含 `rob_idx` 的 5 字段元组。这不是语义冲突而是**接口宽度不闭合**：按 W4b 接线的实现填不出 `rob_idx`（也正是 §8 承认的事实），按 RAW 接线的实现会要求 PSQ 提供它没有的字段。

**建议纠正方向**：统一为"PSQ 侧火点呈现 `(vsq_id, paddr(line), byte_present, whole_line[, epoch])`；`rob_idx` 仅在 STA-s1（W4）这一路可选携带"，并在 RAW §1.1 与父块 W4b 双向注明。

#### [m] RAW-m1 — §7:186 的 G-3 行声称"§1.4 cross-ref"，但 §1.4 没有 `retire_ready` 行

（RAW §7 G-rulings 表；§1.4:58-65 只有 `raw_full`/`free_count`/`st_addr_ready_frontier`/`visibility_frontier`）

**为什么是瑕疵**：G-3 的 `retire_ready` 前沿归父块/VSQ（本文件只做交叉引用），但引的落点在本文件不存在，读者按图索骥会扑空。**建议**：改为"§0（非本文件机制，publisher = 父块 §3.4:152 / VSQ §3.2 #1b）"。

#### [m] RAW-m2 — §1:37 仍把 `rob_idx` 列为"年龄键"

原文：`the age keys are \`rob_idx\`/\`vsq_id\` per core width/geometry with cyclic half-range comparison`。G-1 AMENDMENT 后 `rob_idx` 只剩 oldest-select 与 anchor 角色。**建议**：改为 "the age operand is `vsq_id` (VSQ-id space); `rob_idx` remains for the oldest-select tie-break and the anchor"。

#### [m] RAW-m3 — §7:197 把 `test_oldest_wins.py` 列为 `vsq_id` 落点，但该测试文本里没有 `vsq_id`

（§7 MC-13 行的 "§6（`test_detection_pipeline.py`, `test_oldest_wins.py`）"；§6:152 的 `test_oldest_wins.py` 只提到 `rob_idx`）

**为什么是瑕疵**：`vsq_id` 出现点清单被高估一格，改键的测试覆盖实际只有一处。**建议**：在该测试里补一条 `vsq_id` 侧的断言（例如两个 store 分别位于 `sq_snap` 前后的年龄筛选），或从索引行里撤销这一格。

#### [m] RAW-m4 — 前沿组合读的传输路径未在本文件命名，且父块 mesh 表把读者误指为 "RAW §1.3"

（RAW §1.4:58-65 未提父块 §1.2a mesh；LSQParentCL:38、:42 写 "RAW §1.3 (diagnostic)"）

**为什么是瑕疵**：RAW §1.3 是 Outputs（`nuke_out`），前沿读在 §1.4；两处互指不一致，读者无法确认 `visibility_frontier` 走哪条通路。**建议**：RAW §1.4 每行补"（经父块 §1.2a mesh，publisher = 父块 §3.4）"，父块两行改为 "RAW §1.4"。

#### [m] RAW-m5 — TLBI stale 重译对 RAW/RAR 登记的影响未声明

（RAW §0:29 只讲 class-pending 仲裁；全文无 stale 与登记的关系）

**为什么是瑕疵**：ADR §11 规定 stale 标记落在 LRQ（load cflow）/PSQ+ORB（store cflow）条目上并触发逐条重译。一个已登记的 load cflow 若因 TLBI 重译（新 PA），其旧 RAW 登记（旧 PA 键）应在重放时 revoke + 重新登记；本文件只说"replay with another cause"会 revoke，未点名 `C_TM`。**建议**：在 §3.2 #3 补一句"C_TM（stale 重译）走同一条 revoke + 重登记路径"，或明确声明旧键条目只会被前沿/冲刷自然释放且无害。

#### [m] RAW-m6 — §8:217 自述"`grep rar_reg` here = 0"字面为假

该 tombstone 行自身含两处 `rar_reg`（一处是字段名、一处是 grep 命令里的字符串）。**建议**：改为 "`grep rar_reg` here = 0 outside this tombstone line"。

#### [m] RAW-m7 — 未声明"同拍多释放源按并集/幂等"，测试也无 no-double-free 断言

（§3.2:100 "An entry frees when any holds"；§6 `test_squash_and_revoke.py`:157 无 double-free 断言，而 RAR §6 `test_free_and_revoke.py`:159 有）

**建议**：在 §3.2 加一句"同拍命中多个源时按并集释放一次（FreeList `free(mask)` 幂等）"，并在该测试补一条 squash + revoke 同拍的断言。

#### [m] RAW-m8 — §3.3 P0 使用的 `flushed[i]` / `revoking_this_cycle[i]` 在 §2 未声明

（§3.3 P0:110；§2:73-84 无对应行）

**建议**：在 §2 增一行派生掩码（来源：`pending_squash_cancel` 与本拍 revoke 集合；生命周期：仅本 `@update_once` 内有效），保持"声明/使用"双向闭合。

#### [m] RAW-m9 — oldest-select 在 D-1=B 下的 tie-break 未规定（兄弟 uop 共享 `rob_idx`）

（§3.3 #2:111 "select the oldest load (smallest `rob_idx` in cyclic half-range order)"）

**为什么是瑕疵**：同一向量 load 指令的两个兄弟 uop 共享 `rob_idx`，`is_after` 在相等时恒假，扫描顺序决定胜者；虽然两者共享 rob_idx 使 squash 集合相同（不影响正确性），但 det=1 的确定性没有写在纸面上。**建议**：把已有的 `lq_idx`（§1.1 载荷携带、§2 标为 debug）提升为 tie-break（或并列键），写明"rob_idx 相等时以 `lq_idx` 定序"。

#### [m] RAW-m10 — §0/§1/§7 混入变更史时间线（模板要求不留变更史，作废处只留一行 supersession note）

典型：§0:22 "the wave-2 pass did NOT land it here (it landed in the PSQ only) — this pass closes it"；§1:37 "The former '…not yet in Block §2's width table' note is STALE and is struck"；§7:197 "a genuine carried defect, closed by this pass"。**建议**：压缩为"裁决 → 落点"的事实陈述，把 pass 史移到评审文档（本报告即其去处）。

### 5.2 LoadQueueRAR

#### [M] RAR-M1 — §0:20 的 G-4 表述"born `None` at the LRQ's `generation_alloc`"在 `rar_reg` 删除后无法成形，且与同节另一句自相矛盾

```text
- **ADR 0043 §14 G-4 (RAR owns the registration LIFETIME — normative):** a RAR registration is
  **born `None` at the LRQ's `generation_alloc` (the birth edge)**, **written at the LoadUnit s2
  `alloc_and_query` response** (the `alloc_id` returned at s3 becomes the live back-reference),
  and **freed only by RAR's own law** (§3.3 …) — **never by the LRQ entry's free**.
```
（RAR §0:20；同节 §0:21 又写 "the registration is still born at the s2 response and freed only by RAR's own law"）

**为什么错**：`g-L13`（ADR §17）已把 LRQ 侧的 `rar_reg` 删除（LRQ §2:92 struck、RAR §2:72 是唯一承载者），因此 generation 边上**没有任何字段**可以"born `None`"。同一 §0 里同时存在"born at generation_alloc"与"born at the s2 response"两个出生点陈述，是 G-4 与 g-L13 交汇处未被清理的残留。按前一读实现会去找一个已删除的字段；按后一读才与 §2:72（`lrq_idx` 由 `alloc_and_query` 写入）一致。

**建议纠正方向**：把 G-4 的出生点改写为"g-L13 之后 generation 边不承载任何 RAR 状态；登记实体在 s2 `alloc_and_query` 响应处诞生（同拍写入 `lrq_idx`）"，并把 "born `None` at `generation_alloc`" 用一行 supersession note 标记为由删除裁决取代。

#### [M] RAR-M2 — §3.4:110 引用的 "a per-uop key is mandatory under D-1=B" 在两处被指位置都找不到

```text
The set states the consequence as law elsewhere (`StoreSetCL:17`, parent §1.2a: "a per-uop key is
mandatory under D-1=B").
```
（RAR §3.4:110；StoreSetCL:17 现为 "Key migration (V-keys, Block §2)…"，父块 §1.2a 无该句；该句仅作为引文出现在 `reviews/review_2026-10-06-lsqv2-post-textpass-full-set-audit.md:319`）

**为什么错**：引文的目标位置在后续编辑中变了，只留下评审文档里的转引；读者按 `StoreSetCL:17` 查不到支撑句，会误判 H18 的改键缺乏规格集背书（实际上 H18 的论证在本文件 §3.4 内已自足）。

**建议纠正方向**：删除对外部句的引用（本段自带论证已足够），或改引现行 StoreSetCL 里真正的 per-uop 表述（如 `mark_store_addr_ready(vsq_id, …)` 的 per-uop 说明，StoreSetCL:19/47）。

#### [M] RAR-M3 — §3.3 #1 的 `deq_not_block` 在"登记者自己是最老未完成者"时释放，虽正确但未说明

```text
1. **`deq_not_block`:** `¬is_before(ld_wb_ptr, entries[i].lq_idx)` — VLQ's dequeue frontier passed
   the registrant's VLQ position: every older load has completed and dequeued; no future query can
   name this entry.
```
（RAR §3.3 #1:100；配合 §3.4 的 `is_after(entries[i].lq_idx, Q.lq_idx)` 更年轻过滤）

**为什么是问题**：当 `ld_wb_ptr == lq_idx` 时 `is_before` 为假 ⇒ 释放。该行为**是安全的**（不存在比它更老的查询，RAR 只匹配更年轻的登记），但文件把理由写成"every older load has completed and dequeued"，在该边界上并不严格成立，读者可能误判为 off-by-one 而"修正"它（反而造成登记滞留）。

**建议纠正方向**：补一句边界说明——"等号情形即登记者自身为最老未完成者，此时不存在可命中它的更老查询，故释放成立"。

#### [m] RAR-m1 — §0:19（g-P3 专条）仍写"RAR 的唯一年龄键是 `rob_idx`"，与 §3.4/H18 直接冲突

原文：`RAR's only age key is the registered entry's \`rob_idx\` (cyclic half-range compare, §3.4) plus the VLQ's \`ld_wb_ptr\` filter (§3.3).` 而 §3.4:110 的首句即 "**The age key is `lq_idx`, NOT `rob_idx` (H18 — the fix)**"。

**为什么是瑕疵**：§0 被声明为"继承的冻结裁决、不再争辩"，若被当作权威读，会正好复现 H18 修掉的那个"兄弟 uop 共享 rob_idx ⇒ 同指令内的更年轻读旧值永远检不出"的漏检。**建议**：把该句改为"RAR 的唯一年龄键是 `lq_idx`（VLQ 空间，H18），`rob_idx` 仅作 squash 键与 anchor 载荷"。

#### [m] RAR-m2 — squash 键为何用共享的 `rob_idx` 而年龄键必须用 `lq_idx`，两处未给出分工理由

（§2:71 `rob_idx` "Squash key and the payload's anchor field — NOT the violation age key"；§3.3 #2:101）

**为什么是瑕疵**：两个键对同一个"D-1=B 下兄弟 uop 共享 rob_idx"事实取了相反处置，文件只在年龄侧给了论证。**建议**：在 §2:71 补半句——"squash 是指令粒度的（共享 rob_idx 的兄弟 uop 一同冲刷/一同重取），故此处共享正是所需"。

#### [m] RAR-m3 — §3.5 的 `2 × LoadPorts` 余量：重新定标后 `2×` 常数本身没有解释

（§3.5:116 "The `2 ×` factor is the retained XS constant, but its rationale is now 'one call's whole multi-cflow payload plus headroom'"）

**为什么是瑕疵**：若新理由是"一通调用的多 cflow 载荷 + 余量"，对应的量应是 `LoadPorts`（或 `LoadPorts + 1`）而非 `2 × LoadPorts`；保留 XS 常数可以，但要说明为什么。另：RAR 的登记是按 s2 的 pass 逐个 cflow 进行的（与 RAW 的"合并多槽一通调用"不同），"one call's whole multi-cflow payload"这一措辞与 §1.1 的 `≤ LoadPorts` 单通调用如何对应也需一句话。**建议**：写明"一拍最多 `LoadPorts` 个 cflow 同时到达 s2；`2×` 是保留的 XS 余量常数（也覆盖释放/回收流水线的 FL-2 一拍延迟）"。

#### [m] RAR-m4 — 引用的 Block §2.6 硬下限理由仍是"a line-crossing cflow pair"（已被 C1-5/R4 作废的读法）

（RAR §0:22、§3.5:116 → Block §2.6:233 `RARSize ≥ 2 and RAWSize ≥ 2 — the only hard rule (a line-crossing cflow pair)`）

**为什么是瑕疵**：RAR 本文件明确声明"这不是一条'跨行 load 两次登记'的规则"（C1-5，§0:18/§3.5），而它所引用的下限却仍用那个作废理由作注解。**建议**：本文件只需引用下限数值（≥2）并注明"理由见 §3.5（一拍多 cflow 场景），Block §2.6 的括号注释待上游同步"。

#### [m] RAR-m5 — 与 Block §3.1 `violation_signal` 的字段闭合缺 `load_seq`（两份共同）

（RAR §1.4:60 只声明 `rob_idx`+`sre_id`+目标 PC；RAW §1.3:56 同理；Block:277 冻结签名为 `(tid, load_seq, load_pc, load_rob_idx, load_sre_id, kind)`）

**为什么是瑕疵**：冻结端口有 6 个字段，两份子块的输出只覆盖 4 个（`load_seq` 无生产者）。若 `load_seq` 是 v1 冻结穿透、由父块用其他来源填，需要在父块/Block 注明；若已作废，应在 Block §3.1 标 vestigial。**建议**：在 RAW §1.3 / RAR §1.4 各加一句"父块按 Block §3.1 的冻结签名组装；本块不提供 `load_seq`（v1 冻结字段，穿透/作废由 Block §3.1 注明）"。

#### [m] RAR-m6 — §6:146 的 "spec-set §4 rule 3" 未给出文件名，无法定位

该规则确实存在（`plans/2026-10-02-plan-set-lsq-v2-spec-set.md` §4 硬排序规则第 3 条），但规格集里没有叫 "spec-set" 的现行文件。**建议**：写全路径与条目原文，或改引 TestbenchInjection §1（同一事实的现行 home）。

#### [m] RAR-m7 — §7 混入变更史时间线

典型：§7:174 "R4 ALIGNMENT … re-verified by this pass"、§7:177 "**Invalidated by this pass:** the §0/§3.3/§6 clauses that described `rar_reg` as a live LRQ-side back-reference — they are struck in place"、§7:183 的 "the pre-ruling text read …"。**建议**：改为一行 supersession note（"旧表述：…；现表述：…（ADR §17 g-L13）"），pass 史移出。

---

## 6. 需要架构师裁决的事项

1. **`[g-store-pc-carrier]` 的落地归属**（RAW-B2）：ADR §18 判 CLOSED，但裁决点名的机制（StoreSetCL 用 per-`vsq_id` `storeList` 解析 `store_pc`）在 StoreSetCL 规格里不存在（`storeList` 无 `pc` 字段）。二选一：(a) StoreSetCL 增 `pc`/`store_pc_of(vsq_id)` 或改用 `vsq_id` 键的训练形态，RAW 同步把 `nuke_out` 的 `store_pc`/`store_rob_idx` 换成 `vsq_id`；(b) 保持 OPEN 直到 StoreSetCL 落地。影响面限于 MDP 训练质量（nuke 本体不受影响），但"CLOSED"的判定不能悬空。
2. **RAW 的 CAM 比较粒度**（RAW-B1）：ADR §4 的"行粒度"与共享库 LQSupport §3.3 kind-1（普通 store 比到 `paddr[5:4]`、仅 `whole_line` 丢弃子行位）语义不同。需要裁定 RAW 是"逐字跟随 LQSupport"（推荐，改动只在 RAW）还是"规格集要求纯行粒度、由 LQSupport owner 修共享库"。此裁定决定 CBO 场景是否漏 nuke。
3. **F1-B 在 RAW 侧的载体**（RAW-M2）：ADR §14 F1-B 点名 RAW §3.3 要对齐 once-per-(cflow, epoch)，但 RAW 的 `store_addr_writeback` 载荷没有 `epoch`。需要裁定去重纪律的 owner 是 PSQ（RAW 只"当前呈现即检查"）还是 RAW 载荷需增 `epoch`。
4. **Block §3.1 `violation_signal.load_seq` 的处置**（RAR-m5，两份共同）：冻结签名字段无生产者；需裁定是穿透字段（父块另有来源）还是应标 vestigial 删除。属 Block 侧裁定，但两份子块的接口闭合依赖它。

> 其余发现（M/m）均可在不新增机制的前提下就地修正，不需要裁决。

---

## 7. 一段话就绪度结论

两份规格对 ADR 0043 的**保真度处于"高、可实施，但有 2 个必须修的正确性/可实现性缺口"**的水平：40 条适用裁决中 33 条完整落地、6 条部分落地、0 条未落地或反向；`vsq_id` 换键这一历史事故项在 RAW 侧已由本轮补齐（PSQ 发布 + RAW 具名消费两侧都在 VSQ-id 空间，全文件 `sq_phys_idx`=0、`seqnum`=0，仅 §1.1:44 一句"年龄用 `rob_idx`"的陈旧短句与 §7 索引的一格高估需要清理），RAR 侧 `vsq_id`=0 是正确的（RAR 无 store 参与，其年龄空间是 VLQ `lq_idx`，且 §0 g-P3 已明确声明矩阵归 VSQ）；`rar_reg` 全库仅剩删除说明与 struck 行（LRQ/父块/VSQ/PSQ 均已清除），`g-L13` 的删除臂落地完整；已作废旧模型（`paddr2`/`cross`/`vec_inactive`/marker bundle/`st_data_ready_vec`/`LRQ==VLQ`/F-61/F-62/UQ）在两份里均为 0 残留。结构上，RAW/RAR 边界互斥完备、释放三条闭合且无泄漏、squash 语义在本组不需要区分 mispred 与 trap、同拍优先级与写权限归属都已写明。但**不建议在未处理 RAW-B1（`whole_line` 极性与 LQSupport §3.3 反向，CBO 场景会漏 nuke）、RAW-B2（`[g-store-pc-carrier]` 判 CLOSED 但载体不存在）、RAW-M1（§1.1 残留 `rob_idx` 年龄句）、RAW-M2（F1-B 无落点 + 自引悬空）、RAR-M1（G-4 出生点与 `g-L13` 冲突）、RAR-M2（悬空引文）之前进入 Phase 2 实施**；这 6 项（含 4 项需架构师裁决/跨块协同）修完后，两份文件即可作为实现依据。
