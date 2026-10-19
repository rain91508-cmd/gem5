## 覆盖范围与总体评价

- 范围：`LSQv2_Block_Spec.md` 第 596–849 行（§7 Validation and Cutover Gate、§8 v1 Delta and Retirement、§9 CL Modeling Conventions），逐行通读；对 §7/§8 引用的 §0/§1/§2/§3/§4/§6 条目与子块规范做了点状核对（仅核存在性与编号，不判 v1 文本）。
- 总体：§7 作为"验证/切换门槛"集合，多数条目**可执行性差**——判据混入实测状态、量化门槛含糊（"near 0"/"strictly down"/±10%）、Gate 3 全篇无定义、Gate 2 的行集范围与被引父规范矛盾。§8 的 delta/退役表存在**声明退役却在别处仍被要求**（non-strict StoreSet、`fu_nack`、StoreSetCL 文件名、"v1 deleted"）与**接口处置声明与 §3.1 标题直接冲突**。§9 大面积抄写模板 Appendix B，并写下一条与 §6.6/§7 相反的 squash 粒度规则。
- 自包含性：§7/§8 的规则权威大量落在评审轮次 id（BLK/MC/F4/PT-H/C3/Q36/D-1=B）、`status.md`、`response_*.md`、以及不存在的 `CONTEXT.md` 上；模板 Variant A/B 的角色分工被本文件重排（§7=测试、§8=delta、§9=CL 约定），且无 §9.x Cross-References / Assumed Decisions / Simplifications 任何一节。
- 结论：本节目前**不可直接据以构造**；至少 4 条 Blocker 需先消解冲突来源并指定唯一规范落点。

---

### F-01. §9 squash 约定与 §6.6/§7 的 instruction-granular 裁定正面对撞
- 严重度: Blocker
- 类别: 1
- 位置: LSQv2_Block_Spec.md:845（§9 CL Modeling Conventions）/ 对照 :627、:670、:586
- 证据: `| Squash | walk-all within a structure; **squash is uop-granular** (per-uop marks — no ranges to split); `；:627 "the squash boundary is a ROB slot … cancel every entry **at/after** the boundary slot's `vsq_snap`/`lq_snap` frontier"
- 问题: §9 把 squash 粒度写成 uop 级且"无区间可拆"，而 §6.6 标题与 §20 G-38 已裁定边界是 ROB slot、instruction 级、按 frontier **区间**取消；§7:670 更明确"mid-instruction kill 不存在"。照 §9 实现即产出被否决的设计。
- 建议: 删除 §9 该行的粒度与"no ranges"断言，仅保留"walk-all within a structure + `canWB` 不被 squash（I4）"，并以 "see §6.6" 指向唯一来源；§6.6 保持为 squash 粒度的唯一规范处。

### F-02. §7 R4 义务把已被 ADR §20 G-18 否决的 generation tag 写成可接受的判定分支
- 严重度: Blocker
- 类别: 1
- 位置: LSQv2_Block_Spec.md:660（§7 Gate-2 rulings / R4）/ 对照 :90（§0 I19）、:640、:723
- 证据: :660 "compares are either unambiguous … **or the generation tag is present (the alternative form)**"；I19: "the alternative was a **generation tag** … **considered and REJECTED by ADR §20 G-18** … **no tag is carried**"
- 问题: 测试判据允许"带 tag 也可通过"，而 §0/§8 明确 tag 已被否决且不得携带；该 gate 会为一被禁止的实现打绿灯。
- 建议: 删掉 "or the generation tag is present" 分句，把 R4 的 no-alias 半段合并入 I19（唯一来源），§7 只留 `test_*` 文件名与驱动方式。

### F-03. ORB 尺寸的 tier 等式三处互斥，config-sweep gate 无法判定
- 严重度: Blocker
- 类别: 1 / 3
- 位置: LSQv2_Block_Spec.md:663（§7 Sizing equalities）/ 对照 :190（§2.2 `ORBSize` 行）、:259（§2.6）、:246（§2.4）
- 证据: :663 "`ORBSize == PSQSize/4` (16 parity) / `== PSQSize/2` (8 scaled — the §20 G-46 override)"；:259 "`ORBSize = PSQSize/4` **at the parity and scaled tiers**（`MinimalLsqV2Config` takes … `PSQSize/2` = 8 … may not be swept unqualified）"；:190 列头 "Scaled-down (§2.4)" 值为 **8** = `PSQSize/2`，同行括注却写 "minimal only; parity/scaled keep `PSQSize/4`"
- 问题: "scaled" 与 `MinimalLsqV2Config` 是否同一 tier 未定义，导致同一条 machine-checkable 等式对 §2.4 配置既是 `/4` 又是 `/2`；§7 要求的 sweep 在两种读法下结论相反。
- 建议: 唯一来源定为 §2.2 的 tier 命名表（明确 parity / scaled-down(=`MinimalLsqV2Config`) / VLEN≥256 三档各自的 `ORBSize` 公式），§2.6 与 §7 一律引用该行；删除 §2.2 行内 "parity/scaled keep `PSQSize/4`" 的括注。

