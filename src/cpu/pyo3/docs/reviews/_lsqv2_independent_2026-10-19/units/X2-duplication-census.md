# X2 — LSQv2 规范集跨文件重复规范与冗余功能盘点（独立评审单元）

评审对象目录（绝对路径）：`/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/`
覆盖文件（15 个，共 2,174,620 B）：`LSQv2_Block_Spec.md`（405 KB）、`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`（242 KB）、`LSQv2_LSQParentCL_SubBlock_Spec.md`（197 KB）、`LSQv2_VirtualStoreQueue_SubBlock_Spec.md`（162 KB）、`LSQv2_LoadUnit_SubBlock_Spec.md`（149 KB）、`LSQv2_MergeBuffer_SubBlock_Spec.md`（147 KB）、`LSQv2_StoreUnit_SubBlock_Spec.md`（146 KB）、`LSQv2_LoadQueueReplay_SubBlock_Spec.md`（144 KB）、`LSQv2_VectorLSQ_SubBlock_Spec.md`（115 KB）、`LSQv2_TestbenchInjection_Spec.md`（103 KB）、`LSQv2_StoreSetCL_SubBlock_Spec.md`（105 KB）、`LSQv2_LoadQueueRAW_SubBlock_Spec.md`（89 KB）、`LSQv2_VirtualLoadQueue_SubBlock_Spec.md`（71 KB）、`LSQv2_LoadQueueRAR_SubBlock_Spec.md`（60 KB）、`LSQv2_LQSupport_SubBlock_Spec.md`（39 KB）。

表内文件名简写：BLK = `LSQv2_Block_Spec.md`；PAR = `LSQv2_LSQParentCL_SubBlock_Spec.md`；PSQ = `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`；VSQ = `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`；VLQ = `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`；LRQ = `LSQv2_LoadQueueReplay_SubBlock_Spec.md`；LDU = `LSQv2_LoadUnit_SubBlock_Spec.md`；STU = `LSQv2_StoreUnit_SubBlock_Spec.md`；MB = `LSQv2_MergeBuffer_SubBlock_Spec.md`；VLS = `LSQv2_VectorLSQ_SubBlock_Spec.md`；RAR = `LSQv2_LoadQueueRAR_SubBlock_Spec.md`；RAW = `LSQv2_LoadQueueRAW_SubBlock_Spec.md`；LQS = `LSQv2_LQSupport_SubBlock_Spec.md`；SSC = `LSQv2_StoreSetCL_SubBlock_Spec.md`；TB = `LSQv2_TestbenchInjection_Spec.md`。

---

## 方法与覆盖率

**未做的事**（独立性硬约束）：未打开 `docs/reviews/` 下任何文件；未读 `status.md` / `session_log.md` / `docs/superpowers/plans/**`；未读 `pymtl3/`；未修改任何规范文件。全部判断只基于 15 个交付文本本身。

### 1. 索引（100% 覆盖）
`grep -n '^#' LSQv2_*.md` 建立全 15 文件的标题地图：每文件 9 个 `##` 节（BLK 为 10 个），共 136 个 `##` 节、约 270 个 `###` 子节。BLK 各节行数范围实测：§0 28–94、§1 95–121、§2 122–277、§3 278–446、§4 447–473、§5 474–526、§6 527–595、§7 596–688、§8 689–836、§9 837–end。子块文件节结构完全同构（§0 Inherited Frozen Decisions / §1 Interfaces / §2 State / §3 Functionalities / §4 Timing / §5 Simplifications / §6 Test Obligations / §7 v1 Delta / §8 Open Items），这本身就是"结构级重复"的前提条件（见 F-27/F-28）。

### 2. 命中（机器化检索式，全部可复现）
| 检索式 | 结论规模 |
|---|---|
| (a) 跨文件 `##` 整节规范化 SHA 比对 | **0 处**整节完全复制 → 重复全部发生在句子/行/小节粒度 |
| (b) ≥45 字符整行跨文件逐字比对 | 11 组（最高：12 文件的 Variant boilerplate、9 处表头、6 处 `port/caller/payload/bound/semantics` 表头、5 处 I5/I6 句） |
| (c) ≥14 词句子跨文件逐字比对 | **18 组**（Lemma R、Lemma V、Status、Residual classes、Ruled resolution、squash_cancel 段 ×4、logically-dead 段 ×2、st_data_ready_vec 段、youngest_seqnum 段、check-complete 段、masked-off 段、g-12 tombstone 段 ×2） |
| (d) 10-word 共享 n-gram（合并成极大 run） | 1593 gram → 1053 run；Top 45 已人工判定（VecLSQUop 字段簇 5–6 文件、squash 边界句 4 文件、safe-distance 句 4 文件） |
| (e) 跨文件长行 Jaccard ≥ 0.72（近似复写） | 10 对，全部读原文核对（PAR:179↔PSQ:262 sim .93、RAR:46↔RAW:48 sim 1.00、RAR:104↔RAW:105 sim .81、RAR:101↔RAW:102 sim .81、BLK:302↔PAR:91 sim .80、PAR:179↔LRQ:149 sim .76、BLK:756↔VSQ:291 sim .72、RAR:194↔RAW:216 sim .79 等） |
| (f) 同文件内 Jaccard ≥ 0.62 | 9 对（BLK:327↔674、MB:77↔189、SSC:203↔218 sim **.95**、SSC:205↔220） |
| (g) 参数名 = 数值 复写扫描（37 个 Block §2 参数） | 200+ 命中站点；`DTLBPorts=7` 23 行/4 文件、`VSQSize=128` 13 行/3 文件、`ORBSize` 12+8+3 行、`FlowIssueRate=1` 19 行/9 文件、`VecUopEntries=8` 7 行/2 文件 |
| (h) 端口签名/payload 正则站点计数（28 类探针） | `execute_vec_load` 全签名 6 行/4 文件；`VecLSQUop` 形状组 21 行/6 文件；`write_addr` 10 行/2 文件；`mark_store_addr_ready` 11 行/4 文件；`violation()` 12 行/3 文件 |
| (i) 测试文件名跨文件计数 | 199 个 distinct `test_*.py`，其中 **58 个被 >1 文件命名**；`test_frontiers.py` 16 处/4 文件、`test_mark_drain.py` 6 文件、`test_credit_owner.py` 10 处/4 文件 |
| (j) 专题门槛句/动作短语计数 | `cited, not restated` 43 行/10 文件（集合的自我约束宣言）；`no local constants` 7 行/7 文件；`is_before` 40 行/7 文件；`safe distance` 21 行/8 文件；`UnalignQueue` 63 行/12 文件；`barrier_processed` 61 行/6 文件；`(W1)` 10 行/7 文件 |

### 3. 定点验证（Read，每处 ≤40 行）
实际读过的区段（约 26 段）：BLK §0 44–94、§2 122–282、§3 281–345、§3.5 381–420、§6.1–6.4a 534–595、§7 596–690、§8 689–720/820–850、§5 478–505；PAR §1 24–60、§3.2 131–167、§3.4 171–197；PSQ §1.1 39–52、§2 25–36、§3.3 165–184、§3.8–3.9 258–290；VSQ §0 22–34、§3.6 203–216；VLQ §0 22–32、§2 57–80；LRQ §0 20–28、§2 81–107、§3.2 132–158、§3.5 159–175；LDU §2 96–114、§3.1a 116–124、§3.3–3.5 141–183、§3.6 184–195、§3.9 206–218；STU §0 18–27、§3.1a 123–137、§3.2 137–156、§3.3–3.4 156–177、§3.6–3.7 183–210、§7/§8 302–317；MB §0 14–30、§1.1–1.2 45–63、§2 64–101、§7 189；VLS §0 20–32、§2 75–104、§3.4 127–140；RAR §2 66–124、§4 124–150、§6 150–170、§5 138–148；RAW §2 71–140、§6 151–167；LQS §1.2–1.3 55–74、§3 92–138；SSC §7/§7.1 207–227；TB §2 47–58、§3 59–126、§4 126–146。

### 4. 未覆盖 / 低置信区（供总报告标注可信区间）
- **未逐行通读**：15 个文件 §5 Simplifications（仅 RAR/RAW/PSQ/STU/LDU/VLS 抽样）、§8 Open Items（仅按 flag id grep）、BLK §1 Scope、BLK §4 Sub-block Map（仅按行引用核对）、LQS §1.1 FreeList 全部方法行。
- **未做的比对**：15 个 LSQv2 文件之外的 v1 规范**内容级**比对（只核对了存在性、第 3 行 SUPERSEDED 横幅与 BLK §8 处置表）；`DTLBProbeCL_SubBlock_Spec.md`（v1 保留件）与 BLK §3.3/E2 的字段级重复比对。
- **近似重复检测的固有盲区**：Jaccard/n-gram 对"改写句式但语义等价"的复写（例如 §3 正文与 §6 测试义务之间的转述）敏感度低；对表格单元（payload 字段列表）已单独用正则探针弥补，但对纯散文的同义复写可能仍有遗漏。
- **§6 与 §3 的关系**（任务指定的疑点之一）经检测结论为：**未发现 §6 对 §3 的逐句复述**（同文件内近似重复对为 0，除 MB/SSC 两例）；真实问题在于**跨块的测试义务同名重复**（见 F-25）。

---

## 重复/冗余总表

类型图例：**完全重复** = 逐字/近逐字多副本；**漂移** = 副本之间已出现不一致或引用已失效；**分层可接受** = 上位规范 + 子块 delta，但需交叉引用；**同名不同义** = 同一词/端口名在不同文件指不同对象。

