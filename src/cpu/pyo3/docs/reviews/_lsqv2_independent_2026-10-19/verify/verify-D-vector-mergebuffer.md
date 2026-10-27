# verify-D — 向量数据面归属 / 完成通道 / vstart / MergeBuffer 存亡（对抗性复核）

复核日期 2026-10-20。材料仅 `docs/block_spec_cl/LSQv2_*.md`（+ `WriteBack_Block_Spec.md`、ADR 0043 用于判可判定性，未替正文补语义）。未打开任何 `docs/reviews/` 文件。所有行号已自验。

---

### D1 — 判定: 确认(Blocker)

- 核对路径
  - `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadUnit_SubBlock_Spec.md:5, 29, 43, 82, 121, 197, 253, 267, 276`（`grep -c "direct partial write"` = 13）
  - `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md:6, 43, 61, 88, 136, 192`
  - `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md:89`（W22 producer = MergeBuffer）
- 原文事实
  1. LoadUnit:121 §3.1a #4「a completing cflow's beat writes its own elements **partially into the renamed destination** … the **first arrival also initialises every remaining element**」。
  2. LoadUnit:43 s3 行「cflow completion → … (vector) direct partial write into the renamed destination」；LoadUnit:267 测试要求「assert a **vector** cflow's s3 completion fires **only** the direct partial write」。
  3. MergeBuffer:88 §3.1 #2「and, since ADR §20 G-35, a **PARTIAL WRITE into the RENAMED DESTINATION** … the initialising write **is this block's**」并触发 `dst_initialised_set`。
  4. MergeBuffer:165 `test_exec_context_merge.py` 同样断言到达拍写目标寄存器。
  5. LoadUnit:82 §1.2 该边的 consumer 列仍写 `MergeBuffer (MergeBuffer §1.1)`。
- 反证尝试：(a) 读作「LoadUnit 只发拍、MB 执行写」——被 LoadUnit:29/43/267 否定（明确 s3 由本 block 发起该写，且测试以此为断言对象）；(b) 读作「MB §3.1 只是描述同一事件的接收侧」——被 MB:88「the initialising write is this block's」+ MB:6/§1.2 line 43 独占 `dst_initialised_set` 生产者（Parent W22 亦只点名 MB）否定；(c) 是否有任一块被文本排除？两块各有 §1.2 出站/入站行、各有 §6 红测，且 MB §5:192 仍保留同一 channel 与同一 payload，即双写；无任何优先/排除语句。
- 结论：LoadUnit:121 与 MergeBuffer:88 对「谁写 renamed destination / 谁做首到达初始化 / 谁发 `dst_initialised_set`」三件事各自正向认领且互不排斥，属数据面归属 Blocker。

---

### D2 — 判定: 确认(Blocker)

- 核对路径
  - `LSQv2_Block_Spec.md:413`（§3.5(b)：签名含 `data`；「**`data` is `VLEN` bits**」；「the PhysRegFile value write stays with WriteBack at N+1」；「The default `False` is the writing completion (ordinary and zero-participation)」）
  - `LSQv2_MergeBuffer_SubBlock_Spec.md:21, 59, 95, 137, 192, 193`
  - `LSQv2_LoadUnit_SubBlock_Spec.md:29, 121`
  - `LSQv2_Block_Spec.md:833`（WriteBack 侧 `create_vec_load` 消费方为 OWNER + BLOCKING BATCH）
  - `LSQv2_WriteBack*` 不存在；消费方文本在 `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/WriteBack_Block_Spec.md:69`
- 原文事实
  1. Block:413 仍规范声明 `data` 为 VLEN bits，且值写留在 WriteBack N+1。
  2. MergeBuffer:193「`create_vec_load`'s `data` as the register-value data path — **STRUCK** … what its `data` member carries is Block §3.5(b)'s payload question (**flagged there, not changed here**)」；MB:59/137 同辞。
  3. MergeBuffer:95 §3.2 #2 装配 pass 整体 STRUCK（无 VLEN 字的装配点）；MB:77 `data_bytes` STRUCK（槽不留数据）。
  4. WriteBack:69「`create_vec_load.data` … **This is the `rf_write_data[VecReg][p]`** … Its assembly … is the MergeBuffer's (**MergeBuffer §3.2**)」。