### F-04. §8 "every §3.1 port maps 1:1 (unchanged signature)" 与 §3.1 标题、§7 W0/g-18 互相否定
- 严重度: Blocker
- 类别: 1 / 2
- 位置: LSQv2_Block_Spec.md:699（§8 v1 Delta / v1 interfaces 行）/ 对照 :284（§3.1 标题）、:298、:630（W0）、:667（g-18）
- 证据: :699 "every §3.1 port maps 1:1 (unchanged signature)"；:284 "§3.1 Frozen v1 ports (v1 arguments unchanged; **v2 extension fields appended** …)"；:630 "`test_w0_frozen_ports.py` asserts every Block §3.1 frozen port carries **its v1 signature (arity, argument names, types)**"；:667 g-18 "a v1-shaped `execute_store_addr` call (no `barrier` …) is accepted"
- 问题: 同一对象有三种说法：签名完全不变（§8）、v1 前缀 + 追加字段（§3.1）、以及新增实参需向后兼容（g-18）。W0 作为 cutover 判据按其字面必失败，实现者无法决定端口 arity。
- 建议: 把 :699 改写为"v1 参数列表作为**前缀**逐字保留，v2 追加字段见 §3.1 各行；arity 变更以 §3.1 为准"，并把 W0 的断言对象明确为"v1 前缀顺序/类型不变 + 追加字段清单与 §3.1 一致"。唯一来源落 §3.1。

### F-05. Gate 2 的 W 行覆盖范围与被引父规范矛盾，并引用不存在的裸 `W1`
- 严重度: Major
- 类别: 2 / 4
- 位置: LSQv2_Block_Spec.md:638（§7 Gate 2）/ 对照 :628、:623、:612
- 证据: :638 "For each of Parent §1.2b's W-rows (**W1–W21**)"；父规范 §1.2b 自述行集为 "W1a–W1g, W2–W25 … **with NO bare `W1`**"，且存在 W22–W25；:628 "the parent's **W1** carries all five fields"；:623 以 "Parent §1.2b **W25**" 为 mechanism home
- 问题: gate 只扫 W1–W21：包含不存在的裸 W1、排除 W22–W25（而 §7 自己把 W25 列为 home），因此 `mismatch=0` 可在带未检接缝的情况下达成；:628 的 W1 引用为死引用。
- 建议: 将 Gate 2 的行集改为"父规范 §1.2b 全部 38 行（W1a–W1g、W2–W25，含字母后缀）"，:628 改指实际行（W1a–W1g 中的 dispatch-echo 行），并由 `wrow_census.py` 的行清单作为唯一来源。

### F-06. Gate 2 关于 `W19b` 的"无 Block 端口行"陈述被本文件 §3.6 证伪，且搜索范围未定义
- 严重度: Major
- 类别: 1 / 3 / 5
- 位置: LSQv2_Block_Spec.md:638 / 对照 :423（§3.6）
- 证据: :638 "the only Block-named row (`W19b`) is UNRESOLVED … (no Block port row matches the method it names)"；:423 "**`set_store_delivery_done(tid, uop_id)`** — the Block §3.6 free-internal interface … fired by the parent on **W19b**"
- 问题: 该行确存在于 §3.6，gate 却记为无对应；说明"census 扫哪些小节"未定义（只扫 §1/§3.1？含 §3.6 free-internal？）。判据不可闭合，`mismatch=0` 永远达不到或永远假绿。
- 建议: 在 Gate 2 行内写明比较对象（§1.2b W 行 ↔ §3.1 端口行 **+ §3.6 free-internal 行**），并删除与 §3.6 冲突的 UNRESOLVED 陈述。

### F-07. Gate 3 被当作既成前提引用，但全节无定义、无判据；§20 G-47 自称"gate suite completes"却只补 1/2/4
- 严重度: Major
- 类别: 4 / 5
- 位置: LSQv2_Block_Spec.md:615、:639、:636（§7）
- 证据: :615 "… while **Gate 3** passed"；:639 "The three tools run with **Gates 3–4** as the pre-commit set"；:636 "**§20 G-47 / the gate suite completes — Gates 1, 2 and 4's** acceptance assertions join Gate 4's"
- 问题: Gate 3 是 pre-commit 集合成员，但本文件从未给出它的名称/工具/判据，"gate suite completes" 的完备性断言因此不成立（且 Gate 4 的接受式被抄了两遍，见 F-08）。
- 建议: 为 Gate 3 补一行与 Gate 1/2/4 同形的接受断言（工具路径 + summary line），或将 §20 G-47 标题改为"Gates 1/2/4 已补，Gate 3 待定义"并把 Gate 3 的判据指定唯一来源。

