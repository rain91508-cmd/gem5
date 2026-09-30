# Review Prompt: G10-5 第三步 — DTLB→LSQ 响应接口对称化 + 死 import 清除

> 交给独立 reviewer agent 的自包含任务书。角色 = **只读代码审查**,不修改任何文件。
> 工作目录 `/home/cp/gem5`(WSL Ubuntu-22.04;宿主为 Windows,所有命令需包一层
> `wsl -e bash -lc "..."`)。

## 1. 背景(审计链,三步)

LSQ spec↔code 审计(`src/cpu/pyo3/docs/reviews/LSQ_Spec_Code_Audit.md`)G10-5 项的考证结论:

- DTLB→LSQ **真实响应接口** = `s.dtlb_resp` CallerIfcCL(`lsq_parent_cl.py` 定义,pass-through
  `//= s.dtlb_probe.dtlb_resp`),TB 以 4 位置参数 `(tag, paddr, fault_info, miss)` 直发。
- `DTLBToLSQResp` dataclass 原本**从未接线**(全树零消费者;字段形状与真实签名不一致 —— 缺 tag)。
- 架构师裁决:不删,改为**接线复用** —— TB 响应路径与请求方向对称地用 dataclass 做
  payload-shape 载体,物理调用保持位置参数。

本次实现(第三步)= 接线复用 + 补 `dtlb_resp_tag` 字段 + 清除 6 个死 import。
作者声明**零行为变化**(纯 TB 内部结构化)。

## 2. 被审改动(2 个文件)

### A. `src/cpu/pyo3/pymtl3/o3/interfaces/lsq_dtlb_ifc.py`

1. 删 6 个死 import:`List`(typing)、`O3Params as P`(..params)、`PhysRegId`、`RegId`、
   `VMContext`、`_u48`(.types)。
2. `DTLBToLSQResp`:新 docstring(G10-5 wave-2 对称化约定)、新字段
   `dtlb_resp_tag: int = 0`(镜像 `dtlb_req_tag`)、`to_dict`/`from_dict` 同步。
3. `LSQToDTLBReq` 未动。

### B. `src/cpu/pyo3/pymtl3/o3_testbench/o3_core_bare_metal_tb_cl.py`

1. `__init__`(~L110):`_tlb_resp_fifo` 注释改为 "list of [DTLBToLSQResp, countdown]";
   函数内 import 增加 `DTLBToLSQResp`。
2. `up_tlb_resp`(~L160-210):walker 发射路径构造
   `DTLBToLSQResp(dtlb_resp_valid=True, dtlb_resp_tag=req.dtlb_req_tag,
   dtlb_resp_paddr=paddr, dtlb_resp_fault=fault_info, dtlb_resp_miss=False)`;
   latency=0 → 解包 4 位置参数直发 `s.core.dtlb_resp(...)`;latency>0 → dataclass 入 fifo。
3. fifo 消费循环(~L199-215):`entry[0]` 解包 4 字段发射;countdown / port-budget /
   held 顺序逻辑不变。

**注意**:该文件工作树里还有先前批次的未提交改动(Batch 5 多端口 DTLB:`fired` 计数器、
`pending_dtlb_resps` 队列等)。审查时区分"本次新增"与"既有未提交":本次锚点是注释
`G10-5 wave-2`、`resp = DTLBToLSQResp(`、`r = entry[0]`。

## 3. 必读代码路径(review 锚点)

| 路径 | 看什么 |
|---|---|
| `src/cpu/pyo3/pymtl3/o3/interfaces/lsq_dtlb_ifc.py`(全文 ~133 行) | import 绑定、dataclass 形状、to_dict/from_dict 对称 |
| `src/cpu/pyo3/pymtl3/o3_testbench/o3_core_bare_metal_tb_cl.py` L95-215 | TB 请求缓冲(`LSQToDTLBReq` 构造)+ 响应发射(`up_tlb_resp` 全函数) |
| `src/cpu/pyo3/pymtl3/o3/lsq_parent_cl.py` L1102-1107 | `s.dtlb_resp = CallerIfcCL()`;`//= s.dtlb_probe.dtlb_resp` pass-through |
| `src/cpu/pyo3/pymtl3/o3/dtlb_probe_cl.py` ~L175-200 及 `pending_dtlb_resps` 消费块 | CalleeIfcCL 定义(rdy=True)、物理签名 `(tag, paddr, fault, miss)`、up_process 每周期 min(DTLBPorts, count) 批处理 |
| `src/cpu/pyo3/pymtl3/o3/interfaces/types.py` | `FaultInfo` 定义(dataclass 字段类型;TB 传实例不是 int) |

## 4. 必读文档路径

