# X3a — LSQ v2 规范集「术语与命名一致性」独立审计

审计日期：2026-10-19（独立单元，未读取 reviews/ 下任何其他单元输出，未读 status.md / session_log / plans / pymtl3 代码，未改动任何规范文件）。

评审对象：`docs/block_spec_cl/` 下 15 个 `LSQv2_*.md`（合计约 2.1 MB）。

---

## 方法与覆盖率

- **索引**：先以 `grep -n '^#'` 建立全部 331 条章节标题索引（15 文件），再做词族普查；语义核对采用定点 Read（每处 ≤27 行，共约 18 次）。
- **普查手段**：对 7 个词族的每个术语做 `grep -o` token 计数 + `grep -n` 站点采样 + 与定义处（主要是 Block §0 术语表 line 28–92、Block §2 one-width-home 表 line 128–149、Block §9 line 837–849）逐一对账。计数为 **15 个文件内 token 出现次数**（含 struck-through 历史文本）。
- **已普查术语（族）**：
  1. 层级实体：instruction(674)、uop(2283)、flow(173)、cflow(1726)、sibling(284)、group(44)、pass(869)、beat(316)、element(344+82)、frag 系(is_frag1=169/frag1=41/frag0=10/fragment=50)、psLsElem(274)、nsLsElem(471)、elem(58)、sre_id(51)、vl(209)、vl_eff(30)、vl_new(15)、uop_idx(425)、uopIdx(31)、uopNum(80)、chunk_idx(36)、slice。
  2. id/宽度：LQIdxW(23)/LQIdW(43)/LqIdxW(8)/SQIdxW(7)/VsIdxW(32)/VSQIdW(24)/PsIdxW(11)/OrbIdxW(11)/RarIdxW(13)/RawIdxW(10)/ReqTagW(37)/TidW(7)/EpochW(2)/TlbHintW(5)/NsLsElemW(13)/ElemIdxW(4)/SSID(·)/SSIDW(25)/SsIdxW(1，声明不存在)；rob_idx/vsq_id/lq_idx/ls_index(0，本集无)/entry_id/seqnum/link_head/block_ref/sq_phys_idx/ss_dep.sq_idx/producer_sq_idx/squashed_sq_idx/vsq_ids/lrq_idx/mb_index/tlb_hint/cflow_hint/cluster_id/iq_local_id。
  3. 生命周期动词：allocate(769 词族)、insert(174)、accept(352)、mark(1142 词族)、flush(153)、nuke(245)、squash(795)、kill(431)、release(556)、free(1946 词族)、dealloc(313)、retire(1136)、settle(237)、drain(1263)、replay(286)、reissue/re-issue(404)、wake/wakeup(359)、forward(230)、evict(77)、park(283)、promote(343)、admit/admission(79/62 处 "admission edge")。
  4. 状态位：sta_done(91)、addrValid(35)/addr_valid(2)、allValid(15)、dataValid(52)/datavalid(13)、allocated(220)、valid(122)、marked(111)、stale(303)、no_valid_translation(14)、scheduled(31)、pass_in_flight(10)、recovering(26)、revoke(·)/revoking(2)、pending(202)、drained(169)、canWB(61)、retired(168)、complete_pending(11)、settled(91)、executed(146)、barrier_processed(61)。
  5. 配置/模式：Scaled/scaled(约 29 行)、Minimal(仅 `MinimalLsqV2Config` 内)、Full(0 作档位词)、variant(模板 Variant B)、config、tier(双轴)、parity(约 88 行)、strict。
  6. 时间：cycle(534)、tick(5)、phase(28)、layer(18)、epoch(152)、era(36)、generation(207)、version(0)。
  7. 传输：CalleeIfcCL/CallerIfcCL(各 30+ 行)、Combinational read(183 词族)、port(378)、interface(111)、edge(454)、W-row(W1–W24)、"backward control bus"(本集 0，仅 "backward bus"/"bc_*" 于 Block §9:844/849)。
- **未能覆盖（诚实标注）**：未逐文件通读；`rob_idx`/`vsq_id`/`lq_idx` 全站点（数百）只做了宽度/年龄语境的抽样；`link_head`、`mb_index`、`sre_id` 的字段宽度未做全链路追踪；`free`/`mark` 的 1900+/1100+ 词族站点不可能逐一判定，仅对其定义处与机制名做了对账；`seqnum` 的 26 个站点未逐一验证是否全部符合 §3.1:327 的 "never a functional match key" 禁令。

---

## 术语一致性总表

判定图例：**一致** = 单一语义且可解析；**同名两义** = 同一词指两件事；**一义两名** = 同一件事两个词；**无定义** = 无可解析定义处（不自包含）；**漂移** = 定义与部分用法不符。行号 = 实测 grep 行号。

