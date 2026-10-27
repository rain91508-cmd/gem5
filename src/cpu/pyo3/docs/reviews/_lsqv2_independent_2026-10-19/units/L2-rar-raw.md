## 覆盖范围与总体评价

- 全文逐行通读：`LSQv2_LoadQueueRAR_SubBlock_Spec.md`（201 行）、`LSQv2_LoadQueueRAW_SubBlock_Spec.md`（234 行）；另读 `_TEMPLATE_CL_Block_Spec.md`（Appendix A/B）、ADR 0016、ADR 0043 相关条目（§6a/§11/§12 R1/§13 R5/§14 G-1/G-4/G-51/§15 R4/§16 g-PE/§17 g-L13/§20 G-18/G-33/G-36/G-37/G-38/G-42），并对 `LSQv2_VirtualLoadQueue` / `LSQv2_VirtualStoreQueue` / `LSQv2_LoadUnit` / `LSQv2_LoadQueueReplay` / `LSQv2_LSQParentCL` / `LSQv2_LQSupport` / `LSQv2_Block` 做了点状 Grep 核对（未通读 peer 文件，未读 reviews/）。
- 一致性：两块的 `squash_cancel`、W13/G-42 mark 法则、FL-2 free 行、§1 widths 前言为**逐字重复**（8 段 ≥90 字符完全相同，13 段相似度 >0.82）。重复本身可控，但已产生至少 6 处可证实的**单向漂移**（F-04/F-07/F-08/F-11/F-12/F-19），危险度高于矛盾。
- 清晰/可构造：`slot`、`same-cycle-cancel`、`data_valid`、`RarP0Slots`、`offset`、`flushed[i]`、`revoking_this_cycle[i]`、`marked` 位——均为规范性文本使用但全文无定义/无状态行；两块各自的 liveness gate 所需对端信息只有 RAW 指了个含糊 export，RAR 完全没有声明来源。
- 逻辑自洽：三处硬伤（F-01 intra-pass sibling 不可见使 H18 的测试无法通过；F-02 staging 后的跨 contributor oldest-wins 丢失 + parent 无条件 drop 同 class retry ⇒ 漏 nuke；F-03 store 侧 arrival 11/cycle vs P1 服务 1/cycle，p0 满时无规则）。
- 自包含：§7 与 §0 的 struck/tombstone 叙述体量（RAR 20 处、RAW 26 处）实质上是第二份规范副本，且 parent/Block 已声明某些规则的家（LQSupport §3.6）被两块整段重述。
- 合并判断：**不应合并为单一结构；应上提一份共享上位契约（落 LQSupport），两块只留 delta。**理由见对照表末。

## RAR/RAW 对照表

| 小节 | 重复 / 漂移 / 必须分叉 | 说明 | 两处位置 |
|---|---|---|---|
| §0 Variant 行 | 完全重复（逐字，含错误引用） | 同一句 "§9.2 follow that declaration"，而 Variant B 只到 §8 | RAR:15 / RAW:15 |
| §0 throughput knob | 完全重复（且在块内各重复 2 次） | `RARSize`/`RAWSize` 同一条 ADR §11 规则，home 在 Block §2.2/§2.6 | RAR:24,122 / RAW:28,64 |
| §0 Parent W13 + G-42 mark 法 | 完全重复（1.000 / 0.995） | LQSupport §3.6 明文 "cite this section and state only their structure-specific pointers" | RAR:31 / RAW:33 |
| §1 widths 前言 | 完全重复（0.988） | 同段 boilerplate，只换 `RarIdxW`/`RawIdxW` | RAR:37 / RAW:39 |
| §1.1 `squash_cancel` 行 | 完全重复（逐字，仅内部指针不同） | 同上，应只留引用 | RAR:46 / RAW:48 |
| §1.1 `revoke` 行 | 近似重复（0.891）→ 漂移 | RAW 因 H17 补了 ids 的 producer 与 load-bearing 论证；RAR 一句 "from the query response (§1.2)"，未论证 revoke 是 optimistic withdrawal | RAR:45 / RAW:47 |
| §1.2 响应接口 | **漂移（危险）** | RAW 有显式 `nacked` 位；RAR 用 `alloc_id = None` 同时表示"未注册"与"Nack"，而 §3.5/§1.4 要求二者走向不同（execute vs LRQ replay） | RAR:50 / RAW:52 |
| §1.1 主入口 payload | 必须分叉 + 共同缺陷 | 方向相反（load query vs load register-only）；但 `slot` 两侧都无定义、无域、无 producer | RAR:43 / RAW:45 |
| §1.4/§1.3 输出面 | 必须分叉 | RAR 无 CallerIfcCL 输出（经 LoadUnit W8）；RAW 直发 `nuke_out`（W7）。理由真实（violating load 被动 vs 主动） | RAR:62 / RAW:54–58 |
| §1 `*_full` | **漂移（危险）** | RAR `free_count < 2×LoadPorts` 且有 whole-or-nothing 论述；RAW `FreeList empty`，无 margin、无 headroom（与 LQSupport §1.1 冲突） | RAR:56,122 / RAW:64 |
| §2 `rob_idx`/`uop_idx` 行 | 近似重复（>0.85）→ 漂移 | 同一段 struck G-4 论证 + 同一句 "M18 discriminator the LoadUnit latches into its own pass"；两侧的 `uop_idx` 在本块都已无读者 | RAR:73 / RAW:78 |
| §2 `lrq_idx` 关联载体 | RAR 独有 | RAW 只在一行里一句带过，无"carrier"法则、无测试 | RAR:74 / RAW:79 |
| §2 scan array | **漂移（危险）** | 同一 "staged, never dropped" 机制；RAW 给容量 `P0Slots = MaxFlowNum + storeAddrPorts` + census 支配证明；RAR 只给 `RarP0Slots ≥ LoadPorts`，无数值、无 Block §2 row | RAR:81 / RAW:85 |
| §3.1 #1 注册条件 | 必须分叉 + 共同缺陷 | age/空间不同（VLQ `ld_wb_ptr` vs VSQ `visibility_frontier`）；`¬same-cycle-cancel` 两侧都无定义无来源 | RAR:89 / RAW:94 |
| §3.1 #2/#3 born-released vs optimistic datavalid | 必须分叉（机制不同）+ 术语冲突 | RAR `data_valid`（payload 输入，未定义）与 RAW `datavalid`（entry 位，optimistic）同名异义 | RAR:90–91 / RAW:82,97 |
| §3.3/§3.2 free law（squash arm） | 完全重复（0.895） | 同一条 mark→logically-dead→async drain，且两侧都只读 `allocated[i]`，未声明 `marked` 位 | RAR:104 / RAW:105 |
| §3.3/§3.2 liveness gate | **漂移（危险）** | 同一 ADR §20 G-18(2)：RAR 目标是 VLQ entry、动作是 release、无来源 read；RAW 目标是 VSQ entry、是独立 free arm #4、声称走 "the VSQ's §1.3 export" | RAR:107 / RAW:107,113 |
| §3 detection 主体 | 必须分叉 | load-query 单遍 CAM scan vs store-driven P0–P3 流水线；per-cycle bound 段落结构同构 | RAR:113–115 / RAW:111–119 |
| §3.4 RAW>RAR 仲裁 | 完全重复 + home 在他处 | home 是 LSQParentCL §3.5/Block §3.6；RAR 只在 §3.4 夹一句，RAW 在 §0 与 §3.4 各一次且把"drop 因窗口覆盖"泛化（不安全，见 F-02） | RAR:117 / RAW:32,126 |
| §4 free-latency 行 | 完全重复（1.000） | FL-2 的 home 在 LQSupport §1.1/§3，两处自称 "cited, not restated" 却整行重述 | RAR:132 / RAW:134 |
| §4 num_w_delay / matched-delay | 必须分叉 | 1 vs 2；RAW 有 matched-delay 配对论证，RAR 只有 fold 补偿，且 §0 的 "2-cycle detection reproduced exactly" 与 staged 迟到矛盾 | RAR:33,128–136 / RAW:133,137 |
| §5 out-of-scope | 近似重复 | squash 机制、parent arbiter、LRQ 三项两侧同措辞；`revoke` index-based bullet 近似 | RAR:143,148 / RAW:144,149 |
| §6 测试义务 | 部分重复 + 必须分叉 | `test_registration_condition.py` 与 squash 测试近似；staging 测试同名不同断言（RAR 无法判定上界）；RAW 独有 6 项（bypass/reader_guard/intra_uop/oldest_wins/merged_call/cbo），RAR 独有 4 项（per_cflow/age_key/association/lifetime） | RAR:157,163,167 / RAW:155,163,166,167 |
| §7 delta / `[g-*]` 表 | 近似重复 | `g-frag1`/`g-12`/`g-PE` 三行两侧同构；整节为 change-history 叙述（template 3f 禁止） | RAR:181–195 / RAW:203,215–217 |
| §8 Open Items | 漂移 | 两块都写"无 open item"；RAR 的 G-37 条目声称"No new mechanism"，但其容量 `RarP0Slots` 仍未定（F-12） | RAR:199–201 / RAW:228–234 |

