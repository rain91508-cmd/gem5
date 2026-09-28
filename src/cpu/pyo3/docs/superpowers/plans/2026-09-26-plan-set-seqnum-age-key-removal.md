# Plan-set: seqnum age-key removal (the three residual functional age compares)

**Date:** 2026-09-26
**Origin:** the Phase-4 closeout grep audit
(`2026-09-25-plan-set-seqnum-p6-p8-feasibility.md` §"PHASE 4 CLOSEOUT AUDIT")
found five residual *functional* seqnum sites. Two were by-design (P2 equality
identity, P3 recycled-slot guard). The other three are **functional 48-bit
seqnum age compares** and are the subject of this plan-set:

| | Site | Predicate today |
|---|---|---|
| **A** | `commit_cl.py` IEW-squash age guard | `iew.ic_squash_seqnum[tid] <= rob_resp.rob_youngest_seqnum[tid]` |
| **B** | `lq_core_cl.py` store→load violation scan | `entry["seqnum"] <= pending_violation_store_seq` and `entry["seqnum"] < violator_seqnum` |
| **C** | `lsq_parent_cl.py` same-cycle pending-insert guard | `pending_insert_store_seqnum < pending_insert_load_seqnum` (×2) |

**Goal:** re-key all three onto narrow, HW-translatable keys, so the fetch
seqnum is diagnostic-only end-to-end. **Non-goals:** the P2/P3 equality sites;
the trace/gold-diff seqnum payload (stays); two unrelated defects filed in §7.

**Key background.** P7 (`o3_control/adr/0010-p7-squash-positions-robidx.md`)
established the sanctioned position key: `alloc_no = gen * max_e + idx`, a
counter of modulus `4 * max_e` that wraps `11 -> 00`; ordering it requires the
wrap-aware half-range rule `0 < ((x - y) mod 4*max_e) < 2*max_e`, exact only
while the true distance is `< 2*max_e`. At `ROBSize=192`, `MaxThreads=1`
(`params.py`) that is **2-bit gen + 8-bit idx = 10 bits, modulus 768, half 384**.

**The decisive finding of the analysis: almost all the plumbing already
exists**, so these are payload/register deltas, not new buses:

| Fact (verified) | Evidence |
|---|---|
| `ROBReadHeadResp` already exports the full position window: `alloc_count_per_thread`, `max_entries_per_thread`, `last_retired_alloc_no_per_thread`, `alloc_ptr_per_thread`, `gen_per_thread` | `commit_rob_ifc.py:176-196` |
| LQ and SQ entries already carry the ROB allocation position | `lq_core_cl.py:1369`, `sq_store_cl.py:1449` |
| Both LSQ pending-insert slots already carry it | `lsq_parent_cl.py:802,891` (from `dispatch_cl.py:920-928`) |
| `violation_check` payload is the *only* thing B needs extended (SQ push buffers exist) | `lq_core_cl.py:986-1008`, `sq_store_cl.py:602-609,2044-2059` |
| Dispatch knows the within-bundle order (`view_idx`, `dispatch_cl.py:785-789`) but does **not** forward it; no `dispatch_slot` field exists anywhere | grep negative |

---

## 1. Site A — commit's IEW-squash age guard

**What it protects.** gem5 `squashedSeqNum <= youngestSeqNum`
(`src/cpu/o3/commit.cc:783-818`; CL ownership in ADR 0001): after Commit accepts
an *older* squash, `youngest` is lowered to that boundary
(`rob_cl.py:2196-2200`); a *younger* request arriving later must not overwrite
it, or the recovery boundary (`_state_squashed_pos`, `rob_cl.py:2247`), the
invalidation walk stop (`:2252-2260`) and `bc_commit_pc` are corrupted. Stale
requests are reachable: IEW re-presents `iew_to_commit` after a redirect
(`iew_cl.py:1145-1173`) and the IEW block does not skip on
`commitStatus == ROBSquashing` (`commit_cl.py:1122-1128`). The guard is the
**sole** age filter on that path — not redundant with the ROB squash step, the
`reclaimed` bit, `_p7_boundary_pos`, or the SRE/walk predicates. A failing
request is dropped silently (no else branch; `_pending_iew` is cleared
unconditionally at `commit_cl.py:1365`).

