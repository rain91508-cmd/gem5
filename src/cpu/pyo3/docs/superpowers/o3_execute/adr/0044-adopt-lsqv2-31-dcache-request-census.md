# ADR 0044: Adopt the LSQv2 §3.1 D-Cache Request Census in `lsq_dcache_ifc.py` (with v1 Tie-Offs)

> **Status:** Accepted (grilled 2026-10-31; supersedes the same-day first draft, which
> wrongly framed `memory_type` as a new field and omitted the probe/cflow/bank_map surface).
> **Implements (in code):** `LSQv2_Block_Spec.md` §3.1's frozen D-Cache port census —
> `memory_type` ("added by E3"), `cflow_hint` (ADR §20 G-41), `bank_map` + `data`
> (ADR §14 G-2/E5) — which the spec already mandates and W0 (`test_w0_frozen_ports.py`)
> pins, but which the v1 code dataclasses never carried.
> **Related:** [ADR 0018 (cbo as store)](0018-cbo-as-store.md),
> [ADR 0022 (bit-field dcache/dtlb tag scheme)](0022-bit-field-dcache-dtlb-tag-scheme.md),
> [ADR 0023 (completed flag on store-complete handler)](0023-completed-flag-moved-to-store-complete-handler.md),
> [ADR 0043](0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) §14 G-2 / §20 G-41,
> `docs/block_spec_cl/L1DCache_Block_Spec.md`, `docs/block_spec_cl/PL2_Block_Spec.md`,
> `pymtl3/o3/interfaces/lsq_dcache_ifc.py`.

## Context

The read-only L1D + private PL2 round implements the D-Cache side of the LSQ↔D-Cache
interface. The interface has two disagreeing authorities on disk:

- **Code (v1):** `lsq_dcache_ifc.py` carried `LoadToDCacheReq(phys_addr, size, idx, is_frag1)`,
  `StoreToDCacheReq(phys_addr, size, data, cbo_type, idx, is_frag1)`, probes without
  `memory_type`, and `LoadDCacheResp` without `cflow_hint`. No cacheability information
  exists anywhere in code (no PMA; `isCacheable` is spec-text only).
- **Spec (LSQv2_Block_Spec §3.1, W0-pinned, green):** already declares the full frozen shape —
  `LoadToDCacheReq(paddr, size, data, bank_map, idx, is_frag1, memory_type, cflow_hint)`,
  `StoreToDCacheReq(phys_addr, size, data, bank_map, cbo_type, idx, is_frag1, memory_type)`,
  `VAProbeReq(tag, vaddr, memory_type)` / `VAProbePA(tag, paddr, memory_type)`,
  `LoadDCacheResp(idx, is_frag1, data, fault, cflow_hint)`.

LSQ v2 is not implemented yet (the v1 trio still serves the pipeline; cutover pending), so no
producer of the full shape exists. **User ruling (2026-10-31): implement the §3.1 shape now,
and tie the additional signals at the LSQ v1 call sites where v1 lacks them.**

## Decision

1. **`lsq_dcache_ifc.py` adopts the §3.1 field lists exactly** (same names, same order; the
   `paddr` (load req) vs `phys_addr` (store req) asymmetry is carried literally — W0's
   "carry literally" convention). All new fields are keyword-defaulted so untouched callers
   keep compiling; the `LoadToDCacheReq.phys_addr → paddr` rename is applied at every call
   site in the same change (no compat alias).
2. **Field semantics carried from §3.1 / ADR 0043:**
   - `memory_type` (`MemoryType` enum, values `CACHEABLE=0`, `NC=1`, `IO=2`, defined beside
     `CboType`): NC/IO are never cached — one access-sized memory request at PL2, no
     allocate/merge/refill push, never in L1D. On probe requests the **PA leg's** value is
     the meaningful one (the VA leg's is don't-care — §3.1 B5, 2026-10-25).
   - `cflow_hint` (loads + `LoadDCacheResp`): the per-cflow attribution id —
     `cflow_hint := lrq_idx` (G-41); the D-Cache echoes it on the response so a killed pass's
     late response can be dropped (G-16 is LSQ-side).
   - `data` on **load requests is unpopulated** (F4-20: a read carries no write data); the
     D-Cache populates `data` on `LoadDCacheResp`. `data` on stores is the write payload.
   - `bank_map`: per-beat-byte bank-address key set. **Encoding (sub-decision, this ADR owns
     it until LoadUnit §3.1a defines a wire encoding):** `List[int]`, where `bank_map[i]` is
     the byte offset within the 64 B line of beat byte `i`; **empty list = the scalar
     degenerate (contiguous) case** — byte `i` of the access sits at `phys_addr + i`.
     Bank-conflict-split vector cflow beats (bytes at unrelated line offsets) are the
     non-empty case and a documented follow-up of the L1D spec (banked-array routing).
3. **v1 tie-offs** (LSQ v1 lacks these signals): producers fill `memory_type = 0`
   (`CACHEABLE` — no PMA exists yet, preserving today's behavior bit-for-bit),
   `bank_map = []` (scalar), and `cflow_hint = idx` (the v1 LQ entry index plays the
   `lrq_idx` role for scalar traffic).
4. The **L1D↔PL2 channel** (new, defined by the two block specs) carries `cflow_hint`
   end-to-end (PL2 echoes it in its load response so L1D needs no per-request tracking);
   `bank_map` is consumed at L1D and does NOT ride the PL2 channel (scalar accesses are
   contiguous downstream; vector beat splitting is the follow-up).

## Consequences

1. `lsq_dcache_ifc.py`: `MemoryType` enum; `LoadToDCacheReq` renamed field + 4 new fields;
   `StoreToDCacheReq` + `bank_map`/`memory_type`; probes + `memory_type`; `LoadDCacheResp` +
   `cflow_hint`; `to_dict`/`from_dict` updated throughout.
2. v1 producers (`lq_core_cl.py`, `sq_store_cl.py`, probe producers) and every test/TB
   construction site are updated in the same change (keyword renames + tied values).
3. W0 is unaffected (spec-text test; the spec was ahead of code, not behind).
4. NC/IO are structurally unable to enter L1D: `want_refill` is forced false for them and
   PL2 never pushes their lines (L1DCache/PL2 block specs §0).
