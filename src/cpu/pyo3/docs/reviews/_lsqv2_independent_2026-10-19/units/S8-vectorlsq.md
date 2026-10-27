## 覆盖范围与总体评价

- 全文逐行通读 `LSQv2_VectorLSQ_SubBlock_Spec.md`（262 行）；点状核对（仅 grep，未通读）：`LSQv2_Block_Spec.md` §0/§2/§2.1/§2.2/§2.3/§3.5(a)–(d)/§4 row 13/§6.4/§6.6/§8，`LSQv2_LSQParentCL_SubBlock_Spec.md` §1.2b/§2/§3.2，`LSQv2_LoadUnit` §3.1a、`LSQv2_MergeBuffer` §1.1/§2、`LSQv2_LoadQueueReplay`、`LSQv2_StoreUnit`、`LSQv2_TestbenchInjection` 的 id 术语用法；模板 Appendix A/B；ADR 0043 章节结构（§13/§14/§15/§16–§18/§20 存在性）。
- 总体：本块对 ADR §20 的 record/生命周期重构在**主线规则**（per-uop 单条 VLQ/VSQ 项 + `ls_insts[rob_idx]` per-instruction record、flowNum ≤ MaxFlowNum、free-at-last-uop、nf=0 raise、EEW=64 domain、L10 去 +1、VLENB 定义处 Block:170/173/192/235 吻合）上是自洽的；id 家族锚定与 Block §0 基本一致。但 (1) 元素单位模型（SEW vs EEW）在 widening 场景直接自相冲突且与 LoadUnit/MergeBuffer 冲突；(2) squash 粒度、whole-chunk store 处理、uopNum clamp 三处存在规则直接冲突；(3) `ls_insts[]` 十个字段在本文内**没有任何声明的读点**，record 存在的理由与其"never read"论断互相拆台；(4) store 侧 record 无 admission gate，slot 生命周期不闭合。文风上，变更史（strike/supersede 叙事）渗透 §0/§1/§2/§3/§7/§8 全部章节，重复度极高（EEW=64 义务 8 处、free-at-accept 10+ 处），并已产生实际漂移（见 F-01/F-05/F-07）。

## id 家族定义一致性核对

| 术语 | 此处定义（位置） | 各 peer 用法 | 一致? | 站位置 |
|---|---|---|---|---|
| `uop` | §0/§1 消费处；定义外包 Block §0 "Uop (vector)" | LoadUnit/MergeBuffer/StoreUnit/LRQ 均按 per-uop 用 | 一致 | Block:36; 本文件:12,18 |
| `flow` | §2 flowNum 表（本文件:82–90）；Block §0 "Flow" 行 | LoadUnit §3.1a #1/#2 enumerate；Block §3.5(a) #1 称"per the VectorLSQ §2 formula" | 一致，但 home 互指成环（F-16） | Block:34,369; LU:118 |
| `cflow` | 本块不生成（§0 line 27 外包 STA/LDU）；per-cflow identity 字段"their specs own"（:29） | Block §0 "Cflow" 行；LRQ 用 `cflow_identity`/lq_idx-keyed pass state | 一致（术语族在 Block §0 锚定，非本文件——任务假设的"本文件是权威定义处"与交付文本不符，定义处实为 Block §0） | Block:35,588; LRQ:228 |
| `uop_id` | :31/:67 `(vsq_id, uop_idx)`，引 Block §0 | Block §0:43 唯一定义 `uop_id:=(entry_id,uop_idx)`；LoadUnit `state_coalesce[tid][uop_id]`；Parent W19b 同式 | 一致 | Block:43; LU:118; Parent:84 |
| `uopIdx` vs `uop_idx` | :49 accept 用 `uopIdx`；:50/51 execute 用 `uop_idx`；:79 两者并存于 LAST 测试 | Block §0 宣布三写法同义；peers 一律 `uop_idx` | 一致（约定由 Block 宣布，本文件未给指针；见 F-21） | Block:36,43 |
| `entry_id`/`lq_idx`/`vsq_id` | :49/:58 "entry_id (the VLQ id)"；:50 execute 载 `lq_idx` | MergeBuffer:49 明说 `entry_id = lq_idx`；Block/Parent 同 | 一致，等价桥接仅存在于 peer 文本 | MB:49 |
| `mb_index` | :29 "born here"（alloc_slot echo） | MB §1.1 返回；LRQ/W2a 消费 | 一致 | 本文件:29,58; MB:49 |
| `seqnum` | :58 声明 "Functionally inert"，仍端到端携带 | Block §3.1 set-wide ban；MB create_vec_load 带 seqnum | 一致但无功能消费者（F-15） | 本文件:58; MB:21,49 |
| `uopNum` | :79 定义为 LAST-uop discriminator，公式 `min(max(1,LMUL×EEW/SEW,LMUL)×(nf+1), 8)` | Block §2.1:171 公式**无 min 钳制**且 "reject, not a clamp" | **不一致（F-05）** | 本文件:79,90; Block:171-172 |
| `sib` / `group` | `sib` 不作为 id 出现；`group` 仅三种散文义（"field group"/"operand group"/"SHAPE group"），非 id | peers 亦无 `sib`/`group` id | 一致（不构成缺陷） | 本文件:26,50,135 |
| squash 键 `(tid, boundary_rob_idx, include_inst)` | :52/:141 per-instruction range | Parent order 6/7 同式；**order 5 LRQ 用 `lq_snap` 非 rob_idx range** | 本文件:141 自身声明"each row's own key space"，一致；:199 测试语"LRQ/RAR/RAW/MergeBuffer state follows the same instruction-range membership"对 LRQ 不成立（Minor，并入 F-10 注） | Parent:141-143 |

