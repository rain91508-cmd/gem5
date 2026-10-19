# S6 — LSQv2_StoreSetCL_SubBlock_Spec.md 独立评审报告

## 覆盖范围与总体评价

- 全文逐行通读 `LSQv2_StoreSetCL_SubBlock_Spec.md`（247 行）；对照 `_TEMPLATE_CL_Block_Spec.md` Appendix A/B；按点核对 peer：`LSQv2_Block_Spec.md`（§0/§2/§6/§7/§8）、`LSQv2_LSQParentCL_SubBlock_Spec.md`（W1c/W1d/W4/W14/W20、§3.2 行 8/8b、§3.4）、`LSQv2_VirtualStoreQueue`（§3.2 #1a/1b、FREE/DEALLOC、G-50 行）、`LSQv2_PhysicalStoreQueue`（reader_guard/drain pop 行）、`LSQv2_StoreUnit`（§1.2 mark 行）、`LSQv2_LoadUnit`（§3.3 行）、`LSQv2_LoadQueueReplay`（mdp_wakeup/C_MA 行）、`LSQv2_LoadQueueRAW`（nuke_out 行）、v1 `StoreSetCL_SubBlock_Spec.md`（头部/§1.5）、`MemDepUnit`/`IQ` 点状 grep；ADR 0017/0035/0042/0043。
- 总体：预测器主干（dispatch 更新点、三 clear 边、mdp_wakeup→C_MA、strict 门、CSR 门控）语义基本闭合、可实现，唤醒链在 LRQ/LoadUnit 侧有真实消费者；但 squash 范围谓词与 parent 行 8 直接冲突（Blocker）、I5 与多 STA/多 insert 扇入无法共存（Blocker）、以及 LFST 多写者仲裁缺失、§2 与 §3.2 阈值清除矛盾、"ADR 0035 addendum" 与 "Block §7 metrics" 无实据、数字复述违反本文件自己的 "no number restated" 纪律。§7/§7.1/§8 三处账本 + 裁决史/轮次 id 大面积渗入 §0–§5 正文，是本文件自包含性与无冗余两项标准上最系统性的一族缺陷。
- 统计：Blocker 2 / Major 8 / Minor 16 / Editorial 2，共 28 条。

### F-01. squash 无效化范围与 parent 行 8 的 include 语义直接冲突
- 严重度: Blocker
- 类别: 2
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:124 / §3.4（另 :19 §0 Key migration）
- 证据:
  > 1. Walk `state_storeList`: invalidate every entry with `is_after(entry.vsq_id, squashed_sq_idx)` … (wrap-aware …)
  - parent :162:「**`squashed_sq_idx` is the boundary slot's emitted vsq_snap frontier** (the range bound — the invalidation covers the VSQ ids **at or after** it, per ic_include_squash_inst — ADR §20 G-38…)」
- 问题: parent §3.2 行 8 规定 order-8 覆盖 **at-or-after**（`is_not_before`，随 `ic_include_squash_inst` 含边界）；本文件用严格 `is_after`，边界槽自身的 store 恰被漏掉——被 flush 的边界 store 的 storeList/LFST 项在 squash 拍仍存活，直到 dealloc 才经 8b 清除，正中 V2-F3 要消灭的 stale-prediction 类。
- 建议: §3.4 #1 与 §0:19 改为 `is_not_before(entry.vsq_id, squashed_sq_idx)`（含边界的 include 规则以 parent §3.2 行 8 为唯一来源，本文件只引用不复写范围语义）。

### F-02. I5「≤1 call/interface/cycle」与 per-uop/per-insert 多扇入不可同时成立
- 严重度: Blocker
- 类别: 1
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:26, 117, 48, 73 / §0、§3.3 step 2、§1.1、§2
- 证据:
  > **I5/I6:** ≤ 1 call per interface per cycle; det=1.
  > payloads from multiple STA instances completing in one cycle are batched up to `DependentBroadcastWidth` per `tid`
  - `pending_*` (per §1.1 port) — 单一 Layer-1 寄存器（:73）；Block §2.3：`storeAddrPorts=2`(+`VStoreAddrPorts=1`)、`Load/StoreInsertPorts=4`；parent W4 的 PSQ 腿已被 ADR §20 M6 明文放宽为 ≤3 calls/cycle。