**合并结论**：两块**应维持两个文件**（检测驱动方向相反、age 空间不同、key 与 `num_w_delay` 不同、修复语义相反 preserve-vs-inclusive、输出路由 W8-vs-W7），**但必须先上提一份共享上位契约**——自然落点是 `LSQv2_LQSupport_SubBlock_Spec.md`（它已是 squash-mark 规则 §3.6 的声明 home）：把 (1) `squash_cancel`/mark-not-free 契约、(2) registration↔`revoke` 的 alloc_id 回显契约（H17 的法则化）、(3) "staged, never dropped" 扫描阵列契约（容量 = 该结构 arrival census）、(4) liveness gate 的局部应用模板、(5) `*_full` margin 与 call 级 atomic admission 契约、(6) §1 widths/Variant/throughput boilerplate，共六类上提；两块 §0/§1/§3/§4 只留引用 + 本块特定指针（哪些 gate 读 marked、census 数字、各自测试）。

---

### F-01. RAR 同一次 call 内 sibling cflow 对同周期 query 不可见，H18 所要的场景按文本抓不到
- 严重度: Blocker
- 类别: 1, 5, 10
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:113 / §3.4；同文件:115 / §3.4；同文件:136 / §4 visibility matrix；同文件:160 / §6 `test_age_key_uop.py`；同文件:122 / §3.5
- 证据:
  > §3.4: "the scan ... reads **committed** CAM/released state (this cycle's release marking excluded)"；§3.4: "two uops of one vector load **routinely** hash to the same key"；§4: "a load registered at N is invisible to a query at N — the intended scenario cannot hit this (the older load executes later than the younger's registration by construction)"；§3.5: "a vector uop whose cflows reach s2 in **the same pass** — up to `LoadPorts` registrations in one call"
- 问题: H18 的动机正是"同一指令内，较 younger cflow 先读到旧值、较 older cflow 后读到新值"。但同一 `alloc_and_query` call 的全部注册都落在 edge N（§3.4/§4），older cflow 若在本周期被 scan，其 `match_mask` 只看 committed 状态，看不到同 call 注册的 younger sibling，因此该违规永不触发；§4 用"older load 必然晚于 younger 注册"论证豁免，而同 pass 的 cflow 恰恰同时注册。§6 又把该 case 写成强制测试，规范与测试义务直接对撞，按文本实现无法通过自己的测试。
- 建议: 在 §3.4/§4 增加同 call 内的可见性规则，二选一并写明：(a) 同一 call 的 queries 一律推迟到 N+1 起 scan（即 first-cleared 只属于上一周期的 entries）；或 (b) scan 时把本 call 的 pending 注册按 `lq_idx` 顺序参与匹配（同 RAW §3.3 #1 的 same-pass bypass 形状）。同时把 §4 的"the intended scenario cannot hit this"改写为对同 pass cflow 的显式处置，`test_age_key_uop.py` 增加同 call sibling 用例。此规则属 RAR 独有（RAW 无 load 侧自匹配需求），不上提。

### F-02. RAW 的 P1 单 slot/cycle 与 §3.3 #5 same-cycle oldest-wins + parent 无条件 drop 同 class retry 组合会漏掉 anchored-at-older-load 的 nuke
- 严重度: Blocker
- 类别: 1, 5, 10
- 位置: LSQv2_LoadQueueRAW_SubBlock_Spec.md:119 / §3.3 #5；同文件:116 / §3.3 P1；同文件:85 / §2 `nuke_pipe`；同文件:126 / §3.4；同文件:161 / §6 `test_oldest_wins.py`
- 证据:
  > #5: "the contributing producers' P3 results merge oldest-wins; the loser is **dropped, not held**"；P1: "whose P1 admission is **one `p0` slot per cycle**"；§2: "`nuke_pipe.p1`/`p2` stay single registers (at most one P1 result and one fired nuke per cycle)"；§3.4: "a same-class RAW retry while RAW is pending is dropped only because its window is provably covered (the inclusive-squash anchor law — every **younger** violation is inside the pending nuke's window)"
- 问题: 一旦 contributor 被 staging 到不同周期，就不存在"same-cycle merge"，每个周期只有一个 store slot 的检测结果，其 anchor 只是**该 store** 匹配到的最老 load。第二个 slot 匹配的更老 load 会以"同 class retry"身份到达 parent（LSQParentCL §3.5 明确 "RAW always" drop），而 pending nuke 的窗口只覆盖**更年轻**的 violator（§3.4 的括号自己承认了这一点），older violating load 既不被 squash 也不被重查 ⇒ 漏 nuke、旧值可提交。§3.3 #5 的括号证据本身是残句（"both loads are younger than the winning store..."），未定义跨 contributor 的全局最老选择。
- 建议: 两选一，明确写入 §3.3 #5/§3.4：(i) 把 oldest-wins 从"P3 same-cycle merge"改为"跨 staged contributor 的 pending-oldest 寄存器"（staging 期间累积候选并只发全局最老者）；或 (ii) 沿用 parent §3.5 对 RAR 已采用的规则形态——同 class retry 仅在其 anchor **older-or-equal** 时才被 drop，否则 held 再发（此时 RAW 与 RAR 的 drop 条件应上提为共享契约的一条）。同时补 §6 用例：两个 store slot 分别命中 L_old/L_young，断言 nuke 来自 L_old。

### F-03. RAW 的 store 侧 arrival 速率高于 P1 服务速率，`nuke_pipe.p0` 满时无任何规则，与 "nothing is dropped" 直接冲突
- 严重度: Blocker
- 类别: 1, 3, 5
- 位置: LSQv2_LoadQueueRAW_SubBlock_Spec.md:111 / §3.3 intro（三 site census 与 SUM）；同文件:85 / §2 `nuke_pipe.p0[]`；同文件:64 / §1.4 `raw_full`
- 证据:
  > "site 1 `storeAddrPorts + VStoreAddrPorts` + site 2 `DcacheWritePorts + storeAddrPorts + VStoreAddrPorts` + site 3 `storeAddrPorts + VStoreAddrPorts + 1` = ... **11**"；"A contributor beyond the currently-issued slots is **staged** ... the pipeline is therefore **throughput-1-per-cycle with a staging depth**"；"so **nothing is dropped**"；`raw_full` = "FreeList `empty`"
- 问题: 合法 arrival 峰值 11/cycle（三个 site 之和），服务率 1/cycle，`P0Slots = 18` 只是**深度**而非速率——文中"capacity dominates the derived arrival"混淆了深度与速率。两到三周期突发即可填满阵列；填满后 §1.1 仍声明 "1 call" 必须被接受，而没有任何 backpressure、拒绝、drop 或 assert 规则（`raw_full` 只回压 load 侧的 `register`，store 侧无任何消费端）。"nothing is dropped" 与容量有限在文本内不可同时成立。
- 建议: 给出闭合规则，任选其一但必须写明：(a) store 侧 credit/backpressure（新增到 §1.1 的 per-cycle bound 或 §1.4 的一个 store 侧 full read，并说明 PSQ/StoreUnit 谁消费）；(b) 把 P1 宽度提到 ≥ 三 site arrival 之和并同步 §4 的 N+3 表述；(c) p0 满 ⇒ 硬 assert + 明确 drop 及其安全论证（须回到 F-02 的 oldest 覆盖问题）。同时把该"staged array 容量必须 ≥ 每周期 arrival"关系上提到共享契约（LQSupport），RAR 侧按同一关系复核（见 F-12）。

