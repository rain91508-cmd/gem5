# Plan-set — ICache VIPT restate + ICacheV2CL + icache-integrated TB

Date: 2026-10-31. Status: mechanism ruled by the user (grill, 13 questions answered).
Scope: **new testbench integrating the real I-cache** — the existing bare-metal TB is
untouched and stays the default. The cache changes VIVT → VIPT and adopts the current
fetch↔icache interface.

## 1. Problem

- `ICache_Block_Spec.md` and `ICacheCL` describe a **VIVT** cache: ITLB lookup on miss
  only (keyed by `mshr_id`), execute-perm stored in the tag, virtual-line MSHR
  coalescing. The spec's §1.1/§1.2 interface tables predate `fetch_icache_ifc.py`'s
  VM-context fields (DECISION 1, 2026-08-13), `icache_req_size` (ADR-0052 D2/D14) and
  `icache_resp_fault_addr`.
- The composed model never instantiates `ICacheCL`; the bare-metal TB intercepts
  `core.icache_req` and answers from live memory (plan-sets #123/#129 emulate latency
  and refusal in the TB instead).
- Goal: a VIPT I-cache (spec + CL) matching the current fetch interface, plus a **new**
  TB class that wires it into the front end.

## 2. Ruled decisions (grill 2026-10-31)

| # | Decision | Ruling |
|---|----------|--------|
| Q1 | Translation placement | **Parallel TLB + set lookup**; hit latency stays 2 cycles; tag compare on the physical tag |
| Q2 | ITLB contract | **Single per-request req/resp**, `txn_id`-matched, out-of-order responses OK; PTW hidden inside the ITLB; late responses allowed; re-keys today's miss-only `mshr_id` port |
| Q3 | VIPT geometry | **Elaboration-enforced `NumSets × CacheLineWidth ≤ 4 KB`** (index+offset ⊆ page offset); no synonym machinery |
| Q4 | TLB-miss path | **Park + re-lookup**: request waits in a translation-wait buffer pinned by `txn_id`; on translation arrival re-run the full lookup (fresh set read — no snapshot staleness) |
| Q5 | MSHR coalescing key | **Physical line + equal width** (ADR-0052 D2 preserved); each waiter answered with its own window; synonym misses merge into one MSHR |
| Q6 | Tag layout | **`{ptag, valid}` only**; execute-perm checked from the fresh ITLB response every access; `dirty` dropped (I-cache never dirty) |
| Q7 | Flush semantics | **Keep all 3 types** (all / by VA / by range); VA types translate via ITLB, set index derived from the VA (Q3 makes this legal), `ptag` match; range = per-page translate + per-set scan; preserves the IVAU story (§5.6) |
| Q8 | New TB | **New class** (renamed 2026-11-01: `o3_testbench/o3_core_cachehier_tb_cl.py`, `O3CoreCachehierTbCL` — the cache-hierarchy TB; dcache support is follow-on work) sharing existing memory / Sv39-walker / runner infra, env-selectable (e.g. `PYO3_TB=cachehier`); old TB untouched and default |
| Q9 | ITLB home | **`ITLBCL`** real component in `pymtl3/o3/`: 16-entry fully-associative + true LRU (spec §2.2), per-request translate interface |
| Q10 | PTW mechanics | **Walker inside `ITLBCL`** (spec §3.3 as written); PTE reads via TB-injected memory callback; existing TB walker code extracted/reused |
| Q11 | Spec/CL form | **Restate `ICache_Block_Spec.md` in place** as the VIPT spec; implement as **new `ICacheV2CL`**; old `ICacheCL` kept until the new TB gate is green, then deleted |
| Q12 | fence.i driver | **Commit drives `flush_req` (`FLUSH_INVALIDATE_ALL`)** on the fence.i squash path; refetch through the flushed cache; flush wiring also serves #55 (BTB flush) later |
| Q13 | TB gates | **Full 204 `rv64ui-p-` + cache-maintenance tests (`fence_i`, `ziccid`) vs Spike gold traces** (tohost/exit + commit-log equivalence); fresh cycle rows = new baseline; old-TB default rows must stay byte-identical |
| Q14 | Flush-raise key (2026-11-01) | **Serialize-after family**: `FLUSH_INVALIDATE_ALL` raises at the squashAfter Phase-2 fire (fence.i / sfence.vma / CSR squashes), matching #55's ruled BTB-flush trigger; NOT trap/IEW squashes or stores. (fence.i-only would need the deferred ROB bit.) |
| Q15 | Ziccid ruling (2026-11-01) | **No Ziccid claim.** The ziccid test demands the "Ziccid eventuality property" (store→fetch visibility *without* `fence.i` — `ziccid.S` line 38 is deliberately fence-less); base RISC-V permits staleness there and **stale fetch is the correct behavior** for this configuration. `ziccid` is therefore excluded from the new-TB gate (stays green on the old live-memory TB only); no store-snoop, no store-gated flush (D10 stands). Q13's gate wording is amended accordingly |
| Q16 | sfence.vma / ITLB (2026-11-01) | **Type-0 flush covers the ITLB too.** `sfence.vma` must invalidate address-translation caches (architectural, unlike Ziccid — `rv64si-p-icache-alias` pins it). Flush type 0 ("invalidate all") = all cache lines **and all ITLB entries**; `ITLBCL` gains an all-entries invalidate port; the new TB wires the flush request to both `ICacheV2CL` and `ITLBCL`. The Q14 serialize-after driver already raises type 0 on `sfence.vma` squashes — no driver change. Types 1/2 stay cache-lines-only |

