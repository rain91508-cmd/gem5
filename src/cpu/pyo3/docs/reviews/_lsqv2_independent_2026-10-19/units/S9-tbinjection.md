# S9 — LSQv2_TestbenchInjection_Spec.md 独立评审（unit reviewer）

## 覆盖范围与总体评价

- 逐行通读 `LSQv2_TestbenchInjection_Spec.md` 全文 189 行（§0 frozen decisions、§1 RAR release injector、§2 PMA injection、§3 Vector Uop Stub + Scalar stub + Placeholder/barrier/CBO + Redirect/squash + Capacity/watermark + NC-head、§4 Responder obligations #1–#10、§5 determinism、§6 test obligations 16 行、§7 v1 delta、§8 open items）。
- 点状核对（仅 grep，未通读 peer）：`LSQv2_Block_Spec.md` §0/§2.5/§2.6/§3.1/§3.2/§3.3/§3.6/§5.2/§6.6/§7/§8、`LSQv2_VectorLSQ` §0/§2、`LSQv2_LoadQueueRAR` §6/§140/§152、`LSQv2_MergeBuffer` §103/§155、`LSQv2_StoreUnit` §1.1、`LSQv2_LSQParentCL` §0/§6；ADR 0043 §1/§8/§12/§15/§16/§17/§20（G-20/G-30/G-38/G-40/G-41/G-42/G-49/M4/M5/M6）。
- 本文件所引 peer 测试文件名（`test_orb.py`/`test_credit_owner.py`/`test_redirect_clean.py`/`test_nc_head_only` 等）经核对全部真实存在；`cflow_hint`/`snoop_resp`/`uop_id`/`sre_id`/`MaxFlowNum` 等术语均有 DUT 侧定义源，术语层不自立门户。
- 总体：TB 侧 **API/knob/counter 集合是完备的**（多数 §6 场景确有 constructor），但文本作为规范是失败的：同一规则在 preamble/§0/§3/§4/§6/§7/§8 最多写 7 遍并已漂移（epoch、frontier 数、`vstart_resume`、`(idx,is_frag1)`），并存在 2 处**直接规则冲突**（`vstart > vl` 合法性、`vstart_resume` 是否写目的寄存器）与 2 处不可实现的 API（`pbmt_map` 匹配键、`release` 对齐责任）。§7/§8 已成 review changelog，违反模板"no change-history narrative"。结论：不通过，需按唯一来源原则重写。

## 结构判断：TB 注入规范该不该属于块规范集

**结论：可以留在 `block_spec_cl/`，但必须降级为"verification-side spec"并做三项硬性约束；本文件目前的写法不能算合规。**

1. 保留的理由是可验证的，不是偏好：`LSQv2_Block_Spec.md:634` 与 `:633` 直接把 "TB §3 (mechanism)"、"TB §6" 写进 §7 的 homes 列，`LSQv2_LoadQueueRAR:152` 更写明"没有 TestbenchInjection §1 的 release injector，这些测试无效"。删掉该文件会在 Block §7 的 producer/consumer census（`open_flag_census.py` / `applied_form_census.py`）上留下 producer 空洞。
2. 但它不是 Variant A 也不是 Variant B：`_TEMPLATE` Appendix A #2/#5/#8 规定 §1 Interfaces / §2 Internal State / §3 Functionalities / §4 Timing / §5 Simplifications / §6 Test Obligations / §7 v1 Delta / §8 Open Items。本文件把 §1–§4 复用为四个注入面、§5 复用为 determinism，编号语义与模板完全脱钩，却**没有像 `LSQv2_Block_Spec.md:30` 那样声明 declared deviations**（见 F-08）。
3. 唯一来源必须切割清楚：**机制（DUT 行为、端口 payload、公式）唯一来源 = Block/sub-block；本文件只允许写 knob 名 + 端口 + determinism + red test**。当前 §0/§7/§8 把 ADR 裁决原文复述 3 遍，等于给同一规则增加三个可能漂移的副本（F-06/F-07）。
4. 本文件确实出现"TB 是功能规则唯一来源"的实例（F-10 PBMT 注入匹配规则、F-09 PMA 注入面与 Block §2.5 双写），这属于职责越界；反向的 TB 义务则多数可判定（§4 #1–#10 每项都有 counter/sampler 与 §6 测试对应），不是单纯复述。
5. 建议处理方式：文件保留、改名不强制；(a) 加 Variant 声明 callout；(b) §3 的 6 个未编号子面拆为 §3.1–§3.6，所有 "§3's redirect row / §3's CBO API / §3's capacity table below" 改成显式编号；(c) §7 重写为 v1 TB surface → v2 disposition 二列表（对齐 Block §8 的形式），§8 只留真正未闭合项；(d) §0 每条 frozen decision 压缩为"ID + 一句 harness 义务 + homes"，删除裁决正文。

---

### F-01. `vstart > vl` 同时被规定为合法与必须 hard-raise

