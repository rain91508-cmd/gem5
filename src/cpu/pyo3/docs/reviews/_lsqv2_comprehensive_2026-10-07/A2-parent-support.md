# A2 — `LSQv2_LSQParentCL` + `LSQv2_LQSupport` 子块规格评审（Phase 1 分析）

> 评审对象：
> - `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md`（275 行，下称 **parent**）
> - `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LQSupport_SubBlock_Spec.md`（158 行，下称 **LQSupport**）
>
> 权威源：ADR 0043（§1–§19，全文已读）+ plan-set `2026-10-03-plan-set-lsq-v2-refinement.md`（Rev S3）。
> 模板：`_TEMPLATE_CL_Block_Spec.md`（Variant B 子块）。交叉核对：`LSQv2_Block_Spec.md` §2/§3.1/§3.6/§4/§6（仅这些部分）。
> 交叉引用顺序按 `.trae/skills/pyo3-debug/IMPORTANT.md` 执行（IMPORTANT → ADR → 模板 → 评审对象 → Block）。
> 本次为纯分析：**未修改任何被评审文件**，除本文件外未新增仓库文件。基线 `eabc1d9e62`。
> 行号为评审时文件行号；`W4a/W4b/W6a/W6b/W18a/W18b/W19b/W20/W21` 指 parent §1.2b 布线表行。

---

## 1. 裁决覆盖矩阵

判定四态：`已落地` / `部分落地` / `未落地` / `与裁决矛盾`。

