# LSQParentCL — Top-Level LSQ Wiring Sub-Block Spec

> **Parent spec:** [LSQ_Block_Spec.md](LSQ_Block_Spec.md) (§1, §3, §6)
> **ADRs:** [ADR 0015 — VIPT speculative L1 load](../superpowers/o3_execute/adr/0015-vipt-speculative-l1-load.md), [ADR 0013 — TLBI controller](../superpowers/o3_execute/adr/0013-full-tlbi-controller.md), [ADR 0021 — LSQ gap resolution: TLBI, snoop ReExec, split](../superpowers/o3_execute/adr/0021-lsq-gap-resolution-tlbi-snoop-split.md), [ADR 0024 — LSQ gap report resolution decisions](../superpowers/o3_execute/adr/0024-lsq-gap-report-resolution-decisions.md)
> **CONTEXT.md:** [Physical-address dependency checking](../superpowers/o3_execute/CONTEXT.md), [VIPT speculative L1 load](../superpowers/o3_execute/CONTEXT.md), [LSQ 3-component decomposition](../superpowers/o3_execute/CONTEXT.md), [LSQ Round 10 — gap report resolution](../superpowers/o3_execute/CONTEXT.md) <!-- ADR 0024 -->

The LSQParentCL is the top-level LSQ component that instantiates and wires the three LSQ sub-blocks (DTLBProbeCL, SQStoreCL, LQCoreCL) and exposes external interfaces to ReadOperand, WriteBack, IEWControl, D-Cache, and DTLB. It owns LQ/SQ allocation, squash/drain handling, TLBI integration, and status signal computation.

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — 4-component decomposition confirmed:** the prior sentence's "three LSQ sub-blocks" is **superseded** — per ADR 0020 decision 2 (confirmed by ADR 0024 Decision 2), the parent instantiates and wires **four** LSQ sub-blocks: DTLBProbeCL, SQStoreCL, LQCoreCL, and **StoreSetCL** (the 4th sub-block, §2 Sub-Block Instances). StoreSetCL is LSQ-private (no external consumers). The MDU (MemDepUnitCL) is deleted entirely — its non-spec/barrier logic moves to LSQParentCL (§2 `loadBarrierSNs`/`storeBarrierSNs`), its predictor logic moves to StoreSetCL. See "LSQ 4-component decomposition" in CONTEXT.md (LSQ Round 8/10).

---

## 1. Interfaces

### 1.1 ReadOperand → LSQParent: Execute Load (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `execute_load` | `seqnum: int, vaddr: int, size: int, tid: int` | Issue a load. Allocates LQ entry, sends DTLB translation request. |

### 1.2 ReadOperand → LSQParent: Execute Store (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `execute_store` | `seqnum: int, vaddr: int, size: int, data: int, tid: int` | Issue a store. Allocates SQ entry, sends DTLB translation request. |

### 1.3 Commit → LSQParent: Store Commit (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `store_commit` | `idx: int` | Commit a store for D-Cache writeback. Forwards to SQStoreCL `store_writeback`. |

### 1.4 IEWControl → LSQParent: Squash (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `ic_squash` | `squashed_num: int, tid=0` | Squash all entries younger than `squashed_num`. Walks LQ and SQ. |

### 1.5 IEWControl → LSQParent: Drain (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `ic_drain` | `tid=0` | Drain request. Stops accepting new requests. |

### 1.6 TLBI Controller → LSQParent: TLBI Invalidate (CalleeIfcCL)

> **ADR 0021 update (2026-07-06) — C3 (TLBI):** TLBI scope is **full flush only** — `tlbi_inv(tid)` marks all in-flight entries for `tid` as stale (no addr-range filtering), matching gem5's `startStaleTranslationFlush` ([lsq_unit.cc:1264-1276](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1264)). RISC-V SFENCE.VMA ranged flush is handled by the TLBI controller, which broadcasts full-flush `tlbi_inv` regardless of range. The parent does NOT scan LQ/SQ entries directly — per ADR 0021 decision 3 ("Sub-block owned"), it forwards `tlbi_inv(tid)` to **both** `lq_core.tlbi_inv(tid)` and `sq_store.tlbi_inv(tid)` via `up_once_tlbi_forward` (§3.6). Sub-blocks own the `has_stale_translation` flag, stale-scan logic, and eager re-translation (ADR 0021 decision 2 — actively scan each cycle, not lazy). The parent aggregates `tlbi_sync_comp` from both sub-blocks' `has_stale(tid)` methods (§1.15, §3.7). See LSQ_Block_Spec.md §1.9 for the authoritative interface definition.

