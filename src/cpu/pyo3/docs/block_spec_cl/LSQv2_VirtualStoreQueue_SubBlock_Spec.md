# LSQv2_VirtualStoreQueue (VSQ) — the store order ledger (post-commit only) — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (sizes), §3 (call discipline)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W1/W12/W13/W17
> **Behavioral reference:** XS `VirtualStoreQueue.scala` (XS spec §7.7)
> **gem5 reference:** none (gem5 has a single SQ; the virtual/physical split is XiangShan's)
> **Implementation:** `pymtl3/o3/lsq_v2/virtual_store_queue_cl.py`
> **ADRs carried:** ADR 0041 (barrier placeholders), ADR 0010/P7 (positional commit discipline), D1-R2 (**no pre-commit drain**), 2026-09-30 invariant `squash ∩ canWB = ∅`

A store that becomes visible outside the core can never be taken back, so it may leave only (a) in program order and (b) after it is known safe — in v2, **safe means retired, nothing earlier** (D1-R2). The VSQ is the store's **program-order ledger + safety registrar**: one virtual entry per store **uop** (a vector uop maps 1:N onto `req_num` physical slots), a retire walk driven by the frozen `commit_stores` port that converts retirements into **physical** retire-pointer advances, and a snapshot-per-entry recovery that restores the physical pointer exactly after a redirect. It holds **no store data** — that is PSQ's job. One sentence: **decide when each store turns from speculative into releasable, and restore the ledger and the physical pointer together after a flush.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **D1-R2:** **pure post-commit drain — there is no `preCommitPtr`** (XS's early-release-at-ROB-head path is not built). `retired_ptr` is the only safety frontier.
- **I4:** `squash ∩ canWB = ∅` (2026-09-30) — the cancel window never covers a physical slot already past the retire frontier; this spec asserts it, PSQ enforces the data-side.
- **I1 (store half):** one **physical** slot per flow; a vector store uop = **one** virtual entry with `req_num == num_ls_elem` physical slots (the load-side asymmetry — VLQ entries are per-flow, VSQ entries per-uop — is XS's design, carried deliberately).
- **V13 / I2:** `VSQSize = 128` parity / 32 scaled; `VSQSize == PSQSize × StoreQueueMultiple` (Block §2.6); no local constants.
- **ADR 0041:** barrier placeholders dispatch through the store path (`barrier=True`, parent §3.1): one virtual entry, `req_num = 1` physical slot; the placeholder's frontier/drain semantics are PSQ-side (PSQ §3.6), the VSQ treats it as an ordinary entry.
- **I5/I6:** ≤ 1 call per interface per cycle; det=1.
- **Parent §3.2 (order 2) / §3.3 / §4.2:** cancel-by-position first among the store structures; `commit_stores` → retire walk → PSQ `set_can_wb_range`; recovery `SQ_R` ≤ 4 CL cycles (cancel-clear → enq rollback → snapshot restore → PSQ clean).

## 1. Interfaces

Widths: `VsIdxW = ceil(log2(VSQSize))`; physical pointers are monotone extended counters (`phys mod PSQSize` for the slot) — PSQ borrows the physical enq pointer from here (XS parity: PSQ holds no enq pointer of its own).

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Per-cycle bound | Semantics |
|---|---|---|---|---|
| `enq_alloc` | Dispatch router (W1) | `(tid, reqs: [(rob_idx, uop_idx, req_num, barrier)] ≤ StoreInsertPorts)` | 1 call | **All-or-nothing** virtual+physical reservation (§3.1). Returns per-req `(virtual_pos, phys_start)` combinationally (ADR 0024 D1) — `virtual_pos` is the caller-visible `sq_idx` echoed back at `commit_stores`/`insert` dependents. |
| `retire_walk` | Commit router (W12; the frozen `commit_stores(tid, youngest_seqnum, retire_pos)`) | `(tid, retire_pos)` | 1 call | Advance the retire frontier over virtual positions `≤ retire_pos` (§3.2); `retire_pos = −1` is a hard error (P7). No-op if no advance. |
| `cancel_after` | Squash fan-out (W13, order 2) | `(tid, boundary_pos)` | 1 call | Cancel virtual entries `> boundary_pos` and restore the physical enq pointer by snapshot (§3.3). |

### 1.2 Outputs to PSQ (free internal interfaces, Block §3.6)

| Output | Payload | Per-cycle bound | Semantics |
|---|---|---|---|
| `set_can_wb_range` | `(tid, phys_lo, phys_hi)` | ≤ 1/cycle | The physical range that became safe this retire walk — PSQ's commit scan marks `ctrl.committed` on conditioned entries (PSQ §3.5). Fired only when the frontier advances. |
| `redirect_ptr` | `(tid, phys_ptr)` | ≤ 1/cycle (recovery) | The recovered physical enq pointer — PSQ cleans `(redirect_ptr, old_phys_enq)` and re-bases its ready pointers (recovery step 4). |

### 1.3 Combinational reads

| Read | Consumer | Value |
|---|---|---|
| `virtual_free` / `physical_free` | dispatch `rdy()` (ANDed), status (W17) | `VSQSize − virtual_valid` / `PSQSize − (phys_enq_ptr − psq_deq_ptr)` — the latter reads PSQ's exported drain pointer (status read, never owned). |
| `phys_enq_ptr` | PSQ (borrowed — XS parity), VectorLSQ | The physical allocation tail. |
| `retired_ptr` | PSQ commit scan | The physical retire frontier (monotone). |
| `empty` / `recovering` | status / dispatch | — |

### 1.4 CallerIfcCL Outputs

None external.

**Latency rationale:** `enq_alloc` returns combinationally because dispatch threads the returned `sq_idx` into the ROB in the same cycle; `retire_walk` and `set_can_wb_range` are edge-delivered so PSQ's commit scan reads a stable frontier; `redirect_ptr` is edge-delivered so PSQ's clean sees exactly one recovered value (parent §4.2 pipelining).

## 2. Internal State

Per-thread: `state_vsq[tid] = { entries, enq_ptr, deq_ptr, phys_enq_ptr, retired_ptr, recovery_step }`.

| Field | Reset | Written by (single writer) | Meaning |
|---|---|---|---|
| `entries[i].allocated` | `False` | `enq_alloc` sets; `retire_walk`/`cancel_after` clears | Virtual entry occupied. |
| `entries[i].rob_idx` | — | `enq_alloc` (only) | Retire/cancel key. |
| `entries[i].uop_idx` | — | `enq_alloc` (only) | Debug (XS parity). |
| `entries[i].req_num` | `0` | `enq_alloc` (only) | Physical slots this uop owns (`= num_ls_elem`; scalar/barrier = 1). |
| `entries[i].barrier` | `False` | `enq_alloc` (only) | ADR 0041 placeholder marker (carried for PSQ; VSQ does not branch on it). |
| `entries[i].entry_end_sq_idx` | — | `enq_alloc` (only) | **Snapshot:** the physical enq pointer **after** this uop's allocation (`= phys_enq_ptr` post-carve). Every entry is a snapshot point (XS `StoreQueueSnapshotInterval = 1`, hard). |
| `state_enq_ptr` / `state_deq_ptr` | `0` | `enq_alloc` / `retire_walk` (+`cancel_after` rollback) | Virtual allocation / retire frontiers (extended). |
| `state_phys_enq_ptr` | `0` | `enq_alloc` (+Σ`req_num`), `cancel_after` (snapshot restore) | **Physical allocation tail** — owned here, borrowed by PSQ. |
| `state_retired_ptr` | `0` | `retire_walk` (only) | **Physical retire frontier** — the only safety frontier (no preCommitPtr). Monotone. |
| `recovery_step` | idle | the recovery sequence (§3.3) | 4-step participation in parent `SQ_R`. |

**Mutation discipline:** pointers move only inside the VSQ's `@update_once`; snapshots are write-once-per-occupancy; `state_retired_ptr` never moves backward, ever (a redirect cannot un-retire).

## 3. Functionalities

### 3.1 Dispatch allocation (`enq_alloc`)

1. **Admission (all-or-nothing, parent §3.1):** NACK unless `not recovering` AND `virtual_free ≥ |reqs|` AND `physical_free ≥ Σ req_num`. `rdy()` reflects both (reads PSQ's drain pointer — §1.3).
2. **Carve:** per request in payload order: one virtual entry at `state_enq_ptr` (write `allocated/rob_idx/uop_idx/req_num/barrier`, snapshot `entry_end_sq_idx = state_phys_enq_ptr + req_num`), advance `state_phys_enq_ptr += req_num`, then `state_enq_ptr += 1`. Return `(virtual_pos, phys_start = old phys_enq_ptr)` per request, combinationally.
3. **Asserts (hard raise):** `req_num ∈ [1, MaxFlowNum]`; no overlap with an allocated entry; `Σ req_num ≤ physical_free` (the admission already checked — defensive re-check inside the method, parent §3.1 #3 discipline).

### 3.2 Retire walk (`retire_walk` — the frozen `commit_stores`)

1. Walk virtual positions from `state_deq_ptr` up to and including `retire_pos` (cyclic compare on extended positions); every entry in the window must be `allocated` (a hole = position accounting bug → hard raise). Clear `allocated`, advance `state_deq_ptr` past the window.
2. **Physical frontier:** `state_retired_ptr := entries[retire_pos].entry_end_sq_idx` — snapshot-based, **not** a Σ`req_num` walk (the snapshot is the per-entry record of exactly that sum; assert equality with the incremental sum as a consistency check, XS's `toPhysicalQueueRetirePtr == getEntryEndSqIdx(deqPtr.head − 1)` parity).
3. Fire `set_can_wb_range(tid, old_retired_ptr, state_retired_ptr)` to PSQ when the frontier advanced (parent §3.3). `youngest_seqnum` is a diagnostic mirror (v1 parity), ignored.
4. **Asserts:** `retire_pos` inside the live window; monotone vs. the previous retire walk; the covered range is disjoint from any live cancel window (I4's VSQ-side half — a retired entry's `rob_idx` can never be flushed, so the assert should never fire; it exists to catch protocol violations upstream).

### 3.3 Redirect cancel & recovery (`cancel_after`; parent `SQ_R`, ≤ 4 cycles)

| Step | Action | XS equivalent |
|---|---|---|
| 1. cancel-clear | Clear `allocated` on virtual entries `> boundary_pos`. Whole-uop: the boundary is instruction-granular, entries are per-uop — no split-range case exists here (assert the boundary never lands inside the *physical* range of a surviving uop: `entry_end_sq_idx` of the last survivor `≤` the restored physical pointer is step 3's job). | P0 |
| 2. enq rollback | `state_enq_ptr −= cancel_count`; capture `last_valid` = the newest surviving entry (position `state_enq_ptr − 1`), or none if the queue is now empty. | P1 |
| 3. snapshot restore | `state_phys_enq_ptr := entries[last_valid].entry_end_sq_idx` if any survivor, else `state_retired_ptr` (an empty ledger restarts from the retire frontier — XS's `toPhysicalQueueRetirePtrNext` case). Fire `redirect_ptr` to PSQ with this value. **I4 assert:** the canceled physical range `(redirect_ptr, old_phys_enq_ptr)` contains no `committed` slot — that is exactly `squash ∩ canWB = ∅`. | P2–P3 |
| 4. PSQ clean | PSQ-side action (PSQ §3.7): clears the canceled physical range, re-bases ready pointers. The VSQ waits for its ack to leave recovery. | P4 |

Observable dispatch stall ≤ 4 cycles (`sqRecoverStall` equivalent, parent §4.2). `state_retired_ptr` is untouched throughout (retirements never roll back).

### 3.4 Exports & status

`virtual_free`, `physical_free` (derived), `phys_enq_ptr`, `retired_ptr`, `empty`, `recovering`; counters: `retire_per_cycle`, `cancel_count_total`, snapshot-restore-vs-Σ mismatch asserts (must be zero).

## 4. Timing

### 4.1 Intra-pass order (`@update_once`, det=1)

1. `pending_cancel_after` (recovery steps 1–3 as scheduled by the parent FSM);
2. `pending_retire_walk` (frontier advance + `set_can_wb_range` fire);
3. `pending_enq_alloc` — admission against committed free counts (freed-this-cycle entries allocatable next edge — FL-2 parity);
4. `@update_ff`.

Cancel-before-retire same cycle: a redirect killing un-retired entries and a retire of older entries compose cleanly (disjoint windows by robIdx order — the retired are older than the killed). Enqueue-last: a same-cycle new allocation cannot land in a just-canceled slot (its admission reads committed state; recovery also NACKs it — defensive double-gate).

### 4.2 Latencies

| Operation | Latency |
|---|---|
| `enq_alloc` → indices returned / state visible | combinational return; edge |
| `retire_walk` → `retired_ptr` visible / PSQ range fired | edge N; PSQ commit scan reads it N+1 |
| `cancel_after` → dispatch re-admitted | ≤ 4 cycles (parent `SQ_R`) |
| snapshot restore → `redirect_ptr` at PSQ | recovery step 3, one cycle |

## 5. Simplifications and Explicitly Out of Scope

- **No `preCommitPtr` / pre-commit drain** (D1-R2): XS's "ROB-head stores may drain early" path is not built; the commit scan's only safety input is `retired_ptr`. This *removes* XS's `preCommitRelease` feedback (which exists only to un-stick the retire scan behind Sbuffer-drained entries — v2 has no Sbuffer, and Block §2.6 explicitly does **not** require `CommitWidth ≥ EnsbufferWidth`).
- **No `EnsbufferWidth`** anything (no Sbuffer; I10).
- **Snapshot-based frontier arithmetic** replaces Σ-`req_num` walks (the snapshots make the walk O(1); the Σ form survives only as an assertion).
- **No per-entry physical slot list** — the physical range of a uop is `[prev entry_end, this entry_end)` by construction (snapshot chain); PSQ addressing uses `phys_start` returned at allocation.
- Out of scope: PSQ data-path (its spec), drain gating (PSQ), StoreSet, RAW/RAR frontiers (PSQ owns `st_addr_ready_ptr` etc.).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_VirtualStoreQueue/`

| File | Obligation |
|---|---|
| `test_alloc_and_snapshot.py` | `req_num>1` (vector) allocation: one virtual entry, Σ physical slots, snapshot chain exact; scalar/barrier = 1; all-or-nothing NACK on either free count; index echo. |
| `test_retire_walk.py` | Retire advances both frontiers; `set_can_wb_range` covers exactly the retired physical range; snapshot-vs-Σ assert silent; `retire_pos=−1` → hard error; no-op walk legal; hole in window → hard raise. |
| `test_redirect_snapshot_restore.py` | Redirect mid-queue: enq rollback + physical restore from the last survivor's snapshot **exactly** (including `req_num>1` mixes); empty-ledger case restores to `retired_ptr`; `redirect_ptr` delivered once; recovery ≤ 4 cycles. |
| `test_i4_invariant.py` | A cancel window that would cover a `committed` physical slot → assert fires (constructed fault); normal redirects never trip it. |
| `test_barrier_placeholder.py` | ADR 0041: barrier dispatch takes 1 virtual + 1 physical slot, retires and cancels like an ordinary entry; flag carried through. |
| `test_post_commit_only.py` | No virtual entry's physical range is ever `set_can_wb_range`-d before its retire walk (monotone-frontier audit across random schedules) — the D1-R2 pin. |

## 7. v1 Delta (what this retires)

- **Replaces the SQ order ledger + `commit_stores` walk in `SQStoreCL_SubBlock_Spec.md`:** v1's `state_sq_canWB` per-entry bits, the `state_sq_alloc` counters, and the head→tail `canWB` walk become the virtual retire walk + `retired_ptr` frontier here; PSQ carries the per-slot `committed` bit (set via `set_can_wb_range`).
- **The `sq_snap` producer side moves:** v1's `state_sq_alloc_count` (the monotone SQ allocation counter feeding loads' `sq_snap`) is now `state_phys_enq_ptr`-derived — the load's `sq_snap` at dispatch reads this pointer (RAW §1.1 registration key). The ADR-0042 half-range discipline carries over unchanged.
- **ADR 0041 barrier placeholders** keep their v1 dispatch-path role (parent §3.1); their v1 `state_sq_oldest_unscanned` watermark interaction is re-expressed at PSQ (frontier hold — PSQ §3.6).
- **New:** virtual/physical split, snapshot recovery, `StoreQueueMultiple` sizing (all XS-derived; v1 had a single physical SQ).

## 8. Open Items

None.
