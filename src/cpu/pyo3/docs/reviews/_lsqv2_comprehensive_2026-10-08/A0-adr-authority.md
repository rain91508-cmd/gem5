# A0 — ADR 0043 权威层：裁决清单与自洽审计

Baseline: 27a31556db（git HEAD，worktree clean，2026-10-08）
审查对象：`superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`（交付态，281 行）
只读审查；本文件是唯一被写入的产物；未改动 `docs/` 下任何其他文件。
（注：写入前已将同路径既有内容备份为 `A0-adr-authority.PREEXISTING.md`，因本次会话 Write 工具受 WSL 备份错误未能落盘。）

## Summary (≤10 lines)

- ADR 0043 的规范记录是 **§12–§20 + CONTEXT.md 术语记录**；§1–§11 的设计叙事被 line 5 明文剥夺独立规范效力，但其内部仍含 11 段机制裁决，且**无任何一处给出 Homes 条款** → 本单元最严重的一类缺陷（M-1）。
- 共清点 **~95 条规范裁决**（§1–§11 ×11、§12 ×4、§13 ×2+1 不变量、§14 G-1…G-13 +5 修正、§15 ×5、§16 ×9、§17 ×~30、§18 ×3、§19 ×2、§20 M1–M6 + ~19 条协调/结构裁决 +1 流程裁决）。
- **B 级 3 项**：§13 R5 被 §20 M1 证伪但未在 R5 原址标注（只读 §13 会实现有洞的转发条件）；§15 R1 被 §20 M2 证伪其关键假设但原句仍保留错误措辞；UQ 删除虽已标三处 superseded，但 plan-set:374 与 ADR §2.3 措辞仍残留 UQ 语义（权威层自相矛盾）。
- **M 级 ~14 项**：§1–§11 无 Homes；§13 R5 无显式 Homes；G-10 原址未标被 §15 R1 取代；plan-set 与 ADR 的 UnalignQueue 分歧；line 7 与 line 215 的 spec 开放态矛盾等。
- 可枚举性：**现在基本可作为评审基线**——裁决已用稳定 ID 逐条编号（§12 Rn / §14 Gn / §16–17 gn / §18 / §19 / §20 Mn + 命名协调）；残留歧义见 §4。
- 残余开放项（权威层）：ring-distance `<VSQSize/2` 仅 ASSERT 非定理；`sq_snap` 代际标签替代仍可选；[ring-distance-sizing] 登记为未决架构项。

---

## 1. Ruling checklist（裁决清单表）

列：ID | 单行规范内容 | Homes（应出现文件） | Homes 是否声明 | 备注
> “Homes 是否声明”= ADR 是否在该裁决处给出 “Apply/State in/Homes:” 条款。未声明即记“否”。

### 1.1 §1–§11 机制叙事（line 5 称其“无独立规范效力”，但含机制裁决且无 Homes）

| ID | 单行内容 | Homes | 声明? | 备注 |
|---|---|---|---|---|
| MEC-1 | §1 指令→LMUL uop→flows→cflows 拆分；Vector-STA 按行合并 cflow | LSQv2_* 全部相关 spec（Block/StoreUnit/LoadUnit/VectorLSQ/PSQ/LRQ/VSQ/VLQ） | **否** | line 5 剥夺规范效力 → 锚点缺失（M-1） |
| MEC-2 | §2 PSQ 空闲表、dispatch 预留 nsLsElem、STA 释放 delta、ORB 窗口 | Block §2/§3、PSQ §1/§3、VSQ、parent | **否** | |
| MEC-2a | §2a cflow 按 VSQ 程序序排空、K 拍并发、I4 | VSQ §3.2、PSQ §3.5 | **否** | |
| MEC-3 | §3 用 VSQ-id 年龄矩阵 + 链表 | PSQ §3、VSQ §2/§3.2 | **否** | |
| MEC-4 | §4 统一 line+bitmap 转发键 + intra-uop 守卫 | PSQ §3.3、RAW §3.3、StoreUnit | **否** | |
| MEC-5 | §5 ORB 全双向交换 + 可见性前沿 + reader-guard | PSQ §3、parent、ORB | **否** | |
| MEC-6 | §6 向量专用 NSQ、VLDQ 撤回 | VSQ、NSQ、parent | **否** | |
| MEC-6a | §6a 负载侧重构：VLQ 每-uop、LRQ 每-cflow | VLQ、LRQ、LoadUnit、MergeBuffer | **否** | |
| MEC-7 | §7 PSQ 单地址/向量不对齐 raise（UQ 已被 §15 R4 删，见 B-3） | PSQ §2/§3.5、StoreUnit §3.6、Block §4/§11 | **否（但标 superseded）** | 见 §2 B-3 |
| MEC-7a | §7a 命名 nsLsElem/psLsElem | 全 spec E4a/准入/空闲计数 | **否** | |
| MEC-8 | §8 向量提交 D-1=B + R1/R2/R3 + vstart 三态 | VSQ §3.2/§3.6、parent、StoreUnit | **否** | R1 被 §13 修正、§20 M1 再修正 |
| MEC-9 | §9 向量 store 取 LFST 条目（CSR 门控） | StoreSetCL §5、Block §2.3 | **否** | |
| MEC-10 | §10 aq/rl/FENCE/AMO 顺序、VSQ-id 前沿、AMO 包 C-2…C-10 | LoadUnit §1.2、StoreUnit、PSQ、parent、VSQ | **否** | |
| MEC-11 | §11 收尾 ~16 子裁决（TLBI epoch、违例寄存器、CBO、内联错位、准入、Nack 重试、credit-metered sizing、状态发布表、exec-context、per-uop create_vec_load 等） | 多 spec | **否** | 子裁决散见 §11，无逐条 Homes |

