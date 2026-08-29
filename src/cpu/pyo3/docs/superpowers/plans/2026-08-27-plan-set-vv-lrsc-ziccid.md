# Plan-set: -v- suite lrsc + ziccid VM failures (2026-08-27)

Analyzer phase complete for the two remaining `-v-` (Sv39) failures from the
2026-08-27 full re-sweep (171/173 PASS). Both fail at det=0 AND det=1 (genuine
bugs, not cap artifacts). This doc is the implementers' authoritative input —
revise only via the grill gate.

## Cross-fix conflict analysis

| Problem | Primary file | Secondary file |
|---------|--------------|----------------|
| vv-lrsc | `sq_store_cl.py` | `lq_core_cl.py` (touch base) |
| vv-ziccid | `per_thread_fetch_cl.py` | `fetch_cl.py` (maybe) |

**No file/function overlap** between the two plans. `sq_store_cl.py` (LSQ store
datapath) and `per_thread_fetch_cl.py` (frontend fetch loop) are disjoint
subsystems. → **Merge order: irrelevant; both can implement in parallel.**
No `rename_cl.py`-style collision. Implementation-phase conflict resolution:
none required.

---

## Plan 1 — vv-lrsc: SC store visible to forwarding CAM (exit=7)

**Problem.** `rv64ua-v-lrsc` exit=7 (testnum 3) at det=0 @42634 / det=1 @42470.
`-p-` PASSes. TEST_CASE(2) `sc.w a4, 0xdeadbeef, (foo)` with no LR reservation
correctly fails (a4=1, TEST 2 passes), but TEST_CASE(3) `lw a4, foo` reads back
`0xffffffffdeadbeef` → test 3 fails.

### Root cause
The store-conditional's SQ entry is **visible to the forwarding CAM**, so a
younger overlapping load forwards the SC's `store_data` (0xdeadbeef) *before*
the SC's failure is known. `sc_failed` is set only at writeback time in
`up_once_writeback_stores`. The SC correctly fails (a4=1) but the load has
already captured and committed the phantom data. Under bare mode the identity
TLB lets the SC fail and set `sc_failed` before the load queries; under Sv39
the DTLB page-walk delays the SC's `eff_addr_valid` so the load's forward and
the SC's failure decision collide in the same `@update_once` cycle.

### Evidence (from analyzer, instrumented copy)
```
[LRSC_FWD] lq_tag=21 load_pa=0x80055008 size=4 sq_idx=11 seq=20394 pc=0x2a3c sc_failed=False fsm=translated valid=True eff=True data=0xdeadbeef
[LRSC_SC]  cyc=1 sq_idx=11 seq=20394 pc=0x2a3c is_sc=True phys=0x80055008 rsv_valid=False sc_failed=False store_data=0xdeadbeef
```
No `LRSC_SC_WRITE` fires (SC never writes D-Cache) — the loads forwarded the
phantom data. CL commit log: `lw` commits `x14 0xffffffffdeadbeef` where Spike
has `x14 0x0000000000000000`. `-p-` contrast: zero FWD→SC hits, exit=1.

### Affected blocks/functions
- `SQStoreCL._forward_method` (`sq_store_cl.py` CAM) — forwards from an `is_sc`
  entry via the "Normal store" path; only `is_atomic` is excluded.
- `SQStoreCL.up_process_forward` — same gap.
- `SQStoreCL.up_once_writeback_stores` SC-failure branch — sets `sc_failed`
  too late; deliberately does NOT fire `store_complete_notify` (Fix A comment).
- `SQStoreCL.up_once_store_complete_notify` — the un-stall mechanism.

### Proposed mechanism (functional spec)
Restore: **a load must never receive data from an SC entry whose memory write
is conditional.** Two coordinated changes:
1. **Forwarding CAM excludes SC stores.** In `_forward_method` and
   `up_process_forward`, add an `is_sc` branch mirroring the `is_atomic`
   branch: overlap over an in-flight (`!completed`) SC → `partial=True` +
   `stalling_seq=SC.seqnum` (stall+replay); over a `completed` SC → `break` so
   the load falls through to D-Cache (committed value or old value on failure).
2. **SC-failure path un-stalls waiting loads.** The SC-failure branch in
   `up_once_writeback_stores` must set `pending_store_complete_notify` +
   `pending_store_complete_notify_seqnum` (alongside the existing
   `pending_store_complete` batch-pop) so a load stalled on
   `stalling_store_seq == SC.seqnum` is un-stalled via
   `up_once_store_complete_notify` and re-queries — now skipping the
   `sc_failed`/popped entry and reading D-Cache.

The existing `sc_failed` skip stays as defense-in-depth; the CAM exclusion
closes the race at its source.

### Repro + validation
- Repro: `PYO3_PYMTL3_COPY=sa-vv-lrsc-pymtl3 PYMTL3_SEED=0 PYTHONHASHSEED=0
  PYMTL3_DETERMINISTIC_SCHED=1 python3 _run_one_test_worker.py rv64ua-v-lrsc
  --max-cycles 200000` → exit=7 (must become exit=1).
- Must pass: `rv64ua-v-lrsc`, `rv64ua-p-lrsc`, `rv64ua-p-amoxor_d`,
  `rv64ua-p-amoadd_d`, `rv64ua-p-amoswap_d`, `rv64ui-v-add` (Sv39 smoke). Rerun
  lrsc loop tests 5/6 (SC-success path — ensure stall/un-stall doesn't break
  SC-success forwarding).

