# LSQv2 cflow 规格集评审 — 提交 `edcbfe4d96` + `343ccf84b6`

**日期:** 2026-10-06
**评审对象:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md`(15 份,共 691 KB)
**被审提交:**
- `edcbfe4d96` — "ADR 0043 gather/scatter architecture + Gate-2 cflow-era spec re-audit (all 15 specs)"
- `343ccf84b6` — "Gate-2 review fixes + R5/R6 rulings — LSQv2 spec set closed"
- 评审基线:工作树 HEAD = `ad9903b463`(该提交仅追加 status 文档,不含规格改动)

**权威基准:**
- `docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`(§1–§11 = Q1–Q40,§12 = R1–R4,§13 = R5/R6 + 活性不变量)
- `docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md`(Rev S3)
- `docs/reviews/` 下的 Gate-2 审计表 ×5、fixlog ×6、`response_2026-10-05-gate2-cflow-spec-reviews.md`
- `docs/block_spec_cl/_TEMPLATE_CL_Block_Spec.md`(骨架标准)

**方法:** 5 个按族划分的深度评审 agent(Block / Store / Load / Vector / Parent-Support)+ 1 个跨族机械扫描 agent,全部只读;主评审人对被 ≥2 个 agent 独立命中的每一条都在当前工作树文本上做了二次 `grep`/`sed` 复核(见 §8 的复现命令)。本报告只收录**能指出 file:line** 的发现。

**严重度定义:**
| 级别 | 含义 |
|---|---|
| **S1** | 阻断级 — 会导致错误硬件、死锁/活锁、漏检违例、资源泄漏至永久 stall。**实现前必须修。** |
| **S2** | 一致性级 — 两条规范性陈述互相矛盾,或跨文件接缝口径不一致,实现者会读出两种语义。 |
| **S3** | 清晰性/自包含/规范卫生级 — 未定义术语、悬挂引用、变更史残留、不变量缺支撑陈述。 |
| **S4** | 笔误级 — 拼写、表格列数、反引号、方位词。 |

---

## §0 结论摘要

| 维度 | 判定 |
|---|---|
| **ADR 0043 机制翻译的忠实度** | **高**。§1–§13 共 40+ 条裁决中,绝大多数在所有应落点上都逐条到位;cflow / free-list PSQ / ORB / NSQ / VSQ-id 年龄矩阵 / 可见性前沿这套新架构在 15 份文件里是**同一个模型**,没有出现"某份文件还活在 per-flow 旧世界"的情况。 |
| **`343ccf84b6` 声称的"已全部闭合"** | **未完全成立**。3 处声称被自身文本证伪(见 §8.2/§8.4/§8.7),另有 RAW §0 一处 Release 条件仍在用被 R5 取代的 addr-ready 口径(§0 内自相矛盾)。 |
| **自包含性** | **中**。术语基本闭合,但仍有 12 处悬挂/错引小节、3 个未定义字段、2 个未定义状态项。 |
| **一致性** | **中偏低**。跨文件接缝上发现 22 条 S2:前沿命名三拼写、frontier 定义三份不同、`tlb_walk_done` 两套载体语义、`uop_idx` 在 load 侧缺半边、信用/年龄矩阵归属各有一处残留。 |
| **逻辑自洽性** | **存在 8 个阻断级缺口**,集中在三个主题:**(a) 取消/释放路径的资源归还无载体**(信用泄漏、VSQ 记录泄漏);**(b) LRQ entry 的生命周期与它的消费者(RAR / TLBI / nuke 重放)不同步**;**(c) 可见性前沿的定义在事实生产侧(PSQ)漏了 R5 的核心合取项**。 |
| **总判定** | **不建议直接进入实现 / 不建议关闭 Gate-2。** 建议按 §11 的三波修复:先清 8 条 S1 + 3 条被证伪的声称,再清接缝(S2),最后做卫生清扫(S3/S4)。 |

**发现计数:** S1 × 8,S2 × 22,S3 × 25,S4 × 13,合计 **68**。

---

## §1 ADR 0043 落地覆盖矩阵

逐节核对 ADR 0043 的裁决是否落到应落的每一份文件(基于 5 个 agent 的 "Verified clean" 清单 + 主评审人抽样复核)。

| ADR 节 | 裁决主题 | 落地状态 | 缺口(→ finding) |
|---|---|---|---|
| §1 | 分层 instruction→uop→flow→cflow;64 B line 合并;bank 几何;一 beat/cflow;B-6 操作数经 ReadOperand | **完整** | LoadUnit 侧 `execute_vec_load` 缺 `uop_idx`(F-17) |
| §2 | free-list PSQ;dispatch 预留 `nsLsElem`;STA 释放;masked-off 不分配;`VStdEntries`;`VecUopEntries` | **完整** | 取消路径 `nsLsElem` 归还无载体(F-05);ORB data-only 信用记账不明(F-14) |
| §2a | 排空按 VSQ 程序序;K=`DcacheWritePorts`;`storesInFlight` 计已分配 cflow | **完整** | — |
| §3 | VSQ-id 年龄矩阵;链表;VSQ 持链表头 | **完整** | RAW §5 一处归属残余(F-30);VSQ §2 未存 `psq_link_head`(F-57) |
| §4 | 统一 line+bitmap 键;single-entry youngest match;RAW 行粒度每 cflow 一槽;intra-uop guard | **完整** | guard 站点集合 4:1 分裂(F-12) |
| §5 | ORB 智能扩展;双向 swap;可见性前沿;reader-guard;init=PSQ+ORB;ORB 不转发不翻译 | **基本完整** | `visibility` 定义漏 check-complete(F-02);`st_addr_ready` 漏 barrier 条款(F-13);evict-youngest 论证措辞错(F-65) |
| §6 | NSQ 仅向量;VSQ 序提升;STA+STD 同升;VLD-NSQ 撤回 | **完整** | Block 回压表述与准入合取互不为否(F-10) |
| §6a | VLQ per-uop;LRQ per-cflow;generation 分配;LRQ-full 源头反压;LRQSize 独立;scalar 统一 | **基本完整** | load uop 记录无释放条件(F-04);`rar_reg` 生命周期(F-06);`generation_alloc` 端口未声明(F-20) |
| §7 | 单地址;UQ 仅标量跨页;向量非对齐 raise;F-61/F-62 作废 | **完整** | 跨行高侧 Nack/重注入未定义(F-08);`uq` 归属与读接口(F-29) |
| §7a | `nsLsElem`/`psLsElem` 命名 | **完整** | — |
| §8 | D-1=B;R1 head-early per-uop drain(含 R1 修订);R2 drain-then-trap;R3 post-vstart cancel;vstart 三态;STD 路由;STD-before-STA | **完整** | Block §6.1 step 6 只写 R2 类比,缺 R3 类比(F-58) |
| §9 | CSR-gated 向量 LFST(per-uop,非 per-cflow);load SSIT 在指令 PC | **完整** | — |
| §10 | VSQ-only barrier 占位(六伴随);VSQ-id 排序前沿;`sq_snap`=VSQ id;AMO-DRAIN(AMO+LR+SC);C-2/C-3/C-4/C-6/C-7/C-8/C-9/C-10 | **基本完整** | RAW §0:21 仍 addr-ready(F-01);`st_addr_ready` 缺 barrier 合取(F-13);parent 消费者清单陈旧(F-25) |
| §11 | TLBI stale-on-entry+epoch;违规 class-pending;寻址 CBO;标量行内原生/跨行 UQ;信用计量定容;Q38 发布表;`st_data_ready_vec` 退役;Q40 per-uop `create_vec_load` | **基本完整** | stale 重翻译无运输(F-07);`tlb_walk_done` 两套载体(F-23);RAR class-pending 状态机(F-26) |
| §12 R1 | `sq_snap` = pre-own-reserve | **完整** | Block §3.5(a) 未落(F-59);LoadUnit §1.1 未写采样点(F-60) |
| §12 R2 | PSQ 独占 `PSQCredits`,parent 组合读 | **基本完整** | LQSupport §0 与同文件 §1.1a 矛盾(F-15) |
| §12 R3 | LRQ 在 GENERATION 分配;s3 仅 fate 边;`free_count ≥ k` | **完整** | LoadUnit 端口 + parent W6 未同步(F-20) |
| §12 R4 | RETIRE vs FREE/DEALLOC 两事件 | **完整** | 指针名 `state_deq_ptr` 与 VLQ 同名异义(F-41) |
| §13 R5 | 可见性条件统一、包摄 addr-ready;store 入 PSQ 时触发 RAW check;row-6b park 废止 | **核心已落** | PSQ §3.8 定义漏项(F-02);VLQ §3.5/§7 未跟(F-27);Block §6.1 step 4 未跟(F-09) |
| §13 R1-AMENDED | store 退役三合取;ORB-驻留 store 占 ROB 头 | **完整** | — |
| §13 活性不变量 | ORB 无 D-Cache 接口;promote-oldest/evict-youngest ⇒ 单调无死锁 | **完整** | 论证措辞错(F-65);PSQ §1.1 `reserve_credits` 调用者列缺 NSQ 提升(F-61) |
| §13 R6 | `SEGMENT ∧ nf=0` 硬 raise | **完整**(已核实写成硬 raise,非"等价 UNIT_STRIDE",并有 `test_nf_encoding.py`) | — |

> **保真度小结:** 没有发现"整条裁决被漏掉"的情况。**所有缺口都是"多处落点里漏了 1–2 处"或"落了但定义写窄了"** —— 这正是两轮 Gate-2 评审反复出现的失效模式,本轮仍然存在。

---

## §2 阻断级发现(S1,共 8 条)

> 每一条都经主评审人在当前工作树文本上二次 `grep` 复核。

### F-01 · RAW §0:Release 条件仍在用被 R5 取代的 addr-ready 口径(同文件内自相矛盾)

**文件:** `LSQv2_LoadQueueRAW_SubBlock_Spec.md:21`
**现象:** 同一文件 §0 的 :19 明写 "**this SUPERSEDES the addr-ready key, stated ONCE here and applied in §3.1/§3.2**" 并给出 `is_not_before(visibility_frontier, sq_snap)`;:39/:56/:57/:83/:93/:163 共 6 处一致使用 visibility;但 **:21 仍写** `the release test is is_not_before(st_addr_ready_frontier, sq_snap)`。

```
:19  release condition is **`is_not_before(visibility_frontier, sq_snap)`** …
     `is_before(st_addr_ready_frontier, sq_snap)` is … **replaced, not supplemented**