- 严重度: Blocker
- 类别: 1
- 位置: LSQv2_TestbenchInjection_Spec.md:18 / §0 Inherited Frozen Decisions；同 §3:72 Negative cases；§6:166 `test_empty_participation_uop.py`
- 证据:
  - L18: "a uop whose participating set is empty (`vstart ≥ vl`, `vl = 0`, or every element masked)"
  - L166: "a **zero-participation load uop** (`vstart ≥ vl`, `vl = 0`, or every element masked — all legal RVV)"
  - L72: "Negative cases | inconsistent `nsLsElem` vs derivation; `vstart > vl`; … each must trip the corresponding Block §3.5(a) assertion (hard raise)"
- 问题: 三条文本对同一输入 `vstart > vl` 给出互斥裁决：§6 说"all legal RVV"并要求 stub 能发出它，§3 要求它触发 hard raise。`LSQv2_Block_Spec.md` §3.5(a) 的约束是 `vstart ≤ vl`，即 `= vl` 合法、`> vl` 非法，本文件把 ADR §15 R2 的 "≥" 原样抄成合法性判据，未收敛到 `=`。
- 建议: 全文统一为"零参与 = `vstart == vl` 或 `vl == 0` 或全掩码（合法）；`vstart > vl` = §3.5(a) 断言 hard raise（非法）"。L18/L166 的 `vstart ≥ vl` 改写为 `vstart == vl`；L72 保持不变。唯一来源落在 Block §3.5(a) 的约束列表，本文件只引用不复述。

### F-02. `vstart_resume` 的目的地写规则：§3 仍写被 ADR §20 G-49 作废的旧半句，且与 §6 相互否定

- 严重度: Blocker
- 类别: 1
- 位置: LSQv2_TestbenchInjection_Spec.md:71 / §3 Vector Uop Stub（Coverage knobs）；对照 §6:162 `test_vec_uop_stub.py`
- 证据:
  - L71: "**`vstart_resume`** marks the emit as a **below-`vstart` re-issue** — the uop fires its completion/scoreboard edges and **writes no destination value**, forms **zero cflows**, and is distinguished explicitly from the zero-participation vacuous completion"
  - L162: "a `vstart_resume` re-issue fires the completion/scoreboard edges and forms ZERO cflows … **ADR §20 G-49: the preserved value is carried by the `old_vd` initialisation** … on an all-below resume this is the zero-participation vacuous completion, §20 G-49: **no third behaviour**"
- 问题: ADR 0043 第 192 行明确 "STRUCK IN PART by §20 G-49 — the no-value-write half is struck"；L71 仍把 "writes no destination value" 当规则，并同时断言"与 vacuous completion 明确区分"，而 L162 断言"all-below resume 就是 vacuous completion，不存在第三种行为"。按 L71 实现 stub/断言会与 MergeBuffer 的 `old_vd` 初始化路径冲突。
- 建议: 删除 L71 的 "writes no destination value" 与 "distinguished explicitly from …"，改为一句引用："resume 语义 = ADR §20 G-49（值由 `old_vd` 初始化承载；all-below 即 §0 R2 的 vacuous completion），机制 home = MergeBuffer §3.5 / §3.2"。§6 的 L162 保留为唯一 harness 表述。

### F-03. 已作废的 `(rob_idx, uop_idx)` boundary 形式以删除线保留在正文，peer 仍据此认为它合法

- 严重度: Major
- 类别: 2
- 位置: LSQv2_TestbenchInjection_Spec.md:105 / §3 Redirect-squash（API 行）；§3:107；§6:170
- 证据:
  - L105: "`redirect(~~(boundary, rob_idx, tid=0)~~ **(boundary_rob_idx, include_inst, tid=0)**)` … ~~the `(rob_idx, uop_idx)` pair form and "uop-granular on both queues" are struck with it"
  - L170: "`redirect(~~(boundary, rob_idx)~~ **(boundary_rob_idx, include_inst)**)` … ~~`(rob_idx, uop_idx)`~~ **ROB-slot**"
  - peer `LSQv2_MergeBuffer_SubBlock_Spec.md:103`: "a redirect boundary may land **inside** an instruction (TestbenchInjection §3/§6 makes `(rob_idx, uop_idx)` a legal boundary)"
- 问题: 本文件依 ADR §20 G-38（`LSQv2_Block_Spec.md` §6.6 同调）把 boundary 收敛为 ROB slot，但用 strikethrough 保留旧形式；MergeBuffer 仍把 TB §3/§6 当作"可落在指令内部"的依据。删除线文本在同一 cell 中与新规并存，读者无法判定哪份是可实现的 API。
- 建议: 采用 `**SUPERSEDED** (ADR §20 G-38; was: (rob_idx, uop_idx) pair form)` 标记并把旧形式移出 API cell（放 §7 delta），API cell 只留 `redirect(boundary_rob_idx, include_inst, tid=0)` 与 `rob_idx ≥ boundary_rob_idx`/`>` 判定式。同时在 §3 该行加一句正向声明："此端口无法构造指令内部的 boundary；任何依赖 sibling-selective kill 的场景不可实现"，供 MergeBuffer 侧修正引用。

### F-04. frontier 数量自相矛盾：同段既说 "FIVE … 不得写成 four"，又说 "the fourth sampler / the fourth VSQ-id prefix pointer"

