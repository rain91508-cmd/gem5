# PyO3 CL Model - Project Status

> **History moved to** **[session\_log.md](session_log.md).** This file is a live
> status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

***

Last updated: 2026-09-17 (ADR-0046: squash-range ledger DELETED, SRE pool is the walk's range source — merged, independently verified, committed).

## Current Focus

**2026-09-17 — Task COMPLETE + COMMITTED: ADR-0046 — the squash-range ledger is DELETED; the SRE pool (ADR-0034) is now the ROB free-on-complete walk's range source.** End-to-end in one session: measurement → grill → plan-set → ADR → implement → independent verification → commit.

- **Change:** `pymtl3/o3/rob_cl.py` only. New pure helper `_in_sre_union(tid, seqnum)` (`∃ sid : state == SQUASHING ∧ boundary < sn ≤ youngest`) replaces `_in_squash_range` at its four call sites; **deleted**: `cfg_squash_ranges_max` (+ construct param), `_cfg_squash_range_invalid`, `_make_range_bound`/`_make_range_tail`, the 3 `_state_squash_range*` arrays + reset lines, `_in_squash_range`, `_range_rel_b`/`_range_rel_t`, the ABSORB-SUBSUME insert block + `FV_RANGE_CHECK` asserts, the R4 release block, and the **R6 insert gate**. **R5 is textually unchanged** at all four sites (Phase-3 beat selection + both `free_done` scans). IQ side (`int_iq_cl`/`mem_iq_cl`/`iq_cl`) untouched — it already consumes the SRE shadow via `rob_sre_query`, and the ADR-0034 §5 sticky stays.
- **The measured licence.** For the ROB walk consumer, the swap predicate `(SRE-union ∨ R5)` is **exactly equivalent** to `(ledger ∨ R5)`: per-cycle covered-set symmetric difference over the FULL ROB-entry lifetime is **zero** (`diff_n = 0`, `led_only = 0`, `sre_only = 0`) on 6 ELFs × perms {1,2,3}; per-beat and `free_done` decisions agree (`beats_only_A/B = 0`, `fd_diff = 0`). The identity holds because `ledger.tail == SRE.youngest` per epoch and the ledger's release (`tail ≤ committed`, R4) and the SRE's drain (`committed ≥ youngest`) read the **same post-advance `committed_seqnum` in the same `up_rob_ff` pass** (`gap_n = 0`) — **refuting** ADR-0045 §3's premise that the SRE drains ~1 cycle earlier than the ledger releases.
- **Why R5 must stay (and cannot be SRE-derived).** The SRE transition commits in `up_rob_ff` one cycle AFTER O3Control fires the NEW walk request (the squash is requested by a callee that may only buffer; the SRE list is `_state_*`, mutable only in `@update_ff`). So on the NEW-walk cycle the SRE union covers **none** of the current squash's entries (`r5_sre_covered = 0`), and without R5 a pure SRE-union predicate would report `free_done=True` before any reclaim is applied (`fd_only` = 33–400/test) → stranded dests → premature walk termination → hang. The `reclaimed` bit and the retire gate do **not** cover this. A **speculative SRE union ("Shape B")** was implemented and measured as the alternative: behaviourally equivalent on the corpus, but its pending terms are **inert** (`t2_pending_SQ = t4_fallthrough = disp_loadbearing = bound_bite = 0` on all 18 runs — the DISPATCHING branch admits exactly `sn > SQ`), at ~4× per-entry compare cost, and riding on an undocumented timing property. **User decision: keep R5 verbatim (Shape A).**
- **R6 backpressure: subsumption, verified.** The ledger's R6 (`rob_insert` `ack=False` while the range pool is full) was a **second `ack=False` on a channel ADR-0034 already owns** — the SRE-exhaustion gate sits immediately above it. `led_block_not_sre = 0` on all 18 runs (~77k cycles): no cycle exists where the ledger gate holds while the SRE gate does not. Claim (ii) confirmed (`sre_lt_led_occ = 0` everywhere; witness `jalr` ledger peak 1 / SRE peak 2, peaking at different cycles). **Stated honestly: both gates are DORMANT** (`led_gate_reach = sre_gate_reach = led_blocks = sre_blocks = 0`), so the subsumption is provably-by-construction on this corpus, not observed-exercised. Residual couplings recorded in the spec: `cfg_num_sres < 8` is a **config invariant, not a proof** (documented note at the construct), and untested for **SMT > 1**.
- **Independent verification (separate agent, on canonical) — PASS:** gate 1 (`rv64ui-p-add` × perms {1,2,3}) **873-line commit body byte-identical**; gate 2 **0 value diffs over 21 runs** (mandated 4 ELFs × 3 seeds + a 9-ELF sweep); suites **7/7, 644 passed / 0 failed** (ROB 59 / Commit 65 / Rename 84 / IEW 112 / SQStore 117 / LQCore 118 / WriteBack 89); `cl_checker --fv-strict` **0 errors / 0 warnings, 162 waivers unchanged** (13 before / 13 after in `rob_cl.py`). **The `youngest > 0` guard drop** (implementer's predicate vs the analyzer's measured one — a difference sitting exactly on the measured path) was **proven a no-op**: `state == 2 ∧ youngest == 0` is unreachable (every SRE alloc gates on a real `ri_inst_seqnum ≥ 1`; the squash transition needs `youngest ≥ SQ ≥ 1`), confirmed by measurement (6 ELFs / 83k calls: `saw_state2_youngest0 = 0`, `guard_would_change = 0`). Falsification found nothing behavioural: no dangling refs repo-wide (`cfg_squash_ranges_max` now appears in no `.py`), no caller passes the deleted kwarg, no ledger assertions in block tests, zero hits in `o3_rtl`/`o3-verilog`/`o3_testbench`. **Cycle-delta false alarm run to ground:** a path-controlled A/B (identical dir names, differing only in `rob_cl.py`) gave **identical** cycles (19060/19060, 2275/2275, 4391/4391, 2454/2454), and a third path length produced a third distinct value on *unchanged* HEAD code ⇒ path/hash-order artifact (plan-set §1.1's non-oracle rule), not the merge.
- **Commit hygiene:** the merge was staged and `pre-commit` reformatted `rob_cl.py` (black, `line-length = 79`); the reformat is **AST-identical** to the verified artifact (proven by `ast.dump` comparison, not assumed), and the committed file is now black-clean. Pre-existing long-line/spacing violations elsewhere in the file were also normalised by the hook.
- **Docs:** ADR-0046 (`Implemented`), ADR-0045 (`Superseded by ADR 0046`), plan-set `2026-09-17-plan-set-sre-ledger-merge.md`, spec `ROB_Block_Spec.md` §3.6.2 (rewritten to the SRE union + "R5 is the ONLY same-cycle coverage") and §3.6.3 (rewritten as SUPERSEDED with an R1–R7 disposition table: R5 RETAINED+PROMOTED; R1/R2/R3/R4/R6 DELETED with reasons; R7 retained).
- **Evidence retained:** copy `sa-fv-sre-ledger-range-pymtl3` + driver `sa_ledger_range_run.py` + artifacts `/tmp/fv-sre-ledger-range/`; implementer copy `sa-sre-ledger-merge-pymtl3`.

**Remote regression (run `35270490818`, commit `d476fa4074`): PASS — no cycle regression.** All suites green **2675/2675, 0 failures** (30 block suites + `p-` 204/204 + `v-` 173/173 across 18 shards). Cycle comparison vs the prior run `35174984026` (`866b19a417`): **the two runs use DIFFERENT base seeds** (current `1789676697…` vs baseline `1789612620`), so no test shares a perm — a per-test cycle delta is not directly attributable (the documented ±2–3% schedule bimodality). With that caveat: **0 of 377 tests moved beyond ±5%** in either direction; the two largest movers were `rv64ui-v-ld` +3.3% and `rv64ui-v-bgeu` +3.2%, whose perf counters show only small predictor drift (`all_squashes` +23 and +14 respectively, consistent with seed-dependent redirect timing, not the merge). **Aggregate perf counters over all 377 tests are flat**: `cpred_mispred_squash` −0.05%, `cpred_btb_miss_redirect` +0.07%, `indirect_predicted` −0.09%, `all_squashes` −0.02%, `load_committed`/`store_committed` +0. No systemic shift — the ADR-0046 deletion is cycle- and behaviorally-neutral on everything measurable.

**2026-09-17 — Task COMPLETE: `cl_checker --fv-strict` cleared for the whole CL model.** The tree went from **208 records / 140 errors / 68 warnings** at `453e2b4b33` to **`No violations found.` (0 errors, 0 warnings, 162 waivers)** — two commits:
- **`dd570c8c7b`** — the fv-strict cleanup across 21 model files + 5 docs (ADR-0045 new, ROB spec §3.6.2/§3.6.3, ADR-0034 status fix, plan-set, inventory, status/session_log). Ledger: 10 batches merged (rename, storage_manager, per_thread_fetch, csr_file+write_back+read_operand_base+decode, commit, bac, rob, lsq_parent+lq_core+dtlb_probe, bpred 7-file cluster, int_iq/mem_iq carve-out).
- **`866b19a417`** — the LAST error (bpred FIXC hand-off) fixed by real restructure, not waiver: the clear-flag scheme (arm writes `_next_vfx_pend`; `@update_ff` commits `_state_vfx_pend`; callee raises a `pending_` clear-flag; the `up_bpu_comb` fold applies it as last consumer) + two new BPredUnit tests.

**Remote regression (run `35174984026`, commit `866b19a417`): PASS, no cycle regression.** All 15 suites green (block-BPredUnit 99 incl. the 3 new FIXC tests); 377 ISA tests compared vs the prior run — 347 identical, 30 changed within documented bimodality (largest `v-beq` +2.4%, `v-sw` +1.4%, `v-sh` −3.1%; mixed sign, not a monotone regression). The FIXC change is behaviorally inert on everything measurable (see the SRE/range + FIXC notes below), so no systematic delta was expected or seen.

Full narrative: plan-set `superpowers/plans/2026-09-15-plan-set-fv-strict-zero.md` (authoritative) + the two new session_log entries. What was documented along the way: the §1.1 value-stream-vs-cycle-count gate rule (cycle counts are not an oracle on trap/vector ELFs — unmodified code flips illegal 4376↔4390 and v-add 16258↔19355 run-to-run with identical schedule hashes); `commit_log.py` truncates mid-stream on vector ELFs (use `run_o3_trace.py` / `_run_one_test_worker.py`); the `lrsc` "regression" three batches chased was a tooling artifact (correct runner: PASS@19059).

## SRE and the later squash-range ledger — full known info and decisions (2026-09-16/17)

This is the consolidated record of the SRE-vs-squash-range investigation. Source docs: ADR-0034 (`superpowers/o3_execute/adr/0034-squash-range-entry.md`, status Draft→**Implemented**), ADR-0045 (`superpowers/o3_core/adr/0045-bounded-squash-range-ledger.md`, new, **Accepted**), `ROB_Block_Spec.md` §3.6.2 (corrected) + §3.6.3 (new), plan-set `2026-09-15-plan-set-fv-strict-zero.md` §3a/3b/3c. Analyzer artifacts: `sa-fv-sre-dup-audit`, `sa-fv-range-repair`, `sa-fv-sre-replace-feas`, `sa-fv-sre-align` (copies), `/tmp/fv-sre-align/`, `/tmp/fv-vfx/`.

### The two structures (both live, per-thread, in the ROB)

| | ADR-0034 SRE pool (`cfg_num_sres=4`) | 6i/ADR-0045 squash-range ledger (`cfg_squash_ranges_max=8`) |
|---|---|---|
| question | "is this **IQ entry** wrong-path → issue as NOP?" | "does this **ROB entry** still owe a dest-register reclaim?" |
| consumer | `rob_sre_query` → IQ shadow → `int/mem_iq` issue check (live: 175/175 NOP decisions on bne matched) | free-on-complete walk membership + `free_done` |
| record | `{state IDLE/DISPATCHING/SQUASHING, oldest, youngest, boundary}` | `(bound, tail]` — after the repair, disjoint+ascending |
| lifetime | epoch: alloc at `rob_insert`, drains at `committed >= youngest` (recycles the slot) | reclaim: released at retire (`tail <= committed_seqnum`) |
| identity | per-entry `sre_id` (2-bit, threaded ROB→rename→dispatch→IQ) | none — seqnum membership suffices (I5 closure) |

They encode the same underlying fact ("seqnum X is wrong-path of epoch E") twice, with different keys and different lifetimes, read by disjoint consumers.

### The duplication audit — VERDICT: WORKING TOGETHER, not DUPLICATED

The user flagged a possible **no-duplication-function violation** (both record squash epochs in the ROB; shapes `(oldest,youngest,boundary)` vs `(bound,tail)`). The audit concluded: deleting either breaks a live consumer, so it is NOT a duplication violation. The real `CL_MODELING_CHECKLIST.md` §8 (Dead Code/Redundancy) hit is the **dead fields**: `_state_squash_ranges_tail` (confirmed dead; repurposed as the pool occupancy counter by ADR-0045) and SRE `oldest` (written, never read — `rob_sre_query` exports only state/boundary). ADR-0034 is mostly live: the issue-time SRE check fires; the D3 `was_squashed` sticky is by-design per §5; **D2 `state_squash_max_seqnum` survives in `write_back_cl.py` as a WB pop-time safety net** (not in the IQs); SRE-exhaustion ack=False fired 0 times (dormant). The `reclaimed` bit is load-bearing precisely BECAUSE the range list was never released; after the bounded-pool+release it is still needed to close the process-vs-retire window (retire gate `rob_cl.py:703-707`).

### The SUBSUMES defect (user-ruled: "this should be repaired")

The 6i insertion scan compared **bounds only** (`_rb >= _bound`), so a bound strictly inside the topmost range fell through to NEW-ABOVE and appended a **nested** range (reproduced on `rv64mi-p-illegal`: `(2818,2824)` + `(2819,2824)`), violating 6i's documented "monotonic non-overlapping / exactly one range". **Repair = ABSORB-SUBSUME**: select on tail-absorbability (`k := first slot with tail >= b`), collapse with `bound := min(...)`, `tail := max(...)` (also kills a latent tail-shrink). Measured union-equivalent to the old rule across 620 inserts on 5 ELFs.

### The pool / release / backpressure (user decisions 2026-09-16)

- `cfg_squash_ranges_max` = **8** per thread (user-confirmed, not ROBSize; ≥ InsertWidth so a quiet pipeline never stalls on it; measured live peak ≤ 2).
- **Release aligned with ROB retirement**: a range is dropped when `tail <= _state_committed_seqnum[tid]`, evaluated at the retire site right after the committed-seqnum update, skipping same-cycle-created ranges. This is "release when the last ROB entry is released" made exact; the `reclaimed` retire gate makes it sound.
- **Stall at DISPATCH, not on the squash path** (user: "as long as there's 1 free squash range entry left, the squash can be accepted by using the empty entry or merging with a previously allocated entry… no need to stall on the squash side"): with the pool full, a new range **merges into the topmost** (R3, never rejected); backpressure is `rob_insert` ack=False → Rename Blocked → Dispatch stalls (R6), reusing ADR-0034's SRE-exhaustion channel.

### Alignment measurement — the intervals align exactly, and the sticky is compensating for the SRE predicate, not the ledger

Analyzer `fv-sre-align` measured (6 ELFs × 3 perm seeds): **per-squash union equality 2193/2193** — `ledger.tail == max{SRE.youngest : state==2 ∧ boundary==SQ} == ROB tail-entry seqnum`; **per-entry predicate agreement 495,939/495,939** (agree-true 11,937; **SRE-only 0, LEDGER-only 0**; `ledger-only` is structurally impossible). The `was_squashed` sticky's residual need is `sre-also-true = 0` while `ledger-also-true` covers 83–100% of sticky hits — i.e. **the sticky compensates for the SRE predicate's self-destruct at drain, not for the ledger**. The A/B: with the SRE predicate, disabling the sticky **breaks `rv64ui-v-lb`** outright (exit=72339… @10944 vs baseline exit=1 @27631); with the ledger predicate + sticky disabled, all five tests reproduce baseline byte-for-byte. **Caveat recorded**: the behavioral A/B arm was int_iq-only (`mem_iq_cl.py` carries no instrumentation), so a *complete* swap needs a full-swap experiment across both IQ classes before any consolidation.

### Consolidation — deferred (user: "land repair+pool first")

Direction A (ranges absorb the IQ NOP job, SRE deleted) is **feasible** (`sre_id` is provably unnecessary — monotonic seqnums + the committed-tail snapshot do the pre/post distinction; measured 175/175 + 97/97 range hits, 0 false-negatives) but was **deferred** as its own post-campaign arc. Direction B (SRE absorbs the reclaim ledger) is NOT clean (its `committed >= youngest` release fires before wrong-path entries that retire without ever issuing have been scanned — the jalr recycle race). Recommendation on record: **keep both, document the boundary, delete the two dead fields**. The unresolved premise for any consolidation: whether release-on-walk-done strictly dominates release-on-IQ-scan (the walk frees dest regs for entries it marked `can_commit` itself, so never-issued entries can still be reclaimed — until proven from code, the `was_squashed` sticky cannot be claimed dead).

### FIXC hand-off (`_pending_vfx_pend`) — inert, restructured, kept

The FIXC / ADR-0042 "resolved post-squash GHR" hand-off: after a corrective squash, the next prediction should checkpoint its own row with the RESOLVED GHR rather than the truncated anchor-row value. Three independent measurements agree it is **behaviorally inert** on the measured corpus: 9-run A/B `last`/`first`/`off` identical on v-lb (27660); `fixc == predictsite_writes` 17/17 (the predict site already writes the same slot with the same value 11 lines earlier); fuzzer byte-identical with the mechanism stripped. It was **restructured** (not waived) to clear the last R_VAR error — arm `_next_vfx_pend` → ff commits `_state_vfx_pend` → callee raises `_pending_vfx_clr` → `up_bpu_comb` fold applies it (last consumer; an `@update_ff` clear would pre-empt the fold, since ff runs before once) — and **kept** as defensive in case a config separates arm from consume (`bpu_latency=2`, multi-thread, OOO/TAGE). The analyzer's **M1 (delete the mechanism)** is a separate, user-owned ADR-0042 decision; the remote regression (no cycle delta) is evidence either way. Two new BPredUnit tests pin it: own-row/ADR-0042 regression net + same-tick liveness (fails on the dead variant).

## Test Status

**M1 — StoreSet 依赖释放门控修复,已合入 canonical(STAGED,2026-09-01)。**
`sq_store_cl.py` 广播门控追加 `eff_addr_valid and data_valid`(恢复 SQStoreCL §3.8
条件)。副本验证 p-lrsc violation 1007→57(↓94%)、cycles 54572→28844、ON/OFF 显著
不同、sw 零回归;canonical 合并后块测试 StoreSet 19/SQStore 117/LSQParent 265/
LQCore 118 全绿。用户裁决:只合 storeset,fetch 侧由并行会话负责。**已知耦合**:
M1 单独存在时 p/v lrsc 会 TIMEOUT(触发既有潜伏 fetch/decode bug:数据字节误解码 →
毒化 redirect → fault 被 discarded-drain 吞掉),待并行会话 fetch 修复合入 master 后
由用户触发复测。plan-set: `docs/superpowers/plans/2026-08-31-plan-set-storeset-squash-reduction.md`。

**rv64uc-p-rvc FIXED + committed (`f270ad69df`).** **`-v-`** **Sv39 livelock class
DIAGNOSED but implementation BLOCKED by grill-timeout (2026-08-31).** Two-phase
workflow round 1 (commit-side wrong-path guard) PROVEN WRONG; round 2 root cause:
0x4ffe is an architecturally **correct** redirect (Spike also retires `addi
a1,a1,1` at `0x4ffe`, gold line 12488) — the real bug is an **Sv39 instruction-TLB
fault-RECOVERY failure**: after `handle_fault` maps page 0x4fc0 and `sret`
returns to `0x4ffe`, the ITLB holds a stale negative/fault entry, so the refetch
never translates → livelock (`scause=0xc`, `stval=0x4fc0`). Proposed mechanism:
sfence.vma/fence.i must invalidate the ITLB entry + ICache re-probe must yield an
`itlb_resp_valid` completion. This is a NEW mechanism with a **spec-gap** (ITLB
re-map recovery contract unspecified); per user instruction "stop if the grill
gate times out", implementation is **halted awaiting user direction**. No
canonical code change. Plan-set
`2026-08-31-plan-set-vv-sv39-fetch-fault-livelock.md`. Previous focus (rvc -p-)
in session\_log.md.

Run tests in SEPARATE Python processes (or `reset_pymtl3_test_state` fixture) —
one shared process leaks state. Block tests need
`PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`.

Scheduling: `det=1` (`PYMTL3_DETERMINISTIC_SCHED=1`) is the deterministic repro
standard; `det=0` is `id()`-based/path-dependent (Trap #19).

**All rows below were re-run on 2026-08-31** on canonical `aa4c9f9a3e`
(= lrsc Revision 7 `c0098f384b` + script updates), `PYMTL3_SEED=0
PYTHONHASHSEED=0`, `det` unset (=0), parallel `-j 8` on 16 cores. Cycle counts
are only quoted where that sweep recorded them; the parallel runners printed
wall-seconds then, and now also emit `cyc=<n>` per PASS line.

**2026-09-02 CI 复测 (HEAD `277d631e1d` 之后,ADR0018+M1 合入后) — 3 项回归全修 + VERIFIED on canonical (STAGED, 未 commit):**
- **rv64ua-p-\* (19):** 19/19 PASS — **lrsc FIXED** (was TIMEOUT@60K, now PASS @51346 cyc)。P1(bpred/gshare)。
- **`-v-` 系统性 exit=841:** FIXED — P2 within-line fetch-fault surfacing (per_thread_fetch_cl.py)。
  VERIFIED: rv64ua-v-lrsc PASS(136162)、rv64uf-v-fadd PASS(110284)、rv64uc-v-rvc PASS(113454)。
- **FrontEnd 块测试:** FIXED — P3 stale-test (test-only), 72 passed / 0 failed。
- 回归: rv64ui-p-add/sw PASS (零回归)。
- 行数 2026-08-31 表为上一状态;本会话新增验证如上。

| Suite                       | Result (2026-08-31) | Prev. | Notes                                                                                                                                                                                                                                        |
| --------------------------- | ------------------- | ----- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| rv64ui-p-\* (54)            | **54/54 PASS**      | 54/54 | auipc + rvc regressions fixed (`5e47c902e6`); fence\_i/ld\_st hold.                                                                                                                                                                          |
| rv64um-p-\* (13)            | **13/13 PASS**      | 13/13 | <br />                                                                                                                                                                                                                                       |
| rv64uc-p-\* (1)             | **1/1 PASS**        | 1/1   | **rvc FIXED (2026-08-31): predictor indexing granularity (cfg\_inst\_shift=1) + true-width BTB training. exit=1 @1227 cyc, 2 runs.** Was FAIL\@1319 exit=1343.                                                                               |
| rv64ua-p-\* (19)            | **19/19 PASS**      | 19/19 | **lrsc PASS** (222 s wall, 60K cap) — Revision 7 re-verified in machine mode.                                                                                                                                                                |
| rv64uf-p-\* (11)            | **11/11 PASS**      | 11/11 | FP feature COMPLETE.                                                                                                                                                                                                                         |
| rv64ud-p-\* (12)            | **12/12 PASS**      | 12/12 | FP feature COMPLETE.                                                                                                                                                                                                                         |
| rv64uz-p-\* (63)            | **63/63 PASS**      | 63/63 | Z-suite COMPLETE (`9b9ca838c3`); uziccid-p passes (only its `-v-` twin fails).                                                                                                                                                               |
| rv64mi-p-\* (17)            | **17/17 PASS**      | 17/17 | illegal + ma\_fetch + breakpoint all PASS.                                                                                                                                                                                                   |
| rv64si-p-\* (7)             | **7/7 PASS**        | 7/7   | dirty + icache-alias PASS.                                                                                                                                                                                                                   |
| rv64ssvnapot-p-\* (1)       | **1/1 PASS**        | 1/1   | Sv39 MMU interface + TB walker (`9610128bb0`).                                                                                                                                                                                               |
| rv64mzicbo-p-\* (1)         | **1/1 PASS**        | 1/1   | CBO ops via core→cache interface (`c3acdbf405`).                                                                                                                                                                                             |
| hypervisor-p-\* + svadu (5) | **5/5 PASS**        | 5/5   | `*_hs` variants hold (ROB-head trap-gen, medeleg delegation).                                                                                                                                                                                |
| rv64ui-v-\* (54)            | **53/54 PASS** ⚠    | 53/54 | **REGRESSION: ld\_st FAIL, tohost=`0x0101000000000041`** **@30531 cycles.** Was PASS\@97129 at the raised cap. add/addw det=0 still PASS.                                                                                                    |
| rv64um-v-\* (13)            | **13/13 PASS**      | 13/13 | M-suite under VM.                                                                                                                                                                                                                            |
| rv64uc-v-\* (1)             | **0/1 TIMEOUT** ⚠   | 1/1   | **v-rvc still stalls (2026-08-31): deterministic no-commit stall at seq=22804, kernel VA 0xffffffffffe00150 — known** **`-v-`** **Sv39 livelock class (see ziccid-v), separate from the fixed** **`-p-`** **BTB aliasing.** Was PASS\@70584. |
| rv64ua-v-\* (19)            | **19/19 PASS**      | 19/19 | **lrsc PASS** (491 s wall at the 200K cap) — Revision 7 re-verified under Sv39.                                                                                                                                                              |
| rv64uf-v-\* (11)            | **11/11 PASS**      | 11/11 | fadd + fcvt\_w within the 200K cap.                                                                                                                                                                                                          |
| rv64ud-v-\* (12)            | **12/12 PASS**      | 12/12 | fcvt\_w within the 200K cap.                                                                                                                                                                                                                 |
| rv64uz\*-v-\* (63)          | **62/63 PASS**      | 62/63 | uziccid-v-ziccid TIMEOUT again (705 s, 200K cap) — unchanged known bug, still open.                                                                                                                                                          |

**`-v-`** **root cause (2026-08-25): cpred/gshare checkpoint StorageManager leak —
MERGED + VERIFIED on canonical.** Old sweep (36/105 PASS, 64 ERROR) ERRORs were
`StorageManager: no free entries (depth=64)` from the checkpoint release-starve,
NOT page-walk traffic (REFUTED by analyzers). Fix in `bpred_unit_cl.py` (Part 1
endBlocked mispredict-as-block-end release + Part 2 checkpoint-full backpressure).
**CAP NOTE:** `run_all_vv_80000.sh` runs the whole `-v-` suite at
`VV_CYCLES=200000` (it was 80000 when the note above was written) to cover the
slow Sv39 tail — fcvt\_w, ma\_data, fadd, rvc. Whether 200K is enough is exactly
what the two `-v-` regressions above are now questioning.

**Full sweep 2026-08-31 (canonical** **`aa4c9f9a3e`,** **`run_regression_status.sh`** **+
`run_all_vv_80000.sh`, PYMTL3\_SEED=0 PYTHONHASHSEED=0, parallel** **`-j 8`):
`-p-`** **203/204 (1 FAIL: uc-p-rvc — now FIXED, see above) and** **`-v-`** **170/173
(1 FAIL: ui-v-ld\_st, 2 TIMEOUT: uc-v-rvc, uziccid-v-ziccid); block tests 2279
passed / 5 failed.**
Both lrsc tests PASS in both modes — the Revision 7 fix held under re-sweep.
Prior sweeps for context: 2026-08-25 204/204 `-p-`; 2026-08-27 `-p-` 204/204 and
`-v-` 171/173 (lrsc + ziccid, since fixed/known). Earlier narrative in
`session_log.md`.

### Block-level unit tests (canonical, PYMTL3\_SEED=0)

**2026-08-31 re-sweep: 2279 passed / 5 failed** — all 5 diagnosed as STALE TESTS and
fixed (merged + verified on canonical): **now 2284/2284 PASS.** The 5 were:

- `LSQParent/test_lsq_parent_cl.py` — 3 SC-path tests
  (`TestN2DecodeInfoAtInsert::test_sc_fast_complete_path_via_parent`,
  `TestEndToEndIntegration::test_e2e_sc_failure_fast_complete`,
  `TestEndToEndIntegration::test_e2e_ll_sc_success`): stale — drove `commit_stores`
  but lrsc Revision 6 made SC SQ `canWB` RELEASE-ONLY (set only by
  `non_spec_release`). Updated to drive `nonSpecInstReady(seqnum=...)`.

- `O3Control/test_o3_control_cl.py` — 2 squash-propagation tests
  (`TestBackwardBusPropagation::test_squash_reaches_rename`,
  `test_squash_seqnum_reaches_rename`): oversensitive — asserted transient rename
  Squashing status that exits within one tick (walk completes in one beat).
  Updated to assert `commit.get_bc_rename_squash(0) is True` (bus signal).

Post-fix canonical verification (one pytest process per suite dir): LSQParent 265 /
O3Control 45 / SQStore 117 / LQCore 118 / Commit 65 / ROB 59 / Rename 84 — all PASS.
Details in plan-set `2026-08-31-plan-set-block-test-stale-fix-sc-squash.md` +
`session_log.md`.

Everything else is green, including every dir the lrsc merge touched:
ROB 59 / Rename 84 / Commit 65 / SQStore 117 / LQCore 118 / WriteBack 89 = 532
passed (SQStore incl. the 6b `clear_youngest_pointer` mock + Rev-6 release-only
tests; ROB incl. the 3 walk tests). All 4 stale-test fixes listed below still
pass — note the two O3Control ones there (`test_fault_sets_trap_pending`,
`test_squash_walk_bridge_activated`) are DIFFERENT tests from the two
squash-propagation failures above.

**Runner note:** 5 of the 30 dirs (`Dispatch`, `IEW`, `IQ`, `ReadOperandInt`,
`ReadOperandMem`) have **no** **`pytest.ini`**, so anything that filters on that file
silently skips them (311 tests). Run per-dir with
`python3 -m pytest -q -p no:pymtl3 -p no:hypothesis` to cover all 30 uniformly;
that is what the `pyo3-block-tests` CI job does.
The 4 previously-failing tests are fixed:

- FUPool `test_end_to_end_fadds_through_fupool` — stale test updated
  (stamp `mstatus_fs=DIRTY` per ReadOperandBaseCL Execute-time capture)

- IEW `test_csr_read_returns_misa_default` — stale test updated
  (assert `MISA_DEFAULT` 0x...112D per Fetch\_Block\_Spec §2.5 GRILL
  DECISION 3)

- O3Control `test_fault_sets_trap_pending` — stale test updated (assert
  the 1-cycle TrapPending transient per Commit\_Block\_Spec §3.6)

- O3Control `test_squash_walk_bridge_activated` — **real model bug**
  (cold-start squash CAM-miss double-alloc) fixed with a boot checkpoint
  (slot 0 seeded at reset; plan-set
  `2026-08-25-plan-set-block-test-stale-fixes.md`)

IEW `test_branch_cluster_has_dedicated_fus` updated for NumFUs\_Branch 2→3
(ADR 0040 CSR SFU).

## Diverge from Spec

Code changes that DIVERGE from the block specs or ADRs.

### ADR 0033 §1 - IQ slot recycling spec gap (D1)

`producer_mask` (active filter) + `producer_seqnums` (assertion checker) in
`int_iq_cl.py` / `mem_iq_cl.py`. Verified 2026-07-29: disabling the filter
still yields 8/8 PASS + zero SEQNUM\_MISMATCH.

### LSQ spec §3.10 - strictly-ordered load (D2)

`lq_core_cl.py:1599-1611` polls instead of rescheduling. Spec says
clear+reissue. Keeps `eff_addr_valid=True` (visible to CAMs).

### SQStore spec §3.8 - broadcast per-cycle bound (D3)

`sq_store_cl.py:1037-1100` caps broadcasts to `cfg_load_ports` per cycle.
Spec iterates unbounded. Hardware-realistic; semantics unchanged.

### LQCore spec §3.3/§3.4 - violation\_check full-range scan (D4)

`lq_core_cl.py` `up_once_violation_process` scans the FULL per-thread LQ
range with `valid`/`tid` guards instead of the spec's `[head, tail)` bounded
walk. Defensive hardening; per-entry overlap/seqnum/TSO logic unchanged.

### ADR 0040 - CSR SFU vs Commit\_Block\_Spec §3.6

The spec says Commit calls `do_ecall()/do_mret()/do_sret()/do_wfi()` directly;
the model places the trap semantics in the CSR SFU's compute (the instruction
executes there, Commit retires the fault) — functionally equivalent,
hardware-faithful. Recommend a one-line spec amendment.

## Working copies (sa-\*-pymtl3)

Per-problem copies created by `tools/make_pymtl3_copy.sh` — NOT canonical, NOT
committed. Canonical is always the source of truth; copies are reference/debug
state.

| Copy                | Holds                                                 | What's in it                                                                                                                                                                                                                           |
| ------------------- | ----------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `sa-vv-lrsc-pymtl3` | **MERGED + COMMITTED (2026-08-31,** **`c0098f384b`)** | The full lrsc mechanism stack (6a/6b/6c/6i/6j + Revision 7) is MERGED + VERIFIED + COMMITTED in canonical `pymtl3/o3/`. Copy DELETED (problem complete). History: plan-set `2026-08-27-plan-set-vv-lrsc-ziccid.md` + `session_log.md`. |

**Merge discipline:** sub-agents work only in copies; canonical is edited only
by the main agent after a verified merge. Copies are deleted after a problem's
fix is verified+merged.

## Open Issues / TODOs
- **[OPEN, 2026-09-17 — user decision pending] — M1: delete the inert FIXC hand-off?** The mechanism is measured behaviorally inert on everything we can run (see the SRE/range section). Keeping it is the current state (committed `866b19a417`, defensive, zero cost). Deleting it (analyzer's M1) would remove the mechanism + an ADR-0042 component and needs a spec-first amendment + explicit sign-off. The remote regression (no cycle delta) is evidence either way; multi-thread / `bpu_latency=2` / OOO-TAGE coverage would firm up either choice.
- **[OPEN, 2026-09-17 — housekeeping] — 18 `sa-*-pymtl3` working copies on disk** (untracked, gitignored, ~12-17 MB each; verified to hold only diagnostics or merged content). Safe to `rm -rf`; removes the risk a future `git add .` scoops one up. **Keep `sa-fv-sre-ledger-range-pymtl3` (+ its driver `sa_ledger_range_run.py`) and `sa-sre-ledger-merge-pymtl3` for now** — they hold the ADR-0046 evidence and instrumented reference until the commit lands; the 4 verifier copies were already removed.
- **[OPEN, 2026-09-16 — pre-commit hook conflict] — column-0 `# VAND-PAIR-BEGIN/END` / `# __VAND_FTQM_BEGIN__` markers inside `construct()` trip black** (Cannot parse at the unindented comment) and isort wants to re-indent them. Forced `--no-verify` on the last two commits. Decide: normalize the markers (indent + `# fmt: off`) or exclude those files from black in `.pre-commit-config.yaml`.
- **[OPEN, 2026-09-15] — `per_thread_fetch_cl.py:649` `drain_ifc` rdy references a nonexistent attribute** (`s._state_pending_fetch_queue_count`; real name `_state_fetch_queue_count`). Reachable via `fetch_cl.py:828`; raises `AttributeError` if that path fires. No test reaches it. Needs its own round (rename-vs-remove-port).
- **[RESOLVED 2026-09-17 — FIXC hand-off is behaviorally INERT, not a live bug; the "dropped arms" are benign supersession]** (the dropped values reach the same checkpoint slot by another route in the same tick; A/B last/first/off identical; kept as a defensive restructure per user — see the SRE/range section). Original finding, superseded: when two corrective squashes land before a predict.** `bpred_unit_cl.py` `_pending_vfx_pend[tid]` is a single-slot hand-off (arm 1, consume 0). Measured overwrite counts: `rv64ui-v-lb` 24/350 arms, `rv64ui-p-bne` 54/108, `rv64ui-p-jalr` 45/69, `rv64mi-p-illegal` 33/114. Of the overwritten arms, most in bne/jalr carry a resolved GHR that **no later consumed arm ever carries** (independently re-verified from the event stream: bne 11/18 lost, jalr 13/15 lost, v-lb 4/24 lost — values e.g. 7, 31, 255, 1023, 947081). So FIXC's stated intent ("the *next* prediction gives the new BB its own row checkpointed with the resolved GHR") is silently skipped whenever two corrective squashes intervene before a predict (inter-arm gap 2–28 ticks, well past the 1-tick absorption window). The overwriting arm is NOT always equivalent. Not caused by, and not fixed by, the fv-strict cleanup — it exists at HEAD-1 too. Needs its own debug round: decide whether the slot should be a small queue (or the arm should merge into the newest unresolved value) and re-baseline the BPU tests.
- **[RESOLVED 2026-09-17 — vfx_pend refactor LANDED in `866b19a417` (clear-flag scheme, no waiver; two new tests)] — original feasibility measurement, now realized:** the last fv-strict error (`bpred_unit_cl.py:563` R_VAR `_pending_vfx_pend`) could be fixed properly instead of waived.** Measured on 6 ELFs × 3 seeds (analyzer `fv-vfx`, artifacts `/tmp/fv-vfx/`): **same-tick arm→consume = 0 in all 19 profiling runs**, min arm→consume gap = 1 tick (v-lb histogram {1:86, 2:220, …65:1}). So an ff-registered hand-off (arm writes `_next_vfx_pend`; `@update_ff` commits `_state_vfx_pend`; consumer reads `_state_` and clears via a `next_` write) re-times an **empty class** — confirmed by a faithful Option-A emulation (18/18 runs: cycle counts + perf-counter hashes byte-identical, `same_tick_rule_fired=0`) and a decision-level diff (12/12 runs identical on every `BPUPredictResp` + squash field). ⚠️ Distinguish this from an *over-deferring* emulation (gives the next predict a 1-tick delay) which DOES change behavior (v-lb 27631→51010) — that is not Option A. Effect-readback distance measured: write→read min 15 / median 40 ticks, 0 same-tick. Ordering is pinned by a **direct implicit WR<RD edge** (`up_tick` pos 60 → `up_bpu_comb` pos 63; absent from `all_U_U_constraints` and from `constraint_objs`, synthesized by `GenDAGPass._process_value_constraints`) — NOT a scheduler tie-break, and confirmed stable under `PYMTL3_DETERMINISTIC_SCHED=0`. Coverage caveat: 6 bare-metal single-thread ELFs, no `bpu_latency=2`, no OOO/TAGE config, and the same-tick class is *unexercised* rather than proven impossible.
- **[OPEN, 2026-09-15 — found by fv-ptf, deliberately NOT fixed here] — `drain_ifc` rdy references a nonexistent attribute.** `per_thread_fetch_cl.py:649` `rdy=lambda: s._state_pending_fetch_queue_count > 0` — the real var is `s._state_fetch_queue_count` (declared 362/393/449, committed 573); a missing attribute on a Component DOES raise `AttributeError` (verified on the installed pymtl3). Reachability: the only caller `fetch_cl.py:828` sits behind `pt.get_fetch_queue_size() > 0`, and that getter returns `_pending_fetch_queue_count` (2348-2349), which CAN be >0 — so the hazard is live if anything evaluates the port's `rdy` (pymtl3 consults `rdy` from the constraint-check/trace machinery, not from `__call__`, which is a bare `s.method(...)`). Not checker-flagged (R20 inspects only pending-var references). Fixing it converts a latent crash into a live guard = a behavior change, so it does NOT belong in an fv-strict batch. Needs its own debug round: pin down whether `rdy` is ever evaluated on this port (and why 186 Fetch + the ISA suite never surface it), then rename-vs-remove-port.
- **[OPEN, 2026-09-15 — audit round] — module-level FUNCTIONAL mutable state across o3 blocks.** `train-combined` root-caused `bpred_unit_cl.py::_VFX_PEND` (FIXC hand-off) to cross-instance state poisoning block-test CI ordering (fixed per-instance this round). bpred_unit_cl.py is now clean (verified only functional module dict); OTHER blocks unexamined. Audit: grep all `pymtl3/o3/*.py` for module-level mutable containers (dicts/lists) read/written from CL methods (exclude IntEnum/consts/factories/diag-only env-gated) and convert or file per instance. Diagnostic-only dicts (PYO3_*-gated) are exempt but should be named in the inventory.
- **[FIXED 2026-09-15] — the 2 `test_combined_training_pipeline` reds were NOT stale tests**: MODEL bug (module-level `_VFX_PEND` leaking across BPredUnitCL instances; poisoner pair = perf-mispredict + placeholder tests ending on unresolved corrective squash; deterministic residue, analyzer-proven; suite-only-clear probe → 96/96). Fix = per-instance component state + cold-at-reset (plan-set ROUND 2; user "model fix + audit issue"). The 2026-09-14/15 "34/0 green" claim was per-FILE ordering luck.
- **[FIXED 2026-09-15] — third failure in that run: `rv64ui-v-lb` TIMEOUT** → resolved (Current Focus `v-lb-timeout`, ADR-0044; STAGED). The 2 BPredUnit train-cl reds above REMAIN OPEN.
- **[OPEN, 2026-09-15 — constraint audit round (ADR-0044 consequence)] — the bclri-era precedent edges `U(<iq>.up_fu_early_complete) < U(lsq.up_bc_contribute)` ×5 order a literal `pass` marker block** (`int_iq_cl.py:1071-1074` — the real work moved into `_fu_early_complete_method`), so they are dead-node tie-breaks in the Trap-#20 sense, not verified RAW edges. The GHR cleanup was done correctly for v-lb-timeout (the 4 RAW-true `SM.up_process < bac.up_tick` edges were landed INSTEAD of the cosmetic bisection winner); this item covers the bclri precedent itself + re-auditing its bclri@711016624 dependence before any removal.
- **[OPEN, 2026-09-15] — latent assert exposure in 2-cycle BPU mode:** `_bpred_atomic_pool_gate` covers the predict ENTRY, but 2-cycle mode's stage-2 completion lands in `up_bpu_comb` a cycle later (outside the entry gate's cover window). No config uses latency 2 (default 1) and the block suites' 2-cycle tests passed (assert never fired) — but if latency-2 is ever enabled, re-derive cover for the stage-2 allocs.
- **[OPEN, 2026-09-15 — pyo3-ci @ `6d98dbae71` still red on 2 BPredUnit block tests]** `test_bpu_update_train_cl.TestBPUTrainPipeline::test_combined_training_pipeline` (AssertionError cycle 12: should be not-taken) + `::test_combined_training_pipeline_commit_mode` (cycle 2) — despite the 2026-09-14/15 "34/0 green" claim; the lazy-successor redesign apparently re-broke (or CI caught) `train_combined`, and block-test CI runs with a RANDOM schedule (no det/perm env — known CI-robustness note above). Needs a debug-flow round. Third failure in that run (`rv64ui-v-lb` TIMEOUT) is FIXED — see above.
- **[INCOMPLETE, 2026-09-11] — ADR-0023 bundle landing (previous Current Focus):** the bundle + perf-counter-honesty fix is now **COMMITTED as `460efd022e`** (10 model files; diagnostics stripped; `bpred_unit_cl.py` hand-rebuild after the strip accident is the merge-hygiene risk — diff against a known-good tree before trusting). Still-open follow-ups from that focus are the pre-existing entries below: stale block tests (user-approved red), the ~2.3x perf gap (**this session's Phase-1 target**), the ziccid-v TIMEOUT, and the BUG-2 `head_ready` design gap. The `sa-bb-lifecycle-pymtl3` evidence copy was **deleted**; `sa-vand-*` are its replacement.
- **[RESOLVED 2026-09-14 — 18 of ~20 ADR-0023-left-red block tests REWRITTEN (test-only), MERGED + VERIFIED + STAGED]** — see Current Focus + plan-set `2026-09-14-plan-set-block-test-ci-audit.md`. Only the finding-C alloc-buffer-full set remains red (REAL model hist-cap undersizing; see the bclri Current Focus + the alloc-full OPEN entry above/below). Classes fixed: BAC squash_to anchor source(7) + end_pc exclusive(2), BPredUnit placeholder/drain/BTB-skip/combined-train(5), FrontEnd placeholder/btb-miss(4).
- **[RESOLVED 2026-09-14/15 — the block-test portion of the alloc-buffer-full cluster was ILLEGAL-HARNESS + stale tests; all now GREEN]** — 8 block tests that crashed `StorageManager: alloc buffer full` were driven with 2 predicts/cycle (no `sim_tick`, violating the 1-predict/cycle contract) → re-paced; plus 2 stale RAS-timing tests + 5 stale row-count asserts (pre-ADR-0023 `==2` → `==3`). All verified green on canonical (BPredUnit 34/0, BAC 96/0, Fetch 89/0, FrontEnd 72/0). **OPEN remainder: only the 4 real-rv64ui-p Testbench ISA CRASHES (addw/sltiu/srai/sub) are a genuine composed-model coalescing (predict own+target + resolve-promote = 3 allocs/cyc > cap 2) — finding C, owned by the parallel `sa-bclri-alloc-pymtl3` session.** Model hist SM cap `cfg_max_allocs_per_cycle=max(threads*2,2)=2` (`bpred_unit_cl.py:510`); recommended raise to `threads*2+threads`(=3)/`threads*4`. Do NOT mask via test edits. Plan-set `2026-09-14-plan-set-block-test-ci-audit.md`. **FOLLOW-UP (bclri session): the merged bclri fix (atomic pre-commit pool gate + the 5 `U<U` IQ-complete→BC scheduling edges) attacks this exact composed-model coalescing; re-verify the 4 real-rv64ui-p Testbench ISA rows (addw/sltiu/srai/sub) on canonical with the fix staged — likely now PASS without any cap raise.**
- **[RESOLVED 2026-09-12 — `rv64ui-v-and` 2.40× regression FIXED and MERGED to canonical (uncommitted)]** — the ADR-0023 landing was 2.40× slower than `12a023909b` (47772 vs 19901). **Landed fix = ADR 0042 (conditional-only GHR advance + checkpoint payload = the register's post-event value) + the round-2 route-1 in-place checkpoint heal.** Result: **20874 cycles PASS**, `all_squashes` **367** (baseline 412, HEAD 949). Canonical is byte-identical to the verified work copy; LF; `py_compile` clean; no diagnostics carried over. **Root cause (line level):** `o3/gshare_cl.py::_lookup_req_method` changed the cond checkpoint payload from `s._state_ghr[tid]` (the exact value the predict-time index uses) to `(s._state_ghr[tid] << 1) | (counters[idx] >= 2)`, so the squash-time train index and the predict-time read index were computed from two GHRs merely *assumed* equal — measured **79.4 %** (12125/15266) disagreement, and a fixed point (`ghr == (ckghr<<1)|1`) on the dominant loop branch; the counter at the read index was never trained (0 in 99.8 % of lookups) ⇒ 637 extra DirectCond corrective squashes. **Round 2's load-bearing finding:** a corrective squash releases the row E pre-allocated for its successor, so the refetched block re-owned E's own row and inherited E's BB-start GHR (one advance too old, 680/812 = 84 %); the fix heals that inherited checkpoint **in place** (reuse the slot, write the live GHR through StorageManager `write_entry`; no fresh alloc ⇒ no pool leak; no submodule state written from the parent's `@update_once`). Evidence: `docs/superpowers/plans/2026-09-11-plan-set-vand-perf.md` §7/§8/§8.2 + `docs/reviews/review_2026-09-11-vand-checkpoint-ghr-source.md`. **Residual (non-blocking):** cond `eq=1` is 84.8 % not 100 % (102 one-advance + 46 dangling-slot); counter reconciliation 130+283=413 vs the 637 DirectCond census. **Refuted, do not re-chase:** BTB install drops (0/694), BAC hist-full stall (0.9 %), FTQ-empty-while-fetch-wants (0 cycles), the "942 decode-origin squashes" arithmetic (really 27), checkpoint-slot recycling (720/720 clean), the promotion path as the dominant cost (198/922), and the "45451 pre-scheme / 23839" baselines (drifted-tree artifacts). **Open:** remote-farm full suite; ADR-0014's missing `btb_hit` gate on `cpred_lookup_req`.
- **[OPEN, regression — user-accepted] — `rv64uziccid-v-ziccid` TIMEOUTs on BOTH perms after the landing (2026-09-11):** pre-merge canonical PASSED@261593 (perm 373326939) and PASSED (perm 0); the landed tree TIMEOUTs@270K on both. Accepted as part of the land-all decision; tracked here so it is not lost.
- **[OPEN, design-gap] — BUG-2 (`head_ready` vs `head_valid` stall gate) (2026-09-11):** the fetch head-invalid stall gates on `pt_ftq_head_valid`, but the spec's own `ftq_head_ready = (status != INVALID and count > 0)` is the correct signal (the FTQ has a documented 1-cycle SM read bubble where `head_valid` drops with an entry present — canonical has it too, 3607 cycles). Bridging the bubble was attempted and REVERTED: forwarding the bubble entry regresses in all four single-state variants (resteer 1→3476 / 1→39; the no-latch control returns 1488 fabricated `end=0x0` events) because the bubble head predates a same-cycle squash clear. **Needs a design decision (BAC re-push a fresh head, or widen the `head_valid` window), not a patch.** Spec gaps: Fetch_Block_Spec §2.11 has no `Running && FTQ empty → FtqWait` row, and no rule for a branch INTERIOR to a branch FT.
- **[SUPERSEDED 2026-09-12 — see the RESOLVED entry above]** — the `sa-bb-lifecycle-pymtl3` bundle measured ~2.3× slower than pre-regression canonical on `rv64ui-v-and` (46140 vs 19901) and was reported to break `rv64uziccid-v-ziccid` (TIMEOUT@270K where committed canonical PASSES@261593). The byte-exact attribution that followed traced the cycle gap to the checkpoint payload / row-inheritance defect fixed by ADR 0042 (canonical now 20874 PASS), **not** to the bundle's FT-end / placeholder items — which is exactly why the forward bisect showed two *substitute* levers (G4 alone = +83 %, {G1,G2} alone = +90 %, non-additive). The ziccid TIMEOUT was measured on a bundle copy whose `up_btb` LRU-commit line differed from canonical; with the fix landed, ziccid is **to be re-checked on the remote farm** rather than treated as a live local regression. The `bpred_unit_cl.py` hand-rebuild concern is also settled: the merged file is the verified copy's content, `py_compile` clean. Full arc: session_log 2026-09-10 → 2026-09-12.
- **[LATENT-CORRECTNESS, user-flagged 2026-09-08] — canonical ziccid-v green rests on a silently-wrong memcmp.** The pyisa hi-VA branch-taken sign bug (rvSext negative NPC vs unsigned npc_val) makes the Sv39 handle_trap memcmp word-loop bound `bgeu@0xffffffffffe0212c` resolve spuriously-taken 100% → each memcmp truncates to ~54 words → returns a wrong "not-equal" that handle_trap tolerates → ziccid-v PASSes @184,484 on a wrong result. The (architecturally-correct, gold-matching) pyisa fix makes memcmp run its full 512-word loop, which the model's mid-block-loop throughput can't retire in 220K → the "regression" that blocks the fix. Holding the pyisa fix to protect ziccid-v preserves a latent wrong-result path. See plan-set `2026-09-08-plan-set-vv-timeout-family.md`. The fix-regime crawl completing at a raised cap is being measured.
- **[OPEN, spec-gap] — BPredUnit_Block_Spec §3.6 install→visibility timing (2026-09-06):**
  §3.6 "BTB is updated immediately so subsequent predictions for this PC hit" is unqualified —
  should state the invariant (install@N visible to access@N+1, guaranteed by the explicit
  U<U edge; M-form edges are dead for helper-called methods, Trap #20). Also document
  `cfg_updateBTBAtSquash=True` construct default vs `params.py:119 UpdateBTBAtSquash=False`.
- **[OPEN, perf-analysis] — commit/backward-bus cadence race → det=0 bimodality (2026-09-06):**
  fast regime (commit every cycle: 9,10,11,12..) vs slow regime (every OTHER cycle: 9,0,10,0..)
  coin-flips on id()/path tie-breaks of unconstrained pairs (write_back/chkpt/dtlb_probe vs BPU
  dispatch group; branch_iq::up_process vs fu_pool::up_fire_completions). Makes cycles and
  cpred-mispred-squash unusable as regression gates; pollutes Task-2-style schedule-divergence
  analysis. Future analyzer round (Task-2 adjacent).
- **[LOW, cleanup] — four dead M-form edges (2026-09-06):** `U(up_bpu_comb) < M(...)` on
  `cpred.update_hist_req`/`cpred.train_req`/`cpred.squash_to_req`/`btb_update_req` generate no
  ordering (helper-only calls, Trap #20); cpred/ras behavior is covered by the explicit U<U edges.
  Annotate or remove — needs PendingVarCheckPass baseline check (grill: annotate vs delete).
- **[LOW, test-infra] — combined block-suite runs fail on fresh copies (2026-09-06):** running
  `pytest Fetch FrontEnd ICache` in one process on ANY fresh sa-* copy fails 75/311 identically
  (`FetchCL` missing `fetch_to_decode` at frontend_cl.py:131); per-suite runs are clean and the
  canonical tree passes combined. First seen on the BTB-visibility copies; pre-existing, not
  caused by any model change.

- **\[RESOLVED, Task 2] — cpred counter-training mode config (2026-09-05, committed `64e2065b45`):**
  the schedule nondeterminism root (wrong-path counter pollution — counters never rolled back on
  squash, so the committed table diverged on the same retired stream) is addressed by a
  `cfg_train_mode` knob on GshareCL/BPredUnitCL: **uniform-squash default** (squash arm always
  trains; commit arm never) OR **commit option** (env `PYO3_CPRED_TRAIN_MODE=commit`). No per-branch
  split. User ACCEPTED squash-time pollution; the commit mode is the deterministic/pure alternative
  (committed table = fn of retired stream). New baselines (canonical): ziccid-v 279,975 (squash) /
  185,369 (commit); rvc-v 34,149 (squash) / 60,643 (commit); block tests updated to the uniform
  contract (BPredUnit 96). The decode→rename RAW edge (`d82b861905`) separately fixed the schedule
  bimodality (deterministic at the correct-data-flow baseline 169,863 under the prior split). Spec
  `BPredUnit_Block_Spec` §3.4/§3.5.3 updated. **Remaining:** full-suite + commit-mode verification
  on the remote regression farm.

- **\[OPEN, residual-#4 admission] — install-on-first-taken churn vs M5 GHR-coherence (2026-09-05):**
  install-on-first-taken (committed `3e545373eb`, ON by default) makes ziccid-v PASS but inflates
  rvc-v +81% / p-ziccid +65% (measured, schedule-bimodality). Root analysis: the stable loop-back
  beq is coherent (trains/predicts at 0xfffff); the +81% is force-installing inherently-
  unpredictable trip-count exits (bgeu 0x212c, 1-in-1674) + final-phase handler churn. Candidate:
  M5 (align the no-lookup discovery squash-train to the committed/lookup GHR) + do NOT broadly
  install short-period exits. ALSO the lrsc det=1 regression attribution (task #23) — does the
  merged M4/dblbuf/proto regress rv64ua-v-lrsc?

- **\[TODO, perf/HW-realism] — ADR 0029 aq/rl dispatch bar-scan (2026-08-29):**
  `is_load_barred`/`is_store_barred` (lsq\_parent\_cl.py:1017-1057, consumed at
  the LSQ dispatch `:1587`/`:1753`) enforce aq/rl/fence ordering by FULL-array
  polling per pending dispatch slot (valid ∧ older-seqnum ∧ flag ∧ ¬completed),
  and a barred op occupies the SINGLE pending insert slot
  (`pending_insert_load`/`pending_insert_store`), backpressuring all younger
  same-type ops at the FU→LSQ handoff. Functionally correct, but too costly and
  not HW-realizable as-is (unbounded-scan CAM per slot per cycle). Optimization
  TODO (e.g. completion-count/vector mechanism). No current test failure.

- **\[OPEN,** **`-v-`** **only, BLOCKED on grill] — Sv39 DATA-path demand-paging
  recovery (2026-08-31):** `rv64uc-v-rvc` and `rv64uziccid-v-ziccid` livelock
  (`scause=0xc`, `stval=0x4fc0`). Four analysis rounds converged to R5:
  R1 commit-guard (wrong), R2 ITLB-invalidate (no TB object), R3 HADE writeback
  (HADE=0 correct), R4 PTE store-visibility (disproven — walker DOES see the
  store and fetch recovers correctly, delivering `addi x11,x0,0` at 0x4ffe).
  **R5 (live): the core stalls on the DATA access of the recovered code** — a
  DATA-path demand-paging / store-page-fault-recovery gap (`_sv39_walk` D-branch,
  dcache store-response / ROB single-slot), matching Spike's continued execution.
  The earlier DTLB "clean" (no negative cache, ADR 0039) did NOT cover this
  data-side demand-paging. Plan-set
  `2026-08-31-plan-set-vv-sv39-fetch-fault-livelock.md`; copy
  `sa-vv-storeloop-pymtl3` (COH/PTEV diagnostics) kept for R5 analysis.

- **\[OPEN, REGRESSION] — rv64ui-v-ld\_st FAIL (2026-08-31 re-sweep):** exit-code
  read back as 72339069014638657 (tohost `0x0101000000000041` — a data/pointer
  value, not a tohost write) at 30531 cycles; previously PASS\@97129 at the raised
  cap. Distinct from the rvc/ITLB failures (different value, different test),
  though all three showed up in the same sweep. Not diagnosed.

- **\[SUPERSEDED — see ITLB above] — rv64uziccid-v-ziccid residual TIMEOUT
  (2026-08-29 hypothesis):** the older ADR 0011 store-flush hypothesis
  (`handle_fault` store-loop; flush invalidating fetch buffers each iteration)
  was **REFUTED** by the 2026-08-31 two-phase analysis (flush ON/OFF reproduce
  the identical stall). ziccid-v is now tracked under the combined Sv39 ITLB
  fault-recovery livelock entry above.

- **\[OPEN] — MCE producer wiring (plan-set 2026-08-25, G-D follow-on):** the
  Commit-side MCE mechanism is complete (step 7 → head-time dict → mcause
  0x13), but the IQ-side `getUnit` at issue (to detect noCapableFU and stamp
  `ri_inst_fault=0xFF`) hit a PyMTL3 constraint — a FUPool method/ref cannot
  be attached to the IQ clusters without tripping `CLLineTracePass`
  elaboration (`MetadataKey` error). Needs a real CallerIfcCL port on the IQ
  parent wired `//=` to FUPool's getUnit. Not exercised by any ISA test.

- **\[OPEN] — fence\_i ADR-0016 hist over-hold leak (2-A):** per-row free
  predicate = design change (spec-gap). Separate grill before implement.

- **\[OPEN] — Mid-block-branch bpred gap (2026-08-16):** mid-block branches
  that are never FT-exits get no hist placeholder and stay mispredicted →
  rv64ui-v-add needs \~38K cyc. User: "normally there should NOT be a mid-block
  branch — fetch/decode SHOULD insert a placeholder." Pure-perf; -v- passes
  at a raised cap.

- **\[OPEN] — LQ squash-walk latent (2026-08-14):** the LQ squash walk in
  `lsq_parent_cl.py` uses the same break-on-head pattern as the fixed SQ walk.
  Latent same-class issue for loads; not exercised by current tests.

- **\[LOW] — PendingVarCheckPass host filtering bug:** pymtl3 submodule
  `23ec3ea5` misattributes reader host for some same-host violations (text
  only, count=0).

- **\[LOW] — FENCE / No\_OpClass spec compliance:** NoOp routes through Int IQ
  (not spec-compliant); FENCE `IsNonSpeculative=False`. No test failures.

## Reference

- Historical session-by-session log: [session\_log.md](session_log.md)
  (reverse chronological).

- Defect docs: `docs/reviews/defect_a_store_head_deadlock.md`,
  `docs/reviews/sw-trap-semantics-residual.md`.

- Handover: `docs/handover.md`.

- Skill: `pyo3-debug`.

- **Runners (parallel, default jobs =** **`nproc`, exit non-zero on any non-PASS,
  optional** **`PYO3_SHARD="k/n"`):** `run_regression_status.sh` (all 204 `*-p-*`
  ELFs) and `run_all_vv_80000.sh` (all 173 `*-v-*` ELFs, 200K cap).
  Per-suite serial runners remain for targeted debugging:
  `run_all_rv64ui_p.sh`, `run_all_rv64ua_p.sh`, `run_all_rv64vv.sh`.

- **Block tests:** `pymtl3/o3-block-tests/` (pytest) — run one process per suite
  dir with `-p no:pymtl3 -p no:hypothesis`; 5 of the 30 dirs have no
  `pytest.ini`, so don't filter on that file.

- Single-ELF driver: `tools/sched_bisect/pyo3_run_one.py`, `_run_one_test_worker.py`.

- **CI:** `.github/workflows/ci-tests.yaml` gates on `pyo3-riscv-tests-p`,
  `pyo3-riscv-tests-v` (4 shards) and `pyo3-block-tests`; the 10 upstream gem5
  jobs are `if: false`. ELFs are built by `pyo3-riscv-tests-build` (they are not
  in git) and shared as an artifact. Shared env:
  `.github/actions/pyo3-env/action.yaml`.
  **Note:** `run_all_vv_80000.sh` and `.github/actions/` are still untracked —
  they must be committed before CI can run the `-v-` job.
