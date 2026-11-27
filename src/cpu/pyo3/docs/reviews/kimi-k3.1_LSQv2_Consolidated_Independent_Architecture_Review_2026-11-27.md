# LSQv2* 规范集 — 合并独立架构审查报告

## Consolidated Independent Architecture Review

| 项 | 值 |
|---|---|
| **Report ID** | `LSQv2-CIAR-2026-11-27` |
| **Date** | 2026-11-27 (CST) |
| **Reviewer** | 单一 main agent（无 sub-agent） |
| **审查对象** | `src/cpu/pyo3/docs/block_spec_cl/LSQv2*.md` — **15 files / 5390 lines** |
| **交付路径** | `src/cpu/pyo3/docs/reviews/LSQv2_Consolidated_Independent_Architecture_Review_2026-11-27.md` |
| **判定维度** | consistent / clear / self-contained / logically coherent / functionally correct / hardware-implementation-friendly + performance & hardware-cost 改进建议 |

---

## 0. 独立性与方法声明 (Independence & Method)

1. **独立性**：本次审查**未读取 `docs/reviews/` 下任何既有 reviewer 报告的内容**。对该目录只执行了 `ls -1`（列出 245 个条目）以确认输出位置，未打开、未 grep、未引用其中任何一个文件。本报告不汇总、不对照、不复核他人结论。
2. **仅看规范本身**：判据来自 `LSQv2*` 规范文本及其**在文本内明确点名的**必要依赖；未引入外部实现代码、未引入其他 reviewer 的发现作为证据。
3. **Main-agent only**：全部阅读、检索、核验、判定与撰写均在 main agent 完成，未派发 sub-agent。
4. **WSL 执行**：所有检索/核验命令以 `wsl.exe -d Ubuntu-22.04 -- bash -lc "cd /home/cp/gem5 && ..."` 执行。文件写入走 Windows rootfs 映射路径（与 WSL `/home/cp/gem5` 同一文件系统），写入后用 WSL 复核。
5. **证据纪律**：所有 finding 均附 `文件:行号` 或 `§章节` 定位，且为**逐字核验 (verbatim)** 后纳入。对前期压缩摘要里记录的疑似发现，先回原文复核；凡不能逐字坐实的，或**推翻**、或**改写降级**，见 §0.3。

### 0.3 逐字核验后的校正记录（Corrections）

这一节记录被**推翻或改写**的疑似发现，以保证报告不携带未经证实的指控：

| # | 疑似发现（压缩摘要） | 逐字核验结论 | 处置 |
|---|---|---|---|
| C-1 | "NC store 被排除在 RAW fire 之外 ⇒ 年轻 plain-NC load 读旧值，构成 HIGH 功能正确性漏洞" | **不成立为已证实的 bug**。`StoreUnit:370` 的 carve-out 是 "**faulting/NC store**"：`Block:610` 明确其为 `¬isCacheable ∧ is_amo_half` 的 AMO store half，走 `write_addr(has_exception=True)` + **no-op drain**（不写内存）；`PSQ:242` 明确 "`has_exception` entries are **not** candidates of any of the three classes"；`PSQ:258` 明确 carve-out "applies **AT/after STA**, never **pre-STA**"，`PSQ:256` 明确 pre-STA 情形"**HOLDS** both frontiers"。对不写内存的 store 豁免 RAW 语义正确，且 M1 的 `sta_done` conjunct 已修复 pre-STA vacuity。 | 改写为 **F-09**：plain-NC 边界未集中声明的**实现风险 / 需裁决项**，非断言 bug；并在 §6 正面肯定 M1 修复。 |
| C-2 | "LoadUnit `state_early_fired` 同一行内先 key `(tid,lq_idx)` 后又 key 全局 `lrq_idx`，自相矛盾" | **不是同一行矛盾**。实际为 `LoadUnit:122` 的 `state_early_fired[lrq_idx]`（scalar 全局记录）、`:123/:124` 的 `state_split_dest/done[(tid,lq_idx)]`（split 记录）、`:227` 的 "dedupe record **re-bases** from per-cflow ... to per-uop for split loads ... keyed by `(tid, lq_idx)`, with a `popped` bit"。三者是不同记录。 | 改写为 **F-04**：split-load re-base 声明**未落到 §2 状态表、且 `:229`/`:231` 的 nack/compensation 仍统一引用单一 `lrq_idx` key** 的实现歧义，降为 MEDIUM。 |
| C-3 | "`C_SMF` 的 `drain ∨ visibility` 唤醒自相矛盾 / 未考虑" | **不成立**。这是 `LRQ:163`、`Block:711`、`Block:927`、`LRQ:313`（§14 G-8）、`LRQ:322`（ADR 0058）**反复裁定的设计决策**；且 `Block:884` 的 §13 R5 已明确 "**row-6b park is REPLACED — no in-place s2 re-query for the visibility case**"，loap-completion 的 visibility park 已被移除。 | 改写为 **P-01**：有效设计，但代价是 `PSQ:240` 自认的 "**The memory arm polls, it does not wait on the drain**" 轮询循环 → 性能观察，非一致性缺陷。 |

> 说明：C-1/C-2/C-3 的修正不改变报告的总体结论方向，但显著改变了**严重级别与措辞**。这是"只看规范本身、逐字核验"相对"复述记忆"的价值所在。

---

## 1. Executive Summary

| 维度 | 判定 (Verdict) | 最高严重级 | 一句话依据 |
|---|---|---|---|
| **Consistent** | **有条件一致** / Conditionally consistent | **HIGH** | `Block:670` 残留 "scatters ... into the MergeBuffer slot"，而 `LoadUnit:137` 已把它标为 SUPERSEDED（ADR §20 G-35）；另有 NC gate 术语混用、精确重复表格行。 |
| **Clear** | **不足，需改进** / Needs improvement | MEDIUM | §3.1 双层契约表述、高密度 STRUCK/tombstone 内联正文、`[g-*]` 无中央寄存器（`Block:802` 自认 "no central register built"）、split-load record key 未闭环。 |
| **Self-contained** | **不满足** / **Not self-contained** | **HIGH** | **正确性证明已外移到 L1D Sbuffer / PL2，而这两者被 `Block:22/120/121` 声明为 out-of-scope / future work / deferred，且不在 `Block:979` 的七项外部依赖、不在外部接口合同、不在 §7 cutover gate 覆盖范围内。** |
| **Logically coherent** | **大体连贯** / Substantially coherent | MEDIUM | authority order 显式、M1/`sta_done` 与 §13 R5 修复扎实；剩 F-09（plain-NC 边界）、F-10（link-list 反推语义类别）两处需裁决。 |
| **Functionally correct** | **有条件正确，无法由规范集自证** / Conditionally correct | MEDIUM-HIGH | 未证明存在已发生的 blocking bug；但 F-07 使"正确性"依赖集合外机制，F-09 需裁决，且 `Block:246` 自认 >128 tier "no tier above 128 is implemented or tested"。 |
| **HW implementation friendly** | **可行但代价高** / Feasible, expensive | MEDIUM | 六个 frontier 的"单周期组合 prefix fold over ≤ `VSQSize`"(`Block` §9)、`IQSize` 位 `fu_real_complete` mask、并行 full-table CAM、`free_width=4` drain 是主要面积/时序压力点。 |

**总体结论（Bottom line）**：LSQv2 规范集的**内部机制设计质量很高**——frontier/age-key 体系、`sta_done` 对 pre-STA vacuity 的系统性修复、§13 R5 的 "RAW nuke + squash/refetch" 替代 in-place visibility park、显式的 authority order、CL modeling conventions、以及近乎穷尽的 gap/tombstone 登记，都经过大量裁定打磨。主要缺陷**不在机制本身**，而在两处结构性缺口：

1. **自包含性缺口（F-07，HIGH）**：规范一边声明 "No Sbuffer in the LSQ / no O3↔PL2 wiring in v2 / Sbuffer = future work / O3↔PL2 = Deferred"，一边把 barrier/release drain 正确性、local visibility、NC single-outstanding-per-line、post-commit external fault 的处理**转移到这些"未来机制"上**。ADR 0045 的原话是 "the gate's proof moved to the Sbuffer"。这不是"少记了一条依赖"，而是**正确性前提与 scope 声明直接冲突**，且 §7 的 Gate-2 sweeps 全部是集合内拼写/引用检查，cutover gate 仅要求 "full parity suite green in both configs; block tests green"(`Block:805`)——在 testbench-served memory 下无法覆盖这些前提。
2. **可读性与单一真值来源（F-01/F-03/F-04/F-05/F-06）**：一处残留过时文本、一处双层契约、一处状态 key 未闭环、NC/IO/device gate 术语跨文件混用、tombstone 内联正文，共同抬高了实现者误读风险。