- 严重度: Major
- 类别: 1
- 位置: LSQv2_TestbenchInjection_Spec.md:133 / §4 #4 Counters；对照 §0:18
- 证据:
  - L133: "**`retire_ready_frontier_sample`** (**§14 G-3: the fourth VSQ-id prefix pointer**)"
  - L133: "**The frontier set is FIVE; nothing in this file may present it as four.**"
  - L18: "the TB's `drain_frontier_sample`/`visibility_frontier_sample` probes gain the **fourth** sampler (`retire_ready_frontier_sample`, §4 #4)"
- 问题: 本文件自己立了禁止规则，又在两处违反它。`LSQv2_Block_Spec.md:424` 已把 parent 发布的集合写为五个 VSQ-id frontier，"fourth" 是在 `data_ready` 加入之前的历史序号，属漂移残留。
- 建议: 全文删除序数称谓，统一写 "`retire_ready_frontier_sample`（§14 G-3 + F1-A amendment 引入）"；集合表述固定为"parent 发布五个 frontier：`st_addr_ready`/`drain`/`visibility`/`retire_ready`/`data_ready`（home: Block §3.6）"。L18 的 "gain the fourth sampler" 改为 "gain the `retire_ready` sampler"。

### F-05. §4 #4 与 §4 #10 重复列举同一 sampler 集，且是 four/five 混淆的载体

- 严重度: Major
- 类别: 6
- 位置: LSQv2_TestbenchInjection_Spec.md:133 / §4 #4；对照 §4:145
- 证据:
  - L133: "`drain_frontier_sample` … `visibility_frontier_sample` … `data_ready_frontier_sample` … **Companion sampler — `sq_empty_sample`** … `retire_ready_frontier_sample` … `stale_epoch_sample`"
  - L145: "§4 #4 now carries the **five** frontier samplers … `drain`, `visibility`, `retire_ready`, **`data_ready`** and **`st_addr_ready`** … plus the `stale_epoch_sample` **level** … also exposes **`sq_empty_sample`** … and **`bc_free_sq_sample`**"
- 问题: 同一批 observable 在 #4（约 3000 词的单条 bullet）与 #10 各写一遍，`sq_empty_sample`/#4 与 #10 两处定义，`stale_epoch_sample` 一处称 counter 一处称 level。§6:163 又第三次列举。副本已出现序数漂移（见 F-04）。
- 建议: 合并为一张 observable 表（名称 / 采样对象 / home §/ 对应 §6 测试），置于 §4 新增小节；#4 只留 counters（`req_*`、`cflow_beat_count`、`epoch_stale_drop_count`、`cbo_action_count`、`per_uop_entry_count`、`credit_conservation_counter`、`lifetime_beat_count`），删除 #10 的复述。

### F-06. 同一规则在 preamble/§0/§3/§4/§6/§7/§8 写至 7 遍（epoch echo、cross-line pair、g-5/g-6 墓碑）

- 严重度: Major
- 类别: 7
- 位置: LSQv2_TestbenchInjection_Spec.md:7 / preamble ADRs-carried bullet；§0:18/21/22–25；§4:132/136/144；§6:163；§7:179；§8:183/184
- 证据:
  - epoch intake-and-echo 规则出现于 L7、L18、L132（同段内 3 次）、L144、L163、L179、L186；
  - cross-line scalar store "two ordinary cflows under one VSQ entry + `(idx, is_frag1)`" 出现于 L21、L84、L136、L163、L179、L184；
  - `[g-5]`/`[g-6]` 墓碑出现于 L7、L23、L24、L135、L179、L183、L184。
- 问题: 已发生的漂移即此冗余的后果（F-01/F-02/F-04/F-03）。这些内容按模板均属"change-history narrative / 复述 ADR 正文"，Appendix C #12 明确禁止。
- 建议: 每条规则确立唯一来源：DUT 语义 → 对应 sub-block/Block §；harness 义务 → §3/§4 的一处；红测 → §6 一处。preamble 的 ADRs-carried bullet 压缩为纯链接列表（不含规范句），§0 每条压成 "ID — 一句 harness 义务 — homes: …"，§8 只保留真正未闭合项（当前应只剩 F-16 两项 + g-P4 命名债）。

### F-07. §7 "v1 Delta" 不是接口 disposition 表，而是 4000+ 词的 review changelog，且与主规范 §8 双写

- 严重度: Major
- 类别: 8
- 位置: LSQv2_TestbenchInjection_Spec.md:177-179 / §7 v1 Delta
- 证据: L179 一段内并列 "Gate 2 (ADR 0043)"、"Gate-A/B/C (M18/L3/B-15/H5/M17 …)"、"Wave-2 (ADR §15 + §14's five AMENDMENTS + the P-family review)"、"Grill (ADR §16/§17)"、"Harness-completion pass (the 2026-10-07 A8 supportability review …)"、"§20 (the 2026-10-07 six-review grill)"，全部为过程叙述。
- 问题: `_TEMPLATE` Appendix A #8 + §9.3 要求 §7 是 "a table of every v1 interface → v2 disposition (unchanged / renamed / split / deleted)"；本文件只有第一句触及该要求（`conftest.py:209-219` 四个 monkey-patched caller → responders/snoop/vector stub），其余全是 ADR 复述，与 Block §8 的 delta register 双写。
- 建议: 重写为三列表：v1 TB artifact（`conftest.py` 的 monkey-patch 项、v1 snoop driver）/ v2 disposition（extended / re-purposed / new）/ 本节落点（§1/§2/§3/§4 行号）。把 ADR 轮次叙述移出规范集（ADR 0043 §20 自身已记录，Block §8 不需再一份）。