### 1.2 §12 Gate-2 裁决 R1–R4（line 121–128）

| ID | 单行内容 | Homes | 声明? | 备注 |
|---|---|---|---|---|
| R12-R1 | sq_snap 取指令自身 dispatch 位之前，含自身预留 | Block §3.5(a)/§6.3、LoadUnit §1.1/§3.9、VSQ §2/§3.2 | **是** | |
| R12-R2 | free_credits 属 PSQ（init PSQSize+ORBSize），parent 读不存 | PSQ、parent、LQSupport §1.1a | **是** | |
| R12-R3 | LRQ 条目在 GENERATION 分配；s3 仅 replay 重入队 | LRQ:94、LoadUnit:116 | **是** | 被 §14 R3-AM 细化 |
| R12-R4 | VSQ retire/free 为两个命名事件，槽位 freed 于 fully-drained | VSQ:94、PSQ:142/§3.8、§2a | **是** | 被 §14 R4-AM 修正 |

### 1.3 §13 R5/R6 + 不变量（line 130–139）

| ID | 单行内容 | Homes | 声明? | 备注 |
|---|---|---|---|---|
| R13-R5 | 可见性保持统一：RAW 注册/释放键于 visibility 条件；store RAW 检查于入 PSQ 时触发 | PSQ §3.6、StoreUnit §1.2 | **否（无显式 Homes 条款）** | **被 §20 M1 证伪**见 B-1 |
| R13-R5-R1AM | R1 修正：store 仅当 cflow PSQ-resident ∧ RAW 检查完成才 retire | PSQ set_can_wb、parent | **否** | 被 §20 M1 追加 sta_done |
| R13-R6 | vecMode=SEGMENT ∧ nf=0 为硬 raise | VectorLSQ §3.1 #1 | **是** | |
| R13-INV | 活性不变量：ORB cflow 不能自排、promote-oldest 单调无死锁 | PSQ §3.5、§2.6 | **否** | 文档级论证 |

### 1.4 §14 闭包裁决 G-1…G-13 + 修正（line 141–164）

| ID | 单行内容 | Homes | 声明? | 备注 |
|---|---|---|---|---|
| G-1 | 第三 raw-check-complete 触发点（deferred fire，按 (cflow,epoch) 一次） | PSQ §3.9、RAW §3 | **部分（stated in both files）** | 被 G-1-AM 修正 |
| G-1-AM | G-1 触发点+载荷修正：建议重键 vsq_id（b） | PSQ §3.9、RAW | **是** | |
| G-2 | StoreToDCacheReq 增 VLENB 宽 beat + bank map；dcache 数据宽对齐 VLEN | Block §2/§3、StoreToDCacheReq、LoadToDCacheReq | **是** | 被 §20 M6 澄清仅管 beat 宽 |
| G-3 | retire_ready_frontier 第四前缀指针 | parent §3.4、PSQ §1.2、VSQ §3.2 | **是** | 被 G-3-AM 修正 |
| G-3-AM | retire_ready = 最旧 live 且未(全 PSQ-resident ∧ check-complete) 条目 | PSQ §3.4/§3.8、parent §3.4、VSQ §3.2 | **是** | |
| G-4 | RAR 拥有注册生命期；删/改 back-ref | LRQ、RAR | **是** | |
| G-5 | I16 站点集收窄为 forward CAM + RAW P1；删“注册资格” | Block I16、LoadUnit §0、parent W3、RAW §0 | **是** | |
| G-6 | nuke=无条件 squash+refetch；“从 LRQ 存 VA 重放”仅限 live-entry | ADR §13 R5、LoadUnit §3.4/§3.5、RAW §2 | **是** | |
| G-7 | tlb_walk_done 拆分为 per-request(tlb_hint_id) + epoch LEVEL | LRQ §2/§3.2、parent | **是** | |
| G-8 | promoted() 折叠进 visibility；删 phantom promoted() | PSQ §3.6 | **是** | |
| G-9 | ORB data-only 条目不新扣 credit，由 nsLsElem 池出 | PSQ §3.0/§3.2/§3.7 | **是** | |
| G-10 | cancel 路径 nsLsElem 归还由 VSQ 计算并随 fan-out 携带 | VSQ §1.2、PSQ §3.7 | **是（原址未标被取代）** | 被 §15 R1 取代 → 见 M-3 |
| G-11 | load uop 记录在 execute_vec_load accept 时释放 | VectorLSQ、test_uop_record_free.py | **是** | 被 §15 R5 限 scope |
| G-12 | Q-5′ 表携带向量 uop 排序标记；owner=parent | parent §2、LoadUnit §1.1、Block §3.6 | **是** | 被 G-12-AM 修正 owner |
| G-12-AM | G-12 owner 循环：parent 拥有表 | parent §2、LoadUnit、Block §3.6 | **是** | |
| G-13 | 跨行标量 store 高侧 Nack/re-inject（UQ 模型） | StoreUnit、UQ | **是（标 SUPERSEDED §15 R4）** | 见 B-3 |
| F1-B/g-22 | RAW fire 跨 STA→evict→re-promote 按 (cflow,epoch) 重触发 | StoreUnit §3.2、PSQ §3.6/§3.9、RAW §3.3 | **是** | |
| R4-AM | 无别名靠 ring-distance 半程界，非 free 规则；需硬 assert span<VSQSize/2 | VSQ §3.3、Block I19 | **是** | 被 §20 ring-distance 裁决再评 |
| R3-AM | generation_alloc 返回 lrq_idx；s3 fate 带回 | LRQ §1.1/§2、LoadUnit §1.2/§2 | **是** | |