| 术语 | 定义处 file:line §x | 站点数 | 判定 | 冲突摘要 | 建议唯一来源 |
|---|---|---|---|---|---|
| Flow | Block §0:34 | 173 | 一致 | §0 定义静态 flow；whole-chunk 模式经 VEC-1 钉 EEW=64 保持 "flow=element"（VectorLSQ §3.4:132） | 维持 Block §0 |
| Cflow | Block §0:35 | 1726 | 一致 | — | Block §0 |
| Uop (vector) | Block §0:36 | 2283 | 一致 | — | Block §0 |
| instruction | Block §0:36 (LMUL/nf/EEW:SEW split) | 674 | 一致 | — | Block §0 |
| sibling | （无定义行） | 284 | 同名两义(+1) | 模块级(Block:3; VLQ:31)/uop 级(Block:43; MB:12; VSQ; LoadUnit:197 区)/兄弟规范文件级(Block:242)/"sibling facts"=并列 frontier 隐喻(Block:56) | Block §0 新增行，限定词强制 "sibling uop / sibling block / sibling spec" |
| group | （无） | 44 | 无定义(低危) | 全部为复合词(field-group/operand group/"probe group width" Block §3.1 区未定义) | 不必入术语表，但 "probe group width" 需量化 |
| pass | LoadUnit §3.7:197 "One cflow = one pass" | 869 | 同名两义 | 模型层 @update_once pass(Parent §3.2:131/§4.2:251) 与硬件动态 instance 共用一词；`scheduled`/"a pass in flight" 属硬件义，"the selection pass"/"one pass, whole-slot" 属模型义 | Block §0 加 "pass(模型)/pass(动态)" 双行或改 `tick-pass` vs `traversal` |
| beat | Block §0:35 "One dcache beat per cflow" | 316 | 一致 | 未见 beat=cycle 用法 | Block §0 |
| element | Block §0:34/§2.1:168 (EEW) | 344 | 一致 | 与 MB `elem_valid[MaxFlowNum]`(MB §2:78) 的按 flow 尺寸相容（EEW=64 钉死） | Block §0 |
| elem | StoreUnit §3.1:119 "The faulting element index `elem` is known HERE, at s0" | 58 | 一义四名 | elem / elemIdx / elemIdxInsideVd / elem_idx_inside_vd 并存；且 §2:174 `ElemIdxW` 宣称 "no LSQv2 normative consumer" 与 `elem` 的规范性使用矛盾 | Block §0：定一名（建议 `elem`），§2 行改写 |
| frag / is_frag1 | Block §2.1:155–159 注 | 169+ | 同名两义(已声明) | 同一位 = load fragment-splice 选择器（D-Cache resp 口）∧ store 跨线 line index（translate_req 口）；§0:64 又称 "no high side mechanism" | 维持 §2.1 注为唯一权威，port 表逐口改 `is_frag1(line-index)`/`is_frag1(splice)` |
| psLsElem / nsLsElem | Block §0:39/40 | 274/471 | 一致 | psLsElem 宽度符号缺失（见 F-29） | Block §0 |
| vl / vl_eff | Block §0:37 | 209/30 | 一致 | — | Block §0 |
| vl_new | MB §3.4 #6a:115 (`vl_new = fault_elem`) | 15 | 一义两名 | 与 `vl_eff`(§0:37 `vl_eff := fault_elem`) 等值但从未声明 | Block §0 vl_eff 行补 "载合名 vl_new" |
| uop_idx / uopIdx | Block §0:36/43 | 425/31 | 同名两义 | §0:36 称 (rob_idx,uopIdx)≠record key；§0:43 又称三个拼写 "all denote this pair"；大小写是唯一区分符 | Block §0（见 F-08） |
| uopNum / uopNum_max / maxSplitUopNum | Block §2.1:171/172 | 80 | 一致 | 三拼写各司其职且有注 | Block §2.1 |
| chunk_idx | Block §3.5(a):360 注 | 36 | 一义三名 | chunk=uop(§0:36 "One VLEN-sized chunk")/8B slice(VectorLSQ §3.4:132)/INDEXED-with-chunking 的 per-uop chunk | Block §0 增 chunk 消歧行（见 F-15b） |
| LQIdxW | Block §2:130 | 23 | 一致(L4 后) | 旧拼写 LqIdxW 仅剩 8 处且全部在历史/ struck 文本 | Block §2 |
| LQIdW | Block §2:131 | 43 | 一致 | 与 LQIdxW 一字之差宽度差 2；RAR/LRQ/VLQ 均已按 G-33 引对 | Block §2 |
| VsIdxW / SQIdxW | Block §2:132/133 | 32/7 | 一义两名 | 同一 slot 宽度两符号，§2:133 声明 "sub-block specs saying VsIdxW mean this row"；§3 列表面并列 | 二选一（建议删 SQIdxW，LoadUnit:34 改写） |
| VSQIdW | Block §2:134, §0:42 | 24 | 一致 | 年龄键唯一符号 | Block §2 |
| vsq_id | Block §0:42/§2 | 数百 | 同名两义 | token 本身兼指 slot(n 位)与 age key(n+2 位)；数组索引与年龄比较同词（见 F-17） | Block §0：`vsq_slot` vs `vsq_key` 或明文规则 |
| lq_idx | Block §2:130/131 | 数百 | 同名两义 | 同上（slot vs LQIdW 年龄键） | 同上 |
| ls_index | （0） | 0 | 本集不存在 | 未覆盖到他集 | — |
| entry_id | Block §2:130/132 ("entry_id for a load/store") | 118(行) | 同名两义×5 | 亦=PSQ entry(PSQ:43 write_data)、RAR entry(RAR:45 revoke)、MB 槽键(MB §2:71=lq_idx@LQIdW)、IQ echo(Block:317) | Block §0 增行：`entry_id` 必须限定结构 |
| seqnum | Block §3.1:327 (Seqnum ban) | 26 | 一致 | 显式禁令+透传口保留 | Block §3.1 |
| rob_idx | Block §2:139 (宽度 not owned) | 数百 | 一致 | 各口以限定词区分(boundary_/load_/ic_squash_) | Block §2 |
| link_head | PSQ §2:79（VSQ 字段、PSQ 写） | 26 | 无定义(宽度) | 结构限定 id(ps_idx∨orb_idx+kind) 无宽度符号 | Block §2 补行 |
| block_ref | Block §0:89 (I18) "block_ref is a VSQ id" | 55 | 一致(带注) | LRQ §2:97 同宣言，但 C_ST 实际读 uop.sq_snap、C_RAR 读 ld_wb_ptr——字段本体仍是 VSQ 空间，规则引用别的键 | LRQ §3.2 各 cause 行注记 |
| sq_phys_idx | Block §0:49 | 40 | 一义两名(已声明) | ≡vsq_id（H6/C1-8）；名字含 "phys" 却指虚拟队列槽——自我声明的陷阱 | Block §0（保留声明，payload 建议改 vsq_id） |
| sq_snap / vsq_snap / lq_snap | Block §0:50 | 27/11 | 一义两名(已声明) | §0:50 明文 "spelled sq_snap in Block §2 and vsq_snap on the squash path" | 维持 |
| allocate | 分散（I1/§3.1 等） | 769 词族 | 漂移(轻) | PSQ entry@STA、LRQ cflow@generation、VLQ/VSQ uop@dispatch、RAR/RAW registration——四种 allocate 均有语境定义 | Block §0 加 "allocate(结构限定强制)" 规则 |
| insert | Block §3.1:295-297 (insert_load/store) | 174 | 一致 | 仅冻结 v1 口名 | Block §3.1 |
| accept | VectorLSQ §1.1:49 (accept_vec_uop); LoadUnit §1.1:34 (s0 accept) | 352 | 一义多名 | accept/admit/admission edge/enq/alloc/generation_alloc/reserve_credits' accept 共指同一 dispatch 时刻（见 F-18） | Block §0 "admission(事件)" 唯一名 |
| mark | Parent §3.2:131; LQSupport §3.6:128 (home) | 1142 词族 | 同名多义(有 home) | squash-mark / TLBI stale mark / retire mark(PSQ §3.4:184 题) / release marking(RAR §3.2:95) / "settled… mark" | LQSupport §3.6 只覆盖 RAR+RAW；§0 需总表（F-20） |
| flush | Block §0:85 (I14 rar_flush_after) | 153 | 同名两义 | RAR flush ⊂ squash 义 vs pipeline flush(LRQ:161) vs mark_stale "full-flush shape"(PSQ:46) vs cbo flush 指令 | F-27 |
| nuke | Block §0:85 (I14); LRQ §3.5:163 "a nuke is a special case of this squash" | 245 | 一致 | raw_nuke kind 定死 | Block §0 |
| squash | Block §6.6:586 + 粒度冲突 | 795 | 同名两义 | uop-granular vs instruction-granular（F-01） | Block §0 |
| kill | StoreUnit §3.9:206; LRQ §1.1:45 cause=killed | 431 | 一致(带注) | pass 之死(StoreUnit) / entry 之死(LRQ 标 cause) / §7 spec retirement(不同域) | F-20 |
| release | Block §0:61 (released 旗标) | 556 | 同名五义 | E1 released / credit release(§0:34/40) / registration release(I18:89) / wait releases(§0:66) / RVV release resolution(StoreUnit §3.4:165) | Block §0（F-19） |
| free / FREE/DEALLOC | Block §6.2 step6 (R4) | 1946 词族 | 一致 | 大写 FREE/DEALLOC 为命名事件；其余 free 均为 free-list 义 | Block §6.2 |
| dealloc | 同 R4 | 313 | 一致 | — | Block §6.2 |
| retire | Block §6.2:548 (R1, "an event distinct from free") | 1136 | 漂移(轻) | "a retired load reading stale memory"(§0:47)——load 侧无 retire 事件（VLQ 出队是 completion 驱动, VLQ §3.3:94）；§7/§8 "retires"=文件退役 | Block §0 注（F-28） |
| settle/settled | Block §3.6:427 (settled escape); §0:53 (settled count) | 91 | 同名三义 | 位义/计数义/meta 义("transport now SETTLED" StoreSet §1.1:52) | §0 |
| drain | Block §0:51 (frontier)/53 (drained); PSQ §3.5:203; LQSupport §3.5:122 | 1263 | 同名四义 | frontier/位/drain engine/free-list pending-free drain/drain-then-trap | §0（F-21） |
| replay vs reissue | LRQ §1.1:41 (replay→reuse fate) / §3.3:151 (selection & re-issue) | 286/404 | 一致 | 与 nuke=refetch 的区分明文（§3.2a:120-131, I18:89） | LRQ §0 |
| wake / wakeup | LRQ §1.2:65 "every wake may be spurious" | 359 | 一致 | mdp_wakeup 口名；C_* wake 语义统一 | LRQ §1.2 |
| forward | PSQ §3.3:163 (forward_query) | 230 | 一致 | — | PSQ §3.3 |
| evict | Block §0:58 (evict-youngest, PSQ→ORB) | 77 | 同名两义 | 另 §0:61 "own eviction"(L1→外部) 方向相反 | §0 注 |
| park | Block §0:59 (NSQ) vs LoadUnit §3.5:173 (s3 D-Cache wait) | 283 | 同名两义(有 home) | 两处均有专节；row-6b 旧 park 已 struck | §0 增 "park(NSQ)/park(s3-Dcache)" |
| promote | Block §0:58 (ORB→PSQ)/§0:59 (NSQ→dispatch) | 343 | 同名两义(可解析) | 各自限定结构 | §0 |
| admit | Block §0:59/I1 | 79 | 见 accept | 与 admission edge 同族 | F-18 |
| sta_done | Block §0:47 | 91 | 一致 | 置/清唯一（write_addr 边/admission 边） | Block §0 |
| addrValid / dataValid | Block §0:45/46 | 35/52 | 同名两义(碰撞) | 与 RAW `datavalid`(RAW:82)、sc_rec `addr_valid`(Block:38; StoreUnit:147)、StoreSet `addr_ready`(:70) 仅差大小写/词序 | Block §0（F-07） |
| allValid | Block §0:44 | 15 | 一致 | — | Block §0 |
| allocated | RAR §2:72/RAW §2:77/PSQ §2 等 | 220 | 一致 | 各结构占用位；与 free-list 的 `valid`（StoreSet 记录 {valid,...}）并存但语境互斥 | — |
| marked | G-42；Parent §3.2:131; LQSupport §3.6:128 | 111 | 一致 | — | LQSupport §3.6 |
| stale | LRQ §2:100 `entries[i].stale` | 303 | 一义两名 | PSQ 同物字段名 `no_valid_translation`(PSQ:128, 括注 stale)；另 "stale id/stale target"(§0:66)/"stale-forwarded"(LoadUnit:175) 为不同义 | Block §0（F-12） |
| scheduled / pass_in_flight | LRQ §0:33 / §2:89 | 31/10 | 一致 | 两 bit 描述语同作 "a pass is in flight"，但置/清边不同且 §0:33 明文裁决 | LRQ §0 |
| recovering | Parent §2:118 (state_recovery FF)/§4.2 | 26 | 一致 | 但清除周期 §4.2 vs §4.4 冲突（F-03） | Parent §2 |
| revoke / revoking | RAR §1.1:45; RAW §1.1:47 | ~15 | 一致 | 与 released 旗标区分清晰 | RAR/RAW §1.1 |
| pending | Parent §3.7:224 (Q-5′ pending table); §2:118 state_pending_lq; LQSupport §3.5 (pending-free); LRQ §1.1:34 pending_*; class-pending(Parent §3.5:197) | 202 | 同名多义(各有 home) | 五个互不相干的 pending 机制 | §0 可不处理，但 TB 断言需限定 |
| drained | Block §0:53 | 169 | 一致 | — | Block §0 |
| canWB | Block §0:67 | 61 | 一致 | 唯一 setter 明文 | Block §0 |
| retired | VSQ §3.2 | 168 | 见 retire | — | — |
| complete_pending | MB §2:75 | 11 | 一致 | 置/清/出生清零齐备 | MB §2 |
| barrier_processed | VSQ §3.6:203 区; 置位者 Block §3.6:431 (g-10 CLOSED) | 61 | 一致 | — | VSQ §3.6 |
| Scaled / Minimal / parity / tier | Block §2.2:182/190, §2.4:244-246, §2.6:255-259 | ~50 | 同名两义(高危) | §2.4 定义的 scaled-down 配置=MinimalLsqV2Config，但同文件内文称 "parity/scaled keep PSQSize/4 — minimal only"，制造不存在的第三档 | F-04 |
| Full | （无档位用法） | 0 | 本集不存在 | — | — |
| variant | Block §0:30 (Template Variant B) | ~10 | 一致 | — | Block §0 |
| strict | StoreSet §3.5:132 (V2-F4) | ~40 | 一致(带注) | 另 strictly_ordered/C_SO 与副词 strictly 混排；无实伤 | StoreSet §3.5 |
| cycle | Block §9（Layer 模型） | 534 | 一致 | 规范时间单位 | Block §9 |
| tick | Block §9:842 (sim_tick); TB §5:151 | 5 | 一致 | 仅模型/TB 层 | — |
| phase | Parent §4.3:255-257 | 28 | 同名两义 | 周期内相位 vs call 内部步("single-phase address write" PSQ §3.1 题; "two-phase allocation" LQSupport §3.5) | 改 call 侧为 step（F-26） |
| layer | Block §9:841 (Layer 1–5) | 18 | 一致 | 各文件引用 Layer 1/5 一致 | Block §9 |
| epoch | Block §2:146 EpochW; Parent §3.4 (tlb_walk level) | 152 | 同名三义 | TLBI epoch / stale_epoch(LRQ:101) / xlate_epoch(PSQ:125) / I13 "commit epoch"(无定义) | Block §0（F-11） |
| era | LRQ §0:32 "cflow era" 等 | 36 | 一致(散文) | 仅历史分期修辞，不入规范规则 | — |
| generation | LRQ §1.1:42 (generation_alloc)/I12 | 207 | 同名两义 | 出生边 vs 版本戳("generation tag", I19:90/G-10) | §0 注（F-34） |
| version | 0 | 0 | 本集不存在 | — | — |
| CalleeIfcCL / CallerIfcCL | Block §3.1/§9 | 30+ 行 | 一致 | — | Block §3.1 |
| Combinational read | Parent §1.2a:32 (mesh home) | 183 词族 | 一致 | 各块 §1.3/§1.4 表题一致 | Parent §1.2a |
| port vs interface | Block §0:76 (I5) vs Parent §1.2b:49 vs TB:17/86 | 378/111 | 无定义(高危) | 二者从未声明等值；I5 单位三写（per interface / per port / per interface per pipeline instance） | F-05 |
| edge | §9/各块 "birth/fate/admission/write/free edge" | 454 | 一致(命名族) | FF-edge 义与事件边义同词，但均有限定词 | — |
| W-row | Parent §1.2b W1–W24 | 全块引用 | 一致 | W6a/W6b 拆分已同步（LRQ:30） | Parent §1.2b |
| backward bus | Block §9:844/849 (bc_*) | 2 | 本集极薄 | "backward control bus" 措辞未出现；仅约定层提及 | Block §9 |