### F-08. 未声明 template variant 及 deviation；§3 内 6 个注入子面无编号，引用只能靠散文

- 严重度: Major
- 类别: 8
- 位置: LSQv2_TestbenchInjection_Spec.md:1-9 / 头部；§3:69、74、88、99、110、119（子面标题与散文引用）
- 证据:
  - L74 "**Scalar stub — the scalar injection surface (F-26; …)**"、L88 "**Placeholder, barrier and CBO injection (F-27; …)**"、L99 "**Redirect / squash injection (F-22 …)**"、L110 "**Capacity / watermark injection (F-M9; …)**"、L119 "**NC-head injection (ADR §20 G-44 …)**" 全为无编号粗体段；
  - L69 引用 "§3's capacity/watermark table **below**"，L110 引用 "§3's 'Credit/admission observability' row"，L95 引用 "§4 #8 is the responder half"，L68 引用 "§3's `(VLEN, EEW, vecMode, nf)` row" — 引用全部退化为散文定位。
- 问题: 对照 `LSQv2_Block_Spec.md:30` 的 "Template Variant B — declared deviations" callout，本文件 §1–§5 的标题语义全部与模板脱钩却无任何声明；§3 承载 6 个互不相干的注入面，所有交叉引用退化为"上面/下面的表"，顺序一变即失真。Block §7 用 "TB §3 (mechanism)" 指 NC-head（实为 §3 的第 6 子面）即已含歧义。
- 建议: 文件顶部加 deviation callout（说明本文按 Variant B 的 §6/§7/§8 编号，§1–§5 重定义为 injection surfaces）；将 §3 拆为 §3.1 Vector stub / §3.2 Scalar stub / §3.3 Placeholder-barrier-CBO / §3.4 Redirect-squash / §3.5 Capacity-watermark / §3.6 NC-head，并把全文 "§3's … row/table" 全部替换为显式 §3.x；Block §7 的 "TB §3 (mechanism)" 同步改为 "TB §3.6"。

### F-09. PMA 注入面与 Block §2.5 双写，并把语义校验错指到 Block §2.6

- 严重度: Major
- 类别: 6
- 位置: LSQv2_TestbenchInjection_Spec.md:47-57 / §2 PMA Injection
- 证据:
  - L53: "`pma_regions(list_of_{base, size, is_device_region, cacheable})` — replaces the default all-cacheable table … (construction-time, not runtime-mutable)"
  - L55: "Default | No injection ⇒ one region covering all of physical memory as `{is_device_region=False, cacheable=True}`"
  - L57: "Regions may overlap — last match wins (Block §2.5); the injector does not merge or validate semantics beyond the **Block §2.6** constraints"
- 问题: `LSQv2_Block_Spec.md:248` 的 §2.5 标题即 "PMA injection surface (V11)"，已完整给出 `PMA_REGIONS` 的字段、last-match-wins 与 default；本文件 §2 是同一内容的第二份（第三份是 §5.2 的 `classify()`）。且 Block §2.6 是 credit-metered sizing 的 machine-checkable 约束，不含任何 PMA/region 规则，引用指错。
- 建议: §2 只保留 TB 侧不可下沉的内容：API 名 `pma_regions()` 与注入时机（construction-time）、`pbmt_map()`（见 F-10）、"classification semantics: Block §5.2, surface: Block §2.5"；删除 default 表与 last-match-wins 复述；把 L57 的 "Block §2.6" 改为 "Block §2.5"。参数名与 API 名统一（`PMA_REGIONS` ↔ `pma_regions`，见 F-21）。

### F-10. `pbmt_map` 的匹配键未定义，而 PBMT 注入机制的唯一来源就是本节

- 严重度: Major
- 类别: 3
- 位置: LSQv2_TestbenchInjection_Spec.md:54 / §2 PMA Injection（PBMT override 行）
- 证据: L54: "`pbmt_map(list_of_{vaddr_or_pte_tag, pbmt})` — the TB MMU walker returns the given PBMT value in `translate_result` for **matching** translations"
- 问题: `vaddr_or_pte_tag` 是一个未定义的析取键：按完整 vaddr、按页号、还是按 ADR 0022 tag 匹配，均未说明；"matching translations" 未给出匹配式。Block §5.2 只说 PBMT "from the PTE (Svpbmt)"，不提供注入机制，因此本行是 PBMT 用例（"PBMT ≠ 0 overrides PMA" truth table，L54/§6:161）的唯一规范来源，却不可实现。
- 建议: 二选一并写明：(a) `pbmt_map({page_addr, pbmt})`，匹配 `translate_result` 响应的 `paddr[?:12]`；或 (b) `pbmt_map({tag, pbmt})`，由 TB walker 在建 `translate_req` 时按 tag 查表。补一条 §6 断言（同一 vaddr 命中/不命中时的 `memory_type` 差异），并把该键规则作为 DUT 外部唯一来源显式标注。