| Method | Args | Description |
|--------|------|-------------|
| `tlbi_inv` | `tid: int` | Full-flush TLBI invalidation. Buffers to `pending_tlbi_inv[tid]`; `up_once_tlbi_forward` (§3.6) forwards to both `lq_core.tlbi_inv(tid)` and `sq_store.tlbi_inv(tid)`. Each sub-block's `@update_ff` sets `has_stale_translation=1` on entries for `tid` where `eff_addr_valid && !completed` (stale filter — ADR 0021 decision 5, matching gem5's `markAsStaleTranslation` filter at [lsq.cc:1142-1145](file:///home/cp/gem5/src/cpu/o3/lsq.cc#L1142)). |

### 1.7 DTLBProbe → LSQParent: Translate Result (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `translate_result` | `tag: int, paddr: int, fault: int, l1_hit: bool, l1_data: int` | DTLB translation + L1 probe result. Sets phys_addr on LQ/SQ entry via `set_phys_addr`. |

### 1.8 LSQParent → WriteBack: Execute Response (CallerIfcCL)

| Signal | Args | Description |
|--------|------|-------------|
| `lsq_execute_resp` | bundle `(seqnum, rob_idx, alloc_no, tid, cluster_id, iq_local_id, data, fault, is_load, squashed, predicated)` (Q2-7, 2026-09-30) | Load/store completion to WriteBack — bundle-ized; the legacy bare `(seqnum, data, fault)` triple is superseded. WriteBack tracks issued/executed/completed from these bundles alone (no separate `ro_inst_executed` — Q2-3, §1.21). |

### 1.9 LSQParent → IEWControl: Violation Signal (CallerIfcCL)

| Signal | Args | Description |
|--------|------|-------------|
| `violation_signal` | `(tid, load_seq, load_pc, load_rob_idx, load_sre_id)` | Memory-ordering violation detected: the invalidated younger load is the squash target. `load_rob_idx` is its `rob_find` identity anchor (P1/P7); `load_sre_id` lets Commit's SRE cancel test index the load's epoch (ADR 0042). (Owned by LQCoreCL and aliased up by the parent; both the store→load scan and the load-on-load snoop fire it.) |

### 1.10 LSQParent → IQ: Done Index (CallerIfcCL)

| Signal | Args | Description |
|--------|------|-------------|
| `fu_or_lsq_done_idx` | `inst_list_idx: int` | instList entry release to IQ (§1.10). |

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — `fu_or_lsq_done_idx` at EVERY completion (gap C5):** the parent MUST call `fu_or_lsq_done_idx(inst_list_idx)` after EVERY memory access completion — forwarded from the sub-block that completed the access (LQCoreCL for loads, SQStoreCL for stores). The complete list of completion sites: forwarded loads, D-Cache load responses, store execute, AMO execute (LQ+SQ pair), split-load fragment merges, predicated-false loads, and squashed-bypass (§3.11 in LSQ_Block_Spec.md). The `inst_list_idx` is carried from the execute-time request (stored on the LQ/SQ entry at `execute_load`/`execute_store` per the refined signatures in LSQ_Block_Spec.md §1.2). See "fu_or_lsq_done_idx at every completion" in CONTEXT.md (LSQ Round 10).

### 1.11 LSQParent → IQ: Load Retry (CallerIfcCL)

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — SUPERSEDED:** the `load_retry` CallerIfcCL below is **superseded** and removed from the implementation per ADR 0020 decision 5 (LSQ-owns-re-execution — the LQ entry itself is the replay slot) and ADR 0024 (confirmed). The LSQ handles D-Cache NAK internally via the `dcache_resp` `failure_type ∈ {Retry, Block}` classification (LSQ_Block_Spec.md §1.5) — it re-triggers load execution from LQ entry state (`stalled`/`stalling_store_seq`/`pending_resp`/`resp_data` fields) instead of signaling the IQ. No LSQ→IQ feedback path for retry/block/unblock exists. The row below is retained for history only.

| Signal | Args | Description |
|--------|------|-------------|
| `load_retry` | `(seqnum,)` | ~~D-Cache NAK — retry load (cache not blocked).~~ SUPERSEDED — see ADR 0024 note above. |

### 1.12 LSQParent → IQ: Load Block (CallerIfcCL)

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — SUPERSEDED:** the `load_block` CallerIfcCL below is **superseded** and removed from the implementation (same rationale as §1.11 — ADR 0020 decision 5 + ADR 0024 confirmation). The LSQ handles D-Cache block internally. Retained for history only.

| Signal | Args | Description |
|--------|------|-------------|
| `load_block` | `(seqnum,)` | ~~D-Cache NAK — cache blocked, stall until `cache_unblocked`.~~ SUPERSEDED — see ADR 0024 note above. |

### 1.13 LSQParent → IQ: Cache Unblocked (CallerIfcCL)

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — SUPERSEDED:** the `cache_unblocked` CallerIfcCL below is **superseded** and removed from the implementation (same rationale as §1.11 — ADR 0020 decision 5 + ADR 0024 confirmation). Retained for history only. Note: `dcache_req_retry` (formerly in LSQ_Block_Spec.md §1.5) is also removed per ADR 0024 Decision 4 — store backpressure is via `rdy()` only, not NACK.

| Signal | Args | Description |
|--------|------|-------------|
| `cache_unblocked` | `(tid,)` | ~~Cache unblocked notification.~~ SUPERSEDED — see ADR 0024 note above. |

### 1.14 LSQParent → IEWControl: Squash Complete (CallerIfcCL)

| Signal | Args | Description |
|--------|------|-------------|
| `squash_complete` | `tid: int` | Squash walk finished. |

### 1.15 LSQParent → TLBI Controller: Sync Complete (CallerIfcCL)

> **ADR 0021 update (2026-07-06) — C3 (TLBI):** the parent **aggregates** `tlbi_sync_comp` from both sub-blocks per ADR 0021 decision 6. It asserts `tlbi_sync_comp(tid)` in `up_once_tlbi_sync_aggregate` (§3.7) when **both** `lq_core.has_stale(tid)==False` AND `sq_store.has_stale(tid)==False` — i.e., neither sub-block has any remaining stale entries for `tid`. The `has_stale(tid)` method is a combinational query on each sub-block (returns True if any entry for `tid` has `has_stale_translation=1`). Until both report False, the TLBI controller holds the TLBI operation pending. See LSQ_Block_Spec.md §1.9.

| Signal | Args | Description |
|--------|------|-------------|
| `tlbi_sync_comp` | `tid: int` | TLBI sync barrier completed. Asserted by `up_once_tlbi_sync_aggregate` (§3.7) when both sub-blocks report no stale entries for `tid` (aggregation of `lq_core.has_stale(tid)` AND `sq_store.has_stale(tid)`). |

### 1.16 IEW Dispatch → LSQParent: Insert Load / Insert Store (CalleeIfcCL)

> **ADR 0020 update (2026-07-06):** these dispatch-time insert interfaces were defined in the top-level spec (LSQ_Block_Spec.md §1.1) but missing from this sub-block spec. They are now added here. Per ADR 0020 decision 1, LQ/SQ entries are allocated at **instruction dispatch** (NOT at execute time). The execute-time `execute_load`/`execute_store` (§1.1/§1.2 above) receive the dispatch-allocated `lq_idx`/`sq_idx` echoed back from the DynInst and only trigger DTLB/D-Cache access — they do NOT allocate. The dispatch-time insert also performs StoreSet prediction (queries StoreSetCL sub-block, §2) and sets the `dependents` bit vector on the predicted-producer SQ entry (LSQ_Block_Spec.md §1.12).

| Method | Args | Description |
|--------|------|-------------|
| `insert_load` | `inst: DynInst, tid: int` | Allocate LQ entry at dispatch. Captures PC + seqnum + tid. Queries StoreSetCL `check_inst(pc)` for predicted producer; if predicted, sets `dependents[lq_idx]` on producer SQ entry + increments LQ `pending_producers`. Forwards to LQCoreCL `insert`. |
| `insert_store` | `inst: DynInst, tid: int, is_atomic: bool, is_sc: bool` | Allocate SQ entry at dispatch. Captures PC + seqnum + tid + flags. Queries StoreSetCL `check_inst(pc)` for predicted producer. Forwards to SQStoreCL `insert`. Sets `non_spec=True` for atomics/load-acquire/store-release (§1.17). |

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — Decision 1 (dispatch-time insert with combinational return):** the `insert_load`/`insert_store` signatures above are refined to return the allocated index **combinationally**. The `inst: DynInst` argument is superseded by explicit scalar args (the LSQ no longer takes the DynInst at insert — the per-entry `inst`/DynInstPtr is captured at execute via `inst_list_idx`). The refined signatures are:
>
> | Method | Refined signature | Returns |
> |--------|-------------------|---------|
> | `insert_load` | `(seqnum, tid, pc, strictly_ordered=False, … , rob_idx=0, alloc_no=0, dispatch_slot=-1, sre_id=-1) → lq_idx` | allocated `lq_idx` (combinational read of `state_lq_alloc[tid]`; tail increment committed by `@update_ff`) |
> | `insert_store` | `(seqnum, tid, pc, is_atomic=False, is_sc=False, mem_size=0, … , rob_idx=0, alloc_no=0, dispatch_slot=-1) → sq_idx` | allocated `sq_idx` (combinational read of `state_sq_alloc[tid]`; tail increment committed by `@update_ff`) |
>
> **Design B/C fields (plan-set 2026-09-26, ADR 0042):** `dispatch_slot` is Dispatch's within-bundle slot (`view_idx`), deciding same-cycle load/store age (Design C; `-1` is a hard error for a genuine same-cycle pair). `sre_id` is the load's SRE id, latched for both violation fire sites (Design B). The full argument lists are the top-level spec's LSQ_Block_Spec.md §1.1 table. The SQ entry's own `sq_alloc` is not an argument — it is captured from `state_sq_alloc_count` at insert.
>
> The CL 5-Layer violation (CalleeIfcCL reading `state_lq_alloc[tid]`) is acceptable because the method only READS the tail pointer (doesn't write it) — the write still happens in `@update_ff`. Same-cycle double-insert is not a concern (dispatch is single-issue per thread). IEW stores the returned `lq_idx`/`sq_idx` in the DynInst and passes it to `execute_load`/`execute_store` at execute time (§1.1/§1.2). See "Dispatch-time LSQ allocation (refined)" in CONTEXT.md (LSQ Round 10) and LSQ_Block_Spec.md §1.1.

> **Revision (2026-09-30, LSQ refactor — multi-slot insert):** dispatch inserts are per-thread, per-port arrays — `pending_ins_load[tid][LoadInsertPorts]` and `pending_ins_store[tid][StoreInsertPorts]` with **`LoadInsertPorts = StoreInsertPorts = 4`** (LSQ_Block_Spec.md §1.1). Each free slot accepts one insert per cycle; capacity overflow is a **hard-raise** (no retry path — dispatch guarantees fit). The execute-time arrays `pending_exec_load[LoadPorts]` / `pending_exec_store_addr[storeAddrPorts]` / `pending_exec_store_data[storeDataPorts]` (§2 below) are separate and narrower; STA and STD use INDEPENDENT slot pools (ADR 0027 + batch 4).

### 1.17 Commit → LSQParent: Non-Speculative / Fence / Commit-Loads (CalleeIfcCL)

> **ADR 0020 update (2026-07-06):** these Commit→LSQ direct CalleeIfcCL methods replace the prior IQ→MDU paths for non-speculative instruction readiness, barrier completion, and load commit. Per ADR 0020 decision 4, the LSQ owns non-speculative handling entirely — no IQ→MDU path. See LSQ_Block_Spec.md §1.3 and §1.13.

| Method | Args | Description |
|--------|------|-------------|
| `nonSpecInstReady` | `seqnum: int` | Commit signals that a non-speculative instruction (atomic / load-acquire / store-release) is ready to execute. Clears the `non_spec` stall on the matching SQ entry. Replaces IQ→MDU `nonSpecInstReady`. (P2, plan-set 2026-09-05: the payload is the instruction's **rob_idx** — entries match on their `rob_idx`, not seqnum.) |
| `fence_complete` | `seqnum: int` | **DELETED per ADR 0041 (implemented 2026-09-26, `c30271d5f5`)** — FENCE anchors an SQ barrier placeholder; the disable event is the placeholder's own commit (see ADR 0041 §6). Historical: Commit signals that a FENCE has reached commit. Removes `seqnum` from `loadBarrierSNs`/`storeBarrierSNs`, unblocking younger memory ops of matching type. FENCE does NOT allocate an LQ/SQ entry. Replaces MDU barrier SN set handling. |
| `commit_loads` | `tid: int, youngest_seqnum: int, retire_pos: int` | Commit signals load retirement. Pops LQ head entries up to the retiring head's allocation **position** (`retire_pos`; P7/ADR 0010 — no seqnum fall-back, a missing position is a hard error), held while an older store is un-scanned (`sq_snap > sq_oldest_unscanned[tid]`, ADR 0042). `youngest_seqnum` is a diagnostic mirror. (Was already in the top-level spec §1.3; added here for completeness of the sub-block interface list.) |

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — confirms nonSpecInstReady/fence_complete (gap C4):** these two CalleeIfcCL methods are confirmed as the sole non-speculative-handling interface (the MDU is deleted per ADR 0024 Decision 2). `nonSpecInstReady(seqnum)` clears the `non_spec` stall on the SQ entry — the SQ entry's `non_spec` flag (§2.2 in LSQ_Block_Spec.md) gates execution until this signal arrives. `fence_complete(seqnum)` removes the seqnum from the LSQ-owned `loadBarrierSNs`/`storeBarrierSNs` CAMs (§2 Internal State below) — FENCE does NOT allocate an LQ/SQ entry, tracked only in barrier SN sets. See "LSQ-owned non-speculative handling (refined)" in CONTEXT.md (LSQ Round 10).

### 1.18 D-Cache → LSQParent: D-Cache Response (CalleeIfcCL)

> **ADR 0021 update (2026-07-06) — C10 (Split/Unaligned):** the parent's `dcache_resp` CalleeIfcCL must route frag1 D-Cache responses (split/unaligned accesses) to the correct sub-block. Per ADR 0021 decision 4, the D-Cache response tag **reuses the DTLB tag scheme**: frag0 tag = `lq_idx` (loads) or `sq_idx + lq_size` (stores); frag1 tag = `lq_idx + (lq_size + sq_size)` (loads) or `sq_idx + lq_size + (lq_size + sq_size)` (stores). The parent's `up_once_dcache_resp_route` (§3.9) checks `tag >= (lq_size + sq_size)` to identify frag1 and routes accordingly. Sub-blocks handle response merging for split accesses — `completed=True` is set only when BOTH frag0 and frag1 responses are received; data is merged as `frag0_data | (frag1_data << (frag0_size * 8))` (ADR 0021 decision 5). Partial fault: one fragment may fault while the other succeeds (track `frag0_fault` / `frag1_fault` separately). See LSQ_Block_Spec.md §1.5 and §3.3 (split D-Cache response merging).

| Method | Args | Description |
|--------|------|-------------|
| `dcache_resp` | `tag: int, data: int, fault: int` | D-Cache load/store completion. Buffers to `pending_dcache_resp`; `up_once_dcache_resp_route` (§3.9) routes by tag: frag0 (`tag < lq_size + sq_size`) → `lq_core.dcache_resp` (load) or `sq_store.dcache_resp` (store) based on `tag < lq_size`; frag1 (`tag >= lq_size + sq_size`) → sub-block that owns the split entry (strip the frag1 offset `lq_size + sq_size` to recover the base tag, then route as frag0). Sub-blocks perform response merging for split accesses. |

### 1.19 D-Cache Snoop → LSQParent: Snoop Invalidate (CalleeIfcCL)

> **ADR 0021 update (2026-07-06) — C4 (Snoop ReExec):** the parent's `snoop_inv` CalleeIfcCL forwards to **`lq_core.snoop_inv(addr, is_resp)` only** — snoop ReExec is handled entirely inside LQCoreCL per ADR 0021 C4 decisions (clear `completed`, re-issue D-Cache with **existing** PA, **NO DTLB re-trigger** — snoop invalidates the cache line, not the translation; TSO force-squash all younger same-tid loads; LL/SC clear `state_reservation_valid[tid]` on `is_lr` match). SQStoreCL is NOT snooped (stores are not speculatively executed — they write back only at commit, so a snoop cannot stale a store's data). `is_resp` is informational only (distinguishes standalone snoop from ReadRespWithInvalidate piggyback; LQ scan logic is identical — ADR 0021 C4 decision 6). Committed loads are NOT scanned (already popped from LQ by `commit_loads` — ADR 0021 C4 decision 3). See LSQ_Block_Spec.md §1.7 for the authoritative interface definition.

| Method | Args | Description |
|--------|------|-------------|
| `snoop_inv` | `addr: int, is_resp: bool` | D-Cache snoop invalidation. Buffers to `pending_snoop`; `up_once_snoop_forward` (§3.8) forwards to `lq_core.snoop_inv(addr, is_resp)`. LQCoreCL handles ReExec internally (clear `completed`, re-issue D-Cache with existing PA, TSO force-squash, LL/SC clear). `snoop_resp` asserted same cycle. |

### 1.20 IEW Control → LSQParent: Violation Acknowledge (CalleeIfcCL)

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — `violation_ack` exposed at parent (gap H1):** `violation_ack(tid)` is an IEW Control→LSQ CalleeIfcCL that clears the sticky violation state (ADR 0003 sticky+ack handshake). It exists in LQCoreCL (sub-block) but was NOT previously exposed at the parent level — IEW Control had to directly access the sub-block, breaking encapsulation. Per ADR 0024 (gap H1 resolution), the parent now exposes `violation_ack(tid)` and forwards it to `lq_core.violation_ack(tid)`. See LSQ_Block_Spec.md §1.1.

| Method | Args | Description |
|--------|------|-------------|
| `violation_ack` | `tid: int` | IEW Control acknowledges receipt of the sticky `violation_signal` (§1.9). Buffers to `pending_violation_ack[tid]`; `@update_ff` forwards to `lq_core.violation_ack(tid)` which clears `state_violation_valid[tid]`, `state_violator_store_seq[tid]`, `state_violator_load_seq[tid]`, and the PC fields. Sticky+ack handshake per ADR 0003. |

### 1.21 LSQParent → WriteBack: RO Instruction Executed (CallerIfcCL)

<!-- ADR 0024 -->
> **DELETED (Q2-3, 2026-09-30 — ADR 0025):** the `ro_inst_executed` CallerIfcCL is REMOVED — completion arrival IS the executed signal: WriteBack tracks issued/executed/completed from the `lsq_execute_resp` bundles alone (which carry `rob_idx`/`alloc_no`/`cluster_id`/`iq_local_id`, Q2-7 — see §1.8). The row below is retained for history only.

| Signal | Args | Description |
|--------|------|-------------|
| `ro_inst_executed` | `(seqnum, tid)` | ~~Load/store execute completes — signals WriteBack's in-flight tracking state machine.~~ REMOVED per Q2-3/ADR 0025 (see note above). Retained for history only. |

---

## 2. Internal State

| Variable | Type | Description |
|----------|------|-------------|
| `state_lq_alloc` | int | Next LQ slot to allocate (round-robin). Read combinationally by `insert_load` (§1.16) to return `lq_idx` (ADR 0024 Decision 1); incremented by `@update_ff`. |
| `state_sq_alloc` | int | Next SQ slot to allocate (round-robin). Read combinationally by `insert_store` (§1.16) to return `sq_idx` (ADR 0024 Decision 1); incremented by `@update_ff`. |
| `state_squash_complete` | bool | Squash walk completed flag |
| `state_draining` | bool | Drain in progress |
| `state_drain_done` | bool | All entries drained |
| `state_free_lq_entries` | int | Free LQ slot count |
| `state_free_sq_entries` | int | Free SQ slot count |
| `state_has_stores_to_wb` | bool | Stores pending writeback |
| `state_isStoreBlocked[MaxThreads]` | bool[MaxThreads] | <!-- ADR 0024 --> Per-thread store-blocked flag (ADR 0024 Decision 4). Set when `dcache_store_pa_req.rdy()` returns False before a store send; cleared when the store is successfully sent. While set, `up_once_writeback_stores` retries the SAME store at `state_storeWBIt` next cycle (does NOT advance the iterator). Replaces the legacy `dcache_req_retry` NACK mechanism — store backpressure is via `rdy()` only. See LSQ_Block_Spec.md §2.3. |
| `loadBarrierSNs[MaxThreads]` | set of SeqNumWidth | <!-- ADR 0024 --> **DELETED per ADR 0041 (implemented 2026-09-26, `c30271d5f5`)** — FENCE/aq/rl ordering is anchored by SQ barrier `barrier` placeholders; younger loads hold via the Revision-6b youngest-older-store positional gate. Historical: per-thread CAM of in-flight FENCE seqnums gating younger loads (LSQ-owned, moved from MDU per ADR 0020 decision 4 + ADR 0024 confirmation). At `insert_load`/`insert_store`, if inst is a FENCE, its seqnum is added to the appropriate barrier set (decoded from `inst.fence_pred`/`inst.fence_succ`). Removed by `fence_complete(seqnum)` (§1.17). FENCE does NOT allocate an LQ/SQ entry. See LSQ_Block_Spec.md §1.13/§3.12. |
| `storeBarrierSNs[MaxThreads]` | set of SeqNumWidth | <!-- ADR 0024 --> **DELETED per ADR 0041 (implemented 2026-09-26, `c30271d5f5`)** — same supersession as `loadBarrierSNs`. Historical: per-thread CAM of in-flight FENCE seqnums gating younger stores (LSQ-owned, moved from MDU). Same mechanism as `loadBarrierSNs` but for stores. Removed by `fence_complete(seqnum)` (§1.17). |

### Pending Buffers (Layer 1 staging)

> **ADR 0021 update (2026-07-06):** the parent buffers TLBI invalidation, snoop, and D-Cache response requests in `pending_*` buffers (Layer 1) before forwarding/routing to sub-blocks in `@update_once` (Layers 2–4). This follows the CL 5-layer pattern — CalleeIfcCL methods only buffer; sub-block calls happen in `@update_once`. See LSQ_Block_Spec.md §2.6 for the full pending-buffer list.

| Buffer | Writer | Consumer/clearer | Purpose |
|--------|--------|------------------|---------|
| `pending_tlbi_inv[tid]` | `tlbi_inv` CalleeIfcCL (§1.6) | `up_once_tlbi_forward` (§3.6) | TLBI invalidation — forwarded to both `lq_core.tlbi_inv(tid)` and `sq_store.tlbi_inv(tid)` (ADR 0021 C3). |
| `pending_snoop` | `snoop_inv` CalleeIfcCL (§1.19) | `up_once_snoop_forward` (§3.8) | D-Cache snoop — forwarded to `lq_core.snoop_inv(addr, is_resp)` (ADR 0021 C4). |
| `pending_dcache_resp` | `dcache_resp` CalleeIfcCL (§1.18) | `up_once_dcache_resp_route` (§3.9) | D-Cache response — routed by tag to `lq_core.dcache_resp` / `sq_store.dcache_resp`; frag1 split responses identified by `tag >= (lq_size + sq_size)` (ADR 0021 C10). |
| `pending_exec_load[LoadPorts]` | `execute_load` CalleeIfcCL (§1.1) | `@update_once` then `@update_ff` | <!-- ADR 0024 --> Per-port array indexed `[0..LoadPorts-1]` (gap H2). **`LoadPorts` = 3** (2026-09-30, Q1-1 — = `DcacheReadPorts`; the legacy default 4 is superseded, LSQ_Block_Spec.md §7). The IQ may issue up to `LoadPorts` memory ops per cycle. `rdy()` checks all slots; the first free slot accepts. `up_once_load` iterates all non-None slots and processes them in parallel, subject to `DTLBPorts`. Replaces the legacy single-entry scalar. |
| `pending_exec_store_addr[storeAddrPorts]` + `pending_exec_store_data[storeDataPorts]` | `execute_store_addr` (STA) / `execute_store_data` (STD) CalleeIfcCL (§1.2) | `@update_once` then `@update_ff` | <!-- ADR 0024 + ADR 0027 + batch 4 --> Two INDEPENDENT per-port slot pools (ADR 0027, split landed 2026-09-30): `pending_exec_store_addr` indexed `[0..storeAddrPorts-1]` (STA, issues translation `storeAddrPorts`-wide) and `pending_exec_store_data` indexed `[0..storeDataPorts-1]` (STD, delivers store data `storeDataPorts`-wide). An ADDR half and a DATA half never contend for the same slot; arrival order is irrelevant. **`storeAddrPorts` = 2, `storeDataPorts` = 2** (Q1-1). The legacy `LoadPorts=4`/`StorePorts=2` defaults and the shared `pending_exec_store_slots` pool are superseded (LSQ_Block_Spec.md §1.2/§7). Same multi-issue pattern as `pending_exec_load`. |

### Sub-Block Instances

| Instance | Type | Description |
|----------|------|-------------|
| `s.dtlb_probe` | DTLBProbeCL | DTLB translation + VIPT L1 probe |
| `s.sq_store` | SQStoreCL | SQ entries + forwarding CAM + store buffer |
| `s.lq_core` | LQCoreCL | LQ entries + violation detector |
| `s.store_set` | StoreSetCL | StoreSet predictor (SSIT/LFST/storeList/clear-counter) |

> **ADR 0020 update (2026-07-06):** `s.store_set` (StoreSetCL) is a **NEW 4th sub-block** added by ADR 0020 decision 2. It is LSQ-private (no external consumers). The prior 3-component decomposition (DTLBProbeCL/SQStoreCL/LQCoreCL) is superseded by the 4-component decomposition — see "LSQ 4-component decomposition" in CONTEXT.md (LSQ Round 8) and LSQ_Block_Spec.md §1.11. Full sub-block spec: [StoreSetCL_SubBlock_Spec.md](StoreSetCL_SubBlock_Spec.md).

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — Decision 2 (StoreSetCL confirmed as 4th sub-block, MDU deleted):** StoreSetCL is confirmed as the 4th LSQ sub-block instantiated in the parent (gap C2). The old `mem_dep_unit_cl.py` is deleted entirely — `store_set_cl.py` is a NEW file containing ONLY the SSIT/LFST/storeList/clear-counter predictor logic. StoreSetCL is LSQ-private (no external consumers), queried at dispatch-time `insert_load`/`insert_store` via combinational `check_inst(pc) → (valid, producer_seqnum)`, trained directly by LQCoreCL on violation, squashed internally on LSQ squash. See "StoreSetCL (4th LSQ sub-block)" in CONTEXT.md (LSQ Round 10).

### Cross-Component Wiring

| Connection | Direction | Purpose |
|------------|-----------|---------|
| `lq_core.forward_query //= sq_store.forward_query` | LQ → SQ | Load queries store forwarding |
| `sq_store.violation_check //= lq_core.violation_check` | SQ → LQ | Store triggers violation scan |
| `sq_store.oldest_unscanned_update //= lq_core.oldest_unscanned_update` | SQ → LQ | **Design B (2026-09-26, ADR 0042):** SQStoreCL pushes the per-thread `sq_oldest_unscanned` allocation index on change; LQCoreCL latches it and the pop gate derives the commit hold from it. Replaces the retired `clear_youngest_pointer` broadcast. |
| `dtlb_probe.translate_result //= translate_result` | DTLB → Parent | Translation completion to parent |
| `store_set.check_inst //= parent.storeset_query` | Parent → StoreSet | Dispatch-time StoreSet prediction (called from `insert_load`/`insert_store`, §1.16). Combinational SSIT+LFST lookup returning `(valid, producer_seqnum)`. |
| `lq_core.storeset_violation //= store_set.violation` | LQ → StoreSet | LQCoreCL trains StoreSet on violation detection (ADR 0017 — direct LSQ→predictor training; the prior `mdu_violation` port is renamed/repurposed as `storeset_violation` internal to the LSQ). Called with `(store_pc, load_pc)`. |
| `store_set.squash //= parent.storeset_squash` | Parent → StoreSet | On LSQ squash, parent calls `squash(squashed_num, tid)` to invalidate LFST entries for squashed stores. |
| `lq_core.translate_req //= dtlb_probe.translate_req` | LQ → DTLB | **NEW (ADR 0021 C3):** LQCoreCL re-translation CallerIfcCL for stale entries. Sub-block's `@update_once` scans for `has_stale_translation=1` entries and calls `translate_req(tag, vaddr, tid)` with the entry's stored `vaddr`. Wired directly to `dtlb_probe.translate_req` (bypasses parent). |
| `sq_store.translate_req //= dtlb_probe.translate_req` | SQ → DTLB | **NEW (ADR 0021 C3):** SQStoreCL re-translation CallerIfcCL for stale entries. Same pattern as `lq_core.translate_req` above. |
| `parent → lq_core.tlbi_inv(tid)` / `sq_store.tlbi_inv(tid)` | Parent → LQ/SQ | **NEW (ADR 0021 C3):** Parent forwards `tlbi_inv(tid)` to both sub-blocks via `up_once_tlbi_forward` (§3.6). Sub-blocks own `has_stale_translation` flag + stale-scan + re-translation. |
| `parent → lq_core.snoop_inv(addr, is_resp)` | Parent → LQ | **NEW (ADR 0021 C4):** Parent forwards `snoop_inv(addr, is_resp)` to LQCoreCL only via `up_once_snoop_forward` (§3.8). LQCoreCL handles ReExec internally (NO DTLB re-trigger). SQStoreCL is NOT snooped. |
| `parent → lq_core.dcache_resp` / `sq_store.dcache_resp` | Parent → LQ/SQ | **NEW (ADR 0021 C10):** Parent routes `dcache_resp(tag, data, fault)` by tag via `up_once_dcache_resp_route` (§3.9). frag1 split responses (`tag >= lq_size + sq_size`) routed to the sub-block owning the split entry. |

> **ADR 0020 update (2026-07-06):** the last 3 wiring rows above (`store_set.check_inst`, `lq_core.storeset_violation`, `store_set.squash`) are **NEW** wiring added by ADR 0020. StoreSetCL is queried at `insert_load`/`insert_store` (combinational `check_inst(pc)`), trained by LQCoreCL on violation (ADR 0017, direct — no IQ→MemDepUnit hop), and squashed internally on LSQ squash. The bidirectional `forward_query`/`violation_check` between SQStoreCL and LQCoreCL is unchanged (ADR 0020 "Preserved").

> **ADR 0021 update (2026-07-06):** the 5 wiring rows above (`lq_core.translate_req`, `sq_store.translate_req`, `parent → lq_core/sq_store.tlbi_inv`, `parent → lq_core.snoop_inv`, `parent → lq_core/sq_store.dcache_resp`) are **NEW** wiring added by ADR 0021. Per ADR 0021 decision 4 ("Sub-block drives re-translation"), each sub-block gets its own `translate_req` CallerIfcCL for re-translation (TLBI stale), wired directly to `dtlb_probe.translate_req`. The parent keeps `parent_translate_req` for **initial** translation only (called from `execute_load`/`execute_store`, §3.1/§3.2) — this avoids re-translation going through the parent's `up_process` and keeps the sub-block's stale-entry lifecycle self-contained. The parent's role for TLBI/snoop/dcache_resp is purely forwarding/routing (no LQ/SQ array access).

> **Revision (2026-09-30, LSQ refactor — shared DTLB + D-Cache port wiring):** the DTLB is a **three-way shared** resource — (1) LQ demand translation (initial via `parent_translate_req`, re-translation via `lq_core.translate_req`), (2) SQ demand/re-translation (`sq_store.translate_req`), (3) TLBI-eager re-translation scans in both sub-blocks. Service width = `min(DTLBPorts, count)/cycle`: `DTLBPorts` is a TRUE service width (not a buffer-depth knob) with upper bound `LoadPorts + storeAddrPorts` = 5, and requires ≥ `DTLBPorts` multi-slot `translate_result` slots (LSQ_Block_Spec.md §1.6/§7). D-Cache ports: `dcache_load_pa_req` issues at **`DcacheReadPorts`** (= 3) per cycle; `dcache_store_pa_req` at **`DcacheWritePorts`** (= 1, independent parameter, TSO budget); responses buffer in the `ResponseBufferDepth`-deep FIFO (§1.18). The legacy `LoadPorts=4`/`StorePorts=2` defaults and all `SquashWidth`/`IssueWidth_Mem` references are superseded — see LSQ_Block_Spec.md §1.5/§7.

---

## 3. Functionalities

### 3.1 `execute_load(seqnum, vaddr, size, tid)` — Load Issue

1. Allocate LQ slot: `tag = state_lq_alloc`
2. Insert into LQ: `parent_lq_insert(seqnum, size, sq_head=state_sq_alloc)`
3. Request DTLB translation: `parent_translate_req(tag, vaddr, tid, is_load=True)`
4. Advance LQ alloc pointer

> **ADR 0021 update (2026-07-06):** `parent_translate_req` is for **initial translation only** (when the VA is first issued to the LSQ at execute time). Sub-blocks have their own `translate_req` CallerIfcCL for **re-translation** (TLBI stale entries, ADR 0021 C3), wired directly to `dtlb_probe.translate_req` (§2 Cross-Component Wiring). This avoids re-translation going through the parent's `up_process` and keeps the sub-block's stale-entry lifecycle self-contained.

### 3.2 `execute_store(seqnum, vaddr, size, data, tid)` — Store Issue

1. Allocate SQ slot: `tag = state_sq_alloc`
2. Insert into SQ: `parent_sq_insert(seqnum, size, sq_head=0)`
3. Request DTLB translation: `parent_translate_req(tag, vaddr, tid, is_load=False)`
4. Advance SQ alloc pointer

### 3.3 `translate_result(tag, paddr, fault, l1_hit, l1_data)` — DTLB Completion

1. If `tag < LQSize`: call `parent_lq_set_phys_addr(tag, paddr)` (load)
2. Else: call `parent_sq_set_phys_addr(tag - LQSize, paddr)` (store)
3. If `fault != 0`: handle translation fault

### 3.4 `ic_squash(squashed_num, tid)` — Squash

1. Walk LQ tail→head: mark entries with `seqnum > squashed_num` as invalid
2. Walk SQ tail→head (**walk-all — not width-limited; `SquashWidth` removed**, LSQ_Block_Spec.md §3.8): mark entries with `seqnum > squashed_num` invalid; clear `canWB` AND `sc_released` on every squashed entry (a squashed store must never write memory); post-walk chkassert **squash ∩ (canWB ∪ sc_released) = ∅**.
3. Clear LR/SC reservation
4. Assert `squash_complete` for one cycle

### 3.5 `ic_drain(tid)` — Drain

1. Set `state_draining = True`
2. Stop accepting new `execute_load`/`execute_store`
3. When all LQ/SQ entries empty: set `state_drain_done = True`

### 3.6 `tlbi_inv(tid)` — TLBI Invalidate (forward via `up_once_tlbi_forward`)

> **ADR 0021 update (2026-07-06) — C3 (TLBI):** the parent does NOT scan LQ/SQ entries directly. Per ADR 0021 decision 3 ("Sub-block owned"), the parent's role is purely forwarding — it forwards `tlbi_inv(tid)` to **both** sub-blocks. Sub-blocks own the `has_stale_translation` flag, stale-scan logic, and eager re-translation (decision 2 — actively scan each cycle, not lazy/on-next-access). The stale flag is cleared only after the D-Cache response arrives (full re-execution: DTLB → D-Cache → clear), matching gem5's `_hasStaleTranslation = false` in `recvTimingResp` ([lsq.cc:1174](file:///home/cp/gem5/src/cpu/o3/lsq.cc#L1174)).

**Trigger:** `tlbi_inv(tid)` CalleeIfcCL from TLBI controller (§1.6); buffers to `pending_tlbi_inv[tid]`.

**Pseudo-code:**
```
# Layer 1 — CalleeIfcCL method (buffers only)
def tlbi_inv(tid):
    pending_tlbi_inv[tid] = tid

# Layer 2-4 — @update_once (forward to both sub-blocks)
def up_once_tlbi_forward():
    for tid in range(num_threads):
        if pending_tlbi_inv[tid] is not None:
            lq_core.tlbi_inv(tid)        # CalleeIfcCL → LQCoreCL
            sq_store.tlbi_inv(tid)       # CalleeIfcCL → SQStoreCL
            pending_tlbi_inv[tid] = None
```

**Sub-block behavior (LQCoreCL/SQStoreCL):** each sub-block's `@update_ff` sets `has_stale_translation=1` on entries for `tid` where `eff_addr_valid=1 && !completed=1` (stale filter — ADR 0021 decision 5). Each sub-block's `@update_once` scans for stale entries and calls `translate_req(tag, vaddr, tid)` (wired directly to `dtlb_probe.translate_req`, §2 Cross-Component Wiring) for eager re-translation. The stale flag is cleared only after the D-Cache response arrives.

> **Prerequisite (ADR 0021):** LQ/SQ entries must store `vaddr` (currently missing — `vaddr` was only used at execute time, not persisted). Re-translation requires the original `vaddr` to re-issue DTLB. See LSQ_Block_Spec.md §2.1/§2.2.

### 3.7 `up_once_tlbi_sync_aggregate` — TLBI Sync Barrier Aggregation

> **ADR 0021 update (2026-07-06) — C3 (TLBI):** the parent aggregates `tlbi_sync_comp` from both sub-blocks per ADR 0021 decision 6. It polls each sub-block's `has_stale(tid)` method (combinational query) and asserts `tlbi_sync_comp(tid)` when both report False — i.e., no stale entries remain for `tid` (all re-translated and D-Cache-responded, or invalidated by squash). Until then, the TLBI controller holds the TLBI operation pending.

**Pseudo-code:**
```
# Layer 2-4 — @update_once (aggregate + assert CallerIfcCL)
def up_once_tlbi_sync_aggregate():
    for tid in range(num_threads):
        if not lq_core.has_stale(tid) and not sq_store.has_stale(tid):
            tlbi_sync_comp(tid)         # CallerIfcCL → TLBI controller
```

**`has_stale(tid)` method (sub-block):** combinational query returning True if any entry for `tid` has `has_stale_translation=1`. Polled by the parent each cycle.

### 3.8 `snoop_inv(addr, is_resp)` — Snoop Forward (via `up_once_snoop_forward`)

> **ADR 0021 update (2026-07-06) — C4 (Snoop ReExec):** the parent forwards `snoop_inv(addr, is_resp)` to **`lq_core.snoop_inv(addr, is_resp)` only**. LQCoreCL handles ReExec internally per ADR 0021 C4 decisions: clear `completed`, re-issue `dcache_load_pa_req` with the **existing** PA (NO DTLB re-trigger — snoop invalidates the cache line, not the translation; exception: DVM/TLBI operations that invalidate translations DO require DTLB re-trigger — that's C3, not normal snoop). Under TSO: force-squash all younger same-tid loads (clear `completed`, re-issue D-Cache). LL/SC: clear `state_reservation_valid[tid]` on `is_lr` match. Committed loads are NOT scanned (already popped from LQ by `commit_loads` — ADR 0021 C4 decision 3). SQStoreCL is NOT snooped (stores write back only at commit). `is_resp` is informational only (ADR 0021 C4 decision 6). See LSQ_Block_Spec.md §1.7.

**Trigger:** `snoop_inv(addr, is_resp)` CalleeIfcCL from D-Cache (§1.19); buffers to `pending_snoop`.

**Pseudo-code:**
```
# Layer 1 — CalleeIfcCL method (buffers only)
def snoop_inv(addr, is_resp):
    pending_snoop = (addr, is_resp)

# Layer 2-4 — @update_once (forward to LQCoreCL only)
def up_once_snoop_forward():
    if pending_snoop is not None:
        (addr, is_resp) = pending_snoop
        lq_core.snoop_inv(addr, is_resp)   # CalleeIfcCL → LQCoreCL
        snoop_resp()                        # CallerIfcCL → D-Cache (same cycle)
        pending_snoop = None
```

**Sub-block behavior (LQCoreCL):** scans in-flight LQ entries (combinational) against the cache-block-aligned address. On match: clear `completed`, re-issue D-Cache with existing PA, set `possible_load_violation`. Under TSO: `force_squash=True` for the rest of the iteration — all younger same-tid loads get ReExec'd. LL/SC: clear `state_reservation_valid[tid]` on `is_lr` match.

### 3.9 `up_once_dcache_resp_route` — D-Cache Response Routing

> **ADR 0021 update (2026-07-06) — C10 (Split/Unaligned):** the parent routes `dcache_resp(tag, data, fault)` to the correct sub-block based on the tag. Per ADR 0021 decision 4, the D-Cache response tag **reuses the DTLB tag scheme**: frag0 tag = `lq_idx` (loads) or `sq_idx + lq_size` (stores); frag1 tag = `lq_idx + (lq_size + sq_size)` (loads) or `sq_idx + lq_size + (lq_size + sq_size)` (stores). The parent checks `tag >= (lq_size + sq_size)` to identify frag1 (split/unaligned) responses and routes accordingly. Sub-blocks handle response merging — `completed=True` is set only when BOTH frag0 and frag1 responses are received; data merged as `frag0_data | (frag1_data << (frag0_size * 8))` (ADR 0021 decision 5). See LSQ_Block_Spec.md §1.5 and §3.3.

**Trigger:** `dcache_resp(tag, data, fault)` CalleeIfcCL from D-Cache (§1.18); buffers to `pending_dcache_resp`.

**Pseudo-code:**
```
# Layer 1 — CalleeIfcCL method (buffers only)
def dcache_resp(tag, data, fault):
    pending_dcache_resp.push((tag, data, fault))

# Layer 2-4 — @update_once (route by tag)
def up_once_dcache_resp_route():
    for (tag, data, fault) in pending_dcache_resp.drain():
        if tag >= (lq_size + sq_size):
            # frag1 split response — strip frag1 offset to recover base tag
            base_tag = tag - (lq_size + sq_size)
        else:
            # frag0 (normal or frag0 of split)
            base_tag = tag

        if base_tag < lq_size:
            # Load response → LQCoreCL
            lq_core.dcache_resp(tag, data, fault)   # pass original tag (sub-block
                                                    # uses frag1 bit for merge logic)
        else:
            # Store response → SQStoreCL
            sq_store.dcache_resp(tag, data, fault)
```

**Sub-block behavior (LQCoreCL/SQStoreCL):** for split accesses, the sub-block tracks `frag0_valid`/`frag1_valid`/`frag0_data`/`frag1_data`/`frag0_fault`/`frag1_fault` on the entry's `split` field (LSQ_Block_Spec.md §2.1/§2.2). When both fragments received: merge data, set `completed=True`, send `execute_resp`. Partial fault: if either fragment faulted, report the fault (frag0_fault has priority — lower address).

### 3.10 Status Computation

- `state_drain_done`: all LQ/SQ entries empty AND no stores in flight
- `state_free_lq_entries`: `LQSize - state_lq_count`
- `state_free_sq_entries`: `SQSize - state_sq_count`
- `state_has_stores_to_wb`: any SQ entry with `canWB=True` and `committed=False`

---

## 4. Timing

| Operation | Latency |
|-----------|---------|
| `execute_load` | 1 cycle (dispatch + DTLB req) |
| `execute_store` | 1 cycle (dispatch + DTLB req) |
| `translate_result` | 1 cycle (DTLB response → set_phys_addr) |
| `ic_squash` | 1 cycle (walk-all — `SquashWidth` removed, LSQ_Block_Spec.md §3.8) |
| `ic_drain` | Variable (until all entries drained) |
| `tlbi_inv` → `up_once_tlbi_forward` | 1 cycle (buffer) + 1 cycle (forward to both sub-blocks) — ADR 0021 C3 |
| `up_once_tlbi_sync_aggregate` | 1 cycle (poll `has_stale` on both sub-blocks, assert `tlbi_sync_comp`) — ADR 0021 C3 |
| `snoop_inv` → `up_once_snoop_forward` | 1 cycle (buffer) + 0 cycles (forward combinational, `snoop_resp` same cycle) — ADR 0021 C4 |
| `dcache_resp` → `up_once_dcache_resp_route` | 1 cycle (buffer) + 1 cycle (route by tag to sub-block) — ADR 0021 C10 |

---

## 5. Simplifications (TODO)

> **ADR 0020 update (2026-07-06):** the simplifications below are **superseded** where noted — these areas are now in-scope per the ADR 0020 hard constraints. The original notes are retained for history.
>
> - **"Single-thread (MaxThreads=1)" — SUPERSEDED.** Multi-thread support is now in-scope per the ADR 0020 hard constraints (the LSQ must support `MaxThreads` threads with per-thread LQ/SQ, barrier SN sets, and squash boundaries). The `tid` argument on `insert_load`/`insert_store`/`commit_loads`/`nonSpecInstReady`/`fence_complete`/`ic_squash`/`ic_drain` (§1.16/§1.17/§1.3/§1.4/§1.5) reflects this.
> - **"No store-set training forwarding to MemDepUnit" — SUPERSEDED.** ADR 0020 adds StoreSetCL as a 4th LSQ sub-block (§2 Sub-Block Instances); StoreSet training is now direct LSQ→StoreSetCL (ADR 0017), with no MemDepUnit hop and no forwarding to an external MDU.
> - **Split/unaligned, SC, barrier, TLBI — IN SCOPE.** These are now in-scope per the hard constraints (split/unaligned per ADR 0005, SC/AMO per LSQ_Block_Spec.md §3.9, FENCE barrier per §1.13/§3.12, TLBI per ADR 0013/§1.6). Any prior "skip" notes for these features (present in the SQStoreCL/LQCoreCL sub-block specs) are likewise superseded.
> - The remaining notes ("No per-thread LQ/SQ partitioning", "No per-port arrays") remain as TODO simplifications.

> **ADR 0021 update (2026-07-06):** the three CRITICAL gaps resolved by ADR 0021 are now fully specified in this sub-block spec:
> - **C3 (TLBI)** — `tlbi_inv(tid)` CalleeIfcCL (§1.6) + `up_once_tlbi_forward` (§3.6) + `up_once_tlbi_sync_aggregate` (§3.7) + `tlbi_sync_comp` CallerIfcCL aggregation (§1.15). Full-flush, eager re-translation, sub-block owned.
> - **C4 (Snoop ReExec)** — `snoop_inv(addr, is_resp)` CalleeIfcCL (§1.19) + `up_once_snoop_forward` (§3.8). LQCoreCL handles ReExec internally (NO DTLB re-trigger, TSO force-squash, LL/SC clear).
> - **C10 (Split/Unaligned)** — `dcache_resp(tag, data, fault)` CalleeIfcCL (§1.18) + `up_once_dcache_resp_route` (§3.9). Frag1 routing via `tag >= (lq_size + sq_size)`, response merging in sub-blocks.
>
> The prior "Split/unaligned, SC, barrier, TLBI — IN SCOPE" note above is now **fully resolved** — the parent-side wiring, forwarding, and routing logic is defined here; the sub-block-side handling (stale scan, ReExec, response merging) is defined in [LQCoreCL_SubBlock_Spec.md](LQCoreCL_SubBlock_Spec.md) and [SQStoreCL_SubBlock_Spec.md](SQStoreCL_SubBlock_Spec.md) per ADR 0021.

- Single-thread (MaxThreads=1)
- No per-thread LQ/SQ partitioning
- No store-set training forwarding to MemDepUnit
- No per-port arrays (LoadPorts/StorePorts — single-entry pending)