## 发现

### F-01. §0 继承条款仍宣布 "Squash/redirect is uop-granular"，与 §1.1/§3.5/§6 的 instruction-range 规则直接冲突
- 严重度: Blocker
- 类别: 1（兼 2，继承自 Block §0 I1:72 的 stale 句）
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:18 / §0 Inherited Frozen Decisions；冲突方 :52, :141–142, :199
- 证据: (line 18) "Squash/redirect is uop-granular."；(line 142) "Squash is ~~**uop-granular**~~ **instruction-granular over the emitted range (ADR §20 G-38)**"；(line 52) squash payload 为 `(tid, boundary_rob_idx, include_inst)`
- 问题: §0 标题是 "no re-litigation" 的规范性继承清单，却在 ADR §20 G-38 之后仍冻结一条已被本文件主体全文废止的粒度规则；按 §0 实现者只会做 pair/uop 粒度取消，按 §3.5 实现者做 ROB-slot range，两者取消集合不同。
- 建议: 删除 line 18 该句或就地改写为 "Squash/redirect is instruction-granular (ADR §20 G-38; ~~uop-granular~~ struck)"，唯一规范来源落 Parent §3.2 + Block §6.6；本文件只保留一句带 §20 G-38 引注的结论。

### F-02. trap 时 vstart 重算公式用 `uop_idx·(VLEN/EEW)`，与同文件 §1.2 及 LoadUnit/MergeBuffer 的 `uop_idx·(VLEN/SEW)` 直接冲突
- 严重度: Blocker
- 类别: 1 + 2
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:143 / §3.5 #3；冲突方 :58（引 MergeBuffer §2）、:79（G-60 "vl/vstart are SEW-unit"）、LoadUnit:118、MergeBuffer:22
- 证据: (line 143) "traps ⇒ the R2 drain-then-trap / R3 post-vstart cancel mechanism (`vstart = uop_idx·(VLEN/EEW) + elem`)"；(line 58) "MergeBuffer §2's `uop_idx·(VLEN/SEW)` range"；(LoadUnit:118) "traps ⇒ the R2/R3 mechanism (`vstart = uop_idx·(VLEN/SEW) + elem`)"
- 问题: 同一 vstart 重建机制在本文件与其两个下游权威处除数不同（EEW vs SEW）。G-60（2026-10-18，最新裁决）规定元素单位是 SEW-unit，line 143 是 G-60 之前的残留；对任何 SEW≠EEW 指令两个公式给出不同 vstart，trap-resume 语义直接错误。
- 建议: line 143 改为 `vstart = uop_idx·(VLEN/SEW) + elem` 并加 "(ADR §20 G-60)" 引注；机制唯一来源落 Block §0 R1–R3/commit 侧，本文件保持 cross-ref 一行。