---

## 高危术语榜（Top 10，按"会导致实现做出不同设计"排序）

1. **squash 的 `uop-granular` vs `instruction-granular`**——§0/§9 仍写 uop-granular，G-38 已裁决边界=ROB slot；按旧文实现会重建被 struck 的 `(rob_idx,uop_idx)` pair key，杀错兄弟 uop 或漏杀边界。
2. **`vstart = uop_idx·(VLEN/EEW|SEW) + elem` 两版公式**——trap-resume 的元素粒度在 9 处与 5 处各按不同分母写死；widening/narrowing 指令的恢复位置必有一族实现是错的。
3. **`interface` vs `port`（I5 单位）**——同一 ≤1 call/cycle 律三种单位，多实例/多 caller 边每周期预算是 ×N 还是恒 1 不可判定，端口复用与 credit 检查全部悬空。
4. **`recovering` 的清除拍**——Parent §4.2 与 §4.4 同文件互斥（同拍清 vs 下一拍清），dispatch NACK 窗口长度差一拍，所有同-cycle 注入测试结论可翻转。
5. **`scaled` vs `minimal` 档位**——§2.4 的 scaled-down 配置同时被称为 minimal tier 且注语称 "parity/scaled keep PSQSize/4"，读者要么发明不存在的第三档，要么在错误的 ORBSize 上校验 §2.6 约束。
6. **`entry_id`**——一个 token 指 VLQ 槽/VSQ 槽/PSQ 槽/RAR 槽/IQ-echo 字段五种空间；payload 不限定即可能键错结构。
7. **`vsq_id`/`lq_idx` 双宽度（slot vs age key）**——同 token 兼指 n 与 n+2 位，CAM "lookup by vsq_id" 与年龄比较各需一义；截断/扩展规则靠读者自行推断。
8. **`uopIdx` vs `uop_id`（§0 内部矛盾）**——§0:36 说两个身份不同、§0:43 说三个拼写同指一个 pair；record 键到底含 rob 侧还是 entry 侧决定全部 per-uop 表结构。
9. **`enqueue`(LRQ=fate, never allocation) vs `enq_alloc`(VLQ/VSQ=dispatch 分配)**——同名根反向语义，把 enqueue 当分配将复活被 struck 的 H9 缺陷（首-pass 完成无 free 边）。
10. **`is_frag1` 一位两义**——同一 1-bit 在 load 口=fragment-splice 选择器、在 store `translate_req` 口=跨线 line index，且 §0:64 宣称 "no high side mechanism"；实现者极易在 store 侧按旧 "frag1=高半片" 语义消费。

---

## 逐条发现

### F-01. squash 粒度词在 §0/§9 与 §6.6/G-38 之间未收敛
- 严重度: Blocker
- 类别: 同名两义/粒度词混用
- 位置: `LSQv2_Block_Spec.md:70` §0（live 文本 "squash is uop-granular — no ranges to split"）、`:586` §6.6 题注（"instruction-granular — the boundary is a ROB slot, ADR §20 G-38"）、`:845` §9（"squash is uop-granular (per-uop marks — no ranges to split)"）；`LSQv2_LoadQueueReplay_SubBlock_Spec.md:159` §3.5 标题（"Squash (uop-granular)"）vs `:161` 正文（"**instruction-granular (ADR §20 G-38)**…no `uop_idx` anywhere on this port"）；`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:104` §3.4 标题（"cancel_after — uop-granular"）；`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:40` §1.1（"Uop-granular cancel + recovery"）与 `:153` §3.3 标题；`LSQv2_VectorLSQ_SubBlock_Spec.md:142` §3.5 #2（~~uop-granular~~ → "instruction-granular over the emitted range"）；`LSQv2_StoreUnit_SubBlock_Spec.md:208` §3.9（"the boundary key is the instruction range"）。
- 证据: "squash is uop-granular — no ranges to split"（§0:70）；"the fan-out cancels instruction ranges on both queues … 'uop-granular, no ranges to split' struck"（VectorLSQ:142）。
- 问题: "granular" 一词同时被用于**边界粒度**（ROB slot=instruction）与**受害对象粒度**（per-uop 条目），且 Block §0/§9 的 live 条文仍是被 G-38 struck 的旧表述。按 §0/§9 实现者会保留 pair-key squash（G-38 明令 struck 的形态）；按 §6.6 实现者用 ROB-slot 范围——两者可观测行为不同（边界指令内部 uop 的存活/死亡）。
- 建议: 唯一权威=Block §0 增行 "Squash granularity：boundary=instruction(ROB slot, G-38)；对象=per-uop entries（旧 'uop-granular' 措辞仅允许指对象粒度）"；改写 §0:70、§9:845、LRQ §3.5 标题为限定形式。

### F-02. 规范公式 `vstart = uop_idx·(VLEN/X) + elem` 出现 EEW 与 SEW 两个分母
- 严重度: Blocker
- 类别: 同名两义（SEW/EEW 是 §2.1:168 两个不同参数）/公式不一致
- 位置(EEW 版 9 处): `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:9, 86, 142, 262, 317, 331, 341`；`LSQv2_VectorLSQ_SubBlock_Spec.md:143`；`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:92`。位置(SEW 版 5 处): `LSQv2_Block_Spec.md:578, 681, 741`；`LSQv2_LoadUnit_SubBlock_Spec.md:118`；`LSQv2_StoreUnit_SubBlock_Spec.md:129`。
- 证据: VSQ:86 "the only computer of `vstart = uop_idx·(VLEN/EEW) + elem`" vs Block:741 "`(vstart = uop_…SEW) + elem`"（同一 g-13 裁定的两种落笔）。
- 问题: VSQ 自称唯一计算者并给 EEW 分母，Block/StoreUnit 给 SEW 分母；对 widening（EEW≠SEW）指令 trap-resume 的元素序数将按错误单位重放。两位实现者按各自文件必然产出不同的 R2/R3 恢复行为，至少一族错误。
- 建议: 唯一权威=Block §0 的 vstart 行（:68）写入带单位的公式并对 EEW/SEW 二选一（按 RVV，vstart 以 SEW 元素计）；其余全部站点改为 "§0 vstart 公式（引用不重述）"。