- 反证尝试：(i) 「普通完成的最终值仍到得了寄存器」——成立，但经到达路径（LoadUnit:121 / MB:88），与完成通道无关；(ii) 「§3.5(b) 只是保留签名、`data` 可为 0/无效」——被 Block:413「`data` is `VLEN` bits」+「default False = the **writing** completion」+「PhysRegFile value write stays with WriteBack at N+1」三句共同排除；(iii) 是否有站点给出替代生产者？MB:137 明写「the `data` member's content question is Block §3.5(b)'s」，Block 把它当作已定事实（VLEN bits），双向甩锅；(iv) 可达性：普通与 zero-participation 完成都走 `squashed=False`（MB:59），故 N+1 `rf_write` 必然发生。
- 结论：完成通道内容在 Block:413（VLEN 数据面）与 MergeBuffer:95/193（信号、无装配者）间不可判定，消费方 WriteBack:69 仍指名一个已被 STRUCK 的装配者 → 普通完成存在无生产者的 `data` 且 N+1 写会用未定义字覆盖到达路径已写入的寄存器，Blocker。

---

### D3 — 判定: 确认(Blocker)

- 核对路径
  - `LSQv2_TestbenchInjection_Spec.md:18`（§0 R2）、`:72`（§3 Negative cases）、`:162`（§6 `test_vec_uop_stub.py`）、`:166`（§6 `test_empty_participation_uop.py`）、`:167`（store 半）
  - `LSQv2_Block_Spec.md:353`（payload 注释 `vstart ≤ vl ≤ VLMAX`）、`:384`（hand-off assertion #4 `vstart ≤ vl`）、`:657`、`:709`
  - `LSQv2_VectorLSQ_SubBlock_Spec.md:94`（legal RVV）、`:108`（#1–#4 hard raise，含 `vstart ≤ vl ≤ VLMAX`）、`:227`（assertion retained）、`:197`
  - `LSQv2_MergeBuffer_SubBlock_Spec.md:94, 156`；`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:188`；`LSQv2_StoreUnit_SubBlock_Spec.md:249`
- 原文事实
  1. TB:72「Negative cases | … `vstart > vl`; … each must trip the corresponding Block §3.5(a) assertion (**hard raise**)」。
  2. TB:162 红测要求 `vstart > vl` 使 hand-off assertion #1–#4 trip。
  3. TB:166 红测要求「a zero-participation load uop (`vstart ≥ vl`, … **all legal RVV**)」并须由 stub 构造（TB:18「the stub must therefore be able to emit such a uop」）。
  4. Block:384 #4 与 VectorLSQ:108 把 `vstart ≤ vl` 定为 hard-raise 契约。
- 反证尝试：(a) 优先声明？全库 grep 无「§3 覆盖 §0」/ precedence / supersede 语句涉及该项；(b) 读作「≥ 仅需等号即可满足」——被 TB:18/166/167 与 MB:94/VLQ:188/StoreUnit:249 反复书写「`vstart > vl` 也是 legal RVV」的语义（严格大于是 ≥ 的真子集，且 TB:72/162 单列的正是严格大于）削弱；(c) 是否只是措辞差异（一处 `>`、一处 `≥`）？不是：同一文件同一 §6 表内两行（162 要求 trip、166 要求 emit 并断言 vacuous completion）对同一输入给出相反要求。
- 结论：TB §3:72 / §6:162（红测：`vstart > vl` 必 hard-raise）与 §0:18 / §6:166（红测：`vstart ≥ vl` 合法且必须由 stub 造出）在 Block:384 + VectorLSQ:108 的契约下互斥且无优先级声明，Blocker。

---

### D4 — 判定: 确认(Blocker)