### F-08. Gate 4 接受断言在 §7 内出现两次且措辞已漂移
- 严重度: Major
- 类别: 6
- 位置: LSQv2_Block_Spec.md:615 / :639（同一 §7）
- 证据: :615 "reports **`failures=0 unparseable=0`** over every §20 ruling carrying `asserts:` (the `clean=` count grows …)"；:639 "reports `failures=0 unparseable=0` **(exit 0)** — now with §20 G-47's `A@File => B` per-home scoping grammar"
- 问题: 同一 gate 的判据一份不带 exit code 与语法扩展、一份带，二者未互相指认；改动只落一处即产生漂移。另 :615 要求"每条引入字段/payload/公式的 §20 ruling 都带 `asserts:` 子句"，而 §7 的 G-xx bullets 只有散文 "assert …" 与 `Homes:`，未说明 bullets 是否属于 census 对象。
- 建议: 保留一条（建议 §20 G-47 行内为唯一接受式），:615 改为指向它；同时明确 `asserts:` 语法的适用范围（仅 ADR §20 rulings，还是含本 §7 bullets）。

### F-09. §20 G-24 "删除 in-spec grep=0/verified 断言"的教条与 §7 (c)/(d)、§8 实测计数并存，且计数已被本文件自身证伪
- 严重度: Major
- 类别: 1 / 6
- 位置: LSQv2_Block_Spec.md:615、:678、:679、:782
- 证据: :615 "the in-spec `grep = 0 / verified` attestations are **deleted** rather than re-certified (four of seven were false)"；:679 "`Block:519` is a blank line at HEAD"（实际 :519 是 §5.3 表格行）；:782 "`LqIdxW` = 8 occurrences on 6 lines in 3 files … (Block:**159/676(×2)/772/779(×2)**)"（实际本文件 `LqIdxW` 出现在 :161/:679/:775/:782）
- 问题: 一边宣布此类断言必须删除，一边继续写入更细的行号/计数；而这些"at HEAD 实测"值在同一文件内即不成立（:782 自身就是一处 `LqIdxW`，却不在它列举的行号里）。这些内容既不可复核又与教条冲突。
- 建议: 按 §20 G-24 教条删除 :678/:679/:782 中所有计数与行号引用，只留语义化 pass condition（sweep (c)/(d) 的属性表述），把实测留给 `applied_form_census.py` 的输出。

### F-10. §7 sweep (c) 的"14 rows"与 §2 宽度表实际 18 行不符；`VSQIdW = n + 2` 在四处重复定义
- 严重度: Major
- 类别: 6 / 1
- 位置: LSQv2_Block_Spec.md:678 / 对照 :130–:147、:65、:66、:609、:783
- 证据: :678 "the table now carries **14 rows**: 10 `IdxW(...)` rows + derived `SSIDW` + 3 declaration-only"，同一 bullet 括注又把 `VSQIdW`/`TLBTxnN`/`TlbHintW`/`EpochW` 说成"counted in the table"；:678 "`VSQIdW` … declared exactly once, in §2's width table, and no `VSQIdW = ...` definition exists outside it"；:65/:66/:609/:783 均写有 "`m = VSQIdW = n + 2`"
- 问题: 总数 14 与实际 18（:130–:147）不符，且 §0 的谓词行/§7/§8 各自复制了宽度公式——sweep (c) 的字面 pass 条件在本文件内部即不成立。另 :678 引 "`§2:134`" 为 `IdxW(N) :=` 公式行，实际该公式在 :149（:134 是 `VSQIdW` 行）。
- 建议: 把 §0 谓词行改为"宽度见 §2 `VSQIdW` 行"（只引用不重述），:783/:609 同理；sweep (c) 删除行数与行号，改述为"§2 为唯一声明处，其余位置只允许 §2 的引用文本"。

### F-11. §20 G-8 "promoted(...) 不出现在任何 Block 文本"的否定断言由该断言自身（两处）证伪
- 严重度: Minor
- 类别: 1 / 6
- 位置: LSQv2_Block_Spec.md:602 / :798
- 证据: :602 "the `promoted(...)` term appears in **no Block text**"（本句即 Block 文本且含该 term）；:798 同一断言重复 "The phantom `promoted(...)` term appears in no Block text"
- 问题: 自我指涉的否定断言在任何 grep 型检查下必假；且同一条裁定在 §7（test obligation）与 §8（delta 行）两处成文，漂移风险已现（措辞不同）。
- 建议: 改写为"除本 §7/§8 的退役注记外，normative 文本不使用 `promoted(...)`；wake 条件唯一来源为 §0 I17 + §3.6 `visibility` 行"，§8 行只留指针。