| 路径 | 章节 | 内容 |
|---|---|---|
| `src/cpu/pyo3/docs/reviews/LSQ_Spec_Code_Audit.md` | §6.D G10-5 行 + §6.E(含"同日追加"条目) | 考证→裁决→落地全过程与验证数字 |
| `src/cpu/pyo3/docs/block_spec_cl/DTLBProbeCL_SubBlock_Spec.md` | §3.1 接口表 L29、§3.2 L70 | `dtlb_resp(tag, paddr, fault, miss)` 物理签名与 fault 语义(ADR 0039 fault descriptor) |
| `src/cpu/pyo3/docs/superpowers/o3_execute/adr/0039-mmu-interface-outside-core.md` | 全文 | MMU 在核外、fault descriptor 形状 |
| `src/cpu/pyo3/docs/block_spec_cl/LSQParentCL_SubBlock_Spec.md` | dtlb_resp 端口节 | parent pass-through 契约 |

## 5. 验证基线(reviewer 可复跑;作者侧已全绿)

```bash
# 语法
wsl -e bash -lc "cd /home/cp/gem5 && python3 -m py_compile src/cpu/pyo3/pymtl3/o3/interfaces/lsq_dtlb_ifc.py src/cpu/pyo3/pymtl3/o3_testbench/o3_core_bare_metal_tb_cl.py"

# 块测 —— 必须分目录跑(合并跑会触发已知兄弟 conftest 抢注 collection error,非本次缺陷)
wsl -e bash -lc "cd /home/cp/gem5 && PYTHONPATH='src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out' python3 -m pytest src/cpu/pyo3/pymtl3/o3-block-tests/Testbench/ -q"
# 期望:115 passed, 1 xfailed(约 15 分钟,含 ISA ELF)

wsl -e bash -lc "cd /home/cp/gem5 && PYTHONPATH='src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out' python3 -m pytest src/cpu/pyo3/pymtl3/o3-block-tests/LSQParent/ -q"
# 期望:266 passed

wsl -e bash -lc "cd /home/cp/gem5 && PYTHONPATH='src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out' python3 -m pytest src/cpu/pyo3/pymtl3/o3-block-tests/DTLBProbe/ -q"
# 期望:29 passed

# ELF(det=1;期望 cycles=15574 PASS、all_squashes=171 —— 与改动前逐位持平)
wsl -e bash -lc "cd /home/cp/gem5 && PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=42 python3 src/cpu/pyo3/_run_one_test_worker.py src/cpu/pyo3/riscv-tests/isa/rv64ui-v-and --max-cycles 200000"
```

## 6. Review 检查清单

1. **物理签名不变**:`s.core.dtlb_resp(...)` 仍是 4 位置参数 `(tag, paddr, fault_info, miss)`;
   tag 恒等于 `req.dtlb_req_tag`;paddr/fault 来自同一次 `_sv39_walk(req)`;miss 恒 False
   (与改前 `resp_args` 逐参一致)。
2. **对称性**:响应 dataclass 载体模式与 `LSQToDTLBReq` docstring 约定
   ("dataclass documents/structures the payload; actual call is positional")一致,两侧 docstring 呼应。
3. **dataclass 形状**:`dtlb_resp_tag` 补充后 to_dict/from_dict roundtrip 无损;4 个旧字段默认值
   不变(向后兼容);`dtlb_resp_valid=True` 语义合理。
4. **fifo 语义保持**:条目形状变化后,countdown 递减、port budget(`fired < _cfg_dtlb_ports` 与
   `budget`)、held 顺序(`held_fifo + remaining`)与改前逐条对应。
5. **死 import 判定复核**:被删 6 项在文件内确实零引用(`VMContext` 出现在注释里不算引用);
   保留 6 项(`dataclass`/`field`/`Any`/`Dict`/`FaultInfo`/`_u64`)确实被引用。
6. **spec 一致**:实现与 DTLBProbeCL_SubBlock_Spec §3.1/§3.2 的签名与 fault 语义一致;若发现
   spec 仍写 "at most one dtlb_resp per cycle" 而代码已是 Batch 5 多端口,记为 spec 漂移
   finding(不阻塞本次,但须报告)。
7. **无越界改动**:本次 diff 未触碰 LSQ 侧消费 handler、`LSQToDTLBReq`、`translate_result`。

## 7. 输出要求

- findings 按 **blocker / major / minor / note** 分级,每条附 `file:line` 证据与推理。
- 明确区分"本次改动引入"与"既有未提交内容/先前批次"的问题。
- 末尾给结论:**APPROVE** 或 **REQUEST CHANGES**(附理由)。
- 你是只读 reviewer:不要修改任何文件;所有验证只跑测试/编译。
