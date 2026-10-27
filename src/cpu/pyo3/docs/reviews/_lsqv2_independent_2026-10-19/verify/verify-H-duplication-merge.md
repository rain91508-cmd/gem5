# verify-H — 重复规范 / 冗余功能 / 应合并者：站点实测复核与合并裁决

复核对象：`docs/block_spec_cl/` 下 15 个 `LSQv2_*.md`（实测合计 2,174,620 bytes）。
方法：Grep 站点普查 + 定点 Read + `diff` / `md5sum` / `difflib.SequenceMatcher` 判重。所有行号均为实测行号，所有计数均可用文中给出的命令复现。
独立性声明：未打开 `docs/reviews/` 下任何既有文件；未读 `status.md` / `session_log.md` / `docs/superpowers/plans/**` / `pymtl3`；未修改任何规范文件。

一个贯穿全篇的实测基线（用于校准"重复"这个判断本身）：

```
>100 字符且跨文件逐字相同的行：全集合仅 2 行（其中 1 行是 §0 variant boilerplate，×12 文件）
`cited, not restated` 出现次数：47
`boundary_rob_idx` 出现次数：86（13 文件）
```

即：这套规范几乎不存在"逐字复制"，它的问题是**同一规则被独立重写成多份彼此不可 diff 的散文**。

---

## 一、重复站点实测复核