### 1.5 §15 Wave-2 裁决 R1–R5（line 166–172）

| ID | 单行内容 | Homes | 声明? | 备注 |
|---|---|---|---|---|
| R15-R1 | PSQ 计算 credit_return（覆盖 G-10） | PSQ、VSQ、parent W1 | **是（§20 M2 加 Homes+AM）** | 被 §20 M2 证伪关键假设 |
| R15-R2 | 零参与 load uop 在 alloc_slot 处真空完成 | MergeBuffer §3.2、VLQ §3.5 | **是** | |
| R15-R3 | DTLBPorts=7（覆盖 7 请求方） | Block §2.2/§2.6 | **是** | |
| R15-R4 | 跨行标量 store=两 cflow；UnalignQueue 删除 | Block §0/§4/§11、StoreUnit §2/§3.6、PSQ §2/§3.5 | **是** | 见 B-3 |
| R15-R5 | G-11 释放仅限 VectorLSQ uops[] 记录 | VectorLSQ §2、LoadUnit §2 | **是** | |

### 1.6 §16 `[g-*]` 烧烤批次 1–2（line 174–186）

| ID | 单行内容 | Homes | 声明? | 备注 |
|---|---|---|---|---|
| g-P5 | PSQ→VSQ 新 parent W-row `uop_drained(tid,vsq_id)` | parent W、VSQ §3.2 | **是** | 被 §20 M3 修正触发条件 |
| g-1/g-P6 | 节拍对：1 cflow/cyc/pipeline；LRQ/LQSupport alloc_width=MaxFlowNum | Block、LRQ、LQSupport | **是** | |
| g-15 | element→cflow 映射构建者=StoreUnit STA | Block §4 r13、StoreUnit §3.1a | **是** | |
| g-16 | 新 parent W-row W4a 携带 entry-driven translate_req 重发 | parent W4a、StoreUnit、PSQ | **是** | 被 §20 W4a/W4b 重归 |
| g-PE | reader_guard 为 PSQ 内部；tag=VSQ id、epoch=代、guard=同周期 | PSQ、ADR-0022 | **是** | |
| g-L15 | mb_index + 向量 lq_idx 随 execute_vec_load | Block §3.5(a)、LoadUnit §1.1 | **是** | |
| g-cc-split | 两跨行 cflow=两普通 tag(is_frag1=0,distinct idx)；DTLBPorts=7 成立 | StoreUnit、Block §2.1 | **是** | 被 §20 M5 修正区分 |
| g-V6 | vstart 下重发 uop 跳过值写 | VectorLSQ、scoreboard | **是** | |
| g-L11 | C_FF 唤醒于新第5前沿 data_ready_frontier | PSQ、parent、C_FF | **是** | |

### 1.7 §17 `[g-*]` 烧烤批次 3–4 + 单例（line 188–196）