### F-12. §9 的"sub-block 不得直连他块端口"与 §3.1/§7 要求的兄弟块直连 callee 相抵
- 严重度: Major
- 类别: 1 / 9
- 位置: LSQv2_Block_Spec.md:849 / 对照 :301（§3.1 `alloc_tlb_txn`）、:603、:610、:607
- 证据: :849 "No LSQ **sub-block** calls another **block**'s ports directly except through the parent"；:301 "`alloc_tlb_txn` … **Internal edge (StoreUnit → PSQ, ADR §20 G-19)**"，:610 要求该 callee 为 §20 G-19 唯一 transport
- 问题: 句中 "sub-block/block" 混用：按字面（兄弟块端口即"another block's ports"）§9 禁止 §3.1/§7 要求的 StoreUnit→PSQ 直连；按宽解则该 scope statement 无约束力。
- 建议: 明确术语（block = LSQ 之外的模块；sub-block = 本家族成员），并把允许的内部 callee 边（`alloc_tlb_txn` 等）以 §3.1 为准列出指针。

### F-13. §8 声明退役的 "non-strict StoreSet" 在 §3.6 与子块规范中仍是活跃判别类别
- 严重度: Major
- 类别: 2 / 7
- 位置: LSQv2_Block_Spec.md:700（v1 mechanisms retired）/ 对照 :432、LSQv2_LoadQueueReplay_SubBlock_Spec.md:28/:138/:225
- 证据: :700 "non-strict StoreSet (→ strict mode)"；:432 "its only consumer (the **non-strict** C_MA single-slot-vector disjunct) is superseded by the per-uop gate (Q21: **strict and non-strict both wait** on … `st_addr_ready`)"
- 问题: 若非严格模式已退役，§3.6/LRQ 的 "non-strict 条目" 即无定义对象；若仍存在，则 §8 的退役行是错的。delta 表未按作用域区分"模式"与"条目分类"。
- 建议: 将 :700 该行改为"v1 的非严格 StoreSet **分配/触发路径**由 strict 模式取代；SSIT 的 strict/non-strict 条目分类保留（见 §2.3、LRQ §3.2 `C_MA`）"，唯一来源落 StoreSet 子块。

### F-14. 被宣布删除的 v1 文件名仍作为规范出处被引用（`StoreSetCL` 与 `LSQv2_StoreSetCL` 同名歧义）
- 严重度: Major
- 类别: 4 / 9
- 位置: LSQv2_Block_Spec.md:697 / 对照 :744（"StoreSetCL §3.3/§8 owns the mechanism"）、:825/:827（"StoreSetCL §5/§3.3"）、:780/:782（"StoreSetCL:30 / :66 / :126"）、:139/:141
- 证据: :697 "`StoreSetCL_SubBlock_Spec.md` | **deleted** — replaced by `LSQv2_StoreSetCL`"，而 §7/§8/§2 多处仍写 `StoreSetCL §…` 与 `StoreSetCL:<line>`
- 问题: 同一缩写既指将被删除的 v1 文件、又指 v2 替换文件，且行号引用在 cutover 后必然全部失效；sweep (g) 只保证相对 `*.md` 链接存活，覆盖不了这类裸名/行号引用。
- 建议: 全部改为 `LSQv2_StoreSetCL_SubBlock_Spec.md §n`（或统一简称 `StoreSetCL` = v2 并在 §0 声明），删除所有 `:line` 形式引用。

### F-15. §8 退役行含无作用域项：`fu_nack` 端口在 §3.1 与 LoadUnit 仍是活跃契约面
- 严重度: Minor
- 类别: 7 / 2
- 位置: LSQv2_Block_Spec.md:700 / 对照 :315（§3.1 `fu_real_complete`/`fu_early_complete`/`fu_nack` 行）、LSQv2_LoadUnit_SubBlock_Spec.md:84
- 证据: :700 "in-entry LQ polling + `fu_nack` retry (→ LRQ)"；:315 仍列 `fu_nack` 为 CallerIfcCL 输出
- 问题: 字面读作"`fu_nack` 退役"，实际退役的是 in-entry polling/retry 机制；同一行把机制与端口混列，读者无法判定端口去留。
- 建议: 该行改写为"机制退役：in-entry LQ polling → LRQ；`fu_nack` 端口保留但不再由 polling 路径触发（见 §3.1、LoadUnit §3.8）"。

### F-16. cutover gate 与 §8 的"删除/保留"边界自相矛盾，且凭未定义的 "R5"
- 严重度: Major
- 类别: 1 / 4 / 9
- 位置: LSQv2_Block_Spec.md:684 / 对照 :698（DTLBProbeCL "kept + amended"）、:701（`store_set_cl.py` "superseded"）、:655/:721/:752–:755（其它 "R5"）
- 证据: :684 "then hard swap — **v1 deleted, no fallback (R5)**. v1 block tests retire at cutover"；:698 DTLBProbeCL "**kept + amended**"；:701 "`store_set_cl.py` superseded by `lsq_v2/store_set_cl.py`"
- 问题: "v1 全删、无回退"与"DTLBProbeCL 保留并修订"、"store_set 代码为替代而非删除"直接冲突；括注 "R5" 在本文件至少三义（ADR §13 R5 visibility hold、§15 R5 record scope、此处切换裁定），无法定位来源。
- 建议: cutover 行改为对象化清单："删除 §8 表中 disposition=deleted 的文件与 :700 表中的机制；DTLBProbeCL 与 v1 测试保留"，并把 "R5" 替换为可定位的引用（ADR/裁定日期）。