### F-03. SEW≠EEW（widening）时 flow 计数、参与窗口、寄存器字节偏移三者单位模型不自洽
- 严重度: Major
- 类别: 3 + 1
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:86–90（§2 表 `VLEN/EEW`）、:137（"byte offset `e × (EEW/8)` inside the destination register"）、:79（G-60 "byte stride EEW (memory) / SEW (register)"）、:58（SEW-unit 窗口）
- 证据: (line 86) "`UNIT_STRIDE` (per-element) | `VLEN / EEW`"；(line 137) "an element-mode flow `e` targets byte offset `e × (EEW/8)` inside the destination register"；(line 79) "vl/vstart are SEW-unit element indices; the LSQ's element indices are the same numbers (one-to-one); byte stride EEW (memory) / SEW (register)"
- 问题: 若 flow 元素 `e` 与 vl/vstart "same numbers (one-to-one)"（SEW 空间），则 per-uop flow 数应为窗口宽 `VLEN/SEW` 而非表中的 `VLEN/EEW`；且 SEW≠EEW 时 destination 偏移按 G-60 应为 `e×(SEW/8)`，与 :137 的 `e×(EEW/8)` 冲突（:137 还同时宣称 loads 用 destination / stores 用 source 单一 EEW 偏移）。record 同时保存 `sew` 与 `eew` 两个字段，说明文件自己承认 SEW≠EEW 可达，但没有任何一处给出两种单位并存时的枚举/映射规则。
- 建议: 在 §2 表下方加一条规范性的 "element-unit mapping (widening)" 规则：要么宣布 EEW≠SEW 的 uop 其 flow 以 memory-element（EEW）编号、给出到 SEW-unit 参与窗口的显式换算、并把 :137 的寄存器侧偏移按 G-60 改为 SEW/8；要么宣布本块只收 EEW=SEW（并在 §3.1 #1 raise）。唯一来源应落本文件 §2（Block §3.5(a) #1 与 §3.5(a) 断言均已把 flowNum home 指向这里）。

### F-04. VEC-1 论证中 "VLENB/8 = 16" 算术错误：与其同行公式 `VLENB/8 = VLEN/64`（parity=2）自相矛盾，"same flow count" 等价断言不成立
- 严重度: Major
- 类别: 1
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:87 / §2 UNIT_STRIDE_WHOLE 行；复发 :171（§4 #5）、:188（§6 test_mode_unit_stride）
- 证据: (line 87) "`vl1re8.v`-class uop … at VLEN=128 is `VLEN/EEW = 16` flows of 1 B — the same flow count as the whole-chunk form's `VLENB/8 = 16`"，同一 line 又写 "where `VLENB/8 = VLEN/64 = VLEN/EEW`"；Block:35 定义 "Banks = `VLENB` … (16/32/64 at VLEN=128/256/512)"（即 VLENB=VLEN/8 字节）
- 问题: VLEN=128、VLENB=16 B 时 whole-chunk flow 数 = VLENB/8 = 2，而 re-emitted UNIT_STRIDE(eew=8) 是 16 条 1 B flow——同字节覆盖但 flow 数差 8 倍。"same flow count, so no sizing … changes" 与 "nothing sizing-related moves"（:171）是错误论证，且 §6 测试若按"same flow count"写断言必失败。
- 建议: 把 :87/:171/:188 的等价句改为 "same **byte coverage**; flow counts differ (2 vs 16), both ≤ MaxFlowNum, so no sizing statement moves"；并删去 §6 中暗示等计数测试的措辞。