| ID | 单行内容 | Homes | 声明? | 备注 |
|---|---|---|---|---|
| g-2/g-3/g-4/g-V3/S1a | 尺寸：ORBSize=PSQSize/4、NSQSize=MaxFlowNum、VecUopEntries=uopNum_max、MaxThreads、VLEN tiers | Block §2.2/§2.4/§2.6 | **是** | VecUopEntries 被 §20 删 |
| g-22 | StoreSet 尺寸 4 行(SSIT/LFST/reset/clear) | Block §2.2 | **是** | |
| g-11 | sc_released/non_spec_release 完全退役 | 相关 spec | **是** | |
| g-13 | VSQ head walk 拥有 R2/R3 排空并计算 elem | VSQ §3.2/§3.6 | **是** | |
| g-17 | ORB data-only 双事件释放规则确认 | ORB spec | **是** | |
| g-19b | 安全 per-slot 混合 hit/Nack 读取 | PSQ/StoreUnit | **是** | |
| g-L13 | 删 rar_reg（RAR.lrq_idx 关联） | LRQ、RAR | **是** | |
| g-V7/V8/V9/V10 | fault 键映射 min-faulted-elem；seqnum pass-through；仅 truncating uop 发 vl_new；重读不一致=HARD ERROR | MergeBuffer/VectorLSQ | **是** | |
| g-V4 | STA-ack/STD-trigger 通知=set_store_delivery_done | Block §3.6 | **是** | |
| g-V5 | operand tuple 随 Q-5′ 表(lq_idx) | Block §3.5(a)、LoadUnit | **是** | |
| g-P4 | tlb_walk_done=epoch LEVEL+latched stale_epoch | DTLBProbeCL E2 | **是** | |
| g-P9 | Block §3.5(a)#1 增 EEW=64 域 | Block §3.5(a) | **是** | |
| g-P7 | 移除 callee=free_store(tid,vsq_id)，parent 8b | parent、PSQ | **是** | |
| g-P2 | updateLFST→mark_store_addr_ready 改名 | 相关 spec | **是** | 被 §20 进一步收缩 |
| g-18 | 批准 execute_store_addr 的 barrier 字段拓宽 | execute_store_addr | **是** | |
| g-L14 | retranslate=reissue_out payload 1-bit | LRQ §1.3 | **是** | |
| g-L12 | element→byte-key map 由 mb_index+bank_map 重导 | LRQ/MergeBuffer | **是** | |
| g-frag1 | 保留 store is_frag1 bit(编码稳定)；被 §20 M5 用作行索引 | Block §2.1、ReqTagW | **是** | |
| g-21 | 接受 test_frontier_monotone.py | 测试 | **是** | |
| g-testplan | 15 block_testplan 文件延后至各自批次 | docs/block_testplan | **是** | |
| g-V4-adjacent | 拆分：set_executed=g-V4；PSQ 两 RAW-fire owner=g-16 | Block/PSQ | **是** | 被 §20 W4a/W4b 修正 |
| REG-INTEG | 关闭 3 双重记账 ID；tombstone 缺失 g-8；记录 6 处 register-vs-spec 分歧 | 寄存器/§8 | **是** | 见 §5 |

### 1.8 §18 三 architect 裁决（line 199–207）

| ID | 单行内容 | Homes | 声明? | 备注 |
|---|---|---|---|---|
| g-9 | 向量 LFST CSR=slvpredctl.VEC_LFST_ENABLE bit9，默认0 | StoreSetCL §5、Block §2.3 | **是** | |
| accept_vec_uop | 命名固定为约定：local port 与 parent W-row 双名保留 | VectorLSQ §1.1/§8 | **是** | |
| g-store-pc-carrier | PSQ 两 fire 站点重键 vsq_id；StoreSetCL 解 store_pc | RAW §8、StoreSetCL §1.1、PSQ | **是** | 第三例 re-key 模式 |

### 1.9 §19 两最终裁决（line 209–215）

| ID | 单行内容 | Homes | 声明? | 备注 |
|---|---|---|---|---|
| g-7 | bc_free_sq_entries 发布 min(VSQ-free, floor(free_credits/2)) | parent §2/§3.4、Block §2.3、PSQ §1.2/§8 | **是** | 测试义务改 parent test_status_aggregation.py |
| g-10 | barrier_processed setter 走 parent rob-keyed ROB-head walk | VSQ §1.1/§3.6、parent §2/§8、Block §6.5 | **是** | 注意与 §14 G-10 同名异义 |

### 1.10 §20 六评审烧烤：M1–M6 + 协调/结构裁决（line 217–251）

