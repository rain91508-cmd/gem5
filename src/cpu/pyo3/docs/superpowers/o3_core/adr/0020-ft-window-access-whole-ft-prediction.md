# ADR 0020: FT-Structured BTB Access — Window Requests and Whole-FT Prediction

**Status: Superseded by ADR-0047 (2026-09-19).** Originally Proposed
(2026-09-06). Window storage, FT access and whole-FT prediction interfaces
survive inside ADR-0047, re-anchored onto the landed ADR-0023/0042 conventions.

## Context

Today every part of the fetch-target machinery is per-branch: the BAC probes
the BTB once per instruction address (`bac_cl.py::_generate_fetch_targets`, up
to `fetch_target_width/min_inst_size` = 16 probes per FT, breaking at the first
hit), `BPU.predict()` runs once per FT for its single branch, and
`cpred_lookup_req` fuses two unrelated operations — a stateless counter-table
read and a stateful checkpoint allocation — because with one branch per FT the
1:1 fusion was unambiguous.

Three developments break that fusion and motivate this ADR:

1. The **combined-FT** design (ADR-0019) needs all BTB-resident branches of a
   window in one cycle, and needs B member predictions that share one
   checkpoint while the fused interface allocates per call.
2. The **multi-cycle BPU** design (L1/L2 ADR, ADR-0021) needs the same
   interface with allocation deferred to finalization.
3. The **per-instruction MRU wart**: multi-hit scans silently drop all but the
   last MRU update (`BTBCL._pending_mru_update` single slot) — a defect that
   combined FTs would exercise every cycle.

This ADR restructures the L1 BTB storage to be **window-organized**, replaces
the per-instruction scan with **one FT access request**, and restructures
prediction to operate on the **whole FT** — for **all configurations**. The
L2 BTB, deferred allocation, finalize/retry, two-view GHR, and shadow RAS are
**excluded** — they belong to the L1/L2 ADR (ADR-0021), which layers on
this substrate.

## Decision

### 1. Window-organized BTB storage (L1)

- **Entry = one aligned window.** Key = `align(start_pc, FT_SIZE)` (option (b)
  of the L1/L2 grill: aligned key, unaligned FTs — the consumer filters records
  below `start_pc`). `FT_SIZE` is a parameter (default 32).