| 指控 | 实测站点数 | 重复类型 | 是否已漂移（差异点） | 危害 | 唯一 home 建议 |
|---|---|---|---|---|---|
| **R1** 五 VSQ-id frontier 三处复写 | **6 站**（Block §0 L51 汇总行 + L52–56 五行各一条；PSQ §3.8 L260 + L266–269 四条 bullet；parent §3.4 L175 + L183–187 五行；VSQ §7 L275；VSQ §3.2 #1b；VSQ §8 L343）。**三个文件各有一份完整的五-frontier 表述** | 语义重复且**核心要素一致**、措辞严重漂移 | 一致的部分可实测验证："five" 计数在 4 文件（Block/parent/PSQ/VSQ）均为 five，无 live "four"（唯一命中 VSQ L275 是"the four of ADR §14 G-3 **+ plus the fifth**"句式）；barrier 从句短语 `barrier VSQ entry until ` + backtick + `barrier_processed` 在 Block L52 / PSQ L266 / parent L183 **逐字相同**（Block L52 自称的"two consumers carry it verbatim"经查成立）。漂移在文本层：同一规则的三份表述 SequenceMatcher 相似度 **0.07–0.29**，PSQ 版长度是 Block 版 2–3 倍（visibility：Block L54 656 ch vs PSQ L269 3731 ch） | **中**。当前无内容冲突，但 15 份表述无法机械 diff，任何一次只改一处的修订都会静默漂移。**真正的即时缺陷是自相矛盾**：Block L51/52/54/55/56 每行结尾写 `Definition: PSQ §3.8 (cited, not restated here)`，而该行正文就是定义本体；parent L184/185/187 同句式（"cited, not restated here"）却带完整 Meaning 列 | 定义 home = **PSQ §3.8**；发布 home = **parent §3.4**（只留 Published/Consumer/指针三列，删 Meaning）；Block §0 只留 `id + 指针 + assert 不等式`，删五行定义正文 |
| **R2** 年龄空间 Lemma R/V 证明 3–4 份 | **6 站**：home = VSQ §3.3b L164–188；register = VSQ §8 L343；copy = **Block §0 I19 L90、parent §3.4 L179、PSQ §3.8 L262、LRQ L149** | 三份 copy **近逐字**（非逐字） | **有，且是实质性漂移**。(1) copy 三份 md5 互不相同，`diff` parent179↔PSQ262 仅 4 处 token 差（scope 短语 "The five frontiers' prefix" vs "This section's frontier"、"the parent" vs "this structure"，外加 PSQ 尾部 12 token 互指句 "Parent §3.4's Lemma R/V row carries the same statement"）；字数 300/312/315。(2) **门定义缺项**：home L188 规定 `live = not-marked ∧ allocated`（ADR §20 G-42）；实测 `grep "not-marked"` 在 parent L179 与 LRQ L149 **均无命中**，PSQ L262 仅命中 "G-42" 而无 "not-marked" → 按 copy 实现会建出只查 `allocated` 的门。(3) **residual class 编号陈旧**：home L188/L343 已把 former class (b)（cancel-then-survive）**WITHDRAWN by ADR §20 G-21** 并重编号为 (a)/(c)，三份 copy 仍把 predicted-store carriers 列作 "(b)" | **高**。这是 ring-distance assert 的前提，前提定义在 copy 中被削弱；实现者按 copy 落码即漏掉 mark-or-freed 的一半 | home = **VSQ §3.3b**（唯一）。Block I19 只留"键宽 `m = VsIdxW+2` + `span < VSQSize` 不等式 + `test_frontier_rebase_min.py` 测试归属"；parent L179 / PSQ L262 / LRQ L149 三份 copy 整段删除，替换为一句"本结构的 frontier compare 依赖 VSQ §3.3b 的 `[ring-distance-non-alias]` assert 与 liveness gate" |
| **R3** squash-mark 约 7 站；`boundary_rob_idx` 模板句 6 文件逐字；home 被 RAR/RAW 无视 | 模板句：**10 文件 / 19–20 次逐字**（`no squash source emits a ` + backtick + `uop_idx` 19 次；`the squash boundary is a ROB slot` 20 次）；`boundary_rob_idx` 本体 **86 次 / 13 文件**。mark 规则实体 **8 站**：LQSupport §3.6 L128–136（home）、RAR §0 L31 + §1.1 L46、RAW §0 L33 + §1.1 L48、MB §1.1 L53、VLQ §1.1 L39、VSQ §1.1 L40、parent §3.2 | **逐字重复**（模板句）；RAR L46 与 RAW L48 经 `diff` **仅差一个尾指针**（`§3.3 #2` vs `§3.2 #2`），其余逐字相同 → 这两站是真逐字重复 | "home 被 RAR/RAW 无视"**指控不成立**：实测 RAR L31/L46 与 RAW L33/L48 都显式写 `LQSupport §3.6 — the home`。**缺陷方向相反**：LQSupport §3.6 L130 自己规定 "RAR §0/§1.1 and RAW §0/§1.1 cite this section and **state only their structure-specific pointers**"，而两文件 §1.1 把 entry-side test 全文重写 → 违反 home 的 scope 条款 | **中—高**。10 文件同一句，G-38 若再修订需 10 处同步；且"引用了 home 又重写 home"会让后续评审误判为已收口 | home = **LQSupport §3.6**（mark 律）+ **parent §3.2**（fan-out 与 payload）。各块 §1.1 port 行只留 `(tid, boundary_rob_idx, include_inst)` 参数名 + "range test / mark semantics: LQSupport §3.6"，删解释模板句 |
| **R4** 接口签名各写一遍 | `execute_vec_load` 完整签名 **5 文件**（非 6）：Block §3.5(a) L392、LoadUnit §1.1 L61、VectorLSQ §1.1 L50、parent §1.2b W2 L62、TB §1 L68。D-Cache 结构体字段清单**仅 1 处**（Block §3.1 L312–313 + §3.4 L343），其余 6 文件是提及非重列。`write_addr`/`write_data` 完整 tuple **4 处**（PSQ §1.1 L43/L44 = home、parent W4 L65、parent W24 L91、StoreUnit §3.2 L142；StoreUnit §1.1 L70/L75 为 verbatim 声明但只写引用）。`translate_result` 57 occurrence / 7 文件，但响应字段清单只在 Block §3.4 L339 定义一次 | 签名：语义重复**且当前一致**；D-Cache / translate_result：**只是同名词非同一规则** | 历史漂移为真且被文本自证：(a) VectorLSQ L50 自述 "this row **previously showed the 8-field operand subset only**, which is the divergence review LDU-2/V10 flagged"（8 vs 20 = 漏 12 字段，与"漏 12 个字段"指控吻合）；(b) parent L62 同段自述 "the pre-§20 **8-field** form listed here was the half-applied one (V10)"；(c) StoreUnit L142 自述 "the callee's declared arity verbatim (PSQ §1.1, authoritative; `tid` leads … **this line had dropped the `tid` prefix**)"（与"漏 tid"指控吻合）。**当前状态**：程序化比对 5 份签名字段集，全部 n=20 且集合相等 → 已修复 | **中**（历史已发生，结构成因未消除）。D-Cache 与 `translate_result` 两子项指控不成立 | 签名 home = **被调方 §1.1**（PSQ §1.1 / LQSupport §1.1）；路由与 per-row bound home = **parent §1.2b**（但需限定，见 M-7）；对外契约 home = **Block §3**。三处均已有让权语句，缺的是删除正文重写 |
| **R5** 跨线标量 store 12 文件/63 行；年龄键 8 文件/21 处；58/199 测试名跨块重名 | cross-line scalar store：**11 文件 / 49 行**，其中实质规则集中在 Block 13 / PSQ 13 / StoreUnit 10，其余 **7 文件各 1 行**且多为背景引用。年龄键：I17 **11 文件 / 45 次**；`age key` 12 文件 / 45 次；三谓词 `is_before`/`is_not_before`/`is_after` **205 次 / 13 文件**（57/99/49）。§6 测试名：**191 个 distinct 名 / 235 occurrence**，跨块同名 **21 名 / 50 occurrence**，最大 `test_mark_drain.py` ×5 块 | 规则：语义重复、引用为主；测试名：**命名碰撞，非内容重复** | 指控数字全部偏高（12→11 文件、63→49 行、58/199→50/191）。**新的实测缺陷**：Block §0 L65 自称谓词用量 "**~71 uses set-wide, ~21 as `is_before`, ~37 as `is_not_before`**"，实测 205/57/99 → **自报统计低估约 3 倍**，而同句正断言 "defined nowhere else"，使其 grep 可验证性失效 | 规则项 **低—中**（真正重写者只有 3 个文件，非 11 个平摊）。测试名项 **低**：§6 表头已声明目录 `pymtl3/o3-block-tests/LSQv2_<Block>/`，同名是不同文件；只损可检索性 | cross-line 规则 home = **Block §0 L64 + StoreUnit §3.1a**，PSQ 侧只留 cflow 后果一句。年龄键 home = **Block §0 I17 + L65 谓词行**（须先把 L65 的自报数改为实测或改成不带数字的定性表述）。测试名不合并，只加块前缀约定 |
| **R6** 各文件 §0 Inherited 彼此抄写 boilerplate | **14 文件**有 §0。逐字相同内容 **只有 1 行**：L15/L16 的 `Variant: LSQv2 variant declared at Block §0 …`，在 **12 文件 md5 完全一致**（`73fa097ddd7c907c51d451ff4d74b420`），Block/LSQParentCL/TestbenchInjection 三份无此行。条目本身**零重合**（实测 RAR §0 8 条 vs RAW §0 8 条，无一条相同） | **指控不成立**：§0 不是抄写 boilerplate，而是 per-块决策登记表；唯一 boilerplate 是 variant 行 | 未发现与 Block §0 权威句冲突。**但发现该行引用了不存在的章节**：`§9.2` 在 Block 中无对应（Block 只有 `## 9. CL Modeling Conventions` L837，实测 `grep "^### 9\." LSQv2_Block_Spec.md` 无输出），15 个文件的 §0 也无 §9.2；子块文件一律止于 §8 | **低**（就重复而言）；死引用 ×12 为 **中**（可维护性） | 保留 per-块条目登记，不合并；variant 行改为指向真实锚点（Block §0 Variant statement + Block §9），删 `§9.2` |
| **R7** §7 v1 Delta 与 Block §8 同构双写；PSQ §7 46 行 ADR 追溯表；380 KB v1 未删 | §7 长度实测（到 §8 的行距）：Block §8 = **148 行**（L689–836）；PSQ §7 = 56 行（L336–391），其中 **L345–390 = 46 行 ADR 追溯表**（指控数字精确）；VSQ 60、RAW 57、MB 55、StoreUnit 51、VectorLSQ 47、StoreSet 38、RAR 29、LoadUnit 26、LRQ 25、VLQ 14、TB/parent/LQSupport 各 4。Block §8 内含 **六张**同构 ADR 追溯表（§12 / §13 / §14 / §15 / §16+§17 / §11+§18+§19+§20）。v1 五文件实测 **380,030 bytes**（指控 ≈380 KB 成立） | 语义重复（结构同构、按块裁剪，条目不同），非逐字 | **有，且是硬冲突**：Block §8 L693–697 逐条声明 `LSQ_Block_Spec.md` / `LQCoreCL_SubBlock_Spec.md` / `SQStoreCL_SubBlock_Spec.md` / `LSQParentCL_SubBlock_Spec.md` / `StoreSetCL_SubBlock_Spec.md` 为 "**deleted**"，而五文件仍在磁盘（Oct 3–11 时间戳）。且 v2 文本仍反向引用它们为 "v1 reference"（LoadUnit L7 与 L288、StoreUnit L7、VLQ L197、parent L295、RAW L173） | **高**。声明与现实冲突 + 活引用并存：读者无法判断 v1 是否仍是规范来源；380 KB 未删即持续存在的第二真相 | 二选一（需用户裁决）：(i) 删五文件，把各 §7 的 "v1 reference" 改为引用 ADR/历史注记；(ii) 保留文件并把 Block §8 L693–697 改为 "kept as historical reference, NOT normative"。各子块 §7 的 ADR 追溯表**与 Block §8 合并为一张 set-wide 表**（行 = ruling，列 = 15 块 + site），子块 §7 只留"本块 retires 的 v1 机制清单" |
| **R8** hash CAM / mask CAM / PSQ forwarding 三者关系 | LQSupport §1.2 `LqPAddrModule`（instantiated by RAR + RAW，不同 key 宽度）、§1.3 `LqMaskModule`（**instantiated by RAW only**）、§3.1/§3.2 key 生成、§3.3 三 match kinds；PSQ §3.3 forwarding（L167–172，"uniform line+bitmap key"）；合成规则在 **Block §0 I16 L87** + RAW §3.3 P1 L116 + PSQ §0 L20 | **"只是同名词非同一规则"**；三者的合成规则**已有唯一 home** | **"三者功能重叠应合并"不成立**（key 空间实测不同，见下）。**"真正缺的是合成规则的唯一 home"也不成立**：Block §0 L87 已把它写成 "line match ∧ bitmap overlap ∧ **different VSQ uop**"，并由 ADR §14 G-5 实测把 site 从三个收到两个（RAW L121 "registration eligibility is dropped"）。**实测的三个真缺口**：(a) LQSupport §3.3 标题 "**The three match kinds**" 漏列 §1.3 的 `overlap_match`（第 4 个匹配函数不在"三"内）；(b) PSQ §3.3 的 `key-match` 术语（L169/L170 谓词）**在本文件内从未定义**，展开要读者自行回 Block I16/PSQ L20；(c) Block I16 与 PSQ §0 L20 各写一份 two-site 清单，措辞近似但不同 | **中**。方向被误判的代价比重复本身大——若按"三者重叠"合并，会毁掉别名安全性 | 保留三个结构不合并。补三处：`overlap_match` 并入 §3.3 清单（或标题限定"仅 LqPAddrModule"）；PSQ `key-match` 首次出现处替换为显式 `I16` 引用；删 PSQ §0 L20 的清单副本，留 Block I16 单份 |