### Spec/ADR ref + flags
- Spec: LSQ_Block_Spec §3.3 forwarding matrix ("Atomic store → Stall + replay",
  "LLSC load (any overlap) → Stall + replay"), §3.9 ("no forwarding from AMO SQ
  entries" — SC grouped with AMO but CAM only excludes `is_atomic`).
  SQStoreCL_SubBlock_Spec §3.3 (forwarding CAM) likewise omits SC.
- ADRs: 0027 (STA/STD `waiting_data` un-stall path to reuse), 0024 D3 (AMO
  `is_atomic` CAM exclusion — pattern to extend), 0021 C7/C1
  (`store_complete_notify` un-stall).
- **Flags:**
  - (a) **Spec-gap** — §3.9 does not enumerate SC; §3.3 matrix has no explicit
    "SC store" row. The mechanism extends the atomic-store row to SC — natural
    reading, but **grill for confirmation**.
  - (b) The SC-fail branch currently *relies on* not firing
    `store_complete_notify` (Fix A comment). Mechanism changes that wakeup
    contract deliberately — small, semantic change to the failure path.
  - (c) HW-friendly: reuses atomic-store CAM treatment + existing
    stall/un-stall. No new interfaces.

---

## Plan 2 — vv-ziccid: fetch never redirects to predicted-taken exit target (TIMEOUT / exit=0x101000000000041)

**Problem.** `rv64uziccid-v-ziccid` det=0 TIMEOUT>200K; det=1 FAIL
exit=0x101000000000041 @42953. `-p-` PASSes exit=1 @~11K.

### Root cause
NOT a fence.i/icache bug (ADR 0011 SMC path works — verified orthogonal). A
**general fetch-prediction bug**: the fetch loop never redirects the PC to the
predicted target of a *correctly-predicted-taken* exit branch — it always
advances to PC+4. The Fetch_Block_Spec §3.3 `predictedBranch` /
`set_predicted_branch` mechanism is **dead code — never set**. Concretely, the
Sv39 vm_boot freelist-init loop (`bne t1,a4` at kva 0xffffffffffe0294c, backward
always-taken) runs only **6 of 63 iterations** in the CL: after the 6th
iteration the fetch falls through to `memset` (0x80002950) instead of looping
to 0x80002920. The freelist is only 6/63 initialized → the part-2 eviction
loop's page-fault handler exhausts the freelist → `assert("node")` →
terminate(0x41) → bad exit (det=0: fetch chase loops forever → TIMEOUT).

### Evidence (analyzer, instrumented)
- Spike passes the -v- ELF (exit=0). First divergence: vm_boot freelist-init
  loop — Spike commits 126 lines (63 iterations), CL 12 lines (6 iterations).
- FUPool branch resolution: loop `bne` at 0x8000294c resolves `bt=True
  at=0x80002920` all 6 times, operands correct.
- Fetch PC: after fetching the exit `bne`, fetch PC is always 0x80002950
  (PC+4), even when `ftq_taken=True` (correctly predicted taken, target
  0x80002920). The FTQ entry covering the target is skipped — the lower-bound
  FTQ check (`PC < ftq_start`) never fires because the PC is already past it.

### Affected blocks/functions
- `per_thread_fetch_cl.py::_fetch` (inner fetch loop, ~lines 1123-1173):
  `current_pc = next_pc` uses `current_pc + inst_size` unconditionally; must
  use `ftq_pred_target` for a correctly-predicted-taken exit branch.
- `per_thread_fetch_cl.py::set_predicted_branch` (dead; never called) +
  `_pending_predicted_branch` (always False): the spec's `predictedBranch`
  stop-and-redirect mechanism is unimplemented.

### Proposed mechanism (functional spec)
Restore Fetch_Block_Spec §3.3/§3.4 `predictedBranch` behavior: when the fetch
loop consumes an FTQ exit branch that is **predicted-taken**
(`pt_ftq_predicted_taken` and `pc == ftq_end_pc`), set the next-cycle fetch PC
to the FTQ's **`pt_ftq_pred_target`**, stop the fetch loop, and pop/clear the
FTQ head (`pt_ftq_pop_req` + `pt_ftq_clear_head_history`). Non-taken and
non-exit instructions keep the current `current_pc + inst_size` advance. Decode
Case-1 control-miss and Case-2 mispredict squashes remain the correction path
for prediction errors; this change only fixes the *correctly-predicted-taken*
redirect. Invariant: **fetch PC after consuming a taken-predicted branch == the
branch's predicted target**, matching the BAC-generated FTQ sequence.

### Repro + validation
- Repro: `PYO3_PYMTL3_COPY=sa-vv-ziccid-pymtl3 PYMTL3_SEED=0 PYTHONHASHSEED=0
  PYMTL3_DETERMINISTIC_SCHED=1 python3 _run_one_test_worker.py
  rv64uziccid-v-ziccid --max-cycles 200000` → FAIL (must become exit=1).
  det=0 variant → TIMEOUT (must become PASS).
- Must pass: `rv64uziccid-v-ziccid`, `rv64uziccid-p-ziccid`, `rv64ui-v-fence_i`,
  `rv64ui-p-fence_i`, `rv64ui-v-simple`, plus `-v-` branch-prediction
  regressions: `rv64ui-v-add`, `rv64uf-v-fadd`, `rv64ua-v-amoxor_d`.

### Spec/ADR ref + flags
- Spec: Fetch_Block_Spec §3.3 (line 645-646 `set(next_pc, pc[tid]);
  predictedBranch |= pc[tid].branching()`), §3.4 reconciliation, §3.2 FTQ pop;
  FTQ_Block_Spec §2.3/§3 (pred_target "Consumed by Fetch only when
  `ftq_is_branch == 1`").
- ADR 0011 (SMC coherence) is orthogonal — this is a general fetch-prediction
  bug, not fence.i/icache.
- **Flags:** none. Spec mandates the mechanism; CL omits it (implementation-vs-
  spec divergence, not a spec gap). HW-friendly (predicate + target mux).
  **Caution:** this is a HOT fetch path used by every branch — the validation
  set's `-v-` branch-prediction regressions (add/fadd/amoxor_d) are the guard
  against a misprediction-rate regression.
- **Grill note (user Q: "how does this not raise failures for other tests?"):**
  the redirect fires ONLY for correctly-predicted-taken exit branches (guard =
  `pt_ftq_predicted_taken` AND `pc == ftq_end_pc`), so it cannot change what is
  *predicted* — it only stops re-fetching the wrong-path fall-through the FTQ
  was already built around. Wrong predictions still squash exactly as today
  (Decode Case-1/Case-2 untouched; the squash restore PC reads the same
  `ftq_pred_target`). Residual risk = a mis-wired redirect (garbage fetch),
  which surfaces instantly as a mispredict storm / wrong instruction. Guard
  against that with a BROAD `-p-` spot-check in addition to the named `-v-`
  regressions: implementer must also run `rv64ui-p-bne`, `rv64ui-p-jalr`,
  `rv64um-p-mul`, `rv64uf-p-fadd`, `rv64ua-p-amoxor_d`, `rv64ui-p-simple`
  (branch-heavy `-p-` samples) and show no new failures. A `-p-` regression
  there = mis-wired redirect → plan gap, not an implementer mechanism change.

---

## Grill decisions requested
1. **Plan 1 mechanism** (SC CAM exclusion + SC-fail un-stall) — confirm the
   spec-gap reading (extend atomic-store row to SC) and the
   `store_complete_notify` wakeup-contract change.
2. **Plan 2 mechanism** (fetch predicted-taken redirect) — confirm the
   implementation-vs-spec reading and the validation set.
3. **Merge order** — none required (disjoint files); confirm parallel
   implementation is acceptable.

---

## Revision round 1 (2026-08-27) — vv-ziccid PLAN GAP

**Implementer result (faithful translation, stop-rule trigger: "regresses a
validation test"):** the predicted-taken redirect fires correctly for the
plan's target bug (`pc=0x8000294c → target=0x80002920`, freelist loop no
longer skipped; old wrong-exit @42953 gone), BUT it exposes a **pre-existing
Sv39 fetch-buffer staleness bug**:

- Fetch buffer serves a **garbage instruction `0xf01ff06f` (jal)** at kernel VA
  `0xffffffffffe02414` where the ELF has `0x00371593` (`slli`).
- FTQ predicts the phantom jal taken-to-itself (`pred_target == pc`); the
  redirect follows it into an **infinite self-loop** → `rv64uziccid-v-ziccid`
  det=1 hard-stuck; `rv64ui-v-add` det=1 FAIL exit=0x101000000000041 @5703
  (vm_boot corruption).
- Canonical "dodged" this: the dead `set_predicted_branch` fetched the garbage
  once, advanced PC+4, and the squash/correction path recovered. The redirect
  makes the stale fetch fatal.

**Status: NOT a translation error; NOT fixable by a second in-plan edit.**
Needs a NEW mechanism (fetch-path coherence with the Sv39 mapping switch /
stale fetch-buffer/I-cache line). → **Re-dispatch analyzer (round 1 of 2) on
`sa-vv-ziccid-pymtl3`** (implementer's fix + diagnostics present) to diagnose
the stale fetch root cause and propose a revised mechanism. If the revised
mechanism is new/hard/HW-unfriendly → re-grill the user.

### Cross-plan dependency (discovered by lrsc implementer, confirmed empirically)

**Plan 1 (lrsc) alone is NOT sufficient for `rv64ua-v-lrsc` to pass.** The
faithful Plan 1 CAM exclusion serializes the SC-success loop (test 5), which
changes the BPU prediction pattern so the exit `bnez a1` is correctly
predicted-taken at iteration 59. The fetch then hits **Bug A (Plan 2)** — the
missing predicted-taken redirect — the loop falls through to the barrier, and
test 5 fails (exit=11). Temporarily applying Plan 2's mechanism makes
`rv64ua-v-lrsc` PASS (exit=1 @88082). Plan 1 passes every OTHER validation
test (`rv64ua-p-lrsc`, AMO neighbors, `rv64ui-v-add`, block tests).

**Therefore the merge is: Bug B → Bug A → Plan 1, all three together.**

| Fix | File | Needed for | Blocks on |
|-----|------|-----------|-----------|
| Plan 1 (lrsc SC CAM exclusion + un-stall) | `sq_store_cl.py` | lrsc test-3 | — |
| Bug A (fetch predicted-taken redirect) | `per_thread_fetch_cl.py` | lrsc test-5 AND ziccid | — |
| Bug B (redirect atomicity — see below) | `per_thread_fetch_cl.py` | ziccid (Bug A exposes it; rv64ui-v-add FAILs without it) | revision analyzer (round 1, DONE) |

Bug A alone regresses `rv64ui-v-add`. Plan 1 alone regresses lrsc test-5 (needs
Bug A). Files are disjoint (`sq_store_cl.py` vs `per_thread_fetch_cl.py`) so no
textual merge conflict; verification must run the FULL set after all three land.

### Revision round 1 — Bug B revised mechanism (user-aligned: FTQ-bounded fetch, NO flush)

**Correction to the earlier "stale fetch" hypothesis (REJECTED):** the fetch
buffer is NOT serving stale line data. `0xf01ff06f` at kernel VA
`0xffffffffffe02514` is the *legitimate* kernel instruction `jal x0,
0xffffffffffe02414`, present in the ELF at PA `0x80003514`/`0x80002514` and
copied to the runtime region by vm_boot. TB Sv39 walks confirm both `0x...2400`
→ PA word `0x00371593` (correct) and `0x...2500` → word `0xf01ff06f` (correct).
No ICache/DTLB staleness; no satp-tag issue.

**Root cause (Bug B):** the Bug A redirect is NOT atomic. At every
predicted-taken loop-back (`bne t1,a4,-44` at `0x8000294c`), Bug A fires with
**3 instructions still in the fetch queue and the fetch buffer still at the old
line** (`fq_count=3`, `bufpc=0x80002940` vs redirect target `0x80002920`). The
queued old-iteration instructions drain into the OoO pipeline interleaved with
the re-fetched loop body; the loop-carried register read (`a1 = a4 + a6` at
`0x80002930`) resolves to progressively stale `a4`, corrupting the freelist
next-pointers. Downstream: freelist exhausts → assert → exit
`0x101000000000041` (add @5703); ziccid hard-stuck.

**User direction (grill, 2026-08-27):** "the fetch should not fetch ahead of
FTQ. if the FTQ is empty, the fetch should stop on last FT's end range." The
flush approach was REJECTED as a bandaid. **The correct design: fetch's forward
progress is bounded by the current FTQ head's range.** Then a taken redirect
never carries wrong-path bytes and no flush is ever needed.

**Revised mechanism (AUTHORIZED — user-aligned):**

1. **Bound the fetch loop by the FTQ range (hard-stop at `ftq_end_pc`).** In
   `per_thread_fetch_cl.py::_fetch`, where the loop currently advances
   `current_pc = next_pc` past `ftq_end_pc`, STOP instead: set
   `_pending_pc = ftq_end_pc` (the exit branch — the last valid in-range PC),
   `_pending_status = FetchStatus.FtqWait`, `break`. The loop already emits the
   exit branch's `build_inst`; it must simply NOT emit any instruction whose PC
   is past `end_pc`. NO `_fq_next_clear`, NO buffer invalidation, NO
   `_icache_buf_squash()` — the FQ can only ever hold in-range instructions, so
   a redirect never carries stale wrong-path bytes. The existing
   `FtqWait`→`Running` re-entry (line ~803, 1-cycle `@update_ff` FTQ-pop
   latency) resumes fetch when the next head covers the PC. **Fetch emits NO
   speculative fall-through past the exit branch** (user choice: hard-stop).
2. **The predicted-taken redirect is a pure FTQ-consumption act — DELETE the
   Bug A redirect body.** The old block that sets `current_pc = pred_target` +
   `pt_ftq_pop_req` + `clear_head_history` + `FtqWait` is removed. With the loop
   bounded, the exit branch's `build_inst` already recorded
   `fd_inst_pred_pc = pred_target`; the existing "consume FT head" logic (the
   `current_pc > ftq_end_pc` pop, or the bounded-stop's own `FtqWait`) pops the
   taken head, and the next head covering the target resumes fetch there. The
   redirect is implied by the FTQ; there is nothing to redirect.

**Net effect:** identical to Bug A's intent (predicted-taken exit branches
re-enter their target), but via the spec's own range-bound rather than a
redirect + cleanup. The interrupt loop's `bne` self-loop is just another taken
exit — bounded the same way. NO flush, NO stale-FQ, NO second fetch path.

**Flags (resolved):**
1. ~~Spec-gap~~ RESOLVED — "flush on correct redirect" was the wrong frame; the
   spec's `predictedBranch` stop + FTQ range-bound IS the mechanism. No new
   ADR needed beyond a short note on the Bug A block (now deleted).
2. Correctness: verified in principle (FQ only in-range); verify empirically.
3. Possible third bug (kernel `csrw sie` interrupt-enable loop) — REASSESS
   after this lands; do not pre-analyze (user choice).
4. HW-friendly: yes — fetch-bounded-by-FTQ is the standard "fetch does not run
   ahead of its branch queue" design.

### Revision round 2 — FTQ-bounded hard-stop deadlock DIAGNOSED (resume-PC clobber, NOT structural)

**Implementer result (round 2 attempt):** the hard-stop fixes `rv64ui-v-add`
(Bug B) but TIMEOUTs `rv64uziccid-p-ziccid` (canonical PASS @3021) and
`rv64ui-p-fence_i` (canonical PASS @4777) — bare-mode multi-branch loops
deadlock. Both resume-PC variants (pred_target and literal ftq_end_pc)
deadlocked identically → looked structural.

**Round-2 analyzer diagnosis (trace-backed, answers the user's a1 question):**
The loop branches DO NOT reach execution. `addi a1,a1,-1` (0x800001cc) enters
the ROB only ~38 times, then STOPS after ~cycle 1683; after that only the H2
`beqz a0` (0x800001d8) reaches the ROB (835 fetches vs balanced ~22 in
canonical). a1 never decrements because `cc` never commits.

**Exact blocking point — a resume-PC clobber, not a design incompatibility:**
both hard-stop sites set `_pending_pc = pred_target` then `break`, but the
post-loop commit at `per_thread_fetch_cl.py:1233` (`s._pending_pc =
current_pc`) overwrites it with the exit-branch PC (d8) instead of the target
(c8). On the degenerate taken head `[d8,d8]` fetch strands at d8, never
redirects to c8, and cascade-pops the next heads without fetching them — a
fetch-level livelock. The FQ drains fine (d8 reaches commit); the pop is
correct; the resume-PC value is clobbered. Trace (cyc=861):
```
cyc=861 drain_ifc -> fd_inst_pc=0x800001d8  fd_inst_pred_pc=0x800001c8   # both
cyc=861 tick_ifc  -> pt_new_pc=0x800001d8  COPY   # STUCK at d8
cyc=861 tick_ifc  -> pt_new_pc=0x800001dc  CANON  # falls through to dc
```

**Proposed mechanism (round 2, if the hard-stop is kept):** gate line 1233 —
set a `hard_stopped` flag in both hard-stop sites; skip the `_pending_pc =
current_pc` write when set, so `_pending_pc` keeps `pred_target`. Then Priority
7 `FtqWait`→`Running` re-entry resumes at the loop-head `[c8,d0]` at pc=c8, the
loop body re-enters, `addi a1` reaches execution, a1 decrements, eventuality
fires. The pop itself is correct (same cycle, clear_head_history before it, per
FTQ §4.3/§4.5). "Gate the pop until dispatch drains" was refuted — the FQ is
not the blockage.

**Spec-gap flag (grill):** the hard-stop is a NON-spec mechanism
(Fetch_Block_Spec §3.3 defines no "bounded-stop at a taken exit branch"); its
resume-PC contract (must be the predicted target, not `current_pc`) is
unstated. Also noted: canonical handles the SAME taken H2 head by falling
through to dc and letting the commit-squash re-enter the loop — the
fetch-ahead + execute-squash path the user's model-of-the-model expects.

### Grill decision (2026-08-27, FINAL — user-aligned "fetch follows the FTQ")

**User's design (authorized):** "the fetch only do sequential fetch within the
FT's range (including the one instruction that starts on the end [the exit
branch at ftq_end_pc]), once the end is fetched, direct the next pc to next
FT's start. the fetch simply follows what's in the FTQ."

`ftq_pred_target` IS the next FT's start (BAC sets it to the branch target when
taken, to `end_pc + inst_size` when not-taken, 0 when no branch). So the
mechanism is a **uniform stop-and-jump at the FT end**, gated on
`pred_target != 0` (the FT ends at a branch):

1. **Uniform stop-and-jump (both merge-path and main-path hard-stop sites):**
   when `current_pc == s._pending_ftq_end_pc` AND `s._pending_ftq_pred_target
   != 0`, set `_pending_pc = s._pending_ftq_pred_target` (the next FT's
   start), set a per-cycle `_redirected` flag, `pt_ftq_pop_req = True`,
   `pt_ftq_clear_head_history = True`, `FetchStatus.FtqWait`, `break`. Applies
   to BOTH taken and not-taken exits (the not-taken case currently relies on
   linear-advance + `> end_pc` pop — the stop-and-jump makes it explicit and
   in-range; the taken case — especially a BACKWARD target, which is BEFORE
   `end_pc` and outside the linear continuation — requires it).
2. **Guard the post-loop commit:** `if insts_fetched > 0 and not
   s._redirected: s._pending_pc = current_pc`. This is the step-6-condition
   fix: `_pending_pc = current_pc` is the NORMAL linear-stop commit (records
   the next-unfetched PC after a multi-instruction scan); it must NOT clobber
   the deliberate redirect's `_pending_pc = pred_target`. The `_redirected`
   flag follows the existing `_pending_predicted_branch` per-cycle idiom.

The `current_pc > ftq_end_pc` post-loop pop stays for the no-branch FTs
(`pred_target == 0`). Fetch never emits past the FT range; the loop body
always fully reaches the pipeline; the a1 decrement executes; the eventuality
loop exits.

**Repro + validation (unchanged):** `rv64uziccid-v-ziccid` (det=0+1),
`rv64uziccid-p-ziccid`, `rv64ui-v-add`, `rv64ui-v-fence_i`, `rv64ui-p-fence_i`,
`rv64ui-v-simple`, + branch-heavy `-p-` spot-check (`rv64ui-p-bne`,
`rv64ui-p-jalr`, `rv64um-p-mul`, `rv64uf-p-fadd`, `rv64ua-p-amoxor_d`,
`rv64ui-p-simple`). Note the round-2 analyzer verified the copy currently
passes `rv64ui-v-add` @200K (Bug B fix holds) but TIMEOUTs
`rv64uziccid-p-ziccid` @20K and `rv64ui-p-fence_i` @12K.

### Revision round 3 — guard WORKS, exposes a THIRD pre-existing bug (icache linked-buffer txn matching)

**Implementer result (round-3, faithful translation of the round-2 grill
mechanism):** the `_redirected` guard + uniform stop-and-jump are correct —
they FIX the round-2 regressions:

| Test | round-2 | round-3 |
|------|---------|---------|
| `rv64ui-v-add` (Bug B) | PASS | PASS @36411 |
| `rv64ui-p-fence_i` | TIMEOUT | **PASS @4857** |
| `rv64ui-p-bne/jalr/mul/fadd/amoxor_d/simple` | PASS | PASS |
| `rv64uziccid-p-ziccid` | TIMEOUT | TIMEOUT (different site) |
| `rv64uziccid-v-ziccid` det=0+1 | TIMEOUT | TIMEOUT (different site) |

**THIRD BUG (new mechanism, grill trigger) — icache linked-buffer
request/response matching:** the guard's fetch-timing change (extra FtqWait
cycles on every branch stop-and-jump) delays the ROB squash that in canonical
redirects fetch away before it races ahead to `0x80002080`. There, fetch issues
a pipelined I-cache prefetch while older I-cache requests are outstanding. The
icache linked-buffer `_icache_buf_find_by_txn_id` matches by array index with
ALL `txn_id = 0` (`_icache_buf_allocate` hardcodes txn_id=0; PRE-EXISTING in
canonical too). With ≥2 outstanding requests, the `0x80002080` response is
applied to the wrong (oldest-index) entry, the buffer is mislabeled, and the
true `0x80002080` request stays `Allocated` forever → `_icache_buf_has_pending`
= True forever → fetch livelocks at pc=0x80002080 (re-issue, never consume).
Both ziccid variants deadlock identically at this site.