:21  the release test is `is_not_before(st_addr_ready_frontier, sq_snap)` over VSQ ids
```

**后果:** RAW §0 是实现者读的第一屏。按 :21 实现 ⇒ 在 ORB-驻留的更老 store 仍不可见时就释放 registration ⇒ **漏检 RAW 违例**(静默读错数据)。:19 自己已经论证了这个方向是 "stricter-or-equal in the wrong direction"。
**修法:** :21 的 release 从句改为 `is_not_before(visibility_frontier, sq_snap)`,保留其 "sq_snap 是 VSQ id / 前沿由 parent 发布" 的部分。
**注:** 三个 agent(Block / Parent-Support / Cross)独立命中。

### F-02 · PSQ §3.8 `visibility` 定义漏掉 R5 的 "RAW check complete" 合取项

**文件:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:195`

```
:195  `visibility` = I18's condition, re-scoped by §13 R5 …: the frontier never passes a VSQ
      entry that has any cflow outside the real PSQ (ORB-resident, stale, or Nacked …)
```

**对比:** ADR §13 R5 / Block §0 I18 / parent §3.4 / RAW §1.3 四处一致定义为 "*既非(PSQ-驻留 ∧ 其 RAW 检查完成)也非已排空*"。PSQ 的写法只覆盖"cflow 在真 PSQ 之外",**漏了"已在 PSQ 但 check 未完成"** —— 这恰恰是 R5 修订 R1 时要补的 3 拍窗口。
**后果:** PSQ 是这三个事实的生产者(§1.2:52 确实产出 `raw-check-complete`)。若 parent 按 §3.8 的自然语言定义推导前沿,会在 check 未完成时让前沿越过 ⇒ 年轻 load 提前释放 registration ⇒ 漏检。
**缓解(仍需修):** §1.2:52 的 per-VSQ 事实清单里 `raw-check-complete` 存在,所以"正确的实现"仍可能做对;但**规范性定义是错的**,测试无法钉死。
**修法:** §3.8 定义补 `OR whose RAW check has not completed`;并同步该节末尾 "This frontier and `st_addr_ready` are then near-equivalent" 的措辞(visibility 严格更强)。

### F-03 · MergeBuffer 迟到 beat 的过滤键用 `rob_idx`,而兄弟 slot 共享 `rob_idx` ⇒ ABA

**文件:** `LSQv2_MergeBuffer_SubBlock_Spec.md:79` `:109`,与同文件 `:95` 冲突

```
:79   drop the arrival unless `slots[mb_index].valid ∧ rob_idx == slots[mb_index].rob_idx`
:95   under D-1=B sibling slots **share `rob_idx`** and plain `rob_idx` ordering cannot order them
```

**后果:** 一个 slot 在 fault 完成后释放并**被同一条指令的兄弟 uop 重新分配**(§5 明列这是过滤存在的原因),陈旧 beat 的 `rob_idx` 仍匹配 ⇒ 写入新 slot 的 `data_bytes` 并置 `elem_valid` ⇒ **向量 load 静默返回错误元素**。§2 已说明 slot 的 `entry_id` 就是 `lq_idx`,唯一键现成。
**修法:** 过滤键换成 `entry_id`;beat 载荷随之加 `entry_id`(需与 LoadUnit §1.2:79 同批改,见 F-21)。

### F-04 · VectorLSQ 的 load uop 记录**没有释放条件** ⇒ `VecUopEntries` 泄漏 → 向量 load 派发永久阻塞

**文件:** `LSQv2_VectorLSQ_SubBlock_Spec.md:105` `:107` `:197`;`LSQv2_Block_Spec.md:160` `:204`

```
:105  Load-record lifetime: … ADR 0043 is silent on the load-record free condition — flagged (§8 #1)
:107  ### 3.3 Store uop issue … and the record free condition      ← 只有 store 侧
:111  the record frees when STA completion ∧ STD trigger delivered  ← 只适用 store
```

**后果:** `uops[]` 的一个槽是 W1 全有全无准入的一部分(`VecUopEntries` = 8)。load uop 的记录永不释放 ⇒ 8 条记录被已完成的 load uop 占满 ⇒ **向量 load 派发永久阻塞**。这不是"ADR-silent 缺口",是**活性阻断**;当前 §8 #1 的严重度标注低估了它。
**修法:** 就地裁决 load 记录释放在 `execute_vec_load` accept(与 store 的 STA-ack∧STD-trigger 对称),并把 §8 #1 从 "ADR-silent" 升为 "liveness blocker",加 `test_uop_record_free.py` 的 load 分支。

### F-05 · 取消路径:未进 STA 的 uop 的 `nsLsElem` 预订归还**无归属、无载体** ⇒ 信用泄漏 → dispatch 永久 stall

**文件:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:187` ↔ `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:128`

```
PSQ:187  … and **increment `free_credits`** … a not-yet-STA'd uop's whole `nsLsElem`
         reservation returns **via the VSQ's cancel arithmetic, VSQ §3.3**
