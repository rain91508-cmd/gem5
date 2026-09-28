# ADR 0034: Squash Range Entry (SRE) for Lazy IQ Squash

**Status:** Implemented (verified live 2026-09-16 by the `fv-sre-dup-audit` trace: SRE issue-time checks fire on all ISA runs; see ADR 0045 for the boundary of responsibility vs the ROB free-walk range ledger and the deferred consolidation). Original: Draft (design finalized through grill session). **Amended 2026-09-26 (P7): the range key is an allocation position, not a seqnum — see the Amendment section below and ADR 0010.**
**Date:** 2026-07-29
**Author:** Grill session with Kimi
**Scope:** O3 Execute — IQ lazy squash detection, ROB squash state management
**Supersedes:**
- **D2** (`state_squash_max_seqnum` field in int_iq_cl.py / mem_iq_cl.py) — replaced by SRE's `[oldest, youngest]` range
- **D3** (sticky per-entry `squashed` flag in int_iq_cl.py / mem_iq_cl.py) — replaced by dynamic issue-time check against SRE boundary
- `state_squash_boundary[tid]` per-cluster arrays — replaced by per-SRE `boundary` field in ROB

## Amendment (P7, 2026-09-26) — range key is a position, not a seqnum

**Status of this amendment: Implemented.** The SRE *mechanism* below is still
live and unchanged in shape; only the **key** of its range predicate changed.
Read every `inst.seqnum > sre.boundary` / `oldest` / `youngest` formulation
below as the historical (pre-P7) spelling.

The seqnum-removal plan's P7
(`docs/superpowers/plans/2026-09-05-plan-set-seqnum-removal.md`) re-keyed all
functional squash-range predicates onto the ROB **allocation position** — the
`(rob_idx, window-generation)` packed counter of **ADR 0010**
(`o3_control/adr/0010-p7-squash-positions-robidx.md`). Concretely:

| ADR 0034 (historical, seqnum) | P7 (live, position) |
|---|---|
| `SRE = {state, oldest, youngest, boundary}` seqnums | `SRE = {state, youngest_pos, boundary_pos}` positions (§1) |
| `inst.seqnum > sre.boundary` (§5 issue check) | `alloc_no(inst) > sre.boundary_pos` |
| membership `oldest ≤ seqnum ≤ youngest` (§3 SRE-scan) | `boundary_pos < x ≤ youngest_pos`, by `rob_idx` membership |
| drain `committed_seqnum ≥ youngest` (§2 drain) | `last_retired_pos ≥ youngest_pos` |
| boundary set from `squash_seqnum` (§3) | boundary derived from the origin's `(instruction slot, prev)` |

The seqnum fields are still computed and carried **diagnostically** (trace
payload / gold-diff), but nothing functional reads them. Any future change to
this ADR must re-key against ADR 0010, not reintroduce a seqnum comparison.

Note also that the `Supersedes` list above names `state_squash_max_seqnum`; that
field survives in the IQ only as inert plumbing (see the plan's Phase-4
closeout), with no functional read.

## Problem

The IQ lazy-squash mechanism (ADR 0033 §5.5 / IQ_Block_Spec.md §5.5) uses a single-threshold
dynamic check at issue time:

```
is_squashed = (squash_boundary[tid] is set AND inst.seqnum > squash_boundary[tid])
```

This has three spec gaps that required workarounds (D2, D3, and the `state_squash_boundary`
field itself):

### 1. Monotonic seqnum counter (D2 gap)

Fetch's seqnum counter is monotonic across squashes — it never resets. After a squash at
boundary B, the redirect path fetches new instructions with seqnums > B as well. The
single-threshold check can't distinguish:
- Pre-squash wrong-path entries: `B < seqnum <= max_sn` (should squash)
- Post-squash redirect-path entries: `seqnum > max_sn` (should NOT squash)

**Workaround (D2):** `state_squash_max_seqnum[tid]` snapshots the youngest seqnum in the IQ
at squash time. The check becomes `boundary < seqnum <= max_sn`.

### 2. Late-arriving wrong-path entries (D3 gap)

Entries from rename/decode that are in-flight when a squash fires may arrive at the IQ after
the squash boundary is set. The dynamic check catches them (their seqnum > boundary), but the
spec's model doesn't account for them.

**Workaround (D3):** Sticky per-entry `squashed` flag set at INSERT time if
`seqnum > boundary`, persists until deallocation.

### 3. Cascading squashes

When a second squash fires while the first is still draining (lazy squash), the boundary is
overwritten. Two cases:
- **Case A (new squash seqnum < current boundary):** Lowering the boundary works. Old
  wrong-path entries keep their sticky flag (D3). New entries in the expanded range get the
  flag at insert.
- **Case B (new squash seqnum > current range, squash in redirect path):** The new squash
  comes from a branch on the redirect path of the previous squash. Everything after the new
  boundary is wrong-path, including entries from the previous redirect. The single-boundary
  model can't handle this — it would need to track multiple squash ranges simultaneously.

