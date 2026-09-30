# LSQ Spec ↔ Code Audit（只读审计）

> **Date:** 2026-09-28
> **Mode:** 只读。本轮未修改任何 spec / code / test。
> **Authority chain followed:** `docs/block_spec_cl/LSQ_Block_Spec.md`（顶层）→ ADR（`docs/superpowers/o3_execute/adr/`）→ 项目记忆 → `src/cpu/pyo3/pymtl3/o3/*.py`（实现）
> **Three questions asked:** (1) spec 自身是否一致、清晰？(2) 实现是否与 spec 对齐——是否有实现存在/缺失而 spec 未描述的功能？(3) 代码注释是否与 spec 和代码对齐？

---

## 0. Scope & Method

**读入的实现（逐行或大段）**

| File | Lines | Coverage |
|------|-------|----------|
| `pymtl3/o3/lq_core_cl.py` | 3719 | 全文 |
| `pymtl3/o3/sq_store_cl.py` | 3713 | 全文 |
| `pymtl3/o3/lsq_parent_cl.py` | ≈2600 | Layer-1 全部接口方法（640–1155）+ `up_squash_walk`（2026–2071）+ 状态/透传段（195–400, 2379–2461） |
| `pymtl3/o3/interfaces/lsq_dcache_ifc.py` | 232 | 全文 |
| `pymtl3/o3/interfaces/lsq_dtlb_ifc.py` | 127 | 全文 |
| `pymtl3/o3/interfaces/iew_lsq_ifc.py` | 237 | 全文 |
| `pymtl3/o3/interfaces/fu_complete_ifc.py` | ≈500 | `LSQExecuteRespBundle`（331–411）等定义段 |
| `pymtl3/o3/dtlb_probe_cl.py` | — | 端口与仲裁段（54, 129, 197, 205, 385, 537） |
| `pymtl3/o3/params.py` | — | `LoadPorts/SquashWidth/DTLBPorts` |

**对照的 spec / docs**

- `docs/block_spec_cl/LSQ_Block_Spec.md` — §1.1–§1.12（20–259）、§3.6–§3.12（1033–1193）、§5 时序（1296）、§7 参数表（1379–1392）
- `docs/block_spec_cl/LSQParentCL_SubBlock_Spec.md`、`SQStoreCL_SubBlock_Spec.md` — 抽样（针对 LoadPorts / ADR 0027）
- `docs/superpowers/o3_execute/adr/` — ADR 目录清单核对（0025 / 0027 / 0028 / 0033 / 0041 / 0042 的存在与命名）

**Method**：spec 的每张接口表 ⇄ 实现里对应的 `CalleeIfcCL` / `CallerIfcCL` 定义与**全部调用点**逐一比对；疑似"spec 缺失"用定向 grep 证实（**零命中即证据**，附录 A 列出命令）。

**显式未做（scope out）**：
1. 四份子块 spec（`LQCoreCL` / `SQStoreCL` / `StoreSetCL` / `DTLBProbeCL`）的**逐节**全文对照——仅做针对性抽样，深度对照列为 follow-up（§5-B）。
2. 调用方一侧（IQ / WriteBack / Commit / IEW）的顶层接线交叉验证。
3. 任何修改。

---

## 1. Verdict at a Glance

| Question | High | Medium | Low | 结论一句话 |
|----------|------|--------|-----|-----------|
| **Q1 spec 一致性/清晰度** | 5 | 2 | 1 |（8 项）spec 可读，但**取代注记层层堆叠**、参数表多处自相矛盾、ADR 链接全断、顶层 spec 未吸收已落地的 ADR 0025/0027/0033 |
| **Q2 实现 ↔ spec 对齐** | 4 | 5 | 1 |（10 项）**核心机制（Design B 全链、ADR 0041 barrier、SC release-only、load-on-load 等 11 项已核实对齐）**；缺口集中在 **STA/STD（ADR 0027）零记载**、execute/完成/bundle 接口漂移、squash 语义漂移、以及一批"实现有 spec 无"的功能面 |
| **Q3 注释对齐** | 1 | 2 | 2 |（5 项）端口 `@export` 注释与实际调用负载**直接矛盾**（`violation_signal`）；临时诊断探针散落；删除类注释与 spec 反向 |
| **合计** | **10** | **9** | **4** | **23 项**（另有 Q2-A 的 11 项"已核实对齐"清单，作为回归基线） |

**三条 Headline**

1. **ADR 0027（STA/STD store 分解）在顶层 spec 中零记载。** 实现 `lsq_parent_cl.py:677-683` 明确声明"the legacy unified `execute_store` CalleeIfcCL is **REMOVED** … Stores are ALWAYS decomposed into STA + STD … **No backward compat**"，而 spec §1.2 的 ADR 0024 refined 表（L70）仍在规范名为 `execute_store(sq_idx, vaddr, size, data, tid, …)` 的现行接口。仅在 `SQStoreCL_SubBlock_Spec.md:363,368` 的伪代码注释里找到两处**顺带**提及 "per ADR 0027"。
2. **`ro_inst_executed` 已删（ADR 0025），spec 仍作现行，且 §1.4 有一条方向相反的注记。** 实现 `lsq_parent_cl.py:390` 注 "ADR 0025: ro_inst_executed removed"；spec §1.4 L107 把它列为现行输出，L117 的 ADR 0024 注记反而称其 "is confirmed"，全文 grep `0025` **零命中**。
3. **LSQ squash 在实现里不是 spec 描述的那个东西。** spec §1.3/§3.8/§5 说 `@update_ff` 每周期走 `SquashWidth` 条、按 `seqNum > squashed_seqnum` 淘汰；实现把走查搬进独立的 `@update_once up_squash_walk`，**一次遍历整个分区**（`lsq_parent_cl.py:2041` `range(cfg_lq_size // cfg_max_threads)`，无宽度上限），按 `alloc_no > squash_pos` 淘汰，缺 `boundary_pos` 直接 `raise`。

---

## 2. Q1 — spec 自身是否一致、清晰？

### Q1-1 (High) `LoadPorts` 三处互相矛盾

| Source | Claim | Location |
|--------|-------|----------|
| 顶层 spec §7 参数表 | `LoadPorts = 2` | `LSQ_Block_Spec.md:1380` |
| 顶层 spec §1.2 Issue-14 正文 | "matches the `LoadPorts=2`/`StorePorts=2` defaults (§7)" | `LSQ_Block_Spec.md:78` |
| 父层子块 spec | "Default `LoadPorts=4`/`StorePorts=2` per CONTEXT.md Round 10" | `LSQParentCL_SubBlock_Spec.md:218` |
| 实际配置 | `LoadPorts = 4` | `pymtl3/o3/params.py` |

同在 §7，`ResponseBufferDepth = LoadPorts × DCACHE_HIT_CYCLES`（L1392）把该歧义传播到缓冲区深度上。
**Why it matters**：多发射缓冲数组的长度、DTLB 端口仲裁、`rdy()` 退避行为都以它为参数；spec 与代码各说各话时，"按 spec 写实现"不可判定。
**Fix**：以 `params.py` 为准改 §7 与 §1.2 正文；在 §7 注明"参数是 declarative mirror of `params.py`"，避免双份真相。

### Q1-2 (High) `SquashWidth` 默认值与自身规则冲突，且与 @@实现不对应

- spec §7 L1388：默认 `4`，但同格括注 "8 for `LQSize/SQSize≤64`" —— 而本配置 `LQSize=SQSize=32≤64` ⇒ 按规则应为 **8**，与默认值栏的 4 自相矛盾。
- `params.py:52` 实际 `SquashWidth = 8`。
- spec §1.3 L90、§3.8 L1068、§5 L1296 三处一致声称 LSQ squash 受 `SquashWidth` 约束（多周期）。实现侧 `grep -n "squash_width|SquashWidth|cfg_squash" pymtl3/o3/` 命中 **commit_cl / free_list_cl / o3_control_cl / params.py**，**LSQ 三个文件零命中** ⇒ LSQ 实际无宽度限制（见 Q2-6）。
**Fix**：把 §7 默认值改成 `8`（或删掉括注改为单行规则），并在 §3.8 明确 LSQ squash 的真实形态（见 Q2-6 的二选一决策：改实现加宽度，或改 spec 承认"单周期全量走查 + 给出理由"）。

### Q1-3 (High) 取代注记堆叠：被取代正文与修订注记并存，且注记之间互相打架

spec 用"在正文旁贴补丁注记"的方式演进，导致**现行模型需要读者自行叠加**：