### R8 的 key 空间实测（本报告独立结论之一）

| 结构 | key | 是否含行地址 | 消费者 | 匹配语义 |
|---|---|---|---|---|
| `LqPAddrModule` (RAR) | `gen_partial_paddr_rar(paddr) → 16 bits`（LQSupport §3.1 L94–102，`paddr[6..49]` XOR 折叠） | 含（但**折叠后可能别名**） | RAR release marking | kind 2/3：`entry_key == query_key` exact（§3.3 L113/114） |
| `LqPAddrModule` (RAW) | `gen_partial_paddr_raw(paddr) → 24 bits` = `paddr[27:4]`（§3.2 L104–106） | 含，且 kind 1 额外精确比 `key[23:2]` = line number（§3.3 L112） | RAW query P1 | line 精确位相等 ∨ `whole_line` |
| `LqMaskModule` | `BytePresentW` = 64-bit byte-present bitmap（§1.3 L71；Block §2 L35；§6 `test_mask_key_width.py` L170 专设守卫） | **不含行地址**（纯线内字节位图） | RAW `overlap_match`：`(query_mask & entry_mask) != 0`（L72） | 位重叠，非相等 |
| PSQ §3.3 forwarding | `uniform {line PA, BytePresentW=64 bitmap}`（PSQ §0 L20） | 含**完整 line PA**，非哈希 | PSQ forward + VSQ `age_matrix` youngest-select（L172） | 覆盖率判定 `B ⊆ entry.bitmap`（L177），非 one-hot 命中 |