The current workarounds (D2+D3) handle Case A but have a **late-arrival gap** in Case B:
entries from the first squash's wrong path that arrive after the second squash fires would
not be caught (their seqnum < new boundary, and the sticky flag was never set for them).

## Proposed Design

### 1. Squash Range Entry (SRE)

A **Squash Range Entry (SRE)** is a per-thread data structure that tracks a contiguous range
of instruction seqnums dispatched to the IQ. Each SRE represents one "speculation epoch" —
the set of instructions fetched from one fetch redirect target.

```
SRE = {
    state:    2 bits   (IDLE, DISPATCHING, SQUASHING)
    oldest:   64 bits  (seqnum of first instruction dispatched to this SRE)
    youngest: 64 bits  (seqnum of last instruction dispatched to this SRE)
    boundary: 64 bits  (squash boundary; INVALID if not squashing)
}
```

**States:**
- **IDLE:** SRE is available for reuse. No entries in flight.
- **DISPATCHING:** SRE is actively receiving instructions from the current fetch path.
  `oldest`/`youngest` updated on each dispatch. `boundary` is INVALID.
- **SQUASHING:** A squash has fired against this SRE. `boundary` is set. Entries with
  `seqnum > boundary` are wrong-path and issue as NOPs. Entries with `seqnum <= boundary`
  are correct-path and execute normally. `oldest`/`youngest` are frozen.

**Per-thread SRE list:** Configurable size `cfg_num_sres` (default 4). At most one SRE is
in DISPATCHING state per thread. Multiple SREs may be in SQUASHING state simultaneously
(cascading squashes).

### 2. SRE Lives in ROB

The SRE list is maintained in the **ROB** (not IQ), because:
- ROB sees the full instruction lifecycle (dispatch → commit/squash)
- ROB already tracks per-instruction seqnum and thread ID
- Only ROB knows when all instructions from an SRE have committed (for drain detection)
- An instruction that left the IQ (issued) but is still in FUPool/LSQ can trigger a squash
  — the SRE must survive until the instruction leaves the ROB

**SRE allocation (at `rob_insert`):**
- If no DISPATCHING SRE exists for the thread, allocate an IDLE SRE → DISPATCHING.
  Initialize `oldest = youngest = inst.seqnum`.
- If a DISPATCHING SRE exists, update `youngest = inst.seqnum`.
- If no IDLE SRE is available (all in SQUASHING), `rob_insert` returns ack=False → dispatch
  blocks. This provides natural backpressure: no new IQ entries until an SRE drains.

**SRE drain (at `rob_retire` / squash walk):**
- When the ROB's committed seqnum passes `sre.youngest`, all instructions from this SRE have
  left the ROB. SRE transitions SQUASHING → IDLE.
- For squashed entries (drained as NOPs via squash walk), the ROB's squash invalidation walk
  marks them `is_squashed=True, can_commit=True`, and they retire normally (advancing head).
  So `rob_retire` handles both commit and squash-drain uniformly.

**No counter needed:** The ROB's existing `head_ptr` advancement serves as the drain
detector. When `committed_seqnum >= sre.youngest`, the SRE is fully drained. The
`committed_seqnum` is derived from the ROB head entry's seqnum (or tracked as a new
`_state_committed_seqnum[tid]` field updated at retire).

### 3. SRE Squash Processing (at `rob_squash`)

When a squash fires with `squash_seqnum`:

1. **Find containing SRE-k:** Scan SREs in order. Find SRE-k where
   `sre_k.oldest <= squash_seqnum` AND (k is the last active SRE OR
   `squash_seqnum < sre_{k+1}.oldest`).

2. **SRE-k (partial squash):**
   - If DISPATCHING → transition to SQUASHING. Set `boundary = squash_seqnum`.
   - If already SQUASHING → `boundary = min(boundary, squash_seqnum)` (boundary can only
     lower — monotonic).

3. **All SRE-j where `j > k` (full squash):**
   - Transition to SQUASHING. Set `boundary = squash_seqnum` (which is `< sre_j.oldest`,
     so ALL entries have `seqnum > boundary` → all squashed).

4. **Allocate new DISPATCHING SRE for redirect path (lazy — b1):**
   - NOT done at squash time. Done when the first post-squash instruction arrives at
     `rob_insert`. If no IDLE SRE, `rob_insert` blocks.

### 4. IQ Entry SRE Assignment

Each IQ entry stores a 2-bit `sre_id` field, assigned at dispatch time.

**Assignment flow:**
1. `rob_insert` assigns the instruction to the current DISPATCHING SRE (or allocates a new
   one). The SRE ID is included in the `RenameROBInsertResp` (extended).
2. Rename passes the SRE ID through to Dispatch via the insert response.
3. Dispatch includes the SRE ID in the `IQDispatchReq` sent to the IQ parent.
4. IQ parent routes to cluster IQs. Each cluster IQ stores `sre_id` in the entry.

**Alternative (simpler for CL):** The IQ parent tracks the current DISPATCHING SRE ID per
thread (from the SRE shadow). At dispatch, it assigns the current DISPATCHING SRE's ID to
each entry. No need to thread SRE ID through ROB insert response.

