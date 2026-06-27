# LSQ CL Block Spec — Round-2 Review Response

**Responder:** LSQ spec author (sub-agent)
**Date:** 2026-06-26
**Review responded to:** `src/cpu/pyo3/docs/reviews/o3e_2/LSQ_Review.md`
**Spec under review:** `src/cpu/pyo3/docs/block_spec_cl/LSQ_Block_Spec.md` (866 lines)
**Verification basis:** `src/cpu/o3/lsq.hh`, `src/cpu/o3/lsq.cc`, `src/cpu/o3/lsq_unit.hh`, `src/cpu/o3/lsq_unit.cc`; round-1 resolutions `docs/changes/o3_execute/0001-o3-execute-review-resolutions.md`; ADRs 0001–0005; parent spec `O3_Execution_Spec.md`; batch-1 responses (MemDepUnit, IQ).

---

## Verdict

**REJECT — the review is stale.** The review was performed against a pre-round-1 draft of the LSQ spec. The current spec (866 lines) has already incorporated the round-1 resolutions (ADRs 0001–0005, blocker fix for `storeWBIt`, 5-layer `dcache_resp` split, sticky+ack violation, split/unaligned, TLBI, blocked-store retry, Result Queue/zombie discard, `storesToWB`/`storeWBIt`, SC/LLSC, etc.).

Of the 5 **Critical** and 15 **Major/Minor** issues:

- **All 5 Critical issues (C-01..C-05): INVALID.** Each quotes spec text, fields, or signals that do not exist in the current spec (verified by `grep` for `post_sync`, `resumeWait`, `TSO_BLOCK`, `blkAddr`, `SQ_PA_CAM`, `B2_PHASE_DONE` → no matches). Several also cite gem5 C++ functions/fields that do not exist (`needsTSOCheck()`, `resumeWait`, `lqSnoop()`, `sqSnoop()`, `postSync`, `inflightSquash`, `recvTimingSnoopResp`, `recvRespRetry`, `AlignFault`) — these are fabricated by the reviewer.
- **V-02 (split/unaligned): INVALID** — already resolved IN SCOPE by ADR 0005; current spec §2.1/§2.2/§3.3 implement it.
- **V-03 (HTM): INVALID** — explicitly OUT OF SCOPE per ADR 0005 / round-1 decision D4; current spec §1.8 declares it.
- **V-01, V-04..V-11, V-13..V-15, V-17: INVALID** — review references old-spec text/line numbers; current spec already models these (with C++ evidence below).
- **V-12, V-16: PARTIALLY VALID (minor)** — CAM associativity and partial-overlap latency could be documented more explicitly; minor enhancements only.
- **V-18, V-19, V-20: INVALID** — fabricated signal (`LSQ_B2_PHASE_DONE`) and references to sections that don't exist in the current spec.

**Cross-block conflicts: NONE.** The round-1 cross-block conflicts (C6 sticky+ack `violation`, C7 `execute_resp` timing) were already resolved and are consistently reflected in the current spec. No new cross-block issues.

**Mandatory pre-RTL fix: NONE** (no Critical issue survives verification).
**Recommended minor enhancements:** V-12 (CAM associativity note), V-16 (partial-overlap latency note) — both optional clarifications.

---

## Methodology Note: Review-vs-Current-Spec Mismatch

The review's line citations (e.g., "§3.7 lines 165-168", "§3.3 lines 114-116", "§4.2 lines 197-200") do not correspond to the current spec. Spot checks:

| Review citation | Current spec content at those lines |
|-----------------|-------------------------------------|
| C-01 "§3.7 line 165" | Line 165 is the SQEntry `committed` field row |
| C-02 "§3.3 lines 114-116" | Lines 114-116 are the §1.8 HTM/local-access/split out-of-scope table |
| C-03 "§3.5 lines 138-142" | Lines 138-142 are the `eff_addr_valid` transition table |
| C-04 "§3.7 line 164" | Line 164 is the SQEntry `seqnum` field |
| C-05 "§3.4 lines 121-126" | Lines 121-126 are §1.8 out-of-scope table + section divider |

The review also cites gem5 C++ line numbers that do not match the actual source (e.g., "completeData/completeStore at 1280-1445" — `completeStore` is at `lsq_unit.cc:1162`; "checkViolations at 1765-1845" — it is at `lsq_unit.cc:526`; "storesToWB at lsq_unit.hh:586" — it is at `lsq_unit.hh:478` and line 586 is an iterator typedef; "inflightSquash at lsq_unit.hh:597" — the file ends at line 593).

Each issue below is verified against the **current** spec text and the **actual** gem5 C++ source.

---

## Issue-by-Issue Analysis

### C-01 — Violation detection uses wrong completion signal