| # | 主题 | 类型 | 各处位置（全部站点） | 危害 | 建议唯一规范来源 | 应删/应改为交叉引用 |
|---|---|---|---|---|---|---|
| F-01 | `create_vec_load` 的 `data` 到底是数据通道还是纯信号 | **漂移（Blocker）** | BLK §3.5(b):413（"`data` is `VLEN` bits"，标题即 "the `vldout` **writeback channel**"）；BLK §3.1:309；BLK §4 row 14:464（"the **gather stage**"）；BLK §0:63（"Per-load-uop **gather** record"）；BLK §3.5(a):388（"gather/scatter transport"）；MB §0:27；MB §2:77（`data_bytes[VLENB]` **STRUCK**）；MB §1.2:59（"the completion **SIGNAL**, not the data path"）；MB §3.2 #3:96；MB §7:189；LDU §3.1a #4:121；PAR W15:77（第三次列签名） | 按 BLK 实现要在 MB 里存 VLEN 数据并由 `create_vec_load` 搬数据；按 MB §2 实现则 MB 无任何数据数组。两者是不同硬件 | BLK §3.5(b) 拥有端口签名；MB §3.2 拥有发射条件；LDU §3.1a #4 拥有数据通路 | BLK §0:63 / §4:464 / §3.5(a):388 的 "gather" 措辞；PAR W15:77 的签名重列；MB 侧需明确 `data` 字段是删除还是降级为可选 |
| F-02 | 五个 VSQ-id ordering frontier 的定义 | 完全重复 + 声明自相矛盾 | BLK §0:51（自称"Definitions: PSQ §3.8 (cited, not restated here)"）却随后 §0:52、53、54、55、56 逐条复述五个定义；PSQ §3.8:260、266、267、268、269（home）；PAR §3.4:183、184、185、186、187（消费侧再带一次条件式）；BLK §0 I17:88、I18:89；LRQ §3.2:136–143、§3.2a:120–127；VSQ §0:22、§3.2:110/122 | 同一前缀指针条件有 3 份规范文本；`sta_done` / SETTLED 例外一旦改一处即三份分歧 | PSQ §3.8 | BLK §0:52–56 收缩为名字 + 指针；PAR §3.4 表格只留 consumer/carrier，删条件复述（该表 187 行已示范"cited, not restated"） |
| F-03 | Lemma R / Lemma V / ring-distance non-alias 证明全文 | 完全重复 | PAR §3.4:179（含 Lemma R、Lemma V、Status、Residual classes、Ruled resolution 五段）；PSQ §3.8:262（同五段，sim .93）；LRQ §3.2:149（同标题与主体，sim .76）；VSQ §8 `[ring-distance-sizing]`（三处均自称"residual 的 register"）；VSQ §3.3b:160–188（no-alias 环距边界，第四份表述） | 约 12 KB 证明文本三份复制；三处各自只改了主语（"The five frontiers' / This section's / This structure's"） | VSQ §8（或上提 BLK §0 一个定理框） | PAR:179、PSQ:262、LRQ:149 保留一句"依赖 VSQ §8 的 Lemma R/V" |
| F-04 | 共享 squash-mark 规则（`entries[i].rob_idx ≥ boundary_rob_idx` / `>`） | 完全重复（7 站点，违反 home 宣言） | LQS §3.6:128–136（**自称 the home**，且 :130 明写"RAR §0/§1.1 和 RAW §0/§1.1 引用本节、只写结构特有半边"）；RAR §0:31、§1.1:46、§3.3 #2:104、§7:167；RAW §0:33、§1.1:48、§3.2 #2:105、§7:166；PAR §3.2:140 与表行 156；BLK §6.6:588 | home 文件之外的 4×2 副本；`≥`/`>` 或边界语义若调整只可能改到部分副本 → 四份实现分歧 | LQS §3.6（规则本体）+ PAR §3.2（fan-out 契约） | RAR/RAW 的 §0/§1.1/§3.x/§7 四处复述各删为指针；PAR §3.2 的 bullet(137–145) 与 table(151–163) 二选一（见 F-30） |
| F-05 | `squash_cancel`/`squash`/`redirect_clean` payload 的 instruction-range boilerplate 整句 | 完全重复（sim 1.00） | RAR §1.1:46；RAW §1.1:48；MB §1.1:53；PSQ §1.1:47；VLS §1.1:52；TB §3:105 | 六份同一句话；字段改名（如 `boundary_rob_idx`）要改 6 处 | BLK §3.1 `ic_squash` 行（:305）+ PAR §3.2 | 各子块 §1.1 payload 单元格改为 "Block §3.1 `ic_squash` 的 range 参数（§20 G-38）"，仅保留自己的端口名与顺序号 |
| F-06 | `execute_vec_load` / `execute_vec_store` 全 20 字段签名 | 完全重复 + **已发生漂移的自证** | BLK §3.5(a):392/393（home）；LDU §0:18、§1.1:61；VLS §1.1:50/51（:50 明文承认"this row previously showed the **8-field operand subset** only, which is the divergence review LDU-2/V10 flagged"）；STU §0:18、§1.1:56；PAR W2:62；TB §3:68 | 同一签名 6 份；历史上已出现过少抄 12 个字段的真实漂移 | BLK §3.5(a) | 子块只保留端口名 + bound + "payload 见 Block §3.5(a) 第 (x) 行"，删字段列表（TB §3:68 例外可保留"stub 必须提供 distinct `uop_idx`"这一义务，但不重列字段） |
| F-07 | `LoadToDCacheReq` / `StoreToDCacheReq` / `LoadDCacheResp` 字段清单 | 完全重复 | BLK §3.1:312、313、308（home）；LDU §1.2:74；TB §4:135；PAR W10:72、W11:73 | E3/E5/G-41 每次字段增删要同步 5–6 处（`cflow_hint` 就是本轮新加，已到处补写） | BLK §3.1 | LDU:74 / TB:135 / PAR:72–73 删字段列表，保留"字段与语义以 Block §3.1 为准" |
| F-08 | `write_data` / `write_addr` callee 签名与三臂选择规则 | 完全重复 + 漂移证据 | BLK §3.1:302、301（两处自称"PSQ §1.1's row is authoritative"）；PAR W24:91（sim .80）、W4 区:87；PSQ §1.1:44、43（home）；STU §3.2 #1a:142（明文承认"the callee's declared arity verbatim (PSQ §1.1, authoritative…) **this line had dropped the `tid`**"） | Block 一边声明权威在 PSQ，一边自己把整条签名重抄；STU 的漏 `tid` 是这类复写造成的实际缺陷实例 | PSQ §1.1 | BLK §3.1:301/302 与 PAR W24:91 的 payload 段收缩为引用；STU:142 保留"逐字采纳 callee arity"的声明即可 |
| F-09 | `translate_result` 八字段与 `tlb_hint`/`epoch` 语义 | 完全重复 | BLK §2.1:157（M5 注内第三次列全字段）、§3.1:300（home census row）、§3.3:339（第四次列六/八字段并说"current eight-field form is §3.1's census row"）；STU §1.0:38；TB §4:132；PAR §1.2a:42 | 同一 BLK 文件内 3 份字段清单，且 339 行边引用边复述 | BLK §3.1:300 | BLK §2.1:157、§3.3:339 中的字段枚举删去，只留 §3.1 行号；STU/TB 只留"八字段见 Block §3.1" |
| F-10 | element participation 三项窗口公式 | 完全重复 + 同文件自相矛盾 | LDU §3.1a #1:118（home）；MB §2:81（自称 "Participation (**normative**)"）；MB §3.2 #1:94（同一式第三次）；STU §3.1a:125（散文重述三项，含 `[uop_idx·(VLEN/SEW), (uop_idx+1)·(VLEN/SEW))`）而 STU §3.2:139 却说 "Participation formula (**cited, not restated**). LoadUnit §3.1a #1 defines…"；BLK §6.4:569、§7:709（引用式，正确） | 同一公式 4 文件 5 处；STU 内部两个小节互相否定 | LDU §3.1a #1 | MB:81/94、STU:125 的公式体删为引用；若要 MB 自足，则改为把公式上提到 BLK §0 I15 附近 |
| F-11 | 年龄键派生：`m = n+2`、`e = 2`、safe distance `2^(m−1)`、符号相减谓词 | 完全重复（8 文件 21 处） | BLK §0:65（自称"the set's ONLY definition；~71 uses set-wide"）、:66、:90；BLK §2:131（LQIdW）、:134（VSQIdW）；VSQ §1:32（再推 `n=7, m=9`）；VLQ §1:29（再推 `LQIdW = IdxW(VLQSize)+2` 及其 trigger 理由）；LRQ §0:26（同一 bullet 先写 "Cited, not redefined"，随后给出 `m = n + 2`、`2^(m−1)`）+ §3.2:145；RAR §2:75、§3.4:115、§7:184；RAW §0:25、§3.3:115；PSQ §3.8:262；PAR §3.4:179 | 键宽与"安全距离"是正确性Adjacent 常量，多副本极易出现 `+1/+2`、`2·Size` 与 `2^(m−1)` 混写（BLK:131 已自述该混写曾发生："the `2·VLQSize` form holds only when…"） | BLK §0 谓词行 + BLK §2 宽度行（两处，各司其职） | 子块的推导复述（VSQ:32、VLQ:29、LRQ:26/145）只留"键宽见 Block §2 的 VSQIdW/LQIdW 行，谓词见 Block §0" |
| F-12 | §2 自称唯一常量来源 vs 子块 §0 数值复写 | 分层可接受但违例 | 规则：BLK §2:124"no `LSQv2_*` spec may define a local capacity/width constant"；复写站点：LQS §0:18、RAR §0:27、RAW §0:29、LRQ §0:24（`LRQSize = 120` / 24）、PSQ §0:29（`PSQSize=64/16`、`ORBSize=16/8`）、VSQ §0:25（`VSQSize=128/32`）、VLQ §0:18、VLS §0:20（`MaxFlowNum = VLEN/8`）、STU §0:27（端口值）、LDU §0:30；另有 §1 前的宽度重列：PSQ §1:35（`BytePresentW = 64` 等）、VSQ §1:32 | 7 个文件的同一条 bullet **同时**写 "no local constants" 和具体数值；§2.2 改值即产生 N 份过期 | BLK §2.1/§2.2/§2.3 表格 | 子块 §0 保留"本块尺寸行 = Block §2.2 的 X 行"，删除数字；数字留在 §2 表 |
| F-13 | BLK §2.6 与 §2.2/§2.4 对同一约束（`ORBSize` / `PSQCredits` / bundle bound）反复重述 | 完全重复（同文件内） | `ORBSize = PSQSize/4` 及 §20 G-46 `/2` 例外：BLK §2.2:190、§2.2 tier:210、§2.4:246（两次）、§2.6:254、:255、:259、:260（两次）、§7:663、§8:731、§8:809；PSQ §0:29、§8:394；PAR §8:295/§8:304 | 单一等式在同一文件写 9 次，且每条都带一段"旧读法被推翻"的论证；任何再调整需改 9 处 | BLK §2.6（约束本体）+ §2.2 表（数值） | §2.2:190 与 §2.2:210 的理由段合并；§2.6:260 与 :254 合并（两条 bullet 现在逐点重述彼此的同一结论） |
| F-14 | RAR 与 RAW 两姊妹块的结构性重复 | 完全重复（多处逐字） | §1.1 表头逐字：RAR:41 / RAW:43 / LRQ:39 / PSQ:39 / VLQ:33 / VSQ:36（6 文件同一行）；`squash_cancel` 行 sim 1.00（:46/:48）；logically-dead 段 sim .81（:101/:102）；squash-mark 行 sim .81（:104/:105）；FL-2 timing 行逐字（RAR §4:132 / RAW §4:134）；`revoke` 行近逐字（RAR §1.1:45 / RAW §1.1:47）；`g-12` tombstone 行 sim .79（RAR §7:194 / RAW §7:216）；§7 grill 引言逐字（RAR:188 / RAW:211）；FreeList 实例化说明（LQS §1.1:26 + RAR §2:78 + RAW §2:84） | 两块结构 60–70% 同构（FreeList + LqPAddrModule + 延迟写可见 + 共享 mark + Nack→LRQ cause + s2/s3 查询），维护成本翻倍且漂移面大（见 F-04） | 见 M-1 合并方案 | 公共行（表头、mark 段、FL-2 行、revoke 行、tombstone）上提一次 |
| F-15 | 三处 CAM 原语 + 三处匹配合成规则 | 重叠应合并（非逐字重复） | LQS §1.2:55–65 `LqPAddrModule`（partial-PA hash，RAR 16 bit / RAW 24 bit，§3.1:94–102、§3.2:104–106）；LQS §1.3:67–72 `LqMaskModule`（:71 直接写 "write/read — **as 1.2**"）；PSQ §3.3:167–172 的 `key-match`（line + `BytePresentW` bitmap overlap）——同一 primitive 的第三次实例化；BLK §0 I16:87（统一匹配规则 home，"two sites"）；复述点：RAW §3.3 P1:116、LDU §3.3 #2:148、RAR §3.1:91/§3.2:97/§3.4:113、PSQ §0:20 | 同一"line-match ∧ bitmap-overlap ∧ different-uop"逻辑在 5 处各写一遍；CAM 原语 API 在 2 处（其中一处写 "as 1.2"） | LQS（参数化 CAM primitive）+ BLK §0 I16（匹配合成） | PSQ §3.3 与 RAW §3.3 P1 的匹配式改为引用 I16 + LQS §3.3 |
| F-16 | per-uop / per-instruction 形状与身份在 5 个结构里各存副本 | 冗余（同一信息多处） | VLS §2:79 `ls_insts[rob_idx]`（`vecMode, sew, eew, nf, fof, sext, vl, vstart, vma, vta, uopNum`）；MB §1.1:49 `alloc_slot` payload + MB §2:71 slot 字段（`nsLsElem, eew, vma, vta, vl, vstart, fof, sext, entry_id`）；`execute_vec_load/store` 形状组 `(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)`（F-06 六处）；LRQ §2:90 `entries[i].uop`（`rob_idx, uop_idx, lq_idx, sq_snap,…`）；VLQ §2:65/66（`rob_idx`, `isvec`）；LDU §2:102/104/110（`lrq_entry_id`、`state_coalesce[uop_id]`） | 同一 CSR 快照三份载体（record / port / MB slot），ADR §20 M4 已把"record 在 accept 即释放"定为规则，MB 仍在 `alloc_slot`（dispatch 时刻）再存一份 | VLS §2（per-instruction）+ MB §2（per-uop，仅保留完成所需字段） | 明确"形状只有一份"：删 MB §2:71 中与 `ls_insts` 重复的 `sew/vma/vta/fof/sext`，或在 BLK §3.5(a) 说明它们为何必须双份 |
| F-17 | MB 与 VLQ 的 per-uop 完成记账重复 | 重叠应合并 | VLQ §2:67 `committed`（由 `mark_committed` 置位）、:68 `dst_initialised`（由 **MB** 置位）、:72/73 `state_enq_ptr`/`state_deq_ptr`；MB §2:78 `elem_valid`、:76 `done`、:75 `complete_pending`；MB §1.2:60（MB→VLQ 完成 mark）、:61（MB→VLQ `dst_initialised_set`）、:62（`mb_free_count` 进 admission） | 一个 load uop 的"完成/首写/退休"状态分布在两个块且互相回写（MB 直接置 VLQ 位），职责边界比 v1 更糊 | 见 M-2 合并方案 | 至少把 `dst_initialised` 归 MB、`committed` 归 VLQ，并把两个 per-uop 记录合并为一条 |
| F-18 | fence / VSQ-only placeholder 的"six companions" | 完全重复 | VSQ §3.6:203–214（home，六条逐条）；BLK §6.5:584（整段复述，含"six companions"）；BLK §0:88/89（I17/I18 的 barrier clause）、§2:192（NSQ 行）、§3.1:291（`barrier` 字段行）、§6.2:545、§6.3:559、§8:? ；PSQ §0:26（"VSQ-only placeholders — no PSQ slot, no credit, never ORB"）；PAR §3.1:123、§3.2:144；TB §3:93；LDU §3.9:212 | `barrier_processed` 61 行/6 文件；同一条"不占 PSQ/credit"在 4 个文件各写一次 | VSQ §3.6 | PSQ:26、TB:93、PAR:123/144 改为指针（保留各自的"对 PSQ/父路由意味着什么"一句） |
| F-19 | AMO-DRAIN 无死锁论证（`sq_snap` pre-own-reserve ⇒ 窗口天然排除自身） | 完全重复（三份论证） | BLK §6.3:556、557、558、559、560（完整论证 + pair_vsq_ref 说明）；BLK §0:50（`sq_snap` 行同样给出"waits only for strictly-older stores"的理由）；LDU §3.9:209、210、211、212（同一论证的 (a)/(b) 两支再写一遍）；BLK §8:707（R1 行再次映射） | 正确性论证三份复制；`pair_vsq_ref`/I16 的适用范围同时写在 BLK §0:87、BLK §6.3:560、LDU §3.9:212、RAW §3.3:121 | BLK §6.3（home） | LDU §3.9:210/211 的 (a)(b) 论证收缩为引用 BLK §6.3 |
| F-20 | 零参与 uop "vacuous completion" 规则 | 完全重复（8 文件 16 处） | BLK §6.4a:578、§8:709、§7? 718；VLS §2:94（R2 §15）；LDU §3.1a #1:118；STU §T:9、§3.1a:127、§3.3 #6:163；MB §3.2 #1:94、§7:219；VSQ §3.2:110、122；VLQ §1.1:36、§3.2:92、§6:188；PSQ §3.8:271（`psLsElem = 0` 读法）；TB §0:18 | 同一 ADR §15 R2 / §20 G-12 裁决在 8 个块各写一段，且各自附带 credit 释放时机 | BLK §0（裁决行）+ STU §3.1a（store 半边）/ LDU §3.1a（load 半边） | 其余 5 处改为指针 + 一行"对本块的可观察影响" |
| F-21 | 跨线标量 store = 两个普通 cflow；UnalignQueue 删除 | 完全重复（10 文件 42 处 + 12 文件 63 行提及） | BLK §0:64、§0:97、§1:115、§2.1:155、§2.1:157、§3.4:343、§4:462、§6.2:545、§6.4?:658、§7:642/720/759/784；STU §T:9、§0:21、§1.0:49、§3.6:186、187、190、192、§4:221?、§5:233、§6:246/249、§7:268/269/284/302/317、§8:315；PSQ §0:9/21、§2:137、§5:311、§6:339、§7:396；TB §0:21/23、§3:84、§4:136、§6:163/179/184；PAR §1.2b:73、§5:271；LDU §0:23、§3.6:187；RAR §0:19、§7:181；RAW §7:203；MB §7:246；VLS §0:19；SSC §5:172 | 集合内被复写次数最多的单条规则；STU 一个文件内写 10 次 | BLK §0:64（裁决）+ STU §3.6（实现机制） | 其余全部改指针；尤其 PSQ/TB/RAR/RAW/MB 中的机制性复述可删 |
| F-22 | 标量 store `nsLsElem = 2` 的 admission 预扣/STA 释放 | 完全重复（7 文件 22 处） | BLK §0:72（I1）、§0?34、§2.6:254、:255、§6.2:545、§7:618、§7:659；STU §0:19、§3.1:115、§3.2:142、§6:246；VSQ §0:20、§3.1:100、§5:263、§7:287；PAR §3.1:122、§3.6:217；PSQ §0:18、§7:359；TB §3:83、§6:179；VLS §0:19 | credit 等式两侧都在写；BLK 内部 §2.6 的 254/255 与 §7 的 618/659 已互指 | BLK §2.6 + PSQ §3.0（credit accounting） | STU/VSQ/TB 的数值复述改引用 |
| F-23 | 子块 §0 直接拷贝 BLK §0 整句 | 完全重复（inherited 层被复写） | BLK §0:57 整句 ↔ VSQ §0:18（"The *check-complete* conjunct covers the RAW check's P0–P3 latency…"逐字）；BLK §0:72 ↔ VLS §0:18（"**Masked-off/skipped flows allocate nothing**…"逐字）；BLK §3.6:432 ↔ PAR §3.4:193（`st_data_ready_vec` RETIRED 逐字）；BLK §3.1:326/327 ↔ PAR §3.3:169（`youngest_seqnum` pass-through 逐字，BLK 内 541/674 又两次）；BLK §756 ↔ VSQ §7:291（ORB liveness 不变式 sim .72） | §0 是"继承决策"层，逐字拷贝意味着上位 BLK §0 修改时子块不会同步（BLK:124/§0 的"唯一来源"承诺在 §0 层失效） | BLK §0 / §3.6 各条本体 | 子块 §0 改为"决策 id + 本块受影响的观察点"，禁止整句复制（见 M-6） |
| F-24 | `st_data_ready_vec` RETIRED | 完全重复 + 多点散落 | BLK §3.6:432；PAR §3.4:193（逐字，且该行在被划掉的表行中）；LRQ §0:28、§1.2:57、§3.2:136/138、§6:225、§7:273；LDU §2:92、§3.3:146、§6:279、§7:293；PSQ §3.8:273、§6:333、§7:343；SSC §3.4:134、§7:203、§7.1:218；STU §3.3:159 | 一个"已退休"的信号仍在 7 个文件里以 24 行描述其退休理由 | BLK §3.6:432（唯一 RETIRED 声明） | 其余只留"该信号不存在"一行 |
| F-25 | 测试义务的跨块/跨层重复命名 | 重复（测试层） | 统计：199 个 distinct `test_*.py`，**58 个被 >1 文件命名**。典型：`test_frontiers.py` BLK §7:657、PSQ §6:333（+§6:328/350/352…引用 16 处）、STU §6:249、VSQ §6:261（同行三次）；`test_mark_drain.py` BLK §7:632、MB §6:171、PSQ §6:331、VLS §6:200、VLQ §6:190、VSQ §6:264；`test_credit_owner.py` BLK §7:612/657、PSQ §6:334、STU §6:249、TB §3:85；`test_rar_lifetime.py` RAR §6:161 与 LRQ §6:223；`test_squash.py` LRQ §6:240、MB §6:170/195、VLS §6:199、TB §3:108；`test_visibility_gate.py` BLK §7:655、LRQ §6:234、LDU §6:281；`test_sc.py` PSQ §6:326 与 STU §6:253；`test_tlbi.py` LDU §6:282 与 STU §6:257 | 同名义务无 owner 表，实现时要么重复造测试要么双方都以为对方做了 | BLK §7 只保留 Block 级 config-sweep/工具 gate；每测试一个 owner block | 子块 §6 建 "owner 列"；BLK §7 的 600–689 行中指向子块 §6 的条目改为纯指针 |
| F-26 | v1 与 v2 两套规范并存 | 完全重复（跨集合） | BLK §8:693–697 声明 5 个 v1 文件 **deleted**；实际仍在：`LSQ_Block_Spec.md`(160 KB)、`LQCoreCL_SubBlock_Spec.md`(88 KB)、`SQStoreCL_SubBlock_Spec.md`(68 KB)、`LSQParentCL_SubBlock_Spec.md`(48 KB)、`StoreSetCL_SubBlock_Spec.md`(16 KB)，合计 ≈380 KB，每个文件第 3 行有 SUPERSEDED 横幅；各子块 §7 又以散文重述"由 v1 的哪个机制拆成"（LDU:7/201/288、VLQ:197/199、LRQ:246、RAW:173、RAR:173、PSQ:338、VSQ:270、STU:7/263、SSC:8/225） | 约 380 KB 描述同一 LSQ 的旧规范仍具"看似 normative"的正文与端口表；BLK §7 的 gate 清单（636–639 三条工具 census）**不含**"v1 文件已删除"检查 | BLK §8 处置表 | 给 §7 gate 加一条文件存在性断言；子块 §7 的 v1 映射改为对 BLK §8 表的行引用 |
| F-27 | §0 "I5/I6 ≤ 1 call per interface per cycle; det=1" | 完全重复（14 处逐字） | BLK §0:76/77（本体）+ BLK §9:843；13 个子块 §0 各一行：LQS:19、PAR:16、RAR:30、RAW:31、LRQ:29、LDU:30、MB:28、PSQ:30、SSC:26、STU:27、VLS:30、VLQ:20、VSQ:27 | 纯抄写；I5 的 F6-4 扩展（multi-call FORBIDDEN）只在 BLK 有，子块一行不含 → 子块读起来比上位弱 | BLK §0 I5/I6 | 子块只留"I5/I6 继承 Block §0" |
| F-28 | §0 Variant boilerplate 指向不存在的 §9.2 | 漂移（失效引用） | LQS:15、RAR:15、RAW:15、LRQ:20、LDU:15、MB:16、PSQ:15、SSC:16、STU:15、VLS:16、VLQ:14、VSQ:15（12 文件逐字）；本体声明在 BLK §0:30 "**(c) no sub-block carries a template §9.2** Assumed Decisions section" | 12 个文件自述遵循一个被上位宣布不存在的节 | BLK §0:30 | 删各文件 "and §9.2"，或改为"本文件无 §9.2，见 Block §0(c)" |
| F-29 | 子块对父 W-row 的 `(W1)` 引用已失效 | 漂移 | 权威：PAR §1.2b:51 "**there is NO bare `W1`**; the W1 set is W1a–W1g"；失效引用：PSQ §1.1:41、VSQ §1.1:38、VLQ §1.1:35、VLS §1.0:41 与 §1.1:49、SSC §1.1:48 与 §3.1:85、MB §1.2:62（10 行 / 7 文件） | 双写的"谁调用我"索引（子块 §1.1 的 Caller 列 vs PAR §1.2b 的 W 表）之一已过期；wrow_census 工具检查 payload 标识符，不检查这类行号引用 | PAR §1.2b（W 表） | 子块 Caller 列改写 `W1a`/`W1b`/`W1e`/`W1f`；或让 §1.1 只写"由父 §1.2b 路由" |
| F-30 | 同一接口 payload 在子块 §1.1 与 PAR §1.2b 各写一遍 | 完全重复 | `enq_alloc`：VSQ §1.1:38 ↔ PAR W1a:55；VLQ §1.1:35 ↔ PAR W1b:56（两份都列全字段）；`accept_vec_uop`：VLS §1.1:49 ↔ PAR W1e:59；`alloc_and_query`：RAR §1.1:43 ↔ PAR W3:64；`register`：RAW §1.1:45 ↔ PAR W3:64；`forward_query`：PSQ §1.1:45 ↔ PAR W3:64；`generation_alloc`/`enqueue`：LRQ §1.1:42/41 ↔ PAR W6a:67 / W6b:68；`mark_committed`：VLQ §1.1:36 ↔ PAR W5:66；`write_data`：PSQ §1.1:44 ↔ PAR W24:91 ↔ BLK §3.1:302；`create_vec_load`：MB §1.2:59 ↔ PAR W15:77 ↔ BLK §3.5(b):413；`reserve_credits`：PSQ §1.1:41 ↔ PAR W1f:60 ↔ BLK §2.6:266 | 接口契约实际是**三层三份**（BLK §3.1 外部、PAR §1.2b 内部、子块 §1.1 callee）；PAR §1.1:26 对外部端口做了"不重述"约束，但内部 W 表没有对应约束 | 内部边：子块 §1.1（callee 拥有签名，PAR 已有 W5/W14 两行采用此写法："the callee's declared arity is authoritative"） | PAR §1.2b 各行删字段列表，只保留 edge、方向、timing、以及"签名见 X §1.1" |
| F-31 | `DTLBPorts = 7` 与其 requester 普查推导 | 完全重复（4 文件 23 行） | BLK §2.3:232（推导 home）、§2.6:271（同一等式再推一次）、§8:719、§8:831；PAR §1.2b:86（W4a 行内"the `DTLBPorts = 7` requester census's fourth term"）、§8:310、§8:322；STU §7:302、§8:317 | 一个参数 + 其推导写 4 次；未来端口增减要同步 | BLK §2.3 | §2.6:271 留等式并注"推导见 §2.3"；子块只写"受 §2.3 普查约束" |
| F-32 | StoreSet 四个 predictor 参数数值 | 完全重复（2 文件 11 处） | BLK §2.2:198、199、200、201（含 gem5/XS provenance）、§2.6:262（`LFSTEntries == 2^SSIDW`）、§7:664（sweep assert）、§2:140/141（`SSID`/`SSIDW` 行）；SSC §0:26、§1:32、§2:68/69、§5:157、§7.1:215、§8:238 | BLK 自己写"宽度是 predictor 的、数字是 Block 的"，但 SSC 两处仍带数字 | BLK §2.2 | SSC §0/§5/§7.1 的数字改指针（`SSIDW` 这类 predictor 自身宽度可留 SSC，并在 BLK 反向引用） |
| F-33 | `VecUopEntries` / `uops[]` 墓碑叙述 | 完全重复（5 文件 30 行） | BLK §2.1:171、§2.1:172、§2.2:195、§2.2:215、§2.4:246、§2.6:259、§2.6:269、§2.6:270、§3.5?:403；VLS §T:3/6/10/12、§0:31、§2:79、§3.1:110、§3.3:118、§6:193、§7:216/220/245/248、§8:255；LDU §2:110、§7:298；MB §0:24、§3.?:94；PSQ §0:25 | 一个被删除的参数用 30 行解释"为什么它被删是范畴错误"，且解释在 5 个文件各写一遍 | BLK §2.1/§2.2 的两行 tombstone | 子块只留一句"§20 删除 `VecUopEntries`；现记录为 per-instruction `ls_insts[]`（见 Block §2.2）" |
| F-34 | 同一端口名在不同文件指不同 payload | 同名不同义 | `squash_cancel`：LRQ §1.1:45 = `(tid, lq_snap, include_inst)`（lq 空间），RAR §1.1:46 / RAW §1.1:48 = `(tid, boundary_rob_idx, include_inst)`（rob 空间）；PAR §3.2:141/157 同时写这两种形式；`entry_id`：PSQ §1.1:44 `write_data(tid, entry_id, …)` = `ps_idx`/`orb_idx`（PSQ §1:35 定义），而 MB §2:71 `entry_id` = **`lq_idx`**（VLQ entry）、LRQ §2:90 亦用 `lq_idx`；`is_frag1`：BLK §2.1:155（load = fragment-splice 选择器）vs BLK §2.1:157（store = 跨线 line index）vs BLK §2.1:159 的第三方说明 | 同名不同 payload 会让自动一致性检查（wrow_census 按 backticked 标识符比对）给出假阳性/假阴性 | BLK §0 术语表 + §2 宽度表 | 给 `squash_cancel` 加 key-space 后缀（如 `squash_cancel_lq`），`entry_id` 在 MB/LRQ 更名为 `lq_idx`（PSQ 侧保留），并在 BLK §0 增 `is_frag1` 的双义条目 |
| F-35 | replay 规则（raise / wake）在 LDU 与 LRQ 两侧 | 分层可接受 | raise 侧：LDU §3.3 #1:143–147、§3.4 row 3:160、arbitration:169（唯一）；wake 侧：LRQ §3.2:134–143（唯一）；cause 集：LRQ §0:25（唯一，`C_FF=0…C_RAW=7`）；但同式仍出现在 BLK §7:602（C_SMF wake）、BLK §0:88（C_MA wake）、PAR §3.4:184（C_SMF/C_ST 两式）、PSQ §3.3:178/179（`data_invalid`→C_FF、`incomplete`→C_SMF） | 分层设计正确；风险仅在"同一 wake 式被 4 处引用性复写" | LDU（raise/仲裁）+ LRQ（wake/cause 集） | BLK §7:602、PAR §3.4:184 的公式体改指针 |
| F-37 | `reserve_credits` 的 payload 上界 | **漂移且已冲突（Blocker）** | BLK §2.6:266 `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`；BLK §8:717（同一式）；VSQ §7:292（同一式，写"the payload becomes …"）；PSQ §1.1:41 `≤ 2`；PAR W1f:60 `≤ 2`（"two at the ruled draw-rate width (ADR §20 G-55)"）；PSQ §7:364（M2 行，未给数值） | 同一 callee 有两个不同上界：2 对 vs `StoreInsertPorts`（§2.3:228 默认 **4**）；而 BLK §2.6:255/§7:618 自己论证最坏合法 bundle 是 `{MaxFlowNum,2,2,2}` = **4 个请求**，`≤2` 装不下 | 需先裁决再定 home（callee 应为 PSQ §1.1） | 统一为一个表达式；若 draw-rate=2 是 ruling（G-55），BLK §2.6:266、§8:717、VSQ:292 三处必须改写并把 bundle 论证改为"跨多调用" |
| F-36 | BLK §9 CL 建模约定 vs 各子块 §4/§0 的层与 det 约定 | 分层可接受（轻度重复） | BLK §9:841–847（层映射、`@update_ff` 先于 `@update_once`、I5、宽度符号化、测试路径）；子块各自 §4 内重述同一条纪律：VLQ §4.1:139、VSQ §4.1:218、RAR §4:134、RAW §4:139、LRQ §4:189、PSQ §4:290 等 | 约定文本重述但内容一致；工具类约定（det=1、路径）以 BLK §9 为准 | BLK §9 | 子块 §4 的 "intra-pass order" 保留（本块特有），删去通用纪律句 |

