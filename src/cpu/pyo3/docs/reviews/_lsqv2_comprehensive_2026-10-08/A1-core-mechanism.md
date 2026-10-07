# A1 — 核心机制（ADR §1–§11）跨文件保真度

Baseline: `27a31556db` · worktree clean · 2026-10-08

Authority: `docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` **§1–§11（lines 21–120）**；
跨文件一致性判断时以 §12–§20 的后续裁决为裁判（§4 的"三站点"枚举即被 §14 G-5 缩减）。

files read (full or section-scoped): ADR lines 1–130 + §14/§20 定点核证；`LSQv2_Block_Spec.md` §0/§1/§2/§8；
`LSQv2_PhysicalStoreQueue` §8 + §0–§3.6 定点；`LSQv2_VirtualStoreQueue` §8 + §0/§1.1/§2 定点；
`LSQv2_StoreUnit` §8 + §3.1a/§3.2/§3.6 定点；`LSQv2_MergeBuffer` §7/§8；`LSQv2_LSQParentCL` §1.2a/§1.2b/§3.2–§3.4/§8；
`LSQv2_VectorLSQ` §4/§5/§8 定点；其余 8 个文件以 grep 定位 + 命中段落读。
grep runs: 17（按机制逐条检索，非按文件）。

## Summary (≤10 lines)

- §1–§11 的**核心机制在这 15 个文件里落地程度很高**：层级/cflow、free-list PSQ + 分派预留 + STA 释放、VSQ-id 年龄 + 年龄矩阵、
  line+bitmap 统一键、ORB 双向换入换出 + visibility 前沿、NSQ 仅向量、VLQ per-uop / LRQ 作为 load 的 PSQ+ORB、
  单地址 PSQ entry、R1/R2/R3、StoreSet/MDP、aq/rl/FENCE、v1 遗留项 —— 全部在"必须出现的文件"里出现，且跨文件命名一致。
- **已废止模型的残留为零**：`vec_inactive` / `paddr2` / `UnalignQueue` / `uq_pending` / `xhold` / per-flow PSQ-slot /
  标记束 / `numLsElem` —— 全集中的每一处命中都在明确的 struck / superseded / deleted 语境中，无功能性残留（详见 Coverage）。
- **`seqnum` 禁令成立**：全集仅两处功能性提及（MergeBuffer `alloc_slot` 的冻结直通、VSQ/VLQ 的冻结端口名），两处都显式声明"功能惰性 / ≡ rob_idx"。
- 未发现 B 级（会导致实现错误或死锁）的机制缺陷。
- 发现的问题集中在**"已裁决但文本仍呈现为开放"**（§20 两道机械闸门之一）与**跨越 §4/§14 G-5 的站点数分裂**。
- 3 条 M（1 条跨文件站点数矛盾 + 2 条 live-open-flag 普查命中），3 条 m（引用/命名/归属）。
- 端口接缝矩阵（闸门二）抽查了 8 条 §1–§11 创建的接口，载荷名、顺序、界限两侧一致，无孤儿生产者/消费者。
- ILD：本单元只做静态文本保真度审查，未做实现级交叉验证（未读 `pymtl3/` 代码、未跑测试）。

## Findings (B / M / m)

### M

**A1-M1 — 跨文件分裂：intra-uop 守卫的"站点数"在 VectorLSQ 是 3，在其他 5 个文件是 2**
Authority: ADR §4（line 47：forward CAM / RAW query / RAW registration eligibility，**三**站点）与 §14 **G-5**（H12：**两**站点，
registration-eligibility 站点 struck）—— 后者为后出裁决，且被 5 个文件一致采用。
Evidence (VectorLSQ — 唯一的"三"):
- `LSQv2_VectorLSQ_SubBlock_Spec.md:164` — "the intra-uop match guard (I16 — line match ∧ bitmap overlap ∧ different VSQ uop, **at all three match sites**) is the PSQ/RAW sites' rule, not this block's"

