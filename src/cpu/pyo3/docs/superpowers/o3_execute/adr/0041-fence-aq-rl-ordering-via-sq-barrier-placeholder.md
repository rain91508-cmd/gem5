# ADR 0041: Fence/AQ/RL Ordering via SQ Barrier Placeholder Reusing the Load→Store Dependency

> **Status:** Implemented (2026-09-26, commit `c30271d5f5`). Accepted (grilled 2026-09-05).
> **Supersedes (partial):** ADR 0029 — the dummy **LQ** fence entry and the
> seqnum-based `is_load_barred`/`is_store_barred` age scan. The dummy **SQ**
> fence entry is retained and repurposed as the barrier anchor.
> **Related:** [ADR 0029 (FENCE tracks via LQ/SQ entries)](0029-fence-tracks-via-lsq-entries.md),
> [ADR 0024 (LSQ gap resolution)](0024-lsq-gap-report-resolution-decisions.md)
> **Motivation:** remove all functional uses of the fetch seqnum
> (`seqnum` must be diagnostic-only, per the hardware-design goal).

> **Superseded (partial) by [ADR 0043](0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) §10 (2026-10-05, LSQv2 only):** for the LSQv2 architecture, PURE placeholders (FENCE, aq-load anchors) occupy a **VSQ entry only** — no PSQ slot, no free-list credit, never NSQ/ORB (this ADR's "SQ entry + PSQ slot" shape is superseded for pure placeholders under the free-list PSQ). The barrier-placeholder *concept* (born frontier-holding, released at the ROB head, straddling FENCE/aq/rl) is retained and re-expressed via the VSQ-entry `barrier`/`barrier_processed` flags + the visibility frontier's barrier clause. `rl`-stores/aq-AMOs keep real PSQ entries. ADR 0041 remains the live record for the v1 model.

## Context

FENCE / `.aq` / `.rl` ordering decomposes into four instruction pairs:

| Pair | Ordering requirement | Existing mechanism |
|---|---|---|
| st → st | younger store waits on older store | SQ is program-ordered — free |
| ld → st | younger load waits on older overlapping store | existing address-overlap SQ scan |
| **ld → ld** | younger load waits on older fence-load / acquire | **none — seqnum age scan** |
| **st → ld** | younger store waits on older acquire-load | **none — seqnum age scan** |

ADR 0029 implements the missing two pairs by scanning LQ/SQ for older
un-completed fence/acquire/release entries via `entry["seqnum"] < seqnum`
(`lsq_parent_cl.py:1002-1037`). That is a 48-bit comparator network in the
LSQ insert path — the seqnum used functionally, violating the
diagnostic-only goal.

**Key observation:** LSQ insertion is strictly in program order (dispatch
inserts head-of-queue first). Therefore "older than me" == "already present
in the table when I insert". An age *comparison* is unnecessary — an
active-barrier *presence* test has identical semantics.

## Decision

**Ordering is anchored by placeholder entries in the SQ, and younger
operations depend on them through the existing load→store dependency
mechanism — extended with one `barrier` flag so an active placeholder
always-overlaps.**

### 1. Anchor allocation

- **FENCE (any variant):** allocates ONE placeholder entry in the SQ with
  `is_fence_store=True` and `barrier=True`. The ADR 0029 dummy **LQ**
  entry is removed entirely (a full `fence rw,rw` no longer calls
  `insert_load`).
- **Load with `aq`:** its REAL LQ entry keeps `is_acquire=True`; in
  addition a placeholder SQ entry with `barrier=True` is allocated at the
  same dispatch position. (The aq load itself cannot anchor ld/ld or
  st/ld from the LQ, because the dependency mechanism only scans SQ.)
- **Store with `rl`:** its own SQ entry serves as the anchor — set
  `is_release=True` **and** `barrier=True` on the real entry. No extra
  placeholder.

### 2. Dependency enforcement (the `barrier` flag)

The existing load→store dependency check (younger load scans older SQ
entries for address overlap) gains one term:

```
wait_on_entry = address_overlaps(load, entry) OR entry.barrier (active)
```

While a placeholder is **active**, every younger load waits on it
regardless of address — this is the unconditional ld/ld edge.

For **st/ld** (younger store waits on older acquire-load): **SQ program
order alone enforces it — no additional gating.** The placeholder occupies
the acquire-load's program-order position in the SQ, and store memory
writes are commit-gated (`canWB` is set by `_commit_stores` at the
commit boundary), so no younger store can write back before the
placeholder commits. This is the same reason st/st ordering is free.
The `barrier` flag gates ONLY the load side (ld/ld).

### 3. Placeholder lifecycle

| Phase | Action |
|---|---|
| Dispatch | allocate SQ placeholder (`barrier=True`); FENCE no longer allocates an LQ entry |
| Active | bars younger loads (always-overlap term) and younger stores (commit-order term) |
| Trigger executes | the corresponding fence completes / aq load executes → placeholder **disabled** (`barrier=False`), un-barring younger **loads**; younger **stores** were never gated by the flag — they wait only for the placeholder's **commit**, which SQ program order already guarantees |
| Commit/squash | placeholder commits like any SQ entry (it stores nothing); squash invalidates it like any SQ entry — no special seqnum logic |

Disabling at execution (not commit) releases younger **loads** early —
matching ADR 0029's semantics that a completed barrier no longer bars
younger ops. Younger **stores** are released by the placeholder's commit
via SQ order; per the user's grilled design ("stores wait for the
placeholder to commit first"), and both release paths satisfy freeing
the barrier.

### 4. What is removed

- `is_load_barred(seqnum)` / `is_store_barred(seqnum)` seqnum
  comparisons in `lsq_parent_cl.py` — replaced by the barrier term in the
  SQ scan (loads) and the commit-order check (stores).
- The `is_fence_load` LQ flag and the dummy LQ fence entry.
- `fence_complete` seqnum matching — the placeholder is disabled by the
  fence's own completion event (identified by `sq_idx`), not by CAM.
- Non-spec release matching (`nonSpecInstReady(seqnum)`) is already
  covered by the seqnum-removal plan's `sq_idx`/rob_idx decision and is
  not re-specified here.

### 5. Cost / HW translation

One `barrier` bit per SQ entry (plus existing `is_fence_store` /
`is_acquire` / `is_release` flags). The load's SQ scan adds one OR term.
No comparators, no new tables, no seqnum anywhere in the path. Placeholders
consume SQ slots only while active; fence/aq/rl are rare
(<0.1% dynamic), so SQ capacity impact is negligible (same argument as
ADR 0029).

## 6. As-implemented (2026-09-26, commit `c30271d5f5`)

The mechanism landed as specified, mapped onto the CURRENT load-wait
machinery — Revision 6b (2026-08-29), which postdates the §2 wording —
with five translation choices, all within §1–§4:

1. **Enforcement via the Rev-6b positional gate, not an OR-term in an
   address scan.** Each load's LQ entry holds its youngest older store's
   `sq_idx` (computed at dispatch from the SQ tail) and is released by
   SQStoreCL's `clear_youngest_pointer(sq_idx)`. An active placeholder in
   the SQ IS that youngest older store — the unconditional ld→ld edge is
   positional, covering "regardless of address" for free. The
   dispatch-time counting guard is
   `valid && !eff_addr_valid && (!is_fence_store || barrier)`: a
   DISABLED placeholder is transparent and cannot mask an older
   un-translated store.
2. **Disable events.** FENCE: the placeholder disables in the existing
   skip-D-cache-writeback commit path (`barrier=False` +
   `clear_youngest_pointer(idx)`), tick N, guaranteed ahead of the
   `up_clear` pop. `.aq` load: the parent fires
   `parent_sq_disable_barrier(entry["sq_idx"])` at execute — the LQ entry
   learns its placeholder's slot at dispatch (the AMO-pair `sq_idx`
   analogy). The child clears `barrier` unconditionally but fires
   `clear_youngest_pointer` ONLY for `is_fence_store` placeholders: an
   aq/rl AMO's real store half keeps its translate-time release channel
   (the Rev-6b contract — release only after the violation scan ran).
