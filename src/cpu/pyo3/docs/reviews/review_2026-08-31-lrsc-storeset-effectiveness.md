# Review — LSQ StoreSet 预测在 lrsc 上的有效性(2026-08-31)

## 结论摘要

**StoreSet 预测器机制上正确地预测了「SC → 下一轮 LR」依赖,但在 lrsc(以及 sw 参照)上
对执行没有任何可测量的效果。** 干净 det=1 A/B 证实:预测开/关,周期数与 violation 数
逐位相同(或差异在噪声级)。真正的内存顺序强制由两条非预测路径承担:
violation→squash→重执行(lrsc)与 SQ forward_query 转发(sw)。

## 背景与问题

用户问题:运行 riscv-tests 的 lrsc 测试,并调查 **LSQ StoreSet 预测是否真正有效**
—— 例如是否正确地预测了「第 i 次迭代的 SC → 第 i+1 次迭代的 LR」这条跨迭代存储依赖。

lrsc 测试(1024 次迭代循环)关键代码:

```
800001fc:  lr.w  a4, (a0)      # LR_PC = 0x800001fc(读 foo)
80000200:  add   a4, a4, a2
80000204:  sc.w  a4, a4, (a0)  # SC_PC = 0x80000204(写 foo)
80000208:  bnez  a4, 800001fc  # SC 失败则重试
8000020c:  addi  a1, a1, -1
80000210:  bnez  a1, 800001fc  # 外层 1024 次
```

循环携带依赖:SC(i) 写 foo → LR(i+1) 读 foo。StoreSet 预测器应在 LR(i+1) dispatch 时
预测其 producer 为 SC(i)(同 SSID),使 LR 等待 SC,避免读到旧值引发 memory-ordering violation。

## 方法

- 副本:`sa-lrsc-storeset-pymtl3`(tools/make_pymtl3_copy.sh,不碰 canonical)
- 仪器化:`_ss_instrument.py`(env-gated,`PYO3_SS_STATS=1` 计数,`PYO3_DISABLE_STORESET=1`
  强制关闭预测),埋点:
  - StoreSetCL.check_inst:预测调用/命中/未命中(按 PC)
  - StoreSetCL up_commit:violation 训练(store_pc, load_pc)、populate_lfst、clear_lfst、squash、ssit_clears
  - LSQParentCL insert_load:LR dispatch 预测情况(按 PC、producer sq_idx)
  - LSQParentCL C3:set_dependent 调用与结果
  - LQCoreCL forward_query:fwd_waiting_data / fwd_forwarded(按 PC)
- 运行:worker `_run_one_test_worker.py`,PYMTL3_SEED=0 PYTHONHASHSEED=0
  - rv64ua-p-lrsc(cap 60000)、rv64ua-v-lrsc(cap 200000)
  - A/B:预测开 vs 关;先在 det=0 跑,发现 -v- 差异后补 det=1(确定性调度)干净 A/B
- 参照:rv64ui-p-sw(ADR 0035 注明该测试中机制活跃)

## 结果

### rv64ua-p-lrsc(machine 模式)

| 指标 | 预测开 det=0 | 预测关 det=0 | 预测开 det=1 | 预测关 det=1 |
|------|------|------|------|------|
| cycles | 54572 | 54572 | 54572 | **54572** |
| PASS | ✓ | ✓ | ✓ | ✓ |
| violation 训练(SC_PC, LR_PC) | 1007 | 1007 | 1007 | **1007** |
| check_inst valid=True(LR_PC 0x800001fc) | 5029/5053 | 0 | 5029/5053 | 0 |
| set_dependent True / calls | 3899/3899 | 0 | 3899/3899 | 0 |
| populate_lfst | 5030 | 0 | 5030 | 0 |
| clear_lfst | 0 | 0 | 0 | 0 |
| fq_forwarded / fq_waiting_data | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| squash | 1051 | 1051 | 1051 | 1051 |

**预测开=关,逐位一致。**

### rv64ua-v-lrsc(Sv39 模式)

| 指标 | 预测开 det=0 | 预测关 det=0 | 预测开 det=1 | 预测关 det=1 |
|------|------|------|------|------|
| cycles | 124900 | 121290 | 121301 | **121290** |
| PASS | ✓ | ✓ | ✓ | ✓ |
| violation 训练(SC_PC, LR_PC) | 1008 | 963 | 963 | **963** |
| check_inst valid=True(LR_PC) | 5034/5075 | 0 | 5034/5075 | 0 |
| set_dependent True / calls | 3902/3902 | 0 | 3902/3902 | 0 |
| populate_lfst | 5035 | 0 | 5035 | 0 |
| clear_lfst | 0 | 0 | 0 | 0 |
| fq_forwarded / fq_waiting_data | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| squash | 3571 | — | — | — |

