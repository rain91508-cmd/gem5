## 覆盖范围与总体评价

全文通读 `LSQv2_LoadUnit_SubBlock_Spec.md`（319 行，§0–§8 全部逐行），点状核对 `_TEMPLATE_CL_Block_Spec.md` Appendix A/B、主规范 `LSQv2_Block_Spec.md` §2/§6.1/§0 索引行、以及 PSQ §3.3/§1.2、RAW §3.1、MergeBuffer §1.2/§2/§3.1/§3.2、VectorLSQ §3/§7、StoreUnit §3.1a、LRQ(Replay) §1.1/§2、ADR 0043 §1/§11/§15/§20 相关行。

总体：接口面（§1.1/§1.2）、s3 决定表（§3.4）、park（§3.5）、TLBI（§3.10）、AMO-DRAIN 窗口证明（§3.9）在**标量主路径**上写得相当闭合，forward 结果映射与 PSQ §3.3 无漂移（已核对 `data_invalid→C_FF`、`incomplete∨cbo_blocked→C_SMF`）。缺陷集中在三条缝上：(1) **标量 line-crossing 高侧 pass 的身份**——全文最核心的 `lrq_entry_id / cflow_hint / tlb_hint` 机制对 row 1 源没有任何生产者；(2) **vector cflow 数据返回与生命周期**——ADR §20 G-35 把 gather 移走后，本文件把"谁写 renamed destination"写成自己、§1.2 端口行与 MergeBuffer §3.1 #2 又记成 MergeBuffer，且 `state_coalesce`/`uop_early_fired` 的 free 边与 kill 判定无触发源；(3) **replay/stale 两条重入路径**与 §1.0 stage contract 互相拆台（是否重发 `translate_req` 两处矛盾，导致 `C_TM` 重放的 resolved address 没有写入者）。另有多处"同一规则两处各写一遍且条件不一致"（ordering gate 的 generation-hold vs s2 verdict；`stale` 的置位条件；s1 抑制高侧的条件）。Variant B 结构基本合规（§1.2 CallerIfcCL Outputs、§2 mutation-discipline callout 均在），但 line 15 引用的 §9.2 不存在。

发现 33 条：Blocker 4、Major 22、Minor 5、Editorial 2。

---

### F-01. 高侧（frag1）pass 的 `lrq_entry_id` 没有任何生产者
- 严重度: Blocker
- 类别: 5（另含 1）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:40 / §1.0 s0；:49 / §1.0 s0 仲裁 row 1；:102 / §2 `s0_l`；:154 / §3.4 inputs；:189 / §3.6 #4
- 证据:
  - "`lrq_entry_id` = the `lrq_idx` this pass's source names — the `generation_alloc` return for a birth (row 3/row 4; …) or the `lrq_reissue` payload's `lrq_idx` for a re-issue (row 2; M-12)"（:102）
  - "`LoadDCacheResp` **matched by `cflow_hint` against `pass.lrq_entry_id`**"（:154）
  - "the high side is a pipeline pass with **no entry of its own**"（:189）
- 问题: §2 只声明了 row 2/3/4 两个 id 生产者，而 §1.0 仲裁 priority-1 的高侧 pass 不在其中；该 pass 仍要独立 translate（§3.1 #2 `tlb_hint := lrq_idx`）、独立发 `dcache_load_pa_req`（§3.3 #3 携带 `cflow_hint`）、并可能命中 row 5 park 或 row 6 splice 后"the first-failing side's cause is enqueued … for the cflow's LRQ entry"（§3.6 #6）——这些动作都要用一个 LRQ entry 号，而文本从未说明高侧如何提到低侧 generation 返回的 `lrq_idx`。
- 建议: 在 §1.0 s0 row 1 与 §2 `s0_l` 行补第三类生产者："head 的 s0/s1 将自身 `lrq_entry_id`（low side 的 `lrq_idx`）随高侧 payload 一起注入"，并在 §3.1 #2/#3.3 #3 显式声明高侧的 `tlb_hint`/`cflow_hint` 等于该继承值；唯一规范来源落在 §2 `s0_l` 行 + §3.6 #2/#4，§1.0 只引用。若刻意让高侧不用 `cflow_hint`（只靠 ADR-0022 tag `(idx,is_frag1)` 路由），则必须改写 §3.4 row 5/5b/6 与 §3.1 #2 的归属规则。

### F-02. "line-crossing = 一个 cflow" 与 "one translate + one beat / one LRQ entry per cflow" 直接冲突
- 严重度: Blocker
- 类别: 1（另含 2）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:11 / 引言；:40、:126 / §3.1 #1 class (c)；:187 / §3.6 #2/#4
- 证据:
  - "one cflow per pass, one LRQ entry per cflow"；"one translation + one dcache beat per cflow"（:11）
  - "the two halves are **one cflow** — one LRQ entry, one RAR registration, one RAW slot"（:187）
  - "re-translating independently"（:187，即两次 translate、两次 beat、两个 pass）
- 问题: 同一个标量 line-crossing access 被 §3.6 #4 定义成 1 个 cflow，却在同一文件里拥有 2 个 pass、2 次 translate、2 个 beat，违反引言与 §3.1a #2/§3.1 #4 当作不变式陈述的 "one translate + one beat per cflow"；也与 ADR 0043 §1 的 cflow 定义（"all active element bytes … falling into ONE 64 B line form one cflow"，StoreUnit §3.1a 复述）矛盾——跨线天然就是两个 cflow。下游 RAR "one entry per cflow" 法则、LRQ 计数、`test_misaligned` 断言全依赖这个身份选择。
- 建议: 二选一并全文对齐。推荐：把标量 line-crossing 明确定义为"两个 line-granular cflow（low/high），共享**一个 access**：一个 VLQ `lq_idx`、一个 LRQ entry（由 low cflow 在 generation 取得）、一个 RAR/RAW 注册"，把 :11 的口号限定为 "one LRQ entry per **load access**"，并在 §2/LRQ §2 标注 high cflow 不占 entry 是**例外**；唯一来源 = §3.6 #4（其余 :11/:126/:187/§0 line 19 一律引用它）。

### F-03. replay 是否重发 `translate_req` 两处矛盾，导致 `C_TM` 重放的地址没有写入者
- 严重度: Blocker
- 类别: 1（后果为 5）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:40 / §1.0 s0；:62 / §1.1 `lrq_reissue`；:73 / §1.2 `write_resolved_addr`；:236 / §4
- 证据:
  - s0 职能含 "`translate_req` issue (ADR 0022 tag; + the `epoch` stamp taken here)"（:40，无任何源限定）
  - "The pass re-derives everything EXCEPT the address — it departs from the entry's `resolved_addr`"；"When **clear** (every ordinary cause-driven replay), the address is used as-is"（:62）
  - "`write_resolved_addr`: 1 call/cycle at s1, **per pass that latched a translate HIT**"（:73）