VSQ:128  (a not-yet-STA'd uop's whole `nsLsElem` reservation returns;
         **the credit increment is the PSQ's own, PSQ §3.0/§3.7**)
```

**问题:** 两处互相踢皮球,而 `redirect_clean` 的载荷只有 `(tid, boundary_vsq_id)`。PSQ 侧只有"每释放一个 entry +1"的算子;未进 STA 的 uop **没有任何 PSQ entry**,PSQ 无从得知它的 `nsLsElem`。信息只存在于 VSQ(`entries[i].nsLsElem`,VSQ:78),但没有载体送到 PSQ。
**后果:** 每次 squash 一个"已 dispatch 未 STA"的向量 store,其 `nsLsElem` 个信用永久泄漏 ⇒ `free_credits` 单调下降 ⇒ 达到某一时刻后 admission 合取 `credits ≥ nsLsElem` 永假 ⇒ **向量 store dispatch 永久 stall**。
**修法:** 二选一并写死:(a) VSQ 在 fan-out 时按 `entries[i].nsLsElem` 求和并随 `redirect_clean` 携带信用载荷;(b) 新增 PSQ `release_reservation(vsq_id, n)` callee。同时删掉两处互相指认的归属句。

### F-06 · LRQ "`rar_reg` dies with it" 摧毁 RAR 的检测窗口 ⇒ 漏检 flushAfter

**文件:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md:36` `:86` `:101`;`LSQv2_LoadQueueRAR_SubBlock_Spec.md:91–94`

```
LRQ:36  complete → free the existing entry (`rar_reg` dies with it)
LRQ:86  the registration is born with the entry, moves with it through replays, and dies with it
LRQ:101 free `sched_index` (and with it `rar_reg` — the RAR registration dies with the entry)
RAR:91  free when **any** holds — `deq_not_block` (`¬is_before(ld_wb_ptr, lq_idx)`) / squash / revoke
```

**问题:** RAR 的注册必须存活到 `ld_wb_ptr` 越过它的 `lq_idx`(RAR §3.3)。若 load 一完成就把 RAR entry 一起释放,检测窗口被摧毁。
**叠加问题(L-12):** `rar_reg` 被规定为**在 `generation_alloc` 写入**,但 RAR 注册发生在 LoadUnit **s2**,`alloc_id` 要到 **s3** 才返回 ⇒ 该字段在 birth 时无生产者。
**后果:** 漏检 RAR 违例(年轻 store 越过更老 load 写同一地址),静默错序。
**修法:** 删去 "dies with it";写明 LRQ 只释放自己的 slot/句柄,RAR entry 的释放归 RAR §3.3,并加一条跨文件 assert。`rar_reg` 改为 birth 写 `None`、在 s2 注册响应落地时写入。

### F-07 · LRQ stale 条目**不可选**却要"自我重翻译",且无运输路径 ⇒ TLBI sync 挂死

**文件:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md:147` `:173` `:67`

```
:147  A stale entry: (i) is **not selectable** …; (ii) re-issues its translate … when
      `tlb_walk_done` re-arms; (iii) clears `stale` on the fresh translate result
:173  stale entries **excluded** from selectable-by-staleness
:67   Output … `reissue_out` (唯一输出)
```

**问题:** (i) 与 (ii) 互斥 —— 不可选的条目怎么自我重发?`reissue_out` 是唯一输出,但没有规定它带 `retranslate` 标志回到 LoadUnit s0。
**后果:** stale 永不清零 ⇒ `tlbi_sync_comp` = 三结构零 stale 到不了 0 ⇒ Block §6.7 的 TLBI 同步序列**永久挂起**。
**修法:** §3.3 增加"stale 重翻译"选择类(仅在 re-arm 时可选),规定它走 `reissue_out` 带 `retranslate` 标志回到 LoadUnit s0;或明确由 LoadUnit 侧驱动并写进 LoadUnit §3.10。

### F-08 · 跨行标量 store 的高侧 Nack 无处置、低侧重译成功后的高侧重注入未定义 ⇒ 悬停

**文件:** `LSQv2_StoreUnit_SubBlock_Spec.md` §3.6 #2(跨行两遍翻译)

```
§3.6#2  Both hit → one `write_addr` slot (the low line) + the UnalignQueue record …
        Either side faults → one `write_addr(has_exception=True)` …
        A low-side **Nack** drops the injected high side and its pending state
```

**问题:** 只覆盖了 fault 与**低侧** Nack。分配要求"两侧都 hit"才有 entry,而 B-7 的重试生产者是 entry ⇒ 高侧 Nack 时既无 entry 也无重试源。低侧 Nack→重译命中后,高侧如何重新注入也没有规则。
**后果:** 跨页/跨行的标量 store 在高侧 TLB miss 时**永久悬停**(`xhold` 等不来)。
**修法:** 补两条:(a) 高侧 Nack ⇒ 保留 `xhold` + 高侧重发(走本块 `translate_req`,不落 entry);(b) 低侧 Nack 重译命中后,从 `xhold` 在 s0 优先级 1 重新注入高侧。并说明它与 B-7 的 entry-driven 重译不冲突(高侧是无 entry 的管线半)。

---

## §3 一致性发现(S2,共 22 条)

### 3.1 Block 总纲内部

| ID | 位置 | 发现 | 证据 | 修法 |
|---|---|---|---|---|
| **F-09** | Block §6.1 step 4(:421)vs step 5(:422)/§0 I18(:75)/RAW §3.1#1 | RAW **注册条件**在同一条 flow 里两处互斥:step 4 用 addr-ready 口径("un-translated"),step 5 用 visibility | `421: RAW registration (**iff an older un-translated store exists**)` / `422: … keys on the visibility condition` / RAW: `need_enqueue = req.valid ∧ is_before(visibility_frontier, req.sq_snap)` | step 4 改为 `is_before(visibility_frontier, sq_snap)` 口径,删 "un-translated" |
| **F-10** | Block §0 NSQ 行(:47)vs §0 I1(:58)/§6.4a step 1(:456) | vector-store 回压与准入合取**互不为否**:credits 足但 NSQ 满时,NSQ 说停、I1 说进 | `47: backpressure = VSQ full OR NSQ full` / `58: admission = VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)` | NSQ 行改为 `VSQ full ∨ (credits < nsLsElem ∧ NSQ full)`,或直接写 = ¬I1 |
| **F-11** | Block §6.2 step 2(:428) | 主体写反:store 侧在 STA 发的是 **RAW query**(`store_addr_writeback`),不是 RAW **registration**(registration 在 LoadUnit s2 → RAW) | `428: drive the RAW registration` / RAW §1.1: `register` caller = LoadUnit s2; `store_addr_writeback` caller = StoreUnit STA s1 | 改为 "drive the RAW **query**" |

### 3.2 intra-uop guard 的站点集合(跨 5 份文件分裂)

| ID | 位置 | 发现 | 证据 | 修法 |
|---|---|---|---|---|
| **F-12** | Block §0 I16(:73)/§7(:482)、PSQ §0、StoreUnit §0、LoadUnit §0(:26)、parent §1.2 W3(:54) **vs** RAW §3.1#1(H12)/`response` §3.2 | ADR §4 原文列**三站点**(forward CAM / RAW query / **RAW registration eligibility**);H12 裁决与 RAW(机制 owner)定为**仅 P1 匹配点**,注册资格 = frontier 测试,"eligibility form" 已 STRUCK。当前 4:1 分裂,parent W3 仍写 "at eligibility" | Block:73 `cflow-vs-cflow matching (forwarding CAM, RAW violation query, **RAW registration eligibility**)` / RAW:19 `**It is NOT a registration-eligibility rule** … The clause "the eligibility form is the same test" is **STRUCK**` | **需裁决**:改 ADR §4 措辞并把 Block/PSQ/StoreUnit/LoadUnit/parent 收窄到 P1-only,或反向推翻 H12 |

### 3.3 前沿定义与命名

| ID | 位置 | 发现 | 证据 | 修法 |
|---|---|---|---|---|
| **F-13** | PSQ §3.8(:193)↔ VSQ §3.6#2 | ADR §10 伴随 #2(addr-ready 前沿在 `barrier ∧ ¬processed` 处停住)**在 PSQ 侧完全缺失**;PSQ 只把 barrier 条款挂在 `visibility` 上,而 VSQ §3.6#2 明写该条款并标注"(PSQ §3.8)" ⇒ 悬引 + 部分落地 | PSQ:193 `st_addr_ready` = … (无 barrier 项);VSQ §3.6#2 `The addr-ready frontier holds at barrier ∧ ¬processed (**a VSQ flag consult, PSQ §3.8**)` | PSQ §3.8 的 `st_addr_ready` 定义补 barrier 合取 |
| **F-23** | parent §3.4(:138)/§1.2a(:43) **vs** LRQ §3.2(:123)/§1.2(:53) **vs** TestbenchInjection §4#4(:72) | `tlb_walk_done` **两套载体语义**:parent 发布单调 **epoch 电平**(`state_tlb_walk_epoch`,`≠` 时重武装),LRQ 按 **walk-id 集合**消费(`tlb_hint_id ∈ tlb_walk_done`) | parent:138 `**Carrier: a LEVEL, not a pulse**`;LRQ:123 `` `tlb_hint_id ∈ tlb_walk_done` `` | 裁决二选一,两侧同步(与 g-P4 同源) |
| **F-24** | LRQ §3.2(:126)/§1.2 **vs** parent §3.4 | `C_SMF` 唤醒的第二个析取项 `promoted(block_ref)` **无发布者**:parent 发布表无 promotion 行,Block §3.6 未列,LRQ §1.2 读表无该行 | LRQ:126 `is_not_before(drain, block_ref) ∨ **promoted(block_ref)** … Both producers are the parent-published frontier/promotion events` | parent 发布表增 `promotion_event`,或改写为 `is_not_before(visibility, block_ref)` |
| **F-25** | parent §3.4(:134) | `st_addr_ready_frontier` 行**两处陈旧**:(a) 缺 barrier 合取项;(b) 消费者清单是 R5 前的(RAW 注册/释放与 LRQ `C_RAW` 已改 visibility;`C_ST`/AMO-DRAIN 按 LRQ §3.2 是 **drain**,不是 addr-ready) | `:134 consumers: RAW §3.1/§3.2 (registration/release), LRQ C_RAW wake, C_ST/C_MA/AMO-DRAIN` | consumers 改为 "LRQ `C_MA` wake";RAW/`C_RAW` 移到 visibility 行;C_ST/AMO-DRAIN 移到 drain 行 |
| **F-38** | parent §3.4(:130–140)+§1.2a(:40)+§6 | parent 自称三条前沿的生产者,但**未写推导/单调规则,也未写 squash 后 re-base**(Block I19: `frontier := min(frontier, redirect_boundary)`);`test_frontier_rebase_min.py` 在家族 P 的 §6 无归属 | 全文无 min-rule;Block I19 点名该测试 | §3.4 增一句推导/单调/min-rule;§6 增该测试归属 |

### 3.4 信用与归属

| ID | 位置 | 发现 | 证据 | 修法 |
|---|---|---|---|---|
| **F-14** | PSQ §3.0(:110)↔ §3.2 / §3.7(:187) | ORB **data-only**(STD-before-STA)entry 的信用取用从未登记:§3.0 明列"四个 mutator"且 "No other site reads or writes the counter",但 §3.2/§3.7 说它"连同其 credit 释放" | §3.0 四 mutator 清单;§3.2 `the data-only entry (**and its credit**) is freed in that same STA path`;§3.7 `including an ORB data-only entry, which is freed here along with **its credit**` | 二选一写死:①不新增 decrement ⇒ 删掉两处 "and its credit";②独立占信用 ⇒ §3.0 增第 5 个 mutator。当前两种解读都会让 `test_credit_owner.py` 的守恒断言失败 |
| **F-15** | `LSQv2_LQSupport_SubBlock_Spec.md:18`(§0)**vs 同文件** §1.1a(:38)/§5/§7 | §0 仍说 `PSQCredits` 计数器算术 "**lives in the parent**",与同文件 §1.1a、ADR §12 R2、parent 已删的 `state_psq_credits` 冲突。fixlog 只改了 §5,漏 §0 | `:18 … lives in the **parent** (LSQParentCL §2/§3.1)` / `:38 it is **the PSQ's counter** …, **read by the parent**` | §0 那行改为 "lives with the PSQ (`free_credits`); the parent reads it combinationally" |
| **F-16** | `LSQv2_LQSupport_SubBlock_Spec.md:32`(§1.1)**vs** PSQ §3.1(:116,H10/C1-9) | PSQ FreeList 的 alloc width 写成 `storeAddrPorts`-derived,与 PSQ 的"一次 `write_addr` 承载一 uop 全部 cflow 集、`psLsElem ≤ MaxFlowNum`"矛盾(2 vs 16) | LQSupport:32 `PSQ = storeAddrPorts-derived`;PSQ:116 `bounded by **psLsElem ≤ MaxFlowNum** … **not** by storeAddrPorts + VStoreAddrPorts` | 改为 `MaxFlowNum`-derived |
| **F-30** | `LSQv2_LoadQueueRAW_SubBlock_Spec.md:126`(§5) | 年龄矩阵归属的**最后一处活残余**:此处写 "the **PSQ's** forwarding age structure",而 VSQ §1.3("its HOME (M6)")、parent §2、LQSupport §3.5/§5、RAR §0 g-P3 全部为 VSQ | `:126 (Distinct from the **VSQ-id age matrix** — that one is the PSQ's forwarding age structure …)` | 改为 "the VSQ's exported age matrix(M6;PSQ 是消费者)" |

