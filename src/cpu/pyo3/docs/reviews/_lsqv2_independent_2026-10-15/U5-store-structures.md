# U5 — Store Structures (PSQ + VirtualStoreQueue) 独立评审报告

- 评审单元: U5（独立评审，未读取 `docs/reviews/` 下任何先前评审/裁决/修复记录；仅依据 ADR 0043、plan-set Rev S3、CONTEXT.md 术语记录、模板与 15 份 LSQv2 spec 原文）
- 基线: git commit 004886cdf8
- 范围文件: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`（下称 PSQ）、`LSQv2_VirtualStoreQueue_SubBlock_Spec.md`（下称 VSQ）
- 方法: ADR 0043 全文（378 行）→ plan-set S3 → CONTEXT.md:589–1011 → 两份 spec 全文；对每个 Homes 命中本两文件的裁决做引文核对；对被取代模型做跨 15 文件 Grep 扫描。

---

## 一、Findings

### U5-1
- **Severity**: M
- **Category**: faithfulness
- **Location**: `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:47`（§1.2 `redirect_clean` 行）、`:151`（§3.3 step 3）—— ADR §20 G-1
- **Finding**: VSQ 两处把取消返还写成**被 §20 G-1 取代的两分支形式**。§1.2: "a not-yet-STA'd uop returns its whole `nsLsElem`, a STA'd one returns `+1` per allocated entry on the ordinary per-entry free"。§3.3 step 3 同: "a **STA'd** uop returns `+1` per allocated `psLsElem` entry on the ordinary per-entry free"。两处均无 G-1 的第三分支（`+1` per allocated entry **PLUS** `psLsElem_latched − k`）。
- **Expected**: ADR §20 G-1: "§3.7's mutator 4 returns, per canceled uop: full `nsLsElem` if not-yet-STA'd; **`+1` per allocated entry PLUS `psLsElem_latched − k`** if STA'd — three branches, not two"，且其 Homes 明确点名 "VirtualStoreQueue §1/§5"。
- **Fix direction**: 在 VSQ §1.2 `redirect_clean` 行与 §3.3 step 3 补上第三分支（或改为引用 PSQ §3.7 为唯一算术规范、删去本地两分支复述，避免再度过期）。

### U5-2
- **Severity**: M
- **Category**: coherence
- **Location**: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:246`（§3.7）、`:140/:144`（§3.0）、`:317`（§6 `test_redirect_clean.py`）—— ADR §20 G-42 × §15 R1/§20 M2/G-1
- **Finding**: G-42 的 mark-and-drain 形式下，pre-STA（零条目）类的信用返还**没有支付事件**。§3.7: "every component of it (the per-entry `+1`s and the mutator-4 increment alike) FIRES at the entry's asynchronous physical free, per entry/per uop as that free lands, NEVER at the mark"。但对一个尚未 `write_addr`、既无 PSQ 条目也无 data-only ORB 条目的被取消 uop，不存在任何"entry's asynchronous physical free"可承载其整笔 `nsLsElem`（mutator 4）返还；§3.7 的 mark 段同时清掉 `nsLsElem_resv[vsq_id]`/`sta_nsLsElem[vsq_id]` 记录，之后该返还无生产者。
- **Expected**: ADR §20 G-42: "credits return with the async free, never with the mark — `free_credits +=` the G-1/M2 return fires per entry/per uop as its physical free lands"；且 PSQ §6 自己的义务 "conservation: the post-cancel `free_credits` equals pre-dispatch for a canceled uop of either kind (not-yet-STA'd and STA'd)" 要求 pre-STA 类可观测地返还。
- **Fix direction**: 为零条目类的 mutator-4 返还命名一个确定事件（例如 mark 落地当拍的 per-uop 结算、或 VSQ 侧异步物理 free 的回执边），并写明它不属于"at the mark"的禁止情形。