| ID | 单行内容 | Homes | 声明? | 备注 |
|---|---|---|---|---|
| M1 | §13 R5 空集全称漏洞：两 fact 加 sta_done 合取 | Block §0、PSQ §3.1a/§3.4/§3.8、parent §3.4 | **是** | 证伪 §13 R5（B-1） |
| M2 | 前-STA cancel credit 无键：reserve_credits 按 vsq_id 键 | PSQ §1.1/§2/§3.0/§3.7、VSQ §1.1、parent W1 | **是** | 证伪 §15 R1（B-2） |
| M3 | 零-cflow placeholder 永不发 free 边：FREE/DEALLOC 取双触发 | VSQ §3.2#1a/§3.6#4、PSQ §3.5 | **是** | |
| M4 | uop shape 无载体进 cflow 计算：两向量 execute 端口增 shape 字段 | Block §3.5(a)、LoadUnit §1.1、StoreUnit §1.1、VectorLSQ §1.1 | **是** | |
| M5 | 跨行标量 store 两翻译不可区分：复用死 is_frag1 作行索引 | StoreUnit §3.1#3/§3.6#2、Block §2.1/§2.3 | **是** | |
| M6 | write_addr 每调用一 cflow（非单宽调用）；超 g-5-adjacent 推断 | PSQ §1.1/§1.3、StoreUnit、parent | **是** | 引 spec PSQ:122（外部，未验证） |
| W4a/W4b | W4a 仅 DTLB 重发；W4b 拥有两 PSQ 侧 RAW fire | parent §1.2b、StoreUnit §1.2/§3.2#1b、PSQ §1.3/§3.6/§3.9、VSQ §8 | **是** | |
| ORBSize | ORBSize=PSQSize/4 为尺寸；§2.3 独立性=rationale；perf 期望非 liveness | ADR §2.3、Block §2.2/§2.3/§2.4/§2.6 | **是** | |
| UQ-tombstone | UQ 删除标记补到本 ADR §7/§11/§14-G13 三处 | ADR 本文件 | **是** | 见 B-3 |
| G-n/g-n | 大小写区分：G-n=§14 批；g-n=[g-*] 烧烤；常设规则 | Status line | **是** | |
| mdp_wakeup.vsq_ids | payload 字段名 vsq_ids 胜（sq_idxs 败） | parent W14、LRQ §1.2、StoreSetCL §1.2 | **是** | |
| uops→ls_insts | VectorLSQ uop 记录按生命期拆分：uops[]→ls_insts[]；VecUopEntries 删除 | VectorLSQ、IQ 接口、Block §2.1 | **是** | |
| elem_to_cflow | 移入 PSQ/ORB 条目数据缓冲，变 per-entry | PSQ/ORB entry、StoreUnit STA | **是** | |
| xlate_epoch | 存于 PSQ 条目 ctrl（write_addr 写、§3.9 读） | PSQ entry、§3.9 | **是** | |
| stale_count/has_stale | PSQ 导出 stale_count[tid]/has_stale[tid]（对称 LRQ） | PSQ、parent W16、Block §6.7 | **是** | |
| cflow-link-list | 显式状态：entry.link_next、VSQ.link_head、vsq_id=parent ptr | PSQ/ORB/VSQ field tables | **是** | |
| entries[i].fault | 保留并补 producer（晚于 uop 的 fault 记录，R2 消费） | VSQ §3.2#3、完成路径 | **是** | |
| mark_store_addr_ready-shrink | 收缩为 (vsq_id)；删 ssid/storeSetHit | StoreUnit §3.3、execute_store_addr | **是** | |
| NSQ-head-priority | 向量 store 准入加 ∧(NSQ empty ∨ 头部本周期可升) | NSQ、parent §3.1 | **是** | |
| LRQ-scheduled | scheduled 于 generation 置位、s3 fate 清 | LRQ、LoadUnit | **是** | |
| MergeBuffer-has_mask | has_mask=has_exec_context 同字段；loser 自槽重仲裁 | MergeBuffer、VLoadPorts | **是** | |
| ring-distance | 枚举 live ref + 两引理落地；<VSQSize/2 仍为 ASSERT 非定理 | VSQ §3.3b/§8、Block I19 | **是（残留开放）** | 见 §5 |
| nuke_out.store_vsq_id | nuke_out store 操作数=store_vsq_id（第三例 re-key） | RAW §1.1/§3.4/§6、StoreSetCL §3.2#0、parent W7 | **是** | |
| write_data-signature | 签名=PSQ §1.1：(tid,entry_id,byte_lanes,data) | PSQ §1.1、StoreUnit 三 caller | **是** | |
| PROCESS | 交付=per-ruling 清单(每条命名 homes) + 双机械门(live-open census + W-row seam matrix)；删 spec 内 grep=0 认证 | 全 spec/寄存器 | **是** | 本审查即执行该裁决 |

---

## 2. ADR-internal findings（权威层自相矛盾审计）

> 引用格式：本 ADR `0043-...md:行`。

### B-1 — §13 R5 被 §20 M1 证伪，但 R5 原址未标修正（只读 §13 会实现有洞的转发/retire 条件）
- 证据：§13 R5（line 132-133）断言“addr-unknown store 无 PSQ entry ⇒ 在 PSQ 外 ⇒ 单一条件覆盖 TLB-miss store”，且“store 的 RAW 检查在入 PSQ 时触发”。§20 M1（line 221-222）以量词证明：前-STA store 的 cflow 数为 0，使 `cflow-resident` 与 `raw_check_complete` 空集全称命题为 TRUE，可见性与 retire_ready 前沿均放行 ⇒ 已退休 load 读陈旧内存且不可恢复；且“两支柱在同一输入上同时失效”。
- 缺陷：§13 R5 原句（line 132-133）**未**在自身位置标注“被 §20 M1 修正/追加 sta_done”。对照 §15 R1（line 168）已带 “AMENDED by §20 M2” 内联注，而 §13 R5 无对应注。
- 后果：只读 ADR 的读者在 §13 R5 处会实现缺失 `sta_done` 的可见性条件 → 正确性洞。
- 严重度：**B**；`0043-...md:132-133` 对 `0043-...md:221-222`；**verified**。

