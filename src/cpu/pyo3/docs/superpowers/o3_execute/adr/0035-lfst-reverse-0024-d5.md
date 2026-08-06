# ADR 0035: LFST Populate-at-Dispatch + Clear-at-Translation (reverses ADR 0024 D5)

**Date:** 2026-08-05
**Status:** Accepted
**Supersedes:** ADR 0024 Decision 5 (only D5; ADR 0024 D1-D4, D6 stand)
**Context:** `rv64ui-p-sh` correct-path LSQ deadlock root-cause analysis.

---

## Context

ADR 0024 Decision 5 (2026-07-08) wired `StoreSetCL.issue_store(seqnum, ssid)` to
fire when an SQ entry reaches `fsm='executed'` (PA + data valid), populating the
LFST at store-execute time. D5 explicitly **rejected** populate-at-dispatch with
the rationale: *"LFST would point to stores that haven't issued yet, causing
loads to wait for stores still in the SQ."* D5 also specified **no LFST clear
mechanism** at all — LFST entries persist until squash-recompute.

The `rv64ui-p-sh` correct-path deadlock (2026-08-05) root-caused to this design:
the LFST is populated at `fsm='executed'` and **never cleared**, so a load
querying `check_inst` at dispatch receives a producer seqnum for a store that
has already reached `executed` and already fired its one-shot
`dependents_broadcast`. The load's dependent-setup pathway then unconditionally
sets `pending_producers=1`, but the producer will never broadcast again →
`pending_producers` never decrements → the load parks forever → ROB head stalls
→ branch-IQ cluster fills → dispatch blocks → TIMEOUT.

A plan-revision analyzer (2026-08-05) confirmed the StoreSet mechanism's
**invariant** must be: *LFST valid ⟺ store dispatched but not yet translated.*
gem5's reference implementation (`src/cpu/o3/store_set.cc`) upholds exactly this
invariant: `insertStore` populates at dispatch (`MemDepUnit::insert`), and
`issued` clears at store issue (`store_set.cc:294-296`). For a store, IQ-issue
= STA = address translation.

## Decision

Reverse ADR 0024 D5 on three axes, plus add an in-flight check and re-key the
LFST by SQ index:

1. **LFST keyed by `sq_idx`, not `seqnum`.** `state_LFST[ssid]` stores the
   producer's SQ entry index. `check_inst(pc)` returns
   `(valid, ssid, producer_sq_idx)`. This makes both the dependent-setup and
   the clear O(1) direct-index operations — no O(SQ_size) CAM scan (HW-friendly:
   real LSQs use SQ pointers, not seqnum CAMs). `seqnum` is retained as an
   identity tag (for squash ordering and a recycle-guard on the in-flight
   check) and is carried on the LQ entry alongside `producer_sq_idx`.

2. **LFST populate at dispatch.** `insert_store` (dispatch) calls
   `populate_lfst(ssid, sq_idx)`, replacing D5's `issue_store` firing at
   `fsm='executed'`. Overwrites any prior `LFST[ssid]` (youngest store wins —
   matches gem5). D5's rejection rationale was wrong: pointing loads at
   unissued stores **is** the LFST's purpose.

3. **LFST clear at store address translation.** When the SQ entry hits
   `set_phys_addr` → `fsm='translated'`, fire `clear_lfst(ssid, sq_idx)`.
   Guard: only invalidate if `validLFST[ssid] AND LFST[ssid] == sq_idx`
   (gem5-style — so a younger same-SSID store's entry isn't wrongly cleared).
   The SQ entry already carries its `ssid` from dispatch, so the clear is
   CAM-free. **CL refinement over gem5:** gem5 clears at IQ-issue (before PA is
   known); CL clears at translation (when PA becomes known). This is safe and
   tighter for CL because CL forwards on **physical addresses**
   (`sq_store_cl.py` `forward_query` skips stores without `eff_addr_valid`) —
   the prediction is needed exactly until the store's PA is known, after which
   `forward_query` + the ADR 0027 `waiting_sq_idx` dynamic-dependency path own
   RAW resolution. Clearing at translation eliminates the gem5 issue→translate
   mispredict window for CL.

4. **In-flight check variant A at dependent-setup.** `set_dependent(producer_sq_idx, producer_seqnum, lq_idx)`
   direct-indexes `sq[producer_sq_idx]` and sets `dependents[lq_idx]` +
   `pending_producers=1` ONLY if `entry.valid AND entry.seqnum == producer_seqnum AND NOT entry.eff_addr_valid`.
   Otherwise it skips `pending_producers` (the store has translated →
   `forward_query` + `waiting_sq_idx` handle RAW). The `seqnum` tag guards
   against recycled `sq_idx` slots (producer committed + slot reused on the
   STD-before-STA fast path). This covers the dispatch→setup race where a store
   translates + broadcasts between the load's dispatch (`check_inst`) and the
   load's dependent-setup one cycle later.