### F-11. Q-9 "禁止 import 模型 classifier" 与 §4 #3 "responder 必须 import 模型 classifier" 未作区分

- 严重度: Major
- 类别: 1
- 位置: LSQv2_TestbenchInjection_Spec.md:14 / §0 V11；§4:130（#1）；§4:132（#3）
- 证据:
  - L14 / L130: "module-level truth-table tests use a **hand-written oracle** — importing the model's own classifier as the test oracle is forbidden"
  - L132: "the DTLB responder computes `memory_type = classify(paddr, pbmt)` (Block §5.2 — **the same function, imported from the model package**; the TB never re-implements classification)"
- 问题: 两处对同一符号 `classify()` 给出相反禁令，文本从未给出 "oracle ≠ stimulus generator" 的区分句；实现者要么违反 §0，要么违反 §4 #3（自造一份分类器，正是 §4 #3 禁止的 "never re-implements"）。
- 建议: 在 §4 #3 末尾加一句界定："responder 用 `classify()` 生成**激励**（`translate_result.memory_type`）；断言用的**期望值**必须来自测试内 hand-written 表（§0 V11/Q-9），二者不得共用同一来源。" 并在 §6:161 `test_pma_injection.py` 行以同样措辞锁定。

### F-12. 指向 Block spec 的行号式引用全部失效（276/279/295，实际 304/307/311）

- 严重度: Minor
- 类别: 3
- 位置: LSQv2_TestbenchInjection_Spec.md:94 / §3 Placeholder-barrier-CBO；§4:132；§4:139
- 证据: L94 "`nonSpecInstReady(rob_idx)` (Block §3.1:276, 1/cycle)"；L132 "the payload Block §3.1:295 … state identically"；L139 "drive Block §3.1:279's frozen `tlbi_inv(tid)` port"
- 问题: `LSQv2_Block_Spec.md` 中 `nonSpecInstReady` 在第 304 行、`tlbi_inv` 第 307 行、`translate_req` 第 311 行；三个行号已过期 28 行。`_TEMPLATE` Appendix B.3 / Appendix C #11 要求交叉引用用 § 号而非行号。
- 建议: 三处改为 §-级引用（"Block §3.1 frozen-ports 表的 `nonSpecInstReady` 行"），全文禁止行号锚点；同类还有 L16/L179 的 `conftest.py:209-219`，建议改为"v1 harness 的 memory-caller monkey-patch 集合（四处）"。

### F-13. 被 TB 服务的内存接口数量在 3 与 4 之间漂移

- 严重度: Minor
- 类别: 9
- 位置: LSQv2_TestbenchInjection_Spec.md:16 / §0 R4/V4；§4:128；§7:179
- 证据: L16 "the three memory interfaces stay TB-served"；L128 "The TB responders (load/store PA, VA probe)"；L179 "the v1 TB surface in … (the **four** monkey-patched memory callers)"
- 问题: 三处计数不一致且均无枚举，读者无法确定 §4 覆盖的 responder 是否完整（`translate_result` 是否算第四个）。
- 建议: 在 §4 开头给出封闭枚举：load PA / store PA / VA probe / DTLB `translate_result`（四个 responder），§0 L16 与 §7 L179 引用同一枚举。

### F-14. determinism 一节未定义同周期多注入事件的 tie-break，也未定义注入相对 CL 五层的相位

- 严重度: Major
- 类别: 10
- 位置: LSQv2_TestbenchInjection_Spec.md:147-152 / §5；对照 §1:39、§4:138
- 证据:
  - L39: "A release fires at an exact cycle (queued events consumed one per cycle)"
  - L149: "the injector's event queue is consumed deterministically (FIFO by scheduled cycle)"
  - L138: "All are scheduled and deterministic (one response per outstanding request, FIFO by scheduled cycle, det=1 — §5's discipline)"
- 问题: "FIFO by scheduled cycle" 只给了排序键，没给同一 cycle 多个 pending 事件的 tie-break（例如同一 cycle 的 `release_at(pa,N)` 与 `tlbi_inv(tid)`，或 `respond_after` 的两个 tag）；也未说明注入发生在 DUT 的哪一层相位（`@update_ff` 先于 `@update_once`，`CalleeIfcCL` 在 Layer 1 buffer，则"fires at cycle N"到底是调用周期还是 DUT 生效周期）。I5/Block §0 I6 的确定性声明因此在本文件层面不可判定。
- 建议: §5 增两条规则：(1) 注入器全序 = `(scheduled_cycle, source_priority)`，给出封闭的 source priority 列表（snoop release / redirect / tlbi_inv / dcache resp / translate resp / stub emit），并规定同 cycle 同 port 只允许一个事件（I5）；(2) 明确"injector 调用发生在 DUT `@update_once` 之前，`snoop_inv` 的 same-cycle ack（Block §3.1 `snoop_resp`）在调用同周期可见"，其余 buffer 型端口为 N+1 可见。

### F-15. §5 的 seed 纪律指向不存在的随机注入能力