**Standing assumptions (no new ruling needed):**
- SMT: spec stays multi-thread (`tid` fields kept; responses matched by `txn_id`, which
  is globally unique per spec §1.1), but **validation scope is `MaxThreads = 1`**, per
  the G7 scope declaration (status.md) — the fetch-side per-thread broadcast hazard
  (VF-19) remains an open TODO owned by Fetch, not the cache.
- ADR-0052 rulings carried into the restate: D2 (width-matched coalescing, now on
  `paddr`), D14 (`FT_SIZE` window requests, `FT_SIZE ≤ CacheBlkSize` elaboration check),
  D10 (no store-gated flush; flush port owned per Q12).

## 3. Spec work — `block_spec_cl/ICache_Block_Spec.md` restate

1. §1.1/§1.2: absorb the full `FetchToICacheReq`/`ICacheToFetchResp` field set
   (VM context: `cur_priv`, `satp`, `mxr`, `sum`, `v`, `force_virt`, `vsatp`, `hgatp`,
   `hade_m/h`; `icache_req_size` width semantics; `icache_resp_fault_addr`).
2. §1.5/§1.6: ITLB ports re-keyed per Q2 (per-request, `txn_id`, every access).
3. §2.1: tag = `{ptag, valid}`; `ptag = paddr[IndexWidth+BlockOffsetWidth +: PTAG_WIDTH]`;
   geometry constraint of Q3 as a derived-parameter rule.
4. §2.3: MSHR fields — `paddr`-line coalescing key, width in the entry (D2), no `perm`
   storage.
5. §3.1–§3.4: lookup rewritten (parallel translate + set read, physical compare,
   perm from translation, park + re-lookup flow).
6. §3.6/§3.8: fill writes `ptag`; flush types per Q7.
7. §4 timing: hit latency 2 (unchanged); TLB-miss latency = walk + re-lookup; phase
   ordering restated.
8. §5 flows + §6 FSMs: add the translation-wait state; MSHR table keyed to the new
   decision points.

## 4. Model work

1. **`ITLBCL`** (`pymtl3/o3/itlb_cl.py` + interfaces): per-request translate
   (`itlb_req`: `txn_id`, `vaddr`, `tid`, VM context; `itlb_resp`: `txn_id`, `paddr`,
   `perm`, `fault`); 16-entry FA + LRU; Sv39 walker (extracted from the TB responder)
   reading PTEs via an injected memory callback; late/out-of-order responses.
2. **`ICacheV2CL`** (`pymtl3/o3/icache_v2_cl.py`): VIPT per the restate; translation-wait
   buffer; paddr-keyed MSHRs; window extraction (`_extract_window` logic reused);
   flush per Q7. Instantiates nothing — ITLB is a connected sibling.
3. **Commit flush driver** (Q12): `fence.i` squash path raises
   `FLUSH_INVALIDATE_ALL` on `icache_flush`; port wiring through Frontend/O3Core
   (existing alias surface from the deleted store-gated flush is the template).
4. Old `ICacheCL` + its 63 tests stay untouched until Gate acceptance (§6), then the
   class and VIVT-only tests are deleted and the width/size tests are re-homed to v2.

## 5. TB work — `o3_testbench/o3_core_cachehier_tb_cl.py` (renamed 2026-11-01 from `o3_core_icache_tb_cl.py`; cache-hierarchy TB, dcache support follow-on)

1. New class on shared infra (memory, walker plumbing, runner hooks).
2. Composition: `O3CoreCL` icache ports ↔ `ICacheV2CL` ↔ `ITLBCL` ↔ memory callback;
   `mem_req/mem_resp` backed by TB memory with configurable latency (reuse #123's
   class constants `L1_IC_LATENCY/L2_IC_LATENCY/MEM_IC_LATENCY` where convenient).
3. Selection: env flag (e.g. `PYO3_TB=cachehier`); default = existing bare-metal TB
   byte-identical.
4. `fence_i` runs exercise the Q12 flush path end to end.

## 6. Gates

1. Old TB default rows unchanged (six ELF cycle/stream rows + 204 dark set).
2. New TB: full `rv64ui-p-` set + `fence_i` vs Spike gold traces (tohost/
   exit + commit-log equivalence); fresh cycle rows recorded as baseline.
   **`ziccid` excluded (Q15):** it tests the Ziccid eventuality property (fence-less
   store→fetch visibility), which this configuration does not claim.
3. Block tests: `ICache` (v2) + `ITLB` suites green; front-end gate with the new TB.
4. `cl_checker --fv-strict` on the new components at baseline.

## 7. Non-goals / open items

- Multi-thread validation (G7/VF-19) stays open — owned by Fetch.
- #55 BTB flush port: rides the Q12 wiring later; not in this scope.
- Synonym handling beyond Q3's elaboration constraint.
- **Ziccid eventuality property is NOT claimed (Q15):** without `fence.i`, a store to
  instruction memory need not become visible to fetch — stale fetch is correct.
- Random-latency/outstanding-cap TB emulation (#123/#129) is superseded for the new TB
  by the real cache's natural latency/refusal; those knobs stay on the old TB only.