### F-03. `recovering` 的清除拍：同文件 §4.2 与 §4.4 互斥（同拍 vs 次拍）
- 严重度: Blocker
- 类别: 时间单位混用（同拍/下一拍）
- 位置: `LSQv2_LSQParentCL_SubBlock_Spec.md:251` §4.2（"`state_recovery[tid]` clears **the cycle the marks are written** — marks written ⇒ recovering clears"）vs `:265` §4.4 表行（"the mark pass … `recovering` clears **the next cycle** and dispatch resumes forward-only"）；旁涉 `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:153`（"the ONE-CYCLE mark"）、`LSQv2_StoreSetCL_SubBlock_Spec.md:51`（"in the mark's own cycle (non-conserved…)"）、`LSQv2_LSQParentCL_SubBlock_Spec.md:131`（§3.2 "one `@update_once` pass, children apply at their edge"）。
- 问题: recovering 窗口内 insert NACK（§4.2），清除拍差一即 dispatch 恢复时点差一；§4.2 与 §4.4 两读分别得到 0 拍与 1 拍 stall，时序断言测试必有一版红。
- 建议: Parent §4.2 为机制 home，§4.4 latency 行改为引用 §4.2；Block §0 增 "mark-clear timing" 一行统一"mark 写入拍即 recovering 清除"或反向裁决。

### F-04. 配置档位词 `parity / scaled / minimal` 三角互指，存在被引用但未定义的 "scaled（≠minimal）" 档
- 严重度: Blocker
- 类别: 无定义/同名两义（配置词）
- 位置: `LSQv2_Block_Spec.md:182`（§2.2 表头 "Scaled-down (§2.4)"）、`:190`（同一 scaled 列内注 "**minimal only**; parity/scaled keep `PSQSize/4`"）、`:244`（§2.4 标题 "**Scaled-down** parity configuration"）、`:246`（正文 "`MinimalLsqV2Config` … the **minimal tier's** override … parity/**scaled** keep PSQSize/4 … a v2 win must hold in the **scaled config**"）、`:255`（§2.6 "(**parity** 80 ≥ 22; **minimal** 24 ≥ 22)"）、`:259`（"`ORBSize = PSQSize/4` at the **parity and scaled tiers** (**MinimalLsqV2Config** takes the … override)"）、`:144`（"4 in both the §2.2 parity and the §2.4 **scaled** configuration"）。
- 问题: §2.4 定义的唯一小配置叫 `MinimalLsqV2Config` 又称 "scaled-down"，但 §2.2/§2.6 的行文把 "scaled" 当作与 "minimal" **并列**的第三档（scaled 保持 PSQSize/4 而 minimal 取 PSQSize/2）。按"third tier 存在"实现的读者会为不存在的档位校验容量约束（`ORBSize=PSQSize/4` 是否适用 scaled tier 得出相反值）；按"scaled==minimal"实现则 §2.6 的 "at the parity and scaled tiers" 断言直接落空。
- 建议: Block §2.4 首句钉死唯一档位名集（例如 `Parity` 与 `Minimal(=Scaled-down §2.4)` 二档），全文件把混用的 "scaled" 系统性替换；"tier" 一词再加轴限定（VLEN-tier vs config-tier），§2.6 约束逐条标明适用的 (tier, axis)。

### F-05. `interface` 与 `port` 未定义等值，I5 "≤1 call per interface per cycle" 三种单位并存 → 每周期调用预算不可判定
- 严重度: Blocker
- 类别: 同名两义/无定义
- 位置: 规则文本：`LSQv2_Block_Spec.md:76`（I5 "one call per **interface** per cycle … use multiple **interfaces** (one **port** per lane)"）、`:843`（§9 "≤ 1 call per interface per cycle"）、`:811`（M6 "one `write_addr` **port** per STA lane, ≤1 call/**port**/cycle"）；`LSQv2_LSQParentCL_SubBlock_Spec.md:49`（§1.2b 题注 "each row ≤ 1 call/**port**/cycle"）、`:16`（§0 I5 per interface）；`LSQv2_LoadUnit_SubBlock_Spec.md:30`（"≤ 1 call per interface per cycle **per pipeline instance**"）、`LSQv2_StoreUnit_SubBlock_Spec.md:27`（同 per instance）；`LSQv2_TestbenchInjection_Spec.md:17`（"injectors call LSQ **ports** ≤ 1 call/**port**/cycle"）、`:86`（"One call per **port** per cycle (**I5**)"）；callee 方法表的列头实测为 **Port**：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:39`、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:39`、`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:36`、`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:33`、`LSQv2_LoadQueueRAR_SubBlock_Spec.md:41`、`LSQv2_LoadQueueRAW_SubBlock_Spec.md:43`、`LSQv2_LoadUnit_SubBlock_Spec.md:58`、`LSQv2_StoreUnit_SubBlock_Spec.md:53`、`LSQv2_VectorLSQ_SubBlock_Spec.md:47`、`LSQv2_MergeBuffer_SubBlock_Spec.md:47`——而 `LSQv2_StoreSetCL_SubBlock_Spec.md:45` 与 `LSQv2_LQSupport_SubBlock_Spec.md:28` 同位置列头写作 **Method**；CallerIfcCL 输出表的列头又分裂：LoadUnit:70/StoreUnit:66/VectorLSQ:71 用 **Port**，MergeBuffer:57/StoreSetCL:56/VectorLSQ:56 用 **Signal**——同一 I5 律在 interface/port/method/signal 四个单位词间游移。多 caller 边实例：`LSQv2_LSQParentCL_SubBlock_Spec.md:83`（W19 "**StoreUnit / VectorLSQ** → VSQ `set_executed`"）、`:91`（W24 "StoreUnit STD / VStd → PSQ `write_data`"）、vs `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:42`（"`set_executed` … **StoreUnit §1.2 is the sole store-side producer** … ≤ 1/cycle"）、`LSQv2_StoreUnit_SubBlock_Spec.md:73`（同 "sole store-side producer"）。
- 证据: "One call per port per cycle (I5)"（TB:86 直接把 port 写作 I5 单位）vs "≤ 1 call per interface per cycle per pipeline instance"（LoadUnit:30）。
- 问题: interface（Ifc 方法）、port（物理口/车道）、instance（流水线实例）三种单位从未定义等值；W19/W24 这类多 caller 行，"每 interface" 意味着各 caller 独立计 1、"每 port" 意味着 callee 侧合计 1，两者对 `write_data`/`set_executed` 的每周期到达率相差 2 倍（storeAddrPorts=2×VStd…）；且 W19 把 VectorLSQ 列为 caller 而 callee 行宣称 StoreUnit sole producer——caller 身份本身也冲突。实现者 A（per-callee-port 聚合）与 B（per-instance×N）会建出深度不同的接收缓冲与 credit 检查，至少一种违反 §2.6/§6 的 bound 断言。
- 建议: Block §3 增设 "Transport taxonomy" 唯一行：定义 interface=一个 CalleeIfcCL 方法端点、port=其物理车道（多口时逐车道）、并声明 I5 的计量单位（建议 "≤1 call per (interface, caller-instance) per cycle，callee 侧聚合上限另表"）；Parent §1.2b 与 TB 的两处 per-port 措辞、LoadUnit/StoreUnit 的 per-instance 后缀统一改为引用该定义；W19 caller 归属裁决为单一生产者。

