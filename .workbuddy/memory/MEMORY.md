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

## LSQv2 规格集 — 现状(2026-10-06)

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
- 评审记录:`docs/reviews/response_2026-10-03-lsq-v2-spec-set-reviews.md`(84 条)、
  `response_2026-10-05-gate2-cflow-spec-reviews.md` + 两份 review + 五份 fixlog、
  `analysis_2026-10-03-lsq-v2-{A,B,C}-*.md`。历史细节查这些,不复写到记忆。

## StoreSet / 分支预测(已完成,备查)

- **GHR 根因修复(ADR 0042,已合并)**:checkpoint payload 曾取计数器方向而非最终 `pred_taken`
  ⇒ 训练/读取索引不一致,GHR 冻结。修法=重取指预测点复用同一槽经 StorageManager
  `write_entry` 治愈继承 checkpoint。结果 `rv64ui-v-and` 47772 → 19255 PASS,squash 949→367。
  环境门控断言(默认关):chkassert / chkpair / ftqchk / ckpredict(+STRICT 变体)。
- StoreSet 预测=纯性能(正确性由 violation→squash + forward_query 兜底),lrsc 上零净效应。