### 3.5 load 侧接缝

| ID | 位置 | 发现 | 证据 | 修法 |
|---|---|---|---|---|
| **F-17** | LoadUnit §1.1(:59)+§0(:16)**vs** VectorLSQ §1.1(:47)/Block §3.5(a)(:307)/parent §7(:216) | M18 per-uop 选择器 `uop_idx` **在 LoadUnit 侧从未加入** `execute_vec_load` 载荷,而 parent §7 声称"vector execute ports gain `uop_idx` (M18)"、StoreUnit §1.1 已加 | LoadUnit:59 `(tid, rob_idx, base_vaddr, stride, idx_operand, vma_mask, old_vd)`(无 `uop_idx`);VectorLSQ:47 `(tid, rob_idx, **uop_idx**, base_vaddr, …)` | LoadUnit §1.1 + §0 补 `uop_idx` |
| **F-18** | LoadUnit §3.4 row 6(:158)/§3.5(:171)**vs** LRQ §3.2a(:112)/§3.5(:143) | R5 后"完成后被 nuke 的 load 从 LRQ entry 的 stored VA 重放"**与该 entry 已完成释放矛盾** | LoadUnit:158 `repaired by the RAW nuke … followed by **a replay from the LRQ entry's stored VA**`;LRQ:112 `No hold, no un-freed entry … its entry **frees normally**` | **需裁决**:(a) nuke 后是 IQ/ROB 重取(删掉所有 "from the entry's stored VA",并修 RAW §2 完成后悬空的 `lrq_idx`);(b) 或 nuke 路径保留 entry 到重放完成 |
| **F-19** | LoadUnit §1.1 出处注(:58 末) | 把向量孪生体的 ordering marks 归给 `VecLSQUop` 载荷是**转述错误**:Block §3.5(a) 的 `VecLSQUop` 既无 `sq_snap` 也无 `aq_class`/`strictly_ordered`/`ss_dep` | Block:271–288 的字段表无这些字段 | 指定载体(parent dispatch 快照 / VSQ snapshot queue),或显式扩 `VecLSQUop` |
| **F-20** | LoadUnit §1.2(:65–84)**vs** LRQ §1.1(:37)/§2 **vs** parent W6(:57) | LRQ 的诞生边 `generation_alloc` **在 LoadUnit 侧没有任何端口声明**;parent W6 仍写 "LoadUnit **s2/s3** → LRQ `enqueue`",既未纠 s2 也未加 generation 边 | LRQ:37 `generation_alloc \| LoadUnit/Vector-LDU coalesce stage … **The birth edge**`;parent:57 `W6 \| LoadUnit s2/s3 → LRQ \| enqueue(...)` | LoadUnit §1.2 增 `generation_alloc` 行;parent W6 改 "s3 fate edge + generation birth edge" |
| **F-21** | LoadUnit §1.2(:79)/§3.1a#4(:117)↔ LRQ §2 `mb_link`(:81) | **`mb_index` 在 LoadUnit 无来源**:返回 beat 与 `flow_fault` 都携带它,`generation_alloc` 的 `mb_link` 也要求它,但 LoadUnit 的任何输入都不携带 | Block §3.5(a) 的 `execute_vec_load` 无 `mb_index`;`vec_exec_context` 由 parent W2a 直送 MB | 指定载体:`execute_vec_load` 增 `mb_index`,或 coalesce 级组合读 VectorLSQ `uops[uop_id].mb_index` |
| **F-22** | LRQ §3.1(:97)/§2 `resolved_addr`(:80)/§1.1 `enqueue`(:36) | birth 写 `resolved_addr`"(from the **s1** translation — VA + line PA + bank_map)",但 birth 在 **generation(翻译之前)**;且**没有任何端口把首次翻译的 PA 回写 entry**(`enqueue` 载荷只有 `cflow/cause/block_ref/tlb_hint_id?`) | `:91 … or — for `resolved_addr` — by a fresh translate result on a **re-translation**`(只覆盖重翻译) | 拆为:birth 写 VA+bank_map;新增 s1→entry 的 PA 写入边(命名端口写进 §1.1 与 LoadUnit §1.2),否则 §3.6 的 stale 判据永不成立 |
| **F-27** | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:117`(§3.5)/`:184`(§7)**vs** RAW §3.2#1(:93) | **R5 转述错误(VLQ 不在 R5 fixlog 的 7 文件内)**:仍把 RAW 释放键写成 addr-ready("all older store addresses are ready") | VLQ:117 `stays registered … until ***all older store addresses are ready***`;RAW:93 `is_not_before(visibility_frontier, sq_snap)` | 两处改为 visibility 条件并注明包摄 addr-ready |
| **F-32** | VLQ §3.2#2(:86)/§3.5(:119)**vs** LoadUnit §3.4 row 2(:154) | "a failing or parked uop holds the entry open (**never marked**)" 与 LoadUnit 标量 fault 路径"完成并 `mark_committed`"矛盾 | VLQ:119 `a failing or parked uop **holds its VLQ entry open** (never marked)`;LoadUnit:154 `fault → Complete with exception … fu_real_complete + sb_setReg` | 收窄"failing":标量 fault 属完成并标记;只有"永未完成"的(parked、向量位图填不满)才 hold open |

### 3.6 store 侧接缝

| ID | 位置 | 发现 | 证据 | 修法 |
|---|---|---|---|---|
| **F-28** | StoreUnit §3.2#1b **vs** §1.2 C1-10a | 同一句自相矛盾:"本块在 s1 无法分辨" ⇒ 却"只为 PSQ 报告为 PSQ-resident 的 cflow 发 RAW 槽";而 `write_addr` 返回**无 residency 位**([g-19])⇒ 该选择式发射不可实现 | §3.2#1b `This block **cannot tell the cases apart at s1**, so it fires the slots **the PSQ reports as PSQ-resident**`;§1.2 `the write_addr return … carries entry links, no residency bit` | 改成显式前置条件:(在 [g-19] 落地前)对未取 Nack 标记的槽一律不发 s1 槽,全部交 promotion 事件 |
| **F-29** | StoreUnit §3.4#2/§3.6#2 **vs** §1.3 **vs** PSQ §1.2 **vs** parent §1.2a | 两处**未声明的跨子块读**:(a) `sc_eval` 轮询读 `PSQ-addrValid`;(b) PSQ 排空"从 UQ 记录发高侧"要读 StoreUnit 的 `uq` —— §1.3 声明 "nothing else",parent 读网格无这两行 | StoreUnit:§3.4#2 `gated by sc_rec.valid ∧ **PSQ-addrValid**`;§3.6#2 `uq … keyed by the entry`(违反 §1 的"不得用 entry id 作 key");PSQ §3.5 `issue the high side **from the UQ record**` | parent §1.2a 网格增两行;`uq` 改以 `vsq_id`(+`uop_idx`)为键 |
| **F-31** | PSQ §1.1 `reserve_credits` ↔ parent §3.6#2 | `reserve_credits` 的调用者只写 "Dispatch router (W1)";NSQ 提升也在提升边经同一调用取信用 | PSQ §1.1 `reserve_credits \| **Dispatch router (W1)**`;parent §3.6#2 `credits taken at the promotion edge … through the PSQ reserve_credits call` | 调用者列补 "NSQ 提升(parent §3.6#2)" |

### 3.7 RAR / 违规寄存器

| ID | 位置 | 发现 | 证据 | 修法 |
|---|---|---|---|---|
| **F-26** | parent §3.5 规则 3(:149)+§2 `state_violation_hold` 行 | (a) **极性存疑**:`RAR — only vs an **older-or-equal pending anchor** (a younger RAR retry is held)`;P 家判定方向反了(窗口被覆盖应丢弃**更年轻**的重试)。(b) **状态机不闭合**:未写 class-pending 位的清除事件;held loser 无独立存储;RAR 检测是 s3 **瞬态**寄存响应,下一周期已不存在 ⇒ 可能永久挂起或丢 flushAfter | `:149` 原文;§2 只有 "1 个 payload 寄存器 + sticky 端口" | **需裁决**极性;并补:(i) 清除 = `violation_ack` 且无 held loser;(ii) `state_violation_hold_rar`;(iii) "无源可再断言 ⇒ 丢弃"的终止条件 |

---

## §4 清晰性 / 自包含 / 规范卫生(S3,共 25 条)

### 4.1 自查断言被自身文本证伪(规格集对自身状态的陈述不可靠)

| ID | 位置 | 发现 | 实测 |
|---|---|---|---|
| **F-33** | Block §7(:498)sweep (d) | 声明 `grep -n 'LqIdxW\|bank map'` 应为 **zero hits (spellings unified, L4)** —— 实际 **35** 处命中(`LqIdxW` 5 + "bank map" 30) | `grep -n "LqIdxW\|bank map" LSQv2_*.md \| wc -l` = **35** |
| **F-34** | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:27` **vs** Block §2(:216)/:111/:124 **vs** VLQ:16 | VLQ 有局部宽度定义 `LqIdxW = ceil(log2(VLQSize))`:① 拼写非规范(`LQIdxW`);② 违反 Block §2 的 one-width-home;③ 与 VLQ:16 自称 "no local constants anywhere" **自相矛盾**;④ 直接证伪 Block:216 的"任何 `LSQv2_*` 中都不存在局部 `XIdxW = ceil(...)`" | 见上 |
| **F-45** | `LSQv2_LQSupport_SubBlock_Spec.md:143` | `test_mask_key_width.py` 断言"a grep-level assert that no `ByteMaskW` occurrence survives anywhere in the set" —— 该断言按其字面**永不可满足**(自身就含该词,全集合 5 次命中) | `grep -o ByteMaskW LSQv2_*.md \| wc -l` = **5** |
| **F-46** | `LSQv2_StoreSetCL_SubBlock_Spec.md:119` | 声称 "This was the single occurrence in the set; a reader grepping it now finds nothing" —— `st_addr_ready_ptr` 实际 **3** 处命中 | `grep -o st_addr_ready_ptr LSQv2_*.md \| wc -l` = **3** |
| **F-37** | 全 15 份 | **g-8 的 tombstone 并不存在**。`343ccf84b6` 的提交信息说 "g-8 tombstone → 28 gaps",但 specs 与 fixlog 中 `g-8` 均 **0 命中** | `grep -c "g-8" LSQv2_*.md ../reviews/fixlog_2026-10-05-gateABC-consolidated.md` 全 0 |