- 问题: 若 replay 也在 s0 发 `translate_req`，则 §1.1/§3.10/§4 的 "departs from the stored address"、`retranslate` bit 的存在意义全部落空；若 replay 不发 translate（如 §1.1 所述），则 `C_TM` 类重放（s1 miss → skip s2 → s3 enqueue → LRQ 等 DTLB answer 匹配 wake）在答案返回时已无 pass 可 latch "translate HIT"，其 entry 的 line PA 永远没有写入者，重放只会带着未解析地址离开——文本对这条最常见的路径没有闭合。
- 建议: 在 §1.0 s0 行加限定："re-issue（row 2）仅当 `retranslate` 置位或 entry 的 `resolved_addr` 缺 line PA 时发 `translate_req`"，并在 §3.2 #4/§3.4 row 3 明确 `C_TM` 的答案由谁消费、由谁经 `write_resolved_addr` 落地（若答案是 LRQ 直接消费，则唯一来源应落 LRQ §3.2，本文件只引用）。

### F-04. vector 返回数据的"写者"未定：本 block 直写 destination vs §1.2 记为对 MergeBuffer 的调用
- 严重度: Blocker
- 类别: 1（另含 2、7）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:43 / §1.0 s3；:82 / §1.2 "vector return-beat scatter"；:121 / §3.1a #4；:164 / §3.4 row 6；:253 / §5
- 证据:
  - "**cflow completion → … (vector) direct partial write into the renamed destination**"（:43）
  - "a completing cflow's beat **writes its own elements partially into the renamed destination** (`dest_vec_reg`)"（:121）
  - "`vector return-beat scatter` | **MergeBuffer (MergeBuffer §1.1)** | `(mb_index, rob_idx, uop_idx, entry_id, byte-key set …, data)`"（:82）
  - 对端："write the byte **into the renamed destination register** … routed by this cflow's own `mb_link` … and set the corresponding bits of `elem_valid`"（MergeBuffer §3.1 #2；并见 MB §1.2 `dst_initialised_set` MB→VLQ）
- 问题: §1.0/§3.1a #4/§3.4 row 6/§3.7/§5 五处把 destination 的 partial write 与 first-arrival 策略初始化写成本 block 的动作，而 §1.2 唯一的 vector 数据边其 consumer 是 MergeBuffer，MergeBuffer §3.1 #2 又明确认领该写与 `dst_initialised_set`；本文件 §1.2 没有任何指向 WriteBack/PhysRegFile 的 vector 写端口，也没有 VLQ init-flag 边。按本文本实现会出现两个写者（或一个写者 + 无端口）。
- 建议: 统一为"本 block 只在 s3 向 MergeBuffer 发 beat（byte-key set + data + `entry_id`），由 MergeBuffer §3.1 #2 执行 destination partial write、first-arrival 初始化与 `dst_initialised_set`"，把 :43/:121/:164/:197/:253/:240（§4 call order 的 "the vector partial write"）改为"feed the beat to MergeBuffer"；唯一来源 = MergeBuffer §3.1 #2，本文件 §1.2 行保留端口事实。顺带把该行标题 `vector return-beat scatter` 改掉（scatter 已被 G-35 废除）。

### F-05. `stale` 的置位条件两处相反
- 严重度: Major
- 类别: 1
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:109 / §2 `stale`；:220 / §3.10 (i)；:282 / §6 `test_tlbi.py`
- 证据:
  - "`stale` | False | `tlbi_inv` while **translated-but-unresponded**"（:109）
  - "(i) every **in-flight pass** of `tid` that **already consumed a translate result** (s1-latched and beyond) is marked `stale`"（:220）
- 问题: 一个说"已发出 translate、尚未收到响应"的 pass 被标记，另一个说"已消费 translate 结果（s1 及之后）"的 pass 被标记，二者恰为互补窗口；照 §2 实现会漏标所有已消费 PA 的在飞 pass（用陈旧 PA 完成读），照 §3.10 实现则 §2/§6 的测试断言（"Stale marking of translated-unresponded passes"）失败。
- 建议: 以 §3.10 为唯一来源（epoch 比对已覆盖未响应窗口，:135 也如此说明），将 :109 的 set 条件改写为 "`tlbi_inv` while s1-latched-and-beyond（已消费 translate 结果）"，并把 :282 测试行的措辞同步；两处不应各存一条条件。

### F-06. stale pass "从当前 stage"重发 `translate_req`，违反 §1.0 stage contract，且 stale 态在 s3 无驻留处
- 严重度: Major
- 类别: 1（后果 5）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:40、:41 / §1.0 s0/s1；:72 / §1.2 translate_req "Fired"；:220 / §3.10
- 证据:
  - "A stale pass may not complete, enqueue, fire violations, or register; it **re-issues `translate_req` from its current stage**."（:220）
  - "`translate_req` issue … **the `epoch` stamp taken here**"（:40，s0 职能）；`translate_req` 的 Fired 列只写 "s0; s1-stale re-issue"（:72）
- 问题: §1.0 把 translate 发起与 epoch 打Stamp 定为 s0 专属，§1.2 也只承认 s1 一处例外，而 §3.10 允许"s1 及之后"任意级（含 s2、s3）就地重发；更关键的是 s3 上的 stale pass 既不许 complete/enqueue/fire/register，§2 又只有 `hold.frag0`/`hold.park` 两个 hold 槽（park 由 row 5 决定，与 stale 无关），该 pass 没有任何声明的驻留状态与出口，实例被无限阻塞。
- 建议: 收敛为唯一机制：stale 的在飞 pass 一律**回到 s1 等待 fresh result**（不重发请求，由 §3.1 #2 的 outstanding-request 重发点承担），或统一走 row 3 的 cause-driven re-issue（需新增 cause，与 LRQ 8-cause 集冲突须先裁定）；在 §2 增加显式 stale-hold 槽及其容量/出口，并把 §1.0 s1 行、§1.2 Fired 列、§3.10 三处指向同一句规则。

### F-07. 同一 ordering gate 写成两套机制（generation hold vs s2 per-pass verdict），标量路径两不立
- 严重度: Major
- 类别: 1（另含 6）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:27 / §0 I12；:120 / §3.1a #3 (ii)；:42 / §1.0 s2；:143–:147 / §3.3 #1；:160 / §3.4 row 3
- 证据:
  - "MDP/ordering gates are per-uop … **the whole uop's cflow generation is held until the gate passes** (§3.3)"（:27）
  - "Scalar loads are uniform: the scalar s0 accept IS a 1-flow cflow generation"（:120）
  - s2 职能 = "Per-uop ordering gate … **gate-passed passes issue the query bundle**"（:42）；row 3 = "`C_SO`/`C_ST`/`C_MA`(s2) → Replay"（:160）
