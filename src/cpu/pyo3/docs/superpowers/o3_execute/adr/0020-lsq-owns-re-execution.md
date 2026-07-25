# ADR 0020: LSQ Owns Memory Instruction Re-Execution

> **Status:** Accepted
> **Date:** 2026-07-06
> **Related:** [CONTEXT.md §LSQ Round 8](../CONTEXT.md), [ADR 0004 (Unified retry — superseded)](0004-unified-memory-retry.md), [ADR 0013 (TLBI controller)](0013-full-tlbi-controller.md), [ADR 0015 (VIPT speculative L1)](0015-vipt-speculative-l1-load.md), [ADR 0017 (Direct LSQ→MDU training)](0017-direct-lsq-mdu-store-set-training.md), [0017-lsq-iq-reschedule-conditions-report.md](0017-lsq-iq-reschedule-conditions-report.md), [ADR 0019 (Separate load/store D-Cache ports)](0019-separate-load-store-dcache-ports.md)
> **Supersedes:** ADR 0004 (Unified retry)

## Context

An independent review of the LSQ implementation found **10 CRITICAL gaps** that collectively render the model non-functional as an integrated component. The most damning finding: the `//=` wiring between LSQ sub-blocks silently fails at runtime because `violation_check` and `translate_result` are called with a single tuple argument while the connected CalleeIfcCL methods expect separate arguments — and the mismatch is hidden by `try/except (TypeError, AttributeError): pass`. Unit tests pass only because they invoke sub-block methods directly, bypassing the `//=` wiring.

Beyond the wiring bug, the review surfaced a deeper architectural problem: the current model inherits gem5's **IQ-in-the-loop** memory replay model, where the LSQ is passive and signals the IQ to re-issue loads via 5 distinct feedback paths (reschedule, replay, retry, block, defer). Research documented in `0017-lsq-iq-reschedule-conditions-report.md` confirmed that gem5's LSQ cannot directly retry a load — it can only tell the IQ to hold (reschedule) or release (replay). This is a C++ artifact of gem5's passive LSQ design, not a hardware requirement.

The user proposed an architectural redesign where the LSQ owns all memory instruction execution state and controls re-execution directly, eliminating the IQ from the re-execution loop. This ADR documents that decision.

## Decision

**The LSQ owns all memory-instruction re-execution state. The IQ is removed from the re-execution loop.**

Five concrete decisions form this redesign:

### 1. Dispatch-time LSQ allocation (spec-compliance fix)

LQ/SQ entries are allocated at **instruction dispatch** via `insert_load`/`insert_store` CalleeIfcCL interfaces (spec §1.1, gem5 `iew.cc:1015`), NOT at execute time. The current CL implementation deviates by skipping dispatch-time insert (conflating dispatch+execute into `execute_load`); this is a spec violation to be fixed. The dispatch-time insert captures PC + seqnum + tid and performs StoreSet prediction. The execute-time `execute_load`/`execute_store` interfaces (spec §1.2) receive the dispatch-allocated `lq_idx`/`sq_idx` echoed back from the DynInst and only trigger DTLB/D-Cache access.

### 2. LSQ 4-component decomposition (supersedes 3-component)

The LSQ is decomposed into 4 PyMTL3 Components:
1. **DTLBProbeCL** — DTLB translation + VIPT speculative L1 probe (unchanged)
2. **SQStoreCL** — SQ entries + forwarding CAM + store buffer + commit-writeback + violation trigger (gains `dependents` bit vector)
3. **LQCoreCL** — LQ entries + D-Cache response + violation detector + forwarding trigger (gains `predicted_producer_seqnum`, `pending_producers`, `stalled`, `stalling_store_seq` fields)
4. **StoreSetCL** — NEW sub-block. StoreSet predictor (SSIT/LFST/storeList/clear-counter), queried at dispatch-time `insert_load`/`insert_store`, trained directly by LQCoreCL on violation (ADR 0017), squashed internally on LSQ squash. LSQ-private (no external consumers).