合成点实测唯一：RAW §3.3 P1 L116 `match[i] = need_check[i] ∧ violation_match(S.key, cam[i], S.whole_line) ∧ mask_overlap(S.byte_present, mask_cam[i])`，并显式引 `LQSupport §3.3/§1.3`。

**结论：hash CAM 与 mask CAM 不应合并。** 二者是同一匹配的**两个正交维度**（line 身份 vs 线内字节），不是同一匹配的两次表述；合成规则（`∧` + I16 的 same-uop guard）已经由 Block §0 I16 单点占有并被 ADR §14 G-5 限定到两个 site。把它们做成"单一参数化 CAM"会把两个本质属性混为一谈：`LqPAddrModule` 的 16-bit 哈希别名是**刻意的保守设计**（RAR 只需要近似 line 身份），而 PSQ forwarding 需要 `B ⊆ bitmap` 的**覆盖率语义 + 全 line PA**；一个宽度参数无法同时表达"可别名的哈希"与"必须精确的 line 号 + 子集覆盖"。硬件上还会失去 LQSupport §0 L20 的 det=1 全表扫描纪律与 XS `LqPAddrModule`/`LqMaskModule` 的 parity（§0 L21 明确 "reproduced exactly"）。

---

## 二、合并建议裁决

### M-1 RAR + RAW 合并为单一结构，或上提共享上位契约

**判定：结构合并 → 否决；上位契约 → 已由 LQSupport 实现，无需新建；仅采纳"删除两行逐字 copy"的子项。**

- 实测重复度不支持合并：RAR 201 行 / RAW 234 行，>100 字符且逐字相同的行**只有 2 行**，其中 1 行是 R6 的 variant boilerplate，另一行是 `entry free → slot re-allocatable … FL-2 (LQSupport §1.1/§3)`。共享机制**已经上提**：RAR 有 18 处 `LQSupport` 引用、RAW 13 处，FreeList / `num_w_delay` / match kinds / squash-mark 全在 LQSupport。
- 六处真分叉是硬事实（逐条实测定位）：驱动源（RAR `alloc_and_query` @ LoadUnit s2 / RAW `store_addr_writeback` 三个 fire site，StoreUnit L143、PSQ §3.6、§3.9）；年龄空间（RAR `lq_idx` in **VLQ space**（L21、L77）/ RAW `sq_snap` in **VSQ-id space**（L20、L115））；key 宽度（16 b 哈希 / 24 b + 64 b mask）；`num_w_delay`（RAR 1 / RAW 2，且 RAW L114 有 §20 G-36 same-pass bypass 的独立建模理由）；修复 flavor（RAR 无 CallerIfcCL，经 parent W8 `violation_signal(kind='rar_flush_after')`（L62）/ RAW 有 `nuke_out` + MDP 训练 W7（§3.4））；释放律（`deq_not_block` RAR §3.3 #2 / RAW §3.2 #2）。
- 合并后自包含性：**变差**。两块各自当前可独立测试（§6 分别 13 / 15 个测试）；合一后测试须同时驱动两种年龄空间。
- 新跨块依赖：**增加**。合一结构须同时 import `ld_wb_ptr`（VLQ）与 VSQ `age_matrix`，并把 parent W3/W7/W8 三行的 flavor 分支内移。
- 硬件可构造性：**下降**。XiangShan 即两个结构（Block 头部 Xiangshan reference 行分别列 `LoadQueueRAR.scala`/`LoadQueueRAW.scala`），16-bit 哈希 CAM 与 24-bit+64-bit 双 CAM 的面积/端口形状不同；合一会退化为一个宽 CAM 加多路 mux。
- 代价：重写两文件 + LQSupport + parent 三张路由表，收益仅为省 ~200 行，且这 200 行本就不同。
- **实际采纳的最小方案**：RAR §1.1 L46 与 RAW §1.1 L48 的逐字重复（`diff` 仅差尾指针）改为参数名 + `LQSupport §3.6` 引用，并顺带满足 §3.6 L130 那句"state only their structure-specific pointers"。

### M-2 `LSQv2_MergeBuffer` 并入 `LSQv2_VirtualLoadQueue`

**判定：否决。MB 保留为独立子块，但须修其内部矛盾（见下）。**

这是我本次评审最重要的独立结论，逐条给实测依据：