### F-04. `slot` 域与 `resp`/`resp_buf` 的生命周期、clear 规则全部未定义；RAR 的 staged response 写回存在跨 call 别名风险
- 严重度: Major
- 类别: 3, 4, 6
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:43 / §1.1；同文件:50 / §1.2；同文件:80 / §2 `resp_buf[slot]`；同文件:113 / §3.4；LSQv2_LoadQueueRAW_SubBlock_Spec.md:45 / §1.1；同文件:52 / §1.2；同文件:86 / §2 `state_raw_resp`
- 证据:
  > RAR §1.1 payload "`(slot, lq_idx, ...)`"；§1.2 "`resp[slot] = (alloc_id: RarIdxW or None, violation: bool)` ... a **staged** query answers the cycle after **its own** scan"；§2 "`resp_buf[slot]` | invalid | ... **written when that query is scanned**"；RAW §1.2 "`resp[slot] = (alloc_id: RawIdxW or None, nacked: bool)`"
- 问题: 三个文件的 payload 表（含 parent W3）都以 `slot` 作为响应索引，但没有一处定义 `slot` 的取值集合、producer 与唯一性范围。RAR 的响应在 call 之后若干周期才写入，若 `slot` 是每 call 复用的 0…LoadPorts−1 索引，则后续 call 的同序号会覆盖/串扰尚未读走的 pass；同时 §2 的 `resp_buf` 只写"written when scanned"，没有任何置 invalid/clear 的规则（谁清、何时清），"invalid" reset 值无法维持。RAW 因为是纯 1 周期寄存器（§1.2 "valid the cycle after the call"）风险小，但同样缺 clear 规则。
- 建议: 上提为共享契约：`slot` := 该 pass 的稳定 id（建议直接采用 LoadUnit 的 `lrq_entry_id`，与 ADR §20 G-41 的 `cflow_hint` 同构），并在两块 §2 各补一行 set/clear（写于 scan/上一周期，被 caller 读走或本 pass 被 replay/kill 时置 invalid）。同时 `alloc_id ... or None` 需要带外 valid 位编码（`RarIdxW`/`RawIdxW` 在 Block §2 只是 entry index 宽度），两块统一写法。

### F-05. `release(pa)` 不带 `tid`，与 per-thread 状态和 §3.2 的"all entries"mask 三者互斥
- 严重度: Major
- 类别: 1, 3
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:44 / §1.1 `release`；同文件:68 / §2 per-thread；同文件:97 / §3.2
- 证据:
  > §1.1: "`release` | Parent, E1 route (Block §3.2) | `(pa)` | 1 call"；§2: "Per-thread (v1 partitioning): `state_rar[tid] = {...}`"；§3.2: "compute the exact-match mask `release_mmask[i] = allocated[i] ∧ key_match(...)` over all entries"
- 问题: 同文件另外三个 port（`alloc_and_query`/`revoke`/`squash_cancel`）payload 首位都是 `tid`，唯独 `release` 没有；而状态是 `state_rar[tid]`、mask 又写"all entries"。多 thread 下 release 究竟只标本 thread、还是广播所有 thread 未定——标错 thread 会造出伪 `flushAfter`（可容），漏标则直接漏检（不可容）。§6 `test_release_marking.py` 也没有 thread-scope 用例。
- 建议: 二选一并同步 Block §3.2 的 E1 措辞：(a) payload 补 `tid`（v1 `snoop_inv(addr, is_resp)` 若确无 tid，则记为有意的 port 扩展并说明 producer）；(b) 明确"广播所有 thread 的 entries"为规范行为，把 §3.2 公式改为 `∀tid: allocated[tid][i] ∧ ...`，并在 §6 加多 thread 用例。

### F-06. RAR 的 liveness gate 所需信息（VLQ entry 的 allocated 位）在 §1 没有任何来源；RAW 的对应 read 也未进 §1
- 严重度: Major
- 类别: 4, 3, 8
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:107 / §3.3；同文件:54–58 / §1.3；LSQv2_LoadQueueRAW_SubBlock_Spec.md:113 / §3.3 P0；同文件:60–67 / §1.4；同文件:107 / §3.2 #4
- 证据:
  > RAR §3.3: "the compare in #1 ... is gated — **the target VLQ entry's valid/`allocated` bit is read first** (one bit-read per compare)"；RAR §1.3 只有三行：`rar_full`、`free_count`、`ld_wb_ptr`；RAW §3.3 #1: "read **the target VSQ entry's `allocated` bit first** ... via the VSQ's §1.3 export"，而 §1.4 表只有 `raw_full`/`free_count`/`st_addr_ready_frontier`/`visibility_frontier`
- 问题: 检测所需信息不闭合。RAR 侧：VLQ §1.3 导出的只有 `ld_wb_ptr`、`free_count`、`valid_count`、`empty`、`full`、`recovering`、`enq_ptr`，**没有**按 index 读 per-entry allocated 的通道；因此 §3.3 的 gate 无法构造。RAW 侧：VSQ §1.3 有 `vsq_id_of(...) / entry fields` 一行（含糊但未点名 `allocated`），至少"有名可循"，但 RAW §1 仍未把该 read（以及 §0 要求 P0–P3 每站读的 `reader_guard`）列为 §1 的行，违反 Variant B "§1 是边界 wire 的唯一完整清单"。
- 建议: 在 RAR §1.3 增一行 `vlq_allocated(lq_idx)`（home 定为 VLQ §1.3，并同步 VLQ 导出表）；在 RAW §1.4 增两行：`vsq_allocated(vsq_id)`、`reader_guard(psq/orb_idx)`（后者已声明走 parent §1.2a mesh）。并把"gate 需要哪个 read"写成共享契约的一部分（见对照表建议），避免两块继续各说一半。

### F-07. RAR §3.1 #4 的 per-req Nack 与 §3.5 的 "admitted whole or Nacked whole" 冲突；RAW 完全没有 call 级 admission 规则
- 严重度: Major
- 类别: 1, 3, 6
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:92 / §3.1 #4；同文件:122 / §3.5；同文件:92 / §3.1 #4（`offset`）；LSQv2_LoadQueueRAW_SubBlock_Spec.md:98 / §3.1 #4；同文件:52 / §1.2
- 证据:
  > RAR §3.1 #4: "if `need_enqueue ∧ ¬free_list.can_allocate(offset)` → the request Nacks (`alloc_id = None`)"；§3.5: "up to `LoadPorts` registrations in one call) must be **admitted whole or Nacked whole**; with fewer than `LoadPorts` slots free, a first cflow would allocate and the rest Nack, spinning"；RAW §3.1 #4: "`need_enqueue ∧ free_list.empty` ... → **per-req Nack**"；RAW §1.2: "None if the req was a Nack, i.e. `need_enqueue ∧ ¬free_list.can_allocate`"
- 问题: RAR 一处把判定粒度放在单 req（可部分成功），另一处把粒度放在整个 call（原子）——两条规范性陈述不可同时成立，且 `offset` 全文未定义（是 req 在 call 中的序号？由谁给出？）。RAW 更弱：§1.2 用 `can_allocate`（无 offset），§3.1 #4 用 `free_list.empty`，两个判据不同，且没有任何"一 call 多 req 时部分分配谁成功"的规则。
- 建议: 定一条共享契约：call 级 atomic admission（`count ≤ 可用 slot` 才整 call 注册，否则整 call Nack，与 LQSupport `do_allocate(count)` 对齐），并把"哪一 req 拿到哪个 slot"写成显式 offset。RAR 保留 `2 × LoadPorts` margin 的块特定论证（与 non-prealloc 精确判定自洽），RAW 的判据改用同一 margin 形式（见 F-08）。