---

## 2. Scope, Structure & Coverage

### 2.1 审查对象（15 files / 5390 lines）

| 缩写 | 文件 | 行数 | 角色 |
|---|---|---:|---|
| `Block` | `LSQv2_Block_Spec.md` | 1006 | 主规范：§0 Concepts/Invariants、§1 Scope、§2 Parameters、§3 External Interface、§6 Flows、§7 Validation/Cutover、§8 v1 Delta、§9 CL conventions |
| `LQSupport` | `LSQv2_LQSupport_SubBlock_Spec.md` | 196 | FreeList / RAR(16b)·RAW(24b) hash CAM / mask CAM / squash-mark |
| `Parent` | `LSQv2_LSQParentCL_SubBlock_Spec.md` | 390 | wiring、status publication、NSQ、violation arbiter |
| `RAR` | `LSQv2_LoadQueueRAR_SubBlock_Spec.md` | 219 | RAR allocation / release / violation query / NC 豁免 |
| `RAW` | `LSQv2_LoadQueueRAW_SubBlock_Spec.md` | 251 | RAW registration / release / P0–P3 nuke / MDP training |
| `LRQ` | `LSQv2_LoadQueueReplay_SubBlock_Spec.md` | 336 | per-cflow LRQ、cause/wake table、selection、breaker |
| `LoadUnit` | `LSQv2_LoadUnit_SubBlock_Spec.md` | 354 | s0–s3 流水线、IO/device 分流、NC、split load、early-fire compensation |
| `MergeBuffer` | `LSQv2_MergeBuffer_SubBlock_Spec.md` | 320 | vector return、`vrf_partial_write`、per-uop completion |
| `PSQ` | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | 519 | credit、STA/STD、forwarding、retire facts、drain、frontiers、ADR 0045 |
| `StoreSet` | `LSQv2_StoreSetCL_SubBlock_Spec.md` | 277 | SSIT/LFST、strict mode、`clear_lfst`、violation training |
| `StoreUnit` | `LSQv2_StoreUnit_SubBlock_Spec.md` | 375 | STA/STD、Vector-STA cflow、SC/AMO、ordering、kill |
| `Testbench` | `LSQv2_TestbenchInjection_Spec.md` | 239 | injector/responder、memoryType 可观测性、frontier samplers |
| `VectorLSQ` | `LSQv2_VectorLSQ_SubBlock_Spec.md` | 284 | uop→flows→cflows、`flowNum`、addressing modes |
| `VLQ` | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` | 228 | load program-order ledger、completion-driven dequeue |
| `VSQ` | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | 396 | store order ledger、retire walk、barrier placeholders |

### 2.2 章节骨架

* `Block`：`§0` Concepts & Invariants（I1–I20）→ `§1` Scope/out-of-scope → `§2` Parameters（tier table / ports / one-width-home）→ `§3` External Interface Contract（§3.1 frozen ports、§3.6 internal publication table）→ `§6` End-to-end flows（§6.2/§6.4/§6.4a/§6.5/§6.6）→ `§7` Validation & Cutover Gate → `§8` v1 Delta → `§9` CL Modeling Conventions + 外部依赖/假设登记表。
* 子块统一 `§0` inherited decisions → `§1` interfaces → `§2` state → `§3` functionalities → `§4` timing → `§5` simplifications → `§6` TDD → `§7` v1 delta → `§8` open items。

### 2.3 覆盖深度（诚实标注）

| 覆盖级别 | 文件 / 章节 |
|---|---|
| **逐字精读 + 行号核验** | `Block` §2.2/§2.3、§3.1、§6.2/§6.4/§6.4a、§7 sweeps、§8 M1、§9 依赖表；`LoadUnit` §1.1/§2/§3.1a/§3.3/§3.8；`LRQ` §3.2 wake table/§3.3/§7 delta；`PSQ` §3.3/§3.5/§3.8/§8；`RAW` §3.1–§3.3/§8；`RAR` §3.1–§3.5；`LQSupport` §1.1/§2/§3；`Parent` §3.1/§3.4；`StoreUnit` §3.1a/§3.2/§8；`MergeBuffer` §1/§2 |
| **大纲 + 关键词/重复行/悬空链接脚本审计** | `VectorLSQ`、`VLQ`、`VSQ`、`StoreSet`、`Testbench`、`Parent` §3.5–§3.7、`MergeBuffer` §3 |
| **审计脚本** | 章节大纲提取、非平凡重复行、relative `*.md` dead-link、`§8` unresolved wording、跨文件关键词（frontier / gate / Sbuffer / PL2 / C_SMF / vacuous / poll） |

> 限制：未逐字精读 `VSQ`/`VLQ`/`VectorLSQ`/`StoreSet` 的每一个 timing/test 行；对这些文件的判定主要基于接口契约与跨文件引用一致性。这不影响本报告的核心结论（核心结论的证据全部来自逐字精读段落）。

---

## 3. Findings 总表

| ID | Sev | 类别 | 一句话 | 主证据 |
|---|---|---|---|---|
| **F-07** | **HIGH** | Self-contained | 正确性证明外移到被声明为 future work 的 Sbuffer/PL2，未进依赖清单/接口合同/cutover gate | `Block:22,120,121,979` ↔ `PSQ:281,288`; `Block:526,530` |
| **F-01** | **HIGH** | Consistency | `Block:670` 残留 MergeBuffer-slot scatter 过时文本 | `Block:670` ↔ `LoadUnit:137,95`; `MergeBuffer §1.1` |
| **F-08** | **HIGH** | Self-contained | §9 自认 six frontier samplers / L1_HIT_LAT·L2_HIT_LAT 未取值；cutover gate 无法覆盖外部前提 | `Block:980-981,805,795-802` |
| **F-09** | **MED-HIGH** | Functional risk | plain-NC store 的 `has_exception` 边界无集中判定表；实现易把 carve-out 过度泛化 | `StoreUnit:370`; `Block:610`; `PSQ:242,256,258`; `Block §5.1` |
| **F-03** | MED | Clarity | §3.1 "unchanged callers" 与 "v2 payload is a replacement" 双层契约易误导 | `Block:347,355` ↔ `LoadUnit:67` |
| **F-04** | MED | Clarity | split-load dedupe re-base 声明未落状态表 / nack / compensation | `LoadUnit:227` ↔ `:122-124,229,231` |
| **F-05** | MED | Consistency | NC/IO/device gate 术语跨文件混用（ROB-head / commit gate / head-gated） | `Block:97,123,662,742`; `LRQ:177,179,293`; `LoadUnit:168`; `Parent:213` |
| **F-10** | MED | Logical coherence | `retire_ready` 用 "has a cflow link list" 反推 "carries store bytes" | `PSQ:329` ↔ `PSQ:256,262`; `Block:504,508` |
| **F-02** | MED | Consistency | 精确重复表格行 | `Block:220/221`; `MergeBuffer:69/70` = `:71/72` |
| **F-06** | MED | Clarity | STRUCK/tombstone/`[g-*]` 内联 normative 正文；`[g-22]` triple-booked 且无中央寄存器 | `Block:802,810-935`; `StoreUnit §8`; `LRQ §7/§8` |
| **F-11** | LOW-MED | Functional | post-commit external fault 的 trap 交付路径未闭合 | `Block:526,530` |
| **F-12** | MED | HW cost | 六 frontier 单周期组合 prefix fold（≤ `VSQSize`） | `Block §9 prefix walk`; `Parent:224-227`; `PSQ §3.8` |
| **F-13** | MED | HW cost | `fu_real_complete` mask width = `IQSize` | `Block §2.3`; `LoadUnit §3.8` |
| **F-14** | MED | HW cost | 并行 full-table CAM / prefix walk 密集 | `LQSupport §1.2`; `RAR/RAW`; `PSQ §3.3`; `StoreSet` |
| **F-15** | LOW-MED | HW cost | `free(mask)` 全宽接受 + `free_width=4` drain；squash burst 复用延迟 | `LQSupport:37,48,92,153`; `Block §2.3` |
| **F-16** | MED | Perf/HW | `FlowIssueRate=1`、`DcacheWritePorts=1`、`VLoadPorts=1` → 最大 vector uop 占用多周期 | `Block §2.3`; `PSQ:210`; `StoreUnit §3.1a` |
| **F-17** | LOW | HW cost | `VLQSize/NumEnabledThreads` 非 2 的幂 → modulo 索引 | `Block §9 width home`; `VLQ §1` |
| **F-18** | LOW | HW cost | PhysRegFile byte-masked write port 是 neighbour obligation（且行重复） | `Block:220/221`; `MergeBuffer §1.1` |

---

## 4. 详细发现

### A. Consistency & Clarity

#### F-01 [HIGH] `Block §6.4 step 2` 残留过时 return-beat scatter 文本

**证据（逐字）**

* `Block:670`（§6.4 step 2）：
  > "the return beat **scatters its bytes into the MergeBuffer slot via the reverse bank_map**."
* `LoadUnit:137`（§3.1a #4）：
  > "**Route the return beat to the MergeBuffer — LoadUnit→MB→VRF (ADR §20 G-35 — the former "return-beat scatter into the MergeBuffer slot" is SUPERSEDED; C-F03)**: a completing cflow's beat is routed to the MergeBuffer, which applies it as the **partial write of its own elements into the renamed destination** (`dest_vec_reg`)..."
* `LoadUnit:95`（§1.1 "vector return-beat scatter"）：
  > "**since ADR §20 G-35 the beat is a direct partial write into the renamed destination** via the reverse bank map / `mb_link`"
* `LoadUnit:290`（`test_coalesce.py`）：
  > "**direct partial write via the reverse bank map / `mb_link` into the renamed destination's element bytes (ADR §20 G-35 — not a gather into the MB slot...)**"

**分析**：ADR §20 G-35 之后，MergeBuffer **不再把 data gather 进 slot**，而是直接对 renamed destination 做 byte-key partial write；`create_vec_load` 是 per-uop、signal-only 的完成信号。`Block:670` 是唯一仍描述"scatter into slot"的 live 正文，且与同集三处明确标注 SUPERSEDED 的文本直接冲突。主规范的 §6 是端到端 flow 的实现者入口，误导代价最高。

**建议**：把 `Block:670` 改写为 `LoadUnit:137/:95` 的措辞（"the beat is routed to the MergeBuffer, which applies it as a direct partial write into the renamed destination via the reverse bank map / `mb_link`"），并把它加入 §7 Gate-2 sweep (a)/(d) 之外的**语义过时扫描**（现有 sweeps 是拼写/引用检查，抓不到"surviving name 下的 superseded semantics"——`Block:797` 自己已指出这个弱点）。

#### F-02 [MED] 精确重复表格行

* `Block:220` 与 `Block:221` 完全相同：`| PhysRegFile write port (neighbour obligation) | — | — | — | **A REQUIREMENT recorded against an external block, ...`
* `MergeBuffer:69`/`:70` 与 `:71`/`:72` 完全相同：`truncation squash request` 与 `drop naming` 两行各重复一次。

这是编辑残留，无语义影响，但会出现在 §7 sweep 的 duplicate-line 审计里；建议删除重复行。

#### F-03 [MED] §3.1 的 "Frozen v1 / v2 replacement" 双层契约表述

**证据**

* `Block:347`：`**Frozen v1 surfaces stay callable by unchanged callers — for the scalar path, per the §3.2 scoping below (the v2 scalar payloads are the reshaped ones).**`
* `Block:355`（§3.1 内嵌 quote）：`**but the scalar execute rows are not themselves the v2 contract** — the v2 scalar payloads are the reshaped ones declared by their consumers, and this table's rows for `execute_load`/`execute_store_addr` are the **v1 frozen baseline**, marked as such`；以及 `**The v2 scalar payload is a replacement** ... v2 **drops** `squashed` and **`predicated`** and adds the dispatch-latch ...`
* `LoadUnit:67`（真正的 v2 payload home）：`(tid, rob_idx, sre_id, pc, lq_idx, sq_snap, vaddr_operands, size, is_signed, dest_phys_reg, is_lr, is_amo_half, strictly_ordered, aq_class, ss_dep{valid, sq_idx, strict}, cluster_id, iq_local_id)`

