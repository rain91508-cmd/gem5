# Plan-Set — 2026-09-02 CI 复测回归: p-lrsc TIMEOUT + 系统性 -v- FAIL + FrontEnd 块测试 (2026-09-02)

## Status

- **Phase 1 (Analyze): COMPLETE** — 3 analyzers 并行诊断(各自副本、env-gated 诊断、canonical 零改动),
  根因与机制均收敛。副本:
  - `sa-lrsc-timeout-pymtl3` (P1)
  - `sa-vv-fail-pymtl3` (P2)
  - `sa-frontend-fail-pymtl3` (P3)
- **Grill gate: PASSED (2026-09-02, user consensus).** 用户对 3 个机制达成共识,含对 P1 的机制修订。
  详见下方 "## Grill Gate Decisions"。

## 跨修复冲突 (Cross-fix conflicts)

三个问题有共同祖先(M1 `1d1c067722` + ADR0018 `acc574da31` 合并),且 P1/P2 都触及
`per_thread_fetch_cl.py`:

| 文件 | P1 | P2 | P3 | 冲突 |
|------|----|----|----|------|
| `per_thread_fetch_cl.py` | 只读(推断的 fetch-timing 变化是成因,非改动点) | **改动**: within-line fetch-fault surfacing | — | P2 写,P1 不写 — 无代码冲突,但 P1/P2 机制互斥吗?不 — P1 是 bpred/gshare 训练,P2 是 fault surfacing。P2 先合,P1 后合(P1 只碰 bpred_unit/gshare/bac,不碰 fetch)。 |
| `bpred_unit_cl.py` | **改动**: condBbIdx=-1 分支配 gshare checkpoint + cpred_train | — | — | 仅 P1。 |
| `gshare_cl.py` | **改动**: checkpoint-GHR restore | — | — | 仅 P1。 |
| `test_frontend_cl.py` | — | — | **改动**(测试侧) | 仅 P3;模型零改动。 |

**合并顺序**: P2(fetch fault,影响面最大)先 → P3(测试,独立)→ P1(bpred,最后,因它依赖
P2 合入后 -v- 恢复绿才能验证无回归)。P1/P2 无同文件冲突;P3 纯测试。

## Grill Gate Decisions (user, 2026-09-02)

### P1 (user-superseded mechanism — THIS IS THE AUTHORITATIVE MECHANISM)
用户裁决覆盖早期 "restore to loop-entry checkpoint" 机制。**按用户原话**:
1. **SC 测试应当大部分成功 → 0x208(SC-success,mostly NOT-taken)根本不应被安装进 BTB**,从而对 cpred 不可见 → 其 speculative 0-shift 不应进入 BHR。这从源头消除 GHR 毒化,而非修补 restore。
   - 诊断证据(已验证): HEAD 下 0x208 是 BTB hit 235× → 这正是反常——一个 mostly-not-taken 分支被安装了。
2. **预测器训练(BTB + gshare)必须使用分支的 last-2-byte 地址** `(pc + inst_size - 1) & ~1`(ADR0018 提案)。
   - **predict-time 地址无需改**——BAC 已改为用 end 地址预测(同代码)。训练端必须与预测端用同一 key,才能让 BTB 指示用哪个预测器条目。
   - 这同时关闭 ADR0018 的 documented-but-never-implemented 缺口(见 P1 的 "Spec/ADR ref + flags")。
- **验收不变**: p-lrsc <55K cyc (det=1); rv64ua-p-* 19/19; 邻居 amo*; 相关块测试全绿; M1-only 变体也须 PASS。

### P2 (user consensus)
**Within-line surfacing** — 恢复 Fetch_Block_Spec §3.9 within-line fetch-fault 情形(首个消费 faulted line 的指令上 surfacing 单次 fault,保留 ADR0018 straddle 情形)。

### P3 (user consensus)
**Stale-test fix (test-only)** — 捕获 demand 请求 (`icache_req_vaddr == align(current PC)`) 而非 `_pending_last_icache_req`;无模型改动。

