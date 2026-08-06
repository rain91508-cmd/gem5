# Plan-Set: rv64ui-p-fence_i FAIL — SQ insert constraint misuse (cross-cycle serialization)

**Date:** 2026-08-06
**Status:** Phase 2 (round 1) hit a plan gap (UpblkCyclicError via `up_once_store_translated → violation_check` cycle). Plan revised (round 2): in-spec extension — extract `violation_check` call into `up_once_violation_push` (mirrors LQ's `up_once_violation_process`). User grill gate passed on the original mechanism; the revision is an in-spec extension (same Trap #17 Pattern 1, additional site) — no re-grill needed. Awaiting Phase 2 (round 2) implementer.

---

## Cross-Fix Conflict Section

Single problem. No cross-fix conflicts.

---

## Problem 5b: rv64ui-p-fence_i remaining FAIL — SQ insert constraint misuse

### Root cause (refined)

The constraint `U(s.sq_store.up_process) < U(up_process)` at `lsq_parent_cl.py:2005` is a **misuse**: it tries to force cross-cycle ordering ("child processes N-1's data before parent arms N's data"), but cross-cycle handoff is the job of `@update_ff` registers, NOT constraints. Constraints enforce same-cycle combinational data-dependency ordering only. This misused constraint creates the `pending_insert_processed` overwrite race:

- Cycle N: `sq_store.up_process` runs FIRST (forced by the misused constraint), reads stale pending (from N-1). Then `parent.up_process` runs, calls `sq_store.insert` → sets `pending_insert=True, pending_insert_processed=False` (for cycle N).
- Cycle N+1: `sq_store.up_process` runs first, processes cycle-N insert → sets `pending_insert_processed=True`. Then `parent.up_process` runs, calls `sq_store.insert` for cycle-N+1 store → overwrites `pending_insert_processed=False`.
- Cycle N+2: `up_clear` (@update_ff) sees `pending_insert_processed=False` → skips commit. Cycle-N insert's tail advancement is LOST. The store is orphaned (in SQ array but beyond `tail`), `iew_has_stores` drops prematurely, fence.i releases, fetch reads stale bytes.

### Evidence (5 lines)

```
[LSQ_INSERT_STORE] seq=8663 sq_idx=18 sq_alloc=18 sq_tail=15 sq_head=13 sq_count=2  ← first insert, tail=15
[LSQ_INSERT_STORE] seq=8665 sq_idx=19 sq_alloc=19 sq_tail=15 sq_head=13 sq_count=2  ← second insert, tail STILL=15
[SQ_TAIL_COMMIT] seq=8665 tail=16 count=3                                            ← only ONE tail commit (seq=8663 lost!)
[SQ_WALK_START] youngest=8666 head=13 tail=16 count=3 storesToWB=0                  ← tail=16, idx=18,19 beyond tail
[TB_IFETCH] cyc=6277 w3=0x22b68693  /  [TB_STORE] cyc=6491 pa=0x8000200c idx=18     ← fetch reads stale, store lands 214c later
```

### Constraint graph (current) — classified

| Constraint | Location | Classification |
|------------|----------|----------------|
| `U(s.sq_store.up_process) < U(up_process)` | `lsq_parent_cl.py:2005` | **MISUSE** — forces cross-cycle child-before-parent ordering. Should be deleted. |
| `M(s.sq_store.insert) < U(s.sq_store.up_process)` | (ABSENT — dropped at `sq_store_cl.py:1503-1512`) | **MISSING LEGITIMATE** — needed for same-cycle processing. Was dropped because it cycles with the misused U<U. |
| (other insert-path constraints) | `sq_store_cl.py:1470-1522`, `lsq_parent_cl.py:1940-2026` | Review for legitimacy — most are same-cycle M<U for rdy/insert wiring. |

### Correct data-flow model (same-cycle processing, 1-cycle back-to-back)

- Cycle N: `parent.up_process` (@update_once) calls `sq_store.insert` → sets `pending_insert=True, pending_insert_processed=False` (Layer-1 method, same-cycle visible). Then `sq_store.up_process_insert` (@update_once, after insert via `M(insert) < U(up_process_insert)`) processes pending → sets `pending_insert_processed=True`. SAME-CYCLE processing.
- Cycle N+1: `sq_store.up_clear` (@update_ff, runs FIRST) sees `pending_insert_processed=True`, commits tail to `state_store_tail`, clears `pending_insert` and `pending_insert_processed`. Then a new insert at N+1 starts fresh. 1-CYCLE BACK-TO-BACK.

Minimal legitimate constraint: `M(s.sq_store.insert) < U(s.sq_store.up_process_insert)` (same-cycle M<U).

### Constraint cycle (why the naive fix fails)

Adding `M(s.sq_store.insert) < U(s.sq_store.up_process)` propagates (because `sq_store.insert` is called by `parent.up_process`) to `U(parent.up_process) < U(sq_store.up_process)`. This cycles with the existing `U(sq_store.up_process) < U(parent.up_process)` (line 2005). The two constraints order the same pair of `up_process` blocks in opposite directions.

### Method split proposal (the mechanism)

Split `sq_store.up_process` into:
- **`up_process_insert`** — processes `pending_insert` and `pending_set_phys_addr` (the work that has the same-cycle M<U dependency on `insert`/`set_phys_addr`).
- **`up_process_forward`** — processes `pending_forward` and other work that does NOT depend on `insert`/`set_phys_addr` same-cycle.

Then:
- **Add:** `M(s.sq_store.insert) < U(s.sq_store.up_process_insert)` and `M(s.sq_store.set_phys_addr) < U(s.sq_store.up_process_insert)` (same-cycle M<U, legitimate).
- **Delete:** `U(s.sq_store.up_process) < U(parent.up_process)` at `lsq_parent_cl.py:2005` (the misused cross-cycle U<U).
- **Order the two sq_store sub-blocks** if needed: `U(up_process_insert) < U(up_process_forward)` or leave unconstrained if independent.

This breaks the cycle: `M(sq_store.insert) < U(sq_store.up_process_insert)` now only implies `U(parent.up_process) < U(sq_store.up_process_insert)`, which does NOT cycle because the misused `U(sq_store.up_process) < U(parent.up_process)` is deleted and `up_process_forward` is not constrained against `parent.up_process`.

### Symmetric LQ path — already correctly fixed (the template)

The LQ path (`lq_core_cl.py` + parent) was already fixed in a prior A1+B1 fix:
- **Deleted** the misused `U(lq_core.up_process) < U(parent.up_process)`.
- **Added** `M(insert) < U(up_process)`.
- **Split** violation-checking into a separate `up_once_violation_process` block.

The SQ path's comment at `lsq_parent_cl.py:1998-2004` claims to "mirror the LQ path" but actually **kept** the misused U<U and **dropped** the legitimate M<U — the mirror direction is backwards. This fix makes SQ actually match LQ.

### Affected block(s)/functions

- **SQ Store** (`sq_store_cl.py`): split `up_process` into `up_process_insert` + `up_process_forward`; add `M(insert) < U(up_process_insert)` and `M(set_phys_addr) < U(up_process_insert)` constraints.
- **LSQ Parent** (`lsq_parent_cl.py`): delete the misused `U(s.sq_store.up_process) < U(up_process)` constraint at line 2005 (and the symmetric one for `set_phys_addr` if present); update the comment.

### Repro recipe + validation test set

```bash
export PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-fencei-pymtl3
export PYTHONPATH="$PYO3_PYMTL3_COPY:$PYO3_PYMTL3_COPY/pyisa/out"
export PATH="/home/cp/gem5/src/cpu/pyo3/spike-deps/dtc-src:$PATH"
PYTHONHASHSEED=1 python3 /home/cp/gem5/src/cpu/pyo3/tools/diag/commit_log.py \
  --test rv64ui-p-fence_i --max-cycles 200000
# Expected current: HALTED exit=5 (det=0) / exit=7 (det=1)
```

Validation set the fix must pass:
- **Target:** `rv64ui-p-fence_i` PASS (exit=1) under both det=0 and det=1.
- **Regression:** full `rv64ui-p-*` suite (50 tests) — no new failures, especially the store family `sb/sh/sw/sd` and loads `lb/lbu/lh/lhu/lw/lwu/ld`.
- **Block tests:** SQStore, LSQParent, LQCore, IEW, Commit, ROB — no new failures.
- **Constraint checker:** PendingVarCheckPass — 0 violations.

### Spec/ADR ref + flags

- **LSQ_Block_Spec.md** — the spec assumes SQ insert is atomic. The 3-stage pipeline (parent CalleeIfcCL → parent up_process → sq_store insert → sq_store up_process → sq_store up_clear) violates this. **SPEC GAP (low severity):** the spec should document the insert-to-tail-advance latency (1 cycle after this fix) and the same-cycle M<U contract. The fix itself follows the already-validated LQ pattern, so no new design decision is needed; the spec update can be a follow-up.
- **Commit_Block_Spec.md §3.5** (non-speculative guard) — spec correct; bug is upstream.
- **ADR 0029** (fence via LSQ entries) — not directly relevant.
- **Trap #17 Pattern 1** (UpblkCyclicError resolution via method split) — the canonical pattern this fix follows.

**No hard-decision flag:** the mechanism is determined (match the LQ pattern). The only choice is whether to also update the spec doc, which can be a follow-up.
**HW-friendly:** the split + same-cycle M<U translates to hardware (combinational insert-then-process within one cycle, registered tail commit at the clock edge). Not HW-unfriendly.

---

## Plan revision (round 2) — additional split for `up_once_store_translated`

### Plan gap (from Phase 2 round 1 implementer)

The original mechanism (split `up_process`, add M<U, delete misused U<U) was faithfully translated but hit `UpblkCyclicError` during elaboration. The cycle is NOT just the direct `up_process → up_process` cycle. There is an additional 6-edge cycle:

`up_once_store_translated → violation_check (CallerIfcCL) → M(violation_check) < U(lq.up_once_violation_process) → U(lq.up_once_violation_process) < U(parent.up_process) → parent.up_process calls insert → M(insert) < U(up_process_insert) → U(up_process_insert) < U(up_once_store_translated) = CYCLE`

The original plan-set missed this because SQ's `up_once_store_translated` calls `violation_check` (which has an M<U constraint), unlike LQ's `up_once_load_translated` which calls `forward_query` (no M<U — C10 removed it). So when the M<U on `insert` is added, it propagates through `up_once_store_translated → violation_check` to create the larger cycle.

### Revised mechanism (in-spec extension — same Trap #17 Pattern 1, additional site)

**Step 5 — Extract the `violation_check` call from `up_once_store_translated` into a new `@update_once` block `up_once_violation_push`, mirroring LQ's `up_once_violation_process` extraction:**

- `up_once_store_translated` (after split) — does the store-translation work but does NOT call `violation_check`. Instead, it buffers the violation info to `pending_violation_push_*` variable(s).
- `up_once_violation_push` (new `@update_once` block) — reads the `pending_violation_push_*` and calls `violation_check`.
- New constraint: `U(up_once_store_translated) < U(up_once_violation_push)` (the push runs after the translation buffers the info).
- Mirror LQ's `up_once_violation_process` constraints exactly — read `lq_core_cl.py:1347-1484` for the template.

The cycle is cut because `up_once_store_translated` no longer directly calls `violation_check`; the M<U on `violation_check` now propagates only to `up_once_violation_push`, which is not in the `up_process_insert → up_once_store_translated` chain.

### In-spec extension confirmation

This is the SAME mechanism (method-split to resolve constraint cycle by extracting a cross-block call into a separate @update_once block, matching the LQ template) applied to one additional site (`up_once_store_translated`'s `violation_check` call). NOT a new mechanism. No user re-grill needed.

### Other potential cycles

Audited: all other cross-block CallerIfcCL calls from SQ @update_once blocks are safe (no M<U constraints that could form cycles). No additional splits needed.
