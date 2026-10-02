# Review Prompt: LSQ Spec↔Code 审计全量变更 — 批次 1–12 + G10(基线 commit 起)

> 交给独立 reviewer agent 的自包含任务书。角色 = **只读全量代码审计**,不修改任何文件。
> 工作目录 `/home/cp/gem5`(WSL Ubuntu-22.04;宿主为 Windows,所有命令需包一层
> `wsl -e bash -lc "..."`)。
> 聚焦 G10-5 第三步(接口对称化)的子集审查见
> `review_prompt_2026-10-01-g105-dtlb-resp-symmetry.md`;本文件是**全量**版本。

## 1. 审计范围与基线

- **基线 commit(变更起点)**:`b874293a19`("cpu: fix stale wrong-path resolve at the
  squash-publication boundary")= 当前 HEAD。LSQ 审计的**全部**变更均未提交,以工作树形态存在。
- **范围**:
  - `git diff b874293a19 -- src/cpu/pyo3` → **30 文件,+3293/−3121**(模型 / 测试 / spec 文档);
  - 另有 **2 个 untracked 新测试文件**(见 §3-D);
  - **排除**:`.workbuddy/memory/*.md`(项目工作日志,非代码变更)。
- **作者声明的完整落地记录** = `src/cpu/pyo3/docs/reviews/LSQ_Spec_Code_Audit.md`。
  它是你的对照物:审查 = **文档声称 ↔ diff 实际的双向核对**(声称修复的是否真改了;
  diff 里是否存在文档未声称的改动 —— 未声明变更本身就是 finding)。

## 2. 变更集叙事(按审计文档章节)

| 章节 | 内容 |
|---|---|
| §6.D 主表(Q1-x / Q2-x / Q3-x,20 项) | 批次 1–12 落地:LoadPorts 参数树、SquashWidth 移除、STA/STD 双池拆分、完成 bundle 化、`ResponseBufferDepth=3`、死接口删除(`iew_lsq_ifc.py` + `dcache_port_arb_ifc.py`)、`nonSpecInstReady` P2 键等 |
| §6.A(Grill G1–G11 升级,批次 2–10) | 批次 3 insert 多槽化(parent 转发 idx + `pending_insert_queue`);批次 5 DTLB 多端口(min(DTLBPorts, count) + LQ/SQ 独立 probe 组);批次 6 dcache load 多端口(DcacheReadPorts 预算门 + resp 批量 drain);批次 7 TSO per-tid `storesInFlight`;批次 8 `DependentBroadcastWidth=4` 解耦;批次 9 `committed`→`issued` 改名;批次 10 `sc_released` 位 + canWB 单 setter + "squash ∩ (canWB ∪ sc_released) = ∅" 不变式 |
| §6.B(批次 12 验收) | 块测基线数字 + ELF 三项 det=1 逐位持平(批次链周期中性) |
| §6.D(G10-1..G10-7,Grill 第十轮) | G10-1 ViolationSink 队列化;G10-2 IQ 接收端无缺陷(零改动);G10-3 W>1 端口利用 fix;G10-4 frag 全景 + 测试回填;G10-5 DTLB 接口考证;G10-6 WB fallback 门控;G10-7 本地全扫 + FUPool 断言修复 |
| §6.E(第二波 + 第三步) | G10-3 落地细节 + 9 项新测试 + G10-5 接口对称化 + 死 import 清除 |

## 3. 代码路径(review 锚点)

### A. 模型(src/cpu/pyo3/pymtl3/o3/)

| 文件 | 重点 |
|---|---|
| `iew_cl.py` | **G10-1**(L85-130,锚点注释 `G10-1 (2026-09-30)`):`pending_violation` 标量 → `pending_violation_queue` 无界 FIFO;`up_violation` 每周期 drain 一条最老(min load_seq) |
| `sq_store_cl.py` | **批次 7 + G10-3**(L2453-2870,锚点 `G10-3 (2026-09-30)`):`while tid < s.cfg_max_threads`(L2491);两条发射路径 `continue` 留同 tid(L2798/L2867 附近,`_global_issued` 全局上限);12 条 skip/retry `tid += 1`;运行计数器 `next_` 基链式;`commit_stores(tid, youngest_seqnum, retire_pos)` 单 setter;`sc_released` 位 |
| `lq_core_cl.py` | 批次 3 `pending_insert_queue`;批次 6 `DcacheReadPorts` 预算门 + resp 批量 drain(构造级函数);同周期双 frag merge 两点(frag1 先 :1513-1591 / frag0 先 :1597-1673);DTLB peer-frag 修正块(:1005-1024);violation fire(load-on-load,:1811-1830);`lsq_execute_resp` 注释(L777-780) |
| `lsq_parent_cl.py` | 批次 3 insert 转发(idx 偏移);L1102-1107 `s.dtlb_resp` CallerIfcCL pass-through;translate_result 端口 |
| `dtlb_probe_cl.py` | 批次 5 多端口(min(DTLBPorts, count)、`pending_dtlb_resps` dict 队列、`translate_result` 扩槽);L~182 CalleeIfcCL(rdy=True) |
| `write_back_cl.py` | **G10-6**(L243-244 注释、L996-1010):`PYO3_LSQ_WBCHK`(strict=raise / 其余计数+打印)守卫 FUPool-fallback else 分支 |
| `iq_cl.py` | 批次 8 限速解耦;G10-2 被审对象(`_fu_real_complete_method` 无状态按条目 + 幂等守卫,零改动裁决) |
| `params.py` | LoadPorts=3 / storeAddrPorts=2 / storeDataPorts=2 / DcacheReadPorts / DcacheWritePorts / `ResponseBufferDepth=3`(L112)/ `DependentBroadcastWidth=4` / SquashWidth 移除 |
| `interfaces/lsq_dtlb_ifc.py` | **G10-5 第三步**:`DTLBToLSQResp` 接线复用 + `dtlb_resp_tag` 字段 + 6 死 import 清除(详见聚焦 prompt) |
| `interfaces/fu_complete_ifc.py` | 批次 6/11 bundle 化调整 |
| `interfaces/iew_lsq_ifc.py`、`interfaces/dcache_port_arb_ifc.py` | **已删除**(git 状态 D)——审查全树无悬挂引用 |
| `o3_testbench/o3_core_bare_metal_tb_cl.py` | 17 字段 `_dtlb_req_method`(LSQToDTLBReq 消费者);`up_tlb_resp` 响应路径 `DTLBToLSQResp` 构造 + 解包(锚点 `G10-5 wave-2`);Batch 5 多端口发射 |

### B. 测试(src/cpu/pyo3/pymtl3/o3-block-tests/)

| 目录 | 重点 |
|---|---|
| `IEW/test_iew_cl.py` | G10-1 同步:L4458-4546 注入 `pending_violation_queue.append(...)`、消费断言 `== []` |
| `SQStore/test_sq_store_cl_g10_wwide.py` | **新文件**:W=2 单线程双发 / 双线程共享双端口 / in-flight cap 收口(rdy stub 用属性替换模式) |
| `LQCore/test_lq_core_cl_g10_frag.py` | **新文件**:dcache 同周期双 frag merge 两序 3 测(depth=3)+ DTLB peer-frag 3 测 |
| `FUPool/test_fu_pool_cl.py` | G10-7 断言修复(`cfg_num_fus_mem==5`、lat `[1]*5`) |
| `test_dtlb_probe_cl.py` / `test_lsq_parent_cl.py` / `test_lq_core_cl.py` / `test_sq_store_cl.py` / `test_read_operand_cl.py` / `test_phys_reg_file_cl.py` | 各批次签名/bundle 同步 |

### C. 文档

- `docs/reviews/LSQ_Spec_Code_Audit.md`(§6.A-§6.E 全部,含 git 终态 **31 文件 +3311/−3121** + 2 新测试)
- `docs/block_spec_cl/`:LSQ / LQCore / LSQParent / SQStore / DTLBProbe / WriteBack / ReadOperand 七份子块 spec
- `docs/top_spec/xiangshan-lsq-spec.md`
- `docs/superpowers/o3_execute/adr/0039-mmu-interface-outside-core.md`(fault descriptor / MMU 核外,未改,作参照)

### D. 新增(untracked,git status `??`)

- `src/cpu/pyo3/pymtl3/o3-block-tests/LQCore/test_lq_core_cl_g10_frag.py`
- `src/cpu/pyo3/pymtl3/o3-block-tests/SQStore/test_sq_store_cl_g10_wwide.py`

(`src/cpu/pyo3/riscv-tests` 的 `??` 是既有的外部测试树,不在审计范围。)

## 4. 验证基线(reviewer 可复跑;作者侧已全绿)

```bash
# 块测 —— 必须分目录跑(合并跑会触发已知兄弟 conftest 抢注 collection error)
#   PYTHONPATH='src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out' python3 -m pytest <dir> -q
SQStore/    -> 119 passed
IEW/        -> 112 passed
LQCore/test_lq_core_cl_g10_frag.py -> 6 passed(单文件;目录全量 121 存量 + 6)
LSQParent/  -> 266 passed
DTLBProbe/  -> 29 passed
Testbench/  -> 115 passed, 1 xfailed(约 15 分钟)
FUPool/     -> 51 passed
ReadOperand/-> 48 passed
PhysRegFile/-> 27 passed
WriteBack/  -> 89 passed

# ELF(det=1 seed=42;三项均须 PASS 且周期与 §6.B/§6.E 声明的基线逐位持平)
PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=42 python3 src/cpu/pyo3/_run_one_test_worker.py \
  src/cpu/pyo3/riscv-tests/isa/rv64ui-v-and --max-cycles 200000
#   -> cycles=15574, all_squashes=171
PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=42 python3 src/cpu/pyo3/_run_one_test_worker.py \
  src/cpu/pyo3/riscv-tests/isa/rv64ua-p-lrsc --max-cycles 60000
#   -> cycles=18353, sc_committed=1028, all_squashes=113
PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=42 python3 src/cpu/pyo3/_run_one_test_worker.py \
  src/cpu/pyo3/riscv-tests/isa/rv64ua-v-lrsc --max-cycles 200000
#   -> cycles=40925, store_violation_squash=77, all_squashes=328
```

## 5. Review 检查清单

**A. 双向核对(最重要)**
1. §6.D 主表每行声称的修复 → diff 中有对应实现(抽全查:每项给出 file:line 证据)。
2. `git diff b874293a19 -- src/cpu/pyo3` 中每一处语义改动 → §6.A-§6.E 有声称(未声称变更 = finding,尤其 params.py 的参数树与 o3_testbench)。

**B. 核心不变量**
3. **R20 rdy 契约**:所有新队列 push 前 `state_count + occupied <= depth` 检查;`ResponseBufferDepth=3` 下同周期多 push 合法(standalone 默认 =1 的坑已在 G10-4 记录)。
4. **TSO(G10-3)**:W=1 时发射路径与旧实现逐位等价(发射后全局上限即刻 break);W>1 时每 tid 可占满全部写端口且程序序保持;skip/retry 每 tid 每周期至多一步;`next_` 基计数器链无覆盖。
5. **G10-1 FIFO**:drain 最老(min load_seq,seqnum 全局单调);同周期多 fire 不丢。
6. **批次 10 不变式**:"squash ∩ (canWB ∪ sc_released) = ∅" 两条 PYO3_LSQ_SQCHK 断言存在且默认关。
7. **批次 3 insert 多槽化**:同周期第 2 次 insert 不覆盖第 1 次(parent idx 偏移 + 子块队列)。
8. **批次 5/6 端口预算**:DTLB min(ports, count)、dcache DcacheReadPorts 门;批量 drain 无超发。
9. **死接口删除**:iew_lsq_ifc / dcache_port_arb_ifc 删除后全树零 import 残留;`lsq_dtlb_ifc.py` 的 `LSQToDTLBReq` 保留(TB 消费)、`DTLBToLSQResp` 已接线(TB 构造,位置参数解包,物理签名 `(tag, paddr, fault, miss)` 不变)。
10. **周期中性**:ELF 三项 det=1 周期/squash 计数与文档声明逐位一致(G10-1/G10-3 W=1 等价、G10-5 零行为变化)。

**C. 测试质量**
11. 新增 9 测的断言强度(是否断言了"恰好一次"resp/fu_real_complete/sb_setReg;data/fault 载荷;两序收敛)。
12. rdy stub 模式(属性替换 `dut.<port>.rdy = lambda: ...`)与 spy 时序(spy 必须在 `commit_stores` 之前 —— tick = [update_once, update_ff])。

## 6. 输出要求

- findings 按 **blocker / major / minor / note** 分级,每条附 `file:line` 证据与推理。
- 区分"审计变更引入"与"基线既有 / 先前批次"的问题。
- 明确列出:**文档声称但 diff 缺失**、**diff 存在但文档未声称** 两个方向的清单。
- 末尾结论:**APPROVE** 或 **REQUEST CHANGES**(附理由)。
- 你是只读 reviewer:不要修改任何文件;验证只跑测试/编译/diff。