---

## 应合并的结构与功能

> 只列"高度相似、合并后信息不损失"的对象；每条给出保留者/吸收者/接口变化/测试义务合并。

### M-1 RAR + RAW → 单一参数化 `ViolationCAM`（保留 LQS 为 primitive home）
- **相似证据**：两者都是 `FreeList(LQS §1.1) + LqPAddrModule(LQS §1.2) + num_w_delay 可见性(LQS §3.4) + 共享 squash-mark(LQS §3.6) + Nack→LRQ cause + s2 query/s3 resp`；§1.1 表头与 `revoke`、`squash_cancel`、FL-2 timing 行逐字或 sim ≥0.79（F-14/F-04/F-05）。
- **合并方案**：新增上位小节 `LSQv2_LQSupport §3.7 "Violation CAM skeleton"`（或独立 `LSQv2_ViolationCAM_Common` 一节），拥有：entry 字段模板（allocated/rob_idx/uop_idx/lq_idx/CAM key/resp slot）、Nack 语义、mark-and-drain、FL-2 释放时机、resp 寄存器 staging。`RAR`/`RAW` 两文件保留各自**真正的 delta**：RAR = hash 16 bit + `released`/`last_release` fold + `flushAfter` 语义 + `ld_wb_ptr` 年龄比较；RAW = line 24 bit + mask CAM + P0–P3 流水 + `store_addr_writeback` 三个 fire site + nuke payload。
- **接口变化**：外部只有 4 个调用点（LDU §3.3 #2 的 `alloc_and_query`/`register`、`release`(E1)、`revoke`、`store_addr_writeback`）；建议统一 callee 家族命名 `viol_*`，或至少在 BLK §0 术语表登记二者共享的字段模板。若维持两个独立 CL 实例（推荐，因 `num_w_delay` 与容量不同），合并只发生在**规范层**，代码仍可两份。
- **测试合并**：`test_squash/redirect_and_squash.py`、`test_nack_and_wake.py`、FL-2 释放时机用例应写成参数化共享模板（一份，实例化两次），删除 RAR §6:167 与 RAW §6 的重复义务文本；RAR 独有 `test_hash_false_positive.py`、RAW 独有 `test_release_and_race.py`/P0–P3 用例保持原位。