## P1 — rv64ua-p-lrsc TIMEOUT (分类 a: M1 暴露的潜伏 frontend bug,ADR0018 部分修复未全修)

### Root cause
HEAD `277d631e1d` 功能正确(100K cap 下 exit=1 @60698 cyc)但超 60K CI cap ~700 cyc。
慢因: loop-exit 分支 `bnez a1`(0x210,always-taken)被**持续误预测**(91% mispredict vs base 3%)。
BTB-miss placeholder 携带 `condBbIdx=-1`,使 `cpred_train_req` 在 corrective-squash 与 commit-walk
两条路径上**永不触发** → gshare direction predictor 永不训练该分支 → 每迭代误预测 + refetch。
M1(StoreSet 依赖释放门控)已消除 violation storm(1007→5 LQ_VIOL),工作正常;ADR0018 修了
M1-only 硬 livelock,但未修训练风暴。

### Evidence (quoted)
```
base  [CPRED] pc=0x80000210 cond_taken=True 5228/5243 (99.7%)
HEAD  [CPRED] pc=0x80000210 cond_taken=True 99/394 (25%)
HEAD  [IEW_MISPRED] target=0x800001fc taken=True ~every 195 seqnum (288x/60K)
HEAD  [DEC_MISPRED] pc=0x80000210 btb_miss=True every iteration (3903x/30K)
HEAD  [CPRED] cond_bb= index climbs 0->1->2->...->29 (never stable); base alternates 0/1
```

### Affected blocks/functions
- `gshare_cl.py` `_lookup_req_method` / checkpoint-GHR restore on squash.
- `bpred_unit_cl.py` `_do_placeholder_alloc` / `_do_squash` / `_do_update_step`
  (cpred_train_req gated off when condBbIdx=-1).
- `bac_cl.py` `_generate_fetch_targets` (loop FT is_branch=False, BTB never installed).
- `decode_cl.py` Case-3 (BTB-miss PlaceholderOnly).

### Proposed mechanism (functional spec, NOT code) — USER-SUPERSEDED, see Grill Gate Decisions P1
**AUTHORITATIVE (user 2026-09-02):**
1. **BTB install/train gating:** a mostly-NOT-taken branch (SC-success 0x208) must NOT be installed in the BTB → invisible to cpred → no speculative 0-shift into the shared GHR. Root-cause removal of the poison, not a restore patch. (The BTB install decision must account for the observed direction — do not install a predominantly-not-taken branch.)
2. **Last-2-byte training key:** BTB + gshare training use `(pc + inst_size - 1) & ~1` (last-2-byte-aligned address), matching the predict-time end-address key BAC already uses. Predict-time address unchanged.
- Expected: 0x208 never shifts 0 → GHR stays at its 0xfffff fixed point → 0x210's index stays on the trained counter (3831) → converges in ~2 iterations → p-lrsc back to ~54-55K cyc.
- Superseded earlier draft (historical only): restore 0x210 to a pre-loop-body/loop-entry checkpoint on mispredict.

### Repro + validation
- Repro: `cd src/cpu/pyo3 && export PYO3_PYMTL3_COPY=sa-lrsc-timeout-pymtl3 && PYMTL3_SEED=0
  PYTHONHASHSEED=0 PYMTL3_DETERMINISTIC_SCHED=1 python3 _run_one_test_worker.py rv64ua-p-lrsc
  --max-cycles 60000` → TIMEOUT; at 100K → exit=1 @60698. Gold: `spike-traces/rv64ua-p-lrsc.trace`.
- **Acceptance:** p-lrsc completes <55K cyc (det=1); rv64ua-p-* 19/19 PASS; rv64ui-p-sw unchanged
  (2394/1/fq=32 control); neighbors rv64ua-p-amo*; block tests BPredUnit/BAC/Decode/Fetch/FTQ/ICache/
  StoreSet/SQStore/LQCore/LSQParent green. M1-only variant must also reach PASS (shares training root).

### Spec/ADR ref + flags
- Specs: BPredUnit_Block_Spec §2.5/§3.6 (placeholder + training); ADR 0014 (btb-miss-no-hist),
  0015, 0016 (end-of-bb release).