| 记述 | 状态 | Location |
|------|------|----------|
| `load_retry` / `load_block` / `cache_unblocked` | 标 SUPERSEDED，正文仍在 | L109–111 + L114 |
| `dcache_req_retry` | 标 superseded，正文仍在 | L140 + L146 |
| `fence_complete` | 标 DELETED（ADR 0041），正文仍在 | L89 |
| `fu_or_lsq_done_idx`（§1.10 整节） | L211 说整接口 eliminated（ADR 0028/0033），但 L213 仍写 "**NEW interface**"，L228 还要求"在 7 个完成点必须调用它" | L209–228 |
| `ro_inst_executed` | 实现按 **ADR 0025 已删**，spec 全文无 0025 记载；L117 的 ADR 0024 注记**反向确认**其存在 | L107 + L117 |

**Why it matters**：新人（或下一轮 implement agent）读 §1.10 会先读到 "NEW interface" 与"7 个强制调用点"，要到第 3 段才发现整节已被废止；这种"正文优先于注记"的错觉是返工的固定来源。
**Fix**：三选一的统一策略——(a) 被取代接口**删除正文 + 保留一行 "moved to history" 指针**；(b) 全部移入附录的历史接口表；(c) 保留正文但在**段落首行**加 `> **SUPERSEDED — DO NOT IMPLEMENT**` 的醒目首行标记，并删除段内规范性语句（尤其 L213/L228）。

### Q1-4 (High) 顶层 spec 未吸收已落地的 ADR（0025 / 0027 / 0033 部分）

| ADR | 文件存在 | 顶层 spec 记载 | 实现状态 |
|-----|----------|----------------|----------|
| 0025 WriteBack No-CAM | ✅ `0025-writeback-no-cam-interface-enrichment.md` | ❌ grep `0025` 零命中 | 已删 `ro_inst_executed`（`lsq_parent_cl.py:390`） |
| 0027 STA/STD 分解 | ✅ `0027-sta-std-store-decomposition.md` | ❌ grep `0027|STA/STD|execute_store_*` 零命中 | 已删统一 `execute_store`（`lsq_parent_cl.py:677-683`） |
| 0033 Global IQ id / cluster routing | ✅ `0033-global-iq-id-and-bitvector-dependgraph.md` | ⚠️ 仅 §1.10 L211 提到 `fu_real_complete(cluster_id, iq_local_id)` 与 "rf_write STAYS with WriteBack"；**§1.2 的 refine 签名表未同步 `cluster_id`/`iq_local_id`**，§12 的推测唤醒完全无记载 | 已实现（`lq_core_cl.py:779-805`、execute 参数、`LSQExecuteRespBundle` top-level 字段） |

（注：写到最後一条 grepl `STA` 的唯一命中是 §1.10 L211 英文 "**STAYS** with WriteBack"，不是 STA/STD。）

### Q1-5 (High) 所有 ADR / CONTEXT 引用链接已失效

spec 通篇用 `../changes/o3_execute/adr/00xx-….md` 与 `../changes/o3_execute/CONTEXT.md` 引用 ADR/CONTEXT（例如 L211、L244、`LSQParentCL_SubBlock_Spec.md:5`）；但 `Glob("src/cpu/pyo3/docs/changes/**/*")` **无任何结果** —— ADR 实际位于 `docs/superpowers/o3_execute/adr/`。
**Why it matters**：审计/实施链路的第一步就是"顺着 spec 的权限指针读 ADR"，现在全部 404；这也是 Q1-4 的系统性成因（ADR 体系搬过家，spec 没跟着搬家）。
**Fix**：批量重写链接前缀（`../changes/o3_execute/adr/` → `../superpowers/o3_execute/adr/`），或改用仓库根相对链接。

### Q1-6 (Medium) `FORWARDING_LATENCY` 与实现模型脱节

- spec §7 L1379 默认 **1**；§3.6 L1039、§5 L1199/L1245 描述 0/1 两种语义并"推荐 1（`SQSize≥16`）"。
- 实现：`lq_core_cl.py:68` `cfg_FORWARDING_LATENCY=0  # GAP-R3-7: 0=combinational, 1=registered`，**全文仅此一处出现，零消费点** —— forward 结果在与 DTLB 返回的同一轮 `@update_once` 里组合产生。
- 实际转发延迟被 decomposition 后的 `dtlb_probe` + D-Cache 握手承载，与这个常量无关。
**Fix**：删除该参数及其全部描述，或明确标注"CL 模型未建模 parameterizable forwarding 延迟；Forwarded load 延迟见 T1 表"。

### Q1-7 (Medium) violation 检测时机：§1.4 与 §3.7 的叙述口径不一致

- §1.4 L108："**Same-cycle as store execute** when the violation CAM finds a younger overlapping load" —— 隐含"store 执行那拍由 SQ 侧 CAM 找更年轻的 load"。
- §3.7 的 Design B 已改为**load 侧选择**（`sq_snap` vs `store_sq_alloc` 距离比较）。
- 实现实际是**第三种**：store 在 **TLB 响应那一刻**（`sq_store_cl.py:1478-1484` Revision 7 注、"buffered here at the TLB-response application, eff_addr_valid set, **instead of** up_once_store_translated"）把 scan 推进 `pending_violation_push`，再经 `up_once_violation_push → violation_check → lq_core.up_once_violation_process` 选出违例者并 fire。

三处口径都不等于彼此；实现与 §1.4 的差异尤其可能改变 1 拍的行为期望。
**Fix**：统一写成单句——"store 拿到 PA（TLB 响应）时把候选压入 SQ 的 `pending_violation_push`；同轮的 LQ `up_once_violation_process` 用 age key 选出**最老**违例 load 并 fire（sticky+ack）"。

### Q1-8 (Low) 层级责任边界与同步义务未声明

顶层 spec 与 4 份子块 spec 并列描述同一批机制（例如 Design B 字段在 `LSQ_Block_Spec.md`（18-ish 相关行）/ `LQCoreCL_SubBlock_Spec.md` / `SQStoreCL_SubBlock_Spec.md` 三处重复出现），但顶层 spec 从未声明：冲突时以谁为准、ADR 落地后要同步哪几份。抽样证据显示同步已经失效：`LSQParentCL_SubBlock_Spec.md:218` 仍把已删除的统一 `execute_store` 写成 `pending_exec_store[StorePorts]` 的生产者。
**Fix**：在 §1.11 加一条 "Spec layering & sync policy"：顶层 = 对外契约（接口/参数），子块 = 内部状态机；任一 ADR 落地必须同步清单 Concrete list。

---

## 3. Q2 — 实现是否与 spec 对齐？

### 3.A 对齐良好（逐项核实通过，可作为回归基线）

