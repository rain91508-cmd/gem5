# 2026-09-13 Plan-set: rv64mi-p-illegal TIMEOUT + rv64uzbb-v-clz FAIL

Source: user-reported failures on canonical HEAD `5b1a6c9882` (ADR-0023 bundle + checkpoint-GHR
model all committed; o3/ tracked tree clean). Phase-1 analyzers dispatched 2026-09-13 on copies
`sa-illegal-timeout-pymtl3` / `sa-clz-v-fail-pymtl3`; both returned.

---

## Cross-fix conflicts (READ FIRST)

| Plan | Touches | Conflicts |
|------|---------|-----------|
| P1 (illegal) | `bac_cl.py`, `per_thread_fetch_cl.py`, `decode_cl.py`, `bpred_unit_cl.py` (`_do_update_step`/`_bulk_squash_to` hist release) | **file overlap with P2 on `bpred_unit_cl.py`** |
| P2 (clz) | `bpred_unit_cl.py::_complete_prediction` cold-start branch only | same file as P1 |

**Merge order (proposed):** P2 first (small, one-function, low risk, directly fixes v-clz), then P1
(audit + possible multi-file change; P2's merged `_complete_prediction` is untouched by P1's
hist-release path but serialize anyway to keep `bpred_unit_cl.py` conflict-free). If P1's audit
lands inside `_complete_prediction` too, P1 force-re-copies canonical (which then contains P2).

**A shared root concern (NOT a conflict):** both failures sit on the ADR-0023-bundle check-
point/hist lifecycle work. P2 exposes a **ck-pool-full backpressure gap** (rdy() not honored /
swallowed RuntimeError); P1 exposes a **hist-pool permanent-fill liveness gap**. status.md already
carries an OPEN item that the bundle's per-BB own+target double-alloc "may be a REAL alloc excess,
not a stale assertion" — that item is adjacent to both fixes and should be revisited after P1/P2.

---

## Problem 1 — `rv64mi-p-illegal` TIMEOUT

### Root cause
ADR-0023 首个提交 `460efd022e`（per-BB hist-row + FT-end exclusive-end + BAC hist-full stall +
fetch head-invalid stall 取指侧 bundle）引入**前端活性死锁**：hist SM（深度 64）净填充后永久满
→ `bpu_hist_full=True`（645/798 次 predict，81%）→ BAC 的 hist-full stall 使分支 FT 无法形成
→ 无新指令进入 → 管道排空后空转。**不是** checkpoint-GHR 泄漏（首要嫌疑被否）；也**不是**
0x800000e4 陷阱丢失（#38 发散是 diff_spike 解析器伪影）。

### Evidence
- A/B：`12a023909b` **PASS@4597**（exit=1, squashes=119）；`460efd022e` 与 HEAD `5b1a6c9882`
  **同样停滞**（修正 diff：116/116 提交与 Spike 逐条一致，无行为发散）→ 回归由 460efd022e
  引入，与后三个 checkpoint-GHR 提交无关。
- 终态（3000cy）：`last_cmt=2714`、`rob_free=192`（ROB 空）、`hvalid=False`、`ftq_peek_valid=False`
  永久；`bpu_predict_req` 自 cyc~1485 后**永远重试同一 PC 0x80000408**，FTQ push 停在 1485 /
  pop 停在 1489；无 trap/squash/stall 活动。陷阱取走链完整（FUPOOL-FAULT ft=2 → ROB-FSLOT →
  CMT-FAULT → 重定向 0x800000e8）。

### Affected block(s)/functions
- `bac_cl.py`（FT 形成 + hist-full/FTQ-full retry-stall，460efd022e 新增）
- `per_thread_fetch_cl.py`（head-invalid stall + single-owner FT pop + end_pc-exclusive）
- `bpred_unit_cl.py` `_do_update_step` / `_bulk_squash_to`（hist 行释放路径，ADR-0016 门控）
- `decode_cl.py`（Case-3 占位移除）

### Proposed mechanism
恢复不变量「**每个分配的 hist 行在其 FT/BB 被消费或 squash 时恰好释放一次，且 BAC 的每个
stall 必可恢复**」：
1. 审计 commit-walk 的 block-end 释放
   （`bc_commit_end_of_bb` → `rob_set_end_of_bb` → `_do_update_step` 的 `hist_release_head`）
   在 per-BB/FT-end 新语义下是否仍触达每行 bb_idx —— 嫌疑是 end_of_bb 边界失配使 walk 永久
   hold（ADR-0016 门控），导致 hist 净填充。
2. BAC 的 hist-full/FTQ-full stall 必须保证 hist 排空后恢复（当前 0x80000408 永久重试证明
   无恢复路径）。
3. 加 env-gated 断言：hist 占用 == 已分配未释放行数。

**FLAG — hard decision for grill:** 460efd022e 含 8+ 处取指侧改动，具体死锁子点（BAC retry
vs FTQ 头失配 vs walk 释放失配）未在本轮锁定。grill 需决策：(a) 先派一轮聚焦 A/B-bisect
analyzer 把死锁子点钉死再定机制（更稳，多一轮），还是 (b) 直接按上述机制（审计 walk 释放 +
stall 可恢复 + 断言）授权实现（快，但机制内 3 个子点都要覆盖）。

### Repro recipe + validation set
```
PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-illegal-timeout-pymtl3 \
  PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=0 PYTHONHASHSEED=1 \
  python3 tools/diag/commit_log.py --test rv64mi-p-illegal --max-cycles 3000
```
（停于 seq=2714）。修复后必须：rv64mi-p-illegal HALT（目标 <10K，参照 4597）、rv64mi-p 邻组
（ma_fetch/breakpoint/csr/dirty）、rv64si-p-*、-v- 抽查（and/beq/rvc）、Fetch/BAC/FTQ/
BPredUnit block suites。

### Spec/ADR refs + flags
ADR-0023（回归源）、ADR-0016（walk 释放门控）、ADR-0015 §1、2026-08-21 P3 泄漏先例（同类
"SM 满→死锁"，但为 hist SM 而非 checkpoint SM）。Flag: hard-decision 见上。