### 5. IQ Issue-Time Dynamic Check (No Per-Entry Walk)

At issue time, each cluster IQ checks:

```python
sre = sre_shadow[entry.sre_id]
if sre.state == SQUASHING and entry.seqnum > sre.boundary:
    issue_as_squashed = True  # NOP, fast-path fu_real_complete
else:
    issue_as_squashed = False  # normal issue
```

This is O(1) per entry — no per-entry walk at squash time. The squash event only updates
the SRE's `boundary` and `state` fields (O(1) per SRE, O(num_sres) total).

**Monotonicity guarantee:** A squashing SRE's boundary can only lower (via `min()`). Once
an entry is wrong-path (`seqnum > boundary`), it stays wrong-path — no flip-flopping.

### 6. SRE Shadow in IQ Clusters

The IQ parent maintains a read-only shadow of the ROB's SRE list:

```
sre_shadow[N] = [{state, boundary}]  # only state + boundary needed for issue check
```

Updated via event-driven push from ROB (on state transitions: SQUASHING entry added,
boundary updated, SRE goes IDLE). Routed through the existing `ic_squash` signal path
(Commit → backward bus → IEW → IQ parent).

**For CL modeling:** The IQ parent can query ROB's SRE state combinationally via a
`rob_sre_query(tid) -> List[SRE]` CalleeIfcCL. This avoids the broadcast plumbing — the
IQ parent calls the query each cycle (or at issue time) to refresh its shadow.

> **Amendment (2026-09-26, Design A′ of the seqnum age-key removal, ADR 0042): the query now has a SECOND consumer — Commit.** The IEW-originated squash age guard at Commit was re-keyed from the retired seqnum compare (`ic_squash_seqnum ≤ rob_youngest_seqnum`) onto an **SRE cancel test**: the report carries the requesting instruction's `sre_id` (`ic_mispredict_inst[0].ic_misp_sre_id` on the branch path, `ic_squash_sre_id[tid]` on the memory-violation path), Commit reads `rob_sre_query()` and **indexes that one SRE** (a direct 4:1 lookup, not a scan/CAM), and rejects iff `state == SQUASHING and req_pos > SRE[sre_id].boundary_pos`. So `rob_sre_query` is now read by **both** the IQ (issue-time shadow) and Commit (IEW-squash guard); the ROB exposes a single combinational CalleeIfcCL and both consumers alias it. This makes the SRE list load-bearing for Commit, not just the IQ — the reason ADR 0042 is a standalone ADR rather than a footnote here. The seqnum-`boundary` payload remains in the query for diagnostics; the position predicate uses `boundary_pos`.

### 7. What This Eliminates

| Current mechanism | Eliminated by |
|---|---|
| `state_squash_boundary[tid]` (per-cluster) | Per-SRE `boundary` in ROB |
| `state_squash_max_seqnum[tid]` (D2) | SRE's `[oldest, youngest]` range |
| Sticky per-entry `squashed` flag (D3) | Dynamic check `seqnum > sre.boundary` |
| Per-thread single boundary | Per-SRE boundary (handles cascading squashes) |
| Counter increment/decrement logic | ROB `head_ptr` advancement (drain detection) |

### 8. Edge Cases Handled

**Cascading squash — Case A (new squash seqnum < current boundary):**
SRE-k's boundary lowers via `min(boundary, new_seqnum)`. Dynamic check catches newly-wrong-
path entries automatically (their seqnum > lowered boundary). No per-entry walk.

**Cascading squash — Case B (new squash seqnum > current range):**
The squash comes from a branch on the redirect path. All SREs younger than the containing
SRE are fully squashed (boundary < their oldest). The containing SRE gets boundary set.
A new DISPATCHING SRE is allocated for the second redirect.

**Squash from retired SRE (all entries committed):**
If the squash_seqnum doesn't match any active SRE's range (the SRE it belonged to has
drained), then ALL active SREs have `oldest > squash_seqnum` → all fully squashed. This
handles the case where a branch resolved after all its IQ entries drained (the ROB still
had it in flight).

**Late-arriving wrong-path entries:**
The frontend squash flush removes wrong-path entries from fetch/decode/rename pipelines.
Dispatch filters by squash boundary. Late-arriving wrong-path entries cannot reach the IQ
after the frontend flush. The SRE mechanism handles any that were already in the IQ when
the squash fired — they're caught by the dynamic check.

## Open Questions

None — all resolved through grill session.

## Implementation Plan

1. Add SRE state machine to ROB (`rob_cl.py`)
2. Add SRE shadow + `sre_id` assignment in IQ parent (`iq_cl.py`)
3. Add `sre_id` field + dynamic issue-time check in cluster IQs (`int_iq_cl.py`,
   `mem_iq_cl.py`, and other cluster IQs)
4. Wire SRE state from ROB to IQ parent (through O3Control or direct query)
5. Remove old `state_squash_boundary`, `state_squash_max_seqnum`, sticky `squashed` flag
6. Run block-level IQ tests, then integration tests