### F-08. RAW `raw_full = FreeList empty` 违反 LQSupport 对 prealloc 消费者的 headroom 规范
- 严重度: Major
- 类别: 2, 3
- 位置: LSQv2_LoadQueueRAW_SubBlock_Spec.md:64 / §1.4；同文件:98 / §3.1 #4；同文件:30 / §0 LQSupport bullet；LSQv2_LoadQueueRAR_SubBlock_Spec.md:56 / §1.3；同文件:122 / §3.5
- 证据:
  > RAW §1.4: "`raw_full` ... | FreeList `empty` (prealloc: registered judgment, one cycle conservative)"；LQSupport §1.1: "**Pre-alloc mode** (`enable_pre_alloc=True` for RAW **only**) ... a prealloc consumer **must leave headroom** rather than judge fullness exactly (RAR uses the exact combinational form)"；RAR §3.5: "`rar_full = free_count < 2 × LoadPorts` — the margin is load-bearing, not paranoia"
- 问题: RAW 恰恰是唯一被要求留 headroom 的消费者，却把 full 判成"一个 slot 不剩"，并在 §3.1 #4 用它做 per-req Nack 判据。后果：一 call 内第 k 个 req 到达时 committed 判定可能已过期，块内既无 `can_allocate(offset)` 也无 margin，要么 over-allocate（FreeList 双发同一 slot，触发 RAR §3.1 #5 那类 assert），要么 Nack 集合不确定。姊妹块在同一问题上一个是自洽的、一个是裸判据，属危险漂移。
- 建议: RAW 改为 `raw_full = free_count < LoadPorts`（或 `2 ×`，与 margin 语义一致）并把 §3.1 #4 的判据统一到 `can_allocate(offset)`；两条一起收进共享 admission 契约（F-07），块内只留"prealloc 需 headroom ⇒ 本块取 X"的一句。

### F-09. `¬same-cycle-cancel` 出现在两块的注册条件和两块的强制测试里，但无定义、无输入
- 严重度: Major
- 类别: 3, 4, 6
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:89 / §3.1 #1；同文件:157 / §6；LSQv2_LoadQueueRAW_SubBlock_Spec.md:94 / §3.1 #1；同文件:155 / §6
- 证据:
  > RAR: "`need_enqueue = req.valid ∧ is_after(req.lq_idx, ld_wb_ptr) ∧ ¬same-cycle-cancel`"；§6: "same-cycle-cancel suppressed"；RAW: "`need_enqueue = req.valid ∧ is_before(visibility_frontier, req.sq_snap) ∧ ¬same-cycle-cancel`"；§6: "same-cycle-cancel suppressed"
- 问题: 该 conjunct 既不在 §1 payload、也不在 §1.3/§1.4 的 combinational reads、也不在 §2 的状态里；唯一可能承载它的是 `pending_squash_cancel`（§4 step 1）或 VLQ/VSQ 的 `recovering`，两块都没选、都没定义。测试义务要求"suppressed"，但抑制条件本身不存在，实现者只能猜。
- 建议: 定义唯一形态（建议：本周期 `pending_squash_cancel` 的 range 命中该 req 的 `rob_idx` ⇒ 不注册），写入共享契约一次，两块 §3.1 #1 只引用；§6 用例据此可写（同 call 的 mark 与 alloc 的先后由 §4 intra-pass order 决定，须一并点明）。

### F-10. `data_valid` 的 s2 语义全文无定义，导致 born-released fold 与 `test_born_released_fold.py` 不可判定
- 严重度: Major
- 类别: 3, 4
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:43 / §1.1；同文件:91 / §3.1 #3；同文件:159 / §6；（同词见 LSQv2_LSQParentCL_SubBlock_Spec.md:64 W3 行、LSQv2_LoadUnit_SubBlock_Spec.md:76）
- 证据:
  > §3.1 #3: "`released₀ = is_nc_or_device ∨ (data_valid ∧ (release line-matches this cycle ∨ last cycle))` ... `data_valid` is required in the fold (**a cflow that has not read yet** will read post-refill data — no violation possible from pre-read releases)"
- 问题: 注册发生在 s2（§0 §14 G-4 明文 "born at the LoadUnit s2 `alloc_and_query`"），此时本 pass 尚未读数据；若 `data_valid` 表示"已读到数据"则恒 False，fold 对 cacheable load 永不生效，§3.1 #3 与 §6 的 release-at-alloc-cycle 用例直接不可满足；若表示别的（未被 mask off？非 fault？非 Nack？），文件从未说明。该字段只在 parent W3 与 LoadUnit 的 payload 引用中被原样搬运，整个 load 路径无定义。另注意 Block §2 的 frontier 正名里有 `data_ready`，与本 `data_valid` 极易混。
- 建议: 在 §1.1 该行给出 `data_valid` 的完整定义（值域、producer 字段、取值时点），并显式与 RAW 的 `entries[i].datavalid`（optimistic、True-born）作术语区分（建议改名 `will_read_data` / `has_data_outcome`）。

### F-11. squash "logically dead at the mark" 所需的 `marked` 位（RAW 另需 `flushed`/`revoking_this_cycle`）在两块的 §2 都没有状态行，§3 的死亡判据只用 `allocated` ⇒ 规则自相矛盾
- 严重度: Major
- 类别: 4, 1, 3
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:97 / §3.2；同文件:104 / §3.3 #2；同文件:113 / §3.4；LSQv2_LoadQueueRAW_SubBlock_Spec.md:113 / §3.3 P0；同文件:105 / §3.2 #2；同文件:76–86 / §2 全表
- 证据:
  > RAW §3.3 P0: "`need_check[i] = allocated[i] ∧ is_after(entries[i].sq_snap, S.vsq_id) ∧ datavalid[i] ∧ ¬**flushed[i]** ∧ ¬**revoking_this_cycle[i]**`"（§2 表内两者皆无行）；RAW §3.2 #2: "dead to every test ... §3.3's P0 `allocated[i]` candidate gate"；RAR §3.3 #2: "no marked registration can match, be marked, or answer a query"，但 §3.4 的 `match_mask[i] = allocated[i] ∧ ...` 与 §3.2 的 `release_mmask[i] = allocated[i] ∧ ...` 都只看 `allocated`
- 问题: mark 与 physical free 之间至少隔 `⌈k/free_width⌉` 个 drain 周期（FL-2），此窗口内 `allocated[i]` 仍为 True。两块都声称"marked 即对所有测试死亡"，但给出的判据公式里没有 mark 位 ⇒ 被 mark 的 registration 仍会被 release 标记、仍会命中 query（RAR）或进入 `need_check`（RAW）。RAW 还额外在公式里用了两个从未声明的位，其中 `revoking_this_cycle` 本质是 transient（同周期），`flushed` 本质就是缺的 mark 位。
- 建议: 两块 §2 各补 `marked[i]`（W13 mark 置位、drain 清），并把 §3.2/§3.3/§3.4 三处公式统一改成 `allocated[i] ∧ ¬marked[i]`；RAW 另声明 `revoking_this_cycle` 为 §3.3 内的 transient（非 state_*）。共享契约里给出"mark 位 + 每个 gate 的读法"模板，两块只列本块 gate 清单。

### F-12. `RarP0Slots` 只有下界、无值、无 Block §2 row；§4 的延迟上界与 `test_staged_query.py` 因此不可判定（RAW 同机制已给完整推导）
- 严重度: Major
- 类别: 3, 8, 6
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:81 / §2 `rar_p0[]`；同文件:128 / §4；同文件:163 / §6；同文件:201 / §8；对照 LSQv2_LoadQueueRAW_SubBlock_Spec.md:85,111
- 证据:
  > RAR §2: "`rar_p0[0 … RarP0Slots−1]` with **`RarP0Slots ≥ LoadPorts`** (the one-call worst case)"；§4: "≤ N+1+RarP0Slots−1"；§8: "RULED — ... No new mechanism."；RAW §2: "`P0Slots = MaxFlowNum + storeAddrPorts` ... = `16 + 2` = **18 ≥ 11 at both tiers**"；RAR §0: "V13 / I2: ... **no local constants**"