### U5-3
- **Severity**: m
- **Category**: coherence / clarity
- **Location**: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:44`（§1.1 `set_can_wb` 行）、`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:46`（§1.2 `set_can_wb` 行）—— 对照 VSQ §3.2 #1b / §4.1 order 2
- **Finding**: 两文件的 `set_can_wb` 端口行均声明 "≤ 1/cycle"，但 VSQ §3.2 #1b 的 retire walk "Fire `set_can_wb(tid, vsq_id)` **per retired entry**"，其 bound 段自述 "bounded by the head instruction's uop count: ≤ `uopNum_max` entries per call"，§4.1 order 2 在同一 pass 内完成全部 fire。一条 8-uop 的头部 vector store 指令在一个 pass 内即产生 8 次 fire，违反端口行声明。
- **Expected**: 同一文件内两个声明的量必须自洽（本集合自身的 per-cycle bound 纪律，见 review R3 `F-17` 对 bound 的要求）。
- **Fix direction**: 把 `set_can_wb` 的 per-cycle bound 改为 "≤ `uopNum_max` calls/cycle（每 retired entry 一次）"，或说明 1/cycle 的真实语义（如每次 walk 调用一次聚合调用）。

### U5-4
- **Severity**: m
- **Category**: coherence
- **Location**: `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:48`（§1.2 `uop_drained` 行）、`:105`（§3.2 #1a "trigger (a) ≤ 1 entry/cycle"）—— 对照 PSQ §3.5
- **Finding**: VSQ 为 `uop_drained` 输入声明 "≤ 1/cycle"，并据此把 FREE/DEALLOC 的 trigger (a) 上界推导为 "≤ 1 entry/cycle"。但 PSQ §3.5 的 pop 来源有两类且可在同一 intra-pass 落地：resp 驱动的 pop 与 "immediately for no-op pops"（`has_exception`/`sc_failed`）——例如同周期一个单 cflow 条目的 resp pop 与另一条目在 `set_can_wb` 落地后立即 no-op pop，可在同一 pass 各自触发一次 `uop_drained`（PSQ §3.5 对该边未声明任何 per-cycle bound）。若 VSQ 侧按 1/cycle 消费，第二条边丢失即 `allocated` 永不清除（liveness 洞）。
- **Expected**: 生产者-消费者 bound 必须一致（本集合的 W-row seam 纪律）。
- **Fix direction**: PSQ §3.5 为 `uop_drained` 声明显式 per-cycle bound（≤ 每 pass pop 数），VSQ §1.2/§3.2 #1a 的 trigger (a) 上界随之重推导。

### U5-5
- **Severity**: m
- **Category**: self-containment
- **Location**: VSQ §7（`:270-:317` 两张 register 表）、§1/§4/§5；PSQ §7（`:363-:377`）—— ADR §14 G-4、§17 g-P7、§19 g-10、§20 NSQ HEAD PRIORITY / vsq_ids / record-split / g-13
- **Finding**: 多个 ADR 点名的 home 在本文件中缺位或位移：
  (a) §14 G-4 Homes 含 "VSQ §3.3b/§7"——§3.3b 有机制（RAR registration 作为第五 carrier），但 §7 两张表均无 G-4 行；
  (b) §19 g-10 Homes 含 "VSQ §1.1/§3.6/§7"——§1.1/§3.6/§8 有，§7 无行；
  (c) §17 g-P7 Homes 含 "PSQ §1.1/§2/§3.5"——PSQ 全文无 `free_store`/`8b` 出现，且 PSQ §7 的 no-site 行（`g-1/g-P6, g-3, g-13, g-18, g-19b, g-V6, g-cc-split, g-L13`）也未列 g-P7（既非 applied 亦非 registered-no-site）；
  (d) §20 NSQ HEAD PRIORITY 的 home "VirtualStoreQueue §1 (the NSQ non-empty back-pressure)"——§1 无该内容，机制仅在 §3.1 #1；
  (e) §20 vsq_ids 裁决 Homes "VirtualStoreQueue §1/§5"——两节均无 `vsq_ids`（仅 §3.3b:173 有）；
  (f) §20 record-split Homes "VirtualStoreQueue §4/§2"——§4（Timing）无 record-split 内容（§2 有）；
  (g) §17 g-13 Homes 含 "VSQ §3.6"——§3.6 无 g-13（机制在 §3.2 #3/§3.5）。
- **Expected**: ADR §20 交付单元裁决: "a ruling is delivered as a per-ruling checklist — each ruling names the files it must appear in"，且 §20 G-24 要求逐行核对 home。
- **Fix direction**: 逐项补 register 行（applied 或 no-site with reason），并把 §1/§4 的空 home 或改为引用实际所在节、或在对应节补一句承载。

### U5-6
- **Severity**: m
- **Category**: clarity
- **Location**: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:39`（§1.1 `reserve_credits` 行 per-cycle bound）—— ADR §20 G-27
- **Finding**: `reserve_credits` 的 per-cycle bound 写 "1 call"，但其语义行自述 "**Two-call** credit decrement: the dispatch admission edge and the NSQ promotion edge"。§20 G-27 明确 "the dispatch-edge and NSQ-promotion-edge draws — `reserve_credits`' 'two-call' decrement — share that one balance, because rule 0's term and rule 2's gate **could both hold in the same cycle**"，即同一周期两次调用是合法情形；"1 call" 的 bound 与之冲突（若按字面执行，同周期第二次 draw 被端口 bound 拒绝或需要未声明的仲裁）。
- **Expected**: ADR §20 G-27 上述引文。
- **Fix direction**: bound 改为 "≤ 2 calls/cycle（每边一次），共享 G-27 的同一 running balance"，或在行内写明两 edge 的同周期次序。