### 4.2 gap 状态标注不一致

| ID | 位置 | 发现 | 修法 |
|---|---|---|---|
| **F-39** | PSQ §8(:274)**vs** StoreUnit:262 / VSQ:229 | g-14 三家状态文本不一致:另两家写 "**Status after the H6/C1-8 fix:** … recorded, not pending",PSQ 仍以 "confirm the re-key" 收尾 ⇒ 读起来仍待裁决 | PSQ:274 追加同款 Status 句 |
| **F-40** | StoreUnit:263 / Block §4 row 13 | g-15 被记为 "answered by text",实际**仍有未裁决残余**(element→cflow map builder 归属);fixlog 的 "candidates to close" 属过度陈述 | 拆为 closed(attribution)+ open(map builder owner) |
| **F-41** | VectorLSQ §8#9(`[FLAG:]`) | 声称 "Block §3.5(a) 的 `VecLSQUop` 清单没有 `field_idx` 行、`chunk_idx` 在 15 份中无任何 live 文本" —— **本提交已不成立**:`343ccf84b6` 同批在 Block:279/282 落地了 `field_idx: int` 与 `chunk_idx: int` | 删该 FLAG;§8#9 改为"已由本提交闭合"(否则下一轮评审会据错误陈述重复开 gap) |

### 4.3 悬挂 / 错引 / 未定义

