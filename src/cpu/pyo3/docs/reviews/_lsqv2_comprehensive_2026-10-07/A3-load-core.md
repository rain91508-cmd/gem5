# A3 — Load-core 保真度与自洽性评审（LoadUnit + LoadQueueReplay）

> **评审对象**
> - `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadUnit_SubBlock_Spec.md`（305 行）— 下文记作 **LoadUnit**
> - `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueReplay_SubBlock_Spec.md`（252 行）— 下文记作 **LRQ**
>   （文件名是 **LoadQueueReplay / QueueReplay**，本评审全程使用该拼写；实现文件 `load_queue_replay_cl.py` 与之对应。）
>
> **权威源**：ADR 0043（§1–§19，238 行，`Status: Accepted`）+ plan-set Rev S3（`2026-10-03-plan-set-lsq-v2-refinement.md`，其矢量章节已被 ADR 0043 取代）。
> **基线**：`eabc1d9e62`（干净）。本次为 docs-only，未新增/修改任何被评审规格文件。
>
> **读法**：裁定覆盖矩阵给出「已落地 / 部分落地 / 未落地 / 与裁决矛盾 / N-A（非本文件职责）」四态＋N-A；发现清单按 **B**（会导出错误实现）/ **M**（会误导）/ **m**（表述瑕疵）分级。
> **行号锚点**均为被评审文件当前内容的行号。

---

## 1. 裁决覆盖矩阵