- 问题: Block §2 自declared "single source of every constant"，`RarP0Slots` 在全 spec 集里只出现在本文件、无 row、无数值，只剩一个不等式；于是 §4 的最坏延迟、§6 `test_staged_query.py` 的"确定性 scan order/上界断言"都不可计算，且与 §0 "no local constants" 自我矛盾。姊妹块 RAW 对同一机制给了公式 + 支配证明，RAR 侧 §8 却宣称"已 RULED、无新机制"，是最典型的措辞近似语义漂移。
- 建议: 把"scan array 容量 = 本结构 arrival census 的上界"上提为共享契约（LQSupport），RAR 在其中填自己的 census（load 侧 arrival ≤ `LoadPorts`/cycle，且须处理 parked pass 的重复 query，见 F-16）以得到具体值，并在 Block §2 增 `RarP0Slots` row；§4/§6 改用该值。命名统一（`RarP0Slots` 与 `P0Slots` 应为一个共享符号 + 块特定取值）。

### F-13. §2 状态清单与 §4 提交清单不闭合：`alloc_ret` 全文只出现一次；`rar_p0`/`p0_occupied`/`p0_age` 不在 @update_ff 提交列表；RAW 的 4 个 stage 对 3 个寄存器（`nuke_out` 归属不明）
- 严重度: Major
- 类别: 4, 10, 3
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:68 / §2 tuple；同文件:134 / §4 intra-pass；LSQv2_LoadQueueRAW_SubBlock_Spec.md:85 / §2 `nuke_pipe.p0/p1/p2`；同文件:111–119 / §3.3 P0–P3；同文件:137 / §4 matched-delay
- 证据:
  > RAR §2: "`state_rar[tid] = { entries, free_list, last_release, resp_buf, alloc_ret }`"（`alloc_ret` 全文仅此一处，无 field row、无任何规则）；RAR §4 (5): "`@update_ff` commits entries/FreeList/`resp_buf`/`last_release`"（无 `rar_p0`）；RAW §2: "`nuke_pipe.p0/p1/p2`" vs §3.3 "P0 ... P1 ... P2 ... **P3 (fire, cycle N+3)**"
- 问题: 模板要求"§2 每个状态都有类型/索引/变更纪律，§3 提到的每个结构在 §4 有提交点"。`alloc_ret` 是不可构造的悬空成员；staged 阵列作为状态却没有提交/清空步骤，det=1 的 scan 顺序无法保证。RAW 的 P0–P3 四级与 p0/p1/p2 三级寄存器对不上，`nuke_out`（§1.3 标 registered）到底是哪一级 FF 的输出没有交代，直接影响 FF 数量与 §4 的 N+3 到底是"3 级延迟"还是"4 级延迟"。
- 建议: 删 `alloc_ret`（若本意为 §1.2 的 alloc 返回，就合并进 `resp_buf` 行）；§4 intra-pass 补 p0 阵列的 occupy/advance/clear 步骤与提交；RAW 明确 stage↔register 映射（p0/p1/p2/`nuke_out_reg`），并在 §4 用一句话固定 `nuke_out.valid` 的可观察周期。

### F-14. RAR §4 "violation detect (s2 query) → `violation_signal` = s3 = N+1" 与本文件 staged-迟到响应矛盾，§0 的 "2-cycle detection reproduced exactly" 措辞随之失真
- 严重度: Major
- 类别: 10, 1
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:131 / §4；同文件:128 / §4 第一行；同文件:113 / §3.4；同文件:33 / §0 XS fidelity
- 证据:
  > §4 行 1: "the **staged** query readable the cycle after **its own** scan"；§4 行 4: "violation detect (s2 query) → `violation_signal` asserted | s3 = N+1"；§0: "the hash, match semantics, the release-fold initial value, the conservative full threshold, and the **2-cycle detection are reproduced exactly**"
- 问题: §3.4/G-37 已把响应从"s2+1"改成"scan+1"（上界 N+1+RarP0Slots−1），§4 的两行仍互相矛盾；§0 的 "reproduced exactly" 作为 XS 保真声明因此不成立（同周期最多 1 个 first-cleared，其余全部迟到）。RAW 在同一改造下已把 §4 行改写为 per-contributor + `≤ N+3+P0Slots−1`，RAR 只改了第一行、漏了第四行 —— 同一修正的半落地，属漂移。
- 建议: §4 第四行改为"从该 query 的 **scan** 周期起 +1（LoadUnit 在同一读到的周期发）"，§0 的 fidelity 声明限定为 "for the first-cleared query"。

### F-15. Nack 的判定者与传递通道三处不一致：`*_full` 的声明消费者（LoadUnit）在其 §1 无对应 read，parent W3 又标 "combinational within the pass"
- 严重度: Major
- 类别: 2, 3, 4
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:56 / §1.3；同文件:64 / §1.4 Latency rationale；同文件:92 / §3.1 #4；LSQv2_LoadQueueRAW_SubBlock_Spec.md:64 / §1.4；同文件:45 / §1.1 "Combinational per-req Nack"；同文件:69,135 / §1.4 rationale、§4
- 证据:
  > RAR §1.4: "allocation must check FreeList combinationally at s2 (**a Nack must be known at s2** so the load goes to LRQ with `C_RAR`, **not to s3**)"；但 §1.2/§3.1 #4 把 Nack 结果放进 s3 才读的 `resp[slot]`；RAW §1.1: "Combinational per-req Nack (FreeList prealloc judgment) → the cflow goes to LRQ replay with `C_RAW`"，而 §4 "Nack (`register`) | combinational, same cycle" 无任何端口/返回通道；LSQv2_LoadUnit_SubBlock_Spec.md:90–92 的 §1.3 combinational reads 无 `rar_full`/`raw_full`，§3.4 step 2 只说 "Nacks latch (`C_RAR`/`C_RAW`)"
- 问题: 到底"块判 Nack 并同周期返回 per-req 结果"还是"caller 读 full 自行判"没有唯一答案：前者需要两块都声明一个组合返回通道（现无），后者需要 LoadUnit 声明 read（现无），而 RAR 把结果放进 registered resp 又与"not to s3"自我否定。两块在这一点上各说一半、拼不起来。
- 建议: 上提共享契约一条：Callee 在 `@update_once` 内以 `pending_*` payload + committed FreeList 形成 **同周期 per-req nack 向量**，作为 callee 的组合返回（并在 LoadUnit §1.3 增对应 read 行）；两块 §1.2 的 registered `nacked` 位保留为"给测试/迟到读用"，§1.4 rationale 改写。

### F-16. 被 replay/kill 的 pass 其 staged query 无作废规则；"in-flight queries drop their responses" 只写在 §6 测试里
- 严重度: Major
- 类别: 5, 4
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:113 / §3.4；同文件:80 / §2；同文件:167 / §6 `test_redirect_and_squash.py`；对照 LSQv2_LoadUnit_SubBlock_Spec.md:160（row 3 "Any RAR `resp` this cycle is dropped (the re-execution re-queries)"）
- 证据:
  > §3.1 #4: "the query for this cflow is **still answered** ... a Nack does not suppress the violation check already due"；§6: "in-flight queries of squashed cflows **drop their responses (LoadUnit suppresses)**"；§3.4/§2: staged query "is scanned on a later cycle"，无任何作废条款
- 问题: 一个 pass 在 s2 把 query 送进 `rar_p0`、随后因 row 3（replay）或 row 1（kill）在 s3 结束，其 staged query 仍会在之后若干周期被 scan 并写 `resp_buf`；规范正文既没定义该 orphan 写入是否发生、也没定义 slot 复用后的归属，只在测试行里以"LoadUnit suppresses"一笔带过（规范性内容放错层）。与 F-04 的 slot 别名问题同源，且 RAR §3.1 #4 的"still answered"在下游被 LoadUnit row 3 直接抵消。
- 建议: 在 §3.4 增加规范性作废规则：staged query 携带 pass epoch（建议即 `lrq_entry_id`），scan 时若该 pass 已离场则丢弃写入并释放 slot；§6 相应改为对该规则的验证义务，而非引入新行为。