**分析（公平表述）**：规范**自己已经做了双层区分**——§3.1 表是 v1 frozen baseline，v2 真契约在消费者端口表。所以这**不是逻辑矛盾**。问题在于：(i) 顶层一句 "stay callable by unchanged callers" 会让只读表头的实现者以为 caller 无需改动；(ii) "unchanged callers" 与 "drops `squashed`/`predicated` + replacement" 在字面上不能同时成立（drop 字段必然要求 caller 改）；(iii) v2 payload 的真值来源分散在 `LoadUnit:67`/`StoreUnit` 等消费者文件，§3.1 没有给出一张醒目的 "v1 baseline → v2 authoritative home" 指针表。这是 **clarity / single-source-of-truth** 缺陷。

**建议**：把 `Block:347` 改为 "The v1 argument list is retained as a **historical baseline**; the **normative v2 scalar payload is the reshaped replacement declared at `LoadUnit §1.1` / `StoreUnit §1.1` — v1 callers must be updated**"，并在 §3.1 表下加一行显式 cross-reference 表。同时让 §7 sweep (c)/(g) 覆盖"payload home 唯一性"。

#### F-04 [MED] split-load early-fired dedupe key 未闭环

**证据**

* `LoadUnit:122`：`state_early_fired[lrq_idx]` (persistent scalar early-fired record)
* `LoadUnit:123`/`:124`：`state_split_dest[(tid, lq_idx)]`、`state_split_done[(tid, lq_idx)]`
* `LoadUnit:227`："The dedupe record **re-bases from per-cflow (`state_early_fired[lrq_idx]`) to per-uop for split loads** (§2 — **keyed by the pair's shared `(tid, lq_idx)`, with a `popped` bit** for the first pop...)"
* `LoadUnit:229`（`fu_nack`）："iff this block's early-fired record is set (**scalar `state_early_fired[lrq_idx]`, §2**) or `uop_early_fired` is set (vector)"
* `LoadUnit:231`（Q36 compensation）："**deduped by this block's persistent record (`state_early_fired[lrq_idx]`, §2** ...)"

**分析**：§3.8 声明 split load 的 dedupe 记录 re-base 到 `(tid, lq_idx)` 且带 `popped` bit，但 §2 状态表**没有**对应的 "split dedupe record / popped" 条目（只有 `state_split_dest`/`state_split_done`），且 `:229`/`:231` 的 nack 与 compensation 规则对所有 scalar 情形**统一引用 `state_early_fired[lrq_idx]`**，没有 split 分支。结果：实现者无法确定 split load 的 "first pop suppressed（recorded, not fired）" 这一状态存到哪里、以及 `fu_nack`/`fu_real_complete` 在 split 情形下按哪个 key 去 dedupe。一条 split load 有两个 half、两个 `lrq_idx`，用 per-cflow key 会各记一次，与 "one `fu_early_complete` per uop, fired at the SECOND pop" 的意图冲突。

**建议**：在 §2 增加显式行 `state_split_early[(tid,lq_idx)] = {popped, fired}`；在 `:229`/`:231` 明确 split 情形的 key 优先级（split record 优先于 `state_early_fired[lrq_idx]`）；补一条 `test_split_early_fire.py` 断言 "两个 half 的两个 `lrq_idx` 只产生一次 early + 一次 real"。

#### F-05 [MED] NC / IO / device gate 术语跨文件混用

**证据（散布）**

| 位置 | 术语 |
|---|---|
| `Block:97`（§0 I11） | "IO/device-load **ROB-head ordering** is IN (ADR §20 G-44 — §0 I11's amended head-hold)" |
| `Block:123`（§1 out-of-scope） | "~~MMIO ROB-head ordering~~ **IO/device-load ROB-head ordering is IN**" |
| `Block:662` | "**The SC fire is head-gated.**" |
| `Block:742`（§7） | `test_nc_head_only.py` — "§20 G-44 / the IO/device load issues **at the ROB head, one shot**" |
| `Block:23`/`:97` | "plain-NC ... **no MMIO ROB-head ordering**"（struck 语义仍在） |
| `LRQ:177` | selection predicate 含 `¬head_gated` |
| `LRQ:179` | "2026-10-19 amendment (C-C17): ... **head-gated selection** ..." |
| `LRQ:293` | `test_lrq_full_breaker.py` — IO/device + `head_gated` breaker |
| `LoadUnit:168` | "since the **commit gate (RULED 2026-11-26)**, reached only by ..." |
| `Parent:213` | "**Commit-gate interaction.** ROB commit is gated past the commit pointer `psq_cmt_ptr`..." |
| `LRQ:283` | `test_visibility_gate.py` — "**RE-SCOPED (ADR 0043 §13 R5 — the gate is STRUCK; this file now pins the REPLACEMENT)**" |

