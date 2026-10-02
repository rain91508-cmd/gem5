# Plan-Set 2026-09-26: Multi-Normal-Commit Impact Investigation

**Problem**: normal commit path is hardcoded to 1 retire/cycle (`commit_cl.py:1577/1691/1972/2132`,
comment "commitWidth=1 in the CL model") while `commitWidth = 8` (`params.py:167`) and the ROB
retire loop is already width-ready (`rob_cl.py:839-889`). What is the impact of widening the
NORMAL path to N instructions/cycle?

**Status**: investigation only. Two analyzers ran (A: static impact surface, read-only;
B: dynamic quantification, copy `sa-cmtwidth-quant-pymtl3`, env-gated counters `PYO3_CMTW_QUANT=1`).
No implementation authorized. Canonical untouched. RE-VALIDATED 2026-09-28 against canonical 1504d6ebbd (P7 + seqnum re-key + ADR-0048 landed): see Revision 2 at end - verdict/bottlenecks hold, numbers refreshed (v-and cap 1.61x), HD-4 expanded, new HD-8. GRILL RESOLVED 2026-09-28: all HD-1..8 decided by user (Revision 3) - full width 8, stop-before-fault, stop-at-first-squash, no-BB-span, Rmap widened to 16, D9 arch-copy eliminated (all fflags access mapped), post-P7 baselines, LSQ single batched call.

---

## 1. Verdict

**Cross-block change with one quasi-structural sub-item.**

- ROB retire mechanics: already width-ready (`limit = min(count, commitWidth)` loop, per-entry
  fault-slot release, `committed_seqnum` = batch tail). Localized.
- **Structural gap**: ROB→Commit head export (`_rob_read_head_method`, `rob_cl.py:765-795`) exports
  ONE `rob_head_inst` per cycle; all of Commit's per-head accounting hangs off that single `head`.
  N-wide commit needs per-thread N-entry head export (ADR 0008 already lists this as the work item).
- **Hard bottleneck**: RenameMap `commit_set_req` pending buffer capacity is `MaxDestRegs` (=2),
  not `N_commit` (=16); Commit currently **silently skips** set_req when `rdy()==False` — under
  multi-commit that means lost arch-map updates + old-phys leaks.

## 2. Dynamic quantification (analyzer B, upper bound)

det=1, `PYTHONHASHSEED=1`, counters verified zero-perturbation (OFF == ON bit-exact, 8×/5× runs).

| test | cycles | insts | IPC | ready≥2 attempts | upper-bound savings | speedup cap |
|---|---|---|---|---|---|---|
| rv64ui-v-and | 15886 | 6879 | 0.433 | 53.3% of attempts | 5887 insts (37.1% cycles) | **≤ 1.59×** |
| rv64ua-p-lrsc | 17416 | 6285 | 0.361 | 48.2% | 4111 insts (23.6% cycles) | **≤ 1.31×** |

ready-count histograms: v-and peaks at 2 (28.3%) and 3 (21.0%); lrsc peaks at 2 (32.1%), 3 (15.6%).
Widths ≥4 are rare (<4%).

Caveats (why upper bound only): feedback loop (retiring N changes downstream timing, ready
distribution not preserved); same-cycle WB completions not credited; stop-at-trap/serializing/
store-flush ordering will cap realizable width below ready-count.

Notes: baseline 19255 did not reproduce on this worker (fixed `mem_latency=0, tlb_latency=0`;
canonical same config = 15892). copy-vs-canonical 6-cycle delta traced to
`PYMTL3_DETERMINISTIC_SCHED=1` residual nondeterminism (`DynamicSchedulePass._stable_src_loc`
returns ("",0) for codeless nodes → set-iteration/id() order); both results are legal model
behavior, unrelated to the instrumentation.

## 3. Impact sites (analyzer A, functional level)

