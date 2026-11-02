# ADR 0010: Squash Ranges — Allocation-Position (rob_idx) Keys

## Status: Accepted (implemented 2026-09-26, merged 2026-09-26)

Seqnum-removal plan P7; rulings D4/D5/D6 in
`docs/superpowers/plans/2026-09-25-plan-set-seqnum-p6-p8-feasibility.md`.
Builds on ADR 0001 (ROB owns youngest seqnum), ADR 0008 (P6 commit
arbitration), ADR 0009 (P8 checkpoint tag — the same `(rob_idx, gen)`
encoding), `o3_execute/adr/0033*` (IQ squash / SRE), `0041*` (fence).

## Context

Squash ranges were expressed over 48-bit fetch seqnums: the SRE union
(`boundary < seqnum ≤ youngest`), the Phase-2/Phase-3 walk boundaries
(`seqnum > SQ`), the dispatch-FIFO skid filter, FU/WB/IQ/LSQ in-flight
windows (`boundary < seqnum ≤ max_seqnum`), and the commit-boundary LQ/SQ
pops. P7 closes the remaining **functional seqnum RANGE reads** by re-keying
every range predicate onto a narrow, HW-translatable **allocation position**
(the P8 tag shape), leaving seqnum equality (P2), the P5 store-set positional
scan, and the P8 checkpoint machinery as-is.