---

## 二、COVERAGE TABLE — ADR 0043 中 Homes 命中 PSQ / VirtualStoreQueue 的全部裁决

状态: VERIFIED = 已在引用节引文核对机制（含 amendment/supersession 标记）；DEFECT = 有缺陷（附 finding id）；NOT-FOUND = 点名 home 无内容。

| ADR 裁决 | PSQ home | VSQ home | 状态 |
|---|---|---|---|
| §11 TLBI (stale-on-entry + epoch) | §3.9 | — | VERIFIED（marks 在条目上；squash-on-TLBI 拒绝一致） |
| §12 R1 (`sq_snap` pre-own-reserve) | §1.1 | §0/§2/§3.2/§3.3a/§3.3b | VERIFIED |
| §12 R2 (PSQ owns `PSQCredits`) | §0/§1.1/§1.2/§2/§5/§7 | §0/§1.1/§1.3/§2/§5 | VERIFIED |
| §12 R4 (retire ≠ free) | §1.1/§1.2/§2/§3.5 | §0/§1.1/§1.2/§3.2/§7 | VERIFIED |
| §13 R5 (visibility hold 统一) | §0/§1.2/§3.4/§3.6/§3.8 | §3.2/§3.3b | VERIFIED |
| §13 R1-AMENDED (retire 双事实) | §1.1/§1.2/§3.4 | §0/§1.1/§1.2 | VERIFIED |
| §13 liveness invariant (ORB 不排水) | §0/§1.1/§1.2/§2/§3.5 | §0/§1.1/§1.2/§7 | VERIFIED（G-25 弱化前提已采纳） |
| §13 accepted cost (ORB benefit reduced) | §3.6 | — | VERIFIED |
| §14 G-1 (第三 RAW fire + vacuous) | §3.9 | §1.2/§3.2 #1b/§7/§8 | VERIFIED（AMENDMENT 的 vsq_id re-key 亦在 §3.9） |
| §14 G-2 (VLENB beat) | §1.3/§3.5 | — | VERIFIED |
| §14 G-3 (`retire_ready` 第四指针) | §1.2/§8 | §8 | VERIFIED |
| §14 G-3 AMENDMENT (settled escape) | §1.2/§3.4/§3.5/§3.8 | §3.2/§8 | VERIFIED |
| §14 G-5 (I16 两 match-site) | §3.3 | — | VERIFIED（§0 同） |
| §14 G-7 (tlb_walk_done 拆分) | §1.2 | — | VERIFIED（store 半被 §20 G-10/G-30 修正：PSQ `stale_epoch` 0 hits，与 ADR 断言一致） |
| §14 G-8 (`promoted()` 折叠) | §3.6 | — | VERIFIED |
| §14 G-9 (data-only 无信用) | §3.0/§3.2/§3.7 | — | VERIFIED |
| §14 G-10 (superseded by §15 R1) | §3.7/§7/§8 | §7/§8 | VERIFIED（tombstone 正确） |
| §14 G-13 (superseded by §15 R4) | §0/§5 | — | VERIFIED |
| §14 R4 AMENDMENT (ring-distance) | — | §0/§3.3b/§8 | VERIFIED |
| §15 R1 (PSQ 计算返还; M2/G-1 修正) | §1.1/§2/§3.0/§3.7 | §1.1/§1.2/§3.3 | DEFECT(U5-1)（PSQ 侧三分支完整；VSQ 侧两分支过期） |
| §15 R3 (DTLBPorts = 7) | §1.1 | — | VERIFIED |
| §15 R4 (两 cflow, UnalignQueue 删除) | §0/§1.1/§2/§5/§7 | §0/§7 | VERIFIED |
| §16 g-P5 (`uop_drained` W-row) | §3.5/§3.8/§7 | §1.2/§2/§3.2/§7/§8 | VERIFIED（W20 编号与 Parent §1.2b:78 一致） |
| §16 g-16 (W4a) | §1.3/§3.9 | — | VERIFIED（§20 W4b 归属修正同步） |
| §16 g-PE (reader-guard 内部) | §2/§3.6/§7 | — | VERIFIED（九站点列举一致；site (6) 的 swap-invariance 说明主要在 §2，够用） |
| §16 g-cc-split (两普通 tag) | §3.5 | — | VERIFIED |
| §16 g-L11 (第五 frontier `data_ready`) | §1.2/§3.8 | §0/§1.3/§7/§8 | VERIFIED（VSQ 明确"不产不耗"） |
| §17 g-2 (`ORBSize`) | §8/§2 | §7 | VERIFIED（G-46 覆盖同步） |
| §17 g-13 (head walk 拥有 R2/R3) | §2/§7（§7 记为 no-site） | §3.6/§7（实际在 §3.2 #3/§3.5） | VERIFIED（机制完整；home 位移计入 U5-5(g)） |
| §17 g-P7 (`free_store`/8b) | §1.1/§2/§3.5 | — | NOT-FOUND（PSQ 无 `free_store`/`8b`，§7 未登记——U5-5(c)） |
| §17 g-V4 (`set_store_delivery_done`) | §7/§8 | §1.1/§8 | VERIFIED |
| §17 g-frag1 (store 侧 bit 保留) | §1.1/§2/§3.5 | — | VERIFIED（M5→G-31 链条完整记录） |
| §17 g-V4-adjacent (W4b 归属) | §1.3/§3.6/§3.9/§8 | §1.1/§8 | VERIFIED |
| §18 g-store-pc-carrier (vsq_id re-key) | §3.6/§3.9 | — | VERIFIED |
| §19 g-7 (`bc_free_sq_entries`) | §1.2/§3.5/§7/§8 | §1.3/§7/§8 | VERIFIED |
| §19 g-10 (`barrier_processed` setter) | §3.8 | §1.1/§3.6/§8 | VERIFIED（§7 缺行——U5-5(b)） |
| §20 M1 (`sta_done` conjunct) | §1.2/§2/§3.1/§3.4/§3.8 | — | VERIFIED |
| §20 M2 (`reserve_credits` keyed vsq_id) | §1.1/§2/§3.0/§3.7 | §1.1/§2/§5/§6 | VERIFIED |
| §20 M3 (FREE 第二触发) | §3.5 | §3.2 #1a/§3.6 #4/§7/§8 | VERIFIED |
| §20 M4 (shape 随 execute 端口) | §1/§2 | §0 | VERIFIED（VSQ §0 home 为弱承载——U5-5 注记） |
| §20 M5 (`is_frag1` line index; G-31 修正) | §1.3/§2/§3.9/§5/§6/§7 | — | VERIFIED（`line_idx` 删除、nack 臂、初始 translate 保留 line index 与 StoreUnit §1.2/§3.1 #3 一致） |
| §20 M6 (`write_addr` per-cflow) | §1.1/§2/§3.0–§3.2/§4/§6/§7/§8 | — | VERIFIED（`[g-5-adjacent]` 推断 strike 到位） |
| §20 W4a/W4b 归属 | §1.3/§3.6/§3.9/§8 | §8 | VERIFIED |
| §20 ORBSize (size/rationale 分离) | §8/§2 | — | VERIFIED |
| §20 `xlate_epoch` 存储 | §1/§2 | — | VERIFIED |
| §20 `stale_count`/`has_stale` 导出 | §1 | — | VERIFIED |
| §20 link list (`link_next`/`link_head`) | §2/§4 | §2 | VERIFIED（VSQ §4 home 空——U5-5(f)） |
| §20 `entries[i].fault` 保留 + 生产者 | §1/§2 | §1.1/§2/§3.2/§3.5/§6/§8 | VERIFIED |
| §20 `write_data` 签名 | §1/§2 | — | VERIFIED |
| §20 G-1 (第三取消分支) | §2/§3.0/§3.7/§6/§7 | §1/§5 | DEFECT(U5-1) |
| §20 G-2 (`drained` 带 `sta_done`) | §1.2/§3.8/§3.5 | §3 | VERIFIED |
| §20 G-3 (`sta_done` admission 清除) | §2/§3.0/§6/§7 | §7(cross-ref) | VERIFIED |
| §20 G-9 (M5 scoping; drain 安全论证) | §1.3/§2/§3.9/§5/§6/§7 | — | VERIFIED |
| §20 G-10 (stale re-arm on the mark) | §1 | — | VERIFIED（store 侧 0 `stale_epoch`） |
| §20 G-11/G-11a (store TLB txn 表) | §1.3/§2/§3.9 | — | VERIFIED |
| §20 G-16 (slot hold-until-response) | §1.3/§2/§3.9 | — | VERIFIED |
| §20 G-19 (`alloc_tlb_txn` 边) | §1.1/§2 | — | VERIFIED |
| §20 G-20 (epoch 请求/回显) | §1.3/§2/§3.9 | — | VERIFIED |
| §20 G-23 (clear-at-admission) | §2 (`psLsElem_latched`/`data_only`) | §2/§3.1/§6/§7 | VERIFIED |
| §20 G-25 (standing age-exchange) | §3.6/§0/§6 | §0/§6 | VERIFIED |
| §20 G-26 (drain cursor skip) | §3.5/§6 | （not-dependent） | VERIFIED |
| §20 G-27 (running credit balance) | §3.0 | §3.1 | VERIFIED |
| §20 G-28 (post-take head priority) | §3.0 | §3.1 | VERIFIED |
| §20 G-29 (DTLB 按身份索引) | §2 | — | VERIFIED |
| §20 G-30 (epoch 于 mark 推进) | §2 | — | VERIFIED |
| §20 G-31 (`line_idx` 删除; nack 臂) | §1.1/§2/§3.1/§3.9 | — | VERIFIED |
| §20 G-32 (两处 clip) | §3.9/§3.5 | §3.2 #3 | VERIFIED |
| §20 G-42 (mark-and-drain) | §3.7/§3.5/§3.8/§4/§6 | §3.3/§3.2/§4.1/§6 | VERIFIED（pre-STA 返还时机缺口——U5-2） |
| §20 G-44 (NC store 对称性验证) | §0 | — | VERIFIED（引文逐字命中） |
| §20 G-46 (minimal ORB = 8) | §0/§2/§8 | — | VERIFIED |
| §20 NSQ HEAD PRIORITY | §0/§3.0 | §1（实际在 §3.1 #1） | VERIFIED（home 位移——U5-5(d)） |
| §20 vsq_ids 拼写 | — | §1/§5（实际仅 §3.3b） | VERIFIED（U5-5(e)） |
| §20 record split (`ls_insts[]`) | §1/§2 | §4/§2 | VERIFIED（U5-5(f)） |
| §20 `mark_store_addr_ready` 收缩 | — | §1/§2 | VERIFIED（VSQ 0 hits，vacuously satisfied） |
| §20 case-collision 消歧 | §5/§7 | §1/§2 | VERIFIED（§8 [g-21] tombstone 携带消歧） |

