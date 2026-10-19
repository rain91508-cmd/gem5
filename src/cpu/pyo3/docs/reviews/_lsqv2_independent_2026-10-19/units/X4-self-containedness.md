# X4 — LSQv2 规范集自包含性（self-containedness）与引用完整性审计

日期：2026-10-19 ｜ 审计单元：X4 ｜ 对象：`docs/block_spec_cl/LSQv2_*.md` 15 份（共 2,174,620 B）
判定基准：实现者**只读这 15 份文件**（不读 ADR、不读 plan-set、不读 reviews/、不读代码）能否实现出唯一确定的设计。

## 方法与覆盖率

- **普查（全量、脚本化）**：对 15 份文件抽取全部 `§N(.M)` 引用共 **13,849 处**，逐处分类：同文件命中 6,051；带别名跨文件命中（"PSQ §3.8" 等）2,827；显式 ADR 引用可解析 2,977；XS 引用 47；模板引用 4；裸 `§N`（N>本文件最大节，实际指向 ADR 0043 简写）1,568；裸跨文件（在他文件命中）253；疑似指向 plan/response 文档 49（其中多数为英文单词 "response" 误判——核实为指向集外文档的站点共 11 处，已逐条列入总表）；疑似悬空候选 24（ADR 式）+ 47（其它）。候选经人工 triage：§302×4、§2.3×8、§9.2×13、Q-6/Q-10×12、§110×1、plan×9、v1 引用×3、行号引用×3 为真实缺陷；其余为集外可解析（★ 标注）或分类器误判。总表只列核实过的行号。
- **编号家族普查**：`I*`(20)/`C-*`(11)/`W*`(41 token)/`G-*`(60)/`V*`(16)/`BLK-*`(10)/`MC-*`(9)/`PAR-*`(19)/`Q*`(15)/`M*`(20)/`SG-*`(3)/`F-*`(40)/`B-*`(13)/`H*`(21)/`g-*`(**122 种**)逐一抽取并与 home（Block §0 / Parent §1 W 表 / ADR 0043 / plan-set）diff。g-* 家族中 ADR 0043 只登记 57 种，9 个幻影 flag id 已人工确认站点。
- **裁决史/待定标记**：按文件统计 `~~` 配对数、含 RULED/STRUCK/overturned/superseded/retired 的行数、含 TBD/OPEN/pending/deferred 的行数。
- **未覆盖项**（诚实声明）：15 份文件未通读，`§N.M #k` 条目级锚（如 "VSQ §3.2 #1b"）仅抽查 6 例（均存在）；`表 N` 无引用、`Appendix` 仅 1 处（模板内存在，可解析）；"未定义术语 Top 20" 为抽样判定（反引号符号 6,000+ 种，仅对高频且启发式无定义行的词逐一核对）；对 reviews/ 目录未读取（依纪律），凡以 reviews 文档为 target 的引用一律按"集外不可解析"判定。

## 悬空引用总表

（"是否存在"= 是否在 15 份 LSQv2 文件内存在；★=仓库内存在但在 15 份之外，实现者按题设不可读）