| ID | 位置 | 发现 | 修法 |
|---|---|---|---|
| **F-44** | `LSQv2_LQSupport_SubBlock_Spec.md:38` | `§1.1a` 被引用 **7** 次(:7/:18/:38/:130/:147/:151 + PSQ:74),但 LQSupport **没有** `### 1.1a` 标题,只有一行加粗伪小节 | 提升为真实 `### 1.1a` 标题(对齐 parent 的 `### 1.2a`) |
| **F-47** | PSQ §3.5/§6/§4、StoreUnit §3.7/§3.3#1 | `allValid` 作为排空资格项与 `write_data` 目标态被反复使用,但 PSQ §2 只定义 `addrValid`/`dataValid`,**全文件无处定义 `allValid`** | §2 ctrl 表加一行 `allValid := addrValid ∧ dataValid` |
| **F-48** | VSQ §0(:16 与 :18) | §0 有两条几乎逐字重复的 **R1 AMENDED** 子弹;第二条缺 placeholder carve-out 与 (d) 活性结论 | 合并为一条 |
| **F-49** | VSQ §1.1 / §2 | `enq_alloc` 载荷的 `is_placeholder_anchor` 在 §2 无存储、无消费者、无定义;`nsLsElem` 行的 "placeholder-anchor = the applicable rule" 未定义 | 定义二值语义(FENCE vs aq-load anchor)或删字段 |
| **F-50** | RAW §1.1(:39–40) | 两个**未定义、未被消费**的 payload 字段:`sq_alloc`(v1 遗留)与 `is_cbo_line?`(§3.1#2 存字段清单里没有) | 删 `sq_alloc`;`is_cbo_line?` 补语义或删 |
| **F-51** | `LSQv2_TestbenchInjection_Spec.md:72` | `addr_ready_frontier_sample` **名实不符**(描述的是 `drain_frontier ≥ sq_snap` 的 AMO-DRAIN 证明);且 R5 后 RAW §6 的三个关键测试(ORB-驻留 / TLB-miss / last-blocking-store)依赖 **visibility** 前沿,TB **没有对应采样器** | 改名 `drain_frontier_sample`;新增 `visibility_frontier_sample` |
| **F-52** | VectorLSQ §3.4 末段 | "segment flows target `(field_idx, e)`'s field offset per the register layout (**MergeBuffer §2**)" —— MergeBuffer §2 是 Slot State 表,**没有任何段寄存器布局** ⇒ 悬引 | 改为指向 rename 的段寄存器分组,或补一张 minimal 偏移表 |
| **F-53** | VectorLSQ §1.1 | `accept_vec_uop` 同时收/发 store 与 load uop(载荷含 `is_load`),但每周期上界只写 `≤ VLoadPorts`,无 store 侧项,也未说明是共享端口 | 上界改 `max(VLoadPorts, VStoreAddrPorts)` 并显式写"one shared port" |
| **F-54** | MergeBuffer §3.1#2 / §2 `elem_valid` | "按字节键到达即置该元素 `elem_valid`" 依赖一个**未写出的不变量**:元素 ≤8 B 且 EEW 自然对齐(ADR §7 raise)⇒ 元素永不跨 64 B 行 ⇒ 永不被拆到两个 cflow | §2 补一句该不变量(并注明若放开向量非对齐须改为 per-byte valid 再聚合) |
| **F-55** | VectorLSQ §3.4(全节) | VectorLSQ 拥有全部寻址公式,却**完全不提** ADR §7 的向量非对齐 raise(`grep misalign` 两文件 0 命中),也没说 whole-chunk 的 `base+8·slice` 是否需 8 B 自然对齐 | §3.4 表下加一句:非自然对齐 ⇒ 抛错而非拆分 |
| **F-56** | parent §3.4 visibility 行(:136) | 引用的消费者小节号错:`RAW §1.2/§3.1` —— RAW §1.2 是 Outputs,读行在 **§1.3** | 改为 `RAW §1.3/§3.1/§3.2` |
| **F-57** | PSQ §2 **vs** VSQ §2 | ADR §3 的"VSQ entry 持有链表头"只落在 PSQ 一句话里且**引错小节**(写 §3.6,应为 §3.1);VSQ §2 状态表**没有该字段**,而 StoreUnit §2/§3.5 又要"经 VSQ 链表头"取 element→cflow 映射 | VSQ §2 增 `psq_link_head`;PSQ §2 引用改 §3.1 |
| **F-58** | Block §6.1 step 6(:423) | load 侧的 R1–R3 镜像只写了 **R2** 类比(failing/parked 挂住 VLQ),**R3 类比**(load 自身 fault / `vleff` 的 `vl` 截断取消更年轻兄弟 uop)未落 | 补一句 R3 类比 |
| **F-59** | Block §3.5(a) | ADR §12 R1 明列的落地目标 "Apply: **Block §3.5(a)**/§6.3 …" **未落**:`sq_snap` 在 §3.5(a) 区间(:269–302)**零出现** | §3.5(a) 增一条契约断言 |
| **F-60** | LoadUnit §1.1(:58) | `sq_snap` 只写 "= a VSQ id (I17)",**未写 pre-own-reserve 采样点** —— 而 §12 R1 的落地清单点名 LoadUnit §1.1(另一处 §3.9 已给证明) | §1.1 补"= 该 instruction dispatch 位置、**自身 SQ/LQ 预留之前**的 VSQ 分配前沿" |
| **F-61** | VSQ §3.3 step 4 ↔ PSQ §1.1 | VSQ 说"等 PSQ 的 ack 才退出 recovery",但 PSQ `redirect_clean` **无响应面** | 删除 "waits for its ack",或在 PSQ §1.2 声明 `clean_done` 脉冲 |
| **F-62** | Block §0 ORB 行(:46) | "entries lacking address or data **prefer to stay**" **缺宾语**:留在 ORB(不参与提升)还是留在 PSQ(不被驱逐)?两种读法导向相反的 swap 策略 | 补宾语 "prefer to stay **in the ORB**(not promotion candidates)",与 PSQ §3.6 逐字对齐 |
| **F-63** | Block §6.1 step 1 / §3.1 #1 | LoadUnit §3.1#1 的 "three-way" 对齐分类**漏掉行内非对齐**这一类(#6 引入、语义独立:原生一个 cflow、不拼接),读起来像被并入 "aligned" | 三处统一成四类:aligned / in-line-misaligned(原生)/ line-crossing head / vector-unaligned→raise |
| **F-64** | Block §2.1(:136–137) | `uopNum` 公式在 segment/widening 组合下可达 64(LMUL=8,nf=7),而 `uopNum_max = 8` 正是 `VStdEntries`/`VecUopEntries`/`MergeBufferSize ≥ 8` 的**定尺基准**;张力暴露给读者但未标 [GAP] | 加显式注:若 decode 可超 8,则 §2.2/§2.6 定尺基准失效;或标 [GAP] |

### 4.4 变更史残留(违反"作废项只留一行 supersession note")

| ID | 位置 | 发现 | 修法 |
|---|---|---|---|
| **F-65** | Block §6.1 step 6(:423)、§4 row 13(:352)、§3.1(:248)、§2.1(:137)、§2 width 表(:122)、§8(:528)、§7(:498) | **7 处**残留叙事性变更史,内嵌评审 ID(M1/M2/L8/S1/L2)与 "previously / now / when the agents apply" 措辞 | 全部改为无时态的规范性陈述,移除评审 ID |
| **F-66** | LoadUnit §1.3/§3.4/§3.5/§5/§6/§7(:88/:159/:161/:171/:237/:263/:276) | row-6b 作废在 **6 个位置**复述(含 strike 行 + 200 字 note + §5 bullet + §7 bullet + 测试重定) | 保留 §3.4 一行 supersession,删除/压缩其余 4 处 |
| **F-67** | LSQParentCL:216(2184 字符单行)、LQSupport:147(1218)、TestbenchInjection:99(1685) | 三条单行 supersession 过长(内压 13 / 5 项修正清单) | 拆为多条短 note 或移到 §8 delta 表 |

> **注:** 机械扫描确认:TODO/FIXME/XXX = 0;跨行 `~~` 删除块 = 0(86 个 token 全部同行闭合)。**这一点是 PASS 的**,问题只在上面列出的词条复述。

---

## §5 笔误级(S4,共 13 条)

| ID | 位置 | 发现 | 修法 |
|---|---|---|---|
| F-68 | Block §2.4(:188) | 反引号错位:`, PSQSize=16, ...` 被吞进 code span | 修正配对 |
| F-69 | Block §2(:124) | 同一句连续重复两遍 | 删一份 |
| F-70 | Block §1(:95)vs §1 gloss(:103) | "v2 cause set" 位置两处不同指向,且 "§3" 不准确(定义在 LRQ **§0**) | 改为 "§0(set)+ §3.2(wait/wake)" |
| F-71 | LRQ §1.1(:37) | 载荷字段名 **`cf_low`** 为笔误(应为 `cflows`),全目录仅此 1 处 | 改 `cflows` |
| F-72 | LoadUnit:90,:220 | `(their §4s)` —— 小节号混入英语复数 s | 改 `(their §4)` |
| F-73 | StoreUnit:69 | 4 列表格中该行有 **6** 个 `|` ⇒ 多出一列,渲染错位 | 删多余 `|` |
| F-74 | parent §1.2(:31–33) | "Rows W1–W18 **above**" —— W 表在其**下方**,且无自己的小标题 | 改 "below";W 表加 `### 1.2b`,首列改 `W#` |
| F-75 | RAW §1.2/§3.1 引用 | parent §3.4 visibility 行引 `RAW §1.2/§3.1`,应为 §1.3 | 见 F-56 |
| F-76 | StoreSetCL:64 vs :84 | LFST 字段拼写不一致:`sq_idx` vs `vsq_id` | 统一 `vsq_id` |
| F-77 | PSQ §3.6 | evict-youngest 论证措辞错:"被驱逐项是**在飞 cflow 中最新**的那个"(新来的比它更新);结论(PSQ 保住最旧)仍成立 | 改为"PSQ 始终持有在飞 cflow 按 VSQ-id 序的**前缀**,一次 swap 只移除该前缀最年轻者" |
| F-78 | MergeBuffer §3.1#2 | "a masked-off element's arriving byte is written but never gates completion" 与 §2"masked-off 不产生 cflow/LRQ entry"矛盾 | 删该从句 |
| F-79 | MergeBuffer §3.2#6 | "the slot carries its `uop_idx` **implicitly via `entry_id`**" —— 不能由 `entry_id` 反解 `uop_idx` | 仲裁键改 `(rob_idx, entry_id)`,注明 VLQ 按 uop 程序序分配故与 `uop_idx` 序等价 |
| F-80 | PSQ §1.2/§3.4 ↔ VSQ §1.2/§1.3 | R5 两个 retire-gate 事实三种拼写:`raw-check-complete` / `check_complete` / `check-complete` | 统一(建议 `raw_check_complete`) |
| F-81 | PSQ §3.8 / VSQ §0·§3.8 **vs** RAW/LRQ/StoreUnit | 前沿名在 store 家族用裸名(`st_addr_ready`/`drain`/`visibility`),load 家族用 `*_frontier`,StoreUnit 混用 | 全集合统一为 `<name>_frontier`(Block §0 是词汇权威) |
| F-82 | TestbenchInjection:72,:99 | 第 4 个 frontier 拼写 `addr_ready_frontier_sample`,名实不符 | 见 F-51 |

---

## §6 机械扫描实测(可复现)

**命令前缀:** `cd /z/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl`

### 6.1 行尾卫生 —— **PASS**

`tr -dc '\r' < f | wc -c` 与 `od` 逐字节复核:15 份 **CR = 0**;`git ls-files --eol` 全部 `i/lf w/lf`。
> 陷阱:此环境下 `grep -c $'\r$'` 会退化成匹配每行(返回行数),**不可用**;必须用 `tr -dc '\r'` 或 `od`。

### 6.2 作废术语残留 —— 实质 PASS,但 2 处自我否定断言(F-45/F-46)

| 术语 | 出现 | 删除线 | 删除/退役说明句 | 活用法 |
|---|---|---|---|---|
| `state_psq_credits` | 9 | 1 | 8 | **0** |
| `ByteMaskW` | 5 | 1 | 4 | **0**(F-45) |
| `sc_released` | 10 | 2 | 8 | **0** |
| `st_addr_ready_ptr` | 3 | 0 | 3 | **0**(F-46) |
| `st_addr_ready_vec` | 4 | 0 | 4(phantom/DELETED) | **0** |
| `numLsElem` | 6 | 1 | 5 | **0** |
| `mark_range_committed` | 6 | 2 | 4 | **0** |
| `set_can_wb_range` | 1 | 0 | 1 | **0** |
| `paddr2` | 11 | 3 | 8 | **0** |
| `reg_offset` | 6 | 0 | 6 | **0** |
| `flow_map` | 2 | 0 | 2 | **0** |
| `vec_inactive` | 9 | 3 | 6 | **0** |
| `is_fence_store` | 1 | 0 | — | **冻结 v1 端口参数,允许** |

`343ccf84b6` 声称的"全部零活用法"**属实**(本轮通过)。

### 6.3 命名统一性 —— **FAIL**

- `uop_id := (entry_id, uop_idx)` —— 8 个文件**逐字一致** ✓
- `sq_phys_idx` ≡ VSQ id —— Block/PSQ/StoreUnit/VSQ/StoreSetCL **五处一致** ✓(g-14 实质收敛,仅状态文本不一致 → F-39)
- VSQ-id 键空间**三个在用拼写**:`vsq_id` 129 / `sq_phys_idx` 57 / `sq_idx` 55(F-76)
- frontier 命名:`visibility_frontier` 29 / `drain_frontier` 15 / `st_addr_ready_frontier` 12 / `addr_ready_frontier_sample` 2(F-81/F-51)
- **RAW §0:21 自相矛盾**(F-01)
- Block §7 sweep(d) 声称 zero hits,实测 **35**(F-33)

### 6.4 参数表一致性 —— 取值 PASS,断言 FAIL

| 参数 | parity(VLEN=128)/ scaled | 归属一致 |
|---|---|---|
| `VLQSize` | 120 / 24 | ✓ |
| `VSQSize` | 128 / 32 | ✓ |
| `PSQSize` | 64 / 16 | ✓ |
| `LRQSize` | 120 / 24 | ✓(独立旋钮) |
| `RARSize` | 96 / 24 | ✓ |
| `RAWSize` | 56 / 12 | ✓ |
| `MergeBufferSize` | 16 / 8 | ✓ |
| `VStdEntries` / `VecUopEntries` | 8 / 8 | ✓ |
| `PSQCredits` | `PSQSize + ORBSize` | ✓(单一归属 PSQ) |
| `MaxFlowNum` | `VLEN/8` | ✓ |
| `ORBSize` / `NSQSize` / `MaxThreads` / 向量 LFST CSR | **TBD** | 均已标 gap ✓ |
| `LRQSize == VLQSize`、`VSQSize == PSQSize × N` | — | 6 + 1 处**全部**为删除线 + SUPERSEDED ✓ |

**无取值冲突。** FAIL 项是 VLQ:27 的局部宽度定义证伪了 Block:216 的全局断言(F-34)。

### 6.5 悬挂引用 —— 路径 PASS,§ 引用 FAIL

- markdown 路径链接:**90** 处引用、**39** 个唯一目标、**0 失效**;文本引用 **20** 个 ADR 编号,**全部**有对应文件 ⇒ `343ccf84b6` 声称的 "Block header's 10 dead ADR links are fixed" **证实为真** ✓
- § 引用问题 3 处:F-44(`§1.1a` 无标题)、F-70(`§4s`)、PSQ:269 无限定词引用 `§3.1a`(PSQ 自身无 3.1a,而 StoreUnit/LoadUnit 都有 ⇒ 指向歧义)

### 6.6 变更史残留 —— PASS(3 处词条复述除外)

`TODO`/`FIXME`/`XXX` = 0;跨行 `~~` 块 = 0;28 条历史叙述**全为单行**。超标项见 F-65/F-66/F-67。

### 6.7 gap 清单复核 —— FAIL

- **g-8 tombstone 不存在**(F-37)
- g-14 三家状态文本不一致(F-39)
- g-15 过度陈述关闭(F-40)
- **g-V1 严重度被低估**(实为活性阻断 → F-04)
- **g-V7 前提已被证伪**:不存在"per-slice cflow"(whole-chunk 对齐时 VLENB 字节各占一个 bank、无冲突 ⇒ 合并成 **1 个** cflow),需按合并后的单 cflow 键集合重写后再裁决截断粒度
- 其余 27 条 + 新增 10 条(g-5a/g-16/g-17/g-18/g-19/g-19b/g-V10/g-dealloc-source/g-P4/S1a)**全部仍开放**;另出现两个清单外新 ID:`g-V4-adjacent`、`g-R5-facts`

### 6.8 编号 / 表格 —— 基本 PASS

15 份 top-level `0..8` 连续(Block 到 9),缺号 0、重复标题 0。114 个表格中 **1** 个行列数错位(F-73)。

---

## §7 明确核实为"已正确落地"的高风险项(防止下一轮重复开 gap)

以下各项曾被怀疑,本轮**实测为真**:

1. **§13 R6 真的写成硬 raise** —— VectorLSQ §2(`nf = v_nf()+1` 的 Spike 论证)+ §3.1#1 契约断言表 + `test_nf_encoding.py`(既断言 raise 也断言非 segment 的 `nf=0` 正常接受)。**不是**"等价 UNIT_STRIDE"。
2. **§13 R5 的 row-6b park 真的被删** —— LoadUnit §3.4 strike 行 + §3.5 + §5 + §7 一致;全集合无活态 "visibility completion gate";park 语义只剩 D-Cache 等待(row 5)。
3. **§12 R2 的 parent `state_psq_credits` FF 真的被删** —— 父块 §2 删除行 + §1.2a + §3.1 + §6 census;所有 `state_psq_credits` 命中都在退役说明句内。
4. **§12 R3 的 LRQ generation 分配真的落地** —— LRQ §1.1/§3.1/§4/§7 一致;s3 只是 fate 边。
5. **§12 R4 的 RETIRE vs FREE/DEALLOC 真的落地** —— VSQ §2 三指针 + §3.2#1a/#1b + `test_r4_retire_vs_free.py`;旧 `VSQ:94` 规则已 struck。
6. **§12 R1 的 AMO-DRAIN 环真的被打破** —— LoadUnit §3.9 给出证明;PSQ §3.3 的 "drained entry is never a candidate" 与之对上。
7. **§13 ORB-无排空活性不变量的闭合性推演成立**(仅论证措辞错,F-77):总 entry ≤ `PSQSize+ORBSize` 且 `nsLsElem` 在 dispatch 已扣 ⇒ 新 uop 的 cflow 总有空位;evict-youngest 只移除 PSQ 前缀最年轻者 ⇒ 最旧 in-flight cflow 恒在 PSQ ⇒ 最旧 store 恒 `cflow-resident` ⇒ retire→drain→腾位→promote,**单调、无死锁**。
8. **Q-10 统一律(任何 flow ≤ 64 bit)与 cflow 模型不冲突** —— 两层独立:flow ≤64 bit 是静态计数/寻址单位,cflow ≤64 B 是行内合并后的传输单位;VectorLSQ 始终用 "flows" 表述、只在 §3.4 末段明确"一 cflow 字节集非连续范围"。**混淆只出在 MergeBuffer**(F-31)。
9. **CRLF=0/CR=0 全 15 份**;**全部 90 条路径链接与 20 个 ADR 编号零失效**;**13 个主要参数取值无冲突**。

---

## §8 需架构师裁决清单(11 条)

| # | 议题 | 关联 finding | 建议 |
|---|---|---|---|
| **Q-A** | intra-uop guard 的站点集合:ADR §4 的三站点(含注册资格)vs H12 的 P1-only | F-12 | **必须裁**。当前 4:1 分裂;建议改 ADR §4 措辞并收窄 4 份文件 |
| **Q-B** | nuke 后重执行的地址来源:IQ/ROB 重取 vs 保留 entry 至重放完成 | F-18 | 建议 (a) IQ/ROB 重取(ADR §13 的 "stored VA" 措辞随之修订) |
| **Q-C** | 向量 uop 的 `sq_snap` / ordering marks 载体(`VecLSQUop` 不携带) | F-19 | 建议 parent dispatch 快照或扩 `VecLSQUop` |
| **Q-D** | `tlb_walk_done` 载体:monotonic epoch level vs walk-id 集合 | F-23(与 g-P4 同源) | 建议 epoch level(与 parent/TB 现文一致),LRQ §3.2 改 |
| **Q-E** | `promoted(block_ref)` 的发布者 / `C_SMF` 唤醒第二析取项 | F-24 | 建议改写为 `is_not_before(visibility, block_ref)`(PSQ §3.6 已说 promotion 推进 visibility) |
| **Q-F** | RAR class-pending 的丢弃极性 + 状态机闭合条件 | F-26 | 极性与"清除事件/held-loser 存储/无源终止"三条一并裁 |
| **Q-G** | ORB data-only entry 是否独立占一个信用 | F-14 | 建议"不新增 decrement(它占用已预订的 nsLsElem 池)",删掉两处 "and its credit" |
| **Q-H** | 取消路径 `nsLsElem` 归还的载体 | F-05 | 建议 VSQ 求和并随 `redirect_clean` 携带 |
| **Q-I** | load uop 记录的释放条件(g-V1,实为活性阻断) | F-04 | 建议 = `execute_vec_load` accept |
| **Q-J** | 跨行标量高侧 Nack 处置 + 低侧重译成功后的高侧重注入 | F-08 | 建议允许"管线半重发"(与 B-7 的 entry-driven 重试并列) |
| **Q-K** | 迟到 beat 的识别键是否加 `entry_id` | F-03 | 建议加(与 LoadUnit §1.2 同批改) |

**另需顺带裁定的既有 gap**(本轮确认仍开放,且其中 2 条已是实现阻塞):
- **g-5 / g-5a**(beat 载荷 vs 冻结 64-bit `StoreToDCacheReq.data`)—— 冻结端口问题,F-1 类,**阻塞 PSQ 排空实现**
- **g-10**(`barrier_processed` 的 setter 仍 TBD)—— **若未决,§3.6#4 的"未处理占位挡住 retire walk"是 ROB 头永久停顿的潜在路径**
- **g-R5-facts / g-dealloc-source**(VSQ retire walk 消费的三个 PSQ 事实**没有承载面**,parent W 表无对应行)—— **已是实现阻塞**
- g-2/g-3/g-4/g-6/g-7/g-9/g-11/g-12/g-13/g-16/g-17/g-18/g-19/g-19b/g-V3/g-V4/g-V6/g-V7/g-V8/g-V9/g-V10/g-L11/g-L12/g-P1/g-P2/g-P3/g-1/g-V2(closed)/S1a

---

## §9 建议的修复波次

### 波次 1 —— 阻断级(实现前必须完成)

1. **F-01** RAW §0:21 release 条件改 visibility(一行;影响最大的单点)
2. **F-02** PSQ §3.8 `visibility` 定义补 check-complete 合取
3. **F-03** MergeBuffer 迟到 beat 过滤键改 `entry_id`(+ beat 载荷,与 LoadUnit §1.2 同批)
4. **F-04** VectorLSQ load 记录释放条件就地裁决并写入(升格 g-V1)
5. **F-05** 取消路径 `nsLsElem` 归还载体(裁决 Q-H 后落 PSQ §3.7 + VSQ §3.3 + `redirect_clean` 载荷)
6. **F-06** LRQ `rar_reg` 生命周期与 RAR §3.3 对齐(去 "dies with it";birth 写 None)
7. **F-07** LRQ stale 重翻译的选择类 + 运输路径
8. **F-08** StoreUnit 跨行高侧 Nack / 重注入规则
9. 同时修掉 3 条被证伪的声称:**F-37**(g-8 tombstone)、**F-33**(Block §7 sweep(d) 阈值)、**F-34**(VLQ 局部宽度)

### 波次 2 —— 接缝一致性(S2,22 条)

按主题分派,避免跨文件竞争:
- **前沿组**:F-13 / F-23 / F-24 / F-25 / F-38 / F-81(前沿定义、barrier 合取、载体、发布者、re-base、命名)
- **信用与归属组**:F-14 / F-15 / F-16 / F-30 / F-31
- **load 组**:F-17 / F-19 / F-20 / F-21 / F-22 / F-27 / F-32
- **store 组**:F-28 / F-29 / F-11
- **Block 组**:F-09 / F-10 / F-12(需先有 Q-A 裁决)
- **违规组**:F-26(需先有 Q-F 裁决)

### 波次 3 —— 卫生清扫(S3/S4,38 条)

F-39/F-40/F-41(gap 标注)、F-44/F-47/F-48/F-49/F-50/F-52/F-57(未定义/悬引)、F-51/F-53/F-54/F-55/F-56/F-58/F-59/F-60/F-61/F-62/F-63/F-64(补陈述)、F-65/F-66/F-67(变更史)、F-68…F-82(笔误)。

### 波次 3 完成后的验收建议

把下面 5 条做成**可复现的 grep 断言**,写进 Block §7,取代现有的、被自身证伪的 sweep 清单:

| # | 断言 | 当前实测 |
|---|---|---|
| 1 | `visibility` 的每一处定义都含 "PSQ-resident ∧ check-complete" | FAIL(PSQ §3.8) |
| 2 | `grep -n 'st_addr_ready_frontier'` 在 RAW 中出现次数 = 0(除退役说明) | FAIL(RAW:21) |
| 3 | 每个 `XIdxW` 都解析到 Block §2 宽度表,无局部 `ceil(log2(...))` | FAIL(VLQ:27) |
| 4 | 前沿命名 100% 为 `<name>_frontier` | FAIL(4 种拼写) |
| 5 | 每条 `[g-N]` 在 Block §8 有一条 tombstone 或 open 行,且 g-8 有 tombstone | FAIL(g-8 无) |

---

## 附录 A · 各评审 agent 的覆盖范围

| Agent | 覆盖文件 | 字节 | 主要产出 |
|---|---|---|---|
| BLOCK | `LSQv2_Block_Spec.md` | 117 KB | B-01…B-16(本报告 F-09/F-10/F-11/F-12/F-33/F-37/F-59/F-62/F-64/F-65/F-68/F-69/F-70) |
| STORE | PSQ / VSQ / StoreUnit | 166 KB | ST-1…ST-18(F-02/F-05/F-08/F-13/F-14/F-28/F-29/F-31/F-47/F-48/F-49/F-57/F-61/F-77/F-80/F-81) |
| LOAD | LoadUnit / VLQ / LRQ | 138 KB | L-01…L-21(F-17/F-18/F-19/F-20/F-21/F-22/F-06/F-07/F-27/F-32/F-63/F-66/F-71/F-72) |
| VECTOR | VectorLSQ / MergeBuffer | 84 KB | V-1…V-13(F-03/F-04/F-31/F-41/F-52/F-53/F-54/F-55/F-78/F-79) |
| PARENT-SUPPORT | LSQParentCL / LQSupport / RAR / RAW / StoreSetCL / TestbenchInjection | 178 KB | F-P1…F-P17(F-01/F-12/F-15/F-16/F-23/F-24/F-25/F-26/F-30/F-38/F-44/F-45/F-46/F-50/F-51/F-56/F-74/F-76) |
| CROSS | 全部 15 份(机械扫描) | 691 KB | S-1…S-8(F-33/F-34/F-37/F-39/F-40/F-45/F-46/F-73 + 8 项实测数据表) |

## 附录 B · 本次评审的局限

- **纯文档评审**:两个提交都是 docs-only,没有可对照的实现或测试执行结果。所有"活性/死锁"结论是**规格文本的推演**,不是实测。
- 未对 `src/cpu/pyo3/pymtl3/o3/` 下的模型代码做任何核对(本次范围不含代码)。
- 未重跑 `343ccf84b6` 声称的 CRLF / 术语扫描之外的自动化检查(项目内无可执行的 spec lint)。
- 3768 行规格 + 33 KB ADR 的人工评审在单轮内完成;建议波次 1 修复后再做一轮**针对性复审**(只审改动处 + 相邻接缝),而不是重跑全量。
