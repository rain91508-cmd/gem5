# ADR 0027: STA/STD Store Address-Data Decomposition

## Status
Accepted (grilling session 2026-07-08)

## Context
Stores in gem5's O3 CPU are treated as single instructions: the base address register and store data register must both be ready before the store issues. The `execute_store` interface delivers `vaddr` + `data` to the LSQ simultaneously. This creates a forwarding bottleneck: if the store's data source register has a long-latency producer (e.g., FPU divide), the store's physical address cannot enter the LSQ's forwarding CAM until the data is also ready, stalling all younger loads to the same address.

High-performance O3 designs decompose stores into two micro-ops:
- **STA (Store Address):** computes the effective address via AddressCalcFU
- **STD (Store Data):** delivers the store data to the LSQ

These occupy separate IQ entries and can issue independently.

## Decision
Implement STA/STD decomposition gated by a `SplitStoreMicroOps` parameter (default: `False`, preserving current single-entry behavior). When enabled:

**Decode/Dispatch:**
- Each store instruction is decomposed at decode time into STA + STD micro-ops
- STA carries: base register source, `op_class = MemWrite`, `is_store_addr = True`
- STD carries: data source register, `op_class = MemWrite`, `is_store_data = True`
- Both share the same `seqNum` (same original instruction), distinguished by a `store_uop` field: `{ADDR, DATA}`
- Dispatch allocates one SQ entry for the pair (at STA insert time); STD reuses the same `sq_idx`

**IQ (Round 8 impact):**
- STA and STD occupy separate IQ entries in MemIQ
- STA's dependency: only base address register → can issue as soon as base reg is ready
- STD's dependency: only store data register → can issue independently
- Age tracking: STA must appear older than STD in the IQ (issue STA first when both ready), but STD can issue first if its data reg is ready before the base reg
- `fu_or_lsq_done_idx` fires twice (once per micro-op) — both release their instList entries

**ReadOperand:**
- STA: reads base register → hands off to AddressCalcFU (FUPool Mem cluster) via `fu_operand_mem`
- STD: reads data register → hands off to LSQ via `lsq_execute_req` (bypasses FUPool)

**FUPool Mem cluster (AddressCalcFU):**
- STA enters AddressCalcFU → computes `eff_addr` → `fu_complete` (with `eff_addr` field) → WriteBack → LSQ
- LSQ receives `eff_addr` on the normal `fu_complete` path from WriteBack

**LSQ impact (refined 2026-07-09 after grilling):**

**New CalleeIfcCL interfaces:**
- `execute_store_addr(sq_idx, vaddr, tid, inst_list_idx=0)` — from WriteBack (via FUPool AddressCalcFU completion). Sets `vaddr` on entry, triggers DTLB translation.
- `execute_store_data(sq_idx, data, tid, inst_list_idx=0)` — from ReadOperand (bypasses FUPool). Sets `store_data` on entry.
- `execute_store(sq_idx, vaddr, data, tid, ...)` — **kept for backward compat** (gated by `SplitStoreMicroOps=False`). When `SplitStoreMicroOps=True`, the split interfaces are canonical.
- **Dispatch unchanged:** `insert_store(seqnum, tid, pc, ...)` allocates SQ entry at STA dispatch time. STD reuses the same `sq_idx` (carried from decode).

**SQ entry FSM (SplitStoreMicroOps=True):**
```
idle → waiting_addr (STA: vaddr set, DTLB pending)
     → translated   (PA available, DTLB complete)
     → waiting_data (violation scan done, waiting for STD data)
     → executed     (STD: data arrives, dependents_broadcast + store_executed fire)
     → committed (same as current, via commit_stores → canWB → writeback)
```
- `waiting_addr`: entry allocated, waiting for STA to deliver vaddr + trigger DTLB
- `waiting_data`: PA valid, violation scan complete, **forwarding CAM sees entry for dynamic dependency registration** (see below), but data NOT yet present → no data forwarding yet

**FSM transition details:**

| Transition | Trigger | Actions |
|-----------|---------|---------|
| idle → waiting_addr | execute_store_addr (STA) | set vaddr, trigger DTLB translate_req |
| waiting_addr → translated | DTLB translate_result | set phys_addr, eff_addr_valid=True |
| translated → waiting_data | up_once_store_translated | **violation scan fires** (PA-based, same as current) |
| waiting_data → executed | execute_store_data (STD) or pending data already present | set store_data, **dependents_broadcast + store_executed fire** |

**Why violation at PA-available but dependents at data-available:**
- Violation scan: memory-ordering check requires only PA — overlapping younger load is a violation regardless of data readiness.
- Dependents broadcast: dependent loads MUST wait for actual store data to be in the SQ buffer before forwarding. Un-stalling a load before data arrives would cause it to either read stale D-Cache data (silent corruption) or get forwarded `data=0`.
- Store_executed → issue_store (StoreSet LFST population): same reasoning — LFST should reflect that a real store completed, not just PA.