- 核对路径（EEW 式）`LSQv2_VectorLSQ_SubBlock_Spec.md:143`；`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:142, 262, 317`
  核对路径（SEW 式）`LSQv2_Block_Spec.md:384(相邻 #4), 578, 741`；`LSQv2_StoreUnit_SubBlock_Spec.md:129`；`LSQv2_LoadUnit_SubBlock_Spec.md:118`；`LSQv2_MergeBuffer_SubBlock_Spec.md:22, 81, 94, 110`；`LSQv2_VectorLSQ_SubBlock_Spec.md:58`
- 原文事实
  1. VectorLSQ:143 与 VSQ:142/262/317：`vstart = uop_idx·(VLEN/EEW) + elem`。
  2. Block:578（§6.4a step 5，同一 g-13 归属句）**两次**写 `vstart = uop_idx·(VLEN/SEW) + elem`；Block:741（§8 的 g-13 寄存器行）同 SEW 式。
  3. VSQ:317 用 EEW 式引用同一条 g-13；VSQ:142 并声明「No other structure computes `vstart`」。
  4. MB:22 ADR §20 G-60 单位裁定：「`vl`/`vstart` are **SEW-unit** element indices; the uop range is in the same unit」；MB:81/94/110、LoadUnit:118、VectorLSQ:58 的参与/范围式一律 `VLEN/SEW`。
- 反证尝试：(a) 两式是否算同一量？数值例：VLEN=128, SEW=32, EEW=8（`vlxei8.w` 类），uop_idx=1, elem=0 → SEW 式 = 1·(128/32)+0 = **4**；EEW 式 = 1·(128/8)+0 = **16**。若 vl=8（uop1 覆盖元素 [4,8)），SEW 式给出正确续跑点 4；EEW 式给出 16 > vl，参与窗 `[16, 8)` 为空 → uop1 及更晚 uop 全部走 MB §3.2 #1 的 vacuous 完成、整寄存器取 `old_vd`，剩余元素永不再取内存而指令照常退役（静默错值）。(b) 是否 `elem` 单位在两式不同从而自洽？无文本声明 `elem` 单位；Block:578 说 `elem` 是「the faulting element's index within the uop」，与 MB:81 的 SEW 单位元素同名同域。(c) 是否 G-60 已裁定并覆盖 EEW 站点？G-60 只声明单位，不修公式；EEW 站点仍活（无删除线），且 Block:741 与 VSQ:317 对同一条 g-13 给出不同引用文本。
- 结论：同一条 ADR §17 g-13 的换算式在 Block:578/741（SEW）与 VSQ:142/262/317 + VectorLSQ:143（EEW）并存，SEW≠EEW 时数值不同（128/32/8 例：4 vs 16），并直接破坏 D3 的 `vstart ≤ vl` 契约，Blocker。

---

### D5 — 判定: 确认(降级为 Major)

- 核对路径
  - `LSQv2_TestbenchInjection_Spec.md:71`（§3 Coverage knobs，`vstart_resume`）
  - `LSQv2_TestbenchInjection_Spec.md:162`（§6 `test_vec_uop_stub.py`）、`:167`（尾句「a *different* case, §3」）
  - `LSQv2_MergeBuffer_SubBlock_Spec.md:94`（§3.2 #1「**This edge is also the ALL-BELOW-RESUME's carrier** (ADR §20 G-49)」）、`:125, 127`（§3.5 #1「no-value-write half is STRUCK」/ §3.5 #3 (ii)「SAME case … both write」）、`:161`（§6 `test_vstart_resume.py`）
  - `LSQv2_Block_Spec.md:413, 606`（§3.5(b) case (ii) + §7 G-15 行）
- 原文事实
  1. TB:71「the uop fires its completion/scoreboard edges and **writes no destination value**, forms zero cflows, and is **distinguished explicitly from** the zero-participation vacuous completion (§0 R2, **MB §3.5**)」。
  2. TB:162「on an **all-below resume this is the zero-participation vacuous completion**, §20 G-49: **no third behaviour**」。
  3. MB:127 §3.5 #3 (ii)「The zero-participation completion and this one are the **SAME case** … **both write**」；MB:125 「the **no-value-write half is STRUCK**」。
