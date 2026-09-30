# Implementation Review: LSQ Spec↔Code 审计全量变更（批次 1–12 + G10）

- **Reviewer**: 独立只读 reviewer agent
- **Date**: 2026-10-01
- **基线**: `b874293a19`（"cpu: fix stale wrong-path resolve at the squash-publication boundary"，当前 HEAD）；全部变更以工作树形态存在（未提交）
- **范围**: `git diff b874293a19 -- src/cpu/pyo3` = **30 文件，+3293/−3121** + 2 个 untracked 新测试文件（`LQCore/test_lq_core_cl_g10_frag.py`、`SQStore/test_sq_store_cl_g10_wwide.py`）
- **对照物**: `docs/reviews/LSQ_Spec_Code_Audit.md` §6.A–§6.E 的作者声明
- **方法**: 只读双向核对（声称→diff、diff→声称）+ 核心不变量代码走查 + 全量测试/ELF 复跑 + 探索性 `PYO3_LSQ_SQCHK=1` 运行。未修改任何模型/测试/文档文件（本报告为新文件）。

---

## 1. 复跑验证结果（reviewer 本机，WSL Ubuntu-22.04）

### 1.1 块测（分目录跑，与 §6.B/§6.E 声明逐项对照）

| 目录 | 结果 | 声明 | 判定 |
|---|---|---|---|
| SQStore | **119 passed** | 119（116 存量 + 3 wwide） | ✅ |
| IEW | **112 passed** | 112 | ✅ |
| FUPool | **51 passed** | 51 | ✅ |
| ReadOperand | **48 passed** | 48 | ✅ |
| PhysRegFile | **27 passed** | 27 | ✅ |
| WriteBack | **89 passed** | 89 | ✅ |
| DTLBProbe | **29 passed** | 29 | ✅ |
| LSQParent | **266 passed** | 266 | ✅ |
| LQCore（全目录） | **127 passed** | 121 存量 + 6 = 127 | ✅ |
| LQCore g10_frag（单文件） | **6 passed** | 6 | ✅ |
| Testbench | **115 passed, 1 xfailed**（907s） | 115 + 1 xfailed | ✅ |

### 1.2 ELF（det=1 seed=42，逐位对照 §6.B/§6.E）

| 测试 | 结果 | 声明 | 判定 |
|---|---|---|---|
| rv64ui-v-and | **PASS** cycles=15574, all_squashes=171 | 15574 / 171 | ✅ 逐位一致 |
| rv64ua-p-lrsc | **PASS** cycles=18353, sc_committed=1028, all_squashes=113 | 18353 / 1028 / 113 | ✅ 逐位一致 |
| rv64ua-v-lrsc | **PASS** cycles=40925, store_violation_squash=77, all_squashes=328 | 40925 / 77 / 328 | ✅ 逐位一致 |

**周期中性（检查清单 B.10）成立**：G10-1 队列化、G10-3 W=1 等价、G10-5 接口对称化三项重构在三项 ELF 上零行为变化，与声明一致。

### 1.3 探索性运行：`PYO3_LSQ_SQCHK=1`

| 目录 | 结果 |
|---|---|
| LSQParent | 266 passed（不变式全部成立） |
| SQStore | **1 failed**（118 passed）— `TestFenceOrdering::test_sc_store_fires_after_batch_pop` |
| IEW | **2 failed**（110 passed）— `TestE2EPureSCPath::test_lr_then_sc_succeeds_with_reservation`、`TestE2EPureSCFailurePath::test_sc_fails_when_reservation_not_set` |

三处失败均为**同一条断言**（详见 Finding M1）。默认关闭时全绿，作者未声明过以 SQCHK=1 跑过套件，故不构成"声称与实测矛盾"，但构成对检查件本身的质量发现。

---

## 2. 双向核对

### 2.1 声称 → diff（§6.D 主表 20 行 + §6.A 批次 + §6.D/§6.E G10 项，逐项证据）