- 问题: 一拍内最多 3 个 STA s1 uop 调 `mark_store_addr_ready`、4 个 insert 调 `check_inst`/`alloc_store`；本文件一面把 I5（multi-call FORBIDDEN，F6-4）引为自身约束、`pending_*` 每端口只有一个，一面又声明"multiple STA instances completing in one cycle"且参数被 RULED 2026-10-07 冻结为单 `vsq_id`——三条规则互斥，按文本不可构造，F6-4 的两条出路（合并成多 entry 调用 / 多实例）在 W1c/W1d/W4 的 StoreSet 腿上均未落地。
- 建议: 在 §1.0/§1.1 为三个输入面各声明每拍上界与形态（推荐照 M6 先例：`mark_store_addr_ready` 与 `alloc_store` 声明 `[ids] ≤ storeAddrPorts+VStoreAddrPorts` / `≤ StoreInsertPorts` 的多 entry 调用并配多槽 `pending_*`），并同步 parent W1c/W1d/W4 行；单一来源落在本文件 §1.0 契约表。

### F-03. `state_lfst` 写者栏宣称被 threshold clear 清除，与 §3.2 #5 矛盾
- 严重度: Major
- 类别: 1
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:69 / §2 state_lfst 行（对照 :106 §3.2 #5、Block §2.2 StoreSet clear period 行）
- 证据:
  > …§3.3 step 3 translation — F3-12); **threshold clear**
  - §3.2 #5(:106)：「clear the whole **SSIT** (all invalid, strict bits included) and reset the counter」；Block §2.2(:200) 同样只清 SSIT。
- 问题: §2 说 LFST 也由 threshold clear 清除，§3.2 #5 与 Block §2.2 均只清 SSIT；若照 §2 实现，阈值拍会把 dispatched-not-yet-translated store 的 LFST 行清掉，直接违反不变量 #1 的 ⇐ 方向。
- 建议: 删除 :69 行尾的 "threshold clear"；threshold 效应唯一来源 = §3.2 #5（引 Block §2.2），LFST 行只保留三个 clear 边。

### F-04. strict 置位条件在 §3.2 #2 之后不可判定（步骤顺序破坏"首次违例不置位"）
- 严重度: Major
- 类别: 3
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:103-104 / §3.2 #2→#3
- 证据:
  > 2. **SSID link:** both SSIT slots ← one shared SSID …
  > 3. **strict set rule (V2-F4):** if the **load's** SSIT slot was already valid … set `strict=1` … A **first** violation on an untrained PC never sets strict.
- 问题: #2 会把 load 槽写为 valid；#3 若按编号顺序对同一 pass 的状态求值，则每次违例都会置 strict，与 #3 末句自相矛盾。唯一可行读法是"#3 读 #2 之前的旧 valid 位"，但文本没有声明这一点（也没有 latch 旧位的规则），FF 语义下需要显式的 pre-train 采样。
- 建议: 将 #3 改述为「以本调用 #2 写入**之前**的 load 槽 valid 位为准（读 FF 旧值）」，或把 #3 提到 #2 之前并把结论写入 §4（violation 行）。

### F-05. 同一 LFST 行的同拍 write/clear 冲突无仲裁规则（4 个写者）
- 严重度: Major
- 类别: 3
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:91, 118, 125, 129 / §3.1 #4、§3.3 step 3、§3.4 #2/#5（对照 template Appendix C 检查项 3）
- 证据:
  > #4 … on hit write `LFST[ssid] ← {valid, vsq_id, rob_idx}` …
  > step 3 … if `state_lfst[ssid].valid ∧ state_lfst[ssid].vsq_id == vsq_id` → `state_lfst[ssid] ← invalid`