- 问题: 对 vector，gate 在 generation 处拦（无 pass、无 entry）；对 scalar，§1.0 仲裁 row 4 无 gate 条件、entry 已在 s0 出生，随后在 s2 判 gate、s3 以 row 3 重放——但 §0/§3.1a #3 用同一句话声称"scalar 也是 generation hold"。两种说法对 scalar 互斥（entry 是否已分配、是否走 LRQ 重放、是否 `free_count ≥ k` 计数），且未声明谁是权威；§3.1a #3(ii) 还引用 §3.3 作为自己的规则来源，形成双向引用。
- 建议: 拆成两条并各给唯一来源：`§3.1a #3(ii)` = vector 的 generation hold（只影响 coalesce 发射）；`§3.3 + §3.4 row 3` = scalar 的 pass 级 gate → `C_SO/C_ST/C_MA` 重放；删去 :27 与 :120 中"scalar 同样 generation hold"的表述，改为"scalar 在 s2 判 gate、经 row 3 重放（entry 已出生）"。

### F-08. misaligned AMO/SC 的 raise（C-9）在 s0 四分类中没有入口，分类不再 total
- 严重度: Major
- 类别: 1（后果 5）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:126 / §3.1 #1 (a)–(d)；:131 / §3.1 #6；:215 / §3.9 C-9；:263 / §6 `test_alignment_classes.py`
- 证据:
  - 四分类："aligned / in-line misaligned / line-crossing head（scalar only）/ **vector-unaligned → raise**（vector only）"（:126）
  - "A **misaligned AMO/SC raises** `addr_misaligned` (C-9 — no fragment split, no second translate; the scalar §3.6 line-crossing path does not serve atomics)"（:215）
  - "Assert the classification is **total** (no address falls through unclassified)"（:263）
- 问题: 一个跨线（或 in-line）misaligned 的标量 AMO 按 §3.1 #1 落入 class (c)（line-crossing head → 走 §3.6 高侧 pair），而 §3.9 禁止 atomic 用该路径并要求 raise；四分类没有 atomic 臂，raise 的判定点/优先级（与 (b)/(c) 谁先）也未写，:263 的 total 断言因此不可满足。
- 建议: 在 §3.1 #1 增加第五类 (e) "scalar atomic/LR-SC 非自然对齐 → raise（先于 (b)/(c) 判定）"，明确"misaligned"的判定基准是 `size` 的自然对齐还是 line-crossing，并把 §3.9 C-9 一句改为引用 §3.1 #1(e)，测试行同步补 atomic 用例。

### F-09. vector cflow 命中 RAR violation 时，`violation_req` 所需的 `sre_id` 没有来源
- 严重度: Major
- 类别: 5（另含 4）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:61 / §1.1 `execute_vec_load`；:80 / §1.2 `violation_req`；:143 / §3.3 #1（矢量 marks 载体清单）；:161 / §3.4 row 4
- 证据:
  - "`violation_req` … `(kind='rar_flush_after', payload=rob_idx+sre_id, target=own pc)`"（:80）
  - row 4 无 scalar/vector 限定："assert `violation_req(rar_flush_after, payload=rob_idx+sre_id, target=own pc)`"（:161）
  - 矢量端口 payload 无 `sre_id`；Q-5′ 表只补五项 "`sq_snap`, `ss_dep{…}`, `aq_class`, `strictly_ordered` and `pc`"（:143）
- 问题: vector cflow 同样跑 §3.1–§3.5 并在 s2 做 RAR `alloc_and_query`，因此 row 4 可达；但该 pass 的 `sre_id`（SRE/nuke anchor）在 `execute_vec_load`、`state_coalesce`、Q-5′ 表中都查不到，trap 路径对矢量不闭合。
- 建议: 要么在 §1.1 `execute_vec_load` 与 §3.3 #1 的矢量载体清单中补 `sre_id`（与 `pc` 同批 dispatch-latch），要么在 row 4/§3.4 显式声明"矢量 cflow 不参与 RAR violation（改由 … 处理）"并给出替代闭合路径；唯一来源应为 §1.1 端口行 + §3.3 #1 载体清单。

### F-10. LR 的 `C_ST` 归类自相矛盾：宣称在 AMO-DRAIN scope 内，但 gate 只测 `aq_class`
- 严重度: Major
- 类别: 1（另含 3）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:21 / §0 ADR 0020；:25 / §0 ADR 0043 §10；:145 / §3.3 #1；:209 / §3.9
- 证据:
  - "`aq_class` is decoded at dispatch from the frozen `is_atomic`/`is_acquire`"（:21/:60）
  - "else `aq_class ∧ ¬is_not_before(drain_frontier, sq_snap)` → verdict `C_ST`"（:145）
  - "AMO-DRAIN, scope **AMO+LR+SC**; one drain wait per atomic"（:209）
- 问题: 一个普通 LR 只带 `is_lr`，既非 `is_atomic` 也非 `is_acquire`，按 :21 不会被标 `aq_class`，于是 :3.3 的 C_ST 永不拦它，与 :209 声称的"LR 也在 drain 等待范围内"矛盾；实现者无法判断 LR 是否需要等到 `drain_frontier ≥ sq_snap` 才做 PA read。
- 建议: 二选一：在 §3.3 #1/§3.9 明确 LR 也被 dispatch 标 `aq_class`（并给出与 AMO half 的 once-per-atomic 规则），或把 :209 的 scope 收窄为 "AMO load half only（LR/SC 由 §3.9 的 `set_reservation`/reservation 语义处理）"；唯一来源 = §3.3 #1 的 C_ST 谓词。

### F-11. §3.4 声称"exactly one fate per pass"，row 4 却规定同一 pass 走两行
- 严重度: Major
- 类别: 1（另含 3）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:152 / §3.4 标题；:154 / 输入与优先级说明；:161 / row 4；:163 / row 5b
- 证据:
  - "Evaluated in priority order; **the first matching row wins**"（:154）
  - row 4 "**Fire + continue** … Then, independently: data available → complete per row 6; not available → park per row 5"（:161）