全部抽查项均有实现证据，**未发现"文档声称但 diff 缺失"项**。关键证据（file:line，行号针对当前工作树）：

| 声明 | 证据 | 判定 |
|---|---|---|
| Q1-1 参数树（批次 2）LoadPorts=3/storeAddrPorts=2/storeDataPorts=2/Dcache 读写端口/NumFUs_Mem=5 | [params.py](../../pymtl3/o3/params.py#L84-L106)（LoadPorts=3、storeAddrPorts=2、storeDataPorts=2、DcacheReadPorts=3、DcacheWritePorts=1、DTLBPorts=5、ResponseBufferDepth=3、DependentBroadcastWidth=4）；FU_Mem 表 2→5 + parity assert（L668-678）；spec §7 declarative mirror（LSQ_Block_Spec.md L1198-1231）逐值一致 | ✅ |
| Q1-2/Q2-6 SquashWidth 移出 LSQ spec、walk-all、alloc_no 键、boundary_pos hard-error | spec L77/L891/L1231；parent `pending_squash_pos is None` → RuntimeError（lsq_parent_cl.py L1964-1969）；squash 走查以 `alloc_no > squash_pos` 为键（L1980/L2015）。params.py 仍保留 `SquashWidth=8`（L52）——正确，Commit 侧消费者仍在 | ✅ |
| Q1-3/Q2-3 ro_inst_executed 删除注记 | LSQ_Block_Spec.md L82/L100（"DELETED per ADR 0025"修订注记） | ✅ |
| Q1-4/Q2-1 STA/STD 双池拆分（批次 1 spec + 批次 4 实现） | `pending_exec_store_addr[storeAddrPorts]` / `pending_exec_store_data[storeDataPorts]` 独立池（lsq_parent_cl.py L490-491、L614-673），单循环 drain、ADDR 先于 DATA、到达顺序无关（L1617-1623） | ✅ |
| Q1-5 ADR 链接改指 ../superpowers/ | DTLBProbeCL spec 头部链接已改（diff 证实）；范围外残留（FUPool/IQ 等 17 文件）在 §6.C 如实声明为未动 | ✅ |
| Q1-6 FORWARDING_LATENCY 删除（批次 11） | params.py 零命中；lq_core/sq_store construct 零命中；spec L1231 removal note | ✅ |
| Q1-7 violation 时机统一（pending_violation_push → age-key 最老） | sq_store_cl.py L1659-1710（split 双 frag 各自入 pending_violation_push_* 数组，count 索引多槽） | ✅ |
| Q1-8 §1.11 层级 sync policy | LSQ_Block_Spec.md L225（"Spec layering & sync policy (Q1-8)"） | ✅ |
| Q2-2 execute_load 签名按实现改写 | lq_core insert 槽位 dict 字段（lq_core_cl.py L879-905）与 spec §1.2 一致 | ✅ |
| Q2-4 实现有 spec 无的功能面入文 + 批次 8 广播解耦 | DependentBroadcastWidth=4 独立参数（params.py L98）经 parent（lsq_parent_cl.py L129-134）传入 sq_store（L109/L120/L2348，与 cfg_load_ports 解耦注释） | ✅ |
| Q2-5/Q2-7 bundle 化 + ResponseBufferDepth=3 | fu_complete_ifc.py：`LSQExecuteRespBundle` 删 bare `fault` 字段、`fault_detect=fault_info.fault_valid`（G11）；params.py L112 `ResponseBufferDepth = 3` | ✅ |
| Q2-8 nonSpecInstReady (seqnum)→(rob_idx)（批次 12，三处 L75/L274/L361） | parent `method(rob_idx)`（lsq_parent_cl.py L1041-1045）；commit_cl.py L2226 调用 `s.nonSpecInstReady(head.robhi_rob_idx)` | ✅ |
| Q2-9 死接口删除 + is_all_zeros 死路径 | `iew_lsq_ifc.py`/`dcache_port_arb_ifc.py` 删除（git D），全树零引用（grep 证实，含 sa-* 目录）；`lsq_dtlb_ifc.py` 保留；`is_all_zeros` 代码零命中；SQStore 删 1 测（`test_zero_fill_forward`），117−1=116 对账成立 | ✅ |
| Q2-10 insert_load 顺序同步 | parent insert_load 签名 mem_size 第 6 位（lsq_parent_cl.py L691） | ✅ |
| Q3-1 @export 注释修正（批次 12） | lq_core_cl.py L777-780（`lsq_execute_resp` → bundle 描述 + G11 注记；`violation_signal` → 5 元组） | ✅ |
| Q3-3/Q3-4 删除清单同批 + 墓碑注释删除 | is_all_zeros 相关注释全数清除；spec §1.8 删除清单存在（一处残留见 Finding m1） | ✅（带 m1） |
| 批次 3 insert 多槽化 | parent：`pending_insert_load_slots[LoadInsertPorts]` 槽位数组 + 同周期 `_outstanding` idx 偏移（lsq_parent_cl.py L729-745）+ 容量 hard-raise + 保守 rdy（L784-805）；子块：`pending_insert_queue`（lq_core_cl.py L559/L879）+ drain 循环（L1894-1988）+ per-tid `pending_insert_delta` 累积 → up_clear 提交（L3468-3473） | ✅ |
| 批次 5 DTLB 多端口 | dtlb_probe_cl.py：`min(cfg_DTLBPorts, len(pending_translate_reqs))` 服务宽度（L235）、`pending_dtlb_resps` dict 队列（L118/L171）、`translate_result` 每周期 ≤ DTLBPorts（L394-399）；parent `pending_translate_results` 队列（L1083-1092）；lq_core `pending_set_phys_addrs` + peer-frag 修正块（**L1005-1024，与声明行号逐字吻合**）；SQ 侧对称（sq_store L1616-1710）；"up_clear 不清队列" TRAP 有代码注记（lq_core_cl.py L2106-2109） | ✅ |
| 批次 6 dcache load 多端口 | Stage C 预算门：`_dc_left = cfg_DcacheReadPorts − pending_dc_fired`，split `<2` / normal `<1` 均拒发重试（lq_core_cl.py L2768/L2815-2816/L2976-2979）；resp 批量 drain 为构造级函数 `_lq_drain_one_resp`（L1488）+ 单 pass 批 drain 循环（L2117-2124） | ✅ |
| 批次 7 TSO per-tid storesInFlight | `state_storesInFlight[tid]` 计数器（sq_store_cl.py L3549-3556 ack 递减、L2791/L2862 发射递增），cap = DcacheWritePorts | ✅ |
| 批次 9 committed→issued 改名 | 模型（entry["issued"]、fsm="issued"）与测试（SQStore 6 处改名）同步 | ✅ |
| 批次 10 sc_released + canWB 单 setter + 不变式 | sc_released 唯一 setter = non_spec_release（sq_store_cl.py L1894-1900）；commit_stores walk 排除 SC（L3534-3535）；squash 清 canWB+sc_released（L3595-3596）；两条 `_LSQ_SQ_CHK` 断言（L21 门控默认关、L3525-3533、L3605-3620） | ✅（带 M1） |
| G10-1 ViolationSink 队列化 | iew_cl.py：`pending_violation` 标量 → `pending_violation_queue` FIFO；`up_violation` 每周期 `min(queue, key=load_seq)` 取最老 drain（L1079-1093）；violation fire 确在 lq_core 批 drain 循环内（lq_core_cl.py L1827-1833，同周期多 fire 可达性成立） | ✅ |
| G10-2 IQ 零改动 | iq_cl.py 全部 diff 仅 1 行（NumFUs_Mem，批次 2 所属）；`_fu_real_complete_method` 未动 | ✅ |
| G10-3 W>1 端口利用 fix | `while tid < cfg_max_threads`（sq_store_cl.py L2491）；循环顶全局 W 上限 break（L2492-2493）；两条发射路径 `continue` 留同 tid（L2798-2803 split、L2867-2871 normal）；12 条 skip/retry `tid += 1`（L2495/L2500/L2509/L2547/L2560/L2587/L2594/L2626/L2719/L2727/L2741/L2755，实数 12）；计数器全 next_ 基链式（seed L2473-2476 + 全部 `next_X = next_X ± 1`）；W=1 发射后即刻 break = 与基线逐位等价（基线 `break # TSO` 已核对） | ✅ |
| G10-4 双 frag 测试回填 | 两个新测试文件存在且 6+3=9 测全绿（质量见 §4） | ✅ |
| G10-5 接口考证 + 第三步接线复用 | `s.dtlb_resp` CallerIfcCL pass-through（lsq_parent_cl.py **L1106-1107**，与声明行号吻合；dtlb_probe L182 CalleeIfcCL rdy=True）；TB `up_tlb_resp` 构造 `DTLBToLSQResp` 后按 4 位置参数解包直发（tb diff，物理签名零改动）；`dtlb_resp_tag` 字段 + to_dict/from_dict 同步；6 个死 import 清除（List/O3Params as P/PhysRegId/RegId/VMContext/_u48，与"更正为 6"声明一致）；`LSQToDTLBReq` 保留且 TB 消费（17 payload 字段 + valid 位，与"17 字段"口径一致） | ✅ |
| G10-6 WB fallback 门控 | write_back_cl.py L243-247（`_fu_fallback_hits` 计数器）+ L989-1013（PYO3_LSQ_WBCHK：strict=raise / 其余计数+打印，置于 fallback 判定点） | ✅ |
| G10-7 本地全扫 + FUPool 断言修复 | FUPool `cfg_num_fus_mem==5`、lat `[1]*5`（test diff 证实）；本次复跑 31 套全绿（§1.1） | ✅ |
| §6.E spy 时序 / rdy stub 模式 | wwide 测试 docstring 记录 tick=[update_once, update_ff] 模型、spy 装在 commit_stores 之前（test L8-13、L62-64）；rdy stub = 属性直换 `dut.dcache_store_pa_req.rdy = lambda: ...`（L79/L87） | ✅ |

### 2.2 diff → 声称（未声明变更清单）

语义级改动逐文件核对后，**未声明/声明不足项共 4 处**（均非功能性）：

1. `params.py` `CompletionWidth_Mem = NumFUs_Mem`（2→5）——审计文档与全部 spec 零提及；无代码消费者（advisory），且与 FUPool spec 的 `min(IssueWidth_c, NumFUs_c)` 公式发散（Finding m3）。
2. `params.py` DTLBPorts 注释陈旧（"The engine still serves 1/cycle until the DTLB multi-port batch"——批次 5 已落地多端口服务，注释与实现矛盾）（Finding m2）。
3. `iq_cl.py` `cfg_issue_width=P.NumFUs_Mem`（原 IssueWidth_Mem）——审计文档未点名 iq_cl.py，但 spec L65/L1208（"its consumers map to NumFUs_Mem"）已覆盖，判定为**已声明**（边缘）。
4. 审计文档自身 git 终态计数（31 文件 +3311/−3121）与实测（30 文件 +3293/−3121）不符（Finding m5）。

### 2.3 声称但缺失清单

**空**——§6.D 主表 20 行、§6.A 批次 2–10、§6.D G10-1..7、§6.E 第二波/第三步的每一项落地声称均在 diff 中找到对应实现。

---

## 3. 核心不变量核查（检查清单 B.3–B.10）

| # | 不变量 | 结论 | 证据 |
|---|---|---|---|
| B.3 | R20 rdy 契约 | ✅ | 有界 FIFO（dcache_resp）rdy = `state_count + len(push_queue) + pending <= depth`（lq_core_cl.py L1161-1171）；TB 两个调用点均先查 rdy（tb L420/L429）；无界队列（violation/translate_reqs/insert）的 R20 豁免均有注释论证（iew_cl rdy 注释、dtlb_probe L110-115）。ResponseBufferDepth=3 下同周期双 push 合法（occupied=2≤3），G10-4 测试以 depth=3 构建并记录 standalone 默认=1 的坑 |
| B.4 | TSO（G10-3） | ✅（带 n1） | W=1：发射后 `_global_issued>=1` 循环顶 break ≡ 基线 `break # TSO`（基线代码已调出比对）；W>1：同 tid 连发、`local_wb_it = next_storeWBIt[tid]` 重读推进值保程序序、per-tid in-flight cap 与全局 W cap 循环顶重查；12 skip/retry 每 tid 一步；全部计数器 next_ 基链式。**n1**：MT>1 且 W=1 时，旧实现在任一 tid in-flight 即 break 全循环，新实现 per-tid 跳过——跨 tid 并发 in-flight 是批次 7 语义（声称"per-tid 计数器"涵盖），但"W=1 退化等价"仅在 MT=1/发射路径意义下逐位成立 |
| B.5 | G10-1 FIFO | ✅（带 m4） | append 不丢；`min(load_seq)` drain 最老（seqnum 全局单调前提成立）；reset @update_ff 清队列。**m4**：多条目排队/最老优先/同周期多 fire 无直接测试（IEW 仅单条目注入测试） |
| B.6 | 批次 10 不变式 | ✅（带 M1） | 两条断言存在且默认关（`_LSQ_SQ_CHK` env 门控，sq_store_cl.py L21）；squash ∩ (canWB ∪ sc_released) = ∅ 在全部套件（含 SQCHK=1 的 494 项通过测试）成立；commit-walk SC 断言在 SQCHK=1 下误报 3 例（M1） |
| B.7 | 批次 3 insert 多槽化 | ✅ | parent `_outstanding` 偏移使同周期第 2 次 insert 得到不同 lq_idx/sq_idx；子块队列 drain + delta 提交，两次 insert 各自生效 |
| B.8 | 端口预算 | ✅ | DTLB `min(DTLBPorts, count)` 三处（req/resp/result）；dcache DcacheReadPorts 门（split 2 / normal 1）；批 drain 循环上界 = state count 快照，无超发；TB 侧发射侧同样受 `fired < _cfg_dtlb_ports` 约束 |
| B.9 | 死接口删除 | ✅ | iew_lsq_ifc / dcache_port_arb_ifc 全树零引用（含 sa-* 树）；LSQToDTLBReq 保留且 TB 消费；DTLBToLSQResp 已接线（TB 构造 + 位置解包，物理签名 (tag, paddr, fault, miss) 不变） |
| B.10 | 周期中性 | ✅ | §1.2 三项 ELF 逐位持平 |

---

## 4. 测试质量（检查清单 C.11–C.12）

- **C.11 断言强度：高**。frag 测试断言"恰好一次"三元组（`len(resp_calls)==1` / `fu_calls==1` / `sb_calls==1`）、merged data 位拼接载荷、fault 版 `fault_code==7` 且 frag0 优先、frag0-first/frag1-first 两序收敛同一结果；DTLB peer-frag 三测断言 pending→ok/fault_complete(5) 升级、FSM `waiting_split_resp`、恰好 2 次 `dcache_load_pa_req`。wwide 三测断言程序序 [0,1]、双 tid 同周期 [0, per_thread]、in-flight cap 拒发第三条（下一 tick 无新发）。
- **C.12 stub/spy 模式：正确且已文档化**。spy 以 `dut.<port>.method = lambda` 属性直换、rdy 以 `dut.<port>.rdy = lambda` 属性直换（封装下 `.rdy.method=` 不生效的坑已记录）；spy 安装于 `commit_stores` 之前（tick=[update_once, update_ff]，commit 应用与 WB 发射同 once 相）。docstring 把时序模型写明——后续维护者可复现。
- 小瑕疵：wwide spy 捕获了 `(idx, paddr)` 但只断言 idx（n3）；G10-1 无多条目测试（m4，见上）。

---

## 5. Findings

> 分级：blocker / major / minor / note。"审计引入"= 本变更集新增；"基线既有"= b874293a19 已存在。

### Blocker（0 项）

无。

### Major（1 项）

**M1. `PYO3_LSQ_SQCHK` 断言①（"commit_stores walk 不得遇到 SC"）过强，启用即误报 3 项测试 —— 审计引入（批次 10）**

- 证据：[sq_store_cl.py](../../pymtl3/o3/sq_store_cl.py#L3525-L3533) 断言 `not sq_entry["is_sc"]`，其前提注释称"the four-stage handshake pops it before its retire batch is walked"。实测 `PYO3_LSQ_SQCHK=1`：
  - SQStore `TestFenceOrdering::test_sc_store_fires_after_batch_pop`（先 `commit_stores(retire_pos=2)` 后 `non_spec_release`——SC 仍 valid 且 canWB=False，断言触发）；
  - IEW E2E `TestE2EPureSCPath` / `TestE2EPureSCFailurePath`（`nonSpecInstReady → commit_stores → WB 发射 → ack → pop`，commit 走查时 SC 未 pop，断言触发）。
  - 而同一变更集更新过的这两个 E2E 测试的注释明确写着 **"commit_stores excludes SC (already sc_released)"**——即作者自己认可的流程中 walk **会**遇到 SC 并正确排除之。SQStoreCL spec L60 括注 "chkassert-protected: the walk never sees `is_sc`" 同样与实测行为矛盾。
- 影响：模型行为在全部触发场景均正确（walk 的 `if not is_sc` 守卫正确跳过 canWB 设置，SC 资格来自 sc_released，无重复记账）；断言默认关闭，发布路径零影响。但该 chkassert 作为批次 10 的交付验证机制，一启用即在自己维护的 E2E 测试上失败，说明断言把"核内 retire 时序性质"（真实 Commit 在 SC 完成弹出后才走 retire 批）误编码为"块不变式"，且从未以启用状态跑过套件。
- 建议：把断言弱化为 walk 语义本身（如 `assert not (sq_entry["is_sc"] and sq_entry["canWB"])`，即 walk 从不给 SC 置 canWB），或加 `sc_released` 豁免；同步修 SQStoreCL spec L60 括注与 L124 字段表（见 m1）。

### Minor（4 项）

**m1. SQStoreCL spec 字段表残留已删字段 `is_all_zeros` —— 审计引入（spec 漏同步）**
[LSQ_Block_Spec] Q2-9 声明 `is_all_zeros` 死路径删除，代码零命中（sq_store_cl.py 全文 grep 空）；但 [SQStoreCL_SubBlock_Spec.md](../block_spec_cl/SQStoreCL_SubBlock_Spec.md#L124) 的 `state_sq[idx]` 字段表仍列 `is_all_zeros`。本审计的目的即 spec↔code 对齐，Q3-3"删除清单同批落地"在该字段表上未兑现。

**m2. params.py DTLBPorts 注释与已落地实现矛盾 —— 审计引入（批次 2 注释未随批次 5 更新）**
[params.py](../../pymtl3/o3/params.py#L101-L105)："The engine still serves 1/cycle until the DTLB multi-port batch; until then this only widens the admission ring"——批次 5 已落地 `min(DTLBPorts, count)` 真服务宽度（dtlb_probe_cl.py L235）。新参数上挂陈旧注释，误导后续读者。

**m3. `CompletionWidth_Mem` 2→5 未声明且与 FUPool spec 公式发散 —— 审计引入**
[params.py](../../pymtl3/o3/params.py#L716)：`min(IssueWidth_Mem, NumFUs_Mem)`→`NumFUs_Mem`。审计文档/LSQ spec 零提及（属 §5.A.2 要求上报的未声明变更）；无代码消费者（advisory），但 FUPool spec 仍定义 `CompletionWidth_c = Min(IssueWidth_c, NumFUs_c)`——参数树内部口径不一。

**m4. G10-1 队列化行为无多条目测试 —— 审计引入（测试缺口）**
IEW 仅同步了单条目注入/消费测试（test_iew_cl.py L4481/L4545）。G10-1 的核心新行为——同周期多 fire 不丢、多条目积压、`min(load_seq)` 最老优先逐周期 drain——无直接断言。建议补：双条目乱序入队 → 首周期 drain 较老者、次周期 drain 剩余者。（对比：G10-3/G10-4 均按"新增行为必须新增测试"标准执行，G10-1 未达同一标准。）

### Note（3 项）

**n1. MT>1 且 W=1 时跨线程 in-flight 语义相对基线放宽 —— 审计引入（批次 7 有意为之，表述精度问题）**
基线：任一 tid `storeInFlight` 即 break 全循环（全局串行）；新实现：per-tid cap 跳过。TSO 每线程序保持、跨线程本无序约束，方向正确；但 §6.A"批次 7 …… W=1 退化等价"仅在 MT=1（全部 ELF/多数测试）或发射路径意义下逐位成立。建议措辞改为"W=1 且 MT=1 逐位等价"。

**n2. split store 的 TSO 记账 = 1 逻辑槽 / 2 物理 dcache 请求 —— 基线既有，W>1 下更可见**
split 路径发 2 次 `dcache_store_pa_req` 但 `_global_issued += 1`、`storesInFlight += 1`（sq_store_cl.py L2766-2798，与基线一致的 logical-store 口径）。W=2 时单周期物理请求上限可达 3（split+normal）或 4（双 split）。TB dcache 模型无界吸收 + 按 FIFO ack，安全；若未来接入按端口建模的真实 cache 需重新核账。

**n3. wwide 测试 spy 捕获 `(idx, paddr)` 但未断言 paddr —— 审计引入（小）**
补一行 paddr 断言可同时防错址路由。

---

## 6. 结论

**APPROVE**（附必须跟进项）。

理由：

1. **功能面零缺陷证据充分**：reviewer 复跑 31 套块测（含 Testbench 115+1xfull）全绿且计数与声明逐项吻合；三项 ELF det=1 seed=42 PASS 且 cycles/squash 计数与 §6.B/§6.E 声明**逐位一致**——G10-1/G10-3(W=1)/G10-5 三项重构的周期中性由 reviewer 独立证实，而非仅采信作者数字。
2. **双向核对基本闭合**：20 行主表 + 6 批次升级 + G10 七项的每一条声称都有 file:line 级实现证据（含多处行号锚点逐字吻合，如 peer-frag :1005-1024、dtlb_resp :1106-1107、frag merge :1513-1673）；"声称但缺失"清单为空。"存在但未声称"仅 4 项且全部非功能（m2/m3/m5 为注释/计数精度，m1 为 spec 单字段残留）。
3. **唯一 major（M1）是默认关闭的诊断件缺陷，非模型缺陷**：walk 逻辑本身在所有触发场景下行为正确，失败的是断言对不变式的编码强度。不阻塞功能合入。

**合入前建议（非阻塞）**：M1 断言弱化 + spec L60/L124 同步（与 m1 同一次 spec pass 修掉）；m2 陈旧注释一行删除；m3 在审计文档 §6 补一行声明或回退为 min() 口径；m4 补 G10-1 双条目测试。以上均为小时级小改，建议作为第 13 批收尾一次完成。