### M-2 MergeBuffer 吸收进 VLQ 的 per-uop 记录（或反向）
- **理由**：G-35 之后 MB 不再搬数据（MB §2:77），剩下的只有 `elem_valid` 位图、`done`/`complete_pending`、fault 三项、vstart-resume、squash —— 与 VLQ 的 `committed`/`dst_initialised`（F-17）是同一 uop 的两份生命周期记录，且 MB 反向写 VLQ 位。
- **方案 A（推荐）**：MB 作为 VLQ 的 vector 扩展字段并入（VLQ 增加 `elem_valid[VLEN/EEW_max]`、`fault_*`、`dst_initialised`），`create_vec_load` 发射点归 VLQ；LQSupport 的 `FreeList` 已服务 VLQ，无新原语。接口变化：`alloc_slot/mb_free_count` 消失，admission 的 `mb_free_count` 项（BLK §2.6:261、PAR:191）改读 VLQ free count。
- **方案 B（若必须保留 MB 块）**：则把 `dst_initialised` 与 `committed` 合并成单一状态位，所有权明确归 MB，VLQ 只保留 `retired` 与指针；删除 MB §1.2:60/61 的两条回写边。
- **测试合并**：`test_completion_arbitration.py`（MB §6:173 与 BLK §6.4:569）、`test_first_fault.py`、`test_vstart_resume.py`、`test_mark_drain.py` 由一个 owner 块承担（现为 MB，合并后为 VLQ），BLK §7:624/641 改为指针。