| site | 1/cycle assumption | change needed |
|---|---|---|
| `rob_cl.py:765-795` head export | single `rob_head_inst` | per-thread vector of ≤commitWidth contiguous head entries |
| `commit_cl.py:1353-1406` thread select | selected thread consumes 1 slot | selected thread takes full width; RR+backfill semantics kept (spec §2.4: one thread per cycle takes the whole width) |
| `commit_cl.py:1996-2332` normal commit body | all accounting once for `head` | batch loop; aggregate signals (done_seqnum, last_cmt, PC, committedStores, icache_flush) take **last retired** of batch |
| `commit_cl.py:2030-2113` arch-map commit | single `set_req`, resp `cmt_map_old_phys_reg[0]` | up to 8×MaxDestRegs=16 set_reqs/cycle; N_commit-wide req/resp vectors; **no silent drop on rdy==False** |
| `commit_cl.py:1510-1598` interrupt take | guard `count==0 && !stores` | interrupt may only be the cycle's FIRST action; once batch retired, defer to next cycle |
| `commit_cl.py:1633-1709` MCE head | guard `count==0` | batch must stop at MCE head |
| `commit_cl.py:1717-1789` non-spec release | guard `count==0`, head not retired | batch breaks at such head |
| `commit_cl.py:1790-1995` fault/trap head | retire faulting head count=1 | batch stops at first faulted entry; see HD-2 |
| `commit_cl.py:2262-2294` fflags CSR write | single write port/cycle | port conflict if batch has multiple flag-raising insts; see HD-6 |
| `commit_cl.py:2299-2332` SerializeAfter | head commit → SquashAfterPending | must be last in batch |
| `commit_cl.py:1274, 2453-2545` FreeList drain | buffer sized MaxWidth×MaxDestRegs | **no change** (16 ≤ N_free=16); just populate in batch loop |
| `rob_cl.py:839-889` retire loop | guards: can_commit / squashed_only / reclaimed | add guard: **stop at first `fault_valid` entry** for normal batch |
| `rename_map_cl.py:999-1065` | pending buffer = MaxDestRegs(2), scalar req | widen to N_commit(16) or throttle batch width; resp vector same width |
| `o3_control_cl.py:396-398`, `bac_v2_cl.py:597-616`, `bpred_unit_v2_cl.py:1352,1629` | one `bc_commit_bb_idx` per thread/cycle | batch spanning multiple BBs loses intermediate BPU training; see HD-4 |

## 4. Batch ordering semantics (must obey)

1. Stop conditions at batch position k (k not retired): non-spec release head; faulted head;
   MCE head with `iew_has_stores`; (SerializeAfter head retires as the LAST of the batch).
2. Interrupt-take only as first action of the cycle (`rob_retire_count==0` guard preserved).
3. Squashed prefix + normal suffix in one cycle: undefined (see HD-3).
4. SMT: single retire message slot structurally enforces one thread per cycle takes full width.
5. Every non-squashed retired instruction gets FULL accounting — never bulk-consumed without it
   (the `squashed_only` guard rationale, `rob_cl.py:864-867`).

## 5. Invariants

- Full per-instruction accounting for every non-squashed retire (arch-map setEntry per
  allocated_new dest, old-phys freed exactly once, last_cmt/done_seqnum, perf, PC).
- FreeList conservation: commitWidth×MaxDestRegs ≤ N_free (16 ≤ 16) holds.
- RenameMap commit buffer never overflows: whole batch accepted or batch throttled.
- `committed_seqnum` (ROB) == `bc_done_seqnum`/`lastCommitedSeqNum` (Commit) == batch-tail seqnum;
  trap squash boundary math depends on `lastCommitedSeqNum == trap-head seqnum`.
- Fault-slot release (ADR 0040 §4) per actually-retired faulted entry.
- Per-thread `bc_*`/`_next_*` single-writer per cycle: aggregate then write once.
- Single retire message/cycle (`_pending_retire_req`) preserved.
- `squashed_only` reclaimed gate (Revision 6j) untouched.

## 6. Hard decisions (grill required)

- **HD-1 (bandwidth target)**: widen to full commitWidth=8, or start with a smaller realizable
  width (histograms say 2-3 covers >95% of the opportunity)?
- **HD-2 (faulting head in batch)**: retire batch=k WITHOUT faulting head (leaves it for next-cycle
  single trap path — matches current code) vs k+1 same-message (matches spec §3.6 step 7
  "return false" — code and spec already diverge here).
- **HD-3 (mixed squashed-prefix + normal-suffix)**: drain occupies full width (current behavior
  extended) vs mixed-count message. Spec §3.2 step 6 says "continue" but drain uses the whole
  retire message.
- **HD-4 (bc_commit_bb_idx multi-BB batch)**: last-BB-only vs per-BB multiple exports (HW-unfriendly
  risk). Prerequisite: plan-set 2026-09-25 §P2 "every commit carries a valid bb_idx" is
  per-instruction while the bus carries one per thread/cycle.