### F-06. `entry_id` 一个符号五种键空间，payload 不限定即歧义
- 严重度: Major
- 类别: 同名两义
- 位置: `LSQv2_Block_Spec.md:130`（VLQ slot "the `lq_idx`, `entry_id` for a load"）、`:132`（VSQ slot "`sq_idx`, `entry_id` for a store"）、§0:43（`uop_id := (entry_id, uop_idx)` 泛指）、`:317`（`iq_dispatch_echo` 携带 entry_id=队列槽）；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:43`（`write_data` payload `(tid, **entry_id**, byte_lanes,…)`=PSQ 槽）；`LSQv2_LoadQueueRAR_SubBlock_Spec.md:45`（`revoke (tid, **entry_ids** ≤ LoadPorts)`=RAR 槽）；`LSQv2_MergeBuffer_SubBlock_Spec.md:71`（"**entry_id** = the uop's VLQ entry (`lq_idx`, at `LQIdW` width)"）；`LSQv2_LoadUnit_SubBlock_Spec.md:83`（flow_fault payload `entry_id`=lq_idx）；`LSQv2_LoadQueueRAW_SubBlock_Spec.md:47`（revoke entry_ids=RAW 槽）。
- 问题: 同一 token 在 5 个结构里指 5 个 id 空间、两个宽度（LQIdxW/LQIdW）；PSQ `write_data(entry_id)` 若被读成 §2 定义的 "entry_id=队列 slot" 即把 PSQ 槽与 VSQ 槽互换。
- 建议: Block §0 增行规定 "entry_id 永不裸用，必须写 `<struct>_entry_id`（如 `ps_entry_id`）或复用既有专名（lq_idx/ps_idx/…）"；上列 8 处 payload 逐一改写。

### F-07. `dataValid/addrValid` 与 `datavalid/addr_valid/addr_ready` 仅大小写之差指不同位
- 严重度: Major
- 类别: 同名两义（拼写碰撞）
- 位置: PSQ 位（有定义）：`LSQv2_Block_Spec.md:44-46` §0；RAW 位（另一语义）：`LSQv2_LoadQueueRAW_SubBlock_Spec.md:47, 52, 82, 97, 113, 164, 188, 196`（`entries[i].datavalid` "XS-correspondence match gate"、"optimistic-`datavalid`"）；sc_rec 位：`LSQv2_Block_Spec.md:38`（同一格内 `sc_rec={valid, addr_valid,…}` 与 "`sc_rec.valid ∧ addrValid`" 并存！）、`LSQv2_StoreUnit_SubBlock_Spec.md:147`（"record sc_rec[vsq_id] and set its local `addr_valid`"）；StoreSet 位：`LSQv2_StoreSetCL_SubBlock_Spec.md:70`（storeList 字段 `addr_ready`）、`:112-116`（mark_store_addr_ready 置 `addr_ready`）；frontier 侧同族词 `st_addr_ready`/`data_ready`/`data_invalid`（`LSQv2_LoadUnit_SubBlock_Spec.md:175` park 退出枚举）。
- 问题: 七个近邻拼写分属 PSQ/RAW/sc_rec/StoreSet/frontier 五种互不蕴含的位；grep/代码生成/跨文件核对必然串线，§0 只覆盖了其中两个。
- 建议: Block §0 增 "Valid-flag 命名族表"（每一位一行：owner/置清边/语义），并把 RAW `datavalid` 改名（如 `reg_data_seen`）、sc_rec `addr_valid` 与 PSQ `addrValid` 至少一个改形。

### F-08. `uopIdx` vs `uop_idx` vs `uop_id`：§0 两行互相拆台，大小写是唯一（不可靠）区分符
- 严重度: Major
- 类别: 同名两义 + §0 内部矛盾
- 位置: `LSQv2_Block_Spec.md:36`（§0 Uop 行："**Two identities are in play and they are distinct**: architectural `(rob_idx, uopIdx)` … record key `uop_id := (entry_id, uop_idx)`"）、`:43`（§0 uop_id 行："The three legacy spellings (`uopIdx` payload / `uop_idx` VSQ-VLQ field / `uop_id` StoreUnit) **all denote this pair**"）；live 混用处：`LSQv2_VectorLSQ_SubBlock_Spec.md:49`（accept_vec_uop 携带 `(tid, rob_idx, **uopIdx**, pc, is_load)`）、`:227`（"consecutive-`uopIdx` assertions"）、`LSQv2_MergeBuffer_SubBlock_Spec.md:99-100`（arbitration "oldest `(rob_idx, entry_id)` first" 而括注 "the MB arbitration key is the **`uop_id` pair**"——(entry_id,uop_idx) 与 (rob_idx,entry_id) 两种元组同段并写）、`LSQv2_StoreUnit_SubBlock_Spec.md:208`（VStd pass 键 = `(vsq_id, uop_idx)`）。
- 问题: §0:43 的 "all denote this pair" 直接取消 §0:36 声明的身份二分；MB 同一行里 "uop_id pair" 与实际元组不同构。实现者按 §0:43 会把 wake/issue 的架构对 (rob_idx,uopIdx) 当 record key 使用——§0:36 恰恰警告过 D-1=B 下 rob_idx 不唯一。
- 建议: 唯一权威=§0 Uop 行的双身份表述；删除 §0:43 的 "all denote this pair" 句；MB:99 的 "uop_id pair" 改为实际元组名；所有 payload 字段名统一 `uop_idx`，`(rob_idx, uop_idx)` 一律写作显式专名 `arch_id`。

### F-09. `enqueue`（LRQ：fate 边，"never an allocation"）与 `enq_alloc`（VLQ/VSQ：dispatch 分配）同词根反义
- 严重度: Major
- 类别: 同名两义
- 位置: `LSQv2_LoadQueueReplay_SubBlock_Spec.md:41` §1.1（`enqueue` "**The s3 fate edge — never an allocation**"）、`:109` §3.1 标题（"Birth at generation + enqueue at s3 (the two edges)"）；`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:35`/`:82`（`enq_alloc`="Dispatch allocation"）；`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:38`/`:98`。
- 问题: 动词 enqueue 在本集同时= 分配（VLQ/VSQ 义）与 结局报告（LRQ 义）；把 LRQ `enqueue` 当分配口将复现被 struck 的 H9 缺陷（首-pass 完成无处 free）。
- 建议: LRQ 口改名 `fate_report`（或 §0 增行定义两种动词义）；三处引用同步。

### F-10. `is_frag1` 一位两用：load=fragment-splice 选择器，store=跨线 line index，且 §0:64 声称 "no high side mechanism"
- 严重度: Major（已声明但仍为活体歧义）
- 类别: 同名两义
- 位置: `LSQv2_Block_Spec.md:143`（ReqTagW `[is_sq:1][is_frag1:1][idx:N]`）、`:155-157`（§2.1 下注：load 侧 splice 义；M5 store 侧=LINE INDEX `0=low/1=high`）、`:64`（§0 "there is no 'high side' mechanism" + "the two carry `is_frag1` = the line index"）、`:308/:312/:313`（resp/req payload 携带位）、`:739`（g-frag1 KEEP）；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:42`（`alloc_tlb_txn (tid, vsq_id, **is_frag1**)`）；`LSQv2_LSQParentCL_SubBlock_Spec.md:73`（W11 `LoadDCacheResp(idx, is_frag1, …)`）；`LSQv2_LoadQueueRAR_SubBlock_Spec.md:193`、`LSQv2_LoadQueueRAW_SubBlock_Spec.md:203`（各声称本路径不读该位）。
- 问题: 同一字段名在两类口上语义正交（完成拼接 vs 请求身份）；读 §0:64 的人会认为 frag1 已死，读 PSQ:42 的人会把它当高半片标记写入 DTLB 键——M5 的裁定注只在 §2.1 表下存在。
- 建议: §0 为该位设立唯一行（两种角色按口方向定义），或更优：store 侧改名 `cross_line_lane`，port 表全部用新名，load 侧保留 `is_frag1`。

### F-11. `sre_id` 全集合 51 处使用、无任何定义处；`epoch` 一词四指
- 严重度: Major（自包含性缺口）
- 类别: 无定义
- 位置: sre_id 站点（抽样全列）：`LSQv2_Block_Spec.md:84`（I13 唯一散文定义"identity anchors … commit-cancellable via SRE epochs"）、`LSQv2_LoadQueueRAW_SubBlock_Spec.md`（12 行）、`LSQv2_LoadQueueReplay_SubBlock_Spec.md`（5 行）、`LSQv2_LoadUnit_SubBlock_Spec.md:60`（execute_load 携带）、RAR(3)/LSQParent(6)/TB(2)/VLQ(2)。epoch 侧：`LSQv2_Block_Spec.md:146`（§2 EpochW=TLBI epoch）、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:43/:125`（`xlate_epoch`）、`LSQv2_LoadQueueReplay_SubBlock_Spec.md:101`（`stale_epoch`）、Block:84（"commit epoch"——未定义、无宽度、无生产者）。
- 问题: sre_id 的宽度/空间/生产者在本集不可解析（引用 ADR 0042 但集内无落点）；四个 epoch 名中只有 TLBI level 有 §2 行，"commit epoch" 是 I13 检查项的必要输入却无处定义——两位实现者对 "sre_id predates the boundary load's commit epoch" 会各自发明计数器。
- 建议: Block §0 增 `sre_id`/`SRE epoch` 行（宽度符号、生产者块、与 TLBI epoch 的关系）；xlate_epoch/stale_epoch 在 §2 各补一行说明与 `epoch` level 的取值关系。

### F-12. TLBI stale 位在 LRQ 叫 `stale`、在 PSQ 叫 `no_valid_translation`，散文里又叫 "stale/Nacked"
- 严重度: Major
- 类别: 一义两名
- 位置: `LSQv2_LoadQueueReplay_SubBlock_Spec.md:100-101`（`entries[i].stale`/`stale_epoch`）、`:46`（`tlbi_inv` "The stale mark's write edge"）；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:128`（`no_valid_translation`（`stale`/`nacked`）——同一行括注承认为别名）、`:277`（`mark_stale` sets `no_valid_translation`）；`LSQv2_Block_Spec.md:48`（cflow-resident "none stale/Nacked"）、`:89`（I18 同）；`LSQv2_LSQParentCL_SubBlock_Spec.md:153`（W13 row "the whole cancel IS this row"）。
- 问题: 一个跨结构不变量（"stale 条目不得 drain/retire"）用三种名字书写，验证清单/grep 型门（Block §7 sweep）无法机械执行。
- 建议: §0 增 "stale-mark" 唯一行（规范名建议 `stale`，PSQ 字段保留但注明 ≡），I18/§0:48 统一引用规范名。