| # | 机制 | Spec | Code | 判定 |
|---|------|------|------|------|
| A1 | **Design B age key 全链**：`state_sq_alloc_count` 单调计数 → SQ `sq_alloc` / LQ `sq_snap` → `state_sq_oldest_unscanned` 水位 → `older_stores_scanned` 物化位 → commit pop 门 | §3.7, §3.10 | `lq_core_cl.py` `up_process` 顶部物化块、`up_once_violation_process`、`up_clear` pop 门；`sq_store_cl.py` `up_once_oldest_unscanned_push`、 insert 处 `entry["sq_alloc"]`（1502）、up_clear 锁步断言 | ✅ 逐句对应，含 **1-cycle 滞后保守性论证**注释 |
| A2 | **ADR 0041 FENCE/aq/rl SQ barrier placeholder**：`is_fence_store`+`barrier` 位、disable_barrier、skip-writeback commit 路径、fence-pop、活动 placeholder 计为 un-scanned、禁用后透明 | §3.12, §1.3 | `sq_store_cl.py` `up_once_oldest_unscanned_push`（2190–2217）、`up_once_writeback_stores` skip 路径、`up_clear` fence-pop | ✅ |
| A3 | **SC canWB release-only**：`commit_stores` 排除 `is_sc` | §1.3 L87 | `sq_store_cl.py` up_clear 走查 `not sq_entry["is_sc"]` | ✅ |
| A4 | **ADR 0016 load-on-load violation**： younger load 完成时扫 older LQ 的 `possible_load_violation` + PA 重叠 → fire | §3.7 | `lq_core_cl.py` dcache_resp 完成路径（1965–2044）fire 5 元组 | ✅ |
| A5 | **violation sticky + ack** 握手 | §1.4 L108, §1.1 L31 | `lq_core_cl.py:1095-1105` + parent 透传（975–976） | ✅ |
| A6 | **`snoop_inv(addr, is_resp)`** 签名与"不重触发 DTLB、用现有 PA 重发"语义 | §1.7 L165 | `lq_core_cl.py:1140-1154`（`def method(addr, is_resp=False)`）+ snoop 扫描（split 双 PA 检查） | ✅ |
| A7 | **DTLB 端口=1 + 按端口轮转 + 溢出排队** | §1.6 L159 (issue 4.2), §7 L1382 | `dtlb_probe_cl.py:54` `cfg_DTLBPorts=1`、`:129` `pending_translate_reqs[cfg_DTLBPorts]`、`:197/:385` `% cfg_DTLBPorts` 仲裁、`:205` `rdy = count < ports` | ✅ |
| A8 | **store 背压走 `rdy()` 而非 NACK**（ADR 0024 D4） | §1.5 L146 | `sq_store_cl.py` `up_once_writeback_stores` 的 `rdy()` 检查 + `state_isStoreBlocked` | ✅ |
| A9 | **AMO LQ+SQ 配对、`canWB` 在 execute 置位**、SQ 侧 IBVER insert-time 分配返回 idx | §1.1 L40-49 (ADR 0024 D1/D3), §3.9 | `lsq_parent_cl.py:783/872`、`sq_store_cl.py` insert | ✅ |
| A10 | **Split/unaligned 双 fragment + `is_frag1` tag 编码** | §2.1/§2.2, ADR 0022 | `lsq_dcache_ifc.py` `LoadToDCacheReq(idx, is_frag1)` / `StoreDCacheResp(idx, is_frag1, fault)` + 两侧 frag0/frag1 追踪 | ✅ |
| A11 | **`insert_store` refined 签名逐参一致** | §1.1 L45 | `lsq_parent_cl.py:848-871` | ✅ 17 个参数名与顺序完全一致 |

### 3.B Divergences / Gaps

#### Q2-1 (High) ADR 0027 STA/STD 拆分 —— spec 完全缺席，spec 里的 `execute_store` 已不存在

- **Code**：`lsq_parent_cl.py:677-683` 注释——"ADR 0027 (2026-07-10 grilling): the legacy unified `execute_store` CalleeIfcCL is **REMOVED**. Stores are ALWAYS decomposed into STA (`execute_store_addr`) + STD (`execute_store_data`). **No backward compat.**"；实作为 `s.execute_store_addr`（684–717）与 `s.execute_store_data`（720–743），共享同一 `pending_exec_store_slots[p]`，用 `store_uop ∈ {ADDR, DATA}` 区分。
- **Spec**：§1.2 L60（legacy 表）与 L70（ADR 0024 refined 表）仍把 `execute_store(sq_idx, vaddr, size, data, tid, inst_list_idx=0, squashed=False)` 写作现行 CalleeIfcCL；§1.11 的 pending 表 L417、`LSQParentCL_SubBlock_Spec.md:218` 同为一个错误版本。
- **Fix**：在 §1.2 增加 ADR 0027 段落，用 `execute_store_addr`（STA：vaddr + DTLB 触发，源 AddressCalcFU→WriteBack）与 `execute_store_data`（STD：data + data_valid，源 ReadOperand，bypass FUPool）替换统一条目；更新 §1.11、子块 spec 的对应行；并说明 ADDR/DATA 的**到达顺序无关性**与它对 `up_once_store_translated` 的影响。

#### Q2-2 (High) `execute_load` 签名漂移：`size`/`is_lr` 消失，新增 3 个 ADDR-0033 参数

| | Signature |
|-|-----------|
| Spec §1.2 L69 | `(lq_idx, vaddr, **size**, tid, **is_lr=False**, inst_list_idx=0, squashed=False)` |
| Code `lsq_parent_cl.py:634-640` | `(lq_idx, vaddr, tid, inst_list_idx=0, squashed=False, **predicated=False**, **cluster_id=0**, **iq_local_id=0**)` |

实现注释（620–632）给出理由："N2 (D6): size/is_lr are insert-time fields (`insert_load`), **NOT execute**"（`insert_load` 确实有 `mem_size`/`is_lr`）；`predicated` 是 GAP-R3-1 predicated-false 快路径，`cluster_id`/`iq_local_id` 来自 ADR 0033 §10（`fu_real_complete` 回填 IQ）。**理由成立，但 spec 没跟着改。**
**Fix**：按实现改写 §1.2 refined 行，并补一段 "size/is_lr 属 insert-time" 的字段归属声明（`insert_load` 侧的 N2/D6 也需要同步——见 Q2-10）。

#### Q2-3 (High) `ro_inst_executed` 已删 vs spec 仍现行（与 Q1-3/Q1-4 是同一问题的两端）

`lsq_parent_cl.py:390` `# ADR 0025: ro_inst_executed removed (completion arrival IS the executed signal).`（另有 1494/1701 同款注记）；spec §1.4 L107 仍列为 CallerIfcCL 输出，L117 还说 "is confirmed"。**Fix**：删 L107 行，并把 L117 的 ADR 0024 注记改写为 "superseded by ADR 0025"。

#### Q2-4 (High) 实现存在、顶层 spec 无任何描述的功能面

| Feature | Code evidence | Spec coverage |
|---------|---------------|---------------|
| **L1/L2 推测移位寄存器 + `fu_early_complete` / `_cancel_shift_speculation` / `up_once_force_ack_clear` / `force_ack_squashed_speculation`**（ADR 0033 §12 Q15/Q16） | `lq_core_cl.py:2921-3027`（三个 `@update_once`）、`:779-805` 端口声明、parent `pending_translate_result_l1_hit`（608–618） | ❌ `grep "fu_early_complete|spec_shift|shift" LSQ_Block_Spec.md` **零命中** |
| **VIPT L1 探测结果随翻译返回**（`l1_hit` / `l1_data`） | parent `_translate_result_method(tag, paddr, fault, l1_hit, l1_data)`（1083–1100） | ❌ §1.6 `dtlb_resp(tag, paddr, fault, miss)` 只有 `miss` |
| **`is_squashed` sticky（SQ 条目，IALIAS）** | `sq_store_cl.py` entry 字段 + squash 处理 + `up_clear` storesToWB 重算 | ❌ 顶层 spec `grep is_squashed` **零命中** |
| **`wb_done` / `executed_seen_1` / `executed_seen_2`**（SQ 写回完成 / 执行观测） | `sq_store_cl.py` entry + `up_once_writeback_stores` | ❌ 零命中 |
| **`dependents_broadcast` 每周期 `cfg_load_ports` 轮转游标**（组合 CAM 的硬件端口建模） | `sq_store_cl.py` 广播逻辑 | ❌ 零命中（§1.12 只描述"广播每一位"，未描述单周期容量） |
| **完成 bundle** `LSQExecuteRespBundle` 的 `rob_idx`/`alloc_no`/`fault_info`/`wbinfo`/`dest_count` | `fu_complete_ifc.py:331-392` | ❌ §1.4 只有 `(seqnum, tid, is_load, fault, result, forwarding_valid)` |

**Fix**：按 "Q-fix" 清单（§5）逐项补写；其中**推测移位寄存器**与 **`dependents_broadcast` 端口建模**牵涉性能假设，建议先 grill 再定文案（它们会把"单周期容量"变成契约）。

#### Q2-5 (Medium) D-Cache 接口形态漂移：统一 & seqnum 化 → dataclass bundle & idx 化

| Spec §1.5 | Code |
|-----------|------|
| `dcache_req(addr, is_load, data, size, byte_enable, tid, flags)` | `LoadToDCacheReq(phys_addr, size, idx, is_frag1)` / `StoreToDCacheReq(phys_addr, …, cbo_type, …)`（`lsq_dcache_ifc.py`） |
| `dcache_resp(seqnum, tid, data, fault, failure_type)` | `LoadDCacheResp(idx, is_frag1, data, fault)` + `StoreDCacheResp(idx, is_frag1, fault)`，**两条独立通道** |
| `failure_type ∈ {None, Retry, Block}`（2 bit） | **不存在**；重试/阻塞由 `rdy()` 背压 + `state_dcache_resp_fifo_count/cfg_ResponseBufferDepth` 表达（`lq_core_cl.py:1107-1138` 及 §7 L1392 的 ResponseBufferDepth） |
| `cache_blocked` / `load_ports_free` / `store_ports_free` / `dcache_resp_stall` | 实现以 `rdy()`/FIFO 计数替代这些独立线（父层 `dcache_store_resp` 是个 CalleeIfcCL，接收 dataclass 后回调 `store_complete(tid, idx, is_frag1)`，`lsq_parent_cl.py:1128-1140`） |