### F-05. `uopNum` 公式带 `min(…, 8)` 钳制并伪称 "quoted from Block §2.1"；Block §2.1 明文 "reject, not a clamp"，且本文件 :90 引用同一条款时无 min
- 严重度: Major
- 类别: 2 + 1
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:79 / §2 record row（对照 :90 的 Block §2.1 引用）
- 证据: (line 79) "`min(max(1, LMUL×EEW/SEW, LMUL) × (nf+1), 8)` … (both qualifiers quoted from Block §2.1, not re-derived)"；(line 90) "(Block §2.1 — `max(1, LMUL·EEW/SEW, LMUL) × (nf+1)`)"；(Block:171) "an instruction whose product exceeds the field's range … is judged an **ILLEGAL INSTRUCTION at decode**, i.e. a **reject, not a clamp**"
- 问题: 本文件唯一读点（LAST test `uopIdx == uopNum−1`）依赖的 uopNum 公式与上游参数目录公式不同：min 钳制在超界时静默产出 8 并在第 8 个 uop 释放 record（后续 sibling 再重闩新 record），而 Block 裁定该情形是 decode 非法、LSQ 侧不应实现钳制；引用与来源双重错位。
- 建议: line 79 去掉 `min(…, 8)`，改引 Block §2.1 原式并引 `uopNum_max`（Block:172，符号而非裸数字 8，同时消解 I2 裸常数问题）为合法性上界；如需 LSQ 侧防线，在 §3.1 #1 增加 `uopNum ≤ uopNum_max` hard-raise 断言而不是钳制。

### F-06. store 侧 `UNIT_STRIDE_WHOLE`：同一段落既说 "hard raise (E4a #1)" 又说 "must nevertheless tolerate the mode defensively through the same `VLENB/8` formula"
- 严重度: Major
- 类别: 1
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:87 / §2 行尾"Store side"句；冲突方 :108（§3.1 #1）、:171（§4 #5）
- 证据: (line 87) "§3.1 #1's assertion rejects it (E4a #1 hard raise); a store-side implementation must nevertheless tolerate the mode defensively through the same `VLENB/8` formula rather than a distinct code path"；(line 108) "`UNIT_STRIDE_WHOLE` never appears on the store path (§4 #5)"（assertion list 内）
- 问题: 若 accept 边 hard raise，则 store 路径永不"见到"该 mode，谈不上用 `VLENB/8` 容忍；两处规则对同一输入（store ∧ WHOLE）给出 raise 与正常枚举两种互斥行为，实现者不知在哪个边拦截。
- 建议: 保留唯一规则：§3.1 #1 对 `is_load=0 ∧ UNIT_STRIDE_WHOLE` hard raise（:108/:171 为准），删除"defensively tolerate"半句；若本意是让 MergeBuffer/StoreUnit 不为其写分支，应把该义务移到对应块的 §5 并写成"raise 之后的防御性说明"。

### F-07. `ls_insts[]` record 的 13 个字段中 10 个在全文没有任何声明的读点；"record 是 cross-uop config 的 home"与"never read / nothing downstream reads the record"自我否定
- 严重度: Major
- 类别: 7 + 1 + 5
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:6/:12（header "Produces"、一句话定位）、:79（"never read for participation"）、:118（"a pure config holder … nothing downstream reads the record after it"）、:155（"the record holds the config its siblings still read"）、:110（"its siblings read it"）
- 证据: (line 118) "the record is a pure config holder … nothing downstream reads the record after it"；(line 155) "A non-last sibling frees nothing — the record holds the config its siblings still read (§2)"；(line 79) "the shape may NOT be read from it after the latch … the shape ALSO rides the two execute ports"
- 问题: 文件同时宣称 (a) 本块存在的意义是"where the instruction's cross-uop config lives"、(b) siblings "still read" 该 config、(c) shape 只从 port 消费、record latch 后除 `uopNum`/`valid` 外无读者。(b) 与 (c) 直接矛盾：§1.1/§3.2 #2 明确 LoadUnit/StoreUnit 只读端口。于是 `vecMode/sew/eew/nf/fof/sext/vl/vstart/vma/vta` 十字段是无使用者的死状态（fof/sext/vta/sew 另有 alloc_slot 通道送 MergeBuffer，不经本 record）。
- 建议: 二选一并写明唯一来源：要么把 record 裁为 `{valid, tid, uopNum}`（LAST test 与 squash 过滤所需全部保留），把"config holder"叙事从 :6/:12/:79 删除；要么指定一个真实读点（如 execute 边某字段仅 record 可达）并把该字段义务写进 §3.2/§3.3。当前三处叙事应按裁减后的文本统一。

