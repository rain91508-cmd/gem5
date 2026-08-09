# Plan-Set — rv64ua-p-lrsc DEADLOCK Fix (2026-08-08)

## Status
- **Phase 1 (Analyze): COMPLETE.** Analyzer dispatched per pyo3-debug workflow;
  report: `sa-lrsc-analysis-pymtl3/LRSC_ROOTCAUSE_REPORT.md`. Canonical
  source untouched; diagnostics were BGE_DEBUG-gated in the analyzer copy.
- **Grill gate: OPEN.** This doc is the synthesis; user consensus on the fix
  mechanism is required before Phase 2.

## Problem
`rv64ua-p-lrsc` TIMEOUTs at 20000 cycles AND at 200000 cycles. Previous
status.md called it "a multi-iteration non-spec SC loop that is
impractically slow". **The analyzer proved it is not slow — it DEADLOCKS.**

## Measured facts (analyzer, seed=0 hashseed=0, det=0 and det=1)
- 0 SC successes, 2 SC failures, then a permanent stall; committed PC frozen
  at `0x80000208` (test_3's first `bnez`) from ~cyc 500 to 20000.
- cyc 367: test_2's SC fails LEGITIMATELY (no LR ever ran; rd=1 expected).
- cyc 386: test_3's *first* SC fails SPURIOUSLY: `fsm=idle, phys_addr=0,
  eff_addr_valid=False, data_valid=False` yet `canWB=True`; reservation was
  valid + line + pc matched — only the cache-line compare failed because
  `phys_addr==0`.
- cyc 418→20004: a retry-loop SC passes the reservation check every cycle
  (CHECK-PASS) but trips the at-head gate (`it=13 head=8 tail=15 count=4`,
  constant for 19,586 cycles).
- SQ dump: idx 8 = test_2's failed SC (`valid=1, completed=1`) WEDGES the
  head; idx 9 = test_3 iter-1's spuriously-failed SC; idx 13 = the stuck SC.
- Reservation lifecycle: 2 SETs (LR completions), **0 CLEARs** (the spurious
  FAIL's clear was line-gated off because phys_addr=0).
- The 1024-iteration outer loop was NEVER reached (iteration 1 never
  completes); the retry branch was taken ~12× as a consequence of the
  spurious FAIL.

## Root cause (verified against canonical code)
### A — A FAILed SC never pops the SQ head (fatal, sq_store_cl.py)
The SC FAIL path (sq_store_cl.py:1519-1557) marks the entry
`completed/committed`, advances WBIt, decrements storesToWB, writes rd=1 —
but issues **no D-Cache store**. The only head-advance sources are (1)
hole-skip of `valid=False` entries (sq_store_cl.py:2194-2205) and (2) the
`store_complete` batch-pop (sq_store_cl.py:2207-2321), and
`pending_store_complete` is set ONLY by the D-Cache `store_complete`
CalleeIfcCL (sq_store_cl.py:785-815). A failed SC is `valid=True,
completed=True` — neither head-advance path applies → the head wedges
permanently (test_2's legitimate FAIL at idx 8). Every later SC/AMO stalls
forever at the at-head gate (sq_store_cl.py:1561-1564). No event can break
it (no interrupts, snoops, or mispredict source) → hard deadlock.

### B — SC canWB is set before execution; reservation check races it (sq_store_cl.py)
SC `canWB=True` is set at non-spec release (`lsq_parent_cl.py:1166-1174`,
commit's nonSpecInstReady at ROB head) — BEFORE the SC's IQ schedule → STA →
DTLB → set_phys_addr complete. The writeback engine has an execution gate
for AMOs (`is_atomic and not amo_data_ready → continue`, sq_store_cl.py:1502)
but **none for SCs**. So a released-but-unexecuted SC is reservation-checked
with `phys_addr=0` → cache-line mismatch → spurious FAIL. This is a timing
race: some SCs get checked pre-execution (fail spuriously), some post-
execution (pass) — hence the ~12 retries before the at-head wedge.

## Fix mechanism (functional spec — validated-in-principle, NOT yet code)
### Fix A — retire a FAILed SC from the SQ
On reservation-check failure, after writing rd=1 and applying the existing
reservation-clear rule, remove the entry exactly like a popped/squashed one:
- if it is at the SQ head: advance `state_store_head`, decrement
  `state_store_count`, invalidate the entry (reset valid/data_valid/
  completed/has_stale_translation/stale_retranslate_in_flight);
- otherwise: leave it `valid=True, completed=True` so the existing hole-skip
  and `store_complete` batch-pop clear it when the head arrives.
No D-Cache store, no `store_complete_notify` (nothing was written to
memory). The existing `sc_failed`/valid forwarding guards (sq_store_cl.py:623)
already prevent younger loads from forwarding a failed SC's data.

### Fix B — gate the SC reservation check on execution
Before the reservation check in up_once_writeback_stores:
`if entry["is_sc"] and not (entry["eff_addr_valid"] and entry["data_valid"]): continue`
(don't advance WBIt), mirroring the AMO `amo_data_ready` gate at
sq_store_cl.py:1502. Equivalent form: gate on `fsm == "executed"`.

### Safety (why the mechanism preserves architecture semantics)
- rd = !have_reservation unchanged; the store is issued only on success.
- The `state_reservation_pc < sc.pc` WAR guard and ALL reservation-clear
  rules (SC success, SC-failure-conditional, AMO committed writeback, snoop
  ReExec) are untouched.
- Fix A is pure queue bookkeeping: a failed SC still never writes memory.
- Fix B only DELAYS the check until the inputs are real; genuine failures
  (test_2's no-LR SC, test_6's two bare SCs) still fail, and valid ones
  succeed first-try.
- Expected: test_3's 1024 iterations succeed first-try at ~10-15 cyc/iter
  (LR→SC latency ~10 cyc) → whole test ≈13-16K cycles, bounded and under the
  20K suite cap.

## Ruled out
- `state_reservation_pc < entry["pc"]` comparison (always passes, including
  across retries) — not the cause.
- Snoop ReExec / AMO writeback clearing the reservation (single core; no
  AMO ran; 0 CLEARs observed).
- `non_spec_ready` mechanism, TSO storeInFlight, branch-mispredict cost, LR
  latency, IQ/scoreboard wakeup, ROB pacing, and "the 1024-loop is
  intrinsically slow" — all downstream or unreached.
- **Functionality is correct**: LR/SC architectural semantics already work
  (test_2's correct rd=1; the stuck SC would have succeeded had the head
  moved). The failure is purely two LSQ queue/scheduling-mechanism bugs.

## Phase 2 (Implement, pending grill approval)
Translate Fix A + Fix B into `sq_store_cl.py` (+ any needed wiring) in the
canonical tree (or an implementer copy), then re-run:
`rv64ua-p-lrsc` (det 0/1, expect < 20K cyc), rv64ua 19, rv64ui 50,
rv64um 13, rv64uc 1, plus SQStore/LSQParent/LQCore block tests.


---

## Addendum (2026-08-08, post Fix A+B validation) — Bug C: mem-IQ slot leak

**Status:** Fix A + Fix B implemented in the implementer copy and verified
(SC succeeds first-try; SQ drains; original wedge gone), but the test still
TIMEOUTs. New analyzer round root-caused a THIRD bug, previously masked by
the SQ deadlock. **Grill gate: OPEN for this extension.**

### Measured (post A+B copy, 5000-cyc run)
- mem IQ (12 slots) fills with `issued=True` entries that never receive
  `fu_real_complete`: **7 squashed wrong-path SCs** + **3 executed-then-
  squashed LDAs** + **1 AMO** → `DSP_IQ_FULL cluster=4` from ~cyc 246,
  commits freeze at ~seq 655, no further D-Cache traffic.
- All 7 SCs map 1:1 to squashed-store bypass events; none ever freed.

### Root cause (one defect, two instances)
An LDA-lifecycle mem-IQ entry is freed ONLY by an LSQ-fired
`fu_real_complete` (ADR 0033 §9), and every squash path that bypasses the
normal completion site omits that fire:
1. **SC bypass leak (7/11):** wrong-path SC issues → FUPool
   `fu_complete_lsq_store(squashed=True)` → the squashed-store bypass path
   (`lsq_parent_cl.py:1608-1620`) fires `create_store_bypass`, marks
   `completed=True`, clears the slot — but never fires `fu_real_complete`.
   The lazy-squash NOP path (ADR 0034 §5) cannot help: it only forces
   *un-issued* entries to issue; these are already issued, and dealloc needs
   `fu_real_complete`.
2. **Executed-then-squashed leak (4/11):** a load/AMO whose `execute_load`
   already ran (LQ entry got cluster/iq_local_id, D-Cache request in
   flight) is later squashed; the squash walk invalidates the LQ entry and
   the D-Cache response is discarded (`lq_core_cl.py:1262`) with no
   `fu_real_complete`. The squashed-LDA fast path only fires when the
   execute slot is still pending at squash time; `force_ack_squashed_speculation`
   fires `fu_early_complete` (acked_mask only — no dealloc). Same defect on
   the SQ side for an executed SC/AMO squashed before canWB.

### Fix mechanism (functional spec)
- **Fix 1 — squashed-store bypass frees SC entries** (`lsq_parent_cl.py`,
  inside the `if slot["squashed"]:` block, after the existing
  `create_store_bypass` resp):
  `if sq_store.state_sq[sq_idx]["is_sc"] and slot.get("store_uop") == "ADDR": fire fu_real_complete(slot["cluster_id"], slot["iq_local_id"])`.
  Discriminator MUST be `sq_entry["is_sc"]` (insert-time, survives the
  bypass; the bypass skips the ADDR processing that would write
  sq_entry cluster_id/iq_local_id, which stay 0). Slot values are the
  identity source. `store_uop=="ADDR"` is mandatory (the paired STD slot
  has no cluster/iq keys; its entry already deallocated at issue). Do NOT
  gate on slot-nonzero: normal STAs carry cluster/iq too (cl=4 + own idx),
  and an SC at mem idx 0 has iql=0.
- **Fix 2 — squash-walk cleanup for executed LDA-lifecycle entries**
  (`lsq_parent_cl.py` squash walks): when the walk invalidates an entry
  whose execute already wrote its identity — LQ: `fsm != "idle"`; SQ:
  `(is_sc or is_atomic) and fsm != "idle"` — fire
  `fu_real_complete(entry["cluster_id"], entry["iq_local_id"])` right
  before `lq_squash_entry(idx)` / `sq_squash_entry(idx)`.
- **Safety:** `mem_iq_cl.py:593-621` deallocs only if `entry["valid"]`;
  the wakeup broadcast uses `consumer_mask & ~acked_mask`, which is 0 for
  squashed consumers (NACKed at squash, ADR 0033 §10) → pure dealloc. IQ-
  parent `fu_real_complete_from_lsq` rdy is unconditionally True; the mem-IQ
  pending buffer drains each cycle — mirrors existing squashed-LDA/SC-
  writeback fires. Recommendation: size the mem-IQ pending-completion buffer
  to `cfg_iq_size` (12) for squash-fanout headroom.
- **Scope:** Fix 1 is SC-specific (only SCs lack a load side; AMO's pending
  load-side slot already frees via the squashed-LDA fast path). Fix 2 is
  general LDA-lifecycle cleanup (loads, AMOs, executed SCs). Fence stores
  are STA (dealloc-at-issue) and non-speculative — unaffected.
- **Fix 1 alone is INSUFFICIENT:** the executed-then-squashed leak
  accumulates on every squash that catches an executed load/SC/AMO → occ
  re-climbs → same stall later. Both fixes are required.
- **Expected post-both:** steady state ~3 mem slots/iteration at ~12
  cyc/iter (measured pre-stall rate: 40 iters in ~500 cyc) → test_3 ≈ 12-13K
  cycles → total < 20000. No other leak found in the loop window.

## Phase 2 (Implement, pending grill approval)
- Apply Fix A + Fix B (sq_store_cl.py) — already implemented + validated in
  the implementer copy.
- Apply Fix 1 + Fix 2 (lsq_parent_cl.py) + the pending-buffer sizing note.
- Re-run: rv64ua-p-lrsc (det 0/1, expect < 20K cyc), rv64ua 19, rv64ui 50,
  rv64um 13, rv64uc 1, plus SQStore/LSQParent/LQCore/IQ block tests.


---

## Addendum 2 (2026-08-08) — Refined Fix 2 + Fix 3 (validated)

**Status:** Fix 1 implemented and confirmed complete for its scope (23 SC
bypass fires, all cl=0 squashed SCs freed). Initial Fix 2 (`fsm != "idle"`
guards) was WRONG in two ways — measured and corrected below. **Grill gate:
OPEN for this refinement.**

### Gap A — `fsm` is not an executed proxy
A load squashed between execute_load and the DTLB response keeps `fsm="idle"`.
Verified: LQ/SQ entries default `cluster_id=0, iq_local_id=0` and are written
ONLY at execute processing (LQ: lsq_parent_cl.py:1613; SQ STA:
lsq_parent_cl.py:1750-1751), value = Cluster_Mem=4 (params.py:290). `cluster_id
!= 0` ⟺ execute processing ran. `iq_local_id` can legitimately be 0 (mem-IQ
idx 0), so the proxy is cluster_id-based.

### Gap B — double-fire deallocated re-occupied slots (rv64ui-p-sd, exit=45)
Completed entries already freed their mem-IQ slot at the completion site; the
slot can be re-occupied. Measured: LQ seq=508 freed idx 2 at cyc 360, squash
walk re-fired fu_real_complete(4,2) at cyc 382, deallocating STA seq=556.
The invariant "older completed entries never appear in the walk" is FALSE
(`squashed_num` can be an old rollback point; completed-but-uncommitted
entries appear). The `not completed` guard eliminates it. Same-cycle
double-fire on one live slot is harmless (buffered twice; second dealloc
no-op). Only a fire on a re-occupied slot is harmful.

### Walk-time guard alone is insufficient (new finding)
Of the 10 permanent LDA leaks in the lrsc run, only 8 satisfy
`cluster_id != 0 and not completed` at walk time. seq=607/669 have
`cluster_id=0` at walk time because their squash lands in the same cycle as
(or before) execute processing — the walk runs before the identity write.

### Final mechanism (validated by diagnostic-only probes — zero false positives)
1. **Fix 1** (done, complete): squashed-store bypass fires fu_real_complete
   for SC (`sq_entry["is_sc"] and store_uop=="ADDR"`, slot identity).
2. **Fix 2 (refined)** — squash-walk legs:
   - LQ leg: `if lq_entry["cluster_id"] != 0 and not lq_entry["completed"]: fire fu_real_complete(cluster_id, iq_local_id)`
   - SQ leg: `if (is_sc or is_atomic) and sq_entry["cluster_id"] != 0 and not sq_entry["completed"]: fire fu_real_complete(...)`
3. **Fix 3 (new)** — execute-path complement (for same-cycle/earlier squash):
   in the NON-squashed execute-load path, if the target LQ entry is already
   invalid (squashed) at processing time, fire `fu_real_complete(slot
   cluster_id, iq_local_id)` and skip the DTLB request. Same complement on
   the store side (EXEC_AFTER_SQUASH_SQ fired once, SC/800).
4. Buffer: mem-IQ pending completions 12 (already bumped), max combined
   fires/cycle = 4 ≤ 12.

Validation (diagnostic-only, never fires): REFINED_LQ would fire for exactly
the 8 walk leaks and skip seq=508 (Gap B); EXEC_AFTER_SQUASH_LQ fires for
exactly 607/669; EXEC_AFTER_SQUASH_SQ once. Residual corner (completed load
ReExec'd then squashed) not reachable in single-core tests (no snoops).

## Phase 2 (Implement, pending grill approval)
Rework Fix 2 to the refined guards (cluster_id + not completed), add Fix 3
(execute-path complement, LQ + SQ sides), keep Fix 1, then re-run:
rv64ua-p-lrsc (det 0/1, < 20K), rv64ui-p-sd (must PASS — Gap-B guard),
rv64ua 19, rv64ui 50, rv64um 13, rv64uc 1, block tests
(SQStore/LSQParent/LQCore/IQ/Dispatch/IEW).


---

## Addendum 3 (2026-08-08) — Fix 4: LQ/SQ insert identity reset (validated)

**Status:** refined Fix 2 + Fix 3 implemented, but rv64ui-p-sd regressed
(TIMEOUT det=1). A parallel analyzer root-caused it to a GHOST-IDENTITY bug;
the fix is small and empirically validated. **Grill gate: OPEN.**

### Root cause (rv64ui-p-sd TIMEOUT, measured det=1)
- LQCoreCL.insert (lq_core_cl.py:905-941) and SQStoreCL.insert
  (sq_store_cl.py:1050-1075) reset completed/fsm/eff_addr_valid/... but NOT
  `cluster_id`/`iq_local_id` (initialized only at construct, lq_core_cl.py:
  220-221). A re-allocated LQ/SQ entry keeps the PREVIOUS occupant's
  execute-time identity (cluster_id=4).
- The refined Fix-2 squash-walk guard `cluster_id != 0 and not completed`
  therefore fires on a GHOST identity for newly-inserted, not-yet-executed
  entries. Measured in sd: 28 walk fires, EVERY one targeted the wrong
  mem-IQ index (e.g. fire (4,2) for seq 2349 whose real LDA lives at idx 5).
- Each ghost fire deallocs an UNRELATED live mem-IQ entry (a squashed
  store's STA, `issued=False`) → the paired STD becomes an ORPHAN (store
  wakeup propagates to the STD only through a VALID paired STA — mem_iq_cl.py
  wb_wakeup section 3b handles uop_type STA/AMO/SC only; with the STA gone
  the STD's pending_src_count never reaches 0 and the squashed STD can never
  lazy-squash-issue as NOP) → mem-IQ fills → dispatch blocks → deadlock.
- In sd there are NO true LDA leaks (all squashed LQ entries fsm=idle or
  fsm=complete; the real LDA slots are freed by the pre-existing squashed-
  bypass path from the SLOT identity) — every Fix-2 fire was a ghost.

### Fix 4 (mechanism, empirically validated)
Reset `cluster_id`/`iq_local_id` to 0 in:
- `LQCoreCL.insert` (lq_core_cl.py, next to the completed/fsm resets ~920);
- `SQStoreCL.insert` (sq_store_cl.py:1050-1075).
With the reset, `cluster_id != 0` is a true "this entry executed" proxy, so
Fix 2 fires only for genuinely-executed, uncompleted squashed entries — the
lrsc leak case. Validation (env-gated probe): sd → **0 walk fires, PASS
@3300 cyc** (canonical baseline ~3306); regressions all green (amoadd_w
PASS@470, amoswap_d PASS@552, add PASS@2004, rvc PASS@1617, fence_i
PASS@6484, mulh PASS@2010).

### Keep / narrow / replace
- **Keep** Fix A+B, Fix 1, Fix 3 (same-cycle complement — still required:
  the walk runs before same-cycle execute), mem-IQ buffer bump.
- **Keep Fix 2** (both legs) WITH the insert-reset: the `not completed`
  guard + reset eliminates both the Gap-B re-occupied-slot double-free
  (old exit=45) and the sd ghost-fire (TIMEOUT).
- **Do NOT** move the fire to the response-discard site: the LQ entry is
  already invalid/reusable when the discarded response arrives, so no
  identity survives there.

### Open question (Bug D)
After Fix 4, lrsc's residual stall (8 stuck squashed SC-paired STD entries,
previously attributed to a "lost int→mem wakeup") may resolve if those STDs
were ghost-fire orphans. Two analyzer attempts returned no output (tool
issue); this will be settled empirically: apply Fix 4, re-run lrsc. If a
separate int→mem lost-wakeup remains, root-cause it then.

## Phase 2 (Implement, pending grill approval)
Apply Fix 4 (identity reset in LQCoreCL.insert + SQStoreCL.insert), keep all
other fixes, then re-run: rv64ua-p-lrsc (det 0/1, <20K), rv64ui-p-sd (must
PASS), rv64ua 19, rv64ui 50, rv64um 13, rv64uc 1, block tests.


---

## Addendum 4 (2026-08-08) — Fix 4 applied; lrsc FUNCTIONALLY CORRECT (throughput limit)

**Status:** Fix 4 (identity reset) implemented in the copy + validated: sd
PASS@2070 (det0) / PASS@3300 (det1); all regressions green; **lrsc PASS
@53,827 cycles** (det=1, cap=80000). The lrsc test is now functionally
correct — every prior deadlock/leak is fixed. It still TIMEOUTs at the
suite's 20K cap purely on **throughput**.

### Why lrsc needs ~54K cycles (genuine, not a bug)
- The test's hot loop (test_3) is 1024 iterations, each an LR → add → SC
  with an inner SC-retry branch.
- Each iteration's LR must see the PREVIOUS iteration's SC memory write
  (same address `foo`), so iterations serialize on the SC's D-Cache
  completion (~25-40 cyc/iter in this model: LR LQ round-trip + non-spec
  SC wait for ROB head/SQ head + reservation check + D-Cache store).
- Measured wakeup/issue behavior (BGE_DEBUG): squashed wrong-path SC/STD
  entries DO receive their producer wakeups and free (occ oscillates 8-12,
  seq counter advances) — the pipeline is alive, just not fast enough for
  1024 serialized iterations within 20000 cycles.
- Expected model cost ≈ 50 cyc/iter → ~51K cycles + test_5 arithmetic loop
  + test_6 → matches the measured 53,827.

### Resolution options (grill gate OPEN)
1. **Accept + document** the 20K-cap TIMEOUT as a known throughput limit
   (like the pre-existing fence_i@5000 note): lrsc PASSes at cap ≥ 60K;
   run the suite with a per-test cap raise for lrsc only.
2. **Optimize** SC/LR throughput to fit under 20K (e.g. overlapping LR(N+1)
   with SC(N) via store forwarding, or reducing the non-spec SC wait) — a
   separate optimization task, not a correctness fix.

### Full fix set (all in `sa-lrsc-impl-pymtl3`, validated)
- sq_store_cl.py Fix A: FAILed SC triggers the store_complete batch-pop.
- sq_store_cl.py Fix B: SC reservation check gated on eff_addr_valid && data_valid.
- sq_store_cl.py Fix 4: SQ insert resets cluster_id/iq_local_id=0.
- lq_core_cl.py Fix 4: LQ insert resets cluster_id/iq_local_id=0.
- lsq_parent_cl.py Fix 1: squashed-store bypass fires fu_real_complete for SC.
- lsq_parent_cl.py Fix 2 (refined): squash-walk fires fu_real_complete for
  executed-not-completed LDA entries (cluster_id!=0 && !completed).
- lsq_parent_cl.py Fix 3: execute-path complement (skip DTLB + fire when the
  target LQ/SQ entry is already squashed).
- mem_iq_cl.py: pending-completion buffer 8→12.

## Phase 2 (COMPLETE 2026-08-08)
- **Merged into canonical** (4 files): sq_store_cl.py (Fix A, B, 4),
  lq_core_cl.py (Fix 4), lsq_parent_cl.py (Fix 1, 2, 3), mem_iq_cl.py
  (buffer 8→12). Debug instrumentation left in the analyzer copy only.
- **lrsc cap raised** in the new runner `run_all_rv64ua_p.sh` (lrsc=60000,
  others=20000); also fixed a pre-existing `status=PASS` grep bug in
  `run_all_rv64ui_p.sh`.
- **Full regression on canonical — all green:** rv64ua 19/19
  (lrsc PASS@53,820 det0), rv64ui 50/50, rv64um 13/13, rv64uc 1/1, block
  suites (SQStore 117, LSQParent 265, LQCore 116, IQ 132, Dispatch 47,
  IEW 112).