### F-17. 已在别处声明 home 的规则被整段重述：`squash_cancel` 行、W13/G-42 段、free-law 开头、FL-2 行、§1 widths 前言、Variant 行（8 段逐字相同 + 5 段 >0.85）
- 严重度: Major
- 类别: 6, 7, 8
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:15,31,37,46,101,104,132；LSQv2_LoadQueueRAW_SubBlock_Spec.md:15,33,39,48,102,105,134；home：LSQv2_LQSupport_SubBlock_Spec.md:128（§3.6）
- 证据:
  > LQSupport §3.6: "RAR §0/§1.1 and RAW §0/§1.1 **cite this section and state only their structure-specific pointers**"；两文件的 `squash_cancel` 行经 § 号归一后**逐字一致**（ratio 1.000）；"An entry is **logically dead at its release's mark** (ADR §20 G-42 ...; cited, not restated)." 两处逐字一致，随后各自又重述了整条 mark 法
- 问题: 文本自称"cited, not restated"，实际是"both cited and restated"，且两块的重述互为第二副本。这类重复是本单元发现的全部漂移（F-07/F-08/F-11/F-12/F-14）的根源：任何一条规则只在一侧被更新。同时两块重述的 home 已由 LQSupport 明确认领，属结构性越权。
- 建议: 两块的 §1.1 `squash_cancel` 行删至一行引用（`(tid, boundary_rob_idx, include_inst)` — home: LQSupport §3.6 + Parent §3.2 order 4）；§0 的 W13 bullet 删至引用 + 本块 §x 指针；§3 的 free-law 开头段删至"本块的 free arms 见 #1–#4，mark 语义引 §3.6"；§4 的 FL-2 行保留（表格行，代价低）但去掉重复论证；`Variant` 行与 §1 widths 前言上提到共享契约（并顺带删掉错误的 §9.2 引用）。

### F-18. 同一 "staged, never dropped" 机制在两块的三处描述用了不同符号、不同容量定义、不同延迟表达式，且 §7/§8 再各复述一次
- 严重度: Major
- 类别: 6, 7, 9
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:81 / §2；同文件:113 / §3.4；同文件:128 / §4；同文件:163 / §6；同文件:184 / §7；同文件:201 / §8；LSQv2_LoadQueueRAW_SubBlock_Spec.md:85 / §2；同文件:111 / §3.3 intro；同文件:133 / §4；同文件:167 / §6；同文件:207 / §7
- 证据:
  > RAR §2: "the RAW `nuke_pipe.p0[]` mirror, RAW §2/H16"；RAW §3.4: "This mirrors the mechanism this set already ruled for the identical shape in RAW"; RAR 侧符号为 `rar_p0` / `RarP0Slots`，RAW 侧为 `nuke_pipe.p0[]` / `P0Slots`
- 问题: 一个机制两套命名、两套容量来源（一个不等式、一个公式+证明）、两套延迟表达式（`≤ N+1+RarP0Slots−1` vs `≤ N+3+P0Slots−1`），并在 §2/§3/§4/§6/§7/§8 六处各复述。RAR §2 还用"back-pressure ⇒ arrival falls to scan rate"替代容量证明，而该论证的前提（parked pass 不重复 query）并不由 RAR 自己保证（见 F-16）。
- 建议: 上提为共享节（建议 LQSupport 新增 "§3.7 Scan/staging array contract"），定义符号 `ScanArraySlots`、容量 = 本结构 arrival census、per-cycle service 宽度、`p0_age` 决定的确定性顺序、迟到响应与作废规则；两块各自只填一行 census 与 stage 偏移量。

### F-19. liveness gate 的"局部应用"在两块给出不同目标、不同动作、不同顺序，且都声称 home 在他处
- 严重度: Major
- 类别: 6, 1, 9
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:107 / §3.3；LSQv2_LoadQueueRAW_SubBlock_Spec.md:107 / §3.2 #4；同文件:113 / §3.3 P0；（home 声明：ADR §20 G-18 (2)）
- 证据:
  > RAR: "the compare in #1 (`deq_not_block` on `entries[i].lq_idx`) is gated — **the target VLQ entry's** valid/`allocated` bit is read first ... a stale target **RELEASES THE REGISTRATION** instead of being compared (**the same free as `deq_not_block`**), checked **before** `is_before(...)` ... Same rule at the other carriers' sites: VSQ §3.3b, LRQ §3.2, StoreSet §3, **RAW §3.3**, LoadUnit §3.3"；RAW #4: "**Stale target** ... `entries[i].sq_snap`'s target **VSQ entry** is no longer `allocated` ... **This arm is the gate's counterpart, not a second gate**"
- 问题: 同一条 ADR 规则被两份"local application"各自重写：目标队列不同（VLQ vs VSQ）、动作定位不同（"same free as #1" vs "独立的 #4 free arm"）、施加位置不同（RAR 只在 §3.3 的 compare 前；RAW 在 §3.3 P0 **和** §3.3 #1 的 bypass req 上都施加）。加上 RAR 的 gate 没有信息源（F-06），这是"措辞近似但语义已漂移"最典型的样本，实现者按任一侧写都会在另一侧失配。
- 建议: 唯一 home 定为 ADR §20 G-18(2)（或 Block §0），共享契约给出模板一行："gate(队列 Q, id 字段, 动作 = 走本块既有 free arm, 顺序 = 任何 age compare 之前)"；两块只填 `Q = VLQ|VSQ` 与本块 free arm 的 §号，并明确 bypass 是否受 gate（RAW 现在受，须与 F-27 一起定）。

### F-20. RAR §3.1 #5 的 hard-raise assert 与紧随其后的解释自相矛盾，且 RAW 无对应条款
- 严重度: Major
- 类别: 1, 3
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:93 / §3.1 #5
- 证据:
  > "**Asserts (hard raise):** the folded release match uses the exact 16-bit key equality ...; a double-allocate of one FreeList slot; **an `alloc_and_query` arriving while recovering (parent NACKs dispatch, not execute — execute continues; this assert is a backstop)**"
- 问题: 括号自己说明"parent 只 NACK dispatch、execute 继续"，即 recovery 期间到达 `alloc_and_query` 是**合法且必然**发生的事件，却被列为 hard raise ⇒ 按文本实现会常发异常。第一条"assert"也不是可断言的不变式（它是机制描述）。另外 `recovering` 在 RAR §1 无任何 read 来源（见 F-06），该 assert 连条件都不可观测。
- 建议: 删该 assert 或改为规则："recovery 期间到达的 `alloc_and_query` 正常处理（注册条件仍由 §3.1 #1 判定），但不得对 recovering 期的 pass 产生新的 `C_RAR` Nack"——并把 `recovering` 作为 read 显式列入 §1.3；把第一条改写为真不变式（"folded release match 只使用 exact 16-bit key，不使用全 PA"）。

### F-21. 两块的 `entries[i].uop_idx` 在本块已无读者（write-only 状态），RAW 的 store payload `rob_idx` 与 §0 的理由直接冲突
- 严重度: Minor
- 类别: 7, 1, 6
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:73 / §2；同文件:43 / §1.1；LSQv2_LoadQueueRAW_SubBlock_Spec.md:78 / §2；同文件:24 / §0 MC-13；同文件:46 / §1.1；同文件:126 / §3.4；同文件:79 / §2 `lq_idx`(debug)
- 证据:
  > RAW §0: "The `rob_idx` payload field is **NOT deleted** by this (**it stays for the oldest-select tie-break and the anchor** ...)"；RAW §3.4: "it remains in `store_addr_writeback`'s §1.1 slot tuple, **where neither the guard nor the age key reads it**"；两块 §2: "`uop_idx` ... **no longer consumed by any squash test here** ... the M18 discriminator **the LoadUnit latches into its own pass**"