- 严重度: Minor
- 类别: 5
- 位置: LSQv2_TestbenchInjection_Spec.md:152 / §5；对照 §1:37
- 证据: L152 "Seeds: any randomized injection (e.g. random release patterns) takes an explicit `seed` argument; the seed is recorded in the test log"
- 问题: §1 的 API 只有 `release`/`release_at`/`release_burst`，§3/§4 亦无任何 randomized knob；seed 规则没有作用对象，`test_injection_determinism.py`（§6:175 "same seed ⇒ identical injection trace"）因此无可测之物。
- 建议: 要么在 §1 增加 `release_random(n_pages, seed)` 并规定其取值域，要么把 L152 改为条件式："本文件当前不提供随机注入；若未来引入，必须带显式 seed"，并把 §6:175 的断言改为"同一脚本两次运行 trace 逐位相同"。

### F-16. §4 #4/#10 留下两处未登记的 "flagged" 事项，§8 却宣告 "No flag in this file is open"，并含指向不存在小节的悬空引用

- 严重度: Major
- 类别: 1
- 位置: LSQv2_TestbenchInjection_Spec.md:133 / §4 #4（PAR-19 段尾）；§4:145；§8:186；§8:189
- 证据:
  - L133: "**If a probe on it is ever added**, its shape is the per-cflow §20 M6 form"；"The alternative (adding the three to Block §3.1's Status reads) is a Block-side ruling and is **flagged, not taken** here"
  - L186: "*(The addendum itself is a separately-flagged, not-yet-authored artifact — **see the new inconsistencies below**; that is a documentation debt…)*"
  - L189: "**No flag in this file is open, and no `[g-*]` id was created by any pass.**"
- 问题: 至少三个真实未决项（`write_addr` probe 是否存在、三个 observable 是否进 Block §3.1 Status reads、`tlb_walk_done` 信号名归属尚未撰写的 DTLBProbeCL E2 addendum）均未进 §8 登记表，而 §8 的 status 行宣告零 open flag；L186 的 "see the new inconsistencies below" 指向本文不存在的小节。
- 建议: 在 §8 新增两条真实条目（"PAR-19 probe 的 Status-read 归属"、"`tlb_walk_done` 信号名待 DTLBProbeCL E2 addendum"），status 行改为"`g-*` 全部 CLOSED；两个 architect item 与一个文档债开放"；删除 L186 的悬空指引（或指向实际登记条目）。

### F-17. §14 G-12 的 harness 半边（读 parent pending table 断言 `sq_snap`）没有对应 observable 与测试

- 严重度: Major
- 类别: 5
- 位置: LSQv2_TestbenchInjection_Spec.md:18 / §0（ADR §14 G-12 段）；对照 §4:133、§4:145、§6:158-175
- 证据: L18: "the TB's **`drain_frontier_sample`/`sq_snap`-shaped assertions read the parent's table through the test-only probe** (§4 #4) since `sq_snap` is the instruction's pre-own-reserve VSQ frontier"
- 问题: §4 #4/#10 的 probe 集合（`free_credits`、五个 frontier、`stale_epoch`、`sq_empty`、`bc_free_sq`）不含任何 `sq_snap`/dispatch-pending-table 采样口，§6 也没有对应 red test。裁决要求可断言，本文件既未提供 constructor 也未提供 observable，属逻辑不闭合。
- 建议: 二选一：(a) 在 §4 #4 增列 `dispatch_marks_sample`（read-only，读 parent dispatch-latched pending table 的 `sq_snap/ss_dep/aq_class/strictly_ordered/pc`），并在 §6 增一行 red test；(b) 若该断言属 Parent §6 义务，则把 L18 的 harness 半边改写为"由 `LSQv2_LSQParentCL` §6 承担，本文件不提供"，并同步删除 "read the parent's table through the test-only probe (§4 #4)"。

### F-18. `release()` 的对齐责任在相邻两行互相推诿

- 严重度: Minor
- 类别: 3
- 位置: LSQv2_TestbenchInjection_Spec.md:37-38 / §1 RAR Release Injector
- 证据:
  - L37: "`release(pa)` — assert one line release for the **cache-block-aligned PA**"
  - L38: "Alignment | The injector passes the **raw PA**; LoadQueueRAR performs its own line matching (hash key). The injector does **NOT** pre-align — that is DUT behaviour under test."
- 问题: 同一 API 既要求调用者传 line-aligned PA，又声明 injector 传 raw PA 且对齐属 DUT 行为；`Block §3.2` 的 `snoop_inv(addr,…)` 文本称其为"the line address"，RAR §140 又说 hash 丢弃 `paddr[5:0]`。三种表述并存时，测试作者无法判断传 mid-line 地址是否等于合法用法（且掩盖了 RAR §140 自陈的 16-bit key 碰撞风险）。
- 建议: 统一为一行："`release(pa)` 接受任意 PA，injector 不做 mask；DUT 侧 line 匹配由 hash 丢弃 `paddr[5:0]` 完成（home: Block §3.2 / RAR §3 的 no-line-granularity note）；测试若需碰撞负例，必须显式构造同 hash 不同 line 的两个 PA。"