### F-08. store 侧无 `ls_insts_free` admission 项：store uop 也要 latch per-instruction record，但 §3.1 #2 的 store 合取式与 :49 的 Bound 列都只把 record gate 加在 load 侧，record 表对 store 指令可过订阅
- 严重度: Major
- 类别: 5
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:49（"loads add `mb_free_count` + `ls_insts_free` … stores take the VSQ/NSQ/credit form"）、:109（§3.1 #2 store 形式）、:110（§3.1 #3 "the first accepted uop … writes it"，不分方向）、:255（"sizing equality lives in Block §2.6/§7"）
- 证据: (line 49) "Admission: … loads add `mb_free_count` + `ls_insts_free` to the VLQ term; stores take the VSQ/NSQ/credit form"；(line 110) "The first accepted uop of the instruction writes it"（store record 同样 latch）
- 问题: `LsInstEntries = ceil((VectorLsIqSize + NSQSize)/2)` 对 store 侧的蕴含关系（in-flight store 指令数 ≤ 该深度）在本文没有任何论证或 NACK 规则；表满时第一个 store uop 无槽可闩的行为未定义——slot 生命周期在 store 方向不闭合。Block §0 I1 同样只对 load 加项，:255 的"equality lives in Block §2.6/§7"是无内容的指针（不自包含）。
- 建议: 在 §3.1 #2 补上 store 形式的 `ls_insts_free` 项（与 load 对称），或引用 Block §2.6 中具体的 store-bound 不等式并把不等式原文摘到本行；唯一来源：admission 合取式在 Parent §3.1 #2，本文件只可引用不可留空。

### F-09. 全文引用的 parent "W1" 行已不存在：Parent §1.2b 将 W1 拆为 W1a–W1g（"there is NO bare `W1`"），且 W1e 已直接命名 `accept_vec_uop`；据此 Q1 "两个名字都保留、 neither rename was taken" 的调和条款与现实相反
- 严重度: Major
- 类别: 2
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:4/:5/:49/:63/:259（§8 #7）
- 证据: (line 63) "the parent's W1 row names the route (`enq_alloc(uop)`, generic because W1 fans out to VLQ/VSQ/VectorLSQ/StoreSetCL/NSQ) … neither rename was taken"；(Parent:51) "**there is NO bare `W1`; the W1 set is W1a–W1g**"；(Parent:59 W1e) "`accept_vec_uop(VecLSQUop, tid, rob_idx, uopIdx, pc, is_load, cluster_id, iq_local_id)`"
- 问题: 本文件仍把 dispatch 边记为 "W1 / enq_alloc(uop)" 并据一个已被父规范文本推翻的状态维持"双命名约定"；IQ echo 的实际行是 W1g（`iq_dispatch_echo`），:49/:110 记为 "W1's dispatch echo" 也是断链引用。实现者按本文件去 Parent 找 W1/enq_alloc(uop) 向量行会落空。
- 建议: 全文 W1→W1e（echo 义务→W1g）、W2 保持；§1.1:63 与 §8 #7 的 Q1 调和段重写为"W1 拆分后 per-callee 行即以 callee 端口命名，命名张力不复存在（历史约定仅存于拆分前文本）"；唯一来源：Parent §1.2b 表。

### F-10. 本文件奉为 M2 权威出处的 Block §4 row 13 仍保留 "VectorLSQ only *carries* the record the builder is reachable from"，与本文件 :123 "no record from which one is reachable" 直接矛盾
- 严重度: Minor（漂移源在 Block；本文件的问题是未对该冲突句做任何标记地把它当权威整行引用）
- 类别: 2
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:27/:178（引 "Block §4 row 13" 为 M2 home）、:123；对照 Block:463
- 证据: (本文件:123) "This block holds no map and no record from which one is reachable (see §3.3 #2)"；(Block:463 row 13) "VectorLSQ only *carries* the record the builder is reachable from"
- 问题: ADR §20 第二裁决后该 reachability 从句已 stale；本文件引用整行时未点名这一句为例外，双文件对"record 是否通向 map"给出相反答案。:199 测试行 "the LRQ/RAR/RAW/MergeBuffer state follows the same instruction-range membership" 对 LRQ 也不准确（Parent order 5 明说 LRQ 收 `lq_snap` range，非 rob_idx membership）。
- 建议: 本文件在 :27/:178 加注 "row 13 的末句 reachability 措辞被 ADR §20 第二裁决作废，引用以裁决为准"；:199 改为"LRQ 按其 `lq_snap` 键空间、其余三者按 instruction-range 成员"。Block 侧修句不在本单元权限，但应上报。

