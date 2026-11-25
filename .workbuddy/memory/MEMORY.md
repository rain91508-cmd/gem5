# 项目长期记忆(gem5 / PyO3 CL model)

> 压缩版(2026-10-06)。历史裁决细节以仓库内文档为准,此处只留约定与指针。

## 环境与执行约定(高频,必读)

- **宿主条件式执行**:Windows 宿主 ⇒ 命令包 `wsl -e bash -lc "..."`;原生 Linux ⇒ 直接执行。
  失败签名:`python3.exe: can't open file 'z:\...'`、`dirname: command not found`。
- **WSL 的 UNC 挂载会掉**(`The specified network name is no longer available`)。此时改用
  **git bash 直接跑 `cd /z/home/cp/gem5 && git ...`**(可工作);文件读写用编辑工具。
- **Z:(UNC) 上 Edit 存量文件常失败**(`ModifyBackup failed ... UNC\wsl.localhost\`)⇒
  「Write 到 Temp + 托管 python 复制」;删除用 wsl rm。
- 绝不在 wrapper 里嵌 heredoc(TRAPS #21/#24);bash `python -c` 禁止含反引号。
- **wsl -e bash -lc "..." 内嵌 python 时禁止出现 ${}** => 外层双引号触发 bad substitution,
  整条命令失败。解法:脚本先用 Write 写成 .py,再 python3 xxx.py(跑完 wsl rm 删掉)。
- **用户要求:git / shell 一律走 WSL,路径 /home/cp/gem5**(git bash 直跑 UNC 偶发 fatal)。
- **交付长中文 Markdown 前必扫同形字符**:生成过程会混入西里尔/格鲁吉亚/泰文字符、
  模板占位符,以及个别英文词顶替中文词。交付前跑一遍「非 CJK 非标点字符」扫描 + 人工通读。
- CRLF 陷阱(#24):改源码/规格前查 `count(b"\r\n")`,交付前必验 CRLF=0/CR=0。
- 确定性复现一律 `det=1`(PYMTL3_DETERMINISTIC_SCHED=1);A/B 对比禁用 det=0(Trap #19)。
- 同文件并行 Edit 会竞争丢改动 ⇒ 串行。替换前先 repr() 验证(反引号分组/U+2013 易错)。
- 易错文件名 `LSQv2_LoadQueueReplay_...`(QueueReplay 不是 ReplayQueue);
  xiangshan 规格在 `docs/xiangshan/`(原 top_spec),硬编码路径必错。

## 工作流

- 深度诊断遵循 `.trae/skills/pyo3-debug`:分析/实施分离、`sa-*-pymtl3` 副本纪律、spec-first、
  status.md + session_log.md 状态跟踪。主 agent 只编排,不亲自分析。
- CL spec 骨架标准 `docs/block_spec_cl/_TEMPLATE_CL_Block_Spec.md`:
  §0 概念+不变量 → §1 接口 → §2 状态 → §3 功能 → §4 时序 → §5 出域 → §6 FSM → §7 参数 → §8 CL 约定。
  要求:HW 友好、gem5 可追溯、自包含、**不留变更史**(作废处只留一行 supersession note)。
- 性能类调查先看 TRAPS #22(byte-exact 基线)、#23(表访问两端打点)。

## LSQv2 规格集 — 现状(2026-10-07)

- 15 份规格 `src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md`。
- **权威链:ADR 0043(`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-*.md`,
  Q1–Q40 + R1–R6)> plan-set Rev S3 > Block spec > 子块 spec。**
- 已落盘:commit `edcbfe4d96`(ADR 0043 + Gate-2 全量改写)、`343ccf84b6`(Gate-2 两评审修复 + R5/R6)。
- **ADR 0043 已作废的旧模型**(禁止再引用):per-flow PSQ 槽、marker bundle、born-vec_inactive、
  槽内 `paddr2`/`cross`、LRQ==VLQ、st_data_ready_vec、whole-chunk splice、F-59/F-60/F-61/F-62 修法、
  seqnum 作功能键。现行模型 = **cflow(≤64B line 合并)+ free-list PSQ + ORB + NSQ +
  VSQ-id 年龄矩阵 + 可见性前沿**。
- 仍有效的常青裁决(未被 0043 覆盖):Q-1 宁严勿松(strict 只吃前沿轮询);Q-8 ±10% 性能窗;
  Q-9 PMA 来源(module 级=手写 oracle,core 级=ELF 段属性);V2-F3 clear_lfst 无条件;
  C_SO/C_ST 只吃 uop 标志位;**seqnum 不得出现在功能代码**(键一律 rob_idx/lq_idx/
  sq_phys_idx/(cluster_id,iq_local_id)/tid)。
- **2026-10-07 综合评审(只读,基线 eabc1d9e62)**:采取 Phase 1 编排、11 个并行分析单元
  (A0 ADR 权威 + A1–A8 分组保真度 + A9 跨文件一致性 + A10 自包含/模板合规)。
  结论:**机制内核忠实落地**(作废旧模型全集合 0 功能残留、15/15 CRLF=0),
  但 **「ZERO OPEN FLAGS」不成立** ⇒ 去重后 B 17 / M 39 / m 41。
  总报告 `docs/reviews/review_2026-10-07-lsqv2-spec-comprehensive.md`,单元明细在
  `docs/reviews/_lsqv2_comprehensive_2026-10-07/A0..A10-*.md`。未经架构师裁决队列(报告 §7)
  前不应进入 Phase 2。
- **2026-10-20 独立综合评审(只读,基线 ce6fd93f58,主代理直读、未用子代理产出)**:
  五维(一致/清晰/自包含/自洽/重复冗余)。四个 gate 全 PASS(live=0、38 行 70 比对 0 mismatch、
  139 clean、41 clean;transport_census 因无 pymtl3 模块不可用);死链 0/97、CRLF 15/15=0、
  已删 token 无规范性残留。残余缺陷是 **gate 结构上看不见的传播/登记卫生类**:B 0 / M 2 / m 6。
  M1: Block §6.2 step6+§8 M3 "两个触发" 未跟进 §20 G-42 第三着陆(VSQ §3.2 #1a 已带);
  M2: ADR Application state 段内 per-entry retired-state 同时列"未着陆/已着陆"(7801354189 已落地)。
  m: MB §8 #10 引用已废 gathered bytes、`boundary_pos`/`xlate_epoch` 一词两义、
  TB:186 悬空引用、TB:133 U+2011 同形字符、Parent §6 行号漂移。
  报告 `docs/reviews/review_2026-10-20-lsqv2-spec-set-independent-comprehensive.md`。
- **2026-11-25 独立综合评审(只读,基线 3c6e7dfbab,主代理直读、未用子代理、
  未读其他 reviewer 报告)**: 15 份 / 5293 行 / 2.84 MB。结论:机制主干自洽且硬件可表达,
  但**不能判定为已验证的功能正确**;发现 B 2 / M 7 / m 3。客观 gate 全 PASS
  (15/15 CRLF=0、97 链接 0 死链、44 种非 CJK 字符合法、占位符 0)。
  B1: I8 red-tests-first 未满足(279 个被点名测试,主测试树仅 2 个 / 全仓 3 个);
  B2: store 可见性与 barrier/CBO 排序证明外包给 L1D Sbuffer(ADR 0045),
  而 Block §0 I10 声明 LSQ 内无 Sbuffer、TB §4 无对应断言;
  M7: **ADR 0043 正文 41 行 / 46 处把 2026-11-01 ORB 删除误标为 ADR 0044**
  (0044 实为 D-Cache 请求普查,0058 才是 ORB 删除;0058 在 0043 中 0 次、
  在 15 份规格中 240 次);M6: 非 2 幂深度(VLQ/LRQ 120、RAR 96、RAW 56)下
  `ptr mod depth` 与「低 `IdxW` 位即槽」不自洽。报告
  `docs/reviews/review_2026-11-25-lsqv2-spec-set-independent-comprehensive.md`,
  中间产物在 `.workbuddy/tmp/lsqv2_independent_2026-11-25/`。
  **注意**:上文「现行模型 = ... + ORB + ...」中的 ORB 数组已由 ADR 0058 删除,
  仅保留 `ORBSize` 过预留参数(ORB 数组不再是现行结构)。
- **方法论裁决(建议)**:按文件分波(per-file wave)修订在结构上无法保证跨文件传播,
  每一次跨文件核对单元都抓到了同形态缺陷。建议改为 **per-ruling checklist**:
  每条裁决自带「必须出现的文件清单」,以此交付。
- 评审记录:`docs/reviews/response_2026-10-03-lsq-v2-spec-set-reviews.md`(84 条)、
  `response_2026-10-05-gate2-cflow-spec-reviews.md` + 两份 review + 五份 fixlog、
  `analysis_2026-10-03-lsq-v2-{A,B,C}-*.md`。历史细节查这些,不复写到记忆。

## StoreSet / 分支预测(已完成,备查)

- **GHR 根因修复(ADR 0042,已合并)**:checkpoint payload 曾取计数器方向而非最终 `pred_taken`
  ⇒ 训练/读取索引不一致,GHR 冻结。修法=重取指预测点复用同一槽经 StorageManager
  `write_entry` 治愈继承 checkpoint。结果 `rv64ui-v-and` 47772 → 19255 PASS,squash 949→367。
  环境门控断言(默认关):chkassert / chkpair / ftqchk / ckpredict(+STRICT 变体)。
- StoreSet 预测=纯性能(正确性由 violation→squash + forward_query 兜底),lrsc 上零净效应。