- 问题: guard 读 FF 旧值：若同拍 younger store Y `alloc_store` 写 `LFST[s]`、older store X 的翻译 clear（或 squash walk/free_store）也命中 `LFST[s]`，两个写都进入 `@update_ff`，谁赢未定义——§3.3 step 3 的"younger overwrite 靠 guard 存活"论证只在 younger 写**早于**本拍时成立。Appendix C 要求 every multi-writer register 有仲裁规则，本文件四条规则（§3.1 #4、§3.3、§3.4 #2/#5）都无优先级声明。
- 建议: 在 §3.1 #4 或 §4 增加一行同拍写优先级（建议 alloc_store 写 > 同拍 clear，"youngest wins"与 :48 的 XS 语义一致），唯一落点本文件 §4。

### F-06. V2-F3 的两处关键出处无实据："ADR 0035 addendum" 与 "Block §7 metrics"
- 严重度: Major
- 类别: 4
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:10, 24, 125, 127, 195 / §0 V2-F3、§3.4 #2/#3、§7
- 证据:
  > ADR 0035 addendum (`clear_lfst` gating) …
  > v1's three trigger sites were gated on `fsm=="idle"` and **never fired** … the acceptance counter `clear_lfst_fires` is **0 in v1** … (**Block §7 metrics**)
- 问题: ADR 0035 全文无 addendum（ADR 目录内 "addendum" 仅指 DTLBProbeCL E2）；v1 spec 无 idle 门控 trigger site；Block spec 无 `clear_lfst_fires`（grep 为 0）。即 V2-F3 的动机证据与验收计量都落在不存在的出处上，实现者无法核对 >0 门限归属；规则本体（无条件 walk）仍可实现。
- 建议: 将出处改指真实载体（v1 代码评审记录/Block §7 增设 metric 行二者择一）；若 Block 侧不宜增行，就把「clear_lfst_fires > 0」的唯一规范来源收进本文件 §3.4 #3/§6，并删 "Block §7 metrics" 与 "ADR 0035 addendum" 字样。

### F-07. ADR 0035 Decision 5（squash 后 LFST recompute）被静默废弃，未入 §7 退役账
- 严重度: Major
- 类别: 2
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:120-130 / §3.4（对照 §7 全节、header :10）
- 证据:
  - ADR 0035 Decision 5：「On squash, invalidate younger entries and **recompute** `LFST[ssid] = sq_idx` of the max-seqnum surviving store per affected SSID」
  - 本文件 §3.4 只有 invalidate + guarded clear，无任何 recompute；§7 v1 Delta 只记 `clear_lfst` 无条件化，未记 D5 退役。
- 问题: 文件 header 声明 carried ADR 0035，读者循引用入 ADR 会看到一条被本文件违反且未被任何退役记录取消的规则；预测质量语义（flush 后同-SSID 幸存 producer 归位）就此消失且无裁决痕迹。
- 建议: §7 增加一行「ADR 0035 D5 (squash-recompute) retired by v2 per-uop keying — invalidated entries' SSID rows stay invalid until next `alloc_store`」并给一句 why；唯一账本 = 本文件 §7。

### F-08. 「no number is restated here」被本文件多处数字复述直接违反
- 严重度: Major
- 类别: 1
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:26（规则）vs :32, 70, 126, 215, 238 / §0 sizing bullet、§1、§2、§3.4 #2、§7.1、§8
- 证据:
  > every use cites a Block row and **no number is restated here** (:26)
  > `SSITEntries = 1024`, `LFSTEntries = 64`, … `strictResetPeriod = 8192` (:215；另 :238 同值 + :126 "128 + 64 at parity" + :32 "`SSID` = 6 bits")
- 问题: 同一文件里 citor 纪律与 §7.1/§8/§3.4/§1 的裸数字并存；今天与 Block §2.2 相符，但 Block 一旦 retune，本文件即成为漂移的第二账本——这正是该规则要防的事。
- 建议: §7.1/§8/§3.4 #2 的历史行改为行名引用（"Block §2.2 StoreSet SSIT row"），删除数值；如坚持保留,必须把 §0:26 的绝对措辞改为"仅 §7/§8 strike 记录允许带旧值"并限定例外范围。