1. **完成位图的定义权在 MB，且 VLQ 没有等价物。** MB §2 L78 `elem_valid[MaxFlowNum]` 与 §2 L81 的 participation 公式（`vstart ≤ e < min(vl, vl_eff)` ∧ `mask[e]` ∧ 该 uop 的 element range，ADR §20 G-13 的 uop-range 项）是 vector load "何时完成"的唯一定义。VLQ §2 L63–71 的 entry 字段表实测**不含任何 per-element 位图**，只有一个 `dst_initialised` 标志位（L68）。并入即把 VLQ 从"标量+向量共用的年龄序结构"变成要背 `mask[VLEN]`、`old_vd[VLEN]`、`elem_valid[MaxFlowNum]`、`fault_elem`/`has_fault`、`dest_vec_reg`、`seqnum` 的混合体。
2. **`complete_pending` 仲裁槽不可上移。** `VLoadPorts = 1`（Block §2.3）而一条指令最多 8 个 sibling uop（`uopNum_max = 8`，Block §2.1 L172），MB §3.2 #6 需要 L75 `complete_pending`（评估与发射分离，§5 L148 明确 RULED）+ L76 `done`（exactly-once guard）。这套状态排序在 `mb_index` 空间、tie-break 用 `(rob_idx, entry_id)`，与 VLQ 的 `state_deq_ptr` 程序序无共享结构。
3. **首个 fire site 与唯一生产者身份。** MB §1.2 L59–61 是 `create_vec_load`（E4b）、W5 的 VLQ uop 完成 mark、`dst_initialised_set` 三个事件的**唯一 producer**。并入 VLQ 会让 VLQ 自己产生自己的完成 mark —— W5 这条边在 parent §1.2b 路由表里消失，`dst_initialised_set` 变成同块内部赋值，而 Block §3.6 的 `mb_free_count`（父表 L191，dispatch admission 合取项）要退化为 VLQ 内部量再导出。**跨块依赖不减反增。**
4. **硬件可构造性 / parity。** MB L7 的行为参照是 XS `VlMergeBuffer` + Mgu merge stage；Block §2.2 L193/L214 实测 `MergeBufferSize = 16`（floor `≥ uopNum_max = 8`，§2.6 L258）而 `VLQSize = 128/256/512`。两个不同深度的表、两个 FreeList、两个年龄空间（`LQIdW = IdxW(VLQSize)+2` vs `mb_index`）合并成一套，硬件上就是给每个 VLQ entry 加 16 份 VLEN 宽的 exec-context 存储——面积不可接受。
5. **MB 的"数据面被撤销"不等于"结构被撤销"。** MB L10/L12、§2 L77（`data_bytes[VLENB]` STRUCK）、§3.2 #2（assembly STRUCK）确实撤掉了 gather 与 assembly；但撤掉的是**存储 bulk**，留下的是**控制与定义**。MB L7 那句"the main reason the merge buffer is a real structure rather than a counter"针对的正是 per-element 位图，与 gather 数组无关。

**须同时修的 MB 内部矛盾（实测）**：目的寄存器的 partial write 被两个块以第一人称同时声明为自身动作。

- LoadUnit §3.1a #4（L121）："a completing cflow's beat **writes its own elements partially into the renamed destination** (`dest_vec_reg`) … and **the first arrival also initialises** every remaining element from the policy value"；LoadUnit §5 L253："this block feeds bytes via the reverse-bank-map **direct partial write**"。
- MergeBuffer §3.1 #2（L88）："write the byte **into the renamed destination register (`dest_vec_reg`)** … **FIRST-ARRIVAL INITIALISATION** … the uop's first arrival also initialises every remaining element"；MergeBuffer §5 L146："the byte-merge happens **here, on the arrival path**"。

两处文本对同一硬件写驱动器各自主张所有权，且都自称引用了 ADR §20 G-35。这是**实质性冲突**，不是形式重复。**裁决方案（不合并块，只切分工）**：写驱动器归 **LoadUnit**（它是 beat 的产生者、`mb_link` 与 reverse bank map 的持有者，见 LoadUnit L121 与 LRQ §2 `entries[i].mb_link` L94）；MB 从 writer 降为 arrival 的 **observer**——只负责据到达事件置 `elem_valid`、判完成、在首到达触发 `dst_initialised_set`。MB §3.1 #2 的动词从 "write into `dest_vec_reg`" 改为 "observes LoadUnit's partial write of key set K（引用 LoadUnit §3.1a #4）"，MB §5 L146 的 "here" 改为 "at LoadUnit §3.1a #4; this block records the arrival"。同时 Block §5 子块表 **L464 仍称 MB 为 "the gather stage (V7/V15/V16)"**，与 MB L10/L12 的 "stops gathering" 冲突，应改为 "per-uop completion / merge-bitmap stage"。

### M-3 hash CAM + mask CAM + PSQ forwarding 合并为单一参数化 CAM，合成规则收唯一 home

**判定：CAM 合并 → 否决；"合成规则收 home" → 修正后采纳（home 已存在，要做的是补引用与删副本，不是新建）。**

理由见 R8 的 key 空间实测表。补充四条裁决依据：

- 合并后自包含性：**变差**。LQSupport §1.2/§1.3 现在按"两个 consumer 用同一 primitive 的不同 key 宽度"组织，§1.1 的 FreeList 同样被 5 个 consumer 以不同 mode 复用（prealloc 仅 RAW，L38）。参数化 CAM 会把 RAR/RAW 的 mode 差异塞进构造参数，两块 §1.1 反而要各自解释参数——重复不减。
- 新跨块依赖：**增加**。PSQ §3.3 forwarding 要复用同一 CAM 就必须 import `LqMaskModule` 的 64-bit 位图 key 与 `BytePresentW`（Block §2 L35），并 import VSQ `age_matrix` 的 youngest-select—— forwarding 的选择律与 CAM 的匹配律耦合后，PSQ 对 LQSupport 的依赖从"只用 FreeList"升级为"用整个匹配代数"。
- 语义不可统一：PSQ §3.3 需要 `B ⊆ entry.bitmap` 的**子集覆盖**（L177）与 `cbo_blocked` / `data_invalid` / `incomplete` 三分类（L176–179）；`overlap_match` 只给 `(q & e) != 0`（LQSupport L72）。把覆盖判定做成 CAM 参数即把"匹配"与"选路"混在一个可配置单元里，违反 CL 层"一次调用一个语义"的 I5。
- 硬件可构造性：16-bit 哈希（RAR，可别名、刻意保守）与 `paddr[27:6]` 精确 line 位（RAW kind 1）与全 line PA（PSQ）是三档不同的存储与比较宽度；合成一个 CAM 只能按最宽的 PSQ 档建，RAR/RAW 面积各上升，且 LQSupport §0 L21 声称的 XS 逐字 fidelity（`num_w_delay`、match kinds、hash 公式）被破坏。

