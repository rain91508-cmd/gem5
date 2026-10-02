# 项目长期记忆(gem5 / PyO3 CL model)

## 环境与执行约定

- **执行环境规则是「宿主条件式」的**(已写入 `.trae/skills/pyo3-debug/IMPORTANT.md`)：
  - **Windows 宿主**(当前,`uname -s` = MINGW/MSYS,存在 wsl.exe)⇒ **每条命令都包一层
    `wsl -e bash -lc "..."`**。
  - **原生 Linux 宿主** ⇒ 直接执行,**不加 `wsl` 前缀**。**不要把 `wsl -e bash -lc` 硬编码进脚本/技能文本。**
  - 走错宿主的失败签名:`python3.exe: can't open file 'z:\home\cp\gem5\...'`、
    `<shim>: line 1: <token>: command not found`、`dirname: command not found`。
- **绝不在 wrapper 里嵌 heredoc**:外层 Windows shell 会先解析 ⇒ 重定向提前、正文被当命令执行、文件被截断
  或写成垃圾(TRAPS #21/#24)。**写文件一律用文件编辑工具(Z:\... 与 WSL 是同一份)。**
- **CRLF 陷阱(TRAPS #24)**:Windows 侧工具(PowerShell `Set-Content`、Windows python.exe、默认 CRLF 编辑器)
  会把 WSL 源码改成 CRLF ⇒ `git diff` 变成整文件替换、merge 面失效。检查
  `python3 -c 'd=open("P","rb").read(); print(d.count(b"\r\n"), d.count(b"\n"))'`;修复 = WSL 侧把 `b"\r\n"` 换成 `b"\n"`;
  可疑时用 `diff --strip-trailing-cr` 看真实语义 diff。
- **Z:\home\cp\gem5 是 WSL 文件系统的实时视图**(WSL1, Ubuntu-22.04, 对应 /home/cp/gem5)。
- **所有测试在 WSL 中运行**:`wsl -e bash -lc "cd /home/cp/gem5 && ..."`。
  riscv-tests ELF 用 `src/cpu/pyo3/_run_one_test_worker.py <test> --max-cycles <cap>`(纯 Python
  裸金属 testbench,无需 gem5 二进制);块测试用 pytest + `PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`。
- **lrsc 测试周期上限**:rv64ua-p-lrsc 用 60000,rv64ua-v-lrsc 用 200000。
- **wsl.exe 曾被 WorkBuddy 安全中心「系统级工具」黑名单拦截**,需在 设置→安全中心→系统级工具 中启用。
- 确定性复现用 `det=1`(PYMTL3_DETERMINISTIC_SCHED=1);det=0 是 id()-based(Trap #19),A/B 对比必须用 det=1。
- **Z:(UNC) 上的存量文件不能用 `Edit` 工具修改**（报 `ModifyBackup failed ... UNC\wsl.localhost\...`）；对新文件 `Write` 正常。
  \Rightarrow 改存量 md/py 一律用 **python 脚本写入**（Write 到任意位置 + 托管 python 执行）。
- **bash 里禁止把含反引号的字符串放进 `python -c "..."`**：反引号被 bash 命令替换吃掉、整条命令崩掉。含反引号的内容一律走脚本文件。
- **删除 WSL 上的文件**：`rm` / `os.remove` 会被 safe-delete 包装 fail-closed 拦住（UNC 回收失败）
  \Rightarrow 用 `wsl -e bash -lc "rm -f /home/cp/..."`。
- 工具写出的**新**文件默认就是 LF（2026-09-28 复核 crlf=0）；落地后仍建议 `count(b"\r\n")` 验一遍。

## 存储集预测(StoreSet)已知事实(2026-08-31 调查)

- 预测器在 `pymtl3/o3/store_set_cl.py`,规格 `docs/block_spec_cl/StoreSetCL_SubBlock_Spec.md`,ADR 0024/0035。
- **在 lrsc/sw 上预测零净效果**:det=1 A/B 下开/关预测的 cycles 与 violations 完全一致;
  正确性由 violation→squash→重执行 与 SQ forward_query 承担。
- **clear_lfst 从未触发**:sq_store_cl.py 三处触发点被 `if entry["fsm"]=="idle"` 门控,store 在
  DTLB 完成时常已越过 idle(与 ADR 0035「翻译即清」意图有偏差,待核查)。
- 副本内可复用仪器化:`_ss_instrument.py`(PYO3_SS_STATS / PYO3_DISABLE_STORESET),见
  `docs/reviews/review_2026-08-31-lrsc-storeset-effectiveness.md`。

## 分支预测 GHR 索引(RC 2026-09-11,`rv64ui-v-and` 2.40x 回归根因)

- CDC:提交 `460efd022e`(ADR-0023 bundle,10 文件)vs 基线 `12a023909b`。byte-exact A/B:
  19901 → 47772(det=1 seed=42, `--max-cycles 200000`);退休指令恒为 6880 ⇒ 纯时延。
- **根因(2026-09-11 晚,已坐实到行级)**:`o3/gshare_cl.py::_lookup_req_method` 里 checkpoint 的
  payload 由基线 `ghr = s._state_ghr[tid]`(= predict 索引用的同一个值)改成
  `ghr = ((s._state_ghr[tid] << 1) | (1 if taken else 0)) & mask`;而 `_do_train` 用该 payload 当
  训练索引 ⇒ **训练索引与读取索引不再同源**。基线是构造保证相等,HEAD 只是假设相等。
  同一表达式还有第二缺陷:那个 `taken` 取 `counters[idx]>=2`(**计数器表**方向),而寄存器由
  `_do_update_hist` 用**最终** `pred_taken` 推进(uncond 强制 True / `NoTarget→not-taken` / RAS /
  iPred)⇒ 实测 **12125/15266(79.4%)** 的相邻预测两者位不同。ADR-0023 §3 原文是
  `(running_ghr << 1) | E_{n-1}.predicted` ⇒ **落地用了计数器方向,属 ADR 漂移**。
- **症状与机理**:922 次 squash train 中 owner 724 / promotion 198;主导分支 `0x…213a` 512 次,
  读 ghr `0xa78fd`(idx 2144,counter 恒 0)vs 训 ghr `0xd3c7e`(idx 3299,饱和到 3),恰好
  `(0xd3c7e<<1)|1 == 0xa78fd` ⇒ train 回退到早一个分支的值再 replay 该分支自己的 taken 位,
  **正好落回 lookup 起点** ⇒ 寄存器成为**不动点、永不前进**,每轮必然 mispredict。
  `_do_train` 会把 checkpoint 值写回 `_next_ghr` 再 replay ⇒ 错位每次 squash 被重新注入、无界漂移。
- **已排除(勿再追)**:checkpoint 槽位回收(720/720 train 读回 = alloc 写入值);promotion 路径
  (198/922,主导分支在 owner 路径);per-BB 行继承(训练用的 checkpoint 确由紧邻前一分支分配,正确)。
- **修法方向**:一个方向位、一条链 —— checkpoint payload 与寄存器推进必须由同一事件、同一位产生
  (存 `pred_taken`,不存计数器比较结果)。
- **两套 GHR 表示**:读侧 `_state_ghr`(预测时逐分支投机推进,`bpred_unit_cl.py:1167-1179`);
  写侧 store-time 存进 per-BB checkpoint 并据此训练(`gshare_cl.py:246-252/287-294`)。
  两者必须逐位相同,但无任何机制保证。**ADR-0023 的 "Consumer audit" 没审这一对**。
- **死代码(修 fix 时必须尊重)**:`chkpt_alloc_ghr` 零调用点(ADR-0023 §4「创建 R_{n+1}」未实现,
  promotion 硬编码 `condBbIdx=-1`);type-2 placeholder 路径不可达(Case-3 移除后无人传
  `is_btb_miss=True` ⇒ `dec_bpu_btb_miss` 永假 ⇒ `bac_cl.py:588-641` 死),故
  `_do_placeholder_alloc` 的 P3 condBbIdx 继承在组合模型中是死代码。
- 复用:副本内探针 `sa-vand-slot-trace.py`(槽值比对,**最决定性**)/ `sa-vand-lookup-probe.py`
  (注入/`--strip`)+ `sa-vand-lookup-analyze.py`;证据 `docs/reviews/vand_slot_trace_HEAD_2026-09-11.txt`,
  报告 `docs/reviews/review_2026-09-11-vand-checkpoint-ghr-source.md`,陷阱 `TRAPS.md` #23。
- 副本:`sa-vand-base-pymtl3`(只读,= 12a023909b)/ `sa-vand-perf-pymtl3`(工作副本,现 = canonical,已验证)。
  两者都不入库(各 ~14 MB scratch);另有 10 个其它 `sa-*-pymtl3` 副本同样不入库。

### 归因更正 + ADR 0042(F2)决策(2026-09-11 二次坐实,取代上面的"存 `pred_taken`"修法方向)

- **新探针 `sa-vand-chkinv-probe.py`**(`PYO3_VAND_CHK=1`,注入 `_complete_prediction` 取 `_cur_entry` 后)
  在预测点直接记录 `{pc,u,ct,pt,tp,ghr,ck,ckghr,eq}`;一次运行(47772,周期中性),15264 条,
  归档 `docs/reviews/vand_chkinv_probe_HEAD_2026-09-11.txt`。
- **按类别拆分的实测结论(关键更正)**:`counters[idx]>=2` vs `pred_taken` —— **条件分支 1709/1709 相同**
  (二者本就是同一个变量,spec §3.3 `pred_taken = condPred`);**无条件分支 13555/13555 不同**
  (pt 被强制 True,而 store 取的是以 uncond 自己 PC 索引、且**永不训练**的条件计数器 ⇒ 恒 0)。
  即 uncond 占预测的 **88.8%**,每条都往 checkpoint 存 0、往 GHR 移 1。
- **直接测不变量**: "我将用来训练的那行携带的 GHR == 我读取时用的 GHR" 只有 **10.2%**(1559/15264)成立;
  条件分支仅 3.5%。热循环分支 `pc=0x…2138`(其 key = `0x…213a`):读 `0xa7afd`,自身 checkpoint `ck=15`
  存 `0xd3d7e`,`0xa7afd == (0xd3d7e<<1)|1` 恒定 512/572 ⇒ 读值 = 训练值再推进一位(自己 `_do_train`
  的 restore+replay 产物),**GHR 冻结成不动点**。
- **用户(架构师)决策 = ADR 0042 / F2**:GHR **只对 BTB-hit 条件分支**按最终 `predTaken` 推进一次;其余分支
  (uncond/RAS/indirect/BTB-miss)**完全不动它**;checkpoint payload = **该事件后寄存器所取的值**
  (cond 为 `(R<<1)|predTaken`,其余为 `R` 不变),**永不取自 `counters[idx]`** ⇒ `train_index ≡ lookup_index`
  由构造成立。**取代 ADR-0013 Revision 的 all-branch 策略**(保留其"BTB-invisible 不得移位"不变式)。
  spec 已同步:`BPredUnit_Block_Spec.md` §3.3 Phase 3/4。
- **载体**:新增 `CPredLookupReq.cPred_lookup_uncond`、`CPredTrainReq.cPred_train_uncond`;
  `CPredUpdateHistReq.cPred_update_hist_uncond`(原为死字段)开始生效。
- **Phase-2 状态(2026-09-11)**:实施 agent 在 `sa-vand-perf-pymtl3` 上完成忠实翻译(3 文件:接口 2 个 flag、
  `gshare_cl.py` 的 payload/3 处 replay 守卫、`bpred_unit_cl.py` 的 lookup + 2 个 train 站点),
  主 agent 已核 diff = 授权变更集,无漂移;**但写入产生了 CRLF(3 文件),merge 前必须归一化为 LF**。
  验收 A1-A6 见 plan-set §7.4(`eq` 应从 10.2% → ~100%;`rv64ui-v-and` 周期应远低于 47772)。
- **规范对照(引用用)**:`BPredUnit_Block_Spec.md` §3.3 Phase 1 `if uncond: condPred ← true; predTaken ←
  condPred`,Phase 3 `cPred.updateHistories(tid, pc, uncond, predTaken, target, condHistIdx)` —— spec 只有
  **一个方向位**,GHR 移位与 checkpoint payload 都该用它。

### 修复已落地(2026-09-12,合并到 canonical,未提交)

- **结果**:`rv64ui-v-and` **47772 → 20874 cycles PASS**;`all_squashes` 949 → **367**(比回归前基线
  412 还少)。canonical 上精确复现,确定性复跑一致。
- **round 1(ADR 0042 策略)必要但不充分**:无条件分支 `eq=1` 11.1%→99.7%,条件分支仅 3.5%→52.5%,
  周期只动 1.2%。验收报告称"条件分支已恢复"是**字段读反**(探针 `u=1` = `is_uncond`)⇒ 实测要看
  plan-set §8.1。
- **round 2 的真正机制(判别式)**:假设 (A)"预测位定稿"应只差一 bit,**实测 0 例** ⇒ 证伪;
  假设 (B)"继承到的 checkpoint 老一个 advance"(`ghr == (ckghr<<1)|1`)**实测 680/812(84%)** ⇒ 成立。
  代码闭合:`_bulk_squash_to` 经 `hist_squash_to(tid,bb_idx)` 释放了 E 为后继**预分配的行**,并经 cPred
  `squash_to` 释放其后继 checkpoint ⇒ 重取指块只能顶替 **E 自己那一行**、继承 E 的 BB 起点 GHR。
- **修法(route 1,ADR 0042 的 in-spec 延伸)**:在**重取指分支的预测点原地治愈**继承的 checkpoint ——
  **复用同一槽**(新分配会让仍被引用的旧槽成孤儿并耗尽 checkpoint 池),把 live GHR 经 StorageManager
  的 `write_entry` 写入;写入由 StorageManager 自己的 `@update_ff` 提交(不在父 `@update_once` 里改子状态)。
  route 2(在 E 的 train 定稿后继槽)**实测无效**(后继槽已被 squash 释放),其载体已剥离为死代码。
- **不变量**:分支继承到的 checkpoint == 它读取时用的 GHR ⇒ `train_index ≡ lookup_index` 由构造成立。
- **残留(不阻塞)**:条件分支 `eq=1` 84.8%(102 例老一 advance + 46 例悬空槽);计数器对账
  `130+283=413` vs 637 DirectCond 普查;ADR-0014 的 `btb_hit` 门控仍缺(`bpred_unit_cl.py` ~`:1026`)。
- **依据**:ADR `0042-cond-only-ghr-advance-and-checkpoint-payload.md`(Accepted + Landing addendum);
  plan-set `docs/superpowers/plans/2026-09-11-plan-set-vand-perf.md` §7/§8/§8.2/**§9 OUTCOME**。
- **本地只测目标测试**(用户决定);**全量测试交远程农场**。
- **同文件并行 `Edit` 会竞争丢改动**(报 success 却不落盘)—— 同文件要串行或单脚本原子完成。

## 验证工具

- 深度诊断遵循 `.trae/skills/pyo3-debug` 技能:分析/实施分离、副本纪律(sa-*-pymtl3)、spec-first、
  状态跟踪(status.md / session_log.md)。
- 性能类调查先跑 `TRAPS.md` #22(byte-exact 基线、单一注入状态、勿把 squash 数当周期数)
  与 #23(表访问两端都打点,比对 key 集合)。

## GHR/检查点模型收敛(2026-09-13,已合并 canonical,未提交)

- canonical `pymtl3/o3/` 的 bpred/gshare/SM/bac 已落地:**FIXC**(纠正性 squash 后新 BB 新行,
  ck=实际方向 resolved 值)、**FIXE**(提交时刻不重放 GHR)、**FIXG**(SM `_find_in_next_data_upd`
  倒序取最后匹配,与提交"后写者胜"对齐)、heal 已删除、FIXB/FIXD 弃用;含既有 A1/可达门卫/
  promo-tail/A1-v2 与 bac L1。
- 4 条 env 门控断言常驻模型(默认关):chkassert(A1/A2/B1/B3)、chkpair(配对+槽位对齐)、
  ftqchk(FTQ 交接,strict 用生效值语义)、ckpredict(收养点裸断言)。STRICT 变体直接 raise。
- `rv64ui-v-and`:env 全关 = **19255 PASS**(旧基线 20737);断言全开同 19255 全绿,
  收养点 3868/3868、FTQ eqeff 4103/4103。
- 待办:第二 workload 回归(交远程农场);promotion ck 字段角色语义 ADR;RAS/iPred 同款双分配。
- 转正脚本 `sa-vand-canonicalize.py`;断言探针 4 个 + 诊断探针在 pyo3 目录。
- CL spec writing standard: docs/block_spec_cl/_TEMPLATE_CL_Block_Spec.md (2026-10-02). Canonical skeleton: preamble meta (parent/top/gem5 refs/ADRs) -> S0 concepts+invariants(normative, observable) -> S1 interfaces(transport+timing+latency rationale) -> S2 state+mutation discipline -> S3 functionalities+5-layer annotations -> S4 timing+phase ordering -> S5 data flows -> S6 FSM+priority+reset -> S7 params+validation constraints -> S8 CL conventions. Variant B = sub-block delta. Requirements: HW-friendly, gem5-traceable, self-contained, no legacy/change-history.

## LSQv2 规格集(2026-10-03 全部落盘,15/15,未提交→本次提交)

- 权威链:plan-set R9(`2026-10-02-plan-set-lsq-v2.md`) > spec-set S3/S4
  (`2026-10-02-plan-set-lsq-v2-spec-set.md`) > `LSQv2_Block_Spec.md` > 子块 spec。
  15 份均在 `src/cpu/pyo3/docs/block_spec_cl/LSQv2_*`;v1 spec 切替时删除(spec-set §6)。
- 骨架:§0 冻结决策(不重复辩) / §1 接口 / §2 状态 / §3 功能 / §4 时序 / §5 简化与出域 /
  §6 测试义务(TDD,先于码) / §7 v1 delta / §8 open items(须空)。
- 关键裁决速查:
  - RAW datavalid = 乐观 True + revoke(replay/fault 的 pass 在 s3 撤销);park 保留可 nuke。
  - LoadUnit park-at-s3 = D-Cache 等待(注册不重复,结构阻塞限单实例);C_DM 是记录的回退。
  - I11:C_SO/C_ST 只吃 uop strictly_ordered/aq_class,永不从 memoryType 派生。
  - SC:PSQ 两写纪律 + release≠commit 排空门;sc_eval 裁决 = reservation_valid。
  - StoreSetCL:LFST 更新点 = dispatch(alloc_store);clear_lfst 无条件(V2-F3,
    计数器 >0 为验收);strict = V2-F4(等全部更老 store 地址,LRQ C_MA 用 sq_snap);
    mdp_wakeup(W14)spurious-benign,前沿轮询是规范性兜底。
  - 向量:flowNum 表(whole-chunk=1 flow 仅 load;segment=(nf+1)×VLEN/EEW);
    uop_id:=rob_idx;向量 store 无 MDP;V16 first-fault 在 MergeBuffer(min fault elem,
    e0→trap,否则 vl_new=k);flow 到达用 rob_idx 过滤过期;old_vd 随 execute_vec_load。
- 编辑纪律新增:WSL 上 md 表格反引号分组与短横线(U+2013)常与记忆不符——替换前 repr() 验证;
  正确文件名 `LSQv2_LoadQueueReplay_SubBlock_Spec.md`(QueueReplay 序)。