**Forwarding CAM + dynamic dependency (grilling decision 2026-07-09):**
When a load's `forward_query` matches a `waiting_data` store (PA matches, data not ready):
1. The CAM does NOT skip the entry silently (that would cause a missed dependency and silent memory corruption).
2. Instead, it **registers a dynamic dependency**: sets `entry.dependents[lq_idx]=True`, load's `pending_producers += 1`, load enters `stalled` FSM.
3. This uses the **exact same C3 dependents/broadcast infrastructure** as StoreSet-predicted dependencies — just at execute time instead of dispatch time.
4. When STD later delivers data → fsm='executed' → `dependents_broadcast` fires → load un-stalls → re-runs `forward_query` → finds data → forwarded.
5. Complementar
y with StoreSet: StoreSet sets dependents at dispatch (speculative), `waiting_data` CAM match sets dependents at execute (dynamic/guaranteed). Both share the same `pending_producers` counter — a load may stall on 2 pending_producers (one speculative, one dynamic), and un-stalls only when both clear.

**STD-before-STA handling:**
If `execute_store_data` arrives before STA: the `store_data` field is written to the entry but no FSM transition occurs. When STA later arrives and PA becomes available, the entry transitions from `waiting_addr` through `translated` to `waiting_data`, sees `store_data != 0`, and immediately transitions to `executed`. No data loss, no extra cycles.

**Pending buffer design:**
`pending_exec_store_slots` entries gain a `store_uop` field: `{None (FULL), 'ADDR', 'DATA'}`. The `up_process` handler checks this field to determine which fields to process. Backward compat: when `store_uop` is None, the full {vaddr, data} path runs (identical to pre-ADR 0027 behavior).

**WriteBack:**
- No change. `fu_complete` from AddressCalcFU carries `eff_addr` → WriteBack forwards to LSQ (existing `eff_addr` field on FUCompleteBundle per FUPool spec §1.2). STD path uses `direct_complete` (bypassing FUPool).

## Rationale
1. **Critical-path forwarding:** STA arriving early allows the LSQ's forwarding CAM to match against younger loads before the store data is available. The load stalls on `data_valid` (short stall via existing `stalled` mechanism) instead of blocking on the store's entire issue pipeline.
2. **Independent scheduling:** STA and STD can issue independently — if the base reg is ready before data, the address flows to LSQ early. If data is ready first, STD buffers data on the SQ entry; STA later triggers the PA path and the entry reaches executed immediately (data already present).
3. **Opt-in gating:** `SplitStoreMicroOps=False` preserves current single-entry behavior for minimal IQ pressure. Enables incrementally.
4. **Dynamic dependency vs forward-skip (grilling 2026-07-09):** Skipping `waiting_data` stores in the forward CAM would cause the load to read stale D-Cache data — a silent memory corruption. Registering a dynamic dependency at execute time (using the same `pending_producers`/`dependents`/`broadcast` as C3) ensures correctness without new mechanisms. This is complementary to StoreSet: speculative dependencies at dispatch, dynamic dependencies at execute.

## Consequences
- **IQ capacity pressure:** When enabled, each store consumes 2 MemIQ entries (default 32 → effectively 16 stores). IQ sizing may need adjustment.
- **Issue bandwidth:** Stores consume 2 issue slots per store when both STA and STD ready in the same cycle.
- **LSQ complexity:** SQ entry FSM gains `waiting_addr` and `waiting_data` sub-states. Forwarding CAM gating changes from `(eff_addr_valid && data_valid)` to `(eff_addr_valid)` with load-side stall on missing data.
- **Decode:** Decomposition at decode time requires micro-op generation infrastructure (currently not in CL model — may be simplified by splitting at the pyisa level).
- **Seqnum:** STA and STD share the same seqnum. IQ's seqnum CAM must handle duplicate seqnums (two entries). `fu_or_lsq_done_idx` fires separately for each.

## Schedule
| # | Task | Round | Dependencies |
|---|------|-------|-------------|
| 1 | ADR 0027 (this doc) | N/A | None |
| 2 | IQ Round 8: STA/STD entry handling, seqnum CAM duplicates | 8 | Round 8 IQ baseline |
| 3 | Decode: micro-op decomposition infrastructure | 8a | pyisa decode model |
| 4 | LSQ: `execute_store_addr`/`execute_store_data` split, FSM update | 8b | Round 7 LSQ complete |
| 5 | ReadOperand: route STA→FUPool, STD→LSQ | 8b | Task 3, 4 |
| 6 | FUPool AddressCalcFU: wire eff_addr on fu_complete to LSQ | 8b | Not blocked |
| 7 | Integrate, test | 8c | All above |

## References
- gem5 C++ `OpClass::MemWrite` in `src/cpu/o3/inst_queue.cc` (single-entry store default)
- ARM/Intel STA/STD decomposition: stores split into address-generation and data-delivery micro-ops at decode
- LSQ_Block_Spec.md §1.2 (`execute_store` unified interface → split)
- IQ_Block_Spec.md §2.1 (Mem cluster, MemIQ sizing)
- FUPool_Block_Spec.md §1.2 (`fu_complete_eff_addr` field for AddressCalcFU)