反证（同集合内 5 个文件均为"两"）：
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:18` — "(The former third site, "RAW **registration** eligibility", is **struck**…"
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md:17` — "**MATCH SITE ONLY (H12)**"; `:93` — "registration eligibility is the frontier test **ALONE**"
- `LSQv2_LoadUnit_SubBlock_Spec.md:26` — "**the site set is TWO, not three**"
- `LSQv2_LSQParentCL_SubBlock_Spec.md:57` — "**the intra-uop guard's site is the RAW query P1 only** — registration eligibility is the frontier…"
- `LSQv2_Block_Spec.md:557` — "the intra-uop guard **at both match sites** (ADR §14 G-5 — the registration-eligibility site is d[issolved])"

Verified: yes（grep 命中 + 逐文件读）。
Why it matters: ADR §4 正文（本单元授权范围）仍列三站点，故 VectorLSQ 按 §4 字面并不算错——但集合已按 §14 G-5 统一为二，
VectorLSQ 是唯一的落后者；一个只读 VectorLSQ 的实现者会在已被 struck 的第三个站点上建守卫，与 RAW §3.1 的
`is_before(visibility_frontier, sq_snap)` 单独裁定式叠加，构成未裁定的双重条件。
Must fix: `LSQv2_VectorLSQ_SubBlock_Spec.md`（改"two match sites"并引用 ADR §14 G-5/H12）；
若架构师认为 §4 的枚举应保留，则改为修 ADR §4 并在 PSQ/RAW/LoadUnit/parent/Block 五处同步（不推荐——G-5 已裁定）。

---

**A1-M2 — live-open-flag 普查命中：PSQ §8 把 StoreUnit 的 residency-notice 呈现为"仍开放"，StoreUnit §8 已记为 CLOSED**
Authority: ADR §20 闸门一（已裁决但文本仍呈现为开放的语句即为发现）；机制裁决见 ADR §20 `W4a/W4b` 调和 + C1-10a。
Evidence (PSQ — 呈现为开放):
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:356` — "§3.2/§3.9 of the StoreUnit **leave the residency notice open**: the StoreUnit fires RAW at s1 only for cflows "the PSQ reports as PSQ-resident", but `write_addr`'s return carries entry **links**, no residency bit. **That is the StoreUnit's flag**…"

反证（StoreUnit 记为 CLOSED）:
- `LSQv2_StoreUnit_SubBlock_Spec.md:303` — "**[g-19 — CLOSED …]** … **Resolution: the return IS the discriminator, per slot and typed.** `write_addr` returns one allocated entry id per slot and those ids are **structure-qualified** — `ps_idx` … `orb_idx` … so this block fires site 1 **for every slot returned as a `ps_idx`** and nothing for an `orb_idx` slot"

Verified: yes（两侧 §8 均读原文）。
Why it matters: §5/§4 的 RAW 三站点分工（site 1 StoreUnit、site 2/3 PSQ）正是靠这个判别式划分；PSQ §8 一句"仍开放"
会让实现者认为该判别式未裁定，从而不敢按 `ps_idx`/`orb_idx` 分派，退回到被否掉的 (β) 读法（对所有已翻译 cflow 全发火）。
Must fix: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §8 `[g-19-carry]` 行改为引用 StoreUnit §8 `[g-19]` 的 CLOSED 结论
（保留"两侧旗标不可混淆"的说明），或在该行补一句"两侧均已 CLOSED"。
（StoreUnit 侧无需改动——其 §8 与 §3.2 #1b/#5 已自洽。）

---

**A1-M3 — live-open-flag 普查命中：PSQ §8 称"父块侧发布前沿事实行的 W-row 是真正遗留的开放项"，该 W-row 已存在（W17）**
Authority: ADR §20 闸门一；ADR §14 G-3（前沿由父块发布）、§11（状态发布表 Q38）。
Evidence (PSQ — 呈现为开放):
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:357` — "An implementer following the old note would build the walk to reach into this structure directly — the alternative G-3 explicitly does **not** adopt. **The genuinely open residual is the parent-side W-row** that clocks/publishes the frontier-fact rows (the same class as `[g-dealloc-source]`), which is the parent spec's edit."