### F-13. `sibling` 三层级共用（模块/uop/规范文件），另有隐喻 "sibling facts/frontiers"
- 严重度: Major
- 类别: 同名两义
- 位置: 模块级：`LSQv2_Block_Spec.md:3`（"datapath sibling of IEW"）、`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:31`（"called by the parent / **siblings**"）；uop 级：`LSQv2_Block_Spec.md:43`（"names ONE **sibling**"、"a later **sibling** uop"）、`LSQv2_MergeBuffer_SubBlock_Spec.md:12/21/52`（younger siblings/sibling pass）、`LSQv2_VirtualStoreQueue_SubBlock_Spec.md`（6 行）、`LSQv2_LoadUnit_SubBlock_Spec.md:197 区`；文件级：`LSQv2_Block_Spec.md:242`（"that label is gone **at the sibling** (VectorLSQ §8 #6)"）；隐喻：`:56`（"its two **sibling facts**"）。
- 问题: §0:36/43 的核心论点（rob_idx 不能区分 siblings）与块间路由描述（parent/siblings）共用一个词；文件级用法 "at the sibling" 在跨块一致性检查中会被误读为 uop 级。
- 建议: §0 定义 "sibling uop" 为唯一术语；其余改词（sibling block→peer block；sibling spec→adjacent spec）。

### F-14. 同一数据/故障返回边在 LoadUnit 叫 `flow_data`/`flow_fault`、在 MergeBuffer 叫 "cflow return beat / cflow return fault"，且被自认为未决
- 严重度: Major
- 类别: 一义两名 + flow/cflow 粒度词冲突
- 位置: `LSQv2_LoadUnit_SubBlock_Spec.md:83`（"| vector `flow_fault` | MergeBuffer (MergeBuffer §1.1) | …"）、`:197`（"A faulting cflow delivers `flow_fault`"）、`:264`（test_return_payload_entry_id 提及 flow_fault）；`LSQv2_MergeBuffer_SubBlock_Spec.md:52`（"cflow return fault … **Naming (M20)**: … `flow_fault` survives only as LoadUnit's live signal name … **a cross-family naming item**, not a second interface"）、`:107`（M20 注）、`:205`（§7 delta 行）；`flow_data` 同族（MB:52 提及）。
- 问题: 一条边的两个 live 名并存且名字根（flow）与 §0:34 的 flow 静态义冲突（运行时返回按定义属 cflow）；caller/callee 表跨文件对不上名。
- 建议: ADR/§0 裁决统一为 `cflow_return_data`/`cflow_return_fault`，LoadUnit §1.2 三处随改；M20 "cross-family naming item" 转为 CLOSED。

### F-15. `ElemIdxW` 被声明 "no LSQv2 normative consumer"，而第四个拼写 `elem` 是规范性活字段
- 严重度: Major
- 类别: 一义四名 + 声明失实
- 位置: `LSQv2_Block_Spec.md:174`（§2: "Width of `elemIdx` / `elemIdxInsideVd`. **Reserved**: no LSQv2 normative consumer"）、`:34`（§0 Flow 行用 `elemIdxInsideVd`）；live 的 `elem`：`LSQv2_StoreUnit_SubBlock_Spec.md:119`（"The faulting element index `elem` is known HERE, at s0"）、`:150`（`fault_latch[vsq_id].elem`）、`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:42`（set_executed payload "identity plus `elem` plus FaultInfo"）、`:86`（vstart 公式）；历史拼写 `elem_idx_inside_vd`：`LSQv2_MergeBuffer_SubBlock_Spec.md:12/78/88/109/167/201`、`LSQv2_VectorLSQ_SubBlock_Spec.md:137`（后者已注 "retired … name"）。
- 问题: 宽度 home 声称无消费者，但存在一个从未登记进 §2 表的活元素索引字段 `elem`（其宽度未声明）；camel/snake 混拼四形。
- 建议: §2 的 ElemIdxW 行改为 `elem` 的宽度 home 并删 Reserved；§0:34 统一写 `elem`（或 `elem_idx`），MB 历史形全部加引号注。

### F-15b. `chunk` 三粒度：uop="VLEN-sized chunk"、8B slice、INDEXED chunk_idx
- 严重度: Minor→Major 边界；计 Minor（有 VEC-1 钉）但列入高危榜外
- 类别: 粒度词混用
- 位置: `LSQv2_Block_Spec.md:36`（Uop 定义 "One VLEN-sized **chunk** of a vector instruction"）、`:169`（VLENB "Bytes per uop **chunk**"）、`:360`（`chunk_idx` "INDEXED-with-chunking … chunk ordinal"）；`LSQv2_VectorLSQ_SubBlock_Spec.md:132`（"each flow is one 8 B slice … `EEW = 64` required — the 8 B slice **is** the uop's element"）、`:137`（"each whole-chunk slice flow"）。
- 问题: chunk 在 uop 级与 8B 级与 index 级三处指不同尺寸；UNIT_STRIDE_WHOLE 靠 EEW=64 钉住 flow=element 才不与 §0 Flow 行矛盾——若未来放开 EEW（文中多处提 "up to VLEN"），同一词族会同时违反两条定义。
- 建议: §0 增行声明三种 chunk 的限定名：`uop-chunk`/`8B-slice`/`idx-chunk`，把 §3.4 表的 slice 命名统一。

### F-16. StoreSetCL 的 `sq_idx` 后缀键（producer_sq_idx/squashed_sq_idx/ss_dep.sq_idx）在 slot/age 两宽度间未声明取值宽度
- 严重度: Major
- 类别: 同名两义/宽度不明
- 位置: `LSQv2_StoreSetCL_SubBlock_Spec.md:47`（check_inst 返回 `producer_sq_idx`）、`:51`（squash 入参 `squashed_sq_idx`）、`:32`（§1 宽度行：STORED keys=VSQIdW(n+2)，"the former 'which this spec's keys are written at' claim on VsIdxW was ADR §20 G-33's defect"）、`:26`；`LSQv2_Block_Spec.md:66`（"an `ss_dep.sq_idx` wait releases"）、`:429`（`ss_dep{valid, **sq_idx**, strict}`）；对照正例：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:48`（"The field name is `vsq_ids` — RULED; the former `sq_idxs` spelling … superseded"）。
- 问题: LRQ 侧的同类改名已 RULED（sq_idxs→vsq_ids），StoreSet 的返回值/入参却仍留 `*_sq_idx` 名且未声明携带的是 n+2 位年龄键还是 n 位槽——check_inst 的调用者（dispatch/parent 组合 ss_dep）无法确定是否需要零扩展。
- 建议: 依 §20 G-18/G-33 把三处改名 `producer_vsq_key`/`squashed_vsq_key`/`ss_dep.vsq_key` 并在 §1.1 Args 注明 `VSQIdW`。

### F-17. `vsq_id`/`lq_idx` 单 token 兼指 slot(n) 与 age key(n+2)，两种宽度间无命名拆分
- 严重度: Major
- 类别: 同名两义
- 位置: `LSQv2_Block_Spec.md:42`（"VSQ id (age key) … `VsIdxW`/`SQIdxW` are its low n slot-index bits"）、`:130-134`（§2 四行拆分定义）、`:66`（Space 行：比较用 LQIdW/VSQIdW）；比较点：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:161`（"compared at **`LQIdW`** (the load age key)"）、`LSQv2_LoadQueueRAR_SubBlock_Spec.md:103/113`；索引点：`LSQv2_VirtualLoadQueue_SubBlock_Spec.md` §2 表（entries 按槽索引）、`LSQv2_StoreSetCL_SubBlock_Spec.md:116`（"storeList CAM lookup **by `vsq_id`**"——存储键为 n+2，入参宽度未注）、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:285`（"its **age key** is the `vsq_id`"）。
- 问题: 规则文本要求"比较在年龄键宽度、数组索引在槽宽度"，但载体 token 相同；CAM "lookup by vsq_id" 的入参若来自槽宽生产者（如被 G-33 修前的 StoreSet 旧 defect 所证），高位段扩展/截断错误已经发生过一次，现仍无 per-payload 宽度声明。
- 建议: §0 增规则行："凡携带 vsq/lq id 的 payload 必须显式写 `(slot@VsIdxW)` 或 `(key@VSQIdW)`"；或在 §2 引入 `vsq_key`/`lq_key` 专名供比较语境使用。

### F-18. dispatch 时刻的动词链无唯一事件名（insert / accept / admit+admission edge / enq_alloc / alloc / generation_alloc / reserve_credits' accept）
- 严重度: Major（自包含性）
- 类别: 一义多名
- 位置: `LSQv2_Block_Spec.md:76/59/47`（I5/NSQ/sta_done "the **ADMISSION** edge"）、`:295-297`（`insert_load`/`insert_store` 冻结口）、`:242`（`accept_vec_uop` bound L10）、`:270`（"last load uop reaches `execute_vec_load` **accept**"）、`:341 区`（§4 Sub-block Map）、`:41`（"reserve_credits' **accept** resets sta_done"）；`LSQv2_LSQParentCL_SubBlock_Spec.md:120`（§3.1 "**Dispatch / insert** routing (**admission** = credit edge + NSQ slack)"）、`:59`（W1e accept_vec_uop）；`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:82`（§3.1 "**Dispatch allocation** (enq_alloc)"）；`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:98`；`LSQv2_LoadQueueReplay_SubBlock_Spec.md:42`（scalar **s0 accept**）；`LSQv2_VectorLSQ_SubBlock_Spec.md:106`（"Dispatch **accept**"）。
- 问题: 同一个生命周期瞬间在 8 处用 7 种动词；§0 术语表不收录任何一个（allocate/insert/accept/admit 均无行）。TB 断言 "at admission…"、"on accept…"、"on insert…" 各自可指不同调用序位（尤其 insert_* 是口名、admission 是父块判定、accept 是子块接收）。
- 建议: Block §0 增事件表：`admission`(父判定) → `accept`(callee 接收) → `allocation`(结构占用) 三级动词分工并逐文件改写关键句（至少 §0/§3.1/Parent §3.1/两块 §3.1 标题）。

### F-19. `release` 一词五机制（E1 位 / credit release / registration release / wait release / RVV release-semantics）
- 严重度: Major
- 类别: 同名两义
- 位置: `LSQv2_Block_Spec.md:61`（§0 `released` 定义——仅覆盖 E1 义）、`:337`（§3.2 "E1 — snoop/**release** (RAR)"）、`:34/:40`（credit "releases the second credit"）、`:89`（I18 "release at `is_not_before`"——registration 义）、`:66`（"an ss_dep.sq_idx wait **releases**"——唤醒义）、`:55`（"The other four **release** or exclude it"）；`LSQv2_LoadQueueRAW_SubBlock_Spec.md:100`（§3.2 "**Entry release**"）；`LSQv2_LoadQueueReplay_SubBlock_Spec.md:31`（"its **release** producer"）；`LSQv2_StoreUnit_SubBlock_Spec.md:165`（§3.4 "SC — reservations and the **release** resolution (C-6/C-7)"——memory-ordering release）；`LSQv2_LQSupport_SubBlock_Spec.md:122`。
- 问题: §0 只给 E1 位一个定义，其余四种 release 依赖读者按上下文归类；特别是 SC/fence 的架构 release 与微架构 release（自由/解除阻塞）在 VSQ `retire_ready`/`barrier` 规则中同段出现。
- 建议: §0 `released` 行扩为 "release 用法总表"（5 行，各给专名建议：E1-release/credit-return/registration-withdrawal/wake/unblock/ordering-release），RAW §3.2 改 "entry withdrawal" 与 §3.1 registration 成对。

### F-20. mark/flush/nuke/squash/kill 动词阶梯无汇总定义（各义分置五文件）
- 严重度: Minor
- 类别: 一义多名/无汇总定义
- 位置: `LSQv2_Block_Spec.md:85`（I14：RAR flush ⊂ squash、RAW nuke ⊂ squash）、`:586`（§6.6 squash/redirect）、`LSQv2_LoadQueueReplay_SubBlock_Spec.md:163`（"A nuke is a special case of this squash"）、`LSQv2_StoreUnit_SubBlock_Spec.md:206-208`（§3.9 Kill/redirect：pass "dies"/"killed"）、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:184`（§3.4 题 "**Retire mark** (set_can_wb)"）、`LSQv2_LoadQueueRAR_SubBlock_Spec.md:95`（§3.2 "**Release marking** (the E1 consumer)"）、`LSQv2_LQSupport_SubBlock_Spec.md:128`（§3.6 "shared **squash-mark** rule (the home)"）。
- 问题: 五个动词各有局部定义，但没有一处一张表说明互相包含关系（nuke⊂squash；kill=pass 侧 squash；mark=G-42 的延迟 squash；retire mark≠squash；release marking≠任何 squash）；跨文件检查 "squash ∩ canWB=∅" 一类不变量时需要读者自行拼装。
- 建议: Block §0 增 "cancellation verb ladder" 一行（squash⊃{nuke, flushAfter}, kill=pass-side squash, mark=deferred squash, retire-mark/release-mark=非 squash 旗标动作，各自 home 指针）。