- 反证尝试：(i) 两半句是否可同真？「不写目标值」与「同一 vacuous 边、整寄存器由 `old_vd` 初始化写入」对同一 uop 互斥；「明确区分」与「SAME case / no third behaviour」互斥。(ii) 是否有排除性措辞（如仅指 N+1 `rf_write`）？TB:71 用词为 "writes no destination value"，而 Block:413 对 case (ii) 的表述正是「the destination VALUE carrier is the initialization edge, never `create_vec_load.data`」——若把 TB:71 读成「`data` 不提交」则可自洽，但 TB:71 未限定载体且引用 MB §3.5 作为出处，而 MB §3.5 现文本恰与之相反。(iii) 裁决方向是否明确（故可降级）？是：G-49 + MB §3.2 #1/§3.5 + TB §6:162 三处一致，唯 TB §3:71 为未更新的陈旧从句，且 TB §6/§3 均自称机制home（TB:26）造成要求级冲突。
- 结论：TB:71 是被 §20 G-49 划掉的 g-V6 旧半句的陈旧残留，与同文件 TB:162 及 MB:125/127 互斥；因裁决方向在别处三点一致、可判定，降为 Major（仍须在 TB §3 该行更正）。

---

### D6 — 判定: 确认(降级为 Major)（结构本身应保留；指控的"无独立职责"不成立）

- 核对路径：见下节。

## D6 MergeBuffer 存亡独立结论

1. **MB 独有的状态/时序功能（不可零成本迁移）**：`elem_valid` 位图即完成定义（MB:78「completion definition (V16)」、§6:154「completion condition is the bitmap, not a counter」）；`mask[VLEN]`/`old_vd[VLEN]`/`has_exec_context` 是 `vec_exec_context`（Parent W2a，M17 单一生产者）的**唯一 sink**（MB:73/74）；`complete_pending`+`done` 承载 ADR §20「槽即持有状态、不加队列」的 fire 仲裁及其输者重仲裁（MB:75/76/99/§6:173）；first-fault 的 min-element / `vl_eff` / `vl_new` 单点归属（MB §3.4:109–115）。VLQ per-uop entry（VLQ §2:64–69）只有 `allocated/rob_idx/isvec/committed/dst_initialised/retired`，**不含位图、pending、fault 记录或 exec context**，故"控制面字段与 `lq_idx` 记录同键重复"仅成立于身份键（`entry_id` = `lq_idx`），内容不重复。
2. **MB 独有的接口义务**：`alloc_slot`（组合返回 `mb_index`，是 load admission 合取项 Q38）、`dst_initialised_set`（Parent W22:89 唯一生产者）、LOD-3「vector 路径三边界的唯一 fire site」（MB:59；LoadUnit §6:267 反向断言本块不得 fire）。
3. **`alloc_slot` / W22 不能随块消亡**：若撤销 MB，`mb_index` 的分配者、`mb_free_count` 的占用口径、W22 的生产者必须整体改指新 home；"消亡"仅在不删状态、只搬状态时成立——最自然的合并对象是 LoadUnit 的 per-uop `state_coalesce[uop_id]`（同键 `(entry_id,uop_idx)`，LoadUnit:110），但那要推翻 LoadUnit §3.1a/§6 的 LOD-3 carve-out（LoadUnit:29/267）与 Parent W2a 的单一 sink 裁定（M17），代价高于保留。
4. **形状元数据三处并存被部分夸大**：MB:71 明写 `sew` **不锁存**（仅 `alloc_slot` 处断言一次）、`vecMode` 不入槽；MB 真正读用的只有 `eew/vma/vta/vl/vstart/fof/sext/entry_id`（§2:71、§3.4:110–111、§3.5:125）。无人读的重复在 `ls_insts[]`（见 D10），不在 MB。
5. **保留 MB 时必须补齐的 Blocker**：D1（谁写 renamed destination / 谁发 `dst_initialised_set`）、D2（`create_vec_load.data` 生产者与 N+1 `rf_write` 覆盖）、D7（`mb_free_count` 两段占用无状态可表达）、D4（§3.2 #1 参与窗与 §3.1 #3 的 `VLEN/SEW` 对上 g-13 的 `VLEN/EEW` 站点）；另需 MB:94 补一条"非空参与集的终止论证"（D8 残留项）。
6. **独立结论**：**应保留**（重述职责为「per-uop 完成/合并控制 FSM + 首故障记录器」，不再声称数据面），不并入 VLQ（键不同名同、且会使 VLQ 承载 2×VLEN per-entry 状态），不并入 LoadUnit（须推翻 M17/LOD-3 两处已裁定的单一生产者规则）。