- 问题: row 4 是 fire-and-continue，与"first matching row wins / exactly one fate"直接冲突；row 5b 也要求越过 5 再判 6。此外 :169 的 hard assert 只覆盖"一次 enqueue"，没有定义"一个 pass 允许几行命中"，导致 row 2/3 与 row 4 的组合（fault+violation）在 §6 :270 用另一套说法（"fault+violation → fault"，即 violation 被吞）与 row 4 的"fire then continue"并存。
- 建议: 把 §3.4 改为两段式并显式命名：*side-effect rows*（1/4 的 fire 动作，可与后续并行）与 *fate rows*（2/3/5/5b/6，互斥且唯一）；将标题改为 "exactly one **fate** per pass（row 4 为副作用行，不占 fate）"，并在 :270 测试行用同一术语。

### F-12. head park 与"高侧继续推进并停在自身 s3"互斥；高侧先完成时无行可落
- 严重度: Major
- 类别: 1（后果 5）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:188 / §3.6 #3；:175 / §3.5；:106 / §2 `hold.frag0`
- 证据:
  - "if the head **parks**, the high side continues and holds at its own s3 stage register behind it (deterministic stall; no second hold slot)"（:188）
  - "Structural cost: the parked instance **blocks its s2→s3 handoff**, so its s0/s1 stall behind it"（:175）
  - "`hold.frag0` … Set by: **s3 of a completed misaligned head**"（:106）
- 问题: park 的定义就是占住 s3 并阻塞 s2→s3 交接，高侧不可能"继续"进 s3；若改成高侧停在 s2，文本未说。反过来，若高侧先于 head 完成（head 走 row 5 park、之后由 forward hit 退出），高侧在 `hold.frag0` 无效的 s3 上没有任何行匹配（row 6 要求 splice 条件），构成死状态。
- 建议: 在 §3.6 #3 改写为"head park 期间高侧被 s2→s3 交接阻塞（不占额外槽）"，并在 §3.4 增补一行"高侧 pass 且 `hold.frag0` invalid → 等待/重放（与 row 5 同槽，声明谁先）"；唯一来源 = §3.6 #3 + §3.4 新行，§3.5 只引用。

### F-13. §3.6 #8 丢弃高侧的枚举缺 `C_RAR`/`C_RAW`
- 严重度: Major
- 类别: 5
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:193 / §3.6 #8；:160 / §3.4 row 3；:41 / §1.0 s1
- 证据:
  - "**Head replays after the high side was injected** (any row-3 cause decided at s3 — `C_SO`/`C_ST`/`C_MA`/`C_FF`/`C_SMF`)"（:193）
  - row 3 的 cause 集含 "`C_RAR`/`C_RAW` (s2)"（:160）
- 问题: 高侧在 head 的 s1 之后一拍注入（:41/:187），而 `C_RAR`/`C_RAW` 在 s2 latch、s3 决定重放——此时高侧已在飞；:193 的枚举把它们排除在外（`C_TM` 的排除可由 :41 解释为注入前抑制，这两个不能），于是高侧继续推进、可能以 row 4/6 fire 副作用或发第二次 enqueue，正好违反该条自己声明的"a high-side replay would double-enqueue the cflow's LRQ entry"。
- 建议: 把 :193 改为"any row-3 cause"（与 :160 集合完全一致），并把抑制条件也统一（见 F-27）；唯一来源 = §3.6 #8。

### F-14. row 1（kill）"Drop silently"不 revoke 本 pass 已做的 RAR/RAW 注册
- 严重度: Major
- 类别: 5
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:158 / §3.4 row 1；:160 / row 3；:175 / §3.5
- 证据:
  - row 1: "**Drop silently**: no marks, no signals, no enqueues."（:158）
  - row 3: "revoke this pass's RAR/RAW registrations (incl. held park entries, §3.5)"（:160）
  - §3.5: "Registrations persist (NOT re-registered)"（:175）
- 问题: 被 kill 的 pass 若已通过 s2（做过 `RAR alloc_and_query` / `RAW register`，或正持有 park 的注册），row 1 只声明不发 marks/signals/enqueue，没有声明 revoke，也没有引用"由父规范/RAR/RAW 的 squash fan-out 负责"的条目；本文件唯一的 revoke 出口是 row 3，因此按文本实现会留下陈旧 RAR/RAW 注册（可能误 nuke 后续复用同 `lq_idx` 的 entry）。
- 建议: 在 row 1 增补一句"kill 同时 revoke 该 pass 的 RAR/RAW 注册（或由 W13 squash fan-out 的 … 行负责——此处点名）"，二选一并给出唯一归属；若归属在 RAR/RAW/父规范，须在 :158 引用其精确小节号，否则视为不闭合。

### F-15. `kill_cflow` 的"the uop dies"没有判定规则；`state_coalesce` 的 "frees on squash" 没有触发源
- 严重度: Major
- 类别: 3（另含 5）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:65 / §1.1 `kill_cflow`；:110 / §2 `state_coalesce`；:204 / §3.8；:66 / §1.1 redirect filter
- 证据:
  - "if … the uop's `uop_early_fired` is set **and the uop dies** (vector, §2 `state_coalesce`), fire the owed `fu_real_complete`"（:65）
  - "a per-cflow kill with the uop still alive settles NOTHING"（:204）
  - "the record frees on **squash** or at its own discharge"（:110）
- 问题: `kill_cflow` 是按 cflow（`lrq_idx`）逐个点名的列表，本文件没有任何规则说明此 block 如何从"部分 cflow 被点名"推出"整个 uop 死了"（该 uop 是否还有未生成的 cflow、是否尚有在飞 pass 都未知）；反向地，一个被 generation hold 住、一个 cflow 都没发的矢量 uop 被 squash 时既无 LRQ entry（LRQ 无法点名通知），也没有在飞 pass（row 1 filter 不触发），其 `state_coalesce` 记录没有任何声明的释放边——记录按 :110 要活到 settlement，泄漏即成死状态。
- 建议: 规定唯一判据（例如：`kill_cflow` 以 uop 粒度发送，载荷为 `(lq_idx, uop_idx, isvec, …)` 且 `lrq_idx` 列表仅作明细；或由本 block 每周期用 committed redirect register 的 `rob_idx` 区间扫描 `state_coalesce` 记录并释放——后者的比较键需在本文件点名），并写明"settlement 与 squash 同周期时的先后与幂等"；唯一来源 = §2 `state_coalesce` 行 + §1.1 `kill_cflow` 行（§3.8 引用）。

### F-16. kill 补偿"remainder queued"没有承载状态，违反本文件自己的 mutation discipline
- 严重度: Major
- 类别: 5（另含 3）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:65 / §1.1 `kill_cflow`；:98–:112 / §2；:266 / §6 `test_early_fired_write_edges.py`
- 证据:
  - "The compensation drains at the IQ completion-port width per cycle, **remainder queued** (§20 G-34's rate, carried to this path)."（:65）
  - "**Mutation discipline:** stage latches are written only by their producing stage at the pass edge; `hold.*` only by s3"（:112）