**Required NEW mechanism (outside the fetch-fix plan):** fix the icache
linked-buffer request/response matching — either propagate a real `txn_id`
through `FetchToICacheReq`/`ICacheToFetchResp` (the testbench currently echoes
`txn_id=0` back) or match responses to entries by vaddr/FIFO order instead of
`txn_id`. **This is a NEW mechanism → grill the user before any further
implementation.** The guard fix (round-3 state) is correct and should be kept;
the ziccid tests cannot pass until the icache txn-matching fix lands.

### Revision round 3 (cont.) — icache txn bug CONFIRMED + authorized mechanism

**Analyzer confirmed the implementer's diagnosis** (trace at
`rv64uziccid-p-ziccid`): `_icache_buf_allocate`
(`per_thread_fetch_cl.py:1818`) hardcodes `_pending_icache_buf_txn_id[idx]=0`
and returns `txn_id=0`; `_icache_buf_find_by_txn_id` (:1796) degenerates to
"return the lowest-index non-Free entry". With ≥2 outstanding requests a
response's data/fault is applied to the WRONG (oldest-index) entry, the true
request stays `Allocated` forever, `_icache_buf_has_pending(vaddr)` = True
forever, fetch livelocks re-issuing the same line. Pre-existing; exposed by the
kept guard (canonical never exceeds count=1).