### F-17. §7 内 "R2/R4/R5" 编号复用，同 id 指不同裁定
- 严重度: Major
- 类别: 9 / 6
- 位置: LSQv2_Block_Spec.md:645 vs :657（两个 R2）；:647 vs :658 vs :660（三个 R4，其中 :647/:660 同属 "ADR §12 R4"）；:655/:721/:752/:753/:755（四个 R5）
- 证据: :647 "**R4** / VSQ retire vs free"；:660 "**R4 (ADR §12 — now the *full* obligation…)**: the R4 statement **above** is the *event* half"；:752/:753/:755 三条 R5 行内容互不相干
- 问题: 编号—内容多对多，"上述 R4"这类指代在跨 bullet 定位时不可靠；同一条 R4 被拆成两行分别成文（事件半/no-alias 半），正是漂移点（F-02 即出自后半）。
- 建议: §7 的 Gate-2 rulings 全部改用 "ADR §12 R1…R4 / §15 R1…R5 / §13 R5–R6" 全限定 id，并把 :647 与 :660 合并为一条、唯一来源落 §0 I19 + VSQ §3.3。

### F-18. §7 同一条 R2(ADR §15) 零参与 uop 规则被成文两遍，其中一份错置在 §12 表中
- 严重度: Major
- 类别: 6 / 8
- 位置: LSQv2_Block_Spec.md:709（§8 的 "ADR 0043 §12" 表内）与 :718（§8 的 §15 表内）；另 §7:657 第三份
- 证据: :703 表头 "**ADR 0043 §12 (the Gate-2 review rulings R1–R4)**"，:709 行首却写 "**R2 (ADR §15)** — a zero-participation load uop completes VACUOUSLY … **STORE HALF (ADR §20 G-12, amending this row)**"，:718 再次以 §15 行重复同一裁定（无 store 半段）
- 问题: 一份完整、一份残缺、归属表错误，加上 §7:657 的第三份，同一条规则三处成文；后续修订只需命中其一即漂移。
- 建议: §12 表内删除该行（非 §12 裁定），保留 §15 表行作为唯一 Block 侧条目并把 store 半段并入，§7:657 只留测试文件与驱动断言，指针指向 §15 行 + §0/§6.4/§6.4a。

### F-19. §8 "§20 的八条裁定"与 §7 的 §20 清单完备性均不可判定
- 严重度: Major
- 类别: 1 / 5
- 位置: LSQv2_Block_Spec.md:816 / :602–:641（§7 §20 bullets）
- 证据: :816 "**None of §20's eight rulings** re-opens a settled mechanism"（同表实含 M1–M6 + ORBSize + record split + `elem_to_cflow` = 9 行）；§7 bullets 覆盖 G-8/G-10–G-20/G-22–G-27/G-29–G-45/G-47–G-49，未见 G-1…G-7、G-9、G-21、G-28、G-30、G-46、G-50+ 的任何"无 Block 侧义务"声明
- 问题: 数量陈述与自身表格不符；§20 清单无顺序、无完备性判据（读者无法判断哪些 G-id 不需要 Block 侧义务），因此"gate suite completes"式断言不可核。
- 建议: 删除 "eight rulings" 之类的总量断言；在 §8 末补一行 "§20 无 Block 侧 text site 的 id 清单"（照 :743 的 `g-*` census 同形），并把 §7 bullets 按 id 排序以便差集核对。

### F-20. §8 §20 表内含无 Block 侧 text site 的行，违反该表自设的标题约束
- 严重度: Minor
- 类别: 7 / 8
- 位置: LSQv2_Block_Spec.md:804（表头"the rulings with a Block-side site"）/ :826、:830
- 证据: :826 "**§18 `accept_vec_uop`** … | Parent §1.2b; LoadUnit/StoreUnit §1.1"；:830 "**§20 LRQ `scheduled`** … | LRQ §1.3/§2/§3.3/§3.7 (mechanism home)"
- 问题: 两行的 "Where this spec states it" 全为外部规范，本块无 text site；按表头它们不该出现在此表，属无对象冗余条目。
- 建议: 移入 :743 式的 "census note（无 Block 侧 text site）"清单，或补出真正的 Block 侧指针（如 §2.3 `VLoadPorts` 行）。