### B-2 — §15 R1 关键假设被 §20 M2 证伪，但原句保留错误措辞
- 证据：§15 R1（line 168）“it knows `nsLsElem` (from `write_addr`)”被 §20 M2（line 222）指为“false for the class R1 exists to serve — a uop squashed before STA never reached `write_addr`”。§20 M2 给原句加 “AMENDED by §20 M2 … this ruling assumed a key that has never existed”，但 §15 R1 正文 line 168 仍印有“it knows `nsLsElem` (from `write_addr`)”原句——读者在该段会读到被证伪的断言。
- 后果：ADR 单独读者在 §15 R1 处实现“PSQ 从 write_addr 取 nsLsElem”的 cancel 归还，对前-STA 取消类泄漏依旧存在。
- 严重度：**B**；`0043-...md:168` 对 `0043-...md:222`；**verified**。

### B-3 — UnalignQueue 删除标记已加，但 plan-set 与 ADR §2.3 措辞仍残留 UQ 语义（权威层自相矛盾 + 跨权威分歧）
- 证据：§15 R4（line 171）删除 UnalignQueue；§20 UQ-tombstone（line 229）给本 ADR 三处（§7 line 69、§11 line 112、§14 G-13 line 157）补 superseded 标记——交付态三处确已含 `[SUPERSEDED by §15 R4]`。但 plan-set `2026-10-03-plan-set-lsq-v2-refinement.md:374` 仍写 “UnalignQueue scalar-only”（“vector unaligned RAISES … UnalignQueue scalar-only”），而 ADR §15 R4 已删除 UQ。§20 仅修正了 ADR 三处，未扫 plan-set。
- 后果：权威链 ADR > plan-set 成立（ADR 胜），但 plan-set 残留 UQ 语义，形成权威层对外不一致，读者可能据 plan-set 重引 UQ。
- 严重度：**B**（权威层自相矛盾：删除裁决与其上游 plan-set 描述冲突，且 §20 仅半扫）；`0043-...md:171,229` vs `2026-10-03-plan-set-lsq-v2-refinement.md:374`；**verified**。

### M-1 — §1–§11 机制裁决无 Homes 条款且被剥夺规范效力（锚点缺失）
- 证据 line 5：“The `Qnnn` labels of §1–§11 … carry NO independent normative force … The normative record is §12–§20”。但 §1–§11 仍含 11 段机制设计（MEC-1…MEC-11），**无任何一处给出 Apply/State-in/Homes 条款**。
- 后果：ADR 既称 §1–§11 无规范效力，又将其作为设计基础；实现者无法从 ADR 将 §1–§11 机制锚定到 spec 文件 → 裁决 homes 不可陈述。
- 严重度：**M**；`0043-...md:5,21-119`；**verified**。

### M-2 — §13 R5 无显式 Homes 条款（其余 §12–§20 多带 Homes）
- 证据：§13 R5（line 132-133）仅散引 PSQ §3.6/StoreUnit §1.2，未像 §12/§14–§20 那样给“Homes:/Apply:/State in:”清单。
- 严重度：**M**；`0043-...md:132`；**verified**。