**Design (recommended).** Add `_state_youngest_pos[tid]` in the ROB — a 10-bit
position plus a valid bit — mirrored at the same three sites as
`_state_youngest_seqnum`: insert (`= alloc_count_new - 1`, `rob_cl.py:2627`),
`rob_squash_req` (`= the boundary_pos already computed at `rob_cl.py:2216-2237`
with the `last_retired_alloc_no` empty-ROB fallback), and the same-cycle
squash-vs-insert priority (`:2614-2620`). Export it as one more
`List[int]` field on `ROBReadHeadResp` (the response already carries the whole
window → **no new port/message**). Commit hoists the existing `_p7_boundary_pos`
above the guard and accepts iff

```
valid and 0 < ((youngest_pos - ic_squash_pos) mod 4*max_e) < 2*max_e
```

**Soundness (wrap).** Both operands are pinned inside one ROB window:
`youngest_pos` is at most `max_e` behind `alloc_count` (it is either the last
insert — distance 1 — or a boundary pinned by F1
`last_retired <= boundary <= alloc_count`), and `ic_squash_pos` derives from a
live entry (age `< count <= max_e`). Mutual distance `< 2*max_e`, i.e. half the
modulus. Add an assert `(alloc_count - youngest_pos) mod 4*max_e < 2*max_e`
mirroring F2. Keep `_state_youngest_seqnum` as the diagnostic payload.

**HW cost:** ~11 flops/thread, +10 bits on an existing combinational response,
one 10-bit subtract + range compare, one update mux reusing the existing
squash/insert arbiter. **No new messages.**

**Rejected alternatives.** (b) Reuse the existing `_state_squashed_pos`
watermark + `alloc_count`: cannot distinguish "no allocation since the squash"
from "exactly one", and taking a wrap-aware max leaves the window *more
permissive* than gem5 after a `squashAll`-empty. (c) Drop the guard and gate
upstream on commit status: the guard's job is not covered by the status gate
(a stale pre-trap mispredict can resolve during `ROBSquashing`), and IEW's
fire-and-forget `iew_to_commit` (no `rdy` check, `iew_cl.py:1171-1173`) is a
pre-existing lost-pulse hazard that a hold/retry design would have to fix
first — a cross-block change needing its own ADR (§7).

## 2. Site B — the LQ store→load violation scan

**What it does.** At a store's successful translation (`sq_store_cl.py:1730-1747`,
which re-fires on TLBI re-translation too), SQ pushes
`violation_check(store_pa, store_size, sq_idx, store_seqnum, store_pc, tid)`;
LQ walks its ring and flags the oldest overlapping **younger** load as the
squash point. The two seqnum compares are (a) the "younger" filter and (b)
oldest-wins. Spec: LSQ §3.4 Stage C / §3.7 / LQCoreCL §1.3+§3.3.

**Design (recommended).** Walk the LQ **from the ring head forward** (the LQ
ring is allocated and freed in program order, so valid entries appear in
program order — squash holes are simply skipped), and take the **first**
overlapping match; positionally, first-match *is* oldest-wins. The age
predicate becomes two-case:

- **store not yet committed** (`canWB == 0`): candidate iff
  `0 < ((load.alloc_no - store.alloc_no) mod 4*max_e) < 2*max_e`.
- **store committed** (`canWB == 1`, the TLBI re-translation path): every valid
  LQ entry is younger, so no age test at all.

Transport: extend the `violation_check` payload with the store's `alloc_no` and
`canWB` (add two parallel arrays to the existing `pending_violation_push_*`
buffers, `sq_store_cl.py:602-609`). **No new per-entry storage, no new counter,
no new port.**

**Soundness.**
- *Case 1.* The scan runs at store execute/translate, so the store has not
  retired; every scanned load is a live LQ entry, hence uncommitted, hence also
  live in the ROB. Both positions sit inside the live ROB window, whose size is
  `<= max_e = 192 < 2*max_e = 384`. Exact. (The non-adjacency caution — non-memory
  instructions between them occupy ROB slots — only *shrinks* the margin below
  `max_e`; a raw `rob_idx` compare would be unsound because its modulus is
  `max_e`, which is why `alloc_no`'s 4× modulus + 2-bit generation is what makes
  this work.)
- *Case 2.* In-order commit frees LQ entries up to the retiring head position,
  and the store's `canWB` is set by the same commit's `commit_stores(ret_pos)`
  (`sq_store_cl.py:3255-3270`, matching `commit_loads(retire_pos)`). Any load
  older than the store has a position `< store position <= ret_pos`, so its LQ
  entry is already popped. Therefore all *valid* LQ entries are younger — the
  `valid` guard alone is the age filter. Add an assert for this (see below).

**HW cost:** +10 bits and +1 bit on the SQ→LQ violation payload, two parallel
push arrays, one subtract + range compare. Zero new storage in the LQ.

**Rejected alternatives.** (i) The spec-shaped `lqIt` ring snapshot
(LSQ §2.2): a store's snapshot can be **lapped** by tail reuse under squash
churn — the exact malformed-ring failure that previously cost 30 missed
violators in `rv64ui-p-sh` test 22 (`lq_core_cl.py:2092-2111`). (ii) A dedicated
per-LSQ program-order ticket: unsound as stated — tickets are monotone and
never recycled, so squash-and-refetch epochs let a live younger load's ticket
exceed the half modulus. Sound only if tickets are recycled per slot, which is
(i) again.

## 3. Site C — the same-cycle pending-insert guard

**What it does.** Dispatch can present one load insert and one store insert for
the same thread in the same cycle (single-slot `rdy()` per type; Dispatch breaks
the batch if blocked — `lsq_parent_cl.py:819,917`, `dispatch_cl.py:830-848`).
The guard asks only "which of the two is older in program order", and uses it
to (i) include the pending store in the load's SQ forward scan and (ii) decide
the load's `youngest_older_store_sq_idx`.

**Decisive invariant:** the two compared inserts are **always same-cycle,
same-thread** (both `pending_insert_*` slots are consumed and cleared in the
same tick: `M(s.insert_load) < U(up_process)`, `lsq_parent_cl.py:2119-2120`;
`processed` flags at `:1365/1427`; the G2 grill states the scope explicitly at
`docs/superpowers/plans/2026-08-12-plan-set-timeout-characterization.md:58-65`).
So a within-batch key is sufficient. AMO / plain-aq-load pairs call both inserts
for the *same* instruction (equal key → excluded, matching today's strict `<`).

**Design (recommended):** reuse the already-present
`pending_insert_{load,store}_alloc_no`
(`lsq_parent_cl.py:802,891`) with a plain `<`. Same-cycle pairs are adjacent
positions, so no wrap rule is needed. Requires extending P7's "missing position
= loud error" policy to Dispatch's `head_alloc_no` default-0
(`dispatch_cl.py:920-925`) — otherwise a memory op could silently key on 0.

**Alternative (contestable):** a 3-bit `dispatch_slot` taken from Dispatch's
`view_idx` (`dispatch_cl.py:785-789`). Purely within-batch, no counter, no wrap,
and it generalizes if the LSQ pending slots are later widened to `MaxWidth`
(Dispatch spec M1 recommends this). Costs 2×3 payload bits + 6 flops of pending
state + a spec interface edit; loses the "one position key everywhere" story.

## 4. Spec / doc amendments required (the STOP-rule items)

1. **Commit spec** §1.2 (add `rob_youngest_pos[MaxThreads]`), §3.7 (replace the
   comparison).
2. **ROB spec** §1.6 / §3.5.1 / §6.3 (add the `youngest_pos` write and reset,
   next to `youngest_seqnum`).
3. **LSQ spec** §1.1 (`violation_check` gains the store's position + committed
   flag; the refined insert signatures are *also* stale — they omit the
   `rob_idx`/`alloc_no` Dispatch has passed since P1/P7), §3.4 Stage C
   (`le.seqnum < violator.seqnum` → the position predicate and the
   walk-from-head first-match rule), §3.7, LQCoreCL §1.3/§3.3.
4. **LSQ spec §2.1 / §3.3 same-cycle rule:** the spec defines `sqIt` /
   `youngest_older_store_sq_idx` from the *committed* `state_sq_tail`, which
   structurally **excludes** a same-cycle pending store — the code's
   `sq_head += 1` extends beyond the written spec. The same-cycle ordering rule
   must be written down.
5. **New ADR** (recommend `o3_execute/adr/00XX-seqnum-age-keys-positions.md`):
   records that age/order comparisons use allocation positions or LQ
   deallocation order, never seqnums; carries the two soundness arguments and
   their asserts; and cross-references ADR 0010. (An extension of ADR 0010 was
   the alternative — rejected because this covers three blocks and introduces a
   *new* invariant: "LQ deallocation order is program order ⇒ a committed
   store's valid LQ entries are all younger".)

## 5. Verification & gate

- **Asserts to add:** (a) ROB `(alloc_count - youngest_pos) mod 4*max_e < 2*max_e`;
  (b) LQ `0 <= Δ < 2*max_e` on the uncommitted path, plus the case-2
  "committed ⇒ all valid LQ entries younger" check.
- **Block tests:** LQCore (~6 call sites pass `store_seqnum=` today, e.g.
  `test_lq_core_cl.py:71-76,117-184,225-255`; `test_violation_detected_on_overlap`
  currently relies on `5 > 2`), LSQParent (`:670-682,705,829,870`),
  SQStore (`:716-733,1388-1419` capture args generically — mostly arity-safe),
  Commit/ROB for site A. New tests: older-load-not-a-violator,
  oldest-live-wins, wrap at `4*max_e`, distance-`>= max_e` assert, and the
  committed-store re-scan case.
- **ELF gate (local):** `rv64ui-p-add` / `-bne` / `rv64mi-p-illegal` /
  `rv64ua-p-lrsc` cycle-exact vs the recorded baseline (add 2453 / bne 2482 /
  illegal 4575 / lrsc 19290, `PYTHONHASHSEED=1`, seed 42, both schedules — the
  same harness used for the Phase-4 re-gate), plus `rv64ua` 19/19 and `rv64ui-p`
  48/48. **Open question (§6 Q7):** none of these four is chosen to stress the
  store→load violation path; if the remote farm is the only place with a
  memory-ordering suite, say so and I will keep the local gate as the
  cycle-exact baseline only.

## 6. Decisions adopted by default — CONTESTABLE (grill)

| # | Question | Recommended | Alternative |
|---|---|---|---|
| Q1 | Site A mechanism | **(a)** new `youngest_pos` register + half-range compare (no new port, ~11 flops) | **(b)** drop the guard + make IEW hold/retry (fixes the lost-pulse hazard too, but a cross-block ADR) |
| Q2 | Site B mechanism | **(a)** `alloc_no` half-range + walk-from-head first-match, two-case predicate | **(b)** spec-shaped `lqIt` ring snapshot (re-imports a lost invariant); **(c)** per-LSQ ticket (~1 K flops) |
| Q3 | Committed-store re-scan (the one genuine soundness risk) | **(a)** rely on the LQ-deallocation invariant (all valid entries younger) + assert | **(b)** keep a position compare and make `Δ >= 2*max_e` a loud error |
| Q4 | Site C key | **(a)** reuse `pending_insert_*_alloc_no` (zero plumbing, one key concept) | **(b)** 3-bit `dispatch_slot` from `view_idx` (smaller HW, no counter; new interface field) |
| Q5 | ADR shape | **new ADR** covering all three + the LQ-order invariant | extend ADR 0010 |
| Q6 | Change-set shape | one plan-set, **three sequential merges ordered C → B → A** (zero-plumbing first, new-ROB-state last), gated as one | single combined change |
| Q7 | Gate scope | local 4-ELF cycle-exact + `rv64ua` 19/19 + `rv64ui-p` 48/48; memory-ordering coverage on the remote farm | name a local litmus/`-sh` ELF to add |

Nothing is implemented yet. Adopted-by-default means the plan is written as if
the recommended column wins; say the word and any row flips.

## 7. Filed separately (NOT in this change)

1. **Spec inconsistency:** LQCoreCL §3.3 requires "completed loads only" for the
   violation scan; LSQ §3.4 Stage C and the code explicitly do **not** filter on
   `completed`. Pre-existing; needs its own ruling.
2. **IEW lost-pulse hazard:** `up_mispredict` calls `iew_to_commit` without
   checking the sink's `rdy` and clears `pending_mispredict` unconditionally
   (`iew_cl.py:1171-1173`) — a squash can be silently dropped. Pre-existing and
   independent of seqnum; becomes in-scope only if Q1 flips to (b).
3. **Dead seqnum plumbing** (WB `state_squash_max_seqnum`, WB/dispatch
   `state_squash_boundary`, iew's inert `max_sn`): harmless; pruning the WB
   state rewrites 12 WriteBack block-test assertions.
4. **Multi-retire commit bandwidth** (P6/ADR 0008) and the **checkpoint-trimming
   hazard** (P8) — already filed elsewhere.

## 8. RULINGS AND EXPERIMENT LOG (2026-09-26, after user direction)

### Ruling C — ACCEPTED
Site C uses the already-present `pending_insert_{load,store}_alloc_no` with a
plain `<`. §6 Q4 → (a).

### Ruling A — "convert it to an assertion and see if it ever fires": DONE. **It fires.**
Instrumented copies: `sa-seqnum-ageA-pymtl3` (probe counters + env-gated trace
at the guard, plus `SEQNUM_AGE_A_ASSERT` for a hard raise) and
`sa-seqnum-ageA2-pymtl3` (adds `SEQNUM_AGE_A_FORCE_ACCEPT` and a ROB-side probe).

- **The guard is reached and does reject requests.** Full sweep
  (`rv64mi-p` + `rv64ua-p` + `rv64ui-p` + `rv64ui-v`, 144 real ELFs; `.dump`
  files are not ELFs and are excluded): **8 999 guard evaluations, 4
  rejections**, in four tests — `rv64mi-p-ma_fetch` (12 checks / 1),
  `rv64mi-p-pmpaddr` (6 / 1), `rv64ui-p-bge` (41 / 1), `rv64ui-p-blt` (32 / 1).
  All four PASS. Every `rv64ua-p-*` and every `rv64ui-v-*` test: 0 rejections.
  Rejection rate ≈ 0.04 %, and the occurrence is **schedule-sensitive**: the
  instrumented build of `rv64ui-p-bne` showed 1 rejection at 20 checks, while
  the sweep's build shows 33 checks / 0 — so 4/8999 is a *lower bound* on
  observed occurrences, not a property of the tests.
- **The instrumentation is NOT schedule-neutral (caveat on the whole sweep).**
  Adding state to `commit_cl.py` shifts the model's schedule: the
  un-instrumented copy `sa-seqnum-clean-pymtl3` **PASSes** `rv64ui-p-ld_st` at
  4467 cycles, while `sa-seqnum-ageA-pymtl3` **times out** at 12000 *even with
  the probe env var off*. So the sweep's 4 TIMEOUT + 1 ERROR
  (`rv64ua-p-amomax_w`, `rv64ui-p-ld_st`, `rv64ui-v-ld_st`, `rv64ui-v-ma_data`,
  `rv64ui-p-st_ld`) are **probe artifacts, not pre-existing failures** — all
  five PASS on canonical (st_ld 1993, ld_st 4467, amomax_w 1100). This also
  reconfirms the known schedule fragility (a separately filed concern).
- **Rejections confirmed on canonical with ZERO code change**, by counting the
  pre-existing debug prints (`BGE_DEBUG` → `[CMT_IEW_SQUASH]` = evaluations;
  `DF_TRACE_P175` → `[CMT_SQUASH] src=iew` = accepts; rejections = difference):
  `rv64mi-p-pmpaddr` 6 checks / **1 rejection at the identical 1185 cycles** as
  the instrumented copy (same schedule — independent confirmation),
  `rv64mi-p-ma_fetch` 12 / **1**, and `rv64ui-p-bge` 40 / 0, `-blt` 31 / 0,
  `-bne` 33 / 0, `-beq` 31 / 0. So the guard fires on canonical too, and the
  *occurrence* is schedule-dependent (bge/blt reject on one schedule, not
  another).
- **So an assertion is NOT viable** — `SEQNUM_AGE_A_ASSERT=1` would abort
  those runs. The condition is not dead.
- **But the rejection is behaviorally inert.** On `sa-seqnum-ageA2-pymtl3` with
  `SEQNUM_AGE_A_FORCE_ACCEPT=1` (guard forced to accept), all three observed
  dropping tests are **cycle-identical** to baseline and still PASS:
  ma_fetch 1809/1809, pmpaddr 1131/1131, bne 2095/2095. The rejected request is
  a late/redundant duplicate whose boundary covers nothing new.
- **Interpretation.** The user's intuition is right in *effect* — the SRE
  issue-time discard means a squashed instruction never resolves, so a younger
  duplicate squash is harmless — but not literally (the condition does occur).
  Conclusion: keep an equivalent check, but as a **position compare**
  (Design A), not an assert. Deleting the guard outright is also defensible
  (force-accept is cycle-identical) but that claim needs the full force-accept
  sweep, since the evidence currently covers only the tests that dropped.

### Ruling A addendum — root cause of ONE FIRE, traced (`rv64mi-p-pmpaddr`)
Two adjacent events from the instrumented copy (commit-side `[AGE_A]` /
`[AGE_A_SQ]` plus ROB-side `[AGE_A_ROB]`):

```
cyc=1150 misp=1 sn=2415 misp_rob=53 next_pc=0x80000040 youngest=2422 rej=0
         -> accepted, src=iew; ROB processes sn=2415 rob_idx=53 prev=False
cyc=1154 misp=1 sn=2418 misp_rob=56 next_pc=0x80000030 youngest=2415 rej=1
         -> REJECTED: 2418 > 2415   <-- the fire
```

**Why it fires.** `_state_youngest_seqnum` is **not** "the largest seqnum present
in the ROB" — it is the **speculation boundary**. The ROB sets it to the inserted
instruction's seqnum at insert (`rob_cl.py:2616-2620`) and **lowers it to
`squash_req.seqnum` on every accepted squash** (`rob_cl.py:2200`). So immediately
after the cyc-1150 squash at boundary 2415, `youngest = 2415` even though the
slots above 53 still physically hold the (now squashed) entries 2416-2418+
awaiting the free-walk. A second, *younger* mispredict from the same wrong-path
window then arrives naming 2418 > 2415, and the guard rejects it.

**Why a request for a squashed instruction exists at all.** The SRE discards
*un-issued* IQ entries at issue time, but B2 (slot 56, sn 2418) had already
**issued and executed before** the 2415 squash was accepted, so its mispredict
was already in flight through WB→IEW→commit. The trace shows the delivery gap
directly: `ac` and `tail` are **unchanged** between cyc 1150 and 1154 (445 / 61)
— no ROB insert happened in between — so 2418 cannot be a valid member of the
ROB; it is residue of the pre-squash wrong-path stream. The commit-level guard
covers exactly this residue, which the issue-time SRE discard cannot reach.

**Why rejecting is correct, and why force-accept was inert.** Accepting would
move the boundary *forward* (2418 instead of 2415) — a weaker squash plus a
redirect to a wrong-path target, the failure gem5's `squashedSeqNum <=
youngestSeqNum` invariant exists to prevent. In this instance the entries in
`(2415, 2418]` were already invalidated, so the weaker boundary changes nothing
observable — which is exactly why the forced-accept run was cycle-identical. So
the guard is **not dead**: it fires on genuine stale duplicates, and its
protective value is unobservable only because the stale region happens to be
empty in the cases seen so far.

**Consequence for the design.** The check is a *speculation-boundary* comparison,
not a plain "is the slot live" test. Its position form must therefore compare
against the ROB's **youngest position** (Design A's `youngest_pos`) — an
`is-live`-style test against the oldest live position would be the wrong
predicate. This strengthens the case for keeping the check as a position compare
rather than deleting it.

### Ruling A addendum 2 — "if 2415 is squashed, why isn't 2418 cancelled?"
Because the cancellation had **not reached WriteBack yet** when 2418's mispredict
was already reported. Adding a WB-side probe to the same trace shows both reports
carrying an **unset** squash window:

```
[AGE_A_WB] sn=2415 rob=53 sq=False an=437 wpos=None wmax=None bnd=0
[AGE_A]    cyc=1150 sn=2415 youngest=2422 rej=0     -> accepted (boundary 2415)
[AGE_A_SQ] cyc=1150 src=iew sn=2415 rob_idx=53
[AGE_A_ROB] req_rob_idx=53 count=8 ac=445 tail=61 lr=436 sn=2415
[AGE_A_WB] sn=2418 rob=56 sq=False an=440 wpos=None wmax=None bnd=0
[AGE_A]    cyc=1154 sn=2418 youngest=2415 rej=1     -> REJECTED (the fire)
```

`sq=False wpos=None wmax=None bnd=0` on the 2418 line means WB's
`state_squash_pos` / `state_squash_max_pos` / `state_squash_boundary` were still
unset — the 2415 squash, accepted in commit at cyc 1150, had not yet propagated
commit → backward-control bus → IEW → WB. WB therefore had no way to classify
2418 as wrong-path.

WB has two wrong-path gates and **neither covers this case**:
1. the **prescan** marks only *younger siblings inside the same cycle's*
   completion buffer as it picks the oldest mispredict — 2415 and 2418
   completed in **different cycles**, so 2418 was never a sibling to be marked;
2. the **squash window** test (`state_squash_pos < alloc_no <= state_squash_max_pos`)
   only discriminates after the commit-side squash has landed in WB — 4 cycles
   late here.

So a wrong-path mispredict report that is already in flight can reach commit
*after* the boundary that should have cancelled it. **Commit's age guard is the
only stage that sees the report after the boundary is known — it is the last line
of defence.** This is the precise reason the guard exists and cannot be replaced
by either the SRE issue-time discard (covers un-issued IQ entries only) or WB's
window (timing-dependent).

### Ruling A addendum 3 — YES, the SRE boundary lands late (IQ-issue probe)
Adding a probe to the IQ issue check (`int_iq_cl.py`, the `best_idx` claim site)
prints the entry's seqnum, the issue-time squashed verdict, and the SRE state it
saw. One squash (`src=iew`, sn=2339, boundary position 436) is captured
mid-landing:

```
[AGE_A_IQ] sn=2343 rob=56 sq=False sre_id=0 st=1 bnd=0        <- ESCAPES
[AGE_A_ROB] req_rob_idx=52 prev=False count=8 ac=444 tail=60 lr=435 sn=2339
[AGE_A_IQ] sn=2344 rob=57 sq=True  sre_id=0 st=2 bnd=436      <- caught
[AGE_A_IQ] sn=2346 rob=59 sq=True  sre_id=0 st=-1 ... was=True
[AGE_A_IQ] sn=2345 rob=58 sq=True  sre_id=0 st=-1 ... was=True
[AGE_A_IQ] sn=2418 rob=60 sq=False sre_id=0 st=1 bnd=0        <- new (redirect) epoch
```

`st=1 bnd=0` is a DISPATCHING SRE with no boundary — the squash has not reached
the IQ shadow yet; `st=2 bnd=436` is the SQUASHING SRE after it lands; `st=-1
was=True` is the SRE already recycled with the sticky `was_squashed` flag carrying
the classification (the ADR 0034 recycle-race fix working as designed). So:

- **The SRE becomes effective 1-2 instructions (~2 cycles) after commit accepts
  the squash.** The instruction *immediately behind* the squashing one issues
  inside that window and executes for real; the following ones are caught. The
  SRE set path is commit accept → ROB squash step (cycle edge) → IEW fan-out →
  IQ shadow, i.e. `>= 2` cycles by construction, and ADR 0034 is a **lazy**
  squash by design (no per-entry walk).
- The escapee then must be killed downstream. In this case it was a non-branch,
  so harmless (no mispredict to report). When an escapee *is* a branch and its
  report is generated before WB's window is set (the addendum-2 case), only
  commit's age guard can classify it.
- Caveat: the IQ-probe build **does not** reproduce the drop (schedule shifted
  again — 1185 → 1154 cycles), so this excerpt and the addendum-2 excerpt come
  from different executions. Each is directly evidenced; the mechanism ties them
  together (SRE lag → escapee executes → WB window too late → guard rejects).

**Net answer to "are the SREs set too late to cancel the following branches?" —
yes, by about two cycles / one instruction.** That is inherent to the lazy-squash
design, not a defect: no issue-time mechanism can cover an instruction that
issues before the squash it would be covered by exists or lands. The residue is
handled downstream, and commit's age guard is the backstop.

## 9. Design A′ — user proposal: replace the seqnum compare with an SRE cancel test

**Proposal (user):** at commit, instead of `ic_squash_seqnum <= rob_youngest_seqnum`,
test the incoming squash report against the SRE union exactly as the IQ does
("SRE cancel test"); and note that the SRE-setting path and the mispredict-report
path are similar enough that by the last step of mispredict reporting the previous
SRE update is already applied. **Verdict: FEASIBLE, and arguably more faithful than
Design A. Three items must be decided/verified (§9.4).**

### 9.1 What already exists (verified)

| Fact | Evidence |
|---|---|
| The ROB publishes a **combinational read of the SRE list**: `rob_sre_query` → per-thread `{sres:[{state, boundary, boundary_pos}], alloc_count, tail_ptr, max_entries}`, always-ready | `rob_cl.py:1730-1786` |
| It is **already aliased up** through control → IEW → IQ | `o3_control_cl.py:225`, `iew_cl.py:737`, `iq_cl.py:90,754`; composition `o3_core_cl.py:186` |
| Commit does **not** have the alias → one composition line + a `CallerIfcCL` declaration are needed | grep: no `rob_sre_query` in `commit_cl.py` |
| The ROB-internal predicate `_in_sre_union(tid, pos)` = `∃ SRE: state==2 ∧ boundary_pos < pos <= youngest_pos` already exists (unexposed, used 5×) | `rob_cl.py:465-491` |
| The SRE **SQUASHING transition is written in `up_rob_ff` (`@update_ff`)** | `rob_cl.py:2310-2319` |
| Commit already derives positions for both squash origins (`_p7_boundary_pos`), so the request's position needs no new plumbing | `commit_cl.py:596-605`, `:1148`, `:1242` |

### 9.2 The predicate, and a required correction

```
reject  iff  ∃ sid: SRE[sid].state == 2
                ∧ boundary_pos < pos(requesting instruction)
                ∧ pos(requesting instruction) <= youngest_pos
```

- Use the **instruction's own (unoffset) position**, not the offset boundary:
  on the mispredict path `include=False` so the branch is kept and sits exactly at
  its own boundary (a request at the boundary must NOT be rejected); on the
  violation path `include=True` and the load itself is squashed. Both reduce to
  `boundary_pos < pos(instr)`.
- **`youngest_pos` (the SQUASHING epoch's frozen youngest) is essential and is
  currently NOT in the query payload** (`rob_cl.py:1773-1777` returns only
  state/boundary/boundary_pos). Without it, the test degenerates to
  `state==2 ∧ pos > boundary_pos`, which would **wrongly reject every legitimate
  post-redirect report** (redirect-path positions are numerically greater than the
  old boundary), i.e. the redirect would never fire again. This is the single
  most important implementation detail.
- HW form: 4 parallel compares per thread on 10-bit positions, reading state that
  already exists; **no new ROB storage**. It also removes the need for the
  Design-A `youngest_pos` register.

### 9.3 Timing (the user's assumption) — holds, with exactly zero margin

- `rob_squash` is a CalleeIfcCL call from commit in tick N; the ROB's
  `up_rob_ff` runs in tick N and writes the SRE transition, so the SRE is
  **authoritative from tick N+1**.
- IEW holds a **single** `pending_mispredict` slot and clears it when it fires
  (`iew_cl.py:1150,1173`), so two reports are ≥1 tick apart ⇒ the younger report
  is evaluated no earlier than N+1, when the older squash's SRE is visible.
  **Zero margin** — worth an explicit scheduler constraint plus an assert.
- A *same-tick* second report is not merely tight, it is **impossible** — and that
  is itself a defect: WB can invoke `_wb_mispredict_handler` twice in one tick for
  two branch units, and the second overwrites the first (`iew_cl.py:157-179`), so
  one report is silently lost (§7.2, pre-existing, out of scope here).
- Measured spacing on the real trace was 4 ticks (accept at commit cyc 1150,
  younger report at 1154) — comfortable.

### 9.4 Concurrent mispredicts (multiple branch units) — behaviour preserved

- *Older report first* (the normal order): the younger branch's position lies
  inside the older squash's SQUASHING range ⇒ **rejected** — identical to the
  seqnum guard, and for the right reason.
- *Younger report first* (out-of-order completion): accepted (nothing is squashed
  yet) → a too-young boundary and a wrong-path redirect, then the older report
  arrives, its position is *below* the boundary so it is **not** covered →
  accepted → boundary corrected. Two squashes, correct final state — exactly what
  the seqnum guard's last-writer-wins does today. No regression.
- Within one tick, WB's prescan already orders concurrent completions (oldest
  mispredict wins, younger siblings marked squashed), so the cross-tick case above
  is the only one commit must handle.

### 9.5 Risks / open items

1. **R1 (blocking if missed):** add `youngest_pos` to the `rob_sre_query` payload
   — see §9.2. Assert the epoch bound is non-vacuous.
2. **R2 (predicate divergence):** the SRE union is **transient** — a SQUASHING
   epoch returns to IDLE when it drains — whereas `youngest_seqnum` is **sticky**
   until inserts raise it. So a stale report arriving *after the epoch drained*
   would be accepted by A′ where the seqnum guard rejects it. Argue (and assert)
   unreachability: the report path is a few ticks, while a drain requires the
   recovery walk plus retire. This is the one semantic gap and needs a decision.
3. **R3 (new dependency):** commit→ROB combinational query needs a
   `M(rob_sre_query) < U(up_commit)` constraint (same form as the IQ's,
   `iq_cl.py:955`) and a check that no constraint cycle appears with the
   `rob_squash` call path (the state boundary is the ff, so it should be clean).
   Architecturally this makes the SRE list **load-bearing for commit**, not just
   the IQ — ADR-worthy (new ADR or ADR 0034 amendment + ADR 0010 cross-ref).

**Effect on the plan:** if A′ is adopted, Design A no longer needs the
`_state_youngest_pos` register, and `_state_youngest_seqnum` becomes
diagnostic-only. The spec amendments change from "add `rob_youngest_pos`"
(Commit §1.2/§3.7, ROB §1.6/§3.5.1/§6.3) to "commit tests the SRE union via
`rob_sre_query`" plus the query's `youngest_pos` field. Design B/C are unaffected.

## 10. Design A′ PROTOTYPE — implemented and A/B measured (2026-09-26)

Copy: `sa-sre-cancel-pymtl3`. Files patched (behaviour selected by env, **not**
by build, so the schedule is identical for both A/B arms):

| File | Change |
|---|---|
| `o3/rob_cl.py` | `rob_sre_query` row gains `youngest_pos` (the epoch bound) |
| `o3/commit_cl.py` | `rob_sre_query` CallerIfcCL declared; the age guard replaced by the SRE test; counters for both verdicts + disagreements |
| `o3/o3_control_cl.py` | sibling wiring `s.commit.rob_sre_query //= s.rob.rob_sre_query` |
| `o3/write_back_cl.py` | counts WB mispredict reports (the "mispredict number") |

Env: `SRE_CANCEL=1` → SRE test; unset → the old seqnum compare.
`SEQNUM_SRE_PROBE=1` → per-request trace of `sn_rej` / `sre_rej` / agreement.

### 10.1 Deviation from the letter of the request (and why it is equivalent)

The request was "each instruction should carry its own `sre_id`". I verified by
probe that the instruction object reaching FUPool is the **pyisa** class
(`[SRE_ID_PROBE] ... ri_inst_sre_id=None sre_id=None cls=Jal/Addi`), i.e. it
carries **no** rename fields — `ri_inst_sre_id` lives on the rename-side type
(`rename_types.py:108`). Carrying it on the report therefore needs the full
`alloc_no`-style plumbing across ~10 hops (IQIssueReq → read-operand → FU operand
→ FUPool → bundle → WB handler → IEW pending tuple → `IEWCommitMispredictInst` →
commit). To get numbers first, the prototype implements the **union form**:

```
reject iff ∃ sid: state == 2 ∧ boundary_pos < req_pos ≤ youngest_pos
```

which is the *same predicate* as the per-instruction form because epochs partition
allocation positions (an instruction's own SRE is the only SQUASHING SRE whose
range can contain its position), and it needs one field added to an existing
query instead of 10 hops. The prototype computes **both** verdicts on every
request, so predicate agreement is measured directly (`dis` counter). The
`sre_id` form remains the HW-preferred refinement (1 compare instead of 4) and
should be done at implementation time.

### 10.2 A/B result — mispredict numbers IDENTICAL, but the arm is currently vacuous

8 tests × 2 modes, `PYTHONHASHSEED=1`, seed 42:

| test | WB reports (seqnum / sre) | checks | rejections (seqnum / sre) | cycles | status |
|---|---|---|---|---|---|
| `rv64mi-p-ma_fetch` | 14 / 14 | 13 | 0 / 0 | 1808 | PASS |
| `rv64mi-p-pmpaddr` | 6 / 6 | 5 | 0 / 0 | 1130 | PASS |
| `rv64ui-p-bge` | 41 / 41 | 40 | 0 / 0 | 2327 | PASS |
| `rv64ui-p-blt` | 32 / 32 | 31 | 0 / 0 | 2036 | PASS |
| `rv64ui-p-bne` | 34 / 34 | 33 | 0 / 0 | 2094 | PASS |
| `rv64ui-p-beq` | 32 / 32 | 31 | 0 / 0 | 2036 | PASS |
| `rv64mi-p-illegal` | 31 / 31 | 28 | 0 / 0 | 4503 | PASS |
| `rv64ua-p-lrsc` | 4 / 4 | 5 | 0 / 0 | TIMEOUT 40000 both arms | — |

**The mispredict numbers are identical, and cycles are identical, in every
test.** But this arm is **vacuous**: neither mode rejected anything, so the two
predicates never had an opportunity to differ, and `dis` is 0 by construction
rather than by agreement.

Cause: the prototype's schedule does not reproduce the drop cases that canonical
has (canonical `pmpaddr`: 6 checks / 1 rejection; prototype: 5 checks / 0), and
it hangs `rv64ua-p-lrsc` in **both** arms (canonical 19290) — the known schedule
fragility (§8 caveat), not an effect of the predicate.

### 10.3 Status — ELF-level validation is exhausted; the rejection path needs a directed test

**Schedule hunt result: zero hits.** `PYTHONHASHSEED` 0-11 × {`pmpaddr`,
`ma_fetch`, `bge`, `blt`} (48 runs) produced **no rejection at all** on the
prototype build — `snr = srer = dis = 0` in every configuration. Combined with the
A/B (§10.2), this says:

- The change is **behaviourally neutral** where measured: identical mispredict
  counts, cycles and PASS in both arms, and the guard is never even exercised on
  this build.
- **ELF-level A/B cannot validate the predicate swap.** Canonical's own drop rate
  is 4 rejections per 8 999 requests (0.04 %) and is schedule-specific; a
  randomised local sweep is the wrong instrument. Equivalence therefore rests on
  (a) the analytic argument of §10.1 (epochs partition allocation positions, so
  the union form and the per-instruction form have the same rejection set) and
  (b) the side-by-side `dis` counter, which will flag a disagreement loudly the
  first time any rejection occurs — including in the remote full regression.

**The right vehicle is a directed Commit block test**, not ELF sampling. It needs:

1. `MockROB` (`o3-block-tests/Commit/conftest.py:108`) to gain a `rob_sre_query`
   CalleeIfcCL returning a canned shadow — the same `next_resp` pattern
   `rob_read_head` already uses (~15 lines);
2. the harness to wire `commit.rob_sre_query` to it. **Note:** the prototype's new
   port is wired inside `O3ControlCL`, so it is *unwired* when `CommitCL` is
   instantiated directly — the existing Commit block tests would fail on the
   unwired CallerIfcCL until the conftest wires it (a real integration test in the
   real top level is unaffected);
3. a test that drives two mispredict requests with the traced spacing (e.g.
   sn 2415/rob_idx 53, then sn 2418/rob_idx 56) against a shadow whose owning SRE
   is SQUASHING at 2415's position, asserting: both predicates reject the second
   request; a *post-redirect* request (position beyond the epoch's `youngest_pos`)
   is accepted by both — the §9.2 R1 case.

That test is schedule-independent and would be the acceptance evidence for the
predicate swap. Not yet written — it is the immediate next step if A′ is adopted.

## 11. Design A′ v2 — direct `sre_id` lookup (no CAM), A/B PASSED non-vacuously

**User direction:** scanning all SREs is a CAM, which should be avoided in HW;
carry the instruction's `sre_id` on the path and index its own SRE instead.

### 11.1 Implementation (same copy `sa-sre-cancel-pymtl3`)

`sre_id` now rides the exact path `rob_idx` / `alloc_no` already take — 12 files:

| Hop | Change |
|---|---|
| IQ entry → `IQIssueReq` | `sre_id` field; both builders (`int_iq_cl`, `mem_iq_cl`) take it from `entry["sre_id"]` |
| → `FUOperandReq` | `sre_id` field; ReadOperand mirrors the `_alloc_no` fallback chain and passes it on the main `fu_operand` **and** the direct-complete bundle |
| → FUPool | `bundle.sre_id = req.sre_id` at all 3 completion sites |
| → `FUCompleteBundle` | `sre_id` field + to_dict/from_dict |
| → WB handler → IEW buffer | handler signatures gain `sre_id`; `pending_mispredict` tuple is now 6-wide |
| → `IEWCommitMispredictInst` | `ic_misp_sre_id` field |
| → Commit guard | indexed test (below); `rob_sre_query` CallerIfcCL + sibling wiring in `O3ControlCL` |

**Guard predicate (no scan):**

```
reject iff SRE[sre_id].state == 2 and req_pos > SRE[sre_id].boundary_pos
```

with `req_pos` = the requesting instruction's own unoffset allocation position.
`rob_sre_query` **reverts to its original payload** — `youngest_pos` is no longer
needed, because the `sre_id` already selects the epoch (that was the whole point
of the user's design). Net: v2 touches more files than v1 but adds **no** state to
the query and one 4:1 mux instead of a 4-way compare.

**Cross-check that the position derivation is right:** in the smoke run,
`sn=2339 req_pos=436`, and the earlier IQ-issue trace showed that very squash
landing as `st=2 bnd=436` — the mispredicting branch's own position equals the
boundary it creates (include=False), as intended.

**Out of scope, documented:** requests with no mispredict payload (the
memory-violation path) carry no `sre_id` in this prototype, so they keep the
seqnum verdict (`_use_sre = SRE_CANCEL and sre_id >= 0`). Covering them needs the
same `sre_id` threaded through the LSQ → violation signal → IEW path.

### 11.2 A/B result — identical verdicts on every request, including every rejection

8 tests × 2 arms, `PYTHONHASHSEED=1`, seed 42, same build, predicate switched by
`SRE_CANCEL`. `WB` column is blank (0) because the v2 patch dropped the WB-side
counter print; the mispredict number used here is `CHK` = mispredict requests
evaluated at the guard.

| test | cycles (both arms) | requests | seqnum rejects | SRE rejects | disagreements | status |
|---|---|---|---|---|---|---|
| `rv64mi-p-ma_fetch` | 1826 | 12 | 0 | 0 | 0 | PASS |
| `rv64mi-p-pmpaddr` | 1154 | 5 | 0 | 0 | 0 | PASS |
| `rv64ui-p-bge` | 2370 | 41 | **1** | **1** | **0** | PASS |
| `rv64ui-p-blt` | 2079 | 32 | **1** | **1** | **0** | PASS |
| `rv64ui-p-bne` | 2135 | 34 | **1** | **1** | **0** | PASS |
| `rv64ui-p-beq` | 2079 | 32 | **1** | **1** | **0** | PASS |
| `rv64mi-p-illegal` | 4534 | 27 | 0 | 0 | 0 | PASS |
| `rv64ua-p-lrsc` | 19272 | 95 | 0 | 0 | 0 | PASS |
| **total** | — | **278** | **4** | **4** | **0** | 8/8 |

- **`snr == srer` in every test and `dis == 0` on every one of the 278 requests.**
  The two predicates — seqnum boundary compare vs the instruction's own-SRE cancel
  test — never disagree, *including on the four requests where they both reject*.
  This is the non-vacuous equivalence the v1 union prototype could not produce.
- **Cycles identical between arms in all 8 tests, all PASS** ⇒ the swap is
  behaviourally neutral even where it rejects.
- Cycles also line up with the recorded pristine defaults (`bne` 2135,
  `illegal` 4534) — this build's schedule is close to canonical, and unlike v1 it
  does **not** hang `lrsc` (19272 vs canonical 19290).

### 11.3 Remaining work before this could land

1. The directed Commit block test of §10.3 (still the acceptance artifact), plus
   **wiring the new `rob_sre_query` port in `o3-block-tests/Commit/conftest.py`** —
   otherwise the existing Commit block tests fail on an unwired CallerIfcCL.
2. Spec/ADR: Commit §1.2/§3.7 (cancel predicate + the new `ic_misp_sre_id`
   payload), the IEW→Commit interface table, ROB §1.6 (query is now read by Commit
   as well), and an ADR recording "commit indexes the instruction's SRE; no CAM".
3. Decide whether the memory-violation path also carries `sre_id` (LSQ-side
   plumbing) or keeps the seqnum compare.








### Correction to §1 (Design A) — the boundary source on the mispredict path
The guard is **not** driven by `iew.ic_squash_rob_idx` on the mispredict path:
commit *overwrites* the boundary with the mispredict payload's
`mp.ic_misp_rob_idx` (`commit_cl.py:1230`, inside `if iew.ic_mispredict_inst:`).
`iew.ic_squash_rob_idx` is authoritative only on the memory-violation path
(`ic_mispredict_inst` empty; set at `iew_cl.py:1104`). Consequences:

- The plan's "hoist `_p7_boundary_pos` above the guard" is **insufficient**:
  on the mispredict path the position must be derived from `mp.ic_misp_rob_idx`
  (with `_p8_inc_off`), so the guard must be evaluated *after* the boundary
  source is resolved, or it must duplicate that resolution.
- Verified in the copy: at the guard, `iew.ic_squash_rob_idx` reads 0 for
  mispredicts (the list default), while the ROB receives the branch's real
  slot — harmless today, but **not** a usable input for a position-keyed guard.
- Observed, **not** established as a defect (flagged for a targeted check if
  wanted): in `rv64ui-p-bne` the delivered boundary slot equals the ROB **head**
  slot for every IEW-origin squash. That is expected when the mispredicting
  branch is the oldest in-flight instruction and everything older has retired;
  I did not prove it is always benign.

### Ruling B — the `youngest_older_store_sq_idx` idea: examined; it cannot serve as-is
The field exists on every LQ entry (`lq_core_cl.py:212`) and has exactly the
right *shape* ("the youngest store older than this load"). It is not, however, a
total order marker:

1. It is **deliberately cleared to −1** when the pointed store completes
   translation (`s.clear_youngest_pointer(idx)` in the translate path;
   consumed at `lq_core_cl.py:1495-1513`), so its absence does **not** mean
   "this load is older".
2. It is **−1 whenever every older store had already translated** at the load's
   dispatch (the "ALREADY-COMPLETED guard", `lsq_parent_cl.py:1240-1248`), so a
   store older than the load can exist with the field unset.
3. It is a **ring-slot snapshot**, and today it is only ever used as an
   *equality* match plus a `!= -1` hold flag. Reusing it for an *order*
   comparison re-imports slot-reuse hazard (the same class that cost the LQ 30
   missed violators once already).

So "compare the scanning store's sq_idx against the load's field" cannot decide
"is this load younger".

**The instinct — a SQ-local key with fewer bits — is right and worth taking.**
Two viable forms:

- **(B-1) Add a per-LQ-entry "SQ allocation snapshot at dispatch"** (≈5-bit
  local index + 1 generation bit = 6 bits; `lsq_parent_cl.py` already computes
  `sq_head` at exactly that point). "Load younger than store" becomes
  `0 <= ((store_sq_alloc − snap) mod 2*SQSize) < SQSize`. Distance bound: every
  store allocated between the snapshot and the scanning store must still be live
  (it sits behind an un-translated store, and stores commit in order), so the
  true distance is `<= SQSize` and the rule is exact at modulus `2*SQSize`.
  Comparator width **6 bits** vs 10. Cost: ~6 bits × `LQSize` (32) ≈ **192 flops**
  of new LQ state + 6 bits of payload.
- **(B-2) `alloc_no`** (already stored on both entries): **0 new storage**,
  10-bit compare, distance bound `<= max_e = 192` (still comfortably inside the
  half-range rule's 384).

### Q2b (new, contestable)
B-1 (6-bit SQ-local comparator, ~192 new flops) or B-2 (10-bit ROB-position
comparator, 0 new flops)? **Recommendation: B-2** — `alloc_no` is already on both
entries, and 192 is comfortably under the half-range limit; take B-1 only if the
area at that comparator matters more than the added LQ state.

### 12. Design B — MEASURED: the `youngest_older_store_sq_idx` idea cannot serve (user challenge answered)

User challenge: *"you said the youngest-older-sqidx is no good because it is
cleared after the store translation is done — is it?"* **Yes. The measurement
confirms the user and refutes my earlier hedge** (I had argued the scan coincides
with the translation, so the field might still be valid).

Probe (`sa-youngest-probe-pymtl3`, copy; counts staged inside the violation scan):

| test | scans | entries past the guards | younger than the store | `Y == that sq_idx` | `Y == -1` | `Y == other` | violations found |
|---|---|---|---|---|---|---|---|
| `rv64ui-p-sw` | 36 | 1 | 1 | **0** | 1 | 0 | 0 |
| `rv64ui-p-sh` | 37 | 1 | 1 | **0** | 1 | 0 | 0 |
| `rv64ua-p-lrsc` | 1043 | 91 | 77 | **0** | 39 | 38 | 0 |
| `rv64ui-p-ma_data` | 137 | 30 | 0 | — | — | — | 0 |

- **`Y == scanning store` never happens: 0 out of 79 younger loads.** A test built
  on `Y(L) == S.sq_idx` would identify **zero** candidates, so it cannot replace
  the seqnum age filter. Raw samples confirm `store_sq` is a genuine, varying SQ
  index (0/5/8/14/19/30), so this is not an artefact of a constant key.
- **Mechanism (why the user is right):** the pointer is wiped by
  `clear_youngest_pointer`, fired by the *same* store translation that pushes the
  scan request SQ→LQ. The wipe lands in the `next_lq_A` working copy and the scan
  reads `next_lq_B`, so the clearing precedes the scan's read. By the time the
  scan looks at a load, the field no longer says "held on this store".
- **And even without the clearing it could not serve**, for the structural reasons
  in Ruling B: it is the youngest **un-translated** older store, so it is −1
  whenever every older store had already translated at the load's dispatch
  (43 of 79) and it can point at a *younger* store while the scanning store is
  still older than the load — observed directly:
  `load_sn=3560 store_sn=3550 store_sq=5 y=6` (the field names slot 6, a younger
  store, while the load IS younger than the store in slot 5).

**Priority impact (new):** the violation scan is **cold in the local ELFs** — the
address-overlap branch is never entered and `found = 0` in all four tests (77
younger loads examined across 1043 scans in `lrsc`, 1 each in `sw`/`sh`). So
Design B's seqnum compare is a 48-bit comparator in a path the local tests barely
touch. Two consequences: (a) fixing it is about cleanliness, not measured cost;
(b) **a re-key there cannot be validated locally either** — it needs a directed
LQCore/LSQParent block test (as P5's positional work did), not ELF sampling.

## 13. Ruling: re-key functionally, keep the seqnum verdict as a shadow CHECKER

**User proposal:** re-key onto the LSQ-local order (sq_idx) and keep the seqnum
comparison as a checker that **raises on mismatch**. **Adopted — this is the
resolution of the validation problem in §12**, and it should be the pattern for
all three sites, not just the LSQ one.

### 13.1 Which key (do NOT read this as "reuse the hold pointer")

The existing `youngest_older_store_sq_idx` is disqualified (§12). What can serve is
the **B-1 key from §6**: each LQ entry records the **SQ allocation snapshot at its
dispatch** (≈5-bit local index + 1 generation bit = 6 bits), and

```
load younger than store  <=>  0 <= ((store_sq_alloc - snap) mod 2*SQSize) < SQSize
```

Bounded because every store allocated between the snapshot and the scanning store
is still live (it sits behind an un-translated store, and stores commit in order),
so the true distance is `<= SQSize`. 6-bit comparator; ~192 flops of new LQ state.

### 13.2 Why a shadow checker is the right instrument here

- **It is immune to the schedule fragility that broke every A/B in this plan-set.**
  Both verdicts are computed at the same site from the same inputs *inside one
  run* (exactly how the Design-A′ `dis` counter worked, which is the only
  equivalence evidence in this whole investigation that came out non-vacuous).
  A divergence is therefore a real semantic disagreement, not a schedule artefact.
- **It satisfies the goal's letter and spirit.** The seqnum read survives but is no
  longer functional: it feeds only an assert, so it cannot change behaviour. That
  is the "seqnum is debug/checking-only" end state the plan is aiming at.
- It is already house style: P8's re-key was accepted on a **dual-predicate
  69/69 MATCH** count.

### 13.3 Three requirements for the checker to be trustworthy

1. **Non-vacuity counter.** Count every evaluation of the checker and report it.
   Silence is otherwise ambiguous — the v1 A/B here was "identical" only because
   nothing was ever exercised (§10.2/§10.3), and that trap must not recur.
2. **Hard raise with context**: name the checker, and print load/store seqnum,
   rob_idx, sq_idx, the stored snapshot, and the key-derived verdict, so the first
   real divergence is diagnosable in the farm log.
3. **Gate it so the shipped model keeps its footprint.** Adding the checker's code
   perturbs the *schedule* (measured repeatedly here: even a print-only probe
   shifted cycles, and one build hung `lrsc`). So the checker belongs in an
   env/verification build; the functional build carries only the new key. Gate
   comparisons on architectural outcomes (PASS / commit stream / divergence count),
   not on cycles, when the checker is compiled in.

### 13.4 What the checker does NOT cover

It proves the two keys select the same set **on executed traces**; it does not
prove it for unexercised corners (e.g. the TLBI re-scan of a committed store).
Those still need directed block tests. So the plan is: checker for breadth on the
farm, directed tests for the corners.

### 13.5 Scope

Apply uniformly at all three sites: the commit IEW-squash guard (A′ v2 prototype
already measures agreement this way), the store→load violation scan (B), and the
same-cycle pending-insert guard (C).

## 15. Design B — the "lrsc −9.7%" attribution was WRONG (measured); retracted

The implementer reported `rv64ua-p-lrsc` 17416 on the Design B copy vs a 19290
canonical control, and attributed the −9.7 % to the stricter derived hold
("loads stay LQ-resident longer"). **Both halves of that are refuted by
measurement.**

Three-way run with an occupancy probe (`OCC_PROBE=1`; module-level counters, no
model state added):

| configuration | cycles | LQ max occupancy | cycles at LQ capacity |
|---|---|---|---|
| `sa-seqnum-clean-pymtl3` (**unmodified code** control, probe only) | **17416** | 6 / 32 | **0** |
| `sa-designB-pymtl3` | **17416** | 6 / 32 | **0** |
| `sa-designB-pymtl3` with the hold **disabled** (`HOLD_OFF=1`) | **17416** | 6 / 32 | **0** |

1. **The 17416 is not Design B's.** The clean, code-unmodified control runs lrsc
   at 17416 too — identical to the Design B copy — so Design B's changes add
   **nothing** to lrsc's cycle count. Note precisely what that control does and
   does not establish: all three arms carry the same env-gated occupancy probe, so
   the comparison is apples-to-apples **for Design B on/off**, but it does not
   explain the absolute number. The unprobed baseline for lrsc is ~19290 (the
   recorded gate figure), and the Design-A′ copy — whose code does *not* contain
   the occupancy probe — measures 19272, essentially canonical. So the
   19290 → 17416 shift is the **probe's own schedule footprint**, not Design B and
   not a semantic change. (lrsc is this project's most schedule-sensitive test:
   recorded values include 19171, 19290, 17417, 17416 and 19272 across builds — no
   cross-tree cycle comparison of it is valid, and adding even an env-gated probe
   moves it.)
2. **The hold cannot cost performance on this test, exactly as the user argued.**
   The hold blocks only the LQ *head* from popping; the writeback to the GPR and
   ROB retirement are independent of the pop, so the only possible cost path is LQ
   capacity backpressure — and the LQ peaks at **6 of 32** with **zero** cycles at
   capacity. Disabling the hold outright changes nothing (17416), confirming it.
3. **The derived hold is still the correct condition, not a trade-off.** The
   retired release fired as soon as the *youngest* un-translated older store was
   scanned — even if an *older* store's scan had not yet run, in which case the
   load could pop and that older store's scan would never find it (a latent
   missed violation, the same shape as the historical 30-missed-violators bug).
   The derived condition ("no older store is un-scanned") is sound.
4. **Caveat:** lrsc maxes at 6/32 LQ occupancy, so it exercises no LQ pressure at
   all. On a workload with much higher memory-level parallelism the longer hold
   *could* cost something; quantifying that needs a memory-parallel workload the
   local ELFs do not provide. It would be a correctness price, not a tuning knob.

**Effect on the plan:** the "needs a ruling on the lrsc slowdown" item is
**retracted** — there is no perf trade-off to decide. Design B remains gated only
on: (a) the spec/ADR amendments + new ADR, (b) the committed-store case-2 rule for
HW exactness, (c) the site-C coupling (the same-cycle `+1` adjustment still
derives from a seqnum compare).

## 16. Design C IMPLEMENTED (dispatch_slot) — on top of B, in the same copy

**User ruling:** the `dispatch_slot` form (Dispatch's `view_idx`) is more elegant
than `alloc_no`; implement it. Done in `sa-designB-pymtl3` (so the swap also makes
Design B's `sq_snap` same-cycle `+1` adjustment position-based — the coupling of
§15 is resolved).

**Changes**
- `dispatch_cl.py`: all 4 insert call sites pass `dispatch_slot=view_idx` (the
  dispatch loop's within-bundle index) alongside `alloc_no=head_alloc_no`.
- `lsq_parent_cl.py`: both insert methods accept `dispatch_slot=-1` (default), latch
  it into `pending_insert_{load,store}_dispatch_slot` (construct init + R17 reset);
  the single hoisted `_same_cycle_older` expression becomes
  `_c_pair and (store_slot < load_slot)`.
- **Loud-error policy:** if a genuine same-cycle pair is evaluated with either slot
  < 0, it raises (plan Ruling C) — no silent key on a sentinel.
- **Shadow checker (§13):** the old seqnum verdict is computed on the same pair in
  the same run; a mismatch raises with full context; the counter counts only pairs
  that actually exist (non-vacuity by construction).

**ELF evidence** (`LSQ_SLOT_CHECK=1 LSQ_AGE_CHECK=1`, `PYTHONHASHSEED=1`, seed 42):

| test | cycles | same-cycle pairs | seq says store-older | slot says store-older | mismatches |
|---|---|---|---|---|---|
| `rv64ui-p-sw` | 2382 | 68 | 68 | 68 | **0** |
| `rv64ua-p-lrsc` | 17416 | 184 | 0 | 0 | **0** |

Cycles are unchanged from the B-only build (2382 / 17416) ⇒ C is cycle-neutral.
The checker is non-vacuous (252 pairs) and the two keys agree on every one.

**Block tests:** Dispatch 47 ✓, LQCore 121 ✓, **LSQParent 260/265**. The 9
initial failures were the new missing-slot raise (fixtures that never declare an
order); migrating the suite to a call-order convention (`_wrap_slot` in
`LSQParent/conftest.py`: the call order of `insert_store`/`insert_load` is the
within-bundle order, from a per-DUT counter, deliberately **independent of
seqnum** so the checker stays a real cross-check) fixed 4 of them. **The remaining
5 are not a model defect — they are fixtures the checker caught constructing the
pair in the opposite call order to the seqnum order they assert** (e.g.
`slot 1<0 = False` vs `seq 5<10 = True`): `TestAmoLqSqPair::test_amo_lq_forwards_from_different_seqnum_store`,
`…::test_normal_load_stalls_on_amo_sq`, and three
`TestSTA_STD_StoreDecomposition` tests. Each needs one line — an explicit
`dispatch_slot` expressing its intended order (store lower than the load).

### 16.5 MERGED INTO CANONICAL (2026-09-26) — gate PASS

A′ + B + C are now merged into `pymtl3/` (canonical). The two source copies'
model-file change sets were **disjoint** (verified by comparison), so the merge
was a clean union — 21 files copied, all `cmp`-verified, all `py_compile` clean.
Three pre-gate corrections were made on canonical:

1. **A′ made functional**: the `SRE_CANCEL` env switch was removed; the SRE cancel
   test now decides unconditionally for any request carrying `sre_id >= 0`, and the
   seqnum verdict survives only as the env-gated checker. The memory-violation path
   (`sre_id < 0`) keeps the seqnum verdict.
2. **`HOLD_OFF` retired** — a measurement toggle that had survived the B merge.
3. **`IEWCommitMispredictInst.from_dict` dropped `ic_misp_sre_id`** — a latent hole
   the merger flagged: any serialization round-trip would have silently reverted the
   guard to the seqnum path. One line, fixed.
   (The Design C *mismatch* raise was also gated behind `LSQ_SLOT_CHECK` so the
   shipped build carries the new key only, per §13.3; the *missing-slot* raise stays
   unconditional — it is a correctness guard, not a checker.)

**Canonical ELF gate, all three checkers enabled** (`PYTHONHASHSEED=1`, seed 42,
`--max-cycles 40000`):

| test | status | cycles | A′ (SRE vs seqnum) | B (snapshot vs seqnum) | C (slot vs seqnum) |
|---|---|---|---|---|---|
| `rv64ui-p-add` | PASS | 2453 | 20 chk, 0 dis | — | — |
| `rv64ui-p-bne` | PASS | 2132 | 34 chk, **1 reject / 1 reject**, 0 dis | — | — |
| `rv64mi-p-illegal` | PASS | 4518 | 27 chk, 0 dis | — | — |
| `rv64ua-p-lrsc` | PASS | 17389 | 18 chk, 0 dis | 966 scans, 90 evals, 77 younger, **0 mism**, 73 violations | 188 chk, 0 mism |
| `rv64ui-p-sw` | PASS | 2012 | 20 chk, 0 dis | 45 scans, 17 evals, 2 younger, 0 mism, 2 violations | 68 chk, all agree, 0 mism |

- **No divergence anywhere** across all three checkers; on `bne` the A′ guard
  actually **rejected a request** with both predicates agreeing, so the agreement
  evidence is non-vacuous on the decision, not just the evaluation.
- `add` lands exactly on its recorded 2453 baseline; `bne`/`illegal` sit on the
  default-schedule band; `lrsc` is inside its known cross-tree band.
- No `RuntimeError`/`AssertionError`/traceback in any log.
- Block suites re-run after the three corrections: Commit 70, ROB 59, LQCore 121,
  **LSQParent 265**, SQStore 117, Dispatch 47, IEW 112, O3Control 45, StoreSet 22 —
  all green (the 5 fixture-order tests migrated to explicit `dispatch_slot`s).
- Nothing committed.

**Still owed (what keeps this from being "done"):** the spec/ADR amendments of
§4/§11.3/§16 — Commit §1.2/§3.7, the IEW→Commit interface table, ROB §1.6, LSQ
§1.1/§2.1/§3.4/§3.7, LQCoreCL §1.3/§3.3, plus the new ADRs — and the B case-2
committed-store rule for HW exactness. Until the docs land the code and the written
design disagree, which the pyo3-debug skill's spec-first rule treats as a defect in
the code.

### 16.6 HARDENED — no switch, no seqnum fall-back, checker raises (2026-09-26)

Per user directive: "do not gate design A/B/C with any switch; do not use any
fall-back to seqnum; use seqnum as a checker and raise if it disagrees."

1. **A′ fall-back removed.** `commit_cl.py:1191` is now unconditionally
   `_guard_reject = _sre_rej`; the epoch id resolves from
   `ic_mispredict_inst[0].ic_misp_sre_id` (mispredict) or `ic_squash_sre_id[tid]`
   (violation), and **`sre_id < 0` is a hard RuntimeError naming the site**
   (`:1156-1172`) — id 0 stays legal, the sentinel is −1. The seqnum verdict is
   computed on every request purely as a checker and **always raises on
   disagreement** (`:1197-1217`).
2. **The memory-violation path now carries a real `sre_id`** (it had only been
   reachable via the removed fall-back): `lsq_insert_load(..., sre_id=iq_req.sre_id)`
   in Dispatch → `insert_load` latch → LQ entry → **both** `violation_signal` fire
   sites (the store→load scan *and* the load-on-load snoop, which would otherwise
   have hard-errored) → ViolationSink/IEW 5-tuple → `IEWToCommitReq.ic_squash_sre_id`
   (to_dict **and** from_dict).
3. **Checkers un-gated**: the Design B and C mismatch raises are unconditional;
   only the verbose prints stay behind `LSQ_AGE_CHECK` / `LSQ_SLOT_CHECK`. An
   `environ` audit of the touched files finds no remaining design switch (the rest
   are pre-existing trace prints).
4. **Round-trip hole fixed as a class, not a line**: auditing every touched dataclass
   found and fixed — `IEWToCommitReq.from_dict` was missing `ic_squash_rob_idx` (a
   silent loss of the squash anchor), `IQIssueReq` was missing
   `uop_type`/`lq_idx`/`sq_idx` in **both** directions, `FUCompleteBundle` serialized
   `uop_type` as a non-invertible `str` while `from_dict` forced `None`, and
   `FUOperandReq` had no `from_dict` at all. All five types now round-trip losslessly.

**Canonical ELF gate, NO env vars at all** (`PYTHONHASHSEED=1`, seed 42,
`--max-cycles 40000`):

| test | status | cycles | recorded baseline |
|---|---|---|---|
| `rv64ui-p-add` | PASS | 2453 | 2453 |
| `rv64ui-p-bne` | PASS | 2482 | 2482 |
| `rv64mi-p-illegal` | PASS | 4575 | 4575 |
| `rv64ua-p-lrsc` | PASS | **19290** | 19290 |
| `rv64ui-p-sw` | PASS | 2382 | — |

All four recorded baselines reproduced exactly, no raise/assert/traceback anywhere.
`lrsc` is the critical one: it drives the memory-violation path that the new
end-to-end `sre_id` plumbing had to cover.

**Checker evidence on this build** (counters read from a print-gated run; the
un-gated run above is the functional one): `lrsc` — A′ 93 checks / 0 rejects /
**0 disagreements** (up from 18 because the 73 violation reports now carry an
`sre_id` and are evaluated), B 981 scans / 85 evals / 73 violations / **0
mismatches**, C 184 pairs / **0 mismatches**. `sw` — A′ 19/0, B 29 scans / 1 eval /
1 violation / 0 mismatches, C 68 pairs / 0 mismatches. Block suites all green at
baseline: Commit 70, ROB 59, IEW 112, LQCore 121, LSQParent 265, SQStore 117,
Dispatch 47, O3Control 45.

**Remaining seqnum reads in A/B/C scope: none functional.** What survives is (a) the
three checker references, which never feed a decision and raise on disagreement, and
(b) diagnostic payloads the plan keeps by design. Nothing committed.

**Filed (out of scope, pre-existing):** `fu_alloc_ifc.py` — `FUAllocReq`/`FUFreeReq`
have `to_dict` but no `from_dict` (the same class of asymmetry, unrelated to A/B/C).





## 14. Design B extended — retire `youngest_older_store_sq_idx` too (user proposal)

**Status today:** the field is still per-LQ-entry (`lq_core_cl.py:212`), written at
`insert_load` (`lsq_parent_cl.py:1294`), read by the LQ pop gate
(`lq_core_cl.py:3306`), and cleared by `clear_youngest_pointer`, which performs an
**LQ-wide equality scan** (`lq_core_cl.py:1495-1513`). Those three are its only
readers. So the Rev-6b *hold* mechanism is one 5-bit pointer + a −1 sentinel + a
clear CAM.

**Proposal (user):** derive it from the new SQ allocation snapshot, with a state
bit for "the youngest older store has been scanned", and drop the field entirely.

**Verdict: yes, and the CAM-free form does not even need a per-entry bit.**
Put the state on the **SQ side**, not the LQ side:

- per-thread `sq_oldest_unscanned` (~6 bits) = the SQ allocation index of the
  oldest **un-scanned** store in the live window. The per-entry "scanned" state
  already exists as `eff_addr_valid` (it is set in the same place the scan is
  pushed, so `eff_addr_valid` ⟺ scan has run).
- the load's hold becomes a **derived predicate**, one compare:
  `held(L) = sq_oldest_unscanned older than snap(L)` — true iff some store older
  than the load has not been scanned yet.
- **nothing per-LQ-entry is needed beyond the snapshot** (which Design B needs
  anyway). A per-entry "checked" bit would instead require the store's scan to
  notify a *range* of loads (snapshots greater than its index) — a CAM-ish
  broadcast — so the SQ-side pointer is the better HW shape.

**What this deletes:** the 5-bit pointer, the −1 sentinel, `clear_youngest_pointer`
and its LQ-wide equality scan, and the `sq_store` → `lq_core` clear broadcast. The
hold stops being *cached state* (whose coherence depends on the clear-consume
ordering — the very ordering that disqualified the field in §12) and becomes a
derived comparison.

**Cost:** one 6-bit per-thread pointer plus a priority encoder (or incremental
advance) over the SQ window. CAM-free, but not free.

**Caveat (same open corner as §12):** a TLBI stale re-translation sets
`eff_addr_valid = False` again, so the store becomes un-scanned and re-holds
*arriving* loads — but it cannot resurrect loads that already popped. That is the
same behaviour as today (no regression), and it is still the corner that needs a
directed test.





## 17. LQ-ENTRY SIDE BIT — `older_stores_scanned` IMPLEMENTED AND GATED (2026-09-26)

User alignment that closed Design B's case-2 hole (the scanning store is
always uncommitted, but the LOAD may be older than it, so the load's snapshot
can be stale relative to still-untranslated older stores):

- A violation scan is triggered by translation, and translation returns are
  out-of-order — a scan does not imply all older stores are translated.
- New per-LQ-entry bit `older_stores_scanned` = "every store older than this
  load has been translated and has scanned this load". The scan sets it when
  the load's snapshot covers the oldest un-scanned store (i.e. this scan
  drained the backlog), using the SQ-side watermark
  `state_sq_oldest_unscanned` as the truth source.
- While the bit is UNSET, the load is HELD in the LQ (pop gate) — this is what
  guarantees every older store checks the load.
- Scan verdict: `load_younger = (not bit_set) and (d_sq >= 1)`; bit-set
  candidates skip the snapshot compare entirely (their verdict is settled).

Implementation (`lq_core_cl.py` + the `sq_store_cl.py` watermark; ADR 0042 §B
corrected to this load-side selector, both halves of the bound proof):

- bit lifecycle: `False` at entry creation, cleared on every reallocation;
  materialised each cycle in `up_process` as
  `bit = (watermark == -1) or (entry.sq_snap <= watermark)`.
- pop gate: `if not entry.get("older_stores_scanned", False): break`.
- two-sided distance assert `-_B_SQ_PER_THREAD < d_sq < _B_SQ_PER_THREAD`
  (strict), applied only to `not bit_set and not store_canwb` — the
  committed-store (TLBI re-scan) corner stays outside the proof and keeps its
  gate (§7 item 1).
- This SUPERSEDES §14's SQ-side-pointer preference: with the case-2 proof
  split by the bit, the load-side bit needs no range notification and no
  per-thread pointer beyond the watermark Design B already has.

**Verification (2026-09-26, canonical, no switches, no fall-back):**

- Block suites green at baseline: Commit 70, ROB 59, IEW 112, LQCore 121,
  LSQParent 265, SQStore 117, Dispatch 47, O3Control 45.
- ELF gate, `PYTHONHASHSEED=1 PYMTL3_SEED=42 PYMTL3_DETERMINISTIC_SCHED=1`
  (the canonical gate schedule): **cycle-EXACT vs the recorded closeout
  baseline** — add 2453 / bne 2482 / sw 2382 / illegal 4575 / lrsc 19290, all
  PASS exit=1, no raises. (sw 2382 also matches the pre-bit reading.)
- Default schedule (same seed env, det=0): add 1838 / bne 2135 / sw 2016 /
  illegal 4534 / lrsc 19272. The delta vs the closeout's default-mode reading
  is the model's documented source-layout schedule sensitivity — the det=1
  exact match proves semantic neutrality (A′/B/C verdicts are
  checker-confirmed identical, and the bit can only delay a release, never
  hasten one). Correction to the interim report: the "cycle drift" quoted
  earlier in this session were det=0 readings compared against det=1-era
  baselines — an env mismatch, not a change over time. No cycle-grounded
  remote-regression caveat remains (the remote regression stays the standing
  final gate).
- Non-vacuity of the new exclusion path: 11 bit-set exclusions on lrsc, 14 on
  sw, 0 checker mismatches; the hold blocked 0 pops on the measured tests.
- Filed: the seqnum checker's coverage NARROWS for bit-set entries (its
  functional verdict is forced False there), so a directed test asserting
  `d_sq < 1` for bit-set candidates should pin the invariant (§7).