### F-21. §7 (f) 的 gap-register 与 gate 计数依赖规范集外的 status.md
- 严重度: Major
- 类别: 4
- 位置: LSQv2_Block_Spec.md:681、:639
- 证据: :681 "every `[GAP ...]`/`[g-*]` flag … has either a tombstone … or an entry in **the consolidated register**"（未给路径）；:639 "**`status.md`'s gate-count line** — four gates, four artefacts — is that register's to update"
- 问题: 断言的对照对象（consolidated register / status.md）在本规范集之外且未命名路径，sweep (f) 的 pass 条件因此不可在本文件内复核；模板亦要求规范自包含、不含历史叙述。
- 建议: 明确 register 的物理位置并把 `[g-*]` 状态全部内联于 §0/§8（tombstone + resolver），sweep (f) 改为只对本文件与 ADR 的可枚举集合求值；删除对 status.md 行内容的规范依赖。

### F-22. §7/§8 引用评审轮次 id 与 reviews 目录文件作为规则权威，与 sweep (g) 的允许目录自相矛盾
- 严重度: Major
- 类别: 4 / 8
- 位置: LSQv2_Block_Spec.md:788、:682、:645、:674、:678、:773、:780
- 证据: :788 "the mechanism rulings of **`response_2026-10-06-lsqv2-closure-reviews.md` §5b**"；:682 sweep (g) 只要求链接解析到 "`block_spec_cl/` or `superpowers/`"；另 :678 "MC-19/BLK-03"、:645 "(C3)"、:674 "(H6/C1-8)"、:645 "(Q36 verbatim)" 等 id 无定义处
- 问题: 规范来源落在评审应答文档与未定义的轮次编号上；这些引用既不属 sweep (g) 覆盖的目录，也不能由规范集自证，属不自包含。
- 建议: 机制正文一律内联（现多数已内联），把 `response_*.md`/`BLK-*`/`MC-*`/`C3`/`Q36` 降级为脚注或删除；sweep (g) 扩为"所有外部引用（含非 .md 与行号形式）必须可解析"。

### F-23. §7 parity 与性能窗口判据不可判定且互不一致
- 严重度: Major
- 类别: 3
- 位置: LSQv2_Block_Spec.md:600、:673、:684
- 证据: :600 "**Parity suite (must not regress …)** … violations 1007/963 → **near 0**, cycles **strictly down** … (cap 60000)"；:673 "Perf window (Q-8, **report-only**): … tolerance **±10%** … over-window ⇒ open investigation ticket (**no merge block**)"；:684 cutover 只要求 "full parity suite green"
- 问题: "near 0"、"strictly down"、"must not regress" 无阈值/无运行次数/无失败后果；"green" 是否包含 cycle 判据未定；同一指标在 :600 为硬门、在 :673 为 ±10% 报告项。
- 建议: §7 顶部加一张 gate 表（判据、量化阈值、执行命令、失败后果），把 parity 的 cycle/violation 判据写成 `≤ 阈值` 形式，并明确 cutover gate 与 perf window 的相对优先级（后者不阻塞）。

### F-24. §20 G-17 依赖无值参数与"仍开放"的深度，sweep 与 drive 均不可执行
- 严重度: Major
- 类别: 3 / 4
- 位置: LSQv2_Block_Spec.md:608 / 对照 :196、:197、:654、:813
- 证据: :608 "assert … `LsInstEntries == ceil((VectorLsIqSize + NSQSize) / 2)` … `VectorLsIqSize` from the **IQ-sourced §2.2 row** … drive `ls_insts[]` to `remaining = 0`"；:196 `VectorLsIqSize` = "*IQ-configured*"（本规范无值）；:654/:813 "the **exact slot count is the open §2.2 parameterization item** / exact value left open"
- 问题: 同一参数在一处按"已定公式"接受断言、在另一处称"仍开放"；无 `VectorLsIqSize` 值时等式两侧都不可求值，drive-to-full 也无从构造。
- 建议: 在 §2.2 为 `VectorLsIqSize` 给出 parity/scaled 两档的具体值或显式的"由 config 对象读取"测试约定，并把 :654/:813 的"open"改为"由本行公式派生，无额外自由度"（或反之）；唯一来源落 §2.2。

### F-25. §7 §20 G-25 的驱动状态 `ORB 4/4` 在任何合法配置下不可达
- 严重度: Major
- 类别: 3 / 1
- 位置: LSQv2_Block_Spec.md:616 / 对照 :246、:663、:618
- 证据: :616 "with `PSQ 16/16 + **ORB 4/4** + free_credits = 0`"；:246 scaled `PSQSize=16` 且 **`ORBSize=8`**；:618 "the minimal pool (20 credits — §20 G-46's override raises … to 24)"
- 问题: `ORB 4/4` 只在 G-46 override 之前存在（16+4=20），而本节同时要求按 override 后配置验证（24 credits）；测试激励与本节自身引用的配置不一致，gate 不可执行。
- 建议: 把激励改写为当前合法配置的显式值（`PSQ 16/16 + ORB 8/8 + free_credits = 0`），或说明该用例在 override 前的历史配置上运行并注明其目的。