- **Entry contents**: up to `FT_SIZE / min_inst_size` branch records (offset,
  target-slot reference, type, `is_call/is_return/is_indirect/is_uncond`,
  `inst_size`), plus per-record validity. All BTB-resident branches of the
  window are stored — up to the structural maximum. (Rejected alternative:
  capping stored records below the structural max, XiangShan-style — it would
  permanently route over-dense windows' branches to the decode path.)
- **Per-set shared target-address slots**: `S = FT_SIZE / min_inst_size`
  slots shared by all ways of the set (full coverage — every possible branch
  position is slot-representable, so admission can never hard-fail). Slot
  consumers are branches carrying a **direct target** (predicted-taken-resident
  conds, direct unconds, direct calls). **Returns and indirects ride the
  record metadata only** — their targets come from RAS/iPred at predict time.
- **Admission = evict-to-admit, automatic, no demotion**: an invalid way is the
  preferred victim; otherwise LRU valid ways are evicted until
  `free_slots ≥ needed`, then install. Since `S` covers the structural maximum,
  evict-to-admit always succeeds. The random branch-demotion mechanism is
  dead — it does not exist in any configuration.
- **Set organization**: unchanged set-associativity and LRU list mechanics
  (`BTBCL` `_state_entries`/`_state_lru`), retargeted from per-branch entries
  to per-window entries. `cfg_btb_entries`/`cfg_btb_ways` keep their meanings
  (entries are now windows); tag width is recalibrated for aligned keys.
- **Training path**: each training event (commit walk, corrective squash)
  updates one window entry. The N members of one combined FT live in the same
  entry — same-cycle member trainings **coalesce into a single entry write**
  (or a small pending list; the single `_pending_update` slot must not silently
  drop). Update direction/install gating is unchanged (ADR-0013 §4, observed
  taken).
- **MRU**: one access per FT per cycle → one MRU update per cycle. The single
  pending slot is restored to sufficiency; call-out 1 is resolved structurally.

### 2. FT access interface

```
BTBWindowReq { start_pc, tid }
  → BTBWindowResp { window_base, records[FT_SIZE/min_inst] {valid, offset,
                    target, type, is_call, is_return, is_indirect,
                    is_uncond, inst_size}, count }
```

- **One request per FT per cycle** (`max_ft_per_cycle = 1`). The
  per-instruction probe loop in the BAC is deleted; the response serves the
  whole aligned window and the consumer filters records `< start_pc`.
- `count = 0` → no-branch FT: fall-through, allocate nothing, inherit
  `bb_idx` (ADR-0014/0015 unchanged).
- This interface is **the** BTB access path in all configurations — there is
  no scan fallback and no per-branch request mode.

### 3. Whole-FT prediction interface

```
bpu_predict_ft( BPUPredictFTReq { start_pc, records, tid } )
  → BPUPredictFTResp { taken_mask[records], terminal_idx, bb_idx,
                       pred_target, hist info }
```

- **One call per FT**, replacing per-branch `predict()` in all configurations.
  There is no coexistence flag: a single-member FT is the degenerate list and
  reproduces today's semantics exactly.
- **The fused lookup splits.** Inside `BPredUnitCL`:
  1. **One** `hist_buf.alloc` → shared `bb_idx`; each sub-predictor captures
     ONE checkpoint at that index — the **pre-FT history image** (gshare GHR;
     TAGE GHR + path history; bimodal writes an empty entry per the ADR-0013
     alignment rule). The snapshot is taken before any member's shift.
  2. **B stateless member direction lookups** — implemented as **one batch
     call per sub-predictor** (gshare/TAGE/bimodal take the member list,
     perform B internal table reads, return the direction vector). No
     allocation, no checkpoint writes, no history mutation. All members read
     the identical pre-FT image — the parallel-lookup approximation of
     ADR-0019 §5, enforced by construction.
  3. **One multi-bit GHR shift** — the members' direction bits in program
     order (TAGE path history: one PC bit per member), issued as ordered
     `update_hist_req`s and applied by the existing pending-array mechanism;
     the `M(lookup) < U(up_process)` constraint guarantees the checkpoint
     snapshot precedes the shifts.
  4. **Terminal-only RAS/iPred operations** (leading members are direct conds
     by construction — ADR-0019 §1).
- **Training recomputes; nothing per-member is stored.** At the block-end
  commit the walk trains each member at `hash(pc_i, shared saved image)` —
  gshare trivially; TAGE by re-indexing (the standard TAGE update recomputes
  hit tables/provider/alternate from the saved history); bimodal needs no
  history. The checkpoint payload stays one image regardless of B.
- **Multi-cycle reuse**: the L1/L2 ADR splits this same call into provisional
  (L1 stage, no-alloc, against the lookahead GHR) and finalization (allocate +
  front shift) phases. The interface shape and the batch member lookups are
  identical; only the allocation timing moves.

### 4. Applicability

- **One-cycle configuration**: this ADR is the complete change — window
  storage + window requests + whole-FT prediction, allocation at predict time.
- **Two/multi-cycle configuration**: this ADR is the substrate; the L1/L2 ADR
  adds the L2 BTB, deferred allocation, finalize/retry, two-view GHR, and
  shadow RAS on top of the same interfaces.

### 5. Parameters

| Parameter | Default | Meaning |
|---|---|---|
| `FT_SIZE` | 32 | Aligned window size (configurable) |
| `min_inst_size` | 2 | RVC-aware granularity |
| `S` (slots per set) | `FT_SIZE/min_inst_size` | Full coverage — admission never hard-fails |
| `cfg_btb_entries` / `cfg_btb_ways` | unchanged | Now counted in windows |
| Records per window entry | `FT_SIZE/min_inst_size` | Structural max; over-cap formation handled by the ADR-0019 split rule, never by dropping stored branches |

### 6. Interactions with existing ADRs

- **ADR-0019**: formation semantics (terminal selection, shared anchoring,
  commit walk, named approximations) consume this interface; the no-alloc
  member-lookup mode specified here is the mechanism behind ADR-0019's
  shared-row contract.
- **ADR-0013 (revised)**: BTB-invisible branches shift nothing — unchanged;
  the window response carries only BTB-resident records, so the batch
  prediction surface is BTB-visible by construction.
- **ADR-0014/0015**: branch-less FTs (`count = 0`) allocate no hist and
  inherit — unchanged.
- **L1/L2 ADR (ADR-0021)**: L2 structure, deferred allocation,
  finalize/retry, two-view GHR, shadow RAS.

### 7. Test plan

- **Unit (BTBCL)**: window request/response round-trip; aligned-key aliasing
  (two different `start_pc` in one window → same entry, consumer-side filter);
  evict-to-admit (slot shortage with invalid way present; LRU victim order;
  full-coverage S never hard-fails); training coalescing into one entry write;
  MRU single-update-per-access.
- **Unit (predictors)**: batch member lookups — all members index the
  identical pre-FT image (assert equal index inputs); multi-bit shift program
  order; no-alloc invariant (StorageManager occupancy unchanged by member
  lookups); TAGE training recomputation from the shared saved image; bimodal
  batch no-op history.
- **Block**: BAC formation from window responses (filter `< start_pc`,
  terminal selection, over-cap split); FTQ branch-vector round-trip; full
  riscv-tests regression; `PYMTL3_SCHED_PERM_SEED` sweep over the new
  cross-component constraints.

**Related:** ADR-0019 (formation semantics; this ADR is its interface/storage
substrate), ADR-0013 (revised 2026-09-05), ADR-0014, ADR-0015, ADR-0016;
L1/L2-BTB ADR (ADR-0021). Precedents: Alpha EV8 (Seznec et al., ISCA 2002);
XiangShan FTB (OpenVerify docs).