det=0 下开/关差异(124900 vs 121290、1008 vs 963)经 det=1 复测为**调度噪声**
(Trap #19,id()-based),非预测效果。det=1 干净 A/B:violation 完全一致(963),
11-cycle 差异(0.009%)属噪声级。

### rv64ui-p-sw 参照(ADR 0035 称"机制活跃"测试,det=1)

| 指标 | 预测开 | 预测关 |
|------|------|------|
| cycles | 2394 | **2394** |
| PASS | ✓ | ✓ |
| violation 训练 | 1 | 1 |
| 活跃预测 | 0(SSIT 未对该测试 PC 训练) | 0 |
| fq_forwarded | **32** | **32** |

sw 中 load-store 顺序完全由 forward_query(SQ 转发)承担,存储集预测从未激活。
**对照价值:同一流水线下,forward_query 路径确实在工作(32 次转发),而 StoreSet 预测没有贡献。**

## 发现

### F1:SSIT 正确学到了 SC→LR 依赖
1007 次 violation 训练,store_pc 全部 = 0x80000204(SC_PC)、load_pc 全部 = 0x800001fc(LR_PC),
即测试中唯一的跨迭代存储依赖对被精确识别。

### F2:预测机制"开火"且命中率极高
训练后,LR_PC 与 SC_PC 的 check_inst 有 5029/5053 ≈ 99.5% 返回活跃预测(LFST valid),
且 set_dependent 一旦执行必然成功(3899/3899 True,producer 仍在 SQ 未翻译)。

### F3:但预测对执行零净影响(det=1 干净 A/B 证实)
预测开/关:-p- 周期与 violation 数**逐位相同**(54572 / 1007);-v- 仅 11-cycle 噪声级
差异且 violation 相同(963);sw 完全相同(2394 / 1)。存储集预测没有阻止任何一次
错误读,也没有改变执行时序。正确性完全由 violation→squash→重执行(lrsc)与
forward_query(sw)机制保证。

### F4:clear_lfst 从未触发
三个触发点(sq_store_cl.py:1529/1598/1645)全部被 `if entry["fsm"] == "idle"` 门控;
本负载中 store 在 DTLB 完成时 fsm 均已越过 idle → LFST 从不被翻译清空(ADR 0035 预期
"翻译时清 LFST")。这使 LFST 恒指向最近 dispatch 的 SC —— 在本负载中恰好正确(预测的
producer 就是前一次 SC),但也意味着预测的"有效期"不受翻译事件约束,且
check_inst 的 valid 几乎恒为真(F2)。

### F5:lrsc 中 forward_query 从未命中,sw 中却正常
lrsc 的 load 从不在 SQ CAM 转发(fwd_hit=0)也不等待 store 数据(fwd_waiting_data=0);
而 sw 中 fq_forwarded=32。说明 lrsc 的 load 完成走非转发路径(直接 D-Cache),
SC 数据对 D-Cache 可见之前的读窗口由 violation 检测兜底 —— 这正是预测无效的机制根因:
预测让 LR 等到 SC `executed`(数据就绪+广播),但 SC 的写回尚未对内存可见,LR 读 D-Cache
仍命中旧值 → violation 不可避免。

## 结论

- StoreSet 预测器**机制上正确预测了「SC → 下一轮 LR」依赖**(F1/F2):
  训练对精确为 (SC_PC, LR_PC),LR dispatch 时 99%+ 得到活跃预测,set_dependent 100% 生效。
- 但在 lrsc 与 sw 上**没有任何可测量的效果**(F3):周期数、violation 数在开/关预测下
  一致(或仅噪声级差异)。对 lrsc,预测没有减少任何一次错误读;对 sw,预测从未激活,
  顺序由 forward_query 承担。
- **根因线索**(F4/F5):(a) 预测的等待终点是 SC `executed` 广播,而非 SC 数据对内存
  可见;LR 随后读 D-Cache 仍可能命中旧值 → violation 由检测/重执行兜底,预测本身
  不改变这个窗口;(b) lrsc 的 load 不走 SQ 转发路径,预测无法把读重定向到 store 数据;
  (c) clear_lfst 门控异常使 LFST 生命周期不受翻译约束(ADR 0035 偏差)。

## 建议(可选,需用户定夺)

1. **核查 clear_lfst 的 `fsm=="idle"` 门控**:sq_store_cl.py:1529/1598/1645 只在
   idle→translated 转移时清 LFST;若 store 在 DTLB 完成时已越过 idle,翻译事件不会清
   LFST(与本调查实测一致)。这与 ADR 0035"翻译即清"的意图是否一致需评审。
2. **若期望预测真正生效**:需要让 load 在等待 producer 后走 SQ 转发路径(或等待到
   store writeback 对内存可见),否则预测的等待不改变读到的值,只是空耗周期。
3. **机制活跃性验证**:可用 ADR 0035 记录的 rv64ui-p-sh/sb/sd 复测(本调查的 sw 显示
   该测试中预测也从未激活,顺序由 forward_query 承担)。

## 运行记录

- 副本:src/cpu/pyo3/sa-lrsc-storeset-pymtl3(含 _ss_instrument.py 仪器化)
- 日志:src/cpu/pyo3/logs/ss_lrsc_investigation/
- 脚本:run_ss_lrsc_matrix.sh、run_ss_det1_ab.sh、run_ss_sw_contrast.sh