| 裁决 ID | 判定 | 锚点（文件 § / 行） | 备注 |
|---|---|---|---|
| §1 cflow 模型 + 操作数集（B-6） | 已落地 | parent W2（:55）、W2a（:56） | `execute_vec_load/store` 全操作数集 + `uop_idx`；`vec_exec_context` 随行 |
| §1 操作数不落 dispatch 记录 | 已落地 | parent W21（:81）、§3.7 #7（:192） | 明确"identity 在表上、values 在端口上" |
| §2 PSQ 空闲表 + dispatch 预留 | 已落地 | parent W1（:54）、§3.1 #2（:112）；LQSupport §1.1a（:41） | `reserve_credits` 在接纳沿；PSQ 侧计数器 |
| §2 masked-off 不分配 / born-`vec_inactive` 作废 | 已落地 | parent W6a（:60，无 `vec_inactive` 残留） | grep 无残留 |
| §2a 排空顺序 + `storesInFlight` 计 cflow | 已落地 | parent W10（:65） | K = `DcacheWritePorts`，计已分配 cflow |
| §3 年龄矩阵归属 VSQ | 已落地 | parent §2 注（:103）；LQSupport §3.5（:113） | 两处均为"跨引用、不拥有"，一致 |
| §4 统一 line+bitmap 键 + intra-uop guard 收窄 | 已落地 | parent W3（:57） | G-5：仅 RAW 查询 P1 |
| §5 ORB 全双向交换 + reader-guard | 已落地 | parent §1.2a reader_guard 行（:37）、§8 g-PE（:264） | PSQ 内部，parent 不持有行 |
| §6 NSQ（vector-only、VSQ 序、STA+STD 同停同升） | 已落地 | parent §3.6（:173–180）、§2 `state_nsq`（:96） | 含 `NSQSize=16` |
| §6a VLQ 每 uop / LRQ 每 cflow / 无 load NSQ | 已落地 | parent W5（:59）、W6a/W6b（:60–61）、§3.6 #1（:175） | VLD-NSQ 撤回已述 |
| §7 单地址条目 + 向量未对齐 raise + UQ 仅标量 | 已落地 | parent §5（:226）、W11（:66） | R4 后 UQ 删除，两 cflow 模型 |
| §7a `nsLsElem`/`psLsElem` 命名 | 已落地 | parent §3.1 #1（:109）、W4（:58） | 见发现 P-06（仅"former =1"引号残留，属 strike note） |
| §8 R1 head-early 每 uop 排空（含 R5 修正三合取） | 已落地 | parent §3.3（:139）、W12（:67）、§0 D1-R2（:16） | 含"executed ∧ PSQ-resident ∧ check-complete" |
| §8 R2/R3 drain-then-trap / post-vstart cancel | 已落地（交叉引用） | parent §8 g-13（:273）、§3.2（:135） | 归属 VSQ head walk，parent 只路由 |
| §8 vstart 三例 | 已落地 | parent §3.2 末（:135） | 指向 Block §0/§6.6 |
| §8 STD 每 uop + 每 cflow `write_data` 路由 | 已落地 | parent W2（:55）、W19b（:77） | `set_store_delivery_done` |
| §9 StoreSet 每 uop LFST + `mark_store_addr_ready` | 已落地 | parent W4（:58）、§8 g-P2（:267） | 每 uop，非每 cflow |
| §10 VSQ-only 占位项（无 PSQ 槽/信用/NSQ/ORB） | 已落地 | parent §3.1 #1b（:110）、§0（:18） | 含 aq-load anchor 共享 rob_idx（C-12） |
| §10 VSQ-id 前沿 + `sq_snap` | 已落地 | parent §3.4（:145–159） | 五条前沿 |
| §10 AMO-DRAIN（AMO+LR+SC，`aq_class`） | 已落地 | parent W18a（:74）、§3.4 drain 行（:150） | `aq_class` 由 dispatch 译码入 pending 表 |
| §10 C-2 RMW hook（Q-5′ 表传 `sq_phys_idx`） | 已落地 | parent W18（:73） | 表归 parent |
| §10 C-6 SC 三合取 / C-7 `sc_eval` armed | 已落地 | parent §3.3（:139） | parent arm、StoreUnit poll |
| §10 C-8 NC/MMIO 故障、C-9 未对齐 raise | 已落地（交叉引用） | parent §1.3（:85，cmd 3 值）；Block §5 | 无 parent 站点 |
| §10 C-10 `atom_w` 命令类 | 已落地 | parent §1.3（:85） | `cmd ∈ {ld, st, atom_w}` |
| §10 squash fan-out 增 LoadUnit/StoreUnit 行 | 已落地 | parent §3.2 行 3b/3c（:124–125） | rsv 清 + kill filter |
| §11 TLBI stale-on-entry + epoch | 已落地 | parent W16（:71）、§3.4 carrier (ii)（:156） | 双载体 |
| §11 违例寄存器 class-pending 位 | 已落地 | parent §3.5（:163–169）、W9（:64） | RAW>RAR、覆盖窗口规则 |
| §11 有址 CBO 为真实 PSQ 条目 | 已落地（交叉引用） | parent §5（:226 邻域）/Block §3.1 | 无 parent 专用行，非缺陷 |
| §11 接纳信用沿 + NSQ slack | 已落地 | parent §3.1 #2（:112）、#3（:114） | 组合读活 `free_credits` |
| §11 cflow Nack 条目驱动重试 | 已落地 | parent W4a（:79） | 与 TLBI stale 同机制 |
| §11 `fu_early_complete` 条目去重补偿 | 已落地 | parent §3.2 末（:135） | `early_fired` 位 |
| §11 信用计量定尺（无指令级 PSQ 约束） | 已落地 | parent §3.6 #4（:178）、§8 g-2/g-3（:256/259） | 值源 Block §2.2 |
| §11 发布表（Q38，含 `rob_head`/`mb_free_count`） | 已落地 | parent §3.4（:145–158） | `st_data_ready_vec` 已 RETIRED（:159） |
| §11 `vec_exec_context` | 已落地 | parent W2a（:56） | |
| §11 每 uop `create_vec_load` | 已落地 | parent W15（:70） | |
| §12 R1 `sq_snap` 含自身预留前取值 | 已落地 | parent W18a（:74）、§3.7 #2（:187） | SQ half 先分配 |
| §12 R2 PSQ 拥有 `PSQCredits`，parent 只读 | 已落地 | parent §2 删除行（:95）、§3.1 #2（:112）、§1.2a（:45）；LQSupport §1.1a（:41）/§5（:133） | 无 parent 镜像 FF |
| §12 R3 LRQ 生成沿分配 + s3 为 fate 边 | 已落地 | parent W6a/W6b（:60–61）；LQSupport §1.1（:32–33）、§3.5（:111） | 见发现 P-11（返回句柄未写入行） |
| §12 R4 retire ≠ free，free 在 fully-drained | 已落地 | parent §3.3/W12（:67）、§3.2 行 8b（:133）、W20（:78） | |
| §13 R5 visibility 为 RAW 注册/释放键 | 已落地 | parent §3.4 visibility 行（:151） | 含 row-6b park 作废 |
| §13 R5 R1 修正（ORB 占用顶住 ROB head） | 已落地 | parent §3.3（:139）、§3.4 retire_ready（:152） | |
| §13 R6 `SEGMENT ∧ nf=0` hard raise | N/A（无站点） | — | VectorLSQ §3.1 |
| §14 G-1 第三个 RAW fire 点（延期 fire） | **部分落地** | parent W4b（:80）+ W4a（:79） | 见发现 P-04：site-3 被 W4a/W4b 双重归属 |
| §14 G-2 cflow beat 第五次冻结端口扩展 | 已落地 | parent §1.3（:85）、§8 g-5（:260） | |
| §14 G-3 `retire_ready` 第四前沿 | 已落地 | parent §3.4（:152） | 含 settled escape |
| §14 G-3 AMENDMENT settled escape | 已落地 | parent §3.4（:152 尾部） | live-only 候选集 |
| §14 G-4 `rar_reg` 删除 / RAR 自持生命周期 | 已落地 | parent W6a（:60）、§8 g-L13（:274） | 见发现 P-08（自述 grep 计数失效） |
| §14 G-5 I16 仅匹配点 | 已落地 | parent W3（:57） | |
| §14 G-6 nuke = squash+refetch | 已落地（交叉引用） | Block §6.4 step 3 | 无 parent 站点 |
| §14 G-7 `tlb_walk_done` 双载体拆分 | 已落地 | parent §3.4 carrier (i)/(ii)（:155–156）、§1.2a（:41–42） | |
| §14 G-8 `C_SMF` = drain ∨ visibility | 已落地（交叉引用） | Block §0 I17 | LRQ 因果行，无 parent 站点 |
| §14 G-9 ORB data-only 信用不新减 | N/A | PSQ | |
| §14 G-10/§15 R1 信用归还由 PSQ 计算、载荷 2 元 | 已落地 | parent §3.2 行 3（:123）、§8 [g-20]（:261）；LQSupport §5（:133） | `redirect_clean(tid, boundary_vsq_id)` |
| §14 G-11 load uop 记录在 `execute_vec_load` accept 释放 | N/A（无站点） | VectorLSQ | |
| §14 G-12 向量排序标记载体 = parent 的 Q-5′ 表 | **部分落地** | parent §3.7（:182–192）、W18a/W18b（:74–75）、§2（:98） | 见发现 P-03：`mb_index` 未进 latch 载荷清单 |
| §14 G-13 跨行高侧 Nack（已被 R4 作废） | 已落地（作废记录） | parent §5（:226） | |
| §14 F1-B 每 (cflow, epoch) 一次，替换旧槽 | 已落地 | parent W4b（:80） | |
| §14 R4 AMENDMENT 环距界 | 已落地（交叉引用） | parent §3.4 各行"re-based by the I19 min-rule" | 主站点在 VSQ/Block |
| §14 R3 AMENDMENT `generation_alloc` 返回 `lrq_idx` | **部分落地** | parent W6a/W6b（:60–61） | 见发现 P-11 |
| §15 R1 PSQ 计算归还（覆盖 G-10 措辞） | 已落地 | parent §3.2 行 3（:123）；LQSupport §5（:133） | |
| §15 R2 零参与 load uop 空完成 | N/A（无站点） | MergeBuffer/VLQ | |
| §15 R3 `DTLBPorts = 7` | 已落地 | parent §1.3（:85）、W4a（:79） | 请求者普查 3+2+1+1 |
| §15 R4 跨行标量 store = 两个普通 cflow，UQ 删除 | 已落地 | parent §5（:226）、W11（:66）、§3.1 #1（:109） | `nsLsElem = 2` 已落地 |
| §15 R5 G-11 作用域 | N/A（无站点） | VectorLSQ/LoadUnit | |
| §16 g-P5 `W20 uop_drained` | 已落地 | parent W20（:78）、§8（:263） | 事件边 |
| §16 g-1 / g-P6 节拍对（`FlowIssueRate=1`、`alloc_width=MaxFlowNum`） | 已落地 | parent W6a（:60）、§8（:272）；LQSupport §1.1（:33）、§3.5（:111）、§8（:154） | 两文件措辞一致 |
| §16 g-15 element→cflow 图构建者 | N/A（无站点） | Block §4 行 13 / StoreUnit | |
| §16 g-16 `W4a` 条目驱动 `translate_req` 重发 | 已落地 | parent W4a（:79） | |
| §16 g-PE reader-guard 为 PSQ 内部 | 已落地 | parent §1.2a（:37）、§8（:264） | 明确"非前沿形信号" |
| §16 g-L15 `mb_index`/`lq_idx` 随 `execute_vec_load` | **部分落地** | parent W21（:81）、§2（:98） | 同 P-03：latch 站点未列 `mb_index` |
| §16 g-cc-split 两个普通 tag，`DTLBPorts=7` 保持 | 已落地 | parent §1.3（:85）、§8（:275） | |
| §16 g-V6 低于 vstart 重发跳过写值 | N/A（无站点） | LoadUnit/MergeBuffer | |
| §16 g-L11 第五前沿 `data_ready` | 已落地 | parent §3.4（:153）、§1.2a（:38）、§6（:241）、§8（:269） | 五前沿计数已改正 |
| §17 g-2/g-3/g-V3/g-4/S1a 定尺 | 已落地 | parent §8（:256/259/275） | 值源 Block §2.2 |
| §17 g-22 StoreSet 定尺 | N/A（无站点） | Block §2.2 / StoreSetCL | |
| §17 g-11 `sc_released`/`non_spec_release` 全退役 | 已落地 | parent §3.3（:139）、§8（:257） | |
| §17 g-13 VSQ head walk 拥有 R2/R3 | 已落地（交叉引用） | parent §8（:273） | |
| §17 g-17/g-19b/g-L13 | 已落地（交叉引用） | parent §8（:274–275） | |
| §17 g-V4 `set_store_delivery_done` | 已落地 | parent W19b（:77）、§8（:271） | |
| §17 g-V5 操作数元组落在 Q-5′ 表 | 已落地 | parent W21（:81）、§3.7 #7（:192）、§8（:268） | 含边界声明 |
| §17 g-P4 `tlb_walk_done` = epoch LEVEL | 已落地 | parent §3.4 carrier (ii)（:156）、§8（:258） | |
| §17 g-P7 `free_store(tid, vsq_id)` = 行 8b | 已落地 | parent §3.2 行 8b（:133） | |
| §17 g-P2 重命名获批 | 已落地 | parent W4（:58）、§8（:267） | |
| §17 g-L14/g-L12/g-V7…g-V10/g-P9 | N/A（无站点） | LRQ/MergeBuffer/Block | |
| §17 g-frag1 / g-21 / g-testplan | 已落地（登记） | parent §8（:275） | g-21 范围声明为五前沿 |
| §18 g-9 向量 LFST CSR（`slvpredctl` bit 9） | N/A（无站点） | StoreSetCL/Block | |
| §18 `accept_vec_uop` 命名约定 | **部分落地** | parent W1（:54） | 见发现 P-10 |
| §18 g-store-pc-carrier（PSQ 侧呈 `vsq_id`） | N/A（无站点） | PSQ/StoreSetCL | |
| **§19 g-7 `bc_free_sq_entries = min(VSQ-free, floor(free_credits/2))`** | **部分落地** | parent §3.4（:143）、§8（:254） vs §2（:94） | 见发现 P-02：§2 仍称"未裁决"，且该 FF 已成孤儿 |
| **§19 g-10 `barrier_processed` 置位者 = ROB-head walk** | **部分落地** | parent §8（:255） vs §3.3（:139）、§6（:245） | 见发现 **P-01（B 级）** |