---

## Problem 2 — `rv64uzbb-v-clz` FAIL

### Root cause
**非 clz 数据路径问题。** `bpred_unit_cl.py::_complete_prediction` 冷启动分支（HEAD
checkpoint-GHR 模型新增的 ADR-0043 A1 逻辑）调用 `cpred_chkpt_alloc_ghr` 时**不检查其
`rdy()`**；Sv39 陷阱风暴中 ck 池（depth=64）满 → `chkpt_alloc` 抛 `RuntimeError` →
`except: pass` 吞掉 → 后续 ADR-0043 槽位交换代码引用**从未绑定的 `_own_ck`** →
`UnboundLocalError` 崩溃。模型实际已通过全部 25 个 clz 测试（含 bit63 置位用例 test_13/15），
pass-ecall 正确入陷阱 —— 2026-08-13 的 unsigned 掩码根因**未**在 `-v-` 数据路径复现。

### Evidence
```
[CLZ_DIAG] cold-own ck alloc RuntimeError: rdy=False free_head=-1 nxt=?
UnboundLocalError: local variable '_own_ck' referenced before assignment
RESULT rv64uzbb-v-clz seed=0 hashseed=0 det=1 perm=0 exit=None cycles=-1 status=ERROR
```
- `-p-` 孪生 PASS@1497；`-v-` 在 perm 0/1/39921592 下**确定性** ERROR。
- 模型提交流 0x2a00→0x2ca0 全测试通过，0x2ca4（fail 路径）0 次提交；pass ecall(0x2cb8)
  正确进入 `handle_trap`；首个 memcmp 完整跑 512 字循环（beq@0x2138=512、bgeu@0x212c 方向
  正确，pyisa hi-VA 修复 `e974a3a55e` 已生效），gold 亦为全循环。
- 与 gold 的首条流发散（idx 1054：gold 取指页故障进 trap_entry vs 模型直达 userstart）为
  eager/lazy 分页差异，功能等价，非故障源。

### Affected block(s)/functions
`bpred_unit_cl.py::_complete_prediction` 冷启动分支（canonical L1575-1605：L1576 调用、
L1593/1604 引用 `_own_ck`）。同型 promo 路径（L2166-2176）无 try 外引用，安全。

### Proposed mechanism
冷启动分支在 try 前初始化 `_own_ck = None`（或 except 内赋值）——**但不再静默降级为 -1**。
**GRILLED 2026-09-13（user 设计方向）：池满时 BAC 背压——stall 预测、不 push FTQ、等行可用或新
squash 重定向**，与既有契约一致：
- 入口门控 `bpred_unit_cl.py:1134-1138`（`hist_is_full() or not cpred_lookup_req.rdy()` →
  `bpu_hist_full=True`，2026-08-25 cpred-leak 修复）已实现该契约；v-clz 崩溃是因为冷启动 own-ck
  分配（L1576 `cpred_chkpt_alloc_ghr`）发生在入口门控**之后**——同周期 target lookup 把池占满，
  分配抛 `RuntimeError` 被吞 → `_own_ck` 未绑定。
- **修复**：冷启动 own-ck 分配拒绝（rdy() False / RuntimeError）时返回与 L1617-1622
  hist-alloc-fail 相同的 `BPUPredictResp(bpu_predict_resp_valid=False, bpu_hist_full=True)`——
  BAC 侧确认（bac_cl.py:902-920）：保持 Running、无 FTQ 插入、hist/ck 排空后重试同一 PC；
  trap-storm squash 释放 ck 行即恢复（v-clz 的池满是瞬态背压，非永久泄漏）。`_own_ck=None`
  预初始化保留为防御性 hygiene。
- **待 implementer 核实（release 记账）**：背压返回前，同周期已分配的 target ck（`cond_bb_idx`
  @L1198-1200）是否需显式释放/或在重试语义下无害（重试时入口门控会先挡住 lookup，避免二次分配）。
- 关闭 spec-gap：把「ck/hist 池满 → BAC 背压 stall、无 FTQ push、靠 squash 释放恢复」写进
  BPredUnit_Block_Spec §3.4/§3.5.3 或 ADR-0043 补记。

### Repro recipe + validation set
```
PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-clz-v-fail-pymtl3 \
  PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=0 PYTHONHASHSEED=0 \
  python3 _run_one_test_worker.py rv64uzbb-v-clz --max-cycles 200000
```
验证集：v-clz PASS + p-clz 孪生 + rv64uzbb 邻组（cpop/zext_h/rol/andn/orn/xnor + W 变体）
+ `-v-` 守卫（ziccid-v、fmadd-v、rvc-v）+ BPredUnit/BAC 块测试。

### Spec/ADR refs + flags
ADR-0023（ck 分配）/ ADR-0042（in-place heal）/ ADR-0043 A1（冷启动 own-row ck）/
ADR-0014（mid-FT never-FT-exit）；BPredUnit_Block_Spec §3.4/§3.5.3。
- **spec-gap（grilled 关闭方向）**：ck 池满背压契约由 L1134-1138 入口门控实现但未覆盖
  冷启动/promo 路径的 own-ck 分配；契约（池满 → BAC 背压 stall、靠 squash 释放恢复）将写入
  BPredUnit_Block_Spec §3.4/§3.5.3 或 ADR-0043 补记。
- **hard-decision（见 Grill Q3）**：池满为**瞬态背压还是真实泄漏**未判定（status.md 已记录
  "per-BB own+target double-alloc ... may be a REAL alloc excess"）；背压修复两者皆可承载，
  但泄漏需另行核算 release 记账（2026-08-25 cpred leak 先例）。
- 附加：诊断打印（env-gated `CLZ_DIAG_CKPOOL`）已留在副本 `sa-clz-v-fail-pymtl3` 供
  implementer 复用；`tools/diag/commit_log.py` 有非整型类 physreg 越界读取的工具级 bug
  （与本故障无关，另记）。

---

## Grill questions (one decision at a time)

