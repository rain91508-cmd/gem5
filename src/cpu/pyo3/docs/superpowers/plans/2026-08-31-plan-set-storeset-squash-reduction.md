# Plan-Set — StoreSet 预测真正减少 speculative load / squash(2026-08-31)

## Status

- **M1 MERGED to canonical (STAGED, 2026-09-01)** — 用户裁决只合 storeset;fetch 侧由
  并行会话负责。canonical 合并后块测试全绿(见修订轮 2 记录);p/v lrsc 复测待 fetch
  修复合入 master 后由用户触发。

- **Phase 1 (Analyze): COMPLETE.** 两个 analyzer 并行诊断(负载侧释放机制 + 存储侧
  可见性/squash 归因),均在副本 `sa-lrsc-storeset-pymtl3` 内加 env-gated 诊断并跑
  验证,canonical 零改动。根因**收敛到同一机制**(见下)。
- **Grill gate: OPEN.** 本文档为综合 plan-set;用户对机制与验收标准达成共识后进入
  Phase 2。

## 背景(已核实数据,det=1,rv64ua-p-lrsc)

- 1007 次 memory-ordering violation 全部在 (SC_PC=0x80000204 → LR_PC=0x800001fc) 对;
  预测开/关逐位一致(54572 cyc / 1007 viol / 1051 squash),set_dependent 100% True。
- Squash 归因(分析器 env-gated 计数):violation 1007 / branch 25 / squashAfter 16 /
  trap 3,Σ=1051 —— **可消除头寸 ≈ 1007 个 violation 引发的 squash**(+ 连带 refetch)。
- lrsc load 从不走 SQ 转发(fq_forwarded=0);sw 参照 fq_forwarded=32(普通 store 转发
  路径正常)。

## 根因(两分析器一致,证据已按最新 cycle 追踪修正)

**SC 依赖负载的释放点过早:被预测的 LR 在 SC 的 `fsm=='executed'` 时被释放,而此刻
SC 的 PA 尚未就绪(数据先于地址,STD-before-STA;SC 由 `non_spec_release` 在 ROB
head 直接置 `executed`)。**

时序(Phase 2 满速循环,cycle 级追踪):
1. LR#k+1 dispatch 获活跃预测 → `pending_producers=1`、`fsm='stalled'`、
   `eff_addr_valid=False`(lq_core_cl.py:2339-2350)。
2. SC#k 数据到达(`executed`)→ `dependents_broadcast` 触发(sq_store_cl.py:2069-2073)
   → LR#k+1 被释放,恢复 `eff_addr_valid=True`、`fsm='translated'`(lq_core_cl.py:2212-2218)。
3. LR 重扫 `forward_query`:SC#k **PA 未就绪 → 被 `sq_store_cl.py:810`
   (`eff_addr_valid` 守卫)跳过** → 不转发、不 partial-stall → Stage C 直读 D-Cache
   → **旧值**(cyc 1995 读 0x12,应为 0x13)。
4. SC#k 翻译完成 → violation 扫描(younger + PA 重叠)命中 LR#k+1 → **violation →
   squash → 重执行 + StoreSet 训练**(cyc ~1997);SC#k 写回 D-Cache 晚了 4 cycle
   (cyc 1999)。

**结论:预测器自身零过错(训练对 100% 精确、set_dependent 100% 生效),但释放点
`executed` 早于 PA 就绪/写回可见,使停车保护失效 —— 停车 LR 恢复执行后仍读旧值。**
violation 不是"预测错了",而是"预测对了但放得太早"。

## 机制(功能规格,非代码)

### M1 — 依赖释放条件 =「地址已翻译 AND 数据就绪」(用户 2026-08-31 grill 定稿)

- **契约(用户原话)**:normal store 在「地址已翻译 AND 数据就绪」两个条件同时满足时
  释放依赖 load;SC 按同一条件释放,但**假设 SC 成功**;若 SC 失败,由 SC 的
  violation 检查兜底 squash 已执行的更年轻 load。