- 问题: §2 的字段表没有任何 pending/queue 结构来保存跨周期未发完的 `fu_real_complete`，而 discipline 只允许 stage latch 与 `hold.*` 两类状态；同时 I5（:30）规定"每接口每周期每实例 ≤1 调用"，与"按 IQ completion-port 宽度每周期排空"在多实例下的合成速率上限也未给出。
- 建议: 在 §2 增加显式字段（如 `state_kill_pending[tid]`：位宽、入队来源、排空速率、与 `state_early_fired`/`uop_early_fired` 的相互作用、reset），并在 §4 给出该队列与 per-instance 上限的合成规则；唯一来源 = §2 新行 + §1.1 `kill_cflow`。

### F-17. 矢量 early 是 per-uop 一次，`fu_nack` 却按 cflow 触发，重复 NACK 未被 dedupe
- 严重度: Major
- 类别: 5
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:201 / §3.8 fu_early_complete；:202 / §3.8 fu_nack；:160、:162 / §3.4 row 3/row 5
- 证据:
  - "at most **ONE `fu_early_complete` per uop** … later sibling pops fire nothing"（:201）
  - "`fu_nack`: fired at s3 iff … **`uop_early_fired` is set (vector)** and the pass does NOT complete with data this cycle (park or replay)"（:202）
  - "The invariant: **one `fu_real_complete` per vector uop issue** … (C3 — N entry-unit pairs over-decremented it)"（:204）
- 问题: 一个 uop 的 N 个 cflow 各自 park/replay 时都会命中 :202 的条件而各发一次 nack，而同一段落用 C3 的"过计数"论证把 real 收敛为每 uop 一次；对同一 early 的多次 nack 是否合法、IQ 侧如何计数，本文件与 :204 的论证不对称，属于同类缺陷漏改。
- 建议: 在 §3.8 的 `uop_early_fired` 语义中补一个 per-uop 的 `uop_nack_fired`（或规定 nack 只在"该 uop 第一次未获得数据"时发一次），并在 §6 `test_shift_register_early.py`/`test_vector_fire_carveout.py` 补断言；唯一来源 = §2 `state_coalesce` 字段行 + §3.8。

### F-18. `expected_data` / `predicted_fill` 没有生产者与存放处，空集情形未定义
- 严重度: Major
- 类别: 4（另含 3）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:201 / §3.8 vector form (b)；:231 / §4；:100–:110 / §2；:118 / §3.1a #1
- 证据:
  - "pushed at **prediction-final time** — generation complete … AND all emitted cflows' `expected_data` (the cflow's expected data-arrival cycle) are set — with depth `(predicted_fill + 1) − WAKE_LEAD − now`, where `predicted_fill` = max over the emitted cflows of `expected_data`"（:201）
  - "On NACK (an `expected_data` **increase**) the register is DISCARDED and re-pushed"（:201）
- 问题: `expected_data` 是矢量 early 定时的唯一输入，但全文没有任何端口、§2 字段或外部规范声明它由谁在何时写入、更新（NACK 时的"increase"由谁观测）、存放在哪个结构（LRQ entry？`state_coalesce`？），本文件的"stateless per pass"与 §2 的字段表也无法容纳它；同时 :118 明确允许"零 cflow uop"，此时 `max(∅)` 与 push 条件不可计算。
- 建议: 在 §2 的 `state_coalesce` 记录字段中列出 per-cflow `expected_data` 并指明写入者（建议：本 block 在 s2 发 PA read 时按 §4 的 TB-bounded 延迟写入，唯一来源 = §3.8 + §2 行），并给零 cflow uop 一个明确规则（不 push、不发 early，real 由 MergeBuffer vacuous 完成）；否则该公式不可实现。

### F-19. §2 级存字段表缺 s3 输出所需的 identity 字段；`hold.frag0` 只存 `{data}` 不足以 splice
- 严重度: Major
- 类别: 4（另含 3）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:102 / §2 `s0_l`；:106 / §2 `hold.frag0`；:189 / §3.6 #4；:74、:79、:85 / §1.2
- 证据:
  - "`s0_l` … cflow + `vaddr` + byte set + misalign-head flag + high-side-pending + `lrq_entry_id`"（:102）
  - "`hold.frag0` … `{data}` waiting for the high side's splice"（:106）
  - "splice (shift-merge the two beats **per the line offset**)"（:189）
- 问题: 文件以"a pass carries everything it needs（stateless-per-pass）"为总纲，但 §2 从未列出 s3 各输出所依赖的 `rob_idx`/`sre_id`/`pc`/`lq_idx`/`cluster_id`/`iq_local_id`/`is_lr`/`is_amo_half`/`aq_class`/`memory_type` 等字段在哪个级存中（`mark_committed(lq_idx,rob_idx)`、`violation_req`、`fu_real_complete(cluster_id,iq_local_id)`、`set_reservation(…,rob_idx)` 都需要），"every decision lands exactly once" 的可核验性因此落空；`hold.frag0` 缺 line offset/byte-set，splice 无法按文本完成。
- 建议: 把 §2 的 `s0_l` 改写为完整字段表（或明确 "cflow := Block §0 的 cflow 记录，字段清单在 §0"，并把本 block 额外携带的 identity 字段列全），`hold.frag0` 补 `{data, line_offset, byte_set}`；唯一来源 = §2。

### F-20. §1.3 声明的组合读与 §3 的实际消费者不一致：visibility 为死读、`has_stale` 所需的 LRQ entry marks 读未登记
- 严重度: Major
- 类别: 7（另含 1、4）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:92 / §1.3；:88 / §1.2 `has_stale`；:148 / §3.3 #2；:164、:177 / row 6/§3.5
- 证据:
  - §1.3 把 "`visibility` VSQ-id frontier — now the RAW registration/release key only" 列为本 block 的组合读，并附 ADR §20 M1 的 `sta_done` conjunct 长段（:92）
  - §3.3 #2 仅写 "RAW `register` (**condition per RAW §3.1 #1**)"（:148）；全文无 `is_before(visibility_frontier, sq_snap)` 类谓词
  - "`has_stale` … the OR is over this block's in-flight pass marks **AND the `tid`'s LRQ entry marks**"（:88），而 §1.3 的读清单不含 LRQ entry marks