- **Verdict:** INVALID
- **Review claim:** "CL spec §3.7 (line 165): 'After dcache access completes, issue LSQ_VIOLATION...'"; "§4.2 (lines 197-200): 'load completion is marked at the beginning of the D$ access... violation check is performed immediately after the D$ access ends'". Alleges violation checks fire at cache-access-start.
- **Evidence (current spec):** The current spec contains no such text. `grep` for `LSQ_VIOLATION`, "cache access completes", "beginning of the D$" → no matches. The current spec §3.7 (lines 628-648) describes violation detection as: "**Store-on-load violation** (Section 3.4 Stage C): when a store executes, scan younger loads; if any overlap, raise `violation`." §3.4 Stage C (lines 474-500) performs the scan at **store execute** time and asserts `violation` same-cycle.
- **Evidence (gem5 C++):** `LSQUnit::executeStore` (`lsq_unit.cc:678-737`) calls `checkViolations(loadIt, store_inst)` at **line 735** — at store-execute, not at load-cache-response. `LSQUnit::executeLoad` (`lsq_unit.cc:606-675`) calls `checkViolations(it, inst)` at **line 670** (gated by `checkLoads`) for load-on-load checks — also at execute, not at cache-response. `completeStore` (`lsq_unit.cc:1162-1219`) does NOT call `checkViolations`. The CL spec's store-execute-time violation scan matches gem5 exactly.
- **HW-friendly analysis:** N/A — no deviation exists.
- **Fix:** None. The review's quoted text does not exist in the current spec.
- **Cross-block impact:** None. (The round-1 C7 `execute_resp` timing conflict was already resolved; the current §4.1 formula `DTLB_HIT_CYCLES + DCACHE_HIT_CYCLES` for D-cache loads matches gem5's `sendAccess`→`completeData` flow.)

---

### C-02 — TSO stall mechanism (per-load resumeWait vs global stalled)

- **Verdict:** INVALID
- **Review claim:** "CL spec §3.3 (lines 114-116): 'If any in-flight load has `resumeWait=1`, set `LSQ_TSO_BLOCK`...'"; alleges gem5 uses a single global `stalled` flag that gates ALL new loads via `if (stalled) { return false; }` at the top of `read()`, triggered by `needsTSOCheck()` when an older store has `effAddrValid==false`.
- **Evidence (gem5 C++):** The review fabricated three things:
  1. **`needsTSOCheck()` does not exist.** `grep needsTSOCheck` across `src/cpu/o3` → 0 matches. The actual flag is `needsTSO` (`lsq_unit.hh:520`), used at `lsq_unit.cc:490` (snoop force-squash), `:823` (writeback `storeInFlight` gate), `:1092` and `:1206` (store completion `storeInFlight` clear). It is NOT consulted in `read()`.
  2. **`resumeWait` does not exist.** `grep resumeWait` → 0 matches.
  3. **There is no `if (stalled) { return false; }` at the top of `read()`.** `LSQUnit::read` (`lsq_unit.cc:1340-1632`) has no such gate. The `stalled` flag is set ONLY at **line 1567**, inside the partial-forwarding branch (`coverage == PartialAddrRangeCoverage`), with the comment at `lsq_unit.hh:500-502`: *"The store that causes the stall due to **partial store to load forwarding**."* It is cleared in `completeStore` (`lsq_unit.cc:1194-1202`) when the stalling store completes. This is a **partial-forwarding** stall, NOT a TSO/unknown-store-address stall.
- **Evidence (current spec):** The CL spec does NOT use `resumeWait` or `TSO_BLOCK` (`grep` → no matches). It models:
  - **Partial-forwarding stall** via per-load `stalled[i]` + `stalling_store_seq[i]` (§2.1 lines 142-143, §3.3 lines 328-333, §3.6 line 626) — matching gem5's `stalled`/`stallingStoreIsn`/`stallingLoadIdx` semantics (`lsq_unit.hh:499-505`).
  - **TSO store serialization** via `state_storeInFlight[tid]` (§2.3 line 196, §3.5 line 574, §4.3 lines 702-703) — matching gem5's `storeInFlight` (`lsq_unit.hh:514`), gating "at most one store in flight" in `writebackStores` (`lsq_unit.cc:823`) and cleared in `completeStore` (`lsq_unit.cc:1206-1208`).
- **HW-friendly analysis:** The per-load `stalled[i]` is a deliberate HW-friendly design choice documented in §3.6 line 626: *"only the stalling load blocks; younger non-dependent loads proceed. (A global per-thread `stalled` flag is the area-constrained alternative.)"* gem5's global `stalled` flag serializes all loads behind one partial-forward stall; the CL model allows non-dependent younger loads to proceed, which is more HW-friendly and does NOT violate TSO (TSO governs store→load ordering, not load→load; load-on-load ordering is handled by the violation CAM + snoop re-exec, §3.7).
- **Fix:** None.
- **Cross-block impact:** None.

---

### C-03 — SQ deallocation timing (at send vs at cache response)

- **Verdict:** INVALID
- **Review claim:** "CL spec §3.5 (lines 140-141): 'On writeback send, mark SQ entry completed; SQ head moves forward...'"; alleges the spec deallocates SQ entries at cache-send time and omits the `completed` flag.
- **Evidence (current spec):** The current spec models a **two-flag** deallocation model that matches gem5 exactly:
  - `committed` (§2.2 line 175: "Packet has been sent to D-Cache") — set at send in `up_once_writeback_stores` (§3.5 line 592: `next_sq_committed[state_storeWBIt] = 1`).
  - `completed` (§2.2 line 176: "D-Cache acknowledged the store (frees entry on head pop)") — set in `up_ff_store_complete` (§3.5 line 603-614), which batch-pops the SQ head **only when `state_sq[head].completed`** (line 607).
  - The `completed` flag IS in the SQEntry struct (§2.2 line 176).
- **Evidence (gem5 C++):** `writebackStores` (`lsq_unit.cc:811-939`) sets `storeWBIt->committed() = true` at **line 867** (before `sendPacketToCache` at line 929). `completeStore` (`lsq_unit.cc:1162-1219`) sets `store_idx->completed() = true` at **line 1165** (on cache response), then batch-pops the head at **lines 1176-1181** (`while (storeQueue.front().completed() && !storeQueue.empty()) { pop_front(); }`). The CL spec's `up_ff_store_complete` (§3.5 lines 603-614) is a faithful model of this.
- **HW-friendly analysis:** The CL spec's separation of `committed` (send-time, gates re-send protection) from `completed` (response-time, gates head pop) matches gem5 and is the correct HW model — a store sent but not yet acknowledged must remain in the SQ for snoop/violation/squash handling.
- **Fix:** None.
- **Cross-block impact:** None.

---

### C-04 — post-sync flag (cleared vs persists)

- **Verdict:** INVALID
- **Review claim:** "CL spec §3.7 (line 164): 'clear `LSQ_POST_SYNC` for the violating load.'"; alleges gem5's `postSync` flag is never cleared and persists through replay.
- **Evidence (gem5 C++):** **`postSync` does not exist in gem5's o3 LSQ.** `grep postSync` across `src/cpu/o3` → 0 matches. The review fabricated this field. (There is a `postSync`-like concept on `DynInst` in some ISAs, but it is not an LSQ state field, not checked in `checkViolations`, and not part of the LSQ entry.) `checkViolations` (`lsq_unit.cc:526-600`) calls `violation()` / returns a `M5PanicFault` and never touches a `postSync` field.
- **Evidence (current spec):** `grep post_sync|postSync|POST_SYNC` → 0 matches. The spec has no such signal. §3.7 (lines 635-648) models recovery via the sticky `violation` + `violation_ack` handshake (ADR 0003) and seqNum-based squash — no `postSync` clearing.
- **HW-friendly analysis:** N/A — the flag is fictitious.
- **Fix:** None.
- **Cross-block impact:** None.

---

### C-05 — Snoop handling (SQ-only vs LQ+SQ, block address vs full address)

- **Verdict:** INVALID
- **Review claim:** "CL spec §3.4 (lines 122-124): 'Snoop match uses `blkAddr` to query `SQ_PA_CAM`...'"; alleges (a) gem5 snoops BOTH LQ and SQ via `lqSnoop()` and `sqSnoop()` (citing `lsq.cc:268-269`), and (b) gem5 uses full physical address matching, not block address.
- **Evidence (gem5 C++):** The review fabricated `lqSnoop()` and `sqSnoop()`:
  - `grep lqSnoop|sqSnoop` across `src/cpu/o3` → 0 matches. These functions do not exist.
  - `LSQ::recvTimingSnoopReq` (`lsq.cc:487-513`) calls `thread[tid].checkSnoop(pkt)` (line 497) — a single function, not separate LQ/SQ snoops.
  - `LSQUnit::checkSnoop` (`lsq_unit.cc:443-523`) iterates **only the `loadQueue`** (line 461: `auto iter = loadQueue.begin()`; line 478: `while (++iter != loadQueue.end())`). It does NOT iterate `storeQueue`. The SQ is NOT snooped.
  - Address matching uses **cache-block-aligned** address: `Addr invalidate_addr = pkt->getAddr() & cacheBlockMask` (line 463) and `request->isCacheBlockHit(invalidate_addr, cacheBlockMask)` (line 489). This IS block-address matching, contradicting the review's "full physical address" claim.
  - The reviewer's cited line numbers (`lsq.cc:260-307`, `268-269`) are wrong: `recvTimingSnoopReq` is at line 487, and there are no `lqSnoop`/`sqSnoop` calls at lines 268-269 (that region is `completeDataAccess`).
- **Evidence (current spec):** §1.7 (line 106) defines `snoop_inv(addr, is_resp)` as a `CalleeIfcCL` that "scans all **LQ entries** (combinational) against the **cache-block-aligned address**. Matching loads are marked `ReExec`; under TSO all younger loads are force-squashed. Clears LL/SC reservation on match." This matches gem5's `checkSnoop` exactly: LQ-only scan (gem5 line 461/478), block-address match (gem5 line 463/489), TSO force-squash (gem5 lines 490-495), LL/SC snoop hit (gem5 lines 472-474, 510-513).
- **HW-friendly analysis:** The CL spec correctly models LQ-only snoop. The SQ is not snooped in gem5 because uncommitted stores are not yet visible to coherence (they write back at commit); the cache handles snoops for committed data. This is the correct model.
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-01 — Missing LQ/SQ entry fields

- **Verdict:** INVALID
- **Review claim:** Lists "missing" LQ fields (`instPriority`, `rs1Data`/`rs2Data`, `pcState`, `memExtraDataDelay`, `isSquashed`, `isUncacheable`) and SQ fields (`resvAddr`, `storeCondFail`, `isAnyBlob`, `request`/`sreqLow`/`sreqHigh`) at "lsq_unit.hh:70-220".
- **Evidence (gem5 C++):** The actual `LSQEntry` (`lsq_unit.hh:95-147`) contains ONLY: `_inst` (DynInstPtr), `_request` (LSQRequest*), `_size` (uint32_t), `_valid` (bool). The actual `SQEntry : public LSQEntry` (`lsq_unit.hh:149-196`) adds ONLY: `_data` (char[MaxDataBytes]), `_canWB`, `_committed`, `_completed`, `_isAllZeros`. **None** of the fields the review lists exist on the LSQ/SQ entry classes. `grep` for `instPriority`, `rs1Data`, `rs2Data`, `memExtraDataDelay`, `isUncacheable`, `resvAddr`, `storeCondFail`, `isAnyBlob`, `sreqLow`, `sreqHigh` across `src/cpu/o3/lsq_unit.hh` → 0 matches. Properties like `pcState`, `isSquashed` are **DynInst** methods (accessed via the `_inst` pointer), not LSQ entry fields — the CL spec captures them via `inst: DynInstPtr` (§2.1 line 135, §2.2 line 168).
- **Evidence (current spec):** §2.1 (LQ) and §2.2 (SQ) field tables model the union of gem5's LSQEntry+SQEntry fields plus CL-specific HW state (`fsm`, `stalled`, `split`, `has_stale_translation`, `sqIt`/`lqIt`). This is a superset of gem5, not a subset.
- **HW-friendly analysis:** Capturing DynInst-derived properties via the `inst` pointer (rather than duplicating them per entry) matches gem5's design and avoids redundant SRAM.
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-02 — Split/unaligned accesses not modeled

- **Verdict:** INVALID (already resolved IN SCOPE)
- **Review claim:** "The CL spec has no mention of these mechanisms."
- **Evidence (round-1):** ADR 0005 / decision D4 explicitly declared split/unaligned **IN SCOPE** ("Include: ... translation (full split+TLBI)"). The round-1 resolutions doc §7 lists "full two-fragment split/unaligned support" as a scope addition.
- **Evidence (current spec):** Fully modeled: `split: SplitState` field on LQ (§2.1 line 149) and SQ (§2.2 line 181); §3.3 lines 439 ("Split / unaligned accesses (ADR 0005, Issue 5): an access spanning two cache lines or two pages is split into **two fragments**... Each fragment is translated separately... A load completes only when **both** fragments' responses return... Stores follow the same dual-translation... `eff_addr_valid` is set only when both fragments are translated."); `SplitFragments=2` parameter (§7 line 865).
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-03 — HTM omitted

- **Verdict:** INVALID (out of scope)
- **Review claim:** HTM support entirely omitted.
- **Evidence (round-1):** ADR 0005 / decision D4 explicitly declared HTM **OUT OF SCOPE** ("Exclude: HTM, local access/IPR") for the RISC-V baseline CL model.
- **Evidence (current spec):** §1.8 (line 114) explicitly declares HTM out of scope with re-introduction trigger ("ISA with HTM (x86 RTM, ARM TME)").
- **HW-friendly analysis:** RISC-V baseline has no HTM; modeling it would add dead state. Correct exclusion.
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-04 — Fault handling incomplete (alignFault, pre-translation faults)

- **Verdict:** INVALID
- **Review claim:** "C++ code generates `std::make_shared<AlignFault>()` for unaligned accesses before address translation (`lsq_unit.cc:574-578`)"; `alignFault` field missing; pre-translation fault handling absent.
- **Evidence (gem5 C++):** **`AlignFault` does not exist in the o3 LSQ.** `grep AlignFault|alignFault` across `src/cpu/o3` → 0 matches. Lines 574-578 of `lsq_unit.cc` are inside `checkViolations` (the load-on-load overlap report), which returns `M5PanicFault`, not `AlignFault`. Alignment faults are generated by the ISA `initiateAcc` path (on the DynInst), not by the LSQ. `PartialFault` (`lsq.hh:263, 517-526`) IS real — for split accesses where one fragment faults — and the CL spec models it (see V-02 evidence).
- **Evidence (current spec):** §3.3 line 439 models `PartialFault` ("if one fragment faults and the other succeeds, the fault reported with `execute_resp` carries the faulting fragment's address/info (gem5 `PartialFault`)"). §7 line 863 enumerates `Alignment` in the `FaultWidth` encoding. §3.10 models strictly-ordered/predicated-false/prefetch fault paths. TLB faults return via `dtlb_resp(tag, paddr, fault, miss)` (§1.6 line 98) — the pre-translation fault path.
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-05 — DcachePort snoop/retry interfaces missing

- **Verdict:** INVALID
- **Review claim:** CL spec defines only forward-channel ports; missing `recvTimingSnoopReq`, `recvTimingSnoopResp`, `recvReqRetry`, `recvRespRetry`, `recvFunctional`.
- **Evidence (gem5 C++):** The review fabricated two interfaces. The actual `DcachePort` (`lsq.hh:84-149`) defines ONLY: `recvTimingResp` (line 127), `recvTimingSnoopReq` (line 128), `recvFunctionalSnoop` (line 131-134, **empty no-op**), `recvReqRetry` (line 137). **`recvTimingSnoopResp` and `recvRespRetry` do not exist** (`grep` → 0 matches). The review's cited line numbers (`lsq.hh:377-379, 382-383, 389-391, 398-400`) are wrong — the DcachePort class ends at line 149.
- **Evidence (current spec):** The CL spec models the real interfaces:
  - `dcache_resp` (§1.5 line 85) ↔ gem5 `recvTimingResp`.
  - `snoop_inv` CalleeIfcCL (§1.7 line 106) ↔ gem5 `recvTimingSnoopReq` → `checkSnoop`.
  - `dcache_req_retry` (§1.5 line 86) ↔ gem5 `recvReqRetry` (`lsq.cc:421`, drives `writebackBlockedStore` at `lsq_unit.cc:1297-1303`).
  - `cache_blocked` / `load_ports_free` / `store_ports_free` / `dcache_resp_stall` (§1.5 lines 87-89) model the port-throttling and backpressure.
  - `recvFunctionalSnoop` is an empty no-op in gem5 (line 131-134) — correctly omitted as functional-sim-only.
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-06 — Writeback throttling / storesToWB / storeWBIt missing

- **Verdict:** INVALID
- **Review claim:** `storesToWB`, `storeWBIt`, writeback bandwidth, blocked-state recovery all missing.
- **Evidence (gem5 C++):** `storesToWB` is at `lsq_unit.hh:478` (NOT :586); `storeWBIt` at `lsq_unit.hh:490` (NOT :594). The review's line numbers are fabricated.
- **Evidence (current spec):** All modeled:
  - `state_storesToWB[tid]` (§2.3 line 195) — incremented at commit (§3.5 line 528) and AMO/SC execute (§3.4 line 468); decremented at writeback (§3.5 lines 554, 566, 571, 586, 595) and store completion (gem5 `completeStore` line 1166).
  - `state_storeWBIt[tid]` (§2.3 line 194) — with the explicit invariant (lines 194) that it is advanced ONLY by the writeback path (`storePostSend`, SC-failure, zero-size, data-prefetch, local-access), matching gem5 sites (`:1096, :908, :838, :843, :925`). The round-1 blocker fix ensured `commit_stores` does NOT touch it (§3.5 lines 530-532).
  - Writeback bandwidth: `WritebackWidth` parameter (§7 line 856) bounds batch-pop throughput.
  - Blocked-store retry: `state_isStoreBlocked[tid]` (§2.3 line 197) + `up_once_writeback_stores` blocked-retry path (§3.5 lines 544-555), matching gem5 `writebackBlockedStore` (`lsq_unit.cc:802-809`) and `recvRetry` (`:1297-1303`).
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-07 — LQ free count requirement (≥2 vs ≥1)

- **Verdict:** INVALID
- **Review claim:** "CL spec §3.1 (line 96): 'Check LQ free count ≥ 2, SQ free count ≥ 2'"; "line 97 says 'Squash first if SQ full'".
- **Evidence (current spec):** The current spec uses `< LQSize` / `< SQSize` (i.e., ≥1 free), NOT "≥ 2": `insert_load` rdy() = `state_lq_count[tid] < LQSize` (§1.1 line 25, §3.1 line 254); `insert_store` rdy() = `state_sq_count[tid] < SQSize` (§1.1 line 26, §3.2 line 273). There is no "Squash first if SQ full" text (`grep` → no matches).
- **Evidence (gem5 C++):** `insertLoad` (`lsq_unit.cc:329-389`) asserts `!loadQueue.full()` (line 331) and `loadQueue.size() < loadQueue.capacity()` (line 332) — ≥1 free entry. `insertStore` (`lsq_unit.cc:392+`) asserts `!storeQueue.full()` (line 395) — ≥1 free entry. The CL spec matches. gem5 does NOT squash on full queue; dispatch stalls via `lsq_free_entries` credit return — the CL spec exposes `free_lq_entries`/`free_sq_entries` (§1.4 lines 69-70) for exactly this backpressure.
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-08 — Store-to-load forwarding determination wrong

- **Verdict:** INVALID
- **Review claim:** "CL spec §4.1 (lines 189-190): 'Query SQ_PA_CAM. If hit and store is older: forwarding path can forward'"; alleges a simple CAM hit/older check that would mis-forward on partial overlaps.
- **Evidence (current spec):** The spec contains no `SQ_PA_CAM` (`grep` → 0 matches) and no such simplistic logic. §3.3 Stage B (lines 308-341) implements the full coverage matrix:
  - Computes `full = (req_s >= st_s) and (req_e <= st_e)` and `overlap = (req_s < st_e) and (req_e > st_s)` (lines 322-323) — matching gem5's `store_has_lower_limit`/`store_has_upper_limit`/`lower_load_has_store_part`/`upper_load_has_store_part` (`lsq_unit.cc:1434-1437`).
  - Full + not atomic/llsc/masked → forward (line 334); partial/atomic/llsc/masked → stall + replay (lines 324-333).
  - §3.3 lines 425-435 enumerate the full decision matrix (normal/masked/atomic/llsc/`STORE_NO_DATA`/`CACHE_BLOCK_ZERO`/cache-maintenance × full/partial/no coverage).
  - Youngest-full-match-wins priority (§2.4 line 213, §3.3 line 338) — matches gem5's backward scan from `sqIt` to `storeWBIt` (`lsq_unit.cc:1409-1414`).
- **Evidence (gem5 C++):** `LSQUnit::read` (`lsq_unit.cc:1408-1591`) implements the same full/partial/no-coverage logic via `AddrRangeCoverage` (lines 1439-1471). The CL spec is a faithful model.
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-09 — LL/SC (store conditional) missing

- **Verdict:** INVALID
- **Review claim:** `resvAddr`/`storeCondFail` fields missing; SC reservation check absent.
- **Evidence (gem5 C++):** The fabricated fields (`resvAddr` at `lsq_unit.hh:216`, `storeCondFail` at `:217`) do not exist (`grep` → 0 matches; the SQEntry class ends at line 196). gem5 handles LL/SC via ISA callbacks: `handleLockedRead` (`lsq_unit.cc:1387-1388`) at load execute, `handleLockedWrite` (`lsq_unit.cc:891-892`) at store writeback, `handleLockedSnoop`/`handleLockedSnoopHit` (`lsq_unit.cc:454, 473, 511-512`) on snoops. Reservation state lives in the ISA/thread context, not the SQ entry.
- **Evidence (current spec):** §3.9 (lines 658-664) models LL/SC: AMO/SC set `canWB=1` at execute; SC writeback checks `reservation_valid`/`reservation_addr` combinationally; on failure, `completeStore` immediately with a 1-cycle `WritebackEvent` carrying the failure result (§3.5 lines 580-587). §1.7 (line 106) clears LL/SC reservation on snoop match. `is_sc` captured at `insert_store` (§1.1 line 26). This matches gem5's `handleLockedWrite` success/failure path (`lsq_unit.cc:886-913`).
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-10 — Interface handshake protocols undefined

- **Verdict:** INVALID
- **Review claim:** No val/rdy or credit-based flow control defined per PyMTL3 conventions.
- **Evidence (current spec):** §1 (lines 13-17) establishes the CL 5-layer discipline: `CalleeIfcCL` methods buffer into `pending_*` (Layer 1); `@update_ff` commits to `state_*` (Layer 5); `@update_once` does combinational searches + `CallerIfcCL` calls (Layers 2-4). Every `CalleeIfcCL` method in §1.1-§1.7 specifies: `rdy()` condition, `Buffered to`, and `Committed by`/`Action site`. Examples:
  - `insert_load` rdy() = `state_lq_count[tid] < LQSize and pending_ins_load[tid] is None` (§1.1 line 25).
  - `execute_load` rdy() = `entry FSM == Idle && !stalled[lq_idx] && any pending_exec_load[p] is None` (§1.2 line 39).
  - `dcache_resp` CalleeIfcCL buffers to `pending_dcache_resp` FIFO of depth `ResponseBufferDepth`; `dcache_resp_stall` asserts when full (§1.5 line 89, §2.6 line 232) — credit/backpressure.
  - DTLB req/resp uses a unique `tag` per in-flight translation (§1.6 lines 97-100) — transaction-ID matching.
- **Evidence (parent spec):** `O3_Execution_Spec.md` §4.3 defines the phased execution model (A/B/B2/C) the LSQ aligns to (§4.4 lines 706-721).
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-11 — Squash propagation to in-flight cache requests missing

- **Verdict:** INVALID
- **Review claim:** `inflightSquash` (`lsq_unit.hh:597`) missing; no handling of in-flight D-cache/TLB responses for squashed instructions.
- **Evidence (gem5 C++):** **`inflightSquash` does not exist.** `grep inflightSquash` across `src/cpu/o3` → 0 matches. The file `lsq_unit.hh` ends at line 593 — line 597 does not exist. The review fabricated this field. gem5 handles in-flight responses to squashed instructions by checking `isSquashed()` on response arrival (in `recvTimingResp`/`completeDataAccess`) and discarding via `++stats.ignoredResponses` — there is no `inflightSquash` gate.
- **Evidence (current spec):** The CL spec models the zombie-discard mechanism:
  - `state_ignored_responses[tid]` counter (§2.3 line 202) — "D-Cache responses discarded because the LQ entry was squashed/freed (C++ `stats.ignoredResponses` at `:1107`)".
  - `pending_dcache_resp` multi-entry FIFO as "Result Queue / zombie-discard buffer" (§2.6 line 232).
  - `up_once_dcache_resp` (§3.3 lines 399-409): LQ CAM lookup by seqnum; if `lq_idx is None or not valid or seqnum != seqnum` → `next_ignored_responses[tid] += 1` and `continue` (no `execute_resp`). This discards responses for squashed/freed loads.
  - §3.8 (line 654): "In-flight D-Cache responses for squashed loads are discarded."
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-12 — CAM address widths / blockMask not parameterized

- **Verdict:** PARTIALLY VALID (minor enhancement)
- **Review claim:** CAM PA/VA widths, `blockMask` size, CAM depth/associativity, match priority undefined.
- **Evidence (current spec):**
  - `AddrWidth = 48 (or 57)` IS parameterized (§7 line 860) — covers RISC-V Sv39/Sv48/Sv57.
  - §2.4 (lines 204-215) describes the CAM as a **combinational read of `state_sq[*]`** with explicit comparator count ("4 × AddrWidth-bit + 2 AddrWidth adders") and youngest-match priority ("Youngest matching store with full coverage wins; scan terminates on first full match").
  - `LSQDepCheckShift` (§7 line 853) defines the address alignment granularity.
  - Cache-line/block offset is implicit in `LSQDepCheckShift` and the snoop `cacheBlockMask` (§1.7).
- **What's missing:** The spec does not explicitly state the CAM is fully-associative (parallel compare across all SQ entries) vs. pseudo-associative, nor the `blockMask` bit width as a derived parameter.
- **HW-friendly analysis:** For a CL model, the combinational-read description is sufficient — RTL-level CAM timing/associativity is an implementation detail. Adding a one-line note would help.
- **Fix (minor):** Add to §2.4 a note: "The forwarding CAM is fully-associative (all valid SQ entries in `[sqIt, storeWBIt)` compared in parallel per load port). `blockMask = AddrWidth - log2(CacheLineSize)` bits; cache-line alignment for snoop lookup uses `addr & ~((1<<log2(CacheLineSize))-1)`."
- **Cross-block impact:** None.

---

### V-13 — Request object / translation state missing

- **Verdict:** INVALID (modeling choice)
- **Review claim:** `req` Request object lifecycle not modeled; TLB interface underspecified.
- **Evidence (current spec):** The CL spec abstracts the gem5 `LSQRequest`/`Request` object into explicit interface signals: `dtlb_req(vaddr, tid, is_load, tag)` and `dtlb_resp(tag, paddr, fault, miss)` (§1.6 lines 97-98). The `tag` (= `lq_idx` for loads, `LQSize + sq_idx` for stores) is the transaction ID matching outstanding translations (§1.6 line 100). The DynInstPtr is retained in the entry (`inst` field, §2.1/§2.2) carrying `effAddr`/`effSize`/`instAddr`/flags.
- **HW-friendly analysis:** Modeling the `Request` object's internal lifecycle (a gem5 C++ bookkeeping artifact) as explicit CL interface signals is the correct abstraction level — CL/RTL does not have heap-allocated `Request` objects. The `tag`-based transaction matching is the HW-friendly equivalent.
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-14 — Store prefetch / non-speculative store / local access missing

- **Verdict:** INVALID
- **Review claim:** `isStorePrefetch`, `isNonSpeculativeStore`, `isLocalAccess` not modeled.
- **Evidence (current spec):**
  - **Store prefetch:** §3.5 lines 568-572 models the data-prefetch store writeback skip ("Data-prefetch store: skip D-Cache send, just advance") matching gem5 `lsq_unit.cc:842-845`. §3.10 (line 670) models data-prefetch loads ("skips SQ CAM scan, still accesses D-Cache").
  - **Non-speculative store:** Non-speculative routing is an IQ/IEW-level concern (atomics/non-speculative stores route through `IQ.insertNonSpec` per `O3_Execution_Spec.md` §3.1 and round-1 resolutions §6). The LSQ receives them via the standard `insert_store`/`execute_store` path once issued.
  - **Local access:** §1.8 (line 115) explicitly declares local access / memory-mapped IPR **OUT OF SCOPE** (gem5-specific `M5Ops`/MMIO side-effect loads), per round-1 decision D4.
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-15 — Store-conditional check at allocation missing

- **Verdict:** INVALID
- **Review claim:** `IsStoreConditional` not checked during allocation.
- **Evidence (current spec):** `insert_store` captures `is_sc` at allocation (§1.1 line 26: args include `is_atomic, is_sc`; §3.2 line 273: "capturing `is_atomic`/`is_sc`/`is_all_zeros` from the insert flags"). §2.2 (lines 177) stores `is_atomic`/`is_sc` fields. §3.4 (lines 466-468) sets `canWB=1` at execute for AMO/SC. This matches gem5 `executeStore` (`lsq_unit.cc:727-733`: `if (store_inst->isStoreConditional() || store_inst->isAtomic()) { storeQueue[store_idx].canWB() = true; ++storesToWB; }`).
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-16 — Forwarding latency oversimplified (FORWARDING_LATENCY=1)

- **Verdict:** PARTIALLY VALID (minor enhancement)
- **Review claim:** Fixed 1-cycle forwarding latency; gem5 has variable latency by overlap type.
- **Evidence (gem5 C++):** gem5 schedules the forward `WritebackEvent` at `curTick()` (`lsq_unit.cc:1546`) — i.e., **same-cycle** (0-cycle) for full overlaps. Partial overlaps do NOT forward — they stall + replay (lines 1552-1588), incurring a replay round-trip. There is no "1-2 cycle partial-overlap forward" path in gem5; partial overlaps always stall.
- **Evidence (current spec):** §4.5 (lines 724-725) recommends `FORWARDING_LATENCY=1` for `SQSize ≥ 16` (registered) and allows `0` (combinational) for small SQ — matching gem5's 0-cycle behavior when registered=false. §3.3 lines 324-333 correctly route partial overlaps to stall+replay (NOT to a higher-latency forward).
- **What's missing:** The spec could explicitly state that partial overlaps NEVER forward (they stall), so the only forwarding latency is for full overlaps.
- **HW-friendly analysis:** The registered `FORWARDING_LATENCY=1` is a deliberate HW-friendly adaptation (documented in §4.5) for timing closure on large SQs. gem5's 0-cycle same-tick scheduling is a functional-sim artifact not realizable in RTL.
- **Fix (minor):** Add to §3.6 a clarification: "Partial overlaps NEVER forward — they always stall + replay (§3.3). `FORWARDING_LATENCY` applies only to full-coverage forwards; the replay round-trip for partial overlaps is governed by `storeInFlight`/completion wakeup."
- **Cross-block impact:** None.

---

### V-17 — depCheckShift parameter missing

- **Verdict:** INVALID
- **Review claim:** `depCheckShift` not mentioned.
- **Evidence (current spec):** `LSQDepCheckShift` IS defined: §3.4 line 503 ("`depCheckShift`: addresses are right-shifted by `LSQDepCheckShift` before comparison (default 0) to reduce false violations at cache-line granularity") and §7 line 853 (`LSQDepCheckShift | 0 | Address right-shift before violation comparison`). §3.4 Stage C (lines 482-486) applies it: `ls = le.phys_addr >> LSQDepCheckShift`.
- **Evidence (gem5 C++):** `checkViolations` uses `inst->effAddr >> depCheckShift` (`lsq_unit.cc:529-530, 544-546`). The CL spec matches.
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-18 — LSQ_B2_PHASE_DONE qualification undefined

- **Verdict:** INVALID
- **Review claim:** `LSQ_B2_PHASE_DONE` output signal qualification undefined.
- **Evidence (current spec):** **`LSQ_B2_PHASE_DONE` does not exist** in the current spec (`grep B2_PHASE` → 0 matches). The spec uses `execute_resp` (§1.4 lines 56-58) as the per-operation completion signal, consistent with the parent spec's phase model (`O3_Execution_Spec.md` §4.3 defines Phase B2 as the LSU memory-access phase; completion is signaled via `execute_resp` carrying `seqnum`). There is no batch `B2_PHASE_DONE` signal to qualify.
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-19 — Redundant background material (§1.2)

- **Verdict:** INVALID
- **Review claim:** §1.2 (lines 35-56) contains redundant background text.
- **Evidence (current spec):** The current spec §1 is "Interfaces and Signals" (line 13). There is no §1.2 "Background" section with redundant prose. Lines 35-56 are part of §1.2 "IQ Issue → LSQ" interface table and the multi-issue buffering note (Issue 14).
- **Fix:** None.
- **Cross-block impact:** None.

---

### V-20 — Appendix A contains historical rationale

- **Verdict:** INVALID
- **Review claim:** Appendix A (lines 380-450) contains gem5-vs-CL historical rationale.
- **Evidence (current spec):** The current spec has 866 lines and no "Appendix A". The sections are: §1 Interfaces, §2 Data Structures, §3 Functionalities, §4 Timing, §5 Major Data Flows, §6 Control FSM States, §7 Design Parameters. There is no appendix with historical rationale.
- **Fix:** None.
- **Cross-block impact:** None.

---

## Cross-Block Conflicts

**None.** The review raised no genuine cross-block conflicts:

- **C-01 (completion timing):** Not a conflict — the current spec's `execute_resp` timing (§4.1) follows the round-1 C7 resolution (IEW defers to LSQ §4.1 formula). No IEW-side inconsistency.
- **V-11 (in-flight squash):** Not a conflict — `inflightSquash` is fabricated; the zombie-discard mechanism is internal to LSQ (matches gem5 `ignoredResponses`). No IEW interface change.
- **V-10 (handshake protocols):** Not a conflict — the CL 5-layer discipline + `rdy()` conditions are internal to LSQ and consistent with the parent spec's phased model.
- **Round-1 cross-block conflicts (C6 sticky+ack `violation`, C7 `execute_resp` timing):** Already resolved and consistently reflected. The `violation_ack` IEW→LSQ input (ADR 0003) and the dual seqnum+PC payload (D2) are present in §1.1/§1.4/§3.7.

The batch-1 cross-block conflicts (FUPool C1 pipelined FU completion, IQ C6 regScoreboard init, IQ C4 `fu_complete` carrying `iq_idx`) do not touch the LSQ spec — they are FUPool/IQ/parent-spec concerns.

---

## Summary Table

| ID | Severity | Verdict | C++ evidence | Action |
|----|----------|---------|--------------|--------|
| C-01 | Critical | INVALID | `executeStore` calls `checkViolations` at `lsq_unit.cc:735` (store-execute, not cache-response) | None — review quotes non-existent spec text |
| C-02 | Critical | INVALID | `stalled` set at `lsq_unit.cc:1567` (partial-forwarding, not TSO); `needsTSOCheck`/`resumeWait` fabricated; no `if(stalled)` gate at top of `read()` | None — fabricated C++ |
| C-03 | Critical | INVALID | `committed` at `lsq_unit.cc:867` (send); `completed` at `:1165` (response); head-pop at `:1176-1181` | None — spec models both flags |
| C-04 | Critical | INVALID | `postSync` does not exist (`grep` → 0) | None — fabricated field |
| C-05 | Critical | INVALID | `checkSnoop` (`lsq_unit.cc:443-523`) scans LQ only; `lqSnoop`/`sqSnoop` fabricated; block-address match at `:463,489` | None — spec §1.7 matches gem5 |
| V-01 | Major | INVALID | `LSQEntry`/`SQEntry` (`lsq_unit.hh:95-196`) have only `_inst,_request,_size,_valid,_data,_canWB,_committed,_completed,_isAllZeros` | None — fabricated fields |
| V-02 | Major | INVALID | ADR 0005 IN SCOPE | None — spec §2.1/§2.2/§3.3 model it |
| V-03 | Major | INVALID | ADR 0005/D4 OUT OF SCOPE | None — spec §1.8 declares it |
| V-04 | Major | INVALID | `AlignFault` does not exist (`grep` → 0); `PartialFault` modeled | None — fabricated fault |
| V-05 | Major | INVALID | `DcachePort` (`lsq.hh:84-149`); `recvTimingSnoopResp`/`recvRespRetry` fabricated | None — spec §1.5/§1.7 model real interfaces |
| V-06 | Major | INVALID | `storesToWB` at `lsq_unit.hh:478`; `storeWBIt` at `:490` | None — spec §2.3/§3.5 model both |
| V-07 | Major | INVALID | `insertLoad` `:331` `!loadQueue.full()` (≥1 free) | None — spec uses `< LQSize` |
| V-08 | Major | INVALID | `read` `:1408-1591` full/partial/no-coverage | None — spec §3.3 matrix matches |
| V-09 | Major | INVALID | `handleLockedWrite` `:891-892`; `resvAddr`/`storeCondFail` fabricated | None — spec §3.9 models LL/SC |
| V-10 | Major | INVALID | CL 5-layer + `rdy()` in §1 | None — handshakes specified |
| V-11 | Major | INVALID | `inflightSquash` fabricated (file ends at :593); `ignoredResponses` at `lsq_unit.cc` stats | None — spec §3.3/§3.8 zombie-discard |
| V-12 | Major | PARTIALLY VALID | `AddrWidth` param in §7; §2.4 comparator count | Minor: add fully-associative + `blockMask` note |
| V-13 | Minor | INVALID | `Request` abstracted to `dtlb_req`/`dtlb_resp` signals | None — correct CL abstraction |
| V-14 | Minor | INVALID | Store-prefetch §3.5:568-572; local-access §1.8 OOS | None |
| V-15 | Minor | INVALID | `is_sc` at `insert_store` §1.1:26; §3.4:466-468 | None |
| V-16 | Minor | PARTIALLY VALID | gem5 forwards at `curTick()` (0-cycle) `:1546`; partial→stall `:1552` | Minor: clarify partial never forwards |
| V-17 | Minor | INVALID | `LSQDepCheckShift` in §3.4:503, §7:853 | None |
| V-18 | Minor | INVALID | `LSQ_B2_PHASE_DONE` fabricated (`grep` → 0) | None |
| V-19 | Minor | INVALID | No §1.2 Background section | None |
| V-20 | Minor | INVALID | No Appendix A | None |

---

## Notes for the Main Agent

1. **The review is stale.** It was performed against a pre-round-1 draft. The current spec (866 lines) already incorporates all round-1 resolutions (ADRs 0001-0005, blocker fix, 5-layer `dcache_resp` split, sticky+ack, split/unaligned, TLBI, blocked-store retry, zombie discard, `storesToWB`/`storeWBIt`, SC/LLSC). **No Critical issue survives verification** — all 5 quote spec text or C++ symbols that do not exist.

2. **Several review claims are fabricated.** The following gem5 C++ symbols cited by the review do NOT exist (verified by `grep` across `src/cpu/o3`): `needsTSOCheck()`, `resumeWait`, `lqSnoop()`, `sqSnoop()`, `postSync`, `inflightSquash`, `recvTimingSnoopResp`, `recvRespRetry`, `AlignFault`, and the LSQEntry/SQEntry fields `instPriority`/`rs1Data`/`rs2Data`/`pcState`/`memExtraDataDelay`/`isSquashed`/`isUncacheable`/`resvAddr`/`storeCondFail`/`isAnyBlob`/`sreqLow`/`sreqHigh`. The review's C++ line numbers also do not match the actual source (e.g., `completeStore` is at `:1162` not `:1280-1445`; `checkViolations` at `:526` not `:1765-1845`; `storesToWB` at `hh:478` not `:586`; `inflightSquash` at `hh:597` — file ends at `:593`). The reviewer appears to have hallucinated source content rather than reading the files.

3. **No cross-block conflicts to arbitrate.** The round-1 C6 (sticky+ack `violation`) and C7 (`execute_resp` timing) conflicts were already resolved and are consistently reflected. The batch-1 cross-block conflicts (FUPool C1, IQ C6, IQ C4) do not touch LSQ.

4. **Two minor optional enhancements** (V-12, V-16) are legitimate clarity improvements that could be folded in opportunistically. Neither is a correctness issue. Proposed fixes are in the issue entries above.

5. **Recommendation:** Mark the round-2 LSQ review as **OBSOLETE** (reviewed a stale draft). No spec changes are required for correctness. Apply the two minor V-12/V-16 clarifications only if a future revision pass touches those sections.