### M-3 三个 CAM 原语合并为一个参数化 CAM + 一处匹配合成 home
- 保留 `LQS §1.2` 的 API（`write`/`read`/`violation_match`/`release_violation_match`/`release_match`），把 `§1.3 LqMaskModule`（其 write/read 已写 "as 1.2"）改为同一原语的 `key_kind = bitmap` 实例；把 PSQ 的 forwarding line+bitmap 匹配（PSQ §3.3:167–172）声明为第三个实例。
- 匹配合成（line-match ∧ bitmap-overlap ∧ `¬same VSQ uop`）唯一 home 保持 BLK §0 I16:87；PSQ §3.3 与 RAW §3.3 P1 的公式体改指针（F-15）。
- 收益：删除 LQS §3.3 与 PSQ §3.3 的两套 match 语义表；延迟写可见性（LQS §3.4）只需在一处定义、被 RAR/RAW/PSQ 引用。

### M-4 五个 frontier + 年龄空间定理上提为"一个上位框"
- 保留 PSQ §3.8 为条件 home；在 BLK §0 增加一个 **Age-space theorem box**（谓词 + `m=n+2` + safe distance + Lemma R/V + liveness gate），VSQ §8 / PAR §3.4:179 / PSQ §3.8:262 / LRQ §3.2:149 / VSQ §3.3b 一律引用它（F-02/F-03/F-11）。
- 接口不变（frontier 仍是父发布的组合读）；测试合并为 `test_frontier_monotone.py`（BLK §7:652 已接受为 proof obligation）+ 每消费者一行断言，删除 `test_frontiers.py` 的四文件并列命名（F-25）。

### M-5 "每-uop 形状"的载体唯一化
- ADR §20 M4 已把形状放上 execute port、并让 `ls_insts[]` 在最后一个 sibling accept 时释放；据此应把 **port 视为唯一传输载体**、**MB/VLQ slot 视为唯一存放载体**，`ls_insts[]` 只留 cross-uop（指令级）字段（F-16）。
- 接口变化：MB `alloc_slot`（MB §1.1:49）的 `sew/eew/vma/vta/vl/vstart/fof/sext` 与 `execute_vec_load` 形状组重叠项删去，改由 `vec_exec_context`/port 边提供；VLS §2:79 记录字段表相应缩减并在 §3.2 说明"per-uop 字段已归 IQ entry（§20 G-5）"。