| 引用式 | 出处 file:line | 目标 | 是否存在 | 后果 |
|---|---|---|---|---|
| `§9.2`（"this file's §0/§§ structure and §9.2 follow that declaration"） | LQSupport:15, RAR:15, RAW:15, LRQ:20, LoadUnit:15, MB:16, PSQ:15, StoreSetCL:16, StoreUnit:15, VectorLSQ:16, VLQ:14, VSQ:15 | 各文件 §9.2 | **否**（Block:30 偏差声明 (c) 明文规定子块不设 §9.2，且全部文件确无 §9.2） | 12 份文件的 boilerplate 自相矛盾：声称本文件有 §9.2；assumed decisions 落点无处可查 |
| `Q-6 §8.1 / Q-6 §8.2`（seqnum 禁令、retire key 的出处） | Block:303, 326(×2), 327, 541, 674; Parent:169 | 未具名文档的 §8.1/§8.2（Q-6 本体在 ADR 0043，但其下无 §8.1/8.2） | 否 | 规则本体在正文有复述，但被当作 scope 权威（"set-wide"）引用的出处无法核验 |
| `Q-10 §8.4` / `response §8.4`（≤64-bit-flow 规则出处） | Block:381; MB:88, 145; TB:66; VectorLSQ:87(写 "response §8.4"), 132 | 未具名 response 文档 §8.4 | 否 | 同上；文档名缺失，集内不可解析 |
| `the response doc §3.2 adjudication` | RAW:95 | reviews 类 response 文档 §3.2 | 否 | H12 裁决依据外置（结论已复述，理由不可查） |
| `ADR §302`（within-bundle subtraction 拒绝） | Block:72, 255; Parent:125, 295 | 不存在的 ADR/节（任何 ADR 均无 §302） | 否 | 引用被剥掉的规则时给出**幻影编号**；正确写法应为 ADR 0043 §20 G-27/G-28 |
| `ADR §2.3`（ORB sizing rationale） | Block:190, 210, 219, 254, 260, 731; PSQ:103, 394 | ADR 0043 §2.3 —— **ADR 自己承认 "the ADR has no §2.3, so the former 'this section' pointer was phantom"**（ADR 0043:235） | 否 | 8 处正文继续以 phantom 编号作为 "rationale 出处"；ADR 自身文本也仍在用 |
| `RAR §… §110` | Block:626 | RAR 文件无 §110（最大 §8） | 否 | 纯笔误（或 §1.10 脱落），"Homes:" 列表失效 |
| `plan §0.2.3` | Block:109; LRQ:23, 183 | plan-set 文档（题设禁读、路径未给出） | 否 | LRQ:183 明写 "normative argument, per plan §0.2.3" —— 规范性论证出处在集外 |
| `plan-set §1 / §3.1a / §5 / §7 / §0.4 R1` | MB:7, 20; Block:86, 11, 443; TB:179 | plan-set 文档 | 否 | Block:11 甚至要求"新写 2 份 ADR per plan-set §5"——实现 gate 依赖不存在/不可读的文档 |
| `LQCoreCL_SubBlock_Spec.md §3.13`（v1 shift-register 形式的 negative 规则） | LoadUnit:201（"states the v1 form … and is NOT edited here"） | ★ v1 文件（存在，但 Block §8:694 宣布 cutover 时 **deleted**） | 集内不存在 | **自包含声明的直接反例**：正文说"该形式只存在于 v1 文件、此处不改"，而 v1 文件被宣布删除 |
| `LSQ_Block_Spec §1.7`（v1 snoop_inv 语义） | RAR:173 | ★ v1 文件（Block:693 宣布 deleted） | 集内不存在 | 同上（此处为历史叙述，危害小于 LoadUnit:201） |
| `v1 §1.5 ("no CallerIfcCL outputs")` | StoreSetCL:194 | ★ 推测为 v1 StoreSetCL §1.5（存在）；**正文未给文件名** | 不确定 | 引用 v1 却不指名文件 |
| `Commit §1.6 的 nc_head_auth 行已 struck` | Block:82, 634 | ★ Commit_Block_Spec.md §1.6（存在，行是否存在待 Commit 侧核对） | 集内不存在 | 把"别块 spec 的删除状态"当本块 gate 前提 |
| `DTLBProbeCL §0/§1.1/§1.6`（epoch、tlb_hint、is_frag1 契约） | Block:311, 611, 831; Parent:189; LoadUnit:72; StoreUnit:68; PSQ:95, 106, 125 | ★ DTLBProbeCL_SubBlock_Spec.md（存在） | 集内不存在 | E2/E3 字段级契约的最终出处在 15 份之外；正文复述多为摘要 |
| `XS spec §5.1–§5.4 / §8.3 / §7.4 / §9.1–§9.2 / §5.4 / §11.2/§11.3 / XS §4.3.1 / XS §10.2` | LoadUnit:6; LRQ:6; MB:7; StoreSetCL:173; Block:24, 500 附近 | ★ xiangshan-lsq-spec.md（章节存在） | 集内不存在 | Block:13 宣称 "a reader needs no … XiangShan source"，但 4 份文件把 XS 列为 "Behavioral reference" |
| 幻影 closed-flag id：`g-P3` RAR:21, 177；`g-P8` Parent:315；`g-P10` Block:428, 592, 797 / LRQ:171 / Parent:43, 190, 315, 316；`g-V1` VectorLSQ:10, 118, 224, 249, 253；`g-V2` VectorLSQ:254；`g-19c` StoreUnit:9, 308, 322；`g-19-carry` PSQ:407；`g-nack-gap` LoadUnit:314；`g-headgate-carrier` LRQ:279 | （左侧各行） | ADR 0043 §16/§17 flag 清单**不含**以上 id | 否 | "CLOSED by ruling" 的 flag 编号在裁决登记处不存在，closure 声明不可回验 |
| `O-6`（"the LAST-uop discriminator … (§2; O-6)"） | VectorLSQ:79, 118, 124, 195 | 集内无 O-1…O-n 登记（§8 项目未用 O- 编号） | 否 | 以未登记的 open-item 编号为规则背书 |
| `ADR 0033:367 / :311 / "the :367 form is the law"` | LoadUnit:314 | ★ ADR 0033 存在，但**行号**引用 | 脆弱 | 现行规则被锚定在另一文档的物理行号上，任何编辑即失效 |
| `pymtl3/o3-block-tests/Testbench/conftest.py:209-219`（v1 TB 四 monkey-patch 基线） | TB:179 | ★ 代码文件 | 集内不存在 | 测试台基线契约委托给代码行号（题设禁止实现者读代码） |
| `SU:132 fix` | StoreUnit:322 | 自文件行号历史引用 | 脆弱 | 行号漂移后语义不可追 |