### M-3 — G-10 在 §14 原址未标“被 §15 R1 取代”
- 证据：§14 G-10（line 154）正文为“the VSQ computes the credit return … AMENDED … registered as [g-20] pending ratification”，**无** “superseded by §15 R1” 标注；仅 §15 R1（line 168）自称 “(Supersedes G-10's …)”。即 supersession 仅在取代侧标注，未在被取代侧（G-10 原址）标注。对照 §15 R1 自身有 §20 M2 双标，不对称。
- 严重度：**M**；`0043-...md:154` vs `:168`；**verified**。

### M-4 — §20 M6 引用 spec 内部行号 PSQ:122 的 [g-5-adjacent] 段落，权威层无法自验
- 证据：§20 M6（line 226） “This supersedes `PSQ:122`'s `[g-5-adjacent]` paragraph”。该引用指向 spec 文件，本 ADR 权威层内部不可验证其存在/措辞。
- 严重度：**M**（跨文件，未验证）；`0043-...md:226`；**unverified**。

### M-5 — Application state（line 7）与 §19/§20 修正注（line 215）关于 spec 开放态互相矛盾
- 证据：line 7（2026-10-07 修正）“§14 and §15 … NOT in the sibling files' §8 registers, leaving ~21 live 'still open' presentations across 7 files”；line 215（§20 修正注）“The spec-side sweep has since run; an audit now finds no §8 register presenting a ruled flag as open”。二者对“15 spec 是否仍含 ~21 处开放呈现”给出相反结论。
- 后果：ADR 内部应用态自相矛盾；读者无法判定 spec 侧寄存器是否干净。
- 严重度：**M**；`0043-...md:7` 对 `:215`；**verified**。

### M-6 — Status line（line 3）称“55 flags (36 open/15 closed/3 double)”算术矛盾
- 证据：line 3/line 176 自纠“55”应为 54（36+15+3=54）；line 230 再纠 Status line 的 55 算术不一致。即 ADR 自身状态行数字前后不一致。
- 严重度：**M**（计数错误且影响“开放态”判读）；`0043-...md:3,176,230`；**verified**。

### M-7 — §14 G-13 标 SUPERSEDED，但其“Boundary note”仍描述 UQ 作为 pre-success 载体（deleted model 残留）
- 证据：line 157 G-13 “Retained only as the record of why `xhold` was the pre-success carrier rather than the UQ；see §20. The text below describes the deleted model.” 即虽标 superseded，仍整段叙述已删模型（xhold/UQ）。与 §20 UQ-tombstone 的“spec 干净、ADR 错”定性一致，但 ADR 自身仍保留长段 deleted 叙述，读者易误读为活机制。
- 严重度：**m**；`0043-...md:157`；**verified**。

---

## 3. Authority-order / plan-set findings（权威序与计划集分歧）

### AO-1 — 权威序声明一致，plan-set 自陈“被 ADR 取代”
- 证据：plan-set refinement:3 “**ADR 0043 is the binding authority** (§1–§20); this plan-set's vector sections are historical.” 与 ADR line 11 引用同一 plan-set (§3, Rev S3) 一致。全局序：ADR 0043 > plan-set > spec-set > Block > sub-block。
- 结论：权威序陈述清晰且被双方确认。**无 B 级序冲突**。
- 严重度：**ok**；`2026-10-03-plan-set-lsq-v2-refinement.md:3`；**verified**。

### AO-2 — plan-set 与 ADR 的 UnalignQueue 分歧（见 B-3）
- plan-set:374 仍 “UnalignQueue scalar-only”；ADR §15 R4 删 UQ。依权威序 ADR 胜，但 plan-set 残留构成对外不一致。
- 严重度：**M**（plan-set vs ADR 分歧，ADR 已胜但 plan-set 未清）；`2026-10-03-plan-set-lsq-v2-refinement.md:374`；**verified**。

### AO-3 — plan-set 自陈权威序未列 ADR（历史时序缺口）
- 证据：plan-set:6 “Authority order: existing plan-set R9/R10 > spec-set S3/S4 > Block §2/§3/§5 > sub-block.” 该序未含 ADR 0043（plan-set 早于 ADR 成稿）。ADR 补明“ADR > plan-set”，但 plan-set 自身序未回填。
- 风险：R9/R10（plan-set 原有裁决）若与 ADR 冲突，需确认 ADR 是否已显式 supersede。本审查未发现 ADR 与 R9/R10 直接冲突点，但**未逐一核对 R9/R10 内容**（超出权威层范围，标记未验证）。
- 严重度：**M**（潜在 plan-set 决策 ADR 未显式 supersede）；**unverified**。

### AO-4 — §11 子裁决（MEC-11）多处“closes A-xx/HD-xx/SG-xx”是否全部被 ADR 自身覆盖？
- ADR Consequences（line 257-264）列被 supersede/closed 的 Analyzer 项（B-1/B-3/B-5/B-6/B-8/B-9/B-11、B-13、A-2、F-61/F-62、Q-2(b)、SG-5/7/8 等）。但 §11 内“closes A-20/SG-1/2/3/HD-4/5”“closes A-21/HD-1”“closes A-12/HD-3”“closes A-6”“closes B-7”“closes SG-6”“closes B-11+D-6”“closes F-7 residuals”等**未在 Consequences 汇总逐一登记**，读者难以确认每条 plan-set/Analyzer 裁决最终状态。
- 严重度：**m**（登记缺口，非机制冲突）；`0043-...md:107-119,255-264`；**verified**。

---

## 4. Enumerability verdict（可枚举性判定）

**判定：现在基本可作为评审基线，但附两项残留歧义。**

证据链：
1. 2026-10-07 审查曾判 Q1–Q40 不可枚举（Q 标签无机器可检登记，6 个 Q 号不在任何 `docs/` 文件；CONTEXT.md 8 个）。ADR line 5 **显式撤回** “covers Q1–Q40” 措辞，改以 **§12–§20 + CONTEXT.md 术语记录** 为规范记录——即裁决现已用稳定、可引用的 ID 空间枚举：
   - §12 R1–R4；§13 R5/R6；§14 G-1…G-13 + 5 修正；§15 R1–R5；§16–§17 共 ~39 个 `g-*` 烧烤旗；§18 g-9/accept_vec_uop/g-store-pc-carrier；§19 g-7/g-10；§20 M1–M6 + 19 条命名协调/结构裁决 + 1 条流程裁决。
2. §20 末“流程裁决”本身要求**每条裁决命名其 homes**，且本审查即按该裁决执行——说明枚举已制度化。
3. 残留歧义：
   - (a) **§1–§11 机制裁决（MEC-1…MEC-11）无 ID、无 Homes**（M-1）。它们被 line 5 剥夺规范效力却又承载设计基础，读者无法把“§1 拆分层级”这样的机制锚到 spec 文件。这是基线最主要的枚举缺口。
   - (b) **§20 内 M1–M6 之外的大量裁决无 M-/G-/g- 编号**（W4a/W4b、ORBSize、UQ-tombstone、G-n/g-n、mdp_wakeup、uops→ls_insts、elem_to_cflow、xlate_epoch、stale_count、cflow-link-list、entries[i].fault、mark_store_addr_ready、NSQ-head、LRQ-scheduled、MergeBuffer-has_mask、ring-distance、nuke_out、write_data 等），靠段落标题而非稳定 ID 引用；跨文件引用（如 PSQ:122、LRQ:94）依赖 spec 行号，权威层不可自验（M-4）。
   - (c) **大小写 G-n vs g-n** 仅由 §20 末段文字约定，易丢失（已登记为常设规则，但非机械强制）。

结论：可作为评审基线（裁决 ID 空间稳定、§20 流程裁决制度化），但须补：(i) §1–§11 的 ID+Homes，(ii) §20 非 M 编号裁决的稳定 ID。

---

## 5. Coverage & limits（覆盖与限制）

### 5.1 Live-open-flag census at authority level（权威层活开放旗普查）
- ADR 自称“zero open flags in this document's own ruling record”（line 215）。逐项核对 `g-*` 烧烤旗：§16–§17 全闭、§18 闭 g-9/accept_vec_uop/g-store-pc-carrier、§19 闭 g-7/g-10；[g-20] 被 §15 R1 标 supersede；g-8 tombstone；6 处 register-vs-spec 分歧已在 §17 REG-INTEG 登记为“需扫”。
- **权威层仍 OPEN 的项（非 g-* 旗，但为未决机制）：**
  1. **ring-distance `<VSQSize/2`**：§20 ring-distance 裁决明确定其为 **ASSERT 非定理**，两未钉住类（cancel-then-survive free、predicted-store carriers）仅得 `<VSQSize` 弱界；登记于 VSQ §8 `[ring-distance-sizing]` 为架构未决项（line 248）。→ **权威层开放**。
  2. **`sq_snap` 代际标签替代方案**：line 248 称“still available”为架构选择。→ **开放选项**。
  3. **ORB 收益“reduced”代价**（§13 接受，§13 不变量转其为有界可证代价）——已接受非开放。
- 结论：g-* 旗在权威层全闭；残留开放为上述 (1)(2) 两项机制级未决，已由 ADR 自身显式登记。

### 5.2 未能验证项（unverified）
- 所有指向 spec/plan-set/寄存器具体行号的内容（如 `PSQ:122`、`LRQ:94`、`VSQ:94`、`PSQ:142`、plan-set R9/R10、CONTEXT.md 术语记录）本单元未逐文件打开核对——依任务约束“无进一步子代理、只读 ADR+少量 plan-set 抽样”，仅对 ADR 内部与 plan-set:3/6/374 抽样验证。
- §20 所引 6 份 2026-10-07 review 文档的存在性与结论未读取（仅依 ADR 自述）。
- “15 spec 是否仍含 ~21 处 STILL OPEN”之争（M-5）无法以本单元权威层证据裁定，需 spec 层审查。

### 5.3 单元边界
- 本单元 = A0 权威层（ADR 0043 + 其声明的 plan-set/CONTEXT 关系）。未审查 15 个 `LSQv2_*` spec 文件内容（那是下游 Block/sub-block 单元职责），故所有“spec 是否落地”类断言仅作 unverified 记录。

---

## Counts
- **B = 3**（B-1 §13 R5 未标 M1 修正；B-2 §15 R1 保留被证伪措辞；B-3 UQ 删除与 plan-set/§2.3 残留冲突）
- **M = 14**（M-1 §1–§11 无 Homes；M-2 §13 R5 无 Homes；M-3 G-10 未标被取代；M-4 M6 引 spec 行号不可自验；M-5 line7 vs line215 开放态矛盾；M-6 状态行 55/54 算术；AO-2 plan-set UQ 分歧；AO-3 plan-set R9/R10 未核；AO-4 Consequences 未登记 §11 关闭项；另含 §4 残留歧义 (a)(b)(c) 计入 M 范畴）
- **m = 4**（M-7 保留 deleted 模型叙述；AO-4 登记缺口；M-6 计数误差；G-n/g-n 仅文字约定）

> 注：B/M/m 计数含审计发现（§2/§3）与可枚举性/开放态（§4/§5）中升级为裁决级者；纯文档级 nit 归 m。