### F-21. `drain` 四机制共享一词
- 严重度: Minor
- 类别: 同名两义
- 位置: `LSQv2_Block_Spec.md:51`（`drain` frontier）、`:53`（`drained` 位）、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:203`（§3.5 **drain engine** 发 `dcache_store_pa_req`）、`LSQv2_LQSupport_SubBlock_Spec.md:122`（§3.5 FreeList "**pending-free drain**"）、`LSQv2_LoadQueueReplay_SubBlock_Spec.md:165`（"The frees this squash feeds are **DRAINED** … the **drain** pops ≤ free_width"）、`LSQv2_Block_Spec.md:68`（R2 "**drain**-then-interrupt"）、`:558`（AMO-**DRAIN**）。
- 问题: "drain 推进"（frontier 义）与 "drain 弹出"（free-list 义）与 "drain 发射"（engine 义）在同段出现时（LRQ:165 一段即三种）依赖限定词；§0 对后两种无行。
- 建议: §0 `drained` 行旁增注：frontier.drain / PSQ.drain-engine / FreeList.drain-step / trap.drain 四义指针表。

### F-22. `settle(d)` 三义：frontier settled-escape / psLsElem settled count / meta "已裁决"
- 严重度: Minor
- 类别: 同名两义
- 位置: `LSQv2_Block_Spec.md:55`（"not yet **SETTLED**: a drained/freed/retired entry has left the candidate set"）、`:427`（§3.6 "settled escape" 定义）、`:53`（"The reading is on the **settled** count"——psLsElem 结算后）、`:58`（"the §14 G-3 **settled** escape"）、`LSQv2_StoreSetCL_SubBlock_Spec.md:52`（free_store 行 "its transport now **SETTLED**"=已裁决）、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:262 区`（settled 计数）。
- 问题: settled-escape（位离开集合）与 settled-count（阶段完成）是两个可区分状态词，又与散文 "SETTLED=ruled" 撞车。
- 建议: 计数义改 "post-STA settled → **finalized** psLsElem"；meta 义统一 "RULED"。

### F-23. `park` 两种 live 驻停（NSQ credit-parking vs LoadUnit s3 D-Cache park），row-6b 旧 park 已 struck
- 严重度: Minor
- 类别: 同名两义（各有 home）
- 位置: `LSQv2_Block_Spec.md:59`（NSQ "**Vector-only** parking"）、`:89`（"no row-6b load **park**"、"no load-side visibility park"）；`LSQv2_LoadUnit_SubBlock_Spec.md:173-181`（§3.5 "**Park at s3** (the D-Cache wait — deliberate divergence)"，含 §13 R5/F6-3 范围声明与 "This park is not where translation outcomes settle" 辨析）；`LSQv2_LoadQueueReplay_SubBlock_Spec.md:32/55`（"row-6b **park** is the old reading"）。
- 问题: 两 park 各自定义清楚，但 I18 的"不存在 load park"式口号与 LoadUnit §3.5 的 live park 并存，跨块断言（"a parked pass blocks its s2→s3 handoff"）需要读者先做术语裁决。
- 建议: §0 增 "park(NSQ-credit) / park(s3-dcache-wait) / park(row-6b, DELETED)" 三行表。

### F-24. `promote`/`evict` 的双向搬移共用词
- 严重度: Minor
- 类别: 同名两义
- 位置: promote：`LSQv2_Block_Spec.md:58`（ORB→PSQ "the oldest-best entry **promotes** into the PSQ"）、`:59`（NSQ→dispatch "**promotion** is in VSQ order"）、`:89`（"C_SMF's promote-or-drain"）、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:229-243`（§3.6 STANDING exchange）。evict：同 §0:58（"**evict-youngest**" = PSQ→ORB）、§0:61（"own **eviction**" = L1→外）、`:58`（"addr-ready **evictions**"）。
- 问题: PSQ↔ORB 的 swap 同时叫 promote（上行）与 evict（下行），NSQ 的 promote 又是另一条路径；evict 还兼 cache-line 离去义。
- 建议: 各以结构限定（ORB-promote / NSQ-promote / ORB-swap-in / line-eviction），§0 ORB 行加一句 "本交换的两半在别处各被称 promote/evict"。

### F-25. `pass` 模型层与硬件层双义
- 严重度: Minor
- 类别: 粒度词混用
- 位置: 硬件义：`LSQv2_LoadUnit_SubBlock_Spec.md:197`（"**One cflow = one pass**"）、`LSQv2_LoadQueueReplay_SubBlock_Spec.md:33`（"a **pass** is in flight"）、`LSQv2_Block_Spec.md:34`（"**two-pass** high-side splice"）；模型义：`LSQv2_LSQParentCL_SubBlock_Spec.md:131`（"one `@update_once` **pass**"）、`:251`（"the **mark pass** is one cycle"）、`LSQv2_MergeBuffer_SubBlock_Spec.md:103`（"one **pass**, whole-slot"）。
- 问题: LoadUnit §3.4 "exactly one fate per **pass**" 与 Parent §3.2 "one `@update_once` **pass**" 同词不同层；G-42 的时序句 "the mark pass is one cycle" 若按硬件义读即得错误结论。
- 建议: 模型层改词 "sweep/eval pass→`@update_once` **step**"，或 §9 定义 "模型 pass" 强制写作 "@update_once pass"。

### F-26. `phase`：周期内相位 vs 调用内部步（single-/two-phase）
- 严重度: Minor
- 类别: 同名两义
- 位置: `LSQv2_LSQParentCL_SubBlock_Spec.md:255-257`（§4.3 "**Per-cycle phase ordering**"）、`:251`（"the multi-step squash **phase** is STRUCK"）；`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:37 区`（§3.1 题 "allocation + **single-phase** address write"）、`LSQv2_LQSupport_SubBlock_Spec.md:122`（§3.5 "FreeList **two-phase** allocation"）、`LSQv2_LSQParentCL_SubBlock_Spec.md:257` 区（ReadOperand "Phase A" 跨块引用，LoadUnit:197 区 / VectorLSQ:134）。
- 建议: 后两类改 "step"（allocation step 1/2），"phase" 仅保留给周期内时序。

### F-27. `flush`：RAR flushAfter / pipeline flush / TLBI "full-flush shape" / cbo flush
- 严重度: Minor
- 类别: 同名多义
- 位置: `LSQv2_Block_Spec.md:85`（I14 "an RAR **flush** preserves…"）、`LSQv2_LoadQueueReplay_SubBlock_Spec.md:161`（"entries whose lq_idx lies in the **flushed** range"）、`:90`（"a surviving older store with un-issued STA + **flush**"）、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:46`（mark_stale "**full-flush shape**"）、`LSQv2_StoreUnit_SubBlock_Spec.md` §3.2 区（cbo "**flush**/clean/inval" 指令类）。
- 建议: §0 I14 行加注三种非指令义；cbo 义为架构词汇可保留。