| 裁定 ID | 四态判定 | 文件 § / 行号锚点 | 备注 |
|---|---|---|---|
| §1 cflow 层级 + bank 几何（load 对称：一次翻译 + 一个 beat/cflow，64B line 不跨 4K 页，反向 bank map scatter） | 已落地 | LoadUnit §3.1a #2/:116、#4/:118、§3.7/:189、§6 `test_coalesce.py`:251 | 四项要素齐全，含 bank-conflict 分裂与「按 line 成员而非连续性合并」 |
| §1 B-6 操作数集（`base_vaddr`/`stride`/`idx_operand`/`vma_mask` 由 ReadOperand Phase A 读） | 已落地 | LoadUnit §0/:16、§1.1 `execute_vec_load`:59、§3.1a #1/:115 | 明确「VectorLSQ/LoadUnit 从不读寄存器、不用 dispatch 时寄存器值」 |
| §1 重放自 **LRQ 条目已解析地址** 重翻译重查询；**重放绝不重读操作数分组** | 已落地 | LoadUnit §0/:16、§1.1 `lrq_reissue`:60、§3.1a/:117；LRQ §0/:30、§2 `resolved_addr`:86、§3.1:109、§3.6:156 | 两份文件均把「不重读」写成硬约束（`test_replay_causes.py`:260 / `test_replay_from_entry.py`:208） |
| §2 被 mask 掉的 flow 不产生 cflow / 不占 LRQ 条目 | 已落地 | LoadUnit §3.1a #1/:115、§3.7 | 「no cflow」与「未生成」被显式区分 |
| §2a 排空顺序（VSQ 程序序 / K beat） | N-A | — | store 侧职责；load 侧无对应机制 |
| §3 年龄键＝VSQ id + 预算年龄矩阵；**`seqnum` 不得出现在任何功能语义** | 已落地 | LoadUnit：全文件 `grep seqnum` = **1**，且仅出现在 §3.8/:193 的冻结签名 `fu_early_complete(cluster_id, iq_local_id, seqnum=0)`（Block §3.1/§7 明确 seqnum 只是冻结签名穿透，不是功能键）；LRQ `grep seqnum` = **0** | 键域合规：`rob_idx`(C_SO)、`lq_idx`(VLQ/选择 oldest)、`sq_snap`/`block_ref`(VSQ id)、`(cluster_id, iq_local_id)`(ADR 0033)、`tid`。见发现 **LU-m6** |
| §4 统一 line+bitmap 键 | 已落地 | LoadUnit §1.2 `forward_query`:75、§3.3 #2/:144、§6 `test_forward_outcomes.py`:261 | 「cflow 的 bank map 组合展开」已写明 |
| §4 + §14 G-5 **intra-uop guard 只落在两处匹配点**（forward CAM / RAW query P1），注册资格点作废 | 已落地 | LoadUnit §0 I16/:26、§3.3 #2/:144、§3.9/:204、§7:292 | 「RAW registration eligibility is NOT a site and is DROPPED」逐字落地，未发现三处站点的残留 |
| §5 ORB / 可见性前沿 | 已落地（消费侧） | LRQ §1.2/:52、§3.2 `C_SMF`:133、§3.2a:113–123、§3.8:168 | 前沿本体归 Block §3.6；本文件只做消费侧。**但见 LRQ-M2（barrier 子句缺失）** |
| §6 NSQ 仅向量、load 侧无 NSQ/无 ORB | 已落地 | LRQ §5/:190、§0/:16、LoadUnit §0/:25 | 「do not re-introduce either」已写 |
| §6a **VLQ 按 uop** | 已落地 | LoadUnit §1.1 `execute_load`:58（`lq_idx` = 该 uop 的唯一 VLQ 条目）、§1.2 `mark_committed`:77（`(tid, lq_idx, rob_idx)`，功能键是 `lq_idx`） | 未发现把 LRQ 当 VLQ 的旧表述 |
| §6a **LRQ = load 的 PSQ+ORB 类比**（每 cflow 一条目，generation 分配，完成释放） | 已落地 | LRQ 题头:11–16、§0/:20（I12 旧形 struck）、§3.1:104 | `LRQSize == VLQSize` 仅在 struck 文本中出现一次（:20），属超期注释，非残留 |
| §6a MDP/顺序门是 **per-uop**（整 uop 的 cflow 生成被门控） | 已落地 | LoadUnit §0/:25、§3.1a #3/:117、§3.3 #1/:139–143 | |
| §6a load 提交镜像 R1–R3（parked/**failing** uop 挂住条目） | **部分落地 / 需澄清** | LoadUnit §0 I12/:25（F-32 收窄：fault 是 **completion**，只有 park 与「bitmap 永不填满」挂条目） | ADR §6a 字面说「parked/**failing** uops hold the entry open」，LoadUnit 用 F-32 把 fault 排除且未在该处写 supersession note。见 **LU-m2** |
| §6a MergeBuffer 形状不变、反向 bank map、重发幂等重写 | 已落地 | LoadUnit §1.2:80、§3.1a #4/:118、§6:251 | |
| §7 向量非对齐 **raise**（F-61 片段机制删除） | 已落地 | LoadUnit §0/:17、§3.1 #1(d)/#5/:126、§3.7/:189 | `grep F-61` = 5，全部为「deleted / unreachable」语境；`F-59/F-60/F-62` = 0 |
| §7a `nsLsElem`/`psLsElem` 命名 | N-A | — | load 侧无该量（0 次出现）；非缺陷 |
| §10 AMO-DRAIN（`aq_class` → C_ST 等到 `drain ≥ sq_snap`） | 已落地 | LoadUnit §0/:23、§3.3/:141、§3.9/:201–206 | |
| §10 C-2 RMW hook `amo_old_value` 在最终完成处触发一次 | 已落地 | LoadUnit §1.2:84、§3.9/:206、§6 `test_amo_drain.py`:269 | |
| §10 C-8 NC/MMIO 原子 fault（不 drain-gate） | 已落地 | LoadUnit §3.9/:207、§3.4 row 2:155 | |
| §10 C-9 非对齐 AMO/SC raise | 已落地 | LoadUnit §3.9/:207 | |
| §10 C-10 `translate_req` 三值命令类（`atom_w`） | 已落地 | LoadUnit §1.2:69、§3.1 #2/:123 | |
| §10 屏障占位：可见性前沿必须带 **barrier 子句** | **部分落地** | LoadUnit §1.3/:89、LRQ §1.2/:52 与 §3.2a:115 的本地重述**均缺 barrier 子句**；两份文件 §6 的测试行却都提到「the barrier clause rides the frontier」 | Block §0:48 / §3.6 带该子句。见 **LU-M4 / LRQ-M2** |
| §11 TLBI stale-on-entry + epoch（LRQ 条目是持久 home） | 已落地 | LoadUnit §3.10:212；LRQ §1.1 `tlbi_inv`:42、§2 `stale`/`stale_epoch`:93–94、§3.6:156 | |
| §11 违例寄存器 class-pending | N-A | — | RAW §8 职责 |
| §11 CBO 是真实 PSQ 条目（`cbo_zero` / `cbo_blocked`） | 部分落地（消费侧） | LoadUnit §3.4 row 6/:159（`cbo_zero (zeros)` 源）、row 3（`cbo_blocked → C_SMF`） | 消费侧完整；条目侧在 PSQ。load 侧仅需此 |
| §11 标量非对齐：行内原生、跨行走 high-side 完成 | 已落地 | LoadUnit §0/:17、§3.1 #1/#6/:122,127、§3.6:176–185 | `paddr2`/`cross` = 0 次；`UnalignQueue` 3 次全部在「deleted」语境 |
| §11 cflow 翻译 Nack：entry-driven 重试 | N-A（load 侧等价物已落地） | LRQ §2 `tlb_hint_id`:91、§3.2 `C_TM` | load 侧用 LRQ 条目 + `C_TM` 承载，等价 |
| §11 `fu_early_complete` 条目去重补偿（Q36） | 已落地 | LoadUnit §3.8:191–196；LRQ §1.1 `set_early_fired`:43、§2 `early_fired`:95、§3.7:160–162 | **但见 LU-B3 / LRQ-B3（kill 双路径在 `scheduled` 上并不互斥）** |
| §11 credit-metered sizing：`LRQSize ≥ MaxFlowNum` | 已落地 | LRQ §0 V13/I2:22、§3.8:166 | 无本地常量，与 Block §2.6 一致 |
| §11 父层发布表；**`st_data_ready_vec` 退役** | 已落地 | LoadUnit §1.3/:89、§3.3/:142、§7:281；LRQ §0:26、§1.2:53、§7:244 | 4/6 次出现全部是退役说明（LRQ §7:244 自带 self-falsifying literal 说明）。无活用法 |
| §11 `vec_exec_context`（B-4） | 已落地（归属正确） | LoadUnit §1.1:59 — 由**父层 W2a** 触发，非 LoadUnit/VectorLSQ | |
| §11 per-uop `create_vec_load`（Q40） | 已落地 | LoadUnit §0/:27、§3.4 row 6 LOD-3 carve-out、§3.7/:189、§3.8:195 | |
| §12 R1 `sq_snap` = 自身预留**之前**取样（AMO-DRAIN 窗口可证为空） | 已落地 | LoadUnit §0/:23、§3.9:201–204（含 (a)(b) 两步证明） | |
| §12 R2 PSQ 拥有 `PSQCredits` | N-A | — | |
| §12 R3 LRQ 条目在 **generation** 分配；s3 `enqueue` 只是 fate 边 | 已落地 | LoadUnit §1.2:76、§2:99/101、§3.1a #3:117；LRQ §0:28、§1.1:38–39、§3.1:104–111 | 两份文件一致，且 struck 文本保留了旧读法 |
| §13 R5 可见性保持 + nuke 修复（row-6b park struck） | 已落地 | LoadUnit §3.4 ~~6b~~:160、row 6:159、§3.5:172、§6 `test_visibility_gate.py`:270；LRQ §3.2a:113–123、§4:180、§6:214 | 退役痕迹完整（含「为什么替换是可靠的」论证） |
| §13 R6 `SEGMENT ∧ nf=0` 硬 raise | N-A | 两份文件 0 次出现 | 归属 VectorLSQ §3.1 #1；load 侧无对应责任。非缺陷 |
| §14 G-1 第三个 raw-check-complete 触发点 | N-A | — | PSQ/RAW/StoreUnit |
| §14 G-2 `StoreToDCacheReq` 加宽 + D-Cache 数据宽度对齐 `VLEN`（`LoadToDCacheReq` 对称加宽） | **部分落地** | LoadUnit §1.2:72 仍声明 `LoadToDCacheReq(paddr, size, idx, is_frag1, memory_type)`；Block §3.1:279 已含 `data_out?` 且注明「the D-Cache data width is `VLEN`」 | 见 **LU-M2** |
| §14 G-3 `retire_ready` 第四前沿 | 已落地（消费侧） | LRQ §0 I17:25 明确「`retire_ready` is the VSQ retire walk's, not a cause wake here」 | |
| §14 G-4 RAR 拥有注册生命周期；`rar_reg` **删除**（§17 `g-L13`） | 已落地 | LRQ §0:29、§2 ~~`rar_reg`~~:92、§3.1:104/108、§6:203–204 | 删除臂已取，且说明「不得再加回引用」 |
| §14 G-5 I16 站点集收窄 | 已落地 | 同 §4 行 | |
| §14 G-6 nuke = squash + refetch（非 stored-VA 重放） | 已落地 | LoadUnit §0:16、§3.4 row 6:159、§3.5:172；LRQ §3.2a:115、§3.5:152 | 「replays from the stored VA」被限定到 live-entry 重放 |
| §14 G-7 `tlb_walk_done` 双载体拆分 | 已落地 | LoadUnit §3.2 #4:134、§3.10:212；LRQ §1.2:57、§2:91/94、§3.2 `C_TM`:130、§3.6:156 | per-request hint 匹配 vs 每 tid epoch **LEVEL**，两条独立 |
| §14 G-8 `C_SMF` 唤醒折入 `drain ∨ visibility`；`promoted()` 删除 | 已落地 | LRQ §3.2:133、§7:237、§6 `test_smf_wake.py`:215 | `promoted` = 0 次 |
| §14 G-9…G-13 | N-A | — | StoreSetCL / VectorLSQ / PSQ / StoreUnit / parent 职责 |
| §15 R1 PSQ 计算 `credit_return` | N-A | — | |
| §15 R2 零参与 uop **空完成** | 已落地 | LoadUnit §3.1a #1:115 | 明确 `vstart ≥ vl` 合法且不得等待 |
| §15 R3 `DTLBPorts = 7` | 已落地（间接） | Block §2.3:206；load 侧贡献为 `LoadPorts`（LoadUnit §1.0 仲裁表） | 无冲突 |
| §15 R4 跨行标量 store = 两个普通 cflow；UQ 删除；**`is_frag1` 变 load-only** | 已落地 | LoadUnit §0:21、§3.6 #2:179（含 §16 `g-frag1`「保留死位、不得清理」）| `is_frag1` 5 次，语义正确 |
| §15 R5 G-11 释放的作用域（仅 VectorLSQ `uops[]`；`state_coalesce` 必须存活） | 已落地 | LoadUnit §2:107、§3.1a #4:118、§6 `test_record_lifetimes.py`:257；LRQ §6:203 | |
| §15 R3 AMENDMENT（LOD-2/LOD-7）：`generation_alloc` 组合返回 `[(lq_idx, lrq_idx)]`，LoadUnit 装配每周期并集 | 已落地 | LoadUnit §1.0:38、§1.2:71、§2:99/101/104、§3.1a #3:117、§6:254；LRQ §1.1:39、§3.1、§6:210 | **但见 LU-M1 / LU-B1（装配与 tid 字段）** |
| §14 R4 AMENDMENT（ring-distance 界） | N-A | — | VSQ §3.3 / Block I19 |
| §16 `g-1`/`g-P6` 节奏对（`FlowIssueRate=1` 批准；`alloc_width=MaxFlowNum`；`k ≤ generation width`） | 已落地 | LoadUnit §1.2:71、§3.1a #3:117、§3.7:189、§7:290、§8:302；LRQ §1.1:40、§3.8:166、§7:236/240、§8:252 | **但见 LU-m5（k 的上界推导在多 coalesce 级并存时未证明）** |
| §16 `g-L11` 第五前沿 `data_ready`；`C_FF` 唤醒改为 `is_not_before(data_ready, block_ref) ∨ sq_empty`，**`drain` 析取丢弃** | 已落地 | LRQ §0:25、§1.2:53、§3.2 `C_FF`:129、§3.8:168、§6:206、§7:239、§8:248；LoadUnit §8:303 | 定义引用而非重定义（Block §3.6 为 home） |
| §16 `g-L15` `mb_index`/`lq_idx` 走 `execute_vec_load`；`lq_idx_of` tombstone | 已落地 | LoadUnit §1.1:59、§1.2:80/81、§2:107、§3.1a #4:118 | |
| §16 `g-PE` reader-guard / `g-cc-split` / `g-16` / `g-P5` / `g-V6` / `g-P9` / `g-15` | N-A | — | PSQ / parent / MergeBuffer |
| §17 `g-L12` `mb_link` 只存 `{mb_index, bank_map}`，byte-key 集合重推导 | 已落地 | LRQ §2:87（自述为裁定的 normative home） | |
| §17 `g-L13` 删除 `rar_reg` | 已落地 | 同 G-4 | |
| §17 `g-L14` `retranslate` 1 位载荷字段 | 已落地 | LRQ §1.3:67、§3.6:158；LoadUnit §1.1:60、§3.10:212 | 两半都在位 |
| §17 `g-11` `sc_released`/`non_spec_release` 完全退役（load 侧无角色） | 已落地 | LRQ §7:244（含可审计说明） | |
| §17 其余（g-2/g-3/g-4/g-V3/g-21/g-22/S1a…） | N-A | — | 尺寸/测试/PSQ |
| §18 `g-9`（`slvpredctl` bit 9）/ `accept_vec_uop` / `g-store-pc-carrier` | N-A | — | StoreSetCL / VectorLSQ / RAW |
| §19 `g-7` / `g-10` | N-A | — | parent / PSQ / VSQ |
| 已作废旧模型残留扫描：`paddr2`、`marker bundle`、`vec_inactive`、`LRQ==VLQ`、`whole-chunk splice`、`F-59/60/62` | 已落地（0 残留） | 两文件 grep 全部 = 0（`LRQSize == VLQSize` 仅 struck 文本 1 次；`F-61` 5 次全为删除语境） | 干净 |

**汇总**：核对 **57** 条适用裁定 → **已落地 49**、**部分落地 3**、**未落地 0**、**与裁决矛盾 0（但有 1 条需澄清的字面张力，见 LU-m2）**、**N-A 5**。
部分落地的三条：**§10 barrier 子句**（LU-M4/LRQ-M2）、**§14 G-2 的 `LoadToDCacheReq` 加宽**（LU-M2）、**§6a 「failing uop 挂条目」的字面张力**（LU-m2）。

---

## 2. 发现清单

### 2.1 LoadUnit

#### [B] LU-B1 — §1.2 向子队列发出的调用是「每实例单 req」，与子队列声明的「1 次调用 + `reqs ≤ LoadPorts` 打包」不闭合

LoadUnit §1.2:74–76、§3.8:193 以 **每个流水线实例** 为单位发出调用（I5：每接口每周期每实例 ≤1 次），而 `LoadPorts = 3`，故一拍最多 3 次调用；但四个被调方全部声明为**一次打包调用**：

```markdown
| RAR `alloc_and_query` / `revoke` | RAR (W3) | RAR §1 payloads | s2 / s3 |
| RAW `register` / `revoke`        | RAW (W3) | RAW §1 payloads (no `data_valid` field …) | s2 / s3 |
| PSQ `forward_query`              | PSQ (W3) | PSQ §1 payload … | s2 (and park loops) |
| LRQ `enqueue` | LRQ (W6b) | `(lrq_idx, cflow, cause, block_ref, tlb_hint_id)` | s3 — exactly once per pass … |
```

对照（RAR §1.1:41 / RAW §1.1:42 / PSQ §1.1:42 / LRQ §1.1:38）：

```markdown
| `alloc_and_query` | LoadUnit s2 (W3) | `(tid, reqs: [(slot, lq_idx, lrq_idx, …)] ≤ LoadPorts)` | 1 call |
| `register`        | LoadUnit s2 (W3) | `(tid, reqs: [(slot, lq_idx, lrq_idx, sq_snap, …)] ≤ LoadPorts)` | 1 call |
| `forward_query`   | LoadUnit s2 (W3) | `(tid, reqs: [(slot, line_paddr, byte_set, sq_snap, …)] ≤ LoadPorts)` | 1 call |
| `enqueue`         | LoadUnit s3 (W6b)| `(tid, reqs: [(lrq_idx, cflow, cause, block_ref, tlb_hint_id?)] ≤ LoadPorts)` | 1 call |
```

**为什么错**：差值有两处，且都不在同一份文件里能自决。(i) **调用次数**：3 次/周期 vs 1 次/周期，直接违反被调方声明的每周期界与 I5；(ii) **字段**：LoadUnit 的 `enqueue` 载荷既无 `tid`、也无 `reqs` 数组，而被调方两者都需要。`set_early_fired`（LRQ §1.1:43，声明 `(tid, lrq_idxs ≤ LoadPorts)`、1 次调用）同理：LoadUnit 有三个实例都能在 s2 触发 probe hit，却没有任何地方说明由谁把三次合并成一次。只有 `generation_alloc` 明确写了「本块是每周期并集的装配者」（§1.2:71、§3.1a #3:117），其余四个接口没有对应语句。

**建议纠正方向**（提机制，不给 diff）：在 LoadUnit 侧补一条统一的**出口装配规则**——把「s2 查询束（RAR/RAW/PSQ 三路）」与「s3 fate（LRQ enqueue）」与「s2 `set_early_fired`」各自声明为**每周期一次打包调用，载荷为 `reqs[]`，按 `lq_idx` 升序，实例号为 slot 编号**；或者在子队列侧把「1 call」改成「≤ `LoadPorts` calls，每实例 1」。两者只能取其一，且必须在 LoadUnit 与四个被调方同时落同一句话，否则实现者会在一侧选打包、另一侧选逐实例。

---

#### [B] LU-B2 — 在流水线里的 cflow（首遍、park 中的 pass）其 LRQ 条目仍是 LRQ 的选择候选 → 同一 cflow 出现两份在飞

LRQ §3.3:142 的候选集是：

```markdown
Candidates = `allocated ∧ ¬scheduled ∧ ¬blocking`
```

而 LRQ §2:84 对 `scheduled` 的定义只有「selection sets; replay-return clears」；§3.1:104 又明确**首遍生成时 `blocking` 为 `False`**：

> the per-cause initial `blocking` (§3.2; `False` for a cause-free generation that proceeds straight to the query/data path — the entry exists regardless: every load cflow is LRQ-resident from generation to completion)

LoadUnit §2:99/104 让 `s0_l` 与 `hold.park` 持有 `lrq_entry_id`，但**没有任何一处把该条目标记为在飞**，LoadUnit 也没有任何「置位 `scheduled`」的端口。LRQ §4:174 还写明「`generation_alloc` → entry live/**selectable** | next cycle」。

**为什么错**：cflow 在 s0 出生的下一拍就变成 `allocated ∧ ¬scheduled ∧ ¬blocking`，而它此时正位于 LoadUnit 的 s1；LRQ 可以在这一拍选中它并 `reissue_out`，LoadUnit s0 的优先级 2（LRQ 重发）在下一拍把它再放进流水线——**同一个 cflow 同时存在首遍与重发两遍**，随之而来的是两次 completion、两次 LRQ 条目释放（第二次 double-free）、MergeBuffer 重复 scatter。park（§3.5:170）情形同理：park 中的 pass 明确「keeps its entry」，却同样是可被选中的候选，park 语义（在 s3 原地等待）被一次重发绕过。这与 §3.1:111 的 no-double-enqueue 断言是同一类缺陷的镜像（那里防的是重复入队，这里漏的是重复在飞）。

**建议纠正方向**：二选一并写死。(a) `generation_alloc` 的出生写**同时置位 `scheduled`**（语义改为「cflow 在 LoadUnit 里在飞」），§2 的 writer 列改写为「`generation_alloc` 置位；selection 保持；任意 s3 fate（complete-free / replay-reuse）清除」，这样候选集天然排除首遍与 park；(b) 在候选谓词上加显式合取 `¬in_pipeline`，由 LoadUnit 提供一个「pass 在飞」指示（例如复用 `generation_alloc` 的返回与 s3 fate 之间的一段在飞向量）。选 (a) 改动面最小，且能同时修掉 LU-B3。

---

#### [B] LU-B3 — kill 补偿的「双路径按 `scheduled` 互斥」不成立：首遍在飞与 park 中的 pass 都是 `¬scheduled`，两条路径都会开火

LoadUnit §3.4 row 1:154 声明 killed pass 的补偿由本块开火：

```markdown
| 1 | uop flushed by the committed redirect (kill filter) | **Drop silently**: … **the LRQ entry frees with cause=killed — its `early_fired` bit's compensating `fu_real_complete` fires here (Q36, §3.8)** … |
```

LRQ §1.3:69 与 §3.5:150 把「无 pass 在飞」等同于 `¬scheduled`：

```markdown
Fired by this structure's own squash pass (§3.5): for a killed entry that is `early_fired ∧ ¬real_fired` **and has no pass in flight** (`¬scheduled`), the owed compensating `fu_real_complete` is fired **here** rather than through the LoadUnit …
…
(b) **`¬scheduled`** (held on `C_MA`/`C_ST`/`C_SMF`, or parked-and-held, so **no pass exists and no LoadUnit row can fire**) → **this structure fires `fu_real_complete` itself**
```

**为什么错**：`scheduled` 的语义是「被 LRQ 选中重发过」（§2:84），**不是**「LoadUnit 里有 pass」。反例有两个，都是常态路径：(i) 一个首遍走到 s2 并且 `l1_hit` 已置 `early_fired`，随后被 redirect kill——它 `¬scheduled` 但**确实有 pass**，于是 LoadUnit row 1 与 LRQ `kill_real_complete` 都会开火，出现**两次** `fu_real_complete`（Q36 的「exactly one per early」被打破）；(ii) park 中的 pass：LRQ §3.5(b) 自己把「parked-and-held」归入 `¬scheduled` 且宣称「no LoadUnit row can fire」，但 LoadUnit §3.4 row 1 的 kill filter 是**每个到达 s3 的 pass**都要走的判定，park 中的 pass 每拍都在 s3 重算（§3.5:170），所以它会开火——同样双份。两份文件各自的测试（`test_early_fired_edge.py`:255、"assert disjointness"；`test_early_fired_write_edges.py`:211）都把不相交当作已证，而它依赖的谓词是错的。

**建议纠正方向**：把互斥判据从 `scheduled` 换成**真正表达「LoadUnit 里有没有 pass」的量**。最省的机制是采纳 LU-B2 的 (a)：令 `scheduled` 在 `generation_alloc` 出生时置位、在任意 s3 fate 处清除——此时 `scheduled ⇔ pass 在飞`，两条 kill 路径自动互斥，`kill_real_complete` 只需服务「条目在 LRQ 里等因而没有 pass」的情形。若坚持现有 `scheduled` 语义，则必须引入独立的 `in_pipe` 位及其唯一写者，并在两份文件同时改判据。

---

#### [B/M] LU-B4 — 跨行标量 load 的 high-side 注入时刻自相矛盾（§3.1 #3「下一拍」vs §3.6 #2「head 的 s1 之后的那一拍」）

```markdown
§3.1 #3 (:124)  Misaligned head (scalar): set high-side-pending; the high side (frag1: next-line vaddr, remaining byte set)
                is injected at this instance's s0 the next cycle at priority 1 and re-translates independently …
§3.6 #2 (:179)  the head (frag0) passes s0–s3 normally; its high side is injected at s0 priority 1 **the cycle after the head's s1** …
```

**为什么错**：两句相差一拍，且这一拍决定**故障抑制能否实现**。§3.6 #5:182 的「head fault **or any s1-latched replay cause (`C_TM`)** at s1 抑制 high-side 注入」只有在注入发生在 **s1 之后**时才可判定；若按 §3.1 #3 在 head 的 s0 的下一拍（即 head 处于 s1 的那一拍）注入，抑制逻辑就晚了一拍，head 的 s1 故障会与已注入的 high side 撞车。§3.6 #8:185 的「head 在 s3 重放 ⇒ high side 在下一级边界丢弃」也依赖确定的相对拍数。这是一个会直接导出错误时序实现的矛盾。

**建议纠正方向**：把注入边写成**单一权威语句**（建议取 §3.6 #2 的「head 的 s1 之后的那一拍」，因为它与 #5 的抑制条件自洽），并让 §3.1 #3 改为引用该语句而非重述；同时在 §4 时序表里为该边补一行明确延迟与「抑制优先于注入」的仲裁。

---

#### [M] LU-M1 — §1.2 CallerIfcCL 输出表缺 `set_early_fired` 行（§3.8 与 LRQ §1.1 都要求它）

§3.8:193 与 §6 `test_early_fired_edge.py`:255 反复说该位「通过 LRQ 的 `set_early_fired` callee port」写入，LRQ §1.1:43 也声明了它（`(tid, lrq_idxs ≤ LoadPorts)`、1 次调用）；但 LoadUnit §1.2:67–85 的 CallerIfcCL 输出表**没有这一行**（`grep set_early_fired` 在本文件只出现在 §3.8/§6）。模板 Appendix C 第 2 条要求「每条边界线/方法在 §1 中恰好出现一次」。

**为什么错**：接口清单不完整 ⇒ 实现者照 §1.2 连线会漏掉一条真实存在的边（该位的 setter 无生产者，正是 H13 当初要修的缺陷形态）。同时本文件也因此在 §1.1/§1.2 里没有声明它是否满足 I5 的每周期界。

**建议纠正方向**：在 §1.2 增补 `set_early_fired` 输出行（consumer = LRQ `set_early_fired`，fired = s2 且 `l1_hit ∧ ¬probe_skipped`，载荷与界与 LRQ §1.1 一致，并按 LU-B1 统一打包口径）。

---

#### [M] LU-M2 — §1.2 的 `LoadToDCacheReq` 仍是冻结的标量形状，未反映 ADR §14 G-2 的 `VLEN` 数据宽度对齐

```markdown
| `dcache_load_pa_req` | D-Cache (TB) | `LoadToDCacheReq(paddr, size, idx, is_frag1, memory_type)` (E3) — **one beat per cflow** | s2 issue; park-loop re-issue (§3.5) |
```

Block §3.1:279 与 §2.1 `ElemDataW`:153 已落地 G-2：`LoadToDCacheReq(phys_addr, size, data_out?, idx, is_frag1, memory_type)`，**D-Cache 数据宽度对齐 `VLEN`**。

**为什么错**：本文件同时宣称「one beat per cflow」（§1.2、§3.1a #2、§3.7）却用一个没有 beat 数据字段、且未标注 `VLEN` 宽度的请求形状来表达它——cflow 的回包 beat（§3.1a #4 的反向 bank map scatter 的数据来源）在接口层没有落点。实现者按本文件连出的会是 64-bit 标量表面积，与 Block 冲突。

**建议纠正方向**：把该行改写为 Block §3.1 的形状（`data_out?` + 「D-Cache 数据宽度 = `VLEN`，ADR §14 G-2」），并在 §3.1a #4 补一句：回包 beat 的 `VLEN` 宽数据按 entry 的 `bank_map` 逆映射拆字节进 MergeBuffer。

---

#### [M] LU-M3 — §1.2 的 `has_stale` 要 OR 上 LRQ 的 stale 标记，但 §1.3 的组合读清单里没有它

```markdown
§1.2:85  | `has_stale` | parent (W16) | bool per `tid` | … the OR is over this block's **in-flight pass marks** AND the `tid`'s **LRQ entry marks** …
§1.3:89  `rob_head` …, the committed redirect register (kill filter), LRQ `free_count` (the coalesce stage's generation hold — I12).
```

**为什么错**：§1.3 的组合读清单列出了 `rob_head`、三条前沿、`forward_resp.block_ref`、重定向寄存器、LRQ `free_count`，**唯独没有 LRQ 的 `stale_count`/`has_stale`**（LRQ §1.3:68 声明了该导出）。§1.2 的 OR 因此没有声明过的输入；而 §3.10:212 又把 §1.2 指为权威。结果是 `tlbi_sync_comp` 的 LRQ 项在本文件侧没有可实现的读路径。

**建议纠正方向**：在 §1.3 增列「LRQ `has_stale[tid]`（本结构自身已翻译 pass 的 OR 的另一半）」，并注明它是电平而非脉冲（LRQ §1.3 已有该性质）。

---

#### [M] LU-M4 — 本文件对 `visibility` 前沿的本地重述**缺少 barrier 子句**，与 Block 及本文件自己的测试矛盾

```markdown
§1.3:89  the `visibility` VSQ-id frontier — now the RAW registration/release key only (RAW §3.1 #1/§3.2 #1), NOT a load-completion gate …
§6:270   … the barrier clause remains a frontier fact (RAW's key), not a load park; …
```

Block §0:48 的权威定义是「`visibility` = the oldest VSQ entry not (PSQ-resident ∧ its RAW check complete) and not drained — **plus the barrier clause**」；ADR §10 明写该子句不可省（「a zero-cflow entry would otherwise be vacuously passed」）。§1.3 的重述没带它，§6 的测试却假定它存在。

**为什么错**：本文件把 `visibility` 当作 RAW 注册/释放键使用（§3.4 row 6、§3.5、§3.9），而缺少 barrier 子句的前沿会**vacuously 越过零 cflow 的屏障占位条目**并提前释放 RAW 注册 ⇒ 漏检违例。这不是纯表述问题：一个只依赖本文件 §1.3 的实现会造出错误的前沿语义。

**建议纠正方向**：把 §1.3 的 `visibility` 读改为「引用 Block §3.6 的定义（含 barrier 子句）」而不是本地重述，与 §1.2 对 `data_ready` 的处理方式（LRQ §1.2:53「cited, not redefined」）保持一致；§3.9 的证明 (a) 若依赖该前沿也需同步注明。

---

#### [m] LU-m1 — §1.2:80/81 引用了不存在的锚点「MergeBuffer §4 #5」

```markdown
| vector return-beat scatter | … **not** on bare `rob_idx` (MergeBuffer §3.1 #1/**§4 #5**), because under D-1=B …
| vector `flow_fault`        | … **entry_id** is required here for the same reason … (MergeBuffer §3.1 #1/**§4 #5**);
```

MergeBuffer 的 §4 是 `## 4. Timing`（一张 6 行时序表，无编号条目），不存在「#5」。这正是历史上出过事故的「引用指向不存在的 row」类别。

**建议纠正方向**：改为引用 MergeBuffer 中真实存在的陈旧到达过滤条款（其 §3.1 #1 已覆盖），或在 MergeBuffer 侧为该规则建立带编号的锚点后再引用。

---

#### [m] LU-m2 — §0 I12 用 F-32 把 fault 从「挂条目」类中排除，与 ADR §6a 的字面表述相左且无 supersession note

```markdown
§0:25  **The VLQ entry's hold is narrow (F-32):** only a **never-completing** uop holds its entry open — a **parked** pass (§3.5, the D-Cache wait) or a vector uop whose bitmap never fills. A **faulting** access is a **completion** … "failing" is not a hold class.
```

ADR §6a 第三条原文是「parked/**failing** uops hold the entry open」。本文件把 fault 判为 completion（与 §8 R2/R3 的 drain-then-trap 形状一致，技术上更自洽），但未在此处标注这是对 ADR 字面的收窄。

**建议纠正方向**：在该行加一行 supersession/澄清 note：ADR §6a 的「failing」在此收窄为「never-completing（park / bitmap 永不填满）」，fault 走 §3.4 row 2 的完成路径；或把该问题上报架构师确认。

---

#### [m] LU-m3 — §3.6 #6 未规定 high-side 失败重放时 `hold.frag0` 里低侧数据的处置

```markdown
§3.6 #6 (:183)  Replay: the first-failing side's cause is enqueued (once, for the cflow's LRQ entry); the whole pair re-executes on re-issue.
```

若低侧已在 s3 完成并把数据锁进 `hold.frag0`（#3:180），随后高侧才失败并入队 cause，重放时「整对重执行」意味着低侧会再走一遍并再次写 `hold.frag0`——本文件未说旧值是丢弃、保留还是会被二次写入覆盖（后者会把 §3.6 #4 的「single writeback」破坏成两份数据）。

**建议纠正方向**：在 #6 增补一句：任何一侧入队重放时，`hold.frag0` 在下一拍无效化（与该 cflow 的 entry 复用同一「一次」纪律），重执行后重新锁存。

---

#### [m] LU-m4 — §7/§8 混入了变更史时间线（模板要求不留变更史，作废处只留一行 supersession note）

§7:284–298 以「ADR §15 delta（the wave-2 pass）」「ADR §14 delta（this pass）」「ADR §16/§17 delta」分段罗列；§8:300–306 又以五个 TOMBSTONED 条目保留完整裁决叙事。模板 §9 / Appendix C 第 12 条明确「No legacy interfaces, no change-history narrative」。

**建议纠正方向**：把 §7 收敛为「相对 v1 的差异清单 + 一行 supersession note（旧读法 → 新读法）」；把 §8 的已裁决条目压缩成一行「已由 ADR §16 裁决，见 LoadUnit §x」或直接删除。LRQ 存在同类问题（LRQ-m3）。

---

#### [m] LU-m5 — `k ≤ MaxFlowNum` 的「构造上不可达」在多 coalesce 级并存时未证明

§3.1a #3:117 与 LRQ §1.1:40 称「k > MaxFlowNum 不可达，因为一个 uop 的 cflow 数受其 flow 数限制」。但 §1.0:43–51 的 s0 仲裁表是**每实例**的，四个源里第 3 行是「Vector cflow issue」，意味着 `LoadPorts`（3）个实例都可能在同一拍发出某个 vector uop 的 cflow；而 §2:107 明确**同一指令的多个兄弟 uop 的 `execute_vec_load` 接受之间无串行化**，即多个 `state_coalesce[uop_id]` 可以同时在飞并发射。Block §2.3:212 的 `FlowIssueRate = 1` 被表述为「**每条流水线** 1 cflow/周期（store 侧 Vector-STA 与 load 侧 Vector-LDU/coalesce 各为 1）」，本文件却从未说明 coalesce 级是「一条」流水线还是在每个实例里各有一份。

**为什么错**：若 coalesce 发射可同时在多个实例发生，则 k 上界不是 `MaxFlowNum` 而是数倍于此，LRQ §1.1:40 的「`k > MaxFlowNum` 是硬 raise 且在合法流上不可达」就可能在合法流上触发——这恰是 ADR §16 `g-1`/`g-P6` 要消除的那类硬 raise。

**建议纠正方向**：在 §1.0/§3.1a 明确「coalesce 级是单一流水线，每拍最多发射 1 个 cflow（Block §2.3 的 pacer）」，并把 §1.0 第 3 行改写为「该实例的 vector cflow 槽由 coalesce 级按 pacer 分配」；同时在 LRQ §1.1/§3.8 把 k 的上界表述为「≤ 标量实例数 + coalesce 的 pacer 上限」，使两侧可一起被断言。

---

#### [m] LU-m6 — `seqnum=0` 未标注其「冻结签名穿透」属性

§3.8:193 的 `fu_early_complete(cluster_id, iq_local_id, seqnum=0)` 符合 Block §3.1:282 的冻结签名与 §7:577 的 set-wide seqnum ban（穿透、非功能键），但本文件未给出该豁免说明，任何按「`grep seqnum` = 0」做的审计都会把它误判为违规。

**建议纠正方向**：在该行加半句「(the frozen ADR 0033 signature's pass-through — Block §3.1；never a functional key)」。

---

### 2.2 LoadQueueReplay (LRQ)

#### [B] LRQ-B1 — §6 `test_enqueue_kinds.py` 断言「首遍完成的 cflow 从不调用 s3 `enqueue`」，与 §1.1/§3.1 及 LoadUnit §1.2 直接冲突；若照此实现，条目泄漏

```markdown
§6:203  … a first-pass **completing** cflow never calls s3 `enqueue`; a replay-return reuses `lrq_idx` …
§1.1:38 **The s3 fate edge — never an allocation** … **complete → free** the **LRQ slot** …; **replay → reuse** the same entry …
§3.1:106 **The s3 `enqueue` — the fate edge: free on completion, reuse on replay.** Two arrival kinds …
LoadUnit §1.2:76  … s3 — **exactly once per pass that reaches s3** … the pass's *fate* edge (complete → free the existing entry; replay → reuse it with the new cause).
```

**为什么错**：s3 `enqueue` 的 complete kind 是**唯一的释放边**（本文件与 LoadUnit 都未声明任何其它释放端口：`generation_alloc` 是出生边，squash 只服务被 flush 的 uop）。若首遍完成确实「从不调用 s3 enqueue」，那么该条目就没有释放者 ⇒ LRQ 条目随每个标量 load 泄漏、free list 耗尽、generation 永久阻塞（ADR §6a 的 no-cycle 论证正是建立在「in-flight cflows complete and free entries」之上）。这是一条会被测试固化下来的错误规范——B 级而非 M 级，原因在此。

**建议纠正方向**：把该测试行改为与 §1.1/§3.1 一致的表述——「首遍**完成**走 s3 `enqueue` 的 **complete kind**（释放 `lrq_idx`，且只释放 LRQ 槽）；s3 `enqueue` **从不分配**」；真正要断言的是「从不分配」而不是「从不调用」。

---

#### [B] LRQ-B2 — 选择候选集把在 LoadUnit 流水线里的 cflow 也算进来（与 LU-B2 同一缺陷的 LRQ 侧）

见 LU-B2 的论证；本文件的落点是 §3.3:142（候选谓词）、§2:84（`scheduled` 的 writer 列）、§3.1:104（出生时 `blocking=False`）、§4:174（「next cycle → live/**selectable**」）。

**为什么错**：候选谓词缺少「不在流水线中」这一合取，而 `scheduled` 的语义是「被本结构选中重发过」，无法覆盖首遍与 park。后果是同一 cflow 被重发一份而原 pass 仍在飞（重复完成 / 重复释放 / MergeBuffer 重复 scatter）。§3.1:111 的 no-double-enqueue 断言只防住了「重复入队」，没防住「重复在飞」。

**建议纠正方向**：与 LU-B2 同一处修复——令 `scheduled` 在 `generation_alloc` 出生时置位（语义＝「cflow 有 pass 在飞」），或在候选谓词上加独立的在飞指示；两侧必须同时改。另建议在 §6 增一条 `test_no_double_inflight.py`：一个 cflow 从出生到首个 s3 fate 期间，`reissue_out` 不得出现它的 `lrq_idx`。

---

#### [B] LRQ-B3 — §3.5/§1.3 把 `¬scheduled` 当作「无 pass 在飞」，对首遍与 park 均不成立 → kill 补偿双开火（与 LU-B3 同一缺陷）

见 LU-B3 的论证；本文件落点为 §1.3:69、§3.5:150、§3.7:162。本文件 §3.5(b) 甚至把「parked-and-held」显式归入 `¬scheduled` 且断言「no LoadUnit row can fire」——而 LoadUnit §3.4 row 1 的 kill filter 对每个在 s3 重算的 pass（含 park 中的）都生效。

**为什么错**：Q36 的「ONE compensating `fu_real_complete` per early」在这两类常态路径上被打破（两次开火 ⇒ IQ 条目与 scoreboard 收到两份 real-complete）。§6:211 的「assert … the two paths are disjoint (no double-fire)」建立在一个错谓词上。

**建议纠正方向**：同 LU-B3——用「pass 在飞」量（建议复用改造后的 `scheduled`）作为互斥判据，并把 §1.3/§3.5/§3.7 三处的措辞从「`¬scheduled`（无 pass 在飞）」改为对该量的直接引用。

---

#### [M] LRQ-M1 — §1.1 把 `generation_hold` 列在 **CalleeIfcCL** 表里，但它被自述为「不是调用」

```markdown
§1.1:40  | `generation_hold` | LoadUnit/Vector-LDU coalesce stage … | combinational read | — | … Not a call: the generator polls `free_count` (§1.1/§1.2).
```

LoadUnit §1.2:71 则把它作为本块的输出侧（`generation_alloc` / `generation_hold` 同一行）处理。模板 Appendix B 要求每个接口小节标注传输类型；把「组合读」放进 CalleeIfcCL 表会让读者按「被调端口」去实现一条不存在的边（ADR §16 `g-1` 的整个论证都押在这条 poll 的语义上）。

**建议纠正方向**：把 `generation_hold` 从 §1.1 移入 §1.2 的状态读表（与 `free_count` 同行或合并），并在 §1.1 只保留 `generation_alloc`。

---

#### [M] LRQ-M2 — §1.2 的 `visibility` 行给出**自己的**定义却漏掉 barrier 子句，与 Block 及本文件 §6 的测试矛盾

```markdown
§1.2:52  **the RAW registration/release key (ADR 0043 §13 R5 — RE-SCOPED …):** an older store that is neither (PSQ-resident ∧ check-complete) nor drained. …
§6:214   … the barrier clause rides the frontier as RAW's key only.
```

Block §0:48 的权威定义带 barrier 子句（ADR §10：零 cflow 的屏障占位否则会被 vacuously 越过）。本文件对 `data_ready` 的做法是「cited, not redefined」（§1.2:53），对 `visibility` 却做了本地重述且重述不完整。

**为什么错**：本结构是 `visibility` 的两个消费者之一（`C_SMF` 的 promote 半边、`C_RAW` 的第二析取）。按本文件 §1.2 的本地定义实现，前沿会在屏障占位处 vacuously 前进 ⇒ 提前释放 RAW 注册 ⇒ 漏违例；而 §3.2a:115 与 §6:214 又假定 barrier 子句存在，文件内部即不一致。

**建议纠正方向**：把该行的定义改为对 Block §0/§3.6 的引用（保留本结构只陈述消费侧的定位），并显式写出「含 barrier 子句」。

---

#### [M] LRQ-M3 — §3.2 `C_RAW` 引用了错误的锚点「RAW §3.1 #4」

```markdown
§3.2:136  `¬raw_full ∨ is_not_before(visibility, uop.sq_snap)` — **the visibility form per §13 R5** (RAW §3.1 #4: the last blocking store became visible …)
```

RAW §3.1 的 #4 是 **Nack**（`need_enqueue ∧ free_list.empty`），可见性释放是 **RAW §3.2 #1**（「All older stores visible: `is_not_before(visibility_frontier, entries[i].sq_snap)`」）。

**建议纠正方向**：改为 `RAW §3.2 #1`。

---

#### [M] LRQ-M4 — §3.5 引用了错误的锚点「RAR §3.2 #2」

```markdown
§3.5:150  … RAR's own squash source (§3.2 #2, its `squash_cancel` on the same fan-out, W13 order 4) clears them …
```

RAR §3.2 是「Release marking (the E1 consumer)」且**没有编号条目**；squash 释放是 **RAR §3.3 #2**（`### 3.3 Entry freeing` → 2. **Squash:** the entry's `rob_idx` is flushed (W13 order 4)）。

**建议纠正方向**：改为 `RAR §3.3 #2`。

---

#### [M] LRQ-M5 — §1.1 `enqueue` / `set_early_fired` 的「1 次调用 + `reqs ≤ LoadPorts`」与 LoadUnit 的每实例调用不闭合

同 LU-B1；本文件落点为 §1.1:38（`enqueue`，`(tid, reqs: […])`、1 call）与 §1.1:43（`set_early_fired`，`(tid, lrq_idxs ≤ LoadPorts)`、1 call）。

**建议纠正方向**：与 LoadUnit 在同一批次里统一口径（打包者 = LoadUnit，或子队列改界），并在本文件 §1.1 注明打包者的名字。

---

#### [m] LRQ-m1 — §1.3 `reissue_out` 载荷里的 `sched_index` 在 §2 未声明，是 pre-R3 模型的残留

```markdown
§1.3:67  | `reissue_out` | `(cflow payload incl. the entry's resolved-address identity, `sched_index`, **`retranslate: 1 bit`**) | **1/cycle** …
```

§2 的字段表（:83–96）没有 `sched_index`；§1.1:38 指出「pre-R3 读法只在重发路径上提供 `sched_index`」。R3 AMENDMENT 之后句柄已是 `lrq_idx`，该字段既无声明又已冗余。

**建议纠正方向**：删除 `sched_index`（载荷改由 `lrq_idx` 命名条目），或在 §2 补一行并给出唯一写者。

---

#### [m] LRQ-m2 — 「stale」与「`C_TM` 未决」叠加时的选择类归属未定义

§3.6:156 说 stale 条目「is not selectable **by normal selection** … it is selectable **only as the re-translation selection class**, admitted on the level move」；而 §3.2:130 给 `C_TM` 的唤醒是**per-request `translate_result` hint 匹配**。一个既带 stale 标记、cause 又是 `C_TM`（TLBI 到来时尚未拿到翻译）的条目，同时落在两条唤醒规则下：本文件未说哪条胜出、cause 是否被改写、`retranslate` 位是否仍置 1。

**建议纠正方向**：在 §3.6 补一句优先级（建议：stale 类优先，且重翻译回包后按 hint 匹配重新判定 `C_TM`），并在 §6 增一例覆盖「stale ∧ C_TM」的叠加。

---

#### [m] LRQ-m3 — §7/§8 混入变更史时间线（模板要求不留变更史）

§7:229–244 以「ADR §14 delta」「ADR §15 R3 AMENDMENT」「H13」「H14」「LOD-1」「G-8」「ADR §16/§17 delta」逐条罗列；§8:246–253 五个 TOMBSTONED 条目保留完整裁决叙事（其中 §7:244 甚至为「自证式字面量」写了自我辩护）。

**建议纠正方向**：与 LU-m4 同——§7 收敛为差异清单 + 单行 supersession note；§8 的已裁决项压缩为一行指向 ADR。

---

### 2.3 跨文件 / 闭环专项结论（按任务清单 B 逐条）

| 检查项 | 结论 |
|---|---|
| **重放闭环完备性**：八条 cause（C_FF / C_TM / C_MA / C_ST / C_SMF / C_SO / C_RAR / C_RAW）是否都有「录入→唤醒→重放→再发生时的重入/防饥饿」 | **是，八条都有唤醒**（LRQ §3.2:128–136）：C_FF←`data_ready`∨`sq_empty`；C_TM←per-request hint 匹配；C_MA←`st_addr_ready`∨`mdp_wakeup`∨`sq_empty`；C_ST←`drain`∨`sq_empty`；C_SMF←`drain`∨`visibility`；C_SO←`rob_head`；C_RAR←`¬rar_full`∨ become-oldest；C_RAW←`¬raw_full`∨`is_not_before(visibility, sq_snap)`。§3.8:168 给出了每个生产者在 LRQ 之外的活性论证。未发现「进了 Replay 却无唤醒者」的死条目。 |
| **同一条目是否会被重复入队而没有去重** | 入队侧有保护（LoadUnit §3.4 row 3 的 hard assert + LRQ §3.1:111）。**但在飞侧的重复防不住**：见 LU-B2 / LRQ-B2（候选集含在流水线中的 cflow）。另 LRQ §1.1 与 LoadUnit §1.2 对「enqueue 是否用于首遍完成」说法相反（LRQ-B1），会直接破坏去重断言的可实现性。 |
| **park 是否有饥饿路径** | park（LoadUnit §3.5）不是 LRQ cause，靠 D-Cache 回包退出，TB 有界；§5 记录了 `C_DM` 兜底。**但 park 中的条目同时是选择候选**（LU-B2），且 park 的 kill 补偿会被开火两次（LU-B3）。 |
| **与其它具体同类子队列边界** | 清晰：LRQ §5:190 明确「无 load 侧 NSQ、无 load 侧 ORB」，NSQ 是向量专用且归父层；与 VLQ 的边界是 per-cflow vs per-uop，且 `rar_reg` 已删除（G-4/g-L13）使 RAR↔LRQ 只有 RAR 侧的 `lrq_idx` 一条关联。未发现职责重叠。 |
| **两份文件之间的接口契约闭合性** | 大体闭合：`generation_alloc`（含组合返回 `[(lq_idx, lrq_idx)]`）、`generation_hold`（LRQ-M1 分类例外）、`reissue_out`+`retranslate`、`tlbi_inv`、`set_early_fired`、`has_stale`、`kill_real_complete` 均两侧对齐。未闭合的三处：**enqueue 的 `tid`/`reqs[]` 与调用次数**（LU-B1/LRQ-M5）、**首遍完成是否走 enqueue**（LRQ-B1）、**`scheduled` 的语义**（LU-B2/B3）。 |
| **与 Block §3 接口契约的一致性** | Block 声明而此处未实现的：`LoadToDCacheReq` 的 `data_out?` / `VLEN` 宽度（LU-M2）、`visibility` 的 barrier 子句（LU-M4/LRQ-M2）。此处声明而 Block 无对应的：未发现。Block §2.3 `DTLBPorts=7`、`FlowIssueRate=1`、`LRQSize` 独立、（`LRQSize ≥ MaxFlowNum`）均被正确消费。 |
| **§2 状态字段双向检查** | LoadUnit：声明即使用（含 `lrq_entry_id`、`stale`、`early_fired`、`state_coalesce`）。LRQ：`sched_index` **用了未声明**（LRQ-m1）；其余声明即使用，`rar_reg` 为 struck 行且已说明不得恢复。 |
| **首次出现的术语是否有定义** | `cflow`/`bank_map`/`mb_link` 在 §3.1a 与 §2 就地定义；`is_not_before` 明确「defined once in Block §0 … cited, not redefined」（LRQ §0:24）；`data_ready` 引用而非重定义（LRQ §1.2:53）。**唯一破坏自包含的是 `visibility` 的本地重述**（LRQ-M2/LU-M4）。 |
| **多触发源的优先级与同拍仲裁** | LoadUnit §3.4 决策表按行 1→6 优先级求值，row 3 内部给了 cause 仲裁 `C_TM > C_SO > C_ST > C_MA > C_RAW > C_RAR > C_FF > C_SMF`（:164），并有「同拍多 cause 只入队一次」的 hard assert。LRQ §3.3 给了两级选择（data-class 优先 → 最老）与 §4:184 的 intra-pass 顺序。**唯一缺仲裁的是 stale 与 `C_TM` 的叠加**（LRQ-m2）。 |
| **HW 友好性** | 无界循环：无（选择是单拍确定性最老扫描；poll 读已提交前沿）。超宽 CAM：无。无限重入：受「spurious wake 只浪费一次往返」原则约束（LRQ §1.2:61）。组合逻辑全队列扫描：LRQ 的最老扫描与 RAR/RAW 的 CAM 一致，是本集合既有形态。**风险点**是 park 占住整条实例（§3.5 已记录）与 `k` 上界未证明（LU-m5）。 |
| **状态写权限唯一** | 大体唯一且明确（LRQ §2 的 writer 列 + mutation discipline:98；LoadUnit §2:109）。**例外**：`scheduled` 的实际写者与候选谓词需要的写者不一致（LU-B2/B3）；`generation_alloc` 是否也写 `scheduled` 未定。 |

---

## 3. 就绪度结论

两份文件对 ADR 0043 的**保真度很高**：适用裁定 57 条中 49 条完整落地，高危项全部到位——§6a 的新角色分工（VLQ per-uop / LRQ 为 per-cflow 的 PSQ+ORB 类比）无 LRQ-即-VLQ 残留；cflow 侧的 load 对称性（一次翻译一个 beat、64B 不跨 4K、反向 bank map scatter）与「重放从 LRQ 条目已解析地址出发、绝不重读操作数」都写成了硬约束；G-6 把 nuke 与 live-entry 重放彻底分离；G-7 的双载体、G-8 的 `drain ∨ visibility`、G-4/g-L13 的 `rar_reg` 删除、g-L11 的第五前沿、g-1/g-P6 的节奏对、R3 AMENDMENT 的 generation 句柄（含组合返回与并集装配）均在位；已作废旧模型（`paddr2`、`marker bundle`、`vec_inactive`、`LRQ==VLQ`、`st_data_ready_vec` 活用法、whole-chunk splice、F-59/60/62）零残留，`seqnum` 唯一出现是冻结签名穿透且符合 set-wide ban。**但两份文件都还不能作为实现的唯一输入**：存在 3 条 B 级缺陷会直接导出错误硬件——(1) LRQ 的选择候选集把仍在 LoadUnit 流水线里的 cflow（首遍与 park）算作可重发候选，缺少「在飞」指示；(2) 由此派生的 kill 补偿「按 `scheduled` 互斥」在首遍与 park 两类常态路径上失效，会双开火 `fu_real_complete`；(3) LRQ §6 的测试断言「首遍完成从不调用 s3 `enqueue`」与 §1.1/§3.1 及 LoadUnit §1.2 直接冲突，若照此实现则 LRQ 条目无释放者而泄漏；此外还有 high-side 注入时刻自相矛盾、`LoadToDCacheReq` 未跟 G-2 加宽、`visibility` 本地重述漏 barrier 子句、两处引用锚点错误、以及一个把 `k ≤ MaxFlowNum` 建立在未证明前提上的推导。修完 3 条 B 级与 9 条 M 级（并统一 enqueue 的打包口径）后，这两份文件可达到实现就绪；在此之前建议**不要**把它们交给 Phase 2 实施。

---

## 4. 需架构师裁决的事项（ADR 未覆盖 / 规格无法自决）

1. **`scheduled` 的语义与候选谓词**（LU-B2 / LRQ-B2 / LU-B3 / LRQ-B3）：需要裁定 `scheduled` 是否改为「cflow 有 pass 在飞」（由 `generation_alloc` 置位、任意 s3 fate 清除），还是另设独立的 `in_pipe` 指示。两种选法都会同时改动 LoadUnit §1.0/§2/§3.4 与 LRQ §2/§3.3/§3.5/§3.7，且决定 kill 补偿的互斥判据。ADR 0043 只规定了「条目在 generation 分配、s3 是 fate 边」，未规定在飞指示。
2. **ADR §6a「failing uops hold the entry open」的收窄**（LU-m2）：LoadUnit 的 F-32 把 fault 判为 completion，与 ADR 字面相左。需确认是采纳收窄（并在 ADR/文件留 supersession note）还是恢复 ADR 字面的「failing 挂条目」。
3. **`k`（每周期生成 cflow 数）的上界**（LU-m5）：Block §2.3 的 `FlowIssueRate = 1` 是「每条流水线」，而 LoadUnit §1.0 让每个标量实例都能发 vector cflow、§2 又声明兄弟 uop 的 coalesce 无串行化。若 coalesce 发射可并发，`k > MaxFlowNum` 就在合法流上可达，与 LRQ §1.1 的「不可达 + 硬 raise」矛盾。需裁定 coalesce 级是单一流水线（每拍 1 cflow）还是可并发，并把 `k` 的上界写进 Block §2.3 / LQSupport §1.1 / LRQ §1.1 三处。