**汇总：** 核对 92 条裁决/子项 → **已落地 83**（其中 10 条为"本文件无站点、交叉引用"的 N/A 型已闭环）、**部分落地 5**（§19 g-7、§19 g-10、§14 R3 AMENDMENT、§14 G-1 site-3 归属、§14 G-12/g-L15 `mb_index`）、**未落地 0**、**与裁决矛盾 0**。

---

## 2. 发现清单

级别：**B** = 会导出错误实现；**M** = 会误导（实现者需跨节仲裁才能做对）；**m** = 表述瑕疵。

### 2.1 `LSQv2_LSQParentCL_SubBlock_Spec.md`

---

**[B] parent §3.3 / 行 139（并见 §6 行 245）— g-10 的置位者仍未落到正文：正文仍读作"按 rob_idx 路由到占位项"，未点名 ROB-head walk，也未禁止 CAM/映射表**

> `nonSpecInstReady(rob_idx)` routes to the VSQ placeholder entry that carries that `rob_idx` (an aq-load anchor shares the load's rob_idx — C-12): it sets `barrier_processed` (the release — **[g-10:** ADR 0043 names the flag and its six companions but not this setter's exact form; the parent/VSQ own it, this routing is the Block §6.5 reading])

**为什么错：** ADR §19 g-10 已裁定——置位者必须是 parent 现有的 rob-keyed ROB-head walk，占位项自带的 `rob_idx` 只是**匹配键**，且**不得出现 CAM、`rob_idx→vsq_id` 映射表或新状态**。§3.3 的正文（实现者读的地方）同时缺三件事：(i) 未说置位发生在 ROB-head walk 走到该条目时；(ii) 未写 `set_barrier_processed(tid, vsq_id)` 这一次调用；(iii) 内联 `[g-10:` 仍标"ADR 未裁决形式"（ADR §19 已裁决）。"routes to the VSQ placeholder entry that carries that rob_idx" 的字面读法就是一次按 `rob_idx` 的内容检索，正是 ADR 禁止的形态；§6 的 `test_placeholder_routing.py`（行 245）沿用同一措辞，测试也钉不住 walk。§8 行 255 写对了，但 §8 是 Open Items（读者会当作历史记录，且此处标了 CLOSED）。这正好是本轮点名的事故类别。

**纠正方向：** 在 §3.3 把这段改写为"ROB-head walk（即 `commit_stores` 的 rob-keyed 每 uop head walk，见 W12）在程序序访问到某占位项、其携带的 anchor `rob_idx` 与 `nonSpecInstReady` 给出的 `rob_idx` 相等、且该 rob entry 的 `nonSpecInstReady` 成立时，walk 自身发射 `set_barrier_processed(tid, vsq_id)`"；并加一句"该解析完全由 walk 的访问序与条目自带 `rob_idx` 提供——无 CAM、无 `rob_idx→vsq_id` 映射表、无新增 parent 状态"（与 §2 现有"v1 `nonSpecInstReady` analog — no new mechanism"呼应）。同步把 §3.3 的内联标记改为 `[g-10 — CLOSED: RULED by ADR §19]`，并让 §6 行 245 断言 walk 发射而非"路由命中"。

---

**[M] parent §2 / 行 94 — `state_free_sq` 行仍称 g-7"未裁决/未发明"，与 §3.4、§8 的 RULED 直接冲突；且该 FF 在 g-7 落地后已无任何消费者**