- **HD-5 (RenameMap capacity)**: widen pending buffer to N_commit=16 vs throttle batch width to
  MaxDestRegs. Spec notes the implementation deviation but gives no migration path.
- **HD-6 (fflags single CSR write port)**: widen port vs truncate batch after first fflags write.
- **HD-7 (test baselines)**: batch commit changes cycle alignment; gold-trace cross-ref and existing
  cycle baselines need re-baselining.

## 7. References

- Spec: Commit_Block_Spec.md :21/:56-58/:79-86/:237-239/:260-274/:287/:289-304/:312-331/:343-351/:576;
  RenameMap_Block_Spec.md :47/:88-102/:272-305; ROB_Block_Spec.md :93-95/:121-122/:278-304/:713.
- ADR: 0008 (rr-backfill, head export work item), 0002 (FIP sizing), 0040 §4 (fault-slot release).
- Reviews: 2026-06-24-rename-block-implementation.md:334; 2026-06-25-o3c-review-resolutions.md:335;
  2026-06-24-o3-control-rob-commit.md:53. CONTEXT.md :26/:220.
- Quantification artifacts: copy `sa-cmtwidth-quant-pymtl3` (rob_cl.py env-gated counters,
  tb PERF merge), zero-perturbation verified.
---

## Revision 2 (2026-09-28): re-validated against canonical `1504d6ebbd`

Canonical moved after this plan-set was written: P7 squash-ranges→allocation positions
(`f1bc4e2e2f`), seqnum age-key re-key (`024cccbe7a`), ADR-0048 resolve-time training
(`96ee4e7923`), S6/S21/S18 frontend commits, 2A.1 L1/L2 config surface. Actual diff since the
plan-set's base `9ea90f547d`: commit_cl.py +384, rob_cl.py +593, params.py +15,
rename_map_cl.py UNCHANGED. Two re-validation analyzers ran (static re-anchor, read-only;
dynamic re-quantification on fresh copy `sa-cmtw-quant2-pymtl3`).

### R2.1 Static re-verification — verdict and bottleneck ranking HOLD

- **§1 verdict unchanged**: ROB retire loop even more width-ready (per-entry
  `_state_last_retired_alloc_no` stamping + rob_idx-keyed fault-slot release already INSIDE the
  retire loop, `rob_cl.py:2700-2770`); single-head export structural gap unchanged
  (`_rob_read_head_method` now rob_cl.py:791-862, still one `head_inst`/cycle, P7 added per-thread
  position fields); RenameMap bottleneck unchanged (file untouched: `_n_commit = MaxDestRegs`
  buffer, silent drop on rdy==False still present).
- **Key re-anchors**: thread select → commit_cl.py:1682-1745 (OldestReady deleted, P6/D2,
  reads no seqnums); normal commit body → 2325-2560 (count=1 at 2465, "commitWidth=1" comment at
  2458); arch-map commit → 2355-2445; interrupt/MCE/non-spec/trap heads → 1844-1916 / 1952-1995 /
  2044-2110 / 2150-2312; fflags → 2588-2632; SerializeAfter → 2634-2690 (+P8 latch
  `squash_after_rob_idx`); FreeList drain → 1599-1600/2431-2435/2812-2830; ROB retire →
  rob_cl.py:952-1006 + 2700-2770; RenameMap → rename_map_cl.py:611-634/1063; bb_idx consumers →
  o3_control_cl.py:396-416, bac_v2_cl.py:594-644, bpred_unit_v2_cl.py:1381/1640/1765.
- **P7 interaction: batch-safe by construction** — the retire loop stamps position per entry and
  the SRE drain judgment (`last_retired_alloc_no >= youngest_pos`, rob_cl.py:2798-2807) and
  `_state_committed_seqnum` (2783) automatically take the batch tail for N-wide retire. The
  squashed_only/reclaimed dual guard is untouched (HD-3 semantics unchanged).
- **NEW invariant framing**: P7 made the squash boundary position-keyed
  (`commit_squash_boundary_prev` + `_p7_boundary_pos`, ~commit_cl.py:2300/2406). The §4 stop
  rules are now the CARRIERS of position correctness — a batch must never retire past a boundary
  instruction (trap head, SquashAfter tail, etc.) or positional boundaries distort.