- **实现语义(已代码核对,可行)**:`up_once_dependents_broadcast` 门控由
  `valid and fsm=='executed' and not dependents_broadcast` 扩展为
  **追加 `eff_addr_valid and data_valid`**(即恢复 SQStoreCL spec §3.8 的广播条件;
  Revision 6a-1 的 non_spec_release 直置 executed 偏离了该条件)。对所有 store 统一。
- **释放后的既有机制承担剩余工作(无需新逻辑)**:
  - normal store:forward_query 命中(PA 已有效、数据就绪)→ **SQ 转发新值**,无 violation;
  - SC/AMO in-flight:forward_query 命中 `is_sc/is_atomic` 且未完成 → `found_partial`
    → **stall + replay**(sq_store_cl.py:895-906),由 `store_complete_notify` 在 SC
    解析后 un-stall(成功:写回后读 D-Cache 新值;失败:读旧值)—— 架构均正确,无 violation;
  - completed SC:forward `break` → 读 D-Cache(已含提交值或失败旧值);
  - **SC 失败/翻译故障路径必须仍释放依赖 load**(避免依赖 LR 悬停死锁):SC 失败路径
    置 `completed=True + sc_failed=True` 并走 store_complete(sq_store_cl.py:2269-2315);
    翻译故障路径直接置 `complete` —— 实现者必须验证这两条路径的 store_complete/
    dependents 释放链,并以块测试锁定(计划-风险 #3)。
  - 既有 SC violation 扫描(lq_core_cl.py up_once_violation_process)保持不变,作为
    未预测/提前执行 load 的兜底。
- **不做**:SC SQ 数据转发(条件写/幽灵值,模型已正确排除);clear_lfst 门控(F4,
  与目标正交,M2)。
- **预期效果**:训练完成后 violation → 0(无 residual squash,用户 D2 验收);
  训练期内的 seed violation/squash 可接受;squash 1051 → ~25-70(branch/squashAfter/
  trap 残留);cycles 显著下降(省去 ~1007 次 squash+replay)。
- 复用既有机制:`store_complete_notify` → `up_once_unstall_partial_forward`
  (lq_core_cl.py:2132-2157);`dependents_unstall` 只响应广播,释放链不变。

### M2 — clear_lfst 门控(F4)与目标正交,本次不改

sticky LFST 只影响预测"新鲜度";正确性由 ADR 0035 决策 4 的 in-flight check
(valid + seqnum + NOT eff_addr_valid)兜底,过期预测退回 forward_query,无死锁。
列为独立后续项,不阻塞本次目标。

### M3 — v-lrsc 死锁修复(Fix-1 + Fix-2,均为 in-spec 扩展;修订轮 2 定位)

M1 实现后 v-lrsc 在 ~44K 周期硬死锁(实施者报告 STUCK)。修订轮 1 误判为"icache 无响应 +
毒化 redirect 来源不明";修订轮 2 完成定位,链条如下(det=1,证据齐备):

1. squash 风暴后 BAC resteer 将 fetch 重定向到 **0x2d12**(超出最后合法取指 PC 0x2b82);
   0x2d00 行有映射、无 fault,但内容是 **ASCII 数据字节**。
2. Decode 把数据字节 `0x6574726f`("orte")误解码为 JAL(opcode 0x6f)→ Case-2 无条件
   resteer 计算 `0x2d12 + 0x47e56 = 0x4ab68`(decode_cl.py:1565-1596)→ fetch 落到毒化 PC。
3. 对 0x4ab40 行的取指请求**每 ~2 拍收到响应 = Sv39 指令页 fault(fault=12)**,但在
   per_thread_fetch_cl.py:~1396-1404 被 **Discarded(旧链排空)路径静默吞掉**
   (2026-08-28 v3.1 discarded-drain 规则漏掉 fault 例外)→ 页 fault 永不成 trap →
   流水线已空 → 无人能 redirect → 硬死锁。commit 侧(trap/squashAfter)确认无责。

**Fix-1(必须)**:per_thread_fetch_cl.py Discarded-drain 路径 —— fault≠0 的响应路由到
Discarded 条目时,必须 latch `fault_pending`(或在新链上重新注入 fault inst),不得静默
释放。in-spec 扩展 2026-08-28 round-4/v3.1 discarded-drain 设计(补上其遗漏的 fault 例外
条款)。效果:死锁转为干净的指令页 fault trap → trap → squash → 恢复。
**Fix-2(必须,根因侧)**:decode_cl.py Case-1/Case-2 resteer(~1565-1596)—— 重定向/
BPU 训练前校验 `fd_inst_pc` 位于 FTQ head 条目的 [start_pc, end_pc) 内;越界的"JAL"
(数据字节误解码)是 wrong-path 噪声,直接丢弃。in-spec 收紧 Decode Block Spec §3.3
(spec 本就假设指令来自有效 FT 条目)。
**M1 保持不变**(SQStoreCL §3.8 广播条件,p-lrsc 1007→57 已验证)。
**Spec 缺口(随 D3 修订)**:Decode §3.3 与 discarded-drain plan 均未定义 (a) 数据字节
被误解码为代码、(b) 排空链上收到 fault 的行为。
**交叉会话风险**:Fix-1 只动 per_thread_fetch;并行 vv-sv39/dtlb 会话
(sa-dtlb-check-pymtl3 / sa-vv-storeloop-pymtl3)拥有 commit 侧 trap 处理 —— 同属
fault 传播链,建议合并顺序:vv-sv39 commit 侧先合,再合 Fix-1/Fix-2。

### M3 修订轮 2 实施结果(2026-09-01,implementer 报告)

**EXACT 匹配(全部验证)**:M1 保持;9 个块测试套件全绿(Decode 105 / Fetch 186 / BAC 96 /
ICache 53 / FTQ 130 / StoreSet 19 / SQStore 117 / LSQParent 265 / LQCore 118);
sw 2394/1/fq=32/46 squash/PASS;p-lrsc ON 28844/57/316 PASS、OFF 54572/1007/1051 PASS。

**PLAN GAP 1 — Fix-2 结构性不可翻译**:decode 看到指令时 FTQ head 已被弹出(head 恒为
更年轻的 fallthrough 块,范围从不含本条指令 PC)→ FTQ 范围门无法在 decode 端实现,实测
会把 sw 61/61 个合法 resteer 全部误杀(2394→2478 cyc)。已按停止规则回退,缺口注释留在
decode_cl.py:1567/1633、bac_cl.py:1307、frontend_cl.py:194。替代思路需另设计
(如禁止 fetch 对已毒化行重发,属新机制)。

**PLAN GAP 2 — Fix-1 不足以打破 v-lrsc 死锁**:无闩存版 → 旧链无关请求的过期 fault 挂到
新链产生伪 trap(FAIL@12308);精化版(entry_vaddr==align(pend_pc) 才闩存)→ 死锁
TIMEOUT@200000 不变(952 squash/80 viol,毒化 fault 0x4ab40 在 cyc=36270 被丢弃,
pend_pc=0x2aa8 不同行,条件永不触发)。**所需机制超翻译权限**:毒化行 fault 需全局保留并
延迟到下次匹配 fetch 重发,或禁止 fetch 对毒化行重发 —— 属 fetch/decode fault 传播语义的
新机制。

**升级裁决(技能:2 轮修订用尽 → 无条件升级用户)**:核心目标(p 模式 storeset 生效)已达成
并验证;v-lrsc 死锁为 M1 时序暴露的**既有潜伏 fetch/decode 鲁棒性缺陷**(数据字节误解码 +
fault 被 discarded-drain 吞掉),基线时序恰好未踩中。是否继续修复、修复归属、M1 何时合入,
由用户定夺(见对话)。

### M1 与 fetch 侧修复耦合的实证(2026-09-01,清理副本后复验)

- 用户裁决:只做 storeset,instruction-fetch 侧由并行代理负责。主代理清理副本(移除
  fetch/decode 等 10 个文件的分析残留 + refined Fix-1),副本回到 **M1 + 仪器化** 纯净态。
- **复验结果:rv64ua-p-lrsc TIMEOUT@60000(87 viol / 296 squash)** —— 实施者报告的
  PASS@28844/57 依赖其留在 per_thread_fetch 的 refined Fix-1(fault 闩存),该改动被实施者
  误判为惰性(v-lrsc 下条件不触发,但 p-lrsc 下实际承重)。sw 仍 2394/1/fq=32 PASS。
- **结论:M1 与 fetch 侧 fault 处理(同类 discarded-drain 闩存)耦合** —— M1 单独无法合入,
  p/v 两个模式都会触发同一既有潜伏 fetch/decode bug。合并须等并行会话的 fetch 侧修复落地
  (或经协调将最小 fault 闩存并入)。storeset 改动本身(M1 门控)在副本中为纯净可交付状态。

## 受影响的块/函数

- SQStoreCL:`up_once_dependents_broadcast`(sq_store_cl.py:~2069)门控(SC→completed);
  确认 SC 失败路径 store_complete 必达。
- LQCoreCL:`up_once_unstall_partial_forward` / `dependents_unstall`(lq_core_cl.py:
  ~2132/2212)—— 无需改动,仅验证卸载链在"写回释放"下行为正确。
- LSQParentCL / StoreSetCL:无改动。
- 文档:SQStoreCL_SubBlock_Spec.md §3.8(广播条件需覆盖 SC 写回释放);StoreSetCL
  spec 接口已过时(seqnum-keyed,被 ADR 0035 supersede)—— 一并修订或新 ADR 记录。

## 交叉冲突

单机制、无并行实施冲突。文档改动与代码改动同仓,按合并顺序:代码 → 块测试 →
spec/ADR 修订。

## Spec 缺口 / 标志(分析器上报,已并入本 plan-set 的 M1/M2 决策)

1. **Spec gap**:LQCoreCL §3.6 / ADR 0035 对"依赖负载释放点"未区分 `executed`(数据
   就绪)与 `committed`(内存可见);SC producer 下二者差异是内存序正确性关键。
2. **Spec gap**:SQStoreCL spec §3.8 未覆盖 Revision 6a-1「non_spec_release 直置
   executed」修订。
3. **Hard decision**:释放点后移会延长 LR 停靠(性能取舍);SC 失败路径 store_complete
   必达性需块测试锁定。
4. **HW-unfriendly(已排除)**:SC SQ-forward 不可行(条件写/幽灵值)。

## 验证配方(Phase 2 验收)

```bash
wsl -e bash -c "cd /home/cp/gem5/src/cpu/pyo3 && \
PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-lrsc-storeset-pymtl3 \
PYMTL3_SEED=0 PYTHONHASHSEED=0 PYMTL3_DETERMINISTIC_SCHED=1 PYO3_SS_STATS=1 \
python3 _run_one_test_worker.py rv64ua-p-lrsc --max-cycles 60000"
```

1. **rv64ua-p-lrsc A/B(修后)**:ON 的 `ss_violation_calls` ≤ ~24(残差 seed)、
   `squash` 大幅下降、cycles < 54572;OFF 保持 1007。**两者必须 DIFFER**。
2. **rv64ua-v-lrsc**:violation 963 → 预期降至 ~seed 级,cycles < 121290。
3. **rv64ui-p-sw 对照**:fq_forwarded=32、violation=1、cycles=2394、PASS(无回归)。
4. **块级测试**:StoreSet / LSQParent(含 C3 dependents、SC 失败路径)/ SQStore 相关
   全绿。
5. 复跑先前全部 lrsc 相关回归(rv64ua-p-* 19/19、rv64ua-v-* 19/19)确认无回归。

## Grill 决策项(用户确认 2026-08-31,均已定稿)

- **D1(用户定稿)**:normal store 与 SC 均以「地址已翻译 AND 数据就绪」为依赖释放条件
  (SC 假设成功);SC 失败由既有 violation 检查兜底。见 M1。**否决**分析器的"等写回 ack"
  方案(更晚、更慢)。
- **D2(用户定稿,更严)**:训练成功后应**无残余 squash**;训练期内的合理 squash 可接受。
  验收 = 训练完成后 violation/squash = 0,而非"≤24 残差"。
- **D3(用户确认)**:代码 + spec/ADR 一起改(SQStoreCL §3.8 修订 + 新 ADR 记录
  「SC/所有 store 依赖在 PA+数据就绪释放」;StoreSetCL 过时接口一并修订)。
- **D4(用户确认)**:按 plan-set 指标验收,但 violation 目标改为训练后 = 0。
