# ADR 0042: Seqnum Age-Key Removal — SRE Cancel, SQ Allocation Snapshot, Dispatch Slot

## Status: Accepted (implemented and merged 2026-09-26; Design B selector corrected 2026-09-26 — load-side `older_stores_scanned` bit, §B)

> **Extended by [ADR 0043](0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) §3/§10 (2026-10-05, LSQv2):** the LSQv2 store side re-keys forwarding age from physical slot positions to a **VSQ-id age matrix** (ADR 0043 §3) and re-keys the ordering frontiers to VSQ-id prefix pointers (§10) — the same "position as age key" principle this ADR established, moved to the VSQ id space under free-list PSQ allocation. This ADR remains the live record for the v1 model.

Plan-set: `docs/superpowers/plans/2026-09-26-plan-set-seqnum-age-key-removal.md`.
Builds on ADR 0010 (allocation-position keys), ADR 0034 (SRE lazy squash),
ADR 0041 (SQ barrier placeholder), ADR 0016 (load-on-load violation),
ADR 0001 (ROB owns youngest seqnum), ADR 0003 (sticky+ack violation).

## Context

The Phase-4 closeout audit of the seqnum-removal plan-set found five residual
**functional** seqnum sites. Two are by design (P2 equality identity, P3
recycled-slot guard) and stay. The other three were functional 48-bit seqnum
**age compares**, in paths where a literal seqnum comparator is neither narrow
nor HW-natural:

| | Site | Retired predicate |
|---|---|---|
| **A** | Commit IEW-squash age guard (`commit_cl.py`) | `ic_squash_seqnum[tid] <= rob_youngest_seqnum[tid]` |
| **B** | LQ store→load violation scan (`lq_core_cl.py`) | `entry["seqnum"] <= store_seq` / `< violator_seqnum` |
| **C** | LSQ same-cycle pending-insert guard (`lsq_parent_cl.py`) | `pending_insert_store_seqnum < pending_insert_load_seqnum` |

This ADR records the re-key of all three onto narrow order keys, and the
blanket policy that the seqnum verdict is **retained only as a raising
checker**. It is a standalone ADR rather than an extension of ADR 0010 because
it spans three blocks (Commit, LSQ, Dispatch), introduces keys that are *not*
ROB squash positions, and adds a new invariant (see B case 2 below).

## Decision

### A — Commit's IEW-squash guard is an SRE cancel test (Design A′)

The requesting instruction's SRE id rides the report: `ic_mispredict_inst[0].ic_misp_sre_id`
on the branch-mispredict path, `ic_squash_sre_id[tid]` on the memory-violation
path (plumbed LSQ → IEW). Commit reads the ROB's combinational SRE list via
`rob_sre_query` and **indexes that one SRE** (a direct 4:1 lookup — explicitly
NOT a scan/CAM; `rob_sre_query` thus gains Commit as a **second** consumer after
the IQ, ADR 0034 §6):

```
sre_id must be >= 0                       # -1 (missing) is a HARD RuntimeError
reject iff SRE[sre_id].state == SQUASHING and req_pos > SRE[sre_id].boundary_pos
```