裸 `§N`（1,568 处，如子块文件里的 `§13 R5`、`§20 G-42`、`§14 G-3`）：目标在 ADR 0043 中存在、但**编号即 ADR 节号**这一约定从未在 15 份文件内成文；另 253 处裸跨文件引用（如子块内 `§6.2 step 6` 实指 Block §6.2）不带别名。两者合成本集最大体量的"可解但欠规范"引用（Minor，量大）。

## ADR/集外外置规则清单

**类别 (a) 仅授权/背景引用（可接受）**：`per ADR` 45 处、各文件头 "ADRs carried" 行、"ADR 0018 (cbo-as-store)" 式提及、`cited, not restated` 43 处中的绝大多数（其目标实为 **LSQv2 兄弟文件**，如 Block §0 五行 "Definition: PSQ §3.8 (cited, not restated here)"——集内自包含成立）。估算 (a) ≈ 90%。

**类别 (b) 规则本体/规范依据只在 ADR 或集外（不自包含）**——站点与建议 home：

| # | 站点 | 被外置的内容 | 建议 home |
|---|---|---|---|
| b1 | Block:9 / Parent:头 / PSQ:9 / VectorLSQ:10 / MB:10（"ADR 0043 — **the authority for every** vector/cflow mechanism"） | cflow/ORB/credit 机制族的**权威条款**整体交给 ADR 0043（正文多数有复述，权威序位声明无复述） | Block §3.7 增设"机制↔ADR 节"映射表并在正文逐条复述权威句；删除 header 式总括授权 |
| b2 | Block:30 | "assumed decisions are recorded in **ADR 0043 and CONTEXT.md**" —— assumed-decisions 本体既不在 ADR 某一节也未给 CONTEXT.md 路径 | 在各文件 §5 Simplifications 增设 per-file "Assumed Decisions" 表，逐条落地 |
| b3 | Block:11 | "**New ADRs required (file at implementation, per plan-set §5)**" —— cutover/TDD ADR 尚不存在，其约束内容只见于 plan-set | 把 rebuild+hard-cutover 的验收规则写入 Block §7/§8 正文（已有雏形，需去 plan 引用） |
| b4 | Block:17 | "Authority order: **plan-set R9 > spec-set S3 > this block spec**" —— 裁决顺序依赖不可读的 plan-set | Block §3.7 authority order 改写为纯 spec-set 内部序，plan-set 只作历史注记 |
| b5 | Block:86 | "`flowNum(...)` is a STATIC function (**adversarially verified … — plan-set §3.1a**)" —— 验证结论出处集外 | §2.1 正文列出被验证的模式枚举（或至少给出可复核断言），去掉 plan-set 署名依赖 |
| b6 | Block:109; LRQ:23, 183 | NC/MMIO liveness "normative argument, **per plan §0.2.3**" | LRQ §3 把该论证正文化（现仅一句带过），Block 表格改为指向 LRQ §x |
| b7 | Block:381; MB:88, 145; TB:66; VectorLSQ:87, 132（Q-10 §8.4 / response §8.4）；Block:303, 326–327, 541, 674; Parent:169（Q-6 §8.1/§8.2） | seqnum 禁令与 whole-chunk ≤64-bit flow 规则的**出处**指向未具名 response 文档 | 两规则已在正文复述——把 "Q-6/Q-10 §8.x" 改为 "ADR 0043 §x（结论复述于本节）"格式，或收进 Block §0 frozen 表成 set-wide 条目 |
| b8 | LoadUnit:201 | 标量 shift-register 的 v1 负形 "lives in … LQCoreCL_SubBlock_Spec.md §3.13, and is NOT edited here"（该 v1 文件被 Block:694 宣布删除） | 将 v1 形式及其"不得照抄"边界直接写进 LoadUnit §2/§3.8（约 5 行即可），删除对 v1 文件的规范依赖 |
| b9 | Block:470, 740 + I8 | 15 份 `docs/block_testplan/` 文件 **DEFERRED**——目录实况为 0/15 存在（正文自述）；测试计划层不在集内 | 把 per-block test plan 的最小义务收敛到各文件 §6（现基本已如此），在 Block §7 明文"无 testplan 文件不构成 gate 缺口"或补齐文件 |
| b10 | TB:179 | v1 TB monkey-patch 基线 = conftest.py 行号 | 在 TB §7 v1 Delta 内以文字契约复述四个 monkey-patch 的输入/输出行为 |
| b11 | M7–M21 标签族（M17/M18/M20/M21，全集约 53+ 处） | ADR 0043 §20 自身声明 "M1–M6 + **18 id-less**"——M17 等编号**在 ADR 中不存在**；spec 却以 "(M18)"、"the M17 producer ruling" 作规则锚 | 为 §20 id-less bullets 在 ADR 侧补号（越界），或在 Block §0 建立 "M-别名 ↔ 正文规则" 对照表并逐处改指 |
| b12 | C-1…C-12（全集 130 处，home 仅在 ADR 0043） | "NC/MMIO atomics fault **per C-8**"、"SC verdict … **C-6**" 等以 ADR 内 Q&A 编号为出处 | 多数正文已复述结论；未复述处（如 C-8 的例外清单）在 Block §0/§5 落一条 set-wide "C 裁定摘要"表 |
| b13 | Block:72/255, Parent:125/295 `ADR §302`；Block 等 `ADR §2.3` ×8 | 被引用节不存在（phantom）——规则本身在正文有复述，出处失效 | 更正为 ADR 0043 §20 G-27/G-28 与 §17 `g-2`（ADR:235 已给出正确指向） |