---

## 三、被取代模型扫描（Grep，跨 15 份 spec；本两文件逐条核对上下文）

以下 token 在 PSQ/VSQ 中**全部只以 strike/tombstone/退休声明形式出现**，无 live 文本：
`UnalignQueue`（VSQ:278 为删除记录行；PSQ §0/§2/§5/§7 均 strike）、`xhold`（PSQ §0/§5 strike）、`vec_inactive`（PSQ §0/§2/§3.5/§6 strike）、in-entry `paddr2`/`cross`/`memory_type2`（PSQ §2 struck-fields）、`line_idx`（PSQ §2 struck 行 + §3.9/§5/§6 strike 记录）、`marker bundle`/born-`vec_inactive`（PSQ §0 删除声明）、`st_data_ready_vec`（PSQ §3.8/§1.2 退休声明）、`sc_released`/`non_spec_release`（PSQ §2/§7/§8、VSQ §3.6 #1/§7/§8 全退休声明，VSQ 为 home）、per-flow PSQ slots / whole-chunk / LRQ==VLQ / per-flow range：本两文件 0 hits、`sq_idxs`：本两文件 0 hits（LRQ 为 struck）、`promoted(block_ref)`：0 hits、`VecUopEntries`/`uops[]`：仅以"DELETED"记录出现（PSQ:23、VSQ §2 uop_idx 行）、per-uop vl/vstart pre-slices：0 hits、`is_frag1` 作 store 侧 class discriminator：已被 M5/G-31 链取代且文本同步、within-bundle subtraction：PSQ §3.0 以 STRIKEN 标记记录 G-27 的取代、"ORBSize ≥ MaxFlowNum 作为 liveness"/"absorb one uop's over-reservation"：本两文件 0 hits（PSQ §8 tombstone 记录该 strike）、free-rule no-aliasing：VSQ §3.3b 明示 "NECESSARY BUT NOT SUFFICIENT" + G-18 key/gate、FREE/DEALLOC-clear：两文件均以 REJECTED 记录（G-3/G-23 教义）。
唯一需说明项：PSQ §5/§1.3 保留"初始 cross-line `translate_req` 仍携 M5 line index（StoreUnit §1.2/§3.1 #3）、entry-driven re-issue 呈 0"的拆分——经与 StoreUnit §1.2（`is_frag1` = cross-line LINE INDEX）核对，两文件一致，属 G-31 "superseded in part" 的存活半，非缺陷。