---

### D7 — 判定: 确认(Blocker)

- 核对路径：`LSQv2_MergeBuffer_SubBlock_Spec.md:62, 68, 75, 76, 96, 103, 138, 170, 171, 247`；`LSQv2_LSQParentCL_SubBlock_Spec.md:126, 191`；`LSQv2_Block_Spec.md:261`
- 原文事实
  1. §2:68 只有 `valid`，清除者写「`alloc_slot` / completion / `squash`」——即 mark 当拍清 `valid`。
  2. §3.3:103 要求「`mb_free_count` counts a **marked-not-yet-freed** slot as occupied」；§3.2 #3:96 要求「counts a **`complete_pending`** slot as occupied until it fires」；§4:138「the **physical** free is asynchronous … re-allocatable when the free lands」。
  3. §1.2:62 对 `mb_free_count` 只写「free slot count / Combinational read」，全库（Block §3.6、Parent:191）无任何计数式。
- 反证尝试：(i) `complete_pending` 能否兼任第二态？不能——它是"已完成待 fire"，与 squash-mark 正交，且 §2:75 明写 squash 会清 `complete_pending`。(ii) §2 是否有 `marked`/`dead`/`occupied` 字段？逐行核对 §2:68–79，无。(iii) 姊妹结构是否给出可仿照定义？VLQ §2:64 恰好把两态写清（「the `cancel_after` clear makes the entry **logically dead** immediately but does NOT make it recyclable: … `free_count` **does not return the slot** until the physical free lands」）并给出 `free_count = VLQSize − valid_count`（VLQ:47）——MB 无对应物，故这不是读者可推的口径而是缺状态。(iv) MB §8 #8:247 自称该项「CONFIRMED consistent, recorded not flagged」，反而说明交付文本未登记此缺口。
- 结论：MB §2 的单一 `valid` 无法区分 §3.3 的 logical-dead-yet-occupied 与 §4 的 physically-freed，`mb_free_count` 无计数式，按现有字段实现必然把 marked 槽计为空闲（虚假可用 → 覆盖未死槽）或反向 stall，Blocker。

---

### D8 — 判定: 推翻（残留一项 Major 观察）

- 核对路径：`LSQv2_Block_Spec.md:541`（§6.1 step 6）；`LSQv2_MergeBuffer_SubBlock_Spec.md:116, 94, 219`；`LSQv2_MergeBuffer_SubBlock_Spec.md:154–177`（§6 全表）；`LSQv2_LoadUnit_SubBlock_Spec.md:158–164`（决策表 row 1/5/6）；`LSQv2_LoadQueueReplay_SubBlock_Spec.md:45, 161, 167`；`LSQv2_MergeBuffer_SubBlock_Spec.md:103`
- 原文事实
  1. Block:541 确实点名「a **parked** uop (or an unfillable vector bitmap) holds the VLQ entry open」，且同句自证「so "failing" here means never-completing only (F-32 narrowing)」。
  2. MB §3.4 #7:116 的收窄针对 **"failing"（fault 完成）**，不是 unfillable bitmap；同句保留「a pass waiting on the D-Cache **or otherwise held pending**」——即非空不可填情形仍在该一般语下。
  3. MB §7:219 的删除线只覆盖「empty participating set / arrival-only trigger」，与不可填无关。