- **FLAG — spec-gap (RESOLVED by grill):** spec does not define how a BTB-miss placeholder
  (condBbIdx=-1) gets its direction predictor trained — resolved: last-2-byte training key + no-BTB-install
  for mostly-not-taken.
- **FLAG — hard decision (RESOLVED by grill):** frontend/bpred fix (bpred_unit/gshare), a different area
  than M1/ADR0018 — authorized.
- **FLAG — ADR0018 divergence:** ADR0018's documented proposal (last-2-byte BTB/predictor indexing,
  `I = (branch_pc + inst_size - 1) & ~1`) was never implemented — `git show acc574da31 --stat | grep bac_cl`
  = 0 lines. User's P1 mechanism #2 closes this gap. Treat as ADR0018 implementation-completion, not a new ADR.

## P2 — 系统性 -v- FAIL exit=841 (173 项)

### Root cause
ADR0018 line-attributed fetch fault **dropped the within-line fetch-fault case**. Old code surfaced a
fault DynInst immediately when an icache response carried a translation fault; ADR0018 stores the fault
on the cache-line buffer entry, surfaced **only when an instruction straddles INTO the faulted line**
(`_merge_fault` at `per_thread_fetch_cl.py:1133`). When fetch lands INSIDE a faulted line — the normal
`-v-` demand-paging case after `sret` to an unmapped user page — the fault is never emitted. The
zero-filled line decodes as `machInst=0` → pyisa `unknown` → FUPool raises **mcause 2 (illegal
instruction)** instead of **mcause 12 (instruction page fault)**. Illegal is not delegated (medeleg
bit 2 = 0) → M-mode `mtvec` → `terminate(841)` → exit 841 on every -v- test. `ui-v-ld_st` is the same
bug (its 08-31 value came from a different data path; current 841 signature is this regression).

### Evidence (quoted)
```
[PTF] FAULT-RESP txn=2 idx=2 vaddr=0x2a00 pc=0x2a00 fault=12 fault_addr=0x2a00
[PTF] FETCH-ON-FAULTED-LINE pc=0x2a00 active=1 line_fault=12 fault_addr=0x2a00 ftq_end=0x2a20
[COMMIT] TRAP-DELIVERY fc=2 cause=2 cur_prv=0 del_csr=0x302 deleg=0xb100 bit=0 pc=0x2a00
RESULT rv64ua-v-lrsc exit=841 cycles=4479 status=FAIL
```
`deleg=0xb100` has bit 12 = 1 (fetch page fault IS delegated to S-mode), bit 2 = 0 (illegal is not).

### Affected blocks/functions
- `per_thread_fetch_cl.py` `_process_cache_completion()` (fault-response path stores fault on line,
  does not surface it) and `_fetch()` main extraction loop (build_inst passes no fault for within-line).
  Only surfacing = straddle/merge path.
- Secondary (evidence only): `commit_cl.py` `_build_head_trap_dict` delegation works correctly.

### Proposed mechanism (functional spec, NOT code)
Restore Fetch_Block_Spec §3.9 "translation faults embedded in a NOP DynInst and flow to Commit" for the
**within-line** fault case, keeping ADR0018's line-attributed straddle behavior for the
speculative-peek-ahead case:
1. **Surface the line's fault when the fetch loop consumes instructions from a faulted line.** In the
   main extraction path, when `_pending_fetch_buf_fault[active] != 0`, emit the fault on the **first
   instruction fetched from that line**: `build_inst(pc=current_pc, next_pc=current_pc+inst_size,
   fault=_pending_fetch_buf_fault[active], fault_addr=_pending_fetch_buf_fault_addr[active])`, then
   stop the fetch loop for that line (one fault DynInst per faulted-line encounter, NOT one per
   instruction).
   - fault_addr (mtval) must be the **line VA** (`_pending_icache_buf_vaddr[idx]`, per ADR0018's
     Spike-parity note) so `handle_fault` maps the right page.