### M-6 §0 Inherited Frozen Decisions → 单一"决策登记表"
- 现状：15 个文件的 §0 是同构的"继承决策"清单，其中 12 文件共享 Variant 行、13 文件共享 I5/I6 行、至少 5 组句子与 BLK 本体逐字相同（F-23/F-27/F-28），另有把 BLK 已废弃信号在本文件再解释一遍（F-24）。
- 方案：把 §0 拆成 (i) `decisions.md`（或在 BLK §0 内给每条决策一个稳定 id，如 `D-I5`、`D-R4`、`D-G35`）+ (ii) 子块 §0 只保留 **"本块受影响 id + 一行本块特有 delta"**，禁止整句复制。
- 收益：消除 F-23/F-24/F-27/F-33 类；§0 从平均 20 行降到 6–8 行，估计减少集合总量约 5–8%。
- 风险与对策：子块自足性下降（读者需跳转）→ 用工具 gate 校验（a）引用的决策 id 必须存在于登记表（b）登记表每条 id 至少被子块引用一次；本项目已有 `applied_form_census.py` / `wrow_census.py`（BLK §7:615/638）可扩一条规则承载此校验。

### M-7 接口契约的三层文档合并（外部/内部/callee 各只写一次）
- 外部端口：BLK §3.1 为唯一签名表，PAR §1.1:26 已做到"不重述"（正面样本）；需补的是**内部边**：PAR §1.2b 的 W 表与子块 §1.1 目前是两份全量 payload（F-30），应统一为"子块 §1.1 拥有签名，W 表拥有路由/timing"（W5:66、W14:76 已是正确写法）。
- 收益：一次字段变更只改 1 处；`wrow_census` 的 payload 比对从"三份取交集"退化为"两份对齐"，F-29 类的 `(W1)` 陈旧引用也更容易被自动抓到。

---

## 逐条发现

严重度定义：Blocker = 副本之间已实质冲突（按哪一份实现结果不同）；Major = 同一规则双写且无交叉引用（必然漂移风险）或明显重叠结构应合并；Minor = 可接受抄写但有措辞差异；Editorial = 纯引用格式。

### F-01 | Blocker | 重复且已漂移 | `create_vec_load` 数据通道语义
- 位置：BLK §3.5(b):413；BLK §3.1:309；BLK §0:63；BLK §4:464；BLK §3.5(a):388；MB §1.2:59；MB §3.2 #3:96；MB §2:77；MB §0:27；MB §7:189；LDU §3.1a #4:121；PAR W15:77
- 证据（≤5 行）：
  - BLK:413 "**(b) The `vldout` writeback channel.** … `create_vec_load(seqnum, tid, dest_vec_reg, data, …)` … **`data` is `VLEN` bits**."
  - MB:59 "**ADR §20 G-35: this call is the completion SIGNAL, not the data path** … 不 through this call's `data` member …（flagged for Block §3.5(a)/§3.5(b), not changed here）"
  - MB:77 "| ~~`data_bytes[VLENB]`~~ | … **STRUCK (ADR §20 G-35 — the MergeBuffer stops gathering)**"
  - LDU:121 "a completing cflow's beat writes its own elements **partially into the renamed destination**"
- 问题：Block 仍把 MB 定义为数据搬移者并保留 `data` 为 VLEN 数据；MB 已把该数组删除并自称"仅信号"。两份文本给出两种可实现结论；MB 自己已把它标为"flagged"，说明缺口已知未闭合。
- 建议：在 BLK §3.5(b) 明确 `data` 的最终命运（删除 / 保留但为 `None` / 改为 optional），同步 BLK §0:63 与 §4:464 的 "gather" 措辞；把该裁决登记为一条决策 id，供 MB/LDU/PAR 引用。

### F-02 | Major | 重复（上位声明与实际行为矛盾） | 五个 VSQ-id frontier 定义
- 位置：BLK §0:51（"Definitions: PSQ §3.8 (cited, not restated here)"）、§0:52、53、54、55、56、§0:88、89；PSQ §3.8:260、266、267、268、269；PAR §3.4:183–187；LRQ §3.2:136–143、§3.2a:120–127；VSQ §0:22、§3.2:110/122；LDU §3.3 #1:145/146
- 证据：BLK:51 "…**Definitions: PSQ §3.8 (cited, not restated here)**" 紧接 §0:52–56 五条完整定义行。
- 问题：唯一来源宣言被同一张表自身违反；三处并存的条件式（含 `sta_done`、SETTLED、barrier clause）是最高风险的多副本之一。
- 建议：PSQ §3.8 为唯一定义；BLK §0:52–56 收缩为"名字 + 一句话职责 + 指向 PSQ §3.8"；PAR §3.4 表只保留 consumer/carrier（现 :187 已如此处理，可作模板）。

### F-03 | Major | 重复（整段证明复制） | Lemma R/V ring-distance non-alias
- 位置：PAR §3.4:179；PSQ §3.8:262；LRQ §3.2:149；VSQ §8 `[ring-distance-sizing]`（三处自称 register）；VSQ §3.3b:160–188
- 证据：三处均含同一句 "**Lemma R:** RETIRE is head-ordered (R1) and FREE follows the drain… "（逐字）与 "**Ruled resolution, not owed proof:** … beyond-safe-distance case…"；sim(PAR,PSQ)=0.93。
- 建议：单一 Upper theorem（并入 M-4），其余一句引用；`beyond safe distance` 句在 LRQ:149/PAR:179/PSQ:262/VSQ:343 四处删除。

### F-04 | Major | 重复（home 宣言被消费者违反） | 共享 squash-mark 规则
- 位置：LQS §3.6:128–136（home，:130 明写消费者只写特有半边）；RAR §0:31、§1.1:46、§3.3 #2:104、§7:167；RAW §0:33、§1.1:48、§3.2 #2:105、§7:166；PAR §3.2:140 与 :156；BLK §6.6:588
- 证据：RAR:104 与 RAW:105 逐字相同（sim .81），且都包含完整不等式 `entries[i].rob_idx ≥ boundary_rob_idx`；LQS:130 "**RAR §0/§1.1 and RAW §0/§1.1 cite this section and state only their structure-specific half**"。
- 建议：删除 RAR/RAW 的 8 处复述中的规则本体，只留"本结构特有：free law = §3.3 #2 / P0 门 = §3.3"。

### F-05 | Major | 重复（逐字） | squash 边界 payload boilerplate 句
- 位置：RAR §1.1:46；RAW §1.1:48；MB §1.1:53；PSQ §1.1:47；VLS §1.1:52；TB §3:105
- 证据：6 个文件都含 "`boundary_rob_idx` is the boundary ROB slot (the Commit emission's `ic_squash_rob_idx`)"；其中 :46/:48/:53 三行含同一段 ic_squash 说明（sim 1.00）。
- 建议：BLK §3.1 `ic_squash` 行（:305）为该句唯一 home；子块 payload 单元格改指针。

### F-06 | Major | 重复（6 份全签名，历史上已漂移） | `execute_vec_load`/`execute_vec_store`
- 位置：BLK §3.5(a):392、393；LDU §0:18、§1.1:61；VLS §1.1:50、51；STU §0:18、§1.1:56；PAR W2:62；TB §3:68（21 行 / 6 文件）
- 证据：VLS:50 "**this row previously showed the 8-field operand subset only, which is the divergence review LDU-2/V10 flagged against Block §3.5(a)'s and LoadUnit §1.1's**"。
- 建议：子块与 PAR/TB 删字段列表；BLK §3.5(a) 增加"字段计数"以便 diff。

### F-07 | Major | 重复 | D-Cache 请求/响应结构体字段清单
- 位置：BLK §3.1:312（`LoadToDCacheReq`）、:313（`StoreToDCacheReq`）、:308（`LoadDCacheResp` 等）；LDU §1.2:74；TB §4:135；PAR W10:72、W11:73
- 证据：LDU:74 与 BLK:312 列出同一 8 字段含 `cflow_hint`；TB:135 说"its payload is exactly Block §3.1's (F-23 correction)"却仍列全清单。
- 建议：保留 BLK §3.1；其余三处只写"payload = Block §3.1 的 `dcache_*` 行"。

### F-08 | Major | 重复 + 已漂移（实证） | `write_addr` / `write_data` 签名
- 位置：PSQ §1.1:43、44（home）；BLK §3.1:301、302；PAR W24:91（sim .80）、W4:87；STU §3.2 #1a:142、§3.3 #1:158
- 证据：STU:142 "**the callee's declared arity verbatim (PSQ §1.1, authoritative; `tid` leads and the slot is ONE tuple… this line had dropped the `tid`**"；BLK:302 自称权威在 PSQ 却完整复列 payload。
- 建议：三处复列改引用；把"callee 拥有签名"写入 BLK §3.7 authority order 作为通则（与 M-7 一致）。

### F-09 | Major | 重复（同一文件内三次） | `translate_result` 八字段
- 位置：BLK §2.1:157、§3.1:300（home）、§3.3:339；STU §1.0:38；TB §4:132；PAR §1.2a:42
- 证据：BLK:339 "the current **eight-field** form is §3.1's census row" 后仍列 `(tag, paddr, fault, l1_hit, l1_data, memory_type)`。
- 建议：BLK 内两处字段枚举删去；跨文件保留"八字段/`epoch`+`tlb_hint` 为 intake-and-echo"一句。

### F-10 | Major | 重复 + 同文件自相矛盾 | participation 三项窗口公式
- 位置：LDU §3.1a #1:118（home）；MB §2:81（标 normative）、§3.2 #1:94；STU §3.1a:125（散文重列）vs STU §3.2:139（"cited, not restated"）；BLK §6.4:569、§7:709（引用，正确）
- 证据：MB:81 "**Participation (normative):** element `e` participates iff `vstart ≤ e < min(vl, vl_eff)` AND `mask[e]` AND `[uop_idx·(VLEN/SEW), …)`"；STU:139 "…**cited, not restated.** LoadUnit §3.1a #1 defines the participation formula" 而 STU:125 已把三项写全。
- 建议：公式体唯一留在 LDU §3.1a #1（或按 M-5 上提 BLK §0）；STU 需二选一（建议保留 §3.2 的引用声明、§3.1a 去公式）；MB 两处改引用。