**修正后的具体方案（三条，均为文本级）**：
1. LQSupport §3.3 标题与清单：把 `overlap_match` 列为第 4 个匹配函数，或将标题限定为 "The three `LqPAddrModule` match kinds (§1.3's `overlap_match` is a fourth)"。
2. PSQ §3.3 L169/L170 的 `key-match` 术语首次出现处改为显式一次代入：`key-match ≡ I16 (line match ∧ bitmap overlap)`，引用 Block §0 I16。
3. 删除 PSQ §0 L20 内与 Block I16 重复的 two-site 清单（保留 PSQ 侧的 forward-CAM 后果描述），合成规则 set-wide 单份留在 Block I16。

### M-4 年龄空间定理 + 五个 frontier 上提为 Block §0 单一框，禁复述，配 grep gate

**判定：修正后采纳。**

- 前提修正：**框已经存在**。Block §0 L51–66 就是"五 frontier + 谓词 + Space"的单框，问题不是缺框，而是 (i) 框内五行自称 "cited, not restated here" 而正文就是定义（R1）；(ii) 框外 PSQ/parent 又各有一份完整表述（R1）；(iii) Lemma 的四份 copy 中三份门定义已漏项（R2）。所以正确动作是"**去重已有框，禁止框外复写**"，而不是再上提一次。
- 具体方案：Block §0 每 frontier 行改为 `id | 一句话摘要 | pointer(PSQ §3.8)`，删 L52–56 的定义正文（约 5.3 KB）；parent §3.4 删 Meaning 列的整句规则（L183–187），只留 published/consumer/`is_not_before(…, block_ref)` 形式；parent L179 / PSQ L262 / LRQ L149 三份 Lemma copy 删除，替换为一句依赖声明。
- grep gate 可行性与代价：低代价、可实现，但**基线必须先修**。实测 Block L65 自报 "~71 uses / ~21 `is_before` / ~37 `is_not_before`"，实测 205/57/99 —— 以自报数为阈值的 gate 上线即误红。建议 gate 规则改为结构式而非计数式：(a) 一个文件内出现 `Definition: … (cited, not restated here)` 的行，若同一行含 `= the oldest VSQ entry` 或 `sta_done ∧` 等定义标志则失败；(b) `Lemma R/V — ring-distance non-alias` 段落全文只允许 1 个 home + Block I19；(c) `no squash source emits a `uop_idx`` 全局 ≤ 2 站。
- 自包含性：**变好**（每块靠 id 引用而非整句，改一处即全体一致）。新跨块依赖：不增加（引用边已存在于文本）。硬件可构造：无关。代价：6 个文件、约 −8 KB，无语义改动。

### M-5 per-uop 形状载体唯一化（port / MB slot / `ls_insts[]`）

**判定：载体级合并 → 否决；字段级去重 → 修正后采纳。**

- 实测三载体粒度与生命周期不同，不能合一：port 是 **per-uop 瞬态**传输（ADR §20 M4 把 shape 放上端口的理由见 Block L397 / VectorLSQ L50）；MB slot 是 **per-uop 长存** latch（完成判定要在任意到达时刻读 `mask/vl/vstart/fof/sext`，MB §2 L71/L73、§3.2 #1）；`ls_insts[]` 是 **per-INSTRUCTION**（VectorLSQ L79 明确 "REPLACES `uops[uop_id]`；`VecUopEntries` bound DELETED"，siblings 共享一行，且 store 侧记录须活过 STA-complete/STD-pending，Block L648/L654）。
- 真正冗余的是同一对 **instruction-level** `vl`/`vstart` 在三处各存全份，而 VectorLSQ L79 自己已写明 "this record is **never read for participation at all**" —— 即 `ls_insts[]` 的 `vl/vstart/eew/nf/vecMode/fof/sext` 在 load 侧无 reader。
- 修正方案：确立"port = 唯一权威源，MB slot = 唯一长存副本"。`ls_insts[]` 只保留 store/flush 路径需要的 `valid, tid, rob_idx, uopNum, vma, vta`；其余七个字段显式标注为"dispatch 写、无 normative reader"，要么删列，要么降级为 debug-only 并加 ADR §20 G-23 clear-at-admission 的例外注记（现有 `debug_paddr` 已是这一模式，VLQ L71）。
- 自包含性：变好（去掉"记录 vs 端口"谁读谁的第二问，正是 Block L776 已登记的 conflation 类缺陷）。新跨块依赖：不增加。硬件可构造：变好（省 `LsInstEntries` 深 × 7 字段）。代价：1 文件字段表 + Block §3.5(a) 一句 + `test_ls_insts_record.py`（VectorLSQ L195）改写。

### M-6 §0 Inherited 从整句抄写改为"决策 id 登记表"+ 工具 gate

**判定：前提不成立，但结论方向修正后采纳。**