1. **P1 定位策略**：~~先派聚焦 A/B-bisect analyzer 钉死 460efd022e 的死锁子点再授权（稳、慢），
   还是按三子点机制直接授权 Phase-2（快，机制内全部覆盖）？~~ **GRILLED 2026-09-13：直接授权
   Phase-2 调试根因，不做 commit 回溯**（user: "directly debug the root cause of the issues. do
   not back track which commit caused the issue."）。Implementer 在副本内用 env-gated 诊断最小
   定位死锁子点，落恢复不变量；子点不在机制内则报 plan-gap 回炉。
2. **P2 机制**：~~`_own_ck=None` 预初始化 + rdy() 检查，按注释意图优雅降级 —— 推荐接受；
   是否同时把 ck-pool 满的 rdy() 义务写进 BPredUnit_Block_Spec/ADR-0043（spec-gap 关闭）？~~
   **GRILLED 2026-09-13（user 设计方向）：池满 → BAC 背压（stall、不 push FTQ、等行可用或新
   squash 重定向），不静默降级**。机制已按此修订（见 P2 Proposed mechanism）：own-ck 分配拒绝
   返回 `bpu_hist_full=True` 背压（镜像 L1617-1622 / L1134-1138），`_own_ck=None` 留作防御；
   spec-gap 关闭写进 BPredUnit_Block_Spec/ADR-0043。
3. **P2 泄漏复查**：~~池满是否真实泄漏（bundle double-alloc 疑点）—— 接受 `_own_ck` 修复后
   是否追加一轮 release 记账核算？推荐：接受修复，泄漏核算并入 P1 的 hist/ck 释放审计
   （同生命周期类，一起做）。~~ **GRILLED 2026-09-13（option 1）+ user 设计原则**：
   - 核算并入 P1 的 hist/ck 释放审计（同一生命周期类一起做）。
   - **INVARIANT（user 确认）：squash 本身会释放 SM 条目（hist + ck）→ 池满必是瞬态的，
     BAC 背压 stall 应在条目释放后数周期内恢复；永久池满 = 释放泄漏，绝非合法状态。**
   - 直接推论：P1 的 illegal hist 永久满 = **释放泄漏**（commit-walk block-end 释放未触达行），
     不是合法 stall；P2 的 ck 满（陷阱风暴中）为瞬态背压，背压修复即足，若修复后仍永久满
     → 按泄漏归入 P1 审计。
4. **P1 合并序**：~~P2 → P1 串行（P2 先合）~~ **GRILLED 2026-09-13：P2 先实现+验证+合入 canonical，
   P1 再 force-re-copy 含 P2 的 canonical 串行后做 hist/ck 释放审计**。

##### Phase 2 — Problem 1 (rv64mi-p-illegal) IMPLEMENTER PLAN-GAP (2026-09-13)

Implementer on `sa-illegal-timeout-pymtl3` confirmed the release-leak invariant but found the real
deadlock is **NOT the commit-walk (sub-point 1)** — that path was measured non-bottleneck:
- grill invariant CONFIRMED: permanent pool-full = release leak. **alloc=204 vs release=3**; main
  releaser is squash (35); commit-walk freed only 3 rows in 2000 cyc.
- Timeline: last squash (~cyc 2742, occ 34) → front-end re-fetched ~29 rows of the SAME uncond
  `0x800001f8` at ~1 FT/cyc → monotonically filled to 64 → then **no squash AND no walk release**
  (pipeline drained, BAC hist-full permanently stalled retrying 0x80000408).
- **Leaked = speculative fetch rows already pushed to FTQ but never consumed/committed/squashed**;
  once the pipeline drains, no event reclaims them.
- Sub-point-1 (commit-walk) is NOT the bottleneck: walk is commit-driven, and once commit stops it
  cannot reclaim un-committed speculative rows (trial release-fix tested + reverted: rel still 3,
  still TIMEOUT).

**PLAN GAP — new mechanism needed (grill trigger):** the real deadlock is **speculative-row
allocation overflow + no reclamation on drain**, so it lives in BAC/per_thread_fetch-side
speculative-allocation gating OR a drain-time sweep — a DIFFERENT mechanism from the authorized
sub-point-1 walk audit. Per STOP-on-spec-gap the implementer stopped and reported; main agent must
grill the design direction before further implementation (plan-gap, no code merged for P1).

In-copy state: all diagnostics env-gated (`PYO3_WALK_DIAG=1`, `PYO3_HIST_LEAK_DIAG=1`); no behavior
fix landed; analyzer/implementer diagnostics preserved for the next round.

### Phase 2 — Problem 1 round-2 ANALYZER (plan-gap resolution, 2026-09-13)

Round-2 analyzer (on `sa-illegal-timeout-pymtl3`, reusing `PYO3_WALK_DIAG`/`PYO3_HIST_LEAK_DIAG`)
resolved the plan-gap open questions:
- **Q1 (0x800001f8 refetch):** it is `jal x0,0x800001f8` (unconditional self-jump). Last squash
  (cyc≈2742, occ 34) → pipeline drains → BAC still Running → every BTB-hit takes
  `_complete_prediction` own-row alloc → new row + new FT + fetch loop-back → occ 34→64
  (first_full=2832) → then hist-full stall. This jal in the drained pipeline neither commits nor
  triggers a trap-squash → front-end speculates indefinitely. NOT a phantom re-send.
- **Q2 (why never released) — the crux: it is (b) ARCHITECTURAL no-reclamation, NOT (a) an absent
  release-account entry.** Fetch's normal consume only `clear_head_history()` (zeroes bb_idx) +
  `popHead()`; hist-row release is owned SOLELY by commit-walk `release_head` (ADR-0015 Q4 /
  ADR-0016) or squash — DECOUPLED from FT consumption. Both paths follow ordered commit/squash;
  once commit stops there is no reclamation → speculative rows have no free site → permanent
  pool-full = release leak (grill invariant confirmed a second time).