**分析**：至少三套语义并存——(a) G-44 的 IO/device **ROB-head** hold；(b) 2026-11-26 RULED 的 **commit gate**；(c) LRQ selection 的 `head_gated` 位。规范没有给出一张 **`memoryType × side_effect × cause × gate` 的判定矩阵**，说明 plain-NC / NC-LR / device / MMIO / AMO 各自受哪个 gate 约束。更糟的是若干 test 文件名仍携带已 STRUCK/RE-SCOPED 的语义（`test_visibility_gate.py` 现在是 "pins the REPLACEMENT"，`test_nc_head_only.py` 仍叫 head-only），实现者靠文件名推断行为会出错。

**建议**：在 `Block §3.6` 或 §0 I11 增加一张单一 gate 矩阵；把 §7 里语义已变的 test 重命名或加 `__superseded__` 前缀；在 §7 sweep (f) 增加 "test name ↔ normative gate 一致性" 断言。

#### F-06 [MED] tombstone / `[g-*]` 内联 normative 正文

`Block §8`（`:810`–`:935`，九张表）、`StoreUnit §8`、`LRQ §7/§8` 把大量 `STRUCK` / `SUPERSEDED` / `RULED` / dated amendment 与被删除线文本**内联在规范正文**。`Block:802`（§7 sweep (f)）自认 "**no central register built; collisions are qualified at their sites**" 且 "`[g-22]` is **triple-booked by topic**"。规范自己也指出（`Block:797`）"A spelling grep proves only that a string was renamed; the defects these sweeps exist for are **superseded semantics under a surviving name**"——而 F-01 正是这个弱点的实例。

**建议**：把 tombstone/裁决历史迁入 `ADR appendix / CHANGELOG`，normative 正文只保留 live 语义 + 一条 "history: ADR x" 指针；建立 `Block:802` 提到的中央 gap register（哪怕是纯文本表）。

---

### B. Self-containedness（本审查最重要的结论）

#### F-07 [HIGH] 正确性前提外移到被声明为 out-of-scope / future work 的机制

**证据 A — scope 声明（说"不实现"）**

* `Block:22`：`> - **No Sbuffer in the LSQ (R3/V4); no O3↔PL2 wiring in v2 (R4/V4).** The drain interface goes direct to `dcache_store_pa_req` (testbench-served today, PL2 later) and carries `memoryType`.`
* `Block:120`（§1 out-of-scope 表）：`| Sbuffer (write buffering, line merging, forceWrite) | PL2 (`pymtl3/pl2_cache.py`), **future work**. Future consequence (document, not build): once PL2 buffers writes, "all stores left the LSQ" stops being sufficient for a fence ... |`
* `Block:121`：`| O3↔PL2 wiring | **Deferred (R4/V4). The three memory interfaces stay testbench-served.** |`
* `Block:979`（§9 外部依赖登记表）：`The LSQv2 set depends on **seven external items**, all parked/owed in their owners' files; this row is the list only and claims no mechanism for any of them: (1) the DTLBProbeCL E2 addendum ... (2) the IQ W33 mirror ... (3) Dispatch deferred insertion; (4) the Commit/ROB ...` — **Sbuffer / PL2 不在七项之列**。

**证据 B — 正确性证明（说"依赖它"）**

* `PSQ:281`（§3.5）：`**[ADR 0045 amendment — the gate's proof moved to the Sbuffer.]** Under absorb-completion a beat's response arrives at **Sbuffer absorb**, so `resp_frontier`-past-older no longer proves "older stores reached PL2". The gate's *intent* is preserved by the **L1D-side mechanisms** instead: (i) a barrier/release store's `barrier` flag rides the beat ... and marks its **Sbuffer entry ORDERED**, which drains only when it is the oldest live entry ...`
* `PSQ:288`：`**Local visibility at accept (W4-F11(b), RULED 2026-11-07; mechanism citations amended by ADR 0045).** ... **Local** visibility is at accept: a store's accepted write is observable by the local hart's younger loads from the accept cycle, through the D-Cache — on a store hit the **L1D Sbuffer absorbs the write at accept and the freshest-view overlay returns it** ...`
* `PSQ §3.5`（NC / PL2 I5）：NC 与 cacheable 同路径，正确性依赖 "**at most one outstanding transaction per line address**"。
* `Block:526`/`:530`（§3.2 post-commit external fault）：`type — one of: **store_writeback (a PL2 writeback's error response), store_merge_fill (a PL2 fetch-merge fill's error response)** ...`；`Emission sites: PSQ §3.5 (`nc_store_comp`), LoadUn...`
* `PSQ:281` 的 `resp_frontier` gate：CBO / barrier beat "does not issue until the `resp_frontier` has advanced past every older VSQ entry ... so the CBO acts on the array copy current at **PL2** after every older accepted beat's response has been consumed"。

**分析**：这不是"漏列一条次要依赖"，而是**结构性冲突**：

1. `Block:22/120/121` 明确把 L1D Sbuffer 与 O3↔PL2 归为 **本集合不实现 / future work / deferred / testbench-served**；
2. 但 `PSQ:281` 明确说 barrier/release 的 drain-gate **证明已经搬到 Sbuffer**（原 `resp_frontier` 论证失效），`PSQ:288` 说 **local visibility 由 Sbuffer absorb + freshest-view overlay 提供**，NC 正确性依赖 PL2 的 single-outstanding-per-line，`Block:526/530` 的 post-commit fault 类型本身就是 PL2 writeback / fetch-merge fill 的响应；
3. 这些机制**没有**出现在 `Block:979` 的七项外部依赖、**没有**进入 §3 External Interface Contract、**没有**进入 §1 的 owner/re-entry trigger 表（Sbuffer 那行写的是 "future work" 而非 "owed, blocking"）、**没有**被 §7 的任何 Gate-2 sweep 断言覆盖。

后果：一个按 §1/§2/§3 实现 LSQv2、并让 `full parity suite green in both configs; block tests green`(`Block:805`) 通过的实现，在 **testbench-served memory** 下是"绿的"，但一旦接入真实 L1D/PL2，barrier/release 顺序、local visibility、NC 顺序的正确性由**集合外未被契约化、未被验收**的机制承担。规范集因此**不能自证功能正确**。

**建议（按优先级）**

1. 在 `Block §9` 外部依赖表**新增第八/第九项**，把 "L1D Sbuffer absorb-completion + freshest-view overlay（local visibility 的唯一载体）" 与 "PL2 ORDERED drain / single-outstanding-per-line / writeback-fault 响应语义" 列为 **blocking owed items**，并注明 owner 文件与 re-entry trigger。
2. 在 `Block §3` 增加对应的 **External Interface Contract 行**（哪怕只是 "requires the following neighbour behaviour; LSQv2 assumes, does not implement"），把 ADR 0045 的前提显式契约化。
3. 在 `Block §1` 的 out-of-scope 表把 Sbuffer 行从 "future work" 改为 "**future work as an implementation; ALREADY a correctness assumption of PSQ §3.5/§3.8 — see §9 item 8**"，消除字面冲突。
4. 在 §7 增加一条 **Gate-2 sweep (h)**："每个 ADR 0045/PL2/Sbuffer 前提都有一个可运行的 assertion 或一个显式 stub 契约；pass = 零 unbacked correctness assumptions"，并在 cutover gate 里要求这些 assertion 在两种配置下 green。
5. 若项目有意让 v2 在 testbench-served memory 下先落地，则应在 §7 明确写一条 **temporary waiver**："these assumptions are discharged by the TB responder model, which MUST implement absorb-at-accept + ORDERED + single-outstanding-per-line"，并把 TB 模型纳入 parity suite。

#### F-08 [HIGH] §9 自认的未取值项 + cutover gate 覆盖不足