- 实测：§0 **不是**彼此抄写的 boilerplate。14 个 §0 的条目集合互不重合（RAR 8 条 vs RAW 8 条零重合）；唯一的逐字 boilerplate 是 variant 行 ×12。因此"从整句抄写改为登记表"这个动作的起点不存在——**现状已经基本是登记表**。
- 未漂移、与 Block §0 权威句未发现冲突（抽查 RAR L17–24 / RAW L17–24 / LQSupport L17–22 均引用 Block/ADR id，未见改写权威语义；LQSupport L21 甚至把自己钉在 "XS §7.6 fidelity … reproduced exactly"）。
- 修正后采纳的两件实事：(1) 把每条目进一步压成 `I## / ADR §x Ry — 本块的一句 delta`，去掉条目里内嵌的 ADR 复述（典型：RAW L21 把 §13 R5 的条件全文重述一遍，而该条件 home 在 PSQ §3.8）；(2) 修 variant 行的 **`§9.2` 死引用**（实测 Block 无 §9.x 子标题、子块止于 §8）。gate：禁止 §0 条目与 Block §0/PSQ §3.8 已知 home 的句子出现 ≥ N 词连续重合。
- 自包含性：变好（条目只声明 delta，不重述权威）。新跨块依赖：引用边变多变深，但这些边已存在。代价：14 文件、低风险。

### M-7 接口"三层各写一次"（签名 home = 子块 §1.1 / 路由 timing home = parent W 表 / 对外契约 home = Block §3）

**判定：采纳该分工，但需修正的前提是——"三处都声称自己是权威"的指控不成立；要改的不是声明，是三处正文与 parent 的一句过度声明。**

- 实测让权语句齐备，分工与现状文本**兼容**：parent §1.1 L26 "All external ports are the Block §3.1 table verbatim … **this section does not restate their signatures**"；Block §3.1 L302 "**PSQ §1.1's row is authoritative for the signature**"；parent W4 L65 "**the callee's own spelling (PSQ §1.1) is authoritative**"；StoreUnit L70 "**adopted verbatim from the callee (PSQ §1.1)**"。
- 需要改的具体句子（3 处，均可定点落笔）：
  1. parent §1.2b L51 "**the table is the home**, this is the index" —— 该句与同段 L65/L91 的 "PSQ §1.1 is authoritative" 并置时语义越界。改为 "the table is the home **for routing and per-row per-cycle bounds, not for signatures**"。这是三层之间唯一真实的裁决缺口。
  2. parent W4 L65 / W24 L91 删去完整 tuple 抄写，只留 `PSQ write_addr (PSQ §1.1) — ONE slot per call, ≤ storeAddrPorts + VStoreAddrPorts calls/cycle`。
  3. Block §3.5(a) L392 保留对外字段清单（这是它的正当 home），删去 L395/L397/L399 三行对字段用途的再解释（解释归 LoadUnit §1.1 / VectorLSQ §1.1）；同时删 Block §3.5(a) 与 LoadUnit §1.1 L61 的 20 字段双写之一，改为 "the §3.5(a) E4a set, verbatim"。
- 附带：`translate_result` 的 57 occurrence 无需处理（实测只有 Block L339 定义响应字段，其余是各消费者的 match 规则，属不同规则）；D-Cache 结构体的"约 4 文件双写"指控不成立（实测 1 处）。
- 自包含性：变好（signature 单点，漂移只能发生一次——这正是 V10/LDU-2/tid 三个历史缺陷的成因，见 R4）。新跨块依赖：不增加。硬件可构造：无关。代价：3 文件、约 −2 KB。

---

## 三、我自己的合并清单

### 3a. R1–R8 之外实测发现、值得合并/删除的重复

| # | 缺陷 | 实测站点 | 处置 |
|---|---|---|---|
| A1 | `cited, not restated` 声明与正文自相矛盾（引用了 home 又把 home 的内容整句重写） | 该短语 **47 次**；典型 8 例：Block §0 L51/52/54/55/56、parent §3.4 L184/185/187 | 不合并内容，改为**删除被引用方的正文**；列为 grep gate 第一批目标（结构式规则，见 M-4） |
| A2 | `boundary_rob_idx` 解释模板句（"no squash source emits a `uop_idx` …"） | **10 文件 / 19–20 次逐字**（R3 低估为 6 文件） | 收 parent §3.2 + LQSupport §3.6 两站，各块 §1.1 只留参数名 |
| A3 | Block §0 L65 的谓词用量**自报数错误** | 自报 ~71/~21/~37；实测 **205/57/99**（13 文件）。同句断言 "defined nowhere else" | 删除具体数字（改定性），或在 gate 里以实测脚本生成为准；否则该 home 的可验证性为假 |
| A4 | §0 variant 行引用不存在的 **§9.2** | **12 文件**逐字相同（md5 `73fa097d…`）且均为死引用 | 改指 Block §0 Variant statement + Block §9；这条不属于重复而属于"重复放大了死引用" |
| A5 | Block §8 L693–697 声明 5 个 v1 文件 **deleted**，文件仍在（380,030 bytes），且被 v2 文本当 "v1 reference" 活引用 6 处 | L7/L288 (LoadUnit)、L7 (StoreUnit)、L197 (VLQ)、L295 (parent)、L173 (RAW) | 见 R7/M-7：二选一（删文件 + 改引用，或改声明为 historical non-normative） |
| A6 | Block §5 子块表 L464 称 MB 为 "**the gather stage**"，与 MB L10/L12 "stops gathering" 冲突 | 2 站 | 改 Block L464 |
| A7 | "frontier 计数是 FIVE" 的**重复管理句**写进正文（parent L175 还加一句"谁找到 four 谁手里是 stale copy"） | 4 文件（Block/parent/PSQ/VSQ）各一次 | 只留 Block §0 L51 一次；parent L175 的"stale copy"警告句删（它是对历史重复的运行时补丁，去重后无意义） |
| A8 | MB 与 LoadUnit 对 `dest_vec_reg` partial write 的双重第一人称所有权 | MB §3.1 #2 L88 + §5 L146 vs LoadUnit §3.1a #4 L121 + §5 L253 | **实质性冲突**，按 M-2 方案切分工 |
| A9 | LQSupport §3.6 L130 的 scope 条款（"state only their structure-specific pointers"）与被点名文件 §1.1 的整句重写互相违反 | RAR L46 / RAW L48（两者互为逐字 copy） | 按 M-1 最小方案处理 |
| A10 | `g-frag1` 的 NORMATIVE HOME 表述在 RAR L193 与 RAW L215 各写一遍（内容一致、均指 Block §2.1） | 2 站 | 保留（二者均让权到 Block §2.1，不构成冲突），仅压缩为一句引用 |