> `state_free_lq[tid]` / `state_free_sq[tid]` | FF int | latched per-cycle snapshots of child free counts (read in `@update_once` for the backward bus — last cycle's committed values, correct for a backward bus by construction). **`state_free_sq` semantics under credit metering: [g-7]** — ADR 0043 §11 rules the internal admission conjunction (§3.1 #2) but is **silent on what the backward-bus count publishes** (VSQ-free alone? credits? a "largest admissible" figure?). Flagged, not invented; the v1 min(VSQ-virtual, PSQ-physical) form is struck …

**为什么错：** 三处互斥。§3.4 行 143 已发布 `min(VSQ-free, floor(free_credits / 2))`（标 RULED, ADR §19 g-7），§8 行 254 已 CLOSED 并给出 `/2` 理由与 `== 0 ⟺ rdy()` 契约，而 §2 的**状态表**（实现者列 FF 的地方）仍说"ADR 对此沉默、Flagged, not invented"。后果有二：(a) 读者可能在 §2 与 §3.4 之间做错选择；(b) 更实际的是——g-7 的公式用的是**活值**（VSQ-free、`free_credits` 组合读），`state_free_sq` 因此在全文只剩声明、零消费者（`grep state_free_sq` = 1，仅本行），成为孤儿 FF；反过来，若实现者按 §2 的"backward bus 用锁存快照"对称性把 sq 也算成锁存值，则 `== 0 ⟺ rdy()` 边界契约会漂一个周期（§4.3 行 213 明说 committed at N 到 N+1 才可见）。§3.4 自己也没写清 sq 用的是活读还是 `state_free_sq` 锁存（lq 侧明确用 `state_free_lq`）。

**纠正方向：** 二选一并写死：(1) 保留 g-7 的活值读 → 删除 `state_free_sq` 行（或改为"已退役：bc_free_sq_entries 由活值组合计算"，并在 §3.4 显式写"与 `bc_free_lq_entries` 不同，sq 侧不做锁存，因为它必须满足 `==0 ⟺ rdy()` 的同拍契约"）；(2) 若坚持锁存 → §3.4/§8 必须改写契约（"N+1 可见"）并放松 `== 0 ⟺ rdy()` 为"至多差一拍"，但 ADR §19 的契约是同拍的，故推荐 (1)。

---

**[M] parent W18a / 行 74 与 §3.7 #1 / 行 186 — `mb_index` 未进入 latch 载荷清单，而三处要求它**

> **W18a** … the parent writes the record `{lq_idx, rob_idx, uop_idx, sq_snap, ss_dep{valid, sq_idx, strict}, aq_class, strictly_ordered, pc, is_vector_uop, amo_sq_phys_idx, sc_rec_ref}` (§2 `state_pending_lq`).
> §3.7 #1 — Fields: `{valid, lq_idx, rob_idx, uop_idx, sq_snap, ss_dep{valid, sq_idx, strict}, aq_class, strictly_ordered, pc, is_vector_uop, amo_sq_phys_idx, sc_rec_ref}`.

**为什么错：** `mb_index` 在 §2 行 98 被声明为记录字段（且说明了它是 `g-L15` echo 的 latch 源），§3.7 #7 行 192 与 §6 行 244 都要求"dispatch 沿 latch `mb_index` echo"，但**两处载荷/字段清单都漏了它**。W18a 是布线表里唯一定义"latch 什么"的地方，实现者照此建记录就会缺 `mb_index`，`execute_vec_load` 的 `mb_index` echo 与 LRQ 条目 `mb_link` 无源。§2 与 W18a/§3.7#1 因此自相矛盾（声明了却没 latch 站点）。

**纠正方向：** 在 W18a 载荷清单与 §3.7 #1 字段清单补 `mb_index`，并注明其来源（dispatch `alloc_slot`，与 Block §3.6 `vec_exec_context` 的"一数据两消费者"同源）；在 §6 加一条负向断言：记录里没有 `mb_index` 即失败。

---

**[M] parent W4a / 行 79 与 W4b / 行 80 — site-3（PSQ §3.9 延期 RAW fire）被两行同时声称归属**

> **W4a** … **This row also carries the formal attribution of the PSQ's TWO RAW fires** — site 2 (at promotion, PSQ §3.6) and site 3 (the §3.9 G-1 deferred fire) — which go out on the same RAW interface W4 names …
> **W4b** | **PSQ §3.9 deferred fire → RAW** (the third `store_addr_writeback` fire site) | … **Distinct from W4** (the StoreUnit's STA-s1 site) **and from W4a** (the TLB re-issue): this is the **RAW re-query after the new address lands**.

**为什么错：** W4b 的存在理由（§8 行 270 自述）就是"PSQ §3.9 与 RAW §3.3 都引用 `W4a`，而 W4a 的**主题**是 TLB 重发"；但 W4a 的行内文本并未随 W4b 的加入回填——它仍宣称自己承载 site 2 **与 site 3**。于是同一个边有两行自称归属，读者（和未来的 W-row census 测试）无法判断该引哪一行；§8 行 270 的解释（"端口归属归 g-16，边归 W4b"）只写在 §8，正文两行都没有前向指针。

**纠正方向：** 把 W4a 的该从句收窄为"承载 PSQ 两个 fire 点所走的 **RAW 端口归属**（g-V4-adjacent），其中 site 3 的边本身见 **W4b**"，并在 W4b 反向注明"端口归属沿用 W4/W4a 的同一 RAW 接口"。让 §6 的 `test_wrow_census.py` 断言"site-3 的边只被 W4b 命名一次"。

---

**[M] parent §3.1 #2 / 行 112 与 §3.6 / 行 173–177 — 新派发向量 store 与 NSQ 队头 parked uop 争用同一批 credit，无优先级/公平性规则**

> **store uop:** `VSQ-free ∧ (free_credits ≥ nsLsElem ∨ NSQ-slot-free)` … On credit shortfall the uop's STA/STD halves **park in the NSQ together** (§3.6).
> 2. **Promotion is in VSQ order** — only when the counter covers the HEAD uop's `nsLsElem` …

**为什么错：** 接纳合取只看 VSQ 与 credit/NSQ 空位，**不看 NSQ 是否已有更早的 parked uop**。于是：一个 parked（更老的）uop 在等 credit，同时更新的向量 store uop 只要自己 credit 够就被接纳并取走 credit（ADR §6 的回压 slogam 只会因 NSQ **满** 而停，NSQ **非空** 不停）。§3.6 #2 又要求"promotion 只在 VSQ 序的队头 uop 满足时进行"——两者在同一拍都能成立（ admit 一个 younger uop ／ promote 队头），但没有仲裁/优先级，也没有"NSQ 非空时新派发不得抢先"的守卫。在 younger 向量 store 持续到达的情形下，队头 parked uop 可能被无限推迟（livelock），而 §3.6 #6 只把 liveness 寄托在 head 排空释放 credit 上，没覆盖"释放出来的 credit 被 younger 抢走"。

**纠正方向：** 这是 ADR 未覆盖的缺口（见 §3 待裁决）：二选一——(a) 加一条守卫"NSQ 非空 ⇒ 新向量 store 派发 stall（credit 优先服务 VSQ 序的队头）"，并把 §3.6 #3 的回压改写成 `VSQ-full ∨ NSQ-nonempty ∨ (credits < nsLsElem ∧ NSQ-full)`；(b) 明确记录"接受这种不公平，liveness 由 head 排空保证"，并给出为什么不会真饥饿的论证。无论哪种都要在 §3.1 #2/§3.6 #2/#3 三处一致表述，并在 `test_nsq_park_promote.py` 加一条 starvation 场景。

---

**[M] parent §3.3 / 行 139 — `seqnum` 被写成功能语义上的"权威键"，与 set-wide 的 seqnum 禁令表述相冲突**

> `commit_loads` → VLQ `pop_by_retire_pos(tid, retire_pos)` (ADR 0010; **advisory watermark** — the authoritative key is `youngest_seqnum` ≡ youngest `rob_idx`, Q-6; …

**为什么错：** Block §3.1 的 seqnum 禁令要求"键只能是 rob_idx / lq_idx / sq_phys_idx / (cluster_id, iq_local_id) / tid；`seqnum` 只是冻结签名透传，绝不能出现在功能语义里，除非明确标注为非功能上下文"。此行把 `youngest_seqnum` 称为"the authoritative key"，未标注"冻结签名透传/非功能"。虽然紧随其后写了 `≡ youngest rob_idx`，但"权威键"这一主语仍是 seqnum，实现者可能真的去比 seqnum。（Block §3.1 note 与 §6.1 step 6 是同一措辞，属 set-wide 问题，需一起改。）

**纠正方向：** 改为"the authoritative key is the youngest `rob_idx` (the port's `youngest_seqnum` argument is a frozen-signature pass-through — Q-6 §8.2 ban)"，并让 §7 sweep 的 grep 规则把此类"≡ rob_idx"形式的出现也纳入"必须带非功能标注"的检查。

---

**[M] parent §7 v1 Delta / 行 250 — v1 Delta 混入按 pass 组织的变更史**

> … **Gate-A/B/C fix pass (this wave, on ADR 0043 §12 R1–R4 + the two Gate-2 reviews):** … **Closure-review pass (ADR 0043 §14 G-1…G-13):** … **Wave-2 review pass (the ADR §15 rulings + the P-family review; this pass — spec-fix implementer, family P):** … **Grill pass (ADR §16/§17 — this pass, family P):** … **New this pass (…)**

**为什么错：** 模板与质量清单要求"no change-history narrative"，§9.3/§7 只记录**差异**（v1 接口 → v2 处置），作废处留一行 supersession note 即可。此处把整份文件的修改过程（四个 pass、每个 pass 改了哪些行、"this pass"、"the earlier 21:37 partial edit"）写成了时间线，近 5 KB，几乎占满该节。后果：(a) 读者分不清哪句是现行规范、哪句是历史；(b) 与 §8 Open Items 的内容大面积重复（同一批 g-* 在 §7 与 §8 各写一遍）；(c) 后续 pass 还会继续追加，节会无限膨胀。

**纠正方向：** 把 §7 压成一张"v1 接口/机制 → v2 处置（unchanged/renamed/split/deleted）"表 + 一行 supersession note；把 pass 级记录整体移出（fixlog/ADR 是它的正确归处，本文件只留指向）。§8 同理：已 CLOSED 的条目可压缩为一行 tombstone + 结论，长论证留在 ADR。

---

**[m] parent §8 / 行 274 — 关于 `rar_reg` 的自述 grep 计数与引用串均已失效**

> `grep rar_reg` in this file = **1**, and that one occurrence is a **quoted ABSENCE** in the W6a payload list ("`rar_reg = None` at birth") …

**为什么错：** 实测 `grep -o rar_reg` = **4**（W6a 行 60 一处 + 本行三处）。且本行引用的字符串 "`rar_reg = None` at birth" 在 W6a 并不存在——W6a 的实际写法是 "**no `rar_reg`: DELETED by ADR §17 `g-L13`**"。即：这条"自检"既数错又引错，下一位做 sweep 的人会按错误的期望值判断。（结论本身正确：无残留字段。）

**纠正方向：** 改为"W6a 载荷中唯一的功能性出现是一处显式排除说明（'no `rar_reg`'），其余均为本文件的 strike/登记文本；任何 payload 不得再加该字段"，并删掉具体计数（计数会随编辑失效，改为断言"live normative use = 0"）。

---

**[m] parent §2 / 行 92 — `state_recovery_deadline[tid]` 声明后无任何消费者**

> `state_recovery_deadline[tid]` | FF int | cycles remaining in the current recovery phase (≤ 4)

**为什么错：** 全文仅此一处出现。§4.2 行 209 描述恢复 FSM 时只说"each step one CL cycle"、"≤ 3 (LQ) / ≤ 4 (SQ)"，从未读写该计数器（也没说它如何递减、到 0 做什么）。属"声明但未被任何功能逻辑使用"的状态（模板 Checklist #3 的双向检查）。

**纠正方向：** 要么在 §4.2 补上它的递减/到期语义与退出条件（并说明它与"每步一拍"的关系），要么从 §2 删除（FSM 的步数由 §4.2 的阶段序列表达即可）。

---

**[m] parent §1.1 / 行 29 与 §1.3 / 行 85 — Block §3.1 声明的两个外部面在 parent 没有对应行**

> §1.1: All external ports are the Block §3.1 table verbatim (frozen + E1–E4 fields) — **this section does not restate their signatures** …

**为什么错：** parent 自称"owns **every** external port of Block spec §3"，但：(a) Block §3.1 的输入 `dcache_va_probe_resp`（`VAProbeResp(tag, hit, data)`）在 parent 全文 0 命中——W11 行 66 只路由 `LoadDCacheResp`/`StoreDCacheResp`；(b) Block §3.1 的"Status reads"组合输出组（`free_lq_entries[tid]`、`free_sq_entries[tid]`、`has_stores_to_wb[tid]`、`update_next_cycle`）在 §1.3 的输出清单里没有对应项，只有 `bc_iew_has_stores_to_wb` 与行 143 里的 `update_next_cycle` 一句话。按模板"每个边界 wire 出现且仅出现一次；仅作完整性保留的要显式标注"的要求，这是缺口。

**纠正方向：** 在 §1.1 补 `dcache_va_probe_resp` 的路由行（或显式标注"completeness; unused in this configuration"），并在 §1.3 末尾加一行 Status-reads 组（`free_lq_entries/free_sq_entries/has_stores_to_wb` 由 §3.4 的聚合给出、`update_next_cycle` = PSQ head popped）。

---

**[m] parent W1 / 行 54 — 路由名与被调用方本地端口名的差异在本文件未说明**

> W1 | Dispatch router → VLQ / VSQ / VectorLSQ / StoreSetCL / NSQ | `enq_alloc(uop)` …

**为什么错：** ADR §18 的第二条裁决把这件事定为**约定**："结构的本地端口名与 parent W-row 的路由名属于不同命名空间，无需一致"，并要求"把它写成约定而非局部旁注"。W1 把扇出到 VectorLSQ 的调用写成 `enq_alloc(uop)`，而 VectorLSQ 的本地端口是 `accept_vec_uop`；本文件既没有出现 `accept_vec_uop`，也没有那句约定，实现者会在两个名字之间找不到的映射。

**纠正方向：** 在 W1（或 §1.2b 的表前说明）加一句约定："W-row 命名的是**路由**；各 child 的本地端口名可能不同（如 VectorLSQ 的 `accept_vec_uop` 即本行 `enq_alloc(uop)` 的 VectorLSQ 分支），两者无需一致，也不得据此处反向重命名 child 端口。"

---

**[m] parent W6a / 行 60 与 W6b / 行 61 — R3 AMENDMENT 的返回句柄未体现在载荷列**

> W6a … **`generation_alloc`** — ADR 0043 §12 **R3's BIRTH EDGE** … Payload: the cflow + its generation-time fields (`uop`, `resolved_addr` = VA + line PA + bank_map, `mb_link`, per-cause initial `blocking` — **no `rar_reg`** …)
> W6b … `enqueue(cflow, cause, …)` … (cause/`block_ref` rewrite, `sched_index` reuse — never a second slot)

**为什么错：** ADR §14 的 R3 AMENDMENT 明确规定：`generation_alloc` **按 cflow 返回分配到的 `lrq_idx`**（组合、ADR 0024 D1 形），LoadUnit 把它 latch 进 `lrq_entry_id`，s3 fate 边再把它带回来。parent 的两行都只列了"去程"载荷，没有"回程句柄"；`lrq_entry_id` 在全文 0 命中。虽然 ADR 把主站点指派给 LRQ §1.1/§2 + LoadUnit §1.2/§2，但 W6a/W6b 是本文件对这两条边的唯一描述，缺了回程会使"谁持有句柄"在布线层不可见。

**纠正方向：** 在 W6a 载荷列补"（返回：每 cflow 的 `lrq_idx`，ADR §14 R3 AMENDMENT）"，W6b 补"（fate 边携带该 `lrq_idx`）"，并在 §6 `test_w6_generation_edge.py` 加一条"完成/回放的 fate 边必须能指名条目"的断言。

---

**[m] parent §3.3 / 行 139 — ROB-head walk 的每拍边界与停止条件未写明（HW 友好性，且 g-10 依赖它）**

**为什么错：** §3.3 只说"VSQ retire walk（rob-keyed; R1's per-uop head walk）"，未给：每拍处理条目数上界、walk 的起止（ROB head → 第一个未就绪条目 / tail）、以及如何恢复（多拍 walk 的驻留状态）。模板 Checklist #4 要求"每个 §3 功能写调用者、触发事件、每拍宽度上界、多拍 walk 的恢复点"；§4.2 也只给了恢复 FSM 的 3/4 拍，没给 walk 的带宽。g-10 的解析又寄居在这条 walk 上——walk 若停在第一个未就绪条目之前，占位项可能永远走不到，是 g-10 能否成立的隐含前提。

**纠正方向：** 在 §3.3 加一句 walk 规约："从 VSQ head（由 `commit_stores` 的 rob_idx 边界给出）起，每拍推进至多 `StoreInsertPorts`（或明确的常数）个条目，遇到第一个未通过 R1 三合取的条目即停；范围受 head→tail 限制，故有界；无需跨拍驻留状态（下一拍从新的 head 重新起走）。"并说明 `nonSpecInstReady` 的占位项必位于该有界区间内（它在 head 才可能收到该信号）。

---

**[m] parent §8 / 行 254 — "RULED by ADR §18-era §19" 措辞**

**为什么错：** "§18-era §19"不是 ADR 的章节名（ADR §18 是"三条收尾裁决"，§19 是"两条最终裁决"），会让读者去找一个不存在的 "ADR §18-era" 引文。

**纠正方向：** 改为"**RULED by ADR 0043 §19（`g-7`）**"，与 §3.4 行 143 的引用一致。

---

### 2.2 `LSQv2_LQSupport_SubBlock_Spec.md`

---

**[M] LQSupport §1.1a / 行 41 与 §6 / 行 145 — 同一处"H25 修补"在两处写成两条不同的不变量（容量式 vs 动态式）**

> §1.1a: the relation must be stated against **BOTH** instances: **`credits ≤ psq_free_list.size + orb_free_list.size`** (H25/PT-H25 FIX — the earlier wording `credits ≤ free_list.size` was **false at reset for either single instance** …)
> §6: the credit counter (PSQ-owned, read by the parent — R2) and the free lists never disagree on capacity — **assert `credits ≤ psq_free_list.free_entries + orb_free_list.free_entries` after every event (H25: the assertion must ACCUMULATE both instances; read against either one alone it fails at reset, since `PSQSize + ORBSize > PSQSize`)**

**为什么错：** 两条不是同一条断言。`.size` 是**容量**（常量 `PSQSize + ORBSize`），该式恒真（credits 初值就等于它），作为运行期不变量**永远不会失败**，测试写成它等于没测；`.free_entries` 是**当前空闲条目数**，才是真正随事件动态变化、能抓住信用泄漏/重复归还的那一条。而 §6 却把 `.free_entries` 版说成是 H25 修补的同一产物，且它给的失效理由（"读单个实例在 reset 时失败，因为 `PSQSize+ORBSize > PSQSize`"）在 `.free_entries` 语义下并不成立（reset 时两实例空闲条目之和 = `PSQSize + ORBSize`，等于 credits，不会失败）。两处自相矛盾，实现者任选其一都会写错测试。

**纠正方向：** 拆成两条并各自定义：(1) 静态容量界 `credits ≤ PSQSize + ORBSize`（恒真，作为 assert 的 sanity 上界，说明它不具鉴别力）；(2) 动态不变量 `credits ≤ psq_free_list.free_entries + orb_free_list.free_entries`（真正的守恒式，并给出推导：未 STA 的 uop 仍占着它整份 `nsLsElem`，已 STA 的每分配一个条目就少一个空闲——故 credits ≤ 空闲条目），且必须说明为什么"两者之和"这一形式必要（示例：reset 时信用 80 对单实例空闲 64 会失败）。让 §6 的测试断 (2)，并在 §1.1a 用同一符号。

---

**[m] LQSupport §8 / 行 158 — `[g-P1]` 仍标"Flagged, not resolved"，但正文已给出同一结论**

> **[g-P1 (ORB linked-list primitive boundary):** … This lib's obligation is only the free-list primitive; if the implementer factors an ORB list primitive out of the PSQ, it moves here without an ADR (Block §3.6 free-interface rule). **Flagged, not resolved** — stated identically at §1.1a.]

**为什么错：** §1.1a 与 §5 已经把边界说死了（ADR §5 称 ORB 是 PSQ 内部；Wave-1 审计把 ORB 的家安在 PSQ §3.6；本库只提供 free-list 原语），且 ADR §19 结尾声称"zero open flags"。于是本文件在 §8 留了一个"未决 flag"，读者（以及跨文件 flag 索引）会以为还有未裁决项，而它的内容其实已经自洽地回答了。"Flagged, not resolved" 与 §1.1a/§5 的确定性表述并列，是自相矛盾。

**纠正方向：** 把 g-P1 改为 tombstone：结论 = "本库只提供 slot-id 原语；ORB 的链表/年龄序管理属 PSQ（若将来抽出原语，按 Block §3.6 free-interface 规则无 ADR 迁入本库）"，状态 = 已解答（非 ADR 裁决，而是归属声明）；或明确把它登记进 ADR 的 flag 索引再保持开放。两种都要在 §1.1a/§5/§8 三处写成同一状态。

---

**[m] LQSupport §1.1 / 行 32 — `free width = 4 (XS)` 未对 PSQ/ORB 实例做推导，与按消费者推导的 alloc width 不对称**

> **Alloc width** per consumer: RAR = `LoadPorts`, RAW = `LoadPorts`; LRQ = **`MaxFlowNum`** …; PSQ = **`MaxFlowNum`-derived** (STA-time cflow allocation: one `write_addr` call carries **one uop's whole cflow set**, `psLsElem ≤ MaxFlowNum` …); **free width** = 4 (XS).

**为什么错：** 分配宽度是"按消费者推导"的（PSQ/LRQ 到 `MaxFlowNum`），释放宽度却只有一个 XS 遗留常数 4，且没有任何推导或例外说明。后果：一个最大 uop（`psLsElem = MaxFlowNum = 16`）的排空释放需要 ≥4 拍才能把条目还回空闲表，而信用归还是按条目 `+1` 的（parent §3.2 行 3），二者节拍差没有说明；也没说 PSQ/ORB 实例是否可以取更宽的 `free width`。读者无法判断 4 是硬约束还是 XS 遗留。

**纠正方向：** 把 `free width` 也做成按实例声明（RAR/RAW/LRQ = 4（XS 遗留）；PSQ/ORB = 同上或按 `MaxFlowNum` 推导，并说明选择理由），并补一句时序后果："一个最大 uop 的条目跨越 ⌈psLsElem/free_width⌉ 拍回到空闲表，期间信用同样按条目逐个归还——这是吞吐而非正确性问题（信用守恒由 parent §3.2 行 3 的 PSQ 计算保证）。"

---

**[m] LQSupport §7 v1 Delta / 行 150 — 同样混入 pass 变更史**

> **Gate 2 (ADR 0043):** … **Gate-A/B/C fix pass:** … **Wave-2 review pass (ADR §15 + the P-family review):** …

**为什么错：** 与 parent §7 同类：模板要求 §7 只记差异、不留变更史。此处以 pass 为主语组织（"Gate-A/B/C fix pass"、"Wave-2 review pass"），且与 §8 的条目重复叙述同一批修补（H25/LOD-1/M6）。

**纠正方向：** 压成"v1 → v2 处置表"（v1 线性扫描被 RAR/RAW/PSQ 的注册式取代；新增 PSQ/ORB free-list 消费者；`ByteMaskW` → `BytePresentW` 一行 supersession note），pass 级记录移出本文件。

---

**[m] LQSupport §1.1 / 行 32–33 — "LOD-1 RECONCILED" 的旧措辞与已 RULED 的状态并存于同一行**

> LRQ = **`MaxFlowNum`** (LOD-1 RECONCILED, and **the width is now RULED, not reconciled — ADR §16 `g-1`/`g-P6`**, see below …

**为什么错：** 同一单元格里先说 "RECONCILED"（临时调和），又说"now RULED, not reconciled"，并指向下方另一段；两个状态词并列会让人怀疑是否已定案（尤其跨文件索引若只抓到 "reconciled"）。§3.5 行 111 亦保留"LOD-1"字样而 §8 行 154 已 tombstone。

**纠正方向：** 把单元格改为单一状态："LRQ = `MaxFlowNum`（**RULED** — ADR §16 `g-1`/`g-P6`；原 LOD-1 临时调和已由该裁决取代，见 §8 的 tombstone）"，并从 §3.5 移除独立的 "LOD-1" 标签，只留裁决引用。

---

**[m] LQSupport §3.5 / 行 111 — 未说明一次 `do_allocate(k)` 如何取得 k 个句柄（与 R3 AMENDMENT 的返回句柄衔接）**

> the **LRQ** allocates at the **generation** edge in one atomic combined `do_allocate(k)` (k = the cflows generated this cycle …) gated by `free_count ≥ k`

**为什么错：** §1.1 只给了 `allocate_slot(offset) → entry_id`（单个、按 offset），而生成沿需要**一次**拿到 k 个 `lrq_idx` 并把它们返回给调用方（ADR §14 R3 AMENDMENT）。本文件没写"k 个句柄由 `allocate_slot(0..k-1)` 在同拍组合取得"，也没写 `do_allocate` 是否返回句柄。调用方（LRQ `generation_alloc`）的返回契约在本库看不到落点。

**纠正方向：** 在 §1.1 或 §3.5 加一句："同拍的 k 个句柄由 `allocate_slot(offset)` 在 `offset = 0..k-1` 上组合取得（`do_allocate(k)` 只推进 head）；`k ≤ alloc_width` 保证这 k 个 offset 都在空闲窗口内。"并注明这正是 R3 AMENDMENT 要求 `generation_alloc` 返回的 k 个 `lrq_idx`。

---

**[m] LQSupport §1.2 / 行 53 — 全阵列组合扫描的规模说明不完整**

> the CL model scans the whole array per query — the port numbers are recorded because the write-delay and the RAR initial-value fold depend on the timing, not because of arbitration.

**为什么错：** 这是"超宽/全阵列组合扫描"的显式声明，方向正确（CL 模型、只建模延迟与匹配语义，§5 记了无 banked write port），但没给最大配置下的规模（`RAWSize`/`RARSize` × 并行 query 数、每次 query 1 拍内扫完的可行性）与"硬件等价物是 numWBank 分组"的指向，只在 §5 一句带过。HW 友好性检查要求"no unbounded loops / widths explicit / banking feasible for the largest parameterization"。

**纠正方向：** 在 §1.2 或 §5 补一行规模说明：最大配置（`RARSize`/`RAWSize` = 96/56，每类 query 1 次/拍）下的扫描规模、以及它对应的硬件形态（XS `numWBank=8` 分组并行，CL 不建模）。

---

### 2.3 两份文件之间 / 与 Block 之间的交叉问题

---

**[m] 两份文件 — 术语自包含不足：`cflow` / `ORB` / `VSQ id` / `nsLsElem` 无定义也无指向**

**为什么错：** parent 通篇使用 `cflow`（W3/W6a/W10/W11…）、`ORB`（§1.2a、§2 注、§3.4）而无一处定义或"定义见 X §0"的指针——最近的一次说明是 §0 V10 行 19 的"parent 看不到 flows **或 cflows**（cflow 计算属 VectorLSQ/STA-LDU）"，这是**排除**而非定义；`ORB` 则完全没有出现任何解释性文字（它是"PSQ 的智能扩展"，定义只在 Block §0/PSQ）。LQSupport 同样以 `cflow` 为行 33/111 的推理单位，而其 §0 只有"Inherited Frozen Decisions"、没有概念表（模板对 v2 spec 要求 §0 含概念表 + 不变量，或显式"继承引用"）。parent 序言自称"Self-contained: this spec + Block §3 define the whole external surface"——这只覆盖外部面，不含语义术语。

**纠正方向：** 两份文件各加一个最小 §0 概念行（`cflow` = 按 64 B line 成员聚合的一拍一 beat 的访问单位；`ORB` = PSQ 的智能扩展，无 D-Cache 接口，定义在 Block §0/PSQ §3.6；`VSQ id` = 商店侧年龄键，定义见 Block §0/VSQ），或至少在首次出现处加"定义见 Block §0"的显式指针。

---

**[m] parent ↔ LQSupport 接口闭合性 — 结论：闭合，但有一处未闭合的派生关系**

逐字段核对结果：LQSupport 是纯响应式（§1.4 CallerIfcCL = None），parent 不直接调用它（消费者是 RAR/RAW/LRQ/PSQ/ORB，都是 child），故两者只有**一条**直接契约接触：parent W6a 行 60 引 "LQSupport §1.1" 的 LRQ FreeList `alloc_width = MaxFlowNum`。方向（parent 描述、LRQ 例化）、宽度（`MaxFlowNum`）、时序（`free_count ≥ k` 的精确组合式、非 prealloc 形式）、valid/ready 语义（生成侧背压、generator hold、无半入驻条目）**四者完全一致**，与 LQSupport §1.1 行 32–33、§3.5 行 111、§8 行 154 三处措辞逐字对齐。唯一未闭合的是上面 LQSupport 的 "k 个句柄如何取得"（见 2.2 末条），它同时是 parent W6a 的回程缺口（见 2.1 的 R3 AMENDMENT 条）。另注：文件名核对无误——LQSupport 行 4 引用的 LRQ 规格是 `LSQv2_LoadQueueReplay_...`（QueueReplay，非 ReplayQueue），与 Block §4 行 8 一致。

---

**[m] parent §1.1 与 Block §3.1 — "verbatim" 绑定的代价**

parent §1.1 行 25/29 声明外部端口"就是 Block §3.1 表、不重述签名"。方向上可接受（避免双份真相），但配合"self-contained"序言会让实现者必须在两文件间来回；且当 Block §3.1 缺行时（如 `snoop_inv` 在 Block §3.1 表里没有独立行，只出现在 `snoop_resp` 的描述与 §3.2 E1），parent 侧就更无从核对。Block §3.1 行 269 自己也承认 `translate_result` 曾长期缺行（H11/PT-H11）——这类缺行对 parent 是静默风险。

**纠正方向：** 在 parent §1.1 加一句"若 Block §3.1 增/删行，本文件必须在同批同步（并在 §6 的端口普查断言行数与方向一致）"；`test_wrow_census.py` 可顺带断言 parent 的端口清单与 Block §3.1 的行集合相等。

---

**[m] 两份文件 — §7/§8 与 Block 的 flag 索引一致性**

两文件都在 §8 用 "CLOSED / TOMBSTONED / cross-ref only" 记 flag 状态，与 ADR §19 "zero open flags" 对齐；但 LQSupport 的 `[g-P1]`（见 2.2）与 parent §8 行 270 的"无 flag id 的 W4b 条目"（ADR 里没有 id，本文件也不分配，登记为 `g-P8` 空闲）是两处与"索引闭合"表述不完全一致的地方。建议在跨文件 flag 索引里对这两类（spec-local flag、无 id 的裁定）给出统一记法。

---

## 3. 就绪度结论

两份规格对 ADR 0043 的覆盖是**实质完整**的：92 条适用裁决/子项中 83 条已落地（含 10 条"本文件无站点、已交叉引用闭环"），**0 条未落地、0 条与裁决矛盾**；ADR §19 的两条最终裁决（g-7 的 `min(VSQ-free, floor(free_credits/2))` 及其"除以标量成本 2、向量侧靠 NSQ 吸收、权威判定永远读活 `free_credits`"的理由链，g-10 的 ROB-head walk 解析）在**结论层**都写对了，历史事故点（W6a 的 `rar_reg`、`nsLsElem = 1`、指向不存在的 `W6` 行）均已清除，旧模型（per-flow PSQ 槽、marker bundle、born-`vec_inactive`、槽内 `paddr2`/`cross`、LRQ==VLQ、`st_data_ready_vec`、whole-chunk splice、F-59…F-62 修法）逐个 grep 无功能性残留（仅剩 strike/supersession 说明），LQSupport ↔ parent 的唯一直接契约（LRQ FreeList `alloc_width = MaxFlowNum` + 生成侧背压）在方向/宽度/时序/valid 语义上逐字一致。**结论：可以进入 Phase 2，但必须先修 1 条 B 级 + 5 条 M 级**——B 级是 g-10 只落在 §8 而未落进 §3.3 正文（正文仍读作"按 rob_idx 路由"，正是 ADR 禁止的 CAM 形态）；M 级集中在"同一事实在文件内两处互斥"（§2 的 g-7 未裁决行 vs §3.4/§8 的 RULED、W4a/W4b 对 site-3 的双重归属、`mb_index` 声明了却没进 latch 载荷、LQSupport 的容量式 vs 动态式不变量）与"缺仲裁/缺规则"（NSQ 队头 vs 新派发争 credit、seqnum 措辞、§7 变更史）。修完这些后，两份文件即可作为实现依据；**另有 1 项需架构师裁决**（NSQ 公平性/回压是否要加"NSQ 非空则 stall"守卫），ADR 与现有规格均无法自决。