反证（该 W-row 存在，且同类的 `[g-dealloc-source]` 在 VSQ 侧已记"两侧关闭"）:
- `LSQv2_LSQParentCL_SubBlock_Spec.md:72` — "| W17 | Status aggregator + **the status publication table** | §3.4 (the publication table is a…"
- `LSQv2_LSQParentCL_SubBlock_Spec.md:145` — "**The frontier count is FIVE** — `st_addr_ready`, `drain`, `visibility`, `retire_ready` and `data_ready`"
- `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:321` — "**that one is now closed on both sides** (**W20**, the `g-P5` row), so this class's remaining member is only the W-row that clocks the *per-entry fact* rows (the parent's §3.4/§3.6 publication plumbing, **whose rows exist**)"

Verified: yes（父块 §1.2a W 行表 + §3.4 五前沿表 + VSQ §8 对照均已读）。
Why it matters: PSQ 与 VSQ 对"同一类残留"给出相反的开放/关闭判断；PSQ 的读法会催生一次对已存在 W17 的重复开行。
Must fix: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §8 `[g-21]` 行改为引用 `LSQParentCL §1.2a W17 / §3.4`。
（父块与 VSQ 侧无需改动。）

### m

**A1-m1 — Block §0 I19 的 generation-tag 替代方案未携带 ADR §20 的部分关闭结论**
Authority: ADR §20 "the R4 ring-distance bound is CONSTRUCTED, not merely asserted"（枚举 + 两条引理 LAND；`128 vs 64` 推导 WITHDRAWN；
残留记为 `[ring-distance-sizing]` 架构 sizing 项）。
Evidence:
- `LSQv2_Block_Spec.md:82` — "If the bound cannot be guaranteed by construction, the alternative is a **generation tag** on `sq_snap` (the ADR 0042 `extended`-counter form) — an **architect choice, flagged, not decided here**; the bound is preferred because it is what the half-range compares already assume."

对照（同集合其余两处已携带 §20 结论）:
- `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:319` — "`[ring-distance-sizing]` — **PARTLY CLOSED**; the residual is an ARCHITECT ITEM … the former "`VSQSize = 128` vs `PSQSize = 64` headroom" argument is **withdrawn as the derivation**"
- `LSQv2_Block_Spec.md:193` / `:507` / `:575` — 只写 ring-distance 不等式，未写"已部分关闭 / 128-vs-64 已撤销"

Verified: yes（ADR §20 第 248 行原文已读）。
Must fix: `LSQv2_Block_Spec.md` §0 I19（补 §20 的"枚举 + 两条引理已落地、`128 vs 64` 推导已撤销、残留 = `[ring-distance-sizing]`"三句）。
（VSQ 侧无需改动。）

---

**A1-m2 — "FENCE 与 CBO 永不是同一个 VSQ entry"这条 VSQ-entry 级规则，在 VSQ 自身文件中零命中**
Authority: ADR §11（"Addressed CBOs are real PSQ entries … a FENCE and a CBO are never the same VSQ entry — the dual-class encoding dissolves"）。
Evidence:
- `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` — `grep -c -i cbo` = **0**；该文件的条目字段表只声明 `{executed, barrier, barrier_processed}`（`:19`、`:60`、`:79`），
  并完整覆盖了 placeholder 类（`:17`、`:24`、`:39–40`、`:81`），但从未说明"addressed CBO 占一个**真实**（非 placeholder）VSQ entry"。