## 密度统计表

| 文件 | `~~` 对数(估) | 裁决史词行 | TBD/pending 行 | 悬空/集外引用站点(本审计确认) | 读者能否判定有效文本 |
|---|---|---|---|---|---|
| LSQv2_Block_Spec.md | 55 | 142 | 75 | ~20（§302×2、§2.3×6、Q-6/Q-10×7、§110、plan×3） | 部分——§8 retirement 表可用，但 §0 表格内嵌套 struck+反 struck 极难读 |
| LSQv2_LSQParentCL | 79 | 93 | 46 | ~7（§302×2、g-P8/g-P10×4、Q-6×1） | 部分 |
| LSQv2_PhysicalStoreQueue | 61 | 71 | 39 | 3（§2.3×2、g-19-carry） | 基本能 |
| LSQv2_MergeBuffer | 52 | 80 | 33 | 4（plan×2、Q-10×2） | 基本能 |
| LSQv2_VirtualStoreQueue | 37 | 60 | 23 | 3（§9.2、phantom 历史注） | 能 |
| LSQv2_LoadUnit | 30 | 56 | 29 | 8（v1 §3.13、g-nack-gap、ADR 0033:311/367、ISS_LAT/L1_LAT 无源） | **否**（v1 依赖+行号依赖） |
| LSQv2_VectorLSQ | 24 | 50 | 32 | 11（§9.2、g-V1×5、g-V2、O-6×4、Q-10×2） | 基本能 |
| LSQv2_StoreUnit | 23 | 51 | 29 | 3（§9.2、g-19c×3、SU:132） | 能 |
| LSQv2_LoadQueueReplay | 23 | 64 | 9 | 5（plan §0.2.3×2、g-headgate-carrier、g-P10、XS 头引用） | 基本能 |
| LSQv2_VirtualLoadQueue | 29 | 33 | 18 | 2（§9.2、v1 文件名引用:197） | 能 |
| LSQv2_StoreSetCL | 2 | 42 | 24 | 3（v1 §1.5 无文件名、XS §11.x、g-9 等） | 能（裁决史最干净） |
| LSQv2_LoadQueueRAW | 5 | 25 | 23 | 2（§9.2、response doc §3.2） | 能 |
| LSQv2_LoadQueueRAR | 7 | 23 | 11 | 4（§9.2、v1 §1.7、g-P3×2） | 能 |
| LSQv2_LQSupport | 7 | 14 | 9 | 1（§9.2） | 能 |
| LSQv2_TestbenchInjection | 11 | 25 | 17 | 3（conftest 行号、plan §0.4、Q-10） | 基本能 |