5. **Squash recompute carries `sq_idx`.** `state_storeList_*` tracks
   `(seqnum, ssid, sq_idx)`. On squash, invalidate younger entries and recompute
   `LFST[ssid] = sq_idx` of the max-seqnum surviving store per affected SSID
   (`seqnum` still drives ordering; `sq_idx` is what gets stored).

## Rationale

- **Restores the gem5 invariant** (LFST valid ⟺ store dispatched but not yet
  issued/translated), which D5 violated by populating at execute and never
  clearing.
- **Eliminates the stale-prediction deadlock.** The LFST can no longer hold a
  seqnum for a store that has already broadcast, so `pending_producers` is set
  only for genuinely pre-translation producers that will broadcast to decrement
  it.
- **HW-friendly.** `sq_idx` keying removes the O(SQ_size) CAM scan in
  `set_dependent` (O(1) direct index + O(1) seqnum tag check) and makes the
  clear CAM-free. Real LSQs use SQ pointers.
- **CL-correct.** Clearing at translation (not IQ-issue) matches CL's PA-based
  forwarding: the prediction is active exactly while the load cannot forward.

## Consequences

- `StoreSetCL` interface changes: `issue_store` removed; `populate_lfst` +
  `clear_lfst` added; `check_inst` 3rd return is `producer_sq_idx`; `sq_idx`
  added to `state_storeList_*` and to the SQ entry's `ssid`-carry path.
- `sq_store_cl.py`: `up_once_store_executed` → `issue_store` call site removed;
  `clear_lfst` fired at `fsm='translated'`; `set_dependent_by_seq` →
  `set_dependent` (direct index + in-flight check, returns bool).
- `lsq_parent_cl.py`: `insert_store` calls `populate_lfst`;
  `pending_insert_load_dependents_setup` calls `set_dependent` conditionally on
  the boolean return; LQ entry carries `(producer_sq_idx, producer_seqnum)`.
- Block tests for StoreSet/SQStore/LSQParent updated for the new interfaces
  (test-infra mechanics; no semantics change).
- **The mechanism is correct but inactive until the LQ violation detector is
  fixed** (separate problem: LQ ring head-stuck-at-hole in `lq_core_cl.py`).
  With fast DTLB, stores translate before same-store-set loads dispatch, so the
  LFST is already cleared when loads query it — the mechanism correctly makes
  no prediction in that case. The mechanism becomes *active* (and the SSIT
  trains it) only once the violation detector catches store-after-load
  ordering violations. The `rv64ui-p-sh` deadlock is broken by this ADR (the
  stale-prediction parking is gone); full PASS requires the separate LQ ring
  fix.

## Post-commit update (2026-08-05) — Problem 3 DONE; mechanism ACTIVE

The separate LQ ring fix (Problem 3) has landed in `lq_core_cl.py` and is
COMMITTED alongside this ADR:

- **Part A — `commit_loads` hole-skip:** advance `state_lq_head` past
  squashed invalid entries instead of breaking. Restores the invariant
  `state_lq_head[tid] = oldest VALID LQ entry for tid`.
- **Part B — `violation_check` full-range scan:** scan the full per-thread
  LQ range with `valid`/`tid` guards (replaces the head/tail-bounded walk).
  Defensive hardening matching the §3.7 snoop pattern; correct regardless of
  ring head/tail state.

With Problem 3 in place, the violation detector catches store-after-load
ordering violations → SSIT trains → this ADR's LFST mechanism becomes
**active**. Result (canonical, `det=1`): `rv64ui-p-sh`/`sb`/`sw`/`sd` all
PASS (sh/sb/sw were the original targets; sd was DEFECT B, incidentally
fixed). Block tests 100%. **Problem 3 is INNOCENT of the det=0 load
regression** — isolation A/B confirmed Problem 1+2 ALONE already fails
`lb`/`lbu`/`lhu`/`ld` det=0.

**Problem 4 (OPEN, separate):** a missing scheduling constraint (Trap
#13/#19) exposed by Problem 1/2's code-change schedule shift causes
`lb`/`lbu`/`lhu`/`ld` to FAIL under the default `det=0` schedule
(path/seed-dependent; `det=1` + all 50 `PYMTL3_SCHED_PERM_SEED` PASS;
SCHED_BISECT N/A). NOT a regression from this ADR or Problem 3. Diagnose
as a separate track.

## References

- [ADR 0024 Decision 5](0024-lsq-gap-report-resolution-decisions.md) — the
  reversed decision.
- [ADR 0027](0027-sta-std-store-decomposition.md) — STA/STD decomposition +
  `waiting_sq_idx` dynamic dependency (the post-translation RAW path this ADR
  defers to; unchanged).
- gem5 `src/cpu/o3/store_set.cc` — `insertStore` (populate at dispatch) +
  `issued` (clear at store issue).
- Plan-set: `docs/superpowers/plans/2026-08-05-plan-set-iq-deadlock-sh.md`
  (Problem 1+2+3 authorized; Problem 3 verification + Problem 4 flag).