* `Block:980-981`（§9 Assumptions register）：`Honestly-declared open assumptions, each owed a derivation in its owner file; this row is the list only and claims no value for any of them (item (3) is DISCHARGED in place by U-010, 2026-11-25 — **two open assumptions remain**): (1) **the six frontier samplers (TestbenchInjection §3), owed, not taken**; (2) **L1_HIT_LAT / L2_HIT_LAT as unvalued parameters** (LoadUnit §3.8)`
* `Block:795-802`：Gate-2 sweeps (a)–(g) 全部是**集合内**属性（per-uop record identity、credit single-owner、width home、frontier spelling、published-consumer completeness、gap register、dead links）。
* `Block:805`：`**Cutover gate (Batch 8):** full parity suite green in both configs; block tests green; then hard swap — v1 deleted, **no fallback** (R5).`
* `Block:246`：`... no tier above 128 is implemented or tested by this project's current suites (§7's parity suite runs ...)`；tier values 是 **derived from formulas, not measured**。

**分析**：规范**诚实地**登记了六个 frontier sampler 未取值、L1/L2 hit latency 未取值——这本身是优点（§0 I8 red-before-green、透明声明）。但问题是：这些未取值项恰恰是 §7 cutover gate 里 "parity suite green" 与 `LoadUnit §3.8` 的 blind early-fire 时序（`T_issue + L1_HIT_LAT − ISS_LAT`）所依赖的；且 Gate-2 sweeps 没有任何一条断言"外部 sampler / latency / Sbuffer 前提已就位"。一个 hard cutover、no fallback 的门禁，却允许两个 open assumptions 与 F-07 的外部前提悬空，是自包含性与验收完整性的缺口。

**建议**：把 §9 的两个 open assumption 提升为 **cutover-blocking**，要求：(a) `TestbenchInjection §3` 给出六个 sampler 的可执行定义；(b) `L1_HIT_LAT`/`L2_HIT_LAT` 至少在 parity + minimal 两配置下给出具体取值（或显式声明 "TB models a fixed hit latency = N"）；(c) 在 cutover gate 文本里点名这两项 + F-07 的 Sbuffer/PL2 前提为前置条件。

---

### C. Logical coherence / Functional correctness

#### F-09 [MED-HIGH] plain-NC store 的 `has_exception` 边界未集中声明（需裁决，非已证实 bug）

**证据**

* `StoreUnit:370`（§8 tombstone g-19c）：`The **faulting/NC store's RAW disposition**: **no call at any of the three sites; the check is vacuously complete** — ADR §14 G-1(ii) ... Recorded here because the *old* sentence was this file's own (SU:132)`
* `RAW:224`（§8）：`§15 R2 as AMENDED by ADR §20 G-12/§20 G-21 (**the zero-participation STORE half**) — NO obligation in this spec ... a `vl = 0` / `vstart ≥ vl` store forms **no cflow** and never calls `write_addr` ...`（注意：这是 **zero-participation**，与 NC 是**两个不同** carve-out）
* `Block:610`：`**NC/MMIO AMOs fault, never drain-gated** (I11): the predicate is `¬isCacheable(memory_type) ∧ is_amo_half`; ... the AMO store half takes **`write_addr(has_exception=True)` + no-op drain**`
* `PSQ:242`：`**`has_exception` entries are not candidates of any of the three classes** (their address/content is moot — a faulting store neither supplies nor blocks)`
* `PSQ:256`/`:258`：`**PRE-STA** ... both facts are **false**, so it HOLDS both frontiers ... **the `has_exception`/NC carve-out does not reach here**`；`**EXCEPTING AT STA** ... the carve-out applies **AT/after STA**, never pre-STA`
* `PSQ:230`（§3.3）：`**Type-blocked** — entries that match the supplier predicate in every term except the type gate ... `¬(isCacheable(entry.memory_type) ∧ isCacheable(Q.memory_type))``
* `PSQ:240`：`a **memory query** (`¬side_effect(Q.memory_type)` — **cacheable or plain-NC**) → incomplete → C_SMF ... a **device query** → miss`

**分析（严格、不夸大）**：

* 对 **faulting store / NC-MMIO atomic store half**（`has_exception=True`、no-op drain、不写内存），豁免 RAW 与三类 forwarding candidate 是**语义正确**的；`PSQ:256/258` 又明确把 carve-out 限定在 at/after STA，配合 M1 的 `sta_done` conjunct（见 §6）**已经堵住了 pre-STA vacuity**。因此**本报告不主张存在一个已发生的 NC-RAW 漏检 bug**。
* 真正的风险在**边界的可发现性**：`isCacheable` 是 `Block §5.1` 的五值分类，而"哪些 `memory_type` 组合会 set `has_exception`"这一判定**分散在** `Block:610`（AMO）、`StoreUnit §3.2 #4`（carve-out）、`PSQ:242`（forwarding exclusion）、`PSQ:230`（type-blocked 类）、`PSQ:240`（side_effect fold）。`PSQ:240` 明确把 **plain-NC** 归为 "memory query, `¬side_effect`"，即**写内存、不带 has_exception** 的 NC store 是存在的；这类 store 按规范应参与 RAW fire 与 forwarding（type-blocked 类专门处理类型不匹配）。但没有任何一处集中声明 "plain-NC store ⇒ `has_exception=0` ⇒ 必须走完整 RAW/forwarding 路径"，实现者若把 `StoreUnit:370` 的 "NC store's RAW disposition: no call" 按字面泛化到**所有** NC store，就会让 plain-NC store 整体脱离 RAW 与 forwarding，而 plain-NC load 又不受 G-44 的 IO/device ROB-head hold（`Block:97/123` 只针对 side-effecting device）→ 顺序性只能靠别的机制兜底，规范未指明是哪一条。

**建议（裁决项 R-1）**

1. 在 `Block §5.1` 增加一张 **`memoryType × {has_exception, RAW participation, forwarding class, gate}` 判定矩阵**，明确区分：cacheable / plain-NC / NC-LR·SC / device·MMIO / AMO，以及 faulting / zero-participation 两个正交 carve-out。
2. 把 `StoreUnit:370` 的措辞从 "faulting/**NC** store" 收紧为 "faulting store **or the NC/MMIO-atomic store half carrying `has_exception=True`**"，避免 "NC" 被读成整个 memoryType 类。
3. 增加定向测试：`older plain-NC store (has_exception=0, STA done)` + `younger same-line plain-NC load` → 断言 (a) store 参与 RAW registration / fire，(b) forward 命中或 `C_SMF` 类型分支按矩阵取值，(c) 若发生 late-STA，RAW nuke 能触发 squash/refetch。
4. 若架构有意让 plain-NC 完全不走 RAW，则必须显式写出替代的顺序保证（例如 commit-gate / drain gate），并说明为何 `PSQ:230/240` 的 type-blocked 分支对它不可达。

#### F-10 [MED] `retire_ready` 用结构副产物反推语义类别

* `PSQ:329`：`retire_ready` = `the oldest VSQ entry that **carries store bytes (has a cflow link list — a zero-cflow placeholder is NOT a candidate)**`
* `PSQ:256`：`PRE-STA (the store is live, **has no cflows yet**, `sta_done = 0`)` —— **同样 link list 为空**
* `PSQ:262`：`**The two cases M1 distinguishes must not be conflated:** a pre-STA entry is live and HOLDS; a drained entry is live-and-finished and LEAVES. **Only the `sta_done` conjunct separates the first from the third.**`
* `Block:504`/`:508`：`retire_ready`'s settled escape、`the barrier hold is one predicate on two frontiers ... so a zero-store-byte placeholder is not vacuously passed`

**分析**：规范用 "has a cflow link list" 作为 "carries store bytes" 的判据，但 **pre-STA store、zero-cflow placeholder、drained entry 三者 link list 都可能为空**，语义类别实际靠 `sta_done` / SETTLED `psLsElem` / `allocation_settled` / `barrier_processed` 的组合区分。这让 frontier fold 的正确性依赖多个隐性状态的一致性，且把"语义类别判定"压进组合逻辑，增加 F-12 的面积/时序负担。

**建议**：引入显式的 `is_placeholder` / `allocation_settled` / `psLsElem_valid` 1-bit 状态；让 `retire_ready`/`visibility`/`drain` 的 candidate predicate 直接读这些位，而不是从 "link list empty" 反推。既降正确性风险，也降组合逻辑（见 H-05）。

#### F-11 [LOW-MED] post-commit external fault 的 trap 交付路径