**Authorized mechanism (option a — spec-mandated txn_id propagation):**
1. `_icache_buf_allocate` returns a real txn_id from a monotonic counter
   (`_pending_next_txn_id++`, stored in `_pending_icache_buf_txn_id[idx]`).
2. `_fetch_cache_line` / `_pipeline_icache_accesses` carry that txn_id via a
   NEW field `pt_icache_req_txn_id` on `PerThreadFetchTickResp`.
3. `fetch_cl.py` copies `resp.pt_icache_req_txn_id` into
   `FetchToICacheReq.icache_req_txn_id` (field EXISTS, default 0, currently
   unused).
4. `_process_cache_completion` reads `icache_resp_txn_id` (already does);
   `_icache_buf_find_by_txn_id` now matches unique ids → correct entry.
5. `_icache_buf_squash` must NOT reset the counter to 0 (or reset only when
   the buffer is fully empty); Discarded-state protection (non-Free entries
   match before new allocations) keeps stale-response handling safe.
- **Testbench: NO change** — already echoes `req.icache_req_txn_id` (line 250).
- **Composes with the KEPT guard:** orthogonal (guard = `_fetch` loop stop
  conditions; fix = allocate/lookup/request-carry). No file overlap.

**Grill decision (2026-08-28, FINAL — user directed: "implement the
transaction entry index as txn_id"):** the user chose the **index-as-txn_id**
variant over the spec's monotonic-counter tag: `_icache_buf_allocate` returns
the **allocated free-list index** as the txn_id and stores `txn_id = idx`;
`find_by_txn_id` then matches responses to the exact entry by that id.
Unique by construction (the index is the entry), no monotonic counter, no
collision/squash-reset concerns. Works because the model is single-thread
(one thread's requests never collide on the index). The user ALSO directed:
**update the spec (Fetch_Block_Spec §2.6) to clarify** that in the single-
thread CL model, txn_id is the allocated transaction-buffer index (the spec
currently says the globally-unique `nextTxnId++` counter; clarify the index
encoding is the implementation for the single-thread case, preserving the
"matched by txn_id" contract).

### Implementer brief (v3 — index-as-txn_id)

**Code (`sa-vv-ziccid-pymtl3/o3/per_thread_fetch_cl.py`):**
1. `_icache_buf_allocate`: after popping the free-list index `idx`, store
   `_pending_icache_buf_txn_id[idx] = idx` (NOT 0) and return `idx` as the
   txn_id.
2. `_fetch_cache_line` / `_pipeline_icache_accesses`: put that returned id
   into a NEW field `pt_icache_req_txn_id` on `PerThreadFetchTickResp`
   (`interfaces/per_thread_fetch_ifc.py`).
3. `fetch_cl.py`: copy `resp.pt_icache_req_txn_id` into
   `FetchToICacheReq.icache_req_txn_id` (field exists, currently unused).
4. `_icache_buf_find_by_txn_id` already scans for `txn_id == txn_id`; with
   unique per-entry ids it returns the correct entry. `_process_cache_completion`
   already reads `icache_resp_txn_id`. (The `hasattr` fallback
   `icache_resp_req_id` stays.)
5. Do NOT reset the counter (there is no counter); the existing squash/
   Discarded-state handling is unaffected. The `txn_id=0`-hardcode comment in
   `_icache_buf_allocate` is removed.

**Spec (`docs/block_spec_cl/Fetch_Block_Spec.md` §2.6):** update the allocate
pseudocode's `txn_id = nextTxnId++` line (and the `nextTxnId` table row /
"globally unique across all threads" property) to clarify that in the
single-thread CL model the txn_id IS the allocated transaction-buffer index
(`txn_id = free_idx`); keep the "responses matched by txn_id" contract
unchanged; note the global-counter encoding as the multi-thread generalization.

**Validation (must all PASS, matching canonical timings):**
`rv64uziccid-p-ziccid`, `rv64uziccid-v-ziccid` (det=0+1), `rv64ui-v-add`
(PASS @36411 — guard regression, must stay), `rv64ui-p-fence_i` (PASS @4857),
`rv64ui-v-fence_i` (PASS @47606), `rv64ui-v-simple` (PASS @34830), +
branch-heavy `-p-` spot-check (`rv64ui-p-bne`, `rv64ui-p-jalr`, `rv64um-p-mul`,
`rv64uf-p-fadd`, `rv64ua-p-amoxor_d`, `rv64ui-p-simple`).

### Implementer brief (v3.1 — Discarded-drain squash + new-chain, ADDS to v3)

The `txn_id = idx` change makes stale-response matching DETERMINISTIC (the id
IS the reused index), so it MUST be paired with the Discarded-drain protocol or
a stale response to a reused slot will corrupt a new request. Add to the v3
brief:

**A. `_icache_buf_squash` — mark-Discarded + new chain (was: free-all).** Replace
the free-everything + reset-counter behavior with the spec's O(1) "mark all
entries Discarded, allocate new head":
1. Walk the current linked chain (head→tail): set each entry's state to
   `Discarded` (keep `vaddr`/`txn_id`/`next`). Keep the OLD chain as a
   **draining set** (do NOT free, do NOT add to the free list).
2. Reset `_pending_icache_buf_head = 0`, `_pending_icache_buf_tail = 0`,
   `_pending_icache_buf_count = 0` — new allocations start a FRESH chain
   (new independent head).
3. Do NOT touch `_pending_next_txn_id` (it is unused; txn_id = idx now).
4. Discarded entries are **not allocatable** (only `Free` entries are) — the
   free list must not hand out a Discarded slot.

**B. Delivery semantics (in-order, per chain — the crux):**
- **Delivery is strictly head-ordered**: `_icache_buf_pop_head` pops only when
  `state[head] == DataValid` (the OLDEST outstanding). Response arrival order
  is irrelevant to delivery order (out-of-order responses land in their slot by
  txn_id; the chain dictates when data is delivered). This preserves in-order
  delivery to the shadow fetchBuf.
- **Discarded entries free on their response** (`_icache_buf_write_response`
  already does this at the `state == Discarded` branch): a stale response frees
  the Discarded entry — it never delivers data to the shadow buffer.
- **Discarded head advancement**: when a Discarded entry's response arrives,
  free it. If it was the head of its (old, draining) chain, advance that chain's
  head via `next`. The new chain's head is independent, so the new path is never
  blocked on the old drain (this is the "new chain on squash" decision).
- **Guard the bypass-pop**: `_icache_buf_pop_head` must not write data to the
  shadow buffer for a Discarded head (it should only free + advance). The
  existing `DataValid` guard already prevents this, but VERIFY the Discarded
  head that receives its response is freed (not delivered) before advancing.

**Why sound (state it in the review):** `txn_id = idx` is unique among
outstanding requests; a slot is reused only after its own response freed it
(Discarded entries are never reused before their response); in-order delivery
holds per chain (head-ordered pop); the new path is not blocked by the drain.

**Spec (`Fetch_Block_Spec.md` §2.6):** also update the squash bullet to state
the single-thread CL implementation: "mark all entries Discarded, allocate new
head; Discarded entries free on their (out-of-order) response; delivery is
head-ordered per chain."

---

## Revision round 4 — FTQ-peek-driven I-cache request (USER-AUTHORIZED design, 2026-08-28)

**Problem recap (verify-agent finding):** the v3.1 Discarded-drain fix is correct
and kept, but it exposes a pre-existing single-slot limit: `fetch_cl`'s
`_next_caller_icache_req` can carry only ONE request/cycle, yet
`_fetch_cache_line` (demand) and `_pipeline_icache_accesses` (linear prefetch)
can both issue in the same cycle (routine after squash). The second request
overwrites the first → a never-dispatched request's allocated entry leaks → all
slots leak → livelock. A multi-entry buffer would be a band-aid.

**User-authorized design (grill, 2026-08-28) — eliminate the linear prefetch,
drive the I-cache request from the FTQ peek:**

1. **StorageManager: add a second (peek) read port.** The peek port reads the
   SAME entry as the 1st read port (head) — it is a *duplicate/second read of
   head*, NOT next[head]. It has its OWN handshake interface so it advances at
   its OWN pace. The 1st port is coupled: if the 1st port's head tries to pass
   the peek port's head, the SM asserts an INTERNAL read-stall state and the 1st
   port's `rdy` DEASSERTS (head is read but not advanced) — stopping the 1st
   port from reading past the peek. When the peek port also advances (so both
   can move), read-stall is deasserted and the 1st port's head advances — all
   three actions (1st advance + peek advance + deassert) in the SAME cycle. The
   read-stall is INTERNAL to the SM; the caller sees only the deasserted `rdy`.
2. **A config parameter** decides whether the second (peek) port is actually
   used (enabled/disabled), so the SM remains generic (the FTQ/other SMs can
   leave it off).
3. **On squash/clear for a thread**: clear read-stall, and set the peek port to
   the SAME entry as the 1st port's new head.
4. **FTQ: expose the peek read interface** (a second read/peek of the head
   entry) + the read-stall to the fetch engine.
5. **Fetch (per_thread_fetch) issues the I-cache request from the FTQ peek**
   (the next block's `start_pc` → its line), so the I-cache request is ALWAYS
   the next FT's line — the decode-expected stream, INCLUDING non-sequential
   targets (branch targets) — replacing `_pipeline_icache_accesses`'s blind
   linear prefetch (which is WRONG when the next FT is non-sequential). One
   request source ⇒ no single-slot conflict.
6. **Keep** the v3.1 icache fixes (txn_id=idx, Discarded-drain, new-chain).

**Dispatch:** round-4 analyzer designs the full mechanism (SM 2nd peek port +
read-stall + config param + FTQ expose + fetch request-source switch), verifies
feasibility (FTQ head semantics, whether the peek can read the head as a second
read, the same-cycle three-action advance), then grill → implement.

### Round 4 — analyzer result (feasibility DESIGNED + full functional spec)

**Feasibility verdict: all four sub-mechanisms implementable + RTL-convertible.**
- SM 2nd port = pure-combinational second read of the SAME head entry, own
  handshake; fits the SM (peek never mutates; mutations centralized in
  `_compute_next`).
- Read-stall coupling = per-thread `_state_peek_head` + `peek_advance` +
  `@update_ff`-committed `_read_stall`; port-1 `rdy` deassert = combinational.
- Same-cycle 3-action = single commit-locus in `_compute_next` (no cross-
  `@update_ff` ordering); same-cycle count visibility via `_next_count` (same
  pattern as today's pop+insert).
- Config param `cfg_enable_peek_port` (default False) on the SM ctor — BPU-mode
  SMs (hist_buf/cPred/RAS/iPred) untouched.

**Design decisions (authorized):** peek lives on the SM RAW head (NOT the FTQ
`_head_reg` — bubble-immune, same-cycle-visible). On squash/clear: reset peek
to the new head + clear read-stall. Delete `_pipeline_icache_accesses`; the
fetch issues ONE request source/cycle — demand XOR peek(next FT start_pc line) —
deduped against the current line + `_icache_buf_has_pending`. v3.1 fixes kept
(txn_id=idx, Discarded-drain, new-chain; response path untouched).

**Non-sequential correctness gain:** the linear prefetch fetched
`buf_pc+blkSize` even when the next FT is a branch target (wrong line). The FTQ
peek fetches the ACTUAL next FT start_pc line (target when taken, end+instSize
when not-taken) — decode-expected stream, fewer wrong-line fetches + fewer
stale-response drains.

**Spec/ADR:** rewrite Fetch_Block_Spec §3.10/§4.2 (pipelined accesses → FTQ-peek
request), FTQ spec §1.2/§3.3 (1 read + optional peek port), Frontend spec §2.2
(SM 2nd port + read-stall). New ADR 0017 "FTQ-Peek-Driven I-Cache Request".
No supersession of 0015/0016.

**Flags:** (1) spec-gap — §3.10/§4.2 mandate the linear prefetch; must update
spec in lockstep with code. (2) hard decision — peek-on-raw-SM-head (chosen) vs
registered head; read-stall is a new cross-port SM contract, must stay
cfg-gated. (3) HW-friendly — 2 SRAM read addresses + per-thread stall reg +
1-bit arbiter. (4) dedupe peek line vs current line + has_pending.

### Recovery implementer (2026-08-28) — FULL CHAIN VERIFIED, one residual

**Fresh-copy stacked implementer (Bug A → Bug B → v3 → v3.1 → round-4) VERIFIED:**
- `rv64ui-v-add` PASS @37796 (was stuck/fail)
- `rv64uziccid-p-ziccid` PASS @7517
- `rv64ui-v-fence_i` PASS @48776; `rv64ui-p-fence_i` PASS @4799; `rv64ui-v-simple` PASS @36496
- branch-heavy `-p-` all PASS; SM 28 + FTQ 130 block tests PASS
- Plus one in-scope translation fix: ADR 0011 flush no longer drops
  `_pending_icache_resp` (dropping it orphaned Discarded entries).

**RESIDUAL — `rv64uziccid-v-ziccid` det=0+1 STILL TIMEOUT @200K:** livelocks at a
different site — the Sv39 `handle_fault` freelist-copy loop at kernel VA
`0xffffffffffe0246c` (PA 0x8000246c). Fetch re-visits it every ~3 cycles; ADR
0011 flush fires on EVERY committed store (`commit_cl.py:1718
if head.robhi_is_store`); the loop has 4 `sd` stores/iteration → each iteration
triggers icacheFlush + `_icache_buf_squash` + repeated squashes back to the loop
head; the loop-carried register never advances. **NEW mechanism (fetch/flush-
policy in store-heavy loops) — the plan's fetch/icache chain does not cover it.**
This is the "possible third bug" (kernel interrupt/loop dependency) flagged at
round-1. → grill the user on direction.

### lrsc RE-ANALYSIS (2026-08-28) — NEW-FETCH regression, NOT Plan 1

**Root cause (REFUTES the earlier "Plan 1 regresses test-5" attribution):** the
p-lrsc exit=11 failure is a NEW-FETCH regression. The new FTQ-bounded fetch
fetches the 6-inst SC-success loop as a TIGHT BURST (LRs dispatched 3-5 cycles
apart vs ~52 steady-state), so multiple loop iterations' LRs reach the LSQ and
query the forwarding CAM while older SC SQ entries are still
`eff_addr_valid=False` (DTLB pending). The CAM SKIPS untranslated stores
(`_forward_method` line ~789 `if not valid or not eff_addr_valid: continue`),
so the LRs see no overlap, don't stall, read STALE D-Cache → foo reaches 574
instead of 1024. Canonical WITHOUT Plan 1 fails identically (exit=11 @24712);
Plan 1 + new fetch PASSES v-lrsc (exit=1 @89733). Plan 1 is correct + kept.

**Revised mechanism (authorized for grill):** extend the ADR 0027 dynamic-
dependency to untranslated in-flight stores — when `_forward_method` scans a
valid, `!completed`, `!eff_addr_valid` store in range, return
`found_waiting_data=True` + `waiting_sq_idx` (the standard "load must not pass
a store with unknown address" rule). The LQ registers pending_producers++ /
stalled; when the store translates, `dependents_broadcast` →
`up_once_dependents_unstall` un-stalls it; the re-run forward query then sees
the translated SC (and with Plan 1 stalls via store_complete_notify, reading
D-Cache after the SC's write lands). Conservative (stall on all untranslated
older stores in range — overlap unknowable), HW-friendly (one CAM output +
existing un-stall), no new interfaces.

**Spec-gap:** LSQ_Block_Spec §3.3/§3.4 CAM skips eff_addr_valid=0 stores; the
"load blocked by untranslated older store" case is unstated (the §3.3 "LLSC
load (any overlap) → Stall + replay" implies it but no mechanism is specified).
**Validation:** p-lrsc, v-lrsc, AMO neighbors, + ziccid regressions.

### lrsc StoreSet analysis (2026-08-28) — StoreSet CAN'T be updated; ADR 0027 extension + un-stall fix

**StoreSet does NOT predict this loop's LR→SC** (all 3279 check_inst → False; SSIT
invalid), and CANNOT be updated without changing SC execution semantics: the
loop's SCs are `non_spec=True`, `nonSpecInstReady` NEVER fires (Commit gates it
on `iew_has_stores`, always True under the fetch burst), so the SC never runs
its store-on-load violation scan, so the training pair never reaches
StoreSetCL. **Verdict: updating StoreSet = deeper change; use ADR 0027's dynamic
dependency instead.**

**Three stacked causes:** (1) SC violation-scan never fires (training gap); (2)
CAM skips `!eff_addr_valid` stores → burst LR reads stale D-Cache; (3) stale
`sc_failed` never reset on insert → translated older SCs skipped at line 803
(defeats Plan 1 exclusion). Plus a DEADLOCK in the naive stall: the loop SC never
reaches `fsm='executed'` (non_spec pinned), so `dependents_broadcast` never
un-stalls a parked load.

**Proposed mechanism (3-part, composes with Plan 1 + new fetch):**
- (a) CAM: `_forward_method` — untranslated in-range older store →
  `found_waiting_data` + `waiting_sq_idx` (existing ADR 0027 branch).
- (b) Un-stall on the SC's TRANSLATE/WRITEBACK (not only `dependents_broadcast`):
  the loop SC never reaches `executed`, so un-stall at `set_phys_addr`/`translated`
  (must guarantee SC store data committed before LR re-reads D-Cache) or on the
  existing `store_complete_notify`.
- (c) Fix stale `sc_failed` reset on insert (separate pre-existing bug).
- StoreSetCL: NO change. Spec-gaps: untranslated-store-stall case (§3.3/§3.4),
  ADR 0027 un-stall contract for non_spec-pinned stores. Hard decision: un-stall
  at translate vs store-complete. Validation: p/v-lrsc, AMO neighbors, ziccid
  regressions.

### lrsc FINAL mechanism (2026-08-28, user-aligned) — load-commit gating via youngest-older-store SQ-index pointer

**Trade-off (user-accepted):** the pointer-gate holds the LQ (and thus load
commit) until the load's youngest older store actually WRITES BACK (in-order),
which is LATER than the violation check at translate — a small release-latency
cost. Simpler + more robust than a counter: one pointer, no count, no decrement
logic, correct by the in-order-WB property. GOOD TRADE-OFF.

**The mechanism (functional spec):**
1. **Non-spec store translates early.** `non_spec` (LSQ_Block_Spec §1.13/§2.2)
   gates only `canWB` + D-Cache writeback, NOT translation. Every store (incl.
   non-spec SC) runs its DTLB translate + **store-on-load violation scan** at
   translate-time. Fix the over-gate: `up_once_store_translated` currently
   skips non-spec stores (`if entry["non_spec"]: continue`) — keep that skip
   ONLY for the `canWB`/writeback portion, let the translate + violation scan
   run early.
2. **LQ entry records `youngest_older_store_sq_idx` (not seqnum).** At
   `insert_load`, record the SQ index of the youngest store before it (the SQ
   tail at dispatch), or `INVALID` if none. Single pointer, set at dispatch.
3. **In-order WB clears the pointer.** Stores WB in strict SQ-index order
   (spec §1 "in program order, serialized by storeInFlight"). When a store
   commits/WBs, it scans the LQ and clears to `INVALID` every load whose
   `youngest_older_store_sq_idx == this store's sq_idx`. Because WB is in order,
   the load's youngest older store committing implies ALL older stores have
   committed (thus translated + violation-checked) — one pointer suffices.
4. **Load commits only when `youngest_older_store_sq_idx == INVALID`.** A load
   with no older store (INVALID at dispatch) is never gated. A load with an
   older store cannot pop from the LQ head / commit until its pointer is cleared
   by the in-order WB scan.

**Why correct:** the pointer is per-LQ-entry (cheap, set at dispatch), cleared
by the in-order-WB store scan (a committing store naturally signals "everything
older than me is done"), independent of StoreSet prediction (the load waits on
its entire older-store window), and composes with early-translate (the store's
violation scan at translate is the backstop that squashes a stale read, while
the pointer-gate prevents the wrong commit — belt-and-suspenders). For the SC
loop: each LR waits until the previous SC commits; the SC translates early
(violation scan fires → no stale LR escapes); the SCs do commit (foo reaches
512), so no deadlock — just the intended serialization behind the SC.
Squash-safe: younger loads (and pointers) removed with LQ entries; squashed
stores gone before WB, so they never falsely clear a pointer.

**Validation:** p-lrsc, v-lrsc, AMO neighbors, ziccid regressions
(rv64ui-v-add, rv64uziccid-p-ziccid, rv64ui-p-fence_i).

**Spec/ADR to update:** LSQ_Block_Spec §3.3/§3.10 — add the rule "a load may
not commit past an uncommitted (not-yet-written-back) older store; the LQ
entry's youngest-older-store SQ-index pointer is cleared by the in-order store
writeback scan"; §1.13/§2.2 — clarify non_spec gates execution (canWB +
writeback), NOT translation (the violation scan runs at translate). New/amended
ADR documenting the mechanism + the trade-off.

### lrsc FINAL revision (2026-08-29) — non-spec release barrier = "SC at D-Cache WB head"

**User insight (correct):** the `nonSpecInstReady` gate on `iew_has_stores == 0`
is semantically wrong — `iew_has_stores` is a GLOBAL "any store pending WB"
signal (`storesToWB > 0`), not scoped to stores OLDER than the SC. The SC is
blocked on younger stores it has no ordering dependency on; in a store-producing
loop (the SC-success loop) the barrier never clears → SC never reaches
`executed` → `dependents_broadcast` never fires → the pointer-gate deadlocks.

**The correct release condition (user):** check whether the SC's SQ entry is at
the **D-Cache WB head** (`sq_idx == state_storeWBIt`). Because stores WB strictly
in SQ-index (program) order and the walk does NOT skip a `canWB` store, the SC
reaching the WB head implies ALL older stores have been written back — the
precise ordering barrier — while younger stores (higher indices) don't block it.
Spec-aligned: LSQ_Block_Spec §3.5 already uses "SC at SQ head before its packet
may send (`state_storeWBIt != state_sq_head → break`)".

**Mechanism:** replace the `not iew_has_stores` gate on `nonSpecInstReady` with a
check that the SC's SQ index == the D-Cache WB head (all older stores drained).
Keep the pointer-gate mechanism (LQ youngest-older-store-sq_idx + in-order-WB
clear) + the early-translate for non-spec stores. The SC then progresses →
`executed` → `dependents_broadcast` → the pointer-gate un-stalls correctly.
Update the spec: LSQ §1.13 / Commit §1.7 — non-spec release barrier = "SC at the
D-Cache writeback head (all older stores drained)".

### lrsc PLAN GAP (2026-08-29) — "stuck": the SC release path is NOT nonSpecInstReady

The SC-at-WB-head mechanism was faithfully translated but does NOT fix p-lrsc
(deadlock persists). Traces proved the mechanism's premise wrong:

1. The SC's `canWB` is set by **`commit_stores`** (normal retirement), NOT by
   `nonSpecInstReady` — Commit's non-spec branch never fires for the SC in the
   burst. The gate change is moot.
2. The SC's `non_spec` stays True → parked at `fsm='translated'` → never
   `executed` → `dependents_broadcast` never fires.
3. The loop's LRs have `pending_producers=1` (StoreSet-predicted SC) and un-stall
   ONLY via `dependents_broadcast` — never fires → deadlock.
4. The one variant that broke the deadlock (clearing `non_spec` at
   `commit_stores`) exposed a **squash double-free** (SC dest phys reg freed
   twice) — a deep squash/rename/SC-writeback interaction.

**Verdict: STUCK — the complete lrsc fix needs THREE coordinated changes**
(walk-hold so WBIt stays at the SC; load-side barrier for non-spec LRs; clearing
`non_spec` at `commit_stores` so the SC reaches `executed`) PLUS a squash
double-free fix. This is beyond the authorized plan. Re-dispatch the analyzer
with this diagnosis. Copy: sa-vv-lrsc-pymtl3 (current state kept for
inspection; the commit_stores non_spec clear is reverted to avoid the
double-free).

### lrsc ROOT-CAUSE resolution (2026-08-29) — the non-spec gate is in the IQ, not the LSQ

**The real blocker:** the SC's `non_spec` gate is at the **IQ issue** (`mem_iq_cl.py:922`
`if not entry_sq and entry["is_non_spec"]: continue`; `iq_cl.py:518` SC/AMO
dual-register handling), NOT in the LSQ translate. The IQ refuses to issue a
non-spec store, so its STA never fires → DTLB never issued → `eff_addr_valid`
stays False → the LSQ writeback `is_sc` gate holds it forever → never
`executed` → `dependents_broadcast` never fires → StoreSet-predicted LRs
(`pending_producers=1`) never un-stall → deadlock. The SC-at-WB-head fix was at
the wrong layer.

**The fix (user-aligned): MOVE the non-spec gating from the IQ to the LSQ.**
- IQ: remove the `is_non_spec` issue skip + the SC/AMO dual-register non-spec
  handling — issue SC/AMO stores like normal.
- LSQ: the SC executes/translates normally (DTLB → `eff_addr_valid=True` →
  violation scan at translate → the burst-LR race caught), but its D-Cache
  writeback is held by the existing `is_sc` reservation check + a
  `non_spec`-held writeback until `nonSpecInstReady` clears it (via
  `non_spec_release` → `canWB`). One owner (LSQ, spec §1.13). Translation is
  non-spec-safe; the writeback stays non-spec-gated.

### lrsc PLAN GAP #2 (2026-08-29) — STUCK at the squash double-free

The implementer CORRECTED the plan's premise (the SC's IQ `is_non_spec` is
FALSE — pyisa Sc_w/Sc_d set IsSC, not IsNonSpeculative; the IQ gate was never
the blocker). The REAL blocker + the wall:

