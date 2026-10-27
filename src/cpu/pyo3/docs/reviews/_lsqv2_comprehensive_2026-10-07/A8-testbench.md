# A8 — `LSQv2_TestbenchInjection_Spec.md` 评审（Phase 1 分析）

> **评审对象：** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_TestbenchInjection_Spec.md`（115 行）
> **权威源头：** ADR 0043（`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`，§1–§19）+
> 计划 `docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md`（Rev S3）
> **模板：** `block_spec_cl/_TEMPLATE_CL_Block_Spec.md`
> **交叉抽查：** 14 份 `LSQv2_*.md` 的 §6 TDD 义务清单 + Block §3.1/§3.5(a)/§3.6 接口表
> **本文件只出结论，不改任何被评审规格。**

---

## 0. 一句话结论

保真度**基本达标**（ADR §7/§7a/§12/§13-R5/§14/§15 的本文适用裁决均已落地，旧模型残留 grep 干净），但**支撑性不达标**：
本文是 14 份子块 §6 的**唯一外部生产者规格**，却只提供了 4 类设施（RAR release、PMA 表、向量 uop stub、dcache/DTLB 观测），
**缺 5 类注入面**（标量 store/load、FENCE/CBO/aq-rl 占位符、`tlbi_inv` + translate Nack/fault、响应延迟与数据版本、squash/redirect），
并有 2 处**会把错误实现导出到测试台**的自相矛盾（§4 #6 的 beat 载荷、§3 的 `execute_vec_load` 载荷）。
当前状态下，14 份子块 §6 中**约 24 个场景无法由本文设施构造**，其中 8 个是 ADR 0043 新增机制的核心验收场景。

---

## 1. 裁决覆盖矩阵（ADR 0043 §1–§19 中适用于本文的条目）

“锚点”列给本文行号 / 章节号。状态：**已落地 / 部分落地 / 未落地 / 与裁决矛盾**。

| # | ADR 裁决 | 本文应有的体现 | 状态 | 锚点 | 说明 |
|---|---|---|---|---|---|
| A1 | §1 指令→uops 分解（LMUL/nf/EEW 切片，一个指令多个 uop，共享 `rob_idx`） | stub 能一次发射同一指令的多个 uop | **已落地** | §3 `emit_vec_instr(list_of_uops)`（L61）、`uopNum`（L62） | 与 Block §3.5(a) #1 一致 |
| A2 | §1 一个 uop → 多个 cflow（line 归并 + bank 冲突切分） | stub 能为**单个 uop** 指定 cflow 切分 | **部分落地** | §3 覆盖旋钮“bank-conflict patterns within one line”（L67） | 只给“模式”，由 DUT 切分；stub **无 cflow 级 API** |
| A3 | §1 每个 cflow 的 **line + bank map** | stub/responder 能逐 cflow 指定或校验 line+bank map | **未落地** | §3（无）、§4 #6 只“接受非连续 key”（L79） | 见 F‑B2；cflow 切分完全不可由 TB 指定，只能事后观测 |
| A4 | §2/§2a PSQ free-list + VSQ 链表顺序 drain | responder 观察 beat 顺序 | **已落地** | §4 #7（L80）、§4 #4 `drain_frontier_sample`（L77） | — |
| A5 | §5 ORB：双向 swap、可见性前沿、**ORB 无 D‑Cache 接口** | 可观测 promotion / 可见性 | **部分落地** | §4 #4 `visibility_frontier_sample`（L77）、§6 `test_visibility_frontier_sampler.py`（L101） | **swap 的触发手段缺失**（F‑M9）；“ORB 无 dcache 接口”在 TB 侧只能间接断言 |
| A6 | §6 NSQ：向量 store credit 不足停泊、标量停顿 | stub 能驱动 credit 短缺口 / NSQ-full | **部分落地** | §3 Credit/admission observability（L65） | 声称“can drive”，**未给机制**（F‑M9）；标量停顿分支无设施（F‑M1） |
| A7 | §6a load 侧重做（VLQ per-uop、LRQ per-cflow） | stub 能驱动 load uop、 responder 观察 replay | **部分落地** | §4 #5（L78）、§3 `execute_vec_load` | **`lq_idx` 全文 0 出现**（F‑B2） |
| A8 | §7 向量 unaligned 在 s0 RAISE（F‑61/F‑62 作废） | stub 负例 | **已落地** | §3 覆盖旋钮 L67、§3 负例 L68 | 明确“expecting the address-misaligned FaultInfo” |
| A9 | §7a 命名 `nsLsElem`/`psLsElem` | 全文用新名 | **已落地** | §3 L63/L65、§4 #4 L77 | 旧名 `numLsElem` 仅 1 处，且是 strike note（L68） |
| A10 | §8 D‑1=B（兄弟 uop 共享 `rob_idx`，`uop_idx` 区分） | stub 每个 uop 给独立 `uop_idx` | **已落地** | §3 L61/L64（M18） | 与 Block §3.5(a) 一致 |
| A11 | §8 R1 head-early per-uop drain | 可断言 `drain_frontier ≥ sq_snap` | **已落地** | §4 #4 `drain_frontier_sample`（L77） | F‑51/F‑82 更名已做 |
| A12 | §8 R2 drain-then-trap / §15 R2 零参与 uop 空完成 | stub 能发零参与 uop | **已落地** | §0 R2 bullet（L18）、§6 `test_empty_participation_uop.py`（L102） | — |
| A13 | §8 R3 post-`vstart` cancel / `vstart` 三情形 | stub 能构造 below-`vstart` 重发 uop | **未落地** | §3 无 `vstart_resume` 旋钮（grep 0） | F‑M8（MergeBuffer §6 `test_vstart_resume.py`，g‑V6） |
| A14 | §10 aq/rl/FENCE 占位符（1 VSQ entry、0 credit、`barrier_processed` 门） | 能注入 FENCE/aq 占位符 | **未落地** | §4 #8 只有一句断言（L81），无注入面 | F‑M2；`barrier_processed` 全文 0 出现 |
| A15 | §11 TLBI stale-on-entry + epoch（ADR 0022 tag + epoch） | responder 返回 epoch；TB 能触发 stale | **部分落地** | §4 #3（L76） | epoch 规则已按 G‑7(ii) 修正为 walk‑drain；**`tlbi_inv` 无 driver**（F‑M4） |
| A16 | §11 CBO 作为真实 PSQ entry + maintenance action（cbo.zero 真写） | maintenance-action responder | **已落地** | §4 #8（L81）、`cbo_action_count`（L77） | 但 CBO 的**产生**无注入面（F‑M2） |
| A17 | §11 探针跳过（`¬isCacheable` 零 probe） | `probe_skip_count` | **已落地** | §4 #2（L75）、§4 #4（L77） | — |
| A18 | §12 R1 head-early / R2 信用守恒 / R4 删 UQ 双 cflow | 观察面 | **已落地** | §0（L20）、§4 #7（L80）、`credit_conservation_counter`（L77） | 本文是 R4 删除记录的**样板**，写得最完整 |
| A19 | §13 R5 可见性为唯一正确性支柱 | `visibility_frontier_sample` | **已落地** | §4 #4（L77）、§6 L101 | 专设一个测试文件，质量高 |
| A20 | §13 R6 `nf = 0` 编码（SEGMENT∧nf=0 硬错；非 SEGMENT nf=0 正常） | stub 负例旋钮 | **未落地** | §3 负例清单（L68）**未列 nf=0** | F‑M6（VectorLSQ §6 `test_nf_encoding.py`） |
| A21 | §14 G‑1 三个 RAW fire 点 + §3.9 延迟 fire（once per (cflow, epoch)） | `epoch_stale_drop_count` | **与裁决矛盾** | §0（L18）、§4 #4（L77）、§6（L99） | 见 F‑B3：responder 被禁止签发 stale epoch，计数器永不为 0 |
| A22 | §14 G‑2 `[g-5]` beat 宽度已裁决 | 无条件表述 | **已落地** | §4 #6（L79）、§8（L111） | tombstone 完整，本文是最后一批改对的 |
| A23 | §14 G‑3 `retire_ready` 第四前沿 + settled escape | 第四采样器 | **已落地** | §4 #4（L77）、§6 `test_retire_ready_sampler.py`（L100） | — |
| A24 | §14 G‑7(ii) epoch = walk‑drain LEVEL | responder epoch 规则 | **已落地** | §4 #3 PAR‑4 FIX（L76） | 含“不得在 `tlbi_inv` 上 bump”的反例说明 |
| A25 | §14 G‑11 load uop 记录在 `execute_vec_load` accept 释放 | stub 驱动该边 | **已落地** | §0 G‑11（L18）、§3 execute-side（L64） | — |
| A26 | §14 G‑12 排序标记走 parent pending table，不在 `VecLSQUop` | stub 不带这五个标记 | **已落地** | §0 G‑12（L18） | — |
| A27 | §15 R5 G‑11 作用域只限 VectorLSQ `uops[]` | 不越界断言 | **已落地** | §0 R5（L18） | — |
| A28 | §16 **`g-L15`：`mb_index` + `lq_idx` 挂在 `execute_vec_load`** | stub 签名含二者 | **未落地** | §3 execute-side（L64）**两者皆缺** | F‑B2；`lq_idx` 全文 0 出现 |
| A29 | §16 `g-L11` 第五前沿 `data_ready`（`C_FF` 重挂） | 第五采样器 | **未落地** | §4 #4 采样器集合只有 3 个前沿 | F‑M5 |
| A30 | §16/§17 `g-5`/`g-6` tombstone 复核 | 仅复核、不再争论 | **已落地** | §0（L22–L23）、§8（L111–L112） | — |
| A31 | §17 `g-P4` `tlb_walk_done` = epoch LEVEL | 采样器为 level 非 pulse | **已落地** | §4 #4 `stale_epoch_sample`（L77）、§8（L114） | — |
| A32 | §18 `g-9`：`slvpredctl.VEC_LFST_ENABLE` = bit 9 of `0x5C2`，reset 0 | 记录裁决 + 单一注入方式 | **与裁决矛盾** | §8（L113 说 CLOSED/RULED）vs §8（L115 说 OPEN）vs §0（L24 “never by address”） | 见 F‑M10：同一 flag 两套互斥指令 |
| A33 | §19 `g-7` `bc_free_sq_entries = min(VSQ-free, floor(free_credits/2))` | 能驱动标量 store 流到边界 | **未落地** | 全文 `bc_free`=0；`test_backward_bus_sq.py` 在 15 份规格中 **0 出现** | F‑M3 |
| A34 | §19 `g-10` `barrier_processed` setter = parent ROB-head walk | TB 能触发 `nonSpecInstReady` | **未落地** | 全文 `barrier_processed`=0 | F‑M2 |
| A35 | 旧模型残留 grep（per-flow PSQ 槽 / marker bundle / born-`vec_inactive` / 槽内 `paddr2`+`cross` / LRQ==VLQ / `st_data_ready_vec` / whole-chunk splice / F‑59/60/61/62） | 仅删除注释 | **已落地（通过）** | `UnalignQueue`/`uq_pending`/`xhold`/`is_frag1` 全部落在 §0(L20)/§4#7(L80)/§7(L107)/§8 的说明中；`marker bundle`/`vec_inactive`/`paddr2`/`st_data_ready_vec`/`LRQ==VLQ`/whole-chunk splice = **0**；`per-flow` 仅 1 处且是“`cflow_beat_count` is per-CFLOW, never per-flow”的正确澄清（L77） | grep 结论干净 |

**汇总：** 核对 **35** 条 → 已落地 **18**、部分落地 **6**、未落地 **8**、与裁决矛盾 **2**、通过（残留 grep）**1**。

---

## 2. TDD 支撑性矩阵（子块 §6 场景 → 本文设施 → 缺口）

> 图例：**✔** 本文已提供设施 · **△** 只提供观测、不提供构造 · **✘** 无设施（测试可构造性缺口）

| # | §6 要求的场景 | 提出方（§6 测试） | 需要的注入能力 | 本文设施 | 缺口 |
|---|---|---|---|---|---|
| T1 | 向量 multi-uop：`uopNum` 个 uop、共享 `rob_idx`、各自 `uop_idx` | VectorLSQ `test_uop_record_key.py` / LoadUnit `test_s0_arbitration.py` | `emit_vec_instr` + 逐 uop `uop_idx` | ✔ §3 L61/L64 | — |
| T2 | 四种寻址模式的 per-element 地址公式 | VectorLSQ `test_mode_*.py` | `base_vaddr`/`stride`/`idx_operand` | ✔ §3 L64 | — |
| T3 | 同 uop 内 **bank 冲突**导致 cflow 再切分 | LoadUnit `test_coalesce.py`、StoreUnit `test_vec_sta_cflow.py`、LQSupport | bank 冲突模式旋钮 + 非连续 key 接受 | △ §3 L67（只给模式） | cflow 切分结果不可由 TB 指定/校验 line+bank map（F‑B2） |
| T4 | **masked-off flow**（`vm=0`/`mask[i]=0`）不分配、不产生 cflow | VectorLSQ、RAR `test_per_cflow_registration.py`、PSQ `test_write_paths.py` | mask pattern 旋钮 | ✔ §3 L67（v0 bits） | — |
| T5 | `[vstart, min(vl, vl_eff))` 参与集边界 / 零参与空完成 | VLQ `test_zero_participation_completion.py`、MB `test_zero_participation.py`、本文 §6 L102 | `vl`/`vstart` 旋钮 | ✔ §3 L67 + §6 L102 | `vl_eff` 未出现；`vstart_resume` 无旋钮（F‑M8） |
| T6 | **`nf = 0` 编码**（SEGMENT∧nf=0 RAISE；非 SEGMENT nf=0 通过） | VectorLSQ `test_nf_encoding.py`（ADR §13 R6） | 畸形 uop 负例旋钮 | ✘ §3 负例清单 L68 未列 | **F‑M6** |
| T7 | 向量 store **跨 64B line / 跨 4K 页** | PSQ `test_drain.py`、StoreUnit `test_vec_sta_cflow.py` | 跨线/跨页地址构造 | △ 仅观测 | 无地址构造 API；“64 B line 不跨 4 K page”无断言面 |
| T8 | **标量** store 跨 line / 跨 **4K 页混合属性**（两 cflow 各自 `memoryType`） | PSQ `test_drain.py`、StoreUnit `test_misaligned_scalar.py` | 标量 store 注入 + PMA 分页属性 | ✘（PMA ✔ §2，标量 store ✘） | **F‑M1**（PSQ/StoreUnit 两条 §6 皆硬性要求） |
| T9 | 标量 store `nsLsElem = 2` 的信用拆分律（aligned −2/+1/+1，cross-line −2/0/+1/+1） | PSQ `test_credit_owner.py`、VSQ `test_redirect_cancel.py` | 标量 store 注入 + `free_credits` 采样 | ✘ | **F‑M1** |
| T10 | 标量 load 跨线（low/high 对、splice、ONE RAR registration） | LoadUnit `test_misalignment_classes.py`/`test_misaligned.py`、RAR `test_per_cflow_registration.py` | 标量 load 注入 | ✘ | **F‑M1** |
| T11 | **ORB swap / 可见性前沿 / R5 可见性保持**（ORB-resident 老 store 保住 RAW 注册） | RAW `test_registration_condition.py`、PSQ `test_orb.py`、LQSupport `test_psq_orb_freelist.py` | 触发 PSQ 填满 → evict/promote | △ `visibility_frontier_sample` 可观测 | **触发手段缺失**（F‑M9） |
| T12 | **NSQ 停泊**（向量 store credit 不足进 NSQ；标量则停顿） | Parent `test_nsq_park_promote.py` | 制造 credit 短缺口 | ✘（§3 L65 只“声称”） | **F‑M9** |
| T13 | **LRQ 重放各理由**：TLB miss / bank 冲突 / RAW 违例 / cache miss / `C_FF` `data_invalid` | LRQ `test_cause_wake_matrix.py`、LoadUnit `test_replay_causes.py`/`test_park.py` | translate Nack、延时响应、`data_invalid` 返回 | ✘ | **F‑M4** |
| T14 | **TLBI stale + epoch 重译**（含 G‑1 延迟 fire once per (cflow,epoch)、spurious wake） | LRQ `test_tlbi_ports.py`/`test_tlbi_stale.py`/`test_spurious_wake.py`、PSQ `test_stale_nack.py`、StoreUnit `test_sta_miss_fault.py` | `tlbi_inv` driver + Nack + epoch 注入 | ✘（`tlbi` 仅出现在“不得 bump”规则里） | **F‑M4 + F‑B3** |
| T15 | **`barrier_processed` / FENCE / aq-rl 排序** | VSQ `test_barrier_placeholder.py`、Parent `test_placeholder_routing.py`、StoreUnit `test_sta_hit_effects.py`(barrier 短路)、LRQ `C_MA` | 占位符注入 + `nonSpecInstReady` | ✘ | **F‑M2** |
| T16 | **CBO** 作为真实 PSQ entry + maintenance action（含“FENCE 与 CBO 不共占 VSQ entry”） | 本文 §4 #8 L81、PSQ `test_drain.py`、RAR/RAW `whole_line` | CBO 指令注入 | ✘（responder ✔，产生侧 ✘） | **F‑M2**（连同本文自己的 §6 断言一起不可构造） |
| T17 | **squash 来源区分**（mispredict vs trap/exception/interrupt）+ uop 粒度取消 | LRQ `test_squash.py`、VectorLSQ `test_squash.py`、VLQ/VSQ/PSQ `test_redirect_*`、LoadUnit row-1 kill | redirect/trap 注入器 | ✘（squash/trap/mispredict 全文 0） | **F‑M11** |
| T18 | **`bc_free_sq_entries` 边界**（`publish == 0 ⟺ rdy() 拒绝一个标量 store`） | ADR §19 g‑7（parent §2/§3.4、Block §2.3） | 标量 store 流 + backward-bus 观测 | ✘ | **F‑M3** |
| T19 | RAR release 标记 / 逐 cflow 注册 / born-released / hash 假阳性 | RAR 全部 §6 | `release(pa)`/`release_at(pa,delay)`/`release_burst` | ✔ §1 | —（本文最强的一块） |
| T20 | PMA/PBMT 真值表（手写 oracle，Q‑9） | Block §5/§7、LoadUnit `test_probe_skip.py`、PSQ memoryType | `pma_regions`/`pbmt_map` | ✔ §2（字段与 Block §2.5 逐字段一致） | — |
| T21 | `memoryType` 可观测 + probe-skip 断言 | Block §5.3、LoadUnit `test_probe_skip.py` | responder 记录 | ✔ §4 #1/#2 | — |
| T22 | cflow beat：一 cflow 一 beat、≤K in flight、VSQ 程序序 | PSQ `test_drain.py`、Block §7 | beat 计数 | △ `cflow_beat_count`/`lifetime_beat_count` | **beat 载荷定义错**（F‑B1） |
| T23 | 反向 bank map 落到正确元素偏移、`elem_valid[e]` | MB `test_reverse_bank_map.py`、LoadUnit `test_coalesce.py` | byte-key 记录 | △ §4 #6(b) | `elem_valid` 是 MB 内部态，responder 观测不到（F‑B1） |
| T24 | `mb_index` join 唯一、`mb_link` 往返位同 | VectorLSQ `test_vec_replay_birth.py`、LRQ `test_vec_cflow_identity.py`、LoadUnit `test_generation_handle.py` | `execute_vec_load` 携带 `mb_index` | ✘ 端口载荷缺该字段 | **F‑B2** |
| T25 | `(rob_idx, uop_idx) → lq_idx` 解析**恰好一次** | Parent `test_pending_table.py`(g‑V5/g‑L15)、LoadUnit §1.1 | `execute_vec_load` 携带 `lq_idx` | ✘（`lq_idx` 全文 0） | **F‑B2** |
| T26 | 零参与 uop 空完成（无 beat / 无 LRQ / 无 cflow） | 本文 §6 L102、VLQ、MB、VectorLSQ | 零参与 uop 发射 | ✔ §3 L67 + §6 L102 | — |
| T27 | MB re-write 不一致硬错（g‑V10：重发返回**不同**字节） | MB `test_rewrite_mismatch_hard_error.py` | 响应数据版本控制 | ✘ | **F‑M7** |
| T28 | `vstart` 恢复（below-`vstart` 重发 uop：完成但**不写**目标值） | MB `test_vstart_resume.py`(g‑V6) | `vstart_resume` 语义旋钮 | ✘ | **F‑M8** |
| T29 | `fof` 多键 beat 的最小 `fault_elem` / `vl_new` 唯一载体 | MB `test_first_fault.py`(g‑V7)、`test_multi_uop_vl_new.py`(g‑V9) | first-fault 目标元素 + `vl_new` | △ §3 L67（只有“faulting PA”） | `vl_new`/`vl_eff` 全文 0（F‑M8） |
| T30 | 逐 uop `create_vec_load` + 逐 uop 目标 scoreboard 位 | VectorLSQ `test_per_uop_writeback.py`、MB、LoadUnit | bitmap 填充观测 | ✔ §3 L66 | — |
| T31 | 五个前沿 + `rob_head` + `sq_empty` + `mb_free_count` 的发布面 | Parent `test_status_aggregation.py`（明确警告“读成四个是缺陷”） | 采样器集合 | △ 只有 3 个前沿 | **F‑M5**（缺 `data_ready`、`st_addr_ready`、`sq_empty`） |
| T32 | StoreSet 向量 LFST CSR A/B | StoreSetCL `test_vector_lfst_csr.py` | CSR 按地址 or 按构造 | △ 两套互斥指令 | **F‑M10** |

**汇总：** 32 行 → ✔ **11**、△ **7**、✘ **14**（其中 T6/T8/T9/T10/T12/T14/T15/T16/T17/T18/T24/T25/T27/T28 为硬缺口）。

---

## 3. 发现清单

### 3.1 B 级（会导出错误实现）

---

**[B] §4 #6 / L79 — cflow beat 的载荷被写成 `(mb_index, rob_idx, entry_id, keys, data)`，但两个冻结的 dcache PA 请求端口都不携带这三个 id**

> 原文（§4 #6，L79，节选）：
> ```
> **The responder consumes the H13 byte-key-set form as the DUT actually sends it**
> — `(mb_index, rob_idx, entry_id, byte-key set from the reverse bank map, data)`,
> **(C1-22/M10 correction):** ... the **sender and the consumer both carry
> `(mb_index, rob_idx, entry_id, …)`** ... The responder must therefore
> **(a) accept a beat whose keys are non-contiguous**, and **(b) record `bankaddr`-level
> byte placement** so tests can assert the reverse bank map and `elem_valid[e]`
> derived from the keyed bytes (MergeBuffer §1.1/§3.1 #2).
> ```

**为什么错。** Block §3.1 的两行冻结端口是
`dcache_load_pa_req` = `LoadToDCacheReq(phys_addr, size, data_out?, idx, is_frag1, memory_type)`（Block:279）与
`dcache_store_pa_req` = `StoreToDCacheReq(phys_addr, size, data, bank_map, cbo_type, idx, is_frag1, memory_type)`（Block:280）。
**两者都不携带 `mb_index` / `rob_idx` / `entry_id`**——它们只带 ADR 0022 的 `idx` 标签。
`(mb_index, rob_idx, entry_id, keys, data)` 真正属于 **load 返回 beat 的 scatter 通道**（LoadUnit §1.1/§1.2 → MergeBuffer §1.1），
那是 LSQ **内部**通道，TB 的 dcache responder 看不到。
同时 `elem_valid[e]` 是 MergeBuffer 槽的内部位（MB §2/§3.1），也不是 responder 能记录的东西。
后果：按 §4 #6 造出来的 responder 会去断言一个 DUT 永远不发到该口的载荷——这正是 §4 #6 自己在 C1‑22/M10 里警告的失败模式
（“A responder built to the old claim would assert a payload the DUT never sends”）在新一层上复现；
§6 `test_responder_memtype.py`（L99）把该断言列为强制项，于是该测试要么永不成立、要么空过。

**纠正方向（机制）。** 把 §4 #6 的载荷断言**按通道分家**：(i) dcache PA 请求侧只断言 `phys_addr/size/data(VLENB)/bank_map/cbo_type/idx/is_frag1/memory_type`
与“一 cflow 一 call”；(ii) `mb_index/entry_id` 的 stale-key 与反向 bank map 断言改挂到 **MB 侧的 beat 观测点**（一个显式命名的 test-only 观测器或 MB 自己的测试文件），
并在 §4 #6 写清“这两个 id 不在 TB 可见的 PA 口上”。`elem_valid[e]` 的断言移交给 MergeBuffer §6。

---

**[B] §3 execute-side / L64 — `execute_vec_load` 缺 ADR §16 `g-L15` 已裁决的 `mb_index` 与 `lq_idx`**

> 原文（§3 execute-side，L64，节选）：
> ```
> For loads: the stub calls `execute_vec_load(tid, rob_idx, uop_idx, base_vaddr, stride,
> idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN])` **once per uop** ... **and fires
> `vec_exec_context(tid, mb_index, vma_mask, old_vd)` with it** (B-4; **one producer** ...)
> ```

**为什么错。** Block §3.1:355 与 LoadUnit §1.1:59 的同一端口都是
`(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN], **mb_index, lq_idx**)`，
且 ADR §16 `g-L15` 已**裁决**载体就是该端口载荷（Block §3.5(a) H10 note 亦已 closed）。
本文是这份端口**唯一的生产者规格**，签名少两个字段，等于把裁决反向实施：
- coalesce 阶段写 LRQ 的 `mb_link`（LoadUnit §6 `test_generation_handle.py` / `test_coalesce.py`）失去来源；
- `(rob_idx, uop_idx) → uop_id = (lq_idx, uop_idx)` 的“解析恰好一次”（Parent §6 `test_pending_table.py`，g‑V5/g‑L15）无法构造；
- 与本文自身矛盾：§3 的 `vec_exec_context(tid, mb_index, …)` 与 §4 #6 的 `mb_index` 都**没有命名来源**（`lq_idx` 全文 0 出现）。

**纠正方向（机制）。** 把 §3 的 `execute_vec_load` 签名补齐到 Block §3.1:355 的 10 元组，并在同一行注明二者是
“dispatch-latched echo（`alloc_slot` 的 MB 句柄 / `insert_load` 返回的 VLQ id），stub 不得自行推算”；
`vec_exec_context` 的 `mb_index` 明确写成“取自同一 echo 的同一份值，不是第二次分配”（Block §3.6 的 one-datum-two-consumers）。

---

**[B] §4 #3（L76）与 §4 #4 / §6（L77/L99）互相矛盾 — `epoch_stale_drop_count` 在任何实现下都不可达**

> 原文 A（§4 #3，L76，节选）：
> ```
> ... the responder never fabricates tags (ADR 0022), it echoes the request's tag
> and **stamps the current epoch**.
> ```
> 原文 B（§4 #4，L77 / §6 `test_responder_memtype.py`，L99，节选）：
> ```
> `cflow_beat_count`, `epoch_stale_drop_count`, `cbo_action_count` ...
> **epoch: a stale-epoch response is discarded by the DUT** (re-issue after `tlbi_inv`
> never consumes the pre-invalidation result)
> ```

**为什么错。** 要让 DUT “discard a stale-epoch response”，必须有人**签发一个 epoch 落后的响应**；
§4 #3 又明令 responder 只签当前 epoch、不得伪造 tag。两条规则直接互斥：
按 §4 #3 实现 ⇒ `epoch_stale_drop_count` 恒为 0、§6 的强制断言无法成立（测试写成空过或写不出来）；
按 §6 实现 ⇒ responder 必须故意签旧 epoch，违反 ADR 0022 与 §4 #3。
更根本地，本文**没有任何 `tlbi_inv` 驱动器**（`tlbi` 7 处全部出现在“epoch 不得因 `tlbi_inv` bump”的规则与说明里），
而 `tlbi_inv(tid)` 是 Block §3.1:274 的 `in | CalleeIfcCL` 口——ADR §11/G‑1 的整套 stale→re-translate→延迟 fire 机制因此**在 TB 侧无入口**。

**纠正方向（机制）。** 三件事一起做：(i) 新增一个**显式的 stale 注入 API**（例如“把某个 in-flight 请求的响应按指定旧 epoch 签回”），
并在 §4 #3 把它作为**唯一的例外**写明，与“正常路径只签当前 epoch”区分；
(ii) 新增 `tlbi_inv` 驱动器（Block §3.1:274），把“谁产生 stale”说清楚；
(iii) 在 §6 把断言改成可判定形式：`epoch_stale_drop_count` 在该注入后**恰好 +1**，且 DUT 的 RAW 延迟 fire 在该 (cflow, epoch) 上**恰好 1 次**（G‑1）。

---

### 3.2 M 级（会误导）

---

**[M] §1–§4 全文 — 没有标量 store / 标量 load 的任何注入面（T8/T9/T10/T18）**

> 原文（§3 标题与 L55/L57）：
> ```
> ## 3. Vector Uop Stub (V14; ADR 0043 §1 — the instruction→uops→cflows decomposition)
> **Purpose.** Emit synthetic VLEN-sized vector uops conforming to Block §3.5(a) so
> VectorLSQ/MergeBuffer/VStd block tests run before real decode/rename exists.
> ```

**为什么错。** 本文声称自己定义“使那些行为可测的注入面”，但四类设施里只有向量 stub；标量侧完全空白。
而 ADR §15 R4 把标量 store 抬到 `nsLsElem = 2`（跨线最坏情况），PSQ §6 `test_drain.py` 与 StoreUnit §6 `test_misaligned_scalar.py`
都**硬性要求**“跨 4K 页混合属性”这一条（两 cflow 各自不同的 `memory_type`），VSQ §6 `test_redirect_cancel.py` 与 PSQ §6 `test_credit_owner.py`
要求标量信用拆分律 −2/+1/+1 与 −2/0/+1/+1，RAR §6 `test_per_cflow_registration.py` 要求跨线标量 load 只注册一次（C1‑5），
ADR §19 g‑7 要求把标量 store 流打到 `bc_free_sq_entries` 边界。本文只有 PMA 侧（§2）能给出分页属性，**产生侧没有**。
结果：R4 这个本文记述得最完整的裁决，**验收它所需的场景在本文没有生产者**。

**纠正方向（机制）。** 增设一个**标量 uop/指令 stub**（或与向量 stub 并列的标量 API），至少要能指定
`(tid, rob_idx, pc, mem_size, is_atomic, is_sc, is_fence_store, cache_maintenance, cbo_type, barrier, is_release, is_acquire, vaddr, std_data)`，
以及一个“把地址放到 line / 4K 页边界前 N 字节”的地址构造旋钮；并说明标量 store 的 `nsLsElem = 2` 由 TB 侧显式声明、由 PSQ 侧断言。
（归类：这属于“本文缺设施”，不是子块规格的错。）

---

**[M] §4 #8 / L81 — 断言“FENCE 与 CBO 不共占一个 VSQ entry”，但没有 FENCE / CBO / aq-rl 占位符的注入面（T15/T16）**

> 原文（§4 #8，L81，节选）：
> ```
> The responder counts `cbo_action_count` per type; tests assert a FENCE and a CBO
> never share a VSQ entry (two drain shapes for a program with both).
> ```

**为什么错。** `barrier_processed` 全文 0 出现，ADR §19 g‑10（setter = parent 的 rob-keyed ROB-head walk）没有对应设施，
`execute_store_addr` 的 `barrier` 字段加宽（ADR §17 `g-18`，Block §3.5(a)）在本文也未出现。
于是本文自己 §6 要求的这条断言、VSQ §6 `test_barrier_placeholder.py`、Parent §6 `test_placeholder_routing.py`、
StoreUnit §6 的 barrier 短路（`barrier` payload 位）都**无法构造**。

**纠正方向（机制）。** 在标量 stub（见上条）之外，明确一个**占位符/屏障注入 API**：
`emit_barrier(kind ∈ {fence, aq_anchor, rl_anchor}, rob_idx, ...)`，并声明其“1 VSQ entry、0 credit、永不进 NSQ/ORB”（ADR §10），
以及 `nonSpecInstReady(rob_idx)` 的驱动时机，以便 `barrier_processed`（g‑10）可在 TB 侧触发。

---

**[M] §4 #4 / L77 — 前沿采样器集合停在“四个”，缺 ADR §16 `g-L11` 的第五前沿 `data_ready` 与 `sq_empty`（T31）**

> 原文（§4 #4，L77，节选）：
> ```
> these three values (`free_credits`, the frontiers, the epoch) are **not on Block §3.1's
> Status read surface** ... so the injector's access to them is a **test-only probe**
> ```

**为什么错。** Parent §6 `test_status_aggregation.py` 明确写“the **five** frontiers ... `st_addr_ready`, `drain`, `visibility`,
`retire_ready` and **`data_ready`** (ADR §16 `g-L11`; **a consumer reading the set as closed at four is a defect**)”。
本文恰好是那个“读成四个”的消费者（只有 drain/visibility/retire_ready）。
直接后果：LRQ §6 `test_cause_wake_matrix.py` 的 `C_FF` 重挂断言（(i) `data_ready` 到达 `block_ref` 而 store 未 drain 时唤醒、
(ii) drain-disjunct 形式不存在、(iii) settled-escape 负例）在 TB 侧**没有观测点**；`sq_empty`（同一行的 disjunct）也无采样器。

**纠正方向（机制）。** 在 §4 #4 的采样器清单补齐 `data_ready_frontier_sample` 与 `sq_empty_sample`，
并把“前沿集合 = 5（不是 4）”写成一句显式声明，避免再次退化；`st_addr_ready` 是否采样也一并明确（本文目前完全未提）。

---

**[M] §3 负例清单 / L68 — 缺 ADR §13 R6 的 `nf = 0` 编码负例（T6）**

> 原文（§3 Negative cases，L68，节选）：
> ```
> | Negative cases | inconsistent `nsLsElem` vs derivation; `vstart > vl`; `vecMode`
> alignment-dependent fabrication (B-16 violation shape) — each must trip the
> corresponding Block §3.5(a) assertion (hard raise). ...
> ```

**为什么错。** VectorLSQ §6 `test_nf_encoding.py` 是强制红测，且是 ADR §13 R6“原中立性被 STRUCK”后的唯一验收点：
`vecMode = SEGMENT` 且 `nf = 0` 必须**硬错且不锁存记录、不占 reservation**，而**非 SEGMENT** 的 `nf = 0` 必须**正常接受**。
stub 是畸形 uop 的唯一生产者，负例清单里没有 `nf=0`，该测试在本文设施下**构造不出**（`nf` 只出现在 `nsLsElem` 公式里，共 4 处）。

**纠正方向（机制）。** 在 §3 的覆盖旋钮加 `nf`（含 `nf = 0` 与 `SEGMENT` 的组合），并在负例清单加一行：
“`SEGMENT` + `nf = 0` ⇒ VectorLSQ §3.1 #1 硬 raise（断言 raise 且无记录/无 reservation）；非 SEGMENT + `nf = 0` ⇒ 正常接受（断言无 raise）”。

---

**[M] §4 / 全文 — 无 D‑Cache / DTLB 响应控制面：无 translate Nack、无 fault、无响应延迟、无 `tlbi_inv`（T13/T14）**

> 原文（§4 #3，L76，节选）：
> ```
> 3. **E2 responder:** the DTLB responder computes `memory_type = classify(paddr, pbmt)`
> ... and returns it on `translate_result` **with the ADR 0022 tag + epoch stamp** ...
> ```
> 原文（§5，L85）：
> ```
> - det=1 ... the injector's event queue is consumed deterministically (FIFO by scheduled cycle).
> ```

**为什么错。** 唯一带“delay”语义的 API 是 §1 的 `release_at(pa, delay)`（且只服务 RAR）。
responder 只会**成功返回**（带正确 memory_type + epoch），不会 Nack、不会返回 fault、不会延迟或乱序。
但下列 §6 场景全部依赖“内存侧给出非正常响应”：
StoreUnit `test_sta_miss_fault.py`（TLB miss → Nack 标记 → 由 PSQ 驱动重译）、PSQ `test_stale_nack.py`、
LRQ `test_tlbi_ports.py`/`test_tlbi_stale.py`/`test_spurious_wake.py`/`test_cause_wake_matrix.py`、
LoadUnit `test_tlbi.py`/`test_park.py`（迟到的 D‑Cache 响应）/`test_replay_causes.py`（cache miss、`data_invalid`）、
RAW `test_nack_stale_fire.py`。少了这一面，ADR §11 的“stale → 重译 → 延迟 fire”在 TB 上没有入口。

**纠正方向（机制）。** 给 E2 与 D‑Cache responder 各加一组**脚本化响应器**：
`translate_nack(tag)` / `translate_fault(tag, FaultInfo)` / `respond_after(tag, data, delay_cycles)` /
`tlbi_inv(tid)`，并声明“一次一发、按调度周期 FIFO、det=1 下可复现”（与 §5 的调度纪律一致），
以及在 §6 增加对应的“原因矩阵”测试（`test_cause_matrix.py`），与 LRQ §6 的 `test_cause_wake_matrix.py` 对齐。

---

**[M] §3 Credit/admission observability / L65 — NSQ 停泊与 ORB swap 只“声称可驱动”，没有触发机制（T11/T12）**

> 原文（§3，L65）：
> ```
> | Credit/admission observability | The stub can drive the admission conjunction's branches:
> PSQ-credit shortfall (uop parks in the NSQ — parent §3.6), NSQ-full backpressure,
> and the load-side `mb_free_count` exhaustion. ...
> ```

**为什么错。** 要让 credit 变少，必须先有东西把 PSQ 的 `free_credits` 吃下去；本文没有任何
“预占 N 个 credit / 把 PSQ 填到某个水位 / 强制一次 ORB evict”的旋钮，
只有 `credit_conservation_counter` 这个**事后**采样器（§4 #4）。
Parent §6 `test_nsq_park_promote.py` 与 PSQ §6 `test_orb.py`（对抗性 swap 流、九处 reader-guard）、
LQSupport §6 `test_psq_orb_freelist.py`、RAW §6 `test_registration_condition.py`（ORB-resident 老 store 保住注册）
因此都无法由本文设施**构造**出前置状态，只能由各子块自行内部构造——那时本文的“can drive”就是空话。

**纠正方向（机制）。** 提供一个**容量/水位注入旋钮**（例如“以 K 个虚拟 cflow 预占 PSQ credit，或把 ORB 预填到 M”），
并明确其性质是 test-only（不改变功能路径，只改变初始水位），
再在 §6 增加 `test_orb_swap_stream.py` / `test_nsq_park_trigger.py` 覆盖“credit 短缺口 ⇒ 停泊 ⇒ 头部 drain ⇒ 晋升”的闭环。

---

**[M] §4 #1–#8 / 全文 — squash / redirect / trap 来源完全没有注入面（T17）**

> 原文检索结果：`squash` = 0、`trap` = 0、`exception` = 0、`interrupt` = 0、`mispredict` = 0（全文）。

**为什么错。** ADR §15/§16 要求 uop 粒度 squash，且要区分 mispredict 与 trap/exception/interrupt 三类来源
（`vstart` 三情形、drain-then-trap、R3 post-`vstart` cancel）。
LRQ §6 `test_squash.py`、VectorLSQ §6 `test_squash.py`、VLQ `test_redirect_uop_cancel.py`、
VSQ `test_redirect_cancel.py`、PSQ `test_redirect_clean.py`、LoadUnit row‑1 kill 都以“边界”为输入。
本文既没提供 `redirect_*` 注入器，也没声明“squash 注入由各子块自驱、本文不管”——**归属空白**比缺口本身更危险，
因为读者会以为已有人负责。

**纠正方向（机制）。** 二选一并写清：若归属本文，则加 `redirect(boundary, kind ∈ {mispredict, trap, exception, interrupt}, rob_idx/uop boundary)` 注入器
并规定 `kind` 必须可达 DUT 的 kill filter；若归属各子块，则在 §0 加一句显式的**归属声明**（“squash/redirect 由各子块 §6 自驱，本文不提供”），
消除“本文是唯一注入面”的隐含前提。**这一条建议作为架构师裁决项。**

---

**[M] §4 / 全文 — `bc_free_sq_entries` 边界（ADR §19 g‑7）无设施，且 ADR 点名的测试文件在 15 份规格中不存在（T18）**

> 原文检索结果：`bc_free` = 0、`backward` = 0（本文）；`test_backward_bus_sq.py` 在 `LSQv2_*.md` 中 **0 命中**。

**为什么错。** ADR §19 g‑7 已裁决发布量 `min(VSQ-free, floor(free_credits/2))`，契约是
“`publish == 0 ⟺ rdy() 拒绝再收一个标量 store uop`”，并点名 `test_backward_bus_sq.py`。
本文没有标量 store 注入（F‑M1）、没有 backward-bus 观测点，且**全 set 都没有这个测试文件的归属**。
这是一个跨文件的“裁决已下、验收未落”的空洞。

**纠正方向（机制）。** 归属应写在 Parent §6（backward bus 是 Parent 的发布面）+ Block §7；
本文侧只需补上**能把标量 store 流打到边界**的能力（见 F‑M1），并在 §6 加一行交叉引用。
建议在本文 §6 明确写出“本边界用例的宿主是 Parent §6，本文只提供标量 store 注入”。

---

**[M] §8 / L113 vs §8 / L115 vs §0 / L24 — `g-9` 在同一文件里给出两套互斥的指令**

> 原文 A（§8，L113，节选）：
> ```
> - **[g-9 — CLOSED: RULED by ADR §18 `g-9`.]** **`slvpredctl.VEC_LFST_ENABLE` = bit 9 of
> `slvpredctl` (`0x5C2`), reset 0.** The TB therefore has a **writable, addressable target
> for A/B tests** — it writes bit 9 of `0x5C2`; **no testbench-only shadow exists** ...
> ```
> 原文 B（§8，L115）：
> ```
> ..., **`g-9` OPEN — the grill does not rule it and nothing is invented.**
> ```
> 原文 C（§0，L24，节选）：
> ```
> ... until then the harness injects it **by construction** the way it injects the PMA table,
> never by address ... a test that hardcodes a register number cannot be written until the
> architect rules.
> ```

**为什么错。** ADR §18 已经裁决（bit 9 / `0x5C2` / reset 0），§8 L113 也正确记了裁决；
但同一 §8 的收尾状态行（L115）仍写 OPEN，§0 的 L24 仍保留 §18 之前的“by construction, never by address”绕行方案（含“until the architect rules”）。
于是同一 flag 给出两套互斥指令：**按地址写 `0x5C2` bit 9**（L113）与**绝不能按地址注入**（L24）。
StoreSetCL §6 `test_vector_lfst_csr.py` 的参数化方式因此不确定。

**纠正方向（机制）。** 删除 L24 与 L115 的 pre‑§18 残留措辞，把 §0/§8 统一到“已裁决：bit 9 of `0x5C2`，reset 0；
TB 按地址写该位做 A/B；无 testbench-only 影子”，并保留一句“写在一个 `alloc_store` 之后生效”（ADR §18 的读接口）。

---

**[M] §4 #6(b) / L79 — MergeBuffer `g-V10` 的“重发返回不同字节”硬错场景无设施（T27）**

> 原文（MB §6 `test_rewrite_mismatch_hard_error.py` 的要求）：
> ```
> inject a divergent re-read (a crafted beat with different bytes for an already-valid
> element) and assert the hard error.
> ```

**为什么错。** 本文的 responder 只**记录**数据（§4 #1 类型、§4 #6 字节），没有任何“按 cflow/按轮次给出不同返回数据”的能力
（`delay` 全文仅 2 处、且属 RAR；无数据版本/轮次概念）。MB §6 的这条强制红测因此**构造不出**。

**纠正方向（机制）。** 加一个**按轮次的数据脚本**：`respond_bytes(tag_or_entry, cycle_or_round → data)`，
允许同一 cflow 的第 2 次取数返回与第 1 次不同的字节，并规定该能力只在显式开启时生效（默认确定性、值相等），
以免污染其它重放测试（会与 LoadUnit/PSQ 的“值相等幂等重写”断言冲突）。

---

**[M] §3 覆盖旋钮 / L67 — 缺 `vstart_resume` / `vl_eff` / `vl_new`（T28/T29）**

> 原文（§3 覆盖旋钮，L67，节选）：
> ```
> | Coverage knobs | `vl`, `vstart`, `vma`/`vta`, mask pattern (v0 bits), addressing mode
> (all four), misalignment of `base_vaddr` ..., first-fault target element (faulting PA
> for the TB memory), bank-conflict patterns within one line ... |
> ```

**为什么错。** `vstart_resume` / `vl_eff` / `vl_new` 全文 **0** 出现。MB §6 的三条强制红测需要它们：
`test_vstart_resume.py`（g‑V6：below-`vstart` 重发 uop 触发完成边但**不写**目标值，且 LoadUnit §3.1a #1 不产生 cflow）、
`test_multi_uop_vl_new.py`（g‑V9：`vl_new ≠ None` 只由**截断那个 uop** 携带，且与完成顺序无关）、
`test_first_fault.py`（g‑V7：多键 beat 取最小 `fault_elem`）。
没有“重发/恢复”语义，§3 的 `vstart` 旋钮只能造出**首次**执行的情形，造不出 resume 语义。

**纠正方向（机制）。** 在覆盖旋钮增加 `vstart_resume`（声明该 uop 是 below-`vstart` 的再发射：预期零 cflow、完成边触发、目标值不写）
与 `vl_eff`/`vl_new` 的观测挂钩；并在 §6 与 MB §6 的三条测试建立交叉引用。

---

### 3.3 m 级（表述瑕疵）

---

**[m] §3 API / L61 — `seqnum` 未标注为非功能/调试用途**

> 原文（§3，L61，节选）：
> ```
> | API | `emit_vec_uop(VecLSQUop, pc, seqnum, rob_idx, dispatch_slot, sre_id)` — performs
> the `insert_load`/`insert_store` call with the payload attached; ...
> ```

`seqnum` 确为 Block §3.1:264/265 冻结 `insert_*` 签名的真实字段，故出现本身不违规；
但 Block §3.1:292 的 set-wide seqnum ban 要求“冻结签名直通、绝不作功能匹配键”，本文未在任何地方声明
“stub 不得用 `seqnum` 做任何功能判定或排序”，与 Block §7 的审计行不对齐。
**方向：** 在 §3 API 行加一句“`seqnum` 为冻结签名直通（Block §3.1 seqnum ban），stub 与 responder 均不得以其为功能键”。

---

**[m] §7 / L107 — v1 Delta 记录了变更史而非仅“与 v1 的差异”**

> 原文（§7，L107，节选）：
> ```
> **Gate-A/B/C fix pass (this wave):** ... **Wave-2 review pass (ADR §15 + §14's five
> AMENDMENTS + the P-family review; this pass):** ... **Grill pass (ADR §16/§17 — the
> `[g-*]` grill; this pass) — a RE-VERIFICATION pass, not an application pass:** ...
> ```

§7 按模板应只记“相对 v1 替换/扩展了什么”，本文塞进了三轮 pass 的流水账。
**方向：** 把三轮 pass 叙述迁到 §7 末尾的一行“修订记录”或删除，§7 只保留 v1→v2 的差异本身。

---

**[m] §0 L22–L23 / §8 L111–L112 — tombstone 自证过长，且 §8 仍保留 Superseded framing 整段旧文**

`[g-5]`/`[g-6]` 各有三段自证（“re-grepped … zero”、“TOMBSTONE to re-verify, not a ruling to apply”等），
占 §8 大半篇幅；§8 定位是“未决项”，tombstone 应一句带过。
**方向：** tombstone 压缩为“CLOSED by ADR §14 G-2 / §15 R4（复核于 §16/§17，无残留条件措辞）”各一行。

---

**[m] §4 #4 PAR-19 / L77 与 § 开头 L9 — “test-only probe” 与“no LSQ-internal reach” 表述冲突**

L9 声明“every injector drives an already-specified LSQ port and **adds no LSQ-internal reach**”，
而 §4 #4 的 PAR‑19 直读 `psq.free_credits` 与 parent 发布表（虽为只读、且已 flagged）。
**方向：** 在 L9 或 §4 #4 开头加一句统一声明（探针**只读**、不改功能、不驱动），消除字面冲突。

---

**[m] §5 / L85–L88 — 未明确禁止 A/B 在非确定性模式下运行，也未声明随机注入为 opt-in**

§5 只写“A/B comparisons use identical seeds”，未写“A/B 不得在非 det 模式下进行”；也未写“随机注入默认关闭”。
**方向：** 补两条：默认确定性，随机注入需显式 opt-in 且 seed 入日志；A/B 必须在 `det=1` 下、同 seed、同 DUT 配置进行。

---

**[m] §3 / L61–L64 — 缺 `tid`，且未声明 `uopNum`/`VecUopEntries` 的容量关系**

stub API 无 `tid`（Block §2.1 的 `MaxThreads = 1` 使其无害，但未声明）；`VStdEntries` 全文 0 出现，
而 StoreUnit §6 `test_vstd.py` 要求其作为 `vstd[]` 的界。
**方向：** 显式写“`MaxThreads = 1`，`tid` 固定”；在 §3 补 `VecUopEntries`/`VStdEntries` 的界说明或交叉引用。

---

### 3.4 抽查通过项（无缺陷）

- **旧模型残留 grep：** `marker bundle` / `vec_inactive` / `paddr2` / `LRQ==VLQ` / `st_data_ready_vec` / `whole-chunk splice` / `F-59`/`F-60`/`F-61` = **0**；
  `UnalignQueue` / `uq_pending` / `xhold` / `is_frag1` 仅出现在删除说明（§0 L20、§4 #7 L80、§7 L107、§8 L112）；
  `per-flow` 仅 1 处且是正确的否定澄清（L77 “`cflow_beat_count` is per-CFLOW, never per-flow”）；`numLsElem` 仅 1 处 strike note（L68）。
- **PMA 字段逐字段一致：** §2 的 `{base, size, is_device_region, cacheable}` 与 Block §2.5 的 `PMA_REGIONS` 完全一致；`pbmt_map` 与 Block §5.2 的 `classify(paddr, pbmt)` 一致。
- **RAR 注入器与 Block §3.2 一致：** `snoop_inv(addr, is_resp)`（Block §3.2 / §3.1:284），`snoop_resp` 作为 `release_seen_by_dut` 的回显，一周期一发（RAR §5）。
- **引用完整性：** 本文引用的 Block §2.1/§2.5/§2.6/§3.1/§3.2/§3.4/§3.5(a)/§3.6/§5.2/§5.3/§7 均存在；
  LoadUnit §1.2、MergeBuffer §1.1/§3.1 #2、VectorLSQ §3.2 #4、PSQ §8、parent §8 均存在；**未发现指向不存在的 W 行**（本文不引用 W 行）。

---

## 4. 就绪度结论

ADR 0043 落在本文上的**记述性**裁决（§7/§7a/§12 R4/§13 R5/§14 G‑1…G‑3,G‑7(ii),G‑11,G‑12/§15 R2,R4,R5/§16 §17 tombstone）落地率高，
旧模型残留与字段命名均干净，§0 的 `[g-*]` 复核与 §8 的 tombstone 也写得比多数兄弟规格严谨——**保真度可判为“基本就绪”**。
但本文的定位是 14 份子块 §6 的**唯一外部生产者规格**，按“能否构造出那些测试”的标准衡量则**不就绪**：
32 个 §6 场景里 14 个无设施，其中跨线/跨页标量 store、标量 `nsLsElem = 2` 信用律、FENCE/CBO 占位符、`tlbi_inv`+Nack 的 stale/epoch 链、
`bc_free_sq_entries` 边界、squash 来源区分、`nf = 0` 编码、MB re-write 不一致硬错这 8 个直接对应 ADR 0043 的**新增机制验收点**，
另有两个 B 级缺陷（§4 #6 的 beat 载荷张冠李戴、§3 的 `execute_vec_load` 缺 `mb_index`/`lq_idx`）会把错误实现直接导出到测试台。
**建议：** 不进入 Phase 2 实施；先补齐“标量注入面 + 响应控制面（Nack/fault/delay/`tlbi_inv`） + 第五前沿采样器”三类设施，
修正两个 B 级载荷错误，并由架构师裁决 squash/redirect 注入的归属（本文 or 各子块自驱）后，再重写本文 §3/§4/§6。

---

## 5. 需架构师裁决的事项

1. **squash / redirect 的注入归属**：由本文提供统一注入器（需新增 `redirect(kind, boundary)`），还是声明由各子块 §6 自驱、本文不提供？
   当前是“归属空白”，比缺口更危险。
2. **`bc_free_sq_entries` 验收的宿主**：ADR §19 g‑7 点名的 `test_backward_bus_sq.py` 在 15 份规格中不存在，需指定宿主（建议 Parent §6 + Block §7）。
3. **`g-L15` 的两个 echo 是否也要进本文 §4 #6 的 beat 载荷描述**：Block §3.1 的两个 PA 请求口都不带它们，需确认“回程 beat 的观测点”到底应在
   MergeBuffer 侧（内部通道）还是需要一个新增的 test-only 观测口。
4. **stale-epoch 响应的注入是否允许 responder 故意签旧 epoch**（B‑3 的取舍）：需在“ADR 0022 不伪造 tag”与“`epoch_stale_drop_count` 可达”之间给出明确裁决。
