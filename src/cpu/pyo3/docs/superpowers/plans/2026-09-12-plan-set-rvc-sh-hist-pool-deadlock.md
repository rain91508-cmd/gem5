# Plan-set — `rv64uc-v-rvc` + `rv64ui-v-sh` TIMEOUT @200K (BPU hist-pool deadlock)

Date: 2026-09-12 · Canonical HEAD: `d20ec150e1` (ADR-0042 landed) · Phase-1 analysis complete
(rounds 1 + 2); this doc is the implementers' authoritative input AFTER the grill gate.

## ROUND-2 REVISION (user-hypothesis-driven, 2026-09-12) — READ THIS FIRST

**User hypothesis (confirmed): "even with fetch stopped, execution drains, so hist MUST eventually
be released — some commit or squash path fails to release hist → leak."** The round-2 analyzer
verified it: it IS a genuine under-release leak; the round-1 "+270 over-release" was a census
artifact (real allocs 4103 incl. 346 promotion allocs the census missed; real rel_squash 917;
`double_free=1`; free-list EMPTY at freeze — the pool is genuinely 64-live/0-free).

**TWO independent release-path failures (both measured):**
- **L1 — SQUASH path (PRIMARY, the user's leak):** every commit-origin **trap squash is a silent
  hist no-op**. Per trap, BAC Priority-1 calls `_squash_bpu_histories(tid)` (type-0 truncation,
  bac_cl.py:499) then sends a `Simple` squash carrying `bb_idx = -1` for traps (commit_cl.py:641
  default; only the IEW-mispredict path sets a real index). Both calls write the BPU's **single
  pending-squash slot** (`_buffer_squash`, bpred_unit_cl.py:464-466, unconditional overwrite) — the
  truncation is overwritten by the no-op Simple before processing, and `_do_squash` early-returns on
  `bb_idx<0` (bpred_unit_cl.py:1992). **Measured: 100/100 processed Simple squashes carried
  `bb_idx=-1`; ZERO type-0 truncations with a real anchor ever reached the BPU.** Rows whose blocks
  a trap truncates have NO release path (block never commits → no `tgt_end`; no type-1 corrective →
  no `endBlocked`).
- **L2 — COMMIT path (secondary):** `_do_update_step`'s instantaneous gate (bpred_unit_cl.py:1571-73)
  held 10,637 of 13,737 walk steps; held rows whose block DID commit (e.g. the `0x1fc` row alloc'd
  @cyc 22803, branch committed @cyc 22951) are never released because the head-aligned walk drains
  ≤1 row per end-of-bb commit and the storm outpaces it.

**Proposed mechanism (round-2, two separate fixes — both leak paths need their own fix):**
1. **Trap-squash hist recycling (fixes L1):** the commit-origin trap squash must actually truncate
   the hist chain to the trap's rollback point. This is the ADR-0022-flagged **"one-slot
   squash-overwrite handshake" spec gap** — grill decision: (a) carry the real rollback `bb_idx` on
   the Simple squash and give the BPU a second pending-squash slot / merge the two requests;
   (b) reorder so the truncation wins the slot; (c) a dedicated trap truncation as the only squash.
   This is NOT the refuted M-B Part-1 (`endBlocked` promotion on type-0 — that trains a never-
   resolved row); it is pure recycling of rows whose speculation the trap rolled back, restoring
   spec §3.3 "free all younger entries" which the handshake silently drops.
2. **Release-key decoupling (fixes L2 = ADR-0022 Part 2):** re-key the commit-walk release off a
   latched committed-block-end boundary (per-thread), so committed heads drain ≤1 row/cycle
   independent of the instantaneous `tgt_end`. M-B history: P2 alone didn't clear ziccid-v; with (1)
   in place the trap storm no longer defeats the latch — must be re-measured as a PAIR.
3. Do NOT touch `bac_cl.py` reject-stall (spec-correct) or the ADR-0016 shared-row hold
   (`rv64si-p-dirty` guardrail).

**Spec gap (report UP, needs grill):** the spec/ADR set defines hist release for normal commits
(ADR-0016) and type-1 correctives (§3.4) but is **silent on the commit-origin trap/Simple case** —
BAC emits two squashes per trap into a one-slot buffer and the truncation is dropped. This is the
ADR-0022-revision-flagged "one-slot squash-overwrite handshake gap" (2026-09-08). Not a code-only
patch; the mechanism choice (a/b/c above) needs grill direction. ADR-0022's "why Part 2 cannot fix
the leak" reasoning must be revisited once L1 stops the trap from being a no-op.

**Round-2 evidence (decisive numbers):**
```
leak_cyc=120004 live=64 double_free=1
site census: alloc_norm=3723 alloc_cold=17 alloc_cold_t=17 alloc_promo=346 | rel:commit-walk=3080 rel:squash=917
squash events: {Corrective:490, Simple:100} type0_bb_neg1=100 stale_anchor_noop=2   # every trap squash = no-op
free-list: len=0 tail_cycle=END dups=0 entries=[]   # no corruption; genuinely full
row[42] pc=0xffffffffffe001fc owner=(...,22803,'alloc_norm') committed=6 last_cmt=(22951,33982)  # committed, never released
hold visits: (9494..9509, row 28, tgt_end=False, endBlk=False)
```
sh cross-check: identical signature on `rv64ui-v-sh` (held `0xffffffffffe001fc` + `0xffffffffffe02514`,
`endBlocked=False tgt_end=False`, same code by construction).

---

## GRILL DECISION (2026-09-12) — AUTHORIZED MECHANISM (implementers act on THIS ONLY)

**User chose option (c) for L1. L2 (ADR-0022 Part-2 latched release boundary) is NOT authorized —
deferred pending measurement of (c) alone.**

### Authorized mechanism (L1, option c) — spec-conformant Simple squash anchor
**Invariant to restore:** a type-0 (Simple) commit-origin squash must carry the **real rollback
anchor** so the BPU's `_do_squash` type-0 path actually executes `_bulk_squash_to(tid, anchor)` —
truncating and RECYCLING all younger hist rows and restoring cpred/ras/ipred checkpoints — per
`BAC_Block_Spec §3.5` (single combined call) + §3.4.3 interface table (`type=0 → oldest_anchor`).

Functional spec (what to realize, NOT line-level code):
1. In BAC Priority-1 commit-squash handling (bac_cl.py, the `else`/non-mispredict branch), the
   `Simple` squash request's `bpu_squash_bb_idx` is set to the **oldest FTQ bpu anchor**
   (`s.ftq_get_oldest_bpu_anchor(tid)` — the same anchor `_squash_bpu_histories` computes) instead
   of `tick_req.bc_bb_idx[tid]` (which is -1 for traps).
2. If no valid FTQ anchor exists (getter returns < 0), keep the existing `bb_idx=-1` fallback — the
   `_do_squash` early-return is a SAFE no-op (no corruption); it must not become a crash.
3. Decide (translation choice, report it) whether the separate `_squash_bpu_histories` →
   `bpu_squash_to` call stays or is removed: after (1), both requests carry a valid anchor and the
   single-slot overwrite is benign; removing it is also faithful IF the Corrective (type-1) and
   PlaceholderOnly (type-2) paths are unaffected (verify). Keep the change minimal.
4. **Explicitly OUT of scope (do NOT do):** no `endBlocked` promotion on type-0 squash (refuted M-B
   Part-1 — must not train/release on fetch-resteer), no change to `bac_cl.py` reject-stall, no
   change to the commit-walk release gate (`_do_update_step`), no ADR-0022 Part-2 latch. L2 is
   deferred.

### Validation (implementer must run)
- Primary: `rv64uc-v-rvc` PASS <200K **and** `rv64ui-v-sh` PASS <200K, at least under
  `PYMTL3_SEED=0 PYTHONHASHSEED=1 PYMTL3_DETERMINISTIC_SCHED=1`, then a schedule spread
  (perms {0,1,3} / hashseed {0,1}).
- Regression guards: `rv64uziccid-v-ziccid` (must not regress below current state), `rv64ud-v-fmadd`,
  `rv64uc-p-rvc`, `rv64ua-v-lrsc`, `rv64ui-v-and` (20874 baseline), `rv64si-p-dirty` (ADR-0016
  shared-row protection), `rv64ui-v-sll`, `rv64uzbkx-v-xperm4`.
- Block suites: BPredUnit / BAC / FrontEnd / StorageManager (run per-suite, one process per dir).
- Hist-conservation: `alloc == rel_commit + rel_squash + live` assert silent in correct runs.
- If a block/unit test asserts the OLD no-op behavior (Simple carrying -1), report it as a plan gap —
  do NOT silently flip the assertion.

---


## Cross-fix conflict section (READ FIRST)

**The two problems are ONE mechanism.** Both Phase-1 analyzers (independent copies, gold-trace-first)
converged on the identical root cause:

> The BPU `hist_buf` pool pins at **64/64** during the Sv39 trap storm. BAC stalls on
> `bpu_hist_full` (spec-mandated backpressure, spec-correct), the ROB drains **empty**, and with no
> commits the ADR-0016-gated hist-release walk can never drain the pool → **fetch↔commit circular
> deadlock** → no tohost → TIMEOUT. Schedule-independent (det=1 + multiple perm seeds).

Consequences for staging:
- **One merged problem, two validation targets.** No per-problem parallel implementers — a single
  mechanism change in `bpred_unit_cl.py` is validated against BOTH `rv64uc-v-rvc` AND `rv64ui-v-sh`
  (plus the regression guards each analyzer listed).
- **Conflicts with prior decisions (must re-open in the grill):**
  - M-A/M-B (hist-pool backpressure + release-cadence) is under a **user HOLD** (2026-09-08): after 3
    faithful implementer rounds, no mechanism met the ziccid-v target without a regression; the
    revision (drop Part 1, keep P2+P3) still TIMEOUTed ziccid-v (new FtqWait stall, hist=41) and
    fmadd-v in commit mode.
  - ADR-0022 (latched committed-block-end release boundary, Parts 2+3) is **Accepted but NEVER
    merged** to canonical; Part 1 (type-0-squash `endBlocked` promote) is **DROPPED** (2026-09-08) —
    it fired on fetch-resteer (not trap) squashes → permanent pin → rvc-v/dirty TIMEOUT, and is
    structurally unreachable for real traps (one-slot squash-overwrite handshake + commit-origin
    `bb_idx=-1`). Do NOT re-implement Part 1.
  - Now the class blocks TWO previously-passing ISA tests (rvc-v PASS@87,945 pre-0042; v-sh PASS at
    the 2026-08-31 sweep) — the HOLD must be revisited with these as the primary targets.
- **Analyzer divergence (resolve in grill):** rvc analyzer reports a **release-accounting
  double-release signature** (releases 4027 vs allocs 3757 + 64 held → releases exceed allocs by
  ~270: the head-aligned walk may release a row already freed by squash, corrupting free-list
  bookkeeping) and makes accounting forensics a *prerequisite*. The sh analyzer did not observe this.
  Order: (c) accounting forensics → (a) Part-2 latched-boundary re-measure, per the rvc analyzer's
  recommendation.
- **ADR-0042 attribution caveat (rvc):** pre-0042 PASS@87,945 was measured on trees carrying a
  frozen-LRU caveat (ADR-0023 landing addendum); a byte-exact pre-0042 A/B on rvc-v is recommended
  before judging the fix against the ADR-0042 trigger claim.

---

## Problem A — `rv64uc-v-rvc` TIMEOUT (analyzer copy `sa-rvc-v-timeout-pymtl3`)

### Root cause
BPU `hist_buf` pins at 64/64 during the Sv39 trap storm; the spec-exact rejected-predict stall
(`BPredUnit §6.1` / `BAC_Block_Spec §3.3` Priority 5) turns the pin into a permanent deadlock: BAC
emits no FTQ entry, fetch parks in `FtqWait`, pipeline drains, and nothing can drain the 64 held rows
(ROB empty ⇒ no commits, no squashes). Rows never release because the ADR-0016 instantaneous release
gate (`_next_update_fsm_target_end` + `endBlocked`, `_do_update_step`) holds the trap-storm handler
branches (held 10,637 of 13,737 walk steps); the walk is head-aligned, so one held head blocks all
64. ADR-0042 (conditional-only GHR) is the trigger: it degraded the handler-loop predictor
trajectory, slowing the crawl (pre-0042 PASS@87,945; post-0042 the pin develops by ~cyc 100K).

### Evidence
- Terminal state frozen cyc 100K→200K: `BAC:[T0:Running:0xffffffffffe001f4:ack=0:ftq=0]
  BPU:hist=64 FTQ:[cnt=0 hv=1 pi=0]` / `Fetch:Active [T0:FtqWait:...]` (repeats to timeout).
- Census (det=1 and perm=1 byte-identical): `alloc=3757 rel_commit=3080 rel_squash=947
  gate_hold=10637 update_cyc=13737`; held rows are a round-robin of ~12 kernel-handler branches
  (`0xffffffffffe001fc` = `j handle_trap`, `0xffffffffffe023e8/…2584/…25bc/…2514/…2494/…24bc/…25d0`,
  `0xffffffffffe03008/…3010`), all `endBlk=False` (except 2), `own=True`.
- Last committed: `seq=35031 @ 0xffffffffffe001f0` (`csrr t0, scause`); `sd t0,280(sp)` @ 0x1f4
  never commits.
- This is a **NEW stall**, not the 2026-08-31 one (that was seq=22804 @ VA `0xffffffffffe00150`,
  pop_tf `sret` fetch-straddle, fixed by R5/R6). Current = handler-prologue fetch freeze via
  hist-pool pin (M-A class). **Deadlock** (no progress), not slow-but-correct; a cap raise cannot fix it.

### Affected block(s)/functions
- `bpred_unit_cl.py :: _do_update_step` (ADR-0016 instantaneous release gate at the walk head) +
  head-aligned walk release; `_bulk_squash_to` / squash-side release accounting (double-release
  signature).
- `bpred_unit_cl.py :: _predict` / `hist_buf` alloc + gshare checkpoint coupling (pool-fill rate).
- `bac_cl.py:891-910` reject-stall: **spec-correct, do NOT change** (detector, not bug).

### Proposed mechanism (functional spec)
Restore: **a hist row is released when its owning branch's block has retired, independent of the
instantaneous commit-flag timing — the pool must never pin at 64 under a trap storm, and the walk
must never hold a row whose branch already committed.**
1. **Release-key decoupling (primary):** re-key the commit-walk release from instantaneous
   `_next_update_fsm_target_end` to a **latched committed-block-end boundary per thread** (the
   accepted-but-never-merged ADR-0022 Part-2 design: free the head iff `head_is_terminal OR
   endBlocked OR a committed boundary is latched`) so trap-storm rows drain at ≤1 row/cycle once
   their block retires. Caveat: M-B P2+P3 was measured NOT to clear ziccid-v, so this alone may be
   insufficient — must re-validate on rvc-v.
2. **Release-accounting forensics (prerequisite):** close the census (releases 4027 vs allocs 3757 +
   64 held) — confirm whether the head-aligned walk double-releases rows already truncated by squash
   (free-list corruption); fix so each row is freed exactly once.
3. **Optional mitigant (grill decision):** if (1)+(2) cannot guarantee convergence, a bounded
   release guarantee (release rows whose owning branch's ROB entry committed, tracked by bb_idx) is
   the gem5-aligned fallback.

### Repro recipe + validation
```
export PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-rvc-v-timeout-pymtl3
cd /home/cp/gem5/src/cpu/pyo3
PYMTL3_SEED=0 PYTHONHASHSEED=1 PYMTL3_DETERMINISTIC_SCHED=1 \
  python3 tools/sched_bisect/pyo3_run_one.py rv64uc-v-rvc --max-cycles 200000
# → exit=None cycles=200000 status=TIMEOUT (SCHEDHASH ff179c720261)
```
Validation: rvc-v PASS <200K across det=1 + perms{0,1,3} + hashseed{0,1}; guards `rv64uziccid-v-ziccid`
(<270K), `rv64ud-v-fmadd`, `rv64uc-p-rvc`, `rv64ua-v-lrsc`, `rv64ui-v-and` (20874 baseline),
`rv64si-p-dirty` (ADR-0016 shared-row protection); BPredUnit/BAC/FrontEnd/StorageManager suites; a
hist-census assert (alloc == rel_commit + rel_squash + live) silent in correct runs.

### Spec/ADR ref + flags
- Relates: ADR-0016 (end-of-bb release), ADR-0022 (Accepted, Parts 2+3 never merged; Part 1 DROPPED),
  M-B history (Part-1 dropped 2026-09-08 as rvc-corrupting; P2+P3 alone not fixing ziccid-v),
  ADR-0042 (regression trigger; only o3 change between PASS@87,945 and TIMEOUT).
- **FLAG — spec-ahead-of-code:** `BPredUnit_Block_Spec.md §3.2` documents the latched
  `_state_commit_eob_boundary` release as if implemented, but the code has only the instantaneous
  gate — documentation drift.
- **FLAG — hard decision (grill):** (a) ADR-0022 Part 2 as-is + re-measure (history: didn't fix
  ziccid-v); (b) committed-stream-driven release (gem5 per-branch release — larger); (c) fix the
  double-release accounting first. **Recommend (c) prerequisite, then (a).**
- **FLAG — secondary deviation (own analysis, not this problem):** `csrwi 0x744` (mnstatus) should
  trap illegal-instruction per `riscv_isa.py` contract (0x744 intentionally absent from `_CSR_INFO`)
  but executes as no-op — architecturally neutral for the `-v-` suite; separate task.

---

## Problem B — `rv64ui-v-sh` TIMEOUT (analyzer copy `sa-sh-v-timeout-pymtl3`)

### Root cause
Architecturally identical to Spike through the freeze (only benign sstatus SD/XS diffs at trap
entries), but deadlocks in the S-mode store-page-fault handler (~cyc 12,400, seq 22234, after
`scause=0xf` read @ `0xffffffffffe001f0`): **`hist_buf` saturates (64/64) during the Sv39 trap
storm**, BAC stalls on `bpu_hist_full` before fetching the next handler block
(`0xffffffffffe001f4`), ROB drains empty, and with no commits the ADR-0016-gated hist-release walk
can never drain the pool → fetch↔commit circular deadlock. Same documented `-v-` family class
(fmadd-v "M-B" leak / reject-deadlock, plan-set 2026-09-07 Problem B v3) — **not** the rvc-v/ITLB
fault-recovery stall, **not** a throughput crawl.

### Evidence
- Frozen at cap (det=1): `BAC:[T0:Running:0xffffffffffe001f4:ack=0:ftq=0] BPU:hist=64
  FTQ:[cnt=0 hv=1 pi=0]` / `Fetch:Active [T0:FtqWait:0xffffffffffe001f4:fq=0]` / `Decode:[T0:Idle...]`
  / ROB count == 0.
- Architectural fidelity (tolerant diff, spike 10,219 vs cl 2,826 at freeze): no PC divergence;
  only reg diffs are handler `csrr t0, sstatus` reads (`#1086 ... spike x5=0x8000000200006000
  cl x5=0x20001e000`).
- Gold context: Spike's 3rd trap = store page fault (sepc=0x2a18, stval=0x4000, scause=0xf) → Spike
  proceeds to tohost at gold line 20459; CL freezes at the next store (0x1f4).
- Schedule-independence: 4 distinct `PYMTL3_SCHED_PERM_SEED` schedules (4 SCHEDHASHes, 20K cycles) →
  all TIMEOUT. Deterministic state-accumulation deadlock, not a missing-constraint race.
- **Sibling `rv64ui-v-ld_st` does NOT share this mechanism** — it HALTS at 30,531 cyc with tohost =
  `0x0101000000000041` (PTE-like data/pointer written instead of exit code) — a store-data/address
  delivery defect in the same Sv39 store path, different mechanism, needs its own analysis.

### Affected block(s)/functions
- `bpred_unit_cl.py`: `hist_buf` pool — `_predict` (alloc on `bpu_hist_full`), `_do_update_step`
  (ADR-0016 release gate `tgt_end`/`endBlocked` hold), `_do_squash`/`_bulk_squash_to` (type-0
  trap-squash truncation never promotes committed mid-block rows to `endBlocked`). Load-bearing site.
- `bac_cl.py :: up_tick`: stall-on-`bpu_hist_full` is spec-correct — victim, not fix site.
- `csr_file_cl.py` (latent, non-blocking): sstatus read mask `0x80000003000DE122` omits SPP (bit 7)
  despite comment; XS=dirty/SD=0 vs Spike XS=off/SD=1 at every trap entry.

### Proposed mechanism (functional spec)
Invariant: **a `hist_buf` row becomes releasable as soon as its owning block can no longer be
extended — including when a trap (type-0) squash truncates the block's younger chain.**
1. **Trap-squash row promotion:** on trap/type-0 squash truncating the chain at a committed
   mid-block conditional anchor, stamp that row `endBlocked=True` (mirror of the type-1 corrective-
   squash stamp at `bpred_unit_cl.py:1902`) so the existing commit-walk release frees it on commit.
2. **Or re-key the release** so the drain does not depend on the instantaneous newest-commit
   `tgt_end` flag (release-key re-anchor = M-B Part-2 design).
Explicit note: mechanism 1 is the M-B "Part 1" design that was **REFUTED as-written** for the
single-pending-squash-slot + `bb_idx=-1` wiring — a fresh design decision (trap discriminator vs
release re-keying vs alloc-rate/backpressure cap on the ADR-0023 per-BB double-alloc during trap
storms) is REQUIRED. The BAC stall itself must remain (spec-mandated backpressure); the fix must
guarantee the pool CAN drain.

### Repro recipe + validation
```
cd /home/cp/gem5/src/cpu/pyo3
PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-sh-v-timeout-pymtl3 \
PYMTL3_SEED=0 PYTHONHASHSEED=1 PYMTL3_DETERMINISTIC_SCHED=1 \
python3 tools/sched_bisect/pyo3_run_one.py rv64ui-v-sh --max-cycles 200000   # TIMEOUT (~cyc 12.4K)
# schedule-independence: PYMTL3_SCHED_PERM_SEED=0..3 → all TIMEOUT
```
Validation: v-sh PASS <200K; `-v-` family guards `rv64ui-v-sll` (51K), `rv64uzbkx-v-xperm4` (31K),
`rv64uziccid-v-ziccid` (261K @270K), `rv64uc-v-rvc`, `rv64ud-v-fmadd`, `rv64ua-v-lrsc` (55K) must
not regress; `rv64si-p-dirty` (ADR-0016 shared-row protection) must not regress;
BPredUnit/BAC/FrontEnd/FTQ suites; ≥3 perm seeds.

### Spec/ADR ref + flags
- Restores: BPredUnit_Block_Spec §2.4/§6.1, ADR-0016 (end-of-bb release discriminator; type-1
  `endBlocked` stamp), ADR-0014 (mid-FT/non-FT-exit predict reachability), the documented `-v-`
  family mechanism in `2026-09-07-plan-set-vv-failures.md` Problem B v3 (M-A/M-B).
- **FLAG 1 — spec gap (hard decision):** the spec/ADR set defines hist release for normal commits
  and type-1 corrective squashes only; **silent on the trap/type-0-squash case** (committed
  mid-block conditional whose block is terminated by a trap boundary — `tgt_end=False,
  endBlocked=False` forever). M-B Part-1 trap-discriminator fix already REFUTED as unreachable in
  the one-slot-squash wiring → grill: promotion vs re-keying vs alloc-rate cap.
- **FLAG 2 — latent correctness (separate small task):** `csr_file_cl.py` sstatus read mask omits
  SPP (bit 7), SD/XS diverge vs Spike at every trap entry — benign for integer v-sh; do NOT fold in.

---

## Staging proposal (subject to grill)

Because both problems are the same mechanism in the same file:
1. **Merged single implementer** on one shared copy (re-copy canonical for the implementer, or reuse
   `sa-rvc-v-timeout-pymtl3` as the shared problem copy) — the grill may also require the accounting
   forensics (rvc §mechanism step 2) as a prerequisite step inside the same implementer run.
2. Verify on canonical via sub-agent: BOTH targets PASS + the combined regression guard list.
3. Docs: on a mechanism decision that survives, update ADR-0022 status (or write a new ADR if the
   decision differs from Part 2), amend `BPredUnit_Block_Spec §3.2` drift, and record the
   resolution of the M-A/M-B HOLD.
4. Secondary findings (csrwi 0x744 legality; sstatus read mask; ld_st data-delivery defect) stay as
   separate open items, NOT in this fix.