- 规则出现在另外三处：`LSQv2_Block_Spec.md:302`、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:25` 与 `:132`、`LSQv2_StoreUnit_SubBlock_Spec.md`（§7）。

Verified: yes（按文件计数 + VSQ §2 字段表已读）。
Why it matters: 判定"某 VSQ entry 是 placeholder 还是真实 entry"的正是 VSQ——它持有 `barrier`/`barrier_processed` 并在 §3.6 #4 定义 placeholder 的 free 触发器；
CBO 侧的表述缺失使 dual-class 废止在 VSQ 一侧只能靠"没有 class 字段"隐含成立，而非显式陈述。
Must fix: `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`（§0 或 §2 字段表补一行的 CBO 归属说明）。
Severity note: 按"机制须出现在它必须出现的文件"本可列为 B，但因 VSQ 的条目表**确实没有任何 class 编码字段**，
dual-class 在结构上不可能出现，故降为 m。

---

**A1-m3 — VSQ 对冻结端口参数 `youngest_seqnum` 未复述 seqnum 禁令（VLQ 与 Block 均已复述）**
Authority: ADR §3（"seqnum must not appear in functional code/keys; keys are rob_idx / lq_idx / sq_phys_idx / (cluster_id,iq_local_id) / tid"）。
Evidence:
- `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:37` — "`retire_pos` is an **advisory** assertion watermark (Q-6, subsumed by R1 — **the authoritative key is `youngest_seqnum` ≡ youngest `rob_idx`**)"
- `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:118` — "Walk VSQ entries … while the entry's `rob_idx` is covered by the head instruction's retire (**rob-keyed, per `youngest_seqnum`**…)"
- 对照 `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:115` — "`youngest_seqnum` is a diagnostic mirror (v1 parity), **ignored functionally (the seqnum ban — Block §3.1)**"
- 对照 `LSQv2_Block_Spec.md:588` — "**Seqnum ban (set-wide audit, Q-6 §8.2):** seqnum is a frozen-signature pass-through only, never a functional key"

Verified: yes。
Why it matters: VSQ 已把 `youngest_seqnum` 等价于 `rob_idx`（语义正确、无功能违规），但同一冻结端口在 VLQ 侧有显式禁令脚注而 VSQ 侧没有；
审查者按"禁令"做 grep 时会在 VSQ 命中而无可引用的结论行。
Must fix: `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` §1.1 `retire_walk` 行（补 "(the seqnum ban — Block §3.1; the semantic key is `rob_idx`)"）。

## Coverage & limits

**逐条机制 → 覆盖判定（"集合未失败"的项，列出支撑证据位置）**

| § | 机制语句 | 覆盖结论 |
|---|---|---|
| §1 | 层级 instruction→uop→flow→cflow；运行时 cflow 取代静态 flow；bank 几何；操作数在 ReadOperand 阶段交付 | 覆盖。cflow 概念在 15/15 文件出现；per-flow PSQ-slot / 标记束 / per-flow 循环全部在 struck/superseded 语境（Block:11/19/62/673、VectorLSQ:6/113/198、LoadUnit:189/281、MergeBuffer:182/232、VSQ:14、parent:14） |
| §2 | free-list PSQ；分派预留 `nsLsElem`；STA 释放 `nsLsElem − psLsElem`；每 uop 一个 VSQ entry；屏蔽流不分配 | 覆盖。Block:38/64/78、PSQ:39/69/85、parent:54/95/112/179、StoreUnit:262、VSQ:18/78、LQSupport:11；`psLsElem ≤ nsLsElem` 在 Block/PSQ/LQSupport/StoreUnit 四处显式；屏蔽流不分配在 Block:525/556、PSQ:116/190/279、LoadUnit:115/251、MergeBuffer:77/84/90、VectorLSQ:83/85、StoreUnit:121/234 |
| §2a | VSQ 程序序排空；K = DcacheWritePorts；`storesInFlight` 数已分配 cflow | 覆盖。Block:211/506/557、PSQ:55/178/283、parent:65、VectorLSQ:163 |
| §3 | 年龄 = VSQ id + 预计算年龄矩阵；链接条目 + VSQ 持有 link head | 覆盖。年龄矩阵归属 VSQ（`age_matrix(a,b)`，VSQ §1.2/§3.4），PSQ/parent/RAR/RAR/LQSupport 五处显式"读而不拥有"（PSQ:79/147/265、parent:103、LQSupport:119/136/139、RAR:19）；link head = VSQ `entries[i].link_head`，写入方 PSQ `write_addr`（VSQ §8 `[link-head]`，PSQ §2 `link_next`）——两侧一致 |
| §4 | 统一 line+bitmap 键；覆盖 = requested ⊆ bitmap；单条目最年轻匹配、不合并；未覆盖 → C_SMF；RAW 行粒度、每 cflow 一载荷槽；intra-uop 守卫 | 覆盖（**除外见 A1-M1**）。PSQ:18/154、StoreUnit:18/68/121、RAW:43/111、LoadUnit:202 |
| §5 | ORB 智能扩展；全双向换入换出；visibility 前沿为唯一正确性支柱；reader-guard；free counter init = PSQ+ORB；ORB 不转发 | 覆盖。Block:51/534、PSQ:20/21/126/180/198–216/260/284、LQSupport:43/47/164、Replay:125/218、LoadUnit:202。**前沿是同一对象**：5 条 VSQ-id 前缀指针由父块发布（parent §1.2a W17 + §3.4 五前沿表），RAW §1.3/§3.1/§3.2、Replay §1.2/§3.2、PSQ §3.6/§3.8、Block §0 I17/I18 为同一命名 `visibility_frontier`，生产者/消费者两侧一致 |
| §6 | NSQ 仅向量；VSQ 序提升；无加载侧 NSQ | 覆盖。Block:52/531/557、parent:96/109/171/178/181、parent §3.6 六条规则；VLD 侧 NSQ 撤回在 parent:178 与 Replay:192 显式 |
| §6a | VLQ per-uop；LRQ = load 的 PSQ+ORB；生成期分配；无加载侧 NSQ/ORB；标量均匀 | 覆盖。Replay:1/9/13/16/192、Block:75/525、LoadUnit:25、VLQ §0/§1 |
| §7 | 每 PSQ entry 单地址；标量跨行 = 两个 cflow；向量非对齐抛异常 | 覆盖。PSQ:94/114、StoreUnit:113–115/169/172–173、LoadUnit:122/126/127、Block:88 |
| §7a | 命名 `nsLsElem`/`psLsElem` | 覆盖。`numLsElem` 仅 2 处命中，均在 struck/退役语境（Block:11、TestbenchInjection:71） |
| §8 | D-1=B；R1 头提前按 uop 排空（含 §13 R5 修正）；R2 drain-then-trap；R3 post-vstart 取消；vstart 三情形；STD 路由 | 覆盖。VSQ:9/11/134/135/188、Block:535/557/595、parent:16/139、VectorLSQ:134、Testbench:106；R2/R3 归属 VSQ 头走查（ADR §17 g-13）在 Block/VSQ/StoreUnit/parent 四处一致 |
| §9 | 向量 store 有 LFST 条目、CSR 门控、每 uop 非每 cflow；正确性由每 cflow RAW 兜底 | 覆盖。StoreSetCL:10/12/20/25/38/45/46/152/156、Block:88/219/427/595 |
| §10 | VSQ-only 屏障占位符（六条伴随规则）；VSQ-id 前沿；AMO-DRAIN（AMO+LR+SC）；C-2/C-3/C-4/C-8/C-9/C-10；保留包 | 覆盖。VSQ:24/39–40/81、PSQ:25/190、parent:139/149–153、LoadUnit:201/206、StoreUnit:53/67、Testbench:92–93、Block:539；`atom_w` 三值命令类在 Block:286/311、parent:79/85、LoadUnit:69/123/201/269、PSQ:61 |
| §11 | TLBI stale-on-entry + epoch；违约寄存器类待决位； addressed CBO = 真实 PSQ entry、无 CBO/fence 双类（**除外见 A1-m2**）；标量行内原生；信用边准入 + NSQ 余量；cflow Nack 条目驱动重试；early-complete 条目去重；信用计量定尺；状态发布表；exec-context 调用；每 uop `create_vec_load` | 覆盖。stale 命中分布符合"LRQ（load cflow）+ PSQ/ORB（store cflow）"的房屋划分（Replay 30、LoadUnit 30、PSQ 37、Block 33、parent 25）；epoch 电平消费者唯一为 LRQ（parent §3.4 `state_tlb_walk_epoch` 行，2026-10-07 裁定）；CBO 在 Block/PSQ/StoreUnit/LoadUnit/RAW/Testbench 六文件；双类废止在 Block:302、PSQ:25/132/294 |

**两道机械闸门**

1. **live-open-flag 普查（按语义状态，非按标识符拼写）**：逐文件 §8 登记表 + 全文扫描
   `OPEN|TBD|pending|not decided|待裁决|未决|still open|unresolved`（并剔除 CLOSED/RULED/LANDED/TOMBSTONED 语境）。
   结果：15 个文件中 13 个 §8 明确自陈"无开放项"；`[ring-distance-sizing]`（VSQ §8，ADR §20 承认的架构 sizing 项）
   与 `ls_insts[]` 深度（Block §2.2 / VectorLSQ §8，ADR §20 亦只给界不给数）为**真·开放且被 ADR 承认**的项，不算发现。
   命中的假开放：**A1-M2、A1-M3**。

2. **端口/接口接缝矩阵（生产者 → 消费者）**：抽查 §1–§11 创建的 8 条接口，逐侧核对载荷名、顺序、界限——
   `reserve_credits` `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`（parent W1 :54/:95/:112/:179 ↔ PSQ §1.1 :39 ↔ Block :243/:631 ↔ VSQ :274）；
   `uop_drained(tid, vsq_id)`（PSQ drain pop :57 ↔ parent W20 :78/:133/:152 ↔ VSQ §3.2 #1a ↔ StoreSetCL 8b :133）；
   `write_addr`（每 cflow 一槽，PSQ §1.1 ↔ StoreUnit §3.1a/§3.2 #1a，ADR §20 M6）；
   `write_data` `(tid, entry_id, byte_lanes, data)` + 调用方尾随 `sc_outcome`/`cbo_zero`（PSQ §1.1 为权威，StoreUnit §3 三处调用点，ADR §20）；
   `forward_query`（LoadUnit ↔ PSQ §3.3）；`generation_alloc`（LoadUnit ↔ LRQ，ADR §12 R3）；
   `set_barrier_processed(tid, vsq_id)`（parent rob-keyed 头走查 → VSQ，ADR §19 g-10）；
   `set_executed`（parent W19）。**结果：全部两侧声明一致，无孤儿生产者、无无源消费者。**

**Limits（未能验证）**

1. 未读 `pymtl3/` 下任何实现或测试代码 —— 全部结论为规范文本层面的保真度，不是"实现符合规范"的结论。
2. 未跑任何测试；§6 的测试义务（`test_*.py`）与磁盘上 `o3-block-tests/LSQv2_<Block>/` 的实际文件集合未做双向 join（I8 的检验项，属其他单元）。
3. 行数 4238、单行最宽远超 2000 字符；宽表行以 `grep -o` 取窗口 + `Read offset/limit` 结合阅读，
   **极宽表格行的右半部分若不含关键机制词，存在漏读可能**——受影响最大的是 Block §2 参数表与 parent §1.2a W 行表的备注列。
4. §1–§11 中"bank 几何 / 每 bank 每拍一字节 / cflows-per-(uop,line) = 最大 bank 重数"的**数值对抗性验证**
   （Block §0 声称已在反例矩阵断言）未独立复算，只核对了"存在断言义务"（Block:557）与 StoreUnit §3.1a 的措辞。
5. ADR §12–§20 只做了定点核证（用于判断"已裁决 vs 仍开放"），未逐行通读；若 §12–§20 中另有与 §1–§11 冲突的裁决，本单元可能未捕获。
6. 与 `docs/reviews/` 下 2026-10-07 六份评审的一致性（Register 层 sweep）不在本单元范围。

## Counts: B=0 M=3 m=3