### F-11 | Major | 重复（8 文件 21 处） | 年龄键派生与 safe distance
- 位置：BLK §0:65（"the set's ONLY definition"）、66、90；BLK §2:131、134；VSQ §1:32；VLQ §1:29；LRQ §0:26、§3.2:145；RAR §2:75、§3.4:115、§7:184；RAW §0:25、§3.3:115；PSQ §3.8:262；PAR §3.4:179
- 证据：LRQ:26 同一 bullet "**defined once in Block §0's predicate row … Cited, not redefined**" 紧接 "`m = n + 2`, safe distance `2^(m−1)`"。
- 建议：并入 M-4 的 age-space theorem 框；子块删除推导体，保留"键宽 = Block §2 的 `VSQIdW`/`LQIdW` 行"。

### F-12 | Major | 分层可接受但违例 | §2 唯一常量来源 vs §0 数值复写
- 位置：规则 BLK §2:124；复写 LQS §0:18、RAR §0:27、RAW §0:29、LRQ §0:24、PSQ §0:29、VSQ §0:25、VLQ §0:18、VLS §0:20、STU §0:27、LDU §0:30；另 §1 前宽度重列 PSQ §1:35、VSQ §1:32
- 证据：LRQ:24 "**V13 / I2:** `LRQSize = 120` parity, 24 scaled (Block §2.2/§2.4) … **no local constants**."
- 建议：§0 bullet 保留"引用 Block §2.2 的 LRQ 行"，删数字；BLK 内 §2.2/§2.4 表是唯一数字源。

### F-13 | Minor | 分层可接受（正面）| BLK §3 外部端口 vs PAR §1.1 双写担忧
- 位置：BLK §3.1:284–322；PAR §1:26、§1.1:30
- 证据：PAR:26 "**All external ports are the Block §3.1 table verbatim … this section does not restate their signatures**"。
- 问题：任务预设的"§3 与父 §1 端口清单双写"**未发生**（父侧纪律良好）；真实双写在 F-30（父内部 W 表 vs 子块 §1.1）。此条用于校准总报告的怀疑区间。
- 建议：把 PAR §1.1 的写法作为规范模板，复制到 §1.2b 的 W 表（M-7）。

### F-14 | Major | 重叠应合并 | RAR / RAW 结构级重复
- 位置：表头 6 文件（RAR:41、RAW:43、LRQ:39、PSQ:39、VLQ:33、VSQ:36）；`revoke`（RAR:45 / RAW:47）；mark 段（101/102）、squash 行（104/105）、FL-2 timing（132/134）、g-12 tombstone（194/216）、grill 引言（188/211）
- 建议：见 M-1；合并后公共义务在 LQS，两块只保 delta。

### F-15 | Major | 重叠应合并 | 三处 CAM + 三处匹配合成
- 位置：LQS §1.2:55–65、§1.3:67–72（:71 "**as 1.2**"）、§3.1:94–102、§3.2:104–106、§3.3:108–116、§3.4:118–120；PSQ §3.3:167–172；BLK §0 I16:87；RAW §3.3 P1:116；LDU §3.3 #2:148；RAR §3.1:91、§3.2:97、§3.4:113
- 问题：partial-PA hash 与 mask CAM **不是功能重叠**（不同 key 空间），但与 PSQ forwarding 的 line+bitmap 匹配是同一原语的三次实例化，且匹配合成规则有 3 处独立表述。
- 建议：见 M-3。

### F-16 | Major | 冗余（同一信息 5 处载体） | uop/instruction 形状与身份
- 位置：VLS §2:79；MB §1.1:49、§2:71；BLK §3.5(a):392/393（+ F-06 五处）；LRQ §2:90；VLQ §2:65/66；LDU §2:102/104/110；BLK §2.2:195（G-5(i) 三分字段归 IQ entry）
- 建议：见 M-5；并在 BLK §3.5(a) 增一句"形状在 accept 后仅存于 issue-side slot，不得第三存"。

### F-17 | Major | 重叠应合并 | MB 与 VLQ 的 per-uop 完成记账
- 位置：VLQ §2:67、68、72、73；VLQ §1.1:36（`mark_committed`）；MB §2:75、76、78；MB §1.2:60、61、62；MB §3.2 #3:96
- 建议：见 M-2（方案 A 合并；方案 B 明确单一所有者）。

### F-18 | Major | 重复 | fence / placeholder six companions
- 位置：VSQ §3.6:203–214（home）；BLK §6.5:584、§0:88/89、§3.1:291、§6.2:545、§6.3:559、§3.6:427/431；PSQ §0:26；PAR §3.1:123、§3.2:144、§3.4:183–186；TB §3:93、§4:163/169；LDU §3.9:212
- 建议：`barrier_processed` 的"谁置位/谁读取"归 VSQ §3.6 + PAR §3.4 两行；其余改引用。

### F-19 | Major | 重复 | AMO-DRAIN 无死锁论证
- 位置：BLK §6.3:554–562（home）；BLK §0:50；LDU §3.9:208–214；BLK §8:707（R1 行）；VSQ §0:21?（`sq_snap` 相关 bullet）
- 建议：论证留 BLK §6.3；LDU 只留"本块如何消费 `aq_class`→`C_ST`"。

### F-20 | Major | 重复（8 文件） | 零参与 uop 空完成
- 位置：BLK §6.4a:578、§7:709/718；VLS §2:94；LDU §3.1a #1:118；STU §T:9、§3.1a:127、§3.3 #6:163；MB §3.2 #1:94、§7:219；VSQ §3.2:110、122；VLQ §1.1:36、§3.2:92、§6:188；PSQ §3.8:271；TB §0:18
- 建议：裁决一行归 BLK §0（决策 id `D-R2/G-12`）；load/store 半边各一处；其余指针。

### F-21 | Major | 重复（12 文件 63 行提及） | 跨线标量 store 两 cflow / UnalignQueue 删除
- 位置：见总表 F-21 的完整站点列表（BLK 10 处、STU 10 处、TB 7 处、PSQ 6 处、PAR 2 处、LDU 2 处、RAR 2 处、RAW/MB/VLS/SSC 各 1 处）
- 建议：BLK §0:64（裁决）+ STU §3.6（机制）两处；其余改引用，并加术语条目避免与 load 侧 splice 混淆（F-34）。

### F-22 | Minor | 重复 | 标量 `nsLsElem = 2` credit
- 位置：BLK §0:72、§2.6:254/255、§6.2:545、§7:618/659；STU §0:19、§3.1:115、§3.2:142、§6:246；VSQ §0:20、§3.1:100、§5:263、§7:287；PAR §3.1:122、§3.6:217；PSQ §0:18、§7:359；TB §3:83、§6:179；VLS §0:19
- 建议：BLK §2.6 + PSQ §3.0 两处。

### F-23 | Major | 重复（§0 逐字拷贝上位句） | Inherited 决策层被复写
- 位置：BLK §0:57 ↔ VSQ §0:18；BLK §0:72 ↔ VLS §0:18；BLK §3.6:432 ↔ PAR §3.4:193；BLK §3.1:326/327 ↔ PAR §3.3:169（另 BLK 内 541、674）；BLK §756 ↔ VSQ §7:291
- 建议：见 M-6；上位句一旦改动，子块句子即成"过期规范"。

### F-24 | Minor | 重复 | `st_data_ready_vec` RETIRED
- 位置：BLK §3.6:432；PAR §3.4:193；LRQ §0:28、§1.2:57、§3.2:136/138、§6:225、§7:273；LDU §2:92、§3.3:146、§6:279、§7:293；PSQ §3.8:273、§6:333、§7:343；SSC §3.4:134、§7:203、§7.1:218；STU §3.3:159；BLK §7:759
- 建议：BLK §3.6 一处声明；其余只留"此信号不存在"。

### F-25 | Major | 重复（测试义务跨块） | 测试文件名与义务双/多写
- 位置：58 个测试名跨文件；重点 `test_frontiers.py`（BLK §7:657、PSQ §6:333、STU §6:249、VSQ §6:261、VSQ §7:294）；`test_mark_drain.py`（BLK §7:632、MB §6:171、PSQ §6:331、VLS §6:200、VLQ §6:190、VSQ §6:264）；`test_rar_lifetime.py`（RAR §6:161、LRQ §6:223）；`test_credit_owner.py`（BLK §7:612/657、PSQ §6:334、STU §6:249、TB §3:85）；`test_visibility_gate.py`（BLK §7:655、LRQ §6:234、LDU §6:281）；`test_sc.py`（PSQ §6:326、STU §6:253）；`test_tlbi.py`（LDU §6:282、STU §6:257）
- 建议：BLK §7 只保 Block 级 sweep/工具项（605、608、619、663、664、668 属此类，可留）；其余 600–689 条目改为"由 X §6 的 `test_*.py` 承担"；子块 §6 加 owner 列。

### F-26 | Major | 重复（跨规范集） | v1 五文件未删除，与 v2 覆盖同一结构
- 位置：BLK §8:693、694、695、696、697（处置表）；文件 `LSQ_Block_Spec.md`、`LQCoreCL_SubBlock_Spec.md`、`SQStoreCL_SubBlock_Spec.md`、`LSQParentCL_SubBlock_Spec.md`、`StoreSetCL_SubBlock_Spec.md`（各自第 3 行 SUPERSEDED）；子块 §7 散文重述映射（LDU:7/201/288、VLQ:197/199、LRQ:246、RAW:173、RAR:173、PSQ:338、VSQ:270、STU:7/263、SSC:8/225）；BLK §7:636–639 的三条 gate 无文件存在性检查
- 建议：把"v1 文件不存在"做成 §7 gate 的一条断言；或给 v1 文件正文统一加"非规范（informative）"前缀并在 v2 各 §7 用表行替代散文。