- 问题: 三件事叠在一起：(a) 若注册条件由 callee（RAW）判定，本 block 的 visibility 读就是死读；若由 caller 判定，则本文件缺失该谓词（主规范 §6.1 step 4 明确 "register iff …" 落在 s2 的 LoadUnit），属规则缺位；(b) `has_stale` 需要读子块 per-entry 位，却不在"Layer-1-legal reads only"清单里，端口与读事实两处各写一遍且不一致；(c) §1.3 大段复述 PSQ/VSQ 侧的 frontier 生成规则（属他块所有）。
- 建议: §1.3 只保留"本 block 消费哪些 frontier + 消费点小节号"；在 §3.3 #2 增补可见性注册谓词（或点名 RAW §3.1 #1 为唯一判定者并删除 §1.3 的 visibility 读）；把 LRQ entry marks 的读补进 §1.3 并与 :88 统一措辞。

### F-21. block 级与 pipeline-instance 级的划分未定（coalesce stage、`generation_alloc` 单次调用、FlowIssueRate）
- 严重度: Major
- 类别: 3（另含 8）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:34 / §1 前言；:40、:51 / §1.0 s0 与 row 3；:98 / §2；:120 / §3.1a #3；:73、:78 / §1.2
- 证据:
  - "`state_pipe[tid][inst] …`; plus the coalesce stage, keyed per uop: `state_coalesce[tid][uop_id]`"（:98，无 `inst` 维）
  - s0 仲裁把 row 3 "Vector cflow issue" 列为**本实例**的一个源（:49–:52）
  - "`generation_alloc`: **1 call/cycle** at the s0 accept / coalesce emit … This block assembles the per-cycle union (coalesce emit + scalar s0 accept)"（:73/:120）
  - "I5: ≤ 1 call per interface per cycle **per pipeline instance**"（:30）
- 问题: coalesce stage 只有 per-tid/per-uop 键、无实例维，却被列为每个实例 s0 的仲裁源；`generation_alloc` 是全 block 一次调用（返回 `[(lq_idx, lrq_idx)]` 向量）而 I5 的界是 per-instance，多实例同周期各自接受时由谁形成 union、返回的第 i 个元素如何路由回具体实例的 `s0_l` 未定；`FlowIssueRate = 1` 是"每 pipeline 1 cflow/周期"还是"每实例"亦有两读，`k ≤ MaxFlowNum` 与每周期可接受的 cflow 数因此不自洽。
- 建议: 在 §1.0 前加一段"本 block 的 per-instance / per-thread / block-级状态与调用归属表"，明确 coalesce stage 为 per-thread 单件 + 其输出到实例的分派规则（或改为 per-instance 并给出 uop 到实例的映射），并把 I5 与 `generation_alloc`/`enqueue`（:78 bound `≤ LoadPorts`）的口径统一到"per block per cycle"或"per instance per cycle"之一。

### F-22. s0 的 vector-unaligned raise 到 row 2（s1-latched fault）之间没有声明的载体
- 严重度: Major
- 类别: 5（另含 1）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:130 / §3.1 #5；:102、:103 / §2 `s0_l`/`s1_l`；:159 / §3.4 row 2；:137 / §3.2 #3
- 证据:
  - "**Vector unaligned raises** … The raise is delivered per-uop through the MergeBuffer fault channel (V16)."（:130，发生在 s0）
  - row 2 的条件是 "**latched fault (s1**; incl. the fault-OR of §3.6 and the **vector-unaligned raise**, §3.1 #5)"（:159）
  - `s1_l` 的 outcome kinds 只有 `{hit/fault/miss}` 且 `fault_info` 来自 translate（:103）
- 问题: raise 在 s0 判定（不经过 TLB），但唯一落点是 row 2 的"s1 latched fault"；§2 的 `s0_l` 无 raise/fault 字段，`s1_l` 的 fault kind 被定义为 translate 产物。实现者必须自创载体，也无法判断 raise 的 pass 是否仍发 `translate_req`/是否 skip s2。
- 建议: 在 §2 `s0_l` 增 `raise_info`（含 `fault_info` 与 raise 标志），把 row 2 条件改为 "latched fault（s1 translate fault）∨ s0 raise"，并在 §3.1 #5 声明 raise 时是否发 translate（建议不发，直接按 row 2 矢量支路 `flow_fault` + free entry）；唯一来源 = §3.1 #5 + §2。

### F-23. forward-hit 完成时 s2 已发的 PA read 仍在飞：无取消、无 drop 规则
- 严重度: Major
- 类别: 5
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:149 / §3.3 #3；:162 / row 5；:164 / row 6；:74 / §1.2 dcache 行
- 证据:
  - "PA read: `dcache_load_pa_req` **issued when the gate passes**"（:149，无条件）
  - row 5 仅在 "forward `miss`; … no resp whose `cflow_hint` matches …" 时 park（:162）
  - row 6 "**the LRQ entry frees at this final completion**"；:74 的 drop 规则只覆盖 "a **killed** pass's late D-Cache response"（:74）
- 问题: forward hit（或 cbo_zero）使 row 5 条件为假而 row 6 完成，此时 s2 发出的 D-Cache read 必然仍在飞，entry 随即 free；本文件只声明了 killed pass 的迟到响应 drop（及 §3.1 #2 的 translate 侧 G-16 hold），未声明"完成但 read 在飞"时是取消该请求、还是由 LRQ 的 free 规则扣住 slot 直到响应匹配并丢弃。
- 建议: 在 §3.4 row 6 与 §1.2 dcache 行统一补一句（例如"完成不撤销已发 read；LRQ 依 §20 G-16/G-41 扣住该 `lrq_idx` 直至响应落地并被丢弃"），或明确 `dcache_load_pa_req` 的取消语义；唯一来源 = §1.2 dcache 行 + LRQ §1.1/§3.5。

### F-24. 对主规范 §6 的 supersession 声明与父规范实际文本不符，且引用不可解析工件
- 严重度: Major
- 类别: 2（另含 4）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:17 / §0 stage-map adjudication
- 证据:
  - "This supersedes the looser "s1 … + forward query" wording of **spec-set card 9 and Block §6's scalar-load walk** (editorial alignment is a **cutover-gate item**; the behavior is as stated here)"（:17）
  - 实测主规范 :539 = "**s2**: the query bundle issues (**LoadUnit §1.0**) — PSQ `forward_query` … RAR registration … RAW registration"（Block §6.1 step 4）
- 问题: 父规范 §6.1 已是 s2，本文件仍宣称其"措辞松散、待 cutover 修正"，等于在交付文本里保留一条不存在的跨文件冲突与一个未关闭的整改项；"spec-set card 9" 也不是本规范集内可解析的对象（读者无从查证）。
- 建议: 删除该 supersession 与 cutover-gate 悬置语，改为"与 Block §6.1 step 4 一致（s2）"，并把 stage-map  adjudication 的唯一来源标为 §1.0 stage contract；"spec-set card 9"改为可解析的文件+小节号或删除。