- 反证尝试（指控的"永不释放路径"是否可达）：参与元素 ⟹ 有 flow ⟹ 有 cflow ⟹ 有到达拍；唯一"拍不会来"的原因是 row-5 park（:162，槽位被显式持有）或 kill，而 kill 在 §20 G-38 后为**指令粒度**（LoadUnit row 1:158、LRQ §3.5:161 按 `lq_idx` range、Parent W13 order 5）——uop 一并死亡，不存在"uop 活着而其某 cflow 被永久丢弃"的文本来源。故指控所需的"永不释放路径"未成立。残留：MB §3.2 #1（:94）只给 EMPTY 集的终止边，未对"非空但永不满足"给出 liveness 论证或 §6 测试；MB §3.3:103 仍引用"the LRQ's `kill_real_complete` otherwise"这类 per-cflow kill 语汇，若将来出现 live-uop/cflow-级 kill，则该情形重新成为漏洞。
- 结论：指控的删除/收窄事实不成立（MB:116 收窄的是 fault 语义、且含"otherwise held pending"），亦未给出可达的永不释放路径 → 推翻；残留仅为"非空不可填缺显式 liveness 论证与测试"的观察（Major，不阻塞）。

---

### D9 — 判定: 确认(降级为 Major)

- 核对路径：`LSQv2_VectorLSQ_SubBlock_Spec.md:79`（`min(...,8)` + "both qualifiers quoted from Block §2.1"）、`:90`（同引 Block §2.1 无 min）、`:87`（`VLENB/8 = 16` 与 flow-count 比较）、`:22`；`LSQv2_Block_Spec.md:171`（§2.1 公式，无 min，明写 reject）、`:169`（`VLENB = VLEN/8`，16 at VLEN=128）、`:170`（`MaxFlowNum = VLEN/8` = 16）
- 原文事实
  1. VectorLSQ:79「it is Block §2.1's `uopNum` = `min(max(1, LMUL×EEW/SEW, LMUL) × (nf+1), 8)` …（both qualifiers **quoted from Block §2.1**, not re-derived）」。
  2. Block:171 的 §2.1 行**无 `min`**，并写「judged an **ILLEGAL INSTRUCTION** at decode, i.e. a **reject, not a clamp**」，且「the earlier … "the field clamps" derivation is **withdrawn as the basis**」。
  3. VectorLSQ:90 引同一来源为 `max(1, LMUL·EEW/SEW, LMUL) × (nf+1)`（无 min）。
  4. VectorLSQ:87「which at VLEN=128 is `VLEN/EEW = 16` flows of 1 B — the **same flow count** as the whole-chunk form's `VLENB/8 = 16`」。
- 反证尝试：(a) 算术核验：VLEN=128 → `VLENB = VLEN/8 = 16`（Block:169），故 `VLENB/8 = 16/8 = 2`，不是 16；同行前半「`VLENB/8 = VLEN/64 = VLEN/EEW`」在 EEW=64 时 = 2（正确），故 "=16" 为算术错误，"same flow count" 的比较亦不成立（2 vs 16），但其结论"不改 `MaxFlowNum`/credit"仍成立（2 与 16 均 ≤ `MaxFlowNum` = 16）。(b) `min` 是否可达？Block:171 的 decoder contract（`LMUL×(nf+1) ≤ 8`）使 >8 的乘积在合法流中不可达，故 clamp 为合法输入上的空操作，仅在"decode 违约"时把 Block 要求的 reject 变成静默截断——而 `uopNum` 是 last-uop 判别子（`uopIdx == uopNum − 1`，VectorLSQ:118/124），截断会使记录早释放/不释放。(c) 是否存在他处纠正？VectorLSQ §8:245/255 只谈 `VecUopEntries` 删除，未涉及 min。
- 结论：伪引（Block §2.1 无 min 且明文 reject-not-clamp，见 Block:171 vs VectorLSQ:79）与 `VLENB/8 = 16` 的算术错（正确为 2，见 VectorLSQ:87 / Block:169）均查实，但因 decoder contract 使其在合法流不可达、算术错的结论不受影响，降为 Major。

---

### D10 — 判定: 确认(Blocker)