`Block:530` 声明 "**this output is the only disposition of a post-commit external fault in the set: no mechanism in the set faults an already-committed instruction retroactively**"，并列出 emission sites（`PSQ §3.5 nc_store_comp`、`LoadUnit ...`）。但未说明这个外部 fault 如何交付给 trap 逻辑、恢复 PC / 目的地写回 / 副作用计数如何处理。属"集合边界已声明、边界外路径未闭环"，与 F-07 同源。建议至少在 §3 外部接口合同里点名 consumer 与所需 payload。

---

### D. Hardware implementation friendliness / cost

#### F-12 [MED] 六个 frontier 的单周期组合 prefix fold

`Block §9` prefix walk row：`A prefix walk advances monotonically from a saved pointer over an ordered id space ... its per-cycle advance bound is stated at §0's VSQ-id frontiers row (**at most `VSQSize` entries per cycle — a single-cycle combinational prefix fold**; PSQ §3.8's bound)`。`Parent:224-227` 发布 `st_addr_ready` / `drain` / `retire_ready` 等六个 VSQ-id prefix pointer，`Block:103`（I17）列出六者，`PSQ §3.8` 是 fold 的 home。

**成本判断**：若按字面实现为"单周期、最多 `VSQSize` 项的组合归约"，在 512 tier（`VSQSize = 8·MaxFlowNum`）下是 **6 × 512 项**的并行比较/前缀归约，且每个 frontier 的 predicate 不同（`addrVisible` / `drained` / RAW-complete / `dataValid` / `resp_pending`）。这是明显的时序关键路径。规范同一行又说 "**advances monotonically from a saved pointer ... resumes at the pointer**"——增量式与单周期全表 fold 两种描述并存，需要澄清究竟哪个是硬件意图（这也是 F-06 式的表述张力）。

#### F-13 [MED] `fu_real_complete` 的 `IQSize` 位 mask

`Block §2.3`：`fu_real_complete completion-mask width | **`IQSize`, by construction** | A FORM, not a parameter (U-043, RULED 2026-11-23 — supersedes ADR §20 G-52(c)'s pair transport): §3.1's one `fu_real_complete` call/cycle carries a bitmask of global IQ entry IDs, **one bit per IQ entry** (bit = `cluster_base + iq_local_id`, ADR 0033)`。`LoadUnit §3.8` 的 Q36 compensation 每周期最多一次该调用。一条 `IQSize` 宽的组合总线 + 跨块广播，面积与布线成本随 IQ 规模线性增长。规范里 `generation_alloc` 已携带 `{cluster_id, iq_local_id}`（`LRQ §7`、`ADR §20 G-34`），有更紧凑的替代形态。

#### F-14 [MED] 并行 full-table CAM / prefix walk 密集

* `LQSupport §1.2`：RAR hash `gen_partial_paddr_rar(paddr) -> 16 bits`、RAW key `gen_partial_paddr_raw(paddr) -> 24 bits`，配 `violation_match` / `release_match` / `overlap_match` 的 one-hot mask 输出；`RARSIZE=96` / `RAWSIZE=56`（`Block §2.2`，throughput knobs）。
* `PSQ §3.3`：forward CAM 一次 pass 构建 suppliers / blockers / type-blocked 三类 + youngest-by-VSQ-id select。
* `StoreSet`：shared SSIT `(pc,tid)` hash + shared LFST（owner `tid`）+ partitioned `storeList`；`squash` 一周期 one-pass bound `VSQSize / NumEnabledThreads + 2·LFSTEntries`。
* `VSQ`/`VLQ`：rob-keyed head walk / completion-driven dequeue walk。

这些结构在**同一周期**各自做全表比较，叠加 F-12 的六个 fold，是面积与功耗的主要来源。

#### F-15 [LOW-MED] FreeList 的 full-width accept + 窄 drain

`LQSupport:37`：`free (one_hot_mask: size bits) — **ACCEPT the whole mask at FULL width in one call**`；`:92`：`state_free_mask[size]` FF bitset；`:48`/`:153`：`FL-2 ... a burst of `k` freed entries becomes allocatable over `⌈k / free_width⌉` cycles, one drain step`；`Block §2.3`：`free_width | 4 | **LRQ FreeList free DRAIN RATE ... Not an accept bound**`。

**成本/性能判断**：squash 时 `k` 可达 `LRQSize`，全宽写入 `state_free_mask` 需要 `size` 位 FF + 全宽组合写；而 drain 只有 4/cycle，导致 `⌈k/4⌉` 周期的 slot 复用延迟。由于 `LoadInsertPorts`/`LoadPorts` 是 **GLOBAL totals across both threads**(`Block §2.3`)、LRQ 是 `SQ-Q1 aggregate depth, no per-thread admission floor`(`LRQ:93`)，一个线程的 squash burst 会**跨线程**延迟另一线程的 slot 复用。建议按 tid 或 bank 分块 `state_free_mask`，并给出 `free_width` 与 worst-case squash burst 的定量对齐。

#### F-16 [MED] 串行化参数使最大 vector uop 占用多周期

`Block §2.3`：`FlowIssueRate = 1`（"1 cflow/cycle **per pipeline**"）、`DcacheWritePorts = 1`（"**K = DcacheWritePorts is the per-cycle issue width for one VSQ entry (one beat per cycle)**"）、`VLoadPorts = 1`（"the **shared vector-dispatch budget** — vector load *and* store uops accepted/cycle, uop-granular"）、`VStoreAddrPorts = 1`、`VStoreDataPorts = 1`。`PSQ:210`：`**One call, one cflow — the interface form (ADR §20 M6):** `write_addr` is a **PER-CFLOW** call`。`StoreUnit §3.1a`：`A uop OCCUPIES its STA pipeline for `psLsElem` cycles`。

一个 `psLsElem = MaxFlowNum` 的 vector uop：cflow 生成需 `MaxFlowNum` 周期，STA `write_addr` 需 `MaxFlowNum` 次调用，drain 每周期 1 beat 需 `MaxFlowNum` 周期。这是明确的吞吐上限，且 `Block:246` 自认 >128 tier 未实现/未测试、tier values 是 derived not measured——性能主张缺乏实测支撑。

#### F-17 [LOW] 非 2 的幂分区索引

`VSQSize / NumEnabledThreads` 与 `VLQSize / NumEnabledThreads`（如 `VLQSize=120` → 60）不是 2 的幂；规范在 `Block §9 width home` / `VLQ §1` 用 `IdxW(...)` + **modulo** 而非低位切片，并明确 "monotone extended counters, **never wrapped**"（`LQSupport:46`, F-48）。monotone counter 本身是好设计，但 modulo 索引/比较在硬件上是除法器级成本，建议在 §2 显式评估（或给出 power-of-two 分区的替代方案）。

#### F-18 [LOW] PhysRegFile byte-masked write port 是 neighbour obligation

`Block:220/221`（重复行）把 `PhysRegFile write port (neighbour obligation)` 记为 "A REQUIREMENT recorded against an external block"；`MergeBuffer §1.1` 的 `vrf_partial_write(dest_vec_reg, byte-key set, data)` 需要 byte-masked 写端口。外部 obligation 未进入 `Block:979` 的七项依赖清单（与 F-07 同类，但影响较小），且 `MergeBuffer` 的 `state_vrf_write_q` 深度/仲裁与 bank 冲突规则未与外部端口契约对齐。

---

## 5. Performance 改进建议