### F-25. `dcache_load_pa_req` 的 `size` 对 vector cflow 未定义；cbo_zero 路径是否发 PA read 未写
- 严重度: Major
- 类别: 3
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:74 / §1.2 request payload；:129 / §3.1 #4；:164 / row 6 source select；:149 / §3.3 #3
- 证据:
  - "`LoadToDCacheReq(paddr, size, data, bank_map, idx, is_frag1, memory_type, cflow_hint)` … **one beat per cflow**"（:74）
  - "the pass mechanics are the ordinary §3.1–§3.5 with the cflow's byte set (**not a per-flow `size**`)"（:129）
  - row 6 源选择 "`forward hit data > cbo_zero (zeros) > D-Cache resp data`"（:164）
- 问题: 矢量 cflow 的 `size` 取值未定义（是 present-byte 数、VLENB 还是 0？D-Cache/TB  responder 需要它才能定 beat），而 :74 又声称 `bank_map` 已足以命名字节；另一方面 `cbo_zero` 命中意味着数据为零、无需读内存，但 §3.3 #3 无条件发 PA read，row 6 完成时该迟到 beat 的处理同 F-23，且矢量 cflow 是否会收到 cbo_zero（PSQ §3.3 的 `cbo_zero` 供给）与本 block 的 `bank_map` 如何协调全无说明。
- 建议: 在 §1.2 定义 `size` 的两种情形（scalar = access size；vector cflow = present-byte 数，或直接宣布 `size` 为 scalar-only 并写明矢量填 0/保留），并在 §3.3 #3 增加"cbo_zero 供给时不发/取消 PA read"或声明其后果；唯一来源 = §1.2 端口行（`size`）、§3.3 #3（发起条件）。

### F-26. load 侧 cflow 合并算法的归属在两个文件间循环指认，无唯一来源
- 严重度: Major
- 类别: 4（另含 2）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:119 / §3.1a #2；:61 / §1.1；对照 StoreUnit §3.1a（:123）、VectorLSQ §3:178
- 证据:
  - "**Coalesce by line into cflows** (StoreUnit §3.1a — **the coalescing kernel's home; cited, not restated**): this block applies that kernel with the load-specific deltas"（:119）
  - StoreUnit §3.1a 自称"**the store twin of LoadUnit §3.1a #1**"，并把 participation 的 home 指向它自己的 §3.2（"stated there, cited here"）
  - 本文件 :61 则称 "§3.1a #1 computes participation (**the formula's home**; ADR §20 G-13)"
- 问题: 同一条 participation 公式被两个文件同时宣称为唯一来源，合并 kernel 则被 load 侧整体外包给"store 侧小节"、store 侧又回指 load 侧为 twin；对只读本文件的实现者，line-membership 分组、bank-conflict 分裂（`cflows-per-(uop,line) = max bank multiplicity`）、reverse bank map 的构造规则均无规范文本，违反模板第 4 条"v2 规范必须 self-contained"。
- 建议: 把 kernel 的唯一来源定在 Block §0（cflow 概念行）或 ADR 0043 §1 的复述表，StoreUnit §3.1a 与 LoadUnit §3.1a #2 都改为"引用 + 本侧 delta"；participation 公式唯一来源 = 本文件 §3.1a #1（与 MergeBuffer §2 的 Participation 行互相引用而非各自重述），并把 StoreUnit §3.1a 的"home"字样去掉。

### F-27. §1.0 s1 的高侧抑制条件比 §3.6 #5 窄；§5 关于"高侧重入 s0"的来源描述错位
- 严重度: Minor
- 类别: 1
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:41 / §1.0 s1；:190 / §3.6 #5；:244 / §5
- 证据:
  - "high-side (frag1) injected to s0 for a misaligned head **whose s1 did not fault**"（:41）
  - "a head fault **or any s1-latched replay cause (`C_TM`)** at s1 **suppresses** the high-side injection"（:190）
  - "the s3 stage never re-enters s0 directly **except the misaligned high side**"（:244）
- 问题: :41 的条件让 `C_TM`（非 fault）情形照发高侧，与 :190 的抑制规则冲突；:244 把高侧说成"s3 重入 s0"的例外，而 :41/:187/:128 一致规定高侧自 head 的 s1 之后注入，s3 与它无关。两处都是概览行与规范行的漂移。
- 建议: :41 改为"whose s1 latched neither fault nor `C_TM`（见 §3.6 #5）"；:244 的例外 clause 删除或改为"misaligned high side 是唯一由 s1 注入 s0 的源"；唯一来源保持 §3.6 #2/#5。

### F-28. §1.1/§1.2 表中混入非"调用"行，违反 Appendix B 的 transport 分类
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:63 / §1.1 `amo_pending`；:66 / §1.1 "(redirect kill filter)"；:73 / §1.2 `generation_hold`
- 证据:
  - "`amo_pending` | Q-5′ dispatch-latched pending table (Block §3.6) | … | **combinational read**"（:63，放在 CalleeIfcCL 表内）
  - "(redirect kill filter) … **—** | **Not a call**"（:66）
  - "`generation_hold`: the `free_count` poll **(not a call)**"（:73）
- 问题: CalleeIfcCL 表被用来放本 block 的组合读与"非调用"事实，且父表头 `Caller (parent row)` 对 `amo_pending` 方向写反（读方是本 block）；§1.3 又自称"Layer-1-legal reads only"，于是同一读在两处分类不一致（Appendix B 要求 Combinational read 单列）。
- 建议: 把 `amo_pending` 与 committed redirect register 的读移到 §1.3（与 :92 的读清单合并去重），`generation_hold` 从 CallerIfcCL 表拆出为"combinational poll"小节；保留 §1.1/§1.2 只放真正的 callee/caller 边（Appendix A #3 的 "CallerIfcCL Outputs" 小节须仍在 §1 末尾，若 §1.3 继续存在则把它并入 §1.2 之后的小节序）。

### F-29. line 15 引用的 §9.2 不存在；缺 §0 概念表与 §7 参数表
- 严重度: Minor
- 类别: 8（另含 4）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:15 / §0；:201 / §3.8；对照模板 HOW-TO #4、Appendix A #2/#5、B.3
- 证据:
  - "this file's §0/§§ structure and **§9.2** follow that declaration"（:15，全文只到 §8）
  - "The L1 register depth `L1_HIT_LAT − ISS_LAT` **requires** `L1_HIT_LAT ≥ ISS_LAT`（ranges: `ISS_LAT ∈ [1, 3]`, `L1_HIT_LAT ∈ [1, 3]` …else the depth is negative）"（:201）