A previous merge of this change set was **stopped by the stop-rule**: the
implementation had re-keyed a site the site map assigned to P8 scope (the
walk's Phase-2 START), which suppressed forward replay entirely. See
"Defect B2" below.

## Decision

### Position key

The ROB keeps a per-thread running **allocation counter** `_state_alloc_count`
(pure index state — zero seqnum reads). A live entry's position is

```
alloc_no_of(tid, rob_idx) = alloc_count[tid] − ((tail_ptr[tid] − rob_idx) mod max_entries[tid])
```

- Absolute positions are captured where a boundary is needed (SRE
  boundary/youngest, squash boundary, checkpoint triggers) and compared as
  totals. `age(slot) = (tail_ptr − slot) mod max_entries` is the FIFO rank.
- **HW contract:** a position is the packed pair `gen * max_e + idx` — a
  counter of modulus `4·max_e` (2-bit generation, 4 windows) that **wraps**
  `11 → 00`. Ordering a wrapping counter must use the wrap-aware difference
  `0 < ((x − y) mod 4max_e) < 2max_e`, which is exact only while the true
  distance is `< 2·max_e` (half the modulus; at ≥ half the difference picks
  the other way and the order inverts). Every captured-vs-live comparison is
  within one window by construction (an epoch drains when its youngest
  retires; live-entry comparisons use the current window), so the **half-range
  assert** (`F2`) enforces the limit with a full window to spare.

> **Amended 2026-11-01 (occupancy-aware age law).** The mod-form age above
> aliases at the **full ring**: when `count == max_entries` the ring is
> `head == tail`, and the oldest (head) entry's true FIFO rank is
> `max_entries`, but `(tail_ptr − slot) mod max_entries` computes `0` — the
> position then overshoots by `max_entries` and poisons
> `last_retired_alloc_no` (observed: `rob_cl.py` boundary assert on
> `rv64ui-p-ld_st` under the cachehier TB). The normative age law is
> therefore **occupancy-aware**: when the raw age is `0` **and**
> `count == max_entries`, the age is `max_entries`; equivalently
> `age(slot) = ((tail_ptr − slot − 1) mod max_entries) + 1` (domain
> `[1 .. max_entries]` for live entries). This applies to every site that
> derives a position from a ring slot: `ROBCL._alloc_no_of`,
> `CommitCL._p7_boundary_pos`, and the RenameMap restore-CAM boundary rank
> `ext(B) = (A − B) mod M` (which takes the same law in its domain form, no
> live count needed).

### Boundary transport — `(slot, prev)`, not a pre-decremented index

Every squash origin ships the **unoffset instruction slot** plus a
`boundary_prev` flag; the ROB derives `boundary_pos = pos(instr) − prev`
(wrap-proof). Fields: `bc_rename_squash_instr_rob_idx` /
`bc_rename_squash_boundary_prev` / `bc_rename_squash_pos` on the bc bus,
`rob_squash_rob_idx` / `rob_squash_boundary_prev` on `ROBSquashReq`,
`rob_squash_walk_start_rob_idx` / `rob_squash_walk_boundary_prev` on the walk
request, `rob_idx` / `rob_idx_prev` / `restore_ckpt_id` on the ckpt restore.
**Why not the P8 pre-decremented `rob_idx − 1`:** a pre-decremented value of
`−1` collides a slot-`max_e−1` wrap with the empty-ROB sentinel; the raw slot
plus flag keeps them distinguishable. Origins: trap squashAll = head slot with
`prev=True`; squashAfter = the instruction's own slot, `prev=False`; IEW
violation = `ic_squash_rob_idx` with `prev=include_squash_inst`; branch
mispredict = `ic_misp_rob_idx` with `prev=_p8_inc_off` (consistent with the bc
seqnum's `−1`). Empty-ROB fallback = `_state_last_retired_alloc_no`.
Rationale for the decrement: the bc/ROB seqnum boundary for a squash is the
squashing instruction's seqnum **minus one** when it is itself squashed
(include); the position mirror uses `prev` for the same reason, so the
`alloc_no == boundary_pos` force-match and the `> boundary_pos` window in
FU/WB remain faithful to the retired `== seqnum` / `> seqnum` tests.

### SRE re-key and `squash_seq` deletion (D6)

`_state_sre_list` entries become `{state, youngest_pos, boundary_pos}` (the
dead `oldest` field and the seqnum `youngest`/`boundary` are deleted).
`ROBCL._in_sre_union(tid, alloc_no)` is the position image of
`boundary < seqnum ≤ youngest`; the transition/lowering and drain compare
captured positions (`youngest_pos ≥ boundary_pos` to squash; `last_retired_alloc_no ≥
youngest_pos` to drain). `ROBEntry.squash_seq` is **deleted** (D6): it had zero
functional readers (free-once is owned by the `reclaimed` bit plus the SRE
union), and a bare index stamp would be unsound across slot reuse.

### D4 — dispatch skid drain on positions

The dispatch FIFO holds **POST-ROB-insert** instructions awaiting IQ dispatch
(the old filter's `seqnum ≤ boundary` keep-branch proves it), so an
unconditional drain would orphan correct-path in-ROB entries that never
reached the IQ. The drain keeps entries with `alloc_no ≤ boundary_pos` and
drops younger ones (`alloc_no > boundary_pos`) — the user's D4 intent with the
boundary test the code requires. A missing position is a hard error (`F4`),
never a fail-open default.

### D5 — bare rob_idx range checks are sound via free-on-complete

FU/WB/IQ/LSQ in-flight copies carry the instruction's own `alloc_no` and are
checked with a **bare position range** (no `sre_id` epoch binding on issue
bundles). Soundness: the walk's Phase-3 gate frees only
`in_range ∧ can_commit ∧ ¬reclaimed` entries, a persistent free-walk repeats
until every in-range zombie drained, and allocation is count-based
(`free = max_entries − count`). A slot becomes allocatable only after its
entry reached `can_commit`, i.e. after the FU copy was consumed and the IQ
entry released at issue — so a stale downstream copy can never reference an
allocatable slot. **Free-on-complete is a load-bearing, asserted invariant.**

### F1/F2 invariants

- **F1 boundary-slot freshness:** the boundary position is derived in the
  same cycle the squash fires, so the named slot cannot have been recycled
  (reuse requires a full M-turnover of post-redirect allocations). Asserted as
  `last_retired_alloc_no ≤ boundary_pos ≤ alloc_count`.
- **F2 half-range:** asserted at the shadow-query boundary that a SQUASHING
  SRE's `youngest_pos` is within `2·max_e` of the allocation counter (half the
  4-window modulus), pinning the wrap-aware order's validity range.

### Defect B2 and its fix (2026-09-26)

The Phase-2 (forward-replay) **START** is P8 scope and must stay canonical:
replay starts at the **oldest live entry** (the ROB head) and runs to the
existing Phase-2 stop (`alloc_no > SQ_pos`). Canonical keyed the start on the
request-carried `rob_squash_walk_ckpt_seqnum`, which the caller leaves at 0 —
i.e. replay-all-from-oldest-live. The first P7 revision instead bounded the
start by `_state_ckpt_alloc_no`, a register written by **every checkpoint
save**. On a mispredict, the ckpt-restore and the squash/walk issue in the
**same cycle**, so the walk read the last save's tail-side trigger position
(e.g. 415 > SQ_pos 375), found no start, and emitted **zero** Phase-2 beats on
every schedule. Survivors' post-checkpoint mappings were never re-SET into
RenameMap; a survivor could commit and free its old phys reg while `spec_map`
still held the checkpoint's stale value → `PHYS_REG_INVARIANT DOUBLE-ALLOC`.
The symptom was schedule-probabilistic; the defect was schedule-independent.
**Fix:** Phase-2 starts at the head unconditionally (with a loud guard if a
non-empty ROB has no start); `_state_ckpt_alloc_no` /
`_state_ckpt_alloc_no_slots` are **save/restore-maintained diagnostic mirrors
only — the walk must not read them.** The lockstep lesson: a site the P7 site
map assigns to another scope must not be re-keyed; the merge audit now
cross-checks every re-keyed site against that map.

### By-design remaining seqnum reads

- **P2 equality identity** (non-spec release, AMO self-skip, rob_idx
  end-to-end) — equality, not ranges.
- **P5 store-set positional scan** (`store_set_cl.py`) — its own scheme.
- **P8 checkpoint machinery** — `(rob_idx, gen)` tag; the ROB restore scan's
  seqnum comparison is mirrored on positions.
- **Latch-as-activity flags / age validation** — e.g. commit's IEW-squash age
  guard `ic_squash_seqnum ≤ rob_youngest` (ADR 0001) and `_state_youngest_seqnum`
  / `_state_committed_seqnum` exports, which feed the diagnostic seqnum
  payload (`bc_rename_squash_seqnum`, `commit_squash_seqnum`).
  **Amended 2026-09-26 (ADR 0042):** the commit IEW-squash age guard is no longer
  a functional seqnum read — it was re-keyed onto the SRE cancel test (indexing
  the request's `sre_id`), and `ic_squash_seqnum ≤ rob_youngest` survives only as
  a **raising checker**. The seqnum exports remain diagnostic payload.
- **Diagnostics** — `ROB_FWALK`/`ROB_STAMP`/`BGE_DEBUG` prints, seqnum fields
  kept as trace payload.

> **Key-space extensions (2026-09-26, ADR 0042).** ADR 0010 defines the ROB
> allocation-position key for **squash ranges**. The seqnum age-key removal
> introduced **two further narrow order keys**, deliberately **not** folded into
> this ADR (they are not ROB positions and not squash ranges): the **SQ
> allocation snapshot** (`sq_snap`, LSQ store→load violation age) and the
> **dispatch slot** (Dispatch's `view_idx`, same-cycle load/store age). They are
> specified in **ADR 0042** (`o3_execute/adr/0042-seqnum-age-keys-positions.md`),
> together with the Load-Order invariant and the SRE→Commit consumer. A new ADR
> was chosen over extending this one because the change spans three blocks
> (Commit, LSQ, Dispatch) and adds a new invariant ("LQ deallocation order is
> program order ⇒ a committed store's valid LQ entries are all younger"), which
> is not a statement about squash-position keys.

## Consequences

### Positive
- All functional squash RANGE predicates compare narrow modular positions;
  48-bit comparators and the iew seqnum max-scan disappear.
- The boundary's `(slot, prev)` form is wrap-proof and sentinel-safe.
- The B2 class is guarded by the walk-beat phase census plus a full-budget
  architectural-stream check.

### Negative / notes
- The iew fan-out keeps a **position-based** 5-cluster max scan rather than
  deleting it (the plan said delete): deleting needs a new ROB→IEW SRE
  channel, so the position scan is the in-spec deviation (recorded in the
  plan-set P7 implementation status).
- The merge audit verifies `_state_ckpt_alloc_no` has no functional reader;
  `_state_ckpt_alloc_no_slots` remains functionally read by the restore scan
  (the position mirror of the retired `seqnum > rseqnum` select).

### Verification (canonical, 2026-09-26)
- `rv64ui-p-add` 2453, `rv64ui-p-bne` 2482, `rv64mi-p-illegal` 4575,
  `rv64ua-p-lrsc` 19290 — all PASS exit=1 and **cycle-identical to pristine
  HEAD under `PYMTL3_DETERMINISTIC_SCHED=1`** (det=0 runs are source-layout
  random).
- `rv64ua-p-lrsc` under `tools/diag/commit_log.py` (default env,
  `--max-cycles 20000`): 3/3 `# HALTED cyc=17417 exit=1`, zero
  `PHYS_REG_INVARIANT`/assert text (pristine control 2/2 `cyc=19171 exit=1`).
- `rv64mi-p-illegal` normalized architectural commit stream vs pristine
  (`--max-cycles 20000`): 206/206 lines, **diff 0** (B1 closure; only
  schedule-dependent `PERF_COUNTERS` differ).
- `cl_checker --fv-strict` from inside the model tree: **No violations
  found.**