- 核对路径：`LSQv2_VectorLSQ_SubBlock_Spec.md:79`（字段清单）、`:110`（"its siblings read it"）、`:116`（"this block's record is never consulted for it"）、`:118`（"the record is a pure config holder"）、`:108`（#1–#4 断言，读 payload 非读记录）、`:109`（store 分支合取式）、`:124`（store free 只用 `uopNum`）、`:195`（§6 记录测试）；`LSQv2_LoadUnit_SubBlock_Spec.md:121`（"nothing downstream reads the record"）；`LSQv2_LSQParentCL_SubBlock_Spec.md:125`（store 合取）、`:126`（load 合取含 `ls_insts_free`）、`:128`（越界 = child tripwire hard raise）、`:143`（W13 order 7 记录按 `rob_idx` 释放）；`LSQv2_Block_Spec.md:196`（`VectorLsIqSize` 非 LSQ 自有）、`:197`（行名 "Vector **load** instruction-record depth"）、`:261`（"The gate is `ls_insts[]`-free on the **load** side"）
- 原文事实
  1. 记录字段 `{valid, tid, rob_idx, vecMode, sew, eew, nf, fof, sext, vl, vstart, vma, vta, uopNum}`；有声明读点的只有 `uopNum`（:118/:124 的 `uopIdx == uopNum − 1`）、`rob_idx`（key + flush filter，Parent:143 order 7）、`valid`（`ls_insts_free` 的 popcount，Block:261）；`vecMode/sew/eew/nf/fof/sext/vl/vstart/vma/vta` 10 个字段全库无"从记录读"的站点（fof/sext 在本文件仅 3 次出现，均为字段清单/:58 的 `alloc_slot` 载荷/:195 测试字段名断言）。
  2. 自我否定：:110「The first accepted uop … writes it; **its siblings read it**」vs :116「so this block's record is **never consulted** for it」、:118「the record is a **pure config holder**」、LoadUnit:121「**nothing downstream reads the record**」。
  3. 门控半边：Parent:126 的 `ls_insts_free` 只挂在 **load uop** 合取；Parent:125 的 store 合取式无该项；Block:261 明文「The gate is `ls_insts[]`-free on the **load** side」；而 :110 的 latch 对 load/store 一视同仁（§3.3 #3:124 亦有 store 记录 free 边）。Block:197 行名甚至写「Vector **load** instruction-record depth」。
- 反证尝试：(a) 是否 store 侧由 VSQ-free 间接封顶？VSQ 为 per-uop（VSQSize=32），`LsInstEntries = ceil((VectorLsIqSize+NSQSize)/2)` 由 IQ 配置（Block:196 明说 `VectorLsIqSize` 非 LSQ 自有），单 uop 指令时记录数 = store uop 数 ≤ VSQSize，不保证 ≤ `LsInstEntries`；无文本给出该不等式。(b) 越界是否有合法降级？无：Parent:128 只给「an over-capacity insert that slipped past the broadcast is a **hard raise** inside the method」，即在合法流上触发 tripwire。(c) "siblings read it" 是否可由 §3.1 #1 的 accept 断言解释？那些断言读的是 accept 载荷 `VecLSQUop`（:108），且 :110 自称"fields identical across siblings by construction"。(d) 10 字段无读点是否可能是"grep 未覆盖"？已按字段名逐个在本文件+跨 15 文件核对读用站点，命中仅为载荷行、字段清单行与 §6 的存在性断言。
- 结论：记录 10 个配置字段无声明读点且 :110 与 :116/:118/LoadUnit:121 相互否定（此半为 Major），但 store uop 无门控地 latch 共享表 `ls_insts[]`（Parent:125/:126、Block:261/197）使表在合法流可被超额、唯一后果是 hard raise 或记录覆盖 → 整体 Blocker。

---

### 汇总

| 项 | 判定 |
|---|---|
| D1 | 确认(Blocker) |
| D2 | 确认(Blocker) |
| D3 | 确认(Blocker) |
| D4 | 确认(Blocker) |
| D5 | 确认(降级为 Major) |
| D6 | 确认(降级为 Major)，结论：应保留 MB |
| D7 | 确认(Blocker) |
| D8 | 推翻（残留一项 Major 观察） |
| D9 | 确认(降级为 Major) |
| D10 | 确认(Blocker) |