### F-11. §8 标题 "all closed by ADR §13/§14/§16–§18 unless noted" 不实且构成规范性外包：10 个 item 实际由 §12/§15/§17/§18/**§20** 关闭，§20（re-scope 的主裁决）缺席；且 register 内已无任何 open item
- 严重度: Minor
- 类别: 4 + 8
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:251–262 / §8
- 证据: (line 251) "## 8. Open Items (register — all closed by ADR §13/§14/§16–§18 unless noted)"；item 1/3/4/5 正文均以 "ADR §20" 为关闭权威（如 :253 "re-scoped by ADR §20"）
- 问题: 标题的封闭清单遗漏主裁决来源 §20，读者据此核对 ADR 覆盖时会得出"§20 未覆盖本块 open items"的错误结论；"Open Items" 一节 0 个 open、10 段结案陈词，与模板"变更史不入规范正文"（Appendix C #12）冲突。
- 建议: 标题改为 "closed by ADR §12–§18/§20"；或将 §8 压缩为纯 cross-ref 清单（一行/item：subject + ruling id + 正文落点），结案叙事全部归 §7。

### F-12. line 16 宣称 "this file's §0/§§ structure and **§9.2** follow that declaration"，但本文件没有 §9，且 Block §0 偏差声明 (c) 明文禁止任何 sub-block 携带 §9.2
- 严重度: Minor
- 类别: 8 + 2
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:16 / §0 首行；对照 Block §0:16（Variant B 偏差声明 (c)："no sub-block carries a template §9.2 … not in per-file §9.2 sections"）
- 证据: (line 16) "this file's §0/§§ structure and §9.2 follow that declaration"
- 问题: 引用一个本文件不存在、且被父级声明明令不得存在的章节作为合规凭据，属悬挂自引用；读者无法判定 §9.2 义务由谁履行。
- 建议: 删除 "and §9.2"，改为 "Variant B §0–§8 skeleton (Block §0 deviation (c) — assumed decisions live in ADR 0043)"。

### F-13. §1 未以 CallerIfcCL Outputs 结尾：§1.3 的 Callee 通知行排在 §1.2 outputs 之后，违反模板 Appendix A item 3
- 严重度: Minor
- 类别: 8
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:54–73 / §1.2、§1.3
- 证据: (line 54) "### 1.2 CallerIfcCL outputs"…(line 65) "### 1.3 Record-adjacent inputs (free internal interfaces…)"，其后还有 :69 "CalleeIfcCL port row (Gate 2 census)"
- 问题: Variant B 结构合同要求 §1 以 outputs 小节收尾；把输入类通知表塞到 outputs 之后使 census 结构偏离，且 :69 称其为 CalleeIfcCL 而 Parent W19b/Block §3.6 明说这是 free-internal、非 Block §3.1 外部端口（transport 归类也随之含糊，合并考虑）。
- 建议: 将 §1.3 的 port row 并入 §1.1 CalleeIfcCL 表（加 "free-internal class" 列注），§1.2 移至 §1 末尾；命名类别与 Block §3.6/W19b 对齐为"free-internal call"。

### F-14. §2 未按 Appendix A item 4 以 state-mutation-discipline callout 收尾；该纪律文本被挪至 §1 首段
- 严重度: Editorial
- 类别: 8
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:35、:75–102 / §1 首行、§2 末尾（:102 止于 nf 域说明）
- 证据: (line 35) "All CalleeIfcCL inputs buffer into `pending_*` (Layer 1) and apply in this block's `@update_once`; record state commits at `@update_ff`."
- 问题: 单句纪律说明出现在 §1 而非 §2 收尾 callout；对本块这种"1 个 FF record + pending_*"的块，突变纪律（谁可写 ls_insts、何时）恰恰是 §2 的职责锚点。
- 建议: 把 :35 的句子移作 §2 closing callout 并扩为模板同款（含 squash 写权、单写者规则）。