- 问题: 引用不存在的 §9.2（Assumed Decisions）使结构自述失真；§0 是 "Inherited Frozen Decisions"，本文件没有模板对 v2 规范必需的 §0 概念表（`cflow`/`flow`/`pass`/`fate`/`bank_map`/`reverse bank map` 均在此使用而此处未定义）；参数（`LoadPorts`/`VLoadPorts`/`MaxFlowNum`/`ISS_LAT`/`WAKE_LEAD`/`L*_HIT_LAT`）无 §7 表，且 :201 给出的默认区间允许出现负 shift 深度的合法配置，却没有声明谁在何处 assert。
- 建议: 修正 :15 的 §9.2 为实际存在的小节（或补 §9.2）；在本文件补一个 slim §7 参数/校验约束表（含 `L1_HIT_LAT ≥ ISS_LAT` 作为 config assert 的归属者）；概念术语的唯一来源保持在 Block §0，并在本文开头以一行"inherited by explicit reference"声明。

### F-30. 死字段/冗余声明：`tlb_hint_id ≡ lrq_idx`、`mark_committed` 界含 `VLoadPorts`、表格仍用已 struck 的 `early_fired`
- 严重度: Minor
- 类别: 6（另含 9）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:78 / §1.2 enqueue；:127、:138 / §3.1 #2/§3.2 #4；:79 / §1.2 `mark_committed`；:160、:162 / §3.4 row 3/row 5
- 证据:
  - "`tlb_hint_id` … **the miss arm's id source**: `tlb_hint_id := lrq_idx`"；"`cflow_hint ≡ tlb_hint`: both name the lrq_idx"（:138/:74）
  - "`mark_committed` … `(tid, marks: [(lq_idx, rob_idx)] ≤ **LoadPorts + VLoadPorts**`) … vector uops **never** mark here"（:79）
  - "`fu_nack` iff **`early_fired`**"（:160/:162）
- 问题: `enqueue` 同时带 `lrq_idx` 与 `tlb_hint_id`（同一值的两个名字，且 §0 :23 已声明该位为 load-only 语义，易被实现为两份存储）；`mark_committed` 的界把矢量端口计入却声明矢量永不 mark（诱导实现预留矢量 mark 容量）；row 3/row 5 使用 §0 :24、§2 :108 已 STRUCK 的 LRQ entry 位名 `early_fired`，读者无法判断指的是 `state_early_fired[lrq_idx]` 还是 `uop_early_fired`。
- 建议: 在 §1.2 enqueue 行标注"`tlb_hint_id` 是 `lrq_idx` 的 echo，不另存"（或直接删字段并点明由 LRQ 复用 `lrq_idx`）；`mark_committed` 界改 `≤ LoadPorts`；row 3/row 5 改写为"iff the **early-fired record for this pass**（scalar `state_early_fired[lrq_idx]` / vector `uop_early_fired`）is set"，并指向 §3.8 唯一来源。

### F-31. 同一规则在本文件重复 3–6 处，已出现措辞漂移
- 严重度: Minor
- 类别: 6（另含 7）
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:19/:126/:131/:186/:263（in-line misalign = 1 cflow）；:43/:82/:121/:164/:197/:253/:240（G-35 direct partial write）；:159/:164/:197/:203/:267/:300（LOD-3 carve-out）；:73/:135/:220（`write_resolved_addr` seam）
- 证据:
  - "in-line misaligned … **ONE cflow natively**" 五处各写一遍（:19、:126、:131、:186、:263）
  - G-35 的 "direct partial write / former scatter" 叙述七处重复，且 :82 与 :121 对 consumer 的记法不同（见 F-04）
- 问题: 重复本身即维护成本，且已开始漂移（写者、scatter vs partial write、consumer 归属），评审无法确定哪一处是权威；模板 Appendix C #11/#12 要求"conflicts resolved, not duplicated"、无 change-history 复述。
- 建议: 每类规则指定唯一 home：in-line misalign → §3.1 #6；vector 数据返回 → §1.2 端口行（并见 F-04）；LOD-3 carve-out → §3.8；`write_resolved_addr` → §1.2 行；其余四处改为"见 §x"引用；§7（:286–:310）已承担 delta 叙述，正文不应再复述裁决过程。

### F-32. 命名：`state_pipe[tid][inst]` 的 `inst` 与 instruction 撞名；一个接口两名
- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:98 / §2；:83 / §1.2 `flow_fault`；:82 行标题
- 证据:
  - "`state_pipe[tid][inst]`"（:98，此处 `inst` = pipeline instance，而全文 `instruction`/`is_amo_half`/`ic_include_squash_inst` 均用 inst 语义）
  - "*(Naming: MergeBuffer §1.1 records `flow_fault`/`flow_data` as historical spellings of these two channels — one interface, two names.)*"（:83）
- 问题: 索引名易误读为 instruction；本文件的通道标题 `vector return-beat scatter` 与 `flow_fault` 同对端命名（MB 侧已改称 "cflow return fault"/"cflow return beat"）不一致，读者需靠注释推断。
- 建议: `inst` → `pipe`/`ldu_inst_id` 并统一；两个 vector 边改用对端现名（`cflow_return_beat`、`cflow_return_fault`），保留一次性别名说明即可。另 `stale`、`state_coalesce` 建议在 §2 补键列（当前 `stale` 未标 per-pass）。

### F-33. 正文内嵌 change-history，单条现行规则需读整段历史才能取出
- 严重度: Editorial
- 类别: 8
- 位置: LSQv2_LoadUnit_SubBlock_Spec.md:9 / 头部；:23 / §0 ADR 0022；:66 / §1.1；:110 / §2；:164 / row 6；:316 / §8
- 证据:
  - :23 单行内连续 5 段删除线与"superseded/struck"叙述；:66、:110、:164 同样把已 struck 的旧规则完整留在正文
  - "the bound this spec states is now `k ≤ the generation width` … at **§1.1's `generation_hold` row**, §3.1a #3, and §3.8"（:316，实际落点是 §1.2 与 §3.1a #3；§3.8 不含该 bound）
- 问题: 模板 Appendix C #12 明确"no change-history narrative"（B.3 只允许 supersession 标记式一行），本文把裁决过程当作规范正文，掩盖了现行规则，交叉引用也因历史堆叠而失准（:316 的两处落点即为例证）。
- 建议: 现行规则留一句、历史移到 §7（该节已在承担此职责），把 :23/:66/:110/:164 的多段删除线压成 `**SUPERSEDED (ADR §20 X — was: …)**` 一行；修正 :316 的小节号。