1. **Real blocker = the LSQ FSM gate**: `sq_store_cl.py up_once_store_translated`
   `if entry["non_spec"]: continue` parks the SC at `fsm='translated'`, never
   reaches `executed` → `dependents_broadcast` never fires → StoreSet-predicted
   LRs (`pending_producers=1`) never un-stall → deadlock (foo stuck at 63).
2. **The wall = squash double-free**: letting the SC reach `executed` un-stalls
   the LRs + the loop advances, but the changed prediction pattern causes more
   squashes → the SC's dest phys reg is freed TWICE — via FIP (squash Phase-3
   walk) AND via commit (`commit_free_list` old-mapping free) → FreeList
   DOUBLE-FREE. A deep squash/rename/SC-writeback interaction, beyond the plan.

**The complete lrsc fix needs TWO mechanisms**: (a) let the SC reach `executed`
(remove the LSQ `non_spec` FSM gate — the real site, keyed on `is_sc`), and
(b) fix the SC's phys-reg double-free under squash (FIP vs commit old-mapping).
Both necessary; (b) is a separate deep bug. Copy: sa-vv-lrsc-pymtl3 (reverted
to pre-task baseline).

### lrsc DOUBLE-FREE analysis (2026-08-29) — mechanism confirmed, trigger NOT exercised

