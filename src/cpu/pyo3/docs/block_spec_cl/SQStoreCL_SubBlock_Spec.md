# SQStoreCL — Store Queue + Forwarding CAM + Store Buffer Sub-Block Spec

> **SUPERSEDED (ADR 0043, LSQv2 cutover; was: the SQ-side LSQ sub-block spec).** Split into the LSQv2 store-side set per [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §4/§8 ("split into VSQ / PSQ / StoreUnit"): [LSQv2_VirtualStoreQueue_SubBlock_Spec.md](LSQv2_VirtualStoreQueue_SubBlock_Spec.md) (VSQ), [LSQv2_PhysicalStoreQueue_SubBlock_Spec.md](LSQv2_PhysicalStoreQueue_SubBlock_Spec.md) (PSQ), [LSQv2_StoreUnit_SubBlock_Spec.md](LSQv2_StoreUnit_SubBlock_Spec.md). This file is retained as historical record only — do not implement from it. Authority: [ADR 0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md).

> **Parent spec:** [LSQ_Block_Spec.md](LSQ_Block_Spec.md) (§2.2, §2.4, §3.4, §3.5) — **superseded parent**; the live parent is [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md)
> **CONTEXT.md:** [Physical-address dependency checking](../superpowers/o3_execute/CONTEXT.md)

The SQStoreCL is a sub-block of the LSQ responsible for store queue management, store-to-load forwarding CAM, store buffer writeback, and SC/LR reservation handling. It owns SQ entries, the forwarding CAM (called by LQCoreCL), the two-stage store commit-writeback pipeline, and the violation trigger (calls LQCoreCL for address overlap check at store execute time).

---

## 1. Interfaces

### 1.1 LSQ Parent → SQStore: Dispatch Insert (CalleeIfcCL)

<!-- ADR 0024 — Decision 1: dispatch-time insert with combinational return -->

| Method | Args | Returns | Description |
|--------|------|---------|-------------|
| `insert` | `seqnum: int, pc: int, tid: int, is_atomic=False, is_sc=False, mem_size=0` | `sq_idx: int` | Insert store at dispatch. Returns the allocated `sq_idx` COMBINATIONALLY (computed from current `state_sq_alloc[tid]` tail pointer); the actual tail increment is committed by `@update_ff` next cycle. No `phys_addr` (set to 0, `eff_addr_valid=False`). No `size`/`data`/`vaddr` (those arrive at execute time — see `execute` below). The returned `sq_idx` is stored in the DynInst by IEW and passed to `execute_store` at execute time. |

> **ADR 0024 (Decision 1 — Dispatch-time LSQ allocation refined, 2026-07-07):** the prior execute-time signature `insert(seqnum, size, sq_head, is_atomic=False, is_sc=False, is_release=False, is_all_zeros=False, cache_maintenance=False)` is **superseded**. Allocation now happens at dispatch; the execute-time entry point is renamed to `execute` (below). The CL 5-Layer violation (CalleeIfcCL reads `state_sq_alloc[tid]`) is acceptable because `insert` only READS the tail pointer (does not write it) — the write still happens in `@update_ff`. Same-cycle double-insert is not a concern because dispatch is single-issue per thread. Matches gem5's DynInst.sqIdx pattern (the index is `tail` before increment). See "Dispatch-time LSQ allocation (refined)" in CONTEXT.md (LSQ Round 10).

### 1.1a LSQ Parent → SQStore: Store Execute (CalleeIfcCL)

<!-- ADR 0024 — Decision 1: execute-time method takes dispatch-allocated sq_idx -->

| Method | Args | Description |
|--------|------|-------------|
| `execute` | `sq_idx: int, vaddr: int, size: int, data: int, tid: int, inst_list_idx: int=0, squashed: bool=False` | Trigger DTLB/D-Cache access for the store at dispatch-allocated `sq_idx`. Captures `vaddr`, `size`, `store_data`, `inst_list_idx` into the entry. Does NOT allocate (allocation happened at dispatch `insert`). `squashed=True` short-circuits to completion (see §3.12). Renamed from the prior execute-time `insert(seqnum, size, sq_head, ...)` per ADR 0024 Decision 1. |

> **ADR 0024 (Decision 1):** the execute-time signature is `execute_store(sq_idx, vaddr, size, data, tid, inst_list_idx=0, squashed=False)` at the parent level; the SQStoreCL sub-block method is `execute` (above). `inst_list_idx` is persisted on the SQ entry (§2) so `fu_or_lsq_done_idx` can be fired at every completion (ADR 0024 / gap C5). `squashed` carries the lazy-squash flag from the IQ issue path (gap C6).

### 1.2 LSQ Parent → SQStore: Set Physical Address (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `set_phys_addr` | `idx: int, phys_addr: int, fault=0, is_frag1=False` | Set PA after DTLB translation completes — or carry a translation fault (see §3.2). `fault` is a `FaultInfo` descriptor (legacy `int` faults from sub-block tests normalized via `as_fault_info`); `is_frag1` identifies a split-store fragment-1 result (only split entries issue frag1 tags). On fault: records `fault_info`, marks the entry `completed`/`issued` (writeback skipped), clears `eff_addr_valid`, and the fault-carrying `lsq_execute_resp` fires from `up_once_waiting_data_to_executed` (ADR 0039 F2 — store page faults now trap). On success: sets `eff_addr_valid=True`. |

### 1.3 LQCoreCL → SQStore: Forwarding Query (CalleeIfcCL)

| Method | Args | Returns | Description |
|--------|------|---------|-------------|
| `forward_query` | `tag: int, phys_addr: int, size: int, sq_head: int` | `(hit: bool, data: int, partial: bool)` | Scan SQ for matching store. Returns `(True, data, False)` on full coverage, `(False, 0, True)` on partial, `(False, 0, False)` on no match. Physical-address based. |

### 1.4 LSQ Parent → SQStore: Store Execute (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `store_execute` | `idx: int` | Trigger violation scan via `violation_check` CallerIfcCL, set FSM to `executed`. **STA/STD (ADR 0027):** fires once the STA half (PA via `set_phys_addr`) AND the STD half (`data_valid`) are captured — the violation scan runs at PA-known (violation timing unified per Q1-7, LSQ_Block_Spec.md §3.4). No `canWB` here (pure post-commit). |

### 1.5 LSQ Parent → SQStore: Store Writeback (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `store_writeback` | `idx: int` | Legacy single-store write trigger (`dcache_store_write`). Write-engine eligibility predicate (2026-09-30): **`canWB` (pure post-commit, §3.6) or `sc_released` (ROB-head release, §3.10)**. For SC: check reservation, fail if invalid (canonical reservation check lives in the write engine, §3.10). The parent's commit wiring is `commit_stores` (§3.5 callout); the canonical write path is the autonomous engine. |

### 1.6 LSQ Parent → SQStore: Commit Stores (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `commit_stores` | `youngest_seqnum: int` | Set `canWB=True` for all ROB-committed stores up to `youngest_seqnum`. **canWB is PURE post-commit — sole setter is this method (2026-09-30; revised 2026-10-01 review M1: the walk MAY encounter a still-valid SC — it never GRANTS one `canWB`; SC eligibility is release-only via `sc_released`)**. SC entries are EXCLUDED — their write-engine eligibility is `sc_released`, set only by `non_spec_release`'s `is_sc` branch at the ROB head (§3.6, LSQ_Block_Spec.md §1.13). Two-stage pipeline: commit sets canWB, the autonomous engine (§3.10) sends to the D-Cache. |

### 1.7 LSQ Parent → SQStore: Set Reservation (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `set_reservation` | `addr: int` | Set LR reservation address (for SC success check). |

### 1.8 SQStore → D-Cache: Store Write (CallerIfcCL)

| Signal | Args | Description |
|--------|------|-------------|
| `dcache_store_write` | `(phys_addr, size, data)` | Write store data to D-Cache. |

### 1.9 SQStore → LQCoreCL: Violation Check (CallerIfcCL)

| Signal | Args | Description |
|--------|------|-------------|
| `violation_check` | `(store_pa, store_size, lq_head)` | Trigger violation scan on LQCoreCL at store execute time. **ADR 0021 (C10):** for split stores this CallerIfcCL is invoked TWICE — once per fragment `(frag0_pa, frag0_size, lq_head)` and `(frag1_pa, frag1_size, lq_head)` — see §3.4. |

### 1.10 TLBI Controller → SQStore: TLBI Invalidation (CalleeIfcCL, ADR 0021 C3)

> **ADR 0021 callout (C3 — TLBI stale re-translation, 2026-07-06):** SQStoreCL gains a `tlbi_inv(tid)` CalleeIfcCL so the LSQ parent can forward TLBI shootdowns into the sub-block. The sub-block owns the `has_stale_translation` flag, the stale scan, and the re-translation request path; the parent only forwards `tlbi_inv` and aggregates `tlbi_sync_comp` (see LSQ_Block_Spec.md §1.9). Full-flush only (no addr-range filtering); eager re-translation (sub-block scans every cycle and re-issues DTLB immediately, not lazily on next access); stale flag cleared only after the D-Cache store response arrives (full re-execution: DTLB → D-Cache → clear). Matches gem5's `startStaleTranslationFlush` ([lsq_unit.cc:1264-1276](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1264)) and `markAsStaleTranslation` filter (`!Complete && !Discarded && TranslationStarted`, [lsq.cc:1142-1145](file:///home/cp/gem5/src/cpu/o3/lsq.cc#L1142)).

| Method | Args | `rdy()` | Buffered to | Committed by |
|--------|------|---------|-------------|--------------|
| `tlbi_inv` | `(tid)` | always | `pending_tlbi_inv[tid]` | `@update_ff` sets `has_stale_translation=1` on entries for `tid` where `eff_addr_valid=1 && !completed=1` (translation started, not yet D-Cache-responded). When marked stale: set `has_stale_translation=1`, clear `eff_addr_valid`, clear `completed`. Matches gem5's `markAsStaleTranslation` filter. |

**Stale filter (ADR 0021 C3 decision 5):** only entries matching `eff_addr_valid=1 && !completed=1` are marked stale. Already-completed stores (D-Cache-responded) and not-yet-translated stores are excluded — completed stores are globally visible (re-translation would change nothing), and not-yet-translated stores will pick up the new translation on their first DTLB request anyway.

### 1.11 SQStore → DTLB Probe: Re-translation (CallerIfcCL, ADR 0021 C3)

> **ADR 0021 callout (C3 — sub-block drives re-translation, 2026-07-06):** SQStoreCL gains a `translate_req(tag, vaddr, tid)` CallerIfcCL for re-translation of stale entries. The parent keeps `parent_translate_req` for **initial** translation (when the VA is first issued to the LSQ); the sub-block's `translate_req` is for **re-translation** (TLBI stale, retry). Both wire to `dtlb_probe.translate_req` in the parent (LSQ_Block_Spec.md §1.9 — "DTLB translation path split"). This avoids re-translation going through the parent's `up_process` and keeps the stale-entry lifecycle self-contained within the sub-block.

| Signal | Args | Description |
|--------|------|-------------|
| `translate_req` | `(tag, vaddr, tid)` | Re-translation request for stale entries. The `@update_once` block `up_once_tlbi_stale_scan` (§3.9) scans for `has_stale_translation=1` entries each cycle and calls `translate_req` with the entry's stored `vaddr` and `tag = LQSize + sq_idx` (matching the DTLB tag scheme in LSQ_Block_Spec.md §1.6). |

> **Prerequisite (ADR 0021 C3):** SQ entries must store `vaddr` (the original virtual address from `execute_store`). Currently `vaddr` is only used at execute time to request DTLB translation and is NOT persisted in the entry. Re-translation requires the original `vaddr` to re-issue DTLB. Add `vaddr` field to the SQ entry schema (§2).

### 1.12 SQStore Status: `has_stale(tid)` (method, ADR 0021 C3)

> **ADR 0021 callout (C3 — sync barrier, 2026-07-06):** SQStoreCL exposes a `has_stale(tid)` method (combinational read of `state_*`) that the LSQ parent polls each cycle to aggregate `tlbi_sync_comp`. The parent asserts `tlbi_sync_comp(tid)` (CallerIfcCL → TLBI controller) when both `lq_core.has_stale(tid)==False` AND `sq_store.has_stale(tid)==False` (LSQ_Block_Spec.md §1.9). Until then, the TLBI controller holds the TLBI operation pending.

| Method | Args | Returns | Description |
|--------|------|---------|-------------|
| `has_stale` | `(tid)` | `bool` | Returns `True` if any entry for `tid` has `has_stale_translation=1`. Read-only — no `pending_*` buffer (combinational `state_*` scan). Parent polls to aggregate `tlbi_sync_comp`. |

### 1.13 SQStore → LQCore: Dependent-loads Broadcast (CallerIfcCL)

<!-- ADR 0024 — Decision 3 / Round 10 refined: dependent-loads broadcast -->

| Signal | Args | Description |
|--------|------|-------------|
| `dependents_broadcast` | `(sq_idx: int, dependents: Bits[LQSize])` | Broadcast the SQ entry's `dependents` bit vector (width `LQSize`) to LQCoreCL when the SQ FSM reaches `executed` (data + PA valid — ready to forward). Each LQ entry with its bit set decrements its `pending_producers` counter; when `pending_producers` reaches 0, the LQ entry un-stalls and triggers DTLB. The LQ entry reuses the existing `stalled` field (shared with partial-forwarding stall). See §3.8. |

> **ADR 0024 (Decision 3 — Dependent-loads broadcast refined, 2026-07-07):** this CallerIfcCL is the SQ-side half of the dependent-loads mechanism (the LQ-side half is LQCoreCL `dependents_update` CalleeIfcCL — see [LQCoreCL_SubBlock_Spec.md](LQCoreCL_SubBlock_Spec.md) §3.6). The broadcast is a single O(1) operation — LQCoreCL AND-matches the `LQSize`-bit vector against its own LQ indices in parallel (no sequential list iteration). Replaces the deprecated MDU `dependInsts[idx][]` list-of-`{seqnum, slot_idx}` pairs. See "Dependent-loads broadcast (refined)" in CONTEXT.md (LSQ Round 10).

---

## 2. Internal State

| Variable | Type | Description |
|----------|------|-------------|
| `state_sq[idx]` | dict | SQ entry: `{valid, seqnum, vaddr, phys_addr, size, store_data, eff_addr_valid, data_valid, issued, canWB, sc_released, is_atomic, is_sc, is_release, cache_maintenance, completed, has_stale_translation, pc, split, fsm, dependents, non_spec, is_data_prefetch, inst_list_idx, squashed, is_squashed, force_virt, fault_info}` |

> **Revision (2026-09-30, LSQ refactor):** SQ-entry bit semantics redefined (LSQ_Block_Spec.md §2.2):
>
> - **`committed` → `issued`** — renamed: `issued` means the store write has been ISSUED to the D-Cache (`dcache_store_pa_req` sent). Sole clear = squash walk; the entry is freed via the `completed` head batch-pop (§3.11).
> - **`sc_released` (NEW, 1 bit)** — set only by `non_spec_release`'s `is_sc` branch (parent §1.13); grants an SC write-engine eligibility without `canWB` (write-engine predicate = `canWB or sc_released`, §3.10).
> - **`data_valid` (NEW, 1 bit)** — STD half (ADR 0027): set when the parent's STD path delivers store data; SC issues gate on `eff_addr_valid AND data_valid` (§3.10 Fix B). |

> **DECISION 1 / plan-set 2026-08-13 update (store-translation-fault path + hypervisor + IALIAS sticky squash):** three new entry fields:
>
> | Field | Width | Description |
> |-------|-------|-------------|
> | `fault_info` | FaultInfo | Translation-fault descriptor. Set by `up_process_insert` when `set_phys_addr` reports a fault (`sq_store_cl.py:1421`); the faulted store is marked `completed=True, issued=True, fsm="complete"` so the writeback engine skips it (no D-Cache write), AND a fault-carrying `lsq_execute_resp` (`create_store_fault`) fires so the ROB traps — store page faults were previously SILENTLY DROPPED (no bundle → no trap). Mirrors the LQ `fault_complete` path (ADR 0039 §Decision "Response side" + §Consequences F2). Reset to `None` on insert reuse (`:1313`). For split stores the combined per-fragment outcome is recorded (`fault` if the current fragment faulted, else the other fragment's fault — `:1366-1398`). |
> | `force_virt` | 1 | Hypervisor forced-virtual flag (hlv/hsv). Set at dispatch `insert` (`:587/:616`); carried to the DTLB request (`parent_translate_req`/`translate_req`) so the TB two-stage walker translates this store's access (ADR 0039 §Decision — request-side `LSQToDTLBReq` `force_virt` field). |
> | `is_squashed` | 1 | Sticky "squashed" marker — a store that was squashed must NEVER write memory even if a later path re-raises `canWB` on a reused slot. Set by `up_clear`'s squash processing (`:2679`); checked by `up_once_writeback_stores` so a squashed store can never fire to the D-Cache (`:1898` — defense-in-depth behind the `valid=False` invalidation); cleared on fresh insert (entry-reuse safety, `:1265`). **DISTINCT from ADR 0024's `squashed` field:** `squashed` is the lazy-issue flag carried from the IQ issue path (`execute(..., squashed=True)` short-circuits to completion — §3.12, gap C6); `is_squashed` is a squash-recovery marker set by the `up_clear` squash walk. Conceptual mirror of ADR 0034 D3 (IQ-entry sticky flag) — track for removal when ADR 0034/SRE lands. |
| `state_store_head` | int | Oldest store (commit pointer) |
| `state_store_tail` | int | Next free slot (insert pointer) |
| `state_store_count` | int | Number of valid entries |
| `state_reservation_valid` | bool | LR reservation valid flag |
| `state_reservation_addr` | int | LR reservation address |
| `state_storesInFlight[tid]` | int | TSO (2026-09-30): per-thread counter of stores issued to the D-Cache and not yet acked. Incremented at issue (≤ `DcacheWritePorts` per cycle globally, per-thread cap `DcacheWritePorts`), decremented at `store_complete` ack (§3.10/§3.11). Replaces the legacy `storeInFlight` boolean (single-store-in-flight). |
| `state_storesToWB` | int | Stores pending writeback counter |
| `state_storeWBIt` | int | Writeback iterator index |
| `state_isStoreBlocked[tid]` | bool | <!-- ADR 0024 --> Per-thread store-blocked flag (ADR 0024 Decision 4). Set when `dcache_store_pa_req.rdy()` returns False; cleared when the retried store is accepted. Tracks the blocked state for status reporting and retry-loop tracking. The trigger is `rdy()==False` (not a NACK) — CL interfaces use the `rdy()` guard, not NACK responses. |
| `pending_tlbi_inv[tid]` | bool | TLBI invalidation pending for `tid` (ADR 0021 C3). Set by `tlbi_inv` CalleeIfcCL (Layer 1); consumed by `@update_ff` which sets `has_stale_translation=1` on matching in-flight entries. |
| `state_tlbi_in_flight[tid]` | bool | TLBI sync barrier in progress for `tid` (ADR 0021 C3). Set when `pending_tlbi_inv[tid]` is consumed; cleared when `has_stale(tid)==False`. Drives parent's `tlbi_sync_comp` aggregation. |

> **C3 amendment 2026-11-20 (store-bypass precondition; plan-set 2026-11-20-plan-set-ci-run-44614833754-p6-p7.md):** the executed-path store bypass ("store executed" notification / `create_store_bypass`) MUST enforce its documented precondition — **STA + STD + DTLB all complete, and the entry is not faulted** — and must never fire for a faulted entry. Interplay pinned: `non_spec_release`'s Rev 6a-1 forced-`fsm='executed'` (SC release) + the `execute_resp_notified` one-shot could starve the DECISION 1 `create_store_fault` path above (the faulted store's page fault was silently dropped again and the ROB head deadlocked); the bypass precondition closes that starvation — a faulted SC delivers `create_store_fault` and never self-reports executed. Consistent with the pair-atomicity §3.12 wedge invariant and F2's trap-at-commit no-commit.

> **ADR 0020 update (2026-07-06):** two new fields are added to the SQ entry struct:
>
> - **`dependents`** — bit vector of width `LQSize`; bit `i` set means LQ entry `i` is predicted to depend on this store (predicted at dispatch via StoreSetCL). Set by the LSQ parent at `insert_load` time when StoreSetCL predicts this store as the producer. Broadcast to LQCoreCL when the SQ FSM reaches the `executed` state (data + PA valid) — see §3.8 "Dependent-loads broadcast". This **replaces MDU's `dependInsts[idx][]` list-of-`{seqnum, slot_idx}` pairs** — advantages: no list management (append/iterate/free), O(1) broadcast (AND-match), natural LQ-indexed addressing. See "Dependent-loads bit vector" in CONTEXT.md (LSQ Round 8) and LSQ_Block_Spec.md §1.12.
> - **`non_spec`** — 1-bit flag; set at `insert_store` for atomics / load-acquire / store-release. The LSQ does NOT execute the store until Commit sends `nonSpecInstReady(seqnum)` (LSQ_Block_Spec.md §1.3/§1.13). Replaces the prior IQ→MDU `nonSpecInstReady` path.

> **ADR 0021 update (2026-07-06):** three new fields are added to the SQ entry struct (C3 + C7):
>
> - **`vaddr`** — AddrWidth; the original virtual address from `execute_store`. Persisted at execute time (Stage A saves `eff_vaddr` to entry state — see LSQ_Block_Spec.md §3.4) so re-translation can re-issue DTLB after a TLBI shootdown without consulting the parent or DynInst. Previously `vaddr` was only used ephemerally at execute and discarded; C3 makes it persistent. See ADR 0021 C3 "Prerequisite" and LSQ_Block_Spec.md §1.9.
> - **`has_stale_translation`** — 1-bit flag; set by `tlbi_inv(tid)` `@update_ff` when the entry matches the stale filter (`eff_addr_valid=1 && !completed=1`). Cleared only when the D-Cache store response arrives (in the `store_complete` handler: set `completed=1`, clear `has_stale_translation=0`) — full re-execution: DTLB re-translation → D-Cache response → clear. The `up_once_tlbi_stale_scan` block (§3.9) scans for `has_stale_translation=1` entries each cycle and re-issues `translate_req` (§1.11). See LSQ_Block_Spec.md §1.9 and §2.2.
> - **`completed`** — 1-bit flag; D-Cache acknowledged the store (frees entry on head pop). **Already present in the ADR 0020 schema, but ADR 0021 C7 makes it load-bearing for a new purpose:** the new `up_ff_store_complete` @update_ff block (§3.11) batch-pops consecutive `completed=1` entries from the SQ head, replacing the prior `retire_store` CalleeIfcCL single-step advance. See LSQ_Block_Spec.md §2.2 (`completed` row), §3.5 (`up_ff_store_complete`).

> **ADR 0024 update (2026-07-07):** the following new fields are added to the SQ entry struct (gap report resolution — Decisions 1, 3, 4 + gaps C5, C6, M4):
>
> | Field | Width | Description |
> |-------|-------|-------------|
> | `is_data_prefetch` | 1 | <!-- ADR 0024 --> Data-prefetch store flag (gap M4). Set at dispatch `insert` for data-prefetch stores. In `up_once_writeback_stores` (§3.10), `is_data_prefetch=True` stores SKIP the D-Cache send and just advance `state_storeWBIt` (complete immediately) — they carry no data to write. See "Store backpressure via rdy() (no NACK)" in CONTEXT.md (LSQ Round 10). |
> | `inst_list_idx` | InstListIdxWidth | <!-- ADR 0024 --> instList entry index of this store (gap C5). Carried from the execute-time `execute(sq_idx, ..., inst_list_idx)` call (§1.1a) and persisted on the entry so `fu_or_lsq_done_idx(inst_list_idx)` can be fired at EVERY store completion (forwarded, D-Cache-responded, AMO, split-merge, squashed-bypass). Without this, the IQ's instList leaks memory-instruction entries. See "fu_or_lsq_done_idx at every completion" in CONTEXT.md (LSQ Round 10). |
> | `squashed` | 1 | <!-- ADR 0024 --> Lazy-squash flag (gap C6). Carried from the execute-time `execute(..., squashed=True)` call. When set, the store short-circuits to completion: skip DTLB/CAM/D-Cache, send `lsq_execute_resp(squashed=True)` + `fu_or_lsq_done_idx(inst_list_idx)`. See §3.12. |
>
> **Split-dict fields (already implemented per ADR 0023, documented here for completeness):** the `split` sub-dict on a page-boundary-split store carries the per-fragment state used by `up_once_writeback_stores` (§3.10) and the `store_complete` handler (§3.11):
>
> | Split sub-field | Description |
> |-----------------|-------------|
> | `frag0_paddr` / `frag0_size` / `frag0_data` | Fragment-0 PA, size, data |
> | `frag1_paddr` / `frag1_size` / `frag1_data` | Fragment-1 PA, size, data |
> | `frag0_in_flight` / `frag1_in_flight` | In-flight flags set on issue; cleared by the corresponding `store_complete` response |
> | `frag0_done` / `frag1_done` | <!-- ADR 0024 --> Done flags set when each fragment's `store_complete` response arrives. `completed=1` is set only when BOTH `frag0_done` AND `frag1_done` are True (§3.11). Already implemented per ADR 0023; documented here so the §3.11 batch-pop gate is unambiguous. |

### SQ Entry FSM

`idle → translated → executed → issued`

| State | Description |
|-------|-------------|
| `idle` | Entry allocated, awaiting DTLB translation |
| `translated` | PA available (`eff_addr_valid=True`). `store_execute` triggers violation scan |
| `executed` | Violation scan done. Awaiting write-engine eligibility — `canWB` (post-commit, §3.6) or `sc_released` (ROB head, §3.10) |
| `issued` | Write issued to the D-Cache (`dcache_store_pa_req` sent; `storesInFlight[tid] += 1`). Entry freed on ack (`completed=1`) + head batch-pop (§3.11) |

> **ADR 0021 (C3) — stale-translation interaction with FSM:** when `tlbi_inv(tid)` marks an entry stale, the `@update_ff` does NOT change `fsm` directly — it sets `has_stale_translation=1`, clears `eff_addr_valid`, and clears `completed`. The entry stays in its current FSM state but becomes invisible to the forwarding CAM and violation scan (which key off `eff_addr_valid`). The `up_once_tlbi_stale_scan` block (§3.9) then issues a re-translation request; when the DTLB response arrives, the entry re-enters `translated` (eff_addr_valid=1 restored), resumes the violation scan if needed, and finally reaches `issued` + `completed=1` (D-Cache response). At that point `has_stale_translation` is cleared. See LSQ_Block_Spec.md §6.2 for the parent-level FSM transitions including `Translating` (the in-flight DTLB state).

---

## 3. Functionalities

### 3.1 `insert(seqnum, pc, tid, is_atomic, is_sc, mem_size)` — Dispatch Insert

<!-- ADR 0024 — Decision 1: dispatch-time insert with combinational return -->

1. Compute `sq_idx` combinationally from the current `state_sq_alloc[tid]` tail pointer (the index is `tail` before increment — matches gem5's DynInst.sqIdx pattern).
2. Return `sq_idx` to the caller (IEW stores it in the DynInst for use at execute time).
3. `@update_ff` commits the allocation next cycle: set `valid=True, seqnum, pc, tid`, flags (`is_atomic`, `is_sc`, `non_spec` for atomics/acquire/release). `phys_addr=0, eff_addr_valid=False, fsm=idle`, `size=0, store_data=0, vaddr=0` (filled at execute). Advance `state_sq_alloc[tid]` tail.
4. StoreSet prediction happens in the parent (LSQParentCL queries StoreSetCL `check_inst(pc)`); if a producer is predicted, the parent sets bit `lq_idx` in this store's `dependents` vector (§3.8).

> **ADR 0024 (Decision 1):** `insert` does NOT take `size`/`data`/`vaddr`/`sq_head` — those arrive at execute time via `execute` (below). The prior signature `insert(seqnum, size, sq_head, ...)` is superseded. See "Dispatch-time LSQ allocation (refined)" in CONTEXT.md (LSQ Round 10).

### 3.1a `execute(sq_idx, vaddr, size, data, tid, inst_list_idx, squashed)` — Store Execute (ADR 0024 Decision 1)

<!-- ADR 0024 — Decision 1: execute-time method takes dispatch-allocated sq_idx -->

1. Look up the entry at the dispatch-allocated `sq_idx` (no allocation — happened at `insert`).
2. Capture `vaddr, size, store_data=data, inst_list_idx` into the entry (§2 schema). Set `squashed` flag if passed.
3. If `squashed=True`: short-circuit to completion (§3.12) — skip DTLB/CAM/D-Cache, send `lsq_execute_resp(squashed=True)` + `fu_or_lsq_done_idx(inst_list_idx)`.
4. Otherwise: trigger DTLB translation request (via parent `parent_translate_req` or sub-block `translate_req` on TLBI re-translation). On DTLB response, `set_phys_addr` (§3.2) runs the forward/violation/D-Cache continuation.

> **ADR 0024 (Decision 1):** the execute-time method is renamed from the prior `insert(seqnum, size, sq_head, ...)` to `execute`. It takes the dispatch-allocated `sq_idx` (echoed from the DynInst) and skips allocation. `inst_list_idx` is persisted (§2) so `fu_or_lsq_done_idx` can fire at every completion (gap C5). `squashed` carries the lazy-squash flag (gap C6).
>
> **STA/STD decomposition (ADR 0027, 2026-09-30):** store execute is split into the **STA half** (EA/translate: `vaddr`, `size`) and the **STD half** (data capture: `data`, delivered by the parent's STD path — sets `data_valid`). The write engine gates SC issues on `eff_addr_valid AND data_valid` (§3.10 Fix B); non-SC stores need only `canWB` (post-commit) — data must arrive before issue. `store_execute` (§1.4) fires the continuation once both halves are present.

### 3.2 `set_phys_addr(idx, phys_addr, fault=0, is_frag1=False)` — DTLB Translation Complete

1. **On translation fault** (`fault.fault_code != 0`): record `state_sq[idx].fault_info = fault`, set `completed=True, issued=True, fsm="complete"`, and clear `eff_addr_valid`. The D-Cache writeback engine (§3.10) skips the entry; the fault-carrying `lsq_execute_resp` fires from `up_once_waiting_data_to_executed` (§3.10 note, `create_store_fault` — ADR 0039 F2). For split stores, the combined per-fragment outcome is recorded (`fault` if the current fragment faulted, else the other fragment's fault — `sq_store_cl.py:1366-1398`).
2. **On success**: set `state_sq[idx].phys_addr = phys_addr, eff_addr_valid=True, fsm=translated`. `is_frag1=True` on a non-split entry is a no-op (only split entries issue frag1 tags).
3. `force_virt` (set at insert, §2) is carried through to the DTLB request so the TB two-stage walker translates this store's access (ADR 0039).

### 3.3 `forward_query(tag, phys_addr, size, load_sq_snap)` — Forwarding CAM

1. Select OLDER stores by the **monotone age key** (amended 2026-11-01): a resident SQ entry is older than the querying load iff `entry.sq_alloc < load_sq_snap`, where `load_sq_snap` is the load's SQ allocation snapshot at dispatch (`sq_snap`, the ADR-0042 seqnum-age-keys law — the same predicate the violation CAM uses) and `entry.sq_alloc` is the entry's monotone SQ allocation index. Scan the selected set **youngest first** (descending `sq_alloc`) so "youngest match wins". **Not by ring positions:** the former ring window "from `sq_head` down to `store_head`" aliases at the full ring (`head == tail` reads as an empty window) and silently drops older stores. Stores dispatched at or after the load (`sq_alloc >= load_sq_snap`) are never scanned here — `violation_check` handles them when their PA becomes known.
2. Skip entries with `eff_addr_valid=False`; skip maintenance ops with no data (`cache_maintenance=True` and `cbo_type != ZERO`) — **ZERO carries data (the zeroed block) and participates as an ordinary data store (R3 ruling 2026-11-01)**; INVAL/CLEAN/FLUSH stay excluded (no data)
3. Compare `phys_addr` ranges: full coverage → return `(True, data, False)`; partial → `(False, 0, True)`; no match → `(False, 0, False)`
4. Atomic stores → return `(False, 0, True)` (stall+replay)
5. Zero-fill stores (R3 ruling 2026-11-01): the covered range is the **block containing `phys_addr`** (`base = phys_addr & ~(CacheBlkSize-1)`, size `CacheBlkSize`) and the forwarded payload is zeros — full coverage of a querying load within that block → `(True, 0, False)` (zero-data forward); partial coverage → `(False, 0, True)` (stall+replay, as any partial store)

### 3.4 `store_execute(idx)` — Store Execute

1. Trigger `violation_check(phys_addr, size, lq_head)` on LQCoreCL. **ZERO stores scan too (R3 ruling 2026-11-01):** `cbo_type == ZERO` carries data, so its translate-time scan fires like an ordinary data store over the zeroed block window (`(phys_addr & ~(CacheBlkSize-1), CacheBlkSize)`); the other CBOs (`INVAL`/`CLEAN`/`FLUSH`) keep the ADR 0018 no-scan rule (no data).
2. Set FSM to `executed`

> **ADR 0021 callout (C10 — per-fragment violation_check for split stores, 2026-07-06):** if the entry has a `split` field (page-boundary split), `violation_check` is called TWICE — once for `(frag0_pa, frag0_size, lq_head)` and once for `(frag1_pa, frag1_size, lq_head)`. This is required because Load A might overlap frag0 while Load B might overlap frag1 — a single combined call would miss one of them. See ADR 0021 C10 decision 3 "Per-fragment CAM scan" and LSQ_Block_Spec.md §3.4.
>
> **Fix sticky-violation drop (ADR 0021 C10):** the second `violation_check` call must NOT be dropped just because `state_violation_valid[tid]` is already True (set by the first call). The standard sticky-violation drop rule (LSQ_Block_Spec.md §3.4 Stage C — "a second violation on the same thread before `violation_ack` is dropped") applies *across* stores (oldest-store-wins), not *within* a single split store. The LQCoreCL `violation_check` CalleeIfcCL handler must accept both calls and scan independently — each fragment may detect a different overlapping younger load, and both must be reported so the squash boundary is the oldest victim across both fragments. Implementation note: the per-fragment calls are sequential within the same `@update_once` cycle; LQCoreCL returns the oldest victim per call, and SQStoreCL picks the older of the two victims for the sticky `violation` payload.

### 3.5 `store_writeback(idx)` — Store Writeback

1. If `is_sc`: check `state_reservation_valid` and address match. Fail → set result=0, skip write. Success → clear reservation, write data
2. Send `dcache_store_write(phys_addr, size, store_data)`
3. Set FSM to `committed`

> **ADR 0021 callout (C6 — two-stage store writeback wiring fix, 2026-07-06):** the LSQ parent must wire `parent_sq_commit //= sq_store.commit_stores` (NOT `parent_sq_commit //= sq_store.store_writeback`). The `commit_stores` CalleeIfcCL (§3.6) is the entry point for the two-stage commit-writeback pipeline: it sets `canWB=True` for committed stores; the autonomous `up_once_writeback_stores` @update_once block (§3.10) then sends `canWB` stores to the D-Cache in strict SQ program order, serialized by the `storesInFlight` counter under TSO (§3.10). The prior wiring (`store_writeback` directly) bypassed the `canWB` gate and the TSO serialization, producing out-of-order D-Cache writes. `commit_stores` already exists (§1.6); this is purely a parent wiring fix — documented here for clarity. See LSQ_Block_Spec.md §3.5.
>
> **ADR 0021 callout (C10 — split D-Cache store access, 2026-07-06):** the legacy single-fragment `store_writeback` path above is the **aligned** store path. Split (page-boundary) stores are handled by `up_once_writeback_stores` (§3.10), which issues TWO `dcache_store_pa_req` requests — one per fragment — and waits for BOTH `store_complete` responses before setting `completed=1`. Split stores are marked non-forwardable (subsequent loads skip them in the SQ CAM — see §3.3 and ADR 0021 C10 decision 2). See §3.10 for the split-specific flow.

> **ADR 0024 callout (Decision 4 — store backpressure via rdy(), no NACK, 2026-07-07):** store backpressure is handled by the CL `rdy()` guard, NOT by a NACK response. Before sending a store, `up_once_writeback_stores` (§3.10) checks `dcache_store_pa_req.rdy()`. If not ready, set `state_isStoreBlocked[tid]=True` (§2) and retry the same store next cycle (do NOT advance `state_storeWBIt`). When `rdy()` returns True, the store is sent and WBIt advances. **No `dcache_req_retry` CallerIfcCL** — CL interfaces use the `rdy()` convention, not NACK. The `state_isStoreBlocked[tid]` register still exists (for status reporting and retry-loop tracking) but the trigger is `rdy()==False`, not a NACK. The spec's prior `dcache_req_retry` interface is **removed (superseded by the rdy() convention)**. See "Store backpressure via rdy() (no NACK)" in CONTEXT.md (LSQ Round 10).
>
> <!-- ADR 0024 --> Two additional skip paths are added to `up_once_writeback_stores` (§3.10): (1) **data-prefetch stores** (`is_data_prefetch=True`) skip the D-Cache send entirely and just advance `state_storeWBIt` (complete immediately — they carry no data to write; gap M4). (2) **zero-size stores** (`size==0`) complete immediately without a D-Cache send (gap M4). Both set `issued=True, completed=True` and advance WBIt without consuming a D-Cache port.

### 3.6 `commit_stores(youngest_seqnum)` — Commit Stores

1. Walk SQ head→tail, set `canWB=True` for entries with `seqnum <= youngest_seqnum` — **SC entries (`is_sc`) are EXCLUDED**: an SC never receives `canWB` — its write-engine eligibility is **`sc_released`**, set only by `non_spec_release`'s `is_sc` branch at the ROB head (four-stage handshake, 2026-09-30; see LSQ_Block_Spec.md §1.13/§3.5).
   - **chkassert (2026-09-30):** `commit_stores` NEVER sees `is_sc` — non_spec stores do not retire via `commit_stores`; they are released at the ROB head (`sc_released`) → written → acked (`completed`) → retired.
2. Update `state_storesToWB`. `state_storesInFlight[tid]` and `state_storeWBIt` are owned by the write engine (§3.10).

> **ADR 0021 callout (C6 — parent wiring, 2026-07-06):** as noted in §3.5, the parent wires `parent_sq_commit //= sq_store.commit_stores`. `commit_stores` is the canonical entry point for the two-stage commit-writeback pipeline; it does NOT touch `state_storeWBIt` (that iterator is owned by `up_once_writeback_stores` — see LSQ_Block_Spec.md §2.3 invariant). Conflating the two would cause committed stores to be skipped for writeback.

### 3.7 `set_reservation(addr)` — Set LR Reservation

1. Set `state_reservation_valid = True, state_reservation_addr = addr`

### 3.8 Dependent-loads broadcast (ADR 0020, refined ADR 0024)

<!-- ADR 0024 — Decision 3 / Round 10 refined: dependent-loads broadcast CallerIfcCL -->

> **ADR 0020 update (2026-07-06):** NEW functionality. When an SQ entry's FSM reaches the `executed` state (data + PA valid — ready to forward), SQStoreCL broadcasts that entry's `dependents` bit vector to LQCoreCL. Each LQ entry with its bit set in the broadcast clears the bit and decrements its `pending_producers` counter; when `pending_producers` reaches 0, the LQ entry un-stalls and executes. This **replaces MDU's `dependInsts[idx][]` list** — the prior mechanism required the MDU to iterate a per-store list of `{seqnum, slot_idx}` pairs and re-issue each dependent load through the IQ. See LSQ_Block_Spec.md §1.12 and [LQCoreCL_SubBlock_Spec.md](LQCoreCL_SubBlock_Spec.md) "Un-stall logic".

> **ADR 0024 update (2026-07-07 — Decision 3, Round 10 refined):** the broadcast is exposed as the `dependents_broadcast` CallerIfcCL (§1.13) carrying `(sq_idx, dependents)` where `dependents` is a `Bits[LQSize]` vector in the **global LQ index space**. At dispatch-time `insert_load`, if StoreSetCL predicts a producer store, the LSQ parent sets bit `lq_idx` in the producer SQ entry's `dependents`. When the SQ entry's FSM reaches `executed` (data + PA valid), SQStoreCL broadcasts the vector; LQCoreCL's `dependents_update` CalleeIfcCL (LQCoreCL §3.6) AND-matches each LQ index against the vector, decrements `pending_producers`, and un-stalls when the counter reaches 0 — the LQ entry then triggers DTLB. The LQ entry reuses the existing `stalled` field (shared with partial-forwarding stall). Multi-producer: an LQ entry's bit may be set in multiple SQ entries' `dependents`; `pending_producers` tracks how many are still in-flight. See "Dependent-loads broadcast (refined)" in CONTEXT.md (LSQ Round 10).

**Trigger:** SQ FSM transitions to `executed` (in `store_execute`, §3.4 — after violation scan completes and `eff_addr_valid=1` + `store_data` captured).

**Pseudo-code:**
```
# Layer 2-4 — @update_once (combinational; reads committed state_*)
def up_once_dependents_broadcast():
    for _ in range(DependentBroadcastWidth):    # throttle (2026-09-30): 4 vectors/cycle
        sq_idx = broadcast_rr_cursor.advance()  # round-robin over SQ entries
        if state_sq[sq_idx].fsm == Executed and not state_sq[sq_idx].dependents_broadcast:
            # Broadcast the dependents bit vector to LQCoreCL.
            # LQCoreCL AND-matches its own LQ index against the vector.
            broadcast_dependents(sq_idx, state_sq[sq_idx].dependents)   # → LQCoreCL
            # Clear the broadcast bit so we don't re-broadcast next cycle.
            # (The dependents vector itself is cleared by LQCoreCL un-stall
            #  decrementing per-entry; alternatively the SQ entry clears its
            #  own vector after broadcast since each dependent only needs
            #  one wakeup.)
            next_sq_dependents_broadcast[sq_idx] = 1   # staged; committed @update_ff
```

**Notes:**
- The broadcast is a single O(1) operation — LQCoreCL AND-matches the `LQSize`-bit vector against its own LQ indices in parallel (no sequential list iteration).
- Multiple producers: an LQ entry's bit may be set in multiple SQ entries' `dependents` vectors; the LQ entry's `pending_producers` counter tracks how many are still in-flight. Each broadcast decrements the counter; the LQ entry un-stalls only when the counter reaches 0.
- The broadcast fires once per SQ entry (gated by `dependents_broadcast` / the FSM transition); it is not repeated on subsequent cycles.
- Sizing: `LQSize` bits per SQ entry (e.g., 32 bits × `SQSize=32` = 128 bytes total — modest).

> **Broadcast throttling (Revision 2026-09-30):** the broadcast is rate-limited to `DependentBroadcastWidth` (= 4) SQ-entry vectors per cycle via a round-robin cursor over SQ entries — a hardware port model of the combinational CAM, deliberately DECOUPLED from `LoadPorts`. A throttled entry keeps its `dependents` vector and broadcasts on a later cycle (delay, never drop — a stalled load's bit stays set until its `pending_producers` drains).

> **ADR 0020 verification (2026-07-06):** this section is complete — covers (1) `dependents` bit vector field per SQ entry (width `LQSize`, §2 schema), (2) broadcast logic on FSM reaching `executed` (data + PA valid), (3) LQ entries with bit set decrement `pending_producers`. Cross-checked against LSQ_Block_Spec.md §1.12 and §3.4 Stage B (`up_once_store_translated` sets `fsm=Executed`).

### 3.9 `up_once_tlbi_stale_scan` — TLBI Stale Re-translation (ADR 0021 C3)

> **ADR 0021 callout (C3 — eager re-translation, 2026-07-06):** NEW `@update_once` block. SQStoreCL actively scans for `has_stale_translation=1` entries every cycle and re-issues `translate_req` immediately (eager, not lazy/on-next-access). This matches gem5's eager re-translation model ([lsq.cc:1174](file:///home/cp/gem5/src/cpu/o3/lsq.cc#L1174) — `_hasStaleTranslation = false` is cleared in `recvTimingResp` after the full re-execution DTLB → D-Cache → clear). Lazy re-translation was rejected because the sync barrier may stall forever if no one re-accesses the stale entry (ADR 0021 C3 "Alternatives Considered").

**Trigger:** any SQ entry has `has_stale_translation=1` and has NOT yet been re-issued this cycle (gated by a per-entry `stale_retranslate_in_flight` bit to avoid duplicate requests).

**Pseudo-code:**
```
# Layer 2-4 — @update_once (combinational; reads committed state_*, may call CallerIfcCL)
def up_once_tlbi_stale_scan():
    for sq_idx in range(SQSize):
        se = state_sq[sq_idx]
        if not se.valid: continue
        if not se.has_stale_translation: continue
        if se.stale_retranslate_in_flight: continue   # already re-issued; awaiting DTLB resp
        # Re-issue DTLB translation request with the entry's stored vaddr.
        # tag follows the DTLB tag scheme: LQSize + sq_idx for stores
        # (LSQ_Block_Spec.md §1.6) so the DTLB response routes back to this entry.
        tag   = LQSize + sq_idx
        vaddr = se.vaddr                 # persisted at execute (Stage A) — see §2
        tid   = se.tid
        translate_req(tag, vaddr, tid)   # CallerIfcCL → dtlb_probe.translate_req
        # Stage the in-flight bit so we don't re-issue next cycle while waiting.
        next_sq_stale_retranslate_in_flight[sq_idx] = 1   # staged; committed @update_ff
```

**DTLB response handling (re-translation):** when `dtlb_resp(tag=LQSize + sq_idx)` arrives, the parent's `up_ff_dtlb_resp` (LSQ_Block_Spec.md §3.3) sets `state_sq[sq_idx].phys_addr = paddr`, `eff_addr_valid = 1`, and `fsm = Translated` (same as the initial translation path). The `up_once_store_translated` continuation then re-runs Stage B (EA + canWB capture) and Stage C (violation scan). The `stale_retranslate_in_flight` bit is cleared at the `@update_ff` that commits the DTLB response.

**Stale flag clear (full re-execution):** `has_stale_translation` is NOT cleared at DTLB response time — it is cleared only when the D-Cache store response arrives (in the `store_complete` handler, §3.11): set `completed=1`, clear `has_stale_translation=0`. This enforces the full re-execution sequence (DTLB → D-Cache → clear) matching gem5's `recvTimingResp` semantics.

**Sync barrier aggregation:** the parent polls `sq_store.has_stale(tid)` (§1.12) every cycle. When both `lq_core.has_stale(tid)==False` AND `sq_store.has_stale(tid)==False`, the parent asserts `tlbi_sync_comp(tid)` (CallerIfcCL → TLBI controller). `state_tlbi_in_flight[tid]` (§2) tracks the barrier progress and is cleared when `has_stale(tid)==False`.

### 3.10 `up_once_writeback_stores` — Autonomous Writeback Engine + Split D-Cache Path (ADR 0021 C10)

> **ADR 0021 callout (C10 — split/unaligned D-Cache store access, 2026-07-06):** this `@update_once` block scans per-thread SQ in program order starting at `state_storeWBIt`; when an entry with write-engine eligibility (`canWB` or `sc_released`, 2026-09-30) and `!issued` is found and `storesInFlight[tid] < DcacheWritePorts` with global cycle budget remaining (W-wide TSO issue, ≤ `DcacheWritePorts`/cycle), it issues `dcache_store_pa_req`. **For split (page-boundary) stores, it issues TWO `dcache_store_pa_req` requests — one per fragment — and waits for BOTH `store_complete` responses before setting `completed=1`.** This replaces the prior single-fragment path that was WRONG for split stores (issued a single `dcache_store_pa_req(phys_addr, size, data, cbo_type)` using the original `phys_addr`/`size`, missing the frag1 access entirely). Split stores are marked non-forwardable — subsequent loads skip them in the SQ CAM (ADR 0021 C10 decision 2). See LSQ_Block_Spec.md §3.5.

**Trigger:** `state_storesToWB[tid] > 0` and `state_storesInFlight[tid] < DcacheWritePorts` and global issued-this-cycle `< DcacheWritePorts` (W-wide TSO).

**Aligned (single-fragment) path** (existing): issue one `dcache_store_pa_req(phys_addr, size, data, cbo_type)` with `tag = sq_idx + lq_size`; on `store_complete`, set `completed=1`.

**Split (two-fragment) path** (NEW, ADR 0021 C10):
```
# Layer 2-4 — @update_once (combinational; reads committed state_*, calls CallerIfcCL)
# 2026-09-30 (TSO W-wide): walk predicate = canWB or sc_released; per-thread
# storesInFlight counter (cap DcacheWritePorts) + global issue budget (W/cycle).
def up_once_writeback_stores():
    for tid in range(num_threads):
        s.next_storesInFlight[tid] = s.state_storesInFlight[tid]
        s.next_storeWBIt[tid]      = s.state_storeWBIt[tid]
        s.next_storesToWB[tid]     = s.state_storesToWB[tid]

    global_budget = DcacheWritePorts            # TSO: ≤ W issues per cycle globally
    for tid in range(num_threads):
        if s.state_storesToWB[tid] == 0: continue
        if s.next_storesInFlight[tid] >= DcacheWritePorts: continue  # per-thread cap
        if global_budget == 0: break            # TSO global issue budget exhausted
        base        = tid * s.cfg_sq_per_thread
        local_wb_it = s.state_storeWBIt[tid]
        local_tail  = s.state_store_tail[tid]
        while local_wb_it != local_tail and global_budget > 0:
            idx   = base + local_wb_it
            entry = s.state_sq[idx]
            if not entry["valid"] or entry["issued"] or entry.get("is_squashed"):
                # Skip invalid/issued/squashed; advance WBIt + decrement storesToWB.
                # is_squashed (sticky marker, §2): a store may write memory only if
                # its ROB entry committed AND was not squashed. Defense-in-depth
                # behind the valid=False invalidation — the sticky marker survives
                # even if a stale path re-raises eligibility on a reused slot.
                local_wb_it = (local_wb_it + 1) % s.cfg_sq_per_thread
                s.next_storesToWB[tid] -= 1
                continue
            # Walk predicate (2026-09-30): canWB = pure post-commit (sole setter
            # commit_stores, §3.6); sc_released = ROB-head non_spec_release is_sc
            # branch (parent §1.13). First non-eligible entry STOPS the walk —
            # strict program order. chkassert: the walk never sees is_sc+canWB.
            if not (entry["canWB"] or entry["sc_released"]): break
            # Fix B (rv64ua lrsc, ADR 0027): gate the SC reservation check on
            # execution.  sc_released is set at the ROB-head non-spec release
            # BEFORE the SC's STA/DTLB/set_phys_addr complete; checking with
            # phys_addr=0 spuriously FAILs the cache-line match.  Wait until
            # EA+PA (eff_addr_valid) AND store data (data_valid, delivered by
            # the parent's STD path per ADR 0027) are ready, then re-check next
            # cycle.  Does NOT advance WBIt — retry next cycle.
            if entry["is_sc"] and not (
                entry["eff_addr_valid"] and entry["data_valid"]
            ):
                break  # do not advance WBIt — retry next cycle
            # SC reservation check (Spec §3.9) — per-thread.  rv64ua: the
            # reservation only counts if (1) valid, (2) its cache line matches
            # the SC's address, and (3) set by an LR program-order-OLDER than
            # the SC (reservation_pc < SC pc — WAR hazard).
            if entry["is_sc"] and not (
                s.state_reservation_valid[tid]
                and (s.state_reservation_addr[tid] & ~0x3F
                     == entry["phys_addr"] & ~0x3F)
                and s.state_reservation_pc[tid] < entry["pc"]
            ):
                # SC failure: fast-complete, no D-Cache write.
                # ADR 0023 EXCEPTION: `completed=True` is normally set ONLY by
                # the store_complete handler (D-Cache ack time).  The SC-failure
                # skip path is the exception — no D-Cache ack ever arrives, so
                # it sets completed=True at decision time.
                entry["sc_failed"] = True
                if (s.state_reservation_valid[tid]
                        and s.state_reservation_pc[tid] < entry["pc"]):
                    s.clear_reservation(entry["phys_addr"], tid)
                if entry["dest_phys_reg"]:
                    # write result 1 to dest + wake IQ + scoreboard
                    s.lsq_execute_resp(create_load(entry["seqnum"], tid, 1, 0,
                        entry["dest_phys_reg"], is_sc=True))
                    s.fu_real_complete(entry["cluster_id"], entry["iq_local_id"])
                    s.sb_setReg(entry["dest_phys_reg"])
                entry["completed"] = True
                entry["issued"]    = True
                entry["fsm"]       = "issued"
                # Fix A (rv64ua lrsc): a FAILed SC issues no D-Cache store, so
                # store_complete never fires and the SQ head would wedge.  Set
                # pending_store_complete to trigger the existing store-complete
                # batch-pop (§3.11) and retire the completed SC exactly like a
                # popped entry.  Do NOT fire store_complete_notify (no memory
                # was written) and do NOT increment storesInFlight (no store
                # issued → no ack will come).
                s.pending_store_complete = True
                s.pending_store_complete_tid = tid
                local_wb_it = (local_wb_it + 1) % s.cfg_sq_per_thread
                s.next_storesToWB[tid] -= 1
                continue  # no port consumed — keep scanning
            # Release/SC SQ-head ordering (Spec §1.4, §3.5)
            if (entry["is_sc"] or entry["is_release"]) and local_wb_it != s.state_store_head[tid]:
                break

            # ----- ADR 0021 (C10): Split D-Cache store access path -----
            if entry["split"] is not None:
                # Page-boundary split: issue TWO dcache_store_pa_req requests.
                # frag0 tag = sq_idx + lq_size          (mirrors DTLB tag scheme)
                # frag1 tag = sq_idx + lq_size + (lq_size + sq_size)
                # Parent's dcache_resp handler checks tag >= (lq_size + sq_size)
                # to identify frag1 (LSQ_Block_Spec.md §1.5 / ADR 0021 C10 decision 4).
                frag0_pa  = entry["split"]["frag0_paddr"]
                frag0_sz  = entry["split"]["frag0_size"]
                frag0_dat = entry["split"]["frag0_data"]
                frag1_pa  = entry["split"]["frag1_paddr"]
                frag1_sz  = entry["split"]["frag1_size"]
                frag1_dat = entry["split"]["frag1_data"]
                cbo_type  = entry["cbo_type"]
                frag0_tag = idx + LQSize
                frag1_tag = idx + LQSize + (LQSize + SQSize)
                s.dcache_store_pa_req((frag0_pa, frag0_sz, frag0_dat, cbo_type, frag0_tag))
                s.dcache_store_pa_req((frag1_pa, frag1_sz, frag1_dat, cbo_type, frag1_tag))
                # Mark split-in-flight: completed=1 only when BOTH store_complete
                # responses arrive (tracked via split.frag0_done / split.frag1_done
                # in the store_complete handler — §3.11).
                entry["split"]["frag0_in_flight"] = True
                entry["split"]["frag1_in_flight"] = True
                entry["issued"]                   = True
                entry["fsm"]                      = "issued"
                s.next_storesInFlight[tid] += 1
                global_budget -= 1
                local_wb_it = (local_wb_it + 1) % s.cfg_sq_per_thread
                s.next_storesToWB[tid] -= 1
                break   # both fragments of this store consume the cycle budget

            # ----- ADR 0024 (gap M4): data-prefetch / zero-size skip paths -----
            # is_data_prefetch: skip D-Cache send, just advance WBIt (no data to write).
            # size == 0:        zero-size store, complete immediately (no D-Cache send).
            if entry["is_data_prefetch"] or entry["size"] == 0:
                entry["issued"]    = True
                entry["completed"] = True
                entry["fsm"]       = "issued"
                local_wb_it = (local_wb_it + 1) % s.cfg_sq_per_thread
                s.next_storesToWB[tid] -= 1
                continue   # no D-Cache port consumed; allow next store this cycle

            # ----- Aligned (single-fragment) path -----
            # ADR 0024 (Decision 4): rdy() guard — no NACK. If the D-Cache store
            # port is not ready, set state_isStoreBlocked[tid] and retry the SAME
            # store next cycle (do NOT advance WBIt). CL interfaces use rdy(),
            # not NACK responses.
            sent = False
            if not entry["is_all_zeros"]:
                if not s.dcache_store_pa_req.rdy():
                    # Backpressure: block this thread's store, retry next cycle.
                    s.next_isStoreBlocked[tid] = True
                    break   # do NOT advance WBIt; retry same store next cycle
                s.next_isStoreBlocked[tid] = False
                cbo_type = entry["cbo_type"]
                pa_val   = entry["phys_addr"]
                sz_val   = entry["size"]
                sd_val   = entry["store_data"]
                tag      = idx + LQSize
                s.dcache_store_pa_req((pa_val, sz_val, sd_val, cbo_type, tag))
                sent = True
            entry["issued"]    = True
            entry["completed"] = True   # set False for split — see split path above
            entry["fsm"]       = "issued"
            if sent:
                # Only packet-carrying issues occupy an in-flight slot; a
                # zero-fill (is_all_zeros) store sends nothing → no ack →
                # no slot (otherwise the counter would wedge).
                s.next_storesInFlight[tid] += 1
                global_budget -= 1
            local_wb_it = (local_wb_it + 1) % s.cfg_sq_per_thread
            s.next_storesToWB[tid] -= 1
            # loop continues while budget remains (W-wide issue)
        s.next_storeWBIt[tid] = local_wb_it
```

> **Note on `completed` for split stores:** in the split path above, `completed=True` is NOT set on the issue cycle — it is set only when BOTH `store_complete` responses arrive (see §3.11). The `issued=True` flag is set immediately (the packet has been sent), but `completed` gates the SQ-head batch-pop in `up_ff_store_complete` (§3.11). For aligned stores, `completed=True` may be set optimistically on the issue cycle and is confirmed/cleared by the `store_complete` handler — see §3.11 for the canonical clearing/setting logic.

> **TSO stores-in-flight counter (2026-09-30, ADR 0021 C7 refined):** both the aligned and split paths increment `state_storesInFlight[tid]` on issue (per-thread cap `DcacheWritePorts`; global ≤ `DcacheWritePorts`/cycle) and decrement it in `store_complete` (§3.11). Acks pop the SQ head in per-thread issue order (head batch-pop only, §3.11) — with `DcacheWritePorts=1` this degenerates to the legacy single-store-in-flight behavior. The split path holds one slot until BOTH fragment responses arrive. See LSQ_Block_Spec.md §4.3.

### 3.11 `up_ff_store_complete` — Batch-Pop Completed SQ Head (ADR 0021 C7)

> **ADR 0021 callout (C7 — store retirement via batch-pop, 2026-07-06):** NEW `@update_ff` block. The prior `retire_store` CalleeIfcCL (which advanced `state_store_head` by 1 per call) is **ELIMINATED** — replaced by this autonomous batch-pop. The `completed` flag (already in the SQ entry schema from ADR 0020) is now load-bearing: this block scans consecutive SQ head entries where `completed=1` and pops up to `SQCompletePopWidth` per cycle. This enforces the TSO stores-in-flight cap (via `storesInFlight` in §3.10) while allowing batch retirement of completed entries — decoupling retirement throughput from the issue serialization. Acks pop the SQ head in per-thread issue order (consecutive `completed=1` only). See LSQ_Block_Spec.md §3.5 (`up_ff_store_complete`).

**Trigger:** D-Cache `store_complete` response arrives (buffered into `pending_store_complete` by the `dcache_resp` CalleeIfcCL — see LSQ_Block_Spec.md §3.3 Layer 1).

**Flow (full pipeline):**
```
commit_stores  →  canWB=1            (§3.6, sets canWB — non-SC only; SC via sc_released at ROB head)
   ↓
up_once_writeback_stores              (§3.10, sends dcache_store_pa_req when storesInFlight[tid] < DcacheWritePorts)
   ↓ storesInFlight+=1, issued=1
D-Cache response (store_complete)
   ↓
store_complete handler (this section):
   - storesInFlight[tid] -= 1
   - for split: mark frag0_done / frag1_done; if BOTH done → completed=1, clear has_stale_translation=0
   - for aligned: completed=1, clear has_stale_translation=0
   ↓
up_ff_store_complete (this block): batch-pop consecutive completed=1 entries from SQ head
   - advance state_store_head by N (N <= SQCompletePopWidth)
   - decrement state_store_count by N
   - clear state_sq[head].valid for each popped entry
```

**Pseudo-code:**
```
# Layer 5 — @update_ff (only site that mutates state_store_head / state_sq[*].valid)
# <!-- ADR 0024 --> Signature per ADR 0023: store_complete(tid, sq_idx, is_frag1).
#   is_frag1 identifies which fragment completed (replaces the internal
#   frag0_in_flight/frag1_in_flight branching). For aligned stores is_frag1
#   is ignored (single response → completed=1 immediately).
def store_complete(tid, sq_idx, is_frag1=False):
    # Called from up_ff_dcache_resp when a store-completion response is buffered.
    # Decrements storesInFlight so further stores can issue (TSO W-wide cap).
    s.state_storesInFlight[tid] -= 1   # chkassert: prior value > 0
    entry = s.state_sq[sq_idx]
    if entry["split"] is not None:
        # Split store: wait for BOTH fragment responses before completed=1.
        # is_frag1=False → frag0 done; is_frag1=True → frag1 done.
        if not is_frag1:
            entry["split"]["frag0_done"] = True
        else:
            entry["split"]["frag1_done"] = True
        if entry["split"]["frag0_done"] and entry["split"]["frag1_done"]:
            entry["completed"]              = True
            entry["has_stale_translation"]  = False   # ADR 0021 C3: clear on D-Cache resp
    else:
        # Aligned store: single response → completed=1.
        entry["completed"]              = True
        entry["has_stale_translation"]  = False       # ADR 0021 C3: clear on D-Cache resp
    # Push to pending_store_complete for the batch-pop below.
    s.pending_store_complete = True
    s.pending_store_complete_tid = tid

def up_ff_store_complete():
    if not s.pending_store_complete: return
    tid = s.pending_store_complete_tid
    # Batch-pop consecutive completed SQ head entries (SQCompletePopWidth/cycle).
    # This replaces the prior retire_store CalleeIfcCL single-step advance
    # (ADR 0021 C7 — retire_store is ELIMINATED).
    popped = 0
    while (s.state_store_count[tid] > 0
           and popped < SQCompletePopWidth
           and s.state_sq[s.state_store_head[tid]]["completed"]):
        head_idx = s.state_store_head[tid]
        s.state_sq[head_idx]["valid"]     = False
        s.state_sq[head_idx]["completed"] = False
        s.state_store_head[tid]  = (head_idx + 1) % s.cfg_sq_per_thread
        s.state_store_count[tid] -= 1
        popped += 1
        # storeWBIt wraps to "end()" when the SQ empties (C++ lsq_unit.cc:910)
        if s.state_store_count[tid] == 0:
            s.state_storeWBIt[tid] = s.state_store_tail[tid]   # == head; not dereferenceable
    s.pending_store_complete = False
```

> **`retire_store` CalleeIfcCL is ELIMINATED (ADR 0021 C7):** the prior `retire_store(tid)` CalleeIfcCL advanced `state_store_head` by 1 per call (used by Commit to retire stores one at a time, primarily to enable the release/SC SQ-head check). This is replaced by `up_ff_store_complete`'s batch-pop, which advances `state_store_head` by N (up to `SQCompletePopWidth`) per cycle based on the `completed=1` flag. The release/SC SQ-head check (`(se.is_sc or se.is_release) and state_storeWBIt != state_sq_head[tid]` in §3.10) now keys off the autonomous batch-pop instead of a Commit-driven single-step advance. This decouples store retirement from the Commit stage and matches gem5's `completeStore` batch-pop semantics ([lsq_unit.cc:910](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L910)). The `retire_store` CalleeIfcCL method and its `pending_retire_store` buffer (still present in the current implementation at `src/cpu/pyo3/pymtl3/o3/sq_store_cl.py`) are to be removed.

> **`has_stale_translation` clear (ADR 0021 C3):** the `store_complete_handler` above also clears `has_stale_translation=False` when the entry reaches `completed=1`. This is the canonical clear site — full re-execution (DTLB → D-Cache → clear) is complete at this point. The `up_once_tlbi_stale_scan` block (§3.9) had set the flag and re-issued `translate_req`; the flag now clears only after the D-Cache responds to the re-translated store. See ADR 0021 C3 decision 2.

> **Ack ordering (2026-09-30):** `store_complete` acks are retired in per-thread issue order — the batch-pop only ever advances `state_store_head` over consecutive `completed=1` entries, so an out-of-order ack (e.g., a split store's frag1 arriving before an older store's ack) is held until the head reaches it; split entries wait for BOTH fragments before `completed=1`. Combined with the W-wide issue budget this preserves TSO: writes become globally visible in per-thread program order, one `DcacheWritePorts`-wide window at a time.

### 3.12 Squashed-bypass path (ADR 0024 — gap C6)

<!-- ADR 0024 — gap C6: squashed-bypass for stores -->

> **ADR 0024 (gap C6 — Squashed-bypass path, 2026-07-07):** when the IQ issues a store with `squashed=True` (detected at issue time per lazy squash — pyisa ADR 0002), the LSQ skips ALL memory access (DTLB, CAM, D-Cache, AMO RMW, LR/SC) and short-circuits to completion. The `squashed` flag is carried on the execute-time `execute(sq_idx, ..., squashed=True)` interface (§1.1a) and persisted on the SQ entry (§2). See "Squashed-bypass path" in CONTEXT.md (LSQ Round 10).

> **Pair-atomicity of AMOs (2026-11-08, lrsc-deadlock fix — normative; twin text in [LQCoreCL_SubBlock_Spec.md](LQCoreCL_SubBlock_Spec.md) §3.12):** an AMO is ONE instruction with an LQ half and an SQ half sharing one ROB entry. (a) For `is_atomic` entries, the writeback-eligibility self-notification ("store executed" / `create_store_bypass`) MUST NOT fire before the RMW handshake (`set_amo_data` → `amo_data_ready`) has landed — an AMO never self-reports executed prematurely, and its ROB entry must not retire on such a notification. (b) If the paired LQ half takes the squashed-bypass path (§3.12 C6), the SQ half resolves **the same way**: no memory effect, no writeback, entry released, `storesToWB` credited back. (c) Wedge invariant: every surviving `is_atomic` SQ entry reaches `amo_data_ready` **exactly once** (handshake or pair-kill), so the writeback engine's `is_atomic and not amo_data_ready` gate (the `continue` wait) can never wait forever. **Fork guard (stop-rule):** `squashed=True ⇔ dead` (pyisa ADR 0002); a dead entry surviving the ROB walkback or a LIVE entry carrying `squashed=True` is a different defect — stop and report.
>
> **P5 amendment 2026-11-19 (grill, plan-set 2026-11-18-plan-set-ci-run-44198909122-f1-f4-cosim.md):** the pair-kill leg of (c) is now DEFINED for the **trap carrier** (a store-class instruction that takes a synchronous trap at commit — e.g. the C-9 misaligned SC): `parent.trap_release(tid, rob_idx)` rides the `pending_squash_entries` kill machinery and releases the carrier's SQ entry (and its AMO/SC pair partner) with NO memory effect and FULL `storesToWB` credit regardless of `canWB`/`sc_released`/`is_squashed`, at the fault-retire/trap-squash fire. The trap squash boundary (`head_sn-1`) deliberately excludes the carrier from the ROB walk (it retires) — the LSQ release is the carrier's ONLY release path, and it must fire exactly once (release-exactly-once). Without this the carrier's SQ entry orphaned forever, `storesToWB` was never credited, and `any_stores_to_wb` latched deadlocking Commit's non-spec-release gate (the P5 deadlock).

**Trigger:** `execute(sq_idx, ..., squashed=True)` — the `squashed` arg is True.

**Flow:**
1. Set `state_sq[sq_idx].squashed = True` (§2).
2. Skip DTLB translation, SQ CAM participation, violation scan, D-Cache writeback.
3. Send `lsq_execute_resp(seqnum, data=0, fault=0, squashed=True)` to WriteBack (WriteBack skips PhysRegFile write + Scoreboard + IEWControl signaling, but still calls `wakeDependents` to propagate wakeup — matches the architectural invariant "squashed instructions still wake dependents to avoid deadlock").
4. Send `fu_or_lsq_done_idx(inst_list_idx)` to IQ (releases the instList entry — without this the instList leaks; gap C5).
5. Mark the SQ entry for early release (it does not go through the normal commit→writeback pipeline).

> **Note:** the SQ entry allocated at dispatch is NOT walked back on squash — the lazy-squash model leaves it in place; the squashed-bypass path simply completes it without side effects. `fu_or_lsq_done_idx` MUST be called (gap C5) so the IQ releases the instList entry — squashed completions are not exempt. See "fu_or_lsq_done_idx at every completion" in CONTEXT.md (LSQ Round 10).
>
> **Squash clears write-engine eligibility (2026-09-30):** the squash walk (LSQ_Block_Spec.md §3.8, walk-all) clears `canWB` AND `sc_released` on every squashed entry, and the post-walk chkassert verifies the full invariant **squash ∩ (canWB ∪ sc_released) = ∅**. A squashed store can therefore never be picked up by the write engine (§3.10) nor wedge mid-handshake: release → write → ack → completed → retire all quiesce for squashed entries.

---

## 4. Timing

| Operation | Latency |
|-----------|---------|
| `insert` | 1 cycle (dispatch) — <!-- ADR 0024 --> returns `sq_idx` combinationally; tail increment committed `@update_ff` |
| `execute` | 1 cycle (execute-time; <!-- ADR 0024 --> captures vaddr/size/data/inst_list_idx, triggers DTLB) |
| `set_phys_addr` | 1 cycle (DTLB response) |
| `forward_query` | Combinational (same cycle) |
| `store_execute` | 1 cycle (violation scan) — **ADR 0021 C10:** 1 cycle for aligned, 2 cycles for split (per-fragment `violation_check` calls, see §3.4) |
| `store_writeback` (aligned) | 1 cycle (D-Cache write) |
| `store_writeback` (split, ADR 0021 C10) | 1 cycle to issue TWO `dcache_store_pa_req` + variable wait for BOTH `store_complete` responses |
| `commit_stores` | 1 cycle per batch (sets `canWB` — non-SC only; SC eligibility via `sc_released` at the ROB head) |
| `up_once_tlbi_stale_scan` (ADR 0021 C3) | 1 cycle per re-translation request issued (eager scan every cycle) |
| `up_ff_store_complete` (ADR 0021 C7) | 1 cycle per batch (pops up to `SQCompletePopWidth` consecutive `completed=1` entries) |
| `has_stale(tid)` (ADR 0021 C3) | Combinational (same cycle) |
| `tlbi_sync_comp` aggregation | Combinational parent poll of `lq_core.has_stale` AND `sq_store.has_stale` (1 cycle) |
| `dependents_broadcast` (ADR 0024 D3) | Combinational (same cycle as SQ FSM → `executed`); LQ `dependents_update` AND-match is combinational |
| data-prefetch / zero-size store skip (ADR 0024) | 1 cycle (advance `state_storeWBIt` without D-Cache send) |
| store backpressure retry (ADR 0024 D4) | 1 cycle per retry when `dcache_store_pa_req.rdy()==False` (retries same store, no WBIt advance) |
| squashed-bypass store completion (ADR 0024 C6) | Combinational (short-circuit `execute_resp` + `fu_or_lsq_done_idx`; no DTLB/D-Cache) |

> **ADR 0021 timing notes:**
> - **C3 (TLBI):** the sync barrier latency = max time for any stale entry to complete full re-execution (DTLB walk + D-Cache response). The eager scan ensures the re-translation is issued the cycle after `tlbi_inv` is consumed, not deferred until next access.
> - **C7 (batch retirement):** decouples retirement throughput from TSO single-store-in-flight serialization. Up to `SQCompletePopWidth` (default 2 — ADR-0057 rename: the value is SQStore's own, no longer borrowed from a global writeback width) entries can be popped per cycle once they reach `completed=1`, even though only one store was in flight to the D-Cache at a time.
> - **C10 (split stores):** the per-fragment `violation_check` calls happen sequentially within the same `@update_once` cycle (combinational), so split-store execute is 1 cycle in the CL model. RTL may take 2 cycles (one per fragment) as an optimization hint (ADR 0021 C10 decision 3 "Multi-cycle scan").

---

## 5. Simplifications (TODO)

- Single-thread (MaxThreads=1)
- ~~No split/unaligned store handling~~ **Resolved by ADR 0021 C10 (2026-07-06):** full two-fragment split D-Cache store access now specified in §3.10 (page-boundary split only; cache-line splits handled internally by the D-Cache).
- No cache maintenance operation (CBO) writeback
- No fence predecessor/successor set handling
- ~~**Open (known hole, recorded 2026-11-01, out of scope of the M5 fix):** the translate-time violation scan skips not-yet-translated loads (`eff_addr_valid=0`) and there is no later repair pass — a load whose address translates after the store's scan is never re-checked against that store.~~ **RESOLVED — deferred violation repair (R2 ruling 2026-11-01).** Every load whose own translation completes is re-checked against the OLDER stores whose translate-time scan it outlived (i.e. stores with `eff_addr_valid=1` at the load's translation completion; stores still un-translated will see the now-translated load in their own scan). The re-check uses the SAME window law the scan uses — age (`store.sq_alloc < load.sq_snap`, the ADR 0042 keys) and the `LSQDepCheckShift` range overlap, with the scan's `strictly_ordered` exclusion — and fires `violation_signal`/replay through the scan's own sticky+ack repair path (LQCoreCL owns the fire; the load is the squash target). It runs at every translation completion until the store's writeback is visible, so a replay that again outruns a slow store is repaired again. **C10 reliance chain (explicit):** ADR 0021 C10 pins split loads OUT of the forward CAM and makes split stores non-forwardable, so those pairs have NO forwarding RAW protection and rely ENTIRELY on this backstop — the repair therefore fires for exactly the pairs the forward CAM cannot serve (split load or split store); CAM-servable pairs (forward hit / partial-stall / waiting_data) never commit stale data and are not replayed. The repair lives in `lsq_parent_cl.py` (the `translate_result` path) + `lq_core_cl.py` (`deferred_violation` CalleeIfcCL → `violation_signal`).

> **ADR 0021 status (2026-07-06):** the three CRITICAL gaps resolved by ADR 0021 are now specified in this sub-block spec:
> - **C3 (TLBI stale re-translation):** §1.10 (`tlbi_inv`), §1.11 (`translate_req`), §1.12 (`has_stale`), §2 (`vaddr`/`has_stale_translation` fields + `pending_tlbi_inv`/`state_tlbi_in_flight` state), §3.9 (`up_once_tlbi_stale_scan`), §3.11 (stale clear in `store_complete_handler`).
> - **C6 (two-stage store writeback wiring):** §3.5 callout (parent wires `commit_stores`, not `store_writeback`).
> - **C7 (store retirement via `up_ff_store_complete`):** §3.11 (NEW `@update_ff` batch-pop; `retire_store` CalleeIfcCL ELIMINATED).
> - **C10 (split/unaligned D-Cache access for stores):** §3.4 (per-fragment `violation_check`), §3.10 (split D-Cache path in `up_once_writeback_stores`), §3.11 (split `store_complete` handling — wait for BOTH fragments).
>
> Implementation work remaining: the current implementation at `src/cpu/pyo3/pymtl3/o3/sq_store_cl.py` does NOT yet include these ADR 0021 changes — the spec updates here are the design contract for the implementation work. Notably, the implementation still has `retire_store` CalleeIfcCL (to be removed per C7) and uses single-fragment `dcache_store_pa_req` (to be extended per C10).