---

## 四、汇总

| Severity | 数量 |
|---|---|
| B（blocker） | 0 |
| M（major） | 2（U5-1, U5-2） |
| m（minor） | 4（U5-3, U5-4, U5-5, U5-6） |

| Category | 数量 |
|---|---|
| faithfulness | 1 |
| coherence | 3 |
| clarity | 1 |
| self-containment | 1 |
| consistency | 0 |
| duplication | 0 |

**最重要的 3 项发现**:
1. **U5-2**: G-42 mark-and-drain 下，pre-STA 零条目 uop 的整笔信用返还没有任何支付事件（"NEVER at the mark" 又无 entry free 可挂），conservation/§6 断言对该类不可构造——正是 §20 M2/G-1 要救的类。
2. **U5-1**: VSQ 在其被点名的 home（§1.2/§3.3 step 3）仍陈述被 §20 G-1 取代的两分支取消返还，缺 `psLsElem_latched − k` 第三分支。
3. **U5-3**: `set_can_wb` 两文件端口行 "≤ 1/cycle" 与 retire walk "≤ `uopNum_max` entries per call、逐 entry fire" 直接矛盾。

**总体评价**: 两份 spec 对 ADR 0043 的覆盖密度和 amendment 链记录（M1/M2/M6/G-1/G-2/G-3/G-9/G-21/G-23/G-25/G-26/G-31/G-38/G-42 等）总体忠实且可核验；§8 register 与 body 一致；被取代模型清扫干净。残余缺陷集中于三处跨裁决交接缝（G-42 的返还时机、G-1 第三分支的 VSQ 侧传播、per-cycle bound 与 walk 行为的自洽），均为可定位、可单点修复的问题。