The analyzer CONFIRMED the ROB-status-gated classification is the correct
safeguard (the squash-walk FIP free classifies by seqnum, not the ROB's
`is_squashed`/`squash_seq`; a live reg freed via FIP while its map entry
survives → commit frees it again → double-free). But the trigger was NOT
reproduced: 0/3902 FIP pushes had seqnum-vs-ROB disagreement, 0/6551 freed an
unmarked entry, no FIP-full stall. The double-free is a LATENT bug (a
FIP-full + superseding-squash race), not the current lrsc failure.

**REFRAming — the current lrsc failures are LR/SC SEMANTIC bugs, not the
double-free:** canonical -p- lrsc FAIL exit=11 (test_5 atomic counter, the
burst-LR stale-read); canonical -v- lrsc FAIL exit=7 (test_3 SC-after-failed-
SC); the lrsc copy TIMEOUTs (SC release-barrier livelock). No FreeList
double-free fires in any current run.

**Proposed (latent-hardening) fix:** gate the squash-walk Phase-3 classification
on the ROB's `is_squashed`/`squash_seq` (payload carries it;
`phase3 = (not is_squashed) or (squash_seq == current)` to handle the
marking-lags-emission cycle; keep `allocated_new`). Robust to seqnum staleness.
Spec-gap flag: the spec's Phase-3 predicate is `seqNum > SQ` only; the ROB-
authority gate is absent → spec amendment recommended if adopted.