### F-15. `seqnum` 被规范性地宣布 "Functionally inert — never compared, never an ordering key"，仍端到端穿过本块三跳携带——冗余字段，无功能消费者
- 严重度: Minor
- 类别: 7
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:58 / §1.2 alloc_slot 行
- 证据: (line 58) "**Functionally inert** (the set-wide seqnum ban, Block §3.1) — never compared, never an ordering key."
- 问题: 全文唯一理由"payload list is frozen call shape"是给 MergeBuffer §8 #6 历史缺口补上游腿；规范集内没有任何 gate/比较消费它。要么由 ADR/Block 给出存在性裁决，要么从 `alloc_slot`/`create_vec_load` 形状中删除——目前属于"为惯性买单"的冗余功能。
- 建议: 保持现状则在 :58 加 "(exists only because the frozen §3.1 call shape carries it; no LSQv2 mechanism reads it — deletion requires an ADR)"；否则上报 Block 删除该字段（唯一来源 Block §3.1 端口形状表）。

### F-16. flowNum 公式规范出处互指成环：本文件 :82 称表为 "the §3.5(a) #1 formula"，Block §3.5(a) #1 又称 "per the VectorLSQ spec §2 formula"
- 严重度: Minor
- 类别: 4 + 6
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:82 / §2 flow-count 引语；对照 Block:369（断言 #1）
- 证据: (line 82) "**Flow count (`GenRealFlowNum` equivalent — the §3.5(a) #1 formula; …)**"；(Block §3.5(a) #1) "`nsLsElem == flowNum(uop)` per the VectorLSQ spec §2 formula"
- 问题: 两处各把对方指为 home，配合 g-P9 的 "VectorLSQ §2 … is the mode's normative home"，真正的单一出处只能靠 ADR 侧句子裁决；实现者按文件内引语检索会无限对跳。
- 建议: :82 改为 "the §2 table is the normative home of flowNum (Block §3.5(a) #1 and ADR §17 g-P9 cite here)"，删除 "the §3.5(a) #1 formula" 反向指称。

### F-17. `chunk_idx`/“chunking modes” 在本文无任何定义公式：本块宣布"the formulas live here"(V8)，但 §2 无计数行、§3.4 无寻址行、§6 无测试义务消费该字段
- 严重度: Major
- 类别: 3 + 5
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:23（V8 "the formulas live here"）、:50/:51（两端口携带）、:135（"the chunking modes' per-uop chunk ordinal"）；§2 表 :84–90、§3.4 表 :131–135、§6 表 :188–192 均无对应条目
- 证据: (line 50) "`chunk_idx` = the chunking modes' per-uop chunk ordinal, the two `VecLSQUop` members M4's tuple carries"；(line 134 INDEXED 行) "`base + index_operand[e]`"（无 chunk 项）
- 问题: "chunking modes" 哪些、chunk 如何参与地址/计数、INDEXED-with-chunking 的枚举如何按 chunk 截取，本文件（公式 home）未给出任何一条；LoadUnit/MergeBuffer 仅复述 M4 tuple 成员名，同样无公式。字段端到端携带却无消费者，机制整体不可判定。
- 建议: §2 表与 §3.4 各补 "INDEXED-with-chunking"（或其他被裁定的 chunking 模式）行，给出 chunk 对 `e` 窗口与 flowNum 的作用；若 ADR 从未裁定 chunking 机制，则将 `chunk_idx` 标注为 reserved/unused 并从本块义务清单（V8）中显式剔除。

### F-18. R2 零参与 load 的 vacuous completion 边写成 "`alloc_slot` / `vec_exec_context` edge" 二选一，而 `old_vd` 只存在于后者——按 alloc_slot 边无法"以 undisturbed old_vd"发射 `create_vec_load`
- 严重度: Minor
- 类别: 3
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:94、:147 / §2 R2 注、§3.6
- 证据: (line 94) "such a uop COMPLETES WITH NO MEMORY ACCESS at the `alloc_slot` / `vec_exec_context` edge — `create_vec_load` fires with the **undisturbed `old_vd`**"；(line 26) "**VectorLSQ never reads a register and never uses a dispatch-time register value**"
- 问题: dispatch 边（alloc_slot）拿不到 old_vd/vma_mask（Q-2），因此 vacuous 完成只可能在 parent W2a 的 exec-context 边；斜杠式并列使触发边不可判定。机制 home 在 MergeBuffer §3.2，但本文件的复述同样带病。
- 建议: :94/:147 改为 "at the `vec_exec_context` edge (the exec-context payload is the earliest point where `old_vd` exists)"，并核 MergeBuffer §3.2 同步。

### F-19. §7 "v1 Delta" 夹带 v2 草案/Gate-2/Wave-2/grill 四张改史表，与 Block §8（cutover 处置表）及 §0/§2/§3/§8 的 strike 文字构成多处双写；已发生漂移
- 严重度: Minor
- 类别: 6 + 8
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:204–249 / §7；对照 :251–262（§8）、Block:689（§8 v1 Delta）
- 证据: (line 204) "## 7. v1 Delta (what this retires)" 后接 "**Superseded v2-draft mechanisms**" 与 line 210 "Gate-2 review pass — struck at Gate 2"、:230 "Wave-2 … family P/V"、:240 "`[g-*]` grill"
- 问题: 模板的 §7 职责是 v1→v2 cutover；四张表全是 v2 草案迭代史，且每条裁决在 §0/§2/§3 正文、§7、§8 至少双写（EEW=64 义务 8 处、free-at-accept 10+ 处）。F-01/F-05 正是这种多写已经漂移的实例。
- 建议: §7 仅留 v1 两行结论（"entirely new vs v1; scalar path bypasses"）；superseded-mechanism 清单合并入单一 "revision history" 附录或移交 status/ADR（正文各处只保留"当前规则 + ruling id"）。

### F-20. transport 类别标注漂移：§1.3 把 free-internal 通知记作 "CalleeIfcCL port row"，Parent W19b/Block §3.6 明说"not a Block §3.1 external port"
- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:69–73；对照 Parent:84
- 证据: (本文件:69) "**CalleeIfcCL port row (Gate 2 census)**"；(Parent:84) "It is a **free-internal** call … **not a Block §3.1 external port**"
- 问题: 类别名不副实会误导 census/接线检查者按外部端口对待该调用。
- 建议: 该行标题改 "free-internal call row (Block §3.6 class; CalleeIfcCL-shaped)"。

### F-21. `entry_id`/`lq_idx`/`vsq_id` 的同值桥接只存在于 peer 文本；本文件作为 id 锚点未给指针，`uopIdx`/`uop_idx` 双拼写同理
- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:49/:50/:58/:67；对照 Block:43、MergeBuffer:49
- 证据: (line 58) "`entry_id` (the VLQ id)"；(line 50) payload 拼作 `lq_idx`
- 问题: 三处依赖读者自行到 Block §0/MB §1.1 发现等价与拼写约定；作为"术语一致性锚点"的本文件缺一条 Block §0 `uop_id` 行的直接指针。
- 建议: §1.1 末尾加一行："id spellings bridge once, at Block §0 (`uop_id` row) — `entry_id|{lq_idx,vsq_id}`, `uopIdx ≡ uop_idx`"。

### F-22. `vecReplay` vs `vec_replay` 同物两名
- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:10（"V15 (`vecReplay` identity）"）vs :29（"the `vec_replay` identity"）
- 证据: (line 10) "V15 (`vecReplay` identity)"；(line 29) "**V15:** the `vec_replay` identity must survive replay round-trips bit-identical"
- 问题: 同一 replay identity 两种拼写；LRQ/Block 侧统一用 `vec_replay`，camelCase 残留是 XS 名。
- 建议: :10 改 `vec_replay`。

### F-23. §1 宽度行携带本块无消费者的符号（ElemDataW、BankAddrW）
- 严重度: Editorial
- 类别: 7
- 位置: LSQv2_VectorLSQ_SubBlock_Spec.md:35
- 证据: (line 35) "Widths per Block §2 (`NsLsElemW = ceil(log2(MaxFlowNum))+1`, `ElemDataW`, `BankAddrW`)"
- 问题: 本块所有端口均不携带数据拍/银行地址（cflow beat、bank map 在 STA/LDU）；列出死符号使宽度审计误判"本块涉及数据宽度"。`NsLsElemW` 与 Block:173 吻合，应保留。
- 建议: 删除 `ElemDataW`、`BankAddrW` 两项，保留 `NsLsElemW` 并注明其唯一使用点（`nsLsElem`/`uop_idx` 字段宽）。