- 问题: (a) 两块都存储 `uop_idx` 并承认本块无读者，唯一理由是对端 LoadUnit "自己已 latch"——既然对端自带，块内副本即纯冗余；(b) RAW 的 store payload `rob_idx`：§0 给出的保留理由（oldest-select / anchor）实际读的是 **load entry** 的 `rob_idx`，§3.4 已明说 store 侧无人读，两处陈述互相矛盾，字段为死料。RAW §2 的 `lq_idx` 同理（自标 "(debug)" 且无 assert）。
- 建议: 两块删除 `entries[i].uop_idx`（保留 payload pass-through 即可，由 LoadUnit 侧持有）；RAW §0 改正或删该括号理由，并把 `store_addr_writeback` 的 `rob_idx` 一并删除或写明真实消费者。若 `lq_idx` 只作 debug，就明确"debug-only 字段由 config 开关决定是否存在"，避免被当作隐含键。

### F-22. RAW 保留 `st_addr_ready_frontier` 为 "diagnostic/status read only"，无规范消费者、无测试义务
- 严重度: Minor
- 类别: 7, 3
- 位置: LSQv2_LoadQueueRAW_SubBlock_Spec.md:66 / §1.4；同文件:21 / §0；同文件:94,104 / §3.1 #1、§3.2 #1；§6 全节（无对应用例）
- 证据:
  > §1.4: "The store address-ready frontier — **a per-entry-strength condition this spec NO LONGER uses as its registration/release key** ... Retained as a **diagnostic/status read only** (and a cross-check: the visibility frontier is ≤-advanced relative to it)"
- 问题: 一个每周期输入端口，规范层无消费者、§6 无测试，仅靠一句"diagnostic"存活；而"visibility ≤-advanced relative to it"其实是一条可断言的关系，却既没写成 invariant 也没落成测试。冗余接口留在 §1 会误导实现者以为它参与判定。
- 建议: 删该行（parent §3.4 publication 的 diagnostic 归 parent），或把它升格为一条可观测不变式 `is_not_before(visibility_frontier, st_addr_ready_frontier)`（或反向，按定义定）并加 §6 断言用例。二者择一，不要保留"只读不判"的第三态。

### F-23. RAW §3.2 #2 引用不存在的 "§3.1's fold"（从 RAR 抄写未适配）
- 严重度: Minor
- 类别: 4, 6
- 位置: LSQv2_LoadQueueRAW_SubBlock_Spec.md:105 / §3.2 #2
- 证据:
  > "**The mark makes the entry LOGICALLY DEAD at the mark (ADR §20 G-42):** dead to every test the moment it lands — §3.3's P0 `allocated[i]` candidate gate, the P1 match, **§3.1's fold**"
- 问题: RAW §3.1 只有 #1 condition / #2 what-is-stored / #3 optimistic-datavalid / #4 Nack，没有 fold（fold 是 RAR §3.1 #3 的 born-released 机制）。这是两块 squash 段逐字复制（0.895）留下的未落地引用，直接暴露 F-17 的风险：一份文本两处存在，只有一处被更新。
- 建议: 改为 RAW 的实际集合："§3.3 P0 的 `allocated`/`marked` 门、P1 match、以及 same-pass bypass 对本 pass 新 req 的门"。上提共享 mark 法后此错误不会再出现。

### F-24. Variant B 结构符合性：§1 未以 `CallerIfcCL Outputs` 收尾（RAW）、§0 引用不存在的 §9.2、§1 小节标题未按 transport/timing 语法
- 严重度: Minor
- 类别: 8, 9
- 位置: LSQv2_LoadQueueRAW_SubBlock_Spec.md:54–69 / §1；LSQv2_LoadQueueRAR_SubBlock_Spec.md:39–64 / §1；同文件:15；RAW:15
- 证据:
  > 模板 Appendix A #3: "**§1 must end** with an explicit `CallerIfcCL Outputs` subsection"；Appendix A/B 标题语法 `### 1.x {Source} → {Sink}: {name} ({transport}, {timing})`；两块 §0: "this file's §0/§§ structure and **§9.2** follow that declaration"
- 问题: (a) RAW 的 §1 以 "§1.4 Combinational reads" 结尾，其输出面写作 "§1.3 Outputs (registered; parent W7 consumes)"，未标注 transport（CallerIfcCL 还是 registered OutPort），与 RAR 的 "§1.4 CallerIfcCL Outputs" 形成同概念不同结构；(b) 两块 §0 都引用本 Variant B 文件不存在的 §9.2（Variant B 只到 §8）；(c) §1.1–§1.4 的标题未按模板语法标 transport/timing（模板块内表格虽可用，但 3(a) 的 transport 缺失是实质问题）。
- 建议: RAW 补 `### 1.5 CallerIfcCL Outputs` 小节（内容即 `nuke_out`，注明 transport 与 timing，或明确"no CallerIfcCL outputs — 纯 registered OutPort"并把它归入 §1 的接口清单）；两块把 "§9.2" 改为 "§0 Variant 行"或直接删除；§1 各小节补 transport/timing 括注。

### F-25. memoryType 覆盖面两块不一致：RAR 声明 NC/device 是它的 slice，RAW 全文未说 NC/device load cflow 是否注册
- 严重度: Minor
- 类别: 2, 4
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:29 / §0 I3；同文件:90 / §3.1 #2；LSQv2_LoadQueueRAW_SubBlock_Spec.md:23 / §0 §14 G-1(ii)；同文件:94 / §3.1 #1；同文件:46 / §1.1
- 证据:
  > RAR §0: "**I3:** NC/device exemption is **RAR's memoryType slice**"；RAW §0: "a `has_exception`/NC **store** has no address to check, so its check is **vacuously complete**"；RAW §3.1 #1 的注册条件只有 `req.valid ∧ is_before(visibility_frontier, sq_snap) ∧ ¬same-cycle-cancel`
- 问题: RAW 的注册条件不含 memoryType，意味着一个 NC/device 的 at-risk load cflow 仍会注册；而 NC store 永不 fire query ⇒ 该 load 永远不会被更老的 NC store nuke（漏检），却可能被普通 store 误 nuke（过检）。是否由 `C_SO`/`C_ST` 严格序门覆盖，两块都没说；RAR 单方面声称该 slice 归自己，容易被读成"RAW 不需要 memoryType"。
- 建议: RAW §0 增一条 memoryType slice 声明：明确 NC/device load **不注册**（并给覆盖它的机制，例如 LoadUnit 的 `C_SO`/IO 选择规则），或注册但说明 NC store 不 fire 是可容的（引 Block §5 与 I18）；RAR 的 I3 bullet 补一句"RAW 侧无 NC slice，原因见 RAW §0"。

### F-26. RAR §3.1 #2 的 "they can never violate" 与同条 "can still match it ⇒ a conservative benign flushAfter" 用语互相抵消
- 严重度: Minor
- 类别: 1, 3
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:90 / §3.1 #2；同文件:29 / §0 I3
- 证据:
  > "`is_nc_or_device` loads **can never violate**, so they register with **`released` preset True** ... An exact-key older load to the same NC address **can still match it ⇒ a conservative benign `flushAfter`**"
- 问题: 前句作为机制理由（永不违规 ⇒ 预置 released）与后句（仍会作为匹配源触发 flushAfter）在同一行互斥；"never violate" 若指"不会成为受害者"应写明。该措辞正是 §0/§7 声称已修正的 F-39 wording 的残留。
- 建议: 改写为："an NC entry 自身的数据不受 coherence release 影响（它不是受害者），但预置 `released` 后它仍可作为**匹配源** ⇒ 对同 key 的更老 query 产生保守的、仅性能影响的 flushAfter；这是有意的保守性（XS fold 同形）。"