- **Q3 (spec):** hist/ck release ownership is specified to commit-walk + squash; the spec
  (FTQ §7 clear_head+pop / squash as the only two terminal states) does NOT cover reclamation of
  "FT drained without commit/squash". => SPEC-GAP.

**Proposed mechanism (functional spec, round-2):** three levers, order-sensitive:
① speculative own-row allocation must be back-pressured / coupled to FT backlog + retirement
   progress (mirror P2's `bpu_hist_full`), forbidding unbounded alloc;
② add a "drained-uncommitted FT" reclamation point (distinguish "committed block-end release"
   vs "drained discard fallback");
③ fix the drain enabler — the drained pipeline on an illegal/self-jal produces no trap-squash
   deadlock (the jal never commits nor traps).

**FLAGS — multi-mechanism trade-off + spec-gap (grill trigger):** touches BAC/fetch/bpred design
(ADR-0015 Q4 / ADR-0016 / FTQ §7 never define drained-uncommitted reclamation). Round-2 root-caused
(b) architectural no-reclamation — a genuine design decision, NOT a one-line fix. Must grill the
user for a direction before further implementation (per STOP-on-spec-gap; plan-gap, no code merged).

### Phase 2 — Problem 1 round-3 IMPLEMENTER PLAN-GAP → ESCALATED (2026-09-13)

Round-3 implementer (on `sa-illegal-timeout-pymtl3`) attempted both candidate mechanisms and
reverted both (cap-2 revision rounds reached → escalate to user unconditionally per workflow):
- **lever ③ drain-discard** (reclaim 64 rows on hist-full drain): every clear lets BAC refill in a
  few cycles → squash storm roughly every ~5 cyc → **LIVELOCK** (11 min non-terminating).
- **lever ① self-jump row reuse** (target==pc → don't alloc R_{n+1}): correctly eliminated the
  permanent pool-full (occ 64→4, never full) but **regressed `-v-` guards**: `rv64ui-v-and`
  PASS@19375 → TIMEOUT, `rv64uc-v-rvc` PASS@37860 → hang. The self-loop-reuse hurts legitimate
  short `-v-` spin loops — NOT a minimal real fix. Reverted.
- **Root-cause reframe (round-3, authoritative):** `0x800001f8` is `csrsi mstatus,8` then `j self` —
  a **LEGAL interrupt-wait spin** (`test_vectored_interrupts` from rv64mi-p-illegal). The drained CPU
  parks there (occ=4 frozen, alloc=128 frozen, no commit/squash/trap-squash) because **an interrupt
  is never delivered**. So the hist pool-full is a **SYMPTOM of a drained pipeline waiting on an
  undelivered interrupt** — NOT a hist-allocation/backpressure bug. Both frontend-lever fixes address
  the symptom and either livelock (reclaim) or regress legit `-v-` spin loops (reuse).

**DECISION NEEDED (escalated): this is an interrupt-delivery / trap-path design question**, outside
the authorized frontend-allocation mechanism. The drained wait needs either: an interrupt/SSIP
delivery path (rv64mi-p-illegal's `test_vectored_interrupts` waits on a software interrupt via
`csrsi mstatus,8`) — i.e. does the model ever deliver the SSIP/MTIP the test spins for? — OR a
drained-no-progress detector that is surgical (does NOT reclaim legit `-v-` spin rows). This
crosses commit/ROB trap-interrupt state machine + BAC. Needs user direction (which family: is
rv64mi-p-illegal *supposed* to get an interrupt that the TB never sends? — a TB/semantics gap, OR a
frontend drained-wait policy).

### Phase 2 — Problem 1 round-4 ANALYZER (interrupt-take path, 2026-09-13)

User-requested focused analysis: does the model have an interrupt-take path, and why does
`interrupt #1` (SSIP, self-armed by `csrwi mip`) not get taken to `mtvec`? Result — **root-cause
attribution REVISED (away from round-3's "undelivered interrupt" reframe)**:
- **Interrupt-take path EXISTS and is COMPLETE in HEAD** (not missing, no arbitration bug, no
  `mtvec` failure). `_compute_eligible_interrupt` / `processInterrupt` / `_build_head_trap_dict`
  (vectored) are intact and were proven working pre-ADR-0023.
- **Why `interrupt #1` is not taken: the `csrsi mstatus,8` (0x1f4, sets MIE=1) that ENABLES it
  NEVER RETIRES.** The model deterministically stalls at `csrrw mtvec` (0x1e4, seq=2747, frozen at
  15000 cyc). So every cycle `_compute_eligible_interrupt` reads `mstatus.MIE=0` → latch stays
  empty → the take path (vectored via `_build_head_trap_dict`) never fires. The interrupt path is
  STARVED BY the frontend hist-pool deadlock (ADR-0023) — the previous symptom attribution was wrong.
- Evidence: CL commit log stops at 0x1d8–0x1e4 (mtvec vectorization setup); no 0x1f8/0x404 commits;
  consistent across two seeds. Spike gold ~line258 takes interrupt #1 → vectored 0x80000404.
  `12a023909b` (PASS@4597) is the ADR-0023 ancestor with zero interrupt-path change → path proven
  OK under a healthy frontend.
- **FLAG (correction of round-3):** round-3's "undelivered interrupt = separate design decision /
  grill" is a SYMPTOM mis-attribution. Restore the fix target to the frontend hist
  release/liveness/alloc-backpressure (round-1 mechanism), NOT an interrupt-delivery design.
- **Residual open (not spec-gap):** HEAD never walks the spin, so "does take actually fire once MIE
  retires" is unverified until the frontend fix lands and decodes past 0x1f8 (validate with a
  replay: vectored 0x404 + mcause bit63|1).

**Evidence conflict with round-3 implementer (must reconcile before implementing):** round-3
claimed the drain parks at the `j self` @0x1f8 (occ=4 frozen, alloc=128 frozen); round-4 commit-log
analysis shows the model stops EARLIER at `csrrw mtvec` (0x1e4), i.e. it never reaches the spin.
These two observations differ on WHICH instruction retires last. Resolution matters for the fix
mechanism:
- If round-4 is right (model stops before 0x1f8, MIE never set): fix = frontend hist lifetime/
  backpressure so instructions past 0x1e4 (incl. `csrsi mstatus,8`) retire → interrupt takes
  naturally. No interrupt-path change.
- If round-3 is right (model reaches 0x1f8 but parks): still a frontend allocation/retirement
  liveness issue, not interrupt delivery.
Both point to the FRONTEND (round-1 mechanism), not interrupt-delivery. The discrepancy is likely a
T/N-of-copy or stale-copy artifact; reconcile via a fresh canonical repro before Phase-2.

No code merged for P1; canonical clean (P2 staged only).

### Phase 2 — Problem 1 round-5 RECONCILIATION VERDICT (canonical clean repro, 2026-09-13)

User-requested clean canonical repro to (a) settle which instruction the model stalls on and
(b) audit hist-buf allocation/release. Verdict:

| 项 | 裁定 | 对 round-1/3/4 的判定 |
|---|---|---|
| 模型最后退役 PC | **0x800001e4 (`csrrw s0,mtvec,t0`)** | round-4 ✅ (round-3 的 0x1f8 ❌) |
| hist 池最终占用 | **满 = 64，永久** | round-1/2 ✅ (round-3 的 occ=4 ❌) |
| 是否真实泄漏 | **是**：alloc 204 − (release_head 3 + squash 35) = **净 +166 行无回收** | round-1/2 ✅ (grill 不变量成立) |
| 哪个 round 对 | **round-1 (hist 释放/背压) + round-4 (中断被前端饿死) 合体最贴近真根因**；round-3 系误判 | |

**Evidence (canonical, clean):**
- `commit_log` seed 0/1/2 末行均 `0x800001e4 seq=2710`；`run_o3_trace` det-sched seed0 `0x800001e4 seq=2714`, HALTED=False EXIT=None CYCLES=20003 → TIMEOUT. Both tools agree. **Model never passes 0x1e4 → MIE never set → interrupt starved** (round-4 mechanism).
- Hist audit (copy `PYO3_HIST_LEAK_DIAG=1`): final `occ=64 alloc=204 rel=3 squash=35 max_occ=64 first_full=2832`; occ monotonically 46→64 (alloc 187→204) then NO reclamation; `rel` frozen at 3, `squash`=35 from t=2774.
- Copy==canonical except P2 (copy still has `pass`-swallow in cold-start; canonical is backpressure). ck pool not full in this test (no UnboundLocalError crash), so hist audit is representative of canonical.

**Fix target (confirmed):** frontend hist lifecycle/backpressure (round-1 mechanism), NOT interrupt
delivery. Restore invariant: each speculative hist row is released exactly once on FT-consume or
squash, and every BAC hist-full stall is recoverable. ① speculative-row alloc must couple to
retirement/FT-backlog (mirror P2 `bpu_hist_full` backpressure, forbid unbounded alloc); ② add a
"drained-uncommitted FT" reclamation point (drain-time, NOT wholesale clear — wholesale clears
livelock `-v-` spins per round-3); ③ after the frontend fix decodes past 0x1f8, verify interrupt
vectored-take fires (mcause bit63|1 → 0x404) before merging.

### Phase 2 — Problem 1 round-6 GRILL: live-set↔hist-buf leak ASSERTION (2026-09-13)

User-proposed mechanism: build the "valid bb_idx live set" = (ROB non-squash bb_idx) ∪ (all bb_idx
in fetch→FTQ→dispatch in-flight stages) and assert it ↔ hist-buf occupancy; any hist row whose
bb_idx ∉ live set = LEAK. Grilled to consensus (one decision at a time):

- **Q1 — prealloc target row (in hist buf but no ROB/FTQ ref):** the hist tail row
  (`prealloc_target=True`, R_{n+1} for the next not-yet-fetched BB) is legitimately in the pool but
  not referenced by any FTQ/dispatch/ROB entry. User: **next cycle it becomes the current predict's
  BB row → include the current predict's BB row (hist tail) in the live set** → never "outside-set
  but in-pool". ACCEPTED.
- **Q2 — flow-window gaps (alloc→FTQ→dispatch→ROB incl. 2-cycle multiple in-flight):** User:
  include every stage status's valid bb_idx across all in-flight stages (FTQ→dispatch path buffers),
  i.e. the live set is generated over every front-end stage that still holds a bb_idx, not just FTQ
  entries. ACCEPTED (generative, includes all in-flight).
- **Q3 — squash invalidation boundary (ROB non-squash ⊆ live):** User: read the ROB squash region
  directly (each entry's `is_squashed`, / SRE boundary per ADR 0034), **not the squash walk**; the
  region is updated immediately at squash time. Live set = entries with `not is_squashed` in ROB
  (seqnum ≤ boundary) ∪ in-flight stages ∪ {tail}. This keeps "squashed-but-not-yet-walked" rows
  OUT of the live set so true leaks aren't masked, and never mis-reports the walk mid-flight.
  ACCEPTED (based on `rob_cl.py` is_squashed / SRE boundary, ADR 0034).

**Resulting assertion (functional spec, to be implemented on a copy first):** at a defined check
point, `|live_set(bb_idx)| == hist_buf_occupied` where live_set =
  {entry.bb_idx : ROB entries with not is_squashed} ∪ {bb_idx : each in-flight fetch→FTQ→dispatch
  stage holding one} ∪ {hist_tail bb_idx}.
- Direction 1 (leak): a hist row whose bb_idx ∉ live_set ⇒ LEAK (round-5's +166 penalty).
- Direction 2 (false-release): a live bb_idx with no hist row ⇒ FALSE-RELEASE (also catches the
  reverse defect).
- This is diagnostic-only instrumentation (env-gated) in the copy FIRST, to CONFIRM the +166 leak
  and its exact source (round-5), before any behavioral fix.

**USER-APPROVED 2026-09-13: implement the round-6 leak assertion as env-gated diagnostic-only
instrumentation in `sa-illegal-timeout-pymtl3`, run rv64mi-p-illegal to confirm the +166 leak and
pin its exact source. NO behavioral fix in this step.** Implementer dispatched; deliverable = the
leak signature (which bb_idx class leaks, where release is absent) + assertion findings.

### Phase 2 — Problem 1 round-7 ANALYZER: "does the jal release its row on commit?" (2026-09-13)

User-asked: when the `jal` commits, is its row released? Focused analyzer verdict (corrects the
ADR-0016-as-culprit hypothesis):
- **The `0x1f8` jal is NOT held back by ADR-0016 calling it "non-block-end".** An uncond branch IS
  structurally a block-end (`per_thread_fetch_cl.py:1896` `is_exit=(pc==ftq_end_pc)` →
  `fd_inst_end_of_bb` → ROB `end_of_bb` → commit `tgt_end=True` → passes the ADR-0016 gate). So IF
  it reached commit-head normally, it woulould release its row. The leak is NOT a per-branch
  block-end mis-classification.
- **The 51 `0x1f8` rows never reach commit-walk at all.** commit-walk drains only at the ROB
  HEAD; the HEAD is stuck on an EARLIER held row `pc=0x800001a8, endB=0, tgt_end=0` which the
  ADR-0016 gate (bpred_unit_cl L1916 `not tgt_end and not endBlocked → hold`) holds forever. All
  51 younger `0x1f8` self-jump rows behind it are deadlocked: neither committed (never become head)
  nor walk-released (walk can't advance past the held head). Only squash reclaims them. Whole run
  `rel=3`.
- **Evidence:** HIST-DUMP cyc=1415: 64 rows all `pc=0x1f8 type=5(DirectUncond) uncond=True atk=True
  own=True` — a run of self-jump rows one-per-predict; head row 0 is `pc=0x1a8, endB=0`. rel=3/
  alloc=204/squash=35/occ=64(first_full=2832).
- **Real gap = a single held non-block-end head row BLOCKS the walk,** + pool-full→stop-fetch→no
  new commit→walk never re-triggered = deadlock. Fix candidates: (a) latch the committed block-end
  boundary (ADR-0022 Part 2 — NOT yet in this copy) so a committed block-end head drains 1 row/cyc
  independent of the current-commit-flag; (b) when hist is near-full, reject-predict unconditional
  OWN alloc (BPredUnit §1.1/6.1 backpressure) instead of letting the self-jump keep filling.
- **Spec-gap / grill:** ADR-0022's own validation-note records that the latched-boundary ALSO fails
  to drain a held head under trap-squash; the "single-point head drain" model has no independent
  driver once the pool is full. Re-grill whether to add near-full reject-predict for unconditional
  OWN alloc.

### Phase 2 — Problem 1 round-9 ANALYZER: first-leak-point + squash_to trace (2026-09-13)

User: "if speculative path squashed, lbuf & ck should squash_to → release all younger; why not?
find first leak-point time + track why." Verdict:
- **First leak point = cyc 2832** (`first_full`, occ 63→64, pool permanently full → BAC hist-full
  stall → stop-fetch → deadlock). Leak subject = **row `0x1a8` (`j fail`, type=5 uncond,
  `endB=False`, sitting at the LIST HEAD = oldest row)**. Last effective squash = cyc 2742
  (occ 42→34, released 8 younger `0x1f8` rows); after that nothing reclaims (rel=3/squash=35
  frozen, 34→64 monotonic refill to full).
- **Root cause — squash_to is CALLED and semantically correct, but 0x1a8 is never in its release
  range:** squash_to only releases strictly-YOUNGER ports (anchor, tail]; it PRESERVES the anchor
  and older. `0x1a8` sits AT the list head = the OLDEST row, and every squash anchors on it via
  `ftq_get_oldest_bpu_anchor` (`[SQUASH] anch_pc=0x800001a8`). So it's permanent on the preserved
  side. Meanwhile commit-walk `release_head` is gated by ADR-0016 (`reached_target && block_end`);
  `0x1a8 endB=False/tgt_end=0` → permanently held. **Both release paths (squash, walk) cannot
  touch it → permanently stranded → fills pool → deadlock.**
- Evidence: `[SQUASH] n=2..18 anchor=0/5 anch_pc=0x800001a8 rel=2/3` (frozen); `[TIMELINE]
  cyc=2742 occ 42→34 rel=3 squash=35`; `[HIST-DUMP] cyc=2832 row=1 pc=0x1a8 type=5 endB=False`
  (head) + ~60 rows pc=0x1f8; RESULT TIMEOUT.
- **Proposed mechanism (restore "speculative squash → squash_to releases all younger"):** the gap
  is the UNCOND ANCHOR row that is neither commit-wise block-end nor trap-squashed. Two levers:
  ① make the anchor itself releasable — for the re-steer/redirect-produced uncond speculative row
  (whose triggering bad point `0x1a4` is itself a speculative transient that never traps), mark it a
  valid block-end (`tgt_end`/`endBlocked`) so commit-walk's `release_head` fires when it reaches
  head, instead of ADR-0016 permanently holding it; ② near-full reject-predict for uncond OWN alloc
  (mirror `bpu_hist_full`) to stop `0x1f8` self-jump refill.
- **Spec-gap (same root as round-2/7):** FTQ §7 defines only commit-walk + squash as the two
  terminal states; it does NOT define who reclaims a drained/wrong-path uncond anchor that has
  neither commit nor trap-squash. 0x1a8 is exactly this.
- **Flags:** ① touches ADR-0016 shared-row hold; ② near-full reject risks livelocking legit `-v-`
  spin (round-3). Both are behavior changes → grill for direction.

### Phase 2 — Problem 1 round-14 ANALYZER: 0x1f8 self-jump hist leak (2026-09-14)

User: "0x1a8 阻塞已被 trap-release 解决；现在是后续 debug" — so 0x1a8 is CLOSED (trap-release
mechanism). The binding leak is 0x1f8. Focused analyzer rooted WHY 0x1f8 never releases:
- `0x1f8 = jal x0,self` (DirectUncond, BTB-hit, `warm=1` every predict — it DOES hit hist tail,
  so NOT a cold-start-own-alloc-per-iteration). The real cause is ADR-0023 per-BB alloc + `target==pc`:
  each predict takes the current TAIL row as its BB row (bb_idx=tail) then allocates a NEW R_{n+1}
  for the target BB, which is again itself → **+1 row per iteration**, bb_idx/tail monotonically
  +1 (44→62), head (0x1a8) fixed → rows pile between pinned head and advancing tail to 64.
- Never released because: **commit-walk** — 0x1f8 spin never commits (stuck at 0x1e4) AND ROB head
  blocked by 0x1a8(ADR-0016 hold), walk (rel=3) can't reach younger 0x1f8 rows; **squash** —
  `taken=1,target==pc` predicts correctly (no mispredict) → no Corrective squash targets it;
  trap squash frees younger rows but 0x1f8 refills (round-13).
- **Fix direction (round-14, user's next step): self-jump (`target==pc`) reconer when hist near-full
  → reject unconditional OWN alloc** (mirror `bpu_hist_full`, BAC backpressure retries) instead of
  per-iteration new row. **AVOID round-3's blanket `target==pc`-never-alloc** (regresses `-v-` spin):
  reject only near-full, not always-reuse.

### Phase 2 — Problem 1 round-21 USER-DIRECTED FIX: anchor source (2026-09-14)

User directed (after root-cause chain: cyc1533 squashAfter FTQ-empty → anchor=-1 → `_bulk_squash_to`
early-return → ck/hist 零释放 → 池满 → predict 永久拒 → 前端饿死):
1. **Use ROB or mispredict-side bb_idx as the anchor — FTQ is irrelevant.**
2. **Remove the `ftq_get_oldest_bpu_anchor(tid)` call from the squash path.**
3. **For the "youngest" anchor (current BB being used), use BAC's OWN maintained current-BB
   hist row** (not FTQ).

Semantics: squash truncates hist/ck to the anchor (keep ≤ anchor, release younger). For
commit-origin Simple/squashAfter: anchor = commit-side bb_idx (`bc_commit_bb_idx`, or BAC's own
`_next_last_valid_bb_idx` fallback). For Corrective (mispredict): anchor = the mispredict branch's
bb_idx (mispredictInst-carried).

This is the root-cause fix for P1's hist-pool permanent-full deadlock: it makes the
FTQ-empty-commit-origin-squash actually release the rows (0x1e4's own + younger 0x1f8), instead of
silently skipping. FTQ-empty no longer degenerates to -1-no-op.

### Phase 2 — Problem 1 round-22 ANALYZER TASK: 0x1f8 dead-loop no-reclamation ROOT CAUSE (2026-09-14)

User: "先解决 0x1f8 死循环在无回收 hist 的问题。查找具体 root cause." After round-21 (anchor-source
fix landed in copy: trap/squashAfter now releases; program progresses to handler), the remaining
leak is the 0x1f8 self-jump dead-loop: occ=62/leaks=62 frozen, all 0x1f8 self-jump rows + 0x1a8.
Known mechanism (round-14): `target==pc` per-BB alloc allocates a fresh R_{n+1} every iteration
(bb_idx monotonic 3→60), no mispredict (predict correct), no commit (never retires) → no
reclamation. User demands the CONCRETE root cause in code — why the self-loop's R_{n+1} alloc has
no reclamation path, and what the correct "dead-loop does not leak" semantics requires.

Analyzer to find: the precise code-level reason 0x1f8's rows accumulate without release (the exact
alloc/release asymmetry in `_complete_prediction` + `_do_update_step` + squash paths for the
target==pc case), and the concrete minimal fix site.

### Phase 2 — Problem 1 round-23 ANALYZER TASK: why 0x1f8 is NOT marked end-of-BB (2026-09-14)

User: "调查这个 0x1f8 为什么没有标记为 end of BB." Root-cause chain so far: ADR-0016 gate
(`bpred_unit_cl L1746-1749`: `not tgt_end and not endBlocked → return False`, no release) blocks
0x1f8's commit-walk release because `tgt_end` (from ROB `end_of_bb`) is False AND `endBlocked`
(needs Corrective squash/promotion) is False. Round-19 measured `rob_set_end_of_bb` only 7× (last
cyc1204); the 0x1e8..0x1f8 BB was never marked end_of_bb despite `j self` being its only/uncond
instruction. Analyzer to find the fetch-side root: why `per_thread_fetch_cl.is_exit=(pc==ftq_end_pc)`
did not mark the self-jump BB's terminal as an FT-end (end_of_bb), so ROB never gets end_of_bb=1.

### Phase 2 — Problem 1 round-25 ANALYZER TASK: strict per-iteration audit of 0x1f8 (2026-09-14)

User: "派这个审计分析器，同时提醒它记住之前的结论：(1) ROB 空不是 ROB 阻塞；(2) j self 死循环正常，
但 j 依然需要 commit，不该 leak." Background-charge: 回边回收/workaround REJECTED (creates
on-the-fly vs hist-row mismatch, not root-cause). Need the REAL breakpoint of why a j self that
allocates a hist row does not reach ROB+commit+commit-walk-release.

### Phase 2 — Problem 1 round-26 ANALYZER TASK: 0x1b8 identity+periodicity AND bb_idx=-1 chain (2026-09-14)

User: "两者都要搞清楚." round-25 audit: periodic commit-Simple trap squash at pc=0x800001b8
(doneSeq≈2624) carries bpu_squash_bb_idx=-1 → bpred `bb_idx<0` early-return zero-release → 0x1f8's
58 younger rows never freed → pool full → frontend starve. Two things to pin:(1) WHAT 0x1b8 is +
why periodic;(2) how a ROB-head-retired instruction's bb_idx became -1 (ROB→commit→BAC
`bc_bb_idx`/`bc_commit_bb_idx` chain). Note: 0x1b8 likely falls in test_vectored_interrupts (mtvec
set to vector-mode mtvec_handler+1; 0x1f4 csrsi MIE; 0x1f8 j self).

### Phase 2 — Problem 1 round-27 ANALYZER TASK: 0x1b8 squash origin + why bb_idx=-1 (2026-09-14)

User: "搞清楚：1. 是什么导致 0x1b8 的 squash；2. 为什么这个 squash 的 bbidx 是 -1？" Clarified:
0x1b8=`lui t1,0x1` is a plain arithmetic instr (no branch/trap/serialize), so `ci.pc=0x1b8` is the
commit position, NOT the squash originator. Need the ACTUAL commit event (per-cycle) that fires the
periodic Simple/trap squash, and the bb_idx=-1 chain root.

### Phase 2 — Problem 1 round-28 IMPLEMENTATION: commit-origin Simple anchor from head.robhi_bb_idx (2026-09-14)

USER-AUTHORIZED to execute. Root cause (round-26/27): all commit-origin Simple (trap/squashAfter/
CSR serialize-after) squashes carry bb_idx=-1 (commit defaults bc_bb_idx=-1 for non-mispredict;
BAC fallback `_next_last_valid_bb_idx` is only seeded by BTB-miss placeholder, so -1 for BTB-hit)
→ `_bulk_squash_to` bb_idx<0 early-return zero-release → 0x1f8 younger rows never freed → pool full
→ frontend starve. round-21's swap (FTQ→_next_last_valid_bb_idx) was WRONG: it replaced one -1 with
another -1. Correct anchor = the squash-target instruction's OWN bb_idx from commit (head.robhi_bb_idx).

Fix: in commit-origin Simple/trap/squashAfter squash, seed bc_bb_idx from the head's
robhi_bb_idx (captured on the cycle SquashAfterPending/trap is set, while head still points at the
instruction — mirror line 1941 / capture at ~L2052). Then BAC `_bulk_squash_to` releases younger
0x1f8 rows → pool drains → program proceeds past 0x1f4 (set MIE) → interrupt #1 vectors to 0x404
(gold). This also corrects round-21's wrong choice.

### Grill gate result (2026-09-13) — CONSENSUS REACHED, Phase-2 AUTHORIZED

1. P1 直接授权调试根因，不做 commit 回溯。
2. P2 机制：池满 → BAC 背压（stall、不 push FTQ、等 robust release），不静默降级；spec-gap 关闭。
3. 泄漏核算并入 P1 审计；不变量：squash 释放 SM 条目 → 池满必瞬态，永久满 = 释放泄漏。
4. P2 先实现+合入；P1 串行后。
合并序：**P2 → P1**。P1 的 force-re-copy 要包含已合入的 P2。

### Phase 2 — Problem 1 round-13 EXPERIMENT: trap-release-anchor (USER-AUTHORIZED 2026-09-13)

User chose to first implement ONLY the trap-release-anchor single-point change and observe the
timeout result. The two "trap squashes exactly once" guards from prior arc (Commit state-machine
mutual exclusion `noSquashFromTC`/`trapInFlight` — ADR-0040 / 2026-08-14 ssip plan; and the Fetch P3
`trap_pending` deferral R1-EXT — 2026-09-03 fencei plan) must BOTH stay intact, and the implementer
MUST verify the trap fires at most one squash for this test after the change.

Mechanism (round-12, user-confirmed "trap is a block-end → release its own anchor"):
- **trap (Simple, type0) squash releases **[anchor..tail]** INCLUDING the anchor row** (trap BB is
  abandoned, its tail `j fail` @0x1a8 is wrong-path; release it).
- **mispredict (Corrective, type1) keeps (anchor..tail]** (anchor reused for retraining, keep
  `endBlocked=True`).
- Implementation: BAC Simple-from-trap request carries a release-anchor flag
  (`bpu_squash_release_anchor`); `_do_squash`/`_bulk_squash_to` consume it to also release the
  anchor for the trap case. **Do NOT unconditionally release the oldest row.**
- User explicitly warned: resembling how the 0x1f8 self-jump refill may still be needed (round-5) —
  this experiment only measures whether trap-release-anchor alone advances/clears the timeout.

**Verification required after the change (in copy, env-gated):**
1. `0x1a8` row is released (occ drops, not permanent-full at 0x1a8).
2. **Trap fired AT MOST ONE squash** for the test (no double/looping trap squash; check the Commit
   `trapInFlight`/`noSquashFromTC` guard and the Fetch P3 deferral are not violated — assert
   squash-one-shot either via existing guards or a new env-gated counter).
3. Does the timeout clear? If occ stays full due to 0x1f8 refill (round-5), report it — this
   experiment is diagnostic of whether trap-release-anchor ALONE suffices.

### Phase 2 — Problem 2 (v-clz) implementation directives
Implementer 完成 P2 于副本 `sa-clz-v-fail-pymtl3`（继承 analyzer 的 `CLZ_DIAG_CKPOOL` 诊断）：
1. 冷启动 own-ck 分配（`_complete_prediction` L1576 `cpred_chkpt_alloc_ghr`）拒绝（rdy() False /
   RuntimeError）时返回 `BPUPredictResp(bpu_predict_resp_valid=False, bpu_hist_full=True)`，
   镜像 L1617-1622 / L1134-1138 契约；`_own_ck=None` 预初始化留作防御性 hygiene。
2. 核实同周期已分配 target ck（`cond_bb_idx` L1198-1200）在背压返回前是否需显式释放/无害。
3. 不动 behavior 语义以外的其他逻辑。
4. 关闭 spec-gap：BPredUnit_Block_Spec §3.4/§3.5.3 或 ADR-0043 补记「ck/hist 池满 → BAC 背压
   stall、无 FTQ push、靠 squash 释放恢复」。
5. 验证：v-clz PASS + p-clz 孪生 + rv64uzbb 邻组（cpop/zext_h/rol/andn/orn/xnor + W 变体）
   + `-v-` 守卫（ziccid-v、fmadd-v、rvc-v）+ BPredUnit/BAC 块测试。
报告：Files changed（fix vs diagnostic 标注）/ Test results / plan-gap / copy path。