| ID | 建议 | 依据 | 预期收益 | 代价 / 风险 |
|---|---|---|---|---|
| **P-01** | **去掉 `C_SMF` / incomplete / type-blocked 的 `visibility` 无效唤醒**，改为真实完成事件（`store drain` / `coverage_complete` / `type_blocked_clear` / re-STA 完成）；或保留 `drain ∨ visibility` 但增加 **coalesced wake / blocked-bit**，使被唤醒 entry 只在条件真变化时才 re-query | `LRQ:163`（`drain ∨ visibility`）、`PSQ:239/240`（"**The memory arm polls, it does not wait on the drain**"）、`PSQ:394`（"the woken load re-query..."）、`PSQ:381`（`C_SMF` waiter's re-query）、`LoadUnit:200`（row-5 pass "re-executes **s2 only** each cycle: a fresh `forward_query`"） | 消除 `visibility` 到达但 blocking store 仍 PSQ-resident、byte coverage 未变（re-STA 不改变 coverage）时的逐拍无效 replay/query；降低 s0/s2 占用与功耗 | 需新增 1–2 个 per-entry 事件位；必须保持 ADR 0043 §4 / §14 G-8 / ADR 0058 的裁定语义不回退（不能简单删 `visibility` 半边，否则破坏 `promoted(block_ref)` 折叠） |
| **P-02** | 对 **RAR park re-query** 同样引入 coalesced wake（`requery` 只在 release/alloc 事件变化时重发，而非每 park-loop cycle） | `RAR:131`："A parked (row-5) load **re-presents its query every park-loop cycle** in query-only form"；`LoadUnit:277` | 降低 park 期间的 CAM 查询密度 | 需保证 `RAR:149` 的 visibility matrix（N+1 / N−1 / N 两处 load-bearing delay）不被破坏 |
| **P-03** | **s0 仲裁的 intra-fresh 公平性**：`ReissuePreemptBound` 目前只把 "fresh sources（row 3 vector cflow + row 4 new scalar）" 作为整体提升，组内 `row 3 > row 4` 不变；对 fresh 内部加 round-robin / aging 或第二个 bound | `Block §2.3 ReissuePreemptBound=4`；`LoadUnit:288` "Priority order high-side > LRQ > **vector cflow > scalar** ... a fresh **scalar** load pending while the re-issue source wins every arbitration ... assert the load is accepted ..." | 避免持续 vector cflow 流下 fresh scalar load 饥饿（规范只证明了 "high-side starvation impossible"，未证明 scalar-vs-vector 公平） | 极小；需补 `test_s0_arbitration.py` 的 scalar-vs-vector 长流用例 |
| **P-04** | 对 `FlowIssueRate=1` / `DcacheWritePorts=1` / `VLoadPorts=1` 做**定量吞吐建模**，并评估每 tier 适度提高（`≥2` beats/cycle 或 bank 并行） | `Block §2.3`；`PSQ:210`；`StoreUnit §3.1a`；`Block:246`（"derived from formulas, **not measured**, no tier above 128 is implemented or tested"） | 缩短最大 vector uop 的 `MaxFlowNum`-周期占用；让 tier 表从"公式推导"升级为"实测支撑" | 增加 D-Cache 写端口 / outstanding-beat table 深度；需与 `DcacheWritePorts` 的 `K` 语义、`storesInFlight` 计数同步修订 |
| **P-05** | **统一 NC/IO/device gate 矩阵**（配合 F-05），减少 plain-NC 的保守串行化，明确哪些情形真正需要 ROB-head / commit gate | `Block:97,123,662,742`；`LRQ:177,179,293`；`LoadUnit:168`；`Parent:213` | 减少 plain-NC one-shot 的不必要串行；同时消除术语混用带来的过度保守实现 | 需一次跨文件裁决；必须保留 G-44 对 side-effecting device 的 head-hold |
| **P-06** | 把 STRUCK/tombstone 迁出 normative 正文（配合 F-06），建立中央 gap register | `Block:797,802,810-935` | 降低实现者误读与返工；让 §7 sweeps 从"拼写检查"升级为"语义检查" | 纯文档重构，无硬件代价 |

> **重要边界**：P-01 不是要推翻裁定。`Block:884` 的 §13 R5 已正确移除 **load-completion 的 row-6b visibility park**（改为 RAW nuke + squash/refetch），这是设计强项（见 §6）。P-01 针对的是**另一个机制**——`C_SMF` 的 forwarding re-query poll loop，两者不可混为一谈。

---

## 6. Hardware-cost 改进建议

| ID | 建议 | 依据 | 预期收益 |
|---|---|---|---|
| **H-01** | 把六个 frontier 的 fold 明确为**增量式**（saved pointer + per-entry ready bit 的 prefix-scan tree / 分段 fold），并澄清 `Block §9` 中 "single-cycle combinational prefix fold over ≤ `VSQSize`" 与 "advances monotonically from a saved pointer" 的张力 | `Block §9 prefix walk`；`Block:103`；`Parent:224-227`；`PSQ §3.8` | 把 6 × `VSQSize`（≤512）的单周期全表归约从关键路径移走；保留 §9 的 per-cycle advance bound 语义 |
| **H-02** | `fu_real_complete` 的 `IQSize` 位 mask 改为 `{cluster_id, iq_local_id}` 列表 / 小包向量（每周期 ≤ 实际完成数），或分 bank 传输 | `Block §2.3`；`LoadUnit §3.8`；`ADR §20 G-34`（`generation_alloc` 已带该 pair） | 去掉一条 `IQSize` 宽总线，布线/面积随完成数而非 IQ 规模增长 |
| **H-03** | FreeList `state_free_mask` 按 **tid / bank 分块**，`free_width` 与 worst-case squash burst 定量对齐 | `LQSupport:37,48,92,153`；`Block §2.3`；`LRQ:93`（aggregate depth, no per-thread floor） | 消除 squash burst 的跨线程复用延迟与全宽 FF 写入 |
| **H-04** | 复用/分时 CAM：RAR(96) / RAW(56) 的 hash CAM 与 PSQ forward CAM 按 pipeline phase 分时；或对 16b/24b hash 做两级（粗 hash 过滤 → 全比较） | `LQSupport §1.2`；`PSQ §3.3`；`Block §2.2` | 减少并行比较器数量与功耗；不改变 functional behaviour |
| **H-05** | 引入显式 `is_placeholder` / `allocation_settled` / `psLsElem_valid` 位，替换 "link list empty" 反推（配合 F-10） | `PSQ:329` ↔ `PSQ:256,262`；`Block:504,508` | 同时降低正确性风险与 frontier fold 的组合逻辑深度 |
| **H-06** | 把 PhysRegFile byte-masked write port 与 `vrf_partial_write` 的 bank 冲突/仲裁规则写入外部接口合同（当前是重复行的 neighbour obligation） | `Block:220/221`；`MergeBuffer §1.1`；`MergeBuffer §2` (`state_vrf_write_q`) | 消除外部 obligation 未契约化（F-07 同类小缺口）；明确写端口数 |
| **H-07** | 对非 2 幂分区（`VLQSize/NumEnabledThreads` = 60）评估 power-of-two 分区或增量 modulo 的成本 | `Block §9 width home`；`VLQ §1`；`LQSupport:46` (F-48) | 去掉除法器级索引成本；需保持 monotone extended counter 纪律 |

---

## 7. 正面评价 / 设计强项（Balance）

一份独立审查若只列缺陷会失真。以下机制经逐字核验，质量很高，建议在修复 F-xx 时**不要回退**：

1. **M1 对 pre-STA vacuity 的系统性修复（最强项）**。`Block:935` 自认 "**M1 — the pre-STA vacuity of the retire facts (a correctness hole)** ... a retired load reading stale memory"，裁定为 "`cflow-resident` 与 `raw_check_complete` 都加显式 **`sta_done`** conjunct"。`PSQ:253-258` 把该 conjunct 落到 producer，并明确 "**carve-out is scoped at or after STA, never pre-STA**"、"**The two cases M1 distinguishes must not be conflated**"。`Block:53/54/334` 在 Block 层同步声明。这是把一个真空全称量化 (empty-set universal) 漏洞从根上堵住的正确做法。
2. **§13 R5 用 RAW nuke 替代 in-place visibility park**。`Block:884`："**R5 — the row-6b park is REPLACED (no in-place s2 re-query for the visibility case; the park stays only for the D-Cache wait); a violation is repaired by the RAW nuke — squash + refetch**"。`LRQ:283` 的 `test_visibility_gate.py` 已 RE-SCOPED 去 pin REPLACEMENT。这消除了 load-completion 上的 completion gate，是重要的性能/正确性改进。
3. **显式 authority order**：`Block:520` "plan-set R9 > spec-set S3 > this block spec > sub-block specs; ADR 0043 supersedes the plan-set's vector sections"，配合 §14/§17/§20 的 dated-amendment 顺序。规范集能自我裁定冲突来源。
4. **单一 width home 纪律**：§7 sweep (c) 断言 "no `XIdxW = ceil(log2(...))` definition exists outside §2"；`VSQIdW` 只声明一次。`LQSupport:46` 的 "monotone extended counters, **never wrapped**"（F-48）避免了跨 wrap 比较错误。
5. **CL modeling conventions（`Block §9`）**：`state_*` 只在 `@update_ff` 变更、CalleeIfcCL 缓冲到 `pending_*`、peer calls 每层 ≤1 call/interface/cycle、prefix walk bounded by `VSQSize`。这让 spec → RTL 的映射有明确规则。
6. **NC/IO/device 分流设计细致**：`PSQ §3.3` 的 suppliers / blockers / **type-blocked** 三类 + `side_effect = bit2 ∨ bit1` fold（`PSQ:240`）、G-44 的 device head-hold、`Block:610` 的 NC/MMIO AMO fault 处理、`RAR §3.x` 的 NC/device RAR 豁免。
7. **gap/tombstone 登记的透明度**（虽然密度过高，见 F-06）：`Block:802` 自认 "no central register built"、`Block:797` 自认 "spelling grep proves only that a string was renamed"、`Block:980` 自认 "two open assumptions remain"、`Block:246` 自认 ">128 tier not implemented or tested"。这种诚实声明是可贵的，问题只在于**没有把它们提升为 cutover-blocking**（F-08）。
8. **TDD / red-before-green（§0 I8）**：每个子块都有 `§6 TDD` 与 `§7 v1 delta`，`Testbench §3` 承付六个 frontier sampler + deterministic scheduling。