2. **Keep ADR0018's straddle-surfacing** (`_merge_fault`) for a mapped line's last instruction that
   straddles into a faulted next line (Spike validates mepc=spanning-PC, mtval=straddled-VA).
3. **Restore the deferral path** (`fault_pending_valid`/`fault_pending_data`) for full-fetch-queue /
   `delayedCommit` case, per spec §3.9 — currently dead under ADR0018.
4. Do NOT gate the fault on "peek vs demand" at surfacing — the fault belongs to any instruction that
   consumes the faulted line. Peeked-line protection preserved because a peeked line's fault is only
   surfaced when actually consumed.
**Net invariant:** every consumed fetch line with a translation fault produces exactly one
fetch-fault DynInst with mcause=12 + line VA, before any decode of its (zero) data.

### Repro + validation
- Repro: `cd src/cpu/pyo3 && PYO3_PYMTL3_COPY=sa-vv-fail-pymtl3 PYMTL3_SEED=0 PYTHONHASHSEED=0
  python3 _run_one_test_worker.py rv64ua-v-lrsc --max-cycles 200000` → exit=841 (also rv64uf-v-fadd,
  rv64ui-v-ld_st, any -v-).
- **Validate:** all 173 -v- (run_all_vv_80000.sh, 200K cap) >= 170/173; specifically rv64ua-v-lrsc,
  rv64uf-v-fadd, rv64ud-v-fcvt_w, rv64ui-v-ld_st, rv64uc-v-rvc PASS. -p- twins stay PASS. Block tests:
  FrontEnd/test_per_thread_fetch_cl.py, Fetch/test_per_thread_fetch_cl.py,
  Frontend/test_frontend_cl.py, ICache/test_icache_cl.py.

### Spec/ADR ref + flags
- Spec: `Fetch_Block_Spec.md` §3.9 Fault Handling (violated for within-line case).
- ADR: `docs/superpowers/o3_core/adr/0018-ft-true-end-driven-peek-covers-line-straddle.md`
  **Status: Proposed (grill — pending §Gates)** — landed port satisfies decoupled-peek-advance gates
  but **violates Gate 2** ("a peek-prefetched line's fault is surfaced when consumed, not discarded").
  ADR's R6(1)-removal claim assumes existing line-fault handling that the same commit deleted.
- **FLAG — SPEC-GAP:** ADR0018 is `Proposed`, Gate 2 unfulfilled. Grill may choose:
  (a) implement within-line surfacing per this report = full Gate 2 compliance; or
  (b) revert the fault-handling half of ADR0018 to pre-`acc574da31` immediate-fault + deferral path
      while keeping the decoupled peek.
- **HW-friendly:** one-fault-per-faulted-line is a small state machine (line-fault flag consumed on
  first fetch); existing `fault_pending` registers provide the deferral path.

## P3 — 3 个 FrontEnd 块测试 FAIL (STALE TEST)

### Root cause
`test_frontend_cl.py` `TestInternalInterfaces` tests capture the icache txn_id from
`fe._pending_last_icache_req` (the LAST request the spy recorded) and inject the data response for that
txn. Under ADR0017/0018 the per-thread fetch emits TWO icache requests per activation: DEMAND for the
current line (txn=1, vaddr=0x0) then FTQ-peek prefetch requests for NEXT-FT lines (0x40, 0x80, ...).
`_pending_last_icache_req` therefore holds the PEEK request (txn=2, vaddr=0x40), not the demand. The
response is matched to the peek entry → fills the shadow buffer with 0x40 while `_pending_pc` stays 0x0
and the demand line is never filled → extraction never runs → PC never advances. Tests PASS on
pre-ADR0018 HEAD, FAIL on ADR0018; test file byte-identical across both commits (never updated).