### F-26. §7 引用不存在的子块小节（`RAR §110`、`LRQ §3.10`）
- 严重度: Minor
- 类别: 4
- 位置: LSQv2_Block_Spec.md:626、:613
- 证据: :626 "Homes: RAR §2/§3/§3.5/§4/**§110**"（RAR 只有 §0–§8）；:613 "Homes: LRQ §3.6/**§3.10**"（LRQ §3 至 §3.9；§3.10 属 LoadUnit）
- 问题: `Homes:` 是本节 gate 的机制落点声明，死引用使 gate 无法验证；sweep (g) 只查 `.md` 链接，查不到小节号。
- 建议: `RAR §110` 删除或改为 RAR 的实际小节；`LRQ §3.10` 改为 `LRQ §3.9`/`LoadUnit §3.10`，并新增一条 sweep 检查所有 `§x.y` 引用在被引文件中存在。

### F-27. §7/§8 的 test-plan deferral 引用不存在的文件集
- 严重度: Minor
- 类别: 4
- 位置: LSQv2_Block_Spec.md:669、:740
- 证据: :669 "**`g-testplan`:** no test — the deferral is the ruling (§4's note)"；:740 "the **15 `docs/block_testplan/` files** are **DEFERRED**"
- 问题: 被 defer 的对象集合（15 个文件）实际只有 4 个文件在库；"closure 在 §7 census 可见"的断言因此不可核对。
- 建议: 改为"当前 `docs/block_testplan/` 有 N 个文件，其余 M 个随批建立"的可枚举清单，或删去具体数量。

### F-28. §9 与模板 Appendix B/B.3 逐条重复，模板要求的 §2 尾注与 §8 部分行反而缺失
- 严重度: Major
- 类别: 6 / 8
- 位置: LSQv2_Block_Spec.md:841、:842、:846、:847 / 对照 :449、模板 Appendix B.1/B.3
- 证据: :841/:842 与模板 B.1 的 Layer-1/2–4/5 允许-禁止表及 "`@update_ff` runs **before** `@update_once`" 几乎逐字相同；:846 "Widths | symbolic, referencing §2 formulas" 与模板 B.3 "formulas live in the §1 Notation block and §7 parameter table" 指向不一致；本文件 §2 末尾**无**模板要求的 state-mutation-discipline callout（该约定只出现在 §9 与 §4 注中）
- 问题: 同一约定在模板 B.1、本文件 §9（:841/:842）与 §4 的 delegation note（:449 直接内嵌复述 "`state_*` mutated only in `@update_ff`, `@update_ff` before `@update_once`"）三处成文，任一处改动即漂移；而模板要求在 §2 末尾出现的 state-mutation-discipline callout 在本文件缺席（§2 无该注）。§9 还缺模板 §8 的 routing/datapath 与 Callee-interface 行，squash 行无带宽。
- 建议: §9 只保留 LSQ v2 特有约定（I5 的 ≤1 call、F6-4 的多接口形式、`canWB` 不被 squash、测试路径/det 约定），通用五层与命名改为一句 "per `_TEMPLATE_CL_Block_Spec.md` Appendix B"；把 mutation-discipline callout 补回 §2 末。

### F-29. §9 遗漏正文实际依赖的约定；假定期记录处不存在
- 严重度: Major
- 类别: 4 / 8
- 位置: LSQv2_Block_Spec.md:843–:847、:30
- 证据: :30 "assumed decisions are recorded in **ADR 0043 and CONTEXT.md**"（工作区内无 `CONTEXT.md`）；§9 表未含 `ic_*`/`pending_*` 命名、CalleeIfcCL 同周期组合读的可见性版本、`SUPERSEDED`/`(normative; user ruling YYYY-MM-DD)` 标注约定——这些在 §0/§3/§7/§8 被大量使用
- 问题: 本文件依赖的若干约定只在模板里、且 §0/§3.1 又声明与本模板不同构（Variant B 套用于 Block），读者无处查得；假定期唯一指向的 `CONTEXT.md` 不存在。
- 建议: §9 补三行（命名、同周期可见性、supersession/ruling 标注），并删除或替换 `CONTEXT.md` 引用（改为 ADR 0043 的具体小节）。

### F-30. §7 hygiene 行无判据/工具，且与 §0 I6、§9 重复
- 严重度: Minor
- 类别: 3 / 6
- 位置: LSQv2_Block_Spec.md:685、:847 / 对照 §0 I6
- 证据: :685 "**Hygiene:** CRLF = 0 on every file; det=1 always."；:847 "Tests | … det=1, red-before-green (I8)"；I6 另给 `PYMTL3_DETERMINISTIC_SCHED=1` 与 *Check*
- 问题: 同一约束三处成文，详略不一（env 变量名只在一处）；"every file" 范围（规范文件/代码/测试）与执行工具未定，作为 gate 不可判定。
- 建议: 唯一来源定为 §0 I6，§9 只留指针；:685 若保留须给出具体 checker 与文件范围。