（`~~` 对数 = `grep -o '~~'` 计数 /2；裁决史词行 = 含 RULED/STRUCK/struck/overturned/superseded/retired 的行数；悬空站点仅列本审计逐条核实者。）

## 逐条发现

**F-01 | Blocker | ADR外置/v1残留/自相矛盾** — LoadUnit:201（另见 RAR:173 类比）。证据：`"§3.13 states the v1 form; it lives in its own file, LQCoreCL_SubBlock_Spec.md §3.13, and is NOT edited here"`；Block:694 `"LQCoreCL_SubBlock_Spec.md | deleted — split into …"`；Block:13 `"a reader needs no v1 spec"`。问题：一条**负形规范规则**的唯一载体被声明在一份将被删除、且 15 份之外，同时顶层宣称不需要 v1。三者不能同时成立。建议：把 v1 shift-register 形式（push 沿、深度、与 §20 G-61 的差）复述进 LoadUnit §2 表 + §3.8，改写为 "v1 形如 …，v2 必须/不得 …"；"NOT edited here" 句删除。

**F-02 | Major | 悬空引用** — `ADR §302` ×4：Block:72, 255; Parent:125, 295。规则本体（单一 credit balance、禁 within-bundle subtraction）正文有复述，但出处编号在任何 ADR 中不存在。建议改为 "ADR 0043 §20 G-27/G-28"。
**F-03 | Major | 悬空引用** — `ADR §2.3` ×8：Block:190, 210, 219, 254, 260, 731; PSQ:103, 394。ADR 0043 无 §2.3，且 ADR:235 已明文承认该指针 "was phantom"；spec 却继续用它标注 "rationale"。建议统一改指 ADR §17 `g-2`（size）+ §5/§2（rationale），或把 rationale 一句直接入文。
**F-04 | Major | 悬空引用（boilerplate）** — 12 份文件 §0 的 `§9.2` 句（站点见总表）与 Block:30 偏差声明 (c) 互斥；每份文件都指向一个按设计不存在的节。建议改为 "本文件无 §9.2；assumed decisions 见 Block §0 Variant 声明 + 本文件 §5"。
**F-05 | Major | 待定当规则/可执行性** — Block:470/740：15 份 `docs/block_testplan/` 文件 "DEFERRED"，正文自认 **0/15 exist**（实测目录仅 BAC/BPredUnit/Fetch/FTQ 四份非 LSQv2 文件）；而 I8（Block:79）要求 "every sub-block spec §6 names real test files" 并把 test plan 作为 gate 一部分。建议：在 Block §7 明文"test-plan 文件不构成实现 gate；§6 per-file 义务即全部测试契约"，或补齐 15 份。
**F-06 | Major | ADR外置** — "authority for every vector/cflow mechanism"（Block:9, PSQ:9, VectorLSQ:10, MB:10, Parent 头）与 Block:17 authority-order 依赖 plan-set R9/S3：权威声明本身不在 15 份内可核验，冲突时读者无裁决程序。建议 Block §3.7 增 machinery：列出"哪些条款以 ADR 为准、哪些必须能在 set 内闭环"。
**F-07 | Major | 悬空引用** — `Q-6 §8.1/§8.2` ×6 与 `Q-10 §8.4 / response §8.4` ×6（站点见总表）：目标文档**无路径、无文件名**，且形如 "response §8.4" 的引用只有在知道是哪份 response 后才有意义（集内无解）。规则本体均已在正文复述——因此不是不可实现，但作为 "set-wide 禁令" 的 scope 权威不可回验。建议改写成 "ADR 0043 Q-6/Q-10（结论复述于 Block §3.1/§5；范围 set-wide）"。
**F-08 | Major | 悬空引用/裁决史** — 幻影 flag id：g-P3（RAR:21, 177）、g-P8（Parent:315）、g-P10（Block:428, 592, 797; LRQ:171; Parent:43, 190, 315, 316）、g-V1（VectorLSQ:10, 118, 224, 249, 253）、g-V2（VectorLSQ:254）、g-19c（StoreUnit:9, 308, 322）、g-19-carry（PSQ:407）、g-nack-gap（LoadUnit:314）、g-headgate-carrier（LRQ:279）——均不在 ADR 0043 §16/§17 的 57 个登记 flag 之列，却带 "CLOSED/RULED" 后缀。closure 无法回查。建议：在 Block §7 census 表内为每个此类 id 附一句话 ruling 摘要并标注 "id not in ADR register"，或由 ADR 补登记（越出本单元职权）。
**F-09 | Major | 编号不可解析** — M7–M21 标签族（M17、M18、M20、M21 共 53+ 处，如 Block:43 "the M18 `uop_idx` selector"、MB:22 "producer M17"、MB:107 "(M20: this section's heading previously read `flow_fault`)"）：ADR §20 明文 "M1–M6 + 18 **id-less**"——这些编号在 ADR 中不存在，正文把它当既定裁决名使用。规则内容多数 inline，尚可实现；但任何"按 M 号查 ruling"的动作不可执行。建议同 F-08：Block §0 建别名表或删除编号只留规则句。
**F-10 | Major | 外部依赖未声明源** — ISS_LAT：LoadUnit:314 以 `WAKE_LEAD = ISS_LAT = 2` 作现行法，但 ISS_LAT 在 15 份中无定义处（真实 home 是 IQ_Block_Spec / IEW——集外），且未写 "per IQ §x"。L1_LAT 同样只出现于 LoadUnit:314 一处、无定义。建议：在 Block §2 参数表加 ISS_LAT/L1_LAT 行并标注契约来源（IQ spec 节号），或复述其值与所有权。
**F-11 | Major | 可执行性** — TB:179 将 v1 测试台基线锚在 `pymtl3/.../conftest.py:209-219` 行号；题设禁止实现者读代码，则该句对实现者为零信息。建议 TB §7 用行为描述复述四个 monkey-patch（服务者、延迟、可注入点）。
**F-12 | Major | 裁决史污染（可读性）** — Block:65 `is_before` 行：同一行内先给出 sign-of-subtraction 唯一法、再给出 quadrant 句并**把 quadrant 句整体 struck 后再嵌套一层 "STRUCK (the four-review response ordered this sentence DELETED — … NOT equivalent)"**；Block:23、Parent:125/295、VSQ §3.3 同类"struck 的再 struck"。当前有效规则被埋在多层历史中，需逐句解析括号层级才能读出 law。建议：正文只留现形法，历史压入各文件 §7 strike-table（该机制已存在，未被一致使用）。
**F-13 | Minor | 悬空引用** — Block:626 `RAR … §110`：应为 §1/§1.10 之误（RAR 无 §110）。Homes 列表失效一处。
**F-14 | Minor | v1残留** — StoreSetCL:194 `v1 §1.5`：引用 v1 节但未指名文件（可由上下文猜为 v1 StoreSetCL，存在）。建议补文件名。
**F-15 | Minor | 悬空引用** — O-6 ×4（VectorLSQ:79, 118, 124, 195）：全集无 O- 编号登记（VectorLSQ §8 用 1…10 序号）。建议改 "§8 #6" 或直接删编号。
**F-16 | Minor | 引用卫生（体量最大）** — 裸 `§N`＝ADR 0043 节的简写（实测 1,568 处，如子块文件中的 `§13 R5`、`§20 G-42`、`§6a`）：该"§号>本文件上限即 ADR"的隐式约定在 15 份内无任何一处成文；新读者前期只能靠猜。建议在 Block §0 加一行编号约定（一条声明消掉 1.5k 处歧义）。
**F-17 | Minor | 引用卫生** — 裸跨文件引用 253 处（如子块内 `§6.2 step 6` 实指 Block §6.2、`§3.1a #1` 指他块）无别名。可解但增加解析成本。
**F-18 | Minor | 引用卫生** — `ADR 0033 … integrated by ADR §20`（Parent:55, 90; LoadUnit:40, 154; PSQ:27; StoreUnit:247; TB:136 等 9 处）：句中出现两个 ADR 编号、裸 `§20` 默认指 0043——歧义由读者消化。
**F-19 | Minor | 悬空引用** — LoadUnit:314 以 `ADR 0033:367/:311` 行号表达现行法（"The :367 form is the law"）；StoreUnit:322 "a tombstone from the SU:132 fix"。行号引用天然腐烂。建议改为节号+规则句。
**F-20 | 信息性 | 悬空引用（历史自述）** — StoreUnit:150 记录 "the former 'PSQ §3.1a' cite **dangled**"、VectorLSQ:258 记录 "MC-5 FIX: the earlier citation read 'Block §1.2 …'"：两处**引用本身是修复注记**，不构成活性悬空；但它们是裁决史噪声（归 F-12 类）。
**F-21 | Major | 跨块依赖（声明但集外）** — epoch/tlb_hint/is_frag1 三契约的字段级定义在 DTLBProbeCL §1.1/§1.6（11 处引用，站点见总表）。引用**给了块名+节号=契约来源已声明**，符合规范内实践，但对"只读 15 份"的实现者，DTLBProbe 侧的响应时序（如 epoch echo 组合语义）只有摘要。建议 Block §3.3/§3.4 把 translate 响应字段的**完备语义表**内联（一处），DTLBProbe 引用降为出处。
**F-22 | Minor | 跨块依赖** — VectorLSQ:79 "This is an interface the LSQ REQUIRES of the IQ — recorded as a requirement, not implemented here (the IQ is an external block)"：写法正确（显式声明），但 IQ 侧无镜像登记，需求可能悬空。建议 Block §3.7 汇总一个 "requirements on external blocks" 清单（现分散在各文件）。
**F-23 | Minor | 跨块依赖** — Block:82/634 以 "Commit §1.6 的 `nc_head_auth` 行已被 struck" 为前提（他块 spec 的删除状态做本块 gate 依据）；O3_Execution_Spec.md、`_TEMPLATE_CL_Block_Spec.md`（Block:30 "Template Appendix A item 8"，模板中存在该附录）亦为集外可解析依赖。
**F-24 | Major | 待定当规则** — LRQ:279、LoadUnit:314 两行的活性形态：以删除线包裹 `FLAGGED … NOT resolved, UNLANDED … Ruling owed.` 再接 `— RULED by ADR §20 G-61/G-62. TOMBSTONED.`。现状规则（WAKE_LEAD=ISS_LAT+1=3；whole 3-bit memory_type latched、`side_effect = bit2 ∨ bit1`）在句尾可读出，但**同一行既是"未解决"又是"已裁决"**，检索 "FLAGGED/NOT resolved" 会命中假阳性；且裁决依据节号（§20 G-61/62）确在 ADR——风险在呈现而非内容。建议：现形规则进正文主体，未决叙述整体移 §8 tombstone。
**F-25 | Minor | 未定义术语** — 抽样确认以下高频术语在 15 份内**无定义/展开**：`CAM`（RAW:34 等，13+ 处）、`SSID`（StoreSetCL 75 处，仅一次以 "Store-Set-ID" 夹带）、`SSIT`、`LFST`（Block 17 处，home 在 ADR 0035 标题）、`MGU`（MB:146）、`VMA`/`vta`（RVV CSR 名，未展开）、`VIPT`（LoadUnit 单处）、`sre_id`（8 份文件使用、0 定义——I13/ADR 0042 锚法携带的字段，正文从未说它是什么）、`D-1=B`（作为既定标签使用，含义在 ADR §8）、`P0–P3`（RAW 内有 stage 描述，算定义）、`W2/W2a` 别名在正文裸用。sre_id 是最实质的一个：它出现在 redirect payload 契约（Block I13）中，无类型、无生成者。
**F-26 | Minor | v1残留（可判定性）** — 有效文本判定路径存在且明确：Block §8:693–697 retirement 表逐文件标 "deleted"，各子块 §7 "Replaces v1 …"。但 (i) Block:18 又说 "v1 code and specs **live untouched** until cutover (Batch 8)"，读者面对磁盘上仍在的 v1 文件需要走到 Block §8 才能确认真假；(ii) v2 正文引用 v1 时（F-01/F-14/RAR:173）不带"该文件将删除"的状态注记。结论：**可判定但需跨 400KB 找表**；建议在每份 v2 文件头加一行 "Status: v2 active; v1 = <file> DELETED at cutover (Block §8)"。
**F-27 | Editorial | 裁决史密度** — Top3（`~~` 对数）：Parent 79、PSQ 61、Block 55（MB 52、VSQ 37）；裁决史词行 Top3：Block 142、Parent 93、MB 80。多数文件 §7/§8 设有 strike-register，但正文仍大量就地保留 struck 长句。整体不影响"哪条有效"的最终判定（struck 后几乎必附 STRUCK/SUPERSEDED 字样与现形法），**可读性风险大于语义风险**。
**F-28 | Minor | 编号家族 home 分布** — 已核实：I1–I20 home=Block §0（完整）；W1–W25 全行 home=Parent §1 接口表（完整，子块裸用 "W4a" 时靠上下文）；E1–E4、D-1 有正文定义；C-1…C-12、V1–V16、R1–R9、B-n、H-n、S1a、L8、PT-H22、Review-A H12 等家族 **home 在 ADR/plan-set/reviews 文档**（V/R/B/S 全族在 15 份内从未枚举）——TB §1/§2/§3 标题甚至直接以 "(V2)"、"(V11)"、"(V14)" 命名，集内无人知道 V2/V11/V14 是什么。建议：Block §0 增 "ruling-label index" 一张（标签→一句话→正文落点）。
**F-29 | Editorial | 引用卫生** — "self-contained" 声明（Block:13）与事实的偏差由 F-01/F-05/F-10/F-21 构成三处实质反例；建议把该句限定为 "no v1/XS source is needed for the functional behavior **stated in this set**"，避免全称承诺。
**F-30 | Minor | 待定当规则** — Block:30 宣布 assumed decisions 记于 ADR+CONTEXT.md（F-06/b2），同时 Block:79 I8 把 open_flag_census 工具（`tools/diag/open_flag_census.py`，仓库存在）作为 Gate-1 检查——该 gate 的可执行性依赖工具而非规范文本；文本侧 "live=0" 判据在集内未定义何为 live。建议在 §7 给 "live flag" 的成文定义。

## 结论（单元判定）

**能否仅凭这 15 份实现？** 标量主干与多数接口/参数/队列结构：**能**（正文复述充分，I/W/E 家族自闭合）。向量/cflow 机制、retire-gate、测试台基线：**大部分能实现但须反复依赖三样集外物**——(i) ADR 0043 §12–§20 的 G/M/C/Q/V 编号体系（裸 §13/§20 约定未成文 + 幻影编号 §2.3/§302/M7–21/9 个 g-flag），(ii) 未具名 plan-set / response 文档（authority order、liveness 论证、testplan 0/15），(iii) v1 spec 与代码行号（LoadUnit:201、conftest:209-219、ADR 0033:367）。外加 1 处硬 Blocker（F-01）与 1 处自相矛盾 boilerplate 族（F-04）。综合评定：**接近但未达到"self-contained"**；缺陷集中于引用卫生与出处，真正缺语义的点极少（F-01、F-05、F-10、sre_id）。