### 3. Dependent-loads bit vector (replaces MDU's `dependInsts`)

Each SQ entry carries a `dependents` bit vector of width `LQSize` — bit `i` set means LQ entry `i` is predicted to depend on this store. At dispatch-time `insert_load`, if StoreSetCL predicts a producer store, the LSQ sets bit `lq_idx` in the producer's SQ entry's `dependents` vector. When the store's data + PA become valid (SQ FSM reaches `executed` state — ready to forward), SQ broadcasts its `dependents` bit vector; each LQ entry with its bit set clears the bit and decrements its `pending_producers` counter. When `pending_producers` reaches 0, the LQ entry un-stalls and executes.

Replaces MDU's `dependInsts[idx][]` list-of-`{seqnum, slot_idx}` pairs. Advantages: no list management (append/iterate/free), O(1) broadcast (AND-match), natural LQ-indexed addressing. Sizing: `LQSize` bits per SQ entry (e.g., 32 bits × `SQSize=32` = 128 bytes total).

### 4. LSQ-owned non-speculative handling (eliminates MDU non-spec paths)

- **FENCE**: LSQ holds `loadBarrierSNs`/`storeBarrierSNs` CAMs (moved from MDU). FENCE does NOT allocate an LQ/SQ entry. When FENCE reaches commit, Commit sends `fence_complete(seqnum)` to LSQ → LSQ removes from set → younger ops unblock.
- **Atomics / load-acquire / store-release**: SQ entry carries `non_spec=True` flag. LSQ does NOT execute until Commit sends `nonSpecInstReady(seqnum)` (new Commit→LSQ direct CalleeIfcCL, replaces IQ→MDU path).
- **Strictly-ordered loads (MMIO)**: unchanged — LQ entry `strictly_ordered` flag, reschedules until at commit head.

### 5. IQ role narrowed to source-operand readiness

The IQ's role for memory instructions is narrowed to:
1. Source-operand readiness tracking (issue decision via Scoreboard)
2. First-issue trigger via `execute_load`/`execute_store`

Once first-issue happens, the IQ releases the instList entry. The LSQ owns all subsequent re-execution state. The IQ's `mem_deps_ready` scoreboard bit for memory instructions is eliminated (always 1). The 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) are eliminated.

## Alternatives Considered

### Option B: IQ at dispatch (predictor queried by IQ, passed to LSQ at execute)

The IQ queries the StoreSet predictor at insert, passes `predicted_producer_seqnum` in the execute bundle. LSQ stalls based on that. LSQ has NO dispatch-time interface.

**Rejected because:** the LSQ is already allocated at dispatch (per spec §1.1, gem5 `iew.cc:1015`). The dispatch-time insert interface already exists in `interfaces/iew_lsq_ifc.py:112-117` (`lsq_insert_load_valid`/`lsq_insert_load_inst`). Doing prediction at LSQ dispatch-time is natural and avoids passing predictor state through the IQ→LSQ execute bundle. It also keeps the predictor LSQ-private.

### Option C: No prediction (pure violation-driven)

Eliminate SSIT/LFST entirely. LSQ speculatively executes all loads, catches violations, squashes + trains.

**Rejected because:** ~30% more squashes on memory-intensive workloads (per gem5 literature). The predictor exists for a reason — eliminating it would regress performance significantly.

### gem5 C++ model (IQ-in-the-loop)

The LSQ is passive. `executeLoad()` is called by the IQ. The LSQ signals "hold" (reschedule) and "release" (replay) via 5 distinct feedback paths. The IQ holds the instruction in `instList[tid]` until squash.

**Rejected because:** gem5's `instList[tid]` is a C++ artifact (squash-recovery shadow, not HW). In real hardware, IQ entries are freed on issue. The 5 feedback paths add complexity and latency. The LSQ-owns-re-execution model is simpler and matches how real out-of-order processors work (e.g., Intel's LSQ has its own replay state).