`req_pos` is the requesting instruction's own unoffset allocation position
(ADR 0010). The equality with the retired seqnum form rests on two facts: the
SRE epoch partitions allocation positions, so the instruction's own SRE is the
only SQUASHING SRE whose range can contain its position; and the SRE write is
authoritative one cycle after the squash accept (`rob_squash` transitions in the
ROB's tick-N `@update_ff`), while IEW's single `pending_mispredict` slot
guarantees two reports are ≥1 tick apart (zero margin — asserted). The retired
`ic_squash_seqnum <= rob_youngest_seqnum` is computed on every request as a
**raising checker**; `rob_youngest_seqnum` never gates a squash.

### B — the store→load violation age key is a SQ allocation snapshot

Each LQ entry records `sq_snap`: the SQ's monotone per-thread allocation counter
(`state_sq_alloc_count`) at the load's dispatch, including a same-cycle older
pending store (+1, the same adjustment the SQ ring tail receives). Each SQ entry
records `sq_alloc`: its own allocation index at insert. Each LQ entry also
materialises the load-side selector bit `older_stores_scanned` (see below).
The scan selects as follows:

```
if load.older_stores_scanned:  skip (no snapshot compare)
else:                          candidate iff d_sq = load.sq_snap - store.sq_alloc >= 1
```

The selector is a **LOAD-side bit**, NOT the scanning store's `canWB`. (An earlier
draft selected on `canWB`; that is corrected here — `canWB` is not an age key at
all, it only qualifies the model's distance-bound assert.)

The scan walks the **full per-thread LQ range** with `valid`/`tid` guards
(holes skipped), does not filter on `completed`, and selects **oldest-wins as the
minimum `sq_snap`** over overlapping candidates (`min(sq_snap)`) — *not* a
positional first-match, because ring index order is not program order.

**HW shape:** 5-bit SQ index + 1 generation bit = 6 bits, modulus `2·SQSize`,
half-range rule `0 < ((sq_snap − store_sq_alloc) mod 2·SQSize) < SQSize`. The
selector bit is one flop per LQ entry, re-derived each cycle.

**Case 1 — bit SET (`older_stores_scanned`).** The bit's set condition is "every
store `S` with `sq_alloc < sq_snap(L)` is translated". The store currently
scanning is translating *now*, so it was un-translated when the bit was last
computed; if it were older than `L` the bit would have been unset. Hence a
bit-SET load is necessarily OLDER than any store that scans later and **cannot
be a violator** — skip it WITHOUT comparing snapshots. This is exactly what makes
the packed key exact: the lingering bit-SET loads are the ones carrying large or
negative gaps.

**Case 2 — bit UNSET (the compared case).** Some store `O` older than the load
(`sq_alloc(O) < sq_snap(L)`) is un-translated. An un-translated store cannot
complete, cannot be popped, so it is resident. The SQ frees in allocation order,
so the live set is a contiguous allocation-order window of length
`tail_counter - head_counter <= SQSize`, with `head_counter <= sq_alloc(O) <
sq_snap(L)`, hence `tail_counter - sq_snap(L) < SQSize`; the scanning store is
resident (it is uncommitted — it is translating), so `store_alloc <=
tail_counter`, giving `store_alloc - sq_snap(L) < SQSize`. The other direction is
bounded because every store between the load's snapshot and the store is younger
than the uncommitted scanning store, hence uncommitted and live, hence
`sq_snap(L) - store_alloc < SQSize`. **The gap magnitude is thus `< SQSize` in
BOTH directions, so the snapshot comparison is exact.** The model keeps a plain
monotone int and compares `>= 1`, exactly as ADR 0010 models positions; the
6-bit HW form uses the wrap-aware half-range rule.

**Committed-store re-scan (TLBI), and the assert qualifier.** The bit-unset
bound above relies on the scanning store being UNCOMMITTED. A TLBI stale
re-translation can re-scan a store whose `canWB` is already set; its stores may
already have been freed, so the raw distance is unbounded and the proof does not
cover that path. The committed-store case instead rests on the *Load-Order
invariant*: in-order commit frees LQ entries up to the retiring head position, so
any load older than a committed store has already popped, and **every valid LQ
entry is younger** — the `valid` guard alone is the age filter. The two-sided
distance-bound assert is therefore applied only to the compared, uncommitted
candidates (`not bit_set and not store_canwb`) and is two-sided
(`-SQSize < d_sq < SQSize`, strict because `|d_sq| == SQSize` is the ambiguous
half-range boundary). The retired one-sided `d_sq <= SQSize` (nested inside
`d_sq >= 1`) could never check the negative direction.

**The commit hold and the scan selector are the SAME predicate, materialised.**
The retired Rev-6b per-LQ-entry hold pointer (and with it the
`clear_youngest_pointer` LQ-wide equality scan and its SQ→LQ broadcast) is
replaced by an SQ-side per-thread `sq_oldest_unscanned`: the allocation index of
the oldest live store with `eff_addr_valid == 0` (`-1` = none). An ACTIVE
ADR-0041 barrier placeholder (`is_fence_store && barrier`) counts as un-scanned;
a DISABLED one (`barrier == False`) is transparent. SQStoreCL pushes it on
change (`oldest_unscanned_update`).

LQCoreCL materialises this predicate into each valid entry's
`older_stores_scanned` bit every cycle:
`bit = (sq_oldest_unscanned[tid] == -1) or (entry.sq_snap <= sq_oldest_unscanned[tid])`.
The bit is cleared on every (re)allocation at insert and re-derived each cycle
from the committed watermark, so a stale bit can only be UNSET-extra — it
over-holds a pop one cycle and routes a scan candidate into the (bounded)
comparison, never releasing a load early or missing a violator. Both consumers
read the materialised bit: the LQ pop gate holds a load iff its bit is UNSET
(the complement of the retired direct compare `state_sq_oldest_unscanned >= 0
and < entry.sq_snap`; the same condition, expressed in the form the scan needs);
and `up_once_violation_process` uses it as the case-1 exclusion above. The
retired pointer is disqualified as an order marker (it is cleared to `-1` by the
same store translation that fires the scan, and is `-1` whenever every older
store had already translated at dispatch).

### C — the same-cycle pending-insert order key is a dispatch slot

Dispatch passes `dispatch_slot=view_idx` (the dispatch loop's within-bundle
index) on both `insert_load` and `insert_store`. The same-cycle age decision is
`store_slot < load_slot` (a plain `<`; same-cycle pairs are adjacent, so no wrap
rule is needed). A genuine same-cycle pair evaluated with either slot `< 0` is a
**hard error** (no silent key on a sentinel). A plain slot key is sufficient
precisely because the LSQ accepts at most one load and one store per cycle per
thread (Dispatch §1.3 M1) — it generalizes if the pending slots are widened.

### Checker policy (all three sites)

The retired seqnum verdict is computed at the same site, from the same inputs,
in the same run, for every request/pair, and **raises on disagreement**:

- A′ — `_sn_rej != _sre_rej`.
- B — `old_younger != load_younger` (the seqnum compare vs the functional
  verdict `(not bit_set) and (d_sq >= 1)`, computed for every valid candidate;
  a bit-SET candidate must have `old_younger == False`).
- C — `_c_slot != _c_seq` (the slot compare vs the same-cycle seqnum compare).

The counters and raises are **unconditional**, not env-gated (the shipped build
carries the new key plus the checker; only verbose trace prints are gated). A
divergence is a real semantic disagreement, not a schedule artefact — the exact
property that made the Design-A′ A/B non-vacuous where schedule-based A/B could
not be. Directed block tests cover the corners the trace checkers cannot reach
(e.g. the committed-store TLBI re-scan).

## Alternatives considered

- **Extend ADR 0010** instead of a new ADR. Rejected: ADR 0010 is the squash
  position key (a ROB concept); B's snapshot and C's slot are not ROB positions,
  and B's committed-store case introduces an LQ-deallocation invariant ADR 0010
  does not state.
- **A′ union form** (`∃ sid: state==2 ∧ boundary_pos < req_pos ≤ youngest_pos`,
  a 4-way compare). Rejected in favour of the indexed form: the `sre_id` already
  selects the epoch, so one 4:1 lookup replaces a 4-way CAM-like compare — the
  user's explicit HW direction.
- **B with a per-LSQ ticket** (monotone, never recycled). Rejected: squash-and-
  refetch epochs let a live younger load's ticket exceed the half modulus;
  sound only if tickets are recycled per slot, which is the disqualified ring
  snapshot again.
- **B with a per-entry "checked" bit fed by a store-side broadcast** instead of
  the SQ-side watermark. Rejected in that form: the store's scan would have to
  notify a *range* of loads (snapshots greater than its index) — a CAM-ish
  broadcast. The adopted per-entry bit is NOT that: it is re-derived each cycle
  **load-side** from the single per-thread SQ watermark, with no broadcast.
- **B selecting on the scanning store's `canWB`** (the earlier draft). Rejected:
  the age relation is a property of the load's standing relative to the SQ, not
  of the store's commit state; `canWB` is only the assert qualifier, and the
  load-side bit is what makes the packed key exact for the lingering
  large/negative-gap loads.

## Consequences

### Positive
- The three functional 48-bit age compares become a 4:1 SRE lookup (A′), a
  6-bit snapshot comparison (B), and a 3-bit slot compare (C).
- The commit hold becomes derived; one per-LQ-entry pointer, its `-1` sentinel,
  and an LQ-wide clear CAM are deleted.
- The fetch seqnum is diagnostic-only end-to-end for these paths; the checkers
  catch any future divergence loudly.

### Negative / notes
- The SRE list becomes load-bearing for **Commit** as well as the IQ; any future
  change to the SRE drain/recycle must re-check the A′ timing argument.
- The B committed-store case depends on the Load-Order invariant; it is asserted
  in the model but needs a directed TLBI re-translation test for HW exactness.
  The bound proof covers only the compared bit-UNSET, uncommitted path; a
  committed (TLBI) re-scan is not bounded and keeps the `valid`-guard argument.
- The load-side bit is one flop per LQ entry, re-derived each cycle; unlike the
  retired SQ pointer it is not free, but it is CAM-free and removes the
  clear-consume ordering hazard.
- The checkers add schedule footprint; per plan §13.3, checker-gated runs are
  compared on architectural outcomes and divergence counts, not cycles.

## Verification (canonical, 2026-09-26)

- ELF gate with **no env vars**: `rv64ui-p-add` 2453, `rv64ui-p-bne` 2482,
  `rv64mi-p-illegal` 4575, `rv64ua-p-lrsc` 19290, `rv64ui-p-sw` 2382 — all PASS,
  matching the recorded baselines; no raise/assert/traceback.
- Checker evidence (print-gated run): `lrsc` A′ 93 checks / 0 rejects /
  **0 disagreements** (the 73 memory-violation reports now carry `sre_id`), B 981
  scans / 85 evals / 73 violations / **0 mismatches**, C 184 pairs / **0
  mismatches**. On `bne` the A′ guard actually **rejected** a request with both
  predicates agreeing — non-vacuous on the decision, not just the evaluation.
- Block suites green: Commit 70, ROB 59, IEW 112, LQCore 121, LSQParent 265,
  SQStore 117, Dispatch 47, O3Control 45.