3. **aq placeholder = `is_fence_store=True` + `barrier=True`** so it
   reuses the existing data-less commit path; its `non_spec` payload is
   inert on a never-translating entry.
4. **Commit/pop.** "Commits like any SQ entry" needed a completion: the
   skip-writeback path emits no D-Cache ack, so a per-tid
   `pending_fence_pop_tid` consumed in `up_clear` frees the committed
   head placeholder. (A buffered disable variant was rejected: it let the
   pop race the release and leak held loads.)
5. **StoreSet.** `populate_lfst` is skipped for placeholders — a
   dependent tagged with a never-translating producer's `sq_idx` would
   dangle forever.

Deleted per §4: `_is_load_barred`/`_is_store_barred` and their gating,
the `is_fence_load` dummy-LQ machinery, and the entire `fence_complete`
chain (commit → iew → o3_control → o3_core → both LSQ children).
Validation: SQStore 117 / LQCore 118 / LSQParent 265 / IEW 112 / IQ 132 /
Dispatch 47 / StoreSet 22; rv64ui-p-fence_i PASS@2089 with an
instruction-identical commit stream vs pre-change canonical;
rv64mi-p-csr PASS@3506; rv64ua-p-amoadd_d PASS@1081.

> **Superseded in part (2026-09-26, Design B of the seqnum age-key removal, ADR 0042): the placeholder RELEASE channel is no longer `clear_youngest_pointer`.** Choices 1 and 2 above mapped the placeholder onto the Rev-6b per-LQ-entry `youngest_older_store_sq_idx` pointer, released by `clear_youngest_pointer`. That pointer, its `-1` sentinel and the clear broadcast were **deleted** when the commit hold was re-derived from the SQ side. The placeholder semantics are **unchanged and preserved**: an ACTIVE placeholder (`is_fence_store && barrier`) is un-scanned and therefore becomes part of SQStoreCL's per-thread `sq_oldest_unscanned`, holding younger loads at the LQ pop gate until it is disabled; a DISABLED placeholder (`barrier == False`) is **transparent** (skipped by the un-scanned scan) — exactly the Rev-6b dispatch-time guard's intent. The FENCE disable event and the aq-load `parent_sq_disable_barrier(col)` disable event are unchanged; only the release's wire (a per-thread `oldest_unscanned_update` push vs. the LQ-wide `clear_youngest_pointer` equality scan) changed. See ADR 0042 and LSQ_Block_Spec.md §3.10.