- **§5 invariant diff**: `bc_done_seqnum` lost its last functional consumer (IEW-squash age guard
  replaced by sre_id cancel test, `024cccbe7a`; now bus-info only, o3_control_cl.py:398). The
  LIVE equivalent is the position image: `_state_last_retired_alloc_no` / `_next_bc_last_retired`
  / `commit_stores` `retire_pos` == batch-tail alloc_no. `commit_stores`/`commit_loads` signatures
  now `(tid, seqnum, retire_pos)` (commit_cl.py:2569-2586). seqnum trap-boundary dependence is
  superseded by position keys (shadow seqnum checker remains, commit_cl.py:1216-1260).
  ADR-0048 resolve training is WB/IEW-rate-limited (single `pending_resolve` slot,
  iew_cl.py:180-217) — independent of commit width.
- **params.py**: `maxFTPerCycle 4→1` (S18), new `L2Enable/PredictLatency/L2SetsMultiplier/L2Ways`
  (2A.1/ADR-0049). `commitWidth` still 8 (params.py:180). Minor note: `PredictLatency=2` raises
  FIP in-flight pressure on the shared FreeList write port (margin note on §3 FreeList row).

### R2.2 HD list diff

- HD-1/2/3/5/6 unchanged. **HD-4 EXPANDED**: now DUAL per-thread scalar carriers per cycle —
  `bc_commit_bb_idx` (training walk) + new `bc_resolve` (resolve-time training, o3_control_cl.py:409);
  the bb_idx assert (commit_cl.py:2517) is per-instruction, so a batch must carry it per entry.
  **HD-7 REBASED**: cycle-exact gate reference points moved to the post-P7 baselines
  (add 2453 / bne 2482 / illegal 4575 / lrsc 19290). **NEW HD-8 (light)**: batch aggregation rule
  for position-keyed LSQ pops (`retire_pos`) and `bc_last_retired` — one fire with the tail value
  vs per-entry.

### R2.3 Dynamic re-quantification (P7-era canonical, copy `sa-cmtw-quant2-pymtl3`)

Instrumentation ported with ZERO semantic adaptation (P7 moved `_rob_retire_method` to
rob_cl.py:952 but all hooked state fields kept names/semantics). Zero perturbation verified
(OFF == ON bit-identical, 3×/2× runs each).

| test | cycles (new) | cycles (09-26) | insts | ready≥2 | savings (new) | savings (09-26) | speedup cap |
|---|---|---|---|---|---|---|---|
| rv64ui-v-and | **15565** | 15886 | 6879 | 53.6% | **5885 (37.8%)** | 5887 (37.1%) | **≤1.61×** |
| rv64ua-p-lrsc | **17416** | 17416 | 6285 | 48.2% | **4111 (23.6%)** | 4111 (23.6%) | **≤1.31×** |

Histograms essentially identical to 09-26 (v-and: k=2 28.5%, k=3 21.1%; lrsc: k=2 32.1%,
k=3 15.6%; width ≥4 rare: v-and 3.7%, lrsc 0.5%). **Conclusion: the P7/frontend commits did not
change the multi-commit opportunity** — the v-and cycle drift 15886→15565 (−2.0%) is the known
det=1 residual nondeterminism + canonical baseline drift, unrelated to instrumentation.
`cmtw_head_fault` (batch must stop at faulted head): v-and 5, lrsc 3 — negligible.
Pre-existing note: canonical's own `release_accounting_mismatch=1` appears on lrsc runs
(independent of this instrumentation, filed as-is).

---

## Revision 3 (2026-09-28): GRILL RESOLVED — authorized mechanism decisions (HD-1..HD-8)

All eight hard decisions resolved by the user (architect) on 2026-09-28. This section is the
implementers' authoritative input.

- **HD-1 → FULL commitWidth=8.** Batch loop bound = commitWidth (spec §3.2 semantics); realizable
  width capped naturally by stop conditions + RenameMap acceptance. No artificial sub-width constant.
- **HD-2 → batch stops BEFORE the faulting head.** Batch = k entries excluding the faulted head;
  the faulting head is left for the existing next-cycle single trap path (anti-re-trigger
  mechanism preserved). Cost measured negligible (`cmtw_head_fault`: v-and 5 / lrsc 3). The
  pre-existing spec-vs-code divergence (Commit spec §3.6 step 7) is left as-is; no spec edit.