### F-19. §3 复述 `nsLsElem` 推导与 SEGMENT 规则，却未给出 stub 真正需要的 `uopNum` split 公式来源

- 严重度: Minor
- 类别: 6
- 位置: LSQv2_TestbenchInjection_Spec.md:66-67 / §3（Instruction→uops decomposition、Field derivation 两行）
- 证据:
  - L66: "The stub emits the decode-side split itself: LMUL/nf/EEW slicing into up-to-`uopNum` VLEN-sized uops"
  - L67: "the stub computes `nsLsElem` from **`(VLEN, EEW, vecMode, nf)`** per the VectorLSQ spec §2 formula — the SAME static function the DUT asserts against … the `SEGMENT` form is `VLEN/EEW` **per uop** with `field_idx` per uop"
- 问题: `nsLsElem` 推导在 Block §3.5(a) #1、VectorLSQ §0 I15/§2、Block §9 delta 行已有三份，本文是第四份（虽给了 home，但整段规则照抄）；反之 stub 必须实现的 "instruction → 多少 uop、每个 uop 覆盖哪些元素" 只写作 "LMUL/nf/EEW slicing"，未引用 `LSQv2_Block_Spec.md:171` 的 `uopNum = max(1, LMUL×EEW/SEW, LMUL) × (nf+1)` 与 power-of-two 约束，也未说明 element-range 的 home（L68 提到 "the §20 G-13 uop-range term — LoadUnit §3.1a #1, cited" 但只用于 participation）。
- 建议: L67 压成一句"derivation home = VectorLSQ §2 / Block §3.5(a) #1；stub 与该函数做一次 hand-off 等值断言（§6）"，删除公式与 SEGMENT 复述；L66 补上"`uopNum` 取自 Block §2.1 行，sibling 数 = `uopNum`，per-uop element range 取自 LoadUnit §3.1a #1"。

### F-20. 头部 preamble 以单条 4000 词嵌套句承载规范内容

- 严重度: Editorial
- 类别: 3
- 位置: LSQv2_TestbenchInjection_Spec.md:7 / 头部 ADRs-carried bullet
- 证据: L7 一条 bullet 内含 "§20 G-20 … §20 G-40 … §20's four harness-facing rulings: M4 … M5 … M2 … M6 …" 与 G-40 的完整规范句（"`ic_squash` gains **no** source field"），并与 §0/§3/§8 重复。
- 问题: 模板要求 preamble 只做链接与一段定位说明；规范句藏在括号第四层，读者极可能漏掉 G-40 的"端口不加字段"这一硬约束。
- 建议: preamble 仅列 ADR 链接（≤2 行），规范句一律落 §0/§3/§8；G-40 的裁决表述在 §3 redirect 行保留一处即可。

### F-21. `memory_type` / `memoryType`、`pma_regions` / `PMA_REGIONS` 命名混用

- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_TestbenchInjection_Spec.md:9、21、130、136 / §0、§4
- 证据: L21 "each with its **own line PA and its own `memoryType`**"；L130 "every `LoadToDCacheReq`/`StoreToDCacheReq` received by the responder records `memory_type`"；L53 `pma_regions` vs Block §2.5 参数 `PMA_REGIONS`
- 问题: `memoryType` 是 Block §5 的概念名，`memory_type` 是端口字段名；同一行内混用会让 §4 #1 的断言看起来针对两个不同对象。API 名与参数名不一致（F-09 同源）。
- 建议: 全文端口/字段处统一 `memory_type`，概念叙述处统一 `memoryType` 并首次出现时括注等价；§2 注明 "`pma_regions()` 注入的是 Block §2.5 参数 `PMA_REGIONS`"。

### F-22. 若干 ID 在本文无定义且引用对象不明（`Q-10 §8.4`、`companion (5)/(6)`、`Gate 2` vs `Gate-A/B/C`）

- 严重度: Editorial
- 类别: 3
- 位置: LSQv2_TestbenchInjection_Spec.md:66 / §3；§3:93、§3:96；§0:13-15；§4:133；§7:179
- 证据:
  - L66 末："The whole-chunk unit-stride uop decomposes as `VLENB/8` 8 B slice flows (**Q-10 §8.4**)" — 未说明 §8.4 属哪份文档（本文 §8 无子节）
  - L93："Scalar-only (RVV vector memory carries no aq/rl — **companion (5)**) … keeps a **real** PSQ entry (**companion (6)**)"
  - L179：同时使用 "Gate 2 (ADR 0043)" 与 "Gate-A/B/C"，而 Block §7 的 Gate 1/2/3/4 指 census 工具门
- 问题: 三处引用需读者跨文档猜测；"Gate 2" 一名两义（ADR §12 的 review 批次 vs Block §7 的 `wrow_census` 门），`Gate-A/B/C` 在全 spec 集仅 3 个文件出现且无定义处。
- 建议: `Q-10 §8.4` → `VectorLSQ §2 的 `UNIT_STRIDE_WHOLE` 行（home）`；`companion (5)/(6)` → `ADR 0043 §10 companion (5)/(6)`（Block §6.5 已如此引用）；review 批次统一写 `ADR §12 (Gate-2 review rulings)`，工具门统一写 `Block §7 Gate 2`，`Gate-A/B/C` 或删除或给出定义表。