### F-31. §0 关于 Variant 的声明把 Block 规范归为 Variant B，且据以豁免模板章节
- 严重度: Major
- 类别: 8
- 位置: LSQv2_Block_Spec.md:30、:449
- 证据: :30 "This spec set follows `_TEMPLATE_CL_Block_Spec.md` **Variant B** … (b) Block §§1–9 do not map 1:1 onto template §0–§9"；:449 "this spec carries **no §4 Timing section** of its own, by design"
- 问题: 本文件是 full block（Variant A）角色，却按 Variant B 编号成文，导致模板 §4 Timing、§5 Data Flows、§7 Design Parameters、§9.1/§9.2/§9.3/§9.4 角色整体位移（参数入 §2、测试入 §7、delta 入 §8、CL 约定入 §9），"no §9.4 Simplifications / no Assumed decisions section" 无规范落点；同时与家族子块的 §6/§7/§8 同义号不同内容，跨文件引用极易误读（本 §7 亦自指 "§7 sweep"、又引 "sub-block spec §7"）。
- 建议: 要么恢复 Variant A 编号（CL 约定=§8、delta=§9.3、参数校验=§7.x），要么在文件头显式声明为"Block 采用 Variant B 编号"，并为缺失的 Assumed Decisions / Simplifications 各开一节；同族交叉引用统一写成 "Block §n" / "Parent §n"。

### F-32. §4 子块表编号断裂且未含 §8 保留的 DTLBProbeCL
- 严重度: Minor
- 类别: 8 / 4
- 位置: LSQv2_Block_Spec.md:451–:466（§4）、对照 :698、:611、:831
- 证据: 表 `#` 列自 3 起、至 15 后以 "2" 结尾且无 1；:698 "DTLBProbeCL_SubBlock_Spec.md **kept + amended**"，该 spec 不在 §4 表内，但 §7（G-20 homes）与 §8（§20 G-6）以 `DTLBProbeCL §1.1/§1.6` 为机制 home
- 问题: §8 的多处 "§4 row N" 依赖该编号，编号不连续/含乱序使其不可核对；家族清单遗漏一个实际被引用的 spec。
- 建议: 重排 §4 `#` 为连续有序，并把 DTLBProbeCL（v1-kept）以一行纳入或在行末注明其外属身份。

### F-33. §8 关于 §2.4 的引用与 §2.4 实际内容不匹配（"explicitly stated" 类断言）
- 严重度: Minor
- 类别: 2
- 位置: LSQv2_Block_Spec.md:731、:809 / 对照 :246
- 证据: :809 "§2.4 (the scaled config **stated explicitly** as `ORBSize = 8 < MaxFlowNum = 16`)"；:731 "§2.4 (the scaled config's `ORBSize=8` (`PSQSize/2`, §20 G-46)/`NSQSize=16` … and `VecUopEntries` struck from the list)"
- 问题: §2.4 确实写了 8/16，但以 `MinimalLsqV2Config` 之名；§8 一律称 "scaled config"，正是 F-03 中 tier 命名歧义的另一侧证据——若按 §2.6 "parity/scaled 保持 `/4`" 读，§2.4 就不是 "scaled"。
- 建议: 随 F-03 一并统一 tier 命名（`Scaled-down ≡ MinimalLsqV2Config`），§8 行改用与 §2.2 列头一致的名称。

### F-34. 编辑类：未闭合的粗体/括号导致表格行渲染破损
- 严重度: Editorial
- 类别: 8
- 位置: LSQv2_Block_Spec.md:813、:779
- 证据: :813 "… both vector rows carry `cluster_id`/`iq_local_id`, **§3.5(a**)"；:779 "… the sibling specs use `has_exception` uniformly)"
- 问题: :813 缺失右括号且粗体标记吞掉行尾，:779 多出一个右括号——delta 表内文句在此处可能不闭合。
- 建议: 补齐 `§3.5(a))` 与删除 :779 句末多余 `)`。

### F-35. 编辑类：§20 G-15 行内 strikethrough 语义与英文混排歧义
- 严重度: Editorial
- 类别: 3
- 位置: LSQv2_Block_Spec.md:606、:614、:618
- 证据: :606 "~~not the destination preservation (that is the initialization's, G-49)~~"；:614 "no writer-table head spells ~~`Written by (single writer)`~~ or ~~`Written when`~~"
- 问题: 删除线在判据句里既可读作"不得如此"也可读作"已废的旧文本"，实现者需猜测其在当前规范中的效力（模板 B.3 规定 supersession 用 `**SUPERSEDED** (ADR nnnn; was: …)`）。
- 建议: 把三处删除线统一改为 `**SUPERSEDED** (§20 G-xx; was: …)` 形式，或直接把旧文本删净。