### F-09. §7 / §7.1 / §8 三套账本对同一现行规则各写 2–3 遍
- 严重度: Major
- 类别: 6
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:189-247 / §7、§7.1、§8
- 证据:
  - free_store 运输链完整重述于 :21、:52、:129、:182、:200、:213、:239-240、:243（≥6 处全文级）；W4 shrink 裁决重述于 :21、:50、:112、:191、:231、:245；F3-12 重述于 :50、:69、:77、:118、:196、:214、:231。
- 问题: §7.1 自称"§7 历史所留现行规则、one code path each"，§8 又把同一批 CLOSED 记录第三次全文抄写（:232 甚至声明 census 单一来源是 §7，自己却再写一条）；三套账本已是 F-03/F-08 类漂移的温床，违背"无重复规范"验收项。
- 建议: 现行规则唯一落点 = §0–§5；§7 收缩为一行式 retired-list；§8 只留真开放项（现为空，见 F-27），CLOSED 详情整体移入 ADR/评审账本。

### F-10. 裁决史/轮次 id 渗入 §0–§5 规范性正文
- 严重度: Major
- 类别: 8
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:21, 50, 51, 70, 78, 114, 126, 129, 134, 245 / §0、§1.1、§2、§3.3、§3.4、§3.5
- 证据:
  > (RULED 2026-10-07, recorded here as this port's seal) (:21)
  > (**PAR-23 name seam:** …) (:51)；"(R3 F-33)""M11/F-B4/PT-H21""R3 F-17""R5 finding, corrected here""C1-21""[F-32]" 等同型
- 问题: 正文端口行/状态行内嵌裁决日期、评审轮次 id 与 strike 叙事（§3.3 一整段为 ADR §20 G-12 的"为什么不是另一条理由"辩论），实现者需要从裁决史里淘现行规则；本文件自己的 §7/§7.1 存在意义即被架空。
- 建议: §0–§5 只留现行规则加 id 引注（"ADR §20 G-42"一词即可）；日期/seal/辩论全部下沉 §7。唯一现行规则来源不变，叙事来源统一 §7。

### F-11. "parent 行 8 保留 v1 名 squashed_num" 的描述与 parent 实际文本不符
- 严重度: Minor
- 类别: 2
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:19, 51 / §0、§1.1 squash 行
- 证据:
  > the parent's row 8 keeps the v1 name `squashed_num` (:19)
  - parent :162 行 8 声明的是 `squash(squashed_sq_idx, tid)`，其 PAR-23 括注指 seam 在 **Block §6.6 的 `ic_squash` 冻结签名**保留 `squashed_num`，且已裁定 CLOSED/BY DESIGN。
- 问题: 端口签名本身两边一致（无实现后果），但 seam 归属写错，后续按"parent 行要改名"理解会发起错误改名请求。
- 建议: :19/:51 改为"外部 `ic_squash` 签名保留 `squashed_num`；parent 行 8 与本端口均已是 `squashed_sq_idx`"。

### F-12. 8b 的 cancel-path 触发未纳入本文件的 free_store 运输链
- 严重度: Minor
- 类别: 2
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:52, 129 / §1.1、§3.4 #5
- 证据:
  > the PSQ's **drain pop** fires W20 → VSQ FREE/DEALLOC → row 8b → this callee（两处同型链）
  - parent :144/:162 + ADR §20 G-50：「order 8b fires for squashed **pre-STA** uops too — a **cancel-path free**, not only the drain-path dealloc」。
- 问题: 本文件的单链表述（§7.1 :213 同）漏掉 cancel-path 这一 8b 触发源；靠"idempotent no-op"侥幸兜住结果，但读者按链实现会以为 8b 只随 W20 到。
- 建议: §3.4 #5 在 M3 双触发之外补一句 8b 亦随 cancel-path dealloc 触发（唯一来源 = parent §3.2 行 8b/G-50，本文件仅引用）。

### F-13. v1/v2 同名共存已被处置，但删除悬置且引用不可解
- 严重度: Minor
- 类别: 6
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:8, 225 / header、§7 末行
- 证据:
  > the v1 spec file (`StoreSetCL_SubBlock_Spec.md`) is **deleted at cutover** (spec-set §6; Block §8). (:225)
  - 实测：v1 文件仍在目录中（带 SUPERSEDED 头指回本文件；Block §8 :697 行为 "deleted — replaced by LSQv2_StoreSetCL"）。
- 问题: 有效性判断无歧义（两文件互认 + Block §8 账目），但"deleted at cutover"的 cutover 触发条件未定义，且 "spec-set §6" 在本文件不可解析；只要 v1 文件在盘，双份 StoreSet 规范并存的状态就无人负责收口。
- 建议: :225 仅引 Block §8（可解析），并把 cutover 触发（哪个门/哪次 pass 执行删除）写明或转交 Block §8 账本；本文件不重复维护删除承诺。

### F-14. 不可解析引用："spec-set card 15"、"response-doc"、"v3 doc"
- 严重度: Minor
- 类别: 4
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:25, 134, 157, 169 / §0 V2-F4、§3.5、§5
- 证据:
  > "wait even when the predicted dependency is not certain" (spec-set card 15) (:25, :134)
  > The **response-doc**'s rename … (:169)；"the **v3 doc** gives no value" (:157)
- 问题: 三处均未给仓库路径/日期文件名，评审与实现无法回查；strict 语义本身已由 V2-F4+§3.5 给全，故为出处缺陷而非规则缺失（XS §11.1 可经 docs/xiangshan/xiangshan-lsq-spec.md 解析，不计入）。
- 建议: card 15 给路径或删引；response-doc/v3-doc 改为具体文件名+日期，或改写为"由 ADR §17 g-P2 批准"这类已可解析的出处。

### F-15. `xor_fold_hash` 全文合集内无定义
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:68, 87, 158 / §2、§3.1 #1、§5
- 证据:
  > `ssit_idx = xor_fold_hash(pc) & (SSITEntries-1)` (:87)；§5:158 仅 "PC hash = XOR fold"
  - grep 全 block_spec_cl 集，`xor_fold_hash` 只出现于本文件两行；v1 侧只有 `calcSSID(PC)=((PC^(PC>>10))%LFSTSize)`（MemDepUnit §2.2）。
- 问题: fold 的位段/宽度未定，而 §3.2 #1「Hash both PCs to SSIT indices」必须与之同函数才成立；det=1 的 A/B 与测试预期需要一个确定 hash。
- 建议: §5 内联一条公式（hash 属机制不属 Block 常量，不违 F-08 的纪律），并注明 store/load 两侧共用。

### F-16. zero-participation store 只论证了 strict 门，未论证 non-strict `C_MA` 等待
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:114 / §3.3 "Zero-participation uop"
- 证据:
  > the strict gate reads the published `st_addr_ready_frontier`, which **excludes** a settled `psLsElem = 0` uop from its candidate set (PSQ §3.8) — so a strict load is not held…
- 问题: non-strict 的 `C_MA` waiter 以该 uop 的 `vsq_id` 作 `block_ref` 等待**同一条 frontier**；frontier 的候选集排除规则对 non-strict 等待同样关键，此处却只对 strict 声明——若排除只在 strict 门成立，此类 load 永不被唤醒（LRQ §3.2 的 frontier 测试未按本拍可推断）。
- 建议: 该段补一短语：candidate-set 排除作用于 `st_addr_ready_frontier` 本身、strict/non-strict 同一（唯一来源 = parent §3.4/PSQ §3.8 的 frontier 定义，本文件引用即可）。

### F-17. §6 断言"duplicate-insert assert fires"，但正文从未规定该 assert
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:182, 78 / §6 test_storelist_removal_edges、§2 不变量 #2
- 证据:
  > **Negative (the pre-fix bug):** with `free_store` disabled, assert the duplicate-insert **assert** fires (:182)
  - §3.1 #4 的 insert 规则对"key 已有 live 项"未定义任何行为（hard raise/覆盖均未写）。
- 问题: 测试义务引用了一个非规范行为；无正文规则时该测试无法判定通过与否。
- 建议: invariant #2 或 §3.1 #4 增加一句「insert on a live `vsq_id` key ⇒ hard assert」。

### F-18. `ss_dep` liveness gate 在 LRQ 自称 home 的同时被本文件全文复写
- 严重度: Minor
- 类别: 6
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:90 / §3.1 #3
- 证据:
  > **The gate the consuming wait must apply …: read the target VSQ entry's `allocated` bit first, and a STALE TARGET RELEASES THE WAIT …** The wait's own statement of the gate is LoadUnit §3.3's `C_MA` branch and LRQ §3.2.
  - LRQ :147:「the liveness gate on `block_ref` (ADR §20 G-18 —**the gate's home; cited, not restated**)」。
- 问题: 同一 gate 规则两处各写全文，且两边对 home 的主张相反（本文件"consumer 各自陈述" vs LRQ"home 在此、只引用"）；现行内容一致，属漂移高风险。
- 建议: :90 收缩为一句义务声明 + 指向 G-18/LRQ §3.2；比较器规则唯一来源 = ADR §20 G-18/LRQ。

### F-19. store 侧 `check_inst` 的 "seed alloc_store" 说法与其签名及自身流程互相抵消
- 严重度: Minor
- 类别: 7
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:47, 48, 91 / §1.1、§3.1 #4
- 证据:
  > For a **store**, the `ssit_hit`/`ssid` half seeds `alloc_store` (:47)
  > `alloc_store` … SSIT lookup by `pc` … (:48)；§3.1 #4「same SSIT lookup」(:91)
- 问题: alloc_store 收 `(tid, pc, vsq_id, rob_idx, is_vector_uop?)`，无 seed 字段，且自行重查 SSIT——"seeds" 无对应载体；store 侧那次组合查询因此没有任何存活消费者（与 :48 特意写明"ssid 不回显 StoreUnit"的精神冲突）。
- 建议: 二选一：删 "seeds" 句并声明 store 侧不查（W1c 的 insert_store 腿收窄）；或在 W1d 签名加 ssid。唯一落点 §1.1+parent W1c/W1d。

### F-20. reset 期间的入站调用未定义
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:32, 66-73 / §1 前言、§2
- 证据:
  > All CalleeIfcCL inputs except `check_inst` buffer into `pending_*` (Layer 1) and apply in this block's `@update_once` (:32)
- 问题: §2 各结构有 Reset 值，但 reset 有效期间到达的 `alloc_store`/`violation`/`squash` 是丢弃、延后还是照常 apply 未规定（template Appendix C #5 要求 reset 路径覆盖每个 §2 结构且行为可判定）；父级 reset 规则也未被引用。
- 建议: §1.0 加一行 reset 行为（推荐引用 parent/Block 的统一 reset 纪律；若无，声明"reset 期间不接收调用，由 parent 门控"）。

### F-21. §6 v1 迁移行仍写 "re-keyed ports (`sq_idx`/`rob_idx`)"，与 g-P2/PAR-28 现行命名相悖
- 严重度: Minor
- 类别: 6
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:187 / §6 test_v1_suite_migration
- 证据:
  > migrated to the v2 file with the re-keyed ports (`sq_idx`/`rob_idx`) … (:187)
  - §0:19「`alloc_store`/`mark_store_addr_ready` and every state-table field are **written `vsq_id`**」；§7:191 同。
- 问题: §6 是三处账本外唯一残留旧拼写做规范用途的地方，测试作者按 :187 命名端口会再造一次 alias 漂移。
- 建议: 改为 `vsq_id`（alias 定义唯一来源保持 §0:19）。

### F-22. §1 未以 CallerIfcCL Outputs 收尾，违反 Variant B Appendix A 第 3 条
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:54-62 / §1.2→§1.3
- 证据:
  > §1.2 CallerIfcCL outputs … §1.3 Combinational reads（§1 以 1.3 收尾）
  - Appendix A:「**§1 must end** with an explicit `CallerIfcCL Outputs` subsection」。
- 问题: 结构契约的字面违反；同集其他 Variant B 文件若遵守，本文件将成为 sweep 检查的漏点。
- 建议: 将 §1.3 上移为 §1.2（或并入 §1.0 契约表注记），令 CallerIfcCL Outputs 成为 §1 末节。

### F-23. 指向不存在的 §9.2（本文件无 §9）
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:16 / §0 首句
- 证据:
  > this file's §0/§§ structure and **§9.2** follow that declaration. (:16)
- 问题: Variant B 无 §9，本文件止于 §8；悬空自引用会让读者去找不存在的小节（Block/ADR 的 §9.x 与本文件同号易混）。
- 建议: 改为 Block 声明的真实落点（如 Block §0 Variant statement 的具体条款号），或删去。

### F-24. §3.4 #5 的 "same unconditional clear_lfst step" 与紧随的 identity guard 措辞相抵
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:129, 152 / §3.4 #5、§4 free_store 行
- 证据:
  > apply the **same unconditional `clear_lfst` step as #2** (if `state_lfst[entry.ssid].vsq_id == entry.vsq_id` → invalid) (:129)
- 问题: "unconditional"（V2-F3 语境 = 无执行状态门控）与括注内的条件式在字面上互相打脸；§4 行又省略 guard。V2-F3/§3.4 #2 已解释 identity guard 合法，但 #5 需要的是同一句限定而不是裸 "unconditional"。
- 建议: #5/§4 统一改为 "same **identity-guarded** clear_lfst step as #2"。

### F-25. header 将 V2-F1..F4 的定位指向 Block §6.3，实际 Block 载体在 §4 map/§8
- 严重度: Minor
- 类别: 4
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:3 / 前导 Parent spec 行
- 证据:
  > **Parent spec:** … §6.3 (LR/SC walk — **V2-F1..F4**) (:3)
  - Block §6.3 实文为 LR/SC/AMO(DRAIN)，不含 V2-F 编号；V2-F3/F4 出现在 Block §4 子块表 :465 与 §8 :700。
- 问题: V2-F 是本文件验收语汇的锚点，首行就指错小节，自包含性从入口即断。
- 建议: 指针改为 Block §4 map row 15/§8，或将 §6.3 括注降为 "LR/SC walk context"。

### F-26. `state_storeList` 的 "FF CAM" 措辞与按 `vsq_id` 直接定位的事实不符
- 严重度: Minor
- 类别: 9
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:70, 116, 126 / §2、§3.3 #1、§3.4 #2
- 证据:
  > `state_storeList[VSQSize]` | FF CAM {valid, vsq_id, …} (:70)；「key space is per-uop VSQ ids」(:26)；§3.4 #2 用「indices 0 … VSQSize−1」并行比较 (:126)
- 问题: key == VSQ slot id 且数组按 VSQSize 开，逻辑上是 direct-index（vsq_id 字段即自 tag）；写 "CAM lookup" 让读者在 128 路内容寻址与 O(1) 索引间自行猜硬件形态，也让 §3.4 #2 的界论证与 §3.3 #1 的单拍查找看起来不同型。
- 建议: 改为「`state_storeList[VSQSize]`（FF array, **indexed by `vsq_id`**, entry carries `vsq_id` as identity tag）」；"CAM" 字样全删。

### F-27. §8 "Open Items" 零开放项，实为第三套 CLOSED 账本
- 严重度: Editorial
- 类别: 8
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:227-247 / §8
- 证据:
  > so it is CLOSED too and **NO flag in this file remains open**. (:247 及 :207)
- 问题: 八条"Open Items"全部是 CLOSED/strike 记录，其中 :240/:246 还替他人文件（reviews/ register、"register pass"）记账；结构上占 §8 语义位，内容上并入 §7 即可（重复问题见 F-09）。
- 建议: §8 空置或改名 "Closed Flags & Register Notes"，把非本文件的记账移交对应文件。

### F-28. Appendix B 要求的每个接口小节 "Latency rationale" callout 缺失
- 严重度: Editorial
- 类别: 8
- 位置: LSQv2_StoreSetCL_SubBlock_Spec.md:34-62 / §1.0–§1.3
- 证据:
  > 每接口小节：`> **Latency rationale:** ...` callout（Appendix B B.3）
- 问题: §1.0 以 "Why" 列、§4 以全表承担同一职责，内容不缺但格式不合模板字面契约；sweep 检查可能按缺项记本文件。
- 建议: 要么在 §1.1/§1.2 各加一行 callout（从 §1.0 Why 列抽取），要么在 Block 侧统一认可 "Why 列/契约表" 等价形式。