### F-27. RAW 的 same-pass bypass 未把"本 pass 新 req 是否分配成功"入门 ⇒ 被 Nack 的 req 仍可能触发 nuke，与该 pass 的 C_RAW replay 冲突
- 严重度: Minor
- 类别: 5, 1, 3
- 位置: LSQv2_LoadQueueRAW_SubBlock_Spec.md:114 / §3.3 #1；同文件:45 / §1.1；同文件:97 / §3.1 #3；同文件:188 / §7 R5 表
- 证据:
  > §3.3 #1: "gated exactly as a committed entry is: the age test `is_after(req.sq_snap, S.vsq_id)`, the req's `sq_snap` **liveness gate**, and the intra-uop guard's operand"；§3.1 #3: "**the nuke path itself** re-fetches the load as a fresh dynamic instance and never returns to that entry"
- 问题: bypass 的门里没有 `allocated`/分配成功项，而同一周期的 `register` 可能 Nack 该 req（§3.1 #4 ⇒ 该 cflow 进 LRQ 带 `C_RAW`，走 live-entry stored-address re-issue）。两条路径同时命中同一 cflow 时的优先级未定，恰是本文件反复警告不得混用的"nuke ≠ live-entry replay"。
- 建议: bypass 门补 `∧ 该 req 本 pass 分配成功`（与 §4 intra-pass step (2)/(3) 的先后一致说明），或明确"nuke 与 C_RAW replay 同时命中同一 cflow 时 nuke 优先，replay 被 §3.4 row 1 的 mark 吞掉"，并加 §6 用例（test_same_cycle_bypass 增一条 Nack-req 变体）。

### F-28. 命名漂移：同一概念在两块/对端各有二至三名
- 严重度: Editorial
- 类别: 9
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:68,79,80,134 / §2、§4；LSQv2_LoadQueueRAW_SubBlock_Spec.md:73,86 / §2；同文件:58,126 / §1.3、§3.4（对照 LSQv2_LoadUnit_SubBlock_Spec.md:163 `violation_req`）
- 证据:
  > RAR 同文件内 `last_release`（§2 line 79）vs `state_last_release`（§4 line 134）；`resp_buf`（§2/§4）vs `resp[slot]`（§1.2/§3.4）；RAW 状态元组写 `resp`（line 73）而行名 `state_raw_resp`（line 86）；fire 名三套：`nuke_out`、`violation_signal`、LoadUnit 的 `violation_req`
- 问题: 同文件内两名指同一寄存器，会让实现者按两个状态实现或漏掉一方；fire 端口名跨文件不一致。
- 建议: 各定一个 canonical 名（Block §2 的 naming row 已有先例，可加一行）：`last_release`、`resp_buf`/`resp` 取一、`state_raw_resp`→`resp_buf`；fire 端口统一 `violation_signal`，`violation_req` 标注为 LoadUnit 内部 caller 名。

### F-29. 规范正文内的 markdown 与括号破损，影响可读/可抽
- 严重度: Editorial
- 类别: 3
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:19 / §0 R4 bullet；同文件:75,115；同文件:119；LSQv2_LoadQueueRAW_SubBlock_Spec.md:123
- 证据:
  > RAR:19 "`**Under the pre-R4 UnalignQueue model ... (`[g-12]`); **R4 closes `[g-12]` by construction — ...`"（首个 `**` 未闭合即遇第二个 `**`；`(`[g-12]`)` 括号错位）；RAR:75/115 "`2^(m−1)=256 ≠ 240)`"（多余右括号，且反引号在括号内侧）；RAR:119 / RAW:123 bullet 紧贴 `###` 标题（无空行）
- 问题: 这三处都落在规范性文本上（R4/liveness-gate 距离/G-51 slot-validity），粗体未闭合会使整段失去强调语义，多余括号会被当作数值的一部分。
- 建议: 逐处修括号与 `**` 配对；bullet 与下一节标题之间补空行。

### F-30. §7 与 §0 的 change-history 体量过大（RAR 20 处 struck/tombstone、RAW 26 处 + 三张 "as applied" 表），违反模板"no change-history narrative"，并构成第二份可漂移副本
- 严重度: Minor
- 类别: 8, 6, 7
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:170–197 / §7；同文件:113 / §3.4 内的整段 struck CONTRADICTION；LSQv2_LoadQueueRAW_SubBlock_Spec.md:171–217 / §7；同文件:228–234 / §8
- 证据:
  > 模板 HOW TO USE 3(f): "concise — **no legacy interfaces, no change-history narrative**"；RAR §3.4 内被 struck 但仍完整保留的 CONTRADICTION 段长约等于该节正文；两块 §7 均以"RULING — Where"表逐条复述 §0/§3 已述内容
- 问题: 同一条法则在一份文件里最多出现 7 次（例：`rar_reg` 删除 = §0 line 23、§2 line 74、§3.3 line 103、§6 lines 164/165、§7 line 186、§7 line 192）。§7 的"Where"表本质是给自己打勾的审计记录，对实现者无新增信息，却是漂移的温床（F-23 就是这么产生的）。
- 建议: §7 收缩为一张"v1 interface → v2 disposition"表（每行一句，template 9.3 形态）；所有 ADR 复述删除，只留 ADR §号；§3 内的长 struck 段落移入 ADR（或压成一句 "was X, struck by §20 G-37"）；法则的本体在共享契约（F-17/F-18/F-19）留唯一一份。

### F-31. "W13 order 4" 的顺序含义与 G-42 并行 mark 并存，两块同措辞
- 严重度: Minor
- 类别: 9, 1
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:46 / §1.1；同文件:104 / §3.3 #2；同文件:31 / §0；LSQv2_LoadQueueRAW_SubBlock_Spec.md:48 / §1.1；同文件:105 / §3.2 #2；同文件:33 / §0
- 证据:
  > 两块："the **physical** FreeList return ... is **this structure's own asynchronous step** — **the parent's one-cycle parallel mark leaves nothing for this block to wait on**, no done-gate exists"；同一行又标 "Squash fan-out (**W13, order 4**)"
- 问题: "order 4" 是 fan-out 序列时代的标签；parent W13 行已把它降级为"delivery target 编号"。两块保留原写法会让实现者误以为存在跨块时序依赖（parent §3.2 的 Block-side 句子甚至仍写 "RAR runs before the LRQ ... for that reason"）。
- 建议: 两块统一改写为 "W13 (mark fan-out; the order number is a delivery-target label only — no cross-block sequence is assumed, ADR §20 G-42)"，并把该措辞放入共享契约（与 F-17 一起处理），顺带提请 parent/Block 侧复核残留的 ordering 句。

### F-32. RAR 的 `ldld_vio_check_enable` 无 home、无消费者声明，LoadUnit 全文不含该 knob
- 严重度: Major
- 类别: 4, 2, 8
- 位置: LSQv2_LoadQueueRAR_SubBlock_Spec.md:113 / §3.4；同文件:146 / §5；同文件:161 / §6 `test_rar_lifetime.py`；同文件:27 / §0（"no local constants"）
- 证据:
  > §3.4: "XS `ldld_vio_check_enable` is a config flag (default **True**); when False **the LoadUnit** consumes the response but raises nothing"；§5: "is a **construction-time config flag** (default True); XS gates it through a CSR (F-40 — v2's choice recorded)"
- 问题: 该 knob 的行为主体被写成 LoadUnit（"the LoadUnit ... raises nothing"），但 RAR 又把它作为本文件的规范条目并附测试义务；`LSQv2_Block_Spec.md` §2 的参数表、`LSQv2_LoadUnit`、`LSQv2_LSQParentCL` 中都无该名字（全库仅本文件出现）。因此：谁持有该 flag、通过什么通道影响 W8 fire、`test_rar_lifetime.py` 如何在 RAR 块级测试里"抑制 fire 但不抑制 response"（那是被测块之外的行为）都不可执行，并与 §0 "no local constants" 冲突。
- 建议: 二选一：(a) 把 knob 移到 Block §2 参数表 + LoadUnit §3.4 row 4（fire 条件加 `ldld_vio_check_enable`），RAR 只留一句"检测行为不受该 flag 影响，抑制在 W8 的 fire 端"；(b) 若确由 RAR 持有，则在 §1.4/§3.4 声明其为本块构造参数并给出 Block row。测试义务相应改为"在 LoadUnit 侧或经端口注入"，并明确 RAR 块内不可测的部分划给 LoadUnit 的 §6。