### F-23. `create_vec_load` 被同时写成 stub "drives" 与 DUT "fires"

- 严重度: Minor
- 类别: 3
- 位置: LSQv2_TestbenchInjection_Spec.md:68 / §3（Execute side 行末）；对照 §3:70
- 证据: L68: "**Per-uop `create_vec_load` (Q40):** the stub **drives/observes** it per uop — the DUT fires it when uop k's bitmap fills"；L70: "the stub **asserts** uop k's `create_vec_load` fires…"
- 问题: `create_vec_load` 是 DUT 的 CallerIfcCL 输出，stub 不能 drive；"drives/observes" 的斜杠把两种相反角色并列，若按 drive 实现将违反"injector 只驱动 Block §3.1 已冻结端口"（L9）的自我约束。
- 建议: 统一为 observe-only："the stub 不发 `create_vec_load`；该边由 DUT 在 uop k bitmap 填满时发出，stub 只观察（§4 counter / §6 断言）"。

### F-24. 本文单向宣称 "sole external producer spec"，但被点名的 sub-block §6 几乎不反向引用本文件

- 严重度: Major
- 类别: 5
- 位置: LSQv2_TestbenchInjection_Spec.md:29 / §0 第二条 harness-completion bullet；对照 §3:85、97、108、117、124
- 证据: L29: "The sub-blocks' §6 files state their assertions; this file is the **sole external producer spec** for all of them, so a sub-block that finds a §6 scenario unconstructible against these surfaces has found a defect **here**"；而 §3:108 列举 "LRQ §6 `test_squash.py`、VLQ §6 `test_redirect_uop_cancel.py`、VSQ §6 `test_redirect_cancel.py`、PSQ §6 `test_redirect_clean.py`"
- 问题: grep 核对显示 `PhysicalStoreQueue` / `VirtualStoreQueue` / `VirtualLoadQueue` / `VectorLSQ` / `StoreUnit` / `LoadQueueRAW` / `LoadQueueReplay` / `LQSupport` 对 "TestbenchInjection" 或 "TB §" 的引用数为 0，只有 Block(6)/MergeBuffer(4)/RAR(3)/StoreSet(2)/Parent(1)/LoadUnit(1) 有。于是"不可构造即为本文缺陷"这条判定规则无法执行：被引用的 §6 测试不知道自己需要哪个 injector，producer/consumer census（Block §7 的 `applied_form_census`）也无法在本文件层面闭合。
- 建议: 保留本文作为唯一 producer spec，但把 L29 的声明改为可执行形式：为 §3/§4 的每个 knob 增列 "Consumers:"（精确到 sub-block §6 文件名），并要求相应 sub-block §6 行补 "Constructor: TB §3.x" 回指；未回指的条目在本文登记为待办（配合 F-16 的 §8 重写）。

### F-25. 四项 credit conservation 的裁决被同时称作 "R2" 与 "§15 R1"

- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_TestbenchInjection_Spec.md:133 / §4 #4（`credit_conservation_counter`）
- 证据: L133: "`credit_conservation_counter` (per-uop `nsLsElem` reserved − STA-released − drained − cancelled = 0 — **the R2 conservation check**; … **The FOURTH mutator (ADR §20, carrying §15 R1 — correction of the earlier three-term form, R4 C1-19):**"
- 问题: 同一句内，四 mutator 规则既挂 "R2" 又挂 "§15 R1"。ADR 0043 §15 R1 才是 "the PSQ computes `credit_return`"，R2 是 zero-participation load。§6:163 用的是正确的 "§15 R1"。
- 建议: 把 "the R2 conservation check" 改为 "the §15 R1 conservation check"；同时全文对 §14 G-12 / §20 G-12 / §15 R2 三个同名 "G-12/R2" 保持带 § 前缀的写法（L18 已如此，本文其余处需一致）。

### F-26. §2 的重叠区域规则与 §3 的 B-16 违反形状两项 negative 在 §6 无对应断言

- 严重度: Minor
- 类别: 5
- 位置: LSQv2_TestbenchInjection_Spec.md:57 / §2 Constraint；§3:72 Negative cases；对照 §6:161、162
- 证据: L57 "Regions may overlap — last match wins (Block §2.5)"；L72 "`vecMode` alignment-dependent fabrication (B-16 violation shape)"；§6:161 只断言 "per-test region table replaces default; PBMT override reaches `translate_result`; default table = all cacheable"；§6:162 只断言 "vector-unaligned fabrication raises at s0 (negative)"
- 问题: 重叠 region last-match-wins 与 "以对齐结果反推 `vecMode`" 两个 §2/§3 声明的规则，在 §6 没有任何 red test，故本文件自身的验收集合（L133 "at least one test asserts each counter"）与 §2/§3 的规则集合不一致。
- 建议: 在 §6 的 `test_pma_injection.py` 行补 "overlapping regions ⇒ last entry decides"；在 `test_vec_uop_stub.py` 行补 "以 misaligned `base_vaddr` 试图改变 `vecMode` 的 emit 必须被 §3 的 B-16 负例拒绝（与 s0 raise 区分）"。