### 3b. 明确"看似重复但不该合并"的反例

| 反例 | 为什么看似重复 | 为什么不该合并 |
|---|---|---|
| 跨块同名 test 文件（21 名 / 50 occurrence，最大 `test_mark_drain.py` ×5 块） | 文件名相同 | 各块 §6 表头已声明独立目录 `pymtl3/o3-block-tests/LSQv2_<Block>/`（实测，如 RAR L150），同名是**不同文件**。合并会摧毁 I8 的 per-block red-before-green 归属，并让"哪块实现该义务"重新变成隐式。只需加块前缀命名约定 |
| RAR §3.3 L101 与 RAW §3.2 L102 的 "logically dead at its release's mark" | 句子近似，同一 ADR §20 G-42 | 两行各自接**不同的 free 律**（RAR `deq_not_block` / RAW §3.2 #2），这正是 LQSupport §3.6 L136 规定的"structure-specific pointer"。合并等于把 home 允许保留的那一半也删掉 |
| `LqPAddrModule` vs `LqMaskModule` | 同一文件相邻两节、同为 CAM、同带 write/read | key 空间正交（line 身份 vs 线内字节，R8 实测表）；合成已由 Block I16 单点占有 |
| `execute_vec_load` 与 `execute_vec_store` 的 shape 字段清单 | 两个 port 的字段列表 18/20 重合 | store 侧无 `old_vd`/`mb_index`、有 `vs_value` 路径差异（VectorLSQ L51、L575）；合并 port 即违反 I5"每接口每周期 ≤1 调用"与 VLoadPorts/VStorePorts 的独立 pacing |
| `ls_insts[]` 记录 vs MB slot vs port 的 shape 组 | 同一批 `(vecMode,eew,nf,vl,vstart,…)` 出现三次 | 粒度（per-instruction / per-uop / 瞬态）与生命周期不同（M-5 实测）。载体合并会把 per-instruction 与 per-uop 重新混同——正是 VectorLSQ L79 记录的一次已修复缺陷（Block L776 登记的 conflation 家族） |
| 各子块 §4.1 "Intra-pass order (det=1)" 与 Block §9 Ordering 行 | 都在讲 pass 内顺序 | per-block 的步序含本块独有项（如 StoreUnit L229 的 kill filter → tlbi_inv → STA s1 三步序）。上提即破坏自包含性：实现者需读两份才能定序 |
| 各子块 §5 "Out of scope" 的相似句 | 句式雷同、内容互指 | 这些是**边界契约**（negative home）。删掉任一份，该块的"我不做什么"就消失，另一块可能把它当自己的责任重复实现 |

---

## 四、总体判断

1. 这套规范在重复维度上**以形式性为主、实质性为辅**：>100 字符的跨文件逐字重复全集合只有 2 行（其中 1 行是 12 文件的 variant boilerplate），不存在成规模的复制粘贴；但同一规则被独立重写成多份散文（frontier 三份表述相似度 0.07–0.29、长度差 2–3 倍），因而**不可机械 diff**，这是它比逐字复制更危险的形式。
2. 已实测坐实的**实质性冲突 6 处**：R2 的三份 Lemma copy 丢了 `live = not-marked ∧ allocated` 门定义并保留了被 §20 G-21 撤销的 residual class (b)；R7/M-2 的 Block §8 "deleted" 声明与 380 KB 存活文件 + 6 处活引用互相矛盾；Block §5 L464 "gather stage" 与 MB "stops gathering" 矛盾；A8 MB/LoadUnit 对 `dest_vec_reg` 写驱动的双重第一人称；A9 LQSupport §3.6 scope 条款被 RAR/RAW 整句重写违反；A3 Block §0 自报谓词用量与实测差约 3 倍。
3. **应合并的结构性冗余 6 处**：frontier 定义（R1/M-4）、Lemma copy（R2/M-4）、squash 边界模板句（R3/A2）、接口签名正文重写（R4/M-7）、ADR 追溯表与 Block §8（R7）、dest-write 归属（M-2/A8）。
4. **应否决的合并 3 处**：RAR+RAW 结构合一（M-1）、MB 并入 VLQ（M-2）、三 CAM 合一（M-3）——三者都会**增加**跨块依赖、**降低**自包含性并破坏 XS parity / 硬件可构造性。
5. 三条指控经实测**不成立**：R6（§0 为彼此抄写的 boilerplate）、R3 的"home 被 RAR/RAW 无视"、M-7 的"三层都声称自己是权威"；另有 R4 的 D-Cache 结构体 4 文件、R4 的 `translate_result` 双写、R5 的 12 文件/63 行与 58/199 测试名，实测均偏高或不适用。
6. 根因单一且可修：规范用**引用文本**表达去重意图（47 次 "cited, not restated"），但缺少可执行的 gate，导致"引用了 home 又重写了 home"成为常态且无人拦截。任何不配 gate 的合并，半年后都会回到现状。