---

## 8. 优先级与验收建议（对齐 §7 Gate-2 / cutover gate）

| 优先级 | 动作 | 关联 | 建议验收方式 |
|---|---|---|---|
| **P0（cutover-blocking）** | 修复 F-07：把 Sbuffer/PL2 正确性前提列为 blocking external dependency + external contract 行 + 新增 Gate-2 sweep (h) | F-07, F-11 | 在 `Block §9` 新增第八/九项；cutover gate 文本点名；若暂用 TB 模型，须在 parity suite 中验证 absorb-at-accept / ORDERED / single-outstanding-per-line |
| **P0** | 修复 F-08：六个 frontier sampler 与 L1/L2 hit latency 取值 / TB 等价声明 | F-08 | `TestbenchInjection §3` 可执行定义 + 两配置取值；并入 "full parity suite green" |
| **P1** | 修复 F-01（过时文本）、F-02（重复行） | F-01, F-02 | 加入 §7 的**语义过时扫描**；duplicate-line sweep |
| **P1** | 裁决 F-09：memoryType × carve-out 判定矩阵 + plain-NC 定向测试 | R-1 | 新增定向 test；`StoreUnit:370` 收紧措辞 |
| **P1** | 修复 F-03 / F-04 / F-05：payload home 指针表、split record 落表、gate 矩阵 | clarity | §7 sweep (a)/(c)/(f) 扩展；test 重命名 |
| **P2** | P-01 / P-02 / P-03（wake coalescing、intra-fresh 公平） | 性能 | 新增 `test_smf_wake.py` 的 "no ineffective wake" 断言；`test_s0_arbitration.py` 长流用例 |
| **P2** | H-01 / H-02 / H-05（fold 增量式、mask 紧凑化、显式状态位） | 硬件成本 | 需要在 §2/§9 修订参数或状态表；建议以 "timing/area budget" 形式登记为 owed derivation |
| **P3** | F-06（tombstone 外迁 + 中央 gap register）、F-10、F-11、H-03/H-04/H-06/H-07 | 可维护性 | 文档重构 + §7 sweep (f) 升级 |

**建议新增的两条 Gate-2 sweep**（呼应 `Block:797` 自认的弱点）：

* **(h) unbacked correctness assumptions**：每一条 ADR 0045 / Sbuffer / PL2 / sampler / latency 前提，必须有一个 runnable assertion 或一个显式邻居契约；pass = 零 unbacked assumptions。
* **(i) superseded semantics under a surviving name**：对 `scatter into slot` / `visibility gate` / `ROB-head` / `promotion` 等已知被取代的语义，断言 live 正文中不存在旧语义描述；pass = 零命中（F-01 即由这条抓出）。

---

## 9. 需 author 裁决 / 进一步澄清的开放问题

| ID | 问题 | 为什么需要裁决 |
|---|---|---|
| **R-1** | `isCacheable` 五值分类下，"plain-NC store（写内存、`has_exception=0`）"是否**完整参与** RAW 与 forwarding？`StoreUnit:370` 的 "NC store's RAW disposition: no call" 是否仅指 `has_exception=True` 的 NC/MMIO-atomic store half？ | F-09；决定是否需要新增判定矩阵与定向测试 |
| **R-2** | `Block §9` 的 "single-cycle combinational prefix fold over ≤ `VSQSize`" 与 "advances monotonically from a saved pointer" 哪个是硬件意图？ | F-12 / H-01；决定 area/timing 预算 |
| **R-3** | ADR 0045 之后，v2 在 **testbench-served memory** 下 cutover 是否允许以 "TB 模型实现 Sbuffer/PL2 前提" 作为临时 waiver？若是，TB 模型必须实现哪些可观测行为？ | F-07 / F-08 / `Block:805`；决定 cutover gate 是否可判定 |
| **R-4** | 2026-11-26 RULED 的 **commit gate** 与 G-44 的 **IO/device ROB-head hold**、LRQ 的 `head_gated` selection 三者在不同 memoryType 下的适用关系 | F-05；决定 gate 矩阵内容 |
| **R-5** | split-load early-fire 的 `popped` 记录究竟落在 §2 的哪一行、nack/compensation 用哪个 key | F-04；决定 `LoadUnit:227/229/231` 的修订 |

---

## Appendix A — 证据索引（逐字核验过的定位）

| 主题 | 定位 |
|---|---|
| Scope / out-of-scope / Sbuffer·PL2 | `Block:22,23,97,116,120,121,123` |
| 参数表 / ports | `Block:240-246, 256, §2.3 (LoadPorts=3, DcacheWritePorts=1, FlowIssueRate=1, ReissuePreemptBound=4, free_width=4, fu_real_complete mask=IQSize, DTLBPorts=7)` |
| Frozen v1 / v2 payload | `Block:344-360, 347, 355`; `LoadUnit:67` |
| 外部依赖 / 假设登记 | `Block:979, 980-981` |
| §6.4 过时 scatter | `Block:670` ↔ `LoadUnit:95,137,290`; `MergeBuffer §1.1` |
| §7 sweeps / cutover gate | `Block:701, 795-802, 805` |
| §8 M1 hole（自认并裁定） | `Block:935`; `PSQ:253-258, 262`; `Block:53,54,334` |
| §13 R5 / row-6b park REPLACED | `Block:884`; `LRQ:283`; `LoadUnit:187` ("the I18 visibility gate is STRUCK, §13 R5") |
| C_SMF wake / poll loop | `LRQ:163, 284, 313, 322`; `Block:711, 927`; `PSQ:239, 240, 381, 394`; `LoadUnit:200` |
| NC / faulting carve-out | `StoreUnit:325, 370`; `RAW:224`; `Block:610`; `PSQ:242, 256, 258`; `PSQ:230, 240` |
| ADR 0045 / local visibility / PL2 | `PSQ:281, 288`; `Block:526, 530`; `PSQ §3.5 (PL2 I5)` |
| FreeList / FL-2 / width | `LQSupport:34,36,37,40,42,44,46,48,92,95,131,135,143,151,153,176,177,179` |
| early-fired / split record | `LoadUnit:122,123,124,126,227,229,231,288` |
| 重复表格行 | `Block:220/221`; `MergeBuffer:69/70, 71/72` |
| gate 术语混用 | `Block:97,123,662,742`; `LRQ:177,179,293`; `LoadUnit:168`; `Parent:213` |
| frontier publication | `Parent:207, 213, 224-227`; `Block:103, 502-510`; `PSQ:329-332` |
| RAR park re-query | `RAR:131, 149, 184`; `LoadUnit:277` |

## Appendix B — 本报告未做的事（Independence boundary）

* 未读取 `docs/reviews/` 下任何既有报告内容（仅 `ls -1`，245 条目）。
* 未使用 sub-agent；未引入外部实现代码作为判据。
* 未对 `VSQ`/`VLQ`/`VectorLSQ`/`StoreSet` 的每一个 timing/test 行做逐字精读（见 §2.3 覆盖深度）。
* 未执行 RTL/仿真验证；所有"功能正确性"判定均为**规范文本层面的可证性判定**，不是运行级验证。
* 未证明存在已发生的 blocking functional bug；F-09 明确标注为"需裁决的实现风险"。

---

*End of report — LSQv2-CIAR-2026-11-27*