说明：`failure_type` 缺失在语义上**可接受**（ADR 0020 已把 Retry/Block 的消费者从 IQ 移到 LSQ 内部），但 spec §1.5 的表格仍在描述 A 一套不存在的形式。
**Fix**：按 bundle/idx 形态重写 §1.5；删 `failure_type`/`cache_blocked`/*_ports_free* 行，或移入"历史接口"附录。

#### Q2-6 (Medium) squash 语义漂移三连

| Spec | Code |
|------|------|
| `ic_squash(tid, squashed_seqnum)`（§1.3 L90） | `_ic_squash_method(squashed_num, tid=0, boundary_pos=None)`（`lsq_parent_cl.py:979+`）——**参数顺序变了**，新增 P7 `boundary_pos` |
| 动作在 `@update_ff`；每周期 `SquashWidth` 条（L90, L1068, L1296） | 走查搬进独立 `@update_once up_squash_walk`（P3 round-5, G1a，注释见 1156-1164），**一次 `range(cfg_lq_size // cfg_max_threads)` 全量遍历**（2041），**无宽度上限** |
| 按 `seqNum > squashed_seqnum` 淘汰 | 按 `alloc_no > squash_pos` 淘汰（2048）；`boundary_pos is None` **直接 raise**（2030–2037，P7 hard-error 规则） |
| —（无） | **只对 `lda_issued and not completed` 的 load 补发 `fu_real_complete`**（Q13 round 4 收窄，2050–2065），并从**活缓冲 `next_lq_A`** 读 `completed` 以避免同拍双 fire（2052–2058） |

**Fix**：改 §1.3/§3.8/§5 到实现的形态；`SquashWidth` 那条需要**决策**（要么实现加宽度 —— 这会改变 cycle count，需重新 gate；要么 spec 承认 LSQ 是单周期全量走查并说明理由）。

#### Q2-7 (Medium) 完成输出接口漂移（bundle 化）

- Spec §1.4 L99：`execute_resp(seqnum, tid, is_load, fault, result, forwarding_valid)` + 四个 `lsq_execute_resp_*` 信号级线。
- Code：`s.lsq_execute_resp`（名字也不同）在 4 个 fire site 传的是 bundle：`LSQExecuteRespBundle.create_load(seqnum, tid, result, fault, dest_phys_reg, squashed=False, is_async=True, is_sc=False, cluster_id=0, iq_local_id=0, fault_info=None)`（`lq_core_cl.py:1766, 1850, 1929, 2847`；bundle 定义 `fu_complete_ifc.py:331-483`）。bundle 内**没有** `is_load` / `forwarding_valid`，但多了 `rob_idx`/`alloc_no`/`fault_info`/`wbinfo`/`dest_count`/`is_async`/`is_sc`。
**Fix**：用 bundle 字段表替换 §1.4 的单行签名；说明 `is_load` 由 bundle 类型 + `dest_count` 表达，`forwarding_valid` 在 CL 模型中不被消费（转发 = 同轮 `Stage B/C` 命中）。

#### Q2-8 (Medium) 其余签名漂移

| Method | Spec | Code |
|--------|------|------|
| `tlbi_inv` | `(tid)`（§1.9 L192，并明确 full-flush 无地址过滤） | `(tid=0, addr=0)`（`lsq_parent_cl.py:1025`），`addr` **未参与任何过滤**——是全 flush |
| `nonSpecInstReady` | `(seqnum)`（§1.3 L88） | `(rob_idx)`（`lsq_parent_cl.py:1044`，内部 `pending_non_spec_ready_rob_idx`，P2 rob_idx 键） |
| `translate_result` / DTLB 响应 | `dtlb_resp(tag, paddr, fault, miss)`（§1.6 L155） | `(tag, paddr, fault, l1_hit, l1_data)`（`:1083`）——`miss` 不再出现，改为 VIPT 的 `l1_hit` + 探测数据 |
| `insert_load` rdy | `state_lq_count[tid] < LQSize`（§1.1 L44） | `not s.pending_insert_load`（`:837-839`）——只保证"单槽 pending 缓冲不被覆盖"（BUGFIX 注释 828–836 记录了 dispatch_width>1 丢 insert 的历史 bug）。**满队列把关改由 `free_lq_entries` 状态输出 + 反向总线 `bc_free_lq_entries` 交给调用方**（`lsq_parent_cl.py:398-399, 2379-2461`；`iew_cl.py:1478-1504`） |

最后一项是"把关点换了位置"：行为结果等价（仍有背压），但约定不同——按 spec 写实现的 agent 会在 `rdy()` 里重复检查 count，而实际上这条路从未被执行。
**Fix**：改 spec 到实现，并显式写"（LSQ 端口的 `rdy()` 只序列化单槽 pending；容量把关在 Dispatch 侧，经 `free_*_entries`）"。

#### Q2-9 (Medium) 死代码：两份接口文件无任何使用者

`grep -n` 整个 `pymtl3/o3/`：

| File | Symbols | 外部使用者 | 判定 |
|------|---------|-----------|------|
| `interfaces/iew_lsq_ifc.py` | `DynInstLSQInsert` / `DynInstLSQExecute` / `IEWToLSQReq` / `LSQToIEWResp` | **0** | 死代码（gem5 风格 bundle，未接线上） |
| `interfaces/lsq_dtlb_ifc.py` | `LSQToDTLBReq`（DECISION 1 全 VM 上下文 16 字段）/ `DTLBToLSQResp` | **0** | 死代码（真实路径是位置参数 CallerIfcCL/CalleeIfcCL + dataclass bundle） |
| `interfaces/lsq_dcache_ifc.py` | `LoadToDCacheReq` / `StoreToDCacheReq` / `LoadDCacheResp` / `StoreDCacheResp` / `VAProbe*` | 有 | 保留 |

此外 `sq_store_cl.py:1157` 附近的实现注释自认："It was DEAD CODE in…"（单元测驱动的 violation-scan 测试残留）。
**Fix**：删除前两份文件（或加 `DEPRECATED` 头并注明"未接线，保留供未来 bundle 化迁移"，避免误用作参考）；清理自认的死路径。

#### Q2-10 (Low) `insert_load` refined 签名缺 `mem_size`，且**参数顺序**在第 6 位起发散

- Spec §1.1 L44：`(seqnum, tid, pc, strictly_ordered, is_atomic, **is_lr**, is_signed, is_data_prefetch, force_virt, dest_phys_reg, is_acquire, sq_idx, rob_idx, alloc_no, dispatch_slot, sre_id)`
- Code `lsq_parent_cl.py:755-782`：`(seqnum, tid, pc, strictly_ordered, is_atomic, **mem_size**, is_lr, is_data_prefetch, **dest_phys_reg**, is_signed, is_acquire, sq_idx, **force_virt**, rob_idx, alloc_no, dispatch_slot, sre_id)`

缺 `mem_size`（N2/ADR 0024 D6 的引入项），且从第 6 位起顺序不同 —— 只要有任何调用方按位置传参越过第 5 位就会静默错配。
**Fix**：spec 同步实现顺序；建议两边都迁到 keyword-only（`*, …`）以消除这类漂移的后果。

---

## 4. Q3 — 代码注释是否与 spec 和代码对齐？

### Q3-1 (High) 端口 `@export` 注释与实际调用负载**直接矛盾**

```python
# lq_core_cl.py:772-775
s.lsq_execute_resp = CallerIfcCL()  # @export  (seqnum, data, fault)
s.violation_signal = (
    CallerIfcCL()
)  # @export  (store_seqnum, load_seqnum)
```

实际 fire：

| Port | 真实负载 | Site |
|------|----------|------|
| `violation_signal` | `(vtid, violator_seqnum, violator_pc, violator_rob_idx, violator_sre_id)` —— **5 元组**，且是 load 侧 ident（恰好**等于** spec §1.4 L108 的 `(tid, load_seq, load_pc, load_rob_idx, load_sre_id)`） | `lq_core_cl.py:2473-2479`，以及 load-on-load 的 `:2037` |
| `lsq_execute_resp` | `LSQExecuteRespBundle` 单一 bundle 参数 | `:1766, 1850, 1929, 2847` |

即：**注释停留在引入 `rob_idx`/`sre_id`（P1/P7）之前**，且与代码矛盾，而代码本身与 spec 一致。这是本次唯一一处"注释把读者引向错误契约"的确凿项。
**Fix**：改注释到 `(tid, load_seq, load_pc, load_rob_idx, load_sre_id)` / `(LSQExecuteRespBundle)`。

### Q3-2 (Medium) 诊断期探针残留混在模型状态里

- `_BIT_PROBE` / `_C` / `_b_agechk_*` 计数器、`LSQ_AGE_CHECK`/`LRSC_DEBUG` env 门、`pop_blocked` 计数、`_b_agechk_violations`（`lq_core_cl.py:2439`）与 `DF_TRACE_P175` env print（2440–2451）—— 多处自带 "TEMPORARY probe (task 3d)" 字样。
- 它们与 spec 无任何对应关系；读代码的人无法区分"模型状态"与"ADR 0042 验证期残留"。
**Fix**：保留但要换形态——集中到一个 `_diag.py` mixin 或统一 `_PROBE_` 前缀 + 文件头一段"AUDIT INSTRUMENTATION，非模型状态"声明；或按项目惯例在 ADR 结项时删除。

### Q3-3 (Medium) 删除类注释 ↔ spec 反向

`lsq_parent_cl.py:390` 写 "ADR 0025: ro_inst_executed removed" —— 注释正确、**spec 没跟上**（§1.4 L107 仍现行）。同类还有实现各处的 "ADR 0028: fu_or_lsq_done_idx removed"（§1.10 正文仍在）。
**Fix**：见 Q1-3/Q2-3：注释保留，把 spec 改到与注释一致。

### Q3-4 (Low) 自认死代码的注释无人跟踪

`sq_store_cl.py:1157` 附近："unit-test-driven violation-scan testing. It was **DEAD CODE** in …" —— 注释承认，但既没删除也没登记。
**Fix**：删除，或在 by-issue 清单里登记（避免下次审计重复发现）。

### Q3-5 (Low) Design B / ADR 0041 注释**本身质量很高**，可作为 spec 补全的素材

反向值得记录：`lq_core_cl.py` `up_process` 顶部物化位推导、`up_once_violation_process` 的选择器 + shadow checker（含 `raise RuntimeError("Design B shadow-checker MISMATCH …")`）、`sq_store_cl.py` `up_once_oldest_unscanned_push` 的 ADR 0041 三规则、**都带有"为什么"级别的注释并与 §3.7/§3.10/§3.12 逐句对应**。补 spec 时应优先抄这批注释。唯一需在 spec 里说清的是"**shadow checker 只是诊断，永不参与功能决策**"（`violation_check` 注释 1061-1066 已说"seqnum 现在 DIAGNOSTIC ONLY"），以免读者把这个 `raise` 误当成功能契约的一部分。

---

## 5. Recommended Remediation Order

**P0 — spec 级错误条目（会导致 implement agent 写出根本不存在的接口）：**

1. **Q2-1 STA/STD** —— §1.2 增 ADR 0027 段并用 `execute_store_addr` / `execute_store_data` 替换统一 `execute_store`；同步 §1.11 L417 与 `LSQParentCL_SubBlock_Spec.md:218`。
2. **Q1-5 链接失效** —— 批量修 `../changes/o3_execute/` → `../superpowers/o3_execute/`（这是 Q1-4 的系统性成因，先修它才能正常追溯 ADR）。
3. **Q2-3 / Q1-3 `ro_inst_executed`** —— 删 §1.4 L107，改 L117 的 ADR 0024 注记为 "superseded by ADR 0025"。
4. **Q3-1 `@export` 注释** —— 改 `violation_signal` / `lsq_execute_resp` 两行与实际调用一致（纯注释改动，零风险，建议立即做）。
5. **Q1-1 LoadPorts** —— §7 与 §1.2 L78 改为 4。

**P1 — 形态/语义漂移（需要改 spec，可能触发 grill）：**

6. **Q2-5 / Q2-7 D-Cache 与完成接口 bundle 化** —— 重写 §1.5 / §1.4 的表为 idx 化 bundle 形态；删除 `failure_type` / `cache_blocked` / `_ports_free` 行。
7. **Q2-6 squash** —— swarm：改签名/`alloc_no` 键/hard-error/只对 in-flight load 补 `fu_real_complete`；**`SquashWidth` 需 architect 决策**（加宽度 = 改 cycle count 需重 gate；不加 = spec 注明理由）。
8. **Q2-4 缺失功能面** —— 优先补 **L1/L2 推测移位寄存器**（含 `fu_early_complete` / 力清 / VIPT `l1_hit` 回传）与 **`dependents_broadcast` 单周期容量**；两者都把性能假设写成契约，建议 grill 后录入。
9. **Q1-7 violation 时机** —— 三种口径统一到"TLB 响应时压入 → 同轮 load 侧选择 → sticky+ack fire"。
10. **Q1-2 SquashWidth** —— 与 7 一起决策。
11. **Q1-8 层级 sync policy** —— §1.11 加一段。

**P2 — 清理：**

12. **Q2-9 死代码** —— 删 `iew_lsq_ifc.py` / `lsq_dtlb_ifc.py`（或加 DEPRECATED 头）；清理 `sq_store_cl.py` 自认死路径。
13. **Q1-6 FORWARDING_LATENCY** —— 删参数，或改注为"未建模"。
14. **Q2-8 / Q2-10 剩余签名** —— `tlbi_inv(addr)`、`nonSpecInstReady(rob_idx)`、`translate_result(l1_hit/l1_data)`、`insert_load(mem_size)` + 顺序；并建议两边迁 keyword-only。
15. **Q3-2 探针清理** —— 集中到统一的 instrumentation 位置 + 文件头声明。

### 5.B Follow-ups explicitly out of this pass

- 四份**子块 spec 的逐节全文对照**（`LQCoreCL` / `SQStoreCL` / `StoreSetCL` / `DTLBProbeCL`）——本次只做到针对性抽样；抽样已显示 `LSQParentCL_SubBlock_Spec.md:218`、`SQStoreCL_SubBlock_Spec.md:363/368` 都有陈旧/顺带描述。
- **调用方一侧**接线交叉验证（IQ / WriteBack / Commit / IEW 对 `dtlb_resp` / `dcache_*_resp` / `execute_store_addr` 的实际调用参数）。
- 缺失功能面 landing 后，跑一次 cycle gate 确认**文档中约定的时序**（尤其 `SquashWidth` 决策）具备可测性。

---

## Appendix A — 复现命令（evidence index）

```bash
# Q1-4 / Q2-1: ADR 0027 在 LSQ 家族 spec 中的覆盖
grep -n "execute_store_addr|execute_store_data|STA/STD|ADR 0027" docs/block_spec_cl/
#   → 仅 SQStoreCL_SubBlock_Spec.md:363,368 两处顺带提及；LSQ_Block_Spec.md / LSQParentCL_SubBlock_Spec.md 零命中
#      （注意：LSQ_Block_Spec.md:211 命中的 "STA" 实为英文 "STAYS"）

# Q2-4: 实现有而顶层 spec 无
grep -n "is_squashed|dependents_broadcast|wb_done|executed_seen|fu_early_complete|spec_shift|l1_hit" \
      docs/block_spec_cl/LSQ_Block_Spec.md          # → No matches found
grep -n "fu_early_complete|shift register|speculation shift" docs/block_spec_cl/LSQ_Block_Spec.md   # → 零

# Q1-1 / Q1-2: 参数三处矛盾 + SquashWidth
grep -n "LoadPorts|SquashWidth|FORWARDING_LATENCY" docs/block_spec_cl/{LSQ_Block_Spec.md,LSQParentCL_SubBlock_Spec.md}
grep -n "SquashWidth|LoadPorts|DTLBPorts" pymtl3/o3/params.py

# Q2-6: 实现无 squash 宽度限制
grep -rn "squash_width|SquashWidth|cfg_squash" pymtl3/o3/
#   → 仅 commit_cl / free_list_cl / o3_control_cl / params.py；LSQ 三文件零命中

# Q2-9: 死接口（仅出现在定义文件自身）
grep -rn "IEWToLSQReq|LSQToIEWResp|DynInstLSQInsert|DynInstLSQExecute" pymtl3/o3/
grep -rn "LSQToDTLBReq|DTLBToLSQResp" pymtl3/o3/

# Q1-5: ADR / CONTEXT 引用已失效
#   docs/changes/** 不存在 ⇒ "../changes/o3_execute/..." 全部 404；实际位于 docs/superpowers/o3_execute/adr/

# Q1-6: FORWARDING_LATENCY 只有一个定义、零消费
grep -rn "FORWARDING_LATENCY" pymtl3/o3/

# Q2-8: 容量把关换了位置
grep -rn "free_lq_entries|free_sq_entries" pymtl3/o3/     # → LSQ state + backward bus (iew_cl.py:1478-1504)
```

### 关键行引用速查

| Claim | Location |
|-------|----------|
| 统一 `execute_store` removed（ADR 0027） | `lsq_parent_cl.py:677-683` |
| `execute_store_addr` / `execute_store_data` | `lsq_parent_cl.py:684-717` / `720-743` |
| `execute_load` 实现签名 | `lsq_parent_cl.py:634-640`（理由注释 620-632） |
| `insert_load` 签名 + `mem_size` + rdy BUGFIX | `lsq_parent_cl.py:754-839` |
| `insert_store` 签名（与 spec 逐参一致） | `lsq_parent_cl.py:848-871` |
| `ro_inst_executed` removed（ADR 0025） | `lsq_parent_cl.py:390`（另 1494 / 1701） |
| `tlbi_inv` / `non_spec_ready` / `translate_result` | `lsq_parent_cl.py:1025` / `1044` / `1083` |
| `dcache_load_resp` / `dcache_store_resp` / `snoop_inv` | `lsq_parent_cl.py:1118` / `1128-1140` / `1152` |
| squash walk（全分区、位置域、hard-error、补发条件） | `lsq_parent_cl.py:2026-2071` |
| `violation_signal` / `lsq_execute_resp` 过时 `@export` 注释 | `lq_core_cl.py:772-775` |
| `violation_check` 负载（含 `sq_alloc` / `canwb`） | `lq_core_cl.py:1067-1093` |
| `snoop_inv` 实现签名 | `lq_core_cl.py:1145-1154` |
| Design B violation fire（5 元组） | `lq_core_cl.py:2436-2479` |
| `LSQExecuteRespBundle` 字段表 | `fu_complete_ifc.py:331-392`（`create_load` 471-483） |
| SQ violation push 时机（Revision 7） | `sq_store_cl.py:1478-1484` |
| `sq_alloc` 写入（Design B age key） | `sq_store_cl.py:1502` |
| 自认死代码 | `sq_store_cl.py:1157-1160` |
| DTLB 端口=1 + 轮转 + 溢出队列 | `dtlb_probe_cl.py:54, 129, 197, 205, 385` |

---

## 6. Landing Status（2026-09-30）— 12 批次重构回填

审计后的 12 批次重构（spec 先行 → 参数树 → insert 多槽化 → STA/STD 拆分 → DTLB 多端口 →
dcache 多端口 → TSO 计数器 → 广播解耦 → issued 改名 → sc_released → 删除类 → 测试/回填）
于 2026-09-30 单日完成（Grill G1–G11 裁决 + 12 批实施）。本节把每条审计发现映射到落地批次。

| 发现 | 严重度 | 落地批次 | 状态 |
|------|--------|----------|------|
| Q1-1 LoadPorts 三处矛盾 | High | 批次 2 | ✅ LoadPorts=3 + storeAddrPorts=2 + storeDataPorts=2 + DcacheReadPorts/DcacheWritePorts 独立参数；§7 为 params.py 目标树的 declarative mirror（审计建议的 4 被 Grill 第八轮裁决 3 覆盖，NumFUs_Mem=3+2=5） |
| Q1-2 / Q2-6 SquashWidth + squash 语义漂移 | High/Med | 批次 1 | ✅ SquashWidth 从本 spec 移除（Commit-side、零 LSQ 消费者）；walk-all 单周期全量走查写入 §1.3/§5；alloc_no 键 + boundary_pos hard-error + fu_real_complete 收窄全数入文（L77/L891/L1231） |
| Q1-3 / Q2-3 ro_inst_executed 注记堆叠 | High | 批次 1 | ✅ L82/L100 revision 注记 "DELETED per ADR 0025 — completion arrival IS the executed signal" |
| Q1-4 / Q2-1 STA/STD spec 缺席 | High | 批次 1（spec）+ 批次 4（实现） | ✅ §1.2 ADR 0027 段 + 实现 `pending_exec_store_addr[storeAddrPorts]` / `pending_exec_store_data[storeDataPorts]` 双池拆分（ADDR/DATA 到达顺序无关） |
| Q1-5 ADR/CONTEXT 链接失效 | High | 批次 1 | ✅（范围内）LSQ 家族 spec 链接全部改指 `../superpowers/...`；**范围外残留**：其它 block spec（FUPool 27 / IQ 23 / IEW 16 / ReadOperand 15 / WriteBack 11 / O3_Execution 11 等）不在本审计范围，未动 |
| Q1-6 FORWARDING_LATENCY | Medium | 批次 11 | ✅ params.py 定义 + lq_core/sq_store 构造默认 + spec 文档全删（§7 L1231 removal note） |
| Q1-7 violation 时机三口径 | Medium | 批次 1 | ✅ 统一为 "store 拿到 PA（TLB 响应）时压入 `pending_violation_push` → 同轮 load 侧 age-key 选最老违例 → sticky+ack fire" |
| Q1-8 层级 sync policy | Low | 批次 1 | ✅ §1.11 增 "Spec layering & sync policy"（L225）：顶层 = 对外契约、子块 = 内部状态机、ADR 落地同批回填 |
| Q2-2 execute_load 签名漂移 | High | 批次 1 | ✅ §1.2 refined 行按实现改写 + "size/is_lr 属 insert-time" 字段归属声明 |
| Q2-4 实现有 spec 无 | High | 批次 1 + 批次 8 | ✅ L1/L2 推测移位寄存器、VIPT `l1_hit`/`l1_data`、`is_squashed` sticky、`wb_done`/`executed_seen`、完成 bundle 字段全数入文；`dependents_broadcast` 单周期容量 = `DependentBroadcastWidth=4` 独立参数（批次 8 落地，与 LoadPorts 解耦） |
| Q2-5 / Q2-7 D-Cache / 完成接口 bundle 化 | Medium | 批次 1 + 批次 6 | ✅ §1.5/§1.4 重写为 idx 化 bundle 字段表；`failure_type`/`cache_blocked`/`*_ports_free` 删除；`ResponseBufferDepth=3` 独立参数（不从 DcacheReadPorts 推导，用户裁定） |
| Q2-8 剩余签名漂移 | Medium | 批次 1 + 批次 12 收尾 | ✅ `tlbi_inv(tid,addr)` / `translate_result(l1_hit,l1_data)` / `insert_load(mem_size+顺序)` 批次 1 同步；`nonSpecInstReady` `(seqnum)`→`(rob_idx)`（P2 键）三处批次 12 补同步（L75/L274/L361） |
| Q2-9 死接口 + 死路径 | Medium | 批次 11 | ✅ `iew_lsq_ifc.py` + `dcache_port_arb_ifc.py` 删除；`lsq_dtlb_ifc.py` **保留**（ADR 0039 VM-context 字段参考，§1.8 明示 retained —— 覆盖审计建议）；sq_store `is_all_zeros` 死路径删除（零生产者 + 接线即 wedge write engine）；Q3-4 墓碑注释 7 行删除 |
| Q2-10 insert_load 顺序漂移 | Low | 批次 1 + 未采纳项 | ◐ spec 已按实现顺序同步（`mem_size` 第 6 位）；keyword-only 迁移**未采纳**（避免双侧大面积签名 churn，可后续单独批次） |
| Q3-1 @export 注释矛盾 | Medium | 批次 12 | ✅ lq_core_cl.py L777/L780：`lsq_execute_resp` → "(LSQExecuteRespBundle via create_load/create_store; Batch 11/G11: bare fault field DELETED)"；`violation_signal` → "(tid, seqnum, pc, rob_idx, sre_id)" |
| Q3-2 探针残留 | Medium | 未做 | ⬜ 维持 env 门控约定（PYO3_* 前缀、默认关）；集中式 instrumentation 留待后续（5.B） |
| Q3-3 删除类注释 ↔ spec 反向 | Medium | 批次 1 + 批次 11 | ✅ spec §1.8 删除清单与代码删除同批落地 |
| Q3-4 自认死代码注释 | Low | 批次 11 | ✅ sq_store_cl.py 墓碑注释 7 行删除 |
| Q3-5 注释质量（positive） | — | 批次 1 | ℹ️ Design B 注释已按审计建议作 spec 补全素材 |

### 6.A 超出审计范围的升级（Grill G1–G11 裁决，批次 2–10）

- 批次 3：insert 多槽化（parent 转发 idx 偏移 + 子块 `pending_insert_queue` 接收，修复"同周期第 2 次插入覆盖第 1 次"的 TIMEOUT 级缺陷）
- 批次 5：DTLB 多端口（`min(DTLBPorts, count)` 服务宽度 + LQ/SQ 独立 probe 组 + `translate_result` 扩槽；up_clear 不清队列的新 TRAP 记录在案）
- 批次 6：dcache load 多端口（DcacheReadPorts 端口预算门 + resp 批量 drain 提取为构造级函数）
- 批次 7：TSO per-tid `storesInFlight` 计数器（≤ DcacheWritePorts，W=1 退化等价）
- 批次 8：`DependentBroadcastWidth=4` 广播限速解耦（废除对 `cfg_load_ports` 的误借）
- 批次 9：`committed`→`issued` 改名（字段 + FSM 状态，spec "写引擎已接管"语义）
- 批次 10：`sc_released` 位 + `canWB` 单 setter（commit_stores）+ "squash ∩ (canWB ∪ sc_released) = ∅" 不变式 + 两条 env 门控 chkassert（PYO3_LSQ_SQCHK）

### 6.B 最终验收（批次 12，det=1 seed=42）

- 块测：SQStore **116**（基线 117−1 删测）/ LQCore **121** / LSQParent **266** / DTLBProbe **29** / IEW **112** / ReadOperand **48** 全绿
- ELF：rv64ui-v-and **15574 PASS**（all_squashes=171）/ rv64ua-p-lrsc **18353 PASS**（squash=113，sc_committed=1028）/ rv64ua-v-lrsc **40925 PASS**（squash=328，store_violation_squash=77）——与批次 6 基线逐一持平（删除类 + 注释类改动周期中性）
- git 累计（批次 1–12，未提交）：26 文件 +2425/−2778（含 2 个接口文件删除）

### 6.C 开放残留（交后续，不阻塞收官）

1. Q3-2 探针集中化（审计 5.B 原项；现约定 = PYO3_* env 门控、默认关）
2. keyword-only 签名迁移（审计建议，本轮未采纳）
3. 范围外 `../changes/` 链接修复（其它 block spec 共 17 文件）
4. 四份子块 spec 逐节全文对照（审计 5.B 原项；本轮仅针对性更新）
5. 调用方一侧接线交叉验证（审计 5.B 原项）
6. 全量测试交远程农场（本地只测目标测试 —— architect 决定）

### 6.D G10 裁决落地（2026-09-30，architect 裁决 G10-1..G10-7）

| 项 | 裁决 | 处置 |
|---|---|---|
| G10-1 ViolationSink 单槽 last-wins 丢更老 violation | A（立即修） | ✅ `iew_cl.py`：`pending_violation` 标量 → `pending_violation_queue` 无界 FIFO；`up_violation` 每周期 drain 一条**最老**（min load_seq，seqnum 全局单调）。IEW 目录 **112 passed**；ELF 三项 det=1 seed=42 周期逐位持平批次 11 基线（v-and 15574 / p-lrsc 18353 / v-lrsc 40925，squash 171/113/328）——队列化周期中性 |
| G10-2 IQ 能否总接收 fu_real_complete | 重查 | ✅ 无缺陷：MemIQ `_fu_real_complete_method` 无状态按条目（`state_entries[idx]`+幂等守卫）+ `pending_fu_real_completes` 数组/count 缓冲（R20 rdy 完备）；同周期多次调用构造上安全。零改动 |
| G10-3 "只静默丢性能"表述质疑 | 质询成立 → **fix**（第二波裁决） | ✅ `sq_store_cl.py::up_once_writeback_stores` 重构：外层 `for tid` → `while`（发射后留在同 tid）；两条发射路径 `break # TSO` → `continue`（按程序序续占余下写端口）；12 条 skip/retry 路径 `tid += 1`（保留每 tid 每周期一个 skip-step 语义）；运行计数器 `state_` 基 → `next_` 基（同周期多发射记账）。W=1 且 MT=1 发射路径逐位等价（全局上限即刻 break）；MT>1 时 per-tid 跳过 = 批次 7 有意的跨线程并发放宽（§6.F n1）。验证：SQStore **119 passed**（116 存量 + 3 新增 wwide 测）+ ELF v-and/p-lrsc det=1 逐位持平（详见 §6.E） |
| G10-4 双 frag miss-recovery 全景 | 全景 → **add test**（第二波裁决） | ✅ 新增 `LQCore/test_lq_core_cl_g10_frag.py` **6 passed**：dcache 侧同周期双 frag merge 3 测（frag0/frag1 两序 staging → 单 pass 批 drain 合并；data/恰好 1 次 lsq_execute_resp+fu_real_complete+sb_setReg；fault 版 fault_code=7 且 frag0 优先）+ DTLB 侧 peer-frag 3 测（首调用必 pending → peer 升级 ok/fault_complete(5)、FSM waiting_split_resp、双 dcache_load_pa_req）。**附带模型级发现**：standalone `cfg_ResponseBufferDepth` 默认 =1 而真实核心 =3（params.py:112）；depth=1 时同周期第二 push 违反 R20 rdy 契约且更老 frag 被静默覆盖 → 测试以 depth=3 构建并注明（详见 §6.E） |
| G10-5 lsq_dtlb_ifc.py 删除范围 | 澄清 → **接口考证答复**（第二波裁决） | ✅ **DTLB→LSQ 真实响应接口 = `s.dtlb_resp` CallerIfcCL**（`lsq_parent_cl.py:1106` 定义并 `//= s.dtlb_probe.dtlb_resp`；`dtlb_probe_cl.py:182` CalleeIfcCL rdy=True）。TB 以位置参数 `(tag, paddr, fault_info, miss)` 直发。`DTLBToLSQResp` dataclass 原未接线 = 文档形状（字段与真实签名不一致）→ 同日第三步**接线复用**（见 §6.E 同日追加）；`LSQToDTLBReq` 有 TB 消费者须保留（详见 §6.E） |
| G10-6 WB FUPool-fallback 静默 | A（门控） | ✅ `write_back_cl.py`：`PYO3_LSQ_WBCHK`（strict=raise，否则计数+打印）守卫 fallback else 分支；WriteBack 89 passed |
| G10-7 本地全扫 | A | ✅ 31 套终态基线：29 绿 + Testbench 115 passed + PhysRegFile 27 passed（批次 2 改断言后首验）+ BAC/BPredUnit 空收集（内容在 V2 目录，绿）；顺带修复 FUPool 陈旧断言（`cfg_num_fus_mem==2`→5、lat `[1,1]`→`[1]*5`）→ 51 passed |

git 终态（第一波）：**29 文件 +2524/−2818**。第二波（G10-3 修复 + G10-4 测试回填）累计 **29 文件 +2587/−2831**；G10-5 第三步（响应接口对称化 + 死 import 清除，2026-10-01）后累计 **30 文件（src/cpu/pyo3 范围）+3293/−3121** + 2 个新测试文件（untracked，见 §6.E；review m5 口径更正：此前 31 文件把 .workbuddy 工作日志误计入）。第一波开放项 G10-3/G10-4/G10-5 已全部落地。


### 6.E 第二波裁决落地（2026-09-30 晚，architect：G10-2 agree / G10-3 fix / G10-4 add test / G10-5 考证答复）

- **G10-2**：维持无缺陷结论，零改动。
- **G10-3（DcacheWritePorts>1 时每 tid 可占满全部写端口）**：`sq_store_cl.py` `up_once_writeback_stores`
  重构 —
  - 外层 `for tid in range(s.cfg_max_threads)` → `while tid < s.cfg_max_threads`；
  - 两条发射路径（split bypass / normal）`break # TSO: one store per cycle globally` → `continue`：留在
    同 tid，已推进的 `storeWBIt` 把下一条更年轻的 store 提交给剩余端口（程序序保持；全局 W 上限与 per-tid
    in-flight cap 在循环顶重查）；
  - 12 条 skip/retry 路径显式 `tid += 1`（保留"每 tid 每周期一个 skip-step"公平性语义）；
  - 运行计数器（`storesInFlight`/`storeWBIt`/`storesToWB`/Batch-7 全局记账 `_global_issued`）全部改
    `next_` 基链式更新 — 同周期多发射下 `state_`-1 会被第二条发射覆盖；
  - W=1 且 MT=1 等价性：发射后全局上限即刻 break，路径与原实现逐位一致（SQStore 116 存量回归全绿 + ELF
    v-and 15574 / p-lrsc 18353 逐位持平）；MT>1 的跨线程 in-flight 并发为批次 7 有意放宽（§6.F n1）。
- **G10-4（LSQ 模块级测试）**：`o3-block-tests/LQCore/test_lq_core_cl_g10_frag.py`（6 tests）+
  `o3-block-tests/SQStore/test_sq_store_cl_g10_wwide.py`（3 tests），全部通过。
  - 模型级发现：standalone `cfg_ResponseBufferDepth` 默认 =1 而真实核心 =3（`params.py:112`）。depth=1 时
    同周期第二次 `dcache_resp` push 违反 R20 rdy 契约（`state_count + occupied <= depth`），两 push 合拢进
    slot 0、更老 frag 被静默覆盖 — 新测试一律以 depth=3 构建（真实核心值）并在 docstring 记录该契约发现。
  - dcache 侧 3 测：同周期两条 resp 回测 staging，后续单 tick 批 drain 完成两 frag merge（frag0 先 / frag1
    先两序），断言 merged data、恰好 1 次 `lsq_execute_resp`+`fu_real_complete`+`sb_setReg`、fault 版
    `fault_code==7` 且 frag0 优先。
  - DTLB 侧 3 测（peer-frag）：同周期第二次 `set_phys_addr` 扫 `pending_set_phys_addrs` 把首调用的
    "pending" 升级为 "ok"/"fault_complete"（fault=5），FSM → `waiting_split_resp`，两 frag 各发一次
    `dcache_load_pa_req`。
  - SQStore 侧 3 测：W=2 单线程 commit tick 双发 [0,1]；双线程（max_threads=2, sq_size=64）释放端口后单
    tick 双 tid 同发 [0, per_thread]（旧 `break` 全局上限会饿死 tid1）；in-flight cap（==W）对第三条拒发。
    测试 spy 必须装在 `commit_stores` 之前（tick = [update_once, update_ff]，commit 应用与 WB 发射在同一
    once 相）；D-Cache rdy stub 模式 = 直接替换属性 `dut.dcache_store_pa_req.rdy = lambda: ...`
    （`.rdy.method = ...` 在该接口封装下不生效）。
- **G10-5（DTLB→LSQ 响应接口考证答复）**：真实接口 = **`s.dtlb_resp` CallerIfcCL**（`lsq_parent_cl.py:1106`
  定义并 `//= s.dtlb_probe.dtlb_resp`，DTLBProbeCL 侧 CalleeIfcCL rdy=True 常真）。TB
  （`o3_core_bare_metal_tb_cl.py:113-158`）以位置参数 `(tag, paddr, fault_info, miss)` 直发，请求侧消费
  `LSQToDTLBReq`（17 字段翻译上下文，ADR 0039 payload 载体）。`DTLBToLSQResp` dataclass 从未接线（全树零
  消费者），字段形状与真实调用签名不一致，属可删文档残影；`LSQToDTLBReq` 有真实消费者须保留。遗留决定：删
  `DTLBToLSQResp` + 清 5 个死 import 待单批执行。（→ 已由下方 2026-10-01 同日追加执行，方向改为接线复用）
- **G10-5 同日追加（architect 指令：响应接口对称化 + 死 import 清除，2026-10-01）**：`DTLBToLSQResp` 由"可删"改为**接线复用** —
  - TB 响应路径（`o3_core_bare_metal_tb_cl.py::up_tlb_resp`）与请求方向对称地构造 `DTLBToLSQResp` 作为 payload-shape 载体（"dataclass documents/structures the payload, actual call is positional"，与 `LSQToDTLBReq` docstring 同款约定），调用点解包为 4 位置参数 `(tag, paddr, fault_info, miss)`，**物理签名零改动**；`_tlb_resp_fifo` 条目由 4 元组改为整个 dataclass；
  - `DTLBToLSQResp` 补 `dtlb_resp_tag` 字段（镜像 `dtlb_req_tag`；原形状缺 tag，无法完整表达一个响应）+ `to_dict`/`from_dict` 同步 + docstring 更新；
  - **同批清除 6 个死 import**（`List`、`O3Params as P`、`PhysRegId`、`RegId`、`VMContext`、`_u48`）—— 更正此前"5 个"计数（漏了 `O3Params as P`）；保留 `dataclass`/`field`/`Any`/`Dict`/`FaultInfo`/`_u64`；
  - 验证：smoke（构造/序列化/roundtrip/默认值）+ Testbench **115 passed**（1 xfailed 既有）/LSQParent **266 passed** / DTLBProbe **29 passed**（三目录分跑；合并跑触发已知 conftest 抢注collection error，非本次引入）+ ELF v-and det=1 seed=42 **15574 PASS 逐位持平**（all_squashes=171 不变）—— 重构零行为变化确认。

- **验证终态**：SQStore **119 passed**（116+3）/ LQCore G10 frag **6 passed** / IEW **112 passed**；ELF
  det=1 seed=42：v-and 15574 / p-lrsc 18353 / v-lrsc 40925 全 PASS 逐位持平（G10-3 修复 W=1 等价）。git：
  29 文件 +2587/−2831 + 2 新测试文件（untracked）。

### 6.F 第 13 批：review 响应落地（2026-10-01，review_2026-10-01-lsq-audit-full.md，结论 APPROVE）

独立 reviewer 全量审计（基线 b874293a19，30 文件 diff 双向核对 + 探索性 PYO3_LSQ_SQCHK=1 运行）findings
逐条裁决与处置：

| Finding | 裁决 | 处置 |
|---|---|---|
| M1 SQCHK 断言①（"commit walk 不见 SC"）过强，SQCHK=1 误报 3 测 | ✅ 有效（作者复现：SQCHK=1 下 SQStore TestFenceOrdering + IEW E2E×2 同一断言 sq_store_cl.py 触发） | 断言①删除，保留 walk 内 `if not is_sc` 行为守卫（真正的块级不变量 = walk 从不授予 SC canWB，由守卫直接实现）；注释改写为文档化事实；SQStoreCL spec §1.6 括注同步。**reviewer 的两个替代修法均不成立**：弱化为 `not (is_sc and canWB)` 在断言位置恒真（canWB 已被 walk 前置条件过滤）；`sc_released` 豁免仍会被"commit 先于 release"的合法单元场景（TestFenceOrdering）误报 |
| m1 SQStoreCL spec 字段表残留 is_all_zeros | ✅ 有效 | L124 字段表删除 |
| m2 params DTLBPorts 注释陈旧（"still serves 1/cycle"） | ✅ 有效 | 注释更新为 Batch 5 min(ports, count) 服务宽度 |
| m3 CompletionWidth_Mem = NumFUs_Mem 未声明且与 FUPool spec min() 公式发散 | ✅ 有效（非功能，零消费者，advisory） | 本表即为补声明；代码保留（"issue width == AGU count (LSQ refactor)" 为有意口径）；与 FUPool spec 的公式对齐属范围外（§6.C），交后续 |
| m4 G10-1 队列化无多条目测试 | ✅ 有效 | 新增 `test_violation_queue_multi_entry_oldest_first`（IEW）：双条目乱序入队 → 首 tick drain 最老(17)、次 tick 剩余(42)、逐周期一条不丢 |
| n1 "W=1 退化等价"措辞 | ✅ 有效 | §6.D/§6.E 措辞改为 "W=1 且 MT=1 逐位等价"；MT>1 跨线程 in-flight 并发 = 批次 7 有意语义 |
| n2 split 记账 1 逻辑槽/2 物理请求 | ✅ 有效（基线既有） | 记录在案；TB dcache 无界吸收下安全，接入按端口建模的真实 cache 时需重核（遗留） |
| n3 wwide spy 未断言 paddr | ✅ 有效 | 3 测补 paddr 路由断言（双线程为 idx→paddr 映射断言） |
| m5（§2.2）git 计数 31 vs 30 | ✅ 有效（口径混入 .workbuddy 日志） | 更正为 30 文件（src/cpu/pyo3 范围）+3293/−3121 |

验证（第 13 批后）：默认关 SQStore 119 / IEW 113（112 + m4 新测）/ wwide 3（含 paddr 断言）；
**SQCHK=1 下 SQStore / IEW / LSQParent 全绿**（M1 修复后断言零误报）；ELF v-and det=1 seed=42
15574 逐位持平（修复均在 env 门控内或注释/测试侧，默认关零影响）。