- **HD-3 → normal batch stops at the FIRST squashed entry within the width range** (user's
  formulation: "commit to the first squash within the range"). Head squashed → existing full-width
  `squashed_only` drain (unchanged, incl. `reclaimed` gate); head normal but a squashed entry at
  position j>0 → retire j normal entries, squashed head drains on a later cycle. Mixed
  squashed-prefix+normal-suffix messages are NOT introduced.
- **HD-4 → batch does NOT span a fetch-BB boundary.** The BB's last instruction may be the batch
  tail; per-cycle scalar carriers `bc_commit_bb_idx` and `bc_resolve` keep single-BB semantics;
  no commit event of any BB is lost, no multi-export plumbing. Batch width truncates at BB edges.
- **HD-5 → RenameMap commit_set_req buffer widened to N_commit = commitWidth×MaxDestRegs = 16.**
  Aligns implementation with RenameMap spec §2.2 (which already declares N_commit). The
  rdy==False silent-skip is REMOVED — whole batch accepted or batch throttled. Resp vector
  `cmt_map_old_phys_reg` same width. FreeList conservation 16 ≤ N_free already holds.
- **HD-6 → ELIMINATE the D9 architectural-copy commit write; ALL fflags/fcsr/frm access goes
  through mapped read/write** (user: "even frcsr read should go through map. so I would expect
  the commit write is not necessary. The goal is to correctly using mapped read write to access
  fflag"). Concretely:
  - Retire the `_pending_cmt_write` chain: Commit's `cmt_csr_write` → CSRFile arch-copy write
    (`csr_file_cl.py:161-168` ADR 0011 extension, D9-1 arch copy `_state_csr[tid][0x003]`).
  - `csr_read`'s FP view branch (`csr_file_cl.py:368-373`) and the commit-side CSR completion
    path (`commit_cl.py:3083`) migrate to mapped reads: the arch map's committed phys fflags reg
    holds exactly the committed value (renaming guarantees a committed reg is never overwritten
    by younger writes), so mapped read ≡ arch copy semantically.
  - The physical fflags SRAM path (WB out-of-order write, mapped source reads,
    `read_operand_base_cl.py:119,336`) is already correct and unchanged.
  - **Scope note: this is a D9 revision — requires its own ADR** (supersedes the D9-1 arch-copy
    consensus) + validation of frcsr/frflags/frrm/fsflags/fscsr readback (rv64uf-p-move test_3
    was the original arch-copy fix target) and trap-time fflags reads. Verified facts backing
    this decision: the arch copy's only functional reader is the csr_read FP branch; the
    physical SRAM path is the live functional path.
- **HD-7 → post-P7 baselines** are the pinned reference: add 2453 / bne 2482 / illegal 4575 /
  lrsc 19290. Batch commit will shift cycle-exact baselines; re-pin after implementation.
  det=1 residual nondeterminism handled by multi-run modal values.
- **HD-8 → LSQ interface: once per cycle, payload carries the whole batch** (user: "interface
  call is once per cycle, so commit calls to LSQ need to include all info which or how many
  load/store are to commit"). `commit_stores`/`commit_loads` signature widened from
  (tid, seqnum, retire_pos) to describe the batch (count + tail seqnum/retire_pos, or equivalent
  vector); LSQ pops the batch's stores/loads in one call via the existing `<=` pop semantics.

**Resulting batch stop conditions (§4 as amended)**: non-can_commit; first squashed entry within
range (HD-3); faulted head — exclusive of the head itself (HD-2); MCE head with iew_has_stores;
non-spec release head; fetch-BB boundary (HD-4); first fflags constraint DISSOLVED (HD-6);
SerializeAfter head retires as batch tail; interrupt-take only as the cycle's first action.

**Implementation ordering note**: HD-6 (D9 revision) is independent of the commit-widening
mechanism and can land before or after; the multi-commit implementation itself no longer depends
on it (the fflags stop condition is gone, and the arch-copy write simply stops being per-batch
once HD-6 lands — until then the single `_pending_cmt_write` slot is naturally throttled by the
HD-3 stop rule only if fflags-dest truncation is temporarily retained). Recommended: land HD-6
first (smaller, independent), then commit widening.

**Grill outcome: consensus reached. Plan-set is authorized as implementers' input. Phase 2
(implementation) NOT yet dispatched — awaits user go-ahead.**