### F-27 | Minor | 重复（14 处逐字） | §0 I5/I6 行
- 位置：BLK §0:76/77、§9:843 + LQS:19、PAR:16、RAR:30、RAW:31、LRQ:29、LDU:30、MB:28、PSQ:30、SSC:26、STU:27、VLS:30、VLQ:20、VSQ:27
- 建议：改为"继承 Block §0 I5/I6（含 F6-4 multi-call 禁止）"。

### F-28 | Editorial | 漂移（失效自引用） | Variant 行引用不存在的 §9.2
- 位置：LQS:15、RAR:15、RAW:15、LRQ:20、LDU:15、MB:16、PSQ:15、SSC:16、STU:15、VLS:16、VLQ:14、VSQ:15；本体 BLK §0:30 (c)
- 建议：删 "and §9.2" 或改为"本文件无 §9.2（Block §0 声明 (c)）"。

### F-29 | Major | 漂移（引用过期） | 子块仍引用 "bare W1"
- 位置：权威 PAR §1.2b:51；失效 PSQ §1.1:41、VSQ §1.1:38、VLQ §1.1:35、VLS §1.0:41、VLS §1.1:49、SSC §1.1:48、SSC §3.1:85、MB §1.2:62（另 BLK §3.5(d):403 与 PAR W1a–W1g 的 55–60 行是正确形式）
- 建议：逐条改为 `W1a/W1b/W1d/W1e/W1f`；扩 `wrow_census.py` 校验"引用必须是表中存在的行号"。

### F-30 | Major | 重复（接口契约三层双写） | PAR §1.2b payload vs 子块 §1.1
- 位置：见总表 F-30 全清单（`enq_alloc`、`accept_vec_uop`、`alloc_and_query`、`register`、`forward_query`、`generation_alloc`、`enqueue`、`mark_committed`、`write_data`、`create_vec_load`、`reserve_credits`、`store_addr_writeback`、`violation`）
- 证据：PSQ:41 `reserve_credits` `(tid, [(vsq_id, nsLsElem)] ≤ 2)` ↔ BLK §2.6:266 `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` —— **同一 callee 的两个 bound 值写法不同**（2 vs StoreInsertPorts，且 §2.3 `StoreInsertPorts`=4）。
- 建议：其中 `reserve_credits` 的 2 vs `StoreInsertPorts` 是**已发生的实质冲突**，单列为 **F-37（Blocker）**优先裁决；其余 payload 复列按 M-7 改为"父表只写 edge/timing/指向，签名归子块 §1.1"。

### F-31 | Minor | 重复 | `DTLBPorts = 7` 推导
- 位置：BLK §2.3:232（home）、§2.6:271、§8:719、§8:831；PAR §1.2b:86、§8:310、§8:322；STU §7:302、§8:317
- 建议：§2.6 只留等式 + "推导见 §2.3"。

### F-32 | Minor | 重复 | StoreSet 参数数值
- 位置：BLK §2.2:198–201、§2.6:262、§7:664、§2:140/141；SSC §0:26、§1:32、§2:68/69、§5:157、§7.1:215、§8:238
- 建议：SSC 数字改指针。

### F-33 | Minor | 重复（墓碑叙述） | `VecUopEntries` / `uops[]` 删除说明
- 位置：BLK §2.1:171/172、§2.2:195/215、§2.4:246、§2.6:259/269/270、§3.5:403；VLS §T:3/6/10/12、§0:31、§2:79、§3:110/118、§6:193、§7:216/220/245/248、§8:255；LDU §2:110、§7:298；MB §0:24；PSQ §0:25
- 建议：BLK 两处 tombstone；子块一句引用。

### F-34 | Major | 同名不同义 | `squash_cancel` / `entry_id` / `is_frag1`
- 位置：`squash_cancel` LRQ §1.1:45（lq 空间）vs RAR §1.1:46 / RAW §1.1:48（rob 空间），PAR §3.2:140/141/156/157 并列两种形式；`entry_id` PSQ §1.1:44 + §1:35（ps_idx/orb_idx）vs MB §2:71（= `lq_idx`）、MB §1.1:49、LRQ §2:90；`is_frag1` BLK §2.1:155（load splice）、:157（store line index）、:159（第三处 D-Cache 响应侧说明）
- 建议：BLK §0 术语表补三条"同名多义"条目；对 `entry_id` 做局部更名（`psq_entry_id` / `lq_idx`）；`squash_cancel` 加 key-space 后缀。

### F-35 | Minor | 分层可接受 | replay raise / wake 分工正确，但 wake 式 4 处复写
- 位置：LRQ §3.2:134–143（home）、LDU §3.3 #1:143–147 与 §3.4 row3:160 与 :169（home）、LRQ §0:25（cause 集 home）；复写点 BLK §7:602、BLK §0:88、PAR §3.4:183/184、PSQ §3.3:176/178/179
- 建议：公式体只留 LRQ；PSQ 保留"返回哪个 outcome"（它是生产者），删 `is_not_before(...)` 复列。

### F-36 | Minor | 分层可接受 | CL 层约定在 BLK §9 与子块 §4 各写
- 位置：BLK §9:841–847；VLQ §4.1:139、VSQ §4.1:218、RAR §4:134、RAW §4:139、LRQ §4:189、PSQ §4:290、MB §4:130、LDU §4:240、STU §4:210
- 建议：通用纪律只留 BLK §9；子块 §4 保留本块 phase/latency 特有行。

### F-37 | Blocker | 重复且已冲突 | `reserve_credits` payload 上界 2 vs `StoreInsertPorts`(=4)
- 位置：BLK §2.6:266；BLK §8:717；VSQ §7:292；PSQ §1.1:41（home 候选）；PAR §1.2b W1f:60；PSQ §7:364（无值）
- 证据（≤5 行）：
  - BLK §2.6:266 "**`reserve_credits` is keyed by `vsq_id` — `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` (ADR §20 M2…)**"
  - BLK §8:717 同一式再列一次；VSQ §7:292 "**the payload becomes `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`**"
  - PSQ §1.1:41 "`(tid, [(vsq_id, nsLsElem)] ≤ 2)` | **ONE VEC CALL per cycle, up to 2 … (bound = draw rate)**"；PAR W1f:60 "`reserve_credits(tid, [(vsq_id, nsLsElem)] ≤ 2)` — two at the ruled draw-rate width (ADR §20 G-55)"
  - BLK §2.3:228 "`LoadInsertPorts` / `StoreInsertPorts` | **4 / 4**"；BLK §2.6:255 "The worst legal bundle is `MaxFlowNum + 2·(StoreInsertPorts−1)`"（= 4 个请求）
- 问题：同一 callee 的上界被写成 2 与 4（默认配置下），且 4 是 bundle 论证成立的前提：按 `≤2` 实现则一个合法 dispatch bundle 的 `{16,2,2,2}` 无法在"one vec call per cycle"内下达到 4 个请求，admission/credit 语义与 BLK §2.6 的 running-`avail` 论证不一致。两份文本按哪一份实现结果不同。
- 建议：先明确 `≤ 2` 是 draw-rate（G-55）还是 `StoreInsertPorts`（M2）；随后把三处（BLK §2.6:266、§8:717、VSQ §7:292）或两处（PSQ §1.1:41、PAR W1f:60）统一，并把该式收敛到单一 home（callee 侧 PSQ §1.1），其余引用。

---

## 正面样本（用于校准：这些地方的分层写法是合格的，可作为改写模板）

1. **PMA/memoryType**：BLK §5.1:478–488 + §5.2:490–501 唯一 home；TB §2:49–57 只声明注入面并写"feeding Block §5's classification without any model-side config parsing"，TB §4:132 更明确"the TB never re-implements classification"。全集合无第三处重述分类表。
2. **NSQ**：BLK §2.2:192 写 "spec home: parent spec (§3.6)"，PAR §3.6:210 起该节确实独有内容（未在子块复述）。
3. **age matrix 归属**：PSQ §3.3:172 "the VSQ's `age_matrix` — M6: this structure **reads** it, it does not own it"；LQS §3.5:126 显式"Out of scope here — the VSQ-id age matrix … the VSQ spec owns and exports it"。归属唯一、引用一致。
4. **PAR §1.1 对外部端口不重述签名**（见 F-13）。
5. **W5:66 / W14:76 的"callee arity is authoritative"** 写法即为 M-7 建议的模板。

---

## 汇总判断（给总报告的一句话结论）

LSQv2 规范集的**结构骨架没有重复**（0 处整节复制、§6 未复述 §3），但在**句子与字段清单粒度上系统性双写**：接口契约（F-06/F-07/F-08/F-09/F-30）、上位裁决（F-02/F-03/F-11/F-18/F-19/F-20/F-21/F-23）与测试义务（F-25）三类最重。共 **37 条发现**，其中 **Blocker 2 条**（F-01 `create_vec_load` 数据通道；F-37 `reserve_credits` 上界 2 vs `StoreInsertPorts`=4）、**Major 25 条**、Minor 9 条、Editorial 1 条。已核实的**实证漂移**有四处（F-01、F-08 漏 `tid`、F-29 stale `(W1)`、F-37 上界冲突），另有两处**同一文件内自相矛盾**（F-02 的 BLK §0:51 vs 52–56、F-10 的 STU §3.1a vs §3.2）。集合本身已具备正确的引用纪律（"cited, not restated" 43 处、"no local constants" 7 处），缺的是把它变成可执行 gate：建议把 BLK §7 现有三个 census 工具（:615/:636–639）扩到 (i) 签名/payload 只允许一个 home 行、(ii) 数值常量只允许出现在 §2 表、(iii) §0 决策以 id 引用而非整句、(iv) W-row 引用必须存在于父表。