### F-28. `retire`：store 事件 / load 散文 / 文件退役三义
- 严重度: Minor
- 类别: 语义漂移
- 位置: `LSQv2_Block_Spec.md:548`（§6.2 "**Retire** (R1 — an event distinct from free, R4)"）、`:47`（"a **retired** load reading stale memory"——而 load 的队列出队按 `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:94` §3.3 是 "**completion**-driven"）、`:55`（"not yet **retired**/freed/deallocated"）、§7/§8 全族（"what this **retires**"）。
- 建议: §0 增注：retire(store)=VSQ R1 事件；load 侧禁用 retire 描述出队（用 completed/dequeued）；§7 "retire" 改 "supersede"。

### F-29. 宽度 home 缺行：`mb_index`、`psLsElem`、`link_head`、`lrq_idx` 无命名宽度符号
- 严重度: Minor
- 类别: 无定义（宽度）
- 位置: `LSQv2_Block_Spec.md:128-149`（§2 表有 RarIdxW/RawIdxW/PsIdxW/OrbIdxW，但无 MbIdxW/LrqIdxW/PsLsElemW；`TlbHintW`:145 顺带给出 load-side hint=IdxW(LRQSize)）；消费者：`LSQv2_MergeBuffer_SubBlock_Spec.md:49`（alloc_slot 返回 mb_index）、`LSQv2_LoadQueueReplay_SubBlock_Spec.md:42`（返回 lrq_idx）、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:79`（link_head）、`LSQv2_Block_Spec.md:40`（psLsElem）。
- 问题: RarIdxW/RawIdxW 因 "sub-block residue" 专门补了行，同类符号（mb_index/lrq_idx/psLsElem/link_head）却仍靠隐式公式；§2.6 的 sweep (c)（:678）断言 "every XIdxW resolves"——这些符号根本没进表，无从 resolve。
- 建议: §2 表补四行（或声明 "结构内部 id 沿用 IdxW(结构容量)" 的通则）。

### F-30. §0 对 `is_before` 族的使用普查数与实测不符（自证数字失效）
- 严重度: Minor
- 类别: 无定义(计数失实)/可验证性
- 位置: `LSQv2_Block_Spec.md:65`（"~71 uses set-wide, ~21 as is_before, ~37 as is_not_before"）、`:783`（§7 同数）；实测（grep -o token, 15 文件）：is_before=57、is_not_before=99、is_after=49（合计 205 出现）。
- 问题: MC-11 修正行的"覆盖面自证"以错误的计数为凭；§7 sweep 若要复核该数即不可可复现。
- 建议: §0:65 计数改口径（"定义式调用 ~71，其余为引用性重复"）或删除数字，sweep (c) 类检查改用可复现判据。

### F-31. `vl_new` 与 `vl_eff` 等值未声明（一义两名）
- 严重度: Minor
- 类别: 一义两名
- 位置: `LSQv2_Block_Spec.md:37`（§0 "vl_eff := fault_elem"）、`:413`（§3.5(b) create_vec_load 携带 `vl_new`）；`LSQv2_MergeBuffer_SubBlock_Spec.md:115`（"**`vl_new = fault_elem`**"）、`:143`（"`vl_new` sideband"）。
- 建议: §0 vl_eff 行补 "端口载名 `vl_new`（仅截断 uop 非 None，MB §3.4 #6a）"。

### F-32. `cflow_hint` ≡ `tlb_hint`：同一 lrq_idx 在两条边上两名（已声明的别名）
- 严重度: Minor
- 类别: 一义两名（自声明）
- 位置: `LSQv2_Block_Spec.md:145`（"cflow_hint ≡ tlb_hint: both name the lrq_idx carried as the D-Cache/TLB hint"）、`:312`（dcache_load_pa_req 携带 `cflow_hint`）、`:311`（translate_req 携带 `tlb_hint`）；`LSQv2_LoadQueueReplay_SubBlock_Spec.md:45`（G-16 hold 条件同时引用两名）。
- 建议: 可接受；建议 §2.6 sweep 把两名的 port 清单并入 I5 检查，防第三次改名。

### F-33. `ssit`/`ssid`/`SSID`/`SSIDW` 单字符差命名族 + 未定义的 "probe group width"
- 严重度: Minor/Editorial
- 类别: 拼写陷阱/无定义
- 位置: `LSQv2_Block_Spec.md:140-141`（SSID not-owned 行 + "the (non-existent) `SsIdxW` definition"注）、`LSQv2_StoreSetCL_SubBlock_Spec.md:66-70`（`ssit` 字段、`ssid` 字段并存）、`LSQv2_Block_Spec.md §3.1` 区（VAProbe "`probe group width`" 未量化）。
- 建议: SSIT/SSID 在 §0 加一行拼写辨析（表 vs id）；probe 口宽改用 `DTLBPorts` 符号。

### F-34. `generation`：出生边义与版本戳义双载
- 严重度: Minor
- 类别: 同名两义
- 位置: 出生义：`LSQv2_LoadQueueReplay_SubBlock_Spec.md:42`（`generation_alloc` "The birth edge"）、`LSQv2_Block_Spec.md:83`（I12 "**generation**-side backpressure"）、`:89`（"fresh **generation-time** LRQ entry"）；版本戳义：`:90`（"the alternative was a **generation tag** on sq_snap — REJECTED"）、`:428`（"carrying the latched value on the re-issue as a **GENERATION TAG**"）、`:146`（"the stamp is the *era*"）。
- 建议: 版本戳义统一改 "epoch tag"（与 §2:146 一致），避免与 cflow-generation 撞词。

### F-35. `forward_resp` 枚举值 `data_invalid / incomplete / cbo_blocked` 无 §0/PSQ 定义 home
- 严重度: Minor
- 类别: 无定义
- 位置: `LSQv2_LoadUnit_SubBlock_Spec.md:175`（"a forward **miss** … `data_invalid`/`incomplete`/`cbo_blocked` → leave park into row 3"）；PSQ §3.3（forwarding 规则，:163-183 区）给出 uniform line+bitmap key 但未见三值枚举的定义行；`incomplete` 与 MB slot 的 "bitmap not full" 完成义（MB §3.2:94）语面重叠。
- 建议: PSQ §1.2 `forward_resp` 定义三种非 hit 值及其与 `allValid`/`has_exception` 的推导关系；LoadUnit 引用之。

### F-36. `block_ref` 的 "VSQ id" 全称断言与 C_ST/C_RAR 实际取键不符
- 严重度: Minor
- 类别: 语义漂移
- 位置: `LSQv2_Block_Spec.md:89`（"**`block_ref` is a VSQ id** — C_MA/C_SMF compare it…"）、`LSQv2_LoadQueueReplay_SubBlock_Spec.md:97`（"What it waits on — **a VSQ id (I17)**: … for C_ST the effective key is `uop.sq_snap`…"（同一行内自我限定））、`:142`（C_RAR 唤醒用 `¬is_after(uop.lq_idx, ld_wb_ptr)`——LQ 空间，block_ref 不参与）。
- 问题: 全称句（"block_ref is a VSQ id"）对 C_ST（用 sq_snap 替代）与 C_RAR（用 lq 空间）不严格成立；按全称句实现 C_RAR 的登记释放键会选错空间。
- 建议: I18 行改为逐 cause 表（cause→键空间→比较宽度），LRQ:97 现有句保留为其精确化版本。

---

**覆盖率结论（供主 agent）**：7 个词族全部完成定义处+站点普查；术语总表 80+ 行；实测确认 5 条 Blocker（squash 粒度、vstart EEW/SEW、recovering 清除拍、scaled/minimal 档位、interface/port 单位）与 14 条 Major。port vs interface 的混用（三种单位写法 + callee 表列头称 Port + W19 caller 归属冲突）使 "≤1 call/interface/cycle" 在多 caller/多实例边不可判定。
