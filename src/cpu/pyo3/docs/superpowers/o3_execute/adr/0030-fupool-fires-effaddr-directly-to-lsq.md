# ADR 0030: FUPool Fires eff_addr Directly to LSQ

## Status

Accepted (grilling session 2026-07-12)

## Context

The IEW parent block's STA/LDA -> LSQ execute path is broken. After FUPool's
Mem-cluster AddressCalcFU computes `eff_addr` for STA (store address) and LDA
(load address) micro-ops (per ADR 0027), the result flows to `fu_complete` ->
WriteBack. But nobody calls `LSQ.execute_load(lq_idx, vaddr, tid, ...)` or
`LSQ.execute_store_addr(sq_idx, vaddr, tid, ...)`.

The existing `TestE2ELoadMemoryPath` / `TestE2EStoreMemoryPath` tests work
around this by injecting `dut.lsq.execute_load(...)` directly (gray-box),
which disqualifies them from the pure E2E tier.

Three intercept points were considered:

1. **WriteBack G5 callback** - Add `cfg_lsq_execute_handler` to WriteBack
   (like existing `cfg_wb_mispredict_handler`). WriteBack calls it when
   processing a Mem-cluster completion with eff_addr.
2. **FUPool second CallerIfcCL** (chosen) - FUPool fires a second
   CallerIfcCL alongside `fu_complete` for Mem-cluster completions.
3. **IEWCL @update_once spy** - Parent spies on WriteBack's fu_complete
   processing.

## Decision

**FUPool fires eff_addr DIRECTLY to LSQ via TWO new CallerIfcCLs.**

The eff_addr is produced by FUPool, so it should go directly to LSQ - NOT
routed through WriteBack. WriteBack's job is PhysRegFile writes + ROB/IQ
signaling, not LSQ execute triggering.

### New CallerIfcCLs on FUPool

- `fu_complete_lsq_load` - fires for LDA micro-ops, wired to
  `lsq.execute_load`. Signature matches `execute_load`:
  `(lq_idx, vaddr, tid, inst_list_idx, squashed, predicated)`.
- `fu_complete_lsq_store` - fires for STA micro-ops, wired to
  `lsq.execute_store_addr`. Signature matches `execute_store_addr`:
  `(sq_idx, vaddr, tid, inst_list_idx, squashed)`.

Both fire ALONGSIDE the existing `fu_complete` (which still goes to
WriteBack for PhysRegFile write + ROB update). FUPool checks `uop_type` on
the FUOperandReq and only fires the appropriate LSQ CallerIfcCL for
Mem-cluster STA/LDA completions.

### Data plumbing additions

- `FUOperandReq` gains: `uop_type: MemUopType | None`, `lq_idx: int = -1`,
  `sq_idx: int = -1`. ReadOperandMem sets them from `IQIssueReq`.
- `FUCompleteBundle` gains: `uop_type`, `lq_idx`, `sq_idx`. FUPool copies
  them from FUOperandReq to FUCompleteBundle at compute-latch time.

### Why two CallerIfcCLs (not one unified)

LSQ has two separate CalleeIfcCLs with different signatures:
`execute_load(lq_idx, vaddr, tid, inst_list_idx, squashed, predicated)` and
`execute_store_addr(sq_idx, vaddr, tid, inst_list_idx, squashed)`. A single
FUPool CallerIfcCL can't `//=` to both. Two CallerIfcCLs allow direct `//=`
wiring in IEWCL without a dispatcher. The alternative (one unified
CallerIfcCL + new LSQ `execute_mem` CalleeIfcCL that dispatches internally)
was rejected to avoid adding a new LSQ CalleeIfcCL.

### Why NOT G5 callables (like STD path)

The STD path uses G5 (`cfg_lsq_execute_store_data` plain callable). G5 is
less type-safe than CallerIfcCL and doesn't support `rdy()` backpressure.
Since STA/LDA go through the FUPool pipeline (unlike STD which bypasses
FUPool), using CallerIfcCL is consistent with the existing `fu_complete`
pattern and allows LSQ `rdy()` to backpressure FUPool if needed.

## Consequences

- FUPool fires 3 CallerIfcCLs on Mem-cluster STA/LDA completion:
  `fu_complete` (to WriteBack), `fu_complete_lsq_load` OR
  `fu_complete_lsq_store` (to LSQ).
- IEWCL adds 2 `//=` lines:
  `s.fu_pool.fu_complete_lsq_load //= s.lsq.execute_load` and
  `s.fu_pool.fu_complete_lsq_store //= s.lsq.execute_store_addr`.
- The existing gray-box `TestE2ELoadMemoryPath` / `TestE2EStoreMemoryPath`
  tests can be refactored to pure E2E (drive via `rename_to_iew`, no
  `dut.lsq.execute_load(...)` injection).
- `FUOperandReq` and `FUCompleteBundle` gain 3 new fields each.
- ADR 0027's statement "eff_addr -> WriteBack -> LSQ" is SUPERSEDED -
  eff_addr now goes FUPool -> LSQ directly.

## Rationale

1. **Architectural cleanliness**: WriteBack is a sink for completions
   (PhysRegFile + ROB + IQ wakeup), not a router for eff_addr. Routing
   eff_addr through WriteBack couples WriteBack to LSQ execute timing.
2. **Direct path matches dataflow**: eff_addr is produced by FUPool's
   AddressCalcFU. The natural consumer is LSQ. Direct FUPool->LSQ wiring
   is the shortest path.
3. **CallerIfcCL over G5**: Since STA/LDA go through the FUPool pipeline,
   using CallerIfcCL (like `fu_complete`) is more consistent than G5
   callables (which are used for STD's bypass path).
4. **Two CallerIfcCLs over one unified**: Avoids adding a new LSQ
   CalleeIfcCL (`execute_mem`) and a dispatcher. Direct `//=` wiring is
   cleaner.
