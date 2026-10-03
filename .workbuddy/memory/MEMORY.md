# 项目长期记忆(gem5 / PyO3 CL model)

## 环境与执行约定(高频,必读)

- **宿主条件式执行**:Windows 宿主(当前,MINGW/MSYS + wsl.exe)⇒ 每条命令包一层
  `wsl -e bash -lc "..."`;原生 Linux 宿主 ⇒ 直接执行。**不要把 wsl 前缀硬编码进脚本。**
  失败签名:`python3.exe: can't open file 'z:\...'`、`dirname: command not found`。
- **绝不在 wrapper 里嵌 heredoc**(TRAPS #21/#24)。写文件用文件编辑工具。
- **CRLF 陷阱(TRAPS #24)**:改 WSL 源码前必查 `count(b"\r\n")`;修复 = 把 `b"\r\n"` 换成 `b"\n"`。
- **Z:(UNC) 上:存量文件 `Edit` 会失败**(`ModifyBackup failed ... UNC\wsl.localhost\`),
  新文件 `Write` 也可能偶发设备错误 ⇒ **一律「Write 到 Temp + 托管 python 复制」**;
  删除用 `wsl -e bash -lc "rm -f /home/cp/..."`(safe-delete 会 fail-closed)。
- bash 里 `python -c "..."` **禁止含反引号**(被命令替换吃掉)⇒ 走脚本文件。
- 测试全在 WSL:`wsl -e bash -lc "cd /home/cp/gem5 && ..."`。
  riscv-tests 用 `src/cpu/pyo3/_run_one_test_worker.py <test> --max-cycles <cap>`
  (lrsc: rv64ua-p = 60000, rv64ua-v = 200000);块测试用 pytest +
  `PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`。
- 确定性复现一律 `det=1`(PYMTL3_DETERMINISTIC_SCHED=1);A/B 对比禁用 det=0(Trap #19)。
- **同文件并行 Edit 会竞争丢改动**(报 success 不落盘)⇒ 串行或单脚本原子完成。
- md 表格的反引号分组、U+2013 短横线常与记忆不符 ⇒ 替换前先 repr() 验证。
  易错文件名:`LSQv2_LoadQueueReplay_...`(是 QueueReplay 不是 ReplayQueue)。

## 验证工具

- 深度诊断遵循 `.trae/skills/pyo3-debug`:分析/实施分离、副本纪律(sa-*-pymtl3)、
  spec-first、状态跟踪(status.md / session_log.md)。
- 性能类调查先跑 `TRAPS.md` #22(byte-exact 基线、勿把 squash 数当周期数)、
  #23(表访问两端都打点,比对 key 集合)。
- CL spec 写作标准 `docs/block_spec_cl/_TEMPLATE_CL_Block_Spec.md`(2026-10-02)。
  骨架:元信息 → §0 概念+不变量 → §1 接口(传输/时序/延迟理由)→ §2 状态+变更纪律 →
  §3 功能(5 层标注)→ §4 时序 → §5 出域 → §6 FSM → §7 参数 → §8 CL 约定。
  要求:HW 友好、gem5 可追溯、自包含、不留变更史。

## LSQv2 规格集(2026-10-03 落盘并提交 b917b09bd6)

- 权威链:plan-set R9 > spec-set S3/S4 > `LSQv2_Block_Spec.md` > 子块 spec。
  15 份在 `src/cpu/pyo3/docs/block_spec_cl/LSQv2_*`。骨架 §0–§8。
- 关键裁决:RAW datavalid = 乐观 True + revoke;LoadUnit park-at-s3 = D-Cache 等待;
  I11 的 C_SO/C_ST 只吃 uop 标志位、永不从 memoryType 派生;SC = PSQ 两写 +
  release≠commit 排空门;StoreSetCL 的 LFST 更新点 = dispatch、clear_lfst 无条件(V2-F3,
  计数器 >0 为验收)、strict = V2-F4、mdp_wakeup spurious-benign;
  向量 flowNum 表、uop_id:=rob_idx、向量 store 无 MDP、V16 first-fault 在 MergeBuffer。
- **2026-10-03 两份评审已回应**:`docs/reviews/response_2026-10-03-lsq-v2-spec-set-reviews.md`
  —— 84 条中 **79 接受 / 3 部分接受 / 1 驳回(F-55 CRLF 误报)/ 2 状态事实**。
  最严重 = **F-3 LRQ §3.2 `C_MA` 唤醒式写成 `∨(¬strict ∨ …)` ⇒ 非 strict 项永不等待、
  MDP 失效**(本会话 `fix_strict_mode2.py` 引入,我自己的错);次严重 = **H1 PSQ §3.5
  排空门与 no-op pop 自相矛盾**(has_exception / vec_inactive / barrier 三类死锁)。
  需升级 plan-set §7 的:H2/F-6(segment 分解违 plan §0.5.3)、F-1(冻结 execute 端口,
  需 ADR)、F-5(E4c per-flow vs per-uop)、F-10(VLEN>128 容量)。
- spec-set 状态补丁**曾被外部回退**(仍是 PLANNED S3 / Q9 HOLD),需重打。

### 架构师裁决(2026-10-03,Q-1..Q-7;详见回应文档 §8.1)

- Q-1:MDP 等待=纯性能(正确性由 violation→squash 兜底);strict=防实现 bug 的防御机制,
  **宁严勿松** ⇒ strict 只吃前沿轮询、不走 mdp_wakeup 捷径;非 strict 保留事件唤醒。
- Q-2:mask 寄存器 dispatch 时不可读 ⇒ Plan B(不占槽)不可能,Plan A(全 flow 占槽)定案;
  masked-off 的判定在 issue 期 ⇒ 每个 store flow 都发 STA bundle,vec_active=False 的
  born resolved(PSQ §2 的"dispatch info"措辞作废);mask 传输移到 execute 侧(并入 F-4/F-13)。
- Q-3:向量 store 的 PSQ 存储=**每 flow 一槽**(≤64bit+ByteMaskW),uop=numLsElem 槽挂在
  一个 VSQ 虚拟 entry 下;地址也是每 flow 一个 STA;forwarding 逐槽、同 uop 跨 flow 覆盖
  不全=C_SMF replay(无合并);vs_value 留在 StoreUnit vstd[u] 但加命名上界参数。
- Q-4:VecLSQUop 显式加 field_idx+chunk_idx(decode 说了算,LSQ 不做 mod);Indexed+Segment
  是合法 RVV ⇒ 在范围内;segment 三种寻址公式分模式写;spike 当功能级 gold model。
- Q-5:**F-1 不解冻端口也不 sideband** —— VLQ entry 在 dispatch 锁存 pc/sq_snap/ss_dep
  (内部状态,Block §3.6),LoadUnit 经 lq_idx 读;v1 的 execute_load 本来就不带 pc(从 entry 取)。
  冻结签名零改动、无 ADR。
- Q-6:youngest_seqnum 升为权威,retire_pos 降级为 advisory 断言水印;VSQ retire walk 改按
  rob_idx 前缀走(entry 本就带 rob_idx);冻结签名不动,记一条语义 delta。
- Q-7:v1 切换日删除不放行 ⇒ M11 修法 = Block §3 附录完整重述冻结面(签名/bundle/FaultInfo)。

- **第二轮修正(Q-3/Q-5/Q-6 追问,2026-10-03)**:
  * Q-3:STD 递送环的节奏旋钮 = **VStoreDataPorts**(F-46 的具体修法),FlowIssueRate 只管
    flow issue(地址侧进流水线);vstd 上界参数化,反压 = ReadOperand 路调用停顿。
  * Q-5 修正:**预测锁存不进 VLQ entry**(XS 原文:VLQ 不存数据不判违例,只是程序序账本),
    改放 **LoadUnit 内部 pending 表 {pc, sq_snap, ss_dep} 按 lq_idx 键**,dispatch router
    经自由内部接口写,首 execute 消费,完成/冲刷释放。ss_dep 的作用 = 把 dispatch 期的 MDP
    预测存活到首 execute(access gate 判 C_MA);StoreSetCL 记等待者就是被退役的 v1
    dependents 模型。HW 侧应随 uop 过 IQ(XS 式),LSQ 侧表是 IQ 冻结下的 CL 替身。
  * Q-6:XS 实测(§VLQ L316-342):完成乱序、**释放按序且完成驱动(非 ROB 提交驱动)**,
    每拍 ≤CommitWidth=8 步;ldWbPtr:=deqPtr 给 RAR/LRQ;XS PSQ 出队跳过向量 inactive 项。
  * **新规范约束:seqnum 不得出现在功能代码**(匹配/游走/仲裁/负载键一律 rob_idx /
    lq_idx / sq_phys_idx / (cluster_id,iq_local_id) / tid;seqnum 仅作冻结签名透传)。
    XS 规格中 seqNum 出现 0 次;v1 insert_load 同时带 seqnum 与 rob_idx,二者非同一标识。
    commit 端口 youngest_seqnum 语义重定义为 youngest rob_idx(签名不动,§7 记 delta);
    Block §7 加验收行 "grep seqnum in functional code = 0"。

## StoreSet / 分支预测(已完成并落地,备查)

- **GHR 根因与修复(2026-09-11~13,已合并 canonical)**:`gshare_cl.py` checkpoint payload
  曾取 `counters[idx]>=2`(计数器方向)而非最终 `pred_taken` ⇒ 训练索引 ≠ 读取索引,
  GHR 冻结成不动点,`rv64ui-v-and` 19901→47772。ADR 0042 决策:GHR 只由 BTB-hit 条件分支
  按最终 `predTaken` 推进;payload = 该事件后寄存器所取值。修法 = 在重取指分支预测点
  **复用同一槽**经 StorageManager `write_entry` 治愈继承的 checkpoint(route 1;
  route 2 实测无效)。结果 47772 → **19255 PASS**,all_squashes 949 → 367。
  环境门控断言常驻(默认关):chkassert / chkpair / ftqchk / ckpredict(+STRICT 变体)。
- **StoreSet 零净效应(2026-08-31)**:lrsc 上开/关预测 cycles 与 violations 完全一致,
  正确性由 violation→squash 与 forward_query 承担;`clear_lfst` 从未触发(v1 被
  `fsm=="idle"` 门控)⇒ V2-F3 改为无条件。

## LSQv2 第三轮裁决速查(2026-10-03,已落盘回应文档 §8.3)

- **Q-8**:v2 cycle 不保证同 v1,期望 ±10%;超窗=开 investigation ticket(不 block 合并)。
  Block §7 加 report-only 性能窗(test perf_window_v1.py);F-11 StoreSetCL 验收改窗口制。
- **Q-9**:PMA 来源——module 级测试=手写真值表 oracle;core 级 ELF 测试=从 ELF 段/链接脚本
  属性取 PMA 喂 TB responder(写入 M13 DTLBProbeCL addendum)。
- **A-10**:VLEN ∈ {128,256,512} ⇒ **F-57(Gate-1 阻塞)**:ADR 0022 tag `[is_sq:1][is_frag1:1][idx:N]`
  在 VLEN=256/512 表达不了 whole-chunk 4/8 片;修法 `[is_sq:1][frag_idx:4][idx:N]`(0=非分段,1..8)。
  F-10 容量按 VLEN 三档重列(最坏 64 STA flows/uop,由 EMUL·nf≤8);F-23 mask 坐标=VLEN/8 位;
  LoadUnit §3.7 "two 8B fragments" 是 VLEN=128 硬编码,删。
- **Q-12**:F-55 REJECT 强化——正式要求评审 B 给出 CRLF 断言测量基线(commit/mtime/工具链),
  不回应则维持 REJECT;我方证据=15 v2+33 v1+模板 CRLF=0/CR=0。
- **Q-13 ⇒ F-58(Gate-1,自我发现)**:PSQ §3.7 `frontier re-base to redirect_ptr` 不健全——
  幸存更老 store(STA 未发射)被前沿跳过 ⇒ RAW 释放/strict 唤醒误真 ⇒ 漏检 RAW 违例。
  修法一行:`frontier := min(old_frontier, redirect_ptr)`(无未就绪幸存 store 时行为与现文一致)。
  XS 对照:L571 字面同跳,但有 redirectNeedClean 冻结窗护栏(L619/621);我们按 Q-1 宁严不依赖窗口时序。
  新测试 test_frontier_rebase_min.py。Block §0 新不变量 INV-RECOVER(幸存引用可解引用+前沿不越幸存未就绪槽)。
- **Q-13 引用安全论证**:per-thread dispatch 序≡rob 序 ⇒ 幸存 uop 引用 ≤ redirect 界标,新分配槽只在
  被杀区间 ⇒ 无别名;回绕由 in-flight<深度 + 距离断言兜底。引用清单:ss_dep.sq_phys_idx(LFST 死于 clear_lfst)、
  sq_snap、flow_map.phys_start、VSQ end_sq_idx、LFST 项、storeList。
- **Q-5'(XS stall/wakeup,证据=docs/top_spec/xiangshan-lsq-spec.md)**:XS=乐观执行+replay 范式——
  失败载 13 位原因进 LRQ(L414);唤醒按原因码:C_DM/C_TM 事件广播,C_MA/C_FF=前沿指针+单槽向量
  (L462: isAfter ∨ ¬strict∧stAddrReadyVec∧<physicalUpperSqIdx ∨ sqEmpty),C_RAR/C_RAW=lqFull 类;
  **XS 也有 strict 位**(L428 loadWaitStrict)⇒ F-3 修正式与 XS 逐项同构(转录 bug 非设计差);
  发射侧 mesh=storeIssueScoreBoard 每端口 4bit 移位(L437);唤醒取消 storeAddr/DataWakeupCancelVec(L473);
  MDP 注入=SSIT@Decode→LFST@Rename→Dispatch 置 loadWaitBit/waitSqIdx/loadWaitStrict→execute C_MA(L843)。
  v1 依赖向量"队列内停等"在 v2 无对应物(v2 已是 replay 范式),仅存设计溯源记录。
- **Batch-1(Q-11)**:真前置=TestbenchInjection 共享 harness(建议单列 Batch-0)。三车道:
  A 现在可动(LQSupport/VLQ/RAR/RAW);B 小修后(VSQ 待 Q-6 落盘、LRQ 待 F-3+F-7);
  C 受阻(PSQ 待 H1、向量待 F-57/Gate-2、StoreSetCL 待 F-11+Q-8)。
- 回应文档现 72627 B,CRLF=0;Gate 1 +F-57/F-58,Gate 2 +F-10/F-23 VLEN 分档。
- **文件位置陷阱**:xiangshan-lsq-spec.md 在 `docs/top_spec/`(不是 docs/ 根);硬编码路径必错,一律递归 glob。

## LSQv2 第四轮裁决速查(2026-10-03,§8.4)

- **Q-10(关键设计裁决)⇒ F-57 改判**:原修法(frag_idx:4 扩宽 tag)REJECT。根因=whole_chunk
  flow 定义本身错("one access of VLENB bytes",VectorLSQ §2 L77/LoadUnit §3.1#4 L112/§3.7 L167),
  two-fragment 机制只对 ≤16B 访问成立(≤8B 访问跨页/跨 16B bank 最多 2 片),VLEN=256/512 时 32/64B
  访问跨 3-5 个 bank,spec 在 VLEN>128 自洽性破裂——与 tag 宽度无关。
- **采纳的统一律:任何 flow(load/store)≤64bit**。UNIT_STRIDE_WHOLE = VLENB/8 个 ≤8B 对齐 flows,
  whole-chunk splice 特例全删;ADR 0005 two-fragment 仅用于非对齐/跨页 ⇒ is_frag1 1-bit 恒够,
  ADR 0022 tag 不动,F-57 移出 Gate 1 → Gate 2。
- 修改点 10 处:VectorLSQ §2 L77/§3 L112(flowNum 1→VLENB/8)、LoadUnit §3.1#4/§3.7/§6 test_vector_flow、
  MergeBuffer §2 L75/§5 L118(whole-chunk element-bit 特例删,"per-element precision NOT modeled"
  限制解除,fault 精度变 8B flow 级)/§6 test_whole_chunk、Block §2.1 L218/§3 L340;PSQ 无改动(V12)。
- 性能注记:whole-chunk uop 发射串行 1→VLENB/8 拍(FlowIssueRate=1),Q-8 ±10% 窗口必须盯向量
  whole-register 基准;超窗 fallback=加 VLoadPorts(Block §2),不是加大 flow 尺寸。
- **F-10 容量口径修正(修订 §8.3 的"64 STA flows/uop"旧 chunk 模型数字)**:flows/uop=元素数,
  element=(VLEN/EEW)·EMUL,segment=nf·(VLEN/EEW)·EMUL_seg(EMUL_seg=LMUL·nf≤8);Gate 4 重列按此。
- **Q-11**:Batch-0 采纳(TestbenchInjection 共享 harness 单列,无规格依赖):dcache responder、
  DTLB responder(PMA 真值表注入点,Q-9 形态)、det=1 调度器、module oracle 管道、Lane-A 挂接点。
  三车道:A 立即(LQSupport/VLQ/RAR/RAW)、B 修后(VSQ/LRQ)、C 受阻(PSQ/向量/StoreSetCL)。
  Gate 1 现为 F-1,F-2,F-3,F-4,F-5,F-7,H1,H2,F-58。
- 回应文档现 78200 B,CRLF=0。

## LSQv2 第五轮:scalar frag0/1 机制陈述与三个新 gap(2026-10-03,§8.5)

- **frag 机制(已核验健全)**:≤8B 访问跨 16B bank/页界 ⇒ frag0+frag1 两片,tag `[is_sq][is_frag1][idx]`
  同 idx 异 is_frag1 位。**load=per-fragment pass 模型**:head s0→s3,tail 在 head s1 后一拍注入
  s0 priority 1(死锁避免,高于 LRQ re-issue),独立翻译;head 完成时 latch hold.frag0(不写回),
  tail s3 splice(shift-merge 按 bank offset)⇒ 单 mark_committed/单写回/单 ADR 0033;
  fault merge=frag-OR;replay=first-failing cause 一次入队、whole pair 重执行;RAR/RAW 每 fragment
  自己的 key(head+tail entry pair)。**store=in-entry 模型**:head/tail 两个 STA pass 翻译,both hit ⇒
  一次单相 write_addr(paddr,paddr2,cross=True)(paddr2 存槽内,替代 XS UnalignQueue),RAW 两 payload 槽
  同 rob_idx;drain=frag0 req(is_frag1=0)→resp→frag1(paddr2,is_frag1=1)→resp→final resp 才 pop;
  forwarding 匹配两片;tail fault ⇒ has_exception 覆盖;无需 youngCrossHead。
  两形态差异根源:load 两片要各自过 8B 读端口再 pipe 内合并;store 数据是单个 ≤8B blob,槽带两个 PA 即可。
- **F-59(中,双侧,head 结局×tail 处置矩阵缺角)**:load head s1 C_TM 未 suppress tail(spec 只写 fault);
  head s2 类 replay(C_SO/C_ST/C_MA/C_FF/C_SMF)时 tail 已在 s2,drop 未定义 ⇒ 半截写回或双 enqueue
  (破 once-per-pass hard assert);store head Nack 时 tail 已注入且 hit 的合并未定义(xhold 等不来)。
  修法三句:C_TM 并入 suppress 条款;新增 tail drop 规则(下个 stage 边界,无 enqueue/mark/signal);
  store Nack/fault ⇒ drop tail 清 pending。test_misaligned 加三行+resp 同拍路由例。
- **F-60(轻)**:同拍双 cross store RAW 4 槽 vs storeAddrPorts=2 预算,推迟仲裁未定义;
  修法=超预算推迟一拍+V2-F2 边沿同步;test_raw_drive 加双 cross 行。Gate 4。
- **F-61(轻,向量)**:Q-10 统一律后 indexed 元素 flow 可 misaligned ⇒ 两 fragment pass 各达 s3 会
  双发 flow_fault/flow_data 同键(破 MergeBuffer once 语义);scalar 有 frag-OR、vector 没有。
  修法=§3.7 一句(按 scalar 路径合并);test_vector_flow 加 misaligned indexed 行。Gate 2。
- **核验过无问题**:两片机制在 Q-10 统一律下健全(≤8B 最多一 bank+一页界);committed cross 槽
  redirect 安全(I4 永不 cancel,frag1 照发);双片 forwarding;单相 write_addr;store tail-fault 合并。
- Gate 归属:F-59→Gate 3,F-60→Gate 4,F-61→Gate 2。回应文档 86629 B,CRLF=0。

## LSQv2 第六轮:单 entry vs 双地址的地址检查矩阵 + F-62(2026-10-03,§8.6)

- **结论:不是设计问题**。"每 entry 一个地址槽"的前提被两种刻意形态化解:
  (1) store=单槽双 PA(paddr+paddr2 单相写入,addrValid 一位覆盖两片,无半就绪态);
  (2) load=双 pipeline pass(各自 translate/forward_query/RAR/RAW 注册,entry 层只共享 lq_idx,
      合并语义在流水线:splice/fault-OR/once-replay)。VLQ=程序序账本,不查地址。
- **data bypass 为何单槽数据就够**:碎片是寻址拆分非数据拆分——槽持完整 ≤8B 值;槽级 full-cover
  (两片合计盖住 R)⇒ hit 按字节旋转装配(PA 断点对装配代数不可见);partial ⇒ incomplete ⇒
  C_SMF wake-on-drain 重读 TB 内存;多 store 部分叠加不 merge(XS v3 规则同款,记录性简化,
  性能项由 Q-8 窗口盯)。forwarding overlap 明确"over frag0 or frag1 byte ranges"(§3.3 L98)。
- **F-62(真 bug,Gate 3)**:跨页混合属性 store 的 frag1 memory_type 丢失——write_addr 单值字段
  (§3.1 L90),drain frag1 带 frag0 的属性(§3.5 L118);STA 两 pass 各有 E2 分类但合并无处放。
  后果:frag1 按错误 device/NC 语义写(TB responder 可观察)。load 免疫(per-pass);对齐/CBO/SC/AMO
  不跨界。修法:write_addr slot 加 memory_type2(配对 paddr2,valid iff cross),drain 分片取用,
  E3/Block §5 编码同步;test_drain 加跨页混合属性行。
- 地址检查矩阵至此闭合:forwarding/RAW/前沿/drain/bypass 装配全部已规定+测试钉死。
  回应文档 92129 B,CRLF=0。

## LSQv2 第七轮:XS 单地址槽与非对齐处理对照(2026-10-03,§8.7,信息性无新 finding)

- **XS SQ entry=单地址槽**(L588-589):paddr=Cat(paddrHigh,vaddr[11:0]);paddrHigh 注明"跨页第二地址
  除外,见 UnalignQueue"。无第二 PA 字段,一槽恰出一 PA。
- **XS 非对齐三层**:load=流水线内拆分(v3 无 MisalignBuffer,C_MF 恒假+TODO;crossBank 含跨页;tail
  s1 生成+强制重翻 TLB+最高优先级注入;头尾独立走流水线,头 s4 保持回 s3 拼接:数据移位/异常取或/
  重发原因合并/唤醒写回取与;尾无法注入头转快速重发;LRQ 头尾占一对 entry,L377 保守判满);
  store 同页跨 16B=cross16Byte 标志,出队时 port1 地址推导(+16,L634);store 跨页=第二 PA 外置
  UnalignQueue(深度 2,{paddrHigh,sqIdx},地址就绪队头按序入队,youngCrossHead 保证,L258/640/216)。
- **单槽地址检查**:VA 16B 相对坐标+"跨 16B Store 的下一 16B"对称匹配规则(L647)——第二 range 是规则
  不是字段;s2 物理校验 matchInvalid 兜底(L648);**跨页前递直接拒绝** forwardInvalid→C_SMF replay
  (L260/687,C_SMF 唤醒=跨页 store 出队,L469)。"v3 不支持跨页前递"。
- **v2↔XS 对照**:XS 用四个机制(UnalignQueue/youngCrossHead/matchInvalid/跨页前递禁令)保窄槽;
  v2 用槽内 paddr2 换来 PA 精确匹配+跨页前递支持,代价=合并槽字段完整性税(F-62 memory_type2 是
  第一张也是当前唯一未付的账单)。XS LRQ 头尾对 entry vs v2 单 entry(F-59 测试覆盖)。
  两表示自洽,无新 finding;v2 无 UnalignQueue/youngCrossHead 已是 §5 记录性简化。
- 回应文档 +§8.7 后约 97.5KB,CRLF=0。

## LSQv2 对齐修正已应用(2026-10-03,§8.8)

- 26 处编辑落进 6 份规格,全部唯一性断言+CRLF=0 验证:
  VectorLSQ(6):flowNum WHOLE 1→VLENB/8、寻址 base+8·slice、逐片字节键、load-only 理由刷新
  (V12 过时,EEW=8 unit-stride store 可表达)、test 行、whole_chunk 位从 vec_flow payload 退役。
  LoadUnit(7):§3.1#4/§3.7 whole-chunk 特例退役(普通 ≤8B slice flows);§3.6#4 扩到 C_TM;
  新 §3.6#7 head replay⇒tail 下个 stage 边界 drop;§3.7 misaligned 向量 flow 碎片合并(F-61);
  payload 位退役;两 test 行扩展。MergeBuffer(3):逐片写+element bits 按覆盖;§5 精度限制解除;
  test_whole_chunk 重写。Block(3):numLsElem 公式、§6.4 寻址、E3 cross store 逐片类型句。
  PSQ(3):write_addr 加 memory_type2(配对 paddr2)、字段表、drain frag1 用 memory_type2。
  StoreUnit(4):§3.6#2 双分类+F-60 RAW 推迟、新 §3.6#5 head Nack/fault⇒drop tail(F-59 store 半)、
  两 test 行扩展。
- 未动(非对齐):F-58(Gate 1 仍开)、F-10 容量表/I2 audit(Gate 4)、F-11 措辞、H1/F-1/F-3 族。
- 回应文档含 §8.8 应用记录表。