## Consequences

### Eliminated
- **MemDepUnit** per-instruction tracking layer: `memDeps`, `dependInsts`, `instsToReplay`, `pendingWakeups`, `iq_wakeup`, `memDepHash`, `instList`, `regsReady` (for memory insts), `stallCounter`, `squashed` (for memory insts)
- **MDU CalleeIfcCL methods**: `insert`, `insertNonSpec`, `insertBarrier`, `regsReady`, `nonSpecInstReady`, `issue`, `completeInst`, `reschedule`, `replay`
- **MDU CallerIfcCL outputs**: `iq_wakeup[]`, `mdu_squash_done`, `mdu_drain_done`, `mdu_insert_full`
- **5 LSQ→IQ feedback paths**: rescheduleMemInst, replayMemInst, retryMemInst, blockMemInst, deferMemInst
- **ADR 0004 (Unified retry)**: superseded — there is no retry feedback to the IQ at all
- **IQ `mem_deps_ready` scoreboard bit** for memory instructions (always 1)

### Added
- **StoreSetCL** sub-block of LSQ (SSIT/LFST/storeList/clear-counter)
- **Dispatch-time** `insert_load`/`insert_store` CalleeIfcCL on LSQParentCL (spec §1.1, already defined in `interfaces/iew_lsq_ifc.py`)
- **SQ entry** `dependents` bit vector (width `LQSize`)
- **LQ entry** fields: `predicted_producer_seqnum`, `pending_producers`, `stalled`, `stalling_store_seq`, `pending_resp`, `resp_data`, `has_stale_translation`, `sqIt`
- **Commit→LSQ** direct CalleeIfcCL: `nonSpecInstReady(seqnum)`, `fence_complete(seqnum)`, `commit_loads(tid, youngest_seqnum)`
- **LSQ→SQStoreCL** internal: `dependents` bit-vector broadcast on store data-ready

### Preserved
- ADR 0003 (Sticky+ack violation handshake) — LSQ→IEWControl `violation_signal` unchanged
- ADR 0013 (TLBI controller) — `tlbi_inv`/`tlbi_sync_comp` paths unchanged
- ADR 0015 (VIPT speculative L1) — DTLBProbeCL unchanged
- ADR 0017 (Direct LSQ→predictor training) — `mdu_violation` port renamed/repurposed as `storeset_violation` internal to LSQ
- ADR 0018 (CBO as store) — unchanged
- ADR 0019 (Separate load/store D-Cache ports) — unchanged
- `forward_query` / `violation_check` bidirectional CalleeIfcCL between SQStoreCL and LQCoreCL — unchanged

### Spec updates required (before implementation)
1. **LSQ_Block_Spec.md** — add §1.1 dispatch-time insert (formalize), add StoreSetCL to decomposition, add dependent-loads bit vector, add LSQ-owned non-speculative handling
2. **LSQParentCL_SubBlock_Spec.md** — add `insert_load`/`insert_store` CalleeIfcCL, add `nonSpecInstReady`/`fence_complete`/`commit_loads` CalleeIfcCL, add StoreSetCL sub-block wiring
3. **SQStoreCL_SubBlock_Spec.md** — add `dependents` bit vector field, add broadcast on store data-ready
4. **LQCoreCL_SubBlock_Spec.md** — add `predicted_producer_seqnum`/`pending_producers`/`stalled`/`stalling_store_seq` fields, add un-stall logic
5. **StoreSetCL_SubBlock_Spec.md** — NEW spec for the 4th sub-block
6. **IQ_Block_Spec.md** — remove MDU references, remove `mem_deps_ready` for memory insts, remove 5 feedback paths
7. **MemDepUnit_Block_Spec.md** — mark as deprecated/superseded by StoreSetCL