### Evidence (quoted)
```
[PTF.resp] status=0 pc=0x0 icreq_v=True icreq_vaddr=0x0 txn=1 pop=False peek_adv=False  <- demand issued (cycle 3)
[PTF.tick] peek_valid=True peek_start=0x20 peek_end=0x40 buf_count=1                       <- peek seeded next cycle
[PTF.comp] txn=2 idx=2 fault=0 state=1 pc=0x0                                              <- response matched to PEEK entry 2
[PTF.tick] fbuf=[False,True] fbufpc=['0x0','0x40']                                         <- shadow filled with 0x40, NOT 0x0
E AssertionError: Per-thread PC should have reached end_pc, got 0x0 / assert 0 >= 32
```
Fix-direction proof (response re-targeted to demand txn=1, line 0x0): `FINAL pt_pc=0x20 fq_size=0 PASS`.

### Affected blocks/functions
- **Test** `src/cpu/pyo3/pymtl3/o3-block-tests/FrontEnd/test_frontend_cl.py`:
  `test_pop_head_clear_history_dispatched` (L2246), `..._buffered_before_dispatch` (L2327),
  `test_per_thread_round_trip_inst_count` (L2397). All use `_pending_last_icache_req` capture pattern
  (L2241-2270, 2342-2343, 2408-2409).
- **Model** (unchanged, correct): `per_thread_fetch_cl.py` tick/_fetch/_fetch_cache_line/
  _issue_peek_icache_request, `fetch_cl.py` _build_tick_req/_process_per_thread_resp, conftest
  `_icache_spy` (_pending_last_icache_req).

### Proposed mechanism (functional spec, NOT code)
**Update the tests to drive the DEMAND (current-line) request, not the last-issued request.** Capture
the request whose `icache_req_vaddr == align(current PC)` (== 0x0), i.e. the FIRST request of the
activation cycle, rather than `_pending_last_icache_req`. Concretely, the spy/harness should either
(a) record the first request per cycle (or the one with lowest vaddr / matching the current fetch line)
into a new spy attribute (e.g. `_pending_demand_icache_req`), or (b) filter `_pending_last_icache_req`
by `icache_req_vaddr == 0x0`. Response driven with that demand txn. Optionally assert len>=1 and that
the demand request exists — keeping the test meaningful against the dual-request interface.
No model change. Alternative (NOT recommended): feed responses for every outstanding request in order
(couples test to prefetch internals).

### Repro + validation
- Repro: `cd src/cpu/pyo3/sa-frontend-fail-pymtl3/o3-block-tests && export
  PYO3_PYMTL3_COPY=sa-frontend-fail-pymtl3 && export
  PYTHONPATH="$PYO3_PYMTL3_COPY:$PYO3_PYMTL3_COPY/pyisa/out" && python3 -m pytest -q -p no:pymtl3
  -p no:hypothesis FrontEnd/test_frontend_cl.py -k "per_thread_round_trip_inst_count or
  pop_head_clear_history" --no-header` → 3 failed; after swap-in of pre-ADR0018 model files → 3 passed.
- **Validate:** the 3 tests PASS (pt_pc>=0x20, fq_size>0); full FrontEnd suite 69→72 passed. Model
  untouched; ADR0018 ISA validation still holds (rv64ua-p-amomax_d PASS @1079).

### Spec/ADR ref + flags
- ADR 0018 (`0018-ft-true-end-driven-peek-covers-line-straddle.md`, Proposed) + ADR 0017 (Accepted)
  document the dual-request (demand XOR peek) interface; it is working. Tests never tracked it.
- **STALE TEST** (not a model bug). **No spec gap.** No STOP required.

## Phase 2 merge order (per conflict section)
P2 (fetch fault) → P3 (test, independent) → P1 (bpred, last; relies on P2 restoring -v- green).
P2/P3/P1 copies: `sa-vv-fail-pymtl3`, `sa-frontend-fail-pymtl3`, `sa-lrsc-timeout-pymtl3`.
P2 + P3 touch disjoint files (`per_thread_fetch_cl.py` vs `test_frontend_cl.py`) → may implement in parallel;
P1 (bpred_unit_cl.py / gshare_cl.py / bac_cl.py) runs after P2 verified (its validation needs -v- green),
or in parallel since it touches no fetch/test files — the main agent will merge P2→P3→P1 serially regardless.
